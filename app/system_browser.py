"""Google Dich trong TRINH DUYET THAT cua may (Chrome / Edge / Brave /
Coc Coc / Opera / Vivaldi) qua Chrome DevTools Protocol - fix44.

Quyet dinh cua user (2026-11-23): Google Dich phai mo trong trinh duyet
MAC DINH cua may (thay vi cua so WebView2 rieng cua app). Module nay la
backend chinh cho Google; WebView2 (google_browser.PyWebViewDriver) chi
con la du phong, roi den duong requests + trinh duyet he thong + hop
thoai.

Hai che do:

1. HO SO RIENG (mac dinh, 0 buoc cho user): chay exe THAT cua trinh
   duyet da cai voi ``--user-data-dir`` rieng cua app
   (``%LOCALAPPDATA%\\SachDichPro\\browser-profile\\<trinh duyet>``) +
   ``--remote-debugging-port=0`` (cong ngau nhien, chi 127.0.0.1). Chrome
   136+ KHONG cho bat cong debug tren thu muc du lieu MAC DINH (chong
   phan mem danh cap cookie - xem developer.chrome.com/blog/
   remote-debugging-port), nen ho so rieng la cach DUNG va duy nhat de
   tu dong hoa khong can user thao tac. Ho so that cua user KHONG BAO
   GIO bi dong toi. Cua so thu nho khi dich binh thuong, HIEN + dua len
   truoc khi Google doi xac minh (CAPTCHA) de user tu tich.

2. HO SO HANG NGAY (tuy chon, user cho phep 2026-11-23): Chrome 144+ co
   cong tac chinh thuc chrome://inspect/#remote-debugging. User bat 1 lan
   -> Chrome chay may chu debug trong chinh ho so dang dung, ghi cong vao
   file ``DevToolsActivePort`` trong thu muc User Data. App doc file do,
   kiem tra cong con nghe that (file co the cu), noi websocket cap
   trinh duyet; Chrome hien hop "Cho phep" (Allow) - user bam. App chi
   tao va dieu khien TAB RIENG cua no (Target.createTarget), khong doc
   cookie, tab khac, lich su; cuoi dot chi dong tab cua minh, KHONG BAO
   GIO dong trinh duyet cua user. App KHONG sua Local State/Preferences
   hay lach bao ve cua Chrome bang bat ky cach nao. Cong tac tat / Chrome
   cu / user tu choi -> thong bao ro + tu chuyen sang che do 1.

Quy tac doc-chi (giong backend WebView2): chi Page.navigate toi URL dich
va Runtime.evaluate doc ket qua/URL/chu trang. Khong click, khong dien
form, khong giai CAPTCHA.

Websocket client toi gian (RFC 6455, chi thu vien chuan) viet o day de
khong them phu thuoc.
"""

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

from . import config
from .error_codes import VerificationDeferredError, log_event
from .google_browser import (
    DEFAULT_TIMEOUT,
    GoogleBrowserSession,
    GoogleBrowserTimeoutError,
    GoogleBrowserUnavailableError,
    WebViewDriver,
    browser_disabled,
    browser_disabled_reason,
)

__all__ = [
    "BrowserInfo",
    "CdpConnection",
    "CdpError",
    "DedicatedProfileDriver",
    "RealProfileDriver",
    "SystemBrowserClient",
    "detect_browsers",
    "detect_default_browser",
    "open_inspect_page",
    "real_profile_status",
    "resolve_browser",
    "validate_custom_browser",
]

INSPECT_URL = "chrome://inspect/#remote-debugging"
DEVTOOLS_PORT_FILE = "DevToolsActivePort"
# realfix B (realpc W5, Chrome 158 that): tab RIENG cua app duoc ghi lai trong ho
# so rieng -> mo lai app thi dung lai DUNG tab do du no dang o trang nao
# (chrome-error://, google.com/sorry?continue=..., trang khac) - khong mo tab
# thu 2. Chi ho so RIENG cua app (khong bao gio ho so hang ngay cua user).
TARGET_FILE = "sachdich_target.json"
# Tab ma app duoc phep NHAN LAI khi khong con ghi chep tab cua minh (tab do
# lenh mo trinh duyet tao ra / tab Google Dich / trang chan / trang loi mang).
# GWIN P7 (G8): trang dong y cookie trong HO SO RIENG cua app cung nhan lai duoc.
_REUSABLE_URL_MARKERS = ("translate.google.", "google.com/sorry", "chrome-error://", "consent.google.")
_PROFILE_ROOT_NAME = "browser-profile"

# ------------------------------------------------------------------ websocket toi gian


class WebSocketError(RuntimeError):
    pass


def _ws_send_request(url, timeout=10.0):
    """Mo TCP + gui yeu cau bat tay websocket (chua doc tra loi). Tra (sock, key).
    MINORFIX-C F3: tach rieng de che do ho so hang ngay GIU lai dung 1 ket noi
    dang cho user bam "Cho phep" (khong mo ket noi moi -> khong chong hop)."""
    u = urlparse(url)
    if u.scheme != "ws":
        raise WebSocketError(f"chi ho tro ws:// cuc bo, nhan {u.scheme}")
    host = u.hostname or "127.0.0.1"
    # Port VI installed_browser.Protocol: CHI noi toi trinh duyet tren
    # chinh may nay (cong debug khong bao gio duoc di ra mang).
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise WebSocketError(f"chi cho phep cong dieu khien cuc bo, tu choi {host}")
    port = u.port or 80
    path = (u.path or "/") + (("?" + u.query) if u.query else "")
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(req.encode("ascii"))
    except BaseException:
        sock.close()
        raise
    return sock, key


def _ws_read_reply(sock, key, wait):
    """Doc tra loi bat tay (cho toi ``wait`` giay). Tra phan du sau header.
    Het gio -> socket.timeout (TimeoutError); sai -> WebSocketError."""
    sock.settimeout(wait)
    resp = b""
    while b"\r\n\r\n" not in resp:
        chunk = sock.recv(4096)
        if not chunk:
            raise WebSocketError("may chu dong ket noi khi bat tay websocket")
        resp += chunk
        if len(resp) > 65536:
            raise WebSocketError("tra loi bat tay qua dai")
    head, rest = resp.split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").split("\r\n")
    if " 101 " not in (lines[0] + " "):
        raise WebSocketError(f"bat tay websocket that bai: {lines[0][:80]}")
    expect = base64.b64encode(
        hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    ).decode()
    accept = ""
    for line in lines[1:]:
        k, _, v = line.partition(":")
        if k.strip().lower() == "sec-websocket-accept":
            accept = v.strip()
    if accept != expect:
        raise WebSocketError("Sec-WebSocket-Accept sai")
    return rest


class _WebSocket:
    """Client websocket RFC 6455 toi gian: text frame, mask phia client,
    ghep fragment, tra loi ping, khong extension. Du cho CDP cuc bo."""

    def __init__(self, url, timeout=10.0, handshake_timeout=None, ready=None):
        if ready is not None:
            # MINORFIX-C F3: ket noi DA bat tay xong (Chrome da duoc user cho phep).
            self.sock, self._buf = ready
        else:
            sock, key = _ws_send_request(url, timeout=timeout)
            try:
                self._buf = _ws_read_reply(
                    sock, key, handshake_timeout if handshake_timeout is not None else timeout
                )
            except BaseException:
                sock.close()
                raise
            self.sock = sock
        self.sock.settimeout(timeout)
        self._closed = False
        self._send_lock = threading.Lock()

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise WebSocketError("ket noi websocket bi dong")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _send_frame(self, opcode, payload):
        header = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header += bytes([0x80 | n])
        elif n < 65536:
            header += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            header += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self._send_lock:
            self.sock.sendall(header + mask + masked)

    def send_text(self, text):
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self, timeout=None):
        if timeout is not None:
            self.sock.settimeout(timeout)
        parts = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            if b2 & 0x80:
                mk = self._recv_exact(4)
                data = bytes(b ^ mk[i % 4] for i, b in enumerate(self._recv_exact(n)))
            else:
                data = self._recv_exact(n)
            if opcode == 0x8:
                self._closed = True
                raise WebSocketError("trinh duyet dong ket noi")
            if opcode == 0x9:
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            parts.append(data)
            if fin:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        if self._closed:
            try:
                self.sock.close()
            except Exception:
                pass
            return
        self._closed = True
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# ------------------------------------------------------------------ CDP


