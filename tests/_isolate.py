"""Cach ly bo test khoi may that (realfix C, 2026-11-25 - realpc D2/D3/D7/cp1252).

DUNG: dong DAU TIEN cua moi file test, TRUOC moi lenh ``import app...``::

    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _isolate  # noqa: E402,F401  (tu cach ly ngay khi import)

Khi import, module nay (mot lan / tien trinh):
  1. stdout/stderr -> UTF-8 (Windows cp1252 lam UnicodeEncodeError khi chuyen
     huong log).
  2. Tao thu muc tam MOI cho file test nay va tro SACHDICH_DATA_DIR, HOME,
     USERPROFILE, APPDATA, LOCALAPPDATA, XDG_CACHE_HOME, XDG_CONFIG_HOME,
     TEMP/TMP/TMPDIR vao do. Truoc day test chi dat HOME -> tren Windows app
     ghi vao %USERPROFILE%\\SachDichPro THAT cua nguoi dung (174 MB, co ca
     WebView2 profile va goi Argos 132,6 MB tai that).
  3. CHAN MANG ra ngoai: moi ket noi/phan giai ten toi dia chi KHONG phai
     loopback deu nem ``IsolatedNetworkError`` (lop con cua ConnectionError ->
     app xu ly nhu mat mang). Loopback (127.0.0.1 / ::1 / localhost) van
     duoc -> fake server, fake CDP, pipe noi bo van chay. Tien trinh con
     KHONG bi chan (chi nhan SACHDICH_TEST_ISOLATED=1 + thu muc tam) ->
     test chay tien trinh con phai tu dam bao khong ra mang.
  4. Tien trinh con (env SACHDICH_TEST_ROOT thua ke) dung chung thu muc.
  5. Neu ``app.config`` DA duoc import truoc -> RuntimeError (BASE_DIR da
     tro vao ho so that, cach ly vo nghia).

API:
  DATA_DIR, ROOT                 - thu muc du lieu app / goc tam cua file test.
  allow_network()                - context manager: tam mo mang that (chi cho
                                   test co chu dich dung mang that).
  network_blocked() -> bool
  use_real_models(path=None)     - cho phep doc (chi doc) mo hinh offline da
                                   co tren may dev: path hoac
                                   $SACHDICH_TEST_MODELS hoac ~/SachDichPro/
                                   offline_models THAT (tinh truoc khi doi HOME).
                                   Dat SACHDICH_OFFLINE_MODELS. Tra ve path/None.
  find_test_font(bold=False)     - font TTF co dau tieng Viet: DejaVu (Linux),
                                   C:\\Windows\\Fonts\\arial.ttf (Windows), font
                                   goi kem app; None neu khong co.
  open_handles(path) -> list     - cac fd/handle TIEN TRINH NAY dang mo toi
                                   path (hoac file con cua thu muc path).
                                   Linux: /proc/self/fd; khac: psutil.
  utf8_stdio()                   - (da goi khi import) cau hinh lai stdout.
  cleanup_report()               - goi tu atexit: xoa ROOT; KHONG nuot loi -
                                   neu con file bi khoa in "[ISOLATE] LEAK ...".
"""

import atexit
import contextlib
import os
import shutil
import socket
import sys
import tempfile

_REAL_HOME = os.path.expanduser("~")
REAL_HOME = _REAL_HOME
_REAL_DEV_MODELS = os.path.join(_REAL_HOME, "SachDichPro", "offline_models")


def real_path(p):
    """expanduser theo HOME THAT (truoc khi cach ly) - cho tai nguyen dev chi
    doc nhu ~/workspace/winfonts, ~/workspace/tess55 (khong ghi vao do)."""
    if p == "~" or p.startswith("~/") or p.startswith("~\\"):
        return os.path.join(_REAL_HOME, p[2:]) if len(p) > 1 else _REAL_HOME
    return p


def utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


utf8_stdio()

