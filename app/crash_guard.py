"""Bat loi toan cuc cho SachDich Pro (GUARD, v1.6.7).

Van de (truoc GUARD): app khong co sys.excepthook / threading.excepthook / Tk
report_callback_exception. Exe dong goi dang CUA SO (console=False) nuot moi
traceback -> loi bat ngo o luong nen lam dot dich dung im khong bao; loi trong
_poll_queue cat vong hen ``after`` -> giao dien khong con nhan tin tu luong dich
(trong nhu treo). Loi trong luong dich bi ``except Exception`` cua
``_run_job_inner`` nuot thanh 1 dong nhat ky roi xu ly nhu dot XONG: xoa
paused_job.json, co the hien "100% — Xong" trong khi con trang chua dich.

Module nay:
- ``install_early()`` (run.py, truoc khi mo GUI): cai sys.excepthook +
  threading.excepthook. Goi nhieu lan khong sao.
- ``install(app)`` (gui.main, sau ``App()``): gan Tk report_callback_exception
  + vong hen tren luong chinh xu ly loi tu luong nen (Tk khong an toan luong).
- ``job_crashed(app, exc)`` (tu ``except`` cua luong dich): ghi log day du, danh
  dau dot bi loi -> khi tin "done" toi, ``take_job_crash(app)`` tra True va
  ``finish_crashed_job(app)`` dua dot vao trang thai TAM DUNG (luu tien do,
  nut "Tiep tuc dich" bat, the bao 1 dong + "Xem chi tiet").
- ``log_exception(exc, where)``: chi ghi log day du (cho cac except da tu bao
  loi cho user nhung chua ghi traceback).

Quy tac: moi handler KHONG BAO GIO nem loi ra ngoai; cau bao cho user 1 dong
(vi/en/fr), KHONG duong dan C:\\Users\\..., KHONG traceback; cung 1 loi lap lai
(bao loi) chi bao 1 lan, cac lan sau chi dem + ghi log thua dan.
"""

from __future__ import annotations

import os
import queue
import re
import sys
import threading
import time
import traceback

CODE_JOB = "E-APP-01"  # loi trong luong dich
CODE_BG = "E-APP-02"  # loi o luong nen khac
CODE_UI = "E-APP-03"  # loi trong callback giao dien (Tk)

# Bao loi: moi chu ky (loai loi + vi tri) chi bao user 1 lan; ghi traceback day
# du toi da FULL_LOG_MAX lan / phien, sau do chi ghi dem moi COUNT_LOG_EVERY lan.
FULL_LOG_MAX = 20
COUNT_LOG_EVERY = 100
NOTICE_MAX = 5  # toi da so hop bao (chu ky KHAC nhau) / phien
POLL_MS = 250

_lock = threading.RLock()
_queue: queue.Queue = queue.Queue()
_state = {
    "installed_early": False,
    "app": None,
    "prev_sys": None,
    "prev_thread": None,
    "sigs": {},  # chu ky -> so lan
    "full_logged": 0,
    "notices": 0,
    "last": None,  # info cuoi cung da bao (cho "Xem chi tiet")
    "dialog": None,
    "polling": False,
}


# ------------------------------------------------------------------ tien ich an toan
def _safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except BaseException:  # noqa: BLE001 - handler khong bao gio nem loi
        return None


def _home_dirs():
    out = []
    for v in (
        os.path.expanduser("~"),
        os.environ.get("USERPROFILE"),
        os.environ.get("LOCALAPPDATA"),
        os.environ.get("APPDATA"),
        os.environ.get("TEMP"),
    ):
        if v and len(v) > 3:
            out.append(v)
    out.sort(key=len, reverse=True)
    return out


_WIN_USER_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s'\"]+", re.I)
_POSIX_HOME_RE = re.compile(r"/(?:home|Users)/[^/\s'\"]+")