class CdpError(RuntimeError):
    pass


class CdpConnection:
    """1 ket noi CDP cap trinh duyet (browser websocket). Gui lenh co id,
    doc den khi gap dung id (bo qua event). An toan nhieu luong (khoa)."""

    def __init__(self, ws_url, timeout=15.0, handshake_timeout=None, ready=None):
        self.ws = _WebSocket(ws_url, timeout=timeout, handshake_timeout=handshake_timeout, ready=ready)
        self._id = 0
        self._lock = threading.Lock()
        self.timeout = timeout

    def send(self, method, params=None, session_id=None, timeout=None):
        with self._lock:
            self._id += 1
            mid = self._id
            msg = {"id": mid, "method": method, "params": params or {}}
            if session_id:
                msg["sessionId"] = session_id
            self.ws.send_text(json.dumps(msg))
            deadline = time.time() + (timeout or self.timeout)
            while True:
                left = deadline - time.time()
                if left <= 0:
                    raise CdpError(f"{method}: het thoi gian cho tra loi")
                try:
                    raw = self.ws.recv_text(timeout=left)
                except TimeoutError:
                    raise CdpError(f"{method}: het thoi gian cho tra loi") from None
                try:
                    data = json.loads(raw)
                except ValueError:
                    continue
                if data.get("id") != mid:
                    continue
                if "error" in data:
                    err = data["error"] or {}
                    raise CdpError(f"{method}: {err.get('message') or err}")
                return data.get("result") or {}

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def read_devtools_port_file(user_data_dir):
    """Doc DevToolsActivePort: dong 1 = cong, dong 2 = duong dan ws cua
    trinh duyet. Tra (port, path) hoac None."""
    p = os.path.join(user_data_dir, DEVTOOLS_PORT_FILE)
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f.read().splitlines() if x.strip()]
        port = int(lines[0])
        path = lines[1] if len(lines) > 1 else ""
        if not (0 < port < 65536):
            return None
        if path and not path.startswith("/"):
            path = "/" + path
        return port, path
    except Exception:
        return None


def port_listening(port, host="127.0.0.1", timeout=1.0):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


# ------------------------------------------------------------------ tim trinh duyet

# key -> (ten hien thi, ten exe, duong dan cai dat thuong gap (tuong doi
# goc LOCALAPPDATA / ProgramFiles / ProgramFiles(x86)), thu muc User
# Data cua ho so that (tuong doi LOCALAPPDATA; None = khong ho tro).
KNOWN_BROWSERS = {
    "chrome": (
        "Google Chrome",
        ("chrome.exe",),
        ("Google\\Chrome\\Application\\chrome.exe",),
        "Google\\Chrome\\User Data",
    ),
    "edge": (
        "Microsoft Edge",
        ("msedge.exe",),
        ("Microsoft\\Edge\\Application\\msedge.exe",),
        "Microsoft\\Edge\\User Data",
    ),
    "brave": (
        "Brave",
        ("brave.exe",),
        ("BraveSoftware\\Brave-Browser\\Application\\brave.exe",),
        "BraveSoftware\\Brave-Browser\\User Data",
    ),
    "coccoc": (
        "Cốc Cốc",
        ("browser.exe",),
        ("CocCoc\\Browser\\Application\\browser.exe",),
        "CocCoc\\Browser\\User Data",
    ),
    "opera": (
        "Opera",
        ("opera.exe", "launcher.exe"),
        ("Programs\\Opera\\opera.exe", "Programs\\Opera\\launcher.exe", "Opera\\launcher.exe"),
        None,
    ),
    "vivaldi": (
        "Vivaldi",
        ("vivaldi.exe",),
        ("Vivaldi\\Application\\vivaldi.exe",),
        "Vivaldi\\User Data",
    ),
}
_LINUX_NAMES = {
    "chrome": ("google-chrome", "google-chrome-stable"),
    "edge": ("microsoft-edge", "microsoft-edge-stable"),
    "brave": ("brave-browser", "brave"),
    "vivaldi": ("vivaldi", "vivaldi-stable"),
    "opera": ("opera",),
    "chromium": ("chromium", "chromium-browser"),
}
_NON_CHROMIUM_HINTS = ("firefox", "iexplore", "waterfox", "librewolf", "palemoon", "safari")


class BrowserInfo:
    __slots__ = ("key", "name", "exe", "chromium")

    def __init__(self, key, name, exe, chromium=True):
        self.key = key
        self.name = name
        self.exe = exe
        self.chromium = chromium

    def as_dict(self):
        return {"key": self.key, "name": self.name, "exe": self.exe, "chromium": self.chromium}

    def __repr__(self):
        return f"BrowserInfo({self.key!r}, {self.name!r}, {self.exe!r}, chromium={self.chromium})"


def classify_exe(exe):
    """Doan loai trinh duyet tu duong dan exe. Tra (key, name, chromium)."""
    low = (exe or "").replace("/", "\\").lower()
    base = low.rsplit("\\", 1)[-1]
    for hint in _NON_CHROMIUM_HINTS:
        if hint in low:
            return hint, hint.capitalize(), False
    if base == "browser.exe":
        if "coccoc" in low:
            return "coccoc", "Cốc Cốc", True
        if "yandex" in low:
            return "yandex", "Yandex Browser", True
        return "custom", base, True
    for key, (name, exes, _paths, _ud) in KNOWN_BROWSERS.items():
        if base in exes:
            return key, name, True
    if base.startswith("chrom"):
        return "chromium", "Chromium", True
    return "custom", os.path.basename(exe or ""), True


def _command_exe(cmd):
    """Lay duong dan exe tu 1 lenh dang '"C:\\x\\y.exe" --a "%1"'."""
    cmd = (cmd or "").strip()
    if not cmd:
        return ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else cmd.strip('"')
    low = cmd.lower()
    i = low.find(".exe")
    return cmd[: i + 4] if i >= 0 else cmd.split(" ")[0]


def _winreg():
    if os.name != "nt":
        return None
    try:
        import winreg

        return winreg
    except Exception:
        return None


def _reg_value(root, path, name=""):
    wr = _winreg()
    if wr is None:
        return None
    try:
        with wr.OpenKey(root, path) as k:
            val, _t = wr.QueryValueEx(k, name)
            return os.path.expandvars(str(val))
    except OSError:
        return None


def _reg_subkeys(root, path):
    wr = _winreg()
    if wr is None:
        return []
    out = []
    try:
        with wr.OpenKey(root, path) as k:
            i = 0
            while True:
                try:
                    out.append(wr.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    return out


def _windows_candidates():
    wr = _winreg()
    found = []
    if wr is not None:
        for root in (wr.HKEY_CURRENT_USER, wr.HKEY_LOCAL_MACHINE):
            for base in (
                "SOFTWARE\\Clients\\StartMenuInternet",
                "SOFTWARE\\WOW6432Node\\Clients\\StartMenuInternet",
            ):
                for sub in _reg_subkeys(root, base):
                    cmd = _reg_value(root, f"{base}\\{sub}\\shell\\open\\command")
                    exe = _command_exe(cmd)
                    if exe:
                        found.append(exe)
            for key, (_n, exes, _p, _u) in KNOWN_BROWSERS.items():
                for exe_name in exes:
                    v = _reg_value(
                        root, f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe_name}"
                    )
                    if v:
                        found.append(v.strip('"'))
    roots = [
        os.environ.get("LOCALAPPDATA"),
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramW6432"),
    ]
    for _key, (_n, _e, paths, _u) in KNOWN_BROWSERS.items():
        for r in roots:
            if not r:
                continue
            for rel in paths:
                found.append(os.path.join(r, rel))
    return found


