"""G1-G4 (1.6.8.4, user duyet 14/12/2026): ngan sach khoi luong + dong lo
day + log tu hoc nguong + backoff 30->60->120. Kiem tren PC, Google gia,
khong mang that.

Chung minh:
- G1: uoc luong truoc dot; cham ngan sach phien/ngay dung o ranh gioi trang
  (khong dung khi xong dot, khong dung khi tat); bam Tiep tuc cap them mot
  phien (khong khoa cung); gio dich tiep dung nghi 45 phut / sang mai.
- G2: lo day 4.500 byte da encode / 160 doan giam so luot goi ro ret so voi
  tran cu 50 doan tren cung du lieu nhieu trang, dau ra giong het tung doan
  (ke ca so/lieu/don vi), khong luot nao vuot tran byte.
- G3: so luong goi ghi dung cua so 10 phut/1 gio/24 gio + Lens rieng;
  record_block ghi lich su + dong log doc duoc dung so.
- G4: lich cho khi bi chan 1800 -> 3600 -> 7200 -> 7200 s.
"""
import os
import sys
import tempfile
import time
from urllib.parse import quote_plus

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, i18n, online_policy, volume_budget as vb  # noqa: E402
from app.google_batch import GoogleBatcher, RequestPace  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


# ---------------------------------------------------------------- G1 mac dinh
check("G1 mac dinh BAT, phien 100k, ngay 250k, nghi 45 phut",
      config.DEFAULT_SETTINGS["volume_budget_enabled"] is True
      and vb.settings_of({}) == (True, 100_000, 250_000, 45),
      str(vb.settings_of({})))
check("G1 tat duoc + so sai bi kep ve mac dinh",
      vb.settings_of({"volume_budget_enabled": False})[0] is False
      and vb.settings_of({"volume_budget_session_chars": "x"})[1] == 100_000)
chars, req = vb.estimate(35)
check("G1 uoc luong 35 trang ~112k ky tu, ~38 luot",
      chars == 35 * 3200 and 30 <= req <= 45, f"{chars}/{req}")
check("G1 uoc luong 0 trang = 0", vb.estimate(0) == (0, 0))

# ---------------------------------------------------------------- G1 cong
T0 = 1_800_000_000.0  # moc co dinh
gate = vb.BudgetGate({}, clock=lambda: T0)
check("G1 chua cham ngan sach -> di tiep",
      gate.after_page(10, 387, session_chars=50_000, day_chars=50_000) is None)
dec = gate.after_page(31, 387, session_chars=100_500, day_chars=100_500)
check("G1 cham ngan sach phien o ranh gioi trang 31/387",
      dec is not None and dec["kind"] == "session" and dec["done"] == 31
      and gate.waiting, str(dec))
check("G1 gio dich tiep = sau 45 phut nghi",
      dec is not None and dec["resume_at"] == T0 + 45 * 60,
      str(dec and dec["resume_at"] - T0))
check("G1 bam Tiep tuc cap them mot phien (khong khoa cung)",
      gate.user_continue() and not gate.waiting
      and gate.after_page(40, 387, session_chars=150_000, day_chars=150_000) is None)
dec2 = gate.after_page(62, 387, session_chars=200_500, day_chars=200_500)
check("G1 het phien cap them -> dung lai o trang 62",
      dec2 is not None and dec2["kind"] == "session", str(dec2))
gate.user_continue()
check("G1 xong dot thi khong dung du vuot ngan sach",
      gate.after_page(387, 387, session_chars=999_999, day_chars=999_999) is None)
gate_day = vb.BudgetGate({}, clock=lambda: T0)
dec_day = gate_day.after_page(80, 387, session_chars=10_000, day_chars=260_000)
check("G1 cham ngan sach ngay -> dung, hen sang mai",
      dec_day is not None and dec_day["kind"] == "day"
      and dec_day["resume_at"] > T0 + 3600, str(dec_day))
gate_day.user_continue()
check("G1 Tiep tuc qua ngan sach ngay -> di tiep trong ngay",
      gate_day.after_page(81, 387, session_chars=20_000, day_chars=270_000) is None)
gate_off = vb.BudgetGate({"volume_budget_enabled": False}, clock=lambda: T0)
check("G1 tat cong tac -> khong bao gio dung",
      gate_off.after_page(100, 387, session_chars=999_999, day_chars=999_999) is None)

