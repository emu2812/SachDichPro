"""Xem truoc trang PDF + bam sua ngay tren cho vang (trinh sua ban dich).

Phan thuan (hinh hoc, chon doan theo diem bam) tach rieng de kiem khong
can giao dien. Toa do doan la diem PDF (pt) trong danh muc; canvas quy
doi bang ti le zoom — phong man hinh 125% khong anh huong vi Tk canvas
da tinh theo pixel logic cua cua so.
"""
from __future__ import annotations

YELLOW_STATUSES = {"yellow", "kept_original", "near_match", "not_fit",
                   "number_mismatch"}


def valid_bbox(bbox):
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox)
    except (TypeError, ValueError):
        return None
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def segment_at_point(segments, x_pt, y_pt, pad_pt=3.0):
    """Doan chua diem bam; chong nhau thi lay khung nho nhat (doan cu
    the nhat), hoa thi uu tien cho vang roi thu tu doc."""
    hits = []
    for idx, seg in enumerate(segments or []):
        bb = valid_bbox(seg.get("bbox"))
        if not bb:
            continue
        x0, y0, x1, y1 = bb
        if x0 - pad_pt <= x_pt <= x1 + pad_pt and \
                y0 - pad_pt <= y_pt <= y1 + pad_pt:
            area = (x1 - x0) * (y1 - y0)
            yellow = 0 if seg.get("status") in YELLOW_STATUSES else 1
            hits.append((area, yellow, idx, seg))
    if not hits:
        return None
    hits.sort(key=lambda h: (h[0], h[1], h[2]))
    return hits[0][3]


def fit_scale(page_w_pt, view_w_px, lo=0.35, hi=3.0):
    if not page_w_pt or not view_w_px:
        return 1.0
    return max(lo, min(hi, float(view_w_px) / float(page_w_pt)))


def clamp_popup(x, y, w, h, screen_w, screen_h, margin=8):
    """Vi tri hop sua canh doan, khong tran man hinh."""
    x = min(max(margin, x), max(margin, screen_w - w - margin))
    y = min(max(margin, y), max(margin, screen_h - h - margin))
    return int(x), int(y)


def render_page_png(pdf_path, page_1based, scale):
    """Render 1 trang PDF thanh PNG bytes. Tra (png, rong_pt, cao_pt,
    tong_trang). Chi doc file, khong goi mang/OCR."""
    import fitz
    with fitz.open(pdf_path) as doc:
        total = len(doc)
        pno = min(max(1, int(page_1based)), total) - 1
        page = doc[pno]
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return pix.tobytes("png"), float(page.rect.width), \
            float(page.rect.height), total


def page_count(pdf_path):
    import fitz
    with fitz.open(pdf_path) as doc:
        return len(doc)


def rotate_point(x, y, page_w, page_h, rotation):
    """Diem tren trang DA XOAY (hien thi) -> toa do trang goc chua xoay
    (he toa do bbox danh muc). rotation: 0/90/180/270 (chieu kim dong ho
    nhu PDF /Rotate). page_w/page_h la kich thuoc trang chua xoay."""
    rotation = int(rotation or 0) % 360
    if rotation == 90:
        return y, page_h - x
    if rotation == 180:
        return page_w - x, page_h - y
    if rotation == 270:
        return page_w - y, x
    return x, y


def unrotate_bbox(bbox, page_w, page_h, rotation):
    """Khung tren trang da xoay -> khung he toa do goc (bao ca 4 goc)."""
    bb = valid_bbox(bbox)
    if not bb:
        return None
    pts = [rotate_point(bb[0], bb[1], page_w, page_h, rotation),
           rotate_point(bb[2], bb[1], page_w, page_h, rotation),
           rotate_point(bb[0], bb[3], page_w, page_h, rotation),
           rotate_point(bb[2], bb[3], page_w, page_h, rotation)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def display_bbox(bbox, page_w, page_h, rotation):
    """Khung he toa do goc -> khung tren trang da xoay de ve len anh
    xem truoc (nguoc cua unrotate_bbox)."""
    bb = valid_bbox(bbox)
    if not bb:
        return None
    rotation = int(rotation or 0) % 360
    inv = (360 - rotation) % 360
    # kich thuoc trang da xoay
    dw, dh = (page_h, page_w) if rotation in (90, 270) else (page_w, page_h)
    return unrotate_bbox(bb, dw, dh, inv) if rotation else bb


def render_page_png_rot(pdf_path, page_1based, scale):
    """Render trang + thong tin xoay. Tra (png, rong_hien_thi_pt,
    cao_hien_thi_pt, tong_trang, rotation, rong_goc_pt, cao_goc_pt).
    Anh render da xoay dung chieu doc; bbox danh muc o he goc phai qua
    display_bbox truoc khi ve/bam."""
    import fitz
    with fitz.open(pdf_path) as doc:
        total = len(doc)
        pno = min(max(1, int(page_1based)), total) - 1
        page = doc[pno]
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return (pix.tobytes("png"), float(page.rect.width),
                float(page.rect.height), total, int(page.rotation or 0),
                float(page.mediabox.width), float(page.mediabox.height))


def crop_png(pdf_path, page_1based, bbox, scale=2.0, pad_pt=6.0):
    """Anh cat quanh doan (xem truoc canh doan, nhat la chu trong hinh).
    bbox he toa do goc; trang xoay van cat dung vung hien thi."""
    import fitz
    bb = valid_bbox(bbox)
    if not bb:
        return None
    with fitz.open(pdf_path) as doc:
        pno = min(max(1, int(page_1based)), len(doc)) - 1
        page = doc[pno]
        disp = display_bbox(bb, float(page.mediabox.width),
                            float(page.mediabox.height),
                            int(page.rotation or 0))
        clip = fitz.Rect(disp[0] - pad_pt, disp[1] - pad_pt,
                         disp[2] + pad_pt, disp[3] + pad_pt) & page.rect
        if clip.is_empty:
            return None
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip,
                              alpha=False)
        return pix.tobytes("png")
