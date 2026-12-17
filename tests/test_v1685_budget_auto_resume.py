"""Tu dich tiep khi cham ngan sach (sua 16/12/2026, khieu nai user:
"dich cham nhu the xong khong dich tiep dung gio ma cu phai cho nguoi
bam dich tiep thi moi dich").

Ban cu 1.6.8.4: resume_at chi de hien thi, khong hen gio nao day ->
app dung cho bam tay qua ca gio da bao (test nay FAIL tren cay cu).
Ban moi: toi gio hen tu cap them phien + mo cong tam dung, khong can bam;
bam Tiep tuc som / Tam dung tay / Dung han deu huy hen, khong cap 2 lan.
Kiem tren PC, Google gia/dong ho gia + 1 ca hen gio that ngan, khong mang.
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import i18n, volume_budget as vb  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


Sched = getattr(vb, "BudgetResumeScheduler", None)
check("co bo hen tu dich tiep BudgetResumeScheduler", Sched is not None)
check("cong ngan sach co auto_continue", hasattr(vb.BudgetGate, "auto_continue"))
if Sched is None:
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    sys.exit(1)

T0 = 1_800_000_000.0

# ------------------------------------------------ ca chinh: toi gio tu day
gate = vb.BudgetGate({}, clock=lambda: T0)
dec = gate.after_page(31, 387, session_chars=100_500, day_chars=100_500)
sched = Sched()
tok = sched.arm(dec["resume_at"], dec["kind"])
check("chua toi gio hen -> chua dich tiep",
      sched.poll(T0 + 44 * 60, waiting=gate.waiting, paused=True,
                 stopped=False) is False and gate.waiting)
check("dung gio hen -> tu dich tiep (khong can bam)",
      sched.poll(T0 + 45 * 60, waiting=gate.waiting, paused=True,
                 stopped=False) is True)
check("tu cap them dung 1 phien",
      gate.auto_continue() and not gate.waiting
      and gate.after_page(40, 387, session_chars=150_000,
                          day_chars=150_000) is None)
check("hen khong ban lan hai / khong cap phien hai lan",
      sched.poll(T0 + 46 * 60, waiting=gate.waiting, paused=True,
                 stopped=False) is False
      and gate.after_page(62, 387, session_chars=200_500,
                          day_chars=200_500) is not None)

# ------------------------------------------------ bam Tiep tuc som
gate2 = vb.BudgetGate({}, clock=lambda: T0)
dec2 = gate2.after_page(31, 387, session_chars=100_500, day_chars=100_500)
sched2 = Sched()
sched2.arm(dec2["resume_at"], dec2["kind"])
sched2.cancel()  # _resume_job huy hen truoc khi cap phien
check("bam Tiep tuc som -> di ngay, toi gio hen khong cap them lan hai",
      gate2.user_continue()
      and sched2.poll(T0 + 45 * 60, waiting=gate2.waiting, paused=False,
                      stopped=False) is False
      and gate2.after_page(40, 387, session_chars=150_000,
                           day_chars=150_000) is None
      and gate2.after_page(62, 387, session_chars=200_500,
                           day_chars=200_500) is not None)

# ------------------------------------------------ Tam dung tay giu lai
gate3 = vb.BudgetGate({}, clock=lambda: T0)
dec3 = gate3.after_page(31, 387, session_chars=100_500, day_chars=100_500)
sched3 = Sched()
sched3.arm(dec3["resume_at"], dec3["kind"])
sched3.cancel()  # _pause_job khi dang cho ngan sach = giu tay
check("bam Tam dung trong luc cho -> khong tu day, van cho bam Tiep tuc",
      sched3.poll(T0 + 45 * 60, waiting=gate3.waiting, paused=True,
                  stopped=False) is False and gate3.waiting)

# ------------------------------------------------ Dung han
gate4 = vb.BudgetGate({}, clock=lambda: T0)
dec4 = gate4.after_page(31, 387, session_chars=100_500, day_chars=100_500)
sched4 = Sched()
sched4.arm(dec4["resume_at"], dec4["kind"])
check("Dung han truoc gio hen -> hen tu huy, khong day",
      sched4.poll(T0 + 45 * 60, waiting=gate4.waiting, paused=False,
                  stopped=True) is False and not sched4.armed)

# ------------------------------------------------ ngan sach ngay
gate5 = vb.BudgetGate({}, clock=lambda: T0)
dec5 = gate5.after_page(80, 387, session_chars=10_000, day_chars=260_000)
sched5 = Sched()
sched5.arm(dec5["resume_at"], dec5["kind"])
check("ngan sach ngay: toi gio hen sang mai -> tu dich tiep",
      dec5["kind"] == "day"
      and sched5.poll(dec5["resume_at"], waiting=gate5.waiting, paused=True,
                      stopped=False) is True and gate5.auto_continue())

# ------------------------------------------------ hen gio that (ngan)
gate6 = vb.BudgetGate({"volume_budget_rest_min": 0}, clock=time.time)
dec6 = gate6.after_page(31, 387, session_chars=100_500, day_chars=100_500)
# nghi 0 phut -> resume_at = bay gio; dat hen that +1,2s de do vong day
sched6 = Sched()
sched6.arm(time.time() + 1.2, "session")
pause_ev = threading.Event()
pause_ev.set()  # luong dich dang dung o cong tam dung nhu that
fired = []


def waiter():
    while True:
        left = sched6.seconds_left(time.time())
        if left is None:
            return
        if left <= 0:
            if sched6.poll(time.time(), waiting=gate6.waiting,
                           paused=pause_ev.is_set(), stopped=False):
                gate6.auto_continue()
                pause_ev.clear()
                fired.append(time.time())
            return
        time.sleep(min(30.0, max(0.2, left)))


t_start = time.time()
th = threading.Thread(target=waiter, daemon=True)
th.start()
th.join(timeout=5)
elapsed = time.time() - t_start
check("hen gio that 1,2s: tu mo cong tam dung khong can bam",
      not pause_ev.is_set() and len(fired) == 1 and 1.0 <= elapsed <= 3.0,
      f"elapsed={elapsed:.2f} fired={len(fired)}")

# ------------------------------------------------ noi day GUI + chu that
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "gui.py"),
           encoding="utf-8").read()
check("GUI hen tu dich tiep o ca 2 diem dung ngan sach (trang + giua file)",
      src.count("self._budget_arm_auto_resume(_dec)") == 2)
check("GUI xu ly su kien toi gio tren luong chinh",
      '"budget_auto_resume"' in src and "_budget_auto_fire" in src
      and "auto_continue()" in src)
check("GUI huy hen khi Tiep tuc som / Dung han / Tam dung tay",
      src.count("_budget_cancel_auto_resume()") >= 4)
for lang in ("vi", "en", "fr"):
    for key in ("log_budget_auto_resume", "status_budget_auto_resume",
                "log_budget_auto_cancelled"):
        check(f"i18n {lang} co {key}", bool(i18n.STRINGS[lang].get(key)))
check("chu tieng Viet noi dung su that: se tu dich tiep",
      "tự dịch tiếp" in i18n.STRINGS["vi"]["status_budget_pause"]
      and "tự dịch tiếp" in i18n.STRINGS["vi"]["log_budget_pause_session"])

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
