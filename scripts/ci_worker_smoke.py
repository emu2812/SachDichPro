"""Smoke test worker trinh duyet Google cua exe dong goi (CI, fix38).

Chay:  python scripts/ci_worker_smoke.py dist/SachDichPro/SachDichPro.exe

Lai worker cua exe DUNG nhu app that lam (app.google_browser.
GoogleBrowserWorker: subprocess Python, cung doi so ``--google-browser-
worker``, cung kenh ``conn`` = named pipe co xac thuc), KHONG qua pipeline
PowerShell nua. Ly do: buoc PowerShell cu (CI run #31, #38) bao "exit 0,
khong co JSON" ma khong noi duoc worker da di toi dau.

Ket qua:
- worker tra ``pong`` qua kenh conn va dong sach (ma thoat 0) -> PASS.
- worker tra JSON loi (vd may CI khong co WebView2) -> CANH BAO, van
  exit 0 (app se tu chuyen sang duong requests + xac minh he thong).
- worker im lang / thoat som / timeout / JSON la -> FAIL (exit 1).
Moi lan chay deu in file trace (SACHDICH_WORKER_TRACE) cua ca client lan
worker de loi tu giai thich.

fix45 (C10-ii, cua so Google luon hien): sau khi ping DAT, chay them 1 phien
worker THAT: lenh ``show`` (nut "Mo cua so Google Dich") phai tra ok va cua
so WebView2 cua tien trinh worker phai HIEN (IsWindowVisible, khong
IsIconic); roi 1 lenh ``translate`` that (runner co the bi Google 429 ->
het gio/xac minh deu chap nhan) - SAU translate cua so van phai HIEN, khong
bi an/thu nho (truoc fix45 hide() an cua so sau moi doan). Kiem tra cua so
chi chay tren Windows (Win32 EnumWindows); noi khac in SKIP. Tat bang
--skip-window-check.

Them 1 lan chay CHAN DOAN (khong lam fail build) bang kenh stdio cu de
lan CI nay chi ra chinh xac vi sao kenh stdin/stdout cua exe cua so
khong tra JSON (worker co doc duoc ping khong, da ghi pong chua).
"""

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import google_browser as gb  # noqa: E402

ERROR_JSON_PREFIX = "Worker trinh duyet loi:"


def _print_trace(path, title):
    print(f"----- trace ({title}): {path}")
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            data = f.read()
    except OSError as exc:
        print(f"(khong doc duoc trace: {exc}) -> worker co the khong khoi dong toi Python")
        return
    print(data.rstrip() or "(trace rong -> worker khong chay toi _worker_main)")
    print("----- het trace")


def run_once(exe, transport, trace_path, spawn_timeout):
    """Tra ve (ket_qua, chi_tiet): 'ok' | 'error_json' | 'fail'."""
    if os.path.exists(trace_path):
        os.remove(trace_path)
    os.environ[gb.TRACE_ENV] = trace_path
    worker = gb.GoogleBrowserWorker(
        cmd=[exe, "--google-browser-worker"],
        transport=transport,
        spawn_timeout=spawn_timeout,
    )
    t0 = time.time()
    try:
        worker.start()
    except gb.GoogleBrowserUnavailableError as exc:
        msg = str(exc)
        kind = "error_json" if msg.startswith(ERROR_JSON_PREFIX) else "fail"
        return kind, f"{msg} ({time.time() - t0:.1f}s)"
    except Exception as exc:  # noqa
        worker.close()
        return "fail", f"{type(exc).__name__}: {exc}"
    proc = worker._proc
    worker.close()
    rc = proc.returncode if proc is not None else None
    detail = f"pong sau {time.time() - t0:.1f}s, worker thoat ma {rc}"
    if rc != 0:
        return "fail", detail + " (dong khong sach)"
    return "ok", detail


def _worker_windows(pid):
    """[(hwnd, title, visible, iconic)] cac cua so cap dinh cua tien trinh pid (Windows)."""
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _l):
        owner = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            n = u32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            found.append(
                (hwnd, buf.value, bool(u32.IsWindowVisible(hwnd)), bool(u32.IsIconic(hwnd)))
            )
        return True

    u32.EnumWindows(proto(_cb), 0)
    return found


def _google_window_state(pid):
    """'visible' | 'hidden' | 'iconic' | 'none' cho cua so co tieu de cua worker."""
    allw = [w for w in _worker_windows(pid) if w[1]]
    # Uu tien cua so dung tieu de cua app (bo cua so an phu tro cua .NET/WinForms).
    wins = [w for w in allw if "Google" in w[1]] or allw
    for w in wins:
        print(f"    cua so worker: hwnd={w[0]} tieu de={w[1]!r} hien={w[2]} thu_nho={w[3]}")
    if not wins:
        return "none"
    if any(w[2] and not w[3] for w in wins):
        return "visible"
    if any(w[3] for w in wins):
        return "iconic"
    return "hidden"


