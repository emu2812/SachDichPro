"""fix45 - port VI-Translate OutageBackoff + ProfileLock: kiem chung.

Chay:  python tests/test_vi_backoff_lock.py   (khong mang, khong trinh duyet
that; dong ho/sleep gia cho phan backoff; 2+ tien trinh that cho ProfileLock).

A. OutageBackoff (lich VI 5 -> 10 -> 20 -> 40 -> 60 s, kien nhan 120 s).
B. Translator, duong requests: mat mang N lan roi co mang -> cho dung lich,
   MOI doan dich bang Google, so request bi chan tren, khong cooldown, khong
   chuyen dich vu; trang thai cho user (vi/en/fr).
C. Mat mang qua 120 s -> doan KHONG bi bo/khong loi: sang dich vu ke tiep,
   doan sau khong goi Google (chi 1 lan thu moi luot cho), co mang lai -> Google.
D. 429 / CAPTCHA -> duong chan/xac minh (cooldown), KHONG vao backoff.
E. Duong trinh duyet: GoogleNetworkError -> cho + gui lai, cua so khong bi
   dong/danh dau hong; timeout xac minh 600 s -> van la RateLimited.
F. GoogleBrowserSession: trang loi mang -> tai lai theo lich VI; trong lop
   backoff chi xac nhan 10 s; worker JSON-lines bao status 'network'.
G. Lay truoc ca trang (batch) gap mat mang -> khong cho trong lo, duong tung
   dong cho + dich du.
H. ProfileLock: 2 tien trinh, khoa cu (PID chet) lay lai, nha khi thoat.
I. DedicatedProfileDriver: app thu 2 NOI VAO trinh duyet dang chay (tab
   rieng) hoac CHO, khong bao gio mo trinh duyet thu 2 tren cung ho so.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import requests  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app import google_batch as GBt  # noqa: E402
from app import google_browser as GB  # noqa: E402
from app import system_browser as SB  # noqa: E402
from app import translator as T  # noqa: E402
from app import warn_i18n  # noqa: E402
from app.error_codes import GoogleVerificationNeeded  # noqa: E402
from app.profile_lock import ProfileLock, read_owner  # noqa: E402

# Chu CHI tieng Viet moi co (tieng Phap cung dung a/e/e/e/a/o/u/c co dau).
_VI_CHARS = set("ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịĩọỏốồổỗộớờởỡợụủũứừửữựỳỵỷỹĂĐƠƯ")


def has_vi(s):
    return any(c in _VI_CHARS for c in s)


# ---------------------------------------------------------------- A. OutageBackoff


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def time(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


c = Clock()
ob = GBt.OutageBackoff(clock=c.time, sleep=c.sleep)
fails = {"n": 4}
sent = []


def attempt():
    sent.append(c.t)
    if fails["n"] > 0:
        fails["n"] -= 1
        raise requests.ConnectionError("Failed to establish a new connection")
    return "OK"


out = GBt.call_through_outage(attempt, ob)
check("A1 mat mang 4 lan roi co mang -> tra ket qua, CUNG doan", out == "OK")
check("A2 lich cho dung VI: 5, 10, 20, 40 s", c.slept == [5.0, 10.0, 20.0, 40.0], str(c.slept))
check("A3 so request = 4 loi + 1 thanh cong = 5 (bi chan tren)", len(sent) == 5, str(len(sent)))
check("A4 thanh cong -> het su co, pause ve 5 s", not ob.in_outage and ob._pause == 5.0)

c = Clock()
ob = GBt.OutageBackoff(clock=c.time, sleep=c.sleep)
sent = []


def always_down():
    sent.append(c.t)
    raise requests.Timeout("read timed out")


try:
    GBt.call_through_outage(always_down, ob)
    exhausted = False
except GBt.GoogleOutageError:
    exhausted = True
check("A5 mat mang lien tuc -> GoogleOutageError sau kien nhan 120 s", exhausted, str(c.slept))
check("A6 lich 5,10,20,40,60 roi 1 lan thu", c.slept == [5.0, 10.0, 20.0, 40.0, 60.0] and len(sent) == 6,
      f"{c.slept} req={len(sent)}")
check("A7 tong cho >= 120 s (khong bo cuoc som hon VI)", sum(c.slept) >= ob.PATIENCE, str(sum(c.slept)))
n0 = len(sent)
try:
    GBt.call_through_outage(always_down, ob)
    refused = False
except GBt.GoogleOutageError:
    refused = True
check("A8 doan tiep theo trong luot cho -> tu choi NGAY, KHONG gui request", refused and len(sent) == n0)
c.t += 61
try:
    GBt.call_through_outage(always_down, ob)
except GBt.GoogleOutageError:
    pass
check("A9 het luot cho 60 s -> dung 1 request kiem tra", len(sent) == n0 + 1, str(len(sent) - n0))
c.t += 61
out = GBt.call_through_outage(lambda: "BACK", ob)
check("A10 co mang lai -> request kiem tra thanh cong, het su co", out == "BACK" and not ob.in_outage)

# 5xx = outage; 4xx / 429 / CAPTCHA = khong
check("A11 HTTP 503 la mat dich vu (outage)", GBt.is_transient_outage(RuntimeError("Google trả HTTP 503")))
check("A12 HTTP 400 KHONG la outage", not GBt.is_transient_outage(RuntimeError("Google trả HTTP 400")))
check("A13 429 KHONG la outage", not GBt.is_transient_outage(T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")))
check("A14 CAPTCHA KHONG la outage", not GBt.is_transient_outage(GoogleVerificationNeeded("captcha")))
check("A15 trinh duyet hong KHONG la outage", not GBt.is_transient_outage(GB.GoogleBrowserUnavailableError("x")))
check("A16 trang loi mang trong trinh duyet la outage", GBt.is_transient_outage(GB.GoogleNetworkError(waited=10)))

# 2 luong cung gap 1 su co: chi pause 1 lan (bo dem _failures cua VI)
c = Clock()
ob = GBt.OutageBackoff(clock=c.time, sleep=c.sleep)
s1 = ob.before_request()
s2 = ob.before_request()
ob.failed(s1, GBt.GoogleOutageError("x"))
ob.failed(s2, GBt.GoogleOutageError("x"))
check("A17 2 request cung luc cung loi -> chi 1 lan pause (khong nhan doi)", ob._failures == 1 and ob._pause == 10.0)

# ---------------------------------------------------------------- B. Translator, duong requests

LIBRE_URL = "https://libre.tu-host.local"
SRC = [f"The patient received {i + 1} doses of amoxicillin on day {i + 2}." for i in range(10)]


def mk_tr():
    tr = T.Translator({"translate_delay": 0, "translate_provider": "google", "libretranslate_url": LIBRE_URL, "google_batch": False,
                       "translate_mode": "online_ask_offline", "online_only": False, "offline_only": False,
                       "offline_fallback_policy": "offline"},
                      tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._browser_unavailable = True  # duong requests
    tr._skip_argos = False  # UIC: dich vu ke tiep = offline (gia lap)
    return tr


class Net:
    def __init__(self, fail=0, kind="conn"):
        self.fail = fail
        self.kind = kind
        self.calls = 0

    def __call__(self, text, src, dst):
        self.calls += 1
        if self.fail == -1 or self.fail > 0:
            if self.fail > 0:
                self.fail -= 1
            if self.kind == "conn":
                raise requests.ConnectionError("HTTPSConnectionPool: Failed to resolve 'translate.google.com'")
            if self.kind == "503":
                raise RuntimeError("Google trả HTTP 503")
            if self.kind == "429":
                raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
            if self.kind == "captcha":
                raise GoogleVerificationNeeded("Google yêu cầu xác minh (CAPTCHA)",
                                               verification_url="https://translate.google.com/m?q=x")
        return "Bệnh nhân [G] " + text


mm_calls = []
# N4 (2026-11-24): MyMemory bo han - "dich vu ke tiep" trong cac test nay la
# LibreTranslate (URL user tu cau hinh); ten bien mm_* giu de diff gon.


def fake_mm(text, src, dst, terms=None):
    mm_calls.append(text)
    return "Bệnh nhân [MM] " + text


def _libre_trip(*a, **k):
    raise AssertionError("TRIPWIRE: LibreTranslate da an - khong duoc goi")


@contextlib.contextmanager
def _next_svc():
    """UIC: LibreTranslate da AN HOAN TOAN (online chi Google) -> 'dich vu ke
    tiep' = Dich offline (gia lap fake_mm) o che do (2) + chinh sach offline."""
    with patch.object(T, "_argos_translate", fake_mm), \
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
            patch.object(T, "_libre_translate", _libre_trip):
        yield


