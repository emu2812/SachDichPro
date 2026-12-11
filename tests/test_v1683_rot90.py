"""1.6.8.3: dong chu XOAY 90 tren trang scan (bia Roitt 'ESSENTIALS') - ban dich phai CO tren trang sau khi dai goc bi xoa.
PC P4 (2026-12-11): thu nhap tren khung lech 2 pt -> viet that khong vua -> dai trong (mat chu). Kiem nhieu be day dai."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import pdf_translate as P  # noqa: E402

R = []


def ok(name, cond, info=""):
    R.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" | {info}"))


img = Image.new("RGB", (400, 600), (10, 30, 60))
n_ok = 0
cases = 0
for thick in (20, 24, 28, 31, 34, 36, 40, 46):
    for rot in (90, 270):
        cases += 1
        doc = fitz.open()
        pg = doc.new_page(width=400, height=600)
        b = {"bbox": (40, 80, 40 + thick, 330), "text": "ESSENTIALS"}
        rep = {"warnings": []}
        r = P._scan_draw_rot90(pg, img, b, "ESSENTIALSơ", 1.0, 1.0, "vi", {"ocr_inpaint": False}, rep, 0, rot)
        txt = pg.get_text().replace("\n", "")
        good = (r is None) or ("ESSENTIALSơ" in txt)
        n_ok += good
        if not good:
            print(f"  day {thick} rot {rot}: xoa dai nhung khong co chu (text={txt!r})")
ok(f"dai da xoa -> ban dich xoay CO tren trang ({n_ok}/{cases})", n_ok == cases)
nf = sum(1 for _n, c in R if not c)
print(f"TONG {len(R) - nf}/{len(R)} PASS, {nf} FAIL")
sys.exit(1 if nf else 0)
