"""N-A / N-B (1.6.8, PREP-6) - VE BAN DICH LEN ANH (user 2026-12-03 14:03 "Sửa luôn trên ảnh ấy").

MAC DINH BAT tu 2026-12-04 (user 07:42 "Tôi đã bảo mọi chữ đều nhận diện đủ cơ mà", 07:46 "Cả PowerPoint nữa
chứ"): chu trong anh Word/Excel/PowerPoint + hinh raster PDF so LUON duoc nhan dien va dich (cai dat
"picture_text_redraw", tat duoc bang tay trong settings.json). Thiet ke do-no-harm giu nguyen.
PICON (1.6.8): dong chu DA LA ngon ngu dich (vd nhan tieng Viet khi dich sang tieng Viet) hoac ban dich trung
nguyen ban goc -> GIU NGUYEN net chu goc (khong xoa/ve lai: khong de OCR sai + Google "sua" lam chu dung thanh sai).
Thiet ke (STATE 12b/12c + KS-8):
- OCR anh (anh trong suot: ghep nen trang bang imageprep.load_image TRUOC khi OCR).
- Moi DONG chu: xoa DUNG NET CHU bang ocr_inpaint.clean_line_patch (khong che hinh chu nhat); khong xoa duoc an
  toan -> CA ANH giu nguyen + ly do (lop tren them ban dich o chu thich ben duoi + to vang).
- Ve ban dich trong DUNG khung dong (thu nho cho vua, khong nho hon MIN_PX), mau = mau muc goc cua dong.
  Khong vua -> giu nguyen anh (fallback chu thich).
- Tu nghi ngo (conf OCR < DOUBT_CONF hoac translator bao "can kiem tra") -> nen VANG DAC sau chu ve.
- Khung dong cham NET KE (scan_rules.page_rule_mask) -> van ve nhung TO VANG (de nguoi dung xem lai).
- Anh co alpha: giu kenh alpha, chi lam DUC (alpha 255) phan khung chu da ve lai.
- Kich thuoc anh khong doi; byte goc khong bi sua (ham tra byte MOI, file nguon con nguyen).
Moi loi -> (None, ly_do) - khong bao gio lam anh te hon (fail soft).
"""
from __future__ import annotations

import io

DOUBT_CONF = 85
_VI_ONLY = set("ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ")
MIN_PX = 7
CONF_MIN = 60


def _font(px):
    from PIL import ImageFont

    for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, max(1, int(px)))
        except OSError:
            continue
    try:
        from . import config

        p = getattr(config, "FONT_PATH", None)
        if p:
            return ImageFont.truetype(p, max(1, int(px)))
    except Exception:  # noqa: BLE001
        pass
    return None


def ocr_lines(rgb):
    """Dong chu tren anh RGB: [{'text','bbox'(px),'words':[(w,conf)]}] (Tesseract psm 11, gom theo block/line)."""
    import pytesseract

    w, h = rgb.size
    scale = 1 if min(w, h) >= 600 else (2 if min(w, h) >= 300 else 3)
    img = rgb if scale == 1 else rgb.resize((w * scale, h * scale))
    d = pytesseract.image_to_data(img, lang="eng+vie", config="--psm 11", output_type=pytesseract.Output.DICT)
    lines = {}
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        try:
            c = float(d["conf"][i])
        except (TypeError, ValueError):
            c = -1
        if not t or c < CONF_MIN:
            continue
        k = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        x0, y0 = d["left"][i] / scale, d["top"][i] / scale
        x1, y1 = x0 + d["width"][i] / scale, y0 + d["height"][i] / scale
        L = lines.setdefault(k, {"words": [], "bbox": [x0, y0, x1, y1]})
        L["words"].append((t, c))
        b = L["bbox"]
        L["bbox"] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    # psm 11 hay tach MOI TU thanh 1 khoi -> gop lai thanh DONG: cung hang (chong doc >= 50%) va khe ngang
    # <= 1.2 x chieu cao chu (khong gop 2 nhan cach xa nhau cung hang).
    segs = sorted(lines.values(), key=lambda L: (L["bbox"][1], L["bbox"][0]))
    merged = []
    for L in sorted(segs, key=lambda L: L["bbox"][0]):
        x0, y0, x1, y1 = L["bbox"]
        h = y1 - y0
        for M in merged:
            a0, b0, a1, b1 = M["bbox"]
            ov = min(y1, b1) - max(y0, b0)
            if ov >= 0.5 * min(h, b1 - b0) and 0 <= x0 - a1 <= 1.2 * max(h, b1 - b0):
                M["words"] += L["words"]
                M["bbox"] = [min(a0, x0), min(b0, y0), max(a1, x1), max(b1, y1)]
                break
        else:
            merged.append({"words": list(L["words"]), "bbox": list(L["bbox"])})
    out = []
    for L in merged:
        txt = " ".join(w for w, _ in L["words"])
        if sum(ch.isalpha() for ch in txt) >= 2:
            L["text"] = txt
            out.append(L)
    out.sort(key=lambda L: (L["bbox"][1], L["bbox"][0]))
    return out


# ------------------------------------------------------------------ PICLENS (1.6.8, 2026-12-04)
# User 2026-12-04 08:47 "Đồng ý, cho Lens đọc cả hình trong file" + loi that tren VM: nhan ro 44 px "Tủy xương" doc
# 1 luot Tesseract thanh "Tuy xuong" (conf 89-90) -> KHONG vang (loi nhom 3). Tu nay chu trong anh di CUNG duong voi
# trang scan: Tesseract nhieu cach doc + bo phieu + phan xu dau thanh bang net muc (ocr_engine.ocr_tesseract, giu
# VOTE_KEEP_PRIMARY_CONF), cac lop CHI TO VANG cua trang scan (so / ma y khoa / dau thanh / ky tu la / tin cay thap),
# Google Lens doc lai (ocr_lens.apply_lens, luat B1: cho khac -> vang; so/lieu/Hy Lap giu ban doc trong may + vang),
# Q90 (ocr_vlm.flag_standard) va luat to vang cua trang scan (pdf_translate._ocr_word_doubt ...). KHONG them lop doan
# chu nao. Lens: chi khi thiet lap ocr_lens bat + che do online (ocr_lens.lens_allowed - che do (3) khong gui gi);
# moi anh gui 1 lan (nho theo bam anh); Lens loi -> bo doc trong may + thong bao (drain_warnings).
PIC_MIN_LENS_PX = 16  # anh nho hon (bieu tuong, gach dau dong) khong gui Lens
_MEMO = {}
_MEMO_MAX = 256
_WARN = {"fb": {}, "diff": [0, 0, 0], "rule": [0, 0], "pics": 0, "pending": 0, "lens_pics": 0, "missed": [0, 0]}
_FLAG_KEYS = ("crosscheck", "flag_lens", "ink_gap", "flag_noguess", "tone_ctx", "tone_medical", "tone_suggest")

# B2 (1.6.8.8): dong chu trong hinh da liet ke luu DIA theo bam anh +
# ngon ngu + che do doc. Xuat-tu-ban-da-dich (cache-only) o tien trinh
# moi tai dung, 0 luot Tesseract/Lens khi da co ban luu; truoc day memo
# chi trong tien trinh nen xuat lai doc lai toan bo chu hinh.
_DISK_STATS = {"hits": 0, "misses": 0, "puts": 0}
_DISK_MAX_FILES = 4000


def disk_cache_stats():
    return dict(_DISK_STATS)


def _disk_dir():
    from . import config as _cfg
    return _cfg.os.path.join(_cfg.BASE_DIR, "pic_lines_cache")


def _disk_path(mkey):
    import hashlib
    import os
    name = hashlib.sha1(repr(mkey).encode("utf-8")).hexdigest()
    return os.path.join(_disk_dir(), name + ".json")


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return str(v)


def _disk_get(mkey):
    import copy
    import json
    try:
        with open(_disk_path(mkey), encoding="utf-8") as f:
            out = json.load(f)
        if isinstance(out, list):
            _DISK_STATS["hits"] += 1
            return copy.deepcopy(out)
    except Exception:  # noqa: BLE001 - hong/thieu thi doc nhu cu
        pass
    _DISK_STATS["misses"] += 1
    return None


def _disk_put(mkey, out):
    import json
    import os
    try:
        d = _disk_dir()
        os.makedirs(d, exist_ok=True)
        path = _disk_path(mkey)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_jsonable(out), f, ensure_ascii=False)
        os.replace(tmp, path)
        _DISK_STATS["puts"] += 1
        names = os.listdir(d)
        if len(names) > _DISK_MAX_FILES:
            names.sort(key=lambda n: os.path.getmtime(
                os.path.join(d, n)))
            for n in names[:len(names) - _DISK_MAX_FILES]:
                try:
                    os.remove(os.path.join(d, n))
                except OSError:
                    pass
    except Exception:  # noqa: BLE001 - luu loi khong hong ket qua doc
        pass



def _pic_tess_lang(src):
    """Ngon ngu Tesseract cho chu trong anh: luon co eng+vie (nhu truoc PICLENS - file tieng Anh co the co hinh tieng
    Viet va nguoc lai) + ngon ngu nguon Latin khac (fr, de...). Chu A Dong: giu eng+vie (gioi han cu, chua do)."""
    langs = ["eng", "vie"]
    try:
        from .ocr_engine import canon_lang, script_of, tess_lang_for

        s = canon_lang(src or "auto")
        if s and s != "auto" and script_of(s) in ("latin", None, ""):
            for lg in str(tess_lang_for(s) or "").split("+"):
                if lg and lg not in langs:
                    langs.append(lg)
    except Exception:  # noqa: BLE001
        pass
    return "+".join(langs)




