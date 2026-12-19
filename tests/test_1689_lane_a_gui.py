"""1.6.8.9 lane A GUI tren PC 125%: menu nhom gon (dem dieu khien),
loc doan kho, uu tien soát, hop thoai moi mo duoc, phien soát nho.
Tong hop, 0 mang, chup anh doc mat."""
import os
import sys
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import user_edits as UE  # noqa: E402
from app import edit_window as EW  # noqa: E402
from app.edit_window import EditWindow  # noqa: E402
# Hop thoai thong bao modal khong duoc treo test tu dong tren PC.
EW.messagebox.showinfo = lambda *a, **k: print("SHOWINFO", a[:1])
EW.messagebox.askyesno = lambda *a, **k: False
EW.messagebox.askyesnocancel = lambda *a, **k: None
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
         "Antibodies are produced by plasma cells in lymphoid tissues.",
         "The dose is 5 mg/kg every 8 hours for adult patients here."]
for t in texts:
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300), t, fontsize=12)
doc.set_toc([[1, "Chapter 1 Cells", 1], [1, "Chapter 2 Antibodies", 2]])
doc.save(src)
doc.close()
tr.tm.put(texts[0], "Tế bào miễn dịch từ tủy xương (máy).",
          "en", "vi", "medical", {}, True, "google")


class FakeApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.translator = tr
        self.pages = []
        self.glossary_added = []

    def _current_options(self):
        return {"src_lang": "en", "dst_lang": "vi",
                "specialty": "medical", "glossary": {}}

    def add_book_glossary_term(self, path, term, trans):
        self.glossary_added.append((term, trans))

    def reexport_edited(self, src_path, prev_out, book_id):
        dst = UE.unique_da_sua_path(prev_out or src_path)
        rep = UE.rebuild_pdf_edited(src_path, prev_out, dst, tr,
                                    self._current_options(),
                                    store.edited_pages(book_id))
        return dst, rep

    def _tesseract_cmd(self):
        return os.environ.get("SACHDICH_TESSERACT") or "tesseract"


app = FakeApp()
app.geometry("400x200+0+0")
win = EditWindow(app, src, prev_out=None, initial_filter="yellow")


def pump(n=40):
    import time
    for _ in range(n):
        app.update_idletasks()
        app.update()
        time.sleep(0.05)


pump(80)
check("danh muc dung xong", len(win.segments) >= 2,
      f"segs={len(win.segments)}")

# --- dem dieu khien: menu nhom thay 21 nut cong cu + 3 nut hang duoi ---
def all_widgets(w):
    out = [w]
    for c in w.winfo_children():
        out += all_widgets(c)
    return out


widgets = all_widgets(win)
buttons = [w for w in widgets if isinstance(w, ttk.Button)]
menubuttons = [w for w in widgets if isinstance(w, ttk.Menubutton)]
btn_texts = [w.cget("text") for w in buttons]
menu_texts = [w.cget("text") for w in menubuttons]
print("BUTTONS", len(buttons), btn_texts)
print("MENUBUTTONS", len(menubuttons), menu_texts)
check("5 nut menu nhom cong cu", len(menubuttons) == 5, str(menu_texts))
check("khong con hang 21 nut cong cu rieng le",
      not any(t in btn_texts for t in
              ("Bảng thuật ngữ", "Kiểm nhất quán", "Danh sách vàng",
               "Tìm–thay toàn cuốn", "Lịch sử sửa")),
      str(btn_texts))
check("nut cot loi van o ngoai (luu/vang/xuat lai)",
      any("Lưu sửa" in t for t in btn_texts)
      and any("Chỗ vàng tiếp" in t for t in btn_texts)
      and any("Xuất lại" in t for t in btn_texts), str(btn_texts))
check("nut ghim doan kho canh ghi chu",
      any("Đoạn khó" in t for t in btn_texts), str(btn_texts))
group_items = [label for _g, items in win._tool_groups
               for label, _c in items]
check("tinh nang moi nam trong menu nhom",
      any("Gợi ý từ sửa tay" in t for t in group_items)
      and any("Đoạn khó" in t for t in group_items)
      and any("Nhảy tới trang in" in t for t in group_items)
      and any("Kiểm trước xuất" in t for t in group_items)
      and any("Dọn khoảng trắng" in t for t in group_items)
      and any("viết tắt" in t for t in group_items)
      and any("Tên riêng" in t for t in group_items)
      and any("Hoàn tác cả phiên" in t for t in group_items),
      str(group_items))

