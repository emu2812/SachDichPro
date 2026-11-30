"""MINORFIX-C A2: canh bao "ban dich tran sau khi viet" OAN / chu vuot le cot.

Loai 2 (chu cuoi dong vuot mep phai 2-5pt vao le giua 2 cot): _layout_mixed_runs (block hon hop
kieu dam/nghieng) cho dong dai toi 102% rong khung. Do bang font Windows that (Arial/Times).
Loai 1 (canh bao gia): _check_written_overflow gop chu cua KHOI NGAY DUOI (cach <=2pt) vao vung
tim cua khoi tren -> bao khoi tren "tran".
Kiem: ham THAT (_layout_mixed_runs, _check_written_overflow, translate_pdf_layout); tran THAT van
bi bat (sang phai, xuong khoi duoi).
Font Windows bat buoc (Linux: ~/workspace/winfonts; Windows: %WINDIR%\\Fonts) - thieu -> FAIL.
Chay: python tests/test_minorc_pdf_a2.py
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
# font Windows: tinh TRUOC _isolate (no doi HOME sang thu muc tam)
if _iso_os.name == "nt":
    WIN = _iso_os.path.join(_iso_os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
else:
    WIN = _iso_os.environ.get("SD_WINFONTS") or _iso_os.path.expanduser("~/workspace/winfonts")
import _isolate  # noqa: E402, F401, I001

import os
import re
import sys
import tempfile
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz  # noqa: E402

from app import config  # noqa: E402
from app import pdf_translate as P  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASS = FAIL = 0


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}  {info}")


def windows_env():
    """Chi font Windows (Arial/Times), khong DejaVu/Liberation (giong may user)."""
    for k in ("_DEJAVU", "_DEJAVU_B", "_DEJAVU_I", "_DEJAVU_BI", "_LIBER", "_LIBER_B", "_LIBER_I", "_LIBER_BI"):
        if hasattr(P, k):
            setattr(P, k, "")
    P._TIMES_SET = tuple(os.path.join(WIN, n) for n in ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"))
    P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI = (os.path.join(WIN, n) for n in
                                                  ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"))
    if hasattr(P, "_WIN_FALLBACKS"):
        P._WIN_FALLBACKS = tuple(t for t in P._WIN_FALLBACKS if t[0] and os.path.isfile(t[0]))


# ------------------------------------------------------------------ loai 2: ngat dong
def t_wrap_exact():
    f_reg = fitz.Font(fontfile=os.path.join(WIN, "arial.ttf"))
    f_bold = fitz.Font(fontfile=os.path.join(WIN, "arialbd.ttf"))
    words = ("Interleukin receptor signalling pathways activate transcription factors in "
             "lymphocytes which then express the genes needed for proliferation").split()
    runs = [{"size": 9.0, "units": 4}, {"size": 9.0, "units": len(words) - 4}]
    alloc = [4, len(words) - 4]
    fonts = [f_bold, f_reg]
    # rong khung = 6 tu dau / 1.01 (dong 6 tu dai 101% khung: ban cu nhan vi dung sai 2%)
    sp = f_bold.text_length(" ", 9.0)
    w6 = sum((f_bold if i < 4 else f_reg).text_length(w, 9.0) for i, w in enumerate(words[:6])) + 5 * sp
    for factor in (1.005, 1.01, 1.019):
        rect_w = w6 / factor
        lines, _h = P._layout_mixed_runs(runs, alloc, words, fonts, rect_w, 9.0, "latin", 9.0)
        ends = []
        for ln in lines:
            u, ri, x0 = ln[-1]
            ends.append(x0 + fonts[ri].text_length(u, 9.0))
        worst = max(e - rect_w for e in ends)
        check(f"loai 2: dong hon hop kieu KHONG vuot rong khung (dong goc {factor:.3f}x khung, vuot {worst:.2f}pt)",
              worst <= 0.011, f"ends={[round(e, 2) for e in ends]} rect_w={rect_w:.2f}")
        check(f"loai 2: khong mat tu nao khi ngat dong ({factor:.3f}x)",
              [u for ln in lines for (u, _r, _x) in ln] == words)


def _two_col_mixed_pdf(path):
    """Trang 2 cot, moi doan co tu DAM xen chu thuong (block hon hop kieu), font Windows that."""
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    reg, bold = os.path.join(WIN, "arial.ttf"), os.path.join(WIN, "arialbd.ttf")
    pg.insert_font(fontname="AR", fontfile=reg)
    pg.insert_font(fontname="AB", fontfile=bold)
    txt = ("cytokine receptors on the surface of activated cells transmit signals that change gene "
           "expression and the response of the cell to infection ").split()
    for col, cx in enumerate((42.0, 306.0)):
        y = 70.0
        for para in range(6):
            line_y = y
            for ln in range(5):
                x = cx
                words = txt[(ln * 3 + para) % 7:][:9]
                for wi, w in enumerate(words):
                    fn, ff = ("AB", bold) if (wi == 0 and ln == 0) else ("AR", reg)
                    pg.insert_text((x, line_y), w + " ", fontname=fn, fontsize=9)
                    x += fitz.Font(fontfile=ff).text_length(w + " ", 9)
                    if x > cx + 225:
                        break
                line_y += 11
            y = line_y + 14
    doc.save(path)
    doc.close()


class Longer:
    """Bo dich gia ~1.3x (tu dai them), giu so."""

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return re.sub(r"[A-Za-z]{4,}", lambda m: m.group(0) + "ất", text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst)


def t_two_col_real():
    tmp = tempfile.mkdtemp(prefix="minorc_a2_")
    src, out = os.path.join(tmp, "src.pdf"), os.path.join(tmp, "out.pdf")
    _two_col_mixed_pdf(src)
    rep = P.translate_pdf_layout(src, out, Longer(), dict(config.DEFAULT_SETTINGS, src_lang="en", dst_lang="vi",
                                                           overwrite=True))
    ovf = [w for w in rep["warnings"] if "tràn sau khi viết" in str(w)]
    check("2 cot hon hop kieu (khong hoi quy): 0 canh bao 'tran sau khi viet'", not ovf, ovf[:3])
    check("2 cot hon hop kieu: moi khoi duoc dich", rep.get("translated_blocks", 0) >= 10 and
          rep.get("skipped_blocks", 0) == 0, {k: rep.get(k) for k in ("translated_blocks", "skipped_blocks")})
    sb = [b["bbox"] for b in P.extract_blocks(fitz.open(src)[0])]
    d = fitz.open(out)
    gut = []
    for b in d[0].get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                if not sp["text"].strip():
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                # mep phai COT = mep phai xa nhat cua khoi goc cung cot (arm M duoc mo toi do)
                col = [r for r in sb if (r[0] < 297) == (x0 < 297)]
                if col and x1 > max(r[2] for r in col) + 1.0:
                    gut.append((sp["text"][-12:], round(x1 - max(r[2] for r in col), 2)))
    check("2 cot hon hop kieu (khong hoi quy): 0 chu vuot mep phai cot goc > 1pt", not gut, gut[:5])
    d.close()


# ------------------------------------------------------------------ loai 1: gan khoi
def _ovf_case(lines_out, entry_bbox, entry_trans, below_bbox):
    doc = fitz.open()
    pg = doc.new_page(width=400, height=300)
    for (x, y, t) in lines_out:
        pg.insert_text((x, y), t, fontsize=8, fontname="helv")
    entry = {"bbox": entry_bbox, "kind": "block", "ref": "A", "trans": entry_trans,
             "rect": fitz.Rect(entry_bbox[0], entry_bbox[1] - 1, entry_bbox[2], entry_bbox[3] + 1)}
    blocks = [{"bbox": entry_bbox, "text": "a"}, {"bbox": below_bbox, "text": "b"}]
    rep = {"warnings": [], "failure_reasons": Counter()}
    P._check_written_overflow(pg, [entry], blocks, rep, 0)
    doc.close()
    return rep["failure_reasons"]["tran_khung_sau_xuat"]


def t_attribution():
    # khoi tren (nhan hinh 1 dong) 50..140, khoi duoi cach 1pt RONG hon (50..230): chu khoi duoi
    # nam trong vung tim cua khoi tren -> ban cu bao khoi tren tran.
    # bbox nhu PyMuPDF do (helv 8pt: dong cao 11pt) - khoi duoi bat dau dung mep duoi khoi tren
    n = _ovf_case([(50, 108, "Nhan hinh mot"), (50, 118, "Dong cua khoi ben duoi dai hon nhieu lam")],
                  (50, 99.4, 140, 110.4), "Nhan hinh mot", (50, 110.4, 230, 121))
    check("loai 1: chu khoi NGAY DUOI (cach 1pt, rong hon) khong bi tinh la tran cua khoi tren", n == 0, n)
    # nhan NGAY TREN (so do: "T - B + NK +" tren "SCID"), rong hon khoi duoi
    doc = fitz.open()
    pg = doc.new_page(width=400, height=300)
    pg.insert_text((50, 98), "Nhan tren rong hon nhieu", fontsize=8, fontname="helv")
    pg.insert_text((60, 108), "SCID", fontsize=8, fontname="helv")
    e = {"bbox": (60, 99.4, 80, 110.4), "kind": "block", "ref": "S", "trans": "SCID",
         "rect": fitz.Rect(60, 98.4, 80, 111.4)}
    rep = {"warnings": [], "failure_reasons": Counter()}
    P._check_written_overflow(pg, [e], [{"bbox": (50, 89.4, 160, 99.4), "text": "x"}, {"bbox": e["bbox"], "text": "s"},
                                        {"bbox": (50, 140, 160, 150), "text": "y"}], rep, 0)
    doc.close()
    n = rep["failure_reasons"]["tran_khung_sau_xuat"]
    check("loai 1: chu khoi NGAY TREN (nhan so do rong hon) khong bi tinh la tran", n == 0, n)
    n = _ovf_case([(50, 108, "Nhan hinh mot dai qua mep phai khung goc nhieu"), (50, 118, "Khoi duoi")],
                  (50, 99.4, 140, 110.4), "Nhan hinh mot dai qua mep phai khung goc nhieu", (50, 110.4, 230, 121))
    check("loai 1: tran THAT sang phai cua khoi tren van bi bat", n == 1, n)
    n = _ovf_case([(50, 108, "Dong mot cua khoi tren"), (50, 118, "dong hai cua khoi tren de xuong duoi")],
                  (50, 99.4, 200, 110.4), "Dong mot cua khoi tren dong hai cua khoi tren de xuong duoi",
                  (50, 110.4, 230, 121))
    check("loai 1: chu CUA khoi tren de xuong khoi duoi van bi bat", n == 1, n)


def main():
    if not all(os.path.isfile(os.path.join(WIN, n)) for n in ("arial.ttf", "arialbd.ttf", "times.ttf")):
        check("co font Windows (arial/arialbd/times)", False, f"WIN={WIN}")
        print(f"PASSED {PASS}/{PASS + FAIL}")
        return 1
    windows_env()
    t_wrap_exact()
    t_two_col_real()
    t_attribution()
    print(f"\nPASSED {PASS}/{PASS + FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
