"""1.6.8.2 §11 (UNDERSTAND.md): dot TU DONG khong bao gio dung cho mot hop thoai modal.

Do PC gui8 (2026-12-08 10:32->10:50): hop messagebox.showinfo "Google vẫn đang chặn" (_maybe_offer_verification, co tu
311e93d) chan luong chinh -> 0 file giao ~18 phut khi khong ai bam OK. User: "tam dung chu khong that bai, tu tiep tuc",
"khong bao gio chan", bao ro.
messagebox.* thay bang ban DEM (khong mo cua so); GUI that (Tk), khong mang.
  N1 cuoi dot, da xac minh ma Google van chan (_verified_once) -> 0 hop; 1 dong trang thai + thong bao
  N2 xuat bo cuc bi chan (kind="layout_blocked" qua _poll_queue that) -> 0 hop, van hen xuat lai
  N3 hen tu dich tiep + thieu Tesseract -> 0 hop, dot di tiep (toi buoc kiem thu muc luu)
  N4 hen tu dich tiep + thu muc luu hong -> 0 hop, KHONG bat dau, trang thai noi ro
  N5 NGUOI DUNG bam Dich + thieu Tesseract -> VAN hoi (modal) nhu cu
  N6 tu dich tiep xong -> co tu dong tat (lan bam tay sau van hoi)
Chay: xvfb-run -a python tests/test_v1682_nomodal.py -> "PASSED n/m".  SD_SRC=<cay cu/hong> -> FAIL.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi"}, _f)

from app import gui as G  # noqa: E402

passed, failed = [], []
BOXES = []
NOTIFY = []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def _rec(kind, ret=None):
    def f(title=None, body=None, *a, **k):
        BOXES.append((kind, title, body))
        return ret
    return f


def main():
    a = G.App()
    a.update()
    mb = G.messagebox
    rec = {n: _rec(n, r) for n, r in (("showinfo", "ok"), ("showwarning", "ok"), ("showerror", "ok"),
                                      ("askyesno", False), ("askretrycancel", False), ("askokcancel", False))}
    starts = []
    with patch.object(mb, "showinfo", rec["showinfo"]), patch.object(mb, "showwarning", rec["showwarning"]), \
            patch.object(mb, "showerror", rec["showerror"]), patch.object(mb, "askyesno", rec["askyesno"]), \
            patch.object(mb, "askretrycancel", rec["askretrycancel"]), \
            patch.object(mb, "askokcancel", rec["askokcancel"]), \
            patch.object(G.App, "_attn_notify", lambda self, kind, body=None, title=None: NOTIFY.append((kind, title, body)),
                         create=True), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        # N1
        BOXES.clear(); NOTIFY.clear()
        a._verified_once = True
        a.translator.last_verification_url = "https://translate.google.com/sorry"
        a._maybe_offer_verification()
        a.update()
        st = a.status_var.get()
        check("N1 cuoi dot, Google van chan sau xac minh -> 0 hop modal", not BOXES, BOXES)
        check("N1 1 dong trang thai + thong bao (cung noi dung tieng Viet)",
              a.t("verify_still_blocked_title") and "Google" in st and any("chặn" in str(n[1]) + str(n[2]) for n in NOTIFY),
              (st, NOTIFY))
        # N2 layout_blocked qua _poll_queue that
        BOXES.clear()
        a._verified_once = True
        a._pending_layout_targets = ["X.pdf"]
        sch = []
        with patch.object(G.App, "_schedule_auto_resume", lambda self, act, n=0: sch.append((act, n))):
            a.job_queue.put(("layout_blocked", Exception("AllProvidersBlocked: google 429")))
            try:
                a.after_cancel_all = None
            except Exception:  # noqa: BLE001
                pass
            a._poll_queue()
        check("N2 xuat bo cuc bi chan -> 0 hop, van hen xuat lai", not BOXES and sch and sch[0][0] == "layout",
              (BOXES, sch))
        # N3 tu dich tiep + thieu Tesseract -> di tiep
        BOXES.clear(); NOTIFY.clear()
        a.files = ["X.pdf"]
        a.tesseract_cmd = None
        a.job_thread = None
        a._auto_resume_action = "job"
        a.settings.pop("_settings_unreadable", None)
        a._settings_locked = False
        with patch.object(G, "available_engines", lambda *a_, **k: []), \
                patch.object(G.App, "_precheck_save", lambda self, resume=False: starts.append(("pre", resume)) or False):
            a._auto_resume_tick()
        check("N3 tu dich tiep + thieu Tesseract -> 0 hop modal", not BOXES, BOXES)
        check("N3 dot di tiep (toi buoc kiem thu muc luu) + co thong bao", starts == [("pre", True)] and NOTIFY,
              (starts, NOTIFY))
        # N4 tu dich tiep + thu muc luu hong -> khong bat dau, trang thai
        BOXES.clear(); NOTIFY.clear()
        a.tesseract_cmd = "tesseract.exe"
        a._auto_resume_action = "job"
        a.job_thread = None
        from app import save_open

        with patch.object(save_open, "resolve_dir", lambda *a_, **k: (None, {"wanted": "Z:\\khong_ghi_duoc", "used": None, "reason": "readonly"})), \
                patch.object(save_open, "save_mode_of", lambda *a_, **k: "beside_source"):
            a._auto_resume_tick()
        a.update()
        check("N4 tu dich tiep + thu muc luu hong -> 0 hop modal", not BOXES, BOXES)
        check("N4 KHONG bat dau dot + thong bao/trang thai", a.job_thread is None and NOTIFY, (a.job_thread, NOTIFY))
        # N5 nguoi dung bam Dich + thieu Tesseract -> van hoi
        BOXES.clear()
        a.tesseract_cmd = None
        with patch.object(G, "available_engines", lambda *a_, **k: []):
            a._start_job()
        check("N5 nguoi dung bam Dich + thieu Tesseract -> VAN hoi (modal) nhu cu",
              [b[0] for b in BOXES] == ["askyesno"], BOXES)
        check("N6 co tu dong tat sau luot tu dong", not getattr(a, "_auto_start", False), getattr(a, "_auto_start", None))
    try:
        a.destroy()
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
