"""1.6.8.3 M5 (MAT FILE THAT 2026-12-11 09:00-09:19, userfb/LOST_OUTPUT_0900.md): dong cua so chinh khi CHI con luong
GHI FILE (Xuat them) -> 1.6.8.2 destroy() thang: khong hoi, khong file, khong Lich su, khong log.
GUI App THAT (Tk) + Xuat them THAT (translate_pdf_layout, PDF 6 trang); Google gia CHAM (1.2 s/lo) de con dang ghi khi
bam X; khong mang that. app.destroy duoc thay bang ham dem (khong dong tien trinh test).
  M5-1 dang ghi + bam X -> HOP hoi (khong destroy), noi dung co ten file + 'không có file'
  M5-2 'Chờ ghi xong' -> app con mo, file ra, Lich su co dong
  M5-3 Esc tren hop = Chờ ghi xong (khong destroy)
  M5-4 'Đóng, bỏ file này' -> 1 dong I-CLOSE-EXPORT trong sachdich.log, luong ghi dung, destroy, khong file .tmp sot
Chay (PC, phien co man hinh): python tests/test_v1683_m5_close.py ; SD_SRC=<cay 1.6.8.2> -> phai FAIL.
"""
import json
import os
import socket
import sys
import threading
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402

os.makedirs(C.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\v1683\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
BASE_SET = {"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi",
            "open_after": "none", "save_location": "beside_source", "first_guide_done": True, "tesseract_path": _TESS,
            "ocr_lens": True, "ocr_reader": "lens_only"}
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump(BASE_SET, _f)

from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:600], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
NCALL = [0]
GDELAY = [0.0]


def _gg(text, *a, **k):
    NCALL[0] += 1
    if GDELAY[0]:
        time.sleep(GDELAY[0])
    return SEP.join("GG: " + s for s in text.split(SEP))


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


ASKED = []      # (ham, tieu de)
REPORTS = []    # popup bao cao
NOTIFY = []     # thong bao he thong (kind, msg)


def _ask(name, ret):
    def f(title="", body="", *a, **k):
        ASKED.append((name, str(title), str(body)))
        return ret[0] if isinstance(ret, list) else ret
    return f


ASK_YN = [True]
ASK_YNC = [None]
P = [patch.object(T, "_google_translate", side_effect=_gg),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
     patch.object(G.messagebox, "showerror", lambda *a, **k: None),
     patch.object(G.messagebox, "askyesno", _ask("askyesno", ASK_YN)),
     patch.object(G.messagebox, "askyesnocancel", _ask("askyesnocancel", ASK_YNC)),
     patch.object(G, "open_path", lambda p: True),
     patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)]
for p in P:
    p.start()
patch.object(G.App, "_open_report_dialog", lambda *a, **k: REPORTS.append(1)).start()
patch.object(G.App, "_attn_notify", lambda self, kind, msg="", *a, **k: NOTIFY.append((kind, str(msg)))).start()
for nm in ("_open_layout_done_dialog", "_after_done_check"):
    if hasattr(G.App, nm):
        patch.object(G.App, nm, lambda *a, **k: None).start()

ROOT = os.path.join(_isolate.ROOT, "books")


def mk_pdf(d, name="sach.pdf", pages=1):
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, name)
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 100), f"Page {i + 1}. The immune system protects the body against bacteria.", fontsize=11)
        pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
    doc.save(src)
    doc.close()
    return src


PW, AE = [], []
_real_ae = G.available_engines
patch.object(G.App, "_prewarm_ocr", staticmethod(lambda *a, **k: PW.append(a))).start()
_ae_patch = patch.object(G, "available_engines", lambda *a, **k: (AE.append(1), _real_ae(*a, **k))[1])
_ae_patch.start()
app = G.App()
app.update()
_has = lambda *names: all(hasattr(app, n) for n in names)  # noqa: E731


def pump(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        time.sleep(0.02)

DESTROYED = []
_real_destroy = app.destroy
app.destroy = lambda: DESTROYED.append(time.time())
SAVE_TO = [None]
patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: SAVE_TO[0]).start()


def start_export(sub, pages=6):
    d = os.path.join(ROOT, sub)
    os.makedirs(d, exist_ok=True)
    pdf = os.path.join(d, "sach.pdf")
    doc = fitz.open()
    for i in range(pages):  # chu KHAC nhau moi lan (khong lay tu bo nho dich cua lan truoc)
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 100), f"{sub} page {i + 1}. Macrophages engulf bacteria in tissue number {i}.", fontsize=11)
        pg.insert_text((72, 130), f"{sub}: complement proteins form pores in membrane {i + 7}.", fontsize=11)
    doc.save(pdf)
    doc.close()
    dst = os.path.join(d, "sach-vi-layout.pdf")
    SAVE_TO[0] = dst
    app.files = [pdf]
    app._refresh_file_list()
    app.layout_var.set(True)
    with patch.object(G, "available_engines", lambda *a, **k: []):
        app._export_layout()
    t0 = time.time()
    while time.time() - t0 < 60:
        app.update()
        lt = getattr(app, "_layout_thread", None)
        if lt is not None and lt.is_alive() and NCALL[0] >= 1:
            break
        time.sleep(0.05)
    pump(1.0)
    return pdf, dst, d


def wait_export(sec=300):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        lt = getattr(app, "_layout_thread", None)
        if lt is None or not lt.is_alive():
            break
        time.sleep(0.05)
    pump(1.0)


