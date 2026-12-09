"""1.6.8.2 lan B (v1682/UNDERSTAND.md §13): Office B1/B2/B5/B6 + chuyen cai dat cu C1. Khong mang, khong Office
(file thu TU DUNG bang python-docx / python-pptx / openpyxl - KHONG dung sach/file that cua nguoi dung; cong PC chay
them tren file that qua SD_LB_REAL=<thu muc co o02.docx / real.pptx / o04.xlsx>).
  B1  nhan dam dau doan "Câu 1: " giu dam o ban dich ("Question 1: "), phan sau giu dinh dang chinh; ca o Excel
      (chuoi giau dinh dang) + doan PowerPoint; khong tach khi khong chac (so khac / dau phay / khong ':')
  B2  bieu do PowerPoint: o ten chuoi / danh muc trong goi Excel NHUNG doi theo nhan da dich; so giu; Bang Excel:
      ten cot doi theo o tieu de; chuoi dung chung voi o khac -> giu; ghi chu "van tieng goc" bo khi dong bo du;
      so khung (app + scripts/office_compare) van GIU DU
  B3  nhan bieu do tieng Viet ("Thứ Tư") -> txPr ghi ro phong chu de; co phong cu the / chu Latin / chu de mo ho -> giu
  B5  docProps/core.xml ngay hong "+00:00Z" -> W3CDTF hop le; moi phan khac giong byte
  B6  .doc/.xls/.ppt: doi (bo doi gia) -> dich -> file -vi.docx; nang cap ghi file GOC; khong Office -> 1 dong ly do
  C1  cai dat 1.6.8.1 (word_flow_export=bilingual, office_pdf=True, khong khoa moi) -> "PDF + Word", tick song ngu,
      Office "Như gốc + PDF" (load_settings that + GUI that)
Chay: python tests/test_v1682_laneB.py (GUI C1 can man hinh: xvfb-run -a tren Linux). SD_SRC=<cay cu> -> FAIL."""
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import office as O  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


VI = {"Monday": "Thứ Hai", "Tuesday": "Thứ Ba", "Wednesday": "Thứ Tư", "Heart rate": "Nhịp tim", "Day": "Ngày",
      "Week 1": "Tuần 1", "Week 2": "Tuần 2", "Survival": "Sống sót"}


class Tr:
    """Bo dich gia (khong mang): 'Câu N: x' -> 'Question N: EN(x)'; nhan bieu do theo VI; con lai EN(...)/VI(...)."""

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        t = text.strip()
        if t in VI:
            return VI[t]
        m = re.match(r"^Câu (\d+):\s*(.*)$", t, re.S)
        if m:
            return "Question %s: EN(%s)" % (m.group(1), m.group(2))
        m = re.match(r"^Ví dụ:\s*(.*)$", t, re.S)
        if m:
            return "For example, the case: EN(%s)" % m.group(1)
        m = re.match(r"^Warning:\s*(.*)$", t, re.S)
        if m:
            return "Cảnh báo: VI(%s)" % m.group(1)
        return ("EN(" if dst == "en" else "VI(") + t + ")"


ROOT = tempfile.mkdtemp(prefix="lb_")


def tr_office(src, dst, dl="en"):
    o = {"src_lang": "vi" if dl == "en" else "en", "dst_lang": dl, "glossary": {}, "specialty": "general",
         "picture_text_redraw": False}
    return O.translate_office(src, dst, Tr(), o) or {}


# ------------------------------------------------------------------ B1
def mk_docx(p):
    import docx

    d = docx.Document()
    for i, rest in ((1, "Mô tả quá trình."), (2, "Trình bày chức năng.")):
        para = d.add_paragraph()
        r = para.add_run(f"Câu {i}: ")
        r.bold = True
        para.add_run(rest)
    para = d.add_paragraph()
    r = para.add_run("Ví dụ: ")
    r.bold = True
    para.add_run("phản vệ tại chỗ")
    d.add_paragraph("Đoạn thường không nhãn.")
    d.save(p)


def runs_of(p):
    import docx

    d = docx.Document(p)
    return [[(r.text, r.bold) for r in para.runs if r.text] for para in d.paragraphs]


src = os.path.join(ROOT, "b1.docx")
mk_docx(src)
out = os.path.join(ROOT, "b1-en.docx")
rep = tr_office(src, out)
rs = runs_of(out)
check("B1a docx 'Câu 1: ' dam -> 'Question 1: ' dam, phan sau khong dam",
      rs[0][:2] == [("Question 1: ", True), ("EN(Mô tả quá trình.)", None)], rs[:2])
