"""UIC (v1.6.7, buoc GUI cuoi): hop "Xuat xong" kieu E7, dong muc luc (AE),
PERF G2/G3/G4 noi vao giao dien.

Chay:  xvfb-run -a python tests/test_uic.py

  X1-X8  hop "Xuat PDF giu nguyen bo cuc xong": ket luan dau hop (dung / can
         xem / loi / bo qua / ghi thieu), tom tat truoc, chi tiet GAP (mo/gap),
         KHONG mat dong nao, Sao chep = toan bo, vi/en/fr, vua 1366x768@125%
  A1-A4  dong muc luc (bookmark) chi khi PDF co muc luc, dat truoc dong canh bao
  P1-P6  G2 khoi dong am OCR (sau 1,5 s + khi doi nguon), G3 giai phong mo hinh
         sau 10 phut ranh (khong khi dang dich), G4 requests nap tre
"""

import json
import os
import subprocess
import sys
import threading
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import _isolate  # noqa: E402

_isolate.utf8_stdio()
os.environ["SACHDICH_DATA_DIR"] = os.path.join(_isolate.ROOT, "SachDichPro")
os.makedirs(os.environ["SACHDICH_DATA_DIR"], exist_ok=True)

import tkinter as tk  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n  # noqa: E402
from app.pdf_translate import format_layout_report  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:300]}")


def pump(a, t=0.3):
    end = time.time() + t
    while time.time() < end:
        a.update()
        time.sleep(0.02)


def rep(name, warnings=(), outline=None, **kw):
    r = {"src": f"/x/{name}", "pages": 12, "status": "ok", "translated_blocks": 40, "skipped_blocks": 2,
         "warnings": list(warnings)}
    if outline is not None:
        r["outline"] = outline
    r.update(kw)
    return r


# ---------------------------------------------------------------- G4 (khong can GUI)
_code = ("import sys; import app.gui; a = 'requests' in sys.modules; from app import translator as T; "
         "g = T.requests.get; import requests; print(a, g is requests.get)")
_out = subprocess.run([sys.executable, "-c", _code], cwd=os.path.join(HERE, ".."), capture_output=True,
                      text=True, timeout=120).stdout.strip()
check("P5 G4: mo cua so (import app.gui) KHONG nap requests", _out.startswith("False"), _out)
check("P6 G4: T.requests dung lai la module requests that (lan dung dau)", _out.endswith("True"), _out)

try:
    tk.Tk().destroy()
    has_gui = True
except tk.TclError as e:
    has_gui = False
    check("GUI: co man hinh (xvfb-run)", False, e)

