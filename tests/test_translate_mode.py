"""ONL (quyet dinh user 2026-11-26 14:10 "Được đặt chỉ dịch online làm mặc định"
+ 14:12 "Vẫn phải thêm chế độ dịch offline khi muốn lựa chọn chứ"): MOT lua chon
3 che do dich ``translate_mode``:
  (1) "online_only"         - Chỉ dịch online (Google), MAC DINH
  (2) "online_ask_offline"  - Online, Google loi thi hoi dich offline (N3 cu)
  (3) "offline_only"        - Chỉ dịch offline, khong can mang

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_translate_mode.py
Khong can mang. In "PASSED n/m". Phan GUI tu bo qua neu khong co man hinh
(SO SANH TONG voi lan chay du truoc - xem ~/AGENTS.md).

Noi dung:
  M  - chuyen doi settings.json cu -> che do (khong file, file hong, v1.6.6
       khong khoa, online_only=False do ghi ca dict, online_only=True,
       offline_only=True, ca hai True, N3 da nho "offline", dich vu chinh
       offline, file moi co translate_mode, translate_mode la) + luu/nap lai.
  T1 - che do (1): TRIPWIRE moi loi vao bo dich offline -> 0 lan goi.
  T3 - che do (3): TRIPWIRE Google / socket / trinh duyet Google -> 0 lan goi.
  T2 - che do (2): Google loi -> N3 hoi (cho Google mac dinh).
  J  - doi che do GIUA DOT: doan da dich giu nguyen, doan chua dich theo che do moi.
       J3/T3d (FIXF-P/FIXM): google_batch BAT (mac dinh that) - trong mode3_scope 0 doan toi Google.
  O  - OCR khong bi anh huong (Tesseract that + model_store.list_ocr + ma nguon).
  G  - GUI: nut "Chế độ: …" o man chinh (3 lua chon, doi nhanh, nho qua khoi
       dong lai), 3 nut chon trong Cai dat, de nghi tai bo dich (dung luong,
       chat luong thap hon Google, canh bao Nhat/Trung/Han -> Viet y khoa),
       cau bao nang cap 1.6.7 dung 1 lan.
"""

import os
import sys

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


def write_raw(text):
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
        f.write(text)


def write_json(d):
    write_raw(json.dumps(d, ensure_ascii=False))


def clear():
    for n in os.listdir(config.BASE_DIR):
        if n.startswith("settings"):
            os.remove(os.path.join(config.BASE_DIR, n))


def mirrors_ok(s, mode):
    return (s.get("translate_mode") == mode and s.get("online_only") is (mode == "online_only")
            and s.get("offline_only") is (mode == "offline_only"))


# ====================================================================== M migration
print("== M. chuyen doi settings.json cu -> 3 che do ==")
check("M0 mac dinh = online_only (3 che do hop le)",
      config.DEFAULT_SETTINGS["translate_mode"] == "online_only"
      and config.TRANSLATE_MODES == ("online_only", "online_ask_offline", "offline_only")
      and mirrors_ok(dict(config.DEFAULT_SETTINGS), "online_only"))

