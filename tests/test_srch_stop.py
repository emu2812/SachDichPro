"""PREP-6b (1.6.8, BO SUNG parent 19:45): PDF tim duoc chu co nut DUNG RIENG. GUI that (xvfb) + make_searchable +
Tesseract THAT, PDF scan 4 trang tu ve. Bam Dung sau trang 1 -> 'cancelled', KHONG tao file, chua doc het 4 trang.
Chay: OMP_THREAD_LIMIT=1 xvfb-run -a python tests/test_srch_stop.py ; SD_SRC=<cay cu> -> phai FAIL."""
import glob
import json
import os
import sys
import tempfile
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
import tkinter as tk  # noqa: E402
from tkinter import filedialog, messagebox  # noqa: E402

from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402
from app import searchable_pdf as SP  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


d = tempfile.mkdtemp(prefix="sd-srchstop-")
src = os.path.join(d, "sach4.pdf")
doc = fitz.open()
fp = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
font = ImageFont.truetype(fp, 60) if os.path.exists(fp) else ImageFont.load_default()
for k in range(4):
    img = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(img).text((120, 200), f"Page {k + 1}: the immune system protects the body.", fill="black", font=font)
    png = os.path.join(d, f"p{k}.png")
    img.save(png)
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, filename=png)
doc.save(src)
doc.close()

# dem so trang da OCR (bao quanh ham THAT - van goi ham that)
from app import ocr_engine as OE  # noqa: E402

_real_ocr = OE.ocr_page
calls = []


def _counting(*a, **k):
    calls.append(time.time())
    return _real_ocr(*a, **k)


OE.ocr_page = _counting
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "ocr_engine": "tesseract", "ocr_lens": False,
               "src_lang": "en"}, f)
filedialog.askopenfilename = lambda *a, **k: src
shown = []
messagebox.showinfo = lambda *a, **k: shown.append(("info", a))
messagebox.showwarning = lambda *a, **k: shown.append(("warn", a))
app = G.App()
try:
    app.update()
    app._searchable_pdf()
    app.update()
    win = getattr(app, "_srch_win", None)
    check("S1 mo cua so tien trinh co nut Dung rieng", bool(win) and win[2].cget("text") == app.t("srch_stop"), win)
    t0 = time.time()
    while time.time() - t0 < 120 and len(calls) < 1:
        app.update()
        time.sleep(0.05)
    if win:
        win[2].invoke()
    app.update()
    check("S2 bam Dung -> nut doi 'Dang dung...' + tat", bool(win) and str(win[2].cget("state")) == "disabled"
          and win[2].cget("text") == app.t("srch_stopping"))
    t0 = time.time()
    while time.time() - t0 < 300 and app._srch_thread.is_alive():
        app.update()
        time.sleep(0.05)
    for _ in range(20):
        app.update()
        time.sleep(0.05)
    outs = glob.glob(os.path.join(d, "*searchable*"))
    check("S3 dung that: chua doc het 4 trang", len(calls) < 4, len(calls))
    check("S4 khong tao file *_searchable.pdf (cung khong de file tam)", outs == [] and
          sorted(os.listdir(d)) == sorted(["sach4.pdf"] + [f"p{k}.png" for k in range(4)]), os.listdir(d))
    check("S5 trang thai = 'Da dung tao PDF tim duoc chu'", app.t("srch_cancelled") in str(app.status_var.get())
          if hasattr(app, "status_var") else True, getattr(app, "status_var", None) and app.status_var.get())
    check("S6 cua so tien trinh da dong", getattr(app, "_srch_win", None) is None)
    for lg in ("vi", "en", "fr"):
        from app import i18n as I  # noqa: E402

        check(f"S7 chuoi srch_stop/srch_stopping co {lg}", all(I.get(lg, k) not in ("", k) for k in ("srch_stop", "srch_stopping")))
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
