"""PREP-6b (1.6.8, BO SUNG parent 19:45): Lich su ghi CA ban xuat TAY.
GUI that (xvfb), _export_layout / _run_layout_export / translate_pdf_layout THAT, _export('txt') THAT;
chi thay MANG (_google_translate tra 'GG: ' + doan - nhu test_mode3_simple). Chay:
OMP_THREAD_LIMIT=1 xvfb-run -a python tests/test_history_manual.py ; SD_SRC=<cay cu> -> phai FAIL."""
import faulthandler
import json
import os
import socket
import sys
import tempfile
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import history as H  # noqa: E402
from app import translator as T  # noqa: E402

R = []
if os.environ.get("SD_FH"):
    faulthandler.dump_traceback_later(int(os.environ["SD_FH"]), exit=True)


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
ERRS = []


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


P = [patch.object(T, "_google_translate", side_effect=lambda text, *a, **k: SEP.join("GG: " + s for s in text.split(SEP))),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
     patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
     patch.object(G.messagebox, "showerror", lambda *a, **k: ERRS.append(a)),
     patch.object(G, "open_path", lambda p: True),
     patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)]
for p in P:
    p.start()
if hasattr(G.App, "_open_report_dialog"):
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None).start()

d = tempfile.mkdtemp(prefix="sd-histman-")
src = os.path.join(d, "sach.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
doc.save(src)
doc.close()
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi"}, f)
H.clear()
app = G.App()
try:
    app.update()
    app.translator.settings = app.settings
    app.files = [src]
    app.layout_var.set(True)
    dst = os.path.join(d, "sach-vi-layout.pdf")
    with patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: dst):  # hop Luu that -> tra noi luu
        app._export_layout()
    t0 = time.time()
    while time.time() - t0 < 120 and (getattr(app, "_layout_thread", None) is None or app._layout_thread.is_alive()):
        app.update()
        time.sleep(0.05)
    for _ in range(20):
        app.update()
        time.sleep(0.05)
    items = H.load()
    check("H1 ban dich giu bo cuc da tao", os.path.exists(dst), os.listdir(d))
    check("H2 xuat TAY giu bo cuc -> Lich su co 1 muc dung goc/ban dich",
          [(os.path.basename(i["src"]), os.path.basename(i["dst"])) for i in items] == [("sach.pdf", "sach-vi-layout.pdf")], items)
    check("H3 trang thai hop le (ok/partial)", items and items[0]["status"] in ("ok", "partial"), items)
    # xuat TAY txt (Tep > Xuat)
    app.pages = [{"source": src, "page_no": 0, "page_in_file": 1, "orig": "Hello", "trans": "Xin chào"}]
    txt = os.path.join(d, "ban.txt")
    with patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: txt):
        app._export("txt")
    check("H4a xuat txt khong bao loi", not ERRS, ERRS)
    items = H.load()
    check("H4 xuat TAY txt -> Lich su them muc (dau danh sach)", os.path.exists(txt) and items
          and os.path.basename(items[0]["dst"]) == "ban.txt" and os.path.basename(items[0]["src"]) == "sach.pdf", items)
    check("H5 2 muc, khong trung", len(items) == 2, items)
    # tu xuat cuoi dot (manual=False) -> KHONG ghi o day (cuoi dot ghi qua _history_record, test_history)
    H.clear()
    dst2 = os.path.join(d, "auto-layout.pdf")
    app._run_layout_export([(src, dst2)])
    t0 = time.time()
    while time.time() - t0 < 120 and app._layout_thread.is_alive():
        app.update()
        time.sleep(0.05)
    check("H6 xuat tu dong cuoi dot -> duong xuat KHONG ghi them (khong trung voi cuoi dot)",
          os.path.exists(dst2) and H.load() == [], H.load())
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
