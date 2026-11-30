"""GUARD G2 (v1.6.7) - bat loi toan cuc: sys.excepthook + threading.excepthook +
Tk report_callback_exception, tren App THAT (xvfb) + Translator THAT (chi thay
lop goi mang translate_raw).

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_crash_guard.py

Kich ban (tiem loi):
 A. luong DICH (check_paragraph nem RuntimeError o trang 2) -> dot TAM DUNG:
    paused_job.json con, KHONG "100%", nut Tiep tuc bat, the bao 1 dong (khong
    duong dan/traceback), log co traceback day du; bam "Tiep tuc dich" tren the
    -> xong 3/3 trang, moi doan goi dich vu DUNG 1 lan.
 B. luong OCR (decide_page_ocr nem loi o trang 2) -> nhu A.
 C. luong dich chet vi BaseException (lot qua except Exception) ->
    threading.excepthook -> van tam dung (truoc day: treo "dang dich" mai).
 D. luong nen KHAC nem loi khi dot dang chay -> dot tam dung (_pause_job) + luu.
 E. bao loi: 60 lan cung 1 loi -> 1 the bao; log full <= 3 lan + dong dem.
 F. loi trong _poll_queue giua dot -> vong hen duoc noi lai, dot tam dung,
    Tiep tuc -> xong (truoc day: giao dien mat lien lac voi luong dich).
 G. loi callback Tk luc khong co dot -> the "app van chay binh thuong".
 H. loi -> tat app -> mo lai: Tiep tuc dich duoc.
 I. handler KHONG BAO GIO nem loi (log_event/app.log hong); an duong dan ca nhan.
 J. chuoi vi/en/fr: en/fr khong con chu Viet, khong duong dan.
 K. xuat PDF giu bo cuc loi -> van bao user (layout_done) + traceback vao log.
"""

import collections
import json
import os
import re
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _guard_tree  # noqa: E402
import _isolate  # noqa: E402

ROOT_TREE, MODE = _guard_tree.tree()
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def finish():
    print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
    for f in failed:
        print("  FAIL:", f)
    sys.stdout.flush()
    os._exit(0 if not failed else 1)


if ROOT_TREE is None:
    check("app/gui.py da noi hook GUARD (xem GUARD/PROPOSED_GUI.md)", False)
    finish()
print(f"== cay ma: {MODE} ==")
sys.path.insert(0, ROOT_TREE)

TMPHOME = _isolate.ROOT
DATA = os.path.join(TMPHOME, "SachDichPro")
os.environ["SACHDICH_DATA_DIR"] = DATA
os.makedirs(DATA, exist_ok=True)
with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as _f:
    json.dump(
        {
            "ui_lang": "vi",
            "translate_provider": "google",
            "src_lang": "en",
            "dst_lang": "vi",
            "translate_mode": "online_only",
        },
        _f,
    )

import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import crash_guard as CG  # noqa: E402
from app import gui as _gui  # noqa: E402
from app import warn_i18n as W  # noqa: E402

check("dung cay ma da chon", os.path.abspath(_gui.__file__).startswith(ROOT_TREE), _gui.__file__)
LOG_PATH = config.LOG_PATH
VI_CH = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĩũãìíòõýĂĐƠƯ]")
PARAS = {}


def make_pdf(path, tag):
    d = fitz.open()
    for pg in range(3):
        p = d.new_page()
        y = 80
        for k in range(3):
            txt = (
                f"{tag} page {pg + 1} paragraph {k + 1}: the weather is pleasant in the old garden."
            )
            PARAS.setdefault(path, []).append(txt)
            p.insert_text((60, y), txt, fontsize=10)
            y += 60
    d.save(path)
    d.close()


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text
CALLS = collections.Counter()
HOOK = {"on_call": None}
_lock = threading.Lock()


def fake_raw(text, src, dst):
    with _lock:
        CALLS[text.split(":")[0]] += 1
    cb = HOOK["on_call"]
    if cb:
        cb(text)
    time.sleep(0.02)
    return "[vi] " + text


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            app.update()
        except tk.TclError:
            pass
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def mk_app():
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    CG.install(a)
    a.update_idletasks()
    a.update()
    a.translator.translate_raw = fake_raw
    return a


def job_done(app):
    return not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()


def states(app):
    return tuple(
        str(b.cget("state")) for b in (app.btn_start, app.btn_pause, app.btn_resume, app.btn_stop)
    )


