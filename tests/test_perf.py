"""PERF (v1.6.7): so luong 1 diem (perf_policy), import tre (lazy_mod), giai
phong mo hinh khi ranh, khoi dong nhanh.

Chay:  python tests/test_perf.py
  P1 perf_policy: mac dinh = min(4, CPU logic, han muc container); tran (P5); env ep
  P2 set_thread_cap goi hook on_change; release_idle_models goi hook on_release
  P3 tesseract_env: dat OMP_THREAD_LIMIT; giu gia tri moi truong da dat
  P4 lazy_mod: None khi khong co goi; import tre; loader loi -> missing() True, khong nem
  P5 import app.gui KHONG nap cv2 / PyMuPDF / onnxruntime / rapidocr
  P6 available_engines tu luong chinh khong import rapidocr; deep=True import that
  P7 offline_mt.unload_all xoa ca _vinai_cache; _cpu_threads/_llama_threads = perf_policy
  P8 fontfix: font khong can sua -> file danh dau .same, lan sau khong nap fontTools
  P9 imageprep/pdf_tools/layout van chay dung voi import tre (preprocess, pdf_info)
"""

import os
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import _isolate  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


from app import perf_policy as pp  # noqa: E402

# ---------------------------------------------------------------- P1
_saved_env = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("SACHDICH_THREADS")
              or k == "SACHDICH_LLAMA_THREADS"}
exp = max(1, min(4, pp.logical_cpus(), pp.cgroup_cpu_limit() or 99))
check("P1 mac dinh = min(4, cpu, cgroup)", all(pp.threads_for(k) == exp for k in pp.KINDS),
      str(pp.describe()))
_orig_lc, _orig_cg = pp.logical_cpus, pp.cgroup_cpu_limit
pp.logical_cpus = lambda: 4
pp.cgroup_cpu_limit = lambda: None
check("P1 may 4 luong (i5-5300U) -> 4 moi loai", all(pp.threads_for(k) == 4 for k in pp.KINDS))
pp.logical_cpus = lambda: 16
check("P1 may 16 luong -> 4 (tran mac dinh)", pp.threads_for("ct2") == 4)
pp.logical_cpus = lambda: 2
check("P1 may 2 luong -> 2", pp.threads_for("onnx") == 2)
pp.logical_cpus = lambda: 4
pp.cgroup_cpu_limit = lambda: 2
check("P1 han muc container 2 -> 2", pp.threads_for("llama") == 2)
pp.cgroup_cpu_limit = lambda: None
os.environ["SACHDICH_THREADS"] = "3"
check("P1 SACHDICH_THREADS ep moi loai", all(pp.threads_for(k) == 3 for k in pp.KINDS))
os.environ["SACHDICH_THREADS_CT2"] = "1"
check("P1 SACHDICH_THREADS_CT2 ep rieng", pp.threads_for("ct2") == 1 and pp.threads_for("onnx") == 3)
del os.environ["SACHDICH_THREADS"], os.environ["SACHDICH_THREADS_CT2"]
os.environ["SACHDICH_LLAMA_THREADS"] = "2"
check("P1 SACHDICH_LLAMA_THREADS (cu) van ep", pp.threads_for("llama") == 2 and pp.threads_for("onnx") == 4)
del os.environ["SACHDICH_LLAMA_THREADS"]

# ---------------------------------------------------------------- P2
calls = []
pp.on_change(lambda: calls.append("chg"))
pp.on_change(lambda: 1 / 0)  # hook loi khong duoc chan
check("P2 set_thread_cap(2) -> True + hook", pp.set_thread_cap(2) is True and calls == ["chg"])
# P5 quality-first: Ky nhat (llama) giu -t co dinh khi LLAMA_FOLLOWS_CAP=False (chua do -t4==-t2)
check("P2 tran 2 -> moi loai 2 (llama: chi khi LLAMA_FOLLOWS_CAP)",
      all(pp.threads_for(k) == 2 for k in pp.KINDS if k != "llama")
      and pp.threads_for("llama") == (2 if pp.LLAMA_FOLLOWS_CAP else min(4, pp.default_threads())))
check("P2 dat lai cung tran -> False, khong goi hook", pp.set_thread_cap(2) is False and calls == ["chg"])
pp.set_thread_cap(8)
check("P2 tran 8 tren may 4 -> 4", pp.threads_for("tesseract") == 4)
pp.set_thread_cap(None)
check("P2 tran None -> mac dinh 4", pp.threads_for("ct2") == 4 and pp.thread_cap() is None)
rel = []
pp.on_release(lambda: rel.append(1))
n_ok = pp.release_idle_models()
check("P2 release_idle_models goi hook on_release", rel == [1] and n_ok >= 1)

