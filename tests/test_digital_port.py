"""fix45 digital H2H: hoi quy cho cac phan port tu VI-Translate (trang co lop chu).

Chay: python tests/test_digital_port.py  -> in "PASSED n/n".
D1-D4: app/vi_formula_rules.py (formula_regions VI nguyen van + luat cua ta).
S1-S2: _dominant_style (doan van khong bi viet nghieng ca doan vi 1 bien nghieng).
E1-E3: dau-cuoi tren PDF that (PyMuPDF): cong thuc font van xuoi giu nguyen
       dung vi tri/font/co; doan van chua bien nghieng van dich va KHONG nghieng;
       doan van co "CO = HR x SV" (nhieu dong) van duoc dich.
"""
import os
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401  final S3: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app.vi_formula_rules import (  # noqa: E402
    block_is_formula_region,
    formula_regions,
    is_display_equation,
)

RESULTS = []


def case(fn):
    try:
        fn()
        RESULTS.append((fn.__name__, True, ""))
    except Exception:
        RESULTS.append((fn.__name__, False, traceback.format_exc()))
    return fn


def _blk(text, bbox, nlines=1):
    return {"text": text, "bbox": bbox, "size": 10.5, "spans": [[{"text": text}]] * nlines}


@case
def D1_formula_regions_operator_block_without_prose():
    blocks = [
        (200, 100, 380, 115, "t½ = 0.693 × Vd / CL (4.2)", 0, 0),
        (72, 130, 523, 160, "The total exposure after a single oral dose is expressed", 1, 0),
        (240, 170, 360, 185, "72 × SCr (4.5)", 2, 0),
    ]
    reg = formula_regions(blocks, [])
    assert (200.0, 100.0, 380.0, 115.0) in reg, reg
    assert (240.0, 170.0, 360.0, 185.0) in reg, reg
    assert all(r[1] != 130.0 for r in reg), reg


@case
def D2_formula_regions_stacked_fraction_vi_rule():
    # F1 tren b0 (xep chong) trong 1 khoi van xuoi -> 1 vung nho
    words = [
        (100, 100, 110, 108, "F1", 0, 0, 0),
        (100, 111, 110, 119, "b0", 0, 1, 0),
    ]
    reg = formula_regions([], words)
    assert reg == [(100.0, 100.0, 110.0, 119.0)], reg
    # vung nho do KHONG duoc lam ca doan van (lon) bi giu nguyen
    assert not block_is_formula_region((72, 90, 523, 200), reg)
    assert block_is_formula_region((99, 99, 111, 120), reg)


@case
def D3_display_equation_with_word_operands():
    left, right = 72.0, 523.0
    # so phuong trinh o cuoi (khoi lech phai vi chua "(4.3)")
    assert is_display_equation(_blk("AUC0–∞ = F ∙ Dose / CL (4.3)", (245, 300, 523, 315)), left, right)
    # nam giua vung chu, 2 tu van xuoi
    assert is_display_equation(_blk("CrCl = (140 − age) × weight", (231, 400, 364, 415)), left, right)
    # chi so duoi la "dong" rieng trong dict nhung cung 1 hang -> van la phuong trinh
    assert is_display_equation(_blk("AUC0 = F · Dose / CL (4.3)", (230, 129, 523, 145), 3), left, right)


@case
def D4_display_equation_rejects_prose():
    left, right = 72.0, 523.0
    # > 2 tu van xuoi
    assert not is_display_equation(
        _blk("The clearance equals dose = weight times rate", (150, 100, 445, 115)), left, right)
    # nhieu dong (doan van) -> khong
    assert not is_display_equation(
        _blk("Formula: CO = HR x SV, where CO is cardiac output", (72, 100, 300, 130), 2), left, right)
    # sat le trai, khong so phuong trinh -> khong (an toan: van dich)
    assert not is_display_equation(_blk("Dose = 5 mg", (72, 100, 140, 115)), left, right)
    # khong co toan tu quan he
    assert not is_display_equation(_blk("F · Dose / CL", (250, 100, 345, 115)), left, right)


@case
def S1_dominant_style_one_italic_variable():
    b = {"bold": True, "italic": True, "spans": [[
        {"text": "where ", "italic": False, "bold": False},
        {"text": "k", "italic": True, "bold": False},
        {"text": " is the elimination rate constant", "italic": False, "bold": False},
    ]]}
    assert P._dominant_style(b) == (False, False)


@case
def S2_dominant_style_fully_styled_and_no_spans():
    b = {"spans": [[{"text": "Warning", "italic": True, "bold": True}]]}
    assert P._dominant_style(b) == (True, True)
    assert P._dominant_style({"bold": True, "italic": False}) == (True, False)


