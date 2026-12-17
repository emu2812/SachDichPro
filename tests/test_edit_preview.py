"""Bam sua ngay tren trang PDF (PC): khung vang bam duoc, hop sua canh
doan, luu het vang, xem truoc cap nhat, zoom van bam dung, dong bo
danh sach <-> trang, 0 Google."""
import os
import sys
import time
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


from app import edit_preview as EP  # noqa: E402
from app import user_edits as UE  # noqa: E402
from app.edit_window import EditWindow  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

# -- hinh hoc thuan -------------------------------------------------------
segs = [{"seg_key": "1:a", "status": "translated", "bbox": [0, 0, 500, 700]},
        {"seg_key": "1:b", "status": "kept_original",
         "bbox": [60, 80, 535, 200]}]
check("bam trung khung nho nhat khi chong nhau",
      EP.segment_at_point(segs, 100, 100)["seg_key"] == "1:b")
check("bam ngoai moi khung -> None",
      EP.segment_at_point(segs, 580, 800) is None)
check("doan khong khung khong bam duoc",
      EP.segment_at_point([{"seg_key": "1:c", "status": "yellow",
                            "bbox": None}], 10, 10) is None)
check("hop sua khong tran man hinh",
      EP.clamp_popup(1900, 1000, 560, 470, 1920, 1080) == (1352, 602))

ROOT = _isolate.ROOT
SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": True, "specialty": "medical"}
tr = Translator(dict(SETTINGS),
                tm=TranslationMemory(os.path.join(ROOT, "pv_tm.db")))
store = UE.EditStore(os.path.join(ROOT, "pv_edits.db"))
tr._edit_store = store
calls = []
tr.translate_raw = lambda t, s, d: calls.append(t) or "[google] " + t

src = os.path.join(ROOT, "pv_book.pdf")
import fitz  # noqa: E402
doc = fitz.open()
texts = ["Cells of the immune system originate in the bone marrow "
         "and mature in lymphoid tissues.",
         "Antibodies are produced by plasma cells in lymphoid tissues "
         "after antigen stimulation."]
for t in texts:
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300), t, fontsize=12)
doc.save(src)
doc.close()
tr.tm.put(texts[0], "Tế bào miễn dịch từ tủy xương (máy).",
          "en", "vi", "medical", {}, True, "google")
# trang 2 khong co ban dich -> giu goc + vang, bam dien tay duoc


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

    def _tesseract_cmd(self):
        return os.environ.get("SACHDICH_TESSERACT")

    def reexport_edited(self, src_path, prev_out, book_id):
        dst = UE.unique_da_sua_path(prev_out or src_path)
        rep = UE.rebuild_pdf_edited(src_path, prev_out, dst, tr,
                                    self._current_options(),
                                    store.edited_pages(book_id))
        return dst, rep


app = FakeApp()
win = EditWindow(app, src, prev_out=None, initial_filter="yellow")


def pump(n=40):
    for _ in range(n):
        app.update()
        app.after(25)
        app.update()


pump(90)
win.deiconify(); win.lift(); win.focus_force(); pump(20)
print("CANVAS", win.preview_canvas.winfo_width(),
      win.preview_canvas.winfo_height(), win._preview_scale_used)
check("danh muc + xem truoc san sang",
      len(win.segments) >= 2 and win._preview_total == 2,
      f"segs={len(win.segments)} total={win._preview_total} "
      f"status={win.status_lbl.cget('text')}")
kept = [s for s in win.segments if s["status"] == "kept_original"]
check("doan giu goc co khung tren trang",
      bool(kept) and bool(kept[0].get("bbox")), str(kept))
target = kept[0]
win.preview_goto(target["page"], seg=target)
pump(10)
check("xem truoc dung trang doan vang",
      win._preview_page == target["page"]
      and len(win.preview_canvas.find_withtag("seg")) >= 1)


