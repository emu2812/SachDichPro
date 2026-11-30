"""Test hoi quy realfix G (2026-11-25).

  A  P-F3: check_numbers so theo GIA TRI + quy uoc dau thap phan cua ngon ngu
     (7.0 -> 7,0 tieng Viet DUNG; 1,000 -> 1.000 DUNG; 1.500 -> 1,500 MO HO ->
     bao; ma ICD "I50.9" giu y nguyen; doi gia tri that van bi loai).
  B  Translator voi Google GIA (khong mang): ban dau phay thap phan khong con
     bi loai roi xuong offline (lap lai F/decimal_comma_probe).
  C  Ly do lech so hien ro (khong roi im lang): _translate_one + office.
  D  P-F2: co "cần kiểm tra" trong bao cao trang, bao cao chat luong (vi/en/fr),
     bang kiem tra QA (to vang, cau goc + cau dich + ky hieu thieu).

Chay: python tests/test_realfix_g.py   (khong mang, khong trinh duyet that)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402  cach ly du lieu/mang + UTF-8 + _no_browser

_isolate.utf8_stdio()
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import re  # noqa: E402
import tempfile  # noqa: E402

from app import i18n  # noqa: E402
from app import quality as Q  # noqa: E402
from app.quality import check_numbers, check_paragraph, classify_warning, compare_numbers  # noqa: E402
from app.warn_i18n import render  # noqa: E402

PASSED, FAILED = [], []
VI_DIACRITIC = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE)


def check(name, cond, extra=""):
    (PASSED if cond else FAILED).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


def ok(s, d, sl=None, dl=None):
    return check_numbers(s, d, sl, dl) == ""


def bad(s, d, sl=None, dl=None):
    return check_numbers(s, d, sl, dl) != ""


# ====================================================================== A. so theo gia tri
print("== A. check_numbers theo gia tri + quy uoc ngon ngu ==")
# A1-A4: 4 ca cua F/decimal_comma_probe.log (Google GIA), ca co va khong co ngon ngu.
PROBE = [
    ("Target HbA1c < 7.0% in most adults.", "Mục tiêu HbA1c < 7,0% ở hầu hết người lớn."),
    ("Fever above 38.5 °C.", "Sốt trên 38,5 °C."),
    ("Give 5 mg if potassium > 5.5 mmol/L.", "Cho 5 mg nếu kali > 5,5 mmol/L."),
    ("Give 1,000 mg daily.", "Cho 1.000 mg mỗi ngày."),
]
for i, (s, d) in enumerate(PROBE, 1):
    check(f"A{i} probe '{s[:28]}' -> dau phay tieng Viet DUNG (khong ngon ngu / en->vi)",
          ok(s, d) and ok(s, d, "en", "vi"), repr(check_numbers(s, d)))

# Lieu co dau hang nghin
check("A5 en 1,000 mg -> vi 1.000 mg (hang nghin) DUNG", ok("Give 1,000 mg.", "Cho 1.000 mg.", "en", "vi"))
check("A6 en 7,000 IU -> vi 7.000 IU DUNG", ok("Give 7,000 IU.", "Cho 7.000 IU.", "en", "vi"))
check("A7 en 1,000.5 mg -> vi 1.000,5 mg DUNG", ok("Give 1,000.5 mg.", "Cho 1.000,5 mg.", "en", "vi"))
check("A8 en 12,345,678 -> vi 12.345.678 DUNG", ok("Count 12,345,678 cells.", "Đếm 12.345.678 tế bào.", "en", "vi"))
check("A9 en 1,000 mg -> fr 1 000 mg (khoang trang) DUNG", ok("Give 1,000 mg.", "Donner 1 000 mg.", "en", "fr"))
check("A10 en 1,000 mg -> fr 1\u202f000 mg (khoang hep) DUNG", ok("Give 1,000 mg.", "Donner 1\u202f000 mg.", "en", "fr"))
check("A11 en 1,000 mg -> fr 1\u00a0000 mg (khong ngat) DUNG", ok("Give 1,000 mg.", "Donner 1\u00a0000 mg.", "en", "fr"))
check("A12 en 0.125 mg -> vi 0,125 mg (digoxin, so 0 dau khong the la hang nghin) DUNG",
      ok("Digoxin 0.125 mg daily.", "Digoxin 0,125 mg mỗi ngày.", "en", "vi"))
# Mo ho (1 dau + dung 3 chu so, dau la dau thap phan cua ngon ngu goc)
check("A13 en 1.500 mg -> vi 1.500 mg (giu y nguyen) KHONG loai",
      ok("Give 1.500 mg.", "Cho 1.500 mg.", "en", "vi") and ok("Give 1.500 mg.", "Cho 1.500 mg."))
m = check_numbers("Give 1.500 mg.", "Cho 1,500 mg.", "en", "vi")
check("A14 en 1.500 mg -> vi 1,500 mg (co the 1500 <-> 1,5) BI BAO, noi ro 'đổi giá trị'",
      m.startswith(Q.NUM_AMBIGUOUS_PREFIX) and "1.500 → 1,500" in m, repr(m))
check("A15 ...khong ngon ngu cung bi bao", bad("Give 1.500 mg.", "Cho 1,500 mg."))
check("A16 bang chi so '1,500 mg' -> '1.500 mg' (khong biet ngon ngu ca 2 ben) BI BAO (mo ho)",
      bad("1,500 mg", "1.500 mg"))
check("A17 ...cung o do khi biet en->vi: DUNG (hang nghin)", ok("1,500 mg", "1.500 mg", "en", "vi"))
check("A18 fr 1,500 g (=1,5 g) -> vi 1.500 g (=1500 g) BI BAO", bad("Prendre 1,500 g", "Dùng 1.500 g", "fr", "vi"))
# Khoang "2–4", phan tram, ma ICD, phien ban, ngay
check("A19 khoang 2–4 mg giu nguyen DUNG", ok("Give 2–4 mg.", "Cho 2–4 mg.", "en", "vi"))
check("A20 khoang 2.5–4.5 -> 2,5–4,5 DUNG", ok("Range 2.5–4.5 mmol/L.", "Khoảng 2,5–4,5 mmol/L.", "en", "vi"))
check("A21 khoang 2-4 -> 2-5 BI BAO", bad("Give 2-4 mg.", "Cho 2-5 mg.", "en", "vi"))
check("A22 phan tram 12.5% -> 12,5 % DUNG", ok("Rate 12.5%.", "Tỷ lệ 12,5 %.", "en", "vi"))
check("A23 phan tram 12.5% -> 125% BI BAO", bad("Rate 12.5%.", "Tỷ lệ 125%.", "en", "vi"))
check("A24 ma ICD I50.9 giu y nguyen DUNG", ok("Code I50.9 heart failure.", "Mã I50.9 suy tim.", "en", "vi"))
check("A25 ma ICD I50.9 -> I50,9 (doi dau trong ma) BI BAO",
      bad("Code I50.9 heart failure.", "Mã I50,9 suy tim.", "en", "vi"))
check("A26 ma E11.65 -> E11,65 BI BAO", bad("Code E11.65.", "Mã E11,65.", "en", "vi"))
check("A27 HbA1c / CD4 giu nguyen DUNG", ok("HbA1c and CD4 500-1500 /uL", "HbA1c và CD4 500-1500 /uL", "en", "vi"))
check("A28 phien ban 2.1.3 giu nguyen DUNG", ok("Version 2.1.3 released.", "Phiên bản 2.1.3 phát hành.", "en", "vi"))
check("A29 phien ban 2.1.3 -> 2,1,3 BI BAO", bad("Version 2.1.3 released.", "Phiên bản 2,1,3 phát hành.", "en", "vi"))
check("A30 ngay 25.11.2024 giu nguyen DUNG / doi thanh 25,11,2024 BI BAO",
      ok("On 25.11.2024.", "Ngày 25.11.2024.", "en", "vi") and bad("On 25.11.2024.", "Ngày 25,11,2024.", "en", "vi"))
check("A31 nam 2024 + ngay ISO 2024-11-25 DUNG", ok("In 2024 (2024-11-25).", "Năm 2024 (2024-11-25).", "en", "vi"))
# Ca am tinh: gia tri doi that -> van bi loai
NEG = [
    ("Give 7.0 mg.", "Cho 70 mg."),
    ("Fever above 38.5 °C.", "Sốt trên 3,85 °C."),
    ("Give 0.62 mg.", "Cho 6,2 mg."),
    ("Give 500 mg.", "Cho 50 mg."),
    ("Give 1,000 mg.", "Cho 100 mg."),
    ("Give 1,000 mg.", "Cho 1.00 mg."),
    ("Target HbA1c < 7.0%.", "Mục tiêu HbA1c < 7%."),
    ("Give 2.5 mg.", "Cho 25 mg."),
    ("Give 5 mg daily.", "Cho thuốc mỗi ngày."),
]
for j, (s, d) in enumerate(NEG, 32):
    check(f"A{j} doi gia tri '{s}' -> '{d}' VAN BI LOAI", bad(s, d) and bad(s, d, "en", "vi"), repr(check_numbers(s, d, "en", "vi")))
# Chieu nguoc lai vi/fr -> en + cung quy uoc
check("A41 vi 38,5 °C -> en 38.5 °C DUNG", ok("Sốt trên 38,5 °C.", "Fever above 38.5 °C.", "vi", "en")
      and ok("Sốt trên 38,5 °C.", "Fever above 38.5 °C."))
check("A42 vi 1.000 mg -> en 1,000 mg DUNG", ok("Liều 1.000 mg.", "Dose 1,000 mg.", "vi", "en")
      and ok("Liều 1.000 mg.", "Dose 1,000 mg."))
check("A43 fr 2,5 mg -> en 2.5 mg DUNG", ok("Prendre 2,5 mg.", "Take 2.5 mg.", "fr", "en"))
check("A44 fr 1 000,5 -> en 1,000.5 DUNG", ok("Prendre 1 000,5 mg.", "Take 1,000.5 mg.", "fr", "en"))
check("A45 vi 1,125 mg (=1,125) -> en 1.125 mg: MO HO -> BI BAO", bad("Liều 1,125 mg.", "Dose 1.125 mg.", "vi", "en"))
check("A46 vi 7,0 -> en 70 BI BAO", bad("HbA1c < 7,0%.", "HbA1c < 70%.", "vi", "en"))
check("A47 cung quy uoc vi -> fr: 2,5 / 1.000 -> 2,5 / 1 000 DUNG",
      ok("Liều 2,5 mg, 1.000 mg.", "Dose 2,5 mg, 1 000 mg.", "vi", "fr"))
check("A48 cung quy uoc en -> zh: 7.0 / 1,000 giu nguyen DUNG", ok("HbA1c 7.0%, 1,000 mg.", "HbA1c 7.0%，1,000毫克。", "en", "zh"))
check("A48b CJK viet so dinh chu: '给1,000毫克' khong bi coi la ma", ok("Give 1,000 mg.", "给1,000毫克。", "en", "zh"))
check("A49 cung quy uoc en -> zh: 1,000 -> 1.000 BI BAO (zh dung dau cham thap phan)",
      bad("Give 1,000 mg.", "给 1.000 毫克。", "en", "zh"))
check("A50 cung quy uoc vi -> fr: 1,500 -> 1.500 BI BAO", bad("Liều 1,500 g.", "Dose 1.500 g.", "vi", "fr"))
# Giu y nguyen nhung 2 ngon ngu doc khac -> check_paragraph bao "cần kiểm tra" (khong loai)
w = check_paragraph("Give 1,000 mg daily to adults.", "Cho người lớn 1,000 mg mỗi ngày.", "en", "vi")
check("A51 en 1,000 giu nguyen trong ban Viet -> check_numbers cho qua, check_paragraph bao can kiem tra",
      ok("Give 1,000 mg daily to adults.", "Cho người lớn 1,000 mg mỗi ngày.", "en", "vi")
      and any("Cần kiểm tra số 1,000" in x for x in w), str(w))
w = check_paragraph("Give 1,000 mg daily to adults.", "Cho người lớn 1.000 mg mỗi ngày.", "en", "vi")
check("A52 ...doi dung sang 1.000 -> khong canh bao so", not any("số" in x.lower() for x in w), str(w))
check("A53 'auto' ngon ngu = khong biet (khong vo)", ok("Give 7.0 mg.", "Cho 7,0 mg.", "auto", "vi"))
check("A54 so dem theo so lan: 500 x2 -> 1 lan VAN BI LOAI", bad("500 mg then 500 mg.", "500 mg rồi thuốc.", "en", "vi"))
check("A55 classify_warning: canh bao mo ho -> mat_so_tren_file (E-NUM-01)",
      classify_warning(check_numbers("Give 1.500 mg.", "Cho 1,500 mg.", "en", "vi"))[0] == "mat_so_tren_file")
r = compare_numbers("Give 1.500 mg.", "Cho 1,500 mg.", "en", "vi")
check("A56 compare_numbers tra ambiguous [('1.500','1,500')]", r["ambiguous"] == [("1.500", "1,500")], str(r))
for lg in ("en", "fr"):
    rr = render(check_numbers("Give 1.500 mg.", "Cho 1,500 mg.", "en", "vi"), lg)
    check(f"A57-{lg} canh bao mo ho dich sang {lg}, khong con chu tieng Viet",
          not VI_DIACRITIC.search(rr) and "1.500" in rr, rr)
m = check_numbers("Give 7.0 mg.", "Cho 70 mg.", "en", "vi")
check("A58 thong bao thieu so chi ro so bi mat (7.0) va so trong ban dich (70)", "7.0" in m and "70" in m, m)
check("A59 _numbers cu giu API (fix44)", Q._numbers("1 000 mg và 12 345 678") == ["1000", "12345678"]
      and Q._numbers("CD4 500-1500 /uL") == ["4", "500", "1500"])
check("A60 so TOAN KHO tieng Nhat: vi 8,2% -> ja ８．２％ DUNG; ８．５％ BI BAO",
      ok("HbA1c 8,2%.", "ＨｂＡ１ｃは８．２％であった。", "vi", "ja")
      and bad("HbA1c 8,2%.", "ＨｂＡ１ｃは８．５％であった。", "vi", "ja"))
check("A61 ma ICD toan kho Ｅ１１．９ = E11.9 DUNG", ok("Mã E11.9.", "コードＥ１１．９。", "vi", "ja"))
from app.offline_quality import missing_acronyms  # noqa: E402

check("A62 missing_acronyms: ＨｂＡ１ｃ (toan kho) + '150/95mmHg' (dinh so) = con nguyen",
      missing_acronyms("HbA1c 8,2%. Huyết áp 150/95 mmHg.", "ＨｂＡ１ｃは８．２％。血圧は150/95mmHg。") == [])
check("A63 missing_acronyms: that su mat HbA1c VAN bao",
      missing_acronyms("HbA1c 8,2%.", "糖化ヘモグロビンは８．２％。") == ["HbA1c"])

# ====================================================================== B. Translator + Google GIA
print("== B. Translator: ban dau phay thap phan khong roi xuong offline ==")
from app import translator as T  # noqa: E402

LOG = []
_orig_log = T.log_event


def _cap_log(level, code, msg, extra=None, *a, **kw):
    LOG.append((level, code, msg))
    return _orig_log(level, code, msg, extra, *a, **kw)


T.log_event = _cap_log
FAKE = {}


def _fake_google(text, src, dst):
    seq = FAKE.get(text.strip())
    if seq is None:
        raise T.RateLimitedError("429 (gia)")
    return seq


_orig_gt = T._google_translate
T._google_translate = _fake_google


def mk_tr():
    d = tempfile.mkdtemp(prefix="rfg-", dir=_isolate.ROOT)
    s = {
        "translate_provider": "google",
        "translate_fallback": True,
        "translate_free_only": True,
        "translate_delay": 0,
        "google_browser": "app_window",
        "medical_glossary": False,
        "offline_fallback_policy": "offline",
    }
    return T.Translator(s, tm=T.TranslationMemory(os.path.join(d, "tm.db")))


for k, (s, g) in enumerate(PROBE, 1):
    FAKE.clear()
    FAKE[s] = g
    LOG.clear()
    tr = mk_tr()
    try:
        out = tr.translate_paragraph(s, "en", "vi", None, "general")
        err = None
    except Exception as e:  # noqa: BLE001
        out, err = None, e
    check(f"B{k} '{s[:26]}' -> giu ban Google (provider=google, khong E-NUM-01)",
          out == g and tr.last_provider == "google" and not any(c == "E-NUM-01" and "thiếu số" in msg.lower()
                                                               for _l, c, msg in LOG),
          f"out={out!r} provider={tr.last_provider} err={err}")
T._google_translate = _orig_gt
T.log_event = _orig_log

# ====================================================================== C. ly do lech so hien ro
print("== C. Ly do lech so / can kiem tra trong bao cao trang ==")
from app import pdf_translate as PT  # noqa: E402


class StubTr:
    """Translator gia: hanh vi dieu khien duoc (khong mang)."""

    def __init__(self, mode, out=""):
        self.mode, self.out = mode, out
        self.offline_count = 0
        self.review_count = 0
        self.num_reject_count = 0
        self.last_num_reject = ""

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        if self.mode == "kept":
            raise RuntimeError("Thiếu số trong bản dịch: gốc 7.0 - dịch 70 (E-NUM-01)")
        if self.mode == "fallback":
            self.num_reject_count += 1
            self.last_num_reject = "Thiếu số trong bản dịch: gốc 7.0 - dịch 70 (E-NUM-01)"
            self.offline_count += 1
        if self.mode == "review":
            self.review_count += 1
        return self.out

    translate_text = translate_paragraph


rep = PT._new_report("a.pdf", 3)
try:
    PT._translate_one(StubTr("kept"), "Give 7.0 mg.", "en", "vi", None, "general", rep, "Trang 2: b3")
    msg = ""
except RuntimeError as e:
    msg = str(e)
check("C1 giu ban goc vi so lech: loi noi ro 'giữ nguyên bản gốc' + so lech, KHONG ma ky thuat",
      "giữ nguyên bản gốc" in msg and "7.0" in msg and "E-NUM" not in msg, repr(msg))
check("C2 ...dem num_kept_blocks=1", rep["num_kept_blocks"] == 1, str(rep.get("num_kept_blocks")))
txt = PT.format_layout_report(rep)
check("C3 ...bao cao trang co dong 'Đoạn giữ nguyên bản gốc vì số...'", "Đoạn giữ nguyên bản gốc vì số" in txt, txt)
rep = PT._new_report("a.pdf", 3)
out = PT._translate_one(StubTr("fallback", "Cho 7.0 mg."), "Give 7.0 mg.", "en", "vi", None, "general", rep,
                        "Trang 2: b3")
check("C4 ban online bi loai vi so -> dich offline: canh bao noi ro ly do (khong roi im lang)",
      rep["num_fallback_blocks"] == 1 and any("bị loại vì số không khớp" in w and "offline" in w for w in rep["warnings"]),
      str(rep["warnings"]))
check("C5 ...canh bao khong co ma ky thuat E-NUM", not any("E-NUM" in w for w in rep["warnings"]), str(rep["warnings"]))
check("C6 ...van dem offline_blocks (tu dich lai online sau)", rep["offline_blocks"] == 1)
txt = PT.format_layout_report(rep)
check("C7 ...bao cao trang co dong 'bị loại vì số không khớp bản gốc, đã dịch offline'",
      "bị loại vì số không khớp bản gốc, đã dịch offline" in txt, txt)
rep = PT._new_report("a.pdf", 3)
try:
    PT._translate_one(StubTr("kept_other"), "x", "en", "vi", None, "general", rep, "Trang 1: b1")
    other_ok = True
except Exception:  # noqa: BLE001
    other_ok = False
check("C8 khong lech so -> khong them dong so", other_ok and rep["num_kept_blocks"] == 0 and rep["num_fallback_blocks"] == 0)


class RaiseOther(StubTr):
    def translate_paragraph(self, *a, **k):
        raise RuntimeError("Bản dịch còn sót ký tự giữ chỗ (E-PLACE-01)")


try:
    PT._translate_one(RaiseOther("x"), "x", "en", "vi", None, "general", rep, "Trang 1: b1")
    m2 = ""
except RuntimeError as e:
    m2 = str(e)
check("C9 loi khac (E-PLACE-01) di nguyen nhu cu", "E-PLACE-01" in m2 and rep["num_kept_blocks"] == 0, m2)

# ====================================================================== D. co "cần kiểm tra"
print("== D. Co 'cần kiểm tra' trong bao cao + bang QA ==")
rep = PT._new_report("a.pdf", 3)
SRC = "Target HbA1c < 7.0% in most adults."
DST = "Mục tiêu HbA1c dưới 7,0% ở hầu hết người lớn."
PT._translate_one(StubTr("review", DST), SRC, "en", "vi", None, "general", rep, "Trang 2: b5")
it = (rep.get("review_items") or [{}])[0]
check("D1 review_blocks=1 + review_items co trang, cau goc, cau dich, ky hieu '<'",
      rep["review_blocks"] == 1 and it.get("page") == 2 and it.get("src") == SRC and it.get("dst") == DST
      and it.get("symbols") == "<", str(it))
check("D2 canh bao trang 'Cần kiểm tra: ký hiệu < ...' (co dau, khong ma loi)",
      any("Cần kiểm tra: ký hiệu <" in w and "E-NUM" not in w for w in rep["warnings"]), str(rep["warnings"]))
check("D3 canh bao trang KHONG chua noi dung sach (V-43: bao cao copy duoc)",
      not any("HbA1c" in w for w in rep["warnings"]), str(rep["warnings"]))
txt = PT.format_layout_report(rep)
check("D4 bao cao trang co dong '⚑ Đoạn cần kiểm tra ... : 1'", "⚑ Đoạn cần kiểm tra" in txt and ": 1" in txt, txt)
check("D5 symbol_diff: mat % va them <", Q.symbol_diff("7% of 38 °C", "7 của 38 C < x") == ["°", "%", "<"],
      str(Q.symbol_diff("7% of 38 °C", "7 của 38 C < x")))
pages = [
    {"page_no": 0, "ocr_conf": 95, "orig": "Heart failure is common.", "trans": "Suy tim thường gặp.", "warnings": []},
    {"page_no": 1, "ocr_conf": 95, "orig": SRC, "trans": DST, "warnings": [], "needs_review": 1},
]
qr = Q.quality_report(pages)
check("D6 quality_report dem review_paragraphs=1, trang [2], khong XUAT SAC",
      qr["review_paragraphs"] == 1 and qr["review_pages"] == [2] and qr["level"] != "XUAT SAC", str(qr))
for lg, needle in (("vi", "Đoạn cần kiểm tra ký hiệu"), ("en", "Paragraphs to check for medical symbols"),
                   ("fr", "Paragraphes à vérifier")):
    t = Q.format_report(qr, lg)
    att = t.split("\n\n")[1] if "\n\n" in t else t
    check(f"D7-{lg} bao cao chat luong ({lg}) co dong can kiem tra trong 'Cần bạn chú ý', khong ma loi",
          needle in att and "E-NUM" not in att and (lg == "vi" or not VI_DIACRITIC.search(t)), t)
qr0 = Q.quality_report(pages[:1])
check("D8 khong co doan can kiem tra -> khong co dong do", "cần kiểm tra ký hiệu" not in Q.format_report(qr0, "vi"))

# QA contact sheet
import fitz  # noqa: E402
from qa_contact_sheet import make_contact_sheet  # noqa: E402

TMP = tempfile.mkdtemp(prefix="rfg-qa-", dir=_isolate.ROOT)
src_pdf, dst_pdf = os.path.join(TMP, "src.pdf"), os.path.join(TMP, "dst.pdf")
for path, text in ((src_pdf, SRC), (dst_pdf, DST)):
    doc = fitz.open()
    for k in range(8):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((40, 80), f"{text} p{k + 1}", fontsize=11, fontname="helv")
    doc.save(path)
    doc.close()
review = [{"page": 5, "block": "b5", "src": SRC, "dst": DST, "symbols": "<"}]
st = make_contact_sheet(src_pdf, dst_pdf, out_dir=TMP, max_pages=3, review_items=review)
from PIL import Image  # noqa: E402

img = Image.open(st["png"]).convert("RGB")
W, H = img.size
yellow = sum(1 for x in range(0, W, 4) for y in range(H - 120, H, 4) if img.getpixel((x, y)) == (255, 236, 120))
check("D9 QA sheet: trang 5 (co doan can kiem tra) duoc render du khong nam trong trang tu chon",
      5 in st["pages"], str(st["pages"]))
check("D10 QA sheet: khung vang o cuoi anh (pixel vang that)", yellow > 200 and st["review_items"] == 1, f"yellow={yellow}")
lab_y = None
# nhan trang 5 to vang: tim 1 dong co pixel vang o mep trai phia tren khung cuoi
band = [y for y in range(0, H - 200) if img.getpixel((2, y)) == (255, 236, 120)]
check("D11 QA sheet: nhan 'Trang 5' to vang", len(band) >= 10, f"rows={len(band)}")
ck = open(st["checklist"], encoding="utf-8").read()
check("D12 checklist: muc CẦN KIỂM TRA kem cau goc, cau dich, ky hieu",
      "CẦN KIỂM TRA" in ck and SRC in ck and DST in ck and "ký hiệu bị mất/lệch: <" in ck, ck[-400:])
st2 = make_contact_sheet(src_pdf, dst_pdf, out_dir=os.path.join(TMP, "en"), max_pages=3, review_items=review, lang="en")
ck2 = open(st2["checklist"], encoding="utf-8").read()
check("D13 checklist tieng Anh: 'NEEDS REVIEW' + 'Original:' + 'Translation:'",
      "NEEDS REVIEW" in ck2 and "Original: " in ck2 and "Translation: " in ck2)
st3 = make_contact_sheet(src_pdf, dst_pdf, out_dir=os.path.join(TMP, "none"), max_pages=3)
check("D14 khong co doan can kiem tra -> sheet nhu cu (khong khung vang)", st3["review_items"] == 0)

# Office
print("== E. Office: co can kiem tra + ly do so ==")
from docx import Document  # noqa: E402

from app import office as OF  # noqa: E402

dpath = os.path.join(TMP, "a.docx")
dd = Document()
dd.add_paragraph(SRC)
dd.add_paragraph("Give 7.0 mg to adults.")
dd.save(dpath)


class OfficeStub(StubTr):
    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        if "HbA1c" in text:
            self.review_count += 1
            return DST
        self.num_reject_count += 1
        self.offline_count += 1
        self.last_num_reject = "Thiếu số trong bản dịch: gốc 7.0 - dịch 70 (E-NUM-01)"
        return "Cho người lớn 7.0 mg."


orep = OF.translate_office(dpath, os.path.join(TMP, "a-vi.docx"), OfficeStub("x"),
                           {"src_lang": "en", "dst_lang": "vi"})
check("E1 office: review_blocks=1 + review_items (cau goc/dich/ky hieu <)",
      orep["review_blocks"] == 1 and orep["review_items"][0]["src"] == SRC and orep["review_items"][0]["symbols"] == "<",
      str(orep.get("review_items")))
check("E2 office: num_fallback_blocks=1 + canh bao noi ro ly do",
      orep["num_fallback_blocks"] == 1 and any("bị loại vì số không khớp" in w for w in orep["warnings"]),
      str(orep["warnings"]))
check("E3 office: canh bao 'đoạn cần kiểm tra' co dau day du", any("đoạn cần kiểm tra" in w for w in orep["warnings"]))


class OfficeKept(StubTr):
    def translate_text(self, *a, **k):
        raise RuntimeError("Thiếu số trong bản dịch: gốc 7.0 - dịch 70 (E-NUM-01)")


orep = OF.translate_office(dpath, os.path.join(TMP, "b-vi.docx"), OfficeKept("x"), {"src_lang": "en", "dst_lang": "vi"})
check("E4 office: doan giu goc vi so -> canh bao noi ro + dem num_kept_blocks",
      orep["num_kept_blocks"] == 2 and any("giữ nguyên bản gốc" in w for w in orep["warnings"]), str(orep["warnings"]))
check("E5 i18n: 5 khoa moi co du vi/en/fr", all(
    isinstance(i18n.STRINGS[lg].get(k), str)
    for lg in ("vi", "en", "fr")
    for k in ("warn_num_ambiguous", "warn_num_kept_ambiguous", "warn_num_fallback", "warn_num_kept_original",
              "warn_symbol_item")))
check("E6 i18n en/fr cac khoa moi khong co chu tieng Viet", not any(
    VI_DIACRITIC.search(i18n.STRINGS[lg][k])
    for lg in ("en", "fr")
    for k in ("warn_num_ambiguous", "warn_num_kept_ambiguous", "warn_num_fallback", "warn_num_kept_original",
              "warn_symbol_item")))

print()
print(f"PASSED {len(PASSED)}/{len(PASSED) + len(FAILED)}")
if FAILED:
    print("FAILED:", FAILED)
    sys.exit(1)
