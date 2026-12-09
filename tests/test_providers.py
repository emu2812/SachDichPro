"""Nhom E - Do tin cay nha cung cap dich (Google CAPTCHA/xac minh,
LibreTranslate URL rieng, Argos offline, e2e chay muot). N4 (2026-11-24):
MyMemory da bo han - cac test rieng cua MyMemory da xoa, test chuyen dich vu
nay dung LibreTranslate (URL user tu cau hinh) lam dich vu online ke tiep.

Chay:  python tests/test_providers.py   (khong can mang that - dung mock/fake)
Moi test tra ve (ok, chi_tiet); chay het in "PASSED x/y".
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import contextlib
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import patch

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import google_batch as GBt
from app import translator as T
from app.error_codes import AllProvidersBlocked

# fix45 (port VI RequestPace / GLITCH_ATTEMPTS / OutageBackoff): cac lan cho
# THAT cua app (5 s giua request Google, 1-2 s giua lan thu lai, lich mat
# mang 5..60 s) duoc GHI LAI thay vi ngu that - hanh vi (thu tu, so lan, tong
# thoi gian cho) van duoc kiem; chi khong ton thoi gian thuc khi chay test.
PACE_SLEEPS = []
GBt.GOOGLE_PACE._sleep = PACE_SLEEPS.append
GLITCH_SLEEPS = []
T.Translator._glitch_sleep = lambda self, secs: GLITCH_SLEEPS.append(secs)
OUTAGE_SLEEPS = []
GBt.GOOGLE_OUTAGE._sleep = OUTAGE_SLEEPS.append

CAPTCHA_HTML = """<html><head><title>Sorry</title></head><body>
<div>Our systems have detected unusual traffic from your computer network.</div>
<div class="g-recaptcha" data-sitekey="xxx"></div>
</body></html>"""

SORRY_URL = "https://www.google.com/sorry/index?continue=https://translate.google.com/m"

class FakeResp:
    """Gia response cua requests.get/post cho test."""

    def __init__(
        self,
        status=200,
        text="",
        json_data=None,
        url="https://translate.google.com/m",
        json_raises=False,
    ):
        self.status_code = status
        self.text = text
        self._j = json_data
        self.url = url
        self.headers = {}
        self._json_raises = json_raises

    def json(self):
        if self._json_raises:
            raise ValueError("No JSON object could be decoded")
        return self._j

    def close(self):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


LIBRE_HITS = []


def _libre_trip(*a, **k):
    LIBRE_HITS.append(a[:1])
    raise AssertionError("TRIPWIRE: LibreTranslate da an - khong bao gio duoc goi")


@contextlib.contextmanager
def _fallback_patch(*a, **kw):
    """UIC (LibreTranslate AN HOAN TOAN, online chi Google): dich vu ke tiep sau
    Google la Dich offline (argos) - patch vao do; Libre bi tripwire."""
    se = kw.get("side_effect")
    if callable(se) and not isinstance(se, BaseException) and not isinstance(se, type):
        kw["side_effect"] = lambda text, src, dst, terms=None, _f=se: _f(text, src, dst, None)
    with (
        patch.object(T, "_argos_translate", *a, **kw) as m,
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T, "_libre_translate", side_effect=_libre_trip),
    ):
        yield m


def _mk_translator(tmpdir, provider="google"):
    settings = {
        "translate_provider": provider,
        "translate_free_only": True,
        "translate_delay": 0,
        "libretranslate_url": "https://libre.tu-host.local",
    }
    tm = T.TranslationMemory(os.path.join(tmpdir, "tm.db"))
    return T.Translator(settings=settings, tm=tm)


# QUY UOC (R1, hermetic): test nao gia dinh "tat ca provider sap"
# PHAI mock ca T._argos_translate (side_effect RuntimeError) - neu
# may chay test co cai Argos + model en->vi thi Argos dich THAT
# offline, test se tra ve ban dich thay vi raise (loi that gap
# 2026-11-22: 10 fail khi R4 cai Argos + model vao venv chung).


# ------------------------------------------------------------------ Google
def t_google_captcha_detected():
    with patch("requests.get", return_value=FakeResp(200, CAPTCHA_HTML)):
        try:
            T._google_translate("Hello world", "en", "vi")
            return False, "khong raise khi gap trang CAPTCHA"
        except Exception as e:  # noqa
            ok = (
                type(e).__name__ == "GoogleVerificationNeeded"
                and getattr(e, "verification_needed", False) is True
                and "translate.google.com/m" in (getattr(e, "verification_url", "") or "")
                and "sl=en" in (getattr(e, "verification_url", "") or "")
                and "tl=vi" in (getattr(e, "verification_url", "") or "")
            )
            return ok, f"{type(e).__name__}: {str(e)[:120]}"


def t_google_sorry_redirect():
    with patch(
        "requests.get", return_value=FakeResp(200, "<html><body>hi</body></html>", url=SORRY_URL)
    ):
        try:
            T._google_translate("Hello world", "en", "vi")
            return False, "khong raise khi redirect sang google.com/sorry/"
        except Exception as e:  # noqa
            ok = type(e).__name__ == "GoogleVerificationNeeded"
            return ok, f"{type(e).__name__}: {str(e)[:120]}"


def t_google_429_fallback():
    def fake_get(url, params=None, **kw):
        return FakeResp(429, "Too Many Requests")

    with _isolate.tempdir() as d, patch("requests.get", side_effect=fake_get):
        tr = _mk_translator(d)
        with _fallback_patch(return_value="Ban dich offline"):
            try:
                out = tr.translate_raw("Hello world", "en", "vi")
            except Exception as e:  # noqa
                return False, f"khong fallback sang Libre: {type(e).__name__}: {e}"
        ok = out == "Ban dich offline" and tr.cooldown.is_blocked("google")
        return ok, f"out={out!r} google_blocked={tr.cooldown.is_blocked('google')}"


def t_google_429_sets_verification_signal():
    """R1-429: Google 429 (dung loi user gap: E-NET-01) phai dat tin hieu
    xac minh nhu CAPTCHA: last_verification_url != None + loi gop mang
    verification_url. 429 van la rate-limit: giu E-NET-01 + cooldown."""

    def fake_get(url, params=None, **kw):
        return FakeResp(429, "Too Many Requests")

    with (
        _isolate.tempdir() as d,
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(side_effect=RuntimeError("429 Too Many Requests")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
    ):
        tr = _mk_translator(d)
        try:
            tr.translate_raw("Hello world", "en", "vi")
            return False, "khong raise AllProvidersBlocked khi tat ca sap"
        except AllProvidersBlocked as e:
            url = getattr(e, "verification_url", None)
            ok = (
                tr.last_verification_url is not None
                and "translate.google.com/m" in (tr.last_verification_url or "")
                and url == tr.last_verification_url
                and "E-NET-01" in str(e)
                and tr.cooldown.is_blocked("google")
            )
            return ok, (
                f"last_url={tr.last_verification_url} exc_url={url} "
                f"blocked={tr.cooldown.is_blocked('google')}"
            )
        except Exception as e:  # noqa
            return False, f"sai loai loi: {type(e).__name__}: {e}"


def t_google_429_fallback_still_signals_verification():
    """R1-429: Google 429 nhung Libre (URL rieng) dich duoc -> van dich xong
    (fallback nhu cu) NHUNG tin hieu xac minh van duoc dat de GUI co
    the mo trinh duyet ngay giua job (R2)."""

    def fake_get(url, params=None, **kw):
        return FakeResp(429, "Too Many Requests")

    with _isolate.tempdir() as d, patch("requests.get", side_effect=fake_get):
        tr = _mk_translator(d)
        with _fallback_patch(return_value="Ban dich offline"):
            try:
                out = tr.translate_raw("Hello world", "en", "vi")
            except Exception as e:  # noqa
                return False, f"khong fallback sang Libre: {type(e).__name__}: {e}"
        ok = (
            out == "Ban dich offline"
            and tr.cooldown.is_blocked("google")
            and tr.last_verification_url is not None
            and "translate.google.com/m" in (tr.last_verification_url or "")
        )
        return ok, f"out={out!r} last_url={tr.last_verification_url}"


def t_google_429_then_verified_retries_google():
    """R1-429 (E27): sau mark_google_verified(), lan dich sau PHAI goi
    lai Google (khong bi chan vinh vien boi co xac minh); dich duoc
    thi last_verification_url tro ve None."""
    calls = {"n": 0}

    def fake_get(url, params=None, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return FakeResp(429, "Too Many Requests")
        return FakeResp(200, '<html><body><div class="t0">Xin ch\xe0o</div></body></html>')

    with (
        _isolate.tempdir() as d,
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(side_effect=RuntimeError("down")),
    ):
        tr = _mk_translator(d)
        try:
            tr.translate_raw("Hello", "en", "vi")
        except AllProvidersBlocked:
            pass
        except Exception as e:  # noqa
            return False, f"lan 1 sai loai loi: {type(e).__name__}: {e}"
        if not tr.cooldown.is_blocked("google"):
            return False, "lan 1: Google 429 khong bi cooldown"
        if tr.last_verification_url is None:
            return False, "lan 1: 429 khong dat last_verification_url"
        tr.mark_google_verified()
        if tr.cooldown.is_blocked("google"):
            return False, "mark_google_verified() khong xoa cooldown Google"
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"lan 2 khong dich duoc: {type(e).__name__}: {e}"
        ok = out == "Xin chào" and calls["n"] >= 2 and tr.last_verification_url is None
        return ok, f"out={out!r} so_lan_goi_google={calls['n']} last_url={tr.last_verification_url}"


def t_google_success():
    html1 = '<html><body><div class="t0">Xin ch\xe0o</div></body></html>'
    html2 = '<html><body><div class="result-container">Xin ch\xe0o</div></body></html>'
    with patch("requests.get", return_value=FakeResp(200, html1)):
        a = T._google_translate("Hello", "en", "vi")
    with patch("requests.get", return_value=FakeResp(200, html2)):
        b = T._google_translate("Hello", "en", "vi")
    return a == "Xin chào" and b == "Xin chào", f"t0={a!r} result-container={b!r}"


def t_google_no_result_not_captcha():
    # Trang 200 binh thuong nhung khong co ket qua -> loi chung, KHONG
    # duoc bao CAPTCHA (tranh hien hop xac minh vo co).
    with patch("requests.get", return_value=FakeResp(200, "<html><body>empty page</body></html>")):
        try:
            T._google_translate("Hello", "en", "vi")
            return False, "khong raise khi khong co ket qua"
        except Exception as e:  # noqa
            ok = type(e).__name__ != "GoogleVerificationNeeded"
            return ok, f"{type(e).__name__}: {str(e)[:100]}"


def t_google_429_message_has_retry_time():
    """R4 (task 4): Google 429 -> loi gop phai noi ro gio mo chan
    (HH:MM) + canh bao bam som se bi chan tiep, de user biet 'IP dang
    bi chan, thu lai luc may' thay vi chi 'chan 600s'."""
    with (
        _isolate.tempdir() as d,
        patch.object(T, "_google_translate", side_effect=T.RateLimitedError("Google 429")),
        _fallback_patch(side_effect=RuntimeError("down")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
    ):
        tr = _mk_translator(d)
        try:
            tr.translate_raw("Hello", "en", "vi")
            return False, "khong raise khi tat ca provider loi"
        except AllProvidersBlocked as e:
            msg = str(e)
            ok = (
                "E-NET-01" in msg
                and re.search(r"\d{2}:\d{2}", msg) is not None
                and "tạm chặn — tự thử lại lúc" in msg
                and "HTTP" not in msg
                and "429" not in msg
            )
            return ok, f"msg={msg[:220]!r}"
        except Exception as e:  # noqa
            return False, f"sai loai loi: {type(e).__name__}: {str(e)[:120]}"


def t_all_blocked_message_has_no_verification_url_or_book_text():
    """V-02 (R1, 09:37): message AllProvidersBlocked KHONG duoc nhung
    URL xac minh (chua q=<doan sach>) - URL chi nam trong thuoc tinh
    verification_url (GUI mo trinh duyet tu do). Message co URL + doan
    sach se lo noi dung sach ra hop loi / bao cao."""
    secret = "Bi mat y khoa amoxicillin 500mg khong duoc lo"
    with (
        _isolate.tempdir() as d,
        patch.object(T, "_google_translate", side_effect=T.RateLimitedError("Google 429")),
        _fallback_patch(side_effect=RuntimeError("down")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
    ):
        tr = _mk_translator(d)
        try:
            tr.translate_raw(secret, "en", "vi")
            return False, "khong raise khi tat ca provider loi"
        except AllProvidersBlocked as e:
            msg = str(e)
            ok = (
                "translate.google.com" not in msg
                and "amoxicillin" not in msg
                and "google.com" not in msg
                and getattr(e, "verification_url", None)
                and getattr(tr, "last_verification_url", None)
            )
            return bool(
                ok
            ), f"msg={msg[:200]!r} url_set={bool(getattr(e, 'verification_url', None))}"
        except Exception as e:  # noqa
            return False, f"sai loai loi: {type(e).__name__}: {str(e)[:120]}"


def t_libre_error_truncated():
    """UIC: LibreTranslate da AN HOAN TOAN - _libre_translate (ma cu) luon raise
    cau ngan, KHONG goi mang (thay test cat loi dai cua may chu rieng)."""
    import requests

    seen = []

    def _rec(*a, **kw):
        seen.append(a[:1])
        raise AssertionError("khong duoc goi mang")

    with patch.object(requests, "post", side_effect=_rec), patch.object(requests, "get", side_effect=_rec):
        try:
            T._libre_translate("Hello", "en", "vi", "https://libre.tu-host.local")
            return False, "khong raise"
        except RuntimeError as e:
            msg = str(e)
    ok = not seen and len(msg) <= 150 and "libre.tu-host.local" not in msg
    return ok, f"len(msg)={len(msg)} calls={seen} msg={msg!r}"


def t_libre_empty_json_truncated():
    """UIC: settings cu chon Libre + URL -> dich bang Google, 0 lan goi Libre."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d, provider="libretranslate")
        LIBRE_HITS.clear()
        with (
            patch.object(T, "_google_translate", side_effect=lambda t, s, dst: "ban google"),
            patch.object(T, "_libre_translate", side_effect=_libre_trip),
        ):
            out = tr.translate_raw("Hello", "en", "vi")
    return out == "ban google" and not LIBRE_HITS, f"out={out!r} libre={LIBRE_HITS}"


def t_verification_url_truncates_long_q():
    """R4 (09:37): URL xac minh voi block dai 500 ky tu -> q chi con
    <=100 ky tu (URL ngan, copy duoc trong hop bao cao); block ngan
    van giu nguyen."""
    from urllib.parse import parse_qs, urlparse

    long_text = "A" * 500
    url = T.build_google_verification_url(long_text, "en", "vi")
    q_long = parse_qs(urlparse(url).query).get("q", [""])[0]
    short_text = "Hello, thế giới! 100%"
    url2 = T.build_google_verification_url(short_text, "en", "vi")
    q_short = parse_qs(urlparse(url2).query).get("q", [""])[0]
    ok = len(q_long) == 100 and q_short == short_text and len(url) < 300
    return ok, f"len(q_long)={len(q_long)} len(url)={len(url)} q_short={q_short!r}"


def t_enet03_action_mentions_reported_time():
    """v1.6.6 (Buoc 4, C2/C3): hanh dong E-NET-03 phai phan biet voi
    E-NET-01 (tat ca bi chan -> app TU dich tiep khi het chan, khong
    phai "cho den gio app bao" nhu truoc) va kem nut Tiep tuc dich."""
    from app.error_codes import ERROR_CODES

    action = ERROR_CODES["E-NET-03"]["action"]
    ok = "tự dịch tiếp" in action and "Tiếp tục dịch" in action
    return ok, f"action={action!r}"


# ------------------------------------------------------------------ LibreTranslate
def t_libre_settings_url_works():
    """UIC: URL Libre rieng trong settings cu KHONG duoc dung (khong post)."""
    import requests

    seen = []

    def _rec(*a, **kw):
        seen.append(a[:1])
        raise AssertionError("khong duoc goi mang")

    with patch.object(requests, "post", side_effect=_rec), patch.object(requests, "get", side_effect=_rec):
        with _isolate.tempdir() as d:
            tr = _mk_translator(d)
            chain = tr._provider_chain()
            try:
                tr._call_provider("libretranslate", "Hello", "en", "vi")
                r = "khong raise"
            except AssertionError:
                raise
            except Exception as e:  # noqa
                r = type(e).__name__
    return not seen and "libretranslate" not in chain and r != "khong raise", f"chain={chain} r={r} calls={seen}"


def t_libre_settings_url_down():
    """UIC: Google sap + URL Libre cu -> KHONG thu Libre (du phong = offline)."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        LIBRE_HITS.clear()
        with (
            patch.object(T, "_google_translate", side_effect=RuntimeError("google off")),
            _fallback_patch(return_value="Ban dich offline"),
        ):
            out = tr.translate_raw("Hello", "en", "vi")
    return out == "Ban dich offline" and not LIBRE_HITS, f"out={out!r} libre={LIBRE_HITS}"


def t_libre_no_url_fails_fast_no_network():
    """UIC: _libre_translate khong URL cung raise ngay, KHONG goi mang."""
    import requests

    seen = []

    def _rec(*a, **kw):
        seen.append(a[:1])
        raise AssertionError("khong duoc goi mang")

    with patch.object(requests, "post", side_effect=_rec), patch.object(requests, "get", side_effect=_rec):
        try:
            T._libre_translate("Hello", "en", "vi", "")
            return False, "khong raise"
        except AssertionError:
            raise
        except Exception as e:  # noqa
            return not seen and "Google" in str(e), f"msg={str(e)[:160]!r}"


def t_libre_removed_no_url_not_in_chain():
    """UIC: co hay khong co URL -> 'libretranslate' KHONG BAO GIO trong chuoi."""
    with _isolate.tempdir() as d:
        tr_no = _mk_translator_no_libre_url(d)
        tr_yes = _mk_translator(d)
        tr_pri = _mk_translator(d, provider="libretranslate")
        chains = [t._provider_chain() for t in (tr_no, tr_yes, tr_pri)]
        ok = all("libretranslate" not in c for c in chains) and chains[2][0] == "google"
        return ok, f"khong URL: {chains[0]} | co URL: {chains[1]} | Libre chinh: {chains[2]}"


def _mk_translator_no_libre_url(d):
    """Translator giong _mk_translator nhung KHONG co libretranslate_url
    (mo phong cai dat mac dinh moi sau v1.6.6)."""
    settings = {
        "translate_provider": "google",
        "translate_delay": 0,
        "translate_free_only": True,
        "libretranslate_url": "",
    }
    return T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))


