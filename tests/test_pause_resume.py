"""final2 (user 20:56) - e2e Tam dung / Tiep tuc dich tren DUONG DICH THAT.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_pause_resume.py
Khong can mang: Translator THAT (bo nho dich SQLite, bao ve thuat ngu, chuoi
dich vu, cong tam dung) - chi thay lop goi mang (translate_raw) bang ham dem
so lan goi. PDF that 3 trang x 3 doan (PyMuPDF), _run_job / _process_pdf_page
/ _poll_queue that.

Gioi han ghi ro: lop chu PDF so (fitz get_text) tra 1 trang = 1 doan (chi
xuong dong don) -> trang so that duoc gui 1 request/trang. De test dung giua
trang, test doc lop chu theo KHOI (moi khoi = 1 doan, noi bang dong trong) -
giong van ban OCR (co dong trong giua doan).

Kich ban:
 A. pause giua trang 2 (dung luc doan 1 trang 2 dang goi) -> doan dang goi
    xong, 0 lan goi trong 1.5 s tam dung, nut/nhan/dong hang doi dung ->
    Tiep tuc -> xong; moi doan dich DUNG 1 lan, 3/3 trang co ban dich.
 B. pause giua trang 2 -> tat app (huy cua so) -> mo app moi -> thay dot tam
    dung + nut 'Tiep tuc dich' bat -> bam -> xong; moi doan dich dung 1 lan
    (tinh ca 2 lan mo app), khong trang nao bi bo.
 C. Dung trong luc tam dung -> luong thoat ngay, 0 lan goi them.
"""

import collections
import json
import os
import re
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# realfix D7 (realpc): ho so tam MOI cho file test nay - HOME + USERPROFILE +
# APPDATA + LOCALAPPDATA + SACHDICH_DATA_DIR (Windows bo qua HOME -> truoc day
# test ghi vao ho so THAT va ui_lang 'fr' lan giua cac file test), chan mang ra
# ngoai, stdout UTF-8 (cp1252). PHAI truoc moi lenh import app.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)
_base = os.environ.get("TMPDIR") or None  # = thu muc tam cach ly cua _isolate
with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as _f:
    # ONL (user 2026-11-26 14:12): test the N3 ("Dịch offline ngay"/"Chờ Google") -> che do (2)
    # TUONG MINH (mac dinh moi la "Chỉ dịch online", the chi co "Chờ Google").
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_ask_offline"}, _f)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

import fitz  # noqa: E402

from app import gui as _gui  # noqa: E402

PARAS = {}


def make_pdf(path, tag):
    d = fitz.open()
    for pg in range(3):
        p = d.new_page()
        y = 80
        for k in range(3):
            txt = f"{tag} page {pg + 1} paragraph {k + 1}: the weather is pleasant in the old garden."
            PARAS.setdefault(path, []).append(txt)
            p.insert_text((60, y), txt, fontsize=10)
            p.insert_text((60, y + 14), "We walk along the quiet river every morning.", fontsize=10)
            y += 60
    d.save(path)
    d.close()


_real_page_text = _gui.pdf_page_text


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text

CALLS = collections.Counter()
LOG = []  # (time, text)
_lock = threading.Lock()
HOOK = {"on_call": None}


def fake_raw(text, src, dst):
    with _lock:
        CALLS[text.split(":")[0]] += 1
        LOG.append((time.time(), text))
    cb = HOOK["on_call"]
    if cb:
        cb(text)
    time.sleep(0.05)
    if HOOK.get("offline_mode") and HOOK.get("tr") is not None:
        # N3 (fake backend): user chon dich offline -> doan nay la ban offline
        HOOK["tr"].offline_count = (getattr(HOOK["tr"], "offline_count", 0) or 0) + 1
        return "[offline] " + text
    return "[vi] " + text


def install_fake(app):
    app.translator.translate_raw = fake_raw


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def states(app):
    return tuple(str(b.cget("state")) for b in (app.btn_start, app.btn_pause, app.btn_resume, app.btn_stop))


def mk_app():
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    # SAVE (v1.6.7): suite nay dem SO LAN dich tung doan cua DOT DICH; tu ghi
    # PDF giu bo cuc sau dot (dich lai theo khoi, chay nen) duoc kiem rieng o
    # tests/test_save_location.py -> tat o day de dem dung va khong chay song song.
    a.layout_var.set(False)
    a.update_idletasks()
    a.update()
    install_fake(a)
    return a


def tree_info(app):
    """(so dong trang XONG, trang thai dong dang do hoac None, chu Ban goc, chu Ban dich)."""
    rows = app.page_tree.get_children()
    live = app.page_tree.item("live", "values")[2] if "live" in rows else None
    return (len([r for r in rows if r != "live"]), live,
            app.orig_text.get("1.0", "end").strip(), app.trans_text.get("1.0", "end").strip())


def job_done(app):
    return not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()


try:
    _probe = tk.Tk()
    _probe.destroy()
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("co man hinh (chay bang xvfb-run)", False, str(e))