class _Fake:
    offline_count = 0

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        # Luy thua: translate_pdf_layout chay lai 1 vong khi audit fail;
        # ban dich khong duoc dai them moi vong (neu khong co se co dan).
        if text.startswith("Bản dịch"):
            return text
        return "Bản dịch tiếng Việt của đoạn: " + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst)


def _times():
    for p in (r"C:\Windows\Fonts\times.ttf", _isolate.real_path("~/workspace/winfonts/times.ttf"),
              "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"):
        if os.path.isfile(p):
            return p
    return None


def _make_pdf(path):
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    reg, ita = "tiro", "tiit"
    pg.insert_text((72, 100), "After an intravenous bolus the plasma concentration declines.", fontname=reg, fontsize=10.5)
    # phuong trinh hien thi dung font van xuoi + so (4.3)
    x = 230
    for t, f, s, r in (("AUC", ita, 11, 0), ("0", reg, 7.5, -2.5), (" = ", reg, 11, 0), ("F", ita, 11, 0),
                       (" · Dose / ", reg, 11, 0), ("CL", ita, 11, 0)):
        pg.insert_text((x, 140 - r), t, fontname=f, fontsize=s)
        x += fitz.get_text_length(t, fontname=f, fontsize=s)
    pg.insert_text((500, 140), "(4.3)", fontname=reg, fontsize=10.5)
    # doan van co 1 bien nghieng
    x = 72
    for t, f in (("where ", reg), ("k", ita), (" is the elimination rate constant and ", reg)):
        pg.insert_text((x, 180), t, fontname=f, fontsize=10.5)
        x += fitz.get_text_length(t, fontname=f, fontsize=10.5)
    # chu Hy Lap (alpha) -> doan van di duong "cong thuc noi dong" (A-16),
    # chinh duong da viet nghieng CA doan truoc fix45 (do H2H trang cong thuc)
    tnr = _times()
    if tnr:
        pg.insert_font(fontname="TNRI", fontfile=tnr)
        pg.insert_text((x, 180), "α", fontname="TNRI", fontsize=10.5)
        x += fitz.Font(fontfile=tnr).text_length("α", fontsize=10.5)
    pg.insert_text((x, 180), " for the distribution phase.", fontname=reg, fontsize=10.5)
    # doan nhieu dong co cong thuc noi dong
    pg.insert_text((72, 220), "Formula: CO = HR x SV, where CO is", fontname=reg, fontsize=10.5)
    pg.insert_text((72, 233), "cardiac output in litres per minute.", fontname=reg, fontsize=10.5)
    # doan Helvetica (khong chan) -> ban dich van font khong chan
    pg.insert_text((72, 330), "The sans serif caption below the figure.", fontname="helv", fontsize=10)
    doc.save(path)


