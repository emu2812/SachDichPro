"""Test giao dien da ngon ngu (vi/en/fr) - app/i18n.py + app/gui.py.

Chay:  python tests/test_i18n.py        (phan GUI can man hinh)
      xvfb-run -a python tests/test_i18n.py   (chay du ca phan GUI)
Khong can mang.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# realfix D7 (realpc): ho so tam MOI cho file test nay - HOME + USERPROFILE +
# APPDATA + LOCALAPPDATA + SACHDICH_DATA_DIR (Windows bo qua HOME -> truoc day
# test ghi vao ho so THAT va ui_lang 'fr' lan giua cac file test), chan mang ra
# ngoai, stdout UTF-8 (cp1252). PHAI truoc moi lenh import app.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# ------------------------------------------------------------------ 1. bang chuoi
from app.i18n import STRINGS, UI_LANG_CHOICES, UI_LANGS, get

for lang in ("vi", "en", "fr"):
    check(f"i18n: bang {lang} ton tai", lang in STRINGS)

vi_keys = set(STRINGS["vi"])
for lang in ("en", "fr"):
    missing = vi_keys - set(STRINGS[lang])
    extra = set(STRINGS[lang]) - vi_keys
    check(f"i18n: {lang} du tat ca khoa cua vi", not missing, str(sorted(missing))[:200])
    check(f"i18n: {lang} khong co khoa thua", not extra, str(sorted(extra))[:200])

empty = [(lang, k) for lang in STRINGS for k, v in STRINGS[lang].items() if not v.strip()]
check("i18n: khong co gia tri rong", not empty, str(empty)[:200])

check(
    "i18n: 3 lua chon ngon ngu giao dien",
    UI_LANG_CHOICES == ["vi - Tiếng Việt", "en - English", "fr - Français"],
    str(UI_LANG_CHOICES),
)
check("i18n: UI_LANGS du 3 ngon ngu", set(UI_LANGS) == {"vi", "en", "fr"})

# ------------------------------------------------------------------ 2. get() theo tung ngon ngu
check("i18n: get vi tra tieng Viet", get("vi", "tab_translate") == "  📖 Dịch sách  ")
check("i18n: get en tra tieng Anh", get("en", "tab_translate") == "  📖 Translate books  ")
check("i18n: get fr tra tieng Phap", get("fr", "tab_translate") == "  📖 Traduire un livre  ")
check("i18n: get en nut bat dau", "START SCAN" in get("en", "btn_start"))
check("i18n: get fr nut bat dau", "LANCER LE SCAN" in get("fr", "btn_start"))
check("i18n: get vi nut bat dau", "BẮT ĐẦU" in get("vi", "btn_start"))
check(
    "i18n: get thay tham so {n}",
    get("en", "status_reocr", n=3) == "Re-running OCR on page 3 (CAREFUL mode)...",
    get("en", "status_reocr", n=3),
)
check(
    "i18n: get fr thay tham so {n}",
    get("fr", "log_reviewed", n=2) == "Page 2 : vérifiée.",
    get("fr", "log_reviewed", n=2),
)
check("i18n: ngon ngu la roi ve vi", get("xx", "tab_translate") == "  📖 Dịch sách  ")
check("i18n: khoa la tra lai khoa", get("en", "khoa_khong_co") == "khoa_khong_co")
check(
    "i18n: ten thuong hieu giu nguyen o ca 3 ngon ngu",
    all("Sách Dịch Pro" in get(lang, "about_body", app="Sách Dịch Pro", ver="1.6.2") for lang in ("vi", "en", "fr")),
)
check(
    "i18n: 'Sách Dịch Pro' khong bi dich trong tieu de about",
    get("en", "about_body", app="Sách Dịch Pro", ver="1.6.2").startswith("Sách Dịch Pro v1.6.2"),
)

# ------------------------------------------------------------------ 3. file OCR tieng Phap
ps1 = open(
    os.path.join(os.path.dirname(__file__), "..", "install_tesseract.ps1"), encoding="utf-8"
).read()
check("ps1: mang ngon ngu co fra", '"fra"' in ps1)
check(
    "ps1: mang ngon ngu du 6 ngon ngu",
    '@("vie", "eng", "chi_sim", "jpn", "kor", "fra")' in ps1,
)
check("ps1: comment co fra", "vie/eng/chi_sim/jpn/kor/fra" in ps1)

wf = open(
    os.path.join(
        os.path.dirname(__file__), "..", ".github", "workflows", "build-windows.yml"
    ),
    encoding="utf-8",
).read()
# A-33 (v1.6.5): workflow KHONG hardcode mang ngon ngu rieng nua - no
# doc danh sach tu install_tesseract.ps1 (nguon duy nhat). 2 check duoi
# giu nguyen y nghia cu (workflow tai du 6 ngon ngu, co fra - bai hoc
# vu fra thieu o workflow v1.6.2) nhung kiem theo co che moi: workflow
# phai doc tu PS1, va PS1 (da check o tren) phai co du 6 ngon ngu.
check(
    "workflow: buoc tai ngon ngu co fra",
    "install_tesseract.ps1" in wf and '"fra"' in ps1,
)
check(
    "workflow: mang ngon ngu du 6 ngon ngu",
    "install_tesseract.ps1" in wf
    and '@("vie", "eng", "chi_sim", "jpn", "kor", "fra")' in ps1
    and '@("vie", "eng", "chi_sim", "jpn", "kor", "fra")' not in wf,
)

# R2: quet chu hien thi - khong con tu chuyen mon kho hieu (PSM, SQLite,
# JSON, regex, endpoint, Traceback, "engine") va khong co "VI-Translate"
# trong bat ky chu hien thi nao (chi duoc trong comment code).
print("== 3b. R2: quet tu chuyen mon trong chu hien thi (3 ngon ngu) ==")
import re as _re_r2  # noqa: E402

from app.i18n import STRINGS as _STRINGS_R2  # noqa: E402

# Do theo tu (khong phai chuoi con: "api" nam trong "rapide" la vo toi).
_jargon = {"psm", "sqlite", "json", "regex", "endpoint", "traceback",
           "engine", "engines", "moteur", "moteurs", "api", "vi-translate", "cjk"}
for _lang in ("vi", "en", "fr"):
    _bad = []
    for _k, _v in _STRINGS_R2[_lang].items():
        _toks = set(_re_r2.findall(r"[a-zà-ỹ]+", str(_v).lower()))
        _hit = _toks & _jargon
        if _hit:
            _bad.append(f"{_k}:{','.join(sorted(_hit))}")
    check(f"R2/i18n: {_lang} khong con tu chuyen mon/VI-Translate", not _bad, "; ".join(_bad[:5]))

# R2: parity i18n - moi key du 3 ngon ngu, placeholder giong nhau.
print("== 3c. R2: parity key + placeholder (3 ngon ngu) ==")
_vi_keys = set(_STRINGS_R2["vi"])
for _lang in ("en", "fr"):
    _diff = _vi_keys ^ set(_STRINGS_R2[_lang])
    check(
        f"R2/i18n: key {_lang} == key vi (khong thua/thieu)",
        not _diff,
        "; ".join(sorted(_diff)[:5]),
    )
import string as _str_r2  # noqa: E402


def _ph(_s):
    return {f[1] for f in _str_r2.Formatter().parse(str(_s)) if f[1]}


for _k in sorted(_vi_keys):
    _p = {L: _ph(_STRINGS_R2[L][_k]) for L in ("vi", "en", "fr")}
    if not (_p["vi"] == _p["en"] == _p["fr"]):
        check(f"R2/i18n: placeholder {_k} giong nhau 3 ngon ngu", False, str(_p))
        break
else:
    check("R2/i18n: placeholder giong nhau 3 ngon ngu (362 key)", True)

# R2: tieng Viet - khong con tu tieng Anh lon xon va khong con chu khong dau
# (loai placeholder {..} truoc khi tach tu: {app} khong phai tu "app").
_vi_banned = {"tick", "header", "text", "font", "key", "copy", "app"}
_vi_bare = {"chua", "khong", "duoc", "loi", "nay", "con", "vao", "chay",
            "lai", "doan", "goc", "khac", "cuoi", "san", "cot", "tim", "mo",
            "dich", "dang", "ky", "doc", "kiem", "bo", "che", "cai", "de"}
_bad_vi = []
for _k, _v in _STRINGS_R2["vi"].items():
    _t = _re_r2.sub(r"\{[^}]*\}", " ", str(_v).lower())
    _toks = set(_re_r2.findall(r"[a-zà-ỹ]+", _t))
    _hit = (_toks & _vi_banned) | (_toks & _vi_bare)
    if _hit:
        _bad_vi.append(f"{_k}:{','.join(sorted(_hit))}")
check(
    "R2/i18n: vi khong con tu tieng Anh/khong dau",
    not _bad_vi,
    "; ".join(_bad_vi[:8]),
)

# ------------------------------------------------------------------ 4. GUI that duoi xvfb
print("== 4. GUI: mo app voi ui_lang=en roi ui_lang=fr ==")
try:
    import tkinter as tk
    from unittest import mock

    from app import gui as _gui

    def _run_gui(ui_lang):
        """Ghi settings gia (ui_lang) roi tao App, tra ve app."""
        with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as f:
            # ONL: file cai dat KIEU 1.6.7 (co translate_mode) - file chi co ui_lang bi coi
            # la ban cu nang cap -> cau bao 1.6.7 (1 lan) thay dong "Prêt"; cau bao do
            # duoc kiem rieng o tests/test_translate_mode.py G11-G14.
            json.dump({"ui_lang": ui_lang, "translate_mode": "online_only"}, f)
        return _gui.App()

    try:
        _app_en = _run_gui("en")
        _has_gui = True
    except tk.TclError as _e:
        _has_gui = False
        print(f"  (bo qua test GUI: khong co man hinh: {_e})")
    if _has_gui:
        check("GUI en: tieu de cua so tieng Anh", "Translate books in any language" in _app_en.title(), _app_en.title())
        check(
            "GUI en: tab 1 tieng Anh",
            "Translate books" in _app_en.nb.tab(_app_en.tab_translate, "text"),
            _app_en.nb.tab(_app_en.tab_translate, "text"),
        )
        check(
            "GUI en: nut bat dau tieng Anh",
            "START SCAN" in _app_en.btn_start.cget("text"),
            _app_en.btn_start.cget("text"),
        )
        check(
            "GUI en: nhan cai dat ngon ngu giao dien",
            _app_en.ui_lang_combo.cget("values") == ("vi - Tiếng Việt", "en - English", "fr - Français"),
            str(_app_en.ui_lang_combo.cget("values")),
        )
        check("GUI en: combo ngon ngu dang chon en", _app_en.ui_lang_combo.get().startswith("en - "))
        check(
            "GUI en: tab cai dat tieng Anh",
            "Settings" in _app_en.nb.tab(_app_en.tab_settings, "text"),
            _app_en.nb.tab(_app_en.tab_settings, "text"),
        )
        # Doi sang fr + luu -> ghi ui_lang=fr, bao khoi dong lai (bang tieng Anh hien tai).
        _app_en.ui_lang_combo.set("fr - Français")
        with mock.patch.object(_gui.messagebox, "showinfo") as _mi:
            _app_en._save_settings()
        with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), encoding="utf-8") as _f:
            _saved = json.load(_f)
        check("GUI: _save_settings luu ui_lang=fr", _saved.get("ui_lang") == "fr", str(_saved.get("ui_lang")))
        _title = _mi.call_args[0][0] if _mi.call_args else ""
        check(
            "GUI: doi ngon ngu bao khoi dong lai (bang ngon ngu hien tai)",
            "restart" in _title.lower(),
            _title,
        )
        _app_en.destroy()

        _app_fr = _run_gui("fr")
        check(
            "GUI fr: tab 1 tieng Phap",
            "Traduire un livre" in _app_fr.nb.tab(_app_fr.tab_translate, "text"),
            _app_fr.nb.tab(_app_fr.tab_translate, "text"),
        )
        check(
            "GUI fr: nut bat dau tieng Phap",
            "LANCER LE SCAN" in _app_fr.btn_start.cget("text"),
            _app_fr.btn_start.cget("text"),
        )
        check(
            "GUI fr: tab cai dat tieng Phap",
            "Paramètres" in _app_fr.nb.tab(_app_fr.tab_settings, "text"),
            _app_fr.nb.tab(_app_fr.tab_settings, "text"),
        )
        check("GUI fr: combo ngon ngu dang chon fr", _app_fr.ui_lang_combo.get().startswith("fr - "))
        check(
            "GUI fr: trang thai san sang tieng Phap",
            _app_fr.status_var.get() == "Prêt",
            _app_fr.status_var.get(),
        )
        # Luu ma khong doi ngon ngu -> thong bao "da luu" thuong, khong bao khoi dong lai.
        with mock.patch.object(_gui.messagebox, "showinfo") as _mi2:
            _app_fr._save_settings()
        _title2 = _mi2.call_args[0][0] if _mi2.call_args else ""
        check(
            "GUI fr: luu khong doi ngon ngu thi khong bao khoi dong lai",
            "redémarrage" not in _title2.lower(),
            _title2,
        )
        _app_fr.destroy()

        # Mac dinh (khong co ui_lang trong settings) -> tieng Viet.
        _app_vi = _run_gui("vi")
        check(
            "GUI vi: tab 1 tieng Viet",
            "Dịch sách" in _app_vi.nb.tab(_app_vi.tab_translate, "text"),
            _app_vi.nb.tab(_app_vi.tab_translate, "text"),
        )
        check(
            "GUI vi: nut bat dau tieng Viet",
            "BẮT ĐẦU" in _app_vi.btn_start.cget("text"),
            _app_vi.btn_start.cget("text"),
        )
        _app_vi.destroy()
except ImportError as _e:
    print(f"  (bo qua test GUI: {_e})")

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
