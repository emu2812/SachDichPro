"""KS-7 (1.6.8): chu vao vung bang = chu ra o + chu ngoai o. Span cua khoi bang KHONG vao o nao
-> giu nguyen goc + VANG + canh bao (truoc: giu goc im lang). Duong that translate_pdf_layout.
  K1 bang binh thuong -> 0 span mo coi, 0 canh bao ks7.
  K2 khoi vat qua mep duoi bang (dong 2 ngoai o) -> dong do: chu goc con nguyen tren trang, nam duoi vang,
     co canh bao; dong trong o duoc dich.
Chay: OMP_THREAD_LIMIT=1 python tests/test_ks7_table_orphan.py ; KS7_TREE=<cay 1.6.7> -> K2 phai FAIL.
"""
import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("KS7_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:300]}")


class FakeT:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return "Dịch " + text

    def translate_text(self, *a, **k):
        return self.translate_paragraph(*a, **k)


def _pdf(straddle):
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    x0, y0, cw, rh = 80, 100, 200, 30
    for r in range(4):
        for c in range(2):
            pg.draw_rect(fitz.Rect(x0 + c * cw, y0 + r * rh, x0 + (c + 1) * cw, y0 + (r + 1) * rh), width=0.8)
    vals = [("Drug", "Dose"), ("Metformin", "850 mg"), ("Insulin", "10 units"), ("Aspirin", "75 mg")]
    for r, (a, b) in enumerate(vals):
        pg.insert_text((x0 + 6, y0 + r * rh + 19), a, fontsize=10, fontfile=FONT, fontname="dv")
        if straddle and r == 3:
            # 1 dong lien: o cuoi "75 mg" + ngay sat ben phai NGOAI mep bang "Orphanword" (cung khoi/dong)
            pg.insert_text((x0 + 2 * cw - 34, y0 + r * rh + 19), "75 mg", fontsize=10, fontfile=FONT, fontname="dv")
            pg.insert_text((x0 + 2 * cw + 3, y0 + r * rh + 19), "Orphanword", fontsize=10, fontname="helv")
        else:
            pg.insert_text((x0 + cw + 6, y0 + r * rh + 19), b, fontsize=10, fontfile=FONT, fontname="dv")
    pg.insert_textbox(fitz.Rect(80, 400, 500, 460), "Table 1 lists common drugs used in clinical practice today.",
                      fontsize=10, fontfile=FONT, fontname="dv")
    td = tempfile.mkdtemp()
    p = os.path.join(td, "t.pdf")
    d.save(p)
    return p, td


def _run(straddle):
    src, td = _pdf(straddle)
    sp = fitz.open(src)[0]
    blocks = P.extract_blocks(sp) if hasattr(P, "extract_blocks") else []
    dst = os.path.join(td, "o.pdf")
    rep = P.translate_pdf_layout(src, dst, FakeT(), {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                                     "glossary": {}})
    o = fitz.open(dst)[0]
    return rep, o, blocks


def main():
    rep, o, _b = _run(False)
    w = [x for x in rep.get("warnings", []) if "không xếp được vào ô" in x]
    check("K1 bang binh thuong -> 0 span mo coi", not rep.get("table_orphan_spans") and not w, (rep.get("table_orphan_spans"), w))
    rep, o, blocks = _run(True)
    same = [b for b in blocks if "75" in b["text"] and "Orphanword" in b["text"]]
    check("K2a (dieu kien thu) '75 mg' + 'Orphanword' cung 1 khoi", bool(same), [b["text"] for b in blocks])
    ow = [fitz.Rect(x[:4]) for x in o.get_text("words") if x[4] == "Orphanword"]
    hl = [fitz.Rect(a.rect) for a in (o.annots() or []) if a.type[1] in ("Highlight", "Square")]
    check("K2b chu goc ngoai o con nguyen tren trang (khong mat chu)", bool(ow), o.get_text()[:300])
    check("K2c chu ngoai o nam duoi vang", bool(ow) and all(any((h & r).get_area() >= 0.5 * r.get_area() for h in hl) for r in ow),
          (ow, hl))
    w = [x for x in rep.get("warnings", []) if "không xếp được vào ô" in x]
    check("K2d co canh bao ks7", bool(w), rep.get("warnings"))
    print(f"\nPASSED {PASSED}, FAILED {len(FAILS)}")
    sys.exit(1 if FAILS else 0)


main()