def click_segment(seg):
    bb = seg["bbox"]
    scale = win._preview_scale_used
    cx = (bb[0] + bb[2]) / 2 * scale
    cy = (bb[1] + bb[3]) / 2 * scale
    # canvasx/canvasy cong them diem cuon: dat goc cuon ve 0 truoc
    win.preview_canvas.xview_moveto(0)
    win.preview_canvas.yview_moveto(0)
    pump(3)
    # Phien SSH 0 cua so 1x1: event_generate khong toi canvas; goi thang
    # handler voi toa do canvas nhu chuot that (hit-test + hop sua that).
    from types import SimpleNamespace
    win._preview_click(SimpleNamespace(
        x=int(cx), y=int(cy),
        x_root=win.winfo_rootx() + int(cx),
        y_root=win.winfo_rooty() + int(cy)))
    pump(10)


click_segment(target)
check("bam khung vang mo hop sua dung doan",
      win._popup is not None and win.current["seg_key"] == target["seg_key"],
      f"popup={win._popup} current={win.current}")
# dien tay trong hop sua roi Ctrl+S
popup = win._popup
text_widgets = [w for w in popup.winfo_children()
                if isinstance(w, tk.Text)]
trans_w = text_widgets[-1]
trans_w.delete("1.0", "end")
trans_w.insert("1.0", "Kháng thể do tương bào sản xuất sau kích thích "
                       "kháng nguyên.")
# Phien 0 khong co focus that: bam thang nut Luu (Ctrl+S cung handler)
def _btn(win_, prefix):
    stack = list(win_.winfo_children())
    while stack:
        w = stack.pop()
        stack += list(w.winfo_children())
        try:
            if str(w.cget("text")).startswith(prefix):
                return w
        except Exception:
            pass
    return None
_btn(popup, "Lưu sửa").invoke()
pump(15)
seg_after = [s for s in win.segments
             if s["seg_key"] == target["seg_key"]][0]
check("luu tu hop sua: het vang, dung ban sua tay",
      seg_after["status"] == "edited"
      and "tương bào" in seg_after["trans"])
check("xem truoc phu ban sua ngay sau luu",
      len(win.preview_canvas.find_withtag("overlay")) >= 1)
check("0 Google khi bam sua", calls == [], str(calls))
# cho dung lai trang chinh xac o nen
deadline = time.time() + 240
while time.time() < deadline and "đã dựng lại" not in \
        win.status_lbl.cget("text"):
    pump(10)
check("trang xem truoc dung lai chinh xac sau luu",
      "đã dựng lại" in win.status_lbl.cget("text"),
      win.status_lbl.cget("text"))
check("0 Google sau dung lai trang", calls == [], str(calls))
with fitz.open(win._preview_single[1]) as d:
    ptxt = d[0].get_text()
check("trang dung lai chua ban sua tay", "tương bào" in ptxt, ptxt[:200])

# zoom roi bam lai van dung doan
win.preview_zoom(1.25)
win.preview_zoom(1.25)
pump(10)
seg_now = [s for s in win.segments
           if s["seg_key"] == target["seg_key"]][0]
click_segment(seg_now)
check("phong to van bam dung doan",
      win._popup is not None
      and win.current["seg_key"] == target["seg_key"])
_btn(win._popup, "Huỷ").invoke()
pump(5)
check("Esc dong hop sua khong luu", win._popup is None)

# dong bo danh sach -> xem truoc: chon doan trang 1
win.filter_var.set("Tất cả đoạn")
win.refresh_list()
pump(5)
first = win.shown[0]
win.tree.selection_set("0")
win.tree.event_generate("<<TreeviewSelect>>", when="now")
pump(10)
check("chon danh sach -> xem truoc nhay dung trang",
      win._preview_page == first["page"],
      f"preview={win._preview_page} seg_page={first['page']}")

# chup anh de doc mat (PrintWindow dung cua so)
try:
    app.deiconify()
    win.deiconify()
    win.lift()
    win.focus_force()
    win.preview_goto(target["page"])
    pump(40)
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
    if not user32.PrintWindow(hwnd, mem, 2):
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
    img = Image.frombuffer("RGBX", (w, h), buf.raw, "raw", "BGRX", 0, 1)
    img = img.convert("RGB")
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    shot = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "edit_preview.png")
    img.save(shot)
    print("SCREENSHOT", shot, w, h)
    check("chup anh xem truoc bam sua", os.path.getsize(shot) > 5000)
except Exception as e:  # noqa: BLE001
    check("chup anh xem truoc bam sua", False, repr(e))

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
app.destroy()
sys.exit(1 if failed else 0)