slept = []
notices_seen = []


def rec_sleep(tr):
    def _s(d):
        slept.append(round(d, 2))
        notices_seen.append(tr.outage_notice)
    return _s


tr = mk_tr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
notices_seen.clear()
net = Net(fail=3, kind="conn")
mm_calls.clear()
with patch.object(T, "_google_translate_once", net), _next_svc():
    outs = [tr.translate_raw(s, "en", "vi") for s in SRC]
check("B1 mat mang 3 lan -> 10/10 doan dich bang GOOGLE (khong bo doan nao)",
      all(o.startswith("Bệnh nhân [G] ") for o in outs) and len(outs) == 10, str(outs[:1]))
check("B2 lich cho 5, 10, 20 s", slept == [5.0, 10.0, 20.0], str(slept))
check("B3 so request Google = 3 loi + 10 = 13", net.calls == 13, str(net.calls))
check("B4 khong chuyen sang dich vu ke tiep trong luc cho (chat luong uu tien)", mm_calls == [], str(len(mm_calls)))
check("B5 mat mang KHONG ghi cooldown Google (khac voi bi chan)", not tr.cooldown.is_blocked("google"))
check("B6 trong luc cho co thong bao cho user (tieng Viet)",
      all(n and "Mất kết nối tới Google Dịch" in n for n in notices_seen), str(notices_seen[:1]))
check("B7 co mang lai -> bo thong bao cho, ghi 'da ket noi lai'",
      tr.outage_notice is None and "kết nối lại" in tr.provider_notices.get("google", ""),
      repr(tr.provider_notices.get("google")))
_w = notices_seen[0] or ""
_en, _fr = warn_i18n.render(_w, "en"), warn_i18n.render(_w, "fr")
check("B8 thong bao hien duoc en/fr (khong con chu Viet)", _en != _w and _fr != _w and not has_vi(_en) and not has_vi(_fr),
      f"{_en!r} | {_fr!r}")
check("B9 bao cao ghi su co (stats errors)", any("Mất kết nối tới Google Dịch" in e for e in tr.stats["errors"]))

# HTTP 503 x2 -> cho 5, 10
tr = mk_tr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
net = Net(fail=2, kind="503")
with patch.object(T, "_google_translate_once", net), _next_svc():
    o = tr.translate_raw(SRC[0], "en", "vi")
check("B10 Google HTTP 503 x2 -> cho 5, 10 s roi Google dich", o.startswith("Bệnh nhân [G]") and slept == [5.0, 10.0],
      f"{slept} {o[:20]!r}")

