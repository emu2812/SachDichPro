"""1.6.8: "PDF tìm được chữ" (app/searchable_pdf.py, noi vao menu Tep). Goi HAM THAT
make_searchable + ocr_page THAT (Tesseract that: TESS_CMD), PDF scan tu ve.
Chay: OMP_THREAD_LIMIT=1 TESS_CMD=... xvfb-run -a python tests/test_searchable_pdf.py"""
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import searchable_pdf as SP  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


TESS = os.environ.get("TESS_CMD") or C.find_tesseract(C.load_settings())
d = tempfile.mkdtemp(prefix="sd-srch-")


def _font(sz):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, sz)
    return ImageFont.load_default()


def scan_page_png(lines, path):
    img = Image.new("RGB", (2480, 3508), "white")
    dr = ImageDraw.Draw(img)
    y = 300
    for ln in lines:
        dr.text((250, y), ln, fill="black", font=_font(60))
        y += 110
    img.save(path)


src = os.path.join(d, "sach.pdf")
doc = fitz.open()
for k, lines in enumerate([["The immune system protects the body", "against bacteria and viruses."],
                           ["Antibodies bind to antigen", "on the surface of cells."]]):
    png = os.path.join(d, f"p{k}.png")
    scan_page_png(lines, png)
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, filename=png)
pg = doc.new_page(width=595, height=842)  # trang 3 co san lop chu
pg.insert_text((72, 100), "Digital page with text", fontsize=12)
doc.save(src)
doc.close()
sha0 = hashlib.sha256(open(src, "rb").read()).hexdigest()

st = dict(C.DEFAULT_SETTINGS, ocr_engine="tesseract", ocr_lens=False)
rep = SP.make_searchable(src, settings=st, tesseract_cmd=TESS, src_lang="en")
dst = rep.get("dst")
check("S1 tao file <ten>_searchable.pdf canh goc", dst and os.path.basename(dst) == "sach_searchable.pdf" and os.path.exists(dst), rep)
check("S2 file goc KHONG doi (sha256)", hashlib.sha256(open(src, "rb").read()).hexdigest() == sha0)
check("S3 anh trang giong het tung pixel", rep.get("pixel_identical") is True)
txt = ""
if dst:
    with fitz.open(dst) as o:
        txt = " ".join(o[i].get_text("text") for i in range(len(o)))
        hits = o[0].search_for("immune")
check("S4 tim duoc chu tren trang scan ('immune', 'Antibodies')", "immune" in txt and "Antibodies" in txt, txt[:200])
check("S5 tim kiem to dung cho (hop 'immune' nam trong vung dong 1)", bool(hits) and hits[0].y0 < 842 * 0.2, hits)
check("S6 trang co san lop chu -> bo qua + bao", rep.get("pages_skipped_text") == [3] and any("lớp chữ sẵn" in w for w in rep["warnings"]),
      rep.get("warnings"))
check("S7 2 trang scan da xong, 0 that bai", rep.get("pages_done") == [1, 2] and not rep.get("pages_failed"), rep)
check("S8 lop chu an (khong hien len anh): render_mode 3 -> pixel giong (S3)", rep.get("pixel_identical") is True)
rep2 = SP.make_searchable(src, settings=st, tesseract_cmd=TESS, src_lang="en", pages=[1])
check("S9 chay lan 2 -> KHONG ghi de, ten ' (2)'", rep2.get("dst", "").endswith("sach_searchable (2).pdf"), rep2.get("dst"))
rep3 = SP.make_searchable(src, settings=st, tesseract_cmd=TESS, src_lang="en", cancel=lambda: True)
check("S10 Dung -> 'cancelled', khong de file tam/khong giao file",
      rep3.get("status") == "cancelled" and rep3.get("dst") is None
      and not [f for f in os.listdir(d) if f.endswith(".tmp")], os.listdir(d))
rep4 = SP.make_searchable(src, settings=st, tesseract_cmd=TESS, src_lang="en", pages=[1],
                          ocr_fn=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
check("S11 OCR loi 1 trang -> bao ro (khong hong ca file)", rep4.get("pages_failed") == [1] and rep4.get("dst"), rep4)

# Lens: settings that dua vao ocr_page (cong lens_allowed) - test KHONG gui mang (_isolate dat
# SACHDICH_TEST_NO_LENS=1); kiem duong page_key duoc dung (cache theo trang).
import inspect  # noqa: E402

check("S12 OCR moi trang boc page_key (Lens gui 1 lan/trang)", "_lens_key((src, pno))" in inspect.getsource(SP.make_searchable))

# --- GUI: menu Tep > PDF tim duoc chu
import tkinter as tk  # noqa: E402
from tkinter import filedialog as _fd  # noqa: E402
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

_mb.showinfo = lambda *a, **k: None
_mb.showwarning = lambda *a, **k: None
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
try:
    app = G.App()
except tk.TclError as e:
    app = None
    check("G0 can man hinh", False, e)
if app is not None:
    try:
        app.update()
        menu = app.nametowidget(app.cget("menu"))
        fm = None
        for i in range(menu.index("end") + 1):
            try:
                sub = app.nametowidget(menu.entrycget(i, "menu"))
            except Exception:  # noqa: BLE001
                continue
            labels = [sub.entrycget(j, "label") for j in range(sub.index("end") + 1) if sub.type(j) == "command"]
            if app.t("menu_searchable_pdf") in labels:
                fm = sub
        check("G1 menu Tep co 'PDF tìm được chữ'", fm is not None)
        _fd.askopenfilename = lambda **k: src
        app.tesseract_cmd = TESS
        app.settings.update(ocr_engine="tesseract", ocr_lens=False)
        res = app._searchable_pdf(wait=True)
        check("G2 chay tu GUI -> co file moi + thong bao", res and res.get("dst") and os.path.exists(res["dst"]), res)
        for lg in ("vi", "en", "fr"):
            from app import i18n as I

            ks = ("menu_searchable_pdf", "srch_running", "srch_done", "srch_fail", "srch_cancelled")
            check(f"G3 chuoi {lg} du", all(I.STRINGS[lg].get(k) for k in ks), [k for k in ks if not I.STRINGS[lg].get(k)])
    finally:
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
