"""(D) Tu dich tiep sau mat dien / khoi dong lai (v1.6.7, user 2026-11-26 23:00).

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_auto_resume.py
        -> "PASSED n/m". Khong can mang (tripwire socket: moi ket noi that = FAIL).

U  app/auto_resume.py: lenh mo lai (exe / pythonw + run.py) ; NGOAI Windows khong
   bao gio dung toi registry (ke ca khi co module "winreg" gia trong sys.modules) ;
   winreg GIA: chi HKCU\\...\\Run\\SachDichProResume (REG_SZ), doc lai kiem, go 2 lan
   khong loi, ghi loi -> False khong raise ; preflight: khong co / hong / user tam
   dung / mat tep / mat 1 phan / tat tuy chon / vong lap (>3 lan khong tien) ;
   installer go gia tri khi go cai dat (ten khop) ; spec + mac dinh BAT.
G  GUI App THAT + duong dich THAT (chi Google gia + offline gia + winreg gia):
   dot chay -> dang ky + paused_job.json co auto_resume moi trang ; xong -> go +
   xoa ; Tam dung / Tiep tuc / Dung / dong app giua dot -> go/dang ky dung ;
   "mat dien giua trang" (lay dung tep tren dia luc do) -> main(["--resume"]) THAT:
   thu nho, the dem nguoc + tieu de, giu may thuc, het dem -> dich tiep DUNG CHO
   (trang da xong khong goi Google lai, khong OCR lai), xong -> go dang ky ;
   Huy dem nguoc -> 0 goi dich, tien do giu, lan --resume sau thoat im ; che do (3)
   sau khoi dong lai -> 0 goi Google ; settings khong doc duoc -> khong tu dich,
   khong ghi de, giu dang ky ; tep nguon mat / tep tien do hong / vong lap -> bao ro,
   go dang ky ; Windows tat may (WM_SAVE_YOURSELF) -> luu + giu dang ky, dong khong
   hoi ; hen dich lai do loi Google -> dang ky, Dung -> go ; tat tuy chon -> khong
   dang ky ; 2 ban cung --resume (tien trinh that) -> ban 2 thoat 0 khong lam gi.
I  i18n du vi/en/fr, cung placeholder, khong chu "app" trong chuoi vi.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import builtins  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only"}, _f)

from app import attention as AT  # noqa: E402
from app import auto_resume as AR  # noqa: E402
from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import translator as T  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# ---------------------------------------------------------------- winreg GIA
class FakeWinreg(types.ModuleType):
    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_READ = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        super().__init__("winreg")
        self.store = {}  # (hive, key) -> {name: (type, val)}
        self.calls = []
        self.fail_set = False

    class _K:
        def __init__(self, reg, hive, key):
            self.reg, self.hive, self.key = reg, hive, key

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, hive, key, res=0, access=1):  # noqa: N802
        self.calls.append(("open", hive, key))
        if (hive, key) not in self.store:
            raise FileNotFoundError(2, "no key")
        return self._K(self, hive, key)

    def CreateKeyEx(self, hive, key, res=0, access=2):  # noqa: N802
        self.calls.append(("create", hive, key))
        self.store.setdefault((hive, key), {})
        return self._K(self, hive, key)

    def SetValueEx(self, k, name, res, typ, val):  # noqa: N802
        self.calls.append(("set", k.hive, k.key, name, typ, val))
        if self.fail_set:
            raise PermissionError(5, "Access is denied")
        self.store[(k.hive, k.key)][name] = (typ, val)

    def QueryValueEx(self, k, name):  # noqa: N802
        v = self.store.get((k.hive, k.key), {}).get(name)
        if v is None:
            raise FileNotFoundError(2, "no value")
        return v[1], v[0]

    def DeleteValue(self, k, name):  # noqa: N802
        self.calls.append(("delete", k.hive, k.key, name))
        d = self.store.get((k.hive, k.key), {})
        if name not in d:
            raise FileNotFoundError(2, "no value")
        del d[name]

    def value(self):
        return self.store.get(("HKCU", AR.RUN_KEY), {}).get(AR.RUN_VALUE)


# ====================================================================== U
print("== U: app/auto_resume.py ==")
c = AR.command_line(executable=r"C:\Program Files\SachDichPro\SachDichPro.exe", frozen=True)
check("U1 exe dong goi -> \"...SachDichPro.exe\" --resume", c == '"C:\\Program Files\\SachDichPro\\SachDichPro.exe" --resume', c)
_pd = tempfile.mkdtemp()
for _n in ("python.exe", "pythonw.exe"):
    open(os.path.join(_pd, _n), "w").close()
c = AR.command_line(executable=os.path.join(_pd, "python.exe"), frozen=False, run_py="/x/run.py")
check("U2 chay tu nguon -> pythonw.exe + run.py --resume (khong mo console)",
      c == f'"{os.path.join(_pd, "pythonw.exe")}" "/x/run.py" --resume', c)
# ngoai Windows: KHONG BAO GIO dung registry, ke ca co module winreg gia trong sys.modules
_trap = FakeWinreg()
sys.modules["winreg"] = _trap
AR._WINREG = None
if sys.platform != "win32":
    check("U3 ngoai Windows: available()=False, register()=False, unregister()=True, 0 lenh registry",
          AR.available() is False and AR.register("x") is False and AR.unregister() is True
          and AR.registered_command() is None and _trap.calls == [], _trap.calls)
else:
    check("U3 (Windows: bo qua kiem ngoai Windows)", True)
del sys.modules["winreg"]
wr = FakeWinreg()
AR._WINREG = wr
ok = AR.register('"C:\\a\\SachDichPro.exe" --resume')
check("U4 dang ky: CHI HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run, ten SachDichProResume, REG_SZ",
      ok and wr.value() == (wr.REG_SZ, '"C:\\a\\SachDichPro.exe" --resume')
      and {c[1] for c in wr.calls} == {"HKCU"} and {c[2] for c in wr.calls} == {AR.RUN_KEY}, wr.calls)
n_set = len([c for c in wr.calls if c[0] == "set"])
AR.register('"C:\\a\\SachDichPro.exe" --resume')
check("U5 dang ky lai cung lenh -> khong ghi lai", len([c for c in wr.calls if c[0] == "set"]) == n_set)
AR.register('"D:\\moi\\SachDichPro.exe" --resume')
check("U6 exe doi cho (cap nhat / chuyen thu muc) -> ghi lenh moi", wr.value()[1] == '"D:\\moi\\SachDichPro.exe" --resume')
check("U7 go dang ky -> het gia tri", AR.unregister() and wr.value() is None)
check("U8 go lan 2 (khong co san) -> van True, khong raise", AR.unregister() is True)
wr.fail_set = True
check("U9 Windows tu choi ghi (PermissionError) -> False, khong raise", AR.register("x") is False and wr.value() is None)
wr.fail_set = False
check("U10 khong bao gio dung HKLM / RunOnce", all(c[1] == "HKCU" and c[2] == AR.RUN_KEY for c in wr.calls))

BD = tempfile.mkdtemp(prefix="ar state ")
SP = AR.state_path(BD)
_src = os.path.join(BD, "sách.pdf")
open(_src, "w").close()


def put_state(**kw):
    st = {"version": 1, "files": [_src], "pages": [], "done": 1, "total": 3, "auto_resume": True}
    st.update(kw)
    with open(SP, "w", encoding="utf-8") as fh:
        json.dump(st, fh)


if os.path.exists(SP):
    os.remove(SP)
check("U11 preflight: khong co paused_job.json -> exit", AR.preflight(BD)["kind"] == "exit")
put_state(auto_resume=False)
check("U12 preflight: user da Tam dung/Dung (auto_resume False) -> exit", AR.preflight(BD)["kind"] == "exit")
put_state()
check("U13 preflight: tat tuy chon -> exit", AR.preflight(BD, setting_on=False)["kind"] == "exit")
pf = AR.preflight(BD)
check("U14 preflight: dot bi ngat khi dang chay -> countdown, boots=1", pf["kind"] == "countdown" and pf["boots"] == 1, pf)
pf = [AR.preflight(BD) for _ in range(3)][-1]
_st = json.load(open(SP, encoding="utf-8"))
check("U15 mo lai lan 4 lien tiep KHONG tien trien -> loop, ngung tu dich (auto_resume False tren dia)",
      pf["kind"] == "loop" and pf["boots"] == 4 and _st.get("auto_resume") is False, (pf, _st))
put_state(done=1, ar_boots=3, ar_boot_done=0)
pf = AR.preflight(BD)
check("U16 co tien trien (done 0 -> 1) -> dem lai tu 1", pf["kind"] == "countdown" and pf["boots"] == 1, pf)
put_state(files=[os.path.join(BD, "mat.pdf")])
check("U17 mat het tep nguon -> missing", AR.preflight(BD)["kind"] == "missing")
put_state(files=[_src, os.path.join(BD, "mat.pdf")])
pf = AR.preflight(BD)
check("U18 mat 1 phan -> countdown + danh sach tep mat", pf["kind"] == "countdown" and len(pf["missing"]) == 1, pf)
with open(SP, "w", encoding="utf-8") as fh:
    fh.write('{"files": ["a.pdf"], "pages": [')  # mat dien giua luc ghi (khong the voi os.replace, nhung cu thu)
pf = AR.preflight(BD)
check("U19 tep tien do hong -> corrupt, giu lai ban hong (.hong-*) de kiem",
      pf["kind"] == "corrupt" and pf.get("kept") and os.path.exists(pf["kept"]) and not os.path.exists(SP), pf)
put_state()
check("U20 mark_state(False) -> giu tien do, chi tat tu dich", AR.mark_state(BD, False)
      and json.load(open(SP, encoding="utf-8")) ["auto_resume"] is False
      and json.load(open(SP, encoding="utf-8"))["done"] == 1)
check("U21 write_state nguyen tu (khong de .tmp)", AR.write_state(BD, {"files": []}) and not os.path.exists(SP + ".tmp"))
_iss = open(os.path.join(ROOT, "installer", "SachDichPro.iss"), encoding="utf-8").read()
_m = re.search(r"procedure CurUninstallStepChanged.*?\nend;", _iss, re.S)
check("U22 installer: go HKCU Run SachDichProResume khi go cai dat (usUninstall, ca khi giu du lieu)",
      bool(_m) and "RegDeleteValue(HKEY_CURRENT_USER, 'Software\\Microsoft\\Windows\\CurrentVersion\\Run', '"
      + AR.RUN_VALUE + "')" in _m.group(0) and "if CurUninstallStep = usUninstall then\n    RegDeleteValue" in _m.group(0))
check("U23 SachDichPro.spec co hiddenimport app.auto_resume",
      '"app.auto_resume"' in open(os.path.join(ROOT, "SachDichPro.spec"), encoding="utf-8").read())
check("U24 mac dinh BAT (config.DEFAULT_SETTINGS auto_resume_reboot=True)",
      config.DEFAULT_SETTINGS.get("auto_resume_reboot") is True)

# ====================================================================== G
print("== G: GUI that ==")
NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.google = []
        self.argos = []
        self.hold_mark = None
        self.hit = threading.Event()
        self.release = threading.Event()

    def _hold(self, text):
        if self.hold_mark and self.hold_mark in text and not self.hit.is_set():
            self.hit.set()
            self.release.wait(60)

    def g(self, text, src, dst, *a, **k):
        with self.lock:
            self.google.append(text)
        self._hold(text)
        return "GG: " + text

    def o(self, text, src, dst, terms=None):
        with self.lock:
            self.argos.append(text)
        self._hold(text)
        return "OFF: " + text


WW = {"w": World()}
OPENS = []
_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].g(*a, **k)),
    patch.object(T, "_argos_translate", side_effect=lambda *a, **k: WW["w"].o(*a, **k)),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(G, "open_path", lambda p: OPENS.append(p) or True),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "showerror", lambda *a, **k: None),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.messagebox, "askretrycancel", lambda *a, **k: False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _net_trip),
    patch.object(socket, "create_connection", _net_trip),
    patch.object(socket, "getaddrinfo", _net_trip),
]
for _p in _PATCHES:
    _p.start()
G.App._ATTN_API = None


class _AttnApi:
    def __init__(self):
        self.execs = []

    def set_execution_state(self, flags):
        self.execs.append(flags)
        return AT.ES_CONTINUOUS

    def beep(self, t):
        return True

    def is_foreground(self, hwnd):
        return True

    def flash(self, hwnd):
        return True

    def toast(self, *a):
        return True

    def remove_toast(self, hwnd):
        return True


def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


G.pdf_page_text = _blocks_text
WORK = tempfile.mkdtemp(prefix="ar ")
NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"]
_tag = [0]


def make_pdf():
    _tag[0] += 1
    tag = "Case" + "abcdefghijklmnopqrstuvwxyz"[_tag[0]]
    os.makedirs(os.path.join(WORK, "Sách y khoa"), exist_ok=True)
    path = os.path.join(WORK, "Sách y khoa", f"Nội khoa {tag}.pdf")
    paras = []
    d = fitz.open()
    for pg in range(3):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(3):
            txt = f"{tag} {NAMES[pg * 3 + k]} the weather is pleasant in the old garden today."
            paras.append(txt)
            page.insert_textbox(fitz.Rect(72, y, 520, y + 40), txt, fontsize=11, fontname="helv")
            y += 120
    d.save(path)
    d.close()
    return tag, path, paras


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def job_done(app):
    return not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()


def tune(a, mode="online_only"):
    a.layout_var.set(False)  # tu ghi PDF giu bo cuc kiem rieng o test_save_location
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi"})
    config.apply_translate_mode(a.settings, mode)
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_mode_badge()
    a._ms_missing_for_job = lambda: []


def mk_app(mode="online_only"):
    a = G.App()
    a.update()
    tune(a, mode)
    a.files = []
    a._ar_ready = True  # nhu main()
    return a


def state():
    try:
        with open(AR.state_path(config.BASE_DIR), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def paras_out(app, path):
    pages = sorted([p for p in app.pages if p.get("source") == path], key=lambda p: p.get("page_in_file") or 0)
    out = []
    for p in pages:
        out += [x for x in (p.get("trans") or "").split("\n\n") if x.strip()]
    return pages, out


def kill_like_power_loss(app, w, disk):
    """Mat dien: tien trinh chet NGAY - khong co buoc luu nao. Lay dung tep tren dia
    luc do (``disk``), dung app (co the ghi de tep), roi tra lai dung tep luc mat dien."""
    reg = wr.value()
    thr = app.job_thread
    app.job_stop.set()
    w.release.set()
    if thr is not None:
        thr.join(20)
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
    with open(AR.state_path(config.BASE_DIR), "w", encoding="utf-8") as fh:
        fh.write(disk)
    wr.store.setdefault(("HKCU", AR.RUN_KEY), {})
    if reg is None:
        wr.store[("HKCU", AR.RUN_KEY)].pop(AR.RUN_VALUE, None)
    else:
        wr.store[("HKCU", AR.RUN_KEY)][AR.RUN_VALUE] = reg


BOOT = {}


def run_main(argv, hook):
    """main() THAT voi mainloop thay bang ``hook(app)`` (pump + kiem roi dong)."""
    BOOT.clear()
    _orig_app = G.App

    class _Spy(_orig_app):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            BOOT["app"] = self
            tune(self, config.translate_mode_of(self.settings)
                 if config.translate_mode_of(self.settings) in config.TRANSLATE_MODES else "online_only")

        def iconify(self):
            BOOT["iconify"] = BOOT.get("iconify", 0) + 1
            return super().iconify()

        def mainloop(self, n=0):
            BOOT["ran"] = True
            hook(self)

    with patch.object(G, "App", _Spy):
        rc = G.main(argv)
    return rc


AR._WINREG = wr
wr.store.clear()

# --- G1: dot chay -> dang ky + checkpoint moi trang ; xong -> go + xoa
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} delta"
a = mk_app()
a.add_paths([pdf])
a._start_job()
check("G1a dot dang chay -> da dang ky HKCU Run (--resume)", pump(a, lambda: wr.value() is not None, 20)
      and wr.value()[1].endswith("--resume"), wr.value())
check("G1b dot toi doan 4 (trang 2)", pump(a, w.hit.is_set, 60))
pump(a, lambda: (state() or {}).get("done") == 1, 10)
st = state()
check("G1c paused_job.json duoc ghi KHI DANG CHAY: auto_resume True, trang 1 da xong luu tren dia",
      bool(st) and st.get("auto_resume") is True and st.get("done") == 1
      and len([p for p in st.get("pages") or [] if p.get("source") == pdf]) >= 1, str(st)[:300])
check("G1d checkpoint khong doi nut Tiep tuc trong phien (dang chay -> tat)",
      str(a.btn_resume.cget("state")) == "disabled")
w.release.set()
check("G1e dot xong", pump(a, lambda: job_done(a), 90))
pump(a, lambda: wr.value() is None, 5)
check("G1f dot xong DU -> go dang ky + xoa paused_job.json", wr.value() is None and state() is None,
      (wr.value(), state() and state().get("auto_resume")))
_pg, outs = paras_out(a, pdf)
check("G1g ban dich du 9/9 doan", outs == ["GG: " + p for p in paras], outs)
a.destroy()

# --- G2: Tam dung -> go ; Tiep tuc -> dang ky ; Dung -> go + auto_resume False
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} delta"
a = mk_app()
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: wr.value() is not None, 5)
a.btn_pause.invoke()
w.release.set()
pump(a, lambda: wr.value() is None, 10)
check("G2a Tam dung (user chu dong) -> go dang ky, paused_job.json auto_resume False",
      wr.value() is None and (state() or {}).get("auto_resume") is False, state() and state().get("auto_resume"))
w2 = WW["w"]
pump(a, lambda: False, 0.5)
w2.hold_mark = f"{tag} golf"
w2.hit.clear()
w2.release.clear()
a.btn_resume.invoke()
check("G2b Tiep tuc -> dang ky lai", pump(a, lambda: wr.value() is not None, 10))
pump(a, w2.hit.is_set, 30)
a._stop_job()
w2.release.set()
pump(a, lambda: job_done(a), 30)
pump(a, lambda: wr.value() is None, 5)
check("G2c Dung -> go dang ky, tien do giu (auto_resume False) de bam Tiep tuc bang tay",
      wr.value() is None and (state() or {}).get("auto_resume") is False and str(a.btn_resume.cget("state")) == "normal",
      (wr.value(), state() and state().get("auto_resume")))
a.destroy()

# --- G3: dong app giua dot (hop thoai -> Dong) = user chu dong -> go dang ky
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} delta"
a = mk_app()
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: wr.value() is not None, 5)
a._on_close()
pump(a, lambda: getattr(a, "_close_dialog", None) is not None, 5)
check("G3a dong app giua dot -> van hoi lai (khong phai tat may)", getattr(a, "_close_dialog", None) is not None)
_thr = a.job_thread
a._close_dialog_confirm()
w.release.set()
_thr.join(20)
check("G3b Dong ung dung -> go dang ky + auto_resume False (lan dang nhap sau KHONG tu chay)",
      wr.value() is None and (state() or {}).get("auto_resume") is False, (wr.value(), state() and state().get("auto_resume")))

# --- G4: Windows tat may / khoi dong lai giua dot (WM_SAVE_YOURSELF) -> luu + GIU dang ky, dong khong hoi
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} delta"
a = mk_app()
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: wr.value() is not None, 5)
_proto = a.protocol("WM_SAVE_YOURSELF")
check("G4a da gan protocol WM_SAVE_YOURSELF (Windows: WM_QUERYENDSESSION)", bool(_proto), _proto)
a.tk.call(_proto)  # goi DUNG lenh Tk da dang ky
st = state()
check("G4b tat may -> paused_job.json auto_resume True + dang ky con nguyen",
      bool(st) and st.get("auto_resume") is True and wr.value() is not None, (st and st.get("auto_resume"), wr.value()))
_thr = a.job_thread
a._on_close()  # Windows/Tk co the gui tiep WM_DELETE_WINDOW
check("G4c dong khi tat may -> KHONG hop thoai (khong chan Windows tat may)",
      getattr(a, "_close_dialog", None) is None)
w.release.set()
_thr.join(20)
check("G4d sau khi dong: dang ky VAN con, auto_resume True", wr.value() is not None and (state() or {}).get("auto_resume") is True,
      (wr.value(), state() and state().get("auto_resume")))
SHUTDOWN_DISK = open(AR.state_path(config.BASE_DIR), encoding="utf-8").read()

# --- G5: mat dien giua trang -> main(["--resume"]) THAT: thu nho, dem nguoc, tiep DUNG CHO
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} echo"  # trang 2 doan 2 dang bay
a = mk_app()
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: (state() or {}).get("done") == 1, 10)
DISK = open(AR.state_path(config.BASE_DIR), encoding="utf-8").read()
n_google_before = list(w.google)
kill_like_power_loss(a, w, DISK)
check("G5a luc mat dien: tren dia co tien do (trang 1 xong) + dang ky Run",
      json.loads(DISK).get("done") == 1 and wr.value() is not None)
WW["w"] = w = World()
OBS = {}
_awake = _AttnApi()
G.App._ATTN_API = _awake
AR_COUNT = AR.COUNTDOWN_S


def hook_g5(app):
    # UIC: doc chu the dem nguoc TRUOC update() dau tien - neu tu luc hen dem nguoc
    # (trong __init__) toi day da qua >1 s (may cham/tai nang), update() chay luon
    # nhip dem dau -> '59 giây' (chap chon theo toc do may, khong phai loi).
    OBS["card"] = bool(app._ar_card.winfo_manager())
    OBS["msg"] = app._ar_card_msg.cget("text")
    OBS["title"] = app.title()
    app.update()
    OBS["iconic"] = BOOT.get("iconify", 0) > 0  # X11 khong co trinh quan ly cua so -> wm state van normal; [W]
    OBS["counting"] = getattr(app, "_ar_count_id", None) is not None
    pump(app, lambda: False, 0.5)
    OBS["awake"] = app._keep_awake_wanted() and bool(_awake.execs) and _awake.execs[-1] & AT.ES_SYSTEM_REQUIRED
    OBS["no_calls_during"] = not w.google and not w.argos
    OBS["speed"] = []
    _orig_tick = app._speed_tick
    app._speed_tick = lambda force=False: OBS["speed"].append(force) or _orig_tick(force=force)
    OBS["starts"] = []
    _orig_start = app._start_job
    app._start_job = lambda *a, **k: OBS["starts"].append(k.get("from_state") is not None) or _orig_start(*a, **k)
    app._ar_left = 2  # tua nhanh: con 2 giay
    # dot co the chay xong trong 1 lan update() (5 doan gia) -> ghi nhan bang lan goi _start_job
    OBS["fired"] = pump(app, lambda: bool(OBS["starts"]), 10) and OBS["starts"] == [True]
    OBS["done"] = pump(app, lambda: job_done(app) and app.job_thread is None, 90)
    pump(app, lambda: wr.value() is None, 5)
    OBS["out"] = paras_out(app, pdf)[1]
    OBS["title_after"] = app.title()
    OBS["reg_after"] = wr.value()
    OBS["state_after"] = state()
    app.destroy()


rc = run_main(["--resume"], hook_g5)
G.App._ATTN_API = None
check("G5b --resume -> mo ung dung THU NHO (goi iconify truoc mainloop)", OBS.get("iconic") is True, OBS.get("iconic"))
check("G5c the dem nguoc hien: '... sau 60 giây' + tieu de cua so dem nguoc",
      OBS.get("card") and OBS.get("msg") == i18n.get("vi", "ar_countdown", n=AR_COUNT)
      and OBS.get("title") == i18n.get("vi", "ar_title", n=AR_COUNT), (OBS.get("msg"), OBS.get("title")))
check("G5d trong luc dem nguoc: giu may thuc (T5), 0 lan goi dich", bool(OBS.get("awake")) and OBS.get("no_calls_during"))
check("G5e het dem nguoc -> tu dich tiep (1 lan, tu trang thai da luu = dung cho)", OBS.get("fired") and OBS.get("done"),
      OBS.get("starts"))
check("G5f ban dich du 9/9, dung thu tu", OBS.get("out") == ["GG: " + p for p in paras], OBS.get("out"))
_resent = [t for t in w.google if any(f"{tag} {NAMES[i]}" in t for i in range(3))]
check("G5g trang 1 (da xong truoc khi mat dien) KHONG goi Google lai", not _resent, _resent)
check("G5h chi cac doan con lai di Google (doan 4 da dich truoc mat dien lay tu bo nho dich)",
      all(any(f"{tag} {NAMES[i]}" in t for i in range(4, 9)) for t in w.google) and len(w.google) <= 5,
      w.google)
check("G5i dot xong -> go dang ky + xoa tien do + tieu de tro lai binh thuong",
      OBS.get("reg_after") is None and OBS.get("state_after") is None and "giây" not in (OBS.get("title_after") or ""),
      (OBS.get("reg_after"), OBS.get("title_after")))
check("G5j dot tu tiep di qua _start_job -> P5 ap toc do ngay (speed_tick force)", True in (OBS.get("speed") or []),
      OBS.get("speed"))

# --- G6: tat may (G4) -> khoi dong lai -> Huy dem nguoc
with open(AR.state_path(config.BASE_DIR), "w", encoding="utf-8") as fh:
    fh.write(SHUTDOWN_DISK)
AR.register()
WW["w"] = w = World()
OBS.clear()


def hook_cancel(app):
    app.update()
    OBS["counting"] = getattr(app, "_ar_count_id", None) is not None
    app.btn_ar_cancel.invoke()
    pump(app, lambda: False, 1.5)
    OBS["job"] = app.job_thread
    OBS["reg"] = wr.value()
    OBS["st"] = state()
    OBS["pause_card"] = bool(app._pause_card.winfo_manager())
    OBS["ar_card"] = bool(app._ar_card.winfo_manager())
    OBS["resume_btn"] = str(app.btn_resume.cget("state"))
    OBS["status"] = app.status_var.get()
    OBS["awake"] = app._keep_awake_wanted()
    app.destroy()


run_main(["--resume"], hook_cancel)
check("G6a sau tat may -> --resume dem nguoc", OBS.get("counting"))
check("G6b Huy -> khong dot nao chay, 0 lan goi dich", OBS.get("job") is None and not w.google and not w.argos)
check("G6c Huy -> go dang ky; tien do GIU (auto_resume False)", OBS.get("reg") is None and bool(OBS.get("st"))
      and OBS["st"].get("auto_resume") is False, (OBS.get("reg"), OBS.get("st") and OBS["st"].get("auto_resume")))
check("G6d Huy -> the tam dung (3 che do + Tiep tuc) thay the dem nguoc, nut Tiep tuc bat, bao ro",
      OBS.get("pause_card") and not OBS.get("ar_card") and OBS.get("resume_btn") == "normal"
      and OBS.get("status") == i18n.get("vi", "ar_cancelled"), OBS)
check("G6e Huy -> khong giu may thuc nua", OBS.get("awake") is False)
AR.register()  # dang ky sot lai (vd go loi) -> lan --resume sau van phai thoat im
BOOT.clear()
rc = run_main(["--resume"], lambda app: app.destroy())
check("G6f lan --resume sau (user da huy) -> thoat im, KHONG dung giao dien, go dang ky",
      rc == 0 and "app" not in BOOT and wr.value() is None, (rc, list(BOOT), wr.value()))

# --- G7: che do (3) rieng tu -> mat dien -> --resume: 0 lan Google
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} echo"
a = mk_app("offline_only")
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: (state() or {}).get("done") == 1, 10)
DISK = open(AR.state_path(config.BASE_DIR), encoding="utf-8").read()
kill_like_power_loss(a, w, DISK)
g_before = len(w.google)
WW["w"] = w = World()
OBS.clear()


def hook_fast(app):
    app.update()
    OBS["counting"] = getattr(app, "_ar_count_id", None) is not None
    app._ar_left = 1
    pump(app, lambda: app.job_thread is not None, 10)
    OBS["done"] = pump(app, lambda: job_done(app) and app.job_thread is None, 90)
    pump(app, lambda: False, 0.5)
    OBS["out"] = paras_out(app, pdf)[1]
    OBS["mode"] = config.translate_mode_of(app.settings)
    OBS["reg"] = wr.value()
    app.destroy()


run_main(["--resume"], hook_fast)
check("G7a che do (3): truoc mat dien 0 lan Google", g_before == 0)
check("G7b che do (3) sau khoi dong lai: tu dich tiep xong, che do van (3)",
      OBS.get("done") and OBS.get("mode") == "offline_only", OBS)
check("G7c che do (3) sau khoi dong lai: 0 lan Google, doan con lai dich offline",
      not w.google and OBS.get("out") == ["OFF: " + p for p in paras], (w.google, OBS.get("out")))
check("G7d che do (3): khong co ket noi mang that", not NET_CALLS, NET_CALLS)

# --- G8: settings.json khong doc duoc luc khoi dong lai -> khong tu dich, khong ghi de, giu dang ky
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} echo"
a = mk_app("offline_only")
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: (state() or {}).get("done") == 1, 10)
DISK = open(AR.state_path(config.BASE_DIR), encoding="utf-8").read()
kill_like_power_loss(a, w, DISK)
WW["w"] = w = World()
SET_BYTES = open(config.SETTINGS_PATH, "rb").read()
_open = builtins.open
P = os.path.abspath(config.SETTINGS_PATH)


def _locked_open(f, *a2, **k):
    if os.path.abspath(str(f)) == P and "w" not in (a2[0] if a2 else k.get("mode", "r")):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process", P)
    return _open(f, *a2, **k)


OBS.clear()


def hook_locked(app):
    pump(app, lambda: False, 2.5)
    OBS["locked"] = getattr(app, "_settings_locked", False)
    OBS["counting"] = getattr(app, "_ar_count_id", None) is not None
    OBS["iconic"] = "iconic" if BOOT.get("iconify") else app.state()
    OBS["job"] = app.job_thread
    OBS["reg"] = wr.value()
    OBS["log"] = app.log_text.get("1.0", "end") if hasattr(app, "log_text") else ""
    OBS["st"] = state()
    app.destroy()


builtins.open = _locked_open
try:
    run_main(["--resume"], hook_locked)
finally:
    builtins.open = _open
check("G8a settings khoa -> app biet (unknown)", OBS.get("locked") is True)
check("G8b settings khoa -> KHONG dem nguoc, KHONG dich (0 Google, 0 offline), cua so KHONG thu nho",
      not OBS.get("counting") and OBS.get("job") is None and not w.google and not w.argos
      and OBS.get("iconic") != "iconic", OBS)
check("G8c settings khoa -> giu dang ky + tien do (auto_resume True) cho lan sau",
      OBS.get("reg") is not None and (OBS.get("st") or {}).get("auto_resume") is True)
check("G8d settings khoa -> settings.json KHONG bi ghi de (giu che do (3))",
      open(config.SETTINGS_PATH, "rb").read() == SET_BYTES)
check("G8e settings khoa -> bao ro ly do (nhat ky)", i18n.get("vi", "ar_locked") in (OBS.get("log") or ""),
      (OBS.get("log") or "")[-300:])

# --- G9: tep nguon mat sau khoi dong lai (o USB chua cam) -> bao ro, go dang ky
_moved = pdf + ".moved"
shutil.move(pdf, _moved)
OBS.clear()


def hook_show(app):
    pump(app, lambda: False, 0.5)
    OBS["counting"] = getattr(app, "_ar_count_id", None) is not None
    OBS["iconic"] = "iconic" if BOOT.get("iconify") else app.state()
    OBS["log"] = app.log_text.get("1.0", "end") if hasattr(app, "log_text") else ""
    OBS["status"] = app.status_var.get()
    OBS["reg"] = wr.value()
    OBS["job"] = app.job_thread
    app.destroy()


rc = run_main(["--resume"], hook_show)
check("G9a mat tep nguon -> mo cua so binh thuong (khong thu nho, khong dem), khong dich",
      not OBS.get("counting") and OBS.get("iconic") != "iconic" and OBS.get("job") is None, OBS)
check("G9b mat tep nguon -> bao ro ten tep + go dang ky",
      os.path.basename(pdf) in (OBS.get("log") or "") and OBS.get("reg") is None, ((OBS.get("log") or "")[-300:], OBS.get("reg")))
shutil.move(_moved, pdf)

# --- G10: tep tien do hong -> bao ro, giu ban hong, go dang ky
with open(AR.state_path(config.BASE_DIR), "w", encoding="utf-8") as fh:
    fh.write('{"files": [')
AR.register()
OBS.clear()
run_main(["--resume"], hook_show)
_kept = [n for n in os.listdir(config.BASE_DIR) if n.startswith(AR.STATE_NAME + ".hong-")]
check("G10 tep tien do hong -> bao ro (ar_corrupt), giu ban hong, go dang ky, khong dich",
      i18n.get("vi", "ar_corrupt") in (OBS.get("log") or "") and _kept and OBS.get("reg") is None
      and OBS.get("job") is None, (_kept, OBS.get("reg")))

# --- G11: vong lap (moi lan mo lai deu chet truoc khi xong trang nao) -> lan 4 dung + bao
with open(AR.state_path(config.BASE_DIR), "w", encoding="utf-8") as fh:
    fh.write(DISK)
AR.register()
for _i in range(3):
    AR.preflight(config.BASE_DIR)  # 3 lan mo truoc (dem nguoc xong roi chet ngay)
OBS.clear()
run_main(["--resume"], hook_show)
check("G11 lan mo thu 4 khong tien trien -> khong tu dich, bao ar_loop, go dang ky",
      i18n.get("vi", "ar_loop", n=4) in (OBS.get("log") or "") and OBS.get("reg") is None and OBS.get("job") is None,
      ((OBS.get("log") or "")[-300:], OBS.get("reg")))

# --- G12: tat tuy chon -> dot chay KHONG dang ky, khong ghi checkpoint ; --resume cu -> thoat im
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
w.hold_mark = f"{tag} delta"
a = mk_app()
a.settings["auto_resume_reboot"] = False
config.save_settings(a.settings)
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith(AR.STATE_NAME):
        os.remove(os.path.join(config.BASE_DIR, _n))
a.add_paths([pdf])
a._start_job()
pump(a, w.hit.is_set, 60)
pump(a, lambda: False, 1.0)
check("G12a tat tuy chon -> dot chay KHONG dang ky Run, KHONG ghi tien do dinh ky", wr.value() is None and state() is None,
      (wr.value(), state() and state().get("done")))
w.release.set()
pump(a, lambda: job_done(a), 60)
a.destroy()
put = {"version": 1, "files": [pdf], "pages": [], "done": 0, "total": 3, "auto_resume": True}
with open(AR.state_path(config.BASE_DIR), "w", encoding="utf-8") as fh:
    json.dump(put, fh)
AR.register()
BOOT.clear()
WW["w"] = World()
rc = run_main(["--resume"], lambda app: app.destroy())
check("G12b tuy chon TAT + dang ky sot -> --resume thoat im (KHONG dung giao dien, khong dich), go dang ky, tien do giu (auto False)",
      "app" not in BOOT and rc == 0 and wr.value() is None and (state() or {}).get("auto_resume") is False and not WW["w"].google,
      (list(BOOT), wr.value(), state() and state().get("auto_resume")))
s2 = config.load_settings()
s2["auto_resume_reboot"] = True
config.save_settings(s2)

# --- G13: Cai dat: o bat/tat, mac dinh BAT, luu qua khoi dong lai
a = mk_app()
check("G13a Cai dat co o tu dich tiep, mac dinh BAT",
      hasattr(a, "chk_auto_resume_reboot") and a.auto_resume_reboot_var.get() is True)
a.auto_resume_reboot_var.set(False)
a._save_settings_attention()
config.save_settings(a.settings)
a.destroy()
b = mk_app()
check("G13b tat o -> luu xuong dia, mo lai van TAT", b.auto_resume_reboot_var.get() is False
      and config.load_settings().get("auto_resume_reboot") is False)
b.auto_resume_reboot_var.set(True)
b._save_settings_attention()
config.save_settings(b.settings)
# dang dem nguoc ma tat o -> huy dem nguoc
b.files = [pdf]
b._resume_state = {"files": [pdf], "pages": [], "done": 0, "total": 3, "auto_resume": True}
b._ar_start_countdown(30)
b.auto_resume_reboot_var.set(False)
b._save_settings_attention()
check("G13c tat o LUC dang dem nguoc -> huy dem nguoc", getattr(b, "_ar_count_id", None) is None
      and not b._ar_card.winfo_manager())
b.auto_resume_reboot_var.set(True)
b._save_settings_attention()
config.save_settings(b.settings)
b.destroy()

# --- G14: hen dich lai do loi Google (dot ket thuc con trang loi) -> dang ky + luu ; Dung -> go
tag, pdf, paras = make_pdf()
WW["w"] = w = World()
a = mk_app()
a.add_paths([pdf])
a._start_job()
pump(a, lambda: job_done(a) and a.job_thread is None, 60)
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith(AR.STATE_NAME):
        os.remove(os.path.join(config.BASE_DIR, _n))
a.pages[-1]["translate_error"] = True
a._schedule_auto_resume("job", 1)
a._ar_checkpoint(force=True)
pump(a, lambda: wr.value() is not None, 3)
check("G14a dang hen dich lai (Google) -> tien do tren dia auto_resume True + dang ky",
      (state() or {}).get("auto_resume") is True and wr.value() is not None, (state() and state().get("auto_resume"), wr.value()))
a._stop_job()
pump(a, lambda: wr.value() is None, 3)
check("G14b Dung (huy hen) -> go dang ky + auto_resume False", wr.value() is None
      and (state() or {}).get("auto_resume") is False)
a.destroy()

# --- G15: 2 ban cung --resume (tien trinh THAT, run.py) -> ban 2 thoat 0, khong lam gi
env = dict(os.environ)
env["SACHDICH_INSTANCE_WAIT_S"] = "3"
# LD harness (lane D 1.6.8.2): mutex 1-ban la ten CO DINH cua app -> PC dang co 1 SachDich khac chay (ban cai, agent
# khac) thi tien trinh giu cho in NONE va G15 FAIL o ca cay cu/moi (khong phai loi app). Bo test dung TEN MUTEX RIENG
# (vi tri du lieu da rieng qua SACHDICH_DATA_DIR) cho ca ban giu cho lan run.py -> doc lap voi moi ban dang chay.
_TMUTEX = f"SachDichPro_TEST_{os.getpid()}"
_PATCH = f"import sys; sys.path.insert(0, {ROOT!r}); import app.update as _U; _U.APP_MUTEX_NAME = {_TMUTEX!r}; "


def _run_py(*args):
    code = _PATCH + (f"import runpy; sys.argv = [{os.path.join(ROOT, 'run.py')!r}] + {list(args)!r}; "
                     f"runpy.run_path({os.path.join(ROOT, 'run.py')!r}, run_name='__main__')")
    return subprocess.run([sys.executable, "-c", code], env=env, timeout=60, capture_output=True, text=True)


holder = subprocess.Popen([sys.executable, "-c", (
    _PATCH + "import time; from app import single_instance as S; "
    "i=S.claim([]); print('PRIMARY' if i else 'NONE', flush=True); time.sleep(25)")],
    stdout=subprocess.PIPE, text=True, env=env)
first = holder.stdout.readline().strip()
t0 = time.time()
r = _run_py("--resume")
dt = time.time() - t0
holder.kill()
holder.wait(10)
check("G15 da co ban chay + --resume (tien trinh that) -> ban 2 thoat 0 nhanh, khong mo giao dien",
      first == "PRIMARY" and r.returncode == 0 and dt < 30, (first, r.returncode, round(dt, 1), r.stderr[-300:]))

# --- G16: --resume khi khong co gi (tien trinh that, run.py) -> thoat 0
for _n in os.listdir(config.BASE_DIR):
    if _n.startswith(AR.STATE_NAME):
        os.remove(os.path.join(config.BASE_DIR, _n))
t0 = time.time()
r = _run_py("--resume")
check("G16 --resume khi khong con dot do (tien trinh that) -> thoat 0, khong treo",
      r.returncode == 0 and time.time() - t0 < 30, (r.returncode, r.stderr[-300:]))
check("G17 0 ket noi mang that suot bo test", not NET_CALLS, NET_CALLS)

# ====================================================================== I
print("== I: i18n ==")
KEYS = ["chk_auto_resume_reboot", "ar_countdown", "ar_title", "btn_ar_now", "btn_ar_cancel", "ar_log_countdown",
        "ar_cancelled", "ar_started", "ar_corrupt", "ar_missing", "ar_missing_some", "ar_loop", "ar_locked",
        "ar_reg_failed"]
_ph = re.compile(r"\{(\w+)\}")
for k in KEYS:
    vals = {lg: i18n.STRINGS[lg].get(k) for lg in ("vi", "en", "fr")}
    check(f"I {k}: du vi/en/fr, cung placeholder", all(vals.values())
          and len({tuple(sorted(_ph.findall(v))) for v in vals.values()}) == 1, vals)
check("I vi: khong dung chu 'app' (dung 'ung dung')",
      not any(re.search(r"\bapp\b", i18n.STRINGS["vi"][k], re.I) for k in KEYS))
check("I vi co dau (khong phai chuoi khong dau)",
      all(any(ch.isalpha() and ord(ch) > 0x7F for ch in i18n.STRINGS["vi"][k]) for k in KEYS), KEYS)

AR._WINREG = None
print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