def _posix_candidates():
    found = []
    for _key, names in _LINUX_NAMES.items():
        for n in names:
            p = shutil.which(n)
            if p:
                found.append(p)
    return found


def detect_browsers():
    """Moi trinh duyet Chromium DA CAI tren may (ton tai file exe that).
    Thu tu: theo KNOWN_BROWSERS. Bien moi truong SACHDICH_BROWSER_EXE
    (CI/test) them 1 trinh duyet. Tra list BrowserInfo (khong trung)."""
    cands = []
    env_exe = os.environ.get("SACHDICH_BROWSER_EXE")
    if env_exe:
        cands.append(env_exe)
    cands += _windows_candidates() if os.name == "nt" else _posix_candidates()
    seen_keys = {}
    seen_paths = set()
    for exe in cands:
        if not exe:
            continue
        norm = os.path.normcase(os.path.abspath(exe))
        if norm in seen_paths or not os.path.isfile(exe):
            continue
        seen_paths.add(norm)
        key, name, chromium = classify_exe(exe)
        if not chromium:
            continue
        if key in seen_keys and key != "custom":
            continue
        seen_keys[key] = BrowserInfo(key, name, exe, True)
    order = list(KNOWN_BROWSERS) + ["chromium", "yandex", "custom"]
    return sorted(seen_keys.values(), key=lambda b: order.index(b.key) if b.key in order else 99)


def detect_default_browser():
    """Trinh duyet mac dinh cua may. Windows: UserChoice ProgId cua https
    -> HKCR\\<ProgId>\\shell\\open\\command -> exe. Tra BrowserInfo (co the
    chromium=False, vd Firefox) hoac None neu khong doc duoc."""
    wr = _winreg()
    if wr is not None:
        progid = _reg_value(
            wr.HKEY_CURRENT_USER,
            "Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\https\\UserChoice",
            "ProgId",
        ) or _reg_value(
            wr.HKEY_CURRENT_USER,
            "Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\http\\UserChoice",
            "ProgId",
        )
        if progid:
            cmd = _reg_value(wr.HKEY_CLASSES_ROOT, f"{progid}\\shell\\open\\command")
            exe = _command_exe(cmd)
            if exe:
                key, name, chromium = classify_exe(exe)
                return BrowserInfo(key, name, exe, chromium)
        return None
    env_exe = os.environ.get("SACHDICH_DEFAULT_BROWSER_EXE")
    if env_exe:
        key, name, chromium = classify_exe(env_exe)
        return BrowserInfo(key, name, env_exe, chromium)
    lst = detect_browsers()
    return lst[0] if lst else None


def resolve_browser(choice="default", custom_path="", browsers=None, default=None):
    """Chon trinh duyet cho che do ho so rieng theo cai dat.
    Tra (BrowserInfo | None, note). note la ly do (tieng Viet, ngan) khi
    phai doi sang trinh duyet khac - GUI hien cho user biet vi sao."""
    browsers = detect_browsers() if browsers is None else browsers
    by_key = {b.key: b for b in browsers}
    note = ""
    if choice == "custom":
        if custom_path and os.path.isfile(custom_path):
            key, name, chromium = classify_exe(custom_path)
            if chromium:
                return BrowserInfo("custom", name, custom_path, True), ""
            note = f"{name} không phải trình duyệt nhân Chromium - dùng trình duyệt khác"
        else:
            note = "Không tìm thấy trình duyệt đã chọn - dùng trình duyệt khác"
        choice = "default"
    if choice not in ("default", "real_profile") and choice in by_key:
        return by_key[choice], note
    if choice not in ("default", "real_profile"):
        note = note or f"Không thấy {choice} trên máy - dùng trình duyệt khác"
    d = detect_default_browser() if default is None else default
    if d is not None and d.chromium and os.path.isfile(d.exe or ""):
        return d, note
    if d is not None and not d.chromium:
        note = (
            f"Trình duyệt mặc định là {d.name} (không hỗ trợ điều khiển tự động) "
            "- dùng Microsoft Edge"
        )
    if "edge" in by_key:
        return by_key["edge"], note
    if browsers:
        return browsers[0], note or "Dùng trình duyệt Chromium tìm thấy trên máy"
    return None, note or "Không tìm thấy trình duyệt Chromium nào trên máy"


def profile_root():
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    if base:
        return os.path.join(base, "SachDichPro", _PROFILE_ROOT_NAME)
    return os.path.join(config.BASE_DIR, _PROFILE_ROOT_NAME)


def real_user_data_dir(key):
    info = KNOWN_BROWSERS.get(key)
    if not info or not info[3]:
        return None
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return os.path.join(base, info[3]) if base else None
    env = os.environ.get("SACHDICH_REAL_PROFILE_DIR")
    return env or None


# ------------------------------------------------------------------ driver CDP


def raise_window_win32(bounds, _api=None):
    """V168-NEXT-4: dua cua so trinh duyet cua app len TREN CUNG tren Windows (khong dong, khong thu nho, khong doi
    trang). Tim cua so cap cao lop Chrome_WidgetWin_1 dang hien co khung KHOP khung CDP (thu cac ty le DPI), roi:
    SW_RESTORE neu dang thu nho, SetWindowPos TOPMOST -> NOTOPMOST (len tren cung ma Windows cho phep ca khi app
    khong giu foreground), FlashWindowEx (thanh tac vu nhap nhay den khi user bam), thu SetForegroundWindow.
    _api: doi tuong gia (test). Tra dict {found, hwnd, score, topmost, fg, flashed}."""
    if _api is None:
        _api = _Win32Api()
    L, T = float(bounds.get("left", 0) or 0), float(bounds.get("top", 0) or 0)
    W, H = float(bounds.get("width", 0) or 0), float(bounds.get("height", 0) or 0)
    best, bs = None, None
    for hwnd, cls, title, rect, visible in _api.windows():
        if cls != "Chrome_WidgetWin_1" or not visible or not title:
            continue
        x0, y0, x1, y1 = rect
        sc = None
        for k in (1.0, 1.25, 1.5, 1.75, 2.0):
            d = abs(x0 - L * k) + abs(y0 - T * k) + abs((x1 - x0) - W * k) + abs((y1 - y0) - H * k)
            sc = d if sc is None else min(sc, d)
        if W <= 0 or H <= 0:
            sc = 0 if "Google" in title else 10 ** 6
        if bs is None or sc < bs:
            best, bs = (hwnd, title), sc
    if best is None or (bs is not None and bs > 60):
        return {"found": False, "score": bs}
    hwnd = best[0]
    out = {"found": True, "hwnd": int(hwnd), "score": round(bs, 1), "title": best[1][:80]}
    if _api.is_iconic(hwnd):
        _api.restore(hwnd)
    out["topmost"] = bool(_api.topmost_toggle(hwnd))
    out["flashed"] = bool(_api.flash(hwnd))
    out["fg"] = bool(_api.foreground(hwnd))
    return out


