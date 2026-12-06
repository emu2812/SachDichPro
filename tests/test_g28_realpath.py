"""1.6.8 G-28/G-36 qua DUONG GOI THAT translate_pdf_layout (khong goi ham phu rieng le).
Ca that (NEXT-7c rp20n7): tree7 thieu 'from .warn_i18n import wmsg' -> NameError bi _silent nuot tren
G2 p1 / G4 p2 / G5 p1, canh bao 'trang nhieu vang' khong bao gio hien (G5 p1 vang 47%).
Chay: python tests/test_g28_realpath.py ; SD_SRC=<cay tree7> ... (phai FAIL)
"""
import os,sys
SRC=os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,SRC+"/tests"); sys.path.insert(0,SRC)
import _isolate, fitz, warnings; warnings.filterwarnings("ignore")
from app import pdf_translate as PT
TMP=_isolate.ROOT
pdf=os.path.join(TMP,"g28.pdf"); d=fitz.open(); p=d.new_page()
for i in range(6):
    p.insert_text((72,100+40*i),f"The patient number {i} was treated with antibiotics and recovered.",fontsize=11)
d.save(pdf); d.close()
class Tr:
    def translate_paragraph(self,t,s,d,glossary=None,specialty="general"):
        raise RuntimeError("provider down (test)")
    def translate_text(self,t,s,d,glossary=None,specialty="general",progress=None): return self.translate_paragraph(t,s,d)
F=[]
def ck(n,c,i=""):
    print(("PASS " if c else "FAIL ")+n+("" if c else f"  [{i}]")); c or F.append(n)
try:
    rep=PT.translate_pdf_layout(pdf,os.path.join(TMP,"g28_vi.pdf"),Tr(),{"src_lang":"en","dst_lang":"vi","specialty":"general","glossary":{}},None)
except Exception as e:
    rep={"_exc":repr(e)}
ie=[x for x in rep.get("internal_errors") or [] if x.get("where")=="yellow_share"]
ck("1 khong loi im lang o yellow_share", not ie, ie)
out=os.path.join(TMP,"g28_vi.pdf")
share=PT._yellow_share(fitz.open(out)[0]) if os.path.exists(out) else -1
ck("2 trang dau ra vang >= 30%", share>=0.30, share)
ck("3 co canh bao trang nhieu vang", any("diện tích chữ tô vàng" in w for w in rep.get("warnings") or []), rep.get("warnings"))
ck("4 yellow_heavy_pages ghi trang 1", [1] == [x[0] for x in rep.get("yellow_heavy_pages") or []], rep.get("yellow_heavy_pages"))
print(f"TONG 4 | FAIL {len(F)}"); sys.exit(1 if F else 0)
