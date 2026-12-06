"""1.6.8: Biểu tượng ở khay hệ thống (system tray) - DEFERRED_vi mục 3.

* Chỉ Windows, dùng pystray (LGPLv3, nhập động - xem THIRD_PARTY_NOTICES). Không có
  pystray / không phải Windows / lỗi -> tính năng tự tắt, app chạy như 1.6.7.
* Biểu tượng hiện khi app mở (cài đặt "tray_icon", mặc định bật); chữ khi rê chuột =
  tiêu đề cửa sổ (đã có % tiến độ). Menu: "Hiện cửa sổ", "Thoát".
* "Thu nhỏ xuống khay" (cài đặt "tray_minimize", mặc định TẮT - không đổi thói quen):
  bấm thu nhỏ -> cửa sổ ẩn, chỉ còn biểu tượng; bấm biểu tượng -> hiện lại.
* Luồng: pystray chạy luồng riêng; mọi lệnh từ menu đi qua hàng đợi, LUỒNG CHÍNH Tk lấy
  ra (after) - không bao giờ gọi Tk từ luồng pystray.
"""

from __future__ import annotations

import os
import queue
import threading

POLL_MS = 400
TITLE_EVERY_MS = 2000


def _default_backend():
    """(pystray module, PIL.Image) hoặc None. Chỉ Windows."""
    if os.name != "nt":
        return None
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401

        return pystray
    except Exception:  # noqa: BLE001 - thieu/loi -> tat tinh nang
        return None


def make_image(size=64):
    """Biểu tượng đơn giản tự vẽ (sách xanh) - không cần file ảnh."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = size // 8
    d.rounded_rectangle((m, m, size - m, size - m), radius=size // 8, fill=(30, 102, 196, 255))
    d.rectangle((size // 2 - 1, m + 4, size // 2 + 1, size - m - 4), fill=(255, 255, 255, 255))
    return img


class Tray:
    """labels: dict show/quit/title. on_show/on_quit chạy ở LUỒNG CHÍNH (qua pump())."""

    def __init__(self, labels, on_show, on_quit, backend=None):
        self.labels = dict(labels)
        self.on_show = on_show
        self.on_quit = on_quit
        self.q = queue.Queue()
        self.icon = None
        self.thread = None
        self.backend = backend
        self.running = False

    # luong pystray -> chi dua vao hang doi
    def _post(self, what):
        self.q.put(what)

    def start(self):
        b = self.backend
        if b is None:
            return False
        try:
            menu = b.Menu(b.MenuItem(self.labels["show"], lambda *_a: self._post("show"), default=True),
                          b.MenuItem(self.labels["quit"], lambda *_a: self._post("quit")))
            self.icon = b.Icon("SachDichPro", make_image(), self.labels.get("title", "SachDich Pro"), menu)
            self.thread = threading.Thread(target=self.icon.run, name="sachdich-tray", daemon=True)
            self.thread.start()
            self.running = True
            return True
        except Exception:  # noqa: BLE001
            self.icon = None
            self.running = False
            return False

    def pump(self):
        """Gọi ở luồng chính: xử lý lệnh từ menu. Trả danh sách lệnh đã xử lý."""
        done = []
        while True:
            try:
                what = self.q.get_nowait()
            except queue.Empty:
                break
            done.append(what)
            try:
                (self.on_show if what == "show" else self.on_quit)()
            except Exception:  # noqa: BLE001
                pass
        return done

    def set_title(self, text):
        if self.icon is not None:
            try:
                t = str(text or "")[:120]  # Windows gioi han 128 ky tu
                if getattr(self.icon, "title", None) != t:
                    self.icon.title = t
            except Exception:  # noqa: BLE001
                pass

    def stop(self):
        self.running = False
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self.icon = None
