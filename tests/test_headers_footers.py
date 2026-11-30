"""fix45 digital_c: header/footer (dau trang / chan trang) PHAI duoc dich - ca
duong PDF co lop chu (digital) lan duong trang scan (anh -> OCR).

Quyet dinh user 2026-11-24 15:37: header/footer dich (khong giu tieng Anh nhu
VI-Translate); so trang giu nguyen la so, dung vi tri; bo cuc khong chong lan.

Chay: python tests/test_headers_footers.py  -> in "PASSED n/m".
Can tesseract (duong scan); thieu tesseract -> phan scan FAIL ro rang (khong
bo qua im lang).

HF-D1..D5 : digital (2 trang, header "Clinical Pharmacology | 143/144",
            footer "Chapter 4 Drug dosing | 57/58").
HF-S1..S5 : cung 2 trang do render thanh anh 300 dpi (PDF scan khong lop chu)
            -> OCR -> dich.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import shutil
import sys
import tempfile
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

RESULTS = []
W, H = 595, 842
HDR = ("Clinical Pharmacology", "Dược lý lâm sàng")
FTR = ("Chapter 4 Drug dosing", "Chương 4 Liều dùng thuốc")
PAGES = [("143", "57"), ("144", "58")]
BODY = (
    "Renal clearance of most hydrophilic antibiotics declines in proportion to the "
    "glomerular filtration rate, so the maintenance dose must be reduced in patients "
    "with chronic kidney disease and the interval extended when clearance is low."
)


def case(name):
    def deco(fn):
        try:
            fn()
            RESULTS.append((name, True, ""))
        except Exception:
            RESULTS.append((name, False, traceback.format_exc()))
        return fn

    return deco


class _HFTranslator:
    """Dich gia xac dinh: header/footer -> cau tieng Viet co dinh (de kiem
    tra dung chu), con lai -> 'Bản dịch: ...'. Luy thua (audit chay lai)."""

    offline_count = 0
    calls = []

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.calls.append(text)
        t = " ".join(text.split())
        if "Bản dịch" in t or "Dược lý" in t or "Chương" in t:
            return text
        low = t.lower()
        if "clinical" in low and "pharmacology" in low:
            return HDR[1]
        if "chapter" in low and "dosing" in low:
            return FTR[1]
        return "Bản dịch: " + t

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst)


def _build_digital(path):
    doc = fitz.open()
    for top, bottom in PAGES:
        pg = doc.new_page(width=W, height=H)
        pg.insert_text((72, 60), HDR[0], fontname="helv", fontsize=8)
        pg.insert_text((500, 60), top, fontname="helv", fontsize=8)
        pg.insert_text((72, 95), "4.2 Dosing in renal impairment", fontname="hebo", fontsize=14)
        pg.insert_textbox(fitz.Rect(72, 110, 523, 200), BODY, fontname="tiro", fontsize=10.5)
        pg.insert_textbox(fitz.Rect(72, 210, 523, 300), BODY, fontname="tiro", fontsize=10.5)
        pg.insert_text((72, 800), FTR[0], fontname="helv", fontsize=8)
        pg.insert_text((290, 800), bottom, fontname="helv", fontsize=8)
    doc.save(path)


def _build_scan(digital_path, path, dpi=300):
    src = fitz.open(digital_path)
    doc = fitz.open()
    for p in src:
        pix = p.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
        pg = doc.new_page(width=p.rect.width, height=p.rect.height)
        pg.insert_image(pg.rect, stream=pix.tobytes("png"))
    doc.save(path)


def _lines(page, clip=None):
    res = []
    for b in page.get_text("dict", clip=clip)["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"]).strip()
            if t:
                res.append((fitz.Rect(ln["bbox"]), t))
    return res


def _band_text(page, top):
    clip = fitz.Rect(0, 0, W, 0.1 * H) if top else fitz.Rect(0, 0.9 * H, W, H)
    return " ".join(t for _r, t in _lines(page, clip)), _lines(page, clip)


def _overlaps(page):
    ls = _lines(page)
    bad = []
    for i in range(len(ls)):
        for j in range(i + 1, len(ls)):
            a, b = ls[i][0], ls[j][0]
            inter = a & b
            if not inter.is_empty and inter.width > 0.5 and inter.height > 0.5:
                # 1 pt chong nhe giua dong ke nhau (leading) cho phep; chong that = >30% dong thap hon
                if inter.height > 0.3 * min(a.height, b.height):
                    bad.append((ls[i][1][:30], ls[j][1][:30]))
    return bad


def _num_kept(page, num, x0, y, tol):
    """So trang van la so, dung vi tri (x0, baseline ~ y) trong dung dai."""
    for r, t in _lines(page):
        if t == num and abs(r.x0 - x0) <= tol and r.y0 - tol <= y <= r.y1 + tol:
            return True
    return False


def _num_pixels_kept(src_page, out_page, x0, y):
    """Trang scan: so trang chi la so -> app GIU NGUYEN pixel goc (khong xoa,
    khong viet de). Kiem: vung so trang co muc, giong anh scan goc (MAD < 4/255; so khac 1 chu so cho MAD 7.4)
    va lop chu KHONG co chu khac (dich nham) de len vung do."""
    clip = fitz.Rect(x0 - 3, y - 10, x0 + 22, y + 4)
    a = src_page.get_pixmap(dpi=150, clip=clip, colorspace=fitz.csGRAY, alpha=False).samples
    b = out_page.get_pixmap(dpi=150, clip=clip, colorspace=fitz.csGRAY, alpha=False).samples
    if len(a) != len(b) or not a:
        return False, "kich thuoc khac"
    ink = sum(1 for v in a if v < 128)
    mad = sum(abs(p - q) for p, q in zip(a, b)) / len(a)
    other = [t for r, t in _lines(out_page, clip) if not t.isdigit()]
    return (ink > 10 and mad < 4 and not other), f"ink={ink} mad={mad:.1f} other={other}"


_TMP = tempfile.mkdtemp(prefix="sd_hf_")
_DIG = os.path.join(_TMP, "digital.pdf")
_DIG_OUT = os.path.join(_TMP, "digital_vi.pdf")
_SCAN = os.path.join(_TMP, "scan.pdf")
_SCAN_OUT = os.path.join(_TMP, "scan_vi.pdf")
_build_digital(_DIG)
_build_scan(_DIG, _SCAN)
_OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
_d_rep = P.translate_pdf_layout(_DIG, _DIG_OUT, _HFTranslator(), dict(_OPTS))
_TESS = shutil.which("tesseract")
_s_rep = None
_s_err = None
try:
    if not _TESS:
        raise RuntimeError("khong tim thay tesseract (duong scan can OCR)")
    _s_rep = P.translate_pdf_layout(_SCAN, _SCAN_OUT, _HFTranslator(), dict(_OPTS), tesseract_cmd=_TESS)
except Exception as e:  # noqa: BLE001 - bao FAIL ro rang o cac case S
    _s_err = e


def _checks(prefix, out_path, tol, rep_getter, src_path=None):
    @case(f"{prefix}1_header_translated_and_english_gone")
    def _h():
        rep_getter()
        o = fitz.open(out_path)
        for pno in range(len(PAGES)):
            txt, _ = _band_text(o[pno], True)
            assert HDR[1] in " ".join(txt.split()), (pno, txt)
            assert "Clinical" not in txt and "Pharmacology" not in txt, (pno, txt)

    @case(f"{prefix}2_footer_translated_and_english_gone")
    def _f():
        rep_getter()
        o = fitz.open(out_path)
        for pno in range(len(PAGES)):
            txt, _ = _band_text(o[pno], False)
            assert FTR[1] in " ".join(txt.split()), (pno, txt)
            assert "Chapter" not in txt and "dosing" not in txt, (pno, txt)

    @case(f"{prefix}3_page_numbers_stay_numbers_at_same_place")
    def _n():
        rep_getter()
        o = fitz.open(out_path)
        s = fitz.open(src_path) if src_path else None
        for pno, (top, bottom) in enumerate(PAGES):
            if s is None:
                assert _num_kept(o[pno], top, 500, 57, tol), (pno, _band_text(o[pno], True)[1])
                assert _num_kept(o[pno], bottom, 290, 797, tol), (pno, _band_text(o[pno], False)[1])
            else:
                # Scan: so trang khong can dich -> giu pixel goc (khong co lop chu)
                for x0, y in ((500, 60), (290, 800)):
                    ok, info = _num_pixels_kept(s[pno], o[pno], x0, y)
                    assert ok, (pno, x0, y, info)

    @case(f"{prefix}4_header_footer_stay_in_their_band_no_overlap")
    def _o():
        rep_getter()
        o = fitz.open(out_path)
        for pno in range(len(PAGES)):
            for r, t in _lines(o[pno]):
                if HDR[1].split()[0] in t:
                    assert r.y1 <= 80, (pno, t, r)  # tieu de bat dau ~y82
                if FTR[1].split()[0] in t:
                    assert r.y0 >= 0.9 * H, (pno, t, r)
            bad = _overlaps(o[pno])
            assert not bad, (pno, bad)

    @case(f"{prefix}5_body_translated_too")
    def _b():
        rep_getter()
        o = fitz.open(out_path)
        for pno in range(len(PAGES)):
            assert "Bản dịch" in o[pno].get_text(), pno


def _dig():
    return _d_rep


def _scan():
    if _s_err is not None:
        raise _s_err
    return _s_rep


_checks("HF-D", _DIG_OUT, 2.0, _dig)
_checks("HF-S", _SCAN_OUT, 6.0, _scan, _SCAN)

passed = sum(ok for _n, ok, _e in RESULTS)
for n, ok, err in RESULTS:
    print(("PASS " if ok else "FAIL ") + n)
    if not ok:
        print(err)
print(f"PASSED {passed}/{len(RESULTS)}")
if os.environ.get("SD_HF_KEEP"):
    print("files:", _TMP)
else:
    shutil.rmtree(_TMP, ignore_errors=True)
sys.exit(0 if passed == len(RESULTS) else 1)
