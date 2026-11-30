"""Test hoi quy cho nhom Kiem loi & Backend dich/OCR (v1.6.4, ap dung VI-Translate).

Cac muc: A-07 (ly do doan chua dich co phan loai + ma loi), A-08 (cong tac
OCR 3 muc + thong nhat nguong scan), A-12 (catalog ma loi + bao cao loi),
A-13 (log ra file sachdich.log), A-14 (cooldown theo tung provider),
A-18 (mojibake + ky tu dieu khien), A-27 (sach day + file hong).

Chay:  python tests/test_apply_errors.py
Khong can mang (provider gia lap), khong can Tesseract.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import inspect
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def fn_check(name, fn):
    """Chay fn() -> (ok, info); ham chua co (AttributeError) thi FAIL ro rang."""
    try:
        ok, info = fn()
        check(name, bool(ok), info if info is not None else "")
    except Exception as e:  # noqa
        check(name, False, f"ngoai le: {type(e).__name__}: {e}")


# ------------------------------------------------------------------ A-12: catalog ma loi
try:
    from app import error_codes as EC

    HAS_EC = True
except ImportError:
    EC = None
    HAS_EC = False

check("A-12: co module app/error_codes.py", HAS_EC, "" if HAS_EC else "module chua ton tai")

EXPECTED_REASONS = {
    "khong_vua_khung",
    "cong_thuc",
    "chi_so",
    "loi_dich",
    "trang_scan_ocr_loi",
    "rong",
    "thieu_glyph",
    "o_khong_vua",
    "placeholder_hong",
    "tran_khung_sau_xuat",
    "mat_so_tren_file",
}


def _t_catalog():
    n = len(EC.ERROR_CODES)
    bad = [
        c
        for c, v in EC.ERROR_CODES.items()
        if not v.get("title") or not v.get("action") or not v.get("category")
    ]
    ok = n >= 14 and "E-UNK-99" in EC.ERROR_CODES and not bad
    return ok, f"{n} ma, ma thieu thong tin: {bad[:3]}"


def _t_reasons():
    ok = set(EC.FAILURE_REASONS) == EXPECTED_REASONS
    ok = ok and all(c in EC.ERROR_CODES for c in EC.FAILURE_REASONS.values())
    return ok, f"ly do: {sorted(EC.FAILURE_REASONS)}"


def _t_classify_exc():
    ce = EC.classify_exception
    cases = [
        (RuntimeError("429 Too Many Requests"), "E-NET-01"),
        (ConnectionError("failed to connect"), "E-NET-02"),
        (RuntimeError("google tra ve rong o chunk 1 / 2"), "E-NET-04"),
        (ValueError("xyz khong phan loai duoc"), "E-UNK-99"),
        # V-raw: file khong ton tai -> E-PDF-01 (co hanh dong ro),
        # khong roi xuong E-UNK-99.
        (FileNotFoundError("[Errno 2] No such file or directory: '/a/b.pdf'"), "E-PDF-01"),
        (RuntimeError("[Errno 2] No such file or directory: '/a/b.pdf'"), "E-PDF-01"),
    ]
    bad = [(str(e), ce(e)[0], exp) for e, exp in cases if ce(e)[0] != exp]
    return not bad, str(bad[:3])


def _t_classify_requests():
    """M-4 (R1): requests.* / JSON / HTTP 4xx-5xx phai ve E-NET-02
    (truoc day roi xuong E-UNK-99 vi isinstance builtin + substring
    khong bat duoc chung)."""
    import json

    import requests

    ce = EC.classify_exception
    cases = [
        (requests.ConnectionError("Failed to resolve 'translate.google.com'"), "E-NET-02"),
        (requests.ReadTimeout(), "E-NET-02"),
        (requests.exceptions.SSLError("SSL: CERTIFICATE_VERIFY_FAILED"), "E-NET-02"),
        (requests.ConnectTimeout("connect timed out"), "E-NET-02"),
        (json.JSONDecodeError("Expecting value", "x", 0), "E-NET-02"),
        (RuntimeError("403 Forbidden"), "E-NET-02"),
        (RuntimeError("LibreTranslate tra HTTP 500"), "E-NET-02"),
        (RuntimeError("xyz khong phan loai duoc"), "E-UNK-99"),
    ]
    bad = [(str(e)[:60], ce(e)[0], exp) for e, exp in cases if ce(e)[0] != exp]
    return not bad, str(bad[:3])


def _t_collector():
    fc = EC.FailureCollector()
    fc.record("loi_dich", page=0, detail="google 429")
    fc.record("loi_dich", page=1, detail="libretranslate timeout")
    fc.record("rong", page=2, detail="block dich ra trong")
    s = fc.summary()
    ok = s.get("loi_dich") == 2 and s.get("rong") == 1 and fc.total() == 3
    return ok, str(s)


def _t_classify_diacritics():
    """v1.6.6 (Buoc 4): message runtime gio co dau day du — classify
    van phai bat duoc marker ASCII ("tra ve rong", "khong phai json",
    "khong vua khung") nho _strip_diacritics."""
    ce = EC.classify_exception
    cases = [
        ("LibreTranslate trả về rỗng (HTTP 200): ", "E-NET-04"),
        ("LibreTranslate trả về dữ liệu không phải JSON (HTTP 200): <html>", "E-NET-06"),
        ("Bản dịch không vừa khung, giữ nguyên gốc", "E-FIT-01"),
        ("LibreTranslate tra ve rong (HTTP 200): ", "E-NET-04"),
    ]
    bad = [(m, ce(RuntimeError(m))[0], want) for m, want in cases if ce(RuntimeError(m))[0] != want]
    return not bad, str(bad)


def _t_error_report_basename():
    """v1.6.6 (Buoc 4, H4): format_error_report chi ghi TEN FILE, khong
    ghi full path trong bao cao copy duoc."""
    rep = EC.format_error_report(
        code="E-NET-01",
        file_name="/home/user/Sach/ten-sach-dai.pdf",
        detail="Google tra 429",
    )
    ok = "ten-sach-dai.pdf" in rep and "/home/user" not in rep
    return ok, rep.splitlines()[4] if len(rep.splitlines()) > 4 else rep[:80]


def _t_error_report():
    rep = EC.format_error_report(
        code="E-NET-01",
        file_name="sach.pdf",
        detail="Google tra 429 khi dich trang 3",
        context={"page": 3, "provider": "google"},
    )
    ok = (
        "E-NET-01" in rep
        and "sach.pdf" in rep
        and "sachdich.log" in rep
        and "Google tra 429" in rep
        and "\x00" not in rep
    )
    return ok, f"{len(rep)} ky tu"


fn_check("A-12: catalog >= 14 ma, moi ma co tieu de + hanh dong + nhom", _t_catalog)
fn_check("A-12/A-07: bang ly do dung 11 ly do co dinh, anh xa sang ma ton tai", _t_reasons)
fn_check("A-12: classify_exception phan loai dung 429/mang/rong/la", _t_classify_exc)
fn_check("v1.6.6: classify_exception bat duoc message CO DAU", _t_classify_diacritics)
fn_check("v1.6.6: format_error_report chi ghi ten file (khong full path)", _t_error_report_basename)
fn_check("M-4: classify_exception requests/JSON/HTTP 4xx-5xx -> E-NET-02", _t_classify_requests)
fn_check("A-07: FailureCollector dem ly do dung", _t_collector)
def _t_safe_err():
    """v1.6.6 (Buoc 4, g): gui._safe_err thay raw exception (traceback,
    duong dan) bang 'MA: tieu de' — ca dang co dau va khong dau."""
    from app.gui import _safe_err

    raw = _safe_err(RuntimeError("Traceback (most recent call last): File \"x.py\", line 1"))
    diac = _safe_err(RuntimeError("LibreTranslate trả về rỗng (HTTP 200): "))
    ascii_msg = _safe_err(RuntimeError("google tra ve rong o chunk 1 / 2"))
    ok = (
        "Traceback" not in raw
        and "x.py" not in raw
        and raw.startswith("E-UNK-99")
        and diac == "E-NET-04: Nhà cung cấp trả về rỗng (không có bản dịch)"
        and ascii_msg == diac
    )
    return ok, f"raw={raw!r} diac={diac!r}"


fn_check("A-12: format_error_report du truong, sao chep duoc", _t_error_report)
fn_check("v1.6.6: gui._safe_err thay raw exception bang MA: tieu de", _t_safe_err)

# ------------------------------------------------------------------ A-13: log ra file
# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import config as _config


def _t_log_file():
    with _isolate.tempdir() as d:
        p = os.path.join(d, "sachdich.log")
        EC.log_event(
            "ERROR",
            "E-NET-01",
            "Google bi gioi han toc do",
            {"file": "sach.pdf", "page": 3, "provider": "google"},
            path=p,
        )
        EC.log_event(
            "WARNING", "E-OCR-03", "Do tin cay OCR thap", {"file": "sach.pdf", "page": 5}, path=p
        )
        lines = open(p, encoding="utf-8").read().splitlines()
        ok = (
            len(lines) == 2
            and "[ERROR]" in lines[0]
            and "E-NET-01" in lines[0]
            and "file=sach.pdf" in lines[0]
            and "page=3" in lines[0]
            and "[WARNING]" in lines[1]
            and "E-OCR-03" in lines[1]
        )
        return ok, f"{len(lines)} dong"


def _t_log_default_path():
    return EC.DEFAULT_LOG_PATH == _config.LOG_PATH, f"default={EC.DEFAULT_LOG_PATH}"


def _t_log_noraise():
    # Duong dan khong ghi duoc: log_event khong duoc lam crash app.
    EC.log_event("ERROR", "E-UNK-99", "test duong dan xau", path="/khong-ton-tai/thu-muc/log.txt")
    return True, ""


def _t_log_append_survives():
    with _isolate.tempdir() as d:
        p = os.path.join(d, "sachdich.log")
        EC.log_event("INFO", "E-UNK-99", "dong 1", path=p)
        EC.log_event("INFO", "E-UNK-99", "dong 2", path=p)
        lines = open(p, encoding="utf-8").read().splitlines()
        return len(lines) == 2 and "dong 1" in lines[0] and "dong 2" in lines[1], f"{len(lines)} dong"


def _t_log_no_document_content():
    """C-1: exception cua requests nhung full URL kem q=<chunk sach>
    vao str(e) - log/bao cao loi KHONG duoc ghi nguyen van chunk do
    (benh an trong log ma user gui di la ro ri). Host/path thi giu."""
    with _isolate.tempdir() as d:
        p = os.path.join(d, "sachdich.log")
        leaked = (
            "HTTPSConnectionPool(host='translate.google.com', port=443): "
            "Max retries exceeded with url: "
            "/m?sl=en&tl=vi&q=Benh+nhan+bi+ung+thu+phoi+giai+doan+3"
        )
        EC.log_event("WARNING", "E-NET-02", f"google loi: {leaked}", {"provider": "google"}, path=p)
        body = open(p, encoding="utf-8").read()
        ok = (
            "Benh+nhan+bi+ung+thu" not in body
            and "ung thu phoi" not in body
            and "translate.google.com" in body
            and "q=[redacted]" in body
        )
        rep = EC.format_error_report("E-NET-02", "sach.pdf", f"google loi: {leaked}")
        ok = ok and "Benh+nhan+bi+ung+thu" not in rep and "translate.google.com" in rep
        return ok, f"log={body.strip()[:160]!r}"


fn_check("A-13: log_event ghi file co timestamp/muc do/ma/ngu canh", _t_log_file)
fn_check("A-13: log mac dinh dung LOG_PATH trong config", _t_log_default_path)
fn_check("A-13: log_event khong crash khi duong dan xau", _t_log_noraise)
fn_check("A-13: log noi them, song qua lan ghi sau (khong bi xoa)", _t_log_append_survives)
fn_check(
    "C-1: log/bao cao loi cat query URL, khong ghi noi dung tai lieu",
    _t_log_no_document_content,
)

# ------------------------------------------------------------------ A-14: cooldown theo provider
from app import translator as TR


def _t_cooldown_basic():
    with _isolate.tempdir() as d:
        p = os.path.join(d, "cd.json")
        cd = TR.ProviderCooldown(path=p, now_func=lambda: 1000.0)
        cd.mark_blocked("google", 600)
        ok = cd.is_blocked("google") and not cd.is_blocked("libretranslate")
        rem = cd.remaining("google")
        ok = ok and 590 <= rem <= 600
        # Het han sau 601s
        cd2 = TR.ProviderCooldown(path=p, now_func=lambda: 1601.0)
        ok = ok and not cd2.is_blocked("google")
        # Ghi dia: mo lai truoc khi het han van thay bi chan
        cd3 = TR.ProviderCooldown(path=p, now_func=lambda: 1500.0)
        ok = ok and cd3.is_blocked("google")
        return ok, f"remaining={rem:.0f}s"


def _t_retry_after():
    f = getattr(TR, "_parse_retry_after", None)
    if f is None:
        return False, "chua co ham _parse_retry_after"
    a = f(RuntimeError("429 ... Retry-After: 120"))
    b = f(RuntimeError("429 Too Many Requests"))
    c = f(RuntimeError("retry after 45 seconds"))
    return (a == 120 and b is None and c == 45), f"a={a} b={b} c={c}"


class FakeTranslator(TR.Translator):
    """Translator gia lap: _call_provider chay theo kich ban, khong can mang."""

    def __init__(self, script, cooldown):
        settings = {
            "translate_provider": "google",
            "translate_free_only": True,
            "libretranslate_url": "https://example.invalid",
            "translate_delay": 0,
            "deepl_key": "",
            "ms_key": "",
            "ms_region": "",
            "medical_glossary": False,
        }
        tm = TR.TranslationMemory(db_path=os.path.join(tempfile.mkdtemp(), "tm.db"))
        super().__init__(settings=settings, tm=tm, cooldown=cooldown)
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = {}

    # UIC: LibreTranslate da AN HOAN TOAN (online chi Google) -> dich vu ke
    # tiep sau Google la Dich offline (argos); coi nhu co bo dich offline.
    _argos_available = staticmethod(lambda: True)

    def _call_provider(self, provider, text, src, dst):
        self.calls[provider] = self.calls.get(provider, 0) + 1
        acts = self.script.get(provider) or []
        if not acts:
            raise RuntimeError("429 Too Many Requests (het luot gia lap)")
        act = acts.pop(0)
        if act[0] == "raise429":
            raise RuntimeError("429 Too Many Requests: bi gioi han toc do")
        if act[0] == "raise":
            raise RuntimeError(act[1])
        return act[1]


def _t_fallback_429():
    with _isolate.tempdir() as d:
        cd = TR.ProviderCooldown(path=os.path.join(d, "cd.json"))
        ft = FakeTranslator(
            {
                "google": [("raise429",)],
                "argos": [("return", "Ban dich offline")],
            },
            cd,
        )
        t0 = time.monotonic()
        out = ft.translate_raw("Hello world", "en", "vi")
        dt = time.monotonic() - t0
        ok = (
            out == "Ban dich offline"
            and ft.calls.get("google") == 1
            and ft.calls.get("argos") == 1
            and cd.is_blocked("google")
            and cd.remaining("google") > 500
            and dt < 5.0  # cu: cho 3s + 8s = 11s truoc khi chuyen provider
        )
        return (
            ok,
            f"out={out!r} calls={ft.calls} dt={dt:.2f}s remaining={cd.remaining('google'):.0f}s",
        )


def _t_all_blocked():
    with _isolate.tempdir() as d:
        cd = TR.ProviderCooldown(path=os.path.join(d, "cd.json"))
        ft = FakeTranslator(
            {
                "google": [("raise429",)],
                "argos": [("raise429",)],
            },
            cd,
        )
        try:
            ft.translate_raw("Hello world", "en", "vi")
            return False, "khong raise khi tat ca provider 429"
        except Exception as e:  # noqa
            from app.error_codes import AllProvidersBlocked

            ok = isinstance(e, AllProvidersBlocked) and getattr(e, "code", "") == "E-NET-03"
            calls_before = dict(ft.calls)
            try:
                ft.translate_raw("Hello world", "en", "vi")
            except Exception:
                pass
            # Lan 2: tat ca provider dang cooldown -> khong goi provider nao nua
            ok = ok and ft.calls == calls_before
            return ok, f"{type(e).__name__} code={getattr(e, 'code', '')} calls={ft.calls}"


def _t_cooldown_persists_new_instance():
    with _isolate.tempdir() as d:
        p = os.path.join(d, "cd.json")
        TR.ProviderCooldown(path=p, now_func=lambda: 1000.0).mark_blocked("google", 600)
        cd2 = TR.ProviderCooldown(path=p, now_func=lambda: 1100.0)
        return cd2.is_blocked("google"), "mo lai sau 100s van bi chan"


def _t_cooldown_default_memory():
    # Translator() mac dinh: cooldown chi trong bo nho, KHONG ghi dia
    # (de test cu khong bi nhiem file cooldown dung chung).
    import app.config as CFG

    with _isolate.tempdir() as d:
        old = CFG.BASE_DIR
        CFG.BASE_DIR = d
        try:
            tr = TR.Translator(
                settings={
                    "translate_provider": "google",
                    "translate_free_only": True,
                    "translate_delay": 0,
                    "medical_glossary": False,
                },
                tm=TR.TranslationMemory(db_path=":memory:"),
            )
            cd = tr.cooldown
            cd.mark_blocked("google", 600)
            p = os.path.join(d, getattr(TR, "_COOLDOWN_FILE", "provider_cooldown.json"))
            ok = (cd.disk is False and cd.path is None and cd.is_blocked("google")
                  and not os.path.exists(p))
            return ok, f"disk={cd.disk} path={cd.path} file_exists={os.path.exists(p)}"
        finally:
            CFG.BASE_DIR = old


def _t_cooldown_explicit_disk():
    # GUI truyen cooldown=ProviderCooldown() -> block nho qua lan chay.
    with _isolate.tempdir() as d:
        p = os.path.join(d, "cd.json")
        ft = FakeTranslator(
            {
                "google": [("raise429",)],
                "argos": [("return", "OK")],
            },
            TR.ProviderCooldown(path=p),
        )
        out = ft.translate_raw("Hello", "en", "vi")
        ok = out == "OK" and os.path.exists(p)
        cd2 = TR.ProviderCooldown(path=p)
        ok = ok and cd2.is_blocked("google")
        return ok, f"out={out!r} file={os.path.exists(p)} google_blocked={cd2.is_blocked('google')}"


fn_check("A-14: ProviderCooldown chan/het han/ghi dia dung", _t_cooldown_basic)
fn_check("A-14: _parse_retry_after doc dung Retry-After", _t_retry_after)
def _t_fallback_empty():
    # Provider 1 tra ve rong -> phai thu provider 2 (khong dung chuoi).
    with _isolate.tempdir() as d:
        cd = TR.ProviderCooldown(path=os.path.join(d, "cd.json"))
        ft = FakeTranslator(
            {
                "google": [("return", "   ")],
                "argos": [("return", "Ban dich du phong")],
            },
            cd,
        )
        out = ft.translate_raw("Hello world", "en", "vi")
        ok = out == "Ban dich du phong" and ft.calls.get("google") == 1 and ft.calls.get("argos") == 1
        return ok, f"out={out!r} calls={ft.calls}"


def _t_fallback_error():
    # Provider 1 loi thuong (khong phai 429) -> phai thu provider 2.
    with _isolate.tempdir() as d:
        cd = TR.ProviderCooldown(path=os.path.join(d, "cd.json"))
        ft = FakeTranslator(
            {
                "google": [("raise", "Loi mang tam thoi")],
                "argos": [("return", "Ban dich du phong 2")],
            },
            cd,
        )
        out = ft.translate_raw("Hello world", "en", "vi")
        ok = out == "Ban dich du phong 2" and ft.calls.get("google") == 1
        ok = ok and not cd.is_blocked("google")  # loi thuong KHONG bi cooldown
        return ok, f"out={out!r} calls={ft.calls} google_blocked={cd.is_blocked('google')}"


fn_check("A-14: Google 429 -> chuyen dich vu ke tiep (offline) ngay, khong cho 11s", _t_fallback_429)
fn_check("A-14: tat ca 429 -> AllProvidersBlocked, lan 2 khong goi lai", _t_all_blocked)
fn_check("A-14: cooldown nho qua khoi dong lai (doc tu dia)", _t_cooldown_persists_new_instance)
fn_check("A-14: Translator() mac dinh chi cooldown trong bo nho, khong ghi dia", _t_cooldown_default_memory)
fn_check("A-14: truyen ProviderCooldown() tuong minh thi ghi dia va nho qua lan chay", _t_cooldown_explicit_disk)

# ------------------------------------------------------------------ A-07: phan loai ly do (quality.py)
from app import quality as Q


def _t_classify_warning():
    cw = getattr(Q, "classify_warning", None)
    if cw is None:
        return False, "chua co ham classify_warning"
    cases = [
        ("Còn sót ký tự giữ chỗ chưa khôi phục (số/liều chưa khôi phục)", ("placeholder_hong", "E-PLACE-01")),
        # Chuoi cu khong dau (project .sach v1.6.5) van phan loai duoc.
        ("Con sot placeholder bao ve (so/lieu chua khoi phuc)", ("placeholder_hong", "E-PLACE-01")),
        ("Thiếu số trong bản dịch: gốc ['500'] - dịch []", ("mat_so_tren_file", "E-NUM-01")),
        ("Đoạn dịch bị trống", ("rong", "E-TR-02")),
        ("Đoạn dịch giống hệt bản gốc (có thể chưa dịch)", ("loi_dich", "E-TR-01")),
        ("Dấu '()' không cân bằng (2 vs 1)", (None, None)),
    ]
    bad = [(w, cw(w), exp) for w, exp in cases if cw(w) != exp]
    return not bad, str(bad[:2])


def _t_check_numbers_classified():
    warns = Q.check_paragraph("Take amoxicillin 500 mg twice.", "Uong amoxicillin hai lan.", "en", "vi")
    cw = getattr(Q, "classify_warning", None)
    if cw is None:
        return False, "chua co ham classify_warning"
    rs = [cw(w) for w in warns]
    return ("mat_so_tren_file", "E-NUM-01") in rs, str(warns)


def _t_report_reasons():
    pages = [
        {
            "page_no": 0,
            "ocr_conf": 90,
            "orig": "Hello world, this is a test.",
            "trans": "Xin chao the gioi, day la test.",
            "warnings": [],
            "failure_reasons": {"loi_dich": 1},
        },
        {
            "page_no": 1,
            "ocr_conf": 95,
            "orig": "Second page here.",
            "trans": "Trang hai o day.",
            "warnings": ["Còn sót ký tự giữ chỗ chưa khôi phục"],
            "failure_reasons": {"placeholder_hong": 2},
        },
    ]
    rep = Q.quality_report(pages)
    fr = rep.get("failure_reasons", {})
    return fr.get("loi_dich") == 1 and fr.get("placeholder_hong") == 2, str(fr)


def _t_report_derived():
    pages = [
        {
            "page_no": 0,
            "ocr_conf": 90,
            "orig": "x" * 30,
            "trans": "y" * 30,
            "warnings": ["Còn sót ký tự giữ chỗ chưa khôi phục (số/liều chưa khôi phục)"],
        }
    ]
    rep = Q.quality_report(pages)
    return rep.get("failure_reasons", {}).get("placeholder_hong") == 1, str(
        rep.get("failure_reasons")
    )


fn_check("A-07: classify_warning anh xa dung ly do + ma", _t_classify_warning)
fn_check("A-07: check_paragraph thieu so -> ly do mat_so_tren_file", _t_check_numbers_classified)
fn_check("A-07: quality_report gop failure_reasons tu cac trang", _t_report_reasons)
fn_check("A-07: quality_report suy ly do tu warning text", _t_report_derived)

# ------------------------------------------------------------------ A-08: cong tac OCR 3 muc + nguong thong nhat
from app import ocr_engine as OE


def _t_scan_threshold():
    thr = getattr(OE, "SCAN_TEXT_THRESHOLD", None)
    from app.pdf_tools import pdf_page_is_scanned

    default_min = inspect.signature(pdf_page_is_scanned).parameters["min_chars"].default
    return thr == 40 and default_min == thr, f"thr={thr} pdf_tools_default={default_min}"


def _t_page_needs_ocr():
    f = getattr(OE, "page_needs_ocr", None)
    if f is None:
        return False, "chua co ham page_needs_ocr"
    cases = [
        (0, "auto", None, True),
        (20, "auto", None, True),  # trang hon hop: 20 ky tu + anh scan -> OCR
        (39, "auto", None, True),
        (40, "auto", None, False),
        (100, "auto", None, False),
        (0, "off", None, False),
        (20, "off", None, False),
        (100, "forced", None, True),
        (0, "forced", None, True),
        (100, "la", None, False),  # mode la -> ve auto
        # M1 (R1): lop text thua (< 100 ky tu) + anh scan phu kin -> van OCR.
        (45, "auto", True, True),
        (99, "auto", True, True),
        (100, "auto", True, False),
        (1000, "auto", True, False),
        (45, "auto", False, False),
    ]
    bad = [(c, m, s, f(c, m, s)[0], exp) for c, m, s, exp in cases if f(c, m, s)[0] != exp]
    return not bad, str(bad[:3])


def _t_scan_coverage_union():
    """m1 (R1): page_scan_coverage tinh theo HOP dien tich - 2 anh
    chong nhau khong bi cong trung phan giao."""
    import io

    import fitz
    from PIL import Image

    doc = fitz.open()
    page = doc.new_page(width=1000, height=1000)
    img = Image.new("RGB", (300, 300), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pix = fitz.Pixmap(buf.getvalue())
    page.insert_image(fitz.Rect(0, 0, 300, 300), pixmap=pix)
    page.insert_image(fitz.Rect(140, 140, 440, 440), pixmap=pix)
    cov = OE.page_scan_coverage(page)
    doc.close()
    # Hop = 154400/1000000 = 0.1544; cong don gian se ra 0.18.
    return abs(cov - 0.1544) < 0.01, f"cov={cov:.4f}"


def _t_decide_settings():
    f = getattr(OE, "decide_page_ocr", None)
    if f is None:
        return False, "chua co ham decide_page_ocr"
    need, _r1 = f("Hello world", {"ocr_mode": "forced"})
    need2, _r2 = f("x" * 100, {"ocr_mode": "auto"})
    need3, _r3 = f("x" * 20, {})
    return need and not need2 and need3, f"forced={need} auto100={need2} mac-dinh-20={need3}"


fn_check("A-08: nguong scan thong nhat = 40 (== pdf_tools)", _t_scan_threshold)
fn_check("A-08: page_needs_ocr dung 3 muc off/auto/forced", _t_page_needs_ocr)
fn_check("m1: page_scan_coverage tinh theo hop dien tich", _t_scan_coverage_union)
fn_check("A-08: decide_page_ocr doc tu settings, mac dinh auto", _t_decide_settings)

# ------------------------------------------------------------------ A-18: mojibake + ky tu dieu khien
def _t_mojibake_detect():
    dm = getattr(Q, "detect_mojibake", None)
    if dm is None:
        return False, "chua co ham detect_mojibake"
    pos = ["Con cáo â€“ nhanh nhẹn.", "Bản quyền Â© 2024.", "Gia tri â€œhelloâ€."]
    neg = [
        "PHÂN",
        "Âm",
        "Ã",
        "Con cáo nâu nhanh nhẹn nhảy qua con chó lười.",
        "Bệnh nhân bị sốt cao, chẩn đoán I10.",
    ]
    bad_pos = [s for s in pos if not dm(s)]
    bad_neg = [s for s in neg if dm(s)]
    return not bad_pos and not bad_neg, f"miss={bad_pos} falsepos={bad_neg}"


def _t_mojibake_fix():
    fm = getattr(Q, "find_mojibake", None)
    if fm is None:
        return False, "chua co ham find_mojibake"
    hits = fm("Con cáo â€“ nhanh.")
    ok = len(hits) == 1 and hits[0].get("fixed") == "–" and hits[0]["snippet"] == "â€“"
    return ok, str(hits)


def _t_check_mojibake_warn():
    warns = Q.check_paragraph("The quick brown fox jumps.", "Con cáo â€“ nhanh nhẹn.", "en", "vi")
    # v1.6.6 (Buoc 4): warning khong con tu "mojibake" (jargon) va
    # khong mang doan trich noi dung sach — chi bao "lỗi mã".
    return (
        any("lỗi mã" in w for w in warns) and not any("mojibake" in w.lower() for w in warns),
        str(warns),
    )


def _t_control_chars():
    sc = getattr(Q, "strip_control_chars", None)
    fc = getattr(Q, "find_control_chars", None)
    if sc is None or fc is None:
        return False, "chua co ham strip/find_control_chars"
    cleaned = sc("a\x00b\x07c\td\ne")
    found = fc("a\x00b\x07c")
    return cleaned == "abc\td\ne" and len(found) == 2, f"cleaned={cleaned!r} found={found}"


def _t_translator_strips():
    with _isolate.tempdir() as d:
        settings = {
            "translate_provider": "google",
            "translate_free_only": True,
            "libretranslate_url": "https://example.invalid",
            "translate_delay": 0,
            "deepl_key": "",
            "ms_key": "",
            "ms_region": "",
            "medical_glossary": False,
        }
        tm = TR.TranslationMemory(db_path=os.path.join(d, "tm.db"))
        tr = TR.Translator(
            settings=settings, tm=tm, cooldown=TR.ProviderCooldown(path=os.path.join(d, "cd.json"))
        )
        tr._call_provider = lambda provider, text, src, dst: "Bản dịch\x00 có ký tự\x07 lạ"
        out = tr.translate_paragraph("Hello world, this is a test paragraph.", "en", "vi")
        return "\x00" not in out and "\x07" not in out and "Bản dịch" in out, repr(out)


fn_check("A-18: detect_mojibake bat 3/3, khong bao sai tieng Viet dung", _t_mojibake_detect)
fn_check("A-18: find_mojibake doan duoc ky tu goc (â€“ -> –)", _t_mojibake_fix)
fn_check("A-18: check_paragraph canh bao mojibake", _t_check_mojibake_warn)
fn_check("A-18: strip/find_control_chars giu \\t\\n, bo \\x00\\x07", _t_control_chars)
fn_check("A-18: translator loai ky tu dieu khien khoi ban dich", _t_translator_strips)

# ------------------------------------------------------------------ A-27: sach day + file hong
def _t_save_options():
    f = getattr(EC, "light_save_options", None) if HAS_EC else None
    if f is None:
        return False, "chua co ham light_save_options"
    a = f(200, 1_000_000)
    b = f(199, 49_000_000)
    c = f(10, 60_000_000)
    dd = f(50, 1_000_000)
    ok = (
        a == {"garbage": 1, "deflate": False}
        and b == {"garbage": 3, "deflate": True}
        and c == {"garbage": 1, "deflate": False}
        and dd == {"garbage": 3, "deflate": True}
    )
    return ok, f"200tr={a} 199tr={b} 60MB={c} 50tr={dd}"


def _t_probe_good():
    import fitz

    with _isolate.tempdir() as d:
        p = os.path.join(d, "good.pdf")
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), "Hello", fontsize=12)
        doc.save(p)
        doc.close()
        ok, code, detail = EC.probe_pdf_health(p)
        return ok and code == "", f"ok={ok} code={code} detail={detail}"


def _t_probe_bad():
    import fitz

    with _isolate.tempdir() as d:
        p1 = os.path.join(d, "notpdf.pdf")
        open(p1, "wb").write(b"day khong phai PDF")
        ok1, code1, _ = EC.probe_pdf_health(p1)
        p2 = os.path.join(d, "enc.pdf")
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), "x", fontsize=12)
        doc.save(p2, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
        doc.close()
        ok2, code2, _ = EC.probe_pdf_health(p2)
        return (not ok1 and code1 == "E-PDF-02") and (not ok2 and code2 == "E-PDF-03"), (
            f"notpdf=({ok1},{code1}) enc=({ok2},{code2})"
        )


def _t_probe_trunc():
    import fitz

    with _isolate.tempdir() as d:
        p = os.path.join(d, "good.pdf")
        doc = fitz.open()
        pg = doc.new_page(width=595, height=842)
        y = 80
        for i in range(40):
            pg.insert_text((40, y), f"Dong van ban thu {i + 1} voi noi dung day du de kiem tra.", fontsize=11, fontname="helv")
            y += 15
        doc.save(p)
        doc.close()
        raw = open(p, "rb").read()
        pt = os.path.join(d, "trunc.pdf")
        open(pt, "wb").write(raw[: int(len(raw) * 0.85)])
        ok, code, detail = EC.probe_pdf_health(pt)
        return (not ok and code == "E-PDF-02" and "cat dut" in detail), (
            f"trunc=({ok},{code},{detail})"
        )


def _t_probe_wired():
    """B-09: translate_pdf_layout goi probe - file rac/cat dut bi tu
    choi ngay bang PDFError co ma E-PDF, khong crash tho giua chung."""
    import fitz

    from app.pdf_translate import PDFError, translate_pdf_layout

    class _T:
        def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
            return text

    with _isolate.tempdir() as d:
        pj = os.path.join(d, "junk.pdf")
        open(pj, "wb").write(b"This is not a PDF at all.\n" * 20)
        try:
            translate_pdf_layout(pj, os.path.join(d, "o.pdf"), _T(), {"src_lang": "en", "dst_lang": "vi"})
            return False, "file rac khong bi tu choi"
        except PDFError as e:
            if "E-PDF-02" not in str(e):
                return False, f"thieu ma E-PDF-02: {e}"
        pg = os.path.join(d, "good.pdf")
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), "Hello world text.", fontsize=12)
        doc.save(pg)
        doc.close()
        raw = open(pg, "rb").read()
        pt = os.path.join(d, "trunc.pdf")
        open(pt, "wb").write(raw[: int(len(raw) * 0.6)])
        try:
            translate_pdf_layout(pt, os.path.join(d, "o2.pdf"), _T(), {"src_lang": "en", "dst_lang": "vi"})
            return False, "file cat dut khong bi tu choi"
        except PDFError as e:
            return "E-PDF-02" in str(e) and "cat dut" in str(e), f"trunc -> {e}"


def _t_save_timing():
    import fitz

    with _isolate.tempdir() as d:
        doc = fitz.open()
        for i in range(200):
            pg = doc.new_page()
            pg.insert_text((72, 72), f"Trang {i + 1} " + "The quick brown fox. " * 10, fontsize=11)
        opts = EC.light_save_options(len(doc), 0)
        t0 = time.monotonic()
        doc.save(os.path.join(d, "a.pdf"), garbage=3, deflate=True)
        t1 = time.monotonic()
        t2 = time.monotonic()
        doc.save(os.path.join(d, "b.pdf"), **opts)
        t3 = time.monotonic()
        doc.close()
        da = fitz.open(os.path.join(d, "a.pdf"))
        db = fitz.open(os.path.join(d, "b.pdf"))
        ok = len(da) == 200 and len(db) == 200 and opts == {"garbage": 1, "deflate": False}
        da.close()
        db.close()
        return ok, f"g3/deflate={t1 - t0:.2f}s nhe={t3 - t2:.2f}s (chi do, khong dat nguong cung)"


fn_check("A-27: light_save_options dung nguong 200 trang / 50MB", _t_save_options)
fn_check("A-27: probe_pdf_health chap nhan PDF tot", _t_probe_good)
fn_check("A-27: probe_pdf_health bat file khong phai PDF + PDF ma hoa", _t_probe_bad)
fn_check("B-09: probe_pdf_health bat file PDF cat dut (mat %%EOF)", _t_probe_trunc)
fn_check("B-09: translate_pdf_layout goi probe, tu choi file hong bang E-PDF", _t_probe_wired)
fn_check("A-27: save 200 trang bang che do nhe van du trang", _t_save_timing)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
