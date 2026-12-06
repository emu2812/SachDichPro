"""1.6.8 lean 6 (#45): "Tao goi bao loi" + ghi lai khi app bi TREO.

Hai phan, deu KHONG BAO GIO raise ra ngoai va KHONG tu gui gi di dau:

1. ``start_hang_watch(app)`` (gui.main, sau crash_guard.install):
   - ``faulthandler.enable`` vao ``<du lieu app>/diag/fatal.txt``: exe dong goi
     dang cua so (khong co stderr) chet cung trong thu vien C (MuPDF, onnx,
     Tesseract qua ctypes...) truoc day KHONG de lai dau vet nao.
   - Nhip tim tren luong giao dien (``after`` moi 1 s). Mot luong nen thay
     nhip dung qua ``HANG_S`` giay -> ghi ngan xep MOI luong vao
     ``diag/hang_<thoi gian>.txt`` (1 lan cho moi lan treo, giu toi da
     ``HANG_KEEP`` tep) + 1 dong log E-APP-04. Chi GHI, khong giet / khong doi
     gi trong app.

2. ``make_bundle(dest_path)`` (Tro giup > Tao goi bao loi): 1 tep zip gom
   nhat ky app (sachdich.log + .1), cac tep diag/, thong tin may (phien ban,
   he dieu hanh, RAM, CPU, Tesseract), cai dat CHI cac gia tri ngan khong phai
   duong dan, va loi bat ngo gan nhat (crash_guard). Moi duong dan chua ten
   nguoi dung (C:\\Users\\<ten>, %LOCALAPPDATA%...) bi thay bang "~"; ten dang
   nhap Windows bi thay bang "<user>". Truoc khi tra ve, QUET LAI tung tep
   trong zip: con dau vet nao -> bo tep do (ghi vao REMOVED.txt). Khong co
   chu cua sach: log cua app von chi ghi metadata (error_codes.log_event),
   khong dua vao lich su, bo nho dich, ban dich.
"""

from __future__ import annotations

import faulthandler
import io
import os
import platform
import re
import sys
import threading
import time
import zipfile

HANG_S = 60.0  # giao dien khong nhip qua chung nay giay -> coi la treo
BEAT_MS = 1000
CHECK_S = 5.0
HANG_KEEP = 5  # giu toi da bay nhieu tep hang_*.txt
LOG_TAIL_BYTES = 4 * 1024 * 1024  # moi tep log chi lay 4 MB cuoi
CODE_HANG = "E-APP-04"

_state = {"beat": 0.0, "started": False, "app": None, "dumped_for": None, "fatal_fh": None,
          "thread": None, "stop": False, "hangs": 0}
_lock = threading.Lock()


# ------------------------------------------------------------------ duong dan
def diag_dir():
    try:
        from . import config

        d = os.path.join(config.BASE_DIR, "diag")
        os.makedirs(d, exist_ok=True)
        return d
    except Exception:  # noqa: BLE001
        return None


def _note(where, e):
    try:
        from . import silent_log

        silent_log.note(where, e)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ an danh
def _user_names():
    out = set()
    for k in ("USERNAME", "USER", "LOGNAME"):
        v = os.environ.get(k)
        if v and len(v) >= 2:
            out.add(v)
    try:
        import getpass

        v = getpass.getuser()
        if v and len(v) >= 2:
            out.add(v)
    except Exception:  # noqa: BLE001
        pass
    for k in ("USERPROFILE",):
        v = os.environ.get(k)
        if v:
            b = os.path.basename(v.rstrip("\\/"))
            if len(b) >= 2:
                out.add(b)
    try:
        b = os.path.basename(os.path.expanduser("~").rstrip("\\/"))
        if len(b) >= 2 and b not in ("root",):
            out.add(b)
    except Exception:  # noqa: BLE001
        pass
    # ten qua chung (vd "Administrator", "user") van thay - an toan hon thieu
    return sorted(out, key=len, reverse=True)


