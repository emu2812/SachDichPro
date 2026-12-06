"""LIVE-1 (2026-12-05, PC that): user tich CAPTCHA luc 13:06 nhung app (duong trinh
duyet that = mac dinh) van cho het lich 600 s. Nguyen nhan: (1) SystemBrowserClient
khong co page_state; (2) worker 'state' goi page_verdict(v, {}) -> KeyError o trang
dich that -> 'unknown'. Test goi HAM THAT voi driver gia tra trang thai trang."""
import os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import google_browser as G
from app import system_browser as SB

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (" " + str(info) if info else ""))
    if not ok: FAILS.append(name)

class FakeDrv:
    requires_main_thread_loop = False
    def __init__(self, state): self.state = state
    def evaluate_js(self, js): return self.state
    def is_alive(self): return True
    def is_open(self): return True
    def create(self, *a, **k): return True
    def start_loop(self, on_ready=None):
        if on_ready: on_ready()
    def load_url(self, u): pass
    def show(self): pass
    def hide(self): pass
    def destroy(self): pass

SORRY = {"url": "https://www.google.com/sorry/index?continue=x", "hasResult": False, "result": None,
         "body": "Our systems have detected unusual traffic", "consent": False}
RESULT = {"url": "https://translate.google.com/m?sl=en&tl=vi&q=Activated+NK+cells", "hasResult": True,
          "result": "Tế bào NK được kích hoạt", "body": "Google Translate", "consent": False}
LOADING = {"url": "https://translate.google.com/m?sl=en&tl=vi&q=x", "hasResult": False, "result": None,
           "body": "", "consent": False}
NET = {"url": "chrome-error://chromewebdata/", "hasResult": False, "result": None,
       "body": "ERR_INTERNET_DISCONNECTED", "consent": False}

def client(state):
    d = FakeDrv(state)
    c = SB.SystemBrowserClient(d, label="fake")
    sess = G.GoogleBrowserSession(driver=d, timeout=5)
    c._session = sess
    return c, d

c, d = client(SORRY)
check("P1 SystemBrowserClient co page_state", hasattr(c, "page_state"))
check("P2 trang /sorry -> verification", c.page_state() == "verification", c.page_state())
d.state = RESULT
check("P3 user da tich, trang dich co ket qua -> result", c.page_state() == "result", c.page_state())
d.state = LOADING
check("P4 trang dich dang tai -> loading", c.page_state() == "loading", c.page_state())
d.state = NET
check("P5 loi mang -> network", c.page_state() == "network", c.page_state())
c._lock.acquire()
check("P6 dang dich (giu khoa) -> None, khong doc", c.page_state() is None)
c._lock.release()
c2 = SB.SystemBrowserClient(FakeDrv(RESULT), label="x")
check("P7 chua mo session -> None", c2.page_state() is None)
# worker path: page_kind cua session (ham that) khong KeyError o trang dich that
s = G.GoogleBrowserSession(driver=FakeDrv(RESULT), timeout=5)
check("P8 GoogleBrowserSession.page_kind trang dich that -> result", s.page_kind() == "result", s.page_kind())
# old bug reproduced: page_verdict(v, {}) raises on real result page
try:
    G.page_verdict(RESULT, {}); old = "noerr"
except KeyError:
    old = "KeyError"
check("P9 (bang chung loi cu) page_verdict(v, {}) o trang dich that -> KeyError", old == "KeyError", old)

# end-to-end through Translator.google_window_state + OnlinePolicy._window_verified
from app import translator as T
import tempfile
tr = T.Translator(settings=dict(T.config.DEFAULT_SETTINGS), tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
tr._browser_worker = c
d.state = RESULT
check("P10 Translator.google_window_state -> result", tr.google_window_state() == "result", tr.google_window_state())
print("FAILS", len(FAILS))
sys.exit(1 if FAILS else 0)
