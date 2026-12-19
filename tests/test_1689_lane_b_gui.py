"""1.6.8.9 lane B GUI: mau xuat + nen + chuong/trang in + ra giao dien
(dem dieu khien, bo trung menu/Nang cao, nut cot loi con du, chup 125%).
0 Google/Lens that (mang bi chan boi _isolate)."""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import os  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


import fitz  # noqa: E402
from app.gui import App, _enable_windows_dpi_awareness  # noqa: E402

_enable_windows_dpi_awareness()
ROOT = _isolate.ROOT
book = os.path.join(ROOT, "SachChuong.pdf")
doc = fitz.open()
for i in range(12):
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300),
                      f"Synthetic page {i + 1}. See Figure 1.",
                      fontsize=12)
doc.set_toc([[1, "Chuong mot", 3], [1, "Chuong hai", 8]])
try:
    doc.set_page_labels([
        {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
        {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 101}])
except Exception as e:
    print("set_page_labels:", e)
doc.save(book)
doc.close()

app = App()
app.geometry("1536x864+0+0")
app.update_idletasks()
app.update()


def count_controls(widget):
    n = 0
    kinds = {}
    stack = [widget]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        cls = w.winfo_class()
        if cls in ("TButton", "Button", "TCombobox", "TEntry", "Entry",
                   "TCheckbutton", "Checkbutton", "TRadiobutton",
                   "TMenubutton", "TSpinbox", "Listbox", "Treeview"):
            n += 1
            kinds[cls] = kinds.get(cls, 0) + 1
    return n, kinds


for name, tab in (("main", app.tab_translate),
                  ("settings", app.tab_settings),
                  ("review", app.tab_review),
                  ("reader", app.tab_reader),
                  ("quick", app.tab_quick)):
    n, kinds = count_controls(tab)
    print(f"CONTROLS {name}={n} {kinds}")

# menu Tep: muc moi co, 4 muc trung Nang cao da bo
menu = app.cget("menu")
top = app.nametowidget(menu)
labels = []
for i in range(top.index("end") + 1):
    try:
        sub = app.nametowidget(top.entrycget(i, "menu"))
    except Exception:
        continue
    for j in range(sub.index("end") + 1):
        try:
            labels.append(sub.entrycget(j, "label"))
        except Exception:
            pass
print("MENU_LABELS", labels)
for want in ("Gộp các chương PDF thành 1 sách…",
             "Tách sách PDF thành chương…",
             "Nén ảnh quét trong PDF đã dịch…",
             "Kiểm tra Hình/Bảng được nhắc trong sách…"):
    check(f"menu co {want}", want in labels)
for dup in ("Sao lưu ngay", "Khôi phục sao lưu…", "Dọn đệm an toàn…",
            "Quay lại bản trước cập nhật…"):
    check(f"menu bo trung {dup} (con o Nang cao)", dup not in labels)
for attr in ("btn_backup_now", "btn_restore_backup", "btn_cleanup_cache",
             "btn_rollback_update"):
    check(f"Nang cao van co {attr}", getattr(app, attr, None) is not None)

# nut cot loi man hinh chinh
for attr in ("btn_chapters", "btn_yellow", "range_combo", "outfmt_combo"):
    check(f"cot loi {attr}", getattr(app, attr, None) is not None)
check("mac dinh Lens+Google, offline TAT khong doi",
      app.settings.get("ocr_reader") == "lens_only"
      and not app.settings.get("offline_fallback_on_no_network"))

# mau xuat + cong tac nen
check("co o mau xuat + tom tat",
      getattr(app, "export_preset_combo", None) is not None
      and "Mẫu xuất" in app.export_preset_summary.cget("text"))
app.export_preset_combo.current(4)  # share
app._on_export_preset()
check("chon mau chia se: tom tat + nen bat + kho A5",
      "Gửi chia sẻ nhẹ" in app.export_preset_summary.cget("text")
      and app.compress_scan_var.get() is True
      and "A5" in app.word_paper_combo.get(),
      app.export_preset_summary.cget("text"))
app.export_preset_combo.current(0)
app._on_export_preset()
check("ve mau nhu hien tai", "như hiện tại" in
      app.export_preset_summary.cget("text"))
check("cong tac nen anh o Nang cao",
      getattr(app, "chk_compress_scan", None) is not None)

# chuong dung chung + trang in
n = app.add_paths([book])
app.update_idletasks()
check("them sach chuong", n == 1)
chs = app._chapter_list(book)
check("chuong gom phan dau (dung chung tach)",
      chs == [("Phan dau", 1, 2), ("Chuong mot", 3, 7),
              ("Chuong hai", 8, 12)], str(chs))
app._show_chapters(book)
app.update_idletasks()
app.update()
wins = [w for w in app.winfo_children()
        if w.winfo_class() == "Toplevel"]
check("hop thoai chuong mo", len(wins) >= 1)
texts = []
for w in wins:
    stack = [w]
    while stack:
        x = stack.pop()
        stack.extend(x.winfo_children())
        if x.winfo_class() == "Listbox":
            texts.extend(x.get(0, "end"))
print("CHAPTER_ROWS", texts)
check("dong chuong hien trang PDF + trang in",
      any("trang PDF 3–7" in t and "trang in 101–105" in t for t in texts),
      str(texts))
for w in wins:
    w.destroy()
app.update()

# chup man hinh chinh + cai dat bang PrintWindow (doc mat o 125%)
try:
    import ctypes

    from PIL import Image

    def shot(path):
        app.update_idletasks()
        app.update()
        time.sleep(0.5)
        app.update()
        w, h = app.winfo_width(), app.winfo_height()
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = user32.GetAncestor(app.winfo_id(), 2) or app.winfo_id()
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
        img.convert("RGB").save(path)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
        return img.size

    outdir = os.environ.get("SHOT_OUT") or ROOT
    os.makedirs(outdir, exist_ok=True)
    app.deiconify()
    app.lift()
    for name, tab in (("1689_main", app.tab_translate),
                      ("1689_settings", app.tab_settings)):
        app.nb.select(tab)
        p = os.path.join(outdir, name + ".png")
        print("SHOT", p, shot(p), os.path.getsize(p))
    check("chup man hinh chinh + cai dat", True)
except Exception as e:  # noqa: BLE001
    check("chup man hinh chinh + cai dat", False, repr(e))

print(f"\n{len(passed)} passed, {len(failed)} failed: {failed}")
app.destroy()
sys.exit(1 if failed else 0)
