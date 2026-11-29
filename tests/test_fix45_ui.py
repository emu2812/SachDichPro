"""Test hoi quy fix45 - giao dien: hang Google Dich tren cua so chinh,
bo cuc gon theo luong (1 sach -> 2 ngon ngu -> 3 dich -> 4 ket qua), Cai dat
> Nang cao, bao cao chat luong tom tat truoc, khong cat chu o 1366x768.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_fix45_ui.py
       (xvfb-run -a cung duoc; khong co man hinh thi phan GUI bi BAO FAIL,
       khong lang le bo qua). Khong can mang.
"""

import json
import os
import re
import sys
import tempfile
import threading
import time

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


# ------------------------------------------------------------ 1. i18n
print("== 1. chuoi moi du vi/en/fr ==")
from app.i18n import STRINGS  # noqa: E402

NEW_KEYS = [
    "t1_run_title", "btn_open_result", "lbl_export_more", "eta_left", "eta_lt1m",
    "eta_min", "eta_hm", "g_row_label", "g_status_open", "g_status_closed",
    "g_status_verify", "g_where", "g_mode_default", "g_mode_default_fallback",
    "g_mode_default_unknown", "g_mode_app", "g_mode_real", "btn_open_google",
    "g_opening", "g_opened", "g_fail_title", "g_fail_body", "g_fail_unknown",
    "set_sec_general", "set_sec_translate", "adv_title", "lbl_google_where",
    "hint_real_profile",
]
_miss = [(lg, k) for lg in ("vi", "en", "fr") for k in NEW_KEYS if not STRINGS[lg].get(k)]
check("i18n: 28 key moi co du + khong rong o vi/en/fr", not _miss, str(_miss))
check("i18n: nut Google vi", STRINGS["vi"]["btn_open_google"] == "Mở cửa sổ Google Dịch")
check("i18n: nut Google en", STRINGS["en"]["btn_open_google"] == "Open Google Translate window")
check("i18n: nut Google fr", STRINGS["fr"]["btn_open_google"] == "Ouvrir la fenêtre Google Traduction")
_same = [k for k in NEW_KEYS if k not in ("eta_min", "eta_hm")
         and (STRINGS["en"][k] == STRINGS["vi"][k] or STRINGS["fr"][k] == STRINGS["vi"][k])]
check("i18n: en/fr that su dich (khac vi)", not _same, str(_same))
check("i18n: Firefox/khong ho tro -> noi ro dung trinh duyet khac ({name})",
      all("{name}" in STRINGS[lg]["g_mode_default_fallback"] for lg in ("vi", "en", "fr")))
check("i18n: huong dan ho so Chrome hang ngay co chrome://inspect/#remote-debugging",
      all("chrome://inspect/#remote-debugging" in STRINGS[lg]["hint_real_profile"]
          for lg in ("vi", "en", "fr")))

# ------------------------------------------------------------ 2. bao cao
print("== 2. format_report: tom tat truoc, chi tiet sau ==")
from app import quality as Q  # noqa: E402

