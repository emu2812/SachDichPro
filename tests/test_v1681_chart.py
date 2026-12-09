"""v1.6.8.1: nhan danh muc ("Week 1") va ten chuoi ("Survival rate") cua BIEU DO truoc day giu tieng goc
IM LANG (PowerPoint/Word/Excel). Gio: dich tai cho trong c:strCache; khong dich duoc -> giu goc + Can soat;
khung file (so lieu, kieu, cau truc) giu nguyen (do-no-harm khong tra file ve goc).
  K1 pptx: nhan + ten chuoi dich, so lieu 0.61/0.72/0.8 giu nguyen, tieu de khong bi dich chong ("EN EN")
  K2 pptx: bang du lieu nhung (Sua du lieu) dong bo theo nhan (1.6.8.2 B2; truoc: ghi chu Can soat)
  K3 pptx: file khong bi tra ve goc (do-no-harm), skeleton diff = []
  K4 xlsx (bieu do tham chieu o): bo nho dem nhan dich, o duoc dich
  K5 pptx: nhan khong dich duoc (dich loi) -> giu goc + Can soat liet ke nhan
  K6 file THAT cua user (real.pptx, neu co): "Week 1/2/3" + "Survival rate" duoc dich
Chay: python tests/test_v1681_chart.py   (SD_SRC=<cay cu> -> FAIL)
"""
import os
import re
import sys
import tempfile
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)

from app import office  # noqa: E402

FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + ((f"  [{info}]") if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class FakeTr:
    def __init__(self, fail=()):
        self.fail = set(fail)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        if text.strip() in self.fail:
            raise RuntimeError("google loi")
        return "VI " + text.strip()


def _opts():
    return {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}


def chart_vs(path):
    with zipfile.ZipFile(path) as z:
        out = []
        for n in z.namelist():
            if re.match(r"^(ppt|word|xl)/charts/chart[^/]*\.xml$", n):
                out += re.findall(r"<(?:c:)?v>([^<]*)</(?:c:)?v>", z.read(n).decode("utf-8"))
        return out


def mk_pptx(p):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Results of the trial"
    cd = CategoryChartData()
    cd.categories = ["Week 1", "Week 2", "Week 3"]
    cd.add_series("Survival rate", (0.61, 0.72, 0.8))
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1.5), Inches(6), Inches(4), cd)
    gf.chart.has_title = True
    gf.chart.chart_title.text_frame.text = "Survival by week"
    prs.save(p)


D = tempfile.mkdtemp()
src, dst = os.path.join(D, "c.pptx"), os.path.join(D, "c-vi.pptx")
mk_pptx(src)
rep = office.translate_office(src, dst, FakeTr(), _opts()) or {}
v = chart_vs(dst)
check("K1a nhan danh muc dich", all(f"VI Week {i}" in v for i in (1, 2, 3)), v)
check("K1b ten chuoi dich", "VI Survival rate" in v, v)
check("K1c so lieu giu nguyen", all(x in v for x in ("0.61", "0.72", "0.8")), v)
with zipfile.ZipFile(dst) as z:
    cx = z.read([n for n in z.namelist() if n.startswith("ppt/charts/chart")][0]).decode("utf-8")
check("K1d tieu de bieu do dich 1 lan (khong 'VI VI')", "VI Survival by week" in cx and "VI VI" not in cx, re.findall(r"<a:t>([^<]*)</a:t>", cx))
ws = [str(w) for w in rep.get("warnings") or ()]
# 1.6.8.2 B2: bang du lieu nhung dong bo theo nhan -> ghi chu "van tieng goc" khong con (truoc: K2 doi co ghi chu)
check("K2 bang du lieu nhung (Sua du lieu) da dong bo theo nhan, khong con ghi chu 'van tieng goc'",
      not any("Sửa dữ liệu" in w for w in ws) and rep.get("chart_embed_cells") == 4 and not rep.get("chart_embed_missed"),
      (ws, rep.get("chart_embed_cells"), rep.get("chart_embed_missed")))
try:
    sk = office._office_skeleton_diff(src, dst)
except Exception as e:  # noqa: BLE001
    sk = repr(e)
