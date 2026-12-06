"""MINORFIX-C C-CHR F3: everyday-Chrome mode ("ho so hang ngay") must connect,
or fail FAST with a clear Vietnamese message (then the app falls back to its own
profile), never hang 120 s on a websocket handshake.

Real cause (measured on the user's PC, Chrome 158, 2026-11-30 13:50-14:02,
raw logs MINORFIX/c/chr/s*.out + uia.log): in chrome://inspect toggle mode every
handshake request makes Chrome show its own "Cho phep" dialog; a dialog stays
after the client gave up (even after the toggle is turned off); a new
connection waits BEHIND it. Clicking "Cho phep" once then approves the dead
connection and the live handshake hangs -> 120 s timeout, and every failed try
leaves one more stale dialog (B5-B7 3/3).

Fakes used: a local TCP server playing Chrome (accepts, never answers / answers
101 later / serves the few CDP calls). The code under test is the REAL
system_browser.RealProfileDriver / real_profile_status.

Run: python tests/test_minorc_chr_f3.py   (exit 0 = all pass)
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import base64  # noqa: I001
import hashlib
import json
import os
import socket
import struct
import sys
try:  # MINORFIX-C: UTF-8 stdout truoc lenh in dau tien (test_final_s3 H; Windows cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("SACHDICH_DATA_DIR", tempfile.mkdtemp(prefix="sdchr_"))

from app import system_browser as SB  # noqa: E402
from app.google_browser import GoogleBrowserUnavailableError  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -- {detail}"), flush=True)


class FakeChrome:
    """Plays Chrome's toggle-mode DevTools server on 127.0.0.1:<random>."""

    def __init__(self, mode="hang"):
        self.mode = mode  # hang | close | allow_after:<s>
        self.allow = threading.Event()
        self.handshakes = 0
        self.cdp_calls = []
        self.lsock = socket.socket()
        self.lsock.bind(("127.0.0.1", 0))
        self.lsock.listen(16)
        self.port = self.lsock.getsockname()[1]
        self.path = "/devtools/browser/fake-" + os.urandom(4).hex()
        self.conns = []
        self._stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def write_port_file(self, ud):
        with open(os.path.join(ud, SB.DEVTOOLS_PORT_FILE), "w") as f:
            f.write(f"{self.port}\n{self.path}\n")

    def _accept(self):
        while not self._stop:
            try:
                c, _ = self.lsock.accept()
            except OSError:
                return
            self.conns.append(c)
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        try:
            data = b""
            while b"\r\n\r\n" not in data:
                ch = c.recv(4096)
                if not ch:
                    return  # bare TCP probe (port_listening): no request
                data += ch
            self.handshakes += 1
            key = ""
            for line in data.decode("latin-1").split("\r\n"):
                k, _, v = line.partition(":")
                if k.strip().lower() == "sec-websocket-key":
                    key = v.strip()
            if self.mode == "close":
                c.close()
                return
            if self.mode.startswith("allow_after:"):
                self.allow.wait(float(self.mode.split(":")[1]))
                self.allow.set()
            else:
                self.allow.wait()  # "user" never clicks until the test says so
            acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            c.sendall(
                (
                    "HTTP/1.1 101 WebSocket Protocol Handshake\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n"
                ).encode()
            )
            buf = b""
            while True:
                msg, buf = self._read_frame(c, buf)
                if msg is None:
                    return
                req = json.loads(msg)
                self.cdp_calls.append(req["method"])
                m = req["method"]
                res = {}
                if m == "Target.createTarget":
                    res = {"targetId": "T1"}
                elif m == "Target.attachToTarget":
                    res = {"sessionId": "S1"}
                elif m == "Browser.getWindowForTarget":
                    res = {"windowId": 7}
                elif m == "Runtime.evaluate":
                    res = {"result": {"type": "number", "value": 2}}
                out = {"id": req["id"], "result": res}
                if "sessionId" in req:
                    out["sessionId"] = req["sessionId"]
                self._send_frame(c, json.dumps(out).encode())
        except OSError:
            return

    @staticmethod
    def _read_frame(c, buf):
        def need(n, buf):
            while len(buf) < n:
                ch = c.recv(65536)
                if not ch:
                    raise OSError("closed")
                buf += ch
            return buf

        try:
            buf = need(2, buf)
        except OSError:
            return None, buf
        b1, b2 = buf[0], buf[1]
        n = b2 & 0x7F
        off = 2
        if n == 126:
            buf = need(4, buf)
            n = struct.unpack(">H", buf[2:4])[0]
            off = 4
        elif n == 127:
            buf = need(10, buf)
            n = struct.unpack(">Q", buf[2:10])[0]
            off = 10
        buf = need(off + 4 + n, buf)
        mk = buf[off : off + 4]
        payload = bytes(b ^ mk[i % 4] for i, b in enumerate(buf[off + 4 : off + 4 + n]))
        rest = buf[off + 4 + n :]
        if (b1 & 0x0F) == 0x8:
            return None, rest
        return payload.decode(), rest

    @staticmethod
    def _send_frame(c, payload):
        n = len(payload)
        h = bytes([0x81]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n))
        c.sendall(h + payload)

    def stop(self):
        self._stop = True
        self.allow.set()
        try:
            self.lsock.close()
        except OSError:
            pass
        for c in self.conns:
            try:
                c.close()
            except OSError:
                pass


