"""1.6.8.2 FIXC5B (UNDERSTAND §20, PC c5g 2026-12-09 16:19-16:50): che do (2) + da nho "Dịch offline ngay".

Loi that (c5g): 3 dot nang cap luc Google con bi CHAN CUA SO TRINH DUYET (browser_block, khong phai cooldown dia)
-> _google_wait_now() = False -> tinh 3 lan "ket" -> log_upgrade_stuck, ngung nang cap VINH VIEN; 16:45 Google that
doi CAPTCHA o lan do thu nang cap -> chinh sach offline cat lan cho sau 6,7 s; user tick 16:46-16:50 -> KHONG ai nhin
cua so -> 0 hoat dong.

Dung la: (B1) dot nang cap ma Google KHONG tra loi lan nao khong tinh la ket -> van hen, Google ve -> nang cap chay;
(B2) hen lai khong som hon luc het chan; (B3) het hen ma con chan -> khong chay dot vo ich (OCR lai); (B4) lan thu
nang cap khong bi chinh sach offline cat cho xac minh (cho user tick); (B5) dem Google tra loi that; (B6) user tick
sau khi lan cho da ket thuc -> app thay (chi doc trang thai cua so, 0 request) va chay nang cap ngay; (B7) Google
TRA LOI ma khong tien trien -> van ngung sau 3 lan (khong vong vo han); (B8) khong nhin cua so khi khong can.
GUI that (Tk duoi xvfb), khong mang. Chay: xvfb-run -a python tests/test_v1682_fixc5b.py -> "PASSED n/m".
SD_SRC=<cay cu> -> FAIL.
"""
import os
import sys
import time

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


def off_pages():
    """4 trang nhu c5g: 3 trang anh/PDF + 1 Office, moi trang con doan offline (da giao, cho nang cap)."""
    out = []
    for i, src in enumerate(["G1_p2.png", "G4_p2.pdf", "G4_p3.png", "real.docx"]):
        out.append({"source": src, "page_in_file": 0, "orig": f"Orig {i}.", "trans": f"Ban offline {i}.",
                    "offline": 30 + i, "failed_paras": 1 if i < 3 else 0})
    return out


def setup(a):
    config.apply_translate_mode(a.settings, "online_ask_offline")
    a.settings["offline_fallback_policy"] = "offline"
    a.settings["offline_only"] = False
    a.translator.settings = a.settings
    a.translator.online_policy.session_choice = None
    a.files = ["G1_p2.png", "G4_p2.pdf", "G4_p3.png", "real.docx"]
    a.pages = off_pages()
    a._upg_n, a._upg_prev, a._upg_ran = 0, None, False
    a._auto_resume_attempts = 0
    a._cancel_auto_resume()
    a.translator.browser_block.clear("google")
    a.translator.cooldown.clear("google")


