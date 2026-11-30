"""Bia sach TONG HOP (thay bia that cua nguoi dung tren repo PUBLIC).

    python wintest/make_synthetic_cover.py <ra.pdf> [--font arialbd.ttf] [--regular arial.ttf]

Mo phong BO CUC bia sach y khoa dang "Microsoft Print to PDF" ma app cu tung
dich sai (fix44/fix45): KHONG co lop chu, anh cat thanh cac dai ngang ~186 px
(1871 px ngang ~ 220 dpi), nen mau dam phia tren + tieu de lon chu TRANG IN HOA
2 dong, dong tac gia ngan bang " | ", dong "... EDITION", the doc mau den co chu
xoay 90 do, vung "tranh minh hoa" phia duoi (hinh khoi + chi tiet nho - phai
duoc BAO VE, khong ghi chu len), huy hieu tron "with website" va ten nha xuat
ban o goc duoi. Toan bo chu/ten la HU CAU do du an tu viet - khong phai sach
that, khong ten tac gia that. Bia that chi dung de thu o may local, khong
bao gio nam trong repo.
"""

import argparse
import io
import math
import os
import random

import fitz
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1871, 2421  # 8.5 x 11 in ~ 220 dpi, giong bia that (612 x 792 pt)
STRIP = 186

TITLE_SMALL = "HARLOW AND VENN'S PRINCIPLES OF"
TITLE_BIG = ["CLINICAL", "IMMUNOLOGY"]
AUTHORS = "MARA T. ELLWOOD  |  JONAS K. FERRIER  |  LINA O.P. WESTBROOK"
EDITION = "FIFTH EDITION"
TAB = "PRINCIPLES"
PUBLISHER = "NORTHGATE Medical"

FONT_DIRS = [
    r"C:\Windows\Fonts",
    "/usr/share/fonts/truetype/msttcorefonts",
    os.path.expanduser("~/workspace/winfonts"),
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/dejavu",
]
BOLD = ["arialbd.ttf", "Arial_Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
REG = ["arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"]


def find_font(names, explicit=None):
    if explicit and os.path.isfile(explicit):
        return explicit
    for d in FONT_DIRS:
        for n in ([explicit] if explicit else []) + names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    raise SystemExit(f"khong tim thay font {names}")


def centered(draw, y, text, font, fill, x0=260, x1=W - 60):
    w = draw.textlength(text, font=font)
    draw.text((x0 + (x1 - x0 - w) / 2, y), text, font=font, fill=fill)


def build(bold, reg, seed=7):
    rnd = random.Random(seed)
    img = Image.new("RGB", (W, H), (236, 228, 230))
    d = ImageDraw.Draw(img)
    # Vung minh hoa: nen chuyen mau + dom mo + "te bao" co tua (hinh can bao ve)
    for y in range(760, H):
        t = (y - 760) / (H - 760)
        d.line([(0, y), (W, y)], fill=(int(120 + 90 * t), int(70 + 40 * t), int(80 + 30 * t)))
    for _ in range(40):
        cx, cy, r = rnd.randint(0, W), rnd.randint(800, H), rnd.randint(40, 220)
        c = (rnd.randint(150, 230), rnd.randint(90, 160), rnd.randint(90, 150))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c)
    art = img.filter(ImageFilter.GaussianBlur(28))
    img.paste(art.crop((0, 760, W, H)), (0, 760))
    d = ImageDraw.Draw(img)
    cx, cy = 1150, 1350
    for k in range(70):
        a = 2 * math.pi * k / 70
        r1 = 260 + rnd.randint(-20, 20)
        r2 = r1 + rnd.randint(120, 300)
        pts = [(cx + r * math.cos(a + 0.15 * math.sin(r / 40)), cy + r * math.sin(a + 0.15 * math.sin(r / 40)))
               for r in range(r1, r2, 12)]
        d.line(pts, fill=(205, 210, 225), width=9)
    d.ellipse([cx - 300, cy - 280, cx + 300, cy + 290], fill=(150, 158, 182), outline=(215, 220, 235), width=8)
    for _ in range(14):  # vi khuan mau cam
        x, y = rnd.randint(250, 700), rnd.randint(1500, 1950)
        ang = rnd.uniform(0, math.pi)
        d.line([(x, y), (x + 150 * math.cos(ang), y + 150 * math.sin(ang))], fill=(235, 90, 40), width=26)
    # Dai mau dam phia tren + chu trang
    d.rectangle([0, 0, W, 760], fill=(150, 30, 85))
    f_small = ImageFont.truetype(reg, 62)
    f_big = ImageFont.truetype(reg, 150)
    f_auth = ImageFont.truetype(reg, 44)
    f_ed = ImageFont.truetype(reg, 46)
    centered(d, 150, TITLE_SMALL, f_small, "white")
    centered(d, 235, TITLE_BIG[0], f_big, "white")
    centered(d, 395, TITLE_BIG[1], f_big, "white")
    centered(d, 590, AUTHORS, f_auth, "white")
    d.text((W - 60 - d.textlength(EDITION, font=f_ed), 665), EDITION, font=f_ed, fill="white")
    # The doc mau den, chu xoay 90 do
    tab = Image.new("RGB", (900, 230), (25, 25, 25))
    ImageDraw.Draw(tab).text((60, 30), TAB, font=ImageFont.truetype(bold, 140), fill="white")
    img.paste(tab.rotate(90, expand=True), (0, 230))
    # Huy hieu tron + nha xuat ban
    d.ellipse([90, 2080, 330, 2320], fill=(170, 40, 110), outline="white", width=6)
    centered(d, 2150, "with website", ImageFont.truetype(bold, 30), "white", 90, 330)
    d.rectangle([150, 2210, 270, 2270], outline="white", width=5)
    fp = ImageFont.truetype(bold, 64)
    d.text((W - 80 - d.textlength(PUBLISHER, font=fp), 2290), PUBLISHER, font=fp, fill=(30, 30, 30))
    # Lam cu nhe nhu ban in/scan
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    return img


def to_pdf(img, out):
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    sx = 612 / W
    y = 0
    while y < H:
        h = min(STRIP, H - y)
        buf = io.BytesIO()
        img.crop((0, y, W, y + h)).save(buf, "JPEG", quality=88)
        page.insert_image(fitz.Rect(0, y * sx, 612, (y + h) * sx), stream=buf.getvalue())
        y += h
    doc.save(out, garbage=4, deflate=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--font")
    ap.add_argument("--regular")
    a = ap.parse_args()
    bold, reg = find_font(BOLD, a.font), find_font(REG, a.regular)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    to_pdf(build(bold, reg), a.out)
    print(f"bia tong hop: {a.out} (font {os.path.basename(bold)}/{os.path.basename(reg)})")


if __name__ == "__main__":
    main()