def _run():
    d = tempfile.mkdtemp()
    src, out = os.path.join(d, "in.pdf"), os.path.join(d, "out.pdf")
    _make_pdf(src)
    P.translate_pdf_layout(src, out, _Fake(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    return fitz.open(src)[0], fitz.open(out)[0]


_CACHE = {}


def _pages():
    if "p" not in _CACHE:
        _CACHE["p"] = _run()
    return _CACHE["p"]


def _chars(page, rect):
    res = []
    for b in page.get_text("rawdict", clip=rect)["blocks"]:
        for ln in b.get("lines", []):
            for s in ln["spans"]:
                for c in s["chars"]:
                    if c["c"].strip():
                        res.append((c["c"], s["font"].split("+")[-1], round(s["size"], 1),
                                    round(c["origin"][0], 1), round(c["origin"][1], 1)))
    return res


@case
def E1_display_equation_untouched_end_to_end():
    s, o = _pages()
    r = fitz.Rect(220, 125, 560, 146)
    cs, co = _chars(s, r), _chars(o, r)
    assert cs and cs == co, (cs, co)


@case
def E2_paragraph_with_italic_variable_translated_upright():
    _s, o = _pages()
    found = False
    for b in o.get_text("dict", clip=fitz.Rect(60, 165, 560, 200))["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                if "Bản dịch" in sp["text"]:
                    found = True
                    assert not (sp["flags"] & 2) and "Italic" not in sp["font"] and "Oblique" not in sp["font"], sp
    assert found, o.get_text()


@case
def E3_multiline_paragraph_with_inline_formula_still_translated():
    _s, o = _pages()
    txt = o.get_textbox(fitz.Rect(60, 205, 560, 260))
    assert "Bản dịch" in txt, txt


@case
def F1_serif_detection_and_font_choice():
    assert P._is_serif_block({"spans": [[{"text": "Doses below", "font": "TimesNewRomanPSMT"}]]})
    assert P._is_serif_block({"src_fonts": [("Times-Roman", 10)]})  # o bang
    assert not P._is_serif_block({"spans": [[{"text": "Formula", "font": "Helvetica"}]]})
    assert not P._is_serif_block({"spans": [[{"text": "x", "font": "DejaVuSans"}]]})
    assert not P._is_serif_block({"text": "no spans"})
    if P._TIMES_SET[0]:
        assert P.resolve_font("vi", False, False, True)["fontname"] == "F-times"
        assert P.resolve_font("vi", True, False, True)["fontname"] == "F-times-b"
    # khong co chan / CJK -> nhu cu
    assert P.resolve_font("vi", False, False, False) == P.resolve_font("vi", False, False)
    assert P.resolve_font("ja", False, False, True)["fontname"] == "japan"


@case
def F2_serif_source_keeps_serif_sans_source_keeps_sans_end_to_end():
    if not P._TIMES_SET[0]:
        return  # may khong co font co chan nao: chuoi cu (da kiem o F1)
    _s, o = _pages()
    fonts = {}
    for b in o.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                if "Bản dịch" in sp["text"]:
                    fonts[round(ln["bbox"][1])] = sp["font"]
    serif = [f for y, f in fonts.items() if y < 300]
    sans = [f for y, f in fonts.items() if y > 300]
    assert serif and all("Times" in f or "Serif" in f for f in serif), fonts
    assert sans and all("Times" not in f and "Serif" not in f for f in sans), fonts


# ---------------------------------------------------------------- fix45 digital_b
def _run_pdf(build, translator=None):
    d = tempfile.mkdtemp()
    src, out = os.path.join(d, "in.pdf"), os.path.join(d, "out.pdf")
    doc = fitz.open()
    build(doc)
    doc.save(src)
    rep = P.translate_pdf_layout(src, out, translator or _Fake(),
                                 {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    return fitz.open(src), fitz.open(out), rep


_BODY = ("Renal clearance of most hydrophilic antibiotics declines in proportion to the "
         "glomerular filtration rate, so the maintenance dose must be reduced.")


def _book_pages(doc, n=2):
    for k in range(n):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 50), f"Chapter 7  Renal Pharmacology  {211 + k}", fontname="helv", fontsize=8)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 160), _BODY + " " + _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 170, 523, 240), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_text((290, 806), str(211 + k), fontname="tiro", fontsize=9)


@case
def H1_running_header_translated_folio_kept_in_band():
    # User 15:37: header/footer chay VAN PHAI DICH; chi so trang giu nguyen.
    class _Hdr(_Fake):
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            if text.startswith("Liệu pháp"):
                return text
            if text.startswith("Antimicrobial Therapy"):
                return "Liệu pháp kháng khuẩn" + text[len("Antimicrobial Therapy"):]
            return super().translate_paragraph(text, src, dst, glossary, specialty)

    def build(doc):
        for k in range(2):
            pg = doc.new_page(width=595, height=842)
            pg.insert_text((72, 60), "Antimicrobial Therapy", fontname="helv", fontsize=8)
            pg.insert_text((500, 60), str(287 + k), fontname="helv", fontsize=8)
            pg.insert_textbox(fitz.Rect(72, 90, 513, 160), _BODY + " " + _BODY, fontname="tiro", fontsize=10.5)
            pg.insert_text((290, 806), str(287 + k), fontname="tiro", fontsize=9)
    s, o, rep = _run_pdf(build, _Hdr())
    for k in range(2):
        hs = [b for b in P.extract_blocks(s[k]) if b["bbox"][1] < 70]
        band = fitz.Rect(hs[0]["bbox"])
        for h in hs[1:]:
            band |= fitz.Rect(h["bbox"])
        lines = [(fitz.Rect(ln["bbox"]), "".join(sp["text"] for sp in ln["spans"]))
                 for b in o[k].get_text("dict")["blocks"] for ln in b.get("lines", [])
                 if ln["bbox"][1] < 75]
        txt = " ".join(t for _r, t in lines)
        assert "Liệu pháp kháng khuẩn" in txt and "Antimicrobial" not in txt, txt
        num = [r for r, t in lines if t.strip() == str(287 + k)]
        assert num and abs(num[0].x0 - 500) < 1.5, lines  # so trang dung nguyen cho
        for r, _t in lines:  # trong dai header goc
            assert r.y0 >= band.y0 - 1.5 and r.y1 <= band.y1 + 1.5 and r.x0 >= band.x0 - 1 and r.x1 <= band.x1 + 1, (r, band)
        for i in range(len(lines)):  # khong chong lan
            for j in range(i + 1, len(lines)):
                assert (lines[i][0] & lines[j][0]).get_area() < 1, lines
        assert str(287 + k) in o[k].get_textbox(fitz.Rect(280, 795, 320, 812))
    from app.error_codes import FAILURE_REASONS
    assert set(rep["failure_reasons"]) <= set(FAILURE_REASONS), rep["failure_reasons"]


@case
def H3_book_header_chapter_line_translated():
    s, o, rep = _run_pdf(_book_pages)
    for k in range(2):
        top = o[k].get_textbox(fitz.Rect(60, 38, 540, 56))
        assert "Bản dịch" in top and str(211 + k) in top, top
        assert "Bản dịch" in o[k].get_textbox(fitz.Rect(60, 85, 540, 250))


@case
def H2_running_header_rule_rejects_titles_and_body():
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((72, 60), "Heart Failure: A Clinical Review", fontname="hebo", fontsize=16)
    pg.insert_textbox(fitz.Rect(72, 90, 523, 160), _BODY, fontname="helv", fontsize=10)
    bl = P.sort_blocks(P.extract_blocks(pg), 595, 842)
    assert P._running_header_idx(pg, bl) == set(), [b["text"] for b in bl]


@case
def G1_per_line_blocks_merged_into_paragraph():
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    lines = ["Heart failure affects over 64 million people", "worldwide and remains a leading cause of",
             "hospital admission in older adults today.", "A new paragraph starts here after a stop."]
    for i, t in enumerate(lines[:3]):
        pg.insert_text((40, 100 + 16 * i), t, fontname="helv", fontsize=10)
    pg.insert_text((40, 300), lines[3], fontname="helv", fontsize=10)
    bl = P.sort_blocks(P.extract_blocks(pg), 595, 842)
    nb, _mp = P._merge_paragraph_lines(bl, set(), P._page_obstacles(pg, bl, [], []))
    merged = [b for b in nb if b.get("merged_lines")]
    assert len(merged) == 1 and merged[0]["merged_lines"] == 3, [(b["text"], b.get("merged_lines")) for b in nb]
    assert any(b["text"].startswith("A new paragraph") and not b.get("merged_lines") for b in nb)


class _Long(_Fake):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if text.startswith("Bản dịch"):
            return text
        return "Bản dịch dài hơn nhiều của đoạn văn này: " + text + " " + text[: len(text) // 3]


@case
def M1_expand_never_overlaps_next_block_or_figure():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.draw_rect(fitz.Rect(72, 140, 523, 150), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
        pg.insert_textbox(fitz.Rect(72, 160, 523, 200), _BODY, fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _Long())
    pg = o[0]
    # khoi dau: moi dong chu nam tren hinh xam (y < 140) va trong be ngang cot
    for b in pg.get_text("dict", clip=fitz.Rect(0, 80, 595, 139.9))["blocks"]:
        for ln in b.get("lines", []):
            r = fitz.Rect(ln["bbox"])
            assert r.y1 <= 140.5 and r.x1 <= 524.5, r
    for b in pg.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            r = fitz.Rect(ln["bbox"])
            assert not (r & fitz.Rect(72, 141, 523, 149)).get_area() > 1, r
    assert rep["translated_blocks"] == 2, rep


@case
def M2_paragraph_expand_option_fills_blank_column_bottom():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)

    def sizes_and_box(o):
        sz, u = [], fitz.Rect()
        for b in o[0].get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    if sp["text"].strip():
                        sz.append(sp["size"])
                        u |= fitz.Rect(ln["bbox"])
        return sz, u
    # mac dinh: doan nhieu dong giu dung khung goc (khong tran xuong)
    _s, o, _rep = _run_pdf(build, _Long())
    sz, u = sizes_and_box(o)
    assert sz and u.y1 <= 131.5 and u.x1 <= 524.5, (sz, u)
    # tuy chon mo rong: lap day khoang trong duoi cot -> chu to hon
    P.M_EXPAND_PARAGRAPHS = True
    try:
        _s, o2, _rep = _run_pdf(build, _Long())
    finally:
        P.M_EXPAND_PARAGRAPHS = False
    sz2, u2 = sizes_and_box(o2)
    assert max(sz2) >= 10.0 and max(sz2) > max(sz), (sz, sz2)


@case
def M3_region_failure_falls_back_to_shrink():
    orig = P._m_region

    def boom(*a, **k):
        raise RuntimeError("x")
    P._m_region = boom
    try:
        def build(doc):
            pg = doc.new_page(width=595, height=842)
            pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        s, o, rep = _run_pdf(build, _Long())
    finally:
        P._m_region = orig
    assert rep["translated_blocks"] == 1 and "Bản dịch" in o[0].get_text(), rep


@case
def T1_one_line_table_title_not_shrunk_to_half():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 95), "Table 12.3 Dosing of selected antimicrobials in adults", fontname="hebo", fontsize=11)
        pg.insert_textbox(fitz.Rect(72, 105, 503, 140), _BODY, fontname="tiro", fontsize=10)
        for i in range(4):
            pg.draw_line((72, 160 + 30 * i), (503, 160 + 30 * i))
            pg.insert_text((76, 178 + 30 * i), f"Drug {i}", fontname="helv", fontsize=9.5)
    class _Title(_Fake):
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            if text.startswith("Bản dịch") or text.startswith("Bảng"):
                return text
            if text.startswith("Table 12.3"):  # dai hon goc ~26% nhu ban dich that
                return "Bảng 12.3 Liều dùng của một số thuốc kháng khuẩn chọn lọc ở người lớn"
            return super().translate_paragraph(text, src, dst, glossary, specialty)
    s, o, rep = _run_pdf(build, _Title())
    sz = [sp["size"] for b in o[0].get_text("dict", clip=fitz.Rect(60, 80, 540, 100))["blocks"]
          for ln in b.get("lines", []) for sp in ln["spans"] if sp["text"].strip()]
    assert sz and max(sz) >= 11 * 0.8, sz


