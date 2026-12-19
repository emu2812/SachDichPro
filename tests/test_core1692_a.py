"""1.6.9.2 Lane A: kiem tra Word/Excel sau dich + ghi chu/binh luan.

Du lieu tong hop, dich gia, 0 mang, 0 Google/Lens that. COM Word/Excel
that chay o cong PC rieng; o day COM qua script gia
(SACHDICH_TEST_COM_VERIFY) de khoa duong tich hop.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))

import base64  # noqa: E402
import datetime  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name
          + (f"  {extra}" if extra and not cond else ""))


from app import core1692_a as C  # noqa: E402
from app.office import translate_office  # noqa: E402

tmp = tempfile.mkdtemp(prefix="sd1692a_")
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
        "glossary": {}, "picture_text_redraw": False}


class FakeTranslator:
    MAP = {
        "Quarterly report": "Báo cáo quý",
        "The clinic opens every morning.": "Phòng khám mở mỗi sáng.",
        "Running head text": "Chữ đầu trang",
        "Footer note text": "Chữ chân trang",
        "Dose": "Liều",
        "Footnote explains the dose.": "Chú thích giải thích liều.",
        "Comment asks to verify.": "Bình luận yêu cầu kiểm tra.",
        "Revenue": "Doanh thu",
        "Cell note explains revenue.": "Ghi chú ô giải thích doanh thu.",
        "Slide title": "Tiêu đề trang chiếu",
        "Speaker notes explain the chart.": "Ghi chú giải thích biểu đồ.",
    }

    def translate_text(self, text, src, dst, glossary=None,
                       specialty="general", progress=None):
        if "KEEPFAIL" in text:
            raise RuntimeError("gia lap loi dich")
        return self.MAP.get(text.strip(), "[VI] " + text)

    def translate_paragraph(self, para, src, dst, glossary=None,
                            specialty="general"):
        return self.translate_text(para, src, dst, glossary, specialty)


def zip_edit(path, out, replace=None, add=None, drop=()):
    replace, add = replace or {}, add or {}
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            if info.filename in drop:
                continue
            data = replace.get(info.filename)
            if callable(data):
                data = data(zin.read(info.filename))
            zout.writestr(info, data if data is not None
                          else zin.read(info.filename))
        for name, data in add.items():
            zout.writestr(name, data)
    return out


def part_text(path, part):
    with zipfile.ZipFile(path) as z:
        return z.read(part).decode("utf-8", "replace")


PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")

# ------------------------------------------------------------------ DOCX
from docx import Document  # noqa: E402

src_docx = os.path.join(tmp, "src.docx")
doc = Document()
doc.add_heading("Quarterly report", level=1)
doc.add_paragraph("The clinic opens every morning.")
tbl = doc.add_table(rows=2, cols=2)
tbl.cell(0, 0).text = "Dose"
tbl.cell(0, 1).text = "5 mg"
tbl.cell(1, 0).text = "Dose"
tbl.cell(1, 1).text = "10 mg"
png = os.path.join(tmp, "px.png")
with open(png, "wb") as fh:
    fh.write(PNG_1PX)
doc.add_picture(png)
sec = doc.sections[0]
sec.header.paragraphs[0].text = "Running head text"
sec.footer.paragraphs[0].text = "Footer note text"
doc.save(src_docx)

W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
        '2006/main"')
footnotes = (
    f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:footnotes {W_NS}>'
    '<w:footnote w:type="separator" w:id="0"><w:p><w:r>'
    '<w:separator/></w:r></w:p></w:footnote>'
    '<w:footnote w:id="1"><w:p><w:r><w:t>Footnote explains the dose.'
    '</w:t></w:r></w:p></w:footnote></w:footnotes>').encode()
comments = (
    f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:comments {W_NS}>'
    '<w:comment w:id="0" w:author="Tester"><w:p><w:r>'
    '<w:t>Comment asks to verify.</w:t></w:r></w:p></w:comment>'
    '</w:comments>').encode()


def _add_ct(data):
    t = data.decode()
    for part, ct in (
            ("/word/footnotes.xml",
             "application/vnd.openxmlformats-officedocument."
             "wordprocessingml.footnotes+xml"),
            ("/word/comments.xml",
             "application/vnd.openxmlformats-officedocument."
             "wordprocessingml.comments+xml")):
        t = t.replace("</Types>",
                      f'<Override PartName="{part}" ContentType="{ct}"/>'
                      "</Types>")
    return t.encode()


def _add_rels(data):
    t = data.decode()
    base = ("http://schemas.openxmlformats.org/officeDocument/2006/"
            "relationships/")
    t = t.replace(
        "</Relationships>",
        f'<Relationship Id="rId901" Type="{base}footnotes" '
        'Target="footnotes.xml"/>'
        f'<Relationship Id="rId902" Type="{base}comments" '
        'Target="comments.xml"/></Relationships>')
    return t.encode()


src_docx2 = os.path.join(tmp, "src_notes.docx")
zip_edit(src_docx, src_docx2,
         replace={"[Content_Types].xml": _add_ct,
                   "word/_rels/document.xml.rels": _add_rels},
         add={"word/footnotes.xml": footnotes,
              "word/comments.xml": comments})

units = C.note_units(src_docx2, ".docx")
check("docx: liet ke du chu thich + binh luan",
      [(u["kind"], u["text"]) for u in units] == [
          ("footnote", "Footnote explains the dose."),
          ("comment", "Comment asks to verify.")], str(units))

dst_docx = os.path.join(tmp, "dst.docx")
rep = translate_office(src_docx2, dst_docx, FakeTranslator(), dict(OPTS))
check("docx: file dich ra cung dinh dang", os.path.isfile(dst_docx))
check("docx: chu thich + binh luan da dich tai cho",
      "Chú thích giải thích liều." in part_text(dst_docx,
                                                "word/footnotes.xml")
      and "Bình luận yêu cầu kiểm tra." in part_text(
          dst_docx, "word/comments.xml"))
check("docx: dem ghi chu da dich = 2, giu goc = 0",
      rep.get("notes_translated") == 2 and rep.get("notes_kept") == 0,
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))
rev = [i for i in rep["verify1692"]["issues"]
       if i["severity"] != "info"]
check("docx: kiem tra sau dich khong bao loi oan", rev == [], str(rev))
st = rep["verify1692"]["stats"]
check("docx: thong ke bang/anh/dau-chan trang khop goc",
      st["tables_src"] == st["tables_dst"] == 1
      and st["pictures_src"] == st["pictures_dst"] == 1
      and st["header_footer_src"] == st["header_footer_dst"] == 2,
      str(st))

# Ban dich hong co y: mat dau trang, mat hang bang, mat anh, mojibake,
# phong cu -> tung loi bi bat + vang dung doan, khong chan file.
broken = os.path.join(tmp, "broken.docx")
with zipfile.ZipFile(dst_docx) as z:
    names = z.namelist()
header_part = next(n for n in names if "/header" in n)
media_part = next(n for n in names if n.startswith("word/media/"))


def _break_doc(data):
    t = data.decode()
    t = t.replace("Phòng khám mở mỗi sáng.",
                  "PhÃ²ng khÃ¡m má»Ÿ má»—i sÃ¡ng �")
    return t.encode()


zip_edit(dst_docx, broken,
         replace={"word/document.xml": _break_doc},
         drop=(header_part, media_part))
issues, _st = C.word_issues(src_docx2, broken)
kinds = [i["kind"] for i in issues]
check("docx hong: mat dau trang bi bat",
      "word_header_footer_missing" in kinds, str(kinds))
check("docx hong: mat anh bi bat", "word_picture_lost" in kinds,
      str(kinds))
check("docx hong: dau hong/mojibake bi bat + co toa do vang",
      any(i["kind"] == "word_diacritic_broken"
          and i.get("para_index") is not None for i in issues),
      str(issues))
res = C.verify_office(src_docx2, broken, ".docx")
check("docx hong: to vang dung doan dau hong",
      res["yellowed"] >= 1
      and 'w:highlight w:val="yellow"' in part_text(
          broken, "word/document.xml"))
res2 = C.verify_office(src_docx2, broken, ".docx")
check("docx hong: to vang lai khong dem trung", res2["yellowed"] == 0,
      str(res2["yellowed"]))

# Phong cu + chu co dau; dau/chan trang con nguyen goc.
legacy = os.path.join(tmp, "legacy.docx")


def _legacy_doc(data):
    t = data.decode()
    t = t.replace("Báo cáo quý",
                  'Báo cáo quý</w:t></w:r><w:r><w:rPr><w:rFonts '
                  'w:ascii="VNI-Times" w:hAnsi="VNI-Times"/></w:rPr>'
                  '<w:t>tiếng Việt')
    return t.encode()


zip_edit(dst_docx, legacy, replace={"word/document.xml": _legacy_doc})
issues, _st = C.word_issues(src_docx2, legacy)
check("docx: phong VNI + chu co dau bi bat",
      any(i["kind"] == "word_font_legacy" for i in issues), str(issues))

untr = os.path.join(tmp, "untr.docx")
zip_edit(dst_docx, untr,
         replace={header_part: lambda d: d.decode().replace(
             "Chữ đầu trang", "Running head text").encode()})
issues, _st = C.word_issues(src_docx2, untr)
check("docx: dau trang con nguyen goc bi bat",
      any(i["kind"] == "word_header_footer_untranslated"
          for i in issues), str(issues))

# Chu thich dich loi -> giu goc + vang + dem (khong chan file).
src_fail = os.path.join(tmp, "src_fail.docx")
zip_edit(src_docx2, src_fail, replace={
    "word/footnotes.xml": lambda d: d.replace(
        b"Footnote explains the dose.",
        b"KEEPFAIL footnote text here.")})
dst_fail = os.path.join(tmp, "dst_fail.docx")
rep = translate_office(src_fail, dst_fail, FakeTranslator(), dict(OPTS))
check("docx: chu thich dich loi van giao file + dem giu goc",
      os.path.isfile(dst_fail) and rep.get("notes_kept", 0) >= 1,
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))
check("docx: chu thich giu goc duoc to vang trong file",
      'w:highlight w:val="yellow"' in part_text(
          dst_fail, "word/footnotes.xml"))

# ------------------------------------------------------------------ XLSX
from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402

src_xlsx = os.path.join(tmp, "src.xlsx")
wb = Workbook()
ws = wb.active
ws.title = "Data"
ws["A1"] = "Revenue"
ws["B1"] = 1250.5
ws["B2"] = 250
ws["B3"] = "=SUM(B1:B2)"
ws["C1"] = datetime.datetime(2026, 12, 19, 8, 30)
ws["C1"].number_format = "yyyy-mm-dd hh:mm"
ws["D1"] = True
ws["A1"].comment = Comment("Cell note explains revenue.", "Tester")
ws2 = wb.create_sheet("Notes")
ws2["A1"] = "Revenue"
wb.save(src_xlsx)

units = C.note_units(src_xlsx, ".xlsx")
check("xlsx: liet ke ghi chu o kem dia chi o",
      len(units) == 1 and units[0]["kind"] == "cell_comment"
      and units[0]["cell"] == "A1"
      and units[0]["sheet_part"] is not None
      and units[0]["text"] == "Cell note explains revenue.",
      str(units))

dst_xlsx = os.path.join(tmp, "dst.xlsx")
rep = translate_office(src_xlsx, dst_xlsx, FakeTranslator(), dict(OPTS))
wb2 = load_workbook(dst_xlsx)
check("xlsx: ten sheet nguyen van",
      wb2.sheetnames == ["Data", "Notes"], str(wb2.sheetnames))
check("xlsx: cong thuc/so/ngay/logic nguyen van",
      wb2["Data"]["B3"].value == "=SUM(B1:B2)"
      and wb2["Data"]["B1"].value == 1250.5
      and wb2["Data"]["C1"].value == datetime.datetime(2026, 12, 19, 8, 30)
      and wb2["Data"]["D1"].value is True)
check("xlsx: ghi chu o da dich tai cho + dem",
      wb2["Data"]["A1"].comment is not None
      and "Ghi chú ô giải thích doanh thu."
      in wb2["Data"]["A1"].comment.text
      and rep.get("notes_translated") == 1
      and rep.get("notes_kept") == 0,
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))
rev = [i for i in rep["verify1692"]["issues"]
       if i["severity"] != "info"]
check("xlsx: kiem tra bao toan khong bao loi oan", rev == [], str(rev))
check("xlsx: dem cong thuc/so/ngay da doi chieu",
      rep["verify1692"]["stats"]["formulas"] == 1
      and rep["verify1692"]["stats"]["dates"] == 1,
      str(rep["verify1692"]["stats"]))

# Ban dich hong co y tung loai: cong thuc, so, ngay, ten sheet.
def _sheet_part(path, sheet="Data"):
    parts, _n = C._parts(path)
    return dict(C._xlsx_sheets(parts))[sheet]


spart = _sheet_part(dst_xlsx)
for name, mutate, kind, cell in (
        ("cong thuc", lambda t: t.replace("SUM(B1:B2)", "SUM(B1:B9)"),
         "excel_formula_changed", "B3"),
        ("so", lambda t: t.replace("1250.5", "1250.6"),
         "excel_number_changed", "B1"),
        ("ngay", lambda t: t.replace(
            str(int((datetime.datetime(2026, 12, 19, 8, 30)
                     - datetime.datetime(1899, 12, 30)).total_seconds()
                    // 86400)),
            "46000"), "excel_date_changed", "C1")):
    bad = os.path.join(tmp, f"bad_{kind}.xlsx")
    zip_edit(dst_xlsx, bad, replace={
        spart: lambda d, m=mutate: m(d.decode()).encode()})
    issues, _st = C.excel_issues(src_xlsx, bad)
    hit = [i for i in issues if i["kind"] == kind]
    check(f"xlsx hong: {name} doi bi bat dung sheet/o + muc tieu vang",
          len(hit) == 1 and hit[0]["sheet"] == "Data"
          and hit[0]["cell"] == cell and hit[0]["part"] == spart,
          str(issues))
    res = C.verify_office(src_xlsx, bad, ".xlsx", apply=False)
    check(f"xlsx hong: {name} tra muc tieu to vang o {cell}",
          ("i", spart, cell) in res["xlsx_flags"],
          str(res["xlsx_flags"]))

bad = os.path.join(tmp, "bad_sheet.xlsx")
zip_edit(dst_xlsx, bad, replace={
    "xl/workbook.xml": lambda d: d.decode().replace(
        'name="Data"', 'name="DuLieu"').encode()})
issues, _st = C.excel_issues(src_xlsx, bad)
check("xlsx hong: doi ten sheet bi bat",
      any(i["kind"] in ("excel_sheet_missing", "excel_sheet_renamed")
          for i in issues), str(issues))

# Ghi chu o dich loi -> giu goc, o duoc to vang (quy tac dinh dang co
# dieu kien san co), dem + liet ke.
src_xfail = os.path.join(tmp, "src_xfail.xlsx")
wb = load_workbook(src_xlsx)
wb["Data"]["A1"].comment = Comment("KEEPFAIL cell note text.", "Tester")
wb.save(src_xfail)
dst_xfail = os.path.join(tmp, "dst_xfail.xlsx")
rep = translate_office(src_xfail, dst_xfail, FakeTranslator(),
                       dict(OPTS))
check("xlsx: ghi chu dich loi van giao file + dem giu goc",
      os.path.isfile(dst_xfail) and rep.get("notes_kept", 0) >= 1,
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))
check("xlsx: o co ghi chu giu goc duoc to vang trong file",
      "FFFFFF00" in part_text(dst_xfail, "xl/styles.xml")
      and "conditionalFormatting" in part_text(dst_xfail, spart))

# ------------------------------------------------------------------ PPTX
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

src_pptx = os.path.join(tmp, "src.pptx")
prs = Presentation()
slide = prs.slides.add_slide(prs.slide_layouts[6])
box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4),
                               Inches(1))
box.text_frame.text = "Slide title"
notes = slide.notes_slide.notes_text_frame
notes.text = "Speaker notes explain the chart."
prs.save(src_pptx)

units = C.note_units(src_pptx, ".pptx")
check("pptx: liet ke ghi chu thuyet trinh",
      any(u["kind"] == "notes_slide"
          and u["text"] == "Speaker notes explain the chart."
          for u in units), str(units))
dst_pptx = os.path.join(tmp, "dst.pptx")
rep = translate_office(src_pptx, dst_pptx, FakeTranslator(), dict(OPTS))
prs2 = Presentation(dst_pptx)
check("pptx: ghi chu thuyet trinh da dich tai cho + dem",
      "Ghi chú giải thích biểu đồ."
      in prs2.slides[0].notes_slide.notes_text_frame.text
      and rep.get("notes_translated", 0) >= 1
      and rep.get("notes_kept") == 0,
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))

src_pfail = os.path.join(tmp, "src_pfail.pptx")
prs = Presentation(src_pptx)
prs.slides[0].notes_slide.notes_text_frame.text = \
    "KEEPFAIL speaker notes text."
prs.save(src_pfail)
dst_pfail = os.path.join(tmp, "dst_pfail.pptx")
rep = translate_office(src_pfail, dst_pfail, FakeTranslator(),
                       dict(OPTS))
with zipfile.ZipFile(dst_pfail) as z:
    notes_part = next(n for n in z.namelist()
                      if "notesSlides/notesSlide" in n)
check("pptx: ghi chu dich loi van giao file + dem + to vang",
      os.path.isfile(dst_pfail) and rep.get("notes_kept", 0) >= 1
      and "FFFF00" in part_text(dst_pfail, notes_part),
      str({k: rep.get(k) for k in ("notes_translated", "notes_kept")}))

# Binh luan luong Excel (threaded) + binh luan cu PowerPoint: phan
# XML rieng, dich tai cho qua luong chinh, dem nhu ghi chu khac.
src_threaded = os.path.join(tmp, "src_threaded.xlsx")
threaded = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<ThreadedComments xmlns="http://schemas.microsoft.com/office/'
    'spreadsheetml/2018/threadedcomments">'
    '<threadedComment ref="B1" id="{11111111-1111-1111-1111-111111111111}"'
    ' personId="{22222222-2222-2222-2222-222222222222}">'
    '<text>Cell note explains revenue.</text></threadedComment>'
    '</ThreadedComments>').encode()
zip_edit(src_xlsx, src_threaded,
         add={"xl/threadedComments/threadedComment1.xml": threaded})
units = C.note_units(src_threaded, ".xlsx")
check("xlsx: liet ke binh luan luong kem o",
      any(u["kind"] == "threaded_comment" and u["cell"] == "B1"
          for u in units), str(units))
dst_threaded = os.path.join(tmp, "dst_threaded.xlsx")
rep = translate_office(src_threaded, dst_threaded, FakeTranslator(),
                       dict(OPTS))
check("xlsx: binh luan luong da dich tai cho",
      "Ghi chú ô giải thích doanh thu." in part_text(
          dst_threaded, "xl/threadedComments/threadedComment1.xml"))

src_pcomment = os.path.join(tmp, "src_pcomment.pptx")
legacy_comment = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<p:cmLst xmlns:p="http://schemas.openxmlformats.org/'
    'presentationml/2006/main">'
    '<p:cm authorId="0" dt="2026-12-19T08:30:00" idx="1">'
    '<p:pos x="0" y="0"/><p:text>Comment asks to verify.</p:text>'
    '</p:cm></p:cmLst>').encode()
def _ppt_comment_ct(data):
    t = data.decode()
    return t.replace(
        "</Types>",
        '<Override PartName="/ppt/comments/comment1.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.presentationml'
        '.comments+xml"/></Types>').encode()


def _ppt_comment_rel(data):
    t = data.decode()
    return t.replace(
        "</Relationships>",
        '<Relationship Id="rId901" Type="http://schemas.openxmlformats'
        '.org/officeDocument/2006/relationships/comments" '
        'Target="../comments/comment1.xml"/></Relationships>').encode()


zip_edit(src_pptx, src_pcomment,
         replace={"[Content_Types].xml": _ppt_comment_ct,
                  "ppt/slides/_rels/slide1.xml.rels": _ppt_comment_rel},
         add={"ppt/comments/comment1.xml": legacy_comment})
units = C.note_units(src_pcomment, ".pptx")
check("pptx: liet ke binh luan cu",
      any(u["kind"] == "slide_comment"
          and u["text"] == "Comment asks to verify." for u in units),
      str(units))
dst_pcomment = os.path.join(tmp, "dst_pcomment.pptx")
rep = translate_office(src_pcomment, dst_pcomment, FakeTranslator(),
                       dict(OPTS))
check("pptx: binh luan cu da dich tai cho",
      "Bình luận yêu cầu kiểm tra." in part_text(
          dst_pcomment, "ppt/comments/comment1.xml"))

# ------------------------------------------------------------------ COM gia
fake_com = os.path.join(tmp, "fake_com.py")
with open(fake_com, "w", encoding="utf-8") as fh:
    fh.write(
        "import json, sys\n"
        "kind, src, pdf = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "if pdf:\n"
        "    open(pdf, 'wb').write(b'%PDF-fake')\n"
        "stats = ({'pages': 1, 'paragraphs': 9, 'tables': 1,"
        " 'inline_shapes': 1, 'header_footer_parts': 2,"
        " 'header_footer_chars': 30, 'footnotes': 1, 'endnotes': 0,"
        " 'comments': 1} if kind == 'word' else"
        " {'sheets': ['Data', 'Notes'], 'formulas': 1, 'numbers': 3,"
        " 'dates': 1, 'capped': False})\n"
        "print('SD_JSON ' + json.dumps(stats))\n")
os.environ["SACHDICH_TEST_COM_VERIFY"] = fake_com
try:
    pdf_out = os.path.join(tmp, "render.pdf")
    w = C.word_com_verify(dst_docx, pdf_out)
    check("COM gia: Word mo + ve PDF + thong ke",
          w.get("status") == "ok" and w.get("tables") == 1
          and os.path.isfile(pdf_out), str(w))
    e = C.excel_com_verify(dst_xlsx)
    check("COM gia: Excel mo + sheet/cong thuc",
          e.get("status") == "ok" and e.get("sheets") == ["Data", "Notes"]
          and e.get("formulas") == 1, str(e))
    check("COM gia: doi chieu khop thi khong bao",
          C.compare_word_com(w, w) == []
          and C.compare_excel_com(e, e) == [])
    w_bad = dict(w, tables=0, comments=0)
    check("COM gia: Word that doc thieu bang/binh luan bi bat",
          len(C.compare_word_com(w, w_bad)) == 2)
    e_bad = dict(e, sheets=["DuLieu", "Notes"], formulas=0)
    check("COM gia: Excel that doc lech sheet/cong thuc bi bat",
          len(C.compare_excel_com(e, e_bad)) == 2)
    # Tich hop qua translate_office voi COM bat: khong chan file.
    dst_com = os.path.join(tmp, "dst_com.docx")
    rep = translate_office(src_docx2, dst_com, FakeTranslator(),
                           dict(OPTS, word_com_verify=True))
    check("COM gia: tich hop translate_office ghi thong ke COM",
          os.path.isfile(dst_com)
          and rep["verify1692"]["com"]["dst"]["status"] == "ok",
          str(rep.get("verify1692", {}).get("com")))
finally:
    del os.environ["SACHDICH_TEST_COM_VERIFY"]

# File hong/khong doc duoc: kiem tra khong raise, khong bao sai.
junk = os.path.join(tmp, "junk.docx")
with open(junk, "wb") as fh:
    fh.write(b"not a zip")
check("file hong: word/excel/notes khong raise",
      C.word_issues(junk, junk)[0] == []
      and C.excel_issues(junk, junk)[0] == []
      and C.note_units(junk, ".docx") == []
      and C.verify_office(junk, junk, ".docx")["issues"] == [])

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
