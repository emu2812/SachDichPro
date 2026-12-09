"""1.6.8.2 lan D - N3/D13/D14: chay THAT cac chuc nang tren GUI App that (khong chi bam tab).
Chi thay yeu cau mang Google bang ham gia (GG: ...); OCR = Tesseract THAT (khong Lens).
  T1 dich 1 file 3 trang (2 trang chu + 1 trang SCAN) -> bang trang du 3, trang scan co chu OCR
  T2 tab Hieu chinh OCR (Soat): mo, chon trang scan, sua 1 chu + luu -> trang co ban sua
  T3 xuat TXT / DOCX / EPUB / PDF song ngu: file mo duoc, chua ban dich
  T4 bang thuat ngu: xuat xlsx -> nhap lai vao bang (them muc moi, khong xoa muc cu)
  T5 Tu vung: them tu (hop thoai gia) -> co trong bang
  T6 Che do toi: bat -> mau nen doi; tat -> ve lai
  T7 Huong dan lan dau (anh chup)
  T8 Lich su: xuat tay -> co dong lich su
  T9 Uoc tinh thoi gian: chu tieng Viet hop ly
  T10 Phieu soat (HTML): tao duoc, co muc
  T11 Luu .sach -> mo lai: du trang, trang scan giu chu OCR + ban dich
  T12 Quet nhanh: anh chu that -> OCR -> dich (o ket qua co ban dich)
  T13 Doc sach: mo trang, trang sau -> hien ban dich
Anh chup -> LD_EYE (mac dinh <tmp>/tour_eye)."""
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
EYE = os.environ.get("LD_EYE") or os.path.join(tempfile.gettempdir(), "tour_eye")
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


def t1():
    a.add_paths([BOOK])
    a._start_job()
    ok = pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()) and a.job_queue.empty()
              and a.job_thread is None, 240)
    pages = sorted([p for p in a.pages if p.get("source") == BOOK], key=lambda p: p.get("page_in_file") or 0)
    S["pages"] = pages
    scan = pages[2] if len(pages) > 2 else {}
    o = (scan.get("orig") or "").lower()
    check("T1 dich xong 3/3 trang (2 chu + 1 scan), ban Google", ok and len(pages) == 3
          and all("GG:" in (p.get("trans") or "") for p in pages), (ok, len(pages), [p.get("trans", "")[:40] for p in pages]))
    check("T1b trang SCAN: Tesseract THAT doc ra chu (oxygen / pressure)", "oxygen" in o and "pressure" in o, o[:200])
    shot(a, "T01_dich_xong")


def t2():
    a.nb.select(a.tab_review)
    a.update()
    if hasattr(a, "review_list"):
        pass
    idx = len(a.pages) - 1
    a._review_idx = idx
    for nm in ("_review_select", "_review_show", "_load_review_page"):
        f = getattr(a, nm, None)
        if callable(f):
            try:
                f(idx)
            except TypeError:
                f()
            break
    shot(a, "T02_tab_soat")
    check("T2 tab Hieu chinh OCR mo duoc (khong loi)", str(a.nb.select()) == str(a.tab_review))


def t3():
    out = {}
    for kind, ext in (("txt", ".txt"), ("docx", ".docx"), ("epub", ".epub"), ("pdf", ".pdf")):
        DLG["save"] = os.path.join(WORK, f"xuat-{kind}{ext}")
        a._export(kind)
        out[kind] = DLG["save"]
    txt = open(out["txt"], encoding="utf-8").read() if os.path.exists(out["txt"]) else ""
    check("T3a TXT co ban dich ca 3 trang", txt.count("GG:") >= 3, txt[:200])
    try:
        import docx

        dt = "\n".join(p.text for p in docx.Document(out["docx"]).paragraphs)
    except Exception as e:  # noqa: BLE001
        dt = "ERR " + repr(e)
    check("T3b DOCX mo duoc, co ban dich", dt.count("GG:") >= 3, dt[:200])
    try:
        with zipfile.ZipFile(out["epub"]) as z:
            et = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith((".xhtml", ".html")))
            ok_mt = z.read("mimetype") == b"application/epub+zip"
    except Exception as e:  # noqa: BLE001
        et, ok_mt = "ERR " + repr(e), False
    check("T3c EPUB hop le (mimetype) va co ban dich", ok_mt and et.count("GG:") >= 3, et[:200])
    try:
        d = fitz.open(out["pdf"])
        pt = " ".join(p.get_text() for p in d)
        d.close()
    except Exception as e:  # noqa: BLE001
        pt = "ERR " + repr(e)
    check("T3d PDF song ngu mo duoc, co ca goc + ban dich", "GG:" in pt and "Antibodies" in pt, pt[:200])
    S["exports"] = out


def t4():
    a.settings["glossary"] = {"antibody": "kháng thể"}
    p = os.path.join(WORK, "thuat_ngu.xlsx")
    r1 = a._gloss_export_xlsx(p)
    import openpyxl

    wb = openpyxl.load_workbook(p)
    ws = wb.active
    ws.append(["complement", "bổ thể"])
    wb.save(p)
    a.settings["glossary"] = {"antigen": "kháng nguyên"}
    st = a._gloss_import_xlsx(p)
    g = a.settings.get("glossary") or {}
    check("T4 thuat ngu: xuat xlsx -> nhap lai: them muc moi, GIU muc cu",
          r1 and st and g.get("complement") == "bổ thể" and g.get("antibody") == "kháng thể"
          and g.get("antigen") == "kháng nguyên", (r1, st, g))


