"""1.6.8.3 LANE B - anh man hinh CU vs MOI (gate DON_MENU_CAIDAT): man hinh chinh + tung nhom Cai dat + menu.
KHONG bam / go phim: chi mo cua so app (ho so tam SACHDICH_DATA_DIR rieng), dat topmost (khong cuop focus), cuon tung
nhom Cai dat vao tam nhin va chup vung cua so (PIL.ImageGrab). Cua so 1366x768 (may that dang 125%).
Chay: SD_SRC=<cay> SHOT_OUT=<thu muc> python tests/shot_laneB.py
"""
import json
import os
import sys
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("SHOT_OUT") or os.path.join(os.getcwd(), "shots")
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
from app import config as C  # noqa: E402

os.makedirs(C.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or r"C:\SachDichTest\v1683\tesseract\tesseract.exe"
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi", "open_after": "none", "first_guide_done": True,
               "first_run_guide_done": True, "tesseract_path": _TESS, "ocr_lens": True, "ocr_reader": "lens_only",
               "translate_mode": "online_only"}, _f)

from unittest.mock import patch  # noqa: E402

from PIL import ImageGrab  # noqa: E402

from app import gui as G  # noqa: E402

for nm in ("showinfo", "showwarning", "showerror"):
    patch.object(G.messagebox, nm, lambda *a, **k: None).start()
patch.object(G.messagebox, "askyesno", lambda *a, **k: False).start()
patch.object(G.messagebox, "askyesnocancel", lambda *a, **k: None).start()

app = G.App()
app.geometry("1366x768+0+0")
app.attributes("-topmost", True)
LOG = []


def pump(sec=0.4):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        time.sleep(0.02)


def shot(name):
    pump(0.6)
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    p = os.path.join(OUT, name + ".png")
    img.save(p)
    LOG.append(f"{name}.png {w}x{h}")


def labels(w, acc):
    for c in w.winfo_children():
        try:
            if c.winfo_class() == "TLabelframe":
                acc.append(c)
        except Exception:  # noqa: BLE001
            pass
        labels(c, acc)
    return acc


try:
    pump(2.0)
    app.nb.select(app.tab_translate)
    shot("01_man_hinh_chinh")
    try:
        menu = app.nametowidget(app.cget("menu"))
        items = []
        for i in range((menu.index("end") or 0) + 1):
            try:
                lab = menu.entrycget(i, "label")
                sub = app.nametowidget(menu.entrycget(i, "menu"))
                subs = []
                for j in range((sub.index("end") or -1) + 1):
                    try:
                        subs.append(sub.entrycget(j, "label"))
                    except Exception:  # noqa: BLE001
                        subs.append("---")
                items.append({"menu": lab, "items": subs})
            except Exception:  # noqa: BLE001
                pass
        with open(os.path.join(OUT, "menu.json"), "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        LOG.append(f"menu: {e}")
    app.nb.select(app.tab_settings)
    pump(0.8)
    shot("02_cai_dat_dau")
    c = getattr(app, "_settings_canvas", None)
    secs = labels(app.tab_settings, [])
    names = []
    for k, sec in enumerate(secs):
        try:
            if not sec.winfo_ismapped():
                continue
            if c is not None:
                inner_h = max(1, sec.master.winfo_height())
                c.yview_moveto(max(0.0, (sec.winfo_y() - 8) / inner_h))
            t = str(sec.cget("text")).strip()
            names.append(t)
            safe = "".join(ch if ch.isalnum() else "_" for ch in t)[:40]
            shot(f"03_{k:02d}_{safe}")
        except Exception as e:  # noqa: BLE001
            LOG.append(f"sec {k}: {e}")
    with open(os.path.join(OUT, "settings_groups.json"), "w", encoding="utf-8") as f:
        json.dump(names, f, ensure_ascii=False, indent=1)
finally:
    with open(os.path.join(OUT, "shots.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG))
    print("\n".join(LOG))
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
