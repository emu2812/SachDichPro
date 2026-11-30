"""Tao trang scan tong hop co GROUND TRUTH (thu tu doc tung dong + hop vung
hinh/bang/cong thuc) cho do layout_hybrid. Ve trang so bang PyMuPDF, chup
300 dpi, lam xau nhe (blur 0.6 px + nhieu Gauss sigma 6 + JPEG q80), luu PDF
chi co anh. GT luu pages/<name>.gt.json (toa do pixel 300 dpi).
Gioi han: khong nghieng trang (GT hop giu nguyen), font Liberation/Noto CJK
cua Linux (khong phai font sach that)."""
import io
import json
import os
import sys

import fitz
import numpy as np
from PIL import Image, ImageFilter

OUT = os.path.join(os.environ.get("WT_SCAN", os.path.join(os.environ.get("WINTEST_OUT", "wintest_out"), "scan")), "pages")
os.makedirs(OUT, exist_ok=True)
FD = os.environ.get("WT_FONTS", r"C:\Windows\Fonts")  # wintest: font Windows that
SERIF = os.path.join(FD, "times.ttf")
SERIFB = os.path.join(FD, "timesbd.ttf")
SERIFI = os.path.join(FD, "timesi.ttf")
SANS = os.path.join(FD, "arial.ttf")
CJK = os.path.join(FD, "msyh.ttc")  # Microsoft YaHei (TTC #0)
DPI = 300
S = DPI / 72.0

P1 = ("Antibodies are glycoproteins produced by plasma cells in response to antigen. "
      "Each immunoglobulin molecule consists of two identical heavy chains and two identical "
      "light chains linked by disulfide bonds. The variable regions form the antigen binding "
      "site, whereas the constant region of the heavy chain determines the effector functions "
      "of the molecule, including complement activation and binding to Fc receptors.")
P2 = ("Five classes of immunoglobulin are recognised in humans: IgG, IgA, IgM, IgD and IgE. "
      "IgG is the most abundant class in serum and is the only class that crosses the placenta, "
      "providing passive immunity to the newborn during the first months of life.")
P3 = ("Deficiency of antibody production presents with recurrent bacterial infections of the "
      "respiratory tract. Serum immunoglobulin levels should be measured in every patient with "
      "more than two episodes of pneumonia in one year, and specific antibody responses to "
      "vaccination should be assessed before replacement therapy is started.")
P4 = ("Renal function determines the dose of many drugs that are cleared by the kidney. "
      "Creatinine clearance is commonly estimated from serum creatinine, age and body weight "
      "using the Cockcroft and Gault equation shown below.")
P5 = ("The dose of gentamicin should be reduced when the estimated clearance falls below "
      "60 mL/min, and serum concentrations must be monitored to avoid ototoxicity and "
      "nephrotoxicity in elderly patients.")
ZH1 = ("抗体是浆细胞在抗原刺激下产生的糖蛋白。每个免疫球蛋白分子由两条相同的重链和两条相同的轻链组成，"
       "并通过二硫键连接。可变区构成抗原结合部位，而重链恒定区决定分子的效应功能。")
ZH2 = ("血清免疫球蛋白水平应在每一位一年内发生两次以上肺炎的患者中检测，并且在开始替代治疗之前应评估疫苗接种后的特异性抗体反应。")