V166 = {  # file v1.6.6 that: save_settings ghi CA dict mac dinh cu (online_only chua co)
    "ui_lang": "vi", "translate_provider": "google", "offline_only": False,
    "offline_fallback_policy": "ask", "src_lang": "en", "dst_lang": "vi",
}
CASES = [
    ("M1 khong co file (cai moi)", None, "online_only", None),
    ("M2 file v1.6.6 khong co khoa online_only", V166, "online_only", "default"),
    ("M3 online_only=False do ghi ca dict (chua tung tu chon)", dict(V166, online_only=False),
     "online_only", "default"),
    ("M4 online_only=True (tu chon chi online)", dict(V166, online_only=True), "online_only",
     "chose_online_only"),
    ("M5 offline_only=True (tu chon chi offline)", dict(V166, offline_only=True, online_only=False),
     "offline_only", "chose_offline_only"),
    ("M6 CA HAI True -> online_only thang (nhu G3a)", dict(V166, offline_only=True, online_only=True),
     "online_only", "chose_online_only"),
    ("M7 N3 da nho 'Dịch offline ngay' -> (2)", dict(V166, online_only=False, offline_fallback_policy="offline"),
     "online_ask_offline", "remembered_offline"),
    ("M8 dich vu chinh = dich offline (argos) -> (2), giu hanh vi cu", dict(V166, translate_provider="argos"),
     "online_ask_offline", "provider_offline"),
    ("M9 file moi translate_mode=(2) giu nguyen", dict(V166, translate_mode="online_ask_offline",
                                                       online_only=False), "online_ask_offline", None),
    ("M10 file moi translate_mode=(3) giu nguyen", dict(V166, translate_mode="offline_only", offline_only=True,
                                                        online_only=False), "offline_only", None),
    ("M11 file moi translate_mode=(1) THANG khoa phan chieu lech", dict(V166, translate_mode="online_only",
                                                                       online_only=False, offline_only=True),
     "online_only", None),
    ("M12 translate_mode la ('turbo') -> chuyen tu lua chon cu", dict(V166, translate_mode="turbo",
                                                                    offline_only=True), "offline_only",
     "chose_offline_only"),
    ("M13 file rong {} -> mac dinh, khong bao nang cap", {}, "online_only", None),
]
for name, data, mode, why in CASES:
    clear()
    if data is not None:
        write_json(data)
    s = config.load_settings()
    check(name, mirrors_ok(s, mode) and s.get("_migrated_translate_mode") == why
          and config.offline_disabled() is (mode == "online_only"),
          f"-> {s.get('translate_mode')} why={s.get('_migrated_translate_mode')}")

clear()
write_raw('{"online_only": tru')  # hong
s = config.load_settings()
_kept = [n for n in os.listdir(config.BASE_DIR) if n.startswith("settings.hong")]
check("M14 file HONG -> mac dinh online_only, file cu giu lai (settings.hong.json), khong bao nang cap",
      mirrors_ok(s, "online_only") and _kept and "_migrated_translate_mode" not in s, str(_kept))
config.consume_corrupt_notice()

clear()
write_json(dict(V166, online_only=False))
s = config.load_settings()
config.apply_translate_mode(s, "online_ask_offline")
config.save_settings(s)
disk = json.load(open(config.SETTINGS_PATH, encoding="utf-8"))
s2 = config.load_settings()
check("M15 doi sang (2) + luu -> dia co translate_mode, khong co khoa _migrated, nap lai van (2)",
      disk.get("translate_mode") == "online_ask_offline" and not any(k.startswith("_migrated") for k in disk)
      and mirrors_ok(s2, "online_ask_offline") and "_migrated_translate_mode" not in s2)
s2["offline_only"] = True  # code cu dat thang khoa phan chieu
config.save_settings(s2)
s3 = config.load_settings()
check("M16 code cu dat thang offline_only=True + luu -> translate_mode suy ra (3)", mirrors_ok(s3, "offline_only"))
s3["online_only"] = True
config.save_settings(s3)
check("M17 dat thang online_only=True + luu -> (1) (online_only thang)", mirrors_ok(config.load_settings(),
                                                                                     "online_only"))
check("M18 apply_translate_mode gia tri la -> mac dinh (1)", config.apply_translate_mode({}, "xyz") == "online_only")
check("M19 translate_mode_of dict chi co translate_mode", config.translate_mode_of(
    {"translate_mode": "offline_only"}) == "offline_only" and config.translate_mode_of({}) == "online_only")

# ====================================================================== tripwires
OFFLINE_CALLS, NET_CALLS, GOOGLE_CALLS, BROWSER_CALLS = [], [], [], []


def _trip_off(name):
    def f(*a, **k):
        OFFLINE_CALLS.append(name)
        raise RuntimeError(f"TRIPWIRE offline {name}")
    return f


class World:
    def __init__(self, down=False):
        self.down = down

    def google(self, text, src, dst):
        GOOGLE_CALLS.append(text)
        if self.down:
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        return "GG: " + text


W = {"w": World()}


def fake_offline(text, src, dst, terms=None):
    OFFLINE_CALLS.append("fake_offline")
    return "OFF: " + text


_real_connect = socket.socket.connect


def _net_trip(*a, **k):
    NET_CALLS.append(a[1:] if len(a) > 1 else a)
    raise ConnectionError("TRIPWIRE mang")


