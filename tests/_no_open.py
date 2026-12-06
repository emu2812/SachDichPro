"""Chan bo test MO CUA SO / CHUONG TRINH NGOAI tren may that (V168-NEXT-2, 2026-12-05).

Van de that (may nguoi dung, 2026-12-05): test_online_only chay het mot job,
setting mac dinh "Khi dich xong = Mo file ban dich" -> os.startfile(file) ->
ABBYY FineReader + Chrome hang ngay cua nguoi dung bat len TREN MAN HINH user.
``_isolate`` doi thu muc du lieu nen setting luon la mac dinh ("file").

Khi import (mot lan / tien trinh), module nay thay cac CUA NGO ra ngoai bang
ham GHI LAI (khong mo gi, khong nem loi -> luong cua app van chay nhu da mo):
  - os.startfile                          (mo file/thu muc bang app mac dinh)
  - webbrowser.open / open_new / open_new_tab
  - subprocess.Popen (va run/call/check_* di qua Popen) khi chuong trinh la
    explorer / xdg-open / open / shutdown / rundll32 / cmd "start" / mot file
    .exe NGOAI thu muc Python (vd FineReader.exe, chrome.exe, AcroRd32.exe)
    -> tra ve tien trinh GIA (returncode 0).
  - app.after_done._suspend (ngu may that) -> ghi lai, tra True.
Moi lan chan: ghi vao HITS + dong ``[NO_OPEN] blocked: ...`` ra stderr.

Tien trinh con: module dat PYTHONPATH tro vao ``tests/_guard_site`` (co
sitecustomize.py import lai module nay) -> moi tien trinh Python con (vd app GUI
chay rieng trong test) cung bi chan. Bo test van co the dung _popen/_default gia
cua rieng no (khong bi anh huong vi khong goi Popen that).

API: HITS (list), allow_real_open() (context manager - KHONG test nao duoc dung
tren may nguoi dung; chi de san cho kiem tra tay co chu dich).
"""

import contextlib
import os
import re
import subprocess
import sys

if getattr(sys, "_sachdich_no_open_installed", False):  # da cai (vd qua sitecustomize)
    _mod = sys.modules.get("_no_open")
    HITS = getattr(_mod, "HITS", [])
else:
    HITS = []
    sys._sachdich_no_open_installed = True

_state = {"allow": False}
_HERE = os.path.dirname(os.path.abspath(__file__))
_SITE = os.path.join(_HERE, "_guard_site")
os.environ["SACHDICH_TEST_NO_OPEN"] = "1"
_pp = os.environ.get("PYTHONPATH", "")
if _SITE not in _pp.split(os.pathsep):
    os.environ["PYTHONPATH"] = _SITE + (os.pathsep + _pp if _pp else "")

_BLOCK_NAMES = {"explorer", "explorer.exe", "xdg-open", "open", "shutdown", "shutdown.exe",
                "rundll32", "rundll32.exe", "start", "msedge", "msedge.exe", "chrome", "chrome.exe",
                "finereader", "finereader.exe", "acrord32", "acrord32.exe", "acrobat", "acrobat.exe",
                "winword", "winword.exe", "excel", "excel.exe", "powerpnt", "powerpnt.exe",
                "sumatrapdf", "sumatrapdf.exe", "notepad", "notepad.exe", "mspaint", "mspaint.exe"}
_PY_DIRS = {os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))),
            os.path.normcase(os.path.abspath(getattr(sys, "base_prefix", sys.prefix)))}


def _hit(what):
    HITS.append(what)
    try:
        print(f"[NO_OPEN] blocked: {what}", file=sys.stderr, flush=True)
    except Exception:
        pass


def _argv_list(args):
    if isinstance(args, (str, bytes)):
        s = args.decode("utf-8", "replace") if isinstance(args, bytes) else args
        return s.strip().split()
    try:
        return [str(a) for a in args]
    except TypeError:
        return [str(args)]


