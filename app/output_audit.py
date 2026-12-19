"""Kiem tra sau xuat (audit) cho PDF giu bo cuc - gate cuoi truoc khi giao file.

Y tuong hoc tu VI-Translate (audit_translation.py): mo lai file dich
va kiem tra CAU TRUC - so trang, khung trang, marker cam, span vuot
canvas, anh, doan bi mat. Audit KHONG do chat luong dich (khong biet
ban dich co dung khong), chi bat loi cau truc lam file hong.

Tra ve dict: {"ok": bool, "errors": [...], "warnings": [...], "stats": {...}}
Moi loi: {"code": "E-...", "page": int|None, "detail": str}.
Ma loi: E-PAGE-COUNT, E-RECT, E-MARKER, E-MOJIBAKE, E-OUT-CANVAS,
E-OVERLAP, E-IMAGE-COUNT, E-LOST-BLOCK; FIXP: E-TOFU, E-IMAGE-DAMAGED, E-PROTECTED.
"""

import re

try:
    import pymupdf as fitz  # PyMuPDF (ten moi)
except ImportError:
    import fitz  # PyMuPDF (ten cu)

# Marker cam: placeholder chua khoi phuc / ky tu loi. Khop moi tien to
# placeholder trong app/medical.py SLOT_PREFIXES (C-2: doan chua
# literal '__SD<n>__' dung tien to khac nhu '__SX') + placeholder
# cong thuc '__SDF<n>__' (B-05: truoc day chi co __SDn__ nen
# __SDF0__ rot khoi audit). 'SDF' dung TRUOC 'SD' trong alternation.
FORBIDDEN_MARKERS = [
    (re.compile(r"__(?:SDF|SD|SX|SY|SZ|SQ|SW|SV|SU)\d+__"), "ký tự giữ chỗ __SDn__ chưa khôi phục"),
    (re.compile(r"\{v\d+\}"), "ký tự giữ chỗ {vN} chưa khôi phục"),
    (re.compile(r"<b\d+>"), "ký tự giữ chỗ <bN> chưa khôi phục"),
    (re.compile(r"<s\d+>"), "ký tự giữ chỗ <sN> chưa khôi phục"),
    (re.compile(r"\x00"), "ky tu NUL (U+0000)"),
    (re.compile(r"\ufffd"), "ky tu thay the (U+FFFD)"),
]
# Mojibake kinh dien: UTF-8 bi doc nham thanh cp1252. Chi bat cum dac
# trung (tranh false positive voi chu Viet dung co A/A~: "PHAN", "Am").
MOJIBAKE_RES = [
    (re.compile(r"â€[”œ™¦¨‹›]"), "cụm ký tự lỗi mã 'â€…'"),
    (re.compile(r"Ã©|Ã¨|Ã¬|Ã²|Ã¹|Ã§|Ã´"), "cụm ký tự lỗi mã 'Ã…'"),
    (re.compile(r"â€™|â€œ|â€˜|â€¦"), "cụm ký tự lỗi mã dấu trích dẫn"),
    (re.compile(r"Â©|Â®"), "cụm ký tự lỗi mã 'Â©/Â®'"),
]


def _effective_images(page):
    """Cac muc anh HIEU DUNG (nhin thay) cua trang: bo muc chi la
    soft-mask (/SMask) cua mot anh khac. Sach that (Chapel 15/12): trang
    goc liet ke ca mask thanh 1 muc Resources rieng (watermark + hinh
    co mask = 3 muc tho), trang dung lai sau apply_redactions chi liet
    ke anh chinh (2 muc, mask chi con qua /SMask) - dem tho thi bao
    E-IMAGE-COUNT gia, chot do-no-harm giu goc ca trang du ban dich co
    san. Mask khong phai anh nhin thay rieng; mat anh chinh/watermark
    that van lam giam so hieu dung -> van bao. Loi doc -> dem tho nhu cu."""
    try:
        infos = page.get_images(full=True)
    except Exception:
        return []
    try:
        smasks = {i[1] for i in infos if len(i) > 1 and i[1]}
        if not smasks:
            return list(infos)
        return [i for i in infos if i[0] not in smasks]
    except Exception:
        return list(infos)


def _count_full_page_images(page):
    """So anh phu gan het trang (lop nen cua OCR-overlay tren trang
    scan: overlay_ocr_page chen lai anh trang da render). Anh nay la
    co y, khong phai anh bi them/mat."""
    try:
        pw, ph = page.rect.width, page.rect.height
        page_area = max(pw * ph, 1)
        n = 0
        for img in _effective_images(page):
            try:
                rects = page.get_image_rects(img[0])
            except Exception:
                continue
            for r in rects:
                if (r.width * r.height) / page_area >= 0.95:
                    n += 1
                    break
        return n
    except Exception:
        return 0


def _visible_spans(spans):
    """Bo span VO HINH (alpha 0: lop chu tim kiem/sao chep tren trang scan) -
    khong the chong len chu khac (fix45 p3c: E-OVERLAP bao nham o bang
    interior_200 - lop vo hinh '6.0-16.0 g/L' nam trong khung gop ca hang
    'IgG huyết thanh' + 'Thấp trong CVID')."""
    return [s for s in spans if s.get("alpha", 255) != 0 and s.get("text", "").strip()]


def _bbox_of(spans):
    return (
        min(s["bbox"][0] for s in spans),
        min(s["bbox"][1] for s in spans),
        max(s["bbox"][2] for s in spans),
        max(s["bbox"][3] for s in spans),
    )


def _text_blocks(page):
    """Cac block text NHIN THAY (bbox, text) cua 1 trang, bo block rong."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        sp = _visible_spans([s for ln in b["lines"] for s in ln["spans"]])
        t = "".join(s["text"] for s in sp).strip()
        if t:
            out.append((_bbox_of(sp), t))
    return out


def _text_block_lines(page):
    """Nhu _text_blocks nhung kem bbox tung DONG cua block: [(bbox, text, [line_bbox...])].
    FIXP (REALBOOK 2026-11-28): bbox block cua PyMuPDF la HOP cac dong - o trang dich no co
    the gom nhan hinh goc ('AK', 'SCID') voi dong dich ben canh thanh 1 block rong ->
    bbox block 'chong' block khac du KHONG dong nao de len nhau (bao nham E-OVERLAP, giu
    goc ca trang sach that 2 cot). Chong that = co DONG giao DONG."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        sp = _visible_spans([s for ln in b["lines"] for s in ln["spans"]])
        t = "".join(s["text"] for s in sp).strip()
        if not t:
            continue
        lbs = []
        for ln in b["lines"]:
            lsp = _visible_spans(ln["spans"])
            if "".join(s["text"] for s in lsp).strip():
                lbs.append(_bbox_of(lsp))
        out.append((_bbox_of(sp), t, lbs))
    return out


def _lines_cross(la, lb):
    """Co cap dong (1 cua moi block) giao nhau vuot nguong chong (25% rong + 35% cao)?"""
    for a in la:
        for b in lb:
            wf, hf = _overlap_frac(a, b)
            if wf > 0.25 and hf > 0.35:
                return True
    return False


