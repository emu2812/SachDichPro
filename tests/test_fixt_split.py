"""FIXT - cong PC that 2026-11-30: trang lop chu PDF (sach Roitt, Google that).

Loi that: ca trang = 1 doan -> 1 gia tri bao ve / 1 so lech trong ban dich Google
-> _validate_translation loai CA doan -> ca trang giu goc (3/5 trang), nhan
"Lỗi chưa phân loại", tu gui lai y het moi ~2 phut.

Test goi HAM THAT (Translator.translate_text / prefetch / _validate_translation /
classify_exception / quality_report); chi gia lop VAN CHUYEN Google (worker trinh
duyet gia, nhu test_google_batch) - khong gia lop bao ve.

  F1  tach cau giu nguyen ky tu (ghep lai == goc), khong cat sau Fig./e.g./1.5
  F2  doan nhieu cau, Google lam lech 1 so o 1 cau -> chi cau do giu goc,
      cac cau khac dich; dem rejected (khong phai failed -> khong tu gui lai)
  F3  so request: trang nhieu doan gop lo -> <= so doan cu (1 trang = 1 request
      khi vua 5000 byte); doan bi loai -> <= 3 request them / trang
  F4  nhan loi: "(E-NUM-01)" / "(E-PLACE-01)" -> dung ma + ly do (khong E-UNK-99)
  F5  quality_report: cau giu goc dem la chua dich (khong 100% gia) + ly do that
  F6  pdf_page_paragraphs: trang lop chu tach thanh nhieu doan, moi doan 1 dong
Chay: python tests/test_fixt_split.py   (khong can mang)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import faulthandler as _fh  # noqa: E402

import _isolate  # noqa: E402

if _iso_os.environ.get("FIXT_DUMP"):
    _fh.dump_traceback_later(int(_iso_os.environ["FIXT_DUMP"]), exit=True)

_isolate.utf8_stdio()
import os  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import config as _cfg  # noqa: E402
from app import google_batch as GBt  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, detail=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {detail}")


NOPACE = GBt.RequestPace(sleep=lambda _s: None)
GBt.GOOGLE_PACE.GAP = 0.0  # test: khong doi 5 s giua request (gia)
BAD = "80%"  # cau chua chuoi nay: "Google" lam lech so 80 -> 8


def fake_google(text):
    out = []
    for ln in text.split("\n"):
        if not ln.strip():
            out.append(ln)
            continue
        if BAD in ln:
            ln = ln.replace("80%", "8%")
        out.append("vi:" + ln)
    return "\n".join(out)


class Worker:
    calls = []

    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        Worker.calls.append(text)
        return fake_google(text)

    def is_open(self):
        return self.alive

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    _cfg.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                      browser_client_factory=Worker)
    tr._browser_unavailable = False
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=NOPACE)
    return tr


S_OK = [
    "Pulsing patients with alemtuzumab produced a brutal and persistent reduction in T-cell numbers.",
    "Abatacept is a fusion protein of the extracellular domain of CTLA-4 with the Fc region (Fig. 2).",
    "Its binding to CD80 and CD86 blocks the action of these co-stimulatory molecules, e.g. in RA.",
]
S_BAD = "Around 80% of patients had no relapses in 3 years post treatment."
PARA = " ".join(S_OK[:2] + [S_BAD] + S_OK[2:])

# F1
pieces = T._split_sentences_keep(PARA)
check("F1 tach cau: ghep lai == goc", "".join(a + b for a, b in pieces) == PARA, f"{len(pieces)} cau")
check("F1 khong cat sau 'Fig.' / 'e.g.'", len(pieces) == 4 and all(not p.rstrip().endswith(("Fig.", "e.g."))
                                                                    for p, _ in pieces), repr([p[-12:] for p, _ in pieces]))
check("F1 khong cat so thap phan 1.5", len(T._split_sentences_keep("Give 1.5 mg daily to adult patients. Then stop the treatment slowly.")) == 2)

# F2 - 1 doan, 1 cau lech so
Worker.calls = []
tr = mk()
out = tr.translate_text(PARA, "en", "vi", None, "general")
check("F2 cau lech so GIU GOC nguyen van", S_BAD in out, out[:120])
check("F2 cac cau khac DA DICH", all(("vi:" + s[:20]) in out for s in S_OK), out[:200])
check("F2 dem rejected=1, failed=0 (khong tu gui lai)",
      tr.last_rejected_units == 1 and tr.last_failed_paragraphs == 0,
      f"rej={tr.last_rejected_units} fail={tr.last_failed_paragraphs}")
check("F2 muc giu goc = dung cau loi + ma E-NUM-01",
      tr.last_rejected_items == [(S_BAD, "E-NUM-01")], repr(tr.last_rejected_items))
check("F2 KHONG co so nao bi doi im lang (8% khong xuat hien)", "8%" not in out.replace("80%", ""))
n_f2 = len(Worker.calls)
check("F2 request: 1 lan doan + <= 3 lan them", 1 <= n_f2 <= 4, f"{n_f2} request")

# F2b - doan chi 1 cau lech -> ca doan giu goc (don vi nho nhat = cau), rejected
Worker.calls = []
tr = mk()
try:
    r = tr.translate_text(S_BAD, "en", "vi")
    raised = None
except RuntimeError as e:
    r, raised = None, e
check("F2b trang chi 1 cau lech -> raise ly do kiem tra (E-NUM-01), co last_rejected_text = goc",
      raised is not None and "(E-NUM-01)" in str(raised) and tr.last_rejected_text == S_BAD,
      repr(raised)[:80])

# F3 - trang nhieu doan: so request khong tang
PAGE = [f"Patients in group {n + 1} received the antibody on day {n + 2} of the study." for n in range(26)]
Worker.calls = []
tr = mk()
o = tr.translate_text("\n\n".join(PAGE), "en", "vi")
check("F3 trang 26 doan (khong loi): 1 request (gop lo)", len(Worker.calls) == 1 and o.count("vi:") == 26,
      f"{len(Worker.calls)} request")
PAGE2 = list(PAGE)
PAGE2[7] = PARA
PAGE2[19] = "Second paragraph. " + S_BAD + " More text follows here for testing purposes."
Worker.calls = []
tr = mk()
o = tr.translate_text("\n\n".join(PAGE2), "en", "vi")
n3 = len(Worker.calls)
check("F3 trang 26 doan, 2 doan co cau lech: 1 lo + <= 3 them", n3 <= 4, f"{n3} request")
check("F3 chi 2 cau giu goc, 24 doan + cau khac dich", tr.last_rejected_units == 2
      and o.count("vi:Patients") == 24, f"rej={tr.last_rejected_units}")

# F3b - lan dich thu 2 (vd ban xuat / Dich lai) -> TM, 0 request moi cho doan da dich
Worker.calls = []
o2 = tr.translate_text("\n\n".join(PAGE2), "en", "vi")
check("F3b dich lai cung trang trong dot: 0 request (doan dung tu TM, cau bi loai KHONG gui lai)",
      len(Worker.calls) == 0 and o2.count("vi:Patients") == 24, f"{len(Worker.calls)} request")

# F4 - nhan loi
from app.error_codes import classify_exception  # noqa: E402

c1 = classify_exception(RuntimeError("Bản dịch thiếu số so với bản gốc: gốc 106 - dịch 524 (E-NUM-01)"))
c2 = classify_exception(RuntimeError("Bản dịch mất giá trị được bảo vệ (E-PLACE-01)"))
check("F4 (E-NUM-01) -> E-NUM-01 / mat_so_tren_file", c1 == ("E-NUM-01", "mat_so_tren_file"), repr(c1))
check("F4 (E-PLACE-01) -> E-PLACE-01 / placeholder_hong", c2 == ("E-PLACE-01", "placeholder_hong"), repr(c2))
check("F4 loi mang van dung ma cu (khong bi nhan la kiem tra)",
      classify_exception(T.ServiceUnavailableError("E-NET-03: mat mang"))[0] != "E-NUM-01")
check("F4 _is_content_reject: chi RuntimeError kiem tra, khong loi mang",
      T.Translator._is_content_reject(RuntimeError("x (E-NUM-01)"))
      and not T.Translator._is_content_reject(T.RateLimitedError("429 (E-NUM-01)")))

# F5 - bao cao
from app.quality import quality_report  # noqa: E402

pg = {"page_no": 0, "orig": PARA, "trans": out, "warnings": [],
      "rejected": [{"text": S_BAD, "code": "E-NUM-01"}]}
rep = quality_report([pg])
check("F5 bao cao: cau giu goc -> chua dich + ly do mat_so_tren_file, coverage < 100",
      rep.get("failure_reasons", {}).get("mat_so_tren_file") == 1 and rep.get("coverage_pct", 100) < 100
      and not rep.get("failed_pages"), repr({k: rep.get(k) for k in ("coverage_pct", "failure_reasons", "failed_pages")}))

# F6 - pdf_page_paragraphs tren PDF that cua bo test (neu co)
_real = os.path.join(os.path.dirname(__file__), "real", "real_book.pdf")
if os.path.exists(_real):
    from app.pdf_tools import pdf_page_paragraphs, pdf_page_text

    t_old = pdf_page_text(_real, 0)
    t_new = pdf_page_paragraphs(_real, 0)
    n_old = len([p for p in re.split(r"\n\s*\n", t_old) if p.strip()])
    n_new = len([p for p in re.split(r"\n\s*\n", t_new) if p.strip()])
    check("F6 real_book.pdf trang 1: tach nhieu doan hon get_text('text')", n_new > n_old, f"{n_old} -> {n_new}")
    check("F6 moi doan 1 dong (gop lo duoc)", "\n" not in t_new.replace("\n\n", ""))
    w_old = re.findall(r"\w+", t_old)
    w_new = re.findall(r"\w+", t_new)
    check("F6 khong mat chu (tu >= 98% so voi chu tho)", len(w_new) >= 0.98 * len(w_old),
          f"{len(w_old)} -> {len(w_new)}")

# F7 - FIXT-3: thuat ngu tu dien (chuyen nganh y khoa). Google gia KHONG dung thuat
# ngu tu dien -> _enforce_glossary phai dich lai voi placeholder. Truoc FIXT-3 moi
# doan thieu thuat ngu = 1 request RIENG (repro sach that: 3/5/8/10/13 request/trang,
# ban cu 2/4/2/4/2). Nay: ban che thuat ngu cua ca trang di CHUNG 1 lo.
def mk_med(extra=None):
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google",
          "medical_glossary": True}
    st.update(extra or {})
    _cfg.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
                      browser_client_factory=Worker)
    tr._browser_unavailable = False
    tr._google_batcher = GBt.GoogleBatcher(send=None, pace=NOPACE)
    return tr


TERMS = [("fever", "sốt"), ("pneumonia", "viêm phổi"), ("anemia", "thiếu máu"), ("hypertension", "tăng huyết áp")]
MPAGE = [f"Patient {n + 1} developed {TERMS[n % 4][0]} during week {n + 2} of the trial." for n in range(24)]
Worker.calls = []
tr = mk_med()
o = tr.translate_text("\n\n".join(MPAGE), "en", "vi", None, "medical")
n7 = len(Worker.calls)
ok_terms = all(TERMS[n % 4][1] in seg for n, seg in enumerate(o.split("\n\n")))
check("F7 trang y khoa 24 doan, Google bo thuat ngu: 2 request (1 lo trang + 1 lo thuat ngu)", n7 == 2,
      f"{n7} request")
check("F7 moi doan deu co thuat ngu tu dien (ap qua lo, khong mat)", ok_terms, o[:160])
Worker.calls = []
tr = mk_med({"google_batch_glossary": False})
tr.translate_text("\n\n".join(MPAGE), "en", "vi", None, "medical")
check("F7 doi chung: tat lo thuat ngu -> 1 + 24 request (hanh vi truoc FIXT-3)", len(Worker.calls) == 25,
      f"{len(Worker.calls)} request")

# F7b - trang vuot 5000 byte: doan cuoi le 1 minh -> van vao lay truoc (1 request
# nhu duong tung doan), ban che thuat ngu cua no di chung lo thuat ngu.
LONG = [f"Patient {n + 1} developed {TERMS[n % 4][0]} after the second dose; " + "the clinical course was "
        "followed closely by the ward team with daily blood counts and imaging. " * 2 for n in range(25)]
Worker.calls = []
tr = mk_med()
o = tr.translate_text("\n\n".join(LONG), "en", "vi", None, "medical")
segs = [c.count("\n\n") + 1 for c in Worker.calls]
single_gloss = [c for c in Worker.calls if c.count("\n\n") == 0 and "__SD" in c]
check("F7b trang > 5000 byte: <= 4 request, khong co request thuat ngu le", len(Worker.calls) <= 4 and not single_gloss,
      f"{len(Worker.calls)} request, segs={segs}")
check("F7b moi doan co thuat ngu", all(TERMS[n % 4][1] in seg for n, seg in enumerate(o.split("\n\n"))))

# F8 - FIXT-3 (Google THAT, Roitt tr.545): "approximately two-thirds" -> "khoảng 2/3"
# THEM so vao 1 dong van dung cho -> giu lo (truoc: chia doi ca lo 3 lan -> tat gop lo
# ca tai lieu -> moi doan 1 request). Dong la dong ghep voi hang xom -> van chia doi.
def _joined(batch, answer_lines):
    b = GBt.GoogleBatcher(send=lambda _j: "\n".join(answer_lines), pace=NOPACE)
    try:
        return b._translate_joined(batch), b.stats
    except GBt.BatchMismatchError:
        return None, b.stats


B8 = ["Chapter 2 / 61", "It stopped disease in approximately two-thirds of patients for __SD0__ years.",
      "Patients were followed for 15 years."]
r8, st8 = _joined(B8, ["Chương 2 / 61", "Ngăn bệnh ở khoảng 2/3 bệnh nhân trong __SD0__ năm.",
                       "Bệnh nhân được theo dõi 15 năm."])
check("F8 dong THEM so (2/3) rieng le -> giu lo, dong do sang kiem tra tung doan", r8 is not None
      and st8.get("loss_lines") == 1, repr(dict(st8)))
r8b, _ = _joined(B8, ["Chương 2 / 61", "Ngăn bệnh trong __SD0__ năm. Bệnh nhân theo dõi 15 năm.",
                      "Bệnh nhân được theo dõi."])
check("F8 dong mang so cua dong ke ben (ghep dong) -> van chia doi (lech dong)", r8b is None)
r8c, _ = _joined(B8, ["Chương 2 / 61", "Ngăn bệnh ở khoảng 2/3 bệnh nhân.", "Bệnh nhân được theo dõi 15 năm."])
check("F8 dong THEM so nhung MAT so cua chinh no -> chia doi", r8c is None)

# F9 - FIXT-3 (xuat bo cuc, Google that): khoi co token cong thuc __SDF<n>__ cua
# pdf_translate KHONG bi loai nham "sot placeholder" (E-PLACE-01); token la van loi.
def _val(para, out):
    trv = T.Translator.__new__(T.Translator)
    trv._primary_provider = lambda: "google"
    trv._num_langs = ("en", "vi")
    try:
        trv._validate_translation(para, para, out, out, {}, "__SD")
        return None
    except RuntimeError as e:
        return str(e)


check("F9 'IgG ( __SDF0__ )' giu token cong thuc -> hop le", _val("IgG ( __SDF0__ )", "IgG ( __SDF0__ )") is None)
check("F9 o bang co __SDF0__/__SDF1__ + chu dich -> hop le",
      _val("( __SDF0__ 2, L2) __SDF1__ , J, milk", "( __SDF0__ 2, L2) __SDF1__ , J, sữa") is None)
check("F9 sot slot bao ve __SD3__ -> van E-PLACE-01", "E-PLACE-01" in (_val("Give dose", "Cho __SD3__ liều") or ""))
check("F9 token cong thuc LA (__SDF5__ khong co trong goc) -> E-PLACE-01",
      "E-PLACE-01" in (_val("IgG ( __SDF0__ )", "IgG ( __SDF5__ )") or ""))

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
sys.exit(1 if failed else 0)
