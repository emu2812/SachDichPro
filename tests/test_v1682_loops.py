"""1.6.8.2 (user 2026-12-08 07:40 "Còn việc nào mà bạn cứ lặp đi lặp lại vô hạn không"): moi vong TU DONG phai co diem dung.

Kiem toan bo vong lap (UNDERSTAND §9): cho Google / CAPTCHA / Tam dung / mang (nguoi dung dieu khien, trang thai hien
"Se tu dich tiep luc HH:MM", Dung de huy) -> GIU. Vong tu dong KHONG gioi han con lai:
  (a) che do (1)/(2): trang loi khong phai do cho Google -> tu dich tiep moi 60..600 s MAI MAI;
  (b) dot nang cap offline->Google chay (Google dung duoc) ma so trang offline khong giam -> hen lai MAI MAI;
  (c) che do (3): bo dich offline tu choi -> hen lai mai mai (sua o §8, MODE3_RETRY_MAX=0).
Dung = toi da STUCK_RETRY_MAX (3) lan khong tien trien khi Google VAN dung duoc -> giu goc + vang + 1 dong, ngung hen.

Mo phong dung nhanh "done" cua _poll_queue: hoi _mode3_finalize_due(); True -> _mode3_finalize_failed(); khong ->
_schedule_auto_resume("job", n). GUI that (Tk duoi xvfb), khong mang.
Chay: xvfb-run -a python tests/test_v1682_loops.py -> "PASSED n/m".  SD_SRC=<cay cu/hong> -> FAIL.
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


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def pages(n_err=2, src="X.pdf"):
    out = []
    for i in range(3):
        p = {"source": src, "page_in_file": i, "orig": f"Orig text {i}.", "trans": f"Ban dich {i}."}
        if i < n_err:
            p["translate_error"] = "E-XX loi gia"
            p["trans"] = ""
            p["failed_paras"] = 1
        out.append(p)
    return out


def drive(a, rounds=12):
    """Mo phong cac lan ket thuc dot lien tiep; tra (so lan hen, da chot?)."""
    sched = 0
    for _ in range(rounds):
        try:
            due = a._mode3_finalize_due()
        except AttributeError:
            due = False
        if due:
            a._mode3_finalize_failed()
            return sched, True
        n = sum(1 for p in a.pages if p.get("translate_error"))
        if not n:
            return sched, False
        a._schedule_auto_resume("job", n)
        sched += 1
        a._cancel_auto_resume()
    return sched, False


def reset(a, mode):
    config.apply_translate_mode(a.settings, mode)
    a.translator.settings = a.settings
    a._stuck_n, a._stuck_prev, a._m3_retry_n = 0, None, 0
    a._upg_n, a._upg_prev, a._upg_ran = 0, None, False
    a._cancel_auto_resume()


def main():
    a = G.App()
    a.update()
    a.files = ["X.pdf"]
    a.file_statuses = {"X.pdf": G.FILE_STATUS_TRANSLATE_ERROR}
    gw = {"v": False}
    with patch.object(G.App, "_google_wait_now", lambda self: gw["v"], create=True), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        # L1 (1) Chi online: loi KHONG do cho Google -> 3 lan tu dich tiep roi chot
        reset(a, "online_only")
        a.pages = pages()
        gw["v"] = False
        n, fin = drive(a)
        check("L1 (1) loi khong do Google: tu dich tiep dung 3 lan roi CHOT (khong mai mai)", fin and n == 3, (n, fin))
        check("L1 doan loi giu ban goc", a.pages[0]["trans"] == "Orig text 0." and not a.pages[0].get("translate_error"),
              a.pages[0])
        st = a.status_var.get()
        check("L1 1 dong trang thai noi ro", a.t("status_stuck_kept_final", n=2, k=3) in st, st)
        check("L1 khong con hen tu dich tiep", not getattr(a, "_auto_resume_action", None), a._auto_resume_action)
        # L2 (1) dang CHO GOOGLE (bi chan/CAPTCHA) -> cho nhu cu, khong chot (nguoi dung dieu khien, Dung de huy)
        reset(a, "online_only")
        a.pages = pages()
        gw["v"] = True
        n, fin = drive(a, 10)
        check("L2 cho Google that: van tu dich tiep, KHONG chot gia", not fin and n == 10, (n, fin))
        # L3 co tien trien -> dem lai
        reset(a, "online_ask_offline")
        a.pages = pages(2)
        gw["v"] = False
        seq = []
        for k in range(7):
            seq.append(a._mode3_finalize_due() if hasattr(a, "_stuck_finalize_due") else None)
            if k == 2:
                a.pages[0].pop("translate_error", None)  # 1 trang dich duoc -> tien trien
        check("L3 (2) co tien trien -> dem lai tu 0 (chot sau 3 lan KHONG tien trien)",
              seq == [False, False, False, False, False, False, True], seq)
        # L4 (3) Chi offline: chot NGAY (khong thu lai - bo dich offline la ben thu 3)
        reset(a, "offline_only")
        a.pages = pages()
        n, fin = drive(a)
        check("L4 (3) chot ngay, 0 lan hen", fin and n == 0, (n, fin))
        # L5 nang cap offline->Google chay ma khong giam -> 3 lan roi ngung
        reset(a, "online_ask_offline")
        a.settings["offline_only"] = False
        a.pages = []
        gw["v"] = False
        sched = 0
        for _ in range(10):
            a._upg_ran = True  # dot nang cap vua chay (Google dung duoc)
            # FIXC5B §20: "Google dung duoc" = Google THAT tra loi trong dot (dem google_answers tang)
            a._upg_g0 = int(getattr(a.translator, "google_answers", 0) or 0)
            a.translator.google_answers = a._upg_g0 + 1
            a._schedule_offline_upgrade("offline_job", 4)
            if getattr(a, "_auto_resume_action", None) == "offline_job":
                sched += 1
                a._cancel_auto_resume()
            else:
                break
        check("L5 nang cap khong tien trien: hen toi da 3 lan roi NGUNG", sched == 3, sched)
        log = a.log_text.get("1.0", "end")
        check("L5 1 dong nhat ky noi ro ngung nang cap", a.t("log_upgrade_stuck", n=4, k=3) in log, log[-300:])
        # L6 nang cap khi Google CON CHAN -> cho nhu cu (khong dem)
        reset(a, "online_ask_offline")
        gw["v"] = True
        sched = 0
        for _ in range(8):
            a._upg_ran = True
            a._schedule_offline_upgrade("offline_job", 4)
            if getattr(a, "_auto_resume_action", None) == "offline_job":
                sched += 1
                a._cancel_auto_resume()
        check("L6 nang cap khi Google chan: van cho (khong ngung gia)", sched == 8, sched)
        # L7 (2) Google CHAN + "Dịch offline ngay" (offline dang dung) + bo offline tu choi -> chot NGAY, giao file (§8c)
        reset(a, "online_ask_offline")
        a.settings["offline_fallback_policy"] = "offline"
        a.translator.online_policy.session_choice = None
        a.pages = pages()
        gw["v"] = True
        n, fin = drive(a, 10)
        check("L7 (2) Google chan + offline tu choi: chot NGAY, 0 lan hen dich lai ca dot", fin and n == 0, (n, fin))
        check("L7 doan loi giu ban goc, het co loi (file duoc giao)",
              a.pages[0]["trans"] == "Orig text 0." and not any(p.get("translate_error") for p in a.pages), a.pages[0])
        st = a.status_var.get()
        check("L7 1 dong trang thai: tam giu goc + Google dich lai sau", a.t("status_m2_kept_upgrade", n=2, k=3) in st, st)
        check("L7 canh bao trang dung khoa moi", a.t("warn_m2_kept_upgrade", n=1) in (a.pages[0].get("warnings") or []),
              a.pages[0].get("warnings"))
        # L8 (2) Google CHAN, chinh sach "Chờ Google" (offline KHONG dung) -> van CHO (N3: khong am tham offline)
        for pol in ("wait", "ask"):
            reset(a, "online_ask_offline")
            a.settings["offline_fallback_policy"] = pol
            a.translator.online_policy.session_choice = None
            a.pages = pages()
            gw["v"] = True
            n, fin = drive(a, 10)
            check(f"L8 (2) chinh sach {pol}: van cho Google, KHONG chot", not fin and n == 10, (n, fin))
        a.settings["offline_fallback_policy"] = "ask"
    a._cancel_auto_resume()
    a.destroy()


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