# ------------------------------------------------------------------ Argos / offline
def t_argos_unavailable_honest():
    # v1.6.6: dich offline (ctranslate2) luon co trong exe; may chay tu
    # source thieu thu vien -> gia lap bang patch, chain khong duoc nhan.
    with patch.object(T.Translator, "_argos_available", staticmethod(lambda: False)):
        with _isolate.tempdir() as d:
            tr = _mk_translator(d)
            ok = "argos" not in tr._provider_chain()
    return ok, "thieu thu vien offline -> chain khong co offline fallback"


def t_offline_available_last_in_chain():
    with patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)):
        with _isolate.tempdir() as d:
            tr = _mk_translator(d)
            chain = tr._provider_chain()
    return chain[-1] == "argos" and chain[0] == "google", f"chain={chain}"


def t_offline_auto_failover_all_online_down():
    """v1.6.6: Google 429 (Libre khong vao duoc) -> TU DONG dich offline, 0 thao
    tac nguoi dung, bao GUI 1 lan qua on_offline."""
    calls = []
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        tr.on_offline = lambda: calls.append(1)
        with (
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
            patch.object(T, "_google_translate", side_effect=RuntimeError("429 Too Many Requests")),
            patch.object(
                T, "_argos_translate", side_effect=lambda t, s, d2, terms=None: "OFF:" + t
            ),
        ):
            out1 = tr.translate_raw("Hello world", "en", "vi")
            out2 = tr.translate_raw("Second", "en", "vi")
    ok = (
        out1 == "OFF:Hello world"
        and out2 == "OFF:Second"
        and tr.last_provider == "argos"
        and tr.stats.get("offline") == 2
        and calls == [1]
    )
    return (
        ok,
        f"out={out1!r},{out2!r} last={tr.last_provider} stats={tr.stats.get('offline')} calls={calls}",
    )


