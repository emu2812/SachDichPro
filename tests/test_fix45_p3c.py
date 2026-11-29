"""fix45 p3c - hoi quy cho cac loi DO THAT o vong p3c (v166-gate/fix45/p3c):

  B  "(max | g per dose)" -> "(max 1 g per dose)" (loi im lang bench heavy en
     scan300); "IgG | IgA" (ke cot) khong dong toi.
  K  flake ko Noto Serif: '7일 동안' - mo hinh phu doc '일' la '0' -> KHONG
     thay (tu dem Han), chi to vang; '13이/80mmHg' -> '130/80mmHg' van sua.
  A  chu HOA dau tu mat dau (fr "Énalapril" -> "Enalapril") -> to vang;
     "Enalapril" khong dau that -> khong to vang.
  S  kieu chu trang scan: chu co chan (serif) / khong chan; dong dam.
  H  tieu de cot bang y khoa: "Test" -> "Xét nghiệm", "Half-life (days)" ->
     "Thời gian bán thải (ngày)", "Range (g/L)" -> "Khoảng giá trị (g/L)".
  C  o bang dang "<chi so> in <benh>" ghep theo mau ("Low in HIV infection"
     -> "Thấp khi nhiễm HIV").
  R  o tach tu dong gop nhieu o: hop thu ve dai hang co muc (khong gom ke).
  O  output_audit: lop chu VO HINH (alpha 0) khong tinh la chong chu.

Chay: python tests/test_fix45_p3c.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("  ok  " if cond else "  FAIL ") + name + ("" if cond else f"  -> {detail}"))


def _font(name, size):
    for d in ("/usr/share/fonts/truetype/liberation", _isolate.real_path("~/workspace/winfonts"),
              "C:/Windows/Fonts"):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return ImageFont.truetype(p, size)
    return None


# ------------------------------------------------------------------ B
from app.ocr_engine import fix_digit_lookalikes  # noqa: E402

r = fix_digit_lookalikes("25 mg/kg/day divided q12h (max | g per dose).")
r = r[0] if isinstance(r, tuple) else r
check("B1 (max | g -> (max 1 g", "(max 1 g per dose)" in r, r)
r2 = fix_digit_lookalikes("IgG | IgA | IgM")
r2 = r2[0] if isinstance(r2, tuple) else r2
check("B2 ke cot khong dong", r2 == "IgG | IgA | IgM", r2)

# ------------------------------------------------------------------ K
from app.ocr_engine import crosscheck_line_cjk  # noqa: E402

t, _u, nd = crosscheck_line_cjk("번,7일 동안", [("번,7일 동안", 0.99)], "번,70 동안", [("번,70 동안", 0.99)], "ascii")
check("K1 '7일' khong bi thay thanh '70'", t == "번,7일 동안", t)
t, _u, nd = crosscheck_line_cjk("13이/80mmHg", [("13이/80mmHg", 0.999)], "130/80mmHg", [("130/80mmHg", 0.98)], "ascii")
check("K2 '13이/80' -> '130/80' van sua", t == "130/80mmHg", t)

# ------------------------------------------------------------------ A
from app.ocr_engine import flag_missing_capital_accent  # noqa: E402

f46 = _font("LiberationSerif-Regular.ttf", 46)
if f46 is not None:
    def _words_for(txt):
        im = Image.new("L", (1400, 160), 255)
        d = ImageDraw.Draw(im)
        d.text((40, 50), txt, font=f46, fill=0)
        ws, x = [], 40
        for tok in txt.split():
            bb = d.textbbox((x, 50), tok, font=f46)
            # hop chu nhu Tesseract tra (KHONG gom dau tren chu hoa)
            plain = tok.translate(str.maketrans("ÉÈÀÎÔÇ", "EEAIOC"))
            bp = d.textbbox((x, 50), plain, font=f46)
            ws.append({"text": plain, "bbox": (bb[0], bp[1], bb[2], bb[3]), "conf": 95.0})
            x = bb[2] + d.textlength(" ", font=f46)
        return im.convert("RGB"), ws

    im, ws = _words_for("Énalapril 2,5 mg")
    flag_missing_capital_accent(im, ws)
    check("A1 'Énalapril' doc 'Enalapril' -> to vang", ws[0].get("mark_flag") == "dau_chu_hoa" and ws[0]["conf"] <= 50, ws[0])
    im, ws = _words_for("Enalapril 2,5 mg")
    flag_missing_capital_accent(im, ws)
    check("A2 'Enalapril' khong dau -> khong to vang", not ws[0].get("mark_flag"), ws[0])
else:
    print("  (bo qua A: khong co font Liberation Serif)")

# ------------------------------------------------------------------ S
from app.scan_rules import line_is_bold, page_font_style  # noqa: E402


def _page(fontname, bold_line=None):
    f = _font(fontname, 40)
    fb = _font(bold_line, 40) if bold_line else None
    if f is None or (bold_line and fb is None):
        return None
    im = Image.new("L", (2000, 1200), 255)
    d = ImageDraw.Draw(im)
    if fb is not None:
        d.text((60, 30), "Table 4.2 Reference ranges of serum", font=fb, fill=0)
    for i in range(12):
        d.text((60, 110 + 80 * i), "Immunoglobulin replacement is given every three weeks", font=f, fill=0)
    return im.convert("RGB")


ps = _page("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf")
pn = _page("LiberationSans-Regular.ttf")
if ps is not None and pn is not None:
    s1, s2 = page_font_style(ps), page_font_style(pn)
    check("S1 trang chu co chan -> serif", s1.get("serif") is True, s1)
    check("S2 trang chu khong chan -> khong serif", s2.get("serif") is False, s2)
    check("S3 dong dam -> bold", line_is_bold(ps, (55, 30, 900, 80), s1["stem"]), s1)
    check("S4 dong thuong -> khong bold", not line_is_bold(ps, (55, 190, 1500, 240), s1["stem"]), s1)
else:
    print("  (bo qua S: khong co font Liberation)")

# ------------------------------------------------------------------ H / C
from app.medical import compose_table_cell, table_cell_template, table_header_vi  # noqa: E402

check("H1 Test -> Xét nghiệm", table_header_vi("Test") == "Xét nghiệm", table_header_vi("Test"))
check("H2 Half-life (days)", table_header_vi("Half-life (days)") == "Thời gian bán thải (ngày)", table_header_vi("Half-life (days)"))
check("H3 Range (g/L)", table_header_vi("Range (g/L)") == "Khoảng giá trị (g/L)", table_header_vi("Range (g/L)"))
check("H4 cau thuong khong phai tieu de", table_header_vi("Patients with severe disease") is None)
tp = table_cell_template("Low in HIV infection")
check("C1 'Low in HIV infection' co mau", tp is not None, tp)
if tp is not None:
    lead_vi = tp[0] if isinstance(tp, tuple) else None
    out = compose_table_cell(lead_vi, "nhiễm HIV") if lead_vi else None
    check("C2 ghep 'Thấp khi nhiễm HIV'", out == "Thấp khi nhiễm HIV", (tp, out))

# ------------------------------------------------------------------ R
from app.scan_rules import _tight_rows  # noqa: E402

im = Image.new("L", (600, 200), 255)
d = ImageDraw.Draw(im)
d.line((0, 20, 600, 20), fill=0, width=3)
d.line((0, 180, 600, 180), fill=0, width=3)
fr = _font("LiberationSerif-Bold.ttf", 40)
if fr is not None:
    d.text((40, 75), "Half-life", font=fr, fill=0)
    rules = np.zeros((200, 600), np.uint8)
    rules[18:23, :] = 255
    rules[178:183, :] = 255
    bb = _tight_rows(im.convert("RGB"), (30, 15, 300, 186), rules)
    check("R1 hop thu ve dai chu (bo ke tren/duoi)", bb[1] > 60 and bb[3] < 135, bb)
    # R2: hop OCR bat dau DUNG duong ke doc (syn_table r9) -> thu ca chieu ngang
    im2 = im.copy()
    ImageDraw.Draw(im2).line((32, 20, 32, 180), fill=0, width=3)
    rules2 = rules.copy()
    rules2[:, 30:35] = 255
    bb2 = _tight_rows(im2.convert("RGB"), (30, 15, 300, 186), rules2, cols=True)
    check("R2 hop thu ngang ve muc chu (khong dinh duong ke doc)", bb2[0] >= 38, bb2)

# ------------------------------------------------------------------ J/A2
from app.pdf_translate import _ocr_figure_junk, _right_aligned_line  # noqa: E402

check("J1 net ve doc nham = rac",
      _ocr_figure_junk("a OE a Pie ae ae 4 — = We Qe as a: ; =\" | 245 | Tae. he om", 25))
check("J2 chu that trong hinh (tin cay thap) khong phai rac", not _ocr_figure_junk("Left ventricle", 30))
check("J3 tin cay cao khong bao gio la rac", not _ocr_figure_junk("a OE a Pie", 80))
_cov = [{"bbox": b} for b in ((792, 248, 2359, 328), (1678, 376, 2359, 529), (1340, 566, 2357, 721),
                              (549, 774, 2357, 826), (1926, 875, 2356, 928))]
check("A4 bia: nhom dong canh phai", _right_aligned_line(_cov, 2357, 2481))
_par = [{"bbox": (210, y, 2248, y + 45)} for y in range(300, 800, 60)]
check("A5 doan can deu 2 bien khong bi coi la canh phai", not _right_aligned_line(_par, 2248, 2481))

# ------------------------------------------------------------------ G (2 cot xen ke)
from app.pdf_translate import ocr_prose_groups  # noqa: E402

_L = [((252, 421, 1117, 462), "Antibodies are glycoproteins produced by plasma"),
      ((1295, 421, 2136, 462), "Deficiency of antibody production presents with"),
      ((1293, 480, 2202, 521), "recurrent bacterial infections of the respiratory tract."),
      ((251, 481, 1133, 521), "cells in response to antigen. Each immunoglobulin"),
      ((251, 539, 1156, 580), "molecule consists of two identical heavy chains and"),
      ((251, 598, 418, 634), "receptors.")]
_gb = [{"bbox": bb, "text": t, "conf": 95} for bb, t in _L]
_gg = ocr_prose_groups(_gb)
check("G1 2 cot xen ke -> gop dung theo cot (ca dong cuoi 1 tu)",
      sorted(map(sorted, _gg)) == [[0, 3, 4, 5], [1, 2]], _gg)

# ------------------------------------------------------------------ O
import fitz  # noqa: E402

from app.output_audit import _text_blocks  # noqa: E402

doc = fitz.open()
pg = doc.new_page()
pg.insert_text((50, 100), "Visible text", fontsize=11)
pg.insert_text((50, 100), "invisible layer", fontsize=11, render_mode=3)
txt = " ".join(t for _b, t in _text_blocks(pg))
check("O1 lop chu vo hinh bi bo", "invisible" not in txt and "Visible" in txt, txt)

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