if _has_gui:
    WORK = tempfile.mkdtemp(prefix="sd-pause-pdf_", dir=_base)
    _patch_report = mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None)
    _patch_info = mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None)
    _patch_report.start()
    _patch_info.start()

    # ================================================================ A
    print("== A. tam dung giua trang 2 -> 0 goi -> tiep tuc -> xong ==")
    pdfA = os.path.join(WORK, "bookA.pdf")
    make_pdf(pdfA, "A")
    a = mk_app()
    a.files = []
    a.add_paths([pdfA])
    a._refresh_start_button()
    check("A: truoc khi chay: Bat dau bat, Tam dung/Tiep tuc/Dung xam",
          states(a) == ("normal", "disabled", "disabled", "disabled"), str(states(a)))
    check("A: nut Google bat ca khi khong co dot", str(a.btn_open_google.cget("state")) == "normal")
    _n, _lv, _o, _t = tree_info(a)
    check("F3: chua co dot -> bang trang rong + Ban goc/Ban dich = chu goi y 'chua co noi dung'",
          _n == 0 and _lv is None and _o == a.t("hint_orig") and _t == a.t("hint_trans"), f"{_n} {_lv} {_o[:40]!r}")
    hit = threading.Event()
    release = threading.Event()

    def _onA(text):
        if text.startswith("A page 2 paragraph 1") and not hit.is_set():
            hit.set()
            release.wait(10)  # request dang bay: giu den khi user bam Tam dung

    HOOK["on_call"] = _onA
    a._start_job()
    ok = pump(a, hit.is_set, 120)
    check("A: dot chay toi doan 1 trang 2", ok)
    pump(a, lambda: False, 0.4)  # _poll_queue xu ly het su kien da gui
    check("A: dang chay: Bat dau XAM, Tam dung bat, Tiep tuc xam, Dung bat",
          states(a) == ("disabled", "normal", "disabled", "normal"), str(states(a)))
    check("A: dang chay: dong hang doi = 'Đang dịch' + bo dem rieng",
          a.queue_row_text(pdfA).endswith(a.t("status_file_translating"))
          and a._queue_rows[pdfA]["counter"].cget("text") == "1/3",
          a.queue_row_text(pdfA) + " " + a._queue_rows[pdfA]["counter"].cget("text"))
    check("A: dang chay: nut Google van bat", str(a.btn_open_google.cget("state")) == "normal")
    _n, _lv, _o, _t = tree_info(a)
    _done = len([p for p in a.pages if p.get("source") == pdfA])
    check("F3: dang chay: so dong trang xong == so trang da xong (1)", _n == _done == 1, f"{_n} vs {_done}")
    check("F3: dang chay: co dong trang 2 'Đang dịch'", _lv == a.t("status_file_translating"), str(_lv))
    check("F3: dang chay: Ban goc = trang 1 that (khong phai chu goi y)",
          _o != a.t("hint_orig") and "A page 1 paragraph 1" in _o, _o[:60])
    check("F3: dang chay: Ban dich = ban dich trang 1", _t == (a.pages[0].get("trans") or "").strip() and _t, _t[:60])
    a.btn_pause.invoke()
    release.set()
    # doan dang goi xong -> luong dung o cong truoc doan 2
    pump(a, lambda: False, 0.6)
    n_at_pause = sum(CALLS.values())
    t_pause = time.time()
    pump(a, lambda: False, 1.5)
    calls_during = [t for t, _ in LOG if t > t_pause]
    check("A: tam dung 1.5 s -> 0 lan goi dich vu", not calls_during and sum(CALLS.values()) == n_at_pause,
          f"goi trong luc dung={len(calls_during)}")
    check("A: doan dang goi luc bam Tam dung VAN xong (khong mat)", CALLS["A page 2 paragraph 1"] == 1)
    check("A: dang tam dung: Bat dau xam, Tam dung xam, Tiep tuc BAT, Dung bat",
          states(a) == ("disabled", "disabled", "normal", "normal"), str(states(a)))
    st = a.status_var.get()
    check("A: thanh trang thai 'Đã tạm dừng — trang X/Y'", st.startswith("Đã tạm dừng — trang ") and "/3" in st, st)
    check("A: dong hang doi = 'Tạm dừng'", a.queue_row_text(pdfA).endswith(a.t("status_file_paused")),
          a.queue_row_text(pdfA))
    check("A: tien do da luu ra dia (paused_job.json)", os.path.exists(a._resume_state_path()))
    _n, _lv, _o, _t = tree_info(a)
    check("F3: tam dung: so dong trang xong == so trang da xong",
          _n == len([p for p in a.pages if p.get("source") == pdfA]) >= 1, str(_n))
    check("F3: tam dung: dong trang dang do = 'Tạm dừng'", _lv == a.t("status_file_paused"), str(_lv))
    check("F3: tam dung: Ban goc/Ban dich hien trang da xong (khong phai chu goi y)",
          _o != a.t("hint_orig") and "A page 1" in _o and _t and _t != a.t("hint_trans"), _o[:50])
    a.page_tree.selection_set("live")
    a.update()
    check("F3: tam dung: chon dong dang do -> goi y 'Đã tạm dừng ở trang 2'",
          a.orig_text.get("1.0", "end").strip() == a.t("hint_page_live_paused", n=2),
          a.orig_text.get("1.0", "end").strip())
    a.page_tree.selection_set("p0")
    a.update()
    a.btn_resume.invoke()
    a.update()
    check("A: bam Tiep tuc: lai trang thai dang chay",
          states(a) == ("disabled", "normal", "disabled", "normal"), str(states(a)))
    HOOK["on_call"] = None
    ok = pump(a, lambda: job_done(a), 120)
    a.update()
    check("A: dot chay xong sau khi tiep tuc", ok)
    expect = [p.split(":")[0] for p in PARAS[pdfA]]
    check("A: moi doan dich DUNG 1 lan (9 doan, khong doan nao 0 hay 2)",
          all(CALLS[k] == 1 for k in expect) and len([k for k in CALLS if k.startswith("A ")]) == 9,
          str({k: CALLS[k] for k in expect}))
    pages = [p for p in a.pages if p.get("source") == pdfA]
    check("A: 3/3 trang co ban dich, khong trang loi / bo",
          len(pages) == 3 and all(p.get("trans") and not p.get("translate_error") for p in pages)
          and [p.get("page_in_file") for p in pages] == [0, 1, 2],
          str([(p.get("page_in_file"), bool(p.get("trans")), p.get("translate_error")) for p in pages]))
    check("A: ket thuc: Bat dau bat lai, Tam dung/Tiep tuc/Dung xam",
          states(a) == ("normal", "disabled", "disabled", "disabled"), str(states(a)))
    check("A: ket thuc: dong hang doi khong con 'Tạm dừng'/'Chờ dịch'",
          not a.queue_row_text(pdfA).endswith((a.t("status_file_paused"), a.t("status_file_pending"))),
          a.queue_row_text(pdfA))
    check("A: xong het -> xoa tien do tam dung tren dia", not os.path.exists(a._resume_state_path()))
    a.destroy()

    # ================================================================ B
    print("== B. tam dung giua trang 2 -> tat app -> mo lai -> Tiep tuc dich ==")
    pdfB = os.path.join(WORK, "bookB.pdf")
    make_pdf(pdfB, "B")
    b = mk_app()
    b.files = []
    b.add_paths([pdfB])
    hitB = threading.Event()
    relB = threading.Event()

    def _onB(text):
        if text.startswith("B page 2 paragraph 2") and not hitB.is_set():
            hitB.set()
            relB.wait(10)

    HOOK["on_call"] = _onB
    b._start_job()
    check("B: dot chay toi doan 2 trang 2", pump(b, hitB.is_set, 120))
    b.btn_pause.invoke()
    relB.set()
    pump(b, lambda: False, 0.6)
    n1 = sum(v for k, v in CALLS.items() if k.startswith("B "))
    pump(b, lambda: False, 1.0)
    check("B: tam dung -> 0 goi them", sum(v for k, v in CALLS.items() if k.startswith("B ")) == n1)
    state_path = b._resume_state_path()
    check("B: luu tien do khi tam dung", os.path.exists(state_path))
    with open(state_path, encoding="utf-8") as fh:
        saved = json.load(fh)
    check("B: tien do luu: file + trang 1 xong",
          saved.get("files") == [pdfB] and [p.get("page_in_file") for p in saved.get("pages", [])] == [0],
          str([p.get("page_in_file") for p in saved.get("pages", [])]))
    # Tat app nhu user dong cua so (luong nen la daemon -> chet theo tien trinh;
    # o day cho no thoat qua cong tam dung, KHONG goi dich vu nao nua).
    with mock.patch.object(b, "_save_resume_state", wraps=b._save_resume_state) as _msv:
        thr = b.job_thread
        b.job_stop.set()
        b._user_pause.clear()
        thr.join(10)
    check("B: luong cu thoat khi tat app, 0 goi them",
          not thr.is_alive() and sum(v for k, v in CALLS.items() if k.startswith("B ")) == n1)
    b.destroy()
    HOOK["on_call"] = None
    c = mk_app()
    pump(c, lambda: False, 0.3)
    check("B: mo lai app: sach tam dung tu dua vao hang doi", pdfB in c.files, str(c.files))
    check("B: mo lai app: nut 'Tiếp tục dịch' BAT, Tam dung/Dung xam",
          str(c.btn_resume.cget("state")) == "normal" and str(c.btn_pause.cget("state")) == "disabled"
          and str(c.btn_stop.cget("state")) == "disabled", str(states(c)))
    check("B: mo lai app: thanh trang thai moi bam 'Tiếp tục dịch'",
          "Tiếp tục dịch" in c.status_var.get() and "bookB.pdf" in c.status_var.get(), c.status_var.get())
    check("B: mo lai app: dong hang doi = 'Tạm dừng'", c.queue_row_text(pdfB).endswith(c.t("status_file_paused")),
          c.queue_row_text(pdfB))
    _n, _lv, _o, _t = tree_info(c)
    check("F3: mo lai app: bang trang khoi phuc dung so trang da xong trong paused_job.json",
          _n == len(saved.get("pages", [])) == 1, f"{_n} vs {len(saved.get('pages', []))}")
    check("F3: mo lai app: dong trang dang do = 'Tạm dừng'", _lv == c.t("status_file_paused"), str(_lv))
    check("F3: mo lai app: Ban goc/Ban dich = trang 1 da luu",
          "B page 1 paragraph 1" in _o and _t == (saved["pages"][0].get("trans") or "").strip(), _o[:50])
    c.btn_resume.invoke()
    ok = pump(c, lambda: job_done(c), 120)
    c.update()
    check("B: dot tiep tuc chay xong", ok)
    expectB = [p.split(":")[0] for p in PARAS[pdfB]]
    check("B: moi doan dich DUNG 1 lan qua 2 lan mo app (bo nho dich, khong goi lai)",
          all(CALLS[k] == 1 for k in expectB), str({k: CALLS[k] for k in expectB}))
    pagesB = [p for p in c.pages if p.get("source") == pdfB]
    check("B: 3/3 trang co ban dich, dung thu tu, khong bo trang",
          [p.get("page_in_file") for p in pagesB] == [0, 1, 2]
          and all(p.get("trans") and not p.get("translate_error") for p in pagesB),
          str([(p.get("page_in_file"), bool(p.get("trans")), p.get("translate_error")) for p in pagesB]))
    check("B: trang 1 lay lai NGUYEN tu tien do da luu (khong dich lai)",
          pagesB and pagesB[0].get("trans") == saved["pages"][0].get("trans"))
    check("B: xong -> xoa paused_job.json", not os.path.exists(c._resume_state_path()))
    check("B: ket thuc: nut ve trang thai nghi",
          states(c) == ("normal", "disabled", "disabled", "disabled"), str(states(c)))
    _n, _lv, _o, _t = tree_info(c)
    check("F3: ket thuc (sau mo lai): bang = 3 trang, khong con dong dang do, Ban goc co noi dung",
          _n == 3 and _lv is None and _o != c.t("hint_orig"), f"{_n} {_lv}")

    # ================================================================ C
    print("== C. Dung trong luc tam dung ==")
    pdfC = os.path.join(WORK, "bookC.pdf")
    make_pdf(pdfC, "C")
    c.files = []
    c.file_statuses = {}
    c.add_paths([pdfC])
    hitC = threading.Event()
    HOOK["on_call"] = lambda t: hitC.set() if t.startswith("C page 1 paragraph 2") else None
    c._start_job()
    pump(c, hitC.is_set, 120)
    c.btn_pause.invoke()
    pump(c, lambda: False, 0.5)
    nC = sum(v for k, v in CALLS.items() if k.startswith("C "))
    tC = time.time()
    pump(c, lambda: False, 1.0)
    check("C: tam dung 1 s -> 0 goi", sum(v for k, v in CALLS.items() if k.startswith("C ")) == nC,
          str([x[1][:22] for x in LOG if x[0] > tC]))
    tC = time.time()
    c.btn_stop.invoke()
    ok = pump(c, lambda: job_done(c), 30)
    check("C: Dung khi dang tam dung -> dot ket thuc ngay", ok)
    check("C: 0 goi dich vu sau khi bam Dung", sum(v for k, v in CALLS.items() if k.startswith("C ")) == nC,
          str([x[1][:22] for x in LOG if x[0] > tC]))
    c.update()
    check("C: sau Dung: Bat dau bat, 'Tiếp tục dịch' bat (dich tiep tu cho dung)",
          str(c.btn_start.cget("state")) == "normal" and str(c.btn_resume.cget("state")) == "normal",
          str(states(c)))
    HOOK["on_call"] = None
    c.btn_resume.invoke()
    ok = pump(c, lambda: job_done(c), 120)
    expectC = [p.split(":")[0] for p in PARAS[pdfC]]
    check("C: Tiep tuc sau Dung -> xong, moi doan dung 1 lan", ok and all(CALLS[k] == 1 for k in expectC),
          str({k: CALLS[k] for k in expectC}))

    # ================================================================ D / E (N3)
    # Backend (translator.py) chua co API N3 luc viet test -> FAKE dung giao
    # dien da thong nhat: translator goi on_offline_decision(reason, retry_at)
    # trong LUONG DICH roi CHO; GUI goi choose_wait_online()/choose_offline_now();
    # online co lai -> on_online_back(); pending_offline_upgrades() /
    # upgrade_offline_blocks(on_done) -> on_done(n).
    # N5: bo dich offline coi nhu DA CO (kich ban E kiem tra luong N3, khong
    # phu thuoc may test co mo hinh that hay khong).
    class _ReadyStore:
        def list_pairs(self):
            return []

        def ensure_model_for(self, src, dst):
            return {"ready": True, "missing": []}

    _gui_mod = sys.modules.get("app.gui")
    if _gui_mod is not None:
        _gui_mod.App._MS_OVERRIDE = _ReadyStore()

    def install_n3_fake(app, decided, log):
        tr = app.translator
        tr.offline_count = 0
        HOOK["tr"] = tr

        def _wait(remember=False):
            log.append("wait")

        def _offline(remember=False):
            log.append("offline")
            HOOK["offline_mode"] = True
            decided.set()

        tr.choose_wait_online = _wait
        tr.choose_offline_now = _offline
        # Giong backend that: pending_offline_upgrades() -> list[dict] (viec cho
        # nang cap); upgrade_offline_blocks goi CA on_done(n) LAN
        # on_offline_upgraded(n, notice) cho cung 1 dot (GUI chi duoc bao 1 lan).
        tr.pending_offline_upgrades = lambda: ([{"key": "E", "offline_blocks": 3}] if "offline" in log else [])

        def _upgrade(on_done=None, tesseract_cmd=None):
            log.append("upgrade")

            def _run():
                cb = getattr(tr, "on_offline_upgraded", None)
                if cb:
                    cb(3, "Đã nâng cấp 3 đoạn dịch offline lên bản online")
                if on_done:
                    on_done(3)

            threading.Thread(target=_run, daemon=True).start()
            return "started"

        tr.upgrade_offline_blocks = _upgrade

    print("== D. N3: Google sap giua chung -> the bao -> Cho Google -> Google co lai -> dich tiep ==")
    pdfD = os.path.join(WORK, "bookD.pdf")
    make_pdf(pdfD, "D")
    c.files = []
    c.file_statuses = {}
    c.add_paths([pdfD])
    decD, logD = threading.Event(), []
    install_n3_fake(c, decD, logD)
    _retry_at = time.time() + 600
    askedD = threading.Event()

    def _onD(text):
        if text.startswith("D page 2 paragraph 1") and not askedD.is_set():
            askedD.set()
            c.translator.on_offline_decision("HTTP 429", _retry_at)
            decD.wait(30)  # translator CHO (mac dinh) toi khi online co lai / chon offline

    HOOK["on_call"] = _onD
    c._start_job()
    check("D: dot chay toi trang 2 -> translator hoi", pump(c, askedD.is_set, 120))
    pump(c, lambda: c._offline_card.winfo_ismapped(), 5)
    check("D: the bao hien NGAY trong cua so chinh (khong hop thoai rieng)",
          c._offline_card.winfo_ismapped() and not [w for w in c.winfo_children()
                                                  if isinstance(w, tk.Toplevel) and w.winfo_ismapped()])
    _msg = c._offline_msg.cget("text")
    _hhmm = time.strftime("%H:%M", time.localtime(_retry_at))
    check("D: the bao 'Google tạm chặn'; thanh trang thai = 'Google tạm chặn — tự thử lại lúc HH:MM' (gio may)",
          _msg == "⚠ Google tạm chặn:" and c.status_var.get() == f"Google tạm chặn — tự thử lại lúc {_hhmm}",
          _msg + " | " + c.status_var.get())
    check("D: KHONG ma ky thuat tren giao dien, ma (HTTP 429) chi o nhat ky",
          not re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|429", c.status_var.get() + _msg + c.progress_label.cget("text"))
          and "HTTP 429" in c.log_text.get("1.0", "end"), c.status_var.get())
    check("D: 2 nut dung chu + o 'Nho lua chon nay'",
          c.btn_offline_now.cget("text") == "Dịch offline ngay (nhanh, chất lượng thấp hơn)"
          and c.btn_wait_online.cget("text") == "Chờ Google (chất lượng tốt nhất)"
          and c.chk_n3_remember.cget("text") == "Nhớ lựa chọn này")
    check("D: dong hang doi = 'Chờ Google'", c.queue_row_text(pdfD).endswith("Chờ Google"), c.queue_row_text(pdfD))
    check("D: dong trang dang do trong bang trang cung = 'Chờ Google' (khop hang doi)",
          tree_info(c)[1] == "Chờ Google", str(tree_info(c)[1]))
    check("D: thanh trang thai = dang cho Google + ly do + gio",
          c.status_var.get().startswith("Google tạm chặn") and _hhmm in c.status_var.get(), c.status_var.get())
    check("D: nut Tam dung/Dung van bam duoc trong luc cho",
          str(c.btn_pause.cget("state")) == "normal" and str(c.btn_stop.cget("state")) == "normal", str(states(c)))
    c.btn_wait_online.invoke()
    c.update()
    check("D: bam 'Chờ Google' -> goi choose_wait_online, an the, van cho",
          logD == ["wait"] and not c._offline_card.winfo_ismapped()
          and c.status_var.get().startswith("Google tạm chặn"), f"{logD} {c.status_var.get()}")
    check("D: 'Chờ Google' KHONG nho lua chon khi khong tick",
          c.settings.get("offline_fallback_policy", "ask") == "ask", str(c.settings.get("offline_fallback_policy")))
    c.translator.on_online_back()
    decD.set()
    HOOK["on_call"] = None
    ok = pump(c, lambda: job_done(c), 120)
    c.update()
    check("D: Google co lai -> dot tu chay tiep toi xong", ok)
    check("D: xong -> bang trang 3 trang, khong con dong 'Chờ Google'", tree_info(c)[:2] == (3, None), str(tree_info(c)[:2]))
    expectD = [p.split(":")[0] for p in PARAS[pdfD]]
    check("D: moi doan dich DUNG 1 lan, khong doan offline",
          all(CALLS[k] == 1 for k in expectD) and not any(p.get("offline") for p in c.pages),
          str({k: CALLS[k] for k in expectD}))
    check("D: ket thuc: dong hang doi khong con 'Chờ Google'",
          not c.queue_row_text(pdfD).endswith("Chờ Google"), c.queue_row_text(pdfD))
    _logtxt = c.log_text.get("1.0", "end")
    check("D: nhat ky co 'Google đã dùng lại được'", "Google đã dùng lại được" in _logtxt)

    print("== E. N3: chon 'Dịch offline ngay' + nho lua chon -> danh dau offline -> nang cap 1 lan ==")
    pdfE = os.path.join(WORK, "bookE.pdf")
    make_pdf(pdfE, "E")
    c.files = []
    c.file_statuses = {}
    c.add_paths([pdfE])
    decE, logE = threading.Event(), []
    install_n3_fake(c, decE, logE)
    askedE = threading.Event()

    def _onE(text):
        if text.startswith("E page 2 paragraph 1") and not askedE.is_set():
            askedE.set()
            c.translator.on_offline_decision("Mất kết nối", None)
            decE.wait(30)

    HOOK["on_call"] = _onE
    c._start_job()
    check("E: translator hoi", pump(c, askedE.is_set, 120))
    pump(c, lambda: c._offline_card.winfo_ismapped(), 5)
    check("E: khong ro gio -> thanh trang thai 'tự thử lại sau ít phút'", "tự thử lại sau ít phút" in c.status_var.get(),
          c.status_var.get())
    c.n3_remember_var.set(True)
    c.btn_offline_now.invoke()
    c.update()
    check("E: bam 'Dịch offline ngay' -> goi choose_offline_now, an the",
          logE == ["offline"] and not c._offline_card.winfo_ismapped(),
          # realpc: neu FAIL o day vi the chuyen sang 'de nghi tai bo dich' -> test
          # dang doc model_store THAT cua may (mat cach ly _ReadyStore) - in ro.
          f"{logE} the='{c._offline_msg.cget('text')}' n3_download={bool(c.btn_n3_download.winfo_manager())}")
    from app import config as _cfg  # noqa: E402
    with open(_cfg.SETTINGS_PATH, encoding="utf-8") as _fh:
        _saved_set = json.load(_fh)
    check("E: tick 'Nhớ lựa chọn này' -> luu offline_fallback_policy=offline (settings.json)",
          c.settings.get("offline_fallback_policy") == "offline" and _saved_set.get("offline_fallback_policy") == "offline",
          str(_saved_set.get("offline_fallback_policy")))
    HOOK["on_call"] = None
    ok = pump(c, lambda: job_done(c), 120)
    c.update()
    HOOK["offline_mode"] = False
    check("E: dot xong sau khi chon offline", ok)
    _offp = [p for p in c.pages if p.get("source") == pdfE and p.get("offline")]
    check("E: trang dich offline duoc danh dau (page['offline'])", len(_offp) >= 1, str(len(_offp)))
    with mock.patch.object(c, "_open_report_dialog") as _mrep:
        c._show_report(silent=False)
    _rtext = _mrep.call_args[0][0] if _mrep.call_args else ""
    check("E: bao cao chat luong ghi ro trang co doan dich offline",
          _rtext.startswith("⚑ ") and "dịch offline" in _rtext.split("\n")[0], _rtext.split("\n")[0])
    c.translator.on_online_back()
    pump(c, lambda: "upgrade" in logE and "Đã nâng cấp" in c.status_var.get(), 5)
    check("E: Google co lai -> tu goi upgrade_offline_blocks", logE.count("upgrade") == 1, str(logE))
    check("E: bao 'Đã nâng cấp 3 đoạn dịch offline lên bản Google.'",
          c.status_var.get() == "Đã nâng cấp 3 đoạn dịch offline lên bản Google.", c.status_var.get())
    _lg = c.log_text.get("1.0", "end")
    check("E: thong bao nang cap chi 1 lan trong nhat ky", _lg.count("Đã nâng cấp 3 đoạn") == 1)
    # Lan sau Google sap: da nho 'offline' -> KHONG hien the, tu chon offline.
    logE.clear()
    c.translator.on_offline_decision("HTTP 429", None)
    pump(c, lambda: False, 0.3)
    check("E: da nho 'offline' -> lan sau khong hien the, tu chon offline",
          logE == ["offline"] and not c._offline_card.winfo_ismapped(), str(logE))
    HOOK["offline_mode"] = False
    c.settings["offline_fallback_policy"] = "wait"
    logE.clear()
    c.translator.on_online_status({"state": "waiting", "reason": "network", "retry_at": None})  # API that
    pump(c, lambda: False, 0.3)
    check("E: chinh sach 'wait' (on_online_status that) -> khong hien the, chi bao 'Mất kết nối mạng'",
          not logE and not c._offline_card.winfo_ismapped() and c.status_var.get().startswith("Mất kết nối mạng"),
          c.status_var.get())
    c._on_online_back()
    c.settings["offline_fallback_policy"] = "ask"
    HOOK["tr"] = None
    c.destroy()

    # ================================================================ G (realfix D2)
    # Lan cho cua so Google xac minh 600 s THAT (worker gia hanh xu nhu worker
    # that: bao app on_verification_needed roi CHO cancel toi timeout=600) tren
    # DUONG DICH THAT cua GUI (Translator that: translate_text -> translate_raw
    # -> duong trinh duyet; OnlinePolicy that). Bam Tam dung / Dung / "Dich
    # offline ngay" tren thong bao cho xac minh -> lan cho ket thuc < 2 s, moi
    # doan giu nguyen (khong doan nao mat / bi ha cap ngoai doan chon offline).
    print("== G. lan cho xac minh Google 600 s -> Tam dung / Dung / 'Dịch offline ngay' cat ngang < 2 s ==")
    from app import translator as _T  # noqa: E402

    class GWorld:
        def __init__(self, ok_n):
            self.ok_n, self.back = ok_n, False
            self.calls, self.texts = 0, []
            self.in_wait = threading.Event()
            self.wait_started, self.wait_ended, self.wait_result, self.timeouts = [], [], [], []
            self.argos = []

    GW = {"w": None}

    class GCaptchaBrowser:
        def __init__(self, on_verification_needed=None):
            self.cb = on_verification_needed
            self._cancel = threading.Event()

        def start(self):
            return True

        def translate(self, text, src, dst, timeout=None, wait_timeout=None):
            w = GW["w"]
            self._cancel.clear()
            w.calls += 1
            if w.back or w.calls <= w.ok_n:
                w.texts.append(text)
                return "Bản dịch: " + text
            w.timeouts.append(timeout)
            w.wait_started.append(time.time())
            if self.cb:
                self.cb("https://www.google.com/sorry/index?continue=x")
            w.in_wait.set()
            got = self._cancel.wait(float(timeout))
            w.wait_ended.append(time.time())
            w.in_wait.clear()
            w.wait_result.append("cancel" if got else "timeout")
            if got:
                raise _T.VerificationDeferredError()
            raise RuntimeError("het gio (gia)")

        def is_open(self):
            return True

        def show(self):
            return True

        def cancel(self):
            self._cancel.set()

        def close(self):
            return True

    def _g_argos(text, src, dst, terms=None):
        GW["w"].argos.append(text)
        return "[OFF] " + text

    _T.Translator._argos_available = staticmethod(lambda: True)
    _T._argos_translate = _g_argos

    def mk_app_real():
        """App that, translator that + cua so Google gia (KHONG thay translate_raw)."""
        with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
            g = _gui.App()
        g.layout_var.set(False)  # SAVE: xem ghi chu o mk_app
        g.update_idletasks()
        g.update()
        tr = g.translator
        tr.settings.update({"google_batch": False, "translate_delay": 0, "google_browser": "app_window",
                            "offline_fallback_policy": "ask", "translate_provider": "google"})
        tr.browser_client_factory = GCaptchaBrowser
        tr._browser_unavailable = False
        return g

    def g_spy(app):
        """Dem so lan GUI goi API cua translator (B2) - bat buoc phai goi."""
        tr = app.translator
        cnt = collections.Counter()
        for nm in ("pause_online_wait", "resume_online_wait", "stop_online_wait", "choose_offline_now"):
            orig = getattr(tr, nm)

            def _w(*a, _o=orig, _n=nm, **k):
                cnt[_n] += 1
                return _o(*a, **k)

            setattr(tr, nm, _w)
        return cnt

    def g_paras(path):
        return [p.split(":")[0] for p in PARAS[path]]

    def g_all_kept(app, path, allow_offline):
        """Moi trang co ban dich, MOI doan co mat dung 1 lan (online hoac
        offline neu duoc phep), khong doan nao con chu goc chua dich."""
        pages = [p for p in app.pages if p.get("source") == path]
        if [p.get("page_in_file") for p in pages] != [0, 1, 2]:
            return False, f"pages={[p.get('page_in_file') for p in pages]}"
        joined = "\n\n".join(p.get("trans") or "" for p in pages)
        bad = []
        for k in g_paras(path):
            n_on = joined.count("Bản dịch: " + k + ":")
            n_off = joined.count("[OFF] " + k + ":")
            if n_on + n_off != 1 or (n_off and not allow_offline):
                bad.append((k, n_on, n_off))
        err = [p.get("page_in_file") for p in pages if p.get("translate_error")]
        return (not bad and not err), f"bad={bad[:3]} err={err}"

    # The bao N5: bo dich offline coi nhu DA CO cho G1-G3 (G4 dung kho gia thieu bo dich)
    _gui.App._MS_OVERRIDE = _ReadyStore()

    # ---------------------------------------------------------------- G1 Tam dung
    pdfG1 = os.path.join(WORK, "bookG1.pdf")
    make_pdf(pdfG1, "G1")
    GW["w"] = w = GWorld(ok_n=4)
    g = mk_app_real()
    spy = g_spy(g)
    g.files = []
    g.add_paths([pdfG1])
    g._start_job()
    check("G1: dot vao lan cho xac minh (timeout that = 600 s)", pump(g, w.in_wait.is_set, 120)
          and w.timeouts[:1] == [600], str(w.timeouts))
    pump(g, lambda: bool(getattr(g, "_browser_wait_dialog", None)), 5)
    check("G1: thong bao cho xac minh hien", bool(getattr(g, "_browser_wait_dialog", None)))
    pump(g, lambda: False, 0.5)
    t0 = time.time()
    g.btn_pause.invoke()
    pump(g, lambda: bool(w.wait_ended), 5)
    dt = (w.wait_ended[0] - t0) if w.wait_ended else 999
    check("G1: bam Tam dung -> lan cho 600 s ket thuc < 2 s", dt < 2.0 and w.wait_result[:1] == ["cancel"],
          f"{dt:.2f}s {w.wait_result}")
    check("G1: GUI goi translator.pause_online_wait() dung 1 lan", spy["pause_online_wait"] == 1, str(dict(spy)))
    n_calls = w.calls
    pump(g, lambda: False, 1.5)
    check("G1: dang tam dung 1.5 s -> 0 request Google moi, 0 doan offline, luong dich con song",
          w.calls == n_calls and not w.argos and g.job_thread is not None and g.job_thread.is_alive(),
          f"calls {n_calls}->{w.calls} argos={len(w.argos)}")
    w.back = True  # user da xac minh xong / Google dung lai
    g.btn_resume.invoke()
    check("G1: bam Tiep tuc -> GUI goi resume_online_wait()", spy["resume_online_wait"] >= 1, str(dict(spy)))
    ok = pump(g, lambda: job_done(g), 120)
    g.update()
    _ok, _info = g_all_kept(g, pdfG1, allow_offline=False)
    check("G1: dot xong, 9/9 doan dich online dung 1 lan, 0 offline, 3/3 trang khong loi", ok and _ok and not w.argos,
          _info)
    check("G1: chi 1 lan cho xac minh, doan dang cho duoc gui lai DUNG 1 lan sau Tiep tuc",
          len(w.wait_started) == 1 and sum(1 for t in w.texts if t.startswith("G1 page 2 paragraph 2")) == 1,
          f"waits={len(w.wait_started)} sent={sum(1 for t in w.texts if t.startswith('G1 page 2 paragraph 2'))}")
    g.destroy()

    # ---------------------------------------------------------------- G2 Dung
    pdfG2 = os.path.join(WORK, "bookG2.pdf")
    make_pdf(pdfG2, "G2")
    GW["w"] = w = GWorld(ok_n=4)
    g = mk_app_real()
    spy = g_spy(g)
    g.files = []
    g.add_paths([pdfG2])
    g._start_job()
    check("G2: dot vao lan cho xac minh 600 s", pump(g, w.in_wait.is_set, 120) and w.timeouts[:1] == [600])
    pump(g, lambda: False, 0.5)
    t0 = time.time()
    g.btn_stop.invoke()
    pump(g, lambda: bool(w.wait_ended), 5)
    dt = (w.wait_ended[0] - t0) if w.wait_ended else 999
    check("G2: bam Dung -> lan cho 600 s ket thuc < 2 s", dt < 2.0 and w.wait_result[:1] == ["cancel"],
          f"{dt:.2f}s {w.wait_result}")
    check("G2: GUI goi translator.stop_online_wait() dung 1 lan", spy["stop_online_wait"] == 1, str(dict(spy)))
    ok = pump(g, lambda: job_done(g), 10)
    t_end = time.time() - t0
    check("G2: dot ket thuc ngay sau Dung (< 5 s), 0 doan offline, 0 request Google moi sau Dung",
          ok and t_end < 5.0 and not w.argos and w.calls == 5, f"{t_end:.2f}s calls={w.calls} argos={len(w.argos)}")
    g.update()
    _p1 = [p for p in g.pages if p.get("source") == pdfG2 and p.get("page_in_file") == 0]
    check("G2: trang 1 da dich TRUOC khi Dung giu nguyen (3 doan online)",
          _p1 and (_p1[0].get("trans") or "").count("Bản dịch: ") == 3 and not _p1[0].get("translate_error"),
          str([(p.get("page_in_file"), p.get("translate_error")) for p in g.pages]))
    check("G2: sau Dung luu tien do + nut 'Tiếp tục dịch' bat",
          os.path.exists(g._resume_state_path()) and str(g.btn_resume.cget("state")) == "normal", str(states(g)))
    check("G2: should_stop het hieu luc khi dot da ket thuc (Xuat PDF sau do khong bi cat)",
          g._translator_should_stop() is False and not g.translator.online_policy.abort_reason(),
          str(g.translator.online_policy.abort_reason()))
    w.back = True
    g.btn_resume.invoke()
    ok = pump(g, lambda: job_done(g), 120)
    g.update()
    _ok, _info = g_all_kept(g, pdfG2, allow_offline=False)
    check("G2: Tiep tuc sau Dung -> 9/9 doan online, khong mat doan nao", ok and _ok and not w.argos, _info)
    check("G2: doan da dich truoc khi Dung KHONG gui lai (bo nho dich)",
          all(w.texts.count(t) == 1 for t in w.texts), str(collections.Counter(w.texts).most_common(1)))
    g.destroy()

    # ---------------------------------------------------------------- G3 "Dich offline ngay" tren thong bao
    pdfG3 = os.path.join(WORK, "bookG3.pdf")
    make_pdf(pdfG3, "G3")
    GW["w"] = w = GWorld(ok_n=4)
    g = mk_app_real()
    spy = g_spy(g)
    g.files = []
    g.add_paths([pdfG3])
    g._start_job()
    check("G3: dot vao lan cho xac minh 600 s", pump(g, w.in_wait.is_set, 120) and w.timeouts[:1] == [600])
    pump(g, lambda: bool(getattr(g, "_browser_wait_dialog", None)), 5)
    dlg = getattr(g, "_browser_wait_dialog", None)
    _btxt = []
    if dlg is not None:
        def _walk(wd):
            for ch in wd.winfo_children():
                if isinstance(ch, _gui.ttk.Button):
                    _btxt.append(ch.cget("text"))
                _walk(ch)
        _walk(dlg)
    check("G3: thong bao cho xac minh co 2 nut 'Để sau' + 'Dịch offline ngay (...)'",
          _btxt == [g.t("browser_wait_later"), g.t("btn_n3_offline")], str(_btxt))
    pump(g, lambda: False, 2.0)  # khong bam gi: mac dinh van CHO Google
    check("G3: khong bam gi 2 s -> van cho Google (khong offline, khong goi choose_offline_now)",
          w.in_wait.is_set() and not w.wait_ended and not w.argos and spy["choose_offline_now"] == 0)
    t0 = time.time()
    g._bw_btn_offline.invoke()
    pump(g, lambda: bool(w.wait_ended), 5)
    dt = (w.wait_ended[0] - t0) if w.wait_ended else 999
    check("G3: bam 'Dịch offline ngay' tren thong bao -> lan cho ket thuc < 2 s", dt < 2.0
          and w.wait_result[:1] == ["cancel"], f"{dt:.2f}s")
    check("G3: GUI goi translator.choose_offline_now() dung 1 lan", spy["choose_offline_now"] == 1, str(dict(spy)))
    pump(g, lambda: bool(w.argos), 5)
    check("G3: doan offline dau tien < 2 s sau khi bam", w.argos and True, f"argos={len(w.argos)}")
    ok = pump(g, lambda: job_done(g), 120)
    g.update()
    check("G3: thong bao dong lai va KHONG mo lai", getattr(g, "_browser_wait_dialog", None) is None)
    _ok, _info = g_all_kept(g, pdfG3, allow_offline=True)
    _joined = "\n\n".join(p.get("trans") or "" for p in g.pages if p.get("source") == pdfG3)
    check("G3: dot xong, 9/9 doan co mat (4 online giu nguyen + 5 offline), khong doan nao mat",
          ok and _ok and _joined.count("Bản dịch: ") == 4 and _joined.count("[OFF] ") == 5,
          f"{_info} on={_joined.count('Bản dịch: ')} off={_joined.count('[OFF] ')}")
    check("G3: doan offline duoc danh dau (page['offline'])",
          sum(int(p.get("offline") or 0) for p in g.pages if p.get("source") == pdfG3) == 5,
          str([p.get("offline") for p in g.pages]))
    check("G3: chi 1 lan cho xac minh (doan sau khong cho lai)", len(w.wait_started) == 1, str(len(w.wait_started)))
    g.destroy()

    # ---------------------------------------------------------------- G4 thieu bo dich -> N5
    class _MissingStore:
        # UIC: tai gia CHI chay khi test mo cong (gate) -> buoc kiem "Đang tải"
        # khong con dua voi luong tai (truoc: tai 1 s co dinh; may ban -> 1 lan
        # g.update() > 1 s -> tai xong, thong bao da dong truoc khi kiem: dong 872).
        def __init__(self):
            self.installed = False
            self.dl_calls = 0
            self.gate = threading.Event()
            self.t_start = self.t_done = None

        def list_pairs(self):
            return [{"id": "en_vi", "src": "en", "dst": "vi", "size_bytes": 52428800,
                     "status": "installed" if self.installed else "missing"}]

        def ensure_model_for(self, src, dst):
            return {"ready": True, "missing": []} if self.installed else {"ready": False, "missing": ["en_vi"]}

        def download(self, pair, progress, cancel):
            self.dl_calls += 1
            self.t_start = time.time()
            progress(0, 50)
            self.gate.wait(60)
            for i in range(5):
                time.sleep(0.05)
                progress((i + 1) * 10, 50)
            self.installed = True
            self.t_done = time.time()

    store = _MissingStore()
    _gui.App._MS_OVERRIDE = store
    pdfG4 = os.path.join(WORK, "bookG4.pdf")
    make_pdf(pdfG4, "G4")
    GW["w"] = w = GWorld(ok_n=4)
    g = mk_app_real()
    spy = g_spy(g)
    g.files = []
    g.add_paths([pdfG4])
    g._start_job()
    check("G4: dot vao lan cho xac minh 600 s", pump(g, w.in_wait.is_set, 120))
    pump(g, lambda: bool(getattr(g, "_browser_wait_dialog", None)), 5)
    g._bw_btn_offline.invoke()
    pump(g, lambda: False, 1.0)
    _bt = g._bw_btn_offline.cget("text") if g._bw_btn_offline is not None else ""
    _mt = g._bw_msg.cget("text") if g._bw_msg is not None else ""
    check("G4: thieu bo dich -> thong bao doi nut thanh 'Tải bộ dịch offline (50 MB)' + giai thich, VAN cho Google",
          _bt == g.t("btn_n3_download", mb=g._ms_mb(52428800)) and "vẫn chờ Google" in _mt
          and w.in_wait.is_set() and not w.wait_ended and spy["choose_offline_now"] == 0, f"{_bt!r} | {_mt!r}")
    check("G4: the N3 o cua so chinh cung hien nut tai (cung duong N5)",
          g._offline_card.winfo_ismapped() and bool(g.btn_n3_download.winfo_manager()))
    g._bw_btn_offline.invoke()

    def _g4_dl_shown():
        b, m = getattr(g, "_bw_btn_offline", None), getattr(g, "_bw_msg", None)
        return (b is not None and m is not None and str(b.cget("state")) == "disabled"
                and m.cget("text") == g.t("bw_dl_running"))

    _g4_ok = pump(g, _g4_dl_shown, 10)
    check("G4: dang tai -> thong bao bao 'Đang tải', nut tat, van cho Google",
          _g4_ok and w.in_wait.is_set() and not store.installed,
          f"dialog={getattr(g, '_browser_wait_dialog', None) is not None} "
          f"msg={(g._bw_msg.cget('text') if getattr(g, '_bw_msg', None) is not None else None)!r}")
    store.gate.set()  # cho tai gia chay xong
    pump(g, lambda: store.installed, 10)
    t0 = time.time()
    pump(g, lambda: bool(w.wait_ended), 5)
    dt = (w.wait_ended[0] - t0) if w.wait_ended else 999
    check("G4: tai xong -> tu chon offline: lan cho ket thuc < 2 s, choose_offline_now 1 lan",
          store.dl_calls == 1 and dt < 2.0 and spy["choose_offline_now"] == 1, f"{dt:.2f}s {dict(spy)}")
    ok = pump(g, lambda: job_done(g), 120)
    g.update()
    _ok, _info = g_all_kept(g, pdfG4, allow_offline=True)
    check("G4: dot xong, 9/9 doan co mat (de nghi tai KHONG lam mat doan nao)", ok and _ok, _info)
    g.destroy()
    _gui.App._MS_OVERRIDE = None

    # ---------------------------------------------------------------- G5 (worker F / P-F2) co "cần kiểm tra"
    # Google (gia) doi "<" thanh chu "dưới" -> cong ky hieu THAT cua translator
    # (F) gan co -> GUI bao ro o bang trang, dong file, tom tat cuoi dot, bao cao.
    print("== G5. doan online lech ky hieu y khoa -> 'cần kiểm tra' hien day du tren GUI ==")
    pdfG5 = os.path.join(WORK, "bookG5.pdf")
    _d5 = fitz.open()
    _p5 = _d5.new_page()
    _p5.insert_text((60, 80), "Target HbA1c < 7 in most adults with diabetes.", fontsize=10)
    _p5.insert_text((60, 140), "We walk along the quiet river every morning.", fontsize=10)
    _d5.save(pdfG5)
    _d5.close()

    class GSymBrowser(GCaptchaBrowser):
        def translate(self, text, src, dst, timeout=None, wait_timeout=None):
            GW["w"].calls += 1
            GW["w"].texts.append(text)
            return "Bản dịch: " + text.replace("< ", "dưới ")

    GW["w"] = w = GWorld(ok_n=99)
    g = mk_app_real()
    g.translator.browser_client_factory = GSymBrowser
    _rc0 = _T.review_count(g.translator)
    g.files = []
    g.add_paths([pdfG5])
    with mock.patch.object(g, "_open_report_dialog") as _mrep5:
        g._start_job()
        ok = pump(g, lambda: job_done(g), 120)
        g.update()
    _pg5 = [p for p in g.pages if p.get("source") == pdfG5]
    check("G5: dot xong, translator gan co can kiem tra (review_count tang 1)",
          ok and _T.review_count(g.translator) - _rc0 == 1, f"{_T.review_count(g.translator) - _rc0} calls={w.calls}")
    check("G5: trang co needs_review=1 + canh bao chu thuong (khong ma ky thuat), doan VAN duoc dich",
          _pg5 and _pg5[0].get("needs_review") == 1 and g.t("warn_symbol_review", n=1) in _pg5[0]["warnings"]
          and "HbA1c" in (_pg5[0].get("trans") or "") and "Bản dịch" in (_pg5[0].get("trans") or ""),
          str(_pg5[0].get("warnings") if _pg5 else None))
    _row5 = g.page_tree.item("p0", "values")[2] if "p0" in g.page_tree.get_children() else ""
    check("G5: bang trang hien '· 1 đoạn cần kiểm tra ký hiệu'", _row5.endswith(" · 1 đoạn cần kiểm tra ký hiệu"), _row5)
    _det5 = g._queue_rows[pdfG5]["detail"].cget("text")
    check("G5: dong file hien '⚑ 1 đoạn cần kiểm tra ký hiệu'", _det5.endswith("⚑ 1 đoạn cần kiểm tra ký hiệu"), _det5)
    check("G5: tom tat cuoi dot + thanh trang thai noi '1 đoạn cần kiểm tra ký hiệu y khoa'",
          g.batch_label.cget("text").endswith(" · 1 đoạn cần kiểm tra ký hiệu y khoa")
          and g.status_var.get().endswith(" · 1 đoạn cần kiểm tra ký hiệu y khoa"),
          g.batch_label.cget("text") + " | " + g.status_var.get())
    check("G5: file da dich du -> tom tat KHONG noi 'còn phần chưa dịch' (1/1 xong, 0 phan chua dich)",
          g.batch_label.cget("text").startswith(g.t("batch_summary", x=1, t=1, p=0, e=0)),
          g.batch_label.cget("text"))
    _rt5 = _mrep5.call_args[0][0] if _mrep5.call_args else ""
    check("G5: bao cao cuoi dot mo dau bang dong '⚑ 1 đoạn cần kiểm tra ký hiệu y khoa ... trang 1'",
          _rt5.startswith("⚑ 1 đoạn cần kiểm tra ký hiệu y khoa") and "trang 1." in _rt5.split("\n")[0], _rt5.split("\n")[0])
    _ui5 = " ".join([_row5, _det5, g.batch_label.cget("text"), g.status_var.get(), _rt5.split("\n")[0]]
                    + list(_pg5[0]["warnings"] if _pg5 else []))
    check("G5: KHONG ma ky thuat (E-NUM-01 / HTTP) tren giao dien", not re.search(r"E-[A-Z]+-\d+|HTTP \d{3}", _ui5), _ui5[:120])
    g.destroy()

    # ================================================================ F
    print("== F. dong cua so -> moi hen after() bi huy (realpc 'invalid command name ..._watch') ==")

    def _fd2_capture(fn):
        """Bat stderr MUC fd 2 (Tcl bgerror ghi thang vao fd 2, khong qua sys.stderr)."""
        sys.stderr.flush()
        _keep = os.dup(2)
        _tmpf = tempfile.TemporaryFile()
        os.dup2(_tmpf.fileno(), 2)
        try:
            fn()
        finally:
            sys.stderr.flush()
            os.dup2(_keep, 2)
            os.close(_keep)
        _tmpf.seek(0)
        return _tmpf.read().decode("utf-8", "replace")

    fA = mk_app()
    pump(fA, lambda: False, 0.9)  # _poll_queue + _watch (400 ms) da tu hen lai
    _n_before = len(fA.tk.splitlist(fA.tk.call("after", "info")))
    fB = mk_app()

    def _close_then_pump():
        fA.destroy()
        pump(fB, lambda: False, 1.5)  # vong su kien Tcl chung luong -> hen cu cua fA se no o day

    _err = _fd2_capture(_close_then_pump)
    check("F: truoc khi dong co hen after() dang cho (_poll_queue/_watch)", _n_before >= 2, str(_n_before))
    check("F: dong cua so -> 0 loi 'invalid command name' (hen after() da huy het)",
          "invalid command name" not in _err, _err[-400:])
    _n_after = None
    try:
        _n_after = len(fA.tk.splitlist(fA.tk.call("after", "info")))
    except tk.TclError:
        _n_after = 0
    check("F: sau destroy() khong con hen after() nao cua cua so da dong", _n_after == 0, str(_n_after))
    fB.destroy()
    _patch_report.stop()
    _patch_info.stop()

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
print("PASSED", f"{len(passed)}/{len(passed)}")
