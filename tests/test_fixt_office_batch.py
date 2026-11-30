"""FIXT-3 (user 2026-11-30 08:48): Office -> Google THEO LO, khong 1 request/o.

Goi HAM THAT translate_office tren file docx/xlsx/pptx that (tao bang python-docx /
openpyxl / python-pptx), Google GIA o lop van chuyen (worker trinh duyet gia, dich
tung dong 'vi:' + dong). Ban cu: 1 request moi doan/o (30 doan -> 30 request).
Ban moi: it request (lo <=50 doan), moi doan van dich, cau truc file giu nguyen.
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import office as O  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name, extra)


CALLS = []
SRCS = []
DROP = {"on": None}


def fake(text):
    out = []
    for ln in text.split("\n"):
        if ln.strip() and DROP["on"] and DROP["on"] in ln:
            ln = re.sub(r"\d+", "", ln, count=1)  # gia lap Google lam mat 1 so
        out.append(("vi:" + ln) if ln.strip() else ln)
    return "\n".join(out)


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        SRCS.append(src)
        return fake(text)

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
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    tr.reset_batch_flags()
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}}
SENT = [f"Patient number {i} was observed in the clinic for routine care today." for i in range(1, 31)]
d = tempfile.mkdtemp(prefix="sd-fixt-office-")

# ---- DOCX: 30 doan
import docx  # noqa: E402

doc = docx.Document()
for s in SENT:
    doc.add_paragraph(s)
src = os.path.join(d, "a.docx")
doc.save(src)
tr = mk_tr()
CALLS.clear()
rep = O.translate_office(src, os.path.join(d, "a_vi.docx"), tr, dict(OPTS))
out = [p.text for p in docx.Document(os.path.join(d, "a_vi.docx")).paragraphs if p.text.strip()]
check("O1 docx 30 doan -> <=2 request Google (ban cu 30)", len(CALLS) <= 2, f"requests={len(CALLS)}")
check("O1 docx moi doan deu dich, dung thu tu, giu so", len(out) == 30
      and all(o.startswith("vi:") and str(i) in o for i, o in enumerate(out, 1)), repr(out[:2]))
check("O1 docx khong doan loi", int(rep.get("failed_blocks", 0)) == 0, repr(rep.get("failed_blocks")))

# ---- XLSX: 30 o
import openpyxl  # noqa: E402

wb = openpyxl.Workbook()
ws = wb.active
for i, s in enumerate(SENT, 1):
    ws.cell(row=i, column=1, value=s)
    ws.cell(row=i, column=2, value=i * 10)
src = os.path.join(d, "b.xlsx")
wb.save(src)
tr = mk_tr()
CALLS.clear()
rep = O.translate_office(src, os.path.join(d, "b_vi.xlsx"), tr, dict(OPTS))
ws2 = openpyxl.load_workbook(os.path.join(d, "b_vi.xlsx")).active
vals = [ws2.cell(row=i, column=1).value for i in range(1, 31)]
nums = [ws2.cell(row=i, column=2).value for i in range(1, 31)]
check("O2 xlsx 30 o -> <=2 request (ban cu 30)", len(CALLS) <= 2, f"requests={len(CALLS)}")
check("O2 xlsx moi o dich dung o, so o B giu nguyen", all(str(v).startswith("vi:") for v in vals)
      and nums == [i * 10 for i in range(1, 31)], repr(vals[:2]))

# ---- PPTX: 12 khung
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

prs = Presentation()
for k in range(3):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for j in range(4):
        tb = sl.shapes.add_textbox(Inches(1), Inches(1 + j), Inches(6), Inches(0.8))
        tb.text_frame.text = SENT[k * 4 + j]
src = os.path.join(d, "c.pptx")
prs.save(src)
tr = mk_tr()
CALLS.clear()
rep = O.translate_office(src, os.path.join(d, "c_vi.pptx"), tr, dict(OPTS))
txt = [sh.text_frame.text for sl in Presentation(os.path.join(d, "c_vi.pptx")).slides for sh in sl.shapes]
check("O3 pptx 12 khung -> 1 request (ban cu 12)", len(CALLS) <= 1, f"requests={len(CALLS)}")
check("O3 pptx moi khung dich", len(txt) == 12 and all(t.startswith("vi:") for t in txt), repr(txt[:2]))

# ---- Google lam mat so o 1 doan -> CHI doan do giu goc + dem loi, cac doan khac dich
DROP["on"] = "number 7 "
doc = docx.Document()
for s in SENT:
    doc.add_paragraph(s)
src = os.path.join(d, "e.docx")
doc.save(src)
tr = mk_tr()
CALLS.clear()
rep = O.translate_office(src, os.path.join(d, "e_vi.docx"), tr, dict(OPTS))
DROP["on"] = None
out = [p.text for p in docx.Document(os.path.join(d, "e_vi.docx")).paragraphs if p.text.strip()]
check("O4 1 doan Google mat so -> chi doan do giu goc, 29 doan dich", out[6] == SENT[6]
      and sum(o.startswith("vi:") for o in out) == 29, repr(out[6]))
check("O4 doan giu goc duoc dem (khong im lang)", int(rep.get("failed_blocks", 0)) == 1, repr(rep.get("failed_blocks")))
check("O4 request co gioi han (<=6, khong gui lai y het lien tuc)", len(CALLS) <= 6, f"requests={len(CALLS)}")

# ---- Che do chi offline: luot ghi + lay truoc KHONG goi Google
st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
C.apply_translate_mode(st, "offline_only")
tr3 = T.Translator(st, tm=T.TranslationMemory(os.path.join(d, "tm3.db")), browser_client_factory=W)
CALLS.clear()
try:
    O._office_prefetch(os.path.join(d, "a.docx"), ".docx", tr3, dict(OPTS))
except Exception as e:  # noqa: BLE001
    print("prefetch offline raised", e)
check("O5 che do chi offline: lay truoc Office 0 request mang", len(CALLS) == 0, f"requests={len(CALLS)}")

# ---- FIXT-4: o Excel NGAN (tieng Viet, src=auto -> en): langdetect doan bua tung o -> truoc
# day moi o 1 nhom ngon ngu = 1 request (file that o04: 12 request / 18 doan). Gio: ngon ngu
# CA FILE lam goi y -> 1 lo; goi y cu duoc tra lai sau file.
SHORT_VI = ["Thứ hai", "Khoa Nội", "Trực đêm", "Phòng khám", "Giao ban", "Nghỉ bù", "Hội chẩn", "Thứ ba",
            "Khoa Ngoại", "Trực ngày", "Họp khoa", "Thứ tư", "Phẫu thuật", "Khám bệnh", "Thứ năm",
            "Sinh hoạt chuyên môn", "Thứ sáu", "Kiểm tra hồ sơ", "Thứ bảy", "Chủ nhật"]
wb = openpyxl.Workbook()
ws = wb.active
for i, s_ in enumerate(SHORT_VI, 1):
    ws.cell(row=i, column=1, value=s_)
src = os.path.join(d, "f.xlsx")
wb.save(src)
tr = mk_tr()
tr.src_lang_hint = "zz-old"
CALLS.clear()
SRCS.clear()
rep = O.translate_office(src, os.path.join(d, "f_en.xlsx"), tr, dict(OPTS, src_lang="auto", dst_lang="en"))
ws2 = openpyxl.load_workbook(os.path.join(d, "f_en.xlsx")).active
vals = [ws2.cell(row=i, column=1).value for i in range(1, len(SHORT_VI) + 1)]
check("O6 xlsx 20 o ngan tieng Viet (auto->en) -> 1 request, Google nhan 'vi'", len(CALLS) == 1 and SRCS == ["vi"],
      f"requests={len(CALLS)} src={SRCS}")
check("O6 moi o dich", all(str(v).startswith("vi:") for v in vals), repr(vals[:3]))
check("O6 goi y ngon ngu cu duoc tra lai sau file", tr.src_lang_hint == "zz-old", repr(tr.src_lang_hint))

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
sys.exit(1 if failed else 0)
