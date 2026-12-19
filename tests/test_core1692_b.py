"""1.6.9.2 lane B: PowerPoint tran khung + dich uu tien mot phan
(sheet/trang chieu/chuong) + dem dieu khien don giao dien.

Synthetic tu tao (python-pptx/openpyxl/python-docx), 0 Google/Lens
that: translator gia co bo nho dich (TM) dem lan goi "Google" -
phan da dich dich tiep phai 0 lan goi lai. Chay tren PC that.
"""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import os  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import zipfile  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


from app import core1692_b as C  # noqa: E402
from app import job_plan1688 as JP  # noqa: E402

TMP = tempfile.mkdtemp(prefix="sd1692b-")


class FakeTranslator:
    """Google gia + TM: da dich thi tra tu bo nho, 0 lan goi moi."""

    def __init__(self):
        self.tm = {}
        self.google_calls = []
        self.offline_count = 0
        self.offline3_count = 0
        self.last_failed_paragraphs = 0
        self.last_failed_chars = 0
        self.src_lang_hint = None
        self.office_slow_rest = False

    def set_book_context(self, path):
        pass

    def _vi_source(self, src, text):
        return False

    def translate_text(self, text, src, dst, glossary=None,
                       specialty="general"):
        if text in self.tm:
            return self.tm[text]
        self.google_calls.append(text)
        out = "Bản dịch tiếng Việt: " + text
        self.tm[text] = out
        return out

    def prefetch_google(self, paras, src, dst, glossary=None,
                        specialty="general"):
        n = 0
        for p in paras:
            if p not in self.tm:
                self.translate_text(p, src, dst, glossary, specialty)
                n += 1
        return n


OPTS = {"src_lang": "en", "dst_lang": "vi", "glossary": {},
        "specialty": "general", "picture_text_redraw": False,
        "fit_selfcheck": True}


def zip_text(path, part):
    with zipfile.ZipFile(path) as z:
        return z.read(part).decode("utf-8", "replace")


def all_zip_text(path):
    with zipfile.ZipFile(path) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace")
                         for n in z.namelist() if n.endswith(".xml"))


# ------------------------------------------- (1) PowerPoint tran khung
from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402
from pptx.enum.text import MSO_AUTO_SIZE  # noqa: E402

prs = Presentation()
blank = prs.slide_layouts[6]
# Slide 1: khung nho, ban dich dai -> thu nho trong khung
s1 = prs.slides.add_slide(blank)
tb = s1.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(4),
                           Inches(2.4))
tf = tb.text_frame
tf.word_wrap = True
tf.text = "Short source text here."
for p in tf.paragraphs:
    for r in p.runs:
        r.font.size = Pt(24)
tb.name = "KhungThan"
# Slide 2: khung 1 dong (wrap=none), dich rat dai -> xuong dong/vang
s2 = prs.slides.add_slide(blank)
tb2 = s2.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(2.5),
                            Inches(0.6))
tb2.text_frame.word_wrap = False
tb2.text_frame.text = "One line title."
for p in tb2.text_frame.paragraphs:
    for r in p.runs:
        r.font.size = Pt(28)
tb2.name = "KhungMotDong"
# Slide 3: bang, o nho chu dai
s3 = prs.slides.add_slide(blank)
gt = s3.shapes.add_table(2, 2, Inches(0.5), Inches(0.5), Inches(6),
                         Inches(2.4))
gt.name = "BangChinh"
gt.table.cell(0, 0).text = "Cell head."
gt.table.cell(0, 1).text = "Value."
gt.table.cell(1, 0).text = "Row label."
gt.table.cell(1, 1).text = "Data."
for row in gt.table.rows:
    for cell in row.cells:
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(20)
# Slide 4: ghi chu thuyet trinh dai + khung tu gian (spAutoFit)
s4 = prs.slides.add_slide(blank)
tb4 = s4.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(3),
                            Inches(0.8))
tb4.text_frame.word_wrap = True
tb4.text_frame.auto_size = MSO_AUTO_SIZE.SHAPE_TO_FIT_TEXT
tb4.text_frame.text = "Auto fit box."
for p in tb4.text_frame.paragraphs:
    for r in p.runs:
        r.font.size = Pt(24)
