"""V168-NEXT-6c: cua so Google RIENG cua app (WebView2) phai len TREN CUNG khi Google doi xac minh.

Loi that (live 06/12 07:13, PC): worker kep o vong cho xac minh (google_browser.translate dong 627),
cua so "Google Translate - Sach Dich Pro" hien nhung KHONG o tren cung -> user khong thay gi de tich.
Duong trinh duyet he thong da sua o NEXT-4; duong cua so rieng thi chua.

W1  trang sorry keo dai ~100 s roi co ket qua: driver.raise_to_front goi NGAY lan dau (focus=True), roi
    nang lai dinh ky moi ~45 s KHONG cuop ban phim (focus=False); van chi show() 1 lan; dich tiep dung.
W2  raise_own_windows (Win32 gia): chi nang cua so DANG HIEN cua CHINH tien trinh co tieu de chua
    "Google"; khoi phuc neu thu nho; TOPMOST->NOTOPMOST; nhap nhay; foreground chi khi focus=True;
    khong dung cua so tien trinh khac / cua so khong phai Google / cua so an.
W3  trang ket qua ngay (khong xac minh): KHONG nang cua so (khong lam phien user).
Chay: python tests/test_next6c.py [tree]"""
import os
import sys

TREE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, TREE)

FAIL = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (" - " + str(info) if info else ""))
    if not ok:
        FAIL.append(name)


from app import google_browser as gb  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


SORRY = {"url": "https://www.google.com/sorry/index?continue=https://translate.google.com/m", "hasResult": False,
         "result": None, "body": "Our systems have detected unusual traffic from your computer network."}


class Drv(gb.WebViewDriver):
    requires_main_thread_loop = False

    def __init__(self, states):
        self.states, self.i, self.loads = list(states), 0, []
        self.show_calls, self.raises, self.started = 0, [], False

    def create(self, title, url):
        pass

    def start_loop(self, on_ready=None):
        self.started = True
        if on_ready:
            on_ready()

    def load_url(self, url):
        self.loads.append(url)

    def evaluate_js(self, script):
        st = dict(self.states[min(self.i, len(self.states) - 1)])
        self.i += 1
        if st.get("url") is None:
            st["url"] = self.loads[-1] if self.loads else "about:blank"
        return st

    def current_url(self):
        return ""

    def show(self):
        self.show_calls += 1

    def raise_to_front(self, focus=True):
        self.raises.append((round(clock.now), focus))
        return {"found": 1}

    def hide(self):
        pass

    def destroy(self):
        pass

    def is_alive(self):
        return True


def run(states):
    global clock
    clock = Clock()
    d = Drv(states)
    s = gb.GoogleBrowserSession(driver=d, on_verification_needed=lambda u: True, timeout=600.0, poll_interval=1.0,
                                time_func=clock.time, sleep_func=clock.sleep)
    s.start()
    out = s.translate("Hello", "en", "vi")
    return d, out


# W1
try:
    res = {"url": None, "hasResult": True, "result": "Xin chào", "body": "kq"}
    d, out = run([SORRY] * 100 + [res])
    first_ok = bool(d.raises) and d.raises[0][1] is True and d.raises[0][0] <= 1
    re = [r for r in d.raises[1:]]
    check("W1 xac minh: nang cua so NGAY + nang lai dinh ky khong cuop phim, dich tiep",
          out == "Xin chào" and first_ok and len(re) >= 2 and all(f is False for _, f in re)
          and all(40 <= b - a <= 50 for (a, _), (b, _) in zip(d.raises, d.raises[1:])) and d.show_calls == 1,
          f"out={out!r} raises={d.raises} show={d.show_calls}")
except Exception as e:  # noqa: BLE001
    check("W1 xac minh: nang cua so NGAY + nang lai dinh ky khong cuop phim, dich tiep", False, repr(e))


# W2
class Api:
    def __init__(self):
        me = os.getpid()
        self.wins = [  # hwnd, cls, title, rect, visible
            (1, "WindowsForms10", "Google Translate - Sách Dịch Pro", (0, 0, 9, 9), True),
            (2, "Chrome_WidgetWin_1", "Google - Chrome (user)", (0, 0, 9, 9), True),
            (3, "WindowsForms10", "Sách Dịch Pro", (0, 0, 9, 9), True),
            (4, "WindowsForms10", "Google Translate - an", (0, 0, 9, 9), False),
        ]
        self.pids = {1: me, 2: me + 1, 3: me, 4: me}
        self.calls = []

    def windows(self):
        return list(self.wins)

    def window_pid(self, h):
        return self.pids[h]

    def is_iconic(self, h):
        return h == 1

    def restore(self, h):
        self.calls.append(("restore", h))

    def topmost_toggle(self, h):
        self.calls.append(("top", h))
        return True

    def flash(self, h):
        self.calls.append(("flash", h))
        return True

    def foreground(self, h):
        self.calls.append(("fg", h))
        return True


try:
    a = Api()
    r = gb.raise_own_windows("Google", _api=a, focus=True)
    a2 = Api()
    r2 = gb.raise_own_windows("Google", _api=a2, focus=False)
    ok = (r["found"] == 1 and a.calls == [("restore", 1), ("top", 1), ("flash", 1), ("fg", 1)]
          and a2.calls == [("restore", 1), ("top", 1), ("flash", 1)] and r2["raised"][0]["fg"] is False)
    check("W2 chi nang cua so Google cua chinh app (khoi phuc+tren cung+nhap nhay; fg khi focus)", ok, f"{a.calls} | {a2.calls}")
except Exception as e:  # noqa: BLE001
    check("W2 chi nang cua so Google cua chinh app (khoi phuc+tren cung+nhap nhay; fg khi focus)", False, repr(e))

# W3
try:
    d, out = run([{"url": None, "hasResult": True, "result": "Xin chào", "body": "kq"}])
    check("W3 khong xac minh -> khong nang cua so", out == "Xin chào" and d.raises == [], f"{d.raises}")
except Exception as e:  # noqa: BLE001
    check("W3 khong xac minh -> khong nang cua so", False, repr(e))

print("TONG:", "0 FAIL" if not FAIL else f"{len(FAIL)} FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
