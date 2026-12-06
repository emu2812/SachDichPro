"""Cach ly DUONG TRINH DUYET Google cho bo test (realfix B, realpc D1/D10).

Van de that (may that cua nguoi dung, 2026-11-24): test_audit_fixes / test_logic thay
``tr_mod._google_translate`` bang ham gia, nhung khi pywebview co cai (nhu app
that) ``Translator._call_provider("google")`` di qua worker WebView2 THAT ->
request that toi translate.google.com tu IP nha user -> cua so CAPTCHA hien
tren man hinh, test cho > 20 phut. ``tests/_isolate.py`` (worker C) chan socket
TRONG tien trinh test, nhung KHONG chan duoc tien trinh con (worker WebView2,
Chrome/Edge that) - module nay lo phan do.

DUNG (sau ``import _isolate`` neu file co dung, TRUOC hoac SAU ``import app``
deu duoc)::

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _no_browser  # noqa: E402,F401

Khi import:
  1. Dat ``SACHDICH_NO_BROWSER=1`` -> app tu tat duong trinh duyet (co
     ``google_browser.browser_disabled()``; reset_batch_flags KHONG xoa duoc).
     Tien trinh con thua ke bien nay (worker that tu choi tao WebView2).
  2. Gai bay (tripwire) - neu lop bao ve cua app bi vuot qua thi test CHET TO:
     - spawn worker trinh duyet THAT (lenh mac dinh ``-m app.google_browser`` /
       ``--google-browser-worker``) -> ``BrowserTripwire``;
     - ``system_browser.build_clients`` tra ve trinh duyet that de chay ->
       ``BrowserTripwire``.
     ``BrowserTripwire`` ke thua ``BaseException`` (khong phai Exception) ->
     cac ``except Exception`` cua app khong nuot duoc. Moi lan dinh bay duoc
     ghi vao ``HITS`` va in ``[NO_BROWSER] TRIPWIRE ...`` ra stderr.
  Worker GIA trong test (truyen ``cmd=`` rieng) va driver/CDP GIA khong bi anh
  huong.

API: HITS (list), BrowserTripwire, allow_real_worker() (context manager - chi
cho test co chu dich kiem worker that tren may KHONG co WebView2).
"""

import contextlib
import importlib.abc
import os
import sys

os.environ["SACHDICH_NO_BROWSER"] = "1"

# V168-NEXT-2: test KHONG BAO GIO mo cua so/chuong trinh ngoai (FineReader, Chrome...)
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _no_open  # noqa: E402,F401

HITS = []
_state = {"allow": False}


class BrowserTripwire(BaseException):
    """Test vua dinh toi trinh duyet/worker THAT (khong bao gio duoc xay ra)."""


def _trip(what):
    HITS.append(what)
    try:
        print(f"[NO_BROWSER] TRIPWIRE: {what}", file=sys.stderr, flush=True)
    except Exception:
        pass
    raise BrowserTripwire(what)


def _is_real_worker_cmd(cmd):
    parts = [str(c) for c in (cmd or [])]
    return "app.google_browser" in parts or "--google-browser-worker" in parts


def _patch_google_browser(mod):
    cls = getattr(mod, "GoogleBrowserWorker", None)
    if cls is None or getattr(cls, "_no_browser_patched", False):
        return
    orig_popen = cls._popen

    def _popen(self, cmd, **kw):
        if _is_real_worker_cmd(cmd) and not _state["allow"]:
            _trip(f"spawn worker trinh duyet THAT: {cmd}")
        return orig_popen(self, cmd, **kw)

    cls._popen = _popen
    cls._no_browser_patched = True


def _patch_system_browser(mod):
    orig = getattr(mod, "build_clients", None)
    if orig is None or getattr(orig, "_no_browser_patched", False):
        return

    def build_clients(settings, *a, **kw):
        out = orig(settings, *a, **kw)
        if out and not _state["allow"]:
            _trip(f"build_clients tra ve trinh duyet THAT: {[c[0] for c in out]}")
        return out

    build_clients._no_browser_patched = True
    mod.build_clients = build_clients


_PATCHERS = {"app.google_browser": _patch_google_browser, "app.system_browser": _patch_system_browser}


class _PostImportFinder(importlib.abc.MetaPathFinder):
    """Va module app.* NGAY SAU khi no duoc nap (khong bat buoc thu tu import)."""

    def find_spec(self, fullname, path, target=None):
        if fullname not in _PATCHERS:
            return None
        for finder in sys.meta_path:
            if finder is self:
                continue
            spec = getattr(finder, "find_spec", lambda *a: None)(fullname, path, target)
            if spec is not None and spec.loader is not None:
                loader = spec.loader
                orig_exec = loader.exec_module

                def exec_module(module, _orig=orig_exec, _name=fullname):
                    _orig(module)
                    _PATCHERS[_name](module)

                try:
                    loader.exec_module = exec_module
                except Exception:
                    return spec
                return spec
        return None


for _name, _fn in _PATCHERS.items():
    if _name in sys.modules:
        _fn(sys.modules[_name])
if not any(isinstance(f, _PostImportFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _PostImportFinder())


@contextlib.contextmanager
def allow_real_worker():
    """Tam cho phep worker THAT (va bo SACHDICH_NO_BROWSER) - chi dung tren
    may khong co backend WebView2 de kiem duong 'thieu WebView2'."""
    old_env = os.environ.pop("SACHDICH_NO_BROWSER", None)
    _state["allow"] = True
    try:
        yield
    finally:
        _state["allow"] = False
        if old_env is not None:
            os.environ["SACHDICH_NO_BROWSER"] = old_env