tb4.name = "KhungTuGian"
notes = s4.notes_slide.notes_text_frame
notes.text = "Speaker note short."
# Slide 5: chu goc da tran san (khong doi khi dich) -> chi liet ke
s5 = prs.slides.add_slide(blank)
tb5 = s5.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(2),
                            Inches(0.5))
tb5.text_frame.word_wrap = True
tb5.text_frame.text = ("This original text already overflows the "
                       "small box by a very long way indeed yes.")
for p in tb5.text_frame.paragraphs:
    for r in p.runs:
        r.font.size = Pt(28)
tb5.name = "KhungTranSan"

src_pptx = os.path.join(TMP, "src.pptx")
prs.save(src_pptx)

# Ban dich gia lap: thay chu dai hon vao dst (slide 5 giu nguyen)
dst_pptx = os.path.join(TMP, "dst.pptx")
shutil.copyfile(src_pptx, dst_pptx)
prs2 = Presentation(dst_pptx)
long_vi = ("Đây là bản dịch tiếng Việt dài hơn hẳn bản gốc, nói về "
           "tế bào miễn dịch và kháng thể trong mô bạch huyết của "
           "cơ thể người bệnh cần được theo dõi cẩn thận mỗi ngày.")
prs2.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].text = long_vi
prs2.slides[1].shapes[0].text_frame.paragraphs[0].runs[0].text = \
    long_vi + " " + long_vi
prs2.slides[2].shapes[0].table.cell(1, 1).text_frame.paragraphs[0] \
    .runs[0].text = long_vi
prs2.slides[3].shapes[0].text_frame.paragraphs[0].runs[0].text = long_vi
_nr = prs2.slides[3].notes_slide.notes_text_frame.paragraphs[0].runs[0]
_nr.text = long_vi + " " + long_vi + " " + long_vi
_nr.font.size = Pt(28)
boxes_before = {}
for i, sl in enumerate(prs2.slides):
    for sh in sl.shapes:
        boxes_before[(i, sh.name)] = (sh.left, sh.top, sh.width, sh.height)
prs2.save(dst_pptx)

rep = C.fit_pptx_overflow(src_pptx, dst_pptx)
print("PPTX_FIT", rep["summary_vi"])
for it in rep["items"]:
    print(" ITEM", it["slide"], it["kind"], it["shape"], it["action"],
          it["scale"], it["overflow"])
check("pptx: kiem du khung gom ghi chu",
      rep["checked"] >= 8 and rep["notes_checked"] >= 1, str(rep))
check("pptx: co khung thu nho trong khung goc", rep["shrunk"] >= 1)
check("pptx: khung tran het muc -> vang + liet ke tung trang/khung",
      rep["yellow"] >= 1 and any(i["action"] == "yellow"
                                 for i in rep["items"]))
check("pptx: ghi chu duoc kiem (notes_checked>=1, co muc ghi chu "
      "neu tran)", rep["notes_checked"] >= 1)
check("pptx: tran san tu goc chi liet ke, khong sua",
      rep["preexisting"] >= 1 and any(
          i["action"] == "preexisting" and i["slide"] == 5
          for i in rep["items"]), str(rep["items"]))
prs3 = Presentation(dst_pptx)
boxes_after = {}
for i, sl in enumerate(prs3.slides):
    for sh in sl.shapes:
        boxes_after[(i, sh.name)] = (sh.left, sh.top, sh.width, sh.height)
check("pptx: khong khung nao bi phong to/doi vi tri",
      boxes_before == boxes_after,
      f"{boxes_before} vs {boxes_after}")
xml_all = all_zip_text(dst_pptx)
check("pptx: co normAutofit fontScale (thu nho that trong file)",
      "normAutofit" in xml_all and "fontScale" in xml_all)
check("pptx: khong con spAutoFit o khung da sua (khung khong tu gian)",
      "spAutoFit" not in zip_text(dst_pptx, "ppt/slides/slide4.xml"))
check("pptx: to vang dac FFFF00 trong file", "FFFF00" in xml_all)
print("NOTES_TEXT", repr(
    prs3.slides[3].notes_slide.notes_text_frame.text[:120]))
check("pptx: ghi chu con nguyen, khong mat",
      "bản dịch tiếng việt" in all_zip_text(dst_pptx).lower()
      and prs3.slides[3].has_notes_slide
      and "Đây là bản dịch" in
      prs3.slides[3].notes_slide.notes_text_frame.text)
