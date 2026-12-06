"""1.6.8 lean 5: Dịch thử 3 trang + ước tính thời gian cả sách.
GUI thật (xvfb): _trial_start / _trial_finish / _auto_open_outputs (móc cuối đợt thật, cùng chỗ ngủ/tắt máy);
_start_job được thay bằng đợt giả (luồng chạy 0.3 s) để ghi lại ô "Trang:" lúc bấm - đường dịch thật đo trên PC.
Chạy: xvfb-run -a python tests/test_lean5_trial.py ; SD_SRC=<1.6.7> ... phải FAIL."""
import json
import os
import sys
import tempfile
import threading
import time

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


TMP = tempfile.mkdtemp(prefix="l5_")


def mk(name, n):
    d = fitz.open()
    for i in range(n):
        d.new_page().insert_text((72, 72), f"Page {i + 1} text.")
    p = os.path.join(TMP, name)
    d.save(p)
    return p


A, B = mk("a.pdf", 40), mk("b.pdf", 2)
DOCX = os.path.join(TMP, "c.docx")
open(DOCX, "wb").write(b"PK")
try:
    from app import trial_run as TR

    check("U1 plan: 3 + 2 trang thu / 42 tong / 1 file khong dem", TR.plan([A, B, DOCX]) == (5, 42, 1), TR.plan([A, B, DOCX]))
    check("U2 uoc tinh phan con lai = thoi gian/trang x so trang con lai", abs(TR.estimate_s(50.0, 5, 42) - 370.0) < 1e-6)
    check("U3 khong du du lieu -> None", TR.estimate_s(0, 5, 42) is None and TR.estimate_s(10, 0, 42) is None)
except ImportError as e:
    TR = None
    check("U0 co module trial_run", False, e)

from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

for _nm in ("showinfo", "showwarning", "showerror"):
    setattr(G.messagebox, _nm, lambda *a, **k: None)
    setattr(_mb, _nm, lambda *a, **k: None)
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
a = G.App()
try:
    a.update()
    a.files = [A, B, DOCX]
    seen = {}

    def fake_start(*x, **k):
        seen["range"] = a.range_combo.get()
        a.job_thread = threading.Thread(target=lambda: time.sleep(0.3), daemon=True)
        a.job_thread.start()

    a._start_job = fake_start
    ad = []
    a._after_done_check = lambda *x, **k: ad.append(x)
    a._attn_batch = (1, 1, 0, 0)
    has = hasattr(a, "_trial_start") and hasattr(a, "btn_trial")
    check("G0 co nut Dich thu 3 trang", has)
    if has:
        started = a._trial_start()
        check("G1 bam Dich thu -> o Trang = 1-3 luc bat dau dot", started and seen.get("range") == "1-3", seen)
        a.job_thread.join()
        a._trial["t0"] -= 100.0  # gia lap dot that chay 100 s (dong ho that, khong ngu)
        logs = []
        _log = a.log
        a.log = lambda m, *x, **k: (logs.append(m), _log(m, *x, **k))
        a._auto_open_outputs([])
        txt = " | ".join(logs)
        check("G2 cuoi dot: bao 'Dich thu xong 5 trang' + uoc tinh phan con lai (~12 phut)",
              "Dịch thử xong 5 trang" in txt and "12 phút" in txt, txt)
        check("G3 co ghi ro la uoc tinh + 1 file khong tinh", "ước tính" in txt and "1 file không phải PDF" in txt, txt)
        check("G4 dot dich thu KHONG goi ngu/tat may", ad == [] and "không ngủ/tắt máy" in txt, (ad, txt))
        check("G5 o Trang tra ve nhu truoc", a.range_combo.get() == I.STRINGS["vi"]["range_all"], a.range_combo.get())
        ad.clear()
        a._attn_batch = (1, 1, 0, 0)
        a._auto_open_outputs([])
        check("G6 dot thuong sau do -> ngu/tat may van chay nhu cu", len(ad) == 1, ad)
        # dang chay -> khong bat dau
        a.job_thread = threading.Thread(target=lambda: time.sleep(0.5), daemon=True)
        a.job_thread.start()
        seen.clear()
        check("G7 dang co dot dich -> khong dich thu", a._trial_start() is False and not seen)
        a.job_thread.join()
        # chi co file Word -> bao, khong bat dau
        a.files = [DOCX]
        check("G8 khong co PDF -> khong dich thu", a._trial_start() is False and not seen and a._trial is None)
        # _start_job khong chay duoc -> tra lai o Trang + khong treo trang thai thu
        a.files = [A]
        a.job_thread = None
        a._start_job = lambda *x, **k: None
        a.range_combo.set("5-9")
        a._trial_start()
        check("G9 khong bat dau duoc -> o Trang tra ve, khong treo", a.range_combo.get() == "5-9" and a._trial is None)
finally:
    a.destroy()
ks = ["btn_trial", "trial_busy", "trial_no_pdf", "trial_started", "trial_done", "trial_unknown_files", "trial_stopped",
      "trial_no_after_done"]
for lg in ("vi", "en", "fr"):
    check(f"S {lg} du {len(ks)} chuoi", all(I.STRINGS[lg].get(k) for k in ks))
bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
