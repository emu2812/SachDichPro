"""FIXP (user 2026-11-28 19:49-19:51): "cai gi mat o ban goc ma khong dung phai sua luon"
+ "Tha giu lai khong sua con hon sua sai va lam mat".

Moi dinh dang Office (DOCX / XLSX / PPTX) x moi loai doi tuong (khung chu, hinh ve, SmartArt,
bieu do, binh luan, dau/chan trang, anh, bang, nhom, ghi chu thuyet trinh): so ban dich voi ban
goc - SO LUONG doi tuong, VI TRI/KICH THUOC, NOI DUNG ANH (sha1), KHUNG XML ngoai vung chu
(app.office._office_skeleton_diff) - va chu cua doi tuong DA DICH (hoac giu goc + BAO).
Doi chung: file thuong van dich. Mat/sai mo phong -> GIU NGUYEN FILE GOC (giong byte) + bao
vi/en/fr, khong tinh la da dich.

Goi ham THAT: app.office.translate_office (cai dat mac dinh), warn_i18n.for_user.
Chay:  python tests/test_office_objects.py     (FIXP_TREE=<cay khac> de chay tren cay cu)
       python tests/test_office_objects.py --table   (in bang audit)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import hashlib  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402

from lxml import etree  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXP_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from app import office  # noqa: E402
from app import warn_i18n as W  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import office_compare as OC  # noqa: E402  (cong cu do dung chung voi cong may that)

PASSED, FAILS, TABLE = 0, [], []
D = tempfile.mkdtemp(prefix="offobj_")
# v1.6.8.1: suite nay kiem DUONG GHI BAN DICH (dem tung the XML tho). Buoc tu kiem R4/R5 (them kieu o / normAutofit /
# to vang o thu nho < 50%) duoc kiem rieng, hai chieu, ca tren chinh cac fixture nay: tests/test_v1681_fit.py (R1-R3).
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "fit_selfcheck": False}
VI_RAW = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)  # khong gom â/ê/ô (tieng Phap co)
PFX = "Bản dịch: "


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:600]}")


def guard(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        FAILS.append(name)
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return PFX + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return PFX + text


def png(seed=1):
    from PIL import Image

    im = Image.new("RGB", (64, 48), (200, 200, 200))
    for x in range(0, 64, 3):
        for y in range(0, 48, 3):
            im.putpixel((x, y), ((x * seed * 7) % 255, (y * 11) % 255, 90))
    b = io.BytesIO()
    im.save(b, "PNG")
    b.seek(0)
    return b


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "dsp": "http://schemas.microsoft.com/office/drawing/2008/diagram",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
}
XMLNS = " ".join(f'xmlns:{k}="{v}"' for k, v in NS.items())
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT_CHART = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
CT_DGM = {
    "data": "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml",
    "layout": "application/vnd.openxmlformats-officedocument.drawingml.diagramLayout+xml",
    "quickStyle": "application/vnd.openxmlformats-officedocument.drawingml.diagramStyle+xml",
    "colors": "application/vnd.openxmlformats-officedocument.drawingml.diagramColors+xml",
    "drawing": "application/vnd.ms-office.drawingml.diagramDrawing+xml",
}


def zpatch(path, add=None, edit=None):
    """Sua goi zip: them phan moi (add) / sua phan co san (edit: ten -> ham bytes->bytes)."""
    add, edit = add or {}, edit or {}
    tmp = path + ".z"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename in edit:
                data = edit[info.filename](data)
            zout.writestr(info.filename, data)
        for n, data in add.items():
            zout.writestr(n, data)
    os.replace(tmp, path)


def add_rel(xml, rid, typ, target):
    return xml.replace(b"</Relationships>", f'<Relationship Id="{rid}" Type="{typ}" Target="{target}"/></Relationships>'.encode())


def add_ct(xml, parts):
    s = "".join(f'<Override PartName="/{n}" ContentType="{c}"/>' for n, c in parts)
    return xml.replace(b"</Types>", s.encode() + b"</Types>")


def chart_xml(title):
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<c:chartSpace {XMLNS}><c:chart><c:title><c:tx><c:rich><a:bodyPr/><a:p><a:r><a:t>{title}</a:t></a:r></a:p></c:rich></c:tx>
<c:overlay val="0"/></c:title><c:plotArea><c:layout/><c:barChart><c:barDir val="col"/><c:grouping val="clustered"/>
<c:ser><c:idx val="0"/><c:order val="0"/><c:val><c:numLit><c:ptCount val="2"/><c:pt idx="0"><c:v>72</c:v></c:pt>
<c:pt idx="1"><c:v>88</c:v></c:pt></c:numLit></c:val></c:ser><c:axId val="1"/><c:axId val="2"/></c:barChart></c:plotArea>
</c:chart></c:chartSpace>""".encode()


def dgm_parts(prefix, text):
    """SmartArt toi thieu: data (chu that) + layout/style/colors + ban ve dung san (dsp)."""
    data = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<dgm:dataModel {XMLNS}><dgm:ptLst><dgm:pt modelId="{{0}}" type="doc"><dgm:prSet/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:endParaRPr/></a:p></dgm:t></dgm:pt>
