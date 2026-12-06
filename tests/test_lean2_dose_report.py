"""1.6.8 lean 2 "Báo cáo sau dịch": app.dose_report THẬT + báo cáo GUI thật (xvfb).
Chạy: xvfb-run -a python tests/test_lean2_dose_report.py ; SD_SRC=<1.6.7> ... phải FAIL."""
import json
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


try:
    from app import dose_report as D
except ImportError as e:
    D = None
    check("L2-0 co module dose_report", False, e)

pages = [
    {"page_no": 0, "orig": "Give amoxicillin 500 mg every 8 h; children 25-50 mg/kg/day. Vitamin B12 1 mg. "
     "Heparin 5000 units. Dose 2.5 mL.",
     "trans": "Cho amoxicillin 500 mg mỗi 8 giờ; trẻ em 25-50 mg/kg/ngày. Vitamin B12 1 mcg. "
     "Heparin 5000 đơn vị. Liều 25 mL."},
    {"page_no": 1, "orig": "Infuse 1,000 mL over 2 h; 0.5 g IV. Insulin 10 IU.",
     "trans": "Truyền 1.000 mL trong 2 giờ; 0,5 g tiêm tĩnh mạch. Insulin 10 U."},
    {"page_no": 2, "orig": "Methotrexate 7.5 mg weekly.", "trans": "Methotrexate 75 mg mỗi tuần."},
    {"page_no": 3, "orig": "No doses here, page 12, 2 cells.", "trans": "Không có liều, trang 12, 2 tế bào."},
    {"page_no": 4, "orig": "", "trans": ""},
]
if D:
    rep = D.check(pages, "en", "vi")
    conf = {(c["page"], c["src"], c["dst"]) for c in rep["confusable"]}
    miss = {(m["page"], m["src"]) for m in rep["mismatch"]}
    check("L2-1 mg -> mcg = NGUY HIEM (don vi de nham)", (1, "1 mg", "1 mcg") in conf, rep["confusable"])
    check("L2-2 IU -> U = don vi de nham", (2, "10 IU", "10 U") in conf, rep["confusable"])
    check("L2-3 2.5 mL -> 25 mL = lech (khong phai cung gia tri)", (1, "2.5 mL") in miss, rep["mismatch"])
    check("L2-4 7.5 mg -> 75 mg = lech (sai 10 lan)", (3, "7.5 mg") in miss, rep["mismatch"])
    check("L2-5 dau thap phan theo ngon ngu: 1,000 mL = 1.000 mL; 0.5 g = 0,5 g -> khong bao",
          not any(m["src"] in ("1,000 mL", "0.5 g") for m in rep["mismatch"]), rep["mismatch"])
    check("L2-6 mg/kg/day = mg/kg/ngay; units = don vi -> khong bao",
          not any(m["src"] in ("25-50 mg/kg/day", "5000 units") for m in rep["mismatch"]), rep["mismatch"])
    check("L2-7 so khong co don vi (trang 12, 2 te bao) khong tinh", not any(r["label"] in ("12", "2") for r in rep["doses"]))
    check("L2-8 trang trong khong tinh", rep["n_pages"] == 4, rep["n_pages"])
    check("L2-9 khong doi du lieu trang", pages[0]["trans"].endswith("Liều 25 mL."))
    ok = D.check([{"page_no": 0, "orig": "5 mg", "trans": "5 mg"}])
    check("L2-10 khong lech -> van co bang lieu, 0 lech", ok["doses"] and not ok["mismatch"] and not ok["confusable"])
    check("L2-11 khong co lieu nao -> format tra None", D.format_lines(D.check([pages[3]]), lambda k, **kw: k) == (None, []))
    check("L2-12 so tieng Anh 'one' khong lam vo", D.check([{"page_no": 0, "orig": "x", "trans": "y"}])["doses"] == [])

# ---- GUI: bao cao chat luong that
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

_mb.showinfo = lambda *a, **k: None
for lang, head, danger in (("vi", "Liều / đơn vị:", "NGUY HIỂM trang 1"), ("en", "Doses / units:", "DANGER page 1"),
                           ("fr", "Doses / unités :", "DANGER page 1")):
    with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump({"ui_lang": lang, "translate_mode": "online_only"}, f)
    app = G.App()
    try:
        app.update()
        app.pages = [dict(p, ocr_conf=None, warnings=[], source="a.pdf", file="a.pdf") for p in pages]
        shown = []
        _orig_win = app._user_report_text
        app._user_report_text = lambda t: (shown.append(t), _orig_win(t))[1]
        app._show_report(silent=True)
        txt = shown[-1] if shown else ""
        check(f"G1-{lang} bao cao co dong tom tat lieu", head in txt, txt[:300])
        check(f"G2-{lang} chi tiet: dong nguy hiem mg->mcg truoc", danger in txt and ('"1 mg"' in txt or "« 1 mg »" in txt),
              txt[-900:])
        if lang == "vi":
            check("G3 trang du lieu khong bi sua", app.pages[0]["trans"] == pages[0]["trans"])
            if D:
                _c = D.check
                D.check = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
                shown.clear()
                app._show_report(silent=True)
                D.check = _c
                check("G4 loi trong kiem lieu -> bao cao chinh van hien", shown and "Liều / đơn vị" not in shown[-1])
    finally:
        app.destroy()
ks = [k for k in I.STRINGS["vi"] if k.startswith("dose_")]
check("S0 co chuoi dose_", len(ks) == 8, ks)
for lg in ("en", "fr"):
    check(f"S {lg} du {len(ks)} chuoi", ks and all(I.STRINGS[lg].get(k) for k in ks))
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
