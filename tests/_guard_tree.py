"""GUARD (v1.6.7): chon cay ma cho test_crash_guard / test_single_instance.

- app/gui.py DA noi hook GUARD (crash_guard.install / job_crashed /
  take_job_crash / log_exception) -> dung cay that.
- CHUA noi va dat SACHDICH_GUARD_APPLY=<duong dan apply_guard_gui.py> -> chep
  app/ + run.py vao thu muc tam cach ly, ap hook bang script do (thay chuoi chinh
  xac) roi test tren ban chep. Dung de chung minh hook dung TRUOC khi worker
  so huu gui.py ap vao cay that.
- CHUA noi va khong dat bien -> None (test bao FAIL ro rang).

PHAI import sau ``_isolate``.
"""

import os
import shutil
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
MARKERS = (
    "crash_guard.install(app)",
    "crash_guard.job_crashed(self, e)",
    "_cg.take_job_crash(self)",
)


def hooks_present(root):
    try:
        with open(os.path.join(root, "app", "gui.py"), encoding="utf-8") as fh:
            src = fh.read()
    except OSError:
        return False
    return all(m in src for m in MARKERS)


def tree():
    """(root, mode) - mode 'that' / 'ban-chep-da-ap' / None."""
    if hooks_present(REPO):
        return REPO, "that"
    script = os.environ.get("SACHDICH_GUARD_APPLY", "").strip()
    if not script or not os.path.isfile(script):
        return None, None
    import _isolate

    dst = os.path.join(_isolate.ROOT, "guard_tree")
    if not hooks_present(dst):
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(
            os.path.join(REPO, "app"),
            os.path.join(dst, "app"),
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy2(os.path.join(REPO, "run.py"), os.path.join(dst, "run.py"))
        r = subprocess.run(
            [sys.executable, script, os.path.join(dst, "app", "gui.py")],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0 or not hooks_present(dst):
            raise SystemExit(
                "Khong ap duoc hook GUARD vao ban chep: " + (r.stdout + r.stderr)[-500:]
            )
    return dst, "ban-chep-da-ap"
