"""(D) Tu dich tiep sau mat dien / khoi dong lai (v1.6.7, user 2026-11-26 23:00).

Khi con dot dich DANG CHAY (chua xong that, user khong bam Tam dung / Dung):
- dang ky mo ung dung khi user dang nhap Windows: gia tri ``RUN_VALUE`` trong
  ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`` (CHI user hien tai,
  khong can quyen admin) voi co ``--resume``;
- trong ``paused_job.json`` co ``"auto_resume": true`` (dot bi ngat khi dang chay).

Lan mo ``--resume``: ``preflight()`` (truoc khi dung giao dien) quyet dinh:
- ``exit``: khong co viec gi (khong co tien do / user da tam dung / da xong /
  tat tuy chon) -> go dang ky + thoat im (dung: khong co gi de bao);
- ``countdown``: mo thu nho, dem nguoc ``COUNTDOWN_S`` giay co nut Huy, roi dich
  tiep DUNG CHO bang co che Tam dung/Tiep tuc (gui.py ``_ar_*``);
- ``corrupt`` / ``missing`` / ``loop``: mo cua so binh thuong + bao ro ly do
  (khong bao gio im lang), go dang ky.

Bat ky loi nao o day: khong raise, khong chan ung dung. Ngoai Windows: KHONG
BAO GIO ghi registry (``available()`` = False); bo test truyen ``winreg`` gia.
"""

from __future__ import annotations

import json
import os
import sys
import time

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "SachDichProResume"  # PHAI khop installer/SachDichPro.iss (go khi go cai dat)
RESUME_FLAG = "--resume"
COUNTDOWN_S = 60
MAX_BOOTS_NO_PROGRESS = 3  # mo lai >3 lan lien tiep ma khong tien trien -> dung tu dich tiep
SETTING_KEY = "auto_resume_reboot"  # mac dinh True (config.DEFAULT_SETTINGS)
STATE_NAME = "paused_job.json"

# Test: dat _WINREG = module winreg gia -> moi lenh di vao do (ke ca tren Linux).
_WINREG = None


def _log(level, code, msg, ctx=None):
    try:
        from .error_codes import log_event

        log_event(level, code, msg, ctx)
    except Exception:  # noqa: BLE001
        pass


def _winreg():
    if _WINREG is not None:
        return _WINREG
    if sys.platform != "win32":
        return None  # KHONG BAO GIO ghi registry ngoai Windows
    try:
        import winreg  # type: ignore

        return winreg
    except Exception:  # noqa: BLE001
        return None


def available():
    return _winreg() is not None


def command_line(executable=None, frozen=None, run_py=None):
    """Lenh mo lai: exe dong goi -> ``"...SachDichPro.exe" --resume``; chay tu
    nguon -> ``"...pythonw.exe" "...run.py" --resume`` (pythonw: khong mo console)."""
    exe = executable or sys.executable or ""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if frozen:
        return f'"{exe}" {RESUME_FLAG}'
    d, b = os.path.split(exe)
    if b.lower() == "python.exe":
        cand = os.path.join(d, "pythonw.exe")
        if os.path.isfile(cand):
            exe = cand
    if run_py is None:
        run_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run.py")
    return f'"{exe}" "{run_py}" {RESUME_FLAG}'


def registered_command():
    """Lenh dang ky hien tai (None = khong co / khong doc duoc)."""
    wr = _winreg()
    if wr is None:
        return None
    try:
        with wr.OpenKey(wr.HKEY_CURRENT_USER, RUN_KEY, 0, wr.KEY_READ) as k:
            val, _t = wr.QueryValueEx(k, RUN_VALUE)
            return str(val)
    except OSError:
        return None
    except Exception:  # noqa: BLE001
        return None


def register(cmd=None):
    """Ghi HKCU\\...\\Run\\SachDichProResume. Tra True khi gia tri tren registry
    DUNG la lenh mong muon (doc lai de kiem). Ngoai Windows -> False, khong ghi."""
    wr = _winreg()
    if wr is None:
        return False
    cmd = cmd or command_line()
    try:
        if registered_command() == cmd:
            return True
        with wr.CreateKeyEx(wr.HKEY_CURRENT_USER, RUN_KEY, 0, wr.KEY_SET_VALUE) as k:
            wr.SetValueEx(k, RUN_VALUE, 0, wr.REG_SZ, cmd)
    except Exception as e:  # noqa: BLE001
        _log("WARNING", "W-AR-01", f"Khong dang ky duoc tu dich tiep sau khoi dong lai: {e!r}")
        return False
    ok = registered_command() == cmd
    _log("INFO" if ok else "WARNING", "I-AR-01", "Da dang ky tu dich tiep khi dang nhap" if ok
         else "Dang ky tu dich tiep: doc lai khong khop")
    return ok


