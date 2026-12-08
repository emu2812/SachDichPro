"""1.6.8.2 (UNDERSTAND §8, parent 2026-12-08): che do (3) "Chỉ dịch offline" - 1 trang loi KHONG duoc chan moi file ra.

Loi cu (1.6.8.1 va truoc): cuoi dot chi ghi file khi KHONG con trang loi nao; trang loi -> hen tu dich tiep 60..480 s
KHONG gioi han -> o (3) bo dich offline tu choi TAT DINH -> 0 file ra, chay lai mai mai (PC 2026-12-08 IMGoffOLD/MIDchg2).

GUI THAT (Tk duoi xvfb), bo dich offline GIA (doan co "kilo" luon loi - nhu kiem tra chat luong loai E-TR-04),
tripwire mang, tu ghi PDF giu bo cuc BAT. File A (PDF chu, khong loi), B (PDF chu, trang 2 co doan "kilo"),
C (anh PNG, OCR gia, khong loi).

  User 2026-12-08 07:05: bo dich offline (nhu Google/Lens) la ben thu 3 -> loi chat luong la GIOI HAN: KHONG thu lai,
  giu goc + vang + 1 dong, giao file NGAY.
  F1 het dot DAU: A, C VA B deu co file dich (khong cho, khong thu lai).
  F2 B: doan "kilo" giu ban goc + to vang dac; cac doan khac dich.
  F3 khong hen tu dich tiep, so dot = 1 (khong chay lai); 1 dong trang thai noi ro.
  F4 0 request Google, 0 ket noi mang.
Chay: xvfb-run -a python tests/test_v1682_offline_final.py -> "PASSED n/m".  SD_SRC=<cay cu/hong> -> FAIL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import socket  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi"}, _f)

from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import translator as T  # noqa: E402
from app import google_batch as GB  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


NET_CALLS = []


def _net_trip(*a, **k):
    NET_CALLS.append(repr(a[1:] if len(a) > 1 else a)[:80])
    raise ConnectionError("TRIPWIRE mang")


GOOGLE = []
ARGOS = []
_lock = threading.Lock()


def fake_google(text, *a, **k):
    with _lock:
        GOOGLE.append(text)
    raise ConnectionError("khong duoc goi Google o che do (3)")


def fake_argos(text, src, dst, terms=None):
    with _lock:
        ARGOS.append(text)
    time.sleep(0.01)
    if "kilo" in text:
        raise RuntimeError("bo dich offline loi tat dinh (gia lap)")
    return "OFF: " + text


START_N = [0]
_orig_start = G.App._start_job


def _count_start(self, *a, **k):
    START_N[0] += 1
    return _orig_start(self, *a, **k)


_PATCHES = [
    patch.object(T, "_google_translate", side_effect=fake_google),
    patch.object(T, "_argos_translate", side_effect=fake_argos),
    patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: True),
    patch.object(OP, "MIN_PROBE_GAP", 1.0),
    patch.object(OP, "NETWORK_PROBE_GAP", 1.0),
    patch.object(GB.GOOGLE_PACE, "GAP", 0.0),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(G.App, "_auto_resume_delay_s", lambda self: 12),  # hen nhanh (that: 60..480 s)
    patch.object(G.App, "_start_job", _count_start),
    patch.object(G, "open_path", lambda p: True),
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
IMG_TEXT = "CImg alpha the weather is pleasant.\n\nCImg bravo the weather is pleasant."


def fake_ocr(img, src, opts, tess=None, *a, **k):
    t = IMG_TEXT
    return {"text": t, "avg_conf": 95.0, "warnings": [], "low_conf_words": [], "engine": "gia", "columns": 1,
            "prep": {"steps": []},
            "blocks": [{"text": p, "words": [{"text": w, "conf": 95} for w in p.split()]} for p in t.split("\n\n")]}


G.ocr_page = fake_ocr
G.load_image = lambda p, *a, **k: Image.new("RGB", (50, 50), "white")

NAMES = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot"]


def make_pdf(work, tag, bad=False):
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


def idle(app):
    lt = getattr(app, "_layout_thread", None)
    return job_done(app) and not (lt is not None and lt.is_alive())


def outs(work):
    return sorted(f for f in os.listdir(work) if "-vi" in f)


def yellow_under(path, pg, needle):
    """True khi chu `needle` co tren trang va co hinh to mau vang (r,g >=0.85, b<=0.45) phu len vung chu do."""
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


def main():
    work = tempfile.mkdtemp(prefix="m3fin ")
    a = G.App()
    a.layout_var.set(True)
    a.update()
    a.settings.update({"translate_delay": 0, "medical_glossary": False, "specialty": "general", "src_lang": "en",
                       "dst_lang": "vi"})
    config.apply_translate_mode(a.settings, "offline_only")
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    a._refresh_mode_badge()
    a._ms_missing_for_job = lambda: []
    a.files = []
    fa = make_pdf(work, "A_ok")
    fb = make_pdf(work, "B_bad", bad=True)
    fc = os.path.join(work, "C_img.png")
    Image.new("RGB", (400, 300), "white").save(fc)
    a.add_paths([fa, fb, fc])
    a._start_job()
    pump(a, lambda: job_done(a), 120)
    pump(a, lambda: idle(a) and all(any(f.startswith(x) for f in outs(work)) for x in ("A_ok-vi", "B_bad-vi", "C_img-vi")),
         120)
    o1 = outs(work)
    check("F1 het dot dau: A (khong loi) da co file dich ngay", any(f.startswith("A_ok-vi") for f in o1), o1)
    check("F1 het dot dau: anh C (khong loi) da co file dich ngay", any(f.startswith("C_img-vi") for f in o1), o1)
    bout = [f for f in o1 if f.startswith("B_bad-vi") and f.endswith(".pdf")]
    check("F1 het dot dau: B (co doan offline loi) cung duoc giao ngay, khong thu lai", bool(bout) and START_N[0] == 1,
          (START_N[0], o1))
    if bout:
        bp = os.path.join(work, bout[0])
        t2 = _blocks_text(bp, 1)
        check("F2 B trang 2: doan 'kilo' giu ban goc", "B_bad kilo the weather" in t2, t2[:300])
        ok, why = yellow_under(bp, 1, "kilo")
        check("F2 B trang 2: doan giu goc to vang dac", ok, why)
        t1 = _blocks_text(bp, 0)
        check("F2 B trang 1: cac doan khac da dich (OFF:)", t1.count("OFF:") >= 3, t1[:300])
    pump(a, lambda: False, 1.0)
    st = a.status_var.get()
    if os.environ.get("M3_DBG"):
        print("DBG ST", st, "\nDBG LOG", a.log_text.get("1.0", "end")[-2500:], flush=True)
    check("F3 1 dong trang thai noi ro doan giu goc", a.t("status_m3_kept_final", n=1) in st, st)
    # cho them: khong duoc chay lai nua
    pump(a, lambda: False, 20)
    check("F3 khong con hen tu dich tiep", not getattr(a, "_auto_resume_action", None)
          and not getattr(a, "_auto_resume_after_id", None), getattr(a, "_auto_resume_action", None))
    check("F3 tong so dot = 1 (khong thu lai, khong chay lai)", START_N[0] == 1, START_N[0])
    check("F3 B trang thai khong con 'loi dich'", a.file_statuses.get(fb) != G.FILE_STATUS_TRANSLATE_ERROR,
          a.file_statuses.get(fb))
    check("F4 0 request Google", not GOOGLE, GOOGLE[:2])
    check("F4 tripwire 0 ket noi mang", not NET_CALLS, NET_CALLS[:2])
    a._cancel_auto_resume()
    a.destroy()


try:
    main()
except Exception as _e:  # noqa: BLE001
    import traceback

    traceback.print_exc()
    check("kich ban chay het (khong loi harness)", False, repr(_e))
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
