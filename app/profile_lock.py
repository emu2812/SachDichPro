# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
#
# Source: pdf2zh/installed_browser.py - class ProfileLock (lines 129-156) and
# its use in InstalledBrowserWindow.start/close (one process owns the app's
# browser profile; the lock is an OS lock - msvcrt.locking on Windows,
# fcntl.flock elsewhere - so it is released by the OS when the owner dies).
# Licensed under the GNU Affero General Public License v3.0; see LICENSE and
# THIRD_PARTY_NOTICES.md.
#
# SachDich Pro changes:
# - Lock file name ``sachdich.lock``; the owner's PID (+ start time) is written
#   AFTER the locked byte (byte 0 holds the Windows lock, the PID lives from
#   byte 1, which other processes may read while the lock is held) so a busy
#   profile can say who holds it, and a lock file left by a dead process is
#   reported as "stale lock recovered" when it is taken over.
# - ``ProfileBusyError`` (a GoogleBrowserUnavailableError) instead of VI's
#   BrowserConnectionError("AppBrowserProfileBusy").
# - ``try_acquire`` returns None instead of raising so the caller can ATTACH to
#   the browser the owner already runs (DevToolsActivePort) or wait; VI's app
#   simply refused. A second SachDich instance therefore never launches a
#   second browser on the same profile (which would corrupt / fail to lock it).
# - Explicit LK_UNLCK on Windows before closing (closing alone may release the
#   region late).
"""Single owner of the app's dedicated browser profile (port of VI ProfileLock)."""

from __future__ import annotations

import os
import sys
import time

from .error_codes import log_event
from .google_browser import GoogleBrowserUnavailableError

LOCK_NAME = "sachdich.lock"


class ProfileBusyError(GoogleBrowserUnavailableError):
    """Another live SachDich instance owns this browser profile."""


def _k32_process_api():
    """MINORFIX-C A12: kernel32 RIENG voi argtypes/restype khai bao (HANDLE
    64 bit khong bi cat ve c_int; khong dung chung ctypes.windll.kernel32)."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    return k32


def pid_alive(pid) -> bool:
    """True if a process with this PID exists (best effort, never raises)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = _k32_process_api()
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return False
            try:
                code = wintypes.DWORD()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == 259  # STILL_ACTIVE
                return True
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    # GWIN: Linux - tien trinh da thoat nhung chua duoc don (zombie, trang thai
    # Z/X) KHONG con song (os.kill(pid, 0) van thanh cong voi zombie).
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            st = f.read().rsplit(b") ", 1)[1][:1]
        if st in (b"Z", b"X"):
            return False
    except (OSError, IndexError):
        pass
    return True


def read_owner(directory, lock_name=LOCK_NAME):
    """(pid, started_at) recorded in the lock file, or None."""
    path = os.path.join(str(directory), lock_name or LOCK_NAME)
    try:
        with open(path, "rb") as f:
            f.seek(1)
            raw = f.read(200).decode("ascii", "ignore").split()
        if not raw:
            return None
        pid = int(raw[0])
        started = float(raw[1]) if len(raw) > 1 else 0.0
        return pid, started
    except (OSError, ValueError):
        return None


class ProfileLock:
    def __init__(self, directory, lock_name=LOCK_NAME) -> None:
        # GWIN: ``lock_name`` - khoa rieng cho worker "Cua so rieng cua phan
        # mem" (app_window_worker.lock) trong thu muc ho so WebView2, khong
        # dung chung file khoa voi ho so trinh duyet that.
        self.file = None
        self.directory = str(directory)
        self.lock_name = lock_name or LOCK_NAME
        self.stale_pid = None
        os.makedirs(self.directory, exist_ok=True)
        previous = read_owner(self.directory, self.lock_name)
        handle = open(os.path.join(self.directory, self.lock_name), "a+b")
        try:
            handle.seek(0)
            if sys.platform == "win32":
                import msvcrt

                if not handle.read(1):
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            owner = read_owner(self.directory, self.lock_name)
            raise ProfileBusyError(
                "Hồ sơ trình duyệt của app đang được một cửa sổ Sách Dịch Pro khác dùng"
                + (f" (PID {owner[0]})" if owner else "")
            ) from None
        self.file = handle
        # SachDich: record the owner after the locked byte.
        try:
            if previous and previous[0] != os.getpid():
                # The OS lock was free although a PID was recorded: its owner
                # died (crash / killed) - the lock is recovered, not shared.
                self.stale_pid = previous[0]
            # 'a+b' always appends; rewrite the tail through a second handle
            # (the locked byte 0 is never touched; it exists - see above on
            # Windows, and is written here as '0' on POSIX).
            with open(os.path.join(self.directory, self.lock_name), "r+b") as w:
                if sys.platform != "win32":
                    w.seek(0)
                    w.write(b"0")
                w.seek(1)
                w.write(f"{os.getpid()} {time.time():.0f}\n".encode("ascii"))
                w.truncate()
        except OSError:
            pass
        if self.stale_pid is not None:
            try:
                log_event(
                    "INFO",
                    "E-VERIFY-02",
                    "Khóa hồ sơ trình duyệt cũ (tiến trình đã thoát) - đã lấy lại",
                    {"stale_pid": self.stale_pid, "alive": pid_alive(self.stale_pid)},
                )
            except Exception:  # noqa: BLE001
                pass

    # R2 (realpc2 logs3/lockdiag.log): Windows nha khoa vung byte
    # (msvcrt.locking/LockFileEx) cua tien trinh bi kill BAT DONG BO - chu
    # da chet nhung lan thu NGAY van bao ban, lan sau (<0.1 s) lay duoc.
    # -> Khi PID ghi trong file khoa DA CHET thi thu lai toi ~2 s. Chu con
    # song (hoac PID khong doc duoc) -> tra None ngay: KHONG bao gio cuop.
    DEAD_OWNER_WAIT_S = 2.0
    DEAD_OWNER_POLL_S = 0.05

    @classmethod
    def try_acquire(cls, directory, dead_owner_wait=None, lock_name=LOCK_NAME):
        """The lock, or None while another live process owns the profile.

        If the recorded owner PID is dead the OS lock is retried for up to
        ``dead_owner_wait`` seconds (default ``DEAD_OWNER_WAIT_S``): Windows
        releases a killed process's byte-range lock asynchronously. The lock
        is still only ever taken when the OS grants it."""
        wait = cls.DEAD_OWNER_WAIT_S if dead_owner_wait is None else float(dead_owner_wait)
        deadline = time.monotonic() + max(0.0, wait)
        tries = 0
        while True:
            tries += 1
            try:
                lk = cls(directory, lock_name=lock_name)
                if tries > 1:
                    try:
                        log_event("INFO", "E-VERIFY-02",
                                  "Khóa hồ sơ của tiến trình đã thoát được hệ điều hành nhả trễ - đã lấy lại",
                                  {"tries": tries})
                    except Exception:  # noqa: BLE001
                        pass
                return lk
            except ProfileBusyError:
                owner = read_owner(directory, lock_name)
                if not owner or owner[0] == os.getpid() or pid_alive(owner[0]):
                    return None
                if time.monotonic() >= deadline:
                    return None
                time.sleep(cls.DEAD_OWNER_POLL_S)

    @property
    def held(self) -> bool:
        return self.file is not None

    def close(self) -> None:
        if self.file is not None:
            if sys.platform == "win32":
                try:
                    import msvcrt

                    self.file.seek(0)
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            try:
                self.file.close()
            except OSError:
                pass
            self.file = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __del__(self):  # pragma: no cover - best effort
        try:
            self.close()
        except Exception:
            pass