def redact(text):
    """Bo duong dan ca nhan (C:\\Users\\<ten>, /home/<ten>, %LOCALAPPDATA%...)
    khoi chuoi hien cho user. Khong bao gio raise."""
    try:
        s = str(text)
        for d in _home_dirs():
            s = s.replace(d, "~")
        s = _WIN_USER_RE.sub("~", s)
        s = _POSIX_HOME_RE.sub("~", s)
        s = s.replace("\r", " ").replace("\n", " ")
        return s[:300]
    except BaseException:  # noqa: BLE001
        return ""


def _lang(app):
    try:
        lg = getattr(app, "_lang", None) or "vi"
        return lg if lg in ("vi", "en", "fr") else "vi"
    except BaseException:  # noqa: BLE001
        return "vi"


def _ui(key, lang, **kw):
    try:
        from .warn_i18n import ui_text

        return ui_text(key, lang, **kw)
    except BaseException:  # noqa: BLE001
        return key


def _frames(tb, limit=5):
    """Vi tri trong ma (chi ten file goc, khong duong dan): 'gui.py:6700 _run_job_inner'."""
    try:
        out = []
        for fs in traceback.extract_tb(tb)[-limit:]:
            out.append(f"{os.path.basename(fs.filename)}:{fs.lineno} {fs.name}")
        return out
    except BaseException:  # noqa: BLE001
        return []


def _log(level, code, msg, ctx=None):
    try:
        from .error_codes import log_event

        log_event(level, code, msg, ctx)
    except BaseException:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ ghi nhan 1 loi
def _record(etype, exc, tb, where, thread_name=None):
    """Ghi log + tinh chu ky. Tra info dict (luon tra, khong raise)."""
    info = {
        "code": CODE_JOB if where == "job" else (CODE_UI if where == "ui" else CODE_BG),
        "where": where,
        "thread": thread_name or "",
        "etype": "?",
        "msg": "",
        "frames": [],
        "ts": time.time(),
        "n": 1,
        "first": True,
        "sig": "?",
    }
    try:
        etype = etype or type(exc)
        info["etype"] = getattr(etype, "__name__", str(etype))
        info["msg"] = redact(exc)
        info["frames"] = _frames(tb)
        last = info["frames"][-1] if info["frames"] else ""
        sig = f"{where}|{info['etype']}|{last}"
        info["sig"] = sig
        with _lock:
            n = _state["sigs"].get(sig, 0) + 1
            _state["sigs"][sig] = n
            info["n"] = n
            info["first"] = n == 1
            full = _state["full_logged"] < FULL_LOG_MAX and n <= 3
            if full:
                _state["full_logged"] += 1
        ctx = {"where": where, "thread": thread_name or "", "count": n}
        if full:
            try:
                tb_txt = "".join(traceback.format_exception(etype, exc, tb))
            except BaseException:  # noqa: BLE001
                tb_txt = f"{info['etype']}: {exc!r}"
            _log("CRITICAL", info["code"], f"Loi bat ngo ({where}): {info['etype']}\n{tb_txt}", ctx)
        elif n % COUNT_LOG_EVERY == 0 or n == 4:
            _log(
                "ERROR",
                info["code"],
                f"Loi lap lai ({where}): {info['etype']} x{n} tai {last}",
                ctx,
            )
    except BaseException:  # noqa: BLE001
        pass
    return info


def log_exception(exc, where="bg"):
    """Chi ghi log day du 1 exception da bat (khong bao user). Khong raise."""
    try:
        return _record(type(exc), exc, exc.__traceback__, where, threading.current_thread().name)
    except BaseException:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ 3 handler
def _sys_hook(etype, exc, tb):
    try:
        if etype is not None and issubclass(etype, (KeyboardInterrupt, SystemExit)):
            prev = _state.get("prev_sys") or sys.__excepthook__
            _safe(prev, etype, exc, tb)
            return
        info = _record(
            etype,
            exc,
            tb,
            "ui" if threading.current_thread() is threading.main_thread() else "bg",
            threading.current_thread().name,
        )
        _dispatch(info, None)
        # Van in ra stderr nhu mac dinh (ban chay tu source / CI con thay).
        _safe(sys.__excepthook__, etype, exc, tb)
    except BaseException:  # noqa: BLE001
        pass