def window_checks(exe, trace_path, spawn_timeout, translate_timeout):
    """fix45: lenh show + cua so khong bi an sau translate. Tra so FAIL."""
    fails = 0
    os.environ[gb.TRACE_ENV] = trace_path
    worker = gb.GoogleBrowserWorker(
        cmd=[exe, "--google-browser-worker"], transport="conn", spawn_timeout=spawn_timeout
    )
    try:
        try:
            worker.start()
        except gb.GoogleBrowserUnavailableError as exc:
            if str(exc).startswith(ERROR_JSON_PREFIX):
                print(f"SKIP cua so: worker tra JSON loi (runner thieu WebView2?): {exc}")
                return 0
            print(f"[FAIL] show: worker khong khoi dong: {exc}")
            return 1
        pid = worker._proc.pid
        t0 = time.time()
        try:
            worker.show(timeout=60.0)
            print(f"[PASS] lenh show tra ok ({time.time() - t0:.1f}s)")
        except Exception as exc:  # noqa
            print(f"[FAIL] lenh show: {type(exc).__name__}: {exc}")
            fails += 1
        win = os.name == "nt"
        if win:
            time.sleep(2.0)
            st = _google_window_state(pid)
            ok = st == "visible"
            fails += not ok
            print(f"[{'PASS' if ok else 'FAIL'}] sau show cua so Google: {st}")
        else:
            print("SKIP kiem tra cua so (chi Windows)")
        t0 = time.time()
        try:
            out = worker.translate(
                "Hello", "en", "vi", timeout=translate_timeout, wait_timeout=translate_timeout + 60
            )
            res = f"ket qua {out!r}"
        except (gb.GoogleBrowserTimeoutError, gb.VerificationDeferredError) as exc:
            res = f"het gio/xac minh (chap nhan tren runner): {type(exc).__name__}"
        except gb.GoogleBrowserUnavailableError as exc:
            res = f"loi worker: {exc}"
            if "khong phan hoi" in str(exc) or "da thoat" in str(exc):
                fails += 1
                print(f"[FAIL] translate: {res}")
        print(f"    translate {time.time() - t0:.1f}s: {res}")
        alive = worker.is_open()
        fails += not alive
        print(f"[{'PASS' if alive else 'FAIL'}] worker van song sau translate (is_open={alive})")
        if win and alive:
            st = _google_window_state(pid)
            ok = st == "visible"
            fails += not ok
            print(
                f"[{'PASS' if ok else 'FAIL'}] sau translate cua so Google KHONG bi an/thu nho: {st}"
            )
    finally:
        worker.close()
    return fails


def _utf8_console():
    """fix45: runner Windows (en-US) co stdout = cp1252 -> in chu Viet (loi
    provider, 'Cua so ... da bi dong') se UnicodeEncodeError lam script chet.
    Chi doi stdout/stderr cua SCRIPT nay, khong doi moi truong cua exe (exe
    van chay voi cp1252 nhu may user)."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass


def main(argv=None):
    _utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--trace-dir", default=os.environ.get("RUNNER_TEMP") or ROOT)
    ap.add_argument("--spawn-timeout", type=float, default=90.0)
    ap.add_argument("--skip-diagnostic", action="store_true")
    ap.add_argument("--skip-window-check", action="store_true")
    ap.add_argument("--translate-timeout", type=float, default=30.0)
    args = ap.parse_args(argv)
    exe = os.path.abspath(args.exe)
    if not os.path.isfile(exe):
        print(f"FAIL: khong thay exe {exe}")
        return 1

    trace_main = os.path.join(args.trace_dir, "worker_trace_conn.log")
    kind, detail = run_once(exe, "conn", trace_main, args.spawn_timeout)
    print(f"[kenh conn - nhu app that] {kind}: {detail}")
    _print_trace(trace_main, "kenh conn")

    if not args.skip_diagnostic:
        trace_diag = os.path.join(args.trace_dir, "worker_trace_stdio.log")
        dkind, ddetail = run_once(exe, "stdio", trace_diag, min(args.spawn_timeout, 60.0))
        print(f"[CHAN DOAN kenh stdio cu - khong anh huong ket qua] {dkind}: {ddetail}")
        _print_trace(trace_diag, "kenh stdio cu")

    if kind == "ok":
        print("PASS: worker trinh duyet cua exe tra loi qua kenh conn")
        if args.skip_window_check:
            return 0
        trace_win = os.path.join(args.trace_dir, "worker_trace_window.log")
        nfail = window_checks(exe, trace_win, args.spawn_timeout, args.translate_timeout)
        if nfail:
            _print_trace(trace_win, "kiem tra cua so")
            print(f"FAIL: {nfail} kiem tra cua so Google (fix45) khong dat")
            return 1
        print("PASS: cua so Google - show + khong bi an sau translate")
        return 0
    if kind == "error_json":
        print(
            "CANH BAO: worker chay, noi kenh va tra JSON loi (thuong la may khong co "
            "WebView2) - app se tu chuyen sang duong requests. Khong fail build."
        )
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning::Worker trinh duyet tra JSON loi: {detail}")
        return 0
    print("FAIL: worker trinh duyet khong tra JSON hop le qua kenh conn (xem trace o tren)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
