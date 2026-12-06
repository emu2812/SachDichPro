"""1.6.8 "Khi dịch xong" (ngủ / tắt máy). HÀM THẬT app.after_done + GUI thật (xvfb).
KHÔNG BAO GIỜ gọi lệnh thật: _runner/_suspender/App._AFTER_DONE_RUN thay thế."""
import json
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import after_done as AD  # noqa: E402
from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


# Tripwire: neu test lo goi lenh that -> FAIL ngay
import subprocess  # noqa: E402

_real_run = subprocess.run


def _trip(argv, *a, **k):
    if argv and str(argv[0]).lower().startswith("shutdown"):
        raise AssertionError("LENH THAT shutdown bi goi trong test")
    return _real_run(argv, *a, **k)


subprocess.run = _trip

B = (3, 3, 0, 0)
check("A1 mac dinh 'none' -> khong lam", not AD.should_act("none", B))
check("A2 sleep + cuoi dot that -> lam", AD.should_act("sleep", B))
check("A3 khong phai cuoi dot (batch None) -> khong", not AD.should_act("shutdown", None))
check("A4 nguoi dung bam Dung -> khong", not AD.should_act("shutdown", B, stopped=True))
check("A5 con file cho mat khau -> khong", not AD.should_act("shutdown", B, pw_pending=["a.pdf"]))
check("A6 gia tri la -> none", AD.normalize("format c:") == "none" and not AD.should_act("format c:", B))
check("A7 lenh tat may Windows: shutdown /s /t 0 (KHONG /f)", AD.command_for("shutdown", "nt") == ["shutdown", "/s", "/t", "0"])
check("A8 may khac Windows -> unsupported, khong goi gi", AD.run("shutdown", os_name="posix", _runner=lambda a: 1 / 0) == "unsupported")
got = []
check("A9 run shutdown goi dung lenh", AD.run("shutdown", os_name="nt", _runner=got.append) == "done" and got == [["shutdown", "/s", "/t", "0"]])
check("A10 run sleep goi SetSuspendState", AD.run("sleep", os_name="nt", _suspender=lambda: True) == "done")
check("A11 loi -> 'error:...', khong nem", AD.run("shutdown", os_name="nt", _runner=lambda a: (_ for _ in ()).throw(OSError())) == "error:OSError")
check("A12 khong co khoa settings (chi phien nay)", not any("after_done" in k for k in C.DEFAULT_SETTINGS))

# ---- GUI
import tkinter as tk  # noqa: E402
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

_mb.showinfo = lambda *a, **k: None
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
app = G.App()
calls = []
G.App._AFTER_DONE_RUN = staticmethod(lambda a: (calls.append(a), "done")[1])
try:
    app.update()
    check("G1 mo app -> 'Khong lam gi'", app._after_done_var.get() == "none")
    menu = app.nametowidget(app.cget("menu"))
    found = False
    for i in range(menu.index("end") + 1):
        try:
            sub = app.nametowidget(menu.entrycget(i, "menu"))
        except Exception:  # noqa: BLE001
            continue
        for j in range(sub.index("end") + 1):
            if sub.type(j) == "cascade" and sub.entrycget(j, "label") == app.t("menu_after_done"):
                found = True
    check("G2 menu Tep co 'Khi dich xong'", found)
    # cuoi dot that, mac dinh none -> khong dem
    app._after_done_state = None
    app._after_done_check(B, [])
    check("G3 none -> khong dem nguoc", app._after_done_state is None)
    app._after_done_var.set("shutdown")
    app.job_stop.set()
    app._after_done_check(B, [])
    check("G4 da bam Dung -> khong dem", app._after_done_state is None)
    app.job_stop.clear()
    app._after_done_check(B, ["x.pdf"])
    check("G5 cho mat khau -> khong dem", app._after_done_state is None)
    # dem nguoc 2 giay roi Huy
    st = app._after_done_countdown("shutdown", seconds=2)
    app.update()
    st["top"].children  # noqa: B018
    btn = [w for w in st["top"].winfo_children() if isinstance(w, tk.ttk.Button)][0]
    btn.invoke()
    for _ in range(40):
        app.update()
        app.after(100)
    check("G6 Huy -> khong goi lenh, van giu lua chon", calls == [] and st["cancelled"] and app._after_done_var.get() == "shutdown")
    # dem het -> goi 1 lan, tro ve none
    st = app._after_done_countdown("shutdown", seconds=1)
    import time  # noqa: E402

    t0 = time.time()
    while time.time() - t0 < 4 and st["result"] is None:
        app.update()
        time.sleep(0.05)
    check("G7 het dem -> goi dung 1 lan 'shutdown', ve 'none'", calls == ["shutdown"] and app._after_done_var.get() == "none", (calls, st))
    # co viec moi trong luc dem -> khong lam
    ev = threading.Event()
    app._srch_thread = threading.Thread(target=ev.wait, daemon=True)
    app._srch_thread.start()
    st = app._after_done_countdown("sleep", seconds=1)
    t0 = time.time()
    while time.time() - t0 < 4 and st["result"] is None:
        app.update()
        time.sleep(0.05)
    ev.set()
    check("G8 viec moi dang chay -> 'busy', khong goi", st["result"] == "busy" and calls == ["shutdown"], st)
    # control: neu bo kiem tra Dung (should_act luon True) thi G4 phai hong
    _orig = AD.should_act
    AD.should_act = lambda *a, **k: True
    app._after_done_var.set("sleep")
    app.job_stop.set()
    app._after_done_state = None
    app._after_done_check(B, [])
    ctrl = app._after_done_state is not None
    if ctrl:
        app._after_done_state["cancelled"] = True
        app._after_done_state["top"].destroy()
    AD.should_act = _orig
    app.job_stop.clear()
    check("C1 control: bo cong an toan -> co dem nguoc (test bat duoc loi)", ctrl)
    from app import i18n as I

    ks = [k for k in I.STRINGS["vi"] if k.startswith("after_done") or k in ("menu_after_done", "btn_after_done_cancel")]
    for lg in ("en", "fr"):
        check(f"G9 du {len(ks)} chuoi {lg}", all(I.STRINGS[lg].get(k) for k in ks))
    check("G10 co du chuoi dem nguoc ca 2 hanh dong", all(f"after_done_countdown_{a}" in ks for a in ("sleep", "shutdown")))
finally:
    app.destroy()

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