def _conf(w):
    try:
        c = float(w.get("conf"))
    except (TypeError, ValueError):
        return -1.0
    return c if c == c else -1.0


def _line_doubt_words(L, low_set, src):
    """Luat to vang cua trang scan (pdf_translate, xuat trang scan) ap cho 1 dong chu trong anh -> (tu nghi ngo, ca dong?).
    Cung cac ham: _ocr_word_doubt, _term_confusable, _cell_name_doubt, _vi_script_anomaly (khong viet lai luat)."""
    import re as _re

    from . import pdf_translate as P

    ws = L.get("wd") or []
    out, whole = [], False
    for w in ws:
        t = str(w.get("text") or "")
        if not t.strip():
            continue
        if w.get("flag_lens") or w.get("ink_gap") or w.get("flag_noguess") or w.get("tone_ctx") or \
                w.get("tone_medical") or w.get("tone_suggest"):
            out.append(t)
            continue
        if t not in low_set:
            continue
        c = _conf(w)
        if c < 0 or _re.search(r"\d", t):
            if c < 90:  # Q90: so / lieu luon danh dau khi chua chac
                out.append(t)
            continue
        if c >= 90:
            continue
        if P._ocr_word_doubt(w, t, c):
            out.append(t)
    if not out:
        out = [str(w.get("text") or "") for k, w in enumerate(ws)
               if str(w.get("text") or "") in low_set and P._term_confusable(ws, k)]
    txt = L.get("text") or ""
    if L.get("lens_only") or P._cell_name_doubt(txt):
        whole = True
    vi = str(src or "").lower().startswith("vi") or any(ch in _VI_ONLY for ch in txt.lower())
    if vi and P._vi_script_anomaly(txt):
        whole = True
    return out, whole


def drain_warnings():
    """PICLENS: thong bao gom cho CA file (khong bao tung anh): Lens loi -> anh doc bang bo doc trong may; Lens doc
    khac bo doc trong may -> vang. Tra danh sach chuoi wmsg (vi, GUI tu doi en/fr) va xoa bo dem."""
    from .warn_i18n import wmsg

    out = []
    for why, k in sorted(_WARN["fb"].items()):
        key = "pc_pic_lens_fb_" + (why if why in ("blocked", "timeout", "network", "bad_reply", "missing", "paused")
                                   else "error")
        out.append(wmsg(key, k=k))
    n, l, k = _WARN["diff"]
    if k:
        out.append(wmsg("pc_pic_lens_diff", k=k, n=n, l=l))
    nr, kr = _WARN.get("rule") or [0, 0]
    if kr:
        out.append(wmsg("pc_pic_lens_rule", k=kr, n=nr))
    _WARN["rule"] = [0, 0]
    if _WARN["pending"]:
        out.append(wmsg("pc_pic_lens_pending", k=_WARN["pending"]))
    nm, km = _WARN.get("missed") or [0, 0]
    if nm:
        out.append(wmsg("pc_pic_lens_missed", n=nm, k=km))
    _WARN["missed"] = [0, 0]
    _WARN["fb"].clear()
    _WARN["diff"] = [0, 0, 0]
    _WARN["pics"] = 0
    _WARN["pending"] = 0
    _WARN["lens_pics"] = 0
    return out


def lens_stats():
    """So lieu cho bo do (khong xoa): {'fb': {why: so anh}, 'diff': [cho khac, dong chi Lens, so anh]}."""
    return {"fb": dict(_WARN["fb"]), "diff": list(_WARN["diff"]), "rule": list(_WARN.get("rule") or [0, 0]), "pending": int(_WARN["pending"]),
            "lens_pics": int(_WARN["lens_pics"]), "missed": list(_WARN.get("missed") or [0, 0])}


def _old_match(bb, old):
    """(chu_that, tin_cay_thap_nhat_dong_cu) - xem ocr_lines_checked. old None (loi) -> (None, None): goi xet theo tu."""
    if old is None:
        return None, None
    x0, y0, x1, y1 = bb
    area = max(1e-6, (x1 - x0) * (y1 - y0))
    best, bmin = 0.0, None
    for L in old:
        a0, b0, a1, b1 = L["bbox"]
        iw, ih = min(x1, a1) - max(x0, a0), min(y1, b1) - max(y0, b0)
        if iw <= 0 or ih <= 0:
            continue
        r = iw * ih / min(area, max(1e-6, (a1 - a0) * (b1 - b0)))
        if r > best:
            best, bmin = r, min((c for _w, c in L["words"]), default=None)
    return (best >= 0.3), (bmin if best >= 0.3 else None)


def _grow_to_ink(ink, bb):
    """1.6.8.3 R3 (PHEP DIEM ANH): khung dong Lens -> no ra phu NET MUC LIEN KE (dau thanh / chan chu / chu cuoi Lens cat
    hut). Truoc day khung lay tu Tesseract; khung Lens hep hon muc -> xoa sot net -> 'khong_xoa_duoc_net_chu' (bong ma).
    No tung cot/hang ke canh khi con muc trong dai cua khung, toi da 0.6 x cao (ngang) / 0.35 x cao (doc); gap khoang
    trong > max(2, 0.2 x cao) px thi dung (khong nuot chu / net ve ben canh)."""
    H, W = ink.shape
    x0, y0, x1, y1 = (int(round(v)) for v in bb)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return bb
    h = y1 - y0
    gapmax = max(2, int(0.2 * h))

    def grow(edge, step, limit, strip):
        last, gap, e = edge, 0, edge
        for _ in range(limit):
            e += step
            if not (0 <= e < (W if strip == "x" else H)):
                break
            has = bool(ink[y0:y1, e].any()) if strip == "x" else bool(ink[e, x0:x1].any())
            if has:
                last, gap = e, 0
            else:
                gap += 1
                if gap > gapmax:
                    break
        return last

    hx, vy = max(2, int(0.6 * h)), max(2, int(0.35 * h))
    nx0 = grow(x0, -1, hx, "x")
    nx1 = grow(x1 - 1, 1, hx, "x") + 1
    x0, x1 = nx0, nx1
    ny0 = grow(y0, -1, vy, "y")
    ny1 = grow(y1 - 1, 1, vy, "y") + 1
    return [float(x0), float(ny0), float(x1), float(ny1)]


def _lens_only_lines(rgb, src, st, dig):
    """1.6.8.3 R3 (user 2026-12-11 10:08 "chỉ len là mỗi len đọc thôi chứ"): chu trong anh o che do Chi Lens = DUNG dong
    Lens (ocr_lens.merge_layout, picture=True). KHONG Tesseract (khong ocr_tesseract / ocr_lines / bo phieu / lop sua may).
    Vang: luat tren chu Lens (ky hieu, am tiet tieng Viet) + Q90 flag_standard. Lens khong doc duoc anh -> nem
    LensPictureFailed (redraw -> 'loi:LensPictureFailed' -> lop tren giu anh goc + TO VANG + bao). Doi che do khi cho ->
    None (lop goi doc theo che do moi). Anh qua nho (< PIC_MIN_LENS_PX) -> [] (khong gui, nhu truoc: bieu tuong)."""
    from . import ocr_lens
    from . import ocr_engine as OE

    if min(rgb.size) < PIC_MIN_LENS_PX:
        return []
    res = {"blocks": [], "text": "", "low_conf_words": [], "low_sticky": [], "warnings": [], "failed_regions": [],
           "_lens_layout": True}
    # 1.6.9.0 (5): hinh/trang nghieng -> chinh thang ban GUI Lens khi
    # goc chac chan; anh goc giu nguyen, khung Lens anh xa nguoc ve
    # toa do goc o duoi. Cache-only: khong gui gi, khong xoay (ban doc
    # da luu o toa do goc) - offline/cache khong bi anh huong.
    _deskew = {"angle": 0.0, "applied": False}
    _lens_rgb = rgb
    if not st.get("_cache_only"):
        try:
            from . import core1690_b as _c1690

            _lens_rgb, _deskew = _c1690.deskew_for_lens(
                rgb, settings=st, page=st.get("_page_no"))
        except Exception:  # noqa: BLE001 - chinh thang loi thi gui goc
            _lens_rgb, _deskew = rgb, {"angle": 0.0, "applied": False}
    try:
        _st1690 = dict(st, _deskew_angle=float(_deskew.get("angle") or 0.0)) \
            if _deskew.get("applied") else st
        with ocr_lens.image_key(dig):
            res = ocr_lens.apply_lens(_lens_rgb, res, src, _st1690,
                                      picture=True)
    except ocr_lens.LensModeChanged:
        return None
    lz = res.get("lens") or {}
    _WARN["pics"] += 1
    _bk = res.get("ocr_by") == "offline_backup" and (res.get("offline_backup") or {}).get("ok")
    if _bk:
        # 1.6.8.3 du phong mat mang: 1 luot Tesseract, moi chu da TO VANG (offline_backup) -> van ve ban dich (vang);
        # dem 'pending' de Lens doc lai khi co mang; KHONG nho vao _MEMO (xem duoi)
        _WARN["pending"] += 1
        res["_no_memo"] = True
    elif lz.get("kept_page") or res.get("lens_pending") or not lz.get("used"):
        w = str(lz.get("why") or "error")
        _WARN["fb"][w] = _WARN["fb"].get(w, 0) + 1
        raise ocr_lens.LensPictureFailed(w)
    _WARN["lens_pics"] += 1
    n = int(lz.get("flagged", 0) or 0)
    if n and lz.get("layout"):  # 1.6.8.3: Chi Lens - vang do LUAT tren chu Lens (khong co bo doc may)
        _WARN.setdefault("rule", [0, 0])
        _WARN["rule"][0] += n
        _WARN["rule"][1] += 1
    elif n:
        _WARN["diff"][0] += n
        _WARN["diff"][1] += int(lz.get("lens_only_lines", 0) or 0)
        _WARN["diff"][2] += 1
    fl = src if src and src != "auto" else "auto"
    extra = []
    try:
        from . import ocr_vlm

        extra = list(ocr_vlm.flag_standard(res["blocks"], fl) or [])
        if fl == "auto":
            extra += list(OE._strict_script_flags(res["blocks"]) or [])
    except Exception as e:  # noqa: BLE001
        try:
            from .silent_log import note

            note("picture_text._lens_only_lines.q90", e)
        except Exception:  # noqa: BLE001
            pass
    low_set = set(list(res.get("low_conf_words") or []) + extra)
    out = []
    try:
        import numpy as np

        _ink = _bg_and_ink(np.asarray(rgb.convert("RGB")).astype(int))[1]
    except Exception:  # noqa: BLE001
        _ink = None
    for b in res.get("blocks") or []:
        ws = [w for w in (b.get("words") or []) if str(w.get("text") or "").strip()]
        bb = b.get("bbox")
        if not ws or not bb:
            continue
        txt = OE.join_ocr_words([str(w["text"]) for w in ws])
        if sum(ch.isalpha() for ch in txt) < 2:
            continue
        bbf = [float(v) for v in bb]
        if _deskew.get("applied"):
            # Khung Lens o toa do anh da thang -> ve toa do anh GOC.
            from . import core1690_b as _c1690b

            bbf = _c1690b.map_bbox(bbf, rgb.size, _deskew["angle"],
                                   back=True)
            for _w in ws:
                if _w.get("bbox"):
                    _w["bbox"] = _c1690b.map_bbox(
                        _w["bbox"], rgb.size, _deskew["angle"], back=True)
        if _ink is not None:
            bbf = _grow_to_ink(_ink, bbf)
        L = {"text": txt, "bbox": bbf, "words": [(str(w["text"]), _conf(w)) for w in ws],
             "wd": ws, "lens": True, "lens_only": True, "old_min_conf": None, "lens_bbox": [float(v) for v in bb],
             "deskew_angle": float(_deskew.get("angle") or 0.0)
             if _deskew.get("applied") else 0.0}
        dw, whole = _line_doubt_words(L, low_set, src)
        L["doubt_words"] = dw
        L["doubt"] = bool(dw or whole)
        if _bk:
            L["doubt"], L["offline_backup"] = True, True
        out.append(L)
    out.sort(key=lambda L: (L["bbox"][1], L["bbox"][0]))
    if _bk and out:
        out[0]["_no_memo"] = True
    return out


