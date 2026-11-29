"""Test OCR THAT bang Tesseract 5 that (khong gia lap).

Render trang sach that (chu in) thanh anh, chay toan bo pipeline
ocr_page() cua app (tien xu ly -> tach cot -> OCR -> loc header),
roi do do chinh xac that bang CER (ty le ky tu sai).

Chay:  python tests/test_ocr_real.py
Neu may chua cai Tesseract: test tu bo qua (SKIP) chu khong FAIL.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app.ocr_engine import available_engines, ocr_page

if "tesseract" not in available_engines():
    print("SKIP: may nay chua cai Tesseract OCR (apt install tesseract-ocr).")
    print("PASSED 0/0 (skip)")
    sys.exit(0)

from PIL import Image, ImageDraw, ImageFont

DEJAVU = _isolate.find_test_font("sans")
CJK = _isolate.find_test_font("cjk_serif")


def render_page(text, font_path, font_size=40, width=2480, height=3508):
    """Ve trang sach A4 300dpi (anh trang, chu den).

    Tieng Trung/Nhat khong co khoang trang giua cac tu nen phai ngat
    dong theo KY TU, neu khong ca doan se ve tran ra ngoai trang.
    """
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, font_size)
    max_w = width - 240
    if " " in text:
        units = text.split(" ")
        joiner = " "
    else:
        units = list(text)
        joiner = ""
    lines, cur = [], ""
    for w in units:
        trial = (cur + joiner + w).strip() if cur else w
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    y = 220
    for line in lines:
        draw.text((120, y), line, font=font, fill=0)
        y += int(font_size * 1.6)
    return img.convert("RGB")


def cer(ref, hyp):
    """Ty le ky tu sai (0 = hoan hao). Chuan hoa khoang trang truoc.

    Tieng Trung/Nhat khong co khoang trang giua cac tu - Tesseract hay
    chen khoang trang giua cac ky tu CJK nen phai bo het khoang trang
    khi so sanh, neu khong moi khoang trang deu tinh la 1 ky tu sai.
    """
    import re

    ref = " ".join(ref.split())
    hyp = " ".join(hyp.split())
    if re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", ref):
        ref = ref.replace(" ", "")
        hyp = hyp.replace(" ", "")
    if not ref:
        return 1.0 if hyp else 0.0
    prev = list(range(len(hyp) + 1))
    for i, rc in enumerate(ref, 1):
        cur = [i]
        for j, hc in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rc != hc)))
        prev = cur
    return prev[-1] / max(len(ref), 1)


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

EN = (
    "Heart failure is a common condition in which the heart cannot pump "
    "enough blood to meet the body's needs. The patient takes amoxicillin "
    "500 mg twice daily. Diagnosis: I10. Treatment begins with rest and "
    "careful monitoring of blood pressure."
)
VI = (
    "Suy tim là một tình trạng phổ biến, trong đó tim không thể bơm đủ máu "
    "để đáp ứng nhu cầu của cơ thể. Bệnh nhân uống amoxicillin 500 mg hai "
    "lần mỗi ngày. Chẩn đoán: I10. Điều trị bắt đầu bằng nghỉ ngơi và theo "
    "dõi huyết áp cẩn thận."
)
ZH = (
    "心力衰竭是一种常见疾病，心脏无法泵出足够的血液来满足身体的需要。"
    "患者每天服用阿莫西林500毫克两次。诊断：I10。治疗从休息和仔细监测血压开始。"
)

# Trang sach that thuong day chu (lap lai doan van cho du ~25 dong);
# them 1 trang ngan 3 dong (trang cuoi chuong) de bat loi tach cot ao.
EN_FULL = " ".join([EN] * 6)
VI_FULL = " ".join([VI] * 6)
ZH_FULL = ZH * 6

CASES = [
    ("EN sach", EN_FULL, "en", DEJAVU, 1.0, 0.02),
    ("VI sach (co dau)", VI_FULL, "vi", DEJAVU, 1.0, 0.03),
    # Tieng Trung bang Tesseract chi_sim co tran rieng (benchmark cong bo
    # ~82-95% tuy font; chu Sans tot hon Serif). App da tu chon PaddleOCR
    # (95.2%) cho tieng Trung khi may co cai - day chi la muc san fallback.
    ("ZH sach", ZH_FULL, "zh-CN", CJK, 1.0, 0.12),
    ("EN 150dpi", EN_FULL, "en", DEJAVU, 0.5, 0.08),
    ("VI 150dpi", VI_FULL, "vi", DEJAVU, 0.5, 0.10),
    ("EN trang ngan 3 dong", EN, "en", DEJAVU, 1.0, 0.02),
]

for name, ref, lang, font_path, scale, limit in CASES:
    img = render_page(ref, font_path)
    if scale < 1.0:
        img = img.resize((int(img.size[0] * scale), int(img.size[1] * scale)), Image.LANCZOS)
    res = ocr_page(img, lang, dict(SETTINGS))
    value = cer(ref, res["text"])
    print(f"    {name}: CER={value:.3f} conf={res['avg_conf']}% engine={res['engine']}")
    check(f"OCR that {name} CER<={limit}", value <= limit, f"CER={value:.3f}")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
