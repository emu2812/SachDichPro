"""1.6.8 Lịch sử bản dịch: HÀM THẬT app.history + GUI thật (xvfb)."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import history as H  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


d = tempfile.mkdtemp(prefix="sd-hist-")
a, b = os.path.join(d, "a.pdf"), os.path.join(d, "a_vi.pdf")
for p in (a, b):
    open(p, "w").close()
check("H1 file lich su canh settings.json", os.path.dirname(H.history_path()) == os.path.dirname(C.SETTINGS_PATH))
check("H2 chua co -> rong", H.load() == [])
check("H3 them 1 muc", H.add([(a, b, "ok")]) == 1 and H.load()[0]["dst"] == os.path.abspath(b))
with open(H.history_path(), encoding="utf-8") as f:
    raw = f.read()
check("H4 chi luu time/src/dst/status (khong chu sach)", set(json.loads(raw)["items"][0]) == {"time", "src", "dst", "status"})
H.add([(a, b, "partial")])
check("H5 cung ban dich -> thay muc cu, len dau (khong trung)", len(H.load()) == 1 and H.load()[0]["status"] == "partial")
H.add([(None, os.path.join(d, "x.docx"), "weird")])
check("H6 trang thai la -> ok; moi nhat dung dau", H.load()[0]["status"] == "ok" and H.load()[0]["src"] == "")
os.remove(b)
v = H.view()
check("H7 ban dich bi xoa -> exists False", [x["exists"] for x in v] == [False, False])
check("H8 xoa 1 muc", H.remove(os.path.join(d, "x.docx")) and len(H.load()) == 1)
for i in range(H.MAX_ITEMS + 5):
    H.add([("", os.path.join(d, f"f{i}.pdf"), "ok")])
check("H9 giu toi da MAX_ITEMS", len(H.load()) == H.MAX_ITEMS)
with open(H.history_path(), "w", encoding="utf-8") as f:
    f.write("{hong")
check("H10 file hong -> danh sach moi, giu .bad", H.load() == [] and os.path.exists(H.history_path() + ".bad"))
check("H11 xoa het chi xoa danh sach", H.add([(a, a, "ok")]) == 1 and H.clear() and H.load() == [] and os.path.exists(a))

# ---- GUI
import tkinter as tk  # noqa: E402
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
app = G.App()
try:
    app.update()
    src2, dst2, dst3 = os.path.join(d, "sach.pdf"), os.path.join(d, "sach_vi.pdf"), os.path.join(d, "bai_vi.docx")
    for p in (src2, dst2, dst3):
        open(p, "w").close()
    app._output_paths = {src2: dst2, os.path.join(d, "bai.docx"): dst3}
    app.file_statuses = {src2: G.FILE_STATUS_DONE, os.path.join(d, "bai.docx"): G.FILE_STATUS_TRANSLATE_ERROR}
    app._attn_batch = (1, 2, 0, 1)
    app._attn_pw = []
    opened = []
    app._auto_open_outputs_inner = lambda outs: None
    app._auto_open_outputs([dst2, dst3])
    items = H.load()
    check("G1 cuoi dot that -> ghi lich su dung goc + trang thai",
          [(os.path.basename(i["src"]), os.path.basename(i["dst"]), i["status"]) for i in items]
          == [("sach.pdf", "sach_vi.pdf", "ok"), ("bai.docx", "bai_vi.docx", "error")], items)
    n0 = len(H.load())
    app._attn_batch = None
    app._auto_open_outputs([os.path.join(d, "khac.pdf")])
    check("G2 khong phai cuoi dot (vd mo file) -> khong ghi", len(H.load()) == n0)
    w = app._show_history()
    app.update()
    check("G3 cua so lich su hien 2 dong", len(w["tv"].get_children()) == 2)
    app._open_output = lambda p, saved=False: opened.append(p)
    w["tv"].selection_set(w["tv"].get_children()[0])
    w["open"]()
    check("G4 Mo ban dich -> mo dung file", opened == [os.path.abspath(dst2)], opened)
    os.remove(dst3)
    w["fill"]()
    vals = w["tv"].item(w["tv"].get_children()[1], "values")
    check("G5 file mat -> ghi 'file không còn'", app.t("history_gone") in vals[3], vals)
    w["tv"].selection_set(w["tv"].get_children()[1])
    w["open"]()
    check("G6 mo file mat -> bao, khong goi mo", opened == [os.path.abspath(dst2)] and "không còn" in w["info"].cget("text"))
    w["remove"]()
    check("G7 Xoa khoi danh sach", len(w["tv"].get_children()) == 1 and os.path.exists(dst2))
    _mb.askyesno = lambda *a, **k: False
    w["clear"]()
    check("G8 Xoa het + bam Khong -> giu", len(H.load()) == 1)
    _mb.askyesno = lambda *a, **k: True
    w["clear"]()
    check("G9 Xoa het + Co -> rong, file ban dich con", H.load() == [] and os.path.exists(dst2))
    w["top"].destroy()
    # control: neu _history_record khong duoc goi (bo dong goi) -> G1 phai hong
    _orig = G.App._history_record
    G.App._history_record = lambda self, outs: 0
    app._attn_batch = (1, 1, 0, 0)
    app._auto_open_outputs([dst2])
    check("C1 control: bo dong ghi -> khong co lich su (test bat duoc)", H.load() == [])
    G.App._history_record = _orig
    from app import i18n as I

    ks = [k for k in I.STRINGS["vi"] if k.startswith("history_") or k.startswith("btn_history") or k == "menu_history"]
    for lg in ("en", "fr"):
        check(f"G10 du {len(ks)} chuoi {lg}", all(I.STRINGS[lg].get(k) for k in ks))
finally:
    app.destroy()

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