class Page:
    def __init__(self, name):
        self.name = name
        self.doc = fitz.open()
        self.pg = self.doc.new_page(width=595, height=842)
        self.lines = []  # (text, rect pt)
        self.regions = []  # (cls, rect pt)

    def font(self, path):
        return fitz.Font(fontfile=path)

    def para(self, text, x, y, w, size=10.5, path=SERIF, lead=1.35, cjk=False):
        f = self.font(path)
        words = list(text) if cjk else text.split()
        cur = ""
        out = []
        for wd in words:
            t = (cur + wd) if cjk else (cur + " " + wd).strip()
            if f.text_length(t, fontsize=size) > w and cur:
                out.append(cur)
                cur = wd
            else:
                cur = t
        if cur:
            out.append(cur)
        for ln in out:
            self.line(ln, x, y, size, path)
            y += size * lead
        return y + size * 0.6

    def line(self, text, x, y, size, path):
        f = self.font(path)
        fname = "F" + str(abs(hash(path)) % 10000)
        self.pg.insert_text((x, y + size * 0.8), text, fontsize=size, fontfile=path, fontname=fname)
        w = f.text_length(text, fontsize=size)
        self.lines.append((text, fitz.Rect(x, y, x + w, y + size)))

    def save(self, degrade=True):
        pix = self.pg.get_pixmap(dpi=DPI)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if degrade:
            im = im.filter(ImageFilter.GaussianBlur(0.6))
            a = np.asarray(im).astype(np.float32)
            rng = np.random.default_rng(1234)
            a = np.clip(a + rng.normal(0, 6, a.shape), 0, 255).astype(np.uint8)
            im = Image.fromarray(a)
            b = io.BytesIO()
            im.save(b, format="JPEG", quality=80)
            im = Image.open(io.BytesIO(b.getvalue())).convert("RGB")
        b = io.BytesIO()
        im.save(b, format="JPEG", quality=92)
        d = fitz.open()
        p = d.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=b.getvalue())
        d.save(os.path.join(OUT, self.name + ".pdf"))
        im.save(os.path.join(OUT, self.name + "_src.png"))
        gt = {"dpi": DPI,
              "lines": [{"text": t, "bbox": [r.x0 * S, r.y0 * S, r.x1 * S, r.y1 * S]} for t, r in self.lines],
              "regions": [{"cls": c, "bbox": [r.x0 * S, r.y0 * S, r.x1 * S, r.y1 * S]} for c, r in self.regions]}
        json.dump(gt, open(os.path.join(OUT, self.name + ".gt.json"), "w"), ensure_ascii=False, indent=1)


def two_column():
    p = Page("syn_twocol")
    p.line("CHAPTER 3  IMMUNOGLOBULINS", 60, 60, 16, SERIFB)
    y = p.para(P1, 60, 100, 225)
    y = p.para(P2, 60, y, 225)
    y2 = p.para(P3, 310, 100, 225)
    y2 = p.para(P4, 310, y2, 225)
    p.para(P5, 310, y2, 225)
    p.save()


def table():
    p = Page("syn_table")
    p.line("Table 4.2 Reference ranges of serum immunoglobulins in adults", 60, 60, 11, SERIFB)
    rows = [("Class", "Range (g/L)", "Half-life (days)"), ("IgG", "6.0 - 16.0", "21"),
            ("IgA", "0.8 - 3.0", "6"), ("IgM", "0.4 - 2.5", "5"), ("IgE", "< 0.0002", "2")]
    x0, y0, cw, rh = 60, 85, [120, 150, 150], 22
    tw = sum(cw)
    for i, r in enumerate(rows):
        yy = y0 + i * rh
        p.pg.draw_line((x0, yy), (x0 + tw, yy), width=0.8)
        xx = x0
        for j, c in enumerate(r):
            p.line(c, xx + 6, yy + 5, 10.5, SERIFB if i == 0 else SERIF)
            xx += cw[j]
    p.pg.draw_line((x0, y0 + len(rows) * rh), (x0 + tw, y0 + len(rows) * rh), width=0.8)
    for xx in (x0, x0 + cw[0], x0 + cw[0] + cw[1], x0 + tw):
        p.pg.draw_line((xx, y0), (xx, y0 + len(rows) * rh), width=0.8)
    p.regions.append(("table", fitz.Rect(x0, y0, x0 + tw, y0 + len(rows) * rh)))
    y = p.para(P2, 60, y0 + len(rows) * rh + 25, 470)
    p.para(P3, 60, y, 470)
    p.save()


