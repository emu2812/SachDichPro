"""Test end-to-end: PDF that -> dich giu nguyen bo cuc bang DICH VU THAT.
Chay:  python tests/test_e2e.py   (can mang; cham vi dich vu mien phi co delay)

Trang 1: PDF co lop chu (tieng Anh y khoa).
Trang 2: PDF scan (chi co anh, khong co lop chu) - phai qua OCR.
Dung Google (N4: MyMemory bo han); Google bi 429 o may test -> dich offline.
Can Tesseract binary de OCR trang 2 - neu khong co thi trang 2 phai
duoc GIU NGUYEN + canh bao (khong duoc hong ca cuon sach).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Console Windows mac dinh dung cp1252: in chu tieng Viet co dau (vd 'ơ')
# se gay UnicodeEncodeError va lam ca test chet (CI run #23: gate fail
# chi vi print, trong khi dich + xuat van dung). Ep stdout/stderr sang
# UTF-8, ky tu la thay bang '?' thay vi crash.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import fitz
from PIL import Image, ImageDraw

tmp = tempfile.mkdtemp()
SRC = os.path.join(tmp, "e2e.pdf")
OUT = os.path.join(tmp, "e2e-vi-layout.pdf")

doc = fitz.open()
p1 = doc.new_page(width=595, height=842)
p1.insert_text((40, 60), "Cardiology Basics", fontsize=18, fontname="hebo")
p1.insert_text((40, 110), "The heart pumps blood through the body.", fontsize=11, fontname="helv")
p1.insert_text((40, 140), "Heart failure is a common condition.", fontsize=11, fontname="helv")
p1.insert_text(
    (40, 170), "The patient takes amoxicillin 500 mg twice daily.", fontsize=11, fontname="helv"
)
# Dung font that co vua (28px ~ co chu sach scan that) thay vi font
# bitmap mac dinh cua PIL (chu ~6pt, OCR khong doc noi).
from PIL import ImageFont

_DEJAVU = _isolate.find_test_font("sans")
_FONT = ImageFont.truetype(_DEJAVU, 28) if _DEJAVU and os.path.exists(_DEJAVU) else None
img = Image.new("RGB", (1200, 1600), "white")
d = ImageDraw.Draw(img)
d.text((80, 100), "Blood pressure rises during exercise.", fill="black", font=_FONT)
d.text((80, 160), "Diabetes increases the risk of heart disease.", fill="black", font=_FONT)
buf = io.BytesIO()
img.save(buf, format="PNG")
pix = fitz.Pixmap(buf.getvalue())
p2 = doc.new_page(width=595, height=842)
p2.insert_image(p2.rect, pixmap=pix)
doc.save(SRC)
doc.close()
check("tao PDF e2e 2 trang", os.path.exists(SRC))

# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app.config import load_settings
from app.pdf_translate import translate_pdf_layout
from app.translator import TranslationMemory, Translator

settings = load_settings()
# ONL (user 2026-11-26 14:10/14:12): mac dinh moi "Chỉ dịch online" -> khi
# Google bi chan, gate CHO Google vo han (dung thiet ke). Test nay viet cho
# chuoi failover CU (offline = mat xich cuoi, khong cho that; xem chu thich N3
# o tren) -> chon TUONG MINH che do (2), nhu tests/test_prov_h6h9.py.
import app.config as _ONL_CFG  # noqa: E402

_ONL_CFG.apply_translate_mode(settings, "online_ask_offline")
settings.update(
    {
        "translate_provider": "google",
        "translate_delay": 0.2,
        "translate_free_only": True,
        "medical_glossary": True,
        "specialty": "medical",
        "ocr_engine": "tesseract",
        "ocr_careful": False,
        "glossary": {},
    }
)
# Dung bo nho dich tam (khong dung cache tren may) de ket qua test
# khong bi anh huong boi ban dich cu luu tu truoc.
tr = Translator(settings, tm=TranslationMemory(os.path.join(tmp, "tm.db")))
tess = shutil.which("tesseract")
print("Tesseract:", tess or "KHONG CO - trang scan se bo qua OCR")
try:
    rep = translate_pdf_layout(SRC, OUT, tr, settings, tess)
    print("Bao cao:", rep)
    check("xuat PDF dich xong", os.path.exists(OUT) and os.path.getsize(OUT) > 0)
    out = fitz.open(OUT)
    check("so trang giu nguyen", len(out) == 2)
    t1 = out[0].get_text("text")
    if rep["translated_blocks"] > 0:
        check("trang 1: ban goc bien mat", "The heart pumps blood" not in t1, t1[:150])
        check("trang 1: co chu tieng Viet", "tim" in t1.lower() or "Tim" in t1, t1[:200])
        check("trang 1: lieu 500 mg giu nguyen", "500 mg" in t1, t1[:300])
    else:
        check("trang 1: dich vu chan van khong hong sach", "The heart pumps blood" in t1, t1[:150])
        check(
            "trang 1: bao loi gop du provider",
            any("google" in w for w in rep["warnings"]),
            str(rep["warnings"][:2]),
        )
    if tess:
        t2 = out[1].get_text("text")
        # OCR chay ra chu (tieng Anh neu dich vu bi chan, tieng Viet neu
        # dich duoc) - muc dich la OCR hoat dong va trang khong bi hong,
        # khong phu thuoc vao viec dich vu mien phi co song luc test hay khong.
        check(
            "trang 2 (scan): OCR ra chu",
            "blood pressure" in t2.lower()
            or "diabetes" in t2.lower()
            or "tim" in t2.lower()
            or "huyết" in t2.lower()
            or "áp" in t2.lower()
            or "đái" in t2.lower(),
            t2[:200],
        )
        check("trang 2: anh nen van con", len(out[1].get_images()) >= 1)
    else:
        check(
            "trang 2: khong OCR van khong hong sach (co canh bao)",
            any("scan" in w for w in rep["warnings"]),
            str(rep["warnings"]),
        )
        check("trang 2: anh goc van con nguyen", len(out[1].get_images()) >= 1)
except Exception as e:
    import traceback

    traceback.print_exc()
    check("e2e khong loi", False, str(e))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
