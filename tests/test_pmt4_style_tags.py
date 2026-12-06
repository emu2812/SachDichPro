"""1.6.8 PMT-4: dam/nghieng qua ban dich bang the <bN> (cai dat pmt4_style_tags, MAC DINH TAT).
Phan 1: ham that style_tags.build/parse/strip/unit_tags. Phan 2: translate_pdf_layout THAT tren trang that G1 (REPLAYF10
*.src.pdf) voi bo dich gia: KEEP (doi moi tu -> dao nguoc, GIU the), DROP (bo the), JUNK (the bi hong thanh '&lt;b1&gt;').
Do: tu dam/nghieng/mau trong file dich co nam DUNG tren cac tu ben trong the khong. KHONG co Google that.
Chay: python tests/test_pmt4_style_tags.py ; SD_SRC=<1.6.7> ... phai FAIL."""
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

from app import config as C  # noqa: E402
from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400])


check("D1 cai dat mac dinh pmt4_style_tags = False", C.DEFAULT_SETTINGS.get("pmt4_style_tags") is False)
try:
    from app import style_tags as S
except ImportError as e:
    S = None
    check("U0 co module style_tags", False, e)
if S:
    runs = [{"key": (0,), "text": "The ", "units": 9}, {"key": (1,), "text": "RAG", "units": 1},
            {"key": (0,), "text": " gene and ", "units": 2}, {"key": (1,), "text": "Omenn syndrome", "units": 2}]
    b = S.build("The RAG gene and Omenn syndrome.", runs, (0,))
    check("U1 build gan the dung cho", b and b[0] == "The <b1>RAG</b1> gene and <b2>Omenn syndrome</b2>." and b[1] == {1: 1, 2: 3}, b)
    check("U2 chu goc co '<' -> khong gan", S.build("a < b RAG", runs, (0,)) is None)
    check("U3 khong tim thay doan kieu -> khong gan", S.build("Nothing here", runs, (0,)) is None)
    p = S.parse("Gen <b1>RAG</b1> và < b2 >hội chứng Omenn</ b2>.", 2)
    check("U4 parse: the du + Google chen cach trong the", p and p[0] == "Gen RAG và hội chứng Omenn." and
          [p[0][a:c] for _n, a, c in p[1]] == ["RAG", "hội chứng Omenn"], p)
    for nm, t in (("thieu the", "Gen <b1>RAG</b1> và hội chứng Omenn."), ("sai thu tu", "<b2>x</b2> <b1>y</b1>"),
                  ("long nhau", "<b1>a <b2>b</b2></b1>"), ("the rong", "<b1></b1> <b2>b</b2>"),
                  ("thua the", "<b1>a</b1> <b2>b</b2> <b3>c</b3>"), ("the mo khong dong", "<b1>a <b2>b</b2>")):
        check(f"U5 parse tu choi: {nm}", S.parse(t, 2) is None, S.parse(t, 2))
    check("U6 strip go ca the hong", S.strip("a < b1 >RAG</b 1> và <b2>x") == "a RAG và x", S.strip("a < b1 >RAG</b 1> và <b2>x"))
    u, tg = S.unit_tags("Gen RAG và hội chứng Omenn.", [(1, 4, 7), (2, 11, 26)])
    check("U7 unit_tags: don vi trong the", tg == [0, 1, 0, 2, 2, 2], (u, tg))

RP = "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/REPLAYF10/rp10"
PAGES = ["G1_p10_ON", "G1_p1_ON", "G1_p2_ON", "G1_p8_ON"]
TAG = re.compile(r"(<\s*/?\s*b\s*\d+\s*>)", re.I)


def rev(t):
    out = []
    for piece in TAG.split(t):
        if TAG.fullmatch(piece or ""):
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
            o = TAG.sub("", o)
        elif self.mode == "junk":
            o = re.sub(r"<\s*(/?)\s*b\s*(\d+)\s*>", r"&lt;\1b\2&gt;", o)
        return o

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


def styled_words(pdf):
    """{trang: [(tu, kieu)]} kieu = (dam, nghieng, mau) cua span chua tu trong file dich."""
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
    txt = "".join(p.get_text() for p in d)
    return out, n, txt