if has_gui:
    for lg in ("vi", "en", "fr"):
        with open(os.path.join(os.environ["SACHDICH_DATA_DIR"], "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"ui_lang": lg}, f)
        a = G.App()
        pump(a)
        S = i18n.STRINGS[lg]

        # ------------------------------------------------ AE dong muc luc
        r_ok = rep("a.pdf", outline={"entries": 5, "translated": 5, "kept": 0})
        t_ok = a._layout_report_text(r_ok, format_layout_report)
        L = t_ok.split("\n")
        _ln = S["report_outline_ok"].format(n=5)
        check(f"A1 [{lg}] PDF co muc luc 5 muc -> dong '{_ln}' ngay truoc dong canh bao",
              _ln in L and L.index(_ln) == L.index(S["lrep_nowarn"]) - 1, t_ok)
        r_pa = rep("b.pdf", warnings=["w1"], outline={"entries": 6, "translated": 3, "no_text": 1, "kept": 2})
        t_pa = a._layout_report_text(r_pa, format_layout_report)
        _ln2 = S["report_outline_partial"].format(a=4, n=6, k=2)
        L2 = t_pa.split("\n")
        check(f"A2 [{lg}] muc luc giu chu goc 2 muc -> dong 'partial' (4/6, 2 giu goc) truoc 'Canh bao (1)'",
              _ln2 in L2 and L2.index(_ln2) == L2.index(S["lrep_warn"].format(n=1)) - 1, t_pa)
        r_no = rep("c.pdf", outline={"entries": 0})
        check(f"A3 [{lg}] PDF KHONG co muc luc -> khong them dong nao (khong ruom ra)",
              a._layout_report_text(r_no, format_layout_report) == format_layout_report(r_no, lg))
        check(f"A4 [{lg}] khong co khoa outline -> giu nguyen bao cao",
              a._layout_report_text(rep("d.pdf"), format_layout_report) == format_layout_report(rep("d.pdf"), lg))

        # ------------------------------------------------ E7 hop Xuat xong
        r1 = rep("sach1.pdf", warnings=["Trang 3: chữ tràn khung", "Trang 7: thiếu phông"],
                 failure_reasons={"cong_thuc": 2})
        r2 = rep("sach2.pdf")
        text = a._layout_report_text(r1, format_layout_report) + "\n\n" + a._layout_report_text(r2, format_layout_report)
        a._layout_done_meta = {"files": 2, "skipped": 0, "errors": 0,
                               "attn": int(a._layout_rep_needs_attention(r1)) + int(a._layout_rep_needs_attention(r2))}
        w = a._open_layout_done_dialog(text)
        pump(a)
        body = a._layout_done_body.get("1.0", "end-1c")
        first = body.split("\n")[0]
        check(f"X1 [{lg}] dong DAU hop = ket luan 'can xem' (1 file co muc can xem)",
              first == S["layout_verdict_attn"].format(n=2, a=1), first)
        check(f"X2 [{lg}] tieu de hop = '{S['info_layout_done_title']}'", w.title() == S["info_layout_done_title"])
        check(f"X3 [{lg}] tom tat hien truoc: ten 2 file + so trang; chi tiet (dong '  - ') CHUA hien",
              "sach1.pdf" in body and "sach2.pdf" in body and "  - " not in body, body[:300])
        btn = a._layout_details_btn
        check(f"X4 [{lg}] nut '{S['report_details_show'].format(n=3)}' (3 muc chi tiet)",
              btn is not None and btn.cget("text") == S["report_details_show"].format(n=3),
              btn.cget("text") if btn else None)
        btn.invoke()
        pump(a, 0.1)
        body2 = a._layout_done_body.get("1.0", "end-1c")
        _src_lines = [ln for ln in text.split("\n") if ln.strip()]
        _miss = [ln for ln in _src_lines if ln not in body2.split("\n")]
        check(f"X5 [{lg}] mo chi tiet -> du MOI dong cua bao cao (khong mat dong nao)",
              not _miss and btn.cget("text") == S["report_details_hide"], _miss[:3])
        btn.invoke()
        pump(a, 0.1)
        check(f"X6 [{lg}] gap lai -> ve dung tom tat", a._layout_done_body.get("1.0", "end-1c") == body)
        with mock.patch.object(a, "clipboard_append") as _cp, mock.patch.object(a, "clipboard_clear"):
            [b for b in w.winfo_children()[0].winfo_children()
             if b.cget("text") == S["report_copy"]][0].invoke()
        _cl = _cp.call_args[0][0] if _cp.call_args else ""
        check(f"X7 [{lg}] Sao chep = ket luan + toan bo bao cao", _cl.startswith(first) and text in _cl)
        w.update_idletasks()
        check(f"X8 [{lg}] hop vua man hinh (<= {a.winfo_screenwidth()}x{a.winfo_screenheight()})",
              w.winfo_width() <= a.winfo_screenwidth() and w.winfo_height() <= a.winfo_screenheight() - 40,
              f"{w.winfo_width()}x{w.winfo_height()}")
        # cac dang ket luan khac
        cases = [
            ({"files": 2, "skipped": 0, "errors": 0, "attn": 0}, None, S["layout_verdict_ok"].format(n=2)),
            ({"files": 1, "skipped": 0, "errors": 1, "attn": 0}, None, S["layout_verdict_errors"].format(n=1, e=1)),
            ({"files": 0, "skipped": 3, "errors": 0, "attn": 0}, None, S["layout_verdict_skipped"].format(k=3)),
            (None, (1, 2), S["layout_verdict_write_fail"].format(k=1, n=2)),
        ]
        _bad = []
        for meta, wr, want in cases:
            a._layout_done_meta = meta
            a._open_layout_done_dialog(format_layout_report(r2, lg), *(wr or ()))
            pump(a, 0.05)
            got = a._layout_done_body.get("1.0", "end-1c").split("\n")[0]
            if got != want:
                _bad.append((got, want))
        check(f"X9 [{lg}] ket luan dung cho: xong het / co loi / da bo qua / ghi thieu", not _bad, _bad)
        a._layout_done_meta = None
        a._open_layout_done_dialog(S["log_layout_error"].format(e="boom") if "{e}" in S["log_layout_error"]
                                   else S["log_layout_error"])
        pump(a, 0.05)
        _b = a._layout_done_body.get("1.0", "end-1c")
        check(f"X10 [{lg}] loi xuat (khong co bao cao) -> hop chi hien cau loi, khong ket luan 'xong'",
              "✔" not in _b and _b.strip() != "", _b[:120])
        n_dlg = 0
        for _i in range(3):
            a._open_layout_done_dialog(format_layout_report(r2, lg))
        pump(a, 0.05)
        n_dlg = sum(1 for c in a.winfo_children() if isinstance(c, tk.Toplevel) and c.winfo_exists()
                    and c.title() == S["info_layout_done_title"])
        check(f"X11 [{lg}] mo lai nhieu lan -> chi 1 hop (khong chong hop)", n_dlg == 1, n_dlg)

        # ------------------------------------------------ G2 / G3
        pump(a, 1.7)  # hen khoi dong am luc mo (1,5 s) da chay xong
        with mock.patch("app.ocr_engine.prewarm_async") as _pw:
            a.src_combo.event_generate("<<ComboboxSelected>>")
            pump(a, 0.05)
        check(f"P1 [{lg}] G2: doi ngon ngu nguon -> khoi dong am OCR ngay (delay=0)",
              _pw.call_count == 1 and _pw.call_args.kwargs.get("delay") == 0, _pw.call_args_list)
        with mock.patch("app.perf_policy.release_idle_models", return_value=3) as _rel:
            a.job_thread = None
            a._layout_thread = None
            a._arm_idle_release()
            _id1 = a._idle_release_id
            check(f"P2 [{lg}] G3: xong dot -> hen giai phong sau {G.App.IDLE_RELEASE_MS // 60000} phut",
                  bool(_id1) and G.App.IDLE_RELEASE_MS == 600000)
            a._arm_idle_release()
            check(f"P3 [{lg}] G3: hen lai -> huy hen cu (chi 1 hen)", a._idle_release_id != _id1
                  and _id1 not in str(a.tk.call("after", "info")))
            ev = threading.Event()
            a.job_thread = threading.Thread(target=ev.wait, daemon=True)
            a.job_thread.start()
            a._idle_release()
            check(f"P4 [{lg}] G3: dang dich -> KHONG giai phong, hen lai", _rel.call_count == 0
                  and bool(a._idle_release_id))
            ev.set()
            a.job_thread.join(2)
            a._idle_release()
            check(f"P4b [{lg}] G3: ranh that -> giai phong 1 lan", _rel.call_count == 1)
            a._arm_idle_release()
            a._cancel_idle_release()
            check(f"P4c [{lg}] G3: bat dau dot moi -> huy hen", a._idle_release_id is None)
        a.destroy()

    # G2 luc mo: hen 1,5 s sau khi cua so hien, voi nguon da luu
    with open(os.path.join(os.environ["SACHDICH_DATA_DIR"], "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"ui_lang": "vi", "src_lang": "ja"}, f)
    with mock.patch("app.ocr_engine.prewarm_async") as _pw0:
        a = G.App()
        pump(a, 0.5)
        n_early = _pw0.call_count
        pump(a, 1.6)
        check("P0 G2: mo cua so -> KHONG khoi dong am ngay (sau 1,5 s moi goi, nguon 'ja')",
              n_early == 0 and _pw0.call_count == 1 and _pw0.call_args.args[0] == "ja",
              f"{n_early} {_pw0.call_args}")
        a.destroy()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
