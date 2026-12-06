"""1.6.8 Khay hệ thống: app.tray THẬT + GUI thật (xvfb) với pystray GIẢ (VM không có khay
Windows). Trên PC: kiểm biểu tượng thật (chờ đo trên PC)."""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import tray as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


class FakeItem:
    def __init__(self, text, action, default=False):
        self.text, self.action, self.default = text, action, default


class FakeMenu:
    def __init__(self, *items):
        self.items = items


class FakeIcon:
    last = None

    def __init__(self, name, image, title, menu):
        self.name, self.image, self.title, self.menu = name, image, title, menu
        self.stopped = threading.Event()
        self.run_thread = None
        FakeIcon.last = self

    def run(self):
        self.run_thread = threading.current_thread()
        self.stopped.wait()

    def stop(self):
        self.stopped.set()

    def click(self, text):  # goi tu LUONG KHAC nhu pystray that
        it = [i for i in self.menu.items if i.text == text][0]
        th = threading.Thread(target=it.action, args=(self, it))
        th.start()
        th.join()


class FakeBackend:
    Menu = FakeMenu
    MenuItem = FakeItem
    Icon = FakeIcon


check("A1 khong phai Windows -> backend None (tinh nang tu tat)", os.name == "nt" or T._default_backend() is None)
check("A2 mac dinh: tray_icon True, tray_minimize False", C.DEFAULT_SETTINGS["tray_icon"] is True and C.DEFAULT_SETTINGS["tray_minimize"] is False)
img = T.make_image()
check("A3 bieu tuong tu ve 64x64", img.size == (64, 64))
calls = []
tr = T.Tray({"show": "S", "quit": "Q"}, lambda: calls.append(("show", threading.current_thread().name)),
            lambda: calls.append(("quit", threading.current_thread().name)), backend=FakeBackend)
check("A4 start chay luong rieng", tr.start() and tr.thread.is_alive())
FakeIcon.last.click("S")
check("A5 bam menu -> CHUA goi ngay (chi vao hang doi)", calls == [])
tr.pump()
check("A6 pump o luong chinh -> goi on_show tren MainThread", calls == [("show", "MainThread")], calls)
tr.set_title("x" * 300)
check("A7 tieu de cat <=120 ky tu", len(FakeIcon.last.title) == 120)
tr.stop()
time.sleep(0.1)
check("A8 stop -> luong khay ket thuc", not tr.thread.is_alive())
check("A9 backend None -> start False, khong loi", T.Tray({"show": "S", "quit": "Q"}, None, None, backend=None).start() is False)


class BadBackend(FakeBackend):
    class Icon:
        def __init__(self, *a, **k):
            raise OSError("no tray")


check("A10 loi tao bieu tuong -> False, khong nem", T.Tray({"show": "S", "quit": "Q"}, None, None, backend=BadBackend).start() is False)

# ---- GUI
import tkinter as tk  # noqa: E402

from app import gui as G  # noqa: E402

G.App._TRAY_BACKEND = FakeBackend
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
app = G.App()
try:
    t0 = time.time()
    while time.time() - t0 < 3 and getattr(app, "_tray", None) is None:
        app.update()
        time.sleep(0.05)
    check("G1 mo app -> co bieu tuong khay", app._tray is not None and app._tray.running)
    ico = FakeIcon.last
    check("G2 menu dung chu vi", [i.text for i in ico.menu.items] == [app.t("tray_show"), app.t("tray_quit")])
    app.title("SachDich Pro — 42%")
    t0 = time.time()
    while time.time() - t0 < 4 and "42%" not in (ico.title or ""):
        app.update()
        time.sleep(0.05)
    check("G3 chu re chuot theo tieu de (tien do)", "42%" in ico.title, ico.title)
    # Xvfb khong co trinh quan ly cua so -> iconify khong doi trang thai; gia lap su kien
    # <Unmap> khi cua so dang "iconic" (dung duong _tray_on_unmap that).
    class _Ev:
        widget = app
    _st = G.App.state
    app.state = lambda *a: "iconic" if not a else _st(app, *a)
    app._tray_on_unmap(_Ev())
    del app.state
    check("G4 tray_minimize TAT -> thu nho binh thuong (khong an)", app.state() != "withdrawn", app.state())
    app.settings["tray_minimize"] = True
    app.state = lambda *a: "iconic" if not a else _st(app, *a)
    app._tray_on_unmap(_Ev())
    del app.state
    app.update()
    check("G5 tray_minimize BAT -> an xuong khay", app.state() == "withdrawn", app.state())
    class _Ev2:
        widget = None
    app.deiconify(); app.update()
    app.state = lambda *a: "iconic" if not a else _st(app, *a)
    app._tray_on_unmap(_Ev2())
    del app.state
    check("G5b su kien Unmap cua widget con -> khong an", app.state() != "withdrawn")
    app.withdraw(); app.update()
    ico.click(app.t("tray_show"))
    t0 = time.time()
    while time.time() - t0 < 3 and app.state() != "normal":
        app.update()
        time.sleep(0.05)
    check("G6 bam 'Hien cua so' -> hien lai", app.state() == "normal", app.state())
    closed = []
    app._on_close = lambda: closed.append(1)
    ico.click(app.t("tray_quit"))
    t0 = time.time()
    while time.time() - t0 < 3 and not closed:
        app.update()
        time.sleep(0.05)
    check("G7 'Thoat' -> di qua _on_close (dang dich thi hoi lai)", closed == [1])
    # tat trong cai dat -> go
    app.tray_icon_var.set(False)
    app._save_settings_attention()
    check("G8 bo chon -> go bieu tuong", app._tray is None and ico.stopped.is_set())
    app.tray_icon_var.set(True)
    app._save_settings_attention()
    check("G9 chon lai -> co lai", app._tray is not None)
    ico2 = FakeIcon.last
    from app import i18n as I

    ks = ("chk_tray_icon", "chk_tray_minimize", "hint_tray_unsupported", "tray_show", "tray_quit")
    for lg in ("vi", "en", "fr"):
        check(f"S {lg} du chuoi", all(I.STRINGS[lg].get(k) for k in ks))
finally:
    del app._on_close
    app.destroy()
check("G10 dong app -> go bieu tuong (khong de luong song)", ico2.stopped.is_set())
# control: pump bi bo -> lenh menu khong bao gio chay (test A6 bat duoc)
calls2 = []
tr = T.Tray({"show": "S", "quit": "Q"}, lambda: calls2.append(1), lambda: None, backend=FakeBackend)
tr.start()
FakeIcon.last.click("S")
check("C1 control: khong pump -> khong goi (Tk khong bi goi tu luong khac)", calls2 == [])
tr.stop()
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
