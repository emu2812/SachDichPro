"""FIXEYE-4 RC10: bang scan KHONG co cot so (VI.2 cot "Tên gọi", bang ABO XVIII.1) khong duoc gop vao doan van.
Duong THAT: translate_pdf_layout + OCR Tesseract that tren 2 trang that cua bo 2a (tr.5, tr.7), cai dat that
(src=auto). Google gia chi tra lai "EN<...>" (khong bia), ghi lai tung doan gui di.
Dat: moi o ten (C7, C8, "Chống B", "A/O") nam trong MOT doan rieng (khong gop "C7 C8 c9" / "Chống B ... Chống A").
Chay: python tests/test_fixeye4_rc10.py   (FIXEYE_TREE=<srcF6> -> phai FAIL). Can file 2a (bo trang rieng cua
user, KHONG nam trong repo) -> neu thieu: SKIP ro rang (khong tinh PASS).
"""
import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import translator as T  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

SRC = os.environ.get("FIXEYE_2A") or ("/home/hatch/workspace/v166-gate/fix45/final/RELEASE/eyeball/2a_Ban_scan_tieng_Viet_10_trang_GOC.pdf")
if not os.path.exists(SRC):
    print("[SKIP] thieu trang that 2a -> khong chay duoc (KHONG tinh la PASS)")
    sys.exit(2)

SENT = []


def fake(text, src, dst):
    parts = re.split(r"(\n\s*\n)", text)
    out = []
    for p in parts:
        if p.strip() and not re.fullmatch(r"\n\s*\n", p):
            SENT.append(p.strip())
            out.append("EN<" + p.strip() + ">")
        else:
            out.append(p)
    return "".join(out)


T._google_translate = fake
GB.GOOGLE_PACE.GAP = 0.0
st = dict(config.DEFAULT_SETTINGS)
st.update({"dst_lang": "en", "translate_delay": 0, "tesseract_path": "", "output_dir": tempfile.mkdtemp()})
tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
tr._use_browser = lambda: False
tr._online_possible = lambda: True
tr._glitch_sleep = lambda s: None
d = fitz.open(SRC)
one = fitz.open()
one.insert_pdf(d, from_page=4, to_page=4)
one.insert_pdf(d, from_page=6, to_page=6)
tmp = tempfile.mkdtemp()
src2 = os.path.join(tmp, "p5p7.pdf")
one.save(src2)
opts = dict(st, src_lang="auto", dst_lang="en", specialty="medical", medical_glossary=True, overwrite=True)
rep = translate_pdf_layout(src2, os.path.join(tmp, "out.pdf"), tr, opts, "tesseract")

PASSED, FAILS = 0, []


def seg_of(word):
    return [s for s in SENT if re.search(r"(?<![\w/])" + re.escape(word) + r"(?![\w/])", s)]


def check(name, ok, extra=""):
    global PASSED
    if ok:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:500]}")


for w in ("C7", "C8", "Chống B", "A/O", "B/O"):
    segs = seg_of(w)
    check(f"RC10: o '{w}' duoc gui/rieng 1 doan ngan (khong gop vao hang/doan khac)",
          bool(segs) and all(len(s) <= 20 for s in segs) or (not segs and w in ("A/O", "B/O")), segs)
# o chi co so/ky hieu nhom mau co the khong gui Google (giu nguyen) -> chap nhan; nhung TUYET DOI khong gop
check("RC10: khong co doan nao gop >=3 ten bo the (C7/C8/c9/B/D/P) lien nhau",
      not [s for s in SENT if len(re.findall(r"\b(?:C[1-9]|c[1-9]|Cl[qrs]|C1s)\b", s)) >= 3], 
      [s for s in SENT if len(re.findall(r"\b(?:C[1-9]|c[1-9]|Cl[qrs]|C1s)\b", s)) >= 3][:3])
json.dump(SENT, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rc10_sent_%s.json"
                          % ("old" if os.environ.get("FIXEYE_TREE") else "new")), "w"), ensure_ascii=False, indent=0) \
    if os.environ.get("RC10_DUMP") else None
print(f"\nTONG: {PASSED} dat, {len(FAILS)} hong")
sys.exit(1 if FAILS else 0)
