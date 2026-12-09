"""Backend trinh duyet cho Google Translate (Nhom R5 - v1.6.6).

Van de goc (E27): app dich bang ``requests`` rieng, con xac minh thi mo
trinh duyet he thong (``webbrowser.open``) - cookie xac minh KHONG chuyen
sang session ``requests`` duoc nen user xac minh xong app van co the bi
Google chan tiep. VI-Translate khong gap van de nay vi no dich QUA LUON
phien trinh duyet do: xac minh xong, cung session do dich tiep duoc ngay.

Module nay lam dung dieu do, viet moi hoan toan (clean-room, chi hoc
HÀNH VI - mo trinh duyet, doi user tu xac minh, doc ket qua qua JS -
khong copy code cua VI-Translate):
- Dung pywebview + WebView2 (edgechromium) tren Windows. WebView2
  Runtime co san tren Windows 11 va Windows 10 hien dai, khong can cai
  them; pywebview la BSD-3-Clause, mien phi. Chi them ~2.6 MB vao bundle
  (pywebview + bottle); WebView2 la runtime cua he thong, khong dong goi.
- Cua so webview AN ban dau, chi HIEN khi Google doi xac minh de user
  tu hoan thanh CAPTCHA. KHONG BAO GIO tu reload, tu request moi, tu
  click hay tu tra loi CAPTCHA - moi thao tac voi trang chi la DOC qua
  ``evaluate_js`` (doc div ket qua, doc URL hien tai, doc body de nhan
  dien trang xac minh). Khong co lenh JS nao click/submit form.
- Cookie/profile luu o ``<BASE_DIR>/google-browser`` (``private_mode``
  TAT) nen user chi can xac minh 1 lan cho ca dot dich, va lan chay sau
  van giu duoc session neu Google chua het han no.

Rang buoc luong chay - DO DUOC, khong doan (pywebview 6.2.1):
- ``webview.start()`` BAT BUOC chay tren main thread: source cua
  pywebview 6.2.1 kiem tra ``threading.current_thread().name !=
  'MainThread'`` va raise WebViewException vo dieu kien, tren MOI
  nen tang (da kiem chung live: goi tu thread phu -> loi ngay sau
  ~2s, khong treo). Vi vay KHONG THE chay loop webview trong daemon
  thread - cach dung dung duy nhat la:
  (a) TIEN TRINH RIENG (khuyen dung cho app Tkinter, vi mainloop cua
      Tkinter da chiem main thread): spawn ``python -m
      app.google_browser`` (worker JSON-lines o cuoi file), main
      thread cua worker chay ``webview.start()``; hoac
  (b) ONE-SHOT tren main thread: ``translate_via_browser()`` dung
      ``webview.start(func=...)`` - func chay trong luong rieng sau
      khi loop khoi dong, dich xong thi destroy cua so de loop ket thuc.
- ``webview.start()`` chi goi duoc 1 LAN trong 1 tien trinh: sau khi
  cua so cuoi bi destroy thi loop ket thuc va khong khoi dong lai
  duoc. Session nay vi the mo 1 cua so va tai su dung no cho moi doan
  dich, chi dong khi ket thuc dot dich.
- Neu may khong co WebView2 hoac pywebview import loi thi raise
  ``GoogleBrowserUnavailableError`` - caller phai fallback ve duong
  ``requests`` cu + dialog xac minh he thong, KHONG crash, KHONG ket.

Mo rong sau nay (khong lam o round nay): neu WebView2 vang mat tren
may user, co the them driver CDP (``CdpDriver``) noi Edge/Chrome co
san qua DevTools Protocol (``--remote-debugging-port`` + websocket
``Runtime.evaluate``) - cung giao dien ``WebViewDriver`` nen session
khong can doi. Chua implement vi sandbox khong co trinh duyet nao de
kiem chung that (khong co chrome/edge/firefox, khong co thu vien
websocket); viet driver CDP khong kiem chung duoc thi chi la vo gia
tri - xem bao cao cuoi cua nhom R5.
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode

from . import config
from .error_codes import VerificationDeferredError, log_event

__all__ = [
    "GoogleBrowserSession",
    "GoogleBrowserTimeoutError",
    "GoogleBrowserUnavailableError",
    "GoogleBrowserWorker",
    "GoogleNetworkError",
    "PyWebViewDriver",
    "WebViewDriver",
    "build_google_browser_url",
    "is_browser_backend_available",
    "translate_via_browser",
]

GOOGLE_TRANSLATE_URL = "https://translate.google.com/m"
# Cung marker nhan dien trang CAPTCHA nhu translator._CAPTCHA_MARKERS.
_CAPTCHA_MARKERS = ("our systems have detected unusual traffic", "g-recaptcha")
# Thoi gian cho toi da cho 1 doan dich (bao gom ca cho user xac minh).
DEFAULT_TIMEOUT = 600.0
# Khoang cach giua 2 lan poll trang (giay).
_DEFAULT_POLL_INTERVAL = 0.5
# Trang khong co ket qua, khong co dau hieu xac minh: cho toi da bao
# lau truoc khi ket luan Google tra ve trang rong (trang dang load cham
# thi trong khoang nay ket qua se xuat hien; vuot qua thi la loi that).
_NO_RESULT_GRACE = 60.0
# V168-NEXT-6c (live 06/12 07:13): cua so Google RIENG cua app (WebView2) gap trang xac minh
# phai len TREN CUNG (khoi phuc neu thu nho, TOPMOST->NOTOPMOST, nhap nhay thanh tac vu, thu
# foreground) va NANG LAI dinh ky trong luc cho (cua so khac co the de len sau do).
VERIFY_RERAISE_EVERY = 45.0
# V168-NEXT-6f (live 06/12 07:44-07:54): sau khi user tick, trang dich trong cua so rieng KHONG
# doc duoc (pywebview evaluate_js cho su kien _pywebviewready toi 20 s/lan, lan nao cung loi) ->
# _poll_once tra None mai, vong dich chay trong 600 s ma khong phan loai trang, khong bao gi.
# Sua: (1) moi lan doc trang co gioi han rieng EVAL_TIMEOUT (luong phu, khong treo vong dich);
# (2) khong doc duoc trang lien tuc UNREADABLE_RELOAD_AFTER s -> tai lai DUNG URL dich 1 lan;
# (3) van khong doc duoc sau UNREADABLE_SHOW_AFTER s -> dua cua so len tren + bao user (co the
# Google dang hien buoc can nguoi); doc lai duoc thi phan loai lai binh thuong (xac minh moi ->
# nang cua so + bao lai).
EVAL_TIMEOUT = 8.0
UNREADABLE_RELOAD_AFTER = 30.0
UNREADABLE_SHOW_AFTER = 60.0
# 1.6.8.2 D12 (GIOI_HAN 13): pywebview 6.2.1 edgechromium.evaluate_js (ca run_js) cho bang semaphore.acquire() KHONG
# gioi han; ExecuteScriptAsync bi huy giua luc dieu huong (vd tai lai CUNG URL khi gui lai y het 1 doan) -> callback
# loi trong ContinueWith -> semaphore khong bao gio nha -> luong doc treo VINH VIEN. Ban 6f chi cho 1 luong treo va
# moi lan doc sau bao "lan doc truoc chua xong" -> trang KHONG BAO GIO doc lai duoc -> het 600 s. Nay: luong doc treo
# qua EVAL_ABANDON_AFTER thi BO (luong daemon, chi ton 1 luong cho), doc lai bang luong moi; bo qua
# EVAL_MAX_ABANDONED lan LIEN TIEP -> GoogleBrowserUnavailableError (app mo lai worker, khong cho 600 s).
EVAL_ABANDON_AFTER = 20.0
EVAL_MAX_ABANDONED = 3


class BrowserReadTimeout(Exception):
    """Doc trang (evaluate_js) qua EVAL_TIMEOUT giay."""


def raise_own_windows(title_part="Google", pid=None, _api=None, focus=True):
    """V168-NEXT-6c: dua cac cua so cap cao (dang hien) CUA TIEN TRINH NAY co tieu de chua
    ``title_part`` len tren cung tren Windows. Khong dong, khong thu nho, khong doi trang, khong
    dung cua so tien trinh khac. Tra dict {found, raised:[{hwnd,title,restored,topmost,flashed,fg}]}."""
    if _api is None:
        if os.name != "nt":
            return {"found": 0, "raised": []}
        from .system_browser import _Win32Api

        _api = _Win32Api()
    pid = os.getpid() if pid is None else int(pid)
    out = {"found": 0, "raised": []}
    for hwnd, cls, title, rect, visible in _api.windows():
        if not visible or not title or title_part not in title:
            continue
        try:
            if int(_api.window_pid(hwnd)) != pid:
                continue
        except Exception:  # noqa: BLE001
            continue
        out["found"] += 1
        r = {"hwnd": int(hwnd), "title": title[:80], "restored": False}
        try:
            if _api.is_iconic(hwnd):
                _api.restore(hwnd)
                r["restored"] = True
            r["topmost"] = bool(_api.topmost_toggle(hwnd))
            r["flashed"] = bool(_api.flash(hwnd))
            r["fg"] = bool(_api.foreground(hwnd)) if focus else False
        except Exception as exc:  # noqa: BLE001
            r["error"] = repr(exc)[:120]
        out["raised"].append(r)
    return out
_BROWSER_WINDOW_TITLE = "Google Translate - Sách Dịch Pro"
_BROWSER_PROFILE_DIRNAME = "google-browser"

# JS chi DOC trang (khong click, khong submit, khong dien form).
# Doc 1 lan: ket qua (neu co) + URL + dau hieu xac minh.
_VERDICT_JS = (
    "(function(){"
    "var el=document.querySelector('div.t0')"
    "||document.querySelector('div.result-container');"
    "var result=null;"
    # FIXT-3 (Google that qua trinh duyet, may user 2026-11-30): innerText gop het
    # xuong dong cua trang /m (white-space binh thuong) -> lo 28 doan tra ve 1 dong
    # -> gop lo luon hong -> moi doan 1 request. Doc nhu VI (textContent: giu xuong
    # dong goc), <br> doi thanh '\n' truoc.
    "if(el){var c=el.cloneNode(true);"
    "var bs=c.querySelectorAll('br');for(var i=0;i<bs.length;i++){"
    "bs[i].parentNode.replaceChild(document.createTextNode('\\n'),bs[i]);}"
    "var t=c.textContent||el.innerText||'';result=t.trim()||null;}"
    "var body=(document.body?document.body.innerText:'')||'';"
    # GWIN G8: chi DOC xem trang co form dong y cookie cua Google khong
    # (consent.google.*) - khong bam, khong submit.
    "var consent=!!document.querySelector('form[action*=\"consent.google.\"]');"
    "return {url:window.location.href,hasResult:!!el,"
    "result:result,body:body.slice(0,2000),consent:consent};})()"
)

# GWIN G8 (2026-11-26): trang DONG Y COOKIE cua Google ("Before you continue to
# Google" / "Trước khi bạn tiếp tục truy cập Google" / "Avant d'accéder à
# Google") - hien voi ho so trinh duyet MOI hoac sau khi xoa cookie. La buoc
# CAN NGUOI (nhu CAPTCHA): app KHONG BAO GIO tu bam Chap nhan/Tu choi thay user;
# hien cua so + bao ngay, job tam cho, trang dich hien lai thi tu dich tiep.
_CONSENT_BODY_MARKERS = (
    "before you continue to google",
    "before you continue to youtube",
    "trước khi bạn tiếp tục truy cập google",
    "trước khi bạn tiếp tục",
    "avant d'accéder à google",
    "avant d’accéder à google",
    "avant de continuer vers google",
    "bevor sie zu google weitergehen",
)


def is_consent_url(url):
    """True neu URL la trang dong y cookie cua Google (consent.google.<tld>)."""
    from urllib.parse import urlparse

    try:
        host = (urlparse(url or "").hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return host.startswith("consent.google.") or host.startswith("consent.youtube.")


def human_step_kind(url):
    """Loai buoc can nguoi cua 1 URL cho: 'consent' (bam Chap nhan / Tu choi
    cookie) hoac 'captcha' (xac minh "toi khong phai robot"). GUI dung de chon
    cau thong bao dung."""
    return "consent" if is_consent_url(url) else "captcha"


def _is_consent_state(state):
    if is_consent_url(state.get("url", "")):
        return True
    if state.get("result") is not None:
        # Trang dich DA co ket qua: chu "Before you continue" co the la chinh
        # ban dich cua sach -> khong bao gio coi la trang dong y.
        return False
    if state.get("consent"):
        return True
    body = str(state.get("body", "") or "").lower().replace("\u2019", "'")
    return any(m.replace("\u2019", "'") in body for m in _CONSENT_BODY_MARKERS)


# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 - modified for SachDich Pro on
# 2026-11-24 (pdf2zh/google_browser.py page_verdict: chi nhan KET QUA CUA DUNG
# cau dang hoi - URL /m va q/sl/tl khop; moi trang thai khac la "dang tai").
def page_verdict(state, params):
    """Accept only the current query's visible result; leave CAPTCHA to the user."""
    from urllib.parse import parse_qs, urlparse

    url = urlparse(state.get("url", "") or "")
    body = str(state.get("body", "") or "").lower()
    if url.hostname in ("www.google.com", "google.com") and url.path.startswith("/sorry/"):
        return "verification", ""
    # GWIN G8: trang dong y cookie -> buoc can nguoi (khong phai "dang tai").
    if _is_consent_state(state):
        return "consent", ""
    if state.get("result") is None and "our systems have detected unusual traffic" in body:
        return "verification", ""
    # SachDich: trang loi mang cua Chromium (mat mang / doi mang) -> cho mang.
    if (url.scheme == "chrome-error") or any(m in body for m in _NETWORK_ERROR_MARKERS):
        if state.get("result") is None:
            return "network", ""
    if url.hostname != "translate.google.com" or url.path != "/m":
        return "loading", ""
    query = parse_qs(url.query, keep_blank_values=True)
    if any(query.get(key) != [params[key]] for key in ("q", "sl", "tl")):
        return "loading", ""
    result = state.get("result")
    if isinstance(result, str) and result.strip():
        return "result", result
    return "loading", ""