<dgm:pt modelId="{{1}}"><dgm:prSet phldrT="[Text]"/><dgm:spPr/><dgm:t><a:bodyPr/><a:p><a:r><a:rPr lang="en-US"/><a:t>{text}</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst>
<dgm:cxnLst><dgm:cxn modelId="{{2}}" srcId="{{0}}" destId="{{1}}" srcOrd="0" destOrd="0"/></dgm:cxnLst><dgm:bg/><dgm:whole/></dgm:dataModel>"""
    drawing = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<dsp:drawing {XMLNS}><dsp:spTree><dsp:nvGrpSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr><dsp:grpSpPr/>
<dsp:sp modelId="{{1}}"><dsp:nvSpPr><dsp:cNvPr id="0" name=""/><dsp:cNvSpPr/></dsp:nvSpPr><dsp:spPr><a:xfrm><a:off x="10" y="20"/><a:ext cx="3000" cy="800"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></dsp:spPr><dsp:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></dsp:txBody></dsp:sp></dsp:spTree></dsp:drawing>"""
    simple = {"layout": "dgm:layoutDef", "quickStyle": "dgm:styleDef", "colors": "dgm:colorsDef"}
    parts = {f"{prefix}/diagrams/data1.xml": data.encode(), f"{prefix}/diagrams/drawing1.xml": drawing.encode()}
    for k, tag in simple.items():
        parts[f"{prefix}/diagrams/{k}1.xml"] = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><{tag} {XMLNS} uniqueId="x"/>'.encode()
    cts = [(f"{prefix}/diagrams/{k}1.xml", CT_DGM[k]) for k in ("data", "layout", "quickStyle", "colors", "drawing")]
    return parts, cts


def dgm_rels(xml, base="diagrams/"):
    for rid, k, typ in (("rIdD1", "data", "diagramData"), ("rIdD2", "layout", "diagramLayout"),
                        ("rIdD3", "quickStyle", "diagramQuickStyle"), ("rIdD4", "colors", "diagramColors")):
        xml = add_rel(xml, rid, f"{RT}/{typ}", f"{base}{k}1.xml")
    return add_rel(xml, "rIdD5", "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing", f"{base}drawing1.xml")


DGM_REF = '<dgm:relIds r:dm="rIdD1" r:lo="rIdD2" r:qs="rIdD3" r:cs="rIdD4"/>'


# ----------------------------------------------------------------------------- DOCX
def make_docx(path):
    from docx import Document
    from docx.shared import Inches

    d = Document()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = "Clinical handbook header"
    sec.footer.paragraphs[0].text = "Department footer note"
    p = d.add_paragraph("Administer oxygen to the patient.")
    d.add_comment(p.runs, text="Check the oxygen dose", author="Nurse", initials="N")
    d.add_picture(png(1), width=Inches(1))
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "Dose"
    t.cell(0, 1).text = "Route"
    d.save(path)

    def inline(gid, uri, body, name):
        return (f'<w:p {XMLNS}><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
                f'<wp:extent cx="1828800" cy="457200"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
                f'<wp:docPr id="{gid}" name="{name}"/><a:graphic><a:graphicData uri="{uri}">{body}'
                f"</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>")

    wsp = ('<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1828800" cy="457200"/></a:xfrm>'
           '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></wps:spPr><wps:txbx><w:txbxContent><w:p><w:r><w:t>Warning: high dose</w:t>'
           "</w:r></w:p></w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp>")
    shape = ('<wps:wsp><wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="5" y="6"/><a:ext cx="914400" cy="914400"/></a:xfrm>'
             '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom></wps:spPr><wps:bodyPr/></wps:wsp>')
    frags = [
        inline(101, "http://schemas.microsoft.com/office/word/2010/wordprocessingShape", wsp, "TextBox 1"),
        inline(102, "http://schemas.microsoft.com/office/word/2010/wordprocessingShape", shape, "Oval 2"),
        inline(103, "http://schemas.openxmlformats.org/drawingml/2006/chart", '<c:chart r:id="rIdC1"/>', "Chart 3"),
        inline(104, "http://schemas.openxmlformats.org/drawingml/2006/diagram", DGM_REF, "Diagram 4"),
    ]

    def ed_doc(b):
        root = etree.fromstring(b)
        body = root.find(f"{{{NS['w']}}}body")
        sect = body.find(f"{{{NS['w']}}}sectPr")
        for f in frags:
            sect.addprevious(etree.fromstring(f))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    parts, cts = dgm_parts("word", "Assess airway")
    parts["word/charts/chart1.xml"] = chart_xml("Heart rate trend")
    cts.append(("word/charts/chart1.xml", CT_CHART))

    def ed_rels(b):
        return dgm_rels(add_rel(b, "rIdC1", f"{RT}/chart", "charts/chart1.xml"))

    zpatch(path, add=parts, edit={"word/document.xml": ed_doc, "word/_rels/document.xml.rels": ed_rels,
                                  "[Content_Types].xml": lambda b: add_ct(b, cts)})