def ocr_lines_checked(rgb, src="auto", settings=None):
    """PICLENS: dong chu tren anh RGB, doc NHU TRANG SCAN (xem tren). Tra [{'text','bbox'(px anh),'words':[(w,conf)],
    'wd':[dict tu], 'doubt', 'doubt_words', 'lens'}]. Moi loi lop phu -> giu ket qua lop truoc (fail soft); loi
    Tesseract -> nem (lop tren: anh giu nguyen + bao)."""
    import copy
    import hashlib

    from . import imageprep, ocr_lens
    from . import ocr_engine as OE

    st = dict(settings or {})
    try:
        ok_lens, _why = ocr_lens.lens_allowed(st)
    except Exception:  # noqa: BLE001
        ok_lens, _why = False, "error"
    dig = hashlib.sha1(rgb.tobytes() + repr(rgb.size).encode()).hexdigest()
    try:
        from . import config as _cfg

        _mode = _cfg.ocr_reader_of(st)
    except Exception:  # noqa: BLE001
        _mode = "machine"
    _cache_only = str(_why) == "cache_only"
    if not ok_lens and _mode != "machine" and str(_why) not in ("test_off", "off") \
            and not _cache_only:
        # 1.6.8.3 (user 11:13): Lens tam khong duoc phep (cai dat khong doc duoc...) -> KHONG doc bang Tesseract
        raise ocr_lens.LensPictureFailed(str(_why or "mode"))
    # Lane A 15/12: cache-only van dung dong chu da nho (khoa memo nhu luc Lens
    # duoc phep) + ban Lens ben tren o qua _lens_only_lines/apply_lens; chua co
    # ban da luu o Chi Lens -> LensPictureFailed("cache_only") (giu hinh + vang),
    # TUYET DOI khong gui Lens, khong roi xuong Tesseract.
    mkey = (dig, str(src or "auto"),
            bool(ok_lens or (_cache_only and _mode == "lens_only")), _mode)
    if mkey in _MEMO:
        return copy.deepcopy(_MEMO[mkey])
    _disk = _disk_get(mkey)
    if _disk is not None:
        if len(_MEMO) >= _MEMO_MAX:
            _MEMO.pop(next(iter(_MEMO)))
        _MEMO[mkey] = copy.deepcopy(_disk)
        return _disk
    if _cache_only and _mode == "lens_only":
        out = _lens_only_lines(rgb, src, st, dig)
        if out is None:
            raise ocr_lens.LensPictureFailed("cache_only")
        if out and not out[0].get("_no_memo"):
            if len(_MEMO) >= _MEMO_MAX:
                _MEMO.pop(next(iter(_MEMO)))
            _MEMO[mkey] = copy.deepcopy(out)
            _disk_put(mkey, out)
        return out
    if ok_lens and _mode == "lens_only":
        out = _lens_only_lines(rgb, src, st, dig)
        if out is not None and out and out[0].get("_no_memo"):
            return out  # 1.6.8.3: ket qua du phong mat mang khong nho (co mang -> Lens doc lai)
        if out is not None:
            if len(_MEMO) >= _MEMO_MAX:
                _MEMO.pop(next(iter(_MEMO)))
            _MEMO[mkey] = copy.deepcopy(out)
            _disk_put(mkey, out)
            return out
        # out None = user doi che do trong luc cho Lens -> doc theo che do MOI (duong duoi)
        try:
            _mode = _cfg.ocr_reader_of(st)
            ok_lens = bool(ocr_lens.lens_allowed(st)[0])
        except Exception:  # noqa: BLE001
            _mode, ok_lens = "machine", False
        if _mode != "machine":
            # 1.6.8.3 (user 11:13): khong bao gio roi xuong bo doc may khi chua chon Chi may TUONG MINH
            raise ocr_lens.LensPictureFailed("mode")
    lang = _pic_tess_lang(src)
    binary, _rep, gray = imageprep.preprocess(rgb, {"ocr_deskew": False, "ocr_upscale": True, "ocr_script": "latin"},
                                              return_gray=True)
    sx = rgb.size[0] / max(1, binary.size[0])
    sy = rgb.size[1] / max(1, binary.size[1])
    blocks = OE.ocr_tesseract(binary, lang, 11, gray=gray)
    try:
        old = ocr_lines(rgb)
    except Exception as e:  # noqa: BLE001 - khong co bo loc cu -> luat tin cay tren tu (fail soft)
        try:
            from .silent_log import note

            note("picture_text.ocr_lines_checked.old", e)
        except Exception:  # noqa: BLE001
            pass
        old = None
    # psm 11 hay tach MOI TU thanh 1 khoi -> gop thanh DONG (cung luat ocr_lines: cung hang chong doc >= 50 %, khe
    # ngang <= 1.2 x chieu cao chu); giu nguyen dict tu (co vang / ban doc khac di theo tu).
    segs = []
    for b in blocks:
        ws = [dict(w) for w in (b.get("words") or []) if str(w.get("text") or "").strip()]
        bb = b.get("bbox")
        if not ws or not bb:
            continue
        segs.append({"wd": ws, "bbox": [bb[0] * sx, bb[1] * sy, bb[2] * sx, bb[3] * sy]})
    merged = []
    for L in sorted(segs, key=lambda L: L["bbox"][0]):
        x0, y0, x1, y1 = L["bbox"]
        h = y1 - y0
        for M in merged:
            a0, b0, a1, b1 = M["bbox"]
            ov = min(y1, b1) - max(y0, b0)
            if ov >= 0.5 * min(h, b1 - b0) and 0 <= x0 - a1 <= 1.2 * max(h, b1 - b0):
                M["wd"] += L["wd"]
                M["bbox"] = [min(a0, x0), min(b0, y0), max(a1, x1), max(b1, y1)]
                break
        else:
            merged.append({"wd": list(L["wd"]), "bbox": list(L["bbox"])})
    lines = []
    for M in merged:
        # "Chu that hay net ve" = DUNG bo loc cu da kiem o PICON (ocr_lines: 1 luot, tu conf >= CONF_MIN): dong moi la chu
        # that khi chong >= 30 % len 1 dong cua ocr_lines; _old_min = tin cay thap nhat cua dong cu do (PDF _keep dung
        # nhu truoc). Khong dung tin cay SAU cac lop to vang (lop mo / dau thanh / bo phieu ha xuong 40 de TO VANG, khong
        # phai vi la rac: "Tuyến ức" ro bi mat - bat duoc tren VM) va khong dung "cac cach doc bat dong" (nhieu tren hinh
        # cham bi coi la chu "ph forte" - bat duoc o test_office_real_fixtures).
        _real, _old_min = _old_match(M["bbox"], old)
        lines.append({"words": M["wd"], "bbox": tuple(M["bbox"]), "_real": _real, "_old_min": _old_min,
                      "text": OE.join_ocr_words([w["text"] for w in M["wd"]]),
                      "conf": round(sum(max(0.0, _conf(w)) for w in M["wd"]) / len(M["wd"]), 1)})
    lines.sort(key=lambda L: (L["bbox"][1], L["bbox"][0]))
    # Cac lop CHI TO VANG cua trang scan (ocr_engine._ocr_page_impl) - cung ham, cung thu tu.
    low = []

    def _try(fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            try:
                from .silent_log import note

                note("picture_text.ocr_lines_checked", e)
            except Exception:  # noqa: BLE001
                pass
            return None

    r = _try(lambda: OE._fix_blocks_digits(lines))
    if r:
        low += [x for x in (r[1] or []) if isinstance(x, str)]
    r = _try(lambda: OE.fix_medical_codes(lines))
    if r:
        low += [x for x in (r[1] or []) if isinstance(x, str)]
    if "vie" in lang.split("+"):
        def _blur():
            sh = OE.page_sharpness(gray)
            if sh is not None and sh < OE.VI_TONE_BLUR_THRESHOLD:
                ed = OE.page_edge_ratio(gray)
                if ed is None or ed < OE.VI_TONE_EDGE_MIN:
                    return OE.flag_ambiguous_tones(lines)
            return []
        low += list(_try(_blur) or [])
        r = _try(lambda: OE.fix_medical_tone_variants(lines))
        if r:
            low += [b for _a, b in r]
        if _try(lambda: OE.flag_vi_context_tones(lines)):
            low += [w.get("text", "") for L in lines for w in L["words"] if w.get("tone_ctx")]
    low += list(_try(lambda: OE.flag_suspicious_chars(lines)) or [])
    for L in lines:
        for w in L["words"]:
            if OE._word_conf_low(w, CONF_MIN):
                low.append(w["text"])
    res = {"blocks": lines, "text": "\n".join(L["text"] for L in lines), "low_conf_words": low, "low_sticky": [],
           "warnings": []}
    # Google Lens (luat B1). Anh qua nho / khong cho phep -> khong gui.
    if ok_lens and min(rgb.size) >= PIC_MIN_LENS_PX:
        try:
            with ocr_lens.image_key(dig):
                res = ocr_lens.apply_lens(rgb, res, src, st, picture=True)
        except Exception as e:  # noqa: BLE001 - lop phu khong bao gio lam mat chu
            if type(e).__name__ == "LensWaitStopped":
                raise  # che do Chi Lens: user bam Dung khi dang cho Lens -> dung dot (khong doc may lang le)
            try:
                from .silent_log import note

                note("picture_text.ocr_lines_checked.lens", e)
            except Exception:  # noqa: BLE001
                pass
            res["lens"] = {"used": False, "why": "error"}
        lz = res.get("lens") or {}
        _WARN["pics"] += 1
        if lz.get("used"):
            # 1.6.8 (3 che do OCR): chu anh = DUNG chu Lens; chi dem chu TO VANG (may thay khac o so/lieu/Hy Lap)
            _WARN["lens_pics"] += 1
            nm = int(lz.get("lens_missed_kept", 0) or 0)
            if nm:  # PICLENS-2: dong chu Lens khong doc -> giu goc + vang (bao 1 lan cho ca file)
                _WARN.setdefault("missed", [0, 0])
                _WARN["missed"][0] += nm
                _WARN["missed"][1] += 1
            n = int(lz.get("flagged", 0) or 0)
            if n and lz.get("layout"):  # 1.6.8.3: vang do luat tren chu Lens, khong phai bo doc may
                _WARN.setdefault("rule", [0, 0])
                _WARN["rule"][0] += n
                _WARN["rule"][1] += 1
            elif n:
                _WARN["diff"][0] += n
                _WARN["diff"][1] += int(lz.get("lens_only_lines", 0) or 0)
                _WARN["diff"][2] += 1
        elif lz.get("why") not in (None, "off", "offline_mode", "unknown_mode", "test_off", "script"):
            w = str(lz.get("why"))
            _WARN["fb"][w] = _WARN["fb"].get(w, 0) + 1
        if res.get("lens_pending"):
            _WARN["pending"] += 1  # Tu dong: anh doc bang may vi Lens loi -> doc lai bang Lens khi dung lai duoc
    fl = src if src and src != "auto" else "auto"

    def _q90():
        from . import ocr_vlm

        return list(ocr_vlm.flag_standard(res["blocks"], fl) or [])

    extra = _try(_q90) or []
    if fl == "auto":
        extra += list(_try(lambda: OE._strict_script_flags(res["blocks"])) or [])
    low = list(res.get("low_conf_words") or []) + extra
    low_set = set(low)
    out = []
    for b in res.get("blocks") or []:
        ws = [w for w in (b.get("words") or []) if str(w.get("text") or "").strip()]
        bb = b.get("bbox")
        if not ws or not bb:
            continue
        lens_seen = bool(b.get("lens_seen") or b.get("lens_only"))
        strong = b.get("_real")
        if strong is None:  # bo loc cu loi -> luat cu tren tu
            strong = any(_conf(w) >= CONF_MIN for w in ws)
        if not strong and not lens_seen:
            continue  # dong toan tu tin cay thap, Lens khong thay chu o day -> net ve / rac (nhu truoc PICLENS)
        txt = OE.join_ocr_words([str(w["text"]) for w in ws])
        if sum(ch.isalpha() for ch in txt) < 2:
            continue
        L = {"text": txt, "bbox": [float(v) for v in bb], "words": [(str(w["text"]), _conf(w)) for w in ws],
             "wd": ws, "lens": lens_seen, "lens_only": bool(b.get("lens_only")), "old_min_conf": b.get("_old_min")}
        dw, whole = _line_doubt_words(L, low_set, src)
        L["doubt_words"] = dw
        L["doubt"] = bool(dw or whole)
        if b.get("keep_orig"):
            # PICLENS-2 (Chi Lens / Tu dong khi Lens doc anh): dong may thay ro la chu nhung Lens KHONG doc -> giu NGUYEN
            # net chu goc + TO VANG (khong dich chu may, khong bo im lang)
            L["keep_orig"] = True
            L["doubt"] = True
            L["doubt_words"] = [str(w["text"]) for w in ws]
        out.append(L)
    out.sort(key=lambda L: (L["bbox"][1], L["bbox"][0]))
    if res.get("lens_pending") or (res.get("lens") or {}).get("why") == "error":
        return out  # ket qua tam (Lens loi) - khong nho: lan sau / luc doc lai thu Lens lai
    if len(_MEMO) >= _MEMO_MAX:
        _MEMO.pop(next(iter(_MEMO)))
    _MEMO[mkey] = copy.deepcopy(out)
    _disk_put(mkey, out)
    return out


def _norm(t):
    import unicodedata

    t = unicodedata.normalize("NFC", str(t or "")).casefold()
    return "".join(ch for ch in t if ch.isalnum())


def is_dst_lang(text, dst):
    """PICON: chu (dong / ca anh) DA LA ngon ngu dich? -> khong dich, khong ve lai (giu net chu goc).
    dst tieng Viet: >= 60% tu la am tiet tieng Viet hop le (bo dau) VA (>= 20% tu co dau HOAC co chu chi tieng Viet
    co: a( a^ d- e^ o^ o+ u+ / dau nang ...). Ngon ngu khac: langdetect (>= 20 ky tu) == dst."""
    import unicodedata

    t = unicodedata.normalize("NFC", str(text or ""))
    d = str(dst or "").lower()
    words = [w for w in "".join(ch if ch.isalpha() else " " for ch in t).split() if len(w) >= 1]
    if not words:
        return False
    if d.startswith("vi"):
        try:
            from .offline_quality import _fold, _is_vi_syllable
        except Exception:  # noqa: BLE001
            return False
        syl = sum(1 for w in words if _is_vi_syllable(w)) / len(words)
        marked = sum(1 for w in words if _fold(w) != w.lower()) / len(words)
        vi_only = any(ch in _VI_ONLY for ch in t.lower())
        if syl >= 0.6 and (marked >= 0.2 or vi_only):
            return True
    try:
        from .translator import detect_language

        code = detect_language(t)
    except Exception:  # noqa: BLE001
        code = None
    return bool(code) and str(code).split("-")[0].lower() == d.split("-")[0]


def _real_words(text):
    """Co tu THAT (>= 3 chu cai, khong phai viet tat in hoa <= 5 ky tu) -> dong giu goc phai to vang."""
    for w in "".join(ch if ch.isalpha() else " " for ch in str(text or "")).split():
        if len(w) >= 3 and not (w.isupper() and len(w) <= 5):
            return True
    return False


def _ink_colour(rgb, bbox):
    import numpy as np

    x0, y0, x1, y1 = (int(round(v)) for v in bbox)
    a = np.asarray(rgb.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))).convert("RGB")).reshape(-1, 3).astype(int)
    if not len(a):
        return (0, 0, 0)
    lum = a.sum(axis=1)
    dark = a[lum <= np.percentile(lum, 15)]
    return tuple(int(v) for v in (dark.mean(axis=0) if len(dark) else (0, 0, 0)))


