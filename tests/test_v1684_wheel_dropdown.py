"""1.6.8.4 MINOR cong that 16/12: cuon chuot trong Cai dat di qua o tha
xuong lam doi gia tri am tham (Chuyen nganh medical -> logistics, kho giay
A4 -> Letter). Chuyen nganh nam trong khoa cache dich nen doi am tham lam
tra truot cache va goi Google that, dinh CAPTCHA.

Sau sua: banh xe tren moi TCombobox chi cuon tab chua no, khong doi gia
tri; chon bang phim mui ten van hoat dong. GUI THAT tren PC, mang bi chan
boi _isolate, khong Google/Lens that.
Chay tren PC: python tests/test_v1684_wheel_dropdown.py
"""
import json
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)

R = []


def check(name, ok, info=""):
    R.append((name, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + name, "" if ok else str(info)[:500], flush=True)


_tess = os.environ.get("SD_TESS") or r"C:\SachDichTest\v1683\tesseract\tesseract.exe"
os.makedirs(_isolate.DATA_DIR, exist_ok=True)
with open(os.path.join(_isolate.DATA_DIR, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({
        "ui_lang": "vi", "src_lang": "auto", "dst_lang": "vi",
        "translate_mode": "online_only", "online_only": True,
        "ocr_reader": "lens_only", "ocr_lens": True,
        "offline_fallback_on_no_network": False,
        "specialty": "medical", "medical_glossary": True,
        "word_paper": "A4", "tesseract_path": _tess,
        "slow_pace_long_book": True, "volume_budget_enabled": True,
        "volume_budget_session_chars": 100000,
        "volume_budget_day_chars": 250000, "volume_budget_rest_min": 45,
        "open_after": "none",
    }, f)

import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

from app import gui as G  # noqa: E402

for _name in ("showinfo", "showwarning", "showerror"):
    mock.patch.object(G.messagebox, _name, lambda *a, **k: None).start()
mock.patch.object(G.messagebox, "askyesno", lambda *a, **k: True).start()
mock.patch.object(G, "open_verification_in_browser", return_value=True).start()
mock.patch.object(G.App, "_start_update_check", lambda self, manual=False: None).start()
mock.patch.object(G.App, "_schedule_pending_upgrade", lambda self, delay=0.0: None).start()

try:
    _probe = tk.Tk()
    _probe.destroy()
except tk.TclError as e:
    check("co man hinh GUI", False, e)
    print(f"PASSED {sum(ok for _n, ok in R)}/{len(R)}")
    sys.exit(1)

app = G.App()
try:
    app.geometry("1100x560+0+0")
    app.nb.select(app.tab_settings)
    app.update_idletasks()
    app.update()

    def _walk(widget):
        yield widget
        for child in widget.winfo_children():
            yield from _walk(child)

    spec_boxes = [
        w for w in _walk(app.tab_settings)
        if isinstance(w, ttk.Combobox)
        and str(w.cget("textvariable")) == str(app._spec_var)
    ]
    check("tim thay o Chuyen nganh trong Cai dat", len(spec_boxes) == 1, len(spec_boxes))
    spec = spec_boxes[0] if spec_boxes else app.spec_combo
    paper = app.word_paper_combo
    medical = next(v for v in spec.cget("values") if str(v).startswith("medical -"))
    a4 = app.t("word_paper_A4")
    spec.set(medical)
    paper.set(a4)
    canvas = app._settings_canvas
    canvas.yview_moveto(0)
    app.focus_set()
    app.update_idletasks()
    app.update()
    y0 = canvas.yview()[0]

    spec.event_generate("<MouseWheel>", delta=-120, when="now")
    app.update()
    check("cuon xuong qua Chuyen nganh: van medical",
          spec.get() == medical, spec.get())
    y1 = canvas.yview()[0]
    check("cuon xuong qua Chuyen nganh: tab Cai dat cuon xuong",
          y1 > y0, (y0, y1))

    spec.event_generate("<MouseWheel>", delta=120, when="now")
    app.update()
    check("cuon len qua Chuyen nganh: van medical",
          spec.get() == medical, spec.get())

    paper.event_generate("<MouseWheel>", delta=-120, when="now")
    app.update()
    check("cuon xuong qua kho giay: van A4", paper.get() == a4, paper.get())
    paper.event_generate("<MouseWheel>", delta=120, when="now")
    app.update()
    check("cuon len qua kho giay: van A4", paper.get() == a4, paper.get())

    paper.focus_set()
    app.update()
    paper.event_generate("<Alt-Down>", when="now")
    app.update()
    _popdown = str(paper.tk.call("ttk::combobox::PopdownWindow", paper))
    _listbox = _popdown + ".f.l"
    if app.tk.call("winfo", "exists", _listbox):
        app.tk.call("event", "generate", _listbox, "<Down>", "-when", "now")
        app.update()
        app.tk.call("event", "generate", _listbox, "<Return>", "-when", "now")
        app.update()
    check("phim Alt+mui ten + Enter van chon kho giay",
          paper.get() == app.t("word_paper_Letter"), paper.get())
finally:
    app.destroy()

print(f"PASSED {sum(ok for _n, ok in R)}/{len(R)}")
sys.exit(0 if all(ok for _n, ok in R) else 1)
