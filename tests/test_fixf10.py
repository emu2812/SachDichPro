"""FIX-F10 - REPLAY-F10 (srcF10, PC, model ON, recorded Google answers) findings, frozen list:

1. MAJOR G1 p6: bold box headings ('Antibody production according to Ehrlich', 'Template theories', 'Selection
   theories') sit in ONE PyMuPDF block with their body -> sent/drawn as one paragraph ('Template theories Ehrlich's
   hypothesis...'), line break + bold lost. Rule R3: a wholly-bold (or >= 1.15x larger) line that ends before the
   body = its own unit.
2. MAJOR G2 p2: scan heading 'c. Kiểm soát co giật và co cứng cơ' glued to 'Nguyên tắc:' (ocr_prose_groups,
   _col_right collapsed to the heading's own right edge).
3. Whole sentences: cross-column paragraphs sent in two pieces mid-sentence (G1 p2 'superior at' / 'mediating
   effector functions...'): A ends mid-sentence + B = next body block in reading order (same font, starts lowercase /
   '(' / A ends on 'and','the'...) -> ONE segment, translation split back at a word boundary, each half in its own
   column, no loss, no duplicate.

Real production paths: extract_blocks / translate_pdf_layout (real settings) on the user's real pages; scan grouping
via ocr_prose_groups on the real OCR lines dumped from the PC run. FIXF10_TREE=<srcF10 tree> -> must FAIL.
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import collections  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXF10_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

REL = os.environ.get("FIXEYE_REL") or "/home/hatch/workspace/v166-gate/fix45/final/RELEASE"
SRC_BOOK = os.path.join(REL, "F8REVIEW/G1/in/gate_en10.pdf")
G2P2_DUMP = os.path.join(REL, "REPLAYF10/rp10/G2_p2_ON/blocks_p1_c1.json")
REAL = json.load(open(os.path.join(REL, "FIXEYE3", "settings_base.json"), encoding="utf-8"))
D = os.environ.get("FIXF10_OUT") or tempfile.mkdtemp(prefix="fixf10_")
os.makedirs(D, exist_ok=True)
PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:700]}")


SENT = []


def fake_google(text, src, dst):
    """Deterministic stand-in (no recorded answer exists for the joined segments): every word -> 'vi<word>' so a
    drawn word can be traced back to its source word; numbers kept verbatim."""
    SENT.append(text)
    out = []
    for p in re.split(r"(\n\s*\n)", text):
        if not p.strip() or re.fullmatch(r"\n\s*\n", p):
            out.append(p)
            continue
        out.append(" ".join(("vi" + w) if re.search(r"[^\W\d_]", w) and "__" not in w else w for w in p.split()))
    return "".join(out)


T._google_translate = fake_google
try:
    GB.GOOGLE_PACE.GAP = 0.0
except Exception:  # noqa: BLE001
    pass


def make_tr():
    st = dict(config.DEFAULT_SETTINGS)
    st.update(REAL)
    st.update({"translate_provider": "google", "translate_delay": 0, "libretranslate_url": "",
               "tesseract_path": "", "output_dir": tempfile.mkdtemp(), "ocr_layout_model": False})
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._use_browser = lambda: False
    tr._online_possible = lambda: True
    tr._glitch_sleep = lambda s: None
    return tr, st


def one_page(idx, name):
    d = fitz.open(SRC_BOOK)
    n = fitz.open()
    n.insert_pdf(d, from_page=idx, to_page=idx)
    out = os.path.join(D, name)
    n.save(out)
    return out


def run_pdf(src):
    SENT.clear()
    tr, st = make_tr()
    dst = src[:-4] + "-out.pdf"
    opts = dict(st, src_lang="auto", dst_lang="vi", specialty="medical", medical_glossary=True, overwrite=True)
    rep = P.translate_pdf_layout(src, dst, tr, opts, "tesseract")
    return dst, rep


def segs():
    return [" ".join(x.split()) for s in SENT for x in re.split(r"\n\s*\n", s) if x.strip()]


# ---------------------------------------------------------------- 1: G1 p6 bold box headings own units
p6 = one_page(5, "g1p6.pdf")
blk = P.extract_blocks(fitz.open(p6)[0])
HEADS = ("Antibody production according to Ehrlich", "Template theories", "Selection theories")
for h in HEADS:
    own = [b for b in blk if " ".join(b["text"].split()) == h]
    check(f"F10-1 extract_blocks: bold heading '{h}' is its OWN block (not glued to body)", len(own) == 1,
          [b["text"][:70] for b in blk if h.split()[0] in b["text"]])
    check(f"F10-1 heading '{h}' block is bold", bool(own) and own[0]["bold"], own[:1])
dst6, rep6 = run_pdf(p6)
ss = segs()
for h in HEADS:
    check(f"F10-1 segment sent for '{h}' is the heading alone (no body glued)",
          any(x == h or x == h + "." for x in ss) and not any(x.startswith(h + " ") for x in ss),
          [x[:80] for x in ss if x.startswith(h.split()[0])])
O6 = fitz.open(dst6)[0]
bold_drawn = [sp["text"] for b in O6.get_text("dict")["blocks"] for ln in b.get("lines", ()) for sp in ln["spans"]
              if (sp["flags"] & 16 or re.search(r"bold", sp["font"], re.I)) and "viTemplate" in sp["text"]]
check("F10-1 output: translated 'Template theories' heading drawn BOLD", bool(bold_drawn), bold_drawn)
body_bold = [sp["text"] for b in O6.get_text("dict")["blocks"] for ln in b.get("lines", ()) for sp in ln["spans"]
             if (sp["flags"] & 16 or re.search(r"bold", sp["font"], re.I)) and "viEhrlich’s" in sp["text"]]
check("F10-1 output: body 'Ehrlich's hypothesis...' NOT drawn bold", not body_bold, body_bold)

# ---------------------------------------------------------------- 2: G2 p2 scan heading never glued
d2 = json.load(open(G2P2_DUMP, encoding="utf-8"))
SB = []
for b in d2["blocks"]:
    nb = {"bbox": b["bbox"], "text": b["text"], "conf": b["conf"]}
    for k in b["keys"]:
        if k not in nb and not k.startswith("layout"):
            nb[k] = True
    nb["words"] = [{"text": w[0], "conf": w[1], "bbox": w[2]} for w in b["words"]]
    SB.append(nb)
inn = next(i for i, b in enumerate(SB) if b["text"].startswith("Nguyên tắc"))
ih = inn - 1  # the heading line right above 'Nguyên tắc:' (the page also lists c./d./e. in its outline at the top)
check("F10-2 data: line above 'Nguyên tắc:' is the heading 'c. Kiểm soát co giật…'",
      SB[ih]["text"].startswith("c. Kiểm soát co giật"), SB[ih]["text"])
def prose(blocks):
    """Same grouping order as the scan overlay (_overlay_ocr_blocks): titles, value rows, row tables, ruled cells,
    then prose groups over the rest; rule mask = the real one dumped from the PC run."""
    try:
        import numpy as np
        from PIL import Image
        rules = np.asarray(Image.open(G2P2_DUMP.replace("blocks_", "rules_").replace(".json", ".png"))) > 0
    except Exception:  # noqa: BLE001
        rules = None
    ing = {i for g in P.ocr_title_groups(blocks) for i in g}
    rows = P.ocr_row_anchored(blocks, exclude=ing)
    rt = P.ocr_row_table(blocks, exclude=set(ing) | rows, rules=rules)
    cells = P.ocr_cell_groups(blocks, rules, exclude=set(ing) | rows | set(rt or ()))
    return P.ocr_prose_groups(blocks, exclude=set(ing) | rows | set(rt or ()) | {i for g in cells for i in g},
                              rules=rules)


groups = prose(SB)
check("F10-2 ocr_prose_groups: 'c. Kiểm soát co giật…' NOT in the same group as 'Nguyên tắc:'",
      not any(ih in g and inn in g for g in groups), [g for g in groups if ih in g or inn in g])
# general rule (synthetic, same geometry as the real lines): lettered / numbered / roman heading + Uppercase line
for head in ("b. Trung hòa độc tố", "4.2. Điều trị cụ thể", "II. Chẩn đoán xác định"):
    syn = [dict(SB[k]) for k in range(len(SB))]
    syn[ih] = dict(syn[ih], text=head)
    g2 = prose(syn)
    check(f"F10-2 heading '{head}' + 'Nguyên tắc:' never one group", not any(ih in g and inn in g for g in g2))
# real body paragraphs on the page still group (no regression): 'Globulin…' paragraph lines 12-16
check("F10-2 body paragraph lines 12..16 still one group", any(set(range(12, 17)) <= set(g) for g in groups), groups)

# ---------------------------------------------------------------- 3: cross-column sentence sent whole
p2 = one_page(1, "g1p2.pdf")
dst2, rep2 = run_pdf(p2)
ss = segs()
joined = [x for x in ss if "superior at mediating effector functions" in x.replace("\xad", "")]
check("F10-3 G1 p2: 'generally superior at' + 'mediating effector functions…' sent as ONE segment", bool(joined),
      [x[-60:] for x in ss if "superior at" in x] + [x[:60] for x in ss if x.startswith("mediating")])
check("F10-3 G1 p2: no segment ends mid-sentence with 'superior at'",
      not any(x.replace("\xad", "").rstrip().endswith("superior at") for x in ss))
O2 = fitz.open(dst2)[0]
SP2 = fitz.open(p2)[0]
A = B = None
for b in P.extract_blocks(SP2):
    if b["text"].rstrip().endswith("superior at"):
        A = fitz.Rect(b["bbox"])
    if b["text"].startswith("mediating effector"):
        B = fitz.Rect(b["bbox"])
wd = O2.get_text("words")
inA = [w[4] for w in wd if A is not None and fitz.Rect(w[:4]).intersects(A)]
inB = [w[4] for w in wd if B is not None and fitz.Rect(w[:4]).intersects(B)]
check("F10-3 first half drawn in the LEFT column frame (A has translated words)", any(w.startswith("vi") for w in inA))
check("F10-3 second half drawn in the RIGHT column frame (B has translated words, B's 'IgG4.' there)",
      any(w.startswith("vi") for w in inB) and any("IgG4" in w for w in inB), inB[:40])
# no loss, no duplicate: every source word of A+B appears exactly as often in the output as in the source
src_ab = " ".join(b["text"] for b in P.extract_blocks(SP2)
                  if b["text"].rstrip().endswith("superior at") or b["text"].startswith("mediating effector"))
need = collections.Counter("vi" + w for w in re.findall(r"[^\W\d_][\w‐-]*", src_ab.replace("\xad", ""))
                           if len(w) >= 4)
have = collections.Counter(re.sub(r"[^\w‐-]", "", w) for w in (inA + inB) if True)
have_page = collections.Counter(re.sub(r"[^\w‐-]", "", w) for w in O2.get_text("text").replace("\xad", "").split())
# 'complement activation' -> medical glossary term 'hoạt hóa bổ thể' (app glossary, correct) - not a loss
lost = [w for w, n in need.items() if have_page.get(re.sub(r"[^\w‐-]", "", w), 0) < n
        and w not in ("vicomplement", "viactivation")]
check("F10-3 no word of A+B lost in the output", not lost, lost[:12])
dup = [w for w, n in need.items() if have.get(re.sub(r"[^\w‐-]", "", w), 0) > n]
check("F10-3 no duplicated half (no word of A+B drawn more often inside A+B frames than in the source)", not dup,
      dup[:12])
pc = (rep2.get("page_coverage") or {}).get(1) or (rep2.get("page_coverage") or {}).get("1") or {}
check("F10-3 page still complete, nothing kept original", int(pc.get("kept", 0) or 0) == 0, pc)

# split helper keeps every block's digits with its own half
sp = P._xcol_split_trans("một hai ba 1894 bốn năm sáu bảy 2010 tám", "aa bb cc 1894 dd", "ee ff 2010 gg") \
    if hasattr(P, "_xcol_split_trans") else None
check("F10-3 _xcol_split_trans: each half keeps its own block's numbers",
      sp is not None and "1894" in sp[0] and "2010" in sp[1], sp)

# ---------------------------------------------------------------- 4: yellow marks the doubtful words' lines only
# REPLAY-F10 G2 p2 (real recorded paragraph): only the line '- Diazepam: lieu thuong dung...' had a doubtful word
# ('uông'), yet the yellow went on 4 of 5 translated lines because the correctly read word 'Diazepam' recurs there.
def _t4():
    R = fitz.Rect
    blocks = [{"text": "- Diazepam: liều thường dùng từ 2-7 mg/kg/24h, chia 4 lần"},
              {"text": "mg), hoặc kết hợp cả uông và cả tiêm. Không nên dùng"},
              {"text": "diazepam quá 240 mg/ngày. Khi dùng liều cao phải hỗ trợ"},
              {"text": "thông khí cho bệnh nhân. Diazepam tiêm tĩnh mạch"},
              {"text": "phải tiêm chậm."}]
    drawn = {0: [(R(10, 10, 300, 20), "- Diazepam: usual dose from 2-7 mg/kg/24h, divided")],
             1: [(R(10, 22, 300, 32), "mg), or a combination of both oral and injection.")],
             2: [(R(10, 34, 300, 44), "diazepam/day. When using high doses, ventilation")],
             3: [(R(10, 46, 300, 56), "Diazepam parenteral administration must be slow.")],
             4: [(R(10, 58, 300, 68), "support for patients.")]}
    g = [0, 1, 2, 3, 4]
    try:
        rs = P._flag_drawn_rects(blocks, 1, g, drawn, ["uông"])
    except TypeError as e:
        rs = None
        check("F10-4 _flag_drawn_rects takes the line's doubtful words", False, repr(e))
        return
    ys = sorted(round(r.y0) for r in rs)
    check("F10-4 doubtful line 2 of 5 -> yellow on its own translated slot (y=22)", 22 in ys, ys)
    check("F10-4 correctly read 'Diazepam' elsewhere does NOT pull yellow onto lines 1/3/4 (<= 2 lines)",
          len(ys) <= 2 and 46 not in ys and 10 not in ys, ys)
    # a doubtful word kept verbatim in the translation is still found on whichever drawn line holds it
    rs2 = P._flag_drawn_rects(blocks, 4, g, drawn, ["Diazepam"])
    check("F10-4 doubtful word kept verbatim -> its drawn line is yellow too", any(round(r.y0) == 46 for r in rs2),
          [r.y0 for r in rs2])


_t4()

print()
print(f"{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
sys.exit(1 if FAILS else 0)
