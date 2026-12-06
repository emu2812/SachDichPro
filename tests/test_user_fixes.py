"""1.6.8 y 5: nho chu user da sua -> CHI GOI Y (chu van vang, khong tu thay).
GUI that (xvfb), ham that _apply_review / _rv_goto; bo dich gia (dem khoi gui).
Chay: xvfb-run -a python tests/test_user_fixes.py ; SD_SRC=<src cu> ... phai FAIL."""
import json
import os
import sys
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

DLG = []
ASK = {"v": True}
for _nm in ("showinfo", "showwarning", "showerror"):
    setattr(_mb, _nm, lambda *a, _n=_nm, **k: DLG.append((_n, a[:2])) or None)
    setattr(G.messagebox, _nm, getattr(_mb, _nm))
_mb.askyesno = lambda *a, **k: ASK["v"]
G.messagebox.askyesno = _mb.askyesno


class FakeTr:
    def __init__(self):
        self.sent = []
        self.last_failed_paragraphs = 0
        self.offline3_count = 0
        self.last_failure = None

    def translate_text(self, text, src, dst, glossary=None, specialty=None, **k):
        self.sent.append(text)
        return "T<" + text + ">"

    def __getattr__(self, name):
        raise AttributeError(name)


def pump(a, cond, t):
    end = time.time() + t
    while time.time() < end:
        a.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


try:
    from app import user_fixes as U
except ImportError:
    U = None
check("Y5-0 co module user_fixes", U is not None)

# ---- ham thuan
if U:
    p = U.pairs_from_edit("Liều 5 mg/kg tiêm bắp, phổi bình thường.", "Liều 5 mg/kg tiêm bắp, phối bình thường.",
                          ["phổi"])
    check("Y5-1 1 tu vang -> 1 tu: ghi cap", p == [("phổi", "phối")], p)
    p = U.pairs_from_edit("a b c d", "a X c d", ["c"])
    check("Y5-2 tu KHONG vang bi sua -> khong ghi", p == [], p)
    p = U.pairs_from_edit("a b c d", "a X Y Z c d", ["b"])
    check("Y5-3 1 tu -> nhieu tu -> khong ghi (khong doan)", p == [], p)
    p = U.pairs_from_edit("(Tcell).", "(T-cell).", ["Tcell"])
    check("Y5-4 bo dau ngoac/cham o bien", p == [("Tcell", "T-cell")], p)

with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
a = G.App()
try:
    a.update()
    check("Y5-5 mac dinh remember_fixes=True", a.settings.get("remember_fixes") is True)
    orig = "Khối một có chữ vlêm.\n\nKhối hai bình thường."
    a.pages = [{"page_no": 0, "orig": orig, "trans": "B1.\n\nB2.", "warnings": [], "source": "a.pdf", "file": "a.pdf",
                "low_words": ["vlêm"], "ocr_conf": 80.0},
               {"page_no": 1, "orig": "Trang sau lại có vlêm ở đây.", "trans": "X.", "warnings": [], "source": "a.pdf",
                "file": "a.pdf", "low_words": ["vlêm"], "ocr_conf": 80.0}]
    fake = FakeTr()
    a.translator = fake
    a.nb.select(a.tab_review)
    a.review_page["values"] = ["Trang 1", "Trang 2"]
    a.review_page.set("Trang 1")
    a._load_review_page()
    a.update()
    a.review_text.delete("1.0", "end")
    a.review_text.insert("1.0", orig.replace("vlêm", "viêm"))
    a._apply_review()
    pump(a, lambda: bool(fake.sent), 20)
    pump(a, lambda: False, 0.5)
    fp = os.path.join(C.BASE_DIR, "user_fixes.json")
    d = json.load(open(fp, encoding="utf-8")) if os.path.exists(fp) else {}
    check("Y5-6 Ap dung -> nho vlêm->viêm", d.get("pairs", {}).get("vlêm") == {"viêm": 1}, d)
    # trang 2: chu vang van vang, goi y o thanh trang thai, KHONG thay chu
    a.review_page.set("Trang 2")
    a._load_review_page()
    a.update()
    before = a.pages[1]["orig"]
    n_sent = len(fake.sent)
    hit = a._rv_goto(1) if hasattr(a, "_rv_goto") else None
    a.update()
    st = a.status_var.get() if hasattr(a, "status_var") else ""
    check("Y5-7 thanh trang thai co goi y", '"viêm"' in st and "không tự sửa" in st, st)
    check("Y5-8 chu goc KHONG doi", a.pages[1]["orig"] == before and "vlêm" in a.review_text.get("1.0", "end"))
    check("Y5-9 chu van VANG (low_words giu nguyen)", a.pages[1]["low_words"] == ["vlêm"])
    check("Y5-10 khong gui dich gi them", len(fake.sent) == n_sent)
    # tat tinh nang -> khong goi y, khong nho
    a.settings["remember_fixes"] = False
    a._rv_goto(1)
    a.update()
    st2 = a.status_var.get() if hasattr(a, "status_var") else ""
    check("Y5-11 tat -> khong goi y", "viêm" not in st2, st2)
    a.settings["remember_fixes"] = True
    # quen
    DLG.clear()
    a._forget_fixes()
    check("Y5-12 Quen -> xoa tep", not os.path.exists(fp) and U.suggest("vlêm", a.settings) is None)
    for k in ("menu_forget_fixes", "forget_fixes_ask", "forget_fixes_done", "forget_fixes_fail", "rv_fix_hint"):
        check(f"Y5-13 {k} vi/en/fr", all(k in I.STRINGS[lg] for lg in ("vi", "en", "fr")))
finally:
    try:
        a.destroy()
    except Exception:  # noqa: BLE001
        pass
ok = sum(1 for _, v in R if v)
print(json.dumps({"pass": ok, "fail": len(R) - ok, "failed": [n for n, v in R if not v]}, ensure_ascii=False))
sys.exit(0 if ok == len(R) else 1)
