"""AUDIT 1.6.8.4 luong that GUI (PC, Google gia dem lan goi):
PDF 6 trang -> dich xong -> pha ghi file -> DONG app giua pha ghi ->
mo lai: trang thai "da dich xong, chua ghi file" -> Tiep tuc ghi file,
khong dich lai (0 lan goi Google moi), file PDF co tren dia, du trang,
co ban dich. Ban cu: paused_job.json bi xoa khi pha dich xong -> mo lai
khong con gi de tiep tuc, pha ghi dich lai gan nhu toan bo.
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
from app import config as _config  # noqa: E402

CALLS = collections.Counter()


def fake_raw(text, src, dst):
    CALLS["n"] += 1
    time.sleep(0.02)
    return "[vi] " + text


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text


def pump(app, cond, timeout=90.0):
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
    WORK = tempfile.mkdtemp(prefix="sd-audit_", dir=_base)
    mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showerror", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "askyesno", lambda *a, **k: True).start()
    pdf = os.path.join(WORK, "bookA.pdf")
    d = fitz.open()
    for pg in range(6):
        p = d.new_page()
        y = 80
        for k in range(4):
            p.insert_text((60, y),
                          f"Audit page {pg + 1} paragraph {k + 1}: the immune "
                          f"system responds to infection with antibodies.",
                          fontsize=10)
            y += 60
    d.save(pdf)
    d.close()
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    a.layout_var.set(True)
    a.update()
    a.translator.translate_raw = fake_raw
    a.files = []
    a.add_paths([pdf])
    a._refresh_start_button()
    a._start_job()
    # cho pha ghi file bat dau (dich xong, dang ghi)
    in_export = pump(a, lambda: bool(getattr(a, "_export_phase", False)), 180)
    check("vao pha ghi file sau khi dich xong", in_export,
          f"calls={CALLS['n']} status={a.status_var.get()[:80]}")
    n_translate = CALLS["n"]
    state_path = os.path.join(_config.BASE_DIR, "paused_job.json")
    st = {}
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as fh:
            st = json.load(fh)
    check("paused_job.json con song trong pha ghi, phase=export",
          st.get("phase") == "export", str({k: st.get(k) for k in ("phase", "done", "total")}))
    # dong app giua pha ghi (khong cho ghi xong)
    a.destroy()
    time.sleep(0.5)
    check("dong app giua pha ghi: trang thai van con tren dia",
          os.path.exists(state_path))
    outs_mid = [f for f in os.listdir(WORK) if f != "bookA.pdf"]
    print(f"INFO file sau khi dong giua ghi: {outs_mid} calls={CALLS['n']}")

    # mo lai app
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        b = _gui.App()
    b.update()
    st2 = getattr(b, "_resume_state", None) or {}
    check("mo lai: nhan dien dot chua ghi file (phase=export)",
          st2.get("phase") == "export", str({k: st2.get(k) for k in ("phase", "done", "total")}))
    check("mo lai: thong bao dung su that 'chua ghi file'",
          "chưa ghi file" in b.status_var.get(), b.status_var.get()[:120])
    b.translator.translate_raw = fake_raw
    n0 = CALLS["n"]
    b.btn_resume.invoke()
    done = pump(b, lambda: any(f.endswith("-vi.pdf") for f in os.listdir(WORK))
                and not (getattr(b, "_layout_thread", None)
                         and b._layout_thread.is_alive()), 240)
    outs = sorted(f for f in os.listdir(WORK) if f != "bookA.pdf")
    check("tiep tuc ghi xong, file PDF tren dia", done, str(outs))
    check("ghi lai sau mo lai: khong dich lai (0 lan goi Google moi)",
          CALLS["n"] == n0, f"{n0} -> {CALLS['n']}")
    final = [f for f in outs if f.endswith("-vi.pdf")]
    if final:
        doc = fitz.open(os.path.join(WORK, final[0]))
        t = [doc[i].get_text() for i in range(len(doc))]
        # anh trang 1 de doc mat
        pix = doc[0].get_pixmap(dpi=110)
        shot = os.path.join(_isolate.ROOT, "audit_out_p1.png")
        pix.save(shot)
        print(f"SHOT {shot}")
        doc.close()
        check("file du 6 trang, co ban dich", len(t) == 6 and "[vi]" in t[0],
              f"pages={len(t)} p1={t[0][:100]!r}")
    cleared = pump(b, lambda: not os.path.exists(state_path), 60)
    check("ghi xong thi trang thai pha ghi duoc xoa", cleared,
          f"pending={getattr(b, '_export_state_pending', None)} "
          f"resume={(getattr(b, '_resume_state', None) or {}).get('phase')}")
    b.destroy()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
