"""PREP-6b (1.6.8, BO SUNG parent 19:45): PMT-4 the <bN> co CHU SO -> Google bo the thi kiem so bao "thieu so 1, 2"
(so cua the) va loai ban dich DUNG (E-NUM-01). Ham THAT quality.check_numbers + Translator.translate_paragraph THAT
(chi thay translate_raw = cau tra loi Google). Chay: python tests/test_pmt4_tagnum.py ; SD_SRC=<cay cu> -> phai FAIL."""
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import quality as Q  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


S1 = "<b1>Acute fulminant hepatitis</b1> is associated with abnormally rapid clearance of <b2>HBsAg</b2>."
# (1) quality.check_numbers: so cua the khong tinh; so that van tinh
check("Q1 Google bo the -> KHONG bao thieu so", Q.check_numbers(S1, "Viêm gan tối cấp liên quan tới sự thanh thải HBsAg.", "en", "vi") == "",
      Q.check_numbers(S1, "Viêm gan tối cấp liên quan tới sự thanh thải HBsAg.", "en", "vi"))
check("Q2 Google giu the -> khong bao", Q.check_numbers(S1, "<b1>Viêm gan tối cấp</b1> liên quan <b2>HBsAg</b2>.", "en", "vi") == "")
check("Q3 the bi ma hoa &lt;b1&gt; + bo 1 the -> khong bao",
      Q.check_numbers(S1, "&lt;b1&gt;Viêm gan&lt;/b1&gt; liên quan HBsAg.", "en", "vi") == "")
check("Q4 so THAT mat trong doan co the -> VAN bao (5 mg)", "5" in Q.check_numbers("Give <b1>5 mg</b1> twice.", "Cho mg hai lần.", "en", "vi"))
check("Q5 so THAT trong the bi doi (IL-2 -> IL) -> VAN bao", "2" in Q.check_numbers("<b1>IL-2</b1> at 10 units", "<b1>IL</b1> ở 10 đơn vị", "en", "vi"))
check("Q6 chu goc KHONG co cap the ('b1', '<b1' le) -> giu nguyen cach cu (van bao thieu 1)",
      "1" in Q.check_numbers("Use b1 and <b1 for", "Dùng b và cho", "en", "vi"))
check("Q7 number_words_only khong doi khi khong co the", Q.number_words_only("Give 5 mg", "Cho 5 mg", "en", "vi"))


# (2) Translator THAT: Google tra ban dich bo the -> ban dich DUOC NHAN (khong E-NUM-01 / khong dem num_reject)
def make_tr(answer):
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
          "specialty": "general", "libretranslate_url": "", "offline_only": False,
          "offline_fallback_policy": "wait", "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        return answer

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    return tr


ans = "Viêm gan tối cấp có liên quan tới sự thanh thải HBsAg nhanh bất thường."
tr = make_tr(ans)
out, err = None, None
try:
    out = tr.translate_paragraph(S1, "en", "vi")
except Exception as e:  # noqa: BLE001
    err = e
check("T1 Translator: Google bo the -> nhan ban dich Google (khong loai vi 'so')",
      err is None and out == ans and int(getattr(tr, "num_reject_count", 0) or 0) == 0,
      (out, err, getattr(tr, "num_reject_count", 0), getattr(tr, "last_num_reject", None)))
tr2 = make_tr("Cho mg hai lần.")
err2 = None
try:
    o2 = tr2.translate_paragraph("Give <b1>5 mg</b1> twice daily.", "en", "vi")
except Exception as e:  # noqa: BLE001
    err2, o2 = e, None
check("T2 Translator: mat so THAT (5) -> VAN loai / khong nhan ban sai", err2 is not None or o2 != "Cho mg hai lần.", (o2, err2))
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