check("K3a skeleton diff = [] (khung file giu nguyen)", sk == [], sk)
check("K3b file khong bi tra ve goc", "VI Week 1" in v and not any("giữ nguyên file gốc" in w.lower() for w in ws), ws[:3])

# K4 xlsx
import openpyxl  # noqa: E402
from openpyxl.chart import BarChart, Reference  # noqa: E402

xs, xd = os.path.join(D, "x.xlsx"), os.path.join(D, "x-vi.xlsx")
wb = openpyxl.Workbook()
w = wb.active
for r in (("Week", "Survival rate"), ("Week 1", 0.61), ("Week 2", 0.72), ("Week 3", 0.8)):
    w.append(r)
ch = BarChart()
ch.add_data(Reference(w, min_col=2, min_row=1, max_row=4), titles_from_data=True)
ch.set_categories(Reference(w, min_col=1, min_row=2, max_row=4))
w.add_chart(ch, "D2")
wb.save(xs)
# openpyxl khong ghi bo nho dem -> them bo nho dem nhu Excel ghi (de kiem duong dich nhan)
import shutil  # noqa: E402

tmpx = xs + ".t"
with zipfile.ZipFile(xs) as zi, zipfile.ZipFile(tmpx, "w") as zo:
    for it in zi.infolist():
        b = zi.read(it.filename)
        if it.filename.startswith("xl/charts/chart"):
            t = b.decode("utf-8")
            cache = ('<strCache><ptCount val="3"/><pt idx="0"><v>Week 1</v></pt><pt idx="1"><v>Week 2'
                     '</v></pt><pt idx="2"><v>Week 3</v></pt></strCache>')
            t2 = re.sub(r"<cat><numRef>(<f>[^<]*</f>)</numRef></cat>", r"<cat><strRef>\1" + cache + "</strRef></cat>", t, count=1)
            assert t2 != t, "khong chen duoc bo nho dem"
            b = t2.encode("utf-8")
        zo.writestr(it, b)
shutil.move(tmpx, xs)
office.translate_office(xs, xd, FakeTr(), _opts())
vx = chart_vs(xd)
w2 = openpyxl.load_workbook(xd).active
check("K4a xlsx bo nho dem nhan dich", "VI Week 1" in vx, vx)
check("K4b xlsx o nhan dich", str(w2["A2"].value).startswith("VI "), w2["A2"].value)

# K5 nhan dich loi
d5 = os.path.join(D, "c5-vi.pptx")
rep5 = office.translate_office(src, d5, FakeTr(fail={"Week 2"}), _opts()) or {}
v5 = chart_vs(d5)
ws5 = [str(w) for w in rep5.get("warnings") or ()]
check("K5a nhan loi giu goc", "Week 2" in v5 and "VI Week 1" in v5, v5)
check("K5b Can soat liet ke nhan giu goc", any("Week 2" in w and "giữ nguyên" in w for w in ws5), ws5)

# K6 file that
REAL = os.environ.get("REAL_PPTX") or os.path.expanduser("~/workspace/SachDichPro-168/live1/rp/e1/real.pptx")
if os.path.exists(REAL):
    d6 = os.path.join(D, "real-vi.pptx")
    office.translate_office(REAL, d6, FakeTr(), _opts())
    v6 = chart_vs(d6)
    check("K6 file that: Week 1/2/3 + Survival rate dich", all(f"VI Week {i}" in v6 for i in (1, 2, 3)) and "VI Survival rate" in v6, v6)
else:
    print("SKIP K6 (khong co real.pptx):", REAL)
# K7/K8 file that Word / Excel (bieu do co nhan chu)
_RD = os.path.dirname(REAL)
for nm, want in (("real.docx", ("VI Monday", "VI Heart rate")), ("real.xlsx", ("VI Dose (mg)",))):
    fp = os.path.join(_RD, nm)
    if not os.path.exists(fp):
        print("SKIP", nm)
        continue
    d7 = os.path.join(D, nm.replace(".", "-vi."))
    r7 = office.translate_office(fp, d7, FakeTr(), _opts()) or {}
    v7 = chart_vs(d7)
    check(f"K7 {nm}: nhan bieu do dich, so giu", all(w in v7 for w in want) and not any(x.startswith("VI ") and x[3:].replace(".", "").isdigit() for x in v7), v7)
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