def _fit(draw, text, box_w, box_h):
    px = int(box_h * 0.95)
    while px >= MIN_PX:
        f = _font(px)
        if f is None:
            return None, 0
        x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=f)
        if x1 - x0 <= box_w and y1 - y0 <= box_h:
            return f, px
        px -= 1
    return None, 0


# ------------------------------------------------------------------ FIX-PC1 (PC 2026-12-04, file that cua user)
# (a) ck1 image11 / u6 image32: OCR doc net ve (te bao ve tay "o O", hat bat mau) thanh "chu" -> o VANG DAC ve de len
#     hinh. Tu nay: dong khong giong chu that (khong co tu >= 3 chu cai; tu 2 chu cai ma tin cay < 90 hoac nam giua net
#     ve) -> KHONG phai chu: khong dich, khong to, khong ghi (dem info['noise_lines']). Vang cho dong NAM TREN HINH (net
#     ve cat qua vien quanh dong) -> KHONG to len anh, ghi ra NGOAI anh (chu thich vang / ghi chu: info['yellow_outside']).
# (b) ck1 image13: anh RGBA DUC (alpha = 255 het) bi coi la anh trong suot -> net chu goc da xoa bi dat alpha 0 ->
#     Word hien 'bong ma' chu goc; chu moi nho hon chu goc (co chu tinh theo khung OCR x 0.95). Tu nay: alpha chi ap khi
#     anh THAT SU trong suot; pixel da xoa nhan alpha cua NEN quanh dong; co chu khop CHIEU CAO NET CHU goc; sau khi xoa
#     con net chu goc (bong ma) -> fallback (anh goc + chu thich vang), khong bao gio de bong ma.
GRAPHIC_RING_INK = 0.03  # ty le muc tren vien quanh dong: > nguong = dong nam giua net ve (do: chu tren nen tron 0.000)
GHOST_MAX = 0.004  # ty le pixel con muc goc trong vung da xoa (truoc khi ve chu moi) -> > nguong = bong ma -> fallback


