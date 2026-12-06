"""1.6.8 Kiểm thuật ngữ thống nhất: app.term_consistency THẬT + báo cáo GUI thật (xvfb)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import term_consistency as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


pages = [
    {"page_no": 0, "orig": "The liver and IL-2 regulate CD4 cells.", "trans": "Gan và IL-2 điều hoà tế bào CD4."},
    {"page_no": 1, "orig": "The liver makes bile. IL-2 is a cytokine.", "trans": "Lá gan tạo mật. IL2 là một cytokine."},
    {"page_no": 2, "orig": "Liver enzymes; antigen presentation by CD4.", "trans": "Men gan; trình diện kháng nguyên bởi CD4."},
    {"page_no": 3, "orig": "The small intestine absorbs.", "trans": "Ruột non hấp thu."},
    {"page_no": 4, "orig": "Antigen binds.", "trans": "Chất kháng nguyên gắn."},
    {"page_no": 5, "orig": "", "trans": ""},
]
rep = T.check(pages, user_glossary={"antigen": "kháng nguyên", "cytokine": "cytokin"}, medical=True)
terms = {d["term"]: d for d in rep["terms"]}
syms = {d["sym"]: d for d in rep["symbols"]}
check("K1 bang cua nguoi dung: bao MOI trang thieu ('cytokine'->'cytokin' trang 2)",
      "cytokine" in terms and terms["cytokine"]["miss_pages"] == [2] and terms["cytokine"]["kind"] == "user", terms.get("cytokine"))
check("K2 bang nguoi dung dung het -> khong bao ('antigen')", "antigen" not in terms, terms.get("antigen"))
check("K3 ky hieu: IL-2 giu o trang 1, mat o trang 2 -> bao", "IL-2" in syms and syms["IL-2"]["lost_pages"] == [2]
      and syms["IL-2"]["kept_pages"] == [1], syms)
check("K4 CD4 giu het -> khong bao", "CD4" not in syms)
check("K5 tu dien y khoa 'liver'->'gan': dung moi trang -> khong bao", "liver" not in terms, terms.get("liver"))
check("K6 'small intestine' khong bi tinh nham thanh 'intestine'", "intestine" not in terms)
check("K7 trang trong khong tinh", rep["pages"] == 5)
rep_ok = T.check([{"page_no": 0, "orig": "IL-2", "trans": "IL-2"}, {"page_no": 1, "orig": "IL-2", "trans": "IL-2"}])
check("K8 sach thong nhat -> 0 muc, format tra None", not rep_ok["terms"] and not rep_ok["symbols"]
      and T.format_lines(rep_ok, lambda k, **kw: k) == (None, []))
p2 = [{"page_no": 0, "orig": "heart rate", "trans": "nhịp tim"}, {"page_no": 1, "orig": "heart rate", "trans": "nhịp đập"}]
r2 = T.check(p2, medical=True)
check("K9 tu dien y khoa: 1 trang dung + 1 trang khac -> bao (khong thong nhat)",
      any(d["term"] == "heart rate" and d["miss_pages"] == [2] for d in r2["terms"]), r2["terms"])
r3 = T.check([{"page_no": 0, "orig": "heart rate", "trans": "nhịp đập"}], medical=True)
check("K10 tu dien y khoa: CHUA trang nao dung -> khong bao tran", not r3["terms"], r3["terms"])
r4 = T.check(p2, medical=True, src_lang="fr")
check("K11 tu dien y khoa chi ap Anh->Viet", not r4["terms"])
check("K12 khong doi du lieu trang", pages[1]["trans"] == "Lá gan tạo mật. IL2 là một cytokine.")
check("K13 'B-cell' (chu thuong) khong coi la ky hieu", "B-cell" not in T._symbols("B-cell and T-cell"))

# ---- GUI: bao cao chat luong
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

_mb.showinfo = lambda *a, **k: None
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "glossary": {"cytokine": "cytokin"}}, f)
app = G.App()
try:
    app.update()
    app.pages = [dict(p, ocr_conf=None, warnings=[], source="a.pdf", file="a.pdf") for p in pages[:5]]
    shown = []
    _orig_win = app._user_report_text
    app._user_report_text = lambda t: (shown.append(t), _orig_win(t))[1]
    app._show_report(silent=True)
    txt = shown[-1] if shown else ""
    check("G1 bao cao co dong tom tat thuat ngu", "Thuật ngữ dịch chưa thống nhất" in txt, txt[:300])
    check("G2 chi tiet: cytokine trang 2 + IL-2 trang 2", '"cytokine" → "cytokin"' in txt and 'Ký hiệu "IL-2"' in txt, txt[-600:])
    check("G3 trang du lieu khong bi sua", app.pages[1]["trans"] == pages[1]["trans"])
    _c = T.check
    T.check = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
    shown.clear()
    app._show_report(silent=True)
    T.check = _c
    check("G4 loi trong kiem thuat ngu -> bao cao chinh van hien", shown and "Thuật ngữ" not in shown[-1])
finally:
    app.destroy()
ks = [k for k in I.STRINGS["vi"] if k.startswith("term_")]
for lg in ("en", "fr"):
    check(f"S {lg} du {len(ks)} chuoi", all(I.STRINGS[lg].get(k) for k in ks))
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