# ----------------------------------------------------------------------------- XLSX
def make_xlsx(path, shapes=True):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.comments import Comment
    from openpyxl.drawing.image import Image as XImage

    wb = Workbook()
    ws = wb.active
    ws["A1"] = "Patient name"
    ws["B1"] = "Heart rate"
    ws["A2"] = "Morning"
    ws["B2"] = 72
    ws["A3"] = "Evening"
    ws["B3"] = 88
    ws["C2"] = "=B2*2"
    ws["A1"].comment = Comment("Check patient identity", "Nurse")
    ws.merge_cells("D1:E1")
    ws["D1"] = "Merged title"
    ws.oddHeader.center.text = "Ward log"
    if shapes:
        ws.add_image(XImage(png(2)), "G2")
        ch = BarChart()
        ch.title = "Heart rate by shift"
        ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
        ws.add_chart(ch, "G10")
    wb.save(path)
    if not shapes:
        return
    tb = (f'<xdr:twoCellAnchor {XMLNS}><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>4</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
          '<xdr:to><xdr:col>6</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>7</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
          '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="20" name="TextBox 1"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr>'
          '<xdr:spPr><a:xfrm><a:off x="100" y="200"/><a:ext cx="300" cy="400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
          '<xdr:txBody><a:bodyPr/><a:p><a:r><a:t>Warning note</a:t></a:r></a:p></xdr:txBody></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')
    sh = (f'<xdr:twoCellAnchor {XMLNS}><xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>4</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
          '<xdr:to><xdr:col>9</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>6</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
          '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="21" name="Oval 2"/><xdr:cNvSpPr/></xdr:nvSpPr>'
          '<xdr:spPr><a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom></xdr:spPr></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')
    dg = (f'<xdr:twoCellAnchor {XMLNS}><xdr:from><xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>20</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
          '<xdr:to><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>26</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
          '<xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="22" name="Diagram 3"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
          '<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">'
          f"{DGM_REF}</a:graphicData></a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>")

    def ed_drw(b):
        root = etree.fromstring(b)
        for f in (tb, sh, dg):
            root.append(etree.fromstring(f))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    drw = next(n for n in names if re.match(r"xl/drawings/drawing\d+\.xml$", n))
    rels = drw.replace("drawings/", "drawings/_rels/") + ".rels"
    parts, cts = dgm_parts("xl", "Assess airway")
    zpatch(path, add=parts, edit={drw: ed_drw, rels: lambda b: dgm_rels(b, "../diagrams/"),
                                  "[Content_Types].xml": lambda b: add_ct(b, cts)})


# ----------------------------------------------------------------------------- DOCX/XLSX "giau" (USER 20:29)
W_NS = NS["w"]
CT_FN = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"


def make_rich_docx(path):
    """Chu thich cuoi trang (footnote + tham chieu), lien ket, dau trang, ngat dong, tab, chu dam/
    nghieng xen ke, truong PAGE o chan trang - cac moc BEN TRONG doan van phai con du."""
    from docx import Document

    d = Document()
    d.sections[0].footer.paragraphs[0].text = "Page"
    d.add_paragraph("Introduction")
    d.save(path)
    para = (f'<w:p {XMLNS}><w:pPr><w:jc w:val="both"/><w:spacing w:after="120"/></w:pPr>'
            '<w:bookmarkStart w:id="7" w:name="dose"/><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">Note: </w:t></w:r>'
            '<w:bookmarkEnd w:id="7"/><w:r><w:t xml:space="preserve">Give the loading dose slowly</w:t></w:r>'
            '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteReference w:id="2"/></w:r>'
            '<w:r><w:tab/><w:t xml:space="preserve">over ten minutes</w:t></w:r><w:r><w:br/></w:r>'
            '<w:hyperlink r:id="rIdH1"><w:r><w:t>see the dosing guide</w:t></w:r></w:hyperlink></w:p>')
    fns = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {XMLNS}>'
           '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
           '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
           '<w:footnote w:id="2"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> Reduce the dose in renal failure</w:t></w:r></w:p></w:footnote>'
           '</w:footnotes>').encode()

    def ed_doc(b):
        root = etree.fromstring(b)
        body = root.find(f"{{{W_NS}}}body")
        body.find(f"{{{W_NS}}}sectPr").addprevious(etree.fromstring(para))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    def ed_ftr(b):
        return re.sub(rb"<w:r>(<w:rPr>.*?</w:rPr>)?<w:t>Page</w:t></w:r>",
                      b'<w:r><w:t xml:space="preserve">Page </w:t></w:r><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>',
                      b, count=1, flags=re.S)

    with zipfile.ZipFile(path) as z:
        ftr = next(n for n in z.namelist() if re.match(r"word/footer\d*\.xml$", n))
    zpatch(path, add={"word/footnotes.xml": fns}, edit={
        "word/document.xml": ed_doc, ftr: ed_ftr,
        "word/_rels/document.xml.rels": lambda b: add_rel(add_rel(b, "rIdF1", f"{RT}/footnotes", "footnotes.xml"),
                                                          "rIdH1", f"{RT}/hyperlink", "https://example.org/dosing").replace(
            b'Target="https://example.org/dosing"', b'Target="https://example.org/dosing" TargetMode="External"'),
        "[Content_Types].xml": lambda b: add_ct(b, [("word/footnotes.xml", CT_FN)])})


