"""1.6.8 C4: ghi chu vang tren trang scan phai NOI RO chu goc nao bi nghi (va cach doc khac neu co).
De xuat (De_xuat_moi_sau_167.md C4): "Nghi chu goc: 'chan' (bo doc khac doc 'chan')". CHI thong tin,
KHONG doi chu: anh trang dich (khong ve chu thich) phai giong het khi tat C4.

Phan 1 (nhanh, ham that _fl_line qua translate_pdf_layout tren trang scan tong hop + Tesseract that).
Phan 2 (trang scan that G5 p1 cua nguoi dung, ~3 phut tren VM): moi ghi chu 'Nghi chu goc' chi ra chu
CO TRONG dong OCR cua trang; dem so ghi chu co ten chu.

Chay:  OMP_THREAD_LIMIT=1 python tests/test_c4_doubt_note.py
       SD_SRC=~/workspace/SachDichPro-168/base167 ... (1.6.7: phai FAIL - khong ghi chu nao co ten chu)
       C4_REAL=0 de bo phan 2.
"""
import os
import re
import sys
import tempfile
import unicodedata

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

FAILS, N = [], [0]
D = tempfile.mkdtemp(prefix="c4_")
REAL = os.environ.get("C4_IMG") or "/home/hatch/workspace/SachDichPro-168/lens_pc/G5_p01.jpg"


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


def strip(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn") \
        .replace("đ", "d").replace("Đ", "D")


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return "EN " + strip(t)

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return "EN " + strip(t)


def notes(path):
    out = []
    d = fitz.open(path)
    for p in d:
        for a in p.annots() or ():
            out.append((p.number, a.info.get("content") or ""))
    return out


def scan_pdf(img_path, dst):
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_image(pg.rect, filename=img_path)
    d.save(dst)


def run(src_pdf, tag):
    dst = os.path.join(D, tag + "-en.pdf")
    rep = PT.translate_pdf_layout(src_pdf, dst, Tr(), {"src_lang": "vi", "dst_lang": "en", "overwrite": True,
                                                       "ocr_lang": "vie", "specialty": "medical"})
    return dst, rep


# ---- Phan 0: ham _doubt_note (chi co tren cay moi) ----
dn = getattr(PT, "_doubt_note", None)
check("C4-0 co ham _doubt_note", dn is not None)
if dn:
    s = dn([{"text": "chần", "crosscheck": ("chần", "chẩn")}, {"text": "đề", "flag_noguess": "để"},
            {"text": "x", "crosscheck": ("(dong bi sot)", "x")}])
    check("C4-0a ten chu + cach doc khac", "'chần'" in s and "'chẩn'" in s and "'để'" in s, s)
    check("C4-0b khong dua nhan noi bo '(dong bi sot)'", "dong bi sot" not in s, s)
    check("C4-0c khong co chu -> chuoi rong", dn([]) == "")
    many = dn([{"text": f"w{i}"} for i in range(9)])
    check("C4-0d gioi han 5 chu + dem phan con lai", "w4" in many and "w5" not in many and "4 chữ khác" in many, many)

# ---- Phan 2: trang scan that ----
if os.environ.get("C4_REAL", "1") != "0" and os.path.exists(REAL):
    sp = os.path.join(D, "g5p1.pdf")
    scan_pdf(REAL, sp)
    dst, rep = run(sp, "g5p1")
    ns = notes(dst)
    ocr_notes = [c for _p, c in ns if "OCR" in c]
    named = [c for c in ocr_notes if "Nghi chữ gốc:" in c]
    print(f"  ghi chu OCR: {len(ocr_notes)}, co ten chu: {len(named)}")
    for c in named[:8]:
        print("   ", c[:200])
    check("C4-2a trang that: co ghi chu OCR", len(ocr_notes) > 0)
    check("C4-2b trang that: co ghi chu noi ro chu bi nghi", len(named) > 0, f"{len(named)}/{len(ocr_notes)}")
    # moi chu duoc neu phai co trong chinh dong OCR da to vang (khong bia chu)
    fl_txt = " ".join(str(t) for (_p, t, _w) in (rep.get("_flag_lines") or ()))
    named_words = []
    for c in named:
        seg = c.split("Nghi chữ gốc:", 1)[1]
        named_words += re.findall(r"(?:^ |; )'([^']+)'", seg)
    missing = [w for w in named_words if w not in fl_txt]
    print(f"  so chu duoc neu: {len(named_words)}, khong co trong dong vang: {len(missing)} {missing[:5]}")
    check("C4-2g chu duoc neu co trong dong OCR da vang", named_words and not missing, missing[:5])
    check("C4-2h moi ghi chu chi 1 lan 'Nghi chu goc'", all(c.count("Nghi chữ gốc:") == 1 for c in named))
    check("C4-2c moi ghi chu co it nhat 1 ten chu", all(re.search(r"'[^']+'", c.split("Nghi chữ gốc:", 1)[1]) for c in named))
    # anh trang (khong chu thich) giong het ban tat C4 -> khong doi chu
    if dn:
        orig = PT._doubt_note
        PT._doubt_note = lambda ws: ""
        try:
            dst0, _r0 = run(sp, "g5p1_off")
        finally:
            PT._doubt_note = orig
        a = fitz.open(dst)[0].get_pixmap(dpi=60, annots=False).samples
        b = fitz.open(dst0)[0].get_pixmap(dpi=60, annots=False).samples
        check("C4-2d anh trang dich giong het khi tat C4 (chi them ghi chu)", a == b)
        n_on = len(ns)
        n_off = len(notes(dst0))
        check("C4-2e so danh dau vang khong doi", n_on == n_off, f"{n_on} vs {n_off}")
        txt_on = fitz.open(dst)[0].get_text()
        txt_off = fitz.open(dst0)[0].get_text()
        check("C4-2f chu trang dich giong het", txt_on == txt_off)
else:
    print("[SKIP] phan 2 (trang that)")

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
