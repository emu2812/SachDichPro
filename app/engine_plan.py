"""1.6.8.3 - MOT noi duy nhat quyet dinh engine nao duoc lam viec (thuan doc settings, khong goi/do/import engine).

Luat nguoi dung (2026-12-11):
- 10:08 "chỉ len là mỗi len đọc thôi chứ, chỉ google dịch là mỗi google dịch thôi"; 10:12 "đừng có gọi thử ... nữa".
- 11:13 "OCR len và google dịch đã là tốt nhất rồi nên đừng để cái offline làm ảnh hưởng".
- 11:18/11:20 "mất mạng thì mới đến offline ... chỉ khi nào không còn gì mới phải động đến".
- 11:21 "cái chọn offline chỉ ở trong nâng cao chứ thực sự tôi không muốn dùng nó" -> mac dinh TAT.

Thiet ke:
- Duong thuong: Lens doc, Google dich. Khong Tesseract / bo dich offline / bo phieu.
- 1 khoa duy nhat: offline_fallback_on_no_network (mac dinh False).
  * False + mat mang: KHONG offline. Cho (tam dung giu cho), phat "net_paused"; co mang -> tu dich tiep, "network_back".
  * True + mat mang LIEN TUC >= NO_NET_FALLBACK_AFTER_S (chi loi KHONG CO MANG that: DNS / khong ket noi duoc;
    KHONG phai CAPTCHA / 429 / bi chan / het gio): 1 luot offline don gian (1 lan dich offline, 1 luot Tesseract),
    TO VANG + Can soat, ghi cho Google dich lai. Moi trang / doan sau van thu Lens/Google truoc (do mang re);
    co mang lai -> quay ve Lens/Google ngay, phat "network_back".
- Su kien giai doan cho LANE B (STAGE_HOOK): "net_retry" {elapsed_s, next_retry_s}, "net_paused", "offline_backup",
  "network_back"; moi su kien kem CTX {file, page, pages, picture, pictures}.
"""
from __future__ import annotations

import threading
import time

NO_NET_FALLBACK_AFTER_S = 120.0
NET_RETRY_GAPS_S = (5.0, 10.0, 20.0, 40.0, 60.0)
BACKUP_KEY = "offline_fallback_on_no_network"
BACKUP_DEFAULT = False
SCHEMA_KEY = "engine_schema"
SCHEMA = "1.6.8.3"

# Khoa cu (ocr_reader / ocr_lens / translate_mode / online_only / offline_only / offline_fallback_policy): engine KHONG
# con doc lua chon tu chung. migrate() ghi gia tri THUAN co dinh de moi cho doc cu (config.ocr_reader_of,
# config.offline_disabled, online_policy) deu thay "Chi Lens + Chi online".
_CANON = {
    "ocr_reader": "lens_only",
    "ocr_lens": True,
    "translate_mode": "online_only",
    "online_only": True,
    "offline_only": False,
    "offline_fallback_policy": "wait",
}
CHANGED_KEYS = (BACKUP_KEY, SCHEMA_KEY) + tuple(_CANON)


def migrate(settings):
    """settings cu -> settings 1.6.8.3. Moi gia tri cu (Chi online / Online hoi offline / Chi offline / OCR may / Tu dong)
    -> offline_fallback_on_no_network = False (user 11:21). Da migrate roi (SCHEMA_KEY) -> giu lua chon moi cua user."""
    s = dict(settings or {})
    if s.get(SCHEMA_KEY) == SCHEMA and isinstance(s.get(BACKUP_KEY), bool):
        backup = s[BACKUP_KEY]
    else:
        backup = BACKUP_DEFAULT
    s.update(_CANON)
    s[BACKUP_KEY] = bool(backup)
    s[SCHEMA_KEY] = SCHEMA
    return s


def backup_enabled(settings):
    s = settings or {}
    if s.get("_settings_unreadable"):
        return False
    return s.get(BACKUP_KEY) is True


def plan(settings):
    """-> {ocr, mt, backup, needs_tesseract, network, conflict}. ocr 'machine' chi khi ocr_lens=False TUONG MINH (tu kiem
    --ocr-selftest / test cu); giao dien 1.6.8.3 khong co lua chon nay."""
    s = settings or {}
    unreadable = bool(s.get("_settings_unreadable"))
    ocr = "machine" if s.get("ocr_lens") is False else "lens"
    mt = "unknown" if unreadable else "google"
    return {
        "ocr": ocr,
        "mt": mt,
        "backup": backup_enabled(s),
        "needs_tesseract": ocr == "machine",  # du phong mat mang nap Tesseract LUC CAN, khong bao gio hoi truoc
        "network": mt == "google",
        "conflict": None,
    }


def lens_only(settings):
    return plan(settings)["ocr"] == "lens"


def google_only(settings):
    return plan(settings)["mt"] == "google"


# ------------------------------------------------------------------ su kien giai doan (LANE B)
STAGE_HOOK = [None]
CTX = {}
_CTX_LOCK = threading.Lock()


