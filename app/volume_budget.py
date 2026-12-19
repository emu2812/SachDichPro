"""Ngân sách khối lượng dịch + sổ lượng gọi Google (1.6.8.4, user duyệt
14/12/2026, hướng 1+3 của GOOGLE_BLOCK_RESEARCH.md).

Bằng chứng nghiên cứu: Google chặn theo TỔNG khối lượng tích lũy, không
chỉ vì gửi nhanh (ca đo được: nhịp đều vẫn bị chặn sau <240.000 ký tự;
đợt 220 trang của user ~550.000-880.000 ký tự). Google không công bố
ngưỡng, nên các con số ở đây là ĐIỂM KHỞI ĐẦU bảo thủ để kiểm chứng bằng
sổ của chính app, không phải hạn mức bảo đảm:
- mỗi phiên (một đợt dịch) <= ~100.000 ký tự (~25-35 trang),
- nghỉ thật >= 30-60 phút giữa các phiên,
- tổng ngày <= ~250.000 ký tự (giữa khoảng 200.000-300.000 của nghiên cứu).
Chạm ngân sách ở ranh giới trang -> dừng êm (tạm dừng, tiến độ đã lưu),
báo rõ giờ dịch tiếp và TỰ dịch tiếp đúng giờ đó (sửa 16/12/2026 theo
khiếu nại của user: bản 1.6.8.4 ghi "dịch tiếp lúc HH:MM" nhưng qua giờ
vẫn đứng chờ bấm tay); user bấm Tiếp tục sớm là đi tiếp ngay (không bao
giờ khóa cứng), mỗi lần qua điểm dừng được cấp thêm một phiên nữa.

Sổ lượng gọi: mỗi lượt gọi Google Dịch thật ghi 1 dòng (thời điểm, số ký
tự gửi), mỗi lượt Lens thật ghi 1 dòng riêng. Không ghi nội dung sách.
Khi bị chặn, ghi lại lượt gọi + ký tự trong cửa sổ 10 phút / 1 giờ /
24 giờ + nhịp đang dùng + trang đã xong -> sau vài lần chặn sẽ biết biến
nào chạm trần trên chính mạng của user (hướng 3: log tự học ngưỡng).
Mọi lỗi đọc/ghi sổ đều nuốt: sổ không bao giờ làm hỏng đợt dịch.
"""
import datetime
import json
import os
import threading
import time

from . import config

# Điểm khởi đầu bảo thủ (nghiên cứu 14/12/2026) - sửa được trong Nâng cao.
DEFAULT_SESSION_CHARS = 100_000
DEFAULT_DAY_CHARS = 250_000
DEFAULT_REST_MIN = 45  # giữa khoảng nghỉ thật 30-60 phút của nghiên cứu
EST_CHARS_PER_PAGE = 3_200  # trang sách y khoa 2 cột đo được ~2.500-4.000
EST_CHARS_PER_REQUEST = 3_000  # sau đóng lô đầy (hướng 2), ước lượng thận trọng

_LOCK = threading.Lock()
_session = {"start_t": None, "chars": 0, "requests": 0, "lens": 0}
_path_override = None  # chỉ cho kiểm thử


def _ledger_path():
    if _path_override:
        return _path_override
    return os.path.join(config.BASE_DIR, "google_volume.jsonl")


def _block_path():
    base = os.path.dirname(_ledger_path()) if _path_override else config.BASE_DIR
    return os.path.join(base, "google_block_history.json")


def settings_of(settings):
    """(bật, ngân sách phiên, ngân sách ngày, nghỉ phút) từ cài đặt."""
    s = settings or {}

    def _int(key, default, lo, hi):
        try:
            return max(lo, min(hi, int(s.get(key, default))))
        except (TypeError, ValueError):
            return default

    return (
        s.get("volume_budget_enabled", True) is not False,
        _int("volume_budget_session_chars", DEFAULT_SESSION_CHARS, 5_000, 5_000_000),
        _int("volume_budget_day_chars", DEFAULT_DAY_CHARS, 10_000, 20_000_000),
        _int("volume_budget_rest_min", DEFAULT_REST_MIN, 0, 24 * 60),
    )


