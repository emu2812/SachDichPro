"""1.6.8.2 V1682-FIXC5 (UNDERSTAND §18-L5a/L5b): loi MAJOR tim thay o dot chay lai C5 2026-12-09.

Che do (2) "Online, hoi offline khi Google loi" + chinh sach N3 da nho "Dich offline ngay":
  - dot C5 cu: 0/5 file ra (2 lan ngoi het 600 s trong 1 lan doc trinh duyet doi xac minh + doan offline
    bi cong chat luong tu choi -> dem loi), 0 nang cap cho, trang thai cuoi "Dang cho ban dich tu Google".
  - sua: (1) lan cho xac minh cua so Google bi cat NGAY khi chinh sach offline da nho (khong doi 600 s);
    (2) ban dich offline tho bi cong tu choi (E-TR-04) van duoc giao (giu tu chua dich, to vang "Can soat",
    dang ky nang cap Google) - chi loi that su (thieu goi, loi cung, khong co ban tho) moi dem loi.

  C1 (2)+offline nho + FakeBlockedWorker (nhu c5l2.pyw): lan doc trinh duyet gap trang xac minh -> ket thuc
     trong vai giay (khong 600 s), doan dich offline, KHONG danh dau 'de sau'.
  C2 Chi online: lan cho xac minh KHONG bi cat (cho theo thiet ke, §17-L4).
  C3 chinh sach Hoi / Cho: lan cho xac minh KHONG bi cat.
  C4 ban dich offline tho bi cong tu choi -> doan DUOC GIAO (khong loi): last_was_offline + last_needs_review,
     offline_count/review_count +1, khong vao TM vinh vien, goi lai lan 2 tra lai ban tho (nho tu choi, mo hinh 1 lan).
  C4b khong co ban tho / thieu goi / loi cung -> van dem loi nhu cu.
  C4c chinh sach Hoi, hoac dang nang cap offline -> ban tho KHONG duoc tra (giu hanh vi cu; cong
     _online_decision duoc patch de tach khoi hop cho N3 - hop cho doi user, FL1/FL2 da kiem).
  C5 dang nang cap doan offline (_upgrading_offline): lan cho xac minh KHONG bi cat (pha 2 can cho user tick).
  C6 GUI THAT (nhu test_v1682_offline_final): dot hybrid day du (2 PDF + 1 anh) -> ca 3 file ra (PDF + Word),
     doan 'kilo' giao ban tho + to vang, failed_paras = 0, co nang cap cho, khong file '(2)', 1 dot duy nhat.
  C7 harness live/pc/c5l2.pyw: pha 1 ghi + hien bang tieng Viet "khong co cua so Google that, khong can tick".

Chay: [xvfb-run -a] python tests/test_v1682_fixc5.py -> "PASSED n/m".  SD_SRC=<cay cu (srcH)> -> FAIL (C1 treo
het 25 s, C4 doan loi, C6 thieu file). Khong mang that, khong Google/Lens that.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi", "first_guide_shown": True,
               "tesseract_path": _TESS, "translate_mode": "online_ask_offline",
               "offline_fallback_policy": "offline"}, _f)

from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import translator as T  # noqa: E402
from app.error_codes import AllProvidersBlocked, VerificationDeferredError  # noqa: E402

passed, failed = [], []
NET_CALLS = []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


def base_settings(mode="online_ask_offline", pol="offline"):
    return {"translate_mode": mode, "offline_fallback_policy": pol, "online_only": mode == "online_only",
            "offline_only": mode == "offline_only", "medical_glossary": False, "tm_enabled": True,
            "src_lang": "en", "dst_lang": "vi", "specialty": "general"}


def make_tr(mode="online_ask_offline", pol="offline"):
    return T.Translator(base_settings(mode, pol), tm=T.TranslationMemory(db_path=":memory:"))


# ---- FakeBlockedWorker (ban sao cua live/pc/c5l2.pyw: worker gia giong worker that khi Google hien trang
# xac minh va KHONG ai tick; day la CHAN GIA - khong co cua so Google that, khong can tick) ----
FAKE_URL = "https://translate.google.com/?harness=forced-block-phase1"


class FakeBlockedWorker:
    def __init__(self, on_verification_needed=None, **kw):
        self.on_verification_needed = on_verification_needed
        self._cancel = threading.Event()
        self.persist = False
        self.attached = False
        self.reopened_after_user_close = False
        self.last_human_step_kind = "captcha"

    def start(self):
        return True

    def is_open(self):
        return True

    def show(self, timeout=30.0):
        return True

    def page_state(self, timeout=3.0):
        return "verification"

    def cancel(self):
        self._cancel.set()

    def close(self):
        self._cancel.set()

    def shutdown(self):
        self._cancel.set()

    def translate(self, text, src, dst, timeout=600.0, wait_timeout=None, network_wait=None):
        self._cancel.clear()
        if self.on_verification_needed:
            try:
                self.on_verification_needed(FAKE_URL)
            except Exception:
                pass
        if self._cancel.wait(float(timeout)):
            raise VerificationDeferredError()
        raise T.GoogleBrowserTimeoutError("Het thoi gian cho Google")


# ---- bo dich offline gia (qua om._translate_checked that, de nho tu choi + dem lan chay mo hinh) ----
MODEL_CALLS = []


def fake_checked_clean(text, src, dst, terms, allow_download, *a, **k):
    MODEL_CALLS.append(text)
    OM._note_tried("VinAI")
    OM._LAST.engine = "vinai"
    return "VI: " + text


def fake_checked_qa(text, src, dst, terms, allow_download, *a, **k):
    MODEL_CALLS.append(text)
    OM._note_tried("VinAI")
    OM._LAST.engine = "vinai"
    if "infection" in text:
        out = "nhiễm trùng" if text.strip() == "infection" else \
            "Hệ miễn dịch bảo vệ cơ thể chống lại infection."
        raise OM.OfflineQualityError(
            "Bản dịch offline không đạt kiểm tra chất lượng (còn chữ chưa dịch: infection) - không dùng bản này",
            problems=["còn chữ chưa dịch: infection"], output=out)
    return "VI: " + text


def fake_google_blocked(text, *a, **k):
    raise ConnectionError("khong duoc goi Google o test nay")


def c2_c3_c5():
    # C2: Chi online -> lan cho xac minh KHONG bi cat (cho theo thiet ke).
    tr = make_tr("online_only")
    check("C2 Chi online: verification_abort_reason() = None (van cho tick 600 s)",
          tr.online_policy.verification_abort_reason() is None
          and tr.online_policy.effective() == "wait",
          tr.online_policy.effective())
    # C3: chinh sach Hoi / Cho -> KHONG cat.
    for pol in ("ask", "wait"):
        tr = make_tr("online_ask_offline", pol)
        check(f"C3 chinh sach '{pol}': verification_abort_reason() = None (van cho)",
              tr.online_policy.verification_abort_reason() is None, tr.online_policy.effective())
    # C5: dang nang cap doan offline -> KHONG cat (pha 2 can cho user tick de nang cap).
    tr = make_tr("online_ask_offline", "offline")
    tr._upgrading_offline = True
    check("C5 dang nang cap offline: verification_abort_reason() = None (cho tick de nang cap)",
          tr.online_policy.verification_abort_reason() is None)
    tr._upgrading_offline = False
    check("C5 het nang cap: verification_abort_reason() = 'offline' (cat cho)",
          tr.online_policy.verification_abort_reason() == "offline")
    # Lua chon trong phien van giu hanh vi cu.
    tr.online_policy.session_choice = "offline"
    check("C5 lua chon trong phien 'offline': verification_abort_reason() = 'offline'",
          tr.online_policy.verification_abort_reason() == "offline")
    # abort_reason() toan cuc KHONG doi (chi nho offline khong cat cac lan cho khac, vd mat mang).
    tr2 = make_tr("online_ask_offline", "offline")
    check("C5 abort_reason() cu van None voi chinh sach nho (chi rieng cho xac minh moi cat)",
          tr2.online_policy.abort_reason() is None)


def c1():
    tr = make_tr("online_ask_offline", "offline")
    tr.browser_client_factory = FakeBlockedWorker
    box = {}

    def _run():
        try:
            box["out"] = tr.translate_paragraph("Antibodies protect the body from infection.",
                                                "en", "vi", specialty="general")
        except Exception as e:  # noqa: BLE001
            box["err"] = e

    with patch.object(T, "_google_translate", side_effect=fake_google_blocked), \
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
            patch.object(OM, "libraries_available", lambda: True), \
            patch.object(OM, "_translate_checked", fake_checked_clean), \
            patch.object(GB.GOOGLE_PACE, "GAP", 0.0):
        MODEL_CALLS.clear()
        th = threading.Thread(target=_run, daemon=True)
        t0 = time.time()
        th.start()
        th.join(25)
        el = time.time() - t0
    check("C1 (2)+offline nho + trang xac minh gia: lan doc ket thuc < 25 s (cu: treo 600 s)",
          not th.is_alive(), f"van chay sau 25 s (elapsed={el:.1f})")
    check(f"C1 doan dich offline thay vi treo (het {el:.1f} s)",
          box.get("out", "").startswith("VI:") and tr.last_provider == "argos"
          and tr.last_was_offline, (box, tr.last_provider))
    check("C1 KHONG danh dau 'de sau' (duong nang cap con thu Google)",
          not getattr(tr, "verification_deferred", False))
    check("C1 Google bi chan trong bo nho cho dot nay (khong mo lai cho xac minh)",
          tr.browser_block.is_blocked("google"))


def c4():
    para = "The immune system protects the body against infection."
    raw = "Hệ miễn dịch bảo vệ cơ thể chống lại infection."
    tr = make_tr("online_ask_offline", "offline")
    tr.cooldown.mark_blocked("google", retry_after=600)  # Google chan san: di thang offline, khong mang
    with patch.object(T, "_google_translate", side_effect=fake_google_blocked), \
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
            patch.object(T.Translator, "_use_browser", lambda self: False), \
            patch.object(OM, "libraries_available", lambda: True), \
            patch.object(OM, "_translate_checked", fake_checked_qa), \
            patch.object(GB.GOOGLE_PACE, "GAP", 0.0):
        MODEL_CALLS.clear()
        oc0, rc0 = getattr(tr, "offline_count", 0), getattr(tr, "review_count", 0)
        out = tr.translate_paragraph(para, "en", "vi", specialty="general")
        check("C4 ban tho bi cong tu choi -> doan DUOC GIAO (ban tho, giu tu chua dich)",
              out == raw, repr(out))
        check("C4 last_was_offline + last_needs_review (to vang 'Cần soát')",
              tr.last_was_offline and tr.last_needs_review,
              (tr.last_was_offline, tr.last_needs_review))
        check("C4 offline_count +1, review_count +1 (dang ky nang cap + co vang)",
              getattr(tr, "offline_count", 0) == oc0 + 1 and getattr(tr, "review_count", 0) == rc0 + 1,
              (getattr(tr, "offline_count", 0) - oc0, getattr(tr, "review_count", 0) - rc0))
        check("C4 ban tho KHONG vao TM vinh vien (phien sau phai qua lai cong chat luong)",
              tr.tm.get(para, "en", "vi", "general", None, False, "argos") is None
              and tr.tm.get(para, "en", "vi", "general", None, False, None) is None)
        check("C4 mo hinh chay 1 lan cho doan bi tu choi", len(MODEL_CALLS) == 1, MODEL_CALLS)
        # Luot xuat goi lai: tra lai ban tho NHANH (nho tu choi), co vang danh lai.
        rc1 = getattr(tr, "review_count", 0)
        out2 = tr.translate_paragraph(para, "en", "vi", specialty="general")
        check("C4 goi lai (luot xuat): tra lai ban tho, co vang danh lai",
              out2 == raw and getattr(tr, "review_count", 0) == rc1 + 1, (repr(out2), rc1))
        check("C4 goi lai: mo hinh KHONG chay lai (nho tu choi)", len(MODEL_CALLS) == 1, MODEL_CALLS)
        # Tu don: ban tho tra ve nhung KHONG luu TM tu.
        w = tr.translate_word("infection", "en", "vi")
        check("C4 translate_word: tra ban tho, khong luu TM tu",
              w == "nhiễm trùng" and tr.tm.get("w:infection", "en", "vi") is None, repr(w))
    # C4b: khong co ban tho / thieu goi / loi cung -> van dem loi nhu cu.
    for tag, text, mk in (
            ("khong ban tho", "No raw here NORAW today.", "noraw"),
            ("loi cung", "Hard error HARDERR today.", "hard"),
            ("thieu goi", "Missing pack NOMODEL today.", "nomodel")):
        tr = make_tr("online_ask_offline", "offline")
        tr.cooldown.mark_blocked("google", retry_after=600)

        def _bad_checked(text2, src, dst, terms, allow_download, *a, **k):
            OM._note_tried("VinAI")
            if "NORAW" in text2:
                raise OM.OfflineQualityError("khong dat", problems=["x"], output=None)
            if "HARDERR" in text2:
                raise RuntimeError("bo dich loi cung")
            raise OM.OfflineUnavailableError("thieu bo")

        with patch.object(T, "_google_translate", side_effect=fake_google_blocked), \
                patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
                patch.object(T.Translator, "_use_browser", lambda self: False), \
                patch.object(OM, "libraries_available", lambda: True), \
                patch.object(OM, "_translate_checked", _bad_checked):
            try:
                tr.translate_paragraph(text, "en", "vi", specialty="general")
                got = "khong loi"
            except AllProvidersBlocked:
                got = "AllProvidersBlocked"
            except Exception as e:  # noqa: BLE001
                got = type(e).__name__
        check(f"C4b {tag}: van dem loi (AllProvidersBlocked)", got == "AllProvidersBlocked", got)
    # C4c: chinh sach Hoi -> ban tho KHONG duoc tra; dang nang cap -> cung vay.
    # (Patch _online_decision -> None de tach RIENG cong translate_raw khoi
    # hop cho N3 - hop cho doi user tra loi, FL1/FL2 da kiem; o day chi can
    # biet cong tra ban tho co mo khi chinh sach khong phai offline hay khong.)
    for tag, setup in (("chinh sach Hoi", lambda t: None),
                       ("dang nang cap", lambda t: setattr(t, "_upgrading_offline", True))):
        tr = make_tr("online_ask_offline", "ask" if tag == "chinh sach Hoi" else "offline")
        tr.cooldown.mark_blocked("google", retry_after=600)
        setup(tr)
        with patch.object(T, "_google_translate", side_effect=fake_google_blocked), \
                patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
                patch.object(T.Translator, "_use_browser", lambda self: False), \
                patch.object(T.Translator, "_online_decision", lambda *a, **k: None), \
                patch.object(OM, "libraries_available", lambda: True), \
                patch.object(OM, "_translate_checked", fake_checked_qa):
            try:
                tr.translate_paragraph(para, "en", "vi", specialty="general")
                got, qa = "khong loi", False
            except AllProvidersBlocked as e:
                got, qa = "AllProvidersBlocked", bool(getattr(e, "offline_qa_only", False))
            except Exception as e:  # noqa: BLE001
                got, qa = type(e).__name__, False
        check(f"C4c {tag}: ban tho KHONG tra (giu hanh vi cu)", got == "AllProvidersBlocked", got)


def c7():
    _here = os.path.dirname(os.path.abspath(__file__))
    _cands = [os.environ.get("C5L2_HARNESS") or ""] + [
        os.path.normpath(os.path.join(_here, *([".."] * k), "live", "pc", "c5l2.pyw")) for k in (2, 3, 4)]
    hp = next((c for c in _cands if c and os.path.exists(c)), _cands[1])  # cay o v1682/<tree> hoac v1682/<lan>/<tree>
    if not os.path.exists(hp):
        check("C7 harness c5l2.pyw ton tai (de kiem tra loi dan pha 1)", False, hp)
        return
    src = open(hp, encoding="utf-8").read()
    check("C7 harness pha 1 noi ro 'khong co cua so Google that, khong can tick' (tieng Viet)",
          "không có cửa sổ Google thật" in src and "không cần tick" in src)
    m = re.search(r'_P1_NOTE = "([^"]+)"', src)
    check("C7 dong trang thai pha 1 ngan (<= 70 ky tu)", bool(m) and len(m.group(1)) <= 70,
          m.group(1) if m else "khong tim thay _P1_NOTE")
    check("C7 thong bao pha 1 duoc hien truoc khi bat dau dot",
          "app.after(0, _p1_notice)" in src and src.index("app.after(0, _p1_notice)")
          < src.index("app.after(0, app._start_job)"))


# ---- C6: dot hybrid day du tren GUI THAT (cau truc nhu test_v1682_offline_final) ----
def _blocks_text(path, pg):
    d = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip().replace("\n", " ") for b in d[pg].get_text("blocks") if b[4].strip())
    finally:
        d.close()


def _yellow_under(path, pg, needle):
    d = fitz.open(path)
    try:
        page = d[pg]
        rects = page.search_for(needle)
        if not rects:
            return False, "khong thay chu"
        ys = []
        for dr in page.get_drawings():
            f = dr.get("fill")
            if f and len(f) >= 3 and f[0] >= 0.85 and f[1] >= 0.85 and f[2] <= 0.45:
                ys.append(dr["rect"])
        for r in rects:
            if any(fitz.Rect(y).intersects(r) for y in ys):
                return True, ""
        return False, f"{len(ys)} hinh vang, khong de len chu"
    finally:
        d.close()


NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]


def _make_pdf(work, tag, bad=False):
    path = os.path.join(work, f"{tag}.pdf")
    d = fitz.open()
    for pg in range(2):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(3):
            w = NAMES[pg * 3 + k]
            if bad and pg == 1 and k == 1:
                w = "kilo"
            page.insert_textbox(fitz.Rect(72, y, 520, y + 40),
                                f"{tag} {w} the weather is pleasant in the old garden today.", fontsize=11,
                                fontname="helv")
            y += 120
    d.save(path)
    d.close()
    return path


def _pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def _job_done(app):
    return not (app.job_thread and app.job_thread.is_alive()) and app.job_queue.empty()


def _idle(app):
    lt = getattr(app, "_layout_thread", None)
    return _job_done(app) and not (lt is not None and lt.is_alive())


def _kilo_checked(text, src, dst, terms, allow_download, *a, **k):
    OM._note_tried("VinAI")
    OM._LAST.engine = "vinai"
    if "kilo" in text:
        raw = (text.replace("the weather is pleasant", "thời tiết dễ chịu")
               .replace("in the old garden today", "trong khu vườn cũ hôm nay"))
        raise OM.OfflineQualityError(
            "Bản dịch offline không đạt kiểm tra chất lượng (còn chữ chưa dịch: kilo) - không dùng bản này",
            problems=["còn chữ chưa dịch: kilo"], output=raw)
    return "OFF: " + text


def c6():
    work = tempfile.mkdtemp(prefix="fixc5_")
    IMG_TEXT = "CImg alpha the weather is pleasant.\n\nCImg bravo the weather is pleasant."

    def _fake_ocr(img, src, opts, tess=None, *a, **k):
        return {"text": IMG_TEXT, "avg_conf": 95.0, "warnings": [], "low_conf_words": [],
                "engine": "gia", "columns": 1, "prep": {"steps": []},
                "blocks": [{"text": p, "words": [{"text": w, "conf": 95} for w in p.split()]}
                           for p in IMG_TEXT.split("\n\n")]}

    G.pdf_page_text = _blocks_text
    G.ocr_page = _fake_ocr
    G.load_image = lambda p, *a, **k: Image.new("RGB", (50, 50), "white")
    START_N = [0]
    _orig_start = G.App._start_job

    def _count_start(self, *a, **k):
        START_N[0] += 1
        return _orig_start(self, *a, **k)

    _oti = T.Translator.__init__
    TRS = []

    def _ti(self, *a, **k):
        _oti(self, *a, **k)
        TRS.append(self)
        self.browser_client_factory = FakeBlockedWorker

    def _askyesno(title, *a, **k):
        # Chi hop "thieu Tesseract" moi tra Co (PDF chu + OCR gia khong can
        # Tesseract that); cac hop khac giu False nhu offline_final.
        if "Tesseract" in str(title) or any("Tesseract" in str(x) for x in a):
            return True
        return False

    patches = [
        patch.object(T, "_google_translate", side_effect=fake_google_blocked),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T.Translator, "__init__", _ti),
        patch.object(OM, "libraries_available", lambda: True),
        patch.object(OM, "_translate_checked", _kilo_checked),
        patch.object(OP, "MIN_PROBE_GAP", 1.0),
        patch.object(OP, "NETWORK_PROBE_GAP", 1.0),
        patch.object(GB.GOOGLE_PACE, "GAP", 0.0),
        patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
        patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
        patch.object(G.messagebox, "askyesno", _askyesno),
        patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
        patch.object(G.App, "_auto_resume_delay_s", lambda self: 12),
        patch.object(G.App, "_start_job", _count_start),
        patch.object(G, "open_path", lambda p: True),
        patch.object(socket.socket, "connect", _net_trip),
        patch.object(socket, "create_connection", _net_trip),
        patch.object(socket, "getaddrinfo", _net_trip),
    ]
    for _p in patches:
        _p.start()
    a = None
    try:
        a = G.App()
        a.layout_var.set(True)
        a.update()
        a.settings.update({"translate_delay": 0, "medical_glossary": False, "specialty": "general",
                           "src_lang": "en", "dst_lang": "vi", "out_format_pdf": "pdf_word"})
        config.apply_translate_mode(a.settings, "online_ask_offline")
        a.settings["offline_fallback_policy"] = "offline"
        config.save_settings(a.settings)
        a.translator.settings = a.settings
        a._refresh_mode_badge()
        a._ms_missing_for_job = lambda: []
        a.files = []
        fa = _make_pdf(work, "A_ok")
        fb = _make_pdf(work, "B_bad", bad=True)
        fc = os.path.join(work, "C_img.png")
        Image.new("RGB", (400, 300), "white").save(fc)
        a.add_paths([fa, fb, fc])
        a._start_job()
        _pump(a, lambda: _job_done(a), 120)
        _pump(a, lambda: _idle(a) and all(any(f.startswith(x) for f in os.listdir(work))
                                           for x in ("A_ok-vi", "B_bad-vi", "C_img-vi")), 120)
        o1 = sorted(f for f in os.listdir(work) if "-vi" in f)
        if not o1:
            # Chan doan khi dot khong ra file: in trang thai + nhat ky + trang/file de biet dot chet o dau
            # (hop loi da bi patch tat nen loi chi con trong log/pages).
            print("DBG C6 status:", a.status_var.get(), flush=True)
            try:
                print("DBG C6 log tail:", a.log_text.get("1.0", "end")[-3000:], flush=True)
            except Exception as e:  # noqa: BLE001
                print("DBG C6 log err", e, flush=True)
            print("DBG C6 pages:", getattr(a, "pages", None), "files:", getattr(a, "files", None),
                  "statuses:", getattr(a, "file_statuses", None), "job_alive:",
                  bool(a.job_thread and a.job_thread.is_alive()), "trs:", len(TRS), flush=True)
            try:
                print("DBG C6 tr last_failure:", getattr(a.translator, "last_failure", None), flush=True)
            except Exception as e:  # noqa: BLE001
                print("DBG C6 tr err", e, flush=True)
        check("C6 het dot: A (khong loi) co file dich", any(f.startswith("A_ok-vi") for f in o1), o1)
        check("C6 het dot: anh C co file dich", any(f.startswith("C_img-vi") for f in o1), o1)
        check("C6 het dot: B (co doan tho bi cong tu choi) co ca PDF + Word, khong file '(2)'",
              any(f == "B_bad-vi.pdf" for f in o1) and any(f == "B_bad-vi.docx" for f in o1)
              and not any("(2)" in f for f in o1), o1)
        check("C6 tong so dot = 1 (khong thu lai, khong chay lai)", START_N[0] == 1, START_N[0])
        bp = os.path.join(work, "B_bad-vi.pdf")
        if os.path.exists(bp):
            t2 = _blocks_text(bp, 1)
            check("C6 B trang 2: doan 'kilo' giao BAN THO (thoi tiet de chiu), khong giu nguyen cau goc",
                  "thời tiết dễ chịu" in t2 and "B_bad kilo the weather is pleasant" not in t2, t2[:300])
            ok, why = _yellow_under(bp, 1, "kilo")
            check("C6 B trang 2: doan ban tho TO VANG dac (chu 'kilo' con giu nguyen)", ok, why)
            t1 = _blocks_text(bp, 0)
            check("C6 B trang 1: cac doan khac da dich (OFF:)", t1.count("OFF:") >= 3, t1[:300])
        pages_b = [p for p in getattr(a, "pages", []) if p.get("source") == fb]
        check("C6 B: failed_paras = 0 (khong doan nao dem loi)",
              bool(pages_b) and all((p.get("failed_paras") or 0) == 0 for p in pages_b),
              [(p.get("page_in_file"), p.get("failed_paras")) for p in pages_b])
        check("C6 B: khong con trang thai 'loi dich'",
              a.file_statuses.get(fb) != G.FILE_STATUS_TRANSLATE_ERROR, a.file_statuses.get(fb))
        try:
            pend = a.translator.pending_offline_upgrades()
        except Exception as e:  # noqa: BLE001
            pend = f"loi {e}"
        check("C6 co nang cap offline cho (doan tho cho Google dich lai)",
              isinstance(pend, list) and len(pend) >= 1, pend if not isinstance(pend, list) else len(pend))
        _pump(a, lambda: False, 1.0)
        # Che do (2) + co doan offline cho nang cap -> app hen 'offline_job'
        # (nang cap cac doan tho khi Google tro lai, xem gui.py _schedule_offline_upgrade);
        # day la co che nang cap, KHONG phai dich lai ca dot ('job').
        check("C6 khong hen dich lai ca dot (chi hen nang cap offline 'offline_job')",
              getattr(a, "_auto_resume_action", None) in (None, "offline_job"),
              getattr(a, "_auto_resume_action", None))
    finally:
        for _p in patches:
            try:
                _p.stop()
            except Exception:  # noqa: BLE001
                pass
        if a is not None:
            try:
                a._cancel_auto_resume()
            except Exception:  # noqa: BLE001
                pass
            try:
                a.destroy()
            except Exception:  # noqa: BLE001
                pass


def main():
    for nm, fn in (("C2/C3/C5", c2_c3_c5), ("C1", c1), ("C4", c4), ("C7", c7), ("C6", c6)):
        print("==", nm, flush=True)
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(nm + " (loi chay)", False, repr(e))
    check("C0 khong co ket noi mang that", not [x for x in NET_CALLS if not str(x).startswith(("127.", "('127."))],
          NET_CALLS[:3])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
