"""1.6.8 G-8 (gop y #1): bao cao co chu ban dich (nho nhat / pho bien / goc + so dong thu < 50%) - CHI thong tin,
khong vao warnings (khong lam file 'can xem'). Goi HAM THAT translate_pdf_layout + format_layout_report vi/en.
Chay: python tests/test_g8_font_stats.py ; SD_SRC=<cay cu> ... (phai FAIL)
"""
import os,sys
SRC=os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,SRC+"/tests"); sys.path.insert(0,SRC)
import _isolate, fitz, warnings; warnings.filterwarnings("ignore")
from app import pdf_translate as PT
TMP=_isolate.ROOT
pdf=os.path.join(TMP,"g8.pdf"); d=fitz.open()
p=d.new_page()
# narrow box -> translation longer must shrink
p.insert_text((72,100),"Fever.",fontsize=11)
p.insert_text((72,130),"The patient was treated with antibiotics for ten days and recovered.",fontsize=11)
d.save(pdf); d.close()
class Tr:
    def translate_paragraph(self,t,s,d,glossary=None,specialty="general"):
        if t.strip().startswith("Fever"): return "Sốt cao kéo dài nhiều ngày liên tục không rõ nguyên nhân rõ ràng ở bệnh nhân."
        return "Bệnh nhân được điều trị bằng kháng sinh trong mười ngày và đã hồi phục."
    def translate_text(self,t,s,d,glossary=None,specialty="general",progress=None): return self.translate_paragraph(t,s,d)
rep=PT.translate_pdf_layout(pdf,os.path.join(TMP,"g8_vi.pdf"),Tr(),{"src_lang":"en","dst_lang":"vi","specialty":"general","glossary":{}},None)
F=[]
def ck(n,c,i=""):
    print(("PASS " if c else "FAIL ")+n+("" if c else f"  [{i}]")); c or F.append(n)
fs=rep.get("font_size_stats") or {}
ck("1 co font_size_stats", bool(fs), rep.get("font_size_stats"))
ck("2 goc trung vi 11 pt", fs.get("src_median_pt")==11.0, fs)
ck("3 dong thu < 50% duoc dem", (fs.get("lines_half") or 0)>=1 and fs.get("min_pt",99)<5.5, fs)
vi=[l for l in PT.format_layout_report(rep,"vi").splitlines() if l.startswith("Cỡ chữ bản dịch")]
en=[l for l in PT.format_layout_report(rep,"en").splitlines() if l.startswith("Translated font size")]
ck("4 dong bao cao vi + en", len(vi)==1 and len(en)==1, (vi,en))
ck("5 khong them vao warnings", not any("Cỡ chữ" in w for w in rep.get("warnings") or []), rep.get("warnings"))
print(f"TONG 5 | FAIL {len(F)}"); sys.exit(1 if F else 0)