def _thread_hook(args):
    try:
        if args.exc_type is not None and issubclass(args.exc_type, SystemExit):
            return
        th = args.thread
        app = _state.get("app")
        is_job = app is not None and th is not None and th is getattr(app, "job_thread", None)
        info = _record(
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            "job" if is_job else "bg",
            getattr(th, "name", ""),
        )
        if is_job:
            # Luong dich chet vi loi KHONG phai Exception (lot qua except cua
            # _run_job_inner) -> khong co tin "done" -> giao dien treo "dang
            # dich". Danh dau + tu gui "done" de dot vao trang thai tam dung.
            _mark_job_crash(app, info)
            _safe(app.job_queue.put, ("done", None))
            return
        _dispatch(info, th)
        _safe(
            sys.stderr.write,
            "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
        )
    except BaseException:  # noqa: BLE001
        pass


def _tk_hook(app, etype, exc, tb):
    try:
        info = _record(etype, exc, tb, "ui", "MainThread")
        # Loi giua _poll_queue -> vong hen 200 ms bi cat (lenh after o cuoi ham
        # khong chay) -> hen lai NGAY, khong de giao dien mat lien lac voi luong dich.
        try:
            names = [fs.name for fs in traceback.extract_tb(tb)]
        except BaseException:  # noqa: BLE001
            names = []
        if "_poll_queue" in names and not getattr(app, "_destroying", False):
            _safe(app.after, 200, app._poll_queue)
            # Loi xay ra NGAY trong luc xu ly tin "done" (luong dich da xong /
            # da chet) -> giao dien con khoa "dang chay" mai: dua ve tam dung.
            if not _job_running(app) and getattr(app, "_locked", False):
                _state["pending_finish"] = info
                _safe(finish_crashed_job, app)
                return
        _react(app, info)
        _safe(sys.stderr.write, "".join(traceback.format_exception(etype, exc, tb)))
    except BaseException:  # noqa: BLE001
        pass


def _dispatch(info, thread):
    """Tu luong bat ky: dua vao hang doi de luong chinh xu ly (Tk khong an toan luong)."""
    try:
        if threading.current_thread() is threading.main_thread() and _state.get("app") is not None:
            _react(_state["app"], info)
        else:
            _queue.put(info)
    except BaseException:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ cai dat
def install_early():
    """sys.excepthook + threading.excepthook (truoc khi co cua so)."""
    try:
        with _lock:
            if _state["installed_early"]:
                return True
            if sys.excepthook is not _sys_hook:
                _state["prev_sys"] = sys.excepthook
                sys.excepthook = _sys_hook
            if threading.excepthook is not _thread_hook:
                _state["prev_thread"] = threading.excepthook
                threading.excepthook = _thread_hook
            _state["installed_early"] = True
        return True
    except BaseException:  # noqa: BLE001
        return False


def install(app):
    """Gan app Tk: report_callback_exception + vong hen luong chinh."""
    try:
        install_early()
        _state["app"] = app
        app.report_callback_exception = lambda et, ev, tb: _tk_hook(app, et, ev, tb)
        # Moi App moi (vd mo lai cua so) can vong hen rieng: vong cua App cu da
        # chet cung cua so cu.
        if not _state["polling"] or _state.get("poll_app") is not app:
            _state["polling"] = True
            _state["poll_app"] = app
            app.after(POLL_MS, lambda: _poll(app))
        return True
    except BaseException:  # noqa: BLE001
        return False


def _poll(app=None):
    if app is None or app is not _state.get("poll_app"):
        return  # vong cua App cu -> dung
    try:
        while True:
            try:
                info = _queue.get_nowait()
            except queue.Empty:
                break
            if app is not None:
                _react(app, info)
    except BaseException:  # noqa: BLE001
        pass
    try:
        if app is not None and not getattr(app, "_destroying", False):
            app.after(POLL_MS, lambda: _poll(app))
        else:
            _state["polling"] = False
    except BaseException:  # noqa: BLE001
        _state["polling"] = False