def run_create(drv, limit):
    """drv.create() in a thread; returns (finished, seconds, exception)."""
    box = {}

    def _go():
        t0 = time.time()
        try:
            drv.create("t", "about:blank")
            box["exc"] = None
        except BaseException as e:  # noqa: BLE001
            box["exc"] = e
        box["dt"] = time.time() - t0

    th = threading.Thread(target=_go, daemon=True)
    th.start()
    th.join(limit)
    if th.is_alive():
        return False, limit, None
    return True, box["dt"], box["exc"]


# ---------------------------------------------------------------- C1 stale port file
ud = tempfile.mkdtemp(prefix="ud_stale_")
s = socket.socket()
s.bind(("127.0.0.1", 0))
dead_port = s.getsockname()[1]
s.close()  # nothing listens there any more
with open(os.path.join(ud, SB.DEVTOOLS_PORT_FILE), "w") as f:
    f.write(f"{dead_port}\n/devtools/browser/old-uuid\n")
t0 = time.time()
st = SB.real_profile_status("chrome", ud)
dt = time.time() - t0
check("C1 stale DevToolsActivePort without listener -> state 'stale' (file not trusted)", st["state"] == "stale", repr(st))
check("C1b stale check is fast (< 3 s)", dt < 3.0, f"{dt:.2f}s")
check(
    "C1c stale message tells the user what to do (chrome://inspect ... bật)",
    "chrome://inspect" in st["message"] and "bật" in st["message"],
    st["message"],
)
fin, dt, exc = run_create(SB.RealProfileDriver("c1", user_data_dir=ud), 10)
check(
    "C1d RealProfileDriver.create with stale file fails fast with GoogleBrowserUnavailableError",
    fin and isinstance(exc, GoogleBrowserUnavailableError) and dt < 3.0,
    f"fin={fin} dt={dt:.2f} exc={exc!r}",
)

# ---------------------------------------------------------------- C2 TCP accepted, handshake never answered
fc = FakeChrome("hang")
ud2 = tempfile.mkdtemp(prefix="ud_hang_")
fc.write_port_file(ud2)
check("C2a fake Chrome looks 'ready' to the status check (port listening)", SB.real_profile_status("chrome", ud2)["state"] == "ready")
fin, dt, exc = run_create(SB.RealProfileDriver("c2", user_data_dir=ud2), 30)
check(
    "C2 handshake never answered -> create() returns within 25 s (old code: 120 s)",
    fin and dt <= 25.0,
    f"finished={fin} after {dt:.1f}s",
)
msg = str(exc) if exc is not None else ""
check(
    "C2b error is GoogleBrowserUnavailableError (-> app falls back to its own profile)",
    isinstance(exc, GoogleBrowserUnavailableError),
    repr(exc),
)
check(
    "C2c message is clear Vietnamese: says to press 'Cho phép' and that the app uses its own profile this time",
    "Cho phép" in msg and "hồ sơ" in msg and "timed out" not in msg,
    msg,
)
n_after_first = fc.handshakes
# second try while the first is still waiting for the user's click: NO new connection
fin2, dt2, exc2 = run_create(SB.RealProfileDriver("c2", user_data_dir=ud2), 30)
check(
    "C3 second try while the first still waits -> no 2nd handshake (no 2nd 'Cho phép' dialog piling up)",
    fin2 and fc.handshakes == n_after_first == 1,
    f"handshakes={fc.handshakes} (first={n_after_first}) fin={fin2}",
)
# the user now clicks "Cho phép" (Chrome answers the ORIGINAL pending connection)
fc.allow.set()
time.sleep(0.5)
drv3 = SB.RealProfileDriver("c2", user_data_dir=ud2)
fin3, dt3, exc3 = run_create(drv3, 30)
check(
    "C4 after the user's click the next try connects on the SAME approved connection (no new dialog)",
    fin3 and exc3 is None and fc.handshakes == 1 and "Target.createTarget" in fc.cdp_calls,
    f"fin={fin3} exc={exc3!r} handshakes={fc.handshakes} calls={fc.cdp_calls}",
)
check("C4b connected fast (< 5 s)", fin3 and dt3 < 5.0, f"{dt3:.2f}s")
try:
    drv3.destroy()
