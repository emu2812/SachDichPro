"""PMT-8 / PMT-9 / KS-1 / KS-5 (1.6.8): lop chu an/trung, lop OCR an cu, ky tu goc
khong giai ma duoc. Goi HAM THAT (extract_blocks, ocr_engine.page_text_visibility,
decide_page_ocr, pdf_tools.pdf_page_visible_chars, translate_pdf_layout) voi mac dinh.

Chay:  python tests/test_pmt8_9.py
       SD_SRC=/duong/dan/cay_1.6.7 python tests/test_pmt8_9.py   (chung minh 2 chieu)
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import ocr_engine as oe  # noqa: E402
from app import pdf_translate as PT  # noqa: E402

FAILS = []
N = [0]
TMP = _isolate.ROOT


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


S = "The thymus is the site of T cell maturation."


def _texts(page):
    return [b["text"] for b in PT.extract_blocks(page)]


# ---- PMT-8a: ban chu an / trang trung chu + trung cho -> bo
for name, kw in [("an che do 3", {"render_mode": 3}), ("an che do 7", {"render_mode": 7}),
                 ("chu trang", {"color": (1, 1, 1)})]:
    d = fitz.open()
    p = d.new_page()
    p.insert_text((50, 100), S, fontsize=10)
    p.insert_text((50, 100), S, fontsize=10, **kw)
    t = " ".join(_texts(p))
    check(f"PMT-8a {name} trung cho: cau chi xuat hien 1 lan", t.count("maturation") == 1, t)

# ---- PMT-8a canh gioi: KHONG bo chu trang that (nhan tren nen toi), KHONG bo chu an rieng
d = fitz.open()
p = d.new_page()
p.draw_rect(fitz.Rect(40, 120, 200, 150), color=None, fill=(0.1, 0.1, 0.4))
p.insert_text((50, 140), "Nucleus", fontsize=10, color=(1, 1, 1))
p.insert_text((50, 200), "Nucleus of the cell", fontsize=10)  # cung chu nhung KHAC cho
p.insert_text((50, 260), "Hidden search layer only", fontsize=10, render_mode=3)
t = _texts(p)
check("PMT-8a: nhan trang 'Nucleus' tren nen toi van con", any(x == "Nucleus" for x in t), t)
check("PMT-8a: chu an KHONG trung voi chu nao -> van giu (khong mat chu)",
      any("Hidden search layer only" in x for x in t), t)

# ---- med5 (Roitt that): 63 ky tu chu trang that phai con nguyen
_ws = os.path.dirname(os.path.dirname(os.path.abspath(SRC)))  # .../workspace (cay 1.6.8/src)
med5 = os.environ.get("SD_MED5") or next(
    (c for c in [os.path.join(_ws, "SachDichPro", "private_golden", "minorc_f1", "med5.pdf"),
                 os.path.join(os.path.dirname(os.path.abspath(SRC)), "SachDichPro", "private_golden",
                              "minorc_f1", "med5.pdf"),
                 os.path.join(SRC, "private_golden", "minorc_f1", "med5.pdf")] if os.path.isfile(c)), "")
if os.path.isfile(med5):
    doc = fitz.open(med5)
    white_src = white_out = 0
    nchars_bad = 0
    for pg in doc:
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    if sp["color"] == 0xFFFFFF:
                        white_src += len(sp["text"].strip())
        for b in PT.extract_blocks(pg):
            nchars_bad += b.get("src_bad", 0) or 0
            for row in b.get("spans", []):
                for sp in row:
                    if sp["color"] == 0xFFFFFF:
                        white_out += len(sp["text"].strip())
    check(f"med5: chu trang that con du ({white_src} ky tu goc)", white_src > 0 and white_out == white_src,
          f"{white_src} -> {white_out}")
    check("med5: 0 doan bi bao 'ky tu goc khong giai ma duoc' (khong bao nham)", nchars_bad == 0, nchars_bad)
else:
    print("INFO med5.pdf khong co - bo qua")

# ---- PMT-8b / KS-1: trang scan + lop OCR an cu -> phai di duong OCR
pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 600, 800), 0)
pix.clear_with(230)
line = "Benh nhan sot cao kem co giat can duoc xu tri ngay lap tuc tai co so y te gan nhat"
for mode in (3, 7):
    d = fitz.open()
    p = d.new_page()
    p.insert_image(p.rect, pixmap=pix)
    for i in range(6):
        p.insert_text((50, 100 + 20 * i), line, fontsize=9, render_mode=mode)
    path = os.path.join(TMP, f"scan_hidden{mode}.pdf")
    d.save(path)
    pg = fitz.open(path)[0]
    vis = getattr(oe, "page_text_visibility", None)
    tot, hid = vis(pg) if vis else (0, 0)
    try:
        r = oe.decide_page_ocr(pg.get_text("text"), {"ocr_mode": "auto"},
                               has_scan_image=oe.page_scan_coverage(pg) >= 0.5,
                               visible_char_count=(tot - hid) if hid else None)
    except TypeError as e:
        r = ("TypeError", str(e))
    check(f"PMT-8b che do {mode}: trang scan co lop OCR an -> OCR ('lop_ocr_an')", r == (True, "lop_ocr_an"), r)
    try:
        from app.pdf_tools import pdf_page_visible_chars

        v = pdf_page_visible_chars(path, 0)
    except ImportError:
        v = "missing"
    check(f"PMT-8b che do {mode}: pdf_tools.pdf_page_visible_chars = 0 (duong xem truoc GUI)", v == 0, v)

# GlyphLessFont (OCRmyPDF/Tesseract) - phong lop OCR, du che do ve thuong
# (khong co phong that ten nay tren may -> kiem bang ham dem truc tiep qua ten phong)
check("KS-1: ten phong GlyphLessFont / Occulta duoc coi la lop an",
      bool(getattr(oe, "_HIDDEN_FONT_RE", None)) and bool(oe._HIDDEN_FONT_RE.search("GlyphLessFont"))
      and bool(oe._HIDDEN_FONT_RE.search("ABCDEF+Occulta")))

# Trang so that: anh nen lon + chu that nhin thay + ban sao an -> van duong chu so
d = fitz.open()
p = d.new_page()
p.insert_image(p.rect, pixmap=pix)
for i in range(6):
    p.insert_text((50, 100 + 20 * i), line, fontsize=9)
    p.insert_text((50, 100 + 20 * i), line, fontsize=9, render_mode=3)
vis = getattr(oe, "page_text_visibility", None)
tot, hid = vis(p) if vis else (0, 0)
try:
    r = oe.decide_page_ocr(p.get_text("text"), {"ocr_mode": "auto"}, has_scan_image=True,
                           visible_char_count=(tot - hid) if hid else None)
except TypeError as e:
    r = ("TypeError", str(e))
check("PMT-8b: trang so that (chu nhin thay nhieu + lop an trung) -> KHONG OCR ('du_chu')",
      r == (False, "du_chu"), r)

# ---- PMT-9 / KS-5: phong khong co ToUnicode/Encoding -> ky tu dieu khien -> to vang
try:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    dv = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    have_rl = os.path.isfile(dv)
except Exception:  # noqa: BLE001
    have_rl = False
if have_rl:
    pdfmetrics.registerFont(TTFont("DV", dv))
    src = os.path.join(TMP, "ks5_src.pdf")
    c = canvas.Canvas(src)
    c.setFont("DV", 14)
    c.drawString(72, 700, "Miễn dịch học: tế bào T, liều 5 mg/kg, IL-1β, 10⁴ μm.")
    c.drawString(72, 650, "Plain line")
    c.save()
    d = fitz.open(src)
    good_blocks = PT.extract_blocks(d[0])
    check("KS-5: PDF binh thuong -> src_bad = 0 moi doan",
          all((b.get("src_bad") or 0) == 0 for b in good_blocks), [b.get("src_bad") for b in good_blocks])
    for x in range(1, d.xref_length()):
        if d.xref_get_key(x, "Type") == ("name", "/Font"):
            d.xref_set_key(x, "ToUnicode", "null")
            d.xref_set_key(x, "Encoding", "null")
    bad = os.path.join(TMP, "ks5_strip.pdf")
    d.save(bad)
    d.close()
    bl = PT.extract_blocks(fitz.open(bad)[0])
    check("KS-5: phong mat bang ma -> doan bi danh dau src_bad > 0",
          any((b.get("src_bad") or 0) > 0 for b in bl), [(b["text"][:30], b.get("src_bad")) for b in bl])
    # Duong that: translate_pdf_layout -> co vet vang 'src_bad' + canh bao trong bao cao
    class _T:
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            return "[VI] " + text

        def translate_text(self, text, src, dst, glossary=None, specialty="general"):
            return "[VI] " + text

    out = os.path.join(TMP, "ks5_out.pdf")
    rep = PT.translate_pdf_layout(bad, out, _T(), {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                                    "glossary": {}, "ocr_dpi": 200})
    w = " | ".join(rep.get("warnings", []))
    check("KS-5 duong that: bao cao co canh bao ky tu goc khong giai ma duoc", "không giải mã được" in w, w[:300])
    o = fitz.open(out)
    notes = [a.info.get("content", "") for a in (o[0].annots() or [])]
    check("KS-5 duong that: file xuat co vet vang ghi 'không giải mã được'",
          any("không giải mã được" in n for n in notes), notes[:5])
else:
    print("INFO reportlab/DejaVu khong co - bo qua KS-5")

# ---- PMT-8a duong that: translate_pdf_layout tren trang co ban sao an -> dich/ve 1 lan
d = fitz.open()
p = d.new_page()
p.insert_text((50, 100), S, fontsize=10)
p.insert_text((50, 100), S, fontsize=10, render_mode=3)
src8 = os.path.join(TMP, "dup8.pdf")
d.save(src8)


class _C:
    n = 0

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        _C.n += text.count("maturation")
        return "Tuyến ức là nơi tế bào T trưởng thành."

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


out8 = os.path.join(TMP, "dup8_out.pdf")
PT.translate_pdf_layout(src8, out8, _C(), {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                         "glossary": {}, "ocr_dpi": 200})
t8 = fitz.open(out8)[0].get_text()
check("PMT-8a duong that: cau goc chi gui dich 1 lan", _C.n == 1, _C.n)
check("PMT-8a duong that: ban dich ve 1 lan", t8.count("trưởng thành") == 1, t8)

# ---- PMT-2 (7b.1): trang goc hong (luong noi dung bi cut) -> bao + KHONG tinh dich du;
#      trang tot -> khong bao (chung minh 2 chieu tren cung 1 file goc)
d = fitz.open()
p = d.new_page()
for i in range(40):
    p.insert_text((40, 30 + 18 * i), f"Line {i} the quick brown fox jumps.", fontsize=10)
okp = os.path.join(TMP, "ok40.pdf")
d.save(okp, deflate=True)
d = fitz.open(okp)
x = d[0].get_contents()[0]
raw = d.xref_stream_raw(x)
d.update_stream(x, raw[: len(raw) // 10], compress=False)
d.xref_set_key(x, "Filter", "/FlateDecode")
badp = os.path.join(TMP, "bad40.pdf")
d.save(badp)
for path, want in [(okp, False), (badp, True)]:
    outp = path.replace(".pdf", "_out.pdf")
    rep = PT.translate_pdf_layout(path, outp, _T() if have_rl else _C(), {"src_lang": "en", "dst_lang": "vi",
                                  "specialty": "general", "glossary": {}, "ocr_dpi": 200})
    w = " | ".join(rep.get("warnings", []))
    got = "hỏng một phần" in w
    check(f"PMT-2 {os.path.basename(path)}: canh bao 'trang goc hong mot phan' = {want}", got == want, w[:300])
    if want:
        check("PMT-2 trang hong: nam trong pages_not_full", 1 in (rep.get("pages_not_full") or []),
              rep.get("pages_not_full"))
        notes = [a.info.get("content", "") for a in (fitz.open(outp)[0].annots() or [])]
        check("PMT-2 trang hong: file xuat co ghi chu vang 'hỏng một phần'",
              any("hỏng một phần" in n for n in notes), notes[:4])

# PMT-2: 2 trang cung loi (MuPDF gop canh bao giong het) + trang da doc truoc -> van bat du
d = fitz.open()
for k in range(3):
    p = d.new_page()
    for i in range(40):
        p.insert_text((40, 30 + 18 * i), f"P{k} line {i} the quick brown fox", fontsize=10)
ok3 = os.path.join(TMP, "ok3.pdf")
d.save(ok3, deflate=True)
d = fitz.open(ok3)
for k in (0, 2):
    x = d[k].get_contents()[0]
    raw = d.xref_stream_raw(x)
    d.update_stream(x, raw[: len(raw) // 10], compress=False)
    d.xref_set_key(x, "Filter", "/FlateDecode")
bad3 = os.path.join(TMP, "bad3.pdf")
d.save(bad3)
fn = getattr(PT, "_page_src_damage", None)
if fn:
    dd = fitz.open(bad3)
    for pg in dd:
        pg.get_text("dict")
    got = [bool(fn(pg)) for pg in dd]
    got_ok = [bool(fn(pg)) for pg in fitz.open(ok3)]
else:
    got = got_ok = None
check("PMT-2: 3 trang (1,3 hong cung loi, da doc truoc) -> bao dung [1,3]", got == [True, False, True], got)
check("PMT-2: ban tot cung file -> khong bao trang nao", got_ok == [False, False, False], got_ok)

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
