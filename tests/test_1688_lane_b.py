"""1.6.8.8 lane B synthetic: A1/A5/R2/R3/C4/C5 + (2) bang chan + (3)
kiem tra nhanh. Khong trich sach that, 0 Google/Lens/mang."""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


from app import auto_resume as AR  # noqa: E402
from app import job_plan1688 as JP  # noqa: E402
from app import lane_b_extras as LX  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="lb1688_")
BASE = os.path.join(ROOT, "data")
os.makedirs(BASE)

# ---- synthetic PDF with TOC chapters
import fitz  # noqa: E402
book = os.path.join(ROOT, "SachTongHop.pdf")
doc = fitz.open()
for i in range(30):
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(60, 80, 535, 300),
                      f"Synthetic page {i + 1}. Cells and tissues are "
                      f"described here for testing only.", fontsize=12)
doc.set_toc([[1, "Chuong mot", 1], [2, "Muc nho", 3],
             [1, "Chuong hai", 11], [1, "Chuong ba", 21]])
doc.save(book)
doc.close()

# R2-2 chapters
chs, total = JP.chapters_for_pdf(book)
check("R2-2 chuong tu muc luc cap1", chs == [("Chuong mot", 1, 10),
      ("Chuong hai", 11, 20), ("Chuong ba", 21, 30)] and total == 30, str(chs))
roitt_like = JP.chapters_from_toc(
    [[1, "Part 1", 22]] + [[2, f"Chapter {i}", 22 + i * 20] for i in range(8)]
    + [[1, "Part 2", 340]], 578)
check("R2-2 sach Phan/Chuong: chuong la cap 2",
      len(roitt_like) == 8 and roitt_like[0][0] == "Chapter 0", str(roitt_like))
check("R2-2 uu tien chuong truoc",
      JP.priority_page_order(30, [0, 1], (21, 30))[:3] == [20, 21, 22])

# R2-1 recognise / moved / same-name different
JP.register_partial(BASE, book, done_pages=[0, 1, 2], total=30,
                    phase="translate")
rec = JP.recognise(BASE, book)
check("R2-1 nhan dien sach dich do", rec["kind"] == "resume"
      and rec["done_pages"] == [0, 1, 2], str(rec))
moved = os.path.join(ROOT, "TenKhac.pdf")
shutil.copy2(book, moved)
rec2 = JP.recognise(BASE, moved)
check("R2-1 doi ten van nhan dien", rec2["kind"] == "resume" and rec2["moved"])
other_dir = os.path.join(ROOT, "khac")
os.makedirs(other_dir)
other = os.path.join(other_dir, "SachTongHop.pdf")
doc = fitz.open()
pg = doc.new_page()
pg.insert_textbox(fitz.Rect(60, 80, 500, 200), "Different content entirely.",
                  fontsize=12)
doc.save(other)
doc.close()
rec3 = JP.recognise(BASE, other)
check("R2-1 cung ten khac noi dung canh bao",
      rec3["kind"] == "same_name_different" and rec3["done_pages"] == [],
      str(rec3))

# R2-3/R3-1/C4 plan + eta + morning
plan = JP.plan_today(30, [0, 1, 2], day_remaining=16000,
                     chars_per_page=3200, priority=(21, 30))
check("R3-1 dich tiep hom nay vua ngan sach + uu tien chuong",
      plan["pages"] == [20, 21, 22, 23, 24] and plan["est_chars"] == 16000,
      str(plan))
plan_ex = JP.plan_today_excluding(30, [0, 1, 2], excluded_pages=[20, 21],
                                  day_remaining=6400, chars_per_page=3200,
                                  priority=(21, 30))
check("LaneA diem loai tru: trang khong can dich khong vao danh sach gui",
      20 not in plan_ex["pages"] and 21 not in plan_ex["pages"]
      and plan_ex["pages"][:2] == [22, 23], str(plan_ex))
eta = JP.eta_finish(27, day_budget=250000, day_used=200000,
                    chars_per_page=3200)