# Idempotent: chay lai khong thu nho them
rep2 = C.fit_pptx_overflow(src_pptx, dst_pptx)
scales1 = {(i["slide"], i["shape"]): i["scale"] for i in rep["items"]}
scales2 = {(i["slide"], i["shape"]): i["scale"] for i in rep2["items"]}
check("pptx: chay lai khong thu nho them (idempotent)",
      all(scales2.get(k, v) >= v - 0.001 for k, v in scales1.items()),
      f"{scales1} vs {scales2}")
audit = C.audit_pptx_overflow(src_pptx, dst_pptx)
check("pptx: audit chi doc tra bao cao", audit["checked"] == rep["checked"])

# ------------------------------------------- (2) uu tien: PowerPoint
from app.office import translate_office  # noqa: E402

prs = Presentation()
for i in range(3):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    box = sl.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(6),
                                Inches(2))
    box.text_frame.word_wrap = True
    box.text_frame.text = f"Slide {i + 1} immune cells produce antibodies."
    sl.notes_slide.notes_text_frame.text = \
        f"Note {i + 1} about antibody response."
p_src = os.path.join(TMP, "prio.pptx")
prs.save(p_src)
units = C.list_units(p_src)
print("UNITS_PPTX", [(u["id"], u["label"], u["chars"]) for u in units])
check("pptx units: 3 trang chieu kem ghi chu",
      len(units) == 3 and all(u["kind"] == "slide" for u in units)
      and all(len(u["texts"]) >= 2 for u in units))
plan = C.plan_partial(units, ["slide:2"])
check("plan: chon trang 2 truoc, con lai sau",
      plan["order"] == ["slide:2", "slide:1", "slide:3"]
      and plan["deferred"] == ["slide:1", "slide:3"])
fake = FakeTranslator()
proxy = C.PriorityTranslator(fake, plan)
p_dst = os.path.join(TMP, "prio-vi.pptx")
rep = translate_office(p_src, p_dst, proxy, dict(OPTS))
rep = C.mark_deferred_yellow(p_dst, plan, rep) and rep
print("PRIO_PPTX stats", proxy.stats1692, "google", fake.google_calls)
out = Presentation(p_dst)
texts = [sl.shapes[0].text_frame.text for sl in out.slides]
notes_out = [sl.notes_slide.notes_text_frame.text for sl in out.slides]
check("uu tien pptx: trang chon da dich (ca ghi chu)",
      texts[1].startswith("Bản dịch") and notes_out[1].startswith("Bản dịch"),
      str(texts) + str(notes_out))
check("uu tien pptx: trang con lai giu goc",
      texts[0].startswith("Slide 1") and texts[2].startswith("Slide 3")
      and notes_out[0].startswith("Note 1"))
check("uu tien pptx: khong gui dich phan con lai",
      not any("Slide 1" in c or "Slide 3" in c or "Note 1" in c
              or "Note 3" in c for c in fake.google_calls),
      str(fake.google_calls))
check("uu tien pptx: phan chua dich to vang + dem",
      rep["partial_1692"]["deferred_yellow"] >= 4
      and "FFFF00" in all_zip_text(p_dst), str(rep.get("partial_1692")))
# Dich tiep phan con lai: phan da xong 0 lan goi Google lai
calls_before = list(fake.google_calls)
p_dst2 = os.path.join(TMP, "prio-vi2.pptx")
rep2 = translate_office(p_src, p_dst2, fake, dict(OPTS))
new_calls = fake.google_calls[len(calls_before):]
print("RESUME_PPTX new calls", new_calls)
check("dich tiep pptx: chi goi phan con lai, phan xong 0 goi lai",
      new_calls and not any("Slide 2" in c or "Note 2" in c
                            for c in new_calls), str(new_calls))
out2 = Presentation(p_dst2)
check("dich tiep pptx: ca 3 trang da dich",
      all(sl.shapes[0].text_frame.text.startswith("Bản dịch")
          for sl in out2.slides))

# ------------------------------------------- (2) uu tien: Excel sheet
from openpyxl import Workbook, load_workbook  # noqa: E402