# translate_paragraph (TM, bao ve thuat ngu) cung qua duong nay
tr = mk_tr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
net = Net(fail=2, kind="conn")
with patch.object(T, "_google_translate_once", net), _next_svc():
    outs = [tr.translate_paragraph(s, "en", "vi") for s in SRC[:4]]
check("B11 translate_paragraph: 4/4 doan co ban dich Google sau khi mat mang",
      all("[G]" in o for o in outs) and slept == [5.0, 10.0], f"{slept} {[o[:16] for o in outs]}")

# ---------------------------------------------------------------- C. qua kien nhan
tr = mk_tr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
mm_calls.clear()
net = Net(fail=-1, kind="conn")
with patch.object(T, "_google_translate_once", net), _next_svc(), \
        patch.object(T.time, "sleep", lambda s: None):
    o1 = tr.translate_raw(SRC[0], "en", "vi")
    g_after_first = net.calls
    o_rest = [tr.translate_raw(s, "en", "vi") for s in SRC[1:5]]
    g_after_rest = net.calls
    notice_exh = tr.outage_notice
    GBt.GOOGLE_OUTAGE._skew += 61
    net.fail = 0  # co mang lai
    o_back = tr.translate_raw(SRC[5], "en", "vi")
check("C1 mat mang > 120 s: doan KHONG bi loi/bo - dich bang dich vu ke tiep",
      o1.startswith("Bệnh nhân [MM]") and all(x.startswith("Bệnh nhân [MM]") for x in o_rest), o1[:20])
check("C2 da cho dung lich 5,10,20,40,60 truoc khi chuyen", slept == [5.0, 10.0, 20.0, 40.0, 60.0], str(slept))
check("C3 cac doan sau trong luot cho: KHONG goi Google (0 request)", g_after_rest == g_after_first,
      f"{g_after_first}->{g_after_rest}")
check("C4 thong bao 'tam dich bang dich vu ke tiep, tu thu lai Google'",
      bool(notice_exh) and "mất kết nối hơn 120 giây" in notice_exh, repr(notice_exh))
check("C5 khong ghi cooldown Google khi mat mang", not tr.cooldown.is_blocked("google"))
check("C6 het luot cho + co mang -> Google dich lai ngay", o_back.startswith("Bệnh nhân [G]"), o_back[:20])
_ex = warn_i18n.render(notice_exh or "", "en")
check("C7 thong bao chuyen dich vu co ban en", not has_vi(_ex) and "unreachable" in _ex, _ex)

# ---------------------------------------------------------------- D. 429 / CAPTCHA khong vao backoff
for kind, label in (("429", "D1 429"), ("captcha", "D2 CAPTCHA")):
    tr = mk_tr()
    GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
    slept.clear()
    net = Net(fail=1, kind=kind)
    with patch.object(T, "_google_translate_once", net), _next_svc():
        o = tr.translate_raw(SRC[0], "en", "vi")
    check(f"{label} -> khong cho backoff, 1 request, cooldown Google (duong chan)",
          slept == [] and net.calls == 1 and tr.cooldown.is_blocked("google") and not GBt.GOOGLE_OUTAGE.in_outage,
          f"slept={slept} calls={net.calls}")
    if kind == "captcha":
        check("D3 CAPTCHA -> URL xac minh dat san cho GUI", bool(tr.last_verification_url))
    if kind == "429":
        check("D4 429 -> cooldown >= 600 s (khong yeu hon VI NetworkBlock)",
              tr.cooldown.remaining("google") >= 599, str(tr.cooldown.remaining("google")))

# ---------------------------------------------------------------- E. duong trinh duyet


class Worker:
    instances = []
    plan = []

    def __init__(self, on_verification_needed=None):
        Worker.instances.append(self)
        self.closed = False
        self.calls = 0

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        self.calls += 1
        step = Worker.plan.pop(0) if Worker.plan else "ok"
        if step == "net":
            raise GB.GoogleNetworkError(waited=10.0)
        if step == "timeout":
            raise GB.GoogleBrowserTimeoutError("het 600s")
        return "Bệnh nhân [BR] " + text

    def is_open(self):
        return not self.closed

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        self.closed = True


def mk_btr():
    tr = T.Translator({"translate_delay": 0, "translate_provider": "google", "libretranslate_url": LIBRE_URL, "google_batch": False,
                       "translate_mode": "online_ask_offline", "online_only": False, "offline_only": False,
                       "offline_fallback_policy": "offline"},
                      tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                      browser_client_factory=Worker)
    tr._browser_unavailable = False
    tr._skip_argos = False  # UIC: dich vu ke tiep = offline (gia lap)
    return tr


tr = mk_btr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
Worker.instances, Worker.plan = [], ["net", "net"]
with _next_svc():
    outs = [tr.translate_raw(s, "en", "vi") for s in SRC[:3]]
w = Worker.instances[0] if Worker.instances else None
check("E1 cua so Google mat mang x2 -> cho 5, 10 s roi dich tiep CUNG doan",
      all(o.startswith("Bệnh nhân [BR]") for o in outs) and slept == [5.0, 10.0], f"{slept} {outs[0][:18]!r}")
check("E2 mat mang KHONG dong / KHONG mo cua so thu 2 / KHONG danh dau trinh duyet hong",
      len(Worker.instances) == 1 and not w.closed and not tr._browser_unavailable
      and not getattr(tr, "_browser_reopen_pending", False), f"inst={len(Worker.instances)}")
