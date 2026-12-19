"""Google Lens lam bo doc chinh cho trang scan (1.6.8, B1 - De_xuat_moi_sau_167.md).

User 2026-12-02 19:52 dong y gui anh trang sach len Google Lens; 20:10 "Đúng rồi dùng google lens"
(khong dang nhap, khong khoa: thu vien chrome-lens-py 4.1.0, MIT - xem THIRD_PARTY_NOTICES.md).

Cach lam (moi trang scan, goi tu ocr_engine.ocr_page SAU khi Tesseract + cac lop cua app da chay):
  1. Gui MOT anh trang (thang xam; thu vien tu thu nho ~1600 px, JPEG q40 nhu Chromium) -> nhan chu
     + khung tung chu (toa do chuan hoa).
  2. Dua khung Lens ve toa do anh OCR (ti le + tinh chinh affine theo cac dong khop) -> gan chu Lens
     vao tung dong (block) cua Tesseract theo vi tri.
  3. So 2 day chu (difflib). Cho GIONG nhau: giu nguyen (khong bao gio GO vang cu). Cho KHAC:
       - lay chu cua Lens (Lens cung la bo doc OCR, khong phai lop doan chu) va TO VANG DAC;
       - BAO VE (giu chu app doc + to vang): chu so / lieu / don vi khac nhau, chu Hy Lap, so mu /
         chi so duoi, Lens tra 'ß/ẞ' (beta doc nham), cum Lens dai bat thuong;
       - chu Tesseract co ma Lens khong co: giu + vang; chu Lens co ma Tesseract mat: chen + vang.
  4. Dong chi Lens doc duoc (Tesseract mat ca dong, nhan hinh): chen dung toa do, VANG CA DONG.
  5. Lens loi / bi chan / qua gio / tra la: trang do giu ket qua cu (Tesseract) + thong bao ro;
     loi lien tiep -> tam ngung Lens mot luc roi thu lai (khong bao gio chan ca luot dich).
  6. KHONG gui gi khi: tat thiet lap "ocr_lens", che do (3) "Chỉ dịch offline" (doc ca dict lan ban
     trong bo nho - doi che do giua dot co hieu luc ngay trang sau), settings khong doc duoc, hoac che
     do khong xac dinh (dong an toan).
Khong ap dung cho CJK (chua do) - giu nguyen duong cu.
"""

from __future__ import annotations

import copy
import difflib
import re
import threading
import time
import unicodedata

from . import config

LENS_TIMEOUT_S = 30.0
MIN_GAP_S = 4.0  # khoang cach toi thieu giua 2 lan gui (nhip nhu nguoi dung binh thuong)
_GAP_S = [MIN_GAP_S]  # nhip cham sach dai (1.6.8.4): doi qua set_min_gap


def min_gap_s():
    return _GAP_S[0]


def set_min_gap(seconds):
    _GAP_S[0] = max(0.0, float(seconds))
    return _GAP_S[0]
FAIL_STREAK_MAX = 3  # loi lien tiep -> tam ngung
PAUSE_S = 20 * 60  # tam ngung Lens sau FAIL_STREAK_MAX loi lien tiep
LENS_FLAG_CONF = 40.0  # = CROSSCHECK_FLAG_CONF (chu bat dong -> vang)
LATIN_ONLY = True
LENS_ENDPOINT = "https://lensfrontend-pa.googleapis.com/v1/crupload"

_GREEK = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u00b5]")
_SUPSUB = re.compile(r"[\u00b2\u00b3\u00b9\u2070-\u209f]")
_SHARP_S = re.compile(r"[\u00df\u1e9e]")
_DIGIT = re.compile(r"\d")
_ALNUM = re.compile(r"[^\W_]", re.U)

_LOCK = threading.Lock()
_STATE = {"last": 0.0, "fails": 0, "paused_until": 0.0, "sent": 0}

# Moi trang scan duoc OCR 2 lan trong 1 lan Dich (khung xem trang + luc xuat PDF, o dpi khac nhau).
# Lens tra toa do CHUAN HOA (0..1) nen dung lai duoc cho anh bat ky do phan giai -> nho theo khoa
# trang (duong dan, so trang, kich thuoc + mtime file) de KHONG gui lan 2.
# Lane A 15/12 (gate Roitt: dong app giua pha ghi, resume doc lai Lens tung
# hinh cached=False): ban tra loi Lens tho con luu BEN tren o (cache/lens_raw,
# khoa bam cua khoa trang/anh + ngon ngu + goc xoay) -> mo lai app / xuat lai /
# doi dinh dang dung lai, 0 lan gui. File doi (mtime/co) hoac anh khac (bam
# anh khac) -> khoa khac -> doc lai dung. Tran dung luong, don file cu nhat.
_CACHE = {}
_CACHE_MAX = 256  # PICLENS: + anh trong file (1 file Word that co 75 anh)
_TL = threading.local()
_DISK_CACHE_MAX_BYTES = 300 * 1024 * 1024


def _disk_cache_path(key):
    import hashlib
    import os

    h = hashlib.sha256(repr(key).encode("utf-8", "replace")).hexdigest()
    return os.path.join(config.BASE_DIR, "cache", "lens_raw", h + ".json")


def _disk_cache_get(key):
    try:
        import json

        with open(_disk_cache_path(key), encoding="utf-8") as fh:
            raw = json.load(fh)
        return raw if isinstance(raw, dict) else None
    except Exception:  # noqa: BLE001 - nho tren o chi la phu tro
        return None


def _disk_cache_put(key, raw):
    try:
        import json
        import os

        path = _disk_cache_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(raw, fh, ensure_ascii=False)
        os.replace(tmp, path)
        d = os.path.dirname(path)
        files = [(os.path.getmtime(os.path.join(d, f)), os.path.getsize(os.path.join(d, f)),
                  os.path.join(d, f)) for f in os.listdir(d) if f.endswith(".json")]
        total = sum(sz for _m, sz, _p in files)
        for _m, sz, fp in sorted(files):
            if total <= _DISK_CACHE_MAX_BYTES:
                break
            try:
                os.remove(fp)
                total -= sz
            except OSError:
                pass
    except Exception:  # noqa: BLE001 - khong luu duoc thi lan sau doc lai nhu cu
        pass


def disk_cache_clear():
    """Nut xoa nho Lens tren o (Nang cao): xoa ca ban tho lens_raw."""
    import os
    import shutil

    shutil.rmtree(os.path.join(config.BASE_DIR, "cache", "lens_raw"),
                  ignore_errors=True)


class page_key:
    """with ocr_lens.page_key((path, pno)): ... - danh dau trang dang OCR (luong hien tai)."""

    def __init__(self, key):
        try:
            import os

            path, pno = key
            path = _ALIAS.get(os.path.normcase(os.path.abspath(path)), path)  # 1.6.8.1: PDF boc anh -> anh goc
            st = os.stat(path)
            self.key = (os.path.abspath(path), int(pno), st.st_size, int(st.st_mtime))
        except Exception:  # noqa: BLE001
            self.key = None

    def __enter__(self):
        self.prev = getattr(_TL, "key", None)
        _TL.key = self.key
        return self

    def __exit__(self, *a):
        _TL.key = self.prev
        return False


_ALIAS = {}  # 1.6.8.1: duong PDF boc anh (image_pdf) -> anh goc (cung khoa Lens, khong gui lan 2)


class alias:
    """with ocr_lens.alias(pdf_boc, anh_goc): ... - trang cua PDF boc dung khoa Lens cua anh goc."""

    def __init__(self, wrapper, original):
        import os

        self.k = os.path.normcase(os.path.abspath(wrapper))
        self.v = original

    def __enter__(self):
        self.prev = _ALIAS.get(self.k)
        _ALIAS[self.k] = self.v
        return self

    def __exit__(self, *a):
        if self.prev is None:
            _ALIAS.pop(self.k, None)
        else:
            _ALIAS[self.k] = self.prev
        return False


class image_key(page_key):
    """PICLENS: with ocr_lens.image_key(bam_anh): ... - anh TRONG file (Word/Excel/PowerPoint/PDF) gui Lens 1 lan
    (cung anh o nhieu cho / doc lai luc du phong -> dung lai ket qua da nho, khong gui lai)."""

    def __init__(self, digest):
        self.key = ("img", str(digest))


class LensUnavailable(RuntimeError):
    def __init__(self, why, detail=""):
        super().__init__(f"{why}: {detail}"[:300])
        self.why = why


# ------------------------------------------------------------------ cho phep gui?
def lens_allowed(settings):
    """(ok, ly_do). Dong an toan: chi True khi CHAC CHAN dang o che do online va thiet lap bat."""
    s = settings or {}
    import os

    if s.get("_cache_only"):
        # Lane A 15/12: ghi/resume/xuat phan da dich/doi dinh dang chi dung ban
        # da luu - TUYET DOI khong gui Lens (apply_lens van tra ban nho tren o
        # neu co; chua co -> giu goc + vang o lop tren).
        return False, "cache_only"
    if os.environ.get("SACHDICH_TEST_NO_LENS") == "1":  # chi bo test cu (tests/_isolate.py) dat
        return False, "test_off"
    if s.get("ocr_lens") is not True:
        # dong an toan: chi gui khi thiet lap CO va = True (cai dat that luon co, mac dinh True);
        # dict tu dung thieu khoa (self-test, script cu) -> khong gui.
        return False, "off"
    if config.ocr_reader_of(s) == "machine":  # 1.6.8: che do OCR "Chỉ máy (offline)"
        return False, "off"
    if s.get("_settings_unreadable") or config.settings_unreadable():
        return False, "unknown_mode"
    if config.live_offline_only():
        return False, "offline_mode"
    mode = config.translate_mode_of(s)
    if mode not in ("online_only", "online_ask_offline"):
        return False, "offline_mode" if mode == "offline_only" else "unknown_mode"
    return True, ""


def _now():
    return time.monotonic()


def reset_state():
    with _LOCK:
        _STATE.update(last=0.0, fails=0, paused_until=0.0, sent=0)
        _CACHE.clear()


# ------------------------------------------------------------------ goi Lens
def _lens_lang(src_lang):
    s = str(src_lang or "").split("-")[0].lower()
    return s if s and s != "auto" else ""


def fetch(img, src_lang, timeout=LENS_TIMEOUT_S):
    """Gui anh -> dict ket qua 'detailed' cua chrome-lens-py. Loi -> LensUnavailable(why)."""
    try:
        import asyncio

        from chrome_lens_py.api import LensAPI  # import tinh (goi __init__ cua thu vien la import dong)
        from chrome_lens_py.exceptions import (
            LensAPIError,
            LensConnectionError,
            LensRateLimitError,
            LensTimeoutError,
        )
    except Exception as e:  # noqa: BLE001 - thieu thu vien trong ban dong goi
        raise LensUnavailable("missing", str(e)) from e
    # 1.6.9.3: anh rat lon thu nho vua ro truoc khi gui (canh dai
    # <= 3600 px); toa do tuong doi khong doi nen khung chu khop goc.
    from .core1693 import prepare_lens_image

    gray, _plan = prepare_lens_image(img)

    async def _go():
        api = LensAPI(
            timeout=timeout,
            trust_env=False,  # tranh loi no_proxy '[::1]' (do 02/12) + khong di vong qua proxy la
            max_retries=0,  # app tu lo thu lai (gian dan), khong de thu vien don dap
            deadline=timeout + 5,
            endpoints=[LENS_ENDPOINT],  # khong cho bien moi truong LENS_ENDPOINT doi dich
            max_concurrent=1,
        )
        try:
            return await api.process_image(gray, ocr_language=_lens_lang(src_lang), output_format="detailed")
        finally:
            await api.aclose()

    try:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_go())
        finally:
            loop.close()
    except LensRateLimitError as e:
        raise LensUnavailable("blocked", str(e)) from e
    except LensTimeoutError as e:
        raise LensUnavailable("timeout", str(e)) from e
    except LensConnectionError as e:
        raise LensUnavailable("network", str(e)) from e
    except LensAPIError as e:
        sc = getattr(e, "status_code", None)
        raise LensUnavailable("blocked" if sc in (302, 403, 429) else "error", str(e)) from e
    except Exception as e:  # noqa: BLE001 - tra ve la (trang CAPTCHA HTML, protobuf hong...)
        raise LensUnavailable("bad_reply", f"{type(e).__name__}: {e}") from e


# ------------------------------------------------------------------ hinh hoc
def _geom_box(g, W, H):
    import math

    cx, cy = float(g["center_x"]) * W, float(g["center_y"]) * H
    w, h = float(g["width"]) * W, float(g["height"]) * H
    a = math.radians(float(g.get("angle_deg") or 0.0))
    ca, sa = abs(math.cos(a)), abs(math.sin(a))
    hw, hh = (w * ca + h * sa) / 2, (w * sa + h * ca) / 2
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def parse_lines(result, W, H):
    """-> [{text, box, words:[{text, box}]}] theo toa do anh OCR (W x H)."""
    out = []
    for blk in (result or {}).get("detailed_blocks") or []:
        for ln in blk.get("lines") or []:
            # Lens tach dau cau thanh "chu" rieng ("mg","/","kg") + 'separator' noi sau moi chu:
            # ghep theo separator -> cum chu nhu tren giay ("mg/kg", "lần,") de so voi Tesseract.
            words, cur, cbox = [], "", None
            raws = ln.get("words") or []
            for k, w in enumerate(raws):
                t = unicodedata.normalize("NFC", str(w.get("text") or ""))
                g = w.get("geometry")
                if g and t.strip():
                    b = _geom_box(g, W, H)
                    cbox = b if cbox is None else (min(cbox[0], b[0]), min(cbox[1], b[1]), max(cbox[2], b[2]), max(cbox[3], b[3]))
                    cur += t.strip()
                sep = w.get("separator")
                if sep is None:
                    sep = " "
                if (sep != "" or k == len(raws) - 1) and cur:
                    words.append({"text": cur, "box": cbox})
                    cur, cbox = "", None
            if not words:
                continue
            box = (min(w["box"][0] for w in words), min(w["box"][1] for w in words),
                   max(w["box"][2] for w in words), max(w["box"][3] for w in words))
            out.append({"text": " ".join(w["text"] for w in words), "box": box, "words": words})
    return out


