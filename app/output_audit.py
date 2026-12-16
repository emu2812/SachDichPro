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


def _group_blocks(blocks):
    """Gom block text goc thanh DOAN: cac block lien ke theo chieu doc,
    cung cot (giao nhau >= 50% chieu rong block hep hon, le trai lech
    <= 12pt), khoang cach doc <= 0.6 x chieu cao dong. Trang PDF that hay
    xuat moi dong thanh 1 block (real_book p1: 13 block cho 1 doan)."""
    order = sorted(range(len(blocks)), key=lambda i: (round(blocks[i][0][0] / 12), blocks[i][0][1]))
    groups = []
    for i in order:
        bb = blocks[i][0]
        placed = False
        for grp in groups:
            last = grp[-1][0]
            h = max(1.0, last[3] - last[1])
            gap = bb[1] - last[3]
            wmin = max(1.0, min(bb[2] - bb[0], last[2] - last[0]))
            xo = min(bb[2], last[2]) - max(bb[0], last[0])
            if -0.5 * h <= gap <= 0.6 * h and xo >= 0.5 * wmin and abs(bb[0] - last[0]) <= 12:
                grp.append(blocks[i])
                placed = True
                break
        if not placed:
            groups.append([blocks[i]])
    return groups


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


def _changed_px(sp, dp, rect, masks, where=False):
    """So pixel (72 dpi) DOI giua trang goc va trang dich trong rect, bo qua
    cac vung masks (khung chu goc). Loi render -> None (nguoi goi bo qua).
    where=True: tra (so pixel, khung pt bao vung pixel doi | None) - chot giu-goc
    THEO KHOI can biet khoi nao cham vung doi (FIXP, luat user 21:47/21:54)."""
    import numpy as np

    # FIXEYE F2: chu thich danh dau vang (highlight / ghi chu cua app) KHONG phai noi dung trang
    a = sp.get_pixmap(clip=rect, dpi=72, alpha=False, annots=False)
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


def _tofu_count(page):
    """So ky tu (khong phai khoang trang) ve bang glyph 0 (.notdef = o vuong
    'tofu') tren trang."""
    n = 0
    for t in page.get_texttrace():
        if t.get("type", 0) != 0 or t.get("opacity", 1) == 0:
            continue
        for c in t.get("chars") or ():
            if c[1] == 0 and not chr(c[0]).isspace():
                n += 1
    return n


def _tofu_rects(page):
    """Khung tung ky tu ve bang glyph 0 (o vuong) tren trang."""
    out = []
    for t in page.get_texttrace():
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


def _dnh_extra_checks(sp, dp, pno, errors, prot_rects=None, all_found=False, redrawn=None):
    """FIXP: kiem tra them de chot 'do no harm' (khong raise):
    E-TOFU (ky tu ve bang o vuong .notdef MOI so voi goc), E-IMAGE-DAMAGED (anh
    khong phu ca trang bi doi pixel NGOAI khung chu goc = chu dich / nen trang de
    len hinh), E-PROTECTED (vung hinh/cong thuc duoc bao ve bi doi pixel)."""
    try:
        nt_d = _tofu_count(dp)
        if nt_d and nt_d > _tofu_count(sp):
            e = {"code": "E-TOFU", "page": pno + 1, "detail": f"{nt_d} ky tu khong co trong font (hien o vuong)"}
            if all_found:
                # o vuong MOI (khong trung vi tri o vuong co san o goc) -> khoanh khoi
                src_t = [fitz.Rect(r) for r in _tofu_rects(sp)]
                rs = [r for r in _tofu_rects(dp)
                      if not any(abs(fitz.Rect(r).x0 - q.x0) < 1 and abs(fitz.Rect(r).y0 - q.y0) < 1 for q in src_t)]
                if rs:
                    e["rects"] = rs
            errors.append(e)
    except Exception:  # noqa: BLE001 - ban PyMuPDF khong co texttrace -> bo qua
        pass
    masks = None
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
        rerendered = _count_full_page_images(dp) > _count_full_page_images(sp)
        # Trang scan GHEP tu NHIEU dai/o anh (may scan hay luu 1 trang = 12-20 dai JPEG; do that
        # bia sach that cua user 1.pdf: 20 dai): moi dai < 95% trang nhung CA BO dai chinh la trang
        # sach -> cung khong phai "hinh minh hoa" (truoc day: moi doan dich cham dai -> giu goc, 0%
        # dich - tests/test_pdf_size P7).
        tiled = _scan_tiled(sp)
        for im in sp.get_image_info():
            r = fitz.Rect(im["bbox"]) & sp.rect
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
            if masks is None:
                masks = _src_text_masks(sp)
            n, where = _changed_px(sp, dp, r, masks, where=True)
            if n >= DNH_PIX_MIN:
                e = {"code": "E-IMAGE-DAMAGED", "page": pno + 1,
                     "detail": f"hinh {tuple(round(v) for v in r)} bi doi {n} pt2 ngoai khung chu goc"}
                if all_found and where:
                    e["rects"] = [where]
                errors.append(e)
                if not all_found:
                    break
    except Exception:  # noqa: BLE001
        pass
    try:
        for r in prot_rects or ():
            r = fitz.Rect(r) & sp.rect
            if r.is_empty:
                continue
            n, where = _changed_px(sp, dp, r, (), where=True)
            if n >= DNH_PIX_MIN:
                e = {"code": "E-PROTECTED", "page": pno + 1,
                     "detail": f"vung bao ve {tuple(round(v) for v in r)} bi viet de {n} pt2"}
                if all_found and where:
                    e["rects"] = [where]
                errors.append(e)
                if not all_found:
                    break
    except Exception:  # noqa: BLE001
        pass