check("E3 so lan gui = 2 loi + 3 doan", w.calls == 5, str(w.calls))
tr = mk_btr()
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
Worker.instances, Worker.plan = [], ["timeout"]
with _next_svc():
    o = tr.translate_raw(SRC[0], "en", "vi")
check("E4 het 600 s cho xac minh -> duong chan (chan TRONG BO NHO cua phien trinh duyet, khong ghi dia - VI NetworkBlock() rieng), KHONG backoff",
      slept == [] and tr.browser_block.is_blocked("google") and not tr.cooldown.is_blocked("google")
      and o.startswith("Bệnh nhân [MM]"), f"{slept} {o[:18]!r}")

# ---------------------------------------------------------------- F. GoogleBrowserSession + worker


class NetDriver(GB.WebViewDriver):
    requires_main_thread_loop = False

    def __init__(self, clock, offline_until=None):
        self.clock = clock
        self.offline_until = offline_until  # None = mat mang mai
        self.url = ""
        self.loads = []

    def create(self, title, url):
        pass

    def start_loop(self, on_ready=None):
        if on_ready:
            on_ready()

    def load_url(self, url):
        self.url = url
        self.loads.append(self.clock.t)

    def evaluate_js(self, script):
        if self.offline_until is None or self.clock.t < self.offline_until:
            return {"url": "chrome-error://chromewebdata/", "result": None,
                    "body": "This site can't be reached ERR_INTERNET_DISCONNECTED"}
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(self.url).query).get("q", [""])[0]
        return {"url": self.url, "result": f"Xin chào [{q}]", "body": ""}

    def show(self):
        pass

    def hide(self):
        pass

    def destroy(self):
        pass

    def is_alive(self):
        return True


c = Clock()
drv = NetDriver(c)
sess = GB.GoogleBrowserSession(driver=drv, poll_interval=0.5, time_func=c.time, sleep_func=c.sleep)
sess.start()
t0 = c.t
try:
    sess.translate("Hello", "en", "vi", timeout=600)
    err = None
except GB.GoogleNetworkError as e:
    err = e
rel = [round(x - t0, 1) for x in drv.loads]
check("F1 goi truc tiep: mat mang -> cho toi 120 s (VI PATIENCE) roi GoogleNetworkError",
      err is not None and err.waited >= 120 and c.t - t0 < 125, f"waited={getattr(err, 'waited', None)}")
gaps = [round(b - a, 1) for a, b in zip(rel[1:], rel[2:])]
check("F2 tai lai cung URL theo lich VI: ngay khi thay loi, roi cach 5, 10, 20, 40 s (khong tai lien tuc)",
      rel[:2] == [0.0, 0.0] and gaps == [5.0, 10.0, 20.0, 40.0], f"{rel} gaps={gaps}")
c = Clock()
drv = NetDriver(c, offline_until=c.t + 30)
sess = GB.GoogleBrowserSession(driver=drv, poll_interval=0.5, time_func=c.time, sleep_func=c.sleep)
sess.start()
out = sess.translate("Hello", "en", "vi", timeout=600)
check("F3 mang tro lai sau 30 s -> CUNG cua so tra ket qua", out == "Xin chào [Hello]", repr(out))
c = Clock()
drv = NetDriver(c)
sess = GB.GoogleBrowserSession(driver=drv, poll_interval=0.5, time_func=c.time, sleep_func=c.sleep)
sess.start()
t0 = c.t
ob = GBt.OutageBackoff(clock=c.time, sleep=c.sleep)
try:
    GBt.call_through_outage(lambda: sess.translate("Hello", "en", "vi", timeout=600), ob)
except GBt.GoogleOutageError:
    pass
check("F4 trong lop backoff: trang chi xac nhan ~10 s/lan, tong van >= 120 s roi moi bo",
      ob.exhausted and 120 <= c.t - t0 < 260, f"{c.t - t0:.0f}s")

# worker JSON-lines: status network + net_wait
c = Clock()
wdrv = NetDriver(c)
wsess = GB.GoogleBrowserSession(driver=wdrv, poll_interval=0.5, time_func=c.time, sleep_func=c.sleep)
inp = io.StringIO(json.dumps({"cmd": "translate", "text": "Hi", "src": "en", "dst": "vi", "net_wait": 10})
                  + "\n" + json.dumps({"cmd": "close"}) + "\n")
outp = io.StringIO()
GB._worker_main(session_factory=lambda: wsess, stdin=inp, stdout=outp)
lines = [json.loads(x) for x in outp.getvalue().strip().split("\n") if x.strip()]
check("F5 worker: mat mang -> {'status': 'network', waited} (KHONG phai 'error' = trinh duyet hong)",
      bool(lines) and lines[0].get("status") == "network" and 10 <= float(lines[0].get("waited", 0)) < 12, str(lines[:1]))

gw = GB.GoogleBrowserWorker(cmd=["x"])


class _FP:
    def poll(self):
        return None


gw._proc = _FP()
sent_cmds = []


def _gw_send(obj):
    sent_cmds.append(obj)
    gw._responses.put({"status": "network", "error": "x", "waited": 10.0})


gw._send = _gw_send
ob = GBt.OutageBackoff(clock=c.time, sleep=c.sleep)
try:
    GBt.call_through_outage(lambda: gw.translate("Hi", "en", "vi", timeout=600), ob)
except GBt.GoogleOutageError:
    pass
check("F6 app <- worker 'network' -> GoogleNetworkError -> backoff (khong Unavailable)",
      ob.exhausted and len(sent_cmds) >= 5, str(len(sent_cmds)))
check("F7 lenh gui worker trong lop backoff co net_wait=10 (worker chi xac nhan)",
      all(cmd.get("net_wait") == GB.NETWORK_CONFIRM_WAIT for cmd in sent_cmds))

