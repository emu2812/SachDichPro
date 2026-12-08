"""1.6.8.2 (parent muc 12, 22:46): nang cap online lam lai MOI dinh dang da chon - copy khung test_n3_upgrade_gui
(GUI that, Google/offline gia, tripwire). X = "Word giữ bố cục" (PDF nguon o cache), Y = "PDF + Word" (+ song ngu).
Chay: xvfb-run -a python tests/test_v1682_upgrade.py ; FAIL tren 1.6.8.1 (khong co lua chon) va ban hong.

GOC: FIXO (2026-11-28): N3 KIEM DUONG qua GUI THAT (Tk duoi xvfb), engine Google / offline
GIA (dem request, Google gia hieu lo google_batch "\n\n"), tripwire socket, cai dat MAC DINH
THAT (google_batch mac dinh, tu ghi PDF bo cuc BAT). Yeu cau user N3 (2026-11-24): o che do (2),
Google loi -> dich offline du phong; Google dung lai duoc -> app TU dich lai cac khoi offline do
bang Google, cap nhat file ket qua, bao user 1 lan; KHONG dich lai doan da co ban Google.

  P  PDF (2): hen 'offline_job' trong phien -> tick THAT (_auto_resume_tick).
  O  DOCX (2): tick -> file .docx cap nhat.
  I  Anh (2): tick -> ban Google trong app.
  S  PDF (2): kho PendingUpgrades (_pending_upgrade_tick -> upgrade_all/upgrade_job).
  R  PDF + DOCX (2): tat app khi Google con loi -> mo lai -> Google ve -> nang cap file.
  T  Google qua lop su co THAT (GOOGLE_OUTAGE): tick trong khoang nghi -> giu ban offline + tu hen lai;
     tick sau -> nang cap du (phat hien phu FIXN).
  W  (1) -> Tam dung -> doi (2) o the tam dung + Google loi -> Tiep tuc -> tick.
(Khoi (3) khong bao gio tu len Google: kiem o tests/test_mode3_simple.py C/X.)

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_n3_upgrade_gui.py [kich ban...]
       -> "PASSED n/m".
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # SD_SRC=<cay cu/hong> -> FAIL

import json  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi"}, _f)  # che do: MAC DINH THAT

from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# ---------------------------------------------------------------- tripwire mang
NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


# ---------------------------------------------------------------- engine gia
class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.google_ok = []  # text Google DA DICH (gui di thanh cong)
        self.google_try = []  # (t, text) moi lan goi Google (ke ca loi)
        self.argos_ok = []
        self.argos_try = []
        self.google_down = False  # True -> ConnectionError (mat mang)
        self.argos_missing = False  # True -> thieu bo dich offline
        self.hold_mark = None  # doan dang "bay": engine giu lai toi khi release
        # MINORFIX-C A5: Office (FIXT) gui CA FILE 1 lo -> lo dang "bay" chua doan delta
        # chua moi doan; True -> lo dang bay cung loi (Google rot GIUA request).
        self.fail_inflight = False
        self.identity = False  # A5(5): Google tra lai NGUYEN VAN ban goc
        self.hit = threading.Event()
        self.release = threading.Event()

    def _hold(self, text):
        if self.hold_mark and self.hold_mark in text and not self.hit.is_set():
            self.hit.set()
            self.release.wait(30)

    def google(self, text, src, dst, *a, **k):
        down = self.google_down  # quyet dinh LUC VAO (doan dang bay giu ket qua cu)
        with self.lock:
            self.google_try.append((time.time(), text))
        self._hold(text)
        time.sleep(0.02)
        if self.fail_inflight and self.google_down:
            down = True
        if down:
            raise ConnectionError("Không kết nối được mạng (giả lập)")
        with self.lock:
            self.google_ok.append(text)
        if self.identity:
            return text
        # lo google_batch (noi bang "\n\n") -> moi doan co ban dich rieng (nhu Google that)
        return "\n\n".join("GG: " + seg for seg in text.split("\n\n"))

    def argos(self, text, src, dst, terms=None):
        missing = self.argos_missing
        with self.lock:
            self.argos_try.append(text)
        self._hold(text)
        time.sleep(0.02)
        if missing:
            raise OM.OfflineUnavailableError("chưa có bộ dịch offline (giả lập)")
        with self.lock:
            self.argos_ok.append(text)
        return "OFF: " + text


WW = {"w": World()}
JOB_STARTS = [0]
_orig_start_job = G.App._start_job


def _count_start_job(self, *a, **k):
    JOB_STARTS[0] += 1
    return _orig_start_job(self, *a, **k)


G.App._start_job = _count_start_job
_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].google(*a, **k)),
    patch.object(T, "_argos_translate", side_effect=lambda *a, **k: WW["w"].argos(*a, **k)),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(OP, "MIN_PROBE_GAP", 1.0),
    patch.object(OP, "NETWORK_PROBE_GAP", 1.0),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(G, "open_path", lambda p: True),  # khong goi xdg-open that
    patch.object(socket.socket, "connect", _net_trip),
    patch.object(socket, "create_connection", _net_trip),
    patch.object(socket, "getaddrinfo", _net_trip),
]
for _p in _PATCHES:
    _p.start()

def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


G.pdf_page_text = _blocks_text

WORK = tempfile.mkdtemp(prefix="n3gui ")
NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india"]


def make_pdf(tag):
    path = os.path.join(WORK, f"sach_{tag}.pdf")
    paras = []
    d = fitz.open()
    for pg in range(3):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(3):
            txt = f"{tag} {NAMES[pg * 3 + k]} the weather is pleasant in the old garden today."
            paras.append(txt)
            page.insert_textbox(fitz.Rect(72, y, 520, y + 40), txt, fontsize=11, fontname="helv")
            y += 120
    d.save(path)
    d.close()
    return path, paras


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def job_done(app):
    return not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()


def mk_app(mode, policy="offline"):
    a = G.App()
    # SAVE (v1.6.7): suite dem so doan TUNG engine dich trong DOT DICH; tu ghi PDF
    # giu bo cuc sau dot (dich lai theo khoi, chay nen) kiem rieng o
    # tests/test_save_location.py -> tat o day.
    a.layout_var.set(False)
    a.update()
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "offline_fallback_policy": policy, "src_lang": "en",
                       "dst_lang": "vi"})
    config.apply_translate_mode(a.settings, mode)
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_mode_badge()
    a._ms_missing_for_job = lambda: []
    a.files = []
    return a


BADGE = {"online_only": "mode_online_only", "online_ask_offline": "mode_online_ask",
         "offline_only": "mode_offline_only"}


def pause_card_state(app, mode):
    """(ok, ly_do): the tam dung dang hien, 3 radio dung nhan i18n, radio dang
    chon = mode, nut Tiep tuc dich trong the bat."""
    try:
        why = []
        if app._pause_card.winfo_manager() == "" or not app._pause_card.winfo_ismapped():
            why.append("the chua hien")
        if sorted(app._pause_radios) != sorted(config.TRANSLATE_MODES):
            why.append("thieu radio")
        for m, r in app._pause_radios.items():
            if r.cget("text") != app.t("pc_" + m) or not r.winfo_ismapped():
                why.append("nhan/hien radio " + m)
        sel = [m for m, r in app._pause_radios.items() if r.instate(["selected"])]
        if sel != [mode] or app._mode_quick_var.get() != mode:
            why.append(f"radio chon {sel} != {mode}")
        if str(app.btn_pause_card_resume.cget("state")) != "normal" or not app.btn_pause_card_resume.winfo_ismapped():
            why.append("nut Tiep tuc trong the khong bam duoc")
        return not why, "; ".join(why)
    except Exception as e:  # noqa: BLE001
        return False, repr(e)


def hint_ok(app):
    """Goi y doi che do: the tam dung dang hien (dong dau "Phần còn lại dịch bằng:"
    + 3 radio) - khi do thanh trang thai KHONG lap cau goi y; khong co the thi
    thanh trang thai phai mang cau goi y."""
    st = app.status_var.get()
    try:
        shown = app._pause_card.winfo_manager() != ""
    except Exception:  # noqa: BLE001
        shown = False
    if shown:
        return app._pause_card_msg.cget("text") == app.t("pause_card_lead") and app.t("pause_mode_hint") not in st
    return app.t("pause_mode_hint") in st


def disk_mode():
    with open(config.SETTINGS_PATH, encoding="utf-8") as fh:
        return json.load(fh).get("translate_mode")



# ====================================================================== G3f B1 combo
# MAC DINH THAT: google_batch BAT, tu ghi PDF giu bo cuc BAT, GOOGLE_PACE.GAP=0.
import docx  # noqa: E402
import openpyxl  # noqa: E402
import pptx  # noqa: E402
from PIL import Image  # noqa: E402
from pptx.util import Inches  # noqa: E402

from app import google_batch as GB  # noqa: E402
from app.online_policy import PendingUpgrades  # noqa: E402

patch.object(GB.GOOGLE_PACE, "GAP", 0.0).start()

IMG_TEXT = {}


def fake_ocr(img, src, opts, tess=None, *a, **k):
    t = IMG_TEXT.get("text", "")
    return {"text": t, "avg_conf": 95.0, "warnings": [], "low_conf_words": [],
            "blocks": [{"text": p, "words": [{"text": w, "conf": 95} for w in p.split()]} for p in t.split("\n\n")]}


G.ocr_page = fake_ocr
G.load_image = lambda p, *a, **k: Image.new("RGB", (50, 50), "white")
VERDICT = []


def make_docx(path, tag, n=3):
    d = docx.Document()
    for i in range(n):
        d.add_paragraph(f"{tag} {NAMES[i]} the weather is pleasant in the old garden today.")
    d.save(path)


def make_xlsx(path, tag, n=3):
    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(n):
        ws.cell(row=i + 1, column=1, value=f"{tag} {NAMES[i]} the weather is pleasant in the old garden today.")
    wb.save(path)


def make_pptx(path, tag, n=3):
    pr = pptx.Presentation()
    for i in range(n):
        s = pr.slides.add_slide(pr.slide_layouts[5])
        tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
        tb.text_frame.text = f"{tag} {NAMES[i]} the weather is pleasant in the old garden today."
    pr.save(path)


def make_pdf2(work, tag):
    path = os.path.join(work, f"sach_{tag}.pdf")
    d = fitz.open()
    for pg in range(3):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(3):
            txt = f"{tag} {NAMES[pg * 3 + k]} the weather is pleasant in the old garden today."
            page.insert_textbox(fitz.Rect(72, y, 520, y + 40), txt, fontsize=11, fontname="helv")
            y += 120
    d.save(path)
    d.close()
    return path


def reset_store():
    p = PendingUpgrades().path
    for f in (p, p + ".tmp"):
        try:
            os.remove(f)
        except OSError:
            pass


def store_dump():
    try:
        with open(PendingUpgrades().path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001
        return {}
    return {os.path.basename(v.get("dst", "")): (v.get("mode"), v.get("pending_blocks")) for v in data.values()}


def mk_app_default(mode):
    a = mk_app(mode)
    a.layout_var.set(True)
    a.settings.pop("google_batch", None)
    a.translator.settings = a.settings
    return a


def settle(a, secs=150):
    pump(a, lambda: job_done(a), secs)
    end = time.time() + secs
    while time.time() < end:
        a.update()
        busy = a._gui_busy() or (getattr(a, "_image_upgrade_thread", None) and a._image_upgrade_thread.is_alive())
        if not busy and job_done(a):
            break
        time.sleep(0.05)
    pump(a, lambda: False, 2.0)


def force_upgrades(a):
    """Gia lap 'Google co lai' + moi tick nang cap (store + anh)."""
    try:
        a._pending_upgrade_tick()
    except Exception as e:  # noqa: BLE001
        print("   tick loi:", repr(e))
    settle(a, 90)
    try:
        a._start_image_upgrade()
    except Exception as e:  # noqa: BLE001
        print("   image upgrade loi:", repr(e))
    settle(a, 60)


# ---------------------------------------------------------------- PDF scan gia
# Trang scan: khong lop chu, OCR (gia) doc nhan gan tren anh render -> duong that
# _process_pdf_page -> decide_page_ocr -> ocr_page -> _translate_page_data.
_real_scan = G.pdf_page_has_scan_image
_real_blank = G.pdf_page_is_blank


def _is_scan(path):
    return "_scan" in os.path.basename(str(path)) and str(path).lower().endswith(".pdf")


G.pdf_page_has_scan_image = lambda path, pg, *a, **k: True if _is_scan(path) else _real_scan(path, pg, *a, **k)
G.pdf_page_is_blank = lambda path, pg, *a, **k: False if _is_scan(path) else _real_blank(path, pg, *a, **k)


def _render(path, pg, *a, **k):
    im = Image.new("RGB", (50, 50), "white")
    if _is_scan(path):
        im.info["label"] = (f"M3Scan p{pg} alpha the weather is pleasant.\n\n"
                            f"M3Scan p{pg} bravo the weather is pleasant.")
    return im


G.pdf_render_page = _render


def fake_ocr2(img, src, opts, tess=None, *a, **k):
    t = getattr(img, "info", {}).get("label") or IMG_TEXT.get("text", "")
    return {"text": t, "avg_conf": 95.0, "warnings": [], "low_conf_words": [], "engine": "gia", "columns": 1,
            "prep": {"steps": []},
            "blocks": [{"text": p, "words": [{"text": w, "conf": 95} for w in p.split()]} for p in t.split("\n\n")]}


G.ocr_page = fake_ocr2


def make_scan_pdf(work, tag="scan"):
    path = os.path.join(work, f"c2_{tag}.pdf")
    d = fitz.open()
    for _ in range(2):
        p = d.new_page(width=595, height=842)
        p.draw_rect(fitz.Rect(10, 10, 585, 832), color=(0.9, 0.9, 0.9), fill=(0.97, 0.97, 0.97))
    d.save(path)
    d.close()
    return path


def sent_of(w):
    with w.lock:
        return [t for _, t in w.google_try]


def leak(w, tags, since=0):
    s = sent_of(w)[since:]
    return sorted({p for p in tags for t in s if p in t})


def auto_resume_job(a):
    """Gia lap hen 'tu dich tiep' (action job) toi gio."""
    try:
        a._cancel_auto_resume()
        a._auto_resume_failures_before = 1
        a._auto_resume_action = "job"
        a._auto_resume_tick()
    except Exception as e:  # noqa: BLE001
        print("   auto resume loi:", repr(e))
    settle(a, 120)


def reopen(a):
    a._cancel_auto_resume()
    a.destroy()
    b = G.App()
    b.update()
    pump(b, lambda: False, 2.0)
    return b




# ====================================================================== helpers FIXM
def paras_out(app, path):
    pages = sorted([p for p in app.pages if p.get("source") == path], key=lambda p: p.get("page_in_file") or 0)
    out = []
    for p in pages:
        out += [x for x in (p.get("trans") or "").split("\n\n") if x.strip()]
    return pages, out


def page_trans(app, path):
    return {p.get("page_in_file"): p.get("trans") for p in app.pages if p.get("source") == path}


def _running(a):
    return bool(a.job_thread and a.job_thread.is_alive())


def _layout_export(a, src, tag):
    dst = os.path.join(os.path.dirname(src), f"{tag}-layout.pdf")
    a._run_layout_export([(src, dst)])
    pump(a, lambda: _running(a), 3)
    settle(a, 120)
    return dst


def apply_edit(a, idx, text, timeout=30.0):
    """Ap dung THAT trong o soat (review_page + review_text + _apply_review, luong nen)."""
    done = []
    _orig_put = a.job_queue.put

    def _put(item, *x, **k):
        if isinstance(item, tuple) and item and item[0] == "reapply_done":
            done.append(item[1])
        return _orig_put(item, *x, **k)

    a.job_queue.put = _put
    try:
        a.review_page.set(f"Trang {idx + 1}")
        a.review_text.delete("1.0", "end")
        a.review_text.insert("1.0", text)
        a._apply_review()
        ok = pump(a, lambda: bool(done), timeout)
        pump(a, lambda: False, 0.5)
        return ok
    finally:
        a.job_queue.put = _orig_put


DIALOGS = []
for _nm in ("showinfo", "showwarning", "askyesno", "askyesnocancel", "askokcancel", "showerror"):
    _real = getattr(G.messagebox, _nm, None)
    if _real is None:
        continue

    def _rec(*a, _n=_nm, **k):
        DIALOGS.append((_n, str(a[:1])[:60]))
        return False

    patch.object(G.messagebox, _nm, _rec).start()


def n_google(w, tags):
    """So doan (theo tag) da toi Google."""
    return len(leak(w, tags))


def tags_of(tag, k):
    return [f"{tag} {n}" for n in NAMES[:k]]



# ====================================================================== FIXO: N3 kiem DUONG
import glob  # noqa: E402

TR_EXC = []
G.App.report_callback_exception = lambda self, e, v, tb: TR_EXC.append(repr(v)[:200])


def ok_texts(w):
    with w.lock:
        return list(w.google_ok)


def out_files(work, ext):
    return sorted(f for f in glob.glob(os.path.join(work, "*" + ext)) if "-vi" in os.path.basename(f))


def file_paras(f):
    """Cac doan chu trong file ket qua tren dia (PDF: khoi; DOCX: doan)."""
    if f.lower().endswith(".pdf"):
        d = fitz.open(f)
        try:
            return [b[4].strip().replace("\n", " ") for pg in d for b in pg.get_text("blocks") if b[4].strip()]
        finally:
            d.close()
    return [p.text.strip() for p in docx.Document(f).paragraphs if p.text.strip()]


def upgraded_lines(a):
    return [ln for ln in a.log_text.get("1.0", "end").splitlines() if "Đã nâng cấp" in ln]


def n_upgraded_lines(a):
    return sum(1 for ln in a.log_text.get("1.0", "end").splitlines() if "Đã nâng cấp" in ln)


def setup(kind, tag, start_mode="online_ask_offline", pause_switch=False):
    """Dot dich (2) (mac dinh that + du phong offline da nho): Google LOI giua chung
    (sau doan delta) -> phan con lai dich offline du phong."""
    reset_store()
    work = tempfile.mkdtemp(prefix=f"n3gui {tag} ", dir=os.environ.get("TMPDIR"))
    w = WW["w"] = World()
    if kind == "pdf":
        src = make_pdf2(work, tag)
        tags = tags_of(tag, 9)
        w.hold_mark = f"{tag} delta"
    elif kind == "docx":
        src = os.path.join(work, f"{tag}_doc.docx")
        make_docx(src, tag, n=6)
        tags = tags_of(tag, 6)
        w.hold_mark = f"{tag} delta"
        # MINORFIX-C A5 (ly do sua test): tu FIXT (2026-11-30, batching Office) ca file
        # .docx di 1 lo -> fake cu quyet dinh 'loi' LUC VAO nen lo dang bay thanh cong,
        # 0 doan offline -> kich ban O/R-docx mat tien de (do 66/69). Google rot GIUA
        # lo dang bay = dung tinh huong user that (mat mang giua chung).
        w.fail_inflight = True
    else:
        src = os.path.join(work, f"{tag}_img.png")
        Image.new("RGB", (50, 50), "white").save(src)
        IMG_TEXT["text"] = "\n\n".join(f"{tag} {n} the weather is pleasant." for n in NAMES[:4])
        tags = tags_of(tag, 4)
        w.google_down = True  # anh = 1 khoi: Google loi tu dau
    a = mk_app_default(start_mode)
    if FMT["pdf"]:
        G.set_out_format(a.settings, FMT["pdf"], kind="pdf")
        a.settings["bilingual"] = FMT["bi"]
        a.bilingual_var.set(FMT["bi"])
    a.add_paths([src])
    a._start_job()
    if w.hold_mark:
        check(f"{tag} toi doan delta", pump(a, w.hit.is_set, 120))
        if pause_switch:
            a.btn_pause.invoke()
            w.google_down = True
            w.release.set()
            pump(a, lambda: False, 1.5)
            a._pause_radios["online_ask_offline"].invoke()
            pump(a, lambda: False, 0.3)
            a.settings["offline_fallback_policy"] = "offline"
            a.btn_pause_card_resume.invoke()
        else:
            w.google_down = True
            w.release.set()
    settle(a, 240)
    pump(a, lambda: False, 6.0)  # tick N3 sau dot (2 s) chay xong khi Google con loi
    gg = {t for t in tags for x in ok_texts(w) if t in x}
    off = [t for t in tags if t not in gg]
    return a, w, work, src, tags, sorted(gg), off


def after_checks(a, w, tag, kind, work, src, tags, gg, off, n0, label, mem=True, file_ok=True):
    sent = sent_of(w)[n0:]
    got = sorted({t for t in tags for s in sent if t in s})
    check(f"{label}: Google nhan DUNG cac doan offline du phong ({len(off)})", got == sorted(off), (got, off))
    check(f"{label}: khong gui lai doan da co ban Google", not (set(got) & set(gg)), sorted(set(got) & set(gg)))
    if mem:
        pg = [p for p in a.pages if p.get("source") == src]
        check(f"{label}: trang het co offline", pg and all(not p.get("offline") for p in pg),
              [(p.get("page_in_file"), p.get("offline")) for p in pg])
        if kind != "docx":
            _p, outs = paras_out(a, src)
            check(f"{label}: ban dich trong app = ban Google", outs and all(o.startswith("GG: ") for o in outs),
                  [o[:10] for o in outs])
    if file_ok:
        ext = ".pdf" if kind == "pdf" else ".docx"
        fs = out_files(work, ext)
        paras = file_paras(fs[0]) if fs else []
        check(f"{label}: file ket qua tren dia cap nhat ban Google (0 doan OFF)",
              len(fs) == 1 and paras and not [x for x in paras if x.startswith("OFF:")]
              and all(any(x.startswith("GG: " + t) for x in paras) for t in tags),
              (fs, [x[:14] for x in paras]))
    check(f"{label}: so N3 het viec", not store_dump(), store_dump())


def scen_P():
    """PDF (2) chi co khoi du phong -> hen 'offline_job' trong phien -> tick THAT."""
    print("\n===== P: PDF (2), Google loi giua chung -> hen offline_job -> Google ve -> tick")
    tag = "Np"
    a, w, work, src, tags, gg, off = setup("pdf", tag)
    check("P co doan offline du phong + doan Google", bool(off) and bool(gg), (gg, off))
    check("P hen 'offline_job' (khong phai (3))", a._auto_resume_action == "offline_job", a._auto_resume_action)
    check("P so N3 ghi online_ask_offline", any(m == "online_ask_offline" for m, _n in store_dump().values()),
          store_dump())
    w.google_down = False
    n0 = len(sent_of(w))
    u0 = n_upgraded_lines(a)
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    a._auto_resume_tick()
    settle(a, 240)
    pump(a, lambda: False, 6.0)
    after_checks(a, w, tag, "pdf", work, src, tags, gg, off, n0, "P")
    check("P bao user DUNG 1 lan 'Đã nâng cấp'", n_upgraded_lines(a) - u0 == 1, n_upgraded_lines(a) - u0)
    check("P khong con hen", not a._auto_resume_action, a._auto_resume_action)
    a._cancel_auto_resume()
    a.destroy()


def scen_O():
    """DOCX (2): hen offline_job -> tick -> file .docx cap nhat."""
    print("\n===== O: DOCX (2), Google loi -> offline du phong -> tick nang cap")
    tag = "No"
    a, w, work, src, tags, gg, off = setup("docx", tag)
    check("O co doan offline du phong", bool(off), off)
    check("O hen 'offline_job'", a._auto_resume_action == "offline_job", a._auto_resume_action)
    w.google_down = False
    n0 = len(sent_of(w))
    u0 = n_upgraded_lines(a)
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    a._auto_resume_tick()
    settle(a, 240)
    pump(a, lambda: False, 6.0)
    after_checks(a, w, tag, "docx", work, src, tags, gg, off, n0, "O")
    # A5(1): DOCX nang cap qua tick: file dung nhung truoc day KHONG co dong "✓ Đã nâng cấp".
    check("O A5(1) bao user DUNG 1 lan 'Đã nâng cấp'", n_upgraded_lines(a) - u0 == 1, n_upgraded_lines(a) - u0)
    a._cancel_auto_resume()
    a.destroy()


def scen_I():
    """Anh (2): toan bo offline -> tick -> ban Google trong app."""
    print("\n===== I: ANH (2), Google loi -> offline -> tick nang cap")
    tag = "Ni"
    a, w, work, src, tags, gg, off = setup("img", tag)
    check("I 4 doan offline", len(off) == 4, off)
    w.google_down = False
    n0 = len(sent_of(w))
    u0 = n_upgraded_lines(a)
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    a._auto_resume_tick()
    settle(a, 240)
    pump(a, lambda: False, 6.0)
    after_checks(a, w, tag, "img", work, src, tags, gg, off, n0, "I", file_ok=False)
    check("I bao user 'Đã nâng cấp' (>=1)", n_upgraded_lines(a) - u0 >= 1, n_upgraded_lines(a) - u0)
    # A5(3): anh 4 doan nang cap -> DUNG 1 thong bao, so = 4 (truoc day '3' / 2 thong bao).
    _ul = upgraded_lines(a)[u0:]
    check("I A5(3) dung 1 thong bao 'Đã nâng cấp'", len(_ul) == 1, _ul)
    check("I A5(3) so doan trong thong bao = 4", bool(_ul) and re.search(r"\b4\b", _ul[-1]) is not None, _ul)
    a._cancel_auto_resume()
    a.destroy()


def scen_S():
    """PDF (2): duong kho PendingUpgrades (Google ve -> _pending_upgrade_tick) cap nhat file."""
    print("\n===== S: PDF (2) -> kho PendingUpgrades (force_upgrades)")
    tag = "Ns"
    a, w, work, src, tags, gg, off = setup("pdf", tag)
    w.google_down = False
    a._cancel_auto_resume()
    n0 = len(sent_of(w))
    u0 = n_upgraded_lines(a)
    force_upgrades(a)
    after_checks(a, w, tag, "pdf", work, src, tags, gg, off, n0, "S", mem=False)
    check("S bao user DUNG 1 lan 'Đã nâng cấp'", n_upgraded_lines(a) - u0 == 1, n_upgraded_lines(a) - u0)
    a._cancel_auto_resume()
    a.destroy()


def scen_R():
    """PDF + DOCX (2): TAT app khi Google con loi -> mo lai -> Google ve -> nang cap file."""
    print("\n===== R: PDF/DOCX (2) -> tat app -> mo lai -> Google ve")
    for kind, tag in (("pdf", "Nr"), ("docx", "Nrd")):
        a, w, work, src, tags, gg, off = setup(kind, tag)
        w.google_down = False
        n0 = len(sent_of(w))
        a = reopen(a)
        a._ms_missing_for_job = lambda: []
        pump(a, lambda: False, 3.0)
        force_upgrades(a)
        after_checks(a, w, tag, kind, work, src, tags, gg, off, n0, f"R-{kind}", mem=False)
        check(f"R-{kind} mo lai: bao user 'Đã nâng cấp' 1 lan", n_upgraded_lines(a) == 1, n_upgraded_lines(a))
        a._cancel_auto_resume()
        a.destroy()


def scen_W():
    """(1) -> TAM DUNG -> doi (2) o the tam dung -> Google loi -> Tiep tuc -> tick: van nang cap."""
    print("\n===== W: (1) tam dung -> (2) (the tam dung) + Google loi -> Tiep tuc -> tick")
    tag = "Nw"
    a, w, work, src, tags, gg, off = setup("pdf", tag, start_mode="online_only", pause_switch=True)
    check("W co doan offline du phong", bool(off), off)
    check("W hen 'offline_job'", a._auto_resume_action == "offline_job", a._auto_resume_action)
    w.google_down = False
    n0 = len(sent_of(w))
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    a._auto_resume_tick()
    settle(a, 240)
    pump(a, lambda: False, 6.0)
    after_checks(a, w, tag, "pdf", work, src, tags, gg, off, n0, "W")
    a._cancel_auto_resume()
    a.destroy()


def _google_via_outage(*args, **kw):
    """Google gia QUA lop su co that (call_through_outage / GOOGLE_OUTAGE) nhu duong
    requests that: mat mang -> requests.ConnectionError (loai 'su co')."""
    import requests

    def _attempt():
        try:
            return WW["w"].google(*args, **kw)
        except ConnectionError as e:
            raise requests.ConnectionError(str(e)) from None

    return GB.call_through_outage(_attempt)


def scen_T():
    """Phat hien phu FIXN ('tick chay nhung Google nhan 0 doan') = tick toi khi bo dem su
    co Google (GOOGLE_OUTAGE: het kien nhan, 1 request / khoang nghi) con trong khoang
    nghi -> moi doan bi tu choi ngay. Phai TU LANH: ban offline giu nguyen, con hen
    'offline_job'; tick sau khoang nghi (hen that cua app >= 60 s >= LONGEST_PAUSE)
    -> nang cap du. Thoi gian rut ngan: PATIENCE 6 s, nghi 2..8 s."""
    print("\n===== T: Google qua lop su co that -> tick trong khoang nghi -> giu + hen lai -> tick sau nang cap")
    tag = "Nt"
    ps = [
        patch.object(T, "_google_translate", side_effect=_google_via_outage),
        patch.object(GB.OutageBackoff, "PATIENCE", 6.0),
        patch.object(GB.OutageBackoff, "FIRST_PAUSE", 2.0),
        patch.object(GB.OutageBackoff, "LONGEST_PAUSE", 8.0),
    ]
    for p_ in ps:
        p_.start()
    try:
        a, w, work, src, tags, gg, off = setup("pdf", tag)
        o = GB.GOOGLE_OUTAGE
        check("T co doan offline du phong", bool(off), off)
        check("T hen 'offline_job'", a._auto_resume_action == "offline_job", a._auto_resume_action)
        w.google_down = False
        with o._lock:  # dua ve DUNG trang thai x3 FIXN / x4 FIXO: het kien nhan + dang nghi
            if o._outage_began is None:
                o._outage_began = o._clock() - 10.0
                o._failure = GB.GoogleOutageError("Google không kết nối được (unreachable, ConnectionError)")
            o._resume_at = o._clock() + 8.0
        n0 = len(sent_of(w))
        _aid = a._auto_resume_after_id
        if _aid is not None:
            a.after_cancel(_aid)
        _jobs0 = JOB_STARTS[0]
        a._auto_resume_tick()
        # A5(7): tick trong khoang nghi cua GOOGLE_OUTAGE -> KHONG chay dot vo ich (moi doan
        # bi tu choi), hen lai DUNG luc het khoang nghi.
        check("T A5(7) tick 1 trong khoang nghi: KHONG chay dot vo ich", JOB_STARTS[0] == _jobs0,
              JOB_STARTS[0] - _jobs0)
        _due = getattr(a, "_auto_resume_due", None)
        check("T A5(7) hen lai sau khi het khoang nghi (<= 8 s + 2 s)",
              a._auto_resume_after_id is not None and _due is not None and 0 < _due - time.time() <= 10.5,
              (_due - time.time()) if _due else None)
        settle(a, 120)
        check("T tick 1 (trong khoang nghi): 0 doan toi Google (tai hien FIXN)",
              not leak(w, off, n0), leak(w, off, n0))
        _p, outs = paras_out(a, src)
        check("T tick 1: ban offline GIU NGUYEN (khong mat, khong thanh ban goc)",
              len(outs) == len(tags) and all(x.startswith(("GG: ", "OFF: ")) for x in outs), [x[:8] for x in outs])
        check("T tick 1: TU HEN LAI 'offline_job'", a._auto_resume_action == "offline_job", a._auto_resume_action)
        pump(a, lambda: False, 9.0)  # het khoang nghi (<= LONGEST_PAUSE)
        # A5(7): app TU tick lai dung luc het khoang nghi (hen o tick 1) -> nang cap trong
        # luc pump. Chi goi tay khi hen do chua chay (code cu: hen 60 s).
        if a._auto_resume_action == "offline_job":
            _aid = a._auto_resume_after_id
            if _aid is not None:
                a.after_cancel(_aid)
            a._auto_resume_tick()
        settle(a, 240)
        pump(a, lambda: False, 6.0)
        # n0 (truoc tick 1): tick 1 gui 0 doan (kiem o tren) -> moi doan Google nhan la cua tick 2
        after_checks(a, w, tag, "pdf", work, src, tags, gg, off, n0, "T tick 2")
        a._cancel_auto_resume()
        a.destroy()
    finally:
        for p_ in reversed(ps):
            p_.stop()
        GB.GOOGLE_OUTAGE.reset()

def scen_Q():
    """A5(2): luong nang cap KHO (translator._upgrade_thread) dang chay -> tick 'offline_job'
    KHONG duoc chay dot song song (truoc day chi kiem job_thread -> 2 luong cung ghi file ->
    bao nham 'khong tu nang cap vi file da sua')."""
    print("\n===== Q: tick trong luc luong nang cap kho dang chay -> doi, khong chay song song")
    tag = "Nq"
    a, w, work, src, tags, gg, off = setup("pdf", tag)
    check("Q co doan offline du phong", bool(off), off)
    w.google_down = False
    n0 = len(sent_of(w))
    stop = threading.Event()
    dummy = threading.Thread(target=stop.wait, args=(60,), daemon=True, name="sachdich-offline-upgrade")
    dummy.start()
    a.translator._upgrade_thread = dummy
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    _jobs0 = JOB_STARTS[0]
    a._auto_resume_tick()
    pump(a, lambda: False, 1.0)
    check("Q A5(2) luong kho dang chay -> tick KHONG chay dot song song", JOB_STARTS[0] == _jobs0,
          JOB_STARTS[0] - _jobs0)
    check("Q A5(2) tick tu hen lai, giu viec 'offline_job'",
          a._auto_resume_after_id is not None and a._auto_resume_action == "offline_job",
          (a._auto_resume_after_id, a._auto_resume_action))
    stop.set()
    dummy.join(5)
    _aid = a._auto_resume_after_id
    if _aid is not None:
        a.after_cancel(_aid)
    a._auto_resume_tick()
    settle(a, 240)
    pump(a, lambda: False, 6.0)
    after_checks(a, w, tag, "pdf", work, src, tags, gg, off, n0, "Q")
    a._cancel_auto_resume()
    a.destroy()


def scen_U():
    """A5(5): nang cap doan offline ma Google tra lai NGUYEN VAN ban goc -> KHONG nhan
    im lang (doan van la ban offline, van cho nang cap), khong luu TM ban 'dich' do."""
    print("\n===== U: Google tra lai nguyen van ban goc khi nang cap -> giu ban offline")
    reset_store()
    w = WW["w"] = World()
    d = tempfile.mkdtemp(prefix="n3u ", dir=os.environ.get("TMPDIR"))
    tr = T.Translator({"translate_provider": "google", "online_only": False, "offline_only": False,
                       "medical_glossary": False, "translate_delay": 0},
                      tm=T.TranslationMemory(os.path.join(d, "tm.db")))
    para = "The patient should take the tablets twice a day with water."
    tr.tm.put(para, "OFF: ban offline", "en", "vi", "general", None, False, "argos")
    w.identity = True
    out = tr._translate_paragraph_core(para, "en", "vi")
    check("U A5(5) ban 'dich' = ban goc -> giu ban offline", out == "OFF: ban offline", out[:40])
    check("U A5(5) doan van danh dau offline (con cho nang cap)", tr.last_was_offline is True, tr.last_was_offline)
    check("U A5(5) khong luu TM ban 'dich' giong ban goc",
          tr.tm.get(para, "en", "vi", "general", None, False, tr._primary_provider()) in (None, ""))
    w.identity = False
    out2 = tr._translate_paragraph_core(para, "en", "vi")
    check("U Google dich that -> nang cap binh thuong", out2.startswith("GG: ") and not tr.last_was_offline, out2[:30])
    short = "Paracetamol"
    tr.tm.put(short, "OFF: Paracetamol!", "en", "vi", "general", None, False, "argos")
    w.identity = True
    out3 = tr._translate_paragraph_core(short, "en", "vi")
    check("U ten thuoc/1-2 tu giong ban goc la HOP LE (khong bi tu choi)", out3 == short, out3)
    w.identity = False


FMT = {"pdf": None, "bi": False}


def _cache_left():
    return sorted(glob.glob(os.path.join(config.BASE_DIR, "cache", "word_only", "*", "*")))


def _gg_all(f, tags):
    ps = file_paras(f)
    return bool(ps) and not [x for x in ps if "OFF:" in x] and all(any(("GG: " + t) in x for x in ps) for t in tags)


def _scen_word(label, fmt, bi, want):
    print(f"\n===== {label}: '{fmt}' (song ngu={bi}) -> Google loi giua chung -> Google ve -> nang cap MOI file")
    FMT.update(pdf=fmt, bi=bi)
    tag = "N" + label.lower()
    try:
        a, w, work, src, tags, gg, off = setup("pdf", tag)
    finally:
        FMT.update(pdf=None, bi=False)
    names = sorted(os.path.basename(f) for f in os.listdir(work) if f != os.path.basename(src))
    check(f"{label} giao dung {want}", names == want, names)
    check(f"{label} co doan offline du phong", bool(off), off)
    docs = [os.path.join(work, n) for n in names if n.endswith(".docx")]
    check(f"{label} Word truoc nang cap co doan OFF", docs and any("OFF:" in x for x in file_paras(docs[0])))
    try:
        with open(PendingUpgrades().path, encoding="utf-8") as fh:
            jobs = list(json.load(fh).values())
    except Exception:  # noqa: BLE001
        jobs = []
    check(f"{label} viec nang cap co gan {len(docs)} Word", len(jobs) == 1 and len(jobs[0].get("extra_words") or []) == len(docs),
          [(os.path.basename(j.get("dst", "")), j.get("extra_words")) for j in jobs])
    w.google_down = False
    a._cancel_auto_resume()
    n0 = len(sent_of(w))
    force_upgrades(a)
    got = sorted({t for t in tags for s_ in sent_of(w)[n0:] if t in s_})
    check(f"{label}: Google chi nhan doan offline", got == sorted(off), (got, off))
    for d in docs:
        check(f"{label}: {os.path.basename(d)} sau nang cap = ban Google (0 OFF)", _gg_all(d, tags),
              [x[:16] for x in file_paras(d)][:12])
    pdfs = [os.path.join(work, n) for n in names if n.endswith(".pdf")]
    for p_ in pdfs:
        if "-dual" not in p_:
            check(f"{label}: {os.path.basename(p_)} sau nang cap = ban Google", _gg_all(p_, tags))
    names2 = sorted(os.path.basename(f) for f in os.listdir(work) if f != os.path.basename(src))
    check(f"{label}: khong them/mat file nao (khong rac .nang-cap-online)", names2 == want, names2)
    check(f"{label}: het viec nang cap", not store_dump(), store_dump())
    check(f"{label}: PDF nguon o cache da don", _cache_left() == [], _cache_left())
    a._cancel_auto_resume()
    a.destroy()


def scen_X():
    _scen_word("X", "word", False, ["sach_Nx-vi.docx"])


def scen_Y():
    _scen_word("Y", "pdf_word", True, ["sach_Ny-vi-dual.pdf", "sach_Ny-vi.docx", "sach_Ny-vi.pdf", "sach_Ny-vi.song-ngu.docx"])


check("mac dinh that: che do mac dinh = (1) Chi online",
      config.DEFAULT_TRANSLATE_MODE == "online_only"
      and config.translate_mode_of(config.load_settings()) == "online_only",
      config.translate_mode_of(config.load_settings()))
SC = sys.argv[1:] or ["X", "Y"]
_MAP = {"P": scen_P, "O": scen_O, "I": scen_I, "S": scen_S, "R": scen_R, "W": scen_W, "T": scen_T,
        "Q": scen_Q, "U": scen_U, "X": scen_X, "Y": scen_Y}
for _s in SC:
    try:
        _MAP[_s]()
    except Exception as _e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        check(f"{_s} kich ban chay het (khong loi harness)", False, repr(_e))
check("khong co exception Tk callback", not TR_EXC, TR_EXC)
check("tripwire: 0 ket noi mang that", not NET_CALLS, NET_CALLS)
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
