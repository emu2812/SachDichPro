"""GWIN [W]: cua so "Cua so rieng cua phan mem" (WebView2 that) o lai sau khi THOAT
APP va duoc GAN LAI khi mo app lai - kiem bang exe dong goi tren Windows.

Chay:  python scripts/ci_gwin_persist.py dist/SachDichPro/SachDichPro.exe

Moi "app" la 1 TIEN TRINH Python rieng (chinh script nay voi --app-once) goi
GoogleBrowserWorker(cmd=[exe, --google-browser-worker], persist=True) nhu app
that, lenh show (nut "Mo cua so Google Dich"), roi close() (= gui.destroy ->
close_browser_worker) va THOAT. Kiem:
  P1 app #1: worker moi, cua so Google HIEN.
  P2 sau khi app #1 thoat: tien trinh worker CON SONG, cua so van HIEN
     (IsWindowVisible, khong IsIconic).
  P3 app #2: GAN LAI (attached=True), CUNG PID, van 1 cua so co tieu de Google.
  P4 shutdown_app_window() (chi dung cho cap nhat/go cai dat): worker thoat.
  P5 user dong cua so (WM_CLOSE nhu bam X) -> worker tu thoat, app #3 mo cua so
     moi va reopened_after_user_close=True (bao user 1 lan).
Runner khong co WebView2 (worker tra JSON loi) -> SKIP, exit 0.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from app import google_browser as gb  # noqa: E402
from app.profile_lock import pid_alive  # noqa: E402


def app_once(exe, d):
    out = {}
    w = gb.GoogleBrowserWorker(cmd=[exe, "--google-browser-worker"], transport="conn", persist=True,
                               persist_dir=d, spawn_timeout=90)
    try:
        w.start()
        out.update(attached=w.attached, reopened=w.reopened_after_user_close, pid=w._proc.pid)
        w.show(timeout=60)
        out["show"] = "ok"
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    print(json.dumps(out), flush=True)
    w.close()
    return 0


def run_app(exe, d):
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--app-once", exe, d],
                       capture_output=True, text=True, timeout=240)
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    return json.loads(lines[-1]) if lines else {"error": f"rc={p.returncode} {p.stderr[-300:]}"}


def google_windows(pid):
    from ci_worker_smoke import _worker_windows

    return [w for w in _worker_windows(pid) if "Google" in (w[1] or "")]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--app-once", action="store_true")
    ap.add_argument("dir", nargs="?")
    a = ap.parse_args(argv)
    if a.app_once:
        return app_once(a.exe, a.dir)
    exe = os.path.abspath(a.exe)
    d = tempfile.mkdtemp(prefix="gwin_ci_")
    os.environ.setdefault(gb.TRACE_ENV, os.path.join(os.environ.get("RUNNER_TEMP") or d, "gwin_trace.log"))
    fails = 0

    def ok(name, cond, extra=""):
        nonlocal fails
        fails += not cond
        print(f"[{'PASS' if cond else 'FAIL'}] {name} {extra}")

    r1 = run_app(exe, d)
    if "Worker trinh duyet loi" in r1.get("error", ""):
        print(f"SKIP: runner khong chay duoc WebView2: {r1['error']}")
        return 0
    pid = r1.get("pid")
    ok("P1 app #1 mo cua so moi + show ok", r1.get("attached") is False and r1.get("show") == "ok", str(r1))
    time.sleep(2.0)
    ok("P2a app #1 da thoat -> worker van song", bool(pid) and pid_alive(pid), f"pid={pid}")
    wins = google_windows(pid) if pid else []
    ok("P2b cua so Google van HIEN, khong thu nho", any(w[2] and not w[3] for w in wins), str(wins))
    r2 = run_app(exe, d)
    ok("P3a app #2 GAN LAI cung PID", r2.get("attached") is True and r2.get("pid") == pid, str(r2))
    ok("P3b van dung 1 cua so Google", len(google_windows(pid)) == 1, str(google_windows(pid)))
    # P5: user bam X (WM_CLOSE)
    try:
        import ctypes

        for w in google_windows(pid):
            ctypes.windll.user32.PostMessageW(w[0], 0x0010, 0, 0)  # WM_CLOSE
    except Exception as exc:  # noqa: BLE001
        print(f"WM_CLOSE loi: {exc}")
    end = time.time() + 30
    while pid_alive(pid) and time.time() < end:
        time.sleep(0.2)
    ok("P5a user dong cua so -> worker tu thoat", not pid_alive(pid))
    r3 = run_app(exe, d)
    ok("P5b app #3 mo cua so moi + bao user 1 lan", r3.get("attached") is False and r3.get("reopened") is True
       and r3.get("pid") != pid, str(r3))
    ok("P4 shutdown_app_window -> worker thoat", gb.shutdown_app_window(persist_dir=d) is True)
    try:
        with open(os.environ[gb.TRACE_ENV], encoding="ascii", errors="replace") as f:
            print("----- trace\n" + f.read()[-6000:])
    except OSError:
        pass
    print(("FAIL" if fails else "PASS") + f": {fails} kiem tra GWIN khong dat")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