# ---------------------------------------------------------------- G. lay truoc ca trang khi mat mang
tr = T.Translator({"translate_delay": 0, "translate_provider": "google", "libretranslate_url": LIBRE_URL, "google_batch": True},
                  tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                  browser_client_factory=Worker)
tr._browser_unavailable = False
tr._skip_argos = True
tr._google_batcher = GBt.GoogleBatcher(send=None, pace=GBt.RequestPace(sleep=lambda _s: None))
GBt.GOOGLE_OUTAGE._sleep = rec_sleep(tr)
slept.clear()
Worker.instances, Worker.plan = [], ["net"]
page = SRC[:6]
with _next_svc():
    got = T.Translator.prefetch_google(tr, page, "en", "vi")
    outs = [tr.translate_paragraph(p, "en", "vi") for p in page]
check("G1 lo ca trang gap mat mang -> lo dung NGAY (khong cho trong lo)", got == 0, str(got))
# PC 2026-12-10 (SD_R9): do bang dong ho THAT -> 4.98 s khi duong loi mang ton them ~20 ms truoc khi cho; y nghia = 1 lan cho ~5 s
check("G2 duong tung dong cho 5 s roi 6/6 doan dich Google", len(slept) == 1 and 4.9 <= slept[0] <= 5.0 and all("[BR]" in o for o in outs),
      f"{slept} {[o[:14] for o in outs]}")

GBt.GOOGLE_OUTAGE._sleep = (lambda s: time.sleep(s))
GBt.GOOGLE_OUTAGE.reset()

# ---------------------------------------------------------------- H. ProfileLock (2 tien trinh)
OWNER = os.path.join(HERE, "vi_lock_owner.py")


def spawn(mode, prof):
    p = subprocess.Popen([sys.executable, OWNER, mode, prof], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    line = p.stdout.readline().strip()
    # realpc D8: tren Windows sys.executable cua venv la LAUNCHER -> p.pid la
    # launcher, python that la tien trinh con. Lay PID do CHINH tien trinh chu tu
    # in ra ("LOCKED <pid>") - day moi la PID ghi trong file khoa.
    parts = line.split()
    p.owner_pid = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else p.pid
    return p, line


def crash(p):
    """Giet CUNG (mo phong crash) - chay ca Windows (khong co signal.SIGKILL)."""
    sig = getattr(signal, "SIGKILL", None)
    if p.owner_pid != p.pid:
        try:  # Windows: os.kill = TerminateProcess tren python that
            os.kill(p.owner_pid, sig if sig is not None else signal.SIGTERM)
        except OSError:
            pass
    p.kill()  # Linux: SIGKILL; Windows: TerminateProcess


prof = tempfile.mkdtemp(prefix="sd lock ")
pa, la = spawn("lock", prof)
check("H1 tien trinh A lay khoa ho so", la.startswith("LOCKED"), la)
check("H2 tien trinh B (test) KHONG lay duoc khoa khi A song", ProfileLock.try_acquire(prof) is None)
own = read_owner(prof)
check("H3 file khoa ghi PID chu", own is not None and own[0] == pa.owner_pid,
      f"{own} vs {pa.owner_pid} (Popen {pa.pid})")
crash(pa)
pa.wait(10)
# R2: KHONG thu lai trong test - app (ProfileLock.try_acquire) tu thu lai toi
# ~2 s khi PID chu da chet (Windows nha khoa vung byte bat dong bo, realpc2
# lockdiag.log). Test nay do DUNG hanh vi app goi 1 lan.
lk = ProfileLock.try_acquire(prof)
check("H4 A bi kill (crash) -> khoa cu duoc lay lai ngay", lk is not None)
check("H5 nhan ra khoa cu cua PID da chet", lk is not None and lk.stale_pid == pa.owner_pid, str(getattr(lk, "stale_pid", None)))
check("H6 cung tien trinh, handle thu 2 cung bi tu choi", ProfileLock.try_acquire(prof) is None)
if lk is not None:
    lk.close()
pc, lc = spawn("lock_exit", prof)
pc.wait(10)
lk2 = ProfileLock.try_acquire(prof)
check("H7 A thoat (khong goi close) -> OS nha khoa, B lay duoc", lc.startswith("LOCKED") and lk2 is not None)
lk2.close()
lk3 = ProfileLock.try_acquire(prof)
check("H8 close() nha khoa ngay", lk3 is not None)
lk3.close()

# ---------------------------------------------------------------- I. DedicatedProfileDriver 2 instance
launched = []


def no_launch(args, **kw):
    launched.append(args)
    raise AssertionError("KHONG duoc mo trinh duyet thu 2")


prof = tempfile.mkdtemp(prefix="sd prof2 ")
po, lo = spawn("driver", prof)
check("I1 app A mo trinh duyet ho so rieng", lo.startswith("READY") and lo.split()[-1] == "1", lo)
owner_target = lo.split()[1] if lo.startswith("READY") else ""
drv2 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=no_launch, start_timeout=10)
cli2 = SB.SystemBrowserClient(drv2, label="Fake Chrome")
try:
    cli2.start()
    o2 = cli2.translate("second app", "en", "vi", timeout=30)
except Exception as e:  # noqa: BLE001
    o2 = repr(e)
check("I2 app B: NOI VAO trinh duyet cua A, khong mo cai thu 2", launched == [] and drv2.reattached and drv2.shared,
      f"launched={len(launched)} shared={drv2.shared}")