def set_context(**kw):
    with _CTX_LOCK:
        for k, v in kw.items():
            if v is None:
                CTX.pop(k, None)
            else:
                CTX[k] = v


def emit(stage, **info):
    with _CTX_LOCK:
        d = dict(CTX)
    d.update(info)
    d["stage"] = stage
    try:
        from .error_codes import log_event

        log_event("INFO", "E-NET-STAGE", f"giai doan {stage}", {k: v for k, v in d.items() if k != "stage"})
    except Exception:  # noqa: BLE001
        pass
    fn = STAGE_HOOK[0]
    if callable(fn):
        try:
            fn(stage, d)
        except Exception:  # noqa: BLE001 - GUI loi khong lam hong viec dich
            pass
    return d


# ------------------------------------------------------------------ phan loai "khong co mang" that
_NO_NET_MARKS = (
    "nameresolution", "name resolution", "getaddrinfo", "name or service not known", "nodename nor servname",
    "failed to establish a new connection", "network is unreachable", "no route to host", "network unreachable",
    "winerror 10051", "winerror 10065", "winerror 11001", "winerror 11002", "winerror 11004", "errno 11001",
    "lensconnectionerror", "no internet", "internet disconnected", "err_internet_disconnected",
    "err_name_not_resolved", "err_network_changed", "err_address_unreachable",
)


def is_no_network(err):
    """Loi KHONG CO MANG that (DNS / khong ket noi duoc). CAPTCHA / 429 / bi chan / het gio doc / loi HTTP -> False."""
    if err is None:
        return False
    try:
        names = " ".join(c.__name__ for c in type(err).__mro__) if isinstance(err, BaseException) else ""
        txt = (names + " " + str(err)).lower()
        cause = getattr(err, "__cause__", None) or getattr(err, "__context__", None)
        if cause is not None and cause is not err:
            txt += " " + type(cause).__name__.lower() + " " + str(cause).lower()
    except Exception:  # noqa: BLE001
        return False
    if any(k in txt for k in ("429", "captcha", "xác minh", "xac minh", "unusual traffic", "bị chặn", "rate limit")):
        return False
    if "gaierror" in txt:
        return True
    return any(k in txt for k in _NO_NET_MARKS)


# ------------------------------------------------------------------ trang thai mat mang (chung OCR + dich)
class _NetState:
    def __init__(self):
        self.lock = threading.Lock()
        self.now = time.monotonic
        self.reset()

    def reset(self):
        self.down_since = None
        self.tries = 0
        self.backup = False
        self.paused_sent = False

    def fail(self, settings):
        """1 lan thu Lens/Google vua loi KHONG CO MANG. -> ('retry', giay_cho) | ('backup', 0)."""
        ev = []
        with self.lock:
            t = self.now()
            if self.down_since is None:
                self.down_since, self.tries = t, 0
            self.tries += 1
            elapsed = t - self.down_since
            if self.backup:
                return "backup", 0.0
            on = backup_enabled(settings)
            if on and elapsed >= NO_NET_FALLBACK_AFTER_S:
                self.backup = True
                ev.append(("offline_backup", {"elapsed_s": round(elapsed, 1)}))
                verdict = ("backup", 0.0)
            else:
                gap = NET_RETRY_GAPS_S[min(self.tries - 1, len(NET_RETRY_GAPS_S) - 1)]
                if on:
                    gap = max(1.0, min(gap, NO_NET_FALLBACK_AFTER_S - elapsed))
                elif not self.paused_sent:
                    self.paused_sent = True
                    ev.append(("net_paused", {"elapsed_s": round(elapsed, 1)}))
                ev.append(("net_retry", {"elapsed_s": round(elapsed, 1), "next_retry_s": gap,
                                         "backup_after_s": NO_NET_FALLBACK_AFTER_S if on else None}))
                verdict = ("retry", gap)
        for st, info in ev:
            emit(st, **info)
        return verdict

    def other_fail(self):
        """Loi khac (CAPTCHA / 429 / het gio...): mang KHONG duoc xac nhan mat -> dem lai tu dau. Dang du phong ->
        dich vu da TRA LOI = co mang -> thoat du phong."""
        self.ok()

    def ok(self):
        with self.lock:
            was = self.down_since is not None or self.backup
            backup = self.backup
            self.reset()
        if was:
            emit("network_back", was_backup=backup)
        return was

    def in_backup(self):
        with self.lock:
            return self.backup


NET = _NetState()

# Module bo doc / bo dich offline - dung cho test sys.modules (khong duoc nap khi chua vao du phong)
OFFLINE_MODULES = ("app.offline_mt", "argostranslate", "ctranslate2", "llama_cpp", "rapidocr_onnxruntime", "rapidocr",
                   "sentencepiece")
# (pytesseract = thu vien boc, ocr_engine nap san o muc module nhung KHONG chay gi; test do bang tien trinh tesseract)