def _on_query_page(url, params):
    """Trang hien tai co phai trang dich cua DUNG cau dang hoi khong."""
    from urllib.parse import parse_qs, urlparse

    u = urlparse(url or "")
    if u.hostname != "translate.google.com" or u.path != "/m":
        return False
    query = parse_qs(u.query, keep_blank_values=True)
    return all(query.get(key) == [params[key]] for key in ("q", "sl", "tl"))


_NETWORK_ERROR_MARKERS = (
    "err_internet_disconnected",
    "err_name_not_resolved",
    "err_network_changed",
    "err_connection_reset",
    "err_connection_timed_out",
    "err_address_unreachable",
    "err_proxy_connection_failed",
)
# Mat mang (fix45, lich cua VI OutageBackoff - pdf2zh/translator.py:120-122):
# giu NGUYEN cua so + tab, tai lai CUNG URL, nghi 5 -> 10 -> 20 -> 40 -> 60 s
# giua cac lan tai, kien nhan toi da 120 s roi raise GoogleNetworkError (cua
# so van mo). Khi lop ngoai (google_batch.call_through_outage) dang dieu
# khien lich cho CHUNG cho moi doan (co bao trang thai cho user), trang chi
# XAC NHAN mat mang NETWORK_CONFIRM_WAIT giay roi tra ve cho lop ngoai.
NETWORK_RETRY_EVERY = 5.0  # = OutageBackoff.FIRST_PAUSE
NETWORK_RETRY_LONGEST = 60.0  # = OutageBackoff.LONGEST_PAUSE
NETWORK_MAX_WAIT = 120.0  # = OutageBackoff.PATIENCE
NETWORK_CONFIRM_WAIT = 10.0


def _outage_controlled():
    try:
        from .google_batch import outage_controlled

        return outage_controlled()
    except Exception:  # noqa: BLE001
        return False


class GoogleBrowserUnavailableError(RuntimeError):
    """Khong mo duoc backend trinh duyet (thieu pywebview hoac WebView2).

    Caller phai fallback ve duong requests cu + dialog xac minh he
    thong - khong duoc de loi nay lam hong ca dot dich.
    """


class GoogleNetworkError(RuntimeError):
    """Trang Google trong trinh duyet bao mat mang (ERR_INTERNET_DISCONNECTED...)
    lien tuc ``waited`` giay. La MAT MANG tam thoi (OutageBackoff cho roi thu
    lai CUNG doan), KHONG phai trinh duyet hong (khong dong/khong doi cua so,
    khong danh dau backend hong) va KHONG phai bi chan (khong cooldown)."""

    def __init__(self, message="", waited=0.0):
        super().__init__(message or "Mất mạng - cửa sổ Google Dịch vẫn mở, sẽ dịch tiếp khi có mạng")
        self.waited = float(waited or 0.0)


class GoogleBrowserTimeoutError(RuntimeError):
    """Het thoi gian cho (mac dinh 600s) ma user chua xac minh xong
    hoac trang van khong tra ket qua."""


# realfix B (realpc D10/D1, 2026-11-25): TAT HAN duong trinh duyet Google cho
# CA tien trinh nay - khong worker WebView2, khong Chrome/Edge that, khong cua
# so nao. Khac _BROWSER_WORKER_BROKEN / _SYSTEM_BROWSER_BROKEN (translator):
# co nay KHONG BAO GIO bi reset_browser_backends()/reset_batch_flags() xoa.
# Truoc day e2e selftest dat _BROWSER_WORKER_BROKEN=True roi goi
# reset_batch_flags() -> co bi xoa -> exe mo cua so WebView2 len google.com/
# sorry tren may user va cho im lang. Dung boi: --e2e-selftest (exe), bo test
# (tests/_no_browser.py), hoac bien moi truong SACHDICH_NO_BROWSER=1.
NO_BROWSER_ENV = "SACHDICH_NO_BROWSER"
_BROWSER_DISABLED = {"on": False, "reason": ""}


def disable_browser(reason="tự kiểm / chế độ không mở cửa sổ"):
    """Tat duong trinh duyet Google cho phan con lai cua tien trinh."""
    _BROWSER_DISABLED["on"] = True
    _BROWSER_DISABLED["reason"] = str(reason or "")
    os.environ[NO_BROWSER_ENV] = "1"
    return True


def browser_disabled():
    return bool(_BROWSER_DISABLED["on"]) or os.environ.get(NO_BROWSER_ENV, "").strip() == "1"


def browser_disabled_reason():
    return _BROWSER_DISABLED["reason"] or f"{NO_BROWSER_ENV}=1"


def _browser_disabled_error():
    return GoogleBrowserUnavailableError(
        f"Đường trình duyệt Google đã tắt trong phiên này ({browser_disabled_reason()})"
    )


def build_google_browser_url(text, src, dst):
    """URL dich 1 doan qua translate.google.com/m.

    Cung endpoint + tham so nhu ``translator.build_google_verification_url``
    (khong import tu translator de tranh import vong - translator se
    import module nay o consolidation).
    """
    params = {"sl": src if src != "auto" else "auto", "tl": dst, "q": text}
    return GOOGLE_TRANSLATE_URL + "?" + urlencode(params)


def is_browser_backend_available():
    """Kiem tra nhanh pywebview co import duoc khong.

    Chi chung minh duoc pywebview co mat; WebView2 co tren may Windows
    hay khong chi biet chac khi ``start_loop()`` chay that (luc do
    raise GoogleBrowserUnavailableError neu thieu). Tra ve (bool, ly do).
    """
    try:
        import webview  # noqa: F401

        return True, ""
    except Exception as exc:  # noqa
        return False, f"pywebview chua duoc cai dat ({exc})"


class WebViewDriver:
    """Giao dien toi thieu ma GoogleBrowserSession can o 1 backend webview.

    Class that de test co the inject FakeWebViewDriver; backend that la
    PyWebViewDriver ben duoi. ``requires_main_thread_loop=True`` nghia la
    backend nay chi chay duoc khi ``start_loop()`` goi tu main thread
    (pywebview bat buoc); driver gia trong test dat False.
    """

    requires_main_thread_loop = False

    def create(self, title, url):
        raise NotImplementedError

    def start_loop(self, on_ready=None):
        """Chay GUI loop. BLOCK cho den khi cua so cuoi bi destroy.
        ``on_ready`` (neu co) chay trong luong rieng sau khi loop khoi
        dong - do la noi goi translate()/pump lenh."""
        raise NotImplementedError

    def load_url(self, url):
        raise NotImplementedError

    def evaluate_js(self, script):
        raise NotImplementedError

    def current_url(self):
        raise NotImplementedError

    def show(self):
        raise NotImplementedError

    def hide(self):
        raise NotImplementedError

    def destroy(self):
        raise NotImplementedError

    def is_alive(self):
        raise NotImplementedError


class PyWebViewDriver(WebViewDriver):
    """Backend that bang pywebview + WebView2 (edgechromium).

    - ``private_mode=False`` + ``storage_path`` rieng: cookie xac minh
      duoc giu lai giua cac doan dich va giua cac lan chay.
    - ``start_loop()`` PHAI goi tu main thread (pywebview 6.2.1 bat
      buoc, kiem chung live) - goi tu thread khac raise
      GoogleBrowserUnavailableError ngay, khong treo.
    - Neu WebView2 khong co tren may, ``start()`` raise WebViewException
      -> doi thanh GoogleBrowserUnavailableError.
    """

    requires_main_thread_loop = True

    def __init__(self, storage_path=None):
        self.storage_path = storage_path or os.path.join(config.BASE_DIR, _BROWSER_PROFILE_DIRNAME)
        self.window = None
        self._webview = None
        self._destroyed = False

    def create(self, title, url):
        try:
            import webview
        except Exception as exc:  # noqa
            raise GoogleBrowserUnavailableError(
                f"Khong mo duoc trinh duyet: pywebview chua duoc cai dat ({exc})"
            ) from exc
        self._webview = webview
        self._title = title
        self.window = webview.create_window(title, url, hidden=True, width=1000, height=700)
        # GWIN: biet ngay khi USER tu dong cua so (nut X) -> lan dich dang
        # cho dung trong <= 2 s (is_open), worker thoat, app mo lai khi can.
        self._user_closed = False
        try:
            self.window.events.closed += self._on_closed
        except Exception:  # noqa: BLE001 - pywebview cu khong co events
            pass

    def _on_closed(self, *args, **kwargs):
        self._user_closed = True

    def start_loop(self, on_ready=None):
        if self.window is None:
            raise GoogleBrowserUnavailableError("Chua tao cua so webview (create)")
        try:
            self._webview.start(
                func=on_ready,
                gui="edgechromium",
                private_mode=False,
                storage_path=self.storage_path,
            )
        except Exception as exc:  # noqa
            raise GoogleBrowserUnavailableError(
                f"Khong khoi dong duoc trinh duyet WebView2: {exc}"
            ) from exc

    def load_url(self, url):
        self.window.load_url(url)

    def evaluate_js(self, script, timeout=None):
        """V168-NEXT-6f: doc trang co gioi han rieng. pywebview 6.2.1 cho su kien
        _pywebviewready toi 20 s moi lan va ExecuteScriptAsync co the khong bao gio xong ->
        chay trong luong phu; qua han -> BrowserReadTimeout. Lan doc cu con treo thi KHONG
        mo them luong (bao qua han ngay) - toi da 1 luong treo."""
        limit = EVAL_TIMEOUT if timeout is None else float(timeout)
        pending = getattr(self, "_eval_pending", None)
        if pending is not None and pending.is_alive():
            pending.join(min(limit, 1.0))
            if pending.is_alive():
                age = time.monotonic() - float(getattr(self, "_eval_started", 0.0) or 0.0)
                if age < EVAL_ABANDON_AFTER:
                    raise BrowserReadTimeout("lan doc trang truoc van chua xong")
                # 1.6.8.2 D12: luong doc treo vinh vien (callback WebView2 bi mat) -> bo, doc bang luong moi
                self._eval_abandoned = int(getattr(self, "_eval_abandoned", 0) or 0) + 1
                self._eval_pending = None
                log_event("WARNING", "E-VERIFY-03",
                          "Lần đọc trang Google bị treo - bỏ lần đọc đó, đọc lại",
                          {"stuck_s": round(age, 1), "abandoned": self._eval_abandoned})
                if self._eval_abandoned > EVAL_MAX_ABANDONED:
                    raise GoogleBrowserUnavailableError(
                        "Cua so Google khong doc duoc nua (nhieu lan doc trang bi treo) - mo lai cua so")
        box = {}

        def _run():
            try:
                box["v"] = self._read_page(script)
            except BaseException as exc:  # noqa: BLE001
                box["e"] = exc

        t = threading.Thread(target=_run, name="gb-eval", daemon=True)
        self._eval_pending = t
        self._eval_started = time.monotonic()
        t.start()
        t.join(limit)
        if t.is_alive():
            raise BrowserReadTimeout(f"doc trang qua {limit:.0f} s")
        self._eval_pending = None
        self._eval_abandoned = 0  # 1.6.8.2 D12: dem so lan bo LIEN TIEP
        if "e" in box:
            raise box["e"]
        return box.get("v")

    def _read_page(self, script):
        """V168-NEXT-6f (live 06/12 07:44-08:00, PC): sau khi user tick xac minh, cua so hien
        DUNG ban dich (PrintWindow next6f/cap/cap0.png) nhung window.evaluate_js cua pywebview
        6.2.1 cho su kien _pywebviewready (cau noi JS cua pywebview) - su kien nay KHONG BAO GIO
        duoc dat lai tren trang dich sau chuoi chuyen huong sorry->translate -> moi lan doc treo
        20 s roi loi -> app tuong Google khong tra loi, het 600 s, ghi 'bi chan'. Doc bang
        window.run_js (chi cho before_load, KHONG can cau noi pywebview): bieu thuc duoc boc
        JSON.stringify(...) va ta tu giai JSON. Khong co run_js (pywebview cu) -> evaluate_js."""
        run_js = getattr(self.window, "run_js", None)
        if run_js is not None:
            raw = run_js("JSON.stringify(" + script + ")")
            if raw is None:
                return None
            if isinstance(raw, str):
                return json.loads(raw)
            return raw
        return self.window.evaluate_js(script)

    def current_url(self):
        try:
            return self.window.get_current_url() or ""
        except Exception:
            return ""

    def show(self):
        self.window.show()

    def raise_to_front(self, focus=True):
        """V168-NEXT-6c: khoi phuc (neu thu nho) + dua cua so len tren cung + nhap nhay."""
        try:
            self.window.restore()
        except Exception:  # noqa: BLE001 - pywebview cu / chua thu nho
            pass
        return raise_own_windows(title_part=getattr(self, "_title", None) or "Google", focus=focus)

    def hide(self):
        # fix45 (user 07:22): cua so Google cua app KHONG an giua cac lan
        # dich - mo mai den khi user tu dong.
        return None

    def destroy(self):
        if self._destroyed:
            return
        self._destroyed = True
        try:
            self.window.destroy()
        except Exception:
            pass

    def is_alive(self):
        return not self._destroyed and self.window is not None

    def is_open(self):
        return self.is_alive() and not getattr(self, "_user_closed", False)


