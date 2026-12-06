"""Test backend trinh duyet Google Translate (Nhom R5).

Chay:  python tests/test_google_browser.py   (khong can mang, khong can
trinh duyet that - dung FakeWebViewDriver de mo phong trang Google;
chi 2 check cuoi dung driver that de chung minh duong 'thieu WebView2'
raise sach, khong treo).

Cac nhanh duoc bao phu: dich thanh cong, trang sorry -> hien cua so ->
user xac minh xong dich tiep cung session, user chon de sau, het timeout
600s (dung dong ho gia nen chay nhanh), trang rong khong ket qua, text
rong, driver that thieu WebView2 (ca 2 duong: sai thread + thieu backend),
khong bao gio tu click CAPTCHA, worker JSON-lines.
"""

import io
import json
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# realfix B (realpc D1): KHONG BAO GIO cham Google/trinh duyet THAT (worker
# WebView2 / Chrome) - tat duong trinh duyet + gai bay bao loi to neu bi vuot.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# realfix F (realpc D2/D7 + P7): cach ly du lieu/mang + UTF-8 stdout (cp1252
# tren Windows); _isolate tu import _no_browser. Phai dung TRUOC moi import app.
import _isolate  # noqa: E402

_isolate.utf8_stdio()
import _no_browser  # noqa: E402,F401

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app.error_codes import VerificationDeferredError
from app.google_browser import (
    _VERDICT_JS,
    GoogleBrowserSession,
    GoogleBrowserTimeoutError,
    GoogleBrowserUnavailableError,
    GoogleBrowserWorker,
    PyWebViewDriver,
    WebViewDriver,
    _worker_main,
    build_google_browser_url,
    is_browser_backend_available,
    translate_via_browser,
)


class FakeClock:
    """Dong ho gia: sleep() chi nhay so gio, khong cho that."""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, secs):
        self.now += secs


def _result_state(result, url=None):
    # url=None: trang ket qua CUA URL VUA TAI (fix45: session chi nhan ket
    # qua khi q/sl/tl khop dung cau dang hoi - page_verdict cua VI).
    return {"url": url, "hasResult": True, "result": result, "body": "trang ket qua"}


def _sorry_state():
    return {
        "url": "https://www.google.com/sorry/index?continue=https://translate.google.com/m",
        "hasResult": False,
        "result": None,
        "body": "Our systems have detected unusual traffic from your computer network.",
    }


def _loading_state():
    return {
        "url": "https://translate.google.com/m?sl=en&tl=vi&q=Hello",
        "hasResult": False,
        "result": None,
        "body": "",
    }


class FakeWebViewDriver(WebViewDriver):
    """Gia lap backend webview: evaluate_js tra ve cac trang da lap lich
    san (moi lan goi tien 1 trang; het lich thi lap lai trang cuoi)."""

    requires_main_thread_loop = False

    def __init__(self, states, fail_create=False, fail_start=False, fail_js_times=0):
        self._states = list(states)
        self._idx = 0
        self.fail_create = fail_create
        self.fail_start = fail_start
        self.fail_js_times = fail_js_times
        self.create_calls = 0
        self.js_received = []
        self.load_urls = []
        self.show_calls = 0
        self.hide_calls = 0
        self.destroyed = False
        self.started = False

    def create(self, title, url):
        if self.fail_create:
            raise GoogleBrowserUnavailableError("fake: khong co pywebview")
        self.create_calls += 1

    def start_loop(self, on_ready=None):
        if self.fail_start:
            raise GoogleBrowserUnavailableError("fake: khong co WebView2")
        self.started = True
        if on_ready is not None:
            on_ready()

    def load_url(self, url):
        self.load_urls.append(url)

    def evaluate_js(self, script):
        self.js_received.append(script)
        if self.fail_js_times > 0:
            self.fail_js_times -= 1
            raise RuntimeError("JS loi gia lap")
        state = dict(self._states[min(self._idx, len(self._states) - 1)])
        self._idx += 1
        if state.get("url") is None:
            state["url"] = self.load_urls[-1] if self.load_urls else "about:blank"
        return state

    def current_url(self):
        state = self._states[min(self._idx, len(self._states) - 1)]
        return state.get("url", "")

    def show(self):
        self.show_calls += 1

    def hide(self):
        self.hide_calls += 1

    def destroy(self):
        self.destroyed = True

    def is_alive(self):
        return self.started and not self.destroyed


def _make_session(driver, clock=None, on_verify=None, timeout=600.0):
    clock = clock or FakeClock()
    return GoogleBrowserSession(
        driver=driver,
        on_verification_needed=on_verify,
        timeout=timeout,
        poll_interval=0.1,
        time_func=clock.time,
        sleep_func=clock.sleep,
    )


# 1) Dich thanh cong: trang load xong co div ket qua.
clock = FakeClock()
drv = FakeWebViewDriver([_loading_state(), _result_state("Xin chào")])
s = _make_session(drv, clock)
out = s.translate("Hello", "en", "vi")
check("dich thanh cong qua browser", out == "Xin chào", repr(out))
check(
    "dich thanh cong: khong hien cua so",
    drv.show_calls == 0 and drv.hide_calls == 1,
    f"show={drv.show_calls} hide={drv.hide_calls}",
)
check(
    "dich thanh cong: load dung URL Google /m",
    len(drv.load_urls) == 1
    and "translate.google.com/m" in drv.load_urls[0]
    and "q=Hello" in drv.load_urls[0],
    drv.load_urls,
)
s.close()
check("dong session: destroy driver", drv.destroyed)

