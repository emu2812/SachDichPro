"""P5 (v1.6.7, user 2026-11-26 22:57-22:59): "Nhuong may" / "Toan luc".

User hay dung may khi dang dich, TRU 00:00-05:30 (may ranh). Ba muc:

1. NHUONG MAY (mac dinh khi co nguoi dung may): tien trinh SachDich Pro +
   tien trinh con tinh toan (tesseract, llama-server) o muc uu tien Below
   normal, 2 luong (perf_policy.set_thread_cap(2)).
2. TOAN LUC theo khung gio (mac dinh 00:00-05:30, doi duoc, qua nua dem
   dung): Normal, so luong mac dinh = min(4, CPU) (set_thread_cap(None)).
3. ROI MAY: khong co thao tac chuot/ban phim >= 10 phut (GetLastInputInfo)
   -> Toan luc; co thao tac lai -> Nhuong may o lan kiem ke tiep (1 s).

KHONG BAO GIO dung IDLE / HIGH / REALTIME. So luong + do uu tien CHI doi toc
do, KHONG doi ket qua (do that byte-identical: PERF REPORT 1d + P5 REPORT).
Doi so luong GIUA trang/khoi: chi HEN (perf_policy.request_thread_cap) - ap o
diem an toan ke tiep (dau trang OCR / truoc khoi dich ke tiep); llama-server
(-t doc luc khoi dong) duoc khoi lai giua 2 trang (ocr_vlm.second_read).

Do uu tien Below normal cua tien trinh app duoc Windows truyen cho MOI tien
trinh con khong tu dat muc uu tien -> trinh duyet / trinh xem PDF ma app mo
se bi cham theo. `install_launch_guard()` chan dieu do: moi tien trinh con
KHONG tu dat muc uu tien duoc tao o Normal (boc _winapi.CreateProcess), va
os.startfile (mo file / webbrowser) chay trong luc tam dua app ve Normal.
Tien trinh con tinh toan tu dat co (perf_policy.child_priority_flag).

Moi lenh Win32 qua 1 lop `Win32Api` thay duoc (tests/test_p5_speed.py gia
lap). Ngoai Windows: default_api() = None -> chi doi so luong, khong raise.
"""

import os
import threading
import time

from . import perf_policy

MODES = ("auto", "yield", "full")
DEFAULT_MODE = "auto"
DEFAULT_FROM = "00:00"
DEFAULT_TO = "05:30"
IDLE_FULL_S = 600  # roi may >= 10 phut -> Toan luc (user 22:59)
TICK_S = 1.0  # kiem 1 lan / giay -> co thao tac lai thi Nhuong may trong <= ~1,2 s

BELOW_NORMAL = perf_policy.BELOW_NORMAL_PRIORITY_CLASS
NORMAL = perf_policy.NORMAL_PRIORITY_CLASS
_FORBIDDEN = 0x00000040 | 0x00000080 | 0x00000100  # IDLE, HIGH, REALTIME


