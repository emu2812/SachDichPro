"""Giao dien trinh sua ban dich tren PC (man hinh that): loc cho vang,
sua + Ctrl+S het vang, F3, da soat, lich su, chup anh de doc mat."""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import user_edits as UE  # noqa: E402
from app.edit_window import EditWindow  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

ROOT = _isolate.ROOT
SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical"}
tr = Translator(dict(SETTINGS),
                tm=TranslationMemory(os.path.join(ROOT, "gui_tm.db")))
store = UE.EditStore(os.path.join(ROOT, "gui_edits.db"))
tr._edit_store = store
calls = []
tr.translate_raw = lambda t, s, d: calls.append(t) or "[google] " + t

src = os.path.join(ROOT, "gui_book.pdf")
import fitz  # noqa: E402
doc = fitz.open()
texts = ["Cells of the immune system originate in the bone marrow.",
         "Antibodies are produced by plasma cells in lymphoid tissues."]
for t in texts:
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300), t, fontsize=12)
doc.save(src)
doc.close()
tr.tm.put(texts[0], "Tế bào miễn dịch từ tủy xương (máy).",
          "en", "vi", "medical", {}, True, "google")
# trang 2 khong co ban dich -> giu goc + vang trong danh muc


class FakeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.translator = tr
        self.pages = []
        self.glossary_added = []

    def _current_options(self):
        return {"src_lang": "en", "dst_lang": "vi", "specialty": "medical",
                "glossary": {}}

    def add_book_glossary_term(self, path, term, trans):
        self.glossary_added.append((term, trans))

    def reexport_edited(self, src_path, prev_out, book_id):
        dst = UE.unique_da_sua_path(prev_out or src_path)
        rep = UE.rebuild_pdf_edited(src_path, prev_out, dst, tr,
                                    self._current_options(),
                                    store.edited_pages(book_id))
        return dst, rep


app = FakeApp()
app.withdraw()
win = EditWindow(app, src, prev_out=None, initial_filter="yellow")


def pump(n=60):
    for _ in range(n):
        app.update()
        app.after(30)
        app.update()


pump(80)
check("danh muc dung xong, co doan", len(win.segments) >= 2,
      f"segs={len(win.segments)} status={win.status_lbl.cget('text')}")
check("loc cho vang hien doan giu goc",
      any(s["status"] == "kept_original" for s in win.shown),
      str([(s["page"], s["status"]) for s in win.shown]))
# chon doan giu goc, dien tay, Ctrl+S
target = [s for s in win.shown if s["status"] == "kept_original"][0]
win.refresh_list(keep_key=target["seg_key"])
pump(5)
win.trans_text.delete("1.0", "end")
win.trans_text.insert("1.0", "Kháng thể do tương bào sản xuất ở mô bạch huyết.")
win.save_current()
pump(5)
seg_after = [s for s in win.segments
             if s["seg_key"] == target["seg_key"]][0]
check("luu sua het vang ngay", seg_after["status"] == "edited"
      and "tương bào" in seg_after["trans"])
check("0 Google trong trinh sua", calls == [])
# F3 + da soat + lich su
win.next_yellow()
pump(5)
win.mark_reviewed()
pump(5)
check("danh dau da soat ghi ben",
      target["seg_key"] in store.reviewed_keys(win.book_id))
hist = store.history(win.book_id)
check("lich su co lan sua vua luu", len(hist) >= 1)
# xuat lai
win.reexport()
import time as _time
_deadline = _time.time() + 180
while _time.time() < _deadline and not win.prev_out:
    pump(10)
check("xuat lai -da-sua xong, 0 Google",
      win.prev_out and os.path.exists(win.prev_out) and calls == [],
      f"out={win.prev_out} status={win.status_lbl.cget('text')}")
if win.prev_out and os.path.exists(win.prev_out):
    with fitz.open(win.prev_out) as d:
        txt = " ".join(d[i].get_text().replace("\n", " ")
                       for i in range(len(d)))
    check("file xuat lai chua ban sua tay", "tương bào" in txt, txt[:240])
# chup anh giao dien de doc mat
try:
    app.deiconify()
    win.deiconify()
    win.lift()
    win.focus_force()
    pump(40)
    print("WIN", win.winfo_width(), win.winfo_height(), win.winfo_viewable(),
          win.winfo_rootx(), win.winfo_rooty())
    # Phien SSH khong chup man hinh thuong duoc -> PrintWindow dung cua so.
    import ctypes
    from PIL import Image
    w, h = win.winfo_width(), win.winfo_height()
    user32 = ctypes.windll.user32
    hwnd = user32.GetAncestor(win.winfo_id(), 2) or win.winfo_id()
    gdi32 = ctypes.windll.gdi32
    hdc = user32.GetDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    ok = user32.PrintWindow(hwnd, mem, 2)
    if not ok:
        raise OSError("PrintWindow failed")
    class BMI(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16),
                    ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32),
                    ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32),
                    ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]
    bmi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBX", (w, h), buf.raw, "raw", "BGRX", 0, 1).convert("RGB")
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    shot = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "edit_window.png")
    img.save(shot)
    print("SCREENSHOT", shot)
    check("chup anh giao dien", os.path.getsize(shot) > 5000)
except Exception as e:  # noqa: BLE001
    check("chup anh giao dien", False, repr(e))

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
app.destroy()
sys.exit(1 if failed else 0)