# 2) Trang sorry -> hien cua so 1 lan -> user xac minh xong dich tiep
# cung session (khong reload: load_url chi goi 1 lan).
clock = FakeClock()
drv = FakeWebViewDriver([_sorry_state(), _sorry_state(), _result_state("Xin chào")])
calls = []
s = _make_session(drv, clock, on_verify=lambda url: calls.append(url) or True)
out = s.translate("Hello", "en", "vi")
check("sorry -> xac minh xong dich tiep cung session", out == "Xin chào", repr(out))
check(
    "sorry: chi hien cua so 1 lan du poll nhieu lan",
    drv.show_calls == 1,
    f"show={drv.show_calls}",
)
check(
    "sorry: callback xac minh goi 1 lan voi URL Google",
    len(calls) == 1 and "translate.google.com" in calls[0],
    str(calls),
)
check(
    "sorry: khong reload trang khi cho xac minh",
    len(drv.load_urls) == 1,
    f"load={len(drv.load_urls)}",
)
s.close()

# 3) User chon 'De sau' (callback tra False) -> VerificationDeferredError.
clock = FakeClock()
drv = FakeWebViewDriver([_sorry_state(), _result_state("Xin chào")])
s = _make_session(drv, clock, on_verify=lambda url: False)
try:
    s.translate("Hello", "en", "vi")
    check("de sau -> VerificationDeferredError", False, "khong raise")
except VerificationDeferredError:
    check("de sau -> VerificationDeferredError", True)
except Exception as e:
    check("de sau -> VerificationDeferredError", False, f"{type(e).__name__}: {e}")
check("de sau: an cua so khi thoat", drv.hide_calls >= 1, f"hide={drv.hide_calls}")
s.close()

# 4) Callback xac minh bi loi -> van cho tiep (khong crash session).
clock = FakeClock()
drv = FakeWebViewDriver([_sorry_state(), _result_state("Xin chào")])


def _bad_callback(url):
    raise RuntimeError("callback hong gia lap")


s = _make_session(drv, clock, on_verify=_bad_callback)
out = s.translate("Hello", "en", "vi")
check("callback loi -> van cho tiep roi dich duoc", out == "Xin chào", repr(out))
s.close()

# 5) Het timeout ma user chua xac minh -> GoogleBrowserTimeoutError.
# Dong ho gia nen timeout=1s chay ngay lap tuc, khong cho that 600s.
clock = FakeClock()
drv = FakeWebViewDriver([_sorry_state()])
s = _make_session(drv, clock, on_verify=lambda url: True, timeout=1.0)
t0 = time.time()
try:
    s.translate("Hello", "en", "vi")
    check("het timeout -> GoogleBrowserTimeoutError", False, "khong raise")
except GoogleBrowserTimeoutError:
    check("het timeout -> GoogleBrowserTimeoutError", True)
except Exception as e:
    check("het timeout -> GoogleBrowserTimeoutError", False, f"{type(e).__name__}: {e}")
check(
    "het timeout: chay nhanh nho dong ho gia (<5s that)",
    time.time() - t0 < 5,
    f"{time.time() - t0:.2f}s",
)
check("het timeout: an cua so khi thoat", drv.hide_calls >= 1, f"hide={drv.hide_calls}")
s.close()

# 6) Trang rong: khong ket qua, khong marker -> RuntimeError sau 60s grace.
clock = FakeClock()
drv = FakeWebViewDriver([_loading_state()])
s = _make_session(drv, clock, timeout=70.0)
try:
    s.translate("Hello", "en", "vi")
    check("trang rong -> RuntimeError sau grace", False, "khong raise")
except RuntimeError as e:
    check(
        "trang rong -> RuntimeError sau grace",
        "khong tra ve ket qua" in str(e),
        str(e)[:80],
    )
except Exception as e:
    check("trang rong -> RuntimeError sau grace", False, f"{type(e).__name__}: {e}")
check("trang rong: dung grace 60s (dong ho gia)", clock.now >= 60.0, f"now={clock.now}")
s.close()

# 7) Text rong -> tra ve ngay, khong load URL.
clock = FakeClock()
drv = FakeWebViewDriver([_result_state("x")])
s = _make_session(drv, clock)
check("text rong -> tra ve ngay", s.translate("   ", "en", "vi") == "   ")
check("text rong: khong load URL", drv.load_urls == [], str(drv.load_urls))
s.close()

# 8) evaluate_js loi vai lan dau -> poll tiep, khong crash.
clock = FakeClock()
drv = FakeWebViewDriver([_result_state("Xin chào")], fail_js_times=2)
s = _make_session(drv, clock)
check(
    "evaluate_js loi -> poll tiep roi dich duoc",
    s.translate("Hello", "en", "vi") == "Xin chào",
)
s.close()

# 9) 1 session tai su dung cho 2 doan: chi tao 1 cua so, load 2 URL.
clock = FakeClock()
drv = FakeWebViewDriver([_result_state("Một"), _result_state("Hai")])
s = _make_session(drv, clock)
a = s.translate("One", "en", "vi")
b = s.translate("Two", "en", "vi")
check("1 session dich 2 doan", (a, b) == ("Một", "Hai"), repr((a, b)))
check(
    "1 session: chi tao 1 cua so, load 2 URL",
    drv.create_calls == 1 and len(drv.load_urls) == 2,
    f"create={drv.create_calls} load={len(drv.load_urls)}",
)
s.close()