def make_rich_xlsx(path):
    """2 sheet, dinh dang so (%, ngay, 0.00), chu dam / nen mau, cong thuc tra chuoi, cong thuc
    tham chieu sheet khac, dinh dang co dieu kien, kiem tra du lieu, ten dinh nghia."""
    import datetime

    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Font, PatternFill
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Doses"
    ws["A1"] = "Drug"
    ws["A1"].font = Font(bold=True)
    ws["A1"].fill = PatternFill("solid", fgColor="FFFF00")
    ws["B1"] = "Dose mg"
    ws["A2"] = "Amoxicillin"
    ws["B2"] = 0.5
    ws["B2"].number_format = "0.00"
    ws["C2"] = 0.25
    ws["C2"].number_format = "0%"
    ws["D2"] = datetime.date(2026, 11, 28)
    ws["D2"].number_format = "dd/mm/yyyy"
    ws["E2"] = '=IF(B2>1,"high","normal")'
    ws["F2"] = "=Notes!B1*2"
    ws.conditional_formatting.add("B2:B9", CellIsRule(operator="greaterThan", formula=["1"], fill=PatternFill("solid", fgColor="FF0000")))
    dv = DataValidation(type="list", formula1='"oral,IV"')
    ws.add_data_validation(dv)
    dv.add("G2")
    ws2 = wb.create_sheet("Notes")
    ws2["A1"] = "Monitor renal function"
    ws2["B1"] = 3
    wb.defined_names["maxdose"] = DefinedName("maxdose", attr_text="Doses!$B$2")
    wb.save(path)