class GoogleBrowserSession:
    """1 phien dich qua trinh duyet (1 cua so, tai su dung cho moi doan).

    Cach dung:
    - Worker tien trinh rieng: ``start()`` (tao cua so an) roi
      ``run(on_ready=pump)`` tren main thread; pump goi ``translate()``
      trong luong cua no. Xem ``_worker_main``.
    - One-shot tren main thread: ``translate_via_browser()``.
    - Test: inject driver gia (``requires_main_thread_loop=False``)
      thi ``start()`` xong dich duoc ngay, khong can ``run()``.

    Luong dich 1 doan (``translate``):
    1. ``load_url`` toi translate.google.com/m voi text can dich.
    2. Poll ``_VERDICT_JS`` moi ``poll_interval``: co div ket qua thi
       tra ve ban dich, an cua so neu dang hien.
    3. Khong co ket qua + URL la /sorry/ hoac body co marker CAPTCHA
       thi day la trang xac minh: HIEN cua so, goi ``on_verification_needed``
       (neu co; tra ve False nghia la user chon 'De sau' -> raise
       VerificationDeferredError), roi TIEP TUC POLL cung session cho
       den khi ket qua xuat hien - khong reload, khong request moi.
    4. Het ``timeout`` ma chua co ket qua -> raise
       GoogleBrowserTimeoutError. Khong co ket qua + khong co marker
       qua ``_NO_RESULT_GRACE`` giay -> raise RuntimeError (trang rong).
    """

    def __init__(
        self,
        driver=None,
        storage_path=None,
        on_verification_needed=None,
        timeout=DEFAULT_TIMEOUT,
        poll_interval=_DEFAULT_POLL_INTERVAL,
        time_func=None,
        sleep_func=None,
        cancel_check=None,
    ):
        self.driver = driver or PyWebViewDriver(storage_path=storage_path)
        self.on_verification_needed = on_verification_needed
        self.timeout = float(timeout)
        self.poll_interval = float(poll_interval)
        self._now = time_func or time.time
        self._sleep = sleep_func or time.sleep
        # Ham tra True khi user bam 'De sau' (worker nhan lenh cancel):
        # vong poll se dung lai voi VerificationDeferredError thay vi
        # cho het timeout 600s. Mac dinh None = khong huy duoc.
        self._cancel_check = cancel_check
        self._started = False
        self._loop_started = False
        self._verified_shown = False
        self._last_raise = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def start(self):
        """Tao cua so an. Raise GoogleBrowserUnavailableError neu thieu
        pywebview. Chua chay GUI loop - goi ``run()`` sau."""
        if self._started:
            return True
        self.driver.create(_BROWSER_WINDOW_TITLE, "about:blank")
        self._started = True
        return True

    def run(self, on_ready=None):
        """Chay GUI loop tren thread goi (PHAI la main thread doi voi
        driver that). BLOCK cho den khi cua so bi destroy. ``on_ready``
        chay trong luong rieng sau khi loop khoi dong."""
        self._loop_started = True
        try:
            self.driver.start_loop(on_ready=on_ready)
        finally:
            self._loop_started = False

    def close(self):
        """Dong cua so (best-effort, khong bao gio raise). Loop cua
        pywebview ket thuc khi cua so cuoi bi destroy."""
        try:
            self.driver.destroy()
        except Exception:
            pass
        self._started = False

    def translate(self, text, src, dst, timeout=None, network_wait=None):
        """Dich 1 doan qua trinh duyet. Tra ve ban dich (str da strip).

        ``network_wait``: so giay toi da cho trang het loi mang (mac dinh:
        NETWORK_CONFIRM_WAIT khi lop OutageBackoff ngoai dang dieu khien,
        NETWORK_MAX_WAIT neu goi truc tiep).

        ``timeout``: tong thoi gian cho cho doan nay (mac dinh
        self.timeout = 600s, bao gom ca thoi gian user xac minh).
        Yeu cau loop dang chay (doi voi driver that); neu chua thi
        raise GoogleBrowserUnavailableError thay vi treo.
        """
        if not self._started:
            self.start()
        if self.driver.requires_main_thread_loop and not self._loop_started:
            raise GoogleBrowserUnavailableError(
                "GUI loop cua trinh duyet chua chay - phai goi run() tren "
                "main thread (xem _worker_main) truoc khi dich"
            )
        if not (text or "").strip():
            return text
        budget = float(timeout) if timeout is not None else self.timeout
        deadline = self._now() + budget
        settle_deadline = self._now() + _NO_RESULT_GRACE
        self._verified_shown = False
        url_q = build_google_browser_url(text, src, dst)
        params = {"sl": src if src != "auto" else "auto", "tl": dst, "q": text}
        self.driver.load_url(url_q)
        net_since = None
        net_retry_at = 0.0
        net_pause = NETWORK_RETRY_EVERY
        if network_wait is None:
            network_wait = NETWORK_CONFIRM_WAIT if _outage_controlled() else NETWORK_MAX_WAIT
        network_wait = float(network_wait)
        open_check_at = self._now() + 2.0
        human_step = False
        self._consent_logged = False
        unread_since = None
        unread_reloaded = False
        unread_shown = False
        while True:
            # User bam 'De sau' o GUI (worker nhan lenh cancel): dung
            # ngay, khong cho het timeout - kiem tra dau moi vong poll.
            if self._cancel_check is not None and self._cancel_check():
                self._hide_best_effort()
                raise VerificationDeferredError()
            if self._now() >= deadline:
                self._hide_best_effort()
                raise GoogleBrowserTimeoutError(
                    f"Het thoi gian cho Google ({int(budget)}s) - chua xac minh xong "
                    "hoac trang khong tra ket qua"
                )
            verdict = self._poll_once()
            if verdict is None or self._now() >= open_check_at:
                # fix45: user tu dong tab/cua so Google -> bao ngay (khong
                # treo 600 s); Translator mo lai lan can Google tiep theo.
                open_check_at = self._now() + 2.0
                is_open = getattr(self.driver, "is_open", None)
                if is_open is not None:
                    try:
                        still = is_open()
                    except Exception:
                        still = True
                    if not still:
                        raise GoogleBrowserUnavailableError("Cửa sổ Google Dịch đã bị đóng")
            if verdict is None:
                # V168-NEXT-6f: trang khong doc duoc -> khong cho mu 600 s.
                now = self._now()
                if unread_since is None:
                    unread_since = now
                gone = now - unread_since
                if gone >= UNREADABLE_RELOAD_AFTER and not unread_reloaded:
                    unread_reloaded = True
                    log_event(
                        "WARNING",
                        "E-VERIFY-03",
                        "Không đọc được trang Google trong cửa sổ - tải lại trang dịch",
                        {"waited": round(gone, 1)},
                    )
                    try:
                        self.driver.load_url(url_q)
                    except GoogleBrowserUnavailableError:
                        raise
                    except Exception:  # noqa: BLE001
                        pass
                elif gone >= UNREADABLE_SHOW_AFTER and not unread_shown:
                    unread_shown = True
                    log_event(
                        "WARNING",
                        "E-VERIFY-03",
                        "Vẫn không đọc được trang Google - đưa cửa sổ lên để bạn xem "
                        "(Google có thể đang cần bạn xác minh/bấm)",
                        {"waited": round(gone, 1)},
                    )
                    self._verified_shown = False
                    self._handle_verification("")
                    human_step = True
                elif unread_shown:
                    # van cho: nang lai dinh ky, khong cuop ban phim
                    self._handle_verification("")
                self._sleep(self.poll_interval)
                continue
            unread_since = None
            unread_reloaded = False
            unread_shown = False
            url = verdict.get("url") or ""
            body = (verdict.get("body") or "").lower()
            kind, result = page_verdict(verdict, params)
            if kind == "result":
                self._hide_best_effort()
                return result.strip()
            if kind == "consent" or kind == "verification" or (
                kind != "network" and self._is_verification_page(url, body)
            ):
                if kind == "consent" and not self._consent_logged:
                    self._consent_logged = True
                    log_event(
                        "WARNING",
                        "E-VERIFY-02",
                        "Google cần bạn bấm Chấp nhận hoặc Từ chối trong cửa sổ Google Dịch",
                        {"url": url[:120]},
                    )
                self._handle_verification(url)
                human_step = True
                self._sleep(self.poll_interval)
                continue
            if human_step:
                # GWIN G8: user vua xong buoc can nguoi (dong y cookie /
                # CAPTCHA) ma trang KHONG tu ve dung cau dang hoi -> tai lai
                # DUNG URL dich 1 lan (khong bam gi tren trang) va cho lai tu
                # dau; trang dich hien lai thi tu dich tiep.
                human_step = False
                self._verified_shown = False
                settle_deadline = self._now() + _NO_RESULT_GRACE
                if kind == "loading" and not _on_query_page(url, params):
                    try:
                        self.driver.load_url(url_q)
                    except GoogleBrowserUnavailableError:
                        raise
                    except Exception:
                        pass
                    self._sleep(self.poll_interval)
                    continue
            if kind == "network":
                now = self._now()
                if net_since is None:
                    net_since = now
                    log_event("WARNING", "E-NET-01", "Mất mạng - cửa sổ Google vẫn mở, chờ mạng", {})
                if now - net_since >= network_wait:
                    raise GoogleNetworkError(waited=now - net_since)
                if now >= net_retry_at:
                    net_retry_at = now + net_pause
                    net_pause = min(net_pause * 2, NETWORK_RETRY_LONGEST)
                    try:
                        self.driver.load_url(url_q)
                    except GoogleBrowserUnavailableError:
                        raise
                    except Exception:
                        pass
                settle_deadline = max(settle_deadline, now + _NO_RESULT_GRACE)
                self._sleep(self.poll_interval)
                continue
            net_since = None
            net_pause = NETWORK_RETRY_EVERY
            if self._now() >= settle_deadline:
                self._hide_best_effort()
                raise RuntimeError("Google khong tra ve ket qua dich")
            self._sleep(self.poll_interval)

    def page_kind(self):
        """1.6.8 muc 0 (LIVE-1 2026-12-05): trang thai cua so KHONG can biet cau
        dang hoi: 'verification' | 'consent' | 'network' | 'result' | 'loading' |
        'unknown'. Chi doc (1 lan evaluate_js), khong tai, khong bam.
        Ban cu goi page_verdict(v, {}) -> KeyError o trang dich that -> luon
        'unknown' -> app khong bao gio dich tiep som sau khi user tich."""
        try:
            v = self._poll_once()
        except GoogleBrowserUnavailableError:
            return "unknown"
        if v is None:
            return "unknown"
        url = v.get("url") or ""
        body = (v.get("body") or "").lower()
        try:
            from urllib.parse import urlparse

            u = urlparse(url)
        except Exception:  # noqa: BLE001
            return "unknown"
        if u.hostname in ("www.google.com", "google.com") and (u.path or "").startswith("/sorry/"):
            return "verification"
        if _is_consent_state(v):
            return "consent"
        res = v.get("result")
        if not (isinstance(res, str) and res.strip()):
            if u.scheme == "chrome-error" or any(m in body for m in _NETWORK_ERROR_MARKERS):
                return "network"
            if self._is_verification_page(url, body):
                return "verification"
        if u.hostname == "translate.google.com" and isinstance(res, str) and res.strip():
            return "result"
        return "loading"

    def _poll_once(self):
        try:
            data = self.driver.evaluate_js(_VERDICT_JS)
        except GoogleBrowserUnavailableError:
            raise  # 1.6.8.2 D12: cua so khong doc duoc nua -> bao ngay (khong cho mu 600 s)
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        return data

    @staticmethod
    def _is_verification_page(url, body_lower):
        try:
            from urllib.parse import urlparse

            path = urlparse(url or "").path or ""
        except Exception:
            path = ""
        if path.startswith("/sorry/"):
            return True
        return any(marker in body_lower for marker in _CAPTCHA_MARKERS)

    def _raise_driver(self, focus=True):
        """V168-NEXT-6c: dua cua so Google len tren cung (driver co raise_to_front)."""
        self._last_raise = self._now()
        fn = getattr(self.driver, "raise_to_front", None)
        if fn is None:
            return None
        try:
            return fn(focus=focus)
        except TypeError:
            return fn()
        except Exception:  # noqa: BLE001
            return None

    def _handle_verification(self, url):
        if self._verified_shown:
            # V168-NEXT-6c: van dang cho user -> nang lai + nhap nhay dinh ky.
            if self._last_raise is None or self._now() - self._last_raise >= VERIFY_RERAISE_EVERY:
                # nang lai KHONG cuop ban phim (user co the dang go o cua so khac): len tren + nhap nhay
                self._raise_driver(focus=False)
            return
        if not self._verified_shown:
            try:
                self.driver.show()
            except Exception:
                pass
            self._raise_driver()
            self._verified_shown = True
            if self.on_verification_needed is not None:
                try:
                    keep_waiting = self.on_verification_needed(url)
                except Exception:
                    keep_waiting = True
                if keep_waiting is False:
                    self._hide_best_effort()
                    raise VerificationDeferredError()

    def _hide_best_effort(self):
        try:
            self.driver.hide()
        except Exception:
            pass


