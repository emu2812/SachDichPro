"""FIXB (2026-11-26): sua loi duyet doc lap G3b - che do dich / canh bao / cai dat.

  A  MAJOR-6: sach dich o che do (3) "Chỉ dịch offline" KHONG BAO GIO tu gui len
     Google - ke ca sau khi doi sang (1)/(2). Dich PDF THAT (translate_pdf_layout),
     Google + bo dich offline gia lap co dem; upgrade_all THAT (translate_fn mac dinh).
     Che do (2) van nang cap nhu cu; viec cu khong co truong mode giu hanh vi cu.
  B  MINOR-1: nang cap so NOI DUNG (sha256) - noi dung doi, cung kich thuoc + mtime
     dat lai nhu cu -> KHONG ghi de.
  C  MINOR-7: settings.json co BOM UTF-8 -> doc du cai dat (khong coi la hong).
  D  MINOR-6: che do (3) thieu bo dich offline (zh->vi) / thieu thu vien -> 0 mang,
     cau ro (vi/en/fr), khong E-UNK-99, noi cach khac phuc.
  E  GUI (xvfb): MINOR-2 hop canh bao trang khong loi khong co chip E-UNK-99;
     MINOR-5 khoa Xoa mo hinh OCR khi dang dich; tom tat file Office theo ngon ngu;
     MAJOR-6 GUI khong hen nang cap viec "chi offline" + bao 1 cau khi doi che do.

Chay: xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_fixb.py -> "PASSED n/m".
Khong co man hinh -> phan E FAIL (khong im lang bo qua).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)

from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402
from app import warn_i18n as W  # noqa: E402

VI = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĩũãìíòõýĂĐƠƯ]")
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {extra}"))


PARAS = [
    ["Medical record of the patient admitted today.", "Blood pressure was measured every hour."],
    ["The physician reviewed the laboratory results.", "Follow-up visit is planned next week."],
]
N_BLOCKS = sum(len(p) for p in PARAS)
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general"}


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


class World:
    def __init__(self, google_ok=True):
        self.google_calls = 0
        self.argos_calls = 0
        self.google_ok = google_ok
        self.sent = []

    def google(self, text, src, dst):
        self.google_calls += 1
        self.sent.append(text)
        if not self.google_ok:
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        return "Bản dịch Google: " + text

    def argos(self, text, src, dst, terms=None):
        self.argos_calls += 1
        return "[OFF] " + text


class run_with:
    def __init__(self, w, argos_avail=True):
        self.ps = [
            patch.object(T, "_google_translate", side_effect=w.google),
            patch.object(T, "_argos_translate", side_effect=w.argos),
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: argos_avail)),
            patch.object(T.Translator, "_use_browser", lambda self: False),
            patch.object(T.time, "sleep", lambda s: None),
        ]

    def __enter__(self):
        for p in self.ps:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self.ps:
            p.stop()


def mk_tr(mode, tm):
    s = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
         "medical_glossary": False, "specialty": "general", "libretranslate_url": ""}
    config.apply_translate_mode(s, mode)
    return T.Translator(settings=s, tm=T.TranslationMemory(tm))


def rb(p):
    with open(p, "rb") as f:
        return f.read()


WORK = tempfile.mkdtemp(prefix="fixb ")
store = OP.PendingUpgrades()

# ====================================================================== A
print("== A. MAJOR-6: che do (3) -> doi (1)/(2) -> KHONG gui len Google")
SRC3 = os.path.join(WORK, "hồ sơ bệnh án.pdf")
make_pdf(SRC3, " A")
OUT3 = os.path.join(WORK, "hồ sơ bệnh án_vi.pdf")
w = World()
tr = mk_tr("offline_only", os.path.join(WORK, "tm_a.db"))
with run_with(w):
    rep3 = PT.translate_pdf_layout(SRC3, OUT3, tr, dict(OPTS))
check("A1 che do (3): dich bang bo dich offline, 0 lan goi Google",
      w.argos_calls >= N_BLOCKS and w.google_calls == 0, f"argos={w.argos_calls} google={w.google_calls}")
check("A2 bao cao dem doan offline (do trung thuc)", int(rep3.get("offline_blocks") or 0) >= N_BLOCKS,
      str(rep3.get("offline_blocks")))
_all = store.list(include_offline_only=True)
check("A3 viec duoc ghi KEM che do offline_only", len(_all) == 1 and _all[0].get("mode") == "offline_only",
      str([(j.get("mode"), j.get("pending_blocks")) for j in _all]))
check("A4 list() (moi duong nang cap) KHONG thay viec 'chi offline'", store.list() == [], str(store.list()))
check("A5 translator.pending_offline_upgrades() rong", tr.pending_offline_upgrades() == [])
_before = rb(OUT3)
# User doi sang che do (1) cho 1 cuon khac.
config.apply_translate_mode(tr.settings, "online_only")
w2 = World()
with run_with(w2):
    tr.probe_online = lambda: True
    n_up = OP.upgrade_all(tr)
    st = tr.upgrade_offline_blocks()
check("A6 sau khi doi sang (1): upgrade_all == 0", n_up == 0, str(n_up))
check("A7 0 lan goi Google, 0 doan noi dung bi gui", w2.google_calls == 0 and not w2.sent, str(w2.sent[:2]))
check("A8 file ket qua giu nguyen tung byte", rb(OUT3) == _before)
check("A9 upgrade_offline_blocks -> 'nothing' (khong mo luong nen)", st == "nothing", str(st))
config.apply_translate_mode(tr.settings, "online_ask_offline")
with run_with(w2):
    n_up2 = OP.upgrade_all(tr)
check("A10 doi sang (2) cung khong gui (0 doan, 0 lan goi)", n_up2 == 0 and w2.google_calls == 0)
_job = store.list(include_offline_only=True)[0]
n_job, rep_job = OP.upgrade_job(tr, _job, translate_fn=lambda *a, **k: (_ for _ in ()).throw(AssertionError("goi")))
check("A11 upgrade_job truc tiep voi viec 'chi offline' -> tu choi, khong goi dich",
      n_job == 0 and rep_job.get("upgrade_skip") == "offline_only", str(rep_job))

print("== A'. che do (2): Google loi -> chon offline -> Google co lai -> VAN nang cap nhu cu")
SRC2 = os.path.join(WORK, "book2.pdf")
make_pdf(SRC2, " B")
OUT2 = os.path.join(WORK, "book2_vi.pdf")
wb = World(google_ok=False)
tr2 = mk_tr("online_ask_offline", os.path.join(WORK, "tm_b.db"))
tr2.on_online_unavailable = lambda r, t: tr2.choose_offline_now()
with run_with(wb):
    rep2 = PT.translate_pdf_layout(SRC2, OUT2, tr2, dict(OPTS))
_j2 = [j for j in store.list() if j["dst"] == os.path.abspath(OUT2)]
check("A12 che do (2): viec ghi mode=online_ask_offline, co trong list()",
      len(_j2) == 1 and _j2[0].get("mode") == "online_ask_offline" and int(rep2.get("offline_blocks") or 0) > 0,
      str([(j.get("mode"), j.get("pending_blocks")) for j in _j2]))
wb.google_ok = True
with run_with(wb):
    n_up3 = OP.upgrade_all(tr2)  # probe_online THAT (1 request Google) - nhu test N3 (b)
_txt2 = "\n".join(p.get_text("text") for p in fitz.open(OUT2))
check("A13 Google co lai -> nang cap (> 0 doan), file co ban Google, khong con [OFF]",
      n_up3 > 0 and "[OFF]" not in _txt2 and "Google" in _txt2, f"n={n_up3} {_txt2[:120]!r}")
check("A14 viec 'chi offline' van con nguyen sau luot nang cap che do (2)",
      any(j.get("mode") == "offline_only" for j in store.list(include_offline_only=True)) and rb(OUT3) == _before)

print("== A''. viec CU (khong co truong mode) giu hanh vi cu")
SRCL = os.path.join(WORK, "legacy.pdf")
OUTL = os.path.join(WORK, "legacy_vi.pdf")
open(SRCL, "wb").write(b"%PDF-SRC")
open(OUTL, "wb").write(b"%PDF-OFFLINE")
store.record(SRCL, OUTL, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 4})
_jl = [j for j in store.list() if j["dst"] == os.path.abspath(OUTL)]
check("A15 viec cu khong mode -> van trong list() (da tao o che do cho phep online)",
      len(_jl) == 1 and "mode" not in _jl[0], str(_jl))
store.remove(_jl[0]["key"]) if _jl else None

# ====================================================================== B
print("== B. MINOR-1: so NOI DUNG, khong chi kich thuoc + mtime")
SRCB = os.path.join(WORK, "b.pdf")
OUTB = os.path.join(WORK, "b_vi.pdf")
open(SRCB, "wb").write(b"%PDF-SRC")
open(OUTB, "wb").write(b"%PDF-OFFLINE-AAAA")
store.record(SRCB, OUTB, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 4}, mode="online_only")
jb = [j for j in store.list() if j["dst"] == os.path.abspath(OUTB)][0]
stt = os.stat(OUTB)
open(OUTB, "wb").write(b"%PDF-OFFLINE-USER")  # cung kich thuoc, noi dung khac
os.utime(OUTB, ns=(stt.st_atime_ns, stt.st_mtime_ns))  # mtime dat lai y nhu cu
check("B1 cung size + mtime, noi dung doi -> 'changed'", OP.dst_state(jb) == "changed", OP.dst_state(jb))
calls = []


def _ft(src, tmp, translator, opts, tess):
    calls.append(src)
    open(tmp, "wb").write(b"%PDF-UPGRADED")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 4}


for j in store.list():
    if j["dst"] != os.path.abspath(OUTB):
        store.remove(j["key"])  # chi xet viec B
tr.probe_online = lambda: True
nb = OP.upgrade_all(tr, translate_fn=_ft)
check("B2 upgrade_all KHONG dich lai, KHONG ghi de file user",
      nb == 0 and not calls and rb(OUTB) == b"%PDF-OFFLINE-USER", f"n={nb} calls={calls} {rb(OUTB)!r}")
open(OUTB, "wb").write(b"%PDF-OFFLINE-AAAA")
store.record(SRCB, OUTB, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 4}, mode="online_only")
jb = [j for j in store.list() if j["dst"] == os.path.abspath(OUTB)][0]
os.utime(OUTB, (1_000_000, 1_000_000))  # chi doi mtime (vd sao luu) - noi dung y nguyen
check("B3 chi doi mtime, noi dung y nguyen -> 'same' (van nang cap)", OP.dst_state(jb) == "same")
nb2 = OP.upgrade_all(tr, translate_fn=_ft)
check("B4 noi dung y nguyen -> nang cap binh thuong", nb2 > 0 and rb(OUTB) == b"%PDF-UPGRADED", f"n={nb2}")

# ====================================================================== C
print("== C. MINOR-7: settings.json co BOM")
_saved = {"ui_lang": "en", "translate_mode": "offline_only", "dst_lang": "fr", "output_dir": "D:\\Sách dịch"}
with open(config.SETTINGS_PATH, "wb") as f:
    f.write(b"\xef\xbb\xbf" + json.dumps(_saved, ensure_ascii=False).encode("utf-8"))
_hong = [n for n in os.listdir(config.BASE_DIR) if "hong" in n]
s = config.load_settings()
check("C1 BOM: giu ui_lang / translate_mode / dst_lang / output_dir co dau",
      s.get("ui_lang") == "en" and config.translate_mode_of(s) == "offline_only" and s.get("dst_lang") == "fr"
      and s.get("output_dir") == "D:\\Sách dịch", str({k: s.get(k) for k in _saved}))
check("C2 BOM: KHONG tao settings.hong.json", [n for n in os.listdir(config.BASE_DIR) if "hong" in n] == _hong)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump(_saved, f, ensure_ascii=False)
s = config.load_settings()
check("C3 khong BOM: doc y nhu cu", s.get("ui_lang") == "en" and config.translate_mode_of(s) == "offline_only")
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    f.write("{hong")
s = config.load_settings()
check("C4 JSON hong van ve mac dinh an toan (online_only)", config.translate_mode_of(s) == "online_only")
config.save_settings(dict(config.DEFAULT_SETTINGS))

# ====================================================================== D
print("== D. MINOR-6: che do (3) thieu bo dich offline -> 0 mang, cau ro")
NET = []
_orig_conn, _orig_cc, _orig_gai = socket.socket.connect, socket.create_connection, socket.getaddrinfo


def _trip(*a, **k):
    NET.append(repr(a[:2])[:80])
    raise OSError("tripwire")


def _missing(text, src, dst, terms=None):
    raise OM.OfflineUnavailableError(f"Chưa có gói dịch offline {src}->{dst} trên máy")


socket.socket.connect = lambda self, addr: _trip("connect", addr)
socket.create_connection = lambda addr, *a, **k: _trip("cc", addr)
socket.getaddrinfo = lambda host, *a, **k: _trip("gai", host)
try:
    for avail in (True, False):
        wd = World()
        trd = mk_tr("offline_only", os.path.join(WORK, f"tm_d{avail}.db"))
        with run_with(wd, argos_avail=avail), patch.object(T, "_argos_translate", side_effect=_missing):
            check(f"D1 chuoi dich vu che do (3) = ['argos'] (thu vien co={avail})", trd._provider_chain() == ["argos"],
                  str(trd._provider_chain()))
            err = None
            try:
                trd.translate_raw("患者每日服用华法林5毫克。", "zh", "vi")
            except Exception as e:  # noqa: BLE001
                err = e
        msg = str(err or "")
        check(f"D2 (thu vien co={avail}) 0 lan dung mang, 0 lan goi Google", not NET and wd.google_calls == 0,
              f"{NET} g={wd.google_calls}")
        check(f"D3 (thu vien co={avail}) loi ro: AllProvidersBlocked + offline_missing, khong E-UNK-99",
              isinstance(err, T.AllProvidersBlocked) and getattr(err, "offline_missing", False)
              and "E-UNK-99" not in msg and "zh→vi" in msg, f"{type(err).__name__}: {msg[:160]}")
        for lg in ("en", "fr"):
            u = W.for_user(msg, lg)
            # FIXI-P (G3h H-2, quyet dinh parent): doan rieng tu thieu bo offline KHONG
            # BAO GIO goi y doi che do / chuyen sang Google - cach khac phuc DUY NHAT
            # la tai bo dich offline (nut Tai + Cai dat), tai xong app tu dich tiep.
            # Ky vong cu doi "Mode"/"«Chế độ»" (= goi y doi che do) -> nay phai VANG MAT.
            _dl = "Download offline pack" in u or "Télécharger le module hors ligne" in u
            check(f"D4 (thu vien co={avail}) cau {lg} dung ngon ngu + noi cach khac phuc (tai bo offline)",
                  not VI.search(u) and ("Settings" in u or "Paramètres" in u) and _dl
                  and "Mode" not in u.replace("Mode « Hors ligne", "").replace("mode (no", "")
                  and "switch" not in u.lower() and "passez" not in u.lower(), u[:200])
        check(f"D5 (thu vien co={avail}) vi: noi CHUA DICH + cach khac phuc (tai bo offline, khong goi y doi che do)",
              "CHƯA DỊCH" in msg and "Cài đặt › Dịch offline" in msg and "«Tải bộ dịch offline…»" in msg
              and "«Chế độ»" not in msg and "chuyển" not in msg.lower(), msg[:200])
finally:
    socket.socket.connect, socket.create_connection, socket.getaddrinfo = _orig_conn, _orig_cc, _orig_gai
check("D6 _is_offline_missing: che do chi-online tat offline KHONG tinh la thieu goi",
      not T._is_offline_missing(OM.OfflineDisabledError("x")) and T._is_offline_missing(OM.OfflineUnavailableError("x")))
_u = W.for_user("Không dịch được trang: " + str(err), "en") if err else ""
_onl = open(os.path.expanduser("~/workspace/v166-gate/fix45/final/ONL/REPORT_ONL.md"), encoding="utf-8").read() \
    if os.path.exists(os.path.expanduser("~/workspace/v166-gate/fix45/final/ONL/REPORT_ONL.md")) else ""
check("D7 REPORT_ONL khong con cau 'không dịch offline được thì Google dịch'",
      not _onl or "không dịch offline được thì Google dịch" not in _onl)

# ====================================================================== F
print("== F. FIXA MINOR-8: thieu bo OCR chu A Dong -> cau nguyen nhan + cach sua; 3 khoa ocr_vlm trong i18n.py")
from app import i18n  # noqa: E402
from app import ocr_engine as OE  # noqa: E402

_i18n_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "i18n.py"), encoding="utf-8").read()
for k in ("ocr_vlm_circuit", "ocr_vlm_why_cut", "ocr_vlm_why_short"):
    check(f"F1 {k}: co SAN trong app/i18n.py (vi/en/fr), giong warn_i18n",
          _i18n_src.count(f'"{k}":') == 3 and all(i18n.STRINGS[lg][k] == W.TEMPLATES[k][lg] for lg in ("vi", "en", "fr")))
check("F2 vi/en/fr cung tap khoa", set(i18n.STRINGS["vi"]) == set(i18n.STRINGS["en"]) == set(i18n.STRINGS["fr"]),
      str(len(i18n.STRINGS["vi"])))
SRCF = os.path.join(WORK, "scan_ja.pdf")
_d = fitz.open()
_pg = _d.new_page(width=595, height=842)
_pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 400, 300), False)
_pix.clear_with(200)
_pg.insert_image(fitz.Rect(50, 50, 545, 420), pixmap=_pix)
_d.save(SRCF)
_d.close()
OUTF = os.path.join(WORK, "scan_ja_vi.pdf")
_ex = OE.OcrModelMissing(W.wmsg("ocr_cjk_model_missing", l="日本語 (ja)"))
wf = World()
trf = mk_tr("online_only", os.path.join(WORK, "tm_f.db"))
with run_with(wf), patch.object(OE, "ocr_page", side_effect=_ex):
    repf = PT.translate_pdf_layout(SRCF, OUTF, trf, dict(OPTS, src_lang="ja", ocr=True))
_wf = [x for x in repf.get("warnings", []) if "(scan)" in x]
_hit = [x for x in _wf if "RapidOCR" in x]
check("F3 bao cao xuat PDF: trang scan noi NGUYEN NHAN (thieu RapidOCR) thay vi 'không OCR được' chung",
      bool(_hit), str(repf.get("warnings"))[:300])
for lg in ("en", "fr"):
    u = W.for_user(_hit[0], lg) if _hit else ""
    check(f"F4 {lg}: cau hien dung ngon ngu, khong ma E-OCR, co cach sua",
          u and not VI.search(u) and "E-OCR" not in u and "RapidOCR" in u, u[:200])
from app import gui as _G  # noqa: E402

for lg in ("vi", "en", "fr"):
    se = _G._safe_err(_ex, lg)
    check(f"F5 gui._safe_err {lg}: OcrModelMissing -> cau cho nguoi dung (khong E-UNK/E-OCR)",
          "RapidOCR" in se and "E-" not in se and (lg == "vi" or not VI.search(se)), se[:160])
check("F6 gui._safe_err loi khac giu dang 'MA: tieu de'", _G._safe_err(ValueError("x")).startswith("E-"))

# ====================================================================== E
print("== E. GUI")
import tkinter as tk  # noqa: E402

try:
    _p = tk.Tk()
    _p.destroy()
    _has_gui = True
except tk.TclError as _e:
    _has_gui = False
    check("co man hinh (chay bang xvfb-run)", False, str(_e))

if _has_gui:
    from app import gui as G  # noqa: E402

    c = G.App()
    c.update()
    # ---- MINOR-2
    seen = {}
    _orig_sed = c.show_error_details
    c.pages = [
        {"page_no": 0, "file": "a.pdf", "orig": "x", "trans": "y", "ocr_conf": 99.0, "reviewed": False,
         "warnings": ["Trang 1: bản dịch dài hơn khung gốc, đã co nhỏ tối đa: p0001-b002"], "low_words": [], "image": ""},
        {"page_no": 1, "file": "a.pdf", "orig": "x", "trans": "", "ocr_conf": 99.0, "reviewed": False,
         "translate_error": True, "warnings": ["Không dịch được trang: lỗi"], "low_words": [], "image": ""},
    ]
    for lg in ("vi", "en", "fr"):
        c._lang = lg
        c._show_page_error_details(0)
        win = c._error_dialog
        title = win.title()
        chips = [w for w in win.winfo_children()[1].winfo_children() if isinstance(w, tk.Label)]
        chip_txt = chips[0].cget("text") if chips else ""
        rep_txt = c._error_report
        check(f"E1 {lg}: trang chi co canh bao thong tin -> khong 'E-UNK-99' (tieu de/chip/bao cao)",
              "E-UNK-99" not in title and "E-UNK-99" not in chip_txt and "E-UNK-99" not in rep_txt
              and chip_txt == c.t("pgnote_chip"), f"{title!r} {chip_txt!r}")
        check(f"E2 {lg}: noi dung canh bao dung ngon ngu", lg == "vi" or not VI.search(rep_txt.split("\n", 1)[1]),
              rep_txt[:200])
        win.destroy()
        c._show_page_error_details(1)
        win = c._error_dialog
        check(f"E3 {lg}: trang LOI dich that van co chip ma loi", "E-UNK-99" in win.title(), win.title())
        win.destroy()
    c._lang = "vi"
    # ---- MINOR-5
    calls_sd, calls_del = [], []
    from app import model_store as MS  # noqa: E402
    from app import ocr_vlm as OV  # noqa: E402

    logs = []
    _orig_log = c.log
    c.log = lambda m, *a, **k: logs.append(m)
    with patch.object(OV, "shutdown_all", lambda *a, **k: calls_sd.append(1)), \
            patch.object(MS, "delete", lambda pid: calls_del.append(pid)), \
            patch.object(G.App, "_gui_busy", lambda self: True):
        c._ocrm_delete("ocr_vlm_lighton1b")
    check("E4 dang dich: Xoa mo hinh OCR KHONG tat server / KHONG xoa",
          not calls_sd and not calls_del, f"sd={calls_sd} del={calls_del}")
    check("E5 dang dich: 1 cau giai thich (nhat ky)", any(c.t("ocr_del_busy") in m for m in logs), str(logs[-2:]))
    with patch.object(OV, "shutdown_all", lambda *a, **k: calls_sd.append(1)), \
            patch.object(MS, "delete", lambda pid: calls_del.append(pid)), \
            patch.object(G.App, "_gui_busy", lambda self: False):
        c._ocrm_delete("ocr_vlm_lighton1b")
    check("E6 khong dich: Xoa van chay binh thuong", calls_sd == [1] and calls_del == ["ocr_vlm_lighton1b"],
          f"sd={calls_sd} del={calls_del}")
    # ---- Office tom tat theo ngon ngu (MAJOR-7)
    orep = {"kind": "docx", "file": "Hồ sơ.docx", "translated": 7, "skipped": 1,
            "warnings": ["3 đoạn dịch offline — sẽ tự dịch lại bằng Google khi có mạng",
                         "1 đoạn giữ nguyên bản gốc vì số trong bản dịch không khớp bản gốc",
                         "Khong dich duoc tieu de bieu do: KeyError x"]}
    for lg in ("en", "fr"):
        c._lang = lg
        ot = c._office_report_text(orep)
        check(f"E7 {lg}: tom tat file Office khong con tieng Viet (co/khong dau)",
              not VI.search(ot.replace("Hồ sơ.docx", "")) and "Da dich" not in ot and "Canh bao" not in ot
              and "Khong dich" not in ot, ot)
    c._lang = "vi"
    ot = c._office_report_text(orep)
    check("E8 vi: tom tat co dau day du", "Đã dịch: 7" in ot and "Cảnh báo (3):" in ot, ot)
    # ---- MAJOR-6 GUI
    upg = []
    _orig_upg = c.translator.upgrade_offline_blocks
    c.translator.upgrade_offline_blocks = lambda *a, **k: upg.append(1) or "started"
    c.settings["offline_only"] = False
    config.apply_translate_mode(c.settings, "online_only")
    _priv_jobs = [j for j in store.list(include_offline_only=True) if OP.is_offline_only_job(j)]
    check("E9 tien de: co viec 'chi offline' trong kho", len(_priv_jobs) >= 1)
    for j in store.list():
        store.remove(j["key"])  # chi giu viec 'chi offline'
    c._pending_upgrade_tick()
    check("E10 GUI o che do (1): tick nang cap KHONG chay voi viec 'chi offline'", not upg, str(upg))
    config.apply_translate_mode(c.settings, "offline_only")
    logs.clear()
    with patch.object(c, "_tm_offer_offline", lambda *a, **k: None):
        c._set_translate_mode("online_only", origin="settings")
    c.update()
    check("E11 doi tu (3) sang (1): bao 1 cau 'file chi offline giu nguyen ban offline'",
          any(c.t("tm_offline_books_kept", n=len(_priv_jobs)) in m for m in logs), str(logs[-3:]))
    c._pending_upgrade_tick()
    check("E12 sau khi doi che do: van KHONG nang cap viec 'chi offline'", not upg, str(upg))
    c.translator.upgrade_offline_blocks = _orig_upg
    c.log = _orig_log
    c.destroy()

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