check("B1b docx cau 2 cung vay", rs[1][:2] == [("Question 2: ", True), ("EN(Trình bày chức năng.)", None)], rs[1])
check("B1c 'Ví dụ:' -> 'For example, ...:' (co dau phay) KHONG tach (nhu cu: ca doan vao run chinh)",
      rs[2] == [("For example, the case: EN(phản vệ tại chỗ)", None)], rs[2])
check("B1d doan thuong khong doi", rs[3] == [("EN(Đoạn thường không nhãn.)", None)], rs[3])
check("B1e khong mat / khung giu", O._office_lost(src, out) == [] and O._office_skeleton_diff(src, out) == [])
_ls = getattr(O, "_label_split", None)
check("B1f quy tac tach: so khac / khong ':' / nhan dai -> khong tach",
      _ls is not None and _ls("Câu 1: ", "Sentence 2: x") is None and _ls("Câu 1: ", "Question 1 x") is None
      and _ls("Một nhãn rất là dài hơn hai mươi tư ký tự: ", "A: b") is None and _ls("Lưu ý:", "Note: x") == ("Note: ", "x")
      and _ls("Warning: ", "EN(Warning: x)") is None
      if _ls else False)


def mk_xlsx_rich(p):
    import openpyxl
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont

    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = CellRichText([TextBlock(InlineFont(b=True), "Warning: "), TextBlock(InlineFont(), "high dose may cause seizures")])
    ws["A2"] = "Plain cell"
    wb.save(p)


src = os.path.join(ROOT, "b1.xlsx")
mk_xlsx_rich(src)
out = os.path.join(ROOT, "b1-vi.xlsx")
tr_office(src, out, "vi")
with zipfile.ZipFile(out) as z:
    sst = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
_m = re.search(r"<is>(.*?)</is>", sst)
check("B1g Excel chuoi giau dinh dang: nhan dich vao run dam, phan con lai vao run thuong",
      _m and re.search(r"<b[ />].*?<t[^>]*>Cảnh báo: </t>.*?<t[^>]*>VI\(high dose may cause seizures\)</t>", _m.group(1), re.S),
      _m.group(1) if _m else sst[:300])


def mk_pptx_label(p):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame
    para = tb.paragraphs[0]
    r1 = para.add_run()
    r1.text = "Warning: "
    r1.font.bold = True
    r2 = para.add_run()
    r2.text = "high dose may cause seizures"
    prs.save(p)


src = os.path.join(ROOT, "b1.pptx")
mk_pptx_label(src)
out = os.path.join(ROOT, "b1-vi.pptx")
tr_office(src, out, "vi")
from pptx import Presentation  # noqa: E402

_runs = [(r.text, r.font.bold) for sh in Presentation(out).slides[0].shapes for p in sh.text_frame.paragraphs
         for r in p.runs if r.text]
check("B1h PowerPoint: 'Cảnh báo: ' dam + phan con lai khong dam",
      _runs == [("Cảnh báo: ", True), ("VI(high dose may cause seizures)", None)], _runs)


# ------------------------------------------------------------------ B2
def mk_pptx_chart(p):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cd = CategoryChartData()
    cd.categories = ["Monday", "Tuesday", "Wednesday"]
    cd.add_series("Heart rate", (72, 88, 79))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(6), Inches(4), cd)
    prs.save(p)


def embedded(p):
    with zipfile.ZipFile(p) as z:
        n = next(x for x in z.namelist() if "/embeddings/" in x and x.endswith(".xlsx"))
        return n, z.read(n)


def inner_texts(data):
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    return {c.coordinate: c.value for row in ws.iter_rows() for c in row if c.value is not None}, wb


src = os.path.join(ROOT, "b2.pptx")
mk_pptx_chart(src)
out = os.path.join(ROOT, "b2-vi.pptx")
rep = tr_office(src, out, "vi")
_n, _d = embedded(out)
cells, _wb = inner_texts(_d)
_n0, _d0 = embedded(src)
cells0, _ = inner_texts(_d0)
check("B2a o danh muc / ten chuoi trong goi nhung = nhan da dich",
      cells.get("A2") == "Thứ Hai" and cells.get("A3") == "Thứ Ba" and cells.get("A4") == "Thứ Tư" and cells.get("B1") == "Nhịp tim",
      cells)