def _ov(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _area(a):
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def _fit_axis(src, dst):
    n = len(src)
    mx, my = sum(src) / n, sum(dst) / n
    vx = sum((x - mx) ** 2 for x in src)
    if vx <= 1e-6:
        return 1.0, my - mx
    a = sum((x - mx) * (y - my) for x, y in zip(src, dst)) / vx
    return a, my - a * mx


def affine_fit(lines, blocks):
    """Tinh chinh x'=ax*x+bx, y'=ay*y+by tu cac cap (dong Lens, block Tesseract) chong >= 0,5.
    Tra (params, n_pairs, median_resid_px). It cap / lech lon -> giu don vi (1,0,1,0)."""
    pairs = []
    for ln in lines:
        best, bo = None, 0.0
        for b in blocks:
            bb = b.get("bbox")
            if not bb:
                continue
            o = _ov(ln["box"], bb)
            u = _area(ln["box"]) + _area(bb) - o
            r = o / u if u > 0 else 0.0
            if r > bo:
                best, bo = bb, r
        if best is not None and bo >= 0.5:
            pairs.append((ln["box"], best))
    ident = (1.0, 0.0, 1.0, 0.0)
    if len(pairs) < 4:
        return ident, len(pairs), None
    sx = [p[0][0] for p in pairs] + [p[0][2] for p in pairs]
    dx = [p[1][0] for p in pairs] + [p[1][2] for p in pairs]
    sy = [p[0][1] for p in pairs] + [p[0][3] for p in pairs]
    dy = [p[1][1] for p in pairs] + [p[1][3] for p in pairs]
    ax, bx = _fit_axis(sx, dx)
    ay, by = _fit_axis(sy, dy)
    if not (0.9 < ax < 1.1 and 0.9 < ay < 1.1):
        return ident, len(pairs), None
    res = sorted(abs(ax * s + bx - d) for s, d in zip(sx, dx)) + sorted(abs(ay * s + by - d) for s, d in zip(sy, dy))
    res.sort()
    return (ax, bx, ay, by), len(pairs), res[len(res) // 2]


def _apply(box, p):
    ax, bx, ay, by = p
    return (ax * box[0] + bx, ay * box[1] + by, ax * box[2] + bx, ay * box[3] + by)


# ------------------------------------------------------------------ ghep
def _key(t):
    return unicodedata.normalize("NFC", str(t)).strip()


_UNIT = re.compile(
    r"(?i)^[(\[]?(?:[µμu]?m?c?g|mcg|ng|pg|kg|m?l|dl|mmol|µmol|mol|mEq|UI|IU|đv|đơn|U|%|‰|ppm|mm|cm|m|giờ|h|phút|ngày|lần|"
    r"tuần|tháng|IV|IM|SC|TM|TB|PO|SL)(?:[/.,;:)\]].*)?$")


def _guard(tess_toks, lens_toks, prev_tok=""):
    """Ly do GIU chu app doc (vang) thay vi lay chu Lens, hoac '' neu duoc lay Lens.
    prev_tok = chu Tesseract dung NGAY TRUOC cho khac (vd '5' truoc 'mg/kg')."""
    a, b = " ".join(tess_toks), " ".join(lens_toks)
    if _DIGIT.search(a) or _DIGIT.search(b):
        return "number"
    # lieu / don vi / duong dung: '5 mg/kg' vs '5 mcg/kg', 'IV' vs 'IM' - sai la nguy hiem -> giu + vang
    if any(_UNIT.match(t) for t in list(tess_toks) + list(lens_toks)) and (
            _DIGIT.search(prev_tok or "") or any("/" in t for t in list(tess_toks) + list(lens_toks))):
        return "dose"
    if any(re.fullmatch(r"(?i)I[VM]|SC|PO|SL", t.strip(".,;:()")) for t in list(tess_toks) + list(lens_toks)):
        return "dose"
    if _GREEK.search(a):
        return "greek"
    if _SHARP_S.search(b):
        return "greek"
    if _SUPSUB.search(a):
        return "supsub"
    if len(b) > 3 * max(1, len(a)) + 10:
        return "too_long"
    return ""


_NUMTOK = re.compile(r"\d+(?:[.,/]\d+)*")


def _xcell_reorder(tt, lt, i1, i2, j1, j2):
    """1.6.8.2 A6: True khi doan 'replace' co so CHI do lech thu tu qua ke o bang: doan may doc chua token ke doc '|'
    (khoi Tesseract trai qua 2 o), va MOI so trong doan may co trong chu Lens CA KHOI, MOI so trong doan Lens co trong chu
    may CA KHOI (dem so lan, so so nguyen van). Khong ke '|' hoac co so chi 1 ben thay -> False (van vang nhu cu)."""
    try:
        from collections import Counter

        if not any(str(t).strip() in ("|", "||", "¦") for t in tt[i1:i2]):
            return False
        nt = Counter(n for t in tt[i1:i2] for n in _NUMTOK.findall(str(t)))
        nl = Counter(n for t in lt[j1:j2] for n in _NUMTOK.findall(str(t)))
        if not nt and not nl:
            return False
        all_l = Counter(n for t in lt for n in _NUMTOK.findall(str(t)))
        all_t = Counter(n for t in tt for n in _NUMTOK.findall(str(t)))
        return not (nt - all_l) and not (nl - all_t)
    except Exception:  # noqa: BLE001
        return False


def _flag_word(w, other, tag):
    try:
        c = float(w.get("conf"))
    except (TypeError, ValueError):
        c = LENS_FLAG_CONF
    w["conf"] = min(c if c == c else LENS_FLAG_CONF, LENS_FLAG_CONF)
    w["crosscheck"] = (str(w.get("text") or ""), str(other))
    w["flag_lens"] = tag
    return w


def _keep_page_numbers(res, removed, prefer=False):
    """FIX-PC1: so trang thuan o mep (filter_header_footer bo khoi chu dich) -> res["page_numbers"] (de ban ghi Word dat
    vao dau/chan trang that). Trung vi tri voi so trang bo doc may: prefer=True (Chi Lens) -> lay chu Lens."""
    pn = res.setdefault("page_numbers", [])
    for b in removed or ():
        t = str(b.get("text") or "").strip()
        if not t or not b.get("bbox"):
            continue
        bb = tuple(b["bbox"])
        hit = [k for k, x in enumerate(pn) if _ov(tuple(x["bbox"]), bb) > 0.3 * max(1.0, min(_area(bb), _area(tuple(x["bbox"]))))]
        if hit:
            if prefer:
                pn[hit[0]] = {"text": t, "bbox": bb}
            continue
        pn.append({"text": t, "bbox": bb})


def merge(res, lines, page_size=None, picture=False):
    """Ap ket qua Lens (da parse, toa do anh OCR) len ket qua ocr_page (sua TAI CHO). Tra stats.
    picture=True (PICLENS, chu trong anh): (a) KHONG loc dau/chan trang cho dong chi Lens doc (nhan o mep anh la chu
    that, khong phai tieu de trang); (b) dong Tesseract ma Lens KHONG doc duoc chu nao -> moi tu vang 'app_only'
    (luat B1 'chu Tesseract co ma Lens khong co: giu + vang' ap ca dong); (c) danh dau b['lens_seen'] cho dong Lens
    co doc (lop tren dung de phan biet chu that voi net ve)."""
    from .layout import blocks_to_text, filter_header_footer
    from .ocr_engine import join_ocr_words

    blocks = res.get("blocks") or []
    params, npairs, resid = affine_fit(lines, blocks)
    for ln in lines:
        ln["box"] = _apply(ln["box"], params)
        for w in ln["words"]:
            w["box"] = _apply(w["box"], params)
    # Gan chu Lens vao dong (block) Tesseract. Trang chup NGHIENG: khung dong Tesseract cao gap 2-3 lan
    # dong chu va chom len dong ke ben -> chon theo vi tri thoi se nham dong. Nen: (1) ung vien = block
    # chong len khung dong Lens; (2) moi chu chi xet ung vien co khoang x chua tam chu (bang: tach o);
    # (3) giua cac ung vien chon block co CHU GIONG dong Lens nhat (ti le difflib tren day chu).
    assign = {}
    btok = [[_key(w.get("text") or "") for w in (b.get("words") or [])] for b in blocks]
    for li, ln in enumerate(lines):
        lb = ln["box"]
        lh = max(1.0, min(lb[3] - lb[1], 3 * (sum(w["box"][3] - w["box"][1] for w in ln["words"]) / len(ln["words"]))))
        cands = []
        for bi, b in enumerate(blocks):
            bb = b.get("bbox")
            if not bb or not btok[bi]:
                continue
            if bb[1] - 0.3 * lh > lb[3] or bb[3] + 0.3 * lh < lb[1] or bb[0] > lb[2] or bb[2] < lb[0]:
                continue
            r = difflib.SequenceMatcher(None, btok[bi], [_key(w["text"]) for w in ln["words"]], autojunk=False).ratio()
            cands.append((r, bi))
        for wi, w in enumerate(ln["words"]):
            cx = (w["box"][0] + w["box"][2]) / 2
            ok = []
            for r, bi in cands:
                bb = blocks[bi]["bbox"]
                h = max(1.0, min(bb[3] - bb[1], lh))
                if bb[0] - 0.5 * h <= cx <= bb[2] + 0.5 * h:
                    ok.append((r, bi))
            if ok:
                r, bi = max(ok)
                if r > 0.0 or len(ok) == 1:
                    assign.setdefault(bi, []).append((li, wi))
    n_lw = sum(len(ln["words"]) for ln in lines)
    n_as = sum(len(v) for v in assign.values())
    n_tw = sum(len(b.get("words") or []) for b in blocks)
    if n_tw >= 30 and n_lw >= 30 and n_as < 0.5 * n_lw:
        # Khung Lens khong khop trang (xoay/cat khac anh, tra ve trang khac...) -> KHONG ghep gi,
        # de nguyen Tesseract (chen dong 'chi Lens doc' lung tung con te hon).
        raise LensUnavailable("bad_reply", f"geometry {n_as}/{n_lw}")
    low = list(res.get("low_conf_words") or [])
    sticky = list(res.get("low_sticky") or [])
    st = {"pairs": npairs, "resid_px": resid, "replaced": 0, "kept_app": 0, "app_only": 0,
          "lens_added": 0, "lens_only_lines": 0, "agree": 0, "guards": {}, "changes": [],
          "lens_words": n_lw, "assigned": n_as}

    def _yellow(t):
        if t and t not in low:
            low.append(t)
        if t and t not in sticky:
            sticky.append(t)

    plan = []
    n_eq = 0
    for bi, b in enumerate(blocks):
        ws = b.get("words") or []
        lw = sorted(assign.get(bi, []), key=lambda p: (lines[p[0]]["box"][1], p[0], lines[p[0]]["words"][p[1]]["box"][0]))
        if not lw or not ws:
            if picture and ws:
                plan.append((b, ws, None, None, None))
            continue
        b["lens_seen"] = True
        lt = [lines[li]["words"][wi]["text"] for li, wi in lw]
        tt = [str(w.get("text") or "") for w in ws]
        ops = difflib.SequenceMatcher(None, [_key(x) for x in tt], [_key(x) for x in lt], autojunk=False).get_opcodes()
        n_eq += sum(i2 - i1 for op, i1, i2, _j1, _j2 in ops if op == "equal")
        plan.append((b, ws, lt, tt, ops))
    if n_tw >= 30 and n_eq < 0.3 * n_tw:
        # Hai bo doc gan nhu KHONG chu nao giong nhau tren ca trang -> Lens tra ve trang khac / anh lech:
        # khong ghep (tren 14 trang that ti le giong >= 0,7).
        raise LensUnavailable("bad_reply", f"agree {n_eq}/{n_tw}")
    for b, ws, lt, tt, ops in plan:
        if ops is None:  # PICLENS (b): Lens khong doc chu nao o dong nay
            for w in ws:
                if _ALNUM.search(str(w.get("text") or "")):
                    _flag_word(w, "(Lens khong doc)", "app_only")
                    _yellow(w["text"])
                    st["app_only"] += 1
            b["lens_diff"] = 1
            continue
        new_ws, changed = [], 0
        for op, i1, i2, j1, j2 in ops:
            if op in ("replace", "delete"):
                # dau dong / gach dau dong ("—", "•", "|") Lens khong tra: giu nguyen (khong phai chu)
                while i1 < i2 and not _ALNUM.search(tt[i1]):
                    new_ws.append(ws[i1])
                    i1 += 1
                if i1 == i2:
                    if j1 == j2:
                        continue
                    op = "insert"
            if op in ("replace", "insert") and not any(_ALNUM.search(t) for t in lt[j1:j2]):
                # Lens chi thay dau/ky hieu ("|", "+", "-") ma Tesseract khong co: KHONG chen (khong to vang
                # duoc mot dau cau, de nguyen cach doc trong may); cho thay the -> nhu 'Lens khong doc'.
                if op == "insert":
                    continue
                op = "delete"
            if op == "equal":
                new_ws.extend(ws[i1:i2])
                st["agree"] += i2 - i1
                continue
            if op == "delete":
                for w in ws[i1:i2]:
                    if _ALNUM.search(str(w.get("text") or "")):  # dau cau le: giu nguyen, khong co chu de vang
                        _flag_word(w, "(Lens khong doc)", "app_only")
                        _yellow(w["text"])
                    new_ws.append(w)
                st["app_only"] += i2 - i1
                changed += 1
                continue
            if op == "insert":
                for t in [x for x in lt[j1:j2] if _ALNUM.search(x)]:
                    nw = {"text": t, "conf": LENS_FLAG_CONF, "crosscheck": ("(chi Google Lens doc)", t),
                          "flag_lens": "lens_added", "ink_gap": True}
                    _yellow(t)
                    new_ws.append(nw)
                st["lens_added"] += j2 - j1
                st["changes"].append({"from": "", "to": " ".join(lt[j1:j2])})
                changed += 1
                continue
            g = _guard(tt[i1:i2], lt[j1:j2], tt[i1 - 1] if i1 > 0 else "")
            if g:
                for w in ws[i1:i2]:
                    if _ALNUM.search(str(w.get("text") or "")):
                        _flag_word(w, " ".join(lt[j1:j2]), "kept_" + g)
                        _yellow(w["text"])
                    new_ws.append(w)
                st["kept_app"] += i2 - i1
                st["guards"][g] = st["guards"].get(g, 0) + 1
                st["changes"].append({"from": " ".join(tt[i1:i2]), "to": " ".join(lt[j1:j2]), "guard": g})
                changed += 1
                continue
            old = " ".join(tt[i1:i2])
            if i2 - i1 == j2 - j1:
                for w, t in zip(ws[i1:i2], lt[j1:j2]):
                    prev = str(w.get("text") or "")
                    w["text"] = t
                    _flag_word(w, prev, "lens")
                    w["lens_from"] = prev
                    _yellow(t)
                    _yellow(prev)
                    new_ws.append(w)
            else:
                c0 = ws[i1].get("conf") if i1 < len(ws) else LENS_FLAG_CONF
                for t in lt[j1:j2]:
                    nw = {"text": t, "conf": c0, "lens_from": old}
                    _flag_word(nw, old, "lens")
                    _yellow(t)
                    new_ws.append(nw)
                _yellow(old)
            st["replaced"] += j2 - j1
            st["changes"].append({"from": old, "to": " ".join(lt[j1:j2])})
            changed += 1
        if changed:
            b["words"] = new_ws
            b["text"] = join_ocr_words([w["text"] for w in new_ws])
            b["lens_diff"] = changed
    # dong / doan chi Lens doc duoc
    used = {p for v in assign.values() for p in v}
    failed = [r.get("bbox") for r in (res.get("failed_regions") or []) if r.get("bbox")]
    new_blocks = []
    for li, ln in enumerate(lines):
        run = []
        for wi, w in enumerate(ln["words"] + [None]):
            if w is not None and (li, wi) not in used:
                run.append(w)
                continue
            run = [x for x in run if _ALNUM.search(x["text"])]
            if run:
                box = (min(x["box"][0] for x in run), min(x["box"][1] for x in run),
                       max(x["box"][2] for x in run), max(x["box"][3] for x in run))
                txt = " ".join(x["text"] for x in run)
                ar = max(1.0, _area(box))
                hit = any(_ov(box, b["bbox"]) > 0.3 * ar for b in blocks if b.get("bbox"))
                hit = hit or any(_ov(box, f) > 0.3 * ar for f in failed)
                if not hit and _ALNUM.search(txt):
                    new_blocks.append({
                        "text": txt, "bbox": tuple(round(v) for v in box), "conf": LENS_FLAG_CONF,
                        "engine": "lens", "lens_only": True, "ink_gap": 1, "crosscheck_diff": len(run),
                        "words": [{"text": x["text"], "conf": LENS_FLAG_CONF, "ink_gap": True,
                                   "crosscheck": ("(chi Google Lens doc)", x["text"]),
                                   "flag_lens": "lens_only"} for x in run],
                    })
                run = []
    if new_blocks and not picture:
        ph = (page_size or (0, 0))[1] or max([b["bbox"][3] for b in blocks if b.get("bbox")] + [1])
        new_blocks, _rm = filter_header_footer(new_blocks, ph, True)
        _keep_page_numbers(res, _rm)  # FIX-PC1: so trang Lens doc -> ban ghi dau/chan trang (khong mat)
    for nb in sorted(new_blocks, key=lambda b: (b["bbox"][1], b["bbox"][0])):
        cy = (nb["bbox"][1] + nb["bbox"][3]) / 2
        above = [k for k, b in enumerate(blocks) if b.get("bbox") and b["bbox"][3] <= cy
                 and b["bbox"][0] < nb["bbox"][2] and nb["bbox"][0] < b["bbox"][2]]
        idx = max(above, key=lambda k: blocks[k]["bbox"][3]) + 1 if above else 0
        blocks.insert(idx, nb)
        for w in nb["words"]:
            _yellow(w["text"])
        st["lens_only_lines"] += 1
        st["changes"].append({"from": "", "to": nb["text"], "line": True})
    res["blocks"] = blocks
    res["text"] = blocks_to_text(blocks)
    res["low_conf_words"] = low
    res["low_sticky"] = sticky
    return st


# ------------------------------------------------------------------ CHI LENS (user 2026-12-04 09:32)
# User: "làm 3 chế độ cho OCR: OCR chỉ bằng Lens thôi; OCR offline thì bằng máy; OCR khi có mạng là Lens, khi
# mất mạng là máy và có mạng thì OCR Lens tiếp" + 09:34 "Mặc định là chỉ Lens chứ vì Lens là tốt nhất".
# Khi Lens doc duoc trang/anh: CHU CUOI = DUNG CHU LENS DOC (khong tron voi Tesseract, bo luat giu so/Hy Lap cua
# B1). Bo doc trong may CHI con 2 vai tro, deu khong doi chu: (1) KHUNG dong/doan (bo cuc trang, cot, bang - de ve ban
# dich dung cho), (2) TIN HIEU NGHI: cho Lens va may doc khac nhau o SO / LIEU / DON VI / HY LAP / SO MU -> chu
# LENS do bi TO VANG (khong thay). Cac luat chi-to-vang khac (Q90, 'x', Hy Lap theo ngu canh, so de nham...) chay
# sau trong ocr_engine.ocr_page tren chinh chu Lens.
LENS_WORD_CONF = 95.0  # Lens khong tra do tin cay: chu Lens khong bi nghi = tin cay cao (khong vang)
_PURE_DOUBT_KEYS = ("ink_gap", "crosscheck_diff", "lens_diff")
_PURE_FLAG_GUARDS = ("number", "dose", "greek", "supsub", "too_long")
XC_FLAG_CONF = 60.0  # PICLENS-2: may doc khac Lens voi tin cay >= nay -> chu Lens vang (chi danh dau)
_XC_SYM = frozenset("+*^°±⁺⁻#%")
_XC_EDGE = "\"'“”‘’.,;:!?()[]{}<>«»…•·*|"


def _assign_lens_words(blocks, lines):
    """Gan tung chu Lens vao 1 block Tesseract (cung cach merge B1). Tra dict bi -> [(li, wi)]."""
    assign = {}
    btok = [[_key(w.get("text") or "") for w in (b.get("words") or [])] for b in blocks]
    for li, ln in enumerate(lines):
        lb = ln["box"]
        lh = max(1.0, min(lb[3] - lb[1], 3 * (sum(w["box"][3] - w["box"][1] for w in ln["words"]) / len(ln["words"]))))
        cands = []
        for bi, b in enumerate(blocks):
            bb = b.get("bbox")
            if not bb or not btok[bi]:
                continue
            if bb[1] - 0.3 * lh > lb[3] or bb[3] + 0.3 * lh < lb[1] or bb[0] > lb[2] or bb[2] < lb[0]:
                continue
            r = difflib.SequenceMatcher(None, btok[bi], [_key(w["text"]) for w in ln["words"]], autojunk=False).ratio()
            cands.append((r, bi))
        for wi, w in enumerate(ln["words"]):
            cx = (w["box"][0] + w["box"][2]) / 2
            ok = []
            for r, bi in cands:
                bb = blocks[bi]["bbox"]
                h = max(1.0, min(bb[3] - bb[1], lh))
                if bb[0] - 0.5 * h <= cx <= bb[2] + 0.5 * h:
                    ok.append((r, bi))
            if ok:
                r, bi = max(ok)
                if r > 0.0 or len(ok) == 1:
                    assign.setdefault(bi, []).append((li, wi))
    return assign


def _real_text_block(b):
    """Khoi Tesseract trong giong dong chu THAT (khong phai net ve / rac): tin cay >= 60 va co tu >= 2 chu cai."""
    try:
        c = float(b.get("conf"))
    except (TypeError, ValueError):
        return False
    if not (c == c) or c < 60:
        return False
    return any(sum(ch.isalpha() for ch in str(w.get("text") or "")) >= 2 for w in (b.get("words") or []))


# FIX-PC3 (D, do tren PC 04/12: lan Chi Lens 167 anh, 119 chu Lens sai khong vang; fixpc3/d_variants.py): Lens hay
# doc SAI ky hieu ion / dien tich / Hy Lap / dau nhan trong ANH (H+ -> 'H*', Na+ -> 'Na*', Ca++ -> 'Ca**', Cl -> 'CI',
# KCl -> 'KCI', x -> 'X', β -> 'ẞ', IFN-γ -> 'IFN-y', TGF-β -> 'TGF-B', α1- -> 'a1-', OH -> Hy Lap 'ΟΗ', Kirin 'Сза').
# Bo doc may o cac cho nay cung doc sai (luat 'may thay ky hieu ma Lens khong co' chi bat 1/119) -> luat dua tren CHINH
# chu Lens: bat 18/119, them 23 chu vang (18 dung la chu sai). CHI danh dau, chu giu dung nhu Lens.
_LSYM_GREEK_UP = "ΑΒΕΗΙΚΜΝΟΡΤΥΧΖ"


def lens_symbol_suspect(text):
    t = str(text or "").strip(".,;:()[]")
    if not t:
        return False
    if re.search(r"[\u0400-\u04ff]", t):
        return True
    if (re.search("[" + _LSYM_GREEK_UP + "]", t) and re.search(r"[A-Za-z]", t)) or \
            re.fullmatch("[" + _LSYM_GREEK_UP + "]{2,}", t):
        return True
    if re.fullmatch(r"[A-Z]{2,}[A-Za-z]*-[yBagu]", t) or re.fullmatch(r"a\d+-\w+", t) or re.fullmatch(r"[a-z]+-g[A-Z]", t):
        return True
    if re.fullmatch(r"[A-Z]?CI\d*[-−+]?", t) or re.fullmatch(r"[A-Z][a-z]?CI\d*", t):
        return True
    return bool(re.fullmatch(r"[A-Z][a-z]?\*+", t) or "ẞ" in t or re.fullmatch(r"\d+(?:[.,]\d+)?X\d*", t) or t == "X")


# V168-NEXT-3 (do tren du lieu PC 04/12: 167 anh Chi Lens, next3/variants3.py): sau D2 con nhieu chu Lens sai khong
# vang. Luat CHI TO VANG (chu giu dung chu Lens), xet tren DONG Lens:
#  M1 - Lens tra ky hieu cong thuc dang ma ('K ^ +', 'C l^ -', 'H_{2}*O', 'dot'): co '^', '_{', '\\', '{', '}' hoac
#       ten lenh cong thuc -> vang (bat 15 chu sai, them 5 cho vang, 0 vang nham).
#  G  - chu don 'a'/'y'/'u'/'g' (Hy Lap α/γ/μ doc thanh Latin) trong dong tieng Viet hoac o cuoi dong -> vang (2/2).
#  R1 - 'THO'/'THo'/'TH' (TH0/TH1: so 0 doc thanh chu o, chi so mat) -> vang (4/4).
#  R2 - ky hieu ion dung tran (Na, K, H, Ca, Cl, Mg, Fe, 'Cat'): dau dien tich co the bi mat -> vang (4 dung / 3 nham).
# Tong: bat 25/92 chu sai chua vang (thang do da sua: gach ngang/nhay, chu nhieu tieng), them 18 cho vang (15 dung la
# chu sai). Khong bat duoc (gioi han): sai DAU tieng Viet ma chu van co nghia (trì/trĩ, lối/lồi) - can doan chu, cam.
_LX_CMD = {"dot", "cdot", "frac", "sqrt", "rightarrow", "leftarrow", "mathrm"}
_LX_ION = {"Na", "K", "H", "Ca", "Cl", "Mg", "Fe", "Cat"}
_VI_CH = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


def lens_line_suspects(texts):
    """texts = cac chu (theo thu tu) cua MOT dong Lens trong anh. Tra tap chi so chu can TO VANG (luat M1/G/R1/R2)."""
    texts = [str(x or "") for x in texts]
    vi_line = any(_VI_CH.search(x) for x in texts)
    out = set()
    for j, w in enumerate(texts):
        t = w.strip(".,;:()[]")
        if not t:
            continue
        if "^" in w or "_{" in w or "\\" in w or "{" in w or "}" in w or t in _LX_CMD:
            out.add(j)
        elif w in ("a", "y", "u", "g") and (vi_line or j == len(texts) - 1):
            out.add(j)
        elif re.fullmatch(r"[A-Z]{2}[oO]", t) or t == "TH":
            out.add(j)
        elif w in _LX_ION:
            out.add(j)
    return out


def _lens_vi_nonsyllable(text, is_syl):
    """V168-NEXT-4: True = chu La-tinh co DAU tieng Viet nhung co phan (tach theo . - /) khong phai am tiet hop le."""
    if is_syl is None:
        return False
    t = str(text or "").strip(".,;:()[]\"'!?…–+*%“”")
    if not t or t.isascii() or not _VI_CH.search(t):
        return False
    if re.search(r"[^\W\d_]", t) and t == t.upper():
        return False  # viet tat in hoa ('ĐTB')
    if re.search(r"[\u0370-\u03ff\u1e9e\u00b5]", t):
        return False  # Hy Lap / ẞ / micro: luat ky hieu rieng
    for p in re.split(r"[-/.]", t):
        if p and _VI_CH.search(p) and p.isalpha() and not is_syl(p.lower()):
            return True
    return False


def _lens_lost_mark(a, b):
    """V168-NEXT-1 (e): chu Lens b (2-4 ky tu, toan ASCII, co chu cai thuong) vs chu may a cung do dai, cung ky tu dau;
    tai it nhat 1 vi tri may co chu cai NGOAI ASCII (dau tieng Viet / Hy Lap) con Lens co chu ASCII -> True (chi to vang)."""
    a = (a or "").strip(_XC_EDGE)
    b = (b or "").strip(_XC_EDGE)
    if not (2 <= len(b) <= 4) or len(a) != len(b) or a[0] != b[0] or not b.isascii() or not b.isalpha():
        return False
    if not re.search(r"[a-z]", b):
        return False
    return any((not ca.isascii()) and ca.isalpha() and cb.isascii() for ca, cb in zip(a, b))


def merge_pure(res, lines, page_size=None, picture=False):
    """CHE DO CHI LENS / TU DONG (khi Lens doc duoc): thay chu moi dong bang DUNG chu Lens (sua TAI CHO). Tra stats.

    - Moi chu Lens xuat hien DUNG 1 lan trong ket qua (khong bo chu nao: chu khong gan duoc vao dong Tesseract
      -> vao dong chong len nhieu nhat, khong co -> dong moi 'chi Lens doc'), theo dung thu tu dong Lens.
    - Khoi Tesseract ma Lens khong doc chu nao: KHONG lay chu may. Trong giong chu that -> vung 'giu anh goc + to
      vang' (failed_regions, ly do lens_missed) - khong mat lang le; rac / net ve -> bo. Anh (picture=True): bo.
    - Vang (chi danh dau, khong doi chu): cho Lens va may doc khac nhau ve so / lieu / Hy Lap / so mu / cum qua dai;
      may thay chu co so ma Lens khong co (chu Lens ke ben vang); Lens co so ma may khong thay.
    """
    from .layout import blocks_to_text, filter_header_footer
    from .ocr_engine import join_ocr_words

    blocks = res.get("blocks") or []
    params, npairs, resid = affine_fit(lines, blocks)
    for ln in lines:
        ln["box"] = _apply(ln["box"], params)
        for w in ln["words"]:
            w["box"] = _apply(w["box"], params)
    if picture:  # V168-NEXT-3: danh dau tren dong Lens (truoc khi chia vao khoi) - chi to vang sau nay
        for ln in lines:
            for j in lens_line_suspects([w.get("text") for w in ln["words"]]):
                ln["words"][j]["lens_sym"] = True
    assign = _assign_lens_words(blocks, lines)
    n_lw = sum(len(ln["words"]) for ln in lines)
    n_as = sum(len(v) for v in assign.values())
    n_tw = sum(len(b.get("words") or []) for b in blocks)
    if n_tw >= 30 and n_lw >= 30 and n_as < 0.5 * n_lw:
        raise LensUnavailable("bad_reply", f"geometry {n_as}/{n_lw}")
    # agreement (Lens tra trang khac / anh lech): nhu B1
    n_eq = 0
    for bi, v in assign.items():
        tt = [_key(w.get("text") or "") for w in (blocks[bi].get("words") or [])]
        lt = [_key(lines[li]["words"][wi]["text"]) for li, wi in v]
        n_eq += sum(i2 - i1 for op, i1, i2, _a, _b in difflib.SequenceMatcher(None, tt, lt, autojunk=False).get_opcodes()
                    if op == "equal")
    if n_tw >= 30 and n_eq < 0.3 * n_tw:
        raise LensUnavailable("bad_reply", f"agree {n_eq}/{n_tw}")
    # chu Lens chua gan: vao block chong len nhieu nhat (>= 30% dien tich chu) - khong bao gio bo
    used = {p for v in assign.values() for p in v}
    loose = []
    for li, ln in enumerate(lines):
        for wi, w in enumerate(ln["words"]):
            if (li, wi) in used:
                continue
            ar = max(1.0, _area(w["box"]))
            best, bo = None, 0.0
            for bi, b in enumerate(blocks):
                bb = b.get("bbox")
                if bb and bi in assign:
                    o = _ov(w["box"], bb) / ar
                    if o > bo:
                        best, bo = bi, o
            if best is not None and bo >= 0.3:
                assign[best].append((li, wi))
            else:
                loose.append((li, wi))
    st = {"pairs": npairs, "resid_px": resid, "pure": True, "lens_words": n_lw, "assigned": n_as,
          "agree": n_eq, "flagged": 0, "flags": {}, "lens_only_lines": 0, "lens_missed_kept": 0,
          "tess_junk_dropped": 0, "replaced": 0, "kept_app": 0, "app_only": 0, "lens_added": 0, "changes": []}
    flagged = []

    def _flag(w, other, tag):
        _flag_word(w, other, tag)
        st["flagged"] += 1
        st["flags"][tag] = st["flags"].get(tag, 0) + 1
        if w["text"] not in flagged:
            flagged.append(w["text"])

    out_blocks = []
    failed = list(res.get("failed_regions") or [])
    for bi, b in enumerate(blocks):
        ws = b.get("words") or []
        lw = sorted(assign.get(bi, []), key=lambda p: (lines[p[0]]["box"][1], p[0], lines[p[0]]["words"][p[1]]["box"][0]))
        if not lw:
            if not ws:
                continue
            if picture:
                # PICLENS-2: anh - dong may thay ro la chu THAT ma Lens khong doc chu nao -> KHONG bo im lang (chu goc
                # trong anh se o lai khong vang). Giu NGUYEN net chu goc (khong dich chu may: che do nay chu = Lens)
                # + TO VANG kieu but da quang (picture_text: keep_orig). Net ve / rac -> bo nhu truoc.
                _rl = b.get("_real")
                if _rl is None:
                    _rl = _real_text_block(b)
                if _rl:
                    nb = {k: v for k, v in b.items() if k not in _PURE_DOUBT_KEYS}
                    nb["keep_orig"] = True
                    nb["lens_missed"] = True
                    out_blocks.append(nb)
                    st["lens_missed_kept"] += 1
                else:
                    st["tess_junk_dropped"] += 1
                continue
            bb = b.get("bbox")
            if bb and any(bb[0] <= (w["box"][0] + w["box"][2]) / 2 <= bb[2] and bb[1] <= (w["box"][1] + w["box"][3]) / 2 <= bb[3]
                          for ln in lines for w in ln["words"]):
                st["tess_junk_dropped"] += 1  # Lens CO doc cho nay (chu da vao dong khac) -> khong lap
                continue
            if _real_text_block(b) and bb:
                failed.append({"bbox": tuple(b["bbox"]), "column": b.get("column"), "reason": "lens_missed"})
                st["lens_missed_kept"] += 1
            else:
                st["tess_junk_dropped"] += 1
            continue
        nws = []
        for li, wi in lw:
            lwd = lines[li]["words"][wi]
            nws.append({"text": lwd["text"], "conf": LENS_WORD_CONF, "box": tuple(round(v, 1) for v in lwd["box"]),
                        "engine": "lens"})
            if lwd.get("lens_sym"):
                nws[-1]["lens_sym"] = True
        tt = [str(w.get("text") or "") for w in ws]
        lt = [w["text"] for w in nws]
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [_key(x) for x in tt], [_key(x) for x in lt],
                                                          autojunk=False).get_opcodes():
            if op == "equal":
                continue
            st["replaced" if op == "replace" else ("lens_added" if op == "insert" else "app_only")] += max(i2 - i1, j2 - j1)
            if op == "replace":
                g = _guard(tt[i1:i2], lt[j1:j2], tt[i1 - 1] if i1 > 0 else "")
                if g == "number" and _xcell_reorder(tt, lt, i1, i2, j1, j2):
                    # 1.6.8.2 A6 (PC laneA d_old2 G2 p3 that: khoi Tesseract trai 2 O BANG - may doc ca ke doc '|' - nen
                    # chu Lens o nay bi ghep voi chu so o ben ('tiêm' vs '| Ceftriaxon: 2g/lần,') -> vang 'number' oan
                    # 5 tu / 9 dong o): chi la LECH THU TU qua ke o - MOI chu so 2 ben deu co mat ben kia -> khong vang.
                    st["xcell_reorder"] = st.get("xcell_reorder", 0) + 1
                    continue
                if g in _PURE_FLAG_GUARDS:
                    for w in nws[j1:j2]:
                        if _ALNUM.search(w["text"]):
                            _flag(w, " ".join(tt[i1:i2]), "lens_vs_app_" + g)
                else:
                    # PICLENS-2 (do tren 14 trang GLENS, piclens2/variants.py: bat them 5/9 chu sai chua vang, vang
                    # 167 -> 187): may doc KHAC chu Lens (khong tinh dau cau o 2 dau) VA may kha chac (conf >= 60) hoac
                    # may thay ky hieu / chu Hy Lap ma chu Lens khong co ('Ca++' -> Lens 'Cat') -> chu Lens TO VANG.
                    # CHI danh dau - chu giu DUNG chu Lens.
                    for k in range(min(i2 - i1, j2 - j1)):
                        tw, w = ws[i1 + k], nws[j1 + k]
                        a_, b_ = str(tw.get("text") or ""), str(w["text"])
                        if not _ALNUM.search(b_) or _key(a_).strip(_XC_EDGE) == _key(b_).strip(_XC_EDGE):
                            continue
                        try:
                            c_ = float(tw.get("conf"))
                        except (TypeError, ValueError):
                            c_ = -1.0
                        if c_ >= XC_FLAG_CONF or any((ch in _XC_SYM or _GREEK.match(ch)) and ch not in b_ for ch in a_):
                            _flag(w, a_, "lens_vs_app_word")
                        elif _lens_lost_mark(a_, b_):
                            # V168-NEXT-1 (e): G5_p02 'tế bào Bα' -> Lens 'Ba' (conf 95), may 'Bơ' (conf 31 < 60) -> truoc
                            # day khong vang. Tu NGAN cua Lens toan ASCII, may doc cung do dai + cung chu dau nhung co chu
                            # co DAU / Hy Lap o cho Lens co chu ASCII -> Lens co the da bo dau / doc Hy Lap thanh Latin ->
                            # CHI TO VANG (chu giu DUNG chu Lens).
                            _flag(w, a_, "lens_vs_app_mark")
            elif op == "delete":
                gone = " ".join(tt[i1:i2])
                if _DIGIT.search(gone) or _GREEK.search(gone) or _SUPSUB.search(gone):
                    k = j1 - 1 if j1 > 0 else j1
                    if 0 <= k < len(nws):
                        _flag(nws[k], gone, "lens_gap_num")
            elif op == "insert":
                for w in nws[j1:j2]:
                    if _DIGIT.search(w["text"]):
                        _flag(w, "(may khong thay)", "lens_extra_num")
        nb = {k: v for k, v in b.items() if k not in _PURE_DOUBT_KEYS}
        nb["words"] = nws
        nb["text"] = join_ocr_words([w["text"] for w in nws])
        nb["conf"] = LENS_WORD_CONF
        nb["engine"] = "lens"
        nb["lens_seen"] = True
        out_blocks.append(nb)
    # dong / doan chi Lens doc (khong chong khoi nao): them dung toa do, KHONG vang (Lens la bo doc)
    new_blocks = []
    run, run_li = [], None
    for li, wi in sorted(loose, key=lambda p: (p[0], lines[p[0]]["words"][p[1]]["box"][0])):
        if run and li != run_li:
            new_blocks.append(run)
            run = []
        run.append(lines[li]["words"][wi])
        run_li = li
    if run:
        new_blocks.append(run)
    nbs = []
    for run in new_blocks:
        if not any(str(x["text"]).strip() for x in run):
            continue  # (dau / mui ten Lens doc rieng 1 dong van giu: vd '↓' = giam - chu Lens khong bi app bo)
        box = (min(x["box"][0] for x in run), min(x["box"][1] for x in run),
               max(x["box"][2] for x in run), max(x["box"][3] for x in run))
        nbs.append({"text": " ".join(x["text"] for x in run), "bbox": tuple(round(v) for v in box),
                    "conf": LENS_WORD_CONF, "engine": "lens", "lens_only": True, "lens_seen": True,
                    "words": [dict({"text": x["text"], "conf": LENS_WORD_CONF, "engine": "lens",
                                    "box": tuple(round(v, 1) for v in x["box"])}, **({"lens_sym": True} if x.get("lens_sym") else {}))
                              for x in run]})
    if nbs and not picture:
        ph = (page_size or (0, 0))[1] or max([b["bbox"][3] for b in out_blocks if b.get("bbox")] + [1])
        nbs, _rm = filter_header_footer(nbs, ph, True)  # chi so trang thuan o mep (nhu duong Tesseract)
        st["page_numbers_dropped"] = len(_rm)
        _keep_page_numbers(res, _rm, prefer=True)  # FIX-PC1: Chi Lens -> so trang = chu LENS (khong mat khoi Word)
    # vung OCR hong cua may ma Lens da doc duoc chu -> khong con 'giu anh goc'
    if nbs or out_blocks:
        keep_f = []
        for r in failed:
            bb = r.get("bbox") if isinstance(r, dict) else r
            if not (isinstance(r, dict) and r.get("reason") == "lens_missed") and bb and any(
                    _ov(tuple(bb), x["bbox"]) > 0.3 * max(1.0, _area(x["bbox"])) for x in nbs):
                continue
            keep_f.append(r)
        failed = keep_f
    for nb in sorted(nbs, key=lambda b: (b["bbox"][1], b["bbox"][0])):
        cy = (nb["bbox"][1] + nb["bbox"][3]) / 2
        above = [k for k, b in enumerate(out_blocks) if b.get("bbox") and b["bbox"][3] <= cy
                 and b["bbox"][0] < nb["bbox"][2] and nb["bbox"][0] < b["bbox"][2]]
        idx = max(above, key=lambda k: out_blocks[k]["bbox"][3]) + 1 if above else 0
        out_blocks.insert(idx, nb)
        st["lens_only_lines"] += 1
    if picture:  # FIX-PC3 (D): chu Lens trong ANH co dau hieu ky hieu bi doc sai -> TO VANG (chu giu nguyen)
        for b in out_blocks:
            for w in b.get("words") or []:
                if w.get("engine") == "lens" and not w.get("flag_lens") and (lens_symbol_suspect(w.get("text")) or w.get("lens_sym")):
                    _flag(w, "(ky hieu?)", "lens_symbol")
                w.pop("lens_sym", None)
    # V168-NEXT-4 (LIVE-1 G2 p6 that: Lens "interíeron" (interferon), G2 p4 "íibrin" (fibrin) KHONG vang): chu chu cai
    # La-tinh mang DAU tieng Viet ma KHONG phai am tiet tieng Viet hop le (tieng Viet: moi chu co dau = 1 am tiet) ->
    # TO VANG (chi danh dau, chu giu dung nhu Lens). Bo qua chu IN HOA toan bo (viet tat 'ĐTB'), Hy Lap/ky hieu.
    # Do tren 14 trang scan (4.634 chu): bat 4 (íibrin x2, interíeron, KN.Avà), vang nham 1 (bêta).
    # + 'Cat' dung tran trong dong tieng Viet (Ca++ mat dau dien tich, G2 p6 "sự có mặt của Cat") -> vang.
    try:
        from .vi_syllable import is_syllable as _is_syl
    except Exception:  # noqa: BLE001
        _is_syl = None
    for b in out_blocks:
        _ws = b.get("words") or []
        _vil = any(_VI_CH.search(str(x.get("text") or "")) for x in _ws)
        for w in _ws:
            if w.get("engine") != "lens" or w.get("flag_lens"):
                continue
            if _lens_vi_nonsyllable(w.get("text"), _is_syl) or (_vil and str(w.get("text") or "").strip(".,;:()") == "Cat"):
                _flag(w, "(chu?)", "lens_vi_syllable")
                st["vi_syllable_flags"] = st.get("vi_syllable_flags", 0) + 1
    res["blocks"] = out_blocks
    res["text"] = blocks_to_text(out_blocks)
    # danh sach vang: CHI cac co cua che do nay (vang cu cua Tesseract la cua chu may - khong con trong trang)
    res["low_conf_words"] = list(flagged)
    res["low_sticky"] = list(flagged)
    if failed or res.get("failed_regions"):
        res["failed_regions"] = failed
    res["ocr_by"] = "lens"
    return st


def merge_standalone(res, raw, page_size):
    """FIXLIVE L3 (UNDERSTAND §17-L3): Quet nhanh che do Chi Lens - CHI Lens (khong doc may truoc): chu = DUNG chu Lens,
    thu tu = thu tu khoi / dong Lens tra ve (moi khoi Lens = 1 doan). Vang (chi danh dau): chu co dau tieng Viet khong
    phai am tiet hop le (nhu merge_pure). Tra stats cung khoa nhu merge_pure."""
    from .layout import blocks_to_text

    W, H = page_size
    st = {"pairs": 0, "resid_px": None, "pure": True, "standalone": True, "lens_words": 0, "assigned": 0, "agree": 0,
          "flagged": 0, "flags": {}, "lens_only_lines": 0, "lens_missed_kept": 0, "tess_junk_dropped": 0,
          "replaced": 0, "kept_app": 0, "app_only": 0, "lens_added": 0, "changes": []}
    try:
        from .vi_syllable import is_syllable as _is_syl
    except Exception:  # noqa: BLE001
        _is_syl = None
    flagged = []
    out_blocks, texts = [], []
    for blk in (raw or {}).get("detailed_blocks") or []:
        lines = parse_lines({"detailed_blocks": [blk]}, W, H)
        if not lines:
            continue
        ws = []
        for ln in lines:
            for w in ln["words"]:
                ws.append({"text": w["text"], "conf": LENS_WORD_CONF, "engine": "lens",
                           "box": tuple(round(v, 1) for v in w["box"])})
        _vil = any(_VI_CH.search(str(x["text"])) for x in ws)
        for w in ws:
            if _lens_vi_nonsyllable(w["text"], _is_syl) or (_vil and str(w["text"]).strip(".,;:()") == "Cat"):
                _flag_word(w, "(chu?)", "lens_vi_syllable")
                st["flagged"] += 1
                st["flags"]["lens_vi_syllable"] = st["flags"].get("lens_vi_syllable", 0) + 1
                if w["text"] not in flagged:
                    flagged.append(w["text"])
        st["lens_words"] += len(ws)
        box = (min(ln["box"][0] for ln in lines), min(ln["box"][1] for ln in lines),
               max(ln["box"][2] for ln in lines), max(ln["box"][3] for ln in lines))
        t = blocks_to_text([{"text": ln["text"]} for ln in lines])
        if not t.strip():
            continue
        texts.append(t)
        out_blocks.append({"text": "\n".join(ln["text"] for ln in lines), "bbox": tuple(round(v) for v in box),
                           "conf": LENS_WORD_CONF, "engine": "lens", "lens_only": True, "lens_seen": True, "words": ws})
        st["lens_only_lines"] += len(lines)
    res["blocks"] = out_blocks
    res["text"] = "\n\n".join(texts)
    res["low_conf_words"] = list(flagged)
    res["low_sticky"] = list(flagged)
    res["ocr_by"] = "lens"
    res["engine"] = "lens"
    res["avg_conf"] = LENS_WORD_CONF if out_blocks else 0.0
    return st


# ------------------------------------------------------------------ 1.6.8.3 R1/R2: CHI LENS dung bo cuc tu Lens
# User 2026-12-11 10:08 "chỉ len là mỗi len đọc thôi chứ" + 10:12 "đừng có gọi thử ... nữa, việc ai thì người đó làm":
# che do Chi Lens KHONG co luot Tesseract nao truoc Lens. Bo cuc = dong Lens (moi dong Lens = 1 khoi, nhu khoi Tesseract
# cu = 1 dong; lop sau tu gom dong thanh doan). Cot = phep DIEM ANH (ocr_engine._ocr_page_lens -> res['_lens_cols']).
# Vang: chi luat tren CHU LENS (vi_syllable / 'Cat' / ky hieu trong anh / dong xoay); Q90 (flag_standard) chay sau o
# ocr_engine nhu moi che do. Cho muc Lens bo sot: pha xuat _scan_leftover_ink (diem anh + Lens doc lai, khong may).
# NAM DIEM CHUA CHUNG MINH (do o cong PC qua res['lens_layout'] + log OCR-LENS-LAYOUT): thu tu doc trang 2 cot
# (cols/cross_split), o bang (G2_p3: lines_in_table?), trang xoay (angle_dominant/rotated_lines), vang nham do mat na
# muc (pha xuat - dem unread/unread_lens), chu Ba Tu (script).
LENS_ROT_FLAG_DEG = 20.0  # dong Lens nghieng > 20 do (va < 160) -> ve chu ngang vao khung dung se lech -> TO VANG
LENS_COL_SPLIT_MIN_WORDS = 1


class LensModeChanged(Exception):
    """Chi Lens: user doi che do OCR (Tu dong / Chi may / Chi offline) trong luc CHO Lens -> ocr_engine doc lai trang
    theo che do MOI (duong cu). Khong phai loi."""


class LensPictureFailed(RuntimeError):
    """Chi Lens, chu trong ANH: Lens khong doc duoc anh (tra la / thieu thu vien / doc nen) -> lop tren (redraw ->
    'loi:LensPictureFailed') GIU anh goc + TO VANG + bao. Khong bao gio dung chu may."""


_LMSG = {
    "page_bad": "Chế độ OCR «Chỉ Lens»: Google Lens không đọc được trang này ({why}) - giữ nguyên ảnh gốc của trang và "
                "TÔ VÀNG để bạn đối chiếu (không dùng bộ đọc trong máy)",
    "page_pending": "Chế độ OCR «Chỉ Lens»: Google Lens tạm không dùng được ({why}) - trang này giữ nguyên ảnh gốc và TÔ "
                    "VÀNG; khi Google Lens dùng lại được, hãy dịch lại trang này",
    "quick_bad": "Lens không đọc được ảnh này ({why}) - giữ nguyên ảnh, không dùng bộ đọc trong máy",
    "page_backup": "Mất mạng quá lâu: trang này tạm đọc bằng bộ đọc dự phòng trong máy (1 lượt) - TÔ VÀNG toàn bộ {n} "
                   "chữ, cần soát; khi có mạng Google Lens sẽ đọc lại",
    "rotated": "{n} dòng chữ trên trang nằm nghiêng/xoay - giữ chữ Google Lens đọc nhưng TÔ VÀNG để bạn kiểm tra vị trí",
}


def _lmsg(key, **kw):
    try:
        return _LMSG[key].format(**kw)
    except Exception:  # noqa: BLE001
        return _LMSG.get(key, key)


def _line_angle(ln_raw):
    """Goc (do) cua 1 dong Lens = trung vi angle_deg cua cac chu (Lens tra angle_deg o moi geometry)."""
    angs = []
    for w in ln_raw.get("words") or []:
        g = w.get("geometry") or {}
        try:
            if g and str(w.get("text") or "").strip():
                angs.append(float(g.get("angle_deg") or 0.0))
        except (TypeError, ValueError):
            continue
    if not angs:
        g = ln_raw.get("geometry") or {}
        try:
            return float(g.get("angle_deg") or 0.0)
        except (TypeError, ValueError):
            return 0.0
    angs.sort()
    return angs[len(angs) // 2]


def _col_index(x, cols):
    for k, (a, b) in enumerate(cols):
        if a <= x < b:
            return k
    # trong ranh: cot gan nhat
    return min(range(len(cols)), key=lambda k: min(abs(x - cols[k][0]), abs(x - cols[k][1])))


def split_cross_gutter(line, cols):
    """Dong Lens vat qua RANH COT (chu co tam o 2 cot khac nhau) -> tach thanh cac doan theo cot (tam chu). Tra list
    dong (moi dong: text/box/words/column). 1 cot / khong vat -> [line] (gan column)."""
    ws = line["words"]
    if len(cols) <= 1 or not ws:
        line["column"] = 0
        return [line]
    parts = []
    for w in ws:
        ci = _col_index((w["box"][0] + w["box"][2]) / 2.0, cols)
        if parts and parts[-1][0] == ci:
            parts[-1][1].append(w)
        else:
            parts.append((ci, [w]))
    if len(parts) == 1:
        line["column"] = parts[0][0]
        return [line]
    out = []
    for ci, pw in parts:
        box = (min(w["box"][0] for w in pw), min(w["box"][1] for w in pw),
               max(w["box"][2] for w in pw), max(w["box"][3] for w in pw))
        out.append(dict(line, text=" ".join(w["text"] for w in pw), box=box, words=pw, column=ci, cross_split=True))
    return out


def merge_layout(res, raw, page_size, picture=False):
    """1.6.8.3 R1/R2 - Chi Lens: bo cuc + chu CHI tu Lens (khong khoi Tesseract). Sua res TAI CHO, tra stats (cung khoa
    nhu merge_pure de bao cao / log cu dung duoc). res['_lens_cols'] = cot diem anh (toa do anh, co the thieu)."""
    from .layout import blocks_to_text, filter_header_footer, sort_reading_order
    from .ocr_engine import join_ocr_words

    W, H = page_size
    st = {"pairs": 0, "resid_px": None, "pure": True, "layout": True, "lens_words": 0, "assigned": 0, "agree": 0,
          "flagged": 0, "flags": {}, "lens_only_lines": 0, "lens_missed_kept": 0, "tess_junk_dropped": 0,
          "replaced": 0, "kept_app": 0, "app_only": 0, "lens_added": 0, "changes": [], "cross_split": 0,
          "rotated_lines": 0, "paragraphs": 0}
    cols = [tuple(c) for c in (res.get("_lens_cols") or []) if c and c[1] > c[0]] or [(0, W)]
    if picture:
        cols = [(0, W)]
    try:
        from .vi_syllable import is_syllable as _is_syl
    except Exception:  # noqa: BLE001
        _is_syl = None
    flagged = []

    def _flag(w, other, tag):
        _flag_word(w, other, tag)
        st["flagged"] += 1
        st["flags"][tag] = st["flags"].get(tag, 0) + 1
        if w["text"] not in flagged:
            flagged.append(w["text"])

    lines, angles = [], []
    for bi, blk in enumerate((raw or {}).get("detailed_blocks") or []):
        n_in = 0
        for ln_raw in blk.get("lines") or []:
            pl = parse_lines({"detailed_blocks": [{"lines": [ln_raw]}]}, W, H)
            if not pl:
                continue
            ln = pl[0]
            ang = _line_angle(ln_raw)
            ln["angle"] = ang
            ln["para"] = bi
            angles.append(ang)
            lines.extend(split_cross_gutter(ln, cols))
            n_in += 1
        if n_in:
            st["paragraphs"] += 1
    st["cross_split"] = sum(1 for ln in lines if ln.get("cross_split"))
    if picture:
        for ln in lines:
            for j in lens_line_suspects([w.get("text") for w in ln["words"]]):
                ln["words"][j]["lens_sym"] = True
    blocks = []
    for ln in lines:
        ws = []
        for w in ln["words"]:
            d = {"text": w["text"], "conf": LENS_WORD_CONF, "engine": "lens", "box": tuple(round(v, 1) for v in w["box"])}
            if w.get("lens_sym"):
                d["lens_sym"] = True
            ws.append(d)
        if not any(str(x["text"]).strip() for x in ws):
            continue
        st["lens_words"] += len(ws)
        b = {"text": join_ocr_words([x["text"] for x in ws]), "bbox": tuple(round(v) for v in ln["box"]),
             "conf": LENS_WORD_CONF, "engine": "lens", "lens_only": True, "lens_seen": True, "words": ws,
             "column": int(ln.get("column", 0)), "lens_para": int(ln.get("para", 0)),
             "lens_angle": round(float(ln.get("angle", 0.0)), 1)}
        if ln.get("cross_split"):
            b["lens_cross_split"] = True
        a = abs(float(ln.get("angle", 0.0))) % 180.0
        if LENS_ROT_FLAG_DEG < a < 180.0 - LENS_ROT_FLAG_DEG:
            b["lens_rotated"] = True
            st["rotated_lines"] += 1
        blocks.append(b)
    removed = []
    if not picture and blocks:
        blocks = sort_reading_order(blocks, cols, page_w=W, page_h=H)
        blocks, removed = filter_header_footer(blocks, H, True)
        _keep_page_numbers(res, removed, prefer=True)
        st["page_numbers_dropped"] = len(removed)
    elif picture:
        blocks.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    _vi = False
    for b in blocks:
        _ws = b["words"]
        _vil = any(_VI_CH.search(str(x.get("text") or "")) for x in _ws)
        _vi = _vi or _vil
        for w in _ws:
            if picture and (lens_symbol_suspect(w.get("text")) or w.get("lens_sym")):
                _flag(w, "(ky hieu?)", "lens_symbol")
            elif _lens_vi_nonsyllable(w.get("text"), _is_syl) or (_vil and str(w.get("text") or "").strip(".,;:()") == "Cat"):
                _flag(w, "(chu?)", "lens_vi_syllable")
            elif b.get("lens_rotated") and _ALNUM.search(str(w.get("text") or "")):
                _flag(w, "(dong xoay)", "lens_rotated")
            w.pop("lens_sym", None)
    st["lens_only_lines"] = len(blocks)
    res["blocks"] = blocks
    res["text"] = blocks_to_text(blocks)
    res["low_conf_words"] = list(flagged)
    res["low_sticky"] = list(flagged)
    res["ocr_by"] = "lens"
    res["engine"] = "lens"
    res["engines_used"] = ["lens"]
    res["avg_conf"] = LENS_WORD_CONF if blocks else 0.0
    res["columns"] = len(cols)
    srt = sorted(angles)
    dom = srt[len(srt) // 2] if srt else 0.0
    res["lens_layout"] = {"cols": [list(c) for c in cols], "lines": len(blocks), "paragraphs": st["paragraphs"],
                          "cross_split": st["cross_split"], "angle_dominant": round(dom, 1),
                          "rotated_lines": st["rotated_lines"], "page_numbers": len(removed),
                          "script": str(res.get("_lens_script") or ""), "picture": bool(picture)}
    if st["rotated_lines"] and not picture:
        res.setdefault("warnings", []).append(_lmsg("rotated", n=st["rotated_lines"]))
    try:
        from .error_codes import log_event

        log_event("INFO", "OCR-LENS-LAYOUT", f"Chi Lens - bo cuc tu Lens: {len(blocks)} dong, {st['paragraphs']} doan, "
                  f"{len(cols)} cot, {st['cross_split']} dong tach qua ranh cot, goc {dom:.1f} do, "
                  f"{st['rotated_lines']} dong xoay, {st['flagged']} vang", dict(res["lens_layout"]))
    except Exception:  # noqa: BLE001
        pass
    return st


def lens_keep_page(res, why, page_size, pending=False, picture=False):
    """1.6.8.3 R2 - Chi Lens ma Lens KHONG doc duoc trang (tra la / trong / thieu thu vien / doc nen khong cho):
    GIU NGUYEN anh goc ca trang (failed_regions toan trang -> pha xuat giu anh + TO VANG 'kept' + trang chua 100%).
    KHONG chu may, KHONG thu lai cung dau vao."""
    W, H = page_size
    res["blocks"], res["text"] = [], ""
    res["low_conf_words"], res["low_sticky"] = [], []
    res["failed_regions"] = [{"bbox": [0, 0, int(W), int(H)], "column": None, "reason": "lens_" + str(why)}]
    res["lens"] = {"used": False, "why": why, "mode": "lens_only", "kept_page": True}
    res["ocr_by"] = "lens"
    res["engine"] = "lens"
    res["avg_conf"] = 0.0
    if pending:
        res["lens_pending"] = why
    if not picture:
        res.setdefault("warnings", []).append(_lmsg("page_pending" if pending else "page_bad", why=_why_text(why)))
    try:
        from .error_codes import log_event

        log_event("WARNING", "E-OCR-LENS", f"Chi Lens: Lens khong doc duoc trang ({why}) - giu anh goc ca trang + vang",
                  {"why": why, "pending": bool(pending)})
    except Exception:  # noqa: BLE001
        pass
    return res


def quick_page(img, src_lang, settings, machine_read, fetcher=None):
    """FIXLIVE L3: Quet nhanh o che do Chi Lens -> gui Lens NGAY (khong doc may truoc ~2-3 phut). Lens khong dung duoc
    -> CHO + bao nhu apply_lens (the cho / o chu / thanh trang thai); bam Dung -> LensWaitStopped. Lens khong doc duoc
    (tra la 2 lan / thieu thu vien) -> bo doc may machine_read(settings_khong_Lens) + TO VANG CA O + bao (nhu trang scan).
    User doi che do trong luc cho / chu khong La-tinh -> bo doc may (khong vang) + bao nhu apply_lens."""
    res = {"blocks": [], "text": "", "low_conf_words": [], "low_sticky": [], "failed_regions": [], "warnings": [],
           "_lens_standalone": True, "engine": "lens", "avg_conf": 0.0}
    if config.ocr_reader_of(settings) == "lens_only" and not lens_allowed(settings)[0]:
        # AUDIT 1.6.8.4: Chi Lens ma Lens khong duoc phep (cai dat khong doc
        # duoc / che do dich offline...) -> giu anh + bao, TUYET DOI khong roi
        # xuong Tesseract (truoc day roi qua apply_lens -> machine_read).
        res.pop("_lens_standalone", None)
        res["warnings"] = [_lmsg("quick_bad", why=_why_text(lens_allowed(settings)[1] or "error"))]
        res["lens"] = {"used": False, "kept_page": True, "why": lens_allowed(settings)[1]}
        return res
    if config.ocr_reader_of(settings) == "lens_only" and lens_allowed(settings)[0]:
        # 1.6.8.3 R4 (user 10:12 "việc ai thì người đó làm"): Chi Lens -> KHONG bo doc may du phong. Lens khong doc duoc
        # -> bao "Lens không đọc được ảnh này", giu anh, khong chu. Doi che do trong luc cho -> doc theo che do moi.
        res["_lens_pure"] = True
        try:
            out = apply_lens(img, res, src_lang, settings, fetcher=fetcher)
        except LensModeChanged:
            out = None
        if out is not None:
            out.pop("_lens_standalone", None)
            out.pop("_lens_pure", None)
            if (out.get("lens") or {}).get("kept_page"):
                why = (out.get("lens") or {}).get("why") or "error"
                out["failed_regions"] = []
                out["warnings"] = [_lmsg("quick_bad", why=_why_text(why))]
            return out
        res.pop("_lens_pure", None)
        o2 = dict(settings or {})
        if config.ocr_reader_of(settings) == "machine" or not lens_allowed(settings)[0]:
            o2["ocr_lens"] = False
        return machine_read(o2)
    out = apply_lens(img, res, src_lang, settings, fetcher=fetcher)
    out.pop("_lens_standalone", None)
    if out.get("ocr_by") == "lens":
        return out
    o2 = dict(settings or {})
    o2["ocr_lens"] = False  # khong gui Lens lan 2 tu bo doc may
    r = machine_read(o2)
    r["lens"] = out.get("lens") or {"used": False}
    r["ocr_by"] = "machine"
    if "lens_failed_yellow" in out:
        n = _yellow_all(r, "lens_failed")
        r["lens_failed_yellow"] = n
        why = (out.get("lens") or {}).get("why") or "error"
        r.setdefault("warnings", []).append(_wmsg("ocr_lens_only_bad", why=_why_text(why), n=n))
    else:
        r.setdefault("warnings", []).extend(w for w in (out.get("warnings") or []) if w not in (r.get("warnings") or []))
        if out.get("lens_pending"):
            r["lens_pending"] = out["lens_pending"]
    return r


def lens_words_of(raw, W=1000, H=1000):
    """Day chu Lens tho (sau ghep separator) - de kiem 'chu cuoi == chu Lens' (test / do)."""
    return [w["text"] for ln in parse_lines(raw, W, H) for w in ln["words"]]


# ------------------------------------------------------------------ diem vao
def _rot_from_prep(res):
    for s in (res.get("prep") or {}).get("steps") or []:
        m = re.search(r"Da xoay trang (-?\d+) do", str(s))
        if m:
            return int(m.group(1))
    return 0


from .online_policy import OnlineWaitStopped as _OnlineWaitStopped  # noqa: E402


class LensWaitStopped(_OnlineWaitStopped):
    """Che do Chi Lens: user bam Dung trong luc CHO Google Lens -> dung dot (trang dang cho CHUA doc, khong ghi gi);
    GUI xu ly nhu tam dung + "Tiếp tục dịch" (nhu cho Google Dich)."""


# Hook cua GUI (luong nen goi): should_stop() -> True khi user bam Dung; on_wait(info) moi lan bat dau / doi lich
# cho; on_ok(info) khi het cho (Lens doc lai duoc / user doi che do). retry_now() = nut "Tiếp tục" cua the cho.
WAIT_HOOKS = {"should_stop": None, "on_wait": None, "on_ok": None}
_RETRY_NOW = threading.Event()
def blocked_gap_s(streak):
    """AUDIT 1.6.8.4: Lens bi chan -> cho gian dan 10/30/60/120 phut."""
    return (600.0, 1800.0, 3600.0, 7200.0)[min(max(int(streak), 1) - 1, 3)]


WAIT_GAP_S = {"network": 60.0, "timeout": 60.0, "blocked": 600.0, "missing": 300.0, "error": 120.0,
              "bad_reply": 30.0, "empty": 30.0}
# V168-NEXT-6: ly do KHONG tu het (thieu thu vien Lens trong ban cai) -> khong thu lai dinh ky vo ich; bao NGAY bang the
# cho (3 che do + Tiep tuc) va CHI thu lai khi nguoi dung bam Tiep tuc / doi che do. Khong co GUI (chay nen) -> khong
# cho mai: doc may + TO VANG CA TRANG + bao (nhu Lens tra la 2 lan).
PERMANENT_WHY = ("missing",)
PERMANENT_WAIT_S = 7 * 24 * 3600.0
BAD_REPLY_TRIES = 2  # trang Lens tra du lieu la / trong 2 lan -> doc may + TO VANG CA TRANG + bao (khong cho mai)
WAIT_TICK_S = 1.0
_WAIT_STATE = {"waiting": False, "since": 0.0, "why": "", "retry_at": 0.0}


def set_wait_hooks(should_stop=None, on_wait=None, on_ok=None):
    WAIT_HOOKS.update(should_stop=should_stop, on_wait=on_wait, on_ok=on_ok)


def retry_now():
    _RETRY_NOW.set()




def _hook(name, *a):
    fn = WAIT_HOOKS.get(name)
    if callable(fn):
        try:
            return fn(*a)
        except Exception:  # noqa: BLE001 - GUI loi khong bao gio lam hong trang
            return None
    return None


def _try_once(img, res, src, lang, settings, fetcher, picture, key):
    """1 lan gui Lens (nhip MIN_GAP_S, tam ngung sau FAIL_STREAK_MAX loi). -> (True, res) | (False, why)."""
    t_now = _now()
    with _LOCK:
        if _STATE["paused_until"] > t_now:
            return False, "paused"
        wait = _STATE["last"] + min_gap_s() - t_now
    if wait > 0:
        time.sleep(wait)
        try:  # S10
            from . import stage_timing as _st
            _st.add("pace_wait", wait)
        except Exception:
            pass
    t0 = _now()
    ok, why = lens_allowed(settings)  # kiem lai NGAY truoc khi gui (doi sang (3) / Chi may -> khong gui)
    if not ok:
        return False, "not_allowed:" + why
    try:
        with _LOCK:
            _STATE["last"] = _now()
            _STATE["sent"] += 1
        if fetcher is None:
            # 1.6.8.4 huong 3: dem luot Lens that vao so luong goi (quota
            # rieng nhung chung uy tin IP) cho log tu hoc nguong khi chan.
            try:
                from . import volume_budget as _vb

                _vb.record_request(0, kind="lens")
            except Exception:  # noqa: BLE001
                pass
        from . import stage_timing as _st
        with _st.stage("lens"):
            # 1.6.9.3: duong fetcher (kiem thu/ben ngoai) cung nhan anh
            # da thu nho nhu duong that; _finish van dung kich thuoc goc.
            if fetcher is not None:
                from .core1693 import prepare_lens_image as _prep1693

                _send_img, _plan1693 = _prep1693(src)
                res["_lens_image_plan"] = _plan1693
                raw = fetcher(_send_img, lang)
            else:
                raw = fetch(src, lang)
        if not isinstance(raw, dict):
            raise LensUnavailable("bad_reply", type(raw).__name__)
        if not picture and not res.get("_lens_layout") and not parse_lines(raw, src.size[0], src.size[1]) and (
                res.get("text") or "").strip():
            raise LensUnavailable("empty", "Lens tra ve trang trong")
        backup = copy.deepcopy({k: res.get(k) for k in ("blocks", "text", "low_conf_words", "low_sticky", "failed_regions")})
        try:
            out = _finish(res, raw, src, t0, cached=False, picture=picture)
        except Exception as e2:  # noqa: BLE001
            res.update(backup)
            raise LensUnavailable(getattr(e2, "why", None) or "bad_reply", f"merge: {e2}") from e2
        if key is not None:
            with _LOCK:
                if len(_CACHE) >= _CACHE_MAX:
                    _CACHE.pop(next(iter(_CACHE)))
                _CACHE[key] = raw
            _disk_cache_put(key, raw)  # lane A 15/12: ben qua dong/mo app
        with _LOCK:
            _STATE["fails"] = 0
            _STATE["blocked_streak"] = 0
        return True, out
    except Exception as e:  # noqa: BLE001
        w = getattr(e, "why", None) or "error"
        with _LOCK:
            # mat mang / thieu thu vien: yeu cau khong toi duoc Google -> khong tinh vao chuoi loi tam ngung
            # (che do Chi Lens thu lai moi 60 s de doc tiep NGAY khi co mang)
            _STATE["fails"] += 0 if w in ("network", "missing") else 1
            if _STATE["fails"] >= FAIL_STREAK_MAX:
                _STATE["paused_until"] = _now() + PAUSE_S
                _STATE["fails"] = 0
        try:
            from .error_codes import log_event

            log_event("WARNING", "E-OCR-LENS", f"Google Lens khong dung duoc ({w}): {e}"[:300], {"why": w})
        except Exception:  # noqa: BLE001
            pass
        return False, w if w in _WHY_VI else "error"


REREAD_MAX_PER_PAGE = 8  # L-A: toi da so vung sot / trang duoc gui Lens doc lai


def reread_region(img, box, src_lang, settings):
    """V168-NEXT-8b L-A (parent 17:41): vung MUC CON SOT tren trang scan (Lens bo sot, vd '8.' / '-1,2') -> cat vung
    + le (>= 8 px, 0.8 x chieu cao), gui Lens THEM 1 lan (van la Lens thuan, khong bo doc may). Chi giu chu Lens doc
    co TAM nam TRONG vung sot (+2 px) -> tra chuoi | None. Lop goi GIU NGUYEN net chu goc + TO VANG (chi them chu Lens
    doc lai vao ghi chu) - khong bao gio doi/xoa gi tren trang. Moi loi / khong cho phep / dang tam ngung -> None."""
    try:
        ok, _w = lens_allowed(settings)
        if not ok:
            return None
        x0, y0, x1, y1 = (float(v) for v in box)
        h = max(1.0, y1 - y0)
        m = max(8.0, 0.8 * h)
        W, H = img.size
        cx0, cy0 = int(max(0, x0 - m)), int(max(0, y0 - m))
        cx1, cy1 = int(min(W, x1 + m)), int(min(H, y1 + m))
        if cx1 - cx0 < 8 or cy1 - cy0 < 8:
            return None
        t_now = _now()
        with _LOCK:
            if _STATE["paused_until"] > t_now:
                return None
            wait = _STATE["last"] + min_gap_s() - t_now
        if wait > 0:
            time.sleep(wait)
        with _LOCK:
            _STATE["last"] = _now()
            _STATE["sent"] += 1
        # NB-3 (dem 14/12): luot Lens that nay cung ghi so luong goi nhu
        # _try_once - truoc day doc lai vung sot khong vao so (log tu hoc
        # nguong thieu luot, dem Lens trong ngay thieu).
        try:
            from . import volume_budget as _vb

            _vb.record_request(0, kind="lens")
        except Exception:  # noqa: BLE001
            pass
        crop = img.crop((cx0, cy0, cx1, cy1))
        raw = fetch(crop, src_lang)
        if not isinstance(raw, dict):
            return None
        keep = []
        for ln in parse_lines(raw, crop.size[0], crop.size[1]):
            for w in ln.get("words") or []:
                b = w.get("box")
                if not b:
                    continue
                a0, b0, a1, b1 = cx0 + b[0], cy0 + b[1], cx0 + b[2], cy0 + b[3]
                mx, my = (a0 + a1) / 2.0, (b0 + b1) / 2.0
                iw = min(a1, x1 + 2) - max(a0, x0 - 2)
                ih = min(b1, y1 + 2) - max(b0, y0 - 2)
                part = (iw * ih) / max(1e-6, (a1 - a0) * (b1 - b0)) if iw > 0 and ih > 0 else 0.0
                # chu Lens doc THUOC vung sot: tam trong vung, hoac >= 50 % hop chu nam trong vung ('-1,2' cho ',2')
                if (x0 - 2 <= mx <= x1 + 2 and y0 - 2 <= my <= y1 + 2) or part >= 0.5:
                    keep.append(str(w.get("text") or "").strip())
        t = " ".join(k for k in keep if k)
        return t or None
    except Exception as e:  # noqa: BLE001 - lop phu: loi -> giu 'khong doc duoc' nhu cu
        w = getattr(e, "why", None)
        if w == "blocked":
            # NB-3: bi chan o duong doc lai cung cho GIAN DAN nhu duong
            # chinh (AUD-6), khong thu lai deu 20 phut mai.
            with _LOCK:
                _STATE["blocked_streak"] = int(_STATE.get("blocked_streak") or 0) + 1
                _STATE["paused_until"] = _now() + blocked_gap_s(_STATE["blocked_streak"])
        try:
            from .error_codes import log_event

            log_event("WARNING", "E-OCR-LENS", f"Lens doc lai vung sot loi ({w or type(e).__name__}): {e}"[:300])
        except Exception:  # noqa: BLE001
            pass
        return None


def _machine(res, why, mode, picture, warn_key=None, **kw):
    from .warn_i18n import wmsg

    res["lens"] = {"used": False, "why": why, "mode": mode}
    res["ocr_by"] = "machine"
    if warn_key:
        res.setdefault("warnings", []).append(wmsg(warn_key, **kw))
    return res


def _yellow_all(res, tag):
    """Che do Chi Lens ma Lens KHONG doc duoc trang nay (tra du lieu la): chu may giu nhung TO VANG CA TRANG."""
    low = list(res.get("low_conf_words") or [])
    sticky = list(res.get("low_sticky") or [])
    n = 0
    for b in res.get("blocks") or []:
        for w in b.get("words") or []:
            t = str(w.get("text") or "")
            if _ALNUM.search(t):
                _flag_word(w, "(Google Lens khong doc duoc trang)", tag)
                n += 1
                if t not in low:
                    low.append(t)
                if t not in sticky:
                    sticky.append(t)
    res["low_conf_words"], res["low_sticky"] = low, sticky
    return n


def _clock(ts):
    try:
        return time.strftime("%H:%M", time.localtime(ts))
    except Exception:  # noqa: BLE001
        return "?"


def apply_lens(img, res, src_lang, settings, fetcher=None, picture=False):
    """Goi tu ocr_engine.ocr_page (trang scan) va picture_text (anh trong file). Theo CHE DO OCR (config.ocr_reader_of):
      machine   -> khong gui gi, giu ket qua bo doc trong may (vote / tone vote / vang nhu cu).
      lens_only -> chu = DUNG chu Lens (merge_pure). Lens khong dung duoc -> CHO (bao ro, tu thu lai, the cho co
                   lua chon doi che do + "Tiếp tục"); KHONG BAO GIO lang le dung bo doc trong may. Lens tra la 2 lan
                   -> chu may + TO VANG CA TRANG + bao. Bam Dung -> LensWaitStopped (tam dung dot).
      auto      -> nhu lens_only khi Lens doc duoc; khong duoc -> bo doc trong may + bao, danh dau res['lens_pending']
                   (viec dich duoc ghi de DOC LAI bang Lens khi dung lai duoc - online_policy).
    Che do dich (3) "Chỉ dịch offline" / cai dat khong doc duoc -> luon nhu machine (khong gui, khong cho).
    picture=True: Lens tra 'khong co chu' la hop le (anh chup / so do khong chu)."""
    mode = config.ocr_reader_of(settings)
    ok, why = lens_allowed(settings)
    # 1.6.8.3 R1: Chi Lens, khong co khoi may (bo cuc tu Lens / Quet nhanh _lens_pure) -> khong bao gio chu may
    layout = bool(res.get("_lens_layout") or res.get("_lens_pure"))
    _cache_only = bool((settings or {}).get("_cache_only"))
    if not ok and not _cache_only:
        if layout:
            raise LensModeChanged(why)
        return _machine(res, why, mode, picture)
    # cache-only (lane A 15/12): van tra ban Lens da nho (phien + tren o) o
    # duoi; khong co ban nho -> giu goc + vang, TUYET DOI khong gui Lens.
    lang = str(res.get("ocr_lang_detected") or src_lang or "")
    try:
        from .ocr_engine import canon_lang, script_of

        lang = canon_lang(lang)
        script_bad = LATIN_ONLY and script_of(lang) not in ("latin", None, "")
    except Exception:  # noqa: BLE001
        script_bad = False
    if script_bad or str(lang) in ("zh-CN", "zh-TW", "ja", "ko"):
        if layout:
            # 1.6.8.3 R2 (10:08/10:12): Chi Lens -> VAN gui Lens (khong co bo doc may de chuyen sang). Chu khong La-tinh
            # (Ba Tu...) = diem CHUA CHUNG MINH -> ghi vao lens_layout['script'] de cong PC do.
            res["_lens_script"] = str(lang)
        elif not _cache_only:
            # chua do Lens voi chu khong phai La-tinh -> bo doc trong may + bao that (Tu dong)
            return _machine(res, "script", mode, picture, "ocr_lens_script" if not picture else None)
    rot = _rot_from_prep(res)
    src = img.rotate(rot, expand=True) if rot else img
    key = getattr(_TL, "key", None)
    if key is not None:
        # 1.6.9.0: anh gui Lens da chinh thang co toa do khac anh goc ->
        # khoa nho rieng theo goc, khong tron ban doc goc/da thang.
        _dk = (settings or {}).get("_deskew_angle")
        key = key + (str(lang), rot,
                     round(float(_dk), 1) if _dk else 0)
        with _LOCK:
            raw = _CACHE.get(key)
        if raw is None:
            raw = _disk_cache_get(key)  # lane A 15/12: ban ben tren o (mo lai app)
            if raw is not None:
                with _LOCK:
                    if len(_CACHE) >= _CACHE_MAX:
                        _CACHE.pop(next(iter(_CACHE)))
                    _CACHE[key] = raw
        if raw is not None:
            backup = copy.deepcopy({k: res.get(k) for k in ("blocks", "text", "low_conf_words", "low_sticky", "failed_regions")})
            try:
                return _finish(res, raw, src, 0.0, cached=True, picture=picture)
            except Exception:  # noqa: BLE001
                res.update(backup)  # tra loi da nho khong ghep duoc -> gui lai nhu lan dau
    if _cache_only:
        # Chua co ban Lens da luu: giu nguyen goc + vang o lop tren, khong gui,
        # khong xep viec doc lai nen (pending=False -> khong tu goi Lens sau).
        if picture:
            raise LensPictureFailed("cache_only")
        if layout:
            return lens_keep_page(res, "cache_only", src.size, pending=False,
                                  picture=picture)
        return _machine(res, "cache_only", mode, picture)
    bad = 0
    waited = False
    while True:
        okk, out = _try_once(img, res, src, lang, settings, fetcher, picture, key)
        if okk:
            _TL.blocked_streak = 0
            _net_ok()
            if waited:
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "lens_ok"})
                out.setdefault("warnings", []).append(_wmsg("ocr_lens_wait_done"))
            return out
        why = out
        if why.startswith("not_allowed:"):
            if waited:
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "mode"})
            if layout:
                raise LensModeChanged(why.split(":", 1)[1])
            return _machine(res, why.split(":", 1)[1], config.ocr_reader_of(settings), picture)
        mode = config.ocr_reader_of(settings)
        if mode == "lens_only" and getattr(_TL, "no_wait", False):
            if layout:  # 1.6.8.3 R2: doc nen khong CHO va KHONG chu may -> giu anh goc + vang, de doc lai sau
                return lens_keep_page(res, why, src.size, pending=True, picture=picture)
            mode = "auto"  # doc lai nen (nang cap) khong bao gio CHO
        if mode != "lens_only" and layout:
            if waited:
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "mode"})
            raise LensModeChanged(mode)
        if mode != "lens_only":
            # Tu dong: bo doc trong may cho trang/anh nay + bao; ghi de doc lai bang Lens khi dung lai duoc
            if waited:
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "mode"})
            r = _machine(res, why, mode, picture)
            if mode == "auto":
                r["lens_pending"] = why
                if not picture:
                    r.setdefault("warnings", []).append(_wmsg("ocr_lens_auto_fb", why=_why_text(why)))
            return r
        if why in ("bad_reply", "empty") and layout:
            # 1.6.8.3 R2: Lens tra la / trong -> KHONG thu lai cung dau vao (cung anh -> cung ket qua), KHONG chu may:
            # giu anh goc ca trang + TO VANG + bao
            if waited:
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "bad_reply"})
            return lens_keep_page(res, why, src.size, picture=picture)
        if why in ("bad_reply", "empty"):
            bad += 1
            if bad >= BAD_REPLY_TRIES:
                r = _machine(res, why, mode, picture)
                n = _yellow_all(res, "lens_failed")
                r["lens_failed_yellow"] = n
                r.setdefault("warnings", []).append(_wmsg("ocr_lens_only_bad", why=_why_text(why), n=n))
                if waited:
                    with _LOCK:
                        _WAIT_STATE.update(waiting=False)
                    _hook("on_ok", {"why": "bad_reply"})
                return r
        perm = why in PERMANENT_WHY
        if perm and not callable(WAIT_HOOKS.get("on_wait")) and layout:
            return lens_keep_page(res, why, src.size, picture=picture)
        if perm and not callable(WAIT_HOOKS.get("on_wait")):
            r = _machine(res, why, mode, picture)
            n = _yellow_all(res, "lens_failed")
            r["lens_failed_yellow"] = n
            r.setdefault("warnings", []).append(_wmsg("ocr_lens_only_bad", why=_why_text(why), n=n))
            return r
        # ---- CHO Lens (che do Chi Lens)
        net_gap = None
        if why == "network":
            # 1.6.8.3 (user 11:20/11:21): mat mang THAT -> lich 5-10-20-40-60 s; du phong 1 luot Tesseract CHI khi user
            # bat offline_fallback_on_no_network VA mat mang lien tuc >= NO_NET_FALLBACK_AFTER_S
            from . import engine_plan as _ep

            v, net_gap = _ep.NET.fail(settings)
            if v == "backup":
                if waited:
                    with _LOCK:
                        _WAIT_STATE.update(waiting=False)
                    _hook("on_ok", {"why": "offline_backup"})
                return backup_ocr(res, src, picture=picture)
        elif why not in ("paused",):
            _net_other()
        if perm:
            gap = PERMANENT_WAIT_S  # chi thu lai khi user bam Tiep tuc / doi che do
        elif why == "paused":
            with _LOCK:
                gap = max(WAIT_TICK_S, _STATE["paused_until"] - _now())
        elif net_gap is not None:
            gap = float(net_gap)
        elif why == "blocked":
            # AUDIT 1.6.8.4: Lens bi chan -> cho gian dan nhu Google
            # (10 -> 30 -> 60 -> 120 phut), khong thu lai deu 10 phut mai
            # (anh em loi thu lai moi phut keo dai chan Google 13/12).
            _bstreak = getattr(_TL, "blocked_streak", 0) + 1
            _TL.blocked_streak = _bstreak
            gap = blocked_gap_s(_bstreak)
        else:
            gap = WAIT_GAP_S.get(why, 120.0)
        retry_at = time.time() + gap
        info = {"why": why, "why_text": _why_text(why), "retry_at": None if perm else retry_at,
                "clock": None if perm else _clock(retry_at), "picture": bool(picture), "permanent": perm}
        with _LOCK:
            if not _WAIT_STATE.get("waiting"):
                _WAIT_STATE.update(waiting=True, since=time.time())
            _WAIT_STATE.update(why=why, retry_at=retry_at)
        if not waited:
            # the cho tren GUI hien thong bao nay (on_wait); bao cao cuoi chi ghi KET QUA (doc tiep / doi che do)
            try:
                from .error_codes import log_event

                log_event("WARNING", "E-OCR-LENS", _wmsg("ocr_lens_wait", why=_why_text(why)), {"why": why})
            except Exception:  # noqa: BLE001
                pass
            info["message"] = _wmsg("ocr_lens_wait_perm" if perm else "ocr_lens_wait", why=_why_text(why))
        else:
            info["message"] = _wmsg("ocr_lens_wait_perm" if perm else "ocr_lens_wait", why=_why_text(why))
        waited = True
        _hook("on_wait", info)
        _RETRY_NOW.clear()
        end = _now() + gap
        while _now() < end:
            if _hook("should_stop"):
                with _LOCK:
                    _WAIT_STATE.update(waiting=False)
                _hook("on_ok", {"why": "stopped"})
                raise LensWaitStopped(_wmsg("ocr_lens_wait_stopped"))
            if _RETRY_NOW.is_set():
                _RETRY_NOW.clear()
                if why == "paused":
                    with _LOCK:
                        _STATE["paused_until"] = 0.0  # user bam "Tiếp tục": thu ngay
                break
            if config.ocr_reader_of(settings) != "lens_only" or not lens_allowed(settings)[0]:
                break  # user doi che do tren the cho / Cai dat -> lan lap sau xu ly (khong gui them)
            time.sleep(WAIT_TICK_S)
        if config.ocr_reader_of(settings) != "lens_only" or not lens_allowed(settings)[0]:
            ok2, w2 = lens_allowed(settings)
            m2 = config.ocr_reader_of(settings)
            with _LOCK:
                _WAIT_STATE.update(waiting=False)
            _hook("on_ok", {"why": "mode"})
            if layout:
                raise LensModeChanged(m2 if ok2 else w2)
            r = _machine(res, why if ok2 else w2, m2, picture)
            if m2 == "auto" and ok2:
                r["lens_pending"] = why
            if not picture:
                r.setdefault("warnings", []).append(_wmsg("ocr_lens_switched"))
            return r