def _bg_and_ink(a):
    """a: mang RGB int (h, w, 3) -> (mau nen trung vi o vien, mat na muc: lech nen > 60 muc tong 3 kenh / 3 > 20)."""
    import numpy as np

    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    bg = np.median(border, axis=0)
    ink = np.abs(a - bg).sum(axis=2) > 60
    return bg, ink


def on_graphic(rgb, bbox):
    """FIX-PC1: ty le pixel muc tren VIEN quanh khung dong (rong max(3 px, 0.35 x cao dong)). Chu tren nen tron ~0;
    'chu' OCR doc tu net ve / chu nam giua hinh -> net ve cat qua vien -> cao."""
    import numpy as np

    try:
        W, H = rgb.size
        x0, y0, x1, y1 = (float(v) for v in bbox)
        r = max(3, int(round(0.35 * (y1 - y0))))
        X0, Y0 = max(0, int(x0) - r), max(0, int(y0) - r)
        X1, Y1 = min(W, int(x1) + r + 1), min(H, int(y1) + r + 1)
        if X1 - X0 < 3 or Y1 - Y0 < 3:
            return 0.0
        a = np.asarray(rgb.crop((X0, Y0, X1, Y1)).convert("RGB")).astype(int)
        _bg, ink = _bg_and_ink(a)
        inner = np.zeros(ink.shape, bool)
        inner[max(0, int(y0) - Y0):int(y1) - Y0 + 1, max(0, int(x0) - X0):int(x1) - X0 + 1] = True
        ring = ~inner
        return float(ink[ring].mean()) if ring.any() else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def is_text_like(L, rgb=None):
    """FIX-PC1: dong OCR co phai CHU THAT? Co tu >= 3 chu cai -> chu; tu dai nhat 2 chu cai -> chu chi khi moi tu tin
    cay >= 90 va khong nam giua net ve; ngan hon (1 chu cai / chi so-ky hieu) -> khong phai chu (net ve)."""
    import re as _re

    txt = str(L.get("text") or "")
    runs = _re.findall(r"[^\W\d_]+", txt)
    mx = max((len(x) for x in runs), default=0)
    confs = [c for _w, c in (L.get("words") or []) if c is not None]
    cmin = min(confs) if confs else -1
    if mx >= 3:  # tu >= 3 chu cai: LUON coi la chu (khong bao gio bo chu that; nam tren hinh -> vang ngoai anh)
        return True
    if mx < 2:
        return False
    g = on_graphic(rgb, L["bbox"]) if rgb is not None else 0.0
    return cmin >= 90 and g <= GRAPHIC_RING_INK


def _fit_px(f):
    try:
        return int(round(f.size))
    except Exception:  # noqa: BLE001
        return 0


def _ref_px(draw, ref, bh):
    """FIX-PC1: co chu lon nhat ma chu goc (ref) cao <= khung muc bh."""
    px = max(MIN_PX, int(round(bh * 1.6)))
    while px > MIN_PX:
        f = _font(px)
        if f is None:
            return MIN_PX
        rb = draw.textbbox((0, 0), ref, font=f)
        if rb[3] - rb[1] <= bh + 1:
            break
        px -= 1
    return px


def _fit_match(draw, text, x0, y0, x1, y1, a_ink, W, H, orig_text=None, px_ref=None):
    """FIX-PC1 (b): co chu KHOP chu goc: px goc = co chu lon nhat ma CHINH CHU GOC (orig_text, nhu OCR doc) cao <= khung
    OCR (khung muc cua dong goc) -> chu moi cung co voi chu goc. Ban dich rong hon khung -> thu nho dan toi MIN_PX (khong
    vua -> fallback nhu cu); dau tieng Viet duoc tran len/xuong CHI khi phan tran la NEN SACH (a_ink: mat na muc). Tra (font, px, org, khung_ve) hoac (None, 0, None, None)."""
    bw, bh = x1 - x0, y1 - y0
    ref = str(orig_text or "").strip() or text
    px = px_ref or _ref_px(draw, ref, bh)  # co chu cua chu goc
    while px >= MIN_PX:
        f = _font(px)
        if f is None:
            return None, 0, None, None
        tb = draw.textbbox((0, 0), text, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        if tw <= bw + 2 and th <= bh * 1.6:  # rong: KHONG tran ngang (qua dai -> nho dan / fallback nhu cu)
            # canh: trai = trai khung (rong hon khung -> giua khung); DAY dong chu = day khung goc (cung duong co so)
            ox = (x0 - tb[0]) if tw <= bw + 2 else ((x0 + x1) / 2 - tw / 2 - tb[0])
            rb = draw.textbbox((0, 0), ref, font=f)
            oy = y1 - rb[3]  # duong day cua chu goc o co nay = day khung -> chu moi cung duong co so
            nx0, ny0, nx1, ny1 = ox + tb[0], oy + tb[1], ox + tb[2], oy + tb[3]
            if nx0 >= 0 and ny0 >= 0 and nx1 <= W and ny1 <= H:
                ex = [(nx0, ny0, nx1, y0), (nx0, y1, nx1, ny1), (nx0, ny0, x0, ny1), (x1, ny0, nx1, ny1)]
                clean = True
                for a0, b0, a1, b1 in ex:
                    if a1 - a0 < 0.5 or b1 - b0 < 0.5:  # vung tran rong/cao 0 -> khong co gi de kiem
                        continue
                    ia0, ib0, ia1, ib1 = int(a0), int(b0), int(a1 + 0.999), int(b1 + 0.999)
                    if ia1 > ia0 and ib1 > ib0 and a_ink[ib0:ib1, ia0:ia1].any():
                        clean = False
                        break
                if clean:
                    return f, px, (ox, oy), (min(nx0, x0), min(ny0, y0), max(nx1, x1), max(ny1, y1))
        px -= 1
    return None, 0, None, None


def _redraw_cache_key(img_bytes, lines, src, dst, settings, translations=None):
    """S1: khoa nho anh da ve lai theo NOI DUNG anh + dong chu da loc
    (keep_line/dst da ap) + ngon ngu + che do OCR. Anh/dong khac -> khoa
    khac -> ve lai dung. Xuat lai/resume/doi dinh dang: chi lap, 0 luot
    Lens/Google cho hinh nay."""
    import hashlib
    import json as _json
    h = hashlib.sha256(img_bytes)
    h.update(_json.dumps(
        {"src": src, "dst": dst,
         "ocr": (settings or {}).get("ocr_mode"),
         "glossary": (settings or {}).get("glossary"),
         "specialty": (settings or {}).get("specialty"),
         "lines": [[L.get("text"), [round(float(v), 1) for v in L.get("bbox") or ()],
                    bool(L.get("keep_orig")), bool(L.get("doubt"))]
                   for L in lines],
         # Ban dich thuc te nam trong khoa: TM/user-fix doi ban dich thi
         # khong phuc vu anh ve cu (hoi quy dem 16/12 na_picture_text F1).
         "translations": list(translations or [])},
        ensure_ascii=False, sort_keys=True).encode("utf-8", "replace"))
    return h.hexdigest()


def _redraw_cache_get(key):
    try:
        import json as _json
        import os
        from . import config
        d = os.path.join(config.BASE_DIR, "cache", "pic_redraw")
        with open(os.path.join(d, key + ".json"), encoding="utf-8") as fh:
            info = _json.load(fh)
        with open(os.path.join(d, key + ".bin"), "rb") as fh:
            data = fh.read()
        if not data or not isinstance(info, dict):
            return None
        info["size"] = tuple(info.get("size") or ())
        info["yellow_boxes"] = [tuple(x) for x in info.get("yellow_boxes") or ()]
        info["yellow_outside"] = [tuple(x) for x in info.get("yellow_outside") or ()]
        info["from_cache"] = True
        return data, info
    except Exception:  # noqa: BLE001 - nho chi la phu tro
        return None


def _redraw_cache_put(key, data, info, base_key=None):
    try:
        import json as _json
        import os
        from . import config
        d = os.path.join(config.BASE_DIR, "cache", "pic_redraw")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, key + ".bin.tmp"), "wb") as fh:
            fh.write(data)
        os.replace(os.path.join(d, key + ".bin.tmp"), os.path.join(d, key + ".bin"))
        if base_key:
            with open(os.path.join(d, "idx_" + base_key + ".json.tmp"), "w", encoding="utf-8") as fh:
                _json.dump({"key": key}, fh)
            os.replace(os.path.join(d, "idx_" + base_key + ".json.tmp"),
                       os.path.join(d, "idx_" + base_key + ".json"))
        clean = {k: v for k, v in info.items() if k != "from_cache"}
        with open(os.path.join(d, key + ".json.tmp"), "w", encoding="utf-8") as fh:
            _json.dump(clean, fh, ensure_ascii=False, default=list)
        os.replace(os.path.join(d, key + ".json.tmp"), os.path.join(d, key + ".json"))
        # tran 300 MB, don cu nhat (nhu nho Lens)
        files = [(os.path.getmtime(os.path.join(d, f)), os.path.getsize(os.path.join(d, f)),
                  os.path.join(d, f)) for f in os.listdir(d)]
        total = sum(sz for _m, sz, _p in files)
        for _m, sz, fp in sorted(files):
            if total <= 300 * 1024 * 1024:
                break
            try:
                os.remove(fp)
                total -= sz
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass


