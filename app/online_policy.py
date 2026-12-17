"""N3 (yeu cau user 2026-11-24 22:00, chinh lai theo N4 22:03): khi dich vu
ONLINE (Google; LibreTranslate neu user tu nhap URL) tam khong dung duoc GIUA
CHUNG mot viec dich, KHONG duoc am tham chuyen sang dich offline.

Chinh sach ``offline_fallback_policy`` (Cai dat):
  - "ask"     (mac dinh): hoi user 1 lan moi dot mat online - "Dịch offline
              ngay" hay "Chờ Google (chất lượng tốt nhất)"; trong luc chua
              chon thi CHO (giong "wait").
  - "wait"    : luon cho Google - viec dich dung o ranh gioi doan (doan dang
              dich chua ghi, cac doan da dich giu nguyen), tu thu lai theo
              lich, tu dich tiep khi Google dung lai.
  - "offline" : dich offline ngay, moi doan offline duoc DANH DAU va TU NANG
              CAP len ban online khi Google dung lai (cung phien hoac lan mo
              app sau) - file PDF xuat lai nguyen tu (file tam + replace).

API cho GUI (goi tren Translator - xem Translator.choose_offline_now ...):
  choose_offline_now(remember=False)    -> dung offline cho phan con lai
  choose_wait_online(remember=False)    -> tiep tuc cho Google
  pending_offline_upgrades()            -> list viec con doan offline
  upgrade_offline_blocks(on_done=None)  -> nang cap (luong nen), tra "started"
Callback (gan tren Translator, tuy chon):
  on_online_unavailable(reason, retry_at)  - 1 lan moi dot mat online (de hien
                                             thong bao co 2 nut + o "Nhớ lựa chọn này")
  on_online_status(info: dict)             - moi lan doi trang thai cho
  on_offline_upgraded(n, notice)           - sau khi nang cap N doan
  should_stop()                            - True -> dung cho (user bam Dung)
"""

import hashlib
import json
import os
import re
import threading
import time

from . import config
from .error_codes import AllProvidersBlocked

POLICIES = ("ask", "wait", "offline")
DEFAULT_POLICY = "ask"
SETTING_KEY = "offline_fallback_policy"
PENDING_FILE = "offline_upgrades.json"

# Lich tu thu lai khi CHO online (giay). Bi chan (429/CAPTCHA) -> doi het
# cooldown (>= 600 s nhu VI NetworkBlock); mat mang -> 60 s (VI LONGEST_PAUSE).
MIN_PROBE_GAP = 15.0
NETWORK_PROBE_GAP = 60.0
MAX_PROBE_GAP = 7200.0
# 1.6.8.4 A1 (user 13/12/2026: Google chan ma thong bao ghi "(verification)",
# thu lai moi 60 s): Google CHAN THEO LUOT (429 / het gio cho tick / da de xac
# minh sau ma khong con o nao) -> cho gian dan, moi lan chi do bang 1 doan
# ngan. Thu lai moi phut khi dang bi chan chi lam Google lau mo lai hon.
# 14/12/2026 (GOOGLE_BLOCK_RESEARCH, user duyet gop muc 4): bang chung ca
# do duoc o endpoint /m - cho im lang ~30 phut thi mo lai on dinh; Google
# viet chan het han sau khi cac request DUNG LAI. Moc do dau tien 10 phut
# cua A1 co the van som -> doi lich thanh 30 -> 60 -> 120 -> 120 phut.
BLOCKED_BACKOFF_S = (1800.0, 3600.0, 7200.0, 7200.0)
# 1.6.8.6 B: o xac minh hien ma khong ai tich (het gio cho tick, vd qua
# dem) KHONG phai chan khoi luong moi: khong tang _blocked_streak, khong
# leo lich 30->60->120 phut. Chi cho het khoa cua so xac minh (600 s)
# roi thu lai 1 doan de o hien lai; user tich trong luc cho thi
# _window_verified van nhan ra va dich tiep ngay.
VERIFY_TIMEOUT_GAP_S = 600.0
TICK = 1.0
# 1.6.8 muc 0: trong luc cho vi cua so Google het gio xac minh (chan 600 s), cu
# WINDOW_CHECK_EVERY giay hoi cua so (chi doc trang thai). User da tich -> trang
# khong con la trang xac minh -> bo chan, thu Google NGAY (truoc day: doi het 600 s).
WINDOW_CHECK_EVERY = 5.0


class OnlineWaitStopped(AllProvidersBlocked):
    """User bam Dung trong luc dang cho Google - viec dich dung o ranh gioi
    doan (doan nay CHUA dich, khong ghi gi), cac doan da dich giu nguyen.
    La AllProvidersBlocked (E-NET-03) nen GUI xu ly nhu tam dung + nut
    "Tiếp tục dịch" san co."""


class OnlineWaitInterrupted(RuntimeError):
    """realfix B2 (N3): mot lan CHO dang chay (cua so Google cho xac minh toi
    600 s, lich cho mat mang OutageBackoff) bi cat ngang vi user vua bam
    "Dịch offline ngay" (reason="offline") hoac "Tạm dừng" (reason="pause").
    Doan dang cho CHUA co ban dich nao bi ghi/ha cap: "offline" -> chuoi dich
    chuyen ngay sang offline (doan duoc danh dau de nang cap sau); "pause" ->
    duong goi giu nguyen cho cho toi khi "Tiếp tục dịch" roi gui lai DUNG doan.
    Khong phai loi mang/chan: khong ghi cooldown dia, khong lap lai."""

    def __init__(self, reason, msg=None):
        self.reason = reason
        super().__init__(msg or f"Đã dừng chờ Google theo lựa chọn của bạn ({reason})")


def normalise_policy(value):
    v = str(value or "").strip().lower()
    return v if v in POLICIES else DEFAULT_POLICY


def _fmt_clock(ts):
    """Gio dia phuong (warn_i18n.local_clock) - ts la epoch."""
    from .warn_i18n import local_clock

    return local_clock(ts)


