"""PREP-12 (0b Word trang SCAN): anh bang/hinh cat cho Word phai bao tron CHU DA VE (dong dich dai hon khung OCR
tran ra ngoai khung bang) va nhan ngan tho ra mep bang la o bang (khong vua nam trong anh vua la chu Word).
Do that (prep12/c0_*): G2 p1 'F' cua 'FOWLERI' va G2 p5 'di' nam ngoai khung bang -> MAT khoi anh bang Word;
G5 p3 nhan truc 'Tiem lan 4' nua trong anh bang + ca nhan la chu Word -> LAP (C0 +1 / +2 / -4).
Ham THAT: para_record.build_scan_page, word_flow.build_docx / check_docx / pdf_coverage / plan.
Chay: python tests/test_c0_scan_crop.py ; SD_SRC=<cay cu> -> phai FAIL."""
import json
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import para_record as PR  # noqa: E402
from app import word_flow as WF  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


TMP = os.path.join(_isolate.ROOT, "c0crop")
os.makedirs(TMP, exist_ok=True)

# Trang dich gia lap: 1 bang 2x2 (khung OCR o x 50..250), o (0,1) dich DAI tran sang phai toi ~300;
# 1 nhan ngan 'Day 4' nam o mep phai bang (nua trong / nua ngoai); 1 doan than ben duoi.
doc = fitz.open()
pg = doc.new_page(width=420, height=600)
cells = [((50, 100, 140, 112), "Drug", "GURD"), ((150, 100, 250, 112), "Dose interval", "ESOD LAVRETNI DEXIF YLIAD"),
         ((50, 120, 140, 132), "Amoxicillin", "NILLICIXOMA"), ((150, 120, 250, 132), "8 hours", "8 SRUOH")]
for bb, _s, tr in cells:
    pg.insert_text((bb[0], bb[3] - 2), tr, fontsize=9)
lab_bb = (230, 122, 275, 134)
pg.insert_text((lab_bb[0], lab_bb[3] - 2), "YAD 4", fontsize=8)
body_bb = (50, 200, 370, 212)
pg.insert_text((body_bb[0], body_bb[3] - 2), "EHT GURD SI NEVIG YREVE THGIE SRUOH", fontsize=9)
pdf = os.path.join(TMP, "scan_like.pdf")
doc.save(pdf)
doc.close()
doc = fitz.open(pdf)
pg = doc[0]
plan = [{"block": {"bbox": list(bb)}, "src": [s], "lines": [list(bb)], "kind": "cell"} for bb, s, _t in cells]
plan.append({"block": {"bbox": list(lab_bb)}, "src": ["Day 4"], "lines": [list(lab_bb)], "kind": "line"})
plan.append({"block": {"bbox": list(body_bb)}, "src": ["The drug is given every eight hours"],
             "lines": [list(body_bb)], "kind": "prose"})
rep = {"_ws_on": True, "_flag_marks": {0: []}}
recs = PR.build_scan_page(rep, 0, pg, plan, None)
meta = dict(rep["word_struct"][1])
meta["records"] = recs
by_src = {r["src_text"]: r for r in recs}
long_cell = by_src["Dose interval"]
x1_drawn = max(w[2] for w in pg.get_text("words") if w[4] in ("DEXIF", "YLIAD"))
tab = [o for o in meta["objects"] if o["kind"] == "table"]
check("A1 co 1 vat the bang", len(tab) == 1, meta["objects"])
if tab:
    check("A2 khung bang bao tron chu DA VE tran khung o (chu 'YLIAD' x1=%.1f)" % x1_drawn,
          tab[0]["bbox"][2] >= x1_drawn - 0.5, tab[0]["bbox"])
check("A3 nhan ngan 'Day 4' tho ra mep bang -> la o bang", by_src["Day 4"]["role"] == "table_cell",
      by_src["Day 4"]["role"])
check("A4 doan than dai ben duoi KHONG bi keo vao bang", by_src["The drug is given every eight hours"]["role"] == "body")
check("A5 ban ghi o dich co khung chu da ve", (long_cell.get("_drawn_bbox") or [0, 0, 0, 0])[2] >= x1_drawn - 0.5,
      long_cell.get("_drawn_bbox"))

# Word: bang co o 'kept' khong vang -> anh bang (image_only) -> C0 phai khop (khong mat chu tran, khong lap nhan)
for r in recs:
    if r["src_text"] == "Amoxicillin":
        r["status"], r["trans_text"], r["trans_runs"] = "kept", "Amoxicillin", None
for o in meta["objects"]:
    if o["kind"] == "table":
        o["image_only"] = True
struct = {"version": 1, "pages": {"1": meta}}
sp = os.path.join(TMP, "s.sdstruct.json")
json.dump(struct, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
dx = os.path.join(TMP, "s.docx")
if os.path.exists(dx):
    os.remove(dx)
try:
    WF.build_docx(sp, pdf, dx, {"lang": "vi"})
    cov = WF.pdf_coverage(json.load(open(sp, encoding="utf-8")), pdf, "vi")
    check("B1 C0: moi chu da ve thuoc dung 1 noi (unaccounted = 0)", cov["unaccounted"] == 0, cov)
    res = WF.check_docx(sp, dx, "vi", pdf_path=pdf)
    check("B2 check_docx C0..C9 dat", all(v[0] for v in res.values()), {k: v for k, v in res.items() if not v[0]})
except Exception as e:  # noqa: BLE001
    check("B docx dung duoc", False, f"{type(e).__name__}: {e}")

# Trang chu (khong co _drawn_bbox): hanh vi cu - nhan ben ngoai hinh khong bi nuot
f = [{"bbox": [10, 10, 30, 20], "trans_text": "abc"}]
check("C1 khong _drawn_bbox -> _grow_labels nhu cu (nhan ngoai hinh giu nguyen)",
      WF._grow_labels(f, [100, 100, 200, 200]) == [100, 100, 200, 200])
f2 = [{"bbox": [95, 120, 105, 130], "trans_text": "Lung", "_drawn_bbox": [95, 120, 130, 130]}]
check("C2 nhan co chu da ve tran vao hinh >= 30% -> vung hinh bao tron chu da ve",
      WF._grow_labels(f2, [100, 100, 200, 200])[0] <= 95, WF._grow_labels(f2, [100, 100, 200, 200]))

ok = sum(1 for _n, o in R if o)
print(f"\n{ok}/{len(R)} PASS")
sys.exit(0 if ok == len(R) else 1)
