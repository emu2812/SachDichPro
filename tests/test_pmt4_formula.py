"""PREP-8 PMT-4b: dam/nghieng qua ban dich cho khoi HON HOP chu + cong thuc noi dong (the <bN> + giu cho __SDFn__ cung
luc), cai dat pmt4_style_tags (MAC DINH TAT). translate_pdf_layout THAT tren 3 trang that G1 (REPLAYF10 *.src.pdf:
p10, p1, p8 = 9 khoi co the: 2 duong giu cho cong thuc + 7 duong atom chi so), bo dich gia (dao nguoc tu, GIU the + giu cho). KHONG co Google that
(do Google that = goi PC/replay rieng). Chay: python tests/test_pmt4_formula.py ; SD_SRC=<cay cu> -> E1 FAIL."""
import glob
import os
import re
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
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


RP = "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/REPLAYF10/rp10"
PAGES = ["G1_p10_ON", "G1_p1_ON", "G1_p8_ON"]
KEEP = re.compile(r"(<\s*/?\s*b\s*\d+\s*>|__SDF\d+__)", re.I)


def rev(t):
    out = []
    for piece in KEEP.split(t):
        if KEEP.fullmatch(piece or ""):
            out.append(piece)
        else:
            out.append(re.sub(r"[A-Za-z]{2,}", lambda m: m.group(0)[::-1].lower(), piece))
    return "".join(out)


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}
    mode = "keep"

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        o = rev(t)
        if self.mode == "drop":
            o = re.sub(r"<\s*/?\s*b\s*\d+\s*>", "", o)
        elif self.mode == "dupph" and "<b" in o:
            o = re.sub(r"(__SDF0__)", r"\1 \1", o, count=1)  # Google nhan doi giu cho (chi ban co the)
        return o

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


def styled(pdf):
    d = fitz.open(pdf)
    out = []
    for pg in d:
        for bl in pg.get_text("dict")["blocks"]:
            for ln in bl.get("lines", []):
                for sp in ln["spans"]:
                    f = sp["font"].lower()
                    st = (bool(sp["flags"] & 16) or "bold" in f, bool(sp["flags"] & 2) or "italic" in f or "oblique" in f)
                    for w in sp["text"].split():
                        out.append((w, st))
    n = sum(1 for p in d for _ in (p.annots() or ()))
    return out, n, "".join(p.get_text() for p in d)


expect, formulas_all = [], []
for pg_name in PAGES:
    pg = fitz.open(glob.glob(f"{RP}/{pg_name}/*.src.pdf")[0])[0]
    for b in P.extract_blocks(pg):
        s = P._formula_segments(b)
        if s is None or not P._is_mixed_style(b) or P._block_direction(b):
            continue
        f = getattr(P, "_pmt4_build_formula", None)
        t = f(b, s[0]) if f else None
        if not t:
            continue
        formulas_all += [x.strip() for x in s[1] if x.strip()]
        for seg in re.findall(r"<b\d+>(.*?)</b\d+>", t[0][0]):
            for w in rev(seg).split():
                if re.search(r"[a-z]{3,}", w):
                    expect.append(w.strip(".,;:()"))
print(f"  tu thuong trong doan kieu cua khoi co cong thuc: {len(expect)}; cong thuc: {len(formulas_all)}")


def run(on, mode):
    res = {}
    for pg_name in PAGES:
        src = glob.glob(f"{RP}/{pg_name}/*.src.pdf")[0]
        dst = os.path.join(tempfile.mkdtemp(), f"{pg_name}_{int(on)}_{mode}.pdf")
        opts = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
        if on:
            opts["pmt4_style_tags"] = True
        tr = Tr()
        tr.mode = mode
        rep = P.translate_pdf_layout(src, dst, tr, opts)
        res[pg_name] = (styled(dst), rep)
    return res


def hit(res):
    st = {}
    for _pg, ((words, _n, _t), _r) in res.items():
        for w, s in words:
            st.setdefault(w.strip(".,;:()"), set()).add(s)
    return sum(1 for w in expect if any(x[0] or x[1] for x in st.get(w, ())))


off = run(False, "keep")
on = run(True, "keep")
h0, h1 = hit(off), hit(on)
print(f"  co kieu dung: TAT={h0}/{len(expect)}  BAT={h1}/{len(expect)}")
check("E1 BAT: kieu dat dung tren tu trong the cua khoi co cong thuc (>= 3/4, TAT <= 1/4)",
      len(expect) >= 10 and h1 >= 0.75 * len(expect) and h0 <= 0.25 * len(expect), (h0, h1, len(expect)))
t0 = {k: re.sub(r"\s+", " ", t) for k, ((_w, _n, t), _r) in off.items()}
t1 = {k: re.sub(r"\s+", " ", t) for k, ((_w, _n, t), _r) in on.items()}
check("E2 BAT: CHU trong file dich giong het TAT (chi kieu khac; cong thuc khong mat/them)",
      all(sorted(t0[k].split()) == sorted(t1[k].split()) for k in t0),
      [k for k in t0 if sorted(t0[k].split()) != sorted(t1[k].split())])
check("E3 BAT: khong con the <bN> / giu cho __SDF trong file", not any(KEEP.search(t) for t in t1.values()))
allt1 = " ".join(t1.values())
check("E4 BAT: moi cong thuc cua khoi gan the van co trong file", all(f in allt1.replace(" ", "") or f in allt1
                                                                     for f in (x.replace(" ", "") for x in formulas_all)),
      [f for f in formulas_all if f.replace(" ", "") not in allt1.replace(" ", "")])
st_on = {pg: (r or {}).get("pmt4") for pg, (_x, r) in on.items()}
print("  pmt4 (keep):", st_on)
check("E5 BAT keep: moi khoi co cong thuc gan the -> khoi phuc the+cong thuc dat (ca 2 duong)",
      sum((v or {}).get("formula_ok", 0) for v in st_on.values()) >= 1
      and sum((v or {}).get("atom_ok", 0) for v in st_on.values()) >= 1
      and all(not (v or {}).get("formula_untag") and not (v or {}).get("atom_untag") for v in st_on.values()), st_on)
dup = run(True, "dupph")
st_d = {pg: (r or {}).get("pmt4") for pg, (_x, r) in dup.items()}
nd0 = sum(x[0][1] for x in off.values())
ndd = sum(x[0][1] for x in dup.values())
print("  pmt4 (dupph):", st_d, "ghi chu TAT", nd0, "dupph", ndd)
check("E6 Google nhan doi giu cho trong ban co the: bo the + TO VANG 'style' (khong lot 2 cong thuc khong dau)",
      sum((v or {}).get("formula_untag", 0) for v in st_d.values()) >= 1
      and sum((v or {}).get("atom_untag", 0) for v in st_d.values()) >= 1 and ndd >= nd0 + 2, (st_d, nd0, ndd))
drop = run(True, "drop")
td = {k: re.sub(r"\s+", " ", t) for k, ((_w, _n, t), _r) in drop.items()}
check("E7 Google bo the: chu giong TAT, khong rac", all(sorted(td[k].split()) == sorted(t0[k].split()) for k in t0)
      and not any(KEEP.search(t) for t in td.values()), [k for k in t0 if sorted(td[k].split()) != sorted(t0[k].split())])
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
