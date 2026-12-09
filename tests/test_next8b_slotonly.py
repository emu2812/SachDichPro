"""V168-NEXT-8b (A3 live 2026-12-06 18:27-18:37): doan CHI con placeholder sau bao ve (nhan hinh '10 mg/kg' -> '__SD0__')
truoc day van gui Google ('__SD0__' 2 lan lien; lan 2 treo 600 s -> 'het thoi gian cho xac minh' du trang binh thuong).
Ham THAT Translator.translate_paragraph, provider gia dem so lan goi. Chay: python tests/test_next8b_slotonly.py ; SD_SRC=<cay cu> -> FAIL."""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
from app import translator as T  # noqa: E402

R = []


def ok(n, c, i=""):
    R.append((n, bool(c)))
    print(("PASS " if c else "FAIL ") + n + (" | " + str(i) if i else ""))


calls = []


def fake_raw(self, text, src, dst, *a, **k):
    calls.append(text)
    self.last_provider = "google"
    return {"Bệnh nhân dùng __SD0__": "The patient takes __SD0__"}.get(text, text)


T.Translator.translate_raw = fake_raw
T.Translator._inter_request_delay = lambda self, p: 0
tr = T.Translator({"translate_mode": "online_only", "online_only": True, "medical_glossary": True, "tm_enabled": False})
for para in ("10 mg/kg", "(10 mg/kg)", "5 mg; 10 mg"):
    calls.clear()
    out = tr.translate_paragraph(para, "vi", "en", specialty="medical")
    ok(f"'{para}' chi so/lieu -> KHONG gui Google, ban dich = goc", not calls and out == para, (calls, out))
calls.clear()
out = tr.translate_paragraph("Bệnh nhân dùng 10 mg/kg", "vi", "en", specialty="medical")
ok("doan co chu -> van gui Google 1 lan, lieu giu dung", len(calls) == 1 and "10 mg/kg" in (out or ""), (calls, out))
calls.clear()
out = tr.translate_paragraph("IL-2", "vi", "en", specialty="medical")
# FIXLIVE L2 (UNDERSTAND §17-L2): "IL-2" -> "__SD0__-2" = placeholder + so, khong co tu -> KHONG gui (truoc day gui,
# Google tra y nguyen); ban dich = goc.
ok("'IL-2' (slot + so) -> KHONG gui Google, ban dich = goc", not calls and out == "IL-2", (calls, out))
nf = sum(1 for _n, c in R if not c)
print(f"TONG {len(R) - nf}/{len(R)} PASS, {nf} FAIL")
sys.exit(1 if nf else 0)