class _Win32Api:
    """Goi Win32 that qua ctypes (chi tren Windows)."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c, self.w = ctypes, wintypes
        self.u = ctypes.WinDLL("user32", use_last_error=True)

    def windows(self):
        c, w, u = self.c, self.w, self.u
        out = []
        proto = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def cb(hwnd, _l):
            try:
                buf = c.create_unicode_buffer(256)
                u.GetClassNameW(hwnd, buf, 256)
                cls = buf.value
                n = u.GetWindowTextLengthW(hwnd)
                tb = c.create_unicode_buffer(n + 1)
                u.GetWindowTextW(hwnd, tb, n + 1)
                r = w.RECT()
                u.GetWindowRect(hwnd, c.byref(r))
                out.append((hwnd, cls, tb.value, (r.left, r.top, r.right, r.bottom), bool(u.IsWindowVisible(hwnd))))
            except Exception:  # noqa: BLE001
                pass
            return True

        u.EnumWindows(proto(cb), 0)
        return out

    def is_iconic(self, hwnd):
        return bool(self.u.IsIconic(hwnd))

    def window_pid(self, hwnd):
        """V168-NEXT-6c: PID tien trinh so huu cua so."""
        p = self.w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, self.c.byref(p))
        return int(p.value)

    def restore(self, hwnd):
        return self.u.ShowWindow(hwnd, 9)  # SW_RESTORE

    def topmost_toggle(self, hwnd):
        f = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
        a = self.u.SetWindowPos(hwnd, self.w.HWND(-1), 0, 0, 0, 0, f)   # HWND_TOPMOST
        b = self.u.SetWindowPos(hwnd, self.w.HWND(-2), 0, 0, 0, 0, f)   # HWND_NOTOPMOST (khong ghim mai)
        return a and b

    def flash(self, hwnd):
        c, w = self.c, self.w

        class FLASHWINFO(c.Structure):
            _fields_ = [("cbSize", w.UINT), ("hwnd", w.HWND), ("dwFlags", w.DWORD), ("uCount", w.UINT),
                        ("dwTimeout", w.DWORD)]

        fi = FLASHWINFO(c.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # FLASHW_ALL | FLASHW_TIMERNOFG
        return self.u.FlashWindowEx(c.byref(fi)) is not None

    def foreground(self, hwnd):
        self.u.BringWindowToTop(hwnd)
        return bool(self.u.SetForegroundWindow(hwnd))


class _CdpPageDriver(WebViewDriver):
    """Phan chung: dieu khien 1 tab (target) RIENG qua phien flatten."""

    requires_main_thread_loop = False
    connect_timeout = 20.0

    def __init__(self):
        self.conn = None
        self.session_id = None
        self.target_id = None
        self.window_id = None
        self._alive = False
        self.last_navigation_error = None

    # subclass: tra URL ws cua trinh duyet
    def _browser_ws_url(self):
        raise NotImplementedError

    def _new_target(self):
        res = self.conn.send("Target.createTarget", {"url": "about:blank", "newWindow": True})
        return res.get("targetId")

    def _after_attach(self):
        """Hook sau khi gan vao tab (driver ho so rieng: chan tai file)."""
        return None

    def create(self, title, url):
        try:
            self._create_once()
        except GoogleBrowserUnavailableError:
            # fix45: NOI LAI vao trinh duyet cu that bai (vua bi user dong
            # va dang tat dan, hoac file DevToolsActivePort cu tro toi cong
            # cua chuong trinh khac) -> bo file cu, mo trinh duyet MOI 1 lan.
            if not getattr(self, "reattached", False):
                raise
            self._forget_stale_port()
            self._create_once()
        self._alive = True
        # fix45 (user 07:22): cua so Google la cua so THUONG, luon hien -
        # khong thu nho (thu nho = "mat" voi nguoi dung). Khong kich hoat
        # (khong cuop focus) trong luc dich binh thuong.
        if url and url != "about:blank":
            self.load_url(url)

    def _forget_stale_port(self):
        """Doi toi 5 s cho cong cu thoi nghe roi xoa DevToolsActivePort."""
        pdir = getattr(self, "profile_dir", None)
        if not pdir:
            return
        info = read_devtools_port_file(pdir)
        deadline = time.time() + 5.0
        while info and port_listening(info[0]) and time.time() < deadline:
            time.sleep(0.25)
        try:
            os.remove(os.path.join(pdir, DEVTOOLS_PORT_FILE))
        except OSError:
            pass
        self._stale_port = info[0] if info else None

    def _create_once(self):
        ws_url = self._browser_ws_url()
        try:
            self.conn = self._open_connection(ws_url)
            self.target_id = self._new_target()
            if not self.target_id:
                raise CdpError("khong tao duoc tab")
            att = self.conn.send(
                "Target.attachToTarget", {"targetId": self.target_id, "flatten": True}
            )
            self.session_id = att.get("sessionId")
            if not self.session_id:
                raise CdpError("khong gan duoc vao tab")
            # Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db,
            # AGPL-3.0), itself derived from PDFMathTranslate 1.9.11 — modified
            # for SachDich Pro on 2026-11-24 (installed_browser.py start():
            # chi nhan tab CO cua so - lap Browser.getWindowForTarget toi 5 s;
            # probe Runtime.evaluate ngay luc khoi dong).
            # Truoc day: loi -> window_id=None -> show() khong lam gi -> cua so
            # xac minh CAPTCHA co the khong bao gio hien ra.
            self.window_id = None
            win_deadline = time.time() + 5.0
            while True:
                try:
                    w = self.conn.send("Browser.getWindowForTarget", {"targetId": self.target_id})
                    self.window_id = w.get("windowId")
                except CdpError:
                    self.window_id = None
                if self.window_id is not None or time.time() >= win_deadline:
                    break
                time.sleep(0.2)
            if self.window_id is None:
                raise CdpError("tab Google khong co cua so de hien khi can xac minh")
            self._after_attach()
            probe = self.conn.send(
                "Runtime.evaluate",
                {"expression": "1+1", "returnByValue": True},
                session_id=self.session_id,
                timeout=10.0,
            )
            if (probe.get("result") or {}).get("value") != 2:
                raise CdpError("trang Google khong chay duoc JavaScript")
        except (OSError, WebSocketError, CdpError) as exc:
            self._cleanup_failed()
            raise GoogleBrowserUnavailableError(f"Không điều khiển được trình duyệt: {exc}") from exc

    def _open_connection(self, ws_url):
        return CdpConnection(ws_url, timeout=15.0, handshake_timeout=self.connect_timeout)

    def _cleanup_failed(self):
        if self.conn is not None:
            self.conn.close()
        self.conn = None

    def start_loop(self, on_ready=None):
        if on_ready is not None:
            on_ready()

    def _send(self, method, params=None, timeout=None):
        if self.conn is None:
            raise GoogleBrowserUnavailableError("Trình duyệt đã đóng")
        try:
            return self.conn.send(method, params, session_id=self.session_id, timeout=timeout)
        except (OSError, WebSocketError) as exc:
            self._alive = False
            raise GoogleBrowserUnavailableError(f"Mất kết nối trình duyệt: {exc}") from exc

    def load_url(self, url):
        try:
            res = self._send("Page.navigate", {"url": url}) or {}
            # Port VI installed_browser.navigate(): doc errorText. KHAC VI co
            # chu dich: loi mang (net::ERR_INTERNET_DISCONNECTED...) KHONG
            # bao "trinh duyet hong" - trang loi cua Chrome duoc vong cho mat
            # mang (GoogleBrowserSession) xu ly va tai lai; chi ghi lai.
            self.last_navigation_error = res.get("errorText") or None
        except CdpError:
            # fix45: tab Google da bi user dong -> bao "cua so da dong" (de
            # Translator mo lai lan can sau + bao user), khong phai loi dich.
            if not self.is_open():
                raise GoogleBrowserUnavailableError("Cửa sổ Google Dịch đã bị đóng") from None
            raise

    def evaluate_js(self, script):
        try:
            res = self._send(
                "Runtime.evaluate",
                {"expression": script, "returnByValue": True, "awaitPromise": False},
                timeout=10.0,
            )
        except CdpError:
            return None
        return (res.get("result") or {}).get("value")

    def current_url(self):
        v = self.evaluate_js("window.location.href")
        return v if isinstance(v, str) else ""

    def _set_state(self, state):
        if self.window_id is None or self.conn is None:
            return
        try:
            self.conn.send(
                "Browser.setWindowBounds",
                {"windowId": self.window_id, "bounds": {"windowState": state}},
                timeout=5.0,
            )
        except Exception:
            pass

    def show(self):
        """V168-NEXT-4 (LIVE-1 do that 05/12: lan CAPTCHA dau, cua so Chrome cua app nam SAU cac cua so khac -
        setWindowBounds normal + Page.bringToFront KHONG dua len tren tren Windows khi cua so dang 'normal'):
        (1) CDP normal + bringToFront + Target.activateTarget; (2) Windows: tim cua so Chrome THAT theo dung khung
        (Browser.getWindowBounds) roi dat TOPMOST -> NOTOPMOST (dua len tren cung, khong bi khoa foreground),
        khoi phuc neu dang thu nho, nhap nhay thanh tac vu, thu SetForegroundWindow. Tra dict ket qua (de kiem)."""
        res = {"cdp": False, "os": None}
        self._set_state("normal")
        try:
            self._send("Page.bringToFront", timeout=5.0)
            res["cdp"] = True
        except Exception:
            pass
        try:
            if self.conn is not None and getattr(self, "target_id", None):
                self.conn.send("Target.activateTarget", {"targetId": self.target_id}, timeout=5.0)
        except Exception:
            pass
        try:
            res["os"] = self._raise_os_window()
        except Exception as e:  # noqa: BLE001 - khong lam duoc -> van con CDP + hop thoai cua app
            res["os"] = {"error": type(e).__name__}
        self.last_raise = res
        return res

    def _window_bounds(self):
        if self.window_id is None or self.conn is None:
            return None
        b = self.conn.send("Browser.getWindowBounds", {"windowId": self.window_id}, timeout=5.0).get("bounds") or {}
        return b

    def _raise_os_window(self):
        if sys.platform != "win32":
            return None
        b = self._window_bounds() or {}
        return raise_window_win32(b)

    def hide(self):
        """fix45: KHONG thu nho/an cua so Google giua cac lan dich (user
        quyet dinh 2026-11-24 07:22: cua so mo mai mai den khi user tu
        dong). Giu ham de giao dien driver khong doi."""
        return None

    def is_alive(self):
        return self._alive and self.conn is not None

    def is_open(self):
        """fix45 (port y tuong VI installed_browser.is_open): tab Google cua
        app con mo khong. User tu dong tab/cua so -> False ngay (truoc day
        vong cho poll im lang toi 600 s). Loi tam (CDP ban) -> coi la con mo."""
        if not self.is_alive():
            return False
        try:
            infos = self.conn.send("Target.getTargets", timeout=5.0).get("targetInfos", [])
        except CdpError:
            return True
        except (OSError, WebSocketError):
            self._alive = False
            return False
        return any(t.get("targetId") == self.target_id for t in infos)


class DedicatedProfileDriver(_CdpPageDriver):
    """Chay exe THAT voi ho so rieng cua app + cong debug ngau nhien."""

    def __init__(self, exe, profile_dir=None, start_timeout=25.0, popen=None):
        super().__init__()
        self.exe = exe
        key, _n, _c = classify_exe(exe)
        self.profile_dir = profile_dir or os.path.join(profile_root(), key or "browser")
        self.start_timeout = float(start_timeout)
        self.proc = None
        self._popen = popen or subprocess.Popen
        # fix45 (port VI ProfileLock, app/profile_lock.py): 1 chu duy nhat
        # cua ho so rieng. shared=True: app khac dang giu ho so -> chi NOI
        # vao trinh duyet no dang chay (tab rieng), khong bao gio mo trinh
        # duyet thu 2 tren cung ho so.
        self.profile_lock = None
        self.shared = False

    def _release_profile_lock(self):
        lock, self.profile_lock = self.profile_lock, None
        if lock is not None:
            try:
                lock.close()
            except Exception:
                pass

    def _attach_or_wait_for_owner(self):
        """Ho so dang co CHU khac (app thu 2 dang chay): KHONG mo trinh duyet.
        Cho toi start_timeout: noi vao trinh duyet cua chu khi cong
        DevToolsActivePort nghe; chu thoat (khoa tu nha) -> thanh chu.
        Tra URL ws (noi vao) hoac None (da lay duoc khoa -> mo/noi nhu chu)."""
        from .profile_lock import ProfileBusyError, ProfileLock, read_owner

        deadline = time.time() + self.start_timeout
        logged = False
        while True:
            info = read_devtools_port_file(self.profile_dir)
            if info and port_listening(info[0]):
                self.reattached = True
                self.shared = True
                log_event(
                    "INFO",
                    "E-VERIFY-02",
                    "Hồ sơ trình duyệt đang được cửa sổ Sách Dịch Pro khác dùng - nối vào trình duyệt đó (tab riêng)",
                    {"owner": (read_owner(self.profile_dir) or (None,))[0]},
                )
                port, path = info
                return f"ws://127.0.0.1:{port}{path or '/devtools/browser'}"
            lock = ProfileLock.try_acquire(self.profile_dir)
            if lock is not None:
                self.profile_lock = lock
                return None
            if not logged:
                logged = True
                log_event(
                    "INFO",
                    "E-VERIFY-02",
                    "Hồ sơ trình duyệt đang được cửa sổ Sách Dịch Pro khác mở - chờ",
                    {"owner": (read_owner(self.profile_dir) or (None,))[0]},
                )
            if time.time() >= deadline:
                owner = read_owner(self.profile_dir)
                raise ProfileBusyError(
                    "Hồ sơ trình duyệt đang được một cửa sổ Sách Dịch Pro khác dùng"
                    + (f" (PID {owner[0]})" if owner else "")
                    + " - đóng cửa sổ đó hoặc chờ nó mở xong trình duyệt"
                )
            time.sleep(0.2)

    def launch_args(self):
        return [
            self.exe,
            f"--user-data-dir={self.profile_dir}",
            "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-default-apps",
            "--disable-sync",
            # Port VI installed_browser.start() (commit 92235db, AGPL-3.0):
            # khong chay nen sau khi dong cua so, khong hien bong bong
            # "Khoi phuc trang?" sau khi app/trinh duyet bi tat dot ngot.
            # KHONG port --start-minimized / SW_SHOWMINNOACTIVE: user quyet
            # dinh 2026-11-24 07:22 cua so Google luon hien, khong thu nho.
            "--disable-background-mode",
            "--disable-session-crashed-bubble",
            "--new-window",
            "about:blank",
        ]

    def _browser_ws_url(self):
        if not self.exe or not os.path.isfile(self.exe):
            raise GoogleBrowserUnavailableError(f"Không thấy trình duyệt: {self.exe}")
        os.makedirs(self.profile_dir, exist_ok=True)
        port_file = os.path.join(self.profile_dir, DEVTOOLS_PORT_FILE)
        # fix45 (port VI ProfileLock): chi CHU cua ho so moi duoc mo trinh
        # duyet / xoa DevToolsActivePort. Khoa do OS giu -> tien trinh chet
        # thi tu nha (khoa cu duoc lay lai, xem profile_lock).
        if self.profile_lock is None:
            from .profile_lock import ProfileLock

            self.shared = False
            self.profile_lock = ProfileLock.try_acquire(self.profile_dir)
            if self.profile_lock is None:
                ws = self._attach_or_wait_for_owner()
                if ws is not None:
                    return ws
        # fix45: trinh duyet ho so rieng CON CHAY tu lan mo app truoc (app
        # khong bao gio tu dong no) -> NOI LAI vao chinh cua so do, khong mo
        # cai thu hai (2 tien trinh cung ho so se loi khoa ho so).
        info = read_devtools_port_file(self.profile_dir)
        if info and info[0] != getattr(self, "_stale_port", None) and port_listening(info[0]):
            self.reattached = True
            port, path = info
            return f"ws://127.0.0.1:{port}{path or '/devtools/browser'}"
        self.reattached = False
        try:
            os.remove(port_file)
        except OSError:
            pass
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            # fix45: CREATE_BREAKAWAY_FROM_JOB - neu app bi chay trong 1 job
            # "kill on close" thi trinh duyet van song khi app thoat (user:
            # cua so Google chi dong khi user tu dong). Job khong cho tach ->
            # Windows bao loi quyen -> chay lai khong co co do.
            kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x01000000
        try:
            try:
                self.proc = self._popen(self.launch_args(), **kw)
            except PermissionError:
                if os.name != "nt":
                    raise
                kw["creationflags"] &= ~0x01000000
                self.proc = self._popen(self.launch_args(), **kw)
        except OSError as exc:
            raise GoogleBrowserUnavailableError(f"Không chạy được trình duyệt: {exc}") from exc
        deadline = time.time() + self.start_timeout
        while time.time() < deadline:
            info = read_devtools_port_file(self.profile_dir)
            if info and port_listening(info[0]):
                port, path = info
                return f"ws://127.0.0.1:{port}{path or '/devtools/browser'}"
            rc = self.proc.poll()
            if rc is not None and not info:
                raise GoogleBrowserUnavailableError(
                    f"Trình duyệt thoát ngay (mã {rc}) - không bật được cổng điều khiển"
                )
            time.sleep(0.2)
        self._kill()
        raise GoogleBrowserUnavailableError("Trình duyệt không mở cổng điều khiển (hết thời gian chờ)")

    def _saved_target_id(self):
        """Tab rieng cua app da ghi lan truoc (None neu khong co/hong)."""
        try:
            with open(os.path.join(self.profile_dir, TARGET_FILE), encoding="utf-8") as f:
                data = json.load(f)
            tid = data.get("target_id") if isinstance(data, dict) else None
            return tid if isinstance(tid, str) and tid else None
        except (OSError, ValueError):
            return None

    def _save_target_id(self, target_id):
        """Ghi tab rieng cua app (nguyen tu: file tam + replace). Best-effort."""
        if not target_id or self.shared:
            return
        path = os.path.join(self.profile_dir, TARGET_FILE)
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"target_id": target_id, "saved_at": int(time.time())}, f)
            os.replace(tmp, path)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _new_target(self):
        # Dung tab about:blank do lenh mo tao ra (khong de tab trong thua).
        # fix45: gan lai sau khi app khoi dong lai -> uu tien DUNG tab Google
        # Dich dang mo (khong mo them cua so thu 2).
        # realfix B (realpc W5): uu tien so 1 = tab RIENG cua app da ghi trong
        # ho so (sachdich_target.json) neu con song - BAT KE URL (trang loi
        # mang chrome-error://, google.com/sorry, trang khac). Truoc day chi
        # nhan tab co "translate.google." / about:blank -> sau mat mang (trang
        # loi) mo lai app tao tab THU 2 (Chrome 158 that: W5 FAIL, W7 2 tab).
        try:
            pages = [
                t for t in self.conn.send("Target.getTargets").get("targetInfos", [])
                if t.get("type") == "page"
            ]
            if self.shared:
                # Tab Google cua app CHU - khong dieu khien chung 1 tab.
                return super()._new_target()
            saved = self._saved_target_id()
            mine = [t for t in pages if saved and t.get("targetId") == saved]
            # Port VI installed_browser.start(): chi nhan tab CO cua so
            # (getWindowForTarget thanh cong); sau tab cua app: tab Google
            # Dich / trang chan / trang loi mang, roi about:blank.
            ranked = (
                mine
                + [t for t in pages if t not in mine
                   and any(m in (t.get("url") or "") for m in _REUSABLE_URL_MARKERS)]
                + [t for t in pages if t not in mine and (t.get("url") or "") == "about:blank"]
            )
            # Tab khac (user tu mo trong ho so nay) KHONG bao gio bi chiem:
            # khong co tab nao o tren co cua so -> mo cua so moi.
            for t in ranked:
                try:
                    self.conn.send("Browser.getWindowForTarget", {"targetId": t.get("targetId")})
                except CdpError:
                    continue
                self.reused_target = t.get("targetId")
                return t.get("targetId")
        except CdpError:
            pass
        self.reused_target = None
        return super()._new_target()

    def _after_attach(self):
        # Port VI installed_browser.start(): Browser.setDownloadBehavior deny.
        # Chi khi app la CHU ho so rieng (lenh nay ap cho ca trinh duyet;
        # khong bao gio dung tren trinh duyet cua app khac / ho so hang ngay).
        if self.shared:
            return
        # realfix B (W5): nho tab rieng cua app de lan mo app sau dung lai.
        self._save_target_id(self.target_id)
        try:
            self.conn.send("Browser.setDownloadBehavior", {"behavior": "deny"}, timeout=5.0)
        except CdpError:
            pass

    def _kill(self):
        p = self.proc
        if p is None:
            return
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()
        except Exception:
            pass

    def _cleanup_failed(self):
        super()._cleanup_failed()
        if not self.shared:
            self._kill()
        self._release_profile_lock()

    def _create_once(self):
        try:
            super()._create_once()
        except GoogleBrowserUnavailableError:
            # Khong mo/noi duoc -> nha khoa ngay (khong giu ho so vo ich).
            if self.conn is None:
                self._release_profile_lock()
            raise

    def _forget_stale_port(self):
        # fix45: chi CHU ho so moi duoc xoa DevToolsActivePort (app khac co
        # the dang mo trinh duyet); khong phai chu -> lay khoa truoc.
        if self.profile_lock is None:
            from .profile_lock import ProfileLock

            self.profile_lock = ProfileLock.try_acquire(self.profile_dir)
            if self.profile_lock is None:
                return
        self.shared = False
        super()._forget_stale_port()

    def destroy(self):
        """fix45 (user 07:22): app KHONG BAO GIO dong cua so Google - chi
        NGAT ket noi dieu khien (CDP). Trinh duyet + tab Google van mo cho
        toi khi user tu tay dong; lan mo app sau noi lai (xem
        _browser_ws_url). Truoc fix45: Browser.close o moi cuoi dot dich ->
        cua so "cu mat"."""
        self._alive = False
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None
        # Khong wait/kill tien trinh: de no chay tiep doc lap voi app.
        self.proc = None
        # Nha khoa ho so: lan mo app sau (hoac app khac) noi lai trinh duyet.
        self._release_profile_lock()


# MINORFIX-C F3 (PC that, Chrome 158, 2026-11-30): o che do cong tac
# chrome://inspect, MOI yeu cau bat tay websocket (ca HTTP /json/*) lam Chrome
# hien 1 hop "Cho phep" RIENG; hop KHONG mat khi app bo ket noi, ke ca khi tat
# cong tac. Lan noi sau xep hang SAU hop cu: bam "Cho phep" o hop cu (da chet)
# thi ket noi moi van treo -> truoc day het 120 s, lan nao that bai cung de lai
# them 1 hop -> 3/3 lan that bai (B5-B7). Do tren PC: ket noi sach 1 hop ->
# Cho phep -> 101 ngay; 1 hop cu + 1 ket noi moi -> bam 1 lan van treo, bam
# lan 2 -> 101. Cach sua: (1) chi cho NHANH (REAL_PROFILE_FAST_WAIT) roi tu
# chuyen sang ho so rieng cua app voi thong bao ro; (2) KHONG dong ket noi
# dang cho - giu no o nen (_PendingConsent) de lan user bam "Cho phep" khong
# bi phi va lan mo Google sau dung lai dung ket noi da duoc cho phep (khong
# them hop moi); (3) khong bao gio mo ket noi thu 2 khi 1 ket noi dang cho.
REAL_PROFILE_FAST_WAIT = 15.0
REAL_PROFILE_KEEP_WAIT = 1800.0
CONSENT_PENDING_MESSAGE = (
    "Chrome hằng ngày chưa cho phép kết nối: trong cửa sổ Chrome có hộp "
    "\"Cho phép gỡ lỗi từ xa\" - hãy bấm \"Cho phép\" (nếu có nhiều hộp thì bấm hết). "
    "Lần này app dịch bằng hồ sơ Chrome riêng của app; lần mở Google sau sẽ dùng Chrome hằng ngày."
)


class _PendingConsent:
    """1 ket noi websocket da gui yeu cau bat tay, dang cho user bam "Cho
    phep" trong Chrome. Doc tra loi o luong nen toi ``keep`` giay."""

    def __init__(self, ws_url, sock, key, keep=None):
        self.ws_url = ws_url
        self.sock = sock
        self.key = key
        self.keep = REAL_PROFILE_KEEP_WAIT if keep is None else float(keep)
        self.started = time.time()
        self.done = threading.Event()
        self.ready = None  # (sock, buf) khi bat tay xong
        self.error = None
        self._taken = False
        self._lock = threading.Lock()
        threading.Thread(target=self._run, name="sachdich-chrome-consent", daemon=True).start()

    def _run(self):
        try:
            buf = _ws_read_reply(self.sock, self.key, self.keep)
            self.ready = (self.sock, buf)
        except BaseException as exc:  # noqa: BLE001 - luong nen, khong duoc chet im
            self.error = exc
            try:
                self.sock.close()
            except Exception:
                pass
        finally:
            self.done.set()

    def take(self):
        """Lay ket noi da bat tay xong (1 lan). None neu chua xong / loi."""
        with self._lock:
            if self._taken or self.ready is None:
                return None
            self._taken = True
            return self.ready

    def failed(self):
        return self.done.is_set() and self.ready is None

    def cancel(self):
        with self._lock:
            self._taken = True
        try:
            self.sock.close()
        except Exception:
            pass


