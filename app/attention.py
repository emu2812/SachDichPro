"""T5 (v1.6.7, user 2026-11-26 22:56): giu may thuc khi dang dich + bao xong.

1. GIU MAY THUC: SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
   khi co dot dang chay (khong tam dung); tra ve ES_CONTINUOUS khi xong / dung /
   loi / tam dung / thoat app. KHONG dung ES_DISPLAY_REQUIRED: man hinh van tu
   tat nhu thuong, chi may khong ngu. Trang thai gan voi LUONG goi ham -> GUI
   chi goi tu luong chinh (Tk). App chet dot ngot -> Windows tu bo yeu cau khi
   tien trinh ket thuc (khong de may thuc mai).
2. BAO XONG / CAN BAN: tieng he thong (winsound.MessageBeep), nhay nut tren
   thanh tac vu toi khi user bam vao app (FlashWindowEx FLASHW_ALL |
   FLASHW_TIMERNOFG), thong bao nho cua Windows qua bong bong khay he thong
   (Shell_NotifyIconW NIF_INFO - Windows 10 hien thanh thong bao, KHONG can
   cai them gi). Moi kenh loi -> bo qua kenh do (fail soft), bao lai kenh nao
   chay duoc de GUI noi ro 1 lan.

Moi lenh Win32 di qua 1 lop `Win32Api` thay duoc (tests/test_t5_attention.py
gia lap tren Linux). Ngoai Windows: `default_api()` tra None -> moi thu la
no-op, khong bao gio raise.
"""

import os
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002  # KHONG dung (giu de test kiem khong co bit nay)

MB_ICONASTERISK = 0x40  # am "thong tin" (xong)
MB_ICONEXCLAMATION = 0x30  # am "chu y" (can ban / loi)

FLASHW_ALL = 0x3
FLASHW_TIMERNOFG = 0xC

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_ICON, NIF_TIP, NIF_INFO = 0x2, 0x4, 0x10
NIIF_INFO, NIIF_WARNING = 0x1, 0x2

TRAY_UID = 0x5D7  # id rieng cua bieu tuong bong bong (1 bieu tuong / app)
TOAST_KEEP_MS = 20000  # go bieu tuong sau 20 s (thong bao da nam o Action Center)

KINDS = ("done", "partial", "captcha", "consent", "error")


