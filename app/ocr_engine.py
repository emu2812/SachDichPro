"""Bo may OCR da engine - che do OCR cuc chuan cho sach.

Chien luoc do chinh xac (can cu benchmark 2026):
  - Sach in sach, chu Latin: Tesseract 5 (95-99%, nhanh, nhe).
  - Tieng Trung/Nhat/Han, bo cuc phuc tap: PaddleOCR PP-OCRv6
    (95.2% tieng Trung vs 82.1% cua Tesseract).
  - Chu viet tay / anh kho: EasyOCR.
  - Che do "Doc ky" (careful): chay 2 engine, so sanh cheo tung khoi,
    lay ban co do tin cay cao hon; moi tu duoi nguong deu dua vao
    hang doi hieu chinh tay truoc khi dich.

Moi block tra ve: {text, bbox, conf (0-100), engine}.
"""

def _sd_note(where, err=None):  # 1.6.8 E3/G2: cho 'except: pass' ghi log ma E-INT-02 (khong im lang)
    try:
        from .silent_log import note

        note(where, err)
    except Exception:  # noqa: BLE001
        return


import difflib
import math
import os
import re
import shutil
import sys
import threading
import time
import unicodedata

from . import config
from .error_codes import log_event as _log_event
from .imageprep import osd_rotation, preprocess
from .layout import (
    blocks_to_text,
    detect_columns,
    filter_header_footer,
    sort_reading_order,
    split_page_columns,
)
from .warn_i18n import wmsg

# fix44: dem so lan 1 lop nang cao (kiem cheo, doc lai, mo hinh best...) bi
# loi trong 1 lan ocr_page - KHONG giau lop bi xuong cap: ocr_page tra ve
# "degraded_layers" de bao cao chat luong noi ro voi nguoi dung, va CI coi
# >0 la THAT BAI (truoc day E-OCR-02 chi la WARNING nen loi --tessdata-dir
# tren Windows song sot qua moi lan CI).
_LAYER_FAILS = threading.local()


def log_event(level, code, msg, extra=None):
    # fix45 final S3: CHI loi that (WARNING/ERROR/CRITICAL) moi la "lop bi
    # xuong cap". Truoc day ca dong INFO E-OCR-02 (RapidOCR bo ky tu lap CTC,
    # doc lai dong CJK THANH CONG) cung bi dem -> degraded_layers > 0, CLI
    # selftest rc=1 va bao cao "lop loi" sai su that (do that S3/probe
    # tess_after1.log: degraded_layers=2 khi khong co lop nao loi).
    if code == "E-OCR-02" and str(level or "").upper() in ("WARNING", "ERROR", "CRITICAL"):
        _LAYER_FAILS.n = getattr(_LAYER_FAILS, "n", 0) + 1
        first = getattr(_LAYER_FAILS, "first", None)
        if first is None:
            _LAYER_FAILS.first = str(msg)[:300]
    return _log_event(level, code, msg, extra)


try:
    import pytesseract
except ImportError:
    pytesseract = None

_EASY_READER = {}
_PADDLE_OCR = {}
_RAPID_OCR = {}
_RAPID_IMPORT_OK = None


# ------------------------------------------------------------------ cong tac OCR 3 muc (A-08)
# Nguong nhan dien trang scan (so ky tu text lop chu): THONG NHAT cho
# ca GUI preview (pdf_tools.pdf_page_is_scanned, mac dinh min_chars=40)
# va xuat PDF (pdf_translate.py truoc day chi OCR khi 0 ky tu) - 2 noi
# lech nhau nen trang hon hop (it chu + anh scan) khong bao gio duoc
# OCR anh. HAM QUYET DINH DUY NHAT la page_needs_ocr(): ca 2 noi phai
# goi ham nay thay vi tu so sanh nguong rieng.
# 3 muc: "off" (tat - khong OCR trang nao), "auto" (mac dinh - OCR khi
# trang co it hon 40 ky tu text), "forced" (bat buoc - OCR moi trang,
# ke ca trang da co text). "forced" KHAC "ocr_careful" (doc ky = chay
# 2 engine so sanh cheo): forced la PHAM VI (OCR trang nao), careful
# la DO KY (OCR nhu the nao).
SCAN_TEXT_THRESHOLD = 40
# M1: lop text thua toi da cua trang scan (tieu de + so trang):
# trang co anh scan phu >= 50% ma lop text < 100 ky tu thi van OCR.
SCAN_TEXT_SPARSE_MAX = 100

OCR_MODES = ("off", "auto", "forced")
OCR_MODE_NAMES = {
    "off": "Tắt (không OCR trang scan)",
    "auto": "Tự động (OCR khi trang có ít chữ)",
    "forced": "Bắt buộc (OCR mọi trang)",
}


def normalize_ocr_mode(value):
    """Chuan hoa che do OCR ve 1 trong 3 muc; gia tri la ve 'auto'."""
    mode = str(value or "auto").strip().lower()
    return mode if mode in OCR_MODES else "auto"


_HIDDEN_FONT_RE = re.compile(r"glyphless|occulta", re.I)


def page_text_visibility(page):
    """PMT-8b/KS-1 (1.6.8): dem ky tu chu cua trang (ca chu trong Form XObject) theo
    'nhin thay' / 'an'. An = che do ve 3/7 (alpha 0 trong get_text dict) hoac phong lop
    OCR (GlyphLessFont cua Tesseract/OCRmyPDF, Occulta). Tra (tong, an). Loi -> (0, 0)."""
    total = hidden = 0
    try:
        d = page.get_text("dict")
    except Exception:  # noqa: BLE001 - khong doc duoc -> khong ket luan gi
        return 0, 0
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for ln in b.get("lines", []):
            for sp in ln.get("spans", []):
                n = len((sp.get("text") or "").strip())
                if not n:
                    continue
                total += n
                if sp.get("alpha", 255) == 0 or _HIDDEN_FONT_RE.search(sp.get("font") or ""):
                    hidden += n
    return total, hidden


def page_needs_ocr(text_char_count, ocr_mode="auto", has_scan_image=None, visible_char_count=None):
    """Quyet dinh 1 trang co can OCR khong. Tra ve (can_ocr, ly_do).
    ly_do: 'ocr_tat' / 'bat_buoc' / 'it_chu' / 'du_chu' / 'it_chu_khong_anh'.
    has_scan_image: True = trang co anh scan phu gan kin trang (trang
    scan that / trang hon hop it chu + anh scan); False = trang khong
    co anh scan (vd: trang text ngan chi co 1 cong thuc, hoac chi co
    hinh minh hoa nho) -> KHONG OCR du o che do auto, de bao ve cong
    thuc va tranh lop chu OCR chong len lop text goc (A-16, A5);
    None = khong biet (giu hanh vi cu: chi dua vao so ky tu).
    'forced' luon OCR bat ke co anh hay khong (nguoi dung chon ro)."""
    mode = normalize_ocr_mode(ocr_mode)
    if mode == "off":
        return False, "ocr_tat"
    if mode == "forced":
        return True, "bat_buoc"
    if text_char_count < SCAN_TEXT_THRESHOLD:
        # Trang co 1-39 ky tu NHUNG khong co anh -> la trang text ngan
        # (vd: chi co 1 cong thuc) -> giu duong text de bao ve cong
        # thuc (A-16). Trang 0 ky tu thi luon OCR (trang trang / scan
        # khong co lop text thi khong co gi de bao ve; OCR khong ra
        # chu thi duong scan tu ghi ly do, khong bi tu choi file).
        if 0 < text_char_count and has_scan_image is False:
            return False, "it_chu_khong_anh"
        return True, "it_chu"
    # M1: du chu (>= 40) NHUNG co anh scan phu >= 50% trang va lop
    # text thua (chi tieu de/so trang, < 100 ky tu) -> day la trang
    # scan co lop text thua, khong phai trang text that: phai OCR
    # keo khong thi mat toan bo noi dung trong anh. Trang text that
    # co hinh lon van co hang tram ky tu nen khong roi vao nhanh nay.
    if has_scan_image is True and text_char_count < SCAN_TEXT_SPARSE_MAX:
        return True, "it_chu_co_anh"
    # PMT-8b (1.6.8): trang scan co LOP OCR AN cu (may scan/Acrobat/OCRmyPDF) - du chu
    # nhung hau het la chu an -> chu NHIN THAY thua nhu M1 -> phai tu OCR (Tesseract/Lens),
    # khong dich lop OCR cu (sai ma khong to vang). Trang so that co chu nhin thay
    # nhieu -> khong doi.
    if (
        has_scan_image is True
        and visible_char_count is not None
        and visible_char_count < SCAN_TEXT_SPARSE_MAX
    ):
        return True, "lop_ocr_an"
    return False, "du_chu"


def decide_page_ocr(text, settings=None, has_scan_image=None, visible_char_count=None):
    """Doc che do OCR tu settings (mac dinh 'auto') roi quyet dinh
    trang co can OCR khong. settings thieu khoa 'ocr_mode' -> 'auto'.
    has_scan_image xem page_needs_ocr()."""
    settings = settings or {}
    return page_needs_ocr(
        len((text or "").strip()), settings.get("ocr_mode", "auto"), has_scan_image,
        visible_char_count=visible_char_count,
    )


def _union_area(rects):
    """Dien tich HOP (union) cua cac hinh chu nhat - quet theo truc x
    roi hop theo y trong moi dai doc. Cong don gian dem trung phan
    giao nhau (m1: 2 anh chong nhau moi cai 30% trang bi tinh 60%)."""
    rects = [(x0, y0, x1, y1) for x0, y0, x1, y1 in rects if x1 > x0 and y1 > y0]
    if not rects:
        return 0.0
    xs = sorted({x for r in rects for x in (r[0], r[2])})
    total = 0.0
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if x1 <= x0:
            continue
        ys = sorted((r[1], r[3]) for r in rects if r[0] <= x0 and r[2] >= x1)
        cur0 = cur1 = None
        for y0, y1 in ys:
            if cur0 is None:
                cur0, cur1 = y0, y1
            elif y0 <= cur1:
                cur1 = max(cur1, y1)
            else:
                total += (x1 - x0) * (cur1 - cur0)
                cur0, cur1 = y0, y1
        if cur0 is not None:
            total += (x1 - x0) * (cur1 - cur0)
    return total


def page_scan_coverage(page):
    """Ty le dien tich trang bi anh phu (0.0-1.0) - de phan biet anh
    scan phu kin trang voi hinh minh hoa nho tren trang text. page
    la doi tuong fitz Page (co get_image_info). Tinh theo HOP dien
    tich (m1), khong cong don - anh chong nhau chi tinh 1 lan."""
    try:
        rect = page.rect
        page_area = max(rect.width * rect.height, 1.0)
        rects = []
        for info in page.get_image_info(xrefs=True):
            bbox = info.get("bbox")
            if not bbox:
                continue
            x0, y0, x1, y1 = bbox
            rects.append((x0, y0, x1, y1))
        return min(_union_area(rects) / page_area, 1.0)
    except Exception:
        return 0.0


SCAN_IMAGE_MIN_COVERAGE = 0.5  # anh phu >= 50% trang moi coi la anh scan

# FIXS R3c (do that Windows 29/11, b05_p002 scan 670 dpi): duong xuat render trang scan
# o ocr_dpi=300 (2010x2856) roi OCR -> o bang so nho doc SAI ('0,7-1 ,2') ma luot doc
# anh goc 4488x6377 (cung trang, cung bo doc) bao duoc. Trang scan co anh nhung do
# phan giai CAO hon ocr_dpi -> OCR o do phan giai GOC cua anh (tran hop ly), khong
# lay mau xuong roi phong len lai. Toa do khoi doi ve anh nen (scale_ocr_result).
OCR_NATIVE_DPI_MAX = 720  # tran dpi OCR (scan sach that cua user: 650-688 dpi)
OCR_NATIVE_MAX_PIXELS = 36_000_000  # tran so diem anh OCR (~A4 o 600 dpi; RAM)


def scan_native_dpi(page):
    """Do phan giai that (dpi) cua anh scan LON NHAT tren trang (fitz Page), hoac
    None. Tinh theo dien tich (sqrt(w*h / dien tich dat anh)) nen dung ca khi anh
    xoay 90 do. Anh nho (< 5% trang: logo, hinh minh hoa) khong tinh."""
    try:
        rect = page.rect
        page_area = max(rect.width * rect.height, 1.0)
        best_area, dpi = 0.0, None
        for info in page.get_image_info():
            bbox = info.get("bbox")
            w, h = int(info.get("width") or 0), int(info.get("height") or 0)
            if not bbox or w <= 0 or h <= 0:
                continue
            bw, bh = abs(bbox[2] - bbox[0]), abs(bbox[3] - bbox[1])
            area = bw * bh
            if area < 0.05 * page_area or area <= best_area:
                continue
            best_area, dpi = area, math.sqrt(w * h / (area / 5184.0))
        return dpi
    except Exception:  # noqa: BLE001 - khong do duoc -> dung ocr_dpi nhu cu
        return None


def scan_ocr_dpi(page, base_dpi=300):
    """dpi de render trang scan cho OCR: max(ocr_dpi, dpi goc cua anh), tran
    OCR_NATIVE_DPI_MAX va OCR_NATIVE_MAX_PIXELS. Khong co anh / anh <= ocr_dpi ->
    ocr_dpi (y nhu cu)."""
    base = int(base_dpi or 300)
    nat = scan_native_dpi(page)
    if not nat or nat <= base * 1.05:
        return base
    dpi = min(float(nat), float(OCR_NATIVE_DPI_MAX))
    try:
        sq_in = (page.rect.width / 72.0) * (page.rect.height / 72.0)
    except Exception:  # noqa: BLE001
        sq_in = 0.0
    if sq_in > 0 and sq_in * dpi * dpi > OCR_NATIVE_MAX_PIXELS:
        dpi = math.sqrt(OCR_NATIVE_MAX_PIXELS / sq_in)
        return max(base, int(dpi))
    # 1.6.8.1: kich thuoc trang PDF luu bang so thuc 32 bit -> anh 668 dpi do ra 667.97 -> int() = 667 (anh doc
    # nho hon anh goc 6x9 diem; file ANH boc thanh PDF luon roi vao truong hop nay). Sat so nguyen (< 0.05) -> lam tron.
    return max(base, int(dpi + 0.05))


def scan_ocr_dpi_path(path, page_no, base_dpi=300):
    """scan_ocr_dpi theo duong dan PDF + so trang (cho GUI: duong 'Dich' van ban va
    'Chay lai OCR trang nay'). Loi mo file -> base_dpi (nhu cu)."""
    try:
        import fitz

        with fitz.open(path) as doc:
            return scan_ocr_dpi(doc[page_no], base_dpi)
    except Exception:  # noqa: BLE001
        return int(base_dpi or 300)


def scale_ocr_result(res, sx, sy):
    """Doi toa do PIXEL cua ket qua ocr_page (anh OCR do phan giai goc) ve anh nen
    (vd render ocr_dpi): bbox moi khoi + failed_regions. Lam tron RA NGOAI (khong cat
    net chu). Sua tai cho, tra lai res."""
    def _sc(bb):
        x0, y0, x1, y1 = (float(v) for v in bb)
        return (math.floor(x0 * sx), math.floor(y0 * sy), math.ceil(x1 * sx), math.ceil(y1 * sy))

    for b in res.get("blocks") or []:
        if b.get("bbox"):
            b["bbox"] = _sc(b["bbox"])
        for w in b.get("words") or []:
            if isinstance(w, dict) and w.get("bbox"):
                w["bbox"] = _sc(w["bbox"])
    for r in res.get("failed_regions") or []:
        if isinstance(r, dict) and r.get("bbox"):
            r["bbox"] = list(_sc(r["bbox"]))
    return res


def available_engines(tesseract_cmd=None, deep=None, settings=None):
    """Liet ke engine that su san dung tren may.

    PERF: ``deep`` None (mac dinh) = goi tu luong chinh giao dien (thong tin
    luc mo app / kiem nhanh) -> RapidOCR chua import thi chi kiem goi + mo hinh
    (find_spec), khong import nang tren luong UI; luong khac (job OCR) ->
    import that. ``deep=True`` ep import that (quyet dinh chon engine)."""
    if deep is None:
        deep = threading.current_thread() is not threading.main_thread()
    out = []
    if settings is not None and not _offline_ocr_allowed(settings):
        return out  # 1.6.8.3: Chi Lens -> khong do Tesseract / RapidOCR (khong goi thu)
    if pytesseract is not None:
        try:
            if tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            pytesseract.get_tesseract_version()
            out.append("tesseract")
        except Exception as _sd_e:
            _sd_note("ocr_engine.available_engines", _sd_e)
    try:
        import easyocr  # noqa

        out.append("easyocr")
    except ModuleNotFoundError:
        pass  # 1.6.8.3 R8: goi tuy chon KHONG cai (ban phat hanh khong kem) = binh thuong, khong phai loi (E-INT-02 moi lan mo app)
    except Exception as _sd_e:
        _sd_note("ocr_engine.available_engines", _sd_e)
    try:
        import paddleocr  # noqa

        out.append("paddleocr")
    except ModuleNotFoundError:
        pass  # 1.6.8.3 R8: goi tuy chon KHONG cai (ban phat hanh khong kem) = binh thuong, khong phai loi (E-INT-02 moi lan mo app)
    except Exception as _sd_e:
        _sd_note("ocr_engine.available_engines", _sd_e)
    if rapidocr_available() if deep else rapidocr_available(deep=False):
        out.append("rapidocr")
    return out


_LANG_ALIASES = {
    "zh": "zh-CN", "zh-cn": "zh-CN", "zh_cn": "zh-CN", "zh-hans": "zh-CN", "zh-sg": "zh-CN",
    "zh-tw": "zh-TW", "zh_tw": "zh-TW", "zh-hant": "zh-TW", "zh-hk": "zh-TW",
    "jp": "ja", "kr": "ko",
}


def canon_lang(code):
    """fix45 p3d (do that wintest syn_cjk_zh_srczh: nguon 'zh' -> config.LANGS
    khong co -> OCR bang 'eng', ca trang tieng Trung thanh rac): ma ngon ngu
    viet tat / khac hoa thuong ('zh', 'zh-cn', 'zh_TW') -> ma chuan trong
    config.LANGS. Ma la (khong biet) giu nguyen."""
    if not code or code == "auto" or code in config.LANGS:
        return code
    c = str(code).strip()
    hit = _LANG_ALIASES.get(c.lower())
    if hit:
        return hit
    for k in config.LANGS:
        if k.lower() == c.lower().replace("_", "-"):
            return k
    return code


def tess_lang_for(google_code):
    """Ma Google (vi, zh-CN...) -> ma Tesseract (vie, chi_sim...)."""
    if google_code == "auto":
        return "eng+vie"
    info = config.LANGS.get(canon_lang(google_code))
    return info["tess"] if info else "eng"


def script_of(google_code):
    info = config.LANGS.get(canon_lang(google_code))
    return info["script"] if info else "latin"


def engine_order(google_code, available):
    """Thu tu uu tien engine cho 1 ngon ngu (chi engine co tren may).

    CJK (Trung/Nhat/Han): RapidOCR TRUOC (PP-OCRv6/v5 ONNX, goi kem exe,
    do duoc CER 0% tren trang in sach) -> Paddle -> EasyOCR -> Tesseract
    (failover tu dong). RapidOCR chi dung cho ngon ngu co mo hinh
    (rapid_plan_for); ngon ngu khac khong bao gio roi vao RapidOCR.
    """
    script = script_of(google_code)
    if script in ("cjk", "thai", "arabic", "indic"):
        order = ("rapidocr", "paddleocr", "easyocr", "tesseract")
    else:
        order = ("tesseract", "paddleocr", "easyocr")
    tl = tess_lang_for(google_code) if google_code else ""
    return [
        c for c in order if c in available and (c != "rapidocr" or rapid_plan_for(tl) is not None)
    ]


def choose_engine(google_code, setting, available):
    """Chon engine tot nhat theo ngon ngu (che do auto)."""
    if setting in ("tesseract", "paddleocr", "easyocr", "rapidocr"):
        if setting in available and (
            setting != "rapidocr" or rapid_plan_for(tess_lang_for(google_code)) is not None
        ):
            return setting
        order = engine_order(google_code, available)
        return order[0] if order else (available[0] if available else None)
    script = script_of(google_code)
    # CJK / Thai / Arabic / Indic: mo hinh hoc sau vuot troi hon han
    if script in ("cjk", "thai", "arabic", "indic"):
        order = engine_order(google_code, available)
        if order:
            return order[0]
    for cand in ("tesseract", "paddleocr", "easyocr"):
        if cand in available:
            return cand
    return None


# ------------------------------------------------------------------ Tesseract
# Kiem cheo 2 mo hinh (v1.6.6): ngoai bo tessdata chinh (fast), goi
# kem bo "tessdata_best" (mo hinh LSTM lon hon, cham hon ~2-3x). Moi tu
# doc bang CA 2 mo hinh: 2 ben khop -> giu; lech nhau -> lay ban tin cay
# hon VA danh dau tin cay thap (CROSSCHECK_FLAG_CONF) de tu do duoc to
# vang cho nguoi doc soat. Do tren mau: 5/5 loi cua 1 mo hinh deu bi
# bat (lech nhau hoac tin cay < 90), va lay ban tin cay hon sua dung 3/5.
CROSSCHECK_FLAG_CONF = 40.0
# FIX-F9 (ROOTCAUSE-2 (a)): nguong giu ban doc chinh trong vote_words. Ban doc
# chinh tin cay >= nguong nay va khong co view nao rieng le tin cay bang/hon
# thi KHONG bi vote doi chu (van to vang vi bat dong). Chon 70: tat ca 9 ca
# dung->sai do duoc o G2 co conf chinh >= 75.6; cac ca sai->dung o conf thap
# van duoc vote sua (xem REPORT.md - bang nguong).
VOTE_KEEP_PRIMARY_CONF = 70.0
# fix45/heavy: 0/None = OSD tren anh du phan giai (truoc: 1200 px).
OSD_MAX_WIDTH = 0
BEST_TESSDATA_DIRNAME = "tessdata_best"


def best_tessdata_dir(tess_lang, tesseract_cmd=None):
    """Thu muc tessdata_best co DU moi ngon ngu cua tess_lang, hoac None.

    Tim (theo thu tu): bien moi truong SACHDICH_TESSDATA_BEST; canh
    tesseract.exe (<thu muc tesseract>/tessdata_best - cach goi exe dong
    goi san); <BASE_DIR>/tesseract/tessdata_best.
    """
    cands = []
    env = os.environ.get("SACHDICH_TESSDATA_BEST")
    if env:
        cands.append(env)
    cmd = tesseract_cmd
    if not cmd and pytesseract is not None:
        inner = getattr(pytesseract, "pytesseract", None)
        cmd = (getattr(inner, "tesseract_cmd", "") or "") if inner is not None else ""
        cmd = cmd if isinstance(cmd, str) else ""
    if cmd:
        # Duong dan TUONG DOI ("dist\SachDichPro\tesseract\tesseract.exe" -
        # cach CI goi) hoac ten tran ("tesseract" tren PATH) truoc day bi
        # bo qua vi chi nhan duong dan tuyet doi -> CI run #33 bao "thieu
        # tessdata_best" du da tai du 6 mo hinh ngay canh tesseract.exe.
        if not os.path.isabs(cmd):
            cmd = os.path.abspath(cmd) if os.path.isfile(cmd) else (shutil.which(cmd) or "")
        if cmd:
            cands.append(os.path.join(os.path.dirname(cmd), BEST_TESSDATA_DIRNAME))
    # v1.6.7: ban cai cho moi user de du lieu o %LOCALAPPDATA% - Tesseract
    # goi kem van nam o thu muc chuong trinh (config.INSTALL_DIR).
    _inst = getattr(config, "INSTALL_DIR", config.BASE_DIR)
    if _inst != config.BASE_DIR:
        cands.append(os.path.join(_inst, "tesseract", BEST_TESSDATA_DIRNAME))
    cands.append(os.path.join(config.BASE_DIR, "tesseract", BEST_TESSDATA_DIRNAME))
    langs = [x for x in (tess_lang or "").split("+") if x]
    for d in cands:
        if (
            d
            and os.path.isdir(d)
            and langs
            and all(os.path.isfile(os.path.join(d, f"{lg}.traineddata")) for lg in langs)
        ):
            return d
    return None


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def crosscheck_words(primary, secondary, flag_conf=CROSSCHECK_FLAG_CONF):
    """Kiem cheo tu-voi-tu theo vi tri (bbox). Moi item: dict text/conf/bbox.

    Tra ve (words_moi, so_tu_lech). Tu lech: lay ban tin cay hon, conf
    = min(flag_conf, conf thap hon) de chac chan bi to vang. Tu khong co
    cap o mo hinh kia: giu nguyen (khong doan).
    """
    out, n_diff = [], 0
    used = set()
    for w in primary:
        best_j, best_iou = None, 0.0
        for j, v in enumerate(secondary):
            if j in used:
                continue
            k = _iou(w["bbox"], v["bbox"])
            if k > best_iou:
                best_j, best_iou = j, k
        nw = dict(w)
        if best_j is not None and best_iou >= 0.5:
            used.add(best_j)
            v = secondary[best_j]
            if v["text"] != w["text"]:
                n_diff += 1
                pick = v if v["conf"] > w["conf"] else w
                nw["text"] = pick["text"]
                nw["conf"] = min(flag_conf, w["conf"], v["conf"])
                nw["crosscheck"] = (w["text"], v["text"])
        out.append(nw)
    return out, n_diff


# fix45 final S3 (bia that cover_300, S1 bench): ten tac gia "ANNA M.J.K."
# -> luot chinh doc DINH thanh 1 tu "ANNAM.J.K." (conf 90) trong khi view kia
# doc 2 tu "ANNA" + "M.J.K." (79/79). IoU tu dinh voi tung manh ~0.35 < 0.5
# nen crosscheck/vote KHONG ghep cap -> giu tu dinh, khong to vang -> chu rac
# im lang tren bia (raw: S3/probe/cover_dbg.log). Khe giua 2 manh = 9 px /
# chu cao 22 px = 0.41 chu (khe giua chu cai thuong < 0.15; khe tu >= 0.25 -
# cung nguong khe tu cua _merge_false_splits). Cach goc: so CA ranh gioi tu.
MERGED_WORD_GAP_MIN = 0.25  # x chieu cao chu: khe >= nguong nay = khe giua 2 tu


def fix_merged_words(words, views, flag_conf=CROSSCHECK_FLAG_CONF):
    """Tu cua luot chinh ma 1 view khac doc thanh >= 2 tu nam trong cung khung
    va GHEP LAI DUNG BANG chu do (chi khac dau cach) = bat dong ranh gioi tu.
    Khe giua cac manh >= MERGED_WORD_GAP_MIN x chieu cao chu (khe tu that do
    tu muc) -> tach theo view do; khe hep hon -> giu tu. Ca 2 truong hop deu
    TO VANG (conf <= flag_conf) - khong bao gio im lang. Tra (words, so_tu)."""
    out, n = [], 0
    for w in words:
        t = w.get("text", "")
        x0, y0, x1, y1 = w["bbox"]
        h = max(1, y1 - y0)
        best = None
        if len(t) >= 3 and w.get("conf", -1) >= 0:
            tol = max(2, int(0.15 * h))
            for view in views:
                parts = []
                for v in view:
                    a, b, c, d = v["bbox"]
                    ov = min(d, y1) - max(b, y0)
                    if a >= x0 - tol and c <= x1 + tol and ov >= 0.5 * min(h, max(1, d - b)):
                        parts.append(v)
                parts.sort(key=lambda v: v["bbox"][0])
                if len(parts) >= 2 and "".join(v["text"] for v in parts) == t:
                    best = parts
                    break
        if not best:
            out.append(w)
            continue
        n += 1
        ph = sorted(v["bbox"][3] - v["bbox"][1] for v in best)[len(best) // 2]
        gaps = [best[i + 1]["bbox"][0] - best[i]["bbox"][2] for i in range(len(best) - 1)]
        split = " ".join(v["text"] for v in best)
        if min(gaps) >= MERGED_WORD_GAP_MIN * max(1, ph):
            for v in best:
                nw = dict(w)
                nw["text"], nw["bbox"] = v["text"], tuple(v["bbox"])
                nw["conf"] = max(1.0, min(flag_conf, float(w["conf"]), float(v["conf"])))
                nw["crosscheck"] = (t, split)
                out.append(nw)
        else:
            nw = dict(w)
            nw["conf"] = max(1.0, min(flag_conf, float(w["conf"])))
            nw["crosscheck"] = (t, split)
            out.append(nw)
    return out, n


def vote_words(primary, views, flag_conf=CROSSCHECK_FLAG_CONF, weights=None):
    """Bo phieu tu-voi-tu giua NHIEU cach doc (anh nhi phan / anh xam,
    mo hinh nhanh / mo hinh tot). `primary` quyet dinh bo cuc (dong, so
    tu); moi view chi gop 1 phieu cho tu trung vi tri (IoU >= 0.5).

    - Ban co TONG (trong so view x do tin cay) cao nhat thang (weights[i]
      cho views[i], primary = 1.0; mac dinh moi view 1.0). Hoa: view dung truoc trong
      `views` (goi view tot nhat truoc), roi conf cao.
    - Bat ky phieu nao khac nhau -> tu bi to vang (conf <= flag_conf),
      ke ca khi da so da sua dung: nguoi doc van duoc nhac liec lai.
    Tu chi co o view phu (vd: vien trang bi doc thanh chu rac tren anh
    xam) KHONG duoc them vao - tranh chu rac.
    Tra ve (words_moi, so_tu_lech).
    """
    used = [set() for _ in views]
    out, n_diff = [], 0
    for w in primary:
        cands = []  # (text, conf, rank)
        for vi, view in enumerate(views):
            best_j, best_iou = None, 0.0
            for j, v in enumerate(view):
                if j in used[vi]:
                    continue
                k = _iou(w["bbox"], v["bbox"])
                if k > best_iou:
                    best_j, best_iou = j, k
            if best_j is not None and best_iou >= 0.5:
                used[vi].add(best_j)
                v = view[best_j]
                cands.append((v["text"], v["conf"], vi))
        cands.append((w["text"], w["conf"], len(views)))
        nw = dict(w)
        texts = {c[0] for c in cands}
        if len(texts) > 1:
            n_diff += 1
            # FIX-F9 (ROOTCAUSE-2 (a), luat user 23:29 "co sao dung do"): 2 view
            # trung binh CONG DON diem co the thang 1 ban doc chinh XUAT SAC
            # (Herpes 90.9 -> "/Jerpes", Naegleria 75.6 -> "Xaegleria", nhiem->
            # nhiem, de->de, tac->tac: 9 dung->sai / 79 thay doi o G2). Neu ban
            # doc chinh tin cay cao (>= VOTE_KEEP_PRIMARY_CONF) va KHONG co
            # view nao RIENG LE tin cay bang/hon no -> GIU ban doc chinh
            # (van to vang vi cac view bat dong). Chi de vote doi chu khi co
            # it nhat 1 view tin cay ngang tro len - tranh "2 yeu thang 1 manh".
            _pc = float(w["conf"])
            _others_max = max(
                (float(c[1]) for c in cands if c[0] != w["text"]), default=-1.0
            )
            if _pc >= VOTE_KEEP_PRIMARY_CONF and _others_max < _pc:
                nw["text"] = w["text"]
                nw["conf"] = min([flag_conf] + [c[1] for c in cands if c[1] >= 0])
                nw["crosscheck"] = tuple(c[0] for c in cands)
                out.append(nw)
                continue
            wts = list(weights or [1.0] * len(views)) + [1.0]
            score = {}
            # Diem = trong so view x do tin cay cua chinh cach doc do. Do that:
            # dem phieu thuan (khong x conf) lam "mmol/L." (90 + 89) thua
            # "mmol//L." (69 x 1.5 + 58) -> sai; nhan conf thi dung ca
            # "mmol/L.", "kali", "thể", "tuổi", "hưởng".
            for t, c, rank in cands:
                score[t] = score.get(t, 0.0) + wts[rank] * max(float(c), 1.0)
            top = max(score.values())
            leaders = [t for t, v in score.items() if abs(v - top) < 1e-9]
            # fix45 (bench vi blur_heavy 200): mo hinh tot doc SAI CO HE THONG
            # don vi do ("mmHg." -> "mmHug." o ca 2 view tot, 40.1) trong khi
            # mo hinh nhanh doc dung (85). Neu 1 ung vien la don vi do da
            # biet (vd mmHg, mmol/L) va ung vien thang khong phai, ma diem
            # cua ung vien don vi >= 60% diem thang -> chon don vi do. Khong
            # ap dung khi ung vien thang cung la don vi do.
            _unit_leaders = [t for t in leaders if _noise_core(t) in _UNIT_TOKENS]
            if not _unit_leaders:
                for t in score:
                    if _noise_core(t) in _UNIT_TOKENS and score[t] >= 0.6 * top:
                        leaders = [t]
                        break
            pick = sorted((c for c in cands if c[0] in leaders), key=lambda c: (c[2], -c[1]))[0][0]
            nw["text"] = pick
            nw["conf"] = min([flag_conf] + [c[1] for c in cands if c[1] >= 0])
            nw["crosscheck"] = tuple(c[0] for c in cands)
        out.append(nw)
    return out, n_diff


def _win_short_path(path):
    """Windows: duong dan 8.3 (chi ASCII) cho thu muc co ky tu Unicode.
    D12 (realfix A): KHONG con dung de goi tesseract - may tat 8.3 (nhu may
    user: fsutil 8dot3name state 1) thi ham tra NGUYEN duong dan co dau ->
    tesseract khong doc duoc. Giu lai chi de tuong thich nguoc."""
    if os.name != "nt" or path.isascii():
        return path
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024)
        if 0 < n < 1024 and buf.value:
            return buf.value
    except Exception as _sd_e:
        _sd_note("ocr_engine._win_short_path", _sd_e)
    return path


# ------------------------------------------------------------------ D12: goi tesseract an toan voi duong dan co dau
# Loi THAT tren may user (realpc 2026-11-25, 8.3 bi tat): exe nam trong
# "C:\...\Tải về\SachDichPro-Windows (5)\" -> tesseract.exe (ban Windows doc
# argv + GetModuleFileName theo bang ma ANSI, src/ccutil/ccutil.cpp
# main_setup) khong thay <thu muc exe>/tessdata ("ả" khong co trong cp1252 ->
# '?'), roi ve duong dan bien dich san /home/debian/... -> "couldn't load any
# languages" -> KHONG OCR. Ban cu nho 8.3 (_win_short_path) - may tat 8.3 thi
# hong. Cach goc, KHONG phu thuoc 8.3 / bang ma:
#   - cwd cua tien trinh tesseract = CHINH thu muc tessdata (Windows giu cwd
#     dang Unicode, fopen duong dan TUONG DOI giai theo cwd) va argv chi co
#     ``--tessdata-dir .`` (ASCII);
#   - anh vao qua stdin (PNG), ket qua ra stdout -> KHONG file tam nao (truoc
#     day pytesseract ghi anh vao %TEMP% va dua duong dan vao argv -> hong
#     neu ten user co dau, vd <ho so nguoi dung co dau>\AppData\Local\Temp);
#   - duong dan tesseract.exe la tuyet doi (CreateProcessW nhan Unicode;
#     DLL nap tu thu muc exe qua loader Unicode cua Windows).
TESS_TIMEOUT = 300
# FIX-F9b (f, F8 G2 p5 treo tren may user 2026-12-01 23:46): TONG thoi gian 1 trang OCR (Tesseract).
# Het ngan sach -> moi lan goi tesseract con lai bao OcrPageBudget NGAY (cac luot doc lai / kiem cheo la
# lop phu, deu bat loi va bo qua) -> trang KHONG BAO GIO treo; trang bi danh dau + log E-OCR-STALL.
OCR_PAGE_BUDGET_S = 1200.0
_OCR_DEADLINE = threading.local()
_now = time.monotonic


class OcrPageBudget(RuntimeError):
    """FIX-F9b: het ngan sach thoi gian OCR cua trang (khong treo - bo qua lop doc lai con lai)."""


def _budget_timeout(timeout):
    t = getattr(_OCR_DEADLINE, "t", None)
    if t is None:
        return timeout
    rem = t - _now()
    if rem <= 0:
        _OCR_DEADLINE.hit = int(getattr(_OCR_DEADLINE, "hit", 0) or 0) + 1
        raise OcrPageBudget("het ngan sach thoi gian OCR trang")
    return max(1.0, min(float(timeout), rem))


def _tess_exe(tesseract_cmd=None):
    """Duong dan tesseract dang dung (tuyet doi neu la file co that - vi ta
    doi cwd cua tien trinh con nen duong dan tuong doi se sai)."""
    cmd = tesseract_cmd
    if not cmd and pytesseract is not None:
        cmd = getattr(getattr(pytesseract, "pytesseract", None), "tesseract_cmd", "") or ""
    cmd = cmd if isinstance(cmd, str) and cmd else "tesseract"
    if os.path.isfile(cmd):
        return os.path.abspath(cmd)
    return shutil.which(cmd) or cmd


def default_tessdata_dir(tesseract_cmd=None):
    """Thu muc tessdata ma tesseract TU dung neu khong chi dinh: bien
    TESSDATA_PREFIX (neu ton tai) roi <thu muc tesseract.exe>/tessdata (ban
    Windows goi kem / UB Mannheim). Khong thay -> None (vd tesseract he thong
    tren Linux: de no tu tim mac dinh cua ban cai)."""
    env = os.environ.get("TESSDATA_PREFIX")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    exe = _tess_exe(tesseract_cmd)
    if os.path.isabs(exe):
        d = os.path.join(os.path.dirname(exe), "tessdata")
        if os.path.isdir(d):
            return d
    return None


def tess_invocation(args, tessdata_dir=None, tesseract_cmd=None, with_io=True):
    """(argv, cwd, env) de goi tesseract - xem ghi chu D12 o tren. Moi thanh
    phan argv ve tessdata/anh/ket qua deu ASCII bat ke thu muc cai dat."""
    exe = _tess_exe(tesseract_cmd)
    d = tessdata_dir or default_tessdata_dir(exe)
    argv = [exe] + (["stdin", "stdout"] if with_io else [])
    cwd = None
    env = dict(os.environ)
    # PERF: so luong OpenMP cua tesseract tu 1 diem (perf_policy); OMP_THREAD_LIMIT
    # dat san trong moi truong (test / nguoi dung) duoc giu nguyen.
    from . import perf_policy as _perf

    _perf.tesseract_env(env)
    if d:
        cwd = os.path.abspath(str(d))
        argv += ["--tessdata-dir", "."]
        # da chi dinh qua argv -> bien moi truong khong can (tranh canh bao
        # "TESSDATA_PREFIX ... does not exist" voi duong dan co dau).
        env.pop("TESSDATA_PREFIX", None)
    argv += list(args)
    return argv, cwd, env


def _png_bytes(img):
    import io

    if "A" in img.getbands():
        # giong pytesseract: bo kenh alpha, nen trang
        from PIL import Image

        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, (0, 0), img.getchannel("A"))
        img = bg
    elif img.mode not in ("1", "L", "RGB", "P", "I;16"):
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def tess_run(args, img=None, tessdata_dir=None, tesseract_cmd=None, timeout=TESS_TIMEOUT):
    """Chay tesseract (anh qua stdin neu co img), tra stdout (str UTF-8).
    Loi -> pytesseract.TesseractError (hoac RuntimeError neu thieu goi)."""
    import subprocess

    timeout = _budget_timeout(timeout)  # FIX-F9b (f): khong bao gio treo qua ngan sach trang
    argv, cwd, env = tess_invocation(args, tessdata_dir, tesseract_cmd, with_io=img is not None)
    kw = {}
    if os.name == "nt":
        # P5: Nhuong may -> Below normal, Toan luc -> Normal (perf_policy).
        from . import perf_policy as _perf

        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | _perf.child_priority_flag("tesseract")
    stdin = _png_bytes(img) if img is not None else None
    proc = subprocess.run(
        argv,
        input=stdin,
        capture_output=True,
        timeout=timeout,
        cwd=cwd,
        env=env,
        **kw,
    )
    if proc.returncode != 0 and cwd and "--tessdata-dir" in argv:
        low = proc.stderr.decode("utf-8", "replace").lower()
        if "data file" in low or "load any languages" in low or "tessdata" in low:
            # Tu sua (fix44, giu lai): 1 lan nua qua TESSDATA_PREFIX (duong
            # dan 8.3 neu co), khong doi cwd - roi moi bao loi.
            i = argv.index("--tessdata-dir")
            env2 = dict(env, TESSDATA_PREFIX=_win_short_path(cwd))
            proc = subprocess.run(
                argv[:i] + argv[i + 2 :],
                input=stdin,
                capture_output=True,
                timeout=timeout,
                env=env2,
                **kw,
            )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise _tess_error(proc.returncode, err[-600:])
    return proc.stdout.decode("utf-8", "replace")


class OcrModelMissing(RuntimeError):
    """FIXA (G3b MINOR-8): trang ja/zh/ko ma bo OCR chu A Dong (RapidOCR, goi kem
    bo cai) thieu/hong va Tesseract cung khong doc duoc. str(e) = cau bao cho
    nguoi dung (mau warn_i18n "ocr_cjk_model_missing": nguyen nhan + cach sua)."""


_CJK_LANG_LABEL = {"jpn": "日本語 (ja)", "chi_sim": "中文 (zh)", "chi_tra": "中文 (zh-TW)", "kor": "한국어 (ko)"}


class TesseractRunError(RuntimeError):
    """Loi tesseract khi khong co pytesseract.TesseractError dung duoc."""

    def __init__(self, status, message):
        super().__init__(status, message)
        self.status = status
        self.message = message


def _tess_error(status, message):
    """pytesseract.TesseractError neu co THAT (lop Exception), neu khong ->
    TesseractRunError - khong bao gio AttributeError khi pytesseract thieu /
    bi thay bang doi tuong khac."""
    cls = getattr(pytesseract, "TesseractError", None) if pytesseract is not None else None
    if isinstance(cls, type) and issubclass(cls, Exception):
        return cls(status, message)
    return TesseractRunError(status, message)


def tess_osd(img, tesseract_cmd=None, timeout=TESS_TIMEOUT):
    """OSD (--psm 0, osd.traineddata) qua tess_run - thay pytesseract
    .image_to_osd (file tam o %TEMP% + duong dan trong argv)."""
    return tess_run(["-l", "osd", "--psm", "0"], img, tesseract_cmd=tesseract_cmd, timeout=timeout)


def tess_list_langs(tesseract_cmd=None, tessdata_dir=None):
    """Danh sach ngon ngu tessdata (``--list-langs``) qua tess_run."""
    out = tess_run(["--list-langs"], None, tessdata_dir, tesseract_cmd, timeout=60)
    return [
        ln.strip()
        for ln in out.splitlines()
        if ln.strip() and not ln.lower().startswith("list of available")
    ]


def _tsv_to_dict(tsv):
    """TSV cua tesseract -> dict cot giong pytesseract.Output.DICT (so
    nguyen cho cot so, chu cho cot text)."""
    lines = [ln for ln in tsv.replace("\r\n", "\n").split("\n") if ln]
    if not lines:
        return {}
    header = lines[0].split("\t")
    out = {h: [] for h in header}
    for ln in lines[1:]:
        cells = ln.split("\t")
        if len(cells) < len(header):
            cells += [""] * (len(header) - len(cells))
        for i, h in enumerate(header):
            v = cells[i]
            if h == "text":
                out[h].append(v)
            else:
                try:
                    out[h].append(int(v))
                except ValueError:
                    try:
                        out[h].append(float(v))
                    except ValueError:
                        out[h].append(v)
    return out


def _tess_tsv_argv(img, tess_lang, psm, tessdata_dir, timeout=TESS_TIMEOUT):
    """Goi tesseract bang DANH SACH tham so (khong qua chuoi config).

    fix44 (loi that tren may user + ca CI Windows): truoc day
    ``--tessdata-dir "<dir>"`` duoc nhet vao chuoi config cua pytesseract;
    tren Windows pytesseract tach chuoi bang shlex.split(posix=False) nen
    GIU NGUYEN dau ngoac kep -> tesseract mo '"C:\\...\\tessdata_best"/eng
    .traineddata' -> that bai MOI LAN -> moi buoc doc lai bang mo hinh best
    (kiem cheo, doc lai vung muc, chu cai bi cat) chua tung chay tren
    Windows. Gio: anh qua stdin (PNG), ket qua qua stdout, thu muc
    tessdata la 1 phan tu argv rieng -> dau cach, ngoac, chu co dau deu
    an toan, khong file tam.
    D12 (realfix A): tessdata_dir=None -> thu muc mac dinh cua tesseract
    (default_tessdata_dir); moi lan goi deu qua tess_run (cwd = tessdata,
    argv ``--tessdata-dir .``) -> khong phu thuoc 8.3 / bang ma ANSI."""
    out = tess_run(
        ["-l", tess_lang, "--psm", str(psm), "-c", "tessedit_create_tsv=1"],
        img,
        tessdata_dir,
        timeout=timeout,
    )
    return _tsv_to_dict(out)


def _tess_tsv_default(img, tess_lang, psm, timeout=TESS_TIMEOUT):
    """Luot chinh (tessdata mac dinh / goi kem) - D12: cung duong goi an toan
    tess_run nhu _tess_tsv_argv (thay pytesseract.image_to_data)."""
    out = tess_run(
        ["-l", tess_lang, "--psm", str(psm), "-c", "tessedit_create_tsv=1"],
        img,
        None,
        timeout=timeout,
    )
    return _tsv_to_dict(out)


def _tess_words(img, tess_lang, psm, tessdata_dir=None):
    # Tesseract doi khi tra ve TSV rong (tien trinh bi ngat / may qua tai
    # - gap that 2026-11-22: KeyError 'text' lam CA TRANG OCR loi). Thu lai
    # toi da 2 lan; van rong thi bao loi ro rang de failover xu ly.
    # D12: CA luot chinh (fast) cung goi qua _tess_tsv_argv (truoc day qua
    # pytesseract.image_to_data: file tam %TEMP% + tessdata tu tim theo
    # GetModuleFileName ANSI -> hong o thu muc co dau khi 8.3 tat).
    data = {}
    for _attempt in range(3):
        if tessdata_dir:
            data = _tess_tsv_argv(img, tess_lang, psm, tessdata_dir)
        else:
            data = _tess_tsv_default(img, tess_lang, psm)
        if isinstance(data, dict) and "text" in data:
            break
        log_event("WARNING", "E-OCR-02", f"Tesseract tra ket qua rong, thu lai ({_attempt + 1})")
    else:
        raise RuntimeError("Tesseract trả về kết quả rỗng 3 lần liên tiếp")
    words = []
    for i in range(len(data["text"])):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1.0
        x, y = data["left"][i], data["top"][i]
        w, h = data["width"][i], data["height"][i]
        words.append(
            {
                "text": word,
                "conf": conf,
                "bbox": (x, y, x + w, y + h),
                "key": (data["block_num"][i], data["par_num"][i], data["line_num"][i]),
            }
        )
    return words


def _crop_reread(gray, voted, tess_lang, best_dir, pad=12):
    """Doc lai rieng tung tu dang lech (co co "crosscheck") tren anh xam,
    tra ve danh sach tu voi bbox doi ve toa do trang."""
    out = []
    W, H = gray.size
    for w in voted:
        if "crosscheck" not in w:
            continue
        x0, y0, x1, y1 = (int(v) for v in w["bbox"])
        ox, oy = max(0, x0 - pad), max(0, y0 - pad)
        crop = gray.crop((ox, oy, min(W, x1 + pad), min(H, y1 + pad)))
        for c in _tess_words(crop, tess_lang, 7, best_dir):
            cx0, cy0, cx1, cy1 = c["bbox"]
            nc = dict(c)
            nc["bbox"] = (cx0 + ox, cy0 + oy, cx1 + ox, cy1 + oy)
            out.append(nc)
    return out


INK_GAP_MIN_W = 0.3  # be rong toi thieu vung muc bi bo sot (x chieu cao dong)
INK_GAP_MIN_AREA = 0.05  # so diem muc toi thieu (x chieu cao dong ^ 2)


INK_LETTER_GAP = 0.18  # khe toi da giua 2 chu cai cung tu (x chieu cao dong)
INK_CLIP_NEAR = 0.6  # vung sot sat tu ke ben <= 0.6h -> kiem "chu cai bi cat"
INK_CLIP_COVER = 0.7  # ... va hop chu doc lai phai trum >= 70% be rong vung muc
INK_EXTEND_MAX = 0.6  # noi hop tu toi da 0.6h moi ben (~1 chu cai)


def _extend_box_to_ink(ink, box, line_boxes):
    """Noi bbox (x0, y0, x1, y1) sang trai/phai theo cot co muc DINH LIEN
    (khe <= INK_LETTER_GAP * h) trong dai giua cua tu; khong vuot qua tu ke
    ben trong cung dong. Tra ve bbox moi (tuple)."""
    import numpy as np

    H, W = ink.shape
    x0, y0, x1, y1 = (int(v) for v in box)
    h = max(6, y1 - y0)
    by0, by1 = max(0, y0 + int(0.2 * h)), min(H, y1 - int(0.2 * h))
    if by1 <= by0:
        return (x0, y0, x1, y1)
    gap = max(2, int(INK_LETTER_GAP * h))
    right_lim = min([int(b[0]) for b in line_boxes if int(b[0]) > x0] + [W])
    left_lim = max([int(b[2]) for b in line_boxes if int(b[2]) < x1] + [0])
    # Tesseract chi hut toi da ~1 chu cai (do that: 0.3h). Gioi han noi
    # <= 0.6h moi ben: o trang mo nang khe giua 2 tu co khi chi ~0.2h, khong
    # gioi han thi tu ke ben "nuot" luon tu bi sot (do that: "personnes").
    reach = max(2, int(INK_EXTEND_MAX * h))
    while True:
        lo, hi = x1, min(right_lim, x1 + gap + 1)
        if hi <= lo:
            break
        cols = np.nonzero(ink[by0:by1, lo:hi].any(axis=0))[0]
        if cols.size == 0:
            break
        # chay toi het cum net lien ke
        nx = lo + int(cols[-1]) + 1
        if nx <= x1:
            break
        x1 = min(nx, int(box[2]) + reach)
        if x1 >= int(box[2]) + reach:
            break
    while True:
        lo, hi = max(left_lim, x0 - gap - 1), x0
        if hi <= lo:
            break
        cols = np.nonzero(ink[by0:by1, lo:hi].any(axis=0))[0]
        if cols.size == 0:
            break
        nx = lo + int(cols[0])
        if nx >= x0:
            break
        x0 = max(nx, int(box[0]) - reach)
        if x0 <= int(box[0]) - reach:
            break
    return (x0, y0, x1, y1)


def find_ink_gaps(ink, lines, x_range=None):
    """Tim vung CO MUC trong dong chu ma KHONG thuoc tu nao da doc.

    Loi nguy hiem nhat cua OCR la bo sot ca 1 tu: khong co chu nao de to
    vang nen nguoi doc khong bao gio biet (do that 2026-11-22: trang
    tieng Phap mo nang 200 dpi, tu "personnes" dau dong bi mat im lang).
    Ham nay nhin thang vao diem anh: trong dai cao cua moi dong, xoa het
    vung cua MOI tu da doc (ca cac dong khac), con lai cum muc du lon o
    dau dong / giua 2 tu / cuoi dong -> do la chu bi bo sot.

    ink: mang bool (True = muc), cung toa do voi bbox.
    lines: list cac dong, moi dong = list bbox (x0, y0, x1, y1) theo x.
    x_range: (x_trai, x_phai) cua khoi chu; mac dinh = bien cua cac tu.
    Tra ve list (chi_so_dong, vi_tri_chen, (x0, y0, x1, y1)).
    """
    import numpy as np

    if ink is None or not lines:
        return []
    H, W = ink.shape
    rest = ink.copy()
    # Hop tu cua Tesseract hay HUT chu cuoi/dau (do that 2026-11-23, trang
    # tieng Phap SACH, serif: hop "par" dung o x=1475 trong khi net "r" toi
    # 1490; "sept", "jours" tuong tu) -> phan net do bi tuong la "chu bi
    # sot" (bao dong gia + chen rac "ar,", "ot."). Noi hop ra theo net DINH
    # LIEN (khe <= 0.18h = khe giua 2 chu cai; khe giua 2 tu >= ~0.3h) roi
    # moi tim vung sot.
    orig_lines = [sorted(ln, key=lambda b: b[0]) for ln in lines]
    lines = [[_extend_box_to_ink(ink, b, ln) for b in ln] for ln in orig_lines]
    allb = [b for ln in lines for b in ln]
    if not allb:
        return []
    for x0, y0, x1, y1 in allb:
        rest[max(0, int(y0) - 1) : int(y1) + 2, max(0, int(x0) - 1) : int(x1) + 2] = False
    if x_range is None:
        x_range = (min(b[0] for b in allb), max(b[2] for b in allb))
    X0, X1 = int(x_range[0]), int(x_range[1])
    out = []
    for li, ln in enumerate(lines):
        if not ln:
            continue
        order = sorted(range(len(ln)), key=lambda i: ln[i][0])
        ln = [ln[i] for i in order]
        oln = [orig_lines[li][i] for i in order]
        hs = sorted(int(b[3]) - int(b[1]) for b in ln)
        h = max(6, hs[len(hs) // 2])
        # (gx0, gx1) theo hop DA NOI (de quyet co vung sot khong); (ox0, ox1)
        # theo hop GOC cua Tesseract: vung sot cham bien hop da noi thi tra
        # bbox toi bien goc - doc lai ca tu, khong cat doi (do that: cat
        # doi "personnes" -> doc ra rac).
        gaps = [(X0, int(ln[0][0]), 0, [ln[0]], X0, int(oln[0][0]))]
        for i in range(len(ln) - 1):
            gaps.append(
                (
                    int(ln[i][2]),
                    int(ln[i + 1][0]),
                    i + 1,
                    [ln[i], ln[i + 1]],
                    int(oln[i][2]),
                    int(oln[i + 1][0]),
                )
            )
        gaps.append((int(ln[-1][2]), X1, len(ln), [ln[-1]], int(oln[-1][2]), X1))
        for gx0, gx1, pos, near, ox0, ox1 in gaps:
            pad = max(2, int(0.15 * h))
            ax0, ax1 = max(0, gx0 + pad), min(W, gx1 - pad)
            if ax1 - ax0 < INK_GAP_MIN_W * h:
                continue
            ny0 = min(int(b[1]) for b in near)
            ny1 = max(int(b[3]) for b in near)
            nh = max(1, ny1 - ny0)
            # Chi lay phan giua dai dong: dau mu / chan chu cua dong ke ben
            # khong bi tinh nham la chu bi sot.
            by0 = max(0, ny0 + int(0.2 * nh))
            by1 = min(H, ny1 - int(0.2 * nh))
            if by1 <= by0:
                continue
            reg = rest[by0:by1, ax0:ax1]
            colsum = reg.sum(axis=0)
            xs = np.nonzero(colsum)[0]
            if xs.size == 0:
                continue
            # Gom cot co muc thanh cum (khe <= 0.25h van tinh 1 cum).
            runs, s, prev = [], xs[0], xs[0]
            for x in xs[1:]:
                if x - prev > max(2, int(0.25 * h)):
                    runs.append((s, prev))
                    s = x
                prev = x
            runs.append((s, prev))
            for rx0, rx1 in runs:
                wid = rx1 - rx0 + 1
                area = int(colsum[rx0 : rx1 + 1].sum())
                if wid >= INK_GAP_MIN_W * h and area >= INK_GAP_MIN_AREA * h * h:
                    bx0, bx1 = ax0 + int(rx0), ax0 + int(rx1) + 1
                    if bx0 - ax0 <= 2 and ox0 < gx0:
                        bx0 = max(ox0, 0)
                    if ax1 - bx1 <= 2 and ox1 > gx1:
                        bx1 = min(ox1, W)
                    out.append((li, pos, (bx0, ny0, bx1, ny1)))
    return out


INK_GAP_MAX_REREAD = 25  # trang that nhieu nhat do duoc tren bench chu: xem REPORT fix44
INK_GAP_MIN_MEAN_CONF = 60.0
INK_GAP_MIN_WORD_CONF = 30.0


MISSING_LINE_MIN_MEAN_CONF = 60.0  # nhu INK_GAP_MIN_MEAN_CONF: duoi muc nay coi la rac
MISSING_LINE_MIN_WORDS = 2


def recover_missing_lines(words, views, flag_conf=CROSSCHECK_FLAG_CONF):
    """TRIAGE3 (CI wintest #5, fr Times 200 dpi mo nang): luot CHINH (quyet dinh bo cuc)
    bo sot NGUYEN 1 doan, cac view phu (xam / mo hinh tot) doc duoc - bo phieu chi sua tu
    DA CO nen doan bien mat im lang. Dong cua view phu KHONG chong (doc lan ngang) len tu
    nao cua luot chinh -> them vao, MOI tu to vang (conf <= flag_conf). Chan rac: >= 2 tu
    co chu/so, tin cay TB >= MISSING_LINE_MIN_MEAN_CONF, cao 0.5-2x dong chuan; view uu
    tien theo thu tu truyen vao; 2 view cung 1 dong -> lay 1. Khoa dong: chen ngay SAU
    dong luot chinh gan nhat phia tren (giu thu tu doc). Tra (words, so dong them)."""
    if not words or not views:
        return words, 0

    def _lines(ws):
        d = {}
        for w in ws:
            d.setdefault(w["key"], []).append(w)
        out = []
        for k, lw in d.items():
            bb = (min(w["bbox"][0] for w in lw), min(w["bbox"][1] for w in lw),
                  max(w["bbox"][2] for w in lw), max(w["bbox"][3] for w in lw))
            out.append((k, bb, lw))
        return out

    prim = _lines(words)
    hs = sorted(bb[3] - bb[1] for _k, bb, _lw in prim if bb[3] > bb[1])
    if not hs:
        return words, 0
    lh = hs[len(hs) // 2]

    def _hits(bb, boxes):
        for b in boxes:
            ov_y = min(bb[3], b[3]) - max(bb[1], b[1])
            ov_x = min(bb[2], b[2]) - max(bb[0], b[0])
            if ov_y > 0.3 * min(bb[3] - bb[1], b[3] - b[1]) and ov_x > 0:
                return True
        return False

    taken = [w["bbox"] for w in words]
    added_n = 0
    extra = []
    for vws in views:
        for _k, bb, lw in sorted(_lines(vws), key=lambda t: t[1][1]):
            real = [w for w in lw if any(c.isalnum() for c in str(w.get("text", "")))]
            if len(real) < MISSING_LINE_MIN_WORDS:
                continue
            h = bb[3] - bb[1]
            if not (0.5 * lh <= h <= 2.0 * lh):
                continue
            cs = [float(w["conf"]) for w in real if float(w["conf"]) >= 0]
            if not cs or sum(cs) / len(cs) < MISSING_LINE_MIN_MEAN_CONF:
                continue
            if any(_hits(w["bbox"], taken) for w in lw):
                continue
            above = [p for p in prim if p[1][3] <= bb[1] + 0.3 * h]
            base = max(above, key=lambda p: (p[1][3], p[1][1]))[0] if above else (0, 0, 0)
            key = tuple(base) + (900 + added_n,)
            for w in sorted(lw, key=lambda w: w["bbox"][0]):
                nw = dict(w)
                nw["key"] = key
                nw["conf"] = min(flag_conf, max(float(w["conf"]), 1.0))
                nw["crosscheck"] = ("(dong bi sot)", str(w.get("text", "")))
                nw["ink_gap"] = True
                extra.append(nw)
                taken.append(w["bbox"])
            added_n += 1
    if not added_n:
        return words, 0
    log_event("INFO", "E-OCR-02", f"Lay lai {added_n} dong luot chinh bo sot (to vang)")
    return list(words) + extra, added_n


UNREAD_ROW_MIN_W = 4.0  # dong muc bi sot phai rong >= 4 x chieu cao dong (1 dong chu, khong phai 1 vet)
UNREAD_ROW_MIN_PARTS = 3  # >= 3 cum muc co kich thuoc chu
UNREAD_ROW_MAX_REREAD = 8  # nhieu hon -> trang hinh/hoa van, khong doc lai


def find_unread_rows(ink, line_boxes, lh):
    """MINORFIX-B (A1 bench, en Arial mo nang 200 dpi): Tesseract (MOI view) bo NGUYEN
    1 dong chu nam GIUA 2 dong da doc - recover_missing_lines (can 1 view doc duoc) va
    find_ink_gaps (chi tim trong dong) deu khong thay -> mat ca dong IM LANG.
    Tim HANG muc co kich thuoc chu NGOAI moi khung dong da doc, trong vung chu cua trang.
    ink: mang bool (True = muc). Tra list (x0, y0, x1, y1)."""
    import numpy as np

    try:
        import cv2
    except Exception:  # noqa: BLE001
        return []
    if ink is None or not line_boxes or lh <= 0:
        return []
    H, W = ink.shape
    m = ink.astype(np.uint8)
    pad = max(2, int(0.08 * lh))
    for x0, y0, x1, y1 in line_boxes:
        m[max(0, int(y0) - pad) : int(y1) + pad + 1, max(0, int(x0) - pad) : int(x1) + pad + 1] = 0
    X0 = max(0, int(min(b[0] for b in line_boxes) - lh))
    X1 = min(W, int(max(b[2] for b in line_boxes) + lh))
    Y0 = max(0, int(min(b[1] for b in line_boxes) - 2 * lh))
    Y1 = min(H, int(max(b[3] for b in line_boxes) + 2 * lh))
    m[:Y0, :] = 0
    m[Y1:, :] = 0
    m[:, :X0] = 0
    m[:, X1:] = 0
    n, _lab, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    parts = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if h > 1.6 * lh or h < 0.25 * lh or w > 15 * lh or a < 0.02 * lh * lh:
            continue
        parts.append([x, y, x + w, y + h, 1])
    parts.sort(key=lambda r: (r[0], r[1]))
    rows = []
    for r in parts:
        for g in rows:
            vo = min(g[3], r[3]) - max(g[1], r[1])
            gap = max(r[0] - g[2], g[0] - r[2], 0)
            if vo > 0.4 * min(g[3] - g[1], r[3] - r[1]) and gap < 2.0 * lh:
                g[0], g[1], g[2], g[3] = min(g[0], r[0]), min(g[1], r[1]), max(g[2], r[2]), max(g[3], r[3])
                g[4] += 1
                break
        else:
            rows.append(list(r))
    out = []
    for g in rows:
        h = g[3] - g[1]
        if g[2] - g[0] < UNREAD_ROW_MIN_W * lh or g[4] < UNREAD_ROW_MIN_PARTS:
            continue
        if not (0.5 * lh <= h <= 2.0 * lh):
            continue
        out.append(tuple(g[:4]))
    return sorted(out, key=lambda b: b[1])


def recover_unread_rows(img, gray, words, tess_lang, best_dir, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doc lai cac dong muc bi bo sot NGUYEN DONG (find_unread_rows) bang PSM 7 va chen
    vao dung thu tu doc, MOI tu to vang (khong bao gio im lang). Doc ra rac / tin cay
    thap -> khong chen (vung do giu nguyen anh goc; flag_unread_ink bao o muc trang).
    Tra (words, so dong lay lai)."""
    import numpy as np

    if not words:
        return words, 0
    d = {}
    for w in words:
        d.setdefault(w["key"], []).append(w)
    lines = []
    for k, lw in d.items():
        lines.append((k, (min(w["bbox"][0] for w in lw), min(w["bbox"][1] for w in lw),
                          max(w["bbox"][2] for w in lw), max(w["bbox"][3] for w in lw))))
    hs = sorted(bb[3] - bb[1] for _k, bb in lines if bb[3] > bb[1])
    if len(hs) < 2:
        return words, 0
    lh = float(hs[len(hs) // 2])
    src = gray if gray is not None and getattr(gray, "size", None) == img.size else img
    arr = np.asarray(src.convert("L"))
    try:
        import cv2

        _t, bw = cv2.threshold(arr, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        ink = bw > 0
    except Exception:  # noqa: BLE001
        ink = arr < 128
    rows = find_unread_rows(ink, [bb for _k, bb in lines], lh)
    if not rows:
        return words, 0
    if len(rows) > UNREAD_ROW_MAX_REREAD:
        log_event("INFO", "E-OCR-02", f"{len(rows)} hang muc ngoai dong - qua nhieu (hinh?), khong doc lai")
        return words, 0
    from PIL import Image as _Image

    W, H = src.size
    lab_src = (ink * 255).astype(np.uint8)
    extra = []
    n_add = 0
    for x0, y0, x1, y1 in rows:
        p = max(8, int(0.5 * lh))
        e = int(0.35 * lh)
        # Trang nghieng: khung dong ben canh da che mat phan dau chu (b, d, h) cua hang
        # nay. Lay cum muc GOC trong cua so noi rong, chi giu cum co TAM nam trong hang
        # (chu cua hang nay ca phan dau/duoi), bo cum cua dong tren/duoi -> nen trang.
        cx0, cy0, cx1, cy1 = max(0, x0 - p), max(0, y0 - e), min(W, x1 + p), min(H, y1 + e)
        try:
            import cv2

            win = lab_src[cy0:cy1, cx0:cx1]
            nn, lab, st, _c = cv2.connectedComponentsWithStats(win, connectivity=8)
            keep = np.zeros(win.shape, bool)
            for i in range(1, nn):
                if y0 <= st[i][1] + st[i][3] / 2.0 + cy0 <= y1:
                    keep |= lab == i
            keep = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            piece = np.where(keep, arr[cy0:cy1, cx0:cx1], 255).astype(np.uint8)
        except Exception:  # noqa: BLE001
            piece = arr[max(0, y0 - 2):min(H, y1 + 3), cx0:cx1]
            cy0 = max(0, y0 - 2)
        crop = _Image.new("L", (piece.shape[1] + 2 * p, piece.shape[0] + 2 * p), 255)
        crop.paste(_Image.fromarray(piece), (p, p))
        best = None
        # Do that (MINORFIX-B, Tesseract 5.5.4): anh trang da phong to 2x truoc OCR -> PSM 7
        # tren hang cao 40 px tra RONG (thu nho 0.6 van rong, 0.35-0.55 doc dung ca dong).
        # Thu hang cao ~20 px, ~14 px roi nguyen co.
        scales = []
        for s in (min(1.0, 20.0 / lh), min(1.0, 14.0 / lh), 1.0):
            if s not in scales:
                scales.append(s)
        for s, td in [(s, td) for s in scales for td in ((None, best_dir) if best_dir else (None,))]:
            img_s = crop if s == 1.0 else crop.resize((max(1, round(crop.width * s)), max(1, round(crop.height * s))), _Image.LANCZOS)
            try:
                cand = [c for c in _tess_words(img_s, tess_lang, 7, td) if c["text"].strip()]
            except Exception as ex:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Doc lai dong bi sot loi: {ex}")
                continue
            if s != 1.0:
                cand = [dict(c, bbox=tuple(v / s for v in c["bbox"])) for c in cand]
            real = [c for c in cand if any(ch.isalnum() for ch in c["text"])]
            cs = [float(c["conf"]) for c in real if float(c["conf"]) >= 0]
            mean = sum(cs) / len(cs) if cs else 0.0
            if len(real) >= MISSING_LINE_MIN_WORDS and (best is None or mean > best[0]):
                best = (mean, cand)
            if best and best[0] >= INK_GAP_MIN_MEAN_CONF:
                break
        if best is None or best[0] < INK_GAP_MIN_MEAN_CONF:
            log_event("INFO", "E-OCR-02", f"Hang muc ngoai dong y={y0}-{y1}: doc lai khong ra chu tin cay, giu anh goc")
            continue
        cand = best[1]
        above = [ln for ln in lines if ln[1][3] <= y0 + 0.3 * (y1 - y0)]
        base = max(above, key=lambda ln: (ln[1][3], ln[1][1]))[0] if above else (0, 0, 0)
        key = tuple(base) + (950 + n_add,)
        for c in sorted(cand, key=lambda c: c["bbox"][0]):
            bx0, by0, bx1, by1 = c["bbox"]
            nw = {
                "text": c["text"],
                "conf": min(flag_conf, max(float(c["conf"]), 1.0)),
                "bbox": (bx0 - p + cx0, by0 - p + cy0, bx1 - p + cx0, by1 - p + cy0),
                "key": key,
                "crosscheck": ("(dong bi sot)", c["text"]),
                "ink_gap": True,
            }
            extra.append(nw)
        n_add += 1
    if not n_add:
        return words, 0
    log_event("INFO", "E-OCR-02", f"Lay lai {n_add} dong chu ma moi cach doc deu bo sot (to vang)")
    return list(words) + extra, n_add


def _recover_ink_gaps(img, gray, words, tess_lang, best_dir, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doc lai cac vung muc bi bo sot (find_ink_gaps) va chen tu doc duoc
    vao dung dong, LUON to vang. Doc lai khong ra chu -> to vang tu ke
    ben de nguoi doc biet cho do co chu bi thieu. Tra ve (words, so_vung)."""
    import numpy as np

    if not words:
        return words, 0
    ink = np.asarray(img.convert("L")) < 128
    keys = sorted({w["key"] for w in words})
    by_key = {k: [w for w in words if w["key"] == k] for k in keys}
    lines = [[w["bbox"] for w in by_key[k]] for k in keys]
    gaps = find_ink_gaps(ink, lines)
    if not gaps:
        return words, 0
    if len(gaps) > INK_GAP_MAX_REREAD:
        # fix44: qua nhieu "vung muc bi sot" = trang co hinh/hoa van (bia
        # sach), khong phai chu bi sot. Do that tren bia sach cua user: 68
        # vung, doc lai 68 lan (+80 s) chen rac "TTY AT A AAT" vao ban dich.
        # Chi to vang canh cho do (khong doc lai, khong chen chu).
        for li, _pos, (x0, _y0, x1, _y1) in gaps:
            lw = sorted(by_key[keys[li]], key=lambda w: w["bbox"][0])
            left = [w for w in lw if w["bbox"][2] <= x0 + 2]
            right = [w for w in lw if w["bbox"][0] >= x1 - 2]
            for nb in ([left[-1]] if left else []) + ([right[0]] if right else []):
                nb["conf"] = min(float(nb.get("conf", flag_conf)), flag_conf)
                nb.setdefault("crosscheck", ("(canh cho bi sot)",))
                nb["ink_gap"] = True
        return words, len(gaps)
    src = gray if gray is not None and getattr(gray, "size", None) == img.size else img
    W, H = src.size
    added = []
    n_clip = 0
    for li, _pos, (x0, y0, x1, y1) in gaps:
        key = keys[li]
        lw = sorted(by_key[key], key=lambda w: w["bbox"][0])
        # Le ngang rong (Tesseract can khoang trang quanh chu), le doc HEP:
        # le doc rong lot ca dong tren/duoi vao -> PSM 7 khong doc ra gi
        # (do that tren trang tieng Phap mo nang).
        p = max(8, int(0.3 * (y1 - y0)))
        pv = 3
        if _gap_is_clipped_letter(src, (x0, y0, x1, y1), lw, tess_lang, best_dir, p, pv):
            n_clip += 1
            continue
        ox, oy = max(0, x0 - p), max(0, y0 - pv)
        got = []
        try:
            crop = src.crop((ox, oy, min(W, x1 + p), min(H, y1 + pv)))
            cand = [c for c in _tess_words(crop, tess_lang, 7, best_dir) if c["text"].strip()]
            # fix44: vung doc lai ra toan chu tin cay thap = hinh ve/hoa van,
            # khong phai chu -> khong chen (chen rac lam hong ban dich).
            if cand and (
                sum(float(c["conf"]) for c in cand) / len(cand) < INK_GAP_MIN_MEAN_CONF
                or min(float(c["conf"]) for c in cand) < INK_GAP_MIN_WORD_CONF
            ):
                cand = []
            for c in cand:
                if not any(ch.isalnum() for ch in c["text"]):
                    continue
                cx0, cy0, cx1, cy1 = c["bbox"]
                bb = (cx0 + ox, cy0 + oy, cx1 + ox, cy1 + oy)
                # Chi nhan chu nam TRONG vung bi sot (khong lay lai tu ke ben
                # da co - le cat rong co the chua 1 phan tu canh do).
                mid = (bb[0] + bb[2]) / 2
                if not (x0 - p / 2 <= mid <= x1 + p / 2):
                    continue
                if any(_iou(bb, w["bbox"]) > 0.3 for w in lw):
                    continue
                got.append(
                    {
                        "text": c["text"],
                        "conf": min(flag_conf, max(float(c["conf"]), 1.0)),
                        "bbox": bb,
                        "key": key,
                        "crosscheck": ("(bo sot)", c["text"]),
                        "ink_gap": True,
                    }
                )
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Doc lai vung muc bi sot loi: {e}")
        if got:
            added.extend(got)
            continue
        # Khong doc ra: to vang tu sat ben trai/phai vung bi sot.
        left = [w for w in lw if w["bbox"][2] <= x0 + 2]
        right = [w for w in lw if w["bbox"][0] >= x1 - 2]
        for nb in ([left[-1]] if left else []) + ([right[0]] if right else []):
            nb["conf"] = min(float(nb.get("conf", flag_conf)), flag_conf)
            nb.setdefault("crosscheck", ("(canh cho bi sot)",))
            nb["ink_gap"] = True
    return words + added, len(gaps) - n_clip


# fix45 final S3 (do that p3d syn_cjk_zh, Tesseract-only; raw: S3/probe/
# dbg_words.log, dbg_reread.log): tieu de CJK chu cao 62 px (16 pt @300 dpi)
# "第三章免疫球蛋白": 4 view doc "蛋白"(1 tu, khung lech) / "蛋"+"日" / "蛋"+"日" /
# "委"+"日" -> bo phieu ra "球日" (mat "蛋", "白"->"日"); dong chu thich: luot
# chinh bo sot "图" dau dong ma 3 view kia deu co -> vote_words khong them tu
# chi co o view phu -> mat chu. Cach goc: dong CJK "dang ngo" (chu qua to, co
# tu lech/bo sot/tin cay thap) duoc doc lai CA DONG (PSM 7) o co chu chuan,
# khung cat toi HET MUC thuc cua dong (_cjk_line_ink_span), bang 2 cach doc
# doc lap; 2 cach KHOP NHAU (bo dau cach) -> thay dong, chu khac ban cu LUON to
# vang; KHONG khop -> giu ban cu, dong chu qua to thi to vang ca dong (khong
# bao gio im lang).

CJK_TESS_LANGS = ("chi_sim", "chi_tra", "jpn", "kor")
CJK_GLYPH_MAX = 48  # px: chu CJK cao hon -> doc lai o co CJK_GLYPH_TARGET
CJK_GLYPH_TARGET = 36
CJK_GLYPH_TARGET2 = 28  # co thu 2 khi 2 cach doc o co chuan khong khop
CJK_LINE_REREAD_MAX = 60  # so dong doc lai toi da / cot (chan trang hinh ve)


def _is_cjk_tess(tess_lang):
    return any(lg in CJK_TESS_LANGS for lg in str(tess_lang or "").split("+"))


def _cjk_core(text):
    return "".join(ch for ch in (text or "") if not ch.isspace())


CJK_SPAN_GAP = 0.8  # x chieu cao chu: khe trang dai hon -> het dong (ngung noi rong)
CJK_SPAN_MAX = 3.0  # x chieu cao chu: noi rong toi da moi phia


def _cjk_line_ink_span(dark, x0, x1, h, blockers):
    """Mo rong [x0, x1) cua 1 dong toi HET MUC thuc cua dong.

    dark: mang bool (cot x hang) cua dai dong (True = diem muc). Do that
    syn_cjk_zh (S3/probe/dbg_reread.log): chu "图" dau chu thich bi luot chinh
    bo sot nam o x=253..288, tu dau tien doc duoc ("3.1") o x=302; le co dinh
    1 chieu cao chu (39 px) cat "图" lam doi -> ca 2 cach doc deu ra "习".
    Noi rong tung cot co muc, dung khi gap khe trang > CJK_SPAN_GAP x h (khe
    giua cac chu/cum trong 1 dong luon hep hon), khong qua CJK_SPAN_MAX x h va
    KHONG BAO GIO vuot qua tu cua dong khac nam ngang hang (cot ben canh)."""
    W = dark.shape[1]
    ink = dark.sum(axis=0) >= 2  # >= 2 diem: bo hat nhieu 1 diem
    gap_max = max(4, int(CJK_SPAN_GAP * h))
    reach = max(8, int(CJK_SPAN_MAX * h))
    lim_l = max([0, x0 - reach] + [b1 for b0, b1 in blockers if b1 <= x0])
    lim_r = min([W, x1 + reach] + [b0 for b0, b1 in blockers if b0 >= x1])
    nx0, blank, x = x0, 0, x0 - 1
    while x >= lim_l:
        if ink[x]:
            nx0, blank = x, 0
        else:
            blank += 1
            if blank > gap_max:
                break
        x -= 1
    nx1, blank, x = x1, 0, x1
    while x < lim_r:
        if ink[x]:
            nx1, blank = x + 1, 0
        else:
            blank += 1
            if blank > gap_max:
                break
        x += 1
    return nx0, nx1


def _reread_cjk_lines(img, gray, words, tess_lang, best_dir, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doc lai ca dong CJK dang ngo (xem ghi chu tren). Tra ve (words, so_dong_sua,
    so_dong_to_vang)."""
    import difflib

    import numpy as np
    from PIL import Image as _Image

    if not words or not _is_cjk_tess(tess_lang):
        return words, 0, 0
    src = gray if gray is not None and getattr(gray, "size", None) == img.size else img
    src = src.convert("L")
    src_arr = np.asarray(src)
    W, H = src.size
    by_key = {}
    for w in words:
        by_key.setdefault(w["key"], []).append(w)
    out, n_fix, n_flag, n_done = [], 0, 0, 0
    for key in sorted(by_key, key=lambda k: tuple(str(x) for x in k)):
        lw = sorted(by_key[key], key=lambda w: w["bbox"][0])
        hs = sorted(int(w["bbox"][3]) - int(w["bbox"][1]) for w in lw)
        h = max(6, hs[len(hs) // 2])
        large = h > CJK_GLYPH_MAX
        susp = large or any(
            ("crosscheck" in w) or w.get("ink_gap") or (0 <= float(w.get("conf", 0)) < 60) for w in lw
        )
        if not susp or n_done >= CJK_LINE_REREAD_MAX:
            out.extend(lw)
            continue
        n_done += 1
        x0 = min(int(w["bbox"][0]) for w in lw)
        x1 = max(int(w["bbox"][2]) for w in lw)
        y0 = int(sorted(int(w["bbox"][1]) for w in lw)[len(lw) // 2])
        y1 = int(sorted(int(w["bbox"][3]) for w in lw)[len(lw) // 2])
        # Le doc hep (khong lot dong tren/duoi); le ngang = toi het muc thuc cua
        # dong (chu bi bo sot dau/cuoi dong nam o day - xem _cjk_line_ink_span),
        # cong them 1/4 chu, roi dan len nen TRANG rong.
        pv = max(2, int(0.12 * h))
        cy0, cy1 = max(0, y0 - pv), min(H, y1 + pv)
        blockers = [
            (int(o["bbox"][0]), int(o["bbox"][2]))
            for o in words
            if o["key"] != key
            and min(int(o["bbox"][3]), y1) - max(int(o["bbox"][1]), y0) > 0.5 * (y1 - y0)
        ]
        try:
            dark = src_arr[cy0:cy1] < 128
            x0, x1 = _cjk_line_ink_span(dark, x0, x1, h, blockers)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Do muc dong CJK loi: {e}")
        ph = max(4, h // 4)
        cx0, cx1 = max(0, x0 - ph), min(W, x1 + ph)
        crop0 = src.crop((cx0, cy0, cx1, cy1))
        old_core = _cjk_core("".join(w["text"] for w in lw))
        # Chu to: thu co chu chuan, 2 cach doc khong khop -> thu them 1 co nho
        # hon (Tesseract nhay voi co chu/le - do that S3/probe/measure_*.log).
        # Le TRANG rong ~1 chu (le thuc chi 1/4 chu - phan con lai la nen trang
        # tong hop, khong lay muc cua vung ben canh).
        targets = (CJK_GLYPH_TARGET, CJK_GLYPH_TARGET2) if large else (None,)
        reads, cores, agree, s, pad = [], [], False, 1.0, 10
        for tgt in targets:
            s = tgt / h if tgt else 1.0
            crop = crop0
            if s != 1.0:
                crop = crop0.resize((max(1, int(crop0.width * s)), max(1, int(crop0.height * s))), _Image.LANCZOS)
            pad = max(10, int(tgt or h))
            canvas = _Image.new("L", (crop.width + 2 * pad, crop.height + 2 * pad), 255)
            canvas.paste(crop, (pad, pad))
            reads = []
            try:
                views = [(canvas, None)]
                if best_dir:
                    views.append((canvas, best_dir))
                else:  # khong co mo hinh tot: anh nhi phan lam cach doc thu 2
                    views.append((canvas.point(lambda v: 0 if v < 128 else 255), None))
                for im_v, td in views:
                    reads.append([r for r in _tess_words(im_v, tess_lang, 7, td) if r["text"].strip()])
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Doc lai dong CJK loi: {e}")
                reads = []
            cores = [_cjk_core("".join(r["text"] for r in rd)) for rd in reads]
            agree = len(cores) == 2 and bool(cores[0]) and cores[0] == cores[1]
            if agree or not reads:
                break
        # Khong bao gio nhan ban lam MAT chu (so chu/so/ky tu Han it hon ban cu).
        n_old = sum(ch.isalnum() for ch in old_core)
        n_new = sum(ch.isalnum() for ch in cores[0]) if cores else 0
        if agree and cores[0] != old_core and n_new >= n_old:
            sm = difflib.SequenceMatcher(a=old_core, b=cores[0], autojunk=False)
            changed = set()
            for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
                if tag != "equal":
                    changed.update(range(j1, max(j2, j1 + 1)))
            pos, new_words = 0, []
            for r in reads[0]:
                t = r["text"].strip()
                rng = set(range(pos, pos + len(_cjk_core(t))))
                pos += len(_cjk_core(t))
                a, b, c, d = r["bbox"]
                bb = (
                    int((a - pad) / s) + cx0,
                    int((b - pad) / s) + cy0,
                    int((c - pad) / s) + cx0,
                    int((d - pad) / s) + cy0,
                )
                nw = {"text": t, "conf": float(r["conf"]), "bbox": bb, "key": key}
                if rng & changed:
                    nw["conf"] = min(flag_conf, max(float(r["conf"]), 1.0))
                    nw["crosscheck"] = ("(doc lai ca dong)", old_core, cores[0])
                new_words.append(nw)
            out.extend(new_words)
            n_fix += 1
            log_event(
                "INFO",
                "OCR-CJK",
                f"Doc lai dong CJK (h={h}px, x{s:.2f}): {len(old_core)} -> {len(cores[0])} ky tu, "
                f"{len(changed)} vi tri khac (to vang)",
            )
            continue
        if large and not (agree and cores[0] == old_core):
            # Co chu ngoai vung tin cay cua mo hinh va 2 cach doc khong xac
            # nhan -> to vang CA dong (nguoi doc phai liec lai).
            for w in lw:
                w["conf"] = max(1.0, min(float(w.get("conf", flag_conf)), flag_conf))
                w.setdefault("crosscheck", ("(chu qua to, chua xac nhan)",))
            n_flag += 1
        out.extend(lw)
    return out, n_fix, n_flag


# Chu cai ma chu HOA va chu thuong gan nhu CUNG HINH, chi khac CHIEU CAO
# (c/C, o/O, s/S, ...) hoac chi khac dau cham (j/J). Tesseract doan hoa/
# thuong cho cac chu nay dua vao ngu canh; khi tu dung MOT MINH dau dong
# (khong co chu khac cung dong de so chieu cao) no hay doan sai.
# Do that CI run #34 (Tesseract 5.5, Times New Roman tren Windows): tu
# cuoi cau "jour." bi xuong dong, nam rieng 1 dong -> CA 4 cach doc deu ra
# "Jour." (conf 96), khong bi to vang. Net muc thi ro rang: than chu "j"
# bat dau dung o chieu cao chu thuong (x-height), cham tach rieng o tren.
CASE_AMBIG_LETTERS = set("cjosuvwxz")
CASE_LOWER_TOL = 0.18  # than chu dau THAP hon dinh chu thuong <= 0.18 x-height ...
CASE_LOWER_UP = 0.10  # ... hoac CAO hon <= 0.10 x-height -> chu thuong
CASE_UPPER_MIN = 0.30  # than chu dau cao hon dinh chu thuong >= 0.30 x-height -> HOA
_X_HEIGHT_LETTERS = set("acemnorsuvwxz")
_TALL_LETTERS = set("bdfhklt")


def _components(mask):
    """Gan nhan thanh phan lien thong (8 lan can) tren mang bool nho.
    Tra ve list (x0, y0, x1, y1, so_diem) - x1/y1 la bien NGOAI."""
    try:
        import cv2 as _cv2  # co trong goi tu v1.6.6 (RapidOCR)

        n, _lab, st, _c = _cv2.connectedComponentsWithStats(mask.astype("uint8"), connectivity=8)
        return [
            (int(x), int(y), int(x + w), int(y + h), int(a)) for x, y, w, h, a in st[1:n].tolist()
        ]
    except Exception as _sd_e:  # noqa: BLE001 - khong co cv2 -> tu gan nhan (anh rat nho)
        _sd_note("ocr_engine._components", _sd_e)
    H, W = mask.shape
    seen = [[False] * W for _ in range(H)]
    m = mask.tolist()
    out = []
    for y in range(H):
        for x in range(W):
            if not m[y][x] or seen[y][x]:
                continue
            stack = [(y, x)]
            seen[y][x] = True
            x0 = x1 = x
            y0 = y1 = y
            a = 0
            while stack:
                cy, cx = stack.pop()
                a += 1
                x0, x1, y0, y1 = min(x0, cx), max(x1, cx), min(y0, cy), max(y1, cy)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < H and 0 <= nx < W and m[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = True
                            stack.append((ny, nx))
            out.append((x0, y0, x1 + 1, y1 + 1, a))
    return out


_LETTER_DIGIT_RE = re.compile(r"^[A-Za-z][0-9]{1,3}$")


def letter_digit_case_evidence(ink, bbox, text):
    """'C2' / 'c2': chu cai dau HOA hay thuong? So chieu cao than chu cai voi chieu
    cao trung binh cac CHU SO trong cung tu (chu so cao bang chu hoa). Tra "upper",
    "lower" hoac None (khong du bang chung)."""
    if not _LETTER_DIGIT_RE.match(text or ""):
        return None
    x0, y0, x1, y1 = (int(v) for v in bbox)
    H, W = ink.shape
    h = y1 - y0
    if h < 6:
        return None
    ya, yb = max(0, y0 - int(0.3 * h)), min(H, y1 + 2)
    xa, xb = max(0, x0 - 2), min(W, x1 + 2)
    sub = ink[ya:yb, xa:xb]
    if sub.size == 0 or not sub.any():
        return None
    comps = _components(sub)
    if not comps:
        return None
    big = max(c[3] - c[1] for c in comps)
    bodies = sorted((c for c in comps if (c[3] - c[1]) >= 0.35 * big), key=lambda c: c[0])
    nd = len(text) - 1
    if len(bodies) != 1 + nd:
        return None  # dinh net / vo net -> khong do
    lt = bodies[0]
    digs = bodies[1:]
    dh = sorted(c[3] - c[1] for c in digs)[len(digs) // 2]
    dtop = sorted(c[1] for c in digs)[len(digs) // 2]
    dbot = sorted(c[3] for c in digs)[len(digs) // 2]
    if dh < 5:
        return None
    lh_ = lt[3] - lt[1]
    # chu cai phai dung cung dong ke chan voi chu so
    if abs(lt[3] - dbot) > 0.2 * dh:
        return None
    r = lh_ / float(dh)
    if r >= 0.88 and lt[1] - dtop <= 0.12 * dh:
        return "upper"
    if r <= 0.78 and lt[1] - dtop >= 0.2 * dh:
        return "lower"
    return None


def initial_case_evidence(ink, bbox, text):
    """Do net muc: chu cai DAU cua tu la HOA hay thuong?

    So dinh than chu dau (thanh phan lien thong lon nhat ben trai, bo dau
    cham/dau thanh tach rieng) voi dinh cac chu thuong khong co net len
    (o, u, r, ...) trong CHINH tu do. Tra ve "lower", "upper" hoac None
    (khong du bang chung - khong dung den chu)."""
    import numpy as np

    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 3 or text[0].lower() not in CASE_AMBIG_LETTERS:
        return None
    rest = text[1:]
    n_x = sum(1 for ch in rest if ch in _X_HEIGHT_LETTERS)
    n_tall = sum(1 for ch in rest if ch in _TALL_LETTERS or ch.isupper() or ch.isdigit())
    # Can du chu x-height de do dinh chu thuong (khong de net len cua
    # d/l/t lan at): it nhat 2 chu va gap doi so chu cao.
    if n_x < 2 or n_x < 2 * n_tall:
        return None
    x0, y0, x1, y1 = (int(v) for v in bbox)
    H, W = ink.shape
    h = y1 - y0
    # Mo rong len tren de lay ca dinh chu hoa/cham neu hop tu bi cat.
    ya, yb = max(0, y0 - int(0.6 * h)), min(H, y1 + 2)
    xa, xb = max(0, x0 - 2), min(W, x1 + 2)
    sub = ink[ya:yb, xa:xb]
    if sub.size == 0 or not sub.any():
        return None
    comps = _components(sub)
    if len(comps) < 2:
        return None
    big = max(c[3] - c[1] for c in comps)
    # Than chu: thanh phan cao >= 35% chu cao nhat (bo cham, dau, dau cau).
    bodies = sorted((c for c in comps if (c[3] - c[1]) >= 0.35 * big), key=lambda c: c[0])
    if len(bodies) < 2:
        return None
    # Chu bi dut net (scan mo/nhieu): nhieu manh hon so chu cai -> khong do
    # duoc chu dau that (do that: Courier nhoe + nhieu, "O" vo thanh 4 manh).
    if len(bodies) > len(letters) + 1:
        return None
    first = bodies[0]
    # Than chu dau phai nam o dau tu (khong phai vet ban truoc tu).
    if first[0] > 0.25 * (xb - xa):
        return None
    # Dinh / chan chu thuong do bang MAT DO MUC THEO HANG cua phan con lai
    # cua tu (sau chu dau, da bo cham/dau tach roi): hang dau tien (tu tren
    # xuong) co mat do >= 40% hang day nhat = dinh chu thuong (net len cua
    # d/l/t chi la vai cot manh, khong du day); tu duoi len = dong ke chan
    # (net xuong p/g/y cung manh).
    body = sub.copy()
    for c in comps:  # bo cham/dau/dau cau tach roi -> chi con than chu
        if (c[3] - c[1]) < 0.35 * big:
            body[c[1] : c[3], c[0] : c[2]] = False
    dens = body[:, first[2] :].sum(axis=1)
    if dens.max() <= 0:
        return None
    # Dinh chu thuong = hang co BUOC NHAY mat do lon nhat (nhieu chu cung bat
    # dau o do); dong ke chan = buoc giam lon nhat. Net len cua d/l/t, chan
    # chu V nghieng bi dut... chi tao buoc nhay nho (do that tren 19.344
    # mau: nguong "40% hang day nhat" sai o Times nghieng "Valve").
    # Buoc nhay tinh qua 3 hang (dinh chu tron tang dan qua vai hang; thanh
    # ngang chu "e" chi la buoc nhay 1 hang - do that Arial "valve").
    dp = np.concatenate(([0, 0], dens.astype(np.int64), [0, 0, 0]))
    rise = dp[4:] - dp[1:-3]  # rise[y] = dens[y+2] - dens[y-1]
    fall = dp[1:-3] - dp[4:]
    # Vi tri chinh xac: hang DAU TIEN trong cua so buoc nhay co mat do >= 30%
    # hang day sau no (dinh) / hang CUOI con muc day (chan).
    yr = int(np.argmax(rise))
    win = dens[max(0, yr - 1) : yr + 3]
    ref = max(1, int(win.max()))
    xtop = float(max(0, yr - 1) + int(np.flatnonzero(win >= 0.3 * ref)[0]))
    yf = int(np.argmax(fall))
    win = dens[max(0, yf - 1) : yf + 3]
    ref = max(1, int(win.max()))
    base = float(max(0, yf - 1) + int(np.flatnonzero(win >= 0.3 * ref)[-1]) + 1)
    xh = base - xtop
    if xh < 16:  # chu qua nho (< ~8pt o 300 dpi) -> khong du net de ket luan
        return None
    if first[2] - first[0] > 1.6 * xh:  # chu dau dinh lien chu sau -> khong tach duoc
        return None
    if first[3] < base - 0.25 * xh:  # than chu dau khong cham dong ke chan
        return None
    if (first[3] - first[1]) < 0.8 * xh:  # manh vo, khong phai ca than chu
        return None
    d = (xtop - first[1]) / xh  # > 0: chu dau cao hon dinh chu thuong
    # Chu thuong: dinh than chu = dinh chu thuong (chu tron vuot nhe len
    # tren ~3%; nhoe lam lech vai %). Lech len tren > 10% -> khong ket luan
    # (Courier: chu HOA chi cao hon ~36% x-height, nhoe 0.8 px con 0.2).
    if -CASE_LOWER_TOL <= d <= CASE_LOWER_UP:
        return "lower"
    # "j" -> "J" KHONG ket luan: trang nhoe lam cham chu j dinh vao than -> j
    # trong giong chu cao (do that: DejaVu Sans Bold nhoe 1.5 px).
    if d >= CASE_UPPER_MIN and text[0] not in "jJ":
        return "upper"
    return None


_DESC_LETTERS = set("gjpqy,;()[]{}/|_@$")


def _line_baselines(words):
    """Moi dong (key): (baseline, chieu cao tham chieu) tu cac tu KHONG co net xuong."""
    by = {}
    for w in words:
        by.setdefault(w.get("key"), []).append(w)
    out = {}
    for k, lw in by.items():
        bots = sorted(float(w["bbox"][3]) for w in lw
                      if (w.get("text") or "").isalpha() and not (set(w["text"]) & _DESC_LETTERS))
        hs = sorted(float(w["bbox"][3]) - float(w["bbox"][1]) for w in lw if (w.get("text") or "").isalpha())
        if len(bots) >= 2 and hs:
            out[k] = (bots[len(bots) // 2], hs[len(hs) // 2])
    return out




def fix_initial_case(img, words, flag_conf=CROSSCHECK_FLAG_CONF):
    """To vang (FIX-F9 NOGUESS: KHONG sua) hoa/thuong CHU DAU cua tu theo NET MUC.

    Chi xet tu: chu dau thuoc CASE_AMBIG_LETTERS, phan con lai toan chu
    thuong (khong dung tu viet tat/IN HOA), >= 3 chu cai. Doc "Jour." ma
    than "j" bat dau o x-height -> "jour."; doc "suy" ma than "S" cao bang
    chu hoa -> "Suy". Tu duoc sua LUON to vang (nguoi doc liec lai).
    Khong du bang chung -> giu nguyen. Tra ve so tu da sua."""
    import numpy as np

    ink = None
    n = 0
    for w in words:
        t = w.get("text") or ""
        if _LETTER_DIGIT_RE.match(t) and t[0].lower() in CASE_AMBIG_LETTERS:
            # MINORFIX-B (PC scan2 p2, bang bo the): o 'C2' doc thanh 'c2' (c3 cung vay) -
            # tu 2 ky tu nen luat 3 chu cai ben duoi khong xet. So chieu cao CHU voi SO
            # ngay ben canh (so cao bang chu hoa).
            if ink is None:
                ink = np.asarray(img.convert("L")) < 128
            ev = letter_digit_case_evidence(ink, w["bbox"], t)
            want = None
            if ev == "lower" and t[0].isupper():
                want = t[0].lower() + t[1:]
            elif ev == "upper" and t[0].islower():
                want = t[0].upper() + t[1:]
            if want:
                # FIX-F9 NOGUESS (user 01/12 23:29 "co sao thi dung do"): KHONG doi hoa/thuong chu OCR -
                # giu nguyen chu Tesseract doc, chi TO VANG + ghi goi y (flag_noguess).
                w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (want,)
                w["conf"] = min(float(w.get("conf", flag_conf)), flag_conf)
                w["case_fix"] = True
                w["flag_noguess"] = want
                n += 1
            continue
        if len(t) < 3 or not t[0].isascii() or not t[0].isalpha():
            continue
        if t[0].lower() not in CASE_AMBIG_LETTERS:
            continue
        rest = [ch for ch in t[1:] if ch.isalpha()]
        if not rest or any(ch.isupper() for ch in rest):
            continue
        if ink is None:
            ink = np.asarray(img.convert("L")) < 128
        ev = initial_case_evidence(ink, w["bbox"], t)
        want = None
        if ev == "lower" and t[0].isupper():
            want = t[0].lower() + t[1:]
        elif ev == "upper" and t[0].islower():
            want = t[0].upper() + t[1:]
        if want:
            # FIX-F9 NOGUESS: chi to vang + goi y, khong thay chu OCR.
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (want,)
            w["conf"] = min(float(w.get("conf", flag_conf)), flag_conf)
            w["case_fix"] = True
            w["flag_noguess"] = want
            n += 1
    return n


# Dau tren chu tieng Viet (NFD): mu (^), trang (breve), sac, huyen, hoi, nga.
_VI_MARKS_ABOVE = set("\u0302\u0306\u0301\u0300\u0309\u0303")
_VI_TONES_ABOVE = set("\u0301\u0300\u0309\u0303")
_VI_HAT_MARKS = set("\u0302\u0306")
# Ky tu KHONG phai chu nhung co the co muc tren dinh chu thuong (dau nhay,
# so mu...) -> cho phep 2 manh (khong bao gio to vang oan vi chung).
_UPPER_SYMBOLS = set("'\"`^~*°’‘“”´¨¹²³ºª")
VI_MARK_MIN_AREA = 4  # diem muc nho nhat tinh la 1 dau (nhieu lom dom nho hon)


def _expected_upper_marks(text):
    """So manh dau TOI DA ma chu doc ra giai thich duoc (o tren dinh chu
    thuong). Rong rai co chu y: chi to vang khi muc THUA ro rang."""
    n = 0
    for ch in unicodedata.normalize("NFD", text or ""):
        if ch in _VI_MARKS_ABOVE:
            n += 1
        elif ch in "ijIJ":
            n += 1  # cham chu i/j (font ve ca cham khi co dau thanh: DejaVu Mono "ỉ")
        elif unicodedata.combining(ch):
            continue  # mu ơ/ư dinh than chu, cham duoi (nang) nam duoi dong
        elif ch in _UPPER_SYMBOLS:
            n += 2
        elif not ch.isalnum() and not ch.isspace() and ch not in ".,;:!?()[]-–—/\\_":
            n += 1  # ky hieu la: cho phep 1 manh
    return n


def _line_xheight(ink, line_box):
    """(x_top, baseline) tuyet doi cua 1 dong, do bang than chu: baseline =
    trung vi chan cac thanh phan lon; x-height = chieu cao PHO BIEN NHAT cua
    cac chu dung tren baseline (chu x-height nhieu hon chu co net len; dau
    "/", "(" cao bat thuong khong lam lech). None neu khong do duoc."""
    from collections import Counter

    x0, y0, x1, y1 = (int(v) for v in line_box)
    H, W = ink.shape
    h = y1 - y0
    ya, yb = max(0, y0 - int(0.3 * h)), min(H, y1 + 2)
    sub = ink[ya:yb, max(0, x0) : min(W, x1)]
    if sub.size == 0 or not sub.any():
        return None
    comps = [c for c in _components(sub) if c[4] >= 4]
    if len(comps) < 3:
        return None
    big = max(c[3] - c[1] for c in comps)
    bodies = [c for c in comps if (c[3] - c[1]) >= 0.35 * big]
    bots = sorted(c[3] for c in bodies)
    base = bots[len(bots) // 2]
    tol = max(2, int(0.08 * big))
    on_base = [c for c in bodies if abs(c[3] - base) <= tol]
    if len(on_base) < 3:
        return None
    cnt = Counter(c[3] - c[1] for c in on_base)
    # gop chieu cao lien ke (chu tron vuot 1 px) roi lay nhom dong nhat
    best = max(cnt, key=lambda v: (cnt[v] + cnt.get(v - 1, 0) + cnt.get(v + 1, 0), -v))
    tops = sorted(c[1] for c in on_base if abs((c[3] - c[1]) - best) <= 1)
    xtop = tops[len(tops) // 2]
    if base - xtop < 10:
        return None
    return ya + xtop, ya + base


def upper_mark_evidence(ink, bbox, xtop, base, text=None):
    """Cac manh muc tach roi NAM HAN tren dinh chu thuong trong hop tu
    (dau mu/trang/thanh, cham i). Tra ve list (top_ratio, comp): top_ratio =
    do cao dinh manh tren x-top / x-height."""
    x0, y0, x1, y1 = (int(v) for v in bbox)
    H, W = ink.shape
    xh = base - xtop
    ya = max(0, int(xtop - 1.3 * xh))
    yb = min(H, int(base))
    xa, xb = max(0, x0 - 1), min(W, x1 + 1)
    if yb <= ya or xb <= xa:
        return []
    sub = ink[ya:yb, xa:xb]
    out = []
    comps = _components(sub)
    # Than chu CAO (chu hoa, net len b/d/h/l/t...): manh muc nam tren dau
    # chung la manh vo cua chinh chu do (do that: "S" nghieng Times 40px tach
    # net dau) - khong tinh la dau. Chu hoa co dau ("Ế") vi the khong duoc
    # kiem (chi giam do nhay, khong bao gio bao oan).
    tall = [c for c in comps if ya + c[1] < xtop - 0.5 * xh and ya + c[3] > xtop + 0.5 * xh]
    for c in comps:
        cx0, cy0, cx1, cy1, area = c
        if area < max(VI_MARK_MIN_AREA, 0.012 * xh * xh) or cy0 == 0:
            continue  # vun muc rang cua / cham mep tren = net cua dong tren
        if (xtop - (ya + cy0)) < 0.2 * xh:  # chan rang cua chu (serif "v" Times) o ngang dinh chu
            continue
        if any(min(cx1, t[2]) - max(cx0, t[0]) > 0.5 * (cx1 - cx0) for t in tall):
            continue
        if ya + cy1 > xtop + 0.15 * xh:  # cham xuong than chu -> khong phai dau roi
            continue
        if (cy1 - cy0) > 0.9 * xh:  # qua cao -> khong phai dau
            continue
        out.append(((xtop - (ya + cy0)) / xh, (cx0 + xa, cy0 + ya, cx1 + xa, cy1 + ya, area)))
    t = unicodedata.normalize("NFC", text or "")
    if t[:1].isupper() and not any(
        m in _VI_MARKS_ABOVE for m in unicodedata.normalize("NFD", t[0])
    ):
        # Chu HOA dau tu khong dau: muc tren no la net vo cua chinh chu do
        # (do that: "S" Times nghieng 40px tach net dau -> bao oan "Suy").
        bodies = sorted(
            (c for c in comps if ya + c[3] > xtop + 0.5 * xh and c[3] - c[1] >= 0.5 * xh),
            key=lambda c: c[0],
        )
        if bodies:
            cap_x0, cap_x1 = bodies[0][0] + xa, bodies[0][2] + xa
            out = [m for m in out if m[1][0] >= cap_x1 or m[1][2] <= cap_x0]
    if len(out) >= 3:
        # Vun muc nho hon han cac dau khac cua chinh tu do = manh vo khu rang
        # cua (do that: Times nghieng 32px, cham i vo thanh manh 4 diem).
        areas = sorted(m[1][4] for m in out)
        med = areas[len(areas) // 2]
        out = [m for m in out if m[1][4] >= 0.45 * med]
    return out


def _mirror_symmetry(m):
    """Do doi xung trai-phai cua 1 manh dau (IoU voi anh lat), lay MAX qua
    cac goc nghieng (chu nghieng/italic van doi xung sau khi nan). Dau mu ^
    / dau trang ˘ doi xung (do that 372 mau, 30 font: >= 0.43); mu + dau
    thanh dinh lien thanh 1 manh thi lech (trung vi 0.40, 50% < 0.40)."""
    import numpy as np

    h, w = m.shape
    if h < 2 or w < 2:
        return 1.0
    best = 0.0
    for s in (-0.4, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4):
        pad = int(abs(s) * h) + 1
        out = np.zeros((h, w + 2 * pad), dtype=bool)
        for y in range(h):
            d = int(round(s * (y - (h - 1) / 2)))
            out[y, pad + d : pad + d + w] = m[y]
        cols = np.flatnonzero(out.any(axis=0))
        out = out[:, cols[0] : cols[-1] + 1]
        f = out[:, ::-1]
        best = max(best, float((out & f).sum()) / max(1, int((out | f).sum())))
    return best


def tone_mark_shape(m, xh):
    """fix45 (CI #45, Times New Roman 7.11: "thế" -> 2 view mo hinh tot doc
    "thể" va thang phieu): 1 manh dau tach roi tren dinh chu co phai NET
    THANG XIEN khong -> "sac" (xien len phai) / "huyen" (xien xuong phai);
    con lai (moc hoi, song nga, dau mu/trang, cham i, mu+thanh dinh lien,
    mo/nhoe) -> None = KHONG doan. Do tren NET MUC, khong theo tu dien.
    Chi nhan net thang vi do that (12 font x 4 co, sach + mo Gauss 0.8):
    phan loai moc/song sai 16-28 lan, net thang sai 0 lan
    (~/workspace/v166-gate/fix45/tone/calib_*.txt).
    m: mang bool (h, w) cua manh; xh: x-height cua dong (pixel)."""
    import numpy as np

    m = np.asarray(m, dtype=bool)
    h, w = m.shape
    if xh < 14 or h < 4 or w < 2 or m.sum() < 6 or w > 1.35 * h:
        return None  # chu qua nho (x-height < 14 px): dau vai diem, khong do noi
    rows = [np.flatnonzero(r) for r in m]
    ys = [y for y, r in enumerate(rows) if r.size]
    if len(ys) < 3:
        return None
    if any(int(np.count_nonzero(np.diff(rows[y]) > 1)) for y in ys):
        return None  # hang co 2 doan: mu/trang/moc - khong phai net thang
    xc = np.array([rows[y].mean() for y in ys], dtype=float)
    yy = np.array(ys, dtype=float)
    b, a = np.polyfit(yy, xc, 1)
    resid = float(np.sqrt(np.mean((xc - (a + b * yy)) ** 2)))
    lin = resid <= max(0.6, 0.12 * w)
    mono = bool(np.all(np.diff(xc) <= 0.75)) or bool(np.all(np.diff(xc) >= -0.75))
    thin = m.sum() <= 0.55 * h * w
    if lin and mono and thin and abs(b) >= 0.35:
        return "sac" if b < 0 else "huyen"
    return None


def _marked_letters(t):
    return [ch for ch in t if any(m in _VI_MARKS_ABOVE for m in unicodedata.normalize("NFD", ch))]


def _hat_kind(t):
    """Chu doc ra chi co dau mu/trang, khong dau thanh, chu thuong -> loai
    dau ("mu" ^ / "trang" ˘) neu moi chu co dau deu cung loai; khac -> None."""
    kinds = set()
    for ch in _marked_letters(t):
        d = unicodedata.normalize("NFD", ch)
        if any(m in _VI_TONES_ABOVE for m in d) or not ch.islower():
            return None
        kinds.add("trang" if "\u0306" in d else "mu")
    return kinds.pop() if len(kinds) == 1 else None


def _widest_mark(marks, xh):
    """Manh dau rong nhat (dau mu/trang; cham chu i hep hon) hoac None."""
    wide = [m for m in marks if (m[1][2] - m[1][0]) >= 0.35 * xh]
    return max(wide, key=lambda m: m[1][2] - m[1][0]) if wide else None


# Dau mu dinh lien dau thanh thanh 1 manh: to hon / cao hon dau mu tron cua
# CHINH trang do (trung vi >= 3 chu chi co mu).
VI_HAT_AREA_RATIO = 1.45
VI_HAT_SYM_MIN = (
    0.40  # manh dau duy nhat cua chu "chi co mu" ma doi xung < 0.40 -> co dau thanh dinh vao
)


def _tone_of(t):
    """Dau thanh cua 1 am tiet doc ra: 'sac'/'huyen'/'hoi'/'nga'/None, va so dau."""
    names = {"\u0301": "sac", "\u0300": "huyen", "\u0309": "hoi", "\u0303": "nga"}
    found = [names[c] for c in unicodedata.normalize("NFD", t or "") if c in names]
    return (found[0] if found else None), len(found)


def _strip_tones(t):
    return unicodedata.normalize(
        "NFC", "".join(c for c in unicodedata.normalize("NFD", t or "") if c not in _VI_TONES_ABOVE)
    )


def resolve_tone_votes(img, words, gray=None):
    """fix45 (CI #45): cac cach doc CHI khac nhau o dau thanh (vd "thế" /
    "thể") -> xem NET MUC cua dau: neu la net thang xien ro rang (sac/huyen,
    tone_mark_shape) va dung 1 ung vien co dung dau do -> chon ung vien do.
    Khong ro -> giu ket qua bo phieu. Tu van to vang (conf giu nguyen muc
    canh bao) de nguoi doc liec lai. Tra ve so tu da chon lai."""
    import numpy as np

    cand_words = []
    for w in words:
        cc = w.get("crosscheck")
        if not cc:
            continue
        texts = sorted({t for t in cc if t})
        if len(texts) < 2 or len({_strip_tones(t) for t in texts}) != 1:
            continue
        if any(_tone_of(t)[1] > 1 for t in texts):
            continue
        cand_words.append((w, texts))
    if not cand_words:
        return 0
    ink = np.asarray(img.convert("L")) < 128
    if gray is not None and getattr(gray, "size", None) == getattr(img, "size", None):
        ink = ink | (np.asarray(gray.convert("L")) < 128)
    by_line = {}
    for w in words:
        by_line.setdefault(w.get("key"), []).append(w)
    n = 0
    for w, texts in cand_words:
        ws = by_line.get(w.get("key")) or [w]
        box = (
            min(x["bbox"][0] for x in ws), min(x["bbox"][1] for x in ws),
            max(x["bbox"][2] for x in ws), max(x["bbox"][3] for x in ws),
        )
        xb = _line_xheight(ink, box)
        if not xb:
            continue
        xtop, base = xb
        xh = base - xtop
        marks = upper_mark_evidence(ink, w["bbox"], xtop, base, texts[0])
        kinds = []
        for _r, (cx0, cy0, cx1, cy1, _a) in marks:
            k = tone_mark_shape(ink[cy0:cy1, cx0:cx1], xh)
            if k:
                kinds.append(k)
        if len(kinds) != 1:
            continue
        match = [t for t in texts if _tone_of(t)[0] == kinds[0]]
        if len(match) == 1 and match[0] != w.get("text"):
            w["text"] = match[0]
            w["tone_ink"] = kinds[0]
            w["tone_resolved"] = True
            n += 1
    n += _lexicon_tone_votes(cand_words)
    return n


def _vi_core(t):
    """Phan chu cua 1 tu doc ra (bo dau cau dau/cuoi), chu thuong, NFC."""
    t = unicodedata.normalize("NFC", t or "")
    i, j = 0, len(t)
    while i < j and not t[i].isalpha():
        i += 1
    while j > i and not t[j - 1].isalpha():
        j -= 1
    return t[i:j].lower()


def _lexicon_tone_votes(cand_words):
    """fix45 (bench vi blur_heavy 300: 'tuổi' -> 'tuối', dau hoi/sac khong
    phan biet duoc bang net muc o do net 53): cac cach doc chi khac dau
    thanh ma ket qua bo phieu KHONG phai am tiet tieng Viet hop le (khong co
    trong tu dien cua chinh mo hinh vie, app/vi_lexicon.py) trong khi DUNG 1
    cach doc khac cua chinh cac view thi hop le -> chon cach doc do. Hai ben
    deu hop le / deu khong co -> giu nguyen. Khong bao gio che chu moi; tu
    van giu muc to vang cua kiem cheo."""
    try:
        from .vi_lexicon import VI_WORDS
    except Exception:  # noqa: BLE001 - thieu tu dien -> bo qua buoc nay
        return 0
    n = 0
    for w, texts in cand_words:
        if w.get("tone_resolved"):
            continue
        cur = _vi_core(w.get("text"))
        if not cur or cur in VI_WORDS:
            continue
        ok = [t for t in texts if _vi_core(t) in VI_WORDS]
        if len(ok) == 1 and ok[0] != w.get("text"):
            w["text"] = ok[0]
            w["tone_lexicon"] = True
            n += 1
    return n


def flag_unexplained_marks(img, words, gray=None, flag_conf=CROSSCHECK_FLAG_CONF):
    """Tieng Viet: dau thanh CO muc tren giay ma bo doc lam rot -> to vang.

    Loi that CI #34/#36 (Courier New tren Windows): "thế" doc thanh "thê"
    - ca 5 cach doc deu bo net dau sac manh/nho, khong ai bat dong -> loi
    im lang. Do bang NET MUC, khong doan theo tu dien:
      1. Dem manh muc tach roi nam han tren dinh chu thuong cua tu. Nhieu
         hon so manh chu doc ra giai thich duoc (_expected_upper_marks)
         -> co dau bi rot.
      2. Tu chi co dau mu/trang (khong dau thanh) ma manh dau cao bang dau
         chong 2 tang (mu + thanh) cua chinh trang do -> dau thanh dinh vao
         mu bi rot.
    Chi TO VANG (khong sua chu: khong biet chac la sac/huyen/hoi/nga).
    Tra ve so tu da to vang."""
    import numpy as np

    if not words:
        return 0
    ink = np.asarray(img.convert("L")) < 128
    if gray is not None and getattr(gray, "size", None) == getattr(img, "size", None):
        ink = ink | (np.asarray(gray.convert("L")) < 128)
    lines = {}
    for w in words:
        lines.setdefault(w.get("key"), []).append(w)
    info = []  # (w, marks, x-height)
    single_tops = []
    refs = {}  # loai dau mu -> [(dien tich / xh^2, do cao dinh / xh)] cua chu CHI co mu
    for ws in lines.values():
        box = (
            min(w["bbox"][0] for w in ws),
            min(w["bbox"][1] for w in ws),
            max(w["bbox"][2] for w in ws),
            max(w["bbox"][3] for w in ws),
        )
        xb = _line_xheight(ink, box)
        if not xb:
            continue
        xtop, base = xb
        if base - xtop < 12:  # chu qua nho -> khong du net de do dau
            continue
        for w in ws:
            t = w.get("text") or ""
            if not any(ch.isalpha() for ch in t):
                continue
            marks = upper_mark_evidence(ink, w["bbox"], xtop, base, t)
            info.append((w, marks, base - xtop, xtop))
            if not marks or len(marks) != _expected_upper_marks(t):
                continue
            ml = _marked_letters(t)
            if len(ml) == 1 and len(marks) == 1 and ml[0].islower():
                d = unicodedata.normalize("NFD", ml[0])
                if sum(1 for x in d if x in _VI_MARKS_ABOVE) == 1 and "\u0309" not in d:
                    single_tops.append(marks[0][0])
            hk = _hat_kind(t)
            hm = _widest_mark(marks, base - xtop)
            if hk and hm and len(_marked_letters(t)) == 1:
                xh2 = float(base - xtop)
                refs.setdefault(hk, []).append(
                    (hm[1][4] / xh2 / xh2, hm[0], (hm[1][2] - hm[1][0]) / xh2)
                )
    ref = {}
    for k, v in refs.items():
        if len(v) >= 3:  # >= 3 mau: 1 tu doc sai khong keo lech duoc trung vi
            ref[k] = tuple(float(np.median([r[i] for r in v])) for i in range(3))
    # Do cao dinh dau DON chuan cua trang: trung vi moi chu thuong co dung 1
    # dau tren (mu, trang, sac, huyen, nga; tru hoi - hoi cao hon) - nhieu mau
    # nen ben ca khi trang co it chu mu.
    top_ref = float(np.median(single_tops)) if len(single_tops) >= 5 else None
    n = 0
    for w, marks, xh, xtop in info:
        t = w.get("text") or ""
        nfd_all = unicodedata.normalize("NFD", t)
        no_tone = not any(ch in _VI_TONES_ABOVE for ch in nfd_all)
        hat_lower = [
            ch
            for ch in t
            if ch.islower() and any(x in _VI_HAT_MARKS for x in unicodedata.normalize("NFD", ch))
        ]
        why = None
        if len(marks) > _expected_upper_marks(t):
            why = "muc_thua"
        elif no_tone and hat_lower:
            for _r, (cx0, cy0, cx1, cy1, _a) in marks:
                if cx1 - cx0 < 0.35 * xh:  # cham chu i, khong phai dau mu
                    continue
                if _mirror_symmetry(ink[cy0:cy1, cx0:cx1]) < VI_HAT_SYM_MIN:
                    why = "dau_lech"
                    break
        if not why and no_tone:
            hk = _hat_kind(t)
            hm = _widest_mark(marks, xh)
            if hm and top_ref is not None and hk and hm[0] > top_ref + 0.15:
                why = "dau_cao"
            elif hk in ref and hm:
                r_area, r_top, r_w = ref[hk]
                area = hm[1][4] / float(xh * xh)
                wid = (hm[1][2] - hm[1][0]) / float(xh)
                if (
                    area > VI_HAT_AREA_RATIO * r_area
                    or hm[0] > r_top + 0.15
                    or (area > 1.10 * r_area and (hm[0] > r_top + 0.04 or wid > 1.12 * r_w))
                ):
                    why = "dau_to"
        if why:
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (t,)
            w["conf"] = min(float(w.get("conf", flag_conf)), flag_conf)
            w["mark_flag"] = why
            n += 1
    return n


_ACCENT_CAP_LANGS = {"fra", "spa", "por", "ita", "cat", "deu", "nld", "ron", "pol", "ces", "hun"}
_ACCENTABLE_CAPS = set("AEIOUCNYZSRL")


def flag_missing_capital_accent(img, words, gray=None, flag_conf=CROSSCHECK_FLAG_CONF):
    """Chu HOA dau tu doc ra KHONG dau ma tren dinh chu co 1 manh muc rieng
    (dau sac/huyen/mu/hai cham) -> to vang (khong sua: khong biet loai dau).

    Do that (fix45/p3/heavy, fr Times 11pt scan 300 dpi, Tesseract 5 + best):
    "Énalapril" doc thanh "Enalapril" (conf cao, 2 mo hinh dong y) - loi im
    lang. Do bang NET MUC: vung tren dinh chu hoa (toi 0.55 chieu cao chu),
    trong be ngang chu dau, co thanh phan muc tach roi, nho (dau), khong cham
    mep tren vung (net chu dong tren). Tra ve so tu da to vang."""
    import numpy as np

    if not words:
        return 0
    ink = np.asarray(img.convert("L")) < 128
    if gray is not None and getattr(gray, "size", None) == getattr(img, "size", None):
        ink = ink | (np.asarray(gray.convert("L")) < 128)
    H, W = ink.shape
    n = 0
    for w in words:
        t = unicodedata.normalize("NFC", w.get("text") or "")
        if len(t) < 2 or t[0] not in _ACCENTABLE_CAPS:
            continue
        x0, y0, x1, y1 = (int(v) for v in w["bbox"])
        h = y1 - y0
        if h < 14:
            continue
        # be ngang chu dau ~ (x1-x0)/len*1.3, trong [0.4h, 0.9h]
        cw = int(min(0.9 * h, max(0.4 * h, (x1 - x0) / max(1, len(t)) * 1.3)))
        za = max(0, y0 - int(0.6 * h))
        xa, xb = max(0, x0 - int(0.1 * h)), min(W, x0 + cw)
        col = ink[za:y1, xa:xb]
        if col.size == 0:
            continue
        comps = _components(col)
        if not comps:
            continue
        body = max(comps, key=lambda c: c[4])  # than chu hoa
        btop = body[1]
        if body[3] - body[1] < 0.45 * h:
            continue
        found = False
        for c in comps:
            if c is body:
                continue
            cx0, cy0, cx1, cy1, area = c
            if cy0 == 0:
                continue  # cham mep tren vung = net dong tren (chan chu p/g)
            if cy1 > btop + 1 or btop - cy1 > 0.3 * h or btop - cy0 > 0.55 * h:
                continue  # khong nam NGAY tren dinh chu hoa
            if min(cx1, body[2]) - max(cx0, body[0]) < 0.5 * (cx1 - cx0):
                continue  # khong nam tren be ngang chu dau
            if area < max(6, 0.006 * h * h) or (cx1 - cx0) > 0.8 * h or (cy1 - cy0) > 0.4 * h:
                continue
            found = True
            break
        if found:
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (t,)
            w["conf"] = min(float(w.get("conf", flag_conf)), flag_conf)
            w["mark_flag"] = "dau_chu_hoa"
            n += 1
    return n


def _alnum_fold(t):
    return "".join(ch for ch in unicodedata.normalize("NFC", t or "").casefold() if ch.isalnum())


def _gap_is_clipped_letter(src, gap, line_words, tess_lang, best_dir, p, pv):
    """Vung muc 'bi sot' co phai chi la chu cai cuoi/dau cua TU KE BEN ma hop
    Tesseract cat hut khong? Doc lai (tu ke ben + vung) lien 1 khoi: ra DUNG
    chu cua tu ke ben (bo dau cau, khong phan biet hoa/thuong) -> vung la
    mot phan cua tu do, khong phai tu bi sot -> bo qua, khong to vang.

    Do that 2026-11-23: trang vi "stain" 300 dpi, hop "BNP" dung truoc net
    chu "P" -> chen rac "lạ"; trang fr sach serif "par"/"sept"/"jours" hut
    chu cuoi -> chen "ar,", "ot.". Tu bi sot that ("personnes" dau dong) doc
    lien voi tu ke ben ra "personnes dans" != "dans" -> van giu."""
    x0, y0, x1, y1 = gap
    h = max(1, y1 - y0)
    W, H = src.size
    left = [w for w in line_words if w["bbox"][2] <= x0 + 2]
    right = [w for w in line_words if w["bbox"][0] >= x1 - 2]
    cands = []
    if left and x0 - left[-1]["bbox"][2] <= INK_CLIP_NEAR * h:
        cands.append(left[-1])
    if right and right[0]["bbox"][0] - x1 <= INK_CLIP_NEAR * h:
        cands.append(right[0])
    for nb in cands:
        want = _alnum_fold(nb["text"])
        if not want:
            continue
        bx0, by0, bx1, by1 = nb["bbox"]
        ux0, uy0 = max(0, min(bx0, x0) - p), max(0, min(by0, y0) - pv)
        ux1, uy1 = min(W, max(bx1, x1) + p), min(H, max(by1, y1) + pv)
        try:
            got = _tess_words(src.crop((ux0, uy0, ux1, uy1)), tess_lang, 7, best_dir)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra chu cai bi cat loi: {e}")
            return False
        got = [c for c in got if c["text"].strip()]
        if not got or _alnum_fold("".join(c["text"] for c in got)) != want:
            continue
        # Chong bo sot im lang: hop chu doc lai PHAI phu vung muc. Neu
        # Tesseract lai bo qua tu that trong khoi gop (chi doc ra tu ke ben),
        # hop tra ve khong trum vung -> KHONG coi la chu cai bi cat.
        rx0 = min(c["bbox"][0] for c in got) + ux0
        rx1 = max(c["bbox"][2] for c in got) + ux0
        cover = max(0, min(rx1, x1) - max(rx0, x0))
        if cover >= INK_CLIP_COVER * max(1, x1 - x0):
            return True
    return False


# ------------------------------------------------------------------ fix45: loc chu rac tren hinh
# Bia sach / hinh trang tri: Tesseract doc net ve thanh "Y)", "C2 A 4",
# "LL1 Ne i", "—"... Truoc fix45 cac dong nay duoc dich va VIET DE LEN
# HINH (rac hien ro tren file xuat). Nguyen tac (hoc tu VI-Translate "do no
# harm"): cai gi khong doc chac chan thi KHONG dung vao - giu nguyen hinh.
# Chi bo ca dong khi KHONG co tu nao "chac la chu that"; trong dong co chu
# that thi chi cat cac manh yeu o 2 DAU dong nam cach xa phan chu that.
_NOISE_ONLY = threading.local()
# FIXR (LUAT USER 28/11 21:46/21:56 - "boi cho do thoi"): cot/vung ma MOI engine OCR deu loi
# -> KHONG bo ca trang: cac vung con lai van tra ve, vung hong ghi bbox (toa do anh goc) vao
# res["failed_regions"] de buoc xuat GIU ANH GOC rieng vung do.
_FAILED_REGIONS = threading.local()
_NOISE_STRIP = "\"'’‘“”.,;:!?()[]{}<>«»|/\\*~^`-—–_=+"
_UNIT_TOKENS = {
    "mg", "g", "kg", "mcg", "µg", "μg", "ng", "ml", "mL", "l", "L", "dl", "dL", "iu", "IU",
    "ui", "UI", "mmol", "mol", "mmhg", "mmHg", "cm", "mm", "m", "km", "h", "min", "s",
    "%", "°c", "°C", "kcal", "u", "U", "meq", "mEq",
}
_VOWELS = set("aeiouyAEIOUY") | set("àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ")


def _noise_core(t):
    return t.strip(_NOISE_STRIP)


def is_strong_token(text, conf, crosscheck=False):
    """Tu co phai "chac la chu that" khong (fix45). Bao thu: thieu bang
    chung thi coi la yeu - nhung 1 dong chi bi bo khi MOI tu deu yeu."""
    core = _noise_core(text)
    if not core:
        return False
    # Don vi do nhieu chu ("mmHg", "mL") ma 2 mo hinh doc khac nhau (vd
    # "mmHg." vs "mmHpg."): conf bi kiem cheo ep xuong toi 5 - van la chu
    # that, vi rac tren anh trang tri khong bao gio duoc 2 mo hinh doc
    # thanh don vi do. Khong ap dung cho don vi 1 chu ("g", "m", "L").
    # Cung dung khi khong co kiem cheo (che do fast-only): 1 tu doc ra
    # dung don vi do, du conf thap (scan xau), cung khong the la rac -
    # rac tren anh trang tri khong bao gio ghep thanh "mmHg".
    if len(core) >= 2 and core in _UNIT_TOKENS:
        return True
    if conf >= 80:
        return True
    letters = sum(ch.isalpha() for ch in core)
    has_vi = any(ch in _VI_ONLY_CHARS for ch in core)
    # Chu that: toan chu cai (cho phep ' - . ben trong), co nguyen am,
    # >= 3 chu (hoac >= 2 chu co dau tieng Viet), conf >= 30.
    if conf >= 30 and re.fullmatch(r"[^\W\d_](?:[^\W\d_]|['’.\-])*", core):
        if any(ch in _VOWELS for ch in core) and (letters >= 3 or (has_vi and letters >= 2)):
            return True
    if conf >= 50 and core in _UNIT_TOKENS:
        return True
    # Don vi nhieu chu ("mmHg", "mL", "kcal") ma 2 mo hinh doc khac nhau bi
    # kiem cheo ha conf xuong 40: van la chu that (bench sach vi: dong cuoi
    # chi co "mmHg." bi bo mat khi chay ca mo hinh best).
    if conf >= 30 and len(core) >= 2 and core in _UNIT_TOKENS:
        return True
    # So: >= 2 chu so / thap phan / khoang ("500-1500", "1,5", "10.5")
    if conf >= 50 and re.fullmatch(r"[<>≤≥±~]?\d{2,}(?:[.,]\d+)*(?:[-–]\d+(?:[.,]\d+)*)?%?", core):
        return True
    if conf >= 50 and re.fullmatch(r"\d+[.,]\d+%?", core):
        return True
    # Ma: chu + so (ICD I10, B12, SpO2, CD4, HbA1c) - can conf kha
    if conf >= 60 and re.fullmatch(r"[A-Za-z]{1,4}\d{1,3}(?:[.,]\d+)?[A-Za-z]{0,2}", core):
        return True
    if conf >= 60 and re.fullmatch(r"[A-Za-z]{2,}\d+[A-Za-z0-9]*", core):
        return True
    return False


# MINORFIX-A1: dong bi coi la \"rac\" nhung nam dung cho 1 dong chu cua doan van ngay tren.
NOISE_KEEP_MIN_CONF = 30.0


def is_text_line_position(bbox, above, words):
    """Dong (bbox, words [(text, conf, x0, flag, x1)]) bi strip_noise_words bo ca dong co phai
    la 1 dong CHU cua doan ngay tren (above = bbox dong chu lien truoc) khong: cung cot (le trai
    trung trong 0.5 x chieu cao dong, khong vuot le phai), khoang cach dong binh thuong
    (<= 1.2 x chieu cao), chieu cao 0.4-1.6x (dong khong co dau/chu cao nhu \"mmHg.\" thap hon dong co dau), >= 2 chu cai/so, tin cay TB >= NOISE_KEEP_MIN_CONF,
    phan lon la chu cai. Net ve / vet o thuong nam ngoai cot hoac tin cay rat thap."""
    try:
        x0, y0, x1, y1 = bbox
        a0, b0, a1, b1 = above
    except (TypeError, ValueError):
        return False
    h, ha = y1 - y0, b1 - b0
    if h <= 0 or ha <= 0 or not (0.4 * ha <= h <= 1.6 * ha):
        return False
    gap = y0 - b1
    if gap < -0.3 * ha or gap > 1.2 * ha:
        return False
    if abs(x0 - a0) > 0.5 * ha or x1 > a1 + 0.5 * ha:
        return False
    text = "".join(str(t[0]) for t in words)
    core = [c for c in text if not c.isspace()]
    alnum = [c for c in core if c.isalnum()]
    letters = [c for c in core if c.isalpha()]
    if len(alnum) < 2 or len(letters) < 0.5 * len(core):
        return False
    cs = [float(t[1]) for t in words if float(t[1]) >= 0]
    return bool(cs) and sum(cs) / len(cs) >= NOISE_KEEP_MIN_CONF


_VI_WORDS_CACHE = None


def _strip_protected_word(t):
    """FIX-F9 (ROOTCAUSE-2b item 2 / C5): tu KHONG BAO GIO duoc strip_noise_words bo
    im lang: tu co trong tu dien tieng Viet (vd "Hen", "do") hoac >= 3 ky tu
    (vd "MC1", "Pie"). Tu duoc giu thi TO VANG (ha tin cay xuong <= 40, co
    flag) thay vi bi xoa - nguoi doc xem lai, khong mat chu."""
    global _VI_WORDS_CACHE
    core = _noise_core(t)
    if not core:
        return False
    if len(core) >= 3:
        return True
    try:
        if _VI_WORDS_CACHE is None:
            from .vi_lexicon import VI_WORDS

            _VI_WORDS_CACHE = VI_WORDS
        if _VI_WORDS_CACHE is not None and core.lower() in _VI_WORDS_CACHE:
            return True
    except Exception as _sd_e:  # noqa: BLE001 - thieu tu dien -> chi bao ve theo do dai
        _sd_note("ocr_engine._strip_protected_word", _sd_e)
    return False


def _strip_yellow_tuple(t):
    """Tu duoc giu lai thay vi bi bo: ha tin cay xuong muc to vang + co flag."""
    try:
        c = float(t[1])
    except (TypeError, ValueError):
        c = 1.0
    return (t[0], min(CROSSCHECK_FLAG_CONF, max(c, 1.0)), t[2], True, t[4])


def strip_noise_words(words, line_h):
    """words: [(text, conf, x0, flag, x1)] da xep trai->phai.
    Tra (kept, so_tu_bo). kept rong = ca dong la rac.

    - Dong toan so (so trang, so trong bang) KHONG bao gio bi bo.
    - Khong co tu chac chan nao -> bo ca dong.
    - Co tu chac chan -> chi cat manh yeu o 2 dau dong khi khoang cach toi
      tu chac chan gan nhat > 2 lan chieu cao dong (vd "A 4 ELSEVIER" - "A 4"
      la net ve icon cach xa logo)."""
    if not words:
        return words, 0
    texts = " ".join(t[0] for t in words)
    if re.fullmatch(r"[\d\s.,]+", texts):
        return words, 0
    strong = [is_strong_token(t[0], t[1], t[3]) for t in words]
    if not any(strong):
        # FIX-F9 (ROOTCAUSE-2b item 2 / C5): dong khong co tu chac chan NHUNG co tu that
        # (tu dien / >= 3 ky tu) -> GIU cac tu that do (to vang), chi bo rac; khong co tu
        # that nao -> bo ca dong nhu cu.
        prot = [i for i, t in enumerate(words) if _strip_protected_word(t[0])]
        if not prot:
            return [], len(words)
        kept = [_strip_yellow_tuple(words[i]) for i in prot]
        return kept, len(words) - len(kept)
    gap_min = max(2.0 * max(line_h, 1), 40)
    i0 = 0
    first = strong.index(True)
    if first > 0 and words[first][2] - words[first - 1][4] > gap_min:
        i0 = first
    i1 = len(words)
    last = len(strong) - 1 - strong[::-1].index(True)
    if last < len(words) - 1 and words[last + 1][2] - words[last][4] > gap_min:
        i1 = last + 1
    # Manh 1 ky tu ky hieu dinh ngay cuoi dong ("BROWN —"): bo
    while i1 - 1 > i0 and not strong[i1 - 1] and not _noise_core(words[i1 - 1][0]):
        i1 -= 1
    # FIX-F9 (C5): tu that bi cat o 2 dau dong (vd "Hen" o "Hen atopi:") KHONG duoc
    # bo - giu lai, to vang; chi bo rac that su.
    kept = list(words[i0:i1])
    dropped = 0
    head = []
    for idx in range(0, i0):
        if _strip_protected_word(words[idx][0]):
            head.append(_strip_yellow_tuple(words[idx]))
        else:
            dropped += 1
    tail = []
    for idx in range(i1, len(words)):
        if _strip_protected_word(words[idx][0]):
            tail.append(_strip_yellow_tuple(words[idx]))
        else:
            dropped += 1
    kept = head + kept + tail
    return kept, dropped



# MINORFIX-A1 (CI wintest #7, bench sach tieng Viet, Arial/Times stain/faint 200-300 dpi):
# \"chuyển\" doc thanh \"chuyền\"/\"chuyên\", \"thể\" -> \"thẻ\", \"nền\" -> \"nên\" - MOI cach doc
# (nhi phan/xam, fast/best) cung sai giong nhau, tin cay 88-95 -> bo phieu, kiem cheo, Q90
# va net muc deu khong bat -> loi IM LANG. Bang chung con lai nam trong chinh bo doc LSTM:
# o ky tu co dau, ung vien thu 2 (cung chu goc, khac dau) van co diem cao (vd \"ề\" 95.5 /
# \"ể\" 58.5). Luot doc phu hOCR + lstm_choice_mode=2 tren CUNG anh luot chinh lay diem ung
# vien tung ky tu; ky tu co dau ma ung vien khac dau >= VI_TONE_ALT_MIN -> TO VANG tu do.
# Chi to vang, KHONG BAO GIO sua chu (tinh than luat S: khong tu thay dau).
VI_TONE_ALT_MIN = 45.0


def _vi_base(ch):
    d = unicodedata.normalize("NFD", ch)
    return d[:1].lower() if d else ""


def _vi_has_upper_mark(ch):
    return any(m in _VI_MARKS_ABOVE for m in unicodedata.normalize("NFD", ch))


def parse_hocr_choices(hocr):
    """hOCR (lstm_choice_mode=2) -> [{text, bbox, chars: [(chu, [(ung_vien, diem)])]}]."""
    import html as _html

    out = []
    parts = re.split(r"(?=<span class='ocrx_word')", hocr or "")
    for part in parts[1:]:
        m = re.match(r"<span class='ocrx_word'[^>]*title='bbox (\d+) (\d+) (\d+) (\d+)[^']*'>", part)
        if not m:
            continue
        bbox = tuple(int(v) for v in m.groups())
        chars = []
        for grp in re.findall(r"<span class='ocrx_cinfo' id='lstm_choices[^']*'>(.*?)</span>\s*</span>", part, re.S):
            cands = [
                (_html.unescape(t), float(c))
                for c, t in re.findall(r"title='x_confs ([0-9.]+)'>([^<]*)</span>", grp + "</span>")
            ]
            cands = [(t, c) for t, c in cands if t and not t.isspace()]
            if cands:
                chars.append((cands[0][0], cands[1:]))
        head = part[m.end():]
        word = _html.unescape(re.split(r"<span", head, 1)[0]).strip()
        out.append({"text": word or "".join(c for c, _ in chars), "bbox": bbox, "chars": chars})
    return out


def tess_tone_choices(img, tess_lang, psm, tesseract_cmd=None, timeout=TESS_TIMEOUT):
    """Luot doc phu tren anh luot chinh (tessdata mac dinh, cung psm): diem ung vien tung ky tu."""
    out = tess_run(
        ["-l", tess_lang, "--psm", str(psm), "-c", "lstm_choice_mode=2", "-c", "tessedit_create_hocr=1"],
        img,
        None,
        tesseract_cmd,
        timeout=timeout,
    )
    return parse_hocr_choices(out)


def _vi_has_hat(ch):
    d = unicodedata.normalize("NFD", ch)
    return "\u0302" in d or "\u0306" in d


def tone_alt_score(hword):
    """Diem cao nhat cua ung vien CUNG chu goc, KHAC dau, o 1 ky tu co dau tren, khi
    (a) chu doc ra hoac ung vien co dau mu/trang (dau chong 2 tang - noi bo doc nham
    ể/ề/ê/ẻ/ế, ẩ/ẳ, ổ/ô) va (b) thay ung vien vao thi ra 1 am tiet tieng Viet hop le
    (tu dien cua mo hinh vie). Do that 40 trang bench vi (MINORFIX-A1/probe2): bat het
    loi im lang con lai (diem 50-80), to vang them ~9-11 tu/trang trong ~133 tu co dau."""
    try:
        from .vi_lexicon import VI_WORDS
    except Exception:  # noqa: BLE001 - thieu tu dien -> khong loc theo tu dien
        VI_WORDS = None
    chars = hword.get("chars") or []
    best = 0.0
    for idx, (ch, alts) in enumerate(chars):
        b = _vi_base(ch)
        for a, c in alts:
            if a == ch or len(a) != 1 or _vi_base(a) != b:
                continue
            if not (_vi_has_upper_mark(ch) or _vi_has_upper_mark(a)):
                continue
            if not (_vi_has_hat(ch) or _vi_has_hat(a)):
                continue
            if VI_WORDS is not None:
                cand = _vi_core("".join(a if k == idx else x for k, (x, _) in enumerate(chars)))
                if cand not in VI_WORDS:
                    continue
            best = max(best, float(c))
    return best


def flag_tone_alternatives(words, hwords, alt_min=VI_TONE_ALT_MIN, flag_conf=CROSSCHECK_FLAG_CONF):
    """To vang tu tieng Viet ma bo doc LSTM con phan van ve dau (xem tren). Chi doi conf.
    Tra ve so tu da to vang."""
    if not words or not hwords:
        return 0
    n = 0
    used = set()
    for w in words:
        t = w.get("text") or ""
        if not any(_vi_has_upper_mark(ch) or _vi_base(ch) in "aeiouy" for ch in t):
            continue
        bi, bk = None, 0.0
        for j, h in enumerate(hwords):
            if j in used:
                continue
            k = _iou(w["bbox"], h["bbox"])
            if k > bk:
                bi, bk = j, k
        if bi is None or bk < 0.5:
            continue
        h = hwords[bi]
        if unicodedata.normalize("NFC", h["text"]) != unicodedata.normalize("NFC", t):
            continue  # cach doc khac -> phan kiem cheo da lo
        used.add(bi)
        sc = tone_alt_score(h)
        w["tone_alt"] = sc
        if sc >= alt_min and float(w.get("conf", 0)) > flag_conf:
            w["conf"] = flag_conf
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (t,)
            w["mark_flag"] = w.get("mark_flag") or "lstm_alt"
            n += 1
    if n:
        log_event("INFO", "E-OCR-02", f"To vang {n} tu tieng Viet bo doc con phan van ve dau")
    return n


PUNCT_ALT_MIN = 20.0  # MINORFIX-B: diem ung vien dau cau "ban" (. , ; :) tu muc nay -> to vang
_PUNCT_PAIRS = set(".,;:")


def punct_alt_score(hword):
    """Diem cao nhat cua ung vien LSTM la MOT DAU CAU KHAC trong . , ; : tai 1 ky tu dau cau.
    Do that MINORFIX-B (alt60, 40 trang bench en/fr x 2 font x 5 dk x 2 dpi): moi loi
    ';'->':' / ','->'.' im lang con lai co ung vien ban >= 22; trang sach 0-5 tu vang them/trang."""
    best = 0.0
    for ch, alts in hword.get("chars") or []:
        if ch not in _PUNCT_PAIRS:
            continue
        for a, c in alts:
            if a != ch and a in _PUNCT_PAIRS:
                best = max(best, float(c))
    return best


def flag_mark_disagreement(words, hwords, flag_conf=CROSSCHECK_FLAG_CONF):
    """MINORFIX-B (b05_p002 o 'Yếu tố'): luot ung vien (tessdata mac dinh) doc CUNG chu
    goc nhung KHAC DAU voi tu da chon ('Yếu tố' vs 'Yêu tó', tin cay 89-92) -> to vang
    (khong doi chu). Chi dung cho to ghep o bang (cac view o do khong co buoc bo phieu dau)."""
    n = 0
    for w in words or []:
        t = unicodedata.normalize("NFC", w.get("text") or "")
        if not t or float(w.get("conf", 0)) <= flag_conf:
            continue
        best, bk = None, 0.0
        for h in hwords or []:
            k = _iou(w["bbox"], h["bbox"])
            if k > bk:
                best, bk = h, k
        if best is None or bk < 0.5:
            continue
        ht = unicodedata.normalize("NFC", best["text"])
        if ht != t and len(ht) == len(t) and all(_vi_base(a) == _vi_base(b) for a, b in zip(ht, t)):
            w["conf"] = flag_conf
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (ht,)
            n += 1
    return n


def flag_punct_alternatives(words, hwords, alt_min=PUNCT_ALT_MIN, flag_conf=CROSSCHECK_FLAG_CONF):
    """To vang tu co dau cau ma bo doc LSTM con phan van (. , ; :). Chi doi conf, KHONG doi chu.
    Tra ve so tu da to vang."""
    if not words or not hwords:
        return 0
    n = 0
    used = set()
    for w in words:
        t = w.get("text") or ""
        if not (set(t) & _PUNCT_PAIRS) or float(w.get("conf", 0)) <= flag_conf:
            continue
        bi, bk = None, 0.0
        for j, h in enumerate(hwords):
            if j in used:
                continue
            k = _iou(w["bbox"], h["bbox"])
            if k > bk:
                bi, bk = j, k
        if bi is None or bk < 0.5:
            continue
        h = hwords[bi]
        if unicodedata.normalize("NFC", h["text"]) != unicodedata.normalize("NFC", t):
            continue
        used.add(bi)
        if punct_alt_score(h) >= alt_min:
            w["conf"] = flag_conf
            w["crosscheck"] = tuple(w.get("crosscheck") or (t,)) + (t,)
            w["mark_flag"] = w.get("mark_flag") or "punct_alt"
            n += 1
    if n:
        log_event("INFO", "E-OCR-02", f"To vang {n} tu co dau cau bo doc con phan van (. , ; :)")
    return n


def ocr_tesseract(img, tess_lang, psm=3, tesseract_cmd=None, rtl=False, crosscheck=True, gray=None):
    """OCR bang Tesseract, tra block kem do tin cay tung tu.
    rtl=True: xep tu tu phai sang trai (tieng A Rap / Hebrew) -
    xep theo x tang dan se dao nguoc thu tu tu RTL.

    gray: anh XAM cung toa do voi img (anh nhi phan). Co gray + crosscheck
    + tessdata_best: doc 4 cach - nhi phan/nhanh (quyet dinh bo cuc),
    xam/tot (1.5 phieu), nhi phan/tot, xam/nhanh - roi bo phieu tung tu
    (vote_words). Do that 2026-11-22 tren trang tieng
    Viet mo / scan xau: anh nhi phan nham dau hoi->sac ("thể"->"thế"),
    anh xam doc dung nhung doi khi doc vien giay thanh chu rac; bo phieu
    lay duoc ca 2 uu diem.
    """
    if pytesseract is None:
        raise RuntimeError("Chưa cài Tesseract OCR. Xem hướng dẫn cài đặt trong README.")
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    words = _tess_words(img, tess_lang, psm)
    if crosscheck:
        best_dir = best_tessdata_dir(tess_lang, tesseract_cmd)
        views = []
        try:
            use_gray = gray is not None and getattr(gray, "size", None) == getattr(
                img, "size", None
            )
            # Thu tu = uu tien khi hoa; trong so: xam+mo hinh tot doc dau
            # tieng Viet dung nhat khi trang mo (do that) nen 1.5 phieu.
            if use_gray and best_dir:
                views.append((_tess_words(gray, tess_lang, psm, best_dir), 1.5))
            if best_dir:
                views.append((_tess_words(img, tess_lang, psm, best_dir), 1.0))
            if use_gray:
                views.append((_tess_words(gray, tess_lang, psm), 1.0))
        except Exception as e:  # noqa: BLE001
            # View phu loi -> van dung ket qua chinh (va cac view da co).
            log_event("WARNING", "E-OCR-02", f"Kiem cheo Tesseract loi: {e}")
        if views:
            # Tu bi doc DINH (2 tu thanh 1) - truoc khi ghep cap theo IoU.
            try:
                words, _n_merged = fix_merged_words(words, [v for v, _ in views])
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra tu bi dinh loi: {e}")
        if len(views) == 1:
            words, _ = crosscheck_words(words, views[0][0])
        elif views:
            vws, wts = [v for v, _ in views], [w for _, w in views]
            voted, n_diff = vote_words(words, vws, weights=wts)
            if n_diff and use_gray and best_dir:
                # View thu 5: cat RIENG tung tu dang lech, doc lai tren anh
                # xam + mo hinh tot, PSM 7, giu nguyen kich thuoc (phong 2x
                # do that te hon). Trong so 0.6 - khoang an toan do that
                # 0.52-0.72 (>0.52 de "kali" thang "kalli"; <0.72 de khong
                # lat sai "tuổi" o trang mo nang). Do that 2026-11-22.
                try:
                    crop_view = _crop_reread(gray, voted, tess_lang, best_dir)
                    if crop_view:
                        voted, _ = vote_words(words, vws + [crop_view], weights=wts + [0.6])
                except Exception as e:  # noqa: BLE001
                    log_event("WARNING", "E-OCR-02", f"Doc lai tu lech loi: {e}")
            words = voted
            # fix45 (CI #45): ung vien chi khac dau thanh -> phan xu bang net muc.
            if "vie" in str(tess_lang).split("+"):
                try:
                    resolve_tone_votes(img, words, gray)
                except Exception as e:  # noqa: BLE001
                    log_event("WARNING", "E-OCR-02", f"Phan xu dau thanh loi: {e}")
        # TRIAGE3: luot chinh bo sot NGUYEN DONG (view phu doc duoc) -> lay lai + to vang.
        if views:
            try:
                words, _n_ml = recover_missing_lines(words, [v for v, _ in views])
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra dong bi sot loi: {e}")
        # Chu bi bo sot ca tu (khong co gi de to vang): tim muc khong thuoc
        # tu nao trong dong, doc lai va chen vao (to vang) - xem find_ink_gaps.
        try:
            words, _n_gap = _recover_ink_gaps(img, gray, words, tess_lang, best_dir)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra chu bi sot loi: {e}")
        # MINORFIX-B: ca dong chu bi MOI cach doc bo sot (khong view nao co) -> doc lai + to vang.
        try:
            words, _n_row = recover_unread_rows(img, gray, words, tess_lang, best_dir)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra dong chu bi sot loi: {e}")
        # fix45 final S3: dong CJK chu qua to / co tu lech -> doc lai ca dong.
        if _is_cjk_tess(tess_lang):
            try:
                words, _n_cfix, _n_cflag = _reread_cjk_lines(img, gray, words, tess_lang, best_dir)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Doc lai dong CJK loi: {e}")
    # Hoa/thuong chu dau theo net muc (j/J, s/S, o/O... - xem fix_initial_case).
    if not rtl:
        try:
            fix_initial_case(img, words)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra hoa/thuong loi: {e}")
    # fix45 p3c: chu HOA dau tu mat dau (Phap/TBN/BDN/Y/Duc: "Énalapril" ->
    # "Enalapril" im lang, do that heavy fr scan300) -> to vang.
    if not rtl and set(str(tess_lang).split("+")) & _ACCENT_CAP_LANGS:
        try:
            flag_missing_capital_accent(img, words, gray)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra dau chu hoa loi: {e}")
    # Tieng Viet: dau thanh co muc nhung bo doc lam rot -> to vang (CI #34/#36).
    if not rtl and "vie" in str(tess_lang).split("+"):
        try:
            flag_unexplained_marks(img, words, gray)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra dau tieng Viet loi: {e}")
    # MINORFIX-A1: loi dau CHUNG moi cach doc, tin cay cao -> diem ung vien LSTM.
    # Chi o luot doc TRANG (crosscheck=True), khong o cac lan doc lai manh nho.
    # MINORFIX-B: cung luot doc ung vien do -> dau cau phan van (. , ; :) moi ngon ngu Latin.
    if crosscheck and not rtl and not _is_cjk_tess(tess_lang):
        try:
            _hw = tess_tone_choices(img, tess_lang, psm, tesseract_cmd)
        except Exception as e:  # noqa: BLE001
            _hw = None
            log_event("WARNING", "E-OCR-02", f"Luot doc ung vien LSTM loi: {e}")
        if _hw and "vie" in str(tess_lang).split("+"):
            try:
                flag_tone_alternatives(words, _hw)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra ung vien dau tieng Viet loi: {e}")
        if _hw:
            try:
                flag_punct_alternatives(words, _hw)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra dau cau phan van loi: {e}")
    # FIX-F9 NOGUESS: co cua tu (flag_noguess = lop kiem tra nghi ngo nhung KHONG sua; ink_gap = chu
    # lay lai tu dong/cho bi sot) phai di theo tu vao block - neu mat, buoc danh dau tren file
    # (pdf_translate._ocr_word_doubt) bo qua tu co that trong tu dien -> loi khong duoc to vang.
    # FIX-F9 (ROOTCAUSE-2b item 1 / C3): tu bi vote/kiem cheo DOI CHU (de->de, lan->lan,
    # Hen...) cung vay - luu ca tuple cac ban doc ("crosscheck") de muc to vang biet co
    # that su bat dong khong; tuple mat khi doc lai doi chu (khoa text/x doi) thi co
    # t[3] (co bat dong) lam du phong o duoi.
    _wflags = {}
    for wd in words:
        _f = {k: wd[k] for k in ("flag_noguess", "ink_gap") if wd.get(k)}
        if wd.get("crosscheck"):
            _f["crosscheck"] = wd["crosscheck"]
        if _f:
            _wflags[(wd["text"], wd["bbox"][0], wd["bbox"][2])] = _f
    # Gom tu thanh dong (block_num, par_num, line_num)
    lines = {}
    for wd in words:
        x, y, x2, y2 = wd["bbox"]
        item = lines.setdefault(wd["key"], {"words": [], "bbox": [x, y, x2, y2]})
        item["words"].append(
            (wd["text"], wd["conf"], x, "crosscheck" in wd and not wd.get("ink_gap"), x2)
        )
        if wd.get("ink_gap"):
            item["ink_gap"] = item.get("ink_gap", 0) + 1
        b = item["bbox"]
        b[0] = min(b[0], x)
        b[1] = min(b[1], y)
        b[2] = max(b[2], x2)
        b[3] = max(b[3], y2)
    blocks = []
    noise_lines = 0
    noise_words = 0
    use_noise = not rtl and not any(
        lg in str(tess_lang).split("+") for lg in ("chi_sim", "chi_tra", "jpn", "kor")
    )
    # fix45 p3d (do that wintest syn_figure): nhan trong hinh ("Antigen" ->
    # "B cell" -> "Plasma cell", moi nhan 1 o) bi Tesseract gom 1 "dong" cach
    # nhau ~10x chieu cao chu -> tin cay TB 50 -> lop tren giu nguyen ca dong.
    # Tach dong tai khe >= LINE_SPLIT_GAP x chieu cao (van xuoi/ bang khong bao
    # gio co khe nhu vay trong 1 o) thanh dong rieng; doan tin cay thap doc lai.
    split_items = {}
    for key, item in lines.items():
        ws = sorted(item["words"], key=lambda t: t[2], reverse=rtl)
        lh = max(6, item["bbox"][3] - item["bbox"][1])
        segs, cur = [], [ws[0]] if ws else []
        for prev, w in zip(ws, ws[1:]):
            gap = (prev[2] - w[4]) if rtl else (w[2] - prev[4])
            if gap >= LINE_SPLIT_GAP * lh:
                segs.append(cur)
                cur = []
            cur.append(w)
        if cur:
            segs.append(cur)
        # FIX-F9b (b, F8 G5 p3 Hinh XVIII.1 that: truc x 'KN   Tiêm   Tiêm' / 'lần 1   lần 2' - cac nhan cach
        # nhau ~2-3 dong bi gop 1 dong -> dich 'KN Injection', 'unicorn 2', nhan de/lech): doan NGAN chi gom
        # cac cum <= 3 tu cach nhau >= LABEL_SPLIT_GAP x chieu cao = nhieu NHAN rieng -> tach. Van xuoi (cum
        # dai / khe nho) khong bao gio thoa.
        _segs2 = []
        for sg in segs:
            if 2 <= len(sg) <= LABEL_SPLIT_MAX_WORDS:
                _s2, _c2 = [], [sg[0]]
                for prev, w in zip(sg, sg[1:]):
                    gap = (prev[2] - w[4]) if rtl else (w[2] - prev[4])
                    if gap >= LABEL_SPLIT_GAP * lh:
                        _s2.append(_c2)
                        _c2 = []
                    _c2.append(w)
                _s2.append(_c2)
                # moi nhan phai la chu that (>= 2 ky tu) hoac co so - 1 ky tu le ('Ý' doc tu net cong) = nhieu
                # tren hinh -> khong tach (giu nhu cu)
                if len(_s2) >= 2 and all(len(g) <= 3 for g in _s2) and all(
                        len("".join(w[0] for w in g)) >= 2 or any(ch.isdigit() for w in g for ch in w[0])
                        for g in _s2):
                    _segs2.extend(_s2)
                    continue
            _segs2.append(sg)
        segs = _segs2
        if len(segs) <= 1:
            split_items[key] = item
            continue
        for si, seg in enumerate(segs):
            bb = [min(t[2] for t in seg), item["bbox"][1], max(t[4] for t in seg), item["bbox"][3]]
            split_items[tuple(key) + (si,)] = {"words": seg, "bbox": bb, "ink_gap": 0, "_split": True}
    lines = split_items
    for key in sorted(lines):
        item = lines[key]
        words = sorted(item["words"], key=lambda t: t[2], reverse=rtl)
        bbox = list(item["bbox"])
        if item.get("_split") and crosscheck:
            _c = [t[1] for t in words if t[1] >= 0]
            if _c and sum(_c) / len(_c) < SPLIT_REREAD_CONF:
                try:
                    words = _reread_segment(img, gray, words, bbox, tess_lang, best_dir)
                except Exception as e:  # noqa: BLE001
                    log_event("WARNING", "E-OCR-02", f"Doc lai nhan tach dong loi: {e}")
        if use_noise:
            kept_w, dropped = strip_noise_words(words, bbox[3] - bbox[1])
            if not kept_w and any(is_text_line_position(bbox, _b["bbox"], words) for _b in blocks):
                # MINORFIX-A1 (CI #7 vi Times mo 300 dpi): dong CUOI chi co "mmHg." doc thanh
                # \"mmmHg.\" (61) -> khong co tu \"chac chan\" -> bi bo nhu net ve -> MAT don vi do
                # IM LANG. Dong nam dung vi tri 1 dong chu cua doan ngay tren (cung cot, dung
                # khoang cach dong, cung co chu) -> GIU LAI va to vang moi tu, khong bo.
                # (so voi MOI dong da giu: thu tu khoa Tesseract khong theo y.)
                kept_w = [(t[0], min(CROSSCHECK_FLAG_CONF, max(float(t[1]), 1.0)), t[2], True, t[4]) for t in words]
                words = kept_w
                dropped = 0
                log_event("INFO", "E-OCR-02", "Giu lai 1 dong chu bi nghi la net ve (to vang): " + " ".join(t[0] for t in words)[:60])
            if not kept_w:
                noise_lines += 1
                continue
            if dropped:
                noise_words += dropped
                words = kept_w
                bbox[0] = min(t[2] for t in words)
                bbox[2] = max(t[4] for t in words)
        confs = [t[1] for t in words if t[1] >= 0]
        text = join_ocr_words([t[0] for t in words])
        blocks.append(
            {
                "text": text,
                "bbox": tuple(bbox),
                "conf": round(sum(confs) / len(confs), 1) if confs else 0.0,
                "engine": "tesseract",
                # FIX-F9 (ROOTCAUSE-2b item 1): co bat dong (t[3]) cung di theo tu vao
                # block ("crosscheck": True) - neu tuple day du khong khop khoa
                # (doc lai doi chu) thi co nay van bao _ocr_word_doubt to vang.
                # (Gop bang {**...} de khoa trung nhau khong loi nhu dict(k, **a, **b).)
                "words": [
                    {**{"text": t[0], "conf": t[1]},
                     **({"crosscheck": True} if t[3] else {}),
                     **_wflags.get((t[0], t[2], t[4]), {})}
                    for t in words
                ],
                "crosscheck_diff": sum(1 for t in words if t[3]),
                "ink_gap": int(item.get("ink_gap", 0)),
            }
        )
    _NOISE_ONLY.lines = getattr(_NOISE_ONLY, "lines", 0) + noise_lines
    _NOISE_ONLY.words = getattr(_NOISE_ONLY, "words", 0) + noise_words
    return blocks


LINE_SPLIT_GAP = 4.0
LABEL_SPLIT_GAP = 1.6  # FIX-F9b (b): khe giua cac NHAN ngan tren 1 dong (truc hinh)
LABEL_SPLIT_MAX_WORDS = 8
SPLIT_REREAD_CONF = 70.0
# FIX-F9 (ROOTCAUSE-2 (b)): doc lai chi duoc thay tu cu khi tu cu tin cay THAP
# (< 60) va khong chua chu so; tu co so hoac tin cay >= 60 giu nguyen ban doc dau.
_REREAD_KEEP_CONF = 60.0


def _reread_segment(img, gray, words, bbox, tess_lang, best_dir):
    """Doc lai 1 doan dong da tach (PSM 7, anh xam neu co). Chi nhan khi khong
    mat chu cai/so va tin cay cao hon (fail-soft: giu ban cu)."""
    src = gray if gray is not None and getattr(gray, "size", None) == img.size else img
    x0, y0, x1, y1 = (int(v) for v in bbox)
    h = max(6, y1 - y0)
    p = max(6, int(0.4 * h))
    W, H = src.size
    ox, oy = max(0, x0 - p), max(0, y0 - p)
    crop = src.crop((ox, oy, min(W, x1 + p), min(H, y1 + p)))
    new = [w for w in _tess_words(crop, tess_lang, 7, best_dir) if (w.get("text") or "").strip()]
    if not new:
        return words

    def _an(ts):
        return sum(sum(ch.isalnum() for ch in t) for t in ts)

    old_c = [t[1] for t in words if t[1] >= 0]
    new_c = [float(w["conf"]) for w in new if float(w["conf"]) >= 0]
    if _an(w["text"] for w in new) < _an(t[0] for t in words) or not new_c:
        return words
    if sum(new_c) / len(new_c) <= (sum(old_c) / len(old_c) if old_c else 0):
        return words
    out = []
    old_t = {t[0] for t in words}
    # FIX-F9 (ROOTCAUSE-2 (b), luat user 23:29 "co sao dung do / khong duoc thi boi
    # vang"): doc lai KHONG BAO GIO am tham doi chu SO hay tu tin cay cao - "80"
    # thanh "860", "Antihemophilic (VIII)" thanh "Antinhemopdhilic (VII)" o G2.
    # Tu cu co chu so hoac tin cay >= _REREAD_KEEP_CONF thi GIU NGUYEN ban doc dau
    # (chi ha tin cay -> to vang de xem lai); chi nhan ban doc lai khi tu cu thieu
    # / tin cay thap. Tu cu bi ban doc lai lam mat (khong co tu moi chong len) thi
    # GIU LAI (to vang) - khong mat chu.
    _keep_conf = _REREAD_KEEP_CONF
    for w in new:
        a, _b, c, _d = w["bbox"]
        cf = float(w["conf"])
        nx0, nx1 = a + ox, c + ox
        best_old = None
        best_ov = 0.0
        for t in words:
            lo, hi = max(nx0, t[2]), min(nx1, t[4])
            ov = hi - lo
            if ov > best_ov:
                best_ov, best_old = ov, t
        _overlaps = best_old is not None and best_ov >= 0.5 * min(nx1 - nx0, best_old[4] - best_old[2])
        if _overlaps:
            otext, oconf = best_old[0], float(best_old[1])
            if w["text"] != otext and (any(ch.isdigit() for ch in otext) or oconf >= _keep_conf):
                out.append((otext, min(oconf, CROSSCHECK_FLAG_CONF), best_old[2], True, best_old[4]))
                continue
            if w["text"] == otext and any(ch.isdigit() for ch in w["text"]) and oconf >= 0:
                # FIX-F9 (ROOTCAUSE-2b item 4): SO khong bao gio duoc doc lai NANG do
                # tin cay len >= 90 - Q90 phai danh gia theo ban doc DAU (vd "85.000"
                # doc dau 67.6, doc lai 95 -> giu 67.6 -> van to vang). Khong co so:
                # giu cf (2 luot doc dong y nhau).
                cf = min(cf, oconf)
        # FIX-F9 (ROOTCAUSE-2b item 4): so MOI do doc lai dua vao (khac ban doc dau,
        # hoac khong co ban doc dau chong len) KHONG co co so de tin >= 90 - luon to
        # vang (cf <= 40) de Q90 bat. Truong hop doc lai GIONG ban doc dau (o tren)
        # da xu ly bang min(cf, oconf) nen khong vao day.
        if any(ch.isdigit() for ch in w["text"]) and not (_overlaps and w["text"] == best_old[0]):
            cf = min(cf, CROSSCHECK_FLAG_CONF)
        if w["text"] not in old_t:
            # FIX-F9 NOGUESS: 2 luot doc Tesseract KHAC nhau -> lay luot tin cay hon nhung TO VANG
            # (bat dong = nghi ngo, giong vote_words).
            cf = min(cf, CROSSCHECK_FLAG_CONF)
        out.append((w["text"], cf, a + ox, w["text"] not in old_t, c + ox))
    # Tu cu khong co tu moi nao chong len -> giu lai (to vang), khong mat chu.
    for t in words:
        covered = any(
            max(o[2], t[2]) < min(o[4], t[4])
            and (min(o[4], t[4]) - max(o[2], t[2])) >= 0.5 * (t[4] - t[2])
            for o in out
        )
        if not covered:
            out.append((t[0], min(float(t[1]), CROSSCHECK_FLAG_CONF), t[2], True, t[4]))
    out.sort(key=lambda t: t[2])
    return out


_NOSPACE_CJK_RE = re.compile(
    "[\u3000-\u303f\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]"
)


def join_ocr_words(tokens):
    """Ghep tu Tesseract thanh dong. fix45 p3d (do that wintest syn_cjk_zh,
    chi_sim): Tesseract tach MOI chu Han/kana thanh 1 "tu" -> " ".join ra
    "免疫 球 蛋 白" (tieng Trung/Nhat KHONG co dau cach - may dich hieu sai).
    Khong chen dau cach giua 2 ky tu Han/kana/dau cau CJK; giu dau cach cho
    Latin va Hangul (tieng Han Quoc co dau cach that)."""
    out = ""
    for t in tokens:
        if not t:
            continue
        if out and not (_NOSPACE_CJK_RE.match(out[-1]) and _NOSPACE_CJK_RE.match(t[0])):
            out += " "
        out += t
    return out


def detect_script_osd(img, tesseract_cmd=None):
    """Nhan dien he chu cua trang qua OSD (Latin / CJK...)."""
    try:
        if pytesseract is None:
            return ""
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        osd = tess_osd(img)  # D12: khong qua file tam / tessdata tu tim
        m = re.search(r"Script:\s*(\S+)", osd)
        return m.group(1) if m else ""
    except Exception:
        return ""


# ------------------------------------------------------------------ EasyOCR
def _easy_reader(lang_code):
    import easyocr

    if lang_code not in _EASY_READER:
        _EASY_READER[lang_code] = easyocr.Reader([lang_code], gpu=False, verbose=False)
    return _EASY_READER[lang_code]


def ocr_easyocr(img, easy_lang):
    """OCR bang EasyOCR. img: PIL RGB (khong dung anh nhi phan)."""
    import numpy as np

    reader = _easy_reader(easy_lang)
    arr = np.array(img.convert("RGB"))
    results = reader.readtext(arr, detail=1, paragraph=False)
    blocks = []
    for bbox, text, prob in results:
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        blocks.append(
            {
                "text": text.strip(),
                "bbox": (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))),
                "conf": round(float(prob) * 100, 1),
                "engine": "easyocr",
                "words": [{"text": text.strip(), "conf": round(float(prob) * 100, 1)}],
            }
        )
    blocks.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return blocks


# ------------------------------------------------------------------ PaddleOCR
def _paddle_reader(paddle_lang):
    from paddleocr import PaddleOCR

    if paddle_lang not in _PADDLE_OCR:
        _PADDLE_OCR[paddle_lang] = PaddleOCR(lang=paddle_lang, use_angle_cls=True)
    return _PADDLE_OCR[paddle_lang]


def ocr_paddleocr(img, paddle_lang):
    """OCR bang PaddleOCR PP-OCRv6. img: PIL RGB."""
    import numpy as np

    ocr = _paddle_reader(paddle_lang)
    arr = np.array(img.convert("RGB"))
    result = ocr.ocr(arr)
    blocks = []
    if result and result[0]:
        for box, (text, prob) in result[0]:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            blocks.append(
                {
                    "text": text.strip(),
                    "bbox": (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))),
                    "conf": round(float(prob) * 100, 1),
                    "engine": "paddleocr",
                    "words": [{"text": text.strip(), "conf": round(float(prob) * 100, 1)}],
                }
            )
    blocks.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return blocks


# ------------------------------------------------------------------ RapidOCR (CJK)
# v1.6.6: engine CJK goi kem exe, mien phi, offline: RapidOCR (mo hinh
# PaddleOCR PP-OCRv6/v5 chuyen ONNX, chay bang onnxruntime - khong can
# torch/paddle). Do tren trang sach y khoa ve san (4 font Noto CJK):
# Tesseract chi_sim/jpn/kor CER 2-10% / 2-10% / 47-79% (tieng Han gan nhu
# hong); RapidOCR zh 0% / ja 0% / ko 0-1%. Mo hinh nap tu thu muc GOI KEM
# (model_path ro rang -> rapidocr KHONG BAO GIO tai gi tu mang); thieu
# file -> engine coi nhu khong co, OCR tu chuyen sang Tesseract.
#
# Kiem cheo 2 mo hinh (giong tessdata fast/best cua chu Latin): moi dong
# do mo hinh chinh doc duoc doc lai bang mo hinh thu 2 tren CUNG anh cat
# dong. Ky tu 2 ben lech nhau -> chon ban tin cay hon + to vang.
#   - Trung/Nhat: chinh PP-OCRv6 small, phu PP-OCRv5 mobile (so sanh sau
#     chuan hoa NFKC: '７' == '7', 'ｍ' == 'm').
#   - Han: chinh korean PP-OCRv5 mobile, phu PP-OCRv6 small (khong doc
#     duoc Hangul) -> chi so cac doan chu so / chu Latin / dau cau - dung
#     cho lieu thuoc, don vi, ma so (do that: '130/80' bi doc '13이/80' ma
#     KHONG tin cay thap - chi kiem cheo moi bat duoc).
# Bo phan loai goc 180 do theo tung dong (cls) TAT: do that, no lat
# nguoc dong ngan tieng Han ('안입니다.' -> "'그h"); xoay trang da do
# OSD cua ocr_page lo.
RAPIDOCR_DIRNAME = "rapidocr_models"
RAPIDOCR_MODEL_FILES = {
    # fix45/heavy (chat luong truoc): PP-OCRv6 MEDIUM thay small - do that
    # 9 trang sach zh/ja/ko (scan/blur_heavy/faint): loi ky tu 7 -> 3,
    # silent 0 -> 0, ci_ocr_check CJK 6/6 (raw/cjk_final.jsonl). Cham hon.
    "det": "PP-OCRv6_det_medium.onnx",
    "multi": "PP-OCRv6_rec_medium.onnx",
    # Han: mo hinh phu (chi so chu so/Latin) GIU PP-OCRv6 small - medium lam
    # phu doc '일' thanh '0' (ci_ocr_check ko Noto Serif KR FAIL, do that).
    "multi_s": "PP-OCRv6_rec_small.onnx",
    "ch5": "ch_PP-OCRv5_rec_mobile.onnx",
    "ko5": "korean_PP-OCRv5_rec_mobile.onnx",
}
# ma tess -> (mo hinh chinh, mo hinh phu, che do kiem cheo)
RAPIDOCR_PLAN = {
    "chi_sim": ("multi", "ch5", "full"),
    "chi_tra": ("multi", "ch5", "full"),
    # Nhat: mo hinh phu la mo hinh TRUNG -> chi TO VANG cho lech, khong
    # bao gio thay (do that tren scan XFUND: ch5 doc 帯 thanh 带 gian the).
    "jpn": ("multi", "ch5", "flag"),
    "kor": ("ko5", "multi_s", "ascii"),
}
_RAPID_ENUMS = {
    "multi": ("CH", "PPOCRV6", "MEDIUM"),
    "multi_s": ("CH", "PPOCRV6", "SMALL"),
    "ch5": ("CH", "PPOCRV5", "MOBILE"),
    "ko5": ("KOREAN", "PPOCRV5", "MOBILE"),
}


def rapid_plan_for(tess_lang):
    """(chinh, phu, che_do) cho ma Tesseract, hoac None neu RapidOCR khong
    ho tro ngon ngu do. Chi nhan 1 ngon ngu (khong nhan 'eng+vie')."""
    return RAPIDOCR_PLAN.get((tess_lang or "").strip())


def rapidocr_models_dir(keys=("det", "multi")):
    """Thu muc co DU cac file mo hinh ``keys``, hoac None.

    Tim: bien moi truong SACHDICH_RAPIDOCR_MODELS; <thu muc app>/rapidocr_models;
    exe dong lanh: <_MEIPASS>/rapidocr/models (spec gom vao day); chay tu
    source: thu muc models cua goi rapidocr da cai.
    """
    cands = []
    env = os.environ.get("SACHDICH_RAPIDOCR_MODELS")
    if env:
        cands.append(env)
    _inst = getattr(config, "INSTALL_DIR", config.BASE_DIR)
    if _inst != config.BASE_DIR:
        cands.append(os.path.join(_inst, RAPIDOCR_DIRNAME))
    cands.append(os.path.join(config.BASE_DIR, RAPIDOCR_DIRNAME))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(os.path.join(meipass, "rapidocr", "models"))
    try:
        import rapidocr

        cands.append(os.path.join(os.path.dirname(rapidocr.__file__), "models"))
    except Exception as _sd_e:
        _sd_note("ocr_engine.rapidocr_models_dir", _sd_e)
    names = [RAPIDOCR_MODEL_FILES[k] for k in keys]
    for d in cands:
        if d and os.path.isdir(d) and all(os.path.isfile(os.path.join(d, n)) for n in names):
            return d
    return None


_RAPID_PROBE_LOCK = threading.Lock()


def _rapid_import_probe():
    """Import that onnxruntime + rapidocr (nang: ~2,5 s tren VM - rapidocr nap
    config.yaml qua omegaconf luc import). Ket qua nho lai trong tien trinh."""
    global _RAPID_IMPORT_OK
    with _RAPID_PROBE_LOCK:
        if _RAPID_IMPORT_OK is None:
            try:
                import onnxruntime  # noqa: F401
                from rapidocr import RapidOCR  # noqa: F401

                _RAPID_IMPORT_OK = True
            except Exception:
                _RAPID_IMPORT_OK = False
    return _RAPID_IMPORT_OK


def _rapid_spec_ok():
    """Kiem nhanh (khong import): goi onnxruntime + rapidocr co tren may."""
    import importlib.util

    try:
        return all(importlib.util.find_spec(m) is not None for m in ("onnxruntime", "rapidocr"))
    except (ImportError, ValueError):
        return False


def rapidocr_available(deep=True):
    """RapidOCR dung duoc: import duoc (onnxruntime + cv2) VA co mo hinh
    det + rec chinh. Ket qua import duoc nho lai (import nang ~1-2,5 s).

    PERF: ``deep=False`` (chi dung cho thong tin luc mo app) -> neu chua tung
    import thi chi kiem goi co tren may (find_spec) + mo hinh, KHONG import -
    cua so mo nhanh hon ~2,5 s. Moi quyet dinh chon engine luc OCR goi
    ``deep=True`` (mac dinh) -> import that, ket qua chac chan."""
    if _RAPID_IMPORT_OK is None and not deep:
        return _rapid_spec_ok() and rapidocr_models_dir() is not None
    ok = _rapid_import_probe() if _RAPID_IMPORT_OK is None else _RAPID_IMPORT_OK
    return bool(ok) and rapidocr_models_dir() is not None


def _offline_ocr_allowed(settings=None):
    """1.6.8.3 (user 2026-12-11 11:13 "OCR len và google dịch đã là tốt nhất rồi nên đừng để cái offline làm ảnh hưởng"):
    bo doc may (Tesseract / RapidOCR) chi duoc khoi dong / nap / do khi che do OCR CAN no (Chi may / Tu dong).
    Chi Lens -> False. settings None -> doc cai dat da luu (khong doc duoc -> True: khong chan Chi may)."""
    try:
        from . import engine_plan

        s = settings if settings is not None else config.load_settings()
        return bool(engine_plan.plan(s)["needs_tesseract"]) or engine_plan.NET.in_backup()
    except Exception:  # noqa: BLE001
        return True


def prewarm_async(src_lang=None, delay=2.0, settings=None):
    """Khoi dong am o luong nen (PERF): import san RapidOCR khi nguon la
    ja/zh/ko (hoac tu nhan dien) de lan bam Dich dau tien khong phai cho
    ~2,5 s import. CHI import thu vien (+46 MB), KHONG nap mo hinh (mo hinh
    nap o trang dau, giai phong khi ranh - perf_policy.release_idle_models).
    Khong bao gio nem loi; tra ve Thread hoac None."""
    try:
        if not _offline_ocr_allowed(settings):
            return None  # 1.6.8.3: Chi Lens -> KHONG khoi dong am bo doc may (RapidOCR)
        code = canon_lang(src_lang) if src_lang else "auto"
        if code != "auto" and script_of(code) != "cjk":
            return None
        if _RAPID_IMPORT_OK is not None or not _rapid_spec_ok():
            return None
    except Exception:  # noqa: BLE001
        return None

    def _run():
        try:
            if delay:
                time.sleep(delay)
            _rapid_import_probe()
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("ocr_engine._run", _sd_e)

    t = threading.Thread(target=_run, name="sachdich-prewarm-ocr", daemon=True)
    t.start()
    return t


def release_ocr_models():
    """Bo cac engine OCR da nap (RapidOCR/EasyOCR/Paddle) - lan sau nap lai."""
    _RAPID_OCR.clear()
    _EASY_READER.clear()
    _PADDLE_OCR.clear()


def _rapid_engine(key):
    """RapidOCR cho mo hinh nhan dang ``key`` (nap 1 lan roi giu lai; so luong
    onnxruntime lay tu perf_policy - doi tran so luong thi nap lai)."""
    from . import perf_policy as _perf

    nthr = _perf.threads_for("onnx")
    ck = (key, nthr)
    if ck in _RAPID_OCR:
        return _RAPID_OCR[ck]
    d = rapidocr_models_dir(("det", key))
    if d is None:
        raise RuntimeError(f"Thiếu mô hình OCR {RAPIDOCR_MODEL_FILES[key]}")
    from rapidocr import RapidOCR
    from rapidocr.utils.typings import LangRec, ModelType, OCRVersion

    lang, ver, mtype = _RAPID_ENUMS[key]
    eng = RapidOCR(
        params={
            "Global.use_cls": False,
            "Global.log_level": "error",
            "Global.model_root_dir": d,
            "Det.model_path": os.path.join(d, RAPIDOCR_MODEL_FILES["det"]),
            "Det.ocr_version": OCRVersion.PPOCRV6,
            "Det.model_type": ModelType.MEDIUM,
            "Rec.model_path": os.path.join(d, RAPIDOCR_MODEL_FILES[key]),
            "Rec.lang_type": getattr(LangRec, lang),
            "Rec.ocr_version": getattr(OCRVersion, ver),
            "Rec.model_type": getattr(ModelType, mtype),
            "EngineConfig.onnxruntime.intra_op_num_threads": nthr,
        }
    )
    for old in [k for k in _RAPID_OCR if k[0] == key]:
        _RAPID_OCR.pop(old, None)  # ban nap voi so luong cu
    _RAPID_OCR[ck] = eng
    return eng


def _wr_pairs(word_result):
    """Chuan hoa ket qua tung tu cua RapidOCR ve list (text, score 0-1).

    Co det: tuple (text, score, box). Khong det (use_det=False): doi tuong
    WordInfo (words = list ky tu theo tu, confs = tin cay theo tu)."""
    if word_result is None:
        return []
    if hasattr(word_result, "words") and hasattr(word_result, "confs"):
        return [
            ("".join(w), float(c)) for w, c in zip(word_result.words or [], word_result.confs or [])
        ]
    out = []
    for item in word_result:
        try:
            out.append((str(item[0]), float(item[1])))
        except Exception:  # noqa: BLE001
            continue
    return out


def _line_units(text, word_result):
    """Tach dong thanh don vi (ky tu CJK / tu tieng Han) kem do tin cay.

    Tra ve (chars, units): chars = list (ky_tu, chi_so_don_vi | None cho
    khoang trang/khong khop); units = list {"text", "conf"}. Neu don vi
    cua mo hinh khong khop chuoi dong (hiem) thi ca dong la 1 don vi.
    """
    units = [
        {"text": t, "conf": round(float(sc) * 100, 1)} for t, sc in _wr_pairs(word_result) if t
    ]
    chars = []
    ui, off = 0, 0
    ok = True
    for ch in text:
        if ui < len(units) and off < len(units[ui]["text"]) and units[ui]["text"][off] == ch:
            chars.append([ch, ui])
            off += 1
            if off >= len(units[ui]["text"]):
                ui, off = ui + 1, 0
        elif ch.isspace():
            chars.append([ch, None])
        else:
            ok = False
            break
    if not ok or ui != len(units):
        return None
    return chars, units


def _mask_ascii(chars):
    """Che do 'ascii': ky tu khong phai ASCII -> 1 ky tu dai dien, gop
    chuoi lien tiep. Tra ve (chuoi, map vi_tri -> list chi so goc)."""
    out, idx = [], []
    for i, ch in enumerate(chars):
        c = ch if ord(ch) < 128 else "\uffff"
        if c == "\uffff" and out and out[-1] == "\uffff":
            idx[-1].append(i)
            continue
        out.append(c)
        idx.append([i])
    return "".join(out), idx


_KO_COUNTERS = set("일월년회명번개세시분초주")


def crosscheck_line_cjk(
    text, word_result, other_text, other_word_result, mode="full", flag_conf=CROSSCHECK_FLAG_CONF
):
    """Kiem cheo 1 dong CJK giua 2 mo hinh (cung anh cat dong).

    Tra ve (text_moi, units_moi, so_cho_lech). Cho lech: don vi bi ha tin
    cay <= flag_conf (to vang) va danh dau "crosscheck". Thay ky tu chi
    khi chac chan: 'full' - doan cung do dai va mo hinh phu tin cay hon
    TUNG ky tu; 'flag' - chi to vang, khong thay; 'ascii' - 1 ky tu khong-ASCII ke sau chu so ma mo hinh
    phu doc la chu so (vd '13이/80' -> '130/80').
    """
    lu = _line_units(text, word_result)
    if lu is None:
        units = [{"text": text, "conf": 0.0}]
        return text, units, 0
    chars, units = lu
    p_chars = [c for c, u in chars if u is not None]
    p_unit = [u for c, u in chars if u is not None]
    p_conf = [units[u]["conf"] for u in p_unit]
    # Ky tu + tin cay cua mo hinh phu (bo khoang trang)
    lo = _line_units(other_text, other_word_result)
    if lo is not None:
        s_chars = [c for c, u in lo[0] if u is not None]
        s_conf = [lo[1][u]["conf"] for c, u in lo[0] if u is not None]
    else:
        s_chars = [c for c in other_text if not c.isspace()]
        s_conf = [0.0] * len(s_chars)

    def _n(c):
        return unicodedata.normalize("NFKC", c)

    pn = [_n(c) for c in p_chars]
    sn = [_n(c) for c in s_chars]
    if mode == "ascii":
        pm, pmap = _mask_ascii(pn)
        sm, smap = _mask_ascii(sn)
    else:
        # NFKC co the ra >1 ky tu ('㎎' -> 'mg'): so tung ky tu goc.
        pm, pmap = "".join(c[:1] for c in pn), [[i] for i in range(len(pn))]
        sm, smap = "".join(c[:1] for c in sn), [[i] for i in range(len(sn))]
    flagged = set()
    n_diff = 0
    sm_ops = difflib.SequenceMatcher(None, pm, sm, autojunk=False).get_opcodes()
    for tag, i1, i2, j1, j2 in sm_ops:
        if tag == "equal":
            continue
        pseg, sseg = pm[i1:i2], sm[j1:j2]
        if mode == "ascii" and not any(ord(c) < 128 for c in pseg + sseg):
            continue
        n_diff += 1
        orig = [k for m in pmap[i1:i2] for k in m]
        if not orig:
            # Mo hinh phu thay ky tu ma mo hinh chinh bo sot: to vang 2
            # ky tu hai ben cho trong.
            if i1 > 0:
                orig.extend(pmap[i1 - 1])
            if i1 < len(pmap):
                orig.extend(pmap[i1])
        flagged.update(orig)
        if tag != "replace":
            continue
        s_orig = [k for m in smap[j1:j2] for k in m]
        if mode == "full" and len(orig) == len(s_orig):
            if all(s_conf[b] > p_conf[a] for a, b in zip(orig, s_orig)):
                for a, b in zip(orig, s_orig):
                    p_chars[a] = s_chars[b]
        elif (
            mode == "ascii"
            and len(orig) == 1
            and sseg.isdigit()
            and len(sseg) == 1
            and orig[0] > 0
            and pn[orig[0] - 1].isdigit()
            # fix45 p3c (flake ci_ocr_check ko Noto Serif, rc 1/0): '7일 동안'
            # -> mo hinh phu LUC doc '일' la '0' (ONNX khong tat dinh giua
            # 2 lan chay) -> '70 동안' sai im lang. Tu dem Han sau so (일 ngay,
            # 월, 년, 회, 명, 번, 개, 세, 시, 분, 초, 주) la chu THAT: khong bao
            # gio thay. Chi thay khi ky tu ke sau la ASCII (so tiep dien:
            # '13이/80' -> '130/80'); con lai chi to vang.
            and pn[orig[0]] not in _KO_COUNTERS
            and orig[0] + 1 < len(pn)
            and ord(pn[orig[0] + 1][:1] or "\uffff") < 128
        ):
            p_chars[orig[0]] = sseg
    # Ghep lai text + don vi
    new_units = [dict(u) for u in units]
    for u in new_units:
        u["text"] = ""
    for c, u in zip(p_chars, p_unit):
        new_units[u]["text"] += c
    for a in flagged:
        u = new_units[p_unit[a]]
        u["conf"] = min(flag_conf, u["conf"])
        u["crosscheck"] = True
    out, k = [], 0
    for c, u in chars:
        if u is None:
            out.append(c)
        else:
            out.append(p_chars[k])
            k += 1
    return "".join(out), new_units, n_diff


def _quad_rect(box, w, h, pad=4):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return (
        max(0, int(min(xs)) - pad),
        max(0, int(min(ys)) - pad),
        min(w, int(math.ceil(max(xs))) + pad),
        min(h, int(math.ceil(max(ys))) + pad),
    )


def _rec_only(engine, crop):
    """Chi nhan dang (khong det) 1 anh cat. Tra ve (text, word_result)."""
    # LUON truyen du use_det/use_cls/use_rec: RapidOCR 3.10 update_params()
    # GHI DE cau hinh cua engine (setattr) - 1 lan goi use_det=False lam
    # engine dung chung (cache) mat det o MOI lan goi sau. Do that
    # 2026-11-22: doc trang Han (v6 doc lai tu ASCII bang rec-only) roi doc
    # trang Trung/Nhat (v6 la mo hinh chinh) -> 'TextRecOutput' khong co
    # boxes -> ca trang lang le chuyen sang Tesseract.
    r = engine(crop, use_det=False, use_cls=False, use_rec=True, return_word_box=True)
    t = "".join(r.txts or [])
    wr = r.word_results[0] if r.word_results else None
    return t, wr


def merge_overlapping_det(arr, engine, txts, boxes, scores, wres):
    """Gop cac khung det CUNG 1 DONG ma chong/cham nhau theo chieu ngang, roi
    doc lai CA KHUNG GOP 1 lan (chi nhan dang).

    Nguyen nhan goc (do that tren scan XFUND zh 2026-11-22): mo hinh det doi
    khi tra 2 khung chong nhau cho 1 dong ("89115" -> khung "891" + khung
    "115"; "第一债务人" -> "第一" + "一债务人"; "18,000..." -> "18," +
    "3,000..."). Moi khung doc rieng nen phan chong bi doc 2 LAN -> thua ky
    tu (sai so lieu!), va kiem cheo chi to vang 1 ben. Doc lai khung gop thi
    phan chong chi doc 1 lan.
    Tra ve (txts, boxes, scores, wres, so_nhom_da_gop, seams) - seams[i] =
    {"head"/"tail"}: dau/cuoi dong i nam o cho chong KHONG gop duoc (phai to
    vang). Khong dung cho tieng Han (tu cach nhau, khung tu cham nhau la
    binh thuong; khong thay loi doc 2 lan)."""
    h, w = arr.shape[:2]
    rects = [_quad_rect(b, w, h, pad=0) for b in boxes]
    n = len(rects)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        for j in range(i + 1, n):
            a, b = rects[i], rects[j]
            vov = min(a[3], b[3]) - max(a[1], b[1])
            hmin = max(1, min(a[3] - a[1], b[3] - b[1]))
            if vov / hmin < 0.5:
                continue
            if min(a[2], b[2]) - max(a[0], b[0]) < 0:  # khong chong / cham
                continue
            parent[find(j)] = find(i)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    if all(len(g) == 1 for g in groups.values()):
        return txts, boxes, scores, wres, 0, [set() for _ in txts]
    o_t, o_b, o_s, o_w, o_seam = [], [], [], [], []
    n_merged = 0
    for root in sorted(groups, key=lambda r: min(rects[k][1] for k in groups[r])):
        g = sorted(groups[root], key=lambda k: rects[k][0])
        if len(g) == 1:
            k = g[0]
            o_t.append(txts[k])
            o_b.append(boxes[k])
            o_s.append(scores[k] if k < len(scores) else 0.0)
            o_w.append(wres[k] if k < len(wres) else ())
            o_seam.append(set())
            continue
        x0 = min(rects[k][0] for k in g)
        y0 = min(rects[k][1] for k in g)
        x1 = max(rects[k][2] for k in g)
        y1 = max(rects[k][3] for k in g)
        cx0, cy0, cx1, cy1 = max(0, x0 - 4), max(0, y0 - 4), min(w, x1 + 4), min(h, y1 + 4)
        try:
            t, wr = _rec_only(engine, arr[cy0:cy1, cx0:cx1])
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Doc lai khung det gop loi: {e}")
            t, wr = "", None
        # Chi nhan ban doc gop khi no XAC NHAN DUNG phep khu trung lap: noi
        # cac khung theo thu tu, o moi cho noi bo d ky tu (1 <= d <= so ky tu
        # vua phan chong) voi DIEU KIEN d ky tu cuoi khung trai == d ky tu dau
        # khung phai. Ban doc gop phai TRUNG KHOP 1 phuong an do.
        # Do that (v10, 2026-11-22): chi kiem do dai thi khong du - doc lai
        # khung gop dai tren trang sach mo/o doi khi SAI va MAT chu ("水肿"->
        # "）", mat "…每日12.5毫克开始。") -> nhan bua lam hong trang sach.
        parts = ["".join((txts[k] or "").split()) for k in g]
        cands = {parts[0]: [0]}  # chuoi -> vi tri cac cho noi (de to vang)
        for pi in range(1, len(g)):
            a_, b_ = g[pi - 1], g[pi]
            ov = max(0, rects[a_][2] - rects[b_][0])
            hh = max(1, min(rects[a_][3] - rects[a_][1], rects[b_][3] - rects[b_][1]))
            lim = ov // hh + 1
            nxt = {}
            for cs, seams_ in cands.items():
                nxt.setdefault(cs + parts[pi], seams_ + [len(cs)])
                for d in range(1, min(lim, len(parts[pi]), len(cs)) + 1):
                    if cs[-d:] == parts[pi][:d]:
                        nxt.setdefault(cs + parts[pi][d:], seams_ + [len(cs) - d])
            cands = nxt
        tt = "".join((t or "").split())
        if not tt or tt not in cands:
            # khong nhan -> giu nguyen tung khung (khong mat chu) va danh dau
            # de to vang ky tu o 2 ben cho chong (co the bi doc 2 lan)
            for pos, k in enumerate(g):
                o_t.append(txts[k])
                o_b.append(boxes[k])
                o_s.append(scores[k] if k < len(scores) else 0.0)
                o_w.append(wres[k] if k < len(wres) else ())
                seam = set()
                if pos > 0:
                    seam.add("head")
                if pos < len(g) - 1:
                    seam.add("tail")
                o_seam.append(seam)
            continue
        n_merged += 1
        pairs = _wr_pairs(wr)
        o_t.append(t)
        o_b.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        o_s.append(min((c for _t, c in pairs), default=0.0))
        o_w.append(wr)
        # Van to vang ky tu 2 ben cho noi (vd '8911'+'115' that su co the la
        # '891115' - khong the chac 100% tu hinh), chi sua phan doc 2 lan.
        o_seam.append({p_ for p_ in cands[tt][1:]} | {p_ - 1 for p_ in cands[tt][1:]})
    return o_t, o_b, o_s, o_w, n_merged, o_seam


def _crosscheck_units_ascii(arr, text, word_result, second):
    """Han: kiem cheo TUNG TU co chu so/chu Latin bang mo hinh phu.

    Mo hinh phu (PP-OCRv6) khong doc duoc Hangul: doc ca dong thi chi ra
    dau cau (do that: '. ,.'). Vi vay chi cat dung khung tu chua ky tu
    ASCII (vd '13이/80mmHg' - lieu thuoc, huyet ap, don vi) va doc lai tu
    do. Tra ve (text_moi, units, so_cho_lech)."""
    lu = _line_units(text, word_result)
    if lu is None:
        return text, None, 0
    chars, units = lu
    boxes = []
    for item in word_result or []:
        try:
            boxes.append(item[2])
        except Exception:  # noqa: BLE001
            boxes.append(None)
    h, w = arr.shape[:2]
    n_total = 0
    for k, u in enumerate(units):
        if not any(ord(c) < 128 and c.isalnum() for c in u["text"]):
            continue
        if k >= len(boxes) or boxes[k] is None:
            continue
        x0, y0, x1, y1 = _quad_rect(boxes[k], w, h, pad=6)
        t2, w2 = _rec_only(second, arr[y0:y1, x0:x1])
        nt, nu, nd = crosscheck_line_cjk(
            u["text"], [(u["text"], u["conf"] / 100.0)], t2, w2, "ascii"
        )
        if nd:
            n_total += nd
            units[k] = nu[0] if nu else u
            units[k]["text"] = nt
    # Ghep lai text dong theo don vi moi (giu khoang trang goc)
    out, done = [], set()
    for c, idx in chars:
        if idx is None:
            out.append(c)
        elif idx not in done:
            out.append(units[idx]["text"])
            done.add(idx)
    return "".join(out), units, n_total


def find_orphan_ink(ink, rects, char_h):
    """Cum muc CO KICH THUOC CHU nam NGOAI moi khung dong da doc.

    Dung cho RapidOCR (Trung/Nhat/Han): mo hinh det co the bo qua ca 1 ky
    hieu le (do that tren scan XFUND: '$', '•', ')' trong o trong, chu 印
    trong vong con dau) - khong co chu nao de to vang. Loai ke bang/khung
    (dai hon 1.8 lan chieu cao chu) va cham bui (nho hon 1/4 chieu cao
    chu). Cum gan nhau (cung hang, cach < 0.35 chu) gop thanh 1 vung.
    Tra ve list (x0, y0, x1, y1).
    """
    import numpy as np

    try:
        import cv2
    except Exception:  # noqa: BLE001
        return []
    if ink is None or char_h <= 0:
        return []
    H, W = ink.shape
    m = ink.astype(np.uint8)
    for x0, y0, x1, y1 in rects:
        m[max(0, int(y0) - 2) : int(y1) + 3, max(0, int(x0) - 2) : int(x1) + 3] = 0
    n, _lab, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    ch = float(char_h)
    cands = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if w > 1.8 * ch or h > 1.8 * ch:
            continue
        if max(w, h) < 0.25 * ch or a < 0.02 * ch * ch:
            continue
        cands.append([x, y, x + w, y + h])
    cands.sort(key=lambda r: (r[1], r[0]))
    groups = []
    for r in cands:
        for g in groups:
            vo = min(g[3], r[3]) - max(g[1], r[1])
            gap = max(r[0] - g[2], g[0] - r[2], 0)
            if vo > 0.3 * ch and gap < 0.35 * ch and max(g[2], r[2]) - min(g[0], r[0]) < 4 * ch:
                g[0], g[1] = min(g[0], r[0]), min(g[1], r[1])
                g[2], g[3] = max(g[2], r[2]), max(g[3], r[3])
                break
        else:
            groups.append(list(r))
    return [tuple(g) for g in groups]


TABLE_CELL_MIN_CONF = 60.0  # o bang doc lai: tu duoi muc nay -> to vang


def recover_table_cells(img, blocks, tess_lang, best_dir=None, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doc lai CHU TRONG BANG ma luot doc ca trang bo sot (fix45 p3c).

    Do that 2026-11-25 (wintest syn_table, Tesseract 5 PSM 3 tren anh da
    nhi phan hoa): ca vung bang 5 hang x 3 cot bi coi la HINH - mat "Class",
    "IgG/IgA/IgM/IgE", "6.0 - 16.0"... (chi con "Range (g/L) Half-life
    (days)"); ban dich ra trang co o bang con chu goc tieng Anh ma bao cao
    van ghi 100%. Cach lam (bao thu, chi trong vung CO DUONG KE BANG):
      - mat na duong ke ca trang (scan_rules.page_rule_mask);
      - vung bang = cum duong ke (no 15 px) rong >= 25% trang;
      - muc chu (Otsu tren anh xam goc, tru duong ke) NGOAI moi khung dong
        da doc, kich thuoc chu (find_orphan_ink), gop theo hang trong cung
        1 o (khong vuot duong ke doc);
      - cat tung vung (duong ke to trang), doc PSM 7 mo hinh tot + nhanh;
        2 mo hinh khac nhau -> to vang; chi nhan khi con tu chac chan.
    Tra (blocks_moi, so_o_doc_lai). Loi -> tra nguyen (fail soft)."""
    try:
        import cv2
        import numpy as np

        from .scan_rules import page_rule_mask

        if not blocks:
            return blocks, 0
        rules = page_rule_mask(img, blocks)
        if rules is None:
            return blocks, 0
        W, H = img.size
        hs = sorted(max(1.0, float(b["bbox"][3]) - float(b["bbox"][1])) for b in blocks)
        ch = hs[(len(hs) - 1) // 2]
        grown = cv2.dilate(rules, np.ones((15, 15), np.uint8))
        n, _lab, st, _c = cv2.connectedComponentsWithStats(grown, 8)
        tables = []
        for i in range(1, n):
            x, y, w, h = (int(v) for v in st[i, :4])
            if w >= 0.25 * W and h >= 1.5 * ch:
                tables.append((x, y, x + w, y + h))
        if not tables:
            return blocks, 0
        gray = np.asarray(img.convert("L"))
        _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        rule_grow = cv2.dilate(rules, np.ones((5, 5), np.uint8)) > 0
        ink[rule_grow] = 0
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        keep = np.zeros_like(ink)
        for x0, y0, x1, y1 in tables:
            keep[y0:y1, x0:x1] = ink[y0:y1, x0:x1]
        rects = [tuple(b["bbox"]) for b in blocks]
        cands = find_orphan_ink(keep > 0, rects, ch)
        if not cands:
            return blocks, 0
        vrule = cv2.morphologyEx(
            rules, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, int(1.2 * ch))))
        )
        # gop cum cung hang, cach < 1.6 chu, khong co duong ke doc o giua -
        # lap toi khi on dinh (thu tu y lam "6.0 - 16.0" tach 2 manh chong nhau)
        groups = [list(r) for r in cands]

        def _joinable(g, r):
            vo = min(g[3], r[3]) - max(g[1], r[1])
            ho = min(g[2], r[2]) - max(g[0], r[0])
            # manh cua CUNG chu (chan chu 'g', chan '1' bi tach): chong theo x
            if ho >= 0.5 * min(g[2] - g[0], r[2] - r[0]) and vo > -0.4 * ch:
                return True
            if vo <= 0.3 * ch:
                return False
            a, b = (g[2], r[0]) if r[0] >= g[2] else (r[2], g[0])
            if b - a > 1.6 * ch:
                return False
            ya, yb = max(g[1], r[1]), min(g[3], r[3])
            return not (b > a and (vrule[ya:yb, a:b] > 0).any())

        changed = True
        while changed:
            changed = False
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    g, r = groups[i], groups[j]
                    if _joinable(g, r):
                        g[0], g[1] = min(g[0], r[0]), min(g[1], r[1])
                        g[2], g[3] = max(g[2], r[2]), max(g[3], r[3])
                        del groups[j]
                        changed = True
                        break
                if changed:
                    break
        groups = [g for g in groups if not (g[2] - g[0] < 0.3 * ch and g[3] - g[1] < 0.5 * ch)]
        # MINORFIX-B: manh vien chu tran ra ngoai khung tu (b05_p002: canh phai so '0' cua
        # '320' -> to ghep doc thanh '3' tin cay 68, chen IM LANG '320 3') -> bo.
        groups = [g for g in groups if not _is_glyph_sliver(g, rects, ch)]
        groups.sort(key=lambda g: (g[1], g[0]))
        if not groups:
            return blocks, 0
        from PIL import Image as _Im

        clean = gray.copy()
        clean[rules > 0] = 255
        # GHEP moi HANG BANG (cac vung cung dai y) thanh 1 hang cua 1 anh doc
        # (cach nhau 2 chu) -> doc 2 lan (mo hinh tot + nhanh) cho ca trang.
        # Doc ca hang chu khong tung o: o le "21" doc rieng ra "2]" (ca 2 mo
        # hinh, moi PSM), doc ca hang "IgG 6.0 - 16.0 21" thi dung (do that
        # syn_table 2026-11-25); 1 o / 1 lan goi = +160 s/trang (1.5 CPU).
        pad = max(6, int(0.3 * ch))
        gap = int(2 * ch)
        bands = []
        for gi, g in enumerate(groups):
            for bd in bands:
                if min(bd[3], g[3]) - max(bd[1], g[1]) > 0.3 * ch:
                    bd[0], bd[1] = min(bd[0], g[0]), min(bd[1], g[1])
                    bd[2], bd[3] = max(bd[2], g[2]), max(bd[3], g[3])
                    bd[4].append(gi)
                    break
            else:
                bands.append([g[0], g[1], g[2], g[3], [gi]])
        crops = []
        for bx0, by0, bx1, by1, _gis in bands:
            ox, oy = max(0, bx0 - pad), max(0, by0 - pad)
            crops.append((ox, oy, clean[oy : min(H, by1 + pad), ox : min(W, bx1 + pad)]))
        sw = max(c[2].shape[1] for c in crops) + 2 * gap
        sh = sum(c[2].shape[0] for c in crops) + gap * (len(crops) + 1)
        sheet = np.full((sh, sw), 255, np.uint8)
        rows, y = [], gap
        for ox, oy, c in crops:
            sheet[y : y + c.shape[0], gap : gap + c.shape[1]] = c
            rows.append((y, y + c.shape[0], ox - gap, oy - y))
            y += c.shape[0] + gap
        sheet_im = _Im.fromarray(sheet)
        views = []
        if best_dir:
            views.append(_tess_words(sheet_im, tess_lang, 6, best_dir))
        views.append(_tess_words(sheet_im, tess_lang, 6))
        # MINORFIX-B (b05_p002 that): o bang doc theo "to ghep" - ca 2 mo hinh cung doc
        # 'Yếu tố' -> 'Yêu tó' (tin cay 89-92) -> im lang. Dung luot ung vien LSTM nhu trang
        # thuong: dau thanh tieng Viet (A1) + dau cau (. , ; :) phan van -> to vang (khong doi chu).
        if not _is_cjk_tess(tess_lang):
            try:
                _hw = tess_tone_choices(sheet_im, tess_lang, 6)
                for _v in views:
                    if "vie" in str(tess_lang).split("+"):
                        flag_tone_alternatives(_v, _hw)
                        flag_mark_disagreement(_v, _hw)
                    flag_punct_alternatives(_v, _hw)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra ung vien LSTM o bang loi: {e}")

        def _per_group(ws):
            out = [[] for _ in groups]
            for w in ws:
                cy = (w["bbox"][1] + w["bbox"][3]) / 2
                for k, (r0, r1, dx, _dy) in enumerate(rows):
                    if r0 - 0.25 * gap <= cy <= r1 + 0.25 * gap:
                        cx = (w["bbox"][0] + w["bbox"][2]) / 2 + dx
                        for gi in bands[k][4]:
                            if groups[gi][0] - 0.5 * ch <= cx <= groups[gi][2] + 0.5 * ch:
                                out[gi].append(dict(w, _dx=dx, _dy=_dy))
                                break
                        break
            return [sorted(o, key=lambda w: w["bbox"][0]) for o in out]

        main_rows = _per_group(views[0])
        other_rows = _per_group(views[1]) if len(views) > 1 else [[] for _ in groups]

        def _ink_dots(g):
            # cham thap phan / dau phay tren MUC THAT (nua duoi o): mo hinh
            # tot bo mat cham nho ("0.4 - 2.5" -> "04-25", do that syn_table)
            x0, y0, x1, y1 = g
            m = keep[y0 : y1 + 1, x0 : x1 + 1]
            nn, _l, ss, _c = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
            hh = max(1, y1 - y0)
            cnt = 0
            for q in range(1, nn):
                qx, qy, qw, qh, qa = (int(v) for v in ss[q])
                if max(qw, qh) <= 0.3 * ch and qa >= 4 and qy >= 0.55 * hh:
                    cnt += 1
            return cnt

        added = []
        for k in range(len(groups)):
            gx0, gy0, gx1, gy1 = groups[k]
            cands_k = [c for c in (main_rows[k], other_rows[k]) if c]
            if not cands_k:
                continue
            texts = [" ".join(w["text"] for w in c) for c in cands_k]
            differ = len(texts) > 1 and texts[0].replace(" ", "") != texts[1].replace(" ", "")
            dots = _ink_dots(groups[k]) if differ or len(texts) > 1 else 0

            def _score(i, c, t):
                ws = [(w["text"], w["conf"], 0, False, 0) for w in c]
                ok = bool(strip_noise_words(ws, gy1 - gy0)[0])
                nd = sum(t.count(p) for p in ".,")
                return (ok, nd == dots, len(c), -i)

            best_i = max(range(len(cands_k)), key=lambda i: _score(i, cands_k[i], texts[i]))
            main = cands_k[best_i]
            other = texts[1 - best_i] if len(texts) > 1 else None
            words = [
                (
                    w["text"],
                    w["conf"],
                    w["bbox"][0] + w["_dx"],
                    bool(differ) or w["conf"] < TABLE_CELL_MIN_CONF,
                    w["bbox"][2] + w["_dx"],
                )
                for w in main
            ]
            kept_w, _d = strip_noise_words(words, gy1 - gy0)
            if not kept_w:
                continue
            bx0 = min(t[2] for t in kept_w)
            bx1 = max(t[4] for t in kept_w)
            by0 = min(w["bbox"][1] + w["_dy"] for w in main)
            by1 = max(w["bbox"][3] + w["_dy"] for w in main)
            confs = [t[1] for t in kept_w if t[1] >= 0]
            conf = round(sum(confs) / len(confs), 1) if confs else 0.0
            # fix45 p3c (do that bia sach thu nghiem: 2 "o" doc lai tu NET VE cua hinh bia
            # - chu rac "a OE a Pie ae" - lam trang bi tinh CHUA 100%): o phai
            # giong CHU: >= 70% ky tu chu/so/dau so lieu, khong qua nua tu la manh 1-2 ky
            # tu (khi >= 4 tu), 2 mo hinh khac nhau thi tin cay TB >= 50.
            _ct = "".join(t[0] for t in kept_w)
            _alnum = sum(ch.isalnum() or ch in ".,-–<>/%()+" for ch in _ct) / max(1, len(_ct))
            _short = sum(1 for t in kept_w if len(t[0].strip(".,;:")) <= 2)
            if (_alnum < 0.7 or (len(kept_w) >= 4 and _short * 2 > len(kept_w))
                    or (differ and conf < 50)):
                continue
            if differ:
                conf = min(conf, flag_conf)
            added.append(
                {
                    "text": " ".join(t[0] for t in kept_w),
                    "bbox": (bx0, by0, bx1, by1),
                    "conf": conf,
                    "engine": "tesseract",
                    # FIX-F9 (ROOTCAUSE-2b item 1): co bat dong (2 view doc khac nhau,
                    # hoac tin cay thap trong o bang) di theo tu vao block de
                    # _ocr_word_doubt to vang o muc tu.
                    "words": [
                        {**{"text": t[0], "conf": t[1]},
                         **({"crosscheck": True} if t[3] else {})}
                        for t in kept_w
                    ],
                    "crosscheck_diff": sum(1 for t in kept_w if t[3]),
                    "ink_gap": 0,
                    "table_reread": 1,
                    "alt_text": other if differ else None,
                }
            )
        if not added:
            return blocks, 0
        log_event("INFO", "OCR-TABLE", f"Doc lai {len(added)} o bang bi bo sot")
        return list(blocks) + added, len(added)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-OCR-02", f"Doc lai o bang loi: {e}")
        return blocks, 0


# ------------------------------------------------------------------ FIXR (v1.6.7)
# Loi ngam ve SO tren sach that cua user (REALBOOK 2026-11-28): so mu bi ha dong
# ('1,2-1,5.10^6' -> '1,2-1,5.106'), muc luc mat so thu tu ('2. Benh' -> '. Benh')
# va cot so trang bi gom thanh 1 dong, o bang co lieu/don vi bi bo sot HOAN TOAN.
# flag_number_layout: luat chuoi DON GIAN tren tung dong OCR - CHI THEM TO VANG,
# KHONG BAO GIO doi chu.
_EXP_LOST_RE = re.compile(r"(\d+)([.,])(\d+)([.,])(10\d{1,2})(?!\d)")
_EXP_X_RE = re.compile(r"\d\s?[x×*]\s?10\d{1,2}(?!\d)")


def exponent_lost(tok):
    """'1,2-1,5.106' / '2,5.103' / '3x106': so mu cua 10 bi ha xuong dong (10^6
    -> 106). Bo qua nhom hang nghin ('1.200.100': 2 dau giong nhau + nhom 3 so)."""
    t = str(tok or "")
    for m in _EXP_LOST_RE.finditer(t):
        if m.group(2) == m.group(4) and len(m.group(3)) == 3:
            continue
        return True
    return bool(_EXP_X_RE.search(t))


_INT_TOK = re.compile(r"^\d{1,4}$")
_SPLIT_NUM_RE = re.compile(r"\S*\d[ \t]+[.,]\d\S*")


# FIXEYE F5 (PC gate G2 trang 8, sach scan nguoi dung: "gp 41" doc thanh "gp 4Ì" -> ban dich "gp 4ì",
# khong vang): so dinh ngay sau la chu cai GIONG CHU SO (I/i/O co dau) = so bi doc nham -> to vang
# (KHONG tu sua). "CD4", "IgG1", "gp120", "LEC15", "2l" (lit) khong khop.
_DIGIT_CONFUSABLE_RE = re.compile(r"^[(\[]?\d+[IÌÍỈĨỊìíỉĩịOÒÓỎÕỌòóỏõọ][.,;:)\]]?$")


def flag_number_layout(blocks, text=None):
    """Luat re (FIXR R1/R2) -> list chu/CUM chu can to vang (khop nguyen chuoi trong
    review_nav, nen cum '. Benh' chi to dung cho do, khong to moi dau cham).
      - token mat so mu (exponent_lost);
      - token '.' dung rieng truoc chu viet hoa: so thu tu muc bi mat ('2. Benh' ->
        '. Benh') -> to cum '. Benh';
      - >= 4 so nguyen lien tiep khong giam trong 1 dong (cot so trang muc luc bi
        tach khoi dong va gom lai) -> to ca cum.
    text: chu trang (neu co) - cum khong co trong chu trang thi to tu le."""
    out = []

    def _add(x):
        if x and x not in out:
            out.append(x)

    for b in blocks or []:
        ws = [str(w.get("text", "")) for w in (b.get("words") or []) if str(w.get("text", "")).strip()]
        btxt = str(b.get("text") or "")
        # FIXS R3c: so bi TACH boi dau cach truoc dau thap phan/phan cach ('0,7-1 ,2' tu
        # o '0,7-1,2') - chu in khong bao gio co ' ,2' -> to CA CUM (khong phu thuoc dpi).
        for m in _SPLIT_NUM_RE.finditer(btxt):
            _add(m.group())
        for t in ws:
            if _DIGIT_CONFUSABLE_RE.match(t):
                _add(t)
        run = []
        for i, t in enumerate(ws + [""]):
            if i < len(ws) and exponent_lost(t):
                _add(t)
            if i < len(ws) and t in (".", "·") and i + 1 < len(ws) and ws[i + 1][:1].isupper():
                ph = f"{t} {ws[i + 1]}"
                if ph in btxt and (text is None or ph in text):
                    _add(ph)
                else:
                    _add(ws[i + 1])
            if i < len(ws) and _INT_TOK.match(t) and (not run or int(t) >= int(run[-1])):
                run.append(t)
                continue
            if len(run) >= 4:
                ph = " ".join(run)
                if ph in btxt and (text is None or ph in text):
                    _add(ph)
                else:
                    for x in run:
                        _add(x)
            run = [t] if i < len(ws) and _INT_TOK.match(t) else []
    # Cot so trang muc luc: moi so 1 dong OCR rieng (cung cot) roi bi ghep lien nhau
    # vao chu trang ('... nguoi 13 17 22 26 ...') -> >= 4 dong 1-so-nguyen lien tiep.
    run = []
    for b in list(blocks or []) + [None]:
        ws = [] if b is None else [str(w.get("text", "")) for w in (b.get("words") or [])
                                   if str(w.get("text", "")).strip()]
        if len(ws) == 1 and _INT_TOK.match(ws[0]):
            run.append(ws[0])
            continue
        if len(run) >= 4:
            ph = " ".join(run)
            if text is not None and ph in text:
                _add(ph)
            else:
                for x in run:
                    _add(x)
        run = []
    return out


UNREAD_INK_MIN_H = 0.45  # cum muc phai cao >= 0.45 x chieu cao dong (chu, khong phai bui)
UNREAD_INK_MAX_SIDE = 3300  # px canh dai toi da khi tim muc bi sot


def flag_unread_ink(img, blocks, skip=None, tess_lang=None, best_dir=None, lone=None, added=None, mask=None):
    """FIXR R2b/R3 - luat DON GIAN: cum muc co KICH THUOC CHU nam CUNG HANG voi mot
    dong da doc nhung NGOAI moi khung dong OCR (o bang bi bo sot hoan toan: '200-400mg/dl';
    so trang muc luc '5', '7', '11' o cot rieng) -> khong co chu nao de to vang. Bao +
    to vang chu GAN NHAT cung hang (khong doc lai, khong chen, khong doi chu).
    Duong ke bang bi loai (scan_rules.page_rule_mask). Tra (list chu vang, so cho)."""
    import numpy as np

    try:
        import cv2
    except Exception:  # noqa: BLE001
        return [], 0
    bl = [b for b in blocks or [] if b.get("bbox") and any(str(w.get("text", "")).strip()
                                                          for w in (b.get("words") or []))]
    if not bl:
        return [], 0
    from .scan_rules import page_rule_mask

    hs = sorted(max(1.0, float(b["bbox"][3]) - float(b["bbox"][1])) for b in bl)
    ch = hs[(len(hs) - 1) // 2]
    # Trang scan rat lon (650 dpi, 4488x6377): thu ve ~3300 px de nhanh (do that VM:
    # 10,5 s -> xem REPORT_FIXR); toa do khung dong thu theo cung ty le.
    s = min(1.0, UNREAD_INK_MAX_SIDE / float(max(img.size)))
    if s < 1.0:
        img = img.resize((max(1, round(img.size[0] * s)), max(1, round(img.size[1] * s))), 1)
        bl = [dict(b, bbox=tuple(float(v) * s for v in b["bbox"])) for b in bl]
        ch *= s
    gray = np.asarray(img.convert("L"))
    _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    rules = page_rule_mask(img, bl)
    if rules is not None:
        ink[cv2.dilate(rules, np.ones((5, 5), np.uint8)) > 0] = 0
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    boxes = [tuple(float(v) for v in b["bbox"]) for b in bl]
    # dau/chan trang da bo (filter_header_footer) -> khong phai muc bi sot
    groups = find_orphan_ink(ink > 0, boxes + [tuple(float(v) * s for v in m) for m in (mask or [])], ch)
    groups = [list(g) for g in groups if g[3] - g[1] >= UNREAD_INK_MIN_H * ch]
    # gop cac cum cung hang, cach < 1.5 chu (1 o / 1 so = 1 cho)
    merged = True
    while merged:
        merged = False
        for a in range(len(groups)):
            for c in range(a + 1, len(groups)):
                g, r = groups[a], groups[c]
                if min(g[3], r[3]) - max(g[1], r[1]) > 0.3 * ch and max(r[0] - g[2], g[0] - r[2]) < 1.5 * ch:
                    groups[a] = [min(g[0], r[0]), min(g[1], r[1]), max(g[2], r[2]), max(g[3], r[3])]
                    del groups[c]
                    merged = True
                    break
            if merged:
                break
    # vung OCR hong (failed_regions) da duoc bao rieng + giu anh goc -> khong tinh lai o day
    sk = [tuple(float(v) * s for v in r) for r in (skip or [])]
    groups = [g for g in groups if not any(g[0] >= r[0] - 2 and g[2] <= r[2] + 2 for r in sk)]
    # MINORFIX-B: manh vien chu tran ra ngoai khung -> KHONG doc lai (doc ra chu rac), van bao nhu cu
    slivers = [g for g in groups if _is_glyph_sliver(g, boxes, ch)]
    out, n = [], 0
    # MINORFIX-B A14: cum muc KHONG cung hang voi dong nao (truoc day bo qua im lang).
    # Chi xet trong vung chu (khung bao moi dong +- 1 dong); qua nhieu cum le -> hinh ve.
    if boxes:
        X0, X1 = min(b[0] for b in boxes) - 2 * ch, max(b[2] for b in boxes) + 2 * ch
        Y0, Y1 = min(b[1] for b in boxes) - 3 * ch, max(b[3] for b in boxes) + 3 * ch
    lone_g = []
    for g in groups:
        if any(_vfrac(g, bb) >= 0.6 and bb[1] - 0.25 * ch <= (g[1] + g[3]) / 2 <= bb[3] + 0.25 * ch
               for bb in boxes):
            continue
        if X0 <= g[0] and g[2] <= X1 and Y0 <= g[1] and g[3] <= Y1:
            lone_g.append(g)
    if len(lone_g) > UNREAD_LONE_MAX:
        log_event("INFO", "E-OCR-02", f"{len(lone_g)} cum muc le ngoai dong - qua nhieu (hinh ve?), khong bao")
        lone_g = []
    for g in groups:
        row = [i for i, bb in enumerate(boxes) if _vfrac(g, bb) >= 0.6
               and bb[1] - 0.25 * ch <= (g[1] + g[3]) / 2 <= bb[3] + 0.25 * ch]
        if not row:
            if g not in lone_g:
                continue
            # A14: doc lai (A13 cach doc) -> them khoi vang; khong doc duoc -> bao + to vang
            # 2 tu cua dong GAN NHAT (anh goc o cho do duoc giu nguyen khi xuat).
            rd = _reread_ink_group(img, g, ch, s, tess_lang, best_dir) if tess_lang and g not in slivers else None
            if rd and added is not None:
                added.append(rd)
                if rd["words"][0]["text"] not in out:
                    out.append(rd["words"][0]["text"])
                n += 1
                continue
            if lone is not None:
                lone.append(tuple(v / s for v in g))
            i = min(range(len(boxes)), key=lambda i: min(abs(boxes[i][1] - g[3]), abs(g[1] - boxes[i][3])))
            ws = [str(w.get("text", "")) for w in bl[i]["words"] if str(w.get("text", "")).strip()]
            t = " ".join(ws[-2:] if boxes[i][1] < g[1] else ws[:2])
            n += 1
            if t and any(c.isalnum() for c in t) and t not in out:
                out.append(t)
            continue
        i = min(row, key=lambda i: max(0.0, boxes[i][0] - g[2], g[0] - boxes[i][2]))
        # A13 (Fibrinogen b05_p002): o bang bi bo sot o dpi goc -> doc lai rieng o do
        # (phong 2x nhu luot doc cu) -> chen chu VANG; khong doc duoc -> nhu cu (bao + vang).
        rd = _reread_ink_group(img, g, ch, s, tess_lang, best_dir) if tess_lang and g not in slivers else None
        if rd and added is not None:
            rd["_after"] = bl[i]
            added.append(rd)
            if rd["words"][0]["text"] not in out:
                out.append(rd["words"][0]["text"])
            n += 1
            continue
        ws = [str(w.get("text", "")) for w in bl[i]["words"] if str(w.get("text", "")).strip()]
        # CUM 2 tu sat cho bi sot (vd 'giới thiệu', 'the conformation'): man soat chi to
        # DUNG cho do - 1 tu le ('the', '.', ',') se to moi lan xuat hien tren trang.
        t = " ".join(ws[-2:] if boxes[i][2] <= g[0] else ws[:2])
        if not any(c.isalnum() for c in t):
            continue
        n += 1
        if t and t not in out:
            out.append(t)
    return out, n


def _is_glyph_sliver(g, rects, ch):
    """Cum muc HEP (< 0.3 chu) sat canh trai/phai 1 khung tu da doc (cach < 0.3 chu, cung
    hang): la phan net cua chu do tran ra ngoai khung (lam tron toa do khi phong/thu anh),
    khong phai chu bi sot."""
    if g[2] - g[0] >= 0.3 * ch:
        return False
    for r in rects:
        vo = min(g[3], r[3]) - max(g[1], r[1])
        if vo < 0.5 * min(g[3] - g[1], r[3] - r[1]):
            continue
        if max(g[0] - r[2], r[0] - g[2]) < 0.3 * ch and (g[3] - g[1]) >= 0.6 * (r[3] - r[1]):
            return True  # cao gan bang chu (dau . , ngan hon -> khong tinh)
    return False


UNREAD_LONE_MAX = 6  # > 6 cum muc le ngoai moi dong tren 1 trang -> coi la hinh ve, khong bao


def _reread_ink_group(img_small, g, ch, s, tess_lang, best_dir):
    """Doc lai 1 cum muc bi bo sot (toa do g theo anh da thu ty le s). Cat tu anh
    THU NHO (img_small, ~3300 px), phong sao cho chu cao ~ 2x (cach doc cu 300 dpi x 2
    doc duoc o Fibrinogen), PSM 7, ca mo hinh nhanh va tot. Chi nhan khi co chu/so tin
    cay (TB >= INK_GAP_MIN_MEAN_CONF, moi tu >= INK_GAP_MIN_WORD_CONF). Tra block
    (toa do anh GOC, moi tu to vang) hoac None."""
    from PIL import Image as _Image

    W, H = img_small.size
    p = max(4, int(0.4 * ch))
    x0, y0, x1, y1 = max(0, int(g[0]) - p), max(0, int(g[1]) - p), min(W, int(g[2]) + p), min(H, int(g[3]) + p)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    crop = img_small.convert("L").crop((x0, y0, x1, y1))
    canvas = _Image.new("L", (crop.width + 2 * p, crop.height + 2 * p), 255)
    canvas.paste(crop, (p, p))
    best = None
    for k in sorted({max(1.0, 40.0 / max(1.0, ch)), max(1.0, 22.0 / max(1.0, ch))}):
        im = canvas if k == 1.0 else canvas.resize((round(canvas.width * k), round(canvas.height * k)), _Image.LANCZOS)
        for td in ((None, best_dir) if best_dir else (None,)):
            try:
                cand = [c for c in _tess_words(im, tess_lang, 7, td) if c["text"].strip()]
            except Exception:  # noqa: BLE001
                continue
            real = [c for c in cand if any(ch_.isalnum() for ch_ in c["text"])]
            cs = [float(c["conf"]) for c in real]
            if not real or min(cs) < INK_GAP_MIN_WORD_CONF or sum(cs) / len(cs) < INK_GAP_MIN_MEAN_CONF:
                continue
            if best is None or sum(cs) / len(cs) > best[0]:
                best = (sum(cs) / len(cs), real)
    if best is None:
        return None
    text = join_ocr_words([c["text"] for c in best[1]])
    gb = tuple(v / s for v in g)
    return {
        "text": text,
        "bbox": gb,
        "conf": CROSSCHECK_FLAG_CONF,
        "engine": "tesseract",
        "words": [{"text": c["text"], "conf": min(CROSSCHECK_FLAG_CONF, max(1.0, float(c["conf"])))} for c in best[1]],
        "crosscheck_diff": len(best[1]),
        "ink_gap": len(best[1]),
    }


def _vfrac(a, b):
    ov = min(a[3], b[3]) - max(a[1], b[1])
    return ov / max(1.0, min(a[3] - a[1], b[3] - b[1]))


ORPHAN_DARK_FRAC = 0.5  # muc le phai dam hon diem giua (net chu, mau giay)


def _recover_orphan_ink_cjk(arr, engine, boxes, w, h, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doc lai cac ky hieu le bi bo sot (find_orphan_ink) bang mo hinh nhan
    dang, them thanh block rieng LUON to vang. Tra ve list block."""
    import numpy as np

    try:
        import cv2
    except Exception:  # noqa: BLE001
        return []
    rects = [_quad_rect(b, w, h, pad=0) for b in boxes]
    hs = sorted(r[3] - r[1] for r in rects if r[3] > r[1])
    if not hs:
        return []
    ch = hs[len(hs) // 2]
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY) if arr.ndim == 3 else arr
    _t, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = bw > 0
    # Do dam net chu THAT cua trang (trong cac hop det) va mau giay: vet o /
    # vet ban nhat hon han net in (do that 2026-11-23: trang ko "stain" 200
    # dpi, vet o p10 = 194 trong khi chu p10 = 58, giay 222 -> doc thanh "X"
    # rac; ky hieu that bi sot tren XFUND p10 0-96, giay 254). Vung nhat hon
    # diem giua (chu, giay) -> khong phai muc in, bo qua.
    inside = np.zeros_like(ink)
    for rx0, ry0, rx1, ry1 in rects:
        inside[ry0:ry1, rx0:rx1] = True
    tpx = gray[ink & inside]
    if tpx.size == 0:
        return []
    text_dark = float(np.percentile(tpx, 10))
    paper = float(np.median(gray))
    dark_max = text_dark + ORPHAN_DARK_FRAC * max(0.0, paper - text_dark)
    out = []
    for x0, y0, x1, y1 in find_orphan_ink(ink, rects, ch):
        px = gray[y0:y1, x0:x1][ink[y0:y1, x0:x1]]
        if px.size == 0 or float(np.percentile(px, 10)) > dark_max:
            continue
        p = max(4, int(0.3 * ch))
        cx0, cy0 = max(0, x0 - p), max(0, y0 - p)
        cx1, cy1 = min(w, x1 + p), min(h, y1 + p)
        try:
            t, wr = _rec_only(engine, np.ascontiguousarray(arr[cy0:cy1, cx0:cx1]))
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Doc lai ky hieu bi sot loi: {e}")
            continue
        t = "".join((t or "").split())
        if not t:
            continue
        pairs = _wr_pairs(wr)
        sc = min([float(s) for _, s in pairs] or [0.0])
        out.append(
            {
                "text": t,
                "bbox": (x0, y0, x1, y1),
                "conf": min(flag_conf, round(sc * 100, 1)) or 1.0,
                "engine": "rapidocr",
                "words": [{"text": t, "conf": min(flag_conf, round(sc * 100, 1)) or 1.0}],
                "crosscheck_diff": 0,
                "ink_gap": 1,
            }
        )
    return out


# Lap ky tu kieu CTC (do that CI run #37, MS Gothic 5.32 tren Windows,
# 2026-11-23): mo hinh rec doc 1 chu "に" thanh "にに" - 2 khung ky tu hep
# canh nhau (517-540 va 540-564, moi khung ~23 px trong khi chu day du ~33 px)
# CHUNG 1 hinh chu. Ban doc thu nhat tin cay 0.49 (bi to vang), ban thu hai
# 0.998 -> nguoi doc thay "にに" va khong biet ban nao thua. Quyet dinh bang
# MUC that tren anh (khong theo mau chu): do be rong vung co muc giua 2 ky tu
# lang gieng. 1 hinh chu -> muc <= ~1 o chu; 2 chu that ("しし", "々") -> muc
# >= 1 buoc chu + be rong 1 net. Chi XOA khi la chu toan khoan (W/F) va muc
# ro rang chi 1 o; vung lung chung thi chi to vang ca 2; chu so/Latin KHONG
# BAO GIO xoa (vd "11" that co the hep) - chi to vang.
# Nguong tu do that (2026-11-23, 97 cap lap THAT tren Noto Sans/Serif/Sans-Bold
# x 32/40/48 px + trang sach zh/ja): chu toan khoan lap that >= 1.67 (こ, ま),
# chu Han >= 2.02; ca CI (1 chu doc 2 lan) = 0.94.
CTC_DUP_DROP_RATIO = 1.2
CTC_DUP_FLAG_RATIO = 1.4
# Chu nua khoan (so, Latin): o tham chieu la trung vi khung nua khoan cua
# dong - bi "m", "H", "g" rong keo len; "00"/"11" that do duoc >= 1.27.
# Chu nua khoan KHONG BAO GIO bi xoa, chi to vang khi muc ro rang < 1 o.
CTC_DUP_FLAG_RATIO_HALF = 0.85


def _wr_box_x(item):
    try:
        xs = [float(p[0]) for p in item[2]]
        return min(xs), max(xs)
    except Exception:  # noqa: BLE001
        return None


def fix_ctc_repeats(arr, text, word_result, flag_conf=None):
    """Sua/to vang ky tu bi doc lap 2 lan (CTC) trong 1 dong RapidOCR co det.

    Tra ve (text, word_result, n_drop, flag_idx): word_result moi (bo ban
    lap), flag_idx = chi so (trong word_result moi) cac ky tu phai to vang."""
    import numpy as np

    items = list(word_result or [])
    if len(items) < 2 or any(len(it) < 3 for it in items):
        return text, word_result, 0, set()
    chars = [str(it[0]) for it in items]
    if "".join(chars) != "".join((text or "").split()):
        return text, word_result, 0, set()
    xs = [_wr_box_x(it) for it in items]
    if any(x is None for x in xs):
        return text, word_result, 0, set()

    def full(c):
        return len(c) == 1 and unicodedata.east_asian_width(c) in ("W", "F")

    wf = [x1 - x0 for (x0, x1), c in zip(xs, chars) if full(c) and x1 - x0 > 0]
    wh = [x1 - x0 for (x0, x1), c in zip(xs, chars) if not full(c) and x1 - x0 > 0]
    W = float(np.median(wf)) if len(wf) >= 3 else None
    Wh = float(np.median(wh)) if len(wh) >= 3 else None
    if W is None and Wh is None:
        return text, word_result, 0, set()
    try:
        ys = [float(p[1]) for it in items for p in it[2]]
        y0, y1 = int(max(0, min(ys))), int(min(arr.shape[0], max(ys)))
    except Exception:  # noqa: BLE001
        return text, word_result, 0, set()
    if y1 - y0 < 4:
        return text, word_result, 0, set()
    g = arr[y0:y1]
    if g.ndim == 3:
        g = g.mean(axis=2)
    paper = float(np.median(g))
    dark = float(np.percentile(g, 2))
    if paper - dark < 40:
        return text, word_result, 0, set()
    ink_cols = (g < (paper + dark) / 2).any(axis=0)
    drop, flag = set(), set()
    i = 0
    while i < len(items) - 1:
        a, b = chars[i], chars[i + 1]
        if a != b or a.isspace() or i in drop:
            i += 1
            continue
        ref_w = W if full(a) else Wh
        if ref_w is None:
            i += 1
            continue
        # Cac doan muc lien (theo cot) co TAM nam trong 2 khung ky tu lap;
        # doan muc cua chu lang gieng (khung CTC hay lech vai px) bi loai.
        u0, u1 = xs[i][0], xs[i + 1][1]
        lo = max(0, int(u0 - ref_w))
        hi = min(len(ink_cols), int(math.ceil(u1 + ref_w)))
        cols = np.nonzero(ink_cols[lo:hi])[0] + lo
        first = last = None
        if cols.size:
            cuts = np.nonzero(np.diff(cols) > 1)[0]
            starts = np.concatenate(([cols[0]], cols[cuts + 1]))
            ends = np.concatenate((cols[cuts], [cols[-1]]))
            for s0, e0 in zip(starts, ends):
                if u0 <= (s0 + e0) / 2.0 <= u1:
                    first = s0 if first is None else first
                    last = e0
        if first is None:
            i += 1
            continue
        ratio = float(last - first + 1) / max(1.0, ref_w)
        if full(a) and ratio <= CTC_DUP_DROP_RATIO:
            # 1 hinh chu doc 2 lan. FIX-F9 NOGUESS (user 01/12 23:29): KHONG bo ky tu ma OCR doc ra -
            # giu ca 2, TO VANG ca 2 (nguoi doc so voi anh goc).
            flag.update((i, i + 1))
            i += 2
            continue
        if ratio <= (CTC_DUP_FLAG_RATIO if full(a) else CTC_DUP_FLAG_RATIO_HALF):
            flag.update((i, i + 1))
        i += 1
    if not drop and not flag:
        return text, word_result, 0, set()
    new_items, remap = [], {}
    for k, it in enumerate(items):
        if k in drop:
            continue
        remap[k] = len(new_items)
        new_items.append(it)
    if drop:
        # xoa dung ky tu thua trong text (giu nguyen khoang trang)
        nth = sorted(drop)
        out, k = [], 0
        for c in text:
            if c.isspace():
                out.append(c)
                continue
            if k not in nth:
                out.append(c)
            k += 1
        text = "".join(out)
        log_event(
            "INFO",
            "E-OCR-02",
            f"RapidOCR doc lap {len(drop)} ky tu (CTC) - da bo ban lap, to vang ky tu con lai",
        )
    flag_idx = {remap[k] for k in flag if k in remap}
    if isinstance(word_result, tuple):
        new_items = tuple(new_items)
    return text, new_items, len(drop), flag_idx


def ocr_rapidocr(img, tess_lang, crosscheck=True, tesseract_cmd=None):
    """OCR CJK bang RapidOCR. img: PIL (anh goc, khong nhi phan).

    Moi dong = 1 block {text, bbox, conf 0-100, engine, words, crosscheck_diff};
    words = tung ky tu (Trung/Nhat) hoac tung tu (Han) voi do tin cay
    THAT cua mo hinh (khong lam dep so)."""
    import numpy as np

    plan = rapid_plan_for(tess_lang)
    if plan is None:
        raise RuntimeError(f"RapidOCR không hỗ trợ ngôn ngữ {tess_lang}")
    prim_key, sec_key, mode = plan
    arr = np.array(img.convert("RGB"))
    h, w = arr.shape[:2]
    res = _rapid_engine(prim_key)(
        arr, use_det=True, use_cls=False, use_rec=True, return_word_box=True
    )
    txts = list(res.txts or [])
    boxes = list(res.boxes) if res.boxes is not None else []
    scores = list(res.scores or [])
    wres = list(res.word_results or [])
    seams = [set() for _ in txts]
    if len(txts) > 1 and mode != "ascii":
        txts, boxes, scores, wres, _n_merge, seams = merge_overlapping_det(
            arr, _rapid_engine(prim_key), txts, boxes, scores, wres
        )
    n_ctc = 0
    for i in range(len(txts)):
        if i >= len(wres):
            break
        try:
            t_, w_, nd_, fl_ = fix_ctc_repeats(arr, txts[i], wres[i])
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra ky tu doc lap loi: {e}")
            continue
        if nd_ or fl_:
            txts[i], wres[i] = t_, w_
            n_ctc += nd_
            if i < len(seams):
                seams[i] = set(seams[i]) | set(fl_)
    second = None
    if crosscheck and txts:
        try:
            second = _rapid_engine(sec_key)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem cheo RapidOCR ({sec_key}) loi: {e}")
    blocks = []
    for i, text in enumerate(txts):
        text = (text or "").strip()
        if not text:
            continue
        rect = _quad_rect(boxes[i], w, h, pad=0)
        wr = wres[i] if i < len(wres) else ()
        n_diff = 0
        units = None
        if second is not None:
            try:
                if mode == "ascii":
                    text, units, n_diff = _crosscheck_units_ascii(arr, text, wr, second)
                else:
                    x0, y0, x1, y1 = _quad_rect(boxes[i], w, h, pad=4)
                    t2, w2 = _rec_only(second, arr[y0:y1, x0:x1])
                    text, units, n_diff = crosscheck_line_cjk(text, wr, t2, w2, mode)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem cheo dong RapidOCR loi: {e}")
                units = None
        if units is None:
            lu = _line_units(text, wr)
            units = lu[1] if lu else [{"text": text, "conf": round(float(scores[i]) * 100, 1)}]
        sm_ = seams[i] if i < len(seams) else set()
        if sm_:
            live = [u for u in units if u["text"]]
            hit = []
            if live and "head" in sm_:
                hit.append(live[0])
            if live and "tail" in sm_:
                hit.append(live[-1])
            pos_ = 0
            for u in live:  # vi tri ky tu (bo khoang trang) cua cho noi da gop
                n_ = len("".join(u["text"].split()))
                if any(isinstance(q, int) and pos_ <= q < pos_ + n_ for q in sm_):
                    hit.append(u)
                pos_ += n_
            for u in hit:
                if u["conf"] > CROSSCHECK_FLAG_CONF:
                    u["conf"] = CROSSCHECK_FLAG_CONF
        confs = [u["conf"] for u in units if u["text"]]
        blocks.append(
            {
                "text": text,
                "bbox": rect,
                "conf": round(sum(confs) / len(confs), 1) if confs else 0.0,
                "engine": "rapidocr",
                "words": [u for u in units if u["text"]],
                "crosscheck_diff": n_diff,
            }
        )
    if crosscheck and boxes:
        # Ky hieu le bi bo sot hoan toan (khong co chu nao de to vang): tim
        # muc ngoai moi khung dong, doc lai, them block to vang.
        try:
            blocks.extend(_recover_orphan_ink_cjk(arr, _rapid_engine(prim_key), boxes, w, h))
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Kiem tra ky hieu bi sot loi: {e}")
    if crosscheck and tess_lang in TESS_SECOND_LANGS and pytesseract is not None:
        try:
            from PIL import ImageOps

            if tesseract_cmd:
                pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            tw = _tess_words(ImageOps.grayscale(img), tess_lang, 3)
            _n, extra = tess_second_flags(blocks, tw)
            blocks.extend(extra)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Doc doi chung Tesseract (CJK) loi: {e}")
    blocks.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return blocks


# Doc doc lap bang Tesseract de to vang (Trung/Nhat). RapidOCR co the BO
# SOT ky tu nho (vd "・" giua 2 chu, ngoac don le loi) ma khong de lai dau
# vet nao de to vang - do that tren scan XFUND: "保・年・住(無)" ->
# "保年住(無)" voi do tin cay cao. Tesseract doc CA TRANG 1 lan tren anh
# xam goc (cung toa do), ghep tu vao dong RapidOCR theo tam bbox, so 2 chuoi
# (NFKC - khac nhau chi o do rong dau cau khong tinh); cho nao lech thi to
# vang ky tu RapidOCR tuong ung (thieu ky tu -> to vang 2 ky tu ke ben).
# KHONG BAO GIO sua chu RapidOCR. Tieng Han khong dung (Tesseract kor do
# that CER 22.68% - qua kem de lam doi chung).
TESS_SECOND_LANGS = ("jpn", "chi_sim", "chi_tra")
# Chu Tesseract doc duoc ma RapidOCR khong co dong nao chua: them thanh
# block (to vang) neu do tin cay >= nguong nay, de khong mat chu im lang.
TESS_ADD_MIN_CONF = 80.0


def _nfkc(t):
    import unicodedata

    return unicodedata.normalize("NFKC", t)


def tess_second_flags(blocks, tess_words, flag_conf=CROSSCHECK_FLAG_CONF):
    """blocks: ket qua ocr_rapidocr (words = tung ky tu/cum). tess_words:
    _tess_words() tren CUNG anh. Danh dau (khong sua) chu lech; tra ve
    (so_cho_lech, block_moi_chi_tesseract_thay)."""
    import difflib

    # Moi tu Tesseract thuoc DUNG 1 dong RapidOCR: dong co phan chong theo
    # chieu doc lon nhat (>= 50% chieu cao nho hon) va tam x nam trong dong.
    # Do that 2026-11-22: ban truoc cho 1 tu thuoc nhieu dong (chi xet tam
    # +-0.25 chieu cao) -> chu cua DONG KE BEN lot vao, sach day dong bi to
    # vang 40-55% chu du RapidOCR doc dung het.
    assigned = [False] * len(tess_words)
    owner_of = [-1] * len(tess_words)
    for k, tw in enumerate(tess_words):
        bx0, by0, bx1, by1 = tw["bbox"]
        cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
        best, best_key = -1, None
        for bi, b in enumerate(blocks):
            x0, y0, x1, y1 = b["bbox"]
            hh = max(1.0, y1 - y0)
            if not (x0 - 0.5 * hh <= cx <= x1 + 0.5 * hh):
                continue
            ov = min(y1, by1) - max(y0, by0)
            frac = ov / max(1.0, min(y1 - y0, by1 - by0))
            if frac < 0.5:
                continue
            key = (frac, -abs(cy - (y0 + y1) / 2.0))
            if best_key is None or key > best_key:
                best, best_key = bi, key
        if best >= 0:
            owner_of[k] = best
            assigned[k] = True
    n_flag = 0
    for bi, b in enumerate(blocks):
        mine = [tw for k, tw in enumerate(tess_words) if owner_of[k] == bi]
        tline = _nfkc(
            "".join("".join(t["text"].split()) for t in sorted(mine, key=lambda t: t["bbox"][0]))
        )
        if not tline:
            continue
        units = b.get("words", [])
        chars, owner = [], []
        for ui, u in enumerate(units):
            for c in _nfkc("".join(u.get("text", "").split())):
                chars.append(c)
                owner.append(ui)
        rline = "".join(chars)
        if not rline or rline == tline:
            continue
        bad = set()
        sm = difflib.SequenceMatcher(None, rline, tline, autojunk=False)
        for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            if tag in ("replace", "delete"):
                bad.update(owner[i] for i in range(i1, i2))
            else:  # insert: RapidOCR thieu ky tu giua i1-1 va i1
                if i1 - 1 >= 0:
                    bad.add(owner[i1 - 1])
                if i1 < len(owner):
                    bad.add(owner[i1])
        for ui in bad:
            if units[ui].get("conf", 0) > flag_conf:
                units[ui]["conf"] = flag_conf
            units[ui]["crosscheck"] = "tesseract"
        if bad:
            n_flag += len(bad)
            b["crosscheck_diff"] = int(b.get("crosscheck_diff", 0) or 0) + len(bad)
    extra = []
    for k, tw in enumerate(tess_words):
        if assigned[k] or tw.get("conf", -1) < TESS_ADD_MIN_CONF:
            continue
        t = "".join(tw["text"].split())
        if not t or all(c in "|_-—~.,'`\"" for c in t):
            continue  # vach ke / vet ban, khong phai chu
        extra.append(
            {
                "text": t,
                "bbox": tw["bbox"],
                "conf": float(min(tw["conf"], flag_conf)),
                "engine": "tesseract",
                "words": [
                    {
                        "text": t,
                        "conf": float(min(tw["conf"], flag_conf)),
                        "crosscheck": "tesseract",
                    }
                ],
                "crosscheck_diff": 1,
            }
        )
    return n_flag, extra


# ------------------------------------------------------------------ hop nhat
def _overlap(a, b):
    """Ti le giao nhau theo chieu doc cua 2 bbox."""
    y0 = max(a[1], b[1])
    y1 = min(a[3], b[3])
    if y1 <= y0:
        return 0.0
    h = min(a[3] - a[1], b[3] - b[1])
    return (y1 - y0) / max(h, 1)


def merge_engine_results(primary, secondary, min_conf=60):
    """Hop nhat 2 ket qua: SO SANH CHEO tung khoi, lay ban co do tin
    cay cao hon (khong chi sua khoi yeu). Khoi nao yeu (< min_conf)
    thi uu tien ban phu du chi hon nhau 1-2 diem; khoi tin cay cao
    nhung SAI (vd: 92% sai vs 98% dung) cung duoc sua nho so sanh nay.
    """
    merged = []
    used_secondary = [False] * len(secondary)
    for b in primary:
        best = b
        for j, s in enumerate(secondary):
            if _overlap(b["bbox"], s["bbox"]) > 0.5 and s["conf"] > best["conf"]:
                # Khoi yeu: doi ngay khi ban phu tot hon. Khoi manh:
                # chi doi khi ban phu hon han (>= 5 diem) de tranh
                # nhay lung tung giua 2 engine gan nhu ngang nhau.
                if b["conf"] < min_conf or s["conf"] - b["conf"] >= 5:
                    best = dict(s)
                    used_secondary[j] = True
        merged.append(best)
    # Them khoi chi engine phu tim thay (dong moi hoan toan)
    for j, s in enumerate(secondary):
        if used_secondary[j]:
            continue
        if all(_overlap(s["bbox"], m["bbox"]) < 0.3 for m in merged):
            merged.append(s)
    merged.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return merged


def _unrotate_bbox(bbox, angle_deg, w, h):
    """Xoay nguoc bbox ve toa do truoc khi deskew. Cong thuc nguoc cua
    imageprep.rotate(img, angle) - da kiem chung bang diem thuc te:
    rotate() dua diem (x,y) toi (cx+dx*cos-dy*sin, cy+dx*sin+dy*cos)
    nen xoay nguoc dung dau nguoc lai. Goc < 0.15 do: rotate() khong
    xoay gi ca nen giu nguyen."""
    if abs(angle_deg) < 0.15:
        return bbox
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy = w / 2.0, h / 2.0
    pts = []
    for x, y in ((bbox[0], bbox[1]), (bbox[2], bbox[1]), (bbox[0], bbox[3]), (bbox[2], bbox[3])):
        dx, dy = x - cx, y - cy
        pts.append((cx + dx * ca + dy * sa, cy - dx * sa + dy * ca))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _to_page_coords(
    blocks, engine, col_x0_proc, col_x0_orig, scale_x, scale_y, angle=0.0, proc_size=None, margin=6
):
    """Dua bbox tu toa do anh cat ve toa do trang goc.

    Tesseract chay tren anh nhi phan DA PHONG (upscale) + DA XOAY
    (deskew): toa do cua no lon hon anh goc theo ty le scale VA lech
    do xoay - phai xoay nguoc goc deskew TRUOC khi nhan ty le, neu
    khong bbox block se lech khoi vi tri that tren anh goc (loi that:
    truoc day chi nhan ty le, bo qua xoay). EasyOCR/Paddle chay tren
    anh goc: chi can cong do lech cot.
    """
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        if engine == "tesseract":
            x_off = max(0, col_x0_proc - margin)
            bx0, by0, bx1, by1 = x0 + x_off, y0, x1 + x_off, y1
            if proc_size:
                bx0, by0, bx1, by1 = _unrotate_bbox(
                    (bx0, by0, bx1, by1), angle, proc_size[0], proc_size[1]
                )
            b["bbox"] = (
                round(bx0 * scale_x),
                round(by0 * scale_y),
                round(bx1 * scale_x),
                round(by1 * scale_y),
            )
        else:
            x_off = max(0, col_x0_orig - margin)
            b["bbox"] = (x0 + x_off, y0, x1 + x_off, y1)
    return blocks


def _ocr_columns(
    img,
    processed,
    cols_proc,
    cols_orig,
    scale,
    engine,
    tess_lang,
    info,
    psm,
    tesseract_cmd,
    careful,
    min_conf,
    avail,
    progress,
    angle=0.0,
    margin=6,
    gray=None,
):
    """OCR toan bo cot 1 luot voi 1 gia tri PSM. Tra ve (blocks, warnings).

    gray: anh xam da khu nen (cung toa do voi `processed`). Co thi
    Tesseract doc anh xam thay vi anh nhi phan - giu net dau tieng Viet
    tren trang mo (xem imageprep.preprocess return_gray).
    """
    scale_x, scale_y = scale
    rtl = bool(info.get("rtl"))
    # Chi giu cap cot hop le o CA 2 he toa do (anh goc va anh da xu ly)
    # de chi so cot khong bao gio lech nhau khi cat anh.
    pairs = [(p, o) for p, o in zip(cols_proc, cols_orig) if p[1] > p[0] and o[1] > o[0]]
    if not pairs:
        pairs = [((0, processed.size[0]), (0, img.size[0]))]
    col_imgs = split_page_columns(img, [o for _, o in pairs], margin=margin)
    col_imgs_bin = split_page_columns(processed, [p for p, _ in pairs], margin=margin)
    if gray is not None and gray.size == processed.size:
        col_imgs_tess = split_page_columns(gray, [p for p, _ in pairs], margin=margin)
    else:
        col_imgs_tess = col_imgs_bin
    # v1.6.6 (failover tu dong): thu tu engine cho moi cot — engine
    # chinh truoc, roi cac engine con lai theo thu tu uu tien cua he
    # chu (giong choose_engine). Engine nao loi thi TU CHUYEN sang
    # engine tiep theo ngay trong cot do, khong de ca trang OCR chet
    # vi 1 engine loi; engine moi duoc giu cho cac cot sau.
    _script = info.get("script", "latin")
    if _script in ("cjk", "thai", "arabic", "indic"):
        _order = ("rapidocr", "paddleocr", "easyocr", "tesseract")
    else:
        _order = ("tesseract", "paddleocr", "easyocr")
    _rapid_ok = rapid_plan_for(tess_lang) is not None
    _fallbacks = [engine] + [
        c for c in _order if c != engine and c in avail and (c != "rapidocr" or _rapid_ok)
    ]
    active_engine = engine
    all_blocks, warnings = [], []
    _FAILED_REGIONS.items = []
    _last_err = None
    _last_tried = []
    for ci, (cimg, cbin) in enumerate(zip(col_imgs, col_imgs_bin)):
        col_proc, col_orig = pairs[ci]
        used = None
        last_err = None
        first_err = None
        tried = []
        for cand in [active_engine] + [c for c in _fallbacks if c != active_engine]:
            try:
                if cand == "tesseract":
                    blocks = ocr_tesseract(
                        cbin,
                        tess_lang,
                        psm,
                        tesseract_cmd,
                        rtl=rtl,
                        gray=col_imgs_tess[ci] if col_imgs_tess is not col_imgs_bin else None,
                    )
                elif cand == "easyocr":
                    blocks = ocr_easyocr(cimg, info.get("easy") or "en")
                elif cand == "paddleocr":
                    blocks = ocr_paddleocr(cimg, info.get("paddle") or "en")
                elif cand == "rapidocr":
                    blocks = ocr_rapidocr(cimg, tess_lang, tesseract_cmd=tesseract_cmd)
                else:
                    blocks = []
                used = cand
                break
            except Exception as e:
                last_err = e
                if not tried:
                    first_err = e
                tried.append(cand)
                continue
        if used is None:
            # Tat ca engine deu loi o cot nay: het phuong an, raise de
            # ocr_page bao loi trang (khong nuot im thanh trang trang).
            _tl = (tess_lang or "").strip()
            if _tl in _CJK_LANG_LABEL and ("rapidocr" in tried or not rapidocr_available()):
                # ja/zh/ko: bo OCR chu A Dong (RapidOCR) thieu / hong -> noi RO
                # nguyen nhan + cach sua (khong RuntimeError kho hieu).
                log_event(
                    "WARNING",
                    "E-OCR-02",
                    f"OCR cột {ci + 1} ({_tl}): RapidOCR không dùng được "
                    f"(rapidocr_available={rapidocr_available()}), đã thử {', '.join(tried)}: {last_err}",
                    {"engine": "rapidocr", "lang": _tl},
                )
                raise OcrModelMissing(wmsg("ocr_cjk_model_missing", l=_CJK_LANG_LABEL[_tl])) from last_err
            # FIXR: chi cot nay hong -> ghi vung hong, doc tiep cac cot khac (het cot nao
            # doc duoc moi raise nhu cu, xem sau vong lap).
            log_event("WARNING", "E-OCR-02",
                      f"OCR lỗi ở cột {ci + 1}: đã thử {', '.join(tried)} đều lỗi: {last_err}")
            _FAILED_REGIONS.items.append({"bbox": [int(col_orig[0]), 0, int(col_orig[1]), int(img.size[1])],
                                          "column": ci + 1, "reason": "ocr_engine_error"})
            _last_err = last_err
            _last_tried = list(tried)
            continue
        if tried:
            # Coordinator 2026-11-26: Tesseract thieu goi ngon ngu (vd
            # kor.traineddata) -> noi RO ly do cho nguoi dung thay vi "loi"
            # chung chung (lua chon engine cua ho khong bi bo qua: chi tu
            # lui vi may thieu goi, va ho duoc bao).
            _fe = str(first_err) if first_err is not None else ""
            if tried[0] == "tesseract" and (
                "traineddata" in _fe or "Failed loading language" in _fe
            ):
                warnings.append(
                    wmsg("ocr_col_failover_nolang", c=ci + 1, l=tess_lang, b=used)
                )
            else:
                warnings.append(wmsg("ocr_col_failover", c=ci + 1, a=tried[0], b=used))
            log_event(
                "WARNING",
                "E-OCR-02",
                f"OCR cột {ci + 1}: {tried[0]} lỗi, tự chuyển sang {used}: {last_err}",
                {"engine": tried[0], "fallback": used},
            )
            active_engine = used
        # Toa do theo engine THUC SU da doc (sau failover co the khac
        # engine chinh: Tesseract chay tren anh nhi phan da phong/xoay,
        # engine khac chay tren anh goc).
        blocks = _to_page_coords(
            blocks,
            used,
            col_proc[0],
            col_orig[0],
            scale_x,
            scale_y,
            angle=angle,
            proc_size=processed.size,
            margin=margin,
        )
        # Che do doc ky: chay engine thu 2 de so sanh cheo (ca 2 da ve
        # cung he toa do trang goc nen so sanh overlap moi dung).
        if careful:
            second = None
            for cand in ("paddleocr", "tesseract", "easyocr"):
                if cand != used and cand in avail:
                    second = cand
                    break
            if second:
                try:
                    if second == "tesseract":
                        sb = ocr_tesseract(
                            col_imgs_tess[ci], tess_lang, psm, tesseract_cmd, rtl=rtl
                        )
                    elif second == "easyocr":
                        sb = ocr_easyocr(cimg, info.get("easy") or "en")
                    else:
                        sb = ocr_paddleocr(cimg, info.get("paddle") or "en")
                    sb = _to_page_coords(
                        sb,
                        second,
                        col_proc[0],
                        col_orig[0],
                        scale_x,
                        scale_y,
                        angle=angle,
                        proc_size=processed.size,
                        margin=margin,
                    )
                    blocks = merge_engine_results(blocks, sb, min_conf)
                    warnings.append(wmsg("ocr_col_cross", c=ci + 1, a=used, b=second))
                except Exception as e:
                    # V-raw: warning chi noi ket qua + hanh dong, khong
                    # nhung raw exception (chi tiet da ghi vao log ngay
                    # duoi day).
                    warnings.append(wmsg("ocr_col_cross_fail", c=ci + 1))
                    log_event(
                        "WARNING",
                        "E-OCR-02",
                        f"So sanh cheo OCR cot {ci + 1} loi: {e}",
                        {"engine": used, "second": second},
                    )
        for b in blocks:
            b["column"] = ci
        all_blocks.extend(blocks)
        if progress:
            progress(ci + 1, len(col_imgs))
    if len(pairs) > 1 and active_engine == "tesseract":
        try:
            all_blocks = _reread_gutter_cut_lines(
                all_blocks, processed, gray, pairs, scale, tess_lang, psm, tesseract_cmd, rtl, angle, margin
            )
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Doc lai dong bi cat o ranh cot loi: {e}")
    if _FAILED_REGIONS.items and len(_FAILED_REGIONS.items) >= len(pairs):
        _FAILED_REGIONS.items = []
        # v1.6.6: noi RO da thu nhung engine nao (khong chi loi cua engine cuoi)
        raise RuntimeError(f"OCR lỗi ở mọi cột ({len(pairs)}), đã thử {', '.join(_last_tried)}: {_last_err}") \
            from _last_err
    return all_blocks, warnings


def _cut_at_edge(arr, edge_x, y0, y1, side):
    """Co net chu NGAY ben kia mep cat (edge_x, anh nhi phan) trong dai giua
    dong [y0, y1) -> dong bi cat ngang qua chu."""
    h = max(1, y1 - y0)
    a, b = max(0, y0 + int(0.2 * h)), min(arr.shape[0], y1 - int(0.2 * h))
    if b <= a:
        return False
    if side == "right":
        sl = arr[a:b, max(0, edge_x) : min(arr.shape[1], edge_x + 3)]
    else:
        sl = arr[a:b, max(0, edge_x - 3) : max(0, edge_x)]
    if not (sl.size and sl.any()):
        return False
    # Net phai LIEN qua mep (khe <= khe giua 2 chu cai): ranh cot that luon co
    # khoang trang rong hon -> khong bao gio doc lai/gop 2 cot that.
    g = max(3, int(INK_LETTER_GAP * h) + 1)
    win = arr[a:b, max(0, edge_x - 3 * g) : min(arr.shape[1], edge_x + 3 * g)].any(axis=0)
    run = best = 0
    for v in win:
        run = 0 if v else run + 1
        best = max(best, run)
    return best < g


def _reread_gutter_cut_lines(blocks, processed, gray, pairs, scale, tess_lang, psm, tesseract_cmd, rtl, angle, margin):
    """fix45 p3d (do that real_book_scan300: tieu de 'Heart Failure: A Clinical
    Review' rong qua ranh 2 cot -> cat cot di qua chu 'w' -> OCR 'Reviev', tin
    cay 91.7, khong to vang): dong co chu bi MEP CAT COT cat ngang (con net chu
    ngay ben kia mep) duoc doc lai tren CA BE NGANG trang (dai dong do), thay
    moi manh cua dong do o cac cot. Chi nhan khi ban doc lai khong it chu hon
    va tin cay khong kem hon (fail-soft: giu ban cu)."""
    import numpy as np

    if abs(float(angle or 0.0)) > 0.05:
        return blocks  # trang da xoay deskew: toa do dai dong khong thang - giu nguyen
    scale_x, scale_y = scale
    arr = np.asarray(processed.convert("L")) < 128
    PW, PH = processed.size
    bands = []
    for b in blocks:
        ci = b.get("column")
        if ci is None or not (0 <= ci < len(pairs)):
            continue
        (p0, p1), _o = pairs[ci]
        bx0, by0, bx1, by1 = b["bbox"]
        y0p, y1p = int(by0 / scale_y), int(by1 / scale_y)
        right_edge = min(PW, int(p1) + margin)
        left_edge = max(0, int(p0) - margin)
        cut = False
        if ci < len(pairs) - 1 and bx1 / scale_x >= right_edge - 4:
            cut = _cut_at_edge(arr, right_edge, y0p, y1p, "right")
        if not cut and ci > 0 and bx0 / scale_x <= left_edge + 4:
            cut = _cut_at_edge(arr, left_edge, y0p, y1p, "left")
        if cut:
            bands.append((y0p, y1p))
    if not bands:
        return blocks
    bands.sort()
    merged = [list(bands[0])]
    for a, c in bands[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], c)
        else:
            merged.append([a, c])
    out = list(blocks)
    n_fixed = 0
    for y0p, y1p in merged[:6]:
        pad = max(4, int(0.25 * (y1p - y0p)))
        ya, yb = max(0, y0p - pad), min(PH, y1p + pad)
        oy0, oy1 = ya * scale_y, yb * scale_y
        old = [b for b in out if oy0 <= (b["bbox"][1] + b["bbox"][3]) / 2 <= oy1]
        if not old:
            continue
        g = gray.crop((0, ya, PW, yb)) if gray is not None and gray.size == processed.size else None
        new = ocr_tesseract(processed.crop((0, ya, PW, yb)), tess_lang, 6 if psm == 3 else psm,
                            tesseract_cmd, rtl=rtl, gray=g)
        for nb in new:
            x0, y0, x1, y1 = nb["bbox"]
            nb["bbox"] = (round(x0 * scale_x), round((y0 + ya) * scale_y),
                          round(x1 * scale_x), round((y1 + ya) * scale_y))
            nb["column"] = min(b.get("column", 0) for b in old)
        new = [nb for nb in new if (nb.get("text") or "").strip()]

        def _alnum(bs):
            return sum(sum(ch.isalnum() for ch in (x.get("text") or "")) for x in bs)

        def _conf(bs):
            cs = [float(x.get("conf", 0)) for x in bs]
            return sum(cs) / len(cs) if cs else 0.0

        if not new or _alnum(new) < _alnum(old) or _conf(new) < _conf(old) - 5:
            continue
        out = [b for b in out if b not in old] + new
        n_fixed += 1
    if n_fixed:
        out.sort(key=lambda b: (b.get("column", 0), b["bbox"][1], b["bbox"][0]))
        log_event("INFO", "OCR-GUTTER", f"Doc lai {n_fixed} dong bi mep cat cot cat ngang chu")
    return out


def _merge_false_splits(cols, binary_img):
    """Gop cac cot bi tach SAI. Bien cot nam giua mot blank-run hep
    hon chieu cao dong chu thi do chi la khe giua cac tu tren trang
    it dong (trang cuoi chuong, chu to) - cac khe giua tu vo tinh
    thang hang theo chieu doc va bi nhan nham la ranh cot. Tach sai
    lam MAT chu: tu roi vao giua 2 bien nen khong thuoc cot nao
    (do that: trang 2 dong bi tach thanh 2 cot, tu 'lazy' bien mat;
    trang 3 dong chu to bi tach thanh 5 manh, mat ~60% tu). Do that
    (blank-run quanh bien / chieu cao dong): tach sai 35px = 0.48x;
    ranh cot THAT nho nhat do duoc 68px = 2.06x (gutter 40px, font 34);
    ranh that thuong 2.4x-17x. Nguong 1.0x chieu cao dong nam giua,
    cach deu ca 2 phia. Ve 1 cot khi ranh hep: Tesseract van doc du
    chu - mat chu te hon nhieu so voi sai thu tu doc o trang 2 cot
    ranh that hep (hiem)."""
    if len(cols) <= 1:
        return list(cols)
    try:
        import numpy as np

        arr = np.array(binary_img.convert("L"))
    except Exception:
        return list(cols)
    h, w = arr.shape
    if h == 0 or w == 0:
        return list(cols)
    top, bottom = int(h * 0.08), int(h * 0.92)
    col_ink = (arr[top:bottom, :] < 128).sum(axis=0)
    nz = col_ink[col_ink > 0]
    if len(nz) == 0:
        return list(cols)
    blank_thr = max(3.0, 0.08 * float(np.median(nz)))
    # Chieu cao dong chu: trung vi cac doan hang co muc (gop khe <= 5px
    # do dau cham/dau mu gay ra trong cung 1 dong).
    row_ink = (arr < 128).sum(axis=1)
    has = row_ink >= 3
    merged_runs, start = [], None
    for y, v in enumerate(has):
        if v and start is None:
            start = y
        elif not v and start is not None:
            if merged_runs and start - merged_runs[-1][1] <= 5:
                merged_runs[-1] = (merged_runs[-1][0], y)
            else:
                merged_runs.append((start, y))
            start = None
    if start is not None:
        if merged_runs and start - merged_runs[-1][1] <= 5:
            merged_runs[-1] = (merged_runs[-1][0], len(has))
        else:
            merged_runs.append((start, len(has)))
    heights = [b - a for a, b in merged_runs if b - a >= 8]
    if not heights:
        return list(cols)
    line_h = float(np.median(heights))

    def _blank_run(b):
        g0 = b
        while g0 > 0 and col_ink[g0 - 1] < blank_thr:
            g0 -= 1
        g1 = b
        while g1 < w and col_ink[g1] < blank_thr:
            g1 += 1
        return g1 - g0

    # Khe tu dien hinh theo tung dong: trung vi cac khoang giua cac
    # cum muc trong dong, chi tinh khe >= 0.25x chieu cao dong (loai
    # khe 1-5px trong chu cai - chu 'B' mono co khe 4-5px giua cac
    # net chu). M5: ranh hep CHUA DU de gop - 2 cot THAT ranh hep
    # (25px) cung hep hon chieu cao dong nen quy tac cu gop mat 2 cot.
    # Phan biet tan goc theo tung dong: tach SAI la KHE TU thang hang
    # (ranh tai moi dong ~ khe tu trong chinh dong do, ty le ~1.0x);
    # ranh THAT rong hon han khe tu trong dong (do that: 2 cot that
    # ranh 25px / khe tu 12-17px = 1.7x; ranh that hep nhat 68px /
    # khe tu ~10px = 6.8x; tach sai mono 24px / khe tu 24px = 1.0x;
    # tach sai trong docstring 35px col_ink ~ khe tu 15px theo dong
    # = ~1.1x). Nguong 1.35x nam giua 1.0x va 1.7x. Trang rat it dong
    # (< 4 khe do duoc) thi giu quy tac cu (gop khi hep) vi mat chu
    # te hon sai thu tu doc.
    def _band_runs(a, b):
        row = (arr[a:b, :] < 128).any(axis=0)
        runs = []
        in_run = False
        start = 0
        for x, v in enumerate(row):
            if v and not in_run:
                in_run = True
                start = x
            elif not v and in_run:
                in_run = False
                runs.append((start, x))
        if in_run:
            runs.append((start, len(row)))
        return runs

    band_runs = [_band_runs(a, b) for a, b in merged_runs if b - a >= 8]
    # Khe chua 1 ranh cot dang xet KHONG phai khe tu - bo ra (neu khong,
    # ranh cot that tu keo "khe tu dien hinh" len chinh no).
    mids = [(cols[i][1] + cols[i + 1][0]) // 2 for i in range(len(cols) - 1)]
    word_gaps = []
    for runs in band_runs:
        for i in range(len(runs) - 1):
            g0, g1 = runs[i][1], runs[i + 1][0]
            if g1 - g0 >= 0.25 * line_h and not any(g0 <= m <= g1 for m in mids):
                word_gaps.append(g1 - g0)
    # Font net manh (Courier New) bi nhi phan hoa vo net -> khe TRONG chu
    # 10-14 px lot qua nguong 0.25x dong, keo trung vi xuong ~nua khe tu
    # that (25-35 px) -> tach sai khong duoc gop, cau bi xep sai thu tu
    # (do that 2026-11-23, Courier New 34/36 px tieng Viet: CER 47-57%).
    # Khe tach 2 cum ro (trung binh cum tren >= 2x cum duoi) thi khe tu =
    # cum tren. Phan bo 1 cum (font binh thuong) giu nguyen trung vi.
    typical_gap = float(np.median(word_gaps)) if word_gaps else 0.0
    if len(word_gaps) >= 8:
        gs = sorted(word_gaps)
        best = None
        for k in range(1, len(gs)):
            lo, hi = gs[:k], gs[k:]
            if len(hi) < 3 or len(lo) < 3:
                continue
            sse = sum((g - sum(lo) / len(lo)) ** 2 for g in lo) + sum(
                (g - sum(hi) / len(hi)) ** 2 for g in hi
            )
            if best is None or sse < best[0]:
                best = (sse, lo, hi)
        if best and (sum(best[2]) / len(best[2])) >= 2.0 * (sum(best[1]) / len(best[1])):
            typical_gap = float(np.median(best[2]))

    def _boundary_gap(mid):
        """Khe tai ranh gioi (diem giua 2 cot) - trung vi qua cac dong
        co muc o ca 2 phia ranh. None neu khong dong nao co ca 2 phia.
        Neu co cum muc BAC QUA mid (mot chu cai nam ngang ranh gioi)
        thi tra 0.0: ranh that khong bao gio co chu cai nam giua -
        day la tach sai chac chan (tu roi giua 2 cot, nhu 'the' o
        trang 2 dong 13b: mid roi vao chu 'e')."""
        gaps = []
        for runs in band_runs:
            left = None
            right = None
            for s, e in runs:
                if s < mid < e:
                    return 0.0
                if e <= mid:
                    left = e
                elif s >= mid and right is None:
                    right = s
            if left is not None and right is not None:
                gaps.append(right - left)
        return float(np.median(gaps)) if gaps else None

    merged = [list(cols[0])]
    for x0, x1 in cols[1:]:
        prev = merged[-1]
        # Kiem ca 2 bien (khi 2 cot khong cham nhau, giua chung la 1 tu
        # nam giua 2 blank-run; bien nao hep cung la tach sai).
        gap = min(_blank_run(prev[1]), _blank_run(x0))
        # Nguong 1.5x chieu cao dong (truoc la 1.0x): monospace co dau
        # cham + khe tu = 33 px = DUNG 1.0x dong 33 px -> tach sai khong
        # duoc gop, dong 1 bi cat doi, CER 49% (do that 2026-11-23,
        # Liberation Mono 34 px). Ranh cot THAT nho nhat do duoc 2.06x nen
        # 1.5x van cach xa; ranh that hep hon nua da do kiem tra khe-tu
        # (word_sized) chan rieng.
        # Chi noi nguong len 1.5x khi CO bang chung khe tu (>= 4 khe do
        # duoc); trang qua it khe giu nguong cu 1.0x.
        if len(word_gaps) < 4 or typical_gap <= 0:
            narrow = gap < line_h
            word_sized = True
        else:
            narrow = gap < 1.5 * line_h
            bgap = _boundary_gap((prev[1] + x0) // 2)
            word_sized = bgap is None or bgap <= 1.35 * typical_gap
        if narrow and word_sized:
            prev[1] = x1
        else:
            merged.append([x0, x1])
    return [(a, b) for a, b in merged]


# Chu cai hay bi OCR doc nham voi chu so (font co chan / in mo): S<->5,
# O/o<->0, l/I/|<->1. KHONG dung B<->8, Z<->2 (pha "vitamin B12").
_DIGIT_LOOKALIKE = str.maketrans({"S": "5", "O": "0", "o": "0", "l": "1", "I": "1", "|": "1"})
_NUM_CHARS = "0-9SOolI|"
# Don vi lieu dung / do luong: so dung NGAY truoc don vi chac chan la so.
_UNIT_RE = (
    r"(?:mg|mcg|µg|μg|ng|g|kg|ml|mL|l|L|dl|dL|IU|UI|mEq|mmol|µmol|μmol|mol"
    r"|mmHg|cmH2O|bpm|%|cm|mm|m|kcal|cal|giờ|ngày|tuần|tháng|lần|viên|ống)"
)
# Ky tu "chu" kieu Latin: \w TRU chu Han/kana/Hangul/toan khoang. Trong
# tieng Trung/Nhat/Han so dinh lien chu (金沢2丁目4O9番地, 500mg을) - dung
# \w thuan thi chu Han ke ben chan moi sua (do that tren scan XFUND).
_WL = r"^\W\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"
_DOSE_NUM_RE = re.compile(
    rf"(?<![{_WL}.,])([{_NUM_CHARS}]*[0-9][{_NUM_CHARS}]*(?:[.,][{_NUM_CHARS}]+)?)"
    rf"(?=\s?{_UNIT_RE}(?![{_WL}]))"
)
# Token dung rieng BAT DAU bang chu so that, chu so chiem qua nua (vd
# "2O24", "1O0") - van chac la so. Token bat dau bang chu cai (ma ICD-10
# I10/S00/O80, T1, O2) khong bao gio bi doi neu khong co don vi theo sau.
# fix45 p3c (do that heavy/en scan300: "(max | g per dose)" im lang): tu
# dung truoc "|" co the sau ngoac mo "(" / "[".
_BAR_ONE_RE = re.compile(rf"((?:^|[\s(\[])(?:[a-zà-ỹđ]+\s)?)\|(?=\s?{_UNIT_RE}(?![{_WL}]))")
_MIXED_NUM_RE = re.compile(rf"(?<![{_WL}.,])([{_NUM_CHARS}]*[0-9][{_NUM_CHARS}]*)(?![{_WL}])")


_KANJI_ZERO_RE = re.compile(r"([0-9])(〇+)([0-9])")
# Tieng Nhat: dau cham giua (nakaguro) la "・" (U+30FB). Mo hinh doc thanh
# "·" (U+00B7) / "•" (U+2022) - do that tren scan XFUND "明・大・昭" ->
# "明·大·昭". Giua 2 chu Han/kana trong van ban Nhat chi co the la "・".
# (Tieng Trung dung dung "·" U+00B7 cho ten nguoi -> KHONG doi.)
_JA_DOT_RE = re.compile(r"[·•‧∙]")


def _ja_dot_sub(text):
    """Doi "·"/"•" thanh "・" tru khi kep giua 2 chu/so Latin ("A·B")."""

    def _rep(m):
        i = m.start()
        lft = text[i - 1] if i > 0 else ""
        rgt = text[i + 1] if i + 1 < len(text) else ""
        if lft.isascii() and lft.isalnum() and rgt.isascii() and rgt.isalnum():
            return m.group(0)
        return "・"

    new = _JA_DOT_RE.sub(_rep, text)
    return new, sum(1 for x, y in zip(text, new) if x != y)


def normalize_ja_middle_dot(blocks):
    """Tieng Nhat (FIX-F9 NOGUESS: chi to vang, khong doi): "·"/"•" (mo hinh doc nham) thay vi "・" (nakaguro) trong
    text block + word, tru khi kep giua 2 chu/so Latin. Do that tren scan
    XFUND: "明・大・昭" -> "明·大·昭", "・運・パ" -> "·運・パ", "・()" -> "·(".
    (Tieng Trung dung dung "·" U+00B7 cho ten nguoi -> KHONG goi.)
    Tra ve so cho da doi."""
    # FIX-F9 NOGUESS (user 01/12 23:29): KHONG doi ky tu OCR - chi TO VANG word co "·"/"•" nghi
    # doc nham + goi y "・" (flag_noguess); text block giu nguyen.
    n = 0
    for b in blocks:
        for w in b.get("words", []):
            t, k = _ja_dot_sub(w.get("text", ""))
            if k:
                n += k
                w["flag_noguess"] = t
                if float(w.get("conf", 0) or 0) > CROSSCHECK_FLAG_CONF:
                    w["conf"] = CROSSCHECK_FLAG_CONF
    return n


def fix_digit_lookalikes(text):
    """Sua chu so bi OCR doc nham thanh chu cai (vd "S00 mg" -> "500 mg").

    Lieu thuoc doc sai la loi nguy hiem nhat voi sach y khoa. Chi sua khi
    CHAC CHAN la so: (1) dung ngay truoc don vi do (mg, ml, %...) va da co
    it nhat 1 chu so that; hoac (2) token dung rieng ma chu so that chiem
    QUA NUA. Tu thuong khong bao gio bi dong toi. Tra ve (text, so_cho_sua).
    """
    if not text:
        return text, 0
    n = 0

    def _dose(m):
        nonlocal n
        tok = m.group(1)
        fixed = tok.translate(_DIGIT_LOOKALIKE)
        if fixed != tok:
            n += 1
        return fixed

    text = _DOSE_NUM_RE.sub(_dose, text)

    # fix45 (do that, Times New Roman mo nhe, tesseract 5.5 + best): so "1"
    # dung RIENG truoc don vi bi doc thanh "|" ("increased to | g") - sai
    # lieu IM LANG. "|" dung rieng giua cau (sau 1 tu thuong, ngay truoc don
    # vi) chi co the la so 1. Dong co tu 2 dau "|" tro len (bang ke cot) thi
    # khong dong toi.
    if text.count("|") == 1:

        def _bar(m):
            nonlocal n
            n += 1
            return m.group(1) + "1"

        text = _BAR_ONE_RE.sub(_bar, text)

    def _mixed(m):
        nonlocal n
        tok = m.group(1)
        digits = sum(c.isdigit() for c in tok)
        if digits * 2 <= len(tok) or len(tok) < 2 or not tok[0].isdigit():
            # Bat dau bang chu cai -> co the la ma ICD-10 (I10, S00, O80)
            # hay ky hieu (T1, O2): KHONG BAO GIO doi khi khong co don vi.
            return tok
        fixed = tok.translate(_DIGIT_LOOKALIKE)
        if fixed != tok:
            n += 1
        return fixed

    text = _MIXED_NUM_RE.sub(_mixed, text)

    # "〇" (so khong chu Han) KEP GIUA 2 chu so A-rap chac chan la so 0
    # (do that tren scan XFUND: "2丁目409番地" -> "4〇9"). "二〇二〇" (chu
    # Han thuan) khong bi dong toi.
    def _kanji_zero(m):
        nonlocal n
        n += 1
        return m.group(1) + m.group(2).replace("〇", "0") + m.group(3)

    text = _KANJI_ZERO_RE.sub(_kanji_zero, text)
    return text, n


# Dau hoi / sac / nga tieng Viet: khi trang qua mo, net moc cua dau hoi
# va net xien cua dau sac nhoe thanh cung 1 cham - KHONG mo hinh nao phan
# biet duoc tu diem anh (do that 2026-11-22, mo 1.8px: ca 4 cach doc deu
# ra "thể"->"thế", "khuẩn"->"khuấn" voi do tin cay 85-97).
# fix45 (bench vi scan/faint fast-only): dau HUYEN cung de nham nhu sac/hoi/
# nga - "tim" doc thanh "tìm", "lâm" thanh "lầm" - nen to vang ca tu co
# dau huyen khi trang khong du net. (Truoc day chi co sac/hoi/nga.)
_VI_TONE_AMBIG = set("ảẳẩẻểỉỏổởủửỷáắấéếíóốớúứýãẵẫẽễĩõỗỡũữỹàằầèềìòồờùừỳ")
# Nguong do net (phuong sai Laplace tren anh xam da khu nen). Do that:
# trang sach 1291, mo 1.0px 108, scan xau 203, muc nhat 202, mo 1.8px 17.
BLUR_SHARPNESS_THRESHOLD = 300.0
# fix45 (parent 18:05: to vang hang loat lam mat tac dung cua mau vang).
# Rieng tieng Viet, to vang MOI chu co dau chi khi trang THAT SU mo. Do that
# (bench vi book, 10 dieu kien x fast/fast+best, ~/workspace/v166-gate/fix45/
# flags/): tat buoc nay -> loi im lang CHI o blur_heavy (do net 53-54,
# 'ể'->'ế'); scan/stain 300 dpi (do net 257-261) va faint (35/81) 0 loi im
# lang, nhung buoc nay to vang ~205/177 chu. Nguong 120 (> mo 1.0px = 108,
# > blur_heavy 54; < scan/stain 203-261) giu chan loi, bo to vang thua.
VI_TONE_BLUR_THRESHOLD = 120.0
# fix45 p3: ty le canh (page_edge_ratio) do that (p3/faint/probe_edge.log):
# clean/scan/stain 0.527-0.605, faint (muc 150) 0.469-0.534, blur_heavy
# (mo 1.8px) 0.288-0.321. Nguong 0.40 o giua: duoi = MO THAT.
VI_TONE_EDGE_MIN = 0.40


def page_sharpness(gray):
    """Do net cua trang: phuong sai Laplace (cang nho cang mo). None neu loi."""
    try:
        import numpy as np

        a = np.asarray(gray.convert("L"), dtype=np.float32)
        if a.shape[0] < 3 or a.shape[1] < 3:
            return None
        lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
        return float(lap.var())
    except Exception:  # noqa: BLE001
        return None


# Ky tu "la" trong van ban Latin: may doc chu cai thanh ky hieu tien te /
# phap ly khi anh nhieu/xau ("mmHg" -> "mmH£g", "g" -> "£"). Ky tu nay
# khong bao gio dung trong tu tieng Anh/Phap/Viet binh thuong (tru khi ca
# doan noi ve tien te - khi do nguoi doc van duoc nhac l'iec lai, an toan).
_SUSPICIOUS_LATIN_CHARS = set("£¥€§©®™¢¤¦¨ªº")


def flag_suspicious_chars(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """To vang (khong sua) tu chua ky tu la trong van ban Latin. Tra ve
    danh sach tu da to vang."""
    out = []
    for b in blocks:
        for w in b.get("words", []):
            t = w.get("text", "")
            if any(c in _SUSPICIOUS_LATIN_CHARS for c in t):
                if w.get("conf", 0) > flag_conf:
                    w["conf"] = flag_conf
                out.append(t)
    return out


def flag_ambiguous_tones(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Trang tieng Viet khong du net: to vang MOI tu co dau thanh (sac/hoi/
    nga/huyen - ke ca huyen, vi "tim" de doc thanh "tìm") (khong doan,
    khong sua) de khong con loi dau nao lot qua im lang. Tra ve danh sach
    tu da to vang."""
    out = []
    for b in blocks:
        for w in b.get("words", []):
            t = w.get("text", "")
            if any(c in _VI_TONE_AMBIG for c in t.lower()):
                if w.get("conf", 0) > flag_conf:
                    w["conf"] = flag_conf
                out.append(t)
    return out


# fix45 H13 (bench vi scan 200 dpi, CHI view fast: "suy tim" doc thanh
# "suy tìm" do tin cay cao, khong view nao bat dong -> loi IM LANG; ca 2 deu
# la am tiet hop le nen tu dien am tiet khong bat duoc). Cap 2 am tiet lien
# nhau CHI KHAC DAU THANH voi 1 cum thuat ngu y khoa tieng Viet cua app
# (app/medical.py) ma chinh no khong phai cum do -> sua ve thuat ngu va TO
# VANG (nguoi dung thay cho da sua). Khong che chu ngoai thuat ngu.
_VI_TONE_COMBINING = "\u0300\u0301\u0303\u0309\u0323"


def _vi_toneless(t):
    d = unicodedata.normalize("NFD", t)
    return unicodedata.normalize("NFC", "".join(c for c in d if c not in _VI_TONE_COMBINING))


_MED_BIGRAMS = None


def _medical_vi_bigrams():
    """{(khong dau thanh w1, w2): set((w1, w2) dung)} tu thuat ngu y khoa."""
    global _MED_BIGRAMS
    if _MED_BIGRAMS is None:
        idx = {}
        try:
            from .medical import MEDICAL_GLOSSARY
            vals = MEDICAL_GLOSSARY.values()
        except Exception:  # noqa: BLE001 - thieu bang -> bo qua buoc nay
            vals = ()
        for v in vals:
            syl = [unicodedata.normalize("NFC", x).lower() for x in str(v).split()]
            for a, b in zip(syl, syl[1:]):
                if a.isalpha() and b.isalpha():
                    idx.setdefault((_vi_toneless(a), _vi_toneless(b)), set()).add((a, b))
        _MED_BIGRAMS = idx
    return _MED_BIGRAMS


def fix_medical_tone_variants(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Trang tieng Viet: sua + to vang tu sai dau thanh trong cum thuat ngu
    y khoa (xem tren). Tra ve danh sach (cu, moi) da sua."""
    idx = _medical_vi_bigrams()
    if not idx:
        return []
    out = []
    for b in blocks:
        ws = b.get("words", [])
        for i in range(len(ws) - 1):
            w1, w2 = ws[i], ws[i + 1]
            if w1.get("key") != w2.get("key"):
                continue  # chi trong cung 1 dong
            c1, c2 = _vi_core(w1.get("text")), _vi_core(w2.get("text"))
            if not c1 or not c2:
                continue
            got = idx.get((_vi_toneless(c1), _vi_toneless(c2)))
            if not got or (c1, c2) in got or len(got) != 1:
                continue
            g1, g2 = next(iter(got))
            o1, o2 = w1.get("text", ""), w2.get("text", "")
            for w, cur, good in ((w1, c1, g1), (w2, c2, g2)):
                if cur == good:
                    continue
                t = w.get("text", "")
                j = t.lower().find(cur)
                if j < 0:
                    continue
                rep = good if t[j : j + len(cur)].islower() else (
                    good.upper() if t[j : j + len(cur)].isupper() else good[:1].upper() + good[1:])
                # FIXEYE-4 (ROOTCAUSE RC3, "Da dày hơn" -> "Dạ dày" = da day): KHONG BAO GIO thay chu
                # OCR - chi TO VANG dac (tone_medical) + ghi goi y; nguoi doc so voi anh goc.
                w["tone_suggest"] = t[:j] + rep + t[j + len(cur):]
                w["tone_medical"] = True
                if w.get("conf", 0) > flag_conf:
                    w["conf"] = flag_conf
                out.append((t, w["text"]))
            continue  # FIXEYE-4 RC3: khong sua chu -> text cua block giu nguyen
    return out


# FIXEYE-4 (FULLREAD 01/12, G2 that: 54/65 loi OCR sai dau van la TU CO THAT -> tu dien am tiet
# khong bat, Google dich sai nghia: "bồ thể" -> "body", "hộ ABO" -> "households", "hiểu giá" ->
# "high price"). Cap 2 tu lien nhau tren cung dong: neu chinh no KHONG la cum dung da biet, nhung bo
# DAU THANH + DAU MU (ă â ê ô ơ ư) thi trung cum dung da biet (app/vi_bigrams.py + thuat ngu cua app)
# -> TO VANG (tone_ctx). Sua ve cum do CHI KHI: dung 1 cach sua, tu do OCR khong chac (conf < 90),
# va ca tu cu lan tu moi KHONG thuoc nhom lieu / duong dung / phu dinh / doi nghia (khong, chống,
# tăng, giảm, liều, tiêm, uống...) - tu da sua van TO VANG (khong bao gio sua im lang).
_VI_HAT = str.maketrans("ăâêô", "aaeo")  # KHONG gop ơ/ư/đ: "ứng thứ" != "ung thư"
_TONE_NOFIX = frozenset("""không có chống chồng tăng giảm cao thấp nhiều ít trước sau liều liêu liệu tiêm uống bắp
tĩnh dưới trên đường chỉ định nên cấm được đúng sai dương âm""".split())
_CTX_IDX = None


_OLD_TONE_RE = None


def _vi_canon(t):
    """Chuan hoa vi tri dau kieu cu/moi: "hoá" = "hóa", "tuỷ" = "tủy", "thuý" = "thúy"."""
    d = unicodedata.normalize("NFD", t or "")
    m = re.match(r"^(.*?)([oOuU])([aAeEyY])([\u0300\u0301\u0303\u0309\u0323])(.*)$", d)
    if m and not m.group(5) and not m.group(1)[-1:].lower() == "q":
        d = m.group(1) + m.group(2) + m.group(4) + m.group(3)
    return unicodedata.normalize("NFC", d)


def _vi_skel(t):
    return _vi_toneless(t).translate(_VI_HAT)


def _vi_ctx_index():
    """(skel1, skel2) -> set((w1, w2) dung); va tap moi cap dung."""
    global _CTX_IDX
    if _CTX_IDX is None:
        pairs = set()
        try:
            from .vi_bigrams import VI_BIGRAMS

            pairs |= set(VI_BIGRAMS)
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("ocr_engine._vi_ctx_index", _sd_e)
        vals = []
        try:
            from .medical import MEDICAL_GLOSSARY

            vals += list(MEDICAL_GLOSSARY.values())
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("ocr_engine._vi_ctx_index", _sd_e)
        try:
            from .vi_protect import VI_EN_HEADINGS, VI_EN_MEDICAL

            vals += list(VI_EN_MEDICAL) + list(VI_EN_HEADINGS)
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("ocr_engine._vi_ctx_index", _sd_e)
        for v in vals:
            syl = [unicodedata.normalize("NFC", x).lower() for x in str(v).split()]
            for a, b in zip(syl, syl[1:]):
                if a.isalpha() and b.isalpha():
                    pairs.add((a, b))
        idx = {}
        for a, b in pairs:
            idx.setdefault((_vi_skel(a), _vi_skel(b)), set()).add((a, b))
        _CTX_IDX = (idx, frozenset(pairs))
    return _CTX_IDX


_LOOSE_IDX = None


def _vi_loose(t):
    return _vi_skel(t).replace("e", "o")


def _vi_loose_index():
    global _LOOSE_IDX
    if _LOOSE_IDX is None:
        _idx, known = _vi_ctx_index()
        li = {}
        for a, b in known:
            li.setdefault((_vi_loose(a), _vi_loose(b)), set()).add((a, b))
        _LOOSE_IDX = li
    return _LOOSE_IDX




def flag_vi_context_tones(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Xem tren. Tra ve (so tu to vang, danh sach (cu, moi) da sua).
    Moi tu: gom DE XUAT sua tu ca 2 cap (trai, phai); chi sua khi dung 1 de xuat va khong cap nao
    phan doi ("Bệnh ly trực khuẩn": (bệnh, ly) -> "lý" nhung (ly, trực) -> "lỵ" -> chi to vang).
    Tu dang nam dung trong 1 cum da biet voi tu ben kia -> chi to vang, khong sua."""
    idx, known = _vi_ctx_index()
    if not idx:
        return 0, []
    nflag = 0
    fixed = []
    for b in blocks:
        ws = b.get("words", [])
        cores = [_vi_canon(_vi_core(w.get("text", ""))) for w in ws]
        props = {}
        veto = set()
        flag_ix = set()
        for i in range(len(ws) - 1):
            w1, w2 = ws[i], ws[i + 1]
            if w1.get("key") != w2.get("key"):
                continue
            t1, t2 = w1.get("text", ""), w2.get("text", "")
            # khong ghep qua dau cau ("phổi. Ngoài", "chất, thuốc")
            if re.search(r"[.,;:!?)\]]$", t1) or re.match(r"^[(\[]", t2):
                continue
            c1, c2 = cores[i], cores[i + 1]
            if not c1 or not c2 or (c1, c2) in known:
                continue
            got = idx.get((_vi_skel(c1), _vi_skel(c2)))
            if not got:
                continue
            for g1, g2 in got:
                if g1 != c1:
                    flag_ix.add(i)
                if g2 != c2:
                    flag_ix.add(i + 1)
            if len(got) != 1:
                veto.update((i, i + 1))
                continue
            g1, g2 = next(iter(got))
            c0 = cores[i - 1] if i > 0 and ws[i - 1].get("key") == w1.get("key") else ""
            c3 = cores[i + 2] if i + 2 < len(ws) and ws[i + 2].get("key") == w2.get("key") else ""
            for j, cur, good, nb in ((i, c1, g1, (c0, c1)), (i + 1, c2, g2, (c2, c3))):
                if cur == good:
                    continue
                if cur in _TONE_NOFIX or good in _TONE_NOFIX or (nb[0] and nb[1] and nb in known):
                    veto.add(j)
                    continue
                props.setdefault(j, set()).add(good)
        # Tu LIEU dung truoc con so ("liêu 0,05-0,3 mg/kg") ma khong doc ra "liều" -> to vang (khong sua)
        for j in range(len(ws) - 1):
            if cores[j] and cores[j] != "liều" and _vi_skel(cores[j]) == "lieu" and re.match(r"^\d", ws[j + 1].get("text", "")):
                flag_ix.add(j)
        # Mat lien quan nguyen am o/e ("hộ ABO" <- "hệ ABO"): khoa long hon, CHI to vang.
        for i in range(len(ws) - 1):
            c1, c2 = cores[i], cores[i + 1]
            if (i in flag_ix or i + 1 in flag_ix or not c1 or not c2 or (c1, c2) in known
                    or ws[i].get("key") != ws[i + 1].get("key") or re.search(r"[.,;:!?)\]]$", ws[i].get("text", ""))):
                continue
            got = _vi_loose_index().get((_vi_loose(c1), _vi_loose(c2)))
            if got:
                for g1, g2 in got:
                    if g1 != c1:
                        flag_ix.add(i)
                    if g2 != c2:
                        flag_ix.add(i + 1)
        for j in flag_ix:
            w = ws[j]
            w.setdefault("ocr_conf0", w.get("conf", 0))
            if not w.get("tone_ctx"):
                w["tone_ctx"] = True
                nflag += 1
            if w.get("conf", 0) > flag_conf:
                w["conf"] = flag_conf
        orig = [w.get("text", "") for w in ws]
        for j, goods in props.items():
            if j in veto or len(goods) != 1:
                continue
            w = ws[j]
            try:
                c = float(w.get("ocr_conf0", w.get("conf", 0)))
            except (TypeError, ValueError):
                c = 0.0
            if c >= 90:
                continue
            # FIXEYE-4 (ROOTCAUSE RC3): CHI goi y + to vang, khong bao gio thay chu OCR
            w["tone_suggest"] = next(iter(goods))
            continue
    return nflag, fixed


# Trung/Nhat: dau cau toan khoang va nua khoang ("（" / "(", "，" / ",")
# chi khac nhau o khoang trang 2 ben; trang mo 1.8px xoa mat khoang do -
# do that 2026-11-22 (scripts/ocr_benchmark.py, blur_heavy, do net 50-55):
# RapidOCR doc "（）" thanh "()" voi do tin cay cao, ca 2 mo hinh dong y.
_CJK_PUNCT_AMBIG = set("()（）[]［］【】〔〕,，:：;；!！?？")


def flag_ambiguous_cjk_punct(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Trang Trung/Nhat qua mo: to vang moi tu chua dau cau de nham toan/
    nua khoang (khong doan, khong sua). Tra ve danh sach tu da to vang."""
    out = []
    for b in blocks:
        for w in b.get("words", []):
            t = w.get("text", "")
            if any(c in _CJK_PUNCT_AMBIG for c in t):
                if w.get("conf", 0) > flag_conf:
                    w["conf"] = flag_conf
                out.append(t)
    return out


# Tieng Han: cau ket thuc bang duoi "-다" + dau cham. Trang mo 1.8px lam
# mat han dau cham nho (do that 2026-11-22, blur_heavy 300 dpi: "수있다.
# 기저" -> "수있다 기저", khong co ky tu nao de to vang). Tu ket thuc bang
# "다" ma khong co dau cau ngay sau -> nghi mat dau cham.
# "보다" (hon), "마다" (moi) la tieu tu, khong phai duoi cau.
_KO_NOT_FINAL = ("보다", "마다")


def flag_missing_ko_period(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Trang tieng Han qua mo: to vang MOI tu ket thuc bang "다" ma khong co
    dau cau ngay sau (nghi mat dau cham cuoi cau) - ca khi tu do o cuoi
    dong (do that: "수 있다" la tu cuoi cua block dong, cau sau bat dau o
    dong ke). Khong sua chu. Tra ve danh sach tu da to vang."""
    out = []
    for b in blocks:
        for w in b.get("words", []):
            t = w.get("text", "")
            if t.endswith("다") and not t.endswith(_KO_NOT_FINAL):
                if w.get("conf", 0) > flag_conf:
                    w["conf"] = flag_conf
                out.append(t)
    return out


# Ngoac mo/dong (khong phan biet toan/nua khoang). RapidOCR co the bo sot
# 1 ngoac (do that tren scan XFUND: "(届)" -> "届）", "その他()" ->
# "その他（") ma khong de lai ky tu nao de to vang.
_BRACKET_PAIRS = {
    ")": "(",
    "）": "(",
    "]": "[",
    "］": "[",
    "】": "【",
    "〕": "〔",
    "」": "「",
    "』": "『",
    ">": "<",
    "＞": "<",
    "〉": "〈",
    "》": "《",
}
_BRACKET_OPEN = {
    "(": "(",
    "（": "(",
    "[": "[",
    "［": "[",
    "【": "【",
    "〔": "〔",
    "「": "「",
    "『": "『",
    "<": "<",
    "＜": "<",
    "〈": "〈",
    "《": "《",
}
# "<" / ">" la DAU SO SANH (khong phai ngoac) khi ngay sau la so / "=" / "-"
# ("HbA1c >7%", "<0.5 mg", ">=", "->"). Do that tren scan XFUND: tieu de
# "＜現金でお支払いの方＞" -> "く現金でお支払いの方>" (mat ＜, khong to vang).
_CMP_CHARS = "<>＜＞"


_KANA_RE = re.compile(r"[\u3041-\u309f\u30a1-\u30fa\u30fc]")
# Dau cau KHONG BAO GIO lap lai lien nhau trong van ban dung (so sau NFKC,
# nen "：:" cung la lap). "..", "--", "!!", "??" co the dung -> khong xet.
_NO_REPEAT_PUNCT = set(":;、。,，．")


_ZH_DOCNO_RE = re.compile(r"[\u4e00-\u9fff](\(\d{4}\))\d{1,5}号")


_KO_MID_PARTICLE = "를"


def flag_ko_mid_particle(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """MINORFIX-B A15 (CI #7 ko mo nang 200 dpi): '메토프롤롤' doc thanh '메토프를롤' (1 doc
    gia duy nhat cho Hangul, tin cay cao -> im lang). '를' la tro tu tan cung tu, gan nhu
    khong bao gio dung GIUA tu tieng Han (truoc 1 am tiet Hangul khong co khoang trang) ->
    to vang (khong sua). Tra ve so don vi da to vang."""
    n = 0
    for b in blocks:
        us = [u for u in b.get("words", []) if str(u.get("text", ""))]
        flat = []  # (unit index, char)
        for k, u in enumerate(us):
            for c in str(u["text"]):
                flat.append((k, c))
        hit = set()
        for i in range(len(flat) - 1):
            if flat[i][1] == _KO_MID_PARTICLE and "\uac00" <= flat[i + 1][1] <= "\ud7a3":
                hit.add(flat[i][0])
                hit.add(flat[i + 1][0])
        for k in hit:
            if float(us[k].get("conf", 0)) > flag_conf:
                us[k]["conf"] = flag_conf
                n += 1
    return n


def flag_cjk_glyph_oddities(blocks, src_lang, flag_conf=CROSSCHECK_FLAG_CONF):
    """To vang (khong sua) 2 dau hieu doc sai do that tren scan XFUND ja:
    (1) tieng Nhat: 1 chu so dung kep giua 2 chu kana ("ナに1だ" - may doc
        "し" thanh "1"; so dung trong tieng Nhat dinh voi kanji/don vi,
        khong ke kana ca 2 ben);
    (2) moi thu tieng CJK: cung 1 dau cau lap lien nhau sau NFKC
        ("受付日：:" - may doc 2 lan 1 dau hai cham);
    (3) tieng Trung: so hieu cong van "府(2018)120号" (ban in la 〔2018〕).
    Xet tren CA TRANG theo thu tu doc: chu dung canh nhau o 2 block KHAC
    nhau van tinh la ke nhau neu 2 block cung hang (chong doc >= 50%) - do
    that: o bieu mau chu gian cach rong, RapidOCR tra MOI ky tu 1 block.
    Tra ve so don vi da to vang."""
    seq = []  # (block_i, word_i, char)
    for bi, b in enumerate(blocks):
        for wi, u in enumerate(b.get("words", [])):
            for c in _nfkc("".join(str(u.get("text", "")).split())):
                seq.append((bi, wi, c))

    def same_row(i, j):
        bi, bj = seq[i][0], seq[j][0]
        if bi == bj:
            return True
        a, c = blocks[bi].get("bbox"), blocks[bj].get("bbox")
        if not a or not c:
            return False
        return _overlap(a, c) >= 0.5

    bad = set()
    for i, (_bi, _wi, c) in enumerate(seq):
        prev = seq[i - 1][2] if i and same_row(i - 1, i) else ""
        nxt = seq[i + 1][2] if i + 1 < len(seq) and same_row(i, i + 1) else ""
        if (
            src_lang == "ja"
            and c.isdigit()
            and _KANA_RE.match(prev or " ")
            and _KANA_RE.match(nxt or " ")
        ):
            bad.add(seq[i][:2])
        if c in _NO_REPEAT_PUNCT and prev == c:
            bad.update((seq[i - 1][:2], seq[i][:2]))
    # (3) tieng Trung: so hieu cong van "粤府〔2018〕120号" - ngoac 〔〕 hep, mo
    # hinh doc thanh "（2018）" (do that XFUND zh: 6 doan, khong to vang). Chi
    # to vang 2 ngoac khi dung mau Han + ngoac + nam 4 so + ngoac + so + 号.
    if src_lang in ("zh-CN", "zh-TW", "zh"):
        flat = "".join(x[2] for x in seq)
        for m in _ZH_DOCNO_RE.finditer(flat):
            i0, i1 = m.start(1), m.end(1) - 1
            if all(same_row(k, k + 1) for k in range(m.start(), m.end() - 1)):
                bad.update((seq[i0][:2], seq[i1][:2]))
    n = 0
    for bi, wi in bad:
        w = blocks[bi]["words"][wi]
        if w.get("conf", 0) > flag_conf:
            w["conf"] = flag_conf
            n += 1
    return n


def flag_unbalanced_brackets(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """Doi ngoac tren CA TRANG theo thu tu doc (ngoac mo dong o dong sau van
    khop - sach that hay ngat dong giua ngoac). Ngoac dong thua -> to vang tu
    dau dong toi no; ngoac mo thua -> to vang tu no toi cuoi dong. Khong sua
    chu. Tra ve so tu da to vang."""
    seq = []  # (block_i, word_i, char)
    for bi, b in enumerate(blocks):
        for wi, w in enumerate(b.get("words", [])):
            for c in w.get("text", ""):
                seq.append((bi, wi, c))
    stack, bad = [], []
    for pos, (bi, wi, c) in enumerate(seq):
        if c in _CMP_CHARS:
            nxt = next((x[2] for x in seq[pos + 1 :] if not x[2].isspace()), "")
            if nxt and (nxt.isdigit() or nxt in "=＝-－."):
                continue
        if c in _BRACKET_OPEN:
            stack.append((pos, _BRACKET_OPEN[c]))
        elif c in _BRACKET_PAIRS:
            want = _BRACKET_PAIRS[c]
            k = len(stack) - 1
            while k >= 0 and stack[k][1] != want:
                k -= 1
            if k >= 0:
                stack = stack[:k]  # ngoac mo khac chen giua -> bo (da thua)
            else:
                bad.append(("close", pos))
    bad.extend(("open", p) for p, _ in stack)
    flagged = set()
    for kind, pos in bad:
        bi, wi, _c = seq[pos]
        ws = blocks[bi].get("words", [])
        rng = range(0, wi + 1) if kind == "close" else range(wi, len(ws))
        for j in rng:
            flagged.add((bi, j))
    for bi, j in flagged:
        w = blocks[bi]["words"][j]
        if w.get("conf", 0) > flag_conf:
            w["conf"] = flag_conf
    return len(flagged)


def _fix_blocks_digits(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """FIX-F9 NOGUESS (user 01/12 23:29 "co sao thi dung do" + "khong duoc thi boi vang"): KHONG doi
    chu so/chu cai OCR nua ("S00 mg" giu "S00 mg"). fix_digit_lookalikes chi con dung de PHAT HIEN:
    word nghi doc nham -> TO VANG (conf <= flag_conf) + goi y (flag_noguess); text block giu nguyen.
    Tra ve (so_cho_nghi_ngo, danh_sach_word_to_vang)."""
    total, fixed_words = 0, []

    def _flag(w, sug):
        if w.get("flag_noguess"):
            return 0
        w["flag_noguess"] = sug
        try:
            if float(w.get("conf", 0) or 0) > flag_conf:
                w["conf"] = flag_conf
        except (TypeError, ValueError):
            w["conf"] = flag_conf
        if w.get("text", "") not in fixed_words:
            fixed_words.append(w.get("text", ""))
        return 1

    for b in blocks:
        ws = b.get("words", [])
        for w in ws:
            nw, kw = fix_digit_lookalikes(w.get("text", ""))
            if kw:
                total += _flag(w, nw)
        # Word le (S00 tach khoi "mg" o word sau): xet kem word ke tiep.
        for i in range(len(ws) - 1):
            pair = f"{ws[i].get('text', '')} {ws[i + 1].get('text', '')}"
            nw, kw = fix_digit_lookalikes(pair)
            if kw:
                first = nw.split(" ", 1)[0]
                if first != ws[i].get("text"):
                    total += _flag(ws[i], first)
        if not ws:
            _nt, k = fix_digit_lookalikes(b.get("text", ""))
            if k:
                # block khong co word -> khong to vang tung tu duoc: dua ca dong vao danh sach vang
                total += k
                b["conf"] = min(float(b.get("conf", flag_conf) or 0), flag_conf)
                fixed_words.append(b.get("text", ""))
    return total, fixed_words


# ------------------------------------------------------------------ fix45: tu nhan dien ngon ngu OCR
# Chu chi tieng Viet moi co (tieng Phap cung co e/a/o co dau nen KHONG
# dem a-huyen, e-sac, e-mu... la bang chung tieng Viet).
_VI_ONLY_CHARS = set(
    "ăđơưảãạẻẽẹỉĩịỏõọủũụỷỹỵỳýấầẩẫậắằẳẵặếềểễệốồổỗộớờởỡợứừửữựíìóòú"
    "ĂĐƠƯẢÃẠẺẼẸỈĨỊỎÕỌỦŨỤỶỸỴỲÝẤẦẨẪẬẮẰẲẴẶẾỀỂỄỆỐỒỔỖỘỚỜỞỠỢỨỪỬỮỰÍÌÓÒÚ"
)
_LANG_PROBE_CACHE = {}


def _installed_tess_langs():
    """Ngon ngu Tesseract co tren may (cache). Loi -> tap rong."""
    key = getattr(getattr(pytesseract, "pytesseract", None), "tesseract_cmd", "")
    if key in _LANG_PROBE_CACHE:
        return _LANG_PROBE_CACHE[key]
    try:
        langs = set(tess_list_langs())  # D12: cung duong goi an toan
    except Exception:  # noqa: BLE001
        langs = set()
    _LANG_PROBE_CACHE[key] = langs
    return langs


def guess_latin_lang(words, installed=None):
    """Tu cac tu OCR luot nhanh (text, conf) -> ma ngon ngu Google cho OCR
    ('vi', 'en', 'fr', ...) hoac None neu khong du bang chung.

    Quy tac (don gian, do that fix45):
      - Chi dung tu conf >= 60 co >= 2 chu cai.
      - >= 10% so tu co chu CHI tieng Viet moi co -> 'vi'.
      - Con lai: langdetect tren chu THUONG (chu IN HOA lam langdetect doan
        sai - bia sach doan 'de'), chi chon trong ngon ngu Tesseract co tren
        may; khong chac -> 'en' (khong co dau tieng Viet nao thi doc bang
        eng tot hon eng+vie: vie them nham lan dau cho chu Latin)."""
    toks = [t for t, c in words if c >= 60 and sum(ch.isalpha() for ch in t) >= 2]
    letters = sum(sum(ch.isalpha() for ch in t) for t in toks)
    if len(toks) < 4 or letters < 20:
        return None
    vi_words = sum(1 for t in toks if any(ch in _VI_ONLY_CHARS for ch in t))
    if vi_words >= max(1, 0.10 * len(toks)):
        return "vi"
    installed = installed if installed is not None else _installed_tess_langs()
    best = "en"
    try:
        from langdetect import DetectorFactory, detect_langs

        DetectorFactory.seed = 0
        cands = detect_langs(" ".join(toks).lower())
        for c in cands:
            code = {"zh-cn": "zh-CN", "zh-tw": "zh-TW"}.get(c.lang, c.lang)
            info = config.LANGS.get(code)
            if not info or info.get("script", "latin") != "latin" or code == "vi":
                continue
            tl = info.get("tess", "")
            if c.prob >= 0.80 and tl in installed:
                best = code
            break
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("ocr_engine.guess_latin_lang", _sd_e)
    return best


_PROBE_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_PROBE_KANA_RE = re.compile(r"[\u3041-\u309f\u30a1-\u30fa]")
_PROBE_HANGUL_RE = re.compile(r"[\uac00-\ud7a3\u1100-\u11ff\u3130-\u318f]")
CJK_PROBE_MIN_CHARS = 15
CJK_PROBE_MIN_CONF = 60.0


def guess_cjk_from_words(results):
    """results: {tess_lang: [(text, conf), ...]} tu cac luot doc nhanh ->
    ma Google ('zh-CN'/'zh-TW'/'ja'/'ko') hoac None. Chi tinh ky tu dung he
    chu cua mo hinh trong tu tin cay >= 60; can >= 15 ky tu VA tin cay trung
    binh >= 60 (trang hinh ve / chu Latin mo khong bao gio bi gan nham)."""
    best, best_n = None, 0
    for lang, words in results.items():
        confs = [c for _t, c in words if c >= 0]
        if not confs or sum(confs) / len(confs) < CJK_PROBE_MIN_CONF:
            continue
        good = "".join(t for t, c in words if c >= 60)
        han, kana, hangul = (len(r.findall(good)) for r in (_PROBE_HAN_RE, _PROBE_KANA_RE, _PROBE_HANGUL_RE))
        if lang == "kor":
            n, code = hangul, "ko"
        elif lang == "jpn":
            # Nhat phai co kana that; khong kana -> de mo hinh Trung quyet
            n, code = (han + kana, "ja") if kana >= 5 else (0, "ja")
        else:
            n, code = han, ("zh-TW" if lang == "chi_tra" else "zh-CN")
        if n > best_n:
            best, best_n = code, n
    return best if best_n >= CJK_PROBE_MIN_CHARS else None


def _guess_cjk_lang(small):
    installed = _installed_tess_langs()
    # chi_tra chi thu khi KHONG co chi_sim (2 mo hinh doc cung 1 trang Han deu
    # ra nhieu chu; phan biet gian/phon de cho lop sau / nguoi dung chon)
    order = [lg for lg in ("chi_sim", "jpn", "kor") if lg in installed]
    if "chi_sim" not in installed and "chi_tra" in installed:
        order.insert(0, "chi_tra")
    if not order:
        return None
    results = {}
    for lg in order:
        ws = _tess_words(small, lg, 3)
        results[lg] = [(w["text"], w["conf"]) for w in ws]
    code = guess_cjk_from_words(results)
    if code:
        log_event("INFO", "OCR-LANG", f"Tu nhan dien: trang chu {code} (thu {'+'.join(order)})")
    return code


def detect_ocr_lang(img, tesseract_cmd=None):
    """Luot OCR nhanh (mo hinh fast, anh thu nho) bang eng+vie de chon
    NGON NGU OCR khi nguoi dung de "Tu nhan dien". Tra (ma_google|None,
    so_giay). Loi -> (None, ...) va giu eng+vie nhu cu (khong bao gio lam
    hong OCR)."""
    t0 = time.time()
    try:
        small = img
        if img.size[0] > 1700:
            r = 1700 / img.size[0]
            small = img.resize((1700, max(1, int(img.size[1] * r))))
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        ws = _tess_words(small, "eng+vie", 3)
        code = guess_latin_lang([(w["text"], w["conf"]) for w in ws])
        if code is None:
            # fix45 p3d (do that wintest syn_cjk_zh: "Tu nhan dien" chi biet chu
            # Latin -> trang tieng Trung doc bang eng+vie ra "FI LE che ee",
            # tin cay 20.7% -> ca trang giu goc). Khong du chu Latin -> thu
            # luot nhanh bang mo hinh Trung/Nhat/Han co tren may.
            code = _guess_cjk_lang(small)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-OCR-02", f"Nhan dien ngon ngu OCR loi: {e}")
        code = None
    return code, round(time.time() - t0, 1)



def _avg_conf(blocks):
    confs = [b["conf"] for b in blocks if b.get("conf", 0) > 0]
    return round(sum(confs) / len(confs), 1) if confs else 0.0


_DE_LEX_CHECKED = []


def _de_lexicon_check_once():
    """FIXJ-P (AUDIT_FIXHI m-4): ocr_vlm._de_word lui ve 'tu hop le' khi khong nap duoc
    app.de_lexicon (vd ban dong goi thieu module) -> luat tieng Duc yeu di LANG LE.
    Ghi log E-OCR-02 MOT lan moi phien de biet (khong doi ket qua). True = co tu dien."""
    if _DE_LEX_CHECKED:
        return _DE_LEX_CHECKED[0]
    try:
        from .de_lexicon import DE_WORDS

        ok = bool(DE_WORDS)
    except Exception:  # noqa: BLE001
        ok = False
    _DE_LEX_CHECKED.append(ok)
    if not ok:
        _log_event("WARNING", "E-OCR-02", "Khong nap duoc tu dien tieng Duc (de_lexicon): luat tu tieng Duc"
                   " o muc Chuan/Ky nhat chay o che do lui (it to vang hon)", {"layer": "de_lexicon"})
    return ok


_WORD_HAS_CONTENT_RE = re.compile(r"\w", re.UNICODE)


def _word_conf_low(w, min_conf):
    """FIXJ-P: tu can to vang vi do tin cay thap HOAC khong co do tin cay that.
    conf <= 0 / None / NaN / khong phai so -> vang neu tu co chu/so (khong vang
    dau cau / vach ke tran)."""
    t = str((w or {}).get("text") or "")
    if not t.strip():
        return False
    c = (w or {}).get("conf")
    try:
        c = float(c)
    except (TypeError, ValueError):
        c = None
    if c is None or c != c or c <= 0:
        return bool(_WORD_HAS_CONTENT_RE.search(t))
    return c < float(min_conf)


def _page_script(blocks):
    """FIXJ-P (AUDIT M-3): chu viet CHU DAO cua trang khi chua biet ngon ngu:
    'latin' / 'cjk' / 'greek' / 'cyrillic' / None (qua it chu)."""
    import unicodedata

    cnt = {"latin": 0, "cjk": 0, "greek": 0, "cyrillic": 0, "other": 0}
    for b in blocks or []:
        for ch in str(b.get("text") or ""):
            if not ch.isalpha():
                continue
            o = ord(ch)
            if 0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0x3040 <= o <= 0x30FF \
                    or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x2FFFF:
                cnt["cjk"] += 1
                continue
            try:
                nm = unicodedata.name(ch)
            except ValueError:
                cnt["other"] += 1
                continue
            if nm.startswith("LATIN"):
                cnt["latin"] += 1
            elif nm.startswith("GREEK"):
                cnt["greek"] += 1
            elif nm.startswith("CYRILLIC"):
                cnt["cyrillic"] += 1
            else:
                cnt["other"] += 1
    tot = sum(cnt.values())
    if tot < 20:
        return None
    best = max(cnt, key=cnt.get)
    return best if cnt[best] >= 0.6 * tot else None


# Chu Hy Lap / Cyrillic / Number Forms CO HINH GIONG chu Latin (A B E H I K M N O
# P T X Y Z, a c e o p x y, Ⅰ-ⅿ): token toan nhung chu nay tren trang chu dao Latin
# rat co the la OCR doc nham chu Latin (BMI -> ΒΜΙ, TB -> ΤΒ, poc -> рос).
_LATIN_LOOKALIKE = set(
    "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧαοιρυνκχ"  # Hy Lap
    "АВЕЅІЈКМНОРСТХУаеіјорсхуѕԁԛԝ"  # Cyrillic
) | {chr(c) for c in range(0x2160, 0x2189)}  # Number Forms (Ⅰ..ↈ, ⅰ..ⅿ)


def _strict_script_flags(blocks):
    """FIXJ-P (AUDIT M-3): ngon ngu CHUA nhan dien duoc -> che do CHAT NHAT:
    trang chu dao Latin: token pha chu viet (Latin + Hy Lap/Cyrillic) hoac token
    toan chu giong-Latin (Hy Lap/Cyrillic/Number Forms) -> VANG. Chi to vang,
    KHONG BAO GIO thay chu khi ngon ngu chua ro."""
    import unicodedata

    if _page_script(blocks) != "latin":
        return []
    out = []
    for b in blocks or []:
        for tok in re.findall(r"\S+", str(b.get("text") or "")):
            letters = [ch for ch in tok if ch.isalpha() or 0x2160 <= ord(ch) <= 0x2188]
            if not letters:
                continue
            kinds = set()
            for ch in letters:
                try:
                    nm = unicodedata.name(ch)
                except ValueError:
                    nm = ""
                if nm.startswith("LATIN"):
                    kinds.add("latin")
                elif nm.startswith("GREEK"):
                    kinds.add("greek")
                elif nm.startswith("CYRILLIC"):
                    kinds.add("cyrillic")
                elif 0x2160 <= ord(ch) <= 0x2188:
                    kinds.add("numform")
                else:
                    kinds.add("other")
            mixed = "latin" in kinds and len(kinds) > 1
            lookalike = "latin" not in kinds and all(ch in _LATIN_LOOKALIKE for ch in letters)
            if (mixed or lookalike) and tok not in out:
                out.append(tok)
    return out


# ------------------------------------------------------------------ FIXC5B §20.7 (c5g: dot nang cap OCR lai anh 74-95 s/trang)
# Ket qua OCR CUOI cung (sau Lens / bo phieu / to vang) cua 1 trang duoc NHO trong bo nho theo khoa trang cua
# ocr_lens.page_key (duong dan + so trang + kich thuoc + mtime file) + kich thuoc anh + ngon ngu + cai dat OCR. CHI dung
# lai trong pham vi `reuse_scope()` (app mo pham vi nay cho DOT NANG CAP len Google: dich lai doan offline + lam lai file)
# -> dot nang cap KHONG quet lai (luat user "không quét lại khi nâng cấp"). Dot dich thuong: nhu cu (khong dung lai).
# Khong nho ket qua chua chac: Lens loi/cho doc lai (lens_pending), Ky nhat do dang, het thoi gian trang, lop loi.
import collections as _collections  # noqa: E402
import copy as _copy  # noqa: E402

_RES_MEMO = _collections.OrderedDict()
_RES_MEMO_MAX = 48
_RES_MEMO_LOCK = threading.Lock()
_REUSE = [0]
_OCR_OPT_KEY = re.compile(r"(?i)ocr|lens|tess|scan|dpi|column|careful|vlm|deskew|prep|reader|psm|engine")


class reuse_scope:
    """with ocr_engine.reuse_scope(): ... - ket qua OCR da nho cua trang duoc dung lai (khong quet lai)."""

    def __enter__(self):
        with _RES_MEMO_LOCK:
            _REUSE[0] += 1
        return self

    def __exit__(self, *a):
        with _RES_MEMO_LOCK:
            _REUSE[0] = max(0, _REUSE[0] - 1)
        return False


def reuse_active():
    return _REUSE[0] > 0


def _eff_tess(tesseract_cmd):
    """Duong Tesseract thuc dung cho 1 lan OCR: truyen ro -> duong do; None -> duong pytesseract dang dung."""
    try:
        t = tesseract_cmd
        if not t:
            import pytesseract as _pt

            t = getattr(_pt.pytesseract, "tesseract_cmd", "") or ""
        t = str(t)
        if t and not os.path.isabs(t):
            import shutil as _sh

            t = _sh.which(t) or t
        return os.path.normcase(os.path.abspath(t)) if t else ""
    except Exception:  # noqa: BLE001
        return str(tesseract_cmd or "")


def _memo_key(img, src_lang, settings, tesseract_cmd):
    try:
        from . import ocr_lens as _ol

        pk = getattr(_ol._TL, "key", None)
        if pk is None or pk[0] == "img":
            return None
        # c5m (PC 2026-12-09 19:14/19:17): dot nang cap kho (upgrade_all) goi voi opts DA LUU cua viec (PendingUpgrades
        # chi giu gia tri don) + tesseract_cmd=None, con luc dich/xuat GUI truyen duong Tesseract that -> khoa lech, OCR
        # lai 103 s + 75 s. Khoa chi gom gia tri don (nhu kho luu) + duong Tesseract THUC DUNG (None -> duong dang cai).
        opt = tuple(sorted((str(k), repr(v)) for k, v in (settings or {}).items()
                           if _OCR_OPT_KEY.search(str(k)) and isinstance(v, (str, int, float, bool, type(None)))))
        try:
            # Lane A 15/12: cache-only khong duoc lam lech khoa memo (ban da
            # luu luc Lens duoc phep phai tra duoc khi ghi/resume cache-only).
            _s_key = {k: v for k, v in (settings or {}).items() if k != "_cache_only"}
            lens_ok = bool(_ol.lens_allowed(_s_key)[0])
        except Exception:  # noqa: BLE001
            lens_ok = None
        _rd = str(config.ocr_reader_of(settings))
        # 1.6.8.3 X1: Chi Lens khong dung Tesseract -> duong Tesseract KHONG nam trong khoa (pha dich / pha xuat / Word
        # cung dot truyen duong Tesseract khac nhau -> truoc day khoa lech -> OCR lai ca trang)
        _tk = "" if (_rd == "lens_only" and lens_ok) else _eff_tess(tesseract_cmd)
        return (pk, tuple(img.size), str(src_lang), opt, _tk, lens_ok, _rd)
    except Exception:  # noqa: BLE001
        return None


def _memo_ok(res):
    if not isinstance(res, dict):
        return False
    if res.get("lens_pending") or res.get("ocr_vlm_incomplete") or res.get("budget_hit"):
        return False
    if (res.get("lens") or {}).get("kept_page"):
        return False  # lane A 15/12: trang giu goc vi Lens khong doc duoc khong phai ban da doc
    if int(res.get("degraded_layers") or 0) or res.get("layer_error"):
        return False
    return True


def memo_clear():
    """C6-PDF (ALL-9 2026-12-10): dot bam tay MOI -> bo ket qua OCR da nho cua cac dot truoc (dot moi doc lai tu dau,
    nhu nguoi dung mong khi dich lai). Trong 1 dot (dich -> xuat -> tu dich tiep/nang cap) ket qua van dung lai."""
    with _RES_MEMO_LOCK:
        _RES_MEMO.clear()


def memo_get(img, src_lang, settings, tesseract_cmd=None):
    """Trong reuse_scope(): ban sao ket qua OCR da nho cua trang dang danh dau (ocr_lens.page_key); khong co -> None."""
    if not reuse_active():
        return None
    key = _memo_key(img, canon_lang(src_lang), settings, tesseract_cmd)
    if key is None:
        return None
    with _RES_MEMO_LOCK:
        hit = _RES_MEMO.get(key)
        if hit is not None:
            _RES_MEMO.move_to_end(key)
    if hit is None:
        return None
    _log_event("INFO", "E-OCR-REUSE", "Dùng lại kết quả nhận dạng chữ đã có của trang (không quét lại)",
               {"page": key[0][1], "file": os.path.basename(str(key[0][0]))})
    return _copy.deepcopy(hit)


# B4 (1.6.8.4): nho ket qua Lens xuong o - tat app mo lai dich tiep cung
# chuong khong goi Lens lai tung trang (~1 phut/anh). Khoa gom duong dan +
# so trang + kich thuoc + mtime file + co anh + ngon ngu + cai dat OCR:
# file doi thi khoa doi -> doc lai. Tran dung luong, tu don file cu nhat.
_DISK_MEMO_MAX_BYTES = 300 * 1024 * 1024


def _disk_memo_path(key):
    import hashlib

    h = hashlib.sha256(repr(key).encode("utf-8", "replace")).hexdigest()
    return os.path.join(config.BASE_DIR, "cache", "lens_memo", h + ".pkl")


def _disk_memo_get(key):
    try:
        import pickle

        with open(_disk_memo_path(key), "rb") as fh:
            res = pickle.load(fh)  # noqa: S301 - file cache cua chinh app ghi
        return res if _memo_ok(res) else None
    except Exception:  # noqa: BLE001
        return None


def _disk_memo_put(key, res):
    try:
        import pickle

        path = _disk_memo_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            pickle.dump(res, fh, protocol=4)
        os.replace(tmp, path)
        # don tran dung luong (file cu nhat truoc)
        d = os.path.dirname(path)
        files = [(os.path.getmtime(os.path.join(d, f)), os.path.getsize(os.path.join(d, f)),
                  os.path.join(d, f)) for f in os.listdir(d) if f.endswith(".pkl")]
        total = sum(sz for _m, sz, _p in files)
        for _m, sz, fp in sorted(files):
            if total <= _DISK_MEMO_MAX_BYTES:
                break
            try:
                os.remove(fp)
                total -= sz
            except OSError:
                pass
    except Exception as _e:  # noqa: BLE001
        _sd_note("ocr_engine.disk_memo", _e)


def disk_memo_clear():
    """Nut xoa trong Nang cao: xoa toan bo nho Lens tren o."""
    import shutil

    shutil.rmtree(os.path.join(config.BASE_DIR, "cache", "lens_memo"), ignore_errors=True)
    try:
        from . import ocr_lens as _ol

        _ol.disk_cache_clear()  # lane A 15/12: ca ban Lens tho lens_raw
    except Exception:  # noqa: BLE001
        pass


def ocr_page(img, src_lang, settings, tesseract_cmd=None, progress=None):
    """FIXC5B §20.7: ocr_page that + nho ket qua; trong reuse_scope() tra ban sao ket qua da nho (khong quet lai)."""
    hit = memo_get(img, src_lang, settings, tesseract_cmd)
    if hit is not None:
        return hit
    key = _memo_key(img, canon_lang(src_lang), settings, tesseract_cmd)
    if key is not None and str(config.ocr_reader_of(settings)) == "lens_only":
        disk = _disk_memo_get(key)
        if disk is not None:
            _log_event("INFO", "E-OCR-REUSE",
                       "Dùng lại kết quả Lens đã lưu của trang (không gọi Lens lại)",
                       {"page": key[0][1], "file": os.path.basename(str(key[0][0]))})
            with _RES_MEMO_LOCK:
                _RES_MEMO[key] = _copy.deepcopy(disk)
            return disk
    res = _ocr_page_core(img, src_lang, settings, tesseract_cmd, progress)
    # Lane A 15/12: cache-only ma chua co ban da luu -> trang giu goc; TUYET
    # DOI khong nho ket qua giu-goc do vao memo (phien/dot sau tuong da doc).
    _cache_only = bool((settings or {}).get("_cache_only"))
    if key is not None and not _cache_only and _memo_ok(res) \
            and str(config.ocr_reader_of(settings)) == "lens_only":
        _disk_memo_put(key, _copy.deepcopy(res))
    if key is not None and not _cache_only and _memo_ok(res):
        try:
            snap = _copy.deepcopy(res)
            with _RES_MEMO_LOCK:
                _RES_MEMO[key] = snap
                _RES_MEMO.move_to_end(key)
                while len(_RES_MEMO) > _RES_MEMO_MAX:
                    _RES_MEMO.popitem(last=False)
        except Exception as _e:  # noqa: BLE001 - nho ket qua chi la phu tro
            _sd_note("ocr_engine.ocr_page.memo", _e)
    return res


def _lens_only_active(settings):
    """1.6.8.3 R1: True khi che do OCR = Chi Lens VA Lens duoc phep gui (khong Chi offline / cai dat doc duoc)."""
    try:
        if config.ocr_reader_of(settings) != "lens_only":
            return False
        from . import ocr_lens

        return bool(ocr_lens.lens_allowed(settings)[0])
    except Exception as e:  # noqa: BLE001
        _sd_note("ocr_engine._lens_only_active", e)
        return False


def _lens_cols(img, settings):
    """Cot van ban bang PHEP DIEM ANH (khong Tesseract): xam -> khu nen -> Otsu -> detect_columns + _merge_false_splits
    (cung ham duong may). Toa do anh goc. Loi -> 1 cot."""
    try:
        if not (settings or {}).get("ocr_two_column", True):
            return [(0, img.size[0])], 0.0
        binary, _rep = preprocess(img, {"ocr_upscale": False, "ocr_deskew": False, "ocr_denoise": False})
        sx = img.size[0] / max(1, binary.size[0])
        cols = detect_columns(binary)
        cols = _merge_false_splits(cols, binary)
        cols = [(round(a * sx), round(b * sx)) for a, b in cols] or [(0, img.size[0])]
        try:
            import numpy as _np

            ink = float((_np.asarray(binary.convert("L")) < 128).mean())
        except Exception:  # noqa: BLE001
            ink = 0.0
        return cols, ink
    except Exception as e:  # noqa: BLE001
        _sd_note("ocr_engine._lens_cols", e)
        return [(0, img.size[0])], 0.0


def _deskew_before_lens(img, settings):
    """1.6.9.0 (5) tich hop: chinh thang trang scan nghieng TRUOC Lens.

    Chi khi Lens that su duoc gui (lens_allowed): cache-only / offline /
    Chi may -> tra nguyen anh, khong xoay, khong gui gi. Chi xoay khi
    goc chac chan (imageprep.deskew_for_lens); anh goc khong bi sua.
    Tra (anh_gui_Lens, bao_cao|None)."""
    st = settings or {}
    if st.get("_cache_only"):
        return img, None
    try:
        from . import ocr_lens as _ol

        if not _ol.lens_allowed(st)[0]:
            return img, None
        from .imageprep import deskew_for_lens

        out, rep = deskew_for_lens(
            img, settings=st,
            page=st.get("_page_no") or st.get("page_no"))
        if rep.get("applied"):
            _log_event("INFO", "OCR-DESKEW", rep.get("summary_vi") or "",
                       {"page": rep.get("page"),
                        "angle": rep.get("angle")})
        return out, rep
    except Exception as e:  # noqa: BLE001 - loi thi gui anh goc nhu cu
        _sd_note("ocr_engine._deskew_before_lens", e)
        return img, None


def _map_res_bbox(res, size, angle, back):
    """Anh xa moi khung trong ket qua OCR giua anh goc va anh da thang
    (khoi + tu + vung hong + so trang) bang core1690_b.map_bbox."""
    if not angle:
        return res
    from .core1690_b import map_bbox

    for b in res.get("blocks") or []:
        if b.get("bbox"):
            b["bbox"] = map_bbox(b["bbox"], size, angle, back=back)
        for w in b.get("words") or []:
            if isinstance(w, dict) and w.get("bbox"):
                w["bbox"] = map_bbox(w["bbox"], size, angle, back=back)
    for k in ("failed_regions", "page_numbers"):
        for r in res.get(k) or []:
            if isinstance(r, dict) and r.get("bbox"):
                r["bbox"] = map_bbox(r["bbox"], size, angle, back=back)
    return res


def _ocr_page_lens(img, src_lang, settings):
    """1.6.8.3 R1/R2 (user 2026-12-11 10:08 "chỉ len là mỗi len đọc thôi chứ"; 10:12 "việc ai thì người đó làm"):
    trang scan o che do Chi Lens. KHONG mot luot Tesseract nao (khong available_engines / OSD / detect_ocr_lang / 4 view /
    bo phieu / doc lai hang / o bang / muc ngoai dong). Chi phep diem anh (cot) + 1 lan Lens (ocr_lens.apply_lens ->
    merge_layout). Lens khong doc duoc -> giu anh goc ca trang + vang (lens_keep_page), khong chu may. User doi che do
    trong luc cho -> LensModeChanged (lop goi doc lai theo che do moi)."""
    from . import ocr_lens

    t0 = _now()
    # 1.6.9.0 (5): trang nghieng -> gui ban da thang cho Lens, khung
    # Lens anh xa nguoc ve toa do trang GOC o duoi (anh goc giu nguyen).
    _lens_img, _deskew = _deskew_before_lens(img, settings)
    _dang = float((_deskew or {}).get("angle") or 0.0) \
        if (_deskew or {}).get("applied") else 0.0
    cols, ink = _lens_cols(_lens_img, settings)
    res = {"text": "", "blocks": [], "avg_conf": 0.0, "engine": "lens", "engines_used": ["lens"], "columns": len(cols),
           "low_conf_words": [], "prep": {"steps": [], "angle": 0.0, "scale": 1.0, "threshold": None}, "warnings": [],
           "tess_lang": tess_lang_for(src_lang), "ocr_lang_detected": None, "noise_lines": 0, "noise_words": 0,
           "low_sticky": [], "failed_regions": [], "page_numbers": [], "_lens_layout": True, "_lens_cols": cols,
           "budget_hit": 0, "degraded_layers": 0, "layer_error": None}
    t_cols = round(_now() - t0, 2)
    try:
        _st = dict(settings or {}, _deskew_angle=_dang) if _dang else settings
        res = ocr_lens.apply_lens(_lens_img, res, src_lang, _st)
        if _dang and not (res.get("lens") or {}).get("kept_page"):
            _map_res_bbox(res, img.size, _dang, back=True)
    except ocr_lens.LensModeChanged:
        raise
    except Exception as e:  # noqa: BLE001 - loi bat ngo: giu anh goc ca trang + vang (khong chu may)
        if type(e).__name__ == "LensWaitStopped":
            raise
        _log_event("WARNING", "E-OCR-LENS", f"Chi Lens: lop Lens loi bat ngo ({type(e).__name__}: {e}) - giu anh goc + vang",
                   {"layer": "ocr_lens"})
        res = ocr_lens.lens_keep_page(res, "error", img.size)
        res["degraded_layers"] = 1
        res["layer_error"] = f"ocr_lens: {e}"
    for k in ("_lens_layout", "_lens_cols", "_lens_script"):
        res.pop(k, None)
    if src_lang == "auto" and res.get("text"):
        try:
            from .translator import detect_language

            _d = detect_language(res["text"])
            if _d:
                res["ocr_lang_detected"] = _d
        except Exception as e:  # noqa: BLE001
            _sd_note("ocr_engine._ocr_page_lens.lang", e)
    if _deskew:
        res["deskew"] = {k: _deskew.get(k) for k in
                         ("angle", "applied", "page", "summary_vi",
                          "reason_vi")}
    ll = res.setdefault("lens_layout", {})
    ll["ink_ratio"] = round(ink, 4)
    ll["seconds_cols"] = t_cols
    ll["seconds_total"] = round(_now() - t0, 1)
    return res


def _ocr_page_lens_finish(res, src_lang):
    """1.6.8.3 R1: cac lop CHI TO VANG tren chu Lens (Q90 ocr_vlm.flag_standard + luat he chu khi 'Tu nhan dien') - cung
    luat nhu cuoi _ocr_page_core. Khong Ky nhat (second_read) - trang Lens doc giu DUNG chu Lens."""
    try:
        from . import ocr_vlm

        _fl = src_lang
        if src_lang == "auto":
            _det = res.get("ocr_lang_detected")
            _det = canon_lang(_det) if isinstance(_det, str) and _det else None
            if _det and _det != "auto":
                _fl = _det
        extra = list(ocr_vlm.flag_standard(res.get("blocks") or [], _fl) or [])
        if _fl == "auto":
            extra.extend(x for x in _strict_script_flags(res.get("blocks") or []) if x not in extra)
        if extra:
            low = list(res.get("low_conf_words") or [])
            low.extend(x for x in extra if x not in low)
            res["low_conf_words"] = low
        res["ocr_read_mode"] = "standard"
    except Exception as e:  # noqa: BLE001
        _log_event("WARNING", "E-OCR-02", f"Lop ocr_vlm loi, giu ket qua Chuan: {e}", {"layer": "ocr_vlm"})
        res["degraded_layers"] = int(res.get("degraded_layers", 0) or 0) + 1
        res["layer_error"] = res.get("layer_error") or f"ocr_vlm: {e}"
    return res


def _ocr_page_core(img, src_lang, settings, tesseract_cmd=None, progress=None):
    """OCR 1 trang (xem _ocr_page_impl). fix44: them "degraded_layers" (so
    lan lop nang cao bi loi), "layer_error" (loi dau tien) va "tess_lang"
    (ngon ngu OCR da dung) de bao cao noi that voi nguoi dung."""
    # P5: diem an toan GIUA 2 trang - ap che do toc do (Nhuong may / Toan luc)
    # da hen; trang dang doc giu so luong cu. So luong KHONG doi ket qua.
    try:
        from . import perf_policy as _perf

        _perf.checkpoint()
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("ocr_engine.ocr_page", _sd_e)
    _LAYER_FAILS.n = 0
    _LAYER_FAILS.first = None
    src_lang = canon_lang(src_lang)
    try:
        _bud = float((settings or {}).get("ocr_page_budget_s", OCR_PAGE_BUDGET_S))
    except (TypeError, ValueError):
        _bud = OCR_PAGE_BUDGET_S
    _t0 = _now()
    if _lens_only_active(settings):
        # 1.6.8.3 R1: Chi Lens -> duong thuan Lens (khong Tesseract). Doi che do trong luc cho -> duong cu ben duoi.
        try:
            from . import ocr_lens as _olm

            return _ocr_page_lens_finish(_ocr_page_lens(img, src_lang, settings), src_lang)
        except _olm.LensModeChanged as _mc:
            log_event("INFO", "OCR-LENS-LAYOUT", f"Doi che do OCR trong luc cho Lens ({_mc}) - doc trang theo che do moi")
    if not _offline_ocr_allowed(settings) and os.environ.get("SACHDICH_TEST_NO_LENS") != "1":
        # 1.6.8.3 (user 11:13): khong chon Chi may TUONG MINH -> KHONG BAO GIO roi xuong Tesseract (vd. cai dat khong
        # doc duoc / Lens tam khong duoc phep): giu anh goc ca trang + vang.
        from . import ocr_lens as _olm

        _why = "unknown_mode"
        try:
            _why = _olm.lens_allowed(settings)[1] or "mode"
        except Exception:  # noqa: BLE001
            pass
        r0 = {"blocks": [], "text": "", "low_conf_words": [], "low_sticky": [], "warnings": [], "failed_regions": []}
        return _olm.lens_keep_page(r0, _why, img.size)
    _OCR_DEADLINE.t = _t0 + max(1.0, _bud)
    _OCR_DEADLINE.hit = 0
    try:
        res = _ocr_page_impl(img, src_lang, settings, tesseract_cmd, progress)
    finally:
        _hit = int(getattr(_OCR_DEADLINE, "hit", 0) or 0)
        _OCR_DEADLINE.t = None
    res["budget_hit"] = _hit
    if _hit:
        log_event("WARNING", "E-OCR-STALL", f"OCR trang qua {int(_bud)} s - bo qua {_hit} lan doc lai con lai",
                  {"seconds": round(_now() - _t0, 1), "skipped_calls": _hit})
        res.setdefault("warnings", []).append(wmsg("ocr_page_budget", s=int(_bud), n=_hit))
    n = int(getattr(_LAYER_FAILS, "n", 0) or 0)
    res["degraded_layers"] = n
    res["layer_error"] = getattr(_LAYER_FAILS, "first", None)
    res.setdefault("tess_lang", tess_lang_for(src_lang))
    # 1.6.8 B1 (user 2026-12-02 19:52/20:10): Google Lens doc lai trang - cho khac bo doc trong may ->
    # TO VANG; Lens loi/bi chan -> giu ket qua tren + thong bao. Tat / che do (3) -> khong gui gi.
    # 1.6.9.0 (5): che do Tu dong cung chinh thang truoc Lens; khoi may
    # anh xa sang toa do anh da thang de ghep, roi anh xa nguoc ve goc.
    _lens_img, _deskew = _deskew_before_lens(img, settings)
    _dang = float((_deskew or {}).get("angle") or 0.0) \
        if (_deskew or {}).get("applied") else 0.0
    if _dang:
        _map_res_bbox(res, img.size, _dang, back=False)
    try:
        from . import ocr_lens

        _st = dict(settings or {}, _deskew_angle=_dang) if _dang else settings
        res = ocr_lens.apply_lens(_lens_img, res, src_lang, _st)
    except Exception as e:  # noqa: BLE001 - lop phu khong bao gio lam mat trang
        if type(e).__name__ == "LensWaitStopped":
            raise  # user bam Dung khi dang cho Lens (che do Chi Lens) -> dung dot, khong doc may lang le
        _log_event("WARNING", "E-OCR-LENS", f"Lop Google Lens loi, giu ket qua trong may: {e}", {"layer": "ocr_lens"})
        res["degraded_layers"] = int(res.get("degraded_layers", 0) or 0) + 1
        res["layer_error"] = res.get("layer_error") or f"ocr_lens: {e}"
        try:  # 1.6.8: KHONG lang le dung bo doc may - Chi Lens: to vang ca trang + bao; Tu dong: bao + doc lai sau
            from . import config as _cfg
            from . import ocr_lens as _ol

            _m = _cfg.ocr_reader_of(settings)
            if _m != "machine" and _ol.lens_allowed(settings)[0]:
                res["ocr_by"] = "machine"
                if _m == "lens_only":
                    _n = _ol._yellow_all(res, "lens_failed")
                    res.setdefault("warnings", []).append(wmsg("ocr_lens_only_bad", why=wmsg("ocr_lens_why_error"), n=_n))
                else:
                    res["lens_pending"] = "error"
                    res.setdefault("warnings", []).append(wmsg("ocr_lens_auto_fb", why=wmsg("ocr_lens_why_error")))
        except Exception as _e2:  # noqa: BLE001
            _sd_note("ocr_engine.ocr_page.lens_fallback", _e2)
    if _dang:
        if not (res.get("lens") or {}).get("kept_page"):
            _map_res_bbox(res, img.size, _dang, back=True)
        res["deskew"] = {k: _deskew.get(k) for k in
                         ("angle", "applied", "page", "summary_vi",
                          "reason_vi")}
    # OCRV (v1.6.7): Q90 + luat 'x' o MOI muc doc - chi THEM to vang, khong doi
    # chu/do tin cay (do that 23 trang: bat '04-25', '4.1)', 'x'->'×').
    try:
        from . import ocr_vlm

        # FIXJ-P (AUDIT_FIXHI M-3): mac dinh "Tu nhan dien" -> truoc day truyen 'auto'
        # nen luat he chu (ΒΜΙ, ΤΒ, рос, Ⅱ...) khong co hieu luc. Gio: ngon ngu DA
        # NHAN DIEN cua trang; khong nhan dien duoc -> che do chat nhat (chu viet chu
        # dao cua trang, chi to vang, khong thay).
        _fl = src_lang
        if src_lang == "auto":
            _det = res.get("ocr_lang_detected")
            _det = canon_lang(_det) if isinstance(_det, str) and _det else None
            if _det and _det != "auto":
                _fl = _det
        if str(_fl).startswith("de"):
            _de_lexicon_check_once()
        extra = list(ocr_vlm.flag_standard(res.get("blocks") or [], _fl) or [])
        if _fl == "auto":
            extra.extend(x for x in _strict_script_flags(res.get("blocks") or []) if x not in extra)
        if extra:
            low = list(res.get("low_conf_words") or [])
            low.extend(x for x in extra if x not in low)
            res["low_conf_words"] = low
        res["ocr_read_mode"] = "standard"
        if str((settings or {}).get("ocr_read_mode", "standard")) == "best" and res.get("ocr_by") != "lens":
            # 1.6.8 (3 che do OCR): trang Lens doc -> chu = DUNG chu Lens; Ky nhat (doc lai + thay chu vang) chi cho
            # trang bo doc trong may doc
            res = ocr_vlm.second_read(img, res, src_lang, settings)
    except Exception as e:  # noqa: BLE001 - lop phu khong bao gio lam mat trang
        _log_event("WARNING", "E-OCR-02", f"Lop ocr_vlm loi, giu ket qua Chuan: {e}", {"layer": "ocr_vlm"})
        res["degraded_layers"] = int(res.get("degraded_layers", 0) or 0) + 1
        res["layer_error"] = res.get("layer_error") or f"ocr_vlm: {e}"
    return res


def _ocr_page_impl(img, src_lang, settings, tesseract_cmd=None, progress=None):
    """OCR 1 trang sach (anh PIL). Tra ve dict day du + bao cao chat luong.

    img: anh goc. Ham tu tien xu ly, tach cot, OCR tung cot, ghep lai
    theo thu tu doc, loc header/footer, noi tu gach noi.

    Luu y toa do: tien xu ly co the PHONG anh (upscale) nen anh nhi phan
    lon hon anh goc - cot phat hien tren anh da xu ly phai duoc doi ve
    ty le anh goc truoc khi cat anh goc, keo cat sai toa do gay crash.
    """
    avail = available_engines(tesseract_cmd, deep=True)
    if not avail:
        raise RuntimeError("Khong tim thay engine OCR nao. Cai Tesseract OCR (xem README).")
    tess_lang = tess_lang_for(src_lang)
    info = config.LANGS.get(src_lang, {})
    engine = choose_engine(src_lang, settings.get("ocr_engine", "auto"), avail)
    psm = int(settings.get("ocr_psm", 3))
    min_conf = float(settings.get("ocr_min_conf", 60))
    careful = bool(settings.get("ocr_careful", False))

    # Xoay trang 90/180/270 do (OSD) TRUOC khi tien xu ly: trang xoay
    # ngang khong bao gio OCR duoc neu khong sua. Chi chay khi co
    # Tesseract; tin OSD chi khi do tin cay cao (xem imageprep.osd_rotation).
    # fix45/heavy (chat luong truoc): OSD tren anh DU phan giai. Truoc day
    # thu nho con 1200 px "de OSD nhanh" -> do that (fix45/heavy raw/
    # osd_lang.jsonl + osd_book.jsonl): trang xoay 90/180/270 nhan ra dung
    # 37/108 o 1200 px, 108/108 o anh du phan giai; trang dung 36/36 ca hai
    # (0 lan xoay sai). Ton them ~3-5 s/trang (2 nhan).
    if settings.get("ocr_auto_rotate", True) and "tesseract" in avail:
        try:
            small = img.copy()
            if OSD_MAX_WIDTH and small.size[0] > OSD_MAX_WIDTH:
                r = OSD_MAX_WIDTH / small.size[0]
                small = small.resize((OSD_MAX_WIDTH, int(small.size[1] * r)), 1)
            rot = osd_rotation(small, tesseract_cmd)
            if rot:
                img = img.rotate(-rot, expand=True)
                prep_report_extra = f"Da xoay trang {-rot} do (OSD)"
            else:
                prep_report_extra = ""
        except Exception:
            prep_report_extra = ""
    else:
        prep_report_extra = ""

    # Cho tien xu ly biet he chu de khoi lam hong net chu
    # (vd: bo qua MedianFilter voi tieng Trung/Nhat/Han).
    prep_settings = dict(settings)
    prep_settings["ocr_script"] = script_of(src_lang)
    processed, prep_report, gray_proc = preprocess(img, prep_settings, return_gray=True)
    if prep_report_extra:
        prep_report["steps"].append(prep_report_extra)
    # fix45: "Tu nhan dien" -> luot doc nhanh chon DUNG 1 ngon ngu OCR
    # (truoc day luon eng+vie: bia sach tieng Anh chi dat 50.6%). Khong du
    # bang chung -> giu eng+vie nhu cu.
    ocr_detected = None
    if src_lang == "auto" and "tesseract" in avail:
        ocr_detected, _det_s = detect_ocr_lang(processed, tesseract_cmd)
        if ocr_detected:
            src_lang = ocr_detected
            tess_lang = tess_lang_for(src_lang)
            info = config.LANGS.get(src_lang, {})
            engine = choose_engine(src_lang, settings.get("ocr_engine", "auto"), avail)
            log_event(
                "INFO",
                "OCR-LANG",
                f"Tu nhan dien ngon ngu OCR: {src_lang} ({tess_lang}, {_det_s}s)",
            )
    # Ty le giua anh goc va anh da xu ly (upscale giu ty le, x == y)
    scale_x = img.size[0] / processed.size[0] if processed.size[0] else 1.0
    scale_y = img.size[1] / processed.size[1] if processed.size[1] else 1.0
    if settings.get("ocr_two_column", True):
        cols_proc = detect_columns(processed)
        # Gop cac cot tach sai (khe giua tu bi nhan nham la ranh cot)
        # truoc khi cat anh: chu trong ranh ao se khong bi cat mat
        # (xem _merge_false_splits).
        cols_proc = _merge_false_splits(cols_proc, processed)
        cols_orig = [(round(a * scale_x), round(b * scale_x)) for a, b in cols_proc]
    else:
        cols_proc = [(0, processed.size[0])]
        cols_orig = [(0, img.size[0])]
    if len(cols_orig) != len(cols_proc):
        cols_proc, cols_orig = [(0, processed.size[0])], [(0, img.size[0])]

    # Goc deskew (neu co): cot cat tren anh goc phai mo rong them theo
    # do lech (tan(goc) * cao trang / 2) neu khong ranh cot thang se
    # cat mat chu o dau/cuoi trang tren anh goc dang lech.
    deskew_ang = float(prep_report.get("angle", 0.0) or 0.0)
    col_margin = (
        6 + int(abs(math.tan(math.radians(deskew_ang))) * img.size[1] / 2) if deskew_ang else 6
    )
    # RapidOCR tu tim dong chu tren CA trang (mo hinh det): cat trang theo
    # cot truoc khi doc se CAT DOI dong khi phat hien cot sai (do that:
    # trang tieng Nhat 2 dong, dong 1 dai hon dong 2 -> phan duoi dong 1
    # bi coi la "cot 2" -> '7日間です。' bi doc tach va xep cuoi trang).
    # Doc ca trang 1 lan; cot phat hien duoc van dung de xep thu tu doc
    # (sort_reading_order) nen trang 2 cot that van dung thu tu.
    if engine == "rapidocr":
        ocr_cols_proc, ocr_cols_orig = [(0, processed.size[0])], [(0, img.size[0])]
    else:
        ocr_cols_proc, ocr_cols_orig = cols_proc, cols_orig
    _NOISE_ONLY.lines = _NOISE_ONLY.words = 0
    all_blocks, warnings = _ocr_columns(
        img,
        processed,
        ocr_cols_proc,
        ocr_cols_orig,
        (scale_x, scale_y),
        engine,
        tess_lang,
        info,
        psm,
        tesseract_cmd,
        careful,
        min_conf,
        avail,
        progress,
        angle=deskew_ang,
        margin=col_margin,
        gray=gray_proc,
    )
    failed_regions = list(getattr(_FAILED_REGIONS, "items", None) or [])
    avg_conf = _avg_conf(all_blocks)
    noise = (_NOISE_ONLY.lines, _NOISE_ONLY.words)

    # Thu lai voi PSM 6 (khoi van ban dong nhat) khi do tin cay thap:
    # nhieu trang scan lech/nho chi doc tot o PSM khac. Chi ap dung cho
    # Tesseract, khong ap dung khi da o che do doc ky (da co 2 engine).
    if engine == "tesseract" and not careful and psm != 6 and avg_conf < min_conf:
        try:
            _NOISE_ONLY.lines = _NOISE_ONLY.words = 0
            blocks2, warnings2 = _ocr_columns(
                img,
                processed,
                cols_proc,
                cols_orig,
                (scale_x, scale_y),
                engine,
                tess_lang,
                info,
                6,
                tesseract_cmd,
                False,
                min_conf,
                avail,
                None,
                angle=deskew_ang,
                margin=col_margin,
                gray=gray_proc,
            )
            failed2 = list(getattr(_FAILED_REGIONS, "items", None) or [])
            avg2 = _avg_conf(blocks2)
            # Chi doi sang PSM 6 khi vua tin cay hon VUA khong mat noi
            # dung: ban it block hon nhung tin cay cao hon se lam mat
            # chu ma khong bao gi.
            len1 = sum(len(b["text"]) for b in all_blocks)
            len2 = sum(len(b["text"]) for b in blocks2)
            if avg2 > avg_conf and len2 >= 0.8 * max(len1, 1):
                warnings.append(wmsg("ocr_psm6_better", a=avg_conf, b=avg2))
                all_blocks, warnings = blocks2, warnings + warnings2
                avg_conf = avg2
                failed_regions = failed2
                noise = (_NOISE_ONLY.lines, _NOISE_ONLY.words)
            elif avg2 > avg_conf:
                warnings.append(
                    wmsg(
                        "ocr_psm6_lossy",
                        a=avg_conf,
                        b=avg2,
                        n=100 - 100 * len2 // max(len1, 1),
                    )
                )
        except Exception as e:
            # V-raw: warning chi noi ket qua + hanh dong, khong nhung raw
            # exception (duong dan tessdata/traceback). Chi tiet ghi log.
            warnings.append(wmsg("ocr_psm6_fail"))
            log_event(
                "WARNING",
                "E-OCR-02",
                f"Thu lai PSM 6 loi: {e}",
            )

    # Loai block trung do 2 cot cat chong len nhau (khi deskew mo rong
    # le cat): cung text, tam gan nhau thi chi giu ban tin cay hon.
    deduped = []
    for b in all_blocks:
        t = b["text"].strip()
        cx = (b["bbox"][0] + b["bbox"][2]) / 2
        cy = (b["bbox"][1] + b["bbox"][3]) / 2
        dup = None
        if t:
            for d in deduped:
                if d["text"].strip() != t:
                    continue
                dcx = (d["bbox"][0] + d["bbox"][2]) / 2
                dcy = (d["bbox"][1] + d["bbox"][3]) / 2
                if abs(cx - dcx) < 30 and abs(cy - dcy) < 30:
                    dup = d
                    break
        if dup is not None:
            if b["conf"] > dup["conf"]:
                dup.update(b)
            continue
        deduped.append(b)
    all_blocks = deduped

    # fix45 p3c: chu trong bang ma luot doc ca trang bo sot (vung bang bi
    # coi la hinh) -> doc lai rieng tung o (xem recover_table_cells).
    if engine == "tesseract" and settings.get("ocr_table_reread", True):
        all_blocks, _n_cells = recover_table_cells(
            img, all_blocks, tess_lang, best_tessdata_dir(tess_lang, tesseract_cmd)
        )
        if _n_cells:
            warnings.append(wmsg("ocr_table_cells", n=_n_cells))

    all_blocks = sort_reading_order(all_blocks, cols_orig, page_w=img.size[0], page_h=img.size[1])
    kept, removed = filter_header_footer(
        all_blocks, img.size[1], settings.get("ocr_remove_header_footer", True)
    )
    if removed:
        warnings.append(wmsg("ocr_header_footer", n=len(removed)))
    # FIXR (v1.6.7): luat so/muc luc don gian - CHI to vang.
    numx_flags = []
    try:
        numx_flags = flag_number_layout(kept)
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-OCR-02", f"Luat so/muc luc loi: {e}")
    if engine == "tesseract" and settings.get("ocr_unread_ink_flag", True):
        try:
            _added = []
            _ink_v, _n_ink = flag_unread_ink(img, kept, [r["bbox"] for r in failed_regions], tess_lang=tess_lang,
                                             mask=[b["bbox"] for b in removed if b.get("bbox")],
                                             best_dir=best_tessdata_dir(tess_lang, tesseract_cmd), added=_added)
            numx_flags.extend(x for x in _ink_v if x not in numx_flags)
            # MINORFIX-B A13/A14: cho doc lai duoc -> chen khoi VANG dung cho (sau dong cung
            # hang, hoac theo vi tri doc); con lai -> canh bao nhu cu.
            for _rd in _added:
                _after = _rd.pop("_after", None)
                _idx = next((k for k, b in enumerate(kept) if b is _after), None)
                if _idx is None:
                    _cy = (_rd["bbox"][1] + _rd["bbox"][3]) / 2
                    _idx = max([k for k, b in enumerate(kept) if b["bbox"][3] <= _cy
                                and b["bbox"][0] < _rd["bbox"][2] and _rd["bbox"][0] < b["bbox"][2]] or [len(kept) - 1])
                kept.insert(_idx + 1, _rd)
                _n_ink -= 1
            if _n_ink > 0:
                warnings.append(wmsg("ocr_ink_unread", n=_n_ink))
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-OCR-02", f"Tim cho co net chu khong doc duoc loi: {e}")
    if failed_regions:
        warnings.append(wmsg("ocr_region_failed", n=len(failed_regions),
                             c=", ".join(str(r.get("column")) for r in failed_regions)))
    n_cross = sum(int(b.get("crosscheck_diff", 0) or 0) for b in kept)
    if n_cross:
        warnings.append(wmsg("ocr_crosscheck", n=n_cross))
    n_gap = sum(int(b.get("ink_gap", 0) or 0) for b in kept)
    if n_gap:
        warnings.append(wmsg("ocr_ink_gap", n=n_gap))
    n_digit_fix, fixed_words = _fix_blocks_digits(kept)
    # fix45 p3: ma ICD / ky hieu xet nghiem (I50.9, ClCr, HbA1c) - sua co ngu
    # canh + to vang, khong bao gio im lang.
    try:
        _n_med, _med_flag = fix_medical_codes(kept)
        n_digit_fix += _n_med
        fixed_words = list(fixed_words) + [w for w in _med_flag if w not in fixed_words]
    except Exception as e:  # noqa: BLE001
        log_event("WARNING", "E-OCR-02", f"Kiem tra ma ICD/xet nghiem loi: {e}")
    if src_lang == "ja":
        normalize_ja_middle_dot(kept)
    if src_lang in ("zh-CN", "zh-TW", "ja", "ko"):
        n_odd = flag_cjk_glyph_oddities(kept, src_lang)
        if src_lang == "ko":
            try:
                n_odd += flag_ko_mid_particle(kept)
            except Exception as e:  # noqa: BLE001
                log_event("WARNING", "E-OCR-02", f"Kiem tra tro tu giua tu loi: {e}")
        if n_odd:
            warnings.append(wmsg("ocr_cjk_odd", n=n_odd))
        n_br = flag_unbalanced_brackets(kept)
        if n_br:
            warnings.append(wmsg("ocr_cjk_brackets", n=n_br))
    if n_digit_fix:
        warnings.append(wmsg("ocr_digit_fix", n=n_digit_fix))
    # Engine THUC SU da doc (sau failover co the khac engine da chon):
    # bao cao dung su that, khong bao "rapidocr" khi Tesseract doc thay.
    used_counts = {}
    for b in kept:
        e = b.get("engine")
        if e:
            used_counts[e] = used_counts.get(e, 0) + 1
    if used_counts:
        engine = max(used_counts, key=lambda k: (used_counts[k], k == engine))
    tone_flagged = []
    if src_lang == "vi" and gray_proc is not None:
        sharp = page_sharpness(gray_proc)
        prep_report["sharpness"] = sharp
        # fix45 p3: Laplace thap vi MUC NHAT (tuong phan thap) chu khong mo
        # -> canh van sac (page_edge_ratio >= VI_TONE_EDGE_MIN) -> KHONG to
        # vang hang loat (bench vi faint 200/300: CER 0-0.48%, to vang ~200).
        edge = page_edge_ratio(gray_proc) if sharp is not None and sharp < VI_TONE_BLUR_THRESHOLD else None
        prep_report["edge_ratio"] = edge
        if sharp is not None and sharp < VI_TONE_BLUR_THRESHOLD and (edge is None or edge < VI_TONE_EDGE_MIN):
            tone_flagged = flag_ambiguous_tones(kept)
            if tone_flagged:
                warnings.append(wmsg("ocr_blur_vi", s=f"{sharp:.0f}", n=len(tone_flagged)))
    if src_lang in ("zh-CN", "zh-TW", "ja") and gray_proc is not None:
        sharp = prep_report.get("sharpness")
        if sharp is None:
            sharp = page_sharpness(gray_proc)
            prep_report["sharpness"] = sharp
        if sharp is not None and sharp < BLUR_SHARPNESS_THRESHOLD:
            tone_flagged = flag_ambiguous_cjk_punct(kept)
            if tone_flagged:
                warnings.append(wmsg("ocr_blur_cjk", s=f"{sharp:.0f}", n=len(tone_flagged)))
    if src_lang == "ko" and gray_proc is not None:
        sharp = prep_report.get("sharpness")
        if sharp is None:
            sharp = page_sharpness(gray_proc)
            prep_report["sharpness"] = sharp
        if sharp is not None and sharp < BLUR_SHARPNESS_THRESHOLD:
            tone_flagged = flag_missing_ko_period(kept)
            if tone_flagged:
                warnings.append(wmsg("ocr_blur_ko", s=f"{sharp:.0f}", n=len(tone_flagged)))
    # fix45 (bench fr scan/stain fast-only): "mmHg" doc thanh "mmH£g" ma
    # khong bi to vang - ky tu £ khong thuoc van ban y khoa Latin.
    if src_lang == "vi":
        med_fixed = fix_medical_tone_variants(kept)
        if med_fixed:
            tone_flagged = tone_flagged + [b for _a, b in med_fixed]
            warnings.append(wmsg("ocr_vi_medical_tone", n=len(med_fixed)))
        _nctx, _ctx_fixed = flag_vi_context_tones(kept)
        if _nctx:
            tone_flagged = tone_flagged + [w.get("text", "") for b in kept for w in b.get("words", []) if w.get("tone_ctx")]
        if _nctx and not med_fixed:
            warnings.append(wmsg("ocr_vi_medical_tone", n=_nctx))
    if src_lang not in ("zh-CN", "zh-TW", "ja", "ko"):
        n_susp = flag_suspicious_chars(kept)
        if n_susp:
            tone_flagged = tone_flagged + n_susp
    # (Phai dat SAU khi tone_flagged duoc khoi tao/gan o tren - dat truoc
    # gay UnboundLocalError lam mat CA trang: bench en blur_heavy 200.)
    if noise[0]:
        warnings.append(wmsg("ocr_noise", n=noise[0]))
    if noise[1]:
        warnings.append(wmsg("ocr_noise_edge", n=noise[1]))
    text = blocks_to_text(kept)
    low_words = list(fixed_words) + tone_flagged
    for b in kept:
        for w in b.get("words", []):
            # FIXJ-P (FIXJ-S phat hien): truoc day chi `0 < conf < min_conf` -> tu conf
            # 0.0 / -1 / None / NaN (vd Tesseract doc '5 μg/kg' thanh 'pg/kg' conf 0.0)
            # KHONG vang = sai lieu ngam. Gio: tu CO chu/so ma conf khong dang tin
            # (<= 0, None, NaN, khong doc duoc) -> LUON vang.
            if _word_conf_low(w, min_conf):
                low_words.append(w["text"])
    # FIXR: cum chu (vd '. Benh', '13 17 22 26') phai co trong chu trang - khong co
    # (chu trang bi noi dong/gach noi) -> to tu cuoi cua cum.
    for x in numx_flags:
        if " " in x and x not in text:
            x = x.split()[-1]
        if x not in low_words:
            low_words.append(x)
    # Cac muc FIXR khong duoc lop Ky nhat go vang (ocr_vlm.merge_into_result).
    low_sticky = [x for x in numx_flags if x in low_words] + [
        x.split()[-1] for x in numx_flags if " " in x and x not in text]
    if avg_conf < min_conf:
        warnings.append(wmsg("ocr_low_conf", c=avg_conf))
        log_event(
            "WARNING",
            "E-OCR-03",
            f"Do tin cay OCR trung binh thap ({avg_conf}%)",
            {"engine": engine, "avg_conf": avg_conf},
        )
    return {
        "text": text,
        "blocks": kept,
        "avg_conf": avg_conf,
        "engine": engine,
        "engines_used": sorted(used_counts),
        "columns": len(cols_orig),
        # fix45/heavy: KHONG cat 200 nua - GUI to vang chi cac chu nam trong
        # danh sach nay; trang tieng Viet scan co > 200 muc (do that: bench vi
        # scan/stain/blur/faint deu cham tran 200) -> phan bi cat co the mat
        # to vang. Tra DU danh sach.
        "low_conf_words": list(low_words),
        "prep": prep_report,
        "warnings": warnings,
        "tess_lang": tess_lang,
        "ocr_lang_detected": ocr_detected,
        "noise_lines": noise[0],
        "noise_words": noise[1],
        "low_sticky": low_sticky,
        # FIXR: vung OCR hong (moi engine loi) - toa do anh goc; buoc xuat giu anh goc rieng vung nay.
        "failed_regions": failed_regions,
        # FIX-PC1 (user 2026-12-04 11:21 "tôi cần cả" dau/chan trang): so trang thuan o mep KHONG dich (anh goc giu
        # nguyen) nhung KHONG duoc mat khoi ban ghi -> Word dat vao chan/dau trang that, xuat chu khac co du so trang
        "page_numbers": [{"text": str(b.get("text") or "").strip(), "bbox": tuple(b["bbox"])}
                         for b in removed if b.get("bbox") and str(b.get("text") or "").strip()],
    }


def selftest_main(args):
    """`SachDichPro --ocr-selftest <anh> <ma_ngon_ngu> <file_json>`.

    OCR 1 anh qua ocr_page() (che do auto, Tesseract goi kem) va ghi
    {engine, engines_available, rapidocr_models, text, avg_conf, error}
    ra <file_json>. Exit 0 = doc duoc chu, 1 = loi, 2 = sai doi so.
    Dung de CI kiem tra exe dong lanh that su co RapidOCR + mo hinh."""
    import json

    if len(args) < 3:
        return 2
    path, lang, out = args[0], args[1], args[2]
    rep = {"engine": None, "text": "", "error": None}
    rc = 1
    try:
        from PIL import Image

        settings = dict(config.DEFAULT_SETTINGS)
        settings["ocr_engine"] = "auto"
        settings["ocr_lens"] = False  # 1.6.8 B1: tu kiem OCR (CI/PC) do RIENG bo doc cua app, khong goi Lens
        tess = config.find_tesseract(settings)
        rep["tesseract"] = tess
        # D12: thu muc tessdata THAT dung (CI kiem: phai la cua goi kem)
        rep["tessdata"] = default_tessdata_dir(tess) if tess else None
        rep["engines_available"] = available_engines(tess, deep=True)
        rep["rapidocr_models"] = rapidocr_models_dir(tuple(RAPIDOCR_MODEL_FILES))
        res = ocr_page(Image.open(path).convert("RGB"), lang, settings, tess)
        rep.update(
            engine=res.get("engine"),
            engines_used=res.get("engines_used"),
            text=res.get("text", ""),
            avg_conf=res.get("avg_conf"),
            warnings=res.get("warnings"),
            degraded_layers=res.get("degraded_layers", 0),
            layer_error=res.get("layer_error"),
        )
        # fix44: lop OCR nang cao loi (E-OCR-02, vd tessdata_best sai duong
        # dan) = KHONG DAT trong CI, du van doc ra chu.
        rc = 0 if rep["text"].strip() and not rep["degraded_layers"] else 1
    except Exception as e:  # noqa: BLE001
        rep["error"] = f"{type(e).__name__}: {e}"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=True, indent=1)
    return rc


# fix45 p3 (do that bench vi, ~/workspace/v166-gate/fix45/p3/faint/): phuong sai
# Laplace ty le voi BINH PHUONG do tuong phan muc/giay -> trang MUC NHAT nhung
# NET (faint: muc 150) bi tinh "mo" (35/81 < 120) va to vang ~200 chu du CER
# 0%. Tach 2 hien tuong: do tuong phan (giay p90 - muc p1) rieng, do net CHUAN
# HOA = phuong sai Laplace x (200 / tuong_phan)^2 (dua ve tuong phan cua muc
# den tren giay trang).
SHARP_REF_CONTRAST = 200.0






def page_edge_ratio(gray):
    """Do SAC CANH doc lap voi tuong phan: gradient manh (p99.5 |Sobel|) chia
    tuong phan muc/giay. Canh sac (net) -> cao; mo -> canh trai rong, thap.
    Muc nhat nhung net (faint) giu nguyen ty le nay. None neu loi."""
    try:
        import numpy as np

        a = np.asarray(gray.convert("L"), dtype=np.float32)
        c = float(np.percentile(a, 90) - np.percentile(a, 1))
        if c <= 1 or a.shape[0] < 3 or a.shape[1] < 3:
            return None
        gx = (a[1:-1, 2:] - a[1:-1, :-2]) * 0.5
        gy = (a[2:, 1:-1] - a[:-2, 1:-1]) * 0.5
        g = np.sqrt(gx * gx + gy * gy)
        return float(np.percentile(g, 99.5)) / c
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ fix45 p3: ma ICD + ky hieu xet nghiem
# Do that (heavy/raw/dpi_normal.jsonl, dpi_small.jsonl - Times/Arial 7-11pt,
# scan 300/600): Tesseract doc "I50.9" -> "150.9", "ClCr" -> "CICr",
# "HbA1c" -> "HbA lc"/"HbA" voi conf CAO -> loi IM LANG o ma benh / xet
# nghiem. fix_digit_lookalikes KHONG duoc dong vao token bat dau bang chu
# (B12, SpO2, I10/S00/O80) - phan nay la chieu NGUOC LAI (so -> chu) va chi
# chay khi co NGU CANH ma ICD; moi cho doi deu to vang (conf <= 40) de nguoi
# doc liec lai - khong bao gio doi im lang.
_ICD_CTX_RE = re.compile(r"\b(?:ICD|CIM|CID|ICPC)[-\s]?(?:9|10|11)?\b|\bmã\s+bệnh\b", re.I)
_ICD_CODE_RE = re.compile(r"^[A-TV-Z]\d{2}(?:\.\d{1,3})?$")
# "1"/"l"/"|" doc tu "I"; "0" doc tu "O" (O80); "5" doc tu "S" (S00) KHONG -
# 5xx.x la so lieu pho bien, chi doi khi chac (khong lam).
_ICD_LOOK_RE = re.compile(r"^([1l|0])(\d{2}(?:\.\d{1,3})?)$")
_ICD_FIRST = {"1": "I", "l": "I", "|": "I", "0": "O"}
_UNIT_TOKEN_RE = re.compile(rf"^{_UNIT_RE}(?:/\S*)?[.,;:)]*$")
# Ky hieu xet nghiem: dang doc nham -> dang dung. Chi token NGUYEN (bo dau
# cau 2 dau), phan biet hoa/thuong. Cac dang nham khong phai tu that.
_LAB_FIX = {
    "CICr": "ClCr", "C1Cr": "ClCr", "C|Cr": "ClCr",
    "CrCI": "CrCl", "CrC1": "CrCl", "CrC|": "CrCl",
    "HbAlc": "HbA1c", "HbAIc": "HbA1c", "HbA|c": "HbA1c", "HbAic": "HbA1c",
    "Sp02": "SpO2", "Pa02": "PaO2", "PaC02": "PaCO2", "Fi02": "FiO2", "Sa02": "SaO2",
    "cGFR": "eGFR", "eGFk": "eGFR",
}
# "HbA" + token sau: "lc"/"Ic"/"1c"/"|c" -> gop thanh HbA1c
_HBA_TAIL = {"lc", "Ic", "1c", "|c", "ic"}


def _split_punct(tok):
    m = re.match(r"^([(\[\"'«]*)(.*?)([)\]\"'».,;:!?]*)$", tok)
    return (m.group(1), m.group(2), m.group(3)) if m else ("", tok, "")


def fix_medical_codes(blocks, flag_conf=CROSSCHECK_FLAG_CONF):
    """TO VANG (FIX-F9 NOGUESS: khong sua) ma ICD / ky hieu xet nghiem nghi doc nham (xem tren).
    Tra (so_cho_nghi_ngo, danh_sach_word_to_vang)."""
    n, flagged = 0, []
    for b in blocks:
        words = b.get("words") or []
        text = b.get("text") or ""
        toks = [w.get("text", "") for w in words]
        aligned = bool(words) and " ".join(toks) == text
        if not aligned:
            # khong chia word thang hang voi text -> chi to vang word nghi ngo,
            # sua tren text (an toan: khong dong bo duoc thi khong sua word)
            toks = text.split()
        ctx = bool(_ICD_CTX_RE.search(text))
        cores = [_split_punct(t)[1] for t in toks]
        changed = {}
        merge = set()
        for i, t in enumerate(toks):
            pre, core, post = _split_punct(t)
            new = None
            conf_cap = None
            if core in _LAB_FIX:
                new = _LAB_FIX[core]
            elif core == "HbA" and i + 1 < len(toks) and _split_punct(toks[i + 1])[1] in _HBA_TAIL:
                np_, _c, npost = _split_punct(toks[i + 1])
                new = "HbA1c"
                post = npost
                merge.add(i + 1)
            elif core == "HbA" and not (i + 1 < len(toks) and re.match(r"^(?:1c|2|0|1)\b", toks[i + 1])):
                conf_cap = flag_conf  # "1c" bi mat - khong doan, to vang
            else:
                m = _ICD_LOOK_RE.match(core)
                if m:
                    nxt = toks[i + 1] if i + 1 < len(toks) else ""
                    near = any(_ICD_CODE_RE.match(cores[j]) for j in range(max(0, i - 3), min(len(toks), i + 4)) if j != i)
                    prev_kw = i > 0 and bool(_ICD_CTX_RE.search(toks[i - 1]))
                    sure = near or prev_kw or (ctx and "." in core)
                    if _UNIT_TOKEN_RE.match(nxt):
                        pass  # so lieu co don vi (150.9 mg) - khong phai ma
                    elif sure:
                        new = _ICD_FIRST[m.group(1)] + m.group(2)
                        conf_cap = flag_conf  # suy tu ngu canh -> luon to vang
                    elif ctx:
                        conf_cap = flag_conf  # dong noi ve ICD nhung khong chac -> chi to vang
            if new is not None and new != core:
                changed[i] = (pre + new + post, conf_cap)
            elif conf_cap is not None:
                changed[i] = (t, conf_cap)
        if not changed and not merge:
            continue
        # FIX-F9 NOGUESS (user 01/12 23:29): KHONG thay ma ICD / ky hieu xet nghiem nua ("150.9" giu
        # "150.9", "CICr" giu "CICr", khong gop "HbA lc") - chi TO VANG (conf <= flag_conf) + goi y
        # (flag_noguess). Text block giu nguyen chu OCR.
        for i in sorted(set(changed) | merge | {k - 1 for k in merge}):
            if i < 0 or i >= len(toks):
                continue
            t = toks[i]
            nt, _cap = changed.get(i, (t, None))
            if nt != t:
                n += 1
            targets = [words[i]] if aligned else [w for w in words if w.get("text") == t]
            for w in targets:
                if nt != t:
                    w["flag_noguess"] = nt
                if float(w.get("conf", 0) or 0) > flag_conf:
                    w["conf"] = flag_conf
            if t not in flagged:
                flagged.append(t)
    return n, flagged


# PERF: giai phong mo hinh OCR khi app ranh (perf_policy.release_idle_models).
def _perf_register():
    try:
        from . import perf_policy as _perf

        _perf.on_release(release_ocr_models)
    except Exception as _sd_e:  # noqa: BLE001
        _sd_note("ocr_engine._perf_register", _sd_e)


_perf_register()
