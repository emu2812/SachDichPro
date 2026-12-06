"""1.6.8 PMT-1: ky hieu Hy Lap / chi so dinh sat chu ben canh -> 1 don vi giu nguyen (cai dat pmt1_symbol_glue,
MAC DINH TAT). Trang THAT G1/G4 (REPLAYF10 *.src.pdf), ham THAT extract_blocks/_formula_segments/
_restore_formula_placeholders/translate_pdf_layout; bo dich gia tra lai chu gui di (giu placeholder) -> thay
dung khoang cach ma Google nhan duoc. KHONG co Google that (do that: goi PC pc_pmt14).
Chay: python tests/test_pmt1_symbol_glue.py ; SD_SRC=<1.6.7> ... phai FAIL."""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


RP = os.environ.get("PMT1_RP") or "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/REPLAYF10/rp10"
CASES = sorted(glob.glob(RP + "/G[14]_p*_ON"))
check("D0 co trang that G1/G4", len(CASES) >= 10, len(CASES))
check("D1 cai dat mac dinh pmt1_symbol_glue = True (V168-NEXT-4)", C.DEFAULT_SETTINGS.get("pmt1_symbol_glue") is True,
      C.DEFAULT_SETTINGS.get("pmt1_symbol_glue"))
has = hasattr(P, "_PMT1_ON")


def segs(on):
    out = []
    for d in CASES:
        pg = fitz.open(glob.glob(d + "/*.src.pdf")[0])[0]
        for i, b in enumerate(P.extract_blocks(pg)):
            if has:
                P._PMT1_ON = on
            s = P._formula_segments(b)
            if has:
                P._PMT1_ON = False
            if s is not None:
                out.append((os.path.basename(d), i, s[0], list(s[1])))
    return out


off = segs(False)
on = segs(True)
# 1.6.7 that (cay base167) - chu gui di phai GIONG HET khi tat
B167 = os.environ.get("PMT1_B167") or "/home/hatch/workspace/SachDichPro-168/base167"
code = ("import sys,glob,json;sys.path.insert(0,%r);sys.path.insert(0,%r);import _isolate;import fitz;"
        "from app import pdf_translate as P;o=[]\n"
        "for d in %r:\n pg=fitz.open(glob.glob(d+'/*.src.pdf')[0])[0]\n"
        " for i,b in enumerate(P.extract_blocks(pg)):\n  s=P._formula_segments(b)\n"
        "  if s is not None:o.append([d.replace(chr(92),'/').rsplit('/',1)[1],i,s[0],list(s[1])])\nprint(json.dumps(o))") % (
    os.path.dirname(os.path.abspath(__file__)), B167, CASES)
try:
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300,
                         env=dict(os.environ, SD_SRC=B167))
    base = [tuple(x) for x in json.loads(res.stdout.strip().splitlines()[-1])]
except Exception as e:  # noqa: BLE001
    base = None
    print("base err", e, res.stderr[-1500:] if "res" in dir() else "")
def _nh(t):  # PMT-10 (1.6.8, da duyet): chi khac o gach noi cuoi dong ("cell- to-cell" vs "cell- tocell")
    return re.sub(r"[\s\-\u2010]", "", t)


_d = [] if base is None else [(a[:2], a[2][:120], b[2][:120]) for a, b in zip(off, base) if a[2] != b[2] or a[3] != list(b[3])]
_d_bad = [] if base is None else [(a[:2]) for a, b in zip(off, base) if _nh(a[2]) != _nh(b[2]) or a[3] != list(b[3])]
print(f"  TAT vs 1.6.7: {len(_d)} khoi khac, tat ca chi o gach noi (PMT-10): {not _d_bad}")
check("T1 TAT: chu gui dich moi khoi hon hop = 1.6.7 (tru gach noi PMT-10 da duyet) (%d khoi)" % len(off),
      base is not None and len(base) == len(off) and not _d_bad, (_d_bad[:5], len(off), None if base is None else len(base)))
_spans = []
for d in CASES:
    pg = fitz.open(glob.glob(d + "/*.src.pdf")[0])[0]
    _spans += [b["spans"] for b in P.extract_blocks(pg) if b.get("spans")]
check("T1b TAT: _formula_segments = ham 1.6.7 nguyen van (_formula_segments_old) o moi khoi",
      has and all(P._formula_segments({"spans": sp}) == P._formula_segments_old(sp) for sp in _spans), len(_spans))


def restored(s):
    t, ok = P._restore_formula_placeholders(s[2], s[3])
    return re.sub(r"\s+", "", t), ok


