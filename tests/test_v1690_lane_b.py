"""1.6.9.0 lane B (4) nhan hinh + (5) deskew truoc Lens + don giao dien.

Synthetic, 0 Google/Lens that (Lens gia bang monkeypatch, mang bi chan
boi _isolate), cache cach ly. Chay tren PC that o 125%: dem dieu khien
truoc/sau (so truoc = so do 1.6.8.9 ghi trong DECLUTTER_1690 + test
nay in CONTROLS de doi chieu), chup man hinh thuong + phong to.
"""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import io  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import core1690_b as C  # noqa: E402
from app import imageprep  # noqa: E402

ROOT = _isolate.ROOT


def font(px=30):
    for name in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def text_page(tilt=0.0, lines=8, size=(1100, 800)):
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    for i in range(lines):
        d.text((90, 70 + i * 82),
               f"Line {i + 1} immune cells in the bone marrow tissue",
               fill="black", font=font(30))
    if tilt:
        img = img.rotate(tilt, resample=Image.BICUBIC, fillcolor="white")
    return img


# ---------------------------------------------------------- (5) deskew
C.clear_registries()
for tilt in (-5.0, -2.5, 1.5, 3.0, 6.0):
    img = text_page(tilt)
    before = img.tobytes()
    out, rep = C.deskew_for_lens(img, settings={"ocr_deskew": True},
                                 page=7)
    print(f"DESKEW tilt={tilt:+.1f} angle={rep['angle']:+.2f} "
          f"applied={rep['applied']} gain={rep['gain']} "
          f"peak={rep['peak']} lines={rep['lines']}")
    check(f"deskew {tilt:+.1f} do dung goc + xoay",
          rep["applied"] and abs(rep["angle"] - tilt) <= 0.35, str(rep))
    check(f"deskew {tilt:+.1f} anh goc khong bi sua",
          img.tobytes() == before and out is not img)
    det2 = C.detect_skew(out)
    check(f"deskew {tilt:+.1f} sau chinh thang ~0",
          abs(det2["angle"]) <= 0.45, str(det2))
    check(f"deskew {tilt:+.1f} bao cao co trang+goc",
          "Trang 7" in rep["summary_vi"] and "°" in rep["summary_vi"],
          rep["summary_vi"])

out, rep = C.deskew_for_lens(text_page(0.0), settings={"ocr_deskew": True})
print("DESKEW straight", rep)
check("trang thang khong xoay", not rep["applied"])

sparse = Image.new("RGB", (700, 400), "white")
ImageDraw.Draw(sparse).text((80, 180), "Spleen", fill="black", font=font(34))
sparse = sparse.rotate(4.0, resample=Image.BICUBIC, fillcolor="white")
out, rep = C.deskew_for_lens(sparse, settings={"ocr_deskew": True})
print("DESKEW sparse", rep)
check("1 nhan roi rac: khong doan, giu nguyen", not rep["applied"]
      and out is sparse)

noise = Image.new("RGB", (800, 600), (128, 128, 128))
out, rep = C.deskew_for_lens(noise, settings={"ocr_deskew": True})
check("anh xam khong chu: khong xoay", not rep["applied"])

out, rep = C.deskew_for_lens(text_page(3.0),
                             settings={"ocr_deskew": False})
check("tat ocr_deskew: khong xoay", not rep["applied"])

# Anh xa khung: diem danh dau tren anh goc -> anh thang -> ve goc.
img = text_page(3.0)
out, rep = C.deskew_for_lens(img, settings={"ocr_deskew": True})
bb = [200.0, 150.0, 420.0, 185.0]
fwd = C.map_bbox(bb, img.size, rep["angle"])
back = C.map_bbox(fwd, img.size, rep["angle"], back=True)
print("BBOX", bb, [round(v, 1) for v in fwd], [round(v, 1) for v in back])
check("map_bbox di-ve trung khung goc (sai so bao khung)",
      back[0] <= bb[0] + 1 and back[1] <= bb[1] + 1
      and back[2] >= bb[2] - 1 and back[3] >= bb[3] - 1
      and abs((back[0] + back[2]) / 2 - (bb[0] + bb[2]) / 2) <= 2
      and abs((back[1] + back[3]) / 2 - (bb[1] + bb[3]) / 2) <= 2)