# tu "phai" co kieu: cac doan kieu khac nen cua khoi gan the duoc (doi qua rev) - ghi tu ban goc
expect = []
for pg_name in PAGES:
    pg = fitz.open(glob.glob(f"{RP}/{pg_name}/*.src.pdf")[0])[0]
    for b in P.extract_blocks(pg):
        if not P._is_mixed_style(b) or P._block_direction(b) or P._formula_segments(b) is not None:
            continue
        t = getattr(P, "_pmt4_build", lambda _b: None)(b)
        if not t:
            continue
        for seg in re.findall(r"<b\d+>(.*?)</b\d+>", t[0]):
            for w in rev(seg).split():
                if re.search(r"[a-z]{3,}", w):  # tu thuong da bi "dich" (dao nguoc) -> cach 1.6.7 khong tim thay
                    expect.append(w.strip(".,;:()"))
print(f"  tu thuong trong doan kieu (sau 'dich'): {len(expect)}")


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
        res[pg_name] = (styled_words(dst), rep)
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
print(f"  tu thuong trong doan kieu co kieu dung trong file dich: TAT={h0}/{len(expect)}  BAT={h1}/{len(expect)}")
_st1 = {}
for _pg, ((words, _n, _t), _r) in on.items():
    for w, s_ in words:
        _st1.setdefault(w.strip(".,;:()"), set()).add(s_)
print("  BAT thieu kieu:", [w for w in expect if not any(x[0] or x[1] for x in _st1.get(w, ()))])
check("E1 BAT + the ve du: kieu dat dung tren tu trong the nhieu hon han cach 1.6.7 (>= 3/4 so tu, TAT <= 1/4)",
      len(expect) >= 10 and h1 >= 0.75 * len(expect) and h0 <= 0.25 * len(expect),
      (h0, h1, len(expect)))
tag_left = [pg for pg, ((_w, _n, t), _r) in on.items() if TAG.search(t)]
check("E2 BAT: khong con the <bN> trong file dich", not tag_left, tag_left)
st_on = {pg: (r or {}).get("pmt4") for pg, (_x, r) in on.items()}
print("  pmt4 (keep):", st_on)
check("E3 BAT keep: moi khoi gan the deu parse dat", all(v and v["ok"] == v["tagged"] for v in st_on.values() if v), st_on)
txt0 = {pg: re.sub(r"\s+", " ", t) for pg, ((_w, _n, t), _r) in off.items()}
txt1 = {pg: re.sub(r"\s+", " ", t) for pg, ((_w, _n, t), _r) in on.items()}
check("E4 BAT keep: CHU trong file dich giong het TAT (chi kieu khac)", all(sorted(txt0[k].split()) == sorted(txt1[k].split()) for k in txt0),
      [k for k in txt0 if sorted(txt0[k].split()) != sorted(txt1[k].split())])
drop = run(True, "drop")
st_d = {pg: (r or {}).get("pmt4") for pg, (_x, r) in drop.items()}
print("  pmt4 (drop):", st_d)
n_tag = sum(v["tagged"] for v in st_d.values() if v)
n0 = sum(x[0][1] for x in off.values())
nd = sum(x[0][1] for x in drop.values())
check("E5 BAT + Google bo the: chu dung (= TAT), moi khoi do TO VANG 'style'", all(
    sorted(re.sub(r"\s+", " ", t).split()) == sorted(txt0[pg].split()) for pg, ((_w, _n, t), _r) in drop.items())
    and nd >= n0 + 1 and all(v["stripped"] == v["tagged"] for v in st_d.values() if v), (n0, nd, n_tag, st_d))
junk = run(True, "junk")
st_j = {pg: (r or {}).get("pmt4") for pg, (_x, r) in junk.items()}
jt = "".join(t for ((_w, _n, t), _r) in junk.values())
print("  junk: '&lt;' trong file:", jt.count("&lt;"), " '<b' trong file:", len(TAG.findall(jt)), re.findall(r".{0,20}(?:&lt;|<\s*/?b\d).{0,10}", jt)[:3])
check("E6 BAT + the bi ma hoa '&lt;b1&gt;': nhan lai the (hoac dich lai), khong lot rac vao file",
      "&lt;" not in jt and "&gt;" not in jt and not TAG.search(jt) and
      all(v["ok"] + v["retrans"] == v["tagged"] for v in st_j.values() if v), st_j)
check("U8 parse nhan the ma hoa HTML", S is not None and S.parse("a &lt;b1&gt;X&lt;/b1&gt; b", 1) is not None)
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
