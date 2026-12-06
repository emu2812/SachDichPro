"""1.6.8 Hướng dẫn lần đầu: config THẬT (load_settings) + GUI thật (xvfb)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

os.environ.pop("SACHDICH_TEST_NO_FIRST_GUIDE", None)  # test nay KIEM chinh tinh nang
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk  # noqa: E402

from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


def guides(app):
    return [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == app.t("first_guide_title")]


def boot(settings_json):
    if settings_json is None:
        if os.path.exists(C.SETTINGS_PATH):
            os.remove(C.SETTINGS_PATH)
    else:
        with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings_json, f)
    app = G.App()
    for _ in range(30):
        app.update()
        app.after(60)
    return app


# 1) cai moi (khong co settings.json) -> hien 1 lan
check("C1 mac dinh first_run_guide_done=False", C.DEFAULT_SETTINGS["first_run_guide_done"] is False)
app = boot(None)
try:
    check("F1 cai moi -> hien huong dan", len(guides(app)) == 1)
    with open(C.SETTINGS_PATH, encoding="utf-8") as f:
        check("F2 da ghi first_run_guide_done=True", json.load(f).get("first_run_guide_done") is True)
    labels = [w.cget("text") for w in guides(app)[0].winfo_children()[0].winfo_children() if isinstance(w, tk.ttk.Label)]
    check("F3 dung 4 buoc", len(labels) == 4, labels)
    check("F4 nhan nut that trong buoc 1/2 khop giao dien",
          app.t("btn_add_file") in labels[0] and app.t("btn_start").strip(" ▶") in labels[1], labels[:2])
finally:
    app.destroy()
# 2) mo lai -> khong hien
s2 = json.load(open(C.SETTINGS_PATH, encoding="utf-8"))
app = boot(s2)
try:
    check("F5 mo lai -> KHONG hien", len(guides(app)) == 0)
    app._show_first_guide(mark=False)
    app.update()
    check("F6 Tro giup > Huong dan nhanh -> hien lai", len(guides(app)) == 1)
finally:
    app.destroy()
# 3) nguoi nang cap (settings 1.6.7, khong co khoa) -> khong hien
app = boot({"ui_lang": "vi", "translate_mode": "online_only"})
try:
    check("F7 nguoi nang cap 1.6.7 -> KHONG hien", len(guides(app)) == 0)
finally:
    app.destroy()
check("F8 load_settings: file cu khong co khoa -> True", (lambda: (json.dump({"ui_lang": "en"}, open(C.SETTINGS_PATH, "w")),
                                                              C.load_settings()["first_run_guide_done"])[1])())
# control: bo migration -> nguoi nang cap BI hien (test bat duoc)
src = open(C.__file__, encoding="utf-8").read()
check("C2 control: migration ton tai dung 1 cho", src.count('s["first_run_guide_done"] = True') == 1)
_orig = C.load_settings


def _no_mig():
    s = _orig()
    s["first_run_guide_done"] = False
    return s


C.load_settings = _no_mig
G.config.load_settings = _no_mig
app = boot({"ui_lang": "vi", "translate_mode": "online_only"})
try:
    check("C3 control: bo migration -> nguoi nang cap bi hien (test bat duoc)", len(guides(app)) == 1)
finally:
    app.destroy()
    C.load_settings = _orig
ks = ["menu_first_guide", "first_guide_title", "btn_first_guide_ok"] + [f"first_guide_{i}" for i in range(1, 5)]
for lg in ("vi", "en", "fr"):
    check(f"S {lg} du chuoi", all(I.STRINGS[lg].get(k) for k in ks))
check("S vi buoc 3 dung ten tab", I.STRINGS["vi"]["tab_review"].strip().lstrip("🔍 ") in I.STRINGS["vi"]["first_guide_3"])
check("S en buoc 1 dung nhan nut", I.STRINGS["en"]["btn_add_file"] in I.STRINGS["en"]["first_guide_1"])
check("S fr buoc 3 dung ten tab", I.STRINGS["fr"]["tab_review"].strip().lstrip("🔍 ") in I.STRINGS["fr"]["first_guide_3"])
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