def t_offline_only_setting():
    with _isolate.tempdir() as d:
        settings = {
            "translate_provider": "google",
            "translate_delay": 0,
            "offline_only": True,
            "libretranslate_url": "",
        }
        tr = T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))
        with (
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
            patch.object(T, "_google_translate", side_effect=AssertionError("KHONG duoc goi mang")),
            patch.object(
                T, "_argos_translate", side_effect=lambda t, s, d2, terms=None: "OFF:" + t
            ),
        ):
            chain = tr._provider_chain()
            out = tr.translate_raw("Hello", "en", "vi")
    return chain == ["argos"] and out == "OFF:Hello", f"chain={chain} out={out!r}"


def t_offline_gets_pre_glossary_text_and_terms():
    """translate_paragraph: engine offline nhan text CHUA chen ban dich tu
    dien (cau tron Anh-Viet lam hong mo hinh) + tu dien y khoa."""
    seen = {}

    def fake(text, src, dst, terms=None):
        seen["text"], seen["terms"] = text, terms
        # fix45 prov: text gui di gio la ban goc thuan -> tra y nguyen se bi
        # coi la "chua dich" (E-TR-01); tra 1 ban dich gia.
        return "Suy tim thường gặp."

    with _isolate.tempdir() as d:
        settings = {"translate_provider": "google", "translate_delay": 0, "offline_only": True}
        tr = T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))
        with (
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
            patch.object(T, "_argos_translate", side_effect=fake),
        ):
            tr.translate_paragraph("Heart failure is common.", "en", "vi", {}, "medical")
    t = seen.get("text", "")
    terms = seen.get("terms") or {}
    ok = "Heart failure" in t and "suy tim" not in t and terms.get("heart failure") == "suy tim"
    return ok, f"text={t!r} n_terms={len(terms)}"


def t_all_blocked_mentions_no_offline():
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            patch.object(T, "_google_translate", side_effect=RuntimeError("429 Too Many Requests")),
            _fallback_patch(side_effect=RuntimeError("429 Too Many Requests")),
            patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
        ):
            try:
                tr.translate_raw("Hello world", "en", "vi")
                return False, "khong raise khi tat ca sap"
            except AllProvidersBlocked as e:
                msg = str(e)
                ok = ("argos" in msg.lower() or "offline" in msg.lower()) and getattr(
                    e, "verification_url", None
                )
                return ok, f"msg={msg[:220]}"
            except Exception as e:  # noqa
                return False, f"sai loai: {type(e).__name__}: {str(e)[:150]}"


# ------------------------------------------------------------------ verification URL / browser
def t_verification_url_builder():
    url = T.build_google_verification_url("Hello, thế giới! 100%", "en", "vi")
    from urllib.parse import parse_qs, urlparse

    q = parse_qs(urlparse(url).query)
    ok = (
        url.startswith("https://translate.google.com/m?")
        and q.get("sl") == ["en"]
        and q.get("tl") == ["vi"]
        and q.get("q") == ["Hello, thế giới! 100%"]
    )
    return ok, f"url={url}"


def t_open_verification_browser():
    with patch("webbrowser.open", return_value=True) as m:
        ok = T.open_verification_in_browser("https://translate.google.com/m?sl=en&tl=vi&q=Hello")
        called = m.call_count == 1 and "translate.google.com/m" in m.call_args[0][0]
    return bool(ok) and called, f"ok={ok} called={called}"