class OnlinePolicy:
    """Trang thai chinh sach online/offline cua 1 Translator."""

    def __init__(self, translator):
        self.tr = translator
        self.session_choice = None  # None | "wait" | "offline" (chua nho)
        self._choice_event = threading.Event()
        self.waiting = False
        self.wait_reason = None
        self.retry_at = None
        self.prompted = False  # da goi on_online_unavailable cho dot nay
        self.waits = 0  # so dot da phai cho (bao cao/test)
        self.sleep = time.sleep
        self.now = time.time
        # realfix B2: cat ngang MOI lan cho dang chay (xac minh 600 s, mat
        # mang, cho N3) ngay khi user chon - bang Condition/Event, khong poll.
        self._cond = threading.Condition()
        self.paused = False  # "Tạm dừng": moi lan cho dung tai cho
        self._resumed = threading.Event()
        self._resumed.set()
        self._stop_req = False  # "Dừng": moi lan cho ket thuc (OnlineWaitStopped)
        self.interrupts = []  # (reason, epoch) - bao cao/test
        # G3a BLOCKER-2 (N3): dang dich OFFLINE (user chon / da nho) van thu
        # Google 1 lan moi next_probe_gap() - co lai thi phat "resumed" de GUI
        # hen nang cap doan offline SAU khi dot ket thuc.
        self._offline_probe_at = None  # epoch (self.now) lan thu ke tiep
        self._probing_offline = False  # dang thu: moi lan cho bi cat ngang ngay
        self.offline_probes = 0  # so lan thu (bao cao/test)
        # 1.6.8.4 A1: so lan cho LIEN TIEP vi Google chan theo luot (lich
        # BLOCKED_BACKOFF_S); Google dung lai -> ve 0 (reset_outage).
        self._blocked_streak = 0
        self.blocked_waits = 0  # tong so lan cho vi bi chan (bao cao/test)

    # ------------------------------------------------------------ cat ngang lan cho
    def _external_stop(self):
        stop = getattr(self.tr, "should_stop", None)
        if stop is None:
            return False
        try:
            return bool(stop())
        except Exception:
            return False

    def abort_reason(self):
        """Ly do phai CAT NGANG lan cho dang chay (None = cho tiep):
        "stop" (Dung) > "pause" (Tam dung) > "offline" (user vua bam "Dịch
        offline ngay"; khong ap dung khi dang nang cap doan offline - luc do
        khong bao gio dich offline moi)."""
        if self._stop_req or self._external_stop():
            return "stop"
        if self.paused:
            return "pause"
        # Chi lua chon "Dịch offline ngay" cua user TRONG phien nay (session_choice)
        # cat ngang lan cho; chinh sach da nho "offline" giu hanh vi cu (cho mat
        # mang het kien nhan VI roi moi offline) - GUI tu goi choose_offline_now.
        # FIXF-P (G3e-M4): user chon (3) "Chỉ dịch offline" = KHONG MANG - cat
        # ngang MOI lan cho Google (ca khi dang nang cap doan offline: sau khi
        # da chon (3) khong 1 doan nao duoc toi Google, ke ca khi user tich
        # CAPTCHA trong cua so dang mo).
        if self.offline_mode():
            return "offline"
        if (
            (self.session_choice == "offline" or self._probing_offline)
            and not getattr(self.tr, "_upgrading_offline", False)
            and not self.online_only()  # G3a: chi online -> khong cat ngang lan cho
        ):
            return "offline"
        return None

    def verification_abort_reason(self):
        """FIXC5 §18-L5a: ly do cat ngang RIENG lan cho XAC MINH cua so Google
        (Translator._on_browser_verifying + xu ly VerificationDeferredError).
        Nhu abort_reason(), CONG chinh sach offline DA NHO (effective() ==
        "offline"): user da nho "Dịch offline ngay" thi khong co ly do gi
        ngoi cho tick 600 s trong 1 lan doc trinh duyet - cat ngay, doan dich
        offline, Google dich lai sau qua duong nang cap. Chi ap cho cho xac
        minh: abort_reason() giu nguyen cho cac lan cho khac (mat mang het
        kien nhan VI roi moi offline). "Hỏi"/"Chờ" -> None (van cho);
        "Chỉ online" -> None (cho theo thiet ke, §17-L4); dang nang cap doan
        offline -> None (pha 2: cho user tick de nang cap, khong cat)."""
        reason = self.abort_reason()
        if reason:
            return reason
        if getattr(self.tr, "_upgrading_offline", False):
            return None
        if getattr(self.tr, "_upgrade_attempt", False):
            # FIXC5B §20: lan thu nang cap (do thu / dot nang cap GUI) - file da giao roi, cho user tick o day
            # khong chan gi; cat ngay thi Google KHONG BAO GIO nang cap duoc khi Google con doi CAPTCHA.
            return None
        if self.online_only():
            return None
        if self.effective() == "offline":
            return "offline"
        return None

    def interrupted(self, reason):
        if reason == "stop":
            return OnlineWaitStopped(
                "Đã dừng trong lúc chờ Google - các đoạn đã dịch được giữ nguyên",
                blocked=["google"],
            )
        return OnlineWaitInterrupted(reason)

    def _notify(self, reason=None):
        with self._cond:
            self._cond.notify_all()
        self._choice_event.set()
        if reason:
            self.interrupts.append((reason, time.time()))
            hook = getattr(self.tr, "_interrupt_online_waits", None)
            if hook is not None:
                try:
                    hook(reason)  # Translator: huy cua so Google dang cho xac minh
                except Exception:
                    pass

    def wait_change(self, timeout):
        """Cho toi da ``timeout`` giay HOAC toi khi user doi lua chon (choose_*,
        pause/resume/stop danh thuc ngay qua Condition). Nhip <= TICK chi de
        nhin thay ``should_stop`` (ham GUI, khong danh thuc duoc)."""
        end = time.monotonic() + max(0.0, float(timeout))
        while True:
            if self.abort_reason():
                return
            left = end - time.monotonic()
            if left <= 0:
                return
            with self._cond:
                if self.abort_reason():
                    return
                self._cond.wait(min(left, TICK))

    def hold_while_paused(self):
        """Dang "Tạm dừng": giu luong dich TAI CHO (khong request nao di ra,
        khong doan nao bi ha cap) toi khi "Tiếp tục dịch"; "Dừng" trong luc do
        -> OnlineWaitStopped."""
        _told = False
        while self.paused:
            if self._stop_req or self._external_stop():
                break
            if not _told:
                # FIX-GREAL K1: luong dich da dung han tai day (0 request) -> bao GUI 1 lan ('Đã tạm dừng')
                _told = True
                _hook = getattr(self.tr, "on_paused_idle", None)
                if callable(_hook):
                    try:
                        _hook()
                    except Exception:  # noqa: BLE001
                        pass
            self._resumed.wait(TICK)
        if self._stop_req or self._external_stop():
            raise self.interrupted("stop")

    def pause(self):
        """GUI nut "Tạm dừng": moi lan cho Google dang chay ket thuc <= 1 s,
        luong dich dung tai cho (giu nguyen trang thai)."""
        self.paused = True
        self._resumed.clear()
        self._notify("pause")
        return True

    def resume(self):
        """GUI nut "Tiếp tục dịch": cho lai DUNG doan dang do."""
        self.paused = False
        self._stop_req = False
        self._resumed.set()
        self._notify()
        return True

    def stop(self):
        """GUI nut "Dừng": moi lan cho ket thuc ngay (OnlineWaitStopped -
        doan dang cho CHUA dich, cac doan da dich giu nguyen)."""
        self._stop_req = True
        self._resumed.set()
        self._notify("stop")
        return True

    def reset_job(self):
        """Dot dich moi / tiep tuc dich: xoa lenh Dung/Tam dung cu."""
        self._stop_req = False
        self.paused = False
        self._resumed.set()

    # ------------------------------------------------------------ chinh sach
    def configured(self):
        return normalise_policy((self.tr.settings or {}).get(SETTING_KEY))

    def online_only(self):
        """G3a: che do "Chỉ dịch online" (Cai dat) - luon CHO Google, thang ca
        lua chon da nho "offline" va lua chon "Dịch offline ngay" trong phien."""
        return config.offline_disabled(self.tr.settings or {})

    def offline_mode(self):
        """FIXE: che do (3) "Chỉ dịch offline" dang co hieu luc (user co the vua
        doi sang (3) GIUA luc dang cho Google)."""
        s = self.tr.settings or {}
        return bool(s.get("offline_only")) and not config.offline_disabled(s)

    def mode_changed(self):
        """FIXE: GUI vua doi che do dich -> danh thuc lan cho dang chay de no
        doc lai che do NGAY (<= 1 nhip): sang (3) thi thoi cho Google ngay,
        KHONG thu Google them lan nao khi dang o che do (3).

        FIXF-P (G3e-M4): truoc day goi _notify() KHONG ly do -> hook huy cua so
        Google dang cho CAPTCHA khong chay, dot dung toi het han cho (600 s) du
        user da chon (3). Sang (3): ly do "offline" nhu nut "Dịch offline ngay"
        -> gui lenh huy toi cua so dang cho (<= 0,5 s)."""
        # FIXG-P (G3f-M4-D): ly do rieng mode3 - Translator biet lan huy cua
        # so CAPTCHA la do DOI CHE DO (khong danh dau Google chan / de sau), nen
        # user doi lai (1)/(2) ngay thi xac minh duoc mo lai ngay.
        self._notify("mode3" if self.offline_mode() else None)

    def effective(self):
        if self.online_only():
            return "wait"
        # FIXE: che do (3) = khong mang - lan cho Google dang do (bat dau o (1)/(2))
        # phai ket thuc ngay, khong thu (probe) Google nua.
        if self.offline_mode():
            return "offline"
        if self.session_choice in ("wait", "offline"):
            return self.session_choice
        return self.configured()

    def _remember(self, value):
        self.tr.settings[SETTING_KEY] = value
        try:
            data = config.load_settings()
            data[SETTING_KEY] = value
            config.save_settings(data)
        except Exception:
            pass

    def choose_offline_now(self, remember=False):
        """N3 "Dịch offline ngay": ap dung NGAY (<= ~1 s) - ke ca khi dang cho
        cua so Google xac minh (toi 600 s) hay dang cho mat mang: lan cho do
        bi cat ngang, doan dang cho dich offline (danh dau nang cap sau)."""
        if self.online_only():
            return "wait"  # G3a: "Chỉ dịch online" -> khong bao gio dich offline
        self.session_choice = "offline"
        self._schedule_offline_probe()
        if remember:
            self._remember("offline")
        self._notify("offline")
        return "offline"

    def choose_wait_online(self, remember=False):
        self.session_choice = "wait"
        if remember:
            self._remember("wait")
        self._notify()
        return "wait"

    def reset_outage(self):
        """Online dung lai -> dot mat online sau hoi lai (neu "ask")."""
        self.prompted = False
        self._blocked_streak = 0
        if self.session_choice == "wait" and self.configured() == "ask":
            self.session_choice = None

    # ------------------------------------------------------------ ly do + lich
    def _blocked_online(self):
        """{provider: giay con chan} cho cac dich vu online trong chuoi."""
        tr = self.tr
        out = {}
        for p in [p for p in tr._provider_chain() if p != "argos"]:
            rem = 0.0
            try:
                rem = max(rem, float(tr.cooldown.remaining(p)) if tr.cooldown.is_blocked(p) else 0.0)
            except Exception:
                pass
            try:
                if p == "google" and tr.browser_block.is_blocked("google"):
                    rem = max(rem, float(tr.browser_block.remaining("google")))
            except Exception:
                pass
            if rem > 0:
                out[p] = rem
        return out

    def _window_verified(self):
        """1.6.8 muc 0: chan Google la do CUA SO het gio cho xac minh (browser_block)
        VA cua so dang mo bao trang KHONG con la trang xac minh/dong y (user da tich)
        -> bo chan Google (nhu nut 'Da xac minh, dich tiep') va tra True. Moi truong
        hop khac (khong hoi duoc, van la CAPTCHA, chan do 429 qua duong requests) ->
        False, giu lich cu. Khong gui request nao toi Google."""
        tr = self.tr
        try:
            if not tr.browser_block.is_blocked("google"):
                return False
            fn = getattr(tr, "google_window_state", None)
            kind = fn() if fn is not None else None
        except Exception:  # noqa: BLE001
            return False
        if kind not in ("result", "loading"):
            return False
        try:
            tr.mark_google_verified()
        except Exception:  # noqa: BLE001
            return False
        try:
            from .error_codes import log_event

            log_event("INFO", "E-VERIFY-02", "Cửa sổ Google đã qua bước xác minh - dịch tiếp ngay", {"kind": kind})
        except Exception:  # noqa: BLE001
            pass
        return True

    def _net_step(self):
        """1.6.8.3: lan thu Google vua roi loi KHONG CO MANG that (translator._net_fail_exc) -> engine_plan.NET.fail
        -> ('retry', giay) | ('backup', 0). Loi khac -> mang khong duoc xac nhan mat (dem lai) -> None."""
        try:
            from . import engine_plan

            if getattr(self.tr, "_net_fail_exc", False):
                return engine_plan.NET.fail(self.tr.settings or {})
            engine_plan.NET.other_fail()
        except Exception:  # noqa: BLE001
            return None
        return None

    def classify(self, errors):
        """1.6.8.4 A1: ba trang thai rieng, dung su that:
        - "verification": DANG co o xac minh that (cua so Google bao trang
          xac minh) - chi khi do moi noi "can ban tich".
        - "blocked": Google chan theo luot (429/cooldown/het gio cho tick)
          HOAC user da de xac minh sau ma khong con o nao de tich. Co
          "de sau" KHONG con tu quyet dinh nhan "verification" nhu truoc
          (loi 13/12: thong bao ghi "(verification)" + thu lai moi 60 s).
        - "network": con lai (mat mang that xu ly o _net_step)."""
        joined = " | ".join(str(e) for e in (errors or ())).lower()
        # 1.6.8.6 B: het gio cho tick (co bao cua translator, hoac cau loi
        # noi dung do) va KHONG co chan that qua duong requests (cooldown
        # dia) -> "verification_timeout", khong phai "blocked". Co 429/
        # cooldown that kem theo thi van la blocked (lich gian dan nhu cu).
        _timed_out = bool(getattr(self.tr, "verification_timed_out", False)) or (
            "hết thời gian chờ xác minh" in joined
            or "chờ xác minh đã hết giờ" in joined
            or "verification wait timed out" in joined)
        if _timed_out and "429" not in joined:
            try:
                _cd = self.tr.cooldown
                _real_block = bool(_cd.is_blocked("google"))
            except Exception:  # noqa: BLE001
                _real_block = False
            if not _real_block:
                return "verification_timeout"
        if self._blocked_online() or "429" in joined or "bị chặn" in joined or "giới hạn" in joined:
            return "blocked"
        if getattr(self.tr, "verification_deferred", False) or "đã để xác minh sau" in joined:
            return "blocked"
        if getattr(self.tr, "browser_verification_active", False) and (
            "xác minh" in joined or "xac minh" in joined
        ):
            return "verification"
        if "xác minh" in joined or "xac minh" in joined:
            # Het gio cho tick / cua so xac minh da dong: khong con o nao ->
            # day la bi chan theo luot, khong phai "can ban tich".
            return "blocked"
        return "network"

    def upgrade_wait(self):
        """G3a: so giay con phai doi truoc khi DUOC thu Google (cooldown 429 /
        phien trinh duyet cho xac minh). 0 = thu ngay duoc. Dung cho lan thu
        nhe truoc khi nang cap doan offline (khoi dong app / het dot)."""
        try:
            blocked = self._blocked_online()
        except Exception:
            blocked = {}
        if not blocked:
            return 0.0
        return max(0.0, min(MAX_PROBE_GAP, min(blocked.values()) + 1.0))

    def _schedule_offline_probe(self):
        try:
            self._offline_probe_at = self.now() + self.next_probe_gap()
        except Exception:
            self._offline_probe_at = self.now() + NETWORK_PROBE_GAP

    def _offline_verdict(self, probe):
        """G3a BLOCKER-2 (b): dang dich offline -> doan nay dich offline, NHUNG
        moi next_probe_gap() thu Google 1 lan (ton trong cooldown: lich >= het
        chan + 1 s). Google dich duoc -> doan nay lay ban online, phat
        "resumed" (GUI hen nang cap cac doan offline da xuat SAU khi dot ket
        thuc). Lua chon offline cua user giu nguyen: Google lai loi thi doan
        sau dich offline ngay, khong cho, khong doi luong dot dang chay."""
        from .error_codes import log_event

        if probe is None or getattr(self.tr, "_upgrading_offline", False):
            return "offline", None
        if (self.tr.settings or {}).get("offline_only"):
            return "offline", None
        if self._offline_probe_at is None:
            self._schedule_offline_probe()
            return "offline", None
        if self.now() < self._offline_probe_at:
            return "offline", None
        self.offline_probes += 1
        self._probing_offline = True
        out = None
        try:
            out = probe()
        except OnlineWaitStopped:
            raise
        except Exception:  # noqa: BLE001 - Google van chua dung duoc
            out = None
        finally:
            self._probing_offline = False
            self._schedule_offline_probe()
        if out:
            self._emit_status("resumed")
            self.reset_outage()
            log_event("INFO", "E-NET-03", "Google dùng được lại khi đang dịch offline - hẹn nâng cấp", {})
            return "online", out
        return "offline", None

    def _blocked_gap(self):
        """Khoang cho lan nay khi Google chan theo luot: lich gian dan
        30 -> 60 -> 120 -> 120 phut, khong ngan hon cooldown con lai + 1 s."""
        idx = min(max(self._blocked_streak, 1) - 1, len(BLOCKED_BACKOFF_S) - 1)
        gap = BLOCKED_BACKOFF_S[idx]
        blocked = self._blocked_online()
        if blocked:
            gap = max(gap, min(blocked.values()) + 1.0)
        return max(MIN_PROBE_GAP, min(MAX_PROBE_GAP, gap))

    def next_probe_gap(self, reason=None):
        if reason == "verification_timeout":
            # Chi cho het khoa cua so (<=600 s), khong leo lich chan.
            try:
                rem = float(self.tr.browser_block.remaining("google")) \
                    if self.tr.browser_block.is_blocked("google") else 0.0
            except Exception:  # noqa: BLE001
                rem = 0.0
            return max(MIN_PROBE_GAP, min(VERIFY_TIMEOUT_GAP_S + 1.0, rem + 1.0)) \
                if rem > 0 else VERIFY_TIMEOUT_GAP_S
        if reason == "blocked" or (reason is None and self._blocked_streak > 0):
            return self._blocked_gap()
        blocked = self._blocked_online()
        if blocked:
            gap = min(blocked.values()) + 1.0
        else:
            gap = NETWORK_PROBE_GAP
        return max(MIN_PROBE_GAP, min(MAX_PROBE_GAP, gap))

    def notice(self, reason, retry_at):
        from .warn_i18n import wmsg

        key = {"blocked": "online_wait_blocked", "verification": "online_wait_verify",
               "verification_timeout": "online_wait_verify_timeout"}.get(
            reason, "online_wait_network"
        )
        return wmsg(key, t=_fmt_clock(retry_at))

    def _emit_status(self, state, reason=None, retry_at=None):
        tr = self.tr
        info = {"state": state, "reason": reason, "retry_at": retry_at, "policy": self.effective()}
        if state == "waiting":
            text = self.notice(reason, retry_at)
            info["text"] = text
            tr.provider_notices["google"] = text
        cb = getattr(tr, "on_online_status", None)
        if cb:
            try:
                cb(info)
            except Exception:
                pass

    # ------------------------------------------------------------ cong chinh
    def gate(self, text, src, dst, errors, probe):
        """Goi tu Translator.translate_raw NGAY TRUOC khi dung dich offline
        vi moi dich vu online khong dung duoc. Tra ve:
          ("online", ban_dich)  - da cho va Google dich duoc doan nay
          ("offline", None)     - duoc phep dung offline (user chon/nho)
        Hoac raise OnlineWaitStopped khi user bam Dung trong luc cho."""
        from .error_codes import log_event

        if getattr(self.tr, "_upgrading_offline", False):
            # Dang nang cap doan offline: khong cho, khong dich offline moi.
            raise AllProvidersBlocked(
                "Nâng cấp bản offline: Google chưa dùng được - giữ bản cũ, thử lại sau",
                blocked=["google"],
            )
        if self.effective() == "offline":
            return self._offline_verdict(probe)
        # 1.6.8.3 (user 11:20/11:21): mat mang THAT -> lich 5-10-20-40-60 s; du phong offline chi khi user bat
        # offline_fallback_on_no_network VA mat mang lien tuc >= engine_plan.NO_NET_FALLBACK_AFTER_S. CAPTCHA / 429 /
        # bi chan -> lich cu (cho, khong offline).
        nv = self._net_step()
        if nv is not None and nv[0] == "backup":
            return "backup", None
        reason = self.classify(errors)
        if nv is not None:
            reason = "network"  # mat mang that da xac nhan o _net_step
        if reason == "blocked":
            self._blocked_streak += 1
            self.blocked_waits += 1
        self.waits += 1
        self.waiting = True
        self.wait_reason = reason
        self._choice_event.clear()
        blocked_at_start = set(self._blocked_online())
        sched_at = self.now()  # HARDEN G6: gio luc hen (dong ho lui -> thu ngay)
        retry_at = sched_at + (nv[1] if nv is not None else self.next_probe_gap(reason))
        self.retry_at = retry_at
        log_event(
            "WARNING",
            "E-NET-03",
            "Dịch vụ online tạm không dùng được - chờ Google rồi tự dịch tiếp",
            {"reason": reason, "policy": self.effective(),
             "blocked_streak": self._blocked_streak,
             "retry_in_s": int(retry_at - sched_at)},
        )
        self._emit_status("waiting", reason, retry_at)
        if self.effective() == "ask" and not self.prompted:
            self.prompted = True
            # retry_at = epoch (giay, time.time()) -> GUI tu doi gio DIA
            # PHUONG. Ten callback: on_online_unavailable (API N3) va
            # on_offline_decision (ten GUI dang noi) - goi ca hai, moi
            # ham toi da 1 lan/dot.
            seen = set()
            for name in ("on_online_unavailable", "on_offline_decision"):
                cb = getattr(self.tr, name, None)
                if cb and id(cb) not in seen:
                    seen.add(id(cb))
                    try:
                        cb(reason, retry_at)
                    except Exception:
                        pass
        win_check_at = self.now() + WINDOW_CHECK_EVERY
        try:
            while True:
                if self.effective() == "offline":
                    if self._offline_probe_at is None:
                        self._schedule_offline_probe()
                    return "offline", None
                if self.paused or self._stop_req:
                    # realfix B2: "Tạm dừng" trong luc cho -> giu tai cho (0
                    # request), "Dừng" -> OnlineWaitStopped (hold raise).
                    self.hold_while_paused()
                    continue
                stop = getattr(self.tr, "should_stop", None)
                if stop is not None:
                    try:
                        stopped = bool(stop())
                    except Exception:
                        stopped = False
                    if stopped:
                        raise OnlineWaitStopped(
                            "Đã dừng trong lúc chờ Google - các đoạn đã dịch được giữ nguyên",
                            blocked=["google"],
                        )
                blocked_now = set(self._blocked_online())
                if "google" in blocked_now and self.now() >= win_check_at:
                    win_check_at = self.now() + WINDOW_CHECK_EVERY
                    if self._window_verified():
                        blocked_now = set(self._blocked_online())
                # 1.6.8.4 A1: cooldown het som KHONG duoc pha lich gian dan
                # (lan cho thu 2 tro di cho du 15/30 phut moi thu lai).
                early = (bool(blocked_at_start) and not (blocked_now & blocked_at_start)
                         and self._blocked_streak <= 1)
                # HARDEN G6: gio LUI (dong bo gio sau khi may thuc day) -> khong
                # cho them dung khoang lui; gio TIEN (may vua ngu) -> da qua han.
                clock_back = self.now() < sched_at - 1.0
                if self.now() >= retry_at or early or clock_back:
                    if reason == "blocked" and getattr(self.tr, "verification_deferred", False):
                        # Het thoi gian cho -> thu Google THAT 1 doan (truoc
                        # day co "de sau" lam probe khong bao gio toi Google,
                        # vong lap 60 s vo han). Google doi xac minh that thi
                        # cua so hien o that; van bi chan thi cho gian dan tiep.
                        try:
                            self.tr.clear_verification_defer()
                        except Exception:  # noqa: BLE001
                            self.tr.verification_deferred = False
                        log_event("INFO", "E-NET-03",
                                  "Đã hết thời gian chờ Google chặn - thử lại 1 đoạn",
                                  {"blocked_streak": self._blocked_streak})
                    try:
                        out = probe()
                    except OnlineWaitStopped:
                        raise
                    except Exception as e:  # noqa
                        out = None
                        reason = self.classify([str(e)])
                    nv = None
                    if not out:
                        nv = self._net_step()
                        if nv is not None and nv[0] == "backup":
                            return "backup", None
                    if out:
                        self._emit_status("resumed")
                        self.reset_outage()
                        log_event("INFO", "E-NET-03", "Google dùng được lại - tự dịch tiếp online", {})
                        return "online", out
                    if nv is not None:
                        reason = "network"
                    if reason == "blocked":
                        self._blocked_streak += 1
                        self.blocked_waits += 1
                    elif reason == "verification_timeout":
                        pass  # o chua tich: giu nguyen chuoi chan that (neu co)
                    else:
                        self._blocked_streak = 0
                    blocked_at_start = set(self._blocked_online())
                    sched_at = self.now()
                    retry_at = sched_at + (nv[1] if nv is not None else self.next_probe_gap(reason))
                    self.retry_at = retry_at
                    self.wait_reason = reason
                    log_event(
                        "WARNING", "E-NET-03",
                        "Google vẫn chưa dùng được - chờ tiếp rồi tự thử lại",
                        {"reason": reason, "blocked_streak": self._blocked_streak,
                         "retry_in_s": int(retry_at - sched_at)},
                    )
                    self._emit_status("waiting", reason, retry_at)
                if self._choice_event.is_set():
                    self._choice_event.clear()
                    continue
                if self.sleep is time.sleep:
                    # realfix B2: cho bang Event (user bam -> thuc day ngay),
                    # khong ngu cung 1 s.
                    self._choice_event.wait(TICK)
                else:
                    self.sleep(TICK)  # test: dong ho gia
        finally:
            self.waiting = False