check("B2b so lieu giu nguyen", [cells.get(k) for k in ("B2", "B3", "B4")] == [cells0.get(k) for k in ("B2", "B3", "B4")]
      == [72, 88, 79], (cells, cells0))
check("B2c ghi chu 'bảng số liệu nhúng ... vẫn tiếng gốc' bo khi dong bo du",
      not any("vẫn tiếng gốc" in str(w) for w in rep.get("warnings") or []), rep.get("warnings"))
check("B2d khung app giu du (ke ca ben trong goi nhung)", O._office_lost(src, out) == [] and O._office_skeleton_diff(src, out) == [],
      (O._office_lost(src, out), O._office_skeleton_diff(src, out)))
sys.path.insert(0, os.path.join(SRC, "scripts"))
try:
    import office_compare as OC  # noqa: E402

    _c = OC.compare(src, out)
    check("B2e scripts/office_compare GIU DU va co so ben trong goi nhung",
          _c["ok"] and any("::" in k for k in OC.analyse(out)["skel"]), _c)
except Exception as e:  # noqa: BLE001
    check("B2e scripts/office_compare GIU DU va co so ben trong goi nhung", False, e)


def swap_embedded(p, newdata, dst):
    n, _d = embedded(p)
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, newdata if info.filename == n else zin.read(info.filename), compress_type=info.compress_type)


def mk_table_book(extra_shared=False):
    """Goi nhung kieu Excel ghi (chuoi DUNG CHUNG sharedStrings + Bang Excel) - xlsxwriter."""
    import xlsxwriter

    b = io.BytesIO()
    wb = xlsxwriter.Workbook(b, {"in_memory": True})
    ws = wb.add_worksheet("Sheet1")
    ws.add_table("A1:B4", {"name": "Table1", "columns": [{"header": " "}, {"header": "Heart rate"}],
                           "data": [["Monday", 72], ["Tuesday", 88], ["Wednesday", 79]]})
    if extra_shared:
        ws.write("D1", "Monday")  # cung chuoi voi A2 nhung KHONG phai nhan bieu do
    wb.close()
    return b.getvalue()


src2 = os.path.join(ROOT, "b2t.pptx")
swap_embedded(src, mk_table_book(), src2)
out2 = os.path.join(ROOT, "b2t-vi.pptx")
tr_office(src2, out2, "vi")
_n, _d = embedded(out2)
cells, _wb = inner_texts(_d)
_tcols = [c.name for c in list(_wb.worksheets[0].tables.values())[0].tableColumns]
check("B2f Bang Excel: o tieu de + ten cot doi cung nhau (Excel khong bao sua chua)",
      cells.get("B1") == "Nhịp tim" and _tcols == [" ", "Nhịp tim"], (cells, _tcols))
check("B2g khung giu du (bang)", O._office_skeleton_diff(src2, out2) == [], O._office_skeleton_diff(src2, out2))
src3 = os.path.join(ROOT, "b2s.pptx")
swap_embedded(src, mk_table_book(extra_shared=True), src3)
out3 = os.path.join(ROOT, "b2s-vi.pptx")
rep3 = tr_office(src3, out3, "vi")
_n, _d = embedded(out3)
cells, _ = inner_texts(_d)
_shared = re.search(rb"<sst", zipfile.ZipFile(io.BytesIO(_d)).read("xl/sharedStrings.xml")) is not None
check("B2h chuoi dung chung voi o khong phai nhan -> GIU (A2 + D1 van 'Monday'), o khac van dong bo, ghi chu Can soat con",
      _shared and cells.get("A2") == "Monday" and cells.get("D1") == "Monday" and cells.get("A3") == "Thứ Ba"
      and any("vẫn tiếng gốc" in str(w) for w in rep3.get("warnings") or []), (cells, rep3.get("warnings")))


# ------------------------------------------------------------------ B3
def chart_xml(p):
    with zipfile.ZipFile(p) as z:
        n = next(x for x in z.namelist() if re.match(r"^ppt/charts/chart\d+\.xml$", x))
        return z.read(n).decode("utf-8")


def latin_of(xml):
    m = re.search(r"<c:txPr>.*?</c:txPr>(?!.*<c:txPr>)", xml, re.S)
    t = m.group(0) if m else ""
    f = re.search(r'<a:latin typeface="([^"]*)"', t)
    return f.group(1) if f else None


