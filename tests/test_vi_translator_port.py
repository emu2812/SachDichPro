# Tests for code ported from VI-Translate (breslee1707/VI-Translate, commit 92235db,
# AGPL-3.0), itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro
# on 2026-11-24. See THIRD_PARTY_NOTICES.md. SachDich Pro is AGPL-3.0 (LICENSE).
"""fix45 - port VI-Translate (pdf2zh/translator.py + installed_browser.py,
commit 92235db) vao app/translator.py: kiem chung 9 muc con thieu.

Chay:  python tests/test_vi_translator_port.py   (khong mang, khong trinh
duyet that; dong ho/sleep gia; requests.get gia).

S. Ngan sach khoi dong 30 s cho MOI trinh duyet ung vien (VI start_installed_browser).
B. Chan Google cua duong trinh duyet chi trong bo nho (VI NetworkBlock() rieng),
   khong ghi file cooldown dung chung.
R. Retry-After: so giay + ngay HTTP, san 600 s cho Google (VI NetworkBlock.refused).
N. normalise_number_abbreviation ("no. 305" -> "No. 305").
G. Tra loi rong / khong doc duoc -> thu lai GLITCH_ATTEMPTS=3 (VI _retrying).
E. SegmentRejectedError (400/413/414) / ServiceUnavailableError (4xx khac) /
   InvalidResponseError (200 khong ket qua).
L. Gioi han 5000 BYTE sau percent-encode cho doan le, khong cat giua tu/so.
D. translate_delay = 0 cho Google (RequestPace thay the).
P. RequestPace cho duong tung dong (requests + phien trinh duyet that), lo
   prefetch khong khoa pace 2 lan (khong deadlock).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import contextlib
import os
import sys
import tempfile
import threading
import time
from email.utils import formatdate
from unittest.mock import patch
from urllib.parse import quote_plus

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))


passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app import google_batch as GBt  # noqa: E402
from app import system_browser as SB  # noqa: E402
from app import translator as T  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError, GoogleBrowserUnavailableError  # noqa: E402

# Cho that cua app -> ghi lai (khong ngu that khi test).
GLITCH = []
T.Translator._glitch_sleep = lambda self, secs: GLITCH.append(secs)
GBt.GOOGLE_OUTAGE._sleep = lambda s: None
GBt.GOOGLE_PACE._sleep = lambda s: None


class FakeResp:
    def __init__(self, status=200, text="", url=None, headers=None, json_data=None):
        self.status_code = status
        self.text = text
        self.url = url or "https://translate.google.com/m"
        self.headers = headers or {}
        self._json = json_data

    def json(self):
        return self._json


def g_html(t):
    return f'<html><body><div class="result-container">{t}</div></body></html>'


def mk(d, cooldown=None, factory=None, **extra):
    settings = {
        "translate_provider": "google",
        "translate_free_only": True,
        "translate_delay": 0.4,
        # N4: MyMemory bo han. UIC: LibreTranslate da AN HOAN TOAN (URL cu bi bo
        # qua) -> dich vu ke tiep = Dich offline o che do (2) + chinh sach offline.
        "libretranslate_url": "https://libre.tu-host.local",
        "google_batch": True,
        "translate_mode": "online_ask_offline",
        "online_only": False,
        "offline_only": False,
        "offline_fallback_policy": "offline",
    }
    settings.update(extra)
    tm = T.TranslationMemory(os.path.join(d, "tm.db"))
    return T.Translator(settings=settings, tm=tm, cooldown=cooldown, browser_client_factory=factory)


def _libre_trip(*a, **k):
    raise AssertionError("TRIPWIRE: LibreTranslate da an - khong duoc goi")


@contextlib.contextmanager
def _nx(*a, **kw):
    """UIC: dich vu ke tiep sau Google = Dich offline (gia lap); Libre = tripwire."""
    with patch.object(T, "_argos_translate", *a, **kw) as m, \
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
            patch.object(T, "_libre_translate", _libre_trip):
        yield m


def no_browser():
    return patch.multiple(T, _BROWSER_WORKER_BROKEN=True, _SYSTEM_BROWSER_BROKEN=True)


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.now += s


# ====================================================================== S
class FakeDrv:
    def __init__(self, name):
        self.name = name
        self.start_timeout = 25.0
        self.connect_timeout = 20.0


class RealProfileDriver(FakeDrv):  # ten lop nhu system_browser.RealProfileDriver
    pass


def run_budget(cands, clk, succeed_label=None):
    """cands: [(label, driver_factory, cost_fn(drv)->giay)]"""
    started = []

    class FakeClient:
        def __init__(self, drv, label="", on_verification_needed=None):
            self.drv, self.label = drv, label

        def start(self):
            cost = dict((lbl, c) for lbl, _m, c in cands)[self.label](self.drv)
            started.append((self.label, self.drv.start_timeout, self.drv.connect_timeout))
            clk.now += cost
            if self.label == succeed_label:
                return True
            raise GoogleBrowserUnavailableError(f"{self.label}: khong mo duoc")

        def close(self):
            pass

    class FakeWV:
        def __init__(self, on_verification_needed=None):
            pass

        def start(self):
            started.append(("webview2", None, None))
            raise GoogleBrowserUnavailableError("khong co WebView2")

    T.reset_browser_backends()
    d = tempfile.mkdtemp()
    tr = mk(d)
    with (
        patch.object(T.Translator, "_system_browser_possible", lambda self: True),
        patch.object(SB, "build_clients", lambda settings, on_consent_needed=None: [(lbl, m, "") for lbl, m, _c in cands]),
        patch.object(SB, "SystemBrowserClient", FakeClient),
        patch.object(T, "GoogleBrowserWorker", FakeWV),
        patch.object(T.time, "monotonic", clk.clock),
    ):
        t0 = clk.now
        res = None
        try:
            res = tr._get_browser_worker()
        except GoogleBrowserUnavailableError as e:
            res = e
    T.reset_browser_backends()
    return tr, started, clk.now - t0, res


clk = FakeClock()
cands = [
    ("Chrome", lambda: FakeDrv("chrome"), lambda drv: drv.start_timeout),  # het gio: ton du start_timeout
    ("Edge", lambda: FakeDrv("edge"), lambda drv: drv.start_timeout),
    ("Brave", lambda: FakeDrv("brave"), lambda drv: drv.start_timeout),
]
tr, started, spent, res = run_budget(cands, clk)
sys_spent = sum(st for lbl, st, _c in started if lbl != "webview2")
check(
    "S1 tong thoi gian thu trinh duyet that <= 30 s (VI deadline 30 s)",
    sys_spent <= T.BROWSER_STARTUP_BUDGET + 1e-6 and spent <= 30.0 + 1e-6,
    f"started={started} spent={spent}",
)
check("S2 ung vien 1 dung toi da min(25, 30) s", started[0][1] == 25.0, repr(started[0]))
check("S3 ung vien 2 chi con 5 s (ngan sach con lai)", abs(started[1][1] - 5.0) < 1e-6 and started[1][2] <= 5.0 + 1e-6, repr(started[1]))
check("S4 ung vien 3 KHONG duoc thu (het ngan sach)", not any(lbl == "Brave" for lbl, _s, _c in started), repr(started))
check("S5 het ngan sach -> chuyen sang cua so WebView2 (VI _serve_browser)", started[-1][0] == "webview2", repr(started))
check("S6 ghi chu noi ro het 30 s", "hết 30 s" in (tr.google_browser_note or ""), repr(tr.google_browser_note))

clk = FakeClock()
cands = [
    ("Chrome", lambda: FakeDrv("chrome"), lambda drv: 3.0),
    ("Edge", lambda: FakeDrv("edge"), lambda drv: 2.0),
]
tr, started, spent, res = run_budget(cands, clk, succeed_label="Edge")
check("S7 trinh duyet 2 mo duoc trong ngan sach -> dung no", getattr(res, "label", "") == "Edge" and tr.google_browser_label == "Edge", repr(started))

clk = FakeClock()
cands = [
    ("Chrome (hồ sơ hằng ngày)", lambda: RealProfileDriver("real"), lambda drv: 100.0),  # cho user bam "Cho phep"
    ("Chrome", lambda: FakeDrv("chrome"), lambda drv: 4.0),
]
tr, started, spent, res = run_budget(cands, clk, succeed_label="Chrome")
check(
    "S8 ho so hang ngay (cho NGUOI bam Cho phep) khong bi cat va khong an ngan sach",
    started[0][1] == 25.0 and started[0][2] == 20.0 and started[1][1] == 25.0 and getattr(res, "label", "") == "Chrome",
    repr(started),
)
real_drv = SB.DedicatedProfileDriver("/usr/bin/true", profile_dir=tempfile.mkdtemp())
T._cap_browser_start(real_drv, 7.5)
check(
    "S9 _cap_browser_start ap len DedicatedProfileDriver that (start 7.5 s, connect 7.5 s)",
    real_drv.start_timeout == 7.5 and real_drv.connect_timeout == 7.5 and SB._CdpPageDriver.connect_timeout == 20.0,
    f"{real_drv.start_timeout} {real_drv.connect_timeout}",
)


# ====================================================================== B
class FakeWorker:
    script = {}
    calls = []

    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        FakeWorker.calls.append(text)
        kind = FakeWorker.script.get(text, ("timeout",))
        if kind[0] == "timeout":
            raise GoogleBrowserTimeoutError("het gio gia lap")
        return kind[1]

    def cancel(self):
        pass

    def close(self):
        pass


with _isolate.tempdir() as d:
    path = os.path.join(d, "provider_cooldown.json")
    cd = T.ProviderCooldown(path=path)  # nhu GUI that: ghi dia
    FakeWorker.script = {"Hello": ("timeout",), "World": ("ok", "Thế giới")}
    FakeWorker.calls = []
    tr = mk(d, cooldown=cd, factory=FakeWorker)
    with _nx(return_value="Xin chào (Libre)"):
        out1 = tr.translate_raw("Hello", "en", "vi")
        out2 = tr.translate_raw("World", "en", "vi")
    disk = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    check("B1 het 600 s cho xac minh -> doan van duoc dich (offline)", out1 == "Xin chào (Libre)", repr(out1))
    check("B2 KHONG ghi cooldown google len dia", "google" not in disk and not cd.is_blocked("google"), repr(disk))
    check("B3 chan google trong bo nho cua phien trinh duyet", tr.browser_block.is_blocked("google") and tr.browser_block.disk is False)
    check(
        "B4 doan sau KHONG goi lai cua so Google (khong doi them 600 s)",
        FakeWorker.calls == ["Hello"] and out2 == "Xin chào (Libre)",
        f"calls={FakeWorker.calls} out2={out2!r}",
    )
    cd2 = T.ProviderCooldown(path=path)
    check("B5 lan chay sau (doc lai file) Google KHONG bi chan", not cd2.is_blocked("google"))
    tr.reset_batch_flags()
    with _nx(return_value="X"):
        out3 = tr.translate_raw("World", "en", "vi")
    check("B6 dot dich moi (bam Dich) -> thu lai Google qua trinh duyet", out3 == "Thế giới", repr(out3))
    tr.browser_block.mark_blocked("google")
    tr.mark_google_verified()
    check("B7 user xac minh xong -> xoa ca chan bo nho", not tr.browser_block.is_blocked("google"))

with _isolate.tempdir() as d, no_browser():
    path = os.path.join(d, "provider_cooldown.json")
    cd = T.ProviderCooldown(path=path)
    tr = mk(d, cooldown=cd)
    with (
        patch("requests.get", return_value=FakeResp(429, "Too Many Requests")),
        _nx(return_value="Xin chào"),
    ):
        tr.translate_raw("Hello", "en", "vi")
    check("B8 duong requests 429 VAN ghi cooldown dia (nhu VI GOOGLE_BLOCK)", T.ProviderCooldown(path=path).is_blocked("google"))
    check("B9 duong requests khong dung chan bo nho", not tr.browser_block.is_blocked("google"))

# prefetch: lo gap het gio xac minh -> chan bo nho, khong ghi dia
with _isolate.tempdir() as d:
    path = os.path.join(d, "cd.json")
    cd = T.ProviderCooldown(path=path)
    FakeWorker.script = {}
    FakeWorker.calls = []
    tr = mk(d, cooldown=cd, factory=FakeWorker)
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=GBt.RequestPace(sleep=lambda s: None))
    tr.prefetch_google(["The heart pumps blood.", "The lungs exchange gas."], "en", "vi")
    check(
        "B10 lo prefetch het gio xac minh -> chan bo nho, khong ghi dia",
        tr.browser_block.is_blocked("google") and not T.ProviderCooldown(path=path).is_blocked("google"),
    )
    check("B11 dang chan bo nho -> prefetch khong gui lo moi", tr.prefetch_google(["A new line here."], "en", "vi") == 0)

# ====================================================================== R
now = time.time()
check("R1 Retry-After so giay", T.parse_retry_after_header("120", now) == 120.0)
check(
    "R2 Retry-After ngay HTTP (+1800 s)",
    abs(T.parse_retry_after_header(formatdate(now + 1800, usegmt=True), now) - 1800) < 2,
    repr(T.parse_retry_after_header(formatdate(now + 1800, usegmt=True), now)),
)
check("R3 ngay HTTP trong qua khu -> 0", T.parse_retry_after_header("Wed, 21 Oct 2015 07:28:00 GMT", now) == 0.0)
check("R4 rac / rong -> 0 hoac None", T.parse_retry_after_header("abc", now) == 0.0 and T.parse_retry_after_header(None) is None)
check(
    "R5 _parse_retry_after doc ngay HTTP trong thong bao",
    abs(T._parse_retry_after(RuntimeError("429 Retry-After: " + formatdate(now + 900, usegmt=True))) - 900) <= 2,
)
check("R6 _parse_retry_after cu van dung (so)", T._parse_retry_after(RuntimeError("429 ... Retry-After: 120")) == 120)


def google_429_cooldown(headers):
    with _isolate.tempdir() as d, no_browser():
        tr = mk(d)
        with (
            patch("requests.get", return_value=FakeResp(429, "Too Many Requests", headers=headers)),
            _nx(return_value="Xin chào"),
        ):
            tr.translate_raw("Hello", "en", "vi")
        return round(tr.cooldown.remaining("google"))


r = google_429_cooldown({"Retry-After": "1800"})
check("R7 429 + Retry-After 1800 -> cooldown 1800 s", 1795 <= r <= 1800, f"{r}s")
r = google_429_cooldown({"Retry-After": formatdate(time.time() + 2400, usegmt=True)})
check("R8 429 + Retry-After ngay HTTP +2400 s -> cooldown ~2400 s", 2390 <= r <= 2400, f"{r}s")
r = google_429_cooldown({"Retry-After": "30"})
check("R9 Retry-After ngan hon 600 s -> van 600 s (san VI RECHECK_AFTER)", 595 <= r <= 600, f"{r}s")
r = google_429_cooldown({})
check("R10 khong co header -> 600 s nhu cu", 595 <= r <= 600, f"{r}s")
r = google_429_cooldown({"Retry-After": "999999"})
check("R11 Retry-After qua dai -> tran 3600 s (1 lan kiem tra moi gio)", 3595 <= r <= 3600, f"{r}s")

# ====================================================================== N
N = T.normalise_number_abbreviation
check("N1 VI: ref. no. 305", N("can be found in our brochure, ref. no. 305") == "can be found in our brochure, ref. No. 305")
check("N2 VI: moi lan xuat hien", N("Part no. 12 and no. 13") == "Part No. 12 and No. 13")
check("N3 VI: khoang trang truoc so", N("no.  7") == "No.  7")
check("N4 VI: phu dinh giu nguyen", N("There is no. Then we stop.") == "There is no. Then we stop.")
check("N5 VI: duoi cua tu dai", N("casino. 5 tables") == "casino. 5 tables")
check("N6 VI: da viet hoa", N("ref. No. 305") == "ref. No. 305")

with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    sent = []

    def fake_google(t, s, dst):
        sent.append(t)
        return t.replace("Patient record No.", "Hồ sơ bệnh nhân số").replace(" 305", " 305")

    with patch.object(T, "_google_translate", side_effect=fake_google):
        out = tr.translate_paragraph("Patient record no. 305", "en", "vi")
        sent_after_first = list(sent)
        out2 = tr.translate_paragraph("Patient record No. 305", "en", "vi")
    check("N7 translate_paragraph gui 'No. 305' (khong phai 'no.')", sent_after_first and "No. 305" in sent_after_first[0] and "no. 305" not in sent_after_first[0], repr(sent))
    check("N8 khoa TM = text chuan hoa (ban 'No.' dung lai ban dich, khong gui them)", out2 == out and len(sent) == 1, f"sent={sent}")

with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=GBt.RequestPace(sleep=lambda s: None))
    seen = []

    def fake_google2(t, s, dst):
        seen.append(t)
        return "\n\n".join("Dòng " + x for x in t.split("\n\n"))

    with patch.object(T, "_google_translate", side_effect=fake_google2):
        tr.prefetch_google(["See ref. no. 305 here.", "And box no. 7 there."], "en", "vi")
    keys = [k[0] for k in tr._google_prefetch]
    check("N9 prefetch dung cung khoa chuan hoa (khop duong tung dong)", "See ref. No. 305 here." in keys and "And box No. 7 there." in keys, repr(keys))

# ====================================================================== G
with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    calls = []
    answers = [FakeResp(200, "<html>trong</html>"), FakeResp(200, "<html>trong</html>"), FakeResp(200, g_html("Xin chào"))]

    def fake_get(url, params=None, **kw):
        calls.append(url)
        return answers[len(calls) - 1]

    GLITCH.clear()
    with patch("requests.get", side_effect=fake_get), _nx(side_effect=AssertionError("khong duoc sang dich vu ke tiep")):
        out = tr.translate_raw("Hello", "en", "vi")
    check("G1 2 lan tra loi rong roi co ket qua -> Google dich (3 request)", out == "Xin chào" and len(calls) == 3, f"out={out!r} calls={len(calls)}")
    check("G2 cho 1 s, 2 s giua cac lan (VI 2**(n-1))", GLITCH == [1.0, 2.0], repr(GLITCH))

with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    calls = []

    def fake_get(url, params=None, **kw):
        if "google" in url:
            calls.append(1)
            return FakeResp(200, "<html>trong</html>")
        raise AssertionError(f"GET ngoai Google: {url}")

    with patch("requests.get", side_effect=fake_get), _nx(return_value="Xin chào"):
        out = tr.translate_raw("Hello", "en", "vi")
    check("G3 3 lan rong -> sang dich vu ke tiep/offline (khong bo doan)", out == "Xin chào" and len(calls) == 3, f"{out!r} {len(calls)}")

with _isolate.tempdir() as d:
    FakeWorker.script = {"Hi": ("ok", "")}
    FakeWorker.calls = []
    tr = mk(d, factory=FakeWorker)
    with _nx(return_value="Chào (MM)"):
        out = tr.translate_raw("Hi", "en", "vi")
    check("G4 duong trinh duyet tra rong -> thu lai 3 lan roi provider ke tiep", len(FakeWorker.calls) == 3 and out == "Chào (MM)", f"{FakeWorker.calls} {out!r}")


def attempts(err):
    n = []

    def f():
        n.append(1)
        raise err

    try:
        T.google_retrying(f, sleep=lambda s: None)
    except Exception:  # noqa: BLE001
        pass
    return len(n)


check("G5 VI: doan bi tu choi khong gui lai", attempts(T.SegmentRejectedError("x")) == 1)
check("G6 VI: bi chan / dich vu het khong lap lai", attempts(T.RateLimitedError("x")) == 1 and attempts(T.ServiceUnavailableError("x")) == 1)
check("G7 VI: truc trac 1 cau tra loi -> 3 lan", attempts(RuntimeError("no translation in the page")) == 3)
check("G8 mat mang/5xx thuoc OutageBackoff, khong lap o day", attempts(RuntimeError("Google trả HTTP 503")) == 1 and attempts(GBt.GoogleOutageError("x")) == 1)
check(
    "G9 xac minh / trinh duyet hong khong lap",
    attempts(T.GoogleVerificationNeeded("x")) == 1 and attempts(GoogleBrowserUnavailableError("x")) == 1,
)

# ====================================================================== E
def once(status, text=""):
    with patch("requests.get", return_value=FakeResp(status, text)):
        try:
            T._google_translate_once("Hello", "en", "vi")
        except Exception as e:  # noqa: BLE001
            return e
    return None


for code in (400, 413, 414):
    e = once(code)
    check(f"E1 HTTP {code} -> SegmentRejectedError", isinstance(e, T.SegmentRejectedError), repr(e))
e = once(403)
check("E2 HTTP 403 -> ServiceUnavailableError", isinstance(e, T.ServiceUnavailableError), repr(e))
e = once(200, "<html>no result</html>")
check("E3 200 khong ket qua -> InvalidResponseError", isinstance(e, T.InvalidResponseError), repr(e))
e = once(503)
check("E4 HTTP 503 -> van la mat dich vu (OutageBackoff)", GBt.is_transient_outage(e), repr(e))
check(
    "E5 lop loi moi khong bi coi la 429",
    not T.Translator._is_rate_limited(T.SegmentRejectedError("Google từ chối đoạn này (HTTP 400)"))
    and not T.Translator._is_rate_limited(T.InvalidResponseError("x")),
)
with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    calls = []

    def fake_get(url, params=None, **kw):
        if "google" in url:
            calls.append(1)
            return FakeResp(400, "Bad Request")
        raise AssertionError(f"GET ngoai Google: {url}")

    with patch("requests.get", side_effect=fake_get), _nx(return_value="Xin chào"):
        out = tr.translate_raw("Hello", "en", "vi")
    check("E6 400 -> 1 request roi offline ngay, khong cooldown", out == "Xin chào" and len(calls) == 1 and not tr.cooldown.is_blocked("google"), f"{out!r} {len(calls)}")

# ====================================================================== L
vi = "Bệnh nhân dùng 1.000 mg amoxicillin trong bảy ngày, liều 2,5 ml mỗi lần. " * 120
ch = T._split_google_chunks(vi)
check("L1 doan tieng Viet dai -> moi manh <= 5000 byte sau encode", all(len(quote_plus(c)) <= 5000 for c in ch), repr([len(quote_plus(c)) for c in ch]))
check("L2 ghep lai = ban goc (khong mat/them chu)", " ".join(ch) == " ".join(vi.split()))
check("L3 cat tai ranh gioi cau (manh ket thuc bang dau cham)", all(c.rstrip().endswith(".") for c in ch), repr([c[-12:] for c in ch]))
one = "Liều " + " ".join(["1.000,5mg"] * 900)  # 1 'cau' rat dai, khong co dau cau
ch = T._split_google_chunks(one)
toks = set(" ".join(ch).split())
check(
    "L4 cau rat dai khong dau cau -> cat tai khoang trang, KHONG cat giua so",
    all(len(quote_plus(c)) <= 5000 for c in ch) and toks <= {"Liều", "1.000,5mg"} and len(ch) >= 2,
    repr(sorted(toks)[:5]),
)
zh = "患者服用阿莫西林一千毫克，连续七天" * 200
ch = T._split_google_chunks(zh)
check("L5 tieng Trung (khong khoang trang) <= 5000 byte, ghep lai nguyen ven", all(len(quote_plus(c)) <= 5000 for c in ch) and "".join(ch) == zh)
check("L6 CJK cat sau dau phay CJK", all(c.endswith("，") for c in ch[:-1]), repr([c[-3:] for c in ch]))
en = "a" * 5000
check("L7 VI: doan dung 5000 byte van gui nguyen", T._split_google_chunks(en) == [en])
mixed = "Dose 12345678 mg " + "ạ" * 600 + " end"
ch = T._split_google_chunks(mixed)
check("L8 so khong bi cat doi", any("12345678" in c for c in ch) and all(len(quote_plus(c)) <= 5000 for c in ch), repr([len(quote_plus(c)) for c in ch]))
with _isolate.tempdir() as d, no_browser():
    tr = mk(d)
    sent = []

    def fake_get(url, params=None, **kw):
        sent.append(params["q"])
        return FakeResp(200, g_html("Đoạn đã dịch."))

    para = "Bệnh nhân được điều trị bằng thuốc kháng sinh trong bảy ngày. " * 80  # 4500+ ky tu = ~10 KB URL
    with patch("requests.get", side_effect=fake_get):
        tr.translate_raw(para.strip(), "vi", "en")
    check(
        "L9 duong that: moi request Google <= 5000 byte (truoc: 1 request ~10 760 byte bi cat ket noi)",
        len(sent) >= 2 and all(len(quote_plus(q)) <= 5000 for q in sent),
        repr([len(quote_plus(q)) for q in sent]),
    )
check("L10 Libre giu gioi han ky tu cu", T._split_chunks("x " * 300, 450) == T._split_chunks("x " * 300, 450, measure=len))

# ====================================================================== D
with _isolate.tempdir() as d:
    tr = mk(d, translate_delay=0.4)
    check("D1 Google: translate_delay = 0 (RequestPace gian cach)", tr._inter_request_delay("google") == 0.0)
    check("D2 Libre/offline giu translate_delay", tr._inter_request_delay("argos") == 0.4 and tr._inter_request_delay("libretranslate") == 0.4)
with _isolate.tempdir() as d, no_browser():
    tr = mk(d, translate_delay=0.4)
    slept = []
    with (
        patch.object(T, "_google_translate", return_value="Trái tim bơm máu."),
        patch.object(T.time, "sleep", side_effect=lambda s: slept.append(s)),
    ):
        tr.translate_paragraph("The heart pumps blood.", "en", "vi")
    check("D3 translate_paragraph qua Google khong ngu translate_delay", 0.4 not in slept, repr(slept))

# ====================================================================== P
fc = FakeClock()
pace = GBt.RequestPace(clock=fc.clock, sleep=fc.sleep)
with _isolate.tempdir() as d, no_browser(), patch.object(GBt, "GOOGLE_PACE", pace):
    tr = mk(d)
    stamps = []

    def fake_get(url, params=None, **kw):
        stamps.append(fc.now)
        fc.now += 0.7  # Google tra loi sau 0.7 s
        return FakeResp(200, g_html("Dịch " + params["q"]))

    with patch("requests.get", side_effect=fake_get):
        for t in ("One line here.", "Two line here.", "Three line here."):
            tr.translate_raw(t, "en", "vi")
    gaps = [round(b - a, 3) for a, b in zip(stamps, stamps[1:])]
    check("P1 duong tung dong (requests): request sau cach >= 5 s tinh tu luc nhan tra loi", gaps == [5.7, 5.7] and fc.slept == [5.0, 5.0], f"gaps={gaps} slept={fc.slept}")

fc = FakeClock()
pace = GBt.RequestPace(clock=fc.clock, sleep=fc.sleep)


class RealishWorker:
    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        fc.now += 1.0
        return "ok " + text

    def close(self):
        pass


with _isolate.tempdir() as d, patch.object(GBt, "GOOGLE_PACE", pace):
    tr = mk(d)
    tr._browser_worker = RealishWorker()  # worker that (khong qua factory test)
    tr._google_translate_via_browser("A", "en", "vi")
    tr._google_translate_via_browser("B", "en", "vi")
    check("P2 phien trinh duyet that cung qua RequestPace (VI boc BrowserSession)", fc.slept == [5.0], repr(fc.slept))

fc = FakeClock()
pace = GBt.RequestPace(clock=fc.clock, sleep=fc.sleep)
with _isolate.tempdir() as d, no_browser(), patch.object(GBt, "GOOGLE_PACE", pace):
    tr = mk(d)
    reqs = []

    def fake_get(url, params=None, **kw):
        reqs.append(params["q"])
        return FakeResp(200, g_html("<br>".join("Dòng " + x for x in params["q"].split("\n\n"))))

    result = {}

    def run():
        with patch("requests.get", side_effect=fake_get):
            result["n"] = tr.prefetch_google(["First sentence here.", "Second sentence here."], "en", "vi")

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(10)
    check("P3 lo prefetch giu pace + request ben trong -> KHONG deadlock", not th.is_alive() and result.get("n") == 2, f"alive={th.is_alive()} n={result.get('n')} reqs={len(reqs)}")
    check("P4 lo prefetch: 1 request cho ca 2 dong", len(reqs) == 1, repr(len(reqs)))

fc = FakeClock()
pace = GBt.RequestPace(clock=fc.clock, sleep=fc.sleep)
with _isolate.tempdir() as d, no_browser(), patch.object(GBt, "GOOGLE_PACE", pace):
    tr = mk(d)
    stamps = []

    def fake_get(url, params=None, **kw):
        stamps.append(fc.now)
        return FakeResp(200, "<html>trong</html>") if len(stamps) < 3 else FakeResp(200, g_html("ok"))

    with patch("requests.get", side_effect=fake_get):
        tr.translate_raw("Hello", "en", "vi")
    gaps = [round(b - a, 3) for a, b in zip(stamps, stamps[1:])]
    check("P5 lan thu lai (GLITCH) cung cach >= 5 s nhu VI (moi _fetch 1 pace.turn)", all(g >= 5.0 for g in gaps) and len(stamps) == 3, repr(gaps))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