def audit_page(sp, dp, pno, patches_by_page=None, stats=None, prot_rects=None, all_overlaps=False, redrawn=None):
    """Kiem tra 1 trang dich dp so voi trang goc sp (pno 0-based). Tra ve
    (errors, warnings) - dung chung cho audit_layout_pdf (ca file) va chot
    giu-nguyen-ban-goc tung trang (FIXP, pdf_translate._dnh_page_gate).
    prot_rects: vung bao ve (hinh/cong thuc, toa do pt) KHONG duoc doi pixel.
    all_overlaps: bao MOI cap chong (kem "rects") thay vi dung o cap dau - chot giu-goc
    THEO KHOI can biet het cac dong hong de chi giu goc dung cac khoi do."""
    errors, warnings = [], []
    if stats is None:
        stats = {"images_src": 0, "images_dst": 0, "markers": []}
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
    if si != di:
        # Trang scan: overlay chen lai anh trang (full-page) lam
        # nen - so anh tang la co y, khong phai loi. Chi bao khi
        # anh THEM khong phai full-page, hoac anh BI MAT.
        extra = di - si
        # fix45: anh va nen da xoa chu (inpaint) dat dung tren dong
        # da dich la co y - so luong do pdf_translate dem tung trang.
        full = _count_full_page_images(dp) + int(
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
    dtext = dp.get_text("text")
    _dl = None

    def _rx_rects(rx):
        # FIXP (luat user 21:47): dong nao chua ky tu rac -> khoanh khoi (khong co -> chia doi)
        nonlocal _dl
        if not all_overlaps:
            return {}
        if _dl is None:
            _dl = _text_lines(dp)
        rs = [tuple(bb) for bb, t in _dl if rx.search(t)]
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
    # loi dich).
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

    src_out = _out_canvas(sp, _trace_spans(sp)) or _dict_out_canvas(sp)
    dst_out = _out_canvas(dp, _trace_spans(dp)) or _dict_out_canvas(dp)
    bad = None
    for t in dst_out:
        x0, y0, x1, y1 = t["bbox"]
        preexisting = any(
            abs(x0 - a["bbox"][0]) <= 2
            and abs(y0 - a["bbox"][1]) <= 2
            and abs(x1 - a["bbox"][2]) <= 2
            and abs(y1 - a["bbox"][3]) <= 2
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
    src_blocks = _text_blocks(sp)
    dst_blocks = _text_block_lines(dp)
    src_pairs = []
    for i in range(len(src_blocks)):
        for j in range(i + 1, len(src_blocks)):
            wf, hf = _overlap_frac(src_blocks[i][0], src_blocks[j][0])
            if wf > 0.2 and hf > 0.3:
                src_pairs.append((src_blocks[i][0], src_blocks[j][0]))
    for i in range(len(dst_blocks)):
        for j in range(i + 1, len(dst_blocks)):
            wf, hf = _overlap_frac(dst_blocks[i][0], dst_blocks[j][0])
            if wf <= 0.25 or hf <= 0.35:
                continue
            if not _lines_cross(dst_blocks[i][2], dst_blocks[j][2]):
                continue  # FIXP: chi bbox HOP giao nhau, khong dong nao de len dong nao
            pre = any(
                (
                    _centers_close(dst_blocks[i][0], a)
                    and _centers_close(dst_blocks[j][0], b)
                )
                or (
                    _centers_close(dst_blocks[i][0], b)
                    and _centers_close(dst_blocks[j][0], a)
                )
                for a, b in src_pairs
            )
            if not pre:
                errors.append(
                    {
                        "code": "E-OVERLAP",
                        "page": pno + 1,
                        "detail": (
                            f"2 block dich chong nhau: '{dst_blocks[i][1][:30]}' / "
                            f"'{dst_blocks[j][1][:30]}'"
                        ),
                        "rects": [tuple(dst_blocks[i][0]), tuple(dst_blocks[j][0])],
                    }
                )
                if not all_overlaps:
                    break
        else:
            continue
        break
    # B-13: chong lan TRONG CUNG block - kiem tra cap-block chi
    # thay 2 block khac nhau; 2 dong viet de len nhau trong
    # cung 1 block (vd: dong dich tran xuong dong duoi) thi
    # nam chung 1 block nen thoat. Kiem tra them cap dong voi
    # cung nguong + mien tru co san o goc.
    src_lines = _text_lines(sp)
    dst_lines = _text_lines(dp)
    src_lpairs = []
    for i in range(len(src_lines)):
        for j in range(i + 1, len(src_lines)):
            wf, hf = _overlap_frac(src_lines[i][0], src_lines[j][0])
            if wf > 0.2 and hf > 0.3:
                src_lpairs.append((src_lines[i][0], src_lines[j][0]))
    for i in range(len(dst_lines)):
        for j in range(i + 1, len(dst_lines)):
            wf, hf = _overlap_frac(dst_lines[i][0], dst_lines[j][0])
            if wf <= 0.25 or hf <= 0.35:
                continue
            pre = any(
                (
                    _centers_close(dst_lines[i][0], a)
                    and _centers_close(dst_lines[j][0], b)
                )
                or (
                    _centers_close(dst_lines[i][0], b)
                    and _centers_close(dst_lines[j][0], a)
                )
                for a, b in src_lpairs
            )
            if not pre:
                errors.append(
                    {
                        "code": "E-OVERLAP",
                        "page": pno + 1,
                        "detail": (
                            f"2 dong dich chong nhau: '{dst_lines[i][1][:30]}' / "
                            f"'{dst_lines[j][1][:30]}'"
                        ),
                        "rects": [tuple(dst_lines[i][0]), tuple(dst_lines[j][0])],
                    }
                )
                if not all_overlaps:
                    break
        else:
            continue
        break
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
    dst_page_norm = _norm_txt(dp.get_text("text"))
    groups = _group_blocks(src_blocks)
    cover_cache = {}
    for gi, grp in enumerate(groups):
        for bbox, stext in grp:
            rect = fitz.Rect(bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2)
            if dp.get_text("text", clip=rect).strip():
                continue
            rect2 = fitz.Rect(bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 14)
            if dp.get_text("text", clip=rect2).strip():
                continue
            ns = _norm_txt(stext)
            if ns and len(ns) >= 8 and ns in dst_page_norm:
                continue  # chu goc con nguyen tren trang (giu ban goc / doi cho)
            if len(grp) > 1:
                if gi not in cover_cache:
                    cover_cache[gi] = _group_covered(grp, src_blocks, dst_lines)
                if cover_cache[gi]:
                    continue
            errors.append(
                {
                    "code": "E-LOST-BLOCK",
                    "page": pno + 1,
                    "detail": f"doan goc bien mat khoi file dich: '{stext[:40]}...'",
                    "rects": [tuple(bbox)],
                }
            )
    _dnh_extra_checks(sp, dp, pno, errors, prot_rects, all_found=all_overlaps, redrawn=redrawn)
    return errors, warnings


def audit_layout_pdf(src_path, dst_path, patches_by_page=None, redrawn_by_page=None, skip_pages=None):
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
        skip = set(skip_pages or ())  # 1.6.8.3 X4: trang da kiem o chot tung trang (pdf_translate._dnh_page_gate)
        stats["pages_skipped_checked"] = 0
        for pno in range(min(len(src), len(dst))):
            if pno in skip:
                stats["pages_skipped_checked"] += 1
                continue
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
