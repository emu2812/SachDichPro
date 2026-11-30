"""MINORFIX-C F3-notice (C-GUI, 2026-11-30).

C-CHR (do tren PC that, Chrome 158): o che do "Ho so Chrome hang ngay", Chrome hoi
"Cho phep" o MOI ket noi; chua bam trong 15 s -> RealProfileDriver raise
GoogleBrowserUnavailableError(CONSENT_PENDING_MESSAGE) va translator tu chuyen sang
ho so rieng cua app. Truoc day cau nay CHI vao log + google_browser_note -> user
khong biet. Nay: bao NGAY qua on_provider_notice, 1 LAN / phien; loi khac (khong
phai cho Cho phep) -> cau chung 'real_profile_fallback'; ket noi lai duoc -> lan
loi sau lai bao 1 lan. Goi HAM THAT Translator._get_browser_worker (chi gia
build_clients / SystemBrowserClient - khong mo Chrome that, khong mang).
Chay: python tests/test_minorc_gui_f3_notice.py
"""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import _isolate  # noqa: F401
except ImportError:  # pragma: no cover
    _isolate = None
sys.path.insert(0, os.path.dirname(HERE))

from app import i18n  # noqa: E402
from app import system_browser as SB  # noqa: E402
from app import translator as T  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.google_browser import GoogleBrowserUnavailableError  # noqa: E402

PASSED, FAILED = [], []


def check(name, cond, extra=""):
    (PASSED if cond else FAILED).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


class RealProfileDriver:  # ten lop = ten that -> _cap_browser_start tra False (human_wait)
    pass


class OwnDriver:
    start_timeout = 20.0
    connect_timeout = 20.0


STATE = {"real_err": None, "starts": []}


class FakeClient:
    def __init__(self, drv, label=None, on_verification_needed=None):
        self.drv, self.label = drv, label

    def start(self):
        STATE["starts"].append(self.label)
        if isinstance(self.drv, RealProfileDriver) and STATE["real_err"]:
            raise GoogleBrowserUnavailableError(STATE["real_err"])
        return True

    def close(self):
        pass


def fake_build_clients(settings, on_consent_needed=None):
    return [("Chrome hằng ngày", RealProfileDriver, None), ("Chrome (hồ sơ riêng)", OwnDriver, None)]


SB.build_clients = fake_build_clients
SB.SystemBrowserClient = FakeClient
if not hasattr(SB, "CONSENT_PENDING_MESSAGE"):  # cay cu
    SB.CONSENT_PENDING_MESSAGE = "Chrome hằng ngày chưa cho phép kết nối"
CONSENT = SB.CONSENT_PENDING_MESSAGE


def mk_tr():
    d = tempfile.mkdtemp(prefix="f3n-", dir=os.environ.get("TMPDIR"))
    tr = T.Translator(
        {"translate_provider": "google", "google_browser": "real_profile", "medical_glossary": False},
        tm=T.TranslationMemory(os.path.join(d, "tm.db")),
    )
    tr._system_browser_possible = lambda: True
    got = []
    tr.on_provider_notice = lambda p, t: got.append((p, t))
    return tr, got


def open_google(tr):
    tr._browser_worker = None
    return tr._get_browser_worker()


# 1. cho "Cho phep" -> ho so rieng + bao 1 lan
STATE["real_err"] = CONSENT
tr1, got1 = mk_tr()
w = open_google(tr1)
check("F1 Chrome hang ngay cho Cho phep -> tu dung ho so rieng", w is not None and w.label == "Chrome (hồ sơ riêng)",
      getattr(w, "label", None))
check("F2 bao user NGAY qua on_provider_notice dung 1 lan", len(got1) == 1, got1)
txt = got1[0][1] if got1 else ""
check("F3 cau bao = real_profile_consent_pending (noi bam Cho phep + lan nay dung ho so rieng)",
      "Cho phép" in txt and "hồ sơ Chrome riêng" in txt, txt[:90])
check("F4 provider_notices['google'] co cau bao", tr1.provider_notices.get("google") == txt)
en = W.render(txt, "en") if txt else ""
fr = W.render(txt, "fr") if txt else ""
check("F5 hien tieng Anh dung", "Allow" in en and "own Chrome profile" in en, en[:80])
check("F6 hien tieng Phap dung", "Autoriser" in fr and "propre profil Chrome" in fr, fr[:80])
# 2. mo Google lan nua (cung file) + file thu 2 -> KHONG bao lai
open_google(tr1)
check("F7 mo Google lan 2 cung dot: khong bao lai", len(got1) == 1, len(got1))
tr2, got2 = mk_tr()
open_google(tr2)
check("F8 file/dot thu 2 trong cung phien: khong bao lai (1 lan / phien)", got2 == [], got2)
# 3. Chrome hang ngay ket noi duoc -> co duoc xoa; lan loi sau (loi khac) -> bao cau chung
STATE["real_err"] = None
tr3, got3 = mk_tr()
w3 = open_google(tr3)
check("F9 user da bam Cho phep -> dung Chrome hang ngay, khong bao gi", w3.label == "Chrome hằng ngày" and got3 == [],
      (w3.label, got3))
STATE["real_err"] = "Chrome hằng ngày đã tắt gỡ lỗi từ xa"
tr4, got4 = mk_tr()
open_google(tr4)
t4 = got4[0][1] if got4 else ""
check("F10 sau khi da ket noi duoc, loi KHAC -> bao lai 1 lan (cau chung real_profile_fallback)",
      len(got4) == 1 and "chrome://inspect" in t4 and "hồ sơ Chrome riêng" in t4, got4)
check("F11 cau chung co ban en/fr", "everyday Chrome" in W.render(t4, "en") and "Chrome habituel" in W.render(t4, "fr"))
# 4. loi o ho so RIENG (khong phai cho nguoi) -> khong bao 'Chrome hang ngay'
T._set_real_profile_notice(False) if hasattr(T, "_set_real_profile_notice") else None
SB.build_clients = lambda settings, on_consent_needed=None: [("Chrome (hồ sơ riêng)", OwnDriver, None)]
tr5, got5 = mk_tr()
open_google(tr5)
check("F12 che do thuong (khong phai Chrome hang ngay): khong co cau bao nao", got5 == [], got5)
# 5. goi y trong Cai dat noi Chrome hoi Cho phep moi lan ket noi
hv = i18n.STRINGS["vi"]["hint_real_profile"] if hasattr(i18n, "STRINGS") else ""
if not hv:
    hv = i18n.tr("hint_real_profile", "vi") if hasattr(i18n, "tr") else ""
he = i18n.STRINGS["en"]["hint_real_profile"] if hasattr(i18n, "STRINGS") else ""
hf = i18n.STRINGS["fr"]["hint_real_profile"] if hasattr(i18n, "STRINGS") else ""
check("F13 goi y vi: Chrome hoi 'Cho phep' moi lan ket noi", "Mỗi lần" in hv and "Cho phép" in hv, hv[-80:])
check("F14 goi y en", "Each time" in he and "Allow" in he, he[-70:])
check("F15 goi y fr", "chaque connexion" in hf and "Autoriser" in hf, hf[-70:])

print(f"\nPASSED {len(PASSED)}/{len(PASSED) + len(FAILED)}")
if FAILED:
    print("FAILED:", FAILED)
    sys.exit(1)