_COMMON = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: W["w"].google(*a, **k)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
]
for _p in _COMMON:
    _p.start()

WORK = tempfile.mkdtemp(prefix="onl_tm ")
BASE = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
        "specialty": "general", "libretranslate_url": "", "offline_fallback_policy": "ask",
        "src_lang": "en", "dst_lang": "vi"}


def mk_tr(tag, mode, **extra):
    s = dict(BASE, **extra)
    config.apply_translate_mode(s, mode)

    def _bf(*a, **k):
        BROWSER_CALLS.append(a)
        raise RuntimeError("TRIPWIRE trinh duyet Google")

    tr = T.Translator(settings=s, tm=T.TranslationMemory(os.path.join(WORK, f"tm_{tag}.db")),
                      cooldown=T.ProviderCooldown(disk=False), browser_client_factory=_bf)
    return tr


PARAS = ["The heart pumps blood through the body.", "Doctors measure blood pressure at each visit.",
         "Regular exercise keeps the heart strong.", "Healthy arteries carry oxygen to every organ."]

# ---------------------------------------------------------------- T1
print("== T1. che do (1) chi online: 0 lan goi bo dich offline ==")
_t1 = [patch.object(OM, n, _trip_off("offline_mt." + n)) for n in
       ("translate", "_translate_checked", "_translate_impl", "_load", "_load_vinai", "_load_m2m") if hasattr(OM, n)]
_t1.append(patch.object(T, "_argos_translate", _trip_off("translator._argos_translate")))
for _p in _t1:
    _p.start()
OFFLINE_CALLS.clear()
GOOGLE_CALLS.clear()
W["w"] = World()
tr = mk_tr("t1", "online_only")
outs = [tr.translate_raw(p, "en", "vi") for p in PARAS]
check("T1a Google dich du 4 doan, 0 lan goi offline", outs == ["GG: " + p for p in PARAS] and not OFFLINE_CALLS,
      str(OFFLINE_CALLS))
check("T1b chuoi dich vu khong goi offline (argos chi la moc cong N3)", tr._provider_chain()[-1] == "argos"
      and tr._primary_provider() == "google")
tr2 = mk_tr("t1b", "online_only", translate_provider="argos", offline_fallback_policy="offline")
check("T1c dich vu chinh 'argos' + nho 'offline' cu -> van Google, 0 offline",
      tr2.translate_raw(PARAS[0], "en", "vi") == "GG: " + PARAS[0] and not OFFLINE_CALLS, str(OFFLINE_CALLS))
for _p in _t1:
    _p.stop()

# ---------------------------------------------------------------- T3
print("== T3. che do (3) chi offline: 0 lan goi Google / mang / trinh duyet ==")
OFFLINE_CALLS.clear()
GOOGLE_CALLS.clear()
NET_CALLS.clear()
BROWSER_CALLS.clear()
_t3 = [patch.object(T, "_argos_translate", fake_offline),
       patch.object(socket.socket, "connect", _net_trip),
       patch.object(socket, "create_connection", _net_trip),
       patch.object(socket, "getaddrinfo", _net_trip)]
try:
    import requests  # noqa: E402

    _t3.append(patch.object(requests.Session, "request", lambda *a, **k: _net_trip(*a)))
except ImportError:
    pass
for _p in _t3:
    _p.start()
tr = mk_tr("t3", "offline_only")
_real_use_browser = T.Translator._use_browser
outs = [tr.translate_raw(p, "en", "vi") for p in PARAS]
check("T3a 4 doan dich offline", outs == ["OFF: " + p for p in PARAS], str(outs[:1]))
check("T3b 0 lan goi Google, 0 ket noi mang, 0 lan mo trinh duyet Google",
      not GOOGLE_CALLS and not NET_CALLS and not BROWSER_CALLS, f"{GOOGLE_CALLS} {NET_CALLS} {BROWSER_CALLS}")
check("T3c chuoi dich vu = ['argos'], _online_possible() = False",
      tr._provider_chain() == ["argos"] and tr._online_possible() is False)