check("I3 app B dung TAB RIENG (khong tranh tab Google cua A)", drv2.target_id and drv2.target_id != owner_target,
      f"{drv2.target_id} vs {owner_target}")
check("I4 app B dich duoc qua trinh duyet cua A", o2 == "Xin chào [second app]", repr(o2))
check("I5 app B khong giu khoa ho so (A van la chu)", drv2.profile_lock is None)
cli2.close()
po.stdin.close()
po.wait(10)

prof = tempfile.mkdtemp(prefix="sd prof3 ")
po = subprocess.Popen([sys.executable, OWNER, "driver_slow", prof], stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
t_wait = time.time()
deadline = time.time() + 10
while read_owner(prof) is None and time.time() < deadline:
    time.sleep(0.05)
launched.clear()
drv3 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=no_launch, start_timeout=15)
cli3 = SB.SystemBrowserClient(drv3, label="Fake Chrome")
t_b = time.time()
try:
    cli3.start()
    o3 = cli3.translate("waited", "en", "vi", timeout=30)
except Exception as e:  # noqa: BLE001
    o3 = repr(e)
dt = time.time() - t_b
check("I6 A dang mo trinh duyet (chua co cong) -> B CHO roi noi vao, khong mo cai thu 2",
      launched == [] and o3 == "Xin chào [waited]" and dt >= 1.0, f"{o3!r} {dt:.1f}s launched={len(launched)}")
cli3.close()
po.stdin.close()
po.wait(10)

prof = tempfile.mkdtemp(prefix="sd prof4 ")
pq, lq = spawn("lock_then_quit", prof)
mine = []


def my_launch(args, **kw):
    mine.append(args)
    from fake_cdp import FakeCdpServer
    FakeCdpServer(mode="ok", user_data_dir=prof).start()

    class _P:
        def poll(self):
            return None
    return _P()


drv4 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=my_launch, start_timeout=15)
cli4 = SB.SystemBrowserClient(drv4, label="Fake Chrome")
t_b = time.time()
try:
    cli4.start()
    o4 = cli4.translate("owner gone", "en", "vi", timeout=30)
except Exception as e:  # noqa: BLE001
    o4 = repr(e)
check("I7 A giu khoa roi thoat khong mo trinh duyet -> B thanh chu, mo DUNG 1 trinh duyet",
      o4 == "Xin chao [owner gone]".replace("chao", "chào") and len(mine) == 1 and drv4.profile_lock is not None,
      f"{o4!r} launched={len(mine)} {time.time() - t_b:.1f}s")
cli4.close()
check("I8 dong client (thoat app) -> nha khoa ho so", drv4.profile_lock is None and ProfileLock.try_acquire(prof) is not None)
pq.wait(10)

prof = tempfile.mkdtemp(prefix="sd prof5 ")
pk, lk_ = spawn("lock", prof)
with open(os.path.join(prof, SB.DEVTOOLS_PORT_FILE), "w") as f:
    f.write("1\n/devtools/browser/dead\n")  # cong chet
crash(pk)
pk.wait(10)
mine = []
drv5 = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=my_launch, start_timeout=15)
cli5 = SB.SystemBrowserClient(drv5, label="Fake Chrome")
try:
    cli5.start()
    o5 = cli5.translate("after crash", "en", "vi", timeout=30)
except Exception as e:  # noqa: BLE001
    o5 = repr(e)
check("I9 app A crash (khoa + cong cu) -> B lay lai khoa cu, mo 1 trinh duyet moi, dich duoc",
      o5 == "Xin chào [after crash]" and len(mine) == 1 and drv5.profile_lock is not None
      and drv5.profile_lock.stale_pid == pk.owner_pid, f"{o5!r} launched={len(mine)}")
cli5.close()

src_pl = open(os.path.join(HERE, "..", "app", "profile_lock.py"), encoding="utf-8").read()
check("I10 Windows: msvcrt.locking LK_NBLCK + LK_UNLCK, POSIX: fcntl.flock LOCK_NB",
      "msvcrt.LK_NBLCK" in src_pl and "msvcrt.LK_UNLCK" in src_pl and "LOCK_EX | fcntl.LOCK_NB" in src_pl)
check("I11 header port VI dung mau", "Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0)" in src_pl)

# ---------------------------------------------------------------- J. cac diem khoi dong cua VI installed_browser.start()
from fake_cdp import FakeCdpServer  # noqa: E402

args = SB.DedicatedProfileDriver(sys.executable, profile_dir=tempfile.mkdtemp()).launch_args()
check("J1 co --disable-background-mode + --disable-session-crashed-bubble (VI)",
      "--disable-background-mode" in args and "--disable-session-crashed-bubble" in args)
check("J2 KHONG --start-minimized (user 07:22: cua so luon hien)", "--start-minimized" not in args)
try:
    SB._WebSocket("ws://10.1.2.3:9222/devtools/browser/x", timeout=1)
    rej = False
except SB.WebSocketError:
    rej = True
check("J3 cong dieu khien chi 127.0.0.1 (tu choi may khac, VI Protocol)", rej)


class NoWinCdp(FakeCdpServer):
    """Tab dau (T0, tab nen) KHONG co cua so; tab moi tao thi co."""

    def _dispatch(self, msg):
        if msg.get("method") == "Browser.getWindowForTarget" and (msg.get("params") or {}).get("targetId") == "T0":
            return None, "No window for target", False
        return super()._dispatch(msg)


def launch_with(cls, prof, holder):
    def _l(args, **kw):
        srv = cls(mode="ok", user_data_dir=prof)
        srv.start()
        holder.append(srv)

        class _P:
            def poll(self):
                return None
        return _P()
    return _l


