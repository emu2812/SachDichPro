"""V168-NEXT-8 B1: cau CAT QUA TRANG (ca that Chapel & Haeney tr.123->124 'of self-reactive...', 126->127, 132->133).
Duong goi THAT translate_pdf_layout, PDF 2 trang. Can: (X1) cau vat trang duoc gui DICH 1 LAN (A + dau B);
(X2) moi tu cua ban dich xuat hien DUNG 1 lan tren 2 trang (khong lap, khong mat); (X3) so 37 o lai trang 2;
(X4) doi chung: trang 2 mo dau cau MOI (chu hoa) -> khong noi.  SD_SRC=<cay src168n7> -> X1 phai FAIL.
V168-NEXT-8b (PC B1 Chapel tr.129/131: khoi B trang sau khong dich duoc -> nua cau cua A MAT): ca cau vat nam o khoi A
(trang 1); X3 = so 37 dung 1 lan; X5 = khoi B hong -> KHONG mat tu nao cua A, B giu goc + vang. SD_SRC=<tree10g> -> X5 FAIL."""
import os, sys, re
SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC + "/tests"); sys.path.insert(0, SRC)
import _isolate, fitz, warnings; warnings.filterwarnings("ignore")
from app import pdf_translate as PT
TMP = _isolate.ROOT
F = []
def ck(n, c, i=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{i}]")); c or F.append(n)
P1 = ("Autoimmune disease results when tolerance to self antigens breaks down. In many patients the immune "
      "response is directed against a single organ, and the resulting damage depends on the activation")
P2_LOW = ("of self-reactive T cells in 37 patients, which recruit macrophages to the tissue. Later studies "
          "confirmed this finding in larger groups of patients with thyroid disease.")
P2_UP = ("Self-reactive T cells were found in 37 patients and recruit macrophages to the tissue. Later studies "
         "confirmed this finding in larger groups of patients with thyroid disease.")
class Tr:
    def __init__(self, bad=None): self.q = []; self.bad = bad
    def translate_paragraph(self, t, s, d, glossary=None, specialty="general"):
        self.q.append(t)
        if self.bad and self.bad in t:
            raise RuntimeError("gia lap: dich vu tu choi doan nay")
        return re.sub(r"[A-Za-z][A-Za-z-]*", lambda m: "v" + m.group(0).lower(), t)
    def translate_text(self, t, s, d, glossary=None, specialty="general", progress=None): return self.translate_paragraph(t, s, d)
def run(p2, tag, bad=None):
    pdf = os.path.join(TMP, f"xp{tag}.pdf"); d = fitz.open()
    for txt, y0 in ((P1, 620), (p2, 72)):
        pg = d.new_page(); pg.insert_textbox(fitz.Rect(72, y0, 520, y0 + 140), txt, fontsize=11, fontname="tiro")
    d.save(pdf); d.close()
    out = os.path.join(TMP, f"xp{tag}_vi.pdf"); tr = Tr(bad)
    rep = PT.translate_pdf_layout(pdf, out, tr, {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}}, None)
    o = fitz.open(out); t1, t2 = o[0].get_text("text"), o[1].get_text("text")
    return rep, tr, t1, t2
rep, tr, t1, t2 = run(P2_LOW, "low")
ck("X1 cau vat trang gui 1 lan", any("activation of self-reactive" in q for q in tr.q), tr.q)
words = re.findall(r"v[a-z-]+", (P1 + " " + P2_LOW).lower().replace(" ", " v").join(["", ""]))
src_w = ["v" + w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]*", P1 + " " + P2_LOW)]
out_w = re.findall(r"v[a-z-]+", re.sub(r"-\n", "", (t1 + " " + t2).replace("\n", " ")))
from collections import Counter
ck("X2 moi tu dung 1 lan (khong lap/mat)", Counter(src_w) == Counter(out_w), (Counter(src_w) - Counter(out_w), Counter(out_w) - Counter(src_w)))
ck("X3 so 37 dung 1 lan tren 2 trang", (t1 + t2).count("37") == 1, (t1[-200:], t2[:200]))
ck("X3b xpage_join=1, used=1", rep.get("xpage_join") == 1 and rep.get("xpage_used") == 1, (rep.get("xpage_join"), rep.get("xpage_used")))
rep, tr, t1, t2 = run(P2_UP, "up")
ck("X4 doi chung: cau moi -> khong noi", not rep.get("xpage_join") and not any("activation Self" in q for q in tr.q), tr.q)
rep, tr, t1, t2 = run(P2_LOW, "bad", bad="Later studies")
_o1 = re.sub(r"-\n", "", (t1 + " " + t2).replace("\n", " "))
_miss = [w for w in ["v" + w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]*", P1)] if w not in _o1.split() and w not in _o1]
ck("X5 khoi B trang 2 hong -> moi tu cua A (trang 1) van co, khong mat", not _miss, _miss)
ck("X5b khoi B giu nguyen goc (tieng Anh) o trang 2", "Later studies" in t2, t2[:300])
o = fitz.open(os.path.join(TMP, "xpbad_vi.pdf"))
ck("X5c trang 2 co vang (lap/giu goc)", any(True for _a in o[1].annots()) or bool(rep.get("xpage_rest_failed")), rep.get("xpage_rest_failed"))
print(f"TONG | FAIL {len(F)}"); sys.exit(1 if F else 0)