# ------------------------------------------------------------------ E2E: chay muot
def t_e2e_smooth_run():
    """Kich ban chap nhan: Google 429 -> xac minh trinh duyet -> user xac
    nhan -> dich lai block loi THANH CONG;
    Libre URL rieng dich duoc; tat ca sap -> bao ro + tiep tuc
    duoc sau khi provider hoi."""
    details = []

    def sub(name, cond, extra=""):
        details.append((name, cond, extra))
        return cond

    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        state = {"google": "429", "libre": "down"}

        def fake_google(text, src, dst):
            if state["google"] == "429":
                raise RuntimeError("429 Too Many Requests")
            if state["google"] == "captcha":
                raise T.GoogleVerificationNeeded(
                    "Google yeu cau xac minh",
                    verification_url=T.build_google_verification_url(text, src, dst),
                )
            if state["google"] == "ok":
                return "Xin chào thế giới"
            raise RuntimeError("google off")

        def fake_libre(text, src, dst, url):
            if state["libre"] == "down":
                raise ConnectionError("khong vao duoc LibreTranslate")
            return "Xin chào thế giới"

        with (
            patch.object(T, "_google_translate", side_effect=fake_google),
            _fallback_patch(side_effect=fake_libre),
            patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
        ):
            # S1: Google 429 + Libre sap -> AllProvidersBlocked
            # kem verification_url de mo trinh duyet.
            try:
                tr.translate_raw("Hello world", "en", "vi")
                sub("E2E S1: tat ca sap -> AllProvidersBlocked", False, "khong raise")
            except AllProvidersBlocked as e:
                msg = str(e)
                sub(
                    "E2E S1: tat ca sap -> AllProvidersBlocked",
                    "google" in msg and "Dịch offline" in msg and "libre" not in msg.lower() and "mymemory" not in msg,
                    f"msg={msg[:180]}",
                )
                sub(
                    "E2E S1: kem verification_url de mo trinh duyet",
                    bool(getattr(e, "verification_url", None))
                    and "translate.google.com/m" in e.verification_url,
                    f"url={getattr(e, 'verification_url', None)}",
                )
                sub(
                    "E2E S1: google bi cooldown",
                    tr.cooldown.is_blocked("google"),
                    f"remaining={tr.cooldown.remaining('google'):.0f}s",
                )
            except Exception as e:  # noqa
                sub(
                    "E2E S1: tat ca sap -> AllProvidersBlocked",
                    False,
                    f"sai loai: {type(e).__name__}",
                )

            # S2: user chon mo xac minh -> google tra CAPTCHA -> raise chuyen biet.
            tr.clear_provider_block("google")
            state["google"] = "captcha"
            try:
                tr.translate_raw("Hello world", "en", "vi")
                sub("E2E S2: CAPTCHA -> GoogleVerificationNeeded", False, "khong raise")
            except Exception as e:  # noqa
                sub(
                    "E2E S2: CAPTCHA -> GoogleVerificationNeeded",
                    type(e).__name__ == "GoogleVerificationNeeded"
                    and bool(getattr(e, "verification_url", None)),
                    f"{type(e).__name__}: {str(e)[:100]}",
                )

            # S3: user xac nhan da xac minh -> dich lai block loi THANH CONG.
            # Dung translate_paragraph de ban dich duoc luu vao TM (nhu
            # duong dich PDF that) - translate_raw khong ghi TM.
            ok_mark = tr.mark_google_verified()
            sub(
                "E2E S3: mark_google_verified() xoa cooldown",
                bool(ok_mark) and not tr.cooldown.is_blocked("google"),
            )
            state["google"] = "ok"
            try:
                out = tr.translate_paragraph("Hello world", "en", "vi")
                sub(
                    "E2E S3: dich lai block loi THANH CONG",
                    out == "Xin chào thế giới",
                    f"out={out!r}",
                )
            except Exception as e:  # noqa
                sub("E2E S3: dich lai block loi THANH CONG", False, f"{type(e).__name__}: {e}")

            # S3b: block da dich duoc luu cache - dich lai khong goi provider nua.
            state["google"] = "down"
            state["libre"] = "down"
            before = tr.stats["cache_hit"]
            out2 = tr.translate_paragraph("Hello world", "en", "vi")
            sub(
                "E2E S3b: block da dich lay tu cache, khong goi lai provider",
                out2 == "Xin chào thế giới" and tr.stats["cache_hit"] == before + 1,
                f"out={out2!r} cache_hit={tr.stats['cache_hit']}",
            )

    # S5: LibreTranslate URL rieng trong Cai dat dich duoc (mock).
    # v1.6.6 (Buoc 2): khong con mirror cong cong - S5 cu (chinh sap ->
    # mirror dich duoc) da xoa theo.
    # UIC: LibreTranslate AN HOAN TOAN -> settings cu chon Libre dich bang Google, 0 post.
    _posts = []
    with (
        _isolate.tempdir() as d,
        patch("requests.post", side_effect=lambda *a, **k: _posts.append(a[:1]) or FakeResp(200, "", {})),
        patch.object(T, "_google_translate", side_effect=lambda t, s, dst: "Xin chào"),
    ):
        tr = _mk_translator(d, provider="libretranslate")
        try:
            out = tr.translate_raw("Hello", "en", "vi")
            sub(
                "E2E S5: settings cu chon Libre -> dich bang Google, 0 lan goi Libre",
                out == "Xin chào" and not _posts, f"out={out!r} posts={_posts}"
            )
        except Exception as e:  # noqa
            sub(
                "E2E S5: settings cu chon Libre -> dich bang Google, 0 lan goi Libre", False,
                f"{type(e).__name__}: {e}"
            )

    # S6: tat ca sap -> bao ro; provider hoi -> tiep tuc dich duoc.
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        st = {"on": False}

        def flaky_google(text, src, dst):
            if not st["on"]:
                raise RuntimeError("429 Too Many Requests")
            return "Xin chào"

        def flaky_libre(text, src, dst, url):
            if not st["on"]:
                raise ConnectionError("down")
            return "Xin chào"

        with (
            patch.object(T, "_google_translate", side_effect=flaky_google),
            _fallback_patch(side_effect=flaky_libre),
            patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
        ):
            try:
                tr.translate_raw("Hello", "en", "vi")
                sub("E2E S6: tat ca sap -> bao ro rang", False, "khong raise")
            except AllProvidersBlocked as e:
                msg = str(e)
                sub(
                    "E2E S6: tat ca sap -> bao ro rang",
                    "google" in msg and "Dịch offline" in msg and "libre" not in msg.lower() and "mymemory" not in msg,
                    f"msg={msg[:160]}",
                )
            except Exception as e:  # noqa
                sub("E2E S6: tat ca sap -> bao ro rang", False, f"sai loai: {type(e).__name__}")
            # Provider hoi: xoa cooldown + dich lai duoc.
            st["on"] = True
            for p in ("google", "libretranslate"):
                tr.clear_provider_block(p)
            try:
                out = tr.translate_raw("Hello", "en", "vi")
                sub("E2E S6: provider hoi -> tiep tuc dich duoc", out == "Xin chào", f"out={out!r}")
            except Exception as e:  # noqa
                sub("E2E S6: provider hoi -> tiep tuc dich duoc", False, f"{type(e).__name__}: {e}")

    for name, ok, extra in details:
        check(name, ok, extra)
    return all(
        ok for _, ok, _ in details
    ), f"{sum(1 for _, ok, _ in details if ok)}/{len(details)} buoc con"


def t_c2_literal_slot_echo():
    """C-2 (R1): doan chua literal '__SD0__' - provider dich that
    (giu key, doi phan con lai) phai tra ve literal goc nguyen ven,
    lieu 1 lan. (Khong dung echo: M-2 coi echo la 'chua dich'.)"""
    text = "Take __SD0__ and amoxicillin 500 mg daily."
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with patch.object(
            T,
            "_google_translate",
            side_effect=lambda t, s, dst: (
                t.replace("Take", "Uong").replace(" and ", " va ").replace("daily.", "hang ngay.")
            ),
        ):
            out = tr.translate_paragraph(text, "en", "vi", {}, "medical")
    ok = "__SD0__" in out and out.count("500 mg") == 1 and "amoxicillin" in out
    return ok, f"out={out!r}"


def t_c2_url_nested_literal_echo():
    """C-2 (R1): URL chua literal '__SD1__' - provider dich that
    (giu key) phai tra ve URL nguyen ven, lieu 1 lan."""
    text = "Xem https://example.com/__SD1__ va uong amoxicillin 500 mg."
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with patch.object(
            T,
            "_google_translate",
            side_effect=lambda t, s, dst: t.replace("Xem", "See").replace("va uong", "and take"),
        ):
            out = tr.translate_paragraph(text, "en", "vi", {}, "medical")
    ok = "https://example.com/__SD1__" in out and out.count("500 mg") == 1
    return ok, f"out={out!r}"


def t_m2_verbatim_falls_back():
    """fix44 (thay M-2 cu): dich vu ONLINE tra y nguyen (ten rieng/tieu de/
    thuong hieu) -> CHAP NHAN, khong cascade sang provider sau (do that tren
    may user: bia sach thanh E-NET-03 0%)."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            patch.object(T, "_google_translate", side_effect=lambda t, s, dst: t),
            _fallback_patch(return_value="KHONG DUOC GOI"),
        ):
            out = tr.translate_raw("ELSEVIER Saunders", "en", "vi")
        return out == "ELSEVIER Saunders", f"out={out!r}"


def t_m2_verbatim_all_providers_blocked():
    """fix44: chi dich OFFLINE tra y nguyen moi bi coi la loi E-TR-01
    (online tra y nguyen = chap nhan)."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        tr.settings["offline_only"] = True
        with patch.object(T, "_argos_translate", side_effect=lambda t, s, dst, terms=None: t):
            try:
                out = tr.translate_raw("Hello world, this is a test.", "en", "vi")
                return False, f"offline y nguyen ma khong raise: {out!r}"
            except AllProvidersBlocked as e:
                return "E-TR-01" in str(e), f"msg={str(e)[:150]}"
            except Exception as e:  # noqa
                return False, f"sai loai: {type(e).__name__}: {e}"


