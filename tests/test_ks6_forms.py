"""KS-6 (1.6.8): PDF bieu mau. (a) XFA dong -> bao ro, trang giu cho KHONG tinh la da dich; (b) o AcroForm co chu
-> liet ke 'chua dich' + vang, trang KHONG tinh la dich du; (c) PDF thuong -> 0 lan bao. Goi HAM THAT
translate_pdf_layout voi opts mac dinh.

Chay:  python tests/test_ks6_forms.py ; SD_SRC=<cay 1.6.7> python tests/test_ks6_forms.py (phai FAIL)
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


def run(src):
    out = src.replace(".pdf", "-vi.pdf")
    rep = PT.translate_pdf_layout(src, out, _T(), dict(OPTS))
    return rep, fitz.open(out)


def notes(page):
    return [a.info.get("content", "") for a in (page.annots() or [])]


BODY = ("The immune system protects the body against infection. Lymphocytes recognise antigens "
        "and coordinate the response of other cells.")

# (a) XFA
d = fitz.open()
p = d.new_page()
p.insert_textbox(fitz.Rect(50, 80, 560, 200), "Please wait... If this message is not eventually replaced by the proper "
                 "contents of the document, your PDF viewer may not be able to display this type of document. "
                 "Upgrade to the latest version of Adobe Reader.", fontsize=10)
w = fitz.Widget()
w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
w.field_name = "dummy"
w.rect = fitz.Rect(50, 300, 200, 320)
p.add_widget(w)
xs = d.get_new_xref()
d.update_object(xs, "<<>>")
d.update_stream(xs, b"<xdp:xdp xmlns:xdp='http://ns.adobe.com/xdp/'><template/></xdp:xdp>")
af = d.xref_get_key(d.pdf_catalog(), "AcroForm")
d.xref_set_key(d.pdf_catalog(), "AcroForm/XFA", f"{xs} 0 R")
xfa_src = os.path.join(TMP, "ks6_xfa.pdf")
d.save(xfa_src)
check("X0 file thu co /AcroForm/XFA", fitz.open(xfa_src).xref_get_key(fitz.open(xfa_src).pdf_catalog(),
                                                                       "AcroForm/XFA")[0] != "null", af)
rep, out = run(xfa_src)
ws = " | ".join(rep.get("warnings") or [])
check("X1 bao 'biểu mẫu động (XFA)'", "XFA" in ws, ws[:300])
pc = (rep.get("page_coverage") or {}).get(1) or {}
check("X2 trang giu cho KHONG tinh la dich du", pc.get("complete") is False and 1 in (rep.get("pages_not_full") or []),
      str(pc))
check("X3 ghi chu vang tren trang", any("XFA" in n for n in notes(out[0])), notes(out[0]))

# (b) AcroForm thuong, o co chu
d = fitz.open()
p = d.new_page()
p.insert_textbox(fitz.Rect(50, 80, 560, 200), BODY, fontsize=10)
for nm, val, y in (("patient_name", "Nguyen Van A", 300), ("diagnosis", "Acute viral hepatitis", 340)):
    w = fitz.Widget()
    w.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    w.field_name = nm
    w.field_value = val
    w.rect = fitz.Rect(50, y, 300, y + 20)
    p.add_widget(w)
w = fitz.Widget()
w.field_type = fitz.PDF_WIDGET_TYPE_CHECKBOX
w.field_name = "consent"
w.field_value = True
w.rect = fitz.Rect(50, 400, 64, 414)
p.add_widget(w)
af_src = os.path.join(TMP, "ks6_acro.pdf")
d.save(af_src)
rep, out = run(af_src)
ws = " | ".join(rep.get("warnings") or [])
check("A1 bao '2 ô biểu mẫu ... chưa dịch' (bo o tick)", "2 ô biểu mẫu" in ws and "diagnosis" in ws, ws[:300])
pc = (rep.get("page_coverage") or {}).get(1) or {}
check("A2 trang KHONG tinh la dich du", pc.get("complete") is False and pc.get("form_values_untranslated") == 2, str(pc))
fn = [n for n in notes(out[0]) if "biểu mẫu" in n]
check("A3 2 ghi chu vang tren 2 o", len(fn) == 2, notes(out[0]))
check("A4 doan van thuong van duoc dich", "Bản dịch" in out[0].get_text(), out[0].get_text()[:200])
check("A5 khong canh bao XFA", "XFA" not in ws, ws[:200])

# (c) PDF thuong -> 0 lan bao
d = fitz.open()
p = d.new_page()
p.insert_textbox(fitz.Rect(50, 80, 560, 200), BODY, fontsize=10)
pl_src = os.path.join(TMP, "ks6_plain.pdf")
d.save(pl_src)
rep, out = run(pl_src)
ws = " | ".join(rep.get("warnings") or [])
check("P1 PDF thuong: 0 bao bieu mau, trang dich du",
      "biểu mẫu" not in ws and not rep.get("form_value_pages") and not rep.get("xfa"), ws[:200])
print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
