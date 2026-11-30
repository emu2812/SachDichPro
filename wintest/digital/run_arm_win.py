"""wintest: chay 1 arm bo cuc trang co lop chu tren Windows that, bo dich gia.

python wintest/digital/run_arm_win.py <A|S|M|SC|M0> <in.pdf> <out.pdf>   (FAKE_MT_FACTOR=1.3|1.6)

 A  = pdf_translate TRUOC thay doi bo cuc (wintest/digital/arm_A/pdf_translate.py,
      ban dang co tren main) - co chu trong khung goc.
 S  = ban de xuat ship: doan giu khung goc, co chu chung theo nhom (SHARED_SIZE).
 M  = S + mo rong ca doan nhieu dong vao khoang trong ben duoi (M_EXPAND_PARAGRAPHS).
 SC = nhu M (ten cu cua child), giu de doi chieu so lieu Linux.
 M0 = tat mo rong + tat co chung (chi phan buoc dong/gop dong/header).
Cay app = thu muc goc repo (nhanh wintest). In JSON ra stdout.
"""
import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
arm, pdf, out = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])

# Ho so app rieng (khong dung settings that cua runner).
_home = tempfile.mkdtemp(prefix="wt_home_")
for k in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"):
    os.environ[k] = _home

sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
os.chdir(ROOT)
import fake_mt  # noqa: E402
import fitz  # noqa: E402

import app  # noqa: E402,F401


def _load(sub):
    spec = importlib.util.spec_from_file_location(
        "app.pdf_translate", os.path.join(HERE, sub, "pdf_translate.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["app.pdf_translate"] = mod
    spec.loader.exec_module(mod)
    return mod


SOURCE = "app/pdf_translate.py"
if arm == "A":
    P = _load("arm_A")
    SOURCE = "wintest/digital/arm_A/pdf_translate.py"
else:
    from app import pdf_translate as P  # noqa: E402
    if not hasattr(P, "SHARED_SIZE") and os.path.isfile(os.path.join(HERE, "arm_S", "pdf_translate.py")):
        # Cay app chua merge S: do ban ung vien S (snapshot) de van co so Windows.
        P = _load("arm_S")
        SOURCE = "wintest/digital/arm_S/pdf_translate.py"

flags = {}
if arm in ("S", "M", "SC", "M0"):
    missing = [f for f in ("SHARED_SIZE", "M_EXPAND_PARAGRAPHS") if not hasattr(P, f)]
    if missing:
        print(json.dumps({"arm": arm, "error": f"cay app thieu co {missing} - chua merge S"}))
        sys.exit(3)
if arm == "S":
    P.SHARED_SIZE = True
    P.M_EXPAND_PARAGRAPHS = False
elif arm in ("M", "SC"):
    P.SHARED_SIZE = True
    P.M_EXPAND_PARAGRAPHS = True
elif arm == "M0":
    P.SHARED_SIZE = False
    P.M_EXPAND_PARAGRAPHS = False
    if hasattr(P, "_m_region"):
        P._m_region = lambda b, *a, **k: (b["bbox"][2], b["bbox"][3])
for f in ("SHARED_SIZE", "M_EXPAND_PARAGRAPHS", "SHRINK_FLOOR", "MIN_FONT_SIZE"):
    if hasattr(P, f):
        flags[f] = getattr(P, f)

tr = fake_mt.OursFake()
t0 = time.time()
rep = P.translate_pdf_layout(pdf, out, tr, {"src_lang": "en", "dst_lang": "vi", "overwrite": True},
                             tesseract_cmd=os.environ.get("WT_TESSERACT", "tesseract"))
dt = time.time() - t0
d = fitz.open(out)
cin = sum(a for a, _, _ in fake_mt.LOG)
cout = sum(b for _, b, _ in fake_mt.LOG)
print(json.dumps({"arm": arm, "pdf_translate_source": SOURCE, "flags": flags, "factor": fake_mt.FACTOR, "sec": round(dt, 2),
                  "pages": len(d), "mt_calls": len(fake_mt.LOG), "chars_in": cin, "chars_out": cout,
                  "len_ratio": round(cout / cin, 3) if cin else None,
                  "report": {k: rep.get(k) for k in rep if k not in ("pages_detail",)}},
                 ensure_ascii=False, indent=1, default=str))
