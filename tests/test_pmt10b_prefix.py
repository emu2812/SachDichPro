"""PREP-6b (1.6.8) PMT-10 bo sung: hyphen_keep THAT (layout) - tien to + dang trong sach + moi loai gach + hau to.
Ca that: PC 19:45 (hold_en4 p2 'homo-|dimerization', gate_en10 p10 'pre-|vent') va Roitt b01 ca cuon (VM).
Chay: python tests/test_pmt10b_prefix.py ; SD_SRC=<cay cu> -> phai FAIL."""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import layout as L  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:200])


# sach gia lap: cach viet O GIUA DONG trong chinh cuon sach (luat b)
BOOK = ["we prevent this", "antibody and antigen", "the antibody", "is present here", "interaction of",
        "multiple cells", "underlying cause", "anti\u2010self T cells", "anti\u2010self reactivity",
        "anti\u2010self clones", "an antiself", "output"]
forms = L.BookHyphenForms(lambda: BOOK)
J = [("homo-", "dimerization"), ("pre-", "vent"), ("anti-", "body"), ("pre-", "sent"), ("inter-", "action"),
     ("multi-", "ple"), ("under-", "lying"), ("tell-", "ingly"), ("\u03b1\u2010galactosylcera-", "mide"),
     ("\u03b1\u2010galacto-", "sylceramide"), ("IL\u201013\u2010pro-", "ducing"), ("out-", "put")]
for a, b in J:
    check(f"noi '{a}|{b}'", L.hyphen_keep(a, b, forms=forms) is False, L.hyphen_keep(a, b, forms=forms))
K = [("anti-", "self"), ("antigen-", "presenting"), ("Double-", "positive"), ("NK-", "mediated"), ("IL-", "2"),
     ("T-", "cell"), ("auto-", "oxidation"), ("pre-", "existing"), ("complement-", "mediated"), ("to-", "cell"),
     ("exposure-", "prone")]
for a, b in K:
    check(f"giu gach '{a}|{b}'", L.hyphen_keep(a, b, forms=forms) is True, L.hyphen_keep(a, b, forms=forms))
# trang scan: KHONG doi (chi a+b, khong quyet duoc -> giu gach) - 'homo-' / 'tell-' khong noi khi scan
check("scan: 'homo-|dimerization' giu gach (khong doan chu)", L.hyphen_keep("homo-", "dimerization", scan=True))
check("scan: 'tell-|ingly' giu gach (khong doan chu)", L.hyphen_keep("tell-", "ingly", scan=True))
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