def _net_ok():
    try:
        from . import engine_plan as _ep

        _ep.NET.ok()
    except Exception:  # noqa: BLE001
        pass


def _net_other():
    try:
        from . import engine_plan as _ep

        _ep.NET.other_fail()
    except Exception:  # noqa: BLE001
        pass


def backup_ocr(res, img, picture=False):
    """1.6.8.3 DU PHONG MAT MANG (user bat offline_fallback_on_no_network, mat mang that >= 120 s): MOT luot Tesseract
    don gian (psm 11, khong bo phieu, khong doc lai, khong dau thanh theo muc) -> dong chu dua qua CUNG duong bo cuc
    Lens (merge_layout) -> TO VANG CA TRANG/ANH ("offline_backup") + lens_pending (Lens doc lai khi co mang).
    Loi -> giu anh goc + vang (lens_keep_page). Tesseract chi duoc nap TAI DAY."""
    try:
        from .picture_text import ocr_lines

        lines = ocr_lines(img.convert("RGB"))
        W, H = img.size
        blocks = []
        for L in lines:
            x0, y0, x1, y1 = (float(v) for v in L["bbox"])
            words = []
            toks = [w for w, _c in L.get("words") or []] or str(L["text"]).split()
            n = sum(len(t) + 1 for t in toks) or 1
            x = x0
            for t in toks:
                w = (x1 - x0) * len(t) / n
                words.append({"text": t, "separator": " ", "geometry": {
                    "center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / H, "width": w / W,
                    "height": max(1.0, y1 - y0) / H, "angle_deg": 0.0}})
                x += w + (x1 - x0) / n
            blocks.append({"text": L["text"], "lines": [{"text": L["text"], "words": words}]})
        raw = {"detailed_blocks": blocks, "image_size": [W, H]}
        res["_lens_layout"] = True
        out = _finish(res, raw, img, _now(), cached=False, picture=picture)
    except Exception as e:  # noqa: BLE001
        r = lens_keep_page(res, "network", img.size, pending=True, picture=picture)
        r["offline_backup"] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
        return r
    n = _yellow_all(out, "offline_backup")
    out["ocr_by"] = "offline_backup"
    out["lens_pending"] = "network"
    out["offline_backup"] = {"ok": True, "lines": len(blocks), "yellow": n}
    lay = out.get("lens_layout")
    if isinstance(lay, dict):
        lay["source"] = "offline_backup"
    if not picture:
        out.setdefault("warnings", []).append(_lmsg("page_backup", n=n))
    try:
        from .error_codes import log_event

        log_event("WARNING", "E-OCR-LENS", f"Mat mang: doc du phong 1 luot Tesseract ({len(blocks)} dong) - TO VANG, "
                  "Lens doc lai khi co mang", {"lines": len(blocks), "picture": bool(picture)})
    except Exception:  # noqa: BLE001
        pass
    return out