def _filtered_lines(img_bytes, keep_line=None, dst=None, src="auto", settings=None):
    """S2-b/S1-full: loc dong chu DUNG nhu redraw se dich (mot ham chung).

    Tra (orig, rgb, lines, n_noise) hoac (None, ly_do) voi ly_do
    'khong_co_chu' / 'da_la_ngon_ngu_dich'. redraw va enumerate_lines deu
    di qua day -> tap liet ke truoc == tap redraw thuc su dich, theo cau
    truc, khong phai hai ban loc song song de lech nhau."""
    from PIL import Image

    from . import imageprep

    orig = Image.open(io.BytesIO(img_bytes))
    orig.load()
    rgb = imageprep.load_image(io.BytesIO(img_bytes))  # KS-8: ghep nen trang truoc OCR
    lines = ocr_lines_checked(rgb, src, settings)
    n_noise = len(lines)
    lines = [L for L in lines if is_text_like(L, rgb)]  # FIX-PC1 (a)
    n_noise -= len(lines)
    if keep_line is not None:
        lines = [L for L in lines if keep_line(L)]
    if not lines:
        return None, "khong_co_chu"
    if dst:
        lines = [L for L in lines if not is_dst_lang(L["text"], dst)]
        if not lines:
            return None, "da_la_ngon_ngu_dich"
    return orig, rgb, lines, n_noise


def enumerate_lines(img_bytes, keep_line=None, dst=None, src="auto", settings=None):
    """S2-b/S1-full: cac dong redraw SE gui dich cho hinh nay, liet ke truoc
    de gom lo xuyen hinh/trang hoac dich som trong pha dich.

    Cung _filtered_lines voi redraw; anh da co ban ve lai trong nho ben
    (S1) -> [] (pha ghi chi lap, khong can dich gi). Loi doc (Lens...) ->
    [] va redraw tu xu ly + vang nhu cu; ket qua OCR duoc nho (memo + nho
    Lens ben) nen liet ke truoc KHONG them luot Lens nao so voi redraw."""
    try:
        got = _filtered_lines(img_bytes, keep_line, dst, src, settings)
        if got[0] is None:
            return []
        _orig, _rgb, lines, _n = got
        try:
            _base = _redraw_cache_key(img_bytes, lines, src, dst, settings)
            if _redraw_cache_get(_base) is not None:
                return []
            import json as _json
            import os as _os
            from . import config as _cfg
            with open(_os.path.join(_cfg.BASE_DIR, "cache", "pic_redraw",
                                    "idx_" + _base + ".json"), encoding="utf-8") as _fh:
                _full = _json.load(_fh).get("key")
            if _full and _redraw_cache_get(_full) is not None:
                return []
        except Exception:  # noqa: BLE001
            pass
        return [L["text"] for L in lines if not L.get("keep_orig")]
    except Exception:  # noqa: BLE001 - liet ke chi la toi uu
        return []


def cached_picture_lines(img_bytes, dst=None, src="auto", settings=None):
    """Dong chu trong hinh tu ban doc Lens DA LUU (cache-only).

    Tra (lines, trang_thai): lines = [{'text','bbox'(px),'doubt',
    'keep_orig'}] nhu redraw se dich; trang_thai 'ok' / 'no_cache'
    (chua co ban doc da luu - lop tren giu goc + vang, KHONG bia chu) /
    'no_text' / 'dst_lang'. TUYET DOI khong gui Lens, khong Tesseract:
    chi doc nho Lens tren o qua _lens_only_lines voi _cache_only."""
    import hashlib

    from . import imageprep, ocr_lens

    try:
        rgb = imageprep.load_image(io.BytesIO(img_bytes))
    except Exception:
        return [], "no_text"
    if min(rgb.size) < PIC_MIN_LENS_PX:
        return [], "no_text"
    st = dict(settings or {})
    st["_cache_only"] = True
    st["ocr_lens"] = True
    st["ocr_reader"] = "lens_only"
    dig = hashlib.sha1(rgb.tobytes() + repr(rgb.size).encode()).hexdigest()
    try:
        lines = _lens_only_lines(rgb, src, st, dig)
    except ocr_lens.LensPictureFailed:
        return [], "no_cache"
    except Exception:
        return [], "no_cache"
    if lines is None:
        return [], "no_cache"
    lines = [L for L in lines if is_text_like(L, rgb)]
    if not lines:
        return [], "no_text"
    if dst:
        kept = [L for L in lines if not is_dst_lang(L["text"], dst)]
        if not kept:
            return [], "dst_lang"
        lines = kept
    out = []
    for L in lines:
        out.append({"text": L["text"],
                    "bbox": [float(v) for v in L["bbox"]],
                    "doubt": bool(L.get("doubt")),
                    "keep_orig": bool(L.get("keep_orig")),
                    "img_size": list(rgb.size)})
    return out, "ok"