except Exception:
    pass
check("C4c destroy closes only the app's own tab (Target.closeTarget)", "Target.closeTarget" in fc.cdp_calls, repr(fc.cdp_calls))
fc.stop()

# ---------------------------------------------------------------- C5 user clicks within the fast wait
fc5 = FakeChrome("allow_after:2")
ud5 = tempfile.mkdtemp(prefix="ud_allow_")
fc5.write_port_file(ud5)
drv5 = SB.RealProfileDriver("c5", user_data_dir=ud5)
fin5, dt5, exc5 = run_create(drv5, 30)
check("C5 'Cho phép' clicked after 2 s -> connects on the first try", fin5 and exc5 is None and 1.5 <= dt5 < 10, f"fin={fin5} dt={dt5:.2f} exc={exc5!r}")
try:
    drv5.destroy()
except Exception:
    pass
fc5.stop()

# ---------------------------------------------------------------- C6 Chrome refuses (closes) -> fast error, next try reconnects
fc6 = FakeChrome("close")
ud6 = tempfile.mkdtemp(prefix="ud_close_")
fc6.write_port_file(ud6)
fin6, dt6, exc6 = run_create(SB.RealProfileDriver("c6", user_data_dir=ud6), 30)
check("C6 Chrome closes the handshake (user pressed Từ chối) -> fast error", fin6 and isinstance(exc6, GoogleBrowserUnavailableError) and dt6 < 5, f"fin={fin6} dt={dt6:.2f} exc={exc6!r}")
fin6b, _dt, _e = run_create(SB.RealProfileDriver("c6", user_data_dir=ud6), 30)
check("C6b a refused connection is not reused: next try opens a new handshake", fin6b and fc6.handshakes == 2, f"handshakes={fc6.handshakes}")
fc6.stop()

# ---------------------------------------------------------------- C7 toggle turned off+on (new ws path) -> old pending dropped
fc7 = FakeChrome("hang")
ud7 = tempfile.mkdtemp(prefix="ud_cycle_")
fc7.write_port_file(ud7)
run_create(SB.RealProfileDriver("c7", user_data_dir=ud7), 30)
fc7b = FakeChrome("allow_after:1")
fc7b.write_port_file(ud7)  # Chrome wrote a fresh DevToolsActivePort (new port + uuid)
fin7, dt7, exc7 = run_create(SB.RealProfileDriver("c7", user_data_dir=ud7), 30)
check("C7 after the toggle is cycled the app uses the NEW port/path and connects", fin7 and exc7 is None and fc7b.handshakes == 1, f"fin={fin7} exc={exc7!r} hs={fc7b.handshakes}")
fc7.stop()
fc7b.stop()

# ---------------------------------------------------------------- C8 old mode untouched: own-profile driver keeps its timeout
check("C8 own-profile driver timeout unchanged (_CdpPageDriver.connect_timeout == 20)", SB._CdpPageDriver.connect_timeout == 20.0)
check("C8b everyday-profile fast wait is seconds, not 120 s", getattr(SB.RealProfileDriver, "connect_timeout", 120.0) <= 20.0, str(getattr(SB.RealProfileDriver, "connect_timeout", None)))

npass = sum(1 for _, ok in RESULTS if ok)
print(f"\n{npass}/{len(RESULTS)} PASS")
sys.exit(0 if npass == len(RESULTS) else 1)
