"""1.6.8.2 lan D - D11 / G-29 (GUI App THAT + duong dich THAT; chi thay yeu cau mang Google bang ham gia).
  D11a  MAT MANG giua dot 20 trang (tu trang 11, lau hon PATIENCE cua OutageBackoff) -> mang co lai -> dot TU dich tiep
        xong (khong bam gi), 20/20 trang dung thu tu, trang 1-10 KHONG gui lai, khong doan nao dich offline (Chi online)
  D11b mat mang NGAN (< PATIENCE) -> gui lai DUNG doan dang do, 20/20, moi doan thanh cong dung 1 lan
  D11c NGUOI DUNG SUA file nguon giua luc dich -> app khong ghi de file nguon, ban dich lay tu MOT phien ban (ban luc
        bat dau), khong lan 2 phien ban, file ra la file rieng
Chay: python tests/test_v1682_laneD_gui.py (can man hinh: Windows phien tuong tac / xvfb-run). SD_SRC=<cay> chay cay khac."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
import requests  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    # luat test PC: dat DUONG DAN Tesseract truoc (khong bao gio hien hop thoai 'Chua co Tesseract')
    _TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\tesseract\tesseract.exe",
                                                                  "/usr/bin/tesseract") if os.path.exists(p)), "")
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only", "tesseract_path": _TESS}, _f)

from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


class World:
    def __init__(self):
        self.lock = threading.Lock()
        self.ok = []      # doan Google tra loi THANH CONG
        self.tries = []   # moi lan goi (ca luc mat mang)
        self.argos = []
        self.down_mark = None   # chu xuat hien -> mat mang tu luc nay
        self.down_for = 0.0     # giay mat mang
        self.down_until = None
        self.on_ok = None

    def g(self, text, src, dst, *a, **k):
        with self.lock:
            self.tries.append(text)
            if self.down_mark and self.down_mark in text and self.down_until is None:
                self.down_until = time.monotonic() + self.down_for
            down = self.down_until is not None and time.monotonic() < self.down_until
        if down:
            raise requests.exceptions.ConnectionError("Max retries exceeded (simulated offline)")
        with self.lock:
            self.ok.append(text)
        if self.on_ok:
            self.on_ok(text)
        return "GG: " + text

    def o(self, text, src, dst, terms=None):
        with self.lock:
            self.argos.append(text)
        return "OFF: " + text


WW = {"w": World()}
_PATCHES = [
    patch.object(T, "_google_translate_once", side_effect=lambda *a, **k: WW["w"].g(*a, **k)),
    patch.object(T, "_argos_translate", side_effect=lambda *a, **k: WW["w"].o(*a, **k)),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(G, "open_path", lambda p: True),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "showerror", lambda *a, **k: None),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.messagebox, "askretrycancel", lambda *a, **k: False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _net_trip),
    patch.object(socket, "create_connection", _net_trip),
    patch.object(socket, "getaddrinfo", _net_trip),
]
for _p in _PATCHES:
    _p.start()
G.App._ATTN_API = None
# lich cho mat mang thu nho (cung logic, nhanh hon): 0.3 s -> ... -> toi da 1 s; het kien nhan sau 3 s
GB.GOOGLE_OUTAGE.FIRST_PAUSE = 0.3
GB.GOOGLE_OUTAGE.LONGEST_PAUSE = 1.0
GB.GOOGLE_OUTAGE.PATIENCE = 3.0
GB.GOOGLE_OUTAGE.reset()

WORK = tempfile.mkdtemp(prefix="ld11 ")
NATO = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima",
        "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango"]


def make_pdf(tag, n=20, word="weather"):
    path = os.path.join(WORK, f"Sách {tag}.pdf")
    d = fitz.open()
    paras = []
    for pg in range(n):
        page = d.new_page(width=595, height=842)
        txt = f"{tag} {NATO[pg]} the {word} is pleasant in the old garden today."
        paras.append(txt)
        page.insert_textbox(fitz.Rect(72, 90, 520, 140), txt, fontsize=11, fontname="helv")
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


def mk_app():
    a = G.App()
    a.update()
    a.layout_var.set(False)
    a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False,
                       "specialty": "general", "src_lang": "en", "dst_lang": "vi"})
    config.apply_translate_mode(a.settings, "online_only")
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_mode_badge()
    a._ms_missing_for_job = lambda: []
    a.files = []
    a._ar_ready = True
    return a


def paras_out(app, path):
    pages = sorted([p for p in app.pages if p.get("source") == path], key=lambda p: p.get("page_in_file") or 0)
    out = []
    for p in pages:
        out += [x for x in (p.get("trans") or "").split("\n\n") if x.strip()]
    return pages, out


def per_page_ok(w, tag):
    return {nm: sum(1 for t in w.ok if f"{tag} {nm} " in t) for nm in NATO}


# --------------------------------------------------------------- D11a mat mang lau (qua PATIENCE)
print("== D11a ==", flush=True)
pdf, paras = make_pdf("Lau")
WW["w"] = w = World()
w.down_mark, w.down_for = "Lau kilo ", 8.0
if os.environ.get("D11_DEBUG"):
    pdf, paras = make_pdf("Lau", n=2)  # trang 11 -> mat mang 8 s (> PATIENCE 3 s)
a = mk_app()
a.add_paths([pdf])
t0 = time.monotonic()
a._start_job()
done = pump(a, lambda: job_done(a) and a.job_thread is None and len(paras_out(a, pdf)[1]) >= 20, 150)
st = a.status_var.get()
_pg, outs = paras_out(a, pdf)
cnt = per_page_ok(w, "Lau")
if os.environ.get("D11_DEBUG"):
    print("LOG:", a.log_text.get("1.0", "end")[-3000:], "FILES:", a.files, "PAGES:", len(a.pages), flush=True)
check("D11a1 dot TU dich tiep xong sau khi mang co lai (khong bam gi)", done,
      (st, len(outs), getattr(a, "_paused", None), len(w.tries), len(w.ok)))
check("D11a2 du 20/20 trang, dung thu tu, ban Google", outs == ["GG: " + p for p in paras], outs[:3] + ["..."] + outs[-3:])
check("D11a3 trang 1-10 (xong truoc mat mang) moi trang Google dung 1 lan (khong gui lai)",
      all(cnt[nm] == 1 for nm in NATO[:10]), cnt)
check("D11a4 trang 11-20 moi trang thanh cong dung 1 lan (khong lap)", all(cnt[nm] == 1 for nm in NATO[10:]), cnt)
check("D11a5 da co mat mang that (trang 11 bi tu choi it nhat 1 lan) va 0 doan dich offline (Chi online)",
      sum(1 for t in w.tries if "Lau kilo " in t) > 1 and not w.argos, (len(w.tries), len(w.argos)))
check("D11a6 khong co ket noi mang that", not NET_CALLS, NET_CALLS)
print(f"   D11a: {round(time.monotonic() - t0, 1)} s, {len(w.tries)} lan goi, {len(w.ok)} thanh cong", flush=True)
a.destroy()

# --------------------------------------------------------------- D11b mat mang ngan
print("== D11b ==", flush=True)
GB.GOOGLE_OUTAGE.reset()
pdf, paras = make_pdf("Ngan")
WW["w"] = w = World()
w.down_mark, w.down_for = "Ngan kilo ", 1.5  # < PATIENCE
a = mk_app()
a.add_paths([pdf])
a._start_job()
done = pump(a, lambda: job_done(a) and a.job_thread is None and len(paras_out(a, pdf)[1]) >= 20, 120)
_pg, outs = paras_out(a, pdf)
cnt = per_page_ok(w, "Ngan")
check("D11b1 mat mang ngan -> dot xong, 20/20 dung thu tu", done and outs == ["GG: " + p for p in paras],
      (done, outs[:2], len(outs)))
check("D11b2 moi trang thanh cong dung 1 lan; trang 11 duoc gui lai (cung doan) sau khi co mang",
      all(v == 1 for v in cnt.values()) and sum(1 for t in w.tries if "Ngan kilo " in t) > 1, cnt)
check("D11b3 0 doan dich offline", not w.argos, w.argos[:3])
a.destroy()

# --------------------------------------------------------------- D11c user sua file nguon giua luc dich
print("== D11c ==", flush=True)
GB.GOOGLE_OUTAGE.reset()
pdf, paras = make_pdf("Sua")
_new_pdf, _new_paras = make_pdf("SuaB", word="storm")
NEW_BYTES = open(_new_pdf, "rb").read()
WW["w"] = w = World()
EDIT = {}


def _edit(text):
    if "Sua echo " in text and "done" not in EDIT:
        EDIT["done"] = True
        try:
            with open(pdf, "wb") as fh:  # nguoi dung luu de file nguon (Word / trinh sua PDF)
                fh.write(NEW_BYTES)
            EDIT["ok"] = True
        except OSError as e:  # Windows: file dang mo -> bi khoa la HOP LE (khong mat gi)
            EDIT["err"] = repr(e)


w.on_ok = _edit
a = mk_app()
a.add_paths([pdf])
a._start_job()
done = pump(a, lambda: job_done(a) and a.job_thread is None, 120)
_pg, outs = paras_out(a, pdf)
v_old = ["GG: " + p for p in paras]
v_new = ["GG: " + p for p in _new_paras]
check("D11c1 dot xong (khong treo / khong vo)", done, (a.status_var.get(), len(outs)))
_log = a.log_text.get("1.0", "end")
check("D11c2 ban dich lay tu MOT phien ban: file doi giua chung -> dich lai tu dau theo BAN MOI (20/20), khong lan 2 ban",
      outs == v_new, [o[:22] for o in outs[:7]])
check("D11c4 bao ro trong nhat ky (tieng Viet) file nguon vua bi sua -> dich lai theo ban moi",
      "vừa được sửa/lưu lại trong lúc dịch" in _log, _log[-400:])
_cnt_old = per_page_ok(w, "Sua")
check("D11c5 trang ban cu da dich (1..5) KHONG bi gui Google lai sau khi dich lai (moi doan cu dung 1 lan)",
      all(_cnt_old[nm] == 1 for nm in NATO[:5]), _cnt_old)
src_now = open(pdf, "rb").read()
check("D11c3 app KHONG ghi de file nguon nguoi dung (file nguon = dung ban nguoi dung da luu)",
      (EDIT.get("ok") and src_now == NEW_BYTES) or (not EDIT.get("ok") and src_now != NEW_BYTES), (EDIT, len(src_now)))
print(f"   D11c: sua file nguon: {EDIT}; ban dich = {'ban luc bat dau' if outs == v_old else 'ban moi' if outs == v_new else 'LAN'}",
      flush=True)
a.destroy()

# --------------------------------------------------------------- D11d nhu D11c nhung duong MAC DINH (PDF giu bo cuc)
print("== D11d ==", flush=True)
GB.GOOGLE_OUTAGE.reset()
pdf, paras = make_pdf("Bo")
_new_pdf, _new_paras = make_pdf("BoB", word="storm")
NEW_BYTES = open(_new_pdf, "rb").read()
WW["w"] = w = World()
EDIT = {}


def _edit2(text):
    if "Bo echo " in text and "done" not in EDIT:
        EDIT["done"] = True
        try:
            with open(pdf, "wb") as fh:
                fh.write(NEW_BYTES)
            EDIT["ok"] = True
        except OSError as e:
            EDIT["err"] = repr(e)


w.on_ok = _edit2
before = set(os.listdir(WORK))
a = mk_app()
a.layout_var.set(True)
a.add_paths([pdf])
a._start_job()
done = pump(a, lambda: job_done(a) and a.job_thread is None, 180)
pump(a, lambda: False, 1.0)
outs_pdf = [f for f in sorted(set(os.listdir(WORK)) - before) if f.lower().endswith(".pdf")]
txt = []
for f in outs_pdf:
    try:
        dd = fitz.open(os.path.join(WORK, f))
        txt = [" ".join(pg.get_text().split()) for pg in dd]
        dd.close()
        break
    except Exception as e:  # noqa: BLE001
        txt = ["ERR " + repr(e)]
has_old = [any(f"Bo {nm} " in t or f"Bo {nm} the" in t for t in txt) for nm in NATO]
has_new = [any(f"BoB {nm} " in t for t in txt) for nm in NATO]
check("D11d1 dot xong, co file PDF ra", done and bool(outs_pdf), (a.status_var.get(), outs_pdf))
check("D11d2 PDF ra lay tu MOT phien ban (khong lan ban cu / ban moi giua chung)",
      len(txt) == 20 and (all(has_old) and not any(has_new) or all(has_new) and not any(has_old)),
      (len(txt), sum(has_old), sum(has_new), [t[:60] for t in txt[:7]]))
src_now = open(pdf, "rb").read()
check("D11d3 app KHONG ghi de file nguon", (EDIT.get("ok") and src_now == NEW_BYTES) or (not EDIT.get("ok")), EDIT)
print(f"   D11d: sua file nguon: {EDIT}; cu {sum(has_old)} / moi {sum(has_new)} trang; file ra {outs_pdf}", flush=True)
a.destroy()

bad = [n for n, ok in R if not ok]
print(f"TONG: {len(R) - len(bad)}/{len(R)} OK", flush=True)
sys.exit(1 if bad else 0)
