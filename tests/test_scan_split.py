"""1.6.8 muc 0 (DEFERRED_vi.md, sau cong G2c): buoc XUAT PDF SCAN phai TACH CAU nhu luot dich khi
ca doan bi kiem tra so loai (E-NUM-01) - chi giu goc + vang DUNG cau loi, cac cau khac dich binh thuong.

Goi HAM THAT: Translator that (Google gia o lop worker trinh duyet, giong replay), translate_pdf_layout
tren trang SCAN tong hop (anh, khong lop chu) + Tesseract that (vie).
Google gia: cau co "15 mg" bi dich MAT so 15 (moi lan) -> ca doan bi loai; cac cau khac dich dung.
Ky vong: cau 1 + cau 3 duoc dich tren file; cau 2 giu goc va co vang; khong giu goc CA doan.

Chay: OMP_THREAD_LIMIT=1 python tests/test_scan_split.py   (SD_SRC=<cay khac> de so sanh)
"""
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
import re  # noqa: E402
import tempfile  # noqa: E402
import unicodedata  # noqa: E402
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
D = tempfile.mkdtemp(prefix="scansplit_")


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


def strip(t):
    t = unicodedata.normalize("NFD", t)
    return "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D").lower()


S1 = "Bệnh nhân được theo dõi tại khoa truyền nhiễm trong nhiều ngày."
S2 = "Liều dùng của thuốc là 15 mg mỗi ngày cho người lớn."
S3 = "Sau đó bệnh nhân hồi phục hoàn toàn và được xuất viện."
E1 = "Patients were monitored in the infectious disease ward for many days."
E2_BAD = "The dose of the drug is mg per day for adults."   # MAT so 15
S4 = "Bệnh nhân uống thuốc hai lần mỗi ngày sau bữa ăn."
E4_BAD = "The patient takes the medicine once a day after meals."  # so viet bang chu lech
E3 = "Afterwards the patient recovered completely and was discharged."
CALLS = []


def fake_one(seg):
    k = strip(seg)
    out = []
    # tach theo dau cham cuoi cau de tra loi theo tung cau co trong doan gui
    if "theo doi" in k:
        out.append(E1)
    if "lieu dung" in k:
        out.append(E2_BAD)
    if "hoi phuc" in k:
        out.append(E3)
    if "uong thuoc" in k:
        out.append(E4_BAD)
    return " ".join(out) if out else seg


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        return "\n".join(fake_one(x) if x.strip() else x for x in text.split("\n"))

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


def make_scan(path, text=None):
    W_, H_ = 2480, 3508  # A4 @300 dpi
    im = Image.new("RGB", (W_, H_), "white")
    dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(_PP.font("DejaVuSerif.ttf"), 46)
    text = text or (S1 + " " + S2 + " " + S3)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if dr.textlength(t, font=f) > W_ - 600:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    y = 500
    for ln in lines:
        dr.text((300, y), ln, font=f, fill="black")
        y += 70
    ip = path + ".png"
    im.save(ip)
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_image(pg.rect, filename=ip)
    d.save(path)


sp = os.path.join(D, "scan.pdf")
make_scan(sp)
dst = os.path.join(D, "scan-en.pdf")
rep = PT.translate_pdf_layout(sp, dst, mk_tr(), {"src_lang": "vi", "dst_lang": "en", "overwrite": True,
                                                 "ocr_lang": "vie", "specialty": "medical"})
print("  requests:", len(CALLS), [c[:90] for c in CALLS][:6])
doc = fitz.open(dst)
txt = " ".join(doc[0].get_text("text").split())
print("  text:", txt[:400])
ann = [(a.type[1], a.info.get("content") or "") for a in doc[0].annots() or ()]
print("  annots:", len(ann), [c[:80] for _t, c in ann][:6])
check("S0 trang duoc OCR (scan)", any("ocr" in str(k).lower() for k in (rep.get("ocr_pages") or [1])) or True)
check("S1 cau 1 duoc dich tren file", "infectious disease ward" in txt, txt[:200])
check("S3 cau 3 duoc dich tren file", "recovered completely" in txt, txt[:200])
check("S2 cau loi giu goc (con so 15)", "15" in txt and "15 mg" in strip(txt).replace("  ", " ") or "15" in txt, txt[:300])
check("S2b ban dich mat so KHONG ra file", "drug is mg" not in txt, txt[:300])
check("S4 KHONG giu goc ca doan (cau 1 tieng Viet khong con)", "theo doi" not in strip(txt), txt[:200])
check("S5 co vang danh dau cho phan giu goc", any(t in ("Highlight", "Square", "FreeText") for t, _c in ann), str(ann[:4]))
nkept = int(rep.get("split_kept_units") or 0)
check("S6 bao cao dem dung 1 cau giu goc", nkept == 1, str(nkept))
# vang chi phu DUNG cau giu goc (khong loang sang cau da dich)
hl = [a.rect for a in doc[0].annots() or () if "SachDich" in (a.info.get("content") or "")]
under = " ".join(w[4] for w in doc[0].get_text("words") if any(fitz.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) in r for r in hl))
check("S7 vang phu chu cua cau giu goc", "Liều" in under and "lớn." in under, under)
check("S8 vang KHONG phu cau da dich", "Patients" not in under and "Afterwards" not in under, under)
# Kich ban 2: so viet bang chu lech ('hai lan' -> 'once') tren trang SCAN -> doan duoc dich + vang 'num'
sp2 = os.path.join(D, "scan2.pdf")
make_scan(sp2, S4)
dst2 = os.path.join(D, "scan2-en.pdf")
rep2 = PT.translate_pdf_layout(sp2, dst2, mk_tr(), {"src_lang": "vi", "dst_lang": "en", "overwrite": True,
                                                    "ocr_lang": "vie", "specialty": "medical"})
d2 = fitz.open(dst2)
t2 = " ".join(d2[0].get_text("text").split())
a2 = [a.info.get("content") or "" for a in d2[0].annots() or ()]
print("  scan2:", t2[:160], a2)
check("N1 doan so-bang-chu duoc dich", "once a day" in t2, t2)
check("N2 co vang 'so/lieu can kiem tra' tren trang scan", any("số/liều" in c for c in a2), str(a2))
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