class Win32Api:
    """Goi Win32 that (ctypes). Loi -> raise (lop tren bat, ghi nhan 1 lan)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ct = ctypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        self._LII = LASTINPUTINFO
        self.user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        self.user32.GetLastInputInfo.restype = wintypes.BOOL
        self.kernel32.GetTickCount.restype = wintypes.DWORD
        self.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        self.kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel32.SetPriorityClass.restype = wintypes.BOOL
        self.kernel32.GetPriorityClass.argtypes = [wintypes.HANDLE]
        self.kernel32.GetPriorityClass.restype = wintypes.DWORD

    def idle_seconds(self):
        lii = self._LII()
        lii.cbSize = self._ct.sizeof(self._LII)
        if not self.user32.GetLastInputInfo(self._ct.byref(lii)):
            raise OSError(self._ct.get_last_error(), "GetLastInputInfo")
        # GetTickCount quay vong sau 49,7 ngay -> tru theo modulo 2^32
        return ((self.kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0

    def set_priority(self, cls):
        if cls & _FORBIDDEN:
            raise ValueError("forbidden priority class")
        if not self.kernel32.SetPriorityClass(self.kernel32.GetCurrentProcess(), cls):
            raise OSError(self._ct.get_last_error(), "SetPriorityClass")
        return True

    def get_priority(self):
        return int(self.kernel32.GetPriorityClass(self.kernel32.GetCurrentProcess()))


def default_api():
    if os.name != "nt":
        return None
    try:
        return Win32Api()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ gio
def parse_hhmm(s):
    """'0:00' / '00:00' / '5:30' / '23:59' -> phut trong ngay; sai -> None."""
    s = str(s or "").strip().replace("h", ":").replace(".", ":")
    if ":" not in s:
        return None
    h, _, m = s.partition(":")
    if not (h.isdigit() and m.isdigit()) or len(m) != 2 or not 1 <= len(h) <= 2:
        return None
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


def fmt_hhmm(minutes):
    minutes = int(minutes) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def in_window(now_min, start, end):
    """Khung [start, end) theo phut; end < start = qua nua dem; start == end = rong."""
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= now_min < end
    return now_min >= start or now_min < end


def settings_view(settings):
    """Doc cai dat toc do (gia tri sai -> mac dinh; khong sua dict)."""
    s = settings or {}
    mode = s.get("speed_mode", DEFAULT_MODE)
    if mode not in MODES:
        mode = DEFAULT_MODE
    a = parse_hhmm(s.get("full_power_from", DEFAULT_FROM))
    b = parse_hhmm(s.get("full_power_to", DEFAULT_TO))
    if a is None or b is None:
        a, b = parse_hhmm(DEFAULT_FROM), parse_hhmm(DEFAULT_TO)
    return {
        "mode": mode,
        "window_on": bool(s.get("full_power_window", True)),
        "from": a,
        "to": b,
        "idle_on": bool(s.get("full_power_idle", True)),
    }


class Decision(tuple):
    """(mode, reason, until): mode 'yield'|'full'; reason 'manual'|'window'|
    'idle'|'busy_user'; until = 'HH:MM' (chi khi reason == 'window')."""

    def __new__(cls, mode, reason, until=None):
        return super().__new__(cls, (mode, reason, until))

    mode = property(lambda self: self[0])
    reason = property(lambda self: self[1])
    until = property(lambda self: self[2])


def decide(settings, now=None, idle_s=None):
    """now: time.struct_time (gio dia phuong) / None = bay gio. idle_s: giay
    khong thao tac (None = khong biet -> coi nhu dang co nguoi dung)."""
    v = settings_view(settings)
    if v["mode"] == "yield":
        return Decision("yield", "manual")
    if v["mode"] == "full":
        return Decision("full", "manual")
    lt = now if now is not None else time.localtime()
    now_min = lt.tm_hour * 60 + lt.tm_min
    if v["window_on"] and in_window(now_min, v["from"], v["to"]):
        return Decision("full", "window", fmt_hhmm(v["to"]))
    if v["idle_on"] and idle_s is not None and idle_s >= IDLE_FULL_S:
        return Decision("full", "idle")
    return Decision("yield", "busy_user")


# ------------------------------------------------------------------ ap dung
_proc_lock = threading.Lock()
# muc uu tien tien trinh app: "cls" = muc Governor MUON (None = chua dat);
# "launching" = so lenh mo file/trinh duyet dang chay (luc do app tam o Normal).
_proc = {"api": None, "cls": None, "launching": 0}


def _set_proc_priority(api, cls):
    """Khong giu khoa trong luc goi Win32 lau; dang mo file -> chi ghi muc muon,
    _LaunchNormal.__exit__ se dat lai."""
    with _proc_lock:
        _proc["api"] = api
        _proc["cls"] = cls
        if _proc["launching"] and cls == BELOW_NORMAL:
            return True
    api.set_priority(cls)
    return True


class Governor:
    """Goi tick() tu LUONG CHINH (GUI, ~1 lan/giay). Chi goi Win32 khi DOI.

    Muc uu tien tien trinh app: Below normal CHI khi dang Nhuong may VA dang
    co viec (dot dich / ghi PDF); khong co viec -> Normal (giao dien, trinh
    xem file mo luc ranh khong bi cham)."""

    def __init__(self, api=None, clock=None):
        self.api = api
        self.clock = clock  # test: ham tra struct_time
        self.decision = None
        self.applied_cls = None
        self.prio_failed = False
        self.idle_failed = False
        self.changes = []  # (monotonic, mode, reason) - log/test

    def idle_seconds(self):
        if self.api is None or self.idle_failed:
            return None
        try:
            return float(self.api.idle_seconds())
        except Exception:  # noqa: BLE001
            self.idle_failed = True  # 1 lan: sau do coi nhu luon co nguoi dung (an toan)
            return None

    def tick(self, settings, busy):
        now = self.clock() if self.clock else None
        d = decide(settings, now, self.idle_seconds())
        if self.decision is None or d.mode != self.decision.mode:
            self.changes.append((time.monotonic(), d.mode, d.reason))
        self.decision = d
        y = d.mode == "yield"
        perf_policy.set_yield(y)  # tien trinh con tinh toan (+ llama dang chay) - chi goi hook khi doi
        self._apply_priority(BELOW_NORMAL if (y and busy) else NORMAL)
        cap = perf_policy.YIELD_THREADS if y else None
        if busy:
            # dang dich: trang/khoi dang chay giu so luong cu, ap o diem an toan ke tiep
            pend, pval = perf_policy.pending_thread_cap()
            if (pend and pval != cap) or (not pend and cap != perf_policy.thread_cap()):
                perf_policy.request_thread_cap(cap)
        else:
            perf_policy.set_thread_cap(cap)
        return d

    def _apply_priority(self, cls):
        if cls == self.applied_cls or self.api is None or self.prio_failed:
            return
        try:
            _set_proc_priority(self.api, cls)
            self.applied_cls = cls
        except Exception:  # noqa: BLE001
            self.prio_failed = True  # fail soft: van doi so luong; GUI bao 1 lan

    def shutdown(self):
        """Thoat app: tra tien trinh ve Normal (khong de lai trang thai)."""
        if self.api is not None and not self.prio_failed and self.applied_cls not in (None, NORMAL):
            try:
                _set_proc_priority(self.api, NORMAL)
                self.applied_cls = NORMAL
            except Exception:  # noqa: BLE001
                pass


# ------------------------------------------------------------------ tien trinh con cua user
def _yielding_now():
    with _proc_lock:
        return _proc["cls"] == BELOW_NORMAL


class _LaunchNormal:
    """with _LaunchNormal(): tam dua app ve Normal (os.startfile / ShellExecute
    khong nhan co uu tien -> trinh xem file / trinh duyet duoc tao o Normal).
    KHONG giu khoa trong luc mo (ShellExecute co the lau) -> GUI khong treo."""

    def __enter__(self):
        with _proc_lock:
            _proc["launching"] += 1
            api = _proc["api"] if _proc["cls"] == BELOW_NORMAL else None
        if api is not None:
            try:
                api.set_priority(NORMAL)
            except Exception:  # noqa: BLE001
                pass
        return self

    def __exit__(self, *exc):
        with _proc_lock:
            _proc["launching"] = max(0, _proc["launching"] - 1)
            api = _proc["api"] if (_proc["cls"] == BELOW_NORMAL and not _proc["launching"]) else None
        if api is not None:
            try:
                api.set_priority(BELOW_NORMAL)
            except Exception:  # noqa: BLE001
                pass
        return False


def launch_normal():
    return _LaunchNormal()


def install_launch_guard(winapi_mod=None, os_mod=None):
    """Boc _winapi.CreateProcess + os.startfile (1 lan). Tra True neu da boc.
    Tien trinh con KHONG tu dat co uu tien + app dang Nhuong may -> them
    NORMAL_PRIORITY_CLASS (khong de trinh duyet / trinh xem PDF bi cham)."""
    if winapi_mod is None:
        if os.name != "nt":
            return False
        try:
            import _winapi as winapi_mod
        except ImportError:
            return False
    os_mod = os_mod if os_mod is not None else os
    ok = False
    orig = getattr(winapi_mod, "CreateProcess", None)
    if orig is not None and not getattr(orig, "_sd_p5", False):

        def CreateProcess(*a, _orig=orig):
            try:
                if len(a) >= 6 and _yielding_now():
                    fl = int(a[5] or 0)
                    if not fl & perf_policy.PRIORITY_CLASS_MASK:
                        a = a[:5] + (fl | NORMAL,) + a[6:]
            except Exception:  # noqa: BLE001
                pass
            return _orig(*a)

        CreateProcess._sd_p5 = True
        winapi_mod.CreateProcess = CreateProcess
        ok = True
    elif orig is not None:
        ok = True
    sf = getattr(os_mod, "startfile", None)
    if sf is not None and not getattr(sf, "_sd_p5", False):

        def startfile(*a, _orig=sf, **k):
            with launch_normal():
                return _orig(*a, **k)

        startfile._sd_p5 = True
        os_mod.startfile = startfile
        ok = True
    return ok