def t_m2_numbers_only_verbatim_ok():
    """M-2 (R1): doan chi co so/ma tra ve y nguyen la DUNG (khong
    co chu can dich) - khong bi coi la loi."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with patch.object(T, "_google_translate", side_effect=lambda t, s, dst: t):
            out = tr.translate_raw("500 mg, 120/80 mmHg", "en", "vi")
        return out == "500 mg, 120/80 mmHg", f"out={out!r}"


def t_m2_cjk_has_translatable_text():
    """M-2 (R1): doan CJK phai duoc coi la co chu can dich (de M-2
    bat duoc passthrough CJK)."""
    from app.quality import _has_translatable_text

    return _has_translatable_text("这是中文测试。"), "CJK khong duoc nhan la co chu can dich"


def t_libre_single_url_timeout_30():
    """UIC: Google 429 + URL Libre cu -> 0 lan requests.post (Libre an hoan toan)."""
    import requests

    seen = []

    def _post(url, *a, **kw):
        seen.append(url)
        raise requests.exceptions.ConnectionError("mock")

    with (
        _isolate.tempdir() as d,
        patch.object(requests, "post", side_effect=_post),
        patch.object(T, "_google_translate", side_effect=T.RateLimitedError("Google 429")),
        _fallback_patch(return_value="Ban dich offline"),
    ):
        tr = _mk_translator(d)
        out = tr.translate_raw("Hello world", "en", "vi")
    return out == "Ban dich offline" and not seen, f"out={out!r} posts={seen}"


def t_libre_primary_no_url_surfaces_error():
    """UIC: settings cu chon LibreTranslate lam dich vu CHINH (khong URL) ->
    dich vu chinh thanh Google; tat ca sap -> loi gop KHONG nhac Libre."""
    with _isolate.tempdir() as d:
        settings = {
            "translate_provider": "libretranslate",
            "translate_delay": 0,
            "translate_free_only": True,
            "libretranslate_url": "",
        }
        tr = T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))
        chain = tr._provider_chain()
        with (
            patch.object(T, "_google_translate", side_effect=RuntimeError("google off")),
            patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
        ):
            try:
                tr.translate_raw("Hello", "en", "vi")
                return False, "khong raise khi tat ca sap"
            except AllProvidersBlocked as e:
                msg = str(e)
                ok = "libretranslate" not in chain and chain[0] == "google" and "Libre" not in msg
                return ok, f"chain={chain} msg={msg[:200]!r}"
            except Exception as e:  # noqa
                return False, f"sai loai loi: {type(e).__name__}: {str(e)[:120]}"


def t_m3_retry_after_zero():
    """m-3 (R1): retry_after=0 / seconds=0 la 'chan 0 giay' hop le."""
    with _isolate.tempdir() as d:
        cd = T.ProviderCooldown(path=os.path.join(d, "cd.json"))
        cd.mark_blocked("google", retry_after=0)
        a = round(cd.remaining("google"))
        cd.mark_blocked("google", seconds=0)
        b = round(cd.remaining("google"))
    return a == 0 and b == 0, f"retry_after=0 -> {a}s, seconds=0 -> {b}s"


def t_m5_google_429_with_result():
    """m-5 (R1): Google 429 kem div ket qua -> tra ket qua, khong raise."""
    import requests

    class R:
        status_code = 429
        text = '<div class="t0">Xin chao</div>'
        url = "https://translate.google.com/m"

    with patch.object(requests, "get", return_value=R()):
        out = T._google_translate("Hello", "en", "vi")
    return out == "Xin chao", f"out={out!r}"


def t_m5_google_429_no_result():
    """m-5 (R1): Google 429 khong ket qua -> van RateLimitedError."""
    import requests

    class R:
        status_code = 429
        text = "<html>no result</html>"
        url = "https://translate.google.com/m"

    with patch.object(requests, "get", return_value=R()):
        try:
            T._google_translate("Hello", "en", "vi")
            return False, "khong raise"
        except T.RateLimitedError:
            return True, ""


def t_m4_verification_keeps_other_errors():
    """m-4 (R1): CAPTCHA + loi provider khac -> message kem ca 2, giu verification_url."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            patch.object(
                T,
                "_google_translate",
                side_effect=T.GoogleVerificationNeeded(
                    "Google yeu cau xac minh (CAPTCHA)",
                    verification_url="https://translate.google.com/?x=1",
                ),
            ),
            _fallback_patch(side_effect=RuntimeError("Libre down")),
            patch.object(T, "_argos_translate", side_effect=RuntimeError("argos off")),
        ):
            try:
                tr.translate_raw("Hello world, this is a test.", "en", "vi")
                return False, "khong raise"
            except T.GoogleVerificationNeeded as e:
                msg = str(e)
                ok = "CAPTCHA" in msg and "argos off" in msg and "Libre" not in msg
                ok = ok and e.verification_url == "https://translate.google.com/?x=1"
                return ok, f"msg={msg[:160]}"


def t_m9_all_blocked_logged():
    """m-9 (R1): tat ca provider bi chan truoc khi thu -> log co
    E-NET-03, khong chua noi dung dich."""
    import app.error_codes as EC

    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        tr.cooldown = T.ProviderCooldown(path=os.path.join(d, "cd.json"))
        logp = os.path.join(d, "sachdich.log")
        for p in ("google", "libretranslate", "argos"):
            tr.cooldown.mark_blocked(p, seconds=600)
        with patch.object(EC, "DEFAULT_LOG_PATH", logp):
            try:
                tr.translate_raw("Hello world, this is a test.", "en", "vi")
            except T.AllProvidersBlocked:
                pass
        content = open(logp, encoding="utf-8").read() if os.path.exists(logp) else ""
    ok = "E-NET-03" in content and "Hello world" not in content
    return ok, f"log={content[:160]!r}"


def t_m1_abbr_and_list_numbers():
    """m-1 (R1): viet tat moi khong tach chunk; so danh sach khong
    troi cuoi chunk."""
    long1 = (
        "The meeting at 9 a.m. in the U.S.A. was chaired by Dr. Smith, Ph.D., "
        "who said approx. 200 people attended the conference on Monday. " * 3
    )
    ch1 = T._split_chunks(long1, 200)
    ok1 = any("approx. 200" in c for c in ch1) and not any(
        c.rstrip().endswith(("a.m.", "U.S.A.", "Ph.D.", "approx.")) for c in ch1
    )
    long2 = (
        "1. Take the medicine in the morning with water and food every day. "
        "2. Rest for two hours after lunch and avoid heavy work today. "
        "3. Call the doctor immediately if fever rises above thirty eight. " * 2
    )
    ch2 = T._split_chunks(long2, 120)
    ok2 = ch2[1].startswith("2. Rest") and not any(
        c.rstrip().endswith((" 2.", " 3.", " 1.")) for c in ch2
    )
    return ok1 and ok2, f"ch1={len(ch1)} ch2={[c[:40] for c in ch2[:3]]}"


def _only_google():
    """fix44: ban dich hong -> translator thu dich vu KE TIEP 1 lan. Test C-3
    kiem lop kiem tra cua 1 dich vu -> chan moi dich vu khac (khong goi mang
    / mo hinh offline that)."""
    import contextlib

    st = contextlib.ExitStack()
    for name in ("_libre_translate", "_argos_translate"):
        st.enter_context(patch.object(T, name, side_effect=RuntimeError("down")))
    return st


def t_c3_dropped_dose_raises_not_cached():
    """C-3 (R1): provider lam mat lieu -> translate_paragraph RAISE
    (E-NUM-01) va TUYET DOI khong luu vao TM."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            _only_google(),
            patch.object(T, "_google_translate", return_value="Uong thuoc moi ngay hai lan."),
        ):
            try:
                tr.translate_paragraph(
                    "Take amoxicillin 500 mg twice daily.", "en", "vi", {}, "medical"
                )
                return False, "khong raise khi mat lieu"
            except RuntimeError as e:
                ok = "E-NUM-01" in str(e) or "Thieu so" in str(e)
                cached = tr.tm.get(
                    "Take amoxicillin 500 mg twice daily.", "en", "vi", "medical", {}
                )
                return ok and cached is None, f"e={str(e)[:80]} cached={cached!r}"


def t_c3_leftover_placeholder_raises_not_cached():
    """C-3 (R1): provider giu placeholder lech dang '__SD0' -> RAISE
    (E-PLACE-01), khong luu TM."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            _only_google(),
            patch.object(T, "_google_translate", return_value="Uong __SD0 moi ngay."),
        ):
            try:
                tr.translate_paragraph("Take 500 mg daily.", "en", "vi", {}, "medical")
                return False, "khong raise khi sot placeholder"
            except RuntimeError as e:
                ok = "E-PLACE-01" in str(e)
                cached = tr.tm.get("Take 500 mg daily.", "en", "vi", "medical", {})
                return ok and cached is None, f"e={str(e)[:80]} cached={cached!r}"


def t_c3_doubled_placeholder_raises_not_cached():
    """C-3 (R1): provider nhan doi placeholder -> lieu nhan doi ->
    RAISE (E-PLACE-01), khong luu TM."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with (
            _only_google(),
            patch.object(T, "_google_translate", return_value="Uong __SD0__ va __SD0__ moi ngay."),
        ):
            try:
                tr.translate_paragraph("Take 500 mg daily.", "en", "vi", {}, "medical")
                return False, "khong raise khi nhan doi slot"
            except RuntimeError as e:
                ok = "E-PLACE-01" in str(e)
                cached = tr.tm.get("Take 500 mg daily.", "en", "vi", "medical", {})
                return ok and cached is None, f"e={str(e)[:80]} cached={cached!r}"


def t_c3_good_translation_cached():
    """C-3 (R1): dich tot (du lieu, du so) -> luu TM binh thuong."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        with patch.object(
            T, "_google_translate", return_value="Uong __SD1__ __SD0__ moi ngay hai lan."
        ):
            out = tr.translate_paragraph(
                "Take amoxicillin 500 mg twice daily.", "en", "vi", {}, "medical"
            )
            # tm.get phai dung cung key (M-1): provider='google',
            # medical_glossary=False nhu settings cua translator nay.
            cached = tr.tm.get(
                "Take amoxicillin 500 mg twice daily.",
                "en",
                "vi",
                "medical",
                {},
                False,
                "google",
            )
            ok = out == "Uong amoxicillin 500 mg moi ngay hai lan." and cached == out
            return ok, f"out={out!r} cached={cached!r}"