def cached_lines(path, dst=None, src="auto", settings=None):
    """Chu trong file anh tu ban doc da luu (0 Lens/Google/Tesseract).
    Tra danh sach chu tung dong; chua co ban doc -> []."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception:
        return []
    lines, _state = cached_picture_lines(raw, dst=dst, src=src,
                                         settings=settings)
    return [L["text"] for L in lines]


def redraw(img_bytes, translate_line, needs_review=None, keep_line=None, dst=None, src="auto", settings=None, prefetch_lines=None, line_context=None):
    """Ve ban dich len anh. translate_line(text)->ban dich; needs_review(src, tr)->bool (tuy chon).
    Tra (png_bytes_moi, info) hoac (None, ly_do). info: {'lines','yellow','rule_touch','yellow_boxes'}.
    keep_line(L)->bool (tuy chon, N-B PDF PREP-7): dong tra False -> de NGUYEN (khong xoa, khong ve).
    line_context(idx, L)->context manager (tuy chon, trinh sua 1.6.8.6): mo quanh dich TUNG DONG de
    sua mot cho (occurrence) dung trang/ma doan ap dung duoc cho chu trong hinh; translate_line co the
    nhan (text, idx, L) va tra chuoi hoac (chuoi, {"user_edit": True}) - sua tay xoa vang nghi OCR dong do.
    dst (PICON): ca anh DA LA ngon ngu dich -> (None, "da_la_ngon_ngu_dich"); tung dong da la ngon ngu dich hoac ban
    dich == goc (khong nghi ngo) -> de NGUYEN dong do; moi dong deu nguyen -> (None, "khong_doi").
    Loi bo dich (Google chan / mat mang ...) -> (None, "loi_dich:<Ten>") de lop tren GIU anh + bao + to vang.
    PICLENS: chu doc bang ocr_lines_checked (nhu trang scan + Google Lens khi settings cho phep); dong co tu nghi ngo
    theo luat trang scan (L['doubt']) -> TO VANG."""
    try:
        from PIL import Image, ImageDraw

        from . import imageprep
        from .ocr_inpaint import clean_line_patch

        _got = _filtered_lines(img_bytes, keep_line, dst, src, settings)
        if _got[0] is None:
            return None, _got[1]
        orig, rgb, lines, n_noise = _got
        # 1.6.9.0 (4): doi chieu nhan goc vs ket qua tung dong; dong
        # thieu da vang o duoi + liet ke trang/khung/diem bam o day.
        _fig_outcomes = {}

        def _fig_report(default_status=None, reason_vi=None):
            try:
                import hashlib as _hl1690

                from . import core1690_b as _c1690f

                _ocs = []
                for _L in lines:
                    _oc = dict(_fig_outcomes.get(id(_L)) or {})
                    if not _oc.get("status"):
                        _oc["status"] = default_status or "missing"
                    if reason_vi and _oc["status"] not in (
                            "translated", "translated_yellow", "kept_ok"):
                        _oc.setdefault("reason_vi", reason_vi)
                    _oc.setdefault("translation",
                                   _trs.get(id(_L), ""))
                    _ocs.append(_oc)
                _rep = _c1690f.figure_label_report(
                    lines, _ocs,
                    page=(settings or {}).get("_page_no")
                    or (settings or {}).get("page_no"),
                    image_size=rgb.size,
                    image_key=_hl1690.sha1(img_bytes).hexdigest()[:16])
                _c1690f.record_figure_report(_rep)
                return _rep
            except Exception:  # noqa: BLE001 - bao cao khong lam hong ve
                return None

        has_alpha = _really_transparent(orig)  # FIX-PC1 (b): RGBA duc (alpha 255 het) = anh DUC
        if prefetch_lines is not None:
            # S2: gom lo moi dong chu trong hinh thanh lo day truoc khi dich
            # tung dong (truoc: moi dong 1 request nho ~854 ky tu/luot pha ghi).
            # Chi lay truoc; dich tung dong van kiem tra day du, loi lay truoc
            # thi di duong tung dong nhu cu.
            try:
                prefetch_lines([L["text"] for L in lines if not L.get("keep_orig")])
            except Exception:  # noqa: BLE001
                pass
        # Dich truoc (hit TM sau prefetch = 0 luot Google) de khoa nho anh
        # gom ban dich thuc te; anh da ve voi CUNG ban dich -> lap lai.
        _trs = {}
        _user_edited = set()
        import inspect as _inspect
        try:
            _tl_arity = len(_inspect.signature(translate_line).parameters)
        except (TypeError, ValueError):
            _tl_arity = 1
        for _idx, L in enumerate(lines):
            if L.get("keep_orig"):
                continue
            _ctx = None
            try:
                if line_context is not None:
                    _ctx = line_context(_idx, L)
                    if _ctx is not None:
                        _ctx.__enter__()
                try:
                    _tr = (translate_line(L["text"], _idx, L)
                           if _tl_arity >= 3 else translate_line(L["text"]))
                finally:
                    if _ctx is not None:
                        _ctx.__exit__(None, None, None)
            except Exception as e:  # noqa: BLE001
                _fig_report("failed", "bộ dịch lỗi, giữ gốc + tô vàng")
                return None, f"loi_dich:{type(e).__name__}"
            if isinstance(_tr, tuple) and len(_tr) == 2 \
                    and isinstance(_tr[1], dict):
                if _tr[1].get("user_edit"):
                    _user_edited.add(id(L))
                _tr = _tr[0]
            if not _tr or not str(_tr).strip():
                _fig_report("missing", "bản dịch rỗng, giữ gốc + tô vàng")
                return None, "ban_dich_rong"
            _trs[id(L)] = str(_tr)
        _cache_key = None
        _cache_base = None
        try:
            _cache_base = _redraw_cache_key(img_bytes, lines, src, dst, settings)
            _cache_key = _redraw_cache_key(
                img_bytes, lines, src, dst, settings,
                [_trs.get(id(L)) for L in lines])
            _hit = _redraw_cache_get(_cache_key)
            if _hit is not None:
                # Ban ve da luu: ghi lai bao cao nhan (chong trung) de
                # danh sach thieu van co khi xuat tu ban da dich.
                try:
                    from . import core1690_b as _c1690h
                    _c1690h.record_figure_report(
                        (_hit[1] or {}).get("figure_labels"))
                except Exception:  # noqa: BLE001
                    pass
                return _hit
        except Exception:  # noqa: BLE001
            _cache_key = None
        rule = None
        try:
            from .scan_rules import page_rule_mask

            rule = page_rule_mask(rgb, [])
        except Exception:  # noqa: BLE001 - khong co mat na net ke -> khong danh dau cham net
            rule = None
        out = rgb.copy()
        alpha = orig.convert("RGBA").split()[-1] if has_alpha else None
        dr = ImageDraw.Draw(out)
        info = {"lines": 0, "yellow": 0, "rule_touch": 0, "yellow_boxes": [], "size": rgb.size,
                "noise_lines": n_noise, "yellow_outside": []}
        import numpy as np

        _a_all = np.asarray(rgb.convert("RGB")).astype(int)
        _bg_all, ink_all = _bg_and_ink(_a_all)
        plan = []
        info["same"] = 0
        hl = []
        # FIX-PC1 (b): co chu goc tung dong; cac dong cung co (lech <= 25 % so voi trung vi) -> dung CHUNG co trung vi
        # (phong ve khac phong goc: dau 'Ở' cao lam 1 dong to hon han cac dong khac - mat do tren ck1 image11)
        _pxs = {id(L): _ref_px(dr, L["text"], L["bbox"][3] - L["bbox"][1]) for L in lines}
        _med = sorted(_pxs.values())[len(_pxs) // 2] if _pxs else 0
        for _k, _v in list(_pxs.items()):
            if _med and abs(_v - _med) <= 0.25 * _med:
                _pxs[_k] = min(_v, _med) if _v > _med else _v
        for L in lines:
            if L.get("keep_orig"):
                hl.append(L)  # PICLENS-2: Lens khong doc dong nay -> giu net goc + vang (khong dich chu may)
                _fig_outcomes[id(L)] = {"status": "kept_yellow"}
                continue
            tr = _trs.get(id(L))
            if not tr or not str(tr).strip():
                _fig_report("missing", "bản dịch rỗng, giữ gốc + tô vàng")
                return None, "ban_dich_rong"
            # Sua tay dong nay = user da doi chieu goc -> het vang nghi OCR
            # (vang cham net ke van giu o duoi qua touch).
            _doubt0 = id(L) not in _user_edited and (
                bool(L.get("doubt")) or any(c < DOUBT_CONF for _, c in L["words"]) or bool(
                    needs_review and needs_review(L["text"], tr)))
            if _norm(tr) == _norm(L["text"]):
                # ban dich trung goc -> GIU net chu goc (khong xoa/ve lai). Co tu that (khong phai so/viet tat in hoa)
                # = cho GIU GOC -> to VANG DAC kieu but da quang (nhan mau: nen thanh vang, net chu goc giu nguyen).
                info["same"] += 1
                if _doubt0 or _real_words(L["text"]):
                    hl.append(L)
                    _fig_outcomes[id(L)] = {"status": "same_yellow",
                                            "translation": tr}
                else:
                    _fig_outcomes[id(L)] = {"status": "kept_ok",
                                            "translation": tr}
                continue
            x0, y0, x1, y1 = L["bbox"]
            pad = max(1, int(round(0.1 * (y1 - y0))))  # FIX-PC1 (b): vung xoa gom ca vien khu rang cua net chu
            po = (max(0, x0 - pad), max(0, y0 - pad), min(rgb.width, x1 + pad), min(rgb.height, y1 + pad))
            patch = clean_line_patch(rgb, (x0, y0, x1, y1), po)
            if patch is None:
                _fig_report("failed", "không xoá được nét chữ gốc an toàn, giữ gốc + tô vàng")
                return None, "khong_xoa_duoc_net_chu"  # fallback: giu anh + chu thich vang
            f, px, org_m, box_m = _fit_match(dr, str(tr), x0, y0, x1, y1, ink_all, rgb.width, rgb.height, L["text"],
                                             _pxs.get(id(L)))
            if f is None:
                _fig_report("failed", "bản dịch không vừa khung nhãn, giữ gốc + tô vàng")
                return None, "ban_dich_khong_vua_khung"
            touch = False
            if rule is not None:
                sub = rule[int(y0):int(y1) + 1, int(x0):int(x1) + 1]
                touch = bool(sub.size and (sub > 0).mean() > 0.01)
            doubt = _doubt0
            plan.append((L, str(tr), patch, f, doubt or touch, touch, po, org_m, box_m))
            _fig_outcomes[id(L)] = {
                "status": "translated_yellow" if (doubt or touch)
                else "translated", "translation": str(tr)}
        if not plan and not hl:
            _fig_report()
            return None, "khong_doi"
        # FIX-PC1 (b, mat do ck1 image11): phong ve khac phong goc -> moi dong vua khung o co khac nhau (29..34 px) ->
        # cac dong CUNG CO goc (co chu goc lech <= 25 %) dung CHUNG co nho nhat trong nhom (deu co nhu ban goc)
        _fx = [_pxs.get(id(it[0])) for it in plan]
        _done = [_fit_px(it[3]) for it in plan]
        for k, it in enumerate(plan):
            grp = [_done[j] for j in range(len(plan)) if _fx[j] and _fx[k] and abs(_fx[j] - _fx[k]) <= 0.25 * _fx[k]]
            tgt = min(grp) if grp else _done[k]
            if tgt and _done[k] and tgt < _done[k]:
                L_, tr_ = it[0], it[1]
                x0, y0, x1, y1 = L_["bbox"]
                r_ = _fit_match(dr, tr_, x0, y0, x1, y1, ink_all, rgb.width, rgb.height, L_["text"], tgt)
                if r_[0] is not None:
                    plan[k] = (it[0], it[1], it[2], r_[0], it[4], it[5], it[6], r_[2], r_[3])

        a_orig = np.asarray(alpha).copy() if alpha is not None else None
        for L, tr, patch, f, yellow, touch, po, org_m, box_m in plan:
            x0, y0, x1, y1 = L["bbox"]
            col = _ink_colour(rgb, L["bbox"])
            pimg = Image.open(io.BytesIO(patch[0])).convert("RGB")
            px0, py0 = int(round(po[0])), int(round(po[1]))
            before = np.asarray(out.crop((px0, py0, px0 + pimg.width, py0 + pimg.height))).astype(int)
            out.paste(pimg, (px0, py0))
            # FIX-PC1 (b): kiem BONG MA ngay sau khi xoa (truoc khi ve chu moi): trong khung dong con muc goc (lech nen
            # > 60) -> khong ve (anh goc + chu thich vang o lop tren), khong bao gio de chu goc mo mo sau chu moi
            _aft = np.asarray(out.crop((int(x0), int(y0), int(x1) + 1, int(y1) + 1)).convert("RGB")).astype(int)
            _pa = np.asarray(pimg).astype(int)  # nen CUC BO = trung vi vien vung xoa (nen mau / gradient)
            _bgl = np.median(np.concatenate([_pa[0], _pa[-1], _pa[:, 0], _pa[:, -1]]), axis=0)
            if _aft.size and float((np.abs(_aft - _bgl).sum(axis=2) > 60).mean()) > GHOST_MAX:
                _fig_report("failed", "còn bóng nét chữ gốc sau khi xoá, giữ gốc + tô vàng")
                return None, "khong_xoa_duoc_net_chu"
            if yellow and on_graphic(rgb, L["bbox"]) > GRAPHIC_RING_INK:
                # FIX-PC1 (a): dong nam giua net ve -> KHONG to vang len hinh; vang ghi ra NGOAI anh (chu thich/ghi chu)
                info["yellow_outside"].append((L["text"], tr))
                yellow = False
                # Da dich nhung vang ngoai hinh: van tinh da dich,
                # khong phai nhan thieu.
                _fig_outcomes[id(L)] = {"status": "translated_yellow",
                                        "translation": tr}
            if yellow:  # FIX-PC1: o vang phu CA chu moi (chu moi co the tran khung goc tren nen sach)
                yb = (box_m[0] - 1, box_m[1] - 1, box_m[2] + 1, box_m[3] + 1)
                dr.rectangle(list(yb), fill=(255, 255, 0))
                info["yellow"] += 1
                info["yellow_boxes"].append(yb + (L["text"], tr))
            org = org_m  # FIX-PC1 (b): co chu khop chieu cao net chu goc, day chu = day khung goc
            dr.text(org, tr, font=f, fill=col)
            if alpha is not None:
                # KS-8: anh trong suot - pixel NET CHU GOC (bi xoa) -> trong suot lai; net chu moi -> duc; o vang ->
                # duc ca o; phan khac giu alpha goc (khong de lai hinh chu nhat trang tren nen mau cua trang).
                glyph = Image.new("L", out.size, 0)
                ImageDraw.Draw(glyph).text(org, tr, font=f, fill=255)
                A = np.asarray(alpha).copy()
                ys, xs = slice(py0, py0 + pimg.height), slice(px0, px0 + pimg.width)
                after = np.asarray(pimg).astype(int)
                erased = np.abs(after - before).sum(axis=2) > 30
                sub = A[ys, xs]
                h_, w_ = min(sub.shape[0], erased.shape[0]), min(sub.shape[1], erased.shape[1])
                # FIX-PC1 (b): pixel da xoa nhan alpha cua NEN quanh dong (trung vi pixel khong bi xoa), khong ep 0
                _keep = sub[:h_, :w_][~erased[:h_, :w_]]
                sub[:h_, :w_][erased[:h_, :w_]] = int(np.median(_keep)) if _keep.size else 0
                A[ys, xs] = sub
                A = np.maximum(A, np.asarray(glyph))
                if yellow:
                    yy0, xx0 = max(0, int(y0 - 1)), max(0, int(x0 - 1))
                    A[yy0:int(y1 + 2), xx0:int(x1 + 2)] = 255
                alpha = Image.fromarray(A.astype("uint8"), "L")
            info["lines"] += 1
            info["rule_touch"] += int(touch)
        for L in hl:  # cho giu goc: nen vang dac, net chu goc nguyen (nhan R,G; B = 0)
            if on_graphic(rgb, L["bbox"]) > GRAPHIC_RING_INK:
                info["yellow_outside"].append((L["text"], L["text"]))  # FIX-PC1 (a): khong to len net ve
                info["kept_lines"] = info.get("kept_lines", 0) + 1
                _fig_outcomes.setdefault(id(L), {"status": "yellow_outside"})
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in L["bbox"])
            bx = (max(0, x0 - 1), max(0, y0 - 1), min(out.width, x1 + 2), min(out.height, y1 + 2))
            reg = np.asarray(out.crop(bx).convert("RGB")).copy()
            reg[..., 2] = 0
            out.paste(Image.fromarray(reg, "RGB"), bx[:2])
            if alpha is not None:
                A = np.asarray(alpha).copy()
                A[bx[1]:bx[3], bx[0]:bx[2]] = 255
                alpha = Image.fromarray(A.astype("uint8"), "L")
            info["yellow"] += 1
            info["kept_lines"] = info.get("kept_lines", 0) + 1
            info["yellow_boxes"].append((bx[0], bx[1], bx[2], bx[3], L["text"], L["text"]))
        if a_orig is not None:
            info["alpha_changed_px"] = int((np.asarray(alpha) != a_orig).sum())
        if alpha is not None:
            out = out.convert("RGBA")
            out.putalpha(alpha)
        if out.size != orig.size:
            return None, "kich_thuoc_doi"
        buf = io.BytesIO()
        fmt = (orig.format or "PNG").upper()
        if fmt in ("JPEG", "JPG") and alpha is None:
            out.convert("RGB").save(buf, "JPEG", quality=95)
        elif fmt in ("PNG", "GIF", "BMP", "TIFF"):
            out.save(buf, "PNG" if fmt in ("PNG", "GIF") else fmt)  # GIF -> PNG khong mat mau (ten phan giu nguyen)
        else:
            return None, f"dinh_dang_{fmt}"
        _out_bytes = buf.getvalue()
        # 1.6.9.0 (4): bao cao nhan hinh day du kem ket qua ve.
        _frep = _fig_report()
        if _frep:
            info["figure_labels"] = _frep
        if _cache_key:
            _redraw_cache_put(_cache_key, _out_bytes, info, _cache_base)
        return _out_bytes, info
    except Exception as e:  # noqa: BLE001 - fail soft: anh giu nguyen
        if type(e).__name__ == "LensWaitStopped":
            raise  # che do Chi Lens: user bam Dung khi cho Lens -> dung dot
        try:
            from .silent_log import note

            note("picture_text.redraw", e)
        except Exception:  # noqa: BLE001
            pass
        return None, f"loi:{type(e).__name__}"


def _really_transparent(im):
    """FIX-PC1 (b): anh co kenh alpha VA co it nhat 1 pixel khong duc. RGBA alpha 255 het (ck1 image13) = anh duc."""
    try:
        if not (im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)):
            return False
        lo, _hi = im.convert("RGBA").split()[-1].getextrema()
        return lo < 255
    except Exception:  # noqa: BLE001
        return im.mode in ("RGBA", "LA", "PA")


def split_on_graphic(img_bytes, lines):
    """FIX-PC1 (a): tach dong -> (to vang TRONG anh duoc: chu tren nen tron, phai ghi NGOAI anh: nam giua net ve)."""
    try:
        from . import imageprep

        rgb = imageprep.load_image(io.BytesIO(img_bytes))
        ins, outs = [], []
        for L in lines:
            (outs if on_graphic(rgb, L["bbox"]) > GRAPHIC_RING_INK else ins).append(L)
        return ins, outs
    except Exception:  # noqa: BLE001
        return [], list(lines)


def highlight_lines(img_bytes, lines):
    """PICON: anh GIU NGUYEN (khong ve lai duoc an toan) -> to VANG DAC kieu but da quang cac dong chu goc (nen thanh
    vang, net chu giu nguyen: kenh B = 0 trong khung dong) de cho giu goc khong lan vao anh. Kich thuoc/alpha ngoai
    khung giu nguyen. Loi -> None (anh giu nguyen byte)."""
    try:
        import numpy as np
        from PIL import Image

        orig = Image.open(io.BytesIO(img_bytes))
        orig.load()
        has_alpha = _really_transparent(orig)  # FIX-PC1 (b)
        from . import imageprep

        out = imageprep.load_image(io.BytesIO(img_bytes)).copy()
        alpha = np.asarray(orig.convert("RGBA").split()[-1]).copy() if has_alpha else None
        for L in lines:
            x0, y0, x1, y1 = (int(round(v)) for v in L["bbox"])
            bx = (max(0, x0 - 1), max(0, y0 - 1), min(out.width, x1 + 2), min(out.height, y1 + 2))
            reg = np.asarray(out.crop(bx).convert("RGB")).copy()
            reg[..., 2] = 0
            out.paste(Image.fromarray(reg, "RGB"), bx[:2])
            if alpha is not None:
                alpha[bx[1]:bx[3], bx[0]:bx[2]] = 255
        if alpha is not None:
            out = out.convert("RGBA")
            out.putalpha(Image.fromarray(alpha.astype("uint8"), "L"))
        if out.size != orig.size:
            return None
        buf = io.BytesIO()
        fmt = (orig.format or "PNG").upper()
        if fmt in ("JPEG", "JPG") and alpha is None:
            out.convert("RGB").save(buf, "JPEG", quality=95)
        elif fmt in ("PNG", "GIF", "BMP", "TIFF"):
            out.save(buf, "PNG" if fmt in ("PNG", "GIF") else fmt)
        else:
            return None
        return buf.getvalue()
    except Exception as e:  # noqa: BLE001
        try:
            from .silent_log import note

            note("picture_text.highlight_lines", e)
        except Exception:  # noqa: BLE001
            pass
        return None
