"""TRIAGE4 (wintest #6): wintest/run_stage.py - moi truong con + lay mau RAM.

Chay:  python tests/test_run_stage.py      (moi OS, khong mang)

  T4-2a. _child_env(["powershell", ...]) GO PSModulePath (de Windows
         PowerShell 5.1 tu dung duong dan mac dinh, khong thua huong ban
         PS7 cua pwsh -> Get-FileHash khong nhan ra o installer_build).
  T4-2b. _child_env(["pwsh"/"python", ...]) GIU PSModulePath.
  T4-2c. _child_env dat OMP_THREAD_LIMIT/OMP_NUM_THREADS = aff khi co aff.
  T4-2d. _tree() tren cay tien trinh that chet nhanh KHONG BAO GIO nem loi
         (psutil children() co the gap NoSuchProcess giua luc liet ke).
  T4-2e. _tree() tra [p] khi children() nem NoSuchProcess (duong dan bao ve).
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

WS = os.path.dirname(ROOT)  # ~/workspace (tu duong dan that cua file test, khong dung HOME vi _isolate doi HOME)
CANDS = [
    os.path.join(ROOT, "wintest", "run_stage.py"),  # cay stage / kho day du
    os.path.join(WS, "v166-gate", "fix45", "wintest", "src", "wintest",
                 "run_stage.py"),  # cay dev
]
RS = next((c for c in CANDS if os.path.isfile(c)), None)
assert RS, "khong tim thay wintest/run_stage.py (stage hay dev)"
sys.path.insert(0, os.path.dirname(RS))

import psutil  # noqa: E402
import run_stage as R  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:400]}")


print("== T4-2a/b/c _child_env ==")
os.environ["PSModulePath"] = r"C:\Program Files\PowerShell\7\Modules;C:\Windows\system32\WindowsPowerShell\v1.0\Modules"
e = R._child_env(["powershell", "-NoProfile", "-File", "x.ps1"], 0)
check("T4-2a powershell: GO PSModulePath", "PSModulePath" not in e, list(e))
e = R._child_env(["powershell.exe", "-NoProfile", "-File", "x.ps1"], 0)
check("T4-2a powershell.exe: GO PSModulePath", "PSModulePath" not in e)
e = R._child_env(["pwsh", "-c", "x"], 0)
check("T4-2b pwsh: GIU PSModulePath", e.get("PSModulePath", "").startswith(r"C:\Program Files\PowerShell\7"))
e = R._child_env(["python", "x.py"], 0)
check("T4-2b python: GIU PSModulePath", "PSModulePath" in e)
e = R._child_env(["python", "x.py"], 2)
check("T4-2c aff=2: OMP=2", e.get("OMP_THREAD_LIMIT") == "2" and e.get("OMP_NUM_THREADS") == "2", e)
e = R._child_env(["python", "x.py"], 0)
check("T4-2c aff=0: khong dat OMP", "OMP_THREAD_LIMIT" not in e and "OMP_NUM_THREADS" not in e)

print("== T4-2d/e _tree ==")


class _DeadKids:
    """Tien trinh co children() chet giua chung (NoSuchProcess that cua
    psutil khi tien trinh con thoat giua luc liet ke va luc doc)."""

    def children(self, recursive=True):
        raise psutil.NoSuchProcess(6084)


ok = True
for _ in range(200):
    # Cay that: cha python ngan + con sleep chet nhanh -> dung dua _tree.
    p = subprocess.Popen([sys.executable, "-c",
                          "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time;time.sleep(0.02)']); time.sleep(0.05)"])
    try:
        pp = psutil.Process(p.pid)
        t = R._tree(pp)
        assert isinstance(t, list) and t and t[0] is pp
    except psutil.Error:
        ok = False
        break
    finally:
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
check("T4-2d _tree() 200 cay that chet nhanh: khong nem loi", ok)
try:
    dk = _DeadKids()
    t = R._tree(dk)
    check("T4-2e _tree() khi children() nem NoSuchProcess: tra [p]", t == [dk], t)
except psutil.Error as ex:
    check("T4-2e _tree() khi children() nem NoSuchProcess: tra [p]", False, ex)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
