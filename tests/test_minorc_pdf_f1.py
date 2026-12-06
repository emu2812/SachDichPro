"""MINORFIX-C F1: E-PLACE-01 gia khi ban goc ngat dong bang gach noi ("rituxi- mab").

Loi that (PC user 2026-11-30, run A4 + B5, Roitt tr.545): khoi PDF xuat bo cuc giu "alemtu- zumab"
(ngat dong) + "alemtuzumab" (lan 2, duoc bao ve bang placeholder). Google noi lai -> ban dich co 2
lan "alemtuzumab", ban goc dem duoc 1 -> kiem tra (d) loai E-PLACE-01 -> ca doan giu goc.
Test cong khai (cau tu viet, cung co che). Goi HAM THAT: translator._protected_count_ok,
Translator._validate_translation, Translator.translate_paragraph (Google gia o lop worker
trinh duyet - giong replay FIXT), pdf_translate.translate_pdf_layout.
Chay: python tests/test_minorc_pdf_f1.py
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402, F401, I001
import _no_browser  # noqa: E402,F401

import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
PASS = FAIL = 0


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS", name)
    else:
        FAIL += 1
        print("  FAIL", name, info)


SRC = ("Patients treated with rituxi- mab had fewer relapses at 2 years. "
       "The side effects of rituximab therapy include infusion reactions.")
VI_OK = ("Bệnh nhân được điều trị bằng rituximab có ít lần tái phát hơn sau 2 năm. "
         "Tác dụng phụ của liệu pháp {d} bao gồm phản ứng khi truyền.")

print("== (1) dem gia tri bao ve (ham that) ==")
f = getattr(T, "_protected_count_ok", None)
if f is None:
    # ban cu: chi co dem truc tiep (kiem tra (d) cu)
    def f(para, out, value):
        return T._count_occurrences(out, value) == T._count_occurrences(para, value)
v = "rituximab"
check("Google noi gach ngat dong -> khong loai", f(SRC, VI_OK.format(d="rituximab"), v))
check("Google giu gach ngat dong -> khong loai", f(SRC, VI_OK.format(d="rituximab").replace("bằng rituximab", "bằng rituxi- mab"), v))
check("mat that 1 lan nhac (lan bi ngat dong) -> VAN loai",
      not f(SRC, VI_OK.format(d="rituximab").replace("bằng rituximab ", ""), v))
check("thua that (3 lan) -> VAN loai", not f(SRC, VI_OK.format(d="rituximab rituximab"), v))
check("khong co gach: mat -> loai", not f("The CD4 cells", "Các tế bào", "CD4"))
check("khong co gach: du -> qua", f("The CD4 cells", "Các tế bào CD4", "CD4"))
check("gach noi that (anti-CD52, khong khoang trang) khong bi noi", not f("anti-CD52 and CD52", "CD52", "CD52"))
check("gach mem U+00AD -> khong loai", f("given ritux\u00adimab; rituximab again", "rituximab; rituximab", v))

print("== (2) _validate_translation (ham that) ==")
tr0 = T.Translator({"translate_delay": 0}, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
slots = {"__SD0__": "rituximab"}
slotted = SRC.replace("of rituximab", "of __SD0__")
raw = VI_OK.format(d="__SD0__")
try:
    tr0._validate_translation(SRC, slotted, raw, VI_OK.format(d="rituximab"), slots, "__SD")
    check("ban dich dung (Google noi gach) qua kiem tra", True)
except RuntimeError as e:
    check("ban dich dung (Google noi gach) qua kiem tra", False, repr(e))
try:
    bad = VI_OK.format(d="rituximab").replace("bằng rituximab ", "")
    tr0._validate_translation(SRC, slotted, raw.replace("bằng rituximab ", ""), bad, slots, "__SD")
    check("ban dich mat 1 lan nhac van bi loai E-PLACE-01", False)
except RuntimeError as e:
    check("ban dich mat 1 lan nhac van bi loai E-PLACE-01", "E-PLACE-01" in str(e), repr(e))

print("== (3) translate_paragraph + Google gia (worker trinh duyet) ==")
CALLS = []


VI_PAGE = ("Bệnh nhân được điều trị bằng rituximab có ít lần tái phát hơn (liều 5 __SDF0__ 1 mg) so với "
           "những người khác. Tác dụng phụ của liệu pháp {d} bao gồm phản ứng khi truyền.")


def fake(q):
    # Google that noi lai tu bi ngat dong ("rituxi- mab" -> "rituximab"), giu placeholder
    toks = re.findall(r"__SD\d+__", q)
    tpl = VI_PAGE if "dose" in q else VI_OK
    # PREP-6 (G3): app (ca 1.6.7) che CA 2 lan nhac (ke ca lan "rituxi- mab") -> Google that giu MOI placeholder
    # theo thu tu; fake cu chi giu placeholder dau -> E-PLACE-01 do fake, khong phai do app.
    if len(toks) >= 2:
        tpl = tpl.replace("bằng rituximab", "bằng " + toks[0], 1)
        return tpl.format(d=toks[-1])
    return tpl.format(d=toks[0] if toks else "rituximab")


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        return "\n".join(fake(x) if x.strip() else x for x in text.split("\n"))

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google", "medical_glossary": True}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


tr = mk_tr()
try:
    out = tr.translate_paragraph(SRC, "en", "vi", None, "medical")
    check("doan co 'rituxi- mab' dich duoc (khong E-PLACE-01)", "Bệnh nhân" in out and out.count("rituximab") == 2, out)
except RuntimeError as e:
    check("doan co 'rituxi- mab' dich duoc (khong E-PLACE-01)", False, repr(e))
check("da gui Google dung 1 lan", len(CALLS) == 1, str(len(CALLS)))

print("== (4) xuat bo cuc PDF that: khoi co cong thuc + ngat dong 'rituxi-' / 'mab' ==")
import fitz  # noqa: E402, I001
from app import pdf_translate as PT  # noqa: E402

tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "f1.pdf")
d = fitz.open()
p = d.new_page(width=595, height=842)
p.insert_text((60, 100), "Patients treated with rituxi-", fontsize=11, fontname="helv")
s2 = "mab had fewer relapses (dose 5"
p.insert_text((60, 114), s2, fontsize=11, fontname="helv")
w = fitz.get_text_length(s2, fontname="helv", fontsize=11)
p.insert_text((60 + w, 114), "\u00b1", fontsize=11, fontname="cour")  # span cong thuc rieng
p.insert_text((60 + w + 8, 114), "1 mg) than", fontsize=11, fontname="helv")
p.insert_text((60, 128), "others. The side effects of rituximab therapy include infusion reactions.",
              fontsize=11, fontname="helv")
d.save(src)
blk = PT.extract_blocks(fitz.open(src)[0])[0]
seg = PT._formula_segments(blk)
check("_formula_segments: khoi hon hop (co cong thuc)", seg is not None, repr(blk.get("text")))
check("_formula_segments noi dong giong extract_blocks ('rituximab', khong 'rituxi- mab')",
      seg is not None and "rituxi- mab" not in seg[0] and seg[0].count("rituximab") == 2, repr(seg and seg[0]))
d.close()
CALLS.clear()
tr = mk_tr()
out = os.path.join(tmp, "f1-vi.pdf")
rep = PT.translate_pdf_layout(src, out, tr, {"src_lang": "en", "dst_lang": "vi", "specialty": "medical"})
print("  requests:", [c[:120] for c in CALLS])
txt = fitz.open(out)[0].get_text("text")
check("xuat: khoi duoc dich (khong giu goc)", "Bệnh nhân" in txt and "Patients treated" not in txt, txt[:200])
check("xuat: 0 khoi loi_dich", not (rep.get("failure_reasons") or {}).get("loi_dich"), str(rep.get("failure_reasons")))
check("xuat: so 5 / 1 / cong thuc con tren file", "5" in txt and "1" in txt and "±" in txt, txt[:200])
print(f"TOTAL {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