# ------------------------------------------------------------------ luong dich bi loi
def _mark_job_crash(app, info):
    try:
        app._sd_job_crash = info
    except BaseException:  # noqa: BLE001
        pass


def job_crashed(app, exc):
    """Goi tu ``except Exception`` cua luong dich (_run_job_inner). Ghi log day
    du + danh dau; tin "done" ngay sau do se duoc ``take_job_crash`` nhan ra.
    Tra info (khong raise)."""
    try:
        info = _record(type(exc), exc, exc.__traceback__, "job", threading.current_thread().name)
        _mark_job_crash(app, info)
        return info
    except BaseException:  # noqa: BLE001
        return None


def take_job_crash(app):
    """True neu dot vua ket thuc vi loi bat ngo (xoa co)."""
    try:
        info = getattr(app, "_sd_job_crash", None)
        if info:
            app._sd_job_crash = None
            _state["pending_finish"] = info
            return True
    except BaseException:  # noqa: BLE001
        pass
    return False


def finish_crashed_job(app):
    """Bao an toan cua _finish_crashed_job: KHONG BAO GIO raise."""
    try:
        return _finish_crashed_job(app)
    except BaseException:  # noqa: BLE001
        return False


def _finish_crashed_job(app):
    """Tren luong chinh, thay cho nhanh "done" binh thuong khi dot chet vi loi:
    KHONG xoa paused_job.json, KHONG hien '100%', KHONG hen tu dich lai (loi
    bug se lap lai) -> dot vao trang thai TAM DUNG co the 'Tiep tuc dich'."""
    info = _state.pop("pending_finish", None) or {
        "code": CODE_JOB,
        "where": "job",
        "etype": "?",
        "msg": "",
        "frames": [],
        "ts": time.time(),
        "n": 1,
        "first": True,
    }
    _safe(setattr, app, "job_thread", None)
    _safe(app._hide_pause_card)
    _safe(app._user_pause.clear)
    _safe(app._translator_call, "resume_online_wait")
    for attr, val in (("_live_page", None), ("_waiting_online", None)):
        _safe(setattr, app, attr, val)
    _safe(app._hide_offline_card)
    _safe(app._hide_browser_wait_notice)

    def _prog():
        if getattr(app, "_progress_indeterminate", False):
            app.progress.stop()
            app._progress_indeterminate = False
        app.progress.configure(mode="determinate")

    _safe(_prog)
    try:
        done = int(app.progress["value"])
        total = int(app.progress["maximum"])
    except BaseException:  # noqa: BLE001
        done, total = 0, 0
    _safe(setattr, app, "_paused_at", (done, total))
    # File dang dich -> "Tam dung" (khong de "Dang dich" mai).
    try:
        from . import gui as _g

        paused = getattr(_g, "FILE_STATUS_PAUSED", "paused")
        translating = {getattr(_g, n, None) for n in ("FILE_STATUS_TRANSLATING", "FILE_STATUS_OCR")}
        for f in list(getattr(app, "_job_files", None) or app.files):
            if app.file_statuses.get(f) in translating or f == getattr(app, "_active_file", None):
                if app.file_statuses.get(f) not in (getattr(_g, "FILE_STATUS_DONE", "done"),):
                    app.file_statuses[f] = paused
                    row = app._queue_rows.get(f)
                    if row is not None:
                        _safe(app._update_queue_row, f, row)
    except BaseException:  # noqa: BLE001
        pass
    _safe(setattr, app, "_job_paused", True)
    if not save_state_checked(app):
        info["save_failed"] = True
    _safe(app._set_title_progress, None)
    _safe(app._set_running_locked, False)
    _safe(app._refresh_tree)
    _safe(app._update_live_row)
    _safe(app._refresh_start_button)
    _react(app, info, already_paused=True)
    return True


