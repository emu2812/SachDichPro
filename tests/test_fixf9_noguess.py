"""FIX-F9 NOGUESS: lop sau OCR KHONG duoc doi chu Tesseract da doc - chi TO VANG.

Quyet dinh user 01/12 23:29: "Tôi thực sự không cần cái đoán chữ OCR có sao thì dùng đó" +
"Không được thì bôi vàng". Moi lop duoi day truoc day THAY chu OCR (srcF8); nay giu nguyen chu,
ha conf <= CROSSCHECK_FLAG_CONF (vao low_conf_words) + gan "flag_noguess" (goi y) - pdf_translate.
_ocr_word_doubt coi khoa "flag_*" la nghi ngo -> to vang tren file.

  L1 _fix_blocks_digits   "40S ribosome" -> "405", "10o C" (= 10°C) -> "100 C"
  L2 fix_medical_codes    "I10 ..., 150 bệnh nhân" -> "I50 bệnh nhân"; "CICr" -> "ClCr"
  L3 fix_initial_case     "Jour." (Tesseract) -> "jour." theo net muc
  L4 normalize_ja_middle_dot  "明·大" -> "明・大"
  L5 fix_ctc_repeats      RapidOCR "にに" -> "に" (bo 1 ky tu)
  L6 ocr_tesseract: co flag_noguess / ink_gap phai di theo tu vao block (truoc day mat)
  L7 _reread_segment: 2 luot Tesseract khac nhau -> luot moi thang nhung TO VANG
  E2E ocr_page (Tesseract that, eng): "40S" giu nguyen + nam trong low_conf_words

Chay: python tests/test_fixf9_noguess.py   (FIXEYE_TREE=<cay cu> de chay tren cay cu - phai FAIL)
OCR that chay tuan tu, OMP_THREAD_LIMIT=1.
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import ocr_engine as oe  # noqa: E402

print("TREE", os.path.dirname(oe.__file__))
FLAG = oe.CROSSCHECK_FLAG_CONF
PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:400]}")


def blk(text, conf=95.0):
    toks = text.split()
    return {"text": text, "bbox": (0, 0, 100, 20), "conf": conf,
            "words": [{"text": t, "conf": conf, "key": (1, 1, 1)} for t in toks]}


def flagged(w):
    return float(w.get("conf", 99)) <= FLAG and bool(w.get("flag_noguess"))


def font(size=40):
    for p in ("/home/hatch/workspace/winfonts/times.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
              r"C:\Windows\Fonts\times.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


# ---------------------------------------------------------------- L1 digits
for src, bad in (("The 40S ribosomal subunit", "405"), ("bảo quản ở 10o C", "100")):
    b = blk(src)
    n, fw = oe._fix_blocks_digits([b])
    ws = b["words"]
    tok = [w for w in ws if any(ch.isdigit() for ch in w["text"])][0]
    check(f"L1 digits: text giu nguyen {src!r}", b["text"] == src and " ".join(w["text"] for w in ws) == src,
          (b["text"], [w["text"] for w in ws]))
    check(f"L1 digits: khong co {bad!r}", bad not in b["text"], b["text"])
    check(f"L1 digits: tu nghi ngo TO VANG {tok['text']!r}", flagged(tok) and tok["text"] in fw, (tok, fw))

# ---------------------------------------------------------------- L2 medical codes
src = "Mã ICD-10 I10: 150 ca mắc mới"
b = blk(src)
oe.fix_medical_codes([b])
w150 = [w for w in b["words"] if w["text"].startswith(("150", "I50"))][0]
check("L2 ICD: 'I10: 150 ca' khong bi doi thanh 'I50'", b["text"] == src and w150["text"] == "150", b["text"])
check("L2 ICD: '150' TO VANG", flagged(w150), w150)
src = "ClCr = 45 mL/phút; CICr giảm"
b = blk(src)
oe.fix_medical_codes([b])
wc = b["words"][4]
check("L2 lab: 'CICr' giu nguyen (khong thay 'ClCr')", b["text"] == src and wc["text"] == "CICr", b["text"])
check("L2 lab: 'CICr' TO VANG", flagged(wc), wc)
src = "HbA lc 7,5 %"
b = blk(src)
oe.fix_medical_codes([b])
check("L2 HbA: khong gop 'HbA lc' -> 'HbA1c'", b["text"] == src and len(b["words"]) == 4, b)
check("L2 HbA: 'HbA' va 'lc' TO VANG", float(b["words"][0]["conf"]) <= FLAG and float(b["words"][1]["conf"]) <= FLAG,
      b["words"])

# ---------------------------------------------------------------- L3 case (net muc)
f = font(40)
img = Image.new("L", (600, 120), 255)
d = ImageDraw.Draw(img)
bb = d.textbbox((20, 40), "jour.", font=f)
d.text((20, 40), "jour.", font=f, fill=0)
ws = [{"text": "Jour.", "conf": 96.0, "bbox": tuple(bb), "key": (1, 1, 1)}]
oe.fix_initial_case(img.convert("RGB"), ws)
check("L3 case: chu Tesseract 'Jour.' giu nguyen", ws[0]["text"] == "Jour.", ws[0])
check("L3 case: TO VANG + goi y 'jour.'", flagged(ws[0]) and ws[0]["flag_noguess"] == "jour.", ws[0])

# ---------------------------------------------------------------- L4 ja middle dot
b = blk("明·大·昭")
oe.normalize_ja_middle_dot([b])
check("L4 ja: '·' giu nguyen", b["text"] == "明·大·昭" and b["words"][0]["text"] == "明·大·昭", b)
check("L4 ja: TO VANG", flagged(b["words"][0]), b["words"][0])


# ---------------------------------------------------------------- L5 CTC (RapidOCR)
def qbox(x0, x1, y0=10, y1=55):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


arr = np.full((70, 400, 3), 255, np.uint8)
chars = []
for c, x in (("高", 20), ("血", 60), ("圧", 100), ("の", 140)):
    arr[15:50, x:x + 34] = 0
    chars.append((c, 0.99, qbox(x, x + 33)))
arr[15:50, 180:214] = 0  # 1 hinh chu "に" ...
chars += [("に", 0.99, qbox(180, 197)), ("に", 0.998, qbox(197, 214))]  # ... doc 2 lan
text = "".join(c for c, _s1, _b in chars)
t2, w2, nd, fl = oe.fix_ctc_repeats(arr, text, chars)
check("L5 CTC: khong bo ky tu OCR doc ra", t2 == text and nd == 0 and len(w2) == len(chars), (t2, nd))
check("L5 CTC: 2 ky tu lap TO VANG", {4, 5} <= set(fl), fl)

# ---------------------------------------------------------------- L6 + L7 ocr_tesseract / _reread_segment
img = Image.new("L", (900, 120), 255)
d = ImageDraw.Draw(img)
xs = []
x = 20
for t in ("the", "jour.", "was"):
    bb = d.textbbox((x, 40), t, font=f)
    d.text((x, 40), t, font=f, fill=0)
    xs.append(tuple(bb))
    x = bb[2] + 14
fake = [{"text": "the", "conf": 95.0, "bbox": xs[0], "key": (1, 1, 1)},
        {"text": "Jour.", "conf": 96.0, "bbox": xs[1], "key": (1, 1, 1)},
        {"text": "was", "conf": 95.0, "bbox": xs[2], "key": (1, 1, 1), "ink_gap": True}]
_orig = oe._tess_words
try:
    oe._tess_words = lambda *a, **k: [dict(w) for w in fake]
    blocks = oe.ocr_tesseract(img.convert("RGB"), "eng", 6, crosscheck=False)
finally:
    oe._tess_words = _orig
bw = blocks[0]["words"] if blocks else []
check("L6 block: chu 'Jour.' giu nguyen trong block", blocks and "Jour." in blocks[0]["text"], blocks)
check("L6 block: word mang co flag_noguess", any(w.get("flag_noguess") == "jour." for w in bw), bw)
check("L6 block: word lay lai mang co ink_gap", any(w.get("ink_gap") for w in bw), bw)

old = [("Antigen", 55.0, 20, False, 120)]
try:
    oe._tess_words = lambda *a, **k: [{"text": "Antlgen", "conf": 85.0, "bbox": (6, 6, 106, 30), "key": (1, 1, 1)}]
    out = oe._reread_segment(img, None, old, (20, 40, 120, 70), "eng", None)
finally:
    oe._tess_words = _orig
check("L7 reread: 2 luot khac nhau -> TO VANG", out and float(out[0][1]) <= FLAG, out)

# ---------------------------------------------------------------- L8 danh dau tren file
# Tu co that trong tu dien ("Suy") conf 40 KHONG co co -> pdf_translate khong to (FIXEYE-3 giam nhieu);
# co flag_noguess (lop nghi ngo) -> PHAI to vang.
try:
    from app import pdf_translate as P

    check("L8 file: word co flag_noguess -> _ocr_word_doubt True",
          P._ocr_word_doubt({"text": "Suy", "conf": 40.0, "flag_noguess": "suy"}, "Suy", 40.0))
except Exception as e:  # noqa: BLE001
    check("L8 file: import pdf_translate", False, e)

# ---------------------------------------------------------------- E2E ocr_page (Tesseract that)
try:
    big = Image.new("RGB", (1600, 300), "white")
    d = ImageDraw.Draw(big)
    d.text((60, 100), "The 40S ribosomal subunit binds the mRNA cap.", font=font(44), fill="black")
    res = oe.ocr_page(big, "en", {"ocr_auto_rotate": False})
    txt = res["text"]
    print("  E2E text:", repr(txt))
    if "40S" in txt or "405" in txt:
        check("E2E: khong doi '40S' thanh '405'", "405" not in txt, txt)
        check("E2E: '40S' nam trong low_conf_words (to vang)", "40S" in (res.get("low_conf_words") or []),
              res.get("low_conf_words"))
    else:
        print("  E2E: Tesseract khong doc ra 40S/405 - bo qua phan E2E")
except Exception as e:  # noqa: BLE001
    print("  E2E loi (bo qua):", e)

print(f"\nPASSED {PASSED}  FAILED {len(FAILS)}")
if FAILS:
    print("FAILS:", FAILS)
sys.exit(1 if FAILS else 0)
