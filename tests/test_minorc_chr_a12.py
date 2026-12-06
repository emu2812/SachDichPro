"""MINORFIX-C C-CHR A12: ctypes OpenProcess must declare restype HANDLE (and
argtypes, CloseHandle etc.) - the ctypes default restype c_int is 32-bit, a
64-bit process handle could be truncated. Also must not mutate the shared
ctypes.windll.kernel32 (global argtypes).

Part 1 (any OS): static check of the source + call the real helper with a
recording fake WinDLL. Part 2 (Windows only, real kernel32): pid_alive /
_pid_terminate on real processes.
Run: python tests/test_minorc_chr_a12.py
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import ast  # noqa: I001
import ctypes
import os
import subprocess
import sys
try:  # MINORFIX-C: UTF-8 stdout truoc lenh in dau tien (test_final_s3 H; Windows cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("SACHDICH_DATA_DIR", tempfile.mkdtemp(prefix="sdchr12_"))

from app import google_browser as GB  # noqa: E402
from app import profile_lock as PL  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -- {detail}"), flush=True)


def _static(path, fn_name):
    """In function fn_name: every OpenProcess call must use a kernel32 object
    obtained from a helper that declares OpenProcess.restype; no windll.kernel32."""
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    fn = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == fn_name), None)
    seg = ast.get_source_segment(src, fn) if fn else ""
    uses_windll = "windll.kernel32" in seg
    helper = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_k32_process_api"), None)
    hseg = ast.get_source_segment(src, helper) if helper else ""
    return uses_windll, hseg


for mod, fn, need in (
    (GB, "_pid_terminate", ("OpenProcess", "TerminateProcess", "CloseHandle")),
    (PL, "pid_alive", ("OpenProcess", "GetExitCodeProcess", "CloseHandle")),
):
    name = mod.__name__.split(".")[-1]
    uses_windll, hseg = _static(mod.__file__, fn)
    check(f"S-{name} {fn} no longer uses the shared ctypes.windll.kernel32", not uses_windll)
    check(f"S-{name} OpenProcess.restype = wintypes.HANDLE declared", "OpenProcess.restype = wintypes.HANDLE" in hseg, hseg[:80])
    for f in need:
        check(f"S-{name} {f}.argtypes and .restype declared", f"{f}.argtypes" in hseg and f"{f}.restype" in hseg)

    # runtime: real helper with a recording fake WinDLL (works on Linux too)
    class _Fn:
        def __init__(self):
            self.argtypes = None
            self.restype = None  # sentinel: 'never declared' (ctypes default would be c_int)

    class FakeDLL:
        def __init__(self, *a, **k):
            self.args = (a, k)
            self._f = {}

        def __getattr__(self, n):
            if n.startswith("_"):
                raise AttributeError(n)
            return self._f.setdefault(n, _Fn())

    real = getattr(ctypes, "WinDLL", None)
    ctypes.WinDLL = FakeDLL
    try:
        helper = getattr(mod, "_k32_process_api", None)
        k = helper() if helper else None
    finally:
        if real is None:
            del ctypes.WinDLL
        else:
            ctypes.WinDLL = real
    from ctypes import wintypes

    ok = k is not None and k.OpenProcess.restype is wintypes.HANDLE and all(
        getattr(k, f).argtypes and getattr(k, f).restype is not None for f in need
    )
    check(f"R-{name} helper returns a private kernel32 with HANDLE restype + argtypes", ok,
          "" if k is None else repr({f: (getattr(k, f).argtypes, getattr(k, f).restype) for f in need}))
    check(f"R-{name} use_last_error=True (private WinDLL, not windll)", k is not None and k.args[1].get("use_last_error") is True)

if os.name == "nt":
    from ctypes import wintypes

    check("W0 64-bit Python", ctypes.sizeof(ctypes.c_void_p) == 8)
    check("W1 pid_alive(own pid) True (real kernel32)", PL.pid_alive(os.getpid()))
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    time.sleep(0.5)
    check("W2 pid_alive(child) True", PL.pid_alive(p.pid))
    check("W3 _pid_terminate(child) True (real OpenProcess/TerminateProcess)", GB._pid_terminate(p.pid))
    try:
        p.wait(10)
    except Exception:
        pass
    check("W4 child really ended", p.poll() is not None, repr(p.poll()))
    check("W5 pid_alive(ended child) False", not PL.pid_alive(p.pid))
    k = PL._k32_process_api()
    h = k.OpenProcess(0x1000, False, os.getpid())
    check("W6 OpenProcess returns a handle value (int, not truncated type)", isinstance(h, int) and h != 0, repr(h))
    if h:
        check("W7 CloseHandle(handle) True", bool(k.CloseHandle(h)))
    check("W8 shared ctypes.windll.kernel32.OpenProcess left untouched (restype still default)",
          ctypes.windll.kernel32.OpenProcess.restype is ctypes.c_int or ctypes.windll.kernel32.OpenProcess.restype is None
          or ctypes.windll.kernel32.OpenProcess.restype is ctypes.c_long,
          repr(ctypes.windll.kernel32.OpenProcess.restype))
else:
    print("SKIP W* (Windows-only real kernel32 part) - run on the user's PC")

npass = sum(1 for _, ok in RESULTS if ok)
print(f"\n{npass}/{len(RESULTS)} PASS")
sys.exit(0 if npass == len(RESULTS) else 1)
