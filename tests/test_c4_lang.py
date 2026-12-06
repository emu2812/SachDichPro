"""PREP-6b (1.6.8, BO SUNG parent 19:45): ghi chu vang TRONG FILE PDF theo ngon ngu giao dien (ui_lang) - truoc day
chi tieng Viet. translate_pdf_layout THAT, PDF chu that; bo dich gia tra '' cho 1 doan -> co vang 'kept' + ghi chu.
Chay: python tests/test_c4_lang.py ; SD_SRC=<cay cu> -> phai FAIL."""
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return "" if "Lymphocytes" in t else "Hệ miễn dịch bảo vệ cơ thể chống lại vi khuẩn."

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


d = tempfile.mkdtemp(prefix="sd-c4lang-")
src = os.path.join(d, "s.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
pg.insert_text((72, 300), "Lymphocytes recognise antigens and coordinate the response.", fontsize=11)
doc.save(src)
doc.close()


def notes(lang):
    dst = os.path.join(d, f"o_{lang}.pdf")
    opts = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
    if lang:
        opts["ui_lang"] = lang
    P.translate_pdf_layout(src, dst, Tr(), opts)
    out = []
    for p in fitz.open(dst):
        for a in p.annots() or ():
            out.append(a.info.get("content") or "")
    return out


n_en = notes("en")
check("L1 en: co ghi chu vang", bool(n_en), n_en)
check("L2 en: ghi chu tieng Anh, khong con tieng Viet", n_en and all("SachDich" in c and "not translated" in c and "gốc" not in c for c in n_en), n_en)
n_fr = notes("fr")
check("L3 fr: ghi chu tieng Phap", n_fr and all("non traduit" in c and "gốc" not in c for c in n_fr), n_fr)
n_vi = notes(None)
check("L4 khong co ui_lang (sau lan en/fr) -> tieng Viet NGUYEN chuoi cu (khong dinh trang thai)",
      n_vi and all(c.startswith(P._FLAG_NOTES["kept"]) for c in n_vi), n_vi)
n_x = notes("de")
check("L5 ngon ngu la -> tieng Viet", n_x and all(c.startswith(P._FLAG_NOTES["kept"]) for c in n_x), n_x)
I18N = getattr(P, "_FLAG_NOTES_I18N", {})
check("L6 du MOI ly do (_FLAG_NOTES) cho en + fr", all(set(P._FLAG_NOTES) <= set(I18N.get(lg, {})) for lg in ("en", "fr")),
      [k for lg in ("en", "fr") for k in P._FLAG_NOTES if k not in I18N.get(lg, {})])
# C4 "Nghi chu goc" (chu goc bi nghi) cung theo ngon ngu - ham THAT _flag_note
_r = {"_flag_detail": {0: {"k": ["'chan' (bộ đọc khác đọc: 'chân')"]}}}
_out = {}
for lg in ("en", "fr", "vi"):
    if hasattr(P, "_FLAG_LANG"):
        P._FLAG_LANG[0] = lg
    _out[lg] = P._flag_note(_r, 0, "ocr_low", "k")
check("L7 C4 en: 'Doubted source word(s)' + 'other reader read'", "Doubted source word(s): 'chan' (other reader read: 'chân')" in _out["en"], _out)
check("L8 C4 fr", "Mot(s) source douteux : 'chan' (autre lecteur a lu : 'chân')" in _out["fr"], _out)
check("L9 C4 vi giu nguyen", _out["vi"].endswith("Nghi chữ gốc: 'chan' (bộ đọc khác đọc: 'chân')"), _out)
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
