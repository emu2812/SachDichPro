"""PMT-7 LIG-1 (1.6.8): chu ghep ﬁ/ﬂ/ﬀ/ﬃ/ﬄ phai tach thanh chu thuong TRUOC khi dich (that: b02_p291 /
G1 p10 'inﬂuencing'), KHONG dung NFKC (giu ², ³, ⁺, µ). Goi HAM THAT extract_blocks + translate_pdf_layout.

Chay:  python tests/test_lig1.py
       SD_SRC=/duong/dan/cay_1.6.7 python tests/test_lig1.py   (phai FAIL)
"""
import os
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
_DV = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf")
            if os.path.isfile(f)), None)


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


S = "Factors in\ufb02uencing \ufb01brosis and e\ufb00ector cells: 10\u00b2 cells/mm\u00b3, CD4\u207a, 5 \u00b5g."
d = fitz.open()
p = d.new_page()
p.insert_font(fontname="dv", fontfile=_DV)
p.insert_textbox(fitz.Rect(50, 80, 560, 160), S, fontsize=10, fontname="dv")
src = os.path.join(TMP, "lig_src.pdf")
d.save(src)
raw = fitz.open(src)[0].get_text()
check("L0 file thu co chu ghep that trong lop chu", "\ufb02" in raw and "\ufb01" in raw, raw)
t = " ".join(b["text"] for b in PT.extract_blocks(fitz.open(src)[0]))
check("L1 'inﬂuencing' -> 'influencing'", "influencing" in t and "\ufb02" not in t, t)
check("L2 'ﬁbrosis' -> 'fibrosis', 'eﬀector' -> 'effector'", "fibrosis" in t and "effector" in t, t)
check("L3 KHONG NFKC: giu 10², mm³, CD4⁺, µ", all(x in t for x in ("10\u00b2", "mm\u00b3", "CD4\u207a", "\u00b5g")), t)
sent = []


class _T:
    def translate_paragraph(self, text, s, dd, glossary=None, specialty="general"):
        sent.append(text)
        return "Bản dịch: " + text

    translate_text = translate_paragraph


PT.translate_pdf_layout(src, os.path.join(TMP, "lig_out.pdf"), _T(),
                        {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200})
check("L4 cau gui di dich khong con chu ghep", sent and not any("\ufb00" <= c <= "\ufb06" for x in sent for c in x), sent)
print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