def probe(settings, fetcher=None):
    """Lens dung duoc chua? Gui 1 anh nho (chu 'OK' 96x40, ~1 KB) theo dung nhip MIN_GAP_S - dung truoc khi DOC LAI ca
    file bang Lens (nang cap Tu dong) de khong OCR lai ca cuon khi Lens van loi. -> (True, '') | (False, why)."""
    ok, why = lens_allowed(settings)
    if not ok:
        return False, why
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (96, 40), "white")
    ImageDraw.Draw(im).text((30, 12), "OK", fill="black")
    with _LOCK:
        if _STATE["paused_until"] > _now():
            return False, "paused"
        wait = _STATE["last"] + min_gap_s() - _now()
    if wait > 0:
        time.sleep(wait)
    try:
        with _LOCK:
            _STATE["last"] = _now()
            _STATE["sent"] += 1
        raw = (fetcher or fetch)(im, "")
        if not isinstance(raw, dict):
            return False, "bad_reply"
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, getattr(e, "why", None) or "error"


def _wmsg(key, **kw):
    from .warn_i18n import wmsg

    return wmsg(key, **kw)


# V168-NEXT-7c (live 06/12, G2 p6/G5 p4): trang doc bang Lens van mang canh bao cua LUOT MAY (vd. "Kiem cheo 2 mo
# hinh: 151 tu... da chon ban tin cay hon", "Da to vang 15 chu co the doc sai dau thanh") trong khi merge_pure da bo
# chu may + cac co do (flag_marks 3) -> bao cao noi sai voi user. Bo dung cac canh bao mo ta CHU MAY.
_MACHINE_TEXT_WARN_KEYS = ("ocr_crosscheck", "ocr_ink_gap", "ocr_digit_fix", "ocr_vi_medical_tone", "ocr_ink_unread")


