"""Chi 1 ban SachDich Pro chay cung luc (GUARD G1, v1.6.7).

Van de (truoc GUARD): run.py ``_hold_app_mutex`` tao mutex cho Setup/Uninstall
nhung KHONG kiem ERROR_ALREADY_EXISTS (183) -> mo app 2 lan (hoac mo tay +
tu dich tiep sau khoi dong lai ``--resume``) = 2 ban cung
chay: ghi de settings.json / paused_job.json / bo nho dich, mo 2 cua so Google.

Cach lam:
- Khoa: Windows = mutex co ten (Local ``APP_MUTEX_NAME``; ban ``Global\\`` van
  duoc giu cho Inno Setup) - he dieu hanh tu xoa khi tien trinh chet, nen mutex
  bo lai sau crash KHONG chan mo app. Noi khac (Linux / bo test) = fcntl.flock
  tren ``instance.lock`` (cung tu nha khi tien trinh chet) + PID ghi trong
  ``instance.json`` duoc kiem con song.
- Kenh tin hieu: multiprocessing.connection - named pipe ``\\\\.\\pipe\\...``
  ten ngau nhien (Windows) / Unix socket (Linux). KHONG mo cong mang nao. Dia
  chi + MA BI MAT ngau nhien moi phien ghi vao ``instance.json`` trong thu muc
  du lieu cua user (quyen 0600). Moi tin la 1 khoi JSON (send_bytes) - khong
  dung pickle; ma sai -> bo qua.
- Ban thu 2: gui {"cmd": "activate", "files": [...]} -> ban dang chay hien cua
  so len (ke ca dang thu nho) + them file vao hang doi -> ban 2 thoat 0. ``--resume``
  (tu chay sau khoi dong lai) khi da co ban chay -> thoat 0, KHONG lam gi.
- Ban dang chay khong tra loi (dang tat / treo): doi toi WAIT_S giay (ban cu
  thoat -> ban moi thanh ban chinh); van khong -> hoi user (mo them cua so hay
  khong) - khong bao gio im lang khong mo.

API cho run.py / gui:
  ``inst = claim(argv)``  -> Instance (ban chinh) hoac None (da chuyen cho ban
                             dang chay -> caller thoat 0).
  ``serve(app)``         -> (gui.main, sau App()) nhan tin tren luong chinh Tk.
"""

from __future__ import annotations

import hmac
import json
import os
import queue
import secrets
import sys
import threading
import time

INFO_NAME = "instance.json"
LOCK_NAME = "instance.lock"
QUIET_FLAGS = ("--resume",)  # khoi dong nen: da co ban chay -> khong lam gi
WAIT_S = 15.0  # doi ban cu tra loi / thoat
CONNECT_TIMEOUT_S = 3.0
MAX_MSG = 1 << 20
# Ban chinh da qua STARTUP_GRACE_S ma giao dien chua goi serve() (vd gui.py thieu
# hook) -> KHONG nhan tin (khong nuot im file user keo vao): tra ok=false de ban 2
# doi roi hoi user, thay vi thoat ma khong co gi hien len.
STARTUP_GRACE_S = 180.0
ERROR_ALREADY_EXISTS = 183

_requests: queue.Queue = queue.Queue()
_state = {
    "instance": None,
    "app": None,
    "polling": False,
    "served": 0,
    "ready": False,
    "closing": False,
}


def _log(level, code, msg, ctx=None):
    try:
        from .error_codes import log_event

        log_event(level, code, msg, ctx)
    except BaseException:  # noqa: BLE001
        pass


def state_dir():
    """Thu muc chua instance.json/lock: CO DINH theo user (khong theo noi cai),
    de ban portable + ban cai cung thay nhau."""
    override = os.environ.get("SACHDICH_DATA_DIR", "").strip()
    if override:
        d = os.path.abspath(os.path.expanduser(override))
    elif sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        d = os.path.join(os.environ["LOCALAPPDATA"], "SachDichPro")
    else:
        from . import config

        d = config.BASE_DIR
    os.makedirs(d, exist_ok=True)
    return d


def pid_alive(pid):
    try:
        from .profile_lock import pid_alive as _pa

        return bool(_pa(pid))
    except BaseException:  # noqa: BLE001
        try:
            os.kill(int(pid), 0)
            return True
        except (OSError, ValueError, TypeError):
            return False


