"""Parent check 2026-11-24 23:01: gio hien cho user phai la gio DIA PHUONG
(khong ro ri UTC), retry_at la epoch, thong bao user khong co ma HTTP tho,
translator.py khong con 'MyMemory' ngoai code chuyen doi.

Chay voi mui gio UTC+7 co dinh: TZ="ICT-7" (dang POSIX). realpc: time.tzset()
KHONG co tren Windows (truoc day file vo ngay dong dau) -> neu TZ chua dung,
file tu chay lai CHINH NO trong tien trinh con co TZ dat tu luc khoi dong
(glibc va CRT cua Windows deu doc "ICT-7") - cung 1 duong tren moi he, khong
bo kiem tra nao.
"""

import calendar
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

_WANT_TZ = "ICT-7"
if os.environ.get("TZ") != _WANT_TZ:
    _env = dict(os.environ, TZ=_WANT_TZ)
    sys.exit(subprocess.call([sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env=_env))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401  (realfix D7: ho so tam, chan mang, stdout UTF-8)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app.translator as T  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.error_codes import AllProvidersBlocked  # noqa: E402

PASS = FAIL = 0


def check(name, ok, info=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {info}")


# Moc co dinh: 2026-11-24 16:22:00 UTC = 23:22 gio Viet Nam (UTC+7)
EPOCH = 1795537320.0
check("L0 moc thu nghiem dung 16:22 UTC", time.strftime("%H:%M", time.gmtime(EPOCH)) == "16:22")
# do lech tinh doc lap voi %z (strftime %z tren Windows co the tra ten mui gio)
check("L1 TZ hieu luc = +07", calendar.timegm(time.localtime(EPOCH)) - int(EPOCH) == 7 * 3600,
      str(calendar.timegm(time.localtime(EPOCH)) - int(EPOCH)))
check("L2 local_clock(epoch) -> 23:22 (khong phai 16:22 UTC)", W.local_clock(EPOCH) == "23:22", W.local_clock(EPOCH))
check("L3 online_policy._fmt_clock -> 23:22", OP._fmt_clock(EPOCH) == "23:22")
check("L4 local_clock gia tri hong -> '?' (khong vo)", W.local_clock("abc") == "?")


class _Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


with patch.object(T.time, "time", _Clock(EPOCH - 600)):
    check("L5 _clock_in(600) -> gio dia phuong 23:22", T._clock_in(600) == "23:22", T._clock_in(600))

# Thong bao N3 (status bar) dung gio dia phuong
pol = OP.OnlinePolicy.__new__(OP.OnlinePolicy)
txt = pol.notice("blocked", EPOCH)
check("L6 thong bao cho Google: 'lúc 23:22'", "23:22" in txt and "16:22" not in txt, txt)

# Translator: Google tra 429 -> thong bao user
d = tempfile.mkdtemp(dir=os.environ.get("TMPDIR") or None)
os.environ["SACHDICH_BASE_DIR"] = d
settings = {
    "translate_provider": "google",
    "google_backend": "requests",
    "use_cache": False,
    "offline_fallback_policy": "offline",
    "libretranslate_url": "",
}


def _mk():
    tm = T.TranslationMemory(os.path.join(d, "tm.db"))
    tr = T.Translator(settings=dict(settings), tm=tm)
    # cooldown rieng cho test (khong dung file that canh exe)
    tr.cooldown = T.ProviderCooldown(path=os.path.join(d, "cooldown.json"))
    return tr


with (
    patch.object(T.time, "time", _Clock(EPOCH - 600)),
    patch.object(T, "_google_translate", side_effect=T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")),
    patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
):
    tr = _mk()
    try:
        tr.translate_raw("Hello world", "en", "vi")
        msg = "(khong raise)"
    except AllProvidersBlocked as e:
        msg = str(e)
    except Exception as e:  # noqa: BLE001
        msg = f"{type(e).__name__}: {e}"
    errs = list(tr.stats.get("errors", []))

check("L7 thong bao user co 'Google tạm chặn — tự thử lại lúc 23:22'", "Google tạm chặn — tự thử lại lúc 23:22" in msg, msg[:300])
check("L8 khong ro ri gio UTC 16:22", "16:22" not in msg, msg[:300])
check("L9 thong bao user KHONG co 'HTTP' / '429'", "HTTP" not in msg and "429" not in msg, msg[:300])
check("L10 stats errors (bao cao) KHONG co 'HTTP'/'429'", all("HTTP" not in e and "429" not in e for e in errs), repr(errs))

# _user_msg: ma HTTP bi bo khoi chuoi cho user
for raw, want_absent in [
    ("Google trả HTTP 503", "HTTP"),
    ("Google từ chối đoạn này (HTTP 400)", "HTTP"),
    ("google: Google giới hạn tốc độ (HTTP 429)", "429"),
    ("429 Too Many Requests", "429"),
]:
    out = T._user_msg(raw)
    check(f"L11 _user_msg({raw!r}) -> {out!r}", want_absent not in out and out.strip())

# translator.py: 'MyMemory' chi con trong khoi chuyen doi _REMOVED_PROVIDERS
src = (ROOT / "app" / "translator.py").read_text(encoding="utf-8").splitlines()
hits = [i + 1 for i, line in enumerate(src) if re.search("mymemory", line, re.I)]
idx = next(i for i, line in enumerate(src) if line.startswith("_REMOVED_PROVIDERS"))
allowed = set(range(idx - 2, idx + 2))
check("L12 'MyMemory' trong translator.py chi o khoi chuyen doi (_REMOVED_PROVIDERS)",
      hits and all(h in allowed for h in hits), f"hits={hits} allowed={sorted(allowed)}")

# Cac chuoi user trong warn_i18n khong co ma HTTP
bad = [k for k, v in W.TEMPLATES.items() for lg, s in v.items() if re.search(r"HTTP \d{3}|\(429\)", s)]
bad += [k for k, (en, fr) in W.ERROR_TITLES.items() if re.search(r"HTTP \d{3}|\(429\)", en + fr)]
check("L13 warn_i18n: 0 chuoi user co ma HTTP", not bad, repr(bad))

print(f"\nPASSED {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
