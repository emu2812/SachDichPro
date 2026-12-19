"""Bo dich 100% MIEN PHI - khong key, khong goi tra phi.

Thu tu thu (mac dinh, co the doi trong Cai dat):
  1. Google Translate (deep-translator) - mien phi, khong can key
  2. LibreTranslate - CHI khi user tu nhap URL may chu (mac dinh tat)
  3. Dich OFFLINE (mo hinh Argos/OPUS-MT qua ctranslate2, app/offline_mt.py)
     - chay ngay tren may, khong can mang, KHONG GIOI HAN; tu dong khi
     cac provider online het han muc / bi chan / mat mang
  N4 (quyet dinh user 2026-11-24 22:03): online = chi Google (+ LibreTranslate
  neu user tu nhap URL) -> offline; xem _REMOVED_PROVIDERS (chuyen doi file cu).
  KEYLESS-ONLY (quyet dinh user 2026-11-22): KHONG co dich vu can key/tra
  phi nao trong app. DeepL/Microsoft da bi bo han (fix45 prov) - khong con
  ham nao goi may chu cua 2 dich vu do.

Quy trinh dich 1 doan (de dat do chuan cao nhat):
  Cache (Translation Memory) -> bao ve so/lieu/ICD/ten thuoc
  -> ap dung tu dien chuyen nganh -> dich theo doan van (khong dich
  theo dong) -> khoi phuc phan da bao ve -> kiem tra chat luong
  -> luu cache.
"""

def _sd_note(where, err=None):  # 1.6.8 E3/G2: cho 'except: pass' ghi log ma E-INT-02 (khong im lang)
    try:
        from .silent_log import note

        note(where, err)
    except Exception:  # noqa: BLE001
        return


import contextlib
import hashlib
import html as html_lib
import json
import math
import os
import re
import unicodedata
import sqlite3
import sys
import threading as _threading_mod
import time
import webbrowser
from datetime import timezone as _timezone
from email.utils import parsedate_to_datetime as _parsedate_to_datetime
from urllib.parse import quote_plus, urlencode, urlparse

from . import config
from .error_codes import (
    AllProvidersBlocked,
    GoogleVerificationNeeded,
    VerificationDeferredError,
    classify_exception,
    log_event,
)
from .google_browser import (
    GoogleBrowserTimeoutError,
    GoogleBrowserUnavailableError,
    GoogleBrowserWorker,
    browser_disabled,
    disable_browser,  # noqa: F401 - API: translator.disable_browser() (e2e, test)
    is_browser_backend_available,
)
from .lazy_mod import lazy_module
from .logistics import (
    LOGISTICS_GLOSSARY,
    expand_logistics_abbr_first_use,
    protect_logistics_text,
)
from .medical import (
    _SLOT_LENIENT_RE,
    MEDICAL_GLOSSARY,
    SLOT_CLOSE,
    choose_slot_prefix,
    expand_abbr_first_use,
    protect_medical_text,
    restore_protected_text,
)
from .quality import _has_translatable_text, check_numbers, strip_control_chars
from .warn_i18n import wmsg


def _load_requests():
    # PERF G4 (UIC ap): requests nap TRE (~0,2-0,4 s luc mo cua so) - chi import
    # that o lan dung dau (goi Google / except requests.X chi danh gia khi co loi).
    import requests as _rq

    return _rq


requests = lazy_module("requests", _load_requests)

URL_RE = re.compile(r"https?://\S+|www\.\S+")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
# FIXT-5 (real PC 2026-11-30, o04.xlsx cua user): Google doi ngay "23/11/2026" ->
# "November 23, 2026" (mat so 11) -> cong kiem so GIU GOC 9/23 o lich. Ngay dang
# d/m(/y) duoc giu nguyen bang placeholder nhu URL (khong bao gio doi chu so).
DATE_RE = re.compile(r"(?<![\d/.,:])\d{1,2}/\d{1,2}(?:/\d{2,4})?(?![\d/]|[.,]\d)")


# Phien ban cache: TANG LEN moi khi thay doi cach bao ve/khoi phuc
# (vd: doi dinh dang placeholder) de ban dich cu luu tu ban loi khong
# bi dung lai mai - loi that gap: ban dich "1 vien 0" (lieu bi hong boi
# placeholder PUA cu) nam trong cache va cu tra ve hoai du code da sua.
# v4 (R1): chon tien to placeholder theo doan + khoi phuc single-pass
# (C-2) va kiem tra an toan truoc khi luu TM (C-3) - cache cu khong con dung.
CACHE_VERSION = 6
# v6 (FIXEYE F4, 01/12): goc tieng Viet giu chu viet tat IN HOA / diem "1,5đ" / ten trong ngoac
# bang placeholder + khong chen giai nghia tieng Viet vao ban dich tieng Anh -> ban online cu
# (vd "KN" -> "skills", "TB (lao) mast") KHONG duoc dung lai.
# v5 (fix45 prov): dich vu ONLINE nhan ban goc thuan (khong con chen tu dien
# tieng Viet giua cau) + ap thuat ngu SAU khi dich -> ban online cu (dich tu
# cau tron Anh-Viet) khong dung lai. Ban OFFLINE (khoa "argos") khong doi
# cach dich (engine offline van nhan ban thuan + terms) nen GIU khoa v4 -
# khong bat user dich lai offline (M2M100 10-50 s/doan).
_CACHE_VERSION_OFFLINE = 4


# ------------------------------------------------------------------ xac minh Google (Nhom E)
# Hoc tu VI-Translate (google_browser.py): Google chan mang nay thi tra
# 429 hoac trang CAPTCHA - cach duy nhat la mo trinh duyet cho NGUOI
# DUNG tu xac minh, doi toi da 600s, KHONG bao gio tu click/giai
# CAPTCHA, khong doc profile trinh duyet. SachDich viet lai bang
# webbrowser stdlib (khong them dep pywebview/selenium/playwright):
# backend chi phat hien + dua URL, GUI mo trinh duyet he thong.
GOOGLE_TRANSLATE_URL = "https://translate.google.com/m"
HUMAN_VERIFICATION_TIMEOUT = 600.0  # giay - cho nguoi dung xac minh
# GWIN P8 (G8): trang dong y cookie cung la "can nguoi" (mo cua so Google).
_CAPTCHA_MARKERS = ("our systems have detected unusual traffic", "g-recaptcha",
                    "consent.google.", "before you continue to google")
# LibreTranslate: KHONG con danh sach public instance (da XOA v1.6.6).
# Do nhieu lan tu sandbox (21/11/2026) va may user (22/11/2026): tat ca
# 6 URL cong cong deu chet han (argosopentech DNS fail, libretranslate.com
# doi API key, libretranslate.de redirect thuong mai, terraprint 502,
# fedilab 403, lt.vern.cc SSL). Chi dung URL may chu do user tu cau hinh
# trong Cai dat (tu host); chua co URL thi LibreTranslate khong co trong
# chuoi dich (xem _provider_chain) va _libre_translate raise ngay.


class RateLimitedError(RuntimeError):
    """Provider tra HTTP 429 (gioi han toc do).

    ``retry_after_seconds`` (tuy chon): so giay doc tu header Retry-After
    (so giay HOAC ngay HTTP - xem parse_retry_after_header)."""

    def __init__(self, *args, retry_after_seconds=None):
        super().__init__(*args)
        self.retry_after_seconds = retry_after_seconds


# ---------------------------------------------------------------------------
# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
#
# Source: pdf2zh/translator.py - error classes SegmentRejectedError /
# ServiceUnavailableError / InvalidResponseError + UNRETRYABLE_ERRORS (43-105),
# NetworkBlock.refused Retry-After parsing (244-255),
# NUMBER_ABBREVIATION_PATTERN + normalise_number_abbreviation (430-445),
# GoogleTranslator.GLITCH_ATTEMPTS + _retrying (529, 711-728).
# Licensed under the GNU Affero General Public License v3.0; see LICENSE and
# THIRD_PARTY_NOTICES.md.
#
# SachDich Pro changes:
# - SegmentTooLongError is not ported: a long segment is split at sentence /
#   word boundaries by _split_chunks to <= GOOGLE_MAX_QUERY_BYTES encoded
#   bytes (VI's BATCH_QUERY_BYTES unit), so no paragraph is ever left
#   untranslated for length.
# - RateLimitedError / BatchMismatchError / GoogleOutageError already exist
#   (this file, app/google_batch.py); GoogleOutageError plays VI's
#   ServiceUnavailableError role for an outage and is unretryable here too.
# - After GLITCH_ATTEMPTS the block goes on to the next provider of our chain
#   (Libre if configured -> N3 wait-or-offline); VI stopped the segment.
# - parse_retry_after_header returns seconds; the Google cooldown keeps VI's
#   floor of RECHECK_AFTER (600 s) and our 3600 s ceiling.
# ---------------------------------------------------------------------------
# (imports datetime.timezone / email.utils.parsedate_to_datetime: o dau file)


def is_online_rejection(exc):
    """FIXT-5: loi nay = Google DA tra loi nhung ban dich bi kiem tra loai (so /
    gia tri bao ve lech) - ket qua giong het neu thu lai -> khong cho nang cap.
    Doc ca chuoi __cause__/__context__ (lop tren boc lai RuntimeError)."""
    seen = 0
    while exc is not None and seen < 6:
        if getattr(exc, "online_rejected", False):
            return True
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return False


class SegmentRejectedError(ValueError):
    """Raised when the service refuses one segment outright (HTTP 400).

    The same text gets the same answer however often it is sent, so waiting
    to send it again only holds up the page.
    """


class SplitBudgetExhausted(Exception):
    """FIXT: het tran request them khi chia nho doan bi kiem tra loai (khong phai
    RuntimeError -> khong chuyen dich vu, khong dem la loi mang)."""


class ServiceUnavailableError(RuntimeError):
    """Raised when the service gives no usable answer: no connection, a timeout, a 5xx."""


class OfflineModeSwitchedError(RuntimeError):
    """FIXF-P (G3e-B1): user vua doi sang (3) "Chỉ dịch offline" giua cac lo lay
    truoc Google - dung lo (khong gui), duong tung dong dich offline."""


class InvalidResponseError(RuntimeError):
    """A successful HTTP response without usable translated text."""


def _unretryable_errors():
    from .google_batch import BatchMismatchError, GoogleOutageError
    from .online_policy import OnlineWaitInterrupted, OnlineWaitStopped

    # Sending these again repeats a verdict, or a wait the whole document already paid.
    return (
        SegmentRejectedError,
        RateLimitedError,
        ServiceUnavailableError,
        BatchMismatchError,
        GoogleOutageError,
        # SachDich: block / verification / browser errors have their own paths.
        GoogleVerificationNeeded,
        VerificationDeferredError,
        GoogleBrowserTimeoutError,
        GoogleBrowserUnavailableError,
        # realfix B2: user cat ngang lan cho (offline ngay / tam dung / dung).
        OnlineWaitInterrupted,
        OnlineWaitStopped,
        # FIXF-P: user doi sang (3) giua cac lo -> khong thu lai lo.
        OfflineModeSwitchedError,
    )


GLITCH_ATTEMPTS = 3


def google_retrying(attempt, sleep=None):
    """Repeat a request only for a glitch in one answer, a couple of times."""
    sleep = sleep or time.sleep
    unretryable = _unretryable_errors()
    from .google_batch import is_transient_outage

    for number in range(1, GLITCH_ATTEMPTS + 1):
        try:
            return attempt()
        except unretryable:
            raise
        except InvalidResponseError:
            if number == GLITCH_ATTEMPTS:
                # SachDich: VI's English text -> Vietnamese (user-facing,
                # classify -> E-NET-04 "trả về rỗng"); behaviour unchanged.
                raise ServiceUnavailableError(
                    f"Google trả về rỗng {GLITCH_ATTEMPTS} lần liên tiếp "
                    "(không có bản dịch dùng được)"
                ) from None
            sleep(float(2 ** (number - 1)))
        except Exception as error:
            # SachDich: an outage (no connection / 5xx) belongs to
            # OutageBackoff (call_through_outage), not to the glitch retry.
            if number == GLITCH_ATTEMPTS or is_transient_outage(error):
                raise
            sleep(float(2 ** (number - 1)))
    raise AssertionError("unreachable")


def parse_retry_after_header(retry_after, now=None):
    """Seconds asked by a Retry-After header: delta-seconds or an HTTP-date
    (VI NetworkBlock.refused). None when absent/unreadable."""
    if retry_after is None or not str(retry_after).strip():
        return None
    retry_after = str(retry_after).strip()
    now = time.time() if now is None else now
    try:
        delay = float(retry_after)
    except ValueError:
        try:
            date = _parsedate_to_datetime(retry_after)
            if date.tzinfo is None:
                date = date.replace(tzinfo=_timezone.utc)
            delay = date.timestamp() - now
        except (ValueError, TypeError, OverflowError, OSError):
            delay = 0.0
    if not (delay == delay) or delay in (float("inf"), float("-inf")):  # math.isfinite
        return None
    return max(0.0, delay)


NUMBER_ABBREVIATION_PATTERN = re.compile(r"(?<![A-Za-z])no\.(?=\s*\d)")


def normalise_number_abbreviation(text: str) -> str:
    """Capitalise the ``no.`` that means "number" so it is not read as "not".

    "ref. no. 305" came back as "ref. KHONG. 305": lowercase "no." mid-sentence
    reads as the negation, and every engine we can reach makes the same choice.
    The same string capitalised is unambiguous -- "No. 305" translates to
    "So 305" -- and capitalising an abbreviation that already stands for a
    proper noun changes nothing else about the sentence.

    Only ``no.`` directly in front of a number is touched, so ordinary prose
    ("there is no. Then...") is left alone.
    """
    return NUMBER_ABBREVIATION_PATTERN.sub("No.", text)


# VI GoogleTranslator.BATCH_QUERY_BYTES: the /m endpoint carries the text in
# the query string; measured as it travels, percent-encoded (a Vietnamese
# letter takes up to nine bytes of the URL, an English one a single byte).
# SachDich applies it to single segments too (VI only checked 5000 chars).
GOOGLE_MAX_QUERY_BYTES = 5000
# End of ported block.


# Cache "worker trinh duyet khong dung duoc tren may nay" theo tien
# trinh: tren may khong co WebView2, lan thu worker dau tien loi sau
# ~0.4s; nho ket qua de cac Translator sau khoi spawn vo ich moi lan
# (chi anh huong duong browser that, khong anh huong factory gia
# trong test - factory luon duoc thu).
_BROWSER_WORKER_BROKEN = False
# fix44: khong mo duoc trinh duyet that nao trong phien app nay.
_SYSTEM_BROWSER_BROKEN = False
# MINORFIX-C F3-notice: da bao user (1 LAN / phien app) viec Chrome hang ngay
# khong ket noi duoc va app tu dich bang ho so rieng. Xoa khi Chrome hang ngay
# ket noi lai duoc (lan loi sau lai bao 1 lan).
_REAL_PROFILE_NOTICE_SENT = False


# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24. Source: pdf2zh/installed_browser.py start_installed_browser
# (351-364: deadline = time.monotonic() + 30, timeout=min(10, remaining)).
# SachDich changes: per-candidate cap stays our 25 s (DevTools port) / 20 s
# (CDP handshake) but never more than the remaining budget; the everyday
# Chrome profile (waits up to 120 s for the user's "Allow" click) is not cut
# and its time is not charged to the budget.
# fix45 (port VI installed_browser.start_installed_browser: deadline =
# time.monotonic() + 30): tong thoi gian khoi dong cho MOI trinh duyet ung vien.
BROWSER_STARTUP_BUDGET = 30.0


def _cap_browser_start(drv, remaining):
    """Gioi han thoi gian khoi dong cua 1 driver theo ngan sach con lai.
    Tra False neu driver la loai cho NGUOI bam (ho so Chrome hang ngay: hop
    "Cho phep" toi 120 s) - loai nay khong bi cat."""
    if type(drv).__name__ == "RealProfileDriver":
        return False
    remaining = max(1.0, float(remaining))
    st = getattr(drv, "start_timeout", None)
    if isinstance(st, (int, float)):
        drv.start_timeout = min(float(st), remaining)
    ct = getattr(drv, "connect_timeout", None)
    if isinstance(ct, (int, float)):
        drv.connect_timeout = min(float(ct), remaining)
    return True


def _mark_system_browser_broken():
    global _SYSTEM_BROWSER_BROKEN
    _SYSTEM_BROWSER_BROKEN = True


def _echoes_source(para, out, off_cached, src, dst):
    """MINORFIX-C A5(5): ban 'dich' online = nguyen van ban goc (bo khoang trang/hoa
    thuong), trong khi ban offline DA dich khac ban goc. Chi ap cho doan >= 3 tu co chu
    (ten thuoc / ma / 1-2 tu giu nguyen la hop le) va khi 2 ngon ngu khac nhau."""
    try:
        if not para or not out or (src and dst and src == dst):
            return False
        norm = lambda x: " ".join(str(x).split()).casefold()  # noqa: E731
        p = norm(para)
        if norm(out) != p or norm(off_cached) == p:
            return False
        words = [w for w in p.split() if any(c.isalpha() for c in w)]
        return len(words) >= 3
    except Exception:  # noqa: BLE001
        return False


def _set_real_profile_notice(v):
    global _REAL_PROFILE_NOTICE_SENT
    _REAL_PROFILE_NOTICE_SENT = bool(v)


def reset_browser_backends():
    """Cho phep thu lai moi backend trinh duyet (user doi Cai dat / bam
    Mo thu / dot dich moi bam tay). KHONG xoa co disable_browser() (realfix
    B, D10): duong trinh duyet da tat cho tien trinh (e2e/test) thi tat mai."""
    global _SYSTEM_BROWSER_BROKEN, _BROWSER_WORKER_BROKEN
    _SYSTEM_BROWSER_BROKEN = False
    _BROWSER_WORKER_BROKEN = False


def _mark_browser_worker_broken():
    global _BROWSER_WORKER_BROKEN
    _BROWSER_WORKER_BROKEN = True


def build_google_verification_url(text, src, dst):
    """Link mo trinh duyet de nguoi dung xac minh Google: endpoint
    translate.google.com/m voi sl/tl/q cua block dang dich.

    R4 (09:37): q CHI lay 100 ky tu dau cua block. Ly do: URL nay hien
    NGUYEN VAN trong bao cao chat luong + hop loi (messagebox chi wrap
    chu, khong co nut copy rieng) - q nguyen block (toi 4500 ky tu) lam
    URL dai ~5000 ky tu, vo thanh nhieu dong, user khong copy duoc.
    Xac minh chi can mo dung endpoint + chung minh la nguoi (tick
    CAPTCHA), khong can dung tung chu cua block; dich tiep van dung
    block goc day du tu TM/hang doi, khong dung q nay de dich."""
    params = {"sl": src if src != "auto" else "auto", "tl": dst, "q": (text or "")[:100]}
    return GOOGLE_TRANSLATE_URL + "?" + urlencode(params)


def open_verification_in_browser(url):
    """Mo URL xac minh bang trinh duyet mac dinh cua he thong
    (webbrowser stdlib). Tra ve True neu lenh mo duoc gui di."""
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


# ------------------------------------------------------------------ cooldown theo provider (A-14)
# Hoc tu VI-Translate (NetworkBlock: cooldown 600s ghi dia, ton trong
# Retry-After) nhung ap dung THEO TUNG PROVIDER: Google 429 thi chi
# chan rieng Google 10 phut, chuyen ngay sang LibreTranslate (neu user co
# URL) / offline thay vi dung ca batch. File ghi dia de nho qua lan chay sau.
COOLDOWN_SECONDS = 600  # 10 phut
_COOLDOWN_FILE = "provider_cooldown.json"
_COOLDOWN_MAX_SECONDS = 3600
# N4 (2026-11-24 22:03): MyMemory da bo -> bo luon co che "het han muc ngay"
# (mark_quota / "#quota") chi MyMemory dung. File cooldown cu con muc
# "mymemory"/"mymemory#quota" -> bo qua khi doc, tu xoa o lan ghi sau.
_REMOVED_PROVIDERS = ("mymemory",)


class ProviderCooldown:
    """Chan provider bi 429, ghi dia de nho qua lan chay sau.

    Hai che do:
    - disk=True (mac dinh): doc/ghi file JSON (duong dan mac dinh trong
      config.BASE_DIR). Dung cho app that (GUI truyen ProviderCooldown()).
    - disk=False: chi giu trong bo nho cua tien trinh hien tai, khong doc
      khong ghi file. Day la mac dinh cua Translator() de test va cac
      luong tam khong lam nhiem file cooldown dung chung.
    """

    def __init__(self, path=None, now_func=None, disk=True):
        self.disk = disk
        self.path = (path or os.path.join(config.BASE_DIR, _COOLDOWN_FILE)) if disk else None
        self._now = now_func or time.time
        self._until = {}
        self._load()

    def _load(self):
        if not self.disk or not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            now = self._now()
            for k, v in (data or {}).items():
                if str(k).split("#", 1)[0] in _REMOVED_PROVIDERS:
                    continue  # N4: dich vu da bo -> khong nap, ghi lan sau la mat
                # fix45 final S4 (G3 m-13): file hong/sua tay (1e400 -> inf, nam
                # 9999) tung chan provider VINH VIEN. Bo gia tri khong huu han /
                # bool, kep ve now + tran (_COOLDOWN_MAX_SECONDS) nhu mark_blocked.
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue
                v = float(v)
                if not math.isfinite(v) or v <= now:
                    continue
                self._until[str(k)] = min(v, now + _COOLDOWN_MAX_SECONDS)
        except Exception:
            self._until = {}

    def _save(self):
        if not self.disk or not self.path:
            return
        try:
            parent = os.path.dirname(self.path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._until, f)
            os.replace(tmp, self.path)
        except Exception as _sd_e:
            _sd_note("translator._save", _sd_e)

    def is_blocked(self, provider):
        until = self._until.get(provider)
        if until is None:
            return False
        if self._now() >= until:
            del self._until[provider]
            return False
        return True

    def remaining(self, provider):
        until = self._until.get(provider)
        if until is None:
            return 0.0
        return max(0.0, until - self._now())

    def mark_blocked(self, provider, seconds=None, retry_after=None, max_seconds=None):
        # m-3: retry_after=0 / seconds=0 la "chan 0 giay" hop le, khong
        # phai "khong co gia tri" - phai dung `is not None` (cu: 0 la
        # falsy nen bi doi thanh 600s).
        secs = (
            retry_after
            if retry_after is not None
            else (seconds if seconds is not None else COOLDOWN_SECONDS)
        )
        cap = _COOLDOWN_MAX_SECONDS if max_seconds is None else int(max_seconds)
        secs = max(0, min(int(secs), cap))
        self._until[provider] = self._now() + secs
        self._save()

    def clear(self, provider):
        self._until.pop(provider, None)
        self._save()


def _parse_retry_after(err):
    """Doc so giay Retry-After cua loi (neu co).

    fix45 (port VI NetworkBlock.refused): uu tien ``retry_after_seconds``
    (doc tu header that, so giay HOAC ngay HTTP); sau do doc trong thong
    bao loi - ca dang so ("Retry-After: 120") lan dang ngay HTTP
    ("Retry-After: Wed, 25 Nov 2026 10:00:00 GMT")."""
    secs = getattr(err, "retry_after_seconds", None)
    if secs is not None:
        try:
            return max(0, min(int(round(float(secs))), _COOLDOWN_MAX_SECONDS))
        except (TypeError, ValueError, OverflowError) as _sd_e:
            _sd_note("translator._parse_retry_after", _sd_e)
    m = re.search(r"retry[- ]after[^0-9]*(\d+)", str(err), re.IGNORECASE)
    d = re.search(
        r"retry[- ]after\s*[:=]?\s*((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*\d{1,2}\s+\w{3}\s+\d{4}\s+"
        r"\d{2}:\d{2}:\d{2}\s*(?:GMT|UTC|[+-]\d{4})?)",
        str(err),
        re.IGNORECASE,
    )
    if d:
        secs = parse_retry_after_header(d.group(1))
        if secs is not None:
            return max(0, min(int(round(secs)), _COOLDOWN_MAX_SECONDS))
    if m:
        try:
            return max(0, min(int(m.group(1)), _COOLDOWN_MAX_SECONDS))
        except ValueError:
            return None
    return None


def _google_block_seconds(retry_after):
    """VI NetworkBlock: Google cooldown = max(RECHECK_AFTER 600 s, Retry-After)
    - never shorter than 600 s (each early request re-triggers the block);
    SachDich keeps its 3600 s ceiling (one recheck request per hour)."""
    if retry_after is None:
        return COOLDOWN_SECONDS
    return max(COOLDOWN_SECONDS, min(int(retry_after), _COOLDOWN_MAX_SECONDS))


def _hash(
    text, src, dst, specialty="general", glossary=None, medical_glossary=False, provider=None
):
    """Key cache gom ca chuyen nganh + tu dien rieng + co tu dien y
    khoa + provider: doi chuyen nganh hay tu dien ma tra cache cu thi
    ban dich sai chuyen nganh (loi that gap: dich general xong doi
    sang medical van nhan ban cu). M-1: truoc day key thieu co
    medical_glossary (specialty='general' nhung bat tu dien y khoa
    van tra cache cua luc tat) va thieu provider (doi provider van
    tra cache cua provider cu)."""
    g = ""
    if glossary:
        g = hashlib.sha256(
            repr(sorted((str(k).lower(), str(v)) for k, v in glossary.items())).encode()
        ).hexdigest()[:12]
    mg = "1" if medical_glossary else "0"
    ver = _CACHE_VERSION_OFFLINE if provider == "argos" else CACHE_VERSION
    raw = f"v{ver}|{src}|{dst}|{specialty}|{g}|{mg}|{provider or ''}|{text}"
    return hashlib.sha256(raw.encode()).hexdigest()


_NEAR_CACHE_MIN_CHARS = 120
_NEAR_CACHE_MAX_EDIT = 2
_NEAR_PLACEHOLDER_RE = re.compile(r"__\s*(SD(?:F)?)\s*(\d+)\s*__", re.IGNORECASE)


def _near_cache_norm(text):
    """Chuan hoa khac biet phan doan de tim ban dich GAN KHOP.

    Chi chuan hoa hinh thuc phan doan: Unicode/ligature, gach noi cuoi
    dong, khoang trang, khoang trang quanh dau cau/gach cheo, dau cau
    cong va placeholder. Khong bo so, don vi, phu dinh hay ten rieng.
    Ban dich gan khop luon bi to vang o lop tren (quyet dinh user
    17/12/2026), ke ca khi cac phan do khac nhau.
    """
    t = unicodedata.normalize("NFC", str(text or ""))
    for a, b in (("ﬁ", "fi"), ("ﬂ", "fl"), ("ﬀ", "ff"), ("ﬃ", "ffi"),
                 ("ﬄ", "ffl"), ("­", ""), ("‐", "-"), ("‑", "-"),
                 ("‒", "-"), ("–", "-"), ("—", "-"), ("‘", "'"),
                 ("’", "'"), ("“", '"'), ("”", '"')):
        t = t.replace(a, b)
    t = _NEAR_PLACEHOLDER_RE.sub(
        lambda m: f"__{m.group(1).upper()}{int(m.group(2))}__", t)
    # Tu bi cat bang gach noi o cuoi dong / sau khoang trang phan doan.
    t = re.sub(r"(?<=[A-Za-zÀ-ỹ])-\s+(?=[a-zà-ỹ])", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;:!?%\)\]])", r"\1", t)
    t = re.sub(r"([\(\[])\s+", r"\1", t)
    t = re.sub(r"\s*/\s*", "/", t)
    t = re.sub(r"\s*-\s*", "-", t)
    # Khoang trang quanh chu Hy Lap / dau phay tren / chi so duoi mot ky tu
    # la khac biet phan doan cua sach y khoa ("beta -sheet", "NFk B",
    # "V lambda genes", "C 1", "3 '-UT"), khong phai noi dung khac.
    t = re.sub(r"\s*([′])\s*", r"\1", t)
    t = re.sub(r"(?<=[α-ωΑ-Ω])\s+", "", t)
    t = re.sub(r"\s+(?=[α-ωΑ-Ω])", "", t)
    for _ in range(3):
        t = re.sub(
            r"(?<=[A-Za-z0-9α-ωΑ-Ω])\s+(?=[A-Za-z0-9](?:\s|[.,;:!?\)\]]|$))",
            "", t)
    return t


