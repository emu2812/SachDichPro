"""1.6.8 lean 3: duyệt chữ vàng bằng bàn phím + dịch lại ĐÚNG 1 khối (Ctrl+R / nút).
GUI thật (xvfb), hàm thật _retranslate_edited / _retranslate_block / _rv_goto; chỉ thay bộ dịch bằng bộ giả ghi
lại từng khối gửi đi (để đếm: CHỈ khối đó được gửi).
Chạy: xvfb-run -a python tests/test_lean3_block_retrans.py ; SD_SRC=<1.6.7> ... phải FAIL."""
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
for _nm in ("showinfo", "showwarning", "askyesno", "showerror"):
    setattr(_mb, _nm, lambda *a, _n=_nm, **k: DLG.append((_n, a[:1])) or False)
    setattr(G.messagebox, _nm, getattr(_mb, _nm))


class FakeTr:
    def __init__(self):
        self.sent = []
        self.last_failed_paragraphs = 0
        self.offline3_count = 0
        self.last_failure = None

    def translate_text(self, text, src, dst, glossary=None, specialty=None, **k):
        self.sent.append(text)
        return "MỚI<" + text + ">"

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


with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
a = G.App()
try:
    a.update()
    orig = "Khối một có chữ chần.\n\nKhối hai có chữ đề.\n\nKhối ba bình thường."
    trans = "Block one A.\n\nBlock two B.\n\nBlock three C."
    a.pages = [{"page_no": 0, "orig": orig, "trans": trans, "warnings": [], "source": "a.pdf", "file": "a.pdf",
                "low_words": ["đề"], "ocr_conf": 80.0}]
    a._refresh_tree() if hasattr(a, "_refresh_tree") else None
    fake = FakeTr()
    a.translator = fake
    a.nb.select(a.tab_review)
    a.review_page["values"] = ["Trang 1"]
    a.review_page.set("Trang 1")
    a._load_review_page()
    a.update()
    has = hasattr(a, "_retranslate_block")
    check("L3-0 co nut / ham dich lai 1 khoi", has and hasattr(a, "btn_rv_block"))
    # ban phim: F3 chon chu vang 'đề' (khoi 2), Ctrl+R dich lai khoi do
    a._rv_goto(1)
    a.update()
    cur = getattr(a, "_rv_cur", None)
    check("L3-1 F3 chon chu vang 'đề'", cur is not None and orig[cur[1]:cur[2]] == "đề", cur)
    done = []
    _put = a.job_queue.put
    a.job_queue.put = lambda item, *x, **k: (done.append(item) if isinstance(item, tuple) and item[0] == "reapply_done"
                                             else None, _put(item, *x, **k))[1]
    a.focus_force()
    a.event_generate("<Control-r>")
    pump(a, lambda: bool(done), 2)
    if has and not done and not getattr(a, "_block_retrans_running", False):
        a._rv_key_block()  # event_generate co the khong toi khi cua so chua co focus duoi xvfb
    ok = pump(a, lambda: bool(done), 20)
    check("L3-2 Ctrl+R chay xong", ok)
    check("L3-3 CHI gui 1 khoi (khoi 2) di dich", fake.sent == ["Khối hai có chữ đề."], fake.sent)
    t2 = a.pages[0]["trans"].split("\n\n")
    check("L3-4 khoi 2 thay bang ban dich moi, khoi 1 + 3 giu NGUYEN",
          t2 == ["Block one A.", "MỚI<Khối hai có chữ đề.>", "Block three C."], t2)
    check("L3-5 chu goc khong doi", a.pages[0]["orig"] == orig)
    # con tro o khoi 3 (khong co chu vang) -> nut dich lai khoi 3
    fake.sent.clear()
    done.clear()
    a._rv_cur = None
    a.review_text.mark_set("insert", "1.0 + %dc" % (orig.index("Khối ba") + 3))
    if has:
        a._retranslate_block()
    pump(a, lambda: bool(done), 20)
    check("L3-6 con tro khoi 3 -> chi khoi 3", fake.sent == ["Khối ba bình thường."], fake.sent)
    # o chu goc co cho sua chua ap dung -> KHONG dich, bao ro
    fake.sent.clear()
    DLG.clear()
    a.review_text.insert("1.0", "X")
    if has:
        a._retranslate_block()
    pump(a, lambda: False, 0.5)
    check("L3-7 co cho sua chua ap dung -> khong gui gi + hop bao", not fake.sent and DLG, (fake.sent, DLG))
    a.review_text.delete("1.0", "1.1")
    # dang co dot dich -> khong chay
    fake.sent.clear()

    class _Alive:
        def is_alive(self):
            return True

    a.job_thread = _Alive()
    if has:
        a._retranslate_block()
    pump(a, lambda: False, 0.5)
    check("L3-8 dang co dot dich -> khong gui gi", not fake.sent, fake.sent)
    a.job_thread = None
finally:
    a.destroy()
ks = ["btn_rv_block", "info_block_unapplied_title", "info_block_unapplied_body", "status_block_none",
      "status_block_retrans", "status_block_busy", "log_block_retrans_done", "log_block_retrans_nomap"]
for lg in ("vi", "en", "fr"):
    check(f"S {lg} du {len(ks)} chuoi", all(I.STRINGS[lg].get(k) for k in ks))
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