def translate_via_browser(
    text,
    src,
    dst,
    on_verification_needed=None,
    timeout=DEFAULT_TIMEOUT,
    driver=None,
    storage_path=None,
    poll_interval=_DEFAULT_POLL_INTERVAL,
):
    """Dich 1 doan qua trinh duyet (one-shot, PHAI goi tu main thread).

    Mo session, chay GUI loop bang ``webview.start(func=...)`` - viec
    dich chay trong luong do func khoi tao, dich xong thi destroy cua
    so de loop ket thuc roi tra ket qua. Raise
    GoogleBrowserUnavailableError neu thieu pywebview/WebView2 (caller
    fallback ve requests), VerificationDeferredError neu user chon de
    sau, GoogleBrowserTimeoutError neu het thoi gian cho.
    """
    session = GoogleBrowserSession(
        driver=driver,
        storage_path=storage_path,
        on_verification_needed=on_verification_needed,
        timeout=timeout,
        poll_interval=poll_interval,
    )
    session.start()
    outcome = {}

    def _do():
        try:
            outcome["result"] = session.translate(text, src, dst, timeout=timeout)
        except Exception as exc:  # noqa
            outcome["error"] = exc
        finally:
            session.close()

    session.run(on_ready=_do)
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("result")


# ------------------------------------------------------------------ worker
# Tien trinh rieng: parent spawn `python -m app.google_browser` (hoac exe
# dong lanh goi lai chinh no voi co --google-browser-worker o consolidation)
# roi noi qua 1 kenh (named pipe co xac thuc tu v1.6.6, hoac stdin/stdout
# cu) theo giao thuc JSON-lines. Tien trinh worker
# giu main thread cho webview.start() (dung tai lieu pywebview), pump doc
# lenh stdin chay trong luong do webview.start(func=...) khoi tao.
#   -> {"cmd": "ping"}                        <- {"status": "ok", "result": "pong"}
#   -> {"cmd": "translate", "text": "..", "src": "en", "dst": "vi", "timeout": 600}
#      <- {"status": "ok", "result": ".."} | {"status": "deferred"} |
#         {"status": "timeout", "error": ".."} | {"status": "error", "error": ".."}
#      (giua luc cho xac minh, worker co the gui them 1 dong thong bao
#       {"status": "verifying", "url": "..."} de parent hien thong bao
#       nhe cho user - khong phai ket qua cua lenh translate)
#   -> {"cmd": "cancel"}                      <- (khong tra loi) - translate
#      dang chay se dung lai voi {"status": "deferred"}; khong tra 'ok'
#      rieng vi se roi vao hang doi response cua client va bi nham la
#      ket qua cua lenh translate ke tiep.
#   -> {"cmd": "close"}                       <- {"status": "ok"} (roi thoat)


def _utf8_stream(stream):
    """Ep luong stdin/stdout cua worker ve UTF-8. Python tren Windows mac
    dinh dung bang ma he thong (cp1252) cho pipe, trong khi client
    (GoogleBrowserWorker) gui/doc UTF-8 -> chu co dau bi hong hoac loi
    UnicodeEncodeError. Luong khong ho tro reconfigure thi giu nguyen."""
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    return stream


# ------------------------------------------------------------ trace (v1.6.6)
# Nhat ky tung buoc cua worker/client, CHI bat khi dat bien moi truong
# SACHDICH_WORKER_TRACE=<duong dan file>. Sinh ra sau CI run #31/#38:
# worker exe dang cua so thoat 0 ma khong tra JSON nao, va log CI khong
# cho biet no da di toi buoc nao. Co file trace thi moi lan hong sau nay
# tu giai thich: worker co khoi dong khong, dung kenh nao, doc duoc bao
# nhieu byte, da ghi tra loi chua, thoat ma gi. Khong bao gio ghi khoa
# xac thuc hay noi dung can dich (chi do dai).
TRACE_ENV = "SACHDICH_WORKER_TRACE"
# Khoa xac thuc kenh noi bo (hex), client dat cho rieng tien trinh con.
CHANNEL_KEY_ENV = "SACHDICH_WORKER_KEY"
_CHANNEL_ARG = "--channel"


def _trace(role, stage, **info):
    path = os.environ.get(TRACE_ENV)
    if not path:
        return
    try:
        line = json.dumps(
            {
                "t": round(time.time(), 3),
                "pid": os.getpid(),
                "role": role,
                "stage": stage,
                **info,
            },
            ensure_ascii=True,
            default=str,
        )
        data = (line + "\n").encode("ascii", "replace")
        if os.name == "nt" and _win_atomic_append(path, data):
            return
        with open(path, "ab") as f:
            f.write(data)
    except Exception:
        pass


def _win_atomic_append(path, data):
    """R2 (realpc2 K3: JSONDecodeError khi doc trace fix38): client + worker
    (2 TIEN TRINH) cung ghi 1 file trace. Che do "a" cua CRT Windows la
    lseek(END) roi WriteFile - KHONG nguyen tu giua cac tien trinh -> 2 dong
    ghi de len nhau, con lai manh dong -> trace hong. Handle CHI co
    FILE_APPEND_DATA (khong FILE_WRITE_DATA) -> he dieu hanh tu ghi vao cuoi
    file mot cach nguyen tu (tai lieu CreateFileW). False -> dung cach cu."""
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                                  ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        FILE_APPEND_DATA, SHARE_ALL, OPEN_ALWAYS, NORMAL = 0x0004, 0x7, 4, 0x80
        h = k32.CreateFileW(str(path), FILE_APPEND_DATA, SHARE_ALL, None, OPEN_ALWAYS, NORMAL, None)
        if not h or h == wintypes.HANDLE(-1).value:
            return False
        try:
            n = wintypes.DWORD(0)
            ok = k32.WriteFile(h, data, len(data), ctypes.byref(n), None)
            return bool(ok) and n.value == len(data)
        finally:
            k32.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return False


def _win_handle_kind(code):
    """Loai handle chuan Win32 (-10 stdin, -11 stdout) cho trace: 'pipe',
    'file', 'char', 'unknown', 'none'. Ngoai Windows -> 'n/a'."""
    if os.name != "nt":
        return "n/a"
    try:
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetStdHandle.restype = ctypes.c_void_p
        k32.GetFileType.argtypes = [ctypes.c_void_p]
        h = k32.GetStdHandle(code)
        if not h or h == ctypes.c_void_p(-1).value:
            return "none"
        kind = k32.GetFileType(h)
        return {1: "file", 2: "char", 3: "pipe"}.get(kind, f"unknown({kind})")
    except Exception as exc:  # noqa
        return f"err({type(exc).__name__})"


def _stream_desc(stream):
    if stream is None:
        return "None"
    try:
        fd = stream.fileno()
    except Exception:
        fd = "?"
    return f"{type(stream).__name__}(fd={fd})"


