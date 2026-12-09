"""1.6.8.2 lan D - N3/D13/D14 phan 2: chay THAT tren GUI App that.
  T14 tab Soat: Chay lai OCR trang (Tesseract that) / Ap dung cho sua / Dich lai khoi nay
  T15 PDF tim duoc chu (Tesseract that)   T16 Hen gio (dong ho gia, 1 phut)   T17 khay he thong (pystray, Windows)
  T18 Luu ban sao
Chi thay Google bang ham gia (GG: ...), khong mang that."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import zipfile
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config  # noqa: E402

_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only", "tesseract_path": _TESS, "first_guide_shown": True,
               "ocr_lens": False, "ocr_reader": "machine", "ocr_engine": "tesseract"}, _f)

from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import translator as T  # noqa: E402

R = []
EYE = os.environ.get("LD_EYE") or os.path.join(tempfile.gettempdir(), "tour2_eye")
os.makedirs(EYE, exist_ok=True)


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


NET = []


def _trip(*a, **k):
    NET.append(1)
    raise ConnectionError("TRIPWIRE")


GCALLS = []


def _g(text, src, dst, *a, **k):
    GCALLS.append(text)
    return "\n\n".join("GG: " + x if x.strip() else x for x in text.split("\n\n"))


DLG = {"save": None, "open": None, "ask": []}
for _p in [
    patch.object(T, "_google_translate_once", side_effect=_g),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: False),
    patch.object(G, "open_path", lambda p: True),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "showerror", lambda *a, **k: print("   showerror:", a[:2], flush=True)),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: DLG["save"]),
    patch.object(G.filedialog, "askopenfilename", lambda *a, **k: DLG["open"]),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _trip),
    patch.object(socket, "create_connection", _trip),
    patch.object(socket, "getaddrinfo", _trip),
]:
    _p.start()
import tkinter.simpledialog as _sd  # noqa: E402

_sd.askstring = lambda *a, **k: DLG["ask"].pop(0) if DLG["ask"] else None
G.App._ATTN_API = None
WORK = tempfile.mkdtemp(prefix="ldtour ")


def _font(sz):
    for f in ("arial.ttf", "C:\\Windows\\Fonts\\arial.ttf", "DejaVuSans.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            continue
    return ImageFont.load_default()


SCAN_LINES = ["The patient received oxygen therapy for two days.", "Blood pressure returned to normal values."]


def scan_png(path, lines=SCAN_LINES, w=2480, h=900):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text((200, 150 + i * 140), ln, fill="black", font=_font(64))
    img.save(path, dpi=(300, 300))
    return path


def make_book():
    path = os.path.join(WORK, "Sách thử tour.pdf")
    d = fitz.open()
    for i, t in enumerate(["Antibodies bind antigens with high affinity.", "Complement proteins form a cascade."]):
        pg = d.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 520, 160), t, fontsize=12, fontname="helv")
    pg = d.new_page(width=595, height=842)
    pg.insert_image(fitz.Rect(0, 0, 595, 216), filename=scan_png(os.path.join(WORK, "scan.png")))
    d.save(path)
    d.close()
    return path


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def shot(win, name):
    try:
        from PIL import ImageGrab

        win.update()
        win.lift()
        win.update()
        time.sleep(0.4)
        win.update()
        if os.name == "nt":  # chi chup khi cua so CUA APP dang o tren cung (khong bao gio chup cua so cua user)
            import ctypes

            fg = ctypes.windll.user32.GetForegroundWindow()
            mine = int(win.wm_frame(), 16)
            if fg != mine:
                print("   (bo qua anh: cua so app khong o tren cung)", flush=True)
                return None
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        p = os.path.join(EYE, name + ".png")
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(p)
        print("   anh:", p, flush=True)
        return p
    except Exception as e:  # noqa: BLE001
        print("   (khong chup duoc anh)", repr(e)[:120], flush=True)
        return None


def step(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        check(name + " (loi chay)", False, repr(e))


a = G.App()
a.update()
a.geometry("1200x800+20+20")
a.layout_var.set(False)
a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False, "specialty": "general",
                   "src_lang": "en", "dst_lang": "vi", "ocr_lens": False, "ocr_reader": "machine"})
config.apply_translate_mode(a.settings, "online_only")
config.save_settings(a.settings)
a.translator.settings = a.settings
a._ms_missing_for_job = lambda: []
a._ar_ready = True
BOOK = make_book()
S = {}



# ---------------------------------------------------------------- phan 2: T14-T18 (cung app, cung sach 3 trang)
QP = []
_put0 = a.job_queue.put
a.job_queue.put = lambda item, *x, **k: (QP.append(item[0]) if isinstance(item, tuple) and item else None,
                                         _put0(item, *x, **k))[1]


def t1():
    a.add_paths([BOOK])
    a._start_job()
    ok = pump(a, lambda: a.job_thread is None and a.job_queue.empty()
              and sum(1 for p in a.pages if p.get("source") == BOOK and "GG:" in (p.get("trans") or "")) == 3, 240)
    pages = [p for p in a.pages if p.get("source") == BOOK]
    check("T1 dich xong 3 trang (chuan bi)", ok and len(pages) == 3 and all("GG:" in (p.get("trans") or "") for p in pages),
          (ok, len(pages)))


def _scan_idx():
    return next(i for i, p in enumerate(a.pages) if "oxygen" in (p.get("orig") or "").lower())


def _goto_review(idx):
    a.nb.select(a.tab_review)
    vals = list(a.review_page["values"] or [])
    a.review_page.set(vals[idx] if idx < len(vals) else "Trang %d" % (idx + 1))
    a._load_review_page()
    a.update()


def t14():
    idx = _scan_idx()
    _goto_review(idx)
    QP.clear()
    a.pages[idx]["orig"] = "XXXX broken text"  # gia lap OCR cu hong -> Chay lai OCR phai doc lai tu anh that
    a._reocr_page()
    ok = pump(a, lambda: "reocr_done" in QP and not a.job_queue.qsize(), 180)
    pump(a, lambda: "GG:" in (a.pages[idx].get("trans") or "") and "oxygen" in (a.pages[idx].get("orig") or "").lower(), 60)
    p = a.pages[idx]
    shot(a, "T14_soat_ocr_lai")
    check("T14a Soat > Chay lai OCR trang (Tesseract THAT): doc lai chu that tu anh + dich lai",
          ok and "oxygen" in (p.get("orig") or "").lower() and "XXXX" not in (p.get("orig") or "")
          and "GG:" in (p.get("trans") or ""), (ok, QP[-5:], (p.get("orig") or "")[:120], (p.get("trans") or "")[:120]))
    # Ap dung cho sua: doi 1 chu trong o chu goc -> ban dich theo chu moi, trang co co 'reviewed'
    _goto_review(idx)
    cur = a.review_text.get("1.0", "end").strip()
    new = cur.replace("two", "three", 1) if "two" in cur else cur + " Edited."
    a.review_text.delete("1.0", "end")
    a.review_text.insert("1.0", new)
    n0 = len(GCALLS)
    a._apply_review()
    ok2 = pump(a, lambda: len(GCALLS) > n0 and not a.job_queue.qsize() and ("three" in (a.pages[idx].get("trans") or "")
                                                                            or "Edited" in (a.pages[idx].get("trans") or "")), 60)
    p = a.pages[idx]
    check("T14b Soat > Ap dung: chu goc da sua -> ban dich moi theo chu sua, trang danh dau da soat",
          ok2 and p.get("orig") == new and p.get("reviewed"), (ok2, (p.get("trans") or "")[:160]))
    # Dich lai khoi nay: con tro o khoi 1 -> chi khoi 1 gui di
    _goto_review(idx)
    blocks = (a.pages[idx].get("orig") or "").split("\n\n")
    a._rv_cur = None
    a.review_text.mark_set("insert", "1.0 + 2c")
    # khoi 1 dang GIU GOC (nhu khoi loi) -> Dich lai khoi nay phai dien ban dich (tu Google hoac bo nho dich
    # cung dich vu = cung ket qua: dung luat 'khong dich lai vi chat luong ben thu 3'); khoi 2 giu nguyen
    _tt = (a.pages[idx].get("trans") or "").split("\n\n")
    _tt[0] = blocks[0]
    a.pages[idx]["trans"] = "\n\n".join(_tt)
    tr_before = (a.pages[idx].get("trans") or "").split("\n\n")
    n0 = len(GCALLS)
    QP.clear()
    a._retranslate_block()
    ok3 = pump(a, lambda: "reapply_done" in QP and not a.job_queue.qsize(), 60)
    sent = GCALLS[n0:]
    tr_after = (a.pages[idx].get("trans") or "").split("\n\n")
    check("T14c Soat > Dich lai khoi nay: CHI khoi chua con tro duoc gui (khoi khac giu nguyen)",
          ok3 and all(x.strip() in blocks[0] or blocks[0].strip() in x for x in sent)
          and tr_after[1:] == tr_before[1:] and "GG:" in tr_after[0] and "GG:" not in tr_before[0], (ok3, QP[-4:], sent, blocks[:2], tr_before, tr_after))


def t15():
    DLG["open"] = BOOK
    a._searchable_pdf(wait=True)
    pump(a, lambda: not (getattr(a, "_srch_thread", None) and a._srch_thread.is_alive()), 30)
    outs = [f for f in os.listdir(WORK) if f.endswith("_searchable.pdf")]
    txt, n, same = "", 0, None
    if outs:
        d = fitz.open(os.path.join(WORK, outs[0]))
        n = len(d)
        txt = " ".join(p.get_text() for p in d).lower()
        s0 = fitz.open(BOOK)
        same = [round(d[i].rect.width) == round(s0[i].rect.width) for i in range(min(n, len(s0)))]
        s0.close()
        pix = d[2].get_pixmap(dpi=60)
        pix.save(os.path.join(EYE, "T15_searchable_p3.png"))
        d.close()
    check("T15 PDF tim duoc chu: tao <ten>_searchable.pdf, du 3 trang, trang scan tim duoc 'oxygen' (khong dich)",
          outs and n == 3 and "oxygen" in txt and "gg:" not in txt and all(same or [False]), (outs, n, txt[:200]))


def t16():
    import datetime as _dt

    p2 = os.path.join(WORK, "Hẹn giờ.pdf")
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(72, 90, 520, 160), "Vaccines train the immune system.", fontsize=12, fontname="helv")
    d.save(p2)
    d.close()
    a.files = [p2]
    a.add_paths([p2])
    clock = [_dt.datetime(2026, 12, 9, 10, 0, 0)]
    G.App._SCHED_NOW = lambda: clock[0]
    at = a._schedule_set((10, 1))
    r0 = a._schedule_tick()  # chua toi gio
    clock[0] = _dt.datetime(2026, 12, 9, 10, 1, 5)
    r1 = a._schedule_tick()
    ok = pump(a, lambda: a.job_thread is None and a.job_queue.empty()
              and any(p.get("source") == p2 and "GG:" in (p.get("trans") or "") for p in a.pages), 120)
    pg2 = [p for p in a.pages if p.get("source") == p2]
    G.App._SCHED_NOW = None
    check("T16 Hen gio (1 phut): chua toi -> khong chay; toi gio -> tu bat dau dich, xong trang",
          at is not None and r0 is None and r1 == "started" and ok and pg2 and "GG:" in (pg2[0].get("trans") or ""),
          (at, r0, r1, ok, len(pg2)))


def t17():
    from app import tray as _tr

    be = _tr._default_backend()
    if be is None:
        check("T17 khay he thong (bo qua: khong phai Windows/khong co pystray)", os.name != "nt", os.name)
        return
    a.settings["tray_icon"] = True
    pre = getattr(a, "_tray", None) is not None  # app tu bat khay luc mo (mac dinh tray_icon = True)
    ok = a._tray_start() or pre
    pump(a, lambda: False, 1.5)
    has = getattr(a, "_tray", None) is not None
    a._tray_stop()
    check("T17 khay he thong: bat duoc bieu tuong khay (pystray that), tat sach", ok and has and a._tray is None, (ok, pre, has))


def t18():
    p3 = os.path.join(WORK, "Bản sao.pdf")
    d = fitz.open()
    pg = d.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(72, 90, 520, 160), "Neutrophils arrive first at the site.", fontsize=12, fontname="helv")
    d.save(p3)
    d.close()
    a.layout_var.set(True)
    a.files = []
    a.add_paths([p3])
    a._start_job()
    pump(a, lambda: a.job_thread is None and a.job_queue.empty() and a._output_path_for(p3) is not None, 180)
    pump(a, lambda: not (getattr(a, "_layout_thread", None) and a._layout_thread.is_alive()), 180)
    pump(a, lambda: a._output_path_for(p3) is not None, 30)
    print("   T18 dbg:", a.files, a.status_var.get(), dict(a._output_paths), flush=True)
    a._selected_file = p3
    out = a._output_path_for(p3)
    DLG["save"] = os.path.join(WORK, "ban sao", os.path.basename(out or "x.pdf"))
    os.makedirs(os.path.dirname(DLG["save"]), exist_ok=True)
    dst = a._save_copy() if out else None
    same = bool(dst and os.path.exists(dst) and open(dst, "rb").read() == open(out, "rb").read())
    check("T18 Luu ban sao: file sao giong het ban dich, ban goc van con", out and same and os.path.exists(out), (out, dst))


for nm, fn in [("T1", t1), ("T14", t14), ("T15", t15), ("T16", t16), ("T17", t17), ("T18", t18)]:
    print("==", nm, flush=True)
    step(nm, fn)
check("T0 khong co ket noi mang that", not NET, len(NET))
try:
    a.destroy()
except Exception:  # noqa: BLE001
    pass
bad = [n for n, ok in R if not ok]
print(f"TONG: {len(R) - len(bad)}/{len(R)} OK", flush=True)
sys.exit(1 if bad else 0)
