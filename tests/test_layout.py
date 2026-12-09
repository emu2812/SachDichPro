"""Test engine GIU NGUYEN BO CUC (pdf_translate.py).
Chay:  python tests/test_layout.py

Tao PDF mau co du: tieu de, 2 cot van ban, bang (ke + so), cong thuc,
hinh anh. Dich bang translator gia (khong can mang) roi kiem tra:
so trang, vi tri block, bang/hinh con nguyen, so/lieu/cong thuc giu nguyen.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import fitz
from PIL import Image, ImageDraw, ImageFont

from app.ocr_engine import _merge_false_splits
from app.pdf_translate import (
    _fit_to_budget,
    _fit_within_gap,
    _orientation_matrix,
    _shear_matrix,
    _spill_budget,
    _write_mixed_entry,
    extract_blocks,
    fit_font_size,
    is_math_block,
    make_font,
    overlay_ocr_page,
    resolve_font,
    sort_blocks,
    translate_pdf_layout,
)

tmp = tempfile.mkdtemp()
SRC = os.path.join(tmp, "sample.pdf")
OUT = os.path.join(tmp, "sample-vi-layout.pdf")

# ------------------------------------------------------------------ tao PDF mau
doc = fitz.open()
page = doc.new_page(width=595, height=842)
page.insert_text((40, 60), "Cardiology Basics", fontsize=18, fontname="hebo")
page.insert_text((40, 82), "Chapter 1 - The Human Heart", fontsize=12, fontname="hebo")
col1 = [
    "The heart pumps blood through the body.",
    "Heart failure is a common condition.",
    "The patient takes amoxicillin 500 mg twice daily.",
]
col2 = [
    "Blood pressure rises during exercise.",
    "The doctor checks the heart rate every morning.",
    "Diabetes increases the risk of heart disease.",
]
y = 120
for line in col1:
    page.insert_text((40, y), line, fontsize=11, fontname="helv")
    y += 22
y = 120
for line in col2:
    page.insert_text((310, y), line, fontsize=11, fontname="helv")
    y += 22
x0, y0 = 40, 280
page.draw_rect(fitz.Rect(x0, y0, x0 + 300, y0 + 66), color=(0, 0, 0), width=1)
page.draw_line((x0, y0 + 22), (x0 + 300, y0 + 22), color=(0, 0, 0), width=1)
page.draw_line((x0, y0 + 44), (x0 + 300, y0 + 44), color=(0, 0, 0), width=1)
page.draw_line((x0 + 150, y0), (x0 + 150, y0 + 66), color=(0, 0, 0), width=1)
page.insert_text((x0 + 8, y0 + 15), "Drug", fontsize=11, fontname="hebo")
page.insert_text((x0 + 158, y0 + 15), "Dose", fontsize=11, fontname="hebo")
page.insert_text((x0 + 8, y0 + 37), "Amoxicillin", fontsize=11, fontname="helv")
page.insert_text((x0 + 158, y0 + 37), "500 mg", fontsize=11, fontname="helv")
page.insert_text((x0 + 8, y0 + 59), "Metformin", fontsize=11, fontname="helv")
page.insert_text((x0 + 158, y0 + 59), "850 mg", fontsize=11, fontname="helv")
page.insert_text((40, 400), "E = mc2", fontsize=12, fontname="helv")
page.insert_text((40, 430), "Energy and mass are related.", fontsize=11, fontname="helv")
img = Image.new("RGB", (200, 120), (180, 210, 240))
d = ImageDraw.Draw(img)
d.ellipse([40, 20, 160, 100], fill=(220, 60, 60))
buf = io.BytesIO()
img.save(buf, format="PNG")
pix = fitz.Pixmap(buf.getvalue())
page.insert_image(fitz.Rect(40, 460, 240, 580), pixmap=pix)
doc.save(SRC)
doc.close()

orig = fitz.open(SRC)
orig_blocks = extract_blocks(orig[0])
orig_drawings = len(orig[0].get_drawings())
orig_images = len(orig[0].get_images())
check("PDF mau co du block text", len(orig_blocks) >= 10, f"n={len(orig_blocks)}")
check("PDF mau co duong ke bang", orig_drawings >= 4, f"n={orig_drawings}")
check("PDF mau co hinh anh", orig_images == 1, f"n={orig_images}")

MAPPING = {
    "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
    "Heart failure is a common condition.": "Suy tim là bệnh thường gặp.",
    "The patient takes amoxicillin 500 mg twice daily.": "Bệnh nhân uống amoxicillin 500 mg ngày 2 lần.",
    "Blood pressure rises during exercise.": "Huyết áp tăng khi vận động.",
    "The doctor checks the heart rate every morning.": "Bác sĩ kiểm tra nhịp tim mỗi sáng.",
    "Diabetes increases the risk of heart disease.": "Đái tháo đường làm tăng nguy cơ bệnh tim.",
    "Energy and mass are related.": "Năng lượng và khối lượng có liên quan.",
    "Cardiology Basics": "Tim mạch cơ bản",
    "Chapter 1 - The Human Heart": "Chương 1 - Trái tim con người",
    "The heart pumps blood.": "Tim bơm máu.",
    "Take 500 mg daily.": "Uống 500 mg mỗi ngày.",
}


class FakeTranslator:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return MAPPING.get(text.strip(), "[VI] " + text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


opts = {"src_lang": "en", "dst_lang": "vi", "specialty": "medical", "glossary": {}, "ocr_dpi": 200}
rep = translate_pdf_layout(SRC, OUT, FakeTranslator(), opts)
print("Bao cao:", rep)
check("dich xong khong loi nghiem trong", os.path.exists(OUT))

out = fitz.open(OUT)
check("so trang giu nguyen", len(out) == len(orig), f"{len(out)} vs {len(orig)}")
otext = out[0].get_text("text")
check("tieu de da dich", "Tim mạch cơ bản" in otext)
check("cau y khoa da dich", "Tim bơm máu đi khắp cơ thể." in otext)
check("cau cot phai da dich", "Huyết áp tăng khi vận động." in otext)
check("ban goc tieng Anh da bien mat", "The heart pumps blood" not in otext)
check("lieu 500 mg giu nguyen", "500 mg" in otext)
check("lieu 850 mg giu nguyen", "850 mg" in otext)
check("cong thuc E = mc2 giu nguyen", "E = mc2" in otext)
check("ten thuoc Amoxicillin trong bang giu nguyen", "Amoxicillin" in otext)


def _has_hline(drawings, y):
    for d in drawings:
        for item in d["items"]:
            if item[0] == "l" and abs(item[1].y - y) < 1.5 and abs(item[2].y - y) < 1.5:
                return True
    return False


out_drawings = out[0].get_drawings()
check(
    "duong ke bang con nguyen (ke ngang bang van con)",
    _has_hline(out_drawings, 302) and _has_hline(out_drawings, 324),
    f"tong drawings={len(out_drawings)} (tang do hop trang redaction, duoc phep)",
)
check(
    "hinh anh con nguyen",
    len(out[0].get_images()) == orig_images,
    f"{len(out[0].get_images())} vs {orig_images}",
)

out_blocks = extract_blocks(out[0])


def _overlap(a, b):
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    area = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / max(area, 1)


matched = 0
for ob in out_blocks:
    if any(_overlap(ob["bbox"], ib["bbox"]) > 0.5 for ib in orig_blocks):
        matched += 1
check(
    "vi tri block dich trung vi tri goc (>80%)",
    matched >= len(out_blocks) * 0.8,
    f"{matched}/{len(out_blocks)}",
)
left = [b for b in out_blocks if "Huyết áp" in b["text"] or "Bác sĩ" in b["text"]]
check(
    "cot phai khong bi doi sang cot trai",
    all(b["bbox"][0] > 250 for b in left),
    str([b["bbox"] for b in left]),
)

spec = resolve_font("vi", bold=False)
font = make_font(spec)
size, lines, need_h = fit_font_size(
    font,
    "Tim bơm máu đi khắp cơ thể và mang oxy đến mọi cơ quan.",
    rect_w=150,
    rect_h=14,
    base_size=11,
    script="latin",
)
check(
    "co chu vua khung: giam nhung khong duoi 55%", 6.0 <= size <= 11, f"size={size} need_h={need_h}"
)
check("font tieng Viet co dau do duoc", font.text_length("Tim bơm máu", 11) > 0)

# ------------------------------------------------------------------ OCR-overlay (trang scan)
img2 = Image.new("RGB", (800, 1000), "white")
d2 = ImageDraw.Draw(img2)
d2.text((60, 80), "The heart pumps blood.", fill="black")
d2.text((60, 140), "Take 500 mg daily.", fill="black")
doc2 = fitz.open()
pg2 = doc2.new_page(width=800, height=1000)
report2 = {"translated_blocks": 0, "skipped_blocks": 0, "warnings": []}
ocr_blocks = [
    {"text": "The heart pumps blood.", "bbox": (60, 80, 400, 105), "conf": 95.0},
    {"text": "Take 500 mg daily.", "bbox": (60, 140, 400, 165), "conf": 92.0},
]
overlay_ocr_page(pg2, img2, ocr_blocks, FakeTranslator(), opts, report2, 0)
t2 = pg2.get_text("text")
check("OCR-overlay: dong 1 da dich dung vi tri", "Tim bơm máu" in t2, t2[:200])
check("OCR-overlay: lieu 500 mg giu nguyen", "500 mg" in t2)
check("OCR-overlay: anh nen ca trang van con (dung 1)", len([i for i in pg2.get_image_info() if i["bbox"][2] - i["bbox"][0] >= 760]) == 1)

# ------------------------------------------------------------------ thu tu doc
# Trang 2 cot: tieu de rong toan trang phai doc TRUOC ca 2 cot (hoi quy
# v1.5.0: tieu de bi doc chen giua cot trai va cot phai).
two_col = [
    {"text": "Journal header", "bbox": (40, 21, 300, 32), "size": 8},
    {"text": "Heart Failure Review", "bbox": (40, 44, 400, 65), "size": 15},
    {"text": "Left column first line", "bbox": (40, 89, 194, 103), "size": 10},
    {"text": "Left column second line", "bbox": (40, 105, 196, 119), "size": 10},
    {"text": "Right column first line", "bbox": (310, 89, 480, 103), "size": 10},
    {"text": "Right column second line", "bbox": (310, 105, 451, 119), "size": 10},
]
ordered = [b["text"] for b in sort_blocks(two_col, 595)]
check(
    "thu tu doc: tieu de truoc 2 cot",
    ordered.index("Heart Failure Review") < ordered.index("Left column first line"),
    str(ordered),
)
check(
    "thu tu doc: cot trai het roi moi sang cot phai",
    ordered.index("Left column second line") < ordered.index("Right column first line"),
    str(ordered),
)
# Trang 1 cot: thu tu tren xuong duoi khong doi
one_col = [
    {"text": "Second", "bbox": (40, 120, 200, 134), "size": 10},
    {"text": "First", "bbox": (40, 90, 200, 104), "size": 10},
    {"text": "Third", "bbox": (40, 150, 200, 164), "size": 10},
]
check(
    "thu tu doc: 1 cot tren xuong duoi",
    [b["text"] for b in sort_blocks(one_col, 595)] == ["First", "Second", "Third"],
)

# ------------------------------------------------------------------ A-122
# Glyph o mep vung/block khong duoc mat/tach roi; cong thuc duoc bao ve
# khong bao gio bi ghi de. SDP khong co luoi vung (layout model) nhu VI
# (converter.py glyph_layout_class) - trich xuat dua tren block/line cua
# PyMuPDF nen glyph luon thuoc ve 1 block nao do; cac fixture nay khoa
# hanh vi do lai: tu bi cat ngang ranh gioi (2 lenh viet lien tiep, dung
# advance that cua font) phai nguyen ven, khong them khoang trang gia.
_hfont = fitz.Font("helv")


def _adv(_t, _s=11):
    return _hfont.text_length(_t, _s)
_doc122 = fitz.open()
_pg122 = _doc122.new_page(width=595, height=842)
_pg122.insert_text((40, 100), "secretio", fontsize=11, fontname="helv")
_pg122.insert_text((40 + _adv("secretio"), 100), "n", fontsize=11, fontname="helv")
_pg122.insert_text((40, 130), "f", fontsize=11, fontname="helv")
_pg122.insert_text((40 + _adv("f"), 130), "unction", fontsize=11, fontname="helv")
_pg122.insert_text((40, 160), "secretio", fontsize=11, fontname="helv")
_pg122.insert_text((40 + _adv("secretio"), 160), "n", fontsize=11, fontname="heit")
_pg122.insert_text((40, 190), "secretion", fontsize=11, fontname="helv")
_pg122.insert_text((40 + _adv("secretion"), 190), ".a", fontsize=11, fontname="helv")
_pg122.insert_text((40, 220), "secretio", fontsize=11, fontname="helv")
_pg122.insert_text((40 + _adv("secretio"), 221), "n", fontsize=11, fontname="helv")
_pg122.insert_text((40, 250), "E = mc2", fontsize=12, fontname="helv")
_pg122.insert_text((40, 280), "Energy and mass are related.", fontsize=11, fontname="helv")
_b122 = [b["text"] for b in extract_blocks(_doc122[0])]
check(
    "A-122: 'n' dau tu khong tach khoi 'secretio'",
    _b122.count("secretion") >= 3,
    str(_b122),
)
check("A-122: 'f' dau tu khong tach khoi 'unction'", "function" in _b122, str(_b122))
check(
    "A-122: hau to caption/footnote '.a' khong tach khoi 'secretion'",
    "secretion.a" in _b122,
    str(_b122),
)
check(
    "A-122: 0 glyph mat - moi tu du 9/8 ky tu",
    all(len(t) == len(t.strip()) for t in _b122)
    and sum(len(t) for t in _b122 if t in ("secretion", "function", "secretion.a"))
    == 9 * 3 + 8 + 11,
    str(_b122),
)
check(
    "A-122: cong thuc duoc bao ve, khong gop vao prose ke ben",
    is_math_block({"text": "E = mc2", "font": "helv"})
    and "E = mc2" in _b122
    and "Energy and mass are related." in _b122,
    str(_b122),
)
# OCR: tu nam ngang ranh cot phai duoc gop (khong roi giua 2 cot);
# 2 cot THAT ranh rong khong duoc gop (khong gan glyph ranh rieng).
_font30 = ImageFont.truetype(_isolate.find_test_font("sans"), 30)
_img122 = Image.new("L", (600, 120), 255)
ImageDraw.Draw(_img122).text((250, 40), "lazy", fill=0, font=_font30)
check(
    "A-122 OCR: tu 'lazy' nam ngang ranh cot duoc gop thanh 1 cot",
    _merge_false_splits([(0, 300), (300, 600)], _img122.convert("RGB")) == [(0, 600)],
)
_img122b = Image.new("L", (600, 120), 255)
_d122b = ImageDraw.Draw(_img122b)
_d122b.text((20, 40), "left", fill=0, font=_font30)
_d122b.text((400, 40), "right", fill=0, font=_font30)
check(
    "A-122 OCR: 2 cot that ranh rong khong bi gop",
    _merge_false_splits([(0, 200), (350, 600)], _img122b.convert("RGB"))
    == [(0, 200), (350, 600)],
)

# ------------------------------------------------------------------ A-123
# Synthetic italic shear phai compose BEN TRONG ma tran xoay (quy tac
# styled_text_matrix cua VI: c' = c + a*s, d' = d + b*s), khong thay
# the ma tran xoay bang ma tran shear thang.
check(
    "A-123: shear text thang khong doi (1,0,0,1)->(1,0,-0.2126,1)",
    _shear_matrix((1, 0, 0, 1)) == (1, 0, -0.2126, 1.0),
    str(_shear_matrix((1, 0, 0, 1))),
)
check(
    "A-123: shear compose trong ma tran xoay 90 (0,1,-1,0)->(0,1,-1,-0.2126)",
    _shear_matrix((0, 1, -1, 0)) == (0, 1, -1.0, -0.2126),
    str(_shear_matrix((0, 1, -1, 0))),
)
check(
    "A-123: shear compose trong ma tran xoay nguoc (0,-1,1,0)->(0,-1,1,0.2126)",
    _shear_matrix((0, -1, 1, 0)) == (0, -1, 1.0, 0.2126),
    str(_shear_matrix((0, -1, 1, 0))),
)
check(
    "A-123: ma tran huong doc len (0,-1) la (0,1,-1,0)",
    _orientation_matrix((0, -1)) == (0, 1, -1, 0),
)


def _a123_write_word(shear):
    _doc = fitz.open()
    _pg = _doc.new_page(width=595, height=842)
    _spec = dict(resolve_font("ar", False, True))
    _spec["shear"] = shear
    _entry = {
        "rect": fitz.Rect(187, 430, 204, 500),
        "size": 12.0,
        "lines": [[("Hello", 0, 0.0)]],
        "run_specs": [_spec],
        "runs": [{"size": 12.0, "color": 0, "dir": (0, -1), "shear": shear}],
        "block": {"size": 12.0, "text": "Hello"},
        "vertical": (0, -1),
        "line_starts": [(fitz.Point(200, 500), (0, -1))],
    }
    _ok = _write_mixed_entry(_pg, _entry)
    _spans = []
    for _b in _pg.get_text("dict")["blocks"]:
        if _b["type"] != 0:
            continue
        for _ln in _b["lines"]:
            for _s in _ln["spans"]:
                _spans.append((_ln.get("dir"), _s["bbox"], _s["text"]))
    _doc.close()
    return _ok, _spans


_ok123s, _sp123s = _a123_write_word(True)
_ok123n, _sp123n = _a123_write_word(False)
check("A-123: writer viet duoc tu xoay co shear", _ok123s and len(_sp123s) == 1, str(_sp123s))
check(
    "A-123: huong doc xoay (0,-1) khong vo khi shear",
    _ok123s and _sp123s and _sp123s[0][0] == (0.0, -1.0),
    str(_sp123s),
)
_h123s = _sp123s[0][1][3] - _sp123s[0][1][1] if _sp123s else 0
_h123n = _sp123n[0][1][3] - _sp123n[0][1][1] if _sp123n else 0
check(
    "A-123: slant nam trong he xoay (bbox doc dai them ~0.21*(asc+desc))",
    _ok123s and _ok123n and 1.5 <= _h123s - _h123n <= 5.0,
    f"shear_h={_h123s:.1f} plain_h={_h123n:.1f}",
)
# E2E: block hon hop kieu xoay 90 do ("Hello " thuong + "world" nghieng)
# phai dich xong va viet lai VAN XOAY (dir (0,-1)), nam trong o goc.


def _only_lone_flag(rep):
    """1.6.8.2 N4: tu FIXEYE-5 (nhan ngan <= 5 tu dich 1 minh, thieu ngu canh -> to vang 'lone', luat co chu dich) mot
    khoi 2 tu dung 1 minh tren trang DUOC to vang + 1 dong "trang co 100% dien tich chu to vang" (vi day la chu duy nhat
    cua trang). Test cu (truoc FIXEYE-5) doi 0 canh bao -> cu. Kiem DUNG: duoc dich, co duy nhat co 'lone', canh bao
    duy nhat la dong trang-vang do chinh co do."""
    recs = [r for v in (rep.get("para_records") or {}).values() for r in v]
    flags = {f for r in recs for f in (r.get("flags") or [])}
    warns = rep.get("warnings") or []
    return ("lone" in flags and flags <= {"lone"} and all(r.get("status") == "translated" for r in recs)
            and all("tô vàng" in str(w) for w in warns))


_doc123 = fitz.open()
_pg123 = _doc123.new_page(width=595, height=842)
_f123 = fitz.Font("helv")
_pg123.insert_text(
    (200, 500), "Hello ", fontsize=12, fontname="helv",
    morph=(fitz.Point(200, 500), fitz.Matrix(0, 1, -1, 0, 0, 0)),
)
_pg123.insert_text(
    (200, 500 - _f123.text_length("Hello ", 12)), "world", fontsize=12, fontname="heit",
    morph=(fitz.Point(200, 500 - _f123.text_length("Hello ", 12)), fitz.Matrix(0, 1, -1, 0, 0, 0)),
)
_src123 = os.path.join(tmp, "a123.pdf")
_doc123.save(_src123)
_doc123.close()


class _FakeTr123:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return "Xin chào"

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


_out123 = os.path.join(tmp, "a123-out.pdf")
_rep123 = translate_pdf_layout(
    _src123, _out123, _FakeTr123(),
    {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200},
)
check(
    "A-123 E2E: block xoay hon hop duoc dich (khong roi ve giu goc)",
    _rep123.get("translated_blocks") == 1 and _only_lone_flag(_rep123),
    str({k: _rep123.get(k) for k in ("translated_blocks", "skipped_blocks")}) + str(_rep123.get("warnings")),
)
_o123 = fitz.open(_out123)
_out123_lines = [
    (ln.get("dir"), "".join(s["text"] for s in ln["spans"]), ln["bbox"])
    for b in _o123[0].get_text("dict")["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
]
check(
    "A-123 E2E: ban dich van xoay doc len, dung vi tri o goc",
    any(d == (0.0, -1.0) and t == "Xin chào" and 440 <= bb[1] <= 500 for d, t, bb in _out123_lines),
    str(_out123_lines),
)

# ------------------------------------------------------------------ A-124
# Dong xoay bi cat giua 2 vung phai dich nhu MOT dong nguyen (quy tac
# rotated_run_stands_alone cua VI): khong dich manh roi, 2 o tren cung
# baseline xoay khong gop thanh 1 dong. SDP trich qua block/line cua
# PyMuPDF - fixture dung hinh hoc xoay that (morph (0,1,-1,0): text
# doc len tu diem goc).
_ROT = fitz.Matrix(0, 1, -1, 0, 0, 0)


def _rot_text(_pg, _x, _y, _t, _size=12, _font="helv"):
    _pg.insert_text(
        (_x, _y), _t, fontsize=_size, fontname=_font,
        morph=(fitz.Point(_x, _y), _ROT),
    )


def _rot_seen(_src):
    _seen = []

    class _Tr:
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            _seen.append(text)
            return "[VI] " + text

        def translate_text(self, text, src, dst, glossary=None, specialty="general"):
            return self.translate_paragraph(text, src, dst, glossary, specialty)

    _out = os.path.join(tmp, "a124-tmp-out.pdf")
    translate_pdf_layout(
        _src, _out, _Tr(),
        {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200},
    )
    return _seen


# 1. Dong xoay lien tuc "Hy"+"bridization" (2 lenh viet noi tiep dung
# advance): 1 block, dich 1 lan nguyen tu - khong co manh "Hy" dich roi.
_doc124a = fitz.open()
_pg124a = _doc124a.new_page(width=595, height=842)
_f124 = fitz.Font("helv")
_rot_text(_pg124a, 200, 500, "Hy")
_rot_text(_pg124a, 200, 500 - _f124.text_length("Hy", 12), "bridization")
_src124a = os.path.join(tmp, "a124a.pdf")
_doc124a.save(_src124a)
_doc124a.close()
_b124a = [b["text"] for b in extract_blocks(fitz.open(_src124a)[0])]
check(
    "A-124: dong xoay lien tuc la 1 block 'Hybridization'",
    _b124a == ["Hybridization"],
    str(_b124a),
)
check(
    "A-124: dong xoay lien tuc dich 1 lan, 0 manh dich roi",
    _rot_seen(_src124a) == ["Hybridization"],
    str(_rot_seen(_src124a)),
)
# 2. 2 o tren cung baseline xoay, cach nhau 169pt: 2 block rieng, 2
# request rieng - khong gop thanh 1 dong.
_doc124b = fitz.open()
_pg124b = _doc124b.new_page(width=595, height=842)
_rot_text(_pg124b, 200, 500, "Alpha")
_rot_text(_pg124b, 200, 300, "Beta")
_src124b = os.path.join(tmp, "a124b.pdf")
_doc124b.save(_src124b)
_doc124b.close()
_b124b = [b["text"] for b in extract_blocks(fitz.open(_src124b)[0])]
check(
    "A-124: 2 o cung baseline xoay tach thanh 2 block, dung thu tu doc",
    _b124b == ["Alpha", "Beta"],
    str(_b124b),
)
_seen124b = _rot_seen(_src124b)
check(
    "A-124: 2 o cung baseline xoay dich rieng (2 request, khong gop)",
    sorted(_seen124b) == ["Alpha", "Beta"] and len(_seen124b) == 2,
    str(_seen124b),
)
# 3. Doan xoay 3 dong: PyMuPDF tach moi dong xoay thanh 1 block
# rieng (do that, ke ca 1 textbox xoay 3 dong) - SDP giu nguyen moi
# dong la 1 block tron dong, khong tron 3 dong thanh 1 dong doc
# (loi tron xen ke cua VI: "DNAAs sHayybsridization") va khong cat
# nho dong thanh manh. Gop dong thanh doan qua block la viec lon
# hon (A-24), khong thuoc A-124.
_doc124c = fitz.open()
_pg124c = _doc124c.new_page(width=595, height=842)
_rot_text(_pg124c, 200, 500, "First line here")
_rot_text(_pg124c, 214, 500, "Second line here")
_rot_text(_pg124c, 228, 500, "Third line here")
_src124c = os.path.join(tmp, "a124c.pdf")
_doc124c.save(_src124c)
_doc124c.close()
_b124c = [b["text"] for b in extract_blocks(fitz.open(_src124c)[0])]
check(
    "A-124: doan xoay 3 dong la 3 block tron dong, dung thu tu doc",
    _b124c == ["First line here", "Second line here", "Third line here"],
    str(_b124c),
)
check(
    "A-124: doan xoay 3 dong dich theo dong tron, 0 manh dich roi",
    sorted(_rot_seen(_src124c))
    == ["First line here", "Second line here", "Third line here"],
    str(_rot_seen(_src124c)),
)
# 4. O bang xoay wrap 2 dong: moi dong 1 block tron dong (khong tron
# 2 dong thanh 1 dong doc, khong cat manh).
_doc124d = fitz.open()
_pg124d = _doc124d.new_page(width=595, height=842)
_rot_text(_pg124d, 200, 500, "Cell line one", _size=8)
_rot_text(_pg124d, 209, 500, "Cell line two", _size=8)
_src124d = os.path.join(tmp, "a124d.pdf")
_doc124d.save(_src124d)
_doc124d.close()
_b124d = [b["text"] for b in extract_blocks(fitz.open(_src124d)[0])]
check(
    "A-124: o bang xoay wrap 2 dong la 2 block tron dong",
    _b124d == ["Cell line one", "Cell line two"],
    str(_b124d),
)
# 5. 2 o xoay canh nhau (baseline cach 100pt, khoang doc chong len
# nhau): 2 block rieng - khong tron 2 o thanh 1 dong.
_doc124e = fitz.open()
_pg124e = _doc124e.new_page(width=595, height=842)
_rot_text(_pg124e, 200, 500, "Alpha")
_rot_text(_pg124e, 300, 500, "Beta")
_src124e = os.path.join(tmp, "a124e.pdf")
_doc124e.save(_src124e)
_doc124e.close()
_b124e = [b["text"] for b in extract_blocks(fitz.open(_src124e)[0])]
check(
    "A-124: 2 o xoay canh nhau (song song) tach thanh 2 block",
    _b124e == ["Alpha", "Beta"],
    str(_b124e),
)

# ------------------------------------------------------------------ A-125
# Muon khoang trong duoi: luon chừa 1 dong gap ("One line of the gap
# is never spent" - PdfLayoutPreserver.kt). Ngan sach muon = chieu cao
# o goc + (gap - 2pt - 1 dong o co goc); gap nho hon thi khong muon.
check(
    "A-125: _spill_budget tru 1 dong (gap 58, co 11)",
    _spill_budget(100, 32, 190, 11, 842) == 74.8,
    str(_spill_budget(100, 32, 190, 11, 842)),
)
check(
    "A-125: _spill_budget khong co block duoi thi toi day trang",
    _spill_budget(100, 32, None, 11, 842) == 740.0,
    str(_spill_budget(100, 32, None, 11, 842)),
)
check(
    "A-125: _spill_budget gap hep hon 1 dong thi khong muon",
    _spill_budget(100, 32, 140, 11, 842) == 32.0,
    str(_spill_budget(100, 32, 140, 11, 842)),
)
# realfix C (D3/RF-D4): GHIM font - so do 85.2/45.6 la so do THAT cua font,
# resolve_font("vi") doi theo may (DejaVu tren Linux, Arial tren Windows ->
# 72.0, U1 None -> TypeError). Helvetica co san cua PyMuPDF (khong file) cho
# CUNG so do tren moi he dieu hanh; cau fixture can dung 6/3 dong voi font nay.
_font125 = fitz.Font("helv")
# U1: dich 6 dong o co 11 (need_h 85.2), o goc cao 32, gap 58.
_tr125a = (
    "Ban dich rat dai can toi sau dong moi du cho de the hien het y nghia day du cua doan van goc cho nguoi "
    "doc hieu ro moi chi tiet quan trong ben trong no va ca nhung he qua keo theo sau do nua kia ma thoi."
)
_sz125a, _ln125a, _need125a = fit_font_size(_font125, _tr125a, 200, 1000, 11, "latin")
check("A-125 U1: fixture dich can 6 dong, need_h 85.2", _need125a == 85.2, str(_need125a))
_st125o, _s125o, _l125o, _h125o = _fit_to_budget(_font125, _tr125a, 200, _need125a, 11, "latin", 88.0)
check(
    "A-125 U1 (lo cu): ngan sach cu 88 viet thang need_h, thua gap chi 2.8pt = 0.21 dong",
    _st125o == "ok" and _s125o is None and 88.0 - _need125a < 13.2,
    f"status={_st125o} size={_s125o} thua={88.0 - _need125a:.1f}pt",
)
_st125n, _s125n, _l125n, _h125n = _fit_to_budget(
    _font125, _tr125a, 200, _need125a, 11, "latin", _spill_budget(100, 32, 190, 11, 842)
)
check(
    "A-125 U1 (moi): ngan sach tru 1 dong thi co nho lai, thua gap >= 1 dong co vua",
    _st125n == "ok" and _s125n is not None and 190 - (100 + _h125n) >= _s125n * 1.2,
    f"status={_st125n} size={_s125n} need_h={_h125n} thua={190 - (100 + _h125n):.1f}pt",
)
# U2: _fit_within_gap - dich 3 dong (need_h 45.6), avail cu 56, o goc cao 32.
_tr125b = "Ban dich dai can nam dong de vua het y cua doan van goc o day ne cho ro rang hon."
_sz125b, _ln125b, _need125b = fit_font_size(_font125, _tr125b, 200, 1000, 11, "latin")
check("A-125 U2: fixture dich need_h 45.6", _need125b == 45.6, str(_need125b))
_f125o = _fit_within_gap(_font125, _tr125b, 200, _need125b, 11, "latin", 158, 100)
check(
    "A-125 U2 (lo cu): khong own_h thi tra None, viet thang thua gap chi 12.4pt < 1 dong",
    _f125o is None and 158 - (100 + _need125b) < 13.2,
    f"fitted={_f125o} thua={158 - (100 + _need125b):.1f}pt",
)
_f125n = _fit_within_gap(_font125, _tr125b, 200, _need125b, 11, "latin", 158, 100, own_h=32)
check(
    "A-125 U2 (moi): co own_h thi co nho lai, thua gap >= 1 dong co vua",
    _f125n is not None and 158 - (100 + _f125n[2]) >= _f125n[0] * 1.2,
    f"fitted={_f125n} thua={158 - (100 + _f125n[2]):.1f}pt" if _f125n else "None",
)
# E2E: doan tren 2 dong (o cao 29.1), doan duoi cach gap 15.9pt, dich
# dai 104 ky tu (can 3 dong o co 11). Ngan sach cu viet thang thua
# gap 8.4pt = 0.64 dong; moi phai chừa >= 1 dong co goc (13.2pt).
_doc125 = fitz.open()
_pg125 = _doc125.new_page(width=595, height=842)
_pg125.insert_text((40, 100), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
_pg125.insert_text((40, 114), "Heart failure is a common condition.", fontsize=11, fontname="helv")
_pg125.insert_text((40, 145), "Next paragraph starts here.", fontsize=11, fontname="helv")
_src125 = os.path.join(tmp, "a125.pdf")
_doc125.save(_src125)
_doc125.close()
_tr125e = "Tim bơm máu đi khắp cơ thể và mang oxy đến mọi cơ quan trong cơ thể con người mỗi ngày không ngừng nghỉ."


class _FakeTr125:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return _tr125e if "heart pumps" in text else "[VI] " + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


_out125 = os.path.join(tmp, "a125-out.pdf")
_rep125 = translate_pdf_layout(
    _src125, _out125, _FakeTr125(),
    {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200},
)
_o125 = [b for b in extract_blocks(fitz.open(_out125)[0])]
_up125 = [b for b in _o125 if "Tim bơm máu" in b["text"]]
_nx125 = [b for b in _o125 if "Next paragraph" in b["text"]]
check(
    "A-125 E2E: doan tren van duoc dich (khong bi giu goc oan)",
    _rep125.get("translated_blocks") == 2 and len(_up125) == 1,
    str({k: _rep125.get(k) for k in ("translated_blocks", "skipped_blocks")}),
)
_leftover125 = (_nx125[0]["bbox"][1] - _up125[0]["bbox"][3]) if _up125 and _nx125 else -1
check(
    "A-125 E2E: thua gap >= 1 dong co goc (13.2pt), 0 doan in de",
    _leftover125 >= 13.2 and _up125[0]["bbox"][3] < _nx125[0]["bbox"][1],
    f"thua gap={_leftover125:.1f}pt, tren_y1={_up125[0]['bbox'][3]:.1f}, duoi_y0={_nx125[0]['bbox'][1]:.1f}",
)
check(
    "A-125 E2E: doan duoi nguyen ven",
    len(_nx125) == 1 and "Next paragraph starts here." in _nx125[0]["text"],
    str([b["text"] for b in _nx125]),
)

# ------------------------------------------------------------------ A-24 buoc 2
# Block xoay DON-FONT phai duoc dich ra chu XOAY (khong viet ngang vao o
# doc hep). Truoc sua: "Hello world" xoay ra 4 dong ngang "Xin/chao/the/
# gioi" chong len nhau + warning "ban dich dai hon khung goc". Sau sua:
# block xoay di duong mixed (viet xoay bang morph, _block_direction).
# Ghi kem: writer viet glyph khoang trang that kem theo tu — trich xuat
# PyMuPDF doan khoang trang theo khe ho, khe hep (chu co dau chong nhu
# 'ế' o co nho) bi gop mat ("thếgiới").
_doc242 = fitz.open()
_pg242 = _doc242.new_page(width=595, height=842)
_pg242.insert_text(
    (200, 500), "Hello world", fontsize=11, fontname="helv",
    morph=(fitz.Point(200, 500), fitz.Matrix(0, 1, -1, 0, 0, 0)),
)
_src242 = os.path.join(tmp, "a242.pdf")
_doc242.save(_src242)
_doc242.close()


class _FakeTr242:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return "Xin chào thế giới"

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


_out242 = os.path.join(tmp, "a242-out.pdf")
_rep242 = translate_pdf_layout(
    _src242, _out242, _FakeTr242(),
    {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200},
)
check(
    "A-24b: block xoay don-font duoc dich (chi co co lone cua nhan ngan, FIXEYE-5)",
    _rep242.get("translated_blocks") == 1 and _only_lone_flag(_rep242),
    str({k: _rep242.get(k) for k in ("translated_blocks", "skipped_blocks")}) + str(_rep242.get("warnings")),
)
_o242 = fitz.open(_out242)
_out242_lines = [
    (ln.get("dir"), "".join(s["text"] for s in ln["spans"]), ln["bbox"])
    for b in _o242[0].get_text("dict")["blocks"]
    if b["type"] == 0
    for ln in b["lines"]
]
check(
    "A-24b: ban dich van xoay doc len (0,-1), dung vi tri o goc",
    any(d == (0.0, -1.0) and 440 <= bb[1] <= 500 and 188 <= bb[0] for d, t, bb in _out242_lines),
    str(_out242_lines),
)
check(
    "A-24b: khoang trang giua cac tu con nguyen khi trich xuat",
    any("Xin chào thế giới" in t for _, t, _ in _out242_lines),
    str(_out242_lines),
)
# Duong ngang hon hop: khoang trang that cung phai giu (o rong, khong wrap).
_doc242h = fitz.open()
_pg242h = _doc242h.new_page(width=595, height=842)
_pg242h.insert_text((72, 100), "Hello world and welcome ", fontsize=11, fontname="helv")
_pg242h.insert_text(
    (72 + fitz.Font("helv").text_length("Hello world and welcome ", 11), 100),
    "to the book.",
    fontsize=11,
    fontname="hebo",
)
_src242h = os.path.join(tmp, "a242h.pdf")
_doc242h.save(_src242h)
_doc242h.close()
_out242h = os.path.join(tmp, "a242h-out.pdf")
_rep242h = translate_pdf_layout(
    _src242h, _out242h, _FakeTr242(),
    {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200},
)
check(
    "A-24b: block ngang hon hop van dich dung, khoang trang con nguyen",
    _rep242h.get("translated_blocks") == 1
    and "Xin chào thế giới" in fitz.open(_out242h)[0].get_text(),
    repr(fitz.open(_out242h)[0].get_text()),
)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