# FIXF-P (G3e-B1): MAC DINH THAT google_batch BAT -> lop lay truoc theo lo cung
# khong duoc goi Google o che do (3).
tr = mk_tr("t3b", "offline_only", google_batch=True)
_n = tr.prefetch_google(PARAS, "en", "vi")
outs = [tr.translate_paragraph(p, "en", "vi") for p in PARAS]
check("T3d google_batch BAT (mac dinh): prefetch_google -> 0, 4 doan offline, 0 Google / mang / trinh duyet",
      _n == 0 and outs == ["OFF: " + p for p in PARAS] and not GOOGLE_CALLS and not NET_CALLS and not BROWSER_CALLS,
      f"{_n} {outs[:1]} {GOOGLE_CALLS} {NET_CALLS}")
for _p in _t3:
    _p.stop()

# ---------------------------------------------------------------- T2
print("== T2. che do (2) online, Google loi thi hoi (N3) ==")
OFFLINE_CALLS.clear()
GOOGLE_CALLS.clear()
_t2 = [patch.object(T, "_argos_translate", fake_offline)]
for _p in _t2:
    _p.start()
W["w"] = World()
tr = mk_tr("t2", "online_ask_offline")
check("T2a Google dung duoc -> Google, khong offline", tr.translate_raw(PARAS[0], "en", "vi") == "GG: " + PARAS[0]
      and not OFFLINE_CALLS)
check("T2b che do (2): offline van trong chuoi du phong (cong N3 hoi truoc khi dung)",
      "argos" in tr._provider_chain() and tr.online_policy.online_only() is False
      and tr.online_policy.effective() == "ask")
tr = mk_tr("t2b", "online_ask_offline", offline_fallback_policy="offline")
W["w"] = World(down=True)
tr.cooldown.clear("google")
out = tr.translate_raw(PARAS[1], "en", "vi")
check("T2c (2) + da nho 'offline': Google loi -> dich offline (hanh vi N3 cu)", out == "OFF: " + PARAS[1]
      and OFFLINE_CALLS, f"{out!r} {OFFLINE_CALLS}")

# ---------------------------------------------------------------- J giua dot
print("== J. doi che do GIUA DOT: doan da dich giu nguyen ==")
OFFLINE_CALLS.clear()
W["w"] = World()
tr = mk_tr("j", "online_only")
res = []
for i, p in enumerate(PARAS):
    if i == 2:
        config.apply_translate_mode(tr.settings, "offline_only")  # GUI doi che do (dict dung chung)
    res.append(tr.translate_raw(p, "en", "vi"))
check("J1 (1)->(3) sau 2 doan: doan 1-2 giu ban Google, doan 3-4 dich offline",
      res == ["GG: " + PARAS[0], "GG: " + PARAS[1], "OFF: " + PARAS[2], "OFF: " + PARAS[3]], str(res))
OFFLINE_CALLS.clear()
tr = mk_tr("j2", "offline_only")
res = []
for i, p in enumerate(PARAS):
    if i == 2:
        config.apply_translate_mode(tr.settings, "online_only")
    res.append(tr.translate_raw(p, "en", "vi"))
check("J2 (3)->(1) sau 2 doan: doan 1-2 giu ban offline, doan 3-4 Google, offline chi 2 lan",
      res == ["OFF: " + PARAS[0], "OFF: " + PARAS[1], "GG: " + PARAS[2], "GG: " + PARAS[3]]
      and len(OFFLINE_CALLS) == 2, str(res))
# FIXF-P (G3e-B1) / FIXM: (3)->(1) voi google_batch BAT.
OFFLINE_CALLS.clear()
GOOGLE_CALLS.clear()


class _WorldLines(World):
    # Google THAT dich tung doan trong lo (gop bang dong trong) -> gia lap tung doan
    def google(self, text, src, dst):
        GOOGLE_CALLS.append(text)
        return "\n\n".join("GG: " + x if x.strip() else x for x in text.split("\n\n"))


W["w"] = _WorldLines()
tr = mk_tr("j3", "offline_only", google_batch=True)
res = [tr.translate_paragraph(p, "en", "vi") for p in PARAS[:2]]
config.apply_translate_mode(tr.settings, "online_only")
# FIXM (user 2026-11-28 bo rieng tu): xuat lai trang da dich o (3) chay trong
# Translator.mode3_scope() (GUI truyen _mode3_pages) -> lo lay truoc ca trang 0 doan toi Google.
with tr.mode3_scope():
    tr.prefetch_google([PARAS[0], "  " + PARAS[1].replace(" ", "  ") + " ", PARAS[2], PARAS[3]], "en", "vi")
    _in_scope = [tr.translate_paragraph(p, "en", "vi") for p in PARAS[:2]]
