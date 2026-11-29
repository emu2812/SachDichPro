"""llama-server GIA cho tests/test_ocr_vlm.py (OCRV).

Nhan dung tham so dong lenh ma app/ocr_vlm.LlamaServer truyen (-m, --mmproj,
--port, --host, ...), tra /health va /v1/chat/completions (stream SSE nhu
llama.cpp). Hanh vi theo bien moi truong:
  FAKE_LLAMA_TEXT   file chu tra ve (UTF-8)
  FAKE_LLAMA_MODE   normal | slow (moi manh 0,25 s) | loop | empty | length
                    | die  (FIXA: tien trinh chet sau manh 2, giua stream)
                    | hang (FIXA: treo TRUOC khi tra header - "dang xu ly anh")
                    | nostop (FIXA: stream dong khong finish_reason, khong [DONE])
                    | short (FIXA: chi tra 1/10 chu, finish "stop")
  FAKE_LLAMA_LOG    file ghi 1 dong / request (dem so lan doc that)
  FAKE_LLAMA_LOAD_S giay "nap mo hinh" truoc khi /health tra 200
"""

import http.server
import json
import os
import sys
import time


def _arg(name, default=None):
    a = sys.argv
    return a[a.index(name) + 1] if name in a else default


PORT = int(_arg("--port", "0"))
T0 = time.time()
LOAD_S = float(os.environ.get("FAKE_LLAMA_LOAD_S", "0.3"))
MODE = os.environ.get("FAKE_LLAMA_MODE", "normal")


def _text():
    p = os.environ.get("FAKE_LLAMA_TEXT")
    if p and os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    return "hello"


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        ok = self.path.startswith("/health") and time.time() - T0 >= LOAD_S
        body = b'{"status":"ok"}' if ok else b'{"status":"loading"}'
        self.send_response(200 if ok else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n) or b"{}")
        if MODE == "hang":
            time.sleep(3600)  # treo khong tra header (dang "xu ly anh")
        log = os.environ.get("FAKE_LLAMA_LOG")
        if log:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.time(), "max_tokens": req.get("max_tokens"),
                                    "argv_m": _arg("-m"), "cache_ram": _arg("--cache-ram"),
                                    "ctx": _arg("-c")}) + "\n")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        txt = _text()
        if MODE == "loop":
            txt = "abc def " * 400
        elif MODE == "empty":
            txt = ""
        elif MODE == "short":
            txt = txt[: max(1, len(txt) // 10)]
        parts = [txt[i:i + 40] for i in range(0, len(txt), 40)] or [""]
        try:
            for i, p in enumerate(parts):
                fin = None
                if i == len(parts) - 1 and MODE != "nostop":
                    fin = "length" if MODE == "length" else "stop"
                ev = {"choices": [{"delta": {"content": p}, "finish_reason": fin}]}
                self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                self.wfile.flush()
                if MODE == "die" and i == 1:
                    os._exit(1)  # server chet giua stream (khong finish_reason, khong [DONE])
                if MODE == "slow":
                    time.sleep(0.25)
            if MODE != "nostop":
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True


if __name__ == "__main__":
    srv = http.server.ThreadingHTTPServer((_arg("--host", "127.0.0.1"), PORT), H)
    srv.daemon_threads = True
    srv.serve_forever()
