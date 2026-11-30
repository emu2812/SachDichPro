"""Trinh duyet GIA noi CDP (Chrome DevTools Protocol) cho test fix44.

Chay duoc 2 cach:
- Trong tien trinh test: ``FakeCdpServer(mode=...)`` (luong rieng).
- Nhu 1 "exe trinh duyet" gia: ``python tests/fake_cdp.py --user-data-dir=X
  --remote-debugging-port=0 ...`` -> ghi DevToolsActivePort vao X roi phuc
  vu den khi nhan Browser.close (giong Chrome that).

Hanh vi trang (bien moi truong FAKE_CDP_MODE hoac tham so mode):
- "ok": Runtime.evaluate tra ket qua dich "Xin chào [<q>]".
- "sorry": trang /sorry/ (CAPTCHA) mai mai.
- "sorry_then_ok": 3 lan poll dau la CAPTCHA, sau do co ket qua (mo phong
  user tich xong).
Moi lenh nhan duoc ghi vao ``self.log`` (va file FAKE_CDP_LOG neu dat)
de test kiem tra app KHONG goi lenh cam (Network.getCookies, Input.*...).
"""

import base64
import hashlib
import json
import os
import socket
import struct
import sys
import threading
from urllib.parse import parse_qs, urlparse

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _recv_exact(conn, n, buf):
    while len(buf[0]) < n:
        chunk = conn.recv(65536)
        if not chunk:
            raise ConnectionError("closed")
        buf[0] += chunk
    out, buf[0] = buf[0][:n], buf[0][n:]
    return out


def _read_frame(conn, buf):
    b1, b2 = _recv_exact(conn, 2, buf)
    op = b1 & 0x0F
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack(">H", _recv_exact(conn, 2, buf))[0]
    elif n == 127:
        n = struct.unpack(">Q", _recv_exact(conn, 8, buf))[0]
    mask = _recv_exact(conn, 4, buf) if b2 & 0x80 else b"\0\0\0\0"
    data = bytes(b ^ mask[i % 4] for i, b in enumerate(_recv_exact(conn, n, buf)))
    return op, data, bool(b1 & 0x80)


def _send_frame(conn, data, op=0x1, fin=True):
    head = bytes([(0x80 if fin else 0) | op])
    n = len(data)
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    conn.sendall(head + data)