def _should_block(args, kw):
    if _state["allow"]:
        return False
    argv = _argv_list(args)
    if not argv:
        return False
    exe = argv[0].strip('"')
    base = re.split(r"[\\/]", exe)[-1].lower()  # ca duong dan Windows lan POSIX
    if base in _BLOCK_NAMES:
        return True
    if base in ("cmd", "cmd.exe") and any(a.lower() == "start" for a in argv[1:]):
        return True
    if base.endswith(".exe") and os.path.isabs(exe):
        d = os.path.normcase(os.path.dirname(os.path.abspath(exe)))
        # python/venv, tesseract, git, powershell cua bo test van chay duoc
        allowed = any(d.startswith(p) for p in _PY_DIRS) or any(
            k in d for k in ("tesseract", "python", "venv", "system32", "windowspowershell",
                             "llama", "sachdich", "\\git\\", "/usr/"))
        return not allowed
    return False


class _FakeProc:
    def __init__(self, args):
        self.args = args
        self.returncode = 0
        self.pid = 0
        self.stdout = self.stderr = self.stdin = None

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def communicate(self, input=None, timeout=None):  # noqa: A002
        return (b"", b"")

    def kill(self):
        pass

    terminate = kill

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


_RealPopen = getattr(subprocess.Popen, "_sd_real", subprocess.Popen)


class _GuardPopen(_RealPopen):
    _sd_real = _RealPopen

    def __new__(cls, args, *a, **kw):
        if _should_block(args, kw):
            _hit(f"subprocess {_argv_list(args)[:4]}")
            return _FakeProc(args)
        return super().__new__(cls)

    def __init__(self, args, *a, **kw):
        if _should_block(args, kw):
            return
        super().__init__(args, *a, **kw)


if not getattr(subprocess.Popen, "_sd_guard", False):
    _GuardPopen._sd_guard = True
    subprocess.Popen = _GuardPopen


def _startfile(path, *a, **kw):
    if _state["allow"] and _real_startfile is not None:
        return _real_startfile(path, *a, **kw)
    _hit(f"os.startfile({path!r})")


_real_startfile = getattr(os, "startfile", None)
if not getattr(_real_startfile, "_sd_guard", False):
    _startfile._sd_guard = True
    os.startfile = _startfile  # co ca tren Linux (de bat test goi startfile)
else:
    _real_startfile = getattr(_real_startfile, "_sd_real", None)
_startfile._sd_real = _real_startfile

import webbrowser  # noqa: E402

for _n in ("open", "open_new", "open_new_tab"):
    _f = getattr(webbrowser, _n, None)
    if _f is not None and not getattr(_f, "_sd_guard", False):
        def _wb(url, *a, _name=_n, _orig=_f, **kw):
            if _state["allow"]:
                return _orig(url, *a, **kw)
            _hit(f"webbrowser.{_name}({url!r})")
            return True
        _wb._sd_guard = True
        setattr(webbrowser, _n, _wb)


def _patch_after_done(mod):
    f = getattr(mod, "_suspend", None)
    if f is None or getattr(f, "_sd_guard", False):
        return

    def _suspend(*a, **kw):
        if _state["allow"]:
            return f(*a, **kw)
        _hit("after_done._suspend (SetSuspendState)")
        return True

    _suspend._sd_guard = True
    mod._suspend = _suspend


import importlib.abc  # noqa: E402

_PATCHERS = {"app.after_done": _patch_after_done}


class _PostImportFinder(importlib.abc.MetaPathFinder):
    _sd_no_open = True

    def find_spec(self, fullname, path, target=None):
        if fullname not in _PATCHERS:
            return None
        for finder in sys.meta_path:
            if finder is self or getattr(finder, "_sd_no_open", False):
                continue
            spec = getattr(finder, "find_spec", lambda *a: None)(fullname, path, target)
            if spec is not None and spec.loader is not None:
                orig_exec = spec.loader.exec_module

                def exec_module(module, _orig=orig_exec, _name=fullname):
                    _orig(module)
                    _PATCHERS[_name](module)

                try:
                    spec.loader.exec_module = exec_module
                except Exception:
                    pass
                return spec
        return None


for _name, _fn in _PATCHERS.items():
    if _name in sys.modules:
        _fn(sys.modules[_name])
if not any(getattr(f, "_sd_no_open", False) for f in sys.meta_path):
    sys.meta_path.insert(0, _PostImportFinder())


@contextlib.contextmanager
def allow_real_open():
    _state["allow"] = True
    try:
        yield
    finally:
        _state["allow"] = False
