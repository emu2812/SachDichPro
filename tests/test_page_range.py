"""RANGE (v1.6.7): dich theo KHOANG TRANG.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_page_range.py
        -> "PASSED n/m". Khong can mang.

App THAT + duong dich THAT (_start_job/_run_job/_process_pdf_page/translate_pdf_layout)
- chi thay engine cuoi: T._google_translate (Google gia, DEM tung lan goi) va
T._argos_translate (offline gia, dem). TRIPWIRE socket: moi ket noi mang that bi
chan + ghi lai -> cuoi file phai = 0. Moi trang PDF co dau "Mk<tag>P<so trang>"
-> biet chinh xac trang nao da bi gui di dich.

  L  logic app/page_range.py (cu phap, gop, nguoc, 0, chu la, rong, ngoai so trang,
     "Tat ca" 3 ngon ngu, chuoi chuan, cat, phan bu)
  E  translate_pdf_layout + page_range: file du trang, trang ngoai khoang giu
     nguyen, 0 lan gui trang ngoai khoang, muc luc chi dich muc trong khoang,
     scan chi OCR trang trong khoang, khoang hong -> tu choi
  G  GUI: o "Trang:" mac dinh "Tat ca"; sai -> bao ro, KHONG bat dau; dich khoang
     -> chi trang do, "Xong khoang da chon" (khong "100%"), bao cao/T5 ghi ro,
     tu ghi PDF du trang; dich khoang khac dung lai (dem loi goi), ke ca sau
     khi tat ung dung; doi khoang khi Tam dung; Tam dung -> tat -> mo lai ->
     Tiep tuc (va --resume / tu dich tiep) giu khoang; che do (3) + khoang;
     dot nhieu file (cat / bo qua / khong file nao); OCR scan chi trang trong
     khoang; PendingUpgrades giu khoang; settings unknown; i18n vi/en/fr.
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
from app import page_range as PR  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# ====================================================================== L. logic
print("== L. logic app/page_range.py ==")


def perr(text, n=None):
    try:
        PR.parse(text, n)
        return None
    except PR.RangeError as e:
        return e.code


check("L1 '1-50' -> 50 trang 0..49", PR.parse("1-50") == set(range(50)))
check("L2 '120-130'", PR.parse("120-130") == set(range(119, 130)))
check("L3 '1,3,5-9'", PR.parse("1,3,5-9") == {0, 2, 4, 5, 6, 7, 8})
check("L4 khoang trang + en-dash + em-dash", PR.parse(" 1 – 3 , 5—6 ") == {0, 1, 2, 4, 5})
check("L5 trung/chong -> gop", PR.to_spec(PR.parse("1-5,3-9,9,2")) == "1-9")
check("L6 nguoc '50-1' -> reversed", perr("50-1") == "reversed")
check("L7 trang 0 -> zero", perr("0-3") == "zero" and perr("0") == "zero")
check("L8 chu la -> bad", perr("abc") == "bad" and perr("1-3x") == "bad" and perr("1..3") == "bad"
      and perr("-5") == "bad" and perr("1-2-3") == "bad")
check("L9 rong -> empty", perr("") == "empty" and perr("   ") == "empty" and perr(",,") == "empty")
check("L10 ngoai so trang -> beyond", perr("1-500", 300) == "beyond" and perr("301", 300) == "beyond")
check("L11 dung so trang cuoi duoc", PR.parse("300", 300) == {299})
check("L12 'Tat ca' 3 ngon ngu + khong dau + '*'",
      all(PR.parse(x) is None for x in ("Tất cả", "tat ca", "All", "TOUTES", "*", "  tất   cả ")))
check("L13 dau phay thua bo qua", PR.parse("1,,3,") == {0, 2})
check("L14 to_spec/display", PR.to_spec({0, 1, 2, 4, 7, 8}) == "1-3,5,8-9" and PR.display({0, 1, 2, 4}) == "1–3, 5")
check("L15 from_spec cat ve so trang", PR.from_spec("1-10", 4) == {0, 1, 2, 3} and PR.from_spec("") is None)
check("L16 clip + complement", PR.clip({0, 5, 9}, 6) == ({0, 5}, 1) and PR.complement({1, 2}, 4) == {0, 3})
check("L17 so khong lo -> bad (khong treo)", perr("1-99999999") == "bad")
try:
    PR.from_spec("9-1")
    check("L18b from_spec('9-1') raise", False)
except PR.RangeError:
    check("L18b from_spec('9-1') raise", True)

# ====================================================================== tripwire + engine gia
NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.google_try = []
        self.argos_try = []
        self.google_down = False
        self.hold_mark = None
        self.hit = threading.Event()
        self.release = threading.Event()

    def _hold(self, text):
        if self.hold_mark and self.hold_mark in text and not self.hit.is_set():
            self.hit.set()
            self.release.wait(30)

    def google(self, text, src, dst, *a, **k):
        down = self.google_down
        with self.lock:
            self.google_try.append(text)
        self._hold(text)
        time.sleep(0.01)
        if down:
            raise ConnectionError("Không kết nối được mạng (giả lập)")
        return "GG: " + text

    def argos(self, text, src, dst, terms=None):
        with self.lock:
            self.argos_try.append(text)
        self._hold(text)
        time.sleep(0.01)
        return "OFF: " + text


WW = {"w": World()}
DIALOGS = []
OPENS = []
NOTIFY = []
_PATCHES = [
    patch.object(T, "_google_translate", side_effect=lambda *a, **k: WW["w"].google(*a, **k)),
    patch.object(T, "_argos_translate", side_effect=lambda *a, **k: WW["w"].argos(*a, **k)),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(OP, "MIN_PROBE_GAP", 1.0),
    patch.object(OP, "NETWORK_PROBE_GAP", 1.0),
    patch.object(G, "open_path", lambda p: OPENS.append(p) or True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: DIALOGS.append(("info", a))),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: DIALOGS.append(("warn", a))),
    patch.object(G.messagebox, "showerror", lambda *a, **k: DIALOGS.append(("error", a))),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: DIALOGS.append(("ask", a)) and False),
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

WORK = tempfile.mkdtemp(prefix="range ")


def make_pdf(tag, n, toc=False):
    path = os.path.join(WORK, f"sach_{tag}.pdf")
    d = fitz.open()
    for pg in range(n):
        page = d.new_page(width=595, height=842)
        y = 90
        for k in range(2):
            txt = f"Mk{tag}P{pg + 1} item{k} the weather is pleasant in the old garden today."
            page.insert_textbox(fitz.Rect(72, y, 520, y + 40), txt, fontsize=11, fontname="helv")
            y += 140
    if toc:
        d.set_toc([[1, f"Chapter one Mk{tag}T{p + 1}", p + 1] for p in range(n)])
    d.save(path)
    d.close()
    return path


def make_scan_pdf(tag, n):
    """PDF chi co anh (scan) n trang."""
    path = os.path.join(WORK, f"scan_{tag}.pdf")
    src = fitz.open()
    for pg in range(n):
        p = src.new_page(width=300, height=400)
        p.insert_text((40, 80), f"Scan page {pg + 1} text", fontsize=14)
    d = fitz.open()
    for pg in range(n):
        pix = src[pg].get_pixmap(dpi=72)
        page = d.new_page(width=300, height=400)
        page.insert_image(page.rect, pixmap=pix)
    d.save(path)
    d.close()
    src.close()
    return path


def sent_pages(texts, tag):
    """Tap so trang (1-based) co doan bi gui di dich (theo dau Mk<tag>P<n>)."""
    out = set()
    for t in texts:
        for m in re.finditer(rf"Mk{tag}P(\d+)\b", t):
            out.add(int(m.group(1)))
    return out


def pdf_pages_text(p):
    d = fitz.open(p)
    try:
        return [pg.get_text() for pg in d]
    finally:
        d.close()


# ====================================================================== E. translate_pdf_layout + khoang
print("== E. xuat PDF giu bo cuc theo khoang ==")
WW["w"] = World()
_tr = T.Translator(dict(config.load_settings(), translate_delay=0, google_batch=False, medical_glossary=False))
_tr._use_browser = lambda: False
srcE = make_pdf("E", 5, toc=True)
dstE = os.path.join(WORK, "E-vi.pdf")
_optsE = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "page_range": "2,4",
          "overwrite": True, "ocr_engine": "auto"}
repE = PT.translate_pdf_layout(srcE, dstE, _tr, _optsE)
_txt = pdf_pages_text(dstE)
_srct = pdf_pages_text(srcE)
check("E1 file ket qua du 5 trang", len(_txt) == 5, str(len(_txt)))
check("E2 trang 1,3,5 giu NGUYEN ban goc", all(_txt[i] == _srct[i] for i in (0, 2, 4)))
check("E3 trang 2,4 da dich", all("GG" in _txt[i] or _txt[i] != _srct[i] for i in (1, 3)))
check("E4 0 lan gui trang ngoai khoang (tripwire)", sent_pages(WW["w"].google_try, "E") == {2, 4},
      str(sent_pages(WW["w"].google_try, "E")))
check("E5 bao cao: pages_out_of_range = [1,3,5]", repE.get("pages_out_of_range") == [1, 3, 5],
      str(repE.get("pages_out_of_range")))
_ol = repE.get("outline") or {}
_toc_sent = {int(m) for t in WW["w"].google_try for m in re.findall(r"MkET(\d+)", t)}
check("E6 muc luc: chi dich muc tro trang 2,4; muc khac giu goc, khong tinh 'chua dich'",
      _toc_sent == {2, 4} and _ol.get("out_of_range") == 3 and not _ol.get("kept"), f"{_toc_sent} {_ol}")
_fmt = PT.format_layout_report(repE, "vi")
check("E7 bao cao ghi 'chua dich theo lua chon cua ban (khong phai loi)'",
      "chưa dịch theo lựa chọn của bạn" in _fmt and "1, 3, 5" in _fmt, _fmt[:300])
check("E7b bao cao en/fr", "as you chose" in PT.format_layout_report(repE, "en")
      and "selon votre choix" in PT.format_layout_report(repE, "fr"))
WW["w"] = World()
repE2 = PT.translate_pdf_layout(srcE, os.path.join(WORK, "E2-vi.pdf"), _tr, dict(_optsE, page_range=""))
check("E8 page_range '' -> dich ca cuon (hanh vi cu)", not repE2.get("pages_out_of_range"))
try:
    PT.translate_pdf_layout(srcE, os.path.join(WORK, "E3-vi.pdf"), _tr, dict(_optsE, page_range="5-1"))
    check("E9 khoang hong -> tu choi (khong dich ca cuon)", False)
except PR.RangeError:
    check("E9 khoang hong -> tu choi (khong dich ca cuon)", not os.path.exists(os.path.join(WORK, "E3-vi.pdf")))
# scan: chi OCR trang trong khoang
from app import ocr_engine as OE  # noqa: E402
from app import pdf_tools as PTL  # noqa: E402

RENDER = []
_orig_render = PTL.pdf_render_page


def _spy_render(path, pg, *a, **k):
    RENDER.append((os.path.basename(path), pg))
    return _orig_render(path, pg, *a, **k)


def _fake_ocr(img, src, opts, tess=None):
    return {"text": "", "blocks": [], "warnings": [], "avg_conf": 0, "low_conf_words": [], "engine": "fake",
            "columns": 1, "prep": {"steps": []}}


scanE = make_scan_pdf("E", 4)
with patch.object(PTL, "pdf_render_page", _spy_render), patch.object(OE, "ocr_page", _fake_ocr):
    try:
        PT.translate_pdf_layout(scanE, os.path.join(WORK, "scanE-vi.pdf"), _tr, dict(_optsE, page_range="3"))
    except Exception as _e:  # noqa: BLE001 - trang khong co chu: co the bi tu choi - chi dem OCR
        print("   (scan E: ", type(_e).__name__, ")")
check("E10 scan: chi render/OCR trang 3 (0-based 2)", sorted({p for _n, p in RENDER}) == [2], str(RENDER))


# ====================================================================== GUI helpers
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


def all_done(app):
    return (job_done(app) and getattr(app, "_layout_thread", None) is None
            and getattr(app, "_auto_export_pending", None) is None)


def mk_app(mode="online_only", layout=False, keep_files=False):
    a = G.App()
    a.layout_var.set(layout)
    a.update()
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi",
                       "save_location": "beside_source", "open_after": "none", "open_with": "",
                       "offline_fallback_policy": "offline", "auto_resume_reboot": True})
    config.apply_translate_mode(a.settings, mode)
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_mode_badge()
    a._ms_missing_for_job = lambda: []
    a._attn_notify = lambda kind, body=None, **k: NOTIFY.append((kind, body))
    if not keep_files:  # mo lai khi con dot tam dung: giu file _load_resume_state da dua vao
        a.files = []
    return a


def close(app):
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass


def pages_of(app, path):
    return sorted(p.get("page_in_file") for p in app.pages if p.get("source") == path)


def warn_texts():
    return " | ".join(str(a[1]) if len(a) > 1 else str(a) for k, a in DIALOGS if k == "warn")


# ====================================================================== G1-G2: o + kiem hop le
print("== G1-G2: o 'Trang:' + kiem hop le truoc khi dich ==")
a = mk_app()
check("G1 o 'Trang:' co, mac dinh 'Tất cả', bam duoc",
      a.range_combo.get() == "Tất cả" and a._range_lbl.cget("text") == "Trang:"
      and str(a.range_combo.cget("state")) == "normal")
check("G1b o nam trong hang nut the '1. Sách cần dịch' (khong them hang)",
      a._range_frame.master is a._queue_bar)
p5 = make_pdf("A", 5)
a.add_paths([p5])
BAD = [("50-1", "bị ngược"), ("abc", "không phải số trang"), ("", "đang trống"), ("0", "từ 1"),
       ("1-9", "chỉ có 5 trang"), ("2-3x", "không phải số trang"), ("6", "chỉ có 5 trang")]
for txt, frag in BAD:
    WW["w"] = World()
    DIALOGS.clear()
    a.range_combo.set(txt)
    a._start_job()
    a.update()
    started = bool(a.job_thread and a.job_thread.is_alive()) or bool(WW["w"].google_try)
    w = warn_texts()
    check(f"G2 '{txt}' -> bao ro ({frag}) + KHONG bat dau", (not started) and frag in w
          and "Chưa bắt đầu dịch" in w, f"started={started} w={w[:160]}")
pump(a, lambda: job_done(a), 5)
check("G2b sau loi: chua co trang nao, khong goi dich", not a.pages and not WW["w"].google_try)

# ====================================================================== G3: dich khoang
print("== G3: dich khoang 2-4 (go '2-3, 3–4') ==")
WW["w"] = World()
NOTIFY.clear()
a.range_combo.set("2-3, 3–4")
a._start_job()
check("G3a dang dich -> o Trang khoa", str(a.range_combo.cget("state")) == "disabled")
ok = pump(a, lambda: job_done(a), 90)
check("G3b dot xong", ok)
check("G3c chi trang 2-4 (0-based 1..3) trong ket qua", pages_of(a, p5) == [1, 2, 3], str(pages_of(a, p5)))
check("G3d tripwire: chi gui trang 2,3,4", sent_pages(WW["w"].google_try, "A") == {2, 3, 4},
      str(sent_pages(WW["w"].google_try, "A")))
_st = a.status_var.get()
_pl = a.progress_label.cget("text")
check("G3e thanh trang thai 'Xong khoảng đã chọn (trang 2–4)' + 'trang 1, 5 chưa dịch theo lựa chọn'",
      "Xong khoảng đã chọn (trang 2–4)" in _st and "trang 1, 5 chưa dịch theo lựa chọn của bạn" in _st, _st)
check("G3f KHONG '100%' (ca thanh trang thai lan nhan tien do)", "100%" not in _st and "100%" not in _pl, _pl)
check("G3g o chuan hoa '2-4' + mo lai sau dot", a.range_combo.get() == "2-4"
      and str(a.range_combo.cget("state")) == "normal", a.range_combo.get())
check("G3h file KHONG bi tinh loi/chua dich", a.file_statuses.get(p5) == G.FILE_STATUS_DONE, a.file_statuses.get(p5))
a._show_report(silent=True)
check("G3i ket luan bao cao: 'Xong khoảng đã chọn' (khong 'mọi đoạn đã được dịch (5/5'))",
      a._report_verdict[0].startswith("✓ Xong khoảng đã chọn") and a._report_verdict[1], str(a._report_verdict))
a._attn_batch_end([])
check("G3j thong bao xong (T5): 'xong khoảng trang đã chọn (2–4)'",
      NOTIFY and "khoảng trang đã chọn (2–4)" in str(NOTIFY[-1][1]), str(NOTIFY[-1:]))
check("G3k nhat ky ghi khoang", "Khoảng trang: 2–4" in a.log_text.get("1.0", "end"))

WW["w"] = World()
a.range_combo.set("Tất cả")
a._start_job(resume=True)  # tu dich lai cung dot (sau xac minh / nang cap / hen gio)
ok = pump(a, lambda: job_done(a), 90)
check("G3l tu dich lai (resume) giu khoang cua dot du o da bi sua: trang 2-4, 0 lan gui trang 1,5",
      ok and pages_of(a, p5) == [1, 2, 3] and not (sent_pages(WW["w"].google_try, "A") & {1, 5})
      and a.range_combo.get() == "2-4", f"{pages_of(a, p5)} {sent_pages(WW['w'].google_try, 'A')}")

# ====================================================================== G4: dich khoang khac -> dung lai
print("== G4: dich khoang khac dung lai phan da dich ==")
WW["w"] = World()
a.range_combo.set("Tất cả")
a._start_job()
ok = pump(a, lambda: job_done(a), 90)
check("G4a 'Tất cả' sau dot 2-4: chi gui trang MOI 1,5 (dem loi goi)",
      ok and sent_pages(WW["w"].google_try, "A") == {1, 5}, str(sent_pages(WW["w"].google_try, "A")))
check("G4b ket qua du 5 trang dung thu tu", pages_of(a, p5) == [0, 1, 2, 3, 4], str(pages_of(a, p5)))
check("G4c nhat ky 'Dùng lại 3 trang'", "Dùng lại 3 trang đã dịch" in a.log_text.get("1.0", "end"))
check("G4d du ca cuon -> '100% — Hoàn thành' (binh thuong)", a.progress_label.cget("text").startswith("100%"),
      a.progress_label.cget("text"))
close(a)

# ====================================================================== G5: tu ghi PDF du trang + dung lai sau khi tat
print("== G5: tu ghi PDF giu bo cuc du moi trang + dung lai sau khi tat ung dung ==")
WW["w"] = World()
pB = make_pdf("B", 4)
a = mk_app(layout=True)
a.add_paths([pB])
a.range_combo.set("1-2")
a._start_job()
ok = pump(a, lambda: all_done(a), 150)
pump(a, lambda: False, 0.3)
outB = a._job_outputs[-1] if a._job_outputs else None
check("G5a dot 1-2 xong + tu ghi ban dich", ok and outB and os.path.exists(outB), str(outB))
if outB and os.path.exists(outB):
    _t, _s = pdf_pages_text(outB), pdf_pages_text(pB)
    check("G5b ban dich du 4 trang; trang 3,4 giu NGUYEN goc; trang 1,2 da dich",
          len(_t) == 4 and _t[2] == _s[2] and _t[3] == _s[3] and _t[0] != _s[0] and _t[1] != _s[1])
check("G5c ca dot + xuat: 0 lan gui trang 3,4", not (sent_pages(WW["w"].google_try, "B") & {3, 4}),
      str(sent_pages(WW["w"].google_try, "B")))
close(a)
WW["w"] = World()
a = mk_app(layout=True)
a.add_paths([pB])
a.range_combo.set("3-4")
a._start_job()
ok = pump(a, lambda: all_done(a), 150)
pump(a, lambda: False, 0.3)
check("G5d mo lai ung dung, dich 3-4: chi gui trang 3,4 (trang 1,2 dung lai tu lan truoc)",
      ok and sent_pages(WW["w"].google_try, "B") == {3, 4}, str(sent_pages(WW["w"].google_try, "B")))
check("G5e ket qua co du trang 1-4", pages_of(a, pB) == [0, 1, 2, 3], str(pages_of(a, pB)))
outB2 = a._job_outputs[-1] if a._job_outputs else None
if outB2 and os.path.exists(outB2):
    _t, _s = pdf_pages_text(outB2), pdf_pages_text(pB)
    check("G5f ban dich moi: ca 4 trang da dich, khong ghi de ban cu", all(_t[i] != _s[i] for i in range(4))
          and outB2 != outB and os.path.exists(outB), f"{outB2} vs {outB}")
else:
    check("G5f ban dich moi: ca 4 trang da dich, khong ghi de ban cu", False, str(outB2))
check("G5g du ca cuon (dung lai + moi) -> 100% binh thuong", a.progress_label.cget("text").startswith("100%"),
      a.progress_label.cget("text"))
close(a)

# ====================================================================== G6: doi khoang khi Tam dung
print("== G6: doi khoang khi Tam dung ==")
WW["w"] = World()
pC = make_pdf("C", 6)
a = mk_app()
a.add_paths([pC])
a.range_combo.set("1-3")
WW["w"].hold_mark = "MkCP2 item0"
a._start_job()
check("G6a dot toi trang 2 (dang bay)", pump(a, WW["w"].hit.is_set, 60))
a.btn_pause.invoke()
WW["w"].release.set()
pump(a, lambda: False, 1.0)
check("G6b Tam dung -> o Trang mo lai (doi duoc)", str(a.range_combo.cget("state")) == "normal")
DIALOGS.clear()
a.range_combo.set("9-1")
r = a._resume_job()
check("G6c sua sai '9-1' + Tiep tuc -> bao ro, VAN tam dung", r is False and a._user_pause.is_set()
      and "bị ngược" in warn_texts(), warn_texts()[:120])
a.range_combo.set("1-3,5-6")
r = a._resume_job()
check("G6d sua '1-3,5-6' + Tiep tuc -> chay tiep", r is True and not a._user_pause.is_set())
ok = pump(a, lambda: job_done(a), 90)
check("G6e ket qua = trang 1,2,3,5,6 (khoang moi)", pages_of(a, pC) == [0, 1, 2, 4, 5], str(pages_of(a, pC)))
check("G6f 0 lan gui trang 4", 4 not in sent_pages(WW["w"].google_try, "C"), str(sent_pages(WW["w"].google_try, "C")))
check("G6g nhat ky 'Đổi khoảng trang: 1–3 → 1–3, 5–6'",
      "Đổi khoảng trang: 1–3 → 1–3, 5–6" in a.log_text.get("1.0", "end"))
_st = a.status_var.get()
check("G6h 'Xong khoảng đã chọn' ghi dung trang 4 chua dich", "trang 4 chưa dịch theo lựa chọn" in _st, _st)
# thu hep khoang khi tam dung: trang dang bay van xong, trang sau khong lam
WW["w"] = World()
pC2 = make_pdf("D", 4)
a.files = []
a.add_paths([pC2])
a.range_combo.set("Tất cả")
WW["w"].hold_mark = "MkDP2 item0"
a._start_job()
pump(a, WW["w"].hit.is_set, 60)
a.btn_pause.invoke()
WW["w"].release.set()
pump(a, lambda: False, 1.0)
a.range_combo.set("1")
a._resume_job()
pump(a, lambda: job_done(a), 90)
check("G6i thu hep '1' khi tam dung o trang 2: trang 2 (dang do) giu, trang 3-4 khong dich",
      pages_of(a, pC2) == [0, 1] and not (sent_pages(WW["w"].google_try, "D") & {3, 4}),
      f"{pages_of(a, pC2)} {sent_pages(WW['w'].google_try, 'D')}")
close(a)

# ====================================================================== G7: Tam dung -> tat -> mo lai giu khoang; --resume
print("== G7: tat ung dung khi Tam dung -> mo lai / tu dich tiep giu khoang ==")
for variant in ("tiep_tuc", "tu_dich_tiep"):
    WW["w"] = World()
    tag = "R" if variant == "tiep_tuc" else "S"
    pR = make_pdf(tag, 5)
    a = mk_app()
    a.add_paths([pR])
    a.range_combo.set("2-4")
    WW["w"].hold_mark = f"Mk{tag}P3 item0"
    a._start_job()
    pump(a, WW["w"].hit.is_set, 60)
    a.btn_pause.invoke()
    WW["w"].release.set()
    pump(a, lambda: False, 1.0)
    with open(a._resume_state_path(), encoding="utf-8") as fh:
        _stj = json.load(fh)
    check(f"G7a[{variant}] paused_job.json giu page_range '2-4'", (_stj.get("opts") or {}).get("page_range") == "2-4",
          str((_stj.get("opts") or {}).get("page_range")))
    a._stop_job()
    pump(a, lambda: job_done(a), 30)
    close(a)
    WW["w"] = World()
    b = mk_app(keep_files=True)
    pump(b, lambda: False, 0.5)
    check(f"G7b[{variant}] mo lai: o Trang hien '2-4'", b.range_combo.get() == "2-4", b.range_combo.get())
    if variant == "tiep_tuc":
        b._resume_job()
    else:
        b._ar_fire()  # (D) duong --resume: het dem nguoc -> Tiep tuc dung cho
    ok = pump(b, lambda: job_done(b), 90)
    check(f"G7c[{variant}] tiep tuc dung khoang: ket qua trang 2-4", ok and pages_of(b, pR) == [1, 2, 3],
          str(pages_of(b, pR)))
    check(f"G7d[{variant}] 0 lan gui trang 1,5 sau khi mo lai",
          not (sent_pages(WW["w"].google_try, tag) & {1, 5}), str(sent_pages(WW["w"].google_try, tag)))
    close(b)

# ====================================================================== G8: che do (3) + khoang
print("== G8: che do (3) + khoang ==")
WW["w"] = World()
pP = make_pdf("P", 4)
a = mk_app(mode="offline_only", layout=True)
a.add_paths([pP])
a.range_combo.set("2")
a._start_job()
ok = pump(a, lambda: all_done(a), 150)
check("G8a che do (3): 0 lan Google (ca dot + tu ghi PDF)", ok and not WW["w"].google_try, str(WW["w"].google_try[:2]))
check("G8b offline chi dich trang 2", sent_pages(WW["w"].argos_try, "P") == {2}, str(sent_pages(WW["w"].argos_try, "P")))
WW["w"] = World()
config.apply_translate_mode(a.settings, "online_only")
config.save_settings(a.settings)
a.range_combo.set("1-4")
# FIXM (user 2026-11-28 "bo phan bao ve rieng tu"): bam Dich lai o (1) -> dich theo che do HIEN
# TAI, khong hoi; trang 2 dich o (3) khong dung lai (dot moi khac che do) -> dich lai online.
a._start_job()
ok = pump(a, lambda: all_done(a), 150)
check("G8c doi sang (1) roi dich 1-4: khong hoi; trang 2 dich o (3) KHONG dung lai - dich lai online",
      ok and 2 in sent_pages(WW["w"].google_try, "P") and sent_pages(WW["w"].google_try, "P") >= {1, 2, 3, 4},
      str(sent_pages(WW["w"].google_try, "P")))
close(a)

# ====================================================================== G9: dot nhieu file
print("== G9: dot nhieu file - mot khoang chung ==")
WW["w"] = World()
pL, pS = make_pdf("L", 5), make_pdf("M", 2)
a = mk_app()
a.add_paths([pL, pS])
rv = a._range_validate([pL, pS], "2-4")
check("G9a cat theo file ngan hon -> 1 dong bao", rv is not None and len(rv[1]) == 1 and "sach_M.pdf" in rv[1][0]
      and "2 trang" in rv[1][0], str(rv))
a.range_combo.set("2-4")
a._start_job()
ok = pump(a, lambda: job_done(a), 90)
check("G9b file 5 trang -> trang 2-4; file 2 trang -> trang 2", ok and pages_of(a, pL) == [1, 2, 3]
      and pages_of(a, pS) == [1], f"{pages_of(a, pL)} {pages_of(a, pS)}")
check("G9c status nhieu file 'Xong khoảng trang đã chọn (2 file)'", "Xong khoảng trang đã chọn (2 file)"
      in a.status_var.get(), a.status_var.get())
WW["w"] = World()
# file MOI (file cu da dich trang 2-4 -> se duoc dung lai/gop, xem G4)
pL, pS = make_pdf("L2", 5), make_pdf("M2", 2)
a.files = []
a.add_paths([pL, pS])
rv = a._range_validate([pL, pS], "4-5")
check("G9d file khong co trang nao trong khoang -> bao 1 dong bo qua", rv is not None
      and any("bỏ qua" in n and "sach_M2.pdf" in n for n in rv[1]), str(rv))
a.range_combo.set("4-5")
a._start_job()
ok = pump(a, lambda: job_done(a), 90)
check("G9e file 2 trang bi bo qua (khong loi), file 5 trang -> trang 4-5", ok and pages_of(a, pS) == []
      and pages_of(a, pL) == [3, 4] and a.file_statuses.get(pS) == G.FILE_STATUS_SKIPPED,
      f"{pages_of(a, pL)} {pages_of(a, pS)} {a.file_statuses.get(pS)}")
check("G9f 0 lan gui file 2 trang", not sent_pages(WW["w"].google_try, "M2"))
DIALOGS.clear()
WW["w"] = World()
a.range_combo.set("7-9")
a._start_job()
a.update()
check("G9g khong file nao co trang trong khoang -> bao ro, KHONG bat dau",
      not (a.job_thread and a.job_thread.is_alive()) and "Không file PDF nào" in warn_texts()
      and not WW["w"].google_try, warn_texts()[:150])
rv = a._range_validate([pL, os.path.join(WORK, "x.docx")], "1-2")
check("G9h co file Word -> 1 dong 'chỉ áp dụng cho PDF'", rv is not None and any("chỉ áp dụng cho PDF" in n for n in rv[1]))
close(a)

# ====================================================================== G10: OCR scan chi trang trong khoang (GUI)
print("== G10: OCR scan trong dot dich chi trang trong khoang ==")
WW["w"] = World()
RENDER.clear()
scanG = make_scan_pdf("G", 4)
a = mk_app()
a.add_paths([scanG])
a.range_combo.set("2,4")
with patch.object(G, "pdf_render_page", _spy_render), patch.object(G, "ocr_page", _fake_ocr):
    a._start_job()
    ok = pump(a, lambda: job_done(a), 90)
check("G10a chi render/OCR trang 2,4 (0-based 1,3)", ok and sorted({p for _n, p in RENDER}) == [1, 3], str(RENDER))
close(a)

# ====================================================================== G11: PendingUpgrades giu khoang
print("== G11: N3/PendingUpgrades chi nang cap trong khoang ==")
_pu = OP.PendingUpgrades(os.path.join(WORK, "pending.json"))
_dst = os.path.join(WORK, "pu-vi.pdf")
with open(_dst, "wb") as fh:
    fh.write(b"%PDF-1.4 x")
_pu.record(srcE, _dst, {"src_lang": "en", "dst_lang": "vi", "page_range": "2-3"},
           {"offline_blocks": 2, "translated_blocks": 4, "offline_block_list": []}, mode="online_only")
_jobs = _pu.list()
check("G11a viec cho nang cap luu page_range '2-3'", _jobs and _jobs[0]["opts"].get("page_range") == "2-3", str(_jobs))
SEEN = {}


def _spy_fn(s, t, tr, o, tess=None):
    SEEN["opts"] = dict(o)
    return {"status": "error"}


OP.upgrade_job(_tr, _jobs[0], translate_fn=_spy_fn)
check("G11b nang cap chay voi DUNG khoang '2-3'", SEEN.get("opts", {}).get("page_range") == "2-3", str(SEEN))

# ====================================================================== G12: settings khong doc duoc
print("== G12: settings unknown ==")
WW["w"] = World()
a = mk_app()
a.add_paths([p5])
a.range_combo.set("1-2")
a.settings["_settings_unreadable"] = True
DIALOGS.clear()
with patch.object(G.App, "_show_settings_locked", lambda self: DIALOGS.append(("locked", ()))):
    a._start_job()
a.update()
check("G12 settings khoa -> khong dich, khong goi Google (khoang khong vuot qua FIXC)",
      not (a.job_thread and a.job_thread.is_alive()) and not WW["w"].google_try
      and any(k == "locked" for k, _ in DIALOGS))
a.settings.pop("_settings_unreadable", None)
close(a)

# ====================================================================== G13: i18n + en/fr
print("== G13: i18n vi/en/fr ==")
_keys = [k for k in i18n.STRINGS["vi"] if k.startswith(("range_", "lbl_page_range", "log_range", "notify_body_range",
                                                         "report_verdict_range"))]
check("G13a khoa RANGE du vi/en/fr", len(_keys) >= 20 and all(k in i18n.STRINGS[lg] for lg in ("en", "fr") for k in _keys),
      str(len(_keys)))
check("G13b vi khong co chu 'app'", not any(re.search(r"\bapp\b", i18n.STRINGS["vi"][k]) for k in _keys))
with open(config.SETTINGS_PATH, encoding="utf-8") as fh:
    _sj = json.load(fh)
for lg, lbl, al in (("en", "Pages:", "All"), ("fr", "Pages :", "Toutes")):
    _sj["ui_lang"] = lg
    with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
        json.dump(_sj, fh)
    b = G.App()
    b.update()
    check(f"G13c {lg}: nhan '{lbl}' + mac dinh '{al}'", b._range_lbl.cget("text") == lbl and b.range_combo.get() == al,
          f"{b._range_lbl.cget('text')} {b.range_combo.get()}")
    b.add_paths([p5])
    DIALOGS.clear()
    b.range_combo.set("3-1")
    b._start_job()
    b.update()
    check(f"G13d {lg}: loi khoang bang {lg}", ("reversed" in warn_texts() if lg == "en" else "inversé" in warn_texts()),
          warn_texts()[:120])
    b.range_combo.set("Tất cả")  # nhan 'Tat ca' cua ngon ngu khac van hieu
    check(f"G13e {lg}: o 'Tất cả' (vi) van hieu la tat ca", b._range_validate([p5]) == ("", []))
    close(b)
_sj["ui_lang"] = "vi"
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as fh:
    json.dump(_sj, fh)

check("Z 0 ket noi mang that suot bo test", not NET_CALLS, str(NET_CALLS[:3]))
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(0 if not failed else 1)
