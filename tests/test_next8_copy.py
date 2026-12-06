"""V168-NEXT-8 B2: 'tu giu nguyen bi may dich lam mat chu' (NEXT-7 d, ca that G2 p6: Lens doc DUNG 'neuramini-dase',
Google tra 'neuramin-dase.') - truoc chi trang SCAN co kiem. Nay them trang PDF CHU va Office (Word).
Duong goi THAT: translate_pdf_layout / translate_docx voi bo dich gia tra ban dich mat chu 'i'.
Chay: python tests/test_next8_copy.py ; SD_SRC=<cay src168n7> ... (phai FAIL C1, C3)"""
import os, sys
SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC + "/tests"); sys.path.insert(0, SRC)
import _isolate, fitz, warnings; warnings.filterwarnings("ignore")
from app import pdf_translate as PT
TMP = _isolate.ROOT
F = []
def ck(n, c, i=""):
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  [{i}]")); c or F.append(n)

SRC_TXT = "The enzyme neuramini-dase cleaves sialic acid residues from the glycoproteins of the cell membrane."
class Tr:
    def __init__(self, bad): self.bad = bad
    def translate_paragraph(self, t, s, d, glossary=None, specialty="general"):
        w = "neuramin-dase" if self.bad else "neuramini-dase"
        return f"Enzym {w} cắt các gốc axit sialic khỏi glycoprotein của màng tế bào." if "neuramini" in t else t
    def translate_text(self, t, s, d, glossary=None, specialty="general", progress=None): return self.translate_paragraph(t, s, d)

def run_pdf(bad):
    pdf = os.path.join(TMP, f"cp{bad}.pdf"); d = fitz.open(); p = d.new_page()
    p.insert_textbox(fitz.Rect(72, 100, 520, 200), SRC_TXT, fontsize=11); d.save(pdf); d.close()
    out = os.path.join(TMP, f"cp{bad}_vi.pdf")
    rep = PT.translate_pdf_layout(pdf, out, Tr(bad), {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}}, None)
    annots = [a.info.get("content", "") for a in fitz.open(out)[0].annots()] if os.path.exists(out) else []
    return rep, annots

rep, ann = run_pdf(True)
ck("C1 PDF chu: ban dich mat chu -> dem copy_lost", rep.get("copy_lost_flagged", 0) >= 1, rep.get("copy_lost_flagged"))
ck("C2 PDF chu: co ghi chu vang 'mất chữ'", any("mất chữ" in a for a in ann), ann)
rep0, ann0 = run_pdf(False)
ck("C2b doi chung: ban dich giu dung chu -> 0 co", not rep0.get("copy_lost_flagged") and not any("mất chữ" in a for a in ann0), (rep0.get("copy_lost_flagged"), ann0))

try:
    import docx
    from app import office
    def run_docx(bad):
        p = os.path.join(TMP, f"cp{bad}.docx"); doc = docx.Document(); doc.add_paragraph(SRC_TXT); doc.save(p)
        o = os.path.join(TMP, f"cp{bad}_vi.docx")
        rep = office.translate_office(p, o, Tr(bad), {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}})
        hl = [r.text for para in docx.Document(o).paragraphs for r in para.runs if r.font.highlight_color is not None]
        return rep, hl
    r1, hl1 = run_docx(True)
    ck("C3 Word: ban dich mat chu -> doan to vang", any("neuramin-dase" in h for h in hl1) or bool(hl1), (hl1, (r1 or {}).get("copy_lost")))
    r0, hl0 = run_docx(False)
    ck("C3b doi chung Word: 0 vang", not hl0, hl0)
except ImportError as e:
    print("SKIP docx", e)
# NEXT-8b (rx8n10c G5 p2 THAT, vi->en): 'late-oncet' (OCR) -> Google 'late-once' = mat chu o ban dich TIENG ANH -> phai bao;
# doi chung en->vi phien am cat duoi (monomers -> monome, enzymes -> enzym) KHONG bao (do 956 cap that).
from app.offline_quality import copy_damage as _cd
ck("C4 vi->en: 'late-oncet' -> 'late-once' bao", bool(_cd("không có y globulin huyết xuất hiện muộn (late-oncet agammaglobulinemia)",
   "The disease is also known as late-onset agammaglobulinemia (late-once agammaglobulinemia)")))
ck("C4b doi chung en->vi phien am: 0 bao", not _cd("The monomers and enzymes", "Các monome và enzym"))
ck("C4c doi chung vi->en so it: 0 bao", not _cd("các cytokines", "the cytokine"))
print(f"TONG | FAIL {len(F)}"); sys.exit(1 if F else 0)