def _win_std_stream(which):
    """Mo lai stdin/stdout tu handle Windows ke thua.

    Exe dong goi dang cua so (PyInstaller console=False) dat sys.stdin /
    sys.stdout = None du parent da noi pipe vao -> worker im lang, client
    tuong worker chet (CI run #31: exit 0, stdout rong). Handle pipe van
    duoc ke thua o tang Win32, nen mo lai bang GetStdHandle +
    msvcrt.open_osfhandle. Khong phai Windows / khong co handle -> None.

    Chi con dung cho kenh stdio CU (tuong thich nguoc). App that tu
    v1.6.6 noi qua kenh rieng (_ConnChannel) - khong phu thuoc handle
    chuan cua exe cua so nua (xem GoogleBrowserWorker).
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        import msvcrt

        code = -10 if which == "stdin" else -11  # STD_INPUT / STD_OUTPUT_HANDLE
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetStdHandle.restype = ctypes.c_void_p
        h = k32.GetStdHandle(code)
        if not h or h == ctypes.c_void_p(-1).value:
            return None
        fd = msvcrt.open_osfhandle(h, os.O_RDONLY if which == "stdin" else os.O_WRONLY)
        mode = "r" if which == "stdin" else "w"
        return open(fd, mode, encoding="utf-8", errors="replace", buffering=1, closefd=False)
    except Exception:
        return None


def _worker_streams(stdin=None, stdout=None):
    """stdin/stdout UTF-8 cho worker, ke ca khi sys.stdin/stdout = None."""
    if stdin is None:
        stdin = sys.stdin if sys.stdin is not None else _win_std_stream("stdin")
        if stdin is not None:
            stdin = _utf8_stream(stdin)
    if stdout is None:
        stdout = sys.stdout if sys.stdout is not None else _win_std_stream("stdout")
        if stdout is not None:
            stdout = _utf8_stream(stdout)
    return stdin, stdout


class _StreamChannel:
    """Kenh JSON-lines qua 2 luong van ban (stdin/stdout - kenh CU)."""

    name = "stdio"

    def __init__(self, inp, out):
        self._in = inp
        self._out = out

    def lines(self):
        yield from self._in

    def send(self, line):
        self._out.write(line + "\n")
        self._out.flush()

    def close(self):
        pass


class _ConnChannel:
    """Kenh JSON-lines qua multiprocessing.connection (named pipe
    ``\\\\.\\pipe\\...`` tren Windows, Unix socket tren Linux), co xac
    thuc HMAC bang khoa ngau nhien 32 byte.

    Vi sao (CI run #31 va #38): exe dang cua so (console=False) noi qua
    handle chuan stdin/stdout - duoc ke thua hay khong, Python co tao
    sys.stdout hay khong, thu vien nao thay sys.stdout - la chuoi gia
    dinh mong manh; ca 2 lan worker deu thoat 0 ma client khong nhan
    duoc dong nao. Kenh nay KHONG dung handle chuan: client tao diem
    noi co ten ngau nhien, truyen ten qua doi so dong lenh, worker tu
    noi toi. Cung la co che ma multiprocessing cua Python dung (da duoc
    kiem chung rong rai trong exe PyInstaller dang cua so). Moi tin la 1
    dong JSON ASCII gui nguyen khoi (send_bytes) - khong co bo dem,
    khong co bang ma.
    """

    name = "conn"

    def __init__(self, conn):
        self._conn = conn
        self._send_lock = threading.Lock()

    def lines(self):
        while True:
            try:
                data = self._conn.recv_bytes()
            except (EOFError, OSError):
                return
            yield data.decode("ascii", "replace")

    def send(self, line):
        with self._send_lock:
            self._conn.send_bytes(line.encode("ascii", "replace"))

    def close(self):
        # GWIN: dong 1 socket trong khi luong khac dang recv() KHONG danh thuc
        # recv va dau kia khong thay EOF cho toi khi tien trinh thoat ->
        # shutdown() truoc (POSIX) de worker biet ngay app da ngat ket noi.
        if os.name != "nt":
            try:
                import socket as _socket

                fd = self._conn.fileno()
                s = _socket.socket(fileno=os.dup(fd))
                try:
                    s.shutdown(_socket.SHUT_RDWR)
                finally:
                    s.close()
            except Exception:
                pass
        try:
            self._conn.close()
        except Exception:
            pass


def _parse_channel_arg(argv):
    """Tim ``--channel conn:<family>:<address>`` (hoac ``--channel=...``)
    trong argv. Tra ve chuoi spec hoac None (kenh stdio cu)."""
    argv = list(argv or [])
    for i, a in enumerate(argv):
        if a == _CHANNEL_ARG and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(_CHANNEL_ARG + "="):
            return a[len(_CHANNEL_ARG) + 1 :]
    return None


def _connect_channel(spec):
    """Noi toi diem noi client da mo. Raise neu spec sai / khong noi duoc
    / sai khoa (AuthenticationError)."""
    from multiprocessing.connection import Client

    kind, _, rest = (spec or "").partition(":")
    family, _, address = rest.partition(":")
    if kind != "conn" or family not in ("AF_PIPE", "AF_UNIX") or not address:
        raise ValueError(f"channel spec sai: {spec!r}")
    key_hex = os.environ.get(CHANNEL_KEY_ENV) or ""
    key = bytes.fromhex(key_hex) if key_hex else None
    if not key:
        raise ValueError("thieu khoa kenh worker")
    return _ConnChannel(Client(address, family=family, authkey=key))


# ------------------------------------------------------ GWIN: cua so o mai
# User 2026-11-24 07:22: cua so Google Dich phai o "mai mai" toi khi user tu
# dong bang tay - app KHONG BAO GIO dong no, ke ca khi THOAT APP; mo lai app thi
# GAN LAI. Truoc GWIN, che do "Cua so rieng cua phan mem" (worker WebView2) bi
# dong khi thoat app vi (1) gui.destroy -> close_browser_worker ->
# GoogleBrowserWorker.close() gui 'close' roi terminate/kill, va (2) du khong
# kill, kenh noi bo dong (app thoat) -> _read_commands het dong -> pump dong cua
# so. Gio worker THAT chay o che do "ben" (persist):
# - spawn TACH ROI (Windows DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP |
#   CREATE_BREAKAWAY_FROM_JOB; POSIX phien moi) - khong la tien trinh con bi
#   giet theo app; KHONG gan Job Object nao (Job KILL_ON_JOB_CLOSE cua app chi
#   gan cho llama-server - ocr_vlm._WinJob.assign(self.proc)).
# - worker giu 1 diem noi RIENG (named pipe / Unix socket, HMAC bang khoa 32
#   byte) va ghi {pid, family, address, key} vao <ho so WebView2>/
#   app_window_worker.json (chi user doc duoc tren POSIX). Kenh voi app dong ->
#   KHONG dong cua so, cho app noi lai.
# - GoogleBrowserWorker.start(): co worker con song (PID + diem noi + khoa dung
#   + ping) -> GAN LAI, khong mo cua so thu 2; khong -> spawn moi.
# - close() cua worker ben = NGAT ket noi (cua so van mo). shutdown() moi dong
#   that (chi dung khi cap nhat/go cai dat - file exe dang chay bi khoa).
# - user dong cua so -> vong GUI ket thuc -> worker xoa file trang thai, ghi
#   dau "user da dong" (app_window_closed.json) roi thoat; lan sau app can
#   Google thi mo lai + bao user 1 lan (reopened_after_user_close).
# - 1 chu duy nhat: worker giu ProfileLock(app_window_worker.lock) -> 2 app
#   mo cung luc van chi 1 cua so (worker thu 2 tra 'busy' va thoat, app gan
#   vao worker dang chay).
PERSIST_ARG = "--persist-dir"
WORKER_STATE_NAME = "app_window_worker.json"
WORKER_LOCK_NAME = "app_window_worker.lock"
WORKER_CLOSED_NAME = "app_window_closed.json"
PERSIST_PROTO = 1
_BUSY_TEXT = "busy"


def default_persist_dir():
    """Thu muc ho so WebView2 cua app (cung storage_path cua PyWebViewDriver)."""
    return os.path.join(config.BASE_DIR, _BROWSER_PROFILE_DIRNAME)


def _parse_persist_arg(argv):
    argv = list(argv or [])
    for i, a in enumerate(argv):
        if a == PERSIST_ARG and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(PERSIST_ARG + "="):
            return a[len(PERSIST_ARG) + 1 :]
    return None


def _write_json_private(path, data):
    """Ghi JSON nguyen tu (tmp + os.replace), quyen 0600 tren POSIX."""
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        json.dump(data, f, ensure_ascii=True)
    os.replace(tmp, path)


def read_worker_state(persist_dir=None):
    """Trang thai worker ben ({pid, family, address, key, ...}) hoac None neu
    khong co / hong / sai dinh dang (khong bao gio raise)."""
    path = os.path.join(persist_dir or default_persist_dir(), WORKER_STATE_NAME)
    try:
        with open(path, encoding="ascii") as f:
            st = json.load(f)
        pid = int(st.get("pid"))
        fam = st.get("family")
        addr = st.get("address")
        key = bytes.fromhex(st.get("key") or "")
        if pid <= 0 or fam not in ("AF_PIPE", "AF_UNIX") or not isinstance(addr, str) or not addr:
            return None
        if len(key) < 16 or int(st.get("proto") or 0) != PERSIST_PROTO:
            return None
        return {"pid": pid, "family": fam, "address": addr, "key": key,
                "started": float(st.get("started") or 0.0)}
    except Exception:  # noqa: BLE001
        return None


def _remove_worker_state(persist_dir, pid=None):
    """Xoa file trang thai (chi khi no thuoc ``pid``, neu truyen)."""
    path = os.path.join(persist_dir, WORKER_STATE_NAME)
    if pid is not None:
        st = read_worker_state(persist_dir)
        if st is not None and st["pid"] != pid:
            return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def persistent_worker_alive(persist_dir=None):
    """Nhanh, khong noi kenh: co worker "Cua so rieng" con song khong (GUI goi
    luc khoi dong de hien trang thai 'dang mo' truoc khi gan lai)."""
    st = read_worker_state(persist_dir)
    if st is None:
        return False
    from .profile_lock import pid_alive

    return pid_alive(st["pid"])


def _k32_process_api():
    """MINORFIX-C A12: kernel32 RIENG (khong dung chung ctypes.windll.kernel32
    - argtypes/restype o do la toan cuc, module khac co the dat khac) voi
    argtypes/restype khai bao day du: mac dinh ctypes tra c_int (32 bit) ->
    HANDLE 64 bit co the bi cat. Chi goi tren Windows."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.TerminateProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    return k32


def _pid_terminate(pid, force=False):
    """Ket thuc 1 tien trinh theo PID (best effort, khong raise)."""
    try:
        pid = int(pid)
        if pid <= 0 or pid == os.getpid():
            return False
        if os.name == "nt":
            k32 = _k32_process_api()
            h = k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
            if not h:
                return False
            try:
                return bool(k32.TerminateProcess(h, 1))
            finally:
                k32.CloseHandle(h)
        import signal

        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
        return True
    except Exception:  # noqa: BLE001
        return False


class _PidProcess:
    """Doi tuong giong Popen toi thieu cho worker DA CO (gan lai theo PID) -
    poll/wait/terminate/kill. Ma thoat that khong biet duoc -> 0."""

    def __init__(self, pid):
        self.pid = int(pid)

    def poll(self):
        from .profile_lock import pid_alive

        return None if pid_alive(self.pid) else 0

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + float(timeout)
        while self.poll() is None:
            if end is not None and time.monotonic() >= end:
                raise subprocess.TimeoutExpired("worker", timeout)
            time.sleep(0.05)
        return 0

    def terminate(self):
        _pid_terminate(self.pid)

    def kill(self):
        _pid_terminate(self.pid, force=True)


def _worker_main(
    session_factory=None, driver_factory=None, stdin=None, stdout=None, argv=None
):
    """Vong lap worker JSON-lines. ``session_factory`` / ``driver_factory``
    chi dung cho test (inject session/driver gia); mac dinh dung that.

    Kenh noi voi app chinh: ``--channel conn:...`` trong argv (app that tu
    v1.6.6) -> kenh rieng co xac thuc; khong co -> stdin/stdout (kenh cu,
    giu de tuong thich + test). ``stdin``/``stdout`` truyen vao -> luon
    dung kenh stdio voi 2 luong do.

    Doc lenh bang luong RIENG vao hang doi: _pump co the bi chan trong
    session.translate (cho user xac minh toi 600s) ma lenh 'cancel' van
    duoc doc kip - session thay event duoc set qua cancel_check va dung
    lai voi VerificationDeferredError.
    """
    argv = sys.argv[1:] if argv is None else argv
    _trace(
        "worker",
        "start",
        argv=[a for a in argv if not a.startswith(_CHANNEL_ARG)],
        frozen=bool(getattr(sys, "frozen", False)),
        sys_stdin=_stream_desc(sys.stdin),
        sys_stdout=_stream_desc(sys.stdout),
        win_stdin=_win_handle_kind(-10),
        win_stdout=_win_handle_kind(-11),
    )
    rc = 1
    try:
        rc = _worker_main_inner(session_factory, driver_factory, stdin, stdout, argv)
        return rc
    except BaseException as exc:
        _trace("worker", "crash", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        _trace("worker", "exit", rc=rc)


def _worker_main_inner(session_factory, driver_factory, stdin, stdout, argv):
    spec = None if (stdin is not None or stdout is not None) else _parse_channel_arg(argv)
    # GWIN: che do ben (cua so o mai, gan lai duoc) chi voi kenh conn.
    persist_dir = _parse_persist_arg(argv) if spec is not None else None
    if spec is not None:
        try:
            channel = _connect_channel(spec)
        except Exception as exc:  # noqa
            # Khong noi duoc ve app chinh -> khong co ai de bao loi qua
            # kenh; thoat ma 2 (client thay worker thoat som + trace ghi ro).
            _trace("worker", "channel_failed", error=f"{type(exc).__name__}: {exc}")
            return 2
    else:
        stdin, stdout = _worker_streams(stdin, stdout)
        if stdin is None or stdout is None:
            # Khong co kenh noi voi app chinh -> thoat ma loi ro rang (client
            # thay EOF va tu chuyen sang duong khac), khong im lang exit 0.
            _trace("worker", "no_channel")
            return 2
        channel = _StreamChannel(stdin, stdout)
    _trace("worker", "channel", kind=channel.name, persist=bool(persist_dir))
    cancelled = threading.Event()
    cmd_queue = queue.Queue()
    # Kenh hien tai + "the he" (gen): moi lan app noi lai gen tang; tra loi
    # cho lenh cua the he cu (app da thoat) bi bo, khong bao gio roi nham
    # vao hang doi cua app moi.
    link = {"ch": channel, "gen": 1}
    link_cv = threading.Condition()
    stop = threading.Event()
    state = {"lock": None, "listener": None, "shutdown": False}

    def _send(obj, gen=None):
        # ensure_ascii=True: chu tieng Viet thanh \uXXXX -> ghi duoc ra
        # pipe bang MOI bang ma. Truoc day ensure_ascii=False + stdout
        # cp1252 tren Windows -> UnicodeEncodeError, ban dich tieng Viet
        # khong bao gio ve toi app (duong trinh duyet luon hong).
        line = json.dumps(obj, ensure_ascii=True)
        with link_cv:
            ch, cur = link["ch"], link["gen"]
        if persist_dir and (ch is None or (gen is not None and gen != cur)):
            _trace("worker", "drop_stale", status=obj.get("status"), gen=gen, cur=cur)
            return
        try:
            ch.send(line)
        except Exception as exc:
            _trace("worker", "send_failed", status=obj.get("status"), error=repr(exc))
            if persist_dir:
                # App vua thoat giua chung: KHONG lam chet pump (cua so o lai).
                return
            raise
        _trace("worker", "sent", status=obj.get("status"), nbytes=len(line) + 1)

    def _on_verification(url):
        # Bao cho parent biet cua so xac minh da hien (de GUI hien
        # thong bao nhe + nut 'De sau'); tra False neu user da bam
        # 'De sau' (cancel) truoc do -> session raise deferred.
        # GWIN G8: kem loai buoc can nguoi ('consent' | 'captcha').
        holder["shown"] = True  # session vua hien cua so cho user xac minh
        try:
            _send({"status": "verifying", "url": url, "kind": human_step_kind(url)})
        except Exception:
            pass
        return not cancelled.is_set()

    def _make_session():
        if session_factory is not None:
            return session_factory()
        if driver_factory is None and browser_disabled():
            # realfix B: phong thu lop 2 - worker that nhan bien moi truong
            # SACHDICH_NO_BROWSER=1 tu app -> khong tao cua so WebView2.
            raise _browser_disabled_error()
        driver = (driver_factory or PyWebViewDriver)()
        return GoogleBrowserSession(
            driver=driver,
            on_verification_needed=_on_verification,
            cancel_check=cancelled.is_set,
        )

    holder = {}

    def _read_commands():
        n = 0
        try:
            while True:
                with link_cv:
                    ch, gen = link["ch"], link["gen"]
                if ch is None:
                    break
                for line in ch.lines():
                    n += 1
                    try:
                        req = json.loads(line)
                    except Exception:
                        _trace("worker", "bad_line", nbytes=len(line))
                        continue
                    cmd = req.get("cmd") if isinstance(req, dict) else None
                    _trace("worker", "read", cmd=cmd, nbytes=len(line))
                    if cmd == "cancel":
                        # Xu ly NGAY tai luong doc (khong qua hang doi): _pump
                        # co the dang bi chan trong session.translate (cho user
                        # xac minh) nen lenh cancel qua hang doi se khong bao
                        # gio duoc doc kip; chi co event moi lam vong poll cua
                        # session dung lai kip thoi.
                        cancelled.set()
                        continue
                    req = dict(req) if isinstance(req, dict) else {}
                    req["_gen"] = gen
                    cmd_queue.put(req)
                if not persist_dir or stop.is_set():
                    break
                if not holder.get("shown"):
                    # Cua so CHUA tung hien (app chua dich doan nao): khong co
                    # gi de giu, va 1 tien trinh an thi user khong dong duoc
                    # -> thoat nhu cu.
                    _trace("worker", "detached_never_shown", gen=gen)
                    state["shutdown"] = True  # khong phai user dong cua so
                    break
                # GWIN: app da thoat / ngat ket noi -> GIU cua so, dung lan
                # cho dang do (cua so van mo), doi app noi lai.
                _trace("worker", "detached", gen=gen)
                cancelled.set()
                with link_cv:
                    if link["gen"] == gen:
                        link["ch"] = None
                    link_cv.notify_all()
                ch.close()
                with link_cv:
                    while link["ch"] is None and not stop.is_set():
                        link_cv.wait(0.5)
                if stop.is_set():
                    break
        finally:
            _trace("worker", "input_closed", lines=n)
            if not persist_dir or not stop.is_set():
                cmd_queue.put(None)  # kenh dong (parent chet) -> pump ket thuc

    def _accept_loop(listener):
        while not stop.is_set():
            try:
                conn = listener.accept()
            except Exception as exc:  # noqa: BLE001 - sai khoa / dang dong
                if stop.is_set():
                    return
                _trace("worker", "accept_error", error=f"{type(exc).__name__}")
                time.sleep(0.2)
                continue
            new = _ConnChannel(conn)
            with link_cv:
                end = time.monotonic() + 3.0
                # App cu vua ngat: cho luong doc kip ghi nhan (toi 3 s).
                while link["ch"] is not None and time.monotonic() < end:
                    link_cv.wait(0.1)
                busy = link["ch"] is not None
                if not busy:
                    cancelled.clear()
                    link["gen"] += 1
                    link["ch"] = new
                    link_cv.notify_all()
            if busy:
                # 1 app dang dieu khien cua so nay -> app thu 2 KHONG duoc
                # cuop, cung KHONG mo cua so thu 2.
                _trace("worker", "reject_busy")
                try:
                    new.send(json.dumps({"status": "error", "error": _BUSY_TEXT, "busy": True}))
                except Exception:  # noqa: BLE001
                    pass
                new.close()
                continue
            _trace("worker", "reattached", gen=link["gen"])

    def _show_session(session, home=False):
        try:
            if home:
                cur = ""
                try:
                    cur = session.driver.current_url() or ""
                except Exception:
                    pass
                if "translate.google" not in cur:
                    session.driver.load_url(GOOGLE_TRANSLATE_URL)
            session.driver.show()
            holder["shown"] = True
        except Exception:
            pass

    def _pump():
        _trace("worker", "pump_start")
        try:
            _pump_loop()
        except BaseException as exc:
            _trace("worker", "pump_crash", error=f"{type(exc).__name__}: {exc}")
            # Pump chet ma cua so con mo -> loop GUI khong bao gio ket
            # thuc va worker treo. Dong cua so de tien trinh thoat.
            session = holder.get("session")
            if session is not None:
                session.close()
            raise
        finally:
            _trace("worker", "pump_end")

    def _pump_loop():
        while True:
            req = cmd_queue.get()
            if req is None:
                break
            cmd = (req or {}).get("cmd")
            gen = req.get("_gen")
            if cmd == "ping":
                _send({"status": "ok", "result": "pong"}, gen)
            elif cmd == "translate":
                # Len 'de sau' cua dot truoc khong duoc roi sang doan moi.
                cancelled.clear()
                try:
                    session = holder.get("session")
                    if session is None:
                        session = _make_session()
                        session.start()
                        holder["session"] = session
                    if not holder.get("shown"):
                        # GWIN: cua so phai HIEN tu lan dich dau (truoc day
                        # session tao san luc khoi dong nen nhanh nay khong
                        # bao gio chay -> cua so an toi khi gap CAPTCHA). Cua
                        # so an thi user khong the "tu dong bang tay".
                        _show_session(session)
                    _nw = req.get("net_wait")
                    _kw = {"timeout": float(req.get("timeout") or DEFAULT_TIMEOUT)}
                    if _nw is not None:
                        # Chi truyen khi app yeu cau (phien cu/khac khong
                        # co tham so nay van chay nhu truoc).
                        _kw["network_wait"] = float(_nw)
                    out = session.translate(
                        req.get("text", ""),
                        req.get("src", "auto"),
                        req.get("dst", "vi"),
                        **_kw,
                    )
                    _send({"status": "ok", "result": out}, gen)
                except VerificationDeferredError:
                    _send({"status": "deferred"}, gen)
                except GoogleBrowserTimeoutError as exc:
                    _send({"status": "timeout", "error": str(exc)}, gen)
                except GoogleNetworkError as exc:
                    # Mat mang: KHONG phai worker hong (Translator khong
                    # dong/khong danh dau hong cua so) - OutageBackoff cho.
                    _send({"status": "network", "error": str(exc), "waited": exc.waited}, gen)
                except GoogleBrowserUnavailableError as exc:
                    _send({"status": "error", "error": str(exc)}, gen)
                except Exception as exc:  # noqa
                    _send({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, gen)
            elif cmd == "show":
                # fix45: nut "Mo cua so Google Dich" - hien + dua len truoc.
                try:
                    session = holder.get("session")
                    if session is None:
                        session = _make_session()
                        session.start()
                        holder["session"] = session
                    _show_session(session, home=True)
                    _send({"status": "ok"}, gen)
                except Exception as exc:  # noqa
                    _send({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, gen)
            elif cmd == "state":
                # 1.6.8 muc 0: hoi trang THAI cua so (KHONG tai trang, KHONG bam gi):
                # het cho 600 s ma user tich sau do -> app biet ngay de dich tiep,
                # khong doi het chan 600 s. Tra loi kem state_id de app bo loi tra muon.
                kind = "none"
                try:
                    session = holder.get("session")
                    if session is not None:
                        kind = session.page_kind()
                except Exception:  # noqa: BLE001
                    kind = "unknown"
                _send({"status": "ok", "state_id": req.get("id"), "kind": kind}, gen)
            elif cmd == "cancel":
                # Da xu ly o luong doc (_read_commands set event ngay);
                # nhan nay chi de phong lenh lot qua hang doi.
                cancelled.set()
            elif cmd == "close":
                # Dong THAT (shutdown: cap nhat / go cai dat / test).
                state["shutdown"] = True
                _send({"status": "ok"}, gen)
                session = holder.get("session")
                if session is not None:
                    session.close()
                return
        session = holder.get("session")
        if session is not None:
            session.close()

    def _persist_begin():
        """Lay khoa chu duy nhat + mo diem noi rieng. Tra None neu OK, hoac
        chuoi loi ('busy' khi da co worker khac)."""
        from multiprocessing.connection import Listener

        from .profile_lock import ProfileLock

        lk = ProfileLock.try_acquire(persist_dir, lock_name=WORKER_LOCK_NAME)
        if lk is None:
            return _BUSY_TEXT
        state["lock"] = lk
        key = bytes.fromhex(os.environ.get(CHANNEL_KEY_ENV) or "")
        family = "AF_PIPE" if os.name == "nt" else "AF_UNIX"
        try:
            listener = Listener(address=None, family=family, authkey=key)
        except Exception as exc:  # noqa: BLE001
            return f"khong mo duoc diem noi lai: {exc}"
        state["listener"] = listener
        state["family"] = family
        state["key"] = key
        threading.Thread(target=_accept_loop, args=(listener,), daemon=True).start()
        return None

    def _persist_publish():
        try:
            _write_json_private(
                os.path.join(persist_dir, WORKER_STATE_NAME),
                {
                    "proto": PERSIST_PROTO,
                    "pid": os.getpid(),
                    "family": state["family"],
                    "address": state["listener"].address,
                    "key": state["key"].hex(),
                    "started": time.time(),
                },
            )
            _trace("worker", "persist_published")
        except Exception as exc:  # noqa: BLE001
            _trace("worker", "persist_publish_failed", error=repr(exc))

    def _persist_end(user_closed):
        stop.set()
        with link_cv:
            link_cv.notify_all()
        _remove_worker_state(persist_dir, pid=os.getpid())
        if user_closed:
            # User tu dong cua so: lan sau app mo lai cua so thi bao 1 lan.
            try:
                _write_json_private(
                    os.path.join(persist_dir, WORKER_CLOSED_NAME),
                    {"pid": os.getpid(), "closed_at": time.time()},
                )
            except Exception:  # noqa: BLE001
                pass
        lst = state.get("listener")
        if lst is not None:
            try:
                lst.close()
            except Exception:  # noqa: BLE001
                pass
        lk = state.get("lock")
        if lk is not None:
            lk.close()

    loop_ran = False
    try:
        if persist_dir:
            try:
                os.makedirs(persist_dir, exist_ok=True)
                why = _persist_begin()
            except Exception as exc:  # noqa: BLE001
                why = f"{type(exc).__name__}: {exc}"
            if why == _BUSY_TEXT:
                # Da co worker khac giu cua so -> app se gan vao no.
                _trace("worker", "persist_busy")
                _send({"status": "error", "error": _BUSY_TEXT, "busy": True})
                return 3
            if why:
                # Khong lam duoc che do ben -> van chay nhu cu (dong theo app)
                # thay vi khong co cua so nao; trace ghi ro ly do.
                _trace("worker", "persist_unavailable", error=why)
                _persist_end(False)
                persist_dir = None
        try:
            session = _make_session()
        except GoogleBrowserUnavailableError as exc:
            _trace("worker", "session_unavailable", error=str(exc))
            _send({"status": "error", "error": str(exc)})
            return 1
        holder["session"] = session
        try:
            session.start()
        except GoogleBrowserUnavailableError as exc:
            _trace("worker", "session_unavailable", error=str(exc))
            _send({"status": "error", "error": str(exc)})
            return 1
        # Doc lenh tu luong rieng (daemon: chet theo tien trinh khi _pump
        # ket thuc va run() tra ve - khong can doi luong nay).
        reader = threading.Thread(target=_read_commands, daemon=True)
        reader.start()
        if persist_dir:
            _persist_publish()
        # Main thread chay GUI loop; pump chay trong luong do start(func=...)
        # khoi tao. Khi pump dong cua so (lenh close / kenh dong) thi loop
        # ket thuc va run() tra ve. start_loop hong (thieu WebView2) thi bao
        # loi JSON 1 dong roi thoat 1 thay vi crash khong tieng.
        _trace("worker", "loop_start")
        try:
            loop_ran = True
            session.run(on_ready=_pump)
        except GoogleBrowserUnavailableError as exc:
            loop_ran = False
            _trace("worker", "loop_unavailable", error=str(exc))
            _send({"status": "error", "error": str(exc)})
            return 1
        _trace("worker", "loop_end", shutdown=state["shutdown"])
        return 0
    finally:
        if persist_dir:
            # Vong GUI ket thuc ma khong co lenh 'close' = USER tu dong cua so.
            _persist_end(loop_ran and not state["shutdown"])
            # Pump co the dang cho lenh -> cho no ket thuc (tien trinh thoat).
            cmd_queue.put(None)
        with link_cv:
            ch = link["ch"]
        if ch is not None:
            ch.close()


_EOF = object()  # danh dau worker da thoat (kenh dong) trong hang doi response


class _WorkerBusy(Exception):
    """Worker vua spawn bao da co worker khac giu cua so (gan vao no)."""


# Windows: tach worker khoi app (khong console chung, khong nhom Ctrl+C chung,
# ra khoi Job cua app neu app bi chay trong 1 Job "kill on close").
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def detached_spawn_kwargs(breakaway=True):
    """Tham so Popen cho tien trinh TACH ROI (de test kiem duoc)."""
    if os.name == "nt":
        flags = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP
        if breakaway:
            flags |= _CREATE_BREAKAWAY_FROM_JOB
        return {"creationflags": flags, "close_fds": True}
    return {"start_new_session": True, "close_fds": True}


def _popen_detached(cmd, popen=None, **kw):
    """Popen tach roi. Job cua app khong cho tach (JOB_OBJECT_LIMIT_BREAKAWAY_OK
    tat) -> Windows tu choi quyen -> chay lai khong co co breakaway (giong
    system_browser.DedicatedProfileDriver)."""
    popen = popen or subprocess.Popen
    try:
        return popen(cmd, **kw, **detached_spawn_kwargs(True))
    except PermissionError:
        if os.name != "nt":
            raise
    except OSError as exc:
        if os.name != "nt" or getattr(exc, "winerror", None) != 5:
            raise
    return popen(cmd, **kw, **detached_spawn_kwargs(False))


def shutdown_app_window(worker=None, persist_dir=None, timeout=8.0):
    """Dong THAT cua so "Cua so rieng cua phan mem" (GWIN). CHI dung truoc khi
    cap nhat / go cai dat (exe worker dang chay khoa file SachDichPro.exe va
    _internal) - khong bao gio luc thoat app. ``worker``: worker app dang noi
    (neu co). Tra True neu khong con worker nao song."""
    from .profile_lock import pid_alive

    if worker is not None:
        try:
            if getattr(worker, "_proc", None) is not None:
                worker.shutdown()
        except Exception:  # noqa: BLE001
            pass
    st = read_worker_state(persist_dir)
    if st is None or not pid_alive(st["pid"]):
        return True
    w = GoogleBrowserWorker(persist_dir=persist_dir)
    try:
        if w._attach_existing(timeout=min(5.0, timeout)):
            w.shutdown()
    except Exception:  # noqa: BLE001
        pass
    end = time.monotonic() + timeout
    while pid_alive(st["pid"]) and time.monotonic() < end:
        time.sleep(0.1)
    if pid_alive(st["pid"]):
        _pid_terminate(st["pid"], force=True)
        time.sleep(0.3)
    _remove_worker_state(persist_dir or default_persist_dir(), pid=st["pid"])
    return not pid_alive(st["pid"])


class GoogleBrowserWorker:
    """Client noi toi worker tien trinh app.google_browser (JSON-lines).

    Parent (Translator) spawn worker 1 lan moi dot dich, giu song qua
    cac lan translate_raw. GWIN: worker THAT la worker "ben" - close() khi
    dot xong / app thoat chi NGAT ket noi, cua so o lai toi khi user tu dong;
    lan start() sau (ke ca app moi) GAN LAI no. shutdown() moi dong that. Worker chay
    webview tren main thread cua chinh no; client gui lenh va doc ket
    qua qua 1 kenh (luong doc rieng de nhan ca thong bao 'verifying'
    giua luc translate dang cho xac minh).

    Kenh (``transport``):
    - ``"conn"`` (mac dinh cho worker THAT, tu v1.6.6): named pipe co
      xac thuc (multiprocessing.connection), KHONG dung stdin/stdout cua
      exe cua so - xem _ConnChannel.
    - ``"stdio"``: stdin/stdout nhu truoc (mac dinh khi truyen ``cmd``
      rieng, vd worker gia trong test, de tuong thich nguoc).

    Loi duoc phan loai de caller fallback dung:
    - start/translate tra GoogleBrowserUnavailableError: worker khong
      chay duoc (thieu WebView2) hoac chet giua chung -> caller dung
      duong requests cu, KHONG crash batch.
    - translate tra GoogleBrowserTimeoutError: het thoi gian cho (600s).
    - translate tra VerificationDeferredError: user bam 'De sau'.
    """

    def __init__(
        self,
        cmd=None,
        on_verification_needed=None,
        spawn_timeout=15.0,
        transport=None,
        persist=None,
        persist_dir=None,
    ):
        self._cmd = cmd
        self.on_verification_needed = on_verification_needed
        self._spawn_timeout = float(spawn_timeout)
        if transport is None:
            transport = "conn" if cmd is None else "stdio"
        if transport not in ("conn", "stdio"):
            raise ValueError(f"transport khong hop le: {transport!r}")
        self.transport = transport
        # GWIN: worker THAT (cmd mac dinh, kenh conn) luon la worker "ben":
        # cua so o mai sau khi app thoat, mo lai app thi gan lai. Worker gia
        # trong test chi ben khi truyen persist=True.
        if persist is None:
            persist = cmd is None and transport == "conn"
        self.persist = bool(persist) and transport == "conn"
        self.persist_dir = persist_dir or (default_persist_dir() if self.persist else None)
        self.attached = False  # True: lan start nay GAN LAI worker co san
        self.reopened_after_user_close = False  # user da tu dong cua so truoc do
        self.last_human_step_kind = None  # 'consent' | 'captcha' (G8)
        self._proc = None
        self._channel = None
        self._listener = None
        self._reader = None
        self._responses = queue.Queue()
        self._lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._closed = False
        # Thu muc goc cua app (cha cua goi `app`): worker con duoc
        # spawn voi cwd nay de `python -m app.google_browser` tim
        # duoc goi `app` du app chinh duoc chay tu thu muc nao
        # (vd: user chay `python C:\SachDichPro\run.py` tu noi khac).
        self._app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    @staticmethod
    def default_cmd():
        """Lenh spawn worker: exe dong lanh goi lai chinh no voi co
        --google-browser-worker (run.py dispatch), dev chay module."""
        if getattr(sys, "frozen", False):
            return [sys.executable, "--google-browser-worker"]
        return [sys.executable, "-m", "app.google_browser"]

    @property
    def returncode(self):
        """Ma thoat cua worker neu da thoat (cho chan doan), con chay -> None."""
        proc = self._proc
        return None if proc is None else proc.poll()

    def start(self):
        """Spawn worker + ping de biet no song that. Worker loi khoi
        dong (thieu WebView2) se gui {"status": "error"} roi thoat -
        doc duoc o day thay vi treo o translate sau."""
        if self._proc is not None:
            return True
        if self._cmd is None and browser_disabled():
            # realfix B (D10/D1): worker THAT (WebView2) khong bao gio duoc
            # spawn khi duong trinh duyet da tat - khong cua so, khong mang.
            raise _browser_disabled_error()
        self._closed = False
        self.attached = False
        if self.persist:
            # GWIN: worker con song tu lan mo app truoc -> GAN LAI (khong mo
            # cua so thu 2). Khong co / da chet -> spawn moi ben duoi.
            if self._attach_existing():
                return True
        try:
            if self.persist and getattr(self, "_last_attach_busy", False):
                # Cua so dang duoc app khac dieu khien -> KHONG spawn them.
                raise _WorkerBusy()
            self._spawn_and_ping()
        except _WorkerBusy:
            # Worker khac vua giu cua so (2 app mo cung luc) -> gan vao no.
            end = time.monotonic() + 5.0
            while time.monotonic() < end:
                if self._attach_existing():
                    return True
                time.sleep(0.2)
            raise GoogleBrowserUnavailableError(
                "Cửa sổ Google Dịch riêng đang được một cửa sổ Sách Dịch Pro khác dùng"
            ) from None
        if self.persist:
            self._consume_closed_marker()
        return True

    def _consume_closed_marker(self):
        """User da tu dong cua so (lan truoc) -> lan mo moi nay bao 1 lan."""
        path = os.path.join(self.persist_dir, WORKER_CLOSED_NAME)
        try:
            os.remove(path)
        except OSError:
            return False
        self.reopened_after_user_close = True
        log_event("INFO", "E-VERIFY-02", "Đã mở lại cửa sổ Google Dịch để dịch tiếp", {})
        return True

    def _spawn_and_ping(self):
        self._responses = queue.Queue()
        cmd = list(self._cmd or self.default_cmd())
        if self.persist:
            os.makedirs(self.persist_dir, exist_ok=True)
            cmd += [PERSIST_ARG, self.persist_dir]
        _trace("client", "spawn", transport=self.transport, exe=cmd[0], persist=self.persist)
        if self.transport == "conn":
            self._start_conn(cmd)
        else:
            self._start_stdio(cmd)
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        self._ping_or_fail(self._spawn_timeout)

    def _ping_or_fail(self, timeout):
        send_err = None
        try:
            self._send({"cmd": "ping"})
        except Exception as exc:  # noqa
            # GWIN: worker co the da gui 1 dong (vd 'busy' / loi khoi dong) va
            # dong kenh TRUOC khi ta kip gui ping -> Broken pipe. Doc dong do
            # truoc khi ket luan (no noi ro ly do that).
            send_err = exc
        try:
            resp = self._responses.get(timeout=min(timeout, 3.0) if send_err else timeout)
        except queue.Empty:
            # Worker treo (khong tra loi) -> dong THAT, cua so treo vo dung.
            self.shutdown()
            if send_err is not None:
                raise GoogleBrowserUnavailableError(
                    f"Khong gui duoc lenh toi worker trinh duyet: {send_err}"
                ) from send_err
            raise GoogleBrowserUnavailableError(
                "Worker trinh duyet khong phan hoi (timeout)"
            ) from None
        if resp is _EOF and send_err is not None:
            self.shutdown()
            raise GoogleBrowserUnavailableError(
                f"Khong gui duoc lenh toi worker trinh duyet: {send_err}"
            ) from send_err
        _trace("client", "ping_reply", status=None if resp is _EOF else resp.get("status"))
        if resp is _EOF:
            rc = self._wait_rc(2.0)
            self.shutdown()
            raise GoogleBrowserUnavailableError(
                f"Worker trinh duyet thoat som (ma thoat {rc}; khong co WebView2?)"
            )
        if resp.get("status") == "error" and resp.get("busy"):
            self._detach()
            raise _WorkerBusy()
        if resp.get("status") == "error":
            self.shutdown()
            raise GoogleBrowserUnavailableError(
                f"Worker trinh duyet loi: {resp.get('error')}"
            )
        if resp.get("status") != "ok":
            self.shutdown()
            raise GoogleBrowserUnavailableError(
                f"Worker trinh duyet tra loi la: {resp}"
            )
        return True

    def _attach_existing(self, timeout=5.0):
        """GWIN: gan lai worker ben con song. Kiem 3 lop: PID con song, diem
        noi ton tai, khoa bi mat dung (HMAC) + ping tra 'pong'. True = da gan.
        File trang thai cu (PID chet / diem noi mat) bi xoa. Worker treo (noi
        duoc nhung khong bat tay/khong ping) -> ket thuc no (cua so treo vo
        dung) roi spawn moi. Khong bao gio raise."""
        from multiprocessing.connection import Client

        from .profile_lock import pid_alive

        self._last_attach_busy = False
        st = read_worker_state(self.persist_dir)
        if st is None:
            return False
        if not pid_alive(st["pid"]):
            _remove_worker_state(self.persist_dir, pid=st["pid"])
            _trace("client", "attach_stale", reason="pid_dead")
            return False
        box = {}

        def _connect():
            try:
                box["conn"] = Client(st["address"], family=st["family"], authkey=st["key"])
            except Exception as exc:  # noqa: BLE001
                box["error"] = exc

        t = threading.Thread(target=_connect, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            _trace("client", "attach_hung", wpid=st["pid"])
            log_event("WARNING", "E-VERIFY-02",
                      "Cửa sổ Google Dịch cũ không phản hồi - đóng nó và mở cửa sổ mới", {})
            _pid_terminate(st["pid"], force=True)
            _remove_worker_state(self.persist_dir, pid=st["pid"])
            return False
        conn = box.get("conn")
        if conn is None:
            err = box.get("error")
            _trace("client", "attach_failed", error=repr(err))
            # Diem noi khong con (PID da bi tien trinh khac dung lai) hoac
            # sai khoa -> khong phai worker cua ta: chi bo file trang thai.
            _remove_worker_state(self.persist_dir, pid=st["pid"])
            return False
        self._responses = queue.Queue()
        self._channel = _ConnChannel(conn)
        self._proc = _PidProcess(st["pid"])
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        # Ping KHONG pha: worker dang phuc vu app khac tra 'busy' roi dong kenh
        # (co the truoc ca khi ta gui ping -> Broken pipe) - khi do chi ngat,
        # TUYET DOI khong giet worker cua app kia.
        try:
            self._send({"cmd": "ping"})
        except Exception:  # noqa: BLE001
            pass
        try:
            resp = self._responses.get(timeout=timeout)
        except queue.Empty:
            # Bat tay xong ma khong tra loi ping -> worker cua ta bi treo.
            _trace("client", "attach_no_pong", wpid=st["pid"])
            log_event("WARNING", "E-VERIFY-02",
                      "Cửa sổ Google Dịch cũ không phản hồi - đóng nó và mở cửa sổ mới", {})
            self.shutdown()
            _remove_worker_state(self.persist_dir, pid=st["pid"])
            return False
        if resp is _EOF or resp.get("status") != "ok":
            self._last_attach_busy = resp is not _EOF and bool(resp.get("busy"))
            _trace("client", "attach_refused", busy=self._last_attach_busy)
            self._detach()
            return False
        self.attached = True
        self._closed = False
        _trace("client", "attached", wpid=st["pid"])
        log_event("INFO", "E-VERIFY-02", "Đã gắn lại cửa sổ Google Dịch đang mở", {"pid": st["pid"]})
        return True

    @classmethod
    def attach_existing(cls, on_verification_needed=None, persist_dir=None):
        """GUI goi luc mo app (che do "Cua so rieng"): gan lai cua so dang mo
        neu co - KHONG BAO GIO spawn. Tra worker hoac None."""
        if browser_disabled():
            return None
        w = cls(on_verification_needed=on_verification_needed, persist_dir=persist_dir)
        try:
            if w._attach_existing():
                return w
        except Exception:  # noqa: BLE001
            pass
        return None

    def _wait_rc(self, timeout):
        proc = self._proc
        if proc is None:
            return None
        try:
            return proc.wait(timeout=timeout)
        except Exception:
            return proc.poll()

    def _popen(self, cmd, **kw):
        cwd = None if getattr(sys, "frozen", False) else self._app_dir
        try:
            if self.persist:
                return _popen_detached(cmd, cwd=cwd, **kw)
            return subprocess.Popen(
                cmd,
                # Exe dong lanh khong can cwd (module nam trong exe);
                # dev thi chay tu thu muc goc app de tim duoc goi `app`.
                cwd=cwd,
                **kw,
            )
        except Exception as exc:  # noqa
            raise GoogleBrowserUnavailableError(
                f"Khong khoi dong duoc worker trinh duyet: {exc}"
            ) from exc

    def _start_stdio(self, cmd):
        self._proc = self._popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self._channel = _StreamChannel(self._proc.stdout, self._proc.stdin)

    def _start_conn(self, cmd):
        from multiprocessing.connection import Client, Listener

        family = "AF_PIPE" if os.name == "nt" else "AF_UNIX"
        key = os.urandom(32)
        try:
            listener = Listener(address=None, family=family, authkey=key)
        except Exception as exc:  # noqa
            raise GoogleBrowserUnavailableError(
                f"Khong mo duoc kenh noi bo cho worker trinh duyet: {exc}"
            ) from exc
        self._listener = listener
        address = listener.address
        env = dict(os.environ)
        env[CHANNEL_KEY_ENV] = key.hex()
        self._proc = self._popen(
            cmd + [_CHANNEL_ARG, f"conn:{family}:{address}"],
            # Khong noi handle chuan nao: exe cua so khong can, va khong
            # de worker vo tinh ghi/doc nham kenh.
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        box = {}

        def _accept():
            try:
                box["conn"] = listener.accept()
            except Exception as exc:  # noqa
                box["error"] = exc

        t = threading.Thread(target=_accept, daemon=True)
        t.start()
        deadline = time.monotonic() + self._spawn_timeout
        exited_at = None
        while t.is_alive() and time.monotonic() < deadline:
            t.join(0.05)
            if self._proc.poll() is not None:
                # Cho them chut: worker co the da noi xong roi moi thoat.
                exited_at = exited_at or time.monotonic()
                if time.monotonic() - exited_at > 1.0:
                    break
        if t.is_alive():
            # Go accept() dang bi chan bang 1 ket noi gia co dung khoa
            # (Listener khong co timeout), roi bo ket noi do.
            try:
                Client(address, family=family, authkey=key).close()
            except Exception:
                pass
            t.join(2.0)
            stray = box.pop("conn", None)
            if stray is not None:
                try:
                    stray.close()
                except Exception:
                    pass
        conn = box.get("conn")
        if conn is None:
            rc = self._proc.poll()
            err = box.get("error")
            if rc is None and err is not None:
                # Bat tay loi (vd sai khoa): worker se tu ghi ly do + thoat
                # ma 2 ngay sau do. Cho no toi 2 s truoc khi close() giet
                # tien trinh - neu khong, may cham giet worker truoc khi no
                # ghi trace (test fix38 "sai khoa kenh" chap chon 1/3 lan).
                try:
                    self._proc.wait(timeout=2.0)
                except Exception:  # noqa
                    pass
                rc = self._proc.poll()
            _trace("client", "accept_failed", rc=rc, error=repr(err) if err else None)
            self.shutdown()
            if err is not None:
                raise GoogleBrowserUnavailableError(
                    f"Worker trinh duyet noi kenh loi: {err}"
                )
            if rc is not None:
                raise GoogleBrowserUnavailableError(
                    f"Worker trinh duyet thoat som (ma thoat {rc}) truoc khi noi kenh"
                )
            raise GoogleBrowserUnavailableError(
                "Worker trinh duyet khong noi kenh (timeout)"
            )
        _trace("client", "accepted")
        self._channel = _ConnChannel(conn)

    def _read_loop(self):
        n = 0
        try:
            for line in self._channel.lines():
                n += 1
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("status") == "verifying":
                    self.last_human_step_kind = obj.get("kind") or human_step_kind(obj.get("url") or "")
                    cb = self.on_verification_needed
                    if cb is not None:
                        try:
                            cb(obj.get("url") or "")
                        except Exception:
                            pass
                    continue
                self._responses.put(obj)
        except Exception as exc:
            _trace("client", "read_error", error=repr(exc))
        finally:
            _trace("client", "read_end", lines=n)
            self._responses.put(_EOF)

    def _send(self, obj):
        with self._send_lock:
            # ensure_ascii=True: dong JSON chi co ASCII (\uXXXX) -> worker doc
            # dung bat ke bang ma cua kenh (Windows mac dinh cp1252).
            self._channel.send(json.dumps(obj, ensure_ascii=True))

    def translate(self, text, src, dst, timeout=DEFAULT_TIMEOUT, wait_timeout=None):
        """Dich 1 doan qua worker. ``wait_timeout`` chi dung cho test
        (gioi han doi response, mac dinh timeout + 60s)."""
        if self._proc is None:
            self.start()
        with self._lock:
            try:
                cmd = {
                    "cmd": "translate",
                    "text": text,
                    "src": src,
                    "dst": dst,
                    "timeout": float(timeout),
                }
                if _outage_controlled():
                    # fix45: lich cho mat mang do OutageBackoff o tien trinh
                    # app quan ly (co bao trang thai) - worker chi xac nhan.
                    cmd["net_wait"] = NETWORK_CONFIRM_WAIT
                self._send(cmd)
            except Exception as exc:  # noqa
                raise GoogleBrowserUnavailableError(
                    f"Khong gui duoc lenh dich toi worker: {exc}"
                ) from exc
            cap = float(wait_timeout) if wait_timeout is not None else float(timeout) + 60.0
            try:
                resp = self._responses.get(timeout=cap)
                while isinstance(resp, dict) and "state_id" in resp:
                    resp = self._responses.get(timeout=cap)  # 1.6.8: tra loi "state" muon - bo
            except queue.Empty:
                self.shutdown()  # treo: dong THAT
                raise GoogleBrowserUnavailableError(
                    "Worker trinh duyet khong phan hoi (timeout)"
                ) from None
            if resp is _EOF:
                self.shutdown()
                raise GoogleBrowserUnavailableError("Worker trinh duyet da thoat giua chung")
            status = resp.get("status")
            if status == "ok":
                return resp.get("result") or ""
            if status == "deferred":
                raise VerificationDeferredError()
            if status == "timeout":
                raise GoogleBrowserTimeoutError(
                    resp.get("error") or "Het thoi gian cho Google"
                )
            if status == "network":
                raise GoogleNetworkError(resp.get("error") or "", waited=resp.get("waited") or 0.0)
            raise GoogleBrowserUnavailableError(
                f"Worker trinh duyet loi: {resp.get('error')}"
            )

    def is_open(self):
        return self._proc is not None and self._proc.poll() is None and not self._closed

    def show(self, timeout=30.0):
        """fix45: hien cua so Google cua app (nut tren cua so chinh)."""
        if self._proc is None or self._proc.poll() is not None:
            self.start()
        with self._lock:
            self._send({"cmd": "show"})
            try:
                resp = self._responses.get(timeout=timeout)
                while isinstance(resp, dict) and "state_id" in resp:
                    resp = self._responses.get(timeout=timeout)  # 1.6.8: tra loi "state" muon - bo
            except queue.Empty:
                raise GoogleBrowserUnavailableError("Worker trinh duyet khong tra loi lenh hien cua so")
        if resp is None or resp.get("status") != "ok":
            raise GoogleBrowserUnavailableError(f"Khong hien duoc cua so Google: {(resp or {}).get('error')}")
        return True

    def page_state(self, timeout=3.0):
        """1.6.8 muc 0: trang thai cua so Google ('verification' | 'consent' |
        'result' | 'loading' | 'network' | 'unknown' | 'none') hoac None khi khong
        hoi duoc (worker dang dich, chua mo, ban worker cu khong hieu lenh). KHONG
        tai trang, KHONG mo cua so moi - chi doc. Tra loi muon bi bo o lan doc sau."""
        if self._proc is None or self._proc.poll() is not None or self._closed:
            return None
        if not self._lock.acquire(blocking=False):
            return None
        try:
            self._state_seq = getattr(self, "_state_seq", 0) + 1
            sid = self._state_seq
            try:
                self._send({"cmd": "state", "id": sid})
            except Exception:  # noqa: BLE001
                return None
            end = time.monotonic() + float(timeout)
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                try:
                    resp = self._responses.get(timeout=left)
                except queue.Empty:
                    return None
                if resp is _EOF:
                    self._responses.put(_EOF)
                    return None
                if isinstance(resp, dict) and resp.get("state_id") == sid:
                    return str(resp.get("kind") or "unknown")
                # tra loi state cu (id khac) -> bo; tra loi khac khong the co (dang giu khoa)
        finally:
            self._lock.release()

    def cancel(self):
        """Gui lenh 'de sau' toi worker (fire-and-forget, khong doi tra
        loi): translate dang chay se dung lai voi 'deferred'."""
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._send({"cmd": "cancel"})
        except Exception:
            pass

    def close(self):
        """GWIN: worker BEN (cua so o mai) -> chi NGAT ket noi, cua so Google
        van mo cho toi khi user tu dong; lan mo app sau gan lai. Worker
        thuong (test / khong ben) -> dong that nhu truoc (``shutdown``)."""
        if self.persist:
            proc = self._proc
            if proc is not None and proc.poll() is None:
                self._detach()
                return
        self.shutdown()

    def detach(self):
        """Ngat ket noi, KHONG dong cua so (worker ben song tiep)."""
        self._detach()

    def _detach(self):
        if self._closed and self._proc is None:
            return
        self._closed = True
        _trace("client", "detached", wpid=getattr(self._proc, "pid", None))
        try:
            if self._channel is not None:
                self._channel.close()
            if self._listener is not None:
                try:
                    self._listener.close()
                except Exception:
                    pass
        except Exception:
            pass
        self._channel = None
        self._listener = None
        self._proc = None

    def shutdown(self):
        """Dong worker THAT: gui 'close', doi thoat toi da 5s roi terminate/
        kill neu can. Goi lai duoc nhieu lan, khong bao gio raise. Chi dung
        cho worker hong/treo, cap nhat/go cai dat va test - KHONG dung khi
        thoat app (user 07:22: cua so o mai)."""
        if self._closed:
            return
        self._closed = True
        proc = self._proc
        try:
            if proc is not None:
                if proc.poll() is None and self._channel is not None:
                    try:
                        self._send({"cmd": "close"})
                    except Exception:
                        pass
                    try:
                        proc.wait(timeout=5)
                    except Exception:
                        pass
                if proc.poll() is None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    try:
                        proc.wait(timeout=3)
                    except Exception:
                        pass
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                _trace("client", "closed", rc=proc.poll())
        except Exception:
            pass
        finally:
            if self._channel is not None:
                self._channel.close()
            if self._listener is not None:
                try:
                    self._listener.close()
                except Exception:
                    pass
            self._channel = None
            self._listener = None
            self._proc = None


if __name__ == "__main__":
    sys.exit(_worker_main())