# ------------------------------------------------------------------ luu tien do (co kiem)
def _state_file(app):
    try:
        return app._resume_state_path()
    except BaseException:  # noqa: BLE001
        return None


def _mtime(path):
    try:
        return os.stat(path).st_mtime_ns if path else None
    except OSError:
        return None


def save_state_checked(app, saver=None):
    """Luu paused_job.json va KIEM no thuc su duoc ghi (file ton tai + vua doi).
    ``_save_resume_state`` tu nuot loi ghi dia -> neu khong kiem, cau bao "da luu
    tien do" co the sai. Tra True/False, khong raise. Loi -> ghi log day du."""
    path = _state_file(app)
    before = _mtime(path)
    try:
        (saver or app._save_resume_state)()
    except BaseException as e:  # noqa: BLE001
        log_exception(e, where="bg")
        return False
    after = _mtime(path)
    ok = after is not None and after != before
    if not ok:
        _log(
            "ERROR",
            CODE_BG,
            "Khong ghi duoc paused_job.json khi tam dung vi loi bat ngo"
            " - tien do chi con trong bo nho (dong app se mat)",
        )
    return ok


# ------------------------------------------------------------------ phan ung + bao user
def _job_running(app):
    try:
        th = getattr(app, "job_thread", None)
        return bool(th and th.is_alive())
    except BaseException:  # noqa: BLE001
        return False


def _react(app, info, already_paused=False):
    """Luong chinh. Dot dang chay -> tam dung (luu tien do); bao user 1 lan /
    chu ky loi. Khong raise."""
    try:
        if info is None:
            return
        where = info.get("where")
        paused = already_paused
        if not paused and where != "job" and _job_running(app):
            try:
                if not app._user_pause.is_set():
                    before = _mtime(_state_file(app))
                    paused = bool(app._pause_job())
                    if paused and _mtime(_state_file(app)) in (None, before):
                        # _pause_job da goi _save_resume_state nhung file khong doi -> thu lai co kiem
                        if not save_state_checked(app):
                            info["save_failed"] = True
                else:
                    paused = True
                    if not save_state_checked(app):
                        info["save_failed"] = True
            except BaseException:  # noqa: BLE001
                paused = False
        if not info.get("first", True) and not already_paused:
            return  # bao loi: chu ky nay da bao roi -> chi ghi log
        lang = _lang(app)
        key = (
            "guard_crash_job"
            if where == "job"
            else ("guard_crash_bg_job" if paused else "guard_crash_idle")
        )
        if info.get("save_failed") and key != "guard_crash_idle":
            key += "_unsaved"  # khong noi "da luu tien do" khi khong ghi duoc
        msg = _ui(key, lang, code=info.get("code", CODE_BG))
        info["notice"] = msg
        info["paused"] = paused
        _state["last"] = info
        _safe(app.log, "⚠ " + msg)
        _safe(app.set_status, msg)
        if paused or where == "job":
            _safe(lambda: app.progress_label.config(text=msg))
        with _lock:
            _state["notices"] += 1
            show = _state["notices"] <= NOTICE_MAX
        if show:
            _show_notice(app, info)
    except BaseException:  # noqa: BLE001
        pass


def notice_text():
    """Cau bao cuoi cung (cho test / thanh trang thai)."""
    info = _state.get("last") or {}
    return info.get("notice", "")


def details_text(info=None, lang="vi"):
    """Chi tiet hien trong 'Xem chi tiet' - khong duong dan, chi ten file ma."""
    try:
        info = info or _state.get("last") or {}
        where = info.get("where")
        if where == "job":
            w = _ui("guard_where_job", lang)
        elif where == "ui":
            w = _ui("guard_where_ui", lang)
        else:
            w = _ui("guard_where_thread", lang, name=redact(info.get("thread") or "?"))
        with _lock:
            n = _state["sigs"].get(info.get("sig"), info.get("n", 1))
        return _ui(
            "guard_details",
            lang,
            code=info.get("code", ""),
            t=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(info.get("ts") or time.time())),
            where=w,
            etype=info.get("etype", "?"),
            msg=info.get("msg") or "-",
            n=n,
            frames=" ← ".join(reversed(info.get("frames") or [])) or "-",
        )
    except BaseException:  # noqa: BLE001
        return ""