# ------------------------------------------------------------------ khoa he dieu hanh
class _WinLock:
    def __init__(self):
        import ctypes
        from ctypes import wintypes

        from .update import APP_MUTEX_NAME

        self._ct = ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._k32 = k32
        self._name = APP_MUTEX_NAME
        self._local = None
        self._global = None

    def try_acquire(self):
        """True = ban chinh. Mutex van duoc TAO o ca 2 truong hop (Inno can thay)."""
        if self._local:
            self._k32.CloseHandle(self._local)
            self._local = None
        # CI/PC wintest #1 (do that tren PC Windows): CreateMutexW tao mutex MOI thanh cong KHONG
        # xoa LastError; ctypes(use_last_error) nap lai ban sao rieng (183 tu vong truoc) truoc
        # moi lan goi -> ban cu da thoat ma ban moi van thay "ALREADY_EXISTS" mai -> doi het
        # WAIT_S roi hoi user (U16). Dat 0 truoc khi goi.
        self._ct.set_last_error(0)
        h = self._k32.CreateMutexW(None, False, self._name)
        err = self._ct.get_last_error()
        if not h:
            # Khong tao duoc mutex -> khong chan app mo (fail-open, ghi log).
            _log("WARNING", "I-INST-01", f"CreateMutexW loi {err} - bo qua kiem 1 ban")
            return True
        self._local = h
        primary = err != ERROR_ALREADY_EXISTS
        # Mutex Global\ (cho Inno thay app dang chay) CHI tao khi da la ban chinh. Truoc day ban DANG
        # CHO cung giu handle Global\ -> o phien 0 (dich vu/SSH/CI) Local == Global la CUNG 1 doi
        # tuong -> chinh no giu mutex song -> khong bao gio thanh ban chinh (do that tren PC).
        if primary and self._global is None:
            g = self._k32.CreateMutexW(None, False, "Global\\" + self._name)
            if g:
                self._global = g
        return primary

    def release(self):
        for attr in ("_local", "_global"):
            h = getattr(self, attr)
            if h:
                try:
                    self._k32.CloseHandle(h)
                except BaseException:  # noqa: BLE001
                    pass
                setattr(self, attr, None)


class _FileLock:
    def __init__(self, directory):
        self._path = os.path.join(directory, LOCK_NAME)
        self._fd = None

    def try_acquire(self):
        import fcntl

        if self._fd is None:
            self._fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        try:
            os.ftruncate(self._fd, 0)
            os.pwrite(self._fd, str(os.getpid()).encode(), 0)
        except OSError:
            pass
        return True

    def release(self):
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


def _make_lock(directory):
    if sys.platform == "win32":
        return _WinLock()
    return _FileLock(directory)


# ------------------------------------------------------------------ ban chinh: may chu
class Instance:
    def __init__(self, lock, directory):
        self.lock = lock
        self.dir = directory
        self.token = secrets.token_hex(32)
        self.listener = None
        self.address = None
        self.family = None
        self._thread = None
        self._closed = False
        self.created = time.monotonic()

    def start_server(self):
        from multiprocessing.connection import Listener

        self.family = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
        self.listener = Listener(address=None, family=self.family)
        self.address = self.listener.address
        info = {
            "pid": os.getpid(),
            "family": self.family,
            "address": self.address,
            "token": self.token,
            "started": time.time(),
        }
        path = os.path.join(self.dir, INFO_NAME)
        tmp = path + f".{os.getpid()}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(info, fh)
        os.replace(tmp, path)
        self._thread = threading.Thread(
            target=self._accept_loop, name="sachdich-instance", daemon=True
        )
        self._thread.start()
        return self

    def _accept_loop(self):
        while not self._closed:
            try:
                conn = self.listener.accept()
            except BaseException:  # noqa: BLE001
                if self._closed:
                    return
                time.sleep(0.2)
                continue
            threading.Thread(
                target=self._handle, args=(conn,), name="sachdich-instance-conn", daemon=True
            ).start()

    def _handle(self, conn):
        try:
            if not conn.poll(CONNECT_TIMEOUT_S):
                return
            raw = conn.recv_bytes(MAX_MSG)
            msg = json.loads(raw.decode("utf-8"))
            if not isinstance(msg, dict) or not hmac.compare_digest(
                str(msg.get("token", "")), self.token
            ):
                _log("WARNING", "I-INST-02", "Tin hieu mo app sai ma - bo qua")
                conn.send_bytes(b'{"ok": false}')
                return
            if not _accepting(self):
                # Dang dong cua so / giao dien khong nhan tin -> tu choi (ban 2 doi:
                # ban nay thoat thi ban 2 thanh ban chinh; khong thi hoi user).
                _log("WARNING", "I-INST-09", "Ban chinh chua/khong san sang nhan tin - tu choi")
                conn.send_bytes(b'{"ok": false, "busy": true}')
                return
            files = [f for f in (msg.get("files") or []) if isinstance(f, str)][:1000]
            req = {"cmd": str(msg.get("cmd") or "activate"), "files": files, "ts": time.time()}
            _requests.put(req)
            conn.send_bytes(json.dumps({"ok": True, "pid": os.getpid()}).encode("utf-8"))
        except BaseException:  # noqa: BLE001
            pass
        finally:
            try:
                conn.close()
            except BaseException:  # noqa: BLE001
                pass

    def close(self):
        self._closed = True
        try:
            path = os.path.join(self.dir, INFO_NAME)
            # Doc + DONG file roi moi xoa: Windows khong cho xoa file dang mo (WinError 32)
            # -> truoc day instance.json khong bao gio bi xoa khi dong app tren Windows.
            with open(path, encoding="utf-8") as fh:
                mine = json.load(fh).get("pid") == os.getpid()
            if mine:
                os.remove(path)
        except BaseException:  # noqa: BLE001
            pass
        try:
            if self.listener is not None:
                self.listener.close()
        except BaseException:  # noqa: BLE001
            pass
        self.lock.release()


