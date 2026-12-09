"""1.6.8 A5/N9: ghi chu vang "giu nguyen ban goc (chua dich)" khong duoc nam tren chu DA DICH.
Ca that (FIXF10 G4 p3): doan bi kiem tra loai -> tach cau -> 1 cau giu goc, cac cau khac da dich;
1.6.7 danh dau CA DOAN "kept" (ghi chu sai tren ~181 tu da dich) + INV-05 loang vang moi dong.
Goi HAM THAT translate_pdf_layout (mac dinh). May dich gia chi mo phong buoc tach cau cua Translator
(_translate_rejected_split tra (ban dich, [cau giu goc])) - dung hop dong cua translator.py.

Chay:  python tests/test_a5_kept_note.py
       SD_SRC=/duong/dan/cay_1.6.7 python tests/test_a5_kept_note.py   (phai FAIL)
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
BAD = "Plasma levels reached 17.5 units in the second week of treatment."
PARA = ("The infant was admitted with fever and cough for several days. " + BAD +
        " Cultures of blood and urine were negative for bacteria at that time. "
        "He was treated with antibiotics and recovered well over the following month.")


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


class _Rej:
    """Doan co cau so lieu -> kiem tra loai ca doan; tach cau: cau so lieu giu goc, cau khac dich."""
    def _is_content_reject(self, e):
        return True

    def _split_allowed(self):
        return True

    def _tr(self, c):
        return "Bản dịch tiếng Việt của câu số " + str(len(c)) + " gồm nhiều chữ khác nhau."

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if "17.5" in text and len(text) > len(BAD) + 5:
            raise RuntimeError("so lieu lech")
        return self._tr(text)

    translate_text = translate_paragraph

    def _translate_rejected_split(self, para, src, dst, glossary, specialty, e):
        parts = re.split(r"(?<=\.)\s+", para.strip())
        outs, kept = [], []
        for c in parts:
            if "17.5" in c:
                kept.append((c, "num"))
                outs.append(c)
            else:
                outs.append(self._tr(c))
        return " ".join(outs), kept


src = os.path.join(TMP, "a5_src.pdf")
d = fitz.open()
p = d.new_page()
p.insert_textbox(fitz.Rect(60, 80, 540, 300), PARA, fontsize=10)
d.save(src)
out = os.path.join(TMP, "a5_out.pdf")
rep = PT.translate_pdf_layout(src, out, _Rej(), dict(OPTS))
pg = fitz.open(out)[0]
anns = [(a.rect, a.info.get("content", "")) for a in (pg.annots() or [])]
txt = pg.get_text()
check("K0 cau giu goc van con nguyen van tren trang dich", " ".join(BAD.split()) in " ".join(txt.split()), txt[:200])
# 1.6.8.2 N4: dem tren chu DA GOP khoang trang (nhu K0): tren Windows phong khac -> xuong dong roi vao giua
# "Bản dịch\ntiếng Việt" (log PC 2026-12-09: 2 cau dem duoc + 1 cau bi ngat dong) -> test cu dem sai, khong phai mat chu.
check("K0b cac cau khac da dich", " ".join(txt.split()).count("Bản dịch tiếng Việt") >= 3, txt[:200])


def _under(rect):
    return pg.get_textbox(rect + (-0.5, -0.5, 0.5, 0.5))


kept_notes = [(r, c) for r, c in anns if "chưa dịch" in c]
check("K1 co it nhat 1 ghi chu 'chua dich'", bool(kept_notes), anns)
bad = [(r, c) for r, c in kept_notes if "Bản dịch tiếng Việt" in _under(r) and "một phần" not in c]
check("K2 KHONG co ghi chu 'giu nguyen ban goc (chua dich)' nam tren chu DA DICH",
      not bad, [(_under(r)[:60], c[:50]) for r, c in bad])
hit = [(r, c) for r, c in kept_notes if "17.5" in _under(r)]
check("K3 cau giu goc (17.5 units) co ghi chu 'chua dich' dung cho", bool(hit), [(_under(r)[:60], c) for r, c in kept_notes])
yel_tr = [r for r, c in anns if "Bản dịch tiếng Việt" in _under(r) and "17.5" not in _under(r)]
check("K4 cac dong chi co chu da dich khong bi vang (khong loang INV-05)", not yel_tr,
      [(_under(r)[:50]) for r in yel_tr])

# Du phong: khong tim thay cau tren trang da ve -> ca khoi, ghi chu "mot phan" (van vang, khong im lang)
if hasattr(PT, "_kept_sentence_rects"):
    _o = PT._kept_sentence_rects
    PT._kept_sentence_rects = lambda *a, **k: []
    out2 = os.path.join(TMP, "a5_out2.pdf")
    PT.translate_pdf_layout(src, out2, _Rej(), dict(OPTS))
    PT._kept_sentence_rects = _o
    pg2 = fitz.open(out2)[0]
    c2 = [a.info.get("content", "") for a in (pg2.annots() or [])]
    check("K5 tim khong ra cau -> ca khoi vang voi ghi chu 'mot phan ... chua dich'",
          any("một phần" in c for c in c2), c2)
else:
    check("K5 tim khong ra cau -> ca khoi vang voi ghi chu 'mot phan ... chua dich'", False, "khong co ham")

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