# Diem muc that: cham den tai (300,200) anh goc, xoay thang, muc phai
# nam trong khung anh xa cua o quanh diem do.
dot = Image.new("RGB", (900, 700), "white")
ImageDraw.Draw(dot).ellipse([292, 192, 308, 208], fill="black")
dout = imageprep.rotate(dot, 3.0)
import numpy as np  # noqa: E402
ys, xs = np.where(np.asarray(dout.convert("L")) < 80)
cx, cy = float(xs.mean()), float(ys.mean())
exp = C.map_bbox([292, 192, 308, 208], dot.size, 3.0)
print(f"DOT deskewed center=({cx:.1f},{cy:.1f}) box="
      f"{[round(v, 1) for v in exp]}")
check("map_bbox dung chieu xoay PIL that",
      exp[0] - 2 <= cx <= exp[2] + 2 and exp[1] - 2 <= cy <= exp[3] + 2)

# Lens gia: anh gui Lens da thang, khung tra ve toa do goc.
from app import ocr_lens, picture_text as PX  # noqa: E402

seen = {}


def fake_apply_lens(img, res, src, st, picture=False):
    seen["angle"] = C.detect_skew(img)["angle"]
    seen["size"] = img.size
    res = dict(res)
    res["blocks"] = [{
        "words": [{"text": "Bone", "conf": 95, "bbox": [100, 100, 180, 132]},
                  {"text": "marrow", "conf": 95,
                   "bbox": [190, 100, 300, 132]}],
        "bbox": [100, 100, 300, 132]}]
    res["lens"] = {"used": True, "flagged": 0, "layout": True}
    res["text"] = "Bone marrow"
    return res


_old_apply = ocr_lens.apply_lens
_old_env = os.environ.pop("SACHDICH_TEST_NO_LENS", None)
ocr_lens.apply_lens = fake_apply_lens
try:
    tilted = text_page(3.0)
    lines = PX.ocr_lines_checked(
        tilted, "en",
        {"ocr_reader": "lens_only", "ocr_lens": True,
         "translate_mode": "online_only", "ocr_deskew": True,
         "_page_no": 12})
finally:
    ocr_lens.apply_lens = _old_apply
    if _old_env is not None:
        os.environ["SACHDICH_TEST_NO_LENS"] = _old_env
print("FAKE LENS seen", seen, "lines", lines)
check("Lens nhan anh da thang (~0 do)",
      abs(seen.get("angle", 99)) <= 0.45, str(seen))
check("dong Lens co deskew_angle + khung ve toa do goc",
      bool(lines) and abs(lines[0].get("deskew_angle", 0) - 3.0) <= 0.35
      and lines[0]["bbox"][0] != 100.0, str(lines[:1]))
check("so ghi deskew co trang 12",
      any(r.get("page") == 12 and r.get("applied")
          for r in C.deskew_reports()), str(C.deskew_reports()))

# ---------------------------------------------------- (4) nhan hinh
rep = C.figure_label_report(
    [{"text": "Bone marrow", "bbox": [10, 10, 200, 40]},
     {"text": "Thymus gland", "bbox": [10, 60, 210, 90]},
     {"text": "Spleen tissue", "bbox": [10, 110, 220, 140]}],
    [{"status": "translated", "translation": "Tủy xương"},
     {"status": "kept_yellow"},
     {"status": "translated_yellow", "translation": "Mô lách"}],
    page=5, image_size=(800, 600), image_key="test1690")
print("FIGURE", rep["summary_vi"], rep["missing"])
check("bao cao nhan 2/3, thieu 1 kem trang/khung/diem bam",
      rep["total"] == 3 and rep["translated"] == 2
      and rep["missing_count"] == 1 and not rep["complete"]
      and rep["missing"][0]["page"] == 5
      and rep["missing"][0]["click"]["center"] == [110.0, 75.0])
cmp_ = C.compare_label_sets(["A cell", "B cell", "B cell"],
                            ["A cell", "B cell"])
check("doi chieu tap nhan dem trung lap",
      cmp_["missing_texts"] == ["B cell"] and cmp_["translated"] == 2)

# redraw that (may doc, dich gia): 1 nhan dich trung goc -> thieu vang.
fig = Image.new("RGB", (900, 520), "white")
d = ImageDraw.Draw(fig)
d.rectangle([60, 50, 840, 470], outline="black", width=3)
for i, t in enumerate(("Bone marrow", "Thymus gland", "Spleen tissue")):
    d.text((120, 110 + i * 120), t, fill="black", font=font(38))
buf = io.BytesIO()
fig.save(buf, "PNG")
trans = {"Bone marrow": "Tủy xương", "Thymus gland": "Tuyến ức",
         "Spleen tissue": "Spleen tissue"}
calls = []