check("R2-3 ngay du kien xong", eta["days"] == 2
      and eta["today_remaining"] == 50000, str(eta))
check("R2-3 dong ngan sach", "còn 50.000" in JP.budget_line(
    200000, 250000, 27, 3200))
days = JP.multi_day_plan(30, [0, 1, 2], day_budget=32000, day_used=16000,
                         chars_per_page=3200)
check("C4 lich nhieu ngay", [d["count"] for d in days] == [5, 10, 10, 2],
      str(days))
check("C4 bao buoi sang", "đã dịch tới trang 3/30" in JP.morning_status(
    "Sach", 3, 30, 200000, 250000, 3200))
check("R2-3 nhip that", JP.pace_chars_per_page(10, 40000) == 4000
      and JP.pace_chars_per_page(1, 99999) == 3200)

# R2-4 disk
est = JP.disk_estimate([(book, 30)], ROOT, BASE)
check("R2-4 uoc luong xuat + o trong", est["export_bytes"] > 0
      and est["free_bytes"] > 0 and est["level"] in ("ok", "low"), str(est))
check("R2-4 dong dia", "Dung lượng xuất ước tính" in JP.disk_line(est))

# (2) wait panel 3 states
now = 1_800_000_000.0
for reason, kind, needs in (("verification", "verify", True),
                            ("blocked", "blocked", False),
                            ("network", "network", False)):
    k = JP.classify_wait(reason, has_verify_box=(kind == "verify"))
    panel = JP.wait_panel(k, 12, 30, retry_at=now + 1800, now=now)
    check(f"(2) bang chan {kind}", k == kind and panel["needs_user"] is needs
          and "trang 12/30" in panel["text"]
          and "30 phút" in panel["countdown"], panel["text"])
check("(2) chan khoi luong noi ro khong co o de tich",
      "không có ô xác minh" in JP.wait_panel("blocked", 1, 9, now + 60, now)["text"])
check("(2) xac minh noi ro app khong tu tich",
      "không tự tích" in JP.wait_panel("verify", 1, 9, now + 60, now)["text"])

# (3) preflight summary
pf = JP.preflight_summary(files=[book], page_range="1-10",
                          out_format="PDF", save_dir=ROOT, day_used=200000,
                          day_budget=250000, disk=est)
check("(3) kiem tra nhanh du 6 muc", len(pf["rows"]) == 6
      and pf["can_start"], str(pf))
pf_bad = JP.preflight_summary(files=[], day_used=250000, day_budget=250000,
                              disk={"level": "blocked", "free_bytes": 1,
                                    "export_bytes": 10})
check("(3) kiem tra nhanh canh bao ro muc hong", not pf_bad["can_start"]
      and len(pf_bad["warnings"]) >= 3, str(pf_bad))

# A1 queue priority + backup/restore daily incl state
settings = {}
JP.set_queue_priority(settings, book, 10)
check("A1 uu tien hang doi", JP.queue_priority_of(settings, book) == 10
      and LX.order_queue([other, book],
                         {os.path.abspath(book): 10})[0] == book)
for name, data in (("settings.json", {"glossary": {"cell": "te bao"}}),
                   ("paused_job.json", {"files": [book], "done": 3}),
                   ("range_done.json", {}), ("history.json", {"items": []})):
    with open(os.path.join(BASE, name), "w", encoding="utf-8") as fh:
        json.dump(data, fh)
for dbname in ("translate_cache.db", "user_edits.db"):
    con = sqlite3.connect(os.path.join(BASE, dbname))
    con.execute("CREATE TABLE t(x TEXT)")
    con.execute("INSERT INTO t VALUES ('ban-dau')")
    con.commit()
    con.close()
bk = LX.backup_databases(BASE, today="2026-12-18")
check("A1 sao luu gom TM/ban sua/dot do/cai dat",
      set(bk["files"]) >= {"translate_cache.db", "user_edits.db",
                           "paused_job.json", "settings.json"}, str(bk))