_PENDING_CONSENT = {}  # key trinh duyet -> _PendingConsent
_PENDING_LOCK = threading.Lock()


def _pending_consent_for(key, ws_url, send=None):
    """Tra _PendingConsent cho ws_url nay: dung lai cai dang cho / da xong,
    chi mo ket noi MOI khi chua co hoac cai cu hong / tro toi cong cu."""
    send = send or _ws_send_request
    with _PENDING_LOCK:
        p = _PENDING_CONSENT.get(key)
        if p is not None and (p.ws_url != ws_url or p.failed() or p._taken):
            # cong tac da bat lai (duong ws moi) / Chrome tu choi / da dung -> bo
            p.cancel()
            p = None
            _PENDING_CONSENT.pop(key, None)
        if p is None:
            sock, k = send(ws_url, timeout=5.0)
            p = _PendingConsent(ws_url, sock, k)
            _PENDING_CONSENT[key] = p
        return p


class RealProfileDriver(_CdpPageDriver):
    """Noi vao trinh duyet DANG CHAY voi ho so hang ngay (Chrome 144+ da
    bat cong tac chrome://inspect/#remote-debugging). Chi tao + dong TAB
    RIENG; khong bao gio dong trinh duyet."""

    # MINORFIX-C F3: truoc day cho user bam 'Cho phep' toi 120 s (chan dot
    # dich); nay cho nhanh roi tu chuyen ho so rieng, ket noi van cho o nen.
    connect_timeout = REAL_PROFILE_FAST_WAIT

    def _open_connection(self, ws_url):
        p = _pending_consent_for(self.key, ws_url)
        p.done.wait(max(0.0, float(self.connect_timeout)))
        ready = p.take()
        if ready is not None:
            with _PENDING_LOCK:
                if _PENDING_CONSENT.get(self.key) is p:
                    _PENDING_CONSENT.pop(self.key, None)
            return CdpConnection(ws_url, timeout=15.0, ready=ready)
        if p.failed():
            with _PENDING_LOCK:
                if _PENDING_CONSENT.get(self.key) is p:
                    _PENDING_CONSENT.pop(self.key, None)
            err = p.error
            if isinstance(err, (OSError, WebSocketError)):
                raise err
            raise WebSocketError(str(err))
        log_event(
            "WARNING",
            "E-VERIFY-02",
            "Chrome hằng ngày chưa trả lời kết nối (chờ người dùng bấm Cho phép) - giữ kết nối chờ ở nền, dùng hồ sơ riêng của app",
            {"waited_s": round(float(self.connect_timeout), 1)},
        )
        raise GoogleBrowserUnavailableError(CONSENT_PENDING_MESSAGE)

    def __init__(self, key, user_data_dir=None, on_consent_needed=None):
        super().__init__()
        self.key = key
        self.user_data_dir = user_data_dir or real_user_data_dir(key)
        self.on_consent_needed = on_consent_needed

    def _browser_ws_url(self):
        st = real_profile_status(self.key, self.user_data_dir)
        if st["state"] != "ready":
            raise GoogleBrowserUnavailableError(st["message"])
        if self.on_consent_needed is not None:
            try:
                self.on_consent_needed(self.key)
            except Exception:
                pass
        return st["ws_url"]

    def destroy(self):
        self._alive = False
        if self.conn is not None:
            if self.target_id:
                try:
                    self.conn.send("Target.closeTarget", {"targetId": self.target_id}, timeout=5.0)
                except Exception:
                    pass
            self.conn.close()
            self.conn = None