def fake_tr(t):
    calls.append(t)
    return trans.get(t, "Bản dịch " + t)


C.clear_registries()
new, info = PX.redraw(
    buf.getvalue(), fake_tr, dst="vi", src="en",
    settings={"ocr_reader": "machine", "ocr_lens": False,
              "_page_no": 9})
print("REDRAW", type(info), info if isinstance(info, str) else
      {k: info.get(k) for k in ("lines", "yellow", "same", "kept_lines")})
check("redraw thanh cong", new is not None, str(info))
if isinstance(info, dict):
    frep = info.get("figure_labels") or {}
    print("REDRAW FIGURE", frep.get("summary_vi"), frep.get("missing"))
    check("redraw bao cao nhan: thieu dung nhan trung goc",
          frep.get("total", 0) >= 3
          and any("Spleen" in m["text"] for m in frep.get("missing", []))
          and frep.get("page") == 9, str(frep))
    check("nhan thieu da to vang trong anh (yellow>0)",
          info.get("yellow", 0) >= 1, str(info.get("yellow")))
    check("so ghi nhan thieu dung duoc cho giao dien",
          any("Spleen" in m["text"] and m["page"] == 9
              for m in C.missing_figure_labels()))

# ------------------------------------------------------- giao dien
import fitz  # noqa: E402
from app.gui import App, _enable_windows_dpi_awareness  # noqa: E402

_enable_windows_dpi_awareness()
app = App()
app.geometry("1280x760+0+0")
app.update_idletasks()
app.update()
print("UI_SCALE", app._ui_scale(), "WIN", app.winfo_width(),
      app.winfo_height())


def count_controls(widget):
    n, kinds, texts = 0, {}, []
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
            try:
                texts.append(str(w.cget("text")))
            except Exception:
                pass
    return n, kinds, texts


counts = {}
for name, tab in (("main", app.tab_translate),
                  ("settings", app.tab_settings),
                  ("review", app.tab_review),
                  ("reader", app.tab_reader),
                  ("quick", app.tab_quick)):
    n, kinds, _t = count_controls(tab)
    counts[name] = n
    print(f"CONTROLS {name}={n} {kinds}")

menu = app.nametowidget(app.cget("menu"))
labels = []
for i in range(menu.index("end") + 1):
    try:
        sub = app.nametowidget(menu.entrycget(i, "menu"))
    except Exception:
        continue
    for j in range(sub.index("end") + 1):
        try:
            labels.append(sub.entrycget(j, "label"))
        except Exception:
            pass
print("MENU_LABELS", labels)
check("menu bo 2 muc trung nut man chinh",
      "Kiểm tra nhanh trước khi dịch" not in labels
      and "Dịch tiếp hôm nay" not in labels)
check("nut man chinh van con (khong mat tinh nang)",
      getattr(app, "btn_preflight", None) is not None
      and getattr(app, "btn_today", None) is not None)
check("menu co Nhan hinh con thieu", "Nhãn hình còn thiếu…" in labels)
check("Nang cao co cong tac chinh thang mac dinh bat",
      getattr(app, "chk_deskew", None) is not None
      and app.deskew_var.get() is True)
for attr in ("btn_start", "btn_pause", "btn_resume", "btn_stop",
             "btn_export_now", "btn_chapters", "btn_yellow",
             "range_combo", "outfmt_combo", "btn_save_settings",
             "google_mode_adv_combo", "chk_offline_fallback"):
    check(f"cot loi con {attr}", getattr(app, attr, None) is not None)
check("mac dinh Lens+Google, offline TAT",
      app.settings.get("ocr_reader") == "lens_only"
      and not app.settings.get("offline_fallback_on_no_network"))
print("DECLUTTER", C.DECLUTTER_1690)

# Hop thoai nhan thieu mo duoc, co dong thieu trang 9.
win = app._figure_labels_dialog()
app.update_idletasks()
app.update()
texts = []
stack = [win]
while stack:
    w = stack.pop()
    stack.extend(w.winfo_children())
    if w.winfo_class() == "Listbox":
        texts.extend(w.get(0, "end"))
print("FIGDIALOG", texts)
check("hop thoai nhan thieu liet ke trang 9",
      any("Spleen" in t and "trang 9" in t for t in texts), str(texts))
win.destroy()
app.update()

# Trinh sua: bo nut Loc, nhom Danh sach co nhan thieu.
src = os.path.join(ROOT, "book1690.pdf")
doc = fitz.open()
for i in range(3):
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300),
                      f"Synthetic page {i + 1}. Bone marrow cells.",
                      fontsize=12)
