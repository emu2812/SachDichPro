"""PREP-8 0b muc 1/3/4: ban ghi cau truc Word (MAC DINH TAT, opts word_struct_dir) them: 'join' (doan noi vat cot -
1 ma chung cho 2 nua), 'trans_runs' (kieu chu DA VE that: dam/nghieng/chi so tren-duoi doc lai tu PDF dich),
'flag_rects' (khung vang cham doan, de Word to vang dung tu). Ham THAT translate_pdf_layout tren trang that G1 p8 + p1
(REPLAYF10; p8 co cap cau vat cot + CD8⁺/CD4⁺ + chu dam), bo dich gia (dao tu thuong, giu the/giu cho), PMT-4 BAT.
Kiem them: PDF dich GIONG HET khi bat/tat ban ghi (ban ghi khong doi file dich).
Chay: python tests/test_ws_struct2.py ; SD_SRC=<cay cu> -> FAIL."""
import glob
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC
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


RP = _PP.rp10()
KEEP = re.compile(r"(<\s*/?\s*b\s*\d+\s*>|__SDF?\d+__)", re.I)


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        return "".join(p if KEEP.fullmatch(p or "") else re.sub(r"\b[a-z]{3,}\b", lambda m: m.group(0)[::-1], p)
                       for p in KEEP.split(t))

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


recs, pdfs = [], {}
_pg_chars, _rec_chars = {}, {}
for name in ("G1_p8_ON", "G1_p1_ON"):
    src = glob.glob(f"{RP}/{name}/*.src.pdf")[0]
    for ws in (False, True):
        td = tempfile.mkdtemp()
        out = os.path.join(td, f"{name}.pdf")
        o = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "pmt4_style_tags": True}
        if ws:
            o["word_struct_dir"] = td
        rep = P.translate_pdf_layout(src, out, Tr(), o)
        if ws:
            _pg_chars[name] = re.sub(r"\s", "", "".join(p.get_text() for p in fitz.open(out)))
        pdfs[(name, ws)] = [(p.get_text("rawdict", sort=False), ) and p.get_text() for p in fitz.open(out)]
        if ws:
            js = glob.glob(os.path.join(td, "*.sdstruct.json"))
            if js:
                for pg in json.load(open(js[0], encoding="utf-8"))["pages"].values():
                    recs += pg["records"]
                    _rec_chars[name] = re.sub(r"\s", "", "".join(r.get("trans_text", "") for r in pg["records"]))
check("W1 PDF dich giong het khi bat/tat ban ghi", all(pdfs[(n, False)] == pdfs[(n, True)] for n in ("G1_p8_ON", "G1_p1_ON")))
joins = {}
for r in recs:
    if r.get("join"):
        joins.setdefault(r["join"]["id"], []).append(r["join"]["part"])
print("  join:", joins)
check("W2 doan noi vat cot co ma 'join' chung cho DU 2 nua (a+b)", joins and all(sorted(v) == ["a", "b"] for v in joins.values()), joins)
tr_ = [r for r in recs if r.get("status") == "translated"]
with_runs = [r for r in tr_ if r.get("trans_runs")]
check("W3 moi doan da dich co trans_runs, ghep lai = trans_text (bo khoang trang)", tr_ and len(with_runs) == len(tr_) and all(
    re.sub(r"\s", "", "".join(x["text"] for x in r["trans_runs"])) == re.sub(r"\s", "", r["trans_text"]) for r in with_runs),
    [(r["id"], r["trans_text"][:40]) for r in tr_ if r not in with_runs or re.sub(r"\s", "", "".join(x["text"] for x in r.get("trans_runs") or [])) != re.sub(r"\s", "", r["trans_text"])][:4])
dups = []
for r in tr_:
    for q in tr_:
        if q is not r and len(q["trans_text"]) >= 25 and q["trans_text"] in r["trans_text"]:
            dups.append((r["id"], q["id"], q["trans_text"][:30]))
check("W7 khong ho so nao chua NGUYEN chu cua ho so khac (Word khong lap chu)", not dups, dups[:4])
from collections import Counter  # noqa: E402

for n in _pg_chars:
    a, b = Counter(_pg_chars[n]), Counter(_rec_chars.get(n, ""))
    print(f"  {n}: ky tu tren PDF dich {sum(a.values())}, trong ban ghi {sum(b.values())}, thieu {sum((a - b).values())}, thua {sum((b - a).values())}")
check("W8 ky tu tren PDF dich == ky tu trong ban ghi (thieu 0, THUA 0 = khong lap chu)", _pg_chars and all(
    Counter(_pg_chars[n]) == Counter(_rec_chars.get(n, "")) for n in _pg_chars))
_runs = {}
for r in recs:
    for x in r.get("trans_runs") or []:
        if x.get("bbox") and x["text"].strip():
            _runs.setdefault((r["id"][:5], tuple(x["bbox"]), x["text"]), set()).add(r["id"])
_dup = [k for k, v in _runs.items() if len(v) > 1]
check("W9 moi manh chu da ve thuoc DUNG 1 ho so (khong lap chu trong Word)", not _dup, _dup[:4])
sup = [(r["id"], x["text"]) for r in with_runs for x in r["trans_runs"] if x["script"] == "sup"]
bold = [(r["id"], x["text"]) for r in with_runs for x in r["trans_runs"] if x["bold"] and r["style"].get("bold") is False]
print("  sup:", sup[:8], "\n  dam trong doan thuong:", bold[:6])
check("W4 chi so tren CD8⁺/CD4⁺ ghi script='sup' (>= 3 cho, chu '+' hoac '⁺')", len([s for s in sup if s[1].strip() in ("+", "⁺")]) >= 3, sup[:10])
check("W5 chu dam trong doan thuong (PMT-4) ghi bold=True (>= 3 manh)", len(bold) >= 3, bold[:6])
fl = [r for r in recs if r.get("flags")]
check("W6 doan co co vang -> flag_rects khong rong, cung ly do", fl and all(r.get("flag_rects") and
      {x[-1] for x in r["flag_rects"]} == set(r["flags"]) for r in fl), [(r["id"], r["flags"], r.get("flag_rects")) for r in fl][:3])
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
