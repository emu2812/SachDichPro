"""D2/D3/D4/E3/E4 (1.6.8.4) - kiem nho tren PC, khong mang.
D2: cau nhac >50 trang co trong i18n + logic dem trang chon.
D3: snapshot luu wait_reason; tom tat mo lai co ly do + gio.
D4: daily_stats cong trang/lan chan, ngay moi reset.
E3: thong bao chan co tieu de rieng; E4: ETA theo toc do that."""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, daily_stats, i18n  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


for lang in ("vi", "en", "fr"):
    for key in ("warn_many_pages", "resume_saved_why", "resume_saved_hint",
                "notify_title_blocked", "daily_stats_line", "btn_export_partial"):
        check(f"i18n {lang} co {key}", bool(i18n.STRINGS[lang].get(key)))
check("D2 cau nhac ghi 15-20 trang + khong chan",
      "15" in i18n.STRINGS["vi"]["warn_many_pages"]
      and "vẫn dịch" in i18n.STRINGS["vi"]["warn_many_pages"])

# D4
d0 = daily_stats.load()
check("D4 ban dau 0", d0["pages"] == 0 and d0["blocked"] == 0, str(d0))
daily_stats.add(pages=20, paras=100)
d1 = daily_stats.add(blocked=1)
check("D4 cong trang + lan chan", d1["pages"] == 20 and d1["blocked"] == 1
      and len(d1["blocked_at"]) == 1, str(d1))
# ngay cu -> reset
with open(daily_stats._path(), "w", encoding="utf-8") as fh:
    json.dump({"date": "2020-01-01", "pages": 999, "blocked": 9}, fh)
check("D4 ngay moi reset", daily_stats.load()["pages"] == 0)

# D3: snapshot chua wait_reason (doc code gui - kiem bang chuoi nguon)
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "gui.py"),
           encoding="utf-8").read()
check("D3 snapshot luu wait_reason", '"wait_reason"' in src)
check("D3 mo lai tom tat ly do + goi y xuat phan da dich",
      "resume_saved_why" in src and "resume_saved_hint" in src)
check("D2 nhac khi >50 trang o _start_job", "_sel_n > 50" in src)
check("E3 thong bao Windows khi bi chan", "notify_title_blocked" in src
      and "_attn_notify" in src)
check("E4 ETA theo toc do that co san", "def _eta_text" in src
      and "còn khoảng" in i18n.STRINGS["vi"]["eta_left"])
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