lost = [(a[0], a[1]) for a, b in zip(off, on) if restored(a)[0] != restored(b)[0] or not restored(b)[1]]
check("T2 BAT: khoi phuc lai = dung tung ky tu goc (khong mat / khong lap) o moi khoi", has and not lost and len(on) == len(off), lost[:5])
changed = [(a, b) for a, b in zip(off, on) if a[2] != b[2]]
print(f"  khoi hon hop: {len(off)}; doi chu gui khi BAT: {len(changed)}")
m = {(x[0], x[1]): x for x in on}
mu = [x for x in on if x[0] == "G1_p2_ON" and "μg/mL)" in x[3]]
check("T3 BAT: 'μg/mL)' la 1 don vi (truoc: 'μ' + 'g/mL)' -> Google tra 'μ g/mL')", has and len(mu) == 2, [x[3] for x in on if x[0] == "G1_p2_ON"][:8])
check("T4 BAT: khong con 2 placeholder lien nhau cach 1 dau cach o G1_p2",
      has and not any(re.search(r"__SDF\d+__ __SDF\d+__", x[2]) for x in on if x[0] == "G1_p2_ON"))
p3 = [x for x in on if x[0] == "G1_p3_ON" and "cytokines" in x[2]]
check("T5 BAT: chu thuong ('factor‐') KHONG bi gop vao don vi (van gui dich)", has and p3 and "factor‐" in p3[0][2], p3[:1])
p4 = [x for x in on if x[0] == "G1_p4_ON" and "interferons, such as" in x[2]]
check("T6 BAT: dau cham cuoi cau o lai phan gui dich", has and p4 and re.search(r"__SDF\d+__ ?\. This", p4[0][2]), p4[:1])
ab = [f for x in on for f in x[3]]
check("T7 BAT: khong don vi nao chua tu thuong 3+ chu cai", has and not any(
    any(w.islower() for w in re.findall(r"[^\W\d_]{3,}", f)) for f in ab if f not in [g for y in off for g in y[3]]),
    [f for f in ab if any(w.islower() for w in re.findall(r"[^\W\d_]{3,}", f))][:5])


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return "VI " + t  # giu nguyen placeholder nhu Google (khong them / bot cach)

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return "VI " + t


def run(on):
    src = glob.glob(RP + "/G1_p2_ON/*.src.pdf")[0]
    dst = os.path.join(tempfile.mkdtemp(), f"g1p2_{int(on)}.pdf")
    opts = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
    opts["pmt1_symbol_glue"] = bool(on)  # V168-NEXT-4: mac dinh BAT -> TAT phai ghi ro
    P.translate_pdf_layout(src, dst, Tr(), opts)
    d = fitz.open(dst)
    t = d[0].get_text()
    n = sum(1 for _ in d[0].annots() or ())
    return t, n


t0, n0 = run(False)
t1, n1 = run(True)
check("E1 TAT (nhu 1.6.7): ban dich co 'μ g/mL' (loi da thay o G1_p2)", "μ g/mL" in t0, re.findall(r".{0,12}μ.{0,8}", t0)[:6])
check("E2 BAT: ban dich co 'μg/mL', khong con 'μ g/mL'", has and "μg/mL" in t1 and "μ g/mL" not in t1,
      re.findall(r".{0,12}μ.{0,8}", t1)[:6])
# khoi hon hop (duong cong thuc) "α2, L2": TAT -> "α 2," ; BAT -> "α2,". Chu "( α 2, L2" con lai la O BANG
# (duong o bang, khong qua _formula_segments) - ngoai PMT-1, giong nhau o ca 2 lan chay (E3b).
check("E3 BAT: khoi hon hop 'VI γ2,' / 'VI α2,' giu dinh (TAT: 'VI γ 2,')",
      has and "VI γ2," in t1 and "VI α2," in t1 and "VI γ 2," in t0, (re.findall(r"VI .{0,8}", t0)[:8], re.findall(r"VI .{0,8}", t1)[:8]))
check("E3b o bang '( α 2' giong nhau TAT/BAT (PMT-1 khong dong toi duong o bang)",
      t0.count("( α 2") == t1.count("( α 2"), (t0.count("( α 2"), t1.count("( α 2")))
print("  con lai (duong o bang, ngoai PMT-1):", t1.count("( α 2") + t1.count("( μ 2") + t1.count("ε 2,"), "cho")
check("E4 so danh dau vang khong tang khi BAT", n1 <= n0, (n0, n1))
print(f"  annots off={n0} on={n1}")
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
