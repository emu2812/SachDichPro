"""wintest (H6): 1 trang ruot Y KHOA dang scan 300 dpi bang font Windows that.

python wintest/make_medical_page.py <out.pdf> [--dpi 300]

Noi dung co lieu thuoc, don vi, ma ICD-10, ten thuoc - dung de kiem dich THAT
(Google/MyMemory/offline) khong lam mat/doi so lieu y khoa. Kem <out>.gt.txt.
"""
import argparse
import io
import os

import fitz
from PIL import Image, ImageDraw, ImageFont

FD = os.environ.get("WT_FONTS", r"C:\Windows\Fonts")

TITLE = "Chapter 12  Hypertension in Adults"
PARAS = [
    "Hypertension (ICD-10 I10) is diagnosed when the clinic blood pressure is "
    "140/90 mmHg or higher on two separate visits. Ambulatory monitoring with a "
    "daytime average of 135/85 mmHg or higher confirms the diagnosis.",
    "First-line treatment for most patients is amlodipine 5 mg once daily or "
    "lisinopril 10 mg once daily. If the target is not reached after 4 weeks, "
    "increase amlodipine to 10 mg or add hydrochlorothiazide 12.5 mg.",
    "Check serum potassium and creatinine within 2 weeks of starting an ACE "
    "inhibitor. Stop the drug if potassium rises above 6.0 mmol/L or eGFR falls "
    "by more than 25%. In type 2 diabetes (ICD-10 E11.9) the target is below "
    "130/80 mmHg.",
    "Severe hypertension with organ damage (ICD-10 I16.1) needs urgent referral; "
    "labetalol 20 mg IV may be given over 2 minutes under monitoring.",
]


def _wrap(dr, text, font, width):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if dr.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--dpi", type=int, default=300)
    a = ap.parse_args()
    s = a.dpi / 72.0
    w, h = int(595 * s), int(842 * s)
    img = Image.new("RGB", (w, h), (250, 249, 245))
    dr = ImageDraw.Draw(img)
    ft = ImageFont.truetype(os.path.join(FD, "timesbd.ttf"), int(16 * s))
    fb = ImageFont.truetype(os.path.join(FD, "times.ttf"), int(11 * s))
    x0, y = int(72 * s), int(80 * s)
    dr.text((x0, y), TITLE, font=ft, fill=(15, 15, 15))
    y += int(34 * s)
    gt = [TITLE]
    for p in PARAS:
        for ln in _wrap(dr, p, fb, w - 2 * x0):
            dr.text((x0, y), ln, font=fb, fill=(20, 20, 20))
            y += int(15 * s)
        y += int(8 * s)
        gt.append(p)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, stream=buf.getvalue())
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    doc.save(a.out)
    with open(os.path.splitext(a.out)[0] + ".gt.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(gt) + "\n")
    print(a.out)


if __name__ == "__main__":
    main()