# ---------------------------------------------------------------- fix45 realfix D4
# May that (font Windows): T1 FAIL [7.5] - Arial Bold hep hon DejaVu Bold nen
# arm A dat 68% (>= nguong 60%) va _plan_m tra ve A ngay, khong thu mo sang
# phai du dai ben phai trong. Cac case duoi KHONG phu thuoc font may test.
def _arial_metric_fonts():
    """4 file font metric Arial: Arial that (Windows) hoac Liberation Sans
    (metric giong het Arial). None neu may khong co."""
    for base, names in ((r"C:\Windows\Fonts", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")),
                        ("/usr/share/fonts/truetype/liberation",
                         ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf",
                          "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"))):
        ps = [os.path.join(base, n) for n in names]
        if all(os.path.isfile(p) for p in ps):
            return ps
    return None


def _title_page(right_text=None, below_y=None):
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 95), "Table 12.3 Dosing of selected antimicrobials in adults", fontname="hebo", fontsize=11)
        if right_text:  # vat can ben phai cung dong (o mau/bieu tuong)
            pg.draw_rect(fitz.Rect(440, 84, 500, 98), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
        if below_y:
            pg.insert_textbox(fitz.Rect(72, below_y, 503, below_y + 35), _BODY, fontname="tiro", fontsize=10)
    return build


class _TitleShort(_Fake):
    # dai hon goc ~12% -> A (co trong khung goc) ~75-85% voi MOI font
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if text.startswith("Table 12.3"):
            return "Bảng 12.3 Liều dùng một số thuốc kháng khuẩn chọn lọc ở người lớn"
        return super().translate_paragraph(text, src, dst, glossary, specialty)


def _title_sizes(o, y0=80, y1=100, x1=540):
    return [sp["size"] for b in o[0].get_text("dict", clip=fitz.Rect(60, y0, x1, y1))["blocks"]
            for ln in b.get("lines", []) for sp in ln["spans"] if "Bảng" in sp["text"] or "12.3" in sp["text"]]


@case
def D4a_T1_with_arial_metrics_keeps_title_size():
    ps = _arial_metric_fonts()
    if ps is None:
        print("  (D4a: may khong co Arial/Liberation Sans - chi kiem tra duoc tren Windows/may co font)")
        return
    saved = (P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI, P._DEJAVU, P._DEJAVU_B, P._LIBER, P._LIBER_B)
    P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI = ps
    try:
        T1_one_line_table_title_not_shrunk_to_half()
    finally:
        (P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI, P._DEJAVU, P._DEJAVU_B, P._LIBER, P._LIBER_B) = saved


@case
def D4b_single_line_title_A_above_60pct_expands_right_into_empty_space():
    # Truoc: A ~80% -> giu A (co nho) du ben phai trong toi mep cot.
    s, o, rep = _run_pdf(_title_page(below_y=110), _TitleShort())
    sz = _title_sizes(o)
    assert sz and min(sz) >= 11 * 0.95, sz
    t = o[0].get_text("dict", clip=fitz.Rect(60, 80, 540, 100))
    lines = [ln for b in t["blocks"] for ln in b.get("lines", []) if any("Bảng" in sp["text"] for sp in ln["spans"])]
    assert len(lines) == 1, lines  # van 1 dong nhu goc
    print("  D4b: co tieu de", sz)


@case
def D4c_right_neighbour_blocks_expansion_no_overlap():
    # Ben phai cung dong co vat can (o mau 440-500) -> chu KHONG duoc de len.
    s, o, rep = _run_pdf(_title_page(right_text=True, below_y=110), _TitleShort())
    words = [w for w in o[0].get_text("words") if 80 <= (w[1] + w[3]) / 2 <= 100]
    assert any("Bảng" in w[4] for w in words), words
    assert max(w[2] for w in words) <= 440 - 11 + 1.5, words  # chua >= 1x co chu truoc vat can
    sz = _title_sizes(o)
    assert sz and min(sz) >= 11 * 0.8, sz  # mo toi truoc vat can (truoc: 7.0 = 64%)
    print("  D4c: co tieu de", sz, "mep phai", round(max(w[2] for w in words), 1))


@case
def D4d_single_line_never_wraps_down_over_next_block():
    # Block ngay ben duoi: tieu de chi duoc mo sang phai, khong xuong dong de len doan duoi.
    class _VeryLong(_Fake):
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            if text.startswith("Table 12.3"):
                return ("Bảng 12.3 Liều dùng của một số thuốc kháng khuẩn chọn lọc thường dùng "
                        "ở người lớn có chức năng thận bình thường")
            return super().translate_paragraph(text, src, dst, glossary, specialty)
    s, o, rep = _run_pdf(_title_page(below_y=112), _VeryLong())
    tb = [fitz.Rect(b["bbox"]) for b in o[0].get_text("dict")["blocks"]
          if any("Bảng" in sp["text"] for ln in b.get("lines", []) for sp in ln["spans"])]
    body = [fitz.Rect(b["bbox"]) for b in o[0].get_text("dict")["blocks"]
            if b["bbox"][1] >= 100 and not any("Bảng" in sp["text"] for ln in b.get("lines", []) for sp in ln["spans"])]
    assert tb and body, (tb, body)
    assert all((a & c).is_empty or (a & c).height < 0.6 for a in tb for c in body), (tb, body)


@case
def D4e_short_body_line_does_not_drag_style_group_down():
    # Cau ngan 1 dong cung kieu than bai, duoi la trang trong: xuong dong vao
    # cho trong (khong co nho) -> co chung nhom = co cua doan van (deu nhau).
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 150, 523, 190),
                          "Short note here, and the dose should be reviewed after one week.",
                          fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _Long())
    sz = sorted({round(sp["size"], 2) for b in o[0].get_text("dict")["blocks"] for ln in b.get("lines", [])
                 for sp in ln["spans"] if sp["text"].strip()})
    assert len(sz) == 1 and sz[0] >= 9.0, sz  # 1 co duy nhat (deu), khong bi keo xuong