def log_text():
    try:
        with open(LOG_PATH, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def no_private(s):
    home = _isolate.REAL_HOME
    return (
        home not in s
        and TMPHOME not in s
        and "Traceback" not in s
        and "/home/" not in s
        and "\\Users\\" not in s
    )


def tag_calls(tag):
    return {k: v for k, v in CALLS.items() if k.startswith(tag + " ")}


def crash_case(label, tag, install_fault, remove_fault, expect_where="job"):
    """Chay dot 1 PDF 3 trang, loi o trang 2 -> kiem tam dung -> Tiep tuc -> xong."""
    CG._reset_for_tests()
    pdf = os.path.join(WORK, f"book{tag}.pdf")
    make_pdf(pdf, tag)
    a = mk_app()
    a.files = []
    a.add_paths([pdf])
    a._refresh_start_button()
    log0 = len(log_text())
    install_fault()
    try:
        a._start_job()
        ok = pump(a, lambda: job_done(a) and CG._state.get("last") is not None, 90)
        pump(a, lambda: False, 0.5)
    finally:
        remove_fault()
    check(f"{label}: dot dung lai (khong treo) + co bao loi", ok)
    note = CG.notice_text()
    check(
        f"{label}: cau bao 1 dong = guard_crash_job (vi)",
        note == W.ui_text("guard_crash_job", "vi", code=CG.CODE_JOB) and "\n" not in note,
        note,
    )
    check(f"{label}: cau bao khong duong dan / traceback", no_private(note))
    check(
        f"{label}: thanh trang thai mang cau bao",
        a.status_var.get() == note,
        a.status_var.get()[:80],
    )
    plabel = a.progress_label.cget("text")
    check(
        f"{label}: KHONG hien '100%' / 'Xong'",
        "100%" not in plabel and a.t("status_done") not in plabel,
        plabel,
    )
    check(f"{label}: paused_job.json DA LUU", os.path.exists(a._resume_state_path()))
    try:
        with open(a._resume_state_path(), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    check(
        f"{label}: state luu co file + trang da xong",
        pdf in st.get("files", []) and len(st.get("pages", [])) >= 1,
        str(len(st.get("pages", []))),
    )
    check(
        f"{label}: nut: Bat dau bat? Tam dung xam, Tiep tuc BAT",
        states(a)[1] == "disabled" and states(a)[2] == "normal",
        str(states(a)),
    )
    check(
        f"{label}: dong hang doi = 'Tạm dừng'",
        a.queue_row_text(pdf).endswith(a.t("status_file_paused")),
        a.queue_row_text(pdf),
    )
    check(
        f"{label}: dieu khien da mo khoa (khong ket 'dang chay')", not getattr(a, "_locked", True)
    )
    lt = log_text()[log0:]
    check(
        f"{label}: log CRITICAL {CG.CODE_JOB} + traceback day du",
        f"[CRITICAL] [{CG.CODE_JOB}]" in lt and "Traceback (most recent call last)" in lt,
        lt[:120],
    )
    dlg = CG._state.get("dialog")
    has_dlg = dlg is not None and bool(dlg.winfo_exists())
    check(
        f"{label}: the bao hien (khong modal) co nut Tiep tuc + Xem chi tiet",
        has_dlg
        and "resume" in dlg._sd_buttons
        and "details" in dlg._sd_buttons
        and dlg.grab_current() is None,
    )
    if has_dlg:
        dlg._sd_buttons["details"].invoke()
        a.update()
        dw = CG._state.get("details_win")
        dt = getattr(dw, "_sd_text", "")
        check(
            f"{label}: Xem chi tiet: co ma loi + loai loi, khong duong dan",
            CG.CODE_JOB in dt and CG._state["last"]["etype"] in dt and no_private(dt),
            dt[:100],
        )
        if dw is not None:
            dw.destroy()
        n_before = sum(tag_calls(tag).values())
        dlg._sd_buttons["resume"].invoke()
        ok2 = pump(a, lambda: job_done(a) and a.job_thread is None, 90)
        pump(a, lambda: False, 0.4)
        pages = [p for p in a.pages if p.get("source") == pdf]
        check(
            f"{label}: Tiep tuc -> xong 3/3 trang, khong trang loi",
            ok2
            and len(pages) == 3
            and all(p.get("trans") and not p.get("translate_error") for p in pages),
            f"{len(pages)} trang",
        )
        expect = [p.split(":")[0] for p in PARAS[pdf]]
        check(
            f"{label}: moi doan goi dich vu DUNG 1 lan (TM giu phan da dich)",
            all(CALLS[k] == 1 for k in expect),
            str(tag_calls(tag)) + f" truoc_tiep_tuc={n_before}",
        )
        check(
            f"{label}: xong -> paused_job.json da xoa", not os.path.exists(a._resume_state_path())
        )
    a.destroy()
    return True


try:
    _probe = tk.Tk()
    _probe.destroy()
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("co man hinh (chay bang xvfb-run)", False, str(e))

# ---------------------------------------------------------------- I, J (khong can GUI)
print("== I. handler khong bao gio nem loi ==")
CG.install_early()
check(
    "I: sys.excepthook / threading.excepthook da cai",
    sys.excepthook is CG._sys_hook and threading.excepthook is CG._thread_hook,
)
_bad = mock.patch("app.error_codes.log_event", side_effect=OSError("disk full"))
_bad.start()
_raised = None
try:
    try:
        raise ValueError(
            "x " + os.path.join(_isolate.REAL_HOME, "secret.pdf") + r" C:\Users\TestUser\b.pdf"
        )
    except ValueError as e:
        CG._sys_hook(type(e), e, e.__traceback__)

        class _Args:
            exc_type, exc_value, exc_traceback, thread = type(e), e, e.__traceback__, None

        CG._thread_hook(_Args)
        CG._tk_hook(object(), type(e), e, e.__traceback__)
        CG._tk_hook(None, None, None, None)
        CG._thread_hook(None)
        CG.job_crashed(object(), e)
        CG.finish_crashed_job(object())
        info = CG._record(type(e), e, e.__traceback__, "bg")
except BaseException as ex:  # noqa: BLE001
    _raised = ex
_bad.stop()
check(
    "I: log hong + app gia + tham so None -> handler KHONG nem loi", _raised is None, repr(_raised)
)
check(
    "I: an duong dan ca nhan (home, C:\\Users\\TestUser)",
    _isolate.REAL_HOME not in info["msg"]
    and "TestUser" not in info["msg"]
    and "secret.pdf" in info["msg"],
    info["msg"],
)
CG._reset_for_tests()

print("== J. chuoi vi/en/fr ==")
for k in (
    "guard_crash_job",
    "guard_crash_bg_job",
    "guard_crash_idle",
    "guard_title",
    "guard_btn_resume",
    "guard_btn_details",
    "guard_details",
    "instance_busy",
    "instance_forwarded",
):
    tr = W.TEMPLATES[k]
    check(
        f"J: {k} co du vi/en/fr, en/fr khong chu Viet",
        all(tr.get(lg) for lg in ("vi", "en", "fr"))
        and not VI_CH.search(tr["en"])
        and not VI_CH.search(tr["fr"]),
    )
check(
    "J: en 'Resume translation' khop nut that (btn_resume)",
    "Resume translation" in W.ui_text("guard_crash_job", "en", code="E-APP-01"),
)
check(
    "J: ui_text ma sai / thieu tham so -> khong raise",
    W.ui_text("khong_co", "en") == "khong_co" and "{name}" in W.ui_text("guard_where_thread", "fr"),
)

if _has_gui:
    WORK = tempfile.mkdtemp(prefix="sd-guard_", dir=os.environ.get("TMPDIR") or None)
    mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None).start()
    mock.patch.object(CG, "_open_log_folder", lambda: None).start()

    # ------------------------------------------------------------ A. luong dich
    print("== A. loi bat ngo o luong DICH ==")
    _orig_cp = _gui.check_paragraph
    _boomA = {"n": 0}

    def _cp_boom(o, t, src, dst):
        if o.startswith("A page 2 paragraph 2") and _boomA["n"] == 0:
            _boomA["n"] += 1
            raise RuntimeError(
                "loi gia lap trong buoc kiem doan " + os.path.join(_isolate.REAL_HOME, "x.pdf")
            )
        return _orig_cp(o, t, src, dst)

    crash_case(
        "A",
        "A",
        lambda: setattr(_gui, "check_paragraph", _cp_boom),
        lambda: setattr(_gui, "check_paragraph", _orig_cp),
    )
    check("A: loi da tiem dung 1 lan", _boomA["n"] == 1)

    # ------------------------------------------------------------ B. OCR
    print("== B. loi bat ngo o buoc OCR ==")
    _orig_dec = _gui.decide_page_ocr
    _boomB = {"calls": 0, "n": 0}

    def _dec_boom(*a, **k):
        _boomB["calls"] += 1
        if _boomB["calls"] == 2 and _boomB["n"] == 0:
            _boomB["n"] += 1
            raise MemoryError("gia lap het RAM khi quyet dinh OCR")
        return _orig_dec(*a, **k)

    crash_case(
        "B",
        "B",
        lambda: setattr(_gui, "decide_page_ocr", _dec_boom),
        lambda: setattr(_gui, "decide_page_ocr", _orig_dec),
    )
    check("B: loi da tiem dung 1 lan", _boomB["n"] == 1)

    # ------------------------------------------------------------ C. BaseException
    print("== C. luong dich chet vi BaseException (lot qua except Exception) ==")

    class Boom(BaseException):
        pass

    _boomC = {"n": 0}

    def _cp_base(o, t, src, dst):
        if o.startswith("C page 2 paragraph 1") and _boomC["n"] == 0:
            _boomC["n"] += 1
            raise Boom("gia lap loi BaseException")
        return _orig_cp(o, t, src, dst)

    crash_case(
        "C",
        "C",
        lambda: setattr(_gui, "check_paragraph", _cp_base),
        lambda: setattr(_gui, "check_paragraph", _orig_cp),
    )
    check("C: loi da tiem dung 1 lan", _boomC["n"] == 1)

    # ------------------------------------------------------------ D. luong nen khac
    print("== D. loi o luong nen KHAC khi dot dang chay ==")
    CG._reset_for_tests()
    pdfD = os.path.join(WORK, "bookD.pdf")
    make_pdf(pdfD, "D")
    a = mk_app()
    a.files = []
    a.add_paths([pdfD])
    hit, release = threading.Event(), threading.Event()

    def _onD(text):
        if text.startswith("D page 2 paragraph 1") and not hit.is_set():
            hit.set()
            release.wait(10)

    HOOK["on_call"] = _onD
    a._start_job()
    check("D: dot chay toi trang 2", pump(a, hit.is_set, 90))

    def _bg_fail():
        raise KeyError("gia lap loi luong nen")

    th = threading.Thread(target=_bg_fail, name="sachdich-test-bg")
    th.start()
    th.join()
    okp = pump(a, lambda: a._user_pause.is_set(), 10)
    release.set()
    pump(a, lambda: False, 0.8)
    check(
        "D: dot dang chay -> TAM DUNG (cong tam dung, luong dich con song)",
        okp and a.job_thread is not None and a.job_thread.is_alive(),
    )
    check(
        "D: cau bao = guard_crash_bg_job",
        CG.notice_text() == W.ui_text("guard_crash_bg_job", "vi", code=CG.CODE_BG),
        CG.notice_text(),
    )
    check("D: paused_job.json da luu", os.path.exists(a._resume_state_path()))
    check("D: log ERROR/CRITICAL E-APP-02", f"[{CG.CODE_BG}]" in log_text())
    HOOK["on_call"] = None
    dlg = CG._state.get("dialog")
    if dlg is not None and "resume" in dlg._sd_buttons:
        dlg._sd_buttons["resume"].invoke()
    okD = pump(a, lambda: job_done(a) and a.job_thread is None, 90)
    pagesD = [p for p in a.pages if p.get("source") == pdfD]
    check(
        "D: Tiep tuc (tren the) -> xong 3/3, moi doan 1 lan",
        okD
        and len(pagesD) == 3
        and all(p.get("trans") and not p.get("translate_error") for p in pagesD)
        and all(CALLS[p.split(":")[0]] == 1 for p in PARAS[pdfD]),
        str(tag_calls("D")),
    )

    # ------------------------------------------------------------ E. bao loi
    print("== E. bao loi: 60 lan cung 1 loi ==")
    CG._reset_for_tests()
    log0 = len(log_text())

    def _storm():
        raise ZeroDivisionError("bao loi")

    for _i in range(60):
        t = threading.Thread(target=_storm, name="storm")
        t.start()
        t.join()
    pump(a, lambda: False, 1.0)
    lt = log_text()[log0:]
    check("E: chi 1 the bao cho 60 lan", CG._state["notices"] == 1, str(CG._state["notices"]))
    check("E: dem du 60 lan", max(CG._state["sigs"].values() or [0]) == 60, str(CG._state["sigs"]))
    check(
        "E: traceback day du <= 3 lan",
        lt.count("Traceback (most recent call last)") <= 3,
        str(lt.count("Traceback (most recent call last)")),
    )
    check("E: co dong dem 'Loi lap lai'", "Loi lap lai" in lt)
    check(
        "E: khong co dot -> cau bao 'app van chay' (idle)",
        CG.notice_text() == W.ui_text("guard_crash_idle", "vi", code=CG.CODE_BG),
        CG.notice_text(),
    )

    # ------------------------------------------------------------ G. Tk callback
    print("== G. loi callback Tk luc khong co dot ==")
    CG._reset_for_tests()

    def _cb_fail():
        raise TypeError("gia lap loi nut bam")

    a.after(0, _cb_fail)
    pump(a, lambda: CG._state.get("last") is not None, 5)
    check(
        "G: Tk report_callback_exception -> bao (E-APP-03)",
        CG.notice_text() == W.ui_text("guard_crash_idle", "vi", code=CG.CODE_UI),
        CG.notice_text(),
    )
    check("G: app van song (update chay duoc)", pump(a, lambda: True, 1))
    a.destroy()

    # ------------------------------------------------------------ F. loi trong _poll_queue
    print("== F. loi trong _poll_queue giua dot ==")
    CG._reset_for_tests()
    pdfF = os.path.join(WORK, "bookF.pdf")
    make_pdf(pdfF, "F")
    a = mk_app()
    a.files = []
    a.add_paths([pdfF])
    _orig_ubp = a._update_batch_progress
    _boomF = {"n": 0}

    def _ubp_boom(*x, **k):
        if _boomF["n"] == 0 and x and x[0] == 2:
            _boomF["n"] += 1
            raise IndexError("gia lap loi ve tien do")
        return _orig_ubp(*x, **k)

    a._update_batch_progress = _ubp_boom
    hitF, relF = threading.Event(), threading.Event()

    def _onF(text):
        if text.startswith("F page 3 paragraph 1") and not hitF.is_set():
            hitF.set()
            relF.wait(10)

    HOOK["on_call"] = _onF
    a._start_job()
    okF = pump(a, lambda: _boomF["n"] == 1 and a._user_pause.is_set(), 90)
    relF.set()
    check(
        "F: loi trong _poll_queue -> dot TAM DUNG + bao (E-APP-03)",
        okF and CG.notice_text() == W.ui_text("guard_crash_bg_job", "vi", code=CG.CODE_UI),
        CG.notice_text(),
    )
    HOOK["on_call"] = None
    pump(a, lambda: False, 0.6)
    a._resume_job()
    okF2 = pump(a, lambda: job_done(a) and a.job_thread is None, 90)
    pagesF = [p for p in a.pages if p.get("source") == pdfF]
    check(
        "F: vong _poll_queue duoc noi lai -> Tiep tuc -> 'done' duoc xu ly, xong 3/3",
        okF2
        and len(pagesF) == 3
        and all(p.get("trans") and not p.get("translate_error") for p in pagesF),
        f"{len(pagesF)}",
    )
    a.destroy()

    # ------------------------------------------------------------ H. tat app roi mo lai
    print("== H. loi -> tat app -> mo lai -> Tiep tuc ==")
    CG._reset_for_tests()
    pdfH = os.path.join(WORK, "bookH.pdf")
    make_pdf(pdfH, "H")
    a = mk_app()
    a.files = []
    a.add_paths([pdfH])
    _boomH = {"n": 0}

    def _cp_h(o, t, src, dst):
        if o.startswith("H page 2 paragraph 3") and _boomH["n"] == 0:
            _boomH["n"] += 1
            raise RuntimeError("gia lap")
        return _orig_cp(o, t, src, dst)

    _gui.check_paragraph = _cp_h
    a._start_job()
    pump(a, lambda: job_done(a) and a.job_thread is None and CG._state.get("last") is not None, 90)
    _gui.check_paragraph = _orig_cp
    check("H: dot tam dung + state luu", os.path.exists(a._resume_state_path()))
    a.destroy()
    CG._reset_for_tests()
    b = mk_app()
    pump(b, lambda: False, 0.5)
    check(
        "H: mo lai -> file trong hang doi + Tiep tuc bat",
        pdfH in b.files and b._can_resume() and str(b.btn_resume.cget("state")) == "normal",
        str(states(b)),
    )
    b._resume_job()
    okH = pump(b, lambda: job_done(b) and b.job_thread is None, 90)
    pagesH = [p for p in b.pages if p.get("source") == pdfH]
    check(
        "H: Tiep tuc sau khi mo lai -> xong 3/3, moi doan 1 lan",
        okH
        and len(pagesH) == 3
        and all(p.get("trans") and not p.get("translate_error") for p in pagesH)
        and all(CALLS[p.split(":")[0]] == 1 for p in PARAS[pdfH]),
        str(tag_calls("H")),
    )

    # ------------------------------------------------------------ K. xuat PDF loi
    print("== K. xuat PDF giu bo cuc loi ==")
    log0 = len(log_text())
    import app.pdf_translate as _pt

    with mock.patch.object(
        _pt, "translate_pdf_layout", side_effect=RuntimeError("gia lap loi xuat")
    ):
        b._run_layout_export([(pdfH, os.path.join(WORK, "outH.pdf"))])
        okK = pump(b, lambda: b._layout_thread is None or not b._layout_thread.is_alive(), 30)
        pump(b, lambda: False, 0.6)
    lt = log_text()[log0:]
    check(
        "K: luong xuat ket thuc + traceback vao log (khong nuot im)",
        okK and "Traceback (most recent call last)" in lt and "gia lap loi xuat" in lt,
        lt[:120],
    )
    b.destroy()

    # ------------------------------------------------------------ L. loi luc dang luu state
    print("== L. loi + KHONG ghi duoc paused_job.json -> bao that, van Tiep tuc duoc ==")
    CG._reset_for_tests()
    pdfL = os.path.join(WORK, "bookL.pdf")
    make_pdf(pdfL, "L")
    c = mk_app()
    c.files = []
    c.add_paths([pdfL])
    _boomL = {"n": 0}

    def _cp_l(o, t, src, dst):
        if o.startswith("L page 2 paragraph 3") and _boomL["n"] == 0:
            _boomL["n"] += 1
            raise RuntimeError("gia lap")
        return _orig_cp(o, t, src, dst)

    # Thu muc cha la 1 FILE -> makedirs/ghi luon loi (nhu o dia day / bi khoa)
    _blocker = os.path.join(WORK, "blocker_file")
    with open(_blocker, "w") as fh:
        fh.write("x")
    _bad_path = os.path.join(_blocker, "sub", "paused_job.json")
    log0 = len(log_text())
    _gui.check_paragraph = _cp_l
    with mock.patch.object(c, "_resume_state_path", return_value=_bad_path):
        c._start_job()
        okL = pump(
            c,
            lambda: job_done(c) and c.job_thread is None and CG._state.get("last") is not None,
            90,
        )
        pump(c, lambda: False, 0.5)
        _gui.check_paragraph = _orig_cp
        noteL = CG.notice_text()
        check("L: dot dung lai (khong treo)", okL)
        check(
            "L: cau bao = guard_crash_job_unsaved (KHONG noi 'da luu')",
            noteL == W.ui_text("guard_crash_job_unsaved", "vi", code=CG.CODE_JOB)
            and "lưu tiến độ." not in noteL,
            noteL,
        )
        check("L: cau bao khong duong dan / traceback", no_private(noteL))
        check(
            "L: log ghi ro khong luu duoc",
            "Khong ghi duoc paused_job.json" in log_text()[log0:],
        )
        check(
            "L: van Tiep tuc duoc (nut BAT, tien do trong bo nho)",
            str(c.btn_resume.cget("state")) == "normal" and c._resume_state is not None,
            str(states(c)),
        )
        c._resume_job()
        okL2 = pump(c, lambda: job_done(c) and c.job_thread is None, 90)
    pagesL = [p for p in c.pages if p.get("source") == pdfL]
    check(
        "L: Tiep tuc -> xong 3/3, moi doan 1 lan",
        okL2
        and len(pagesL) == 3
        and all(p.get("trans") and not p.get("translate_error") for p in pagesL)
        and all(CALLS[p.split(":")[0]] == 1 for p in PARAS[pdfL]),
        str(tag_calls("L")),
    )

    class _FakeApp:
        def _resume_state_path(self):
            return _bad_path

        def _save_resume_state(self):
            raise MemoryError("gia lap het bo nho khi luu")

    check(
        "L: _save_resume_state NEM loi -> save_state_checked tra False, khong raise",
        CG.save_state_checked(_FakeApp()) is False,
    )
    c.destroy()

finish()