def unregister():
    """Go gia tri Run (khong co san cung la thanh cong). Tra True khi chac chan da
    khong con; ngoai Windows -> True (khong co gi de go)."""
    wr = _winreg()
    if wr is None:
        return True
    try:
        with wr.OpenKey(wr.HKEY_CURRENT_USER, RUN_KEY, 0, wr.KEY_SET_VALUE) as k:
            wr.DeleteValue(k, RUN_VALUE)
        _log("INFO", "I-AR-02", "Da go dang ky tu dich tiep")
    except FileNotFoundError:
        pass
    except OSError as e:
        if getattr(e, "winerror", None) != 2 and getattr(e, "errno", None) != 2:
            _log("WARNING", "W-AR-02", f"Khong go duoc dang ky tu dich tiep: {e!r}")
            return registered_command() is None
    except Exception as e:  # noqa: BLE001
        _log("WARNING", "W-AR-02", f"Khong go duoc dang ky tu dich tiep: {e!r}")
        return registered_command() is None
    return registered_command() is None


def setting_off_on_disk(settings_path):
    """True CHI KHI settings.json doc duoc va user da TAT tuy chon. Khong doc duoc /
    khong co -> False (khong biet -> de giao dien quyet, khong tu dich khi khoa)."""
    try:
        with open(settings_path, encoding="utf-8") as fh:
            data = json.load(fh)
        return isinstance(data, dict) and data.get(SETTING_KEY) is False
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ trang thai tren dia
def state_path(base_dir):
    return os.path.join(base_dir, STATE_NAME)


def read_state(base_dir):
    """-> (state | None, loi) ; loi = None | 'missing' | 'corrupt'.
    1.6.8.8 A5: file chinh hong (mat dien giua luc ghi) -> doc ban .bak
    cua lan ghi truoc, tiep dung cho thay vi mat dot."""
    p = state_path(base_dir)
    if not os.path.exists(p) and not os.path.exists(p + ".bak"):
        return None, "missing"
    for cand in (p, p + ".bak"):
        try:
            with open(cand, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(st, dict) and isinstance(st.get("files"), list):
            return st, None
    return None, "corrupt"


def write_state(base_dir, st):
    """Ghi nguyen tu (file tam + os.replace). Tra True/False, khong raise."""
    p = state_path(base_dir)
    tmp = p + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh, ensure_ascii=False, default=str)
            fh.flush()
            os.fsync(fh.fileno())  # A5: mat dien ngay sau ghi van con file
        if os.path.exists(p):
            try:
                import shutil
                shutil.copy2(p, p + ".bak")
            except OSError:
                pass
        os.replace(tmp, p)
        return True
    except Exception:  # noqa: BLE001
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def mark_state(base_dir, flag):
    """Dat ``auto_resume`` trong paused_job.json (neu co) - vd user Huy dem nguoc:
    tien do VAN GIU de bam Tiep tuc bang tay, chi khong tu chay nua."""
    st, err = read_state(base_dir)
    if st is None:
        return err == "missing"
    if bool(st.get("auto_resume")) == bool(flag):
        return True
    st["auto_resume"] = bool(flag)
    return write_state(base_dir, st)


def _preserve_corrupt(base_dir):
    p = state_path(base_dir)
    try:
        dst = p + f".hong-{time.strftime('%Y%m%d-%H%M%S')}"
        os.replace(p, dst)
        return dst
    except OSError:
        return None


def preflight(base_dir, setting_on=True, exists=os.path.exists):
    """Lan mo --resume: quyet dinh TRUOC khi dung giao dien. Tra dict:
    {"kind": exit|countdown|corrupt|missing|loop, "missing": [...], "boots": n}.
    Ghi lai so lan mo (chong vong lap: loi lam app chet -> mo lai -> chet...)."""
    out = {"kind": "exit", "missing": [], "boots": 0}
    try:
        if not setting_on:
            return out
        st, err = read_state(base_dir)
        if err == "missing":
            return out
        if err == "corrupt":
            out["kind"] = "corrupt"
            out["kept"] = _preserve_corrupt(base_dir)
            return out
        if not st.get("auto_resume"):
            return out  # user tam dung / dung / huy -> khong tu chay
        files = [f for f in st.get("files") or [] if isinstance(f, str)]
        missing = [f for f in files if not exists(f)]
        out["missing"] = missing
        if files and len(missing) == len(files):
            out["kind"] = "missing"
            return out
        done = int(st.get("done") or 0)
        prev_done = st.get("ar_boot_done")
        boots = int(st.get("ar_boots") or 0)
        boots = boots + 1 if (prev_done is not None and done <= int(prev_done)) else 1
        st["ar_boots"], st["ar_boot_done"] = boots, done
        out["boots"] = boots
        if boots > MAX_BOOTS_NO_PROGRESS:
            st["auto_resume"] = False
            write_state(base_dir, st)
            out["kind"] = "loop"
            return out
        write_state(base_dir, st)
        out["kind"] = "countdown"
        return out
    except Exception as e:  # noqa: BLE001
        _log("WARNING", "W-AR-03", f"Kiem tu dich tiep loi: {e!r}")
        out["kind"] = "exit"
        return out
