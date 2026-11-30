"""MINORFIX-C A18b (do that tren PC user 2026-11-30 13:42, o VHD 16 MB day): xuat file khi O
DAY -> exporter raise dung OSError(28) (file cu con nguyen, khong file tam) NHUNG hop loi la
E-OUT-01 "Dong file dich dang mo / kiem tra quyen ghi" = SAI loi khuyen. Nay: errno 28 (ENOSPC)
/ winerror 112 (ERROR_DISK_FULL) / 39 (ERROR_HANDLE_DISK_FULL) -> cau "o dia day" vi/en/fr (chuyen
gi xay ra, file goc + ban cu con nguyen, giai phong cho / chon thu muc khac, xuat lai). Loi QUYEN
(errno 13 / winerror 32 file dang mo) van la E-OUT-01. Goi ham THAT gui._safe_err_box / _safe_err
+ duong GUI that App._export (hop loi showerror) duoi xvfb.

Chay: xvfb-run -a python tests/test_minorc_gui_a18b_diskfull.py -> "PASSED n/m".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import tempfile  # noqa: E402
import time  # noqa: E402, F401
from unittest.mock import patch  # noqa: E402

from app import gui as G  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


class WinErr(OSError):
    """OSError nhu tren Windows (co .winerror) - Linux khong dat winerror tu constructor."""

    def __init__(self, errno_, msg, winerror):
        super().__init__(errno_, msg)
        self.winerror = winerror


FULL = {
    "errno28": OSError(28, "No space left on device"),
    "winerror112": WinErr(28, "There is not enough space on the disk", 112),
    "winerror39": WinErr(28, "The disk is full", 39),
}
try:
    raise RuntimeError("export failed") from OSError(28, "No space left on device")
except RuntimeError as _e:
    FULL["boc_28"] = _e
PERM = {
    "errno13": PermissionError(13, "Permission denied"),
    "winerror32": WinErr(13, "The process cannot access the file because it is being used by another process", 32),
}
KEY = {"vi": "Ổ đĩa đã đầy", "en": "The disk is full", "fr": "Le disque est plein"}
for lg in ("vi", "en", "fr"):
    for nm, e in FULL.items():
        box = G._safe_err_box(e, lg, ctx="export")
        check(f"box export [{lg}] {nm} -> cau o day", box.startswith(KEY[lg]) and "E-OUT-01" not in box
              and "Errno" not in box, box)
        log = G._safe_err(e, lg)
        check(f"_safe_err [{lg}] {nm} -> cau o day (xuat bo cuc / Office / log)", log.startswith(KEY[lg])
              and "Errno" not in log, log)
    box = G._safe_err_box(FULL["errno28"], lg, ctx="export")
    words = {"vi": ("File gốc", "chọn thư mục", "xuất lại"),
             "en": ("original file", "choose a save folder", "export again"),
             "fr": ("fichier original", "choisissez un dossier", "exportez à nouveau")}[lg]
    check(f"box export [{lg}]: noi file goc con nguyen + chon thu muc khac + xuat lai",
          all(w in box for w in words), box)
    for nm, e in PERM.items():
        box = G._safe_err_box(e, lg, ctx="export")
        check(f"box export [{lg}] {nm} (quyen / file dang mo) -> van E-OUT-01", box.startswith("E-OUT-01")
              and not box.startswith(KEY[lg]), box)

# ---- duong GUI that: App._export(txt/docx/epub/pdf) -> exporter raise o day -> hop loi
import tkinter as tk  # noqa: E402

try:
    a = G.App()
    a.update()
    _gui = True
except tk.TclError as _e:
    _gui = False
    check("GUI: can man hinh (chay duoi xvfb-run -a)", False, repr(_e))
if _gui:
    work = tempfile.mkdtemp(prefix="a18b ")
    a.pages = [{"source": os.path.join(work, "x.pdf"), "page_in_file": 0, "orig": "Hello", "trans": "Xin chào",
                "warnings": [], "low_words": [], "ocr_conf": 100, "reviewed": False, "image": ""}]
    boxes = []

    def _full(*_a, **_k):
        raise OSError(28, "No space left on device")

    for kind, fn in (("txt", "export_txt"), ("docx", "export_docx"), ("epub", "export_epub"),
                     ("pdf", "export_bilingual_pdf")):
        boxes.clear()
        out = os.path.join(work, f"out.{kind}")
        with patch.object(G.filedialog, "asksaveasfilename", lambda *x, **k: out), \
                patch.object(G, fn, _full), \
                patch.object(G.messagebox, "showerror", lambda t, m, *x, **k: boxes.append(m)), \
                patch.object(G.messagebox, "showinfo", lambda *x, **k: None), \
                patch.object(G.messagebox, "showwarning", lambda *x, **k: None):
            try:
                a._export(kind)
            except Exception as _e:  # noqa: BLE001
                boxes.append("RAISE " + repr(_e))
        check(f"GUI _export({kind}) o day -> hop loi 'o dia day' (khong E-OUT-01)",
              len(boxes) == 1 and boxes[0].startswith(KEY[a._lang if a._lang in KEY else "vi"]), boxes)
    a.destroy()

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