with open(os.path.join(BASE, "paused_job.json"), "w", encoding="utf-8") as fh:
    json.dump({"files": [], "done": 0}, fh)
restored = LX.restore_backup(BASE, bk["dir"])
st = json.load(open(os.path.join(BASE, "paused_job.json"), encoding="utf-8"))
check("A1 khoi phuc mot cham giu dot do", "paused_job.json" in restored
      and st["done"] == 3, str(restored))

# R3-5 backup before update + rollback simulate
pre = JP.backup_before_update(BASE, version="1.6.8.7",
                              settings={"glossary": {"cell": "te bao"}})
# simulate update: new settings + edit row + job cleared
with open(os.path.join(BASE, "settings.json"), "w", encoding="utf-8") as fh:
    json.dump({"glossary": {}, "new": True}, fh)
con = sqlite3.connect(os.path.join(BASE, "user_edits.db"))
con.execute("UPDATE t SET x='sau-cap-nhat'")
con.commit()
con.close()
restored2 = JP.restore_state_backup(BASE, pre["dir"])
con = sqlite3.connect(os.path.join(BASE, "user_edits.db"))
val = con.execute("SELECT x FROM t").fetchone()[0]
con.close()
cfg = json.load(open(os.path.join(BASE, "settings.json"), encoding="utf-8"))
check("R3-5 quay lai truoc cap nhat giu ban sua/cai dat",
      "user_edits.db" in restored2 and val == "ban-dau"
      and cfg.get("glossary"), f"{restored2} {val} {cfg}")

# C5 auto backup edits/glossary + restore
dest = os.path.join(ROOT, "sao-luu-user")
auto = JP.auto_backup_edits(BASE, dest,
                            {"glossary": {"cell": "te bao"},
                             "book_glossaries": {}, "never_translate": ["DNA"]})
con = sqlite3.connect(os.path.join(BASE, "user_edits.db"))
con.execute("UPDATE t SET x='bi-sua-sau'")
con.commit()
con.close()
res = JP.restore_auto_backup(BASE, dest)
con = sqlite3.connect(os.path.join(BASE, "user_edits.db"))
val2 = con.execute("SELECT x FROM t").fetchone()[0]
con.close()
check("C5 tu sao luu + khoi phuc ban sua/tu dien",
      auto and res["restored"] and val2 == "ban-dau"
      and res["glossary"]["never_translate"] == ["DNA"], str(res))

# R3-4 safe cleanup
cache = os.path.join(BASE, "cache", "page_build")
os.makedirs(cache)
with open(os.path.join(cache, "x.bin"), "wb") as fh:
    fh.write(b"x" * 5000)
old = time.time() - 3 * 86400
os.utime(cache, (old, old))
plan_c = JP.cache_cleanup_plan(BASE, min_age_days=1)
check("R3-4 danh sach don chi dem an toan",
      plan_c["total_bytes"] >= 5000
      and all("translate_cache" not in i["path"]
              and "user_edits" not in i["path"] for i in plan_c["items"]),
      str(plan_c))
out = JP.cache_cleanup_execute(BASE, plan_c)
check("R3-4 don xong bao byte giai phong, giu ban dich/sua",
      out["freed_bytes"] >= 5000 and not os.path.exists(cache)
      and os.path.exists(os.path.join(BASE, "translate_cache.db"))
      and os.path.exists(os.path.join(BASE, "user_edits.db")), str(out))
evil = JP.cache_cleanup_execute(BASE, {"items": [
    {"path": os.path.join(BASE, "user_edits.db"), "bytes": 1}]})
check("R3-4 khong bao gio xoa ban sua ke ca danh sach gia",
      evil["freed_bytes"] == 0
      and os.path.exists(os.path.join(BASE, "user_edits.db")))

# A5 checkpoint atomic + bak fallback (torn write)
state1 = {"files": [book], "done": 3, "total": 30, "phase": "translate",
          "pages": [{"source": book, "page_in_file": 2}]}