def hist_rows(dst):
    try:
        from app import history

        p = history.history_path()
        txt = open(p, encoding="utf-8").read()
        return txt.count(os.path.basename(dst))
    except Exception as e:  # noqa
        return 0


try:
    GDELAY[0] = 1.2
    # ------------------------------------------------ M5-1/2 Cho ghi xong
    pdf, dst, d = start_export("m5a")
    lt = getattr(app, "_layout_thread", None)
    check("M5-0 dang ghi (luong xuat song, file chua co)", lt is not None and lt.is_alive() and not os.path.exists(dst),
          (lt, os.path.exists(dst)))
    DESTROYED.clear()
    app._on_close()
    pump(0.5)
    dlg = getattr(app, "_close_dialog", None)
    check("M5-1 bam X khi dang ghi: KHONG dong app", not DESTROYED, DESTROYED)
    txt = ""
    if dlg is not None:
        for w in dlg.winfo_children():
            try:
                txt += " " + str(w.cget("text"))
            except Exception:
                pass
    check("M5-1 hien hop hoi co ten file + 'không có file'", dlg is not None and "sach" in txt and "không có file" in txt, txt)
    btns = []
    if dlg is not None:
        for w in dlg.winfo_children():
            for b in w.winfo_children():
                try:
                    btns.append(str(b.cget("text")))
                except Exception:
                    pass
    check("M5-1 2 nut 'Chờ ghi xong' / 'Đóng, bỏ file này'", "Chờ ghi xong" in btns and "Đóng, bỏ file này" in btns, btns)
    if dlg is not None and os.environ.get("M5_SHOT"):  # anh chup hop thoai cho bao cao cong (tuy chon)
        try:
            from PIL import ImageGrab

            dlg.lift()
            for _ in range(6):
                app.update()
                time.sleep(0.15)
            _x, _y = dlg.winfo_rootx(), dlg.winfo_rooty()
            _w, _h = dlg.winfo_width(), dlg.winfo_height()
            ImageGrab.grab(bbox=(_x - 8, _y - 32, _x + _w + 8, _y + _h + 8), all_screens=True).save(
                os.path.join(os.environ["M5_SHOT"], "m5_dialog.png"))
            _ax, _ay = app.winfo_rootx(), app.winfo_rooty()
            ImageGrab.grab(bbox=(_ax - 8, _ay - 32, _ax + app.winfo_width() + 8, _ay + app.winfo_height() + 8),
                           all_screens=True).save(os.path.join(os.environ["M5_SHOT"], "m5_app.png"))
            print("SHOT", _x, _y, _w, _h, flush=True)
        except Exception as _e:  # noqa: BLE001
            print("SHOT_FAIL", repr(_e), flush=True)
    if dlg is not None:
        dlg.event_generate("<Escape>")
        pump(0.5)
    check("M5-3 Esc = Chờ ghi xong: hop dong, app KHONG dong", getattr(app, "_close_dialog", None) is None and not DESTROYED,
          (getattr(app, "_close_dialog", None), DESTROYED))
    GDELAY[0] = 0.0
    wait_export()
    check("M5-2 Chờ ghi xong -> file ra", os.path.exists(dst), os.listdir(d))
    check("M5-2 Chờ ghi xong -> Lich su co dong", hist_rows(dst) >= 1, hist_rows(dst))
    check("M5-2 app van mo", not DESTROYED, DESTROYED)

    # ------------------------------------------------ M5-4 Dong, bo file
    GDELAY[0] = 1.2
    pdf2, dst2, d2 = start_export("m5b")
    DESTROYED.clear()
    app._on_close()
    pump(0.5)
    dlg = getattr(app, "_close_dialog", None)
    check("M5-4 hop hien lan 2", dlg is not None and not DESTROYED, (dlg, DESTROYED))
    if hasattr(app, "_close_export_confirm") and dlg is not None:
        app._close_export_confirm()
    pump(0.5)
    check("M5-4 'Đóng, bỏ file này' -> dong app", bool(DESTROYED), DESTROYED)
    GDELAY[0] = 0.0
    wait_export(60)
    lt = getattr(app, "_layout_thread", None)
    check("M5-4 luong ghi da dung", lt is None or not lt.is_alive(), lt)
    _lg = open(C.LOG_PATH, encoding="utf-8", errors="replace").read()
    check("M5-4 sachdich.log co 1 dong I-CLOSE-EXPORT ten file", _lg.count("I-CLOSE-EXPORT") == 1 and "sach-vi-layout" in
          _lg.split("I-CLOSE-EXPORT", 1)[-1][:300], _lg.count("I-CLOSE-EXPORT"))
    left = [f for f in os.listdir(d2) if f.endswith(".tmp")]
    check("M5-4 khong file .tmp sot / khong file nua voi", not left and not os.path.exists(dst2), (left, os.listdir(d2)))
except Exception as e:  # noqa
    import traceback

    traceback.print_exc()
    check("M5 khong loi", False, repr(e))
finally:
    try:
        _real_destroy()
    except Exception:
        pass

n_ok = sum(1 for _n, ok in R if ok)
print(f"== {n_ok}/{len(R)} {'OK' if n_ok == len(R) else 'FAIL'} ==")
print("EXIT", 0 if n_ok == len(R) else 1)
os._exit(0 if n_ok == len(R) else 1)
