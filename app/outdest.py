# SachDich Pro - kiem DICH xuat file (FIXJ-P2, v1.6.7)
# Copyright (C) 2026 SachDich Pro contributors - AGPL-3.0-or-later
"""Chan xuat vao dich KHONG PHAI FILE THUONG + kiem file sau khi ghi.

Su co that (FIXJ-P 2026-11-27): xuat PDF vao ``/dev/full`` -> app (chay quyen
cao) ``os.replace`` THAY thiet bi bang file thuong va bao "Da xuat file". Tren
Windows cung loai: ``NUL``, ``CON``, ``COM1``... (ten thiet bi, ke ca co duoi
``nul.pdf``), ``\\\\.\\...`` (khong gian thiet bi), luong phu ``a.pdf:x``, thu
muc, pipe.

  check_dest(path)      TRUOC khi ghi: dich hop le hoac raise OutputDestError.
  verify_written(path)  SAU khi ghi: file ton tai, la file thuong, > 0 byte;
                        khong -> raise OutputDestError (khong bao xuat thanh
                        cong gia).

Cau bao luu tieng Viet CO DAU = mau ``warn_i18n`` (export_dest_bad /
export_dest_unverified) -> hop loi / nhat ky hien dung vi/en/fr. Khong bao gio
hien duong dan day du (chi ten file).
"""

import ntpath
import os
import stat
import sys

IS_WIN = sys.platform.startswith("win")

# Linux/macOS: he thong file ao - khong bao gio la noi giao ban dich.
_POSIX_VIRTUAL = ("/dev", "/proc", "/sys")


class OutputDestError(OSError):
    """Dich xuat khong hop le / file sau khi ghi khong dung. ``user_msg`` = cau
    da co mau vi/en/fr (gui._safe_err / _safe_err_box dich theo giao dien)."""

    user_msg = True


def _msg(key, path):
    from .warn_i18n import wmsg

    name = os.path.basename(str(path or "").rstrip("\\/")) or str(path or "")
    return wmsg(key, name=name)


def _win_bad(path):
    """Ly do (chuoi ngan) neu ``path`` la dich khong hop le kieu Windows."""
    s = str(path).replace("/", "\\")
    low = s.lower()
    if low.startswith("\\\\.\\") or low.startswith("\\\\?\\globalroot"):
        return "device-namespace"
    if low.startswith("\\\\?\\"):
        s = s[4:]
        if s.lower().startswith("unc\\"):
            s = "\\\\" + s[4:]
    drive, rest = ntpath.splitdrive(s)
    from .config import win_reserved_name

    for comp in rest.split("\\"):
        if not comp or comp in (".", ".."):
            continue
        if ":" in comp:
            return "stream"
        if win_reserved_name(comp) or win_reserved_name(comp.rstrip(" .")):
            return "reserved"
    return None


def bad_reason(path):
    """None = dich dung duoc; chuoi = ly do chan (de ghi nhat ky / test)."""
    if not path or not str(path).strip():
        return "empty"
    p = str(path)
    # Ten thiet bi Windows: kiem tren MOI nen tang (app la app Windows; tren
    # Windows ghi vao "nul.pdf" = vut di, "con.pdf" = man hinh).
    base = os.path.basename(p.replace("\\", "/").rstrip("/"))
    from .config import win_reserved_name

    if base and (win_reserved_name(base) or win_reserved_name(base.rstrip(" ."))):
        return "reserved"
    # FIXK-P (G3j F12): ten ket thuc bang "." hoac khoang trang - Windows tu cat di
    # ("sach.pdf." -> "sach.pdf": ghi DE file khac / file khong mo lai duoc qua Explorer).
    # Chan tren MOI nen tang (giong CON/NUL).
    if base and base[-1] in ". " and base not in (".", ".."):
        return "trailing-dot-space"
    if IS_WIN:
        r = _win_bad(p)
        if r:
            return r
    else:
        try:
            real = os.path.realpath(p)
        except (OSError, ValueError):
            real = os.path.abspath(p)
        for root in _POSIX_VIRTUAL:
            if real == root or real.startswith(root + "/"):
                return "virtual-fs"
    try:
        st = os.stat(p)
    except FileNotFoundError:
        return None  # file moi - binh thuong
    except NotADirectoryError:
        return "parent-not-dir"
    except (OSError, ValueError):
        return None  # loi khac (quyen...) -> de buoc ghi bao loi ghi nhu cu
    if stat.S_ISDIR(st.st_mode):
        return "directory"
    if not stat.S_ISREG(st.st_mode):
        return "not-regular"  # thiet bi ky tu/khoi, pipe, socket
    return None


def check_dest(path):
    """Raise OutputDestError neu ``path`` khong phai dich ghi file thuong."""
    why = bad_reason(path)
    if why:
        try:
            from .error_codes import log_event

            log_event("WARNING", "E-OUT-01", "export-dest-blocked", {"why": why, "name": os.path.basename(str(path))})
        except Exception:  # noqa: BLE001
            pass
        err = OutputDestError(_msg("export_dest_trailing" if why == "trailing-dot-space" else "export_dest_bad", path))
        err.reason = why
        raise err
    return path


def verify_written(path):
    """Sau khi ghi: file ton tai, la file THUONG, > 0 byte; khong -> raise."""
    ok = False
    try:
        st = os.stat(str(path))
        ok = stat.S_ISREG(st.st_mode) and st.st_size > 0
    except (OSError, ValueError):
        ok = False
    if not ok:
        try:
            from .error_codes import log_event

            log_event("ERROR", "E-OUT-04", "export-not-written", {"name": os.path.basename(str(path))})
        except Exception:  # noqa: BLE001
            pass
        err = OutputDestError(_msg("export_dest_unverified", path))
        err.reason = "not-written"
        raise err
    return path
