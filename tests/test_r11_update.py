"""1.6.8 R11: Tro giup > "Kiem tra ban moi". GUI THAT (xvfb) + luong that _start_update_check/_poll_queue;
chi thay update_mod.update_state (khong goi GitHub) va hop thoai (ghi lai noi dung).
  U1 menu Tro giup co muc "Kiểm tra bản mới"
  U2 che do Chi offline: mo app / kiem tu dong KHONG goi mang; bam menu -> CO kiem
  U3 moi nhat -> "Bạn đang dùng bản mới nhất (<ban>)."
  U4 mat mang / khong vao duoc GitHub -> canh bao ro (khong noi "moi nhat")
  U5 co ban moi -> pill hien tag + hoi tai; dong y -> luong tai cu (_on_update_pill_click)
  U6 loi bat ngo -> canh bao ro
  U7 kiem tu dong (khong bam) -> KHONG bat hop thoai
Chay:  xvfb-run -a python tests/test_r11_update.py        (PASS)
       SD_SRC=<cay cu> xvfb-run -a python tests/test_r11_update.py   (FAIL)
"""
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
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  [{info}]"))


from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

BOX = []
ANSWER = {"yes": True}
_mb.showinfo = lambda t, m, **k: BOX.append(("info", m))
_mb.showwarning = lambda t, m, **k: BOX.append(("warn", m))
_mb.showerror = lambda t, m, **k: BOX.append(("error", m))
_mb.askyesno = lambda t, m, **k: (BOX.append(("ask", m)), ANSWER["yes"])[1]

CALLS = []
FAKE = {"state": {"status": "up-to-date", "tag": None, "url": "", "size": 0}, "last": "ok", "raise": False}


def _fake_state(*a, **k):
    CALLS.append(1)
    if FAKE["raise"]:
        raise RuntimeError("boom")
    G.update_mod.LAST_CHECK = FAKE["last"]
    return dict(FAKE["state"])


G.update_mod.update_state = _fake_state
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "offline_only", "first_guide_done": True}, f)
app = G.App()
PILL = []
app._on_update_pill_click = lambda *a: PILL.append(1)


def pump(sec=3.0, until=None):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        if until and until():
            for _ in range(5):
                app.update()
            return True
        time.sleep(0.03)
    return False


def find_help_item():
    menu = app.nametowidget(app.cget("menu"))
    for i in range((menu.index("end") or 0) + 1):
        try:
            if menu.entrycget(i, "label") != app.t("menu_help"):
                continue
            sub = app.nametowidget(menu.entrycget(i, "menu"))
        except Exception:  # noqa: BLE001
            continue
        for j in range((sub.index("end") or 0) + 1):
            try:
                if sub.entrycget(j, "label") == "Kiểm tra bản mới":
                    return sub, j
            except Exception:  # noqa: BLE001
                pass
    return None, None


try:
    pump(4.0)  # qua moc kiem tu dong (3 s sau khi mo)
    check("U2a Chi offline: mo app khong tu kiem (khong goi mang)", CALLS == [], CALLS)
    app._start_update_check()
    pump(1.0)
    check("U2b Chi offline: kiem tu dong (manual=False) van khong goi", CALLS == [], CALLS)
    sub, j = find_help_item()
    check("U1 menu Tro giup co 'Kiểm tra bản mới'", sub is not None)

    def click():
        BOX.clear()
        if sub is not None:
            sub.invoke(j)
        return pump(4.0, until=lambda: BOX)

    click()
    check("U2c Chi offline: bam menu -> co kiem", len(CALLS) == 1, CALLS)
    check("U3 moi nhat -> 'Bạn đang dùng bản mới nhất (%s).'" % C.VERSION,
          BOX[:1] == [("info", f"Bạn đang dùng bản mới nhất ({C.VERSION}).")], BOX)

    FAKE["last"] = "offline"
    click()
    check("U4 mat mang -> canh bao 'Không kiểm tra được bản mới', khong noi 'moi nhat'",
          len(BOX) == 1 and BOX[0][0] == "warn" and "Không kiểm tra được bản mới" in BOX[0][1]
          and "mới nhất" not in BOX[0][1], BOX)

    FAKE.update(last="ok", state={"status": "available", "tag": "v9.9.9", "url": "http://x", "size": 1})
    click()
    pill_txt = ""
    try:
        pill_txt = app._update_pill.cget("text")
    except Exception:  # noqa: BLE001
        pass
    check("U5a co ban moi -> hoi tai, noi tag + ban dang dung",
          len(BOX) == 1 and BOX[0][0] == "ask" and "v9.9.9" in BOX[0][1] and C.VERSION in BOX[0][1], BOX)
    check("U5b pill hien 'v9.9.9'", "v9.9.9" in pill_txt, pill_txt)
    check("U5c dong y -> chay luong tai cu (_on_update_pill_click)", PILL == [1], PILL)
    ANSWER["yes"] = False
    click()
    check("U5d khong dong y -> khong tai", PILL == [1], PILL)

    FAKE["raise"] = True
    click()
    check("U6 loi bat ngo -> canh bao ro", len(BOX) == 1 and BOX[0][0] == "warn" and "Không kiểm tra được" in BOX[0][1], BOX)
    FAKE["raise"] = False

    # U7: kiem tu dong (vd mo app o che do online) -> khong bat hop thoai
    app.settings.update(translate_mode="online_only", online_only=True, offline_only=False)
    FAKE.update(state={"status": "up-to-date", "tag": None, "url": "", "size": 0})
    BOX.clear()
    n0 = len(CALLS)
    app._start_update_check()
    pump(2.0)
    check("U7 kiem tu dong -> co goi, KHONG hop thoai", len(CALLS) == n0 + 1 and BOX == [], (len(CALLS) - n0, BOX))
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass

ok = sum(1 for _, v in R if v)
print(f"\n{ok}/{len(R)} PASS")
sys.exit(0 if ok == len(R) else 1)
