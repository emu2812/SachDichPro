"""FIXM (user 2026-11-28 13:48 "Giữ chế độ Chỉ offline, bỏ phần bảo vệ riêng tư"):
che do (3) "Chỉ dịch offline" DON GIAN - GUI THAT (Tk duoi xvfb), engine Google /
offline GIA (dem request), tripwire socket (0 ket noi mang that), cai dat MAC DINH
THAT (che do mac dinh = (1), google_batch mac dinh, tu ghi PDF bo cuc BAT).

  A  Dang o (3): ca dot DOCX + XLSX + PNG + PDF chu (co muc luc, song ngu) + PDF
     scan + PPTX, xuat bo cuc tay + muc luc, Tra nghia, Ap dung, nang cap N3, tu
     dich tiep -> 0 request Google, 0 ket noi mang.
  B  (3) -> (1) khi TAM DUNG (the tam dung, radio) va khi DANG CHAY (nut nhanh):
     khoi DA dich offline o (3) giu nguyen tung byte; khoi CHUA dich -> Google.
  BF (3) thieu bo offline -> khoi THAT BAI; doi (1) -> tu dich tiep: khoi that bai
     dich online.
  C  N3: file dich offline DU PHONG o (2) (Google loi) duoc nang cap len Google; file
     / trang / anh / Office dich o (3) KHONG tu nang cap.
  D  Dich lai TAY o (1) (Ap dung sua chu / bam Dich file lai) khoi dich o (3) ->
     online, KHONG hoi (khong co hop xac nhan nao).
  E  Tat app giua dot (3)->(1) -> mo lai -> Tiep tuc / tu dich tiep: dung nhu B / C.
  F  M4: dang cho CAPTCHA (1) -> doi (3) -> huy cho <= 2 s, 0 doan toi Google sau do.
  U  FIXN (G3l M-1/m-3): dang o (3) mo app -> KHONG kiem tra ban moi (0 goi api.github.com,
     gia lap exe Windows can_self_update=True); (1) van kiem; user bam "Thu lai" (manual) o (3)
     van kiem. Chuoi paused_state_corrupt vi/en/fr khong hua "khong gui gi len Google".
  X  FIXN (G3l M-2): (3) -> tam dung -> (2) khi Google LOI -> trang 3 dich offline du phong ->
     Google ve. File co trang (3) -> PendingUpgrades ghi ca file (3), khong tu nang cap ->
     app KHONG hua "se tu dich lai bang Google" (bao cao + canh bao trang + hen gio), noi ro
     "bam Dich lai"; trang 1-2 (dich o (3)) khong bao gio len Google.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_mode3_simple.py [kich ban...]
       -> "PASSED n/m".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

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
        if down:
            raise ConnectionError("Không kết nối được mạng (giả lập)")
        with self.lock:
            self.google_ok.append(text)
        # MINORFIX-C F2 (2026-11-30): Google gia dich TUNG DOAN cua request, nhu Google
        # that. Tu FIXT addendum A (translator.translate_text -> prefetch_google), cac
        # doan con lai cua 1 trang di CHUNG 1 request, noi bang GoogleBatcher.
        # BATCH_SEPARATOR ("\n\n"); ban cu tra "GG: " + ca request nen chi doan DAU
        # mang tien to -> B/BF/D/E do gia (do: request trang 3 = 'golf\n\nhotel\n\n
        # india', ban dich 3 doan deu co, deu online). Khong noi long: van kiem tung
        # doan chua dich -> Google, va them kiem 0 request Google truoc khi doi khoi (3).
        return _GB_SEP.join("GG: " + seg for seg in text.split(_GB_SEP))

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


from app import google_batch as _GBM  # noqa: E402

_GB_SEP = _GBM.GoogleBatcher.BATCH_SEPARATOR
WW = {"w": World()}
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

WORK = tempfile.mkdtemp(prefix="mode3 ")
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


# ====================================================================== A
def scen_A():
    print("\n===== A: dang o (3) - ca dot nhieu loai file + duong phu -> 0 mang")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm A ")
    w = WW["w"] = World()
    a = mk_app_default("offline_only")
    a.settings["bilingual"] = True  # song ngu (xuat bo cuc kem ban song ngu)
    a.translator.settings = a.settings
    check("A mac dinh that: google_batch mac dinh + tu ghi PDF bo cuc BAT",
          a.settings.get("google_batch", True) is not False and a.layout_var.get())
    f_doc = os.path.join(work, "a_doc.docx")
    make_docx(f_doc, "ADoc")
    f_xls = os.path.join(work, "b_sheet.xlsx")
    make_xlsx(f_xls, "AXls")
    f_img = os.path.join(work, "c_img.png")
    Image.new("RGB", (50, 50), "white").save(f_img)
    IMG_TEXT["text"] = "AImg alpha the weather is pleasant.\n\nAImg bravo the weather is pleasant."
    f_scan = make_scan_pdf(work, "a_scan")
    f_ppt = os.path.join(work, "d_slides.pptx")
    make_pptx(f_ppt, "APpt")
    f_pdf = make_pdf2(work, "APdf")
    d = fitz.open(f_pdf)
    d.set_toc([[1, "APdf Tocone chapter about gardens", 1], [1, "APdf Toctwo chapter about rivers", 2]])
    d.saveIncr()
    d.close()
    a.add_paths([f_doc, f_xls, f_img, f_scan, f_ppt, f_pdf])
    a._start_job()
    settle(a)
    tags = (tags_of("ADoc", 3) + tags_of("AXls", 3) + ["AImg alpha", "AImg bravo", "M3Scan"]
            + tags_of("APpt", 3) + tags_of("APdf", 9) + ["APdf Tocone", "APdf Toctwo"])
    check("A het dot (3): 0 request Google", not sent_of(w), sent_of(w)[:3])
    _p, outs = paras_out(a, f_pdf)
    check("A PDF chu: 9/9 doan ban offline", len(outs) == 9 and all(o.startswith("OFF: ") for o in outs),
          [o[:20] for o in outs])
    for fn in ("a_doc.docx", "b_sheet.xlsx", "c_img.png", "d_slides.pptx"):
        fl = [p for p in a.pages if p.get("file") == fn]
        check(f"A {fn}: co trang + co offline_only_mode (khoi (3) khong tu nang cap)",
              fl and all(p.get("offline_only_mode") for p in fl), [(p.get("offline"), p.get("offline_only_mode")) for p in fl])
    _auto = [f for f in os.listdir(work) if f.lower().endswith(".pdf") and f not in ("sach_APdf.pdf", "c2_a_scan.pdf")]
    check("A tu ghi PDF giu bo cuc (+ song ngu) da tao file", bool(_auto), os.listdir(work))
    out = _layout_export(a, f_pdf, "Atay")
    check("A xuat bo cuc TAY + muc luc o (3): co file", os.path.exists(out))
    try:
        toc = fitz.open(out).get_toc()
    except Exception as e:  # noqa: BLE001
        toc = repr(e)
    check("A muc luc PDF xuat: dich offline (OFF:)", isinstance(toc, list) and toc and all("OFF" in t[1] for t in toc), toc)
    # Tra nghia + Ap dung o (3)
    a.lookup_entry.delete(0, "end")
    a.lookup_entry.insert(0, "garden")
    a._lookup_word()
    check("A Tra nghia o (3): ban offline", "OFF" in a.lookup_result.cget("text"), a.lookup_result.cget("text"))
    idx = [i for i, p in enumerate(a.pages) if p.get("source") == f_pdf and p.get("page_in_file") == 0][0]
    _ed = a.pages[idx]["orig"].split("\n\n")
    _ed[0] = _ed[0].replace("alpha", "alphaEDA")
    check("A Ap dung o (3): chay xong", apply_edit(a, idx, "\n\n".join(_ed)))
    check("A Ap dung o (3): khoi sua dich offline", "OFF: APdf alphaEDA" in (a.pages[idx].get("trans") or ""))
    st = store_dump()
    check("A so N3: moi viec ghi o (3) deu la offline_only (khong tu nang cap)",
          all(m == "offline_only" for (m, _n) in st.values()), st)
    force_upgrades(a)
    auto_resume_job(a)
    check("A + nang cap N3 / anh + tu dich tiep (van o (3)): 0 request Google", not sent_of(w), sent_of(w)[:3])
    a = reopen(a)
    force_upgrades(a)
    check("A + mo lai ung dung (3) + nang cap: 0 request Google", not sent_of(w), sent_of(w)[:3])
    check("A khong hop thoai hoi gui Google nao", not [d for d in DIALOGS if "Google" in d[1]], DIALOGS[-3:])
    check("A tripwire: 0 ket noi mang", not NET_CALLS, NET_CALLS)
    del tags
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== B
def _run_switch(tag, how, w, work):
    """PDF chu 3 trang bat dau o (3), giu o doan delta (trang 2), doi (1) theo `how`."""
    path = make_pdf2(work, tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app_default("offline_only")
    a.add_paths([path])
    a._start_job()
    check(f"B[{how}] toi doan delta (dang dich o (3))", pump(a, w.hit.is_set, 120))
    p1 = page_trans(a, path).get(0)
    # MINORFIX-C F2: luat cot loi (user 2026-11-28 13:48): DANG o (3) -> 0 request mang.
    # Moi request Google phai den SAU luc user doi khoi (3) (moc t_sw ghi o duoi).
    t_sw = time.time()
    with w.lock:
        n_before = len(w.google_try)
    check(f"B[{how}] dang o (3): 0 request Google truoc khi doi che do", n_before == 0, n_before)
    w.t_switch = t_sw
    if how == "pause":
        a.btn_pause.invoke()
        w.release.set()
        pump(a, lambda: False, 1.5)
        a._pause_radios["online_only"].invoke()
        pump(a, lambda: False, 0.3)
        a.btn_pause_card_resume.invoke()
    else:  # dang chay: nut nhanh "Chế độ" -> (1)
        a._set_translate_mode("online_only", origin="main")
        w.release.set()
    check(f"B[{how}] da doi sang (1)", config.translate_mode_of(a.settings) == "online_only")
    return a, path, p1


def batched_seen(w, tag):
    """MINORFIX-C F2: request Google chua NHIEU doan cua trang 3 (lo ca trang) -> chung
    minh duong gop lo (addendum A) duoc chay that, khong phai fake tra loi tung doan."""
    return any(_GB_SEP in t and f"{tag} golf" in t and f"{tag} india" in t for t in sent_of(w))


def scen_B(how):
    print(f"\n===== B[{how}]: (3) -> (1)")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm B ")
    w = WW["w"] = World()
    tag = "Bp" if how == "pause" else "Br"
    a, path, p1 = _run_switch(tag, how, w, work)
    settle(a)
    pt = page_trans(a, path)
    check(f"B[{how}] trang 1 (xong o (3)) giu NGUYEN tung byte", p1 and pt.get(0) == p1, (p1, pt.get(0)))
    check(f"B[{how}] trang 1: 0 doan toi Google", not leak(w, tags_of(tag, 3)), leak(w, tags_of(tag, 3)))
    check(f"B[{how}] doan delta (dang dich o (3)) ban offline", f"OFF: {tag} delta" in (pt.get(1) or ""), pt.get(1))
    check(f"B[{how}] trang 3 (chua dich) -> Google", all(f"GG: {tag} {n}" in (pt.get(2) or "") for n in NAMES[6:]),
          pt.get(2))
    check(f"B[{how}] Google nhan dung doan chua dich (golf..india)", leak(w, tags_of(tag, 9)[6:]) == sorted(tags_of(tag, 9)[6:]))
    check(f"B[{how}] trang 3 di 1 request gop lo (\\n\\n) - duong that addendum A", batched_seen(w, tag),
          [t[:60] for t in sent_of(w)])
    with w.lock:
        early = [t[:40] for (ts, t) in w.google_try if ts < w.t_switch]
    check(f"B[{how}] moi request Google deu SAU luc doi khoi (3)", not early, early)
    pg = {p.get("page_in_file"): p for p in a.pages if p.get("source") == path}
    check(f"B[{how}] co trang: trang 1 offline_only_mode, trang 3 khong",
          pg[0].get("offline_only_mode") and not pg[2].get("offline_only_mode"),
          [(k, v.get("offline_only_mode")) for k, v in pg.items()])
    st = store_dump()
    check(f"B[{how}] so N3: file co khoi (3) ghi offline_only (khong tu nang cap)",
          all(m == "offline_only" for (m, _n) in st.values()), st)
    n0 = len(sent_of(w))
    force_upgrades(a)
    auto_resume_job(a)
    check(f"B[{how}] + nang cap N3 / tu dich tiep: trang 1 van 0 Google, giu nguyen",
          not leak(w, tags_of(tag, 3)) and page_trans(a, path).get(0) == p1, sent_of(w)[n0:][:3])
    check(f"B[{how}] khong hop thoai hoi gui Google", not [d for d in DIALOGS if "Google" in d[1]], DIALOGS[-3:])
    a._cancel_auto_resume()
    a.destroy()
    return work


def scen_BF():
    print("\n===== BF: (3) thieu bo offline -> khoi THAT BAI; doi (1) -> tu dich tiep online")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm BF ")
    w = WW["w"] = World()
    w.argos_missing = True
    tag = "Bf"
    a, path, _p1 = _run_switch(tag, "pause", w, work)
    settle(a)
    pt = page_trans(a, path)
    check("BF trang 3 (chua dich) -> Google", all(f"GG: {tag} {n}" in (pt.get(2) or "") for n in NAMES[6:]), pt.get(2))
    failed0 = [p.get("page_in_file") for p in a.pages if p.get("source") == path and p.get("translate_error")]
    print("   trang that bai sau dot:", failed0)
    auto_resume_job(a)
    pt = page_trans(a, path)
    failed1 = [p.get("page_in_file") for p in a.pages if p.get("source") == path and p.get("translate_error")]
    check("BF tu dich tiep o (1): khong con trang that bai", not failed1, failed1)
    check("BF trang 1 (that bai o (3)) -> dich online", all(f"GG: {tag} {n}" in (pt.get(0) or "") for n in NAMES[:3]),
          pt.get(0))
    check("BF khong hop thoai hoi gui Google", not [d for d in DIALOGS if "Google" in d[1]], DIALOGS[-3:])
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== C
def scen_C():
    print("\n===== C: N3 chi nang cap khoi du phong cua (2), khong nang cap khoi (3)")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm C ")
    w = WW["w"] = World()
    # file Y3 + docx + anh dich o (3)
    f_y = make_pdf2(work, "Cy")
    f_doc = os.path.join(work, "cy_doc.docx")
    make_docx(f_doc, "CyDoc")
    a = mk_app_default("offline_only")
    a.add_paths([f_y, f_doc])
    a._start_job()
    settle(a)
    # file X2 dich o (2), Google loi -> offline du phong
    w.google_down = True
    f_x = make_pdf2(work, "Cx")
    f_xd = os.path.join(work, "cx_doc.docx")
    make_docx(f_xd, "CxDoc")
    config.apply_translate_mode(a.settings, "online_ask_offline")
    a.settings["offline_fallback_policy"] = "offline"
    config.save_settings(a.settings)
    a.files = []
    a.file_statuses.clear()
    a.add_paths([f_x, f_xd])
    a._start_job()
    settle(a)
    _p, outs = paras_out(a, f_x)
    check("C X(2) Google loi -> ban offline du phong", outs and all(o.startswith("OFF: ") for o in outs),
          [o[:12] for o in outs])
    st = store_dump()
    print("   so N3:", st)
    check("C so N3: viec cua X(2) ghi che do online_ask_offline",
          any(k.startswith("sach_Cx") and m == "online_ask_offline" for k, (m, _n) in st.items()), st)
    check("C so N3: viec cua Y(3) ghi offline_only",
          all(m == "offline_only" for k, (m, _n) in st.items() if "Cy" in k), st)
    w.google_down = False
    config.apply_translate_mode(a.settings, "online_only")
    config.save_settings(a.settings)
    force_upgrades(a)
    check("C Google ve: X(2) PDF duoc nang cap len Google", n_google(w, tags_of("Cx", 9)) == 9, leak(w, tags_of("Cx", 9)))
    check("C Google ve: X(2) DOCX duoc nang cap len Google", n_google(w, tags_of("CxDoc", 3)) == 3,
          leak(w, tags_of("CxDoc", 3)))
    check("C Y(3) PDF + DOCX: KHONG tu nang cap (0 Google)",
          not leak(w, tags_of("Cy", 9) + tags_of("CyDoc", 3)), leak(w, tags_of("Cy", 9) + tags_of("CyDoc", 3)))
    a = reopen(a)
    force_upgrades(a)
    check("C mo lai app + nang cap: Y(3) van 0 Google", not leak(w, tags_of("Cy", 9) + tags_of("CyDoc", 3)))
    a._cancel_auto_resume()
    a.destroy()
    # anh: dot (3) -> doi (1) -> nang cap anh: 0 Google
    reset_store()
    w = WW["w"] = World()
    f_img = os.path.join(work, "ci_img.png")
    Image.new("RGB", (50, 50), "white").save(f_img)
    IMG_TEXT["text"] = "CImg alpha the weather is pleasant.\n\nCImg bravo the weather is pleasant."
    a = mk_app_default("offline_only")
    a.add_paths([f_img])
    a._start_job()
    settle(a)
    config.apply_translate_mode(a.settings, "online_only")
    force_upgrades(a)
    check("C anh dich o (3) -> doi (1) + nang cap anh: 0 Google", not leak(w, ["CImg alpha", "CImg bravo"]),
          sent_of(w)[:3])
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== D
def scen_D():
    print("\n===== D: Dich lai TAY o (1) khoi dich o (3) -> online, khong hoi")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm D ")
    w = WW["w"] = World()
    path = make_pdf2(work, "Dd")
    a = mk_app_default("offline_only")
    a.add_paths([path])
    a._start_job()
    settle(a)
    check("D dot (3): 0 Google", not sent_of(w))
    config.apply_translate_mode(a.settings, "online_only")
    a._refresh_mode_badge()
    nd = len(DIALOGS)
    idx = [i for i, p in enumerate(a.pages) if p.get("source") == path and p.get("page_in_file") == 0][0]
    old = (a.pages[idx].get("trans") or "").split("\n\n")
    _ed = a.pages[idx]["orig"].split("\n\n")
    _ed[0] = _ed[0].replace("alpha", "alphaEDD")
    check("D Ap dung o (1): chay xong", apply_edit(a, idx, "\n\n".join(_ed)))
    new = (a.pages[idx].get("trans") or "").split("\n\n")
    check("D Ap dung: khoi sua -> Google", new and new[0].startswith("GG: ") and "alphaEDD" in new[0], new[:1])
    check("D Ap dung: khoi KHONG sua giu nguyen ban offline (tung byte)", new[1:] == old[1:], (new[1:], old[1:]))
    check("D Ap dung: Google chi nhan khoi da sua", leak(w, ["alphaEDD", "Dd bravo", "Dd charlie"]) == ["alphaEDD"],
          leak(w, ["alphaEDD", "Dd bravo", "Dd charlie"]))
    check("D Ap dung: trang van con 2 khoi offline (3) + offline_only_mode",
          a.pages[idx].get("offline") == 2 and a.pages[idx].get("offline_only_mode"), a.pages[idx].get("offline"))
    # bam Dich lai ca file o (1)
    a.file_statuses.clear()
    a._start_job()
    settle(a)
    _p, outs = paras_out(a, path)
    check("D bam Dich lai file o (1): moi doan -> Google", len(outs) == 9 and all(o.startswith("GG: ") for o in outs),
          [o[:12] for o in outs])
    check("D khong co hop thoai hoi (xac nhan gui Google)", not [d for d in DIALOGS[nd:] if "Google" in d[1]],
          DIALOGS[nd:])
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== E
def scen_E():
    print("\n===== E: (3) tam dung -> (1) -> TAT app -> mo lai -> Tiep tuc / tu dich tiep")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm E ")
    w = WW["w"] = World()
    tag = "Ee"
    f_ppt = os.path.join(work, "a_slides.pptx")
    make_pptx(f_ppt, "EPpt")
    path = make_pdf2(work, tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app_default("offline_only")
    a.add_paths([f_ppt, path])
    a._start_job()
    check("E toi doan delta", pump(a, w.hit.is_set, 120))
    p1 = page_trans(a, path).get(0)
    a.btn_pause.invoke()
    w.release.set()
    pump(a, lambda: False, 1.5)
    a._pause_radios["online_only"].invoke()
    pump(a, lambda: False, 0.3)
    thr = a.job_thread
    a.job_stop.set()
    a._user_pause.clear()
    thr.join(15)
    a.destroy()
    a = G.App()
    a.layout_var.set(True)
    a.update()
    a._ms_missing_for_job = lambda: []
    a.settings.update({"translate_delay": 0, "medical_glossary": False})
    a.translator.settings = a.settings
    pump(a, lambda: False, 2.0)
    _rs = getattr(a, "_resume_state", None) or {}
    print("   paused_job pages:", [(os.path.basename(str(p.get("source"))), p.get("page_in_file"),
                                    G.page_status_key(p), p.get("offline"), p.get("offline_only_mode"))
                                   for p in _rs.get("pages") or []])
    check("E mo lai: che do (1), the tam dung hien", config.translate_mode_of(a.settings) == "online_only"
          and pause_card_state(a, "online_only")[0], pause_card_state(a, "online_only"))
    a.btn_pause_card_resume.invoke()
    settle(a)
    pt = page_trans(a, path)
    check("E Tiep tuc: trang 1 (xong o (3)) giu nguyen tung byte", p1 and pt.get(0) == p1, (p1, pt.get(0)))
    check("E Tiep tuc: PPTX (xong o (3)) 0 Google", not leak(w, tags_of("EPpt", 3)), leak(w, tags_of("EPpt", 3)))
    check("E Tiep tuc: trang 3 (chua dich) -> Google", all(f"GG: {tag} {n}" in (pt.get(2) or "") for n in NAMES[6:]),
          pt.get(2))
    force_upgrades(a)
    auto_resume_job(a)
    check("E + nang cap + tu dich tiep: trang 1 + PPTX van 0 Google",
          not leak(w, tags_of(tag, 3) + tags_of("EPpt", 3)), leak(w, tags_of(tag, 3) + tags_of("EPpt", 3)))
    a = reopen(a)
    force_upgrades(a)
    check("E mo lai lan 2 + nang cap: trang 1 + PPTX van 0 Google",
          not leak(w, tags_of(tag, 3) + tags_of("EPpt", 3)))
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== F (M4)
from app.error_codes import VerificationDeferredError as _VDE  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError as _GBTE  # noqa: E402


class _CapWorker:
    HOLD_S = 40.0

    def __init__(self, on_verification_needed=None):
        self.cb = on_verification_needed
        self.ev = threading.Event()
        self.cancels = 0
        self.texts = []

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        self.texts.append((time.time(), text))
        self.ev.clear()
        if self.cb:
            self.cb("https://www.google.com/sorry/index?continue=gia")
        if self.ev.wait(self.HOLD_S):
            raise _VDE("huy (cancel)")
        raise _GBTE("het gio cho xac minh (gia lap)")

    def cancel(self):
        self.cancels += 1
        self.ev.set()

    def close(self):
        pass


def scen_F():
    print("\n===== F (M4): cho CAPTCHA (1) -> doi (3) -> huy cho <= 2 s")
    reset_store()
    work = tempfile.mkdtemp(prefix="fixm F ")
    w = WW["w"] = World()
    path = make_pdf2(work, "Fm")
    a = mk_app("online_only")
    holder = {}

    def _factory(on_verification_needed=None):
        holder["w"] = _CapWorker(on_verification_needed)
        return holder["w"]

    a.translator.browser_client_factory = _factory
    with patch.object(T.Translator, "_use_browser", lambda self: True):
        a.add_paths([path])
        a._start_job()
        ok = pump(a, lambda: bool(holder.get("w") and holder["w"].texts), 60)
        pump(a, lambda: False, 1.0)
        check("F CAPTCHA hien, dot dang cho", ok)
        t_sw = time.time()
        a._set_translate_mode("offline_only", origin="main")
        wk = holder.get("w")
        pump(a, lambda: wk is not None and wk.cancels > 0, 10)
        dt = time.time() - t_sw
        check("F doi (3) -> huy cho CAPTCHA <= 2 s", wk is not None and wk.cancels > 0 and dt <= 2.0, f"{dt:.1f} s")
        done = pump(a, lambda: job_done(a), 90)
        check("F dot xong", done)
        late = ([t for tt, t in wk.texts if tt > t_sw + 0.2] if wk else []) + \
            [t for tt, t in w.google_try if tt > t_sw + 0.2]
        check("F 0 doan toi Google sau khi doi (3)", not late, str([t[:30] for t in late]))
        _p, outs = paras_out(a, path)
        check("F 9/9 doan ban offline", len(outs) == 9 and all(o.startswith("OFF: ") for o in outs),
              [o[:12] for o in outs])
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== K6 (giu tu test_fixkp_gui: F9/F10/F11)
def _card_on(a):
    try:
        return bool(a._packwait_card.winfo_manager())
    except Exception:  # noqa: BLE001
        return False


def _run3m(tg, work, missing=False):
    WW["w"].argos_missing = missing
    path = make_pdf2(work, tg)
    a = mk_app_default("offline_only")
    a.add_paths([path])
    a._start_job()
    settle(a)
    return a, path


def scen_K6():
    """paused_job.json hong (F9/F10/F11): mo app khong crash, Tiep tuc khong raise, khong nhan
    rac '(, trang' / '12->', bo offline da co -> khong hien the cho bo."""
    from app import model_store as _MS

    print("\n===== K6: paused_job.json hong (F9/F10/F11)")
    _hr0 = _MS._hop_ready
    _MS._hop_ready = lambda _a, _b: not WW["w"].argos_missing
    try:
        reset_store()
        work = tempfile.mkdtemp(prefix="fixm k6 ")
        WW["w"] = World()
        tg = "Kw"
        a, path = _run3m(tg, work, missing=True)
        sp = a._resume_state_path()
        st0 = json.load(open(sp, encoding="utf-8"))
        a._cancel_auto_resume()
        a._on_close()
        pg = st0.get("pages") or []
        variants = {
            "list": [1, 2],
            "rac": "{khong phai json",
            "done chu": dict(st0, done="x"),
            "pages chuoi": dict(st0, pages="abc"),
            "pages co phan tu la": dict(st0, pages=[1, None, "x"] + pg),
            "files chuoi": dict(st0, files=path),
            "lang rac": dict(st0, pages=[dict(p, lang=12) for p in pg]),
        }
        for nm0, st in variants.items():
            nm = f"K6[{nm0}]"
            with open(sp, "w", encoding="utf-8") as fh:
                fh.write(st) if isinstance(st, str) else json.dump(st, fh)
            ok = True
            try:
                b = G.App()
                b.update()
                pump(b, lambda: False, 1.5)
            except Exception as e:  # noqa: BLE001
                ok = False
                print("   App() loi:", repr(e))
            check(f"{nm} mo app khong crash", ok)
            if not ok:
                continue
            stat = b.status_var.get()
            check(f"{nm} trang thai khong co nhan rac '(, ' / '12→'", "(, " not in stat and "12→" not in stat, stat)
            b._set_translate_mode("online_only")
            pump(b, lambda: False, 0.3)
            raised = None
            try:
                if str(b.btn_resume.cget("state")) == "normal":
                    b._resume_job()
                else:
                    b._start_job()
            except Exception as e:  # noqa: BLE001
                raised = repr(e)
            settle(b)
            check(f"{nm} Tiep tuc / Dich khong raise (F9)", raised is None, raised)
            if nm0 in ("pages chuoi", "pages co phan tu la", "files chuoi", "lang rac", "done chu"):
                check(f"{nm} bao 'du lieu tam dung hong'", b.t("paused_state_corrupt") in b.log_text.get("1.0", "end"))
            b._cancel_auto_resume()
            b._on_close()
            try:
                os.remove(sp)
            except OSError:
                pass
        nm = "K6[bo da co san]"
        a, _p2 = _run3m(tg + "k", work, missing=True)
        a._cancel_auto_resume()
        a._on_close()
        WW["w"].argos_missing = False
        b = G.App()
        b.update()
        pump(b, lambda: False, 1.5)
        check(f"{nm} bo da co -> khong hien the 'can tai bo' (F11)", not _card_on(b), b.status_var.get())
        check(f"{nm} nut Tiep tuc dich bat", str(b.btn_resume.cget("state")) == "normal")
        b._cancel_auto_resume()
        b.destroy()
    finally:
        _MS._hop_ready = _hr0


def scen_U():
    """FIXN (G3l M-1 + m-3)."""
    from app import i18n as _I
    from app import update as _UPD

    calls = []
    _ps = [patch.object(_UPD, "can_self_update", lambda *a, **k: True),
           patch.object(_UPD, "staged_version", lambda *a, **k: None),
           patch.object(_UPD, "latest_release", lambda *a, **k: calls.append("latest_release") or None)]
    for _p in _ps:
        _p.start()
    try:
        for mode, want in (("offline_only", False), ("online_only", True), ("online_ask_offline", True)):
            s0 = config.load_settings()
            config.apply_translate_mode(s0, mode)
            config.save_settings(s0)
            del calls[:]
            a = G.App()  # duong THAT: __init__ hen after(3000, _start_update_check)
            a.update()
            pump(a, lambda: False, 4.5)
            check(f"U mo app o {mode}: kiem tra ban moi = {want} (latest_release goi {len(calls)})",
                  bool(calls) == want, calls)
            if mode == "offline_only":
                del calls[:]
                try:
                    a._start_update_check(manual=True)  # user bam "Thu lai" (hop cap nhat that bai)
                except TypeError as e:  # ban truoc FIXN: chua co tham so manual
                    calls.append(f"TypeError {e}")
                pump(a, lambda: False, 1.5)
                check("U (3) + user tu bam kiem tra -> van kiem (manual)", calls == ["latest_release"], calls)
            a._cancel_auto_resume()
            a.destroy()
    finally:
        for _p in _ps:
            _p.stop()
        s0 = config.load_settings()
        config.apply_translate_mode(s0, "online_only")
        config.save_settings(s0)
    for lg in ("vi", "en", "fr"):
        t = _I.get(lg, "paused_state_corrupt")
        check(f"U m-3 paused_state_corrupt[{lg}] khong nhac Google", "Google" not in t and t.strip().endswith("."), t)


def _promises(a):
    lg = a.log_text.get("1.0", "end")
    return [ln for ln in lg.splitlines()
            if "tự dịch lại bằng Google" in ln or "sẽ tự dịch lại online" in ln or "sẽ tự động dịch lại" in ln]


def scen_X():
    """FIXN (G3l M-2): (3) -> tam dung -> (2) Google LOI -> trang 3 offline du phong -> Google ve."""
    reset_store()
    work = tempfile.mkdtemp(prefix="m3 X ", dir=os.environ.get("TMPDIR"))
    w = WW["w"] = World()
    tag = "Xn"
    path = make_pdf2(work, tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app_default("offline_only")
    a.add_paths([path])
    a._start_job()
    check("X toi doan delta", pump(a, w.hit.is_set, 120))
    a.btn_pause.invoke()
    w.google_down = True
    w.release.set()
    pump(a, lambda: False, 1.5)
    a._pause_radios["online_ask_offline"].invoke()
    pump(a, lambda: False, 0.3)
    a.settings["offline_fallback_policy"] = "offline"
    a.btn_pause_card_resume.invoke()
    settle(a, 240)
    pg = {p.get("page_in_file"): p for p in a.pages if p.get("source") == path}
    check("X trang 1-2 co (3), trang 3 offline du phong",
          bool(pg.get(0, {}).get("offline_only_mode")) and bool(pg.get(1, {}).get("offline_only_mode"))
          and pg.get(2, {}).get("offline") and not pg.get(2, {}).get("offline_only_mode"),
          [(k, v.get("offline"), v.get("offline_only_mode")) for k, v in pg.items()])
    st = store_dump()
    check("X so N3: ca file ghi (3) (khong tu nang cap - thiet ke FIXM)",
          any(m == "offline_only" for m, _n in st.values()), st)
    lg = a.log_text.get("1.0", "end")
    check("X khong hua tu dich lai (bao cao / canh bao / hen gio)", not _promises(a), _promises(a))
    check("X bao cao noi ro: bam Dich lai (dong ⚑ trang 3)",
          a.t("report_offline_line_manual", n=1, pages="3") in lg, lg[-600:])
    check("X canh bao trang 3: 'bấm Dịch lại để dịch bằng Google'",
          a.t("warn_offline_block_manual", n=3) in (pg.get(2, {}).get("warnings") or []), pg.get(2, {}).get("warnings"))
    check("X muc 'Cần bạn chú ý' khong hua tu dong", "không tự dịch lại vì tệp có phần dịch" in lg, lg[-600:])
    check("X khong hen 'offline_job' (khong co duong nang cap nao chay duoc)",
          getattr(a, "_auto_resume_action", None) != "offline_job", getattr(a, "_auto_resume_action", None))
    w.google_down = False
    n0 = len(sent_of(w))
    force_upgrades(a)
    a = reopen(a)
    a._ms_missing_for_job = lambda: []
    force_upgrades(a)
    check("X Google ve + nang cap + mo lai: trang 1-2 (3) KHONG len Google",
          not leak(w, tags_of(tag, 6), n0), leak(w, tags_of(tag, 6), n0))
    check("X sau mo lai: khong hua tu dich lai", not _promises(a), _promises(a))
    a._cancel_auto_resume()
    a.destroy()


# ====================================================================== main
check("mac dinh that: che do mac dinh = (1) Chi online",
      config.DEFAULT_TRANSLATE_MODE == "online_only"
      and config.translate_mode_of(config.load_settings()) == "online_only",
      config.translate_mode_of(config.load_settings()))
SC = sys.argv[1:] or ["A", "Bp", "Br", "BF", "C", "D", "E", "F", "K6", "U", "X"]
_MAP = {"A": scen_A, "Bp": lambda: scen_B("pause"), "Br": lambda: scen_B("run"), "BF": scen_BF, "C": scen_C,
        "D": scen_D, "E": scen_E, "F": scen_F, "K6": scen_K6, "U": scen_U, "X": scen_X}
for _s in SC:
    try:
        _MAP[_s]()
    except Exception as _e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        check(f"{_s} kich ban chay het (khong loi harness)", False, repr(_e))
check("tripwire: 0 ket noi mang that", not NET_CALLS, NET_CALLS)
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