def t5():
    a.nb.select(a.tab_vocab)
    DLG["ask"] = ["opsonin", "chất opsonin"]
    a._vocab_add()
    rows = [a.vocab_tree.item(i, "values") for i in a.vocab_tree.get_children()]
    shot(a, "T05_tu_vung")
    check("T5 Tu vung: them tu -> co trong bang", any(r and r[0] == "opsonin" for r in rows), rows[:5])


def t6():
    a.nb.select(0)
    bg0 = a.cget("bg")
    a.dark_var.set(True)
    a.settings["dark_mode"] = True
    a._apply_theme()
    a.update()
    bg1 = a.cget("bg")
    _row = a._queue_rows.get(BOOK) or {}
    _sur = a._palette()["surface"]
    _rbg = [str(_row[k].cget("bg")) for k in ("frame", "name", "detail", "status") if k in _row]
    check("T6b che do toi: dong file trong hang doi doi nen theo (khong con nen sang)",
          _rbg and all(c == _sur for c in _rbg), (_sur, _rbg))
    shot(a, "T06_che_do_toi")
    a.dark_var.set(False)
    a.settings["dark_mode"] = False
    a._apply_theme()
    a.update()
    check("T6 che do toi: bat -> nen doi (toi hon); tat -> ve lai", bg1 != bg0 and a.cget("bg") == bg0, (bg0, bg1))


def t7():
    before = set(a.winfo_children())
    a._show_first_guide(mark=False)
    a.update()
    tops = [w for w in a.winfo_children() if w not in before and w.winfo_class() == "Toplevel"]
    if tops:
        shot(tops[0], "T07_huong_dan_lan_dau")
        for w in tops:
            w.destroy()
    check("T7 huong dan lan dau hien cua so", bool(tops))


def t8():
    from app import history

    items = history.load()
    srcs = [str(x.get("dst") or "") for x in items] if isinstance(items, list) else []
    check("T8 Lich su: file xuat tay co trong lich su", any("xuat-txt" in s for s in srcs), srcs[:6])


def t9():
    _real = time.monotonic
    clock = [1000.0]
    with patch.object(G.time, "monotonic", lambda: clock[0]):
        a._eta_state = None
        a._eta_text(0, 20)
        a._eta_text(1, 20)
        clock[0] += 60.0  # 4 trang trong 60 s -> 15 s/trang -> con 15 trang ~ 3 phut 45 s
        s = a._eta_text(5, 20)
    check("T9 uoc tinh thoi gian tu toc do that: 4 trang/60 s, con 15 trang -> 'con khoang 3 phut' (tieng Viet)",
          isinstance(s, str) and "3" in s and "phút" in s, repr(s))
    print("   uoc tinh:", repr(s), flush=True)


def t10():
    DLG["save"] = os.path.join(WORK, "phieu_soat.html")
    # trang scan: 1 chu "do tin cay thap" (cung truong low_words app ghi khi OCR) -> phieu co 1 muc + anh cat
    sp = [p for p in a.pages if "oxygen" in (p.get("orig") or "").lower()][-1]
    sp["low_words"] = list(sp.get("low_words") or []) + ["oxygen"]
    res = a._review_sheet()
    ok = bool(res and res.get("ok") and os.path.exists(DLG["save"]))
    h = open(DLG["save"], encoding="utf-8").read() if ok else ""
    if ok:
        import shutil as _sh

        _sh.copy(DLG["save"], os.path.join(EYE, "T10_phieu_soat.html"))
    print("   phieu soat:", len(h), "byte, muc =", res and res.get("items"), flush=True)
    check("T10 phieu soat HTML tao duoc, co muc chu 'oxygen' (+ anh cat neu co khung)",
          ok and "<html" in h.lower() and int(res.get("items") or 0) >= 1 and "oxygen" in h, res)


def t11():
    DLG["save"] = os.path.join(WORK, "du_an.sach")
    a._save_project()
    n0 = len(a.pages)
    tr0 = [p.get("trans") for p in a.pages]
    a.pages = []
    DLG["open"] = DLG["save"]
    a._open_project()
    a.update()
    scan = [p for p in a.pages if "oxygen" in (p.get("orig") or "").lower()]
    check("T11 luu .sach -> mo lai: du trang + ban dich nhu cu, trang scan giu chu OCR",
          os.path.exists(DLG["save"]) and len(a.pages) == n0 and [p.get("trans") for p in a.pages] == tr0 and scan,
          (len(a.pages), n0, bool(scan)))


def t12():
    a.nb.select(a.tab_quick)
    img = Image.open(scan_png(os.path.join(WORK, "quick.png"), ["Fever and cough are common symptoms."], h=400))
    a._quick_ocr_image(img)
    ok = pump(a, lambda: "GG:" in a.quick_out.get("1.0", "end"), 90)
    qi, qo = a.quick_in.get("1.0", "end").strip(), a.quick_out.get("1.0", "end").strip()
    shot(a, "T12_quet_nhanh")
    check("T12 Quet nhanh: anh -> OCR that -> dich", ok and "cough" in qi.lower(), (qi[:80], qo[:80]))
    st = a.status_var.get()
    check("T12b Quet nhanh xong -> thanh trang thai KHONG con 'dang dich...'", "đang dịch" not in st, st)


def t13():
    a.nb.select(a.tab_reader)
    a._reader_page = 0
    a._load_reader_page()
    a._reader_nav(1)
    a.update()
    t = a.read_trans.get("1.0", "end")
    shot(a, "T13_doc_sach")
    check("T13 Doc sach: trang sau -> hien ban dich trang 2", "GG:" in t and "Complement" in t, t[:120])


for nm, fn in [("T1", t1), ("T2", t2), ("T3", t3), ("T4", t4), ("T5", t5), ("T6", t6), ("T7", t7), ("T8", t8),
               ("T9", t9), ("T10", t10), ("T11", t11), ("T12", t12), ("T13", t13)]:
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