prof = tempfile.mkdtemp(prefix="sd j ")
srvs = []
drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=launch_with(NoWinCdp, prof, srvs), start_timeout=15)
cli = SB.SystemBrowserClient(drv, label="Fake Chrome")
try:
    cli.start()
    oj = cli.translate("win", "en", "vi", timeout=30)
except Exception as e:  # noqa: BLE001
    oj = repr(e)
methods = [m for m, _p in (srvs[0].log if srvs else [])]
check("J4 tab khong co cua so bi bo qua -> dung tab CO cua so (show() hien duoc khi CAPTCHA)",
      drv.target_id != "T0" and drv.window_id is not None and oj == "Xin chào [win]", f"{drv.target_id} {drv.window_id} {oj!r}")
check("J5 chan tai file: Browser.setDownloadBehavior deny (chu ho so)",
      any(m == "Browser.setDownloadBehavior" and (p or {}).get("behavior") == "deny" for m, p in (srvs[0].log if srvs else [])))
check("J6 probe Runtime.evaluate 1+1 luc khoi dong (loi lo ra som)",
      any(m == "Runtime.evaluate" and (p or {}).get("expression") == "1+1" for m, p in (srvs[0].log if srvs else [])))
cli.close()


class NeverWinCdp(FakeCdpServer):
    def _dispatch(self, msg):
        if msg.get("method") == "Browser.getWindowForTarget":
            return None, "No window for target", False
        return super()._dispatch(msg)


prof = tempfile.mkdtemp(prefix="sd j2 ")
srvs = []
drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=launch_with(NeverWinCdp, prof, srvs), start_timeout=15)
t_b = time.time()
try:
    drv.create("Google", "about:blank")
    nj = "started"
except GB.GoogleBrowserUnavailableError as e:
    nj = str(e)
check("J7 khong tab nao co cua so sau 5 s -> bao trinh duyet khong dung duoc (khong chay voi show() vo hieu)",
      nj != "started" and ("cửa sổ" in nj.lower() or "cua so" in nj.lower()), f"{nj!r} {time.time() - t_b:.1f}s")
check("J8 ... va nha khoa ho so", drv.profile_lock is None)
src_sb = open(os.path.join(HERE, "..", "app", "system_browser.py"), encoding="utf-8").read()
check("J9 header port VI o cac diem khoi dong", src_sb.count("Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db") >= 1)

# ---------------------------------------------------------------- K. user dong cua so Google -> mo lai, dich tiep (user 20:56)
import socket as _socket  # noqa: E402
import threading as _thr  # noqa: E402
from urllib.parse import parse_qs as _pqs  # noqa: E402
from urllib.parse import urlparse as _up


class CloseableCdp(FakeCdpServer):
    """Trinh duyet gia: user dong TAB Google (close_on) hoac dong CA trinh
    duyet (quit_on) dung luc app dang cho ket qua cua doan co q do."""

    def __init__(self, *a, close_on=(), quit_on=(), **k):
        super().__init__(*a, **k)
        self.close_on, self.quit_on, self.conns = set(close_on), set(quit_on), []

    def _handle(self, conn):
        self.conns.append(conn)
        return super()._handle(conn)

    def quit(self):
        self.closed.set()
        for s in [self.sock] + self.conns:
            try:
                s.shutdown(_socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass

    def _dispatch(self, msg):
        p = msg.get("params") or {}
        if msg.get("method") == "Runtime.evaluate" and p.get("expression") not in ("1+1", "window.location.href"):
            q = _pqs(_up(self.url).query).get("q", [""])[0]
            if q in self.close_on:
                self.close_on.discard(q)
                self.targets.pop((msg.get("sessionId") or "")[2:], None)
                return None, "Session with given id not found.", False
            if q in self.quit_on:
                self.quit_on.discard(q)
                _thr.Timer(0.02, self.quit).start()
                return None, "Target closed.", False
        return super()._dispatch(msg)


def k_env(close_on=(), quit_on=()):
    prof = tempfile.mkdtemp(prefix="sd k ")
    st = {"servers": [], "launches": 0}

    def _popen(args, **kw):
        st["launches"] += 1
        first = not st["servers"]
        srv = CloseableCdp(mode="ok", user_data_dir=prof,
                           close_on=close_on if first else (), quit_on=quit_on if first else ())
        srv.start()
        st["servers"].append(srv)

        class _P:
            def poll(self):
                return None
        return _P()

    def factory(on_verification_needed=None):
        drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=_popen, start_timeout=15)
        st.setdefault("drivers", []).append(drv)
        return SB.SystemBrowserClient(drv, label="Fake Chrome", on_verification_needed=on_verification_needed)

    tr = T.Translator({"translate_delay": 0, "translate_provider": "google", "libretranslate_url": LIBRE_URL, "google_batch": False,
                       "translate_mode": "online_ask_offline", "online_only": False, "offline_only": False,
                       "offline_fallback_policy": "offline"},
                      tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                      browser_client_factory=factory)
    tr._browser_unavailable = False
    tr._skip_argos = False  # UIC: dich vu ke tiep = offline (gia lap)
    return tr, st, prof


req_calls = []


def fake_req(text, src, dst):
    req_calls.append(text)
    raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")


