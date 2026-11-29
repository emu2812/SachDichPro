"""Chay mo hinh bo cuc (app/doclayout.py cua cay layout_hybrid) tren moi trang
test o 300 dpi (giong pdf_render_page cua pipeline), ghi vung + ve hop len PNG.
Dung chinh ham layout_regions() cua app/layout_hybrid.py (neu co) de khop 100%
voi pipeline."""
import json
import os
import sys
import time

import psutil

HERE = os.environ.get("WT_SCAN", os.path.join(os.environ.get("WINTEST_OUT", "wintest_out"), "scan"))
os.makedirs(os.path.join(HERE, "img"), exist_ok=True)
os.makedirs(os.path.join(HERE, "raw"), exist_ok=True)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))
import fitz
from PIL import Image, ImageDraw

from app import doclayout

COL = {"title": "blue", "plain text": "green", "abandon": "gray", "figure": "red",
       "figure_caption": "orange", "table": "magenta", "table_caption": "purple",
       "table_footnote": "purple", "isolate_formula": "cyan", "formula_caption": "cyan"}
t0 = time.time()
m = doclayout.get_layout_model()
print("load_s", round(time.time() - t0, 2), doclayout.get_layout_status(), flush=True)
from app.layout_hybrid import layout_regions  # noqa: E402

res = {}
for pdf in sys.argv[1:]:
    name = os.path.splitext(os.path.basename(pdf))[0]
    d = fitz.open(pdf)
    for i, pg in enumerate(d):
        pix = pg.get_pixmap(dpi=300)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        t = time.time()
        regs = layout_regions(m, im)
        dt = time.time() - t
        key = f"{name}_p{i+1}"
        res[key] = {"infer_s": round(dt, 2), "size": im.size,
                    "regions": [{"cls": r[0], "bbox": [round(v) for v in r[1]], "conf": round(r[2], 2)} for r in regs]}
        dr = ImageDraw.Draw(im)
        for c, b, cf in regs:
            dr.rectangle(b, outline=COL.get(c, "black"), width=6)
            dr.text((b[0] + 8, b[1] + 4), f"{c} {cf:.2f}", fill=COL.get(c, "black"))
        im.thumbnail((900, 1300))
        im.save(os.path.join(HERE, "img", f"regions_{key}.png"))
        print(key, json.dumps(res[key]), flush=True)
json.dump(res, open(os.path.join(HERE, "raw", "regions.json"), "w"), indent=1)
print("peak_rss_mb", round(psutil.Process().memory_info().peak_wset / 2**20) if hasattr(psutil.Process().memory_info(), "peak_wset") else None)
