"""1.6.8.2 FIX-UPG2 (UNDERSTAND §23, PC c5r 2026-12-10 09:02): che do (2), sau khi KHO (PendingUpgrades) nang cap
xong file, hen 'offline_job' cu cua pha 1 chay ca dot _start_job(resume=True) (OCR dung lai + gui lai Google + tom tat
"Chua xong hoan toan" + bao "Da nang cap" lan 2). Dung la: nguon nao kho lam xong -> huy hen, chi cap nhat BANG TRANG
(khong OCR, khong ghi file, 1 lan bao). GUI that (Tk), khong mang. SD_SRC=<cay cu> -> FAIL (U1, U3, U4, U5).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import threading  # noqa: E402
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


BASE = os.path.join(config.BASE_DIR, "u2in")
os.makedirs(BASE, exist_ok=True)
A_PNG, B_PNG, DOCX = (os.path.join(BASE, n) for n in ("G1_p2.png", "G4_p3.png", "real.docx"))
OCR_W = "OCR: 3 tu to vang (bo doc phan van ve dau)"


def nc(p):
    return os.path.normcase(os.path.abspath(p))


def main():
    a = G.App()
    a.update()
    tr = a.translator
    st = {"store": [], "after": [], "starts": [], "tpd": [], "office": [], "reports": 0, "reps": {}}

    off_w = a.t("warn_offline_block", n=12)

    def mk_pages(with_office=False):
        ps = []
        for src in (A_PNG, B_PNG):
            ps.append({"source": src, "page_in_file": 0, "orig": "Orig one.\n\nOrig two.", "trans": "Ban offline.\n\nBan off 2.",
                       "offline": 12, "failed_paras": 0, "warnings": [off_w, OCR_W]})
        if with_office:
            ps.append({"source": DOCX, "page_in_file": 0, "office": True, "orig": "", "trans": "Bao cao offline",
                       "offline": 7, "failed_paras": 1, "warnings": [a.t("warn_offline_block", n=7)]})
        return ps

    def fake_pending():
        return [dict(j) for j in st["store"]]

    def fake_upgrade_blocks(on_done):
        # kho chay xong: nguon trong 'after' con lai, cac nguon khac da thay file
        st["store"] = [dict(j) for j in st["after"]]
        tr.last_upgrade_reports = dict(st["reps"])
        on_done(75)
        return "started"

    def fake_tpd(self, page, opts, explicit=False):
        st["tpd"].append(page.get("source"))
        st["warn_at_tpd"] = list(page.get("warnings") or [])
        page["trans"] = "Ban Google.\n\nBan Google 2."
        page["offline"] = 0
        page["failed_paras"] = 0

    def fake_start_job(self, resume=False, keep_done=False, **k):
        st["starts"].append(resume)

    orig_upg = G.App._on_offline_upgraded

    def count_upg(self, n):
        before = getattr(self, "_upgrade_reported", False)
        orig_upg(self, n)
        if not before and getattr(self, "_upgrade_reported", False):
            st["reports"] += 1

    def setup(store_srcs, after_srcs, with_office=False, reps=None):
        config.apply_translate_mode(a.settings, "online_ask_offline")
        a.settings["offline_fallback_policy"] = "offline"
        a.settings["offline_only"] = False
        tr.settings = a.settings
        tr.browser_block.clear("google")
        tr.cooldown.clear("google")
        a._cancel_auto_resume()
        a._upg_n, a._upg_prev, a._upg_ran = 0, None, False
        a.job_thread = None
        a.files = [A_PNG, B_PNG] + ([DOCX] if with_office else [])
        a.pages = mk_pages(with_office)
        st.update(store=[{"src": s, "dst": s + "-vi"} for s in store_srcs],
                  after=[{"src": s, "dst": s + "-vi"} for s in after_srcs], starts=[], tpd=[], office=[], reports=0,
                  reps=reps or {})
        a._upgrade_pending_sources = set()
        a._schedule_offline_upgrade("offline_job", a._offline_upgradable_pages())  # hen cuoi pha 1

    def pump(sec=3.0):
        t0 = time.time()
        while time.time() - t0 < sec:
            a.update()
            try:
                a._poll_queue()
            except Exception:  # noqa: BLE001
                pass
            th = getattr(a, "_image_upgrade_thread", None)
            if (th is None or not th.is_alive()) and time.time() - t0 > 1.0:
                a.update()
                break
            time.sleep(0.05)
        for _ in range(5):
            a.update()
            time.sleep(0.02)

    def fire_timer():
        """Gia lap luc hen cu den gio (nhu 60 s sau tren PC)."""
        tr.browser_block.clear("google")
        tr.cooldown.clear("google")
        if getattr(a, "_auto_resume_action", None):
            a._auto_resume_tick()
        else:
            # cay moi: khong con hen -> van goi tick de chac chan khong chay dot (bao ve U5)
            a._auto_resume_action = None

    with patch.object(tr, "pending_offline_upgrades", fake_pending), \
            patch.object(tr, "upgrade_offline_blocks", fake_upgrade_blocks, create=True), \
            patch.object(G.App, "_translate_page_data", fake_tpd), \
            patch.object(G.App, "_start_job", fake_start_job), \
            patch.object(G.App, "_on_offline_upgraded", count_upg), \
            patch.object(G.App, "_start_image_upgrade", lambda self: None), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        # U1: 2 anh (gop 1 PDF), kho lam xong ca 2 -> huy hen, cap nhat bang trang, 1 lan bao, khong chay dot
        setup([A_PNG, B_PNG], [])
        check("U0 cuoi pha 1 co hen 'offline_job'", getattr(a, "_auto_resume_action", None) == "offline_job",
              getattr(a, "_auto_resume_action", None))
        a._start_pending_upgrade()
        pump()
        act = getattr(a, "_auto_resume_action", None)
        fire_timer()
        pump(1.0)
        check("U1a kho xong -> hen 'offline_job' cu da huy", act is None, act)
        check("U1b khong chay dot _start_job nao (khong OCR, khong gui lai ca dot)", st["starts"] == [], st["starts"])
        check("U1c bang trang cap nhat ban Google (2 trang, offline=0)",
              sorted(st["tpd"]) == sorted([A_PNG, B_PNG]) and all(not p.get("offline") for p in a.pages),
              (st["tpd"], [p.get("offline") for p in a.pages]))
        check("U1d chi 1 lan bao 'Da nang cap'", st["reports"] == 1, st["reports"])

        # U2: 1 nguon kho CHUA xong (B con trong kho) -> giu hen cu (dot GUI van can), khong cap nhat bang
        setup([A_PNG, B_PNG], [B_PNG])
        a._start_pending_upgrade()
        pump()
        check("U2 nguon chua xong -> hen 'offline_job' giu nguyen, bang trang khong dong",
              getattr(a, "_auto_resume_action", None) == "offline_job" and st["tpd"] == [],
              (getattr(a, "_auto_resume_action", None), st["tpd"]))

        # U3: trang Office -> dung lai bao cao kho, KHONG dich lai trang Office; canh bao offline cu bo, OCR giu
        rep = {"status": "ok", "src_chars": 100, "ok_chars": 100, "failed_blocks": 0, "warnings": [], "failure_reasons": {}}
        setup([A_PNG, B_PNG, DOCX], [], with_office=True, reps={nc(DOCX): (DOCX + "-vi", rep)})
        a._start_pending_upgrade()
        pump()
        off_p = [p for p in a.pages if p.get("office")][0]
        img_p = [p for p in a.pages if not p.get("office")][0]
        check("U3a trang Office cap nhat tu bao cao kho (khong dich lai, offline=0, failed=0)",
              DOCX not in st["tpd"] and not off_p.get("offline") and not off_p.get("failed_paras")
              and getattr(a, "_auto_resume_action", None) is None,
              (st["tpd"], off_p.get("offline"), off_p.get("failed_paras"), getattr(a, "_auto_resume_action", None)))
        check("U4 canh bao offline cu bi bo TRUOC khi dich lai, canh bao OCR giu",
              off_w not in (st.get("warn_at_tpd") or [off_w]) and OCR_W in (st.get("warn_at_tpd") or [])
              and off_w not in (img_p.get("warnings") or []) and OCR_W in (img_p.get("warnings") or []),
              (st.get("warn_at_tpd"), img_p.get("warnings")))

        # U5: chot chan - hen 'offline_job' den gio ma bang trang + kho khong con viec -> khong chay dot
        setup([], [])
        for p in a.pages:
            p["offline"] = 0
            p["failed_paras"] = 0
        a._auto_resume_action = "offline_job"
        st["starts"] = []
        a._auto_resume_tick()
        pump(0.5)
        check("U5 khong con viec -> hen den gio KHONG chay _start_job", st["starts"] == [], st["starts"])

        # U6: user bam Dich trong luc cho -> bo cap nhat bang trang (dot moi tu lam)
        setup([A_PNG, B_PNG], [])
        alive = threading.Event()
        jt = threading.Thread(target=alive.wait, args=(5,), daemon=True)
        jt.start()
        a.job_thread = jt
        a._start_pending_upgrade()
        pump(1.5)
        alive.set()
        jt.join(2)
        a.job_thread = None
        check("U6 dot user dang chay -> khong cap nhat bang trang song song", st["tpd"] == [], st["tpd"])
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
