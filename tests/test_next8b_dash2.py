"""V168-NEXT-8b (live PC G2 p3 06/12): muc '–' DAI 2 DONG (dong 2 bat dau ben TRAI dau gach) -> Lens khong doc '–',
app XOA mat dau gach (khong vang) va gui Google nhu doan than. Can: (D1) lead_dashes bat duoc gach dong dau cua khoi
nhieu dong (danh dau 'multi'); (D2) muc 1 dong van nhu cu (khong 'multi'); (D3) doi chung: khoi 2 dong KHONG co gach ->
khong bat; (D4) duong that _overlay: chu gui Google bat dau '– '. SD_SRC=<tree10i> -> D1 FAIL."""
import os, sys
SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
from PIL import Image, ImageDraw
from app import leftover_ink as L
F = []
def ck(n, c, i=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{i}]")); c or F.append(n)
W, H = 2200, 1400
im = Image.new("L", (W, H), 255); d = ImageDraw.Draw(im)
blocks = []
def words(x, y, x2, hh=36):  # khoi chu gia: cac 'tu' den
    xx = x
    while xx < x2:
        d.rectangle((xx, y, min(x2, xx + 70), y + hh), fill=0); xx += 95
# 5 muc 1 dong (co gach) -> bh ~ 54
for k in range(5):
    y = 100 + 86 * k
    d.rectangle((352, y + 30, 377, y + 33), fill=0)
    words(412, y + 10, 1900)
    blocks.append({"text": "Muc %d mot dong." % k, "bbox": (412, y, 1900, y + 54)})
# muc 2 dong: gach o dong 1, dong 2 bat dau x=300 (ben trai gach)
y = 700
d.rectangle((352, y + 30, 377, y + 33), fill=0)
words(412, y + 10, 2000); words(300, y + 62, 900)
blocks.append({"text": "Dẫn lưu ổ áp xe, dẫn lưu màng phổi", "bbox": (300, y, 2000, y + 71)})
# doi chung: 2 dong khong gach
y = 950
words(412, y + 10, 2000); words(300, y + 62, 900)
blocks.append({"text": "Doan than hai dong khong gach", "bbox": (300, y, 2000, y + 71)})
r = L.lead_dashes(im, blocks)
ck("D1 khoi 2 dong co gach dong dau -> bat (multi)", 5 in r and len(r[5]) > 4 and r[5][4] == "multi", r.get(5))
ck("D2 muc 1 dong -> bat nhu cu, khong multi", all(k in r and len(r[k]) == 4 for k in range(5)), {k: r.get(k) for k in range(5)})
ck("D3 doi chung 2 dong khong gach -> khong bat", 6 not in r, r.get(6))
# D4: duong that trong pdf_translate - chu khoi bat dau '– '
import re
src = open(os.path.join(SRC, "app", "pdf_translate.py"), encoding="utf-8").read()
ck("D4 pdf_translate them '– ' vao chu khoi multi", "lead_dash_text" in src and re.search(r'len\(_r\) > 4', src) is not None)
print(f"TONG | FAIL {len(F)}"); sys.exit(1 if F else 0)
