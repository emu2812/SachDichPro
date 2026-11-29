"""FIXF-P (G3e-M5): PDF CO MAT KHAU trong dot KHONG duoc chan ca dot.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_pdf_password_batch.py
        -> "PASSED n/m". Khong can mang (tripwire socket, Google/offline gia).

GUI App THAT (_start_job/_run_job_inner/_ask_pdf_password that). Dot 2 file, file
KHOA (AES-256) dung TRUOC file thuong trong danh sach:
  PW1 tu dich tiep (khong ai ngoi may): khong mo hop; file thuong xong 9/9; file khoa
      "Cần mật khẩu", giu trong danh sach, Nhat ky + dong ket qua + thong bao T5 noi ro.
  PW2 co hop nhung khong ai tra loi: hop hien SAU khi file thuong xong, bao T5 ngay,
      tu dong sau han (thu nghiem 3 s, that 300 s) -> nhu PW1.
  PW3 nhap dung mat khau -> file khoa dich sau file thuong.
  PW4 bam "Bỏ qua file này" -> nhu truoc (file loi).
Mat khau khong vao Nhat ky / cai dat.
  R  (G3e-m1) thong bao xong khoang trang nhieu file: "... ở 2 file" (vi/en/fr), tieu de noi khoang.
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
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only"}, _f)

from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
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
        return "GG: " + text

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

WORK = tempfile.mkdtemp(prefix="fixe ")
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


ENG = {"online_only": "GG: ", "online_ask_offline": "GG: ", "offline_only": "OFF: "}
SHORT = {"online_only": "1", "online_ask_offline": "2", "offline_only": "3"}
# (so doan Google DICH thanh cong, so doan offline dich) cho 9 doan: 4 doan dau
# theo che do cu, 5 doan sau theo che do moi. (1)<->(2): Google mat mang sau khi
# doi -> (2) + nho "offline" dich offline; (1) cho Google, Google ve sau 3 s.
EXPECT_COUNTS = {("online_only", "online_ask_offline"): (4, 5), ("online_only", "offline_only"): (4, 5),
                 ("online_ask_offline", "online_only"): (9, 0), ("online_ask_offline", "offline_only"): (4, 5),
                 ("offline_only", "online_only"): (5, 4), ("offline_only", "online_ask_offline"): (5, 4)}


def paras_out(app, path):
    pages = sorted([p for p in app.pages if p.get("source") == path], key=lambda p: p.get("page_in_file") or 0)
    out = []
    for p in pages:
        out += [x for x in (p.get("trans") or "").split("\n\n") if x.strip()]
    return pages, out


def badge_ok(app):
    try:
        return str(app._mode_badge.cget("state")) == "normal" and bool(app._mode_badge.winfo_ismapped())
    except Exception:  # noqa: BLE001
        return False


def force_offline_upgrade(app):
    """Ep chay duong nang cap offline -> Google sau dot (khong cho hen gio)."""
    app._cancel_auto_resume()
    app._auto_resume_action = "offline_job"
    app._auto_resume_failures_before = 1
    app.translator._online_possible = lambda: True
    app._auto_resume_tick()
    pump(app, lambda: job_done(app), 90)


# ====================================================================== PW
from app import pdf_password as PP  # noqa: E402

os.environ["SACHDICH_TEST_PW_TIMEOUT"] = "3"  # hop tu het han sau 3 s (that: 300 s)
_orig_tl = G.tk.Toplevel
SHOWN = []


class _Spy(_orig_tl):
    def __init__(self, *aa, **kk):
        super().__init__(*aa, **kk)
        SHOWN.append(self)


G.tk.Toplevel = _Spy


def make_locked(tag, pw="bimat123"):
    path = os.path.join(WORK, f"khoa_{tag}.pdf")
    d = fitz.open()
    pg = d.new_page()
    pg.insert_text((72, 100), f"{tag} locked page text for the password test.", fontsize=11)
    d.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw="chu456")
    d.close()
    return path


def _pw_dialogs():
    out = []
    for t in SHOWN:
        try:
            if t.winfo_exists() and t.title() == G.App.t(_APP[0], "dlg_pw_title"):
                out.append(t)
        except Exception:  # noqa: BLE001
            pass
    return out


_APP = [None]


def run_pw_case(lbl, mode, answer=None):
    """mode: 'unattended' (tu dich tiep) | 'noanswer' (co hop, khong ai bam) |
    'answer' (user nhap dung mat khau) | 'skip' (user bam Bo qua)."""
    PP.forget_all()
    w = WW["w"] = World()
    tag = "Pw" + lbl
    locked = make_locked(tag)
    plain, paras = make_pdf(tag)
    a = mk_app("online_only")
    _APP[0] = a
    notes = []
    _real_notify = a._attn_notify

    def _spy_notify(kind, body=None, title=None):
        notes.append((kind, body or "", title or ""))
        return _real_notify(kind, body, title)

    a._attn_notify = _spy_notify
    SHOWN.clear()
    a.add_paths([locked, plain])  # file KHOA dung TRUOC trong danh sach
    if mode == "unattended":
        a._ar_unattended = True
    t_dialog = {}

    def _watch():
        dl = _pw_dialogs()
        if dl and "t" not in t_dialog:
            t_dialog["t"] = time.time()
            t_dialog["g"] = len(w.google_ok)
            if mode in ("answer", "skip"):
                top = dl[0]
                ents = [c for c in top.winfo_children() if c.winfo_class() == "TEntry"]
                if mode == "answer" and ents:
                    ents[0].insert(0, "bimat123")
                btns = [b for f in top.winfo_children() if f.winfo_class() == "TFrame"
                        for b in f.winfo_children() if b.winfo_class() == "TButton"]
                want = a.t("dlg_pw_open") if mode == "answer" else a.t("dlg_pw_skip")
                for b in btns:
                    if b.cget("text") == want:
                        b.invoke()
                        break
        return False

    def _tick():
        # hop mat khau chay vong wait_window LONG nhau -> theo doi bang after()
        try:
            _watch()
            a.after(100, _tick)
        except Exception:  # noqa: BLE001
            pass

    t0 = time.time()
    a.after(100, _tick)
    a._start_job()
    ok = pump(a, lambda: job_done(a), 90)
    dt = time.time() - t0
    st_locked = a.file_statuses.get(locked)
    st_plain = a.file_statuses.get(plain)
    _, outs = paras_out(a, plain)
    log = a.log_text.get("1.0", "end") if hasattr(a, "log_text") else ""
    check(f"{lbl}: dot xong (khong dung cho vo han)", ok and dt < 60, f"{dt:.1f} s")
    check(f"{lbl}: file THUONG (dung sau trong danh sach) dich xong 9/9 doan",
          st_plain in (G.FILE_STATUS_DONE,) and outs == ["GG: " + p for p in paras], f"{st_plain} {len(outs)}")
    if mode in ("answer", "skip", "noanswer"):
        check(f"{lbl}: hop mat khau hien SAU khi file thuong xong (file khoa xep cuoi dot)",
              "t" in t_dialog and t_dialog.get("g") == 9, str(t_dialog))
    if mode == "unattended":
        check(f"{lbl}: tu dich tiep (khong ai ngoi may) -> KHONG mo hop mat khau", "t" not in t_dialog)
    if mode in ("unattended", "noanswer"):
        check(f"{lbl}: file khoa -> trang thai 'Cần mật khẩu' (giu trong danh sach)",
              st_locked == G.FILE_STATUS_NEED_PASSWORD and locked in a.files, str(st_locked))
        check(f"{lbl}: hang doi hien chu 'Cần mật khẩu'",
              a.t("status_file_need_password") == "Cần mật khẩu")
        check(f"{lbl}: Nhat ky co cau bao ro (ten file + Cần mật khẩu)",
              os.path.basename(locked) in log and "Cần mật khẩu" in log, log[-300:])
        pl = a.progress_label.cget("text")
        check(f"{lbl}: dong ket qua dot KHONG noi 100%, noi ro file can mat khau",
              "100%" not in pl and os.path.basename(locked) in pl and "mật khẩu" in pl, pl)
        a._attn_batch_end([])
        pw_notes = [n for n in notes if n[0] == "password"]
        check(f"{lbl}: thong bao cuoi dot (T5) loai 'password' co ten file",
              pw_notes and os.path.basename(locked) in pw_notes[-1][1]
              and (a._attn().get("last") or ("", ""))[1] == a.t("notify_title_password"),
              f"{notes} last={a._attn().get('last')}")
    if mode == "noanswer":
        check(f"{lbl}: mo hop -> bao Windows ngay (T5 'pwask' co ten file + so phut)",
              any(n[0] == "pwask" and os.path.basename(locked) in n[1] for n in notes), str(notes))
        check(f"{lbl}: hop tu dong sau han (khong con hop mat khau mo)", not _pw_dialogs())
    if mode == "answer":
        _, outs2 = paras_out(a, locked)
        check(f"{lbl}: nhap dung mat khau -> file khoa dich xong sau file thuong",
              a.file_statuses.get(locked) == G.FILE_STATUS_DONE and any(o.startswith("GG: ") for o in outs2),
              f"{a.file_statuses.get(locked)} {outs2[:1]}")
    if mode == "skip":
        check(f"{lbl}: bam 'Bỏ qua file này' -> nhu cu: file loi, khong 'Cần mật khẩu'",
              st_locked == G.FILE_STATUS_TRANSLATE_ERROR, str(st_locked))
    check(f"{lbl}: mat khau KHONG nam trong Nhat ky / settings / paused_job",
          "bimat123" not in log and "bimat123" not in json.dumps(a.settings, ensure_ascii=False, default=str))
    a._cancel_auto_resume()
    a.destroy()


print("== PW1. tu dich tiep (vang nguoi) + PDF khoa dung truoc ==")
run_pw_case("PW1", "unattended")
print("== PW2. co hop nhung khong ai tra loi (het han 3 s thu nghiem) ==")
run_pw_case("PW2", "noanswer")
print("== PW3. user nhap dung mat khau khi toi file ==")
run_pw_case("PW3", "answer")
print("== PW4. user bam Bo qua file nay ==")
run_pw_case("PW4", "skip")


# ====================================================================== M5e (G3f-M5-e)
# Bam Dung khi hop mat khau DANG MO (han 30 s): hop phai dong NGAY (<= 2 s, truoc
# day con mo toi het han), file khoa = "Cần mật khẩu" (khong phai loi dich), dong
# ket qua noi ro file can mat khau va KHONG nhac Google.
def run_pw_stop(lbl):
    PP.forget_all()
    os.environ["SACHDICH_TEST_PW_TIMEOUT"] = "30"
    WW["w"] = World()
    tag = "Pw" + lbl
    plain, paras = make_pdf(tag)
    locked = make_locked(tag)
    locked2 = make_locked(tag + "b")
    a = mk_app("online_only")
    _APP[0] = a
    SHOWN.clear()
    a.add_paths([plain, locked, locked2])
    st = {}

    def _tick():
        try:
            dl = _pw_dialogs()
            if dl and "t" not in st:
                st["t"] = time.time()
                a._stop_job()
            if "t" in st and not dl and "closed" not in st:
                st["closed"] = time.time() - st["t"]
            a.after(50, _tick)
        except Exception:  # noqa: BLE001
            pass

    a.after(100, _tick)
    a._start_job()
    ok = pump(a, lambda: job_done(a) and "t" in st, 60)
    pump(a, lambda: "closed" in st, 5)
    check(f"{lbl}: hop mat khau hien roi user bam Dung", "t" in st)
    check(f"{lbl}: hop mat khau DONG ngay sau Dung (<= 2 s)", st.get("closed") is not None and st["closed"] <= 2.0,
          str(st))
    check(f"{lbl}: dot dung nhanh (khong cho het han hop 30 s)", ok and time.time() - st.get("t", 0) < 20)
    check(f"{lbl}: khong con hop mat khau mo / khong grab treo", not _pw_dialogs())
    stl = a.file_statuses.get(locked)
    check(f"{lbl}: file khoa dang hoi = 'Cần mật khẩu' (khong phai translate_error)",
          stl == G.FILE_STATUS_NEED_PASSWORD, str(stl))
    check(f"{lbl}: file khoa thu 2 chua toi = chua xong (khong loi)",
          a.file_statuses.get(locked2) not in (G.FILE_STATUS_TRANSLATE_ERROR, G.FILE_STATUS_DONE),
          str(a.file_statuses.get(locked2)))
    pl = a.progress_label.cget("text")
    check(f"{lbl}: dong ket qua noi ro file can mat khau, KHONG nhac Google",
          os.path.basename(locked) in pl and "mật khẩu" in pl and "Google" not in pl, pl)
    log = a.log_text.get("1.0", "end")
    check(f"{lbl}: Nhat ky co cau 'dung khi cho mat khau' (ten file)",
          a.t("log_pw_stopped", name=os.path.basename(locked)) in log, log[-300:])
    check(f"{lbl}: file thuong dich xong", a.file_statuses.get(plain) == G.FILE_STATUS_DONE)
    os.environ["SACHDICH_TEST_PW_TIMEOUT"] = "3"
    a._cancel_auto_resume()
    a.destroy()


print("== PW5. bam Dung khi hop mat khau dang mo (G3f-M5-e) ==")
run_pw_stop("PW5")


# ====================================================================== m-n (G3f-m-n)
# Dot co file can mat khau VA file loi / con phan chua dich: thong bao cuoi dot
# gop ca hai (khong return som "Các file khác đã xong").
class _FakeAttn:
    def __init__(self, lang, batch, pw):
        self.lang, self.sent = lang, []
        self._attn_batch, self._attn_pw, self._attn_range = batch, pw, None

    def t(self, key, **kw):
        return i18n.get(self.lang, key, **kw)

    def _attn_notify(self, kind, body=None, title=None):
        self.sent.append((kind, body))
        return True


for _lg in ("vi", "en", "fr"):
    for _pw in (["/x/khoa_A.pdf"], ["/x/khoa_A.pdf", "/x/khoa_B.pdf"]):
        _fa = _FakeAttn(_lg, (3, 5, 1, 1), list(_pw))
        G.App._attn_batch_end(_fa, [])
        _k, _b = _fa.sent[0]
        _base = i18n.STRINGS[_lg]["notify_body_password" if len(_pw) == 1 else "notify_body_password_n"]
        check(f"m-n [{_lg}] {len(_pw)} file mat khau + 2 file loi/chua xong -> 1 thong bao gop",
              len(_fa.sent) == 1 and _k == "password" and "khoa_A.pdf" in _b and "2" in _b
              and _b != _base.format(n=len(_pw), name="khoa_A.pdf"), _b)
    _fa = _FakeAttn(_lg, (5, 5, 0, 0), ["/x/khoa_A.pdf"])
    G.App._attn_batch_end(_fa, [])
    check(f"m-n [{_lg}] chi file mat khau (cac file khac xong) -> giu cau cu",
          _fa.sent[0][1] == i18n.get(_lg, "notify_body_password", n=1, name="khoa_A.pdf"), _fa.sent[0][1])
for _k in ("notify_body_password_partial", "notify_body_password_partial_n", "log_pw_stopped", "stopped_pw"):
    check(f"I: {_k} du vi/en/fr, khac nhau",
          all(i18n.STRINGS[L].get(_k) for L in ("vi", "en", "fr"))
          and len({i18n.STRINGS[L][_k] for L in ("vi", "en", "fr")}) == 3)
    _v = i18n.STRINGS["vi"][_k]
    check(f"I: vi {_k} co dau, dung 'ứng dụng' khong 'app'",
          "mật khẩu" in _v and " app" not in _v and "App" not in _v, _v)
check("I: vi notify_body_password_partial khong noi 'Các file khác đã xong'",
      "Các file khác đã xong" not in i18n.STRINGS["vi"]["notify_body_password_partial"]
      and "ứng dụng" in i18n.STRINGS["vi"]["notify_body_password_partial"])
G.tk.Toplevel = _orig_tl
# i18n: khoa moi du vi/en/fr, vi co dau
for _k in ("status_file_need_password", "log_pw_need", "dlg_pw_timeout_note", "notify_title_password",
           "notify_body_password", "notify_body_password_n", "notify_title_pwask", "notify_body_pwask",
           "batch_pw_note", "notify_body_range_done_many", "notify_title_range_done"):
    check(f"I: {_k} du vi/en/fr, khac nhau",
          all(i18n.STRINGS[L].get(_k) for L in ("vi", "en", "fr"))
          and len({i18n.STRINGS[L][_k] for L in ("vi", "en", "fr")}) == 3)
check("I: vi 'Cần mật khẩu' co dau, khong chu 'app'",
      i18n.STRINGS["vi"]["status_file_need_password"] == "Cần mật khẩu"
      and " app" not in i18n.STRINGS["vi"]["log_pw_need"] + i18n.STRINGS["vi"]["notify_body_password"])

# ====================================================================== R (G3e-m1)
# Goi THAT gui.App._attn_batch_end: dot theo khoang trang 1 file / 2 file, 3 ngon ngu.


class _FakeRange:
    def __init__(self, lang, files):
        self.lang, self._files, self.sent = lang, files, []
        self._attn_batch, self._attn_range = (2, 2, 0, 0), "x"

    def t(self, k, **kw):
        return i18n.get(self.lang, k, **kw)

    def _range_limited_files(self):
        return self._files

    def _attn_notify(self, kind, body=None, title=None):
        self.sent.append((kind, title or self.t("notify_title_" + kind), body))
        return True


for _lg, _word in (("vi", "2 file"), ("en", "2 files"), ("fr", "2 fichiers")):
    _f2 = _FakeRange(_lg, [("a.pdf", None, 10, {1}), ("b.pdf", None, 10, {1, 2})])
    G.App._attn_batch_end(_f2, [])
    _k, _t, _b = _f2.sent[0]
    check(f"R [{_lg}] khoang trang 2 file -> noi ro '{_word}', khong '(2)'", _word in _b and "(2)" not in _b, _b)
    check(f"R [{_lg}] tieu de thong bao noi ro khoang trang", _t == i18n.STRINGS[_lg]["notify_title_range_done"]
          and _t != i18n.STRINGS[_lg]["notify_title_done"], _t)
    _f1 = _FakeRange(_lg, [("a.pdf", None, 10, {1, 2, 3})])
    G.App._attn_batch_end(_f1, [])
    check(f"R [{_lg}] khoang trang 1 file -> van ghi khoang trang", "2" in _f1.sent[0][2] and "4" in _f1.sent[0][2],
          _f1.sent[0][2])

check("Z: 0 ket noi mang that (tripwire socket)", not NET_CALLS, str(NET_CALLS[:3]))
for _p in _PATCHES:
    _p.stop()
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
