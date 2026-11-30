"""TRIAGE4 (wintest #6): wintest/scan/run_scan.py::_child_tree - do RAM dinh.

Chay:  python tests/test_run_scan.py      (moi OS, khong mang)

  T4-5a. _child_tree() tren cay tien trinh that chet nhanh KHONG BAO GIO nem
         loi (psutil children() tu nem NoSuchProcess khi tien trinh con chet
         giua luc liet ke va luc doc - wintest #6 pid 6084).
  T4-5b. _child_tree() tra [pp] khi children() nem NoSuchProcess, tra [] khi
         chinh pp cung da chet (duong dan bao ve).
  T4-5c. _child_tree() tra [pp] + con khi cay con song (khong doi hanh vi).
"""

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WS = os.path.dirname(ROOT)  # ~/workspace (tu duong dan that cua file test)

CANDS = [
    os.path.join(ROOT, "wintest", "scan", "run_scan.py"),  # cay stage
    os.path.join(WS, "v166-gate", "fix45", "wintest", "src", "wintest",
                 "scan", "run_scan.py"),  # cay dev
]
RS = next((c for c in CANDS if os.path.isfile(c)), None)
assert RS, "khong tim thay wintest/scan/run_scan.py (stage hay dev)"
sys.path.insert(0, os.path.dirname(RS))

import psutil  # noqa: E402
import run_scan as S  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:400]}")


class _DeadKids:
    def is_running(self):
        return True

    def children(self, recursive=True):
        raise psutil.NoSuchProcess(6084)


class _DeadSelf(_DeadKids):
    def is_running(self):
        return False


print("== T4-5 _child_tree ==")
ok = True
for _ in range(200):
    p = subprocess.Popen([sys.executable, "-c",
                          "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time;time.sleep(0.02)']); time.sleep(0.05)"])
    try:
        pp = psutil.Process(p.pid)
        t = S._child_tree(pp)
        assert isinstance(t, list) and t and t[0] is pp
    except psutil.Error:
        ok = False
        break
    finally:
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
check("T4-5a _child_tree() 200 cay that chet nhanh: khong nem loi", ok)

dk = _DeadKids()
try:
    t = S._child_tree(dk)
    check("T4-5b children() nem NoSuchProcess: tra [pp]", t == [dk], t)
except psutil.Error as ex:
    check("T4-5b children() nem NoSuchProcess: tra [pp]", False, ex)
ds = _DeadSelf()
try:
    t = S._child_tree(ds)
    check("T4-5b pp da chet: tra []", t == [], t)
except psutil.Error as ex:
    check("T4-5b pp da chet: tra []", False, ex)

# T4-5c: cay song binh thuong - cha sleep + con sleep, phai thay ca 2.
p = subprocess.Popen([sys.executable, "-c",
                      "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time;time.sleep(5)']); time.sleep(5)"])
try:
    time.sleep(0.5)
    pp = psutil.Process(p.pid)
    t = S._child_tree(pp)
    check("T4-5c cay song: tra [pp] + con", len(t) >= 2 and t[0] is pp, len(t))
finally:
    p.kill()
    p.wait(timeout=5)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
