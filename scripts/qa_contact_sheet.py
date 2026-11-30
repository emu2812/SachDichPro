"""Render QA contact sheet (A-31) cho SachDich Pro.

Sau khi dich xong, tuy chon "Kiem tra bang mat": render cac trang dau /
giua / cuoi + trang co bang / cong thuc / xoay o 150 DPI, ghep thanh 1 anh
contact sheet (nguon trai, ban dich phai) de nguoi review nhin nhanh.

CHI tao anh + checklist cho nguoi review - KHONG tu ket luan "dep/xau"
tu anh (giong VI-Translate: audit cau truc khong chung nhan chat luong
thi giac). Checklist 6 buoc duoi day la viec NGUOI lam, script chi in ra.

Chay:
    python scripts/qa_contact_sheet.py goc.pdf dich.pdf [--dpi 150]
        [--out thu-muc] [--max-pages 12]
Mac dinh luu vao cung thu muc voi file dich: {stem}-qa.png +
{stem}-qa-checklist.txt
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz
from PIL import Image, ImageDraw, ImageFont

from app.pdf_tools import pdf_render_page

DEFAULT_DPI = 150
DEFAULT_MAX_PAGES = 12
THUMB_WIDTH = 420
GAP = 10

# 6 buoc kiem tra bang mat (nguoi review lam, dua tren anh contact sheet).
# Moi buoc anh xa toi 1 ma audit cau truc (A-05) de doi chieu so lieu.
QA_CHECKLIST = [
    "1. So trang file dich bang file goc (ma audit E-PAGE-COUNT).",
    "2. Khong co trang trang / trang mat chu (ma audit E-LOST-BLOCK).",
    "3. Khong co chu chong len nhau, chu tran khoi trang (ma audit E-OVERLAP, E-OUT-CANVAS).",
    "4. Bang / cong thuc / hinh con nguyen vi tri; so, lieu luong, don vi "
    "khop ban goc (kiem so tren file dich, A-19).",
    "5. Trang scan (OCR) khong bi mat chu, nen che phu khop mau nen (kiem tra bang mat).",
    "6. Thu tu trang, tieu de, muc luc giu nguyen (ma audit E-RECT).",
]

_MATH_CHARS = set("∫∑√π±×÷≤≥≠∞αβγδλμσφΩ")


def _page_has_table(page):
    """True neu trang co bang (find_tables neu co, neu khong thi dem
    duong ke ngang/doc)."""
    try:
        tabs = page.find_tables()
        if len(tabs.tables) > 0:
            return True
    except Exception:
        pass
    drawings = page.get_drawings()
    h_lines = sum(1 for d in drawings if d["rect"].height < 1.5 and d["rect"].width > 40)
    v_lines = sum(1 for d in drawings if d["rect"].width < 1.5 and d["rect"].height > 40)
    return h_lines >= 2 and v_lines >= 2


def _page_has_formula(page):
    """True neu trang co dau hieu cong thuc (ky tu toan / block toan)."""
    text = page.get_text()
    if any(ch in text for ch in _MATH_CHARS):
        return True
    try:
        from app.pdf_translate import extract_blocks, is_math_block

        for block in extract_blocks(page):
            if is_math_block(block):
                return True
    except Exception:
        pass
    return False


def pick_pages(src_path, max_pages=DEFAULT_MAX_PAGES):
    """Chon trang de render: dau / giua / cuoi + trang bang / cong thuc /
    xoay (toi da max_pages). Tra ve [(so_trang_1-based, [ly_do])]."""
    doc = fitz.open(src_path)
    try:
        total = doc.page_count
        picked = {}

        def add(pno, reason):
            if 1 <= pno <= total and len(picked) < max_pages:
                picked.setdefault(pno, []).append(reason)

        add(1, "dau")
        add(total // 2 + 1, "giua")
        add(total, "cuoi")
        for pno in range(1, total + 1):
            page = doc[pno - 1]
            if page.rotation not in (0, None):
                add(pno, f"xoay {page.rotation} do")
            if _page_has_table(page):
                add(pno, "bang")
            if _page_has_formula(page):
                add(pno, "cong thuc")
        return [(pno, picked[pno]) for pno in sorted(picked)]
    finally:
        doc.close()


# realfix G (P-F2): doan "cần kiểm tra" (ky hieu y khoa lech ban goc) TO VANG
# tren anh + liet ke trong checklist, kem cau goc / cau dich / ky hieu thieu.
REVIEW_FILL = (255, 236, 120)  # vang
REVIEW_TEXT = {
    "vi": {"head": "CẦN KIỂM TRA (tô vàng) — ký hiệu y khoa lệch so với bản gốc",
           "page": "Trang {p}", "nopage": "Đoạn", "sym": "ký hiệu bị mất/lệch: {s}",
           "src": "Gốc: {t}", "dst": "Dịch: {t}"},
    "en": {"head": "NEEDS REVIEW (yellow) — medical symbols differ from the original",
           "page": "Page {p}", "nopage": "Paragraph", "sym": "missing/different symbol: {s}",
           "src": "Original: {t}", "dst": "Translation: {t}"},
    "fr": {"head": "À VÉRIFIER (en jaune) — symboles médicaux différents de l’original",
           "page": "Page {p}", "nopage": "Paragraphe", "sym": "symbole manquant/différent\u00a0: {s}",
           "src": "Original\u00a0: {t}", "dst": "Traduction\u00a0: {t}"},
}


def _sheet_font(size=13):
    """Font co dau tieng Viet (Arial tren Windows, DejaVu tren Linux)."""
    try:
        from app.exporter import ARIAL

        if ARIAL:
            return ImageFont.truetype(ARIAL, size)
    except Exception:
        pass
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def _wrap(draw, text, font, width):
    out, line = [], ""
    for word in str(text or "").replace("\n", " ").split():
        cand = (line + " " + word).strip()
        if line and draw.textlength(cand, font=font) > width:
            out.append(line)
            line = word
        else:
            line = cand
    if line:
        out.append(line)
    return out or [""]


def review_lines(item, lang="vi"):
    """Cac dong chu cho 1 doan can kiem tra: [tieu de, goc, dich]."""
    T = REVIEW_TEXT.get(lang) or REVIEW_TEXT["vi"]
    where = T["page"].format(p=item["page"]) if item.get("page") else T["nopage"]
    if item.get("block"):
        where += f" ({item['block']})"
    return [
        f"{where} — " + T["sym"].format(s=item.get("symbols") or "?"),
        T["src"].format(t=item.get("src", "")),
        T["dst"].format(t=item.get("dst", "")),
    ]


def render_sheet(src_path, dst_path, pages, dpi=DEFAULT_DPI, thumb_width=THUMB_WIDTH,
                 review_items=None, lang="vi"):
    """Render cac trang da chon thanh 1 anh contact sheet (PIL Image).
    Tra ve (image, thong_ke). review_items: [{page, block, src, dst, symbols}]
    (report["review_items"] cua pdf_translate/office) -> nhan trang co doan
    can kiem tra to vang + 1 khung vang liet ke tung doan o cuoi anh."""
    if not pages:
        raise ValueError("Khong co trang nao de render")
    src_doc = fitz.open(src_path)
    dst_doc = fitz.open(dst_path)
    try:
        if src_doc.page_count != dst_doc.page_count:
            print(
                f"CANH BAO: so trang khac nhau (goc {src_doc.page_count}, "
                f"dich {dst_doc.page_count}) - chi render trang chung"
            )
        rows = []
        for pno, reasons in pages:
            if pno > src_doc.page_count or pno > dst_doc.page_count:
                continue
            src_img = pdf_render_page(src_path, pno - 1, dpi=dpi)
            dst_img = pdf_render_page(dst_path, pno - 1, dpi=dpi)
            rows.append((pno, reasons, src_img, dst_img))
        if not rows:
            raise ValueError("Khong render duoc trang nao (so trang lech)")
        # Thu nho ve cung chieu rong, giu ti le.
        thumbs = []
        for pno, reasons, src_img, dst_img in rows:
            scale = thumb_width / src_img.width
            h = max(1, int(src_img.height * scale))
            s = src_img.resize((thumb_width, h), Image.LANCZOS)
            scale2 = thumb_width / dst_img.width
            h2 = max(1, int(dst_img.height * scale2))
            d = dst_img.resize((thumb_width, h2), Image.LANCZOS)
            row_h = max(h, h2)
            thumbs.append((pno, reasons, s, d, row_h))
        label_h = 24
        header_h = 30
        sheet_w = thumb_width * 2 + GAP * 3
        sheet_h = header_h + sum(row_h + label_h + GAP for _, _, _, _, row_h in thumbs) + GAP
        items = list(review_items or [])
        rfont = _sheet_font(13)
        rv_lines = []
        if items:
            probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
            T = REVIEW_TEXT.get(lang) or REVIEW_TEXT["vi"]
            rv_lines.append(("head", T["head"]))
            for it in items:
                head, src_l, dst_l = review_lines(it, lang)
                rv_lines.append(("item", head))
                for part in (src_l, dst_l):
                    for ln in _wrap(probe, part, rfont, sheet_w - GAP * 4):
                        rv_lines.append(("text", ln))
                rv_lines.append(("gap", ""))
            sheet_h += GAP + 18 * len(rv_lines) + GAP * 2
        sheet = Image.new("RGB", (sheet_w, sheet_h), "white")
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.load_default()
        except Exception:
            font = None
        draw.text((GAP, 8), "NGUON (trai)  |  BAN DICH (phai)", fill="black", font=font)
        review_pages = {it.get("page") for it in items if it.get("page")}
        y = header_h
        for pno, reasons, s, d, row_h in thumbs:
            if pno in review_pages:
                draw.rectangle((0, y - 2, sheet_w, y + label_h - 4), fill=REVIEW_FILL)
            draw.text((GAP, y), f"Trang {pno} ({', '.join(reasons)})", fill="black", font=font)
            y += label_h
            sheet.paste(s, (GAP, y))
            sheet.paste(d, (GAP * 2 + thumb_width, y))
            y += row_h + GAP
        if rv_lines:
            y += GAP
            draw.rectangle((GAP, y, sheet_w - GAP, sheet_h - GAP), fill=REVIEW_FILL, outline=(200, 160, 0))
            y += GAP // 2
            for kind, ln in rv_lines:
                if ln:
                    draw.text((GAP * 2, y), ln, fill="black", font=rfont)
                y += 18
        return sheet, {
            "pages": [pno for pno, _, _, _, _ in thumbs],
            "width": sheet_w,
            "height": sheet_h,
            "rows": len(thumbs),
            "review_items": len(items),
            "review_fill": REVIEW_FILL,
        }
    finally:
        src_doc.close()
        dst_doc.close()


def make_contact_sheet(
    src_path, dst_path, out_dir=None, dpi=DEFAULT_DPI, max_pages=DEFAULT_MAX_PAGES,
    review_items=None, lang="vi",
):
    """Tao file anh contact sheet + file checklist. Tra ve thong ke.
    review_items (realfix G): doan "cần kiểm tra" -> trang cua chung LUON duoc
    render (them vao danh sach trang) va to vang; checklist liet ke tung doan."""
    pages = pick_pages(src_path, max_pages=max_pages)
    have = {p for p, _ in pages}
    for it in review_items or []:
        pg = it.get("page")
        if isinstance(pg, int) and pg >= 1 and pg not in have:
            pages.append((pg, ["can kiem tra"]))
            have.add(pg)
    pages.sort()
    sheet, stats = render_sheet(src_path, dst_path, pages, dpi=dpi, review_items=review_items, lang=lang)
    if out_dir is None:
        out_dir = os.path.dirname(os.path.abspath(dst_path)) or "."
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(dst_path))[0]
    png_path = os.path.join(out_dir, stem + "-qa.png")
    sheet.save(png_path)
    checklist_path = os.path.join(out_dir, stem + "-qa-checklist.txt")
    with open(checklist_path, "w", encoding="utf-8") as fh:
        fh.write(f"Checklist kiem tra bang mat - {src_path} vs {dst_path}\n")
        fh.write(
            f"Anh contact sheet: {png_path} ({stats['width']}x"
            f"{stats['height']}, {stats['rows']} trang)\n\n"
        )
        for step in QA_CHECKLIST:
            fh.write("[ ] " + step + "\n")
        if review_items:
            T = REVIEW_TEXT.get(lang) or REVIEW_TEXT["vi"]
            fh.write("\n" + T["head"] + f" ({len(review_items)}):\n")
            for it in review_items:
                head, src_l, dst_l = review_lines(it, lang)
                fh.write(f"[ ] {head}\n      {src_l}\n      {dst_l}\n")
        fh.write(
            "\nLuu y: checklist nay do NGUOI danh dau sau khi xem anh. "
            "Script khong tu ket luan dep/xau.\n"
        )
    return {
        "png": png_path,
        "checklist": checklist_path,
        "pages": stats["pages"],
        "width": stats["width"],
        "height": stats["height"],
        "rows": stats["rows"],
        "review_items": stats.get("review_items", 0),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="qa_contact_sheet",
        description="Render QA contact sheet (A-31): nguon | dich, de kiem tra bang mat.",
    )
    parser.add_argument("src", help="file PDF goc")
    parser.add_argument("dst", help="file PDF da dich")
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument(
        "--out", default=None, help="thu muc luu anh (mac dinh: cung thu muc voi file dich)"
    )
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES)
    parser.add_argument(
        "--review-json", default=None,
        help="file JSON: danh sach doan can kiem tra (report['review_items']) - to vang",
    )
    parser.add_argument("--lang", default="vi", choices=sorted(REVIEW_TEXT))
    args = parser.parse_args(argv)
    review = None
    if args.review_json:
        import json

        with open(args.review_json, encoding="utf-8") as fh:
            review = json.load(fh)
    stats = make_contact_sheet(
        args.src, args.dst, out_dir=args.out, dpi=args.dpi, max_pages=args.max_pages,
        review_items=review, lang=args.lang,
    )
    print(
        f"Contact sheet: {stats['png']} ({stats['width']}x"
        f"{stats['height']}, {stats['rows']} trang: {stats['pages']})"
    )
    print("Checklist 6 buoc: {}".format(stats["checklist"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
