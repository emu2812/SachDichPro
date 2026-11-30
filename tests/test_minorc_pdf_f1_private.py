"""MINORFIX-C F1 (PRIVATE - sach cua user, chi chay khi co private_golden/minorc_f1/, KHONG dua len repo cong khai).

Cau tra loi THAT cua Google (PC user 2026-11-30, run A3_try5/A3_try6/A4/B5, sach A tr.545 doan alemtuzumab)
da bi kiem tra (d) loai nham E-PLACE-01. Moi ban ghi: doan goc (text xuat bo cuc CU, "alemtu- zumab"),
ban gui, ban Google tra ve, slot. Ham THAT:
 - Translator._validate_translation(ban that) -> khong loai; ban that bo 1 lan "alemtuzumab" -> VAN loai;
   ban that them 1 lan -> VAN loai.
 - pdf_translate._formula_segments tren khoi tr.545 cua med5.pdf: khong con "alemtu- zumab".
Thieu thu muc -> SKIP (exit 0).
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402, F401, I001

import json
import os
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
D = os.environ.get("SD_PRIVATE_F1") or os.path.join(ROOT, "private_golden", "minorc_f1")
FX = os.path.join(D, "p545_real_answers.json")
if not os.path.isfile(FX):
    print("SKIP: khong co", FX)
    sys.exit(0)
from app import translator as T  # noqa: E402

PASS = FAIL = 0


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS", name)
    else:
        FAIL += 1
        print("  FAIL", name, info)


recs = json.load(open(FX, encoding="utf-8"))
tr = T.Translator({"translate_delay": 0}, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))


def val(r, out, raw):
    try:
        tr._validate_translation(r["para"], r["slotted"], raw, out, r["slots"], r["open"])
        return None
    except RuntimeError as e:
        return str(e)


for r in recs:
    tag = r["run"]
    e = val(r, r["out"], r["raw_out"])
    check(f"{tag}: ban Google THAT qua kiem tra (khong E-PLACE-01 gia)", e is None, e)
    for v in r["slots"].values():
        i = r["out"].find(v)
        lost = r["out"][:i] + r["out"][i + len(v):]
        e2 = val(r, lost, r["raw_out"])
        check(f"{tag}: ban that MAT 1 lan '{v[:4]}..' -> van loai E-PLACE-01", e2 is not None and "E-PLACE-01" in e2, e2)
        extra = r["out"] + " " + v
        e3 = val(r, extra, r["raw_out"])
        check(f"{tag}: ban that THUA 1 lan -> van loai E-PLACE-01", e3 is not None and "E-PLACE-01" in e3, e3)

pdf = os.path.join(D, "med5.pdf")
if os.path.isfile(pdf):
    import fitz

    from app import pdf_translate as PT

    doc = fitz.open(pdf)
    segs = []
    for pn in range(doc.page_count):
        for b in PT.extract_blocks(doc[pn]):
            s = PT._formula_segments(b)
            if s and "zumab" in s[0]:
                segs.append(s[0])
    check("med5 tr.545: co khoi hon hop chua alemtuzumab", bool(segs))
    check("med5 tr.545: text gui di KHONG con 'alemtu- zumab' / 'thrombocyto- penia'",
          segs and all("alemtu- zumab" not in s and "thrombocyto- penia" not in s for s in segs), str([s[:80] for s in segs]))
print(f"TOTAL {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
