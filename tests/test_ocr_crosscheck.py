"""Kiem cheo 2 mo hinh OCR + sua chu so doc nham (v1.6.6).

Chay: python tests/test_ocr_crosscheck.py
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from app.ocr_engine import (  # noqa: E402
    CROSSCHECK_FLAG_CONF,
    best_tessdata_dir,
    crosscheck_words,
    fix_digit_lookalikes,
)

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


# --- 1. Sua chu so: lieu thuoc doc nham -------------------------------
DIGIT_CASES = {
    "amoxicillin is S00 mg three": "amoxicillin is 500 mg three",
    "dose 5O0mg daily": "dose 500mg daily",
    "Liều 2S0 mg, ngày 3 lần": "Liều 250 mg, ngày 3 lần",
    "SpO2 is 9S%": "SpO2 is 95%",
    "0.S mg": "0.5 mg",
    "1,S g": "1,5 g",
    "In 2O24 the": "In 2024 the",
    "1O0 bệnh nhân": "100 bệnh nhân",
}
for src, want in DIGIT_CASES.items():
    got, n = fix_digit_lookalikes(src)
    check(f"sua so: {src!r}", got == want and n >= 1, f"-> {got!r}")

# --- 2. KHONG duoc dong toi chu that / ma y khoa ----------------------
KEEP = [
    "vitamin B12 1000 mcg",
    "So the patient",
    "Solo mg",
    "SpO2",
    "CO2 level",
    "H2O",
    "ICD-10 I10 code",
    "S00 code",
    "O80",
    "E11.9",
    "COVID-19",
    "IL-6",
    "T1 MRI",
    "O2 mask",
    "lO mg",
]
for src in KEEP:
    got, n = fix_digit_lookalikes(src)
    check(f"giu nguyen: {src!r}", got == src and n == 0, f"-> {got!r}")


# --- 3. Kiem cheo tu-voi-tu -------------------------------------------
def W(t, c, x):
    return {"text": t, "conf": c, "bbox": (x, 0, x + 40, 20), "key": (1, 1, 1)}


prim = [W("amoxici11in", 54.0, 0), W("là", 95.0, 50), W("5009", 72.0, 100), W("mg", 96, 150)]
sec = [W("amoxicillin", 93.0, 1), W("là", 96.0, 51), W("5099", 74.0, 101), W("mg", 95, 151)]
out, n = crosscheck_words(prim, sec)
check("kiem cheo: dem tu lech = 2", n == 2, f"n={n}")
check("kiem cheo: chon ban tin cay hon", out[0]["text"] == "amoxicillin", out[0]["text"])
check(
    "kiem cheo: tu lech bi ha tin cay de to vang",
    out[0]["conf"] <= CROSSCHECK_FLAG_CONF and out[2]["conf"] <= CROSSCHECK_FLAG_CONF,
    str([w["conf"] for w in out]),
)
check("kiem cheo: tu khop giu nguyen tin cay", out[1]["conf"] == 95.0 and out[3]["conf"] == 96)
check("kiem cheo: hai mo hinh deu sai van bi to vang", "crosscheck" in out[2])
out2, n2 = crosscheck_words(prim, [])
check("kiem cheo: mo hinh phu rong -> giu nguyen", n2 == 0 and out2[0]["text"] == "amoxici11in")
out3, n3 = crosscheck_words([W("abc", 90, 0)], [W("xyz", 99, 500)])
check("kiem cheo: khong cung vi tri -> khong doan", n3 == 0 and out3[0]["text"] == "abc")

# --- 4. Tim thu muc tessdata_best -------------------------------------
with _isolate.tempdir() as td:
    tess = os.path.join(td, "tesseract.exe")
    open(tess, "wb").close()
    best = os.path.join(td, "tessdata_best")
    os.makedirs(best)
    old = os.environ.pop("SACHDICH_TESSDATA_BEST", None)
    try:
        check("best: chua co file -> None", best_tessdata_dir("vie", tess) is None)
        open(os.path.join(best, "vie.traineddata"), "wb").close()
        check("best: canh tesseract.exe", best_tessdata_dir("vie", tess) == best)
        check("best: thieu 1 ngon ngu -> None", best_tessdata_dir("eng+vie", tess) is None)
        os.environ["SACHDICH_TESSDATA_BEST"] = best
        check("best: bien moi truong", best_tessdata_dir("vie", None) == best)
    finally:
        os.environ.pop("SACHDICH_TESSDATA_BEST", None)
        if old is not None:
            os.environ["SACHDICH_TESSDATA_BEST"] = old

# --- 5. Hoa/thuong chu dau theo net muc (CI run #34: "jour." -> "Jour.") ---
def _case_font():
    import glob

    for pat in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "C:/Windows/Fonts/times.ttf",
        "/usr/share/fonts/**/DejaVuSerif.ttf",
    ):
        hits = glob.glob(pat, recursive=True)
        if hits:
            return hits[0]
    return None


def _case_word(drawn, read, size=40):
    """Ve `drawn`, gia lap Tesseract doc thanh `read`; tra ve chu sau sua."""
    from PIL import Image, ImageDraw, ImageFont

    from app.ocr_engine import fix_initial_case

    font = ImageFont.truetype(_case_font(), size)
    img = Image.new("L", (60 + size * len(drawn), 3 * size), 255)
    ImageDraw.Draw(img).text((20, size), drawn, font=font, fill=0)
    bb = img.point(lambda v: 255 if v < 128 else 0).getbbox()
    w = {"text": read, "conf": 96.0, "bbox": bb, "key": (1, 1, 1)}
    n = fix_initial_case(img.convert("RGB"), [w])
    return w["text"], n, w["conf"]


if _case_font():
    t, n, c = _case_word("jour.", "Jour.")
    check("hoa/thuong FIX-F9 NOGUESS: 'Jour.' GIU NGUYEN + to vang (khong sua 'jour.')", t == "Jour." and n == 1 and c <= CROSSCHECK_FLAG_CONF, f"-> {t!r} n={n} conf={c}")
    t, n, _ = _case_word("Sonar", "sonar")
    check("hoa/thuong FIX-F9 NOGUESS: 'sonar' GIU NGUYEN + to vang (khong sua 'Sonar')", t == "sonar" and n == 1, f"-> {t!r}")
    t, n, _ = _case_word("Contre", "Contre")
    check("hoa/thuong: chu HOA that giu nguyen", t == "Contre" and n == 0, f"-> {t!r}")
    t, n, _ = _case_word("colon", "colon")
    check("hoa/thuong: chu thuong that giu nguyen", t == "colon" and n == 0, f"-> {t!r}")
    t, n, _ = _case_word("Jour", "jour")
    check("hoa/thuong: KHONG doi j -> J (cham dinh than khi nhoe)", t == "jour" and n == 0, f"-> {t!r}")
    t, n, _ = _case_word("SOS", "SOS")
    check("hoa/thuong: tu IN HOA/viet tat khong dung den", t == "SOS" and n == 0, f"-> {t!r}")
    t, n, _ = _case_word("jour", "Jour", size=20)
    check("hoa/thuong: chu qua nho -> khong ket luan", t == "Jour" and n == 0, f"-> {t!r}")
    t, n, _ = _case_word("Kali", "kali")
    check("hoa/thuong: chu ngoai nhom de nham (k) khong dung den", t == "kali" and n == 0, f"-> {t!r}")
else:
    print("[SKIP] hoa/thuong: khong co font serif de ve mau")

print(f"\n[TONG KET] {PASS} pass, {FAIL} fail, tong cong {PASS + FAIL}.")
sys.exit(1 if FAIL else 0)
