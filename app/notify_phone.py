"""1.6.8 D1: bao sang dien thoai qua ntfy (mien phi, khong tai khoan, khong khoa).

Nguoi dung (De_xuat_moi_sau_167.md D1): MAC DINH TAT; bat thi app tao ten kenh NGAU
NHIEN dai (ai doan duoc ten kenh moi doc duoc tin). Thu DUY NHAT roi may:
  - ten kenh (trong dia chi https://ntfy.sh/<kenh>),
  - MOT cau co dinh theo loai su kien ("SachDich Pro: Google yêu cầu xác minh" ...),
  - (tat nhien) dia chi IP may toi may chu ntfy.
KHONG BAO GIO gui ten sach, ten file, chu cua sach, so trang hay noi dung loi.
Che do (3) "Chỉ dịch offline" = khong dung mang -> khong gui.
Gui o luong nen, het gio 10 s, loi thi bo qua im (chi ghi log ma loi, khong ghi URL).
"""
import secrets
import threading
import time

NTFY_SERVER = "https://ntfy.sh"
TIMEOUT_S = 10.0
MIN_GAP_S = 90.0  # cung loai su kien cach nhau >= 90 s (nhu bao tren may)

# loai su kien cua app (_attn_notify) -> loai tin dien thoai
KIND_MAP = {
    "captcha": "verify",
    "consent": "verify",
    "done": "done",
    "partial": "done",
    "error": "need",
    "password": "need",
    "pwask": "need",
}

# Cau CO DINH (khong chen gi tu sach/file). Khoa = (loai, ngon ngu giao dien).
MESSAGES = {
    "verify": {
        "vi": "SachDich Pro: Google yêu cầu xác minh",
        "en": "SachDich Pro: Google verification needs your tick",
        "fr": "SachDich Pro : Google demande votre vérification",
    },
    "done": {
        "vi": "SachDich Pro: đã dịch xong",
        "en": "SachDich Pro: translation finished",
        "fr": "SachDich Pro : traduction terminée",
    },
    "need": {
        "vi": "SachDich Pro: cần bạn xem trên máy",
        "en": "SachDich Pro: please check the computer",
        "fr": "SachDich Pro : merci de vérifier l'ordinateur",
    },
    "test": {
        "vi": "SachDich Pro: thử báo điện thoại",
        "en": "SachDich Pro: phone notification test",
        "fr": "SachDich Pro : test de notification",
    },
}

_LAST = {}
_LOCK = threading.Lock()


def new_topic():
    """Ten kenh ngau nhien ~144 bit (khong doan duoc). Chi chu/so/-/_ (hop le voi ntfy)."""
    return "sachdich-" + secrets.token_urlsafe(18)


def valid_topic(t):
    import re

    return isinstance(t, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{20,64}", t or ""))


def topic_url(topic, server=NTFY_SERVER):
    return f"{server.rstrip('/')}/{topic}"


def allowed(settings):
    """(ok, ly_do). Dong cua khi nghi ngo (fail-closed)."""
    try:
        from . import config

        if not isinstance(settings, dict):
            return False, "settings"
        if settings.get("notify_phone") is not True:
            return False, "off"
        if not valid_topic(settings.get("notify_phone_topic")):
            return False, "topic"
        if config.live_offline_only():
            return False, "offline_mode"
        mode = config.translate_mode_of(settings)
        if mode not in ("online_only", "online_ask_offline"):
            return False, "offline_mode"
        return True, ""
    except Exception:  # noqa: BLE001
        return False, "error"


def message_for(kind, lang):
    m = MESSAGES.get(kind) or MESSAGES["need"]
    return m.get(lang if lang in m else "vi")


def build_request(topic, kind, lang, server=NTFY_SERVER):
    """(url, body_bytes, headers) - CHI ten kenh + 1 cau co dinh. Tach rieng de test
    kiem dung nhung gi roi may."""
    body = message_for(kind, lang).encode("utf-8")
    headers = {"Content-Type": "text/plain; charset=utf-8"}
    if kind == "verify":
        headers["Priority"] = "high"
    return topic_url(topic, server), body, headers


def _post(url, body, headers, timeout=TIMEOUT_S):
    import urllib.request

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - https co dinh
        return int(getattr(r, "status", 200))


def send(app_kind, settings, lang="vi", poster=None, wait=False, now=None):
    """Gui tin theo loai su kien app (captcha/done/error/... hoac 'test'). Tra ve
    'sent' | 'queued' | ly do khong gui. Khong bao gio raise."""
    kind = "test" if app_kind == "test" else KIND_MAP.get(app_kind)
    if kind is None:
        return "kind"
    ok, why = allowed(settings)
    if not ok:
        return why
    t = (now or time.monotonic)()
    with _LOCK:
        if kind != "test" and t - _LAST.get(kind, -1e9) < MIN_GAP_S:
            return "rate"
        _LAST[kind] = t
    url, body, headers = build_request(settings["notify_phone_topic"], kind, lang)
    post = poster or _post
    res = {}

    def _go():
        try:
            res["status"] = post(url, body, headers)
        except Exception as e:  # noqa: BLE001
            res["error"] = type(e).__name__
            try:
                from .error_codes import log_event

                log_event("INFO", "E-NOTIFY-01", "Không gửi được báo điện thoại", {"why": type(e).__name__})
            except Exception:  # noqa: BLE001
                pass

    if wait:
        _go()
        return "sent" if "status" in res else "fail"
    threading.Thread(target=_go, name="ntfy-send", daemon=True).start()
    return "queued"


def reset_rate():
    with _LOCK:
        _LAST.clear()