def c_rich():
    """USER 20:29 "Toi dich ca pdf ca word ca excel": scripts/office_compare.py (cong may that dung
    chung) phai bao GIU DU (0 mat, 0 doi ngoai chu) + chu da dich."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
    import office_compare as oc  # cong cu do (cung cay voi test) - FIXP_TREE chi doi ma app

    for fmt, mk, txts in (("DOCX", make_rich_docx, ("Note: Give the loading dose", "Reduce the dose in renal failure",
                                                    "see the dosing guide")),
                          ("XLSX", make_rich_xlsx, ("Dose mg", "Monitor renal function"))):
        src = os.path.join(D, "rich." + fmt.lower())
        mk(src)
        dst, rep = run(src)
        res = oc.compare(src, dst)
        bad = {k: v for k, v in res.items() if k in ("lost_parts", "media_changed", "skeleton_diff", "cells") and v
               and (k != "cells" or any(v.values()))}
        bad.update({c["kind"]: (c["src"], c["dst"]) for c in res["counts"] if c["src"] != c["dst"]})
        check(f"{fmt} giau: office_compare GIU DU (0 mat / 0 doi ngoai chu)", res["ok"], bad)
        check(f"{fmt} giau: khong giu goc ca file", not rep.get("dnh_kept_file"), rep.get("dnh_lost"))
        body = "".join(part_text(dst, r"(word/(document|footnotes)|xl/sharedStrings|xl/worksheets/sheet\d)\.xml"))
        body = re.sub(r"\s+", " ", body)
        for t in txts:
            check(f"{fmt} giau: da dich '{t}'", (PFX + t) in body or (PFX + " " + t) in body, body[:300])
        for k, lab in (("formula", "cong thuc"), ("value", "gia tri so"), ("style", "dinh dang o"), ("type", "kieu o")):
            TABLE.append((f"Ô: {lab}", fmt, "đủ" if not res["cells"][k] else "ĐỔI", "—", f"khác {len(res['cells'][k])}"))
        for c in res["counts"]:
            TABLE.append((c["kind"], fmt + " giàu", "đủ" if c["src"] == c["dst"] else "MẤT", "—", f"{c['src']}→{c['dst']}"))
    # Mat moc ben trong doan van (vd tham chieu chu thich) -> GIU NGUYEN FILE GOC
    src = os.path.join(D, "rich_loss.docx")
    make_rich_docx(src)
    real = office._TRANSLATORS[".docx"]

    def lossy(s, d, tr, opts, progress=None):
        rep = real(s, d, tr, opts, progress)
        zpatch(d, edit={"word/document.xml": lambda b: re.sub(rb"<w:footnoteReference [^>]*/>", b"", b, count=1)})
        return rep

    office._TRANSLATORS[".docx"] = lossy
    try:
        dst, rep = run(src)
    finally:
        office._TRANSLATORS[".docx"] = real
    # luat user 21:47/21:56: giu goc DUNG doan mat moc, phan con lai cua file van dich
    with zipfile.ZipFile(dst) as z:
        _doc = z.read("word/document.xml").decode("utf-8")
    _par = re.search(r"<w:p [^>]*><w:pPr><w:jc.*?</w:p>", _doc, re.S).group(0)
    check("Mat tham chieu chu thich trong doan -> DUNG doan do giu goc (con footnoteReference, chu goc)",
          "footnoteReference" in _par and PFX not in _par and not rep.get("dnh_kept_file"), (rep.get("dnh_lost"), _par[:300]))
    check("Mat tham chieu chu thich: phan khac cua file VAN DICH (doan 'Introduction')",
          (PFX + "Introduction") in _doc and rep.get("translated", 0) >= 1, rep.get("translated"))
    _res = OC.compare(src, dst)
    check("Mat tham chieu chu thich: file ket qua office_compare 0 mat / 0 doi ngoai chu", _res["ok"], _res)
    d2 = os.path.join(D, "rich_ok.docx")
    shutil.copyfile(src, d2)
    dst2, _r = run(d2)
    with zipfile.ZipFile(dst2) as z:
        doc = z.read("word/document.xml").decode("utf-8")
    hl = re.search(r"<w:hyperlink [^>]*>(.*?)</w:hyperlink>", doc, re.S)
    check("Lien ket: chu link DA DICH va nam TRONG link (khong rong)",
          hl and (PFX + "see the dosing guide") in re.sub(r"<[^>]+>", "", hl.group(1)), hl and hl.group(1)[:200])
    par = re.search(r"<w:p [^>]*><w:pPr><w:jc.*?</w:p>", doc, re.S).group(0)
    m = re.search(r"<w:r>(<w:rPr>.*?</w:rPr>)?<w:t[^>]*>" + re.escape(PFX) + "Note", par, re.S)
    check("Dinh dang: ban dich vao run CHIEM DA SO (khong lam ca doan chu dam vi 1 run dam)",
          m and "<w:b/>" not in (m.group(1) or ""), par[:400])


# ----------------------------------------------------------------------------- PPTX
def make_pptx(path):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Sepsis bundle"
    s.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(3), Inches(0.6)).text_frame.text = "Give fluids early"
    s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4), Inches(1.5), Inches(2), Inches(0.6)).text_frame.text = "Check lactate"
    s.shapes.add_picture(png(3), Inches(6.5), Inches(1.5), Inches(1))
    tb = s.shapes.add_table(1, 2, Inches(0.5), Inches(2.5), Inches(4), Inches(0.5)).table
    tb.cell(0, 0).text = "Dose"
    tb.cell(0, 1).text = "Route"
    cd = CategoryChartData()
    cd.categories = ["W1", "W2"]
    cd.add_series("S1", (1.0, 2.0))
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(3.2), Inches(4), Inches(2.5), cd).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = "Mortality by week"
    g = s.shapes.add_group_shape()
    g.shapes.add_textbox(Inches(5), Inches(3.2), Inches(2), Inches(0.5)).text_frame.text = "Grouped note"
    s.notes_slide.notes_text_frame.text = "Speaker reminder"
    prs.save(path)
    gf = (f'<p:graphicFrame {XMLNS}><p:nvGraphicFramePr><p:cNvPr id="90" name="Diagram 9"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
          '<p:xfrm><a:off x="457200" y="5600000"/><a:ext cx="3000000" cy="800000"/></p:xfrm><a:graphic>'
          f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram">{DGM_REF}</a:graphicData></a:graphic></p:graphicFrame>')

    def ed_slide(b):
        root = etree.fromstring(b)
        root.find(f".//{{{NS['p']}}}spTree").append(etree.fromstring(gf))
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    parts, cts = dgm_parts("ppt", "Assess airway")
    parts["ppt/comments/comment1.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:cmLst {XMLNS}><p:cm authorId="0" dt="2026-11-28T10:00:00.000" idx="1">'
        '<p:pos x="10" y="10"/><p:text>Verify this slide</p:text></p:cm></p:cmLst>').encode()
    parts["ppt/commentAuthors.xml"] = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:cmAuthorLst {XMLNS}><p:cmAuthor id="0" name="Nurse" initials="N" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>').encode()
    cts += [("ppt/comments/comment1.xml", "application/vnd.openxmlformats-officedocument.presentationml.comments+xml"),
            ("ppt/commentAuthors.xml", "application/vnd.openxmlformats-officedocument.presentationml.commentAuthors+xml")]
    zpatch(path, add=parts, edit={
        "ppt/slides/slide1.xml": ed_slide,
        "ppt/slides/_rels/slide1.xml.rels": lambda b: add_rel(dgm_rels(b, "../diagrams/"), "rIdK1", f"{RT}/comments", "../comments/comment1.xml"),
        "ppt/_rels/presentation.xml.rels": lambda b: add_rel(b, "rIdK2", f"{RT}/commentAuthors", "commentAuthors.xml"),
        "[Content_Types].xml": lambda b: add_ct(b, cts)})


# ----------------------------------------------------------------------------- so sanh
def counts(path):
    """{local-name: so} cho moi the XML + so file media - doc thang zip (doc lap voi app)."""
    out = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if "/media/" in n:
                out["media"] = out.get("media", 0) + 1
            elif n.endswith(".xml") and not n.startswith("docProps/"):
                for el in etree.fromstring(z.read(n)).iter():
                    if isinstance(el.tag, str):
                        ln = el.tag.rsplit("}", 1)[-1]
                        out[ln] = out.get(ln, 0) + 1
    return out


def geo(path):
    """Moi phan tu vi tri/kich thuoc (off/ext/extent/from/to/pos...) voi thuoc tinh + gia tri."""
    keys = {"off", "ext", "extent", "chOff", "chExt", "col", "colOff", "row", "rowOff", "pos", "xfrm", "mergeCell"}
    out = []
    with zipfile.ZipFile(path) as z:
        for n in sorted(z.namelist()):
            if n.endswith(".xml") and not n.startswith("docProps/"):
                for el in etree.fromstring(z.read(n)).iter():
                    if isinstance(el.tag, str) and el.tag.rsplit("}", 1)[-1] in keys:
                        out.append((n, el.tag, tuple(sorted(el.attrib.items())), (el.text or "").strip() if len(el) == 0 else ""))
    return out


def media_sha(path):
    with zipfile.ZipFile(path) as z:
        return sorted((n, hashlib.sha1(z.read(n)).hexdigest()) for n in z.namelist() if "/media/" in n)


def part_text(path, part_rx):
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if re.search(part_rx, n))


def run(src):
    dst = re.sub(r"(\.\w+)$", r".vi\1", src)
    rep = office.translate_office(src, dst, Tr(), dict(OPTS))
    return dst, rep


def audit(fmt, src, objects):
    """objects: [(ten, the dem, part regex chua chu, chu goc|None)]."""
    dst, rep = run(src)
    a, b = counts(src), counts(dst)
    sk = office._office_skeleton_diff(src, dst) if hasattr(office, "_office_skeleton_diff") else ["(chua co)"]
    check(f"{fmt}: file KHONG bi giu goc (ban dich dung duoc)", not rep.get("dnh_kept_file"), rep.get("dnh_lost"))
    # 1.6.8.2 B3: bieu do co nhan tieng Viet -> app ghi RO ten phong chu de (+1 a:latin, +1 a:cs moi bieu do da sua)
    _cf = int(rep.get("chart_font_fixed") or 0)

    def _same(k, v):
        if k in ("latin", "cs"):
            return 0 <= b.get(k, 0) - v <= _cf
        return b.get(k, 0) == v

    check(f"{fmt}: so tung loai doi tuong giong goc", all(_same(k, v) for k, v in a.items() if k not in ("t", "r", "rPr")),
          {k: (v, b.get(k, 0)) for k, v in a.items() if not _same(k, v)})
    check(f"{fmt}: vi tri/kich thuoc moi doi tuong giong goc", geo(src) == geo(dst),
          set(geo(src)) ^ set(geo(dst)))
    check(f"{fmt}: noi dung anh giong byte (sha1)", media_sha(src) == media_sha(dst))
    check(f"{fmt}: khung XML ngoai vung chu giong goc (moi phan)", sk == [], sk)
    for name, tag, prx, txt in objects:
        n_src, n_dst = a.get(tag, 0), b.get(tag, 0)
        kept = n_src > 0 and n_src == n_dst
        tr = None
        if txt:
            body = part_text(dst, prx)
            tr = (PFX + txt) in body and not re.search(r"(?<!" + re.escape(PFX) + r")\b" + re.escape(txt) + r"\b", body)
            check(f"{fmt}/{name}: chu DA DICH ('{txt}')", tr, body[:300])
        check(f"{fmt}/{name}: con du ({tag} {n_src}->{n_dst})", kept)
        TABLE.append((name, fmt, "đủ" if kept else "MẤT", "—" if txt is None else ("đã dịch" if tr else "CHƯA dịch"),
                      f"{tag} {n_src}→{n_dst}"))
    return dst, rep


def c_docx():
    src = os.path.join(D, "objs.docx")
    make_docx(src)
    audit("DOCX", src, [
        ("Khung chữ (textbox)", "txbx", r"word/document\.xml", "Warning: high dose"),
        ("Hình vẽ (shape)", "wsp", r"word/document\.xml", None),
        ("SmartArt", "relIds", r"word/diagrams/(data|drawing)", "Assess airway"),
        ("Biểu đồ", "chart", r"word/charts/", "Heart rate trend"),
        ("Bình luận", "comment", r"word/comments\.xml", "Check the oxygen dose"),
        ("Đầu trang", "hdr", r"word/header", "Clinical handbook header"),
        ("Chân trang", "ftr", r"word/footer", "Department footer note"),
        ("Ảnh", "pic", r"word/document\.xml", None),
        ("Bảng", "tbl", r"word/document\.xml", "Route"),
    ])


def c_xlsx():
    src = os.path.join(D, "objs.xlsx")
    make_xlsx(src)
    dst, rep = audit("XLSX", src, [
        ("Khung chữ (textbox)", "txBody", r"xl/drawings/drawing\d", "Warning note"),
        ("Hình vẽ (shape)", "sp", r"xl/drawings/drawing\d", None),
        ("SmartArt", "relIds", r"xl/diagrams/(data|drawing)", "Assess airway"),
        ("Biểu đồ", "chart", r"xl/charts/", "Heart rate by shift"),
        ("Bình luận", "comment", r"xl/comments", "Check patient identity"),
        ("Ảnh", "pic", r"xl/drawings/drawing\d", None),
        ("Ô gộp (merge)", "mergeCell", r"xl/(sharedStrings|worksheets/sheet1)", "Merged title"),
    ])
    # MINORFIX-C A3: dau/chan trang Excel nay DUOC DICH (chia tai ma &, ma giu nguyen byte) - truoc day giu goc + bao
    hf = [w for w in rep["warnings"] if "đầu trang/chân trang Excel" in w]
    _hft = part_text(dst, r"xl/worksheets/sheet1")
    check("XLSX/Đầu-chân trang: DA DICH (MINORFIX-C A3), khong con canh bao 'chua ho tro'",
          not hf and (PFX + "Ward log") in _hft, (rep["warnings"], _hft[-300:]))
    TABLE.append(("Đầu/chân trang", "XLSX", "đủ", "dịch" if (PFX + "Ward log") in _hft else "CHƯA dịch", "oddHeader"))
    from openpyxl import load_workbook

    ws = load_workbook(dst).active
    check("XLSX: so / cong thuc giu nguyen (B2=72, C2='=B2*2')", ws["B2"].value == 72 and ws["C2"].value == "=B2*2",
          (ws["B2"].value, ws["C2"].value))
    check("XLSX: o chu da dich", ws["A1"].value == PFX + "Patient name", ws["A1"].value)


def c_pptx():
    src = os.path.join(D, "objs.pptx")
    make_pptx(src)
    audit("PPTX", src, [
        ("Khung chữ (textbox)", "txBody", r"ppt/slides/slide1\.xml", "Give fluids early"),
        ("Hình vẽ (shape)", "prstGeom", r"ppt/slides/slide1\.xml", "Check lactate"),
        ("SmartArt", "relIds", r"ppt/diagrams/(data|drawing)", "Assess airway"),
        ("Biểu đồ", "chart", r"ppt/charts/chart\d", "Mortality by week"),
        ("Bình luận", "cm", r"ppt/comments/", "Verify this slide"),
        ("Ghi chú thuyết trình", "notes", r"ppt/notesSlides/", "Speaker reminder"),
        ("Ảnh", "pic", r"ppt/slides/slide1\.xml", None),
        ("Bảng", "tbl", r"ppt/slides/slide1\.xml", "Route"),
        ("Nhóm (group)", "grpSp", r"ppt/slides/slide1\.xml", "Grouped note"),
    ])


def c_control():
    """Doi chung: file thuong (khong hinh) van dich binh thuong, khong giu goc."""
    src = os.path.join(D, "plain.xlsx")
    make_xlsx(src, shapes=False)
    dst, rep = run(src)
    from openpyxl import load_workbook

    ws = load_workbook(dst).active
    check("Doi chung XLSX thuong: dich, khong giu goc", not rep.get("dnh_kept_file") and ws["A2"].value == PFX + "Morning"
          and rep["translated"] >= 4, (rep.get("dnh_kept_file"), ws["A2"].value, rep["translated"]))
    from docx import Document

    src = os.path.join(D, "plain.docx")
    d = Document()
    d.add_paragraph("Monitor blood pressure.")
    d.add_picture(png(4))
    d.save(src)
    dst, rep = run(src)
    check("Doi chung DOCX co anh: dich, khong giu goc", not rep.get("dnh_kept_file")
          and PFX + "Monitor blood pressure." in part_text(dst, r"word/document\.xml"), rep)


def c_loss_keeps_original():
    """Mat/sai mo phong (thu vien bo w:drawing / doi kich thuoc) -> file dich = BAN GOC giong byte."""
    src = os.path.join(D, "loss.docx")
    make_docx(src)
    real = office._TRANSLATORS[".docx"]

    def lossy(kind):
        def fn(s, d, tr, opts, progress=None):
            rep = real(s, d, tr, opts, progress)
            if kind == "drop":
                zpatch(d, edit={"word/document.xml": lambda b: re.sub(rb"<w:drawing>.*?</w:drawing>", b"", b, count=1, flags=re.S)})
            else:
                zpatch(d, edit={"word/document.xml": lambda b: b.replace(b'cx="1828800" cy="457200"/><wp:effectExtent',
                                                                       b'cx="1828801" cy="457200"/><wp:effectExtent', 1)})
            return rep
        return fn

    for kind in ("drop", "resize"):
        office._TRANSLATORS[".docx"] = lossy(kind)
        try:
            dst, rep = run(src)
        finally:
            office._TRANSLATORS[".docx"] = real
        res = OC.compare(src, dst)
        with zipfile.ZipFile(dst) as z:
            doc = z.read("word/document.xml").decode("utf-8")
        pars = re.findall(r"<w:p[ >].*?</w:p>", doc, re.S)
        dpar = [p for p in pars if "<w:drawing>" in p]
        warn = [w for w in rep["warnings"] if "GIỮ NGUYÊN BẢN GỐC" in w]
        check(f"Mat/sai ({kind}): file ket qua 0 mat / 0 doi ngoai chu (office_compare)", res["ok"], res)
        with zipfile.ZipFile(src) as z:
            sdoc = z.read("word/document.xml").decode("utf-8")
        check(f"Mat/sai ({kind}): KHONG giu goc ca file, doan bi hong giu goc (so hinh = goc, 1 don vi giu goc)",
              not rep.get("dnh_kept_file") and len(dpar) == len([p for p in re.findall(r"<w:p[ >].*?</w:p>", sdoc, re.S)
                                                                 if "<w:drawing>" in p])
              and sum(u["units"] for u in rep.get("dnh_kept_units") or []) >= 1, (rep.get("dnh_lost"), rep.get("dnh_kept_units")))
        check(f"Mat/sai ({kind}): doan khac VAN DICH, so doan da dich > 0 + ghi dnh_kept_units",
              any(PFX in p for p in pars) and rep["translated"] > 0 and rep.get("dnh_kept_units"),
              (rep["translated"], rep.get("dnh_kept_units")))
        check(f"Mat/sai ({kind}): bao rieng cho giu goc vi/en/fr", warn and all(
            W.for_user(warn[0], lg) != warn[0] and not VI_RAW.search(W.for_user(warn[0], lg)) for lg in ("en", "fr")),
              rep["warnings"])



def c_loss_xlsx_part():
    """Luat user 21:56: XLSX mat 1 hinh ve trong drawing -> giu goc DUNG phan drawing do (hinh ve con du),
    o trong sheet VAN DICH, khong giu goc ca file."""
    src = os.path.join(D, "loss.xlsx")
    make_xlsx(src)
    real = office.translate_xlsx_inplace

    def lossy(s, d, tr, opts, progress=None):
        rep = real(s, d, tr, opts, progress)
        with zipfile.ZipFile(d) as z:
            dr = next(n for n in z.namelist() if re.match(r"xl/drawings/drawing\d+\.xml$", n))
        zpatch(d, edit={dr: lambda b: re.sub(rb"<(?:xdr:)?sp[ >].*?</(?:xdr:)?sp>", b"", b, count=1, flags=re.S)})
        return rep

    office.translate_xlsx_inplace = lossy
    try:
        dst, rep = run(src)
    finally:
        office.translate_xlsx_inplace = real
    with zipfile.ZipFile(dst) as z, zipfile.ZipFile(src) as z0:
        nsp = [len(re.findall(rb"<(?:xdr:)?sp[ >]", zz.read("xl/drawings/drawing1.xml"))) for zz in (z0, z)]
    check("XLSX mat hinh ve: so hinh ve (sp) trong drawing = goc", nsp[0] >= 1 and nsp[0] == nsp[1], nsp)
    res = OC.compare(src, dst)
    check("XLSX mat hinh ve: file ket qua 0 mat / 0 doi ngoai chu (office_compare)", res["ok"], res)
    check("XLSX mat hinh ve: KHONG giu goc ca file, giu goc DUNG phan drawing",
          not rep.get("dnh_kept_file") and any("drawings/" in u["part"] for u in rep.get("dnh_kept_units") or []),
          (rep.get("dnh_lost"), rep.get("dnh_kept_units")))
    body = "".join(part_text(dst, r"xl/(sharedStrings|worksheets/sheet\d)\.xml"))
    check("XLSX mat hinh ve: o trong sheet VAN DICH", PFX in body and rep["translated"] > 0, (rep["translated"], body[:200]))
    warn = [w for w in rep["warnings"] if "GIỮ NGUYÊN BẢN GỐC" in w]
    check("XLSX mat hinh ve: bao rieng phan giu goc vi/en/fr", warn and all(
        W.for_user(warn[0], lg) != warn[0] and not VI_RAW.search(W.for_user(warn[0], lg)) for lg in ("en", "fr")), warn)


def c_loss_xlsx_object():
    """FIXP-FIN (luat user 21:47/21:56 "boi cho do thoi"): XLSX mat 1 hinh ve KHONG CHU (Oval) trong
    drawing -> chi DUNG hinh ve do duoc chep lai tu goc; khung chu 'Warning note' CUNG drawing VAN DICH
    (truoc FIXP-FIN: giu goc CA phan drawing -> khung chu bi bo dich)."""
    src = os.path.join(D, "loss_obj.xlsx")
    make_xlsx(src)
    real = office.translate_xlsx_inplace

    def lossy(s, d, tr, opts, progress=None):
        rep = real(s, d, tr, opts, progress)
        with zipfile.ZipFile(d) as z:
            dr = next(n for n in z.namelist() if re.match(r"xl/drawings/drawing\d+\.xml$", n))
        zpatch(d, edit={dr: lambda b: re.sub(rb"<(?:xdr:)?sp [^>]*><(?:xdr:)?nvSpPr><(?:xdr:)?cNvPr id=\"21\".*?</(?:xdr:)?sp>",
                                             b"", b, count=1, flags=re.S)})
        return rep

    office.translate_xlsx_inplace = lossy
    try:
        dst, rep = run(src)
    finally:
        office.translate_xlsx_inplace = real
    with zipfile.ZipFile(dst) as z, zipfile.ZipFile(src) as z0:
        d0, d1 = (zz.read("xl/drawings/drawing1.xml") for zz in (z0, z))
    check("XLSX mat hinh ve Oval: hinh ve duoc chep lai tu goc (so sp = goc, con 'Oval 2')",
          len(re.findall(rb"<(?:xdr:)?sp[ >]", d0)) == len(re.findall(rb"<(?:xdr:)?sp[ >]", d1)) and b"Oval 2" in d1)
    txt1 = d1.decode("utf-8")
    check("XLSX mat hinh ve Oval: khung chu CUNG drawing VAN DICH (khong giu goc ca phan drawing)",
          (PFX + "Warning note") in txt1 and not rep.get("dnh_kept_file"),
          (re.findall(r"<a:t>[^<]*</a:t>", txt1)[:6], rep.get("dnh_kept_units")))
    res = OC.compare(src, dst)
    check("XLSX mat hinh ve Oval: file ket qua 0 mat / 0 doi ngoai chu (office_compare)", res["ok"], res)
    check("XLSX mat hinh ve Oval: bao rieng (dnh_kept_units co drawing, khong phai ca phan)",
          any("drawings/" in u["part"] and u["units"] >= 1 for u in rep.get("dnh_kept_units") or []),
          rep.get("dnh_kept_units"))


guard("C-DOCX", c_docx)
guard("C-XLSX", c_xlsx)
guard("C-PPTX", c_pptx)
guard("C-CONTROL", c_control)
guard("C-LOSS", c_loss_keeps_original)
guard("C-RICH", c_rich)
guard("C-LOSS-XLSX", c_loss_xlsx_part)
guard("C-LOSS-XLSX-OBJ", c_loss_xlsx_object)
if "--table" in sys.argv:
    print("\n| Đối tượng | Định dạng | Giữ đủ? | Dịch? | Bằng chứng |\n|---|---|---|---|---|")
    for row in TABLE:
        print("| " + " | ".join(row) + " |")
shutil.rmtree(D, ignore_errors=True)
print(f"PASSED {PASSED}/{PASSED + len(FAILS)}")
if FAILS:
    print("FAILS:", FAILS)
    sys.exit(1)