def real_profile_status(key, user_data_dir=None):
    """Trang thai che do ho so hang ngay: state 'ready' | 'not_enabled' |
    'stale' | 'unsupported'. Khong ket noi websocket (khong gay hop Cho
    phep) - chi doc file + thu cong TCP."""
    ud = user_data_dir or real_user_data_dir(key)
    if not ud:
        return {
            "state": "unsupported",
            "message": "Trình duyệt này không hỗ trợ dùng hồ sơ hằng ngày",
            "ws_url": "",
        }
    info = read_devtools_port_file(ud)
    if not info:
        return {
            "state": "not_enabled",
            "message": "Chưa bật công tắc chrome://inspect/#remote-debugging (cần Chrome 144+)",
            "ws_url": "",
        }
    port, path = info
    if not port_listening(port):
        return {
            "state": "stale",
            # MINORFIX-C F3: file DevToolsActivePort con lai tu lan bat truoc
            # (Chrome chi xoa khi thoat) - khong tin file, cong khong nghe.
            "message": "Công tắc gỡ lỗi từ xa của Chrome đang tắt (hoặc Chrome chưa mở): mở chrome://inspect/#remote-debugging trong Chrome và bật lại",
            "ws_url": "",
        }
    return {
        "state": "ready",
        "message": "",
        "ws_url": f"ws://127.0.0.1:{port}{path or '/devtools/browser'}",
    }