_leak = list(GOOGLE_CALLS)
res += [tr.translate_paragraph(p, "en", "vi") for p in PARAS[2:]]
check("J3 google_batch BAT: (3)->(1), trong mode3_scope lo lay truoc ca trang -> 0 request Google, "
      "ban offline giu nguyen; ngoai pham vi doan moi -> Google",
      not _leak and _in_scope == res[:2] and res == ["OFF: " + PARAS[0], "OFF: " + PARAS[1], "GG: " + PARAS[2],
                                                    "GG: " + PARAS[3]], f"leak={_leak} res={res}")
for _p in _t2:
    _p.stop()

# ====================================================================== O OCR
print("== O. OCR khong bi anh huong boi che do dich ==")
import re as _re  # noqa: E402

_src_ocr = ""
for fn in ("ocr_engine.py", "ocr_vlm.py"):
    p = os.path.join(os.path.dirname(config.__file__), fn)
    _src_ocr += open(p, encoding="utf-8").read()
_reads = _re.findall(r"""(?:get\(|\[)\s*["'](online_only|offline_only|translate_mode)["']""", _src_ocr)
check("O1 ocr_engine.py / ocr_vlm.py KHONG doc online_only/offline_only/translate_mode", not _reads, str(_reads))
try:
    from app import model_store as _MS  # noqa: E402

    _a = config.apply_translate_mode({}, "online_only")
    l1 = [(x.get("id"), x.get("status")) for x in (_MS.list_ocr() or [])]
    config.apply_translate_mode({}, "offline_only")
    l3 = [(x.get("id"), x.get("status")) for x in (_MS.list_ocr() or [])]
    check("O2 model_store.list_ocr() nhu nhau o (1) va (3) (mo hinh OCR tai theo nhu cau van co)",
          l1 == l3 and len(l1) >= 1, str(l1))
except Exception as e:  # noqa: BLE001
    check("O2 model_store.list_ocr()", False, repr(e))
config.set_online_only(False)

import shutil as _sh  # noqa: E402

if _sh.which("tesseract"):
    from PIL import Image, ImageDraw, ImageFont  # noqa: E402

    from app import ocr_engine  # noqa: E402

    img = Image.new("RGB", (1400, 260), "white")
    dr = ImageDraw.Draw(img)
    try:
        fnt = ImageFont.truetype("DejaVuSans.ttf", 44)
    except OSError:
        fnt = ImageFont.load_default()
    dr.text((40, 60), "The patient was given oxygen.", fill="black", font=fnt)
    dr.text((40, 140), "Blood pressure was normal.", fill="black", font=fnt)
    outs = {}
    for m in config.TRANSLATE_MODES:
        st = dict(config.DEFAULT_SETTINGS, ocr_engine="tesseract", ocr_read_mode="standard")
        config.apply_translate_mode(st, m)
        try:
            r = ocr_engine.ocr_page(img, "en", st, tesseract_cmd=config.find_tesseract(st))
            txt = r.get("text") if isinstance(r, dict) else getattr(r, "text", r)
            outs[m] = str(txt or "")
        except Exception as e:  # noqa: BLE001
            outs[m] = "ERR " + repr(e)
    vals = list(outs.values())
    check("O3 OCR Tesseract THAT: ket qua giong het nhau o ca 3 che do dich + doc dung chu",
          len(set(vals)) == 1 and "oxygen" in vals[0].lower(), repr(vals[0][:80]))
else:
    print("[SKIP] O3 khong co tesseract")
config.set_online_only(False)

# ====================================================================== G GUI
_has_gui = True
try:
    import tkinter as _tk

    _r = _tk.Tk()
    _r.destroy()
except Exception:  # noqa: BLE001
    _has_gui = False
    print("[SKIP] khong co man hinh - bo qua phan GUI (chay duoi xvfb-run -a)")

