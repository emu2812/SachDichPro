"""SAVE / G9 (v1.6.7): hoan tac / lam lai trong 3 o sua chu.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_undo_edit.py
        -> "PASSED n/m". Khong can mang.

App THAT; phim that qua event_generate (Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z /
Ctrl+Z khi bat Caps Lock) tren orig_text, trans_text, review_text:
  - go 2 lan (2 nhom) -> Ctrl+Z bo DUNG 1 nhom (khong hoan tac 2 lan do binding
    lop Text chay chong), Ctrl+Z lan 2 ve chu ban dau, Ctrl+Z them -> khong loi,
    khong xoa chu trang;
  - Ctrl+Y va Ctrl+Shift+Z lam lai; Caps Lock + Ctrl+Z van la hoan tac;
  - chuyen trang (Ban goc/Ban dich: _show_page_preview; Soat OCR:
    _load_review_page) -> Ctrl+Z KHONG doi gi (khong quay sang chu trang truoc).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # goc repo (khong gan cung duong dan may)

import json  # noqa: E402
import socket  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, _f)

from app import gui as G  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


for _p in (patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)):
    _p.start()

app = G.App()
app.update()


def pump(sec=0.15):
    end = time.time() + sec
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def txt(w):
    return w.get("1.0", "end-1c")


def key(w, seq, state=None):
    w.focus_force()
    pump(0.05)
    if state is None:
        w.event_generate(seq)
    else:
        w.event_generate(seq, state=state)
    pump(0.05)


def type_chars(w, s):
    """Go phim THAT (KeyPress) - binding lop Text chen chu + tu tach nhom hoan tac."""
    w.focus_force()
    pump(0.05)
    w.mark_set("insert", "end-1c")
    for ch in s:
        ks = {" ": "space"}.get(ch, ch)
        w.event_generate("<KeyPress>", keysym=ks)
    pump(0.05)


CTRL, SHIFT, LOCK = 0x4, 0x1, 0x2

app.pages = [
    {"orig": "Trang mot ban goc.", "trans": "Trang một bản dịch.", "source": "x.pdf", "page_in_file": 0},
    {"orig": "Trang hai ban goc.", "trans": "Trang hai bản dịch.", "source": "x.pdf", "page_in_file": 1},
]


def run_widget(label, w, load0, load1, base0, base1):
    load0()
    pump()
    check(f"{label}: undo bat (undo=True)", bool(int(str(w.cget("undo")) in ("1", "True") or w.cget("undo"))))
    b = txt(w)
    check(f"{label}: nap trang 1", b == base0, repr(b))
    w.edit_separator()
    type_chars(w, "xy")
    w.edit_separator()  # nhu Tk tu tach nhom khi user doi vi tri / ngung go
    w.insert("end-1c", " THEM")
    w.edit_separator()
    after2 = txt(w)
    check(f"{label}: go 2 nhom", after2 == base0 + "xy THEM", repr(after2))
    key(w, "<Control-z>")
    check(f"{label}: Ctrl+Z bo DUNG 1 nhom (khong chay chong 2 lan)", txt(w) == base0 + "xy", repr(txt(w)))
    key(w, "<Control-z>")
    check(f"{label}: Ctrl+Z lan 2 -> ve chu ban dau", txt(w) == base0, repr(txt(w)))
    key(w, "<Control-z>")
    key(w, "<Control-z>")
    check(f"{label}: Ctrl+Z khi het lich su -> khong loi, khong xoa chu trang", txt(w) == base0, repr(txt(w)))
    key(w, "<Control-y>")
    check(f"{label}: Ctrl+Y lam lai 1 nhom", txt(w) == base0 + "xy", repr(txt(w)))
    key(w, "<Control-Z>", state=CTRL | SHIFT)
    check(f"{label}: Ctrl+Shift+Z lam lai", txt(w) == base0 + "xy THEM", repr(txt(w)))
    key(w, "<Control-Z>", state=CTRL | LOCK)
    check(f"{label}: Caps Lock + Ctrl+Z van la hoan tac", txt(w) == base0 + "xy", repr(txt(w)))
    key(w, "<Control-Y>", state=CTRL | LOCK)
    check(f"{label}: Caps Lock + Ctrl+Y lam lai", txt(w) == base0 + "xy THEM", repr(txt(w)))
    load1()
    pump()
    check(f"{label}: chuyen trang -> nap trang 2", txt(w) == base1, repr(txt(w)))
    key(w, "<Control-z>")
    check(f"{label}: sau chuyen trang Ctrl+Z KHONG doi gi (khong quay ve trang 1)", txt(w) == base1, repr(txt(w)))
    key(w, "<Control-y>")
    check(f"{label}: sau chuyen trang Ctrl+Y khong doi gi", txt(w) == base1, repr(txt(w)))
    type_chars(w, "z")
    key(w, "<Control-z>")
    check(f"{label}: sua tren trang 2 roi Ctrl+Z -> ve dung chu trang 2", txt(w) == base1, repr(txt(w)))


for _lbl, _w, _b0, _b1 in (("Ban goc", app.orig_text, "Trang mot ban goc.", "Trang hai ban goc."),
                           ("Ban dich", app.trans_text, "Trang một bản dịch.", "Trang hai bản dịch.")):
    app.nb.select(0)
    pump()
    run_widget(_lbl, _w, lambda: app._show_page_preview(0), lambda: app._show_page_preview(1), _b0, _b1)


def _rv(n):
    def f():
        app.review_page.set(f"Trang {n}")
        app._load_review_page()
    return f


app.nb.select(1)
pump(0.3)
run_widget("Soat OCR", app.review_text, _rv(1), _rv(2), "Trang mot ban goc.", "Trang hai ban goc.")

app.destroy()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
