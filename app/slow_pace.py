"""Nhịp chậm cho sách dài (1.6.8.4, user duyệt 14/12/2026).

Bối cảnh thật: dịch liền 220 trang một đợt -> Google chặn; bản cũ thử lại
mỗi 60 s cả đêm nên chặn không tự hết (A1 đã sửa phần chờ khi bị chặn).
Mục này là PHÒNG NGỪA: một công tắc, mặc định TẮT, không đổi chất lượng
dịch/gom lô/đầu ra — chỉ giãn nhịp gọi dịch vụ và tự nghỉ giữa các khối trang.

Giá trị chọn từ nhịp hiện tại + lời khuyên đã dùng với người dùng
("từng chương 15-20 trang, nghỉ vài phút"):
- Google: 5 s -> 12 s giữa hai lượt gọi (chưa tới một nửa số lượt/phút).
- Lens: 4 s -> 10 s. Lens đi endpoint riêng
  (lensfrontend-pa.googleapis.com), không chung đường quota với Google
  Dịch, nhưng cùng IP nên vẫn giãn để tổng lượt gọi Google/phút giảm.
- Nghỉ 4 phút sau mỗi 20 trang đã dịch (không nghỉ khi đã xong đợt).
Không hứa Google sẽ không chặn — đây là nhịp thận trọng, không phải quota.
"""
import datetime
import threading
import time

SETTING_KEY = "slow_pace_long_book"
NORMAL_GOOGLE_GAP_S = 5.0
SLOW_GOOGLE_GAP_S = 12.0
NORMAL_LENS_GAP_S = 4.0
SLOW_LENS_GAP_S = 10.0
REST_EVERY_PAGES = 20
REST_S = 240.0
# S11 (1.6.8.6): lua chon noi nhip cham - mac dinh "careful" giu nguyen
# 12/10 giay; "faster" chi khi user tu chon (8/7 giay, nguy co bi chan
# cao hon - nhan ro trong Cai dat). Nghi 4 phut/20 trang giu nguyen ca hai.
LEVEL_KEY = "slow_pace_level"
LEVELS = {"careful": (SLOW_GOOGLE_GAP_S, SLOW_LENS_GAP_S),
          "faster": (8.0, 7.0)}


def level_of(settings):
    lv = str((settings or {}).get(LEVEL_KEY) or "careful")
    return lv if lv in LEVELS else "careful"


def enabled(settings):
    return bool((settings or {}).get(SETTING_KEY) is True)


def apply(enabled_flag, level="careful"):
    """Đặt nhịp toàn tiến trình (Google + Lens). Trả (google_gap, lens_gap).
    level chi co tac dung khi bat nhip cham; mac dinh careful = nhu cu."""
    if enabled_flag:
        g, l = LEVELS.get(level, LEVELS["careful"])
    else:
        g, l = NORMAL_GOOGLE_GAP_S, NORMAL_LENS_GAP_S
    try:
        from .google_batch import GOOGLE_PACE

        GOOGLE_PACE.set_gap(g)
    except Exception:  # noqa: BLE001 - nhịp không bao giờ làm hỏng đợt dịch
        pass
    try:
        from . import ocr_lens

        ocr_lens.set_min_gap(l)
    except Exception:  # noqa: BLE001
        pass
    return g, l


def rest_due(done, total, every=REST_EVERY_PAGES):
    """Nghỉ khi vừa xong một khối `every` trang và đợt chưa kết thúc."""
    try:
        done, total, every = int(done), int(total), int(every)
    except (TypeError, ValueError):
        return False
    return every > 0 and done > 0 and done % every == 0 and done < total


def clock_after(seconds, now=None):
    """'HH:MM' giờ địa phương sau `seconds` giây (cho thông báo nghỉ)."""
    base = now if now is not None else datetime.datetime.now()
    return (base + datetime.timedelta(seconds=float(seconds))).strftime("%H:%M")


class RestController:
    """Nghỉ giữa các khối trang; Tạm dừng/Dừng hẳn cắt nghỉ ngay (<= tick).

    should_stop / should_pause: callable -> bool (nút của GUI).
    notify(done, total, rest_s, resume_clock): báo một lần khi bắt đầu nghỉ.
    clock/sleep tiêm được để kiểm trên PC bằng đồng hồ giả.
    """

    def __init__(self, rest_s=REST_S, every=REST_EVERY_PAGES, tick_s=0.2,
                 clock=time.monotonic, sleep=time.sleep):
        self.rest_s = float(rest_s)
        self.every = int(every)
        self.tick_s = float(tick_s)
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self.resting = False
        self.rests_done = 0

    def rest_now(self, should_stop=None, should_pause=None, notify=None):
        """Nghi ngay 1 lan (nghi trong 1 file Office dai theo ky tu)."""
        with self._lock:
            self.resting = True
        try:
            if notify is not None:
                try:
                    notify(self.rest_s, clock_after(self.rest_s))
                except Exception:  # noqa: BLE001
                    pass
            end = self._clock() + self.rest_s
            while self._clock() < end:
                if (should_stop and should_stop()) or (should_pause and should_pause()):
                    break
                self._sleep(min(self.tick_s, max(0.0, end - self._clock())))
            self.rests_done += 1
            return True
        finally:
            with self._lock:
                self.resting = False

    def after_page(self, done, total, should_stop=None, should_pause=None,
                   notify=None):
        """Gọi sau mỗi trang vừa dịch xong. Trả True nếu đã nghỉ (kể cả bị
        cắt bởi Tạm dừng/Dừng), False nếu chưa tới mốc nghỉ."""
        if not rest_due(done, total, self.every):
            return False
        with self._lock:
            self.resting = True
        try:
            if notify is not None:
                try:
                    notify(done, total, self.rest_s, clock_after(self.rest_s))
                except Exception:  # noqa: BLE001 - thông báo lỗi không chặn nghỉ
                    pass
            end = self._clock() + self.rest_s
            while self._clock() < end:
                if (should_stop and should_stop()) or (should_pause and should_pause()):
                    break
                self._sleep(min(self.tick_s, max(0.0, end - self._clock())))
            self.rests_done += 1
            return True
        finally:
            with self._lock:
                self.resting = False