@case
def M4_single_line_slightly_longer_stays_one_line():
    sent = "The diagnosis is confirmed by blood tests."

    class _One(_Fake):
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            return "Chẩn đoán được xác nhận bằng xét nghiệm máu." if text == sent else text

    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((40, 160), sent, fontsize=11, fontname="helv")
    s, o, rep = _run_pdf(build, _One())
    assert "xét nghiệm máu" in o[0].get_text("text"), o[0].get_text("text")


def _sub_page(doc):
    pg = doc.new_page(width=595, height=842)
    reg, ita = "tiro", "tiit"
    x = 72
    for t, f, sz, dy in (("where ", reg, 10.5, 0), ("C", ita, 10.5, 0), ("0", reg, 7, 2),
                         (" is the initial concentration and ", reg, 10.5, 0), ("V", ita, 10.5, 0),
                         ("d", reg, 7, 2), (" is the volume of distribution.", reg, 10.5, 0)):
        pg.insert_text((x, 150 + dy), t, fontname=f, fontsize=sz)
        x += fitz.get_text_length(t, fontname=f, fontsize=sz)


@case
def R1_inline_subscripts_replayed_small_and_lowered():
    s, o, rep = _run_pdf(_sub_page)
    ch = _chars(o[0], fitz.Rect(60, 120, 560, 260))
    assert "Bản" in "".join(c[0] for c in ch), ch
    for i, c in enumerate(ch):
        if c[0] in "CV" and i + 1 < len(ch) and ch[i + 1][0] in "0d":
            nxt = ch[i + 1]
            assert nxt[2] < c[2] * 0.85 and nxt[4] > c[4] + 0.5, (c, nxt)
            assert "Italic" in c[1] or "-It" in c[1] or "Oblique" in c[1] or "-I" in c[1], c
            break
    else:
        raise AssertionError(ch)


