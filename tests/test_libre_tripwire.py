"""UIC (quyet dinh coordinator theo user "online chi Google", da bo MyMemory):
LibreTranslate AN HOAN TOAN khoi giao dien va chuoi bo dich o MOI che do.

TRIPWIRE: settings CU co ``translate_provider="libretranslate"`` + URL may chu
rieng -> LibreTranslate KHONG BAO GIO duoc goi (ham _libre_translate, HTTP toi
URL do, ket noi socket toi cong do) o che do (1) chi online, (2) online + hoi
offline, (3) chi offline - ke ca khi Google loi. Gia tri URL cu GIU NGUYEN trong
settings.json (khong xoa, khong dung). Giao dien: khong co chu "Libre" o Cai dat.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_libre_tripwire.py
Khong can mang. In "PASSED n/m". Phan GUI tu bo qua neu khong co man hinh
(so tong voi lan chay du: co man hinh = 29).
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)

from app import offline_mt as OM  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


LIBRE_URL = "http://127.0.0.1:5999"
LIBRE_PORT = 5999
LIBRE_CALLS, GOOGLE_CALLS, OFFLINE_CALLS = [], [], []


def _libre_trip(*a, **k):
    LIBRE_CALLS.append(("_libre_translate", a[:1]))
    raise RuntimeError("TRIPWIRE LibreTranslate")


_real_connect = socket.socket.connect
_real_cc = socket.create_connection


def _sock_trip(self, addr, *a, **k):
    if isinstance(addr, tuple) and len(addr) >= 2 and addr[1] == LIBRE_PORT:
        LIBRE_CALLS.append(("socket", addr))
        raise ConnectionError("TRIPWIRE cong LibreTranslate")
    raise ConnectionError("TRIPWIRE mang (test khong dung mang)")


def _cc_trip(addr, *a, **k):
    if isinstance(addr, tuple) and len(addr) >= 2 and addr[1] == LIBRE_PORT:
        LIBRE_CALLS.append(("create_connection", addr))
    raise ConnectionError("TRIPWIRE mang (test khong dung mang)")


def _req_trip(self, method, url, *a, **k):
    if "5999" in str(url) or "libre" in str(url).lower():
        LIBRE_CALLS.append(("requests", str(url)))
    raise ConnectionError("TRIPWIRE requests")


class World:
    down = False

    def google(self, text, src, dst):
        GOOGLE_CALLS.append(text)
        if self.down:
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        return "GG: " + text


W = World()


def fake_offline(text, src, dst, terms=None):
    OFFLINE_CALLS.append(text)
    return "OFF: " + text


_P = [
    patch.object(T, "_libre_translate", _libre_trip),
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: W.google(*a, **k)),
    patch.object(T, "_argos_translate", fake_offline),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(socket.socket, "connect", _sock_trip),
    patch.object(socket, "create_connection", _cc_trip),
]
try:
    import requests  # noqa: E402

    _P.append(patch.object(requests.Session, "request", _req_trip))
except ImportError:
    pass
for _p in _P:
    _p.start()

WORK = tempfile.mkdtemp(prefix="libre_trip ")
OLD = {"translate_provider": "libretranslate", "libretranslate_url": LIBRE_URL, "translate_delay": 0,
       "google_batch": False, "medical_glossary": False, "specialty": "general", "src_lang": "en", "dst_lang": "vi"}
PARAS = ["The heart pumps blood through the body.", "Doctors measure blood pressure at each visit."]


def mk_tr(tag, mode, **extra):
    s = dict(OLD, **extra)
    config.apply_translate_mode(s, mode)
    config._migrate_keyless(s)

    def _bf(*a, **k):
        raise RuntimeError("khong mo trinh duyet trong test")

    return T.Translator(settings=s, tm=T.TranslationMemory(os.path.join(WORK, f"tm_{tag}.db")),
                        cooldown=T.ProviderCooldown(disk=False), browser_client_factory=_bf)


def run_bounded(fn, sec=15):
    box = {}

    def _r():
        try:
            box["out"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["err"] = e

    th = threading.Thread(target=_r, daemon=True)
    th.start()
    th.join(sec)
    return box, th.is_alive()


# ====================================================================== C. cau hinh
print("== C. danh sach dich vu / chuyen doi settings cu ==")
check("C1 TRANSLATE_PROVIDERS khong con LibreTranslate", "libretranslate" not in config.TRANSLATE_PROVIDERS
      and "libretranslate" not in config.KEYLESS_PROVIDERS, str(config.TRANSLATE_PROVIDERS))
check("C2 PROVIDER_NAMES khong con LibreTranslate", "libretranslate" not in config.PROVIDER_NAMES)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump(OLD, f)
_s = config.load_settings()
check("C3 settings cu chon 'libretranslate' -> nap thanh 'google'", _s.get("translate_provider") == "google",
      str(_s.get("translate_provider")))
config.save_settings(_s)
with open(config.SETTINGS_PATH, encoding="utf-8") as f:
    _disk = json.load(f)
check("C4 URL LibreTranslate cu GIU NGUYEN trong settings.json (khong xoa, khong dung)",
      _disk.get("libretranslate_url") == LIBRE_URL, str(_disk.get("libretranslate_url")))

# ====================================================================== 3 che do
for mode in ("online_only", "online_ask_offline", "offline_only"):
    print(f"== {mode}: Google tot / Google loi -> 0 lan goi LibreTranslate ==")
    LIBRE_CALLS.clear()
    GOOGLE_CALLS.clear()
    OFFLINE_CALLS.clear()
    W.down = False
    tr = mk_tr(mode + "_ok", mode, offline_fallback_policy="offline")
    chain = tr._provider_chain()
    check(f"{mode} K1 chuoi dich vu khong co LibreTranslate", "libretranslate" not in chain, str(chain))
    check(f"{mode} K2 chuoi online khong co LibreTranslate",
          "libretranslate" not in tr._provider_chain_online(with_offline=True))
    box, alive = run_bounded(lambda: [tr.translate_raw(p, "en", "vi") for p in PARAS])
    _exp = "OFF: " if mode == "offline_only" else "GG: "
    check(f"{mode} K3 dich binh thuong ({_exp.strip()}) va 0 lan goi Libre",
          not alive and box.get("out") == [_exp + p for p in PARAS] and not LIBRE_CALLS,
          f"{box.get('out') or box.get('err')!r} libre={LIBRE_CALLS}")
    # Google loi -> chuoi du phong KHONG BAO GIO sang LibreTranslate
    W.down = True
    tr2 = mk_tr(mode + "_down", mode, offline_fallback_policy="offline")
    box2, alive2 = run_bounded(lambda: tr2.translate_raw("Blood vessels carry oxygen.", "en", "vi"), 10)
    check(f"{mode} K4 Google loi (429) -> 0 lan goi LibreTranslate (ham/HTTP/socket)", not LIBRE_CALLS,
          f"libre={LIBRE_CALLS} ket_qua={(box2.get('out') or type(box2.get('err')).__name__)!r} cho={alive2}")
    # nut "Kiem tra nha cung cap": khong co dong LibreTranslate, khong goi
    W.down = False
    LIBRE_CALLS.clear()
    box3, alive3 = run_bounded(lambda: tr.check_providers(), 15)
    _provs = [r.get("provider") for r in (box3.get("out") or [])]
    check(f"{mode} K5 Kiem tra nha cung cap: khong co LibreTranslate, 0 lan goi",
          "libretranslate" not in _provs and not LIBRE_CALLS, f"{_provs} {LIBRE_CALLS}")
    # goi thang _call_provider("libretranslate") (ma cu) -> tu choi, khong goi mang
    LIBRE_CALLS.clear()
    try:
        tr._call_provider("libretranslate", "x", "en", "vi")
        _r = "khong raise"
    except Exception as e:  # noqa: BLE001
        _r = type(e).__name__
    check(f"{mode} K6 _call_provider('libretranslate') -> tu choi, 0 lan goi Libre", _r != "khong raise"
          and not LIBRE_CALLS, f"{_r} {LIBRE_CALLS}")

for _p in _P:
    _p.stop()
try:
    with patch.object(socket.socket, "connect", _sock_trip):
        LIBRE_CALLS.clear()
        try:
            T._libre_translate("x", "en", "vi", LIBRE_URL)
            _z = "khong raise"
        except RuntimeError:
            _z = "raise"
    check("Z _libre_translate that: luon raise, KHONG goi mang", _z == "raise" and not LIBRE_CALLS,
          f"{_z} {LIBRE_CALLS}")
except Exception as e:  # noqa: BLE001
    check("Z (loi)", False, repr(e))

# ====================================================================== G. giao dien
_has_display = bool(os.environ.get("DISPLAY")) or sys.platform.startswith("win")
if _has_display:
    print("== G. Cai dat: khong co LibreTranslate; Luu cai dat giu URL cu ==")
    import tkinter as tk  # noqa: E402

    from app import gui  # noqa: E402

    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(dict(OLD, ui_lang="vi"), f)
    with patch.object(gui, "open_verification_in_browser", return_value=True), \
            patch.object(gui.messagebox, "showinfo", return_value=None), \
            patch.object(gui.messagebox, "showwarning", return_value=None):
        app = gui.App()
        app.update()
        _vals = list(app.prov_combo.cget("values"))
        check("G1 o 'Dich vu dich' chi Google + Dich offline (khong Libre)",
              len(_vals) == 2 and not any("libre" in str(v).lower() for v in _vals), str(_vals))
        check("G2 khong con o nhap URL LibreTranslate", not hasattr(app, "libre_url_entry"))
        _txt = []

        def _walk(w):
            for c in w.winfo_children():
                try:
                    _txt.append(str(c.cget("text")))
                except tk.TclError:
                    pass
                _walk(c)

        _walk(app)
        check("G3 khong widget nao tren cua so co chu 'Libre'", not any("libre" in t.lower() for t in _txt))
        check("G4 dich vu hien = Google (settings cu chon Libre)", app.prov_combo.get() == app.t("prov_google"),
              app.prov_combo.get())
        try:
            app._save_settings()
        except Exception as e:  # noqa: BLE001
            print("  _save_settings:", repr(e))
        app.update()
        with open(config.SETTINGS_PATH, encoding="utf-8") as f:
            _d2 = json.load(f)
        check("G5 Luu cai dat: translate_provider=google, URL Libre cu giu nguyen",
              _d2.get("translate_provider") == "google" and _d2.get("libretranslate_url") == LIBRE_URL,
              f"{_d2.get('translate_provider')} {_d2.get('libretranslate_url')}")
        _ab = app.t("about_body", app="Sách Dịch Pro", ver="1.6.7")
        check("G6 Gioi thieu khong nhac LibreTranslate (vi/en/fr)",
              all("Libre" not in gui.i18n.STRINGS[lg]["about_body"] for lg in ("vi", "en", "fr")) and "Libre" not in _ab)
        app.destroy()
else:
    print("(khong co man hinh - bo qua G)")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
for n in failed:
    print("  FAIL:", n)
sys.exit(1 if failed else 0)
