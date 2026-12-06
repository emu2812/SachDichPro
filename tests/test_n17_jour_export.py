"""1.6.8 N17 (LIMITATIONS 1.6.7 muc 'fr Jour.'): o kiem 3 ban 1.6.7 tren PC, Tesseract doc tu cuoi
"jour." (dung rieng 1 dong) thanh "Jour." o MOI cach doc; app giu NGUYEN chu doc duoc (khong doan,
quyet dinh user 01/12 23:29) va to vang trong app. CHUA kiem: vet vang do co RA FILE PDF XUAT khong.

Kiem o day bang ANH THAT cua kiem 3 tren PC (selftest_fr.png, ve bang Times New Roman Windows),
dat vao trang PDF scan, chay HAM THAT translate_pdf_layout (fr->vi, ocr_lang fra, Tesseract that,
Google gia o lop worker trinh duyet). Ky vong:
  J1 trang duoc OCR va dich (chu Viet co tren file)
  J2 neu tu cuoi doc KHAC 'jour.' (vd 'Jour.') -> co vet vang (Highlight) PHU dung cho tu do tren file
  J3 vet vang mang ghi chu (noi dung khong rong)
  J4 doi chung: cau dau (doc dung, conf cao) KHONG bi phu vang toan bo
Chay: TESSDATA_PREFIX=~/workspace/.tessdata-ci OMP_THREAD_LIMIT=1 python tests/test_n17_jour_export.py
     (SD_SRC=<cay khac> de so sanh; N17_IMG=<anh khac>)
Luu y trung thuc: Tesseract tren VM (5.3) co the doc 'jour.' DUNG -> khi do J2 khong ap dung
(in ra SKIP-REASON), bai nay khi do chi chung minh khong co vang thua; phai chay tren PC (5.5 Windows).
N17_TESS=<tesseract 5.5.4> (~/workspace/tess55/env/bin/tesseract) de chay ban Tesseract cung doi voi PC.
N17_FORCE=1 (chi de chung minh bai kiem BAT duoc loi): xoa MOI dau nghi ngo cua tu cuoi sau OCR
-> neu doc khac 'jour.' thi J2 PHAI FAIL (ban hong co y).
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, SRC)
import tempfile  # noqa: E402
import unicodedata  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import ocr_engine as OE  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
FAILS, N = [], [0]
D = tempfile.mkdtemp(prefix="n17_", dir=os.environ.get("SD_SCRATCH") or None)
IMG = os.environ.get("N17_IMG") or os.path.join(HERE, "fixtures", "n17", "selftest_fr.png")
FORCE = os.environ.get("N17_FORCE") == "1"


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


def strip(t):
    t = unicodedata.normalize("NFD", t)
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d").lower()


VI = "Suy tim ảnh hưởng hơn 64 triệu người trên thế giới. Liều khởi đầu amoxicillin là 500 mg ba lần mỗi ngày."
CALLS = []


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        out = []
        for x in text.split("\n"):
            k = strip(x)
            parts = []
            if "insuffisance" in k:
                parts.append(VI.split(". ")[0] + ".")
            if "amoxicilline" in k:
                parts.append(VI.split(". ")[1] if "jour" in k else VI.split(". ")[1].replace(" mỗi ngày.", " mỗi"))
            if not parts and k.strip() == "jour.":
                parts.append("ngày.")
            out.append(" ".join(parts) if parts else x)
        return "\n".join(out)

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
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(dir=D), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


# --- trang scan tu anh that (300 dpi: 2480 px = 595 pt) ---
from PIL import Image  # noqa: E402

im = Image.open(IMG)
wpt, hpt = im.size[0] * 72 / 300, im.size[1] * 72 / 300
sp = os.path.join(D, "fr_scan.pdf")
d = fitz.open()
pg = d.new_page(width=wpt, height=hpt)
pg.insert_image(pg.rect, filename=IMG)
d.save(sp)

# OCR that tren dung anh do -> chu va hop tu cuoi (de biet VM doc gi)
_orig = OE.ocr_page
SEEN = {}


def spy(*a, **k):
    r = _orig(*a, **k)
    try:
        blocks = r.get("blocks") if isinstance(r, dict) else (r[0] if isinstance(r, tuple) else r)
        for b in blocks or []:
            for w in b.get("words") or []:
                t = (w.get("text") or "").strip()
                if strip(t) == "jour.":
                    if FORCE:
                        w["text"] = "Jour."
                        w["conf"] = 96.0
                        for kk in ("flag_noguess", "low_conf", "crosscheck"):
                            w.pop(kk, None)
                        if b.get("text"):
                            b["text"] = b["text"].replace(t, "Jour.")
                    SEEN["word"] = dict(w)
        if FORCE and isinstance(r, dict):
            r["low_conf_words"] = [x for x in (r.get("low_conf_words") or [])
                                   if strip(str(x.get("text") if isinstance(x, dict) else x)) != "jour."]
        if isinstance(r, dict):
            SEEN["low"] = [x for x in (r.get("low_conf_words") or [])
                           if "jour" in strip(str(x.get("text") if isinstance(x, dict) else x))]
    except Exception as e:  # pragma: no cover
        SEEN["err"] = repr(e)
    return r


OE.ocr_page = spy
PT.ocr_page = spy if hasattr(PT, "ocr_page") else getattr(PT, "ocr_page", None)
dst = os.path.join(D, "fr_scan-vi.pdf")
rep = PT.translate_pdf_layout(sp, dst, mk_tr(), {"src_lang": "fr", "dst_lang": "vi", "overwrite": True,
                                                 "ocr_lang": "fra", "specialty": "medical"},
                              tesseract_cmd=os.environ.get("N17_TESS") or None)
out = fitz.open(dst)
p0 = out[0]
txt = " ".join(p0.get_text("text").split())
ann = [(a.type[1], fitz.Rect(a.rect), a.info.get("content") or "") for a in (p0.annots() or [])]
print("  requests:", len(CALLS), CALLS)
print("  word seen:", {k: SEEN.get("word", {}).get(k) for k in ("text", "conf", "flag_noguess", "box", "bbox")})
print("  low_conf jour:", SEEN.get("low"))
print("  text:", txt[:300])
print("  annots:", [(t, tuple(round(v) for v in r), c) for t, r, c in ann])
check("J1 trang OCR + dich (chu Viet tren file)", "triệu người" in txt or "trieu nguoi" in strip(txt), txt[:200])

w = SEEN.get("word")
# vi tri tu cuoi tren trang (pt): tu anh that, dong 2 o x 118..195 px, y 285..330 px (300 dpi)
jr = fitz.Rect(110 * 72 / 300, 280 * 72 / 300, 200 * 72 / 300, 335 * 72 / 300)
hl = [r for t, r, c in ann if t in ("Highlight", "Square") and r.intersects(jr) and "OCR" in c]  # vang vi OCR nghi ngo
notes = [c for t, r, c in ann if r.intersects(jr) and "OCR" in c]
read_as = (w or {}).get("text")
if read_as is None:
    check("J2 tu cuoi co duoc OCR doc (khong mat chu)", any(r.intersects(jr) for t, r, c in ann),
          "OCR khong thay tu cuoi va khong co vang -> MAT CHU khong danh dau")
elif read_as != "jour.":
    check(f"J2 tu cuoi doc thanh {read_as!r} (khac goc) -> CO vang tren file tai dung cho", bool(hl),
          str([(t, tuple(round(v) for v in r)) for t, r, c in ann]))
    check("J3 ghi chu vang neu dung chu bi nghi (C4)", any(read_as in c for c in notes), str(notes))
    check("J5 ghi chu KHONG noi sai 'da sua' (app khong tu sua chu OCR)",
          bool(notes) and not any(("đã sửa" in c) or ("corrected" in c) or ("corrigé" in c) for c in notes), str(notes))
else:
    print("SKIP-REASON J2/J3: Tesseract tren may nay doc DUNG 'jour.' -> khong co loi de to vang; chay N17_FORCE=1 hoac tren PC")
l1 = fitz.Rect(110 * 72 / 300, 215 * 72 / 300, 2400 * 72 / 300, 270 * 72 / 300)
cover1 = sum((r & l1).width for t, r, c in ann if t == "Highlight" and r.intersects(l1))
check("J4 dong 1 (doc dung) KHONG bi phu vang toan bo", cover1 < 0.8 * l1.width, f"phu {cover1:.0f}/{l1.width:.0f} pt")
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}  read_as={read_as!r} force={FORCE}")
sys.exit(1 if FAILS else 0)