# ---------------------------------------------------------------- G3 so luong goi
tmp = tempfile.mkdtemp(prefix="vbtest_")
vb._path_override = os.path.join(tmp, "google_volume.jsonl")
vb.reset_session(now=T0)
# 24 gio truoc: 1 luot 1000 ky tu; 2 gio truoc: 1 luot 2000; 30 phut truoc:
# 1 luot 3000 + 2 Lens; 5 phut truoc: 1 luot 4000 + 1 Lens.
vb.record_request(1000, now=T0 - 23 * 3600)
vb.record_request(2000, now=T0 - 2 * 3600)
vb.record_request(3000, now=T0 - 1800)
vb.record_request(0, kind="lens", now=T0 - 1800)
vb.record_request(0, kind="lens", now=T0 - 1700)
vb.record_request(4000, now=T0 - 300)
vb.record_request(0, kind="lens", now=T0 - 200)
w = vb.windows(now=T0)
check("G3 cua so 10 phut: 1 luot/4000 ky tu/1 Lens",
      w["10m"] == {"requests": 1, "chars": 4000, "lens": 1}, str(w["10m"]))
check("G3 cua so 1 gio: 2 luot/7000 ky tu/3 Lens",
      w["1h"] == {"requests": 2, "chars": 7000, "lens": 3}, str(w["1h"]))
check("G3 cua so 24 gio: 4 luot/10000 ky tu/3 Lens",
      w["24h"] == {"requests": 4, "chars": 10_000, "lens": 3}, str(w["24h"]))
sess = vb.session_totals()
check("G3 dem phien: 10000 ky tu/4 luot/3 Lens",
      (sess["chars"], sess["requests"], sess["lens"]) == (10_000, 4, 3), str(sess))
entry, line = vb.record_block(pace_mode="slow", pages_done=220, pages_total=387, now=T0)
check("G3 record_block dung cua so + nhip + trang",
      entry["windows"]["1h"]["chars"] == 7000 and entry["pace"] == "slow"
      and entry["pages_done"] == 220, str(entry))
check("G3 dong log doc duoc dung so",
      "2 lượt/7.000 ký tự" in line and "trang 220/387" in line
      and "Lens 1 giờ 3 lượt" in line, line)
check("G3 lich su chan doc lai duoc", (vb.last_block() or {}).get("pages_done") == 220)
vb._path_override = None
vb.reset_session()

# ---------------------------------------------------------------- G2 dong lo day
# Du lieu nhieu trang: moi trang ~60 doan ngan (nhan/o bang ~45 ky tu) +
# 6 doan van xuoi ~380 ky tu co so/lieu - dung hinh dang trang sach y khoa.
pages = []
for p in range(5):
    segs = []
    for i in range(60):
        segs.append(f"Label {p}-{i}: value {i + 2} mg/L, ratio {i + 1}.5%")
    for i in range(6):
        segs.append(
            f"Prose page {p} part {i}: the patient received "
            f"{(i + 1) * 250} mg every {i + 4} hours, the level reached "
            f"{i + 3}.5 mmol/L and the immune response rose clearly after "
            "two weeks of continuous treatment. " * 2)
    pages.append(segs)
all_segs = [s for pg in pages for s in pg]


def run_packing(segments_per_call, byte_cap, seg_cap):
    """segments_per_call: danh sach cac nhom doan gui tung lan (trang/cu).
    Tra (dau ra theo thu tu, so luot goi, byte lon nhat/luot)."""
    sent = []

    def send(text):
        sent.append(text)
        return "\n\n".join("VI:" + ln for ln in text.split("\n\n"))

    pace = RequestPace(clock=lambda: 0.0, sleep=lambda s: None)
    pace.set_gap(0)
    batcher = GoogleBatcher(send, pace=pace)
    batcher.send_singles = True  # nhu Translator that
    batcher.BATCH_QUERY_BYTES = byte_cap
    batcher.BATCH_SEGMENTS = seg_cap
    out = []
    for group in segments_per_call:
        out.extend(batcher.translate_many(group))
    max_bytes = max(len(quote_plus(q)) for q in sent)
    return out, len(sent), max_bytes, batcher.stats["chars"]


out_old, req_old, bytes_old, _ = run_packing(pages, 5000, 50)          # cu: theo trang, 50 doan
out_new, req_new, bytes_new, chars_new = run_packing([all_segs], 4500, 160)  # moi: xuyen trang, lo day
out_page_new, req_page_new, _, _ = run_packing(pages, 4500, 160)       # moi trong tung trang
check("G2 dau ra lo day = dau ra cu tung doan (ke so/lieu)",
      out_old == out_new == out_page_new
      and all(isinstance(a, str) and a.startswith("VI:") for a in out_new))
check("G2 khong luot nao vuot tran 4500 byte da encode",
      bytes_new <= 4500, f"max={bytes_new}")