def _near_edit_distance(a, b, limit=_NEAR_CACHE_MAX_EDIT):
    """Levenshtein co tran ``limit`` (band DP), tra limit+1 neu vuot."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > limit:
        return limit + 1
    # Cat tien to/hau to chung: phan con lai cua doan dai thuong rat ngan.
    start = 0
    while start < la and start < lb and a[start] == b[start]:
        start += 1
    enda, endb = la, lb
    while enda > start and endb > start and a[enda - 1] == b[endb - 1]:
        enda -= 1
        endb -= 1
    a, b = a[start:enda], b[start:endb]
    la, lb = len(a), len(b)
    if not la:
        return lb if lb <= limit else limit + 1
    if not lb:
        return la if la <= limit else limit + 1
    if abs(la - lb) > limit:
        return limit + 1
    inf = limit + 1
    prev = [inf] * (lb + 1)
    for j in range(min(lb, limit) + 1):
        prev[j] = j
    for i in range(1, la + 1):
        cur = [inf] * (lb + 1)
        if i <= limit:
            cur[0] = i
        lo = max(1, i - limit)
        hi = min(lb, i + limit)
        row_min = inf
        ai = a[i - 1]
        for j in range(lo, hi + 1):
            cur[j] = min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ai != b[j - 1]),
            )
            if cur[j] < row_min:
                row_min = cur[j]
        if row_min > limit and i > limit:
            return inf
        prev = cur
    return prev[lb] if prev[lb] <= limit else inf


class TranslationMemory:
    """Cache dich trong SQLite: doan nao dich roi thi khong gui lai
    (tiet kiem thoi gian, tranh bi chan, dam bao nhat quan)."""

    # realfix C (realpc D2): ket noi SQLite truoc day KHONG bao gio dong ->
    # tren Windows file .db bi khoa (WinError 32): khong xoa/di chuyen duoc
    # thu muc du lieu khi app chay, go cai/cap nhat de lai file. Nay co
    # close() + context manager; dung lai sau close() thi tu mo lai (fail
    # soft - khong mat bo nho dich).

    def __init__(self, db_path=None):
        self.db_path = db_path or config.CACHE_DB
        self._lock = _threading_mod.RLock()
        self.conn = None
        self._near_index = {}
        self._near_index_stamp = None
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS tm "
                "(h TEXT PRIMARY KEY, src TEXT, dst TEXT, orig TEXT, trans TEXT, ts REAL)"
            )
            # AUDIT 1.6.8.4: bo nho ngu canh + doan gan co BEN qua tat/mo app
            # (truoc chi trong phien -> xuat lai sau khi mo lai app gui Google
            # lai moi doan tach khac / doan co co). Cung file DB, khoa bam.
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ctx_mem "
                "(h TEXT PRIMARY KEY, trans TEXT, ts REAL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS flag_mem "
                "(h TEXT PRIMARY KEY, data TEXT, ts REAL)"
            )
            conn.commit()
        except Exception:
            conn.close()
            raise
        self.conn = conn

    def _ensure(self):
        if self.conn is None:
            self._init()
        return self.conn

    @property
    def closed(self):
        return self.conn is None

    def close(self):
        """Dong ket noi SQLite (nha khoa file tren Windows). Goi nhieu lan
        duoc; dung lai sau do -> tu mo lai."""
        with self._lock:
            conn, self.conn = self.conn, None
            self._near_index = {}
            self._near_index_stamp = None
            if conn is not None:
                try:
                    conn.commit()
                except Exception as _sd_e:
                    _sd_note("translator.close", _sd_e)
                conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __del__(self):
        try:
            self.close()
        except Exception as _sd_e:
            _sd_note("translator.__del__", _sd_e)

    def get(
        self,
        text,
        src,
        dst,
        specialty="general",
        glossary=None,
        medical_glossary=False,
        provider=None,
    ):
        try:
            with self._lock:
                row = self._ensure().execute(
                    "SELECT trans FROM tm WHERE h=?",
                    (_hash(text, src, dst, specialty, glossary, medical_glossary, provider),),
                ).fetchone()
            return row[0] if row else None
        except Exception:
            return None

    def put(
        self,
        text,
        trans,
        src,
        dst,
        specialty="general",
        glossary=None,
        medical_glossary=False,
        provider=None,
    ):
        try:
            with self._lock:
                conn = self._ensure()
                conn.execute(
                    "INSERT OR REPLACE INTO tm VALUES (?,?,?,?,?,?)",
                    (
                        _hash(text, src, dst, specialty, glossary, medical_glossary, provider),
                        src,
                        dst,
                        text,
                        trans,
                        time.time(),
                    ),
                )
                conn.commit()
                self._near_index_stamp = None
        except Exception as _sd_e:
            _sd_note("translator.put", _sd_e)

    def srcs_for(self, text, dst):
        """Cac ngon ngu nguon da luu cho dung van ban goc + dich nay."""
        try:
            with self._lock:
                rows = self._ensure().execute(
                    "SELECT DISTINCT src FROM tm WHERE orig=? AND dst=?",
                    (text, dst),
                ).fetchall()
            return [r[0] for r in rows if r and r[0]]
        except Exception:
            return []

    def _near_stamp(self, conn):
        try:
            data_version = conn.execute("PRAGMA data_version").fetchone()[0]
        except Exception:
            data_version = None
        return (self.db_path, data_version, conn.total_changes)

    @staticmethod
    def _near_anchors(norm):
        if len(norm) < 48:
            return (norm,) if norm else ()
        mid = max(0, len(norm) // 2 - 24)
        return (norm[:48], norm[mid:mid + 48], norm[-48:])

    def _near_rows(self, dst):
        """Chi muc ung vien gan khop cho 1 ngon ngu dich, dung lai trong phien.

        Chi nap doan dai; khoa cau hinh (chuyen nganh/tu dien/co y khoa/
        provider) duoc kiem bang hash cua tung dong khi chon ung vien, nen
        khong lay ban dich cua cau hinh khac. Chi muc tu dung lai khi DB
        doi (data_version/total_changes/duong dan).
        """
        with self._lock:
            conn = self._ensure()
            stamp = self._near_stamp(conn)
            cached = self._near_index.get(dst)
            if cached is not None and self._near_index_stamp == stamp:
                return cached
            rows = conn.execute(
                "SELECT h, src, orig, trans, ts FROM tm "
                "WHERE dst=? AND length(orig)>=80",
                (dst,),
            ).fetchall()
            by_norm = {}
            by_anchor = {}
            kept = []
            for h, src, orig, trans, ts in rows:
                if not orig or not str(trans or "").strip():
                    continue
                if str(trans).strip() == str(orig).strip():
                    continue
                norm = _near_cache_norm(orig)
                if len(norm) < _NEAR_CACHE_MIN_CHARS:
                    continue
                row = (h, src, orig, trans, float(ts or 0), norm)
                kept.append(row)
                by_norm.setdefault(norm, []).append(row)
                for anchor in self._near_anchors(norm):
                    by_anchor.setdefault(anchor, []).append(row)
            cached = (kept, by_norm, by_anchor)
            self._near_index = {dst: cached}
            self._near_index_stamp = stamp
            return cached

    def near_get(self, text, dst, specialty="general", glossary=None,
                 medical_glossary=False, provider=None):
        """Ban dich gan khop nhat cho doan dai lech phan doan 1-2 ky tu.

        Tra (trans, distance, orig, ambiguous) hoac None. Chuan hoa phan
        doan bang nhau = distance 0. Khong tu choi vi so/lieu/don vi/phu
        dinh/ten thuoc khac nhau: user 17/12/2026 chot dung ban gan khop
        va TO VANG de soat. Nhieu ung vien ngang nhau thi chon gan nhat
        theo (distance, lech do dai, moi nhat) va bao ambiguous=True de
        lop tren van to vang/dem, khong giu ca doan tieng Anh.
        """
        norm = _near_cache_norm(text)
        if len(norm) < _NEAR_CACHE_MIN_CHARS:
            return None
        try:
            _rows, by_norm, by_anchor = self._near_rows(dst)
        except Exception as _sd_e:  # noqa: BLE001 - gan khop loi -> duong cu
            _sd_note("translator.near_get", _sd_e)
            return None
        candidates = {}
        for row in by_norm.get(norm, ()):
            candidates[row[0]] = row
        for anchor in self._near_anchors(norm):
            for row in by_anchor.get(anchor, ()):
                if abs(len(row[5]) - len(norm)) <= _NEAR_CACHE_MAX_EDIT:
                    candidates[row[0]] = row
        scored = []
        for h, src, orig, trans, ts, cand_norm in candidates.values():
            # Dung cau hinh dich hien tai: hash dong phai khop hash tinh lai
            # tu orig + src da luu + specialty/glossary/mg/provider hien tai.
            if h != _hash(orig, src, dst, specialty, glossary,
                          medical_glossary, provider):
                continue
            distance = _near_edit_distance(norm, cand_norm)
            if distance > _NEAR_CACHE_MAX_EDIT:
                continue
            if distance == 0 and orig == text:
                continue  # trung het la viec cua tra cache thuong
            scored.append((distance, abs(len(cand_norm) - len(norm)), -ts, h,
                           trans, orig))
        if not scored:
            return None
        scored.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
        best = scored[0]
        ambiguous = any(
            s[0] == best[0] and s[1] == best[1] and s[4] != best[4]
            for s in scored[1:]
        )
        return best[4], best[0], best[5], ambiguous

    # -- AUDIT 1.6.8.4: ctx/flag ben qua tat/mo app -------------------------
    @staticmethod
    def _mem_key(*parts):
        return hashlib.sha256("\x00".join(str(p or "") for p in parts).encode()).hexdigest()

    def ctx_get(self, cfg_dst, norm_text):
        try:
            with self._lock:
                row = self._ensure().execute(
                    "SELECT trans FROM ctx_mem WHERE h=?",
                    (self._mem_key(cfg_dst, norm_text),),
                ).fetchone()
            return row[0] if row else None
        except Exception:
            return None

    def ctx_put_many(self, cfg_dst, pairs):
        try:
            rows = [(self._mem_key(cfg_dst, a), b, time.time())
                    for a, b in pairs if a and str(b or "").strip()]
            if not rows:
                return
            with self._lock:
                conn = self._ensure()
                conn.executemany("INSERT OR REPLACE INTO ctx_mem VALUES (?,?,?)", rows)
                conn.execute(
                    "DELETE FROM ctx_mem WHERE h IN (SELECT h FROM ctx_mem "
                    "ORDER BY ts DESC LIMIT -1 OFFSET 60000)")
                conn.commit()
        except Exception as _sd_e:
            _sd_note("translator.ctx_put_many", _sd_e)

    def flag_get(self, key_hash):
        try:
            with self._lock:
                row = self._ensure().execute(
                    "SELECT data FROM flag_mem WHERE h=?", (key_hash,)
                ).fetchone()
            if not row:
                return None
            out, term, rev = json.loads(row[0])
            return out, term, (tuple(rev) if rev else None)
        except Exception:
            return None

    def flag_put(self, key_hash, out, term, rev):
        try:
            with self._lock:
                conn = self._ensure()
                conn.execute(
                    "INSERT OR REPLACE INTO flag_mem VALUES (?,?,?)",
                    (key_hash, json.dumps([out, term, rev], ensure_ascii=False), time.time()),
                )
                conn.execute(
                    "DELETE FROM flag_mem WHERE h IN (SELECT h FROM flag_mem "
                    "ORDER BY ts DESC LIMIT -1 OFFSET 20000)")
                conn.commit()
        except Exception as _sd_e:
            _sd_note("translator.flag_put", _sd_e)




def detect_language(text):
    """Tu nhan dien ngon ngu goc (khi nguoi dung chon 'Tu dong').

    Doan truoc bang langdetect, roi dung ma do cho CA chuoi provider.
    Tra ve ma Google (en, vi, zh-CN...) hoac None neu khong doan duoc.
    """
    sample = (text or "").strip()[:2000]
    if len(sample) < 20:
        return None
    try:
        from langdetect import DetectorFactory, detect

        DetectorFactory.seed = 0
        code = detect(sample)
    except Exception:
        return None
    if code in config.LANGS:
        return code
    low = code.lower()
    for key in config.LANGS:
        if key.lower() == low:
            return key
    # langdetect tra 'zh-cn' / 'zh-tw'; config dung 'zh-CN' / 'zh-TW'
    base = low.split("-")[0]
    for key in config.LANGS:
        if key.split("-")[0].lower() == base:
            return key
    return None


_NON_LATIN_SCRIPTS = {
    "zh": "CJK", "zh-CN": "CJK", "zh-TW": "CJK", "ja": "JA", "ko": "HANGUL", "ru": "CYRILLIC", "uk": "CYRILLIC",
    "bg": "CYRILLIC", "ar": "ARABIC", "fa": "ARABIC", "ur": "ARABIC", "he": "HEBREW", "th": "THAI", "el": "GREEK",
    "hi": "DEVANAGARI", "km": "KHMER", "lo": "LAO",
}


# FIXT-4: duoi nguong nay (ky tu that, bo placeholder) langdetect khong tin duoc.
SHORT_DETECT_CHARS = 60
_PH_ANY_RE = re.compile(r"__[A-Za-z]{2,4}F?\d+__")


def _not_target_vi_short(text, dst):
    """FIX-GREAL C: khoi ngan tren trang tieng Viet ma CHAC KHONG phai tieng Viet: khong co ky tu chi tieng
    Viet co (dau thanh/dau phu, d gach) va co it nhat 1 tu chu cai >= 2 ky tu khong the la am tiet tieng Viet
    ("CLINICAL", "SEVENTH"). Chi ap dung khi ngon ngu dich la 'vi'. Placeholder bao ve bi bo truoc khi xet."""
    if str(dst or "").split("-")[0].lower() != "vi":
        return False
    t = _PH_ANY_RE.sub(" ", text or "")
    if any(ord(ch) > 127 and ch.isalpha() for ch in t):
        return False  # co chu Viet (hoac chu khac) -> giu cach cu
    from .vi_syllable import is_syllable

    words = [w for w in re.findall(r"[A-Za-z]+", t) if len(w) >= 2]
    return any(not is_syllable(w) for w in words)


def _effective_src(text, src, dst):
    """FIX-GREAL C2 (G-REAL that 2026-12-13, bia 2pdf): lop tren co the da chot ngon ngu
    goc cua CA TRANG thanh 'vi' (translate_text doan tai lieu = vi, trang scan OCR doan
    = vi) roi truyen src='vi' xuong tung khoi -> _resolve_src giu nguyen (src != 'auto')
    -> khoi tieng Anh ngan ("CLINICAL") gui Google vi->vi, tra y nguyen. Khoi chac khong
    phai tieng Viet thi nguon hieu luc la 'auto' du lop tren chot gi; khoa cache cung
    theo 'auto' nen ban vi->vi y nguyen cu (1.6.8.2) khong con duoc tra lai."""
    if str(src or "").split("-")[0].lower() == "vi" and _not_target_vi_short(text, dst):
        return "auto"
    return src


def _hint_script_ok(text, lang):
    """fix45 final S4: goi y ngon ngu cua trang chi dung cho khoi CUNG he chu (khoi
    \"图1\" trong sach tieng Anh KHONG duoc gan \"en\"). Khong co chu cai nao
    (\"12\", \"—\") -> False (khong co gi de dich bang ngon ngu do)."""
    import unicodedata as _ud

    want = _NON_LATIN_SCRIPTS.get(lang) or _NON_LATIN_SCRIPTS.get((lang or "").split("-")[0]) or "LATIN"
    seen = False
    for ch in text or "":
        if not ch.isalpha():
            continue
        seen = True
        name = _ud.name(ch, "")
        if want == "JA":
            ok = name.startswith(("HIRAGANA", "KATAKANA", "CJK"))
        elif want == "CJK":
            ok = name.startswith("CJK")
        else:
            ok = name.startswith(want)
        if not ok:
            return False
    return seen


def _detect_doc_language(paragraphs):
    """fix44 (do that tren bia sach): doan ngon ngu tu doan DAI NHAT sai khi
    doan dai nhat la dong ten tac gia ("HELEN R. MARSH | DAVID P. OKAFOR"
    -> 'de') -> ca trang bi gui sl=de, offline khong co cap de->vi. Doan tren
    TOAN BO chu cua trang (bo dong ten nguoi, ha chu IN HOA), dai hon nen
    langdetect on dinh; khong doan duoc moi lui ve doan dai nhat nhu cu."""
    body = [p for p in paragraphs if not _is_person_name_list(p.strip())]
    joined = " ".join(p.strip() for p in (body or paragraphs))
    if _is_all_caps(joined):
        joined = joined.lower()
    detected = detect_language(joined)
    if detected:
        return detected
    return detect_language(max(paragraphs, key=len, default=""))


def _query_bytes(text):
    """Do dai doan khi nam trong URL /m (percent-encode, nhu VI
    BATCH_QUERY_BYTES)."""
    return len(quote_plus(text))


def _split_google_chunks(text):
    """fix45 (port VI BATCH_QUERY_BYTES): Google /m cat theo 5000 BYTE sau
    encode (do that 2026-11-24: q tieng Viet 4500 ky tu = 10 760 byte bi
    proxy/may chu cat ket noi -> truoc day coi la mat mang). Cat tai ranh
    gioi cau / tu - khong bao gio cat giua tu hay giua so."""
    return _split_chunks(text, GOOGLE_MAX_QUERY_BYTES, measure=_query_bytes)


_NO_CUT_CHAR_RE = re.compile(r"[0-9A-Za-z\u00c0-\u024f\u1e00-\u1eff.,\x00]")


def _safe_cut(part, max_len, measure):
    """Vi tri cat lon nhat ``cut`` sao cho measure(part[:cut]) <= max_len, uu
    tien khoang trang/xuong dong, roi dau cau CJK/dau phay, roi ranh gioi
    giua 2 ky tu khong cung la chu-so Latin (CJK khong co khoang trang).
    Chi cat cung khi 1 'tu' lien tuc dai hon ca gioi han."""
    # cut lon nhat theo do dai (tim nhi phan, measure don dieu tang)
    lo, hi = 1, len(part)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(part[:mid]) <= max_len:
            lo = mid
        else:
            hi = mid - 1
    limit = lo
    cut = max(part.rfind(" ", 0, limit + 1), part.rfind("\n", 0, limit + 1))
    if cut > 0:
        return cut
    for i in range(limit, 0, -1):
        if part[i - 1] in "，、：；）)]」』,;:":
            return i
    for i in range(limit, 0, -1):
        a, b = part[i - 1], part[i] if i < len(part) else ""
        if not (_NO_CUT_CHAR_RE.match(a) and b and _NO_CUT_CHAR_RE.match(b)):
            return i
    return limit


def _split_chunks(text, max_chars, measure=None):
    """Cat khoi text dai thanh manh nho hon gioi han cua provider,
    cat tai RANH GIOI CAU de khong cat doi cau giua chung. Cau nao
    dai hon ca gioi han thi cat tai khoang trang cuoi (khong cat giua tu).
    - Tieng CJK khong co khoang trang sau dau cau: tach ngay sau dau
      cau CJK (。！？) chu khong doi khoang trang.
    - Viet tat (Dr., Mr., U.S.) duoc bao ve truoc khi tach.
    - ``measure``: ham do do dai (mac dinh len = ky tu; Google dung
      _query_bytes = byte sau percent-encode).
    """
    measure = measure or len
    if measure(text) <= max_chars:
        return [text]
    from .layout import protect_abbr_dots, unprotect_abbr_dots

    guarded = protect_abbr_dots(text)
    # Tach sau dau cau Latin (can khoang trang) HOAC dau cau CJK
    # (khong can khoang trang) HOAC dau ; (co khoang trang).
    parts = re.split(r"(?<=[.!?;])\s+|(?<=[。！？；])", guarded)
    # m-1: re.split tach ca sau "2." (so danh sach) nen "2." tro
    # thanh 1 phan rieng, roi ghep vao cuoi chunk truoc ("...every
    # day. 2." | "Rest...") - cat so khoi noi dung cua no. Ghep phan
    # chi co so danh sach vao phan ke tiep. Chi nhan dang so 1-3 chu
    # so dung 1 minh (khong nhan "100." trong cau - so do nam trong
    # phan cau cua no, khong bao gio dung rieng 1 phan).
    fixed, pending = [], ""
    for part in parts:
        if pending:
            part = pending + " " + part
            pending = ""
        if re.fullmatch(r"\d{1,3}\.", part.strip()):
            pending = part.strip()
            continue
        fixed.append(part)
    if pending:
        # So danh sach o cuoi text, khong co noi dung theo sau -
        # giu nguyen (khong mat chu).
        fixed.append(pending)
    parts = fixed
    chunks, cur = [], ""
    for part in parts:
        if measure is len:
            fits = len(cur) + len(part) + 1 <= max_chars
        else:
            fits = measure((cur + " " + part) if cur else part) <= max_chars
        if fits:
            # Cau CJK noi lien nhau khong khoang trang - ghep bang " "
            # se chen khoang trang thua vao giua cac cau tieng Trung.
            sep = "" if cur and cur[-1] in "。！？；" else " "
            cur = (cur + sep + part).strip() if cur else part
            continue
        if cur:
            chunks.append(cur)
            cur = ""
        while measure(part) > max_chars:
            # Cat cung giua tu lam hong tu khi ghep lai ("wo" + " " +
            # "rd" -> "wo rd"): cat tai khoang trang cuoi cung trong
            # gioi han neu co, chi cat cung khi gap tu dai bat thuong.
            if measure is len:
                cut = max(part.rfind(" ", 0, max_chars), part.rfind("\n", 0, max_chars))
                if cut <= 0:
                    cut = max_chars
            else:
                cut = _safe_cut(part, max_chars, measure)
            chunks.append(part[:cut])
            part = part[cut:].lstrip(" \n")
        cur = part
    if cur:
        chunks.append(cur)
    return [unprotect_abbr_dots(c) for c in chunks] or [text]


# ------------------------------------------------------------------ providers
_RESULT_DIV_RE = re.compile(
    r'<div\s+class="(?:t0|result-container)">(.*?)</div>', re.IGNORECASE | re.DOTALL
)
_TAG_RE = re.compile(r"<[^>]+>")
_BR_RE = re.compile(r"(?i)<br\s*/?>")


def _extract_google_result(page_html):
    """Lay text dich trong div.t0 / div.result-container cua trang
    translate.google.com/m. Tra ve None neu khong co div ket qua."""
    m = _RESULT_DIV_RE.search(page_html or "")
    if not m:
        return None
    inner = _BR_RE.sub("\n", m.group(1))
    inner = _TAG_RE.sub("", inner)
    out = html_lib.unescape(inner).strip()
    return out or None


def _is_google_block(status_code, final_url, body, has_result):
    """Google co dang chan mang nay khong (phan biet voi loi thuong)?
    429, redirect sang google.com/sorry/, hoac trang co chu CAPTCHA
    ma khong co ket qua dich. Co ket qua thi khong phai bi chan."""
    # m-5: co ket qua thi khong phai bi chan - kiem tra TRUOC 429 va
    # /sorry/ (docstring da noi vay tu dau, code cu lam nguoc nen
    # ket qua dich co san trong body 429 bi vut di).
    if has_result:
        return False
    if status_code == 429:
        return True
    try:
        path = urlparse(final_url or "").path or ""
    except Exception:
        path = ""
    if path.startswith("/sorry/"):
        return True
    low = (body or "").lower()
    return any(marker in low for marker in _CAPTCHA_MARKERS)


_FUNCTION_WORDS = frozenset(
    "a an and are as at be by for from has have in into is it its of on or that the this "
    "to was were which with without le la les de des du et en un une est pour par dans sur "
    "au aux avec".split()
)


def _looks_like_names(text):
    """Doan chi gom ten rieng / tieu de / thuong hieu / ma (khong co tu chuc
    nang nhu and/of/the/de/la) -> dich vu online tra y nguyen la HOP LE
    (vd "ELSEVIER Saunders", "JOHN A. SMITH | MARY P. JONES")."""
    words = re.findall(r"[^\W\d_]+", text or "")
    # Chu cai viet hoa dung mot minh ("A." trong "JOHN A. SMITH") la chu
    # ky ten, khong phai mao tu "a".
    if any(w.lower() in _FUNCTION_WORDS for w in words if not (len(w) == 1 and w.isupper())):
        return False
    # fix45 final S4 (G3 m-8): "SEVERE ANEMIA", "ACUTE KIDNEY INJURY", "Heart Failure",
    # "BLOOD TESTS" KHONG phai ten rieng: moi tu (>= 3 chu) la tu THUONG tieng Anh
    # (tu dien Tesseract eng) va co >= 1 tu y khoa (tu dien chuyen nganh) -> phai dich.
    # Ten nguoi/nha xuat ban ("JOHN SMITH", "ELSEVIER Saunders", "Oxford") khong co tu
    # y khoa nao -> giu nhu cu.
    long_ws = [w.lower() for w in words if len(w) >= 3]
    if long_ws:
        lower, med = _common_med_vocab()
        if lower and all(w in lower for w in long_ws) and any(w in med for w in long_ws):
            return False
        # 1.6.8.3 M3: KHONG doi luat ten rieng (thu doi -> 'JOHN SMITH' / 'MARY P. JONES' thanh tu thuong vi tu dien
        # Tesseract eng co ca ten: hoi quy test_fix44 T5 / test_final_s4 G5d tren PC). Ban Google tra y nguyen duoc chap
        # nhan nhu cu; lop PDF (_same_block_has_word, src auto -> tu dien Viet + Anh) TO VANG 'giu goc' cho chu co tu that.
    return True


_CMV = None


def _common_med_vocab():
    """(EN_LOWER, tu y khoa tieng Anh trong MEDICAL_GLOSSARY + MED_TERMS) - nap 1 lan."""
    global _CMV
    if _CMV is None:
        try:
            from .en_lexicon import EN_LOWER
            from .medical import MEDICAL_GLOSSARY
            from .offline_quality import MED_TERMS

            med = set()
            for k in MEDICAL_GLOSSARY:
                med.update(x.lower() for x in re.findall(r"[A-Za-z]+", k))
            for k, v in MED_TERMS.items():
                med.update(x.lower() for x in re.findall(r"[A-Za-z]+", k))
                for f in v.get("en", []):
                    med.update(x.lower() for x in re.findall(r"[A-Za-z]+", f))
            med = {w for w in med if len(w) >= 3} - set(_FUNCTION_WORDS)
            _CMV = (EN_LOWER, frozenset(med))
        except Exception:  # noqa: BLE001 - thieu du lieu -> hanh vi cu
            _CMV = (frozenset(), frozenset())
    return _CMV


_NAME_TOKEN_RE = re.compile(r"(?:[A-Z][A-Za-z'\u2019-]*\.?|[A-Z]?[A-Za-z]*(?:[A-Z]\.){1,4}[A-Z]?)$")
_INITIAL_RE = re.compile(r"(?:^|\s)(?:[A-Z]\.){1,4}(?=\s|$)|[A-Za-z](?:[A-Z]\.){2,4}(?=\s|$)")


def _is_person_name_list(text):
    """fix44: dong chi gom TEN NGUOI co chu ky viet tat, vd bia sach that
    "JOHN A. SMITH | MARY P. JONES | PETER A.S.H. BROWN". Ten nguoi
    khong dich - giu nguyen la dung (Google cung tra y nguyen). Phai co it
    nhat 1 chu ky viet tat ("A.", "A.S.H.") de "CLINICAL IMMUNOLOGY" hay
    "SEVENTH EDITION" (khong phai ten) KHONG bao gio bi bo qua."""
    # Vun OCR o hai dau dong ("... BROWN —" do that tren bia) khong phai chu.
    t = (text or "").strip().strip(" \u2014\u2013-|\u2022\u00b7:;,_~")
    if not t or "\n" in t or len(t) > 200 or not _INITIAL_RE.search(t):
        return False
    segs = [g.strip() for g in re.split(r"\s*[|,;\u2022\u00b7/&]\s*|\s+and\s+", t) if g.strip()]
    for g in segs:
        toks = g.split()
        if not 2 <= len(toks) <= 5 or not all(_NAME_TOKEN_RE.match(x) for x in toks):
            return False
        if any(x.strip(".").lower() in _FUNCTION_WORDS for x in toks if len(x.strip(".")) > 1):
            return False
    # >= 2 ten (danh sach tac gia) - 1 cum le ("Vitamin B. Complex") van dich.
    return len(segs) >= 2


# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24. Source: pdf2zh/translator.py GoogleTranslator._fetch
# (`with self.pace.turn(): ... self.session.get(...)`, GOOGLE_PACE shared by
# every translator, RequestPace itself in app/google_batch.py). SachDich
# changes: a thread-local marker so the page batcher (which already holds the
# turn) does not take the non-reentrant lock twice.
# (import threading as _threading_mod: o dau file)

_PACE_HELD = _threading_mod.local()


def _paced(fn):
    """fix45 (port VI RequestPace cho duong TUNG DONG): moi request Google
    that (requests /m hoac phien trinh duyet) giu khe request duy nhat cua
    ca tien trinh, cach request truoc >= GOOGLE_PACE.GAP (5 s) tinh tu luc
    nhan tra loi - y nhu VI ``with self.pace.turn(): session.get(...)``.
    Da o trong luot (lo prefetch dang giu turn, hoac goi long nhau) -> goi
    thang, khong khoa lai (Lock khong reentrant)."""
    from .google_batch import GOOGLE_PACE

    if getattr(_PACE_HELD, "depth", 0):
        return fn()
    with GOOGLE_PACE.turn():
        _PACE_HELD.depth = 1
        try:
            return fn()
        finally:
            _PACE_HELD.depth = 0


class _pace_already_held:
    """Danh dau luong hien tai dang giu GOOGLE_PACE (lo prefetch)."""

    def __enter__(self):
        self._old = getattr(_PACE_HELD, "depth", 0)
        _PACE_HELD.depth = self._old + 1
        return self

    def __exit__(self, *exc):
        _PACE_HELD.depth = self._old
        return False


def _google_translate(text, src, dst):
    """fix45 (port VI OutageBackoff, app/google_batch.py): mat mang / Google
    HTTP 5xx -> moi doan cung cho theo lich 5-10-20-40-60 s roi gui lai CUNG
    doan (khong bo doan); qua 120 s -> GoogleOutageError -> provider ke tiep,
    van 1 lan thu Google moi luot cho. 429/CAPTCHA KHONG cho o day."""
    from .google_batch import call_through_outage

    return call_through_outage(lambda: _google_translate_once(text, src, dst))


def _window_closed_error(exc):
    """fix45: loi 'cua so/trinh duyet Google da bi dong' (user tu dong) - khac
    voi 'khong mo duoc trinh duyet'. User dong CA trinh duyet -> ket noi CDP
    mat ('Mất kết nối trình duyệt')."""
    s = str(exc)
    return "đã bị đóng" in s or "Mất kết nối trình duyệt" in s


def _record_google_volume(text):
    """1.6.8.4 huong 1+3: ghi 1 luot goi Google that vao so luong goi
    (thoi diem + so ky tu, khong noi dung) cho ngan sach phien/ngay va
    log tu hoc nguong khi bi chan. Loi ghi so khong bao gio hong dich."""
    try:
        from . import volume_budget as _vb

        _vb.record_request(len(text or ""), kind="google")
    except Exception:  # noqa: BLE001
        pass


def _google_translate_once(text, src, dst):
    """Goi truc tiep translate.google.com/m va tu phan loai ket qua.

    Ly do khong dung deep-translator o day: deep-translator chi nhin
    thay status 429; trang CAPTCHA (HTTP 200, khong co div ket qua)
    thi no chi raise TranslationNotFound chung chung - app khong biet
    duong nao de mo trinh duyet cho nguoi dung xac minh. Tu fetch thi
    phan biet duoc: 429 / redirect /sorry/ / chu CAPTCHA / mat ket qua.
    HTML CAPTCHA khong bao gio duoc tra ve lam 'ban dich'."""
    _record_google_volume(text)
    r = _paced(
        lambda: requests.get(
            GOOGLE_TRANSLATE_URL,
            params={"sl": src, "tl": dst, "q": text},
            timeout=30,
        )
    )
    final_url = getattr(r, "url", GOOGLE_TRANSLATE_URL)
    body = getattr(r, "text", "") or ""
    result = _extract_google_result(body)
    if _is_google_block(r.status_code, final_url, body, result is not None):
        if r.status_code == 429:
            # fix45 (port VI NetworkBlock.refused): ton trong Retry-After
            # (so giay hoac ngay HTTP) - truoc day header bi bo qua.
            headers = getattr(r, "headers", None) or {}
            try:
                hdr = headers.get("Retry-After")
            except Exception:  # noqa: BLE001
                hdr = None
            raise RateLimitedError(
                "Google giới hạn tốc độ (HTTP 429)",
                retry_after_seconds=parse_retry_after_header(hdr),
            )
        raise GoogleVerificationNeeded(
            "Google yêu cầu xác minh (CAPTCHA)",
            verification_url=build_google_verification_url(text, src, dst),
        )
    # m-5 (tiep): co ket qua dich thi tra ve ngay, ke ca khi status
    # la 429 (Google doi khi tra 429 kem ket qua) - ket qua co san
    # quy hon bao loi. Chi khi KHONG co ket qua moi xet status loi.
    if result is not None:
        if result == text.strip():
            return text.strip()
        return result
    # fix45 (port VI _fetch): 5xx = mat dich vu (OutageBackoff cho roi gui
    # lai); 400/413/414 = Google tu choi DUNG doan nay (gui lai vo ich ->
    # SegmentRejectedError, sang provider ke tiep ngay); 4xx khac = dich vu
    # khong dung duoc (ServiceUnavailableError, khong lap lai tung doan);
    # 200 khong co ket qua = InvalidResponseError (thu lai GLITCH_ATTEMPTS).
    if r.status_code >= 500:
        raise RuntimeError(f"Google trả HTTP {r.status_code}")
    if r.status_code in (400, 413, 414):
        raise SegmentRejectedError(f"Google từ chối đoạn này (HTTP {r.status_code})")
    if r.status_code >= 400:
        raise ServiceUnavailableError(f"Google trả HTTP {r.status_code}")
    raise InvalidResponseError("Google không trả về kết quả dịch")


_PROVIDER_LABEL = {"google": "Google", "libretranslate": "LibreTranslate", "argos": "Dịch offline"}


def _offline_engine_text(used=None, tried=None):
    """fix45 final S1 (R2 realpc2 (a)): nhan doc duoc cho lop offline KEM engine
    that: "Dịch offline (VinAI)" / "Dịch offline (đã thử VinAI, M2M100)"."""
    if not used and not tried:
        return "Dịch offline"  # 1.6.8.3: khong import offline_mt chi de lay nhan (mat mang o Chi online)
    from .offline_mt import ENGINE_LABELS

    def _nm(lbl):
        return " → ".join(ENGINE_LABELS.get(x, x) for x in str(lbl).replace(",", "+").split("+") if x)

    if used:
        return f"Dịch offline ({_nm(used)})"
    # B2 (do that syn_cjk_zh: "đã thử unknown, M2M100"): duong "mixed" khong co
    # cap OPUS nao -> nhan noi bo "unknown" - khong dua chu nay ra cho user.
    tried = [t for t in (tried or []) if t and t != "unknown"]
    if tried:
        return "Dịch offline (đã thử " + ", ".join(_nm(t) for t in tried) + ")"
    return "Dịch offline"


def _offline_label_of(obj):
    used = getattr(obj, "last_offline_engine", None)
    return _offline_engine_text(None if used == "none" else used, getattr(obj, "last_offline_tried", None))


def _label_offline_msg(msg, label):
    """'argos: ...' / 'argos [E-TR-04]: ...' -> '<label>: ...' (giu nguyen ma loi)."""
    m = re.match(r"argos(?=:|\s\[)", msg or "")
    return (label + msg[m.end():]) if m else msg

_HTTP_USER_RULES = (
    (re.compile(r"giới hạn tốc độ \(HTTP 429\)", re.I), "tạm chặn"),
    (re.compile(r"\s*\(HTTP \d{3}\)"), ""),
    (re.compile(r"trả HTTP 5\d\d"), "tạm lỗi máy chủ"),
    (re.compile(r"trả HTTP 4\d\d"), "từ chối yêu cầu"),
    (re.compile(r"\bHTTP \d{3}\b"), "lỗi máy chủ"),
    (re.compile(r"\b429 Too Many Requests\b|\bToo Many Requests\b", re.I), "tạm chặn"),
    (re.compile(r"\s*\(429\)"), ""),
)


def _user_msg(msg):
    """Thong bao cho USER: bo ma HTTP tho ("HTTP 429", "(HTTP 400)") - ma chi
    con trong log (log_event giu nguyen chuoi goc)."""
    out = str(msg)
    for rx, rep in _HTTP_USER_RULES:
        out = rx.sub(rep, out)
    return out


def _clock_in(seconds):
    """'HH:MM' gio DIA PHUONG sau ``seconds`` giay (epoch, khong UTC)."""
    from .warn_i18n import local_clock

    return local_clock(time.time() + float(seconds or 0))


def _libre_translate(text, src, dst, url):
    """UIC: LibreTranslate da AN HOAN TOAN (online chi Google). Ham giu lai chi
    de ma/test cu import duoc - KHONG BAO GIO goi mang, luon raise."""
    raise RuntimeError("LibreTranslate không còn được hỗ trợ (dịch online chỉ dùng Google)")


_SLOT_TOKEN_RE = re.compile(r"(_{2}[A-Za-z]{2,4}\d+_{2})")


def _upper_keep_slots(text):
    parts = _SLOT_TOKEN_RE.split(text or "")
    return "".join(p if i % 2 else p.upper() for i, p in enumerate(parts))


# fix45 final S1 (do that real_book_scan300, raw final/S1/probe/rb_right_after.log
# + ev.log): khoang so nguyen "2-4" bi protect_medical_text che thanh "__SD3__"
# TRUOC khi vao mo hinh offline -> VinAI/M2M/Argos (ca 3) deu ra "mỗi tuần
# __SD3__" (sai nghia "every 2-4 weeks") -> ca doan 13 dong bi giu tieng Anh;
# nhin thay so that thi ca 3 dich dung "mỗi 2-4 tuần". Mo hinh offline nhan
# KHOANG SO NGUYEN that (cong offline_quality kiem so + "every N weeks", va
# _validate_translation (d) dem dung gia tri bao ve -> sai/doi so van bi chan).
_INT_RANGE_FULL_RE = re.compile(r"\d+\s*[-–—]\s*\d+")


def _offline_unmask_ranges(text, slots):
    if not text or not slots:
        return text
    for key, val in slots.items():
        if key in text and _INT_RANGE_FULL_RE.fullmatch(str(val).strip()):
            text = text.replace(key, str(val))
    return text


def offline_disabled(settings=None):
    """G3a (user 2026-11-25 18:20): che do "Chỉ dịch online" -> True = cam goi
    bo dich offline (xem config.offline_disabled)."""
    return config.offline_disabled(settings)


def _argos_translate(text, src, dst, terms=None):
    """Dich OFFLINE tren may (v1.6.6): mo hinh Argos/OPUS-MT chay truc
    tiep bang ctranslate2 (app/offline_mt.py) - mien phi, KHONG gioi
    han, khong can mang. en<->vi dong goi san; cap khac tu tai mien phi
    1 lan; thieu cap truc tiep thi di vong qua tieng Anh. terms = tu
    dien chuyen nganh (ap chinh xac - xem offline_mt.translate)."""
    from . import offline_mt

    if offline_disabled():  # G3a: che do "Chỉ dịch online"
        raise offline_mt.OfflineDisabledError("Chế độ chỉ dịch online: không dịch offline")

    # fix45: ten rieng (tac gia so huu "HOLLOWAY'S", ten noi bang AND, nha
    # xuat ban) KHONG duoc dich nghia: bia that "BAKER AND HOLLOWAY'S
    # ESSENTIALS OF" -> offline ra "...CUA NHA NGUYEN VA HAO QUANG". Dong chi
    # gom ten nha xuat ban -> giu nguyen (khong qua mo hinh, giu hoa/thuong).
    if _is_publisher_line(text) or _is_person_name_list(text):
        return text
    # fix45 final S4 (do that bia 1.pdf: "SEVENTH EDITION" -> "PHIÊN BẢN THỨ
    # BẢY" = tu phan mem): dong CHI LA thong tin sach (an ban / tap / chuong /
    # phan) -> ban dich TAT DINH (medical.book_metadata_vi), khong qua mo hinh;
    # cum an ban trong dong dai hon -> thuat ngu bat buoc cho mo hinh.
    _en_vi = str(src or "").lower().startswith("en") and str(dst or "").lower().startswith("vi")
    if _en_vi:
        from .medical import book_metadata_terms, book_metadata_vi

        _meta = book_metadata_vi(text)
        if _meta:
            return _meta
        _mt = book_metadata_terms(text)
        if _mt:
            terms = dict(terms or {})
            for k, v in _mt.items():
                terms.setdefault(k, v)
    # fix45: ca dong CHINH LA 1 thuat ngu trong tu dien (dong tieu de bia
    # "IMMUNOLOGY" -> mo hinh ra "KHOA MIEN DICH") -> dung dung tu dien.
    key = (text or "").strip().lower()
    if terms and key in terms and terms[key]:
        v = terms[key]
        st = text.strip()
        if st.isupper():
            v = v.upper()
        elif st[:1].isupper():
            v = v[:1].upper() + v[1:]
        return v
    names = _proper_name_terms(text, en_names=str(src or "").lower().startswith("en"))
    if names:
        terms = dict(terms or {})
        for k, v in names.items():
            terms.setdefault(k.lower(), v)
    if _is_all_caps(text):
        # fix44 (bia sach that): mo hinh offline dich chu IN HOA ra rac
        # ("SEVENTH EDITION" -> "NHỮNG CÂU CHUYỆN", "CLINICAL IMMUNOLOGY" ->
        # "TIẾNG LINH") nhung dich dung khi viet thuong ("Phiên bản thứ bảy",
        # "Y khoa miễn dịch"). Dich ban viet thuong roi IN HOA lai.
        # fix45 p3 (do that h6h9 PPTX "ICD-10 E11.9"): KHONG ha chu ma che
        # "__SD0__" -> "__sd0__" (cong kiem bao "còn chữ chưa dịch: sd", va
        # .upper() sau do moi khoi phuc duoc) - chi ha chu phan van ban.
        def _lower_keep_slots(ln):
            parts = _SLOT_TOKEN_RE.split(ln)
            out = []
            for i, part in enumerate(parts):
                if i % 2:
                    out.append(part)
                elif i == 0:
                    out.append(part[:1] + part[1:].lower())
                else:
                    out.append(part.lower())
            return "".join(out)

        low = "\n".join(_lower_keep_slots(ln) for ln in text.split("\n"))
        res = offline_mt.translate(low, src, dst, terms=terms, allow_download=False)
        return _upper_keep_slots(res)
    if _CAPS_WORD_RE.search(text):
        # fix44: dong lan IN HOA + thuong ("SEVENTH EDITION with website" ->
        # do that "SVENTETETEDETET với trang web"): ha tu IN HOA >= 4 chu
        # (khong dung toi viet tat ngan HIV, CD4, IgG) roi dich.
        # fix45 final S1: ten rieng IN HOA (NORTHGATE) giu NGUYEN dang IN HOA -
        # chi ha tu thuong (do that cover_300: ra "Y tế Northgate" thay vi giu
        # dung chu goc "NORTHGATE").
        low = _CAPS_WORD_RE.sub(
            lambda m: m.group(0) if (names and m.group(0) in names) else m.group(0).capitalize(), text
        )
        return offline_mt.translate(low, src, dst, terms=terms, allow_download=False)
    return offline_mt.translate(text, src, dst, terms=terms, allow_download=False)


_CAPS_WORD_RE = re.compile(r"\b[A-Z]{4,}\b")

# fix45: nha xuat ban sach y khoa/khoa hoc pho bien (ten rieng, khong dich).
_PUBLISHERS = frozenset(
    "wiley blackwell elsevier springer thieme saunders mosby lippincott williams wilkins "
    "mcgraw-hill mcgraw hill churchill livingstone jaypee wolters kluwer crc routledge pearson "
    "cengage karger hogrefe lange appleton medical publishers press inc ltd llc gmbh co &".split()
)
_POSSESSIVE_RE = re.compile(r"(?<![\w'\u2019])([A-Z][A-Za-z\-]{1,30})['\u2019][sS](?!\w)")


def _is_publisher_line(text):
    """Dong chi gom ten nha xuat ban ("ELSEVIER Saunders", "Thieme Stuttgart")."""
    toks = re.findall(r"[^\W\d_][\w\-&]*|&", (text or "").strip())
    if not toks or len(toks) > 6 or "\n" in (text or "").strip():
        return False
    core = [t.lower() for t in toks]
    return any(t in _PUBLISHERS for t in core[:1]) and all(
        t in _PUBLISHERS or t in ("and",) for t in core
    ) and sum(t not in ("and", "&", "medical", "press", "inc", "ltd", "llc", "gmbh", "co", "publishers") for t in core) >= 1


def _proper_name_terms(text, en_names=False):
    """{cum_goc: gia_tri_giu} cac ten rieng phai giu nguyen khi dich offline.
    - So huu "HOLLOWAY'S" -> giu "Holloway"/"HOLLOWAY" (bo 's, tieng Viet noi "cua").
    - Ten noi truoc ten so huu bang AND/&: "BAKER AND HOLLOWAY'S" -> giu "BAKER".
    - Ten nha xuat ban trong dong.
    Chi nhan chu VIET HOA dau (hoac IN HOA) - khong dong vao tu thuong."""
    out = {}
    t = text or ""
    for m in _POSSESSIVE_RE.finditer(t):
        name = m.group(1)
        if name.lower() in _FUNCTION_WORDS or name.lower() in ("it", "one", "today", "world"):
            continue
        out[m.group(0)] = name
        before = t[: m.start()].rstrip()
        mm = re.search(r"([A-Z][A-Za-z\-]{1,30})\s+(?:AND|and|&)$", before)
        if mm and mm.group(1).lower() not in _FUNCTION_WORDS:
            out[mm.group(1)] = mm.group(1)
    for w in re.findall(r"[A-Za-z][\w\-]*", t):
        lw = w.lower()
        if lw in _PUBLISHERS and lw not in ("medical", "press", "inc", "ltd", "llc", "gmbh", "co", "publishers", "williams") and w[:1].isupper():
            out[w] = w
    # fix45 final S1 (do that wintest cover_300 "NORTHGATE Medical" -> E-TR-04
    # "còn chữ chưa dịch: Northgate"): tu IN HOA >= 4 chu ma tu dien tieng Anh
    # cua Tesseract eng CHI co o dang Viet Hoa (khong co dang viet thuong, va
    # goc tu bo duoi -s/-es/-ed... cung khong phai tu thuong) = TEN RIENG
    # (nha xuat ban, ho ten) -> giu NGUYEN chu goc khi dich. Tu thuong IN HOA
    # (HEART, FAILURE, MEDICAL) va tu khong co trong tu dien (vun OCR
    # "FAILUBE") KHONG bao gio duoc coi la ten -> van dich / van bi cong bat.
    # Chi ap cho ban goc TIENG ANH (tu dien la tieng Anh): xem _argos_translate.
    if en_names:
        from .offline_quality import en_proper_name

        for w in _CAPS_WORD_RE.findall(t):
            if w not in out and en_proper_name(w):
                out[w] = w
    return out


def _is_all_caps(text):
    letters = [c for c in text or "" if c.isalpha() and c.lower() != c.upper()]
    if len(letters) < 4:
        return False
    return sum(c.isupper() for c in letters) >= 0.9 * len(letters)


def _apply_user_glossary(text, glossary):
    """Chi ap dung tu dien RIENG cua nguoi dung, KHONG dung tu dien
    y khoa. Dung sai cho nay (goi apply_medical_glossary cho moi
    chuyen nganh) lam "discharge" trong van ban PHAP LY bi dich thanh
    "xuat vien" thay vi nghia phap ly - tu dien y khoa chi duoc dung
    khi chuyen nganh la y te (hoac nguoi dung bat tuy chon do)."""
    if not glossary:
        return text
    for term in sorted(glossary, key=len, reverse=True):
        vi = glossary[term]
        pat = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)

        def _rep(m, vi=vi):
            orig = m.group(0)
            if orig[:1].isupper():
                return vi[:1].upper() + vi[1:]
            return vi

        text = pat.sub(_rep, text)
    return text


def _count_occurrences(text, value):
    """Dem so lan gia tri bao ve xuat hien, theo ranh gioi tu (C-3):
    'OR' dung mot minh moi dem, khong dem 'OR' trong 'WORD'. Gia tri
    bat dau/ket thuc bang ky tu khong phai chu cai thi dem thuong."""
    if not value:
        return 0
    try:
        return len(re.findall(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text or ""))
    except Exception:
        return (text or "").count(value)


# MINORFIX-C F1 (cong PC that 2026-11-30, B5/A4 xuat bo cuc sach Roitt tr.545): chu cua
# khoi PDF giu dau GACH NOI NGAT DONG ("alemtu- zumab"); Google noi lai thanh "alemtuzumab"
# -> ban dich co 2 lan gia tri bao ve, ban goc dem duoc 1 (lan dau bi ngat) -> (d) loai
# nham E-PLACE-01, ca doan giu goc (luot dich cong viec dung doan da noi gach -> qua).
# Dem them tren ban goc DA NOI gach ngat dong (chu + gach + KHOANG TRANG + chu, hoac gach
# mem U+00AD); mat that / thua that (khac CA hai cach dem) van bi loai.
# FIX-F9: "Insulin- dependent" (gach + cach trong dong, sach F8 G1 Bang 5.7) -> "Insulin-dependent";
# KHONG noi gach treo truoc lien tu ("pre- and post-", "α- or β-").
_HYPHEN_SPACE_COMPOUND = re.compile(
    r"(?<=[A-Za-z]{2})[-\u2010] (?=(?!(?:and|or|nor|to|versus|vs|than|but)\b)[a-z]{2})")
_LINEBREAK_HYPHEN = re.compile(r"(?<=[^\W\d_])(?:[-\u2010\u2011]\s+|\u00ad\s*)(?=[^\W\d_])")


def _dehyphenate(text):
    return _LINEBREAK_HYPHEN.sub("", text or "")


_BREAK_PAIR = re.compile(r"\b([A-Za-z]{2,})[-\u2010] ([a-z]{2,})\b")


def _join_breaks_seen_in_para(text):
    """PREP-6 (1.6.8, G3 test_minorc_pdf_f1): "rituxi- mab" (gach ngat dong con trong chu sach) -> "rituximab"
    CHI khi dang noi lien xuat hien o CHO KHAC trong cung doan (bang chung tu chinh van ban, khong doan chu).
    Truoc day _HYPHEN_SPACE_COMPOUND bien no thanh "rituxi-mab" -> bao ve thanh gia tri rieng, ban dich ra
    "rituxi-mab" va dem gia tri bao ve lech -> E-PLACE-01 gia -> CA DOAN giu nguyen chua dich (co tu 1.6.7).
    Tu ghep that ("Insulin- dependent") khong co dang noi lien trong doan -> giu nhu cu."""
    if not text or "- " not in text and "\u2010 " not in text:
        return text

    def _rep(m):
        joined = m.group(1) + m.group(2)
        rest = text[:m.start()] + " " + text[m.end():]
        if re.search(r"(?<![^\W\d_])" + re.escape(joined) + r"(?![^\W\d_])", rest, re.IGNORECASE):
            return joined
        return m.group(0)

    return _BREAK_PAIR.sub(_rep, text)


_GLUE_HYPHEN = re.compile(r"(?<=[^\W\d_])[-\u2010\u2011](?=[^\W\d_])")


def _protected_count_ok(para, out, value):
    """So lan gia tri bao ve trong ban dich khop ban goc - tinh ca truong hop ban goc
    ngat dong bang gach noi ma ban dich da noi lai (hoac nguoc lai).

    GATEFIX (cong PC that 2026-11-30 G1, Roitt tr.177 + Chapel tr.130, Google that):
    (1) gach noi tu ghep bi ngat dong ("peptide- containing") -> noi gach thanh
    "peptidecontaining" lam MAT lan nhac -> so lan "dung" co the la so dem tren ban goc
    THO hoac ban goc da noi gach -> lay so LON hon cua moi ben (mat 1 lan nhac van lech). (2) gia tri bao ve KHONG co chu so (ten thuat ngu/thuoc, vd "peptide")
    ma ban dich co THEM lan nhac DUNG bang so lan dang so nhieu cua no trong goc
    ("peptides" -> Google "các peptide") - khong mat gi -> khong loai ca doan. MAT lan nhac (it hon) van
    loai; gia tri co chu so (lieu, ma, CD4...) van phai khop DUNG."""
    # so lan "that" trong ban goc = nhieu hon trong 2 cach dem (noi gach lam hien ra lan nhac
    # bi ngat "alemtu- zumab", hoac lam mat lan nhac trong tu ghep "peptide- containing")
    want = max(_count_occurrences(para, value), _count_occurrences(_dehyphenate(para), value))
    if value and "-" in value and ("- " in (para or "") or "\u2010 " in (para or "")):
        # V168-NEXT-1 (G4 p3 "high- dose co- trimoxazole", 1.6.8): _protect_para noi tu ghep "co- trimoxazole"
        # -> "co-trimoxazole" (_HYPHEN_SPACE_COMPOUND / _join_breaks_seen_in_para) TRUOC khi bao ve, nen gia tri bao ve
        # co gach ma ban goc tho thi "co- trimoxazole" -> dem tren goc tho = 0, ban dich = 1 -> E-PLACE-01 gia ->
        # cau giu nguyen tieng Anh. Dem them tren goc DA chuan hoa dung nhu buoc bao ve (khong noi long: van phai khop).
        _np = _HYPHEN_SPACE_COMPOUND.sub("-", _join_breaks_seen_in_para(para))
        want = max(want, _count_occurrences(_np, value))
    got = max(_count_occurrences(out, value), _count_occurrences(_dehyphenate(out), value))
    if got < want and value and "-" not in value:
        # PREP-6: "rituxi-mab" (gach ngat dong da bi dinh lien) van la 1 lan nhac cua "rituximab"
        got = max(got, _count_occurrences(_GLUE_HYPHEN.sub("", _dehyphenate(out)), value))
    if got == want:
        return True
    if got > want and value and not re.search(r"\d", value):
        # chi chap nhan phan THUA giai thich duoc boi dang so nhieu cua chinh thuat ngu
        # trong ban goc ("peptides" -> Google "các peptide"); thua that (khong co dang so
        # nhieu trong goc) van loai nhu MINORFIX-C F1.
        try:
            _pl = re.compile(r"(?<!\w)" + re.escape(value) + r"(?:s|es)(?!\w)")
            n_pl = max(len(_pl.findall(para or "")), len(_pl.findall(_dehyphenate(para))))
        except re.error:
            n_pl = 0
        return got <= want + n_pl
    return False


# ------------------------------------------------------------------ cong ky hieu ONLINE (realfix F)
# n6 D6 (worker C) kiem < > ≤ ≥ ± × µ ° % cho ban dich OFFLINE. Ban dich
# ONLINE (Google / Libre) truoc day chi qua check_numbers -> "HbA1c < 7%" mat
# "<" van lot (sai lieu y khoa). Google KHONG do duoc tu VM (429) nen online
# KHONG bi chan cung: lech ky hieu -> (i) dich lai RIENG doan do 1 lan,
# (ii) van lech -> giu ban Google, tu chen lai ky hieu khi vi tri CHAC CHAN
# (dung 1 cho thieu, neo vao 1 con so duy nhat), con lai -> gan co
# "cần kiểm tra" (canh bao log + dem review_count cho bao cao). Khong bao gio
# cho qua im lang, khong bao gio bo doan.
REVIEW_MARK = "cần kiểm tra"

# FIXT: ranh gioi cau de chia nho doan bi kiem tra loai. Khong cat sau viet tat
# thuong gap (Fig. 2, e.g., et al., vs., No.) va sau so thap phan (1.5).
_SENT_ABBR = re.compile(
    r"(?:\b(?:Fig|Figs|Tab|Ref|Refs|Eq|Vol|No|Nos|pp|p|vs|cf|ca|approx|al|etc|Dr|Mr|Mrs|Ms|Prof|St|e\.g|i\.e|"
    r"Hình|Bảng|tr|TS|PGS|GS|BS|ThS)\.)$",
    re.IGNORECASE,
)
_SENT_END = re.compile(r"(?<=[.!?。！？;])(\s+)(?=[\"'“(\[]?[A-ZÀ-Ỹ0-9\u4e00-\u9fff])|(\n+)")


def _split_sentences_keep(text):
    """[(cau, khoang_cach_sau)] - ghep lai "".join(c + k) == text (giu nguyen
    xuong dong / khoang trang goc). Cat sau dau ket cau roi chu hoa/so, va tai
    xuong dong ma dong truoc ket thuc bang dau cau."""
    text = text or ""
    out = []
    pos = 0
    for m in _SENT_END.finditer(text):
        a, b = m.span()
        seg = text[pos:a]
        if m.group(2) is not None:
            # xuong dong: chi cat khi dong truoc ket thuc cau (giu cau bi ngat dong)
            if not re.search(r"[.!?。！？:;)]\s*$", seg):
                continue
        if not seg.strip() or _SENT_ABBR.search(seg.rstrip()):
            continue
        out.append((seg, text[a:b]))
        pos = b
    if pos < len(text) or not out:
        out.append((text[pos:], ""))
    # Gop manh qua ngan (< 12 ky tu chu) vao cau truoc - tranh gui \"1.\" rieng.
    merged = []
    for seg, sep in out:
        if merged and len(re.sub(r"\W", "", seg)) < 12:
            pseg, psep = merged[-1]
            merged[-1] = (pseg + psep + seg, sep)
        else:
            merged.append((seg, sep))
    return merged
_SYM_PREFIX = "<>≤≥±"  # dung TRUOC so: "< 7%", "± 2"
_SYM_SUFFIX = "%°"  # dung SAU so: "7%", "38 °C"
_SYM_NUM = r"\d+(?:[.,]\d+)*"
# Dang tuong duong da co san canh so (khong tinh la "thieu" o neo do).
_SYM_NEAR_BEFORE = {
    "<": r"<",
    ">": r">",
    "≤": r"(?:≤|<=|=<|≦|⩽)",
    "≥": r"(?:≥|>=|≧|⩾)",
    "±": r"(?:±|\+\s?/\s?-|\+-)",
}
_SYM_NEAR_AFTER = {
    "%": r"(?:%|phần\s+trăm|percent|per\s+cent|pour\s+cent|prozent|por\s+ciento)(?![A-Za-z])",
    "°": r"(?:°|℃|độ(?![A-Za-zÀ-ỹ])|degrees?(?![A-Za-z])|degrés?|grad(?![A-Za-z]))",
}
# Y nghia ky hieu da duoc dien dat BANG CHU ngay truoc so ("dưới 7%", "at
# least 18") -> chen them ky hieu se thanh lap nghia ("dưới < 7%"): khong tu
# sua, gan co "cần kiểm tra" de nguoi doc xem lai.
_SYM_WORDS_BEFORE = re.compile(
    r"(?:dưới|trên|hơn|nhỏ hơn|lớn hơn|bé hơn|tối đa|tối thiểu|ít nhất|nhiều nhất|không quá|"
    r"không dưới|từ|cộng trừ|less than|fewer than|more than|greater than|at least|at most|"
    r"under|over|above|below|up to|plus or minus|moins de|plus de|au moins|au plus|"
    r"weniger als|mehr als|mindestens|höchstens)\s*$",
    re.IGNORECASE,
)


def _sym_num_rx(num):
    """Regex 1 con so, chap nhan doi dau phan cach (7.5 <-> 7,5)."""
    parts = re.split(r"[.,]", num)
    return re.compile(r"(?<![\d.,])" + r"[.,]".join(re.escape(p) for p in parts) + r"(?![.,]?\d)")


def restore_missing_symbol(src_text, out_text):
    """Chen lai DUNG 1 ky hieu bi mat khi vi tri khong mo ho.

    Tra ``(ban_da_sua, "")`` hoac ``(None, ly_do)``. Chi sua khi: chi thieu 1
    loai ky hieu, thieu dung 1 lan, khong thua ky hieu chat, ky hieu thuoc
    nhom gan voi so (< > ≤ ≥ ± truoc so; % ° sau so), moi neo so xuat hien
    DUNG 1 lan o ca ban goc lan ban dich, va DUNG 1 neo thieu ky hieu (khong
    co dang chu tuong duong ngay truoc). Sau khi chen phai qua lai
    symbol_problems. Ham thuan, khong goi mang."""
    from .offline_quality import symbol_counts, symbol_problems

    sc, oc = symbol_counts(src_text), symbol_counts(out_text)
    if any(oc.get(c, 0) > sc.get(c, 0) for c in _SYM_PREFIX):
        return None, "thừa/đảo ký hiệu so sánh"
    miss = {c: sc[c] - oc.get(c, 0) for c in sc if sc[c] > oc.get(c, 0)}
    if len(miss) != 1:
        return None, "mất nhiều loại ký hiệu"
    (sym, n_miss), = miss.items()
    if n_miss != 1:
        return None, "mất nhiều hơn 1 ký hiệu"
    if sym not in _SYM_PREFIX + _SYM_SUFFIX:
        return None, f"không tự khôi phục loại ký hiệu {sym}"
    occ = [m.start() for m in re.finditer(re.escape(sym), src_text or "")]
    if len(occ) != sc[sym]:
        return None, "bản gốc viết ký hiệu ở dạng khác"
    lacking = []
    for pos in occ:
        if sym in _SYM_PREFIX:
            a = re.match(r"(\s*)(" + _SYM_NUM + r")", src_text[pos + 1:])
            if not a:
                return None, "ký hiệu không gắn với số"
            spacing, num = a.group(1), a.group(2)
        else:
            a = re.search(r"(" + _SYM_NUM + r")(\s*)$", src_text[:pos])
            if not a:
                return None, "ký hiệu không gắn với số"
            num, spacing = a.group(1), a.group(2)
        rx = _sym_num_rx(num)
        if len(rx.findall(src_text)) != 1:
            return None, "số neo xuất hiện nhiều lần trong bản gốc"
        hits = list(rx.finditer(out_text or ""))
        if len(hits) != 1:
            return None, "số neo không duy nhất trong bản dịch"
        om = hits[0]
        if sym in _SYM_PREFIX:
            before = out_text[: om.start()]
            if re.search(_SYM_NEAR_BEFORE[sym] + r"\s*$", before):
                continue
            if _SYM_WORDS_BEFORE.search(before):
                return None, "ý nghĩa ký hiệu đã viết bằng chữ"
            lacking.append((om.start(), spacing, "prefix"))
        else:
            if re.match(r"\s*" + _SYM_NEAR_AFTER[sym], out_text[om.end():], re.IGNORECASE):
                continue
            lacking.append((om.end(), spacing, "suffix"))
    if len(lacking) != 1:
        return None, "không xác định được chỗ thiếu"
    at, spacing, kind = lacking[0]
    if kind == "prefix":
        lead = "" if at == 0 or out_text[at - 1].isspace() or out_text[at - 1] in "([" else " "
        fixed = out_text[:at] + lead + sym + spacing + out_text[at:]
    else:
        rest = out_text[at:]
        if sym == "°":
            # "38,5 C" -> "38,5 °C" (khong thanh "38,5 ° C")
            rest = re.sub(r"^\s+(?=[CFK](?![A-Za-zÀ-ỹ]))", "", rest)
        fixed = out_text[:at] + spacing + sym + rest
    if symbol_problems(src_text, fixed):
        return None, "chèn xong vẫn lệch"
    return fixed, ""


def review_count(translator):
    """Tong so doan ONLINE bi gan co "cần kiểm tra" (cong ky hieu) - lop tren
    (PDF/Office/GUI) so truoc-sau 1 lan goi giong offline_count."""
    n = getattr(translator, "review_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "review_count", 0) or 0
    return n if isinstance(n, int) else 0

# ------------------------------------------------------------------ tu dien: ap SAU khi dich
# fix45 prov (H9): truoc day tu dien chuyen nganh duoc thay THANG vao cau
# goc tieng Anh truoc khi gui dich vu online ("Journal of Tim mạch - Vol
# 12") -> cau tron 2 ngon ngu, Google dich kem. Nay: gui ban goc
# thuan, roi kiem ban dich co dung thuat ngu tu dien chua; thieu thi dich
# lai 1 lan voi thuat ngu che bang placeholder (dich vu giu nguyen
# placeholder, giong cach bao ve so/lieu) va khoi phuc dung tu dien.
_TYPE_N = r"type\s+([0-9]+|I{1,3}|IV)"
_GLOSS_PAT_CACHE = {}


def _gloss_pattern(term, type_n):
    key = (term, type_n)
    pat = _GLOSS_PAT_CACHE.get(key)
    if pat is None:
        if type_n:
            pat = re.compile(
                r"(?:\b" + _TYPE_N + r"\s+)?\b" + re.escape(term) + r"\b(?:,?\s+" + _TYPE_N + r"\b)?",
                re.IGNORECASE,
            )
        else:
            pat = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
        _GLOSS_PAT_CACHE[key] = pat
    return pat


def _gloss_find(text, gdict, type_n=False):
    """Tim thuat ngu tu dien trong text (cum dai truoc, khong chong lan,
    bo qua placeholder). Tra list (start, end, orig, vi) theo vi tri."""
    if not text or not gdict:
        return []
    taken = [(m.start(), m.end()) for m in _SLOT_LENIENT_RE.finditer(text)]
    hits = []
    low = text.lower()
    for term in sorted(gdict, key=len, reverse=True):
        vi = gdict[term]
        if not term or not vi or term.lower() not in low:
            continue
        for m in _gloss_pattern(term, type_n).finditer(text):
            a, b = m.span()
            if any(a < y and x < b for x, y in taken):
                continue
            n = None
            if type_n and m.re.groups >= 2:
                n = m.group(1) or m.group(2)
            out = f"{vi} típ {n.upper()}" if n else vi
            taken.append((a, b))
            hits.append((a, b, m.group(0), out))
    hits.sort()
    return hits


def _gloss_norm(t):
    import unicodedata

    return " ".join(unicodedata.normalize("NFC", t or "").casefold().split())


def _gloss_present(out, vi):
    """Ban dich co chua thuat ngu vi (khong phan biet hoa/thuong, theo
    ranh gioi tu, chuan hoa dau Unicode NFC)."""
    nv = _gloss_norm(vi)
    if not nv:
        return True
    pat = r"(?<!\w)" + r"\s+".join(re.escape(w) for w in nv.split(" ")) + r"(?!\w)"
    return re.search(pat, _gloss_norm(out)) is not None


_GLOSS_NO_INSERT = frozenset("không chẳng chưa giảm tăng kém chống kháng phi bán tiền hậu siêu".split())


def _gloss_present_for(out, vi, dst):
    """FIXEYE-4: nhu _gloss_present; ban dich TIENG ANH chap nhan bien the hinh thai (thuat ngu
    "eosinophils" <-> ban dich "Eosinophilic meningitis" - G2 v2 that: so khop chinh xac bao THIEU,
    dich lai voi placeholder -> "Meningitis increases eosinophils")."""
    if _gloss_present(out, vi):
        return True
    if str(dst or "").lower().startswith("vi"):
        # "hệ miễn dịch" ~ "hệ thống miễn dịch": cac am tiet cua thuat ngu xuat hien DUNG THU TU,
        # chen toi da 1 tu (Google viet day du hon, nghia khong doi).
        syl = re.findall(r"[^\W_]+", _gloss_norm(vi))
        toks = re.findall(r"[^\W_]+", _gloss_norm(out))
        if len(syl) < 3:  # 2 am tiet ("suy tim"): phai dung nguyen cum ("suy giảm tim" != "suy tim")
            return False
        for st in range(len(toks)):
            if toks[st] != syl[0]:
                continue
            j, gap, ok = st + 1, 0, True
            for w in syl[1:]:
                while j < len(toks) and toks[j] != w and gap < 1:
                    if toks[j] in _GLOSS_NO_INSERT:  # tu doi nghia (không, giảm, tăng...) -> khong nhan
                        break
                    j += 1
                    gap += 1
                if j < len(toks) and toks[j] == w:
                    j += 1
                else:
                    ok = False
                    break
            if ok:
                return True
        # FIXEYE-5 (nhom 6, G1 v3 that): cum dai >= 4 am tiet, Google DAO TRAT TU dung nghia
        # ("distal limb weakness" -> "yếu chi đối xứng nghiêm trọng ở phần xa" ~ "yếu phần xa các chi"):
        # moi am tiet noi dung co mat trong CUNG 1 cau, cua so <= so am tiet + 6, khong co tu doi nghia.
        core = [w for w in syl if w not in ("các", "những", "của", "cac", "nhung", "cua")]
        if len(core) >= 4:
            for sent in re.split(r"[.;!?\n]+", _gloss_norm(out)):
                st_toks = re.findall(r"[^\W_]+", sent)
                win = len(syl) + 6
                for i in range(len(st_toks)):
                    if st_toks[i] not in core:
                        continue
                    seg = st_toks[i:i + win]
                    if all(w in seg for w in core) and not any(t in _GLOSS_NO_INSERT for t in seg[:max(seg.index(w) for w in core) + 1]):
                        return True
        return False
    if not str(dst or "").lower().startswith("en"):
        return False
    words = [w for w in re.findall(r"[^\W\d_]+", _gloss_norm(vi)) if len(w) >= 3]
    if not words:
        return False
    toks = re.findall(r"[^\W\d_]+", _gloss_norm(out))
    for w in words:
        # bien the hinh thai HEP: eosinophils ~ eosinophilic, atopy ~ atopic; KHONG nhan "Atopium"
        base = re.sub(r"(?:es|s|y)$", "", w) if len(w) > 4 else w
        if not any(t == w or (t.startswith(base) and t[len(base):] in ("", "s", "es", "ic", "ia", "y", "ies", "al"))
                   for t in toks):
            return False
    return True


def _gloss_enforceable(orig, gstrict):
    """FIXEYE-4 (G1 v2 that: 509 placeholder / 40 trong 41 request): CHI thuat ngu sau duoc DICH LAI
    voi placeholder khi ban dich thieu: cum >= 2 tu, hoac tu don trong danh sach CHAT (Google that su
    dich sai: anergy, toxoid, titre...). Tu don thong dung (syndrome, disease, infection, therapy,
    acute...) -> GIU ban dich cua Google: che bang placeholder lam vo trat tu tieng Viet ("IPEX hiem
    gap hoi chung", "Corticosteroid lieu phap") va sai nghia ("xuat vien noi dung")."""
    k = " ".join(str(orig or "").lower().split())
    # FIXEYE-5 (nhom 6): "distal limb weakness" khong con bi gui lai vi _gloss_present_for nhan ra ban
    # dich Google da CO cum (thu tu tieng Viet khac) - quy tac cum >= 2 tu giu nguyen (logistics, y khoa).
    if k in gstrict:
        return True
    return len(re.findall(r"[^\W\d_]+", k)) >= 2


def _gloss_mask(text, hits, slots, slot_open):
    """Thay cac thuat ngu tim duoc bang placeholder MOI (khong trung slot
    bao ve so/lieu). Tra (masked, gslots{key: (vi, orig)})."""
    gslots = {}
    base = len(slots)
    used = set(slots)
    parts = []
    last = 0
    i = 0
    for a, b, orig, vi in hits:
        while True:
            key = f"{slot_open}{base + i}{SLOT_CLOSE}"
            i += 1
            if key not in used:
                break
        used.add(key)
        # Viet hoa giu nhu ban goc CHI khi tu goc viet hoa vi la ten rieng /
        # tieu de ("Journal of Cardiology"), khong phai vi dung dau cau
        # (dau cau -> viet hoa theo vi tri trong BAN DICH, xem _gloss_restore).
        before = text[:a].rstrip()
        sent_start = (not before) or before[-1] in ".!?:\n\u2022"
        gslots[key] = (vi, orig, bool(orig[:1].isupper() and not sent_start))
        parts.append(text[last:a])
        parts.append(key)
        last = b
    parts.append(text[last:])
    return "".join(parts), gslots


def _gloss_restore(raw, gslots):
    """Khoi phuc placeholder thuat ngu (single-pass, khoan dung nhu
    restore_protected_text). Viet hoa chu dau neu placeholder dung dau
    cau; thuat ngu goc VIET HOA TOAN BO (tieu de) -> viet hoa toan bo.
    Placeholder khong phai thuat ngu giu nguyen (de restore_protected_text)."""
    if not gslots or "__" not in (raw or ""):
        return raw

    def _rep(m):
        try:
            key = f"__{m.group(1).upper()}{int(m.group(2))}__"
        except Exception:
            return m.group(0)
        if key not in gslots:
            return m.group(0)
        vi, orig, keep_cap = gslots[key]
        letters = [c for c in orig if c.isalpha()]
        if len(letters) > 1 and all(c.isupper() for c in letters):
            return vi.upper()
        if keep_cap:
            return vi[:1].upper() + vi[1:]
        before = m.string[: m.start()].rstrip()
        if not before or before[-1] in ".!?:\n" or before.endswith("\u2022"):
            return vi[:1].upper() + vi[1:]
        return vi

    return _SLOT_LENIENT_RE.sub(_rep, raw)


def _is_offline_missing(err):
    """FIXB (G3b MINOR-6): loi bo dich offline = thieu goi / thieu thu vien (KHONG
    tinh che do chi-online tat offline, khong tinh cong kiem chat luong)."""
    try:
        from .offline_mt import OfflineDisabledError, OfflineUnavailableError
    except Exception:  # noqa: BLE001
        return False
    return isinstance(err, OfflineUnavailableError) and not isinstance(err, OfflineDisabledError)



_SLOT_RE = re.compile(r"__S[DXYZQWVU]\d+__")


def _nothing_to_translate(text):
    """1.6.8.2 D12 (GIOI_HAN 13): doan sau bao ve KHONG co TU nao de dich -> ban dich = chinh doan goc. Gui Google loai
    doan nay vo ich, va gui lai y het ngay sau do da tung treo 600 s (live A3 2026-12-07 18:37).
    FIXLIVE L2 (UNDERSTAND §17-L2, live D12 2026-12-09: "__SD0__-E", "__SD0__ M5", "__SD0__ (<50%)" van gui): bo
    placeholder; phan con lai KHONG co chuoi CHU CAI lien nhau dai >= 2 (so khong tinh) -> khong co tu -> khong gui.
    1 chu cai co dau / khong phai La-tinh ASCII ("ở", "à", Hy Lap, CJK...) van tinh la TU -> van gui (an toan).
    Do tren moi kho da ghi (1.187 doan): bo them 51 doan, ca 51 Google tra Y NGUYEN ban goc."""
    t = text or ""
    if not t.strip():
        return False
    rest = _SLOT_RE.sub("", t)
    for run in _LETTER_RUN_RE.findall(rest):
        if len(run) >= 2 or not ("a" <= run.lower() <= "z"):
            return False
    return True


_LETTER_RUN_RE = re.compile(r"[^\W\d_]+")

class Translator:
    # FIXM: ``settings`` doc qua property de ``mode3_scope`` (duoi) co the cho LUONG
    # dang xuat lai trang da dich o che do (3) dung ban sao cai dat (3). Ngoai pham vi
    # do = dung cai dat that (gan ``translator.settings = x`` van nhu cu).
    @property
    def settings(self):
        cp = getattr(self.__dict__.get("_mode3_tls"), "cp", None)
        return cp if cp is not None else self.__dict__.get("_settings_real")

    @settings.setter
    def settings(self, value):
        self.__dict__["_settings_real"] = value

    @contextlib.contextmanager
    def mode3_scope(self, on=True):
        """FIXM (user 2026-11-28: khoi da dich offline o (3) GIU NGUYEN sau khi doi che do):
        xuat lai (PDF giu bo cuc / muc luc) trang ma GUI da dich o (3) - co ``offline_only_mode``
        - thi translator cua LUONG nay chay nhu (3): lay ban offline trong TM, khoi tach khac
        -> dich offline, khong goi Google. Chi theo co cua trang (khong so, khong van tay).
        on=False / da trong pham vi -> khong doi gi."""
        tl = self.__dict__.get("_mode3_tls")
        if tl is None:
            tl = self.__dict__.setdefault("_mode3_tls", _threading_mod.local())
        if not on or getattr(tl, "cp", None) is not None:
            yield
            return
        cp = dict(self.__dict__.get("_settings_real") or {})
        cp.update(online_only=False, offline_only=True, translate_mode="offline_only")
        tl.cp = cp
        config.offline_disabled(cp)
        try:
            yield
        finally:
            tl.cp = None
            config.offline_disabled(self.__dict__.get("_settings_real") or {})

    def __init__(self, settings=None, tm=None, cooldown=None, browser_client_factory=None):
        self.settings = settings or config.load_settings()
        self.tm = tm or TranslationMemory()
        # realfix C (D2): Translator tu tao TM thi tu dong no (close_memory);
        # TM truyen vao thi nguoi truyen chiu trach nhiem dong.
        self._owns_tm = tm is None
        # Mac dinh: cooldown chi trong bo nho (khong ghi dia) de test va cac
        # luong tam khong lam nhiem file cooldown dung chung. App that (GUI)
        # phai truyen cooldown=ProviderCooldown() de nho block qua lan chay.
        self.cooldown = cooldown if cooldown is not None else ProviderCooldown(disk=False)
        # fix45 (port VI GoogleTranslator.__init__: "A user-verifiable
        # browser has its own session. The Requests cooldown is neither
        # cleared nor reused for this transport" -> self.block =
        # NetworkBlock()): chan Google cua DUONG TRINH DUYET chi trong bo
        # nho, khong bao gio ghi file cooldown (lan chay sau khong bi chan).
        self.browser_block = ProviderCooldown(disk=False)
        # FIXC5B §20: dem so lan Google THAT tra loi (ban dich khong rong) - GUI dung de biet 1 dot nang cap
        # co thuc su toi duoc Google hay chi bi chan/xac minh/cat ngay (khong tinh la "ket" khi Google khong tra loi).
        self.google_answers = 0
        # 1.6.9.3: nhan Google cham + chia doan loi (core1693).
        from .core1693 import SlowGoogleMonitor as _SlowMon1693
        self._slow_google = _SlowMon1693()
        self.stats1693 = {"slow_rests": 0, "split_retries": 0,
                          "split_saved": 0}
        # FIXC5B §20: dang trong 1 LAN THU NANG CAP (do thu Google / dot nang cap GUI) -> chinh sach offline DA NHO
        # KHONG cat lan cho xac minh (cho user tick cua so Google that), giong _upgrading_offline.
        self._upgrade_attempt = False
        # N3 (user 2026-11-24 22:00): online mat giua chung -> KHONG am tham
        # dich offline; chinh sach ask/wait/offline + nang cap doan offline.
        from .online_policy import OnlinePolicy

        self.online_policy = OnlinePolicy(self)
        self.should_stop = None  # GUI gan: lambda -> True khi user bam Dung
        # 1.6.8.6: nghi nhip cham TRONG 1 file Office dai (GUI bat co nay
        # quanh translate_office; PDF da nghi theo trang o GUI, khong nghi
        # kep). Dem ky tu gui dich, du ~20 trang tuong duong thi nghi.
        self.office_slow_rest = False
        self._office_rest_chars = 0
        self.slow_rest_notify = None
        self._upgrade_thread = None
        self.stats = {"cache_hit": 0, "translated": 0, "fallback": 0, "offline": 0, "offline_engines": {}, "errors": []}
        self.review_count = 0
        self.near_cache_count = 0
        self.review_flags = []
        self.last_provider = None
        self._offline_hint = None
        # FIXC5 §18-L5a: translate_raw vua tra ban dich offline THO
        # (cong chat luong tu choi) -> _qa_raw_pending = danh sach van
        # de, lop tren (_translate_paragraph_core) tieu thu + danh dau
        # vang. None = lan goi vua roi khong phai ban tho.
        # fix45 final S4 (G3 MAJOR-4): ngon ngu goc da nhan dien cua TRANG/tai lieu
        # (pdf_translate dat moi trang khi user chon "Tu dong"). Khoi ngan ("Page 1")
        # langdetect khong doan duoc -> dung goi y nay (cung he chu) thay vi "auto".
        self.src_lang_hint = None
        # Trang thai xac minh Google (Nhom E): user bam "De sau" thi nho
        # de lan dich sau bo qua Google (thu provider khac); user xac
        # minh xong thi mark_google_verified() xoa co + cooldown.
        self.verification_deferred = False
        # 1.6.8.6 B: o xac minh het gio ma chua ai tich (khac chan khoi
        # luong/429 that) - online_policy.classify doc co nay.
        self.verification_timed_out = False
        self.last_verification_url = None
        # Backend trinh duyet Google (R5, v1.6.6): dich QUA phien
        # webview that nen cookie xac minh o lai dung session (het loi
        # E27). browser_client_factory chi dung cho test (inject worker
        # gia); None = dung worker that (spawn python -m app.google_browser).
        self.browser_client_factory = browser_client_factory
        self._browser_worker = None
        self._browser_unavailable = False
        self._last_google_via_browser = False
        # Cua so webview dang doi user xac minh CAPTCHA (worker bao ve
        # qua callback): GUI hien thong bao nhe + nut 'De sau', KHONG
        # mo them trinh duyet he thong. Khac last_verification_url
        # (duong requests + hop mo trinh duyet he thong).
        self.browser_verification_active = False
        self.last_browser_verification_url = None
        # realfix B2: worker dang trong 1 lan cho (de user cat ngang duoc).
        self._browser_wait_worker = None
        self._wait_cancel_reason = None
        self._browser_wait_done = _threading_mod.Event()
        self._browser_wait_done.set()
        self.google_browser_label = ""
        self.google_browser_note = ""
        self.browser_consent_pending = None
        self._google_session_probe_used = False
        self._fresh_probe_pending = False
        # fix45 (port VI translate_many): ban dich Google lay TRUOC theo lo ca
        # trang -> duong tung dong dung lai (khong gui request). Khoa
        # (chunk, src, dst). Batcher song theo Translator (= 1 tai lieu / 1
        # phien), giong VI: 3 lo hong lien tiep -> ngung gop lo.
        self._google_prefetch = {}
        # S2-b/S1-full (1.6.8.5): cua so doan THIEU (miss-window) dung chung
        # xuyen trang/hinh/muc luc. Chi chua doan needed_segments() xac nhan
        # chua co ban dich (cache khong bao gio vao cua so); flush = 1 lan
        # prefetch_google cho ca cua so (lo day), consume = flush + dich tung
        # doan qua translate_paragraph de ban dich vao TM/flag-memo BEN tren o.
        self._miss_window = []  # [(para, src, dst, glossary_key, specialty)]
        self._miss_window_glossaries = {}
        self.miss_window_stats = {"queued": 0, "flushes": 0, "flushed_paras": 0,
                                  "consumed": 0}
        # FIXT addendum B: doan bi KIEM TRA loai (E-NUM-01/E-PLACE-01) trong dot nay ->
        # khong gui lai Google y het (cung ban goc -> cung ket qua, chi them CAPTCHA).
        self._reject_memo = {}
        self._google_batcher = None
        self._last_from_prefetch = False
        # fix45 prov: thong bao ro rang theo provider (vd Google mat ket
        # noi: GIO thu lai). GUI doc provider_notices hoac gan callback
        # on_provider_notice(provider, text) de hien 1 lan.
        self.provider_notices = {}
        self.on_provider_notice = None
        # fix45 (port VI OutageBackoff, app/google_batch.py): Google mat ket
        # noi -> trang thai de GUI hien (chuoi tieng Viet, render vi/en/fr qua
        # warn_i18n); None khi khong co su co. Cung vao provider_notices +
        # on_provider_notice + stats["errors"] (bao cao).
        self.outage_notice = None
        try:
            from .google_batch import GOOGLE_OUTAGE, attach_outage_listener

            # VI: 1 OutageBackoff cho moi GoogleTranslator (= moi tai lieu).
            GOOGLE_OUTAGE.reset()
            attach_outage_listener(self)
        except Exception as _sd_e:  # noqa: BLE001 - trang thai khong bao gio lam hong dich
            _sd_note("translator.__init__", _sd_e)
        # fix45 (user 20:56): nut "Mo cua so Google Dich" mo lai cua so bat
        # cu luc nao (ca khi dang dich). 1 khoa cho viec TAO/BO worker trinh
        # duyet (luong GUI + luong dich khong bao gio tao 2 cua so); 1 luong
        # mo lai tai 1 thoi diem (bam 3 lan -> 1 cua so).
        import threading as _threading

        self._browser_lock = _threading.RLock()
        self._reopen_guard = _threading.Lock()
        self._reopen_thread = None
        self.last_reopen_result = None
        # Sua ban dich trong app: lop sua cua user (user_edits.db) thang
        # TM/gan khop/Google. book_id dat theo file dang dich/xuat;
        # segment context (trang/ma doan) cho sua mot cho (occurrence).
        self._edit_store = None
        self._book_id = None
        self._seg_tls = _threading_mod.local()
        self.last_user_edit = False
        self.last_no_translate = False
        self.user_edit_count = 0
        # 1.6.9.0 Lane A: doan giong het lap lai trong sach dich 1 lan,
        # dung lai moi cho (ke ca ban co co vang - co duoc phat lai y
        # het, khong mat vang, khong gui Google lai cung 1 doan).
        self._dup_memo = {}
        self.dup_saved_calls = 0
        self.dup_saved_chars = 0
        self.last_dup_reuse = False

    # -- lop sua cua nguoi dung -------------------------------------------
    def edit_store(self):
        if self._edit_store is None:
            from .user_edits import EditStore
            self._edit_store = EditStore()
        return self._edit_store

    def set_book_context(self, path_or_id, store=None):
        """Dat cuon dang dich/xuat de tra ban sua dung cuon. Nhan duong dan
        file goc hoac book_id co san (bk...). Tra book_id."""
        if store is not None:
            self._edit_store = store
        if not path_or_id:
            self._book_id = None
            return None
        if str(path_or_id).startswith("bk") and len(str(path_or_id)) == 26 \
                and not os.path.exists(str(path_or_id)):
            self._book_id = str(path_or_id)
        else:
            from .user_edits import book_id_for_file
            self._book_id = book_id_for_file(str(path_or_id))
            try:
                self.edit_store().register_book(self._book_id, str(path_or_id))
            except Exception as _sd_e:
                _sd_note("translator.set_book_context", _sd_e)
        return self._book_id

    @property
    def book_id(self):
        return self._book_id

    @contextlib.contextmanager
    def segment_context(self, page=None, seg_id=None):
        old = (getattr(self._seg_tls, "page", None),
               getattr(self._seg_tls, "seg_id", None))
        if page is not None:
            page = int(page) + int(getattr(self, "_edit_page_offset", 0) or 0)
        self._seg_tls.page, self._seg_tls.seg_id = page, seg_id
        try:
            yield
        finally:
            self._seg_tls.page, self._seg_tls.seg_id = old

    def no_translate_texts(self):
        """[1.6.8.8 lane A -> lane B] Danh sach chu goc user danh dau
        KHONG CAN DICH cua cuon dang mo (ten rieng/cong thuc/ma).
        Pha dich loai cac doan nay khoi danh sach gui Google;
        is_no_translate(para) kiem tung doan (chuan hoa khoang trang/
        dau cau nhu ban sua). Nguon: EditStore.list_no_translate /
        is_no_translate / no_translate_norms trong app/user_edits.py."""
        if not self._book_id:
            return []
        try:
            return self.edit_store().list_no_translate(self._book_id)
        except Exception as _sd_e:
            _sd_note("translator.no_translate_texts", _sd_e)
            return []

    def is_no_translate(self, para):
        """Doan nay co bi danh dau khong can dich khong (moi cho
        giong het toan sach)."""
        if not self._book_id or not str(para or "").strip():
            return False
        try:
            return self.edit_store().is_no_translate(self._book_id, para)
        except Exception as _sd_e:
            _sd_note("translator.is_no_translate", _sd_e)
            return False

    def user_edit_lookup(self, para, dst):
        """Ban sua cua user cho doan nay (dict) hoac None. Khong danh dau
        vang: luu sua = het vang ngay."""
        if not self._book_id or not str(para or "").strip():
            return None
        try:
            page = getattr(self._seg_tls, "page", None)
            hit = self.edit_store().lookup(
                self._book_id, para, dst,
                page=page,
                seg_id=getattr(self._seg_tls, "seg_id", None))
        except Exception as _sd_e:
            _sd_note("translator.user_edit_lookup", _sd_e)
            return None
        if hit is not None and hit.get("containment"):
            # Ban sua ca khoi, pha ghi hoi don vi con (tieu de/than tach
            # rieng): ban sua dat vao don vi chinh dau tien (>=40% khoi)
            # tren trang do, don vi phu de trong de khong lap ban sua.
            # Ghi nho don vi da nhan theo edit_id+trang: xuat lai cung don
            # vi van nhan lai, don vi khac khong nhan trung.
            hit = dict(hit)
            if float(hit.get("containment_fraction") or 0) < 0.4:
                # 1.6.8.7 MAJOR-2 (Roitt p88): khoi danh muc gop nhieu
                # gach dau dong, moi gach la don vi con dai (>=120 ky
                # tu, <40% khoi). De trong don vi con -> pha ghi giu
                # nguyen tieng Anh + vang, mat ban dich tieng Viet da
                # co (thoai lui); dich thuong het thi ban sua bien
                # mat khoi file. Ban sua NGAN vua khung don vi con
                # dau tien thi dat ca ban sua vao do, cac don vi con
                # dai con lai dich thuong tu ban dich da luu. Ban sua
                # DAI (sua ca khoi thanh ban dich day du) khong vua
                # mot khung gach: chia theo ti le do dai tung don vi
                # con, moi khung nhan mot lat lien tuc cua ban sua
                # (do Roitt p80: ban sua ~1.400 ky tu dat vao 1 gach
                # bi giu-goc + vang, ban sua mat). Chi don vi phu
                # NGAN (tieu de/nhan) moi de trong chong lap. Chieu
                # nguoc (don vi gop ca doan sua + phan ke lon) dich
                # thuong, khong nuot phan ke.
                if hit.get("reverse_containment"):
                    return None
                if len(" ".join(str(para).split())) >= 120:
                    para_key = " ".join(str(para).split())
                    edited = str(hit.get("edited_trans") or "")
                    slices = self.__dict__.setdefault(
                        "_edit_containment_slices", {})
                    key = (hit.get("edit_id"), page)
                    state = slices.get(key)
                    if state is None:
                        whole = len(edited) <= 1.6 * len(para_key)
                        state = {"whole": whole, "next": 0, "by_para": {}}
                        slices[key] = state
                    if para_key in state["by_para"]:
                        hit["edited_trans"] = state["by_para"][para_key]
                        return hit
                    if state["whole"]:
                        if state["by_para"]:
                            return None  # dich thuong, khong lap ban sua
                        state["by_para"][para_key] = edited
                        return hit
                    words = edited.split()
                    frac = float(hit.get("containment_fraction") or 0)
                    n = max(1, round(frac * len(words)))
                    start = state["next"]
                    chunk = " ".join(words[start:start + n])
                    state["next"] = start + n
                    state["by_para"][para_key] = chunk
                    hit["edited_trans"] = chunk
                    return hit
                hit["edited_trans"] = ""
                return hit
            claims = self.__dict__.setdefault("_edit_containment_claims", {})
            key = (hit.get("edit_id"), page)
            para_key = " ".join(str(para).split())
            claimed = claims.get(key)
            if claimed is None:
                claims[key] = para_key
            elif claimed != para_key:
                hit["edited_trans"] = ""
            return hit
        return hit

    def _on_google_outage(self, event, info):
        """fix45: su kien tu OutageBackoff: 'wait' / 'exhausted' / 'recovered'."""
        from .google_batch import GOOGLE_OUTAGE
        from .warn_i18n import wmsg

        if event == "wait":
            text = wmsg("google_outage_wait", s=int(round(info.get("delay") or 0)), n=info.get("failures") or 1)
            level = "WARNING"
        elif event == "exhausted":
            text = wmsg(
                "google_outage_fallback",
                s=int(GOOGLE_OUTAGE.PATIENCE),
                p=int(GOOGLE_OUTAGE.LONGEST_PAUSE),
            )
            level = "WARNING"
        elif event == "recovered":
            text = wmsg("google_outage_recovered")
            level = "INFO"
        else:
            return
        if text == self.outage_notice:
            return
        self.outage_notice = None if event == "recovered" else text
        self.provider_notices["google"] = text
        if event != "recovered":
            self._note_error(text)
        log_event(level, "E-NET-02", text, {"provider": "google", "event": event})
        cb = getattr(self, "on_provider_notice", None)
        if cb:
            try:
                cb("google", text)
            except Exception as _sd_e:
                _sd_note("translator._on_google_outage", _sd_e)
    def _notice_real_profile_fallback(self, exc):
        """MINORFIX-C F3-notice: Chrome hang ngay (ho so that) khong ket noi duoc ->
        app tu chuyen sang ho so rieng. Bao user NGAY, 1 LAN / phien (khong lap lai
        moi lan mo Google / moi file): the Dich + log + thanh trang thai qua
        on_provider_notice (GUI dich vi/en/fr qua warn_i18n.render)."""
        if _REAL_PROFILE_NOTICE_SENT:
            return
        _set_real_profile_notice(True)
        try:
            from . import system_browser as _sb

            pending = getattr(_sb, "CONSENT_PENDING_MESSAGE", None)
        except Exception:  # noqa: BLE001
            pending = None
        key = "real_profile_consent_pending" if pending and pending in str(exc) else "real_profile_fallback"
        text = wmsg(key)
        self.provider_notices["google"] = text
        cb = getattr(self, "on_provider_notice", None)
        if cb:
            try:
                cb("google", text)
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("translator._notice_real_profile_fallback", _sd_e)

    def clear_provider_block(self, provider):
        """Xoa cooldown cua 1 provider (dung khi provider da hoi, hoac
        user da xac minh xong). Tra ve True."""
        self.cooldown.clear(provider)
        self.browser_block.clear(provider)
        return True

    def mark_google_verified(self):
        """User da xac minh Google trong trinh duyet: xoa cooldown cua
        Google + xoa co 'de sau' de dich tiep. GUI goi khi user bam
        'Da xac minh, dich tiep'."""
        self.cooldown.clear("google")
        self.browser_block.clear("google")
        self.verification_deferred = False
        self.verification_timed_out = False
        self.last_verification_url = None
        log_event(
            "INFO", "E-VERIFY-02", "Google da duoc xac minh, dich tiep", {"provider": "google"}
        )
        return True

    def google_window_state(self):
        """1.6.8 muc 0: hoi cua so Google DANG MO trang thai trang (chi doc, khong
        tai/khong mo cua so). None = khong biet (chua co cua so, cua so dang dich,
        worker cu). Dung trong vong cho cua online_policy de dich tiep NGAY khi
        user da tich xac minh sau lan het gio 600 s."""
        w = getattr(self, "_browser_worker", None)
        fn = getattr(w, "page_state", None) if w is not None else None
        if fn is None:
            return None
        try:
            return fn()
        except Exception:  # noqa: BLE001
            return None

    def defer_google_verification(self):
        """User bam 'De sau' o hop xac minh Google: nho de lan dich sau
        khong goi Google vo ich (thu provider khac truoc)."""
        self.verification_deferred = True
        log_event(
            "INFO", "E-VERIFY-01", "Người dùng để xác minh Google sau", {"provider": "google"}
        )
        return True

    def clear_verification_defer(self):
        """Xoa rieng co 'de xac minh sau' (KHONG xoa cooldown cua
        Google). GUI goi khi user bam nut Dich lan moi - quyet dinh
        'de sau' chi co tac dung trong dot dich da hoan lai; dot moi
        thi thu lai Google binh thuong (van bi cooldown chan neu chua
        het thoi gian cho)."""
        self.verification_deferred = False
        return True

    # -- backend trinh duyet Google (R5, v1.6.6) -----------------------
    def _use_browser(self):
        """Co nen thu duong browser cho Google khong: chi khi backend
        co san (pywebview cai duoc) va worker chua chung minh la hong
        tren may nay. Factory gia trong test luon duoc thu."""
        if self.browser_client_factory is not None:
            return not self._browser_unavailable
        if self._browser_unavailable or browser_disabled():
            # realfix B (D10/D1): duong trinh duyet tat cho ca tien trinh.
            return False
        # fix44: trinh duyet that cua may (Chrome/Edge/...) la backend
        # CHINH; WebView2 chi la du phong.
        if self._system_browser_possible():
            return True
        if _BROWSER_WORKER_BROKEN:
            return False
        try:
            ok, _reason = is_browser_backend_available()
        except Exception:
            return False
        return bool(ok)

    def _system_browser_possible(self):
        if _SYSTEM_BROWSER_BROKEN or browser_disabled():
            return False
        if (self.settings.get("google_browser") or "default") == "app_window":
            return False
        # Chi exe dong goi (san pham) hoac khi bat ro rang (test/CI) - chay tu
        # source/test khong bao gio tu mo Chrome/Edge that cua may.
        if not (getattr(sys, "frozen", False) or os.environ.get("SACHDICH_SYSTEM_BROWSER") == "1"):
            return False
        try:
            from . import system_browser

            return bool(system_browser.detect_browsers())
        except Exception:
            return False

    def _on_browser_verifying(self, url):
        """Worker bao cua so xac minh da hien (luong doc cua client):
        GUI hien thong bao nhe + nut 'De sau'. Khong dung
        last_verification_url (bien do danh cho duong requests + hop
        mo trinh duyet he thong)."""
        # V168-NEXT-7c (live 06/12 09:26, PC): worker da nhan ra trang xac minh va dua cua
        # so len NGAY, nhung log khong ghi gi toi khi het 600 s -> khong truy vet duoc. Ghi
        # 1 dong ngay luc bat dau cho (moi lan cho 1 dong, khong lap).
        # realfix B2: user da chon "Dịch offline ngay" (hoac dang Tam dung /
        # Dung) -> khong giu doan nay cho xac minh 600 s: huy ngay.
        # FIXC5 §18-L5a: chinh sach offline DA NHO (effective() == "offline")
        # cung cat ngay lan cho xac minh nay (verification_abort_reason):
        # truoc day abort_reason() chi biet lua chon TRONG phien nen dot C5
        # ngoi het 600 s trong 1 lan doc trinh duyet du offline da hieu luc.
        try:
            reason = self.online_policy.verification_abort_reason()
        except Exception:  # noqa: BLE001
            reason = None
        if not getattr(self, "browser_verification_active", False):
            try:
                if reason == "offline" and self.online_policy.abort_reason() is None:
                    # Khong phai user vua bam: chinh sach da nho tu truoc -
                    # log ro app KHONG cho tick (doan dich offline ngay,
                    # Google dich lai sau qua duong nang cap), khong ghi
                    # "cho ban tick" nhu truoc.
                    log_event(
                        "INFO",
                        "E-VERIFY-02",
                        "Google cần xác minh nhưng đã nhớ 'Dịch offline ngay' - dừng chờ xác minh, dịch tiếp offline",
                        {"provider": "google", "policy": "offline",
                         "kind": "captcha" if "sorry" in (url or "") or not url else "page"},
                    )
                else:
                    log_event(
                        "WARNING",
                        "E-VERIFY-02",
                        "Google cần bạn xác minh trong cửa sổ Google Dịch - đã đưa cửa sổ lên, chờ bạn tick",
                        {"provider": "google", "kind": "captcha" if "sorry" in (url or "") or not url else "page"},
                    )
            except Exception:  # noqa: BLE001
                pass
        self.browser_verification_active = True
        self.last_browser_verification_url = url
        if reason:
            # FIXG-P (G3f-M4-D): cat vi che do (3) (khong phai "Dịch offline ngay")
            if reason == "offline" and self.online_policy.offline_mode():
                reason = "mode3"
            self._interrupt_online_waits(reason)

    def _interrupt_online_waits(self, reason):
        """realfix B2 (OnlinePolicy goi khi user chon offline / tam dung /
        dung): huy lan cho cua so Google dang chay. Gui 'cancel' toi worker
        va GUI LAI (toi ~5 s, moi 0.5 s, cho bang Event) cho toi khi lan cho
        tra ve - lenh cancel toi truoc khi worker kip nhan lenh dich (worker
        xoa co cancel cu luc bat dau doan) se khong bi mat."""
        worker = getattr(self, "_browser_wait_worker", None)
        if worker is None:
            return False
        self._wait_cancel_reason = reason
        try:
            worker.cancel()
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator._interrupt_online_waits", _sd_e)
        done = getattr(self, "_browser_wait_done", None) or _threading_mod.Event()

        def _again():
            for _ in range(10):
                if done.wait(0.5):
                    return
                w = getattr(self, "_browser_wait_worker", None)
                if w is None or not self.online_policy.abort_reason():
                    return
                try:
                    w.cancel()
                except Exception as _sd_e:  # noqa: BLE001
                    _sd_note("translator._again", _sd_e)

        _threading_mod.Thread(target=_again, name="sachdich-cancel-wait", daemon=True).start()
        return True

    # realfix B2: API cho GUI (nut Tam dung / Tiep tuc dich / Dung)
    def pause_online_wait(self):
        return self.online_policy.pause()

    def resume_online_wait(self):
        return self.online_policy.resume()

    def stop_online_wait(self):
        return self.online_policy.stop()

    def _worker_lock(self):
        lk = getattr(self, "_browser_lock", None)
        if lk is None:
            import threading as _threading

            lk = self._browser_lock = _threading.RLock()
        return lk

    def _get_browser_worker(self):
        """fix45: tao/lay worker DUOI KHOA (luong GUI bam nut mo lai + luong
        dich cung luc -> van chi 1 cua so)."""
        with self._worker_lock():
            return self._get_browser_worker_unlocked()

    def _note_browser_reopened(self):
        if getattr(self, "_browser_reopen_pending", False):
            # fix45: user da tu dong cua so - lan can Google nay mo
            # lai 1 lan va NOI cho user (1 lan, loi thuong).
            self._browser_reopen_pending = False
            self.browser_reopened_notice = "Đã mở lại cửa sổ Google Dịch để dịch tiếp"
            log_event("INFO", "E-VERIFY-02", self.browser_reopened_notice, {})

    def _get_browser_worker_unlocked(self):
        """Lay worker trinh duyet (spawn 1 lan, giu song cho ca dot
        dich). Raise GoogleBrowserUnavailableError neu worker khong
        chay duoc (thieu WebView2) - caller fallback ve requests."""
        if self._browser_worker is not None:
            return self._browser_worker
        if self.browser_client_factory is not None:
            worker = self.browser_client_factory(on_verification_needed=self._on_browser_verifying)
            try:
                worker.start()
            except GoogleBrowserUnavailableError:
                self._browser_unavailable = True
                raise
            self._browser_worker = worker
            self._note_browser_reopened()
            return worker
        # fix44: thu tu backend: trinh duyet that (theo Cai dat) -> Edge ->
        # cua so WebView2 rieng cua app. Moi lan doi deu ghi log + luu ghi
        # chu de GUI noi cho user vi sao.
        notes = []
        if self._system_browser_possible():
            from . import system_browser

            # fix45 (port VI installed_browser.start_installed_browser): tong
            # ngan sach 30 s cho MOI trinh duyet ung vien (truoc day 25 s /
            # trinh duyet -> toi ~65 s); het ngan sach -> cua so rieng
            # WebView2 (VI: _serve_browser). Khong bao gio doi trinh duyet vi
            # Google tu choi - chi luc khoi dong.
            deadline = time.monotonic() + BROWSER_STARTUP_BUDGET
            for label, make, note in system_browser.build_clients(
                self.settings, on_consent_needed=self._on_browser_consent
            ):
                if note:
                    notes.append(note)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    notes.append(f"{label}: hết {int(BROWSER_STARTUP_BUDGET)} s khởi động")
                    log_event(
                        "WARNING",
                        "E-VERIFY-02",
                        f"Hết {int(BROWSER_STARTUP_BUDGET)} s khởi động trình duyệt - bỏ qua {label}",
                        {},
                    )
                    break
                t_start = time.monotonic()
                human_wait = False
                try:
                    drv = make()
                    human_wait = not _cap_browser_start(drv, remaining)
                    cli = system_browser.SystemBrowserClient(
                        drv, label=label, on_verification_needed=self._on_browser_verifying
                    )
                    cli.start()
                except GoogleBrowserUnavailableError as exc:
                    if human_wait:
                        # Ho so Chrome hang ngay: thoi gian cho user bam "Cho
                        # phep" la buoc cua NGUOI, khong tinh vao ngan sach.
                        deadline += time.monotonic() - t_start
                    notes.append(f"{label}: {exc}")
                    log_event(
                        "WARNING", "E-VERIFY-02", f"Không mở được Google trong {label}: {exc}", {}
                    )
                    if human_wait:
                        self._notice_real_profile_fallback(exc)
                    continue
                if human_wait:
                    _set_real_profile_notice(False)
                self.google_browser_label = label
                self.google_browser_note = " | ".join(notes)
                self._browser_worker = cli
                self._sys_browser_fail = 0
                self._note_browser_reopened()
                return cli
            if not notes:
                notes.append("không tìm thấy trình duyệt Chromium")
            _mark_system_browser_broken()
        if not _BROWSER_WORKER_BROKEN:
            worker = GoogleBrowserWorker(on_verification_needed=self._on_browser_verifying)
            try:
                worker.start()
            except GoogleBrowserUnavailableError as exc:
                notes.append(f"cửa sổ riêng của app (WebView2): {exc}")
                # GWIN P6: dang bi 1 cua so Sach Dich Pro KHAC dung (2 app cung
                # mo) -> tam thoi, lan sau thu lai; KHONG danh dau hong vinh vien.
                if "khác dùng" not in str(exc):
                    _mark_browser_worker_broken()
            else:
                self.google_browser_label = "cửa sổ riêng của app (WebView2)"
                self.google_browser_note = " | ".join(notes)
                self._browser_worker = worker
                # GWIN P6: user da tu dong cua so (trong phien nay -> co
                # _browser_reopen_pending; hoac luc app tat -> worker moi bao
                # reopened_after_user_close) -> bao 1 lan "Da mo lai...".
                # Gan lai cua so dang mo (worker.attached) thi KHONG bao.
                if getattr(worker, "reopened_after_user_close", False):
                    self._browser_reopen_pending = True
                if getattr(worker, "attached", False):
                    self._browser_reopen_pending = False
                self._note_browser_reopened()
                return worker
        self._browser_unavailable = True
        self.google_browser_label = ""
        self.google_browser_note = " | ".join(notes)
        log_event(
            "WARNING",
            "E-VERIFY-02",
            "Không mở được Google trong trình duyệt nào - dùng đường trực tiếp + hộp xác minh",
            {},
        )
        raise GoogleBrowserUnavailableError(self.google_browser_note or "không có trình duyệt")

    def _on_browser_consent(self, key):
        """Che do ho so hang ngay: Chrome sap hien hop 'Cho phep' - GUI
        thong bao user bam Cho phep."""
        self.browser_consent_pending = key
        return True

    def take_browser_worker(self):
        """fix45: chuyen worker Google sang Translator moi (luu Cai dat) -
        KHONG dong cua so. Tra worker (hoac None)."""
        w, self._browser_worker = self._browser_worker, None
        return w

    def adopt_browser_worker(self, worker):
        if worker is not None and self._browser_worker is None:
            self._browser_worker = worker
        return True

    def close_memory(self, force=False):
        """realfix C (D2): dong file bo nho dich SQLite (nha khoa Windows).
        Chi dong TM do Translator nay tu tao, tru khi force=True. An toan goi
        nhieu lan; Translator van dung tiep duoc (TM tu mo lai khi can)."""
        tm = getattr(self, "tm", None)
        if tm is None or not (force or getattr(self, "_owns_tm", False)):
            return False
        close = getattr(tm, "close", None)
        if close is None:
            return False
        try:
            close()
        except Exception:
            return False
        return True

    def close_browser_worker(self, only=None):
        """Dong worker trinh duyet (cuoi dot dich / thoat app / tao moi
        Translator). Best-effort, khong bao gio raise. Goi lai duoc
        nhieu lan. ``only``: chi bo DUNG worker nay (neu nut "Mo cua so
        Google Dich" da thay worker moi thi khong dong nham cai moi)."""
        with self._worker_lock():
            worker = self._browser_worker
            if only is not None and worker is not only:
                worker = only
            else:
                self._browser_worker = None
                self.browser_verification_active = False
                self.last_browser_verification_url = None
        if worker is not None:
            try:
                worker.close()
            except Exception as _sd_e:
                _sd_note("translator.close_browser_worker", _sd_e)
        return True

    def cancel_browser_verification(self):
        """User bam 'De sau' o thong bao cho xac minh (duong browser):
        gui cancel toi worker -> translate dang cho se tra 'deferred'
        de dich tiep bang provider khac. Dong thoi danh dau de sau nhu
        hop xac minh cu."""
        worker = self._browser_worker
        if worker is not None:
            try:
                worker.cancel()
            except Exception as _sd_e:
                _sd_note("translator.cancel_browser_verification", _sd_e)
        self.defer_google_verification()
        return True

    def _google_translate_via_browser(self, text, src, dst):
        """fix45 (user 20:56): user lo tay dong cua so Google giua luc dich ->
        mo lai NGAY cung ho so (hoac dung cua so ma nut "Mo cua so Google
        Dich" vua mo) va gui lai DUNG doan nay - khong roi xuong duong
        requests (IP user bi 429 -> Google bi khoa 600 s ca job), khong mat
        doan. Chi thu mo lai 1 lan/doan; mo khong duoc -> nhu cu."""
        from .online_policy import OnlineWaitInterrupted

        pol = self.online_policy
        while True:
            # realfix B2: "Tạm dừng" truoc/giua luc cho -> giu tai cho (0
            # request), "Tiếp tục dịch" -> gui lai DUNG doan nay; "Dừng" ->
            # OnlineWaitStopped. Khong doan nao bi ha cap / bo qua.
            pol.hold_while_paused()
            # FIXF-P (G3e-M4): user doi sang (3) "Chỉ dịch offline" TRONG luc tam
            # dung (lan cho CAPTCHA bi huy vi tam dung) -> Tiep tuc KHONG duoc gui
            # lai doan nay toi Google; doan dich offline (nhu "Dịch offline ngay").
            if pol.offline_mode() or config.translate_mode_of(self.settings) == "unknown":
                raise pol.interrupted("offline")
            try:
                try:
                    return self._google_translate_via_browser_once(text, src, dst)
                except GoogleBrowserUnavailableError as exc:
                    if not _window_closed_error(exc) or getattr(self, "_browser_unavailable", False):
                        raise
                    log_event("INFO", "E-VERIFY-02", "Cửa sổ Google Dịch bị đóng giữa lúc dịch - mở lại và dịch tiếp đúng đoạn này", {})
                    return self._google_translate_via_browser_once(text, src, dst)
            except OnlineWaitInterrupted as exc:
                if exc.reason == "mode":
                    # FIXG-P (G3f-M4-D): lan cho CAPTCHA bi huy vi user doi sang (3)
                    # roi doi LAI (1)/(2) ngay -> KHONG phai Google chan: mo lai
                    # xac minh NGAY cho DUNG doan nay (vong lap kiem lai che do).
                    log_event("INFO", "E-VERIFY-02", "Đổi chế độ trong lúc chờ xác minh - mở lại xác minh Google ngay", {})
                    continue
                if exc.reason != "pause":
                    raise
                log_event("INFO", "E-NET-03", "Tạm dừng trong lúc chờ Google - giữ nguyên, dịch tiếp đúng đoạn này khi bấm Tiếp tục", {})
                continue

    def _google_translate_via_browser_once(self, text, src, dst):
        """Dich 1 chunk Google QUA worker trinh duyet. Loi duoc phan
        loai de translate_raw xu ly dung:
        - timeout 600s (user khong xac minh) -> RateLimitedError
          (coi Google bi chan 600s nhu 429, KHONG mo trinh duyet he
          thong - cua so webview da hien roi).
        - user bam 'De sau' -> VerificationDeferredError (defer nhu cu).
        - worker hong/chet -> GoogleBrowserUnavailableError (caller
          fallback ve duong requests)."""
        worker = self._get_browser_worker()
        self._last_google_via_browser = True
        try:
            # fix45 (port VI OutageBackoff): mat mang trong cua so Google
            # (GoogleNetworkError) -> cho chung theo lich roi gui lai CUNG
            # doan; cua so KHONG bi dong/danh dau hong vi mat mang.
            from .google_batch import call_through_outage

            def _ask():
                if self.browser_client_factory is None:
                    _record_google_volume(text)  # chi luot goi that, khong ghi bo gia test
                self._browser_wait_worker = worker
                self._wait_cancel_reason = None
                self._browser_wait_done.clear()
                try:
                    out = worker.translate(text, src, dst, timeout=HUMAN_VERIFICATION_TIMEOUT)
                finally:
                    self._browser_wait_worker = None
                    self._browser_wait_done.set()
                # FIXT-5 (real PC 2026-11-30 11:14): mot request truoc het gio cho
                # xac minh 600 s (-> browser_block 600 s) nhung request ke tiep CUNG
                # cua so tra loi ngay sau khi user tich -> Google DA dung duoc; chan
                # trong bo nho cu van giu -> trang dung cho them ~10 phut. Tra loi
                # that, khong rong = phien da xac minh -> bo chan bo nho.
                if out and str(out).strip():
                    self.verification_timed_out = False
                if out and str(out).strip() and self.browser_block.is_blocked("google"):
                    self.browser_block.clear("google")
                    log_event("INFO", "E-VERIFY-02", "Google trả lời lại trong cửa sổ - bỏ chặn chờ xác minh, dịch tiếp ngay", {})
                return out

            if self.browser_client_factory is None:
                # fix45 (port VI RequestPace): phien trinh duyet that cung
                # 1 request / lan, cach >= 5 s (VI boc session.get cua
                # BrowserSession trong pace.turn()). Factory gia (chi test)
                # khong gui request that nen khong gian cach.
                return call_through_outage(lambda: _paced(_ask))
            return call_through_outage(_ask)
        except GoogleBrowserTimeoutError:
            # fix45 (port VI: BrowserSession dung NetworkBlock() RIENG trong
            # bo nho): loi nay danh dau duong trinh duyet -> translate_raw
            # chan Google trong bo nho (browser_block), KHONG ghi file
            # cooldown dung chung cua duong requests.
            # realfix B (realpc D1 "13 KB cho >20 phut"): danh dau NGAY TAI
            # NGUON (khong doi translate_raw) -> MOI duong goi (translate_raw,
            # lo ca trang, goi _call_provider truc tiep, chunk sau, doan sau)
            # deu thay Google dang chan -> chi 1 lan cho xac minh 600 s moi
            # dot mat Google, roi N3 quyet dinh (khong bao gio N x 600 s).
            try:
                self.browser_block.mark_blocked("google", retry_after=_google_block_seconds(None))
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("translator._ask", _sd_e)
            self.verification_timed_out = True  # 1.6.8.6 B: chua ai tich
            err = RateLimitedError("Google hết thời gian chờ xác minh (600s)")
            err.browser_path = True
            err.verification_timeout = True
            raise err
        except VerificationDeferredError:
            # Chi la lenh cua USER khi CHINH app gui cancel vi ly do do (khong
            # nham voi 'De sau' that su cua thong bao xac minh).
            _creason = getattr(self, "_wait_cancel_reason", None)
            if _creason == "mode3":
                # FIXG-P (G3f-M4-D): huy vi user DOI SANG (3) - KHONG phai Google
                # chan, KHONG phai 'De sau': khong danh dau chan / de sau. Van o
                # (3) -> doan nay dich offline; da doi lai (1)/(2) -> vong lap
                # _google_translate_via_browser mo lai xac minh ngay.
                from .online_policy import OnlineWaitInterrupted

                _r = self.online_policy.abort_reason()
                log_event("INFO", "E-NET-03", "Đổi chế độ dịch - dừng chờ xác minh Google ngay", {"reason": _r or "mode"})
                if _r in ("stop", "pause", "offline"):
                    raise self.online_policy.interrupted(_r) from None
                if config.translate_mode_of(self.settings) in ("offline_only", "unknown"):
                    raise self.online_policy.interrupted("offline") from None
                raise OnlineWaitInterrupted("mode") from None
            # FIXC5 §18-L5a: ly do CAT NGANG lan cho nay co the den tu chinh
            # sach offline DA NHO (verification_abort_reason), khong chi lua
            # chon trong phien: abort_reason() cu tra None -> roi vao duong
            # hoan xac minh va doan that bai thay vi dich offline.
            reason = _creason and self.online_policy.verification_abort_reason()
            if reason:
                # realfix B2 (N3): lenh huy do USER chon (offline ngay / tam
                # dung / dung), KHONG phai 'De sau' -> khong danh dau de sau
                # (Google van duoc thu lai / nang cap sau).
                if reason == "offline" and self.browser_verification_active:
                    # 1 lan cho moi dot mat Google (nhu het gio 600 s): cac
                    # doan sau khong mo lai cho xac minh, dich offline ngay.
                    try:
                        self.browser_block.mark_blocked("google", retry_after=_google_block_seconds(None))
                    except Exception as _sd_e:  # noqa: BLE001
                        _sd_note("translator._ask", _sd_e)
                if reason == "offline" and self.online_policy.abort_reason() is None:
                    # FIXC5: cat vi chinh sach DA NHO, khong phai user vua bam.
                    log_event("INFO", "E-NET-03", "Đã nhớ 'Dịch offline ngay' - dừng chờ xác minh Google, dịch tiếp offline", {"reason": reason})
                elif getattr(self, "browser_verification_active", False):
                    log_event("INFO", "E-NET-03", "Người dùng đã chọn - dừng chờ xác minh Google ngay", {"reason": reason})
                else:
                    # FIX-GREAL (G-REAL 12/12 loi nho): khong co xac minh nao dang cho -> khong ghi 'cho xac minh'
                    log_event("INFO", "E-NET-03", "Người dùng đã chọn - huỷ yêu cầu Google đang chờ", {"reason": reason})
                raise self.online_policy.interrupted(reason) from None
            self.defer_google_verification()
            raise
        except GoogleBrowserUnavailableError as _exc:
            was_system = worker.__class__.__name__ == "SystemBrowserClient"
            self.close_browser_worker(only=worker)
            if self.browser_client_factory is None:
                if not was_system:
                    # fix45: cua so rieng cua app bi user dong -> mo lai lan
                    # can sau (bao user), chi bo han sau 3 lan hong lien tiep.
                    self._browser_reopen_pending = True
                    self._wv_fail = getattr(self, "_wv_fail", 0) + 1
                    if self._wv_fail >= 3:
                        _mark_browser_worker_broken()
                        self._browser_unavailable = True
                elif was_system:
                    # fix45 (user 07:22): user tu dong cua so / mat ket noi
                    # -> KHONG chuyen trinh duyet khac (VI: "never switch
                    # browsers"); lan can Google sau mo lai dung trinh duyet
                    # do + bao user. Chi bo trinh duyet that khi KHOI DONG
                    # that bai 3 lan lien tiep.
                    self._browser_reopen_pending = True
                    self._sys_browser_fail = getattr(self, "_sys_browser_fail", 0) + 1
                    if self._sys_browser_fail >= 3:
                        _mark_system_browser_broken()
            elif _window_closed_error(_exc):
                self._browser_reopen_pending = True
            else:
                self._browser_unavailable = True
            raise
        finally:
            self.browser_verification_active = False

    # -- fix45: cua so Google Dich (nut tren cua so chinh) ----------------
    def google_window_status(self):
        """'verify' (dang cho xac minh) | 'open' | 'closed'."""
        if self.browser_verification_active:
            return "verify"
        w = self._browser_worker
        try:
            if w is not None and (not hasattr(w, "is_open") or w.is_open()):
                return "open"
        except Exception as _sd_e:
            _sd_note("translator.google_window_status", _sd_e)
        return "closed"

    def set_google_window_mode(self, choice):
        """fix45: doi noi mo cua so Google ('default' | 'app_window' |
        'real_profile') - CO HIEU LUC NGAY: ngat phien cu (KHONG dong cua so
        trinh duyet cu - user tu dong), mo phien moi o noi moi."""
        if choice not in ("default", "app_window", "real_profile"):
            choice = "default"
        if (self.settings.get("google_browser") or "default") == choice and self._browser_worker is not None:
            return self.open_google_window()
        self.settings["google_browser"] = choice
        self.close_browser_worker()
        return self.open_google_window()

    def open_google_window(self):
        """Nut "Mo cua so Google Dich": dang mo -> dua len truoc; chua mo ->
        mo (CUNG phien ma Translator dung, khong bao gio mo cai thu 2).
        Tra (True, nhan_trinh_duyet) hoac (False, ly_do_de_hieu). Khong raise."""
        last = ""
        for _attempt in range(2):
            w = None
            try:
                with self._worker_lock():
                    if self.browser_client_factory is None and self._browser_worker is None:
                        reset_browser_backends()
                        self._browser_unavailable = False
                    elif self.browser_client_factory is not None:
                        self._browser_unavailable = False
                    w = self._get_browser_worker()
                if hasattr(w, "show"):
                    w.show()
                self._browser_reopen_pending = False
                return True, getattr(self, "google_browser_label", "") or ""
            except GoogleBrowserUnavailableError as exc:
                # cua so cu da bi dong -> bo DUNG phien cu do, mo lai 1 lan
                self.close_browser_worker(only=w)
                last = str(exc)
            except Exception as exc:  # noqa: BLE001
                self.close_browser_worker(only=w)
                last = f"{type(exc).__name__}: {exc}"
        note = getattr(self, "google_browser_note", "") or last
        return False, note

    def reopen_google_window(self, on_done=None):
        """fix45 (user 20:56) - DIEM VAO DUY NHAT cho nut "Mo cua so Google
        Dich" tren cua so chinh. Goi tu luong GUI: KHONG chan (mo trinh
        duyet chay o luong nen), idempotent (dang mo lai thi bam them chi
        tra "in_progress" - bam 3 lan -> 1 cua so; da mo thi dua len truoc).
        Dung khi dang dich: cung ho so rieng (ProfileLock), job dang cho se
        dung cua so moi va dich tiep dung doan dang do.

        Tra ngay: "started" | "in_progress". Ket qua cuoi:
        ``on_done(ok: bool, info: str)`` goi TU LUONG NEN (GUI tu chuyen ve
        luong Tk bang ``after``); cung luu o ``self.last_reopen_result``
        = (ok, info). ``info`` = ten trinh duyet khi ok, ly do de hieu khi
        khong."""
        import threading as _threading

        guard = getattr(self, "_reopen_guard", None)
        if guard is None:
            guard = self._reopen_guard = _threading.Lock()
        with guard:
            t = getattr(self, "_reopen_thread", None)
            if t is not None and t.is_alive():
                return "in_progress"

            def _run():
                try:
                    res = self.open_google_window()
                except Exception as exc:  # noqa: BLE001 - khong bao gio lam sap GUI
                    res = (False, f"{type(exc).__name__}: {exc}")
                self.last_reopen_result = res
                if on_done is not None:
                    try:
                        on_done(*res)
                    except Exception as _sd_e:  # noqa: BLE001
                        _sd_note("translator._run", _sd_e)

            t = _threading.Thread(target=_run, name="google-window-reopen", daemon=True)
            self._reopen_thread = t
            t.start()
        return "started"

    # -- chon provider -------------------------------------------------
    @staticmethod
    def _argos_available():
        """Dich offline dung duoc: co thu vien ctranslate2 + sentencepiece
        (exe luon co; chay tu source thi can pip install)."""
        from . import offline_mt

        return offline_mt.libraries_available()

    def _mark_offline(self):
        """Doan vua tra ve la ban dich OFFLINE. offline_count tang dan: lop
        tren (PDF/Office/GUI) so truoc-sau 1 lan goi de biet doan/khoi do co
        doan offline khong (translate_text gom nhieu doan)."""
        self.last_was_offline = True
        self.offline_count = getattr(self, "offline_count", 0) + 1

    def _online_possible(self):
        """Con it nhat 1 dich vu ONLINE trong chuoi chua bi chan (cooldown).
        False khi bat "chỉ dịch offline" hoac moi dich vu online deu dang
        nghi (429 / CAPTCHA / het quota)."""
        chain = [p for p in self._provider_chain() if p != "argos"]
        cd = getattr(self, "cooldown", None)
        for p in chain:
            try:
                if cd is None or not cd.is_blocked(p):
                    return True
            except Exception:
                return True
        return False

    def _primary_provider(self):
        """Provider chinh hop le (KEYLESS-ONLY): ten ngoai danh sach mien phi
        khong-key (vd "deepl"/"microsoft" tu settings cu) -> "google"."""
        p = str(self.settings.get("translate_provider") or "google").strip().lower()
        if p == "argos" and offline_disabled(self.settings):
            return "google"  # G3a "Chỉ dịch online"
        return p if p in config.KEYLESS_PROVIDERS else "google"

    def _called_providers(self, providers):
        """1.6.8.4 A1: ten dich vu THAT SU da goi de ghi log. Khi offline
        tat, "argos" chi la moc cuoi chuoi cho cong cho Google - khong bao
        gio duoc goi, nen khong duoc xuat hien trong log (loi 13/12:
        'providers=google,argos' lam tuong offline da chay)."""
        out = list(providers or ())
        if offline_disabled(self.settings):
            out = [p for p in out if p != "argos"]
        return out

    def _provider_chain(self):
        s = self.settings
        # FIXC (G3c NEW-MAJOR-4): chua doc duoc lua chon cua user (settings.json
        # dang bi khoa) -> KHONG goi bat ky provider nao (ke ca Google): chuoi
        # rong -> translate_raw nem AllProvidersBlocked, doan giu goc + tinh
        # chua dich. Mac dinh trong dict KHONG phai lua chon cua user.
        if config.translate_mode_of(s) == "unknown":
            return []
        # G3a "Chỉ dịch online": "argos" chi con la MOC cuoi chuoi de cong N3
        # (CHO Google) chay - _call_provider khong bao gio goi bo dich offline.
        _no_off = offline_disabled(s)
        if _no_off:
            return self._provider_chain_online() + ["argos"]
        # "Chi dung dich offline" (Cai dat): khong goi mang, khong gioi han.
        # FIXB (G3b MINOR-6, quyet dinh coordinator): che do (3) = KHONG MANG,
        # ke ca khi thieu thu vien/goi dich offline (truoc day thieu thu vien thi
        # roi xuong chuoi online -> gui Google trong che do "Chỉ dịch offline").
        # Thieu goi -> loi ro rang "offline_pack_missing" (xem translate_raw).
        if s.get("offline_only"):
            return ["argos"]
        return self._provider_chain_online(with_offline=True)

    def _provider_chain_online(self, with_offline=False):
        s = self.settings
        # KEYLESS-ONLY: provider chinh khong nam trong danh sach mien phi
        # khong-key (vd settings cu "deepl"/"microsoft") -> dung "google".
        primary = str(s.get("translate_provider") or "google").strip().lower()
        if primary not in config.KEYLESS_PROVIDERS:
            primary = "google"
        chain = [primary]
        for p in ("google", "argos"):  # UIC: LibreTranslate da an hoan toan
            if p not in chain:
                chain.append(p)
        if not with_offline or offline_disabled(s):
            chain = [p for p in chain if p != "argos"]
        # Bo provider chua cai dat khoi chuoi du phong - tranh loi cuoi
        # hien thi sai nguyen nhan that (vd: "No module named argostranslate"
        # trong khi Google moi la thu loi 429).
        if "argos" in chain and (
            not self._argos_available() or getattr(self, "_skip_argos", False)
        ):
            chain.remove("argos")
        # v1.6.6 (Buoc 2): LibreTranslate chi co trong chuoi khi user da
        # nhap URL may chu rieng - cac public instance chet han nen
        # khong con URL mac dinh; de trong chuoi ma khong co URL thi mat
        # luot thu vo ich + hien loi sai nguyen nhan. Ngoai le: user chon
        # LibreTranslate lam dich vu CHINH thi giu lai de loi 'chua co
        # URL' hien ro thay vi am tham doi sang provider khac.
        # UIC: LibreTranslate KHONG BAO GIO trong chuoi (ke ca khi settings cu
        # con URL / chon no lam dich vu chinh) - KEYLESS_PROVIDERS khong con no.
        return [p for p in chain if p in config.KEYLESS_PROVIDERS]

    def _call_provider(self, provider, text, src, dst):
        """Goi 1 provider, tu cat nho neu text vuot gioi han cua no.

        Google: <= 5000 byte sau percent-encode (VI BATCH_QUERY_BYTES), cat tai
        ranh gioi cau/tu. LibreTranslate: 4500 ky tu.
        """
        s = self.settings
        if provider == "google" and config.translate_mode_of(s) in ("offline_only", "unknown"):
            # FIXF-P (G3e-B1/M4) chot chan CUOI: che do (3) / chua biet che do ->
            # KHONG BAO GIO goi Google (moi duong: tung doan, lo, cho xac minh,
            # tam dung roi doi che do...). Doan nay chuyen sang bo dich offline.
            from .online_policy import OnlineWaitInterrupted

            raise OnlineWaitInterrupted("offline")
        if provider == "argos" and offline_disabled(s):
            # G3a "Chỉ dịch online": khong bao gio goi bo dich offline.
            from .offline_mt import OfflineDisabledError

            raise OfflineDisabledError("Chế độ chỉ dịch online: không dịch offline")
        if provider == "argos":
            # Engine offline tu tach cau + giu xuong dong: gui NGUYEN doan
            # (khong cat 4500) de dung duoc goi y tu dien cua doan nay.
            hint = getattr(self, "_offline_hint", None)
            from . import offline_mt as _om

            _om.reset_last_engine()
            self.last_offline_engine = None
            self.last_offline_tried = []
            try:
                if hint and hint[0] == text:
                    off_in = _offline_unmask_ranges(hint[1], hint[3] if len(hint) > 3 else None)
                    out = _argos_translate(off_in, src, dst, terms=hint[2])
                else:
                    out = _argos_translate(text, src, dst)
            finally:
                # Engine THAT (vinai / m2m100 / opus-argos); None = khong qua mo
                # hinh (ten rieng / dong nha xuat ban / tu dien) -> "none".
                self.last_offline_engine = _om.last_engine() or "none"
                self.last_offline_tried = _om.tried_engines()
            if not out or not out.strip():
                raise RuntimeError("argos trả về rỗng")
            return out
        if provider == "google":
            # fix45 (port VI BATCH_QUERY_BYTES): Google do theo 5000 BYTE sau
            # percent-encode (khong phai 4500 ky tu), cat tai ranh gioi cau/tu.
            chunks = _split_google_chunks(text)
        else:
            chunks = _split_chunks(text, 4500)
        info = config.LANGS.get(dst, {})
        sep = "" if info.get("script") == "cjk" else " "
        outs = []
        for chunk in chunks:
            if provider == "google" and (chunk, src, dst) in self._google_prefetch:
                # fix45: da co ban dich tu lo ca trang (prefetch_google) ->
                # KHONG gui request; moi buoc kiem tra phia sau van chay.
                # FIXT addendum B: GIU lai (khong pop) - doan khac cung chu sau bao ve
                # (vd "__SD1__ (__SD0__)" cua nhieu o bang) dung lai, khong gui lai.
                outs.append(self._google_prefetch[(chunk, src, dst)])
                self._last_from_prefetch = True
                continue
            if provider == "google" and getattr(self, "_split_budget", None) is not None:
                # FIXT addendum A: dang chia nho doan bi loai -> moi request Google
                # le tru vao tran (<= SPLIT_EXTRA_REQUESTS / trang); het tran ->
                # cau nay giu goc + to vang, KHONG gui them.
                if self._split_budget[0] <= 0:
                    raise SplitBudgetExhausted("hết lượt gửi thêm cho câu bị loại")
                self._split_budget[0] -= 1
            if provider == "google":
                # Dat lai co truoc moi lan thu Google: translate_raw
                # dung co nay de biet lan 429 vua roi la duong browser
                # (khong mo trinh duyet he thong) hay duong requests
                # (co the can mo hop xac minh). Co cu tu chunk truoc
                # khong duoc roi sang chunk nay.
                self._last_google_via_browser = False
                # R5 (v1.6.6): uu tien dich QUA phien trinh duyet that
                # (cookie xac minh o lai dung session - het loi E27).
                # Worker hong/thieu WebView2 -> fallback duong requests
                # cu (van co hop xac minh he thong o translate_raw).
                # Timeout/deferred truyen thang len translate_raw de
                # xu ly nhu 429 / de sau (khong fallback requests vi
                # requests cung se bi chan y nhu vay).
                if self._use_browser():
                    try:
                        outs.append(self._google_chunk(self._google_translate_via_browser, chunk, src, dst))
                    except GoogleBrowserUnavailableError:
                        log_event(
                            "WARNING",
                            "E-VERIFY-02",
                            "Backend trình duyệt không dùng được, dùng đường requests",
                            {"provider": "google"},
                        )
                        # Lan thu nay thuc chat la duong requests (worker
                        # chet truoc khi dich): dat lai co de translate_raw
                        # xu ly 429 sau do dung duong requests (co dat
                        # URL xac minh he thong, message 'IP bi chan').
                        self._last_google_via_browser = False
                        outs.append(self._google_chunk(_google_translate, chunk, src, dst))
                else:
                    outs.append(self._google_chunk(_google_translate, chunk, src, dst))
            else:  # UIC: "libretranslate" (da an) cung roi vao day - khong goi mang
                raise ValueError(f"Nhà cung cấp không biết: {provider}")
        # Chunk nao tra ve rong la LOI cua provider do (phai chuyen
        # fallback), KHONG duoc nuot im - nuot se lam ca doan sach
        # bien mat khoi ban dich ma khong bao loi gi.
        empties = [i + 1 for i, o in enumerate(outs) if not o or not o.strip()]
        if empties:
            raise RuntimeError(f"{provider} trả về rỗng ở chunk {empties} / {len(chunks)}")
        return sep.join(outs)

    def _glitch_sleep(self, secs):
        """VI GoogleTranslator.sleep: cho giua cac lan thu lai GLITCH_ATTEMPTS
        (test thay bang ham gia)."""
        time.sleep(secs)

    def _inter_request_delay(self, provider):
        """fix45 (port VI: Google khong co translate_delay - RequestPace 5 s
        tinh tu luc nhan tra loi da gian cach MOI request Google, ca duong
        tung dong lan duong trinh duyet). Dich vu khac giu translate_delay."""
        if provider == "google":
            return 0.0
        try:
            return max(0.0, float(self.settings.get("translate_delay", 0.4)))
        except (TypeError, ValueError):
            return 0.4

    def _google_chunk(self, call, chunk, src, dst, _split_depth=0):
        """fix45 (port VI GoogleTranslator._retrying, GLITCH_ATTEMPTS=3): tra
        loi rong / khong doc duoc (InvalidResponseError) hoac truc trac la ->
        gui lai cung doan toi 3 lan (cho 1 s, 2 s); het -> loi
        ServiceUnavailableError -> provider ke tiep (khong bo doan nao).
        Chan / xac minh / mat mang / doan bi tu choi KHONG lap lai o day.
        1.6.9.3: het lan thu ma van tra loi hong/rong va doan dai chia
        duoc theo cau -> chia RIENG doan nay gui tung nua mot lan (khong
        gui lai ca trang); chan/CAPTCHA/mat mang khong chia. Thoi gian
        dap moi luot vao SlowGoogleMonitor: cham bat thuong 3 luot lien
        tiep -> nghi ngan 90 s roi tu tiep (nhip gui khong doi)."""

        def _once():
            _t0 = time.monotonic()
            out = call(chunk, src, dst)
            # Chi nghi khi Google TRA LOI thanh cong ma cham; loi chan/
            # CAPTCHA phai bao ngay, khong cho 90 giay.
            if True:
                try:
                    _rest = self._slow_google.record(time.monotonic() - _t0)
                except Exception:  # noqa: BLE001
                    _rest = 0.0
                if _rest:
                    self.stats1693["slow_rests"] += 1
                    self._note_error(self._slow_google.last_rest_line)
                    log_event("INFO", "E-NET-01",
                              self._slow_google.last_rest_line)
                    # Nghi ngan TRUOC luot ke tiep: cho o day (user cat
                    # ngang duoc qua online_policy nhu cac lan cho khac).
                    try:
                        self.online_policy.wait_change(_rest)
                    except Exception:  # noqa: BLE001
                        self._glitch_sleep(_rest)
            if not out or not str(out).strip():
                raise InvalidResponseError("Google trả về rỗng")
            self.google_answers = int(getattr(self, "google_answers", 0) or 0) + 1  # FIXC5B §20
            return out

        from .google_batch import abortable_waits

        # realfix B2: moi lan cho trong doan nay (mat mang) user cat ngang duoc.
        with abortable_waits(self.online_policy):
            try:
                return google_retrying(_once, sleep=self._glitch_sleep)
            except Exception as _err:
                # Chi chia khi Google TRA LOI hong/rong (khong phai chan/
                # CAPTCHA/mat mang/het quota) va chi chia mot tang.
                if _split_depth or type(_err).__name__ not in (
                        "InvalidResponseError", "ServiceUnavailableError"):
                    raise
                from .core1693 import split_failed_segment

                _halves = split_failed_segment(chunk)
                if not _halves:
                    raise
                self.stats1693["split_retries"] += 1
                log_event("INFO", "E-TR-01",
                          "Đoạn Google trả lời hỏng: chia riêng đoạn theo "
                          "câu gửi lại từng nửa, không gửi lại cả trang",
                          {"chars": len(chunk)})
                _outs = [self._google_chunk(call, _h, src, dst,
                                            _split_depth=1)
                         for _h in _halves]
                self.stats1693["split_saved"] += 1
                return " ".join(o.strip() for o in _outs if o and o.strip())

    @staticmethod
    def _is_rate_limited(err):
        """Nhan dien loi 429 (bi gioi han toc do) de thu lai thay vi bo qua."""
        if isinstance(err, RateLimitedError):
            return True
        name = type(err).__name__.lower()
        msg = str(err).lower()
        return "toomanyrequests" in name or "429" in msg or "too many requests" in msg

    # ------------------------------------------------------------ N3 online policy
    def _online_decision(self, chain, text, src, dst, errors):
        """N3: sap dung dich offline vi moi dich vu online khong dung duoc.
        Tra ve ban dich online (da cho va Google dung lai) hoac None (duoc
        phep dich offline). "Chỉ dịch offline" / offline la dich vu chinh:
        user da tu chon -> khong hoi."""
        if not offline_disabled(self.settings) and (
            self.settings.get("offline_only") or self._primary_provider() == "argos"
        ):
            return None
        if not any(p != "argos" for p in chain):
            return None
        verdict, out = self.online_policy.gate(
            text, src, dst, errors, lambda: self._online_only_raw(text, src, dst)
        )
        if verdict == "online":
            self._offline_announced = False
            return out
        if verdict == "backup":
            self._backup_now = True  # 1.6.8.3: mat mang that >= NO_NET_FALLBACK_AFTER_S + user bat du phong
        return None

    def _backup_translate(self, text, src, dst):
        """1.6.8.3 du phong mat mang (user 11:20/11:21): 1 LUOT dich offline don gian (khong thu lai vi chat luong, khong
        dich nguoc, khong cuu tung cau). Ban dich danh dau offline (lop tren TO VANG + Can soat + ghi cho Google dich
        lai). Bo dich offline chi duoc NAP o day - lan dau that su mat mang du lau."""
        hint = getattr(self, "_offline_hint", None) or (None, None, None, None)
        terms = hint[2] if len(hint) > 2 else None
        try:
            from . import offline_mt

            out = offline_mt.translate(text, src, dst, terms=terms, allow_download=False, single_pass=True,
                                       backup=True)
        except Exception as e:  # noqa: BLE001
            log_event("WARNING", "E-NET-03", f"Du phong offline khong dich duoc doan: {type(e).__name__}: {e}"[:300], {})
            raise AllProvidersBlocked(
                "Mất mạng - bản dịch offline dự phòng không dùng được cho đoạn này: giữ nguyên bản gốc (tô vàng)",
                blocked=["google"],
            ) from e
        if not out or not str(out).strip():
            raise AllProvidersBlocked("Mất mạng - bản dịch offline dự phòng trống: giữ nguyên bản gốc", blocked=["google"])
        self.last_provider = "argos"
        self.stats["backup_offline"] = self.stats.get("backup_offline", 0) + 1
        self._mark_offline()
        return out

    def _online_only_raw(self, text, src, dst):
        """1 lan thu CHI dich vu online (bo offline), thu that ca dich vu dang
        cooldown (1 lan) - dung cho lich tu thu lai khi dang cho Google."""
        prev_excl = getattr(self, "_exclude_providers", None)
        self._exclude_providers = set(prev_excl or ()) | {"argos"}
        self._fresh_probe_pending = True
        try:
            return self.translate_raw(text, src, dst)
        finally:
            self._exclude_providers = prev_excl

    def probe_online(self, text="The heart pumps blood through the body.", src="en", dst="vi"):
        """Thu 1 request online that (bo offline). True = Google (hoac Libre
        URL rieng) dich duoc -> co the nang cap doan offline."""
        # FIXC5B §20 (c5g 16:45:27): lan thu nay la buoc dau cua NANG CAP -> Google hien CAPTCHA that thi CHO user
        # tick (khong cat ngay vi chinh sach offline da nho - truoc day cat 6,7 s, user tick khong ai nhan).
        _saved = getattr(self, "_upgrade_attempt", False)
        self._upgrade_attempt = True
        try:
            out = self._online_only_raw(text, src, dst)
        except Exception:
            return False
        finally:
            self._upgrade_attempt = _saved
        return bool(out and out.strip()) and getattr(self, "last_provider", None) != "argos"

    def notify_mode_changed(self):
        """FIXE: GUI vua doi che do dich -> lan cho Google dang do doc lai che do ngay."""
        pol = getattr(self, "online_policy", None)
        if pol is not None and hasattr(pol, "mode_changed"):
            pol.mode_changed()

    def choose_offline_now(self, remember=False):
        """GUI nut "Dịch offline ngay" (remember = o "Nhớ lựa chọn này")."""
        return self.online_policy.choose_offline_now(remember)

    def choose_wait_online(self, remember=False):
        """GUI nut "Chờ Google (chất lượng tốt nhất)"."""
        return self.online_policy.choose_wait_online(remember)

    def pending_offline_upgrades(self):
        """Cac file da xuat con doan dich offline (ghi dia, song qua lan mo app)."""
        from .online_policy import PendingUpgrades

        return PendingUpgrades().list()

    def upgrade_offline_blocks(self, on_done=None, tesseract_cmd=None):
        """Nang cap moi doan offline len ban online o LUONG NEN: thu 1 request
        online truoc; dung duoc thi dich lai tung file vao file tam va thay
        nguyen tu. Tra ve "started" | "in_progress" | "nothing".
        on_done(n) duoc goi o luong nen (n = so doan da nang cap)."""
        import threading as _th

        from .online_policy import upgrade_all

        th = self._upgrade_thread
        if th is not None and th.is_alive():
            return "in_progress"
        if not self.pending_offline_upgrades():
            return "nothing"

        def _run():
            n = 0
            try:
                n = upgrade_all(self, tesseract_cmd=tesseract_cmd)
            except Exception as e:  # noqa
                log_event("WARNING", "E-NET-03", f"Nâng cấp bản offline lỗi: {e}", {})
            if on_done:
                try:
                    on_done(n)
                except Exception as _sd_e:
                    _sd_note("translator._run", _sd_e)

        self._upgrade_thread = _th.Thread(target=_run, name="sachdich-offline-upgrade", daemon=True)
        self._upgrade_thread.start()
        return "started"

    def translate_raw(self, text, src, dst):
        """Dich 1 khoi text tho, tu thu cac provider mien phi theo thu tu.

        Chong chan theo tung provider (A-14): provider nao tra 429 thi
        chi chan RIENG provider do 10 phut (cooldown ghi dia, ton trong
        Retry-After) roi chuyen NGAY sang provider tiep theo - khong
        cho 3s/8s thu lai nhu truoc, khong dung ca batch vi 1 provider
        loi. Tat ca provider deu loi (bat ke ly do: 429, het quota,
        mat mang) -> raise AllProvidersBlocked (E-NET-03) de GUI tam
        dung batch + hien nut "Tiep tuc dich" - khong de batch chay
        vo ich qua tung block roi moi bao loi o cuoi. Google tra
        CAPTCHA -> raise GoogleVerificationNeeded de GUI mo trinh
        duyet cho user xac minh. Loi cuoi gop du loi cua MOI provider
        kem ma loi.
        """
        if not text.strip():
            return text
        from .online_policy import OnlineWaitStopped as _OnlineWaitStopped

        # Neu chua biet ngon ngu goc, doan truoc 1 lan tai day (duong
        # dich PDF goi thang translate_paragraph, khong qua
        # translate_text nen phai doan o day moi bao phu het). Doan duoc
        # thi dung ma do cho ca chuoi provider; khong doan duoc moi giu
        # 'auto' (Google/LibreTranslate tu xu ly duoc).
        if src == "auto":
            # fix45 final S4 (do that S2b real_book.json: footer "Page 1" ->
            # offline raise "cần biết ngôn ngữ gốc" [E-UNK-99], footer con
            # tieng Anh). Khoi qua ngan de doan -> ngon ngu cua trang.
            # FIXT-4: DUNG 1 ham voi prefetch_google (_resolve_src) - truoc day lo
            # lay truoc dung "auto" cho khoi ngan con day dung goi y trang -> khoa
            # khong khop -> moi o bang/nhan hinh ngan gui RIENG 1 request (that:
            # 20/32 request xuat file tren 5 trang Roitt).
            _det = detect_language(text)
            src = self._resolve_src(text, src, dst)
            if src != "auto" and src != _det:
                log_event("INFO", "E-TR-LANG", "Khối ngắn dùng ngôn ngữ đã nhận diện của trang",
                          {"lang": src, "chars": len(text)})
        errors = []
        rate_limited = []
        verification_exc = None
        self.last_verification_url = None
        self.last_provider = None
        # FIXC5 §18-L5a: ban dich offline THO tot nhat khi cong kiem tra
        # chat luong tu choi (OfflineQualityError mang .output). Chi dat khi
        # provider argos loi kieu nay; xoa moi lan goi (xem ben duoi).
        self._qa_raw_pending = None
        qa_raw = None
        chain = self._provider_chain()
        # Bo provider dang bi chan (cooldown ghi dia) khoi chuoi truoc
        # khi thu - khoi mat luot goi vo ich vao provider dang bi chan.
        # Google da duoc user de xac minh sau thi cung bo qua (thu
        # provider khac truoc, khong goi Google vo ich).
        active = []
        google_cooldown_skipped = False
        for provider in chain:
            if provider in (getattr(self, "_exclude_providers", None) or ()):
                continue
            if provider == "google" and self.verification_deferred:
                errors.append("google: đã để xác minh sau")
                self._note_error("google: đã để xác minh sau")
                continue
            if (
                provider == "google"
                and self.browser_block.is_blocked("google")
                and self._use_browser()
            ):
                # fix45 (port VI NetworkBlock() rieng cho phien trinh duyet):
                # cua so Google vua doi xac minh het 600 s -> phien nay khong
                # goi Google qua trinh duyet nua cho toi khi het (chi trong bo
                # nho - lan chay / dot dich moi thu lai binh thuong).
                rem = int(self.browser_block.remaining("google"))
                msg = f"google: cửa sổ Google chờ xác minh đã hết giờ — tự thử lại lúc {_clock_in(rem)}"
                errors.append(msg)
                self._note_error(msg)
                continue
            if (
                provider == "google"
                and self.cooldown.is_blocked(provider)
                and not getattr(self, "_google_session_probe_used", False)
                and self._use_browser()
            ):
                # fix44 (loi that tren may user): Google con trong cooldown
                # tu lan chay truoc -> truoc day KHONG BAO GIO goi Google ->
                # khong co cua so Google nao hien, user khong biet can xac
                # minh. Co backend trinh duyet that (WebView2) thi thu Google
                # QUA phien trinh duyet 1 lan moi dot: neu Google doi CAPTCHA
                # cua so tu hien cho user tich (roi tu dich tiep); het cho
                # 600s thi cooldown lai nhu cu (khong lap vo han).
                self._google_session_probe_used = True
                log_event(
                    "INFO",
                    "E-VERIFY-02",
                    "Google đang trong thời gian chờ - thử 1 lần qua phiên trình duyệt để xác minh",
                    {"provider": "google"},
                )
                active.append(provider)
                continue
            if (
                provider != "argos"
                and self.cooldown.is_blocked(provider)
                and getattr(self, "_fresh_probe_pending", False)
            ):
                # fix44: dot dich MOI (user vua bam Dich) khong duoc bi
                # cooldown cu (tu lan chay truoc, ghi dia) chan IM LANG:
                # thu that moi dich vu online 1 lan; loi lai thi cooldown
                # lai nhu thuong. Chi 1 lan moi dot - khong goi vo ich.
                log_event(
                    "INFO",
                    "E-NET-01",
                    f"{provider} còn thời gian chờ từ lần trước - đợt mới thử thật 1 lần",
                    {"provider": provider},
                )
                active.append(provider)
                continue
            if self.cooldown.is_blocked(provider):
                if provider == "google":
                    google_cooldown_skipped = True
                rem = int(self.cooldown.remaining(provider))
                _m = wmsg(
                    "prov_still_blocked",
                    p=provider,
                    n=_PROVIDER_LABEL.get(provider, provider),
                    t=_clock_in(rem),
                )
                errors.append(_m)
                self._note_error(_m)
                continue
            active.append(provider)
        self._fresh_probe_pending = False
        offline_hint = (
            " | Lưu ý: không có dịch offline (thiếu thư viện dịch offline ctranslate2/sentencepiece)"
            if "argos" not in chain
            else ""
        )
        if not active:
            # m-9: tat ca deu bi chan truoc khi thu - ghi log (truoc
            # day raise ma khong co dong log nao, kho doan sau nay).
            # Chi ghi ten provider + so loi, khong ghi noi dung loi
            # (co the chua URL query cua chunk dich - xem C-1).
            log_event(
                "ERROR",
                "E-NET-03",
                "Tat ca nha cung cap deu dang bi chan",
                {"providers": ",".join(self._called_providers(chain))},
            )
            _vurl = self._verification_url_for_blocked(
                text, src, dst, google_cooldown_skipped, rate_limited_google=False
            )
            raise AllProvidersBlocked(
                "Tất cả nhà cung cấp đều đang bị chặn: " + " | ".join(self._user_errors(errors)) + offline_hint,
                blocked=list(chain),
                verification_url=_vurl,
            )
        identical_fallback = None
        offline_missing = False  # FIXB MINOR-6
        # N3: dich vu online co TRA LOI (du y nguyen / tu choi rieng doan nay)
        # thi online VAN dung duoc - khong hoi/cho; chi khi moi dich vu online
        # khong dung duoc moi can quyet dinh truoc khi dich offline.
        online_reachable = any(
            p != "argos" for p in (getattr(self, "_exclude_providers", None) or ())
        )
        google_rejected = False  # FIXT-5: Google TRA LOI nhung ban dich bi kiem tra loai
        for provider in active:
            if provider == "argos" and not online_reachable and identical_fallback is None:
                decided = self._online_decision(chain, text, src, dst, errors)
                if decided is not None:
                    return decided
            if provider == "argos" and offline_disabled(self.settings):
                # 1.6.8.3 R6 (user 2026-12-11 10:08 "chỉ google dịch là mỗi google dịch thôi", 10:12 "đừng có gọi thử"):
                # "argos" o cuoi chuoi Chi online CHI la moc cho cong cho Google (N3) o tren - KHONG BAO GIO goi bo dich
                # offline (truoc day: goi -> raise "Chế độ chỉ dịch online" + log WARNING + nghi 0,5 s moi doan).
                if getattr(self, "_backup_now", False):
                    self._backup_now = False
                    return self._backup_translate(text, src, dst)
                break
            if provider == "google":
                # Google da duoc goi that trong dot nay -> cooldown sau do la
                # MOI (khong phai tu lan chay truoc): khong thu lai qua phien
                # trinh duyet nua (tranh goi lap khi dang bi chan).
                self._google_session_probe_used = True
            try:
                out = self._call_provider(provider, text, src, dst)
                if provider != "argos":
                    self._net_fail_exc = False
                    try:
                        from . import engine_plan as _ep

                        _ep.NET.ok()  # 1.6.8.3: Google tra loi -> co mang (dang cho / du phong -> "network_back")
                    except Exception:  # noqa: BLE001
                        pass
                # Loai ky tu dieu khien khoi ban dich truoc khi ghi
                # (A-18): ky tu dieu khien lam hong file EPUB/PDF.
                out = strip_control_chars(out)
                if out and out.strip():
                    # M-2: provider tra ve y nguyen text goc (chua dich)
                    # khong phai ban dich - coi la loi, thu provider
                    # tiep theo, khong tra/cache verbatim. Mien khi
                    # src==dst (tra ve y nguyen la dung) hoac text
                    # khong co chu can dich (chi so/ma/thuoc da bao ve).
                    if (
                        src != dst
                        and out.strip() == text.strip()
                        and _has_translatable_text(text)
                        and provider != "argos"
                        and not _looks_like_names(text)
                    ):
                        # fix44: cau thuong (co tu chuc nang "and/of/the"...)
                        # ma online tra y nguyen -> thu provider sau truoc;
                        # khong ai dich duoc thi DUNG ban y nguyen nay (sau
                        # vong lap) - khong bao gio de ca doan that bai.
                        if identical_fallback is None:
                            identical_fallback = (provider, out)
                        errors.append(f"{provider} [E-TR-01]: trả về y nguyên bản gốc")
                        continue
                    if (
                        src != dst
                        and out.strip() == text.strip()
                        and _has_translatable_text(text)
                        and provider == "argos"
                        and not _looks_like_names(text)
                    ):
                        # fix44: doan chi gom ten/ma ("ELSEVIER Saunders") offline
                        # giu nguyen la hop le (van danh dau offline -> tu
                        # dich lai online sau). Chi coi "y nguyen ban goc" la loi voi dich
                        # OFFLINE. Dich vu online (Google/Libre) tra
                        # y nguyen = ten rieng / tieu de / thuong hieu ("ELSEVIER
                        # Saunders", ten tac gia) -> GIU NHU VAY, tinh la da
                        # dich (do that tren may user: luat cu bien bia sach
                        # thanh E-NET-03 0%). Trang chan/CAPTCHA/429 KHONG
                        # bao gio toi day: _google_translate va worker trinh
                        # duyet phan loai truoc (RateLimited/Verification).
                        errors.append(f"{provider} [E-TR-01]: trả về y nguyên bản gốc (chưa dịch)")
                        self._note_error(f"{provider}: trả về y nguyên bản gốc")
                        log_event(
                            "WARNING",
                            "E-TR-01",
                            f"{provider} tra ve y nguyen ban goc",
                            {"provider": provider},
                        )
                        continue  # thu provider tiep theo
                    if src != dst and out.strip() == text.strip():
                        log_event(
                            "INFO",
                            "E-TR-01",
                            f"{provider} giữ nguyên đoạn (tên riêng/tiêu đề) - chấp nhận",
                            {"provider": provider, "chars": len(text)},
                        )
                    if provider != self._primary_provider():
                        self.stats["fallback"] += 1
                    if provider != "argos" and self.cooldown.is_blocked(provider):
                        # fix44: lan thu that (phien trinh duyet Google / lan
                        # thu dau dot moi) da thanh cong -> mo lai dich vu cho
                        # cac doan sau, khong cho het cooldown cu (do that
                        # e2e: dich vu thu duoc 1 doan roi bi bo qua ca trang).
                        self.cooldown.clear(provider)
                    self.last_provider = provider
                    if provider == "argos":
                        self.stats["offline"] = self.stats.get("offline", 0) + 1
                        # fix45 final S1: dem theo ENGINE THAT tung khoi (bang
                        # chung may that dung VinAI, khong phai nhan "argos").
                        _eng = getattr(self, "last_offline_engine", None) or "none"
                        _oe = self.stats.setdefault("offline_engines", {})
                        _oe[_eng] = _oe.get(_eng, 0) + 1
                        # Bao GUI 1 lan moi khi chuyen sang offline (va lai
                        # bao neu online da tro lai roi lai sap).
                        if not getattr(self, "_offline_announced", False):
                            self._offline_announced = True
                            cb = getattr(self, "on_offline", None)
                            if cb:
                                try:
                                    cb()
                                except Exception as _sd_e:
                                    _sd_note("translator.translate_raw", _sd_e)
                    else:
                        self._offline_announced = False
                        if self.online_policy.prompted:
                            self.online_policy.reset_outage()
                    return out
                errors.append(f"{provider} [E-NET-04]: trả về rỗng")
                self._note_error(f"{provider}: trả về rỗng")
                log_event("WARNING", "E-NET-04", f"{provider} trả về rỗng", {"provider": provider})
                continue  # thu provider tiep theo (khong dung ca chuoi)
            except _OnlineWaitStopped:
                # realfix B2: user bam Dung trong luc cho Google -> dung o ranh
                # gioi doan (KHONG dich offline doan nay).
                raise
            except GoogleVerificationNeeded as e:
                # Google tra CAPTCHA: chan rieng Google 10 phut (nhu 429)
                # roi thu provider tiep theo; neu tat ca deu loi thi
                # raise e nay o cuoi de GUI mo trinh duyet cho user xac minh.
                self.cooldown.mark_blocked(provider)
                verification_exc = e
                self.last_verification_url = e.verification_url
                errors.append(f"{provider} [E-VERIFY-02]: can xac minh trong trinh duyet")
                self._note_error(f"{provider}: can xac minh (CAPTCHA)")
                log_event(
                    "WARNING",
                    "E-VERIFY-02",
                    f"{provider} yeu cau xac minh (CAPTCHA)",
                    {"provider": provider},
                )
                continue
            except SplitBudgetExhausted:
                raise  # FIXT: het tran request them - khong phai loi dich vu
            except Exception as e:  # noqa
                code, _reason = classify_exception(e)
                if provider != "argos":
                    try:
                        from . import engine_plan as _ep

                        self._net_fail_exc = _ep.is_no_network(e)  # 1.6.8.3: chi loi KHONG CO MANG that
                    except Exception:  # noqa: BLE001
                        self._net_fail_exc = False
                if provider != "argos" and (
                    isinstance(e, SegmentRejectedError) or str(code).startswith(("E-TR", "E-NUM", "E-PLACE"))
                ):
                    online_reachable = True  # N3: online tra loi, chi tu choi doan nay
                    google_rejected = True
                if self._is_rate_limited(e):
                    retry_after = _parse_retry_after(e)
                    via_browser = provider == "google" and (
                        getattr(e, "browser_path", False)
                        or getattr(self, "_last_google_via_browser", False)
                    )
                    if provider == "google":
                        # VI NetworkBlock: Google cooldown >= 600 s, ton trong
                        # Retry-After dai hon (so giay hoac ngay HTTP).
                        retry_after = _google_block_seconds(retry_after)
                    if via_browser:
                        # fix45 (port VI): duong trinh duyet co phien rieng -
                        # chan trong bo nho, KHONG ghi file cooldown dung chung.
                        self.browser_block.mark_blocked(provider, retry_after=retry_after)
                    else:
                        self.cooldown.mark_blocked(provider, retry_after=retry_after)
                    rate_limited.append(provider)
                    wait = retry_after or COOLDOWN_SECONDS
                    # R4: user can biet chinh xac "IP dang bi chan, thu
                    # lai luc may" thay vi chi 'chan 600s' - tinh gio
                    # mo chan (gio dia phuong) + canh bao bam som se bi
                    # chan tiep (moi lan thu khi chua het chan deu kich
                    # hoat lai co che gioi han cua Google).
                    until = _clock_in(wait)  # gio DIA PHUONG
                    # R5: timeout o duong browser KHONG phai "IP bi
                    # chan" - user da thay cua so webview mo 600s ma
                    # khong xac minh; message phai noi dung nguyen
                    # nhan do, va KHONG dat last_verification_url (mo
                    # them trinh duyet he thong = 2 trinh duyet cung luc).
                    # Thong bao user: khong ma HTTP, gio dia phuong; ma 429 +
                    # so giay chi ghi log (log_event ben duoi).
                    if via_browser:
                        msg = wmsg("verify_timeout_until", p=provider, t=until)
                    else:
                        msg = wmsg(
                            "prov_blocked_until",
                            p=provider,
                            n=_PROVIDER_LABEL.get(provider, provider),
                            t=until,
                        )
                    errors.append(msg)
                    self._note_error(msg)
                    log_event(
                        "ERROR",
                        "E-NET-01",
                        f"{provider} bị giới hạn tốc độ (429), chặn {wait}s (mở lại khoảng {until})",
                        {"provider": provider},
                    )
                    # 429 tu Google: vua la rate-limit (giu nguyen
                    # E-NET-01 + cooldown) vua la tin hieu "co the can
                    # xac minh" - dat URL de GUI mo trinh duyet cho
                    # user xac minh, nhu khi gap trang CAPTCHA. Chi dat
                    # tin hieu, khong doi duong chay: provider khac van
                    # duoc thu truoc; batch chi dung khi tat ca deu loi.
                    # Duong browser khong dat tin hieu nay (cua so
                    # webview da hien roi).
                    if provider == "google" and not via_browser:
                        self.last_verification_url = build_google_verification_url(text, src, dst)
                        log_event(
                            "INFO",
                            "E-VERIFY-02",
                            "Google 429 - có thể cần xác minh trong trình duyệt",
                            {"provider": provider},
                        )
                    continue
                if provider == "argos" and _is_offline_missing(e):
                    offline_missing = True  # FIXB MINOR-6: thieu goi/thu vien offline
                # FIXC5 §18-L5a: cong kiem tra offline tu choi NHUNG van co
                # ban dich tho tot nhat trong .output (offline_mt giu lai):
                # ghi nho de cuoi ham co the tra ban tho thay vi bao doan
                # loi (chi khi chinh sach offline dang hieu luc - xem
                # ben duoi). Loi that su (thieu goi, loi cung, khong co
                # .output) khong vao day -> doan van loi nhu cu.
                if provider == "argos" and type(e).__name__ == "OfflineQualityError":
                    _raw = getattr(e, "output", None)
                    if isinstance(_raw, str) and _raw.strip() and _raw.strip() != text.strip():
                        qa_raw = (_raw, list(getattr(e, "problems", None) or []))
                errors.append(_user_msg(f"{provider} [{code}]: {e}"))
                self._note_error(f"{provider}: {e}")
                log_event("WARNING", code, f"{provider} loi: {e}", {"provider": provider})
                time.sleep(0.5)
                continue  # thu provider tiep theo (khong dung ca chuoi)
        # Google tra CAPTCHA va tat ca provider khac deu loi: dua luong
        # xac minh cho user (GUI mo trinh duyet + cho xac nhan).
        if verification_exc is not None:
            # m-4: giu CAPTCHA lam loi chinh (GUI mo trinh duyet theo
            # verification_url) nhung kem ca loi cua provider khac -
            # truoc day chi co CAPTCHA, mat het dau vet Libre/offline.
            others = [e for e in errors if "E-VERIFY-02" not in e]
            if others:
                raise GoogleVerificationNeeded(
                    str(verification_exc)
                    + " | Các nhà cung cấp khác cũng lỗi: "
                    + " | ".join(others),
                    verification_url=verification_exc.verification_url,
                )
            raise verification_exc
        # User da de xac minh Google sau, provider khac cung loi het:
        # bao ro viec dang doi la xac minh, khong phai loi chung.
        if self.verification_deferred and "google" in chain:
            raise VerificationDeferredError(
                "Đã để xác minh Google sau - bấm Tiếp tục dịch khi sẵn sàng: " + " | ".join(self._user_errors(errors))
            )
        # FIXC5 §18-L5a (dot C5: 59 E-OFFLINE-QA + 16 E-TR-04 -> 15 doan loi):
        # cong kiem tra offline tu choi ban dich NHUNG ban tho van la ban
        # dich tot nhat hien co - tra no thay vi bao doan loi. Doan duoc
        # tinh la da dich-tam (offline + to vang "Cần soát" o lop tren),
        # Google dich lai sau qua duong nang cap. Chi khi: chinh sach
        # offline dang hieu luc (nho "Dịch offline ngay" / chi offline);
        # KHONG phai luc Google da tra loi nhung bi kiem tra loai (E-TR-05
        # giu nguyen); KHONG phai trong dot nang cap offline (luc do
        # phai doi Google that). Loi that su (thieu goi, loi cung, khong
        # co ban tho) thi qa_raw la None -> doan van loi nhu cu.
        # Dat SAU 2 lan raise xac minh o tren: Google can CAPTCHA thi
        # van mo trinh duyet cho user tick nhu cu, khong bi ban tho che.
        if qa_raw is not None and not google_rejected and not getattr(self, "_upgrading_offline", False):
            try:
                _offline_ok = self.online_policy.effective() == "offline"
            except Exception:  # noqa: BLE001
                _offline_ok = False
            if _offline_ok:
                _raw, _problems = qa_raw
                log_event(
                    "WARNING",
                    "E-TR-04",
                    "Bản dịch offline chưa đạt kiểm tra chất lượng - giữ bản thô để dịch tiếp, tô vàng 'Cần soát', Google dịch lại sau",
                    {"provider": "argos"},
                )
                self.last_provider = "argos"
                self._qa_raw_pending = list(_problems) or ["chưa đạt kiểm tra chất lượng"]
                if self._primary_provider() != "argos":
                    self.stats["fallback"] = self.stats.get("fallback", 0) + 1
                self.stats["offline"] = self.stats.get("offline", 0) + 1
                # fix45 final S1: dem theo ENGINE THAT (nhu duong thanh cong).
                _eng = getattr(self, "last_offline_engine", None) or "none"
                _oe = self.stats.setdefault("offline_engines", {})
                _oe[_eng] = _oe.get(_eng, 0) + 1
                # Bao GUI 1 lan moi khi chuyen sang offline (nhu duong thanh cong).
                if not getattr(self, "_offline_announced", False):
                    self._offline_announced = True
                    cb = getattr(self, "on_offline", None)
                    if cb:
                        try:
                            cb()
                        except Exception as _sd_e:  # noqa: BLE001
                            _sd_note("translator.translate_raw", _sd_e)
                return _raw
        if identical_fallback is not None:
            # fix44: dich vu online da tra loi (y nguyen) - nhan ket qua do
            # thay vi bao ca doan loi (giong cach VI-Translate nhan ket qua).
            prov, out = identical_fallback
            log_event(
                "INFO",
                "E-TR-01",
                f"{prov} giữ nguyên đoạn, không nhà cung cấp nào dịch khác - chấp nhận",
                {"provider": prov, "chars": len(text)},
            )
            self.last_provider = prov
            self._offline_announced = False
            return out
        # Tat ca provider vua thu deu 429 -> tam dung ca batch.
        if rate_limited and len(rate_limited) >= len(active):
            # m-9: ghi log truoc khi raise (nhu tren).
            log_event(
                "ERROR",
                "E-NET-03",
                "Tất cả nhà cung cấp đều bị giới hạn tốc độ",
                {"providers": ",".join(self._called_providers(active))},
            )
            _vurl = self._verification_url_for_blocked(
                text,
                src,
                dst,
                google_cooldown_skipped,
                rate_limited_google="google" in active,
            )
            raise AllProvidersBlocked(
                "Tất cả nhà cung cấp đều bị giới hạn tốc độ: " + " | ".join(self._user_errors(errors)) + offline_hint,
                blocked=list(active),
                verification_url=_vurl,
            )
        # V-02: KHONG nhung URL xac minh (chua q=<doan sach>) vao message
        # - message hien trong hop loi / bao cao, lo noi dung sach ra
        # ngoai. URL chi nam trong thuoc tinh verification_url (GUI mo
        # trinh duyet tu do qua hop xac minh); message chi huong dan chung.
        # Duong browser khong can hint nay (cua so webview da hien roi).
        _vurl = self._verification_url_for_blocked(
            text,
            src,
            dst,
            google_cooldown_skipped,
            rate_limited_google="google" in rate_limited,
        )
        verify_hint = ""
        if _vurl:
            verify_hint = (
                " | Google có thể cần xác minh: mở hộp xác minh Google "
                "để mở trình duyệt rồi dịch tiếp"
            )
        # Tat ca provider vua thu deu loi (du ly do gi): tam dung ca
        # batch thay vi chay vo ich qua tung block. GUI bat
        # AllProvidersBlocked de hien nut "Tiep tuc dich".
        # m-9: ghi log truoc khi raise (nhu tren).
        # fix45 p3 (do that h6h9 E): moi loi deu la cong kiem offline tu
        # choi (E-TR-04), khong co loi mang -> KHONG ghi ma mang E-NET-03.
        if offline_missing and self.settings.get("offline_only") and list(active) == ["argos"]:
            # FIXB (G3b MINOR-6): che do (3) "Chỉ dịch offline" + may chua co goi dich
            # offline cho cap nay. KHONG dung mang (dung tinh than che do 3). Cau ro
            # bang tieng nguoi (vi/en/fr qua warn_i18n), khong ma ky thuat E-UNK-99,
            # noi cach khac phuc. Viec tam dung + tu thu lai (AllProvidersBlocked):
            # user tai goi xong thi lan thu sau dich duoc.
            log_event("ERROR", "E-OFF-01", "Chế độ chỉ offline: chưa có gói dịch offline cho cặp ngôn ngữ",
                      {"pair": f"{src}->{dst}"})
            _exc = AllProvidersBlocked(wmsg("offline_pack_missing", pair=f"{src}→{dst}"), blocked=["argos"])
            _exc.offline_missing = True
            _exc.code = "E-OFF-01"
            raise _exc
        _qa_only = bool(errors) and not rate_limited and all("[E-TR-04]" in e for e in errors)
        if google_rejected and not rate_limited:
            # FIXEYE-5 (FIXEYE4 §5, G5 log 18:41): Google DA tra loi, ban dich bi kiem tra (so/gia tri bao
            # ve) loai; offline tat (chi online) -> KHONG phai "Tất cả nhà cung cấp miễn phí đều lỗi" (cau
            # do lam nguoi dung tuong mat mang / Google hong). Bao DUNG: doan giu goc + to vang, ly do kiem tra.
            log_event("WARNING", "E-TR-05", "Google đã trả lời nhưng bản dịch không qua kiểm tra (số / thuật ngữ) "
                      "- giữ nguyên bản gốc đoạn này và tô vàng",
                      {"providers": ",".join(self._called_providers(active))})
            _exc = AllProvidersBlocked(
                "Google đã trả lời nhưng bản dịch không qua kiểm tra (số / thuật ngữ): "
                + " | ".join(self._user_errors(errors)),
                blocked=list(active),
            )
            _exc.code = "E-TR-05"
            _exc.online_rejected = True
            raise _exc
        log_event(
            "ERROR",
            "E-TR-04" if _qa_only else "E-NET-03",
            "Bản dịch offline không đạt kiểm tra chất lượng"
            if _qa_only
            else "Tất cả nhà cung cấp miễn phí đều lỗi",
            {"providers": ",".join(self._called_providers(active))},
        )
        _exc = AllProvidersBlocked(
            "Tất cả nhà cung cấp miễn phí đều lỗi: "
            + " | ".join(self._user_errors(errors))
            + offline_hint
            + verify_hint,
            blocked=list(active),
            verification_url=_vurl,
        )
        if _qa_only:
            _exc.code = "E-TR-04"
            _exc.offline_qa_only = True
        # FIXT-5 (real PC 2026-11-30 11:27, A4): Google DA tra loi, chi ban dich bi
        # kiem tra loai (so / gia tri bao ve lech) -> KHONG phai "cho Google": lan
        # nang cap sau se nhan DUNG cau tra loi do (bo nho dich) -> khong ghi viec
        # nang cap (truoc day: dich lai CA FILE 3 luot ~77 s/luot o nen, vo ich).
        _exc.online_rejected = bool(google_rejected) and not rate_limited
        raise _exc

    def _verification_url_for_blocked(
        self, text, src, dst, google_cooldown_skipped, rate_limited_google
    ):
        """fix44: moi lan CA CHUOI that bai ma Google co the go chan bang
        xac minh (Google vua 429 qua duong requests, HOAC Google bi bo qua
        vi con cooldown tu truoc) -> tra URL xac minh VA dat
        last_verification_url de GUI tam dung + mo hop/cua so Google NGAY.
        Truoc day nhanh 'tat ca deu dang bi chan tu dau' chi gan URL vao
        exception (GUI khong doc) -> user khong bao gio thay Google.
        Khong dat khi: user da bam 'De sau'; Google vua that bai qua cua
        so trinh duyet that (cua so da hien roi - khong mo them trinh duyet
        thu 2)."""
        if self.verification_deferred:
            return None
        if "google" not in self._provider_chain():
            return None
        if rate_limited_google and self._last_google_via_browser:
            return None
        if not (rate_limited_google or google_cooldown_skipped):
            return None
        try:
            url = build_google_verification_url(text, src, dst)
        except Exception:
            return None
        self.last_verification_url = url
        return url

    def _note_error(self, msg):
        """fix45: ghi loi provider vao stats["errors"] KHONG lap: cung 1
        loai loi (bo qua so giay/so dem thay doi) chi 1 dong, kem so lan
        "(xN)". Truoc day 10 khoi bi chan -> 20 dong "dang bi chan (con
        596s)" lap lai trong bao cao."""
        msg = _user_msg(msg)  # khong ma HTTP trong bao cao cho user
        # R2 (realpc2 open a) + S1: "argos" la KHOA noi bo cua CA lop offline
        # (VinAI/M2M100/OPUS) -> nhan doc duoc, KEM engine da dung/da thu.
        if str(msg).startswith("argos"):
            msg = _label_offline_msg(msg, _offline_label_of(self))
        key = re.sub(r"\d+", "#", msg)
        idx = getattr(self, "_err_index", None)
        if idx is None or idx.get("_list") is not self.stats["errors"]:
            idx = self._err_index = {"_list": self.stats["errors"]}
        lst = self.stats["errors"]
        if key in idx and idx[key][0] < len(lst) and re.sub(r"\d+", "#", lst[idx[key][0]]).startswith(key):
            i, n = idx[key]
            n += 1
            idx[key] = (i, n)
            self.stats["errors"][i] = f"{msg} (x{n})"
            return
        self.stats["errors"].append(msg)
        idx[key] = (len(self.stats["errors"]) - 1, 1)

    def _user_errors(self, errors):
        lab = _offline_label_of(self)
        return [_label_offline_msg(e, lab) for e in errors]

    def reset_batch_flags(self):
        """GUI goi khi bat dau dot dich moi (bam tay, fix44): (1) cho phep
        thu Google qua phien trinh duyet 1 lan nua du Google con cooldown;
        (2) khoi dich dau tien cua dot thu THAT moi dich vu online 1 lan
        du con cooldown cu - cooldown tu lan chay truoc khong bao gio chan
        im lang 1 dot moi (truoc khi bao E-NET-03 luon co 1 lan goi that)."""
        self._google_session_probe_used = False
        self._fresh_probe_pending = True
        # fix45: dot moi -> lo Google lam lai tu dau (VI: theo tai lieu).
        self._google_prefetch = {}
        self._google_batcher = None
        self._reject_memo = {}  # FIXT: doan bi kiem tra loai trong dot nay
        # fix45 (VI OutageBackoff theo tai lieu): dot moi -> lich cho mat
        # ket noi Google bat dau lai tu 5 s.
        try:
            from .google_batch import GOOGLE_OUTAGE

            GOOGLE_OUTAGE.reset()
            self.outage_notice = None
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator.reset_batch_flags", _sd_e)
        reset_browser_backends()
        self._browser_unavailable = False
        # fix45 (VI: NetworkBlock() moi cho moi tai lieu tren duong trinh
        # duyet): dot dich moi -> chan trong bo nho cua phien trinh duyet het.
        self.browser_block.clear("google")
        # realfix B2: lenh Dung/Tam dung cua dot truoc khong cat dot moi.
        self.online_policy.reset_job()
        return True

    def check_providers(self, src="en", dst="vi", text="The heart pumps blood."):
        """Kiem tra nhanh TUNG nha cung cap (nut 'Kiểm tra nhà cung cấp',
        fix44): goi that moi provider 1 lan voi 1 cau ngan, BO QUA cooldown
        (de biet trang thai that), khong dung cache. Thanh cong thi xoa
        cooldown cua provider do. Tra ve list dict: provider, status ('ok' |
        'blocked' | 'verify' | 'error' | 'not_configured' |
        'unavailable'), code, seconds, cooldown_s (con lai truoc khi thu),
        sample (ban dich ngan khi ok). Khong ghi noi dung loi tho (co the
        chua URL) - chi ma loi + ly do ngan."""
        results = []
        order = ["google", "argos"]  # UIC: LibreTranslate da an
        if offline_disabled(self.settings):
            order = ["google"]  # 1.6.8.3 R6: Chi online -> khong do bo dich offline
        for provider in order:
            item = {
                "provider": provider,
                "status": "error",
                "code": "",
                "seconds": 0.0,
                "cooldown_s": int(self.cooldown.remaining(provider)) if provider != "argos" else 0,
                "sample": "",
                "via": "",
            }
            if provider == "argos" and not self._argos_available():
                item["status"] = "unavailable"
                item["code"] = ""
                results.append(item)
                continue
            if provider == "google":
                item["via"] = "browser" if self._use_browser() else "requests"
            t0 = time.time()
            try:
                self._offline_hint = None
                out = self._call_provider(provider, text, src, dst)
                out = strip_control_chars(out or "")
                if out.strip() and out.strip() != text.strip():
                    item["status"] = "ok"
                    item["sample"] = out.strip()[:80]
                    if provider != "argos":
                        self.cooldown.clear(provider)
                else:
                    item["status"] = "error"
                    item["code"] = "E-NET-04"
            except GoogleVerificationNeeded as e:
                item["status"] = "verify"
                item["code"] = "E-VERIFY-02"
                self.last_verification_url = getattr(e, "verification_url", None)
            except Exception as e:  # noqa
                code, _r = classify_exception(e)
                if self._is_rate_limited(e):
                    item["status"] = "blocked"
                    item["code"] = "E-NET-01"
                    if getattr(e, "browser_path", False):
                        self.browser_block.mark_blocked(provider)
                    else:
                        self.cooldown.mark_blocked(
                            provider,
                            retry_after=_google_block_seconds(_parse_retry_after(e))
                            if provider == "google"
                            else _parse_retry_after(e),
                        )
                else:
                    item["status"] = "error"
                    item["code"] = code
            item["seconds"] = round(time.time() - t0, 1)
            results.append(item)
        try:
            log_event(
                "INFO",
                "E-NET-04",
                "Kiểm tra nhà cung cấp: "
                + ", ".join(f"{r['provider']}={r['status']}" for r in results),
                {},
            )
        except Exception as _sd_e:
            _sd_note("translator.check_providers", _sd_e)
        return results

    def _vi_source(self, src, para):
        """FIXEYE-3 (G3 v2 that, src_lang=auto nhu app chay): goc la tieng Viet? Truoc day chi xet
        DAU trong tung o -> o khong dau ("Thoa", "Atopi.", "Y2 YHCT-YHDP") bi coi la khong phai
        tieng Viet -> khong bao ve / khong ap tu dien ("Thoa" -> "Dao", "Atopi" -> "Atopium").
        Gio 'auto' -> dung CUNG cach chon ngon ngu goc cua request (_resolve_src: doan dai doan
        duoc thi dung; doan ngan -> ngon ngu cua CA FILE / trang, src_lang_hint)."""
        try:
            from .vi_protect import is_vi_source

            if is_vi_source(src, para):
                return True
            if str(src or "").lower() not in ("", "auto"):
                return False
            hint = getattr(self, "src_lang_hint", None)
            if not hint or not str(hint).lower().startswith("vi"):
                return False
            return str(self._resolve_src(para or "", "auto") or "").lower().startswith("vi")
        except Exception:  # noqa: BLE001 - quy tac them khong bao gio lam hong doan
            return False

    def _resolve_src(self, text, src, dst=None):
        """FIXT-4: ngon ngu goc THAT dung cho request Google cua 1 khoi text (da bao
        ve). DUY NHAT 1 cach cho ca translate_raw lan lo lay truoc (prefetch_google,
        _glossary_prefetch_groups) -> khoa (text, src, dst) cua ban lay truoc luon
        khop voi luc dich tung khoi. src != "auto" -> giu nguyen; "auto" -> doan
        duoc thi dung; khoi qua ngan -> ngon ngu cua trang (src_lang_hint, dung chu
        viet); con lai "auto"."""
        src = _effective_src(text, src, dst)
        if src != "auto":
            return src
        detected = detect_language(text)
        # AUDIT 1.6.8.4 (loi that 14/12: pha ghi file dich lai 81% doan): goi y
        # ngon ngu cua tai lieu phai song qua cac pha. Pha ghi trang scan / xuat
        # lai sau khi mo lai app khong co src_lang_hint cua trang -> doan ngan
        # roi ve 'auto', khoa cache lech voi pha dich ('en'). Chuoi goi y:
        # trang -> tai lieu (doan dai da doan duoc trong phien) -> dot dich vua
        # chay (last_src_lang). Doan dai doan chac -> ghi nho lam goi y tai lieu.
        hint = (getattr(self, "src_lang_hint", None)
                or getattr(self, "_doc_src_lang", None)
                or getattr(self, "last_src_lang", None))
        if hint == "auto":
            hint = None
        hint_ok = bool(hint) and _hint_script_ok(text, hint)
        if (detected and len(_PH_ANY_RE.sub("", text).strip()) >= SHORT_DETECT_CHARS
                and (not hint or detected == hint)):
            self._doc_src_lang = detected
        if detected and (not hint_ok or detected == hint):
            return detected
        if detected and len(_PH_ANY_RE.sub("", text).strip()) >= SHORT_DETECT_CHARS:
            return detected
        if detected and dst and str(hint).split("-")[0].lower() == str(dst).split("-")[0].lower():
            # trang da la ngon ngu dich (vd trang tieng Viet co nhan tieng Anh) -> dung
            # ngon ngu doan duoc, khong ep "vi->vi" (Google tra y nguyen).
            return detected
        # Khoi ngan (o bang, nhan hinh, tieu de): langdetect doan bua (that, Roitt:
        # "Principal molecular forms", "Serum (~...), tissues" -> ngon ngu khac) -> moi
        # khoi thanh 1 nhom ngon ngu rieng = 1 request rieng, va Google nhan sai
        # ngon ngu goc. Cung he chu voi trang -> dung ngon ngu cua trang.
        if hint_ok and dst and str(hint).split("-")[0].lower() == str(dst).split("-")[0].lower() \
                and _not_target_vi_short(text, dst):
            # FIX-GREAL C (G-REAL 12/12 bia 2pdf: "CLINICAL", "SEVENTH EDITION" qua ngan de doan -> lay
            # ngon ngu trang 'vi' (bia co 1 dong tieng Viet) -> gui Google vi->vi -> tra y nguyen -> giu goc +
            # vang). Khoi KHONG co dau tieng Viet va co tu khong the la am tiet tieng Viet -> de Google tu nhan
            # ngon ngu ("auto"); khoi tieng Viet that van tra y nguyen nhu truoc (khong te hon).
            return "auto"
        if hint_ok:
            return hint
        return detected or "auto"

    # -- dich co bao ve chuyen nganh ------------------------------------
    def _needed_items(self, paras, src, dst, glossary=None, specialty="general"):
        """S2-b/S1-full: LIET KE CHUNG duy nhat cac doan THUC SU can gui Google.

        Dung chung cho: prefetch_google (pha ghi), cua so miss xuyen
        trang/hinh/muc luc, va phat hien doan phu trong pha dich (S1).
        Mot doan chi vao danh sach khi TAT CA dung: chua co trong TM (bat ky
        khoa src kha thi), chua co ban gan co dung lai duoc, chua co ban ngu
        canh, khong phai tieu de/nhan tu dien, sau bao ve van con chu de
        dich, vua 1 chunk Google, chua nam trong lo lay truoc. Doan da cache
        KHONG BAO GIO nam trong danh sach -> khong bao gio bi gui lai.
        Tra [(para_chuan_hoa, text_da_bao_ve, src_da_chot)] duy nhat theo
        (text, src, dst), giu thu tu xuat hien dau tien."""
        s = self.settings
        _mg = s.get("medical_glossary", False)
        _provider = self._primary_provider()
        items = []
        seen = set()
        for para in paras or []:
            if not para or not str(para).strip():
                continue
            para = normalise_number_abbreviation(para)
            _psrc = self._resolve_src(para, src, dst)
            try:
                if self.user_edit_lookup(para, dst) is not None:
                    continue  # doan da sua tay: khong bao gio gui Google
                if self._book_id and self.edit_store().has_edit_for_text(
                        self._book_id, para):
                    continue  # sua occurrence: prefetch chua biet trang
                    # van khong gui lai doan da sua
                if self.is_no_translate(para):
                    continue  # khong can dich: khong gui Google
                if self._tm_lookup_any(para, _psrc, dst, specialty, glossary, _mg, _provider):
                    continue
                if self._flag_memo_has(para, _psrc, dst, specialty, glossary, _mg, _provider):
                    continue
                if self._dup_has(para, _psrc, dst, specialty, glossary,
                                 _mg, _provider):
                    continue  # 1.6.9.0: doan trung da dich trong phien
                if self._ctx_lookup(para, dst, self._ctx_cfg(specialty, glossary, _mg, _provider), src=_psrc) is not None:
                    continue
                if self._near_cache_candidate(para, dst, specialty, glossary, _mg, _provider) is not None:
                    continue  # da co ban gan khop: dung + vang, khong gui Google lai
                if self._heading_gloss(para, _psrc, dst) is not None or self._label_gloss(para, _psrc, dst) is not None:
                    continue
                text = self._protect_para(para, glossary, specialty, _psrc)[0]
            except Exception:  # noqa: BLE001 - liet ke khong bao gio lam hong trang
                continue
            if not text.strip() or _nothing_to_translate(text):
                continue
            _src = self._resolve_src(text, _psrc, dst)
            chunks = _split_google_chunks(text)
            if len(chunks) != 1:
                continue
            key = (chunks[0], _src, dst)
            # 1.6.9.0: bien the hinh thuc cua cung 1 doan trong cung danh
            # sach chi gui 1 lan (khoa theo dup_norm + cau hinh dich).
            _dk = self._dup_key(para, _src, dst, specialty, glossary,
                                _mg, _provider)
            if key in self._google_prefetch or key in seen or _dk in seen:
                continue
            seen.add(key)
            seen.add(_dk)
            items.append((para, chunks[0], _src))
        return items

    def needed_segments(self, paras, src, dst, glossary=None, specialty="general"):
        """Danh sach doan (para) thuc su thieu ban dich - xem _needed_items.
        Day la tap 'can gui' de so sanh bang nhau voi tap da gui khi kiem."""
        return [p for p, _t, _s in self._needed_items(paras, src, dst, glossary, specialty)]

    # -- S2-b: cua so doan thieu xuyen trang/hinh/muc luc ------------------
    _MISS_WINDOW_FLUSH_CHARS = 4400  # ~1 lo day 4.800 byte (1.6.8.8: gom day hon, it luot hon)

    def _window_key(self, para, src, dst, specialty):
        return (para, src, dst, specialty)

    def window_queue(self, paras, src, dst, glossary=None, specialty="general",
                     flush_chars=None):
        """Gom doan THIEU vao cua so chung; du ~1 lo day thi flush ngay.

        Chi doan needed_segments() xac nhan thieu moi vao cua so (doan cache
        khong vao, khong gui lai). Tra so doan moi duoc gom. Flush chi lay
        truoc (prefetch) - dung khi sap tieu thu ngay (pha ghi); pha dich
        dung window_consume() de ban dich ben tren o."""
        if self._tl_depth("_cache_only_depth"):
            return 0  # xuat phan da dich: khong gui Google, khong gom
        need = self.needed_segments(paras, src, dst, glossary, specialty)
        if not need:
            return 0
        have = {self._window_key(p, s, d, sp) for p, s, d, _g, sp in self._miss_window}
        gkey = id(glossary) if glossary else 0
        if glossary:
            self._miss_window_glossaries[gkey] = dict(glossary)
        added = 0
        for p in need:
            k = self._window_key(p, src, dst, specialty)
            if k in have:
                continue
            have.add(k)
            self._miss_window.append((p, src, dst, gkey, specialty))
            added += 1
        self.miss_window_stats["queued"] += added
        limit = flush_chars or self._MISS_WINDOW_FLUSH_CHARS
        if sum(len(p) for p, _s, _d, _g, _sp in self._miss_window) >= limit:
            self.window_flush()
        return added

    def window_flush(self):
        """Gui CA cua so trong it lo day nhat (1 lan prefetch_google cho moi
        nhom src/dst/specialty/tu dien). prefetch tu liet ke lai nen doan vua
        co ban dich trong luc cho se bi bo - khong gui thua. Tra so doan lay
        duoc."""
        if not self._miss_window or self._tl_depth("_cache_only_depth"):
            return 0  # xuat phan da dich: giu cua so, khong gui gi
        win, self._miss_window = self._miss_window, []
        groups = {}
        for p, s, d, g, sp in win:
            groups.setdefault((s, d, g, sp), []).append(p)
        got = 0
        for (s, d, g, sp), paras in groups.items():
            gl = self._miss_window_glossaries.get(g) if g else None
            try:
                got += int(self.prefetch_google(paras, s, d, gl, sp) or 0)
            except Exception:  # noqa: BLE001 - lay truoc loi -> duong tung doan
                pass
        self.miss_window_stats["flushes"] += 1
        self.miss_window_stats["flushed_paras"] += len(win)
        return got

    def window_consume(self):
        """S1-full: tieu thu cua so vao cache BEN (TM / flag-memo tren o).

        Flush theo lo day truoc, roi dich tung doan qua translate_paragraph
        (hit lo lay truoc, kiem tra day du, luu TM hoac flag-memo ben).
        Pha ghi sau do chi hit cache: 0 luot Google cho cac doan nay, ke ca
        sau dong/mo app, doi dinh dang, xuat phan da dich. Doan loi dich:
        giu trong cua so? Khong - bo qua (duong ghi se thu lai + vang nhu
        cu), khong lam hong dot dich. Tra so doan da tieu thu."""
        if not self._miss_window:
            return 0
        win = list(self._miss_window)
        self.window_flush()  # xoa cua so + lay truoc theo lo
        done = 0
        for p, s, d, g, sp in win:
            gl = self._miss_window_glossaries.get(g) if g else None
            try:
                self.translate_paragraph(p, s, d, gl, sp)
                done += 1
            except Exception:  # noqa: BLE001 - doan phu loi khong hong dot
                pass
        self.miss_window_stats["consumed"] += done
        return done

    def prefetch_google(self, paras, src, dst, glossary=None, specialty="general"):
        """fix45 - port VI-Translate translate_many (pdf2zh/translator.py):
        gui CA TRANG len Google trong it request nhat (gop dong bang dong
        trong, <=4800 byte URL da encode, <=160 doan/lo (1.6.8.8 dong lo day hon), gian cach theo nhip -
        RequestPace), thay vi 1 request/dong. IP nha user bi Google 429 ->
        it request hon 10-50 lan = it CAPTCHA/chan hon han.

        Chi la LAY TRUOC: ket qua cat vao self._google_prefetch; duong
        translate_paragraph tung dong van chay day du (TM, bao ve thuat ngu,
        kiem tra so/placeholder, ban y nguyen, chuyen dich vu, luu TM) va
        chi thay request Google bang ban da lay. Moi loi trong lo (429,
        CAPTCHA, mat mang, cua so dong...) -> dung lay truoc, phan con lai
        di duong tung dong nhu cu (da xu ly day du cac loi do) -> lop nay
        KHONG BAO GIO lam ket qua te hon duong tung dong.
        Tra ve so doan da lay duoc."""
        if self._tl_depth("_cache_only_depth"):
            return 0  # D1: xuat phan da dich khong gui Google
        s = self.settings
        # FIXEYE-3 (G3 v2: lo dau bi CAPTCHA -> 94 request tung o): lop tren biet lo da DUNG giua
        # chung (bi chan / CAPTCHA / mat mang) de lay truoc lai phan con lai khi Google tra loi lai.
        self.last_prefetch_stopped = False
        if not s.get("google_batch", True) or not paras:
            return 0
        # FIXF-P (G3e-B1; FIXM: dang o che do 3 -> 0 mang): che do (3) "Chỉ dịch
        # offline" hoac CHUA BIET (cai dat khong doc duoc) -> khong 1 byte nao
        # toi Google qua lo ca trang (truoc day chi dua vao chain[0]).
        if config.translate_mode_of(s) in ("offline_only", "unknown"):
            return 0
        chain = self._provider_chain()
        if not chain or chain[0] != "google":
            return 0
        if self.verification_deferred or self.cooldown.is_blocked("google"):
            self.last_prefetch_stopped = True
            return 0
        if self.browser_block.is_blocked("google") and self._use_browser():
            self.last_prefetch_stopped = True
            return 0
        # S2-b/S1-full: tap gui = dung tap liet ke chung _needed_items
        # (doan cache/flag/ngu canh/tu dien khong bao gio bi gui lai).
        groups = {}
        for _para, _chunk, _src in self._needed_items(paras, src, dst, glossary, specialty):
            groups.setdefault(_src, []).append(_chunk)
        if not groups:
            return 0
        got, stopped = self._prefetch_groups(groups, dst)
        if stopped:
            self.last_prefetch_stopped = True
        if stopped or not s.get("google_batch_glossary", True):
            return got
        # FIXT-3 (real Google 2026-11-30 + fake repro): khi trang tach thanh nhieu doan,
        # moi doan thieu thuat ngu tu dien bi _enforce_glossary dich lai RIENG 1
        # request -> so request/trang tang 3-13 (ban cu 2-4). Lay truoc CA LO cac
        # ban "che thuat ngu" ma _enforce_glossary SE gui (text giong het, tinh
        # theo dung _gloss_find/_gloss_mask) -> 1 request cho ca trang; duong tung
        # doan van tu kiem tra day du, chi lay ban da co thay vi gui request.
        try:
            groups2 = self._glossary_prefetch_groups(paras, src, dst, glossary, specialty)
        except Exception as _e:  # noqa: BLE001 - chi la toi uu
            log_event("INFO", "E-TR-01", f"Lay truoc ban che thuat ngu loi: {type(_e).__name__}")
            groups2 = {}
        if groups2:
            got2, _st = self._prefetch_groups(groups2, dst, label="Google gop lo thuat ngu")
            got += got2
        return got

    def _glossary_prefetch_groups(self, paras, src, dst, glossary, specialty):
        """FIXT-3: {src: [text che thuat ngu]} cho cac doan DA co ban lay truoc ma
        ban do thieu thuat ngu tu dien (dung dieu kien cua _enforce_glossary)."""
        groups = {}
        _mg = self.settings.get("medical_glossary", False)
        _provider = self._primary_provider()
        _ctx0 = getattr(self, "_gloss_ctx", None)
        for para in paras:
            if not para or not para.strip():
                continue
            para = normalise_number_abbreviation(para)
            _psrc = self._resolve_src(para, src, dst)  # AUDIT 1.6.8.4: khoa da chot
            try:
                if self._tm_lookup_any(para, _psrc, dst, specialty, glossary, _mg, _provider):
                    continue  # AUDIT 1.6.8.4: da co ban dich (bat ky khoa src kha thi nao)
                if self._flag_memo_has(para, _psrc, dst, specialty, glossary, _mg, _provider):
                    continue  # PREP-8 lean 1: da co ban (co co) trong phien -> khong gui lai
                if self._ctx_lookup(para, dst, self._ctx_cfg(specialty, glossary, _mg, _provider), src=_psrc) is not None:
                    continue
                text, slots, slot_open, _pg, _terms = self._protect_para(para, glossary, specialty, _psrc)
                g, type_n = self._gloss_dict_for(dst)
            except Exception:  # noqa: BLE001
                continue
            if not g or not text.strip():
                continue
            _src = self._resolve_src(text, _psrc, dst)  # FIXT-4: cung khoa voi translate_raw
            chunks = _split_google_chunks(text)
            if len(chunks) != 1:
                continue
            raw = self._google_prefetch.get((chunks[0], _src, dst))
            if raw is None:
                continue
            hits = _gloss_find(text, g, type_n)
            if not hits:
                continue
            try:
                out = restore_protected_text(raw, slots)
            except Exception:  # noqa: BLE001
                continue
            _gst = self._gloss_strict(dst)
            _miss = [h for h in hits if not _gloss_present_for(out, h[3], dst) and _gloss_enforceable(h[2], _gst)]
            if not _miss:
                continue
            masked, _gs = _gloss_mask(text, _miss, slots, slot_open)
            mch = _split_google_chunks(masked)
            if len(mch) != 1 or (mch[0], _src, dst) in self._google_prefetch:
                continue
            groups.setdefault(_src, [])
            if mch[0] not in groups[_src]:
                groups[_src].append(mch[0])
        self._gloss_ctx = _ctx0
        return groups

    def _prefetch_groups(self, groups, dst, label="Google gop lo ca trang"):
        """Gui {src: [text da bao ve]} theo lo (GoogleBatcher), cat ket qua vao
        self._google_prefetch. Tra (so doan lay duoc, co_dung_vi_loi)."""
        from .google_batch import GoogleBatcher

        if self._google_batcher is None:
            self._google_batcher = GoogleBatcher(send=None)
        self._google_batcher.send_singles = True
        got = 0
        any_stop = False
        for _src, texts in groups.items():

            def _send(joined, _src=_src):
                # FIXF-P (G3e-B1): user doi sang (3) GIUA cac lo (gian cach 5 s)
                # -> lo ke tiep KHONG duoc gui; dung lay truoc (duong tung dong
                # doc lai che do va dich offline).
                if config.translate_mode_of(self.settings) in ("offline_only", "unknown"):
                    raise OfflineModeSwitchedError("Chế độ (3) Chỉ dịch offline - dừng lấy trước Google")  # noi bo: prefetch bat lai ngay (break), user khong thay
                # Lo dang giu GOOGLE_PACE (GoogleBatcher._translate_joined):
                # request ben trong khong khoa pace lan nua. Loi tra loi
                # rong/khong doc duoc -> thu lai GLITCH_ATTEMPTS (VI _retrying).
                def _once():
                    _t0 = time.monotonic()
                    if self._use_browser():
                        out = self._google_translate_via_browser(joined, _src, dst)
                    else:
                        out = _google_translate(joined, _src, dst)
                    if True:
                        # 1.6.9.3: lo cung vao so nhan Google cham (chi
                        # khi tra loi thanh cong; loi chan bao ngay).
                        try:
                            _rest = self._slow_google.record(
                                time.monotonic() - _t0)
                        except Exception:  # noqa: BLE001
                            _rest = 0.0
                        if _rest:
                            self.stats1693["slow_rests"] += 1
                            self._note_error(
                                self._slow_google.last_rest_line)
                            try:
                                self.online_policy.wait_change(_rest)
                            except Exception:  # noqa: BLE001
                                self._glitch_sleep(_rest)
                    if not out or not str(out).strip():
                        raise InvalidResponseError("Google trả về rỗng")
                    self.google_answers = int(getattr(self, "google_answers", 0) or 0) + 1  # FIXC5B §20
                    return out

                from .google_batch import GOOGLE_PACE as _gp

                with _pace_already_held():
                    # Lan thu lai van cach >= GAP nhu VI (moi lan _fetch la
                    # 1 pace.turn() moi) + backoff 1 s / 2 s cua _retrying.
                    return google_retrying(
                        _once, sleep=lambda secs: self._glitch_sleep(secs + _gp.GAP)
                    )

            self._google_batcher.send = _send
            before = self._google_batcher.stats["requests"]
            before_chars = self._google_batcher.stats["chars"]
            answers = self._google_batcher.translate_many(texts)
            stopped = None
            for t, a in zip(texts, answers):
                if isinstance(a, str) and a.strip():
                    self._google_prefetch[(t, _src, dst)] = strip_control_chars(a)
                    got += 1
                elif isinstance(a, Exception) and stopped is None:
                    stopped = a
            log_event(
                "INFO",
                "E-TR-01",
                label,
                {
                    "segments": len(texts),
                    "prefetched": got,
                    "requests": self._google_batcher.stats["requests"] - before,
                    # 1.6.8.4 dong lo day: ky tu/luot de thay lo co day that khong
                    "chars": self._google_batcher.stats["chars"] - before_chars,
                    "avg_chars_per_request": (
                        (self._google_batcher.stats["chars"] - before_chars)
                        // max(1, self._google_batcher.stats["requests"] - before)),
                    "stopped": type(stopped).__name__ if stopped else "",
                },
            )
            if stopped is not None:
                if isinstance(stopped, RateLimitedError) and self._last_google_via_browser:
                    # Cua so Google da doi user xac minh het 600s trong lo nay:
                    # chan Google cua DUONG TRINH DUYET (bo nho, port VI
                    # NetworkBlock() rieng - khong ghi file cooldown) de dong
                    # dau tien khong doi them 600s nua, roi chuyen dich vu.
                    self.browser_block.mark_blocked(
                        "google", retry_after=_google_block_seconds(_parse_retry_after(stopped))
                    )
                    self._google_session_probe_used = True
                    self._note_error(
                        wmsg("verify_timeout_until", p="google", t=_clock_in(COOLDOWN_SECONDS))
                    )
                # Phan con lai: duong tung dong (co hop xac minh / cooldown /
                # chuyen dich vu day du).
                any_stop = True
                break
        return got, any_stop

    def _protect_para(self, para, glossary, specialty, src=None):
        """Buoc bao ve (URL/email, thuat ngu chuyen nganh, tu dien) cua
        translate_paragraph, tach rieng (fix45) de prefetch_google gui DUNG
        text ma duong tung dong se gui. Khong doi hanh vi."""
        text = para
        slots = {}
        # 0. Chon tien to placeholder KHONG xuat hien trong doan goc
        #    (C-2, GOC): mac dinh '__SD'; neu doan da chua dang
        #    '__SD<n>__' (ke ca '__SD 0__', '__sd0__') thi doi tien to
        #    (vd '__SX') de key bao ve khong bao gio trung literal goc
        #    - loai tru tan goc viec literal bi thay bang gia tri bao ve
        #    luc khoi phuc (mat chu, nhan doi lieu). Moi buoc bao ve
        #    sau dung chung slot_open nay.
        slot_open = choose_slot_prefix(para)
        # 0b. FIX-F9 (F8 G1): soft hyphen U+00AD + khoang trang = tu bi ngat dong
        #     ("polypep\xad tide" -> Google "polypep ... dong") -> noi lien. Sach ma hoa
        #     gach noi tu ghep thanh "-"+cach ("Insulin- dependent", "Drug- mediated") ->
        #     noi lai "Insulin-dependent" (khong cat tu ghep; tranh placeholder
        #     "__SD0__- dependent" lam dao tu). Khong noi gach treo "pre- and post-".
        text = re.sub(r"\xad\s+", "", text)
        if not self._vi_source(src, para):
            text = _join_breaks_seen_in_para(text)  # PREP-6: "rituxi- mab" + "rituximab" trong doan -> noi
            text = _HYPHEN_SPACE_COMPOUND.sub("-", text)
        # 1. Bao ve URL / email (khong bao gio dich)
        for pat in (URL_RE, EMAIL_RE, DATE_RE):

            def _rep(m, slots=slots):
                key = f"{slot_open}{len(slots)}{SLOT_CLOSE}"
                slots[key] = m.group(0)
                return key

            text = pat.sub(_rep, text)
        # B1 (1.6.8.4): ten tac gia dang "Ten H. Ho" / "Ho, Ten H." giu
        # NGUYEN chu (Google doi "Delves" thanh "Delf" khong vang - dich
        # that Roitt 11/12). Chi mau co chu cai viet tat giua (initial) -
        # cum 2 tu Viet Hoa thuong ("Clinical Immunology") KHONG bao ve,
        # van dich nhu thuong. Slot khoi phuc nguyen chu sau dich.
        if not self._vi_source(src, para):
            _name_re = re.compile(
                r"\b[A-Z][a-zA-Z'\-]{1,30}(?:\s+[A-Z]\.){1,3}\s+[A-Z][a-zA-Z'\-]{1,30}\b"
                r"|\b[A-Z][a-zA-Z'\-]{1,30},\s+[A-Z][a-zA-Z'\-]{1,30}(?:\s+[A-Z]\.){1,3}\b")

            def _rep_name(m, slots=slots):
                key = f"{slot_open}{len(slots)}{SLOT_CLOSE}"
                slots[key] = m.group(0)
                return key

            text = _name_re.sub(_rep_name, text)
        # 1b. FIXEYE F4 (EYEBALL 01/12, file Word/Excel that): goc TIENG VIET -> chu viet tat IN
        #     HOA (KN, TB, ĐHY...), diem "1,5đ", ten nguoi trong ngoac giu NGUYEN (Google doan
        #     nghia sai im lang: KN -> "skills", ĐHY -> "Cardinal University", 1,5đ -> "1.5 VND").
        self._gloss_src = src
        try:
            from .vi_protect import protect_vi_source

            if self._vi_source(src, para):
                self._gloss_src = "vi"
                text, slots = protect_vi_source(
                    text, slots, slot_open, SLOT_CLOSE,
                    medical=(specialty == "medical" or bool(self.settings.get("medical_glossary"))))
        except Exception as _sd_e:  # noqa: BLE001 - bao ve them khong bao gio lam hong doan
            _sd_note("translator._rep", _sd_e)
        # 2. Bao ve chuyen nganh - CHI 1 chuyen nganh duoc ap dung cho
        #    moi doan, dung chung dict slots (danh so placeholder tiep
        #    tuc, khong trung key). Logistics KHONG dung tu dien y khoa:
        #    "delivery" trong y khoa la "sinh de", trong logistics la
        #    "giao hang" - dung ca hai se dich sai.
        # Goi y cho dich offline: text TRUOC khi chen ban dich tu dien +
        # tu dien da dung. Mo hinh offline lam hong cau tron Anh-Viet
        # (do that: "The patient takes __SD1__ __SD0__ twice daily for
        # nhiễm trùng" -> "lấy _SD1_____ ... nhigem trùng"), nen engine
        # offline nhan ban chua chen + ap tu dien chinh xac theo cach rieng.
        terms = None
        gdict = None
        type_n = False
        if specialty == "logistics":
            text, slots = protect_logistics_text(text, slots, slot_open)
            pre_gloss = text
            gdict = dict(LOGISTICS_GLOSSARY)
            terms = dict(LOGISTICS_GLOSSARY)
        elif specialty == "medical" or self.settings.get("medical_glossary"):
            text, slots = protect_medical_text(text, slots, slot_open)
            pre_gloss = text
            gdict = dict(MEDICAL_GLOSSARY)
            type_n = True
            terms = dict(MEDICAL_GLOSSARY)
        else:
            pre_gloss = text
            if glossary:
                # Chuyen nganh khac (legal/technical/finance/general): chi
                # dung tu dien rieng cua nguoi dung, KHONG dung tu dien y
                # khoa (xem _apply_user_glossary).
                gdict = {}
                terms = {}
        user_g = {str(k).lower(): v for k, v in (glossary or {}).items() if str(k).strip() and v}
        # fix45 prov (H9, loi that "Journal of Tim mạch - Vol 12"): KHONG con
        # chen tieng Viet vao giua cau tieng Anh truoc khi gui dich vu ONLINE
        # (cau tron 2 ngon ngu lam Google dich kem + doan sai ngon
        # ngu goc). Text gui di giu NGUYEN ban goc (chi co placeholder cua
        # so/lieu/URL); thuat ngu duoc AP SAU khi dich (_enforce_glossary):
        # ban dich da dung thuat ngu -> giu; thieu -> dich lai 1 lan voi
        # thuat ngu che bang placeholder roi khoi phuc dung tu dien.
        self._gloss_ctx = (gdict or {}, user_g, type_n) if (gdict or user_g) else None
        return text, slots, slot_open, pre_gloss, terms

    def translate_paragraph(self, para, src, dst, glossary=None, specialty="general"):
        """fix45 final S4: moi ban dich (offline, Google, ca ban lay tu TM cu)
        qua hau kiem an ban sach: goc noi 'edition' ma ban dich dung 'phiên bản'
        (tu phan mem) -> 'ấn bản' (medical.fix_edition_wording). Google dich
        dung thi KHONG dong toi.

        FIXM (user 2026-11-28 13:48 "Giữ chế độ Chỉ offline, bỏ phần bảo vệ riêng
        tư"): KHONG con danh sach doan rieng tu. Che do doc MOI lan goi (doi che
        do giua dot co hieu luc tu doan ke tiep). Chi dem offline3_count = so doan
        ra ban OFFLINE khi che do (3) co hieu luc (luc bat dau HOAC luc ket thuc
        lan goi) -> lop tren gan co offline_only_mode cho trang/file: khoi dich o
        (3) giu nguyen, KHONG tu nang cap N3 (chi offline du phong cua (2) moi
        duoc nang cap)."""
        _mode0 = config.translate_mode_of(self.settings)
        # 1.6.8.7 MAJOR-3: co sua tay cua doan TRUOC khong duoc ro sang
        # doan nay (lop tren doc last_user_edit sau moi lan goi de xoa
        # vang; co cu lam doan chua sua mat vang hoac doan da sua van
        # vang theo duong memo).
        self.last_user_edit = False
        # 1.6.8.2 §10b: ghi GOC cua doan cho bo nho tu choi offline (bien the cong thuc
        # noi dong cua cung khoi khong gui bo offline lan nua).
        if offline_disabled(self.settings):
            # 1.6.8.3 R6: Chi online -> khong import / mo pham vi bo dich offline
            out = self._translate_paragraph_out(para, src, dst, glossary, specialty)
        else:
            from . import offline_mt as _om_scope

            with _om_scope.origin_scope(para):
                out = self._translate_paragraph_out(para, src, dst, glossary, specialty)
        if (
            isinstance(out, str)
            and getattr(self, "last_was_offline", False)
            and "offline_only" in (_mode0, config.translate_mode_of(self.settings))
        ):
            self.offline3_count = getattr(self, "offline3_count", 0) + 1
        return out

    def _translate_paragraph_out(self, para, src, dst, glossary=None, specialty="general"):
        out = self._translate_paragraph_core(para, src, dst, glossary, specialty)
        if getattr(self, "last_user_edit", False) or \
                getattr(self, "last_no_translate", False):
            return out  # sua tay/khong-can-dich: nguyen van
        _src = _effective_src(para, src, dst)  # FIX-GREAL C2
        if _src == "auto" and isinstance(out, str):
            # cung cach translate_raw doan (doan / goi y ngon ngu cua trang)
            _src = detect_language(para) or (
                self.src_lang_hint
                if self.src_lang_hint and _hint_script_ok(para, self.src_lang_hint)
                else "auto"
            )
        if isinstance(out, str) and str(dst or "").lower().startswith("vi") and _src != "auto":
            # fix45 final S4 (G3 m-11): 1 quy tac don vi - giu ky hieu SI, chi
            # "min" -> "phút" ("60 mL/min" -> "60 mL/phút", nhu "L/phút").
            from .medical import fix_vi_minute_unit

            out2, n_min = fix_vi_minute_unit(para, out)
            if n_min:
                self.stats["unit_min_fix"] = self.stats.get("unit_min_fix", 0) + n_min
                out = out2
        if (
            isinstance(out, str)
            and str(_src or "").lower().startswith("en")
            and str(dst or "").lower().startswith("vi")
        ):
            from .medical import fix_edition_wording

            fixed, changed = fix_edition_wording(para, out)
            if changed:
                self.stats["edition_fix"] = self.stats.get("edition_fix", 0) + 1
                log_event(
                    "INFO",
                    "E-TR-ED",
                    "Sửa thuật ngữ ấn bản sách: 'phiên bản' -> 'ấn bản'",
                    {"provider": getattr(self, "last_provider", None) or "", "src": para[:80]},
                )
                out = fixed
        return out

    def _tm_lookup_any(self, para, src, dst, specialty, glossary, mg, provider):
        """AUDIT 1.6.8.4: tra TM theo khoa da chot, roi khoa 'auto' cu, roi cac
        goi y ngon ngu cua trang/tai lieu/dot truoc. Doan ngan chot src phu
        thuoc hint tung pha/phien (pha dich co hint 'en', xuat lai sau mo lai
        app khong hint -> 'auto') -> thieu chieu nay la gui Google lai. Trung
        khoa nao thi chuyen ban dich sang khoa da chot."""
        cands = []
        for c in (src, "auto", getattr(self, "src_lang_hint", None),
                  getattr(self, "_doc_src_lang", None),
                  getattr(self, "last_src_lang", None)):
            if c and c not in cands:
                cands.append(c)
        for c in cands:
            hit = self.tm.get(para, c, dst, specialty, glossary, mg, provider)
            if hit:
                if c != src and provider != "argos":
                    self.stats["cache_alt_src_hit"] = self.stats.get("cache_alt_src_hit", 0) + 1
                    self.tm.put(para, hit, src, dst, specialty, glossary, mg, provider)
                return hit
        # Doan ngan dung mot minh, khong hint nao (xuat lai 1 trang scan sau mo
        # lai app): hoi DB cac src da luu cho dung van ban goc nay, van kiem
        # du specialty/glossary/co y khoa/provider qua hash.
        try:
            for c in self.tm.srcs_for(para, dst):
                if c in cands:
                    continue
                hit = self.tm.get(para, c, dst, specialty, glossary, mg, provider)
                if hit:
                    if provider != "argos":
                        self.stats["cache_alt_src_hit"] = self.stats.get("cache_alt_src_hit", 0) + 1
                        self.tm.put(para, hit, src, dst, specialty, glossary, mg, provider)
                    return hit
        except Exception:
            pass
        return None

    def _near_cache_candidate(self, para, dst, specialty, glossary, mg, provider):
        """Ung vien gan khop (khong danh dau) de liet ke/dich dung chung."""
        try:
            return self.tm.near_get(para, dst, specialty, glossary, mg, provider)
        except Exception as _sd_e:  # noqa: BLE001 - loi gan khop -> duong cu
            _sd_note("translator._near_cache_candidate", _sd_e)
            return None

    def _mark_near_cache(self, distance, ambiguous, provider):
        """Dung ban dich gan khop + TO VANG/dem/ghi ly do (user 17/12/2026).

        Khong tu choi vi so/lieu/don vi/phu dinh/ten thuoc lech; vang la
        de user soat dung cho do. Khong luu ban gan khop thanh khoa trung
        het, nen lan sau van vang thay vi im lang thanh ban sach.
        """
        why = (f"bản dịch gần khớp lệch {distance} ký tự do phân đoạn khác"
               + ("; có nhiều ứng viên ngang nhau, đã chọn gần nhất" if ambiguous else ""))
        self.last_needs_review = True
        self.review_count = getattr(self, "review_count", 0) + 1
        self.near_cache_count = getattr(self, "near_cache_count", 0) + 1
        self.stats["near_cache_hit"] = self.stats.get("near_cache_hit", 0) + 1
        if ambiguous:
            self.stats["near_cache_ambiguous"] = (
                self.stats.get("near_cache_ambiguous", 0) + 1)
        flags = getattr(self, "review_flags", None)
        if flags is None:
            flags = self.review_flags = []
        flags.append({"code": "E-TR-06", "mark": REVIEW_MARK,
                      "provider": provider or "", "why": why})
        del flags[:-200]
        log_event(
            "WARNING",
            "E-TR-06",
            f"Đã dùng bản dịch gần khớp và gắn cờ '{REVIEW_MARK}' để soát",
            {"provider": provider or "", "why": why},
        )

    def _label_gloss(self, para, src, dst):
        """FIXEYE-4 (G1 v2 that, Anh -> Viet): khoi CHI gom so La Ma / 1 chu cai (nhan hinh "(I)",
        "a" -> Google dich "(tôi)", "một") -> giu nguyen; nhan ngan trong medical.EN_VI_LABELS
        ("Target cell", "Nucleus", "Titre"...) -> ban dich dung nghia, khong goi Google."""
        if not str(dst or "").lower().startswith("vi"):
            return None
        t = (para or "").strip()
        if not t or len(t) > 40 or "\n" in t:
            return None
        if re.fullmatch(r"\(?(?:[IVXivx]{1,4}|[A-Za-z])\)?[.:]?", t):
            self.stats["label_keep"] = self.stats.get("label_keep", 0) + 1
            return para
        try:
            if self._vi_source(src, para):
                return None
            from .medical import EN_VI_LABELS
        except Exception:  # noqa: BLE001
            return None
        core = t.rstrip(":.").strip()
        val = EN_VI_LABELS.get(" ".join(core.lower().split()))
        if val is None:
            return None
        if core.isupper() and len(core) > 1:
            val = val.upper()
        elif core[:1].islower():
            val = val[:1].lower() + val[1:]
        self.stats["label_gloss"] = self.stats.get("label_gloss", 0) + 1
        return para.replace(core, val, 1) if core in para else val

    def _heading_gloss(self, para, src, dst):
        """FIXEYE-3: doan ngan dung 1 minh la tieu de y khoa ("5. DỰ PHÒNG", "Phân tử lượng") ->
        ban dich dung theo tu dien (VI_EN_HEADINGS), khong goi Google (Google doan sai: "BACKUP",
        "Quantum fraction"). Khong khop -> None."""
        if not str(dst or "").lower().startswith("en"):
            return None
        try:
            from .vi_protect import heading_gloss

            if not self._vi_source(src, para):
                return None
            out = heading_gloss(para, dst)
        except Exception:  # noqa: BLE001
            return None
        if out is not None:
            self.stats["heading_gloss"] = self.stats.get("heading_gloss", 0) + 1
        return out

    def _translate_paragraph_core(self, para, src, dst, glossary=None, specialty="general"):
        # fix45 (port VI BaseTranslator.translate): "no. 305" -> "No. 305"
        # TRUOC khi tra TM va gui dich (dich vu doc "no." thuong la phu dinh:
        # "ref. no. 305" -> "ref. KHÔNG. 305"). Khoa TM = text da chuan hoa,
        # nhu VI (ban dich sai cu cua doan co "no.<so>" khong con duoc dung).
        para = normalise_number_abbreviation(para)
        # AUDIT 1.6.8.4 (loi that 14/12, Chapel 387 trang): khoa cache PHAI theo
        # ngon ngu nguon DA CHOT o MOI duong. Pha dich qua translate_text chot
        # 'auto' -> 'en' roi luu cache 'en'; pha ghi file goi thang ham nay voi
        # src='auto' -> tra khoa 'auto' truot 81% doan giong het, gui Google
        # dich lai ca cuon. Nay chot bang _resolve_src (cung ham cua request:
        # doan dai doan ngon ngu, doan ngan theo goi y trang/tai lieu, khoi ngan
        # chac khong phai tieng Viet tren trang tieng Viet van 'auto' - FIX-GREAL
        # C2 giu nguyen) TRUOC khi tra/luu cache, flag memo va duong dich.
        src = self._resolve_src(para, src, dst)
        # Key cache phai phan anh dung cau hinh dich hien tai (M-1):
        # co tu dien y khoa + provider nao - doi 1 trong 2 ma tra
        # cache cu thi ban dich sai.
        _mg = self.settings.get("medical_glossary", False)
        _provider = self._primary_provider()
        # Do trung thuc (v1.6.6): doan nay co phai ban dich OFFLINE khong -
        # lop tren danh dau "dịch offline — nên dịch lại online" va tu dich
        # lai online khi mang/dich vu tro lai. Offline KHONG BAO GIO la ban
        # cuoi am tham.
        self.last_was_offline = False
        self.last_needs_review = False
        self.last_user_edit = False
        self.last_no_translate = False
        self.last_dup_reuse = False
        # Ban sua tay cua user thang tat ca (tu dien tieu de, TM, gan khop,
        # Google) va khong vang: luu sua = het vang ngay. Tra tren van ban
        # goc that, truoc bao ve placeholder; ban sua tra nguyen van.
        _ue = self.user_edit_lookup(para, dst)
        if _ue is not None:
            self.last_user_edit = True
            self.user_edit_count = getattr(self, "user_edit_count", 0) + 1
            self.stats["user_edit_hit"] = self.stats.get("user_edit_hit", 0) + 1
            self.stats["cache_hit"] += 1
            return _ue.get("edited_trans") or ""
        if self.is_no_translate(para):
            # Giu nguyen co chu dich, khong vang, khong gui Google.
            self.last_no_translate = True
            self.stats["no_translate"] = \
                self.stats.get("no_translate", 0) + 1
            self.stats["cache_hit"] += 1
            return para
        # realfix G (P-F3): check_numbers so so theo quy uoc dau thap phan cua
        # dung cap ngon ngu nay (7.0 -> 7,0 tieng Viet la DUNG).
        self._num_langs = (src, dst)
        _hg = self._heading_gloss(para, src, dst)
        if _hg is not None:
            return _hg
        _lg = self._label_gloss(para, src, dst)
        if _lg is not None:
            return _lg
        if _provider != "argos" and not self.settings.get("offline_only"):
            _cx = self._ctx_lookup(para, dst, self._ctx_cfg(specialty, glossary, _mg, _provider), src=src)
            if _cx is not None:
                self._dup_remember(para, _cx, src, dst, specialty, glossary,
                                   _mg, _provider)
                return _cx
        cached = self._tm_lookup_any(para, src, dst, specialty, glossary, _mg, _provider)
        if cached and _provider != "argos" and self._symbol_bad(para, cached):
            # realfix F: ban cache ONLINE cu (luu truoc khi co cong ky hieu)
            # mat < > ≤ ≥ ± ... -> KHONG tra lai im lang, dich lai qua cong.
            self.stats["symbol_cache_skip"] = self.stats.get("symbol_cache_skip", 0) + 1
            cached = None
        if cached:
            self.stats["cache_hit"] += 1
            _off = _provider == "argos" or self.settings.get("offline_only")
            if _off:
                self._mark_offline()
            self._dup_remember(para, cached, src, dst, specialty, glossary,
                               _mg, _provider, offline=bool(_off))
            return cached
        _dup = self._dup_lookup(para, src, dst, specialty, glossary, _mg,
                                _provider)
        if _dup is not None:
            return _dup
        _tf_before = getattr(self, "term_flag_count", 0)
        _fm = self._flag_memo_get(para, src, dst, specialty, glossary, _mg, _provider)
        if _fm is not None:
            self._dup_remember(
                para, _fm, src, dst, specialty, glossary, _mg, _provider,
                term=(list(self.last_term_flag)
                      if getattr(self, "term_flag_count", 0) > _tf_before
                      and getattr(self, "last_term_flag", None) else None),
                review=((REVIEW_MARK, _provider or "")
                        if self.last_needs_review else None))
            return _fm
        _near = self._near_cache_candidate(
            para, dst, specialty, glossary, _mg, _provider)
        if _near is not None:
            _near_trans, _near_dist, _near_orig, _near_amb = _near
            self.stats["cache_hit"] += 1
            self._mark_near_cache(_near_dist, _near_amb, _provider)
            if _provider == "argos" or self.settings.get("offline_only"):
                self._mark_offline()
            return _near_trans
        if self._tl_depth("_cache_only_depth"):
            # D1 (1.6.8.4): xuat phan da dich khi tam dung/bi chan - chi dung
            # ban dich da co, KHONG goi Google/Lens/offline. Doan chua co ban
            # dich -> giu nguyen + co can soat (lop tren to vang).
            self.stats["cache_only_miss"] = self.stats.get("cache_only_miss", 0) + 1
            self._mark_review(["chưa có bản dịch (xuất phần đã dịch)"], "cache_only")
            return para
        off_cached = None
        if _provider != "argos" and not offline_disabled(self.settings):  # G3a: chi online
            # Da co ban offline DA KIEM cho doan nay (cache rieng khoa "argos"):
            # moi dich vu online dang bi chan -> dung lai ngay; con dich vu
            # online -> thu NANG CAP len ban online, online loi thi dung lai
            # ban offline (khong dich lai offline - M2M100 mat 10-50 s/doan).
            # Ca 2 truong hop van danh dau offline -> se nang cap lan sau.
            off_cached = self.tm.get(para, src, dst, specialty, glossary, _mg, "argos")
            if off_cached and not self._online_possible():
                self.stats["cache_hit"] += 1
                self._mark_offline()
                self._dup_remember(para, off_cached, src, dst, specialty,
                                   glossary, _mg, _provider, offline=True)
                return off_cached
        text, slots, slot_open, pre_gloss, terms = self._protect_para(para, glossary, specialty, src)
        self._offline_hint = (text, pre_gloss, terms, slots)
        # 3. Dich
        slotted = text  # text da bao ve, truoc khi gui provider
        self._skip_argos = bool(off_cached)
        self._last_from_prefetch = False
        # V168-NEXT-8b (A3 live 18:27-18:37): doan CHI con placeholder / dau cau sau bao ve (vd nhan hinh "IL-2" ->
        # "__SD0__") khong co gi de dich -> KHONG gui Google (truoc day gui "__SD0__" 2 lan lien, lan 2 treo 600 s roi
        # bao "het thoi gian cho xac minh" du trang Google binh thuong). Ban dich = chinh doan goc (khoi phuc slot).
        if _nothing_to_translate(text):  # 1.6.8.2 D12: ca doan chi so (khong slot, keep_numbers tat) cung vay
            self._offline_hint = None
            self.stats["slot_only_skip"] = self.stats.get("slot_only_skip", 0) + 1
            return restore_protected_text(text, slots)
        try:
            out = self.translate_raw(text, src, dst)
        except (AllProvidersBlocked, GoogleVerificationNeeded, VerificationDeferredError):
            if not off_cached:
                raise
            self.stats["cache_hit"] += 1
            self._mark_offline()
            return off_cached
        finally:
            self._offline_hint = None
            self._skip_argos = False
        # FIXC5 §18-L5a: translate_raw vua tra ban dich offline THO (cong
        # chat luong tu choi). Danh dau "cần kiểm tra" (E-TR-04) NGAY de
        # lop tren to vang + dang ky nang cap; chi kiem tra cau truc o
        # buoc 5 (xem _validate_qa_raw), khong kiem tra lai so/thuat ngu.
        _qa_problems = getattr(self, "_qa_raw_pending", None)
        self._qa_raw_pending = None
        if _qa_problems is not None:
            self._mark_qa_raw_review(_qa_problems)
        if not self._last_from_prefetch:
            # Khong gui request (lay tu lo prefetch) -> khong can gian cach.
            time.sleep(self._inter_request_delay(self.last_provider))
        # 4. Khoi phuc phan da bao ve
        raw_out = out  # ban dich tho, truoc khoi phuc (de kiem tra slot)
        out = restore_protected_text(out, slots)
        # 5. Kiem tra an toan TRUOC KHI luu TM (C-3): ban dich hong
        # (sot placeholder, nhan doi slot, mat lieu/so) TUYET DOI
        # khong duoc luu - khong luu thi lan sau dich lai dung, luu
        # roi thi sai mai mai. Loi -> raise (lop tren xu ly fail-closed
        # tung block: giu nguyen ban goc, dem loi_dich).
        # FIXC5 §18-L5a: ban dich offline THO chi kiem tra cau truc
        # (sot placeholder) qua _validate_qa_raw - khong kiem tra lai
        # so/thuat ngu roi thu lai provider khac (Google dang bi chan
        # -> doan loi). Doan thuong kiem tra day du nhu cu.
        if _qa_problems is not None:
            self._validate_qa_raw(para, slotted, raw_out, out, slots, slot_open)
        try:
            if _qa_problems is None:
                self._validate_translation(para, slotted, raw_out, out, slots, slot_open)
        except RuntimeError as bad_exc:
            # fix44: ban dich hong cua 1 dich vu -> thu NGAY dich vu ke tiep
            # (1 lan, bo dich vu vua hong) thay vi bo ca doan.
            bad = getattr(self, "last_provider", None)
            if bad and bad != "argos":
                # FIXT-5: Google DA tra loi, ban dich bi kiem tra loai -> thu lai cho
                # cung ket qua; lop tren khong ghi viec "cho Google nang cap".
                try:
                    bad_exc.online_rejected = True
                except Exception as _sd_e:  # noqa: BLE001
                    _sd_note("translator._translate_paragraph_core", _sd_e)
            if not bad or getattr(self, "_exclude_providers", None):
                raise
            if "E-NUM-01" in str(bad_exc):
                # realfix G (P-F3): ban dich bi loai VI SO -> dem + ghi ly do de
                # lop tren (PDF/Office) bao ro "da dich offline vi so lech".
                self.num_reject_count = getattr(self, "num_reject_count", 0) + 1
                self.last_num_reject = str(bad_exc)
                log_event(
                    "WARNING",
                    "E-NUM-01",
                    "Bản dịch bị loại vì số không khớp bản gốc - chuyển sang dịch vụ kế tiếp",
                    {"provider": bad},
                )
            if not [p for p in self._provider_chain() if p not in (bad, "argos")] and offline_disabled(self.settings):
                # 1.6.8.3 R6 (user 10:12 "đừng có gọi thử", PC 2026-12-11 18:34 o02: sau E-PLACE-01 cua Google lai thu
                # chuoi con lai = chi moc "argos" -> log 'Tất cả nhà cung cấp miễn phí đều lỗi | providers=argos'):
                # khong con dich vu nao khac -> giu loi kiem tra goc (doan giu goc + vang), khong thu ai nua.
                raise bad_exc from None
            self._exclude_providers = {bad}
            self._offline_hint = (text, pre_gloss, terms, slots)
            try:
                raw_out = self.translate_raw(slotted, src, dst)
            except (AllProvidersBlocked, GoogleVerificationNeeded, VerificationDeferredError):
                # Khong con dich vu khac -> giu loi kiem tra goc (E-NUM-01 /
                # E-PLACE-01) de bao cao dung ly do.
                raise bad_exc from None
            finally:
                self._exclude_providers = None
                self._offline_hint = None
            # FIXC5 §18-L5a: luot thu lai cung co the tra ban dich offline
            # THO (vd Google bi loai vi so, thu lai sang offline) - nhan
            # co vang nhu luot dau, chi kiem tra cau truc.
            _qa2 = getattr(self, "_qa_raw_pending", None)
            self._qa_raw_pending = None
            if _qa2 is not None and _qa_problems is None:
                _qa_problems = _qa2
                self._mark_qa_raw_review(_qa2)
            out = restore_protected_text(raw_out, slots)
            if _qa_problems is not None:
                self._validate_qa_raw(para, slotted, raw_out, out, slots, slot_open)
            else:
                self._validate_translation(para, slotted, raw_out, out, slots, slot_open)
        if off_cached and _echoes_source(para, out, off_cached, src, dst):
            # MINORFIX-C A5(5): dang NANG CAP 1 doan offline ma dich vu online tra lai
            # NGUYEN VAN ban goc (dich vu khong dich duoc / lo loi) -> KHONG nhan im lang
            # (se thay ban dich offline bang ban goc tieng nuoc ngoai). Giu ban offline,
            # van danh dau offline (lan sau thu nang cap lai), khong luu TM.
            log_event(
                "WARNING",
                "E-NET-03",
                "Bản online trả về giống hệt bản gốc - giữ bản dịch offline, sẽ thử nâng cấp lại sau",
                {"provider": getattr(self, "last_provider", None) or ""},
            )
            self.stats["cache_hit"] += 1
            self._mark_offline()
            return off_cached
        # 6. fix45 prov: ap thuat ngu tu dien SAU khi dich (ban goc gui di
        #    thuan, khong chen tieng Viet). Offline tu ap tu dien rieng.
        _flagged = False
        _rv0 = getattr(self, "review_count", 0)
        _tfa = getattr(self, "term_flag_count", 0)
        if getattr(self, "last_provider", None) != "argos":
            # realfix F: cong ky hieu y khoa cho ban dich ONLINE (truoc tu
            # dien; ban tu dien lam mat lai ky hieu -> giu ban da qua cong).
            out, _flagged = self._online_symbol_gate(para, slotted, slots, slot_open, out, src, dst)
            _gated = out
            _tf0 = getattr(self, "term_flag_count", 0)
            out = self._enforce_glossary(para, slotted, slots, slot_open, out, src, dst)
            if getattr(self, "term_flag_count", 0) > _tf0:
                _flagged = True  # FIXEYE-4: thuat ngu chat sai -> khong luu TM (lan sau van to vang)
            if out != _gated and self._symbol_bad(para, out) and not self._symbol_bad(para, _gated):
                log_event(
                    "WARNING",
                    "E-NUM-01",
                    "Bản áp thuật ngữ làm mất ký hiệu - giữ bản đã qua cổng ký hiệu",
                    {"provider": getattr(self, "last_provider", None) or ""},
                )
                out = _gated
        # Ban dich offline luu RIENG khoa "argos": khi Google mo
        # lai, lan dich sau dung ban online (chat luong cao hon) thay vi
        # tra mai ban offline tu cache cua provider chinh.
        _put_provider = _provider
        if getattr(self, "last_provider", None) == "argos":
            self._mark_offline()
            if _provider != "argos":
                _put_provider = "argos"
        if _flagged or _qa_problems is not None:
            # Doan "cần kiểm tra" KHONG luu TM: luu roi lan sau trung cache se
            # mat co (cho qua im lang); khong luu -> lan sau dich lai qua cong.
            # FIXC5 §18-L5a: ban dich offline THO cung vay - KHONG vao TM vinh
            # vien (phien khac trung TM se tra ban tho nhu ban offline sach,
            # mat co vang). Trong phien nay cong tu choi da nho (refusal memo
            # cua offline_mt) nen dich lai nhanh, khong chay lai mo hinh.
            self.stats["translated"] += 1
            if _put_provider != "argos":
                self._flag_memo_put(para, out, src, dst, specialty, glossary, _mg, _provider, _rv0, _tfa)
            # 1.6.9.0: ban co co vang cung nho cho doan trung sau dung lai
            # (co vang phat lai y het) thay vi gui Google lai cung 1 doan.
            self._dup_remember(
                para, out, src, dst, specialty, glossary, _mg, _provider,
                offline=(_put_provider == "argos"),
                term=(list(self.last_term_flag)
                      if getattr(self, "term_flag_count", 0) > _tfa
                      and getattr(self, "last_term_flag", None) else None),
                review=((((self.review_flags[-1].get("why") or REVIEW_MARK)
                          if getattr(self, "review_count", 0) > _rv0
                          and getattr(self, "review_flags", None)
                          else REVIEW_MARK), _provider or "")
                        if self.last_needs_review else None))
            return out
        self.tm.put(para, out, src, dst, specialty, glossary, _mg, _put_provider)
        if _put_provider != "argos":
            self._ctx_remember(para, out, src, dst, self._ctx_cfg(specialty, glossary, _mg, _provider))
        self._dup_remember(para, out, src, dst, specialty, glossary, _mg,
                           _provider, offline=(_put_provider == "argos"))
        self.stats["translated"] += 1
        return out

    # ---- FIXEYE-4 (ROOTCAUSE RC2): ban dich LUOT 1 (ca trang, du ngu canh) duoc dung lai o luot XUAT ----
    # Luot xuat PDF doc/OCR lai va tach doan theo quy tac khac -> truoc day chi dung lai khi chu
    # GIONG HET tung byte (TM), con lai gui Google LAN 2 tung khuc ngan mat ngu canh (G2 "5. DỰ PHÒNG"
    # -> "BACKUP", luot 1 da dich dung "PREVENTION"). Nay: nho ban dich online da qua kiem tra theo
    # khoa CHUAN HOA (khoang trang, gach noi mem, dau gach, ngat dong) va theo TUNG CAU (khi so cau goc
    # = so cau dich va so lieu moi cap cau khop) -> khuc o luot xuat trung (ca doan hoac tron cau) lay lai
    # ban luot 1, KHONG gui Google. Khong trung -> dich nhu cu (khong bao gio te hon truoc).
    _CTX_SENT = re.compile(r"(?<=[.!?;])\s+(?=[\"“(\[]?[A-ZÀ-Ỹ0-9])")

    @staticmethod
    def _ctx_norm(t):
        t = unicodedata.normalize("NFC", str(t or "")).replace("\u00ad", "")
        t = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2212]", "-", t)
        t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
        t = re.sub(r"(\w)-\s+(?=[a-zà-ỹ])", r"\1", t)  # "polypep- tide" -> "polypeptide"
        return " ".join(t.split())

    @staticmethod
    def _ctx_cfg(specialty, glossary, medical_glossary, provider):
        """PREP-6 (1.6.8): bo nho ngu canh trong phien PHAI theo cau hinh dich (chuyen nganh, tu dien cua
        nguoi dung, tu dien y khoa, provider) nhu TM - truoc day khoa chi (dich, chu) nen doi tu dien / chuyen
        nganh roi dich lai trong CUNG phien van ra ban cu, bo qua tu dien moi (test_audit_fixes bat duoc)."""
        try:
            return _hash("", "", "", specialty, glossary, medical_glossary, provider)
        except Exception:  # noqa: BLE001
            return repr((specialty, sorted((glossary or {}).items()), medical_glossary, provider))

    def _ctx_remember(self, para, out, src, dst, cfg=""):
        try:
            mem = self.__dict__.setdefault("_ctx_mem", {})
            if len(mem) > 20000:
                mem.clear()
            # AUDIT 1.6.8.4: khoa ctx PHAI co ngon ngu nguon - "Gift" (Duc=chat
            # doc / Anh=qua), "pain" (Phap=banh mi / Anh=dau) cung dst+cfg ma
            # khac src -> dung lai ban dich sach truoc la sai im lang, lai ben
            # tren o. src rong (duong cu) giu khoa cu.
            key = (str(src or "") + "\x00" + str(dst or "") + "\x00" + str(cfg or ""),
                   self._ctx_norm(para))
            if len(key[1]) < 2 or not str(out or "").strip():
                return
            mem[key] = out
            _db_pairs = [(key[1], out)]  # AUDIT 1.6.8.4: ghi ben xuong o
            so = self._CTX_SENT.split(key[1])
            st = self._CTX_SENT.split(" ".join(str(out).split()))
            if 2 <= len(so) == len(st):
                pairs = list(zip(so, st))
                if all(sorted(re.findall(r"\d+", a)) == sorted(re.findall(r"\d+", b)) for a, b in pairs):
                    sm = self.__dict__.setdefault("_ctx_sent_mem", {})
                    for a, b in pairs:
                        if len(a.split()) >= 3:
                            sm.setdefault((key[0], a), b)
                            _db_pairs.append((a, b))
            try:
                self.tm.ctx_put_many(key[0], _db_pairs)
            except Exception:
                pass
        except Exception as _sd_e:  # noqa: BLE001 - chi la bo nho phu
            _sd_note("translator._ctx_remember", _sd_e)

    def _ctx_lookup(self, para, dst, cfg="", src=""):
        try:
            mem = self.__dict__.setdefault("_ctx_mem", {})
            n = self._ctx_norm(para)
            d = str(src or "") + "\x00" + str(dst or "") + "\x00" + str(cfg or "")
            hit = mem.get((d, n))
            if hit is None:
                # AUDIT 1.6.8.4: phien moi (mo lai app) -> tra ban ben tren o.
                try:
                    hit = self.tm.ctx_get(d, n)
                except Exception:
                    hit = None
                if hit is not None:
                    mem[(d, n)] = hit
            if hit is None:
                sm = self.__dict__.setdefault("_ctx_sent_mem", {})
                parts = self._CTX_SENT.split(n)
                outs = []
                for x in parts:
                    v = sm.get((d, x))
                    if v is None:
                        try:
                            v = self.tm.ctx_get(d, x)
                        except Exception:
                            v = None
                        if v is not None:
                            sm[(d, x)] = v
                    outs.append(v)
                if parts and all(outs) and len(n.split()) >= 3:
                    hit = " ".join(outs)
            if hit is not None and self._symbol_bad(para, hit):
                return None
            if hit is not None:
                self.stats["ctx_reuse"] = self.stats.get("ctx_reuse", 0) + 1
            return hit
        except Exception:  # noqa: BLE001
            return None

    def _gloss_dict_for(self, dst):
        """Tu dien ap cho doan vua _protect_para: tu dien chuyen nganh
        tich hop (Anh->Viet) CHI khi dich sang tieng Viet; tu dien rieng
        cua user luon ap (user tu dinh nghia ban dich)."""
        ctx = getattr(self, "_gloss_ctx", None)
        _vien = None
        try:  # FIXEYE F4: thuat ngu y khoa Viet -> Anh de nham (ai kiem / ai toan)
            from .vi_protect import VI_EN_MEDICAL, is_vi_source

            if str(dst or "").lower().startswith("en") and is_vi_source(getattr(self, "_gloss_src", None), ""):
                _vien = VI_EN_MEDICAL
        except Exception:  # noqa: BLE001
            _vien = None
        if not ctx and not _vien:
            return None, False
        builtin, user_g, type_n = ctx or ({}, {}, False)
        g = {}
        if str(dst or "").lower().startswith("vi"):
            g.update(builtin)
        if _vien:
            g.update(_vien)
        g.update(user_g)
        return (g or None), (type_n and str(dst or "").lower().startswith("vi"))

    def _enforce_glossary(self, para, slotted, slots, slot_open, out, src, dst):
        """Bao dam thuat ngu tu dien co trong ban dich ONLINE.

        1) Ban dich (tu ban goc thuan) da chua dung moi thuat ngu -> giu.
        2) Thieu thuat ngu -> dich lai 1 lan (khong dung offline) voi CAC
           thuat ngu che bang placeholder, khoi phuc dung tu dien, kiem tra
           lai (so/lieu/placeholder + du thuat ngu) -> dung ban nay.
        3) Lan dich lai loi / van thieu -> GIU ban dich (1) (da qua kiem
           tra so/lieu, cau tron tieng) va ghi nhan, khong bao gio lam doan
           that bai vi tu dien."""
        g, type_n = self._gloss_dict_for(dst)
        if not g:
            return out
        hits = _gloss_find(slotted, g, type_n)
        if not hits:
            return out
        gstrict = self._gloss_strict(dst)
        missing = [h for h in hits if not _gloss_present_for(out, h[3], dst) and _gloss_enforceable(h[2], gstrict)]
        if not missing:
            self.stats["glossary_ok"] = self.stats.get("glossary_ok", 0) + 1
            return out
        # FIXEYE-4: CHI che thuat ngu THIEU (truoc day che MOI thuat ngu trong doan -> 52 placeholder/
        # request, cau vo trat tu); thuat ngu da dung giu nguyen chu goc cho Google dich trong ngu canh.
        masked, gslots = _gloss_mask(slotted, missing, slots, slot_open)
        prev_excl = getattr(self, "_exclude_providers", None)
        prev_skip = getattr(self, "_skip_argos", False)
        first_provider = getattr(self, "last_provider", None)
        self._exclude_providers = set(prev_excl or ()) | {"argos"}
        self._skip_argos = True
        self._last_from_prefetch = False
        try:
            try:
                time.sleep(self._inter_request_delay(first_provider))
            except Exception as _sd_e:
                _sd_note("translator._enforce_glossary", _sd_e)
            raw2 = self.translate_raw(masked, src, dst)
        except Exception as e:  # noqa: BLE001 - tu dien khong bao gio lam hong doan
            self.last_provider = first_provider
            self._note_glossary_miss(missing, f"dịch lại lỗi: {type(e).__name__}")
            return out
        finally:
            self._exclude_providers = prev_excl
            self._skip_argos = prev_skip
        try:
            for key in gslots:
                if raw2.count(key) > masked.count(key):
                    raise RuntimeError("nhân đôi placeholder thuật ngữ")
            out2 = restore_protected_text(_gloss_restore(raw2, gslots), slots)
            # Ban goc bat dau bang chu thuong (o bang, muc liet ke, manh cau)
            # -> khong tu viet hoa chu dau thuat ngu o dau ban dich.
            _p0 = (para or "").lstrip()[:1]
            _o = out2.lstrip()
            if _p0.isalpha() and _p0.islower() and _o[:1].isupper() and not _o[:2].isupper():
                _i = len(out2) - len(_o)
                out2 = out2[:_i] + _o[:1].lower() + _o[1:]
            self._validate_translation(para, masked, raw2, out2, slots, slot_open)
            still = [h for h in missing if not _gloss_present_for(out2, h[3], dst)]
            if still:
                raise RuntimeError("dịch vụ bỏ placeholder thuật ngữ")
        except Exception as e:  # noqa: BLE001
            self.last_provider = first_provider
            self._note_glossary_miss(missing, str(e)[:80])
            self._term_flag(missing, gstrict)
            return out
        self.stats["glossary_enforced"] = self.stats.get("glossary_enforced", 0) + 1
        log_event(
            "INFO",
            "E-GLOSS-01",
            "Ap thuat ngu tu dien sau khi dich (dich lai voi placeholder)",
            {"provider": getattr(self, "last_provider", None) or "", "terms": len(missing)},
        )
        return out2

    def _gloss_strict(self, dst):
        """Tap thuat ngu CHAT (dich lai + to vang khi thieu): tu dien y khoa chat (Anh -> Viet),
        moi thuat ngu Viet -> Anh (VI_EN_MEDICAL) va tu dien rieng cua nguoi dung."""
        st = set()
        try:
            from .medical import MEDICAL_STRICT

            if str(dst or "").lower().startswith("vi"):
                st |= {k.lower() for k in MEDICAL_STRICT}
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator._gloss_strict", _sd_e)
        ctx = getattr(self, "_gloss_ctx", None)
        if ctx:
            st |= {str(k).lower() for k in (ctx[1] or {})}
        try:
            from .vi_protect import VI_EN_MEDICAL

            if str(dst or "").lower().startswith("en"):
                st |= {k.lower() for k in VI_EN_MEDICAL}
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator._gloss_strict", _sd_e)
        return st

    # PREP-8 lean 1 ("xuat dung lai ban dich da co"): doan online bi gan co (thuat ngu chat sai / lech ky hieu)
    # KHONG vao TM (de lan sau khong mat co) -> truoc day XUAT LAI cung file gui lai Google moi doan do (do VM
    # tren G1 p8: 64/84 luot). Nay nho TRONG PHIEN (bo nho, khong ghi dia): ban dich + co; trung -> tra lai ban
    # dich VA dat lai DUNG co (term_flag_count/last_term_flag, review_count/review_flags qua _mark_review) ->
    # lop tren to vang y nhu lan dau. Tat: cai dat "export_reuse_flagged" = False.
    _FLAG_MEMO_MAX = 5000

    # -- 1.6.9.0 Lane A: doan trung lap dich 1 lan ----------------------
    def _dup_key(self, para, src, dst, specialty, glossary, mg, provider):
        from .core1690_a import dup_key
        # Provider khong vao khoa: ban Google dung lai o moi duong online;
        # ban offline phan biet bang co offline trong gia tri nho (de con
        # nang cap online khi mang tro lai, khong khoa cung ban offline).
        return dup_key(para, src, dst, specialty, glossary, mg, "")

    def _dup_remember(self, para, out, src, dst, specialty, glossary, mg,
                      provider, offline=False, term=None, review=None):
        try:
            if not str(out or "").strip() or not str(para or "").strip():
                return
            memo = self.__dict__.setdefault("_dup_memo", {})
            if len(memo) > 30000:
                memo.clear()
            key = self._dup_key(para, src, dst, specialty, glossary, mg,
                                provider)
            old = memo.get(key)
            # Ban online thang ban offline da nho (nang cap xong thi cac
            # cho trung sau dung ban online, khong quay lai ban offline).
            if old is not None and not old.get("offline") and offline:
                return
            memo[key] = {"out": out, "offline": bool(offline),
                         "term": list(term) if term else None,
                         "review": review,
                         "provider": provider or ""}
        except Exception as _sd_e:  # noqa: BLE001 - chi la toi uu
            _sd_note("translator._dup_remember", _sd_e)

    def _dup_lookup(self, para, src, dst, specialty, glossary, mg,
                    provider):
        """Ban dich da co cua doan giong het (chi khac hinh thuc phan
        doan) trong phien nay, hoac None. Ban sua tay da duoc tra TRUOC
        o _translate_paragraph_core nen sua tay luon thang ban dung lai.
        Ban offline chi dung lai khi van offline/cache-only; online
        dung duoc thi de duong thuong nang cap len Google nhu cu."""
        try:
            memo = self.__dict__.get("_dup_memo") or {}
            hit = memo.get(self._dup_key(para, src, dst, specialty,
                                         glossary, mg, provider))
            if hit is None:
                return None
            if hit.get("offline") and provider != "argos" \
                    and not self.settings.get("offline_only") \
                    and not self._tl_depth("_cache_only_depth") \
                    and self._online_possible():
                return None  # cho nang cap online nhu cu
            if self._symbol_bad(para, hit["out"]):
                return None
            if hit.get("term"):
                self.term_flag_count = \
                    getattr(self, "term_flag_count", 0) + 1
                self.last_term_flag = list(hit["term"])
            if hit.get("review"):
                why, prov = hit["review"]
                self._mark_review([why] if why else [], prov)
            if hit.get("offline"):
                self._mark_offline()
            self.last_dup_reuse = True
            self.dup_saved_calls = getattr(self, "dup_saved_calls", 0) + 1
            self.dup_saved_chars = getattr(self, "dup_saved_chars", 0) \
                + len(str(para or ""))
            self.stats["dup_reuse"] = self.stats.get("dup_reuse", 0) + 1
            self.stats["cache_hit"] += 1
            return hit["out"]
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator._dup_lookup", _sd_e)
            return None

    def _dup_has(self, para, src, dst, specialty, glossary, mg, provider):
        try:
            memo = self.__dict__.get("_dup_memo") or {}
            hit = memo.get(self._dup_key(para, src, dst, specialty,
                                         glossary, mg, provider))
            if hit is None:
                return False
            if hit.get("offline") and provider != "argos" \
                    and not self.settings.get("offline_only") \
                    and self._online_possible():
                return False
            return True
        except Exception:  # noqa: BLE001
            return False

    def _flag_memo_key(self, para, src, dst, specialty, glossary, mg, provider):
        return _hash(para, src, dst, specialty, glossary, mg, provider)

    def _flag_memo_put(self, para, out, src, dst, specialty, glossary, mg, provider, rv0, tf0):
        try:
            if not self.settings.get("export_reuse_flagged", True):
                return
            memo = self.__dict__.setdefault("_flag_memo", {})
            term = list(getattr(self, "last_term_flag", None) or []) if getattr(self, "term_flag_count", 0) > tf0 else None
            rev = None
            if getattr(self, "review_count", 0) > rv0 and getattr(self, "review_flags", None):
                rev = (self.review_flags[-1].get("why", ""), self.review_flags[-1].get("provider", ""))
            if term is None and rev is None:
                # Lane A 15/12 (gate Roitt): doan DA gan co (ham nay chi goi khi
                # _flagged) ma khong co thuat ngu/review counter nao ghi lai ->
                # truoc day khong luu gi, xuat/resume sau gui Google lai doan do.
                # Luu co chung de dung lai + to vang y nhu lan dau.
                rev = (REVIEW_MARK, provider or "")
            if len(memo) >= self._FLAG_MEMO_MAX:
                memo.pop(next(iter(memo)))
            _fk = self._flag_memo_key(para, src, dst, specialty, glossary, mg, provider)
            memo[_fk] = (out, term, rev)
            try:
                self.tm.flag_put(_fk, out, term, rev)  # AUDIT 1.6.8.4: ben qua tat/mo app, giu co vang
            except Exception:
                pass
        except Exception as _sd_e:  # noqa: BLE001 - chi la toi uu, khong bao gio lam hong doan
            _sd_note("translator._flag_memo_put", _sd_e)

    def _flag_memo_has(self, para, src, dst, specialty, glossary, mg, provider):
        if not self._tl_depth("_reuse_depth") or not self.settings.get("export_reuse_flagged", True):
            return False
        memo = self.__dict__.get("_flag_memo") or {}
        _fk = self._flag_memo_key(para, src, dst, specialty, glossary, mg, provider)
        if _fk in memo:
            return True
        try:
            return self.tm.flag_get(_fk) is not None  # AUDIT 1.6.8.4: ban ben tren o
        except Exception:
            return False

    def _tl_depth(self, name):
        """NB-6 (dem 14/12): co cache_only/reuse_flagged la cua RIENG
        luong dang xuat file. Truoc day co toan cuc: bam "Xuất file đã
        dịch" trong luc luong nang cap offline dang dich -> doan cua
        luong nang cap bi giu goc im lang (tuong chua co ban dich)."""
        tl = self.__dict__.setdefault("_depth_tls", _threading_mod.local())
        return int(getattr(tl, name, 0) or 0)

    def _tl_add(self, name, delta):
        tl = self.__dict__.setdefault("_depth_tls", _threading_mod.local())
        setattr(tl, name, max(0, int(getattr(tl, name, 0) or 0) + delta))

    class _ReuseFlagged:
        def __init__(self, tr):
            self.tr = tr

        def __enter__(self):
            self.tr._tl_add("_reuse_depth", 1)
            return self.tr

        def __exit__(self, *exc):
            self.tr._tl_add("_reuse_depth", -1)
            return False

    class _CacheOnly:
        def __init__(self, tr):
            self.tr = tr

        def __enter__(self):
            self.tr._tl_add("_cache_only_depth", 1)
            return self.tr

        def __exit__(self, *exc):
            self.tr._tl_add("_cache_only_depth", -1)
            return False

    def cache_only(self):
        """D1: trong buoc xuat phan da dich, chi tra ban dich da co trong TM/
        memo; doan chua dich giu nguyen + vang, khong goi dich vu nao."""
        return Translator._CacheOnly(self)

    def reuse_flagged(self):
        """lean 1 (PREP-8): CHI trong buoc XUAT FILE (gui._run_layout_export) moi dung lai doan co co da dich trong
        phien. Ngoai buoc xuat (dot dich, 'Dich lai', tu thu lai doan loi) doan co co VAN dich lai qua Google
        (realfix_f B11: lan sau co the ra ban dung, khong tra cache mat co)."""
        return Translator._ReuseFlagged(self)

    def _flag_memo_get(self, para, src, dst, specialty, glossary, mg, provider):
        try:
            if not self.settings.get("export_reuse_flagged", True):
                return None
            if not self._tl_depth("_reuse_depth"):
                return None
            memo = self.__dict__.setdefault("_flag_memo", {})
            _fk = self._flag_memo_key(para, src, dst, specialty, glossary, mg, provider)
            hit = memo.get(_fk)
            if hit is None:
                try:
                    hit = self.tm.flag_get(_fk)  # AUDIT 1.6.8.4: phien moi tra o, co vang dat lai y cu
                except Exception:
                    hit = None
                if hit is not None:
                    memo[_fk] = hit
            if hit is None:
                return None
            out, term, rev = hit
            if term is not None:
                self.term_flag_count = getattr(self, "term_flag_count", 0) + 1
                self.last_term_flag = list(term)
            if rev is not None:
                self._mark_review([rev[0]] if rev[0] else [], rev[1])
            self.stats["flag_memo_hit"] = self.stats.get("flag_memo_hit", 0) + 1
            self.stats["cache_hit"] += 1
            return out
        except Exception as _sd_e:  # noqa: BLE001
            _sd_note("translator._flag_memo_get", _sd_e)
            return None

    def _term_flag(self, missing, gstrict):
        """FIXEYE-4: thuat ngu CHAT van thieu sau khi dich lai -> dem term_flag_count; lop tren (PDF /
        Office) TO VANG doan do (Google dich sai thuat ngu, khong sua duoc chac chan)."""
        bad = [h for h in missing if " ".join(str(h[2]).lower().split()) in gstrict]
        if bad:
            self.term_flag_count = getattr(self, "term_flag_count", 0) + 1
            self.last_term_flag = [h[2] for h in bad]

    def _note_glossary_miss(self, missing, why):
        self.stats["glossary_unenforced"] = self.stats.get("glossary_unenforced", 0) + 1
        log_event(
            "WARNING",
            "E-GLOSS-01",
            "Khong ap duoc thuat ngu tu dien, giu ban dich tu ban goc thuan",
            {"terms": len(missing), "why": why},
        )

    @staticmethod
    def _symbol_bad(para, out):
        """True khi ban dich lech ky hieu y khoa so voi ban goc (n6 D6)."""
        from .offline_quality import symbol_problems

        return bool(symbol_problems(para, out))

    def _mark_review(self, problems, provider):
        """Gan co "cần kiểm tra" cho doan vua dich (KHONG bo doan, KHONG im
        lang): log WARNING (khong ghi noi dung tai lieu - C-1), dem
        review_count / review_flags cho bao cao + bang QA (to vang)."""
        self.last_needs_review = True
        self.review_count = getattr(self, "review_count", 0) + 1
        self.stats["symbol_review"] = self.stats.get("symbol_review", 0) + 1
        flags = getattr(self, "review_flags", None)
        if flags is None:
            flags = self.review_flags = []
        flags.append({"code": "E-NUM-01", "mark": REVIEW_MARK, "provider": provider or "",
                      "why": "; ".join(problems)[:120]})
        del flags[:-200]
        log_event(
            "WARNING",
            "E-NUM-01",
            f"Bản dịch online lệch ký hiệu, đã giữ bản dịch và gắn cờ '{REVIEW_MARK}'",
            {"provider": provider or "", "why": "; ".join(problems)[:120]},
        )

    def _mark_qa_raw_review(self, problems):
        """FIXC5 §18-L5a: gan co "cần kiểm tra" (E-TR-04) cho doan dich
        bang ban dich offline THO (cong chat luong tu choi). Nhu
        _mark_review nhung ma E-TR-04 + log rieng: lop tren to vang
        khoi nay, dem review_count de bao cao + dang ky nang cap."""
        self.last_needs_review = True
        self.review_count = getattr(self, "review_count", 0) + 1
        flags = getattr(self, "review_flags", None)
        if flags is None:
            flags = self.review_flags = []
        flags.append({"code": "E-TR-04", "mark": REVIEW_MARK, "provider": "argos",
                      "why": "; ".join(problems)[:120]})
        del flags[:-200]
        log_event(
            "WARNING",
            "E-TR-04",
            f"Bản dịch offline chưa đạt kiểm tra chất lượng, đã giữ bản thô và gắn cờ '{REVIEW_MARK}' - Google dịch lại sau",
            {"provider": "argos", "why": "; ".join(problems)[:120]},
        )

    def _validate_qa_raw(self, para, slotted, raw_out, out, slots, slot_open):
        """FIXC5 §18-L5a: kiem tra CAU TRUC ban dich offline tho (chi sot
        placeholder). Loi so/thuat ngu/ky hieu da co trong co E-TR-04 +
        nang cap Google -> KHONG loai ban tho, KHONG thu lai provider
        khac (Google dang bi chan -> doan loi). Chi sot placeholder
        "__SD…__" la rac nhin thay duoc in ra file -> raise de doan loi
        nhu cu (giu goc + to vang)."""
        try:
            self._validate_translation(para, slotted, raw_out, out, slots, slot_open)
        except RuntimeError as _bad:
            if "E-PLACE-01" in str(_bad):
                raise
            log_event(
                "WARNING",
                "E-TR-04",
                "Bản dịch offline thô không qua kiểm tra số/ký hiệu - giữ bản thô, tô vàng 'Cần soát'",
                {"provider": "argos"},
            )

    def _online_symbol_gate(self, para, slotted, slots, slot_open, out, src, dst):
        """realfix F - cong ky hieu cho ban dich ONLINE. Tra (out, flagged).

        Khop -> giu nguyen. Lech -> (i) dich lai RIENG doan nay 1 lan, cung
        dich vu, request moi (bo ban lay truoc ca trang), khong offline;
        (ii) van lech -> giu ban dich, chen lai ky hieu neu vi tri chac chan
        (restore_missing_symbol), con lai gan co "cần kiểm tra". Khong bao
        gio raise vi ky hieu (Google chua do duoc tu VM -> khong chan cung)."""
        provider = getattr(self, "last_provider", None)
        if not provider or provider == "argos":
            return out, False
        from .offline_quality import symbol_problems

        probs = symbol_problems(para, out)
        if not probs:
            return out, False
        self.stats["symbol_mismatch"] = self.stats.get("symbol_mismatch", 0) + 1
        log_event(
            "WARNING",
            "E-NUM-01",
            "Bản dịch online lệch ký hiệu so với bản gốc - dịch lại riêng đoạn này 1 lần",
            {"provider": provider, "why": "; ".join(probs)[:120]},
        )
        retry = None
        prev_excl = getattr(self, "_exclude_providers", None)
        prev_skip = getattr(self, "_skip_argos", False)
        others = {p for p in self._provider_chain() if p != provider}
        self._exclude_providers = set(prev_excl or ()) | others | {"argos"}
        self._skip_argos = True
        self._last_from_prefetch = False
        self.stats["symbol_retry"] = self.stats.get("symbol_retry", 0) + 1
        try:
            pf = getattr(self, "_google_prefetch", None)
            if pf:
                chunks = set(_split_google_chunks(slotted))
                for k in [k for k in pf if k[0] in chunks and k[2] == dst]:
                    pf.pop(k, None)
            try:
                time.sleep(self._inter_request_delay(provider))
            except Exception as _sd_e:
                _sd_note("translator._online_symbol_gate", _sd_e)
            raw2 = self.translate_raw(slotted, src, dst)
            if getattr(self, "last_provider", None) == provider:
                cand = restore_protected_text(raw2, slots)
                self._validate_translation(para, slotted, raw2, cand, slots, slot_open)
                retry = cand
        except Exception as e:  # noqa: BLE001 - ky hieu khong bao gio lam hong doan
            if type(e).__name__ in ("JobStopped", "OnlineWaitStopped", "_OnlineWaitStopped"):
                raise
            log_event(
                "WARNING",
                "E-NUM-01",
                "Dịch lại riêng đoạn lệch ký hiệu không thành công",
                {"provider": provider, "why": type(e).__name__},
            )
        finally:
            self._exclude_providers = prev_excl
            self._skip_argos = prev_skip
            self.last_provider = provider
        if retry is not None and not symbol_problems(para, retry):
            self.stats["symbol_retry_fixed"] = self.stats.get("symbol_retry_fixed", 0) + 1
            log_event("INFO", "E-NUM-01", "Dịch lại riêng đoạn: ký hiệu đã khớp", {"provider": provider})
            return retry, False
        why = ""
        for cand in (out, retry):
            if cand is None:
                continue
            fixed, why = restore_missing_symbol(para, cand)
            if fixed:
                self.stats["symbol_restored"] = self.stats.get("symbol_restored", 0) + 1
                log_event(
                    "WARNING",
                    "E-NUM-01",
                    "Đã tự chèn lại ký hiệu bị mất (vị trí chắc chắn, neo vào số)",
                    {"provider": provider, "why": "; ".join(probs)[:120]},
                )
                return fixed, False
        self._mark_review(probs + ([why] if why else []), provider)
        return out, True

    def _validate_translation(self, para, slotted, raw_out, out, slots, slot_open):
        """Kiem tra ban dich da khoi phuc truoc khi luu TM (C-3).
        Raise RuntimeError khi phat hien: sot placeholder, nhan doi
        slot (lieu bi nhan doi), mat gia tri bao ve, mat so. Khong
        tra ve ban goc o day - lop tren (pdf_translate tung block)
        giu nguyen ban goc khi gap loi nay. Log chi ghi ma loi chung
        chung, KHONG ghi noi dung tai lieu (C-1)."""
        provider = self._primary_provider()
        # (a) Sot placeholder dung tien to cua doan nay (literal goc
        # dung tien to khac la text thuong, khong phai loi).
        # FIXT-3 (cong PC that 2026-11-30, xuat bo cuc sach Roitt): tien to '__SD'
        # khop ca token CONG THUC '__SDF<n>__' cua pdf_translate (co san trong doan
        # goc, pdf_translate tu khoi phuc + kiem dem) -> moi khoi co cong thuc/ky hieu
        # (o bang, nhan hinh) bi loai nham E-PLACE-01, giu goc + gui le lai. Bo qua
        # token __SDF<n>__ nao CO trong doan goc; token la (khong co trong goc) van loi.
        leftover_re = re.compile(
            r"__" + re.escape(slot_open[2:]) + r"(?!F\s*\d+\s*__)\s*(?:\d+\s*__?|__)?",
            re.IGNORECASE,
        )
        _src_f = set(re.findall(r"(?i)__SDF\s*(\d+)\s*__", para or ""))
        _bad_f = [n for n in re.findall(r"(?i)__SDF\s*(\d+)\s*__", out or "") if n not in _src_f]
        if leftover_re.search(out) or _bad_f:
            log_event(
                "WARNING",
                "E-PLACE-01",
                "Bản dịch còn sót ký tự giữ chỗ",
                {"provider": provider},
            )
            raise RuntimeError("Bản dịch còn sót ký tự giữ chỗ (E-PLACE-01)")
        # (b) Mat so (ke ca so khong duoc bao ve, vd nam, so dem).
        _nl = getattr(self, "_num_langs", None) or (None, None)
        msg = check_numbers(para, out, *_nl)
        if msg:
            # FIXEYE-5 (nhom 1): lech CHI do so viet bang chu ("cùng một loại" -> "the same",
            # "thứ hai" -> "second") - moi chu so cua goc van con -> KHONG loai ca doan; lop tren
            # (pdf_translate/office) tu do lai va TO VANG khoi de xem. Chu so mat -> van loai.
            from .quality import number_words_only

            if number_words_only(para, out, *_nl):
                self.num_word_flag_count = getattr(self, "num_word_flag_count", 0) + 1
                log_event("INFO", "E-NUM-02", "Số viết bằng chữ khác bản dịch - dịch và tô vàng", {"provider": provider})
                msg = ""
        if msg:
            log_event(
                "WARNING",
                "E-NUM-01",
                "Bản dịch thiếu số so với bản gốc",
                {"provider": provider},
            )
            raise RuntimeError(f"{msg} (E-NUM-01)")
        if not slots:
            return
        # (c) Provider nhan doi slot key -> gia tri bi nhan doi.
        for key in slots:
            if raw_out.count(key) > slotted.count(key):
                log_event(
                    "WARNING",
                    "E-PLACE-01",
                    "Bản dịch nhân đôi ký tự giữ chỗ",
                    {"provider": provider},
                )
                raise RuntimeError("Bản dịch nhân đôi ký tự giữ chỗ (E-PLACE-01)")
        # (d) Mat hoac thua gia tri bao ve (slot bi bo/nhan doi): dem
        # theo ranh gioi tu de 'OR' khong dem nham trong 'WORD'.
        for key, value in slots.items():
            if not _protected_count_ok(para, out, value):
                log_event(
                    "WARNING",
                    "E-PLACE-01",
                    "Bản dịch mất/thừa giá trị bảo vệ",
                    {"provider": provider},
                )
                raise RuntimeError("Bản dịch mất giá trị bảo vệ (E-PLACE-01)")

    # ------------------------------------------------------------------ FIXT
    # Cong PC that 2026-11-30 (Google that, sach Roitt): 1 gia tri bao ve / 1 so
    # lech trong ban dich -> _validate_translation loai CA doan -> ca doan giu goc.
    # Luat user 21:46-21:57 (don vi nho nhat): chi giu goc + to vang DUNG cau loi,
    # cac cau khac dich binh thuong. Cach lam: chia doi doan theo ranh gioi cau,
    # dich lai tung nua (TM luu nua dung -> lan sau khong gui lai), toi cau don.
    # Tran request Google THEM cho moi lan dich 1 trang/khoi (translate_text) khi
    # chia nho doan bi loai: 1 lo gom moi cau (1 request) + it request le.
    SPLIT_EXTRA_REQUESTS = 3

    @staticmethod
    def _is_content_reject(exc):
        """True = ban dich BI KIEM TRA LOAI (mat so / mat gia tri bao ve) - KHONG
        phai loi mang. Gui lai y het se ra y het -> khong tu thu lai."""
        if type(exc) is not RuntimeError:
            return False
        s = str(exc)
        return "(E-NUM-01)" in s or "(E-PLACE-01)" in s

    @staticmethod
    def reject_code(exc):
        s = str(exc or "")
        return "E-NUM-01" if "(E-NUM-01)" in s else "E-PLACE-01"

    def _split_allowed(self):
        try:
            if config.translate_mode_of(self.settings) == "offline_only":
                return False
            return self._primary_provider() != "argos"
        except Exception:  # noqa: BLE001
            return False

    def _translate_rejected_split(self, para, src, dst, glossary, specialty, first_exc):
        """Doan bi kiem tra loai -> tach CAU, gui CA lo cau trong 1 request (gop lo
        Google), kiem tra TUNG cau; cau van loai / het tran -> giu goc.
        Tra (ban_dich, [(cau_giu_goc, ma_loi)]). Loi mang / xac minh -> raise."""
        pieces = _split_sentences_keep(para)
        code0 = self.reject_code(first_exc)
        if len(pieces) <= 1:
            # Lane A 15/12: cau don bi loai cung luu ben (giu goc + co) de
            # ghi/xuat/resume sau khong gui lai cung cau ay len Google.
            try:
                _para_n = normalise_number_abbreviation(para)
                _src_r = self._resolve_src(_para_n, src, dst)
                _mg_r = self.settings.get("medical_glossary", False)
                _prov_r = self._primary_provider()
                if _prov_r != "argos" and self.settings.get("export_reuse_flagged", True):
                    _fk = self._flag_memo_key(_para_n, _src_r, dst, specialty,
                                              glossary, _mg_r, _prov_r)
                    _rev = (f"{code0}: cau giu goc khi tach doan bi loai", _prov_r)
                    self.__dict__.setdefault("_flag_memo", {})[_fk] = (para, None, _rev)
                    self.tm.flag_put(_fk, para, None, _rev)
            except Exception as _sd_e:  # noqa: BLE001
                _sd_note("translator._translate_rejected_split.store1", _sd_e)
            return para, [(para, code0)]
        budget = self._split_budget_page
        kept = []
        outs = []
        # Lay truoc CA lo cau (1 request neu vua 5000 byte), tru vao tran.
        if budget[0] > 0:
            b = self._google_batcher
            r0 = b.stats["requests"] if b is not None else 0
            try:
                self.prefetch_google([c for c, _s in pieces], src, dst, glossary, specialty)
            except Exception as _sd_e:  # noqa: BLE001 - lay truoc chi la toi uu
                _sd_note("translator._translate_rejected_split", _sd_e)
            b = self._google_batcher
            used = (b.stats["requests"] if b is not None else 0) - r0
            budget[0] -= max(0, used)
        old = getattr(self, "_split_budget", None)
        self._split_budget = budget
        try:
            for c, sep in pieces:
                if not c.strip() or not re.search(r"[^\W\d_]", c):
                    outs.append(c + sep)
                    continue
                try:
                    outs.append(self.translate_paragraph(c, src, dst, glossary, specialty) + sep)
                except SplitBudgetExhausted:
                    kept.append((c, code0))
                    outs.append(c + sep)
                except RuntimeError as e:
                    if not self._is_content_reject(e):
                        raise
                    kept.append((c, self.reject_code(e)))
                    outs.append(c + sep)
        finally:
            self._split_budget = old
            # cau lay truoc ma khong dung (het tran) -> bo, khong de lai cho trang sau
        _joined = "".join(outs)
        # Lane A 15/12 (gate Roitt resume pha ghi goi lai Google + CAPTCHA):
        # ban dich ghep tu cac cau PHAI luu ben duoi khoa CUA DOAN NGUYEN, cung
        # khoa tra cuu cua translate_paragraph (src da chot + chuan hoa "no.").
        # Truoc day chi tung cau duoc luu -> lan ghi/xuat/resume sau tra doan
        # nguyen truot, gui Google lai ca doan (roi bi loai + tach lai y het).
        # Khong con cau giu goc -> ban sach vao TM; con cau giu goc -> flag memo
        # ben (dung lai o pham vi xuat + dat lai co vang, khong gui lai).
        try:
            _para_n = normalise_number_abbreviation(para)
            _src_r = self._resolve_src(_para_n, src, dst)
            _mg_r = self.settings.get("medical_glossary", False)
            _prov_r = self._primary_provider()
            if _prov_r != "argos":
                if not kept:
                    self.tm.put(_para_n, _joined, _src_r, dst, specialty,
                                glossary, _mg_r, _prov_r)
                    self._ctx_remember(_para_n, _joined, _src_r, dst,
                                       self._ctx_cfg(specialty, glossary, _mg_r, _prov_r))
                elif self.settings.get("export_reuse_flagged", True):
                    _fk = self._flag_memo_key(_para_n, _src_r, dst, specialty,
                                              glossary, _mg_r, _prov_r)
                    _rev = (f"{code0}: cau giu goc khi tach doan bi loai", _prov_r)
                    memo = self.__dict__.setdefault("_flag_memo", {})
                    memo[_fk] = (_joined, None, _rev)
                    self.tm.flag_put(_fk, _joined, None, _rev)
        except Exception as _sd_e:  # noqa: BLE001 - luu ben loi khong hong ban dich
            _sd_note("translator._translate_rejected_split.store", _sd_e)
        log_event(
            "WARNING",
            "E-TR-02",
            "Đoạn bị loại vì số/giá trị bảo vệ lệch - đã tách câu, chỉ giữ gốc câu lỗi",
            {"pieces": len(pieces), "kept": len(kept), "budget_left": budget[0]},
        )
        return _joined, kept

    def _office_slow_rest_check(self, chars):
        """Nghi nhip cham trong file Office: du 70.000 ky tu (~20 trang)
        ke tu lan nghi truoc thi nghi 4 phut, Dung/Tam dung cat nghi.
        Chi khi GUI bat office_slow_rest va nhip cham dang bat."""
        if not getattr(self, "office_slow_rest", False):
            return False
        try:
            from . import slow_pace as _sp

            if not _sp.enabled(self.settings):
                return False
            self._office_rest_chars += int(chars or 0)
            if self._office_rest_chars < 70000:
                return False
            self._office_rest_chars = 0
            ctl = getattr(self, "_office_rest_ctl", None) or _sp.RestController()
            self._office_rest_ctl = ctl
            return ctl.rest_now(
                should_stop=self.should_stop,
                notify=getattr(self, "slow_rest_notify", None))
        except Exception:  # noqa: BLE001 - nghi loi khong hong dot
            return False

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        """Dich toan bo van ban: tach doan -> dich tung doan (giu ngu canh)."""
        self._office_slow_rest_check(len(text or ""))
        if src == "auto":
            # Doan ngon ngu 1 lan tu doan dai nhat, dung cho ca sach:
            # tranh tinh trang
            # Google doan sai tung doan rieng le.
            paragraphs0 = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
            detected = _detect_doc_language(paragraphs0)
            if detected:
                src = detected
        # FIXJ-P (AUDIT M-1): ngon ngu goc THAT da dung (sau nhan dien) -> GUI ghi vao
        # trang de the cho bo offline / tai xong tu dich tiep dung cap (vd en→vi).
        self.last_src_lang = src
        paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        results = []
        # fix44: failover TUNG DOAN - 1 doan loi khong duoc lam ca trang 0%
        # (do that: bia sach, doan dau loi -> ca trang E-NET-03). Doan loi
        # giu ban goc TAM THOI + dem trung thuc (last_failed_paragraphs /
        # last_failed_chars) de lop tren bao cao + tu dich lai. Moi doan deu
        # loi -> raise loi dau tien nhu cu (GUI tam dung/xac minh/tu thu lai).
        self.last_failed_paragraphs = 0
        self.last_failed_chars = 0
        self.last_failure = None
        # FIXT: cau/doan GIU GOC vi bi kiem tra loai (so/gia tri bao ve lech) -
        # KHONG phai loi mang: lop tren bao ro ly do + to vang, KHONG tu gui lai.
        self.last_rejected_units = 0
        self.last_rejected_chars = 0
        self.last_rejected_items = []
        self.last_rejection = None
        self.last_rejected_text = None
        self._split_budget_page = [self.SPLIT_EXTRA_REQUESTS]
        n_whole_rejected = 0
        kept_spans = {}
        n_tried = 0
        deferred = False
        vurl = None
        if len(paragraphs) > 1:
            # FIXT addendum A: trang co nhieu doan (lop chu PDF tach theo khoi) ->
            # GOP LO Google ca trang (<= 5000 byte / request, nhu ban xuat bo cuc)
            # truoc khi dich tung doan - so request / trang KHONG tang vi tach doan.
            try:
                self.prefetch_google([p for p in paragraphs
                                      if (p, src, dst, specialty) not in self._reject_memo],
                                     src, dst, glossary, specialty)
            except Exception as _e:  # noqa: BLE001 - chi la toi uu
                log_event("INFO", "E-TR-01", f"Lay truoc ca trang loi - dich tung doan: {type(_e).__name__}")
        for i, para in enumerate(paragraphs):
            _ue = self.user_edit_lookup(para, dst)
            if _ue is not None:
                # Ban sua tay nguyen van; khong qua mo rong viet tat/hau xu ly.
                self.last_user_edit = True
                self.user_edit_count = getattr(self, "user_edit_count", 0) + 1
                results.append(_ue.get("edited_trans") or "")
                if progress:
                    progress(i + 1, len(paragraphs))
                continue
            if self.is_no_translate(para):
                self.last_no_translate = True
                results.append(para)
                if progress:
                    progress(i + 1, len(paragraphs))
                continue
            # Doan chi co so / ky hieu: khong gui dich (tranh 0.62 -> 0,62)
            if not re.search(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", para):
                results.append(para)
            elif deferred:
                results.append(para)
                self.last_failed_paragraphs += 1
                self.last_failed_chars += len(para)
            else:
                n_tried += 1
                if _is_person_name_list(para.strip()):
                    # Ten nguoi: giu nguyen = da dich dung (khong goi dich vu,
                    # khong de bo kiem offline loai nham "chu chua dich").
                    results.append(para)
                    if progress:
                        progress(i + 1, len(paragraphs))
                    continue
                try:
                    _memo = self._reject_memo.get((para, src, dst, specialty))
                    if _memo is not None and self._split_allowed():
                        raise _memo[2]  # FIXT: da bi loai trong dot nay -> KHONG gui lai
                    results.append(self.translate_paragraph(para, src, dst, glossary, specialty))
                except (
                    AllProvidersBlocked,
                    GoogleVerificationNeeded,
                    VerificationDeferredError,
                ) as e:
                    if self.last_failure is None:
                        self.last_failure = e
                    vurl = vurl or getattr(self, "last_verification_url", None)
                    # User chon "De sau": khong hoi lai tung doan.
                    deferred = isinstance(e, VerificationDeferredError)
                    results.append(para)
                    self.last_failed_paragraphs += 1
                    self.last_failed_chars += len(para)
                except RuntimeError as e:
                    if self._is_content_reject(e) and self._split_allowed():
                        # FIXT: ban dich bi KIEM TRA loai (khong phai loi mang) ->
                        # chia nho, chi giu goc + to vang dung cau loi.
                        _mk = (para, src, dst, specialty)
                        try:
                            if _mk in self._reject_memo:
                                out_p, kept_p = self._reject_memo[_mk][:2]
                            else:
                                out_p, kept_p = self._translate_rejected_split(
                                    para, src, dst, glossary, specialty, e)
                                if kept_p:
                                    self._reject_memo[_mk] = (out_p, kept_p, e)
                        except (AllProvidersBlocked, GoogleVerificationNeeded,
                                VerificationDeferredError) as e2:
                            if self.last_failure is None:
                                self.last_failure = e2
                            vurl = vurl or getattr(self, "last_verification_url", None)
                            deferred = isinstance(e2, VerificationDeferredError)
                            results.append(para)
                            self.last_failed_paragraphs += 1
                            self.last_failed_chars += len(para)
                        else:
                            if not kept_p:
                                results.append(out_p)
                            else:
                                if self.last_rejection is None:
                                    self.last_rejection = e
                                self.last_rejected_items.extend(kept_p)
                                self.last_rejected_units += len(kept_p)
                                self.last_rejected_chars += sum(len(k[0]) for k in kept_p)
                                if len(kept_p) == 1 and kept_p[0][0] == para:
                                    n_whole_rejected += 1
                                    results.append(para)
                                else:
                                    kept_spans[len(results)] = [k[0] for k in kept_p]
                                    results.append(out_p)
                        if progress:
                            progress(i + 1, len(paragraphs))
                        continue
                    # fix44 (do that, trang ruot co bang): ban dich hong (mat
                    # so / sot ky tu giu cho) truoc day lam CA TRANG rong voi
                    # E-UNK-99. translate_paragraph da thu dich vu khac; van
                    # hong -> doan nay tam giu ban goc, dem trung thuc.
                    log_event("WARNING", "E-TR-02", f"Đoạn dịch bị loại: {e}"[:200])
                    if self.last_failure is None:
                        self.last_failure = e
                    results.append(para)
                    self.last_failed_paragraphs += 1
                    self.last_failed_chars += len(para)
            if progress:
                progress(i + 1, len(paragraphs))
        if vurl:
            # translate_raw cua doan sau dat lai URL ve None - giu URL xac minh
            # cua doan loi de GUI van mo Google cho nguoi dung xac minh.
            self.last_verification_url = vurl
        if self.last_failure is not None and self.last_failed_paragraphs >= n_tried:
            raise self.last_failure
        if (self.last_rejection is not None and n_tried
                and self.last_failed_paragraphs + n_whole_rejected >= n_tried):
            # FIXT: KHONG doan nao dich duoc (moi doan bi loai nguyen / loi) ->
            # giu hanh vi cu cho lop tren (Office/o dich nhanh: raise ly do kiem tra).
            if self.last_failure is not None:
                raise self.last_failure
            self.last_rejected_text = "\n\n".join(results)
            raise self.last_rejection
        if specialty in ("medical", "logistics"):
            # TRIAGE3 (CI wintest #5): mo rong viet tat lan dau CHI tren doan DA DICH.
            # Doan giu ban goc (loi dich / chi so / ten nguoi) phai GIONG HET ban goc -
            # truoc day bi chen giai nghia tieng Viet vao doan tieng Anh chua dich.
            # Doan giu goc -> ky tu rieng (vung Unicode rieng, khong phai chu/so ->
            # khong khop \b viet tat, khong tinh vao ti le chu hoa), mo rong, tra lai.
            kept = {}
            masked = []
            for i, (para, res) in enumerate(zip(paragraphs, results)):
                if res is para or res == para:
                    key = "\ue000" + "".join(chr(0xE010 + int(c)) for c in str(i)) + "\ue001"
                    kept[key] = res
                    masked.append(key)
                elif i in kept_spans:
                    # FIXT: doan dich MOT PHAN - cau giu goc cung khong duoc chen giai nghia
                    for j, ks in enumerate(kept_spans[i]):
                        key = ("\ue000" + "".join(chr(0xE010 + int(c)) for c in str(i))
                               + "\ue002" + "".join(chr(0xE010 + int(c)) for c in str(j)) + "\ue001")
                        if ks in res:
                            kept[key] = ks
                            res = res.replace(ks, key, 1)
                    masked.append(res)
                else:
                    masked.append(res)
            out = "\n\n".join(masked)
            # FIXEYE F4: giai nghia viet tat la TIENG VIET ("TB (lao)") -> CHI khi dich SANG tieng
            # Viet (truoc day chen "(lao)" vao ban dich tieng Anh cua file Viet -> Anh).
            if str(dst or "").lower().startswith("vi"):
                out = expand_abbr_first_use(out) if specialty == "medical" else expand_logistics_abbr_first_use(out)
            for key, res in kept.items():
                out = out.replace(key, res, 1)
            return out
        return "\n\n".join(results)

    def translate_word(self, word, src, dst):
        """Tra nhanh 1 tu (dung cho che do doc sach / tu vung)."""
        cached = self.tm.get("w:" + word, src, dst)
        if cached:
            return cached
        out = self.translate_raw(word, src, dst)
        # FIXC5 §18-L5a: ban dich offline THO (cong chat luong tu choi)
        # KHONG luu TM - tra ve dung cho lan tra nay, lan sau dich lai
        # qua cong de khong bien ban tho thanh "ban dich sach".
        if getattr(self, "_qa_raw_pending", None) is not None:
            self._qa_raw_pending = None
            return out
        self.tm.put("w:" + word, out, src, dst)
        return out
