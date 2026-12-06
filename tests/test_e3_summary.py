"""PREP-6 (1.6.8) E3: loi nho da xu ly an toan o ocr_engine/translator/office trong 1 luot dich -> report
["internal_errors"] + 1 dong canh bao "App gap N loi nho ..." cuoi luot (PDF va Office). Cho chi la toi uu /
ngu cho -> KHONG bao (khong bao nham). Luot sau khong mang loi cua luot truoc.

Goi HAM THAT: office.translate_office (docx tao bang python-docx), pdf_translate.translate_pdf_layout, Translator
that (chi lop mang translate_raw thay bang "Google gia"). Loi duoc GAY CO Y bang cach cho 1 ham phu nem loi
(quality.source_dup_words / vi_protect.protect_vi_source) - dung cho that trong app ghi silent_log.
Chay: python tests/test_e3_summary.py ; SD_SRC=<cay 1.6.7> python tests/test_e3_summary.py (phai FAIL)
"""
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")

from app import office as O  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import quality as Q  # noqa: E402
from app import translator as T  # noqa: E402
from app import vi_protect as VP  # noqa: E402

R = []
TMP = tempfile.mkdtemp(prefix="e3sum_")


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


def make_tr():
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
          "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
          "offline_only": False, "offline_fallback_policy": "wait", "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        return "[vi] " + text

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    return tr


def make_docx(path):
    from docx import Document

    d = Document()
    d.add_paragraph("The immune system protects the body against infection.")
    d.add_paragraph("Lymphocytes recognise antigens and coordinate the response.")
    d.save(path)


def has_line(rep):
    return any(("App gặp" in w) or ("small internal error" in w) for w in (rep.get("warnings") or []))


def run_office(tag):
    src = os.path.join(TMP, tag + ".docx")
    make_docx(src)
    dst = os.path.join(TMP, tag + "-vi.docx")
    return O.translate_office(src, dst, make_tr(), {"src_lang": "en", "dst_lang": "vi", "glossary": {},
                                                    "specialty": "general"})


# O1: Office binh thuong -> 0 loi, 0 dong (khong bao nham)
rep = run_office("ok1")
check("O1 Office tot: khong internal_errors, khong dong 'App gặp'",
      not rep.get("internal_errors") and not has_line(rep), (rep.get("internal_errors"), rep.get("warnings")))

# O2: phep kiem tu lap (quality.source_dup_words) nem loi -> cho dem office._translate_para_text
_orig_dup = Q.source_dup_words


def _boom(*a, **k):
    raise ValueError("loi gia lap")


Q.source_dup_words = _boom
try:
    rep = run_office("err")
finally:
    Q.source_dup_words = _orig_dup
ie = rep.get("internal_errors") or []
check("O2 Office: loi phep kiem -> report['internal_errors'] co office._translate_para_text",
      any(r.get("where") == "office._translate_para_text" for r in ie), ie)
check("O3 Office: co 1 dong canh bao 'App gặp N lỗi nhỏ'", has_line(rep), rep.get("warnings"))
check("O4 Office: dich van xong (file ra ton tai)", os.path.exists(os.path.join(TMP, "err-vi.docx")))

# O5: luot sau khong mang loi cua luot truoc
rep = run_office("ok2")
check("O5 Office luot sau: 0 loi (khong ro ri tu luot truoc)",
      not rep.get("internal_errors") and not has_line(rep), rep.get("internal_errors"))

# O6: cho KHONG tinh (chi toi uu) -> khong dong
try:
    from app import silent_log as SL
except ImportError:
    SL = None
if SL is not None and hasattr(SL, "begin_job"):
    SL.begin_job()
    SL.note("translator._parse_retry_after", ValueError("x"))
    items = SL.end_job()
    check("O6 cho chi-toi-uu (translator._parse_retry_after) khong duoc dem", items == [], items)
else:
    check("O6 silent_log co begin_job/end_job", False, "thieu")

# P1/P2: PDF that, nguon tieng Viet -> translator._rep chay; protect_vi_source nem loi -> phai dem + dong canh bao
import fitz  # noqa: E402

d = fitz.open()
p = d.new_page()
p.insert_textbox(fitz.Rect(50, 80, 560, 300), "Hệ miễn dịch bảo vệ cơ thể chống lại nhiễm trùng. "
                 "Tế bào lympho nhận diện kháng nguyên.", fontsize=10, fontname="helv")
srcp = os.path.join(TMP, "p_src.pdf")
d.save(srcp)
OPTS = {"src_lang": "vi", "dst_lang": "en", "specialty": "general", "glossary": {}, "ocr_dpi": 200}

_orig_pv = VP.protect_vi_source


def _boom2(*a, **k):
    raise ValueError("loi gia lap")


VP.protect_vi_source = _boom2
try:
    repp = PT.translate_pdf_layout(srcp, os.path.join(TMP, "p_err.pdf"), make_tr(), dict(OPTS))
finally:
    VP.protect_vi_source = _orig_pv
iep = repp.get("internal_errors") or []
check("P1 PDF: loi translator._rep trong luot -> report['internal_errors']",
      any(r.get("where") == "translator._rep" for r in iep), iep)
check("P2 PDF: co dong 'App gặp N lỗi nhỏ'", has_line(repp), repp.get("warnings"))
repp = PT.translate_pdf_layout(srcp, os.path.join(TMP, "p_ok.pdf"), make_tr(), dict(OPTS))
check("P3 PDF tot sau do: khong loi, khong dong", not repp.get("internal_errors") and not has_line(repp),
      repp.get("internal_errors"))

bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