# ---------------------------------------------------------------- P3
_omp = os.environ.pop("OMP_THREAD_LIMIT", None)
env = pp.tesseract_env({})
check("P3 OMP_THREAD_LIMIT = threads_for(tesseract)", env.get("OMP_THREAD_LIMIT") == "4", str(env))
pp.set_thread_cap(2)
check("P3 Nhuong may -> OMP 2", pp.tesseract_env({}).get("OMP_THREAD_LIMIT") == "2")
pp.set_thread_cap(None)
os.environ["OMP_THREAD_LIMIT"] = "1"
check("P3 moi truong da dat -> giu nguyen", "OMP_THREAD_LIMIT" not in pp.tesseract_env({}))
from app import ocr_engine as oe  # noqa: E402

try:
    _argv, _cwd, _env = oe.tess_invocation(["--version"], with_io=False)
    check("P3 tess_invocation giu OMP moi truong (1)", _env.get("OMP_THREAD_LIMIT") == "1")
    os.environ.pop("OMP_THREAD_LIMIT")
    _argv, _cwd, _env = oe.tess_invocation(["--version"], with_io=False)
    check("P3 tess_invocation dat OMP=4 khi moi truong khong dat", _env.get("OMP_THREAD_LIMIT") == "4")
except RuntimeError as e:  # khong co tesseract tren may
    check("P3 tess_invocation (bo qua: khong co tesseract)", True, str(e))
pp.logical_cpus, pp.cgroup_cpu_limit = _orig_lc, _orig_cg
if _omp is not None:
    os.environ["OMP_THREAD_LIMIT"] = _omp
else:
    os.environ.pop("OMP_THREAD_LIMIT", None)

# ---------------------------------------------------------------- P4
from app import lazy_mod  # noqa: E402

check("P4 goi khong ton tai -> None", lazy_mod.lazy_module("khong_co_goi_xyz", lambda: None) is None)
check("P4 missing(None) True", lazy_mod.missing(None) is True)
_n = []


def _ld():
    _n.append(1)
    import json

    return json


m = lazy_mod.lazy_module("json", _ld)
check("P4 chua import truoc khi dung", not lazy_mod.loaded(m) and _n == [])
check("P4 dung thuoc tinh -> import 1 lan", m.dumps([1]) == "[1]" and m.loads("2") == 2 and _n == [1])


def _bad():
    raise OSError("DLL load failed")


b = lazy_mod.lazy_module("json", _bad)
check("P4 loader loi -> missing True (khong nem)", lazy_mod.missing(b) is True)
check("P4 lan 2 van True (nho loi)", lazy_mod.missing(b) is True)
try:
    b.dumps
    check("P4 dung module hong -> ImportError", False)
except ImportError:
    check("P4 dung module hong -> ImportError", True)

# ---------------------------------------------------------------- P5 (tien trinh moi)
code = (
    "import sys,os; sys.path.insert(0, %r); sys.path.insert(0, %r); import _isolate; import app.gui; "
    "print(','.join(m for m in ('cv2','pymupdf','fitz','onnxruntime','rapidocr','ctranslate2','webview')"
    " if m in sys.modules))"
)  # noqa: UP031
code = code % (HERE, os.path.join(HERE, ".."))  # noqa: UP031
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300)
heavy = r.stdout.rstrip("\n").split("\n")[-1].strip() if r.returncode == 0 else "ERR " + r.stderr[-300:]
check("P5 import app.gui khong nap cv2/PyMuPDF/onnxruntime/rapidocr/ct2/webview", heavy == "", heavy)

# ---------------------------------------------------------------- P6
code6 = (
    "import sys,os,shutil; sys.path.insert(0, %r); sys.path.insert(0, %r); import _isolate; "
    "from app import ocr_engine as oe; a=oe.available_engines(shutil.which('tesseract')); "
    "print('rapid_loaded=%%s' %% ('rapidocr.main' in sys.modules)); "
    "b=oe.available_engines(shutil.which('tesseract'), deep=True); "
    "print('deep_loaded=%%s same=%%s' %% ('rapidocr.main' in sys.modules, a==b))"
)
code6 = code6 % (HERE, os.path.join(HERE, ".."))  # noqa: UP031
r = subprocess.run([sys.executable, "-c", code6], capture_output=True, text=True, timeout=300,
                   env=dict(os.environ))
