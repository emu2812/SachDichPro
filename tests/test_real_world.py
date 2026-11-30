"""Test the gioi that: trang sach kho (xoay, nhieu, 2 cot, scan that).

Chay:  python tests/test_real_world.py
Can Tesseract that (neu khong co: cac test OCR tu bo qua).

Ghi chu: khong tai duoc sach that tu mang trong sandbox (Gutenberg
bao tri, Wikimedia chan 429, archive.org 404) nen dung sach mo phong
that o tests/real/real_book.pdf: trang 1 co 2 cot + header/footer +
lieu thuoc + ma ICD + cong thuc; trang 2 la scan.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from PIL import Image, ImageDraw, ImageFont

# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app.ocr_engine import available_engines, ocr_page

DEJAVU = _isolate.find_test_font("sans")
SETTINGS = {
    "ocr_engine": "tesseract",
    "ocr_psm": 3,
    "ocr_min_conf": 60,
    "ocr_careful": False,
    "ocr_two_column": True,
    "ocr_remove_header_footer": True,
    "ocr_upscale": True,
    "ocr_dpi": 300,
    "ocr_deskew": True,
}

TESS = "tesseract" in available_engines()
if not TESS:
    print("SKIP: chua cai Tesseract OCR.")
    print("PASSED 0/0 (skip)")
    sys.exit(0)


def cer(ref, hyp):
    ref = " ".join(ref.split())
    hyp = " ".join(hyp.split())
    if not ref:
        return 1.0 if hyp else 0.0
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        cur = [i]
        for j, hc in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / max(len(ref), 1)


TEXT = (
    "Heart failure is a common condition in which the heart cannot pump "
    "enough blood to meet the body's needs. The patient takes amoxicillin "
    "500 mg twice daily. Diagnosis: I10. Treatment begins with rest and "
    "careful monitoring of blood pressure."
)
FULL = " ".join([TEXT] * 6)


def render(text, font_size=40):
    img = Image.new("L", (2480, 3508), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(DEJAVU, font_size)
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= 2240:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    y = 220
    for line in lines:
        draw.text((120, y), line, font=font, fill=0)
        y += int(font_size * 1.6)
    return img.convert("RGB")


# 1. Trang xoay 3 do (anh chup lech) - deskew phai cuu duoc
img = render(FULL).rotate(3, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
res = ocr_page(img, "en", dict(SETTINGS))
v = cer(FULL, res["text"])
print(f"    xoay 3 do: CER={v:.3f} conf={res['avg_conf']}% goc={res['prep'].get('angle')}")
check("OCR trang xoay 3 do CER<=0.05", v <= 0.05, f"CER={v:.3f}")

# 2. Trang nhieu hat (scan cu, mo) - denoise phai giu duoc chu
random.seed(7)
img = render(FULL)
px = img.load()
for _ in range(60000):
    x = random.randrange(img.size[0])
    y = random.randrange(img.size[1])
    px[x, y] = 0 if random.random() < 0.5 else 255
res = ocr_page(img, "en", dict(SETTINGS))
v = cer(FULL, res["text"])
print(f"    nhieu hat: CER={v:.3f} conf={res['avg_conf']}%")
check("OCR trang nhieu hat CER<=0.10", v <= 0.10, f"CER={v:.3f}")

# 3. Trang 2 cot hoc thuat - thu tu doc phai la cot trai truoc, phai sau
img = Image.new("L", (2480, 3508), 255)
draw = ImageDraw.Draw(img)
font = ImageFont.truetype(DEJAVU, 34)
left_lines = [
    "Heart failure affects over 64 million",
    "people worldwide. The left ventricle",
    "fails to pump sufficient blood to",
    "meet metabolic demands. Patients",
    "present with dyspnea and fatigue.",
]
right_lines = [
    "Mortality remains high despite modern",
    "therapy. Recent trials show that",
    "sacubitril-valsartan reduces death by",
    "20 percent compared with enalapril.",
    "Dosage: start 49/51 mg twice daily.",
]
y = 220
for ln in left_lines:
    draw.text((120, y), ln, font=font, fill=0)
    y += 55
y = 220
for ln in right_lines:
    draw.text((1300, y), ln, font=font, fill=0)
    y += 55
res = ocr_page(img.convert("RGB"), "en", dict(SETTINGS))
txt = res["text"]
left_pos = txt.find("Heart failure affects")
right_pos = txt.find("Mortality remains")
print(f"    2 cot: cols={res['columns']} trai@{left_pos} phai@{right_pos}")
check("2 cot: phat hien 2 cot", res["columns"] == 2, f"cols={res['columns']}")
check(
    "2 cot: doc cot trai truoc, phai sau",
    0 <= left_pos < right_pos,
    f"trai@{left_pos} phai@{right_pos}",
)
check("2 cot: lieu 49/51 mg con nguyen", "49/51 mg" in txt, txt[:300])

# 4. Sach mo phong that: dich giu bo cuc (trang 1: 2 cot + lieu + ICD)
import fitz  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402
from app.translator import TranslationMemory, Translator  # noqa: E402

BOOK = os.path.join(os.path.dirname(__file__), "real", "real_book.pdf")
# R2 (realpc2): KHONG ghi cung "/tmp" (khong co tren Windows) - thu muc tam
# RIENG moi lan chay (khong doc nham file/TM cu cua lan truoc).
import tempfile  # noqa: E402

_RW_TMP = tempfile.mkdtemp(prefix="sd-real-world-")
OUT = os.path.join(_RW_TMP, "real_book_vi.pdf")
settings = load_settings()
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
        # fix45: settings may say overwrite=False -> the call returned "skipped"
        # and the checks below read a STALE /tmp output (7/11 instead of 11/11).
        "overwrite": True,
    }
)
# Coordinator 2026-11-26: mac dinh moi (USER 14:10) = "Chi dich online" ->
# mang bi _isolate chan -> cho Google MAI (treo 4500 s). Suite nay kiem chuoi
# failover CU -> ep TUONG MINH che do (2) "Online, Google loi thi hoi offline".
_N3_CFG.apply_translate_mode(settings, "online_ask_offline")
if os.path.exists(OUT):
    os.remove(OUT)
tr = Translator(settings, tm=TranslationMemory(os.path.join(_RW_TMP, "tm_real.db")))
import shutil  # noqa: E402

rep = translate_pdf_layout(BOOK, OUT, tr, settings, shutil.which("tesseract"))
check("sach that: da dich that (khong bo qua)", rep.get("status") != "skipped", str(rep.get("status")))
out = fitz.open(OUT)
check("sach that: so trang giu nguyen", len(out) == 2)
t1 = out[0].get_text("text")
print("    trang 1 dich:", repr(t1[:200]))
if rep["translated_blocks"] > 0:
    check("sach that: lieu 500 mg giu nguyen", "500 mg" in t1, t1[:300])
    check("sach that: ma ICD I50.9 giu nguyen", "I50.9" in t1, t1[:400])
    check("sach that: co chu tieng Viet", "tim" in t1.lower(), t1[:300])
    # Thu tu doc: cot trai phai truoc cot phai. Moc = SO LIEU / TEN THUOC
    # (luon giu nguyen khi dich), khong dung chu do may dich chon: do that
    # 2026-11-23 MyMemory (nay da bo) dich "Mortality remains high" thanh "Tỉ lệ tử vẫn
    # cao" (khong co "tử vong") -> check cu bao sai thu tu du thu tu dung.
    tl = " ".join(t1.lower().split())  # "64\nmillion" khi dong bi xuong hang
    left_pos = min((i for i in (tl.find("64 triệu"), tl.find("64 million")) if i >= 0), default=-1)
    right_pos = tl.find("sacubitril")
    check(
        "sach that: thu tu doc dung (trai truoc phai sau)",
        0 <= left_pos < right_pos,
        f"64@{left_pos} sacubitril@{right_pos} | {t1[:400]}",
    )
t2 = out[1].get_text("text")
print("    trang 2 scan:", repr(t2[:150]))
# Coordinator 2026-11-26: check cu doi "tim"/"huyet" (ban dich offline cu
# "Chan doan suy tim"). Tu ra soat 25/11, bang thuat ngu y khoa bat buoc ap cho
# offline tieng Anh: Argos dich sai "ejection fraction" (phai la "phan suat tong
# mau") -> CA DOAN 7 dong bi tu choi (E-TR-04), giu goc cho Google = DUNG luat
# "khong bao gio in ban dich sai". Kiem 2 viec rieng: (a) OCR ra chu (goc Anh
# hoac ban dich), (b) neu giu goc thi PHAI bao ro trang 2 chua dich 100%.
t2l = t2.lower()
check(
    "sach that: trang scan OCR ra chu",
    any(k in t2l for k in ("heart failure", "echocardiography", "suy tim", "huyết", "siêu âm tim")),
    t2[:150],
)
if "suy tim" not in t2l and "siêu âm tim" not in t2l:
    print("[BO QUA] trang scan chua dich (offline bi cong chat luong tu choi, cho Google)")
    check(
        "sach that: trang scan giu goc -> bao ro CHUA dich 100% (khong lang le)",
        2 in (rep.get("pages_not_full") or [])
        and any("Trang 2" in w and "CHƯA DỊCH" in w for w in rep.get("warnings", [])),
        f"pages_not_full={rep.get('pages_not_full')}",
    )
    check(
        "sach that: trang scan giu goc -> khong in ban dich sai 'ejection fraction'",
        "phân suất" not in t2l or "phân suất tống máu" in t2l,
        t2[:200],
    )

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
