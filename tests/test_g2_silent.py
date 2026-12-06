"""G2/N15 (1.6.8): cac cho 'except: pass' trong pdf_translate KHONG con im lang: moi loi nho -> log E-INT-01 +
report['internal_errors'] + 1 dong canh bao cho nguoi dung; buoc don dep (quiet) chi log. Trang tot -> 0.
Goi HAM THAT translate_pdf_layout; loi duoc GAY CO Y bang cach lam 2 ham noi bo nem loi.

Chay:  python tests/test_g2_silent.py ; SD_SRC=<cay 1.6.7> python tests/test_g2_silent.py (phai FAIL)
"""
import os
import re
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(SRC, "tests"))
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import pdf_translate as PT  # noqa: E402

FAILS = []
N = [0]
TMP = _isolate.ROOT
OPTS = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200}


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class _T:
    def translate_paragraph(self, text, s, d, glossary=None, specialty="general"):
        return "Bản dịch: " + text

    translate_text = translate_paragraph


d = fitz.open()
for k in range(2):
    p = d.new_page()
    p.insert_textbox(fitz.Rect(50, 80, 560, 300), f"Page {k + 1}. The immune system protects the body against "
                     "infection. Lymphocytes recognise antigens and coordinate the response.", fontsize=10)
src = os.path.join(TMP, "g2_src.pdf")
d.save(src)

# 0) dem tinh: khong con 'except ...:' + 'pass' tran trong pdf_translate.py
code = open(PT.__file__, encoding="utf-8").read().split("\n")
bare = [i + 1 for i, ln in enumerate(code[:-1])
        if re.match(r"\s*except\b.*:\s*(#.*)?$", ln) and re.match(r"\s*pass\s*(#.*)?$", code[i + 1])]
check("S0 pdf_translate.py: 0 cho 'except: pass' im lang", not bare, f"{len(bare)} cho, vd dong {bare[:5]}")

# 1) trang tot -> 0 loi noi bo, 0 canh bao loi nho
rep = PT.translate_pdf_layout(src, os.path.join(TMP, "g2_ok.pdf"), _T(), dict(OPTS))
ws = " | ".join(rep.get("warnings") or [])
check("G1 trang tot: internal_errors rong + khong canh bao 'lỗi nhỏ'",
      "internal_errors" not in rep or rep["internal_errors"] == [], str(rep.get("internal_errors"))[:200])
check("G1b khong dong 'lỗi nhỏ bên trong'", "lỗi nhỏ bên trong" not in ws, ws[:200])

# 2) gay loi co y o 2 cho duoc bao ve (1 co report, 1 khong co report) -> dem dung + bao + ban dich van ra
_orig_afm, _orig_dpc = PT._apply_flag_marks, PT._digital_page_coverage


def _boom(*a, **k):
    raise RuntimeError("loi gay co y (test G2)")


PT._apply_flag_marks = _boom
PT._digital_page_coverage = _boom
try:
    out = os.path.join(TMP, "g2_bad.pdf")
    rep = PT.translate_pdf_layout(src, out, _T(), dict(OPTS))
finally:
    PT._apply_flag_marks, PT._digital_page_coverage = _orig_afm, _orig_dpc
ie = rep.get("internal_errors") or []
wh = sorted({r.get("where") for r in ie})
check("G2 loi co y duoc DEM (2 trang x 2 cho = 4)", len(ie) == 4, str(ie)[:300])
check("G3 ghi dung cho loi", wh == ["_translate_text_page_core", "apply_flag_marks"] or
      (len(wh) == 2 and "apply_flag_marks" in wh), wh)
check("G4 ghi dung trang (1 va 2)", sorted({r.get("page") for r in ie}) == [1, 2], str(ie)[:300])
ws = " | ".join(rep.get("warnings") or [])
check("G5 nguoi dung thay 1 dong 'App gặp 4 lỗi nhỏ ... trang: 1, 2'", "App gặp 4 lỗi nhỏ" in ws and "1, 2" in ws, ws[:300])
check("G6 ban dich van ra du (loi nho khong lam hong luot dich)",
      all("Bản dịch" in pg.get_text() for pg in fitz.open(out)), "")

# 3) luot sau sach lai (bo dem khong ro ri qua luot)
rep = PT.translate_pdf_layout(src, os.path.join(TMP, "g2_ok2.pdf"), _T(), dict(OPTS))
check("G7 luot sau: internal_errors rong lai", not rep.get("internal_errors"), str(rep.get("internal_errors"))[:200])
print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