# ====================================================================== nang cap offline -> online
# OCRV (coordinator 13:32): Google van tra ban bi loai -> viec o lai danh sach va
# MOI luot dich lai ca file (ke ca OCR lai). Sau MAX_STALLS luot LIEN TIEP khong
# giam pending_blocks -> ngung tu thu viec do + bao nguoi dung DUNG 1 cau. Xuat lai
# file (user bam Dich) -> record() ghi viec moi -> dem lai tu 0.
MAX_STALLS = 3


def _pending_path():
    return os.path.join(config.BASE_DIR, PENDING_FILE)


def pending_blocks(report):
    """B2 (fix45 final): so doan CAN Google dich lai trong 1 bao cao / 1 viec:
    doan da dich OFFLINE (offline_blocks) + doan GIU GOC vi dich loi
    (failure_reasons["loi_dich"] - vd cong chat luong chan ban offline sai,
    E-TR-04: zh->vi M2M100 sai thuat ngu). Truoc B2 chi tinh offline_blocks ->
    doan giu goc khong bao gio duoc tu dich lai du bao cao hua "sẽ dịch lại khi
    có dịch vụ trực tuyến". Ban ghi cu (chua co pending_blocks) -> offline_blocks."""
    if not isinstance(report, dict):
        return 0
    # 1.6.8 che do OCR Tu dong: trang scan / anh doc bang bo doc trong may vi Lens loi -> cho DOC LAI bang Lens
    try:
        _ocr = len(report.get("ocr_lens_pending_pages") or ()) + int(report.get("ocr_lens_pending_pics") or 0)
    except (TypeError, ValueError):
        _ocr = 0
    if "pending_blocks" in report:
        try:
            return max(0, int(report.get("pending_blocks") or 0))  # ban ghi da gom ca phan OCR
        except (TypeError, ValueError):
            return 0
    try:
        n = int(report.get("offline_blocks") or 0)
    except (TypeError, ValueError):
        n = 0
    fr = report.get("failure_reasons") or {}
    try:
        _ld = int(fr.get("loi_dich") or 0) if hasattr(fr, "get") else 0
        # FIXT-5: khoi Google DA tra loi nhung bi kiem tra loai (to vang, giu goc)
        # -> thu lai cung ket qua -> khong phai viec cho nang cap.
        _ld -= int(report.get("online_rejected_blocks") or 0)
        n += max(0, _ld)
    except (TypeError, ValueError):
        pass
    return max(0, n) + max(0, _ocr)