doc.save(src)
doc.close()
from app.edit_window import EditWindow  # noqa: E402

ewin = EditWindow(app, src, prev_out=None, initial_filter="yellow")
ewin.geometry("1280x760+0+0")
for _ in range(30):
    app.update()
    time.sleep(0.05)
en, ekinds, etexts = count_controls(ewin)
print(f"CONTROLS editor={en} {ekinds}")
print("EDITOR_TEXTS", [t for t in etexts if t])
check("trinh sua bo nut Loc", "Lọc" not in etexts)
groups = dict(ewin._tool_groups)
check("nhom Danh sach co Nhan hinh con thieu",
      any("Nhãn hình" in lbl for lbl, _c in groups.get("Danh sách ▾", ())))
for attr in ("btn_save", "btn_export", "btn_hard", "filter_combo"):
    check(f"trinh sua cot loi {attr}",
          getattr(ewin, attr, None) is not None)
fwin = ewin.figure_labels_dialog()
app.update_idletasks()
app.update()
check("trinh sua mo danh sach nhan thieu", fwin is not None)
fwin.destroy()


def shot(win_, path):
    import ctypes

    win_.update_idletasks()
    win_.update()
    time.sleep(0.5)
    win_.update()
    w, h = win_.winfo_width(), win_.winfo_height()
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hwnd = user32.GetAncestor(win_.winfo_id(), 2) or win_.winfo_id()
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
    buf2 = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bmp, 0, h, buf2, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBX", (w, h), buf2.raw, "raw", "BGRX", 0, 1)
    img.convert("RGB").save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return img.size


def clipped(win_, attrs):
    bad = []
    win_.update_idletasks()
    win_.update()
    for attr in attrs:
        w = getattr(win_, attr, None)
        if w is None or not w.winfo_ismapped():
            continue
        if w.winfo_width() < w.winfo_reqwidth() - 2:
            bad.append((attr, w.winfo_width(), w.winfo_reqwidth()))
        if w.winfo_rootx() + w.winfo_width() > \
                win_.winfo_rootx() + win_.winfo_width() + 2:
            bad.append((attr, "right", w.winfo_rootx() + w.winfo_width(),
                        win_.winfo_rootx() + win_.winfo_width()))
    return bad


outdir = os.environ.get("SHOT_OUT") or ROOT
os.makedirs(outdir, exist_ok=True)
try:
    app.deiconify()
    app.lift()
    for name, tab in (("1690_main", app.tab_translate),
                      ("1690_settings", app.tab_settings)):
        app.nb.select(tab)
        p = os.path.join(outdir, name + ".png")
        print("SHOT", p, shot(app, p), os.path.getsize(p))
    app.nb.select(app.tab_translate)
    bad = clipped(app, ("btn_start", "btn_pause", "btn_resume",
                        "btn_stop", "btn_export_now", "btn_today",
                        "btn_preflight"))
    print("CLIPPED main normal", bad)
    check("nut cot loi khong cat o cua so thuong", not bad, str(bad))
    app.state("zoomed")
    app.update_idletasks()
    app.update()
    print("MAXIMIZED", app.winfo_width(), app.winfo_height())
    p = os.path.join(outdir, "1690_main_max.png")
    print("SHOT", p, shot(app, p), os.path.getsize(p))
    bad = clipped(app, ("btn_start", "btn_pause", "btn_resume",
                        "btn_stop", "btn_export_now", "btn_today"))
    print("CLIPPED main max", bad)
    check("nut cot loi khong cat khi phong to", not bad, str(bad))
    app.state("normal")
    ewin.deiconify()
    ewin.lift()
    p = os.path.join(outdir, "1690_editor.png")
    print("SHOT", p, shot(ewin, p), os.path.getsize(p))
    bad = clipped(ewin, ("btn_save", "btn_export", "btn_hard"))
    print("CLIPPED editor", bad)
    check("nut trinh sua khong cat", not bad, str(bad))
    ewin.state("zoomed")
    ewin.update_idletasks()
    ewin.update()
    p = os.path.join(outdir, "1690_editor_max.png")
    print("SHOT", p, shot(ewin, p), os.path.getsize(p))
    check("chup 5 anh giao dien", True)
except Exception as e:  # noqa: BLE001
    check("chup 5 anh giao dien", False, repr(e))

print(f"\n{len(passed)} passed, {len(failed)} failed: {failed}")
try:
    ewin.destroy()
except Exception:
    pass
app.destroy()
sys.exit(1 if failed else 0)
