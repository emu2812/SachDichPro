"""Chay 1 PDF qua translate_pdf_layout cua 1 cay code + ghi thong ke tho.
python run_arm.py <tree_root> <in.pdf> <out.pdf>
Giong ~/workspace/v166-gate/fix45/run_layout.py (offline_only, auto->vi) + ghi
them: thu tu + noi dung cac dong OCR ma overlay xu ly (de do thu tu doc), va
anh PNG 100 dpi cua tung trang ra."""
import json
import os
import sys
import tempfile
import time

import psutil

root = os.path.abspath(sys.argv[1]); pdf = sys.argv[2]; out = sys.argv[3]
sys.path.insert(0, root); os.chdir(root)
import fitz  # noqa: E402

from app import config
from app import pdf_translate as P  # noqa: E402
from app import translator as T

captured = []
_orig = P._overlay_ocr_blocks


def spy(page, img, blocks, *a, **k):
    captured.append({"pno": a[3] if len(a) > 3 else None, "img_size": list(img.size),
                     "blocks": [{"text": b.get("text"), "bbox": [round(v, 1) for v in b["bbox"]],
                                 "conf": b.get("conf"), "layout": b.get("layout_class"),
                                 "lprot": b.get("layout_protected")} for b in blocks]})
    return _orig(page, img, blocks, *a, **k)


P._overlay_ocr_blocks = spy
st = dict(config.load_settings()); config.apply_translate_mode(st, "offline_only")
tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
t0 = time.time()
rep = P.translate_pdf_layout(pdf, out, tr, {"src_lang": os.environ.get("ARM_SRC", "auto"), "dst_lang": "vi", "overwrite": True},
                             tesseract_cmd=os.environ.get("WT_TESSERACT", "tesseract"))
dt = time.time() - t0
d = fitz.open(out)
for i, pg in enumerate(d):
    pg.get_pixmap(dpi=100).save(out.replace(".pdf", f"_p{i+1}.png"))
keys = ["translated_blocks", "skipped_blocks", "failure_reasons", "warnings", "status",
        "layout", "inpainted_lines", "page_coverage"]
# TRIAGE3: ghi cap dich offline co tren may cho NGON NGU NGUON cua trang (zh can M2M100,
# tai theo yeu cau - CI khong tai) -> run_scan biet 0 khoi dich la DUNG THIET KE (E-OFF-01).
from app import offline_mt as _om  # noqa: E402

_offline_ok = {lg: bool(_om.is_available(lg, "vi")) for lg in ("en", "zh")}
print(json.dumps({"sec": round(dt, 1), "offline_to_vi": _offline_ok, "peak_rss_mb": round(getattr(psutil.Process().memory_info(), "peak_wset", 0) / 2**20), "peak_child_rss_mb": None,
                  "pages": len(d), **{k: rep.get(k) for k in keys}, "captured": captured},
                 ensure_ascii=False, indent=1, default=str))