def _one_page(build):
    doc = fitz.open()
    build(doc)
    return doc[0]


@case
def R2_atom_placeholders_broken_falls_back():
    b = P.extract_blocks(_one_page(_sub_page))[0]
    send, atoms = P._inline_atoms(b)
    assert send.count("__SDF") == 2 and [a["text"] for a in atoms] == ["C0", "Vd"], (send, atoms)
    assert P._atom_tokens(send, atoms) is not None
    assert P._atom_tokens(send.replace("__SDF1__", ""), atoms) is None
    assert P._atom_tokens(send + " __SDF0__", atoms) is None

    def footnote(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 150), "as shown in earlier studies", fontname="tiro", fontsize=10.5)
        pg.insert_text((72 + fitz.get_text_length("as shown in earlier studies", fontname="tiro", fontsize=10.5),
                        146), "12", fontname="tiro", fontsize=7)
    # fix45 digital_c: chu thich tren 1 tu dai -> atom CHI-chu-so (glue), khong
    # cat doi tu; ban dich "__ SDF0 __" (Google chen cach) van chuan hoa duoc
    # va dinh vao tu truoc: "trước12."
    fsend, fatoms = P._inline_atoms(P.extract_blocks(_one_page(footnote))[0])
    assert fsend == "as shown in earlier studies __SDF0__", fsend
    assert len(fatoms) == 1 and fatoms[0].get("glue") and fatoms[0]["text"] == "12", fatoms
    fw = P._atom_tokens("như các nghiên cứu trước __ SDF0 __ .", fatoms)
    assert fw is not None and P._atoms_plain(fw, fatoms) == "như các nghiên cứu trước12.", fw