if _has_gui:
    from fake_model_store import FakeModelStore  # noqa: E402

    from app import gui as _gui  # noqa: E402

    _pv = patch.object(_gui, "open_verification_in_browser", return_value=True)
    _pv.start()
    _asked = []
    _pa = patch.object(_gui.messagebox, "askyesno", lambda *a, **k: _asked.append(a) or False)
    _pa.start()
    _pi = patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None)
    _pi.start()
    GUI_BASE = dict(BASE, ui_lang="vi")

    def mk_app(data, store=None):
        clear()
        if data is not None:
            write_json(data)
        _gui.App._MS_OVERRIDE = store or FakeModelStore()
        a = _gui.App()
        a.update()
        return a

    def log_text(a):
        return a.log_text.get("1.0", "end")

    for lg in ("vi", "en", "fr"):
        S = _gui.i18n.STRINGS[lg]
        a = mk_app(None if lg == "vi" else {"ui_lang": lg})
        check(f"G1 [{lg}] cai moi: nut '{S['mode_online_only']}' hien o thanh trang thai, menu 3 lua chon",
              a._mode_badge.winfo_ismapped() and a._mode_badge.cget("text") == S["mode_online_only"]
              and a._mode_menu.index("end") == 2
              and [a._mode_menu.entrycget(i, "label") for i in range(3)]
              == [S["tm_online_only"], S["tm_online_ask_offline"], S["tm_offline_only"]])
        a.destroy()

    S = _gui.i18n.STRINGS["vi"]
    # ---- doi nhanh o man chinh + nho qua khoi dong lai + de nghi tai
    st = FakeModelStore()
    a = mk_app(dict(GUI_BASE, translate_mode="online_only"), st)
    a.src_combo.set(next(v for v in a.src_combo.cget("values") if str(v).startswith("en ")))
    _asked.clear()
    a._mode_menu.invoke(1)  # menu nhanh: (2)
    a.update()
    disk = json.load(open(config.SETTINGS_PATH, encoding="utf-8"))
    check("G2 menu nhanh -> (2): khoa phan chieu + dia + nhan nut doi ngay",
          mirrors_ok(a.settings, "online_ask_offline") and disk.get("translate_mode") == "online_ask_offline"
          and a._mode_badge.cget("text") == S["mode_online_ask"])
    check("G3 nhat ky ghi ro doi che do (ap dung cho doan chua dich)",
          S["log_mode_changed"].format(mode=S["tm_online_ask_offline"]) in log_text(a))
    a.update()
    q = getattr(a, "_tm_last_offer", "") or ""
    check("G4 thieu bo dich en->vi -> HOI tai: co dung luong + 'chất lượng THẤP HƠN Google'",
          bool(_asked) and "152" in q and "THẤP HƠN Google" in q, repr(q[:120]))
    check("G5 tra loi 'Khong' -> khong tai, bao ro", not [c for c in st.calls if c[0] == "download"]
          and S["tm_dl_later"].split("{")[0] in log_text(a))
    a.destroy()
    a = _gui.App()
    a.update()
    check("G6 mo lai app: van (2) (nho qua khoi dong lai)", mirrors_ok(a.settings, "online_ask_offline")
          and a._mode_badge.cget("text") == S["mode_online_ask"])
    # CJK -> vi canh bao y khoa + tra loi Co -> tai qua model_store
    a._tm_auto_answer = True
    try:
        _vals = list(a.src_combo.cget("values"))
        _ja = next(v for v in _vals if str(v).startswith("ja "))
        a.src_combo.set(_ja)
    except StopIteration:
        _ja = None
    st2 = a._MS_OVERRIDE
    st2.pairs["ja_vi"]["status"] = "missing"
    r = a._tm_offer_offline("offline_only")
    q = a._tm_last_offer or ""
    for _ in range(100):
        a.update()
        if st2.pairs["ja_vi"]["status"] == "installed":
            break
        a.after(30)
    check("G7 ja->vi: hoi tai kem canh bao 'KHÔNG đáng tin cậy cho sách y khoa'; Co -> tai qua model_store",
          _ja is not None and r == "offered" and S["tm_cjk_medical_warn"] in q
          and ("download", "ja_vi") in st2.calls, f"{r} {st2.calls[-3:]}")
    a.destroy()

    # ---- Cai dat: 3 nut chon, dong bo voi bien cu, chinh sach N3 chi mo o (2)
    a = mk_app(dict(GUI_BASE, translate_mode="online_only"))
    st_ok = (a.translate_mode_var.get() == "online_only" and a.online_only_var.get() is True
             and set(a._tm_radios) == set(config.TRANSLATE_MODES)
             and str(a.offline_policy_combo.cget("state")) == "disabled")
    a.translate_mode_var.set("online_ask_offline")
    a.update()
    st2_ok = (a.online_only_var.get() is False and a.offline_only_var.get() is False
              and str(a.offline_policy_combo.cget("state")) == "readonly")
    a.translate_mode_var.set("offline_only")
    a.update()
    st3_ok = a.offline_only_var.get() is True and str(a.offline_policy_combo.cget("state")) == "disabled"
    check("G8 Cai dat: 3 nut chon, (1) da chon; N3 'chính sách' chi mo o (2); bien cu dong bo",
          st_ok and st2_ok and st3_ok, f"{st_ok} {st2_ok} {st3_ok}")
    a._tm_auto_answer = False
    a._save_settings()
    a.update()
    check("G9 Luu Cai dat o (3) -> ghi dia + nut man chinh doi theo",
          json.load(open(config.SETTINGS_PATH, encoding="utf-8")).get("translate_mode") == "offline_only"
          and a._mode_badge.cget("text") == S["mode_offline_only"] and mirrors_ok(a.settings, "offline_only"))
    _lt = log_text(a)
    a._tm_job_start_check()
    check("G10 bat dau dot o (3) ma thieu bo dich -> bao ro (khong hop thoai chan)",
          S["tm_offline_missing_start"].split("{")[0] in log_text(a) and _lt != log_text(a))
    a.destroy()

    # ---- cau bao nang cap 1.6.7: dung 1 lan
    a = mk_app(dict(V166, online_only=False))  # nang cap, chua tu chon; FakeModelStore co vi_en da tai
    _n1 = log_text(a).count(S["mode_notice_167"])
    # G15: thanh trang thai chi cau NGAN 1 dong (cau day du xuong 3 dong o fr -> thanh
    # day cao 121 px, day hang Ket qua ra ngoai 1366x768@125%; do: ONL/logs/measure_live.txt)
    a.update()
    check("G15 cau bao 1.6.7 tren thanh trang thai = cau NGAN (cau day du chi o Nhat ky), thanh day khong cao len",
          a.status_var.get() == S["mode_notice_167_status"] and len(S["mode_notice_167_status"]) < 90
          and a._status_label.winfo_height() <= 2 * a._btn_log.winfo_height(),
          f"{a.status_var.get()!r} h={a._status_label.winfo_height()}")
    disk = json.load(open(config.SETTINGS_PATH, encoding="utf-8"))
    a.destroy()
    a = _gui.App()
    a.update()
    _n2 = log_text(a).count(S["mode_notice_167"])
    check("G11 nang cap + co bo dich offline da tai -> cau bao 1.6.7 hien DUNG 1 lan (lan mo sau khong hien)",
          _n1 == 1 and _n2 == 0 and disk.get("translate_mode") == "online_only", f"{_n1} {_n2}")
    check("G12 cau bao chi duong UI dung (nut 'Chế độ' + Cài đặt › Dịch vụ dịch)",
          "«Chế độ: …»" in S["mode_notice_167"] and S["set_sec_translate"] in S["mode_notice_167"]
          and S["tab_settings"].strip().split()[-1] in S["mode_notice_167"])
    a.destroy()
    st0 = FakeModelStore()
    for v in st0.pairs.values():
        v["status"] = "missing"
    with patch.object(OM, "installed_pairs", lambda: []):
        a = mk_app(dict(V166, online_only=False), st0)
        check("G13 nang cap nhung CHUA tung tai bo dich offline -> khong bao", S["mode_notice_167"] not in log_text(a))
        a.destroy()
    a = mk_app(dict(V166, offline_only=True))
    check("G14 nang cap da tu chon 'Chỉ dịch offline' -> giu (3), khong bao",
          mirrors_ok(a.settings, "offline_only") and S["mode_notice_167"] not in log_text(a))
    a.destroy()

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
