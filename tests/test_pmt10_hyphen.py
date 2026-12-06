"""PMT-10 (1.6.8): gach noi cuoi dong - mot luat chung cho moi duong.

Goi HAM THAT cua app (extract_blocks, _join_line_text, _join_prose, merge_hyphenated,
_formula_segments tren med5 tr.545) voi thiet lap mac dinh.
Chay:  python tests/test_pmt10_hyphen.py            (cay hien tai)
       SD_SRC=/duong/dan/cay_cu python tests/test_pmt10_hyphen.py   (chung minh 2 chieu:
       cay 1.6.7 phai FAIL cac ca IL-2/HLA-DR/T-cell/well-known scan).
"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys
import tempfile
import warnings

warnings.filterwarnings("ignore")
SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import layout as L  # noqa: E402
from app import pdf_translate as PT  # noqa: E402

FAILS = []
N = [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


# 1) Duong chu so: extract_blocks tren PDF tong hop (cung noi dung repro 02/12)
lines = [
    "Activated helper cells secrete IL-",
    "2 and the antigen-",
    "presenting cells express HLA-",
    "DR molecules; the T-",
    "cell receptor binds TNF-",
    "alpha. B-",
    "lymphocytes are MHC-",
    "restricted and complement-",
    "mediated lysis needs treat-",
    "ment of well-",
    "known CD4-",
    "positive cells at 5-",
    "10 mg doses.",
]
d = fitz.open()
p = d.new_page(width=320, height=260)
y = 24
for ln in lines:
    p.insert_text((20, y), ln, fontsize=10)
    y += 12
tmp = os.path.join(tempfile.gettempdir(), "pmt10_dig.pdf")
d.save(tmp)
txt = " ".join(b["text"] for b in PT.extract_blocks(fitz.open(tmp)[0]))
for want in ["IL-2", "HLA-DR", "T-cell", "TNF-alpha", "B-lymphocytes", "MHC-restricted",
             "antigen-presenting", "complement-mediated", "treatment", "well-known",
             "CD4-positive", "5-10 mg"]:
    check(f"chu so extract_blocks: '{want}'", want in txt, txt)
for bad in ["IL2", "HLADR", "Tcell", "antigenpresenting", "treat-ment", "wellknown"]:
    check(f"chu so extract_blocks: khong co '{bad}'", bad not in txt.replace("IL-2", ""), txt)

# 2) _join_line_text (duong chi so tren/duoi / noi dong khac)
for a, b, want in [("secrete IL-", "2 production", "secrete IL-2 production"),
                   ("the T-", "cell", "the T-cell"),
                   ("TNF-", "α levels", "TNF-α levels"),
                   ("needs treat-", "ment", "needs treatment"),
                   ("polypep\xad", "tide", "polypeptide"),
                   ("alemtu-", "zumab", "alemtuzumab"),
                   ("thrombocyto-", "penia", "thrombocytopenia")]:
    got = PT._join_line_text(a, b)
    check(f"_join_line_text {a!r}+{b!r} -> {want!r}", got == want, got)

# 3) Duong scan: _join_prose (chi luat a+b, khong doan; khong quyet duoc -> giu gach)
for parts, want in [(["the well-", "known fact"], "the well-known fact"),
                    (["the T-", "cell receptor"], "the T-cell receptor"),
                    (["secrete IL-", "2 now"], "secrete IL-2 now"),
                    (["HLA-", "DR"], "HLA-DR"),
                    (["polypep\xad", "tide"], "polypeptide"),
                    # luat (b): dang lien "treatment" co trong chinh doan -> noi
                    (["early treatment helps; treat-", "ment again"], "early treatment helps; treatment again"),
                    (["Bệnh nhân", "sốt cao"], "Bệnh nhân sốt cao")]:
    got = PT._join_prose(parts)
    check(f"_join_prose {parts!r} -> {want!r}", got == want, got)
# scan khong doan chu: khong co dang nao trong trang -> GIU gach (khong noi thanh tu)
got = PT._join_prose(["the treat-", "ment"])
check("_join_prose scan khong doan: 'treat-'+'ment' (khong co dang nao) -> giu 'treat-ment'",
      got == "the treat-ment", got)

# 4) merge_hyphenated (duong OCR blocks_to_text)
got = L.merge_hyphenated("secrete IL-\n2 and well-\nknown")
check("merge_hyphenated: IL-2 / well-known", got == "secrete IL-2 and well-known", got)

# 5) hyphen_keep: luat (a)
hk = getattr(L, "hyphen_keep", None)
check("layout.hyphen_keep ton tai", hk is not None)
if hk:
    for st, nx, want in [("IL-", "2", True), ("HLA-", "DR", True), ("T-", "cell", True),
                         ("Interferon-", "α", True), ("5-", "10", True), ("anti-", "body", True),
                         ("treat-", "ment", False), ("lympho-", "cytes", False),
                         ("antigen-", "presenting", True), ("complement-", "mediated", True),
                         # that tren med5 (Roitt): ngat tu mem phai NOI
                         ("immunocom-", "promised", False), ("dysgammaglobuline-", "mia", False)]:
        check(f"hyphen_keep({st!r},{nx!r}) == {want}", hk(st, nx) == want, hk(st, nx))

# 6) Sach that (may ao, so bo): moi cap gach cuoi dong tren med5 (5 trang Roitt)
med5 = os.path.expanduser("~/workspace/SachDichPro/private_golden/minorc_f1/med5.pdf")
if os.path.isfile(med5):
    doc = fitz.open(med5)
    pairs = []
    for pg in doc:
        for b in pg.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            ls = ["".join(s["text"] for s in ln["spans"]) for ln in b["lines"]]
            for i in range(len(ls) - 1):
                a = ls[i].rstrip()
                if a.endswith("-") and len(a) > 1 and not a[-2].isspace():
                    nxt = ls[i + 1].lstrip().split(" ")[0]
                    pairs.append((pg.number + 1, a.split(" ")[-1], nxt))
    out = os.environ.get("SD_PAIRS_OUT")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            for pn, a, b in pairs:
                f.write(f"{pn}\t{a}\t{b}\t{PT._join_line_text(a, b)}\n")
    print(f"INFO med5: {len(pairs)} cap gach cuoi dong")
    # 20 cap that tren med5: ca 20 deu la tu thuong bi ngat dong (macrophages, protein,
    # alemtuzumab...) -> phai noi lien. Dap an xet tu lop chu PDF (chua doi chieu anh trang).
    # Ban 1.6.7 dung 20/20; ban moi khong duoc lam hong cap nao.
    joined_wrong = [(pn, a, b, PT._join_line_text(a, b)) for pn, a, b in pairs
                    if PT._join_line_text(a, b) != a[:-1] + b]
    check("med5: 20 cap that deu noi lien dung (khong cap nao bi giu gach)", not joined_wrong, str(joined_wrong))
    # tr.545 alemtuzumab (MINORFIX-C F1) khong duoc hong lai
    segs = []
    for pg in doc:
        for b in PT.extract_blocks(pg):
            if "alemtu" in b["text"]:
                segs.append(b["text"])
    check("med5: 'alemtuzumab' lien (khong 'alemtu-zumab' / 'alemtu- zumab')",
          segs and all("alemtu-" not in s for s in segs) and any("alemtuzumab" in s for s in segs),
          str(segs)[:200])
else:
    print("INFO med5.pdf khong co tren may nay - bo qua phan 6")

print(f"\n{N[0] - len(FAILS)}/{N[0]} PASS")
sys.exit(1 if FAILS else 0)
