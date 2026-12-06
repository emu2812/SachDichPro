"""1.6.8 C5/N10 (READING_PROFILE R7): chi so tren/duoi giu o ban CHU THUONG (TXT/Word/EPUB/PDF song ngu).
Loi 1.6.7: "10⁹/l" -> "109/l", "CD4⁺" -> "CD4+", "H₂O" -> "H2O" (REALBOOK "1,2-1,5.10⁶" -> "106").

Goi ham THAT: pdf_page_paragraphs (chu goc nhu gui dich - KHONG doi), script_text.pdf_page_pairs (gui goi luc doc
trang), export_txt / export_docx / export_epub / export_bilingual_pdf.
Chay: python tests/test_c5_scripts_plain.py ; SD_SRC=<1.6.7> ... phai FAIL.
"""
import os
import sys
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
sys.path.insert(0, SRC)
import tempfile  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import exporter as EX  # noqa: E402
from app.pdf_tools import pdf_page_paragraphs  # noqa: E402

FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="c5_")


def make_pdf(path):
    d = fitz.open()
    p = d.new_page()

    def run(x, y, t, fs):
        p.insert_text((x, y), t, fontsize=fs)
        return x + fitz.get_text_length(t, fontsize=fs)

    y = 100
    x = run(72, y, "Leukocytes 4-10 x 10", 11)
    x = run(x, y - 4, "9", 7)
    x = run(x, y, "/l in adults and CD4", 11)
    x = run(x, y - 4, "+", 7)
    x = run(x, y, " cells; H", 11)
    x = run(x, y + 2.5, "2", 7)
    run(x, y, "O is water.", 11)
    # dong 2: "109" THAT (so thuong) + "10^6" chi so -> 109 thuong khong duoc doi
    y = 130
    x = run(72, y, "Room 109 holds 2 x 10", 11)
    x = run(x, y - 4, "6", 7)
    run(x, y, " cells.", 11)
    # dong 3: mo ho - "CD8+" vua co chi so vua co dang thuong -> khong doi
    y = 160
    x = run(72, y, "CD8", 11)
    x = run(x, y - 4, "+", 7)
    run(x, y, " and CD8+ T cells.", 11)
    d.save(path)


PDF = os.path.join(TMP, "sup.pdf")
make_pdf(PDF)
orig = pdf_page_paragraphs(PDF, 0)
print("  orig:", repr(orig))
try:
    from app.script_text import pdf_page_pairs

    pairs = pdf_page_pairs(PDF, 0)
except ImportError:
    pairs = []
print("  pairs:", pairs)
check("C5-0 chu goc gui dich KHONG doi (van nhu 1.6.7)", "x 109/l" in orig and "H2O" in orig, orig)
trans = ("Bạch cầu 4-10 x 109/l ở người lớn và tế bào CD4+; H2O là nước.\n\n"
         "Phòng 109 chứa 2 x 106 tế bào.\n\nCD8+ và tế bào T CD8+.")
page = {"page_no": 0, "orig": orig, "trans": trans, "warnings": []}
if pairs:
    page["scripts"] = pairs
pages = [page]

txt = os.path.join(TMP, "o.txt")
EX.export_txt(txt, "T", pages)
t = open(txt, encoding="utf-8").read()
check("C5-1 TXT: 10⁹/l", "10⁹/l" in t, t)
check("C5-2 TXT: CD4⁺ va H₂O", "CD4⁺" in t and "H₂O" in t, t)
check("C5-3 TXT: 10⁶ (dong 2)", "10⁶" in t, t)
check("C5-4 TXT: so thuong '109' (Phong 109) KHONG bi doi", "Phòng 109 " in t, t)
check("C5-5 TXT: mo ho CD8+ giu nguyen", "CD8+ và tế bào T CD8+" in t and "CD8⁺" not in t, t)
check("C5-6 du lieu trang khong bi sua (chi ban xuat)", page["trans"] == trans and page["orig"] == orig)

dx = os.path.join(TMP, "o.docx")
EX.export_docx(dx, "T", pages, "vi", "en")
xml = zipfile.ZipFile(dx).read("word/document.xml").decode("utf-8")
check("C5-7 Word: 10⁹/l + CD4⁺ ca goc lan dich", xml.count("10⁹/l") >= 2 and xml.count("CD4⁺") >= 2,
      (xml.count("10⁹/l"), xml.count("CD4⁺")))

ep = os.path.join(TMP, "o.epub")
EX.export_epub(ep, "T", pages, "vi")
z = zipfile.ZipFile(ep)
body = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xhtml", ".html")))
check("C5-8 EPUB: 10⁹/l", "10⁹/l" in body)

bp = os.path.join(TMP, "o_bi.pdf")
r = EX.export_bilingual_pdf(bp, "T", pages, "vi", "en")
bt = "".join(pg.get_text() for pg in fitz.open(bp))
check("C5-9 PDF song ngu: 10⁹/l doc lai duoc (co glyph)", "10⁹/l" in bt and "H₂O" in bt, repr(bt[:300]))
warn = r[1] if isinstance(r, tuple) else None
check("C5-10 PDF song ngu: khong canh bao thieu glyph", not warn, warn)

# trang KHONG co cap -> xuat giong het (khong co khoa scripts)
p2 = [{"page_no": 0, "orig": "a 109 b", "trans": "x 109/l y", "warnings": []}]
EX.export_txt(txt, "T", p2)
check("C5-11 trang khong co cap: TXT giong 1.6.7", "x 109/l y" in open(txt, encoding="utf-8").read())

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