class _Drop(_Fake):
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return "Bản dịch " + text.replace("__SDF1__", "")


@case
def R3_translator_drops_placeholder_old_path_still_translates():
    s, o, rep = _run_pdf(_sub_page, _Drop())
    assert "Bản dịch" in o[0].get_text() and rep["translated_blocks"] == 1, rep


@case
def C1_same_style_paragraphs_share_one_size():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 150, 523, 190), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 210, 523, 250), _BODY, fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _Long())
    sizes = []
    for b in o[0].get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                if "Bản" in sp["text"]:
                    sizes.append(round(sp["size"], 2))
    assert sizes and len(set(sizes)) == 1, sizes  # cung kieu -> 1 co chu
    assert sizes[0] >= 0.70 * 10.5, sizes  # khong duoi 70% co goc


@case
def C2_shared_size_below_70pct_keeps_per_block_sizes():
    # Doan 1 dich dai gap 4 lan -> co chung < 70% co goc -> khong ap co
    # chung: doan ngan giu co rieng, doan dai co theo khung cua no.
    class _VeryLong(_Fake):
        def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
            if text.startswith("Bản dịch"):
                return text
            if text.startswith("Renal"):
                return "Bản dịch rất dài: " + (text + " ") * 4
            return super().translate_paragraph(text, src, dst, glossary, specialty)

    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 150, 523, 190),
                          "Short note here, and the dose should be reviewed after one week "
                          "in the clinic with blood pressure measured.",
                          fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _VeryLong())
    assert rep["translated_blocks"] == 2, rep
    sz = [sp["size"] for b in o[0].get_text("dict")["blocks"] for ln in b.get("lines", [])
          for sp in ln["spans"] if sp["text"].strip()]
    assert sz and max(sz) >= 10.0, sz  # doan ngan khong bi keo xuong


@case
def C3_short_sentence_in_one_column_does_not_shrink_other_column():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 150, 523, 190),
                          "Short note here, and the dose should be reviewed after one week.",
                          fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _Long())
    sz = [sp["size"] for b in o[0].get_text("dict")["blocks"] for ln in b.get("lines", [])
          for sp in ln["spans"] if sp["text"].strip()]
    assert sz and max(sz) >= 9.25, sz  # co chung nhom (9.25), khong phai 10.5 rieng