class FakeCdpServer:
    def __init__(self, mode="ok", user_data_dir=None, browser_id="fake-guid",
                 fragment=False, consent_delay=0.0, deny=False, log_path=None):
        self.mode = mode
        self.user_data_dir = user_data_dir
        self.browser_id = browser_id
        self.fragment = fragment
        self.consent_delay = consent_delay
        self.deny = deny
        self.log = []
        self.log_path = log_path
        self.closed = threading.Event()
        self.targets = {"T0": {"targetId": "T0", "type": "page", "url": "about:blank"}}
        self.user_tabs = {"U1": {"targetId": "U1", "type": "page", "url": "https://mail.example/"}}
        self.url = "about:blank"
        self.polls = 0
        # fix45: so lan poll dau tra trang loi mang Chromium (mo phong mat mang)
        self.offline_polls = 0
        self.window_state = "normal"
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self._n = 0
        if user_data_dir:
            os.makedirs(user_data_dir, exist_ok=True)
            with open(os.path.join(user_data_dir, "DevToolsActivePort"), "w") as f:
                f.write(f"{self.port}\n/devtools/browser/{browser_id}\n")

    def start(self):
        threading.Thread(target=self.serve, daemon=True).start()
        return self

    def serve(self):
        while not self.closed.is_set():
            try:
                self.sock.settimeout(0.5)
                conn, _a = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _record(self, method, params):
        self.log.append((method, params))
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps([method, params]) + "\n")

    def _handle(self, conn):
        buf = [b""]
        try:
            req = b""
            while b"\r\n\r\n" not in req:
                c = conn.recv(4096)
                if not c:
                    return
                req += c
            head, buf[0] = req.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            key = ""
            for line in lines[1:]:
                k, _, v = line.partition(":")
                if k.strip().lower() == "sec-websocket-key":
                    key = v.strip()
            path = lines[0].split(" ")[1]
            if path != f"/devtools/browser/{self.browser_id}" or not key:
                conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                return
            if self.consent_delay:
                # Mo phong hop 'Cho phep' cua Chrome: bat tay cho user bam.
                self.closed.wait(self.consent_delay)
            if self.deny:
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return
            acc = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n"
                ).encode()
            )
            # ping tu may chu: client phai tra pong va bo qua
            _send_frame(conn, b"hi", op=0x9)
            while True:
                op, data, _fin = _read_frame(conn, buf)
                if op == 0x8:
                    return
                if op != 0x1:
                    continue
                msg = json.loads(data.decode())
                self._record(msg.get("method"), msg.get("params"))
                res, err, quit_after = self._dispatch(msg)
                # event thua truoc tra loi: client phai bo qua
                _send_frame(conn, json.dumps({"method": "Page.frameNavigated", "params": {}}).encode())
                out = {"id": msg["id"]}
                if err:
                    out["error"] = {"code": -32000, "message": err}
                else:
                    out["result"] = res
                raw = json.dumps(out).encode()
                if self.fragment and len(raw) > 10:
                    _send_frame(conn, raw[:5], op=0x1, fin=False)
                    _send_frame(conn, raw[5:], op=0x0, fin=True)
                else:
                    _send_frame(conn, raw)
                if quit_after:
                    self.closed.set()
                    try:
                        self.sock.close()
                    except OSError:
                        pass
                    return
        except (ConnectionError, OSError, ValueError):
            return
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _verdict(self):
        q = parse_qs(urlparse(self.url).query).get("q", [""])[0]
        self.polls += 1
        if self.polls <= self.offline_polls:
            return {
                "url": "chrome-error://chromewebdata/",
                "hasResult": False,
                "result": None,
                "body": "No internet  ERR_INTERNET_DISCONNECTED",
            }
        captcha = self.mode == "sorry" or (self.mode == "sorry_then_ok" and self.polls <= 3)
        if captcha:
            return {
                "url": "https://www.google.com/sorry/index?continue=x",
                "hasResult": False,
                "result": None,
                "body": "Our systems have detected unusual traffic from your computer network.",
            }
        return {"url": self.url, "hasResult": True, "result": f"Xin chào [{q}]", "body": ""}

    def _dispatch(self, msg):
        m = msg.get("method")
        p = msg.get("params") or {}
        sid = msg.get("sessionId")
        if sid and sid[2:] not in self.targets and sid[2:] not in self.user_tabs:
            # Nhu Chrome that: tab da dong -> lenh vao phien do bao loi.
            return None, f"Session with given id not found. ({m})", False
        if m == "Target.getTargets":
            return {"targetInfos": list(self.targets.values()) + list(self.user_tabs.values())}, None, False
        if m == "Target.createTarget":
            self._n += 1
            tid = f"N{self._n}"
            self.targets[tid] = {"targetId": tid, "type": "page", "url": p.get("url")}
            return {"targetId": tid}, None, False
        if m == "Target.attachToTarget":
            if p.get("targetId") not in self.targets and p.get("targetId") not in self.user_tabs:
                return None, "No target", False
            return {"sessionId": "S-" + p["targetId"]}, None, False
        if m == "Target.closeTarget":
            self.targets.pop(p.get("targetId"), None)
            self.user_tabs.pop(p.get("targetId"), None)
            return {"success": True}, None, False
        if m == "Browser.getWindowForTarget":
            return {"windowId": 7, "bounds": {}}, None, False
        if m == "Browser.setWindowBounds":
            self.window_state = (p.get("bounds") or {}).get("windowState", self.window_state)
            return {}, None, False
        if m == "Page.bringToFront":
            return {}, None, False
        if m == "Page.navigate":
            self.url = p.get("url") or ""
            return {"frameId": "F"}, None, False
        if m == "Runtime.evaluate":
            expr = p.get("expression") or ""
            if expr == "1+1":
                return {"result": {"type": "number", "value": 2}}, None, False
            if expr == "window.location.href":
                return {"result": {"type": "string", "value": self.url}}, None, False
            return {"result": {"type": "object", "value": self._verdict()}}, None, False
        if m == "Browser.close":
            return {}, None, True
        return None, f"'{m}' wasn't found", False


def _main(argv):
    ud = None
    for a in argv:
        if a.startswith("--user-data-dir="):
            ud = a.split("=", 1)[1]
    if not ud:
        return 2
    mode = os.environ.get("FAKE_CDP_MODE", "ok")
    srv = FakeCdpServer(mode=mode, user_data_dir=ud, log_path=os.environ.get("FAKE_CDP_LOG"))
    srv.serve()
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
