"""FIX-PC1 (PC 2026-12-04 word10: Word mat chu G1 p2 hang cuoi bang Ig / G1 p3 tieu de bieu do; user 11:21 "Đầu trang
và chân trang bạn bỏ đi ak", 11:35 so trang scan). HAM THAT: translate_pdf_layout (ban ghi Word bat) + word_flow
build_docx + check_docx; bo dich gia (dao tu).
H1 hang bang chu NHO sat chan trang (con khoi than ben duoi? khong - nhung co so trang ben duoi) -> KHONG phai chan trang
   -> co trong THAN Word.
H2 tieu de bieu do chu nho o dau trang, sat noi dung -> KHONG phai dau trang -> co trong than Word.
H3 dau trang that (lap moi trang) + so trang -> vao HEADER/FOOTER that cua Word (ban dich), khong lap trong than.
H4 C0 = 0 chu thieu; C10 PASS.
H5 so trang scan (ocr filter_header_footer bo) -> ban ghi header_footer -> footer Word (para_record THAT, OCR gia).
Chay: python tests/test_fixpc1_hf.py ; SD_SRC=<cay truoc FIX-PC1> -> phai FAIL."""
import json
import os
import re
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app import word_flow as W  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


KEEP = re.compile(r"(<\s*/?\s*b\s*\d+\s*>|__SDF?\d+__)", re.I)


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return "".join(p if KEEP.fullmatch(p or "") else re.sub(r"\b[a-z]{3,}\b", lambda m: m.group(0)[::-1], p)
                       for p in KEEP.split(t))

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


D = tempfile.mkdtemp(prefix="fixpc1_hf_")
sp = os.path.join(D, "book.pdf")
doc = fitz.open()
BODY = ("The immune system protects the body against infection by many different mechanisms working together "
        "in a coordinated way across tissues and organs. ")
for i in range(3):
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((72, 40), "Chapter 5 Immunoglobulins", fontsize=9, fontname="helv")  # dau trang that (lap)
    y = 80
    if i == 1:
        pg.insert_text((150, 72), "Percentage of patients with clinical improvement", fontsize=7, fontname="helv")
        y = 84
    tb = fitz.Rect(72, y, 523, y + 560)
    pg.insert_textbox(tb, BODY * 9, fontsize=11, fontname="helv")
    for k, row in enumerate(("IgG gamma kappa", "IgA alpha lambda", "IgD delta serum level")):  # bang chu nho
        yy = 700 + 14 * k
        pg.insert_text((72, yy), row.split()[0], fontsize=7, fontname="helv")
        pg.insert_text((200, yy), " ".join(row.split()[1:]), fontsize=7, fontname="helv")
    pg.insert_text((290, 815), str(101 + i), fontsize=9, fontname="helv")  # so trang
doc.save(sp)
wd = os.path.join(D, "ws")
os.makedirs(wd)
P.translate_pdf_layout(sp, os.path.join(D, "book-vi.pdf"), Tr(),
                       {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "word_struct_dir": wd})
st = [os.path.join(wd, f) for f in os.listdir(wd) if f.endswith(".sdstruct.json")][0]
S = json.load(open(st, encoding="utf-8"))
recs = [r for p in S["pages"].values() for r in p["records"]]
hf = [r.get("src_text") for r in recs if r.get("role") == "header_footer"]
print("  header_footer:", hf)
check("H1 hang bang chu nho 'IgD'/'delta serum level' KHONG la header_footer",
      not any(("IgD" in (t or "") or "serum" in (t or "")) for t in hf), hf)
check("H2 tieu de bieu do 'Percentage of patients' KHONG la header_footer",
      not any("Percentage" in (t or "") for t in hf), hf)
check("H3a dau trang 'Chapter 5' + so trang 101-103 = header_footer (6 ban ghi)",
      sum(1 for t in hf if "Chapter" in (t or "")) == 3 and sum(1 for t in hf if (t or "").strip() in
                                                                ("101", "102", "103")) == 3, hf)
dx = os.path.join(D, "book-vi.docx")
W.build_docx(st, os.path.join(D, "book-vi.pdf"), dx)
import docx  # noqa: E402

Dd = docx.Document(dx)
body = "\n".join(p.text for p in Dd.paragraphs) + "\n" + "\n".join(
    c.text for t in Dd.tables for row in t.rows for c in row.cells)
hdr = [" ".join(p.text for p in s.header.paragraphs) for s in Dd.sections]
ftr = [" ".join(p.text for p in s.footer.paragraphs) for s in Dd.sections]
check("H1b than Word co 'IgD' va 'delta'/'serum' (ban dich: 'atled'/'mures')", "IgD" in body and "mures" in body,
      body[-300:])