if "app.config" in sys.modules and not os.environ.get("SACHDICH_DATA_DIR"):
    raise RuntimeError(
        "tests/_isolate.py phai duoc import TRUOC app.config "
        "(BASE_DIR da tro vao thu muc du lieu that)"
    )

_tag = os.path.splitext(os.path.basename(sys.argv[0] or "test"))[0] or "test"
# Tien trinh con cua mot test da cach ly (vd tests/vi_lock_owner.py) dung
# CHUNG thu muc cua cha, khong tao goc moi va khong xoa khi thoat.
_INHERITED = bool(
    os.environ.get("SACHDICH_TEST_ISOLATED") and os.environ.get("SACHDICH_TEST_ROOT")
)
if _INHERITED:
    ROOT = os.environ["SACHDICH_TEST_ROOT"]
else:
    ROOT = tempfile.mkdtemp(prefix=f"sachdich_{_tag}_")
DATA_DIR = os.path.join(ROOT, "data")
_HOME = os.path.join(ROOT, "home")
_TMP = os.path.join(ROOT, "tmp")
for _d in (DATA_DIR, _HOME, _TMP):
    os.makedirs(_d, exist_ok=True)

_ENV = {
    "SACHDICH_DATA_DIR": DATA_DIR,
    "SACHDICH_TEST_ISOLATED": "1",
    "SACHDICH_TEST_ROOT": ROOT,
    "HOME": _HOME,
    "USERPROFILE": _HOME,
    "APPDATA": os.path.join(_HOME, "AppData", "Roaming"),
    "LOCALAPPDATA": os.path.join(_HOME, "AppData", "Local"),
    "XDG_CACHE_HOME": os.path.join(_HOME, ".cache"),
    "XDG_CONFIG_HOME": os.path.join(_HOME, ".config"),
    "XDG_DATA_HOME": os.path.join(_HOME, ".local", "share"),
    "TEMP": _TMP,
    "TMP": _TMP,
    "TMPDIR": _TMP,
}
for _k, _v in _ENV.items():
    os.environ[_k] = _v
for _k in ("APPDATA", "LOCALAPPDATA"):
    os.makedirs(os.environ[_k], exist_ok=True)
tempfile.tempdir = None  # gettempdir() doc lai TMPDIR/TEMP
os.environ.pop("SACHDICH_OFFLINE_MODELS", None)
# 1.6.8 B1: bo test cu (truoc Lens) khong bi Google Lens chen canh bao "mat mang"/nhip 4 s vao ket qua;
# tests/test_lens_reader.py xoa bien nay de thu Lens THAT (van duoi tripwire chan mang).
os.environ["SACHDICH_TEST_NO_LENS"] = "1"
# 1.6.8: huong dan lan dau khong tu bat len trong bo test cu (test rieng: test_first_guide.py)
os.environ["SACHDICH_TEST_NO_FIRST_GUIDE"] = "1"


# ---------------------------------------------------------------- chan mang
class IsolatedNetworkError(ConnectionError):
    """Ket noi ra ngoai bi bo test chan (khong bao gio co trong app that)."""


_LOOPBACK_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", ""}
_state = {"blocked": True}
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_getaddrinfo = socket.getaddrinfo


def _is_loopback(host):
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    h = str(host).strip("[]").lower()
    if h in _LOOPBACK_NAMES:
        return True
    if h.startswith("127.") or h in ("::1", "0:0:0:0:0:0:0:1", "0.0.0.0", "::"):
        return True
    return h.startswith("::ffff:127.")


def _check_addr(sock, address):
    if not _state["blocked"]:
        return
    fam = getattr(sock, "family", None)
    if fam not in (socket.AF_INET, socket.AF_INET6):
        return  # AF_UNIX / socketpair noi bo
    host = address[0] if isinstance(address, tuple) and address else address
    if not _is_loopback(host):
        raise IsolatedNetworkError(f"test isolation: network blocked ({host})")


def _connect(self, address):
    _check_addr(self, address)
    return _orig_connect(self, address)