def _accepting(inst):
    """Co nen nhan tin 'hien cua so / them file' khong (khong raise)."""
    try:
        if _state.get("closing") or getattr(inst, "_closed", False):
            # Ban chinh da close() (dang thoat): Windows - accept() dang cho van co the nhan 1
            # ket noi sau khi dong Listener -> tu choi de ban moi KHONG bi "da chuyen" vao app
            # sap tat (mat file user vua mo).
            return False
        if _state.get("ready"):
            return True
        # Giao dien dang khoi dong: tin vao hang doi, serve() se xu ly khi san sang.
        return time.monotonic() - inst.created < STARTUP_GRACE_S
    except BaseException:  # noqa: BLE001
        return True


# ------------------------------------------------------------------ ban thu 2: may khach
def _read_info(directory):
    try:
        with open(os.path.join(directory, INFO_NAME), encoding="utf-8") as fh:
            info = json.load(fh)
        if isinstance(info, dict) and info.get("address") and info.get("token"):
            return info
    except (OSError, ValueError):
        pass
    return None


def _allow_foreground(pid):
    """Windows: ban 2 (vua duoc user mo, co quyen dua cua so len truoc) cho ban
    chinh quyen SetForegroundWindow - neu khong cua so chi nhap nhay o taskbar."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))
    except BaseException:  # noqa: BLE001
        pass


def send_request(directory, files, cmd="activate", timeout=CONNECT_TIMEOUT_S):
    """Gui tin cho ban dang chay. True = da nhan (ok). Khong raise."""
    info = _read_info(directory)
    if not info or not pid_alive(info.get("pid")):
        return False
    box = {}

    def _talk():
        try:
            from multiprocessing.connection import Client

            conn = Client(info["address"], family=info.get("family"))
            try:
                conn.send_bytes(
                    json.dumps({"token": info["token"], "cmd": cmd, "files": files}).encode("utf-8")
                )
                if conn.poll(timeout):
                    rep = json.loads(conn.recv_bytes(MAX_MSG).decode("utf-8"))
                    box["ok"] = bool(rep.get("ok"))
            finally:
                conn.close()
        except BaseException as e:  # noqa: BLE001
            box["err"] = e

    _allow_foreground(info.get("pid"))
    t = threading.Thread(target=_talk, daemon=True)
    t.start()
    t.join(timeout + 2.0)
    return bool(box.get("ok"))


def _argv_files(argv):
    out = []
    for a in argv:
        if not a or a.startswith("-"):
            continue
        try:
            ap = os.path.abspath(a)
        except BaseException:  # noqa: BLE001
            continue
        if os.path.exists(ap):
            out.append(ap)
    return out


def _ask_open_anyway(directory):
    """Ban dang chay khong tra loi sau WAIT_S -> hoi user. Tra True = mo them."""
    lang = "vi"
    try:
        with open(os.path.join(directory, "settings.json"), encoding="utf-8") as fh:
            lang = json.load(fh).get("ui_lang") or "vi"
    except BaseException:  # noqa: BLE001
        pass
    try:
        from .warn_i18n import ui_text

        text = ui_text("instance_busy", lang)
    except BaseException:  # noqa: BLE001
        text = "SachDich Pro đang mở nhưng không trả lời. Mở thêm một cửa sổ mới?"
    if os.environ.get("SACHDICH_INSTANCE_BUSY_ANSWER") in ("yes", "no"):  # chi cho bo test
        return os.environ["SACHDICH_INSTANCE_BUSY_ANSWER"] == "yes"
    try:
        import tkinter
        import tkinter.messagebox as mb

        root = tkinter.Tk()
        root.withdraw()
        try:
            return bool(mb.askyesno("SachDich Pro", text, parent=root))
        finally:
            root.destroy()
    except BaseException:  # noqa: BLE001
        return True  # khong hoi duoc -> khong chan user mo app


def claim(argv=None, wait_s=None):
    """Goi o run.py TRUOC khi mo GUI. Tra Instance (ban chinh, may chu da chay)
    hoac None (da chuyen viec cho ban dang chay -> caller sys.exit(0)).
    Moi loi bat ngo -> tra Instance rong (khong bao gio chan app mo)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    quiet = any(a in QUIET_FLAGS for a in argv)
    wait_s = WAIT_S if wait_s is None else wait_s
    try:
        wait_s = float(os.environ.get("SACHDICH_INSTANCE_WAIT_S") or wait_s)  # chi cho bo test
    except ValueError:
        pass
    try:
        directory = state_dir()
        lock = _make_lock(directory)
    except BaseException as e:  # noqa: BLE001
        _log("WARNING", "I-INST-01", f"Khong kiem duoc 1 ban: {e!r}")
        return Instance(_NullLock(), None)
    files = _argv_files(argv)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            primary = lock.try_acquire()
        except BaseException as e:  # noqa: BLE001
            _log("WARNING", "I-INST-01", f"Khoa 1 ban loi: {e!r}")
            primary = True
        if primary:
            inst = Instance(lock, directory)
            try:
                inst.start_server()
            except BaseException as e:  # noqa: BLE001
                _log("WARNING", "I-INST-03", f"Khong mo duoc kenh nhan tin hieu: {e!r}")
            _state["instance"] = inst
            return inst
        if quiet:
            # --resume (tu chay sau khoi dong lai / hen gio) ma da co ban chay:
            # ban do tu xu ly dot dang do -> khong lam gi.
            _log("INFO", "I-INST-04", "Da co ban dang chay - bo qua lan khoi dong --resume")
            return None
        if send_request(directory, files):
            _log("INFO", "I-INST-05", f"Da chuyen cho ban dang chay ({len(files)} file)")
            return None
        if time.monotonic() >= deadline:
            break
        time.sleep(0.5)
    if _ask_open_anyway(directory):
        _log("WARNING", "I-INST-06", "Ban dang chay khong tra loi - user chon mo them cua so")
        return Instance(_NullLock(), directory)
    return None