def _open_log_folder():
    try:
        from . import config

        d = os.path.dirname(config.LOG_PATH) or config.BASE_DIR
        if sys.platform == "win32":
            os.startfile(d)  # noqa: S606
        else:
            import subprocess

            subprocess.Popen(["xdg-open", d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except BaseException:  # noqa: BLE001
        pass


def _show_notice(app, info):
    """The bao KHONG modal (khong grab -> khong bao gio chan app): 1 dong +
    [Tiep tuc dich] (neu dot dang tam dung) [Xem chi tiet] [Dong]."""
    try:
        import tkinter as tk
        from tkinter import ttk

        lang = _lang(app)
        old = _state.get("dialog")
        if old is not None:
            _safe(old.destroy)
        win = tk.Toplevel(app)
        _state["dialog"] = win
        win.title(_ui("guard_title", lang))
        _safe(win.transient, app)
        _safe(win.resizable, False, False)
        frm = ttk.Frame(win, padding=12)
        frm.pack(fill="both", expand=True)
        lbl = ttk.Label(frm, text=info.get("notice", ""), wraplength=460, justify="left")
        lbl.pack(fill="x")
        win._sd_label = lbl
        bar = ttk.Frame(frm)
        bar.pack(fill="x", pady=(10, 0))
        win._sd_buttons = {}

        def _close():
            _safe(win.destroy)
            if _state.get("dialog") is win:
                _state["dialog"] = None

        def _resume():
            _close()
            _safe(app._resume_job)

        def _details():
            show_details(app, info)

        if info.get("paused") or info.get("where") == "job":
            b = ttk.Button(bar, text=_ui("guard_btn_resume", lang), command=_resume)
            b.pack(side="left")
            win._sd_buttons["resume"] = b
        b = ttk.Button(bar, text=_ui("guard_btn_details", lang), command=_details)
        b.pack(side="left", padx=(8, 0))
        win._sd_buttons["details"] = b
        b = ttk.Button(bar, text=_ui("guard_btn_close", lang), command=_close)
        b.pack(side="right")
        win._sd_buttons["close"] = b
        win.protocol("WM_DELETE_WINDOW", _close)
        _safe(win.lift)
        return win
    except BaseException:  # noqa: BLE001
        return None


def show_details(app, info=None):
    try:
        import tkinter as tk
        from tkinter import ttk

        lang = _lang(app)
        txt = details_text(info, lang)
        win = tk.Toplevel(app)
        win.title(_ui("guard_title", lang))
        _safe(win.transient, app)
        box = tk.Text(win, width=78, height=12, wrap="word")
        box.insert("1.0", txt)
        box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        bar = ttk.Frame(win, padding=(10, 8))
        bar.pack(fill="x")

        def _copy():
            _safe(app.clipboard_clear)
            _safe(app.clipboard_append, txt)

        ttk.Button(bar, text=_ui("guard_btn_copy", lang), command=_copy).pack(side="left")
        ttk.Button(bar, text=_ui("guard_btn_open_log", lang), command=_open_log_folder).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(bar, text=_ui("guard_btn_close", lang), command=lambda: _safe(win.destroy)).pack(
            side="right"
        )
        win._sd_text = txt
        _state["details_win"] = win
        return win
    except BaseException:  # noqa: BLE001
        return None


def _reset_for_tests():
    """Chi cho bo test: xoa bo dem chu ky / so hop bao."""
    with _lock:
        _state["sigs"].clear()
        _state["full_logged"] = 0
        _state["notices"] = 0
        _state["last"] = None
        d = _state.get("dialog")
        _state["dialog"] = None
    if d is not None:
        _safe(d.destroy)
    while True:
        try:
            _queue.get_nowait()
        except queue.Empty:
            break
