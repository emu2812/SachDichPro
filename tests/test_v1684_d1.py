"""D1 (1.6.8.4): xuat phan da dich khi tam dung.
Dot dich that (fake translate_raw dem lan goi), tam dung giua trang 2 ->
bam Xuat phan da dich -> file -trang1.pdf co ban dich trang 1, trang 2-3
nguyen goc, 0 lan goi dich vu trong luc xuat, file cuoi khong bi tao/ghi de
-> Tiep tuc dich xong binh thuong."""
import collections
import json
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)
_base = os.environ.get("TMPDIR") or None
with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en",
               "dst_lang": "vi", "translate_mode": "online_only"}, _f)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

import fitz  # noqa: E402

from app import gui as _gui  # noqa: E402

CALLS = collections.Counter()
HOOK = {"on_call": None}


def fake_raw(text, src, dst):
    CALLS[text.split(":")[0]] += 1
    cb = HOOK["on_call"]
    if cb:
        cb(text)
    time.sleep(0.03)
    return "[vi] " + text


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


try:
    _probe = tk.Tk()
    _probe.destroy()
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("co man hinh", False, str(e))

if _has_gui:
    WORK = tempfile.mkdtemp(prefix="sd-d1_", dir=_base)
    mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showerror", lambda *a, **k: None).start()
    pdf = os.path.join(WORK, "bookD.pdf")
    d = fitz.open()
    for pg in range(3):
        p = d.new_page()
        y = 80
        for k in range(3):
            p.insert_text((60, y),
                          f"D page {pg + 1} paragraph {k + 1}: the weather is pleasant.",
                          fontsize=10)
            y += 60
    d.save(pdf)
    d.close()
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    a.layout_var.set(False)
    a.update()
    a.translator.translate_raw = fake_raw
    a.files = []
    a.add_paths([pdf])
    a._refresh_start_button()
    hit = threading.Event()
    release = threading.Event()

    def _on(text):
        if text.startswith("D page 2 paragraph 1") and not hit.is_set():
            hit.set()
            release.wait(15)

    HOOK["on_call"] = _on
    a._start_job()
    check("dot chay toi trang 2", pump(a, hit.is_set, 120))
    a.btn_pause.invoke()
    release.set()
    pump(a, lambda: False, 0.8)
    check("da tam dung, trang 1 xong",
          a._user_pause.is_set() and a._partial_done_pages(pdf) == [0],
          str(a._partial_done_pages(pdf)))
    n0 = sum(CALLS.values())
    ok = a._export_partial()
    check("bam xuat phan da dich -> bat dau", bool(ok))
    done = pump(a, lambda: not getattr(a, "_partial_exporting", False), 45)
    if not done:
        import faulthandler
        faulthandler.dump_traceback()
    pump(a, lambda: False, 0.5)
    check("xuat xong", done)
    check("0 lan goi dich vu trong luc xuat phan da dich", sum(CALLS.values()) == n0,
          f"{n0} -> {sum(CALLS.values())}")
    outs = sorted(f for f in os.listdir(WORK) if f != "bookD.pdf")
    partial = [f for f in outs if "-trang1" in f and f.endswith(".pdf")]
    check("co file phan da dich ten ghi khoang trang", len(partial) == 1, str(outs))
    if partial:
        doc = fitz.open(os.path.join(WORK, partial[0]))
        t = [doc[i].get_text() for i in range(len(doc))]
        doc.close()
        check("file du 3 trang", len(t) == 3)
        check("trang 1 co ban dich", "[vi]" in t[0], t[0][:120])
        check("trang 2-3 nguyen goc", "[vi]" not in t[1] and "[vi]" not in t[2]
              and "D page 2" in t[1] and "D page 3" in t[2])
    check("file cuoi chua bi tao", not any(f == "bookD-vi.pdf" for f in outs), str(outs))
    HOOK["on_call"] = None
    a.btn_resume.invoke()
    ok = pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()) and a.job_queue.empty(), 120)
    check("tiep tuc dich xong sau khi xuat phan da dich", ok)
    a.destroy()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
