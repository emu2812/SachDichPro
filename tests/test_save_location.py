"""SAVE (v1.6.7, yeu cau user 2026-11-26 22:46-22:48): "Luu & mo ket qua".

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_save_location.py
        -> "PASSED n/m". Khong can mang (tripwire socket: moi ket noi that = FAIL).

L  logic thuan app/save_open.py + config (migration output_dir cu, settings
   khong doc duoc KHONG bi ghi de, ten khong trung (2)(3), thu muc chi doc /
   thieu cho / mat thu muc -> lui Documents\\SachDich, ban sao, Mo bang (trinh
   xem do qua registry gia), chuong trinh bi go, file bi xoa, duong dan dau).
O  Office: khong ghi de file goc, ghi nguyen tu (loi giua chung -> khong de file
   hong / file tam).
G  GUI App THAT + duong dich THAT (chi thay T._google_translate = Google gia):
   chon PDF -> Dich -> ban dich PDF giu bo cuc nam CANH FILE GOC + tu mo 1 lan,
   khong hop thoai nao; dich lai -> "(2)" (ban cu giu nguyen tung byte); dot
   nhieu thu muc; thu muc co dinh; thu muc chi doc -> lui + bao 1 dong; Hoi moi
   lan (Huy -> khong dich, 0 lan Google; chon -> hoi 1 lan cho ca dot); Khi
   dich xong mo thu muc / khong mo; Mo bang chuong trinh bi go; doi lua chon
   GIUA dot; xoa thu muc dich giua chung; file goc bi xoa giua chung; file goc
   chi doc; ban dich bi xoa truoc khi mo; Luu ban sao (khong vao danh sach nang
   cap); Office theo cung luat; cai dat luu qua khoi dong lai; nho thu muc
   nguon; dong tom tat tren the Ket qua; i18n du vi/en/fr.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # goc repo (khong gan cung duong dan may)

import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import stat  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from collections import namedtuple  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only"}, _f)

from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
from app import save_open as SO  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# chmod khong chan ghi khi: chay bang root (Linux) HOAC Windows (thuoc tinh chi doc
# cua THU MUC khong chan tao file) -> ca "thu muc chi doc" gia lap bang patch.
ROOT_RUN = os.name == "nt" or os.geteuid() == 0

# ---------------------------------------------------------------- tripwire mang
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
            self.release.wait(30)
        return "GG: " + text


_SO_OPEN_FOLDER = SO.open_folder
WW = {"w": World()}
OPENS = []  # (kieu, duong_dan) moi lan app "mo" (thay os.startfile/xdg-open)
DIALOGS = []  # moi hop thoai thong bao bat len
ASKDIR = {"ret": "", "n": 0}

_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].google(*a, **k)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(G, "open_path", lambda p: OPENS.append(("default", p)) or True),
    # Windows: mo thu muc = "explorer /select, <file>" -> ghi nhu mo thu muc chua file (cung
    # ket qua voi user), KHONG chay explorer that tren may test.
    patch.object(SO, "open_folder", lambda p, _popen=None, _default=None: _SO_OPEN_FOLDER(
        p, _popen=_popen or (lambda a, **k: OPENS.append(("default", os.path.dirname(a[-1])))), _default=_default)),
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


def _askdir(*a, **k):
    ASKDIR["n"] += 1
    return ASKDIR["ret"]


G.filedialog.askdirectory = _askdir


def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


G.pdf_page_text = _blocks_text

WORK = tempfile.mkdtemp(prefix="save ")
VN = os.path.join(WORK, "Tài liệu y khoa", "Nội khoa Harrison")
os.makedirs(VN)


def make_pdf(d, name, tag):
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    doc = fitz.open()
    for pg in range(2):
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
    a = G.App()
    a.update()
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi",
                       "save_location": "beside_source", "open_after": "file", "open_with": ""})
    a.settings.update(kw)
    config.apply_translate_mode(a.settings, "online_only")
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_save_summary()
    a._ms_missing_for_job = lambda: []
    a.files = []
    return a


def run(app, paths, timeout=120):
    WW["w"] = World()
    OPENS.clear()
    DIALOGS.clear()
    app.files = []
    app.add_paths(paths)
    app._start_job()
    ok = pump(app, lambda: all_done(app), timeout)
    pump(app, lambda: False, 0.3)
    return ok


def pdf_text(p):
    d = fitz.open(p)
    try:
        return "".join(pg.get_text() for pg in d)
    finally:
        d.close()


def close(app):
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass


# ====================================================================== L
print("== L: logic save_open ==")
s = {}
SO.migrate_settings(s, {})
check("L1 cai moi -> Cung thu muc file goc + Mo file", s["save_location"] == "beside_source" and s["open_after"] == "file")
s = {}
SO.migrate_settings(s, {"output_dir": config.EXPORTS_DIR})
check("L2 nang cap, output_dir = exports mac dinh -> canh file goc", s["save_location"] == "beside_source")
s = {}
SO.migrate_settings(s, {"output_dir": "D:\\Sách dịch"})
check("L3 nang cap, output_dir tu dat -> giu Thu muc co dinh", s["save_location"] == "fixed")
s = {}
SO.migrate_settings(s, {"output_dir": "D:\\X", "save_location": "ask"})
check("L4 da chon roi -> giu nguyen", s["save_location"] == "ask")
# settings khong doc duoc -> KHONG ghi de
with open(config.SETTINGS_PATH, encoding="utf-8") as fh:
    _good = fh.read()
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
    json.dump({"ui_lang": "vi", "output_dir": "D:\\Sách tự đặt"}, fh)
_bad = open(config.SETTINGS_PATH, encoding="utf-8").read()
import builtins  # noqa: E402

_bopen = builtins.open


def _locked_open(f, *a, **k):
    if os.path.abspath(str(f)) == os.path.abspath(config.SETTINGS_PATH):
        raise PermissionError(32, "file dang bi khoa (WinError 32 gia lap)")
    return _bopen(f, *a, **k)


with patch.object(builtins, "open", _locked_open), patch("time.sleep", lambda *_: None):
    _s = config.load_settings()
_s["save_location"] = "ask"
config.save_settings(_s)
check("L5 settings.json dang bi khoa -> 'chua biet', KHONG suy save_location, save KHONG ghi de",
      _s.get("_settings_unreadable") and "_migrated_save_location" not in _s
      and open(config.SETTINGS_PATH, encoding="utf-8").read() == _bad, repr(_s.get("_settings_unreadable")))
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
    fh.write(_good)
_s = config.load_settings()
_s.update({"save_location": "fixed", "output_dir": VN, "open_after": "folder", "open_with": "/x/y.exe"})
config.save_settings(_s)
_r = config.load_settings()
check("L6 luu qua khoi dong lai (save_location/output_dir/open_after/open_with)",
      (_r["save_location"], _r["output_dir"], _r["open_after"], _r["open_with"]) == ("fixed", VN, "folder", "/x/y.exe"))
check("L7 khoa _migrated_* khong bao gio xuong dia",
      "_migrated" not in open(config.SETTINGS_PATH, encoding="utf-8").read())
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
    fh.write(_good)

d1 = os.path.join(WORK, "uniq")
os.makedirs(d1)
p0 = os.path.join(d1, "Sách-vi.pdf")
open(p0, "wb").write(b"cu")
u1 = SO.unique_path(p0)
u2 = SO.unique_path(p0)
check("L8 ten trung -> (2), dang giu -> (3), file cu khong dong", u1.endswith("Sách-vi (2).pdf")
      and u2.endswith("Sách-vi (3).pdf") and open(p0, "rb").read() == b"cu", f"{u1} {u2}")
SO.release(u1)
SO.release(u2)
check("L9 check_dir duong dan dau tieng Viet (tao moi)", SO.check_dir(os.path.join(VN, "Bản dịch")) == (True, None))
ro = os.path.join(WORK, "chi doc")
os.makedirs(ro)
os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)
if ROOT_RUN:
    with patch.object(SO.tempfile, "mkstemp", side_effect=PermissionError("ro")):
        r_ro = SO.check_dir(ro)
else:
    r_ro = SO.check_dir(ro)
check("L10 thu muc chi doc -> readonly", r_ro == (False, "readonly"), repr(r_ro))
_fileblock = os.path.join(WORK, "la_file")
open(_fileblock, "w").write("x")
check("L11 thu muc khong tao duoc -> missing", SO.check_dir(os.path.join(_fileblock, "con"))[1] == "missing")
_DU = namedtuple("du", "total used free")
with patch.object(SO.shutil, "disk_usage", lambda d: _DU(10, 10, 1024)):
    check("L12 thieu cho trong -> space", SO.check_dir(VN, 50 * 1024 * 1024) == (False, "space"))
src_ro = os.path.join(WORK, "x.pdf")
_st = {"save_location": "fixed", "output_dir": ro}
if ROOT_RUN:
    _orig_check = SO.check_dir
    with patch.object(SO, "check_dir", lambda d, n=0: (False, "readonly") if d == ro else _orig_check(d, n)):
        dd, note = SO.resolve_dir(src_ro, _st)
else:
    dd, note = SO.resolve_dir(src_ro, _st)
check("L13 co dinh chi doc -> lui Documents\\SachDich + note (wanted/used/reason)",
      dd == SO.documents_dir() and note == {"wanted": ro, "used": SO.documents_dir(), "reason": "readonly"},
      f"{dd} {note}")
with patch.object(SO, "check_dir", lambda d, n=0: (False, "readonly")):
    dd, note = SO.resolve_dir(src_ro, _st)
check("L14 khong cho nao ghi duoc -> (None, note used=None)", dd is None and note["used"] is None)
_cp_src = os.path.join(VN, "Bản dịch-vi.pdf")
open(_cp_src, "wb").write(b"%PDF ban dich")
_cp_dir = os.path.join(WORK, "Ổ khác")
os.makedirs(_cp_dir)
c1 = SO.copy_to(_cp_src, os.path.join(_cp_dir, "Bản dịch-vi.pdf"))
c2 = SO.copy_to(_cp_src, os.path.join(_cp_dir, "Bản dịch-vi.pdf"))
check("L15 Luu ban sao: sao chep (goc con), trung ten -> (2), khong de .sdtmp",
      os.path.exists(_cp_src) and open(c1, "rb").read() == b"%PDF ban dich" and c2.endswith("(2).pdf")
      and not [f for f in os.listdir(_cp_dir) if f.endswith(".sdtmp")], f"{c1} {c2}")


class FakeReg:
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "HKCU", "HKLM"

    def __init__(self, m):
        self.m = m

    def OpenKey(self, hive, key):  # noqa: N802
        exe = key.rsplit("\\", 1)[-1]
        if (hive, exe) not in self.m:
            raise OSError("khong co")

        class _K:
            def __enter__(s):
                return (hive, exe)

            def __exit__(s, *a):
                return False

        self._last = (hive, exe)
        return _K()

    def QueryValueEx(self, k, name):  # noqa: N802
        return self.m[k], 1


_exist = {"C:/PF/Foxit/FoxitPDFReader.exe", "C:/PF/Google/Chrome/Application/chrome.exe"}
_vw = SO.detect_viewers(winreg=FakeReg({("HKLM", "FoxitPDFReader.exe"): '"C:/PF/Foxit/FoxitPDFReader.exe"',
                                         ("HKCU", "SumatraPDF.exe"): "C:/da_go/SumatraPDF.exe"}),
                        env={"ProgramFiles": "C:/PF"},
                        isfile=lambda p: p.replace("\\", "/") in _exist)
_names = [n for n, _p in _vw]
check("L16 do trinh xem: Foxit (App Paths, bo dau \"), Chrome (Program Files); Sumatra da go -> khong hien",
      _names == ["Foxit PDF Reader", "Google Chrome"], repr(_vw))
_pop = []
_dft = []
_exe = os.path.join(WORK, "viewer.exe")
open(_exe, "w").write("x")
check("L17 Mo bang chuong trinh con -> chay [exe, file]",
      SO.open_file(_cp_src, _exe, _popen=lambda a, **k: _pop.append(a), _default=_dft.append) == ("program", None)
      and _pop == [[_exe, os.path.abspath(_cp_src)]] and not _dft)
_pop.clear()
check("L18 chuong trinh bi go -> mo mac dinh + note program_missing",
      SO.open_file(_cp_src, "C:/da_go/x.exe", _popen=lambda a, **k: _pop.append(a), _default=_dft.append)
      == ("default", "program_missing") and _dft == [_cp_src] and not _pop)
try:
    SO.open_file(os.path.join(VN, "da_xoa.pdf"), "", _default=_dft.append)
    _fnf = False
except FileNotFoundError:
    _fnf = True
check("L19 ban dich bi xoa truoc khi mo -> FileNotFoundError (nguoi goi bao 1 dong)", _fnf)
_dft.clear()
with patch.object(SO, "IS_WIN", False):  # nhanh NGOAI Windows (nhanh Windows kiem ngay duoi)
    check("L20 Mo thu muc (ngoai Windows mo thu muc chua file)",
          _SO_OPEN_FOLDER(_cp_src, _default=_dft.append) == "folder" and _dft == [VN])
with patch.object(SO, "IS_WIN", True):
    _pop.clear()
    SO.open_folder(_cp_src, _popen=_pop.append, _default=_dft.append)
check("L21 Windows: explorer /select,<file> (chon san file)",
      _pop == [["explorer", "/select,", os.path.normpath(_cp_src)]], repr(_pop))
_pp, _ = SO.plan_output(os.path.join(VN, "Sách Harrison chương 12.pdf"), {"save_location": "beside_source"})
SO.release(_pp)
check("L22 ten ban dich dau tieng Viet canh goc", _pp == os.path.join(VN, "Sách Harrison chương 12-vi.pdf"), _pp)

# ====================================================================== O
print("== O: Office ==")
try:
    import docx  # noqa: F401

    from app import office as OF

    _dx = os.path.join(VN, "Đơn thuốc.docx")
    _d = docx.Document()
    _d.add_paragraph("Take two tablets daily.")
    _d.save(_dx)
    _h0 = sha(_dx)

    class _TR:
        def translate_text(self, t, *a, **k):
            return "VI " + t

        translate_paragraph = translate_text

    try:
        OF.translate_office(_dx, _dx, _TR(), {})
        _same = False
    except ValueError:
        _same = True
    check("O1 dich trung file goc -> tu choi, goc nguyen", _same and sha(_dx) == _h0)

    def _boom(*a, **k):
        open(a[1], "wb").write(b"do dang")
        raise RuntimeError("dut giua chung")

    _dst = os.path.join(VN, "Đơn thuốc-vi.docx")
    with patch.dict(OF._TRANSLATORS, {".docx": _boom}):
        try:
            OF.translate_office(_dx, _dst, _TR(), {})
        except RuntimeError:
            pass
    check("O2 loi giua chung -> khong de file hong / file tam",
          not os.path.exists(_dst) and not [f for f in os.listdir(VN) if ".sdtmp" in f], repr(os.listdir(VN)))
except ImportError as e:
    check("O* python-docx co san", False, repr(e))

# ====================================================================== G
print("== G: GUI that ==")
app = mk_app()
book = make_pdf(VN, "Sách Harrison chương 12.pdf", "G1")
h_book = sha(book)
ok = run(app, [book])
out1 = os.path.join(VN, "Sách Harrison chương 12-vi.pdf")
check("G1 chon PDF -> Dich -> xong", ok)
check("G1 ban dich PDF giu bo cuc nam CANH FILE GOC", os.path.isfile(out1), repr(os.listdir(VN)))
check("G1 noi dung la ban dich (co 'GG:')", os.path.isfile(out1) and "GG" in pdf_text(out1))
check("G1 TU MO dung 1 lan file ban dich", OPENS == [("default", out1)], repr(OPENS))
check("G1 luong mac dinh KHONG hop thoai nao", DIALOGS == [], repr(DIALOGS))
check("G1 thanh trang thai: Da luu va mo", app.status_var.get() == app.t("result_saved_opened", name=os.path.basename(out1)),
      app.status_var.get())
check("G1 file goc giu nguyen tung byte", sha(book) == h_book)
print(f"   (so lan goi Google gia ca dot 1 file 2 trang x 2 doan: {WW['w'].calls})")
G1_CALLS = WW["w"].calls
check("G1 nut Mo file / Mo thu muc dung file vua luu",
      app._output_path_for(book) == out1)
h_out1 = sha(out1)
ok = run(app, [book])
out2 = os.path.join(VN, "Sách Harrison chương 12-vi (2).pdf")
check("G2 dich lai -> ten moi (2), ban cu giu nguyen tung byte",
      ok and os.path.isfile(out2) and sha(out1) == h_out1 and OPENS == [("default", out2)], repr(OPENS))

# G3 dot nhieu thu muc
dA, dB = os.path.join(WORK, "Khoa A"), os.path.join(WORK, "Khoa B")
bA, bB = make_pdf(dA, "a.pdf", "G3a"), make_pdf(dB, "b.pdf", "G3b")
ok = run(app, [bA, bB])
check("G3 dot 2 thu muc: moi file luu canh file goc cua no",
      ok and os.path.isfile(os.path.join(dA, "a-vi.pdf")) and os.path.isfile(os.path.join(dB, "b-vi.pdf")))
check("G3 nhieu file -> mo 1 LAN (thu muc), khong bat hang loat",
      len(OPENS) == 1 and OPENS[0][1] in (dA, dB), repr(OPENS))

# G4 thu muc co dinh (dau + chua ton tai)
FX = os.path.join(WORK, "Bản dịch cố định", "Năm 2026")
app.settings.update({"save_location": "fixed", "output_dir": FX})
ok = run(app, [book])
check("G4 Thu muc co dinh (chua co -> tu tao)", ok and os.path.isfile(os.path.join(FX, "Sách Harrison chương 12-vi.pdf")),
      repr(os.listdir(FX) if os.path.isdir(FX) else None))

# G5 co dinh chi doc -> lui + bao 1 dong
app.settings.update({"save_location": "fixed", "output_dir": ro})
_orig_cd = SO.check_dir
with patch.object(SO, "check_dir", (lambda d, n=0: (False, "readonly") if d == ro else _orig_cd(d, n))
                  if ROOT_RUN else _orig_cd):
    WW["w"] = World()
    OPENS.clear()
    DIALOGS.clear()
    app.files = []
    app.add_paths([book])
    app._start_job()
    _st0 = app.status_var.get()
    ok = pump(app, lambda: all_done(app), 120)
_fb = os.path.join(SO.documents_dir(), "Sách Harrison chương 12-vi.pdf")
_logtxt = app.log_text.get("1.0", "end") if hasattr(app, "log_text") else ""
_want_msg = app.t("save_fallback", wanted=ro, why=app.t("save_why_readonly"), used=SO.documents_dir())
check("G5 thu muc chi doc -> tu lui Documents\\SachDich, van dich + tu mo",
      ok and os.path.isfile(_fb) and OPENS == [("default", _fb)], repr(OPENS))
check("G5 bao ro 1 dong: nhat ky + dong ket qua cuoi nhac lai ly do lui",
      _want_msg in _logtxt and _want_msg in app.status_var.get(), app.status_var.get())
check("G5 khong hop thoai chan", DIALOGS == [], repr(DIALOGS))

# G6 Hoi moi lan
app.settings.update({"save_location": "ask"})
ASKDIR.update(ret="", n=0)
WW["w"] = World()
app.files = []
app.add_paths([bA, bB])
app._start_job()
pump(app, lambda: False, 0.5)
check("G6 Hoi moi lan + Huy -> KHONG dich (0 lan Google), bao 1 dong",
      ASKDIR["n"] == 1 and WW["w"].calls == 0 and not (app.job_thread and app.job_thread.is_alive())
      and app.status_var.get() == app.t("save_ask_cancel"), f"{ASKDIR} {WW['w'].calls} {app.status_var.get()}")
AD = os.path.join(WORK, "Chọn lúc dịch")
os.makedirs(AD)
ASKDIR.update(ret=AD, n=0)
ok = run(app, [bA, bB])
check("G6 Hoi moi lan + chon -> hoi DUNG 1 lan cho ca dot, 2 file vao do",
      ok and ASKDIR["n"] == 1 and sorted(os.listdir(AD)) == ["a-vi.pdf", "b-vi.pdf"], f"{ASKDIR} {os.listdir(AD)}")

# G7 Khi dich xong: thu muc / khong mo
app.settings.update({"save_location": "beside_source", "open_after": "folder"})
ok = run(app, [book])
_o3 = os.path.join(VN, "Sách Harrison chương 12-vi (3).pdf")
check("G7 Khi xong = Mo thu muc -> mo thu muc 1 lan (Windows: explorer /select,)",
      ok and os.path.isfile(_o3) and OPENS == [("default", VN)]
      and app.status_var.get() == app.t("result_saved_folder", name=os.path.basename(_o3)), repr(OPENS))
app.settings.update({"open_after": "none"})
ok = run(app, [book])
_o4 = os.path.join(VN, "Sách Harrison chương 12-vi (4).pdf")
check("G7 Khi xong = Khong tu mo -> 0 lan mo, chi bao duong dan",
      ok and os.path.isfile(_o4) and OPENS == [] and app.status_var.get() == app.t("result_saved_only", path=_o4))

# G8 Mo bang chuong trinh bi go
app.settings.update({"open_after": "file", "open_with": os.path.join(WORK, "da_go", "SumatraPDF.exe")})
ok = run(app, [book])
_o5 = os.path.join(VN, "Sách Harrison chương 12-vi (5).pdf")
check("G8 chuong trinh 'Mo bang' bi go -> mo bang mac dinh + bao 1 dong",
      ok and OPENS == [("default", _o5)] and app.t("open_prog_missing") in app.status_var.get(), app.status_var.get())
app.settings["open_with"] = ""

# G9 doi lua chon GIUA dot -> ap cho file chua xuat
G9D = os.path.join(WORK, "Đổi giữa đợt")
WW["w"] = World()
WW["w"].hold_mark = "G9 p0k1"
b9 = make_pdf(os.path.join(WORK, "g9"), "g9.pdf", "G9")
OPENS.clear()
app.files = []
app.settings.update({"save_location": "beside_source"})
app.add_paths([b9])
app._start_job()
pump(app, WW["w"].hit.is_set, 60)
app.settings.update({"save_location": "fixed", "output_dir": G9D})
WW["w"].release.set()
ok = pump(app, lambda: all_done(app), 120)
check("G9 doi sang Thu muc co dinh GIUA dot -> ban dich vao thu muc moi",
      ok and os.path.isfile(os.path.join(G9D, "g9-vi.pdf")) and not os.path.exists(os.path.join(WORK, "g9", "g9-vi.pdf")))

# G10 xoa thu muc dich giua chung -> tao lai, van ghi (sach moi: chu moi,
# khong trung bo nho dich; nhan KHONG dang chu+so vi "G10" trung mau ma ICD-10
# -> bi che thanh token bao ve truoc khi toi Google)
b10 = make_pdf(os.path.join(WORK, "g10"), "g10.pdf", "Kmuoi")
WW["w"] = World()
WW["w"].hold_mark = "Kmuoi p0k1"
OPENS.clear()
app.files = []
app.add_paths([b10])
app._start_job()
_hit10 = pump(app, WW["w"].hit.is_set, 60)
shutil.rmtree(G9D)
WW["w"].release.set()
ok = pump(app, lambda: all_done(app), 120)
check("G10 thu muc dich bi xoa giua chung -> tu tao lai + ghi",
      _hit10 and ok and os.path.isfile(os.path.join(G9D, "g10-vi.pdf")), f"hit={_hit10}")

# G11 file goc bi xoa giua chung -> khong ghi, bao 1 dong, khong mo
b11 = make_pdf(os.path.join(WORK, "g11"), "g11.pdf", "Kmuoimot")
WW["w"] = World()
WW["w"].hold_mark = "Kmuoimot p1k1"
OPENS.clear()
app.settings.update({"save_location": "beside_source"})
app.files = []
app.add_paths([b11])
app._start_job()
_hit11 = pump(app, WW["w"].hit.is_set, 60)
os.remove(b11)
WW["w"].release.set()
ok = pump(app, lambda: all_done(app), 120)
check("G11 file goc bi xoa giua chung -> khong ghi gi, bao 1 dong, khong mo",
      ok and os.listdir(os.path.join(WORK, "g11")) == [] and OPENS == []
      and app.t("save_src_gone", name="g11.pdf") in app.log_text.get("1.0", "end"),
      f"hit={_hit11} {os.listdir(os.path.join(WORK, 'g11'))} {app.status_var.get()}")

# G12 file goc chi doc (gia lap "dang mo" o muc doc) -> van dich, goc nguyen
b12 = make_pdf(os.path.join(WORK, "g12"), "g12.pdf", "G12")
os.chmod(b12, stat.S_IRUSR)
h12 = sha(b12)
ok = run(app, [b12])
check("G12 file goc chi doc -> dich + luu canh goc, goc nguyen",
      ok and os.path.isfile(os.path.join(WORK, "g12", "g12-vi.pdf")) and sha(b12) == h12)
os.chmod(b12, stat.S_IRUSR | stat.S_IWUSR)

# G13 ban dich bi xoa truoc khi mo (bam Mo file)
app._output_paths[b12] = os.path.join(WORK, "g12", "g12-vi.pdf")
os.remove(app._output_paths[b12])
OPENS.clear()
app._selected_file = b12
r13 = app._open_result_file()
check("G13 ban dich bi xoa -> Mo file bao 1 dong, khong mo gi",
      r13 is False and OPENS == [] and app.status_var.get() == app.t("open_file_gone", name="g12-vi.pdf"),
      app.status_var.get())

# G14 Luu ban sao o cho khac (sao chep, khong vao danh sach nang cap)
app._selected_file = book
CPD = os.path.join(WORK, "USB sao lưu")
os.makedirs(CPD)
with patch.object(G.filedialog, "asksaveasfilename", lambda **k: os.path.join(CPD, k["initialfile"])):
    cp = app._save_copy()
_src5 = app._output_path_for(book)
_pend = ""
for _root, _ds, _fs in os.walk(config.BASE_DIR):
    for _fn in _fs:
        if _fn.endswith(".json"):
            try:
                _pend += open(os.path.join(_root, _fn), encoding="utf-8").read()
            except OSError:
                pass
check("G14 Luu ban sao: ban sao = ban da luu tung byte, ban goc van con",
      cp and os.path.isfile(cp) and os.path.isfile(_src5) and sha(cp) == sha(_src5), f"{cp} {_src5}")
check("G14 ban sao khong vao PendingUpgrades / settings (tru last_copy_dir)",
      cp and json.dumps(cp)[1:-1] not in _pend.replace(json.dumps(CPD)[1:-1] + '"', ""))
check("G14 nho thu muc luu ban sao", app.settings.get("last_copy_dir") == CPD)

# G15 Office theo cung luat (canh goc, khong ghi de, ten (2))
try:
    import docx  # noqa: F401

    dxd = os.path.join(WORK, "Văn bản")
    os.makedirs(dxd)
    dx = os.path.join(dxd, "Hướng dẫn.docx")
    _d = docx.Document()
    _d.add_paragraph("Wash hands before surgery.")
    _d.save(dx)
    open(os.path.join(dxd, "Hướng dẫn-vi.docx"), "wb").write(b"ban cu cua user")
    ok = run(app, [dx])
    _dxo = os.path.join(dxd, "Hướng dẫn-vi (2).docx")
    check("G15 DOCX -> luu canh goc, ten (2), ban cu cua user giu nguyen, tu mo",
          ok and os.path.isfile(_dxo) and open(os.path.join(dxd, "Hướng dẫn-vi.docx"), "rb").read() == b"ban cu cua user"
          and OPENS == [("default", _dxo)], f"{os.listdir(dxd)} {OPENS}")
    check("G15 khong vao thu muc exports noi bo",
          not [f for f in (os.listdir(config.EXPORTS_DIR) if os.path.isdir(config.EXPORTS_DIR) else []) if "Hướng" in f])
except ImportError:
    check("G15 python-docx", False)

# G16 nho thu muc nguon
with patch.object(G.filedialog, "askopenfilenames", lambda **k: (ASKDIR.__setitem__("init", k.get("initialdir")),
                                                                 (book,))[1]):
    app._add_pdf()
    app._add_pdf()
check("G16 hop chon file nguon mo o thu muc lan truoc + luu xuong dia",
      ASKDIR.get("init") == VN and config.load_settings().get("last_open_dir") == VN, repr(ASKDIR.get("init")))

# G17 Cai dat: nhom Luu & mo, luu qua khoi dong lai, tom tat tren the Ket qua
app._goto_save_settings()
pump(app, lambda: False, 0.2)
check("G17 nut Doi… mo Cai dat dung nhom Luu & mo", app.nb.select() == str(app.tab_settings)
      and app._save_section.winfo_ismapped())
app.save_loc_var.set("fixed")
app.outdir_entry.delete(0, "end")
app.outdir_entry.insert(0, FX)
app.open_after_combo.set(app.t("open_after_folder"))
app._save_settings()
pump(app, lambda: False, 0.2)
_disk = config.load_settings()
check("G17 luu: Thu muc co dinh + Mo thu muc xuong dia",
      (_disk["save_location"], _disk["output_dir"], _disk["open_after"]) == ("fixed", FX, "folder"),
      repr((_disk["save_location"], _disk["output_dir"], _disk["open_after"])))
close(app)
app = G.App()
app.update()
_sum = app._save_summary.cget("text")
check("G17 khoi dong lai: tom tat the Ket qua = Luu vao <thu muc> · Xong: mo thu muc",
      _sum == "· " + app.t("save_sum", where=app.t("save_sum_fixed", d=FX if len(FX) <= 44 else FX[:18] + "…" + FX[-24:]),
                             after=app.t("after_sum_folder")), _sum)
check("G17 radio Cai dat hien dung lua chon da luu", app.save_loc_var.get() == "fixed")
close(app)

# G18 su kien "done" KHONG den tu dot dich that -> khong ghi file nao
app = G.App()
app.update()
app.settings.update({"save_location": "beside_source", "open_after": "file", "translate_delay": 0,
                     "google_batch": False})
b18 = make_pdf(os.path.join(WORK, "g18"), "g18.pdf", "Kmuoitam")
app.files = []
app.add_paths([b18])
OPENS.clear()
app.job_queue.put(("done", None))
app._poll_queue()
pump(app, lambda: False, 0.5)
check("G18 'done' gia (khong co dot that) -> khong tu xuat, khong mo",
      os.listdir(os.path.join(WORK, "g18")) == ["g18.pdf"] and OPENS == [] and getattr(app, "_layout_thread", None) is None)

# G19 dang tu ghi ban dich dot truoc -> bam Dich dot moi bi hoan + bao 1 dong
app._ms_missing_for_job = lambda: []
config.apply_translate_mode(app.settings, "online_only")
app.translator.settings = app.settings
WW["w"] = World()
_ev19 = threading.Event()
app._layout_thread = threading.Thread(target=_ev19.wait, daemon=True)
app._layout_thread.start()
app._auto_export_pending = ["x"]
app._start_job()
pump(app, lambda: False, 0.3)
check("G19 dang ghi ban dich dot truoc -> dot moi chua chay, bao 1 dong",
      not (app.job_thread and app.job_thread.is_alive()) and WW["w"].calls == 0
      and app.status_var.get() == app.t("save_busy_prev"), app.status_var.get())
_ev19.set()
app._layout_thread = None
app._auto_export_pending = None

# G20 cau quan trong luc het dot (vd doan can kiem tra ky hieu) KHONG bi cau
# "Da luu va mo" de mat
app.layout_var.set(False)
app._job_ran = True
app._job_outputs = [b18]
OPENS.clear()
app.set_status("Hoàn thành 1/1 file · 1 đoạn cần kiểm tra ký hiệu y khoa")
app._after_job_outputs()
_st20 = app.status_var.get()
check("G20 het dot: cau 'can kiem tra' giu nguyen + noi them cau da mo",
      "1 đoạn cần kiểm tra ký hiệu y khoa" in _st20 and "g18.pdf" in _st20 and len(OPENS) == 1, _st20)
close(app)

# ====================================================================== P
print("== P: PDF co mat khau - hop thoai THAT (HARDEN G3) ==")
from app import pdf_password as PWM  # noqa: E402

PW_OK = "Mk-bí-mật-7781"
PW_BAD = "SaiMatKhau#4417"


def make_locked_pdf(d, name, tag):
    src = make_pdf(d, "_tmp_" + name, tag)
    doc = fitz.open(src)
    out = os.path.join(d, name)
    doc.save(out, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=PW_OK, owner_pw=PW_OK + "-o")
    doc.close()
    os.remove(src)
    return out


def drive_pw_dialog(app, answers, seen):
    """Hop mat khau chay vong lap rieng (wait_window) -> dien tu BEN TRONG vong do."""
    def _tick():
        if getattr(app, "_destroying", False):
            return
        for w in app.winfo_children():
            if isinstance(w, G.tk.Toplevel) and w.winfo_exists() and w.title() == app.t("dlg_pw_title"):
                if id(w) in seen["ids"]:
                    continue
                seen["ids"].add(id(w))
                seen["n"] += 1
                ans = answers[min(seen["n"], len(answers)) - 1]
                ents = [c for c in w.winfo_children() if isinstance(c, G.ttk.Entry)]
                seen["masked"].append(bool(ents) and ents[0].cget("show") == "•")
                btns = []
                for c in w.winfo_children():
                    btns += [b for b in c.winfo_children() if isinstance(b, G.ttk.Button)]
                if ans is None:
                    next(b for b in btns if b.cget("text") == app.t("dlg_pw_skip")).invoke()
                else:
                    ents[0].delete(0, "end")
                    ents[0].insert(0, ans)
                    next(b for b in btns if b.cget("text") == app.t("dlg_pw_open")).invoke()
        app.after(80, _tick)
    app.after(80, _tick)


app = mk_app()
PD = os.path.join(WORK, "P mật khẩu")
pA = make_pdf(PD, "pa.pdf", "Pmot")
pL = make_locked_pdf(PD, "pkhoa.pdf", "Pkhoa")
pB = make_pdf(PD, "pb.pdf", "Pba")
seen = {"n": 0, "ids": set(), "masked": []}
drive_pw_dialog(app, [PW_BAD, PW_BAD, PW_BAD], seen)
ok = run(app, [pA, pL, pB], 180)
_logtxt = app.log_text.get("1.0", "end") if hasattr(app, "log_text") else ""
check("P1 sai mat khau 3 lan -> hop hien 3 lan, ky tu bi che",
      seen["n"] == 3 and all(seen["masked"]), str(seen))
check("P1 file khoa bi bo RIENG, 2 file con lai dich + luu xong",
      ok and os.path.isfile(os.path.join(PD, "pa-vi.pdf")) and os.path.isfile(os.path.join(PD, "pb-vi.pdf"))
      and not os.path.exists(os.path.join(PD, "pkhoa-vi.pdf")), str(sorted(os.listdir(PD))))
_leak = ""
for _root, _ds, _fs in os.walk(config.BASE_DIR):
    for _fn in _fs:
        try:
            _leak += open(os.path.join(_root, _fn), encoding="utf-8", errors="ignore").read()
        except OSError:
            pass
check("P1 mat khau KHONG nam trong bat ky file nao cua app (settings/log/paused_job...) + nhat ky",
      PW_BAD not in _leak and PW_BAD not in _logtxt and PW_OK not in _leak)
PWM.forget_all() if hasattr(PWM, "forget_all") else None
close(app)

app = mk_app()
seen = {"n": 0, "ids": set(), "masked": []}
drive_pw_dialog(app, [PW_OK], seen)
ok = run(app, [pL], 180)
_outL = os.path.join(PD, "pkhoa-vi.pdf")
_enc = None
if os.path.isfile(_outL):
    _d = PWM._raw_open(_outL)  # fitz.open da bi app moc (tu mo khoa file da dang ky) -> doc THO
    _enc = bool(_d.needs_pass)
    _d.close()
check("P2 dung mat khau -> dich xong, ban dich GIU mat khau (mac dinh), file goc nguyen",
      ok and seen["n"] == 1 and _enc is True and os.path.isfile(pL), f"n={seen['n']} enc={_enc}")
_leak = ""
for _root, _ds, _fs in os.walk(config.BASE_DIR):
    for _fn in _fs:
        try:
            _leak += open(os.path.join(_root, _fn), encoding="utf-8", errors="ignore").read()
        except OSError:
            pass
check("P2 mat khau dung KHONG bi ghi ra file nao cua app", PW_OK not in _leak)
close(app)

# ====================================================================== Q
print("== Q: duong dan dai + don file tam luc mo app (HARDEN G4/G5) ==")
from app import longpath as LPM  # noqa: E402
from app import save_open as SO  # noqa: E402

QD = os.path.join(WORK, "Q", ("Thư mục rất dài " * 8).rstrip())  # Windows bo dau cach cuoi ten thu muc
# Tao file mau bang duong \\?\ (PC user: LongPathsEnabled=0 -> makedirs thuong FileNotFoundError;
# day la buoc DUNG FILE MAU, khong phai duong cua app).
os.makedirs(LPM.extended(QD), exist_ok=True)
qsrc = os.path.join(QD, "Giáo trình nội khoa " * 6 + ".docx")
open(LPM.extended(qsrc), "wb").write(b"x")
qdst, qnote = SO.plan_output(qsrc, {"save_location": "beside_source"}, lang="vi", ext=".docx")
SO.release(qdst) if qdst else None

check("Q1 duong dan qua dai -> rut ten truoc khi ghi (moi dinh dang) + bao 1 dong ly do",
      qdst and LPM.u16len(qdst) <= LPM.OUTPUT_LIMIT and qdst.endswith(".docx")
      and qnote and qnote.get("reason") == "longpath", f"{qdst and LPM.u16len(qdst)} {qnote}")
QT = os.path.join(WORK, "Qtam")
os.makedirs(QT)
_old = time.time() - 600
for _n in (".bai-vi.pdf.tmp", "bai-vi.pdf.sdtmp", "bai-vi.sdtmp.docx", "bai.pdf", "bai-vi.pdf"):
    _p = os.path.join(QT, _n)
    open(_p, "wb").write(b"1234")
    os.utime(_p, (_old, _old))
_fresh = os.path.join(QT, ".dang-ghi-vi.pdf.tmp")
open(_fresh, "wb").write(b"1")
app = mk_app()
app.files = [os.path.join(QT, "bai.pdf")]
app._cleanup_job_temp(startup=True)
check("Q2 mo app: don file tam sot cu (>60 s) canh file nguon, KHONG dung file that / file dang ghi",
      sorted(os.listdir(QT)) == sorted([".dang-ghi-vi.pdf.tmp", "bai.pdf", "bai-vi.pdf"]), str(sorted(os.listdir(QT))))
close(app)

# ====================================================================== I
print("== I: i18n ==")
KEYS = [k for k in i18n.STRINGS["vi"] if k.startswith(("save_", "set_sec_save", "lbl_save_to", "hint_save",
                                                           "lbl_open_", "open_after_", "open_with_", "after_sum_",
                                                           "btn_save_c", "dlg_save_copy", "dlg_ask_outdir",
                                                           "dlg_choose_program", "ft_program", "result_saved_",
                                                           "open_prog_missing", "open_file_gone", "open_failed",
                                                           "log_auto_export", "save_busy_prev", "save_why_longpath"))]
_miss = [(lg, k) for lg in ("en", "fr") for k in KEYS if k not in i18n.STRINGS[lg]]
check(f"I1 {len(KEYS)} khoa SAVE du vi/en/fr", len(KEYS) >= 45 and not _miss, repr(_miss))


def _ph(x):
    return sorted(set(re.findall(r"{(\w+)}", x)))


_phbad = [k for k in KEYS for lg in ("en", "fr") if _ph(i18n.STRINGS["vi"][k]) != _ph(i18n.STRINGS[lg].get(k, ""))]
check("I2 cung tham so {..} giua 3 ngon ngu", not _phbad, repr(_phbad))
_novn = [k for k in KEYS if len(i18n.STRINGS["vi"][k]) > 6 and not re.search(r"[^\x00-\x7f]", i18n.STRINGS["vi"][k])]
check("I3 tieng Viet co dau", not _novn, repr(_novn))

check("NET: 0 ket noi mang that", NET_CALLS == [], repr(NET_CALLS))
print(f"G1_GOOGLE_CALLS={G1_CALLS}")
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