check("G2 lo day xuyen trang giam luot goi ro ret (phan du trang gop lai)",
      req_new < req_old and req_new <= 6, f"cu={req_old} moi={req_new}")
# Ca tran doan la nut that: trang nhieu nhan ngan (200 nhan ~35 ky tu)
labels = [[f"Cell {p}-{i}: {i + 2} mg/L" for i in range(200)] for p in range(3)]
out_l_old, req_l_old, _, _ = run_packing(labels, 5000, 50)
out_l_new, req_l_new, _, _ = run_packing(
    [[s for pg in labels for s in pg]], 4500, 160)
check("G2 nhieu doan ngan: tran 160 giam luot >=2 lan, dau ra giong het",
      out_l_old == out_l_new and req_l_new * 2 <= req_l_old,
      f"cu={req_l_old} moi={req_l_new}")
print(f"G2 nhan ngan: cu {req_l_old} luot -> moi {req_l_new} luot")
avg = chars_new // max(1, req_new)
check("G2 ky tu trung binh/luot dat muc lo day (>2500)",
      avg > 2500, f"avg={avg} req={req_new}")
print(f"G2 so do: cu {req_old} luot (max {bytes_old} byte) -> "
      f"moi-trang {req_page_new} luot -> moi-xuyen-trang {req_new} luot, "
      f"trung binh {avg} ky tu/luot, max {bytes_new} byte")
check("G2 tran mac dinh trong code la 4800 byte / 160 doan (1.6.8.8)",
      GoogleBatcher.BATCH_QUERY_BYTES == 4800 and GoogleBatcher.BATCH_SEGMENTS == 160)

# Lech dong van bi chia doi + anh xa dung (lo day khong nuot loi)
segs_bad = [f"Sentence {i} has dose {i * 7} mg." for i in range(40)]


def send_merge(text):
    lines = text.split("\n\n")
    if len(lines) > 20:  # Google gop 2 dong dau thanh 1 -> lech dong, chia doi thi het
        lines = [lines[0] + " " + lines[1]] + lines[2:]
    return "\n\n".join("VI:" + ln for ln in lines)


pace = RequestPace(clock=lambda: 0.0, sleep=lambda s: None)
pace.set_gap(0)
_b = GoogleBatcher(send_merge, pace=pace)
_b.send_singles = True
out_bad = _b.translate_many(segs_bad)
check("G2 lech dong -> chia doi, moi doan van dung ban dich cua minh",
      out_bad == ["VI:" + s for s in segs_bad], str(out_bad[:3]))

# ---------------------------------------------------------------- G4 backoff
check("G4 lich cho 1800 -> 3600 -> 7200 -> 7200",
      online_policy.BLOCKED_BACKOFF_S == (1800.0, 3600.0, 7200.0, 7200.0)
      and online_policy.MAX_PROBE_GAP >= 7200.0,
      str(online_policy.BLOCKED_BACKOFF_S))

# ---------------------------------------------------------------- i18n + GUI noi day
for lang in ("vi", "en", "fr"):
    for key in ("chk_volume_budget", "hint_volume_budget", "lbl_budget_session",
                "lbl_budget_day", "lbl_budget_rest", "log_volume_estimate",
                "log_budget_pause_session", "log_budget_pause_day",
                "status_budget_pause", "daily_stats_line"):
        check(f"i18n {lang} co {key}", bool(i18n.STRINGS[lang].get(key)))
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "gui.py"),
           encoding="utf-8").read()
check("GUI co cong tac + o ngan sach o Nang cao",
      "volume_budget_var" in src and "budget_session_entry" in src
      and "chk_volume_budget" in src)
check("GUI uoc luong truoc dot + cong ngan sach sau trang",
      "log_volume_estimate" in src and "_budget_gate" in src
      and "log_budget_pause_" in src)
check("GUI Tiep tuc cap them phien, khong khoa cung",
      "user_continue()" in src)
check("GUI ghi log tu hoc nguong khi bi chan",
      "record_block(" in src)
check("GUI lay truoc van xuoi trang sau gop lo xuyen trang (chi lop chu)",
      "_lookahead_next_pg" in src and "_next_prose" in src)
tsrc = open(os.path.join(os.path.dirname(__file__), "..", "app", "translator.py"),
            encoding="utf-8").read()
check("translator ghi so moi luot Google that (2 duong)",
      tsrc.count("_record_google_volume(text)") >= 2)
lsrc = open(os.path.join(os.path.dirname(__file__), "..", "app", "ocr_lens.py"),
            encoding="utf-8").read()
check("Lens ghi so luot that", 'record_request(0, kind="lens")' in lsrc)

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
