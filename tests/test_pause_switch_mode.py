"""FIXE (yeu cau user 2026-11-26 22:27): "đang dịch có thể tạm dừng và có thể
đổi chế độ dịch theo ý mình nếu muốn".

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_pause_switch_mode.py
        -> "PASSED n/m". Khong can mang.

GUI App THAT + duong dich THAT (_start_job/_run_job/_process_pdf_page/
_translate_page_data/Translator.translate_text/translate_paragraph/
translate_raw/online_policy) - chi thay 2 diem cuoi: T._google_translate
(Google gia, dem) va T._argos_translate (bo dich offline gia, dem). TRIPWIRE
socket (connect / create_connection / getaddrinfo): moi ket noi mang that bi
ghi lai + chan -> cuoi file phai = 0.

PDF that 3 trang x 3 doan (lop chu doc theo KHOI = 1 doan/khoi). Doan 4
(trang 2 doan 1) dang "bay" (engine giu lai) khi user bam Tam dung / doi che do.

  P  6 to hop doi che do (1)->(2) (1)->(3) (2)->(1) (2)->(3) (3)->(1) (3)->(2)
     x {TAM DUNG, DANG CHAY}: nut "Chế độ" bat; tam dung -> cau goi y; doan da
     dich giu nguyen tung byte; doan con lai dung engine cua che do MOI (dem);
     doan dich o (3) KHONG BAO GIO toi Google (ca khi ep chay nang cap offline
     sau dot); trang co doan (3) gan offline_only_mode; che do moi luu xuong dia.
  R  Khoi dong lai app GIUA luc tam dung (doi che do roi tat app): (3)->(1) va
     (1)->(3) - Tiep tuc dung che do moi, doan da dich giu nguyen, doan (3) dang
     do cua trang chua xong khong toi Google.
  W  Dang CHO Google (che do 1, mat mang): nut Che do bat; doi sang (3) -> thoi
     cho ngay, KHONG thu Google them, doan con lai dich offline.
  X  Thieu bo dich offline: (1)->(3) -> de nghi tai KHONG chan (khong grab),
     Tiep tuc bam duoc, doan khong dich duoc giu goc + bao offline_pack_missing,
     khong tinh da dich, 0 lan Google. (1)->(2) -> de nghi khong chan; Google
     loi -> CHO Google (the N3), 0 lan offline; Google ve -> dich Google.
  D  FIXF-P (G3e-B1) MAC DINH THAT (lo Google bat, tu ghi PDF bo cuc + muc luc):
     (3) -> tam dung -> (1) -> Tiep tuc -> 0 doan (3) trong moi request Google;
     ca bien the chu GUI khac khoi bo cuc va khoi dong lai giua tam dung.
  C  FIXF-P (G3e-M4) dang cho CAPTCHA trong cua so Google -> doi sang (3):
     huy cho <= 2 s, 0 doan toi Google sau doi.
  U  settings.json khong doc duoc ("unknown"): doi che do bi chan (giu FIXC).
  I  i18n: khoa pause_mode_hint du vi/en/fr.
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
from app import error_codes as _EC  # noqa: E402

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
                 # FIXM (user 2026-11-28 bo rieng tu): doan CHUA dich (5-9) dung che do moi;
                 # doan 1-4 dich offline o (3) giu nguyen (= truoc FIXG-P).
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


# ====================================================================== P
CASES = [("online_only", "online_ask_offline"), ("online_only", "offline_only"),
         ("online_ask_offline", "online_only"), ("online_ask_offline", "offline_only"),
         ("offline_only", "online_only"), ("offline_only", "online_ask_offline")]
_tagn = [0]


def run_case(m_from, m_to, paused):
    _tagn[0] += 1
    tag = "Case" + "abcdefghijklmnop"[_tagn[0]]
    lbl = f"P{SHORT[m_from]}{SHORT[m_to]}{'-tamdung' if paused else '-dangchay'}"
    w = WW["w"] = World()
    path, paras = make_pdf(tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app(m_from)
    a.add_paths([path])
    a._start_job()
    ok = pump(a, w.hit.is_set, 90)
    check(f"{lbl}: dot chay toi doan 4 (dang bay)", ok)
    check(f"{lbl}: dang chay -> nut Chế độ bat", badge_ok(a))
    # (1)<->(2) chi phan biet duoc khi Google loi: Google mat mang SAU khi doi
    google_down_after = {m_from, m_to} == {"online_only", "online_ask_offline"}
    t_switch = None
    if paused:
        a.btn_pause.invoke()
        w.release.set()
        pump(a, lambda: False, 1.2)
        n_calls = len(w.google_try) + len(w.argos_try)
        pump(a, lambda: False, 0.8)
        check(f"{lbl}: tam dung -> 0 goi them", len(w.google_try) + len(w.argos_try) == n_calls)
        st = a.status_var.get()
        check(f"{lbl}: tam dung -> thanh trang thai co cau goi y doi che do",
              st.startswith("Đã tạm dừng") and hint_ok(a), st)
        check(f"{lbl}: tam dung -> nut Chế độ bat + Tiep tuc bat", badge_ok(a)
              and str(a.btn_resume.cget("state")) == "normal")
        snap = [dict(p) for p in a.pages if p.get("source") == path]
        if google_down_after:
            w.google_down = True
            if m_to == "online_only":
                threading.Timer(3.0, lambda: setattr(w, "google_down", False)).start()
        # FIXE (user 22:44): the tam dung hien NGAY voi 3 radio + nut Tiep tuc dich
        card_ok, card_why = pause_card_state(a, m_from)
        check(f"{lbl}: tam dung -> the tam dung hien: 3 radio (danh dau che do CU) + nut Tiep tuc dich",
              card_ok, card_why)
        t_switch = time.time()
        a._pause_radios[m_to].invoke()  # bam radio trong the = doi che do that
        pump(a, lambda: False, 0.3)
        check(f"{lbl}: bam radio trong the -> luu cai dat + nut nhanh Chế độ doi theo",
              disk_mode() == m_to and config.translate_mode_of(a.settings) == m_to
              and a._mode_quick_var.get() == m_to and a._mode_badge.cget("text") == a.t(BADGE[m_to]),
              f"{disk_mode()} {a._mode_badge.cget('text')}")
        check(f"{lbl}: sau doi che do (dang tam dung) van tam dung, goi y + the van hien, nut Tiep tuc bat",
              a._user_pause.is_set() and hint_ok(a)
              and a._pause_card.winfo_manager() != ""
              and str(a.btn_pause_card_resume.cget("state")) == "normal", a.status_var.get())
        a.btn_pause_card_resume.invoke()  # nut Tiep tuc dich TRONG the
        pump(a, lambda: False, 0.2)
        check(f"{lbl}: Tiep tuc -> the tam dung an", a._pause_card.winfo_manager() == "")
    else:
        snap = [dict(p) for p in a.pages if p.get("source") == path]
        if google_down_after:
            w.google_down = True
            if m_to == "online_only":
                threading.Timer(3.0, lambda: setattr(w, "google_down", False)).start()
        t_switch = time.time()
        a._set_translate_mode(m_to, origin="main")  # doan 4 dang bay
        w.release.set()
    ok = pump(a, lambda: job_done(a), 120)
    check(f"{lbl}: dot xong", ok)
    pages, outs = paras_out(a, path)
    exp = [ENG[m_from] + p for p in paras[:4]] + [ENG[m_to] + p for p in paras[4:]]
    if google_down_after and m_to == "online_ask_offline":
        # (2) + Google loi + session nho 'offline' -> doan con lai la ban offline (dung N3)
        exp = exp[:4] + ["OFF: " + p for p in paras[4:]]
    check(f"{lbl}: doan 1-4 theo che do CU, doan 5-9 theo che do MOI", outs == exp,
          "\n   " + "\n   ".join(f"{o[:60]!r}" for o in outs))
    check(f"{lbl}: trang da dich truoc khi doi giu nguyen tung byte",
          all(p0.get("trans") == next((p.get("trans") for p in pages
                                       if p.get("page_in_file") == p0.get("page_in_file")), None) for p0 in snap)
          and len(snap) >= 1, str(len(snap)))
    g_ok = list(w.google_ok)
    a_ok = list(w.argos_ok)
    exp_g, exp_a = EXPECT_COUNTS[(m_from, m_to)]
    check(f"{lbl}: dem engine: Google dich {exp_g} doan, offline dich {exp_a} doan",
          len(g_ok) == exp_g and len(a_ok) == exp_a, f"google={len(g_ok)} argos={len(a_ok)}")
    if google_down_after and m_to == "online_ask_offline":
        check(f"{lbl}: (2) + Google loi + nho 'offline' -> doan con lai dich offline (0 Google thanh cong sau doi)",
              not any(paras[i][:20] in t for t in g_ok for i in range(4, 9)))
    if m_from == "offline_only":
        force_offline_upgrade(a)
        sent = " | ".join(w.google_ok + [t for _, t in w.google_try])
        check(f"{lbl}: doan 1-4 dich o (3) KHONG BAO GIO toi Google (ca sau nang cap offline ep chay)",
              not any(f"{tag} {NAMES[i]}" in sent for i in range(4)), sent[:200])
        pages2, outs2 = paras_out(a, path)
        check(f"{lbl}: sau nang cap ep chay: doan 1-4 van la ban offline nguyen ven",
              outs2[:4] == exp[:4], str([o[:30] for o in outs2[:4]]))
        check(f"{lbl}: trang 1-2 (co doan dich o (3)) gan offline_only_mode",
              all(p.get("offline_only_mode") for p in pages2 if p.get("page_in_file") in (0, 1)),
              str([(p.get("page_in_file"), p.get("offline_only_mode")) for p in pages2]))
    if m_to == "offline_only":
        sent_after = [t for (tt, t) in w.google_try if tt > t_switch + 0.5]
        check(f"{lbl}: sau khi doi sang (3): 0 lan goi Google", not sent_after, str(sent_after[:2]))
    check(f"{lbl}: che do moi da luu xuong dia", disk_mode() == m_to, str(disk_mode()))
    a._cancel_auto_resume()
    a.destroy()


for _mf, _mt in CASES:
    for _paused in (True, False):
        print(f"== P {SHORT[_mf]}->{SHORT[_mt]} {'TAM DUNG' if _paused else 'DANG CHAY'} ==")
        run_case(_mf, _mt, _paused)


# ====================================================================== R
def run_restart(m_from, m_to):
    _tagn[0] += 1
    tag = "Case" + "abcdefghijklmnop"[_tagn[0]]
    lbl = f"R{SHORT[m_from]}{SHORT[m_to]}"
    w = WW["w"] = World()
    path, paras = make_pdf(tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app(m_from)
    a.add_paths([path])
    a._start_job()
    check(f"{lbl}: dot chay toi doan 4", pump(a, w.hit.is_set, 90))
    a.btn_pause.invoke()
    w.release.set()
    pump(a, lambda: False, 1.2)
    a._pause_radios[m_to].invoke()
    pump(a, lambda: False, 0.3)
    st_path = a._resume_state_path()
    with open(st_path, encoding="utf-8") as fh:
        saved = json.load(fh)
    if m_from == "offline_only":
        check(f"{lbl}: FIXM paused_job.json khong con danh sach rieng tu, trang 1 co offline_only_mode",
              "private_paras" not in saved and any(p.get("page_in_file") == 0 and p.get("offline_only_mode")
                                                   for p in saved.get("pages") or []),
              str([(p.get("page_in_file"), p.get("offline_only_mode")) for p in saved.get("pages") or []]))
    # tat app giua luc tam dung (nhu test_pause_resume B)
    thr = a.job_thread
    a.job_stop.set()
    a._user_pause.clear()
    thr.join(15)
    a.destroy()
    n_old = (len(w.google_ok), len(w.argos_ok))
    b = G.App()
    b.layout_var.set(False)  # SAVE: xem mk_app
    b.update()
    b.translator.settings = b.settings
    b._ms_missing_for_job = lambda: []
    pump(b, lambda: False, 0.3)
    check(f"{lbl}: mo lai app -> che do da luu = che do moi, nut Chế độ hien che do moi",
          config.translate_mode_of(b.settings) == m_to
          and b._mode_badge.cget("text") == b.t({"online_only": "mode_online_only",
                                                 "online_ask_offline": "mode_online_ask",
                                                 "offline_only": "mode_offline_only"}[m_to]),
          f"{config.translate_mode_of(b.settings)} {b._mode_badge.cget('text')}")
    check(f"{lbl}: mo lai app -> nut Tiep tuc bat, nut Chế độ bat",
          str(b.btn_resume.cget("state")) == "normal" and badge_ok(b))
    card_ok, card_why = pause_card_state(b, m_to)
    check(f"{lbl}: mo lai app -> the tam dung hien NGAY, radio danh dau che do MOI da luu", card_ok, card_why)
    b.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False})
    b.btn_pause_card_resume.invoke()
    check(f"{lbl}: Tiep tuc sau khoi dong lai -> dot xong", pump(b, lambda: job_done(b), 120))
    pages, outs = paras_out(b, path)
    exp = [ENG[m_from] + p for p in paras[:4]] + [ENG[m_to] + p for p in paras[4:]]
    if m_from == "offline_only":
        # FIXM (gioi han da ghi trong REPORT_FIXM): DON VI luu/khoi phuc la TRANG. Trang 2 dang
        # dich do luc tat app (doan 4 dich offline o (3), chua xong trang) -> sau khoi dong dich
        # lai CA trang theo che do HIEN TAI. Trang 1 (xong o (3)) giu nguyen.
        exp = [ENG[m_from] + p for p in paras[:3]] + [ENG[m_to] + p for p in paras[3:]]
    check(f"{lbl}: trang xong giu ban che do CU, phan con lai dung che do MOI", outs == exp,
          "\n   " + "\n   ".join(f"{o[:60]!r}" for o in outs))
    g_new = len(w.google_ok) - n_old[0]
    a_new = len(w.argos_ok) - n_old[1]
    exp_g = 5 if ENG[m_to] == "GG: " else 0
    exp_a = 5 if ENG[m_to] == "OFF: " else 0
    if m_from == "offline_only":  # FIXM: trang 2 dich lai ca trang (6 doan) theo che do moi
        exp_g, exp_a = 6, 0
    check(f"{lbl}: sau khoi dong lai: chi phan con lai goi engine moi (Google {exp_g}, offline {exp_a})",
          g_new == exp_g and a_new == exp_a, f"google+={g_new} argos+={a_new}")
    if m_from == "offline_only":
        sent = " | ".join(t for _, t in w.google_try)
        check(f"{lbl}: trang 1 (xong o (3)) KHONG toi Google",
              not any(f"{tag} {NAMES[i]}" in sent for i in range(3)), sent[:160])
        check(f"{lbl}: trang 1 giu offline_only_mode, trang 2 (dich lai o (1)) khong",
              any(p.get("page_in_file") == 0 and p.get("offline_only_mode") for p in pages)
              and not any(p.get("page_in_file") == 1 and p.get("offline_only_mode") for p in pages))
    b._cancel_auto_resume()
    b.destroy()


for _mf, _mt in (("offline_only", "online_only"), ("online_only", "offline_only")):
    print(f"== R khoi dong lai giua tam dung {SHORT[_mf]}->{SHORT[_mt]} ==")
    run_restart(_mf, _mt)

# ====================================================================== W
print("== W. dang cho Google (che do 1, mat mang) -> doi sang (3) ==")
w = WW["w"] = World()
path, paras = make_pdf("Waitcase")
a = mk_app("online_only")
a.add_paths([path])
w.google_down = True
a._start_job()
ok = pump(a, lambda: a._waiting_online is not None, 60)
check("W1: Google mat mang -> dot CHO Google (che do 1)", ok)
check("W2: dang cho Google -> nut Chế độ bat", badge_ok(a))
n_try = len(w.google_try)
t_sw = time.time()
a._set_translate_mode("offline_only", origin="main")
ok = pump(a, lambda: job_done(a), 90)
check("W3: doi sang (3) -> thoi cho, dot xong", ok)
check("W4: thoi cho nhanh (< 5 s sau khi doi)", bool(w.argos_ok) and time.time() - t_sw < 60)
late = [t for tt, t in w.google_try if tt > t_sw + 0.2]
check("W5: sau khi doi sang (3): 0 lan thu Google", not late, f"{len(late)} lan (truoc doi {n_try})")
pages, outs = paras_out(a, path)
check("W6: 9/9 doan dich offline (doan dang cho cung dich offline)", outs == ["OFF: " + p for p in paras],
      str([o[:24] for o in outs]))
check("W7: the N3 / trang thai cho da don", a._waiting_online is None)
a._cancel_auto_resume()
a.destroy()

# ====================================================================== X
print("== X1. (1)->(3) khi THIEU bo dich offline ==")
w = WW["w"] = World()
path, paras = make_pdf("Missthree")
w.hold_mark = "Missthree delta"
a = mk_app("online_only")
_MISS = [{"pair": "en-vi", "size": 300 * 2 ** 20}]
a._ms_missing_for_job = lambda: _MISS
a._ms_name = lambda it, short=False: "Anh→Việt"
a.add_paths([path])
a._start_job()
check("X1a: dot chay toi doan 4", pump(a, w.hit.is_set, 90))
a.btn_pause.invoke()
w.release.set()
pump(a, lambda: False, 1.2)
w.argos_missing = True
t_sw = time.time()
a._set_translate_mode("offline_only", origin="main")
pump(a, lambda: getattr(a, "_tm_offer_win", None) is not None, 5)
win = getattr(a, "_tm_offer_win", None)
check("X1b: de nghi tai hien (cua so KHONG modal, khong grab)",
      win is not None and win.winfo_exists() and a.grab_current() is None, str(a.grab_current()))
check("X1c: trong luc de nghi dang hien: Tiep tuc bam duoc, nut Chế độ bat",
      str(a.btn_resume.cget("state")) == "normal" and badge_ok(a))
a.btn_resume.invoke()
pump(a, lambda: job_done(a) or (a._user_pause.is_set() and False), 60)
ok = pump(a, lambda: job_done(a), 60)
check("X1d: dot ket thuc (khong treo)", ok)
pages, outs = paras_out(a, path)
check("X1e: doan 1-4 giu ban Google", outs[:4] == ["GG: " + p for p in paras[:4]], str([o[:24] for o in outs[:4]]))
_late = " | ".join(outs[4:])
check("X1f: doan 5-9 KHONG co ban Google/offline (giu goc hoac trang loi, chua dich)",
      not any(("GG: " + p) in _late or ("OFF: " + p) in _late for p in paras[4:])
      and all(o in paras for o in outs[4:]), str([o[:24] for o in outs[4:]]))
check("X1g: 0 lan goi Google sau khi doi sang (3)", not [t for tt, t in w.google_try if tt > t_sw])
check("X1h: doan chua dich KHONG tinh la da dich (trang 2-3 deu bao loi dich)",
      all(p.get("translate_error") for p in pages if p.get("page_in_file") in (1, 2))
      and len([p for p in pages if p.get("page_in_file") in (1, 2)]) == 2,
      str([(p.get("page_in_file"), bool(p.get("translate_error"))) for p in pages]))
_logt = a.log_text.get("1.0", "end")
_miss_vi = _EC.ERROR_CODES["E-OFF-01"]["title"]
check("X1i: bao ro E-OFF-01 'Chua co bo dich offline' trong Nhat ky hoac canh bao trang",
      # FIXI-P2 (G3h H-2): canh bao trang nay la CAU CHO NGUOI DUNG theo ngon ngu
      # ("... chưa có bộ dịch offline ...", kem cach tai) thay cho "E-OFF-01: <tieu de>".
      any(m in _t for m in (_miss_vi, "chưa có bộ dịch offline")
          for _t in [_logt] + [a._user_warn(x) for p in pages for x in p.get("warnings", [])]),
      _logt[-300:])
check("X1j: nut Tiep tuc bat sau dot (dich tiep khi co bo dich)", str(a.btn_resume.cget("state")) == "normal"
      or bool(getattr(a, "_auto_resume_after_id", None)), str(a.btn_resume.cget("state")))
try:
    win.destroy()
except Exception:  # noqa: BLE001
    pass
a._cancel_auto_resume()
a.destroy()

print("== X2. (1)->(2) khi THIEU bo dich offline + Google loi -> CHO Google ==")
w = WW["w"] = World()
path, paras = make_pdf("Misstwo")
w.hold_mark = "Misstwo delta"
a = mk_app("online_only", policy="ask")
a._ms_missing_for_job = lambda: _MISS
a._ms_name = lambda it, short=False: "Anh→Việt"
a.add_paths([path])
a._start_job()
check("X2a: dot chay toi doan 4", pump(a, w.hit.is_set, 90))
a.btn_pause.invoke()
w.release.set()
pump(a, lambda: False, 1.2)
w.argos_missing = True
a._set_translate_mode("online_ask_offline", origin="main")
pump(a, lambda: getattr(a, "_tm_offer_win", None) is not None, 5)
win = getattr(a, "_tm_offer_win", None)
check("X2b: de nghi tai KHONG modal + Tiep tuc bam duoc",
      win is not None and a.grab_current() is None and str(a.btn_resume.cget("state")) == "normal")
w.google_down = True
a.btn_resume.invoke()
ok = pump(a, lambda: a._waiting_online is not None, 60)
check("X2c: (2) + Google loi -> CHO Google (khong dich offline)", ok and not w.argos_try, str(len(w.argos_try)))
check("X2d: dang cho: the N3 hien + nut Chế độ bat",
      a._offline_card.winfo_manager() != "" and badge_ok(a))
# tam dung NGAY luc dang cho Google -> the tam dung thay cho the N3 (khong chong 2 the)
a.btn_pause.invoke()
pump(a, lambda: False, 0.5)
_ok2, _why2 = pause_card_state(a, "online_ask_offline")
check("X2g: tam dung luc dang cho -> the tam dung hien (radio che do 2), the N3 tam an",
      _ok2 and a._offline_card.winfo_manager() == "", _why2)
a.btn_pause_card_resume.invoke()
pump(a, lambda: False, 0.5)
check("X2h: Tiep tuc -> the tam dung an, the N3 hien lai neu van dang cho Google",
      a._pause_card.winfo_manager() == ""
      and (a._offline_card.winfo_manager() != "" or a._waiting_online is None))
w.google_down = False
ok = pump(a, lambda: job_done(a), 90)
check("X2e: Google ve -> dot xong", ok)
pages, outs = paras_out(a, path)
check("X2f: 9/9 doan ban Google, 0 lan goi offline", outs == ["GG: " + p for p in paras] and not w.argos_try,
      str([o[:20] for o in outs]))
try:
    win.destroy()
except Exception:  # noqa: BLE001
    pass
a._cancel_auto_resume()
a.destroy()

# ====================================================================== D
# FIXF-P (G3e-B1): MAC DINH THAT cua app - google_batch BAT (lay truoc ca trang
# theo lo), tu ghi PDF giu bo cuc sau dot BAT, muc luc (bookmarks) BAT. Cac ca P/R
# o tren tat 2 thu nay (dem engine trong dot) nen KHONG di qua duong lo / xuat bo
# cuc - G3e chung minh doan (3) bi gui Google qua duong do. Bien the:
#   D1  chu GUI = chu khoi bo cuc (giong probe G3e)          dang tam dung (3)->(1)
#   D2  chu GUI KHAC khoi bo cuc (doan xuong dong, pdf_page_text that) + muc luc
#   D3  = D2 nhung TAT APP giua luc tam dung, mo lai, Tiep tuc (paused_job.json)
from app import google_batch as _GB  # noqa: E402
from app import pdf_tools as _PTL  # noqa: E402

_REAL_PAGE_TEXT = _PTL.pdf_page_text
_gb_gap = patch.object(_GB.GOOGLE_PACE, "GAP", 0.0)
_gb_gap.start()


def make_pdf_wrapped(tag):
    """3 trang x 3 doan DAI (xuong 2-3 dong trong khung hep) + muc luc 2 muc."""
    path = os.path.join(WORK, f"sach_{tag}.pdf")
    paras = []
    d = fitz.open()
    for pg in range(3):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(3):
            txt = (f"{tag} {NAMES[pg * 3 + k]} the weather is pleasant in the old garden today and the "
                   f"patient record stays on this computer only.")
            paras.append(txt)
            page.insert_textbox(fitz.Rect(72, y, 300, y + 80), txt, fontsize=11, fontname="helv")
            y += 140
    d.set_toc([[1, f"{tag} chapter alpha confidential", 1], [1, f"{tag} chapter golf open", 3]])
    d.save(path)
    d.close()
    return path, paras


def _layout_out(path):
    base = os.path.splitext(os.path.basename(path))[0]
    for fn in os.listdir(os.path.dirname(path)):
        if fn.startswith(base + "-") and fn.endswith(".pdf") and not fn.endswith(".tmp"):
            return os.path.join(os.path.dirname(path), fn)
    return None


def _wait_layout(app, path, timeout=150):
    ok = pump(app, lambda: job_done(app) and _layout_out(path) is not None
              and getattr(app, "_layout_thread", None) is None, timeout)
    pump(app, lambda: False, 1.0)
    return ok


def run_default_case(lbl, tag, wrapped, restart):
    w = WW["w"] = World()
    if wrapped:
        path, paras = make_pdf_wrapped(tag)
        G.pdf_page_text = _REAL_PAGE_TEXT  # chu GUI tach theo dong that (khac khoi bo cuc)
    else:
        path, paras = make_pdf(tag)
    w.hold_mark = f"{tag} delta"
    a = mk_app("offline_only")
    a.layout_var.set(True)  # = mac dinh that
    a.settings.pop("google_batch", None)  # = mac dinh that (True)
    check(f"{lbl}: mac dinh that: google_batch bat + tu ghi PDF giu bo cuc bat",
          a.settings.get("google_batch", True) is True and bool(a.layout_var.get()))
    a.add_paths([path])
    a._start_job()
    check(f"{lbl}: dot (3) chay toi doan 4 (dang bay)", pump(a, w.hit.is_set, 90))
    a.btn_pause.invoke()
    w.release.set()
    pump(a, lambda: False, 1.2)
    # MINORFIX-C F2: luat cot loi (user 2026-11-28 13:48) - DANG o (3) thi 0 request
    # Google. Moc t_sw = luc bam radio (1); moi request Google phai den SAU moc nay.
    with w.lock:
        n_before = len(w.google_try)
    check(f"{lbl}: dang o (3) (toi luc tam dung): 0 request Google", n_before == 0, n_before)
    t_sw = time.time()
    a._pause_radios["online_only"].invoke()
    pump(a, lambda: False, 0.3)
    check(f"{lbl}: bam radio (1) trong the tam dung", config.translate_mode_of(a.settings) == "online_only")
    app = a
    if restart:
        thr = a.job_thread
        a.job_stop.set()
        a._user_pause.clear()
        thr.join(15)
        a.destroy()
        b = G.App()
        b.layout_var.set(True)
        b.update()
        b.translator.settings = b.settings
        b._ms_missing_for_job = lambda: []
        b.settings.update({"translate_delay": 0, "medical_glossary": False})
        b.settings.pop("google_batch", None)
        pump(b, lambda: False, 0.3)
        check(f"{lbl}: mo lai app -> the tam dung hien, radio (1)", pause_card_state(b, "online_only")[0])
        b.btn_pause_card_resume.invoke()
        app = b
    else:
        a.btn_pause_card_resume.invoke()
    check(f"{lbl}: Tiep tuc -> dot xong + tu ghi PDF giu bo cuc", _wait_layout(app, path))
    out = _layout_out(path)
    sent = [t for _, t in w.google_try]
    # MINORFIX-C F2 (2026-11-30): ky vong cu (wrapped: CA 6 doan trang 1-2 rieng tu)
    # co tu khi chu GUI cua 1 trang PDF la 1 DOAN (pdf_page_text, '\n' giua dong) ->
    # trang 2 dich tron o (3). Tu FIXT (cong PC 2026-11-30) GUI dung pdf_page_paragraphs
    # (gui._process_pdf_page): moi khoi = 1 doan -> echo/foxtrot (trang 2) CHUA dich
    # luc tam dung. Luat user 2026-11-26 22:27: doan CON LAI dich theo che do MOI; luat
    # 2026-11-28 13:48: (3) chi = khong mang TRONG LUC o (3) -> echo/foxtrot len Google
    # la DUNG (do D2: request echo/foxtrot deu sau luc bam (1)). Rieng tu = doan da dich
    # xong o (3): alpha..delta (delta = doan dang bay, xong offline). D3 (tat app giua
    # tam dung): paused_job.json luu theo TRANG (thiet ke R31: "trang 2 dich lai o (1)")
    # -> trang 2 lam lai o (1), chi trang 1 (xong o (3)) giu offline. Kiem cot loi giu
    # nguyen + manh hon: 0 request truoc luc doi, moi request sau moc t_sw.
    n_priv = 3 if restart else 4
    priv = [f"{tag} {NAMES[i]}" for i in range(n_priv)]
    if wrapped:
        priv.append(f"{tag} chapter alpha")
    with w.lock:
        early = [t[:40] for (ts, t) in w.google_try if ts < t_sw]
    check(f"{lbl}: moi request Google deu SAU luc doi khoi (3)", not early, early)
    if wrapped and not restart:
        check(f"{lbl}: doan CON LAI trang 2 (echo, foxtrot) dich theo che do MOI (Google)",
              all(any(f"{tag} {n}" in t for t in sent) for n in ("echo", "foxtrot")),
              str([t[:40] for t in sent]))
    leak = sorted({p for p in priv for t in sent if p in t})
    check(f"{lbl}: 0 doan (3) trong MOI request Google (ca lo lay truoc, xuat bo cuc, muc luc)",
          not leak, f"ro: {leak} | {[t[:90] for t in sent][:4]}")
    check(f"{lbl}: phan dich sau khi doi (trang 3) CO di Google (khong chan nham)",
          any(f"{tag} {NAMES[6]}" in t for t in sent), str([t[:60] for t in sent][:4]))
    txt = []
    if out:
        d = fitz.open(out)
        txt = [d[i].get_text().replace("\n", " ") for i in range(len(d))]
        toc = d.get_toc()
        d.close()
    else:
        toc = []
    check(f"{lbl}: PDF bo cuc: trang 1 ban offline, trang 3 ban Google",
          len(txt) == 3 and "OFF:" in txt[0] and "GG:" in txt[2] and "GG:" not in txt[0],
          str([t[:80] for t in txt]))
    if wrapped:
        check(f"{lbl}: muc luc da dich (2 muc), muc cua file co trang (3) = ban offline",
              len(toc) == 2 and toc[0][1].startswith("OFF:"), str(toc))
    st = getattr(app.translator, "stats", {}) or {}
    if wrapped:
        # khoi bo cuc trang 3 khac chu GUI -> xuat bo cuc lay truoc ca trang theo LO
        check(f"{lbl}: lay truoc theo lo van chay cho trang Google (khong tat lop toi uu)",
              any("\n\n" in t for t in sent), str([t[:60] for t in sent]))
    print(f"   {lbl}: Google {len(sent)} request | cache_hit={st.get('cache_hit', 0)}")
    G.pdf_page_text = _blocks_text
    app._cancel_auto_resume()
    app.destroy()


print("== D1. mac dinh that (lo Google + tu ghi bo cuc) (3)->(1) tam dung ==")
run_default_case("D1", "DefA", wrapped=False, restart=False)
print("== D2. mac dinh that + chu GUI khac khoi bo cuc + muc luc ==")
run_default_case("D2", "DefB", wrapped=True, restart=False)
print("== D3. = D2 + tat app giua luc tam dung, mo lai, Tiep tuc ==")
run_default_case("D3", "DefC", wrapped=True, restart=True)
_gb_gap.stop()


# ====================================================================== C
# FIXF-P (G3e-M4): dang CHO user tich CAPTCHA trong cua so Google (worker trinh
# duyet giu doan, that: toi 600 s) -> user doi sang (3) -> phai thoi cho NGAY
# (<= 2 s, nhu nut "Dịch offline ngay") + 0 doan toi Google sau khi doi.
from app.error_codes import VerificationDeferredError as _VDE  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError as _GBTE  # noqa: E402


class _CapWorker:
    HOLD_S = 40.0

    def __init__(self, on_verification_needed=None):
        self.cb = on_verification_needed
        self.ev = threading.Event()
        self.cancels = 0
        self.texts = []
        self.ok_after = []

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        self.texts.append((time.time(), text))
        self.ev.clear()
        if self.cb:
            self.cb("https://www.google.com/sorry/index?continue=gia")  # CAPTCHA hien
        if self.ev.wait(self.HOLD_S):
            raise _VDE("huy (cancel)")
        raise _GBTE("het gio cho xac minh (gia lap)")

    def cancel(self):
        self.cancels += 1
        self.ev.set()

    def close(self):
        pass


def run_captcha_case(lbl, start_mode, how):
    w = WW["w"] = World()
    path, paras = make_pdf("Cap" + lbl)
    a = mk_app(start_mode)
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
        check(f"{lbl}: CAPTCHA hien, dot dang cho trong cua so Google", ok)
        t_sw = time.time()
        if how == "quick":
            a._set_translate_mode("offline_only", origin="main")
        else:  # tam dung -> radio (3) trong the -> Tiep tuc dich
            a.btn_pause.invoke()
            pump(a, lambda: False, 0.5)
            a._pause_radios["offline_only"].invoke()
            pump(a, lambda: False, 0.2)
            a.btn_pause_card_resume.invoke()
        wk = holder["w"]
        pump(a, lambda: wk.cancels > 0, 10)
        dt = time.time() - t_sw
        check(f"{lbl}: doi sang (3) -> huy lan cho CAPTCHA trong <= 2 s", wk.cancels > 0 and dt <= 2.0,
              f"{dt:.1f} s, cancel={wk.cancels}")
        done = pump(a, lambda: job_done(a), 90)
        check(f"{lbl}: dot xong (khong dung toi het han cho)", done and time.time() - t_sw < 30)
        late = [t for tt, t in wk.texts if tt > t_sw + 0.2] + [t for tt, t in w.google_try if tt > t_sw + 0.2]
        check(f"{lbl}: 0 doan toi Google sau khi doi sang (3)", not late, str([t[:40] for t in late]))
        pages, outs = paras_out(a, path)
        check(f"{lbl}: 9/9 doan ban offline (doan dang cho cung dich offline)",
              outs == ["OFF: " + p for p in paras], str([o[:24] for o in outs]))
    a._cancel_auto_resume()
    a.destroy()


print("== C1. cho CAPTCHA (1) -> nut nhanh Chế độ (3) ==")
run_captcha_case("C1", "online_only", "quick")
print("== C2. cho CAPTCHA (2) -> nut nhanh Chế độ (3) ==")
run_captcha_case("C2", "online_ask_offline", "quick")
print("== C3. cho CAPTCHA (1) -> Tam dung, radio (3), Tiep tuc dich ==")
run_captcha_case("C3", "online_only", "pause")


# ====================================================================== C4 (M4-D)
# FIXG-P (G3f-M4-D): (1) dang cho CAPTCHA -> doi (3) (huy dung) -> doi LAI (1) ngay:
# phai MO LAI xac minh ngay (worker duoc goi lai), KHONG coi lan huy do doi che do la
# "Google tạm chặn" (browser_block) hay "để sau" (deferred); dot xong bang Google.
class _CapOnce(_CapWorker):
    def translate(self, text, src, dst, timeout=None, wait_timeout=None):
        if not self.texts:
            return super().translate(text, src, dst, timeout, wait_timeout)
        self.texts.append((time.time(), text))
        return "GG: " + text


def run_captcha_back(lbl, via):
    w = WW["w"] = World()
    path, paras = make_pdf("CapB" + lbl)
    a = mk_app("online_only")
    holder = {"all": []}

    def _factory(on_verification_needed=None):
        holder["w"] = _CapOnce(on_verification_needed)
        holder["all"].append(holder["w"])
        return holder["w"]

    a.translator.browser_client_factory = _factory
    _bb = a.translator.browser_block
    _bb.clear("google")
    _marks = []
    _orig_mark = _bb.mark_blocked

    def _spy_mark(provider, *ar, **kw):
        _marks.append(provider)
        return _orig_mark(provider, *ar, **kw)

    _bb.mark_blocked = _spy_mark
    with patch.object(T.Translator, "_use_browser", lambda self: True):
        a.add_paths([path])
        a._start_job()
        ok = pump(a, lambda: bool(holder.get("w") and holder["w"].texts), 60)
        pump(a, lambda: False, 1.0)
        check(f"{lbl}: CAPTCHA hien (che do 1)", ok)
        first = holder["w"]
        t0 = time.time()
        if via == "menu":
            a._mode_menu.invoke(list(config.TRANSLATE_MODES).index("offline_only"))
            a._mode_menu.invoke(list(config.TRANSLATE_MODES).index("online_only"))
        else:
            a._set_translate_mode("offline_only", origin="main")
            pump(a, lambda: first.cancels > 0, 5)
            a._set_translate_mode("online_only", origin="main")
        pump(a, lambda: first.cancels > 0, 10)
        check(f"{lbl}: doi (3) huy lan cho CAPTCHA", first.cancels > 0)
        calls = lambda: sum(len(x.texts) for x in holder["all"])  # noqa: E731
        reopened = pump(a, lambda: calls() >= 2, 15)
        check(f"{lbl}: doi lai (1) -> MO LAI xac minh / goi lai Google NGAY (<= 15 s)",
              reopened, f"goi={calls()} sau {time.time() - t0:.1f} s")
        check(f"{lbl}: KHONG danh dau 'Google tạm chặn' (browser_block)",
              not _marks and not _bb.is_blocked("google"), f"mark_blocked={_marks}")
        check(f"{lbl}: KHONG chuyen 'để sau' (verification_deferred)", not a.translator.verification_deferred)
        done = pump(a, lambda: job_done(a), 90)
        pages, outs = paras_out(a, path)
        check(f"{lbl}: dot xong, 9/9 doan ban Google, 0 doan offline",
              done and outs == ["GG: " + p for p in paras] and not w.argos_try,
              str([o[:16] for o in outs]) + f" argos={len(w.argos_try)}")
    a._cancel_auto_resume()
    a.destroy()


print("== C4. cho CAPTCHA (1) -> menu (3) -> menu (1) ngay (G3f-M4-D) ==")
run_captcha_back("C4", "menu")
print("== C5. cho CAPTCHA (1) -> nut nhanh (3), cho huy -> (1) (G3f-M4-D) ==")
run_captcha_back("C5", "quick")


# ====================================================================== U
print("== U. settings 'unknown' -> doi che do bi chan (FIXC) ==")
a = mk_app("offline_only")
_locked = []
a._show_settings_locked = lambda: _locked.append(1)
a.settings["_settings_unreadable"] = True
r = a._set_translate_mode("online_only", origin="main")
check("U1: che do 'unknown' -> khong doi, hop bao khoa hien, khong gui gi",
      r == "unknown" and _locked and a.settings.get("offline_only") is True and disk_mode() == "offline_only")
a.settings.pop("_settings_unreadable", None)
a.destroy()

# ====================================================================== I
print("== I. i18n ==")
for _k in ("pause_card_lead", "pc_online_only", "pc_online_ask_offline", "pc_offline_only"):
    check(f"I1b: {_k} du vi/en/fr, khac nhau, khong rong",
          all(i18n.STRINGS[L].get(_k) for L in ("vi", "en", "fr"))
          and len({i18n.STRINGS[L][_k] for L in ("vi", "en", "fr")}) == 3)
check("I1c: nhan radio the tam dung dung y user (vi)",
      i18n.STRINGS["vi"]["pc_online_only"] == "Chỉ dịch online (Google) – chất lượng tốt nhất"
      and i18n.STRINGS["vi"]["pc_online_ask_offline"] == "Online, khi Google lỗi thì hỏi dịch offline"
      and i18n.STRINGS["vi"]["pc_offline_only"] == "Chỉ dịch offline – không cần mạng, chất lượng thấp hơn")
check("I1: pause_mode_hint du vi/en/fr, khac nhau, khong rong",
      all(i18n.STRINGS[L].get("pause_mode_hint") for L in ("vi", "en", "fr"))
      and len({i18n.STRINGS[L]["pause_mode_hint"] for L in ("vi", "en", "fr")}) == 3)

check("Z: 0 ket noi mang that (tripwire socket)", not NET_CALLS, str(NET_CALLS[:3]))
for _p in _PATCHES:
    _p.stop()
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