def _text_lines(page):
    """Cac dong text NHIN THAY (bbox, text) cua 1 trang, bo dong rong."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            sp = _visible_spans(ln["spans"])
            t = "".join(s["text"] for s in sp).strip()
            if t:
                out.append((_bbox_of(sp), t))
    return out


def _overlap_frac(a, b):
    """Ty le giao nhau theo chieu rong/cao so voi block NHO hon.
    Tra ve (w_frac, h_frac), 0.0 neu khong giao."""
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0, 0.0
    w = min(a[2] - a[0], b[2] - b[0])
    h = min(a[3] - a[1], b[3] - b[1])
    if w <= 0 or h <= 0:
        return 0.0, 0.0
    return (x1 - x0) / w, (y1 - y0) / h


def _centers_close(a, b, tol=3.0):
    ax = (a[0] + a[2]) / 2
    ay = (a[1] + a[3]) / 2
    bx = (b[0] + b[2]) / 2
    by = (b[1] + b[3]) / 2
    return abs(ax - bx) <= tol and abs(ay - by) <= tol


def _norm_txt(t):
    return " ".join((t or "").split()).casefold()


def _nonspace(t):
    return sum(1 for c in t or "" if not c.isspace())


def _is_cjk_char(c):
    o = ord(c)
    return (
        0x3040 <= o <= 0x30FF
        or 0x3400 <= o <= 0x4DBF
        or 0x4E00 <= o <= 0x9FFF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


def _group_block_indices(blocks):
    """Nhu _group_blocks nhung tra chi so block (S4c can trang thai tung
    block goc theo chi so on dinh qua cac vong dung lai)."""
    order = sorted(range(len(blocks)), key=lambda i: (round(blocks[i][0][0] / 12), blocks[i][0][1]))
    groups = []
    for i in order:
        bb = blocks[i][0]
        placed = False
        for grp in groups:
            last = blocks[grp[-1]][0]
            h = max(1.0, last[3] - last[1])
            gap = bb[1] - last[3]
            wmin = max(1.0, min(bb[2] - bb[0], last[2] - last[0]))
            xo = min(bb[2], last[2]) - max(bb[0], last[0])
            if -0.5 * h <= gap <= 0.6 * h and xo >= 0.5 * wmin and abs(bb[0] - last[0]) <= 12:
                grp.append(i)
                placed = True
                break
        if not placed:
            groups.append([i])
    return groups


def _group_blocks(blocks):
    """Gom block text goc thanh DOAN: cac block lien ke theo chieu doc,
    cung cot (giao nhau >= 50% chieu rong block hep hon, le trai lech
    <= 12pt), khoang cach doc <= 0.6 x chieu cao dong. Trang PDF that hay
    xuat moi dong thanh 1 block (real_book p1: 13 block cho 1 doan)."""
    return [[blocks[i] for i in grp] for grp in _group_block_indices(blocks)]


def _dst_blocks_lines(page):
    """Mot lan doc get_text('dict') lay ca block+dong dich (ket qua va
    thu tu giong het _text_block_lines + _text_lines tach roi)."""
    blocks, lines = [], []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        sp = _visible_spans([s for ln in b["lines"] for s in ln["spans"]])
        t = "".join(s["text"] for s in sp).strip()
        lbs = []
        for ln in b["lines"]:
            lsp = _visible_spans(ln["spans"])
            lt = "".join(s["text"] for s in lsp).strip()
            if lt:
                lb = _bbox_of(lsp)
                lbs.append(lb)
                lines.append((lb, lt))
        if t:
            blocks.append((_bbox_of(sp), t, lbs))
    return blocks, lines


# --- S4c: kiem lai chi khoi thay doi + khoi ke (xem audit_page_recheck) ---

def _rects_intersect(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _in_zone(bbox, zone):
    return any(_rects_intersect(bbox, z) for z in zone)


def _item_key(item):
    """Khoa nhan dien block/dong dich: khung + chu. Khoi khong doi qua
    dung lai giu nguyen khoa; khoi bi sua/di cho thi khoa bien mat."""
    bb = item[0]
    return (tuple(round(float(v), 2) for v in bb), item[1])


def _candidate_pairs(n, zone_idx):
    """Cap (i<j) co it nhat 1 dau trong vung thay doi, theo thu tu i,j
    nhu vong day du. Cap ca hai dau ngoai vung khong the doi ket qua
    (noi dung ngoai vung thay doi giong het ban da audit) - loi cu cua
    chung duoc mang theo co kiem chung khoa, khong kiem lai O(n^2)."""
    pairs = set()
    for i in zone_idx:
        for j in range(n):
            if j != i:
                pairs.add((i, j) if i < j else (j, i))
    return sorted(pairs)


def _carried_pairs(records, items, zone):
    """Loi chong lan cu duoc mang theo chi khi CA HAI khoi con nguyen
    het (khoa con trong ban dich moi, dem theo so luong) va khong khoi
    nao cham vung thay doi. Khoi da sua/di cho -> bo, cap moi (neu co)
    do vong kiem theo vung bat."""
    from collections import Counter

    avail = Counter(_item_key(it) for it in items)
    kept = []
    for ki, kj, err in records or ():
        if _in_zone(ki[0], zone) or _in_zone(kj[0], zone):
            continue
        need_i = 2 if ki == kj else 1
        if avail.get(ki, 0) < need_i or avail.get(kj, 0) < 1:
            continue
        avail[ki] -= need_i
        if ki != kj:
            avail[kj] -= 1
        kept.append((ki, kj, err))
    return kept


def _norm_rects(rects):
    return tuple(tuple(round(float(v), 2) for v in r) for r in (rects or ()))


def _recheck_sig(pno, prot_rects, redrawn, patches_by_page, all_overlaps=True):
    # all_overlaps trong chu ky: trang thai ghi o che do dung-o-loi-dau
    # thieu loi xa de mang theo, khong duoc dung cho recheck.
    return (pno, _norm_rects(prot_rects), _norm_rects(redrawn),
            int((patches_by_page or {}).get(pno, 0)), bool(all_overlaps))


def _group_covered(grp, src_blocks, dst_lines):
    """Doan goc (nhieu block) co du ban dich trong vung cua doan khong.
    So ky tu (khong dem khoang trang) cua cac dong dich KHAC chu goc nam
    trong vung doan >= 30% so ky tu cac dong goc KHONG con nguyen o dich
    (CJK: 15% - chu CJK gon hon chu Latin nhieu). Dong goc duoc giu
    nguyen (ban goc) khong tinh o ca 2 ve -> doan A giu nguyen + doan B
    mat het trong cung vung van bi bat."""
    x0 = min(b[0][0] for b in grp) - 2
    y0 = min(b[0][1] for b in grp) - 2
    x1 = max(b[0][2] for b in grp) + 2
    y1 = max(b[0][3] for b in grp) + 14
    src_norm = {_norm_txt(t) for _, t in src_blocks}
    dst_norm = {_norm_txt(t) for _, t in dst_lines}
    num = 0
    cjk = 0
    for bb, t in dst_lines:
        cx = (bb[0] + bb[2]) / 2
        cy = (bb[1] + bb[3]) / 2
        if not (x0 <= cx <= x1 and y0 <= cy <= y1):
            continue
        if _norm_txt(t) in src_norm:
            continue
        num += _nonspace(t)
        cjk += sum(1 for c in t if _is_cjk_char(c))
    den = sum(_nonspace(t) for _, t in grp if _norm_txt(t) not in dst_norm)
    if den <= 0:
        return True
    ratio = 0.15 if num and cjk >= 0.3 * num else 0.30
    return num >= ratio * den


# FIXP (DO NO HARM, user 2026-11-28 18:56): nguong pixel. Do that tren bo doi
# chung (final/FIXP/REPORT_FIXP.md): trang dich dung -> 0 pixel doi ngoai khung
# chu goc; nhan dich tran ra che hinh -> hang tram pixel. 72 dpi: 1 px = 1 pt^2.
DNH_PIX_DIFF = 40  # chenh lech kenh mau toi thieu de tinh 1 pixel "doi"
DNH_PIX_MIN = 30  # >= 30 pt^2 doi (vd o 6x5 pt) moi tinh la hong hinh
DNH_TEXT_MARGIN = 1.5  # pt quanh khung chu goc (chu goc duoc thay bang ban dich)


def _cached(cache, key, fn):
    """S4a: chi cache phia GOC (khong bao gio doi trong vong dung lai).
    cache None -> tinh thang nhu cu. Ket qua audit phai giong het."""
    if cache is None:
        return fn()
    if key not in cache:
        cache[key] = fn()
    return cache[key]


def _changed_px(sp, dp, rect, masks, where=False, src_cache=None):
    """So pixel (72 dpi) DOI giua trang goc va trang dich trong rect, bo qua
    cac vung masks (khung chu goc). Loi render -> None (nguoi goi bo qua).
    where=True: tra (so pixel, khung pt bao vung pixel doi | None) - chot giu-goc
    THEO KHOI can biet khoi nao cham vung doi (FIXP, luat user 21:47/21:54)."""
    import numpy as np

    # FIXEYE F2: chu thich danh dau vang (highlight / ghi chu cua app) KHONG phai noi dung trang
    _rk = ("src_pix", round(rect.x0, 1), round(rect.y0, 1),
           round(rect.x1, 1), round(rect.y1, 1))
    a = _cached(src_cache, _rk,
                lambda: sp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False))
    b = dp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
    h, w = min(a.h, b.h), min(a.w, b.w)
    if h <= 0 or w <= 0:
        return (0, None) if where else 0
    A = np.frombuffer(a.samples, np.uint8).reshape(a.h, a.w, a.n)[:h, :w, :3].astype(np.int16)
    B = np.frombuffer(b.samples, np.uint8).reshape(b.h, b.w, b.n)[:h, :w, :3].astype(np.int16)
    keep = np.ones((h, w), bool)
    for t in masks:
        t2 = t & rect
        if t2.is_empty:
            continue
        x0, y0 = max(0, int(t2.x0 - rect.x0)), max(0, int(t2.y0 - rect.y0))
        x1, y1 = int(np.ceil(t2.x1 - rect.x0)), int(np.ceil(t2.y1 - rect.y0))
        keep[y0:y1, x0:x1] = False
    ch = (np.abs(A - B).max(axis=2) > DNH_PIX_DIFF) & keep
    n = int(ch.sum())
    if not where:
        return n
    if not n:
        return 0, None
    ys, xs = np.nonzero(ch)
    sx, sy = rect.width / max(w, 1), rect.height / max(h, 1)
    return n, (rect.x0 + xs.min() * sx, rect.y0 + ys.min() * sy,
               rect.x0 + (xs.max() + 1) * sx, rect.y0 + (ys.max() + 1) * sy)


def _src_text_masks(sp):
    out = []
    for b in sp.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            for s in ln["spans"]:
                if s.get("text", "").strip():
                    m = DNH_TEXT_MARGIN
                    out.append(fitz.Rect(s["bbox"]) + (-m, -m, m, m))
    return out


def _tofu_count(page, trace=None):
    """So ky tu (khong phai khoang trang) ve bang glyph 0 (.notdef = o vuong
    'tofu') tren trang."""
    n = 0
    for t in (page.get_texttrace() if trace is None else trace):
        if t.get("type", 0) != 0 or t.get("opacity", 1) == 0:
            continue
        for c in t.get("chars") or ():
            if c[1] == 0 and not chr(c[0]).isspace():
                n += 1
    return n


def _tofu_rects(page, trace=None):
    """Khung tung ky tu ve bang glyph 0 (o vuong) tren trang."""
    out = []
    for t in (page.get_texttrace() if trace is None else trace):
        if t.get("type", 0) != 0 or t.get("opacity", 1) == 0:
            continue
        for c in t.get("chars") or ():
            if c[1] == 0 and not chr(c[0]).isspace() and len(c) > 3:
                out.append(tuple(c[3]))
    return out


def _scan_tiled(sp):
    """True = trang KHONG co chu that (chi lop chu vo hinh / khong chu), khong net ve, va cac
    anh (>= 400 pt2) ghep lai phu >= 95% trang = trang scan (1 anh hoac nhieu dai/o). Loi -> False."""
    try:
        if _visible_spans([s for b in sp.get_text("dict")["blocks"] if b.get("type") == 0
                           for ln in b["lines"] for s in ln["spans"] if s.get("text", "").strip()]):
            return False
        if sp.get_drawings():
            return False
        W, H, N = sp.rect.width, sp.rect.height, 64
        if W <= 0 or H <= 0:
            return False
        cov = [[False] * N for _ in range(N)]
        for im in sp.get_image_info():
            r = fitz.Rect(im["bbox"]) & sp.rect
            if r.is_empty or r.get_area() < 400:
                continue
            for gy in range(int(r.y0 / H * N), min(N, int(r.y1 / H * N + 0.999))):
                for gx in range(int(r.x0 / W * N), min(N, int(r.x1 / W * N + 0.999))):
                    cov[gy][gx] = True
        return sum(map(sum, cov)) >= 0.95 * N * N
    except Exception:  # noqa: BLE001
        return False


def _dnh_extra_checks(sp, dp, pno, errors, prot_rects=None, all_found=False, redrawn=None, src_cache=None,
                      scope_zone=None, state_in=None, state_out=None, dst_trace=None, full_dst=None):
    """FIXP: kiem tra them de chot 'do no harm' (khong raise):
    E-TOFU (ky tu ve bang o vuong .notdef MOI so voi goc), E-IMAGE-DAMAGED (anh
    khong phu ca trang bi doi pixel NGOAI khung chu goc = chu dich / nen trang de
    len hinh), E-PROTECTED (vung hinh/cong thuc duoc bao ve bi doi pixel).
    S4c (scope_zone): tofu van kiem toan trang O(n) tren trace da co; pixel
    chi render lai anh/vung bao ve cham vung thay doi, loi pixel o xa mang
    theo tu state_in (vung do khong doi thi pixel doi khong the doi)."""
    scoped = scope_zone is not None and state_in is not None
    try:
        nt_d = _tofu_count(dp, dst_trace)
        nt_s = (state_in["src_tofu"] if scoped else
                _cached(src_cache, "tofu_count", lambda: _tofu_count(sp)))
        if state_out is not None:
            state_out["src_tofu"] = nt_s
            state_out["src_tofu_rects"] = (
                state_in["src_tofu_rects"] if scoped else
                _cached(src_cache, "tofu_rects", lambda: _tofu_rects(sp)))
        if nt_d and nt_d > nt_s:
            e = {"code": "E-TOFU", "page": pno + 1, "detail": f"{nt_d} ky tu khong co trong font (hien o vuong)"}
            if all_found:
                # o vuong MOI (khong trung vi tri o vuong co san o goc) -> khoanh khoi
                src_t = [fitz.Rect(r) for r in (
                    state_in["src_tofu_rects"] if scoped else
                    _cached(src_cache, "tofu_rects", lambda: _tofu_rects(sp)))]
                rs = [r for r in _tofu_rects(dp, dst_trace)
                      if not any(abs(fitz.Rect(r).x0 - q.x0) < 1 and abs(fitz.Rect(r).y0 - q.y0) < 1 for q in src_t)]
                if rs:
                    e["rects"] = rs
            errors.append(e)
    except Exception:  # noqa: BLE001 - ban PyMuPDF khong co texttrace -> bo qua
        if state_out is not None:
            state_out.setdefault("src_tofu", 0)
            state_out.setdefault("src_tofu_rects", [])
    masks = None
    img_records = []
    try:
        pa = max(sp.rect.width * sp.rect.height, 1.0)
        seen = []
        # Trang scan da qua OCR-overlay voi NEN RENDER LAI (overlay_ocr_page chen 1 anh phu
        # ca trang khi anh scan khong phu kin trang, vd anh 3:4 tren trang A4 = 94%): anh
        # scan chinh (>= 50% trang) CHINH LA trang sach - chu dich viet len no la co y, vien
        # chu bi lay mau lai -> KHONG phai "hinh bi hong" (giong luat anh >= 95% o duoi).
        # Truoc day: ca trang scan bi giu goc (E-IMAGE-DAMAGED, 'nocand') du dich dung (CI
        # wintest #1 test_e2e). Hinh/cong thuc trong trang scan van duoc bao ve qua prot_rects
        # (E-PROTECTED) va vung OCR hong.
        full_s = (state_in["full_imgs_src"] if scoped else
                  _cached(src_cache, "full_imgs", lambda: _count_full_page_images(sp)))
        rerendered = (full_dst if full_dst is not None
                      else _count_full_page_images(dp)) > full_s
        # Trang scan GHEP tu NHIEU dai/o anh (may scan hay luu 1 trang = 12-20 dai JPEG; do that
        # bia sach that cua user 1.pdf: 20 dai): moi dai < 95% trang nhung CA BO dai chinh la trang
        # sach -> cung khong phai "hinh minh hoa" (truoc day: moi doan dich cham dai -> giu goc, 0%
        # dich - tests/test_pdf_size P7).
        tiled = (state_in["scan_tiled"] if scoped else
                 _cached(src_cache, "scan_tiled", lambda: _scan_tiled(sp)))
        if scoped:
            img_rects = [tuple(r) for r in state_in["src_image_rects"]]
        else:
            img_rects = []
            for im in _cached(src_cache, "image_info", lambda: sp.get_image_info()):
                r = fitz.Rect(im["bbox"]) & sp.rect
                img_rects.append(tuple(r))
        if state_out is not None:
            state_out["full_imgs_src"] = full_s
            state_out["scan_tiled"] = tiled
            state_out["rerendered"] = rerendered
            state_out["src_image_rects"] = img_rects
        # S4c: co rerendered doi giua 2 vong -> tap anh duoc mien kiem doi
        # theo, khong mang theo duoc nua: kiem pixel lai toan bo anh.
        img_scoped = scoped and rerendered == state_in.get("rerendered")
        if img_scoped:
            for rect, err in state_in.get("image_damaged") or ():
                if not _in_zone(rect, scope_zone):
                    img_records.append((tuple(rect), err))
                    errors.append(dict(err))
        for rt in img_rects:
            r = fitz.Rect(rt)
            if r.is_empty or r.get_area() / pa >= 0.95 or r.get_area() < 400:
                continue
            if tiled or (rerendered and r.get_area() / pa >= 0.5):
                continue
            if any(abs(r.x0 - q.x0) < 0.5 and abs(r.y0 - q.y0) < 0.5 and abs(r.x1 - q.x1) < 0.5
                   and abs(r.y1 - q.y1) < 0.5 for q in seen):
                continue
            seen.append(r)
            if any(abs(r.x0 - q[0]) < 1 and abs(r.y0 - q[1]) < 1 and abs(r.x1 - q[2]) < 1 and abs(r.y1 - q[3]) < 1
                   for q in redrawn or ()):
                continue  # N-B (1.6.8 PREP-7): hinh app CO Y ve ban dich len (picture_text_redraw) - khong phai hong
            if img_scoped and not _in_zone(tuple(r), scope_zone):
                continue  # S4c: anh xa vung thay doi - loi cu (neu co) da mang theo o tren
            if masks is None:
                masks = _cached(src_cache, "masks", lambda: _src_text_masks(sp))
            n, where = _changed_px(sp, dp, r, masks, where=True, src_cache=src_cache)
            if n >= DNH_PIX_MIN:
                e = {"code": "E-IMAGE-DAMAGED", "page": pno + 1,
                     "detail": f"hinh {tuple(round(v) for v in r)} bi doi {n} pt2 ngoai khung chu goc"}
                if all_found and where:
                    e["rects"] = [where]
                errors.append(e)
                img_records.append((tuple(r), dict(e)))
                if not all_found:
                    break
    except Exception:  # noqa: BLE001
        if state_out is not None:
            state_out.setdefault("full_imgs_src", 0)
            state_out.setdefault("scan_tiled", False)
            state_out.setdefault("rerendered", False)
            state_out.setdefault("src_image_rects", [])
    if state_out is not None:
        state_out["image_damaged"] = img_records
    prot_records = []
    try:
        if scoped:
            for rect, err in state_in.get("prot_damaged") or ():
                if not _in_zone(rect, scope_zone):
                    prot_records.append((tuple(rect), err))
                    errors.append(dict(err))
        for r in prot_rects or ():
            r = fitz.Rect(r) & sp.rect
            if r.is_empty:
                continue
            if scoped and not _in_zone(tuple(r), scope_zone):
                continue  # S4c: vung bao ve xa vung thay doi - loi cu da mang theo
            n, where = _changed_px(sp, dp, r, (), where=True, src_cache=src_cache)
            if n >= DNH_PIX_MIN:
                e = {"code": "E-PROTECTED", "page": pno + 1,
                     "detail": f"vung bao ve {tuple(round(v) for v in r)} bi viet de {n} pt2"}
                if all_found and where:
                    e["rects"] = [where]
                errors.append(e)
                prot_records.append((tuple(r), dict(e)))
                if not all_found:
                    break
    except Exception:  # noqa: BLE001
        pass
    if state_out is not None:
        state_out["prot_damaged"] = prot_records

def audit_page(sp, dp, pno, patches_by_page=None, stats=None, prot_rects=None, all_overlaps=False, redrawn=None, src_cache=None, recheck_state=None):
    """Audit day du 1 trang. recheck_state (dict, tuy chon): ghi trang
    thai de vong dung lai sau dung audit_page_recheck (S4c) thay vi
    audit lai toan trang. Khong truyen -> hanh vi y het truoc S4c."""
    from . import stage_timing as _st  # S10 chi do
    with _st.stage("recheck"):
        return _audit_page_impl(sp, dp, pno, patches_by_page, stats,
                                prot_rects, all_overlaps, redrawn, src_cache,
                                state_out=recheck_state)


_RECHECK_STATE_KEYS = (
    "sig", "src_blocks", "src_lines", "src_pairs", "src_lpairs",
    "groups_idx", "src_out", "block_pairs", "line_pairs", "lost_status",
    "dst_norms", "src_tofu", "src_tofu_rects", "scan_tiled",
    "full_imgs_src", "src_image_rects", "rerendered", "image_damaged",
    "prot_damaged",
)


def audit_page_recheck(sp, dp, pno, changed_rects, prev_state,
                       patches_by_page=None, stats=None, prot_rects=None,
                       redrawn=None, src_cache=None, neighbor_margin=24.0):
    """S4c: kiem lai sau dung lai CHI khoi thay doi + khoi ke, tra
    (errors, warnings, new_state) tuong duong audit_page(all_overlaps=
    True) day du tren cung trang dich (cung ma loi).

    Dieu kien nguoi goi phai dam bao (khong dam bao duoc thi dung
    audit_page day du): prev_state la trang thai tu audit day du (hoac
    recheck truoc) cua CUNG trang goc sp va ban dich TRUOC khi dung
    lai, cung prot_rects/redrawn/patches; changed_rects bao phu moi
    noi dung khac nhau giua ban dich cu va moi (ca vi tri cu lan moi
    cua khoi bi sua/di chuyen/xoa); ngoai changed_rects ban dich moi
    giong het ban cu. Vung kiem = changed_rects mo rong neighbor_margin
    pt moi phia (khoi ke): cap chong lan co 1 dau cham vung, khoi goc
    cham vung (mat doan), anh/vung bao ve cham vung (pixel) deu kiem
    lai; kiem toan trang re O(n) (khung trang, so anh, marker/mojibake,
    tran canvas, tofu) van chay day du; loi o xa chi mang theo khi khoi
    lien quan con nguyen het. Khoi goc tung duoc mien nho chu con o noi
    khac (exempt) hoac tung mat doan luon kiem lai (chu o vung thay doi
    co the bien mat/xuat hien lam doi ket qua o xa).

    prev_state thieu/khong khop, changed_rects None, hoac vung thay doi
    phu > 70% trang -> tu audit day du (new_state["mode"] cho biet
    duong nao da chay: "scoped" / "full-fallback")."""
    from . import stage_timing as _st  # S10 chi do
    with _st.stage("recheck"):
        new_state = {}
        ok = (
            isinstance(prev_state, dict)
            and changed_rects is not None
            and all(k in prev_state for k in _RECHECK_STATE_KEYS)
            and prev_state.get("sig") == _recheck_sig(
                pno, prot_rects, redrawn, patches_by_page)
            and len(prev_state.get("lost_status") or ())
            == len(prev_state.get("src_blocks") or ())
        )
        zone = []
        if ok:
            m = float(neighbor_margin)
            for r in changed_rects:
                r = fitz.Rect(r)
                if not r.is_empty:
                    zone.append((r.x0 - m, r.y0 - m, r.x1 + m, r.y1 + m))
            page_area = max(sp.rect.width * sp.rect.height, 1.0)
            zone_area = sum(max(0.0, z[2] - z[0]) * max(0.0, z[3] - z[1])
                            for z in zone)
            ok = zone_area <= 0.7 * page_area
        if not ok:
            errs, warns = _audit_page_impl(
                sp, dp, pno, patches_by_page, stats, prot_rects, True,
                redrawn, src_cache, state_out=new_state)
            new_state["mode"] = "full-fallback"
            return errs, warns, new_state
        errs, warns = _audit_page_impl(
            sp, dp, pno, patches_by_page, stats, prot_rects, True,
            redrawn, src_cache, scope_zone=zone, state_in=prev_state,
            state_out=new_state)
        new_state["mode"] = "scoped"
        return errs, warns, new_state


def _audit_page_impl(sp, dp, pno, patches_by_page=None, stats=None, prot_rects=None, all_overlaps=False, redrawn=None, src_cache=None, scope_zone=None, state_in=None, state_out=None):
    """Kiem tra 1 trang dich dp so voi trang goc sp (pno 0-based). Tra ve
    (errors, warnings) - dung chung cho audit_layout_pdf (ca file) va chot
    giu-nguyen-ban-goc tung trang (FIXP, pdf_translate._dnh_page_gate).
    prot_rects: vung bao ve (hinh/cong thuc, toa do pt) KHONG duoc doi pixel.
    all_overlaps: bao MOI cap chong (kem "rects") thay vi dung o cap dau - chot giu-goc
    THEO KHOI can biet het cac dong hong de chi giu goc dung cac khoi do.
    S4c: scope_zone+state_in (chi qua audit_page_recheck, all_overlaps=True)
    kiem lai khoi thay doi + ke; state_out ghi trang thai cho vong sau."""
    errors, warnings = [], []
    if stats is None:
        stats = {"images_src": 0, "images_dst": 0, "markers": []}
    scoped = scope_zone is not None and state_in is not None
    if state_out is not None:
        state_out.clear()
        state_out["sig"] = _recheck_sig(pno, prot_rects, redrawn, patches_by_page, all_overlaps)
        state_out["mode"] = "scoped" if scoped else "full"
    if (
        abs(sp.rect.width - dp.rect.width) > 0.01
        or abs(sp.rect.height - dp.rect.height) > 0.01
    ):
        errors.append(
            {
                "code": "E-RECT",
                "page": pno + 1,
                "detail": f"khung trang doi: goc {sp.rect} -> xuat {dp.rect}",
            }
        )
    # Dem anh HIEU DUNG (bo muc chi la soft-mask - xem _effective_images):
    # dem tho bao mat anh gia tren sach co watermark + SMask (Chapel).
    si, di = len(_effective_images(sp)), len(_effective_images(dp))
    stats["images_src"] += si
    stats["images_dst"] += di
    full_dst = _count_full_page_images(dp)
    if si != di:
        # Trang scan: overlay chen lai anh trang (full-page) lam
        # nen - so anh tang la co y, khong phai loi. Chi bao khi
        # anh THEM khong phai full-page, hoac anh BI MAT.
        extra = di - si
        # fix45: anh va nen da xoa chu (inpaint) dat dung tren dong
        # da dich la co y - so luong do pdf_translate dem tung trang.
        full = full_dst + int(
            (patches_by_page or {}).get(pno, 0)
        )
        if extra < 0 or extra > full:
            errors.append(
                {
                    "code": "E-IMAGE-COUNT",
                    "page": pno + 1,
                    "detail": f"so anh hieu dung doi: goc {si} -> xuat {di} "
                              f"(tho {len(sp.get_images(full=True))} -> "
                              f"{len(dp.get_images(full=True))})",
                }
            )
        elif extra > 0:
            warnings.append(
                {
                    "code": "W-IMAGE-OVERLAY",
                    "page": pno + 1,
                    "detail": f"them {extra} anh full-page (lop nen OCR-overlay)",
                }
            )
    # Du lieu phia goc: S4c lay tu trang thai vong truoc (khong trich lai);
    # day du thi qua src_cache S4a nhu cu. Cap chong san o goc cung cache.
    if scoped:
        src_blocks = state_in["src_blocks"]
        src_lines = state_in["src_lines"]
        src_pairs = state_in["src_pairs"]
        src_lpairs = state_in["src_lpairs"]
        groups_idx = state_in["groups_idx"]
    else:
        src_blocks = _cached(src_cache, "src_blocks", lambda: _text_blocks(sp))
        src_lines = _cached(src_cache, "src_lines", lambda: _text_lines(sp))

        def _src_pairs_of(items):
            out = []
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    wf, hf = _overlap_frac(items[i][0], items[j][0])
                    if wf > 0.2 and hf > 0.3:
                        out.append((items[i][0], items[j][0]))
            return out

        src_pairs = _cached(src_cache, "src_pairs", lambda: _src_pairs_of(src_blocks))
        src_lpairs = _cached(src_cache, "src_lpairs", lambda: _src_pairs_of(src_lines))
        groups_idx = _cached(src_cache, "groups_idx",
                             lambda: _group_block_indices(src_blocks))
    if state_out is not None:
        state_out["src_blocks"] = src_blocks
        state_out["src_lines"] = src_lines
        state_out["src_pairs"] = src_pairs
        state_out["src_lpairs"] = src_lpairs
        state_out["groups_idx"] = groups_idx
    dst_blocks, dst_lines = _dst_blocks_lines(dp)
    dtext = dp.get_text("text")

    def _rx_rects(rx):
        # FIXP (luat user 21:47): dong nao chua ky tu rac -> khoanh khoi (khong co -> chia doi)
        if not all_overlaps:
            return {}
        rs = [tuple(bb) for bb, t in dst_lines if rx.search(t)]
        return {"rects": rs} if rs else {}

    for rx, label in FORBIDDEN_MARKERS:
        if rx.search(dtext):
            errors.append(
                {"code": "E-MARKER", "page": pno + 1, "detail": f"con sot {label}", **_rx_rects(rx)}
            )
            stats["markers"].append(label)
    for rx, label in MOJIBAKE_RES:
        if rx.search(dtext):
            errors.append(
                {"code": "E-MOJIBAKE", "page": pno + 1, "detail": f"nghi mojibake: {label}", **_rx_rects(rx)}
            )

    # Span vuot canvas. QUAN TRONG: get_text("dict") CAT text
    # ngoai trang (CropBox) nen khong thay duoc span vuot -
    # dung get_texttrace() (trace cap thap, khong cat) de bat
    # ca span viet ra ngoai canvas. Neu khong co trace thi
    # dung dict nhu cu (van bat duoc span lech trong trang).
    # Chi bao span MOI o dich (goc da vuot san thi khong phai
    # loi dich). S4c van kiem toan trang muc nay (O(n) tren trace,
    # khoi thay doi tran ra xa van bat) va dung chung trace cho tofu.
    def _trace_spans(page):
        try:
            return [t for t in page.get_texttrace() if t.get("type") == 0]
        except Exception:
            return []

    def _out_canvas(page, trace):
        out = []
        for t in trace:
            x0, y0, x1, y1 = t["bbox"]
            if (
                x0 < -0.5
                or y0 < -0.5
                or x1 > page.rect.width + 0.5
                or y1 > page.rect.height + 0.5
            ):
                out.append(t)
        return out

    def _dict_out_canvas(page):
        out = []
        for b in page.get_text("dict")["blocks"]:
            if b["type"] != 0:
                continue
            for ln in b["lines"]:
                for s in ln["spans"]:
                    x0, y0, x1, y1 = s["bbox"]
                    if (
                        x0 < -0.5
                        or y0 < -0.5
                        or x1 > page.rect.width + 0.5
                        or y1 > page.rect.height + 0.5
                    ):
                        out.append({"bbox": tuple(s["bbox"]), "chars": []})
        return out

    if scoped:
        src_out = [tuple(b) for b in state_in["src_out"]]
    else:
        src_out = [tuple(t["bbox"]) for t in
                   (_out_canvas(sp, _trace_spans(sp)) or _dict_out_canvas(sp))]
    if state_out is not None:
        state_out["src_out"] = src_out
    dst_trace = _trace_spans(dp)
    dst_out = _out_canvas(dp, dst_trace) or _dict_out_canvas(dp)
    for t in dst_out:
        x0, y0, x1, y1 = t["bbox"]
        preexisting = any(
            abs(x0 - a[0]) <= 2
            and abs(y0 - a[1]) <= 2
            and abs(x1 - a[2]) <= 2
            and abs(y1 - a[3]) <= 2
            for a in src_out
        )
        if preexisting:
            continue
        chars = t.get("chars") or []
        bad = "".join(chr(c[0]) for c in chars)[:40] if chars else "?"
        errors.append(
            {
                "code": "E-OUT-CANVAS",
                "page": pno + 1,
                "detail": f"span vuot bien trang: '{bad}...'",
                "rects": [tuple(t["bbox"])],
            }
        )
        if not all_overlaps:
            break
    # B-04: KHONG break o day - truoc day dung o loi dau
    # tien nen cac trang sau khong duoc kiem tra nua
    # (E-LOST-BLOCK p2 + E-OUT-CANVAS p3 bien mat).
    # Chong lan MOI (so voi goc): chi bao cap block giao nhau
    # >25% rong + >35% cao ma o goc khong co cap tuong ung.
    # S4c: chi xet cap co 1 dau cham vung thay doi (ke ca khoi ke bi
    # khoi thay doi de len); cap xa mang theo loi cu co kiem chung khoa.
    def _overlap_pass(items, src_ps, kind, state_key):
        if scoped:
            zone_idx = {i for i, it in enumerate(items)
                        if _in_zone(it[0], scope_zone)}
            pairs = _candidate_pairs(len(items), zone_idx)
        else:
            pairs = ((i, j) for i in range(len(items))
                     for j in range(i + 1, len(items)))
        records = []
        for i, j in pairs:
            wf, hf = _overlap_frac(items[i][0], items[j][0])
            if wf <= 0.25 or hf <= 0.35:
                continue
            if kind == "block" and not _lines_cross(items[i][2], items[j][2]):
                continue  # FIXP: chi bbox HOP giao nhau, khong dong nao de len dong nao
            pre = any(
                (
                    _centers_close(items[i][0], a)
                    and _centers_close(items[j][0], b)
                )
                or (
                    _centers_close(items[i][0], b)
                    and _centers_close(items[j][0], a)
                )
                for a, b in src_ps
            )
            if not pre:
                e = {
                    "code": "E-OVERLAP",
                    "page": pno + 1,
                    "detail": (
                        f"2 {kind} dich chong nhau: '{items[i][1][:30]}' / "
                        f"'{items[j][1][:30]}'"
                    ),
                    "rects": [tuple(items[i][0]), tuple(items[j][0])],
                }
                errors.append(e)
                records.append((_item_key(items[i]), _item_key(items[j]),
                                dict(e)))
                if not all_overlaps:
                    break
        if scoped:
            carried = _carried_pairs(state_in.get(state_key), items,
                                     scope_zone)
            for _ki, _kj, err in carried:
                errors.append(dict(err))
            records = carried + records
        if state_out is not None:
            state_out[state_key] = records

    _overlap_pass(dst_blocks, src_pairs, "block", "block_pairs")
    # B-13: chong lan TRONG CUNG block - kiem tra cap-block chi
    # thay 2 block khac nhau; 2 dong viet de len nhau trong
    # cung 1 block (vd: dong dich tran xuong dong duoi) thi
    # nam chung 1 block nen thoat. Kiem tra them cap dong voi
    # cung nguong + mien tru co san o goc.
    _overlap_pass(dst_lines, src_lpairs, "dong", "line_pairs")
    # Doan bi mat: vung text goc khong con chu nao o dich.
    # fix45 prov (bao dong gia that, real_book p1 2026-11-24): doan
    # nhieu dong DA DICH nhung ban dich ngan/nen dong hon nen KET
    # THUC CAO HON doan goc -> 2 dong cuoi cua doan goc khong con
    # chu ben duoi -> E-LOST-BLOCK gia -> trang loi_kiem_chung.
    # Nay khop theo NOI DUNG + DOAN (khong theo vi tri ket thuc):
    # dong goc khong con chu tai cho chi la "mat" khi (1) chu goc
    # khong con o dau tren trang dich, VA (2) doan goc chua no
    # (cac dong lien ke cung cot) khong co du ban dich trong vung
    # cua doan. Khong bao gio bao it hon cach cu o doan 1 dong.
    # S4c: trang thai tung block goc (present/exempt/covered/lost) ghi
    # lai; vong sau chi kiem lai block cham vung, block exempt/lost
    # (chu o noi khac trong vung thay doi co the mat/xuat hien), va
    # block covered khi vung doan cham vung thay doi hoac tap dong dich
    # doi dung chu cua doan. Block present/covered o xa giu nguyen
    # trang thai (vung cua chung khong doi thi ket qua khong doi).
    dst_page_norm = _norm_txt(dtext)
    dst_norms = {_norm_txt(t) for _bb, t in dst_lines}
    dst_norm_diff = (dst_norms ^ state_in["dst_norms"]) if scoped else set()
    prev_status = state_in["lost_status"] if scoped else None
    status = [None] * len(src_blocks)
    cover_cache = {}
    for gi, gidx in enumerate(groups_idx):
        grp = [src_blocks[i] for i in gidx]
        grp_region = (
            min(b[0][0] for b in grp) - 2, min(b[0][1] for b in grp) - 2,
            max(b[0][2] for b in grp) + 2, max(b[0][3] for b in grp) + 14)
        grp_norm_changed = scoped and any(
            _norm_txt(src_blocks[i][1]) in dst_norm_diff for i in gidx)
        for idx in gidx:
            bbox, stext = src_blocks[idx]
            if scoped:
                prev = prev_status[idx]
                rect2_bb = (bbox[0] - 2, bbox[1] - 2,
                            bbox[2] + 2, bbox[3] + 14)
                recompute = (
                    _in_zone(rect2_bb, scope_zone)
                    or prev in ("exempt", "lost")
                    or (prev == "covered"
                        and (_in_zone(grp_region, scope_zone)
                             or grp_norm_changed))
                )
                if not recompute:
                    status[idx] = prev
                    continue
            rect = fitz.Rect(bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2)
            if dp.get_text("text", clip=rect).strip():
                status[idx] = "present"
                continue
            rect2 = fitz.Rect(bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 14)
            if dp.get_text("text", clip=rect2).strip():
                status[idx] = "present"
                continue
            ns = _norm_txt(stext)
            if ns and len(ns) >= 8 and ns in dst_page_norm:
                status[idx] = "exempt"  # chu goc con nguyen tren trang (giu ban goc / doi cho)
                continue
            if len(grp) > 1:
                if gi not in cover_cache:
                    cover_cache[gi] = _group_covered(grp, src_blocks, dst_lines)
                if cover_cache[gi]:
                    status[idx] = "covered"
                    continue
            status[idx] = "lost"
            errors.append(
                {
                    "code": "E-LOST-BLOCK",
                    "page": pno + 1,
                    "detail": f"doan goc bien mat khoi file dich: '{stext[:40]}...'",
                    "rects": [tuple(bbox)],
                }
            )
    if state_out is not None:
        state_out["lost_status"] = status
        state_out["dst_norms"] = dst_norms
    _dnh_extra_checks(sp, dp, pno, errors, prot_rects, all_found=all_overlaps, redrawn=redrawn, src_cache=src_cache,
                      scope_zone=scope_zone if scoped else None,
                      state_in=state_in if scoped else None,
                      state_out=state_out, dst_trace=dst_trace,
                      full_dst=full_dst)
    return errors, warnings

def _page_fingerprint(page, deep_images=True):
    """Van tay trang chep nguyen/tai dung (S6 + 1.6.8.7 MAJOR-5).

    Ban cu trich span + net ve + GIAI MA PIXEL tung anh: do Roitt
    578 trang, audit trang ngoai khoang ton ~100 s chi de bam van
    tay 1152 trang. Ban nay bam luong noi dung trang (toan tu chu/
    net ve/mau/vi tri - MuPDF giu nguyen byte khi chep trang/trich
    trang nho, da do tren Roitt p1/2/36/72/73/80/88/89/200), font
    (loai/ten/ma hoa), anh (khung + byte luong tho, khong giai ma),
    chu thich va link. Lech van tay -> audit day du nhu cu."""
    import hashlib
    h = hashlib.sha256()
    h.update(("%.2f,%.2f,%d|" % (page.rect.width, page.rect.height,
                                  page.rotation)).encode())
    try:
        h.update(page.read_contents() or b"")
    except Exception:  # noqa: BLE001
        h.update(b"C?")
    try:
        for _f in page.get_fonts(full=True):
            h.update(("F%s|" % "|".join(str(x) for x in _f[1:6])
                      ).encode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        h.update(b"F?")
    try:
        for img in _effective_images(page):
            if deep_images:
                for r in page.get_image_rects(img[0]):
                    h.update(("I%.1f,%.1f,%.1f,%.1f|" % (r.x0, r.y0, r.x1, r.y1)).encode())
            # shallow: get_image_rects phan tich lai luong noi dung tung
            # anh (~9,5 s/578 trang, do 1.6.8.8); vi tri anh nam trong
            # luong noi dung da bam o tren.
            if deep_images:
                try:
                    h.update(hashlib.sha256(
                        page.parent.xref_stream_raw(img[0]) or b"").digest())
                except Exception:  # noqa: BLE001
                    h.update(b"P?")
            else:
                # Trang ngoai khoang chep nguyen ca cum: luong noi dung
                # (da bam o tren) + khung/kich thuoc anh du bat lech lap
                # rap; bam byte anh tho 562 trang x2 la phan lon kiem
                # cuoi 21,5 s khi xuat 16/578 trang (do 1.6.8.8).
                h.update(("M%s|" % "|".join(
                    str(x) for x in img[2:6])).encode())
    except Exception:  # noqa: BLE001
        h.update(b"I?")
    try:
        for _a in (page.annots() or []):
            _r = _a.rect
            _info = _a.info or {}
            h.update(("A%s|%.1f,%.1f,%.1f,%.1f|%s|%s|" % (
                _a.type, _r.x0, _r.y0, _r.x1, _r.y1,
                _info.get("content") or "", _info.get("title") or "")
            ).encode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        h.update(b"A?")
    try:
        for _lk in page.get_links() or []:
            _r = _lk.get("from")
            h.update(("L%s|%s|%s|%.1f,%.1f,%.1f,%.1f|" % (
                _lk.get("kind"), _lk.get("page"), _lk.get("uri") or "",
                _r.x0, _r.y0, _r.x1, _r.y1)).encode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        h.update(b"L?")
    return h.hexdigest()


def _link_audit1695(src, dst, fix_links=False):
    """1.6.9.5 lane A: kiem dich link noi bo + muc luc sau xuat.
    Cung so trang -> anh xa dong nhat; dich sai/mat duoc sua AN
    TOAN khi fix_links (chi tren file tam truoc khi giao): dich
    dung lay tu ban goc theo anh xa, khong doan dich khac, khong
    bia muc luc/link goc da hong. Khac so trang -> chi liet ke
    dich hong ngoai khoang, khong sua (chua biet anh xa trang).
    Tra (stats_dict, warnings_list); khong bao gio nem loi."""
    stats = {"links_checked": 0, "links_fixed": 0,
             "link_issues": [], "link_summary_vi": ""}
    warns = []
    try:
        from .core1695_a import check_doc_links

        if len(src) != len(dst):
            rep = check_doc_links(
                dst, dst, {i: i for i in range(1, len(dst) + 1)})
        else:
            mapping = {i: i for i in range(1, len(src) + 1)}
            rep = check_doc_links(src, dst, mapping)
            if fix_links and rep["issues"]:
                fixed = 0
                # Muc luc: giu cap + tieu de da dich cua ban xuat,
                # chi dat lai trang dich theo ban goc khi dich goc
                # hop le; muc thieu/thua khong bia, de liet ke.
                try:
                    s_toc, d_toc = src.get_toc() or [], \
                        dst.get_toc() or []
                    if len(s_toc) == len(d_toc) and d_toc:
                        new_toc, changed = [], 0
                        for (_sl, _st, sp), (dl, dt, dp) in zip(
                                s_toc, d_toc):
                            want = int(sp) if 1 <= int(sp) \
                                <= len(dst) else int(dp)
                            new_toc.append([int(dl), str(dt), want])
                            changed += want != int(dp)
                        if changed:
                            dst.set_toc(new_toc)
                            fixed += changed
                except Exception:  # noqa: BLE001
                    pass
                # Link noi bo: ghep theo thu tu trong tung trang
                # (cung cach check_links), sua dich sai, chen link
                # mat khi khung trang goc/xuat khop nhau.
                for pno in range(len(src)):
                    try:
                        s_links = [l for l in
                                   src[pno].get_links() or []
                                   if l.get("kind") in (1, 4)]
                        d_links = [l for l in
                                   dst[pno].get_links() or []
                                   if l.get("kind") in (1, 4)]
                        same_rect = src[pno].rect == dst[pno].rect
                        for i, sl in enumerate(s_links):
                            tgt = sl.get("page")
                            if not isinstance(tgt, int) or not (
                                    0 <= tgt < len(dst)):
                                continue  # dich goc hong: liet ke
                            if i < len(d_links):
                                dl = d_links[i]
                                if dl.get("page") != tgt and \
                                        dl.get("xref"):
                                    nl = {"kind": 1,
                                          "xref": dl["xref"],
                                          "from": dl["from"],
                                          "page": tgt,
                                          "to": sl.get("to") or
                                          fitz.Point(0, 0)}
                                    dst[pno].update_link(nl)
                                    fixed += 1
                            elif same_rect:
                                dst[pno].insert_link({
                                    "kind": 1, "from": sl["from"],
                                    "page": tgt,
                                    "to": sl.get("to") or
                                    fitz.Point(0, 0)})
                                fixed += 1
                    except Exception:  # noqa: BLE001
                        continue
                if fixed:
                    try:
                        dst.saveIncr()
                        stats["links_fixed"] = fixed
                    except Exception:  # noqa: BLE001
                        stats["links_fixed"] = 0
                    rep = check_doc_links(src, dst, mapping)
        stats["links_checked"] = rep.get("checked") or 0
        stats["link_issues"] = rep.get("issues") or []
        stats["link_summary_vi"] = rep.get("summary_vi") or ""
        for it in stats["link_issues"]:
            # outline_wrong_page da co E-TOC bao o tren, khong trung.
            if it.get("kind") == "outline_wrong_page":
                continue
            warns.append({"code": "E-LINK",
                          "page": it.get("from_page"),
                          "detail": it.get("reason_vi") or
                          it.get("kind") or ""})
    except Exception:  # noqa: BLE001 - audit khong bao gio hong vi link
        pass
    return stats, warns


def audit_layout_pdf(src_path, dst_path, patches_by_page=None, redrawn_by_page=None, skip_pages=None, untouched_pages=None, fix_links=False):
    from . import stage_timing as _st  # S10 chi do (long recheck ben trong)
    with _st.stage("final_check"):
        return _audit_layout_pdf_impl(src_path, dst_path, patches_by_page,
                                      redrawn_by_page, skip_pages, untouched_pages,
                                      fix_links=fix_links)


def _audit_layout_pdf_impl(src_path, dst_path, patches_by_page=None, redrawn_by_page=None, skip_pages=None, untouched_pages=None, fix_links=False):
    """Kiem tra file dich (dst) so voi file goc (src).
    Khong raise - tra ve bao cao de nguoi goi quyet dinh (gate fail
    thi van luu file nhung bao ro, theo triet ly 'partial' cua VI)."""
    errors, warnings = [], []
    stats = {"pages_src": 0, "pages_dst": 0, "images_src": 0, "images_dst": 0, "markers": []}
    try:
        src = fitz.open(src_path)
        dst = fitz.open(dst_path)
    except Exception as e:
        return {
            "ok": False,
            "errors": [
                {"code": "E-OPEN", "page": None, "detail": f"khong mo duoc file de audit: {e}"}
            ],
            "warnings": warnings,
            "stats": stats,
        }
    try:
        stats["pages_src"] = len(src)
        stats["pages_dst"] = len(dst)
        if len(dst) != len(src):
            errors.append(
                {
                    "code": "E-PAGE-COUNT",
                    "page": None,
                    "detail": f"so trang xuat {len(dst)} != goc {len(src)}",
                }
            )
        # Muc luc: tieu de duoc dich nen khong so nguyen van; cau truc
        # (cap + trang dich) phai giu, tieu de khong rong (kiem toan dem).
        try:
            _toc_s = [(int(t[0]), int(t[2])) for t in (src.get_toc() or [])]
            _toc_d = [(int(t[0]), int(t[2])) for t in (dst.get_toc() or [])]
            _toc_titles_ok = all(str(t[1] or "").strip()
                                 for t in (dst.get_toc() or []))
            if _toc_s != _toc_d or not _toc_titles_ok:
                errors.append({"code": "E-TOC", "page": None,
                               "detail": "cau truc muc luc (cap/trang) lech ban goc hoac tieu de rong"})
        except Exception:  # noqa: BLE001
            pass
        # 1.6.9.5: dich link noi bo + muc luc (liet ke dich hong;
        # fix_links chi bat o file tam truoc khi giao).
        _lk_stats, _lk_warns = _link_audit1695(
            src, dst, fix_links=fix_links)
        stats.update(_lk_stats)
        warnings.extend(_lk_warns)
        skip = set(skip_pages or ())  # 1.6.8.3 X4: trang da kiem o chot tung trang (pdf_translate._dnh_page_gate)
        untouched = set(untouched_pages or ())  # S6: trang ngoai khoang, chep nguyen ca cum
        stats["pages_skipped_checked"] = 0
        stats["pages_skipped_untouched"] = 0
        stats["pages_untouched_rechecked"] = 0
        for pno in range(min(len(src), len(dst))):
            if pno in skip:
                stats["pages_skipped_checked"] += 1
                continue
            if pno in untouched:
                # S6: chi so van tay re; giong het goc -> bo audit day du
                # (day la cho ton 82,2s Chapel: 368 trang khong dung toi).
                # Lech (sua len/hong sau lap) -> audit day du trang do.
                try:
                    same = _page_fingerprint(src[pno], deep_images=False) == _page_fingerprint(dst[pno], deep_images=False)
                except Exception:  # noqa: BLE001
                    same = False
                if same:
                    stats["pages_skipped_untouched"] += 1
                    continue
                stats["pages_untouched_rechecked"] += 1
            _e, _w = audit_page(src[pno], dst[pno], pno, patches_by_page, stats,
                                redrawn=(redrawn_by_page or {}).get(str(pno + 1)))
            errors.extend(_e)
            warnings.extend(_w)
        return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}
    finally:
        try:
            src.close()
        except Exception:
            pass
        try:
            dst.close()
        except Exception:
            pass
