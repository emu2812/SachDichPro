"""Tao trang PDF kieu "Microsoft Print to PDF" (chi co ANH, khong co lop chu)
cho tu kiem dau-cuoi (fix44, v1.6.7) - KHONG dung tai lieu cua nguoi dung.

    python scripts/make_e2e_pages.py <thu_muc_ra> [--font arial.ttf] [--serif times.ttf]

Tao 4 file: cover_300.pdf, cover_200.pdf (bia sach: tieu de IN HOA, ten tac
gia ngan bang "|", chu ky "A.S.H.", "SEVENTH EDITION", thuong hieu - dung
kieu chu da lam app cu that bai tren may that), interior_300.pdf,
interior_200.pdf (than sach y khoa: doan van dai, lieu thuoc, bang 3 cot).
Anh duoc lam cu nhe nhu ban scan (nghieng 0.4 do, mo, nhieu, JPEG 80).
"""

import argparse
import io
import os
import random

import fitz
from PIL import Image, ImageDraw, ImageFilter, ImageFont

A4_IN = (8.27, 11.69)

COVER = [
    (64, "bold", "CHAPMAN AND HOLLIS'S"),
    (64, "bold", "ESSENTIALS OF"),
    (80, "bold", "CLINICAL"),
    (80, "bold", "IMMUNOLOGY"),
    (30, "reg", "HELEN R. MARSH | DAVID P. OKAFOR | ANNA M.J.K. VERHOEVEN"),
    (36, "reg", "SEVENTH EDITION"),
    (30, "reg", "with website"),
    (40, "bold", "NORTHGATE Medical"),
]
INTERIOR = [
    "Chapter 3  Primary immunodeficiency",
    "Primary immunodeficiencies are uncommon but important disorders of the immune system. "
    "Patients usually present with recurrent, persistent or unusual infections, and early "
    "diagnosis prevents permanent organ damage.",
    "The first investigations are a full blood count, serum immunoglobulins (IgG, IgA and IgM) "
    "and specific antibody responses to tetanus and pneumococcal vaccines. A serum IgG below "
    "3 g/L in an adult strongly suggests antibody deficiency.",
    "Immunoglobulin replacement is given at 0.4-0.6 g/kg every 3-4 weeks intravenously, or "
    "weekly by subcutaneous infusion. Trough IgG levels should be checked every 6 months.",
    "TABLE",
    "Patients with severe combined immunodeficiency must not receive live vaccines. Refer them "
    "urgently to a specialist centre for haematopoietic stem cell transplantation.",
]
TABLE = [
    ("Test", "Normal range", "Interpretation"),
    ("Serum IgG", "6.0-16.0 g/L", "Low in CVID"),
    ("Serum IgA", "0.8-4.0 g/L", "Absent in IgA deficiency"),
    ("CD4 count", "500-1500 /uL", "Low in HIV infection"),
]


def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _wrap(dr, text, font, width):
    out, line = [], ""
    for w in text.split():
        t = (line + " " + w).strip()
        if dr.textlength(t, font=font) > width and line:
            out.append(line)
            line = w
        else:
            line = t
    if line:
        out.append(line)
    return out


def _canvas(dpi):
    return Image.new("RGB", (int(A4_IN[0] * dpi), int(A4_IN[1] * dpi)), "white")


def cover(dpi, sans, sans_bold):
    img = _canvas(dpi)
    dr = ImageDraw.Draw(img)
    k = dpi / 300.0
    y = int(260 * k)
    for size, wt, text in COVER:
        f = _font(sans_bold if wt == "bold" else sans, int(size * k))
        w = dr.textlength(text, font=f)
        dr.text(((img.width - w) / 2, y), text, fill=(20, 30, 60), font=f)
        y += int(size * k * 1.9)
    return img


def interior(dpi, serif, sans_bold):
    img = _canvas(dpi)
    dr = ImageDraw.Draw(img)
    k = dpi / 300.0
    body = _font(serif, int(36 * k))  # ~11 pt o 300 dpi
    head = _font(sans_bold, int(48 * k))
    x0, width = int(220 * k), img.width - int(440 * k)
    y = int(240 * k)
    for para in INTERIOR:
        if para == "TABLE":
            cols = [x0, x0 + int(520 * k), x0 + int(1080 * k)]
            for r, row in enumerate(TABLE):
                for c, cell in enumerate(row):
                    dr.text((cols[c], y), cell, fill="black", font=body)
                y += int(36 * k * 1.6)
                dr.line(
                    (x0, y - int(8 * k), x0 + width, y - int(8 * k)),
                    fill="black",
                    width=max(1, int(2 * k)),
                )
            y += int(40 * k)
            continue
        f = head if para.startswith("Chapter") else body
        for ln in _wrap(dr, para, f, width):
            dr.text((x0, y), ln, fill="black", font=f)
            y += int(f.size * 1.45)
        y += int(30 * k)
    return img


def scanlike(img, seed):
    rnd = random.Random(seed)
    img = img.rotate(0.4, resample=Image.BICUBIC, fillcolor="white", expand=False)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(img.width * img.height // 400):
        x, y = rnd.randrange(img.width), rnd.randrange(img.height)
        v = rnd.randrange(150, 230)
        px[x, y] = (v, v, v)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def to_pdf(jpeg, path):
    doc = fitz.open()
    page = doc.new_page(width=A4_IN[0] * 72, height=A4_IN[1] * 72)
    page.insert_image(page.rect, stream=jpeg)
    doc.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--font", default="")
    ap.add_argument("--font-bold", default="")
    ap.add_argument("--serif", default="")
    a = ap.parse_args()
    win = os.environ.get("WINDIR", r"C:\Windows")
    lib = "/usr/share/fonts/truetype/liberation"
    sans = a.font or next(
        (
            p
            for p in (os.path.join(win, "Fonts", "arial.ttf"), f"{lib}/LiberationSans-Regular.ttf")
            if os.path.isfile(p)
        ),
        "",
    )
    sans_b = a.font_bold or next(
        (
            p
            for p in (os.path.join(win, "Fonts", "arialbd.ttf"), f"{lib}/LiberationSans-Bold.ttf")
            if os.path.isfile(p)
        ),
        sans,
    )
    serif = a.serif or next(
        (
            p
            for p in (os.path.join(win, "Fonts", "times.ttf"), f"{lib}/LiberationSerif-Regular.ttf")
            if os.path.isfile(p)
        ),
        sans,
    )
    os.makedirs(a.out, exist_ok=True)
    for dpi in (300, 200):
        to_pdf(scanlike(cover(dpi, sans, sans_b), dpi), os.path.join(a.out, f"cover_{dpi}.pdf"))
        to_pdf(
            scanlike(interior(dpi, serif, sans_b), dpi + 1),
            os.path.join(a.out, f"interior_{dpi}.pdf"),
        )
    print("da tao:", sorted(os.listdir(a.out)), "font:", sans, serif)


if __name__ == "__main__":
    main()