wb = Workbook()
ws = wb.active
ws.title = "Alpha"
ws["A1"] = "Alpha sheet immune cells."
ws["A2"] = 12.5
ws2 = wb.create_sheet("Beta")
ws2["A1"] = "Beta sheet antibody response."
ws3 = wb.create_sheet("Gamma")
ws3["A1"] = "Gamma sheet tissue sample."
x_src = os.path.join(TMP, "prio.xlsx")
wb.save(x_src)
units = C.list_units(x_src)
print("UNITS_XLSX", [(u["id"], u["label"]) for u in units])
check("xlsx units: 3 sheet dung thu tu",
      [u["label"] for u in units] ==
      ["Sheet “Alpha”", "Sheet “Beta”", "Sheet “Gamma”"])
plan = C.plan_partial(units, ["sheet:1"])
fake = FakeTranslator()
proxy = C.PriorityTranslator(fake, plan)
x_dst = os.path.join(TMP, "prio-vi.xlsx")
rep = translate_office(x_src, x_dst, proxy, dict(OPTS))
_mark = C.mark_deferred_yellow(x_dst, plan, rep)
print("XLSX_MARK", _mark, rep.get("warnings"))
wb2 = load_workbook(x_dst)
check("uu tien xlsx: sheet chon da dich, con lai goc, so giu nguyen",
      str(wb2["Beta"]["A1"].value).startswith("Bản dịch")
      and wb2["Alpha"]["A1"].value == "Alpha sheet immune cells."
      and wb2["Gamma"]["A1"].value == "Gamma sheet tissue sample."
      and wb2["Alpha"]["A2"].value == 12.5,
      str([wb2[s]["A1"].value for s in wb2.sheetnames]))
check("uu tien xlsx: khong gui dich sheet con lai",
      not any("Alpha" in c or "Gamma" in c for c in fake.google_calls),
      str(fake.google_calls))
check("uu tien xlsx: o chua dich to vang (CF FFFFFF00) + dem",
      rep["partial_1692"]["deferred_yellow"] >= 2
      and "FFFFFF00" in all_zip_text(x_dst), str(rep.get("partial_1692")))
calls_before = list(fake.google_calls)
x_dst2 = os.path.join(TMP, "prio-vi2.xlsx")
translate_office(x_src, x_dst2, fake, dict(OPTS))
new_calls = fake.google_calls[len(calls_before):]
check("dich tiep xlsx: sheet da xong 0 goi lai",
      new_calls and not any("Beta" in c for c in new_calls),
      str(new_calls))

# ------------------------------------------- (2) uu tien: Word chuong
from docx import Document  # noqa: E402

doc = Document()
doc.add_heading("Chapter one immune system", level=1)
doc.add_paragraph("First chapter about immune cells and antibodies.")
doc.add_heading("Chapter two tissue response", level=1)
doc.add_paragraph("Second chapter about tissue and marrow response.")
d_src = os.path.join(TMP, "prio.docx")
doc.save(d_src)
units = C.list_units(d_src)
print("UNITS_DOCX", [(u["id"], u["label"], len(u["texts"]))
                      for u in units])
check("docx units: chuong theo Heading 1",
      len(units) >= 2 and any("Chapter one" in u["label"] for u in units)
      and any("Chapter two" in u["label"] for u in units))
first = [u for u in units if "Chapter one" in u["label"]][0]
plan = C.plan_partial(units, [first["id"]])
fake = FakeTranslator()
proxy = C.PriorityTranslator(fake, plan)
d_dst = os.path.join(TMP, "prio-vi.docx")
rep = translate_office(d_src, d_dst, proxy, dict(OPTS))
C.mark_deferred_yellow(d_dst, plan, rep)
doc2 = Document(d_dst)
all_text = "\n".join(p.text for p in doc2.paragraphs)
check("uu tien docx: chuong chon da dich, chuong con lai goc",
      "Bản dịch" in all_text and "Second chapter about" in all_text,
      all_text)
check("uu tien docx: khong gui dich chuong con lai",
      not any("Second chapter" in c for c in fake.google_calls),
      str(fake.google_calls))
check("uu tien docx: phan chua dich to vang + dem",
      rep["partial_1692"]["deferred_yellow"] >= 1
      and 'w:val="yellow"' in all_zip_text(d_dst),
      str(rep.get("partial_1692")))
