"""1.6.8.4 A1: Google chan -> thong bao dung su that + cho gian dan.

Loi that 13/12/2026: dich 387 trang, dung trang 220, Google chan tam thoi
nhung thong bao ghi "Google tạm không dùng được (verification)", thu lai
moi 60 s, log "providers=google,argos" du offline tat.

Bon tinh huong gia lap (khong Google that):
  1. Co o CAPTCHA that -> "verification", cau "hãy tích vào ô".
  2. 429 khong o -> "blocked", cau "không có ô xác minh nào để tích".
  3. Da de xac minh sau, khong cooldown -> "blocked" (khong phai
     "verification"), lich cho 1800 -> 3600 -> 7200 s (14/12: moc dau >=30 phut), het cho thi thu
     Google THAT (co "de sau" duoc xoa truoc probe), 0 offline.
  4. Mat mang that -> "network", lich ngan cua mat mang, khong offline.

Chay: python tests/test_v1684_a1.py  (khong can mang). In "PASSED n/m".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

TMPHOME = tempfile.mkdtemp(prefix="sachdich-a1-home_")
os.environ["HOME"] = TMPHOME
os.environ["USERPROFILE"] = TMPHOME
os.environ["APPDATA"] = TMPHOME
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import config, engine_plan  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app.error_codes import AllProvidersBlocked  # noqa: E402

config.BASE_DIR = TMPHOME

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


class _Block:
    def __init__(self):
        self.rem = 0.0

    def is_blocked(self, p):
        return self.rem > 0

    def remaining(self, p):
        return self.rem

    def clear(self, p):
        self.rem = 0.0


class StubTr:
    def __init__(self):
        self.settings = {"online_only": True, "offline_fallback_policy": "wait"}
        self.verification_deferred = False
        self.browser_verification_active = False
        self.cooldown = _Block()
        self.browser_block = _Block()
        self.provider_notices = {}
        self.statuses = []
        self.on_online_status = lambda info: self.statuses.append(dict(info))
        self._net_fail_exc = False
        self.should_stop = lambda: False

    def _provider_chain(self):
        return ["google", "argos"]  # argos = moc cuoi chuoi khi offline tat

    def clear_verification_defer(self):
        self.verification_deferred = False
        return True

    def google_window_state(self):
        return None


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def mk():
    tr = StubTr()
    pol = OP.OnlinePolicy(tr)
    clock = Clock()
    pol.now = clock.now
    pol.sleep = clock.sleep
    return tr, pol, clock


# ---------------------------------------------------------- 1. CAPTCHA that
tr, pol, clock = mk()
tr.browser_verification_active = True
r = pol.classify(["google: cần xác minh trong cửa sổ Google Dịch"])
check("1a co o CAPTCHA that -> verification", r == "verification", r)
txt = pol.notice("verification", clock.t + 600)
check("1b cau xac minh noi ro can tich o dau", "hãy tích vào ô" in txt, txt)

# ---------------------------------------------------------- 2. 429 khong o
tr, pol, clock = mk()
tr.cooldown.rem = 600.0
r = pol.classify(["google: HTTP 429"])
check("2a 429 -> blocked", r == "blocked", r)
txt = pol.notice("blocked", clock.t + 600)
check("2b cau bi chan: khong co o de tich + khong can lam gi",
      "không có ô xác minh nào để tích" in txt and "không cần làm gì" in txt, txt)
check("2c cau bi chan khong lo ma noi bo", "verification" not in txt and "blocked" not in txt, txt)

# ------------------------------------------- 3. Da de xac minh sau (loi 13/12)
tr, pol, clock = mk()
tr.verification_deferred = True
r = pol.classify(["google: đã để xác minh sau"])
check("3a de xac minh sau, khong cooldown -> blocked (khong phai verification)",
      r == "blocked", r)

probe_seen_deferred = []
probe_calls = {"n": 0}


def probe_blocked():
    probe_calls["n"] += 1
    probe_seen_deferred.append(tr.verification_deferred)
    if probe_calls["n"] <= 2:
        raise AllProvidersBlocked("Tất cả nhà cung cấp đều đang bị chặn", blocked=["google"])
    return "Bản dịch"


t0 = clock.t
verdict, out = pol.gate("The heart pumps blood.", "en", "vi",
                        ["google: đã để xác minh sau"], probe_blocked)
waits = [s for s in tr.statuses if s["state"] == "waiting"]
gaps = []
prev = t0
# retry_at cua tung lan cho; khoang cho = retry_at - luc bat dau cho lan do.
# Lan 1 bat dau t0; lan 2 bat dau luc probe 1 (t0+1800); lan 3 luc probe 2.
starts = [t0, t0 + 1800, t0 + 1800 + 3600]
gaps = [w["retry_at"] - st for w, st in zip(waits, starts)]
check("3b lich cho gian dan 1800 -> 3600 -> 7200 s (moc dau >=30 phut)",
      gaps == [1800.0, 3600.0, 7200.0], str(gaps))
check("3c moi lan cho deu nhan blocked + cau dung su that",
      all(w["reason"] == "blocked" for w in waits)
      and all("không có ô xác minh nào để tích" in w["text"] for w in waits),
      str([w["reason"] for w in waits]))
check("3d het cho thi thu Google THAT (co de sau da xoa truoc probe)",
      probe_seen_deferred == [False, False, False], str(probe_seen_deferred))
check("3e Google dung lai -> dich tiep online, streak ve 0",
      verdict == "online" and out == "Bản dịch" and pol._blocked_streak == 0,
      f"{verdict} {out!r} streak={pol._blocked_streak}")
check("3f tong thoi gian cho dung lich", clock.t - t0 == 1800 + 3600 + 7200, str(clock.t - t0))

# ---------------------------------------------------------- 4. Mat mang that
tr, pol, clock = mk()
tr._net_fail_exc = True
r = pol.classify(["google: getaddrinfo failed"])
check("4a loi DNS -> network", r == "network", r)
_orig_fail = engine_plan.NET.fail
engine_plan.NET.fail = lambda settings=None: ("retry", 5.0)
try:
    verdict, out = pol.gate("The heart pumps blood.", "en", "vi",
                            ["google: getaddrinfo failed"], lambda: "Bản dịch")
finally:
    engine_plan.NET.fail = _orig_fail
waits = [s for s in tr.statuses if s["state"] == "waiting"]
check("4b mat mang: cho ngan 5 s roi dich tiep, nhan network",
      verdict == "online" and waits and waits[0]["reason"] == "network"
      and waits[0]["retry_at"] - 1_000_000.0 == 5.0,
      str(waits[:1]))

# ------------------------------------------------- 5. Log providers dung that
from app import translator as T  # noqa: E402

tr2 = T.Translator.__new__(T.Translator)
tr2.settings = {"online_only": True}
check("5a offline tat: log providers khong co argos (moc)",
      tr2._called_providers(["google", "argos"]) == ["google"],
      str(tr2._called_providers(["google", "argos"])))
tr2.settings = {"online_only": False}
check("5b offline bat: log providers giu argos",
      tr2._called_providers(["google", "argos"]) == ["google", "argos"],
      str(tr2._called_providers(["google", "argos"])))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