# --------------------------------------------------------------- sổ lượng gọi
def record_request(chars=0, kind="google", now=None):
    """Ghi 1 lượt gọi thật (google/lens). Trả True nếu ghi được."""
    t = float(now if now is not None else time.time())
    c = max(0, int(chars or 0))
    with _LOCK:
        if kind == "lens":
            _session["lens"] += 1
        else:
            _session["chars"] += c
            _session["requests"] += 1
        try:
            path = _ledger_path()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": t, "k": kind, "c": c}) + "\n")
            if os.path.getsize(path) > 1_000_000:
                _prune_locked(path, t)
            return True
        except Exception:  # noqa: BLE001 - sổ lỗi không hỏng đợt dịch
            return False


def _prune_locked(path, now):
    try:
        rows = [r for r in _read_rows(path) if r["t"] >= now - 25 * 3600]
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _read_rows(path=None):
    rows = []
    try:
        with open(path or _ledger_path(), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    rows.append({"t": float(r["t"]), "k": str(r.get("k") or "google"),
                                 "c": int(r.get("c") or 0)})
                except Exception:  # noqa: BLE001 - dòng hỏng bỏ qua
                    continue
    except Exception:  # noqa: BLE001
        return []
    return rows


def windows(now=None):
    """Lượt gọi + ký tự Google (và lượt Lens) trong cửa sổ trượt."""
    t = float(now if now is not None else time.time())
    out = {}
    rows = _read_rows()
    for label, span in (("10m", 600), ("1h", 3600), ("24h", 24 * 3600)):
        g = [r for r in rows if r["k"] != "lens" and t - span < r["t"] <= t]
        lens = [r for r in rows if r["k"] == "lens" and t - span < r["t"] <= t]
        out[label] = {"requests": len(g), "chars": sum(r["c"] for r in g),
                      "lens": len(lens)}
    return out


def today_totals(now=None):
    """Tổng hôm nay (ngày lịch địa phương): lượt gọi, ký tự, lượt Lens."""
    t = float(now if now is not None else time.time())
    day0 = datetime.datetime.fromtimestamp(t).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp()
    rows = [r for r in _read_rows() if day0 <= r["t"] <= t]
    g = [r for r in rows if r["k"] != "lens"]
    return {"requests": len(g), "chars": sum(r["c"] for r in g),
            "lens": len(rows) - len(g)}


def session_totals():
    with _LOCK:
        return dict(_session)


def reset_session(now=None):
    with _LOCK:
        _session.update({"start_t": float(now if now is not None else time.time()),
                         "chars": 0, "requests": 0, "lens": 0})


# --------------------------------------------------------------- ước lượng
def estimate(pages):
    """Ước lượng trước đợt: (ký tự, lượt gọi) cho `pages` trang."""
    try:
        n = max(0, int(pages))
    except (TypeError, ValueError):
        n = 0
    chars = n * EST_CHARS_PER_PAGE
    req = -(-chars // EST_CHARS_PER_REQUEST) if chars else 0
    return chars, req


# --------------------------------------------------------------- cổng ngân sách
class BudgetGate:
    """Dừng êm ở ranh giới trang khi chạm ngân sách phiên/ngày.

    after_page(done, total) -> None (đi tiếp) hoặc dict quyết định dừng:
    {kind: 'session'|'day', chars, budget, day_chars, day_budget,
     resume_at (epoch nên dịch tiếp), rest_min}.
    User bấm Tiếp tục -> user_continue(): cấp thêm một ngân sách phiên
    nữa (và bỏ qua ngân sách ngày tới hết ngày) - không khóa cứng.
    """

    def __init__(self, settings=None, clock=time.time):
        self.settings = settings or {}
        self._clock = clock
        self._grants = 0  # số lần user đã bấm Tiếp tục qua ngân sách
        self._allowance_until = None  # moc ky tu phien duoc di toi
        # 1.6.8.6 B: vuot tran ngay bang tay chi duoc MOT phien moi lan bam
        # (day_chars toi _day_override_until), khong bo qua tran ca ngay nhu
        # truoc (5 lan Tiep tuc phien cong don vuot 250k ma khong bao ro).
        self._day_override_date = None
        self._day_override_until = 0
        self.last_override = None  # thong tin vuot tran gan nhat de bao user
        self.waiting = False
        self.last_decision = None

    def snapshot(self):
        """Trang thai cong de luu cung dot dang do (mo lai app tinh dung)."""
        return {
            "grants": int(self._grants),
            "allowance_until": self._allowance_until,
            "day_override_date": (self._day_override_date.isoformat()
                                  if self._day_override_date else None),
            "day_override_until": int(self._day_override_until or 0),
            "session": session_totals(),
            "date": datetime.datetime.fromtimestamp(self._clock()).date().isoformat(),
        }

    def restore(self, snap):
        """Khoi phuc tu snapshot cung ngay; khac ngay -> phien moi, tran ngay
        tinh tu so ledger hom nay (khong mang quyen vuot cua ngay cu sang)."""
        if not isinstance(snap, dict):
            return False
        today = datetime.datetime.fromtimestamp(self._clock()).date()
        if str(snap.get("date") or "") != today.isoformat():
            return False
        try:
            self._grants = max(0, int(snap.get("grants") or 0))
            _au = snap.get("allowance_until")
            self._allowance_until = int(_au) if _au else None
            self._day_override_until = max(0, int(snap.get("day_override_until") or 0))
            _d = snap.get("day_override_date")
            self._day_override_date = (datetime.date.fromisoformat(_d)
                                       if _d else None)
            if self._day_override_date != today:
                self._day_override_date = None
                self._day_override_until = 0
            sess = snap.get("session") or {}
            with _LOCK:
                # Chi nang so phien len muc da luu (ledger ngay van la su that
                # cho tran ngay); khong ha xuong duoi so da ghi trong phien nay.
                _session["chars"] = max(int(_session.get("chars") or 0),
                                        int(sess.get("chars") or 0))
                _session["requests"] = max(int(_session.get("requests") or 0),
                                           int(sess.get("requests") or 0))
                _session["lens"] = max(int(_session.get("lens") or 0),
                                       int(sess.get("lens") or 0))
            return True
        except Exception:  # noqa: BLE001
            return False

    def check_volume(self, done=0, total=0, session_chars=None, day_chars=None):
        """NB-4 (dem 14/12): kiem ngan sach GIUA file (Office lon khong co
        ranh gioi trang - truoc day chi kiem sau ca file, file Excel
        500k ky tu gui thang khong dung). Cung quyet dinh nhu after_page
        nhung khong doi ranh gioi trang; dang cho (waiting) thi khong
        quyet dinh lai."""
        if self.waiting:
            return None
        return self._decide(done, total, session_chars, day_chars)

    def after_page(self, done, total, session_chars=None, day_chars=None):
        try:
            done, total = int(done), int(total)
        except (TypeError, ValueError):
            return None
        if done <= 0 or (total > 0 and done >= total):
            return None  # xong đợt thì không dừng
        if self.waiting:
            return None  # dang cho ngan sach: khong quyet dinh lai/ghi de hen
        return self._decide(done, total, session_chars, day_chars)

    def _decide(self, done, total, session_chars=None, day_chars=None):
        enabled, sess_budget, day_budget, rest_min = settings_of(self.settings)
        if not enabled:
            return None
        try:
            done, total = int(done), int(total)
        except (TypeError, ValueError):
            done, total = 0, 0
        if session_chars is None:
            session_chars = session_totals()["chars"]
        if day_chars is None:
            day_chars = today_totals(self._clock())["chars"]
        allowance = self._allowance_until or sess_budget * (1 + self._grants)
        today = datetime.datetime.fromtimestamp(self._clock()).date()
        kind = None
        # Ngay truoc phien: ca hai cung vuot ma xet phien truoc thi cap
        # phien se bo qua tran ngay ca ngay (kiem toan dem 16/12).
        if day_chars >= day_budget and not (
                self._day_override_date == today
                and day_chars < int(self._day_override_until or 0)):
            kind = "day"
        elif session_chars >= allowance:
            kind = "session"
        if kind is None:
            return None
        now = self._clock()
        if kind == "day":
            # 07:00 dau tien SAU hien tai: cham luc 02:00 thi sang nay,
            # khong phai sang ngay kia (+24 gio thua, kiem toan dem 16/12).
            nxt = datetime.datetime.fromtimestamp(now).replace(
                hour=7, minute=0, second=0, microsecond=0)
            if nxt.timestamp() <= now:
                nxt += datetime.timedelta(days=1)
            resume_at = nxt.timestamp()
        else:
            resume_at = now + rest_min * 60
        self.waiting = True
        self.last_decision = {
            "kind": kind, "done": done, "total": total,
            "session_chars": int(session_chars), "session_budget": sess_budget,
            "day_chars": int(day_chars), "day_budget": day_budget,
            "rest_min": rest_min, "resume_at": resume_at,
        }
        return self.last_decision

    def user_continue(self):
        """User bấm Tiếp tục qua điểm dừng ngân sách: cấp thêm một phiên.

        1.6.8.6 B: neu da cham/vuot tran NGAY (quyet dinh ngay, hoac phien
        cham nhung so ngay thuc te luc bam da vuot tran) thi lan bam nay la
        vuot tran RO RANG va CO GIOI HAN: chi them dung mot ngan sach phien
        ke tu so ngay hien tai, het muc do cong dung lai o tran ngay va bao
        lai. Truoc day mot lan bam bo qua tran toi het ngay -> cac lan
        Tiep tuc sau cong don vuot tran am tham. last_override ghi so ngay
        da dung/tran/muc vuot de GUI bao dung su that."""
        if not self.waiting:
            return False
        dec = self.last_decision or {}
        _enabled, sess_budget, day_budget, _rest = settings_of(self.settings)
        try:
            day_now = today_totals(self._clock())["chars"]
        except Exception:  # noqa: BLE001
            day_now = int(dec.get("day_chars") or 0)
        # So trong quyet dinh la moc luc dung; ledger co the da tang them
        # (doan cuoi trang) -> lay so lon hon de muc vuot khong bi an mat.
        day_now = max(day_now, int(dec.get("day_chars") or 0))
        self.waiting = False
        self._grants += 1
        # Mot phien ke tu moc luc dung (phien cong don cua ca dot co the
        # da 260k khi cham tran ngay - cap theo grants cu se dung lai ngay).
        self._allowance_until = int(dec.get("session_chars") or 0) + sess_budget
        self.last_override = None
        if dec.get("kind") == "day" or day_now >= day_budget:
            today = datetime.datetime.fromtimestamp(self._clock()).date()
            self._day_override_date = today
            self._day_override_until = day_now + sess_budget
            self.last_override = {
                "day_chars": int(day_now), "day_budget": int(day_budget),
                "until_chars": int(self._day_override_until),
                "session_budget": int(sess_budget),
            }
        return True

    def auto_continue(self):
        """Hết giờ nghỉ ngân sách: TỰ cấp thêm một phiên.

        Sửa 16/12/2026: trước đây resume_at chỉ để hiển thị, không có hẹn
        giờ nào dậy nên app đứng chờ bấm tay qua cả giờ đã báo. Chỉ cấp
        khi cổng còn đang chờ (waiting) nên hẹn cũ không cấp phiên hai lần.
        1.6.8.6 B: tu day KHONG phai vuot tran bang tay -> khong dat
        day-override (truoc day hen ngay tu day sang hom sau dat override
        cho ca ngay moi). Neu luc tu day van con vuot tran ngay thi lan
        kiem ke tiep dung lai dung tran ngay.
        """
        if not self.waiting:
            return False
        _enabled, sess_budget, _day_budget, _rest = settings_of(self.settings)
        self._allowance_until = int(
            (self.last_decision or {}).get("session_chars") or 0) + sess_budget
        self.waiting = False
        self._grants += 1
        self.last_override = None
        return True


class BudgetResumeScheduler:
    """Hẹn tự dịch tiếp khi chạm ngân sách (logic thuần, kiểm được).

    arm(resume_at) -> token; cancel() vô hiệu mọi hẹn cũ (bấm Tiếp tục
    sớm / Tạm dừng tay / Dừng hẳn); poll(now, waiting, paused, stopped)
    trả True đúng một lần khi tới giờ và đợt vẫn đang chờ ngân sách.
    Đồng hồ là time.time() (giờ tường) để máy ngủ/thức dậy vẫn đúng giờ
    đã báo cho user, không trôi theo thời gian ngủ của tiến trình.
    """

    def __init__(self):
        self._token = 0
        self.resume_at = None
        self.kind = None

    def arm(self, resume_at, kind=None):
        self._token += 1
        self.resume_at = float(resume_at)
        self.kind = kind
        return self._token

    def cancel(self):
        self._token += 1
        self.resume_at = None
        self.kind = None
        return self._token

    @property
    def armed(self):
        return self.resume_at is not None

    def poll(self, now, waiting, paused, stopped):
        """True = tới giờ tự dịch tiếp (và tự huỷ hẹn để không bắn hai lần)."""
        if self.resume_at is None:
            return False
        if stopped or not waiting:
            # Đợt đã dừng / đã bấm Tiếp tục sớm / không còn chờ: hẹn hết nghĩa.
            self.cancel()
            return False
        if float(now) < self.resume_at:
            return False  # chua toi gio: khong huy hen du paused tam thoi False
        if not paused:
            return False  # toi gio nhung chua tam dung xong: giu hen, xet lai
        self.cancel()
        return True

    def seconds_left(self, now):
        if self.resume_at is None:
            return None
        return max(0.0, self.resume_at - float(now))


def fmt_chars(n):
    """100000 -> '100.000' (đọc dễ trong thông báo tiếng Việt)."""
    return f"{int(n):,}".replace(",", ".")


def clock_str(epoch):
    return datetime.datetime.fromtimestamp(float(epoch)).strftime("%H:%M")


# --------------------------------------------------------------- log tự học ngưỡng
def record_block(pace_mode="normal", pages_done=None, pages_total=None, now=None):
    """Ghi 1 sự kiện Google chặn kèm cửa sổ lượng gọi. Trả (entry, dòng log)."""
    t = float(now if now is not None else time.time())
    w = windows(t)
    sess = session_totals()
    entry = {
        "at": datetime.datetime.fromtimestamp(t).isoformat(timespec="seconds"),
        "pace": pace_mode,
        "pages_done": pages_done, "pages_total": pages_total,
        "session_chars": sess["chars"], "session_requests": sess["requests"],
        "windows": w,
    }
    try:
        path = _block_path()
        hist = []
        try:
            with open(path, encoding="utf-8") as fh:
                hist = json.load(fh)
            if not isinstance(hist, list):
                hist = []
        except Exception:  # noqa: BLE001
            hist = []
        hist.append(entry)
        hist = hist[-50:]
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(hist, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass
    line = (
        f"Google chặn lúc {entry['at'][11:16]}: 10 phút qua "
        f"{w['10m']['requests']} lượt/{fmt_chars(w['10m']['chars'])} ký tự, "
        f"1 giờ {w['1h']['requests']} lượt/{fmt_chars(w['1h']['chars'])} ký tự, "
        f"24 giờ {w['24h']['requests']} lượt/{fmt_chars(w['24h']['chars'])} ký tự, "
        f"Lens 1 giờ {w['1h']['lens']} lượt, nhịp {pace_mode}"
        + (f", trang {pages_done}/{pages_total}" if pages_done is not None else "")
        + " (số liệu để tự học ngưỡng chặn của mạng này)."
    )
    return entry, line


def block_history():
    """Toan bo lich su chan (chi so lieu) de hoc nguong 1.6.9.3."""
    try:
        with open(_block_path(), encoding="utf-8") as fh:
            hist = json.load(fh)
        return hist if isinstance(hist, list) else []
    except Exception:  # noqa: BLE001
        return []


def budget_suggestion(settings=None):
    """1.6.9.3: goi y ngan sach than trong tu lich su chan, hoac None.
    Khong tu ap dung, khong bao gio goi y nang tran."""
    try:
        from .core1693 import suggest_budget

        _en, sess, day, _rest = settings_of(settings)
        return suggest_budget(block_history(), sess, day)
    except Exception:  # noqa: BLE001 - goi y loi khong hong app
        return None


def last_block():
    try:
        with open(_block_path(), encoding="utf-8") as fh:
            hist = json.load(fh)
        return hist[-1] if isinstance(hist, list) and hist else None
    except Exception:  # noqa: BLE001
        return None