BLOCKS = [f"Block {i} of the chapter" for i in range(1, 9)]
for label, kw in (("K1 dong TAB", {"close_on": [BLOCKS[3]]}), ("K2 dong CA trinh duyet", {"quit_on": [BLOCKS[3]]})):
    tr, st, prof = k_env(**kw)
    mm_calls.clear()
    req_calls.clear()
    with _next_svc(), patch.object(T, "_google_translate", fake_req):
        try:
            outs = [tr.translate_raw(b, "en", "vi") for b in BLOCKS]
        except Exception as e:  # noqa: BLE001
            outs = [repr(e)]
    ok_all = len(outs) == 8 and all(o == f"Xin chào [{b}]" for o, b in zip(outs, BLOCKS))
    check(f"{label} giua job -> mo lai, 8/8 doan dich bang Google, khong mat/bo doan", ok_all, str(outs[:5]))
    check(f"{label}: khong roi xuong duong requests / dich vu ke tiep", req_calls == [] and mm_calls == [],
          f"req={len(req_calls)} mm={len(mm_calls)}")
    check(f"{label}: Google khong bi khoa (khong cooldown)", not tr.cooldown.is_blocked("google"))
    if "TAB" in label:
        check("K1: noi lai DUNG trinh duyet cu (khong mo trinh duyet thu 2), tab Google moi",
              st["launches"] == 1 and len(st["drivers"]) == 2 and st["drivers"][1].target_id != st["drivers"][0].target_id,
              f"launches={st['launches']} drivers={len(st['drivers'])}")
    else:
        check("K2: trinh duyet da thoat -> mo lai 1 lan CUNG ho so (khoa ho so cua app)",
              st["launches"] == 2 and st["drivers"][-1].profile_lock is not None
              and st["drivers"][-1].profile_dir == st["drivers"][0].profile_dir, f"launches={st['launches']}")
    check(f"{label}: bao user 1 lan 'da mo lai cua so'",
          "mở lại cửa sổ Google Dịch" in (getattr(tr, "browser_reopened_notice", "") or ""),
          repr(getattr(tr, "browser_reopened_notice", None)))
    tr.close_browser_worker()

# K3: nut "Mo cua so Google Dich" (khong co job): bam 3 lan -> 1 cua so; dong roi bam -> hien lai
tr, st, prof = k_env()
done = []
t0 = time.time()
r = [tr.reopen_google_window(on_done=lambda ok, info: done.append((ok, info, _thr.current_thread().name)))
     for _ in range(3)]
dt_call = time.time() - t0
check("K3 reopen_google_window khong chan luong GUI (< 0,5 s cho 3 lan bam)", dt_call < 0.5, f"{dt_call:.3f}s")
check("K3 bam 3 lan -> 'started' + 2x 'in_progress' (idempotent)", r == ["started", "in_progress", "in_progress"], str(r))
tr._reopen_thread.join(20)
check("K3 ket qua: mo duoc, on_done goi tu luong nen", len(done) == 1 and done[0][0] is True and done[0][2] == "google-window-reopen",
      str(done))
srv = st["servers"][0] if st["servers"] else None
g_tabs = list(srv.targets.values()) if srv else []  # tab cua app (tab user U1 o user_tabs)
check("K3 dung 1 trinh duyet, 1 tab Google", st["launches"] == 1 and len(g_tabs) == 1 and tr.google_window_status() == "open",
      f"launches={st['launches']} tabs={len(g_tabs)}")
again = tr.reopen_google_window()
tr._reopen_thread.join(20)
check("K3 bam lan 4 khi da mo -> chi dua len truoc, khong cua so moi",
      again == "started" and tr.last_reopen_result[0] and st["launches"] == 1
      and len(srv.targets) == 1)
srv.targets.pop(st["drivers"][-1].target_id, None)  # user dong tab
check("K3 user dong tab -> trang thai 'closed'", tr.google_window_status() == "closed", tr.google_window_status())
tr.reopen_google_window()
tr._reopen_thread.join(20)
check("K3 bam nut -> cua so Google hien lai (tab moi, cung trinh duyet)",
      tr.last_reopen_result[0] and tr.google_window_status() == "open" and st["launches"] == 1
      and len(srv.targets) == 1, str(tr.last_reopen_result))
with _next_svc(), patch.object(T, "_google_translate", fake_req):
    o = tr.translate_raw("after reopen", "en", "vi")
check("K3 dich tiep qua cua so vua mo lai", o == "Xin chào [after reopen]", repr(o))
tr.close_browser_worker()

# K4: dang dich (luong job) + user dong tab + bam nut 3 lan cung luc -> moi doan van dung, 1 trinh duyet
tr, st, prof = k_env(close_on=[BLOCKS[2]])
res = {}
mm_calls.clear()
req_calls.clear()


def _job():
    try:
        res["outs"] = [tr.translate_raw(b, "en", "vi") for b in BLOCKS]
    except Exception as e:  # noqa: BLE001
        res["outs"] = [repr(e)]


with _next_svc(), patch.object(T, "_google_translate", fake_req):
    jt = _thr.Thread(target=_job)
    jt.start()
    clicks = []
    for _ in range(3):
        clicks.append(tr.reopen_google_window())
        time.sleep(0.05)
    jt.join(60)
    if tr._reopen_thread is not None:
        tr._reopen_thread.join(20)
outs = res.get("outs", [])
check("K4 job + bam nut 3 lan cung luc: 8/8 doan dich bang Google, khong mat doan",
      len(outs) == 8 and all(o == f"Xin chào [{b}]" for o, b in zip(outs, BLOCKS)) and mm_calls == [] and req_calls == [],
      f"{outs[:4]} clicks={clicks}")
srv = st["servers"][0] if st["servers"] else None
check("K4 van chi 1 trinh duyet, <= 1 tab Google dang mo",
      st["launches"] == 1 and srv is not None
      and len(srv.targets) <= 1,
      f"launches={st['launches']}")
tr.close_browser_worker()

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