def _drop_machine_warnings(res):
    ws = res.get("warnings")
    if not ws:
        return 0
    try:
        from .warn_i18n import TEMPLATES, _compile

        pats = [_compile(TEMPLATES[k]["vi"]) for k in _MACHINE_TEXT_WARN_KEYS if k in TEMPLATES]
    except Exception:  # noqa: BLE001
        return 0
    keep = [w for w in ws if not (isinstance(w, str) and any(p.match(w) for p in pats))]
    n = len(ws) - len(keep)
    if n:
        res["warnings"] = keep
    return n


def _why_text(why):
    try:
        from .warn_i18n import wmsg

        return wmsg("ocr_lens_why_" + (why if why in _WHY_VI or why == "paused" else "error"))
    except Exception:  # noqa: BLE001
        return _WHY_VI.get(why, why)


def _finish(res, raw, src, t0, cached, picture=False):
    from .warn_i18n import wmsg

    lines = parse_lines(raw, src.size[0], src.size[1])
    if res.get("_lens_layout"):
        st = merge_layout(res, raw, src.size, picture=picture)  # 1.6.8.3 R1: Chi Lens - bo cuc tu Lens
    elif res.get("_lens_standalone"):
        st = merge_standalone(res, raw, src.size)  # FIXLIVE L3: Quet nhanh Chi Lens - khong co khoi may
    else:
        st = merge_pure(res, lines, page_size=src.size, picture=picture)
    _drop_machine_warnings(res)
    st["seconds"] = round(_now() - t0, 1) if t0 else 0.0
    st["used"] = True
    st["cached"] = bool(cached)
    res["lens"] = st
    if not picture:  # anh: picture_text gom 1 thong bao cho ca file
        if st["flagged"]:
            # 1.6.8.3: Chi Lens (bo cuc tu Lens) khong co bo doc may -> thong bao dung su that (vang do luat)
            res.setdefault("warnings", []).append(wmsg("ocr_lens_rule" if st.get("layout") else "ocr_lens_pure",
                                                       f=st["flagged"]))
        if st["lens_missed_kept"]:
            res.setdefault("warnings", []).append(wmsg("ocr_lens_missed", n=st["lens_missed_kept"]))
    try:
        from .error_codes import log_event

        log_event("INFO", "OCR-LENS", f"Lens (chi Lens): {st['lens_words']} chu Lens, {st['flagged']} vang, "
                  f"{st['lens_only_lines']} dong chi Lens doc, {st['lens_missed_kept']} dong Lens khong doc (giu anh goc)",
                  {k: st[k] for k in ("pairs", "resid_px", "lens_words", "flagged", "lens_only_lines", "lens_missed_kept",
                                      "tess_junk_dropped", "seconds", "cached")})
    except Exception:  # noqa: BLE001
        pass
    return res


_WHY_VI = {
    "blocked": "Google tạm chặn hoặc đòi xác minh",
    "timeout": "chờ quá lâu",
    "network": "mất mạng",
    "bad_reply": "Google trả về dữ liệu lạ",
    "empty": "Google trả về trang trống",
    "missing": "thiếu thư viện Lens trong bản cài",
    "cache_only": "chưa có bản đọc đã lưu (đang ghi từ phần đã dịch, không gọi Lens lại)",
    "error": "lỗi không rõ",
}