class Win32Api:
    """Lop goi Win32 that (ctypes). Moi ham tra True/False hoac gia tri, loi
    -> raise de lop tren bat (va ghi nhan kenh hong)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ct = ctypes
        self._wt = wintypes
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self.kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
        self.kernel32.SetThreadExecutionState.restype = wintypes.DWORD
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.shell32.ExtractIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT]
        self.shell32.ExtractIconW.restype = wintypes.HICON
        self.user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetAncestor.restype = wintypes.HWND

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("hwnd", wintypes.HWND),
                ("dwFlags", wintypes.DWORD),
                ("uCount", wintypes.UINT),
                ("dwTimeout", wintypes.DWORD),
            ]

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uTimeoutOrVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", GUID),
                ("hBalloonIcon", wintypes.HICON),
            ]

        self._FLASHWINFO = FLASHWINFO
        self._NID = NOTIFYICONDATAW
        self.user32.FlashWindowEx.argtypes = [ctypes.POINTER(FLASHWINFO)]
        self.shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        self.shell32.Shell_NotifyIconW.restype = wintypes.BOOL
        self._hicon = None

    # -- giu thuc
    def set_execution_state(self, flags):
        """Tra trang thai cu. NULL + GetLastError != 0 = that bai -> raise
        (trang thai cu = 0 van la thanh cong: luong chua tung dat co nao)."""
        self._ct.set_last_error(0)
        prev = int(self.kernel32.SetThreadExecutionState(flags) or 0)
        if prev == 0 and self._ct.get_last_error():
            raise OSError(self._ct.get_last_error(), "SetThreadExecutionState")
        return prev if prev else ES_CONTINUOUS

    # -- tieng
    def beep(self, mb_type):
        import winsound

        winsound.MessageBeep(mb_type)
        return True

    # -- nhay thanh tac vu
    def is_foreground(self, hwnd):
        fg = self.user32.GetForegroundWindow()
        if not fg:
            return False
        root = self.user32.GetAncestor(fg, 2) or fg  # GA_ROOT
        return int(root) == int(hwnd) or int(fg) == int(hwnd)

    def flash(self, hwnd):
        fi = self._FLASHWINFO(self._ct.sizeof(self._FLASHWINFO), hwnd, FLASHW_ALL | FLASHW_TIMERNOFG, 0, 0)
        self.user32.FlashWindowEx(self._ct.byref(fi))
        return True

    # -- thong bao Windows (bong bong khay he thong)
    def _icon(self):
        if self._hicon is None:
            h = None
            try:
                h = self.shell32.ExtractIconW(None, sys.executable, 0)
                if int(h or 0) <= 1:
                    h = None
            except Exception:  # noqa: BLE001
                h = None
            if not h:
                self.user32.LoadIconW.restype = self._wt.HICON
                h = self.user32.LoadIconW(None, self._ct.c_void_p(32512))  # IDI_APPLICATION
            self._hicon = h
        return self._hicon

    def _nid(self, hwnd):
        nid = self._NID()
        nid.cbSize = self._ct.sizeof(self._NID)
        nid.hWnd = hwnd
        nid.uID = TRAY_UID
        return nid

    def toast(self, hwnd, title, body, warn, tip):
        nid = self._nid(hwnd)
        nid.uFlags = NIF_ICON | NIF_TIP | NIF_INFO
        nid.hIcon = self._icon()
        nid.szTip = tip[:127]
        nid.szInfo = body[:255]
        nid.szInfoTitle = title[:63]
        nid.dwInfoFlags = NIIF_WARNING if warn else NIIF_INFO
        ok = bool(self.shell32.Shell_NotifyIconW(NIM_MODIFY, self._ct.byref(nid)))
        if not ok:
            ok = bool(self.shell32.Shell_NotifyIconW(NIM_ADD, self._ct.byref(nid)))
        return ok

    def remove_toast(self, hwnd):
        nid = self._nid(hwnd)
        return bool(self.shell32.Shell_NotifyIconW(NIM_DELETE, self._ct.byref(nid)))


def default_api():
    """Win32Api that tren Windows; noi khac (hoac ctypes loi) -> None."""
    if os.name != "nt":
        return None
    try:
        return Win32Api()
    except Exception:  # noqa: BLE001
        return None


class KeepAwake:
    """Giu may khong ngu. set(True/False) chi goi Win32 khi DOI trang thai.
    Goi tu 1 luong duy nhat (luong chinh GUI)."""

    def __init__(self, api=None):
        self.api = api
        self.held = False
        self.failed = False  # Windows tu choi (tra 0) -> GUI bao 1 lan

    def set(self, want):
        want = bool(want)
        if want == self.held or self.api is None:
            return self.held
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if want else ES_CONTINUOUS
        try:
            prev = self.api.set_execution_state(flags)
        except Exception:  # noqa: BLE001
            prev = 0
        if want:
            if prev:
                self.held = True
            else:
                self.failed = True
        else:
            # Tha luon coi la da tha (ke ca loi): khong bao gio giu lai yeu cau cu.
            self.held = False
        return self.held

    def release(self):
        if self.api is None:
            self.held = False
            return
        if self.held:
            self.set(False)
        self.held = False


class Notifier:
    """Bao 1 su kien cho user qua 3 kenh. notify() tra dict kenh -> True/False
    (None = kenh tat / khong can vi app dang o tren cung)."""

    def __init__(self, api=None):
        self.api = api
        self.toast_shown = False
        self.broken = set()  # kenh da loi 1 lan (GUI bao 1 lan)

    def notify(self, hwnd, kind, title, body, tip="SachDich Pro", sound=True, flash=True, toast=True):
        res = {"sound": None, "flash": None, "toast": None, "foreground": None}
        if self.api is None:
            return res
        warn = kind not in ("done",)
        try:
            fg = bool(hwnd) and self.api.is_foreground(hwnd)
        except Exception:  # noqa: BLE001
            fg = False
        res["foreground"] = fg
        if sound:
            res["sound"] = self._try("sound", self.api.beep, MB_ICONEXCLAMATION if warn else MB_ICONASTERISK)
        # User dang nhin app -> khong nhay / khong bong bong (tieng la du).
        if flash and hwnd and not fg:
            res["flash"] = self._try("flash", self.api.flash, hwnd)
        if toast and hwnd and not fg:
            ok = self._try("toast", self.api.toast, hwnd, title, body, warn, tip)
            res["toast"] = ok
            self.toast_shown = self.toast_shown or bool(ok)
        return res

    def remove_toast(self, hwnd):
        if self.api is None or not self.toast_shown or not hwnd:
            self.toast_shown = False
            return
        try:
            self.api.remove_toast(hwnd)
        except Exception:  # noqa: BLE001
            pass
        self.toast_shown = False

    def _try(self, name, fn, *a):
        try:
            ok = bool(fn(*a))
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            self.broken.add(name)
        return ok