def _connect_ex(self, address):
    _check_addr(self, address)
    return _orig_connect_ex(self, address)


def _getaddrinfo(host, *args, **kwargs):
    if _state["blocked"] and not _is_loopback(host):
        raise IsolatedNetworkError(f"test isolation: DNS blocked ({host})")
    return _orig_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _connect
socket.socket.connect_ex = _connect_ex
socket.getaddrinfo = _getaddrinfo


def network_blocked():
    return _state["blocked"]


@contextlib.contextmanager
def allow_network():
    old = _state["blocked"]
    _state["blocked"] = False
    try:
        yield
    finally:
        _state["blocked"] = old


# ---------------------------------------------------------------- mo hinh
def use_real_models(path=None):
    cand = path or os.environ.get("SACHDICH_TEST_MODELS") or _REAL_DEV_MODELS
    if cand and os.path.isdir(cand):
        os.environ["SACHDICH_OFFLINE_MODELS"] = cand
        return cand
    return None


# ---------------------------------------------------------------- font
_FONT_TABLE = {
    # kind: (Linux, ten file trong %WINDIR%\\Fonts)
    ("sans", False): (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"],
        ["arial.ttf", "segoeui.ttf"],
    ),
    ("sans", True): (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
        ["arialbd.ttf", "segoeuib.ttf"],
    ),
    ("serif", False): (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"],
        ["times.ttf", "georgia.ttf"],
    ),
    ("serif", True): (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"],
        ["timesbd.ttf"],
    ),
    ("mono", False): (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"],
        ["cour.ttf", "consola.ttf"],
    ),
    ("cjk_sans", False): (
        ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"],
        ["msyh.ttc", "msyh.ttf", "simsun.ttc", "msgothic.ttc"],
    ),
    ("cjk_serif", False): (
        ["/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"],
        ["simsun.ttc", "msyh.ttc", "msmincho.ttc"],
    ),
}


def find_test_font(kind="sans", bold=False):
    """Duong dan font TTF/TTC that tren may dang chay (realpc D3: test
    truoc day ghi cung /usr/share/fonts/... -> vo tren Windows).
    kind: sans | serif | mono | cjk_sans | cjk_serif. None neu khong co."""
    if isinstance(kind, bool):  # goi cu find_test_font(True)
        kind, bold = "sans", kind
    linux, win = _FONT_TABLE.get((kind, bold)) or _FONT_TABLE[(kind, False)]
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    cands = list(linux) if os.name != "nt" else []
    cands += [os.path.join(windir, "Fonts", n) for n in win]
    if os.name == "nt":
        local = os.path.join(_REAL_HOME, "AppData", "Local", "Microsoft", "Windows", "Fonts")
        cands += [os.path.join(local, n) for n in win]
    else:
        cands += [os.path.join(_REAL_HOME, "workspace", "winfonts", n) for n in win]
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def _apply_font_sim():
    """SACHDICH_TEST_FONT_SIM=win (chi tren Linux): CHI dung font Windows trong
    ~/workspace/winfonts -> chay thu bo test voi font nhu Windows."""
    if os.environ.get("SACHDICH_TEST_FONT_SIM", "").lower() != "win" or os.name == "nt":
        return
    global find_test_font
    _orig = find_test_font

    def _win_only(kind="sans", bold=False):
        if isinstance(kind, bool):
            kind, bold = "sans", kind
        _linux, win = _FONT_TABLE.get((kind, bold)) or _FONT_TABLE[(kind, False)]
        for n in win:
            p = os.path.join(_REAL_HOME, "workspace", "winfonts", n)
            if os.path.isfile(p):
                return p
        return _orig(kind, bold) if kind.startswith("cjk") else None

    find_test_font = _win_only


_apply_font_sim()


