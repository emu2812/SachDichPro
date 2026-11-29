"""1 lan "mo app -> dich 1 doan -> thoat app" cho tests/test_gwin_persist.py.

python gwin_fake_app.py <mode> <action> <dir> <text>
  mode   : app_window (worker ben gia) | default (trinh duyet gia fake_cdp, ho so rieng)
           | gui (App THAT duoi xvfb, che do app_window, thoat bang App.destroy())
  action : close (thoat app binh thuong = gui.destroy -> close_browser_worker)
           | crash (thoat dot ngot, khong dong gi)
In 1 dong JSON ket qua ra stdout.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

mode, action, D, text = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
out = {"mode": mode, "app_pid": os.getpid()}


def finish(closer):
    print(json.dumps(out, ensure_ascii=True), flush=True)
    if action == "crash":
        os._exit(0)
    closer()
    sys.exit(0)


if mode in ("app_window", "gui"):
    if mode == "gui":
        import _isolate  # noqa: F401  (cach ly HOME/du lieu truoc khi import app)
    from app.google_browser import GoogleBrowserWorker
    from app.profile_lock import pid_alive

    seen = []
    w = GoogleBrowserWorker(
        cmd=[sys.executable, os.path.join(HERE, "gwin_fake_worker.py")],
        transport="conn",
        persist=True,
        persist_dir=D,
        on_verification_needed=lambda url: (seen.append(url), open(os.path.join(D, "CONSENT_OK"), "w").close()),
    )
    try:
        w.start()
        out["attached"] = w.attached
        out["reopened"] = w.reopened_after_user_close
        out["worker_pid"] = w._proc.pid
        out["result"] = w.translate(text, "en", "vi", timeout=60)
        out["verifying_urls"] = seen
        out["human_kind"] = w.last_human_step_kind
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    if mode == "gui":
        import tkinter as tk  # noqa: F401

        from app import gui as _gui

        app = _gui.App()
        app.update()
        app.translator.settings["google_browser"] = "app_window"
        app.translator.adopt_browser_worker(w)
        out["gui_status"] = app.translator.google_window_status()
        print(json.dumps(out, ensure_ascii=True), flush=True)
        app.destroy()  # = user bam X cua cua so chinh
        out["after_destroy_worker_alive"] = pid_alive(out.get("worker_pid", -1))
        print(json.dumps(out, ensure_ascii=True), flush=True)
        sys.exit(0)
    finish(w.close)

if mode == "default":
    from app import system_browser as SB

    fake_cdp = os.path.join(HERE, "fake_cdp.py")
    launches = os.path.join(D, "launches.log")

    def _popen(args, **kw):
        p = subprocess.Popen([sys.executable, fake_cdp] + list(args[1:]), **kw)
        with open(launches, "a", encoding="utf-8") as f:
            f.write(f"{p.pid}\n")
        return p

    prof = os.path.join(D, "profile")
    drv = SB.DedicatedProfileDriver(sys.executable, profile_dir=prof, popen=_popen, start_timeout=20)
    cli = SB.SystemBrowserClient(drv, label="Fake Chrome")
    try:
        cli.start()
        out["reattached"] = bool(getattr(drv, "reattached", False))
        out["result"] = cli.translate(text, "en", "vi", timeout=30)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"
    finish(cli.close)
