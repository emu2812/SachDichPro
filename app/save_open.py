# SachDich Pro - "Lưu & mở kết quả" (SAVE, v1.6.7)
# Copyright (C) 2026 SachDich Pro contributors - AGPL-3.0-or-later
"""Cho luu ban dich + cach mo khi dich xong (yeu cau user 2026-11-26 22:46-22:48).

Logic THUAN (khong Tk) de test duoc tren moi nen tang:
  - save_location: "beside_source" (MAC DINH: cung thu muc file goc)
                   | "fixed" (thu muc co dinh = settings["output_dir"])
                   | "ask" (hoi thu muc moi lan bam Dich)
  - open_after:    "file" (MAC DINH: mo file ban dich) | "folder" (mo thu muc,
                   chon san file) | "none" (khong tu mo, chi bao)
  - open_with:     "" (chuong trinh mac dinh cua Windows) | duong dan .exe
Phong loi TRUOC khi dich: thu muc dich ghi duoc + du cho trong (uoc tinh);
khong duoc -> tu lui (thu muc co dinh -> Documents/SachDich -> exports cua app)
va tra 1 cau bao. KHONG BAO GIO ghi de: ten trung -> "(2)", "(3)"...
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from . import config

SAVE_MODES = ("beside_source", "fixed", "ask")
OPEN_AFTER = ("file", "folder", "none")
DEFAULT_SAVE_MODE = "beside_source"
DEFAULT_OPEN_AFTER = "file"
IS_WIN = sys.platform.startswith("win")

# Ten file da "giu cho" trong phien (2 file cung ten goc trong 1 dot, hoac luong
# xuat chua kip tao file) -> unique_path khong cap trung ten.
_RESERVED = set()
_RES_LOCK = threading.Lock()


# ------------------------------------------------------------------ cai dat
def _norm(p):
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:  # noqa: BLE001
        return str(p)


def is_default_exports_dir(path):
    """Thu muc 'exports' mac dinh cua app (ban hien tai hoac thu muc du lieu cu
    co settings.json canh no) - nguoi nang cap CHUA tung doi output_dir."""
    p = str(path or "").strip()
    if not p:
        return True
    if _norm(p) == _norm(config.EXPORTS_DIR):
        return True
    parent = os.path.dirname(os.path.abspath(p).rstrip("\\/"))
    return os.path.basename(p.rstrip("\\/")).lower() == "exports" and os.path.isfile(
        os.path.join(parent, "settings.json")
    )


def migrate_settings(s, data):
    """Nap cai dat: chua co 'save_location' (cai moi / nang cap) -> suy tu
    output_dir cu. KHONG goi khi settings chua doc duoc (_settings_unreadable):
    config.load_settings tra som truoc khi toi day."""
    d = data if isinstance(data, dict) else {}
    mode = d.get("save_location")
    if mode not in SAVE_MODES:
        od = d.get("output_dir")
        if od and not is_default_exports_dir(od):
            mode = "fixed"  # nguoi nang cap da tu dat thu muc -> giu nguyen
            s["_migrated_save_location"] = "fixed"
        else:
            mode = DEFAULT_SAVE_MODE
    s["save_location"] = mode
    if s.get("open_after") not in OPEN_AFTER:
        s["open_after"] = DEFAULT_OPEN_AFTER
    if not isinstance(s.get("open_with"), str):
        s["open_with"] = ""
    if not isinstance(s.get("last_open_dir"), str):
        s["last_open_dir"] = ""
    return s


def save_mode_of(settings):
    m = (settings or {}).get("save_location")
    return m if m in SAVE_MODES else DEFAULT_SAVE_MODE


def open_after_of(settings):
    m = (settings or {}).get("open_after")
    return m if m in OPEN_AFTER else DEFAULT_OPEN_AFTER


# ------------------------------------------------------------------ thu muc
def documents_dir():
    """Documents\\SachDich (Windows: thu muc Documents that qua SHGetFolderPath
    - OneDrive co the chuyen Documents di cho khac)."""
    base = None
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                base = buf.value
        except Exception:  # noqa: BLE001
            base = None
    if not base:
        base = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(base, "SachDich")


def estimate_need(src_path):
    """Uoc tinh cho can cho 1 ban dich: ~3x file goc (font nhung + anh trang
    scan ve lai) + 20 MB dem; toi thieu 30 MB."""
    try:
        size = os.path.getsize(src_path)
    except OSError:
        size = 0
    return max(30 * 1024 * 1024, 3 * size + 20 * 1024 * 1024)


def check_dir(d, need_bytes=0):
    """(ok, ly_do). Tao thu muc neu chua co, ghi thu 1 file tam that (os.access
    noi doi tren o mang / thu muc Windows co ACL), roi kiem cho trong.
    ly_do: None | "missing" | "readonly" | "space"."""
    if not d:
        return False, "missing"
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        return False, "missing" if not os.path.isdir(d) else "readonly"
    if not os.path.isdir(d):
        return False, "missing"
    try:
        fd, probe = tempfile.mkstemp(prefix=".sachdich_probe_", dir=d)
        os.close(fd)
        os.remove(probe)
    except OSError:
        return False, "readonly"
    if need_bytes:
        try:
            if shutil.disk_usage(d).free < need_bytes:
                return False, "space"
        except OSError:
            pass  # khong doc duoc dung luong (o mang) -> khong chan
    return True, None


def preferred_dir(src_path, settings, ask_dir=None):
    """Thu muc user CHON (chua kiem): theo save_location."""
    mode = save_mode_of(settings)
    if mode == "fixed":
        return str((settings or {}).get("output_dir") or "").strip() or config.EXPORTS_DIR
    if mode == "ask" and ask_dir:
        return ask_dir
    return os.path.dirname(os.path.abspath(src_path))


def fallback_dirs(settings):
    out = []
    od = str((settings or {}).get("output_dir") or "").strip()
    if save_mode_of(settings) != "fixed" and od and not is_default_exports_dir(od):
        out.append(od)  # thu muc co dinh user tung dat
    out.append(documents_dir())
    out.append(config.EXPORTS_DIR)
    return out


def resolve_dir(src_path, settings, ask_dir=None, need_bytes=None):
    """(thu_muc_ghi_duoc, note). note None neu dung thu muc user chon; neu phai
    lui: {"wanted":..., "used":..., "reason":...}. Khong thu muc nao ghi duoc ->
    (None, note) - nguoi goi BAO va khong dich vao dau ca."""
    need = estimate_need(src_path) if need_bytes is None else need_bytes
    want = preferred_dir(src_path, settings, ask_dir)
    ok, why = check_dir(want, need)
    if ok:
        return want, None
    tried = {_norm(want)}
    for d in fallback_dirs(settings):
        if _norm(d) in tried:
            continue
        tried.add(_norm(d))
        if check_dir(d, need)[0]:
            return d, {"wanted": want, "used": d, "reason": why}
    return None, {"wanted": want, "used": None, "reason": why}


def output_name(src_path, lang="vi", ext=None):
    stem, e = os.path.splitext(os.path.basename(src_path))
    return config.win_safe_filename(f"{stem}-{lang}{ext if ext is not None else e}")


def unique_path(path, reserve=True):
    """Duong dan CHUA ton tai (va chua bi giu trong phien): 'Sach-vi.pdf' ->
    'Sach-vi (2).pdf' -> '(3)'... KHONG BAO GIO tra file da co."""
    d, name = os.path.split(path)
    stem, ext = os.path.splitext(name)
    with _RES_LOCK:
        i = 1
        cand = path
        while os.path.exists(cand) or _norm(cand) in _RESERVED:
            i += 1
            cand = os.path.join(d, f"{stem} ({i}){ext}")
        if reserve:
            _RESERVED.add(_norm(cand))
    return cand


def release(path):
    with _RES_LOCK:
        _RESERVED.discard(_norm(path))


def plan_output(src_path, settings, lang="vi", ext=None, ask_dir=None):
    """(duong_dan_dich_moi, note) cho 1 file goc - chua tao file. Khong bao gio
    trung file goc / file da co. (None, note) neu khong co cho nao ghi duoc."""
    d, note = resolve_dir(src_path, settings, ask_dir)
    if d is None:
        return None, note
    cand = os.path.join(d, output_name(src_path, lang, ext))
    # HARDEN G4: duong dan qua dai (Windows 260 ky tu) -> rut ten / sang
    # Documents\SachDich TRUOC khi ghi (moi dinh dang, ke ca DOCX/EPUB/TXT);
    # chua cho " (99)" cua unique_path.
    try:
        from . import longpath

        fit, info = longpath.fit_output_path(cand, limit=longpath.OUTPUT_LIMIT - 8,
                                             fallback_dir=documents_dir())
        if info and info.get("reason") in ("name", "dir"):
            if info["reason"] == "dir":
                try:
                    os.makedirs(os.path.dirname(fit), exist_ok=True)
                except OSError:
                    fit = cand
            if fit != cand and note is None:
                note = {"wanted": cand, "used": fit, "reason": "longpath"}
            cand = fit
    except Exception:  # noqa: BLE001 - khong rut duoc -> giu ten cu (ghi loi se bao rieng)
        pass
    dst = unique_path(cand)
    if _norm(dst) == _norm(src_path):  # khong the xay ra (ten -vi) - van chan
        release(dst)
        dst = unique_path(os.path.join(d, output_name(src_path, lang + "-2", ext)))
    return dst, note


def copy_to(src_file, dst_file):
    """'Lưu bản sao ở chỗ khác…': SAO CHEP (khong di chuyen). Dich da co ->
    them (2),(3) (khong ghi de). Tra duong dan ban sao."""
    if not os.path.isfile(src_file):
        raise FileNotFoundError(src_file)
    if _norm(src_file) == _norm(dst_file):
        return src_file
    from . import outdest

    outdest.check_dest(dst_file)  # FIXJ-P2
    dst = unique_path(dst_file, reserve=False)
    outdest.check_dest(dst)
    tmp = dst + ".sdtmp"
    shutil.copyfile(src_file, tmp)
    try:
        shutil.copystat(src_file, tmp)
    except OSError:
        pass
    os.replace(tmp, dst)
    outdest.verify_written(dst)
    return dst


# ------------------------------------------------------------------ mo file
_VIEWERS = (
    # (ten hien thi, ten exe App Paths, duong dan thuong gap (tuong doi Program Files))
    ("Adobe Acrobat Reader", "AcroRd32.exe", (r"Adobe\Acrobat Reader DC\Reader\AcroRd32.exe",
                                               r"Adobe\Acrobat DC\Acrobat\Acrobat.exe")),
    ("Adobe Acrobat", "Acrobat.exe", (r"Adobe\Acrobat DC\Acrobat\Acrobat.exe",)),
    ("Foxit PDF Reader", "FoxitPDFReader.exe", (r"Foxit Software\Foxit PDF Reader\FoxitPDFReader.exe",)),
    ("Foxit Reader", "FoxitReader.exe", (r"Foxit Software\Foxit Reader\FoxitReader.exe",)),
    ("Sumatra PDF", "SumatraPDF.exe", (r"SumatraPDF\SumatraPDF.exe",)),
    ("Microsoft Edge", "msedge.exe", (r"Microsoft\Edge\Application\msedge.exe",)),
    ("Google Chrome", "chrome.exe", (r"Google\Chrome\Application\chrome.exe",)),
    ("Microsoft Word", "WINWORD.EXE", (r"Microsoft Office\root\Office16\WINWORD.EXE",
                                       r"Microsoft Office\Office16\WINWORD.EXE")),
)


def _app_paths(exe, winreg=None):
    if winreg is None:
        try:
            import winreg as _wr  # type: ignore
        except ImportError:
            return None
        winreg = _wr
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe
    for hive in (getattr(winreg, "HKEY_CURRENT_USER", None), getattr(winreg, "HKEY_LOCAL_MACHINE", None)):
        if hive is None:
            continue
        try:
            with winreg.OpenKey(hive, key) as k:
                val, _t = winreg.QueryValueEx(k, "")
            val = str(val or "").strip().strip('"')
            if val:
                return val
        except OSError:
            continue
    return None


def detect_viewers(winreg=None, env=None, isfile=os.path.isfile):
    """Trinh xem PDF/Word DA CAI: [(ten, duong_dan_exe)], khong trung. Chi tren
    Windows (winreg / env co the truyen gia de test)."""
    env = os.environ if env is None else env
    if winreg is None and not IS_WIN:
        return []
    roots = [env.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA")]
    roots = [r for r in roots if r]
    out, seen = [], set()
    for label, exe, rels in _VIEWERS:
        cands = [_app_paths(exe, winreg)] + [os.path.join(r, rel) for r in roots for rel in rels]
        for c in cands:
            if c and isfile(c) and re.split(r"[\\/]", c)[-1].lower() == exe.lower() and _norm(c) not in seen:
                seen.add(_norm(c))
                out.append((label, c))
                break
    return out


def _default_open(path):
    if IS_WIN:
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_file(path, open_with="", _popen=None, _default=None):
    """Mo file ban dich. Tra (cach_mo, note): cach_mo "program"|"default";
    note = "program_missing" khi chuong trinh da chon khong con (da tu dung
    chuong trinh mac dinh). File khong con -> FileNotFoundError (nguoi goi bao).
    KHONG BAO GIO dung ho so / cua so Google Dich cua app (chi chay exe + file)."""
    popen = _popen or subprocess.Popen
    default = _default or _default_open
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    note = None
    exe = str(open_with or "").strip()
    if exe:
        if os.path.isfile(exe):
            try:
                popen([exe, os.path.abspath(path)], close_fds=True)
                return "program", None
            except OSError:
                note = "program_missing"
        else:
            note = "program_missing"
    default(path)
    return "default", note


def open_folder(path, _popen=None, _default=None):
    """Mo thu muc chua file, CHON SAN file (Windows: explorer /select,)."""
    popen = _popen or subprocess.Popen
    default = _default or _default_open
    if os.path.isfile(path):
        if IS_WIN:
            popen(["explorer", "/select,", os.path.normpath(os.path.abspath(path))])
            return "select"
        default(os.path.dirname(os.path.abspath(path)))
        return "folder"
    d = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(d):
        raise FileNotFoundError(d)
    default(d)
    return "folder"