calls_before = list(fake.google_calls)
d_dst2 = os.path.join(TMP, "prio-vi2.docx")
translate_office(d_src, d_dst2, fake, dict(OPTS))
new_calls = fake.google_calls[len(calls_before):]
check("dich tiep docx: chuong da xong 0 goi lai",
      not any("First chapter" in c for c in new_calls), str(new_calls))

# Proxy: doan con + dung chung + prefetch loc
plan = C.plan_partial(
    [{"id": "slide:1", "kind": "slide", "label": "Trang chiếu 1",
      "texts": ["Alpha beta gamma delta epsilon."], "chars": 32},
     {"id": "slide:2", "kind": "slide", "label": "Trang chiếu 2",
      "texts": ["Zeta eta theta iota kappa."], "chars": 27}],
    ["slide:1"])
fake = FakeTranslator()
proxy = C.PriorityTranslator(fake, plan)
check("proxy: doan con cua phan chua chon -> giu goc",
      proxy.decide1692("eta theta") == "defer"
      and proxy.decide1692("beta gamma") == "translate"
      and proxy.decide1692("Unknown shared footer text") == "shared")
proxy.prefetch_google(["Alpha beta gamma delta epsilon.",
                       "Zeta eta theta iota kappa."], "en", "vi")
check("proxy: prefetch chi gui phan da chon",
      fake.google_calls == ["Alpha beta gamma delta epsilon."]
      and proxy.stats1692["prefetch_deferred"] == 1,
      str(fake.google_calls))

# job_plan: luu lua chon theo noi dung + da xong + bo chon
base = os.path.join(TMP, "base")
os.makedirs(base, exist_ok=True)
JP.set_partial_priority(base, p_src, ["slide:2"])
entry = JP.partial_priority_for(base, p_src)
check("job_plan: nho lua chon uu tien theo file",
      entry and entry["selected"] == ["slide:2"], str(entry))
JP.mark_partial_done(base, p_src, ["slide:2"])
entry = JP.partial_priority_for(base, p_src)
check("job_plan: ghi phan da xong, giu lua chon",
      entry and entry["done"] == ["slide:2"], str(entry))
check("job_plan: thu tu dich tiep bo phan da xong",
      C.resume_order(C.list_units(p_src), ["slide:2"]) ==
      ["slide:1", "slide:3"])
JP.set_partial_priority(base, p_src, [], done_ids=["slide:2"])
check("job_plan: bo chon = dich tiep ca file (khong con uu tien)",
      JP.partial_priority_for(base, p_src) is None)

# ------------------------------------------- (3) dem dieu khien UI
class Stub:
    def __init__(self, cls, text="", managed=True, children=()):
        self._cls, self._text, self._managed = cls, text, managed
        self._children = list(children)

    def winfo_children(self):
        return self._children

    def winfo_class(self):
        return self._cls

    def winfo_manager(self):
        return "pack" if self._managed else ""

    def cget(self, key):
        return self._text if key == "text" else ""


tree = Stub("Frame", children=[
    Stub("TButton", "Dịch"),
    Stub("TButton", "Tạm dừng"),
    Stub("TCombobox"),
    Stub("TButton", "Ẩn hẳn", managed=False),
    Stub("Frame", children=[Stub("TCheckbutton", "Song ngữ")]),
])
counts = C.count_controls(tree)
check("count_controls: dem dung dieu khien dang hien, an khong tinh",
      counts["total"] == 4 and counts["hidden"] == 1
      and counts["labels"] == ["Dịch", "Tạm dừng", "Song ngữ"],
      str(counts))
check("declutter: 2 muc gop co bang chung, khong mat tinh nang",
      len(C.DECLUTTER_1692) == 2
      and all(d["evidence"] and d["merged_into"]
              for d in C.DECLUTTER_1692))

_work = os.environ.get("SD1692_WORK")
if _work:
    os.makedirs(_work, exist_ok=True)
    for _f in os.listdir(TMP):
        if _f.endswith((".pptx", ".xlsx", ".docx")):
            shutil.copyfile(os.path.join(TMP, _f),
                            os.path.join(_work, _f))
    print("WORK_COPIED", _work, sorted(os.listdir(_work)))

print(f"\n{len(passed)} passed, {len(failed)} failed")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
