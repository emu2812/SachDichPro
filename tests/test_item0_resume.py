"""1.6.8 muc 0 (cong PC that 2026-12-01: tich ~05:50, dich tiep ~06:03): lan hoi Google
qua cua so het gio cho xac minh 600 s -> browser_block 600 s -> vong cho online_policy
khong gui gi toi khi het chan, user tich luc do cung khong ai biet -> cho toi ~10 phut.
Sua: vong cho hoi cua so (chi doc trang thai, lenh "state") moi 5 s; trang khong con la
CAPTCHA -> bo chan, dich tiep ngay.

Goi HAM THAT Translator.translate_raw + OnlinePolicy.gate (dong ho gia), Google GIA o
lop worker (nhu test_fixt5_unblock). Them: lenh "state" THAT cua worker pump qua
GoogleBrowserWorker.page_state voi kenh gia; tra loi muon bi bo.
Chay: python tests/test_item0_resume.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import translator as T  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
R = []


def check(name, ok, extra=""):
    R.append((name, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + name, "" if ok else extra)


CLOCK = [1_000_000.0]
PLAN = []
CALLS = []
STATE = {"tick_at": None, "has_state": True, "kind_after": "result", "asked": 0}


class W:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append((CLOCK[0], text))
        act = PLAN.pop(0) if PLAN else "ok"
        if act == "timeout":
            CLOCK[0] += 600.0  # cua so cho user tich 600 s roi het gio
            raise GoogleBrowserTimeoutError("het 600 s cho xac minh")
        return "vi:" + text

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


class WS(W):
    def page_state(self, timeout=3.0):
        STATE["asked"] += 1
        t = STATE["tick_at"]
        if t is not None and CLOCK[0] >= t:
            return STATE["kind_after"]
        return "verification"


def mk_tr(cls):
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=cls)
    tr._browser_unavailable = False
    now = lambda: CLOCK[0]  # noqa: E731
    tr.browser_block._now = now
    tr.cooldown._now = now
    tr.online_policy.now = now

    def _sleep(s):
        CLOCK[0] += s

    tr.online_policy.sleep = _sleep
    return tr


def run(cls, tick_after, kind_after="result", label=""):
    """Tra ve (so giay tu luc het gio 600 s toi luc dich tiep, so lan gui Google)."""
    CLOCK[0] = 1_000_000.0
    PLAN[:] = ["timeout"]
    CALLS.clear()
    STATE.update(asked=0, kind_after=kind_after)
    tr = mk_tr(cls)
    t_timeout = CLOCK[0] + 600.0
    STATE["tick_at"] = None if tick_after is None else t_timeout + tick_after
    out = tr.translate_raw("The heart pumps blood through the body.", "en", "vi")
    t_resume = CALLS[-1][0] if CALLS else None
    return out, (t_resume - t_timeout) if t_resume else None, len(CALLS), tr


# R1: user tich 30 s sau khi het gio -> dich tiep trong <= 5 s sau tick (truoc day ~600 s)
out, wait, n, tr = run(WS, 30.0)
check("R1 tich 30 s sau het gio -> dich tiep sau <= 35 s (khong doi 600 s)",
      out.startswith("vi:") and wait is not None and 30.0 <= wait <= 35.0 + 1.0, f"wait={wait} out={out!r}")
check("R1 dung 2 lan gui Google (khong gui them trong luc cho)", n == 2, f"n={n}")
check("R1 da bo chan bo nho sau khi thay cua so qua xac minh", not tr.browser_block.is_blocked("google"))

# R2: user tich 300 s sau
out, wait, n, _ = run(WS, 300.0)
check("R2 tich 300 s sau -> dich tiep sau 300-306 s", out.startswith("vi:") and wait is not None and 300.0 <= wait <= 306.0,
      f"wait={wait}")

# R3: cua so van la CAPTCHA -> KHONG bo chan, thu lai theo lich cu (>= 600 s), 0 request them
out, wait, n, _ = run(WS, None)
check("R3 chua tich -> van doi het chan (>= 600 s), khong gui them", wait is not None and wait >= 600.0 and n == 2,
      f"wait={wait} n={n}")
check("R3 trong luc cho co hoi cua so (lenh state, chi doc)", STATE["asked"] >= 100, f"asked={STATE['asked']}")

# R4: trang dong y cookie (buoc can nguoi) -> khong bo chan
out, wait, n, _ = run(WS, 30.0, kind_after="consent")
check("R4 trang 'Chap nhan cookie' -> khong coi la da xac minh (doi lich cu)", wait is not None and wait >= 600.0, f"wait={wait}")

# R5: hoi khong duoc (None / worker cu khong co lenh) -> lich cu
out, wait, n, _ = run(WS, 30.0, kind_after=None)
check("R5 khong hoi duoc trang thai -> lich cu (khong bo chan mu)", wait is not None and wait >= 600.0, f"wait={wait}")
out, wait, n, _ = run(W, 30.0)
check("R6 worker khong co page_state (ban cu) -> lich cu, khong loi", out.startswith("vi:") and wait >= 600.0, f"wait={wait}")

# R7 doi chung (chung minh test bat duoc loi cu): tat ham moi -> R1 doi lai ~600 s
_orig = OP.OnlinePolicy._window_verified
OP.OnlinePolicy._window_verified = lambda self: False
out, wait, n, _ = run(WS, 30.0)
OP.OnlinePolicy._window_verified = _orig
check("R7 doi chung: bo sua -> tich 30 s van doi >= 600 s (loi 1.6.7 tai hien)", wait is not None and wait >= 600.0, f"wait={wait}")

# ---- S: lenh "state" THAT cua GoogleBrowserWorker.page_state + bo tra loi muon
import queue  # noqa: E402

from app import google_browser as G  # noqa: E402


class _P:
    def poll(self):
        return None


cli = G.GoogleBrowserWorker.__new__(G.GoogleBrowserWorker)
cli._proc = _P()
cli._closed = False
import threading  # noqa: E402

cli._lock = threading.Lock()
cli._send_lock = threading.Lock()
cli._responses = queue.Queue()
SENT = []


class _Ch:
    def send(self, line):
        import json

        SENT.append(json.loads(line))
        d = SENT[-1]
        if d.get("cmd") == "state":
            cli._responses.put({"status": "ok", "state_id": d["id"] - 1, "kind": "verification"})  # tra loi muon cu
            cli._responses.put({"status": "ok", "state_id": d["id"], "kind": "result"})


cli._channel = _Ch()
k = cli.page_state(timeout=1.0)
check("S1 page_state: gui {'cmd':'state'} (khong tai trang) + bo tra loi id cu -> 'result'",
      k == "result" and SENT[-1].get("cmd") == "state", f"k={k} sent={SENT[-1:]}")
cli._lock.acquire()
check("S2 dang dich (giu khoa) -> page_state tra None ngay, khong gui", cli.page_state(timeout=1.0) is None and len(SENT) == 1)
cli._lock.release()


class _ChSilent:
    def send(self, line):
        SENT.append(line)


cli._channel = _ChSilent()
import time as _t  # noqa: E402

t0 = _t.monotonic()
k = cli.page_state(timeout=0.5)
check("S3 worker cu khong tra loi -> None sau timeout ngan", k is None and _t.monotonic() - t0 < 2.0)
# tra loi state muon nam trong hang doi -> translate() bo qua, lay dung tra loi dich
cli._channel = type("C", (), {"send": lambda self, line: (cli._responses.put({"status": "ok", "state_id": 7, "kind": "x"}),
                                                          cli._responses.put({"status": "ok", "result": "bản dịch"}))})()
G._outage_controlled = lambda: False
out = cli.translate("abc", "en", "vi", timeout=5, wait_timeout=2)
check("S4 translate() bo tra loi 'state' muon, lay dung ban dich", out == "bản dịch", repr(out))

# S5: lenh 'state' trong pump worker THAT - doc nguon (pump la ham long trong _worker_main)
import inspect  # noqa: E402

src = inspect.getsource(G)
check("S5 pump co nhanh lenh 'state' chi doc (_poll_once), khong load_url",
      'elif cmd == "state":' in src and "session.page_kind()" in src.split('elif cmd == "state":')[1].split("elif cmd")[0]
      and "self._poll_once()" in inspect.getsource(G.GoogleBrowserSession.page_kind)
      and "load_url" not in inspect.getsource(G.GoogleBrowserSession.page_kind)
      and "load_url" not in src.split('elif cmd == "state":')[1].split("elif cmd")[0])

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
