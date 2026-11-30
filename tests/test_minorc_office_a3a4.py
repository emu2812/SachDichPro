"""MINORFIX-C (SachDich Pro 1.6.7) - Office A3 / A4 / C10.

A3  Dau/chan trang Excel (oddHeader/oddFooter/evenHeader/evenFooter/firstHeader/firstFooter) DUOC DICH: chia tai
    ma &, chi dich chu, ma &P/&N/&D/&"font"/&12/&K/&&... giu nguyen byte; > 255 ky tu -> giu goc + bao.
A4a Cau bi lien ket (w:hyperlink, truong HYPERLINK, a:hlinkClick) / dau binh luan chia doi -> dich CA CAU 1 lan,
    lien ket giu dich + nam tren cum tu tuong ung; khong dinh vi duoc -> dich tung manh (link KHONG BAO GIO mat).
A4b Chu thay the (descr/title) cua hinh DOCX/XLSX/PPTX + loi nhac / bao loi kiem tra du lieu Excel duoc dich
    (qua gioi han Excel -> giu goc + bao).
C10 Ten sheet + chuoi trong cong thuc + ten dinh nghia GIU GOC (co chu dich).
Cuoi: duong Google THAT cua app (Translator + worker gia) - van gom LO (it request).

Goi HAM THAT app.office.translate_office; bo dich gia (bang tu dien) chi thay Google.
Chay code cu: SD_TREE=<thu muc cay cu> python tests/test_minorc_office_a3a4.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

TREE = os.environ.get("SD_TREE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TREE)
sys.path.insert(1, os.path.join(TREE, "scripts"))
import re  # noqa: E402, I001
import tempfile  # noqa: E402
import zipfile  # noqa: E402

from lxml import etree  # noqa: E402

import office_real_fixtures as FX  # noqa: E402
from app import office as O  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import office_compare as OC  # noqa: E402

print("TREE =", TREE, "office =", O.__file__)
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name, "" if cond else extra)


class DictTr:
    """Bo dich gia: bang tu dien (cau -> ban dich), cau khac -> 'VI<...>' (giu khoang trang dau/cuoi)."""

    def __init__(self, table=None):
        self.table = dict(table or {})
        self.calls = []

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        self.calls.append(text)
        if text in self.table:
            return self.table[text]
        core = text.strip()
        if core in self.table:
            return text[: len(text) - len(text.lstrip())] + self.table[core] + text[len(text.rstrip()):]
        return text[: len(text) - len(text.lstrip())] + "VI<" + core + ">" + text[len(text.rstrip()):]


OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}}
D = tempfile.mkdtemp(prefix="sd-minorc-off-")
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def W(t):
    return f"{{{W_NS}}}{t}"


def run_office(src, table, name):
    dst = os.path.join(D, name)
    tr = DictTr(table)
    rep = O.translate_office(src, dst, tr, dict(OPTS))
    return dst, rep, tr


def compare_ok(src, dst, label):
    res = OC.compare(src, dst)
    check(f"{label}: office_compare GIU DU (rc 0)", res["ok"],
          {k: res[k] for k in ("lost_parts", "skeleton_diff", "media_changed", "geo_changed", "cells")})
    lost = O._office_lost(src, dst) + O._office_skeleton_diff(src, dst)
    check(f"{label}: kiem tra do-no-harm cua app: 0 mat / 0 sai khung", lost == [], lost)


def part(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name)


def zpatch(src, dst, edits):
    """Chep goi src -> dst, thay noi dung phan theo edits {ten: ham(bytes)->bytes | bytes}."""
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        names = zi.namelist()
        for n in names:
            data = zi.read(n)
            if n in edits:
                e = edits[n]
                data = e(data) if callable(e) else e
            zo.writestr(n, data)
        for n, e in edits.items():
            if n not in names:
                zo.writestr(n, e if not callable(e) else e(b""))


# ============================================================== DOCX (A4a lien ket / binh luan, A4b alt-text)
import docx  # noqa: E402
from docx.opc.constants import RELATIONSHIP_TYPE as RTYPE  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402


def _r(text):
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _hl(doc, url, text):
    rid = doc.part.relate_to(url, RTYPE.HYPERLINK, is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = _r(text)
    rpr = OxmlElement("w:rPr")
    st = OxmlElement("w:rStyle")
    st.set(qn("w:val"), "Hyperlink")
    rpr.append(st)
    r.insert(0, rpr)
    h.append(r)
    return h


def _fld_run(kind, instr=None):
    r = OxmlElement("w:r")
    if instr is not None:
        it = OxmlElement("w:instrText")
        it.set(qn("xml:space"), "preserve")
        it.text = instr
        r.append(it)
    else:
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), kind)
        r.append(fc)
    return r


doc = docx.Document()
p1 = doc.add_paragraph()._p
p1.append(_r("Click "))
p1.append(_hl(doc, "https://example.org/form", "here"))
p1.append(_r(" to download the form."))
p2 = doc.add_paragraph()._p
p2.append(_r("Open "))
p2.append(_hl(doc, "https://example.org/report", "the report"))
p2.append(_r(" now."))
p3 = doc.add_paragraph()._p
p3.append(_r("See "))
p3.append(_hl(doc, "https://example.org/page", "this page"))
p3.append(_r(" for details."))
p4 = doc.add_paragraph()._p  # truong HYPERLINK (fldChar) giua cau
p4.append(_r("Visit "))
p4.append(_fld_run("begin"))
p4.append(_fld_run(None, ' HYPERLINK "https://example.org/" '))
p4.append(_fld_run("separate"))
p4.append(_r("our website"))
p4.append(_fld_run("end"))
p4.append(_r(" for updates."))
para5 = doc.add_paragraph()
para5.add_run("The patient was ")
r_st = para5.add_run("stable")
para5.add_run(" overnight.")
doc.add_comment(r_st, text="Confirm with the night nurse", author="QA", initials="Q")
p6 = doc.add_paragraph()._p  # ngat dong roi lien ket rieng 1 dong -> KHONG gop cau
p6.append(_r("Give the infusion slowly"))
_rb = OxmlElement("w:r")
_rb.append(OxmlElement("w:br"))
p6.append(_rb)
p6.append(_hl(doc, "https://example.org/guide", "see the guide"))
# anh co chu thay the
png = os.path.join(D, "img.png")
with open(png, "wb") as fh:
    fh.write(FX.png_bytes())
doc.add_picture(png)
doc.add_picture(png)
docprs = list(doc.element.body.iter(qn("wp:docPr")))
docprs[0].set("descr", "Chest X-ray of the patient")
docprs[0].set("title", "X-ray image")
docprs[1].set("descr", "image1.png")
src_docx = os.path.join(D, "links.docx")
doc.save(src_docx)

T_DOCX = {
    "Click here to download the form.": "Nhấp vào đây để tải biểu mẫu.",
    "here": "đây",
    "Open the report now.": "Mở báo cáo ngay.",
    "the report": "bản báo cáo",
    "See this page for details.": "Xem chi tiết ở đó.",
    "this page": "trang này",
    "Visit our website for updates.": "Truy cập trang web của chúng tôi để cập nhật.",
    "our website": "trang web của chúng tôi",
    "The patient was stable overnight.": "Bệnh nhân ổn định qua đêm.",
    "Chest X-ray of the patient": "Phim X-quang ngực của bệnh nhân",
    "X-ray image": "Ảnh X-quang",
}
dst, rep, tr = run_office(src_docx, T_DOCX, "links_vi.docx")
compare_ok(src_docx, dst, "DOCX lien ket")
root = etree.fromstring(part(dst, "word/document.xml"))
paras = list(root.iter(W("p")))


def ptext(p):
    return "".join(t.text or "" for t in p.iter(W("t")))


def link_text(p):
    return ["".join(t.text or "" for t in h.iter(W("t"))) for h in p.iter(W("hyperlink"))]


rels = part(dst, "word/_rels/document.xml.rels").decode()
check("A4a-1 DOCX 'Click [here] to download...' -> 1 cau lien mach", ptext(paras[0]) == "Nhấp vào đây để tải biểu mẫu.",
      ptext(paras[0]))
check("A4a-1 DOCX lien ket nam tren dung cum 'đây'", link_text(paras[0]) == ["đây"], link_text(paras[0]))
check("A4a-1 DOCX dich lien ket giu nguyen (r:id + Target)", "https://example.org/form" in rels
      and all(h.get(f"{{{R_NS}}}id") for h in paras[0].iter(W("hyperlink"))), rels[:200])
check("A4a-2 DOCX khop gan dung ('bản báo cáo' ~ 'báo cáo')", ptext(paras[1]) == "Mở báo cáo ngay."
      and link_text(paras[1]) == ["báo cáo"], (ptext(paras[1]), link_text(paras[1])))
check("A4a-3 DOCX khong dinh vi duoc -> dich tung manh, link VAN co chu dich",
      link_text(paras[2]) == ["trang này"] and ptext(paras[2]).startswith("VI<See>") and "VI<for details.>" in ptext(paras[2]),
      (ptext(paras[2]), link_text(paras[2])))
instr = "".join(t.text or "" for t in paras[3].iter(W("instrText")))
check("A4a-4 DOCX truong HYPERLINK giua cau -> 1 cau, ket qua truong = cum tuong ung, ma truong giu",
      ptext(paras[3]) == "Truy cập trang web của chúng tôi để cập nhật." and instr == ' HYPERLINK "https://example.org/" '
      and any((r.findtext(W("t")) or "") == "trang web của chúng tôi" for r in paras[3].iter(W("r"))), (ptext(paras[3]), instr))
check("A4a-5 DOCX dau binh luan giua cau -> 1 cau, dau binh luan con du",
      ptext(paras[4]) == "Bệnh nhân ổn định qua đêm." and len(list(paras[4].iter(W("commentReference")))) == 1
      and len(list(paras[4].iter(W("commentRangeStart")))) == 1, ptext(paras[4]))
check("A4a-8 DOCX lien ket sau ngat dong = dong rieng -> dich rieng nhu cu (khong gop cau)",
      link_text(paras[5]) == ["VI<see the guide>"] and ptext(paras[5]).startswith("VI<Give the infusion slowly>"),
      (ptext(paras[5]), link_text(paras[5])))
dps = list(root.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr"))
check("A4b-1 DOCX chu thay the anh (descr + title) duoc dich", dps[0].get("descr") == "Phim X-quang ngực của bệnh nhân"
      and dps[0].get("title") == "Ảnh X-quang", (dps[0].get("descr"), dps[0].get("title")))
check("A4b-1 DOCX alt-text chi la ten file -> giu nguyen", dps[1].get("descr") == "image1.png", dps[1].get("descr"))
check("A4 DOCX khong canh bao loi", not rep["warnings"], rep["warnings"])
check("A4 DOCX ban dich khong mat chu nao cua link (moi w:hyperlink con chu)",
      all(x.strip() for p in paras for x in link_text(p)), [link_text(p) for p in paras])

# ============================================================== PPTX (A4a a:hlinkClick, A4b alt-text)
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

prs = Presentation()
sl = prs.slides.add_slide(prs.slide_layouts[6])
tb = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
pp = tb.text_frame.paragraphs[0]
for txt, url in (("Read ", None), ("the guide", "https://example.org/guide"), (" before use.", None)):
    rr = pp.add_run()
    rr.text = txt
    if url:
        rr.hyperlink.address = url
pic = sl.shapes.add_picture(png, Inches(1), Inches(3))
pic._element.nvPicPr.cNvPr.set("descr", "Ward floor plan")
src_pptx = os.path.join(D, "links.pptx")
prs.save(src_pptx)
T_PPTX = {"Read the guide before use.": "Đọc hướng dẫn trước khi dùng.", "the guide": "hướng dẫn",
          "Ward floor plan": "Sơ đồ mặt bằng khoa"}
dst, rep, tr = run_office(src_pptx, T_PPTX, "links_vi.pptx")
compare_ok(src_pptx, dst, "PPTX lien ket")
sroot = etree.fromstring(part(dst, "ppt/slides/slide1.xml"))
ap = [p for p in sroot.iter(f"{{{A_NS}}}p") if p.find(f"{{{A_NS}}}r") is not None][0]
runs = [(r.findtext(f"{{{A_NS}}}t") or "", r.find(f"{{{A_NS}}}rPr/{{{A_NS}}}hlinkClick") is not None)
        for r in ap.iter(f"{{{A_NS}}}r")]
check("A4a-6 PPTX cau co lien ket -> 1 cau lien mach", "".join(t for t, _ in runs) == "Đọc hướng dẫn trước khi dùng.", runs)
check("A4a-6 PPTX run lien ket VAN CO CHU = 'hướng dẫn' (truoc day bi xoa chu = mat link)",
      [t for t, lk in runs if lk] == ["hướng dẫn"], runs)
cnv = [e.get("descr") for e in sroot.iter("{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr") if e.get("descr")]
check("A4b-2 PPTX chu thay the anh duoc dich", cnv == ["Sơ đồ mặt bằng khoa"], cnv)
# Tu kiem bo so (luat AGENTS: known-bad phai do ra): run lien ket bi xoa chu (loi cu) -> office_compare + app bao
bad = os.path.join(D, "links_badlink.pptx")
zpatch(dst, bad, {"ppt/slides/slide1.xml": lambda b: b.replace("<a:t>hướng dẫn</a:t>".encode(), b"<a:t></a:t>")})
check("A4a-6b known-bad: run lien ket rong -> office_compare BAO KHAC (rc 1)", not OC.compare(src_pptx, bad)["ok"])
check("A4a-6b known-bad: run lien ket rong -> kiem tra khung cua app BAO", bool(O._office_skeleton_diff(src_pptx, bad)))
check("A4a-6b known-good: ban dich dung -> office_compare rc 0", OC.compare(src_pptx, dst)["ok"])

# ============================================================== XLSX (A3 dau/chan trang, A4b, C10, a:hlinkClick)
base_xlsx = os.path.join(D, "fx_base.xlsx")
FX.make_xlsx(base_xlsx)
HF_NEW = ('<headerFooter differentOddEven="1" differentFirst="1">'
          '<oddHeader>&amp;L&amp;"Arial,Bold"Duty roster &amp;P / &amp;N&amp;RDate &amp;D</oddHeader>'
          '<oddFooter>&amp;LPage &amp;P of &amp;N&amp;RPrinted &amp;D</oddFooter>'
          '<evenHeader>&amp;CSmith &amp;&amp; Sons report&amp;K00FF00</evenHeader>'
          '<evenFooter>&amp;C&amp;12Copies</evenFooter>'
          '<firstHeader>&amp;C&amp;BConfidential&amp;B - ward &amp;A</firstHeader>'
          '<firstFooter>&amp;R&amp;P+1</firstFooter></headerFooter>')


def _sheet1(b):
    s = b.decode()
    s = re.sub(r"<headerFooter>.*?</headerFooter>", HF_NEW, s)
    return s.encode()


def _drawing(b):
    s = b.decode()
    s = s.replace('<a:p><a:r><a:rPr lang="en-US" sz="1100"/><a:t>Monitor the creatinine level weekly.</a:t>',
                  '<a:p><a:r><a:rPr lang="en-US" sz="1100"/><a:t xml:space="preserve">Follow </a:t></a:r>'
                  '<a:r><a:rPr lang="en-US" sz="1100"><a:hlinkClick r:id="rIdH9"/></a:rPr><a:t>the protocol</a:t></a:r>'
                  '<a:r><a:rPr lang="en-US" sz="1100"/><a:t xml:space="preserve"> at all times.</a:t></a:r></a:p>'
                  '<a:p><a:r><a:rPr lang="en-US" sz="1100"/><a:t>Monitor the creatinine level weekly.</a:t>', 1)
    assert "rIdH9" in s
    if 'xmlns:r="' not in s.split(">", 2)[1] and 'xmlns:r=' not in s[:600]:
        s = s.replace("<xdr:wsDr ", f'<xdr:wsDr xmlns:r="{R_NS}" ', 1)
    return s.encode()


def _drels(b):
    s = b.decode()
    return s.replace("</Relationships>", f'<Relationship Id="rIdH9" Type="{R_NS}/hyperlink" '
                     'Target="https://example.org/protocol" TargetMode="External"/></Relationships>').encode()


src_xlsx = os.path.join(D, "hf.xlsx")
zpatch(base_xlsx, src_xlsx, {"xl/worksheets/sheet1.xml": _sheet1, "xl/drawings/drawing1.xml": _drawing,
                             "xl/drawings/_rels/drawing1.xml.rels": _drels})
T_X = {
    "Duty roster 401 / 402": "Lịch trực 401 / 402",
    "Date 401": "Ngày 401",
    "Page 401 of 402": "Trang 401 / 402",
    "Printed 401": "In ngày 401",
    "Smith & Sons report": "Báo cáo Smith & Sons",
    "Copies": "3 bản",
    "Confidential": "Mật",
    " - ward 401": " - khoa 401",
    "Drug": "Thuốc", "Pick one drug": "Chọn một thuốc", "Invalid drug": "Thuốc không hợp lệ",
    "Choose a drug from the list": "Chọn thuốc trong danh sách",
    "Ward logo": "Logo khoa",
    "Follow the protocol at all times.": "Luôn tuân theo quy trình.", "the protocol": "quy trình",
}
dst, rep, tr = run_office(src_xlsx, T_X, "hf_vi.xlsx")
compare_ok(src_xlsx, dst, "XLSX dau/chan trang + DV + alt")
sh = etree.fromstring(part(dst, "xl/worksheets/sheet1.xml"))
hf = {etree.QName(e).localname: e.text for e in sh.find(f"{{{S_NS}}}headerFooter")}
EXP = {
    "oddHeader": '&L&"Arial,Bold"Lịch trực &P / &N&RNgày &D',
    "oddFooter": "&LTrang &P / &N&RIn ngày &D",
    "evenHeader": "&CBáo cáo Smith && Sons&K00FF00",
    "evenFooter": "&C&12 3 bản",
    "firstHeader": "&C&BMật&B - khoa &A",
    "firstFooter": "&R&P+1",
}
for k, v in EXP.items():
    check(f"A3 {k}: chu dich, ma & giu nguyen byte", hf.get(k) == v, (hf.get(k), v))
check("A3 khong con canh bao 'chua ho tro dich dau/chan trang'",
      not any("đầu trang/chân trang Excel" in w for w in rep["warnings"]) and not rep.get("hf_kept"), rep["warnings"])
dv = sh.find(f".//{{{S_NS}}}dataValidation")
check("A4b-3 XLSX kiem tra du lieu: promptTitle/prompt/errorTitle/error duoc dich",
      (dv.get("promptTitle"), dv.get("prompt"), dv.get("errorTitle"), dv.get("error"))
      == ("Thuốc", "Chọn một thuốc", "Thuốc không hợp lệ", "Chọn thuốc trong danh sách"), dict(dv.attrib))
check("A4b-3 XLSX kiem tra du lieu: danh sach / pham vi giu nguyen",
      dv.findtext(f"{{{S_NS}}}formula1") == "Sheet2!$A$6:$A$8" and dv.get("sqref") == "B3:B5", dict(dv.attrib))
dr = etree.fromstring(part(dst, "xl/drawings/drawing1.xml"))
XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
check("A4b-4 XLSX chu thay the anh (xdr:cNvPr descr) duoc dich",
      [e.get("descr") for e in dr.iter(XDR + "cNvPr") if e.get("descr")] == ["Logo khoa"],
      [e.get("descr") for e in dr.iter(XDR + "cNvPr")])
lp = [p for p in dr.iter(f"{{{A_NS}}}p") if p.find(f".//{{{A_NS}}}hlinkClick") is not None][0]
lruns = [(r.findtext(f"{{{A_NS}}}t") or "", r.find(f"{{{A_NS}}}rPr/{{{A_NS}}}hlinkClick") is not None)
         for r in lp.iter(f"{{{A_NS}}}r")]
check("A4a-7 XLSX khung chu co lien ket -> 1 cau, run link con chu 'quy trình'",
      "".join(t for t, _ in lruns) == "Luôn tuân theo quy trình." and [t for t, lk in lruns if lk] == ["quy trình"], lruns)
# C10: ten sheet, ten dinh nghia, chuoi trong cong thuc giu goc (co chu dich)
check("C10 workbook.xml (ten sheet + ten dinh nghia) giu NGUYEN BYTE",
      part(dst, "xl/workbook.xml") == part(src_xlsx, "xl/workbook.xml"))
fs = [f.text for f in sh.iter(f"{{{S_NS}}}f")]
check("C10 chuoi trong cong thuc ('High'/'Low', Sheet2!) giu nguyen",
      'IF(C3>Sheet2!$B$3,"High","Low")' in fs and 'COUNTIF(G3:G5,"High")' in fs, fs)
check("C10 chuoi cong thuc khong bi gui di dich", not any("High" == c or "Sheet2" in c for c in tr.calls), tr.calls)

# A3: qua 255 ky tu / ma truong bi bo dich lam mat -> GIU GOC dung chuoi do + bao; chuoi khac van dich
T_BAD = dict(T_X)
T_BAD["Page 401 of 402"] = "Trang 401"  # bo dich lam mat so giu cho &N
T_BAD["Smith & Sons report"] = "Báo cáo " + "rất dài " * 40
dst2, rep2, _tr2 = run_office(src_xlsx, T_BAD, "hf_bad_vi.xlsx")
compare_ok(src_xlsx, dst2, "XLSX dau/chan trang loi")
hf2 = {etree.QName(e).localname: e.text for e in
       etree.fromstring(part(dst2, "xl/worksheets/sheet1.xml")).find(f"{{{S_NS}}}headerFooter")}
check("A3 ma &N bi mat khi dich -> oddFooter GIU GOC", hf2["oddFooter"] == "&LPage &P of &N&RPrinted &D", hf2["oddFooter"])
check("A3 > 255 ky tu -> evenHeader GIU GOC (khong cat)", hf2["evenHeader"] == "&CSmith && Sons report&K00FF00",
      hf2["evenHeader"])
check("A3 cac dau/chan trang khac van dich", hf2["oddHeader"] == EXP["oddHeader"], hf2["oddHeader"])
check("A3 bao ro 2 cho giu goc (co '255')", len([w for w in rep2["warnings"] if "Không dịch được đoạn" in w]) == 2
      and any("255" in w for w in rep2["warnings"]), rep2["warnings"])
from app import warn_i18n as WI  # noqa: E402

VI_RAW = re.compile(r"[ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđ]")
check("A3 canh bao giu goc co ban en/fr (mau warn_i18n)", all(
    not VI_RAW.search(WI.for_user(w, lg)) for w in rep2["warnings"] for lg in ("en", "fr")),
    [WI.for_user(w, "en") for w in rep2["warnings"]])
T_DV = dict(T_X)
T_DV["Invalid drug"] = "Thuốc không có trong danh sách của khoa"  # > 32 ky tu (gioi han Excel)
dst3, rep3, _ = run_office(src_xlsx, T_DV, "dv_vi.xlsx")
dv3 = etree.fromstring(part(dst3, "xl/worksheets/sheet1.xml")).find(f".//{{{S_NS}}}dataValidation")
check("A4b-5 errorTitle qua 32 ky tu -> GIU GOC + bao; cac loi nhac khac van dich",
      dv3.get("errorTitle") == "Invalid drug" and dv3.get("prompt") == "Chọn một thuốc"
      and any("32" in w for w in rep3["warnings"]), (dict(dv3.attrib), rep3["warnings"]))
compare_ok(src_xlsx, dst3, "XLSX DV qua gioi han")

# ============================================================== Duong Google THAT (Translator + worker gia): van LO
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
CALLS = []


class Wk:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        return "\n".join(("vi:" + ln) if ln.strip() else ln for ln in text.split("\n"))

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google", "medical_glossary": True}
    C.apply_translate_mode(st, "online_only")
    t = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=Wk)
    t._browser_unavailable = False
    t._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    t.reset_batch_flags()
    t._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return t


for label, src in (("XLSX", src_xlsx), ("DOCX", src_docx), ("PPTX", src_pptx)):
    CALLS.clear()
    dstg = os.path.join(D, "g_" + os.path.basename(src))
    repg = O.translate_office(src, dstg, mk_tr(), dict(OPTS))
    print("   CALLS:", [c[:300] for c in CALLS])
    print(f"  {label}: requests={len(CALLS)} translated={repg.get('translated_blocks')} failed={repg.get('failed_blocks')}")
    check(f"B {label}: Google gom LO (<= 2 request)", len(CALLS) <= 2, len(CALLS))
    check(f"B {label}: 0 doan loi", int(repg.get("failed_blocks", 0)) == 0, repg.get("warnings"))
    compare_ok(src, dstg, f"B {label}")
    if label == "XLSX":
        hfg = {etree.QName(e).localname: e.text for e in
               etree.fromstring(part(dstg, "xl/worksheets/sheet1.xml")).find(f"{{{S_NS}}}headerFooter")}
        check("B XLSX dau trang qua Google (gia): 'Page &P of &N' dich ca cum, ma giu",
              hfg["oddFooter"] == "&Lvi:Page &P of &N&Rvi:Printed &D", hfg["oddFooter"])
    if label == "DOCX":
        rg = etree.fromstring(part(dstg, "word/document.xml"))
        pg = list(rg.iter(W("p")))
        check("B DOCX qua Google (gia): cau co link = 1 cau ('vi:Click here to download the form.')",
              ptext(pg[0]) == "vi:Click here to download the form." and link_text(pg[0]) == ["here"],
              (ptext(pg[0]), link_text(pg[0])))

print(f"\nPASSED {len(passed)} / FAILED {len(failed)}")
for f in failed:
    print("  FAIL:", f)
sys.exit(1 if failed else 0)
