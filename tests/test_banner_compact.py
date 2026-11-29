"""OCRV (coordinator 2026-11-26 13:44) - canh bao thieu Tesseract KHONG day hang Ket qua.

Chay:  xvfb-run -a python tests/test_banner_compact.py

Loi goc: banner "Chua tim thay Tesseract" la 1 hang RIENG (~45-55 px) trong tab
chinh -> o 1366x768 @125% hang 4. Ket qua (Mo file da dich / Mo thu muc) phai cuon
moi thay (vi -13 px, fr -20 px; bat song ngu vi -51 / en -35 / fr -58 px) - do
o test_fix45_ui luc may thieu Tesseract. Nay canh bao nam TRONG hang header.

  B1 thieu Tesseract -> canh bao hien, nam trong hang header (cung cha _header)
  B2 header khong cao them qua 4 px so voi luc co Tesseract
  B3 1366x768 @125% vi/en/fr: hang Ket qua thay ngay (ca khi bat song ngu)
  B4 canh bao + nut Mo Cai dat khong bi cat chu, khong tran mep phai
  B5 bam "Mo Cai dat" -> sang tab Cai dat; re chuot -> cau day du o thanh trang thai
  B6 co Tesseract -> canh bao an
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.environ["SACHDICH_DATA_DIR"], exist_ok=True)

import tkinter as tk  # noqa: E402

from app import gui as G  # noqa: E402
from app.i18n import STRINGS  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


_SC = {"v": 1.25}
_orig = tk.Tk.__init__
_BASE = []


def _patched(self, *a, **k):
    _orig(self, *a, **k)
    if not _BASE:
        _BASE.append(float(self.tk.call("tk", "scaling")))
    u = 96 / 72
    extra = 1.0 if sys.platform.startswith("win") else max(1.0, _BASE[0] / u)
    self.tk.call("tk", "scaling", u * _SC["v"] * extra)


tk.Tk.__init__ = _patched
_real_find = G.config.find_tesseract


def _pump(a, t):
    end = time.time() + t
    while time.time() < end:
        a.update()
        time.sleep(0.02)


def _mk(lang, tess):
    with open(os.path.join(os.environ["SACHDICH_DATA_DIR"], "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"ui_lang": lang}, f)
    G.config.find_tesseract = (lambda *a, **k: "") if not tess else _real_find
    a = G.App()
    a.update()
    a.geometry("1366x600+0+0")
    _pump(a, 0.2)
    if sys.platform.startswith("win"):
        ch = 728 - a.winfo_rooty() - max(0, a.winfo_rootx() - a.winfo_x())
    else:
        ch = 728 - 29 - a.winfo_rooty()
    a.geometry(f"1366x{ch}+0+0")
    a.nb.select(0)
    _pump(a, 0.4)
    return a


def _bot(w):
    return w.winfo_rooty() + w.winfo_height()


try:
    _probe = tk.Tk()
    _probe.destroy()
    has_gui = True
except tk.TclError as e:
    has_gui = False
    check("GUI: co man hinh (chay bang xvfb-run)", False, str(e))

for lg in ("vi", "en", "fr"):
    check(f"B0 [{lg}] chuoi banner_no_tesseract_short co", bool(STRINGS[lg].get("banner_no_tesseract_short")))

shots = os.environ.get("SACHDICH_SHOTS")
if has_gui:
    ref = _mk("vi", tess=True)
    head_h_ok = ref._header.winfo_height()
    check("B6 co Tesseract -> canh bao an", not ref._banner.winfo_ismapped())
    ref.destroy()
    for lg in ("vi", "en", "fr"):
        a = _mk(lg, tess=False)
        tag = f"[{lg} x1.25 thieu Tesseract]"
        check(f"B1 {tag} canh bao hien, nam trong hang header",
              a._banner.winfo_ismapped() and a._banner.master is a._header)
        check(f"B2 {tag} header khong cao them qua 4 px", a._header.winfo_height() <= head_h_ok + 4,
              f"{a._header.winfo_height()} vs {head_h_ok}")
        cv = a._scroll_canvas
        vb = cv.winfo_rooty() + cv.winfo_height()
        e1 = max(_bot(a.btn_open_result), _bot(a.btn_open_outdir))
        check(f"B3 {tag} hang Ket qua thay ngay", e1 <= vb, f"export={e1} view={vb}")
        right = a.winfo_rootx() + a.winfo_width()
        clip = []
        for w in [a._banner] + list(a._banner.winfo_children()):
            if w.winfo_reqwidth() > w.winfo_width() + 2:
                clip.append(f"{w.winfo_class()} req={w.winfo_reqwidth()} w={w.winfo_width()}")
            if w.winfo_rootx() + w.winfo_width() > right + 1:
                clip.append(f"{w.winfo_class()} tran mep phai")
        check(f"B4 {tag} canh bao + nut khong cat chu / khong tran", not clip, "; ".join(clip))
        if shots:
            try:
                from PIL import ImageGrab

                os.makedirs(shots, exist_ok=True)
                x, y = a.winfo_rootx(), a.winfo_rooty()
                ImageGrab.grab(bbox=(x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                    os.path.join(shots, f"banner_notess_{lg}_x125.png"))
            except Exception as ex:  # noqa: BLE001
                print("  (khong chup duoc anh:", ex, ")")
        a.bilingual_var.set(True)
        _pump(a, 0.3)
        e2 = max(_bot(a.btn_open_result), _bot(a.btn_open_outdir))
        check(f"B3 {tag} bat song ngu -> hang Ket qua van thay ngay", e2 <= vb, f"export={e2} view={vb}")
        a.bilingual_var.set(False)
        a.banner_settings_btn.event_generate("<Button-1>")
        _pump(a, 0.2)
        check(f"B5 {tag} bam Mo Cai dat -> tab Cai dat", a.nb.select() == str(a.tab_settings), a.nb.select())
        a.nb.select(0)
        lbl = a._banner.winfo_children()[0]
        lbl.event_generate("<Enter>")
        _pump(a, 0.1)
        st = a._status_label.cget("text")
        check(f"B5 {tag} re chuot -> cau day du o thanh trang thai",
              STRINGS[lg]["banner_no_tesseract"][:20] in st, st)
        a.destroy()

G.config.find_tesseract = _real_find
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
