"""V168-NEXT-6f: cua so Google RIENG cua app doc khong duoc trang dich sau khi user tick xac minh.

Loi that (live 06/12 07:44-08:00, PC): user tick xong, app log "Google da duoc xac minh, dich tiep",
cua so hien DUNG ban dich (PrintWindow), nhung worker dung mai o window.evaluate_js cua pywebview
(cho su kien _pywebviewready, 20 s/lan, lan nao cung loi) -> _poll_once None mai -> het 600 s ->
app ghi 'Google chan' va cho them 600 s, trong khi user khong thay gi can xac minh.

F1  driver doc trang bang run_js (khong can cau noi pywebview) khi evaluate_js cua pywebview treo.
F2  ca hai cach doc deu treo -> BrowserReadTimeout trong ~EVAL_TIMEOUT (khong treo vong dich).
F3  trang khong doc duoc ~90 s roi doc duoc: tai lai DUNG URL 1 lan (~30 s), dua cua so len + bao
    user (~60 s), roi tra ban dich.
F4  trang khong doc duoc mai: van bao user truoc khi het gio (khong im lang 600 s).
F5  (ghim) xac minh lan 2 trong cung 1 doan -> bao user lai lan nua.
Chay: python tests/test_next6f.py [tree]"""
import json
import os
import sys
import threading
import time

TREE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, TREE)

FAIL = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (" - " + str(info) if info else ""))
    if not ok:
        FAIL.append(name)


from app import google_browser as gb  # noqa: E402

if hasattr(gb, "EVAL_TIMEOUT"):
    gb.EVAL_TIMEOUT = 0.6

RES = {"url": gb.build_google_browser_url("Xin chào", "vi", "en"), "hasResult": True, "result": "Xin chào",
       "body": "kq", "consent": False}


def guarded(fn, limit):
    box = {}

    def r():
        try:
            box["v"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=r, daemon=True)
    t0 = time.monotonic()
    t.start()
    t.join(limit)
    return box, (None if t.is_alive() else time.monotonic() - t0)


class Win:
    """window pywebview gia: evaluate_js treo (cau noi pywebview khong san sang)."""

    def __init__(self, run_js_ok=True):
        self.run_js_ok = run_js_ok
        self.block = threading.Event()

    def evaluate_js(self, script):
        self.block.wait(60)
        raise RuntimeError("Main window failed to start")

    def run_js(self, script):
        if not self.run_js_ok:
            self.block.wait(60)
            return None
        assert script.startswith("JSON.stringify(")
        return json.dumps(RES)


def mkdrv(win):
    d = gb.PyWebViewDriver.__new__(gb.PyWebViewDriver)
    d.window, d._destroyed, d._title = win, False, "Google Translate - test"
    return d


# F1
box, dt = guarded(lambda: mkdrv(Win()).evaluate_js(gb._VERDICT_JS), 10)
check("F1 doc trang bang run_js khi evaluate_js pywebview treo",
      dt is not None and box.get("v", {}).get("result") == "Xin chào", f"dt={dt} box={box}")

# F2
box, dt = guarded(lambda: mkdrv(Win(run_js_ok=False)).evaluate_js(gb._VERDICT_JS), 10)
check("F2 ca hai treo -> BrowserReadTimeout nhanh",
      dt is not None and dt < 3 and type(box.get("e")).__name__ == "BrowserReadTimeout", f"dt={dt} box={box}")


class Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


class Drv(gb.WebViewDriver):
    requires_main_thread_loop = False

    def __init__(self, fn):
        self.fn, self.loads, self.raises, self.shows = fn, [], [], 0

    def create(self, title, url):
        pass

    def start_loop(self, on_ready=None):
        if on_ready:
            on_ready()

    def load_url(self, url):
        self.loads.append(round(clock.now))

    def evaluate_js(self, script):
        v = self.fn(clock.now)
        if v is None:
            raise RuntimeError("khong doc duoc")
        return dict(v)

    def current_url(self):
        return ""

    def show(self):
        self.shows += 1

    def raise_to_front(self, focus=True):
        self.raises.append((round(clock.now), focus))

    def hide(self):
        pass

    def destroy(self):
        pass

    def is_alive(self):
        return True


def run(fn, timeout=600.0):
    global clock
    clock = Clock()
    d = Drv(fn)
    notes = []
    s = gb.GoogleBrowserSession(driver=d, on_verification_needed=lambda u: notes.append(round(clock.now)) or True,
                                timeout=timeout, poll_interval=1.0, time_func=clock.time, sleep_func=clock.sleep)
    s.start()
    try:
        out = s.translate("Xin chào", "vi", "en")
    except Exception as e:  # noqa: BLE001
        out = e
    return d, notes, out


# F3
d, notes, out = run(lambda t: RES if t >= 90 else None)
check("F3 khong doc duoc 90 s: tai lai 1 lan ~30 s, bao user ~60 s, roi dich",
      out == "Xin chào" and any(25 <= x <= 35 for x in d.loads[1:]) and len(d.loads) == 2
      and notes and 55 <= notes[0] <= 65 and d.raises, f"out={out!r} loads={d.loads} notes={notes} raises={d.raises[:3]}")

# F4
d, notes, out = run(lambda t: None, timeout=200.0)
check("F4 khong doc duoc mai: bao user truoc khi het gio",
      isinstance(out, gb.GoogleBrowserTimeoutError) and notes and notes[0] < 100, f"out={out!r} notes={notes}")

# F5
SORRY = {"url": "https://www.google.com/sorry/index?continue=x", "hasResult": False, "result": None,
         "body": "Our systems have detected unusual traffic", "consent": False}
LOAD = {"url": gb.build_google_browser_url("Xin chào", "vi", "en"), "hasResult": False, "result": None,
        "body": "", "consent": False}


def seq(t):
    if t < 20:
        return SORRY
    if t < 25:
        return LOAD
    if t < 45:
        return SORRY
    return RES


d, notes, out = run(seq)
check("F5 (ghim) xac minh lan 2 -> bao lai", out == "Xin chào" and len(notes) == 2, f"out={out!r} notes={notes}")

print("TONG:", "0 FAIL" if not FAIL else f"{len(FAIL)} FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
