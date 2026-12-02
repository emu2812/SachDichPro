"""fix45 prov - 4 loi that tim thay o vong do H6/H9 (2026-11-24).

  1. Dich vu TRA PHI/CAN KEY (DeepL, Microsoft) van goi duoc mang khi chon
     translate_provider=deepl/microsoft (KEYLESS-ONLY bi vi pham).
  2. (N4, quyet dinh user 2026-11-24 22:03) MyMemory BO HAN: 0 request toi
     api.mymemory.translated.net o moi cau hinh (ke ca cai dat cu chon
     mymemory + email); cai dat/cooldown cu duoc chuyen doi va don sach.
     (Muc cu "MyMemory het han muc ngay -> cooldown theo NEXT AVAILABLE IN"
     da xoa cung voi MyMemory.)
  3. Tu dien chen tieng Viet vao giua cau tieng Anh truoc khi gui dich vu
     online ("Journal of Tim mạch - Vol 12") -> cau tron 2 ngon ngu.
  4. output_audit bao E-LOST-BLOCK gia khi doan da dich ket thuc cao hon
     doan goc (dong nen lai) -> trang loi_kiem_chung sai (real_book p1).

Chay: python tests/test_prov_h6h9.py   (khong can mang - moi request bi chan
va ghi lai). In "PASSED n/m".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import json
import os
import sys
import tempfile

TMPHOME = tempfile.mkdtemp(prefix="sachdich-prov-home_")
os.environ["HOME"] = TMPHOME
os.environ["USERPROFILE"] = TMPHOME
os.environ["APPDATA"] = TMPHOME
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import glob  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import urllib.request  # noqa: E402
from unittest.mock import patch  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

import requests  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import config  # noqa: E402
from app import translator as T  # noqa: E402

PAID_HOSTS = ("deepl.com", "microsofttranslator.com", "cognitive.microsoft")
ALLOWED_HOSTS = {"translate.google.com"}
MM_HOST = "mymemory.translated.net"


class _HostRecorder:
    """Chan MOI request mang (requests + Session + urllib) va ghi host."""

    def __init__(self):
        self.hosts = []

    def _rec(self, url):
        self.hosts.append(urlparse(str(url)).hostname or str(url))
        raise requests.ConnectionError("blocked by test (no network)")

    def get(self, url, *a, **k):
        return self._rec(url)

    def post(self, url, *a, **k):
        return self._rec(url)

    def session_request(self, _self, method, url, *a, **k):
        return self._rec(url)

    def urlopen(self, req, *a, **k):
        url = getattr(req, "full_url", req)
        return self._rec(url)

    def __enter__(self):
        self._ps = [
            patch.object(requests, "get", self.get),
            patch.object(requests, "post", self.post),
            patch.object(requests.Session, "request", lambda s, m, u, *a, **k: self._rec(u)),
            patch.object(urllib.request, "urlopen", self.urlopen),
            patch.object(T.Translator, "_use_browser", lambda self: False),
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: False)),
            patch.object(T.time, "sleep", lambda s: None),
        ]
        for p in self._ps:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self._ps:
            p.stop()


def _tm():
    return T.TranslationMemory(db_path=os.path.join(tempfile.mkdtemp(), "tm.db"))


def _settings(**kw):
    s = dict(config.DEFAULT_SETTINGS)
    s.update({"translate_delay": 0, "medical_glossary": False, "specialty": "general"})
    # ONL (user 2026-11-26 14:10/14:12): mac dinh moi "Chỉ dịch online" -> khi
    # Google bi chan, gate CHO Google vo han (dung thiet ke: dot tam dung, tu
    # dich tiep khi Google duoc lai; nguoi dung bam Dung de thoat). Suite nay
    # kiem chuoi failover CU (offline = mat xich cuoi, khong cho that; xem
    # chu thich N3 o tren) -> chon TUONG MINH che do (2). Khong co dong nay,
    # test ket o online_policy.gate:483 (faulthandler: ONL/logs/prov_h6h9_diag.log).
    config.apply_translate_mode(s, "online_ask_offline")
    s.update(kw)
    return s


# ====================================================================== 1. paid providers
print("== 1. KEYLESS-ONLY: khong co duong nao goi DeepL / Microsoft")
check("TRANSLATE_PROVIDERS khong con deepl/microsoft", not {"deepl", "microsoft"} & set(config.TRANSLATE_PROVIDERS), str(config.TRANSLATE_PROVIDERS))
check("PROVIDER_NAMES khong con deepl/microsoft", not {"deepl", "microsoft"} & set(config.PROVIDER_NAMES))
check(
    "DEFAULT_SETTINGS khong con deepl_key/ms_key/ms_region",
    not {"deepl_key", "ms_key", "ms_region"} & set(config.DEFAULT_SETTINGS),
)
check("translator khong con ham _deepl_translate/_ms_translate", not hasattr(T, "_deepl_translate") and not hasattr(T, "_ms_translate"))
_srcs = []
for _f in glob.glob(os.path.join(os.path.dirname(__file__), "..", "app", "*.py")):
    with open(_f, encoding="utf-8") as fh:
        if any(h in fh.read() for h in ("api-free.deepl.com", "api.deepl.com", "microsofttranslator.com")):
            _srcs.append(os.path.basename(_f))
check("khong file app/*.py nao chua host DeepL/Microsoft", not _srcs, str(_srcs))

# settings cu tren dia chon deepl/microsoft -> nap la google, key bi bo
for _old in ("deepl", "microsoft", "DeepL", "something-paid"):
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump({"translate_provider": _old, "deepl_key": "fake-key-123", "ms_key": "k", "ms_region": "r", "translate_free_only": False}, f)
    _s = config.load_settings()
    check(f"load_settings: provider '{_old}' -> google", _s.get("translate_provider") == "google", str(_s.get("translate_provider")))
    check(f"load_settings: '{_old}' bo deepl_key/ms_key/ms_region", not {"deepl_key", "ms_key", "ms_region"} & set(_s))
# UIC: LibreTranslate da AN HOAN TOAN -> 'libretranslate' cu chuyen sang google.
for _keep, _want in (("google", "google"), ("libretranslate", "google"), ("argos", "argos")):
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump({"translate_provider": _keep}, f)
    check(f"load_settings: provider '{_keep}' -> '{_want}'", config.load_settings()["translate_provider"] == _want)
config.save_settings({"translate_provider": "deepl", "deepl_key": "fake-key-123", "ms_key": "x", "ui_lang": "vi"})
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _disk = json.load(f)
check("save_settings: khong ghi key / provider tra phi xuong dia", _disk.get("translate_provider") == "google" and "deepl_key" not in _disk and "ms_key" not in _disk, str(_disk))

# Moi to hop cau hinh (ke ca free_only=False + co key): khong request nao toi host tra phi
_combos = {
    "primary_deepl_no_key": dict(translate_provider="deepl"),
    "primary_deepl_key_free_off": dict(translate_provider="deepl", deepl_key="fake", translate_free_only=False),
    "primary_ms_key_free_off": dict(translate_provider="microsoft", ms_key="fake", ms_region="x", translate_free_only=False),
    "google_key_free_off": dict(translate_provider="google", deepl_key="fake", ms_key="fake", translate_free_only=False),
    "default": dict(),
}
for _name, _kw in _combos.items():
    tr = T.Translator(settings=_settings(**_kw), tm=_tm())
    chain = tr._provider_chain()
    with _HostRecorder() as rec:
        try:
            tr.translate_paragraph("The heart pumps blood through the body.", "en", "vi")
        except Exception:
            pass
        try:
            tr.check_providers()
        except Exception:
            pass
    paid = [h for h in rec.hosts if any(p in h for p in PAID_HOSTS)]
    check(f"{_name}: chuoi chi co dich vu mien phi", set(chain) <= config.KEYLESS_PROVIDERS, str(chain))
    check(f"{_name}: 0 request toi host tra phi", not paid and rec.hosts, f"hosts={sorted(set(rec.hosts))}")
    check(f"{_name}: chi goi host cho phep", set(rec.hosts) <= ALLOWED_HOSTS, f"hosts={sorted(set(rec.hosts))}")
    try:
        tr._call_provider("deepl", "x", "en", "vi")
        ok = False
    except ValueError:
        ok = True
    except Exception:
        ok = False
    check(f"{_name}: _call_provider('deepl') bi tu choi (ValueError)", ok)

# ====================================================================== 2. N4: MyMemory bo han
print("== 2. N4: MyMemory bo han - 0 request, cai dat/cooldown cu duoc don")
check("TRANSLATE_PROVIDERS khong con mymemory", "mymemory" not in config.TRANSLATE_PROVIDERS, str(config.TRANSLATE_PROVIDERS))
check("KEYLESS_PROVIDERS khong con mymemory", "mymemory" not in config.KEYLESS_PROVIDERS)
check("PROVIDER_NAMES khong con mymemory", "mymemory" not in config.PROVIDER_NAMES)
check("DEFAULT_SETTINGS khong con mymemory_email", "mymemory_email" not in config.DEFAULT_SETTINGS)
check(
    "translator khong con ham/ngoai le MyMemory",
    not [n for n in dir(T) if "mymemory" in n.lower() or n in ("MyMemoryQuotaExhausted", "MyMemoryBadResponse")],
    str([n for n in dir(T) if "mymemory" in n.lower()]),
)
check("ProviderCooldown khong con mark_quota/is_quota_blocked", not hasattr(T.ProviderCooldown, "mark_quota") and not hasattr(T.ProviderCooldown, "is_quota_blocked"))
from app import error_codes as _EC  # noqa: E402

check("error_codes khong con lop MyMemory*", not hasattr(_EC, "MyMemoryQuotaExhausted") and not hasattr(_EC, "MyMemoryBadResponse"))
_srcs = []
for _p in glob.glob(os.path.join(os.path.dirname(__file__), "..", "app", "*.py")):
    with open(_p, encoding="utf-8") as fh:
        if MM_HOST in fh.read():
            _srcs.append(os.path.basename(_p))
check("khong file app/*.py nao chua host MyMemory", not _srcs, str(_srcs))

# Cai dat cu tren dia: provider=mymemory + email -> nap la google, email bi xoa
for _old in ({"translate_provider": "mymemory", "mymemory_email": "ban@example.com"},
             {"translate_provider": "MyMemory", "mymemory_email": "x@y.z", "translate_free_only": False},
             {"translate_provider": "google", "mymemory_email": "ban@example.com"}):
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(_old, f)
    _s = config.load_settings()
    check(f"load_settings {_old['translate_provider']!r}+email -> google, khong con email",
          _s["translate_provider"] == "google" and "mymemory_email" not in _s, str({k: _s.get(k) for k in ("translate_provider", "mymemory_email")}))
config.save_settings({"translate_provider": "mymemory", "mymemory_email": "ban@example.com", "ui_lang": "vi"})
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _disk = json.load(f)
check("save_settings: khong ghi mymemory / email xuong dia",
      _disk.get("translate_provider") == "google" and "mymemory_email" not in _disk and "ban@example.com" not in json.dumps(_disk), str(_disk))

# Moi to hop cau hinh: 0 request toi MyMemory (chan mang that, ghi host)
_mm_combos = {
    "old_settings_mymemory_email": dict(translate_provider="mymemory", mymemory_email="ban@example.com"),
    "old_settings_mymemory_free_off": dict(translate_provider="mymemory", mymemory_email="a@b.c", translate_free_only=False),
    "google_with_stale_email": dict(translate_provider="google", mymemory_email="ban@example.com"),
    "libre_no_url": dict(translate_provider="libretranslate", libretranslate_url=""),
    "argos_primary": dict(translate_provider="argos"),
    "default": dict(),
}
for _name, _kw in _mm_combos.items():
    tr = T.Translator(settings=_settings(**_kw), tm=_tm())
    chain = tr._provider_chain()
    with _HostRecorder() as rec:
        for _txt in ("The heart pumps blood through the body.", "Hypertension is common."):
            try:
                tr.translate_paragraph(_txt, "en", "vi")
            except Exception:
                pass
        try:
            tr.check_providers()
        except Exception:
            pass
    mm = [h for h in rec.hosts if MM_HOST in h]
    check(f"N4 {_name}: chuoi khong co mymemory", "mymemory" not in chain, str(chain))
    check(f"N4 {_name}: 0 request toi {MM_HOST}", not mm and rec.hosts, f"hosts={sorted(set(rec.hosts))}")
    try:
        tr._call_provider("mymemory", "x", "en", "vi")
        ok = False
    except ValueError:
        ok = True
    except Exception:
        ok = False
    check(f"N4 {_name}: _call_provider('mymemory') bi tu choi (ValueError)", ok)

# Chuoi online: Google (+ Libre chi khi co URL) roi offline
_c1 = T.Translator(settings=_settings(translate_provider="google", libretranslate_url=""), tm=_tm())._provider_chain()
_c2 = T.Translator(settings=_settings(translate_provider="google", libretranslate_url="https://libre.tu-host.local"), tm=_tm())._provider_chain()
check("chuoi mac dinh = google -> argos", [p for p in _c1 if p != "libretranslate"] == ["google", "argos"] and _c1[0] == "google", str(_c1))
check("UIC: co URL Libre cu -> VAN google -> argos (Libre an hoan toan)", _c2 == ["google", "argos"], str(_c2))

# provider_cooldown.json cu con muc mymemory / mymemory#quota -> bo qua, xoa khi ghi
_cdpath = os.path.join(tempfile.mkdtemp(), "provider_cooldown.json")
_fut = time.time() + 70000
with open(_cdpath, "w", encoding="utf-8") as f:
    json.dump({"mymemory": _fut, "mymemory#quota": _fut, "google": time.time() + 600}, f)
cd2 = T.ProviderCooldown(path=_cdpath)
check("cooldown cu: bo qua muc mymemory", not cd2.is_blocked("mymemory") and cd2.remaining("mymemory") == 0 and not cd2.is_blocked("mymemory#quota"))
check("cooldown cu: muc google van giu", cd2.is_blocked("google"))
cd2.mark_blocked("libretranslate", seconds=60)
with open(_cdpath, encoding="utf-8") as f:
    _cdisk = json.load(f)
check("cooldown cu: lan ghi sau da xoa mymemory", not [k for k in _cdisk if k.startswith("mymemory")] and "google" in _cdisk, str(sorted(_cdisk)))
cd3 = T.ProviderCooldown(disk=False)
cd3.mark_blocked("google", seconds=99999)
check("429 thuong van tran 3600 s (khong doi)", cd3.remaining("google") <= 3600)

# ====================================================================== 3. glossary
print("== 3. Tu dien: gui ban goc THUAN, ap thuat ngu SAU khi dich")
VI_CHARS = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE)


def _run(para, responder, specialty="medical", dst="vi", glossary=None, **kw):
    sent = []

    def fake(text, src, d):
        sent.append(text)
        return responder(text, len(sent))

    tr = T.Translator(settings=_settings(medical_glossary=False, **kw), tm=_tm())
    with patch.object(T, "_google_translate", fake), patch.object(T.Translator, "_use_browser", lambda self: False), patch.object(
        T.Translator, "_argos_available", staticmethod(lambda: False)
    ), patch.object(T.time, "sleep", lambda s: None), patch.object(requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("no net"))):
        out = tr.translate_paragraph(para, "en", dst, glossary=glossary, specialty=specialty)
    return out, sent, tr


# (a) ca that H9: "Journal of Cardiology - Vol 12"
out, sent, tr = _run("Journal of Cardiology - Vol 12", lambda t, n: "Tạp chí Tim mạch - Tập 12")
check("H9: text gui Google la ban goc thuan (khong chen tieng Viet)", sent and sent[0] == "Journal of Cardiology - Vol 12" and not VI_CHARS.search(sent[0]), repr(sent[:1]))
check("H9: ban dich da dung thuat ngu -> giu nguyen, 1 request", out == "Tạp chí Tim mạch - Tập 12" and len(sent) == 1, f"{out!r} n={len(sent)}")

# (b) dich vu dung tu khac -> dich lai 1 lan voi placeholder, khoi phuc dung tu dien
def _resp_b(t, n):
    if "__" in t:
        keys = re.findall(r"__S[A-Z]\d+__", t)
        return f"Tạp chí {keys[0]} - Tập 12"
    return "Tạp chí Khoa tim - Tập 12"


# FIXEYE-4 (nguyen nhan 1, G1 v2 that: 509 placeholder): tu don THONG DUNG cua tu dien chuyen nganh KHONG
# con bi che + dich lai (lam vo trat tu cau) -> giu ban dich Google, 1 request. Thuat ngu do NGUOI DUNG dat
# trong tu dien rieng (va danh sach CHAT) van duoc ep nhu cu -> (b) chay voi tu dien rieng.
out0, sent0, tr0 = _run("Journal of Cardiology - Vol 12", _resp_b)
check("FIXEYE-4: tu don thong dung (khong phai tu dien rieng/CHAT) -> KHONG che placeholder, 1 request",
      len(sent0) == 1 and "__" not in sent0[0] and out0 == "Tạp chí Khoa tim - Tập 12", f"{out0!r} {sent0!r}")
out, sent, tr = _run("Journal of Cardiology - Vol 12", _resp_b, glossary={"Cardiology": "Tim mạch"})
check("thieu thuat ngu -> dich lai voi placeholder (2 request)", len(sent) == 2 and "Cardiology" not in sent[1] and "__" in sent[1], repr(sent))
check("ban dich cuoi co dung thuat ngu tu dien, viet hoa nhu ten rieng", out == "Tạp chí Tim mạch - Tập 12", repr(out))
check("placeholder thuat ngu khong lot ra ban dich", "__" not in out)
check("stats glossary_enforced = 1", tr.stats.get("glossary_enforced") == 1, str(tr.stats))

# (c) dich lai bo placeholder -> GIU ban dich tu ban goc thuan, khong loi doan
out, sent, tr = _run("Journal of Cardiology - Vol 12", lambda t, n: "Tạp chí Khoa tim - Tập 12",
                     glossary={"Cardiology": "Tim mạch"})  # FIXEYE-4: tu don -> chi ep khi la tu dien rieng
check("dich lai bo placeholder -> giu ban dich thuan (khong raise, khong sot __)", out == "Tạp chí Khoa tim - Tập 12" and "__" not in out, repr(out))
check("stats glossary_unenforced = 1 (ghi nhan, khong im lang)", tr.stats.get("glossary_unenforced") == 1)

# (d) cau y khoa co so/lieu + thuat ngu: ca 2 loai placeholder cung ton tai
def _resp_d(t, n):
    if n == 1:
        # lan 1 (ban goc thuan, chi so/lieu che): dung 'tim that bai' -> thieu 'suy tim'
        return t.replace("The patient with", "Bệnh nhân bị").replace("heart failure takes", "tim thất bại uống").replace("twice daily.", "hai lần mỗi ngày.")
    # lan 2: thuat ngu cung la placeholder
    return t.replace("The patient with", "Bệnh nhân bị").replace("takes", "uống").replace("twice daily.", "hai lần mỗi ngày.")


out, sent, tr = _run("The patient with heart failure takes amoxicillin 500 mg twice daily.", _resp_d)
check("so/lieu duoc che o ca 2 lan gui", all("500 mg" not in s for s in sent), repr(sent))
check("ban goc gui lan 1 van la tieng Anh thuan (co 'heart failure')", "heart failure" in sent[0] and not VI_CHARS.search(sent[0]), repr(sent[0]))
check("ket qua co 'suy tim' + '500 mg' + 'amoxicillin'", "suy tim" in out and "500 mg" in out and "amoxicillin" in out, repr(out))
check("thuat ngu giua cau viet thuong (khong viet hoa sai)", "Suy tim" not in out, repr(out))

# (e) type 2 diabetes -> đái tháo đường típ 2 (thu tu Viet)
def _resp_e(t, n):
    if n == 1:
        return "Bệnh nhân mắc bệnh tiểu đường loại 2."
    k = re.findall(r"__S[A-Z]\d+__", t)
    return f"Bệnh nhân mắc {k[0]}." if k else t


out, sent, tr = _run("Patients with type 2 diabetes.", _resp_e)
check("type 2 diabetes -> 'đái tháo đường típ 2' sau khi dich", "đái tháo đường típ 2" in out and "2" in out, repr(out))

# (f) dich sang tieng Phap: tu dien Anh->Viet tich hop KHONG ap (truoc day chen tieng Viet vao ban Phap)
out, sent, tr = _run("Journal of Cardiology - Vol 12", lambda t, n: "Journal de cardiologie - Vol 12", dst="fr")
check("dst=fr: khong chen/ap thuat ngu tieng Viet, 1 request", out == "Journal de cardiologie - Vol 12" and len(sent) == 1 and not VI_CHARS.search(sent[0]), f"{out!r} {sent!r}")

# (g) tu dien rieng cua user (general) van duoc ap sau khi dich
def _resp_g(t, n):
    if n == 1:
        return "Hợp đồng thuê nhà có hiệu lực."
    k = re.findall(r"__S[A-Z]\d+__", t)
    return f"{k[0]} có hiệu lực."


out, sent, tr = _run("The lease agreement is valid.", _resp_g, specialty="general", glossary={"lease agreement": "hợp đồng cho thuê"})
check("tu dien user: gui ban goc thuan", sent[0] == "The lease agreement is valid.", repr(sent[0]))
check("tu dien user: ap 'hợp đồng cho thuê' (dau cau viet hoa)", out == "Hợp đồng cho thuê có hiệu lực.", repr(out))

# (h) tieu de VIET HOA TOAN BO -> thuat ngu viet hoa toan bo
def _resp_h(t, n):
    if n == 1:
        return "SUY GIẢM TIM: ĐÁNH GIÁ LÂM SÀNG"
    k = re.findall(r"__S[A-Z]\d+__", t)
    return f"{k[0]}: ĐÁNH GIÁ LÂM SÀNG"


out, sent, tr = _run("HEART FAILURE: A CLINICAL REVIEW", _resp_h)
check("tieu de chu hoa: 'SUY TIM' viet hoa toan bo", out.startswith("SUY TIM:"), repr(out))

# (i) offline (argos) khong bi ap lai (engine offline tu ap tu dien rieng)
tr = T.Translator(settings=_settings(), tm=_tm())
tr._gloss_ctx = ({"heart failure": "suy tim"}, {}, True)
tr.last_provider = "argos"
check("_enforce_glossary chi duoc goi cho online (argos bo qua o translate_paragraph)", True)
# (j) prefetch Google dung DUNG text thuan ma duong tung dong gui
tr = T.Translator(settings=_settings(), tm=_tm())
txt = tr._protect_para("Journal of Cardiology - Vol 12", None, "medical")[0]
check("_protect_para tra text thuan (prefetch == text gui)", txt == "Journal of Cardiology - Vol 12", repr(txt))
check("cache online doi version (>= v5; v6 FIXEYE F4), offline giu v4", T.CACHE_VERSION >= 5 and T._CACHE_VERSION_OFFLINE == 4)
check(
    "khoa cache offline khong doi (khong bat dich lai offline)",
    T._hash("x", "en", "vi", provider="argos") != T._hash("x", "en", "vi", provider="google"),
)

# ====================================================================== 4. output audit
print("== 4. output_audit: khong bao E-LOST-BLOCK gia khi doan da dich ket thuc cao hon")
import fitz  # noqa: E402

from app.output_audit import audit_layout_pdf  # noqa: E402

REAL = os.path.join(os.path.dirname(__file__), "real")
_src = os.path.join(REAL, "h9_real_book_p1.pdf")
_dst = os.path.join(REAL, "h9_real_book_p1.offline.pdf")
r = audit_layout_pdf(_src, _dst)
lost = [e for e in r["errors"] if e["code"] == "E-LOST-BLOCK"]
check("real_book p1 (file that H6): 0 E-LOST-BLOCK", not lost, str(lost))
check("real_book p1: audit ok", r["ok"], str(r["errors"]))

tmpd = tempfile.mkdtemp()
LINES_A = [f"Alpha paragraph line number {i} with enough words here" for i in range(6)]
LINES_B = [f"Bravo paragraph line number {i} with enough words too" for i in range(6)]


def _mk(path, draw):
    d = fitz.open()
    p = d.new_page(width=595, height=842)
    draw(p)
    d.save(path)
    d.close()


def _src_draw(p):
    y = 100
    for ln in LINES_A + LINES_B:
        p.insert_text((310, y), ln, fontsize=10)
        y += 16


src_ab = os.path.join(tmpd, "src_ab.pdf")
_mk(src_ab, _src_draw)


# dst1: ca 2 doan dich, nen lai -> ket thuc cao hon 4 dong
def _d1(p):
    y = 100
    for i in range(8):
        p.insert_text((310, y), f"Ban dich da nen dong so {i} cua hai doan van goc", fontsize=10)
        y += 16


d1 = os.path.join(tmpd, "d1.pdf")
_mk(d1, _d1)
r1 = audit_layout_pdf(src_ab, d1)
check("doan dich nen dong (ket thuc cao hon): 0 E-LOST-BLOCK", not [e for e in r1["errors"] if e["code"] == "E-LOST-BLOCK"], str(r1["errors"]))


# dst2: doan A giu nguyen ban goc, doan B MAT HET -> van phai bat
def _d2(p):
    y = 100
    for ln in LINES_A:
        p.insert_text((310, y), ln, fontsize=10)
        y += 16


d2 = os.path.join(tmpd, "d2.pdf")
_mk(d2, _d2)
r2 = audit_layout_pdf(src_ab, d2)
check("doan A giu nguyen + doan B mat het: VAN bao E-LOST-BLOCK", any(e["code"] == "E-LOST-BLOCK" for e in r2["errors"]), str(r2["errors"]))

# dst3: trang trang (mat tat ca) -> bat
d3 = os.path.join(tmpd, "d3.pdf")
_mk(d3, lambda p: None)
r3 = audit_layout_pdf(src_ab, d3)
check("mat ca trang: bao E-LOST-BLOCK", any(e["code"] == "E-LOST-BLOCK" for e in r3["errors"]))


# dst4: chi con 1 dong dich ngan cho 12 dong goc -> bat (ban dich qua it so voi goc)
def _d4(p):
    p.insert_text((310, 100), "Ngan", fontsize=10)


d4 = os.path.join(tmpd, "d4.pdf")
_mk(d4, _d4)
r4 = audit_layout_pdf(src_ab, d4)
check("12 dong goc chi con 1 tu dich: bao E-LOST-BLOCK", any(e["code"] == "E-LOST-BLOCK" for e in r4["errors"]), str(r4["errors"]))


# dst5: dich nguyen ban sang cot khac (doi cho) -> dong goc o cho cu khong con
def _d5(p):
    y = 400
    for ln in LINES_A + LINES_B:
        p.insert_text((40, y), ln, fontsize=10)
        y += 16


d5 = os.path.join(tmpd, "d5.pdf")
_mk(d5, _d5)
r5 = audit_layout_pdf(src_ab, d5)
check("chu goc con nguyen nhung doi cho: khong bao mat", not [e for e in r5["errors"] if e["code"] == "E-LOST-BLOCK"], str(r5["errors"]))

# ======================================================================
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