# --- ghim doan kho + loc --------------------------------------------------
target = win.segments[0]
win.refresh_list(keep_key=target["seg_key"])
pump(5)
win.note_var.set("đoạn khó kiểm tra")
win.toggle_hard()
pump(5)
win.filter_var.set("Đoạn khó")
win.refresh_list()
pump(5)
check("loc doan kho chi hien doan da ghim",
      len(win.shown) == 1 and win.shown[0].get("hard")
      and win.shown[0].get("hard_note") == "đoạn khó kiểm tra",
      str([(s["page"], s.get("hard")) for s in win.shown]))
win.toggle_hard()
pump(5)
check("bo ghim doan kho", not any(s.get("hard") for s in win.segments))

# --- phien soát nho vi tri/loc ----------------------------------------------
win.filter_var.set("Tất cả đoạn")
win.page_from_var.set("1")
win.page_to_var.set("2")
win.refresh_list(keep_key=target["seg_key"])
pump(5)
state = store.editor_state(win.book_id, "position", {}) or {}
check("phien soát luu doan/trang/loc",
      state.get("seg_key") == target["seg_key"]
      and state.get("filter") == "Tất cả đoạn"
      and state.get("page_from") == "1", str(state))

# --- hop thoai moi mo duoc (khong modal treo) --------------------------------
for name, fn in (("goi y thuat ngu", win.learned_dialog),
                 ("doan kho", win.hard_dialog),
                 ("nhay trang/chuong", win.jump_dialog),
                 ("kiem truoc xuat", win.preexport_dialog),
                 ("don dep", win.cleanup_dialog),
                 ("viet tat", win.abbreviations_dialog),
                 ("ten rieng", win.proper_names_dialog),
                 ("soát truoc + ETA", win.review_first_dialog),
                 ("nhat quan", win.consistency_dialog)):
    try:
        fn()
        pump(10)
        tops = [w for w in win.winfo_children()
                if isinstance(w, tk.Toplevel)]
        # messagebox khong phai con truc tiep; chi kiem khong loi
        for t in tops:
            t.destroy()
        pump(3)
        check(f"hop thoai {name} mo duoc", True)
    except Exception as e:  # noqa: BLE001
        check(f"hop thoai {name} mo duoc", False, repr(e))

check("0 Google trong trinh sua", calls == [], str(calls))

# --- chup anh doc mat ----------------------------------------------------------
try:
    app.deiconify()
    win.deiconify()
    win.state("normal")
    win.geometry("1520x760+0+0")
    win.lift()
    win.focus_force()
    win.update_idletasks()
    win.filter_var.set("Chỗ vàng")
    win.page_from_var.set("")
    win.page_to_var.set("")
    win.refresh_list()
    pump(40)
    print("WIN", win.winfo_width(), win.winfo_height(),
          win.winfo_reqwidth(), win.winfo_reqheight(),
          win.state(), win.winfo_viewable(), win.geometry())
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
        _fields_ = [("biSize", ctypes.c_uint32),
                    ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32),
                    ("biPlanes", ctypes.c_uint16),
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
    img = Image.frombuffer("RGBX", (w, h), buf.raw, "raw",
                           "BGRX", 0, 1).convert("RGB")
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    shot = os.path.join(os.getcwd(), "edit_window_1689_lane_a.png")
    img.save(shot)
    print("SCREENSHOT", shot)
    # Phien SSH/session-0 co the khong map cua so (1x1 withdrawn):
    # khi do kiem kich thuoc yeu cau thay vi bia anh; anh that lay o
    # cong GUI rieng tren PC.
    if w > 100 and h > 100:
        check("chup anh giao dien", os.path.getsize(shot) > 5000)
    else:
        check("kich thuoc yeu cau vua man 1536 o 125%",
              win.winfo_reqwidth() <= 1536
              and win.winfo_reqheight() <= 900,
              f"req={win.winfo_reqwidth()}x{win.winfo_reqheight()}")
except Exception as e:  # noqa: BLE001
    check("chup anh giao dien", False, repr(e))

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS"
      + (f"  FAIL: {failed}" if failed else ""))
app.destroy()
sys.exit(1 if failed else 0)