def _short_err(e):
    """Mo ta loi ngan cho ban ghi viec (khong duong dan day du)."""
    msg = f"{type(e).__name__}: {e}"
    msg = re.sub(r"(?:[A-Za-z]:\\|(?<![\w.])/)[^\s'\"]+", "<path>", msg)
    return msg[:200]


def _job_key(dst_path):
    return hashlib.sha1(os.path.abspath(dst_path).encode("utf-8", "replace")).hexdigest()[:16]


def file_fingerprint(path):
    """G3a MAJOR-3: (sha256, mtime, size) cua file ket qua luc app xuat xong -
    de biet user da sua/ghi chu file sau do (khi do KHONG ghi de). Khong doc
    duoc vi file khong ton tai -> None; file CON do nhung KHONG DOC DUOC
    (dang mo / AV / OneDrive) -> {"locked": True} (FIXC, G3c NEW-MINOR-4:
    phan biet \"dang bi khoa\" voi \"user da sua\" de khong xoa vinh vien viec
    nang cap chi vi file dang mo luc kiem)."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        st = os.stat(path)
        return {"sha256": h.hexdigest(), "mtime": st.st_mtime, "size": st.st_size}
    except FileNotFoundError:
        return None
    except OSError:
        return {"locked": True} if os.path.exists(path) else None


def _dual_path_for(dst_path):
    try:
        from .pdf_translate import _dual_output_path

        return _dual_output_path(dst_path)
    except Exception:
        return None


def dst_state(job, path=None, key="dst_fp"):
    """"missing" (user da xoa) | "changed" (user da sua sau khi app xuat) |
    "same" | "locked" (FIXC, G3c NEW-MINOR-4: file CON do nhung khong doc
    duoc luc kiem - dang mo / AV / OneDrive - GIU viec de thu lai luot sau,
    khong bao "da sua", khong xoa viec). Viec cu (chua co dau van tay): so
    mtime voi luc ghi nhan."""
    path = path or job.get("dst") or ""
    if not os.path.exists(path):
        return "missing"
    fp = job.get(key)
    if isinstance(fp, dict) and fp.get("sha256"):
        # FIXB (G3b MINOR-1): LUON so NOI DUNG (sha256). Truoc day co "duong
        # nhanh" cung kich thuoc + mtime -> "same": file user da sua (cung kich
        # thuoc, mtime bi dat lai - vd cong cu dong bo / sao luu) van bi ghi de.
        now = file_fingerprint(path)
        if now is None:
            return "missing" if not os.path.exists(path) else "changed"
        if now.get("locked"):
            return "locked"
        return "same" if now and now["sha256"] == fp["sha256"] else "changed"
    try:
        rec = float(job.get("recorded_at") or 0)
        return "changed" if rec and os.path.getmtime(path) > rec + 2.0 else "same"
    except OSError:
        return "missing"


def is_offline_only_job(job):
    """FIXB (G3b MAJOR-6): viec dich o che do (3) "Chỉ dịch offline"."""
    return isinstance(job, dict) and str(job.get("mode") or "").strip().lower() == "offline_only"


class PendingUpgrades:
    """Danh sach viec dich con doan OFFLINE (ghi dia, song qua lan mo app)."""

    def __init__(self, path=None):
        self.path = path or _pending_path()
        self._lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def record(self, src_path, dst_path, opts, report, mode=None):
        """Goi khi xuat xong 1 PDF: con doan offline -> ghi lai; het -> xoa.

        FIXB (G3b MAJOR-6): ``mode`` = che do dich (config.translate_mode_of)
        LUC XUAT XONG. Viec ghi o che do "offline_only" duoc giu (de biet file do
        con doan offline) nhung KHONG BAO GIO tu gui len Google - ke ca khi user
        doi sang (1)/(2) sau do (xem list()).

        FIXC (G3c NEW-MAJOR-4): ``mode == "unknown"`` (settings.json dang bi
        khoa, chua doc duoc lua chon cua user) -> ghi nhu "offline_only" (an
        toan nhat: khong tu gui len Google khi chua biet user chon gi)."""
        blocks = list((report or {}).get("offline_block_list") or [])
        # B2: doan offline + doan giu goc vi dich loi (E-TR-04...) deu cho Google.
        n = pending_blocks(report)
        key = _job_key(dst_path)
        with self._lock:
            data = self._load()
            if n <= 0:
                if data.pop(key, None) is not None:
                    self._save(data)
                return None
            keep = {
                k: v
                for k, v in dict(opts or {}).items()
                if isinstance(v, (str, int, float, bool, type(None))) or k == "glossary"
            }
            prev_job = data.get(key)
            data[key] = {
                "src": os.path.abspath(src_path),
                "dst": os.path.abspath(dst_path),
                "opts": keep,
                "offline_blocks": int((report or {}).get("offline_blocks") or 0),
                "pending_blocks": n,
                "translated_blocks": int((report or {}).get("translated_blocks") or 0),
                # 1.6.8 Tu dong: trang/anh doc bang may cho doc lai bang Lens (so sanh khi nang cap)
                "ocr_lens_pending": len((report or {}).get("ocr_lens_pending_pages") or ())
                + int((report or {}).get("ocr_lens_pending_pics") or 0),
                "pages_not_full_n": len(set((report or {}).get("pages_not_full") or ())),
                "blocks": blocks,
                "recorded_at": time.time(),
                # G3a MAJOR-3: dau van tay file ket qua (va ban song ngu neu co)
                # luc app xuat xong - user sua/xoa sau do thi KHONG dong vao.
                "dst_fp": file_fingerprint(dst_path),
            }
            if mode:
                # FIXC: "unknown" = chua biet user chon gi -> coi nhu (3) (khong tu nang cap).
                data[key]["mode"] = "offline_only" if str(mode) == "unknown" else str(mode)
            # 1.6.8.1: giu ban PDF xuat them cua file Office qua cac lan ghi lai viec (dau van tay
            # chi lam moi khi app VUA xuat lai PDF do - khong bao gio hop thuc hoa ban user da sua).
            _prev = prev_job if isinstance(prev_job, dict) else {}
            _xp = (report or {}).get("extra_pdf") or _prev.get("extra_pdf")
            if _xp:
                data[key]["extra_pdf"] = _xp
                data[key]["extra_pdf_fp"] = (report or {}).get("extra_pdf_fp") or _prev.get("extra_pdf_fp")
            # 1.6.8.1: anh dich cung dinh dang (file ANH -> <ten>-vi.png...) - nang cap online ve lai DUNG file do.
            _xi = (report or {}).get("image_output") or _prev.get("extra_img")
            if _xi:
                data[key]["extra_img"] = os.path.abspath(_xi)
                data[key]["extra_img_fp"] = (file_fingerprint(_xi) if (report or {}).get("image_output")
                                             else _prev.get("extra_img_fp"))
            # 1.6.8.2: Word giu bo cuc + PDF gop anh cua file nay (gan boi GUI) -> nang cap lam lai ca cac file do.
            for _ek in ("extra_words", "extra_merged"):
                _ev = (report or {}).get(_ek) or _prev.get(_ek)
                if _ev:
                    data[key][_ek] = _ev
            _dual = _dual_path_for(dst_path)
            if _dual and os.path.exists(_dual):
                data[key]["dual"] = os.path.abspath(_dual)
                data[key]["dual_fp"] = file_fingerprint(_dual)
            self._save(data)
            return data[key]

    def attach_extra_pdf(self, dst_path, pdf_path):
        """1.6.8.1: file Office co ban PDF xuat them (office_pdf) -> nho de nang cap online
        xuat lai DUNG file PDF do (chi khi user chua sua/xoa). Khong co viec -> bo qua."""
        key = _job_key(dst_path)
        with self._lock:
            data = self._load()
            job = data.get(key)
            if not isinstance(job, dict) or not pdf_path or not os.path.exists(pdf_path):
                return False
            job["extra_pdf"] = os.path.abspath(pdf_path)
            job["extra_pdf_fp"] = file_fingerprint(pdf_path)
            self._save(data)
            return True

    def attach_extras(self, dst_path, words=None, merged=None):
        """1.6.8.2: gan cac file da giao KHAC cua cung ban dich (Word ban dich / song ngu; PDF gop anh) vao viec nang cap
        cua dst_path -> nang cap online lam lai ca cac file do (chi khi user chua sua/xoa). Khong co viec -> False."""
        key = _job_key(dst_path)
        with self._lock:
            data = self._load()
            job = data.get(key)
            if not isinstance(job, dict):
                return False
            if words:
                old = {os.path.normcase(w.get("path", "")): w for w in job.get("extra_words") or []}
                for w in words:
                    p = w.get("path")
                    if p and os.path.exists(p):
                        old[os.path.normcase(os.path.abspath(p))] = {"path": os.path.abspath(p), "mode": w.get("mode"),
                                                                     "lang": w.get("lang", "vi"),
                                                                     "fp": file_fingerprint(p)}
                job["extra_words"] = list(old.values())
            if merged and merged.get("path") and os.path.exists(merged["path"]):
                job["extra_merged"] = {"path": os.path.abspath(merged["path"]), "title": merged.get("title", ""),
                                       "fp": file_fingerprint(merged["path"])}
            self._save(data)
            return True

    def list(self, include_offline_only=False):
        """Viec CHO NANG CAP bang Google. FIXB (G3b MAJOR-6): mac dinh BO viec
        dich o che do "Chỉ dịch offline" (``mode == "offline_only"``) - moi duong
        nang cap (upgrade_all, translator.pending_offline_upgrades, dem/hen gio
        cua GUI) deu di qua day nen noi dung cuon do khong the bi gui len Google.
        Viec cu khong co truong mode: giu hanh vi cu (da tao o che do cho phep
        online)."""
        with self._lock:
            data = self._load()
        return [
            dict(v, key=k)
            for k, v in data.items()
            if isinstance(v, dict)
            and os.path.exists(v.get("src", ""))
            and (include_offline_only or not is_offline_only_job(v))
        ]

    def remove(self, key):
        with self._lock:
            data = self._load()
            if data.pop(key, None) is not None:
                self._save(data)

    def follow_merged(self, path, old_sha, new_fp):
        """1.6.8.2 FIX-MERGE2 (c5q PC 2026-12-10: PDF gop 2 anh, nang cap online thay trang anh 1 -> dau van tay file gop
        doi -> viec cua anh 2 tuong user da sua file -> KHONG thay trang anh 2, ban Google cua anh 2 bi bo). PDF gop la 1
        file CHUNG cua nhieu viec: app vua tu thay trang cua 1 anh -> cap nhat dau van tay moi cho cac viec khac tro toi
        CUNG file VA dang giu dung dau van tay cu (ban truoc khi app thay). File user da sua -> dau van tay khac -> khong
        dong. Tra ve so viec da cap nhat."""
        if not path or not old_sha or not isinstance(new_fp, dict):
            return 0
        n = 0
        with self._lock:
            data = self._load()
            for job in data.values():
                mg = job.get("extra_merged") if isinstance(job, dict) else None
                if not isinstance(mg, dict) or os.path.normcase(os.path.abspath(mg.get("path") or "")) != \
                        os.path.normcase(os.path.abspath(path)):
                    continue
                if (mg.get("fp") or {}).get("sha256") == old_sha:
                    mg["fp"] = dict(new_fp)
                    n += 1
            if n:
                self._save(data)
        return n

    def note_error(self, key, err):
        """B2: 1 lan nang cap viec nay bi loi (exception) -> ghi lai (so lan +
        loi gan nhat), GIU viec de thu lai luot sau. Khong doi gi khac."""
        with self._lock:
            data = self._load()
            job = data.get(key)
            if not isinstance(job, dict):
                return None
            job["errors"] = int(job.get("errors") or 0) + 1
            job["last_error"] = str(err)[:200]
            job["last_error_at"] = time.time()
            self._save(data)
            return job

    def note_stall(self, key, pending):
        """OCRV: 1 luot nang cap that (Google dung duoc) KHONG giam doan cho ->
        tang dem `stalls`; du MAX_STALLS -> `gave_up` (ngung tu thu). Tra ve viec
        (dict) hoac None. Chi tra gave_up_new=True dung 1 lan (luc vua cham nguong)."""
        with self._lock:
            data = self._load()
            job = data.get(key)
            if not isinstance(job, dict):
                return None
            job["stalls"] = int(job.get("stalls") or 0) + 1
            job["pending_blocks"] = max(0, int(pending or 0)) or job.get("pending_blocks", 0)
            new = job["stalls"] >= MAX_STALLS and not job.get("gave_up")
            if new:
                job["gave_up"] = True
                job["gave_up_at"] = time.time()
            self._save(data)
            return dict(job, gave_up_new=new)


def upgrade_job(translator, job, tesseract_cmd=None, translate_fn=None):
    """Dich lai 1 viec con doan offline: chay lai dich PDF vao FILE TAM (cac
    doan online lay tu bo nho dich - khong goi mang; doan offline thu online),
    chi thay file that (nguyen tu) khi so doan offline GIAM va khong mat doan
    nao. Tra ve so doan da nang cap (0 = chua nang cap duoc, file cu giu)."""
    from . import pdf_translate as PT

    dst = job["dst"]
    if translate_fn is None:
        # FIXC (G2 muc 6): viec Office (.docx/.xlsx/.pptx) phai dich lai bang
        # office.translate_office - goi PT.translate_pdf_layout cho file
        # Office se loi/hong. Ten file tam da giu duoi (ext) nen dung duoc.
        if os.path.splitext(dst)[1].lower() in (".docx", ".xlsx", ".pptx"):
            from . import office as _office

            def _office_fn(s, t, tr, o, tess=None):
                return _office.translate_office(s, t, tr, o)

            translate_fn = _office_fn
        else:
            translate_fn = PT.translate_pdf_layout
    before = pending_blocks(job)
    # G3a MAJOR-3: KHONG BAO GIO pha du lieu user - file ket qua da bi xoa ->
    # khong tao lai; da bi sua (ghi chu...) sau khi app xuat -> khong ghi de.
    if is_offline_only_job(job):
        # FIXB MAJOR-6: cuon dich o che do "Chỉ dịch offline" - KHONG gui len Google.
        return 0, {"upgrade_skip": "offline_only"}
    state = dst_state(job)
    if state != "same":
        return 0, {"upgrade_skip": state}
    if int(job.get("ocr_lens_pending") or 0) > 0 and before <= int(job.get("ocr_lens_pending") or 0):
        # 1.6.8 Tu dong: viec CHI cho doc lai bang Lens -> thu Lens 1 lan nhe truoc (khong OCR lai ca file vo ich)
        try:
            from . import ocr_lens as _ol

            _ok, _w = _ol.probe(dict(job.get("opts") or {}))
        except Exception as e:  # noqa: BLE001
            _ok, _w = False, f"error: {e}"
        if not _ok:
            return 0, {"upgrade_skip": "lens_down", "why": _w}
    root, ext = os.path.splitext(dst)
    tmp = f"{root}.nang-cap-online{ext or '.pdf'}"
    _k = 1
    while os.path.exists(tmp):  # khong bao gio ghi de 1 file trung ten cua user
        tmp = f"{root}.nang-cap-online-{_k}{ext or '.pdf'}"
        _k += 1
    opts = dict(job.get("opts") or {})
    opts["overwrite"] = True
    want_dual = bool(opts.get("bilingual"))
    opts["bilingual"] = False  # ban song ngu lam lai SAU khi thay file that
    # 1.6.8.1: file ANH -> KHONG ve anh cung dinh dang canh file tam (se thanh rac "<ten>.nang-cap-online.png");
    # ve lai DUNG anh da giao SAU khi thay file that (ben duoi).
    opts["image_same_format"] = False
    pol = translator.online_policy
    saved_choice = pol.session_choice
    saved_upgrading = getattr(translator, "_upgrading_offline", False)
    # Khi nang cap: KHONG BAO GIO dich offline moi va KHONG cho - online loi
    # thi giu ban offline cu (lan sau thu lai).
    translator._upgrading_offline = True
    try:
        from . import ocr_lens as _ol

        _ol._TL.no_wait = True  # nang cap chay nen: Lens loi -> doc may nhu Tu dong (khong CHO), lan sau thu lai
        rep = translate_fn(job["src"], tmp, translator, opts, tesseract_cmd)
    except BaseException:
        # B2: dich lai loi giua chung -> KHONG de file tam do dang trong thu muc
        # cua user (ten tmp duoc chon la ten CHUA ton tai -> file o do la cua app).
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        raise
    finally:
        try:
            from . import ocr_lens as _ol

            _ol._TL.no_wait = False
        except Exception:  # noqa: BLE001
            pass
        translator._upgrading_offline = saved_upgrading
        pol.session_choice = saved_choice
    after = pending_blocks(rep)
    # 0 doan bi mat: so doan da dich cua ban moi KHONG duoc it hon ban cu.
    lost = int((rep or {}).get("translated_blocks") or 0) < int(job.get("translated_blocks") or 0)
    if lost and int(job.get("ocr_lens_pending") or 0) > 0 and isinstance(rep, dict):
        # 1.6.8 doc lai bang Lens: so dong / doan cua trang Lens doc KHAC bo doc may (Lens bo net ve may doc nham la
        # chu, gop dong khac) -> so doan khong so sanh duoc. Thay vao do: so trang CHUA DU khong duoc tang.
        lost = len(set(rep.get("pages_not_full") or ())) > int(job.get("pages_not_full_n") or 0)
    ok = (
        isinstance(rep, dict)
        and rep.get("status") not in ("error", "skipped")
        and os.path.exists(tmp)
        and after < before
        and not lost
    )
    if not ok:
        try:
            os.remove(tmp)
        except Exception:
            pass
        return 0, rep
    # Dich lai co the mat vai phut: kiem lai NGAY truoc khi thay file that.
    state = dst_state(job)
    if state != "same":
        try:
            os.remove(tmp)
        except Exception:
            pass
        rep = dict(rep or {}, upgrade_skip=state)
        return 0, rep
    try:
        status, _ = PT.safe_publish(tmp, dst, overwrite=True)
    except Exception as e:  # noqa: BLE001
        status = "error"
        _ = str(e)
    if status != "ok":
        # G3a MAJOR-3: thay file loi (vd WinError 32 - file dang mo) -> don
        # file tam, khong de rac trong thu muc cua user; file cu giu nguyen.
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        rep = dict(rep or {}, upgrade_skip="publish_failed")
        return 0, rep
    _xp = job.get("extra_pdf")
    if _xp and os.path.splitext(dst)[1].lower() in (".docx", ".xlsx", ".pptx") \
            and dst_state(job, _xp, "extra_pdf_fp") == "same":
        # 1.6.8.1: ban PDF xuat them cua file Office -> xuat lai cho khop ban vua nang cap
        # (user da sua/xoa PDF -> khong dong vao). Loi -> PDF cu giu nguyen, ghi vao bao cao.
        try:
            from . import office_pdf as _opdf

            _st, _info = _opdf.export_pdf(dst, _xp, overwrite=True)
            if isinstance(rep, dict):
                rep["extra_pdf_status"] = _st
                if _st == "ok":
                    rep["extra_pdf"] = os.path.abspath(_xp)
                    rep["extra_pdf_fp"] = file_fingerprint(_xp)
        except Exception:  # noqa: BLE001
            pass
    _xi = job.get("extra_img")
    if _xi and dst_state(job, _xi, "extra_img_fp") == "same":
        # 1.6.8.1: anh dich cung dinh dang cua file ANH -> ve lai tu PDF vua nang cap (user da sua/xoa -> khong dong).
        try:
            from . import image_pdf as _ip

            _o = _ip.render_same_format(dst, job["src"], out=_xi)
            if isinstance(rep, dict) and _o:
                rep["image_output"] = _o
        except Exception:  # noqa: BLE001 - anh cu giu nguyen
            pass
    _remake_extras(job, dst, rep)
    if want_dual:
        dual = job.get("dual") or _dual_path_for(dst)
        # Ban song ngu: chi lam lai khi user chua sua/xoa (khong tao lai).
        if dual and job.get("dual") and dst_state(job, dual, "dual_fp") == "same":
            try:
                PT._build_dual_pdf(job["src"], dst, dict(opts, bilingual=True), rep, force=True)
            except Exception:
                pass
    return before - after, rep


def _fp_same(entry, path):
    fp = (entry or {}).get("fp")
    if not path or not os.path.exists(path) or not (isinstance(fp, dict) and fp.get("sha256")):
        return False
    now = file_fingerprint(path)
    return bool(now and not now.get("locked") and now.get("sha256") == fp["sha256"])


def merged_replace_pages(merged, title, new_pdf, out):
    """Thay cac trang cua muc luc `title` trong PDF gop bang trang cua new_pdf (giu thu tu + muc luc). True neu da thay."""
    import fitz

    if not title:  # 1 anh -> PDF giao la ban chep nguyen cua PDF anh do
        import shutil

        shutil.copyfile(new_pdf, out + ".tmp")
        os.replace(out + ".tmp", out)
        return True
    with fitz.open(merged) as m, fitz.open(new_pdf) as n:
        toc = [t for t in m.get_toc() if t[0] == 1]
        if not toc or title not in [t[1] for t in toc]:
            return False
        segs = []
        for i, t in enumerate(toc):
            a = t[2] - 1
            b = (toc[i + 1][2] - 2) if i + 1 < len(toc) else m.page_count - 1
            segs.append((t[1], a, b))
        o = fitz.open()
        new_toc = []
        for ttl, a, b in segs:
            new_toc.append([1, ttl, o.page_count + 1])
            if ttl == title:
                o.insert_pdf(n)
            elif b >= a:
                o.insert_pdf(m, from_page=a, to_page=b)
        o.set_toc(new_toc)
        tmp = out + ".tmp"
        o.save(tmp, garbage=3, deflate=True)
        o.close()
    os.replace(tmp, out)
    return True


def _remake_extras(job, dst, rep):
    """1.6.8.2: sau khi dst (PDF) vua duoc nang cap: dung lai Word giu bo cuc (ban dich / song ngu) tu ban ghi cau truc
    MOI + thay trang cua anh nay trong PDF gop. File user da sua/xoa -> khong dong vao. Loi -> file cu giu nguyen."""
    if not isinstance(rep, dict):
        return
    sp = rep.get("word_struct_path")
    words = []
    for w in job.get("extra_words") or []:
        w = dict(w)
        if _fp_same(w, w.get("path")) and sp and os.path.exists(sp):
            try:
                from . import word_flow as _wf

                tmpw = os.path.splitext(w["path"])[0] + ".nang-cap-online.docx"
                wr = _wf.build_docx(sp, dst, tmpw, {"lang": w.get("lang") or "vi", "bilingual": w.get("mode") == "bilingual"})
                if wr.get("ok") and os.path.exists(tmpw):
                    os.replace(tmpw, w["path"])
                    w["fp"] = file_fingerprint(w["path"])
                    rep.setdefault("extra_words_done", []).append(w["path"])
                elif os.path.exists(tmpw):
                    os.remove(tmpw)
            except Exception:  # noqa: BLE001 - Word cu giu nguyen
                pass
        words.append(w)
    if words:
        rep["extra_words"] = words
    if sp and os.path.exists(sp):
        try:
            os.remove(sp)
        except OSError:
            pass
    mg = job.get("extra_merged")
    if isinstance(mg, dict):
        mg = dict(mg)
        if _fp_same(mg, mg.get("path")):
            try:
                if merged_replace_pages(mg["path"], mg.get("title", ""), dst, mg["path"]):
                    mg["fp"] = file_fingerprint(mg["path"])
                    rep["extra_merged_done"] = mg["path"]
            except Exception:  # noqa: BLE001
                pass
        rep["extra_merged"] = mg


def _drop_cache_dst(job):
    """PDF NGUON o cache app (user khong chon PDF - "Chỉ Word" / anh "PDF gộp") het doan cho -> xoa (khong phai file giao)."""
    try:
        from . import config as _cfg

        d = os.path.abspath(job.get("dst") or "")
        ok = False
        for sub in ("word_only", "img_pdf"):  # CHI 2 thu muc cache cua "Xuất ra" (khong dung cache khac cua app)
            c = os.path.abspath(os.path.join(_cfg.BASE_DIR, "cache", sub))
            ok = ok or os.path.normcase(d).startswith(os.path.normcase(c) + os.sep)
        if d and ok and os.path.exists(d):
            os.remove(d)
            try:
                os.rmdir(os.path.dirname(d))
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass


def upgrade_all(translator, store=None, tesseract_cmd=None, translate_fn=None):
    """Nang cap MOI viec dang cho (dong bo). Tra ve tong so doan nang cap.
    FIXC5B §20.7: lam lai file trong ocr_engine.reuse_scope() -> trang scan/anh dung lai ket qua OCR da co trong phien
    (khong quet lai; mo lai app thi bo nho nay rong -> doc lai nhu cu)."""
    try:
        from .ocr_engine import reuse_scope
    except Exception:  # noqa: BLE001
        return _upgrade_all_impl(translator, store, tesseract_cmd, translate_fn)
    with reuse_scope():
        return _upgrade_all_impl(translator, store, tesseract_cmd, translate_fn)


def _upgrade_all_impl(translator, store=None, tesseract_cmd=None, translate_fn=None):
    from .warn_i18n import wmsg

    store = store or PendingUpgrades()
    total = 0
    try:  # FIX-UPG2 §23: bao cao cua LUOT nay (GUI doc sau khi luot xong)
        translator.last_upgrade_reports = {}
    except Exception:  # noqa: BLE001
        pass
    jobs = store.list()
    if not jobs:
        return 0
    skipped_changed = []
    gave_up = []  # OCRV: [(ten file, so doan con cho)] vua cham MAX_STALLS luot nay
    # G3a MAJOR-3: loc TRUOC khi goi mang - file ket qua user da xoa (bo viec,
    # khong tao lai) hoac da sua sau khi app xuat (khong ghi de, bao 1 lan).
    live = []
    for job in jobs:
        if is_offline_only_job(job):
            continue  # FIXB MAJOR-6: phong ve lan 2 (list() da bo) - khong bao gio gui
        state = dst_state(job)
        if state == "missing":
            store.remove(job["key"])
        elif state == "changed":
            store.remove(job["key"])
            skipped_changed.append(os.path.basename(job.get("dst") or ""))
        elif state == "locked":
            # FIXC (G3c NEW-MINOR-4): file ket qua dang bi khoa (mo trong trinh
            # doc / AV / OneDrive) - GIU viec, khong dem stall, thu lai luot sau.
            continue
        else:
            live.append(job)
    # OCRV: viec da ngung tu thu (MAX_STALLS luot khong tien trien) -> khong
    # dich lai nua cho toi khi user xuat lai file (record() dem lai tu 0).
    jobs = [j for j in live if not j.get("gave_up")]
    # 1 request online that truoc: Google chua dung duoc -> khong dong vao file.
    if jobs and not translator.probe_online():
        jobs = []
    from .error_codes import log_event

    for job in jobs:
        # B2: 1 viec loi (PDF hong, het RAM, loi bat ngo...) KHONG duoc dung cac
        # viec con lai trong luot: ghi loi vao viec, giu viec de thu lai luot sau
        # (file cu giu nguyen, file tam da don trong upgrade_job). User bam Dung
        # (OnlineWaitStopped) -> dung CA luot, moi viec con lai giu nguyen.
        try:
            n, rep = upgrade_job(translator, job, tesseract_cmd, translate_fn)
        except OnlineWaitStopped:
            break
        except Exception as e:  # noqa: BLE001
            err = _short_err(e)
            store.note_error(job["key"], err)
            _st = store.note_stall(job["key"], pending_blocks(job))
            if _st and _st.get("gave_up_new"):
                gave_up.append((os.path.basename(job.get("dst") or ""), pending_blocks(_st)))
            try:
                log_event("WARNING", "E-NET-03", f"Nâng cấp bản offline lỗi ở 1 file (thử lại lần sau): {err}",
                          {"file": os.path.basename(job.get("dst") or "")})
            except Exception:
                pass
            continue
        total += n
        # FIX-UPG2 §23: bao cao lan nang cap THANH CONG cua tung nguon -> GUI cap nhat bang trang (trang Office
        # = bao cao file) ma KHONG chay lai ca dot (truoc day: hen 'offline_job' cu chay lai _start_job).
        if n and isinstance(rep, dict):
            try:
                _ur = getattr(translator, "last_upgrade_reports", None)
                if not isinstance(_ur, dict):
                    _ur = translator.last_upgrade_reports = {}
                _ur[os.path.normcase(os.path.abspath(job.get("src") or ""))] = (job.get("dst"), rep)
            except Exception:  # noqa: BLE001
                pass
        _mgd = (rep or {}).get("extra_merged_done") if isinstance(rep, dict) else None
        if _mgd and isinstance(rep.get("extra_merged"), dict):
            # FIX-MERGE2: file gop chung -> cac viec sau (cung file) nhan dau van tay app vua tao (ca ban trong bo nho).
            _old = ((job.get("extra_merged") or {}).get("fp") or {}).get("sha256")
            _new = rep["extra_merged"].get("fp")
            store.follow_merged(_mgd, _old, _new)
            for _j in jobs:
                _m = _j.get("extra_merged") if _j is not job else None
                if isinstance(_m, dict) and os.path.normcase(os.path.abspath(_m.get("path") or "")) == \
                        os.path.normcase(os.path.abspath(_mgd)) and (_m.get("fp") or {}).get("sha256") == _old:
                    _m["fp"] = dict(_new)
        skip = (rep or {}).get("upgrade_skip")
        if skip == "missing":
            # User da xoa file ket qua: bo viec khoi danh sach, KHONG tao lai.
            store.remove(job["key"])
            continue
        if skip == "changed":
            # User da sua file sau khi app xuat: khong ghi de, bo viec, bao 1 lan.
            store.remove(job["key"])
            skipped_changed.append(os.path.basename(job.get("dst") or ""))
            continue
        if n:
            remaining = pending_blocks(rep)
            if remaining <= 0:
                store.remove(job["key"])
                _drop_cache_dst(job)
            else:
                store.record(job["src"], job["dst"], job.get("opts"), rep, mode=job.get("mode"))
        elif skip not in ("publish_failed", "locked", "lens_down"):  # lens_down: Lens chua dung lai - khong tinh
            # Luot that khong giam doan cho (Google van tra ban bi loai...). File dang
            # mo (publish_failed) khong tinh - do khong phai loi dich. File ket qua
            # bi khoa giua luc kiem lai (locked, FIXC NEW-MINOR-4) cung khong tinh.
            _left = pending_blocks(rep) if isinstance(rep, dict) and "translated_blocks" in rep else pending_blocks(job)
            _st = store.note_stall(job["key"], _left)
            if _st and _st.get("gave_up_new"):
                gave_up.append((os.path.basename(job.get("dst") or ""), pending_blocks(_st)))
    if skipped_changed:
        notice = wmsg("offline_upgrade_user_changed", f=", ".join(skipped_changed))
        translator.provider_notices["offline_upgrade_skipped"] = notice
        cb = getattr(translator, "on_offline_upgrade_skipped", None)
        if cb:
            try:
                cb(notice)
            except Exception:
                pass
    for _f, _n in gave_up:
        notice = wmsg("offline_upgrade_gave_up", f=_f, n=_n, k=MAX_STALLS)
        translator.provider_notices["offline_upgrade_gave_up"] = notice
        cb = getattr(translator, "on_offline_upgrade_gave_up", None)
        if cb:
            try:
                cb(notice)
            except Exception:
                pass
    if total:
        notice = wmsg("offline_upgraded", n=total)
        translator.provider_notices["offline_upgrade"] = notice
        cb = getattr(translator, "on_offline_upgraded", None)
        if cb:
            try:
                cb(total, notice)
            except Exception:
                pass
    return total