out6 = r.stdout
check("P6 luong chinh: khong import rapidocr", "rapid_loaded=False" in out6, out6 + r.stderr[-300:])
if oe._rapid_spec_ok() and oe.rapidocr_models_dir() is not None:
    check("P6 deep=True: import that + cung danh sach engine", "deep_loaded=True same=True" in out6, out6)
else:
    check("P6 deep (bo qua: may khong co RapidOCR/mo hinh)", True)
res = {}


def _worker():
    res["v"] = threading.current_thread() is not threading.main_thread()


t = threading.Thread(target=_worker)
t.start()
t.join()
check("P6 luong nen != luong chinh (deep tu dong)", res.get("v") is True)
th = oe.prewarm_async("en")
check("P6 prewarm_async('en') khong lam gi", th is None)

# ---------------------------------------------------------------- P7
from app import ocr_vlm  # noqa: E402
from app import offline_mt as om  # noqa: E402

om._vinai_cache["x"] = ("tr", "sp")
om._loaded["y"] = ("tr", "sp")
om.unload_all()
check("P7 unload_all xoa _vinai_cache + _loaded", not om._vinai_cache and not om._loaded)
check("P7 _cpu_threads = perf_policy ct2", om._cpu_threads() == pp.threads_for("ct2"))
check("P7 _llama_threads = perf_policy llama", ocr_vlm._llama_threads() == pp.threads_for("llama"))
om._vinai_cache["x"] = ("tr", "sp")
pp.set_thread_cap(1)
check("P7 doi tran so luong -> mo hinh offline bo (nap lai voi so luong moi)", not om._vinai_cache)
pp.set_thread_cap(None)
oe._RAPID_OCR[("multi", 4)] = object()
pp.release_idle_models()
check("P7 release_idle_models xoa engine RapidOCR", not oe._RAPID_OCR)

# ---------------------------------------------------------------- P8
from app import fontfix  # noqa: E402

font = _isolate.find_test_font()
if font and font.lower().endswith(".ttf"):
    p1 = fontfix.clean_font_path(font)
    marker = os.path.join(fontfix._cache_dir(), fontfix._cache_name(font)) + ".same"
    if p1 == font:
        check("P8 font khong can sua -> co file .same", os.path.isfile(marker), marker)
        _orig_us = fontfix.unshare_glyphs
        fontfix.unshare_glyphs = lambda *a: (_ for _ in ()).throw(AssertionError("khong duoc goi"))
        try:
            check("P8 lan 2: khong nap lai font (fontTools)", fontfix.clean_font_path(font) == font)
        finally:
            fontfix.unshare_glyphs = _orig_us
    else:
        check("P8 font can sua -> ban sao cache (khong .same)", os.path.isfile(p1) and not os.path.isfile(marker))
else:
    check("P8 (bo qua: khong co font TTF)", True)

# ---------------------------------------------------------------- P9
from PIL import Image, ImageDraw  # noqa: E402

from app import imageprep, layout, pdf_tools  # noqa: E402

img = Image.new("RGB", (800, 600), "white")
d = ImageDraw.Draw(img)
for y in range(60, 560, 40):
    d.text((40, y), "Benh nhan dung 500 mg amoxicillin moi 8 gio", fill="black")
try:
    out = imageprep.preprocess(img, {})
    ok = out is not None
except Exception as e:  # noqa: BLE001
    ok, out = False, e
check("P9 imageprep.preprocess chay voi numpy/cv2 nap tre", ok, str(out))
check("P9 layout.detect_columns chay (numpy nap tre)",
      isinstance(layout.detect_columns(img.convert("L")), list))
pdfp = os.path.join(_isolate.ROOT, "perf_t.pdf")
fz = pdf_tools._load_fitz()
doc = fz.open()
pg = doc.new_page()
pg.insert_text((72, 72), "Hello PERF")
doc.save(pdfp)
doc.close()
try:
    info = pdf_tools.pdf_info(pdfp)
    check("P9 pdf_tools.pdf_info (PyMuPDF nap tre)", bool(info), str(info))
except Exception as e:  # noqa: BLE001
    check("P9 pdf_tools.pdf_info (PyMuPDF nap tre)", False, repr(e))

os.environ.update(_saved_env)
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
