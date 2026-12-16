"""H1 (user 22:20 14/12 "thêm cái xuất file bất cứ khi nào muốn"):
nut "Xuất file đã dịch" luon hien o hang nut chinh, bat khi co trang dich
xong, bam duoc dang dich / dang ghi file / da xong. Xuat chi tu ban dich
da co (0 lan goi Google/Lens trong luc xuat), trang chua dich giu goc,
ten file ghi khoang trang, khong ghi de file cuoi. Dang dich -> tam dung
noi bo, xuat xong tu dich tiep. Dang ghi do -> dung ghi do, xuat ngay.
Ban cu khong co nut nay -> FAIL.
"""
import collections
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)
_base = os.environ.get("TMPDIR") or None
with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "auto",
               "dst_lang": "vi", "translate_mode": "online_only",
               "specialty": "medical", "medical_glossary": True}, _f)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

import fitz  # noqa: E402

from app import gui as _gui  # noqa: E402

CALLS = collections.Counter()
EXPORT_CALLS = {"n": 0, "app": None}


def fake_raw(text, src, dst):
    CALLS["n"] += 1
    a = EXPORT_CALLS["app"]
    if a is not None and getattr(a, "_partial_exporting", False):
        EXPORT_CALLS["n"] += 1
    time.sleep(0.05)
    return "[vi] " + text


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text


def pump(app, cond, timeout=120.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def make_pdf(path, pages, tag):
    d = fitz.open()
    for pg in range(pages):
        p = d.new_page()
        y = 80
        for k in range(4):
            p.insert_text((60, y),
                          f"{tag} page {pg + 1} paragraph {k + 1}: the immune "
                          f"system responds to infection with antibodies.",
                          fontsize=10)
            y += 60
    d.save(path)
    d.close()


try:
    _probe = tk.Tk()
    _probe.destroy()
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("co man hinh", False, str(e))

if _has_gui:
    WORK = tempfile.mkdtemp(prefix="sd-h1_", dir=_base)
    mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showerror", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "askyesno", lambda *a, **k: True).start()
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    EXPORT_CALLS["app"] = a
    check("co nut Xuất file đã dịch o hang nut chinh",
          hasattr(a, "btn_export_now")
          and "Xuất file đã dịch" in str(a.btn_export_now.cget("text")),
          str(a.btn_export_now.cget("text")) if hasattr(a, "btn_export_now") else "khong co nut")
    a.layout_var.set(True)
    a.update()
    a.translator.translate_raw = fake_raw

    # --- Ca A: bam xuat GIUA LUC DICH ---
    pdf = os.path.join(WORK, "bookH.pdf")
    make_pdf(pdf, 8, "Hone")
    a.files = []
    a.add_paths([pdf])
    a._refresh_start_button()
    check("chua dich trang nao: nut tat",
          str(a.btn_export_now.cget("state")) == "disabled")
    a._start_job()
    got2 = pump(a, lambda: len(a._partial_done_pages(pdf)) >= 2, 180)
    check("dich duoc >=2 trang", got2, str(a._partial_done_pages(pdf)))
    pump(a, lambda: str(a.btn_export_now.cget("state")) == "normal", 10)
    check("dang dich: nut bat", str(a.btn_export_now.cget("state")) == "normal")
    a.btn_export_now.invoke()
    exported = pump(a, lambda: any("-trang" in f and f.endswith(".pdf")
                                   for f in os.listdir(WORK))
                    and not getattr(a, "_partial_exporting", False), 240)
    outs = sorted(f for f in os.listdir(WORK) if f != "bookH.pdf")
    check("xuat giua luc dich: co file ghi khoang trang", exported, str(outs))
    check("0 lan goi Google trong luc xuat", EXPORT_CALLS["n"] == 0,
          f"export_calls={EXPORT_CALLS['n']}")
    partial = [f for f in outs if "-trang" in f and f.endswith(".pdf")]
    if partial:
        doc = fitz.open(os.path.join(WORK, partial[0]))
        t = [doc[i].get_text() for i in range(len(doc))]
        doc.close()
        check("file du 8 trang, trang da dich co ban dich, trang sau giu goc",
              len(t) == 8 and "[vi]" in t[0] and "[vi]" not in t[7],
              f"pages={len(t)}")
    # tu dich tiep sau xuat -> dot chay het + ghi file cuoi
    finished = pump(a, lambda: os.path.exists(os.path.join(WORK, "bookH-vi.pdf"))
                    and not (a.job_thread and a.job_thread.is_alive()), 300)
    check("xuat xong tu dich tiep, file cuoi co tren dia", finished,
          str(sorted(os.listdir(WORK))))

    # --- Ca B: dich xong het, bam xuat khi da xong -> file du, 0 goi ---
    n0 = CALLS["n"]
    EXPORT_CALLS["n"] = 0
    before = set(os.listdir(WORK))
    a.btn_export_now.invoke()
    done_b = pump(a, lambda: not getattr(a, "_partial_exporting", False)
                  and len(set(os.listdir(WORK)) - before) >= 1, 240)
    new_files = sorted(set(os.listdir(WORK)) - before)
    check("da xong het: bam xuat ra file du ngay", done_b, str(new_files))
    check("ca B 0 lan goi Google", CALLS["n"] == n0 and EXPORT_CALLS["n"] == 0,
          f"{n0} -> {CALLS['n']}")
    if new_files:
        doc = fitz.open(os.path.join(WORK, new_files[0]))
        t = [doc[i].get_text() for i in range(len(doc))]
        doc.close()
        check("ca B file du 8 trang deu co ban dich",
              len(t) == 8 and all("[vi]" in x for x in t), f"pages={len(t)}")
    a.destroy()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