def open_inspect_page(browser, popen=None):
    """Mo chrome://inspect/#remote-debugging trong trinh duyet hang ngay
    de user bat cong tac (app KHONG tu bat thay - khong lach bao ve cua
    Chrome). Tra True neu lenh mo duoc gui. Chrome co the tu choi URL
    chrome:// tu dong lenh -> GUI con chep URL vao clipboard + huong dan."""
    popen = popen or subprocess.Popen
    if browser is None or not browser.exe:
        return False
    try:
        popen(
            [browser.exe, INSPECT_URL],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except OSError:
        return False


def wait_real_profile(key, timeout=300.0, poll=1.0, cancel=None, user_data_dir=None):
    """Cho user bat cong tac: poll DevToolsActivePort + cong nghe. Tra
    status dict cuoi cung."""
    deadline = time.time() + float(timeout)
    st = real_profile_status(key, user_data_dir)
    while st["state"] != "ready" and time.time() < deadline:
        if cancel is not None and cancel():
            break
        time.sleep(poll)
        st = real_profile_status(key, user_data_dir)
    return st


# ------------------------------------------------------------------ client cung giao dien GoogleBrowserWorker


class SystemBrowserClient:
    """Dich Google trong trinh duyet that, cung giao dien voi
    GoogleBrowserWorker (start/translate/cancel/close) de Translator dung
    thay the. Chay trong tien trinh app (CDP khong can main thread)."""

    def __init__(self, driver, label="", on_verification_needed=None, timeout=DEFAULT_TIMEOUT):
        self.driver = driver
        self.label = label
        self.on_verification_needed = on_verification_needed
        self._cancel = threading.Event()
        self._session = None
        self._lock = threading.Lock()
        self._timeout = timeout

    def start(self):
        if self._session is not None:
            return True
        sess = GoogleBrowserSession(
            driver=self.driver,
            on_verification_needed=self._on_verify,
            timeout=self._timeout,
            cancel_check=self._cancel.is_set,
        )
        sess.start()  # raise GoogleBrowserUnavailableError neu khong noi duoc
        self._session = sess
        log_event("INFO", "E-VERIFY-02", f"Google Dịch mở trong trình duyệt: {self.label}", {})
        return True

    def _on_verify(self, url):
        cb = self.on_verification_needed
        if cb is not None:
            try:
                cb(url)
            except Exception:
                pass
        return True

    def translate(self, text, src, dst, timeout=DEFAULT_TIMEOUT, wait_timeout=None):
        if self._session is None:
            self.start()
        self._cancel.clear()
        with self._lock:
            if not self.driver.is_alive():
                raise GoogleBrowserUnavailableError("Trình duyệt đã bị đóng")
            try:
                return self._session.translate(text, src, dst, timeout=timeout)
            except (VerificationDeferredError, GoogleBrowserTimeoutError, GoogleBrowserUnavailableError):
                raise
            except RuntimeError:
                if not self.driver.is_alive():
                    raise GoogleBrowserUnavailableError("Trình duyệt đã bị đóng") from None
                raise

    def show(self):
        """fix45: nut "Mo cua so Google Dich": dua cua so len truoc (kich hoat),
        mo trang Google Dich neu tab dang trong."""
        if self._session is None:
            self.start()
        drv = self.driver
        if not drv.is_alive() or (hasattr(drv, "is_open") and not drv.is_open()):
            raise GoogleBrowserUnavailableError("Cửa sổ Google Dịch đã bị đóng")
        # fix45 (user 20:56): bam nut khi DANG DICH (hoac dang cho xac minh toi
        # 600 s) -> KHONG cho khoa dich: tab dang o trang Google roi, chi dua
        # cua so len truoc (CdpConnection an toan nhieu luong).
        if self._lock.acquire(blocking=False):
            try:
                try:
                    cur = drv.current_url() or ""
                except Exception:
                    cur = ""
                if "translate.google" not in cur:
                    drv.load_url("https://translate.google.com/m")
            finally:
                self._lock.release()
        drv.show()
        return True

    def page_state(self, timeout=3.0):
        """1.6.8 muc 0 (LIVE-1 2026-12-05): cung giao dien GoogleBrowserWorker.
        page_state. Truoc day THIEU o duong trinh duyet that (duong MAC DINH) ->
        Translator.google_window_state luon None -> user tich xong van phai cho
        het lich 600 s. Chi doc trang, khong tai, khong mo cua so. None = khong
        hoi duoc (chua mo / dang dich giu khoa / trinh duyet da dong)."""
        s = self._session
        if s is None:
            return None
        if not self._lock.acquire(blocking=False):
            return None
        try:
            try:
                if not self.driver.is_alive():
                    return None
            except Exception:  # noqa: BLE001
                return None
            try:
                return s.page_kind()
            except Exception:  # noqa: BLE001
                return "unknown"
        finally:
            self._lock.release()

    def is_open(self):
        drv = self.driver
        try:
            return bool(self._session is not None and drv.is_alive() and (not hasattr(drv, "is_open") or drv.is_open()))
        except Exception:
            return False

    def cancel(self):
        self._cancel.set()

    def close(self):
        s = self._session
        self._session = None
        try:
            if s is not None:
                s.close()
            else:
                self.driver.destroy()
        except Exception:
            pass


def build_clients(settings, on_consent_needed=None):
    """Danh sach (nhan, ham tao driver, ghi chu) theo thu tu thu cho cai
    dat ``google_browser``. WebView2 KHONG nam o day (Translator tu them
    sau cung). Lua chon 'app_window' -> danh sach rong."""
    choice = (settings.get("google_browser") or "default").strip()
    custom = (settings.get("google_browser_custom") or "").strip()
    out = []
    if choice == "app_window" or browser_disabled():
        # realfix B (D10/D1): duong trinh duyet da tat (e2e / test) -> khong
        # bao gio chay Chrome/Edge that.
        return out
    browsers = detect_browsers()
    if choice == "real_profile":
        key = settings.get("google_browser_real") or ""
        cands = [b for b in browsers if b.key == key] or [
            b for b in browsers if real_user_data_dir(b.key)
        ]
        for b in cands[:1]:
            out.append(
                (
                    f"{b.name} (hồ sơ hằng ngày)",
                    lambda b=b: RealProfileDriver(b.key, on_consent_needed=on_consent_needed),
                    "",
                )
            )
        choice = "default"
    info, note = resolve_browser(choice, custom, browsers=browsers)
    if info is not None:
        out.append((info.name, lambda i=info: DedicatedProfileDriver(i.exe), note))
        if info.key != "edge":
            edge = [b for b in browsers if b.key == "edge"]
            if edge:
                out.append((edge[0].name, lambda e=edge[0]: DedicatedProfileDriver(e.exe), ""))
    return out


def validate_custom_browser(exe, timeout=25.0):
    """Kiem tra 1 exe tu chon: phai la Chromium va mo duoc cong CDP that.
    Tra (ok, message)."""
    if not exe or not os.path.isfile(exe):
        return False, "Không tìm thấy file"
    _k, name, chromium = classify_exe(exe)
    if not chromium:
        return False, f"{name} không phải trình duyệt nhân Chromium (cần Chrome/Edge/Brave/Cốc Cốc/Opera/Vivaldi)"
    import tempfile

    tmp = tempfile.mkdtemp(prefix="sachdich-check-")
    drv = DedicatedProfileDriver(exe, profile_dir=tmp, start_timeout=timeout)
    try:
        drv.create("check", "about:blank")
        ok = drv.evaluate_js("1+1") == 2
        return (True, "") if ok else (False, "Trình duyệt không trả lời lệnh điều khiển")
    except GoogleBrowserUnavailableError as exc:
        return False, str(exc)
    finally:
        try:
            drv.destroy()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def open_test(settings, text="Hello", timeout=90.0):
    """Nut 'Mo thu': mo Google Dich trong trinh duyet da chon, dich 1 tu,
    tra (ok, label, ket qua hoac loi). Xac minh CAPTCHA (neu co) tinh la
    'ok - Google can xac minh' vi cua so da hien cho user."""
    if browser_disabled():
        return False, "", f"Đường trình duyệt Google đã tắt trong phiên này ({browser_disabled_reason()})"
    clients = build_clients(settings)
    if not clients:
        return False, "", "Đang chọn cửa sổ riêng của app"
    errors = []
    for label, make, _note in clients:
        verifying = {"v": False}

        def _cb(url, verifying=verifying):
            verifying["v"] = True

        cli = SystemBrowserClient(make(), label=label, on_verification_needed=_cb)
        try:
            cli.start()
            out = cli.translate(text, "en", "vi", timeout=timeout)
            return True, label, out
        except GoogleBrowserTimeoutError:
            if verifying["v"]:
                return True, label, "Google cần xác minh (cửa sổ đã hiện)"
            errors.append(f"{label}: hết thời gian chờ")
        except Exception as exc:  # noqa
            errors.append(f"{label}: {exc}")
        finally:
            cli.close()
    return False, "", " | ".join(errors)


if __name__ == "__main__":  # chan doan nhanh: python -m app.system_browser
    print(json.dumps([b.as_dict() for b in detect_browsers()], ensure_ascii=False, indent=1))
    d = detect_default_browser()
    print("default:", d)
    sys.exit(0)
