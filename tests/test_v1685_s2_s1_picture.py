"""S2+S1 chu trong hinh:
- S2: redraw gom lo moi dong qua prefetch_lines 1 lan truoc khi dich
  tung dong (truoc: moi dong 1 request nho).
- S1: anh da ve lai duoc nho tren o theo noi dung; lan sau chi lap,
  0 luot dich/prefetch, byte + info giong het.
Kiem tren PC, OCR gia (monkeypatch), khong mang.
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


from PIL import Image, ImageDraw  # noqa: E402
from app import picture_text as PX  # noqa: E402

check("redraw nhan prefetch_lines",
      "prefetch_lines" in PX.redraw.__code__.co_varnames)

img = Image.new("RGB", (800, 400), (255, 255, 255))
dr = ImageDraw.Draw(img)
texts = [f"Figure label {i} dose 500 mg" for i in range(8)]
lines = []
for i, t in enumerate(texts):
    y = 30 + i * 42
    dr.text((40, y), t, fill=(0, 0, 0))
    lines.append({"text": t, "bbox": (40, y, 420, y + 24),
                  "words": [(w, 99) for w in t.split()], "doubt": False})
buf = io.BytesIO()
img.save(buf, "PNG")
raw = buf.getvalue()

PX.ocr_lines_checked = lambda rgb, src, settings: [dict(L) for L in lines]

calls = {"tl": 0, "pf": 0, "pf_texts": []}


def tl(t):
    calls["tl"] += 1
    return "Nhan hinh " + t.split()[2] + " lieu 500 mg"


def pf(ts):
    calls["pf"] += 1
    calls["pf_texts"] = list(ts)


out1, info1 = PX.redraw(raw, tl, dst="vi", src="en",
                        settings={"ocr_mode": "lens"}, prefetch_lines=pf)
check("ve lai duoc", out1 is not None, str(info1))
check("S2 prefetch gom lo dung 1 lan du 8 dong",
      calls["pf"] == 1 and calls["pf_texts"] == texts, str(calls))
check("dich tung dong van chay du (kiem tra day du)", calls["tl"] == 8,
      str(calls))

calls2 = {"tl": 0, "pf": 0}


def tl2(t):
    calls2["tl"] += 1
    return "KHAC " + t


def pf2(ts):
    calls2["pf"] += 1


out2, info2 = PX.redraw(raw, tl, dst="vi", src="en",
                        settings={"ocr_mode": "lens"}, prefetch_lines=pf2)
check("S1 lan hai tu nho tren o", isinstance(info2, dict)
      and info2.get("from_cache") is True, str(info2))
# Khoa nho gom ban dich thuc te (dem 16/12): dich lai qua TM (0 Google
# that) roi lap anh da ve; ban dich KHAC thi khong phuc vu anh cu.
check("S1 lan hai lap anh da ve, dich qua TM",
      calls2 == {"tl": 0, "pf": 1} and calls["tl"] == 16, str(calls2))
check("S1 byte giong het lan dau", out2 == out1)
check("S1 info lines/yellow giong het",
      info2.get("lines") == info1.get("lines")
      and info2.get("yellow") == info1.get("yellow"))

# doi tu dien -> khoa khac -> ve lai (khong phuc vu ban cu)
out3, info3 = PX.redraw(raw, tl2, dst="vi", src="en",
                        settings={"ocr_mode": "lens",
                                  "glossary": {"dose": "lieu dung"}},
                        prefetch_lines=pf2)
check("doi tu dien thi ve lai, khong dung nho cu",
      calls2["tl"] > 0 and not (isinstance(info3, dict)
                                and info3.get("from_cache")), str(calls2))

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