def main():
    a = G.App()
    a.update()
    tr = a.translator
    runs = []
    state = {"google": "blocked"}

    def fake_start_job(self, resume=False, keep_done=False, **k):
        """Dot nang cap gia = dung nhu c5g: Google bi chan -> lan cho xac minh bi cat, chan cua so 600 s, 0 cau Google
        tra loi, trang van offline; Google ve -> Google tra loi, het doan offline. Cuoi dot = nhanh 'done' that:
        _schedule_offline_upgrade('offline_job', so trang offline)."""
        runs.append({"resume": resume, "flag": getattr(self.translator, "_upgrade_attempt", None),
                     "google": state["google"]})
        if hasattr(self, "_end_upgrade_attempt"):
            self._end_upgrade_attempt()
        if state["google"] == "blocked":
            self.translator.browser_block.mark_blocked("google", retry_after=600)
        else:
            self.translator.google_answers = int(getattr(self.translator, "google_answers", 0) or 0) + 37
            for p in self.pages:
                p["offline"] = 0
                p["failed_paras"] = 0
        self._schedule_offline_upgrade("offline_job", self._offline_upgradable_pages())

    with patch.object(G.App, "_start_job", fake_start_job), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        # ---------------- B1 3 dot bi chan roi Google ve -> nang cap chay, het offline
        setup(a)
        a._schedule_offline_upgrade("offline_job", a._offline_upgradable_pages())  # cuoi dot pha 1 (giao file)
        for k in range(4):
            if getattr(a, "_auto_resume_action", None) != "offline_job":
                break
            tr.browser_block.clear("google")  # het chan 600 s (thoi gian troi)
            a._auto_resume_tick()
        st = a.status_var.get()
        stuck_txt = a.t("log_upgrade_stuck", n=4, k=3)
        check("B1a 4 dot nang cap bi chan: KHONG ngung nang cap (khong 'log_upgrade_stuck')",
              stuck_txt not in st and stuck_txt not in a.log_text.get("1.0", "end"), st)
        check("B1b van con hen nang cap 'offline_job' (khong bo lo hua)",
              getattr(a, "_auto_resume_action", None) == "offline_job", getattr(a, "_auto_resume_action", None))
        check("B1c ca 4 dot bi chan deu chay (resume) - khong chay song song", len(runs) == 4, runs)
        state["google"] = "back"
        tr.browser_block.clear("google")
        a._auto_resume_tick()
        check("B1d Google ve: dot nang cap chay (lan 5) va het doan offline",
              len(runs) == 5 and runs[-1]["google"] == "back" and a._offline_upgradable_pages() == 0, (runs, a.pages))
        check("B1e het viec -> khong con hen", not getattr(a, "_auto_resume_action", None), a._auto_resume_action)
        check("B1f trong dot nang cap co '_upgrade_attempt' (cho tick, khong cat)", all(r["flag"] for r in runs), runs)
        check("B1g het dot -> bo co", not getattr(tr, "_upgrade_attempt", False))

        # ---------------- B2 hen lai >= luc het chan cua so
        setup(a)
        runs.clear()
        state["google"] = "blocked"
        a._schedule_offline_upgrade("offline_job", 4)
        tr.browser_block.clear("google")
        a._auto_resume_tick()  # dot bi chan -> chan 600 s -> hen lai
        left = (getattr(a, "_auto_resume_at", 0) or 0) - time.time()
        check("B2 hen nang cap KHONG som hon luc het chan cua so (~600 s)", left >= 590, round(left, 1))

        # ---------------- B3 het hen ma con chan -> khong chay dot vo ich
        n_before = len(runs)
        a._auto_resume_tick()  # browser_block con ~600 s
        check("B3 con chan cua so -> khong chay dot (khong OCR lai vo ich), van hen",
              len(runs) == n_before and getattr(a, "_auto_resume_action", None) == "offline_job",
              (len(runs), n_before, a._auto_resume_action))

    # ---------------- B4 lan thu nang cap: chinh sach offline da nho KHONG cat cho xac minh
    setup(a)
    pol = tr.online_policy
    tr._upgrade_attempt = False
    r_norm = pol.verification_abort_reason()
    tr._upgrade_attempt = True
    r_upg = pol.verification_abort_reason()
    tr._upgrade_attempt = False
    check("B4a dot thuong: da nho offline -> van cat ngay (FIXC5 giu nguyen)", r_norm == "offline", r_norm)
    check("B4b lan thu nang cap -> KHONG cat (cho user tick)", r_upg is None, r_upg)
    seen = {}

    def fake_raw(text, src, dst):
        seen["flag"] = getattr(tr, "_upgrade_attempt", False)
        seen["reason"] = pol.verification_abort_reason()
        tr.last_provider = "google"
        return "Tim bom mau"

    with patch.object(tr, "_online_only_raw", fake_raw):
        ok = tr.probe_online()
    check("B4c do thu nang cap (probe_online, c5g 16:45:27) chay voi co nang cap -> khong cat",
          ok and seen.get("flag") is True and seen.get("reason") is None, seen)
    check("B4d sau do thu bo co", not getattr(tr, "_upgrade_attempt", False))

    # ---------------- B5 dem Google tra loi that
    g0 = int(getattr(tr, "google_answers", 0) or 0)
    tr._glitch_sleep = lambda *_: None
    try:
        tr._google_chunk(lambda c, s, d: "xin chao", "hello", "en", "vi")
    except Exception as e:  # noqa: BLE001
        print("B5 exc", e)
    try:
        tr._google_chunk(lambda c, s, d: "", "hello", "en", "vi")
    except Exception:  # noqa: BLE001
        pass
    g1 = int(getattr(tr, "google_answers", 0) or 0)
    check("B5 google_answers +1 khi Google tra ban dich, +0 khi rong", g1 - g0 == 1, (g0, g1))

    # ---------------- B6 user tick SAU khi lan cho da ket thuc -> app thay + nang cap ngay
    with patch.object(G.App, "_start_job", fake_start_job), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        setup(a)
        runs.clear()
        state["google"] = "blocked"
        # nhu c5g sau 16:37: ngung nang cap (khong hen) + Google bi chan cua so sau lan cat 16:45:28
        a._cancel_auto_resume()
        tr.browser_block.mark_blocked("google", retry_after=600)
        win = {"kind": "verification", "asked": 0}

        def fake_state():
            win["asked"] += 1
            return win["kind"]

        tr.google_window_state = fake_state

        def pump(sec):
            end = time.time() + sec
            while time.time() < end:
                th = getattr(a, "_verify_watch_thread", None)
                if th is not None:
                    th.join(2)
                try:
                    while True:
                        kind, payload = a.job_queue.get_nowait()
                        if kind == "call_ui":
                            payload()
                except Exception:  # noqa: BLE001
                    pass
                a.update()
                time.sleep(0.05)

        tick = getattr(a, "_verify_watch_tick", None)
        if tick is None:
            check("B6 co bo nhin cua so Google (tick)", False, "khong co _verify_watch_tick")
        else:
            state["google"] = "back"
            tick()
            pump(1.0)
            check("B6a cua so van la CAPTCHA -> khong lam gi, van chan", len(runs) == 0
                  and tr.browser_block.is_blocked("google") and win["asked"] >= 1, (runs, win))
            win["kind"] = "result"  # user da tick
            tick()
            pump(1.5)
            check("B6b user tick -> app bo chan + chay nang cap NGAY (khong doi 600 s)",
                  len(runs) == 1 and not tr.browser_block.is_blocked("google"), (runs, tr.browser_block.is_blocked("google")))
            check("B6c nang cap xong: het doan offline", a._offline_upgradable_pages() == 0, a.pages)
            # B8 khong can -> khong nhin cua so
            asked = win["asked"]
            tr.browser_block.mark_blocked("google", retry_after=600)
            tick()  # khong con viec nang cap
            pump(0.5)
            check("B8a het viec nang cap -> khong hoi cua so", win["asked"] == asked, (win["asked"], asked))
            a.pages = off_pages()
            a.settings["offline_only"] = True
            tick()
            pump(0.5)
            check("B8b Chi offline -> khong hoi cua so", win["asked"] == asked, (win["asked"], asked))
            a.settings["offline_only"] = False
            tr.browser_block.clear("google")
            tick()
            pump(0.5)
            check("B8c Google khong bi chan -> khong hoi cua so", win["asked"] == asked, (win["asked"], asked))
        try:
            del tr.google_window_state
        except AttributeError:
            pass

        # ---------------- B7 Google TRA LOI ma khong tien trien -> van ngung sau 3 lan
        setup(a)
        sched = 0
        for _ in range(10):
            a._upg_ran = True
            a._upg_g0 = int(getattr(tr, "google_answers", 0) or 0)
            a._upg_p0 = a._n3_offline_paras()
            tr.google_answers = a._upg_g0 + 5
            a._schedule_offline_upgrade("offline_job", 4)
            if getattr(a, "_auto_resume_action", None) == "offline_job":
                sched += 1
                a._cancel_auto_resume()
            else:
                break
        check("B7 Google tra loi ma khong giam: toi da 3 lan roi ngung (khong vo han)", sched == 3, sched)
        # B7b doan offline giam (trang chua giam) = tien trien -> dem lai
        setup(a)
        seq = []
        for k in range(5):
            a._upg_ran = True
            a._upg_g0 = int(getattr(tr, "google_answers", 0) or 0)
            a._upg_p0 = a._n3_offline_paras()
            tr.google_answers = a._upg_g0 + 5
            if k == 1:
                a.pages[0]["offline"] = 3  # Google dich duoc 1 phan trang -> doan giam, trang chua giam
            a._schedule_offline_upgrade("offline_job", 4)
            seq.append(getattr(a, "_auto_resume_action", None) == "offline_job")
            a._cancel_auto_resume()
        check("B7b doan offline giam = tien trien -> chua ngung sau 4 dot", seq[:4] == [True, True, True, True], seq)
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