class _NullLock:
    def try_acquire(self):
        return True

    def release(self):
        pass


# ------------------------------------------------------------------ ban chinh: luong chinh Tk
def _activate_window(app):
    try:
        app.deiconify()
        if str(app.state()) in ("iconic", "withdrawn"):
            app.state("normal")
        app.lift()
        app.attributes("-topmost", True)
        app.after(400, lambda: _safe_attr(app))
        app.focus_force()
    except BaseException:  # noqa: BLE001
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(app.winfo_id()) or app.winfo_id()
            ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        except BaseException:  # noqa: BLE001
            pass


def _safe_attr(app):
    try:
        app.attributes("-topmost", False)
    except BaseException:  # noqa: BLE001
        pass


def handle_request(app, req):
    """Tren luong chinh: hien cua so + them file (qua paths_from_argv: chi file
    ho tro con ton tai, thu muc duoc mo rong). Tra so file them duoc."""
    _activate_window(app)
    n = 0
    files = req.get("files") or []
    if files:
        try:
            from .gui import paths_from_argv

            paths = paths_from_argv(files)
            n = int(app.add_paths(paths) or 0)
        except BaseException as e:  # noqa: BLE001
            _log("ERROR", "I-INST-07", f"Them file tu lan mo thu 2 loi: {e!r}")
        if n:
            try:
                from .warn_i18n import ui_text

                msg = ui_text("instance_forwarded", getattr(app, "_lang", "vi") or "vi", n=n)
                app.log(msg)
                app.set_status(msg)
            except BaseException:  # noqa: BLE001
                pass
    _state["served"] += 1
    _log("INFO", "I-INST-08", f"Lan mo thu 2: da hien cua so, them {n}/{len(files)} file")
    return n


def serve(app, poll_ms=150):
    """Goi 1 lan tu gui.main sau ``App()``. Khong raise."""
    try:
        if _state["polling"] and _state.get("app") is app:
            return True
        _state["app"] = app
        _state["polling"] = True
        _state["ready"] = True
        _state["closing"] = False

        def _poll():
            if _state.get("app") is not app:
                return  # App cu da duoc thay
            try:
                while True:
                    try:
                        req = _requests.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        handle_request(app, req)
                    except BaseException:  # noqa: BLE001
                        pass
            finally:
                try:
                    if not getattr(app, "_destroying", False):
                        app.after(poll_ms, _poll)
                    else:
                        _state["polling"] = False
                        _state["ready"] = False
                        _state["closing"] = True
                except BaseException:  # noqa: BLE001
                    _state["polling"] = False
                    _state["ready"] = False
                    _state["closing"] = True

        app.after(poll_ms, _poll)
        return True
    except BaseException:  # noqa: BLE001
        return False