def t_m1_glossary_toggle_changes_key():
    """M-1 (R1): bat/tat medical_glossary (specialty general) phai
    doi key cache - khong tra ban dich cua cau hinh cu."""
    with _isolate.tempdir() as d:
        tm = T.TranslationMemory(os.path.join(d, "tm.db"))
        calls = {"n": 0}

        def fake(t, s, dst):
            calls["n"] += 1
            return f"[{t}]"

        base = {
            "translate_free_only": True,
            "translate_delay": 0,
            "libretranslate_url": "https://libre.tu-host.local",
        }
        s_on = dict(base, translate_provider="google", medical_glossary=True)
        s_off = dict(base, translate_provider="google", medical_glossary=False)
        tr_on = T.Translator(settings=s_on, tm=tm)
        tr_off = T.Translator(settings=s_off, tm=tm)
        with patch.object(T, "_google_translate", side_effect=fake):
            out_on = tr_on.translate_paragraph("The heart beats fast.", "en", "vi", {}, "general")
            n_on = calls["n"]
            out_off = tr_off.translate_paragraph("The heart beats fast.", "en", "vi", {}, "general")
        # fix45 prov: tu dien ap SAU khi dich (ban goc gui di thuan; fake
        # echo khong co 'tim' -> dich lai 1 lan voi placeholder => n_on=2).
        # Dieu can kiem: tat tu dien thi KHONG lay cache cua cau hinh bat
        # (phai goi dich that them >= 1 lan) va ket qua khac nhau.
        ok = n_on >= 1 and calls["n"] > n_on and out_on != out_off
        return ok, f"calls={calls['n']} (on={n_on}) on={out_on!r} off={out_off!r}"


def t_m1_provider_switch_changes_key():
    """M-1 (R1): doi provider phai doi key cache - khong tra ban
    dich cua provider cu."""
    with _isolate.tempdir() as d:
        tm = T.TranslationMemory(os.path.join(d, "tm.db"))
        base = {
            "translate_free_only": True,
            "translate_delay": 0,
            "libretranslate_url": "https://libre.tu-host.local",
        }
        tr1 = T.Translator(settings=dict(base, translate_provider="google"), tm=tm)
        tr2 = T.Translator(settings=dict(base, translate_provider="argos"), tm=tm)  # UIC: Libre da an
        with (
            patch.object(T, "_google_translate", side_effect=lambda t, s, dst: "ban google"),
            _fallback_patch(side_effect=lambda t, s, dst, terms=None: "ban offline"),
        ):
            out1 = tr1.translate_paragraph("Hello world", "en", "vi")
            out2 = tr2.translate_paragraph("Hello world", "en", "vi")
        ok = out1 == "ban google" and out2 == "ban offline"
        return ok, f"out1={out1!r} out2={out2!r}"


def t_m1_empty_cached_value_is_miss():
    """R1-A item 4: TM luu '' thi translate_paragraph phai dich lai
    (khong coi '' la cache hit)."""
    with _isolate.tempdir() as d:
        tr = _mk_translator(d)
        tr.tm.put("Hello world", "", "en", "vi", "general", {}, False, "google")
        with patch.object(T, "_google_translate", return_value="Xin chào"):
            out = tr.translate_paragraph("Hello world", "en", "vi")
        return out == "Xin chào", f"out={out!r}"


# ------------------------------------------------------------------ Browser backend (R5, v1.6.6)
from app.error_codes import VerificationDeferredError
from app.google_browser import (
    GoogleBrowserTimeoutError,
    GoogleBrowserUnavailableError,
)


class FakeBrowserWorker:
    """Worker trinh duyet gia cho test Translator: dich theo kich ban."""

    def __init__(self, script=None, on_verification_needed=None):
        self.script = script or {}
        self.on_verification_needed = on_verification_needed
        self.started = False
        self.closed = False
        self.start_calls = 0
        self.translate_calls = []
        self.cancel_calls = 0

    def start(self):
        self.start_calls += 1
        if self.script.get("__start__") == "unavailable":
            raise GoogleBrowserUnavailableError("fake: khong co WebView2")
        self.started = True
        return True

    def translate(self, text, src, dst, timeout=600.0, wait_timeout=None):
        self.translate_calls.append(text)
        action = self.script.get(text, ("ok", "Xin chào"))
        kind = action[0]
        if kind == "ok":
            return action[1]
        if kind == "verifying":
            if self.on_verification_needed:
                self.on_verification_needed("https://translate.google.com/m?sl=en&tl=vi&q=x")
            return action[1]
        if kind == "deferred":
            if self.on_verification_needed:
                self.on_verification_needed("https://translate.google.com/m?sl=en&tl=vi&q=x")
            raise VerificationDeferredError()
        if kind == "timeout":
            raise GoogleBrowserTimeoutError("het gio gia lap")
        if kind == "unavailable":
            raise GoogleBrowserUnavailableError("fake: worker chet")
        raise RuntimeError("script khong biet: " + kind)

    def cancel(self):
        self.cancel_calls += 1

    def close(self):
        self.closed = True


def _browser_factory(script, holder=None):
    """Factory tao FakeBrowserWorker; holder (neu co) giu instance de test kiem tra."""

    def make(on_verification_needed=None):
        w = FakeBrowserWorker(script=script, on_verification_needed=on_verification_needed)
        if holder is not None:
            holder.append(w)
        return w

    return make


def _mk_browser_translator(tmpdir, script, holder=None, provider="google"):
    settings = {
        "translate_provider": provider,
        "translate_free_only": True,
        "translate_delay": 0,
        "libretranslate_url": "https://libre.tu-host.local",
    }
    tm = T.TranslationMemory(os.path.join(tmpdir, "tm.db"))
    return T.Translator(
        settings=settings, tm=tm, browser_client_factory=_browser_factory(script, holder)
    )


def t_browser_worker_success():
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"Hello": ("ok", "Xin chào")})
    out = tr.translate_raw("Hello", "en", "vi")
    return (
        out == "Xin chào" and tr._last_google_via_browser is True,
        f"out={out!r} via_browser={tr._last_google_via_browser}",
    )


def t_browser_worker_verifying_sets_flag_then_clears():
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"Hello": ("verifying", "Xin chào")})
    out = tr.translate_raw("Hello", "en", "vi")
    ok = (
        out == "Xin chào"
        and tr.browser_verification_active is False
        and (tr.last_browser_verification_url or "").startswith("https://translate.google.com/m")
        and tr.last_verification_url is None  # khong roi sang duong requests
    )
    return (
        ok,
        f"out={out!r} active={tr.browser_verification_active} "
        f"url={tr.last_browser_verification_url!r}",
    )


def t_browser_worker_crash_falls_back_to_requests():
    d = tempfile.mkdtemp()
    holder = []
    tr = _mk_browser_translator(d, {"Hello": ("unavailable",)}, holder)
    google_html = '<div class="t0">Xin chào</div>'
    with patch("requests.get", return_value=FakeResp(200, google_html)):
        out = tr.translate_raw("Hello", "en", "vi")
    ok = (
        out == "Xin chào"
        and tr._last_google_via_browser is False
        and bool(holder)
        and holder[0].closed  # worker chet duoc dong sach
    )
    return ok, f"out={out!r} via_browser={tr._last_google_via_browser}"


def t_browser_worker_start_fails_falls_back_to_requests():
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"__start__": "unavailable"})
    google_html = '<div class="t0">Xin chào</div>'
    with patch("requests.get", return_value=FakeResp(200, google_html)):
        out = tr.translate_raw("Hello", "en", "vi")
    return out == "Xin chào" and tr._last_google_via_browser is False, f"out={out!r}"


def t_browser_worker_deferred_tries_next_provider():
    # FIXC5 (2026-12-09, §18-L5a): co "de sau" chi co nghia khi chinh sach la
    # "ask" (user thay hop xac minh, bam "De sau"). Suite nay dat
    # DEFAULT_POLICY = "offline" (dau file) nen translator tran co
    # effective() == "offline" -> verification_abort_reason() == "offline" ->
    # _on_browser_verifying cat ngay lan cho xac minh, doan dich offline,
    # KHONG danh dau "de sau" (nua sau ham nay kiem hanh vi moi do).
    # De kiem dung ky vong cu: dat "ask" cho rieng translator nay; khi cong
    # N3 hoi (on_online_unavailable) mo phong user chon "Dich offline ngay"
    # (choose_offline_now) - khong co lua chon nay cong cho Google vo han
    # (probe lai Google -> lai deferred). Chi "ask" tran thoi thi treo.
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"Hello": ("deferred",)})
    tr.settings["offline_fallback_policy"] = "ask"

    def _choose_offline_now(reason, retry_at):
        tr.choose_offline_now()

    tr.on_online_unavailable = _choose_offline_now
    tr.on_offline_decision = _choose_offline_now

    with _fallback_patch(return_value="Xin chào"):
        out = tr.translate_raw("Hello", "en", "vi")
    ok_ask = out == "Xin chào" and tr.verification_deferred is True
    detail_ask = f"ask: out={out!r} deferred={tr.verification_deferred}"

    # FIXC5: chinh sach offline DA NHO (mac dinh cua suite) -> worker bao
    # trang xac minh thi lan cho bi cat ngay, doan dich offline (last_provider
    # argos, stats offline +1 - lop tren dung so nay de ghi viec nang cap),
    # KHONG danh dau "de sau", Google bi chan trong bo nho cho dot nay.
    # translate_raw KHONG tu ghi PendingUpgrades (viec nang cap do lop xuat
    # file ghi tu bao cao offline); o day chi kiem cac dau hieu doan da di
    # offline ma translate_raw ghi nhan duoc.
    d2 = tempfile.mkdtemp()
    tr2 = _mk_browser_translator(d2, {"Hello": ("deferred",)})
    eff2 = tr2.online_policy.effective()
    with _fallback_patch(return_value="Xin chào"):
        out2 = tr2.translate_raw("Hello", "en", "vi")
    ok_off = (
        eff2 == "offline"
        and out2 == "Xin chào"
        and tr2.verification_deferred is False
        and tr2.last_provider == "argos"
        and tr2.stats.get("offline", 0) >= 1
        and tr2.browser_block.is_blocked("google")
    )
    detail_off = (
        f"offline: policy={eff2} out={out2!r} deferred={tr2.verification_deferred} "
        f"last_provider={tr2.last_provider} offline={tr2.stats.get('offline')} "
        f"browser_block={tr2.browser_block.is_blocked('google')}"
    )
    return ok_ask and ok_off, f"{detail_ask} | {detail_off}"


