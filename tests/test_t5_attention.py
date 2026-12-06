"""T5 (v1.6.7, user 2026-11-26 22:56): giu may thuc + bao xong + soat chu vang (F3).

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_t5_attention.py
        -> "PASSED n/m". Khong can mang (tripwire socket: moi ket noi that = FAIL).

A  app/attention.py voi Win32 GIA (ghi lai moi lenh): co giu thuc = ES_CONTINUOUS
   | ES_SYSTEM_REQUIRED (KHONG ES_DISPLAY_REQUIRED), chi goi khi doi trang thai,
   tha = ES_CONTINUOUS; loi Win32 -> khong raise, kenh hong duoc ghi nhan; app
   dang o tren cung -> chi tieng; tat kenh -> khong goi.
B  app/review_nav.py: khop nguyen tu, lui ve chuoi con, tu co dau gach/so, khong
   chong lan, F3/Shift+F3 qua trang + vong, danh dau, luu/mo project giu tien do.
C  GUI App THAT + duong dich THAT (chi Google gia + Win32 gia):
   dot 1 file / dot NHIEU file -> giu thuc suot dot, tha khi xong, bao DUNG 1 lan
   (noi dung "xong" + ten ban dich); Tam dung -> tha ngay, Tiep tuc -> giu lai;
   dong app khi dang giu thuc -> tha + go bieu tuong; CAPTCHA giua dot -> bao
   noi dung KHAC (can xac minh), van giu thuc trong luc cho; Dung -> khong bao
   "xong"; dot loi bat ngo (GUARD) -> bao "tam dung vi loi"; tat tung kenh / tat
   giu thuc o Cai dat; Cai dat luu qua khoi dong lai; settings khong doc duoc ->
   khong ghi de; F3 / Shift+F3 / F4 that (event_generate) tren tab Hieu chinh OCR.
I  i18n du vi/en/fr, cung placeholder.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only"}, _f)

from app import attention as AT  # noqa: E402
from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
from app import project as PJ  # noqa: E402
from app import review_nav as RN  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# ---------------------------------------------------------------- Win32 gia
class FakeApi:
    def __init__(self):
        self.calls = []
        self.fg = False
        self.fail = set()

    def _rec(self, *c):
        self.calls.append(c)
        if c[0] in self.fail:
            raise OSError("gia lap loi " + c[0])

    def set_execution_state(self, flags):
        self._rec("exec", flags)
        return AT.ES_CONTINUOUS

    def beep(self, t):
        self._rec("beep", t)
        return True

    def is_foreground(self, hwnd):
        return self.fg

    def flash(self, hwnd):
        self._rec("flash", hwnd)
        return True

    def toast(self, hwnd, title, body, warn, tip):
        self._rec("toast", title, body, warn)
        return True

    def remove_toast(self, hwnd):
        self._rec("untoast")
        return True

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]

    def execs(self):
        return [c[1] for c in self.of("exec")]


HOLD = AT.ES_CONTINUOUS | AT.ES_SYSTEM_REQUIRED

# ====================================================================== A
print("== A: app/attention.py (Win32 gia) ==")
api = FakeApi()
ka = AT.KeepAwake(api)
ka.set(True)
check("A1 giu thuc = ES_CONTINUOUS|ES_SYSTEM_REQUIRED, KHONG ES_DISPLAY_REQUIRED",
      api.execs() == [HOLD] and not (api.execs()[0] & AT.ES_DISPLAY_REQUIRED) and ka.held, api.execs())
ka.set(True)
check("A2 dang giu -> khong goi lai", len(api.execs()) == 1)
ka.set(False)
check("A3 tha = ES_CONTINUOUS (moi co khac xoa)", api.execs()[-1:] == [AT.ES_CONTINUOUS] and not ka.held)
api2 = FakeApi()
api2.fail.add("exec")
ka2 = AT.KeepAwake(api2)
r = ka2.set(True)
check("A4 Win32 loi khi giu -> khong raise, held=False, failed=True", r is False and ka2.failed and not ka2.held)
ka3 = AT.KeepAwake(None)
check("A5 ngoai Windows (api None) -> no-op", ka3.set(True) is False and not ka3.held)
api = FakeApi()
nt = AT.Notifier(api)
res = nt.notify(123, "done", "T", "B")
check("A6 app KHONG o tren cung -> tieng (asterisk) + nhay + thong bao",
      api.of("beep") == [("beep", AT.MB_ICONASTERISK)] and len(api.of("flash")) == 1
      and api.of("toast") == [("toast", "T", "B", False)], api.calls)
api.calls.clear()
nt.notify(123, "captcha", "T2", "B2")
check("A7 can ban (captcha) -> am 'chu y' + thong bao kieu canh bao",
      api.of("beep") == [("beep", AT.MB_ICONEXCLAMATION)] and api.of("toast")[0][3] is True)
api.calls.clear()
api.fg = True
nt.notify(123, "done", "T", "B")
check("A8 app dang o tren cung -> chi tieng (khong nhay, khong thong bao)",
      [c[0] for c in api.calls] == ["beep"], api.calls)
api.fg = False
api.calls.clear()
nt.notify(123, "done", "T", "B", sound=False, flash=False, toast=False)
check("A9 tat ca 3 kenh -> khong goi Win32 nao", api.calls == [])
api.calls.clear()
api.fail = {"toast"}
r = nt.notify(123, "done", "T", "B")
check("A10 thong bao Windows loi -> tieng + nhay van chay, kenh hong ghi nhan",
      r["sound"] and r["flash"] and r["toast"] is False and nt.broken == {"toast"}, r)
api.fail = set()
nt.toast_shown = True
nt.remove_toast(123)
check("A11 go bieu tuong thong bao", api.of("untoast") and not nt.toast_shown)
check("A12 ngoai Windows default_api() = None", AT.default_api() is None if os.name != "nt" else True)

# ====================================================================== B
print("== B: app/review_nav.py ==")
occ = RN.occurrences("There the THE theme the.", ["the"])
check("B1 khop NGUYEN TU, khong phan biet hoa thuong (3 lan, khong to 'There'/'theme')",
      [(s, e) for s, e, _w, _k in occ] == [(6, 9), (10, 13), (20, 23)], occ)
occ = RN.occurrences("Xemexaminati", ["examinati"])
check("B2 khong co lan nguyen tu -> lui ve chuoi con (khong mat chu vang)", len(occ) == 1 and occ[0][0] == 3)
occ = RN.occurrences("Ngày 04-25 và 104-25x", ["04-25"])
check("B3 tu co dau gach/so (04-25) khop dung 1 lan", [(s, e) for s, e, _w, _k in occ] == [(5, 10)], occ)
occ = RN.occurrences("phổi phối phổi", ["phổi", "phổi phối"])
check("B4 tu chong lan -> giu tu dai, khong to 2 lan", [(s, e) for s, e, _w, _k in occ] == [(0, 9), (10, 14)], occ)
pages = [
    {"orig": "alpha beta gamma", "low_words": ["beta"]},
    {"orig": "no yellow here", "low_words": []},
    {"orig": "delta beta epsilon zeta", "low_words": ["delta", "zeta"]},
]
check("B5 dem: con 3 / tong 3", RN.counts(pages) == (3, 3))
h = RN.find_next(pages, 0, -1, 1)
check("B6 F3 tu dau -> trang 1 'beta'", h and h[0] == 0 and h[1][2] == "beta", h)
h = RN.find_next(pages, 0, h[1][0], 1)
check("B7 F3 tiep -> bo trang khong co chu vang -> trang 3 'delta'", h and h[0] == 2 and h[1][2] == "delta", h)
h = RN.find_next(pages, 2, 19, 1)
check("B8 F3 sau chu cuoi -> vong lai dau sach", h and h[0] == 0, h)
h = RN.find_next(pages, 0, 6, -1)
check("B9 Shift+F3 tu chu dau -> vong ve chu cuoi sach (zeta)", h and h[0] == 2 and h[1][2] == "zeta", h)
RN.mark(pages[2], "delta#0")
check("B10 danh dau 1 chu -> con 2/3, F3 bo qua chu da soat",
      RN.counts(pages) == (2, 3) and RN.find_next(pages, 0, 6, 1)[1][2] == "zeta")
RN.mark_page(pages[2])
RN.mark(pages[0], "beta#0")
check("B11 het chu -> con 0, find_next None", RN.counts(pages) == (0, 3) and RN.find_next(pages, 0, -1, 1) is None)
_pj = os.path.join(tempfile.mkdtemp(), "sach.sach")
PJ.save_project(_pj, {"title": "x", "pages": pages})
_ld = PJ.load_project(_pj)
check("B12 luu / mo project giu tien do soat (low_done)", RN.counts(_ld["pages"]) == (0, 3)
      and _ld["pages"][2]["low_done"] == ["delta#0", "zeta#0"], _ld["pages"][2].get("low_done"))
check("B13 low_done hong (khong phai list) -> coi nhu chua soat, khong loi",
      RN.counts([{"orig": "a b", "low_words": ["a"], "low_done": "x"}]) == (1, 1))

# ====================================================================== C
print("== C: GUI that ==")
NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.calls = 0
        self.hold_mark = None
        self.hit = threading.Event()
        self.release = threading.Event()

    def google(self, text, src, dst, *a, **k):
        with self.lock:
            self.calls += 1
        if self.hold_mark and self.hold_mark in text and not self.hit.is_set():
            self.hit.set()
            self.release.wait(60)
        return "GG: " + text


from app import save_open as _SO  # noqa: E402

_SO_OPEN_FOLDER = _SO.open_folder
WW = {"w": World()}
OPENS, DIALOGS = [], []
_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].google(*a, **k)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(G, "open_path", lambda p: OPENS.append(p) or True),
    # Windows: mo thu muc = "explorer /select, <file>" (Popen, khong qua open_path) -> ghi lai
    # thu muc do, KHONG chay explorer that tren may test (truoc day C2a do tren CI Windows).
    patch.object(_SO, "open_folder", lambda p, _popen=None, _default=None: _SO_OPEN_FOLDER(
        p, _popen=_popen or (lambda a, **k: OPENS.append(os.path.dirname(a[-1]))), _default=_default)),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: DIALOGS.append(("info", a))),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: DIALOGS.append(("warn", a))),
    patch.object(G.messagebox, "showerror", lambda *a, **k: DIALOGS.append(("error", a))),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: DIALOGS.append(("ask", a)) and False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _net_trip),
    patch.object(socket, "create_connection", _net_trip),
    patch.object(socket, "getaddrinfo", _net_trip),
]
for _p in _PATCHES:
    _p.start()


def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


G.pdf_page_text = _blocks_text
WORK = tempfile.mkdtemp(prefix="t5 ")
VN = os.path.join(WORK, "Sách y khoa")


def make_pdf(name, tag, pages=2):
    os.makedirs(VN, exist_ok=True)
    path = os.path.join(VN, name)
    doc = fitz.open()
    for pg in range(pages):
        page = doc.new_page(width=595, height=842)
        for k in range(2):
            page.insert_textbox(fitz.Rect(72, 90 + k * 120, 520, 130 + k * 120),
                                f"{tag} p{pg}k{k} the patient has a mild fever today.", fontsize=11, fontname="helv")
    doc.save(path)
    doc.close()
    return path


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def all_done(app):
    return (not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()
            and getattr(app, "_layout_thread", None) is None and app._auto_export_pending is None)


def mk_app(**kw):
    api = FakeApi()
    G.App._ATTN_API = api
    a = G.App()
    a.update()
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi",
                       "save_location": "beside_source", "open_after": "file", "open_with": ""})
    a.settings.update(kw)
    config.apply_translate_mode(a.settings, "online_only")
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._ms_missing_for_job = lambda: []
    a.files = []
    return a, api


def start(app, paths):
    WW["w"] = World()
    OPENS.clear()
    DIALOGS.clear()
    app.files = []
    app.add_paths(paths)
    app._start_job()


def close(app):
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass


def held_now(api):
    ex = api.execs()
    return bool(ex) and ex[-1] == HOLD


# --- C1: dot 1 file
pdf1 = make_pdf("Nội khoa.pdf", "C1")
app, api = mk_app()
start(app, [pdf1])
_seen_hold = pump(app, lambda: held_now(api), 20)
ok = pump(app, lambda: all_done(app), 120)
pump(app, lambda: False, 0.6)
check("C1a dot that chay xong (ban dich tu luu + tu mo)", ok and len(OPENS) == 1, OPENS)
check("C1b trong luc dich: may duoc giu thuc (ES_CONTINUOUS|ES_SYSTEM_REQUIRED)", _seen_hold, api.execs())
check("C1c dot xong -> tha (ES_CONTINUOUS), khong con giu", api.execs()[-1:] == [AT.ES_CONTINUOUS]
      and not app._attn()["awake"].held, api.execs())
_last = app._attn()["last"]
check("C1d bao xong DUNG 1 lan: 1 tieng + 1 nhay + 1 thong bao",
      len(api.of("beep")) == 1 and len(api.of("flash")) == 1 and len(api.of("toast")) == 1, api.calls)
check("C1e noi dung 'Da dich xong' + ten ban dich -vi.pdf",
      _last and _last[0] == "done" and _last[1] == app.t("notify_title_done")
      and "Nội khoa-vi.pdf" in _last[2], _last)
check("C1f khong co ES_DISPLAY_REQUIRED o bat ky lan nao",
      all(not (f & AT.ES_DISPLAY_REQUIRED) for f in api.execs()))
pump(app, lambda: False, 0.5)
check("C1g khong bao lan 2 sau khi xong (poll tiep)", len(api.of("toast")) == 1)

# --- C2: dot NHIEU file -> bao 1 lan
pdf2 = make_pdf("Ngoại khoa.pdf", "C2a")
pdf3 = make_pdf("Sản khoa.pdf", "C2b")
api.calls.clear()
app._attn()["notify"].toast_shown = False
start(app, [pdf2, pdf3])
ok = pump(app, lambda: all_done(app), 160)
pump(app, lambda: False, 0.6)
_last = app._attn()["last"]
check("C2a dot 2 file xong", ok and len(OPENS) >= 1, OPENS)
check("C2b dot nhieu file -> bao DUNG 1 lan (1 tieng, 1 thong bao)",
      len(api.of("beep")) == 1 and len(api.of("toast")) == 1, api.calls)
check("C2c noi dung: 2 file / 2 ban dich", _last and _last[0] == "done"
      and _last[2].startswith(app.t("notify_body_done", n=2)), _last)
check("C2d giu thuc 1 lan cho ca dot (khong bat/tat theo tung file)",
      api.execs().count(HOLD) == 1 and api.execs()[-1:] == [AT.ES_CONTINUOUS], api.execs())

# --- C3: Tam dung tha / Tiep tuc giu lai
pdf4 = make_pdf("Nhi khoa.pdf", "C3", pages=3)
api.calls.clear()
start(app, [pdf4])
WW["w"].hold_mark = "C3 p1k0"
pump(app, lambda: WW["w"].hit.is_set(), 60)
pump(app, lambda: held_now(api), 5)
check("C3a dang dich (giu Google) -> may dang giu thuc", held_now(api), api.execs())
app._pause_job()
_rel = pump(app, lambda: api.execs()[-1:] == [AT.ES_CONTINUOUS], 3)
check("C3b bam Tam dung -> THA giu thuc ngay (<= 3 s)", _rel, api.execs())
WW["w"].release.set()
pump(app, lambda: False, 1.0)
check("C3c dang tam dung -> khong giu lai, khong bao xong",
      api.execs()[-1:] == [AT.ES_CONTINUOUS] and not api.of("beep"), api.calls)
app._resume_job()
_re = pump(app, lambda: held_now(api) or all_done(app), 5)
check("C3d Tiep tuc dich -> giu thuc lai", HOLD in api.execs()[1:] and _re, api.execs())
ok = pump(app, lambda: all_done(app), 120)
pump(app, lambda: False, 0.6)
check("C3e xong -> tha + bao xong 1 lan", ok and api.execs()[-1:] == [AT.ES_CONTINUOUS]
      and len(api.of("beep")) == 1 and app._attn()["last"][0] == "done", api.calls)

# --- C4: CAPTCHA giua dot -> bao noi dung KHAC, van giu thuc khi cho; Dung -> khong bao xong
pdf5 = make_pdf("Da liễu.pdf", "C4", pages=3)
api.calls.clear()
start(app, [pdf5])
WW["w"].hold_mark = "C4 p1k0"
pump(app, lambda: WW["w"].hit.is_set(), 60)
app.translator.last_verification_url = "https://www.google.com/sorry/index?continue=x"
_dlg = pump(app, lambda: getattr(app, "_verify_dialog", None) is not None
            and app._verify_dialog.winfo_exists(), 5)
_last = app._attn()["last"]
check("C4a Google can xac minh giua dot -> hop xac minh hien", _dlg)
check("C4b bao NGAY voi noi dung 'can xac minh' (khac 'da xong')",
      _last and _last[0] == "captcha" and _last[1] == app.t("notify_title_captcha")
      and _last[1] != app.t("notify_title_done") and _last[2] == app.t("notify_body_captcha"), _last)
check("C4c am 'chu y' + thong bao kieu canh bao", api.of("beep")[-1:] == [("beep", AT.MB_ICONEXCLAMATION)]
      and api.of("toast")[-1][3] is True)
check("C4d dang cho xac minh -> van giu may thuc (dot chua xong)", held_now(api), api.execs())
_n_beep = len(api.of("beep"))
app._check_mid_job_verification()
pump(app, lambda: False, 0.5)
check("C4e khong bao lap trong cung lan cho", len(api.of("beep")) == _n_beep)
try:
    app._verify_dialog.destroy()
except Exception:  # noqa: BLE001
    pass
app._verify_dialog = None
app._stop_job()
WW["w"].release.set()
ok = pump(app, lambda: all_done(app), 60)
pump(app, lambda: False, 0.6)
check("C4f bam Dung -> tha giu thuc, KHONG bao 'xong'", ok and api.execs()[-1:] == [AT.ES_CONTINUOUS]
      and app._attn()["last"][0] == "captcha", app._attn()["last"])
app._clear_resume_state()

# --- C5: thong bao cho xac minh trong cua so Google (duong browser) + trang dong y cookie
api.calls.clear()
app._attn()["last_attention"] = -1e9
app.translator.last_browser_verification_url = "https://consent.google.com/ml?continue=x"
app._show_browser_wait_notice()
pump(app, lambda: False, 0.3)
_last = app._attn()["last"]
check("C5 trang dong y cookie -> bao 'bam dong y' (khong phai CAPTCHA)",
      _last and _last[0] == "consent" and _last[1] == app.t("notify_title_consent"), _last)
app._hide_browser_wait_notice()

# --- C6: dot loi bat ngo (GUARD) -> bao 'tam dung vi loi'
from app import crash_guard as CG  # noqa: E402

CG._reset_for_tests()
pdf6 = make_pdf("Mắt.pdf", "C6", pages=3)
_orig_cp = G.check_paragraph
_boom = {"n": 0}


def _cp_boom(o, t, src, dst):
    if "C6 p1" in str(o) and _boom["n"] == 0:
        _boom["n"] += 1
        raise RuntimeError("loi gia lap T5")
    return _orig_cp(o, t, src, dst)


G.check_paragraph = _cp_boom
api.calls.clear()
app._attn()["last_attention"] = -1e9
try:
    start(app, [pdf6])
    ok = pump(app, lambda: not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()
              and CG._state.get("last") is not None, 90)
    pump(app, lambda: False, 0.6)
finally:
    G.check_paragraph = _orig_cp
_last = app._attn()["last"]
check("C6a loi bat ngo giua dot -> bao 'tam dung vi loi' (1 lan)", ok and _boom["n"] == 1 and _last
      and _last[0] == "error" and len(api.of("beep")) == 1, (_boom, _last))
check("C6b dot dung vi loi -> khong con giu thuc", api.execs()[-1:] in ([], [AT.ES_CONTINUOUS])
      and not app._attn()["awake"].held, api.execs())
app._clear_resume_state()
close(app)

# --- C7: dong app khi dang giu thuc
pdf7 = make_pdf("Tim mạch.pdf", "C7", pages=3)
app, api = mk_app()
start(app, [pdf7])
WW["w"].hold_mark = "C7 p1k0"
pump(app, lambda: WW["w"].hit.is_set(), 60)
pump(app, lambda: held_now(api), 5)
app._attn()["notify"].toast_shown = True  # co bieu tuong thong bao dang hien
_h = held_now(api)
app.job_stop.set()
WW["w"].release.set()
close(app)
check("C7 dong app khi dang giu thuc -> tha (ES_CONTINUOUS) + go bieu tuong thong bao",
      _h and api.execs()[-1:] == [AT.ES_CONTINUOUS] and api.of("untoast"), api.calls)
time.sleep(1.0)

# --- C8: tat giu thuc + tat 3 kenh o Cai dat (that: tick o roi Luu cai dat)
app, api = mk_app()
check("C8a Cai dat co nhom 'Khi dang dich & khi dich xong', 4 o mac dinh BAT",
      all(getattr(app, k + "_var").get() for k in ("keep_awake", "notify_sound", "notify_flash", "notify_toast")))
for k in ("keep_awake", "notify_sound", "notify_flash", "notify_toast"):
    getattr(app, k + "_var").set(False)
app._save_settings()
_disk = json.load(open(config.SETTINGS_PATH, encoding="utf-8"))
check("C8b Luu cai dat -> 4 khoa = false tren dia",
      [_disk.get(k) for k in ("keep_awake", "notify_sound", "notify_flash", "notify_toast")] == [False] * 4, _disk)
config.apply_translate_mode(app.settings, "online_only")
app.translator.settings = app.settings
api.calls.clear()
pdf8 = make_pdf("Thần kinh.pdf", "C8")
start(app, [pdf8])
ok = pump(app, lambda: all_done(app), 120)
pump(app, lambda: False, 0.6)
check("C8c tat het -> dot xong, KHONG goi Win32 nao (khong giu thuc, khong bao)", ok and api.calls == [], api.calls)
close(app)
G.App._ATTN_API = FakeApi()
app2 = G.App()
app2.update()
check("C8d mo lai app -> 4 o van TAT", not any(getattr(app2, k + "_var").get()
                                           for k in ("keep_awake", "notify_sound", "notify_flash", "notify_toast")))
for k in ("keep_awake", "notify_sound", "notify_flash", "notify_toast"):
    getattr(app2, k + "_var").set(True)
app2._save_settings()
close(app2)

# --- C9: settings.json khong doc duoc -> khong ghi de
import builtins  # noqa: E402

_good = open(config.SETTINGS_PATH, encoding="utf-8").read()
_bopen = builtins.open


def _locked_open(f, *a, **k):
    if os.path.abspath(str(f)) == os.path.abspath(config.SETTINGS_PATH):
        raise PermissionError(32, "file dang bi khoa (gia lap)")
    return _bopen(f, *a, **k)


with patch.object(builtins, "open", _locked_open), patch("time.sleep", lambda *_: None):
    _s = config.load_settings()
check("C9a settings khong doc duoc -> giu may thuc / bao xong theo MAC DINH (bat)",
      _s.get("_settings_unreadable") and _s.get("keep_awake") is True and _s.get("notify_toast") is True)
_s["keep_awake"] = False
config.save_settings(_s)
check("C9b ... va KHONG ghi de settings.json", open(config.SETTINGS_PATH, encoding="utf-8").read() == _good)

# --- C10: F3 / Shift+F3 / F4 that tren tab Hieu chinh OCR
G.App._ATTN_API = FakeApi()
app, api = mk_app()
# 1.6.8 C3: o "Soat chu nguy hiem truoc" mac dinh BAT doi thu tu F3; cac kiem C10 duoi day
# kiem thu tu VI TRI cua 1.6.7 -> tat o nay (thu tu theo rui ro: tests/test_risk_review.py).
app.rv_risk_var.set(False)
app.pages = [
    {"page_no": 0, "file": "a.pdf", "source": "", "orig": "Bệnh nhân sốt cao, phổi có ran.", "trans": "x",
     "low_words": ["phổi", "ran"]},
    {"page_no": 1, "file": "a.pdf", "source": "", "orig": "Không có chữ vàng.", "trans": "x", "low_words": []},
    {"page_no": 2, "file": "a.pdf", "source": "", "orig": "Liều 5 mg x 3 lần, thùy phải.", "trans": "x",
     "low_words": ["thùy"]},
]
app._refresh_tree()
pump(app, lambda: False, 0.3)
check("C10a nhan 'Con 3 chu vang can soat'", app.rv_count_label.cget("text") == app.t("rv_left", n=3),
      app.rv_count_label.cget("text"))
_lows = app.review_text.tag_ranges("low")
check("C10b trang 1: to vang DUNG 2 chu (nguyen tu)", len(_lows) == 4
      and app.review_text.get(_lows[0], _lows[1]) == "phổi" and app.review_text.get(_lows[2], _lows[3]) == "ran",
      [str(x) for x in _lows])
app.nb.select(0)
app.focus_force()
pump(app, lambda: False, 0.2)
app.event_generate("<KeyPress-F3>")
pump(app, lambda: False, 0.3)
_sel = app.review_text.tag_ranges("sel")
check("C10c F3 (tu tab chinh) -> mo tab Hieu chinh OCR + chon 'phổi'",
      app.nb.select() == str(app.tab_review) and _sel and app.review_text.get(_sel[0], _sel[1]) == "phổi",
      (app.nb.select(), [str(x) for x in _sel]))
_cur = app.review_text.tag_ranges("lowcur")
check("C10d chu dang chon to cam (lowcur)", _cur and app.review_text.get(_cur[0], _cur[1]) == "phổi")
app.event_generate("<KeyPress-F4>")
pump(app, lambda: False, 0.3)
_sel = app.review_text.tag_ranges("sel")
check("C10e F4 -> 'phổi' da soat (con 2) + nhay 'ran'",
      app.rv_count_label.cget("text") == app.t("rv_left", n=2) and app.review_text.get(_sel[0], _sel[1]) == "ran"
      and app.pages[0]["low_done"] == ["phổi#0"], (app.rv_count_label.cget("text"), app.pages[0].get("low_done")))
check("C10f chu da soat bo nen vang (gach chan)", len(app.review_text.tag_ranges("low")) == 2
      and len(app.review_text.tag_ranges("lowdone")) == 2)
app.event_generate("<KeyPress-F3>")
pump(app, lambda: False, 0.3)
_sel = app.review_text.tag_ranges("sel")
check("C10g F3 -> bo trang 2 (khong co chu vang) -> trang 3 'thùy'",
      app._rv_review_idx() == 2 and app.review_text.get(_sel[0], _sel[1]) == "thùy",
      (app._rv_review_idx(), app.review_page.get()))
app.event_generate("<Shift-KeyPress-F3>")
pump(app, lambda: False, 0.3)
_sel = app.review_text.tag_ranges("sel")
check("C10h Shift+F3 -> quay lai trang 1 'ran' (bo chu da soat)",
      app._rv_review_idx() == 0 and app.review_text.get(_sel[0], _sel[1]) == "ran", app.review_page.get())
app.btn_rv_ok.invoke()
pump(app, lambda: False, 0.2)
app.btn_rv_ok.invoke()
pump(app, lambda: False, 0.3)
check("C10i soat het -> nhan 'Da soat het chu vang' + thanh trang thai",
      app.rv_count_label.cget("text") == app.t("rv_all_done") and app.status_var.get() == app.t("rv_all_done"),
      (app.rv_count_label.cget("text"), app.status_var.get()))
check("C10j het chu -> nut Truoc/Tiep/Da soat bi xam",
      all(str(b.cget("state")) == "disabled" for b in (app.btn_rv_prev, app.btn_rv_next, app.btn_rv_ok)))
_pj2 = os.path.join(WORK, "Sách.sach")
with patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: _pj2):
    app._save_project()
app.pages = []
app._refresh_tree()
with patch.object(G.filedialog, "askopenfilename", lambda *a, **k: _pj2):
    app._open_project()
pump(app, lambda: False, 0.3)
check("C10k luu roi mo lai project -> van 'Da soat het' (nho tien do)",
      app.rv_count_label.cget("text") == app.t("rv_all_done"), app.rv_count_label.cget("text"))
app.pages[2]["low_done"] = []
app.review_page.set(app.review_page.cget("values")[2])
app._load_review_page()
app._mark_reviewed()
pump(app, lambda: False, 0.2)
check("C10l 'Danh dau da duyet' ca trang -> chu vang trang do da soat",
      app.pages[2]["low_done"] == ["thùy#0"] and app.rv_count_label.cget("text") == app.t("rv_all_done"))
app.pages[0]["low_done"] = []
app.review_page.set(app.review_page.cget("values")[0])
app._load_review_page()
app.low_list.selection_clear(0, "end")
_i = list(app.low_list.get(0, "end")).index("ran")
app.low_list.selection_set(_i)
app.low_list.event_generate("<<ListboxSelect>>")
pump(app, lambda: False, 0.3)
_sel = app.review_text.tag_ranges("sel")
check("C10m bam 1 tu trong 'Tu can xem lai' -> nhay toi tu do", _sel and app.review_text.get(_sel[0], _sel[1]) == "ran")
app.pages = []
app._refresh_tree()
app._rv_update_count()
check("C10n khong co trang -> 'Khong co chu vang nao can soat'", app.rv_count_label.cget("text") == app.t("rv_none"))
close(app)

# --- C12: dot chua xong, app HEN tu dich tiep -> van giu thuc; Dung (huy hen) -> tha
G.App._ATTN_API = FakeApi()
app, api = mk_app()
app._schedule_auto_resume("job", 1)
pump(app, lambda: False, 0.5)
check("C12a co hen tu dich tiep -> giu may thuc", api.execs() == [HOLD], api.execs())
app._cancel_auto_resume()
pump(app, lambda: False, 0.5)
check("C12b huy hen (bam Dung) -> tha", api.execs() == [HOLD, AT.ES_CONTINUOUS], api.execs())
close(app)

check("C11 khong ket noi mang that nao", NET_CALLS == [], NET_CALLS)

# ====================================================================== I
print("== I: i18n ==")
_KEYS = [k for k in i18n.STRINGS["vi"] if k.startswith(("notify_", "rv_", "btn_rv_", "chk_notify_", "log_notify_"))
         or k in ("set_sec_attention", "chk_keep_awake", "lbl_notify", "btn_notify_test", "log_keep_awake_failed")]
check("I1 du khoa (>= 30)", len(_KEYS) >= 30, len(_KEYS))
_miss = [(lg, k) for lg in ("en", "fr") for k in _KEYS if k not in i18n.STRINGS[lg]]
check("I2 en/fr du moi khoa", not _miss, _miss)
_ph = [k for k in _KEYS if len({tuple(sorted(re.findall(r"{(\w+)}", i18n.STRINGS[lg].get(k, ""))))
                                for lg in ("vi", "en", "fr")}) != 1]
check("I3 cung placeholder 3 ngon ngu", not _ph, _ph)
check("I4 tieu de thong bao <= 63 ky tu, noi dung <= 255 (gioi han Windows)",
      all(len(i18n.STRINGS[lg][k]) <= 63 for lg in ("vi", "en", "fr") for k in _KEYS if k.startswith("notify_title_"))
      and all(len(i18n.STRINGS[lg][k]) <= 200 for lg in ("vi", "en", "fr") for k in _KEYS
              if k.startswith("notify_body_")))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
for f in failed:
    print("  FAIL:", f)
sys.exit(1 if failed else 0)