# ---------------------------------------------------------------- fix45 digital_c
def _ital_cmax_page(doc):
    pg = doc.new_page(width=595, height=842)
    x = 72
    for t, f, sz, dy in (("The peak level ", "tiit", 10.5, 0), ("C", "tiit", 10.5, 0), ("max", "tiit", 7, 2),
                         (" is reached after two hours in most adults.", "tiit", 10.5, 0)):
        pg.insert_text((x, 150 + dy), t, fontname=f, fontsize=sz)
        x += fitz.get_text_length(t, fontname=f, fontsize=sz)


@case
def C1_all_italic_paragraph_keeps_subscript():
    # truoc: doan nghieng toan bo -> _inline_atoms tra None -> "max" bi dich mat
    b = P.extract_blocks(_one_page(_ital_cmax_page))[0]
    send, atoms = P._inline_atoms(b)
    assert ["".join(p[0] for p in a["parts"]) for a in atoms] == ["Cmax"], atoms
    s, o, rep = _run_pdf(_ital_cmax_page)
    ch = _chars(o[0], fitz.Rect(60, 120, 560, 260))
    small = "".join(c[0] for c in ch if c[2] < 9)
    assert "max" in small, ch
    base = [c[4] for c in ch if c[0] == "C" and c[2] >= 9]
    low = [c[4] for c in ch if c[2] < 9]
    assert base and low and min(low) > max(base) - 0.5, (base, low)  # chi so thap hon dong


def _cells_page(doc):
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(72, 60, 523, 100), _BODY, fontname="tiro", fontsize=10.5)
    xs, ys = (72, 200, 330, 523), (120, 150, 180, 210)
    for x in xs:
        pg.draw_line((x, ys[0]), (x, ys[-1]))
    for y in ys:
        pg.draw_line((xs[0], y), (xs[-1], y))
    words = (("Drug", "Dose", "Interval"), ("Vancomycin", "15 mg/kg", "Every twelve hours"),
             ("Gentamicin", "5 mg/kg", "Once daily"))
    for r, row in enumerate(words):
        for c, w in enumerate(row):
            pg.insert_text((xs[c] + 4, ys[r] + 19), w, fontname="tiro", fontsize=9.5)
    pg.insert_textbox(fitz.Rect(72, 230, 523, 270), _BODY, fontname="tiro", fontsize=10.5)


@case
def C2_shared_size_pass_runs_on_page_with_table_and_cells_keep_padding():
    # truoc: KeyError('bbox') tren o bang -> bo qua CA buoc co chu chung cua trang
    s, o, rep = _run_pdf(_cells_page, _Long())
    assert rep.get("consistent_groups") is not None and not rep.get("consistent_error"), rep
    vx = (200, 330, 523)
    for b in o[0].get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            x0, y0, x1, _y1 = ln["bbox"]
            if 120 < y0 < 210:
                right = min(v for v in vx if v > x0 + 2)
                assert right - x1 >= 3.5, ("chu cham duong ke", ln["bbox"], right)


@case
def C3_italic_paragraph_same_size_as_body():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 523, 130), _BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 150, 523, 190), _BODY, fontname="tiit", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 210, 523, 250), _BODY, fontname="tiro", fontsize=10.5)
    s, o, rep = _run_pdf(build, _Long())
    per = {}
    for b in o[0].get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                if sp["text"].strip():
                    per.setdefault(round(b["bbox"][1] // 60), set()).add(round(sp["size"], 2))
    sizes = sorted({max(v) for v in per.values()})
    assert len(sizes) == 1, per


@case
def C4_glued_unit_superscript_no_space():
    def build(doc):
        pg = doc.new_page(width=595, height=842)
        x = 72
        for t, sz, dy in (("The dose is 25 mg/m", 10.5, 0), ("2", 7, -4), (" given once daily by infusion.", 10.5, 0)):
            pg.insert_text((x, 150 + dy), t, fontname="tiro", fontsize=sz)
            x += fitz.get_text_length(t, fontname="tiro", fontsize=sz)
    s, o, rep = _run_pdf(build)
    t = " ".join(o[0].get_text().split())
    assert "mg/m2" in t and "mg/ m" not in t, t
    assert not [w for w in rep.get("warnings", []) if "Thiếu số" in w], rep.get("warnings")


if __name__ == "__main__":
    ok = sum(1 for _n, p, _e in RESULTS if p)
    for n, p, e in RESULTS:
        print(("ok   " if p else "FAIL ") + n)
        if not p:
            print(e)
    print(f"{'PASSED' if ok == len(RESULTS) else 'FAILED'} {ok}/{len(RESULTS)}")
    sys.exit(0 if ok == len(RESULTS) else 1)
