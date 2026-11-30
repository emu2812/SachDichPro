"""MEM2 (G11): RAM NATIVE khi dich sach scan - test nhe (khong can Tesseract).

Goc loi (do that ~/workspace/v166-gate/fix45/final/MEM2/REPORT_MEM2.md):
  1. MuPDF giu anh scan DA GIAI MA (~26 MB/trang A4 300 dpi) trong store toan
     cuc (tran 256 MB) ke ca sau khi tai lieu render da dong.
     Sua: pdf_translate._release_native_caches() (store_shrink 100) sau moi
     trang scan.
  2. onnxruntime CPU memory arena cua mo hinh bo cuc (DocLayout-YOLO) phinh
     theo hinh dang anh va khong tra lai. Sua: doclayout._session tat arena.

Test:
  N1  render 12 trang scan (anh 2480x3508) KHONG nha: RSS trang 3 -> 12 tang
      >= 100 MB (chung minh phep do bat duoc loi cu).
  N2  CO nha (_release_native_caches sau moi trang): tang <= 15 MB.
  N3  _translate_pdf_layout_inner goi _release_native_caches cho trang scan
      (kiem nguon); ham khong bao gio raise khi store_shrink loi.
  N4  session mo hinh bo cuc: enable_cpu_mem_arena = False.
  N5  ket qua mo hinh bo cuc arena BAT vs TAT giong het tung so (1 trang).
python tests/test_mem_native.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import inspect
import shutil
import tempfile

import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np  # noqa: E402
import psutil  # noqa: E402

try:
    import pymupdf as fitz  # noqa: E402
except ImportError:  # pragma: no cover
    import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app.pdf_tools import pdf_render_page  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


def _trim():
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)  # chi Linux, chi de do cho on dinh
    except Exception:  # noqa: BLE001
        pass


tmp = tempfile.mkdtemp(prefix="sachdich_memnative_")
try:
    # sach scan gia 12 trang: moi trang 1 anh JPEG 2480x3508 (A4 300 dpi), noi dung khac nhau
    src = os.path.join(tmp, "scan12.pdf")
    d = fitz.open()
    rng = np.random.default_rng(7)
    for i in range(12):
        arr = np.full((3508, 2480, 3), 235, np.uint8)
        arr[200 + 40 * i: 3300, 200:2300] = rng.integers(0, 255, (3100 - 40 * i, 2100, 3), dtype=np.uint8) // 4 + 180
        pix = fitz.Pixmap(fitz.csRGB, 2480, 3508, arr.tobytes(), False)
        pg = d.new_page(width=595, height=842)
        pg.insert_image(pg.rect, stream=pix.tobytes("jpeg", jpg_quality=80))
        pix = None
    d.save(src)
    d.close()
    del arr

    proc = psutil.Process()

    def run(release):
        P._release_native_caches()
        _trim()
        rss = {}
        for i in range(12):
            img = pdf_render_page(src, i, dpi=300)
            del img
            if release:
                P._release_native_caches()
            _trim()
            rss[i + 1] = proc.memory_info().rss / 2**20
        return rss, None

    rss_no, _ = run(False)
    rss_yes, _ = run(True)
    g_no = rss_no[12] - rss_no[3]
    g_yes = rss_yes[12] - rss_yes[3]
    print(f"    RSS trang 3->12: khong nha {rss_no[3]:.0f}->{rss_no[12]:.0f} ({g_no:+.1f} MB), "
          f"co nha {rss_yes[3]:.0f}->{rss_yes[12]:.0f} ({g_yes:+.1f} MB)")
    # store_size() cua PyMuPDF ban nay tra None -> do bang RSS
    check("N1 KHONG nha: store MuPDF giu anh da giai ma (RSS 3->12 tang >= 100 MB)", g_no >= 100,
          f"{g_no:+.1f} MB")
    check("N2 co nha: RSS trang 3->12 tang <= 15 MB", g_yes <= 15, f"{g_yes:+.1f} MB")

    srcinner = inspect.getsource(P._translate_pdf_layout_inner)
    check("N3a vong trang goi _release_native_caches cho trang scan",
          "if _needs_ocr:" in srcinner and "_release_native_caches()" in srcinner)
    _orig = fitz.TOOLS.store_shrink
    try:
        def _boom(*a, **k):
            raise RuntimeError("boom")

        fitz.TOOLS.store_shrink = _boom
        ok = True
        try:
            P._release_native_caches()
        except Exception:  # noqa: BLE001
            ok = False
        check("N3b store_shrink loi -> _release_native_caches khong raise (fail soft)", ok)
    finally:
        fitz.TOOLS.store_shrink = _orig

    from app import doclayout

    model = doclayout.get_layout_model()
    if model is None:
        print("[BO QUA] N4/N5: mo hinh bo cuc khong co tren may nay:", doclayout.get_layout_status())
        src_l = inspect.getsource(doclayout.OnnxModel._session)
        check("N4 (nguon) _session tat enable_cpu_mem_arena", "enable_cpu_mem_arena = False" in src_l)
    else:
        so = model.model.get_session_options()
        check("N4 session mo hinh bo cuc: enable_cpu_mem_arena = False", so.enable_cpu_mem_arena is False)
        import onnxruntime as ort

        from app.layout_hybrid import layout_regions

        img = pdf_render_page(src, 5, dpi=300)
        out_off = layout_regions(model, img)
        so_on = ort.SessionOptions()
        so_on.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        so_on.intra_op_num_threads = so.intra_op_num_threads
        so_on.enable_cpu_mem_arena = True
        mp = model.model_path + ".optimized" if os.path.exists(model.model_path + ".optimized") else model.model_path
        keep = model.model
        model.model = ort.InferenceSession(mp, so_on, providers=["CPUExecutionProvider"])
        try:
            out_on = layout_regions(model, img)
        finally:
            model.model = keep
        check("N5 bo cuc arena BAT vs TAT giong het tung so",
              repr(out_on) == repr(out_off), f"{len(out_off)} vung")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
