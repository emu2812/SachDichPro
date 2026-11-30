"""Duong dan DAI (> 260 ky tu) tren Windows - HARDEN G4 (v1.6.7).

Thuc te: OneDrive / thu muc sau / ten sach dai -> duong dan ban dich vuot
MAX_PATH (260). Windows 10: chi khi CA HAI (exe co ``longPathAware`` trong
manifest - PyInstaller 6.22.3 nhung san, xem SachDichPro.spec - VA registry
``HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem\\LongPathsEnabled=1``)
thi API file moi nhan duong dan dai. App KHONG tu sua registry may user (chi
doc). Ke ca khi bat, Explorer / "Mo bang" / nhieu trinh xem PDF van KHONG mo
duoc file > 260 -> ban dich PHAI co duong dan ngan de user bam mo duoc.

Chinh sach:
- ``fit_output_path``: duong dan ban dich (+ cac file phu: ``.<ten>.tmp``,
  ``.enc.tmp``, ``-dual.pdf``) phai <= ``OUTPUT_LIMIT`` (240) ky tu UTF-16 va
  moi thanh phan <= 255. Qua dai -> rut TEN (giu ``-vi.pdf``/``-vi-dual.pdf`` /
  duoi file, them ``~`` + 6 ky tu hash cua ten goc de khong trung); thu muc
  qua dai den muc khong rut ten nao vua -> chuyen sang ``fallback_dir``. Tra
  ve (duong_dan, thong_tin) de bao user.
- ``extended``: tien to ``\\\\?\\`` (va ``\\\\?\\UNC\\``) cho DOC file nguon dai
  khi registry chua bat (doc PDF/Office goc, ``os.path.exists``...).
"""

import hashlib
import ntpath
import os
import re
import sys

WIN_MAX_PATH = 260  # gom ca NUL -> toi da 259 ky tu
COMPONENT_MAX = 255
OUTPUT_LIMIT = 240  # ban dich: chua cho ".ten.tmp" (+5), "-dual" (+5), ".enc.tmp" (+8)
_TAIL_RE = re.compile(r"(-[a-z]{2,3}(?:-[A-Za-z]{2,4})?(?:-layout)?(?:-dual)?)?(\.[A-Za-z0-9]{1,8})$")

IS_WIN = sys.platform == "win32"


def u16len(s):
    """Do dai theo don vi UTF-16 (Windows dem nhu vay; chu Viet = 1)."""
    return len(str(s).encode("utf-16-le")) // 2


def long_paths_enabled():
    """Doc (CHI DOC) registry LongPathsEnabled. True/False; None neu khong
    phai Windows / khong doc duoc."""
    if not IS_WIN:
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            v, _t = winreg.QueryValueEx(k, "LongPathsEnabled")
            return bool(v)
    except Exception:  # noqa: BLE001
        return False


def extended(path, windows=None):
    """Duong dan dang ``\\\\?\\C:\\...`` / ``\\\\?\\UNC\\server\\share\\...`` (chi
    Windows, chi khi dai >= 248 - gioi han thu muc cua CreateDirectory).
    Khong phai Windows / da co tien to / ngan -> tra nguyen."""
    windows = IS_WIN if windows is None else windows
    if not windows or not path:
        return path
    p = str(path)
    if p.startswith("\\\\?\\") or p.startswith("\\\\.\\"):
        return p
    ap = ntpath.normpath(ntpath.abspath(p) if IS_WIN else p)
    if u16len(ap) < 248:
        return p
    if ap.startswith("\\\\"):
        return "\\\\?\\UNC\\" + ap[2:]
    return "\\\\?\\" + ap


def would_fail(path, windows=None, enabled=None):
    """True neu ghi/doc ``path`` se loi vi qua dai: thanh phan > 255 (moi he),
    hoac Windows + > 259 + registry chua bat."""
    windows = IS_WIN if windows is None else windows
    mod = ntpath if windows else os.path
    parts = [c for c in re.split(r"[\\/]", str(path)) if c]
    if any(u16len(c) > COMPONENT_MAX for c in parts) or (
        not windows and any(len(c.encode("utf-8")) > COMPONENT_MAX for c in parts)
    ):
        return True
    if not windows:
        return False
    if enabled is None:
        enabled = long_paths_enabled()
    return (not enabled) and u16len(mod.abspath(path) if IS_WIN else path) >= WIN_MAX_PATH


def _split_tail(name):
    m = _TAIL_RE.search(name)
    if not m:
        return name, ""
    return name[: m.start()], name[m.start():]


def _cut_u16(s, n):
    out, used = [], 0
    for ch in s:
        w = u16len(ch)
        if used + w > n:
            break
        out.append(ch)
        used += w
    return "".join(out).rstrip(" .-_")


def short_name(name, max_len):
    """Rut ten file con <= max_len (UTF-16): giu duoi (``-vi.pdf``...), them
    ``~xxxxxx`` (sha1 ten goc) de 2 ten dai khac nhau khong trung nhau."""
    if u16len(name) <= max_len:
        return name
    stem, tail = _split_tail(name)
    tag = "~" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
    room = max_len - u16len(tail) - len(tag)
    if room < 1:
        return None
    return _cut_u16(stem, room) + tag + tail


def fit_output_path(dst_path, limit=OUTPUT_LIMIT, fallback_dir=None, windows=None):
    """(duong_dan_ban_dich, info). info = None neu khong doi; nguoc lai
    {"reason": "name"|"dir", "original": ..., "path": ...}. Khong tao gi tren dia."""
    windows = IS_WIN if windows is None else windows
    mod = ntpath if windows else os.path
    p = mod.abspath(dst_path) if (windows == IS_WIN) else str(dst_path)
    d, name = mod.split(p)
    comp_ok = u16len(name) <= COMPONENT_MAX and (windows or len(name.encode("utf-8")) <= COMPONENT_MAX)
    if u16len(p) <= limit and comp_ok:
        return dst_path, None
    room = limit - u16len(d) - 1
    # Linux/ext4: gioi han 255 BYTE/thanh phan (chu Viet 2-3 byte)
    cap = min(room, COMPONENT_MAX if windows else COMPONENT_MAX // 3)
    if cap >= 24:
        nn = short_name(name, cap)
        if nn:
            out = mod.join(d, nn)
            return out, {"reason": "name", "original": dst_path, "path": out}
    if fallback_dir:
        fb = mod.abspath(fallback_dir) if (windows == IS_WIN) else str(fallback_dir)
        room = limit - u16len(fb) - 1
        nn = short_name(name, min(room, COMPONENT_MAX if windows else 80))
        if nn and room >= 24:
            out = mod.join(fb, nn)
            return out, {"reason": "dir", "original": dst_path, "path": out}
    return dst_path, {"reason": "unfixable", "original": dst_path, "path": dst_path}


def note_for_user(info):
    """Cau bao (chuoi luu tieng Viet, warn_i18n dich vi/en/fr)."""
    if not info:
        return None
    from .warn_i18n import wmsg

    name = os.path.basename(str(info.get("path") or ""))
    if info.get("reason") == "name":
        return wmsg("longpath_renamed", f=name, n=OUTPUT_LIMIT)
    if info.get("reason") == "dir":
        return wmsg("longpath_moved", f=name, d=os.path.dirname(str(info.get("path") or "")))
    return wmsg("longpath_unfixable", n=OUTPUT_LIMIT)