def t_browser_worker_timeout_is_rate_limited_no_url():
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"Hello": ("timeout",)})
    with (
        _fallback_patch(side_effect=RuntimeError("libre down")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("no argos")),
    ):
        try:
            tr.translate_raw("Hello", "en", "vi")
            return False, "khong raise khi tat ca loi"
        except AllProvidersBlocked as e:
            msg = str(e)
            ok = (
                "hết thời gian chờ xác minh" in msg
                and "IP bi chan" not in msg
                and "mo hop xac minh" not in msg
                and getattr(e, "verification_url", None) is None
                # fix45 (VI NetworkBlock() rieng): chan trong bo nho phien
                # trinh duyet, khong ghi cooldown dung chung.
                and tr.browser_block.is_blocked("google")
                and not tr.cooldown.is_blocked("google")
            )
            return (
                ok,
                f"msg={msg[:160]!r} url={getattr(e, 'verification_url', None)!r}",
            )
        except Exception as e:  # noqa
            return False, f"{type(e).__name__}: {e}"


def t_browser_real_worker_unavailable_falls_back():
    # Worker THAT tren Linux (khong WebView2): spawn loi ~0.4s roi
    # fallback duong requests - chung minh tich hop that, khong chi mock.
    d = tempfile.mkdtemp()
    settings = {
        "translate_provider": "google",
        "translate_free_only": True,
        "translate_delay": 0,
        "libretranslate_url": "https://libre.tu-host.local",
    }
    tm = T.TranslationMemory(os.path.join(d, "tm.db"))
    tr = T.Translator(settings=settings, tm=tm)
    google_html = '<div class="t0">Xin chào</div>'
    with patch("requests.get", return_value=FakeResp(200, google_html)):
        out = tr.translate_raw("Hello", "en", "vi")
    return out == "Xin chào" and tr._last_google_via_browser is False, f"out={out!r}"


def t_browser_close_worker_called():
    d = tempfile.mkdtemp()
    holder = []
    tr = _mk_browser_translator(d, {"Hello": ("ok", "Xin chào")}, holder)
    tr.translate_raw("Hello", "en", "vi")
    ok1 = bool(holder) and holder[0].started and not holder[0].closed
    tr.close_browser_worker()
    ok2 = holder[0].closed
    tr.close_browser_worker()  # goi lai duoc
    return bool(ok1 and ok2), f"started/closed={holder[0].started}/{holder[0].closed}"


def t_browser_cancel_browser_verification():
    d = tempfile.mkdtemp()
    holder = []
    tr = _mk_browser_translator(d, {"Hello": ("ok", "Xin chào")}, holder)
    tr.translate_raw("Hello", "en", "vi")
    tr.cancel_browser_verification()
    ok = holder[0].cancel_calls == 1 and tr.verification_deferred is True
    return ok, f"cancel={holder[0].cancel_calls} deferred={tr.verification_deferred}"


# ------------------------------------------------------------------ Failover tu dong (v1.6.6, 11:30)
# Moi kieu loi cua 1 provider deu phai chuyen NGAY sang provider tiep
# theo, 0 thao tac cua user. Dung duong requests (patch
# _BROWSER_WORKER_BROKEN=True de khong spawn worker that trong test).
import requests as _requests


def _mk_req_translator(tmpdir):
    return _mk_translator(tmpdir)


def _failover_ctx():
    return patch.object(T, "_BROWSER_WORKER_BROKEN", True)


def t_failover_google_timeout_to_libre():
    """fix45: mat mang Google -> cho theo lich VI OutageBackoff (5-10-20-40-60 s,
    PATIENCE 120 s - cho GIA LAP, ghi lai) roi Libre (URL rieng) dich dung doan do;
    khong ghi cooldown (mat mang khong phai bi chan)."""
    google_calls = []

    def fake_get(url, params=None, **kw):
        if "google.com" in url:
            google_calls.append(1)
            raise _requests.exceptions.ConnectTimeout("het gio gia lap")
        raise AssertionError(f"GET ngoai Google: {url}")

    with (
        _isolate.tempdir() as d,
        _failover_ctx(),
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(return_value="Xin chào"),
    ):
        tr = _mk_req_translator(d)
        OUTAGE_SLEEPS.clear()
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"khong chuyen sang Libre: {type(e).__name__}: {e}"
        waited = sum(OUTAGE_SLEEPS)
        ok = (
            out == "Xin chào"
            and waited >= GBt.GOOGLE_OUTAGE.PATIENCE
            and len(google_calls) >= 2
            and not tr.cooldown.is_blocked("google")
        )
        return ok, f"out={out!r} cho={waited:.0f}s lich={OUTAGE_SLEEPS} google_calls={len(google_calls)}"


def t_failover_google_conn_error_to_libre():
    """fix45: mat mang Google -> cho theo lich VI OutageBackoff (5-10-20-40-60 s,
    PATIENCE 120 s - cho GIA LAP, ghi lai) roi Libre (URL rieng) dich dung doan do;
    khong ghi cooldown (mat mang khong phai bi chan)."""
    google_calls = []

    def fake_get(url, params=None, **kw):
        if "google.com" in url:
            google_calls.append(1)
            raise _requests.exceptions.ConnectionError("DNS gia lap")
        raise AssertionError(f"GET ngoai Google: {url}")

    with (
        _isolate.tempdir() as d,
        _failover_ctx(),
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(return_value="Xin chào"),
    ):
        tr = _mk_req_translator(d)
        OUTAGE_SLEEPS.clear()
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"khong chuyen sang Libre: {type(e).__name__}: {e}"
        waited = sum(OUTAGE_SLEEPS)
        ok = (
            out == "Xin chào"
            and waited >= GBt.GOOGLE_OUTAGE.PATIENCE
            and len(google_calls) >= 2
            and not tr.cooldown.is_blocked("google")
        )
        return ok, f"out={out!r} cho={waited:.0f}s lich={OUTAGE_SLEEPS} google_calls={len(google_calls)}"


def t_failover_google_empty_to_libre():
    """fix45 (VI GLITCH_ATTEMPTS=3): trang khong co ket qua -> gui lai 3 lan
    (cho 1 s, 2 s - gia lap) roi Libre (URL rieng)."""
    google_calls = []

    def fake_get(url, params=None, **kw):
        if "google.com" in url:
            google_calls.append(1)
            return FakeResp(200, "<html><body>khong co ket qua</body></html>")
        raise AssertionError(f"GET ngoai Google: {url}")

    with (
        _isolate.tempdir() as d,
        _failover_ctx(),
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(return_value="Xin chào"),
    ):
        tr = _mk_req_translator(d)
        GLITCH_SLEEPS.clear()
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"khong chuyen sang Libre: {type(e).__name__}: {e}"
        ok = out == "Xin chào" and len(google_calls) == 3 and GLITCH_SLEEPS == [1.0, 2.0]
        return ok, f"out={out!r} google_calls={len(google_calls)} cho={GLITCH_SLEEPS}"


def t_failover_google_captcha_to_libre():
    def fake_get(url, params=None, **kw):
        if "google.com" in url:
            return FakeResp(200, CAPTCHA_HTML)
        raise AssertionError(f"GET ngoai Google: {url}")

    with (
        _isolate.tempdir() as d,
        _failover_ctx(),
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(return_value="Xin chào"),
    ):
        tr = _mk_req_translator(d)
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"khong chuyen sang Libre: {type(e).__name__}: {e}"
        ok = (
            out == "Xin chào"
            and tr.cooldown.is_blocked("google")
            and tr.last_verification_url is not None
        )
        return ok, f"out={out!r} blocked={tr.cooldown.is_blocked('google')}"


def t_failover_browser_timeout_to_libre():
    d = tempfile.mkdtemp()
    tr = _mk_browser_translator(d, {"Hello": ("timeout",)})
    with _fallback_patch(return_value="Ban dich offline"):
        try:
            out = tr.translate_raw("Hello", "en", "vi")
        except Exception as e:  # noqa
            return False, f"khong chuyen sang Libre: {type(e).__name__}: {e}"
    # fix45 (port VI NetworkBlock() rieng cho phien trinh duyet): het 600 s
    # cho xac minh -> Google bi chan TRONG BO NHO cua phien nay (cac doan sau
    # bo qua Google), KHONG ghi cooldown dung chung (file) cua duong requests.
    ok = (
        out == "Ban dich offline"
        and tr.browser_block.is_blocked("google")
        and not tr.cooldown.is_blocked("google")
        and tr.last_verification_url is None  # duong browser: khong mo hop he thong
    )
    return ok, (
        f"out={out!r} browser_block={tr.browser_block.is_blocked('google')} "
        f"disk={tr.cooldown.is_blocked('google')}"
    )


