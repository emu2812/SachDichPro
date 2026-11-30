"""Worker "Cua so rieng cua phan mem" GIA cho tests/test_gwin_persist.py (GWIN).

Chay DUNG ``app.google_browser._worker_main`` (che do ben, kenh conn, khoa,
diem noi lai) - chi thay WebView2 bang driver gia (khong cua so that, khong
mang). Moi su kien ghi vao ``<persist_dir>/windows.log`` ("<pid> <su kien>").

Mo phong:
- "user dong cua so": test tao file ``<persist_dir>/USER_CLOSE_<pid>`` -> vong
  GUI ket thuc (nhu nut X cua WebView2).
- trang dong y cookie (G8): cau bat dau bang "CONSENT" -> trang
  consent.google.com cho toi khi co file ``CONSENT_OK`` (= user bam Chap nhan);
  sau do trang ve translate.google.com (khong phai cau dang hoi) cho toi khi app
  tai lai URL dich.
"""

import os
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import google_browser as gb  # noqa: E402

D = gb._parse_persist_arg(sys.argv[1:]) or os.environ.get("GWIN_DIR") or "."


def log(ev):
    """Ghi 1 dong '<pid> <su kien>'. Nhieu tien trinh cung ghi: Windows 'a' KHONG nguyen tu giua
    cac tien trinh (PC wintest: dong bi tron -> 'not enough values to unpack') -> khoa file."""
    line = f"{os.getpid()} {ev}\n".encode()
    with open(os.path.join(D, "windows.log.lock"), "a+b") as lk:
        if os.name == "nt":
            import msvcrt

            lk.seek(0)
            while True:
                try:
                    msvcrt.locking(lk.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.01)
        else:
            import fcntl

            fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            with open(os.path.join(D, "windows.log"), "ab") as f:
                f.write(line)
        finally:
            if os.name == "nt":
                lk.seek(0)
                msvcrt.locking(lk.fileno(), msvcrt.LK_UNLCK, 1)


class FakeDriver(gb.WebViewDriver):
    requires_main_thread_loop = True  # nhu pywebview that

    def __init__(self):
        self.url = "about:blank"
        self._destroyed = False
        self._user_closed = False
        self._done = threading.Event()
        self._after_consent = False

    def create(self, title, url):
        self.url = url
        log("create")

    def start_loop(self, on_ready=None):
        if on_ready is not None:
            # pywebview 6.2.1: func chay trong luong KHONG daemon.
            threading.Thread(target=on_ready).start()
        flag = os.path.join(D, f"USER_CLOSE_{os.getpid()}")
        while not self._done.is_set():
            if os.path.exists(flag):
                self._user_closed = True
                log("user_closed")
                break
            time.sleep(0.05)

    def load_url(self, url):
        self.url = url
        self._after_consent = False
        log("load " + (parse_qs(urlparse(url).query).get("q") or [""])[0][:30])

    def evaluate_js(self, script):
        if ".click(" in script or "submit(" in script:
            log("FORBIDDEN_JS")
        u = urlparse(self.url)
        text = (parse_qs(u.query).get("q") or [""])[0]
        if text.startswith("CONSENT"):
            if not os.path.exists(os.path.join(D, "CONSENT_OK")):
                self._after_consent = True
                return {
                    "url": "https://consent.google.com/ml?continue=https://translate.google.com/m&hl=en",
                    "result": None,
                    "body": "Before you continue to Google\nWe use cookies and data to...\nReject all\nAccept all",
                    "consent": True,
                }
            if self._after_consent:
                return {"url": "https://translate.google.com/", "result": None, "body": "Google Translate"}
        if u.hostname != "translate.google.com":
            return {"url": self.url, "result": None, "body": ""}
        return {"url": self.url, "result": f"VI[{text}]#{os.getpid()}", "body": ""}

    def current_url(self):
        return self.url

    def show(self):
        log("show")

    def hide(self):
        log("hide")

    def destroy(self):
        if not self._destroyed:
            self._destroyed = True
            log("destroy")
        self._done.set()

    def is_alive(self):
        return not self._destroyed

    def is_open(self):
        return not self._destroyed and not self._user_closed


if __name__ == "__main__":
    rc = gb._worker_main(driver_factory=FakeDriver)
    log(f"exit {rc}")
    sys.exit(rc)