def _home_dirs():
    out = []
    for v in (os.path.expanduser("~"), os.environ.get("USERPROFILE"), os.environ.get("LOCALAPPDATA"),
              os.environ.get("APPDATA"), os.environ.get("TEMP"), os.environ.get("TMP")):
        if v and len(v) > 3:
            out.append(v)
            out.append(v.replace("\\", "/"))
            out.append(v.replace("/", "\\"))
    return sorted(set(out), key=len, reverse=True)


_WIN_USER_RE = re.compile(r"[A-Za-z]:[\\/]+(?:Users|Documents and Settings)[\\/]+[^\\/\s'\"|]+", re.I)
_POSIX_HOME_RE = re.compile(r"/(?:home|Users)/[^/\s'\"|]+")
_UNC_RE = re.compile(r"\\\\[^\\\s]+\\[^\\\s]+")


def redact_text(s):
    """Thay duong dan ca nhan + ten dang nhap. Khong cat ngan (khac crash_guard.redact)."""
    try:
        s = str(s)
        for d in _home_dirs():
            s = s.replace(d, "~")
        s = _WIN_USER_RE.sub("~", s)
        s = _POSIX_HOME_RE.sub("~", s)
        s = _UNC_RE.sub("<mang>", s)
        for u in _user_names():
            s = re.sub(r"(?i)(?<![A-Za-z0-9])" + re.escape(u) + r"(?![A-Za-z0-9])", "<user>", s)
        return s
    except Exception:  # noqa: BLE001
        return ""


def leaks(text):
    """Danh sach dau vet con sot (rong = sach). Dung de quet lai zip."""
    out = []
    try:
        t = str(text)
        if _WIN_USER_RE.search(t):
            out.append("C:\\Users\\...")
        if _POSIX_HOME_RE.search(t):
            out.append("/home/...")
        for d in _home_dirs():
            if d and d in t:
                out.append("home-dir")
                break
        for u in _user_names():
            if re.search(r"(?i)(?<![A-Za-z0-9])" + re.escape(u) + r"(?![A-Za-z0-9])", t):
                out.append("user-name")
                break
    except Exception:  # noqa: BLE001
        out.append("scan-error")
    return out