try:
    p3 = os.path.join(ROOT, "b3.pptx")
    mk_pptx_chart(p3)
    o3 = os.path.join(ROOT, "b3-vi.pptx")
    r3 = tr_office(p3, o3, "vi")
    x0, x3 = chart_xml(p3), chart_xml(o3)
    def _strip(x):
        from lxml import etree

        r_ = etree.fromstring(x.encode("utf-8"))
        for e in list(r_.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}latin",
                              "{http://schemas.openxmlformats.org/drawingml/2006/main}cs")):
            e.getparent().remove(e)
        for e in r_.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}v"):
            e.text = ""
        return etree.tostring(r_, method="c14n")

    check("B3a nhan bieu do tieng Viet ('Thứ Tư') -> txPr cap bieu do ghi RO phong chu de (Calibri), chi 1 bieu do",
          latin_of(x3) == "Calibri" and r3.get("chart_font_fixed") == 1 and "Thứ Tư" in x3, (latin_of(x3), r3.get("chart_font_fixed")))
    _txp0 = re.search(r"<c:txPr>.*?</c:txPr>", x0, re.S)
    check("B3b ngoai ten phong, bieu do giu nguyen (cung so, cung khung; chi them latin/cs)",
          re.findall(r"<c:numCache>.*?</c:numCache>", x0, re.S) == re.findall(r"<c:numCache>.*?</c:numCache>", x3, re.S)
          and (_strip(x0) == _strip(x3) if _txp0 else len(re.findall(r"<c:txPr>", x3)) == len(re.findall(r"<c:txPr>", x0)) + 1),
          (len(x0), len(x3)))
    # B3c: bieu do da ghi ten phong cu the -> khong dung
    p3b = os.path.join(ROOT, "b3b.pptx")
    with zipfile.ZipFile(p3) as zin, zipfile.ZipFile(p3b, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            d = zin.read(info.filename)
            if re.match(r"^ppt/charts/chart\d+\.xml$", info.filename):
                d = d.decode("utf-8")
                d = re.sub(r"<a:defRPr([^>]*)/>", r'<a:defRPr\1><a:latin typeface="Arial"/></a:defRPr>', d, count=1) \
                    if "<c:txPr>" in d else d.replace("<c:externalData", '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr>'
                                                      '<a:defRPr><a:latin typeface="Arial"/></a:defRPr></a:pPr>'
                                                      '<a:endParaRPr lang="en-US"/></a:p></c:txPr><c:externalData', 1)
                d = d.encode("utf-8")
            zout.writestr(info, d)
    o3b = os.path.join(ROOT, "b3b-vi.pptx")
    r3b = tr_office(p3b, o3b, "vi")
    check("B3c bieu do da co ten phong cu the (Arial) -> khong doi", latin_of(chart_xml(o3b)) == "Arial"
          and not r3b.get("chart_font_fixed"), (latin_of(chart_xml(o3b)), r3b.get("chart_font_fixed")))
    # B3d: nhan chi chu Latin (dich sang en) -> khong dung
    p3c = os.path.join(ROOT, "b3c.pptx")
    with zipfile.ZipFile(p3) as zin, zipfile.ZipFile(p3c, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            d = zin.read(info.filename)
            if re.match(r"^ppt/charts/chart\d+\.xml$", info.filename):
                for a, b in ((b"Monday", b"Mon"), (b"Tuesday", b"Tue"), (b"Wednesday", b"Wed"), (b"Heart rate", b"Rate")):
                    d = d.replace(b"<c:v>" + a + b"</c:v>", b"<c:v>" + b + b"</c:v>")
            zout.writestr(info, d)
    o3c = os.path.join(ROOT, "b3c-en.pptx")
    r3c = tr_office(p3c, o3c, "en")
    check("B3d nhan khong co chu ngoai Latin-1 -> khong them phong", latin_of(chart_xml(o3c)) is None
          and not r3c.get("chart_font_fixed"), (latin_of(chart_xml(o3c)), r3c.get("chart_font_fixed")))
    # B3e: hai chu de khac phong -> khong doan
    p3e = os.path.join(ROOT, "b3e.pptx")
    with zipfile.ZipFile(p3) as zin, zipfile.ZipFile(p3e, "w", zipfile.ZIP_DEFLATED) as zout:
        th = None
        for info in zin.infolist():
            d = zin.read(info.filename)
            if re.match(r"^ppt/charts/chart\d+\.xml$", info.filename):
                d = d.replace(b"<c:v>Monday</c:v>", "<c:v>Thứ Tư</c:v>".encode("utf-8"))
            if info.filename == "ppt/theme/theme1.xml":
                th = d
            zout.writestr(info, d)
        zout.writestr("ppt/theme/theme9.xml", th.replace(b'<a:minorFont><a:latin typeface="Calibri"', b'<a:minorFont><a:latin typeface="Georgia"'))
    _cp = next(n for n in zipfile.ZipFile(p3e).namelist() if re.match(r"^ppt/charts/chart\d+\.xml$", n))
    _n3e = O._fix_chart_fonts(p3e, {"_chart_font_parts": [_cp]})
    check("B3e hai chu de khac phong minor (Calibri/Georgia) -> khong doan, khong doi", _n3e == 0
          and latin_of(chart_xml(p3e)) is None, (_n3e, latin_of(chart_xml(p3e))))
except Exception as e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    check("B3 bieu do", False, repr(e))


# ------------------------------------------------------------------ B5
def mk_bad_date_xlsx(p):
    import openpyxl

    wb = openpyxl.Workbook()
    wb.active["A1"] = "Hello world"
    b = io.BytesIO()
    wb.save(b)
    with zipfile.ZipFile(b) as zin, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            d = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                d = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>2026-11-22T13:41:00+00:00Z", d)
                d = re.sub(rb"(<dcterms:created[^>]*>)[^<]*", rb"\g<1>2026-11-02T04:13:21Z", d)
            zout.writestr(info, d)


src = os.path.join(ROOT, "b5.xlsx")
mk_bad_date_xlsx(src)
out = os.path.join(ROOT, "b5-vi.xlsx")
rep = tr_office(src, out, "vi")
with zipfile.ZipFile(out) as z:
    core = z.read("docProps/core.xml").decode("utf-8")
_mod = re.search(r"<dcterms:modified[^>]*>([^<]*)<", core)
_cre = re.search(r"<dcterms:created[^>]*>([^<]*)<", core)
check("B5a ngay hong '+00:00Z' -> '2026-11-22T13:41:00Z'; ngay dung giu nguyen",
      _mod and _mod.group(1) == "2026-11-22T13:41:00Z" and _cre and _cre.group(1) == "2026-11-02T04:13:21Z", core[:400])
with zipfile.ZipFile(src) as za, zipfile.ZipFile(out) as zb:
    _same = [n for n in za.namelist() if n not in ("docProps/core.xml", "xl/sharedStrings.xml", "xl/worksheets/sheet1.xml")
             and za.read(n) != zb.read(n)]
check("B5b chi docProps/core.xml (va phan chu) khac goc", _same == [], _same)
_fx = getattr(O, "_w3cdtf_fix", None)
check("B5c W3CDTF: hop le giu; khong mui gio -> Z; rac -> bo",
      _fx is not None and _fx("2026-11-22T20:41:00+07:00") is None and _fx("2026-11-22T13:41:00") == "2026-11-22T13:41:00Z"
      and _fx("abc") == "" if _fx else False)

# ------------------------------------------------------------------ B6
fake = os.path.join(ROOT, "fakeconv.py")
legacy_fix = os.path.join(ROOT, "legacy_src.docx")
mk_docx(legacy_fix)
with open(fake, "w", encoding="utf-8") as fh:
    fh.write("import shutil, sys, os\nsrc, dst = sys.argv[1:3]\n"
             "if os.environ.get('LB_NO_OFFICE'): sys.exit(9)\n"
             "shutil.copy(os.environ['LB_FIX'], dst)\n")
os.environ["SACHDICH_TEST_LEGACY_CONV"] = fake
os.environ["LB_FIX"] = legacy_fix
doc = os.path.join(ROOT, "cu.doc")
open(doc, "wb").write(b"\xd0\xcf\x11\xe0fake-ole")
check("B6a office_output_path .doc -> -vi.docx / .xls -> .xlsx / .ppt -> .pptx",
      [os.path.basename(O.office_output_path(x)) for x in ("a.doc", "b.xls", "c.ppt", "d.docx")]
      == ["a-vi.docx", "b-vi.xlsx", "c-vi.pptx", "d-vi.docx"])
from app import online_policy as _OP  # noqa: E402

_rec = []
_orig_rec = _OP.PendingUpgrades.record
_OP.PendingUpgrades.record = lambda self, s, d, *a, **k: _rec.append((s, d))
try:
    rep = tr_office(doc, os.path.join(ROOT, "cu-en.docx"))
    ok = os.path.isfile(os.path.join(ROOT, "cu-en.docx")) and runs_of(os.path.join(ROOT, "cu-en.docx"))[0][0] == ("Question 1: ", True)
except Exception as e:  # noqa: BLE001
    rep, ok = {"err": repr(e)}, False
finally:
    _OP.PendingUpgrades.record = _orig_rec
check("B6b .doc -> doi -> dich -> cu-en.docx (du noi dung)", ok, rep)
check("B6c bao cao: ten file GOC + 1 dong 'đã ... chuyển sang .docx'",
      rep.get("file") == "cu.doc" and any("chuyển sang .docx" in str(w) for w in rep.get("warnings") or []), rep)
check("B6d viec nang cap ghi file GOC .doc (khong ghi ban doi tam)", _rec and all(s == doc for s, d in _rec), _rec)
os.environ["LB_NO_OFFICE"] = "1"
try:
    tr_office(doc, os.path.join(ROOT, "cu2-en.docx"))
    check("B6e khong Office -> loi 1 dong ro rang", False, "khong loi")
except Exception as e:  # noqa: BLE001
    check("B6e khong Office -> loi 1 dong ro rang", "cần Microsoft Office" in str(e) and "\n" not in str(e), e)
os.environ.pop("LB_NO_OFFICE", None)
left = [n for n in os.listdir(tempfile.gettempdir()) if n.startswith("sd_legacy_")]
check("B6f thu muc doi tam da xoa", left == [], left)

# ------------------------------------------------------------------ C1 + B6 GUI (loai file)
from app import config as C  # noqa: E402

seed = {"ui_lang": "vi", "dst_lang": "vi", "translate_mode": "online_only", "open_after": "none",
        "first_run_guide_done": True, "word_flow_export": "bilingual", "office_pdf": True,
        "tesseract_path": os.environ.get("SD_TESS", ""), "font_size": 13}
os.makedirs(os.path.dirname(C.SETTINGS_PATH), exist_ok=True)
json.dump(seed, open(C.SETTINGS_PATH, "w", encoding="utf-8"), ensure_ascii=False)
from app import gui as G  # noqa: E402

s = C.load_settings()
check("C1a load_settings that: PDF -> 'pdf_word', song ngu BAT, Office 'same_pdf'",
      G.out_format_of(s, "pdf") == "pdf_word" and G.bilingual_on(s) and G.out_format_of(s, "office") == "same_pdf",
      (G.out_format_of(s, "pdf"), G.bilingual_on(s), G.out_format_of(s, "office")))
check("B6g loai file .doc/.xls/.ppt = Office (Xuất ra nhom Office) + nhan trong 'Them thu muc'",
      [G.file_kind(x) for x in ("a.doc", "b.XLS", "c.ppt")] == ["office"] * 3
      and all(e in G.FOLDER_EXTS for e in (".doc", ".xls", ".ppt")))
try:
    import tkinter  # noqa: F401

    app = G.App()
    app.update()
    _pdf = G.out_format_of(app.settings, "pdf")
    _off = G.out_format_of(app.settings, "office")
    check("C1b GUI that sau cap nhat: combo PDF = 'PDF + Word', o 'Kèm bản song ngữ' tick, Office = 'Như gốc + PDF'",
          app.t("out_pdf_" + _pdf) == "PDF + Word" and bool(app.bilingual_var.get()) and app.t("out_off_" + _off) == "Như gốc + PDF"
          and app.settings.get("out_format_pdf") == "pdf_word" and app.settings.get("out_format_office") == "same_pdf",
          (_pdf, _off, app.bilingual_var.get(), {k: app.settings.get(k) for k in ("out_format_pdf", "out_format_office", "bilingual")}))
    d = os.path.join(ROOT, "q")
    os.makedirs(d)
    for n in ("a.doc", "b.xls", "c.ppt", "d.txt"):
        open(os.path.join(d, n), "wb").write(b"x")
    n_added = app.add_paths([os.path.join(d, n) for n in ("a.doc", "b.xls", "c.ppt", "d.txt")])
    app.update()
    _vals = list(app.outfmt_combo.cget("values"))
    check("B6h hang doi nhan .doc/.xls/.ppt (khong nhan .txt) + combo 'Xuất ra' la nhom Office",
          n_added == 3 and "Như gốc + PDF" in _vals, (n_added, _vals))
    app.destroy()
except Exception as e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    check("C1b GUI that sau cap nhat", False, repr(e))

shutil.rmtree(ROOT, ignore_errors=True)
nf = sum(1 for _n, ok in R if not ok)
print("TOTAL %d/%d PASS, %d FAIL" % (len(R) - nf, len(R), nf))
sys.exit(1 if nf else 0)
