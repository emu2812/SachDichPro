"""PREP-6b (1.6.8): luat CHI TO VANG Hy Lap->Latin theo ngu canh (ocr_vlm.flag_standard THAT) + imageprep.rotate
moi che do anh. 8 cho sai that cua B1 tren PC (G2 p5, G5 p1-2) phai vang; cac cau dung (Roitt, da gap) khong vang.
Chay: python tests/test_greek_ctx_flag.py ; SD_SRC=<cay cu> -> phai FAIL."""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from PIL import Image  # noqa: E402

from app import imageprep, ocr_vlm  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


def flags(sentence, target, conf=96.0):
    blocks = [{"words": [{"text": t, "conf": conf} for t in sentence.split()]}]
    out = ocr_vlm.flag_standard(blocks, "vi")
    return target in out


# (1) phai vang - chuoi that tu ket qua B1 tren PC
POS = [
    ("130.000 75 Hai chuỗi -5, 7s - B2", "B2"),
    ("200.000 400 Ba chuỗi -10s - B1", "B1"),
    ("155.000 Hai chuỗi -8, 5s - y1 c9", "y1"),
    ("cũng có thụ thể với Fc của IgE (RFce), nhưng", "(RFce),"),
    ("gồm 3 chuỗi kép œ,B và y trong đó", "y"),
    ("tăng tiết IgA như TGFB (transforming growth factor-B) và", "TGFB"),
    ("Bệnh còn có tên gọi: không có y globulin huyết", "y"),
    ("binds FceRI on mast cells", "FceRI"),
]
for s, t in POS:
    check(f"V '{t}' trong '{s[:40]}'", flags(s, t))
# (2) KHONG vang - cau dung (Roitt, da gap khi do) - conf cao
NEG = [
    ("toxin (imagine a Y to", "Y"), ("molecule as a Y shape,", "Y"),
    ("determined on recombinant FcR ectodomains", "FcR"), ("Ig-α Ig-β ITAM Y Y", "Y"),
    ("Receptor editing in B cells.", "B"), ("(paired immunoglobulin‐like receptor B), have", "B),"),
    ("its receptor; enhances B proliferation", "B"), ("subunit vaccine: hepatitis B virus", "B"),
    ("defects in the PLCG2 gene", "PLCG2"), ("Cytokine receptor CD28 B7 CYTOKINE", "B7"),
    ("transfection with the IFNG gene", "IFNG"), ("thiếu vitamin B1 gây bệnh", "B1"),
    ("ngành y tế và y học", "y"),
    ("PPARG", "PPARG"), ("IFNG", "IFNG"),  # ky hieu gen that, dung rieng (test_fixk F5-NEG; reg8 bat loi)
]
for s, t in NEG:
    check(f"K '{t}' trong '{s[:40]}'", not flags(s, t))
# (3) chi to vang: chu khong doi
b = [{"words": [{"text": "TGFB", "conf": 96.0}]}]
ocr_vlm.flag_standard(b, "vi")
check("chu KHONG bi doi (TGFB giu nguyen)", b[0]["words"][0]["text"] == "TGFB")
# (4) imageprep.rotate moi che do
for mode in ("L", "1", "P", "RGB", "RGBA", "LA", "CMYK"):
    try:
        im = Image.new(mode, (60, 40))
        r = imageprep.rotate(im, 3.0)
        ok = r.size == (60, 40)
        info = r.mode
    except Exception as e:  # noqa: BLE001
        ok, info = False, f"{type(e).__name__}: {e}"
    check(f"rotate che do {mode}", ok, info)
try:
    im = Image.new("L", (60, 40), 0)
    r = imageprep.rotate(im, 5.0)
    check("rotate L: goc lo ra to TRANG (255)", r.getpixel((0, 0)) == 255, r.getpixel((0, 0)))
except Exception as e:  # noqa: BLE001
    check("rotate L: goc lo ra to TRANG (255)", False, f"{type(e).__name__}: {e}")
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