# ------------------------------------------------------------------ thong tin may
def _ram():
    try:
        from .ocr_vlm import free_ram_bytes

        free = free_ram_bytes()
    except Exception:  # noqa: BLE001
        free = None
    total = None
    try:
        if sys.platform == "win32":
            import ctypes

            class _MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            m = _MS()
            m.dwLength = ctypes.sizeof(_MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                total = int(m.ullTotalPhys)
        else:
            with open("/proc/meminfo") as f:
                for ln in f:
                    if ln.startswith("MemTotal:"):
                        total = int(ln.split()[1]) * 1024
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle._ram", e)
    mb = lambda v: f"{v / 1048576:.0f} MB" if isinstance(v, (int, float)) and v else "?"  # noqa: E731
    return mb(total), mb(free)


def _tesseract_info(settings):
    try:
        from . import config

        p = config.find_tesseract(settings)
        if not p:
            return "khong tim thay"
        import subprocess

        r = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        first = ((r.stdout or r.stderr or "").splitlines() or ["?"])[0]
        return first.strip()[:80]
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle._tesseract_info", e)
        return "?"


_SAFE_STR = re.compile(r"^[\w .,:;+\-()=%#@]{0,40}$", re.U)
_DROP_KEY = re.compile(r"(?i)(ntfy|topic|token|key|secret|pass|cookie|session|auth|email|mail|"
                       r"dir|path|folder|file|recent|last_|history|glossary|never_translate|profile|url|host)")


def settings_summary(settings):
    """Cai dat CHI gom gia tri bool/so/chuoi ngan khong phai duong dan; bo khoa nhay cam."""
    out = {}
    try:
        for k in sorted(settings or {}):
            if _DROP_KEY.search(str(k)):
                continue
            v = settings[k]
            if isinstance(v, bool) or isinstance(v, (int, float)):
                out[k] = v
            elif isinstance(v, str) and _SAFE_STR.match(v) and "\\" not in v and "/" not in v:
                out[k] = v
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle.settings_summary", e)
    return out


def system_info(settings=None):
    from . import config

    tot, free = _ram()
    lines = [
        f"App: {getattr(config, 'APP_NAME', 'SachDich Pro')} {getattr(config, 'VERSION', '?')}",
        f"Dong goi (exe): {'co' if getattr(sys, 'frozen', False) else 'khong'}",
        f"He dieu hanh: {platform.system()} {platform.release()} {platform.version()} ({platform.machine()})",
        f"Python: {platform.python_version()}",
        f"CPU: {os.cpu_count()} luong",
        f"RAM: tong {tot}, trong luc tao goi {free}",
        f"Tesseract: {_tesseract_info(settings)}",
        f"Thoi diem tao goi: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"So lan treo giao dien da ghi trong phien nay: {_state['hangs']}",
    ]
    try:
        from . import crash_guard

        last = crash_guard._state.get("last")
        if last:
            lines.append(f"Loi bat ngo gan nhat: {last.get('code')} {last.get('etype')} tai "
                         f"{' <- '.join(reversed(last.get('frames') or []))}")
        sigs = crash_guard._state.get("sigs") or {}
        for sg, n in list(sigs.items())[:20]:
            lines.append(f"  loi lap: {sg} x{n}")
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle.system_info", e)
    lines.append("")
    lines.append("Cai dat (chi gia tri ngan, khong duong dan / kenh / tu dien):")
    for k, v in settings_summary(settings or {}).items():
        lines.append(f"  {k} = {v}")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ tao goi
def _read_tail(path, n=LOG_TAIL_BYTES):
    with open(path, "rb") as f:
        try:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
        except OSError:
            f.seek(0)
        data = f.read()
    return data.decode("utf-8", errors="replace")


def _unique(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 2
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def default_name():
    return time.strftime("SachDichPro-goi-bao-loi-%Y%m%d-%H%M.zip")


def make_bundle(dest_path, settings=None):
    """Tao zip. Tra dict {ok, path, files, removed, error}. Khong raise, KHONG ghi de tep co san."""
    res = {"ok": False, "path": None, "files": [], "removed": [], "error": ""}
    tmp = None
    try:
        from . import config

        members = []  # (ten trong zip, chu)
        members.append(("THONG_TIN_MAY.txt", system_info(settings)))
        for p in (config.LOG_PATH + ".1", config.LOG_PATH):
            if os.path.isfile(p):
                try:
                    members.append((os.path.basename(p), redact_text(_read_tail(p))))
                except Exception as e:  # noqa: BLE001
                    _note("crash_bundle.log", e)
        d = diag_dir()
        if d and os.path.isdir(d):
            for nm in sorted(os.listdir(d)):
                fp = os.path.join(d, nm)
                if os.path.isfile(fp) and nm.endswith(".txt"):
                    try:
                        members.append(("diag/" + nm, redact_text(_read_tail(fp, 1024 * 1024))))
                    except Exception as e:  # noqa: BLE001
                        _note("crash_bundle.diag", e)
        members.append(("DOC_TRUOC.txt", README_TEXT))
        clean = []
        for nm, txt in members:
            lk = leaks(txt)
            if lk:
                res["removed"].append(f"{nm}: {', '.join(sorted(set(lk)))}")
            else:
                clean.append((nm, txt))
        if res["removed"]:
            clean.append(("REMOVED.txt", "Tep bi bo vi con dau vet duong dan / ten nguoi dung:\n"
                          + "\n".join(n.split(":")[0] for n in res["removed"]) + "\n"))
        dest = _unique(os.path.abspath(dest_path))
        parent = os.path.dirname(dest)
        os.makedirs(parent, exist_ok=True)
        tmp = dest + ".part"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for nm, txt in clean:
                z.writestr(nm, txt.encode("utf-8"))
        # quet lai TU ZIP da ghi (khong tin bo nho)
        with zipfile.ZipFile(tmp) as z:
            for nm in z.namelist():
                if leaks(z.read(nm).decode("utf-8", errors="replace")):
                    raise RuntimeError("leak after write: " + nm)
            res["files"] = z.namelist()
        os.replace(tmp, dest)
        tmp = None
        res["ok"] = True
        res["path"] = dest
    except Exception as e:  # noqa: BLE001
        res["error"] = type(e).__name__
        _note("crash_bundle.make_bundle", e)
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return res


README_TEXT = (
    "Goi bao loi SachDich Pro\n"
    "- Tao tren may cua ban; app KHONG tu gui tep nay di dau.\n"
    "- Gom: nhat ky app (chi ten tep, trang, ma loi - khong co chu cua sach), thong tin may,\n"
    "  cai dat co ban, ngan xep khi app bi treo (neu co).\n"
    "- Duong dan chua ten nguoi dung da duoc thay bang ~ hoac <user>.\n"
)


# ------------------------------------------------------------------ canh treo
def _beat(app):
    if _state["stop"]:
        return
    _state["beat"] = time.monotonic()
    try:
        app.after(BEAT_MS, lambda: _beat(app))
    except Exception:  # noqa: BLE001 - cua so da dong
        _state["stop"] = True


def _prune(d):
    try:
        hs = sorted(n for n in os.listdir(d) if n.startswith("hang_") and n.endswith(".txt"))
        for n in hs[:-HANG_KEEP]:
            os.remove(os.path.join(d, n))
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle._prune", e)


def dump_hang(stalled_s):
    """Ghi ngan xep moi luong. Tra duong dan hoac None."""
    d = diag_dir()
    if not d:
        return None
    path = os.path.join(d, time.strftime("hang_%Y%m%d-%H%M%S.txt"))
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"Giao dien khong phan hoi {stalled_s:.0f} s (nguong {HANG_S:.0f} s)\n\n")
            f.flush()
            faulthandler.dump_traceback(file=f, all_threads=True)
        _state["hangs"] += 1
        _prune(d)
        try:
            from .error_codes import log_event

            log_event("WARNING", CODE_HANG, f"Giao dien khong phan hoi {stalled_s:.0f} s - da ghi ngan xep",
                      {"file": os.path.basename(path)})
        except Exception:  # noqa: BLE001
            pass
        return path
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle.dump_hang", e)
        return None


def _watch():
    while not _state["stop"]:
        time.sleep(CHECK_S)
        try:
            b = _state["beat"]
            if not b:
                continue
            stalled = time.monotonic() - b
            if stalled >= HANG_S:
                if _state["dumped_for"] != b:  # 1 lan cho moi lan treo
                    _state["dumped_for"] = b
                    dump_hang(stalled)
        except Exception as e:  # noqa: BLE001
            _note("crash_bundle._watch", e)


def start_hang_watch(app):
    """Bat faulthandler vao diag/fatal.txt + nhip tim + luong canh. Goi nhieu lan khong sao."""
    try:
        with _lock:
            _state["app"] = app
            _state["stop"] = False
            if not _state["fatal_fh"]:
                d = diag_dir()
                if d:
                    try:
                        fh = open(os.path.join(d, "fatal.txt"), "a", encoding="utf-8")
                        fh.write(time.strftime("\n--- phien %Y-%m-%d %H:%M:%S ---\n"))
                        fh.flush()
                        faulthandler.enable(file=fh, all_threads=True)
                        _state["fatal_fh"] = fh
                    except Exception as e:  # noqa: BLE001
                        _note("crash_bundle.faulthandler", e)
            _beat(app)
            if not _state["started"]:
                t = threading.Thread(target=_watch, name="sd-hang-watch", daemon=True)
                t.start()
                _state["thread"] = t
                _state["started"] = True
        return True
    except Exception as e:  # noqa: BLE001
        _note("crash_bundle.start_hang_watch", e)
        return False


def stop_hang_watch():
    _state["stop"] = True


def _reset_for_tests():
    _state.update({"beat": 0.0, "dumped_for": None, "hangs": 0, "stop": True})