# 10) translate_via_browser one-shot (fake driver): dich xong destroy.
drv = FakeWebViewDriver([_result_state("Xin chào")])
out = translate_via_browser("Hello", "en", "vi", driver=drv, poll_interval=0.1)
check("translate_via_browser one-shot", out == "Xin chào", repr(out))
check("translate_via_browser: destroy sau khi xong", drv.destroyed)

# 11) Driver gia bao thieu WebView2 -> Unavailable (session + one-shot).
clock = FakeClock()
drv = FakeWebViewDriver([_result_state("x")], fail_create=True)
s = _make_session(drv, clock)
try:
    s.translate("Hello", "en", "vi")
    check("thieu WebView2 (create) -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("thieu WebView2 (create) -> Unavailable", True)
drv2 = FakeWebViewDriver([_result_state("x")], fail_start=True)
try:
    translate_via_browser("Hello", "en", "vi", driver=drv2, poll_interval=0.1)
    check("thieu WebView2 (start) -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("thieu WebView2 (start) -> Unavailable", True)

# 12) KHONG BAO GIO tu click/giai CAPTCHA: quet source module that.
with open(
    os.path.join(os.path.dirname(__file__), "..", "app", "google_browser.py"),
    encoding="utf-8",
) as f:
    src = f.read()
check(
    "JS chi doc: khong co .click(/submit(/dispatchEvent(",
    ".click(" not in _VERDICT_JS
    and "submit(" not in _VERDICT_JS
    and "dispatchEvent(" not in _VERDICT_JS
    and "requestSubmit(" not in _VERDICT_JS,
)
# V168-NEXT-6f: run_js CHI duoc dung de DOC (boc JSON.stringify quanh dung bieu thuc doc duoc
# truyen vao driver.evaluate_js - trong app chi la _VERDICT_JS, da kiem o tren la chi doc).
check(
    "run_js chi de doc (dung 1 cho, boc JSON.stringify(script))",
    src.count("run_js(") == 1 and 'run_js("JSON.stringify(" + script + ")")' in src
    and src.count("driver.evaluate_js(") == src.count("driver.evaluate_js(_VERDICT_JS)"),
)
check(
    "khong dien token CAPTCHA (g-recaptcha-response)",
    "g-recaptcha-response" not in src,
)
check(
    "khong dung requests trong module browser",
    "import requests" not in src and "requests.get" not in src,
)

# 13) URL builder + kiem tra backend co san.
url = build_google_browser_url("Hello world", "en", "vi")
check(
    "build_google_browser_url dung endpoint/params",
    "translate.google.com/m" in url
    and "sl=en" in url
    and "tl=vi" in url
    and "q=Hello+world" in url,
    url,
)
ok, reason = is_browser_backend_available()
check("is_browser_backend_available (pywebview da cai)", ok is True, reason)

# 14) Worker JSON-lines: ping / translate / close qua session gia.
fake_drv = FakeWebViewDriver([_result_state("Xin chào")])
# Can clock rieng cho worker session (khong dung time that).
_wclock = FakeClock()
fake_session = GoogleBrowserSession(
    driver=fake_drv,
    poll_interval=0.1,
    time_func=_wclock.time,
    sleep_func=_wclock.sleep,
)
inp = io.StringIO(
    json.dumps({"cmd": "ping"})
    + "\n"
    + json.dumps({"cmd": "translate", "text": "Hello", "src": "en", "dst": "vi"})
    + "\n"
    + json.dumps({"cmd": "close"})
    + "\n"
)
outp = io.StringIO()
rc = _worker_main(session_factory=lambda: fake_session, stdin=inp, stdout=outp)
lines = [json.loads(x) for x in outp.getvalue().strip().split("\n")]
check("worker: return 0", rc == 0, f"rc={rc}")
check(
    "worker: ping/translate/close dung giao thuc",
    len(lines) == 3
    and lines[0] == {"status": "ok", "result": "pong"}
    and lines[1] == {"status": "ok", "result": "Xin chào"}
    and lines[2] == {"status": "ok"},
    outp.getvalue()[:200],
)
check("worker: dong session khi close", fake_drv.destroyed)

# 15) Worker: session factory hong -> tra error + return 1.


def _broken_factory():
    raise GoogleBrowserUnavailableError("fake: khong co WebView2")


outp2 = io.StringIO()
rc2 = _worker_main(session_factory=_broken_factory, stdin=io.StringIO(""), stdout=outp2)
lines2 = [json.loads(x) for x in outp2.getvalue().strip().split("\n") if x.strip()]
check(
    "worker hong: tra error + return 1",
    rc2 == 1 and len(lines2) == 1 and lines2[0].get("status") == "error",
    f"rc={rc2} out={outp2.getvalue()[:120]}",
)

# 15b) Worker: start_loop hong (thieu WebView2) -> tra error JSON + return 1
# (khong crash cam - bug that, sua o _worker_main).
_drv_fail = FakeWebViewDriver([_result_state("x")], fail_start=True)
_sess_fail = GoogleBrowserSession(driver=_drv_fail, poll_interval=0.1)
outp3 = io.StringIO()
rc3 = _worker_main(session_factory=lambda: _sess_fail, stdin=io.StringIO(""), stdout=outp3)
lines3 = [json.loads(x) for x in outp3.getvalue().strip().split("\n") if x.strip()]
check(
    "worker start_loop hong: tra error + return 1",
    rc3 == 1 and len(lines3) == 1 and lines3[0].get("status") == "error",
    f"rc={rc3} out={outp3.getvalue()[:120]}",
)

# 16) Driver THAT tren Linux (khong co WebView2): raise sach, khong treo.
# (a) Goi start_loop tu thread phu -> loi 'main thread' ngay.
errs = {}


def _call_from_thread():
    try:
        d = PyWebViewDriver()
        d.create("test", "about:blank")
        d.start_loop()
    except Exception as e:  # noqa
        errs["e"] = e


t0 = time.time()
th = threading.Thread(target=_call_from_thread, daemon=True)
th.start()
th.join(timeout=15)
check(
    "driver that: start tu thread phu -> Unavailable nhanh",
    "e" in errs and isinstance(errs["e"], GoogleBrowserUnavailableError),
    f"{type(errs.get('e')).__name__}: {str(errs.get('e'))[:100]}",
)
check("driver that: khong treo (>15s)", time.time() - t0 < 15, f"{time.time() - t0:.1f}s")
# (b) Goi start_loop tren main thread, backend KHONG khoi dong duoc -> loi nhanh.
# realfix B (realpc D8): truoc day goi pywebview THAT -> tren Windows co WebView2
# loop chay that (cua so an) va KHONG BAO GIO tra ve (treo >= 10 phut tren may
# user). Nay tiem backend GIA (module "webview" gia: start() loi nhu thieu
# WebView2) -> kiem DUNG logic boc loi cua PyWebViewDriver tren MOI he dieu
# hanh, khong mo cua so nao, tong so check khong doi.
import types as _types  # noqa: E402

_wv_calls = {}


class _FakeWvWindow:
    def destroy(self):
        pass


def _fake_wv_start(**kw):
    _wv_calls.update(kw)
    raise RuntimeError("WebView2 Runtime not found (backend gia trong test)")


_fake_wv = _types.ModuleType("webview")
_fake_wv.create_window = lambda title, url, **kw: _FakeWvWindow()
_fake_wv.start = _fake_wv_start
_old_wv = sys.modules.get("webview")
sys.modules["webview"] = _fake_wv
t0 = time.time()
try:
    d = PyWebViewDriver(storage_path=tempfile.mkdtemp(prefix="wv-prof-"))
    d.create("test", "about:blank")
    d.start_loop()
    check("driver that: main thread, backend loi -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError as e:
    check("driver that: main thread, backend loi -> Unavailable", True, str(e)[:100])
except Exception as e:
    check(
        "driver that: main thread, backend loi -> Unavailable",
        False,
        f"{type(e).__name__}: {e}",
    )
finally:
    if _old_wv is None:
        sys.modules.pop("webview", None)
    else:
        sys.modules["webview"] = _old_wv
check(
    "driver that: main thread, backend loi tra loi nhanh (<10s)",
    time.time() - t0 < 10,
    f"{time.time() - t0:.1f}s",
)
check(
    "driver that: start_loop goi backend edgechromium, private_mode=False, storage_path rieng",
    _wv_calls.get("gui") == "edgechromium"
    and _wv_calls.get("private_mode") is False
    and str(_wv_calls.get("storage_path", "")).find("wv-prof-") >= 0,
    str({k: _wv_calls.get(k) for k in ("gui", "private_mode")}),
)

# 17) translate() khi loop chua chay (driver that) -> Unavailable, khong treo.
t0 = time.time()
try:
    s = GoogleBrowserSession()  # driver that mac dinh
    s.translate("Hello", "en", "vi")
    check("translate khi loop chua chay -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("translate khi loop chua chay -> Unavailable", True)
except Exception as e:
    check(
        "translate khi loop chua chay -> Unavailable",
        False,
        f"{type(e).__name__}: {e}",
    )
check("translate khi loop chua chay: nhanh (<10s)", time.time() - t0 < 10)

# 18) Client GoogleBrowserWorker noi toi worker GIA (subprocess that).
# Worker gia noi dung giao thuc JSON-lines that (ping/translate/cancel/
# close + thong bao verifying), chay bang luong doc stdin rieng nen
# cancel giua luc translate van doc duoc.
_FAKE_WORKER_SCRIPT = r"""
import json
import os
import queue
import sys
import threading
import time

q = queue.Queue()


def _reader():
    for line in sys.stdin:
        try:
            q.put(json.loads(line))
        except Exception:
            pass
    q.put(None)


threading.Thread(target=_reader, daemon=True).start()


def send(o):
    sys.stdout.write(json.dumps(o) + "\n")
    sys.stdout.flush()


while True:
    req = q.get()
    if req is None:
        break
    cmd = (req or {}).get("cmd")
    if cmd == "ping":
        send({"status": "ok", "result": "pong"})
    elif cmd == "translate":
        text = req.get("text", "")
        if text == "NEED_VERIFY":
            send({"status": "verifying", "url": "https://translate.google.com/m?sl=en&tl=vi&q=x"})
            deadline = time.time() + 10
            got_cancel = False
            while time.time() < deadline:
                try:
                    r2 = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                if r2 is None:
                    break
                if (r2 or {}).get("cmd") == "cancel":
                    got_cancel = True
                    break
            send({"status": "deferred"} if got_cancel else {"status": "ok", "result": "Xin chào"})
        elif text == "TIMEOUT":
            time.sleep(0.5)
            send({"status": "timeout", "error": "het gio gia lap"})
        elif text == "BOOM":
            send({"status": "error", "error": "worker hong gia lap"})
        elif text == "DIE":
            sys.stdout.flush()
            os._exit(3)
        elif text == "SILENT":
            time.sleep(30)
            send({"status": "ok", "result": "Xin chào"})
        else:
            send({"status": "ok", "result": "Xin chào"})
    elif cmd == "cancel":
        pass  # khong tra loi (dung giao thuc that)
    elif cmd == "close":
        send({"status": "ok"})
        break
"""

_fake_worker_path = None


def _fake_worker_cmd():
    global _fake_worker_path
    if _fake_worker_path is None:
        fd, _fake_worker_path = tempfile.mkstemp(suffix="_fake_browser_worker.py")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(_FAKE_WORKER_SCRIPT)
    return [sys.executable, _fake_worker_path]


# 18a) Client: start + translate OK + close.
w = GoogleBrowserWorker(cmd=_fake_worker_cmd())
check("client: start ping OK", w.start() is True)
check("client: translate OK", w.translate("Hello", "en", "vi") == "Xin chào")
w.close()
check("client: close khong loi", True)

# 18b) Client: verifying -> cancel -> deferred.
seen = []
w2 = GoogleBrowserWorker(
    cmd=_fake_worker_cmd(), on_verification_needed=lambda url: seen.append(url)
)
w2.start()
res = {}


def _do_translate():
    try:
        res["out"] = w2.translate("NEED_VERIFY", "en", "vi")
    except Exception as e:  # noqa
        res["err"] = e


th = threading.Thread(target=_do_translate, daemon=True)
th.start()
_t_end = time.time() + 5
while not seen and time.time() < _t_end:
    time.sleep(0.05)
check(
    "client: nhan thong bao verifying",
    len(seen) == 1 and "translate.google.com" in seen[0],
    str(seen),
)
w2.cancel()
th.join(timeout=5)
check(
    "client: cancel -> deferred",
    isinstance(res.get("err"), VerificationDeferredError),
    str(res),
)
w2.close()

# 18c) Client: timeout -> GoogleBrowserTimeoutError.
w3 = GoogleBrowserWorker(cmd=_fake_worker_cmd())
w3.start()
try:
    w3.translate("TIMEOUT", "en", "vi")
    check("client: timeout -> GoogleBrowserTimeoutError", False, "khong raise")
except GoogleBrowserTimeoutError:
    check("client: timeout -> GoogleBrowserTimeoutError", True)
w3.close()

# 18d) Client: error -> GoogleBrowserUnavailableError.
w4 = GoogleBrowserWorker(cmd=_fake_worker_cmd())
w4.start()
try:
    w4.translate("BOOM", "en", "vi")
    check("client: error -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("client: error -> Unavailable", True)
w4.close()

# 18e) Client: worker chet giua translate -> Unavailable.
w5 = GoogleBrowserWorker(cmd=_fake_worker_cmd())
w5.start()
try:
    w5.translate("DIE", "en", "vi")
    check("client: worker chet -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("client: worker chet -> Unavailable", True)
w5.close()

# 18f) Client: worker khong phan hoi -> Unavailable (wait_timeout nho).
w6 = GoogleBrowserWorker(cmd=_fake_worker_cmd())
w6.start()
try:
    w6.translate("SILENT", "en", "vi", wait_timeout=2.0)
    check("client: khong phan hoi -> Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("client: khong phan hoi -> Unavailable", True)
w6.close()

# 18g) Client: worker thoat ngay khi spawn -> start() Unavailable.
w7 = GoogleBrowserWorker(cmd=[sys.executable, "-c", "import sys; sys.exit(1)"])
try:
    w7.start()
    check("client: worker thoat som -> start Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError:
    check("client: worker thoat som -> start Unavailable", True)
w7.close()

# 18h) Client: worker THAT khi duong trinh duyet da tat (SACHDICH_NO_BROWSER=1,
# tests/_no_browser.py) -> start Unavailable NGAY, KHONG spawn tien trinh nao.
# realfix B (realpc D1/D8): truoc day test nay spawn worker WebView2 THAT - tren
# Windows co WebView2 no mo cua so that. Kiem duoc tren moi he dieu hanh.
t0 = time.time()
w8 = GoogleBrowserWorker()
try:
    w8.start()
    check("client: worker that + duong trinh duyet tat -> start Unavailable", False, "khong raise")
except GoogleBrowserUnavailableError as e:
    check("client: worker that + duong trinh duyet tat -> start Unavailable", "đã tắt" in str(e), str(e)[:90])
check(
    "client: worker that + tat -> loi nhanh (<15s), khong spawn tien trinh",
    time.time() - t0 < 15 and w8._proc is None,
    f"{time.time() - t0:.1f}s proc={w8._proc}",
)
w8.close()
# 18h') Worker THAT tren may KHONG co backend WebView2 (Linux) -> Unavailable
# nhanh. Tren Windows co WebView2 kiem nay se mo cua so that -> BO QUA co in ly do
# (cua so that duoc kiem rieng o scripts/ci_worker_smoke.py / ci_google_window.py).
SKIPPED = []
if sys.platform == "win32":
    SKIPPED.append("18h' worker that tren may khong co WebView2 (Windows: se mo cua so that)")
    print("[SKIP] 18h' worker that khong co WebView2 - chi chay tren Linux (Windows co WebView2 se mo cua so that)")
else:
    import _no_browser as _nb  # noqa: E402

    t0 = time.time()
    with _nb.allow_real_worker():
        w8b = GoogleBrowserWorker()
        try:
            w8b.start()
            check("client: worker that Linux (khong WebView2) -> start Unavailable", False, "khong raise")
        except GoogleBrowserUnavailableError:
            check("client: worker that Linux (khong WebView2) -> start Unavailable", True)
        finally:
            w8b.close()
    check(
        "client: worker that Linux loi nhanh (<15s)",
        time.time() - t0 < 15,
        f"{time.time() - t0:.1f}s",
    )

# 19) Worker THAT: lenh cancel giua luc translate (driver gia).
# Dung driver_factory de session that nhan duoc callback/cancel cua worker.
# CANH BAO ve thu tu lenh: cancel PHAI gui SAU KHI worker bao 'verifying'
# (mo phong user bam 'De sau' luc cua so xac minh dang hien). Gui cancel
# cung luc voi translate (qua StringIO) se bi _pump xoa o dau translate
# (cancelled.clear()) - dung hanh vi that (cancel cua dot truoc khong
# duoc roi sang doan moi) nhung test se treo toi timeout 600s.
_drv = FakeWebViewDriver([_sorry_state()])
_outp19 = io.StringIO()
_r19, _w19 = os.pipe()
_rf19 = os.fdopen(_r19, "r", encoding="utf-8")
_wf19 = os.fdopen(_w19, "w", encoding="utf-8")


def _feed19():
    _wf19.write(
        json.dumps({"cmd": "translate", "text": "Hello", "src": "en", "dst": "vi"}) + "\n"
    )
    _wf19.flush()
    _t_end = time.time() + 10
    while time.time() < _t_end:
        if "verifying" in _outp19.getvalue():
            break
        time.sleep(0.05)
    _wf19.write(json.dumps({"cmd": "cancel"}) + "\n")
    _wf19.flush()
    time.sleep(0.2)
    _wf19.write(json.dumps({"cmd": "close"}) + "\n")
    _wf19.flush()
    _wf19.close()


_feeder19 = threading.Thread(target=_feed19, daemon=True)
_feeder19.start()
_rc19 = _worker_main(driver_factory=lambda: _drv, stdin=_rf19, stdout=_outp19)
_feeder19.join(timeout=5)
_lines19 = [json.loads(x) for x in _outp19.getvalue().strip().split("\n") if x.strip()]
check(
    "worker that: cancel giua translate -> deferred (khong treo)",
    _rc19 == 0
    and len(_lines19) >= 2
    and _lines19[0].get("status") == "verifying"
    and any(x.get("status") == "deferred" for x in _lines19),
    f"rc={_rc19} out={_outp19.getvalue()[:200]}",
)

# --------------------------------------------------- v1.6.6: bang ma Windows
# Worker chay trong subprocess voi stdin/stdout = pipe. Tren Windows Python
# mac dinh dung cp1252 cho pipe -> truoc day ban dich tieng Viet gay
# UnicodeEncodeError, khong bao gio ve toi app. Chay worker THAT trong
# subprocess voi PYTHONIOENCODING=cp1252 de mo phong dung Windows.
import subprocess as _sp20  # noqa: E402

_script20 = (
    "import sys\n"
    f"sys.path.insert(0, {os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))!r})\n"
    "import app.google_browser as gb\n"
    "class S:\n"
    "    def start(self): pass\n"
    "    def run(self, on_ready): on_ready()\n"
    "    def close(self): pass\n"
    "    def translate(self, text, src, dst, **k):\n"
    "        return 'Tim bơm máu đi khắp cơ thể | ' + text\n"
    "sys.exit(gb._worker_main(session_factory=lambda: S()))\n"
)
_in20 = (
    json.dumps({"cmd": "ping"})
    + "\n"
    + json.dumps(
        {"cmd": "translate", "text": "Le cœur pompe — été", "src": "fr", "dst": "vi"},
        ensure_ascii=False,
    )
    + "\n"
    + json.dumps({"cmd": "close"})
    + "\n"
)
_env20 = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
_r20 = _sp20.run(
    [sys.executable, "-c", _script20],
    input=_in20.encode("utf-8"),
    capture_output=True,
    env=_env20,
    timeout=60,
)
_out20 = [json.loads(x) for x in _r20.stdout.decode("ascii", "replace").splitlines() if x.strip()]
_tr20 = [x for x in _out20 if "Tim" in str(x.get("result", ""))]
check(
    "v1.6.6: worker cp1252 -> ban dich tieng Viet ve nguyen ven (khong UnicodeEncodeError)",
    bool(_tr20)
    and _tr20[0].get("status") == "ok"
    and _tr20[0]["result"].startswith("Tim bơm máu đi khắp cơ thể"),
    str(_out20)[:200],
)
check(
    "v1.6.6: worker cp1252 -> chu goc co dau (œ é —) doc dung, khong hong ma",
    bool(_tr20) and _tr20[0]["result"].endswith("Le cœur pompe — été"),
    str(_out20)[:200],
)
check(
    "v1.6.6: dau ra worker chi la ASCII (doc duoc o moi bang ma)",
    all(b < 128 for b in _r20.stdout),
    repr(_r20.stdout[:120]),
)

# --- v1.6.6 (CI run #31): exe dang cua so -> sys.stdin/stdout = None ---
import app.google_browser as _gb21  # noqa: E402

_saved21 = (sys.stdin, sys.stdout)
# realpc2 (Windows): khi sys.stdin/stdout = None, _win_std_stream() lay handle
# THAT cua tien trinh test (bi chuyen huong ra file) -> co kenh -> session None
# -> AttributeError. Gia lap dung exe cua so (khong co handle) tren MOI OS.
_saved21w = _gb21._win_std_stream
try:
    sys.stdin, sys.stdout = None, None
    _gb21._win_std_stream = lambda _name: None
    _i21, _o21 = _gb21._worker_streams()
    _rc21 = _gb21._worker_main(session_factory=lambda: None)
finally:
    sys.stdin, sys.stdout = _saved21
    _gb21._win_std_stream = _saved21w
check(
    "v1.6.6: stdout=None (exe cua so, khong phai Windows) -> khong co kenh, tra None",
    _i21 is None and _o21 is None,
    f"{_i21!r} {_o21!r}",
)
check(
    "v1.6.6: worker khong co kenh -> exit 2 ro rang (khong im lang exit 0)",
    _rc21 == 2,
    f"rc={_rc21}",
)
import io as _io21  # noqa: E402

_s21 = _io21.StringIO()
check(
    "v1.6.6: stream truyen vao duoc giu nguyen (khong thay bang handle Win32)",
    _gb21._worker_streams(_io21.StringIO("x"), _s21)[1] is _s21,
)
_src21 = open(_gb21.__file__, encoding="utf-8").read()
check(
    "v1.6.6: duong Windows mo lai handle ke thua (GetStdHandle + open_osfhandle)",
    "GetStdHandle" in _src21 and "open_osfhandle" in _src21 and "closefd=False" in _src21,
)

# --- v1.6.6 (CI run #38, fix38): kenh rieng co xac thuc + file trace ---
# Exe cua so thoat 0 ma khong tra JSON nao qua stdin/stdout (run #31 va
# #38). Worker that tu nay noi qua multiprocessing.connection (named pipe
# tren Windows, Unix socket o day), khong dung handle chuan. Cac check duoi
# chay worker THAT (_worker_main) trong tien trinh con voi session gia.
import re as _re22  # noqa: E402
import subprocess as _sp22  # noqa: E402

import app.google_browser as _gb22  # noqa: E402

_dir22 = tempfile.mkdtemp(prefix="gb22_")
_root22 = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _script22(name, body):
    path = os.path.join(_dir22, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"import os, sys, time\nsys.path.insert(0, {_root22!r})\n" + body)
    return path


_fake22 = _script22(
    "fake_conn_worker.py",
    """
# Rac ra stdout/stderr TRUOC khi noi kenh: kenh conn khong duoc bi anh huong.
try:
    print("noise-before-channel", flush=True)
except Exception:
    pass
from app import google_browser as gb


class FakeSession:
    def start(self):
        pass

    def run(self, on_ready):
        on_ready()

    def translate(self, text, src, dst, timeout=600):
        return "[" + dst + "] " + text

    def close(self):
        pass


sys.exit(gb._worker_main(session_factory=FakeSession))
""",
)
_trace22 = os.path.join(_dir22, "trace.log")
_old_env22 = os.environ.get(_gb22.TRACE_ENV)
os.environ[_gb22.TRACE_ENV] = _trace22
_w22 = GoogleBrowserWorker(cmd=[sys.executable, _fake22], transport="conn", spawn_timeout=15)
_err22 = None
_tr22 = None
_rc22 = None
try:
    _w22.start()
    _tr22 = _w22.translate("Tim bơm máu — été 中文", "en", "vi", timeout=5, wait_timeout=10)
except Exception as _e:  # noqa
    _err22 = repr(_e)
finally:
    _proc22 = _w22._proc
    _w22.close()
    _rc22 = _proc22.returncode if _proc22 is not None else None
check("fix38: kenh conn - worker that ping + dich qua named pipe/unix socket", _err22 is None, _err22 or "")
check(
    "fix38: kenh conn - chu co dau/CJK ve nguyen ven (JSON ASCII)",
    _tr22 == "[vi] Tim bơm máu — été 中文",
    repr(_tr22),
)
check("fix38: kenh conn - close -> worker thoat 0", _rc22 == 0, f"rc={_rc22}")
_tlines22 = []
try:
    with open(_trace22, encoding="ascii") as _f:
        _tlines22 = [json.loads(x) for x in _f if x.strip()]
except Exception as _e:  # noqa
    _tlines22 = []
_stages22 = [(d.get("role"), d.get("stage")) for d in _tlines22]
_want22 = [
    ("client", "spawn"),
    ("worker", "start"),
    ("worker", "channel"),
    ("client", "accepted"),
    ("worker", "read"),
    ("worker", "sent"),
    ("client", "ping_reply"),
    ("worker", "exit"),
    ("client", "closed"),
]
check(
    "fix38: trace ghi du cac buoc (spawn/start/channel/read/sent/exit/closed)",
    all(w in _stages22 for w in _want22),
    str([w for w in _want22 if w not in _stages22]),
)
check(
    "fix38: trace ghi ma thoat cua worker",
    any(d.get("stage") == "exit" and d.get("rc") == 0 for d in _tlines22),
)
_raw22 = open(_trace22, encoding="ascii").read() if os.path.exists(_trace22) else ""
check(
    "fix38: trace KHONG lo khoa xac thuc / noi dung dich (chi ASCII, khong co hex 64)",
    _raw22 != "" and not _re22.search(r"[0-9a-f]{64}", _raw22) and "Tim b" not in _raw22,
)
check(
    "fix38: trace chi do dai, khong noi dung; kenh ghi la conn",
    any(d.get("stage") == "channel" and d.get("kind") == "conn" for d in _tlines22),
)

# Worker chet ngay (vd exe hong / thieu DLL) -> Unavailable NHANH, ro ma thoat.
_dead22 = _script22("dead_worker.py", "sys.exit(3)\n")
_t0 = time.time()
_e22 = None
try:
    GoogleBrowserWorker(cmd=[sys.executable, _dead22], transport="conn", spawn_timeout=15).start()
except GoogleBrowserUnavailableError as _e:
    _e22 = str(_e)
_dt22 = time.time() - _t0
check(
    "fix38: worker chet truoc khi noi kenh -> Unavailable 'thoat som (ma thoat 3)' nhanh",
    _e22 is not None and "thoat som" in _e22 and "3" in _e22 and _dt22 < 8,
    f"{_e22!r} {_dt22:.1f}s",
)

# Worker treo khong bao gio noi kenh -> timeout dung spawn_timeout, khong treo.
_hang22 = _script22("hang_worker.py", "time.sleep(60)\n")
_t0 = time.time()
_e22 = None
_wh22 = GoogleBrowserWorker(cmd=[sys.executable, _hang22], transport="conn", spawn_timeout=2)
try:
    _wh22.start()
except GoogleBrowserUnavailableError as _e:
    _e22 = str(_e)
_dt22 = time.time() - _t0
check(
    "fix38: worker khong noi kenh -> Unavailable timeout ~spawn_timeout, khong treo",
    _e22 is not None and "timeout" in _e22 and _dt22 < 10 and _wh22._proc is None,
    f"{_e22!r} {_dt22:.1f}s",
)

# Sai khoa -> worker tu choi (AuthenticationError), thoat 2, client Unavailable.
_bad22 = _script22(
    "badkey_worker.py",
    "os.environ['SACHDICH_WORKER_KEY'] = '00' * 32\n"
    "from app import google_browser as gb\n"
    "sys.exit(gb._worker_main(session_factory=lambda: None))\n",
)
open(_trace22, "w").close()
_e22 = None
try:
    GoogleBrowserWorker(cmd=[sys.executable, _bad22], transport="conn", spawn_timeout=5).start()
except GoogleBrowserUnavailableError as _e:
    _e22 = str(_e)
# Client bao Unavailable NGAY khi bat tay loi; worker ghi trace channel_failed
# + rc 2 ngay sau do (tien trinh rieng) -> cho toi 10s (may ban: test tung doc
# trace truoc khi worker kip ghi - loi dua thoi gian cua test, khong phai app).
_dl22 = time.time() + 10
while True:
    _tb22 = open(_trace22, encoding="ascii").read()
    if ("channel_failed" in _tb22 and '"rc": 2' in _tb22) or time.time() > _dl22:
        break
    time.sleep(0.1)
check(
    "fix38: sai khoa kenh -> worker tu choi (rc 2), client Unavailable, trace ghi channel_failed",
    _e22 is not None and "channel_failed" in _tb22 and '"rc": 2' in _tb22,
    f"{_e22!r}",
)

# Worker co --channel nhung thieu khoa -> rc 2 (khong lang le chuyen sang stdio).
_env22 = dict(os.environ)
_env22.pop("SACHDICH_WORKER_KEY", None)
_p22 = _sp22.run(
    [sys.executable, "-m", "app.google_browser", "--channel", "conn:AF_UNIX:/nonexistent/x"],
    cwd=_root22,
    env=_env22,
    stdin=_sp22.DEVNULL,
    capture_output=True,
    timeout=60,
)
check("fix38: --channel thieu khoa -> exit 2", _p22.returncode == 2, f"rc={_p22.returncode}")
check(
    "fix38: --channel spec sai -> exit 2",
    _gb22._worker_main(argv=["--channel", "bogus"]) == 2,
)
check(
    "fix38: doc --channel tu argv (2 dang)",
    _gb22._parse_channel_arg(["--google-browser-worker", "--channel", "conn:AF_PIPE:\\\\.\\pipe\\x"])
    == "conn:AF_PIPE:\\\\.\\pipe\\x"
    and _gb22._parse_channel_arg(["--channel=conn:AF_UNIX:/a"]) == "conn:AF_UNIX:/a"
    and _gb22._parse_channel_arg(["--google-browser-worker"]) is None,
)
check(
    "fix38: app that (cmd=None) mac dinh kenh conn; cmd rieng mac dinh stdio (tuong thich)",
    GoogleBrowserWorker().transport == "conn"
    and GoogleBrowserWorker(cmd=["x"]).transport == "stdio"
    and GoogleBrowserWorker(cmd=["x"], transport="conn").transport == "conn",
)

# Kenh stdio cu van ghi trace (de lan CI toi phan biet: worker co doc duoc
# ping khong / da ghi pong chua).
open(_trace22, "w").close()


class _Fs22:
    def start(self):
        pass

    def run(self, on_ready):
        on_ready()

    def close(self):
        pass


_out22 = io.StringIO()
_rcs22 = _gb22._worker_main(
    session_factory=_Fs22, stdin=io.StringIO('{"cmd": "ping"}\n'), stdout=_out22
)
_ts22 = [json.loads(x) for x in open(_trace22, encoding="ascii") if x.strip()]
_st22 = [d.get("stage") for d in _ts22]
check(
    "fix38: kenh stdio cu - trace ghi channel=stdio, read ping, sent ok, input_closed, exit 0",
    _rcs22 == 0
    and '"pong"' in _out22.getvalue()
    and any(d.get("stage") == "channel" and d.get("kind") == "stdio" for d in _ts22)
    and all(s in _st22 for s in ("read", "sent", "input_closed", "exit")),
    str(_st22),
)
if _old_env22 is None:
    os.environ.pop(_gb22.TRACE_ENV, None)
else:
    os.environ[_gb22.TRACE_ENV] = _old_env22
# Khong dat bien moi truong -> khong ghi gi.
_sz22 = os.path.getsize(_trace22)
_gb22._trace("worker", "x")
check(
    "fix38: khong dat SACHDICH_WORKER_TRACE -> khong ghi trace",
    os.environ.get(_gb22.TRACE_ENV) is None and os.path.getsize(_trace22) == _sz22,
)

print()
if SKIPPED:
    print(f"SKIP {len(SKIPPED)}: {SKIPPED}")
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