check("A5 ghi checkpoint", AR.write_state(BASE, state1))
state2 = dict(state1, done=4)
AR.write_state(BASE, state2)
with open(AR.state_path(BASE), "w", encoding="utf-8") as fh:
    fh.write("{hong giua chung")
back, err = AR.read_state(BASE)
check("A5 file ghi do hong -> doc ban .bak truoc",
      err is None and back["done"] == 3, f"{back} {err}")

# A5 kill process mid-phase: child writes checkpoint+edit then sleeps;
# parent kills it (power loss), state/edit must survive exact.
child_code = r'''
import json, os, sqlite3, sys, time
sys.path.insert(0, sys.argv[1])
from app import auto_resume as AR
base, phase, book = sys.argv[2], sys.argv[3], sys.argv[4]
st = {"files": [book], "done": 7, "total": 30, "phase": phase,
      "pages": [{"source": book, "page_in_file": i} for i in range(7)]}
AR.write_state(base, st)
con = sqlite3.connect(os.path.join(base, "user_edits.db"))
con.execute("INSERT INTO t VALUES (?)", ("sua-" + phase,))
con.commit(); con.close()
print("READY", phase, flush=True)
time.sleep(60)
'''
repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for phase in ("translate", "write", "export", "edit"):
    proc = subprocess.Popen(
        [sys.executable, "-c", child_code, repo, BASE, phase, book],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace")
    line = proc.stdout.readline()
    proc.kill()  # mat dien / tat ngang
    proc.wait(timeout=30)
    back, err = AR.read_state(BASE)
    con = sqlite3.connect(os.path.join(BASE, "user_edits.db"))
    rows = [r[0] for r in con.execute("SELECT x FROM t")]
    con.close()
    check(f"A5 giet tien trinh pha {phase}: tiep dung cho, khong mat sua",
          "READY" in line and err is None and back["done"] == 7
          and back["phase"] == phase and f"sua-{phase}" in rows,
          f"{line} {back} {rows}")

# Toc do 1.6.8.8: gom lo day hon, dau ra tung doan giong het, tong ky tu
# gui khong tang, it luot hon. Fake send: dich tung dong xac dinh.
from app.google_batch import GoogleBatcher, RequestPace  # noqa: E402
_segs = [f"Segment {i} " + "cell tissue " * (8 + i % 17) for i in range(240)]


def _run_batch(cap):
    calls = []

    def _send(joined):
        calls.append(joined)
        return "\n\n".join("VI:" + ln for ln in joined.split("\n\n"))
    _pace = RequestPace(); _pace.set_gap(0)
    b = GoogleBatcher(send=_send, pace=_pace)
    b.BATCH_QUERY_BYTES = cap
    b.send_singles = True
    out = b.translate_many(_segs)
    return out, calls, b.stats["chars"]


_out_old, _calls_old, _chars_old = _run_batch(4500)
_out_new, _calls_new, _chars_new = _run_batch(4800)
check("Toc do gom lo: dau ra tung doan giong het",
      _out_old == _out_new and all(o and o.startswith("VI:") for o in _out_new))
check("Toc do gom lo: it luot hon, tong ky tu gui khong tang",
      len(_calls_new) < len(_calls_old) and _chars_new <= _chars_old + 4,  # +2 ky tu dau phan cach lo
      f"old={len(_calls_old)}/{_chars_old} new={len(_calls_new)}/{_chars_new}")
print(f"BATCH_MEASURE old_calls={len(_calls_old)} new_calls={len(_calls_new)} "
      f"old_chars={_chars_old} new_chars={_chars_new} "
      f"avg_new={_chars_new // max(1, len(_calls_new))}", flush=True)
check("Toc do: tran lo 4800 duoi tran dich vu 5000",
      GoogleBatcher.BATCH_QUERY_BYTES == 4800)

print(f"\nTOTAL {len(passed)}/{len(passed) + len(failed)} "
      f"failed={failed}")
sys.exit(1 if failed else 0)
