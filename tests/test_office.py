"""Test dich Office (DOCX/XLSX/PPTX) giu nguyen dinh dang + chuyen nganh Logistics.
Chay:  python tests/test_office.py
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app.office import format_office_report, office_output_path, translate_office
from app.translator import Translator

tmp = tempfile.mkdtemp()
opts = {
    "src_lang": "en",
    "dst_lang": "vi",
    "specialty": "logistics",
    "glossary": {},
    "medical_glossary": False,
}


class FakeTranslator:
    MAP = {
        "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
        "Heart failure is a common condition.": "Suy tim là bệnh thường gặp.",
        "Cardiology Basics": "Tim mạch cơ bản",
        "Container loaded at port.": "Container đã xếp tại cảng.",
        "The freight forwarder booked a full container load.": "Công ty giao nhận đã đặt hàng nguyên container.",
        "Total weight": "Tổng trọng lượng",
        "Gross weight": "Tổng trọng lượng",
        "Description": "Mô tả",
        "Quantity": "Số lượng",
        "Delivery term: free on board.": "Điều khoản giao hàng: giao lên tàu.",
        "The heart pumps blood through the body. Heart failure is a common condition.": "Tim bơm máu đi khắp cơ thể. Suy tim là bệnh thường gặp.",
    }

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.MAP.get(text.strip(), "[VI] " + text)

    def translate_paragraph(self, para, src, dst, glossary=None, specialty="general"):
        return self.translate_text(para, src, dst, glossary, specialty)


# ------------------------------------------------------------------ DOCX
from docx import Document
from docx.shared import Pt, RGBColor

src_docx = os.path.join(tmp, "sample.docx")
doc = Document()
doc.add_heading("Cardiology Basics", level=1)
p = doc.add_paragraph()
r1 = p.add_run("The heart pumps blood through the body.")
r1.bold = True
r1.font.size = Pt(12)
r1.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
p.add_run(" Heart failure is a common condition.")
t = doc.add_table(rows=2, cols=2)
t.cell(0, 0).text = "Total weight"
t.cell(0, 1).text = "12.5 kg"
t.cell(1, 0).text = "Container loaded at port."
t.cell(1, 1).text = "MSKU1234567"
sec = doc.sections[0]
sec.header.paragraphs[0].text = "Delivery term: free on board."
doc.save(src_docx)

out_docx = office_output_path(src_docx)
rep = translate_office(src_docx, out_docx, FakeTranslator(), opts)
print(format_office_report(rep))
check("docx: dich xong", os.path.exists(out_docx))
d2 = Document(out_docx)
texts = [p.text for p in d2.paragraphs]
check("docx: tieu de da dich", "Tim mạch cơ bản" in texts, str(texts))
body = [p for p in d2.paragraphs if "Tim bơm máu" in p.text]
check("docx: doan da dich", len(body) == 1, str(texts))
if body:
    runs = body[0].runs
    check(
        "docx: run dau giu dam + co 12pt + mau do",
        runs[0].bold and runs[0].font.size == Pt(12) and str(runs[0].font.color.rgb) == "C00000",
        f"bold={runs[0].bold} size={runs[0].font.size} color={runs[0].font.color.rgb}",
    )
    check(
        "docx: run thua da xoa sach",
        all(r.text == "" for r in runs[1:]),
        str([r.text for r in runs]),
    )
check("docx: bang - o chu da dich", d2.tables[0].cell(0, 0).text == "Tổng trọng lượng")
check("docx: bang - o so 12.5 kg giu nguyen", d2.tables[0].cell(0, 1).text == "12.5 kg")
check("docx: bang - ma container giu nguyen", d2.tables[0].cell(1, 1).text == "MSKU1234567")
check(
    "docx: header da dich",
    "giao lên tàu" in Document(out_docx).sections[0].header.paragraphs[0].text,
)

# ------------------------------------------------------------------ XLSX
from openpyxl import Workbook, load_workbook

src_xlsx = os.path.join(tmp, "sample.xlsx")
wb = Workbook()
ws = wb.active
ws["A1"] = "Description"
ws["B1"] = "Quantity"
ws["A2"] = "The freight forwarder booked a full container load."
ws["B2"] = 1250
ws["A3"] = "MSKU1234567"
ws["B3"] = "=SUM(B2:B2)"
ws["A4"] = "12.5 kg"
wb.save(src_xlsx)

out_xlsx = office_output_path(src_xlsx)
rep = translate_office(src_xlsx, out_xlsx, FakeTranslator(), opts)
print(format_office_report(rep))
check("xlsx: dich xong", os.path.exists(out_xlsx))
ws2 = load_workbook(out_xlsx).active
check("xlsx: o chu da dich", "giao nhận" in str(ws2["A2"].value), str(ws2["A2"].value))
check("xlsx: o so giu nguyen", ws2["B2"].value == 1250)
check("xlsx: cong thuc giu nguyen", ws2["B3"].value == "=SUM(B2:B2)", str(ws2["B3"].value))
check("xlsx: ma container giu nguyen", ws2["A3"].value == "MSKU1234567")
check("xlsx: o chi co so+don vi giu nguyen", ws2["A4"].value == "12.5 kg")

# ------------------------------------------------------------------ PPTX
from pptx import Presentation
from pptx.util import Inches

src_pptx = os.path.join(tmp, "sample.pptx")
prs = Presentation()
slide = prs.slides.add_slide(prs.slide_layouts[1])
slide.shapes.title.text = "Cardiology Basics"
slide.placeholders[1].text = "The heart pumps blood through the body."
slide2 = prs.slides.add_slide(prs.slide_layouts[5])
slide2.shapes.title.text = "Delivery term: free on board."
tbl_shape = slide2.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1))
tbl_shape.table.cell(0, 0).text = "Gross weight"
tbl_shape.table.cell(0, 1).text = "12.5 kg"
prs.save(src_pptx)

out_pptx = office_output_path(src_pptx)
rep = translate_office(src_pptx, out_pptx, FakeTranslator(), opts)
print(format_office_report(rep))
check("pptx: dich xong", os.path.exists(out_pptx))
p2 = Presentation(out_pptx)
check("pptx: so slide giu nguyen", len(p2.slides) == 2)
check(
    "pptx: tieu de slide 1 da dich",
    p2.slides[0].shapes.title.text == "Tim mạch cơ bản",
    p2.slides[0].shapes.title.text,
)
check("pptx: noi dung slide 1 da dich", "Tim bơm máu" in p2.slides[0].placeholders[1].text)
check(
    "pptx: tieu de slide 2 da dich (logistics)",
    "giao lên tàu" in p2.slides[1].shapes.title.text,
    p2.slides[1].shapes.title.text,
)
tbl2 = [s for s in p2.slides[1].shapes if s.has_table][0].table
check("pptx: o bang da dich", tbl2.cell(0, 0).text == "Tổng trọng lượng")
check("pptx: o so trong bang giu nguyen", tbl2.cell(0, 1).text == "12.5 kg")

# ------------------------------------------------------------------ Logistics qua Translator that
real = Translator(
    {
        "translate_provider": "google",
        "translate_delay": 0,
        "translate_free_only": True,
        "medical_glossary": False,
        "glossary": {},
    }
)
real.translate_raw = lambda text, src, dst: "[VI] " + text
out = real.translate_paragraph(
    "Container MSKU1234567 loaded at VNSGN. B/L MSKU123456789, HS code 8471.30.10, GW 12.5 kg.",
    "en",
    "vi",
    {},
    "logistics",
)
print("logistics end-to-end:", out)
check("logistics: ma container song sot qua dich", "MSKU1234567" in out, out)
check("logistics: so B/L song sot", "MSKU123456789" in out, out)
check("logistics: ma HS song sot", "8471.30.10" in out, out)
check("logistics: trong luong song sot", "12.5 kg" in out, out)
check("logistics: ma cang song sot", "VNSGN" in out, out)
out2 = real.translate_paragraph(
    "Delivery term: free on board. The delivery order is ready.", "en", "vi", {}, "logistics"
)
print("logistics delivery:", out2)
check(
    "logistics: 'delivery' khong bi dich thanh sinh de",
    "sinh" not in out2.lower() and "đẻ" not in out2.lower(),
    out2,
)
check("logistics: 'delivery order' dich dung", "lệnh giao hàng" in out2, out2)

# ------------------------------------------------------------------ Hoi quy R3
# (Nhom R3-A) Moi check mo lai file DA DICH va doc noi dung / dinh
# dang that tu file - khong check kieu "chay khong crash la pass".
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from lxml import etree
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from PIL import Image
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE

SENT2 = "The liver filters blood every day."
VI2 = "[VI] " + SENT2


def _docx_xml(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8")


def _part_xml(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode("utf-8") if name in z.namelist() else ""


def _zip_names(path):
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def _add_word_part(doc, partname, content_type, rel_type, root_xml):
    part = Part(
        PackURI(partname),
        content_type,
        etree.tostring(
            parse_xml(root_xml), xml_declaration=True, encoding="UTF-8", standalone=True
        ),
        doc.part.package,
    )
    doc.part.relate_to(part, rel_type)


# --- R3-DOCX: field / anh inline / break-tab / page break / chu bi xoa ---
src_r3 = os.path.join(tmp, "r3.docx")
doc = Document()
p = doc.add_paragraph()
p._p.append(parse_xml('<w:r {}><w:fldChar w:fldCharType="begin"/></w:r>'.format(nsdecls("w"))))
p._p.append(
    parse_xml('<w:r {}><w:instrText xml:space="preserve"> REF _Ref123 \\h </w:instrText></w:r>'.format(nsdecls("w")))
)
p._p.append(parse_xml('<w:r {}><w:fldChar w:fldCharType="separate"/></w:r>'.format(nsdecls("w"))))
p.add_run(SENT2)
p._p.append(parse_xml('<w:r {}><w:fldChar w:fldCharType="end"/></w:r>'.format(nsdecls("w"))))
_img = Image.new("RGB", (20, 20), "blue")
_ipath = os.path.join(tmp, "r3.png")
_img.save(_ipath)
p = doc.add_paragraph()
p.add_run(SENT2 + " ")
p.add_run().add_picture(_ipath, width=200000)
p = doc.add_paragraph()
p.add_run("The liver filters")
_rbr = p.add_run()
_rbr._r.append(parse_xml('<w:br {}/>'.format(nsdecls("w"))))
p.add_run(" blood every day.")
p = doc.add_paragraph()
p.add_run("The liver filters")
_rtab = p.add_run()
_rtab._r.append(parse_xml('<w:tab {}/>'.format(nsdecls("w"))))
p.add_run(" blood every day.")
p = doc.add_paragraph(SENT2)
p.add_run().add_break(WD_BREAK.PAGE)
p = doc.add_paragraph()
p.add_run("Kept text here.")
p._p.append(
    parse_xml(
        '<w:del {} w:id="0"><w:r><w:delText>{}</w:delText></w:r></w:del>'.format(nsdecls("w"), SENT2)
    )
)
doc.save(src_r3)
out_r3 = office_output_path(src_r3)
rep_r3 = translate_office(src_r3, out_r3, FakeTranslator(), opts)
xml_r3 = _docx_xml(out_r3)
check(
    "r3-docx: field fldChar/begin-separate-end con nguyen",
    all(s in xml_r3 for s in ('fldCharType="begin"', 'fldCharType="separate"', 'fldCharType="end"')),
    xml_r3[:400],
)
check("r3-docx: ma field instrText con nguyen", "REF _Ref123" in xml_r3)
check("r3-docx: ket qua field da dich", xml_r3.count(VI2) == 3, f"VI2 count={xml_r3.count(VI2)}")
check("r3-docx: anh inline con trong file", "w:drawing" in xml_r3)
check(
    "r3-docx: file anh van con trong zip",
    any(n.startswith("word/media/") for n in _zip_names(out_r3)),
)
check("r3-docx: break o run sau giu dung 1 cai", xml_r3.count("<w:br") == 2, "br+page")
check("r3-docx: page break giu nguyen", 'w:type="page"' in xml_r3)
check("r3-docx: tab o run sau giu dung 1 cai", xml_r3.count("<w:tab") == 1)
check(
    "r3-docx: chu bi xoa (w:del) KHONG bi dich",
    ("<w:delText>" + SENT2 + "</w:delText>") in xml_r3,
)
check("r3-docx: khong warning", rep_r3["warnings"] == [], str(rep_r3["warnings"]))
d_r3 = Document(out_r3)
check(
    "r3-docx: mo lai duoc, doan field dich dung",
    d_r3.paragraphs[0].text == VI2,
    repr(d_r3.paragraphs[0].text),
)

# --- R3-DOCX: header/footer table, bang long, footnote/endnote/comment, sdt, link, textbox ---
src_r3b = os.path.join(tmp, "r3b.docx")
doc = Document()
sec = doc.sections[0]
_tbl = doc.add_table(rows=1, cols=1)
_tbl.cell(0, 0).text = SENT2
_el = _tbl._tbl
doc.element.body.remove(_el)
sec.header._element.append(_el)
_tbl2 = doc.add_table(rows=1, cols=1)
_tbl2.cell(0, 0).text = SENT2
_el2 = _tbl2._tbl
doc.element.body.remove(_el2)
sec.footer._element.append(_el2)
outer = doc.add_table(rows=1, cols=1)
outer.cell(0, 0).text = "Outer cell text here."
_tc = outer.cell(0, 0)._tc
_tc.append(
    parse_xml(
        '<w:tbl {}><w:tr><w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'.format(nsdecls("w"), SENT2)
    )
)
_add_word_part(
    doc,
    "/word/footnotes.xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
    RT.FOOTNOTES,
    '<w:footnotes {}><w:footnote w:id="1"><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:footnote>'
    "</w:footnotes>".format(nsdecls("w"), SENT2),
)
_add_word_part(
    doc,
    "/word/endnotes.xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml",
    RT.ENDNOTES,
    '<w:endnotes {}><w:endnote w:id="1"><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:endnote>'
    "</w:endnotes>".format(nsdecls("w"), SENT2),
)
_add_word_part(
    doc,
    "/word/comments.xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
    RT.COMMENTS,
    '<w:comments {}><w:comment w:id="0" w:author="Reviewer" w:date="2026-01-01T00:00:00Z">'
    '<w:p><w:r><w:t>{}</w:t></w:r></w:p></w:comment></w:comments>'.format(nsdecls("w"), SENT2),
)
doc.element.body.append(
    parse_xml(
        '<w:sdt {}><w:sdtPr><w:alias w:val="cc"/></w:sdtPr><w:sdtContent><w:p><w:r><w:t>{}'
        "</w:t></w:r></w:p></w:sdtContent></w:sdt>".format(nsdecls("w"), SENT2)
    )
)
p = doc.add_paragraph()
p._p.append(
    parse_xml(
        '<w:hyperlink {} w:anchor="bm1"><w:r><w:t>{}</w:t></w:r></w:hyperlink>'.format(nsdecls("w"), SENT2)
    )
)
p = doc.add_paragraph()
r = p.add_run()
r._r.append(
    parse_xml(
        '<w:pict xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:v="urn:schemas-microsoft-com:vml"><v:shape style="width:200pt;height:50pt">'
        f"<v:textbox><w:txbxContent><w:p><w:r><w:t>{SENT2}</w:t></w:r></w:p></w:txbxContent>"
        "</v:textbox></v:shape></w:pict>"
    )
)
doc.save(src_r3b)
out_r3b = office_output_path(src_r3b)
rep_r3b = translate_office(src_r3b, out_r3b, FakeTranslator(), opts)
xml_r3b = _docx_xml(out_r3b)
d_r3b = Document(out_r3b)
check(
    "r3-docx: o bang trong header da dich",
    d_r3b.sections[0].header.tables[0].cell(0, 0).text == VI2,
)
check(
    "r3-docx: o bang trong footer da dich",
    d_r3b.sections[0].footer.tables[0].cell(0, 0).text == VI2,
)
check(
    "r3-docx: o ngoai cua bang long da dich",
    d_r3b.tables[0].cell(0, 0).paragraphs[0].text == "[VI] Outer cell text here.",
    repr(d_r3b.tables[0].cell(0, 0).text),
)
check(
    "r3-docx: bang long + sdt + link + textbox da dich (doc lai XML)",
    xml_r3b.count(VI2) == 4,
    f"VI2 count={xml_r3b.count(VI2)}",
)
check("r3-docx: hyperlink con nguyen", "<w:hyperlink" in xml_r3b and 'w:anchor="bm1"' in xml_r3b)
check("r3-docx: textbox con nguyen", "w:txbxContent" in xml_r3b)
check(
    "r3-docx: footnote da dich",
    VI2 in _part_xml(out_r3b, "word/footnotes.xml"),
    _part_xml(out_r3b, "word/footnotes.xml")[:200],
)
check("r3-docx: endnote da dich", VI2 in _part_xml(out_r3b, "word/endnotes.xml"))
_fn_xml = _part_xml(out_r3b, "word/comments.xml")
check("r3-docx: comment da dich", VI2 in _fn_xml)
check("r3-docx: comment giu ten tac gia", 'w:author="Reviewer"' in _fn_xml)
check("r3-docx: khong warning", rep_r3b["warnings"] == [], str(rep_r3b["warnings"]))

# --- R3-DOCX/XLSX/PPTX: file rong + file chi co anh ---
doc = Document()
p = doc.add_paragraph()
p.add_run().add_picture(_ipath, width=200000)
src_imgonly = os.path.join(tmp, "imgonly.docx")
doc.save(src_imgonly)
out_imgonly = office_output_path(src_imgonly)
rep_io = translate_office(src_imgonly, out_imgonly, FakeTranslator(), opts)
check(
    "r3-docx: file chi co anh dich xong, anh con",
    rep_io["translated"] == 0 and "w:drawing" in _docx_xml(out_imgonly),
    str(rep_io),
)
for _kind, _mk, _ext in [
    ("docx", lambda: Document().save(os.path.join(tmp, "e2.docx")), "docx"),
    ("xlsx", lambda: Workbook().save(os.path.join(tmp, "e2.xlsx")), "xlsx"),
    ("pptx", lambda: Presentation().save(os.path.join(tmp, "e2.pptx")), "pptx"),
]:
    _mk()
    _rep = translate_office(
        os.path.join(tmp, f"e2.{_ext}"), os.path.join(tmp, f"e2-vi.{_ext}"),
        FakeTranslator(), opts,
    )
    check(f"r3-empty: file {_ext} rong dich xong, 0 doan", _rep["translated"] == 0, str(_rep))

# --- R3-XLSX: o rich-text, comment, sheet an, tieu de bieu do ---
src_rx = os.path.join(tmp, "r3.xlsx")
wb = Workbook()
ws = wb.active
ws["A1"] = CellRichText(
    TextBlock(InlineFont(sz=14, b=True, color="FF0000"), "The liver "),
    TextBlock(InlineFont(sz=10, i=True), "filters blood every day."),
)
ws["A2"] = CellRichText(TextBlock(InlineFont(sz=12), "12.5 kg"))
ws["A3"] = "Plain note here."
ws["A3"].comment = Comment(SENT2, "Reviewer")
ws["A4"] = SENT2
ws["B1"] = 5
ws["B2"] = 7
hid = wb.create_sheet("Hidden")
hid.sheet_state = "hidden"
hid["A1"] = SENT2
ch = BarChart()
ch.title = SENT2
ch.x_axis.title = SENT2
ch.y_axis.title = SENT2
ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=2), titles_from_data=False)
ws.add_chart(ch, "D1")
wb.save(src_rx)
out_rx = office_output_path(src_rx)
rep_rx = translate_office(src_rx, out_rx, FakeTranslator(), opts)
wb2 = load_workbook(out_rx, rich_text=True)
ws2 = wb2.active
_v = ws2["A1"].value
check("r3-xlsx: o rich-text da dich", isinstance(_v, CellRichText) and str(_v) == VI2, repr(_v))
check(
    "r3-xlsx: o rich-text giu dam + co 14pt cua doan dau",
    isinstance(_v, CellRichText) and _v[0].font.b and _v[0].font.sz == 14.0,
    repr(getattr(_v[0], "font", None)) if isinstance(_v, CellRichText) else repr(_v),
)
check(
    "r3-xlsx: o rich-text giu mau do cua doan dau",
    isinstance(_v, CellRichText) and _v[0].font.color.rgb == "00FF0000",
    repr(getattr(_v[0], "font", None)) if isinstance(_v, CellRichText) else repr(_v),
)
_v2 = ws2["A2"].value
check(
    "r3-xlsx: o rich-text khong can dich van giu dinh dang",
    isinstance(_v2, CellRichText) and str(_v2) == "12.5 kg" and _v2[0].font.sz == 12.0,
    repr(_v2),
)
check(
    "r3-xlsx: comment da dich + giu tac gia",
    ws2["A3"].comment is not None
    and ws2["A3"].comment.text == VI2
    and ws2["A3"].comment.author == "Reviewer",
    str(ws2["A3"].comment.text if ws2["A3"].comment else None),
)
check(
    "r3-xlsx: sheet an da dich nhung van an",
    wb2["Hidden"]["A1"].value == VI2 and wb2["Hidden"].sheet_state == "hidden",
    str(wb2["Hidden"]["A1"].value),
)
_ch2 = ws2._charts[0]
check(
    "r3-xlsx: tieu de bieu do da dich",
    [r.t for p in _ch2.title.tx.rich.p for r in p.r] == [VI2],
)
check(
    "r3-xlsx: tieu de truc ngang/doc da dich",
    [r.t for p in _ch2.x_axis.title.tx.rich.p for r in p.r] == [VI2]
    and [r.t for p in _ch2.y_axis.title.tx.rich.p for r in p.r] == [VI2],
)
check("r3-xlsx: khong warning", rep_rx["warnings"] == [], str(rep_rx["warnings"]))

# --- R3-PPTX: ghi chu slide, tieu de bieu do + truc, bieu do tron (khong truc) ---
src_rp = os.path.join(tmp, "r3.pptx")
prs = Presentation()
slide = prs.slides.add_slide(prs.slide_layouts[1])
slide.shapes.title.text = SENT2
slide.placeholders[1].text = SENT2
slide.notes_slide.notes_text_frame.text = SENT2
slide2 = prs.slides.add_slide(prs.slide_layouts[5])
cd = CategoryChartData()
cd.categories = ["A", "B"]
cd.add_series("S1", (1, 2))
pie = slide2.shapes.add_chart(
    XL_CHART_TYPE.PIE, Inches(1), Inches(1), Inches(3), Inches(3), cd
).chart
pie.has_title = True
pie.chart_title.text_frame.text = SENT2
col = slide2.shapes.add_chart(
    XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(4), Inches(1), Inches(3), Inches(3), cd
).chart
col.has_title = True
col.chart_title.text_frame.text = SENT2
col.category_axis.has_title = True
col.category_axis.axis_title.text_frame.text = SENT2
col.value_axis.has_title = True
col.value_axis.axis_title.text_frame.text = SENT2
prs.save(src_rp)
out_rp = office_output_path(src_rp)
rep_rp = translate_office(src_rp, out_rp, FakeTranslator(), opts)
p2 = Presentation(out_rp)
check("r3-pptx: so slide giu nguyen", len(p2.slides) == 2)
check(
    "r3-pptx: ghi chu slide da dich",
    p2.slides[0].notes_slide.notes_text_frame.text == VI2,
    p2.slides[0].notes_slide.notes_text_frame.text,
)
_charts = [s.chart for s in p2.slides[1].shapes if s.has_chart]
check("r3-pptx: bieu do tron dich tieu de, khong crash", _charts[0].chart_title.text_frame.text == VI2)
check("r3-pptx: bieu do cot dich tieu de", _charts[1].chart_title.text_frame.text == VI2)
check(
    "r3-pptx: tieu de truc ngang/doc da dich",
    _charts[1].category_axis.axis_title.text_frame.text == VI2
    and _charts[1].value_axis.axis_title.text_frame.text == VI2,
)
# v1.6.8.1: ban dich gia "[VI] ..." dai hon khung tieu de -> buoc tu kiem (R4) duoc phep thu nho chu + ghi chu Can soat;
# ngoai ghi chu tu kiem do thi KHONG duoc co canh bao nao.
_fitn = list(rep_rp.get("fit_notes") or [])
# v1.6.8.1: nhan bieu do da dich -> 1 dong Can soat ve bang du lieu nhung. 1.6.8.2 B2: bang du lieu nhung DA dong
# bo theo nhan (python-pptx ghi o nhan dung chu nhan) -> cau "van tieng goc" khong con dung -> KHONG con dong nao.
_chn = [w for w in rep_rp["warnings"] if "Sửa dữ liệu" in w]
check("r3-pptx: nhan bieu do -> bang du lieu nhung da dong bo (khong con ghi chu 'van tieng goc')",
      len(_chn) == 0 and rep_rp.get("chart_embed_cells", 0) > 0 and not rep_rp.get("chart_embed_missed"), _chn)
_fitn += _chn
check("r3-pptx: khong warning (ngoai ghi chu tu kiem R4)", [w for w in rep_rp["warnings"] if w not in _fitn] == [],
      str(rep_rp["warnings"]))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