# ---------------------------------------------------------------- handle
def open_handles(path):
    target = os.path.realpath(path)
    is_dir = os.path.isdir(target)
    found = []

    def match(p):
        try:
            rp = os.path.realpath(p)
        except Exception:
            return False
        if os.name == "nt":
            rp, tp = rp.lower(), target.lower()
        else:
            tp = target
        return rp == tp or (is_dir and rp.startswith(tp.rstrip(os.sep) + os.sep))

    fd_dir = "/proc/self/fd"
    if os.path.isdir(fd_dir):
        for fd in os.listdir(fd_dir):
            try:
                link = os.readlink(os.path.join(fd_dir, fd))
            except OSError:
                continue
            if match(link):
                found.append(link)
        return found
    try:
        import psutil

        for f in psutil.Process().open_files():
            if match(f.path):
                found.append(f.path)
        return found
    except Exception:
        pass
    # Windows khong co psutil: file dang mo (sqlite, zip...) KHONG doi ten
    # duoc (WinError 32) -> thu doi ten qua lai.
    paths = []
    if is_dir:
        for dp, _dn, fns in os.walk(target):
            paths.extend(os.path.join(dp, fn) for fn in fns)
    elif os.path.isfile(target):
        paths.append(target)
    for p in paths:
        probe = p + ".handle-probe"
        try:
            os.rename(p, probe)
            os.rename(probe, p)
        except OSError:
            found.append(p)
    return found


# ---------------------------------------------------------------- don dep
LEAKS = []
_CLOSABLE_DB_CLASSES = ("TranslationMemory", "VocabDB")


def close_dbs_under(path):
    """Dong cac TranslationMemory/VocabDB (do TEST tao) co file nam trong
    path. Tra ve so doi tuong da dong. Chi dong qua close() cong khai."""
    import gc

    base = os.path.realpath(path)
    n = 0
    for obj in gc.get_objects():
        try:
            if type(obj).__name__ not in _CLOSABLE_DB_CLASSES:
                continue
            p = getattr(obj, "db_path", None)
            if not p or not os.path.realpath(str(p)).startswith(base + os.sep):
                continue
            close = getattr(obj, "close", None)
            if close is not None:
                close()
                n += 1
        except Exception:
            continue
    return n


@contextlib.contextmanager
def tempdir(prefix="t"):
    """Thay tempfile.TemporaryDirectory(): khi thoat dong DB do test tao
    trong do, roi KIEM handle con mo (Linux cung bat duoc rò ri ma Windows se
    bao WinError 32) va xoa KHONG nuot loi. Ro ri -> ghi vao LEAKS + in
    '[ISOLATE] LEAK'."""
    d = tempfile.mkdtemp(prefix=prefix + "_")
    try:
        yield d
    finally:
        close_dbs_under(d)
        left = open_handles(d)
        if left:
            LEAKS.extend(left)
            print(f"[ISOLATE] LEAK handle con mo: {left}", file=sys.stderr)
        shutil.rmtree(d)


def cleanup_report():
    _state["blocked"] = False
    if _INHERITED:
        return
    if LEAKS:
        try:
            print(f"[ISOLATE] TONG LEAK: {len(LEAKS)} handle", file=sys.stderr)
        except Exception:
            pass
    try:
        shutil.rmtree(ROOT)
    except Exception as exc:  # KHONG nuot: bao ro file con bi khoa
        try:
            print(f"[ISOLATE] LEAK: khong xoa duoc {ROOT}: {exc!r}", file=sys.stderr)
        except Exception:
            pass


atexit.register(cleanup_report)


# realfix B (realpc D1/D10): chan ca DUONG TRINH DUYET (worker WebView2 / Chrome
# CDP that) - socket bi chan o tren khong chan duoc tien trinh con. Import
# SAU khi da cach ly du lieu + mang; moi file test import _isolate deu kin ca hai.
_iso_here = os.path.dirname(os.path.abspath(__file__))
if _iso_here not in sys.path:
    sys.path.insert(0, _iso_here)
import _no_browser  # noqa: E402,F401

NO_BROWSER = _no_browser