def t_failover_all_mixed_errors_blocked_clean():
    def fake_get(url, params=None, **kw):
        if "google.com" in url:
            raise _requests.exceptions.ConnectTimeout("het gio gia lap")
        raise AssertionError(f"GET ngoai Google: {url}")

    with (
        _isolate.tempdir() as d,
        _failover_ctx(),
        patch("requests.get", side_effect=fake_get),
        _fallback_patch(side_effect=RuntimeError("libre down")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("no argos")),
    ):
        tr = _mk_req_translator(d)
        try:
            tr.translate_raw("Hello", "en", "vi")
            return False, "khong raise khi tat ca loi"
        except AllProvidersBlocked as e:
            msg = str(e)
            ok = "google" in msg and "Dịch offline" in msg and "libre" not in msg.lower() and "mymemory" not in msg
            return ok, f"msg={msg[:160]!r}"
        except Exception as e:  # noqa
            return False, f"sai loai loi: {type(e).__name__}: {e}"


TESTS = [
    ("Google CAPTCHA -> GoogleVerificationNeeded", t_google_captcha_detected),
    ("Google redirect /sorry/ -> GoogleVerificationNeeded", t_google_sorry_redirect),
    ("Google 429 -> fallback + cooldown", t_google_429_fallback),
    (
        "R1-429: Google 429 -> dat tin hieu xac minh + loi gop kem url",
        t_google_429_sets_verification_signal,
    ),
    (
        "R1-429: Google 429 + fallback OK -> van dat tin hieu xac minh",
        t_google_429_fallback_still_signals_verification,
    ),
    (
        "R1-429: 429 -> xac minh -> dich lai goi Google (E27)",
        t_google_429_then_verified_retries_google,
    ),
    ("C-2: doan chua literal __SD0__ dich that giu nguyen literal", t_c2_literal_slot_echo),
    ("C-2: URL chua literal __SD1__ dich that giu nguyen URL", t_c2_url_nested_literal_echo),
    ("M-2: verbatim -> fallback provider tiep theo", t_m2_verbatim_falls_back),
    ("M-2: tat ca verbatim -> AllProvidersBlocked E-TR-01", t_m2_verbatim_all_providers_blocked),
    ("M-2: doan chi so/ma verbatim la dung", t_m2_numbers_only_verbatim_ok),
    ("M-2: doan CJK co chu can dich", t_m2_cjk_has_translatable_text),
    ("UIC: Google 429 + URL Libre cu -> du phong offline, 0 lan post", t_libre_single_url_timeout_30),
    ("UIC: settings cu Libre chinh -> Google chinh, loi gop khong nhac Libre", t_libre_primary_no_url_surfaces_error),
    ("m-3: retry_after=0 / seconds=0 la chan 0 giay", t_m3_retry_after_zero),
    ("m-5: Google 429 kem ket qua -> tra ket qua", t_m5_google_429_with_result),
    ("m-5: Google 429 khong ket qua -> RateLimitedError", t_m5_google_429_no_result),
    ("m-4: CAPTCHA giu loi provider khac + verification_url", t_m4_verification_keeps_other_errors),
    ("m-9: all-blocked co log E-NET-03", t_m9_all_blocked_logged),
    ("m-1: viet tat + so danh sach khong tach nham", t_m1_abbr_and_list_numbers),
    ("C-3: mat lieu -> raise E-NUM-01, khong luu TM", t_c3_dropped_dose_raises_not_cached),
    (
        "C-3: sot placeholder -> raise E-PLACE-01, khong luu TM",
        t_c3_leftover_placeholder_raises_not_cached,
    ),
    (
        "C-3: nhan doi slot -> raise E-PLACE-01, khong luu TM",
        t_c3_doubled_placeholder_raises_not_cached,
    ),
    ("C-3: dich tot -> luu TM binh thuong", t_c3_good_translation_cached),
    ("M-1: bat/tat medical_glossary doi key cache", t_m1_glossary_toggle_changes_key),
    ("M-1: doi provider doi key cache", t_m1_provider_switch_changes_key),
    ("M-1: gia tri cache '' duoc coi la miss", t_m1_empty_cached_value_is_miss),
    ("Google dich thuong van chay (t0/result-container)", t_google_success),
    ("Google khong ket qua != CAPTCHA", t_google_no_result_not_captcha),
    (
        "R4: Google 429 -> loi gop co gio mo chan + canh bao bam som",
        t_google_429_message_has_retry_time,
    ),
    (
        "V-02: message AllProvidersBlocked khong chua URL xac minh / doan sach",
        t_all_blocked_message_has_no_verification_url_or_book_text,
    ),
    ("UIC: _libre_translate (ma cu) luon raise cau ngan, 0 lan goi mang", t_libre_error_truncated),
    ("UIC: settings cu chon Libre -> dich bang Google, 0 lan goi Libre", t_libre_empty_json_truncated),
    ("R4: URL xac minh cat q ve 100 ky tu", t_verification_url_truncates_long_q),
    ("R4: E-NET-03 hanh dong khop gio app bao", t_enet03_action_mentions_reported_time),
    ("UIC: URL Libre cu khong duoc dung (khong trong chuoi, 0 post)", t_libre_settings_url_works),
    ("UIC: Google sap + URL Libre cu -> du phong offline, 0 lan goi Libre", t_libre_settings_url_down),
    ("UIC: _libre_translate khong URL -> raise ngay, khong goi mang", t_libre_no_url_fails_fast_no_network),
    ("UIC: Libre KHONG BAO GIO trong chuoi dich (co/khong URL, Libre chinh)", t_libre_removed_no_url_not_in_chain),
    ("Argos khong cai -> chain khong co offline (trung thuc)", t_argos_unavailable_honest),
    ("v1.6.6: offline co -> cuoi chuoi", t_offline_available_last_in_chain),
    (
        "v1.6.6: online sap het -> TU DONG offline + bao GUI 1 lan",
        t_offline_auto_failover_all_online_down,
    ),
    ("v1.6.6: Chi dung offline -> khong goi mang", t_offline_only_setting),
    ("v1.6.6: offline nhan text truoc tu dien + terms", t_offline_gets_pre_glossary_text_and_terms),
    ("Tat ca sap -> bao ro + kem verification_url + offline", t_all_blocked_mentions_no_offline),
    ("build_google_verification_url() ma hoa dung", t_verification_url_builder),
    ("open_verification_in_browser() dung webbrowser", t_open_verification_browser),
    ("E2E: chay muot Google 429 -> xac minh -> dich lai OK", t_e2e_smooth_run),
    ("R5: worker browser dich OK (co verifying)", t_browser_worker_success),
    (
        "R5: worker browser verifying -> co active + url, khong URL requests",
        t_browser_worker_verifying_sets_flag_then_clears,
    ),
    (
        "R5: worker browser chet -> fallback requests + dong worker",
        t_browser_worker_crash_falls_back_to_requests,
    ),
    (
        "R5: worker browser khoi dong loi -> fallback requests",
        t_browser_worker_start_fails_falls_back_to_requests,
    ),
    (
        "R5: worker browser deferred -> thu dich vu ke tiep (offline) + co deferred",
        t_browser_worker_deferred_tries_next_provider,
    ),
    (
        "R5: worker browser timeout -> 429, khong URL/mo hop xac minh",
        t_browser_worker_timeout_is_rate_limited_no_url,
    ),
    (
        "R5: worker THAT Linux loi -> fallback requests (tich hop that)",
        t_browser_real_worker_unavailable_falls_back,
    ),
    ("R5: close_browser_worker dong worker, goi lai duoc", t_browser_close_worker_called),
    (
        "R5: cancel_browser_verification gui cancel + co deferred",
        t_browser_cancel_browser_verification,
    ),
    (
        "FAILOVER: Google timeout -> cho het kien nhan VI (120 s, gia lap) -> offline",
        t_failover_google_timeout_to_libre,
    ),
    (
        "FAILOVER: Google mat mang -> cho het kien nhan VI (120 s, gia lap) -> offline",
        t_failover_google_conn_error_to_libre,
    ),
    (
        "FAILOVER: Google tra rong -> thu lai 3 lan (VI GLITCH_ATTEMPTS) -> offline",
        t_failover_google_empty_to_libre,
    ),
    ("FAILOVER: Google CAPTCHA -> offline ngay", t_failover_google_captcha_to_libre),
    (
        "FAILOVER: browser timeout 600s -> offline ngay, chan Google trong bo nho (khong ghi dia)",
        t_failover_browser_timeout_to_libre,
    ),
    (
        "FAILOVER: tat ca loi kieu khac nhau -> AllProvidersBlocked sach",
        t_failover_all_mixed_errors_blocked_clean,
    ),
]

if __name__ == "__main__":
    for name, fn in TESTS:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa
            ok, detail = False, f"EXCEPTION {type(e).__name__}: {e}"
        check(name, ok, detail)
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    sys.exit(1 if failed else 0)