check("H2b than Word co tieu de bieu do (ban dich 'Percentage ... stneitap')", "stneitap" in body, body[:300])
check("H3b dau trang (ban dich 'Chapter 5 Immunoglobulins' -> co trong HEADER Word) o ca 3 trang",
      len(Dd.sections) >= 3 and all("Chapter" in h for h in hdr[:3]), hdr)
check("H3c so trang 101/102/103 trong FOOTER Word", [f.strip() for f in ftr[:3]] == ["101", "102", "103"], ftr)
_bod = "\n".join(ln for ln in body.splitlines() if not ln.startswith("[Trang "))  # tru danh sach ghi chu vang cuoi file
check("H3d dau trang KHONG lap trong than (ngoai danh sach ghi chu vang '[Trang N] ...')", "Chapter 5" not in _bod, [ln for ln in body.splitlines() if "Chapter" in ln])
ck = W.check_docx(st, dx, pdf_path=os.path.join(D, "book-vi.pdf"))
check("H4a C0 PASS, 0 chu thieu", ck["C0"][0] and not ck["C0"][1].get("unaccounted"), ck["C0"][1])
check("H4b C10 (dau/chan trang trong header/footer) PASS", "C10" in ck and ck["C10"][0], ck.get("C10"))

# H5 so trang scan: ocr_page THAT (Tesseract that, mac dinh that) tren anh trang scan gia: than + so trang '85' o mep duoi
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import ocr_engine as OE  # noqa: E402

img = Image.new("RGB", (1240, 1754), "white")
dr = ImageDraw.Draw(img)
fnt = None
for _fn in ("DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "times.ttf", "arial.ttf"):
    try:
        fnt = ImageFont.truetype(_fn, 34)
        break
    except OSError:
        pass
for k, t in enumerate(("The immune system protects the body against", "infection by many different mechanisms that",
                       "work together in tissues and organs of the body.")):
    dr.text((140, 300 + 60 * k), t, font=fnt, fill="black")
dr.text((600, 1660), "85", font=fnt, fill="black")
res = OE.ocr_page(img, "en", dict(C.DEFAULT_SETTINGS))
body_txt = " ".join(b.get("text", "") for b in res.get("blocks") or [])
pn = [x.get("text") for x in res.get("page_numbers") or []]
print("  page_numbers:", pn, "| body:", body_txt[:120])
check("H5a so trang '85' KHONG nam trong chu than (anh goc giu so trang, khong dich)", "85" not in body_txt.split(), body_txt)
check("H5b ocr_page tra so trang '85' trong 'page_numbers' (khong bi vut -> Word dat vao chan trang)", "85" in pn, pn)
# H6 che do MAC DINH 'Chi Lens' (merge_pure THAT): so trang Lens doc o mep -> res['page_numbers'] (chu LENS), khong mat
from app import ocr_lens as OL  # noqa: E402

res6 = {"blocks": [{"text": "Te bao lympho B san xuat khang the", "bbox": (100, 300, 1500, 340), "conf": 90,
                    "words": [{"text": w, "conf": 90, "box": (100 + 150 * i, 300, 240 + 150 * i, 340)}
                              for i, w in enumerate("Te bao lympho B san xuat khang the".split())]}],
        "page_numbers": [{"text": "8S", "bbox": (800, 2150, 840, 2185)}], "low_conf_words": [], "low_sticky": []}
lines6 = [{"text": "Tế bào lympho B sản xuất kháng thể", "box": (100, 300, 1500, 340),
           "words": [{"text": w, "box": (100 + 150 * i, 300, 240 + 150 * i, 340)}
                     for i, w in enumerate("Tế bào lympho B sản xuất kháng thể".split())]},
          {"text": "85", "box": (800, 2150, 840, 2185), "words": [{"text": "85", "box": (800, 2150, 840, 2185)}]}]
try:
    OL.merge_pure(res6, lines6, page_size=(1650, 2200))
    pn6 = [x.get("text") for x in res6.get("page_numbers") or []]
except Exception as e:  # noqa: BLE001
    pn6 = [f"ERR {type(e).__name__}: {e}"]
body6 = " ".join(b.get("text", "") for b in res6.get("blocks") or [])
check("H6 Chi Lens: so trang '85' Lens doc -> page_numbers = ['85'] (chu Lens thay '8S' may), khong vao chu than",
      pn6 == ["85"] and "85" not in body6.split(), (pn6, body6))
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)}/{len(R)} OK")
sys.exit(1 if bad else 0)
