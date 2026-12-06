"""PREP-8 N20 (PC G2 p7 Bang XVIII.1 that: 'A/A' / 'A' hang dau mat nua tren sau khi tieu de cot 'Genotyp' duoc
dich): vung xoa quanh dong dich (khung OCR + le 2 pt ~ 18 px o 665 dpi) khong duoc xoa net chu goc cua dong ke
ben ma app GIU anh goc. Trang scan tong hop 665 dpi (nhu sach that 650-688), Tesseract that, translate_pdf_layout
that, Google gia o worker. Do: so pixel muc cua 'A/A' + 'A' tren trang dich so voi trang goc.
Chay: OMP_THREAD_LIMIT=1 python tests/test_n20_cover_neighbour.py   (SD_SRC=<cay> de so sanh)"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, SRC)
import tempfile  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
FAILS, N = [], [0]
MAP = {"Genotyp": "Genotype", "Phenotyp": "Phenotype"}


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class W:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        return "\n".join(MAP.get(x.strip(), x) for x in text.split("\n"))

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google", "medical_glossary": True}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


DPI = 665
Wp, Hp = int(8.27 * DPI), int(11.69 * DPI)
im = Image.new("L", (Wp, Hp), 255)
dr = ImageDraw.Draw(im)
fb = ImageFont.truetype(_PP.font("DejaVuSans-Bold.ttf"), 64)
fr = ImageFont.truetype(_PP.font("DejaVuSans.ttf"), 60)
X1, X2, Y = 900, 1900, 1200
dr.text((X1, Y), "Genotyp", font=fb, fill=0)
dr.text((X2, Y), "Phenotyp", font=fb, fill=0)
ROW = Y + 62  # sat duoi tieu de: khung OCR chong nhau vai px (nhu Bang XVIII.1: 1820 vs 1817 px)
dr.text((X1 + 40, ROW), "A/A", font=fr, fill=0)
dr.text((X2 + 110, ROW), "A", font=fr, fill=0)
dr.text((X1 + 40, ROW + 110), "A/O", font=fr, fill=0)
for i, (g, p) in enumerate([("B/B", "B"), ("O/O", "O")]):
    dr.text((X1 + 40, ROW + 260 + i * 150), g, font=fr, fill=0)
    dr.text((X2 + 110, ROW + 260 + i * 150), p, font=fr, fill=0)
D = tempfile.mkdtemp(prefix="n20_", dir=os.environ.get("SD_SCRATCH") or None)
ip = os.path.join(D, "p.png")
im.save(ip, dpi=(DPI, DPI))
sp = os.path.join(D, "s.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_image(pg.rect, filename=ip)
d.save(sp)
dst = os.path.join(D, "s-en.pdf")
rep = PT.translate_pdf_layout(sp, dst, mk_tr(), {"src_lang": "vi", "dst_lang": "en", "overwrite": True,
                                                 "ocr_lang": "vie", "specialty": "medical"})
o = fitz.open(dst)[0]
txt = o.get_text("text")
print("  ocr:", [(b.get("text"), [round(v) for v in b.get("bbox")]) for b in (rep.get("_dbg_blocks") or [])])
print("  text:", " ".join(txt.split())[:200], "| clamped:", rep.get("cover_clamped_lines"))
check("T0 tieu de cot duoc dich (Genotype)", "Genotype" in txt)


def ink(pdf_page, box_px):
    s = 72.0 / DPI
    r = fitz.Rect(box_px[0] * s, box_px[1] * s, box_px[2] * s, box_px[3] * s)
    pm = pdf_page.get_pixmap(dpi=200, clip=r, colorspace=fitz.csGRAY)
    return sum(1 for v in pm.samples if v < 128)


src0 = fitz.open(sp)[0]
for name, box in [("A/A", (X1 + 30, ROW, X1 + 200, ROW + 75)), ("A", (X2 + 100, ROW, X2 + 160, ROW + 75))]:
    a, b = ink(src0, box), ink(o, box)
    print(f"  ink {name}: goc {a} / dich {b}")
    check(f"N20 net chu '{name}' hang dau con nguyen (>= 97% muc goc)", a > 0 and b >= 0.97 * a, f"{b}/{a}")
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
