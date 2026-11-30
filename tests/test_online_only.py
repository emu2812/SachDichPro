"""G3a (yeu cau user 2026-11-25 18:20): che do "Chỉ dịch online (Google) — tắt
hoàn toàn dịch offline".

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_online_only.py
Khong can mang (Google gia lap). In "PASSED n/m".

TRIPWIRE (mo phong test chan mang dich vu tra phi): MOI loi vao bo dich offline
(offline_mt.translate / _translate_checked / _translate_impl / _load /
_load_vinai / _load_m2m, translator._argos_translate) bi thay bang ham DEM +
RAISE. Che do bat -> moi duong (PDF so, PDF scan, docx/xlsx/pptx, anh, Google
loi -> cho -> co lai, Google tra y nguyen, cache offline cu, doi che do giua
dot, "Nhớ lựa chọn: offline" cu, "Chỉ dịch offline" cu, dich vu chinh = offline)
phai cho 0 lan goi.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
BASE_SETTINGS = {
    "ui_lang": "vi",
    "translate_provider": "google",
    "src_lang": "en",
    "dst_lang": "vi",
    "translate_delay": 0,
    "google_batch": False,
    "medical_glossary": False,
    "specialty": "general",
    "libretranslate_url": "",
    "offline_fallback_policy": "ask",
}
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump(BASE_SETTINGS, _f)

from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


WORK = tempfile.mkdtemp(prefix="g3a_oo ")
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}
PARAS = [
    ["The heart pumps blood through the body.", "Healthy arteries carry oxygen to every organ."],
    ["Doctors measure blood pressure at each visit.", "Regular exercise keeps the heart strong."],
]

# ---------------------------------------------------------------- TRIPWIRE
OFFLINE_CALLS = []


def _trip(name):
    def f(*a, **k):
        OFFLINE_CALLS.append(name)
        raise RuntimeError(f"TRIPWIRE: goi bo dich offline ({name}) trong che do chi online")

    return f


TRIPWIRES = [patch.object(OM, n, _trip("offline_mt." + n))
             for n in ("translate", "_translate_checked", "_translate_impl", "_load", "_load_vinai", "_load_m2m")
             if hasattr(OM, n)]
TRIPWIRES.append(patch.object(T, "_argos_translate", _trip("translator._argos_translate")))
for _p in TRIPWIRES:
    _p.start()


class World:
    """Google gia lap: loi 429 tu lan goi thu down_from toi khi back."""

    def __init__(self, down_from=10**9, identical=(), net=False):
        self.net = net  # True = mat mang (khong phai 429 -> khong mo hop xac minh)
        self.calls = 0
        self.down_from = down_from
        self.back = False
        self.identical = set(identical)
        self.lock = threading.Lock()

    def google(self, text, src, dst):
        with self.lock:
            self.calls += 1
            n = self.calls
        if n >= self.down_from and not self.back:
            if self.net:
                raise ConnectionError("Không kết nối được mạng (giả lập)")
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        if any(x in text for x in self.identical):
            return text
        return "Bản dịch: " + text


W = {"w": World()}
_COMMON = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: W["w"].google(*a, **k)),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
]
for _p in _COMMON:
    _p.start()


class Clock:
    def __init__(self):
        self.t = 1_000_000.0
        self.hooks = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s
        for h in list(self.hooks):
            h(self.t)


def mk_tr(tag, **settings):
    s = dict(BASE_SETTINGS, online_only=True)
    s.update(settings)
    tr = T.Translator(settings=s, tm=T.TranslationMemory(os.path.join(WORK, f"tm_{tag}.db")),
                      cooldown=T.ProviderCooldown())
    tr.cooldown.clear("google")
    clk = Clock()
    tr.online_policy.now = clk.now
    tr.online_policy.sleep = clk.sleep
    ev = []
    tr.on_online_status = lambda info: ev.append(info["state"])
    asks = []
    tr.on_offline_decision = lambda *a: asks.append(a)
    return tr, clk, ev, asks


def back_after(clk, w, secs):
    start = clk.t

    def hook(t):
        if t - start >= secs:
            w.back = True

    clk.hooks.append(hook)


def make_pdf(path, tag=""):
    doc = fitz.open()
    for page_paras in PARAS:
        page = doc.new_page(width=595, height=842)
        y = 90
        for p in page_paras:
            page.insert_textbox(fitz.Rect(72, y, 520, y + 60), p[:-1] + tag + ".", fontsize=12, fontname="helv")
            y += 120
    doc.save(path)
    doc.close()


def make_scan_pdf(path):
    src = os.path.join(WORK, "scan_src.pdf")
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(fitz.Rect(60, 80, 540, 400),
                        "The patient was given oxygen.\n\nThe nurse checked the blood pressure.",
                        fontsize=16, fontname="helv")
    doc.save(src)
    doc.close()
    d = fitz.open(src)
    pix = d[0].get_pixmap(dpi=200)
    d.close()
    out = fitz.open()
    pg = out.new_page(width=595, height=842)
    pg.insert_image(pg.rect, stream=pix.tobytes("png"))
    out.save(path)
    out.close()


def texts(path):
    d = fitz.open(path)
    out = "\n".join(p.get_text("text") for p in d)
    d.close()
    return out


pending = OP.PendingUpgrades()

# ====================================================================== A guard
print("== A. lop chan: cai dat + ham dung chung ==")
# ONL: quyet dinh user 2026-11-26 14:10 "Được đặt chỉ dịch online làm mặc định"
# (+14:12 lua chon 3 che do) -> mac dinh DOI: translate_mode="online_only".
check("A1 mac dinh (user 2026-11-26 14:10): translate_mode = online_only, online_only = True",
      config.DEFAULT_SETTINGS.get("online_only") is True
      and config.DEFAULT_SETTINGS.get("translate_mode") == "online_only"
      and config.DEFAULT_SETTINGS.get("offline_only") is False)
check("A2 mac dinh chinh sach N3 van 'ask' (hoi, mac dinh cho Google)",
      config.DEFAULT_SETTINGS.get("offline_fallback_policy") == "ask")
config.save_settings(dict(config.load_settings(), online_only=True))
check("A3 luu -> doc lai (khoi dong lai) van bat", config.load_settings().get("online_only") is True
      and config.offline_disabled() is True)
for _p in TRIPWIRES:
    _p.stop()
try:
    OM.translate("The heart.", "en", "vi")
    _r = "khong raise"
except OM.OfflineDisabledError:
    _r = "OfflineDisabledError"
except Exception as e:  # noqa: BLE001
    _r = type(e).__name__
check("A4 offline_mt.translate THAT tu chan khi bat (phong thu cuoi)", _r == "OfflineDisabledError", _r)
try:
    T._argos_translate("The heart.", "en", "vi")
    _r = "khong raise"
except OM.OfflineDisabledError:
    _r = "OfflineDisabledError"
except Exception as e:  # noqa: BLE001
    _r = type(e).__name__
check("A5 translator._argos_translate THAT tu chan khi bat", _r == "OfflineDisabledError", _r)
for _p in TRIPWIRES:
    _p.start()
config.save_settings(dict(config.load_settings(), online_only=False))
check("A6 tat -> ban trong bo nho cung tat", config.offline_disabled() is False)
tr, clk, ev, asks = mk_tr("a7")
check("A7 chuoi dich vu che do chi online: Google truoc, offline chi la moc cho (khong goi)",
      tr._provider_chain()[0] == "google" and tr._provider_chain()[-1] == "argos" and config.offline_disabled())
try:
    tr._call_provider("argos", "x", "en", "vi")
    _r = "khong raise"
except OM.OfflineDisabledError:
    _r = "OfflineDisabledError"
check("A8 _call_provider('argos') tu chan TRUOC moi lenh offline", _r == "OfflineDisabledError" and not OFFLINE_CALLS, _r)

# ====================================================================== B
print("== B. PDF so: Google loi giua chung -> CHO -> co lai -> xong 100% online ==")
OFFLINE_CALLS.clear()
W["w"] = World(down_from=3)
tr, clk, ev, asks = mk_tr("b")
back_after(clk, W["w"], 700)
SRC = os.path.join(WORK, "Sách số.pdf")
make_pdf(SRC, " b")
OUT = os.path.join(WORK, "Sách số_vi.pdf")
rep = PT.translate_pdf_layout(SRC, OUT, tr, dict(OPTS))
txt = texts(OUT)
check("B1 tripwire: 0 lan goi bo dich offline", not OFFLINE_CALLS, str(OFFLINE_CALLS[:3]))
check("B2 dot dung o ranh gioi doan, CHO Google (su kien waiting -> resumed)",
      "waiting" in ev and "resumed" in ev, str(ev))
check("B3 khong hoi 'Dịch offline ngay' (the N3 chi cho)", not asks, str(asks))
check("B4 xong 100%: 0 doan offline, moi doan ban Google",
      rep.get("status") == "ok" and not rep.get("offline_blocks") and txt.count("Bản dịch") >= 4, str(rep.get("status")))
check("B5 khong ghi viec cho nang cap (khong co doan offline) -> may nang cap ngoi yen",
      not pending.list() and OP.upgrade_all(tr) == 0)

# ====================================================================== C
print("== C. cac cau hinh cu phai bi 'chi online' thang ==")
OFFLINE_CALLS.clear()
W["w"] = World(down_from=1)
tr, clk, ev, asks = mk_tr("c1", offline_fallback_policy="offline")
check("C1 'Nhớ lựa chọn: offline' cu + chi online -> chinh sach hieu luc = cho Google",
      tr.online_policy.effective() == "wait" and tr.choose_offline_now(remember=False) == "wait"
      and tr.online_policy.session_choice != "offline")
back_after(clk, W["w"], 650)
out = tr.translate_paragraph("The liver filters the blood c.", "en", "vi")
check("C2 ... Google loi -> cho -> ban Google, 0 offline", out.startswith("Bản dịch") and not OFFLINE_CALLS, out)
W["w"] = World(down_from=1)
tr, clk, ev, asks = mk_tr("c3", offline_only=True, translate_provider="argos")
back_after(clk, W["w"], 650)
out = tr.translate_paragraph("The kidney makes urine c.", "en", "vi")
check("C3 'Chỉ dịch offline' + dich vu chinh = offline (cai dat cu) -> van chi online",
      out.startswith("Bản dịch") and not OFFLINE_CALLS and tr._primary_provider() == "google", out)
W["w"] = World(identical=("ELSEVIER Saunders",))
tr, clk, ev, asks = mk_tr("c4")
out = tr.translate_paragraph("ELSEVIER Saunders and the heart of the matter", "en", "vi")
check("C4 Google tra y nguyen -> KHONG thu offline (dung ban online)", not OFFLINE_CALLS, out)
# cache offline cu (TM khoa "argos") khong duoc dung lai
W["w"] = World(down_from=1)
tr, clk, ev, asks = mk_tr("c5")
_para = "The lungs exchange gases c."
tr.tm.put(_para, "[OFF] phổi cũ", "en", "vi", "general", None, False, "argos")
_seeded = tr.tm.get(_para, "en", "vi", "general", None, False, "argos")
back_after(clk, W["w"], 650)
out = tr.translate_paragraph(_para, "en", "vi")
check("C5 ban offline cu trong bo nho dich KHONG duoc dung -> cho Google",
      _seeded and out.startswith("Bản dịch") and "[OFF]" not in out and not tr.last_was_offline, f"{_seeded!r} {out}")

# ====================================================================== D
print("== D. doi che do GIUA dot: ap dung tu doan ke tiep ==")
OFFLINE_CALLS.clear()
for _p in TRIPWIRES:
    _p.stop()
_off_n = [0]


def _fake_off(text, src, dst, terms=None):
    _off_n[0] += 1
    return "[OFF] " + text


_pa = patch.object(T, "_argos_translate", _fake_off)
_pa.start()
W["w"] = World(down_from=1)
tr, clk, ev, asks = mk_tr("d", online_only=False, offline_fallback_policy="offline")
o1 = tr.translate_paragraph("First passage d.", "en", "vi")
check("D1 truoc khi bat: chinh sach offline cu -> doan 1 dich offline", o1.startswith("[OFF]") and _off_n[0] == 1, o1)
tr.settings["online_only"] = True  # = Luu cai dat (dict dung chung voi dot dang chay)
back_after(clk, W["w"], 650)
o2 = tr.translate_paragraph("Second passage d.", "en", "vi")
check("D2 bat giua dot -> doan 2: 0 offline them, cho roi ban Google", o2.startswith("Bản dịch") and _off_n[0] == 1, o2)
_pa.stop()
for _p in TRIPWIRES:
    _p.start()

# ====================================================================== E
print("== E. Office (docx/xlsx/pptx) + PDF scan: Google loi -> cho -> co lai ==")
import docx  # noqa: E402
import openpyxl  # noqa: E402
import pptx  # noqa: E402

from app import office  # noqa: E402

_d = docx.Document()
_d.add_paragraph("The heart pumps blood e.")
_d.add_paragraph("Doctors measure blood pressure e.")
_d.save(os.path.join(WORK, "a.docx"))
_wb = openpyxl.Workbook()
_wb.active["A1"] = "Regular exercise keeps the heart strong e."
_wb.active["A2"] = "Patients should sleep well e."
_wb.save(os.path.join(WORK, "a.xlsx"))
_pr = pptx.Presentation()
_sl = _pr.slides.add_slide(_pr.slide_layouts[1])
_sl.shapes.title.text = "Healthy arteries e."
_sl.placeholders[1].text = "A balanced diet supports recovery e."
_pr.save(os.path.join(WORK, "a.pptx"))
for ext in ("docx", "xlsx", "pptx"):
    OFFLINE_CALLS.clear()
    W["w"] = World(down_from=2)
    tr, clk, ev, asks = mk_tr("e_" + ext)
    back_after(clk, W["w"], 650)
    dst = os.path.join(WORK, f"a_vi.{ext}")
    try:
        r = office.translate_office(os.path.join(WORK, f"a.{ext}"), dst, tr, dict(OPTS))
        err = ""
    except Exception as e:  # noqa: BLE001
        r, err = {}, repr(e)[:120]
    check(f"E1 {ext}: 0 lan goi offline, Google loi -> cho -> xong",
          not OFFLINE_CALLS and os.path.exists(dst) and "waiting" in ev and not err,
          f"{OFFLINE_CALLS[:2]} {err} ev={ev[:3]} st={(r or {}).get('status')}")
OFFLINE_CALLS.clear()
SCAN = os.path.join(WORK, "scan.pdf")
make_scan_pdf(SCAN)
W["w"] = World(down_from=1)
tr, clk, ev, asks = mk_tr("e_scan")
back_after(clk, W["w"], 650)
OUT_S = os.path.join(WORK, "scan_vi.pdf")
rep_s = PT.translate_pdf_layout(SCAN, OUT_S, tr, dict(OPTS), tesseract_cmd=shutil.which("tesseract"))
check("E2 PDF scan (OCR): 0 lan goi offline, Google loi -> cho -> xong",
      not OFFLINE_CALLS and "waiting" in ev and not rep_s.get("offline_blocks") and W["w"].calls >= 2,
      f"{OFFLINE_CALLS[:2]} st={rep_s.get('status')} calls={W['w'].calls}")
check("E3 khong viec nang cap nao sau ca loat (Office/scan)", not pending.list())

# ====================================================================== G GUI
print("== G. GUI that (xvfb) ==")
import tkinter as tk  # noqa: E402

try:
    _t = tk.Tk()
    _t.destroy()
    _has_gui = True
except tk.TclError as _e:
    _has_gui = False
    check("co man hinh (xvfb-run)", False, str(_e))


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            app.update()
        except tk.TclError:
            return cond()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


if _has_gui:
    from fake_model_store import FakeModelStore  # noqa: E402

    from app import gui as _gui  # noqa: E402

    _infos = []
    _pm = patch.object(_gui.messagebox, "showinfo", lambda *a, **k: _infos.append(a))
    _pm.start()
    _pv = patch.object(_gui, "open_verification_in_browser", return_value=True)
    _pv.start()

    def mk_app(**extra):
        with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(dict(BASE_SETTINGS, **extra), f)
        p = os.path.join(config.BASE_DIR, "provider_cooldown.json")
        if os.path.exists(p):
            os.remove(p)
        _gui.App._MS_OVERRIDE = FakeModelStore()
        a = _gui.App()
        a.update()
        return a

    # ---------------------------------------------------------------- G1 Cai dat
    for lg in ("vi", "en", "fr"):
        # ONL (14:12): o "Chỉ dịch online" cu nay la nut chon (1) trong lua chon 3
        # che do; bat dau tu che do (2) TUONG MINH de kiem viec bat chi-online.
        a = mk_app(ui_lang=lg, translate_mode="online_ask_offline")
        T_ = _gui.i18n.STRINGS[lg]
        check(f"G1 [{lg}] Cai dat co nut chon '{T_['tm_online_only_long'][:40]}...' (che do 2 -> chua chon)",
              a._online_only_label.cget("text") == T_["tm_online_only_long"] and a.online_only_var.get() is False
              and a.translate_mode_var.get() == "online_ask_offline"
              and a._online_only_label.winfo_toplevel() is a)
        _dl_before = [p for p, r in a._ms_rows.items() if r["btn"].winfo_manager()]
        a.online_only_var.set(True)
        a.update()
        _dl_after = [p for p, r in a._ms_rows.items() if r["btn"].winfo_manager()
                     and r["btn"].cget("text") != T_["ms_btn_cancel"]]
        check(f"G2 [{lg}] chon chi online -> nut (1) duoc chon, chinh sach N3 tat, KHONG con nut Tai bo dich",
              a.translate_mode_var.get() == "online_only" and a.offline_only_var.get() is False
              and str(a.offline_policy_combo.cget("state")) == "disabled"
              and _dl_before and not _dl_after and a._ms_hint_lbl.cget("text") == T_["ms_hint_online_only"],
              f"{_dl_before} -> {_dl_after}")
        check(f"G3 [{lg}] bo dich da tai van con (nut Xoa van co, khong tu xoa)",
              any(r["del"].winfo_manager() for r in a._ms_rows.values()))
        a._save_settings()
        a.update()
        _disk = json.load(open(config.SETTINGS_PATH, encoding="utf-8"))
        check(f"G4 [{lg}] Luu -> ghi dia + nhan thanh trang thai '{T_['mode_online_only']}'",
              _disk.get("online_only") is True and a._mode_badge.winfo_ismapped()
              and a._mode_badge.cget("text") == T_["mode_online_only"])
        a.destroy()
        a = _gui.App()
        a.update()
        check(f"G5 [{lg}] mo lai app: van bat (o tick + nhan che do)",
              a.online_only_var.get() is True and a._mode_badge.winfo_ismapped())
        a.destroy()

    # ---------------------------------------------------------------- G6 xuat PDF giu bo cuc
    OFFLINE_CALLS.clear()
    W["w"] = World(down_from=3)
    a = mk_app(online_only=True, offline_fallback_policy="offline")  # + lua chon offline da nho (cu)
    _off = [0.0]
    a.translator.online_policy.now = lambda: time.time() + _off[0]
    SRC_G = os.path.join(WORK, "Sách GUI.pdf")
    make_pdf(SRC_G, " g")
    OUT_G = os.path.join(WORK, "Sách GUI_vi.pdf")
    _infos.clear()
    a._run_layout_export([(SRC_G, OUT_G)])
    shown = pump(a, lambda: a._offline_card.winfo_ismapped(), 60)
    check("G6 Google loi -> the N3 hien NGAY (khong bao gio tu chon offline du da nho 'offline')",
          shown and a.translator.online_policy.effective() == "wait")
    check("G7 the N3 chi co 'Chờ Google': khong 'Dịch offline ngay', khong 'Nhớ lựa chọn', khong tai bo dich",
          a.btn_wait_online.winfo_ismapped() and not a.btn_offline_now.winfo_ismapped()
          and not a.chk_n3_remember.winfo_ismapped() and not a.btn_n3_download.winfo_ismapped()
          and a._offline_msg.cget("text").endswith(a.t("n3_notice_online_only", what="X")[len("⚠ X"):]),
          a._offline_msg.cget("text"))
    a._choose_offline_now(remember=True)  # duong cu (vd phim tat) -> khong lam gi
    check("G8 goi 'Dịch offline ngay' bang duong khac -> bi bo qua, van cho Google",
          a.translator.online_policy.session_choice != "offline" and a.settings.get("offline_fallback_policy") == "offline")
    a.btn_wait_online.invoke()
    pump(a, lambda: False, 0.5)
    check("G9 bam 'Chờ Google' -> an the, van cho (khong hien lai trong lan cho nay)",
          not a._offline_card.winfo_ismapped())
    W["w"].back = True
    a.translator.cooldown.clear("google")
    _off[0] = 4000.0  # thay cho ~10 phut that
    done = pump(a, lambda: getattr(a, "_layout_thread", None) is None, 120)
    tg = texts(OUT_G)
    check("G10 Google co lai -> TU dich tiep, file 100% ban Google, 0 lan goi offline",
          done and not OFFLINE_CALLS and "[OFF]" not in tg and tg.count("Bản dịch") >= 4, str(OFFLINE_CALLS[:2]))
    check("G11 bao cao xuat ghi 'Chế độ: chỉ dịch online'",
          # UIC E7: bao cao xuat nay o hop "Xuat xong" (khong con messagebox.showinfo)
          a.t("mode_online_only") in (getattr(a, "_layout_done_text", "") or "")
          or any(a.t("mode_online_only") in str(x[1]) for x in _infos),
          str(getattr(a, "_layout_done_text", "") or "")[:200])
    pump(a, lambda: False, 3.0)
    check("G12 may nang cap ngoi yen: 0 viec cho, khong luong nang cap",
          not pending.list() and getattr(a.translator, "_upgrade_thread", None) is None)
    a.destroy()

    # ---------------------------------------------------------------- G13 dot thuong + anh: Dung khi dang cho
    OFFLINE_CALLS.clear()
    W["w"] = World(down_from=2, net=True)  # dot thuong: ca trang 1 request -> trang 2 loi
    a = mk_app(online_only=True)
    SRC_T = os.path.join(WORK, "Sách dừng.pdf")
    make_pdf(SRC_T, " t")
    a.files = []
    a.add_paths([SRC_T])
    a._start_job()
    waiting = pump(a, lambda: a._offline_card.winfo_ismapped(), 90)
    check("G13 dot thuong: Google mat mang -> cho Google (the chi online)", waiting and not a.btn_offline_now.winfo_ismapped(),
          f"{a.status_var.get()} calls={W['w'].calls}")
    a._stop_job()
    stopped = pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()) and a.job_queue.empty(), 60)
    pump(a, lambda: False, 0.5)
    st = a.status_var.get()
    check("G14 Dung khi dang cho -> noi ro con N doan chua dich + 'Tiếp tục dịch' se dich not bang Google",
          stopped and "còn" in st and "Tiếp tục dịch" in st and "Google" in st and a.t("status_done") not in st, st)
    check("G15 khong bao 'xong' khi con doan", "100%" not in a.progress_label.cget("text"), a.progress_label.cget("text"))
    W["w"].back = True
    a.translator.cooldown.clear("google")
    a._resume_job() if a.btn_resume.cget("state") == "normal" else a._start_job(resume=True)
    # SAVE (v1.6.7): xong dot app TU GHI + TU MO ban dich -> thanh trang thai cuoi la
    # "Đã lưu và mở bản dịch: …" thay vi "Hoàn thành". Y goc giu nguyen va kiem CHAT
    # hon: dot xong (ca luong tu ghi), MOI trang cua file deu co ban dich, khong trang
    # nao offline / loi dich, nhan tien do 100%, 0 lan goi offline.
    def _g16_done():
        return (not (a.job_thread and a.job_thread.is_alive()) and a.job_queue.empty()
                and getattr(a, "_layout_thread", None) is None and not getattr(a, "_auto_export_pending", None)
                and a.status_var.get() in (a.t("status_done"),
                                           a.t("result_saved_opened", name=os.path.basename(SRC_T)[:-4] + "-vi.pdf")))
    fin = pump(a, _g16_done, 120)
    _pg16 = [p for p in a.pages if p.get("source") == SRC_T]
    check("G16 Tiếp tục dịch -> xong 100% bang Google, 0 lan goi offline",
          fin and not OFFLINE_CALLS and _pg16 and "100%" in a.progress_label.cget("text")
          and all(str(p.get("trans") or "").strip() and not p.get("offline") and not p.get("translate_error")
                  for p in _pg16),
          f"{a.status_var.get()} | {a.progress_label.cget('text')} | off={len(OFFLINE_CALLS)} pages={len(_pg16)}")
    # anh (PNG) qua duong OCR + dich
    from PIL import Image, ImageDraw, ImageFont  # noqa: E402

    _img = Image.new("RGB", (1400, 400), "white")
    _dr = ImageDraw.Draw(_img)
    try:
        _ft = ImageFont.truetype(_isolate.find_test_font("sans"), 48)
    except Exception:  # noqa: BLE001
        _ft = ImageFont.load_default()
    _dr.text((40, 60), "The patient needs oxygen now.", fill="black", font=_ft)
    _dr.text((40, 200), "The doctor checks the heart.", fill="black", font=_ft)
    PNG = os.path.join(WORK, "ảnh.png")
    _img.save(PNG)
    OFFLINE_CALLS.clear()
    W["w"] = World(down_from=1, net=True)
    a.translator.cooldown.clear("google")
    a.translator.online_policy.now = lambda: time.time() + _off[0]
    _off[0] = 0.0
    a.files = []
    a.add_paths([PNG])
    _calls0 = W["w"].calls
    a._start_job()
    pump(a, lambda: a._offline_card.winfo_ismapped(), 90)
    W["w"].back = True
    a.translator.cooldown.clear("google")
    _off[0] = 4000.0
    fin = pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()) and a.job_queue.empty(), 180)
    pump(a, lambda: False, 0.5)
    check("G17 anh PNG (OCR): Google loi -> cho -> xong, 0 lan goi offline",
          fin and not OFFLINE_CALLS and W["w"].calls > _calls0 and "Bản dịch" in "".join(p.get("trans") or "" for p in a.pages),
          f"{OFFLINE_CALLS[:2]} calls={W['w'].calls - _calls0}")
    check("G18 thanh trang thai co nhan che do suot dot", a._mode_badge.winfo_ismapped())
    a.destroy()
    _pm.stop()
    _pv.stop()

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