def formula():
    p = Page("syn_formula")
    y = p.para(P4, 60, 70, 470)
    # cong thuc hien thi: phan so ve bang duong ke
    fy = y + 10
    p.line("CrCl", 150, fy + 9, 13, SERIFI)
    p.line("=", 190, fy + 9, 13, SERIF)
    p.line("(140 − age) × weight (kg)", 215, fy, 13, SERIFI)
    p.pg.draw_line((212, fy + 16), (370, fy + 16), width=0.8)
    p.line("72 × SCr (mg/dL)", 245, fy + 19, 13, SERIFI)
    p.line("(4.1)", 500, fy + 9, 11, SERIF)
    p.regions.append(("isolate_formula", fitz.Rect(145, fy - 2, 375, fy + 34)))
    y = p.para(P5, 60, fy + 50, 470)
    p.para(P3, 60, y, 470)
    p.save()


def figure():
    p = Page("syn_figure")
    y = p.para(P1, 60, 60, 470)
    fy = y + 10
    # so do: 3 hop co nhan + mui ten
    boxes = [(80, "Antigen"), (240, "B cell"), (400, "Plasma cell")]
    for bx, lab in boxes:
        r = fitz.Rect(bx, fy + 20, bx + 110, fy + 70)
        p.pg.draw_rect(r, color=(0.1, 0.2, 0.5), fill=(0.80, 0.87, 0.97), width=1.2)
        p.pg.insert_text((bx + 18, fy + 50), lab, fontsize=11, fontfile=SANS, fontname="FS")
    for ax in (190, 350):
        p.pg.draw_line((ax, fy + 45), (ax + 50, fy + 45), width=1.5)
        p.pg.draw_polyline([(ax + 44, fy + 40), (ax + 50, fy + 45), (ax + 44, fy + 50)], width=1.5)
    p.pg.draw_circle((300, fy + 120), 30, color=(0.5, 0.1, 0.1), fill=(0.97, 0.85, 0.85), width=1.2)
    p.pg.draw_line((300, fy + 70), (300, fy + 90), width=1.5)
    p.pg.insert_text((282, fy + 124), "IgM", fontsize=11, fontfile=SANS, fontname="FS")
    p.regions.append(("figure", fitz.Rect(75, fy + 15, 515, fy + 155)))
    cy = fy + 168
    cy = p.para("Figure 2.1 Antigen stimulates B cells, which differentiate into plasma cells that secrete antibody.",
                60, cy, 470, size=9.5, path=SERIFI)
    p.para(P2, 60, cy + 6, 470)
    p.save()


def cjk():
    p = Page("syn_cjk_zh")
    p.line("第三章 免疫球蛋白", 60, 60, 16, CJK)
    y = p.para(ZH1, 60, 100, 470, size=11, path=CJK, cjk=True, lead=1.6)
    fy = y + 10
    r = fitz.Rect(150, fy, 445, fy + 110)
    p.pg.draw_rect(r, color=(0.2, 0.3, 0.2), fill=(0.85, 0.95, 0.85), width=1.2)
    p.pg.draw_circle((230, fy + 55), 30, color=(0.1, 0.4, 0.1), width=1.2)
    p.pg.draw_circle((360, fy + 55), 30, color=(0.1, 0.4, 0.1), width=1.2)
    p.pg.draw_line((260, fy + 55), (330, fy + 55), width=1.5)
    p.regions.append(("figure", r))
    cy = p.para("图 3.1 浆细胞分泌抗体的示意图", 60, fy + 122, 470, size=10, path=CJK, cjk=True)
    p.para(ZH2, 60, cy + 6, 470, size=11, path=CJK, cjk=True, lead=1.6)
    p.save()


if __name__ == "__main__":
    two_column(); table(); formula(); figure(); cjk()
    # real_book.pdf (so) -> scan 300 dpi khong lam xau (trang that)
    src = fitz.open(sys.argv[1])
    d = fitz.open()
    for pg in src:
        pix = pg.get_pixmap(dpi=DPI)
        np_ = d.new_page(width=pg.rect.width, height=pg.rect.height)
        np_.insert_image(np_.rect, stream=pix.tobytes("png"))
    d.save(os.path.join(OUT, "real_book_scan300.pdf"))
    print("ok", sorted(os.listdir(OUT)))