_pages = [
    {"page_no": 0, "ocr_conf": 55, "orig": "Heart failure is common in older adults.",
     "trans": "", "translate_error": True, "warnings": ["E-TRN-01 loi dich"]},
    {"page_no": 1, "ocr_conf": 93, "orig": "Blood pressure should be checked.",
     "trans": "Cần kiểm tra huyết áp.", "warnings": []},
]
_rep = Q.quality_report(_pages, "eng")
_HEAD = {"vi": "Cảnh báo chi tiết:", "en": "Detailed warnings:", "fr": "Avertissements détaillés :"}
_ATT = {"vi": "Cần bạn chú ý:", "en": "Needs your attention:", "fr": "À vérifier :"}
for lg in ("vi", "en", "fr"):
    txt = Q.format_report(_rep, lg, "auto")
    lines = txt.split("\n")
    cov = Q.REPORT_TEXT[lg]["coverage"].split("{")[0]
    check(f"bao cao [{lg}]: dong 2 = do bao phu", lines[1].startswith(cov), lines[1])
    check(f"bao cao [{lg}]: co 'trang xong 1/2'", "1/2" in lines[2], lines[2])
    check(f"bao cao [{lg}]: muc can chu y truoc chi tiet",
          _ATT[lg] in txt and _HEAD[lg] in txt and txt.index(_ATT[lg]) < txt.index(_HEAD[lg]))
    body = txt.split("\n" + _HEAD[lg])[0]
    check(f"bao cao [{lg}]: tom tat co trang loi + trang OCR yeu",
          "[1]" in body and body.count("[1]") >= 2, body[-200:])
    if lg != "vi":
        check(f"bao cao [{lg}]: phan truoc tieu de chi tiet khong co chu Viet (CI tach o day)",
              not re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", body))
_ok = Q.quality_report([{"page_no": 0, "ocr_conf": 96, "orig": "Hello world text",
                         "trans": "Xin chào thế giới nhé", "warnings": []}])
_t = Q.format_report(_ok, "en")
check("bao cao: day du 100% -> 'nothing — complete' + 'No warnings.'",
      "nothing" in _t and "No warnings." in _t, _t)
_part = dict(_ok, coverage_pct=80.0)
check("bao cao: bao phu <100% ma khong co muc nao -> KHONG noi 'day du'",
      "complete" not in Q.format_report(_part, "en"))

# ------------------------------------------------------------ 3. GUI
print("== 3. GUI ==")
import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

from app import gui as _gui  # noqa: E402

# UIC: ket qua KHONG phu thuoc gio may chay test (truoc: chay trong 00:00-05:30
# -> nut Toc do dai hon -> 518/520). SACHDICH_AUDIT_CLOCK=day (mac dinh, 12:00) |
# night (01:00 = khung Toan luc) | real (gio that). Chay ca 2: day + night.
_TEST_CLOCK = os.environ.get("SACHDICH_AUDIT_CLOCK", "day").strip().lower()
if _TEST_CLOCK in ("day", "night"):
    import time as _time_clk

    _clk_t = _time_clk.strptime("2026-11-27 " + ("12:00" if _TEST_CLOCK == "day" else "01:00"), "%Y-%m-%d %H:%M")
    _gui.App._SPEED_CLOCK = staticmethod(lambda: _clk_t)
print(f"[dong ho test: {_TEST_CLOCK}]")

_SCALE = {"v": None}
_orig_tk_init = tk.Tk.__init__
_BASE_SCALING = []


def _patched_tk_init(self, *a, **k):
    _orig_tk_init(self, *a, **k)
    if not _BASE_SCALING:
        _BASE_SCALING.append(float(self.tk.call("tk", "scaling")))
    if _SCALE["v"] is None:
        self.tk.call("tk", "scaling", _BASE_SCALING[0])
    else:
        # R2 (realpc2): ti le TUYET DOI (x1 = 96 dpi, x1.25 = 120 dpi). App
        # DPI-aware -> tren may Windows 125% scaling goc da la 120/72; nhan
        # them 1.25 truoc day thanh ~156%. Xvfb bao DPI > 96 thi giu phan du.
        _unit = 96 / 72
        _extra = 1.0 if sys.platform.startswith("win") else max(1.0, _BASE_SCALING[0] / _unit)
        self.tk.call("tk", "scaling", _unit * _SCALE["v"] * _extra)


tk.Tk.__init__ = _patched_tk_init


def _mk(lang, scale=None, settings=None):
    # ONL (user 2026-11-26 14:10/14:12): mac dinh moi = "Chỉ dịch online" (khong co
    # the N3 day du / khong moi tai bo dich). Bo test nay viet cho hanh vi N3 ->
    # chon TUONG MINH che do (2) "Online, Google lỗi thì hỏi dịch offline" (cung la
    # nhan nut "Chế độ: …" dai nhat = truong hop bo cuc xau nhat). Che do (1)/(3)
    # kiem o tests/test_translate_mode.py.
    s = {"ui_lang": lang, "translate_mode": "online_ask_offline"}
    s.update(settings or {})
    with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as f:
        json.dump(s, f)
    _SCALE["v"] = scale
    a = _gui.App()
    a.update_idletasks()
    a.update()
    return a


def _pump(app, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


try:
    _app = _mk("vi")
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("GUI: co man hinh (chay bang xvfb-run)", False, str(e))

if _has_gui:
    # --- nut co mat o 3 ngon ngu
    for lg, txt in (("vi", "Mở cửa sổ Google Dịch"), ("en", "Open Google Translate window"),
                    ("fr", "Ouvrir la fenêtre Google Traduction")):
        a = _app if lg == "vi" else _mk(lg)
        a.nb.select(0)
        a.update_idletasks()
        check(f"GUI [{lg}]: nut '{txt}' tren tab Dich",
              a.btn_open_google.cget("text") == txt
              and str(a.btn_open_google).startswith(str(a.tab_translate)))
        check(f"GUI [{lg}]: hang Google co nhan + trang thai + combo",
              a.google_status_label.winfo_manager() == "pack"
              and a.google_mode_combo.winfo_manager() == "pack")
        if a is not _app:
            a.destroy()

    # --- nut goi open_google_window o luong nen, khong bao gio 2 phien
    calls = {"open": 0, "mode": [], "active": 0, "max_active": 0}
    _lock = threading.Lock()

    def _fake_open():
        with _lock:
            calls["open"] += 1
            calls["active"] += 1
            calls["max_active"] = max(calls["max_active"], calls["active"])
        time.sleep(0.4)
        with _lock:
            calls["active"] -= 1
        return True, "Google Chrome"

    _app.translator.open_google_window = _fake_open
    t0 = time.time()
    _app.btn_open_google.invoke()
    _dt = time.time() - t0
    check("GUI: bam nut KHONG treo giao dien (chay o luong nen)", _dt < 0.3, f"{_dt:.2f}s")
    # final2 (user 20:56): nut Google LUON bat; bam lai khi dang mo khong mo phien 2.
    check("GUI: dang mo -> nut VAN bat (luon bam duoc)", str(_app.btn_open_google.cget("state")) == "normal")
    _app.btn_open_google.invoke()  # bam lan 2 khi dang mo
    _app._open_google_window()      # va goi truc tiep
    _pump(_app, lambda: not _app._g_busy)
    check("GUI: bam 3 lan khi dang mo -> open_google_window chi 1 lan (khong phien thu 2)",
          calls["open"] == 1 and calls["max_active"] == 1, str(calls))
    check("GUI: mo xong -> nut mo lai + trang thai 'dang mo'",
          str(_app.btn_open_google.cget("state")) == "normal"
          and _app.google_status_label.cget("text") == _app.t("g_status_open"),
          _app.google_status_label.cget("text"))
    check("GUI: mo xong -> thanh trang thai noi da mo o dau",
          "Google Chrome" in _app.status_var.get(), _app.status_var.get())

    # that bai -> hop thoai ly do de hieu
    _app.translator.open_google_window = lambda: (False, "Không tìm thấy Edge")
    with mock.patch.object(_gui.messagebox, "showwarning") as _mw:
        _app.btn_open_google.invoke()
        _pump(_app, lambda: not _app._g_busy)
    _args = _mw.call_args[0] if _mw.call_args else ("", "")
    check("GUI: that bai -> hop canh bao kem ly do",
          _mw.call_count == 1 and "Không tìm thấy Edge" in _args[1]
          and _args[0] == _app.t("g_fail_title"), str(_args)[:160])

    def _boom():
        raise RuntimeError("x")

    _app.translator.open_google_window = _boom
    with mock.patch.object(_gui.messagebox, "showwarning") as _mw:
        _app.btn_open_google.invoke()
        _pump(_app, lambda: not _app._g_busy)
    check("GUI: backend nem loi -> van hop canh bao, app khong vo", _mw.call_count == 1)

    # --- trang thai tu cap nhat
    _st = {"v": "closed"}
    _app.translator.google_window_status = lambda: _st["v"]
    for want, key in (("verify", "g_status_verify"), ("open", "g_status_open"),
                      ("closed", "g_status_closed")):
        _st["v"] = want
        _app._google_status_tick()
        if _app._g_status_thread is not None:
            _app._g_status_thread.join(2)
        _app._google_status_tick()
        _app.update_idletasks()
        check(f"GUI: trang thai '{want}' hien dung",
              _app.google_status_label.cget("text") == _app.t(key),
              _app.google_status_label.cget("text"))
    _st["v"] = "verify"
    _app._google_status_tick()
    _app._g_status_thread.join(2)
    _app._google_status_tick()
    check("GUI: can xac minh -> chu dam mau cam (noi bat)",
          "bold" in str(_app.google_status_label.cget("font"))
          and str(_app.google_status_label.cget("foreground")).lower() in ("#b45309", "#fbbf24"))
    check("GUI: kiem tra trang thai tu lap lai (~2 s)",
          bool(_app._g_tick_id), str(_app._g_tick_id))
    _slow = threading.Event()

    def _slow_status():
        _slow.wait(3)
        return "open"

    _app.translator.google_window_status = _slow_status
    _app._g_status_thread = None
    t0 = time.time()
    _app._google_status_tick()
    check("GUI: kiem tra trang thai cham (CDP) KHONG treo giao dien", time.time() - t0 < 0.3)
    _slow.set()
    _app._g_status_thread.join(2)

    # --- combo noi mo -> set_google_window_mode + luu cai dat
    def _fake_mode(choice):
        calls["mode"].append(choice)
        return True, "cửa sổ riêng"

    _app.translator.set_google_window_mode = _fake_mode
    _vals = list(_app.google_mode_combo.cget("values"))
    check("GUI: combo chinh co 2 lua chon (mac dinh + cua so rieng)", len(_vals) == 2, str(_vals))
    _app.google_mode_combo.set(_app.t("g_mode_app"))
    _app.google_mode_combo.event_generate("<<ComboboxSelected>>")
    _pump(_app, lambda: calls["mode"] and not _app._g_busy)
    with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), encoding="utf-8") as f:
        _saved = json.load(f)
    check("GUI: chon 'cua so rieng' -> set_google_window_mode('app_window')",
          calls["mode"] == ["app_window"], str(calls["mode"]))
    check("GUI: lua chon duoc LUU (settings.json google_browser=app_window)",
          _saved.get("google_browser") == "app_window", str(_saved.get("google_browser")))
    check("GUI: combo Nang cao dong bo theo", _app.google_mode_adv_combo.get() == _app.t("g_mode_app"))
    # Nang cao: ho so Chrome hang ngay chi o Cai dat
    check("GUI: 'ho so Chrome hang ngay' CHI co o Cai dat > Nang cao",
          _app.t("g_mode_real") in _app.google_mode_adv_combo.cget("values")
          and _app.t("g_mode_real") not in _app.google_mode_combo.cget("values"))
    _app.google_mode_adv_combo.set(_app.t("g_mode_real"))
    with mock.patch.object(_gui.messagebox, "showinfo"):
        _app._save_settings()
    with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), encoding="utf-8") as f:
        _saved = json.load(f)
    check("GUI: Luu cai dat voi Nang cao = ho so Chrome -> google_browser=real_profile",
          _saved.get("google_browser") == "real_profile", str(_saved.get("google_browser")))
    check("GUI: dang dung ho so Chrome -> combo chinh hien them lua chon do",
          _app.google_mode_combo.get() == _app.t("g_mode_real"), _app.google_mode_combo.get())
    # Dang mo thi doi che do bi chan (khong 2 phien)
    _app._g_busy = True
    check("GUI: dang mo cua so -> doi che do bi bo qua", _app._set_google_mode("default") is False)
    _app._g_busy = False

    # --- nhan trinh duyet mac dinh
    from app import system_browser as _sb  # noqa: E402

    class _BI:
        def __init__(self, name):
            self.name = name

    class _BD:
        def __init__(self, name, chromium):
            self.name, self.chromium = name, chromium

    for ret, want in (((_BI("Google Chrome"), ""), "Google Chrome"),
                      ((_BI("Microsoft Edge"), "Firefox ..."), "Microsoft Edge"),
                      ((None, ""), None)):
        with mock.patch.object(_sb, "resolve_browser", return_value=ret), \
             mock.patch.object(_sb, "detect_default_browser", return_value=None):
            _app._g_default_lbl = None
            lbl = _app._google_default_label()
        if want is None:
            ok = lbl == _app.t("g_mode_default_unknown")
        elif ret[1]:
            ok = lbl == _app.t("g_mode_default_fallback", name=want)
        else:
            ok = lbl == _app.t("g_mode_default", name=want)
        check(f"GUI: nhan trinh duyet mac dinh ({want})", ok, lbl)
    # E4: mac dinh cua may la Firefox -> noi THANG "Firefox chua ho tro — dung Edge"
    for lg, want in (("vi", "Firefox chưa hỗ trợ — dùng Edge"),
                     ("en", "Firefox not supported — uses Edge"),
                     ("fr", "Firefox non pris en charge — utilise Edge")):
        _a2 = _app if lg == "vi" else None
        _txt = _gui.App.t(_app, "g_mode_default_unsupported", default="Firefox", name="Edge") \
            if lg == "vi" else STRINGS[lg]["g_mode_default_unsupported"].format(default="Firefox", name="Edge")
        check(f"i18n [{lg}]: nhan Firefox -> '{want}'", _txt == want, _txt)
    with mock.patch.object(_sb, "resolve_browser",
                           return_value=(_BI("Microsoft Edge"), "Trình duyệt mặc định là Firefox ...")), \
         mock.patch.object(_sb, "detect_default_browser", return_value=_BD("Firefox", False)):
        _app._g_default_lbl = None
        lbl = _app._google_default_label()
    check("GUI: mac dinh Firefox -> combo hien 'Firefox chua ho tro — dung Edge'",
          lbl == "Firefox chưa hỗ trợ — dùng Edge", lbl)
    _app._g_default_lbl = None

    # --- bo cuc theo luong + tuy chon it dung o Nang cao
    _ys = [w.winfo_rooty() for w in (_app.queue_card, _app._opts_card, _app._footer,
                                     _app._export_card)]
    _app.nb.select(0)
    _app.update_idletasks()
    _ys = [w.winfo_y() for w in (_app.queue_card, _app._opts_card, _app._footer, _app._export_card)]
    check("GUI: thu tu 1 Sach -> 2 Ngon ngu -> 3 Dich -> 4 Ket qua", _ys == sorted(_ys), str(_ys))
    for _w, _n in ((_app.engine_combo, "bo doc OCR"),):
        check(f"GUI: {_n} nam o Cai dat", str(_w).startswith(str(_app.tab_settings)))
    check("GUI: nut Luu/Mo project khong con trung lap tren tab Dich (da co trong menu File)",
          not hasattr(_app, "btn_open_project") and not hasattr(_app, "btn_save_project"))
    check("GUI: hang doi rong -> an thanh nut tren (khong 2 bo nut trung)",
          not _app._queue_bar.winfo_manager())

    # --- E2: KEYLESS-ONLY (user 2026-11-22): khong con DeepL/Microsoft o giao dien
    _pv = " ".join(map(str, _app.prov_combo.cget("values"))).lower()
    # N4 (user 22:03): bo hẳn MyMemory. UIC (v1.6.7): LibreTranslate AN HOAN TOAN
    # -> con 2: Google + Dich offline.
    check("GUI: combo dich vu chi 2 dich vu khong can ma khoa (Google + offline; khong DeepL/Microsoft/MyMemory/Libre)",
          len(_app.prov_combo.cget("values")) == 2 and "deepl" not in _pv and "microsoft" not in _pv
          and "mymemory" not in _pv and "libre" not in _pv, _pv)
    check("GUI: khong con o 'Ma khoa DeepL' trong Cai dat", not hasattr(_app, "deepl_entry"))
    check("GUI: khong con o 'CHI dung dich vu mien phi' (vo nghia khi chi con dich vu mien phi)",
          not hasattr(_app, "free_only_var")
          and all("chk_free_only" not in STRINGS[lg] for lg in ("vi", "en", "fr")))

    # --- N4: MyMemory da bo -> thong bao dich vu nay dung Google mat ket noi
    # (OutageBackoff): translator goi on_provider_notice trong LUONG DICH ->
    # GUI hien NGAY (dong cam o thanh trang thai + log), dung ngon ngu.
    import threading as _th  # noqa: E402

    # chi chu RIENG tieng Viet (khong gom e/a/u co dau cua tieng Phap)
    _VI_RE2 = re.compile(r"[ăđơưãõìòýĩũáíóúạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
    from app.warn_i18n import wmsg as _wmsg_n4  # noqa: E402

    _vi_notice = _wmsg_n4("google_outage_wait", s=48, n=3)
    for lg in ("vi", "en", "fr"):
        a = _app if lg == "vi" else _mk(lg)
        check(f"thong bao [{lg}]: translator.on_provider_notice da duoc noi vao GUI",
              callable(getattr(a.translator, "on_provider_notice", None)))
        _lb = a._status_label
        _on = lambda: str(_lb.cget("text")).startswith("⚠") and a._provider_notice is not None  # noqa: E731
        check(f"thong bao [{lg}]: chua co bao -> thanh trang thai binh thuong", not _on())
        with mock.patch.object(a.translator.cooldown, "remaining", return_value=20 * 3600 + 22 * 60), \
             mock.patch.object(a.translator.cooldown, "is_blocked", return_value=True):
            _t = _th.Thread(target=a.translator.on_provider_notice, args=("google", _vi_notice))
            _t0 = time.time()
            _t.start()
            _t.join()
            _ok = _pump(a, _on, 3.0)
            _dt = time.time() - _t0
            a.update_idletasks()
            txt = str(_lb.cget("text"))
            _log = a.log_text.get("1.0", "end")
            check(f"thong bao [{lg}]: hien NGAY tren thanh trang thai (<1 s, khong cho het dot)",
                  _ok and _dt < 1.0, f"{_dt:.2f}s")
            check(f"thong bao [{lg}]: co thoi gian cho truoc khi tu thu lai (48 giay)",
                  "48" in txt and "Google" in txt, txt)
            check(f"thong bao [{lg}]: chu cam dam (viec quan trong)",
                  str(_lb.cget("foreground")).upper() in ("#B45309", "#FBBF24")
                  and "bold" in str(_lb.cget("font")), str(_lb.cget("font")))
            check(f"thong bao [{lg}]: 1 dong, khong bi cat chu", _lb.winfo_reqwidth() <= _lb.winfo_width() + 1
                  and _lb.winfo_rootx() + _lb.winfo_width() <= a.winfo_rootx() + a.winfo_width(),
                  f"req={_lb.winfo_reqwidth()} w={_lb.winfo_width()}")
            _full = [ln for ln in _log.split("\n") if ln.startswith("⚠") and "Google" in ln]
            check(f"thong bao [{lg}]: ban day du vao nhat ky (gom ca phan sau ';' - khong bo doan nao)",
                  bool(_full) and "48" in _full[-1] and "3" in _full[-1] and len(_full[-1]) > len(txt),
                  str(_full[-1:]))
            a.set_status("48% — x")
            a.update()
            check(f"thong bao [{lg}]: tien do KHONG ghi de dong bao", str(_lb.cget("text")) == txt)
            if lg != "vi":
                check(f"thong bao [{lg}]: khong co chu Viet", not _VI_RE2.search(txt + _full[-1]), txt)
            else:
                check("thong bao [vi]: dung chu 'Mất kết nối tới Google Dịch - tạm dừng 48 giây'",
                      "Mất kết nối tới Google Dịch - tạm dừng 48 giây" in txt, txt)
            a._clear_provider_notice()
            a.update()
            check(f"thong bao [{lg}]: dot moi khi van bi chan -> van hien", _on())
        with mock.patch.object(a.translator.cooldown, "is_blocked", return_value=False):
            a._clear_provider_notice()
            a.update()
        check(f"thong bao [{lg}]: het bi chan -> dot moi tra thanh trang thai binh thuong",
              not _on() and str(_lb.cget("textvariable")) == str(a.status_var),
              str(_lb.cget("textvariable")))
        if a is not _app:
            a.destroy()
    # chuyen dich vu cu (config.load_settings dat co _migrated_provider) -> noi ro 1 lan
    a = _mk("en", settings={"translate_provider": "deepl", "deepl_key": "x"})
    check("thong bao [en]: settings cu DeepL -> log noi ro da chuyen sang Google",
          "deepl" in a.log_text.get("1.0", "end") and "Google" in a.log_text.get("1.0", "end"))
    a.destroy()
    _left = [(lg, k) for lg in ("vi", "en", "fr") for k in ("prov_deepl", "prov_ms", "lbl_deepl_key")
             if k in STRINGS[lg]]
    check("i18n: da xoa prov_deepl/prov_ms/lbl_deepl_key o ca vi/en/fr", not _left, str(_left))
    _paid = [(lg, k) for lg in ("vi", "en", "fr") for k, v in STRINGS[lg].items()
             if isinstance(v, str) and ("DeepL" in v or "Microsoft Translator" in v)]
    check("i18n: khong con chuoi nao nhac DeepL/Microsoft Translator", not _paid, str(_paid[:3]))
    # N4 (user 22:03): bo hẳn MyMemory o giao dien
    _mm_keys = [(lg, k) for lg in ("vi", "en", "fr") for k in STRINGS[lg]
                if k.startswith(("notice_mm_", "lbl_mm_email")) or k == "prov_mymemory"]
    check("N4 i18n: da xoa notice_mm_*/lbl_mm_email*/prov_mymemory o ca vi/en/fr", not _mm_keys, str(_mm_keys[:4]))
    _mm_txt = [(lg, k) for lg in ("vi", "en", "fr") for k, v in STRINGS[lg].items()
               if isinstance(v, str) and "mymemory" in v.lower()]
    check("N4 i18n: khong con chuoi giao dien nao nhac MyMemory", not _mm_txt, str(_mm_txt[:4]))
    check("N4 GUI: khong con o email MyMemory trong Cai dat", not hasattr(_app, "mm_email_entry"))
    check("N4 GUI: PROVIDER_SHORT khong con MyMemory", "mymemory" not in _gui.PROVIDER_SHORT)
    with open(_gui.__file__, encoding="utf-8") as _gf:
        _mm_lines = [ln.strip() for ln in _gf if "mymemory" in ln.lower()]
    check("N4 GUI: gui.py chi con 1 dong nhac ten dich vu cu = hang so MIGRATION (xoa khoa cai dat cu)",
          _mm_lines == ['_LEGACY_EMAIL_KEY = "mymemory_email"'], str(_mm_lines))
    with open(_gui.__file__, encoding="utf-8") as _gf:
        _gsrc = _gf.read()
    check("N4 GUI: khong con goi cooldown.is_quota_blocked (backend da bo)", "is_quota_blocked" not in _gsrc)
    check("N4 i18n: da xoa erract_E-NET-05 o ca vi/en/fr",
          not [lg for lg in ("vi", "en", "fr") if "erract_E-NET-05" in STRINGS[lg]])
    _a4 = _mk("vi", settings={"translate_provider": "mymemory", "mymemory_email": "x@example.com"})
    check("N4 GUI: settings cu chon MyMemory -> combo hien Google",
          _a4.prov_combo.get() == _a4.t("prov_google"), _a4.prov_combo.get())
    _a4.destroy()

    # --- N3 (user 22:00): the bao "Google tam khong dung duoc" o cua so chinh
    for lg in ("vi", "en", "fr"):
        a = _mk(lg, settings={"ui_lang": lg})
        a.geometry("1366x700+0+0")
        _pump(a, lambda: False, 0.3)
        check(f"N3 [{lg}]: the bao an mac dinh", not a._offline_card.winfo_ismapped())
        _ra = time.time() + 1800
        a._show_offline_decision("HTTP 429", _ra)
        _pump(a, lambda: a._offline_card.winfo_ismapped(), 3)
        _m = a._offline_msg.cget("text")
        check(f"N3 [{lg}]: hien the bao, KHONG mo cua so rieng (khong chan)",
              a._offline_card.winfo_ismapped()
              and not [w for w in a.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_ismapped()])
        _exp_st = STRINGS[lg]["status_wait_online"].format(
            what=STRINGS[lg]["n3_what_blocked"],
            when=STRINGS[lg]["n3_retry_at"].format(t=time.strftime("%H:%M", time.localtime(_ra))))
        check(f"N3 [{lg}]: the bao + thanh trang thai = 'Google tam chan — tu thu lai luc HH:MM' (khong ma)",
              _m == STRINGS[lg]["n3_notice_short"].format(what=STRINGS[lg]["n3_what_blocked"])
              and a.status_var.get() == _exp_st, _m + " | " + a.status_var.get())
        # coordinator 23:01: KHONG chuoi nao nguoi dung thay co ma ky thuat
        _vis = [a.status_var.get(), _m, a.progress_label.cget("text"), a._status_label.cget("text")]
        _vis += [a.queue_row_text(f) for f in a.files]
        _vis += [" ".join(map(str, a.page_tree.item(i, "values"))) for i in a.page_tree.get_children()]
        check(f"N3 [{lg}]: khong chuoi hien thi nao khop HTTP ddd / E-XXX-n / 429",
              not [v for v in _vis if re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|429", str(v))], str(_vis))
        check(f"N3 [{lg}]: ma ky thuat (HTTP 429) van co trong nhat ky", "HTTP 429" in a.log_text.get("1.0", "end"))
        # Thong bao backend chua ma -> thanh trang thai sach, nhat ky giu nguyen
        a._show_provider_notice("google", "Google giới hạn tốc độ (HTTP 429) E-NET-05; thử lại sau", None)
        _sv = a._status_label.cget("text") + a.status_var.get()
        check(f"N3 [{lg}]: thong bao backend co '(HTTP 429) E-NET-05' -> thanh trang thai khong con ma",
              not re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|429", _sv) and "E-NET-05" in a.log_text.get("1.0", "end"), _sv)
        a._clear_provider_notice()
        # coordinator 23:52 (4): backend gui "google [E-NET-01]: ..." -> bo tien to
        # provider + ma o MOI cho nguoi dung thay; nhat ky giu nguyen ban day du.
        _raw = "google [E-NET-01]: Google tạm chặn — tự thử lại lúc 23:22"
        a.set_status(_raw)
        check(f"N3 [{lg}]: set_status('google [E-NET-01]: ...') -> thanh trang thai chi con cau binh thuong",
              a.status_var.get() == "Google tạm chặn — tự thử lại lúc 23:22", a.status_var.get())
        check(f"N3 [{lg}]: ban co ma + tien to provider van nam trong nhat ky", _raw in a.log_text.get("1.0", "end"))
        a._show_provider_notice("google", _raw, None)
        _pt = str(a._status_label.cget("text"))
        check(f"N3 [{lg}]: thong bao provider 'google [E-NET-01]:' -> nhan khong con 'google [' / ma",
              not re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|429", _pt) and not re.search(r"(?i)\bgoogle\s*\[|^⚠\s*google\s*:", _pt),
              _pt)
        a._clear_provider_notice()
        a._offline_msg.configure(text="⚠ google [E-NET-01]: Google tạm chặn:")
        check(f"N3 [{lg}]: the N3 cung loc tien to provider + ma",
              a._offline_msg.cget("text") == "⚠ Google tạm chặn:", a._offline_msg.cget("text"))
        # coordinator 23:52 (2): reason that cua backend -> chu de hieu
        for _rs, _key, _vi in (("blocked", "n3_what_blocked", "Google tạm chặn"),
                               ("verification", "n3_what_verify", "Google cần xác minh"),
                               ("network", "n3_what_net", "Mất kết nối mạng")):
            check(f"N3 [{lg}]: reason '{_rs}' -> {_key} ('{STRINGS[lg][_key]}')",
                  a._reason_kind(_rs) == _key and (lg != "vi" or STRINGS["vi"][_key] == _vi), a._reason_kind(_rs))
        check(f"N3 [{lg}]: 'Mất kết nối mạng' dung chuoi ngon ngu",
              STRINGS[lg]["n3_what_net"] == {"vi": "Mất kết nối mạng", "en": "No network connection",
                                             "fr": "Pas de réseau"}[lg], STRINGS[lg]["n3_what_net"])
        # coordinator 23:52 (1): on_done that = danh sach doan (khong phai int)
        a._upgrade_reported = False
        a._on_offline_upgraded([{"page": 1}, {"page": 2}, {"page": 2}])
        check(f"N3 [{lg}]: on_done(list 3 doan) -> bao 'nang cap 3 doan'",
              a.status_var.get() == STRINGS[lg]["n3_upgraded"].format(n=3), a.status_var.get())
        a._on_offline_upgraded(3)
        check(f"N3 [{lg}]: cung dot, backend bao lan 2 (on_offline_upgraded) -> nhat ky chi 1 dong",
              a.log_text.get("1.0", "end").count(STRINGS[lg]["n3_upgraded"].format(n=3)) == 1)
        check(f"N3 [{lg}]: _upgrade_count int/list/dict/None",
              [_gui._upgrade_count(x) for x in (3, [1, 2], {"n": 4}, {"blocks": [1]}, None, "x", -2)]
              == [3, 2, 4, 1, 0, 0, 0])
        check(f"N3 [{lg}]: log_offline_active noi ro offline la do NGUOI DUNG chon (khong 'tu chuyen')",
              not re.search(r"tự chuyển|automatiquement à la traduction|switched automatically", STRINGS[lg]["log_offline_active"])
              and STRINGS[lg]["btn_n3_offline"].split(" (")[0] in STRINGS[lg]["log_offline_active"]
              if lg != "en" else "Translate offline now" in STRINGS[lg]["log_offline_active"],
              STRINGS[lg]["log_offline_active"])
        check(f"N3 [{lg}]: 2 nut + o nho dung chuoi ngon ngu",
              a.btn_offline_now.cget("text") == STRINGS[lg]["btn_n3_offline"]
              and a.btn_wait_online.cget("text") == STRINGS[lg]["btn_n3_wait"]
              and a.chk_n3_remember.cget("text") == STRINGS[lg]["chk_n3_remember"])
        _right = max(w.winfo_rootx() + w.winfo_width() for w in (a.btn_offline_now, a.btn_wait_online, a.chk_n3_remember))
        check(f"N3 [{lg}]: nut the bao nam trong cua so (khong tran)",
              _right <= a.winfo_rootx() + a.winfo_width(), f"{_right}")
        if lg != "vi":
            check(f"N3 [{lg}]: khong lan chu Viet", not _VI_RE2.search(_m + a.status_var.get()), _m)
        a._choose_wait_online()
        a._on_online_back()
        check(f"N3 [{lg}]: online co lai -> an the", not a._offline_card.winfo_ismapped())
        _vals = list(a.offline_policy_combo.cget("values"))
        check(f"N3 [{lg}]: Cai dat > Nang cao co o chon 3 cach (hoi/cho/offline), mac dinh 'hoi'",
              len(_vals) == 3 and a.offline_policy_combo.get() == STRINGS[lg]["offline_policy_ask"], str(_vals))
        if lg == "vi":
            a.offline_policy_combo.set(STRINGS[lg]["offline_policy_wait"])
            with mock.patch.object(_gui.messagebox, "showinfo"):
                a._save_settings()
            check("N3 [vi]: Luu cai dat -> offline_fallback_policy = wait",
                  a.settings.get("offline_fallback_policy") == "wait")
        a.destroy()

    # --- N5 (user 23:07): bo dich offline tai khi can - Cai dat > Dich offline
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fake_model_store import FakeModelStore  # noqa: E402

    _CODE_RE = re.compile(r"HTTP \d{3}|E-[A-Z]+-\d+|429|Errno|urlopen|Traceback")
    for lg in ("vi", "en", "fr"):
        _fk = FakeModelStore()
        _gui.App._MS_OVERRIDE = _fk
        a = _mk(lg, settings={"ui_lang": lg})
        T = STRINGS[lg]
        _titles = [w.cget("text") for w in a._ms_frame.master.winfo_children() if w.winfo_class() == "TLabelframe"]
        check(f"N5 [{lg}]: Cai dat co muc '{T['sec_offline_models']}'", T["sec_offline_models"] in _titles, str(_titles))
        _r = a._ms_rows
        check(f"N5 [{lg}]: liet ke du 4 cap ngon ngu kem dung luong",
              sorted(_r) == ["en_vi", "fr_vi", "ja_vi", "vi_en"]
              and [w.cget("text") for w in a._ms_frame.grid_slaves(row=1, column=1)] == ["152 MB"], str(sorted(_r)))
        check(f"N5 [{lg}]: trang thai chua tai / da tai / hong dung chuoi",
              (_r["en_vi"]["status"].cget("text"), _r["vi_en"]["status"].cget("text"), _r["ja_vi"]["status"].cget("text"))
              == (T["ms_st_missing"], T["ms_st_installed"], T["ms_st_broken"]))
        check(f"N5 [{lg}]: nut theo trang thai: chua tai = Tai (MB); da tai = Xoa; hong = Tai lai + Xoa",
              _r["en_vi"]["btn"].cget("text") == T["ms_btn_download_mb"].format(mb="152 MB")
              and _r["en_vi"]["btn"].winfo_manager() and not _r["en_vi"]["del"].winfo_manager()
              and not _r["vi_en"]["btn"].winfo_manager() and _r["vi_en"]["del"].winfo_manager()
              and _r["ja_vi"]["btn"].cget("text") == T["ms_btn_redownload"] and _r["ja_vi"]["del"].winfo_manager())
        if lg != "vi":
            _ui = " ".join(r[k].cget("text") for r in _r.values() for k in ("status", "btn", "del"))
            check(f"N5 [{lg}]: chu trang thai/nut khong lan chu Viet", not _VI_RE2.search(_ui), _ui)
        # dang tai: dung o 42% -> 'Dang tai 42%', thanh tien do 42, nut Huy
        _fk.mode = "hold"
        a._ms_action("en_vi")

        def _dl42():
            return (int(float(_r["en_vi"]["bar"].cget("value"))) == 42
                    and _r["en_vi"]["status"].cget("text") == T["ms_st_downloading"].format(pct=42))

        # cho DU ca chu lan thanh (realpc: may 2 nhan - khong kiem khi moi 1 nua da ve)
        _pump(a, _dl42, 10)
        check(f"N5 [{lg}]: dang tai -> 'N%' + thanh tien do + nut Huy",
              _dl42() and _r["en_vi"]["btn"].cget("text") == T["ms_btn_cancel"],
              f"chu='{_r['en_vi']['status'].cget('text')}' thanh={_r['en_vi']['bar'].cget('value')} "
              f"nut='{_r['en_vi']['btn'].cget('text')}'")
        # realpc 'chu 41% / thanh 42%': chu va thanh PHAI cung 1 gia tri o MOI lan
        # bao tien do, ca o so le sat bien lam tron (41.99999%, 99.6% chua xong).
        _tot = 152 * 1024 * 1024
        _mism = []
        for _got in (1, int(_tot * 0.42), int(_tot * 0.415), int(_tot * 0.4149999), _tot // 3,
                     int(_tot * 0.996), _tot - 1):
            a._ms_on_progress("en_vi", _got, _tot)
            _lbl = _r["en_vi"]["status"].cget("text")
            _bar = int(float(_r["en_vi"]["bar"].cget("value")))
            if _lbl != T["ms_st_downloading"].format(pct=_bar):
                _mism.append((_got, _lbl, _bar))
        check(f"N5 [{lg}]: chu 'N%' va thanh tien do LUON cung 1 so (7 gia tri sat bien lam tron, chua xong <= 99%)",
              not _mism and int(float(_r["en_vi"]["bar"].cget("value"))) == 99, str(_mism))
        a._ms_on_progress("en_vi", int(_tot * 0.42), _tot)
        a._ms_action("en_vi")  # Huy
        _pump(a, lambda: "en_vi" not in a._ms_dl, 5)
        check(f"N5 [{lg}]: Huy -> ve 'chua tai', bao da huy",
              _r["en_vi"]["status"].cget("text") == T["ms_st_missing"]
              and T["ms_cancelled"].format(name=a._ms_name(_r["en_vi"]["item"])) in a._ms_err.cget("text"))
        _fk.mode = "ok"
        a._ms_action("en_vi")
        _pump(a, lambda: "en_vi" not in a._ms_dl, 5)
        check(f"N5 [{lg}]: tai xong -> 'da tai', thanh 100%, co nut Xoa",
              _r["en_vi"]["status"].cget("text") == T["ms_st_installed"]
              and int(float(_r["en_vi"]["bar"].cget("value"))) == 100 and _r["en_vi"]["del"].winfo_manager())
        a._ms_delete("en_vi")
        a.update()
        check(f"N5 [{lg}]: Xoa -> backend delete + ve 'chua tai'",
              ("delete", "en_vi") in _fk.calls and _r["en_vi"]["status"].cget("text") == T["ms_st_missing"])
        _fk.mode = "net"
        a._ms_action("fr_vi")
        _pump(a, lambda: "fr_vi" not in a._ms_dl, 5)
        _e = a._ms_err.cget("text")
        _lgt = a.log_text.get("1.0", "end")
        _bparts = {  # realpc: in TUNG dieu kien -> lan chay Windows sau biet dung cho hong
            "cau": _e == T["model_dl_no_network"].format(name=a._ms_name(_r["fr_vi"]["item"])),
            "khong_ma_ui": not _CODE_RE.search(_e + a.status_var.get()),
            "key_trong_log": "model_dl_no_network" in _lgt,
            "khong_urlopen_log": "urlopen" not in _lgt,
            "trang_thai": _r["fr_vi"]["status"].cget("text") == T["ms_st_missing"],
        }
        check(f"N5 [{lg}]: khong co mang -> cau de hieu (khong ma loi), ma loi (model_dl_no_network) chi o nhat ky, khong lo chuoi loi tho",
              all(_bparts.values()),
              f"{_e} | {[k for k, v in _bparts.items() if not v]} | status='{a.status_var.get()}' | log=...{_lgt[-200:]!r}")
        _fk.mode = "disk"
        a._ms_action("fr_vi")
        _pump(a, lambda: "fr_vi" not in a._ms_dl, 5)
        check(f"N5 [{lg}]: o dia day -> cau de hieu", a._ms_err.cget("text") == T["model_dl_disk_space"].format(
            name=a._ms_name(_r["fr_vi"]["item"])), a._ms_err.cget("text"))
        # --- N3 + N5: bam 'Dich offline ngay' khi chua co bo dich en->vi
        _fk.mode = "ok"
        a.src_combo.set(next(v for v in a.src_combo.cget("values") if v.startswith("en ")))
        a.translator.choose_offline_now = mock.Mock(return_value="offline")
        a.translator.choose_wait_online = mock.Mock(return_value="wait")
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.update()
        check(f"N5/N3 [{lg}]: chua co bo dich -> the bao de nghi '{T['btn_n3_download'].format(mb='152 MB')}', CHUA chuyen offline",
              a.btn_n3_download.winfo_manager() and not a.btn_offline_now.winfo_manager()
              and a.btn_n3_download.cget("text") == T["btn_n3_download"].format(mb="152 MB")
              and a.translator.choose_offline_now.call_count == 0 and a._offline_card.winfo_manager())
        check(f"N5/N3 [{lg}]: viec dich van CHO Google (dong hang doi/thanh trang thai khong ma)",
              not _CODE_RE.search(a.status_var.get() + a._offline_msg.cget("text")), a.status_var.get())
        _right = max(w.winfo_rootx() + w.winfo_width() for w in (a.btn_n3_download, a.btn_wait_online, a.chk_n3_remember))
        check(f"N5/N3 [{lg}]: the de nghi tai nam trong cua so", _right <= a.winfo_rootx() + a.winfo_width(), str(_right))
        a.btn_n3_download.invoke()
        _pump(a, lambda: a.translator.choose_offline_now.call_count == 1, 5)
        check(f"N5/N3 [{lg}]: tai xong -> TU dich tiep offline (choose_offline_now 1 lan), an the",
              a.translator.choose_offline_now.call_count == 1 and not a._offline_card.winfo_manager()
              and _fk.pairs["en_vi"]["status"] == "installed")
        # khong tai duoc -> noi ro, van cho Google, khong chuyen offline
        _fk.pairs["en_vi"]["status"] = "missing"
        a.translator.choose_offline_now.reset_mock()
        _fk.mode = "net"
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.btn_n3_download.invoke()
        _pump(a, lambda: "en_vi" not in a._ms_dl and a.btn_offline_now.winfo_manager(), 5)
        check(f"N5/N3 [{lg}]: khong tai duoc -> bao ro + VAN CHO Google, khong chuyen offline, nut offline hien lai",
              a.translator.choose_offline_now.call_count == 0 and a._offline_card.winfo_manager()
              and a._offline_msg.cget("text") == T["n3_dl_fail_short"]
              and T["n3_dl_fail"].split("{err}")[1].strip() in a.status_var.get()
              and not _CODE_RE.search(a.status_var.get()), a.status_var.get())
        # dang tai ma user bam 'Cho Google' -> tai xong KHONG tu chuyen offline
        _fk.mode = "hold"
        _fk.release.clear()
        a.btn_offline_now.invoke()
        a.btn_n3_download.invoke()
        _pump(a, lambda: int(float(a._n3_dl_bar.cget("value"))) == 42, 5)
        check(f"N5/N3 [{lg}]: dang tai -> thanh tien do trong the + chu 'N%' + thanh trang thai noi ro van cho Google",
              a._n3_dl_bar.winfo_manager() and a.btn_n3_download.cget("text") == T["ms_st_downloading"].format(pct=42)
              and a.status_var.get() == T["n3_dl_running"].format(what=a._n3_dl_what, pct=42), a.status_var.get())
        a.btn_wait_online.invoke()
        _fk.release.set()
        _pump(a, lambda: "en_vi" not in a._ms_dl, 5)
        check(f"N5/N3 [{lg}]: bam 'Cho Google' luc dang tai -> tai xong KHONG tu chuyen offline",
              a.translator.choose_offline_now.call_count == 0 and a.translator.choose_wait_online.call_count >= 1)
        # da co bo dich -> chuyen offline ngay, khong de nghi tai
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.update()
        check(f"N5/N3 [{lg}]: da co bo dich -> dich offline ngay, khong de nghi tai",
              a.translator.choose_offline_now.call_count == 1 and not a.btn_n3_download.winfo_manager())
        a._on_online_back()
        # --- N5 API that (worker 5b7fef02): moi i18n_key cua model_store -> cau thuong
        for _mode, _key in (("integrity", "model_dl_integrity"), ("notpinned", "model_dl_not_pinned"),
                            ("busy", "model_dl_busy"), ("unknown", "model_unknown")):
            _fk.mode = _mode
            a._ms_action("fr_vi")
            _pump(a, lambda: "fr_vi" not in a._ms_dl, 5)
            _e = a._ms_err.cget("text")
            check(f"N5 [{lg}]: loi '{_key}' -> cau de hieu dung chuoi, khong ma/chuoi loi tho",
                  _e == T[_key].format(name=a._ms_name(_r["fr_vi"]["item"])) and not _CODE_RE.search(_e)
                  and _key in a.log_text.get("1.0", "end"), _e)
        _fk.mode = "ok"
        # tai do dang (resumable_bytes) -> nut 'Tai tiep (con N MB)'; dang tai o noi
        # khac (status downloading + pct tu list_pairs) -> % + nut Huy bi khoa
        _fk.pairs["fr_vi"]["resumable_bytes"] = 60 * 1024 * 1024
        _fk.pairs["ja_vi"].update(status="downloading", pct=37)
        a._build_offline_models(a._ms_frame)
        a.update()
        _r2 = a._ms_rows
        check(f"N5 [{lg}]: tai do dang -> nut '{T['ms_btn_resume_mb'].format(mb='100 MB')}'",
              _r2["fr_vi"]["btn"].cget("text") == T["ms_btn_resume_mb"].format(mb="100 MB"), _r2["fr_vi"]["btn"].cget("text"))
        check(f"N5 [{lg}]: dang tai o cua so khac -> 'Dang tai 37%', thanh 37, nut Huy khoa",
              _r2["ja_vi"]["status"].cget("text") == T["ms_st_downloading"].format(pct=37)
              and int(float(_r2["ja_vi"]["bar"].cget("value"))) == 37
              and str(_r2["ja_vi"]["btn"].cget("state")) == "disabled", _r2["ja_vi"]["status"].cget("text"))
        _fk.pairs["fr_vi"]["resumable_bytes"] = 0
        _fk.pairs["ja_vi"].update(status="corrupt", pct=None)
        # xoa that bai (delete -> False) -> bao ro, giu trang thai
        _fk.delete = lambda pid: False
        a._ms_delete("vi_en")
        a.update()
        check(f"N5 [{lg}]: delete() tra False -> bao 'chua xoa duoc', van 'da tai'",
              a.status_var.get() == T["ms_err_delete"].format(name=a._ms_name(_r2["vi_en"]["item"]))
              and _r2["vi_en"]["status"].cget("text") == T["ms_st_installed"], a.status_var.get())
        del _fk.delete
        # khong co goi nao cho cap nay (ensure ready=False, missing=[]) -> KHONG
        # chuyen offline (dich offline khong tu tai ngam), van cho Google
        _fk.unroutable = {"en_vi"}
        _fk.pairs["en_vi"]["status"] = "missing"
        a.translator.choose_offline_now.reset_mock()
        _n_ens = sum(1 for c in _fk.calls if c[0] == "ensure")
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.update()
        check(f"N5/N3 [{lg}]: 'Dich offline ngay' goi ensure_model_for truoc khi chuyen",
              sum(1 for c in _fk.calls if c[0] == "ensure") == _n_ens + 1)
        check(f"N5/N3 [{lg}]: khong co bo dich nao cho cap -> bao ro '{T['n3_no_offline_route'][:30]}...', VAN cho Google",
              a.translator.choose_offline_now.call_count == 0 and a._offline_card.winfo_manager()
              and a._offline_msg.cget("text") == "⚠ " + T["n3_no_offline_route"]
              and a.status_var.get() == T["n3_no_offline_route"], a._offline_msg.cget("text"))
        _fk.unroutable = set()
        a._on_online_back()
        # M2M100: nut cu trong muc 'Dich' da gop vao muc 'Dich offline';
        # _download_m2m -> model_store.download("m2m100")
        _fk.pairs["m2m100"] = {"src": "*", "dst": "*", "kind": "m2m", "size_bytes": 1197 * 1024 * 1024,
                               "status": "missing", "name": "M2M100 1.2B"}
        a._build_offline_models(a._ms_frame)
        a._download_m2m()
        _pump(a, lambda: "m2m100" not in a._ms_dl, 5)
        check(f"N5 [{lg}]: _download_m2m -> model_store.download('m2m100') (cung duong muc Dich offline)",
              ("download", "m2m100") in _fk.calls and a._ms_rows["m2m100"]["status"].cget("text") == T["ms_st_installed"])

        def _all_texts(w):
            out = []
            for c in w.winfo_children():
                try:
                    out.append(str(c.cget("text")))
                except tk.TclError:
                    pass
                out += _all_texts(c)
            return out

        _txts = _all_texts(a)
        check(f"N5 [{lg}]: Cai dat khong con nut M2M / dong 'cap da cai' cu (khong lap 2 noi)",
              T["btn_m2m_download"] not in _txts
              and not [t for t in _txts if t.startswith(T["lbl_offline_pairs"].split("{")[0].strip() or "\x00")]
              and not hasattr(a, "_m2m_btn"), "")
        a.destroy()
    # migrate_legacy: 1 lan luc khoi dong (luong nen), log cau thuong khong duong dan
    _fkm = FakeModelStore()
    _fkm.migrate_lines = ["argos_en_vi: C:\\old\\_internal\\offline_models\\x -> C:\\Users\\u\\models\\x",
                          "m2m100: lỗi chép C:\\old\\m2m: PermissionError"]
    _gui.App._MS_OVERRIDE = _fkm
    _gui.App._MIGRATION_STARTED = False
    a = _mk("vi")
    _pump(a, lambda: "argos_en_vi" in a.log_text.get("1.0", "end") and "m2m100" in a.log_text.get("1.0", "end"), 5)
    a2 = _mk("vi")
    _pump(a2, lambda: False, 0.3)
    _lgm = a.log_text.get("1.0", "end")
    check("N5: migrate_legacy goi DUNG 1 lan du mo 2 cua so",
          _fkm.calls.count(("migrate",)) == 1, str(_fkm.calls))
    check("N5: log chep ban cu = cau thuong (da giu / chua chep duoc), khong lo duong dan",
          STRINGS["vi"]["log_ms_migrated"].format(name="argos_en_vi") in _lgm
          and STRINGS["vi"]["log_ms_migrate_failed"].format(name="m2m100") in _lgm and "C:\\" not in _lgm, _lgm[-300:])
    # R2: tren Linux duong dan Tesseract la /usr/bin/... -> "C:\\" luon vang;
    # kiem DUNG duong dan that cua may dang chay (moi OS).
    check("N5/R2: nhat ky nguoi dung khong chua duong dan Tesseract (moi OS)",
          bool(a.tesseract_cmd) and a.tesseract_cmd not in _lgm
          and os.path.dirname(a.tesseract_cmd) not in _lgm, f"tess={a.tesseract_cmd!r}")
    a2.destroy()
    a.destroy()
    for lg in ("vi", "en", "fr"):
        check(f"N5 i18n [{lg}]: du chuoi cho moi i18n_key cua model_store (khong ma, co {{name}})",
              all(k in STRINGS[lg] and "{name}" in STRINGS[lg][k] and not re.search(r"E-[A-Z]+-\d+|HTTP", STRINGS[lg][k])
                  for k in ("model_dl_no_network", "model_dl_integrity", "model_dl_not_pinned", "model_dl_disk_space",
                            "model_dl_busy", "model_dl_failed", "model_unknown")))
    # khong co backend model_store -> muc bao ro, nut offline van chay nhu cu
    _gui.App._MS_OVERRIDE = None
    with mock.patch.object(_gui.App, "_model_store", lambda self: None):
        a = _mk("vi")
        check("N5: chua co app/model_store.py -> muc 'Dich offline' bao ro, khong loi",
              any(w.cget("text") == STRINGS["vi"]["ms_unavailable"] for w in a._ms_frame.winfo_children()
                  if w.winfo_class() == "TLabel"))
        a.translator.choose_offline_now = mock.Mock()
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        check("N5: khong co backend -> 'Dich offline ngay' chay thang (khong ket)",
              a.translator.choose_offline_now.call_count == 1)
        a._on_online_back()
        a.destroy()

    # --- realfix D: N6 - goi y kem bo du phong chat luong cao M2M100
    class _OptStore(FakeModelStore):
        """ensure_model_for tra 'optional': ['m2m100'] cho cap co tieng Viet
        trong M2M_FIRST (giong app/model_store.py that) khi M2M100 chua co."""

        def __init__(self):
            super().__init__()
            self.pairs["m2m100"] = {"src": "*", "dst": "*", "kind": "m2m", "size_bytes": 1197 * 1024 * 1024,
                                    "status": "missing", "name": "M2M100 1.2B"}
            self.pairs["fr_en"] = {"src": "fr", "dst": "en", "kind": "opus", "size_bytes": 265 * 1024 * 1024,
                                   "status": "missing"}

        def ensure_model_for(self, src, dst):
            r = super().ensure_model_for(src, dst)
            if f"{src}_{dst}" in ("en_vi", "vi_en", "fr_vi", "vi_fr", "ja_vi", "ko_vi") \
                    and self.pairs["m2m100"]["status"] != "installed":
                r["optional"] = ["m2m100"]
            return r

    for lg in ("vi", "en", "fr"):
        T = STRINGS[lg]
        _fo = _OptStore()
        _gui.App._MS_OVERRIDE = _fo
        a = _mk(lg, settings={"ui_lang": lg})
        a.src_combo.set(next(v for v in a.src_combo.cget("values") if v.startswith("en ")))
        _seen = {}
        a.translator.choose_offline_now = mock.Mock(side_effect=lambda **k: _seen.setdefault("calls", list(_fo.calls)))
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.update()
        check(f"N6 [{lg}]: the N3 de nghi tai -> o '{T['n3_m2m_opt'].format(mb='1197 MB')[:40]}...' hien, TICK SAN",
              a.chk_n3_m2m.winfo_ismapped() and bool(a.n3_m2m_var.get())
              and a.chk_n3_m2m.cget("text") == T["n3_m2m_opt"].format(mb="1197 MB"), a.chk_n3_m2m.cget("text"))
        _right = max(w.winfo_rootx() + w.winfo_width() for w in (a.btn_n3_download, a.btn_wait_online,
                                                                 a.chk_n3_remember, a.chk_n3_m2m))
        check(f"N6 [{lg}]: the N3 (2 dong) van nam trong cua so", _right <= a.winfo_rootx() + a.winfo_width(), str(_right))
        a.btn_n3_download.invoke()
        _pump(a, lambda: ("download", "m2m100") in _fo.calls and "m2m100" not in a._ms_dl, 10)
        check(f"N6 [{lg}]: bo chinh xong -> dich tiep offline NGAY (truoc khi tai M2M100), roi tai M2M100 o nen",
              a.translator.choose_offline_now.call_count == 1
              and ("download", "en_vi") in _seen.get("calls", []) and ("download", "m2m100") not in _seen.get("calls", [])
              and _fo.pairs["m2m100"]["status"] == "installed" and not a.chk_n3_m2m.winfo_ismapped(),
              str(_seen.get("calls")))
        check(f"N6 [{lg}]: nhat ky bao dang tai kem bo du phong o nen",
              T["log_m2m_opt_start"].format(mb="1197 MB") in a.log_text.get("1.0", "end"))
        # bo tick -> KHONG tai M2M100
        _fo.pairs["en_vi"]["status"] = "missing"
        _fo.pairs["m2m100"]["status"] = "missing"
        _fo.calls.clear()
        a.translator.choose_offline_now = mock.Mock()
        a._show_offline_decision("blocked", time.time() + 900)
        a.update()
        a.btn_offline_now.invoke()
        a.update()
        a.n3_m2m_var.set(False)
        a.btn_n3_download.invoke()
        _pump(a, lambda: a.translator.choose_offline_now.call_count == 1 and not a._ms_dl, 10)
        _pump(a, lambda: False, 0.3)
        check(f"N6 [{lg}]: bo tick -> chi tai bo chinh, KHONG tai M2M100",
              ("download", "en_vi") in _fo.calls and ("download", "m2m100") not in _fo.calls, str(_fo.calls))
        a._on_online_back()
        # Cai dat > Dich offline: o 'tai kem' tick san + giai thich; tai en_vi -> tai kem
        _fo.pairs["en_vi"]["status"] = "missing"
        _fo.pairs["m2m100"]["status"] = "missing"
        _fo.calls.clear()
        a._build_offline_models(a._ms_frame)
        a.update()
        check(f"N6 [{lg}]: Cai dat co o 'tai kem M2M100 (1197 MB)' tick san + dong giai thich",
              a._ms_m2m_chk is not None and a._ms_m2m_chk.winfo_manager() == "grid" and bool(a.ms_m2m_var.get())
              and a._ms_m2m_chk.cget("text") == T["ms_m2m_opt"].format(mb="1197 MB")
              and a._ms_m2m_why.cget("text") == T["ms_m2m_why"])
        a._ms_action("en_vi")
        _pump(a, lambda: ("download", "m2m100") in _fo.calls and not a._ms_dl, 10)
        _ci = [c for c in _fo.calls if c[0] == "download"]
        check(f"N6 [{lg}]: Cai dat: tai en->vi xong -> tai kem M2M100 SAU bo chinh",
              _ci == [("download", "en_vi"), ("download", "m2m100")]
              and a._ms_rows["m2m100"]["status"].cget("text") == T["ms_st_installed"]
              and not a._ms_m2m_chk.winfo_manager(), str(_ci))
        # goi chang fr->en (phuc vu fr->vi qua tieng Anh) cung duoc goi y
        _fo.pairs["m2m100"]["status"] = "missing"
        _fo.calls.clear()
        a._build_offline_models(a._ms_frame)
        a._ms_action("fr_en")
        _pump(a, lambda: ("download", "m2m100") in _fo.calls and not a._ms_dl, 10)
        check(f"N6 [{lg}]: goi fr->en (cho fr->vi) -> hoi ensure_model_for('fr','vi') -> tai kem M2M100",
              ("ensure", "fr", "vi") in _fo.calls and ("download", "m2m100") in _fo.calls, str(_fo.calls))
        # bo tick o Cai dat -> khong tai kem; goi khong co goi y (ja_vi hong -> tai lai) -> khong tai kem
        _fo.pairs["m2m100"]["status"] = "missing"
        _fo.pairs["en_vi"]["status"] = "missing"
        _fo.calls.clear()
        a._build_offline_models(a._ms_frame)
        a.ms_m2m_var.set(False)
        a._ms_action("en_vi")
        _pump(a, lambda: not a._ms_dl and ("download", "en_vi") in _fo.calls, 10)
        _pump(a, lambda: False, 0.3)
        check(f"N6 [{lg}]: Cai dat bo tick -> KHONG tai kem", ("download", "m2m100") not in _fo.calls, str(_fo.calls))
        a.ms_m2m_var.set(True)
        _fo.calls.clear()
        _fo.pairs["ja_en"] = {"src": "ja", "dst": "en", "kind": "opus", "size_bytes": 10 * 1024 * 1024, "status": "missing"}
        _fo.ensure_model_for = lambda s, d: (_fo.calls.append(("ensure", s, d)) or
                                             {"ready": True, "missing": [], "optional": []})
        a._build_offline_models(a._ms_frame)
        a._ms_action("ja_en")
        _pump(a, lambda: not a._ms_dl and ("download", "ja_en") in _fo.calls, 10)
        _pump(a, lambda: False, 0.3)
        check(f"N6 [{lg}]: model_store khong goi y m2m100 -> KHONG tai kem", ("download", "m2m100") not in _fo.calls,
              str(_fo.calls))
        # M2M100 da co -> khong co o 'tai kem'
        del _fo.ensure_model_for
        _fo.pairs["m2m100"]["status"] = "installed"
        a._build_offline_models(a._ms_frame)
        check(f"N6 [{lg}]: M2M100 da co -> khong hien o 'tai kem'", a._ms_m2m_chk is None)
        a.destroy()
    _gui.App._MS_OVERRIDE = None

    # --- realfix D (realpc 1920x1080 @125%): vung '1. Sach can dich' chi cuon khi
    # can; nut 'Nhat ky (N moi)' du le, chu khong cham vien (fr 'Journal (1 nouv.)').
    import fitz as _fitz  # noqa: E402

    _qdir = tempfile.mkdtemp(prefix="sd-queue-")
    _qfiles = []
    for _i in range(12):
        _pp = os.path.join(_qdir, f"sach-{_i:02d}.pdf")
        _dd = _fitz.open()
        _dd.new_page().insert_text((60, 80), f"Book {_i}", fontsize=11)
        _dd.save(_pp)
        _dd.close()
        _qfiles.append(_pp)
    import tkinter.font as _tkf  # noqa: E402

    for _sc in (None, 1.25):
        for lg in ("vi", "en", "fr"):
            a = _mk(lg, scale=_sc)
            a.geometry("1366x700+0+0")
            _pump(a, lambda: False, 0.5)
            _sb0 = a.queue_scroll.winfo_ismapped()
            a.add_paths(_qfiles[:1])
            _pump(a, lambda: False, 0.9)  # qua 2 vong _watch (400 ms)
            _sb1 = a.queue_scroll.winfo_ismapped()
            _cv = a.queue_canvas
            _fits = a.queue_inner.winfo_reqheight() <= int(float(_cv.cget("height")))
            check(f"Hang doi x{_sc or 1} [{lg}]: 0 file / 1 file -> KHONG thanh cuon, noi dung vua khung",
                  not _sb0 and not _sb1 and _fits,
                  f"sb0={_sb0} sb1={_sb1} req={a.queue_inner.winfo_reqheight()} h={_cv.cget('height')}")
            a.add_paths(_qfiles)
            _pump(a, lambda: False, 0.9)
            _sb12 = a.queue_scroll.winfo_ismapped()
            check(f"Hang doi x{_sc or 1} [{lg}]: 12 file -> co thanh cuon (khung khong phinh vo han)",
                  _sb12 and int(float(_cv.cget("height"))) <= a._queue_cap(), f"sb={_sb12} h={_cv.cget('height')}")
            a.files = a.files[:1]
            a._refresh_file_list()
            _pump(a, lambda: False, 0.9)
            check(f"Hang doi x{_sc or 1} [{lg}]: bot con 1 file -> thanh cuon tu an lai",
                  not a.queue_scroll.winfo_ismapped(), str(a.queue_scroll.winfo_ismapped()))
            for _n in (1, 23, 999):
                a._log_unseen = _n - 1
                a.log("x")
            _pump(a, lambda: False, 0.2)
            _b = a._btn_log
            _f = _tkf.Font(font=a._style.lookup("TButton", "font") or "TkDefaultFont")
            _side = (_b.winfo_width() - _f.measure(_b.cget("text"))) / 2.0
            _lbl99 = STRINGS[lg]["btn_log_new"].format(n="99+")
            check(f"Nut nhat ky x{_sc or 1} [{lg}]: '{_lbl99}' (999 -> 99+) "
                  f"le moi ben >= 6 px (khong cham vien)", _side >= 6, f"{_side:.1f}px w={_b.winfo_width()}")
            a.destroy()
    _SCALE["v"] = None

    # --- coordinator 23:01: gio hien thi = gio CUA MAY (khong bao gio UTC)
    import calendar as _cal
    _ep = _cal.timegm((2026, 11, 24, 16, 22, 0, 0, 0, 0))  # 16:22 UTC = 23:22 o Viet Nam
    # realpc: time.tzset() KHONG co tren Windows (truoc day file vo o day ->
    # phan sau khong chay tren may that). Cach chay duoc tren CA 2 he: moi mui
    # gio chay 1 TIEN TRINH CON voi bien TZ dat tu luc khoi dong, dang POSIX
    # "ICT-7"/"UTC0"/"CET-1" - glibc va CRT cua Windows (localtime/astimezone)
    # deu doc dang nay -> cung 6 kiem tra, cung tong so tren Linux va Windows.
    import datetime as _dtm
    import subprocess as _sp
    _tz_code = (
        "import json, sys; sys.path.insert(0, sys.argv[1]);"
        "from app.gui import _fmt_local_hhmm as f;"
        f"print(json.dumps([f({_ep!r}), f('2026-11-24T16:22:00Z')]))"
    )
    _root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    for _tz, _want in (("ICT-7", "23:22"), ("UTC0", "16:22"), ("CET-1", "17:22")):
        _env = dict(os.environ, TZ=_tz)
        _p = None
        try:
            _p = _sp.run([sys.executable, "-c", _tz_code, _root], env=dict(_env, PYTHONIOENCODING="utf-8"),
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            _res = json.loads(_p.stdout.strip().splitlines()[-1])
        except Exception as _e:  # noqa: BLE001
            _res = [None, None]
            print("   tien trinh con TZ loi:", repr(_e), (_p.stderr[-500:] if _p is not None else ""))
        check(f"TZ={_tz}: _fmt_local_hhmm(epoch 16:22 UTC) = {_want} (gio may, tien trinh con)",
              _res[0] == _want, str(_res[0]))
        check(f"TZ={_tz}: chuoi ISO co mui gio UTC -> {_want}", _res[1] == _want, str(_res[1]))
    # Thanh trang thai trong GUI: Linux -> doi TZ that (+7) bang tzset; Windows
    # (khong co tzset) -> so voi gio CUA MAY tinh doc lap bang time.localtime
    # (khong dung code app) - van bat loi 'hien gio UTC' khi may khong o UTC.
    _old_tz = os.environ.get("TZ")
    _has_tzset = hasattr(time, "tzset")
    try:
        if _has_tzset:
            os.environ["TZ"] = "ICT-7"
            time.tzset()
        _at = _mk("vi", settings={"ui_lang": "vi"})
        _fut = time.time() + 1800
        _at._show_offline_decision("blocked", _fut)
        if _has_tzset:
            _loc = _dtm.datetime.fromtimestamp(_fut, _dtm.timezone(_dtm.timedelta(hours=7))).strftime("%H:%M")
            _lbl = "TZ=ICT-7: thanh trang thai hien HH:MM = gio Viet Nam (UTC+7)"
        else:
            _loc = time.strftime("%H:%M", time.localtime(_fut))
            _lbl = (f"TZ may (UTC{time.strftime('%z', time.localtime(_fut))}): thanh trang thai hien HH:MM = "
                    "gio may (time.localtime)")
        check(_lbl, _at.status_var.get().endswith("lúc " + _loc), _at.status_var.get() + " / can " + _loc)
        _at._on_online_back()
        _at.destroy()
    finally:
        if _has_tzset:
            if _old_tz is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = _old_tz
            time.tzset()

    # --- E2/E6: 5 dinh dang 'Xuat them' gom vao 1 nut menu (khong them 1 hang)
    _em = _app.export_menu
    # SAVE (v1.6.7): muc 0 = "Luu ban sao o cho khac…", muc 1 = vach ngan, roi 5 dinh dang.
    _types = [_em.type(i) for i in range(_em.index("end") + 1)]
    _labels = [_em.entrycget(i, "label") for i in range(len(_types)) if _types[i] == "command"]
    check("GUI: menu 'Xuat them' = Luu ban sao + vach ngan + du 5 dinh dang (PDF bo cuc, PDF song ngu, DOCX, EPUB, TXT)",
          _types[:2] == ["command", "separator"]
          and _labels == [_app.t("btn_save_copy"), _app.t("btn_pdf_layout"), _app.t("btn_pdf_dual"),
                          "DOCX", _app.t("btn_epub"), "TXT"],
          str(_types) + " " + str(_labels))
    check("GUI: nut 'Xuat them' cung hang Mo file/Mo thu muc/Bao cao",
          _app.btn_export_more.master is _app.btn_open_result.master)
    with mock.patch.object(_app, "_export") as _mx, mock.patch.object(_app, "_export_layout") as _ml:
        for i in range(2, 7):  # bo qua Luu ban sao (0) + vach ngan (1)
            _em.invoke(i)
    check("GUI: 5 muc menu goi dung ham xuat",
          _ml.call_count == 1 and [c[0][0] for c in _mx.call_args_list] == ["pdf", "docx", "epub", "txt"],
          str(_mx.call_args_list))

    # --- E7: hop Bao cao chat luong - tom tat truoc, chi tiet GAP LAI
    # chi chu RIENG tieng Viet - a/e/o mu (â ê ô) co trong tieng Phap
    # (fenêtre, contrôle) nen khong tinh (truoc: bao sai o fr).
    _VI_RE = re.compile(r"[ăđơưãõĩũạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
    from app.warn_i18n import TEMPLATES as _WT  # noqa: E402
    from app.warn_i18n import wmsg as _wmsg

    def _fill(tpl):
        return {k: (7 if k in ("n", "c", "a", "b", "s", "w", "e") else "X")
                for k in re.findall(r"\{(\w+)\}", tpl)}

    _all_w = []
    for _k, _tr in _WT.items():
        try:
            _all_w.append(_wmsg(_k, **{f: "x7" for f in re.findall(r"\{(\w+)\}", _tr["vi"])}))
        except Exception:
            pass
    for _k in STRINGS["vi"]:
        if _k.startswith("warn_"):
            try:
                _all_w.append(STRINGS["vi"][_k].format(**{f: "x7" for f in re.findall(r"\{(\w+)\}", STRINGS["vi"][_k])}))
            except Exception:
                pass
    _pages_r = [
        {"page_no": 0, "ocr_conf": 55, "orig": "Heart failure is common.", "trans": "",
         "translate_error": True, "warnings": _all_w},
        {"page_no": 1, "ocr_conf": 93, "orig": "Blood pressure.", "trans": "Huyết áp.", "warnings": []},
    ]
    check(f"bao cao: mau du {len(_all_w)} canh bao that (warn_i18n + warn_* i18n)", len(_all_w) >= 40,
          str(len(_all_w)))
    for lg in ("vi", "en", "fr"):
        a = _app if lg == "vi" else _mk(lg)
        a.pages = [dict(p) for p in _pages_r]
        a._show_report(silent=False)
        _pump(a, lambda: False, 0.2)
        dlg = a._report_dialog
        body = a._report_body.get("1.0", "end")
        full = a._report_text_full
        summ, det = a._split_report(full)
        check(f"bao cao [{lg}]: nut Bao cao mo HOP (khong chi ghi log)", dlg is not None and dlg.winfo_exists())
        check(f"bao cao [{lg}]: mo ra chi thay TOM TAT, chi tiet gap lai",
              det and det.split("\n")[1].strip() not in body and a._report_toggle_btn is not None
              and not a._report_details_shown, body[-120:])
        # OCRV E7 (2026-11-26): dong dau = KET LUAN (du/chua du + so doan chua dich),
        # dong 2 = so canh bao chinh; do bao phu in dam ngay sau (tests/test_e7_report.py).
        _cov = Q.REPORT_TEXT[lg]["coverage"].split("{")[0]
        _ci = a._report_body.search(_cov, "1.0", "end")
        check(f"bao cao [{lg}]: dong dau la KET LUAN, do bao phu (in dam) ngay sau",
              body.split("\n")[0] == a._report_verdict[0] and _ci
              and int(_ci.split(".")[0]) <= 6 and "key" in a._report_body.tag_names(_ci), body[:120])
        a._report_toggle_btn.invoke()
        body2 = a._report_body.get("1.0", "end")
        check(f"bao cao [{lg}]: bam '▸' -> hien chi tiet", det.split("\n")[1].strip() in body2
              and a._report_toggle_btn.cget("text") == a.t("report_details_hide"))
        a._report_toggle_btn.invoke()
        check(f"bao cao [{lg}]: bam lai -> gap chi tiet", a._report_body.get("1.0", "end") == body)
        if lg != "vi":
            # Ngoai le DUY NHAT: ten 3 dau tieng Viet "hỏi/sắc/ngã" trong canh bao
            # OCR mo (ten rieng cua dau - user en/fr can biet dau nao bi nham).
            _full_chk = full.replace("hỏi/sắc/ngã", "")
            bad = sorted({m.group(0) for m in _VI_RE.finditer(_full_chk)})
            check(f"bao cao [{lg}]: TOAN BO bao cao (ca chi tiet {len(_all_w)} canh bao) khong co chu Viet",
                  not bad, "".join(bad) + " :: " + "; ".join(
                      ln for ln in _full_chk.split("\n") if _VI_RE.search(ln))[:300])
            # Hop Chi tiet loi: ca 32 ma loi co tom tat + loi khuyen en/fr, khong chu Viet
            from app import error_codes as _EC  # noqa: E402

            _badc = []
            for _code in _EC.ERROR_CODES:
                _s, _adv = a._error_info(_code)
                if not _s or not _adv or _VI_RE.search(_s) or _VI_RE.search(_adv):
                    _badc.append(_code)
            check(f"hop Chi tiet loi [{lg}]: 32 ma loi co tom tat + cach sua bang {lg}", not _badc, str(_badc))
        dlg.destroy()
        if a is not _app:
            a.destroy()
    _s, _adv = _app._error_info("E-OUT-02")
    check("hop Chi tiet loi [vi]: E-OUT-02 chi dung cho moi (Cai dat › Nang cao)",
          "Nâng cao" in _adv, _adv)

    # --- Mo file da dich
    _out = os.path.join(TMPHOME, "book-vi.pdf")
    open(_out, "wb").write(b"%PDF-1.4")
    _src = os.path.join(TMPHOME, "book.pdf")
    open(_src, "wb").write(b"%PDF-1.4")
    _app.files = [_src]
    _app._output_paths[_src] = _out
    with mock.patch.object(_gui, "open_path") as _op:
        r = _app._open_result_file()
    check("GUI: 'Mo file da dich' mo dung file dich", r and _op.call_args[0][0] == _out)
    _app._output_paths.clear()
    _app.files = []
    with mock.patch.object(_gui.messagebox, "showinfo") as _mi:
        r = _app._open_result_file()
    check("GUI: chua co file dich -> bao ro", r is False and _mi.call_count == 1)

    # --- thoi gian con lai
    _app._eta_state = None
    _app._eta_text(0, 10)
    _app._eta_state = (time.monotonic() - 120, 0, 10)
    _e = _app._eta_text(4, 10)
    check("GUI: uoc luong con lai (4/10 trang sau 2 phut -> ~3 phut)",
          _e == _app.t("eta_left", t=_app.t("eta_min", m=3)), _e)
    check("GUI: moi bat dau -> chua uoc luong", _app._eta_text(0, 10) == "")

    # --- kep kich thuoc theo man hinh
    with mock.patch.object(_gui.App, "winfo_screenheight", return_value=768), \
         mock.patch.object(_gui.App, "winfo_screenwidth", return_value=1366):
        _small = _mk("vi")
        _small.update_idletasks()
        _h = _small.winfo_height()
        _small.destroy()
    check("GUI: man 1366x768 -> cua so ban dau + tieu de 29 + menu 25 vua vung lam viec 728",
          _h + 29 + 25 <= 728, str(_h))
    _app.destroy()

    # --- 1366x768 (client ~1366x700), 100% va 125%: khong cat chu
    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    def _clip_report(a, root):
        bad = []
        right = a.winfo_rootx() + a.winfo_width()
        for w in _walk(root):
            try:
                if not w.winfo_ismapped():
                    continue
                cls = w.winfo_class()
            except tk.TclError:
                continue
            if cls not in ("TButton", "TLabel", "TCheckbutton", "TCombobox", "TEntry",
                           "TLabelframe", "Button", "Label"):
                continue
            x2 = w.winfo_rootx() + w.winfo_width()
            if x2 > right + 1:
                bad.append(f"{cls}:{_txt(w)} vuot mep phai ({x2}>{right})")
            if cls in ("TButton", "TLabel", "TCheckbutton", "Label") and \
                    w.winfo_reqwidth() > w.winfo_width() + 2:
                bad.append(f"{cls}:{_txt(w)} bi cat chu (req={w.winfo_reqwidth()} w={w.winfo_width()})")
            if cls == "TCombobox" and str(w.cget("state")) != "disabled":
                cur = w.get()
                if cur and len(cur) > int(w.cget("width")) + 1 and w in _combos_strict(a):
                    bad.append(f"combo {cur!r} rong {w.cget('width')}")
        return bad

    def _txt(w):
        try:
            return repr(str(w.cget("text"))[:30])
        except tk.TclError:
            return str(w)

    def _combos_strict(a):
        return (a.google_mode_combo,)

    for scale in (1.0, 1.25):
        for lg in ("vi", "en", "fr"):
            a = _mk(lg, scale=scale)
            a.geometry("1366x600+0+0")
            _pump(a, lambda: False, 0.2)
            # Client that tren Windows phong to: 728 - tieu de (23/29) - menu
            # (X11 menu cao hon Windows -> do khat hon).
            # R2: tren Windows rooty DA gom vien + thanh tieu de (truoc day tru
            # them tieu de lan 2); Xvfb khong co khung -> tru tieu de.
            if sys.platform.startswith("win"):
                _ch = 728 - a.winfo_rooty() - max(0, a.winfo_rootx() - a.winfo_x())
            else:
                _ch = 728 - (23 if scale < 1.1 else 29) - a.winfo_rooty()
            a.geometry(f"1366x{_ch}+0+0")
            a.nb.select(0)
            _pump(a, lambda: False, 0.3)
            tag = f"[{lg} x{scale:g}]"
            bad = _clip_report(a, a.tab_translate)
            # TRIAGE2: ghi kich thuoc cua so/man hinh THAT (runner Windows 1024x768 ep cua so
            # hep hon 1366 -> loi gia; chi la thong tin, KHONG noi long dieu kien).
            _geo = f" [cua so {a.winfo_width()}x{a.winfo_height()}, man hinh {a.winfo_screenwidth()}x{a.winfo_screenheight()}]"
            check(f"1366x768 {tag}: tab Dich khong cat chu / khong tran mep", not bad, "; ".join(bad[:4]) + _geo)
            cv = a._scroll_canvas
            vis_bottom = cv.winfo_rooty() + cv.winfo_height()
            g_bottom = a.btn_open_google.winfo_rooty() + a.btn_open_google.winfo_height()
            s_bottom = a.btn_start.winfo_rooty() + a.btn_start.winfo_height()
            check(f"1366x768 {tag}: nut Dich + hang Google thay ngay, khong can cuon",
                  s_bottom <= vis_bottom and g_bottom <= vis_bottom,
                  f"start={s_bottom} google={g_bottom} view={vis_bottom}")
            # R2: luat nguoi dung "khong gi bi cat o 1366x768/125%": ca hang Ket
            # qua (Mo file / Mo thu muc) cung thay ngay; bat song ngu (them 1
            # hang kieu song ngu) van vua; bien du >= 0.
            def _bot(w):
                return w.winfo_rooty() + w.winfo_height()
            e_bottom = max(_bot(a.btn_open_result), _bot(a.btn_open_outdir))
            check(f"1366x768 {tag}: hang Ket qua (Mo file / Mo thu muc) thay ngay, khong can cuon",
                  e_bottom <= vis_bottom, f"export={e_bottom} view={vis_bottom} du={vis_bottom - e_bottom}")
            a.bilingual_var.set(True)
            _pump(a, lambda: False, 0.3)
            e2 = max(_bot(a.btn_open_result), _bot(a.btn_open_outdir))
            check(f"1366x768 {tag}: bat song ngu (them hang kieu) -> hang Ket qua van thay ngay",
                  e2 <= vis_bottom, f"export={e2} view={vis_bottom}")
            a.bilingual_var.set(False)
            _pump(a, lambda: False, 0.2)
            # final2: nhat ky = nut "Nhat ky" o thanh day (o 2 dong cu cat chu).
            lg_bottom = a._btn_log.winfo_rooty() + a._btn_log.winfo_height()
            check(f"1366x768 {tag}: thanh trang thai + nut Nhat ky con trong cua so",
                  a._btn_log.winfo_ismapped() and a._status_label.winfo_ismapped()
                  and lg_bottom <= a.winfo_rooty() + a.winfo_height() + 1,
                  f"log_bottom={lg_bottom} win_bottom={a.winfo_rooty() + a.winfo_height()}")
            a.nb.select(5)
            _pump(a, lambda: False, 0.3)
            bad = _clip_report(a, a.tab_settings)
            check(f"1366x768 {tag}: Cai dat khong cat chu / khong tran mep", not bad, "; ".join(bad[:4]))
            sb = a.btn_save_settings
            check(f"1366x768 {tag}: nut Luu cai dat luon thay (co dinh day tab)",
                  sb.winfo_ismapped()
                  and sb.winfo_rooty() + sb.winfo_height() <= a.winfo_rooty() + a.winfo_height(),
                  f"save_bottom={sb.winfo_rooty() + sb.winfo_height()}")
            a._settings_canvas.yview_moveto(1.0)
            _pump(a, lambda: False, 0.2)
            gt = a.gloss_tree
            check(f"1366x768 {tag}: cuon Cai dat toi tan tu dien thuat ngu",
                  gt.winfo_rooty() + gt.winfo_height()
                  <= a._settings_canvas.winfo_rooty() + a._settings_canvas.winfo_height())
            a.destroy()

# ------------------------------------------------------------ 5. final2: nut Tam dung/Tiep tuc, Google luon bat, mat ket noi
print("== 5. final2: Tam dung / Tiep tuc / Google mo lai giua dot / mat ket noi Google ==")
if _has_gui:
    _BTN = {"vi": ("⏸ Tạm dừng", "▶ Tiếp tục dịch"), "en": ("⏸ Pause", "▶ Resume translation"),
            "fr": ("⏸ Pause", "▶ Reprendre la traduction")}
    for lg in ("vi", "en", "fr"):
        a = _mk(lg)
        a.nb.select(0)
        a.update_idletasks()
        check(f"final2 [{lg}]: nut Tam dung + Tiep tuc canh nut Dung",
              a.btn_pause.cget("text") == _BTN[lg][0] and a.btn_resume.cget("text") == _BTN[lg][1]
              and a.btn_pause.master is a.btn_stop.master and a.btn_resume.master is a.btn_stop.master,
              f"{a.btn_pause.cget('text')} | {a.btn_resume.cget('text')}")
        check(f"final2 [{lg}]: khong co dot -> Tam dung/Tiep tuc/Dung xam, Google bat",
              [str(b.cget("state")) for b in (a.btn_pause, a.btn_resume, a.btn_stop, a.btn_open_google)]
              == ["disabled", "disabled", "disabled", "normal"])
        # mat ket noi Google: chuoi translator (tieng Viet) -> hien theo ngon ngu giao dien
        from app.warn_i18n import TEMPLATES as _WT  # noqa: E402
        from app.warn_i18n import wmsg as _wmsg

        a.job_queue.put(("provider_notice", ("google", _wmsg("google_outage_wait", s=8, n=2), None)))
        a._poll_queue()
        a.update_idletasks()
        _lbt = str(a._status_label.cget("text"))
        _want = _WT["google_outage_wait"][lg].format(s=8, n=2).split(";")[0]
        check(f"final2 [{lg}]: mat ket noi Google -> thanh trang thai 1 dong, dung ngon ngu",
              _lbt.startswith("⚠ ") and _lbt[2:].startswith(_want[:30])
              and a._status_label.winfo_reqheight() < 2 * 24, _lbt)
        _log = a.log_text.get("1.0", "end")
        check(f"final2 [{lg}]: ban DAY DU (khong cat) vao nhat ky",
              _WT["google_outage_wait"][lg].format(s=8, n=2) in _log)
        a.job_queue.put(("provider_notice", ("google", _wmsg("google_outage_recovered"), None)))
        a._poll_queue()
        check(f"final2 [{lg}]: Google ket noi lai -> bo dong canh bao, bao 'da ket noi lai'",
              a._provider_notice is None and a.status_var.get() == _WT["google_outage_recovered"][lg]
              and str(a._status_label.cget("textvariable")) == str(a.status_var), a.status_var.get())
        if lg != "vi":
            a.destroy()
            continue
        # --- dang dich: user lo tay dong cua so Google -> bam nut -> backend mo lai 1 lan, dot khong bi dung
        _ev = threading.Event()
        a.files = [os.path.abspath(__file__)]
        a.job_thread = threading.Thread(target=_ev.wait, daemon=True)
        a.job_thread.start()
        a._refresh_start_button()
        check("final2: dang dich -> Bat dau xam, Tam dung + Dung bat, Google bat",
              [str(b.cget("state")) for b in (a.btn_start, a.btn_pause, a.btn_resume, a.btn_stop, a.btn_open_google)]
              == ["disabled", "normal", "disabled", "normal", "normal"])
        tr = a.translator
        tr._browser_worker = None  # cua so da bi dong
        check("final2: backend bao cua so 'closed'", tr.google_window_status() == "closed")
        _opens = {"n": 0, "threads": set()}

        class _W:
            def is_open(self):
                return True

            def show(self):
                pass

        def _fake_open(_tr=tr):
            _opens["n"] += 1
            _opens["threads"].add(threading.current_thread().name)
            time.sleep(0.3)
            _tr._browser_worker = _W()
            return True, "Microsoft Edge"

        tr.open_google_window = _fake_open
        _calls = []
        _orig_reopen = tr.reopen_google_window
        tr.reopen_google_window = lambda on_done=None: (_calls.append(1), _orig_reopen(on_done=on_done))[1]
        t0 = time.time()
        a.btn_open_google.invoke()
        a.btn_open_google.invoke()
        a.btn_open_google.invoke()
        _dt = time.time() - t0
        _pump(a, lambda: not a._g_busy, 5)
        check("final2: bam nut Google 3 lan giua dot -> diem vao reopen_google_window duoc dung",
              len(_calls) >= 1, str(len(_calls)))
        check("final2: ... backend mo cua so DUNG 1 lan, o luong nen 'google-window-reopen'",
              _opens["n"] == 1 and _opens["threads"] == {"google-window-reopen"}, str(_opens))
        check("final2: ... giao dien khong treo (<0.3 s cho 3 lan bam)", _dt < 0.3, f"{_dt:.2f}s")
        check("final2: ... dot dich KHONG bi gian doan (luong song, khong Dung/Tam dung)",
              a.job_thread.is_alive() and not a.job_stop.is_set() and not a._user_pause.is_set())
        check("final2: ... trang thai Google = dang mo + ket qua luu o last_reopen_result",
              a.google_status_label.cget("text") == a.t("g_status_open")
              and tr.last_reopen_result == (True, "Microsoft Edge"), a.google_status_label.cget("text"))
        # backend tu mo lai cua so giua dot -> bao 1 lan
        tr.browser_reopened_notice = "Đã mở lại cửa sổ Google Dịch để dịch tiếp"
        a._check_mid_job_verification()
        _s1 = a.status_var.get()
        a.set_status("x")
        a._check_mid_job_verification()
        check("final2: backend tu mo lai cua so -> bao 'Đã mở lại cửa sổ Google Dịch để dịch tiếp' DUNG 1 lan",
              _s1 == "Đã mở lại cửa sổ Google Dịch để dịch tiếp" and a.status_var.get() == "x"
              and a.log_text.get("1.0", "end").count("Đã mở lại cửa sổ Google Dịch") == 1, _s1)
        # Tam dung / Tiep tuc (luong gia, chi trang thai nut + nhan)
        a.btn_pause.invoke()
        check("final2: bam Tam dung -> Tiep tuc bat, Tam dung xam, Dung van bat, Bat dau xam",
              [str(b.cget("state")) for b in (a.btn_start, a.btn_pause, a.btn_resume, a.btn_stop)]
              == ["disabled", "disabled", "normal", "normal"])
        check("final2: tam dung -> 'Đã tạm dừng — trang X/Y'", a.status_var.get().startswith("Đã tạm dừng — trang"),
              a.status_var.get())
        check("final2: tam dung -> bo 'con khoang N phut'", "còn khoảng" not in a.batch_label.cget("text"),
              a.batch_label.cget("text"))
        a.btn_resume.invoke()
        check("final2: bam Tiep tuc -> ve dang chay", [str(b.cget("state")) for b in (a.btn_pause, a.btn_resume)]
              == ["normal", "disabled"] and not a._user_pause.is_set())
        _ev.set()
        a.job_thread.join(2)
        a.job_thread = None
        a._clear_resume_state()
        a._refresh_start_button()
        check("final2: het dot -> Bat dau bat lai, Tam dung/Tiep tuc/Dung xam",
              [str(b.cget("state")) for b in (a.btn_start, a.btn_pause, a.btn_resume, a.btn_stop)]
              == ["normal", "disabled", "disabled", "disabled"])
        # o nhat ky: khong con o chu cat 2 dau tren cua so chinh; cua so Nhat ky xuong dong theo tu
        check("final2: cua so chinh khong hien o nhat ky 2 dong (chu cat ngang)",
              not a.log_text.winfo_ismapped() and a._btn_log.winfo_ismapped())
        _w = a._open_log_window()
        a.update_idletasks()
        check("final2: cua so Nhat ky: wrap=word (khong cat chu ngang)", str(a._log_win_text.cget("wrap")) == "word")
        _w.destroy()
        a._log_win = None
        a._log_win_text = None
        a.destroy()

# ------------------------------------------------------------ 4. do hinh hoc MOI man hinh
print("== 4. scripts/ui_audit.py: 14 man/ngon ngu x vi/en/fr x 100%/125% ==")
if _has_gui:
    import subprocess  # noqa: E402

    _audit = os.path.join(os.path.dirname(__file__), "..", "scripts", "ui_audit.py")
    _aout = os.environ.get("SACHDICH_UI_AUDIT_OUT") or tempfile.mkdtemp(prefix="sd-ui-audit-")
    for _sc in ("1", "1.25"):
        # R2 (realpc2): doc dau ra tien trinh con bang UTF-8 (truoc day text=True
        # -> bang ma cp1252 cua Windows -> UnicodeDecodeError trong luong doc).
        _r = subprocess.run([sys.executable, _audit, _aout, _sc], capture_output=True, text=True,
                            encoding="utf-8", errors="replace",
                            env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=900)
        try:
            with open(os.path.join(_aout, f"geometry_x{_sc}.json"), encoding="utf-8") as _f:
                _g = json.load(_f)
        except Exception as _e:  # noqa: BLE001
            _g = {"screens": {}, "issues": [f"khong doc duoc ket qua: {_e} {_r.stderr[-300:]}"]}
        # OCRV (2026-11-26): +1 man "07c-settings-ocr-mode" (Cai dat > muc OCR
        # Chuan/Ky nhat + trang thai mo hinh LightOn/Paddle) moi ngon ngu -> 26 x 3 = 78.
        # SAVE (v1.6.7): +4 man Luu & mo (01b the Ket qua, 01c thu muc co dinh / hoi moi lan,
        # 07s Cai dat Luu & mo) -> 30 x 3 = 90.
        # UIC (v1.6.7): +2 man hop "Xuat xong" kieu E7 (12b tom tat, 12c chi tiet) -> 32 x 3 = 96.
        check(f"ui_audit x{_sc}: du 96 man hinh (32 man x 3 ngon ngu, gom hop Xuat xong E7, gom dang dich/tam dung/mat ket noi/mo lai/cho Google/tai bo dich offline/thong bao xac minh thieu bo dich/muc OCR Ky nhat/Luu & mo ket qua)",
              len(_g["screens"]) == 96 and sum("12b-dlg-layout-done" in str(k) for k in _g["screens"]) == 3 and sum("07c-settings-ocr-mode" in str(k) for k in _g["screens"]) == 3
              and sum("01b-main-result" in str(k) for k in _g["screens"]) == 3,
              str(len(_g["screens"])))
        for _lg in ("vi", "en", "fr"):
            _stt = (_g.get("states") or {})
            _bwd = _stt.get(f"bw_dl_{_lg}_x{_sc}") or ["", ""]
            check(f"ui_audit x{_sc} [{_lg}]: thong bao xac minh + thieu bo dich -> nut Tai + giai thich 'van cho Google'",
                  _bwd[0] == STRINGS[_lg]["btn_n3_download"].format(mb="250 MB")
                  and _bwd[1].startswith(STRINGS[_lg]["bw_dl_need"].split("{")[0]), str(_bwd))
            _n3 = _stt.get(f"n3_{_lg}_x{_sc}") or {}
            check(f"ui_audit x{_sc} [{_lg}]: N3 cho Google -> dong hang doi = 'Chờ Google' + trang thai co gio",
                  str(_n3.get("row", "")).endswith(STRINGS[_lg]["status_file_wait_online"])
                  and re.search(r"\d\d:\d\d", str(_n3.get("status", ""))) is not None, str(_n3))
            _ms = _stt.get(f"ms_{_lg}_x{_sc}") or {}
            _T = STRINGS[_lg]
            check(f"ui_audit x{_sc} [{_lg}]: N5 Cai dat > Dich offline (DANH MUC THAT 13 goi, chi gia trang thai) du 4 trang thai (chua tai / dang tai 42% / da tai / hong)",
                  len(_ms) == 13 and {"vinai_en_vi", "vinai_vi_en", "m2m100"} <= set(_ms)
                  and _ms.get("opus_fr_en", [""])[0] == _T["ms_st_missing"]
                  and _ms.get("vinai_en_vi", [""])[0] == _T["ms_st_downloading"].format(pct=42)
                  and _ms.get("argos_vi_en", [""])[0] == _T["ms_st_installed"]
                  and _ms.get("opus_ja_en", [""])[0] == _T["ms_st_broken"], str(_ms))
            check(f"ui_audit x{_sc} [{_lg}]: N6 o 'tai kem bo du phong M2M100' co dung luong that; tai VinAI en->vi xong -> tai kem M2M100",
                  str(_stt.get(f"ms_m2m_chk_{_lg}_x{_sc}", "")).startswith(_T["ms_m2m_opt"].split("{mb}")[0])
                  and "MB" in str(_stt.get(f"ms_m2m_chk_{_lg}_x{_sc}", ""))
                  and _stt.get(f"ms_m2m_auto_{_lg}_x{_sc}") == [["download", "vinai_en_vi"], ["download", "m2m100"]],
                  f"{_stt.get(f'ms_m2m_chk_{_lg}_x{_sc}')} {_stt.get(f'ms_m2m_auto_{_lg}_x{_sc}')}")
            check(f"ui_audit x{_sc} [{_lg}]: N5 khong co mang -> cau de hieu, khong ma loi",
                  str(_stt.get(f"ms_err_{_lg}_x{_sc}", "")).startswith(_T["model_dl_no_network"].split("{name}")[0])
                  and not re.search(r"Errno|urlopen|HTTP \d{3}|E-[A-Z]+-\d+", str(_stt.get(f"ms_err_{_lg}_x{_sc}", ""))),
                  str(_stt.get(f"ms_err_{_lg}_x{_sc}")))
            _rn = _stt.get(f"running_{_lg}_x{_sc}") or {}
            _pz = _stt.get(f"paused_{_lg}_x{_sc}") or {}
            check(f"ui_audit x{_sc} [{_lg}]: dang dich -> Bat dau xam, Tam dung + Dung bat, Google bat",
                  (_rn.get("start"), _rn.get("pause"), _rn.get("resume"), _rn.get("stop"), _rn.get("google"))
                  == ("disabled", "normal", "disabled", "normal", "normal"), str(_rn))
            check(f"ui_audit x{_sc} [{_lg}]: dang dich -> dong hang doi KHONG con 'cho dich'",
                  bool(_rn.get("row")) and not _rn["row"].endswith(STRINGS[_lg]["status_file_pending"]),
                  str(_rn.get("row")))
            check(f"ui_audit x{_sc} [{_lg}]: tam dung -> Tiep tuc bat, Tam dung xam, dong = tam dung",
                  (_pz.get("start"), _pz.get("pause"), _pz.get("resume"), _pz.get("stop")) ==
                  ("disabled", "disabled", "normal", "normal")
                  and str(_pz.get("row", "")).endswith(STRINGS[_lg]["status_file_paused"]), str(_pz))
        check(f"ui_audit x{_sc}: 0 widget tran/cat chu/nut phai cuon moi thay (do winfo, khong nhin mat)",
              not _g["issues"] and _r.returncode == 0, "; ".join(_g["issues"][:5]))

# ------------------------------------------------------------ 6. realfix D2 (tu worker C): tm.db + ten file Windows
print("== 6. realfix D2: dong tm.db khi thoat / luu Cai dat; ten file dau ra an toan Windows ==")
if _has_gui:
    from app import config as _cfg6  # noqa: E402

    a = _mk("vi")
    tm0 = a.translator.tm
    tm0._ensure()
    _db = tm0.db_path
    check("D2-a: luc chay app tm.db dang mo (>= 1 handle cua tien trinh)",
          not tm0.closed and len(_isolate.open_handles(_db)) >= 1, str(_isolate.open_handles(_db)))
    _h_before = len(_isolate.open_handles(_db))
    with mock.patch.object(_gui.messagebox, "showinfo"):
        a._save_settings()
    check("D2-a: Luu Cai dat (dung lai Translator) -> DUNG LAI TM cu, khong mo ket noi thu 2",
          a.translator.tm is tm0 and len(_isolate.open_handles(_db)) == _h_before,
          f"same={a.translator.tm is tm0} handles {_h_before}->{len(_isolate.open_handles(_db))}")
    check("D2-a: Translator moi la chu TM (close_memory se dong)", getattr(a.translator, "_owns_tm", False) is True)
    with mock.patch.object(_gui.messagebox, "showinfo"):
        a._save_settings()
    check("D2-a: Luu Cai dat lan 2 -> van 1 TM, khong ro handle",
          a.translator.tm is tm0 and len(_isolate.open_handles(_db)) == _h_before, str(len(_isolate.open_handles(_db))))
    a.destroy()
    check("D2-a: thoat app -> tm.db DA DONG, 0 handle con mo (Windows khong WinError 32)",
          tm0.closed and not _isolate.open_handles(_db), str(_isolate.open_handles(_db)))
    _mv = _db + ".moved"
    try:
        os.replace(_db, _mv)
        os.replace(_mv, _db)
        _mv_ok = True
    except OSError as e:
        _mv_ok = str(e)
    check("D2-a: sau khi thoat doi ten/di chuyen duoc tm.db", _mv_ok is True, str(_mv_ok))

    # --- P-F1 (worker F): vocab.db cung phai dong khi thoat app
    a = _mk("vi")
    _vdb = a.vocab.db_path
    a.vocab._ensure()
    check("P-F1: luc chay app vocab.db dang mo", not a.vocab.closed and len(_isolate.open_handles(_vdb)) >= 1,
          str(_isolate.open_handles(_vdb)))
    _voc = a.vocab
    a.destroy()
    check("P-F1: thoat app -> vocab.db DA DONG, 0 handle con mo", _voc.closed and not _isolate.open_handles(_vdb),
          str(_isolate.open_handles(_vdb)))
    try:
        os.replace(_vdb, _vdb + ".moved")
        os.replace(_vdb + ".moved", _vdb)
        _mv_ok = True
    except OSError as e:
        _mv_ok = str(e)
    check("P-F1: sau khi thoat doi ten/di chuyen duoc vocab.db", _mv_ok is True, str(_mv_ok))

    # --- (b) ten file tao tu ten sach: ky tu Windows cam  : ? * " < > |
    import shutil  # noqa: E402

    import fitz  # noqa: E402

    _BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
    _wd6 = tempfile.mkdtemp(prefix="d2-names-", dir=os.environ.get("TMPDIR") or None)
    _raw = 'Nội khoa: Tập 1? "Bản 2" <A|B>*'
    _src6 = os.path.join(_wd6, _raw + ".pdf")
    _d6 = fitz.open()
    _d6.new_page().insert_text((72, 72), "Heart failure.", fontsize=11)
    _d6.save(_src6)
    _d6.close()
    _src7 = os.path.join(_wd6, "Sách hai: phần?.pdf")
    shutil.copy(_src6, _src7)
    a = _mk("vi")
    a.files = [_src6]
    a.pages = [{"page_no": 0, "file": os.path.basename(_src6), "source": _src6, "orig": "x", "trans": "y",
                "warnings": [], "low_words": [], "ocr_conf": 90, "reviewed": False}]
    _names = []

    def _ask(**k):
        _names.append(k.get("initialfile"))
        return ""

    with mock.patch.object(_gui.filedialog, "asksaveasfilename", side_effect=_ask):
        for _kind in ("pdf", "docx", "epub", "txt"):
            a._export(_kind)
        a.layout_var.set(True)
        a._export_layout()
    check("D2-b: Xuat PDF/DOCX/EPUB/TXT + PDF giu bo cuc: 5 ten goi y deu hop le tren Windows",
          len(_names) == 5
          and all(n and not _BAD.search(n) and n == n.rstrip(" .") and not _cfg6.win_reserved_name(n) for n in _names),
          str(_names))
    check("D2-b: ten goi y = win_safe_filename(ten sach + hau to), giu nguyen chu tieng Viet",
          _names[:1] == [_cfg6.win_safe_filename(_raw + "-vi.pdf")] and _names[0].startswith("Nội khoa_ Tập 1_"),
          str(_names[:1]))
    a.files = [_src6, _src7]
    _outd = os.path.join(_wd6, "out")
    os.makedirs(_outd)
    _tg = {}
    with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_outd), \
            mock.patch.object(a, "_run_layout_export", side_effect=lambda t, **k: _tg.setdefault("t", t)):
        a._export_layout()
    _tn = [os.path.basename(d) for _s, d in (_tg.get("t") or [])]
    check("D2-b: xuat hang loat vao thu muc -> moi ten file hop le Windows",
          len(_tn) == 2 and all(not _BAD.search(n) for n in _tn)
          and _tn[1] == _cfg6.win_safe_filename("Sách hai: phần?-vi-layout.pdf"), str(_tn))
    _tdir = os.path.join(_wd6, "translated")
    os.makedirs(_tdir)
    _real_out = os.path.join(_tdir, _cfg6.win_safe_filename(_raw + "-vi.pdf"))
    shutil.copy(_src6, _real_out)
    a._output_paths = {}
    check("D2-b: _output_path_for tim DUNG file ten an toan do pdf_translate ghi",
          a._output_path_for(_src6) == _real_out, str(a._output_path_for(_src6)))
    # --- P-F2: "cần kiểm tra ký hiệu" chi la canh bao rieng, khong lam file thanh "chua dich"
    _w1 = a.t("warn_symbol_review", n=2)
    a.pages = [{"source": _src6, "trans": "x", "warnings": [_w1], "needs_review": 2}]
    check("P-F2: file chi co co can kiem tra -> _file_review_only True", a._file_review_only(_src6) is True)
    a.pages = [{"source": _src6, "trans": "x", "warnings": [_w1, "OCR thấp"], "needs_review": 2}]
    check("P-F2: co them canh bao khac -> KHONG duoc coi la xong (False)", a._file_review_only(_src6) is False)
    a.pages = [{"source": _src6, "trans": "x", "warnings": [_w1], "needs_review": 2, "offline": 1}]
    check("P-F2: co doan offline -> False", a._file_review_only(_src6) is False)
    a.pages = [{"source": _src6, "trans": "x", "warnings": []}]
    check("P-F2: khong co co -> False (khong doi hanh vi cu)", a._file_review_only(_src6) is False)
    a.destroy()
    for _lg6 in ("vi", "en", "fr"):
        _S6 = STRINGS[_lg6]
        _txt6 = " ".join(_S6[k].format(n=3, pages="1, 2") for k in (
            "state_symbol_review", "warn_symbol_review", "queue_symbol_review", "batch_symbol_review",
            "log_symbol_review", "report_symbol_review_line"))
        check(f"P-F2 [{_lg6}]: 6 chuoi moi co du, co so 3, ky hieu < ± °, KHONG ma ky thuat",
              _txt6.count("3") >= 6 and "<" in _txt6 and "±" in _txt6
              and not re.search(r"E-[A-Z]+-\d+|HTTP \d{3}|review_|needs_", _txt6), _txt6[:80])

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
