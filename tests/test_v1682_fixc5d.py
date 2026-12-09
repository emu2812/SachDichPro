"""1.6.8.2 FIXC5D (UNDERSTAND §21, PC c5n 2026-12-09 21:09-21:54): che do (2), dot nang cap len Google.

Loi: user bam 'Để sau' o thong bao cho xac minh trong 1 dot -> translator.verification_deferred = True CA PHIEN ->
moi dot nang cap sau bi chan ngay (E-NET-03, 0 request Google) va khong tinh 'ket' -> hen lai ~8 phut mai mai.
Dung la: (D1) user tu choi lien tiep -> toi da STUCK_RETRY_MAX dot roi ngung + dong log_upgrade_stuck (khong vo han);
(D2) dot nang cap SAU 1 lan 'Để sau' thu lai Google (co 'de sau' da xoa khi dot bat dau); (D3) 'Để sau' 1 lan roi
Google tra loi -> nang cap chay het doan offline. GUI that (Tk), khong mang. SD_SRC=<cay cu> -> FAIL.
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
    state = {"mode": "defer"}

    def fake_start_job(self, resume=False, keep_done=False, **k):
        runs.append({"deferred_at_start": bool(getattr(self.translator, "verification_deferred", False)),
                     "mode": state["mode"]})
        if hasattr(self, "_end_upgrade_attempt"):
            self._end_upgrade_attempt()
        if state["mode"] == "defer":
            self.translator.defer_google_verification()  # user bam 'Để sau' trong dot nay
        else:
            self.translator.google_answers = int(getattr(self.translator, "google_answers", 0) or 0) + 37
            for p in self.pages:
                p["offline"] = 0
                p["failed_paras"] = 0
        self._schedule_offline_upgrade("offline_job", self._offline_upgradable_pages())

    def tick():
        tr.browser_block.clear("google")
        tr.cooldown.clear("google")
        a._auto_resume_tick()

    with patch.object(G.App, "_start_job", fake_start_job), \
            patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        # D1/D2: user tu choi moi dot
        setup(a)
        runs.clear()
        state["mode"] = "defer"
        tr.defer_google_verification()  # 'Để sau' ngay o dot pha 1
        a._schedule_offline_upgrade("offline_job", a._offline_upgradable_pages())
        for k in range(6):
            if getattr(a, "_auto_resume_action", None) != "offline_job":
                break
            tick()
        logt = a.log_text.get("1.0", "end")
        stuck_txt = a.t("log_upgrade_stuck", n=4, k=a.STUCK_RETRY_MAX)
        check("D1a tu choi lien tiep -> ngung sau toi da STUCK_RETRY_MAX dot (khong vo han)",
              1 <= len(runs) <= a.STUCK_RETRY_MAX and getattr(a, "_auto_resume_action", None) != "offline_job",
              (len(runs), getattr(a, "_auto_resume_action", None)))
        check("D1b co dong log_upgrade_stuck noi ro (khong im lang)", stuck_txt in logt, logt[-400:])
        check("D2 moi dot nang cap bat dau voi co 'de sau' DA XOA (thu lai Google)",
              runs and not any(r["deferred_at_start"] for r in runs), runs)
        check("D1c ban offline giu nguyen (khong mat trang nao)", a._offline_upgradable_pages() == 4, a.pages)

        # D3: 'Để sau' 1 lan roi Google tra loi
        setup(a)
        runs.clear()
        state["mode"] = "defer"
        tr.defer_google_verification()
        a._schedule_offline_upgrade("offline_job", a._offline_upgradable_pages())
        tick()  # dot 1: user lai de sau
        state["mode"] = "back"
        tick()  # dot 2: Google tra loi
        check("D3 'Để sau' roi Google ve -> nang cap chay, het doan offline, het hen",
              len(runs) == 2 and runs[-1]["mode"] == "back" and not runs[-1]["deferred_at_start"]
              and a._offline_upgradable_pages() == 0 and not getattr(a, "_auto_resume_action", None),
              (runs, a._offline_upgradable_pages(), getattr(a, "_auto_resume_action", None)))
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
