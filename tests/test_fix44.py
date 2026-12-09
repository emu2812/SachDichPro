"""fix44 - loi that tren may Windows dau tien cua nguoi dung (bia sach
"Baker and Holloway's Essentials of Clinical Immunology", exe trong
"Downloads\\SachDichPro-Windows (5)\\"). Moi ham da sua co test hoi quy:

  O1  _tess_tsv_argv: thu muc tessdata co dau cach + ngoac + chu co dau
      (truoc: --tessdata-dir "..." trong chuoi config -> pytesseract tren
      Windows giu dau ngoac kep -> MOI lan doc bang mo hinh best that bai).
  O2  _tess_tsv_argv tu sua: argv loi -> thu lai qua TESSDATA_PREFIX.
  O3  ocr_page bao "degraded_layers" (khong giau lop bi loi) + tess_lang.
  O4  _recover_ink_gaps: trang hinh/hoa van (qua nhieu vung) khong doc lai,
      vung doc ra rac tin cay thap khong chen vao ban dich.
  T1  Dich vu online tra y nguyen (ten rieng/tieu de) = CHAP NHAN.
  T2  Trang 429 / sorry / CAPTCHA that cua Google -> xac minh, KHONG BAO GIO
      la "tra y nguyen" (E-TR-01).
  T3  (N4 2026-11-24: MyMemory bo han - cac check T3/T6 cua MyMemory da xoa)
      MyMemory: gui MA ngon ngu (en-GB|vi-VN), khong gui TEN; null nhieu
      dong -> tu thu lai tung dong.
  T4  translate_text failover tung doan: 1 doan loi khong lam ca trang 0%.
  Q1  offline gate: "Fe" (2 chu viet hoa) va chu ky "A.S.H." khong con la
      loi gia; loi that van bat.
  R1  bao cao: dem trung thuc doan loi (trang dich 1 phan), dong lop OCR bi
      loi vi/en/fr, khong co chu Viet khong dau.
  U1  update.last_setup_failure: doc updater.log, bao 1 lan.
  G1  gui._translate_page_data: trang dich 1 phan duoc danh dau + dem.

Chay: python tests/test_fix44.py   (khong can mang; can tesseract cho O1-O3)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import shutil
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from PIL import Image, ImageDraw, ImageFont  # noqa: E402

# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import ocr_engine as O  # noqa: E402
from app import offline_quality as OQ  # noqa: E402
from app import quality as Q  # noqa: E402
from app import translator as T  # noqa: E402
from app import update as UPD  # noqa: E402
from app.error_codes import (  # noqa: E402
    AllProvidersBlocked,
    GoogleVerificationNeeded,
)

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_SORRY_HTML = """<!DOCTYPE html><html><head><meta http-equiv="content-type" content="text/html; charset=utf-8"><title>https://translate.google.com/m?sl=en&amp;tl=vi&amp;q=hello</title></head>
<body style="font-family: arial, sans-serif; background-color: #fff; color: #000; padding:20px; font-size:18px;">
<div style="max-width:400px;"><hr noshade size="1" style="color:#ccc; background-color:#ccc;"><br>
<form id="captcha-form" action="index" method="post"><noscript><div style="font-size:13px;">In order to continue, please enable javascript on your web browser.</div></noscript>
<script src="https://www.google.com/recaptcha/api.js" async defer></script>
<div id="recaptcha" class="g-recaptcha" data-sitekey="6LfwuyUTAAAAAOAmoS0fdqijC2PbbdH4kjq62Y1b" data-s="x"></div>
<input type='hidden' name='q' value='EgQ'><input type="hidden" name="continue" value="https://translate.google.com/m?sl=en&amp;tl=vi&amp;q=hello"></form>
<hr noshade size="1" style="color:#ccc; background-color:#ccc;"><div style="font-size:13px;"><b>About this page</b><br><br>
Our systems have detected unusual traffic from your computer network.  This page checks to see if it&#39;s really you sending the requests, and not a robot.
</div></div></body></html>"""


class FakeResp:
    def __init__(self, status, text, url=T.GOOGLE_TRANSLATE_URL, js=None):
        self.status_code = status
        self.text = text
        self.url = url
        self._js = js

    def json(self):
        if self._js is None:
            raise ValueError("no json")
        return self._js


LIBRE_URL = "https://libre.tu-host.local"  # N4: dich vu online ke tiep thay MyMemory


def _mk_translator(d, **extra):
    settings = {
        "translate_provider": "google",
        "translate_free_only": True,
        "translate_delay": 0,
        "libretranslate_url": "",
    }
    settings.update(extra)
    return T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))


def _text_image(lines, size=(1400, 500), font_px=34):
    img = Image.new("RGB", size, "white")
    dr = ImageDraw.Draw(img)
    try:
        _lib = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
        font = ImageFont.truetype(
            _lib if os.path.isfile(_lib) else _isolate.find_test_font("serif"), font_px
        )
    except OSError:
        font = ImageFont.load_default()
    y = 40
    for ln in lines:
        dr.text((50, y), ln, fill="black", font=font)
        y += int(font_px * 1.6)
    return img


# ------------------------------------------------------------------ O1-O3 OCR
HAVE_TESS = shutil.which("tesseract") is not None
BEST_SRC = os.environ.get("SACHDICH_TESSDATA_BEST") or _isolate.real_path(
    "~/workspace/.tessdata-best"
)
if HAVE_TESS and os.path.isfile(os.path.join(BEST_SRC, "eng.traineddata")):
    tmp = tempfile.mkdtemp(prefix="sachdich fix44 ")
    weird = os.path.join(tmp, "Tải về", "SachDichPro-Windows (5)", "tesseract", "tessdata_best")
    os.makedirs(weird)
    shutil.copy(os.path.join(BEST_SRC, "eng.traineddata"), weird)
    img = _text_image(
        ["The patient takes 500 mg twice daily.", "Clinical immunology, seventh edition."]
    )
    try:
        d = O._tess_tsv_argv(img, "eng", 6, weird)
        words = [w for w in d.get("text", []) if str(w).strip()]
        txt = " ".join(words)
        check(
            "O1 tessdata_best o thu muc co dau cach+ngoac+chu co dau: doc duoc",
            "patient" in txt and "immunology" in txt.lower(),
            repr(txt[:80]),
        )
        confs = [c for c, w in zip(d["conf"], d["text"]) if str(w).strip()]
        check(
            "O1 kieu du lieu giong pytesseract (conf so, left/top int)",
            all(isinstance(c, (int, float)) for c in confs) and isinstance(d["left"][0], int),
        )
        ref = [w["text"] for w in O._tess_words(img, "eng", 6, None)]
        check(
            "O1 _tess_words(best_dir) tra tu (khong raise)",
            bool(O._tess_words(img, "eng", 6, weird)),
        )
        check("O1 duong mac dinh van doc duoc", "patient" in " ".join(ref))
    except Exception as e:  # noqa
        check("O1 tessdata_best o thu muc la", False, f"{type(e).__name__}: {e}")

    # O1b: CHUNG MINH loi cu (chuoi config co ngoac kep, tach kieu Windows)
    import shlex

    old_cfg = f'--psm 6 --tessdata-dir "{weird}"'
    parts = shlex.split(old_cfg, posix=False)
    check(
        "O1b tai hien loi cu: shlex posix=False GIU dau ngoac kep trong duong dan",
        any(p.startswith('"') and p.endswith('"') for p in parts),
        str(parts[-1])[:60],
    )

    # O2: tu sua qua TESSDATA_PREFIX
    import subprocess

    calls = []
    real_run = subprocess.run

    def flaky_run(cmd, **kw):
        calls.append((list(cmd), kw.get("env")))
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                cmd, 1, b"", b'Error opening data file "x"/eng.traineddata'
            )
        return real_run(cmd, **kw)

    with patch.object(subprocess, "run", side_effect=flaky_run):
        try:
            d2 = O._tess_tsv_argv(img, "eng", 6, weird)
            ok = (
                len(calls) == 2
                and "--tessdata-dir" not in calls[1][0]
                and (calls[1][1] or {}).get("TESSDATA_PREFIX")
                and "patient" in " ".join(str(w) for w in d2.get("text", []))
            )
            check(
                "O2 argv loi -> tu thu lai qua TESSDATA_PREFIX va doc duoc",
                bool(ok),
                str(len(calls)),
            )
        except Exception as e:  # noqa
            check("O2 tu sua TESSDATA_PREFIX", False, f"{type(e).__name__}: {e}")

    # O3: ocr_page bao lop bi loi (khong giau) nhung VAN ra chu
    os.environ["SACHDICH_TESSDATA_BEST"] = weird
    page = _text_image(
        [
            "Immunodeficiency disorders are uncommon but important.",
            "The clinician should check serum immunoglobulins first.",
            "Patients with recurrent infections need early referral.",
        ],
        size=(1700, 600),
    )
    settings = {"ocr_engine": "tesseract"}
    r_ok = O.ocr_page(page, "en", settings, "tesseract")
    check(
        "O3 binh thuong: degraded_layers=0, tess_lang co trong ket qua",
        r_ok.get("degraded_layers") == 0 and r_ok.get("tess_lang") == "eng",
        f"deg={r_ok.get('degraded_layers')} lang={r_ok.get('tess_lang')}",
    )

    def boom(*a, **k):
        raise O.pytesseract.TesseractError(1, "Error opening data file")

    with patch.object(O, "_tess_tsv_argv", side_effect=boom):
        r_bad = O.ocr_page(page, "en", settings, "tesseract")
    check(
        "O3 lop best loi: VAN ra chu (duong co ban) + degraded_layers>0 + loi dau tien",
        "Immunodeficiency" in r_bad["text"]
        and r_bad.get("degraded_layers", 0) > 0
        and "Error opening" in (r_bad.get("layer_error") or ""),
        f"deg={r_bad.get('degraded_layers')}",
    )
    os.environ.pop("SACHDICH_TESSDATA_BEST", None)
    shutil.rmtree(tmp, ignore_errors=True)
else:
    print("[SKIP] O1-O3 (khong co tesseract/tessdata_best tren may nay)")


# ------------------------------------------------------------------ O4 ink gaps
def _words_line(n):
    return [
        {
            "text": f"w{i}",
            "conf": 95.0,
            "bbox": (100 * i, 10, 100 * i + 60, 40),
            "key": (0, 0, 0, 0),
        }
        for i in range(n)
    ]


blank = Image.new("RGB", (3000, 60), "white")
many = [(0, i, (100 * i + 62, 10, 100 * i + 98, 40)) for i in range(O.INK_GAP_MAX_REREAD + 5)]
reads = []
with (
    patch.object(O, "find_ink_gaps", return_value=many),
    patch.object(O, "_tess_words", side_effect=lambda *a, **k: reads.append(1) or []),
    patch.object(O, "_gap_is_clipped_letter", return_value=False),
):
    ws, n = O._recover_ink_gaps(blank, None, _words_line(30), "eng", None)
check(
    "O4 qua nhieu vung muc (trang hinh/bia) -> KHONG doc lai, khong chen chu, chi to vang",
    reads == [] and len(ws) == 30 and n == len(many) and any(w.get("ink_gap") for w in ws),
    f"reads={len(reads)} n={n}",
)

garbage = [
    {"text": t, "conf": c, "bbox": (5 + 8 * i, 2, 12 + 8 * i, 20)}
    for i, (t, c) in enumerate([("4", 83), ("TTY", 45), ("AAT", 20), ("ATT", 86), ("AYxY7TNT", 22)])
]
good = [
    {"text": "HOLLOWAY", "conf": 92.0, "bbox": (2, 2, 30, 20)},
    {"text": "$", "conf": 57.0, "bbox": (31, 2, 36, 20)},
]
one_gap = [(0, 1, (162, 10, 198, 40))]
for label, ret, want in (("rac tin cay thap", garbage, []), ("chu that", good, ["HOLLOWAY"])):
    with (
        patch.object(O, "find_ink_gaps", return_value=one_gap),
        patch.object(O, "_tess_words", return_value=[dict(w) for w in ret]),
        patch.object(O, "_gap_is_clipped_letter", return_value=False),
    ):
        ws, _n = O._recover_ink_gaps(blank, None, _words_line(3), "eng", None)
    added = [w["text"] for w in ws if w.get("crosscheck") and w["crosscheck"][0] == "(bo sot)"]
    check(f"O4 vung doc lai = {label} -> chen {want}", added == want, str(added))


# ------------------------------------------------------------------ T1 identical accepted
with _isolate.tempdir() as d:
    tr = _mk_translator(d, libretranslate_url=LIBRE_URL)
    with (
        patch.object(T, "_google_translate", side_effect=lambda t, s, dst: t),
        patch.object(T, "_libre_translate", side_effect=AssertionError("khong duoc goi")),
    ):
        out = tr.translate_raw(
            "JOHN A. SMITH | MARY P. JONES | PETER A.S.H. BROWN", "en", "vi"
        )
    check(
        "T1 Google tra y nguyen ten tac gia -> chap nhan", out.startswith("JOHN"), repr(out[:30])
    )
    with (
        patch.object(T, "_google_translate", side_effect=RuntimeError("Google trả HTTP 500")),
        patch.object(T, "_libre_translate", side_effect=lambda t, s, dst, url=None: t),
    ):
        out = tr.translate_raw("ELSEVIER Saunders", "en", "vi")
    check("T1 Libre tra y nguyen thuong hieu -> chap nhan", out == "ELSEVIER Saunders", repr(out))


# ------------------------------------------------------------------ T2 429/sorry never E-TR-01
with patch("requests.get", return_value=FakeResp(429, REAL_SORRY_HTML)):
    try:
        T._google_translate("hello", "en", "vi")
        check("T2 HTTP 429 + trang sorry that -> RateLimitedError", False, "khong raise")
    except T.RateLimitedError:
        check("T2 HTTP 429 + trang sorry that -> RateLimitedError", True)
    except Exception as e:  # noqa
        check("T2 HTTP 429 + trang sorry that -> RateLimitedError", False, type(e).__name__)
sorry_url = "https://www.google.com/sorry/index?continue=https://translate.google.com/m%3Fsl%3Den"
with patch("requests.get", return_value=FakeResp(200, REAL_SORRY_HTML, url=sorry_url)):
    try:
        T._google_translate("hello", "en", "vi")
        check("T2 redirect /sorry/ (HTTP 200) -> GoogleVerificationNeeded", False, "khong raise")
    except GoogleVerificationNeeded as e:
        check(
            "T2 redirect /sorry/ (HTTP 200) -> GoogleVerificationNeeded + URL",
            "translate.google.com" in (e.verification_url or ""),
        )
with _isolate.tempdir() as d:
    tr = _mk_translator(d)
    with (
        patch("requests.get", return_value=FakeResp(429, REAL_SORRY_HTML)),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("off")),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        try:
            tr.translate_raw("Clinical immunology is important.", "en", "vi")
            check("T2 chain: 429 -> AllProvidersBlocked co URL xac minh", False, "khong raise")
        except AllProvidersBlocked as e:
            msg = str(e)
            check(
                "T2 chain: Google 429 -> chan + URL xac minh, KHONG co E-TR-01",
                "E-TR-01" not in msg
                and bool(tr.last_verification_url)
                and tr.cooldown.is_blocked("google"),
                msg[:120],
            )
# Duong trinh duyet (WebView2/CDP): trang sorry -> goi callback xac minh
from app.google_browser import GoogleBrowserSession, GoogleBrowserTimeoutError  # noqa: E402


class SorryDriver:
    requires_main_thread_loop = False

    def __init__(self):
        self.shown = 0

    def create(self, *a, **k):
        pass

    def start(self, *a, **k):
        pass

    def load_url(self, url):
        self.url = url

    def evaluate_js(self, js):
        body = "Our systems have detected unusual traffic from your computer network."
        return {"url": sorry_url, "hasResult": False, "result": None, "body": body}

    def show(self):
        self.shown += 1

    def hide(self):
        pass

    def destroy(self):
        pass


seen = []
now = [0.0]
drv = SorryDriver()
w = GoogleBrowserSession(
    driver=drv,
    on_verification_needed=lambda url: seen.append(url) or True,
    timeout=5,
    poll_interval=1,
    time_func=lambda: now[0],
    sleep_func=lambda s: now.__setitem__(0, now[0] + s),
)
try:
    w.start()
    w.translate("hello", "en", "vi")
    check("T2 trinh duyet: trang sorry -> cho xac minh", False, "tra ket qua")
except GoogleBrowserTimeoutError:
    check(
        "T2 trinh duyet: trang sorry -> HIEN cua so + bao xac minh 1 lan (khong E-TR-01)",
        len(seen) == 1 and drv.shown >= 1,
        f"seen={len(seen)} shown={drv.shown}",
    )
except Exception as e:  # noqa
    check("T2 trinh duyet: trang sorry", False, f"{type(e).__name__}: {e}")


# ------------------------------------------------------------------ T4 per-paragraph failover
with _isolate.tempdir() as d:
    tr = _mk_translator(d)

    def para(p, src, dst, glossary=None, specialty="general"):
        if p.startswith("BAD"):
            tr.last_verification_url = "https://translate.google.com/m?q=BAD"
            raise AllProvidersBlocked("E-NET-03 thu", blocked=["google"])
        tr.last_verification_url = None
        return "VI " + p

    with patch.object(tr, "translate_paragraph", side_effect=para):
        out = tr.translate_text("BAD title line\n\nGood body paragraph.\n\n12.5", "en", "vi")
        check(
            "T4 1 doan loi -> cac doan khac VAN dich, doan loi giu goc tam thoi, dem dung",
            out == "BAD title line\n\nVI Good body paragraph.\n\n12.5"
            and tr.last_failed_paragraphs == 1
            and tr.last_failed_chars == len("BAD title line"),
            repr(out),
        )
        check(
            "T4 giu URL xac minh cua doan loi (de GUI mo Google)",
            tr.last_verification_url == "https://translate.google.com/m?q=BAD",
        )
        try:
            tr.translate_text("BAD a\n\nBAD b", "en", "vi")
            check("T4 moi doan deu loi -> raise nhu cu", False)
        except AllProvidersBlocked:
            check("T4 moi doan deu loi -> raise nhu cu (GUI tam dung/xac minh)", True)

    # TRIAGE3 (CI wintest #5 e2e, tai hien tren VM): doan LOI giu ban goc tam thoi
    # nhung expand_abbr_first_use chay tren CA trang -> chen giai nghia tieng Viet vao
    # doan tieng Anh CHUA DICH ("Low in HIV (vi-rút ...) infection"). Doan giu goc
    # phai GIONG HET ban goc; doan dich xong van duoc mo rong viet tat lan dau.
    def para_b(p, src, dst, glossary=None, specialty="general"):
        if p.startswith("Low"):
            raise AllProvidersBlocked("E-NET-03 thu", blocked=["google"])
        return "Bệnh nhân nhiễm HIV cần xét nghiệm CD4." if "HIV" in p else "Đã dịch: " + p

    with patch.object(tr, "translate_paragraph", side_effect=para_b):
        src_b = "Low in HIV infection\n\nPatients with HIV need a CD4 test.\n\nLow in CVID"
        out_b = tr.translate_text(src_b, "en", "vi", None, "medical")
        parts = out_b.split("\n\n")
        check("T4b doan loi giu NGUYEN VAN ban goc (khong chen giai nghia viet tat)",
              parts[0] == "Low in HIV infection" and parts[2] == "Low in CVID", repr(out_b))
        check("T4b doan dich xong van mo rong viet tat lan dau (HIV (...))",
              parts[1].startswith("Bệnh nhân nhiễm HIV (") and tr.last_failed_paragraphs == 2,
              repr(parts[1]))
    with patch.object(tr, "translate_paragraph", side_effect=lambda p, *a, **k: "Có HIV và HIV."):
        out_c = tr.translate_text("HIV one\n\nHIV two", "en", "vi", None, "medical")
        check("T4b khong loi: van chi mo rong LAN DAU tren ca trang (nhu cu)",
              out_c.count("HIV (") == 1, repr(out_c))


# ------------------------------------------------------------------ Q1 offline gate
check(
    "Q1 'Fe' (ky hieu/viet tat 2 chu) khong con la 'chu chua dich'",
    OQ.leftover_problems("Serum Fe levels are low.", "Nồng độ Fe huyết thanh thấp.", "en", "vi")
    == [],
)
check(
    "Q1 chu that chua dich van bi bat",
    bool(OQ.leftover_problems("The patient is stable.", "Bệnh nhân patient ổn định.", "en", "vi")),
)
check(
    "Q1 chu ky 'A.S.H.' khong dem la ket cau (dong tac gia = 1 cau)",
    OQ._count_sentences("JOHN A. SMITH | MARY P. JONES | PETER A.S.H. BROWN") == 1,
)
check(
    "Q1 cau that van dem dung (gop cau van bi bat)",
    bool(
        OQ.sentence_problems("He came. She left. Done.", "Anh ấy đến, cô ấy đi. Xong.", "en", "vi")
    ),
)


# ------------------------------------------------------------------ R1 report
pages = [
    {
        "page_no": 0,
        "orig": "BAKER AND HOLLOWAY'S ESSENTIALS OF\n\nJOHN A. SMITH | MARY P. JONES",
        "trans": "BAKER AND HOLLOWAY'S ESSENTIALS OF\n\nJOHN A. SMITH | MARY P. JONES",
        "ocr_conf": 58.4,
        "warnings": ["Lỗi dịch: 1 đoạn chưa dịch được"],
        "translate_error": True,
        "failed_paras": 1,
        "failed_chars": 33,
        "ocr_lang": "eng+vie",
        "ocr_degraded": 3,
    }
]
rep = Q.quality_report(pages, next_action="tự động dịch lại")
check(
    "R1 trang dich 1 phan: doan chua dich = 1 (khong phai 0), trang loi duoc liet ke",
    rep["untranslated_paragraphs"] == 1 and rep["failed_pages"] == [1],
    str(rep["untranslated_paragraphs"]),
)
check(
    "R1 do bao phu tru phan doan loi (khong bao 100% gia)",
    rep["coverage_pct"] < 100,
    str(rep["coverage_pct"]),
)
UNACCENTED = {
    "can",
    "hieu",
    "chinh",
    "tot",
    "xuat",
    "sac",
    "doan",
    "chua",
    "dich",
    "loi",
    "goc",
    "nhat",
    "buoc",
    "duoc",
    "nhung",
    "khong",
    "lan",
    "tu",
    "dong",
    "nhan",
}
import re  # noqa: E402

for lang in ("vi", "en", "fr"):
    txt = Q.format_report(rep, lang=lang, src_lang="auto")
    check(f"R1 [{lang}] co dong lop OCR bi loi", "E-OCR-02" in txt)
    check(f"R1 [{lang}] co viec app tu lam tiep", "tự động dịch lại" in txt)
    if lang == "vi":
        body = txt.split("Cảnh báo chi tiết:")[0]
        bad = [w for w in re.findall(r"[A-Za-z]+", body) if w.lower() in UNACCENTED]
        check("R1 [vi] bao cao khong co chu Viet KHONG DAU", not bad, str(bad))
        check("R1 [vi] nhan muc do co dau", "CẦN HIỆU CHỈNH" in txt)
    else:
        check(f"R1 [{lang}] nhan muc do da dich", "CAN HIEU" not in txt and "CẦN" not in txt)
from app import i18n  # noqa: E402

for key in (
    "warn_partial_failed",
    "report_next_retry",
    "update_setup_failed",
    "update_failed_title",
):
    vals = [i18n.get(lg, key, n=1, e="x") for lg in ("vi", "en", "fr")]
    check(f"R1 i18n {key} du 3 ngon ngu", all(v and v != key for v in vals) and len(set(vals)) >= 2)
    bad = [w for w in re.findall(r"[A-Za-z]+", vals[0]) if w.lower() in UNACCENTED]
    check(f"R1 i18n {key} [vi] khong co chu khong dau", not bad, str(bad))


# ------------------------------------------------------------------ U1 updater log
with _isolate.tempdir() as d:
    lp = os.path.join(d, "updater.log")
    with open(lp, "w", encoding="utf-8") as f:
        f.write(
            "2026-11-23T10:00 setup-update: waiting for process 1\n2026-11-23T10:01 setup finished\n"
        )
    check("U1 lan cap nhat thanh cong -> khong bao", UPD.last_setup_failure(lp) is None)
    with open(lp, "a", encoding="utf-8") as f:
        f.write(
            "2026-11-23T11:00 setup-update: waiting for process 2\n"
            "2026-11-23T11:01 running setup (user): /VERYSILENT\n"
            "2026-11-23T11:02 setup failed with exit code 5; the previous version is unchanged\n"
        )
    line = UPD.last_setup_failure(lp)
    check("U1 Setup that bai -> bao (dong log loi)", line and "exit code 5" in line, str(line))
    UPD.ack_setup_failure(line, lp)
    check("U1 da bao 1 lan -> khong bao lai", UPD.last_setup_failure(lp) is None)


# ------------------------------------------------------------------ G1 gui page
from app import gui as G  # noqa: E402


class _Stub:
    def __init__(self, tr):
        self.translator = tr
        self.job_queue = type("Q", (), {"put": lambda self, x: None})()

    def t(self, key, **kw):
        return i18n.get("vi", key, **kw)


with _isolate.tempdir() as d:
    tr = _mk_translator(d)

    def para2(p, src, dst, glossary=None, specialty="general"):
        if p.startswith("BAD"):
            raise AllProvidersBlocked("E-NET-03 thu", blocked=["google"])
        return "VI " + p

    stub = _Stub(tr)
    page = {
        "page_no": 0,
        "orig": "BAD cover line here\n\nGood body paragraph here.",
        "warnings": [],
    }
    opts = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}
    with patch.object(tr, "translate_paragraph", side_effect=para2):
        G.App._translate_page_data(stub, page, opts)
    check(
        "G1 trang dich 1 phan: co ban dich, danh dau loi (de tu dich lai), dem 1 doan",
        "VI Good body" in page["trans"]
        and page.get("translate_error")
        and page.get("failed_paras") == 1,
        str({k: page.get(k) for k in ("translate_error", "failed_paras")}),
    )
    rep = Q.quality_report([page])
    check(
        "G1 bao cao: 'Doan chua dich' = 1, khong phai 0; do bao phu > 0",
        rep["untranslated_paragraphs"] == 1 and rep["coverage_pct"] > 0,
        f"{rep['untranslated_paragraphs']} {rep['coverage_pct']}",
    )
    res = {"tess_lang": "eng+vie", "degraded_layers": 2, "layer_error": "Error opening data file"}
    pg = {}
    G._ocr_meta(pg, res)
    check(
        "G1 _ocr_meta ghi ngon ngu OCR + lop bi loi",
        pg
        == {"ocr_lang": "eng+vie", "ocr_degraded": 2, "ocr_layer_error": "Error opening data file"},
    )


# ------------------------------------------------------------------ T5 identical fallback / names / ALL CAPS offline
check(
    "T5 _looks_like_names: dong tac gia (chu ky 'A.') = ten",
    T._looks_like_names("JOHN A. SMITH | MARY P. JONES"),
)
check(
    "T5 _looks_like_names: tieu de co 'AND/OF' = cau thuong",
    not T._looks_like_names("BAKER AND HOLLOWAY'S ESSENTIALS OF"),
)
with _isolate.tempdir() as d:
    tr = _mk_translator(d, libretranslate_url=LIBRE_URL)
    order = []
    with (
        patch.object(T, "_google_translate", side_effect=lambda t, s, dst: order.append("g") or t),
        patch.object(
            T,
            "_argos_translate",
            side_effect=lambda t, s, dst, terms=None: order.append("l") or "BẢN DỊCH",
        ),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),  # UIC: Libre an -> offline
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        out = tr.translate_raw("The essentials of clinical immunology", "en", "vi")
    check(
        "T5 cau thuong Google tra y nguyen -> thu offline, dung ban dich that",
        out == "BẢN DỊCH" and order == ["g", "l"],
        str(order),
    )
    with (
        patch.object(T, "_google_translate", side_effect=lambda t, s, dst: t),
        patch.object(T, "_libre_translate", side_effect=RuntimeError("off")),
        patch.object(T, "_argos_translate", side_effect=RuntimeError("off")),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        out = tr.translate_raw("The essentials of clinical immunology", "en", "vi")
    check(
        "T5 khong ai dich khac -> DUNG ban y nguyen cua Google (khong bao loi ca doan)",
        out.startswith("The essentials"),
        repr(out),
    )
    with (
        patch.object(T, "_google_translate", side_effect=RuntimeError("off")),
        patch.object(T, "_libre_translate", side_effect=RuntimeError("off")),
        patch.object(T, "_argos_translate", side_effect=lambda t, s, dst, terms=None, **_k: t),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        out = tr.translate_raw("ELSEVIER Saunders", "en", "vi")
    check(
        "T5 offline giu nguyen ten thuong hieu -> chap nhan (danh dau offline)",
        out == "ELSEVIER Saunders" and tr.last_provider == "argos",
    )
seen_in = []
from app import offline_mt as OMT  # noqa: E402

with patch.object(
    OMT,
    "translate",
    side_effect=lambda t, s, dst, terms=None, **_k: seen_in.append(t) or "Hướng dẫn lâm sàng",
):
    out = T._argos_translate("CLINICAL GUIDELINES", "en", "vi")
# B1: mau cu "SEVENTH EDITION" nay di qua luat an ban cua S4 (medical.py
# ~1241, G3 m-10) khong qua may dich -> doi mau, giu nguyen y dinh kiem tra.
check(
    "T5 offline: chu IN HOA dich ban viet thuong roi IN HOA lai",
    seen_in == ["Clinical guidelines"] and out == "HƯỚNG DẪN LÂM SÀNG",
    f"{seen_in} {out}",
)
seen_in.clear()
with patch.object(
    OMT,
    "translate",
    side_effect=lambda t, s, dst, terms=None, **_k: seen_in.append(t) or "Phiên bản thứ bảy",
):
    out = T._argos_translate("SEVENTH EDITION", "en", "vi")
check(
    "T5 offline: 'SEVENTH EDITION' -> 'ẤN BẢN THỨ BẢY' theo luat an ban (khong qua may dich)",
    seen_in == [] and out == "ẤN BẢN THỨ BẢY",
    f"{seen_in} {out}",
)
seen_in.clear()
with patch.object(
    OMT, "translate", side_effect=lambda t, s, dst, terms=None, **_k: seen_in.append(t) or "x"
):
    T._argos_translate("Normal text, OK.", "en", "vi")
check("T5 offline: chu thuong khong doi", seen_in == ["Normal text, OK."])


# ------------------------------------------------------------------ G2 GUI: Google can xac minh -> hop + trinh duyet NGAY
class _VStub:
    def __init__(self, url):
        self.translator = type(
            "TR", (), {"last_verification_url": url, "browser_verification_active": False}
        )()
        self.job_thread = type("TH", (), {"is_alive": lambda self: True})()
        self._job_pause = threading.Event()
        self._verified_once = False
        self.shown = []
        self.progress_label = type("L", (), {"config": lambda self, **k: None})()

    def _verify_dialog_open(self):
        return False

    def _m2_verify_nonblocking(self):
        return False  # FIXLIVE L1a: che do (1) Chi online (mac dinh) -> tam dung + hop nhu cu

    def _show_verification_dialog(self, url):
        self.shown.append(url)

    def set_status(self, *a):
        pass

    def t(self, key, **kw):
        return key


vs = _VStub("https://translate.google.com/m?sl=en&tl=vi&q=x")
G.App._check_mid_job_verification(vs)
check(
    "G2 giua dot: co URL xac minh -> TAM DUNG dot + mo hop xac minh ngay",
    vs.shown == ["https://translate.google.com/m?sl=en&tl=vi&q=x"] and vs._job_pause.is_set(),
)
G.App._check_mid_job_verification(vs)
check("G2 cung URL -> khong mo lap lai", len(vs.shown) == 1)
opened = []
if os.environ.get("DISPLAY") or os.name == "nt":  # Windows co man hinh, khong co bien DISPLAY (CI wintest #1: bo qua G2)
    import tkinter as tk

    class _VTk(tk.Tk):
        t = staticmethod(lambda key, **kw: i18n.get("vi", key, **kw))

        def log(self, *a):
            pass

        def __getattr__(self, name):
            if name.startswith("_verify") or name.startswith("_reopen"):
                return lambda *a, **k: None
            return (
                getattr(G.App, name).__get__(self)
                if hasattr(G.App, name)
                else super().__getattr__(name)
            )

    root = _VTk()
    root.withdraw()
    # realfix: _place_dialog -> _palette() doc self.settings (che do toi, UI pass D)
    root.settings = dict(G.config.DEFAULT_SETTINGS) if hasattr(G, "config") else {}
    root.translator = _VStub("u").translator
    with patch.object(
        G, "open_verification_in_browser", side_effect=lambda u: opened.append(u) or True
    ):
        try:
            G.App._show_verification_dialog(root, "https://translate.google.com/m?q=y")
        except Exception as e:  # noqa
            print("  (dialog)", type(e).__name__, e)
    check(
        "G2 hop xac minh hien -> TU mo trinh duyet he thong voi dung URL",
        opened == ["https://translate.google.com/m?q=y"],
        str(opened),
    )
    root.destroy()
else:
    print("[SKIP] G2 dialog Tk (khong co DISPLAY - chay duoi xvfb-run -a)")


# ------------------------------------------------------------------ K1 cooldown cu tu lan chay truoc + C1 URL Libre chet
with _isolate.tempdir() as d:
    tr = _mk_translator(d)
    tr.cooldown.mark_blocked("google", 3600)
    tr.reset_batch_flags()
    calls = []
    with (
        patch.object(
            T,
            "_google_translate",
            side_effect=lambda t, s, dst: calls.append("g") or "Xin chào bạn",
        ),
        patch.object(
            T, "_libre_translate", side_effect=lambda *a, **k: calls.append("l") or "x"
        ),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        out = tr.translate_raw("Hello my friend", "en", "vi")
    check(
        "K1 moi online con cooldown cu -> dot moi VAN goi that Google 1 lan",
        out == "Xin chào bạn" and calls == ["g"],
        str(calls),
    )
    tr.cooldown.mark_blocked("google", 3600)
    with (
        patch.object(T, "_google_translate", side_effect=AssertionError("khong goi")),
        patch.object(T, "_libre_translate", side_effect=AssertionError("khong goi")),
        patch.object(
            T, "_argos_translate", side_effect=lambda t, s, dst, terms=None, **_k: "Chào bạn của tôi"
        ),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        out = tr.translate_raw("Hello my friend", "en", "vi")
    check(
        "K1 trong dot, online dang cooldown -> offline VAN dich (khong E-NET-03)",
        out == "Chào bạn của tôi" and tr.last_provider == "argos",
    )
# ------------------------------------------------------------------ E1 loi tim ra boi e2e trang bia + trang ruot co bang
# E1a: "CD4 500-1500" khong duoc ghep thanh 4500 (truoc: E-NUM-01 -> ca trang rong)
check(
    "E1a so dinh chu (CD4) khong ghep hang nghin voi so sau",
    Q._numbers("CD4 500-1500 /uL") == ["4", "500", "1500"]
    and Q.check_numbers("CD4 count 500-1500 /uL", "Số lượng CD4 500-1500 /uL") == "",
)
check(
    "E1a hang nghin kieu Phap van ghep ('12 345 678', 'lieu 2 500 mg')",
    Q._numbers("1 000 mg và 12 345 678") == ["1000", "12345678"]
    and Q._numbers("liều 2 500 mg") == ["2500"],
)
check("E1a mat so that van bat", Q.check_numbers("Give 500 mg", "Cho 50 mg") != "")
# E1b: dong ten tac gia giu nguyen; tieu de/an ban KHONG bi coi la ten
for t, want in (
    ("JOHN A. SMITH | MARY P. JONES | PETER A.S.H. BROWN", True),
    ("HELEN R. MARSH | DAVID P. OKAFOR | ANNAM.J.K. VERHOEVEN", True),
    ("John A. Smith and Mary B. Jones", True),
    ("JOHN A. SMITH | MARY P. JONES | PETER A.S.H. BROWN —", True),
    ("— = 1", False),
    ("CLINICAL IMMUNOLOGY", False),
    ("SEVENTH EDITION", False),
    ("ELSEVIER Saunders", False),
    ("Take 2 tablets. Dr. A. Smith", False),
    ("Vitamin B. Complex", False),
    ("Hepatitis A. and B.", False),
):
    check(f"E1b _is_person_name_list({t!r}) == {want}", T._is_person_name_list(t) == want)
# E1c: ngon ngu tai lieu doan tren ca trang (truoc: dong ten dai nhat -> 'de')
cover = [
    "CHAPMAN AND HOLLIS'S",
    "ESSENTIALS OF",
    "CLINICAL",
    "IMMUNOLOGY",
    "HELEN R. MARSH | DAVID P. OKAFOR | ANNAM.J.K. VERHOEVEN",
    "SEVENTH EDITION with website",
    "NORTHGATE Medical",
]
check(
    "E1c _detect_doc_language(bia sach) == en (truoc: de)",
    T._detect_doc_language(cover) == "en",
    repr(T._detect_doc_language(cover)),
)
with _isolate.tempdir() as d:
    tr = _mk_translator(d)
    seen = []

    def para2(p, src, dst, glossary=None, specialty="general"):
        seen.append((p, src))
        return "VI " + p

    with patch.object(tr, "translate_paragraph", side_effect=para2):
        out = tr.translate_text("\n\n".join(cover), "auto", "vi")
    check(
        "E1c translate_text: moi doan gui src=en; dong ten tac gia KHONG gui dich, giu nguyen",
        all(sv == "en" for _, sv in seen)
        and cover[4] not in [p for p, _ in seen]
        and cover[4] in out.split("\n\n")
        and tr.last_failed_paragraphs == 0,
        repr(seen[:3]),
    )

    # E1d: ban dich hong (mat so) cua 1 dich vu -> thu dich vu KE TIEP
    calls = []

    def g_bad(text, src, dst):
        calls.append("google")
        return "Tiêm 50 mg"

    def libre_ok(text, src, dst, terms=None):  # UIC: Libre an -> dich vu ke tiep = offline
        calls.append("argos")
        return "Tiêm 500 mg"

    with (
        patch.object(T, "_google_translate", side_effect=g_bad),
        patch.object(T, "_argos_translate", side_effect=libre_ok),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),  # UIC: Libre an -> offline
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        tr2 = _mk_translator(d, translate_fallback=True, libretranslate_url=LIBRE_URL)
        tr2.reset_batch_flags()
        out = tr2.translate_paragraph("Inject 500 mg", "en", "vi")
    check(
        "E1d ban dich mat so cua Google -> tu thu offline, ket qua dung",
        out == "Tiêm 500 mg" and calls == ["google", "argos"],
        repr((out, calls)),
    )

    # E1e: moi dich vu deu cho ban hong -> doan giu goc, dem trung thuc, trang KHONG rong
    def para3(p, src, dst, glossary=None, specialty="general"):
        if "500" in p:
            raise RuntimeError("Thiếu số trong bản dịch (E-NUM-01)")
        return "VI " + p

    with patch.object(tr, "translate_paragraph", side_effect=para3):
        out = tr.translate_text("Give 500 mg now.\n\nRest well today.", "en", "vi")
    check(
        # FIXT (cong PC that 2026-11-30): doan bi KIEM TRA loai (mat so) nay dem la
        # "giu goc vi so lech" (last_rejected_*) - KHONG con la doan loi mang
        # (last_failed_paragraphs) vi gui lai y het se ra y het (khong tu thu lai).
        "E1e loi kiem tra ban dich (E-NUM-01) o 1 doan -> doan khac van dich, dem 1 doan giu goc",
        out == "Give 500 mg now.\n\nVI Rest well today."
        and tr.last_failed_paragraphs == 0
        and tr.last_rejected_units == 1
        and [k[1] for k in tr.last_rejected_items] == ["E-NUM-01"],
        repr((out, tr.last_failed_paragraphs, tr.last_rejected_units, tr.last_rejected_items)),
    )

# E1f: offline gate - viet tat bi doi hoa/thuong ("IgA" -> "Iga") khong phai chu sot
check(
    "E1f 'IgA'->'Iga' khong bi coi la chu chua dich; 'tetanus' sot that van bat",
    OQ.leftover_problems(
        "Serum IgA 0.8-4.0 g/L Absent in IgA deficiency",
        "IgA huyết thanh 0.8-4.0 g/L Không có trong thiếu hụt Iga",
        "en",
        "vi",
    )
    == []
    and OQ.leftover_problems("Give tetanus vaccine.", "Tiêm vắc-xin tetanus.", "en", "vi") != [],
)
# E1g: offline dong lan IN HOA + thuong -> ha tu IN HOA truoc khi dich
got = []
with patch("app.offline_mt.translate", side_effect=lambda t, s, d, terms=None, **_k: got.append(t) or t):
    T._argos_translate("SEVENTH EDITION with website", "en", "vi")
    T._argos_translate("CD4 and HIV in IgG", "en", "vi")
check(
    "E1g 'SEVENTH EDITION with website' -> 'Seventh Edition with website'; viet tat ngan giu nguyen",
    got == ["Seventh Edition with website", "CD4 and HIV in IgG"],
    repr(got),
)
# E1h: canh bao "giong het ban goc" khong ap cho ten tac gia / thuong hieu ngan
check(
    "E1h khong canh bao 'giong het' cho ten tac gia / 'ELSEVIER Saunders'; tieu de IN HOA chua dich van canh bao",
    not any("giống hệt" in w for w in Q.check_paragraph(cover[4], cover[4]))
    and not any("giống hệt" in w for w in Q.check_paragraph("ELSEVIER Saunders", "ELSEVIER Saunders"))
    and any(
        "giống hệt" in w for w in Q.check_paragraph("CLINICAL IMMUNOLOGY", "CLINICAL IMMUNOLOGY")
    ),
)
# E1i: bao cao en/fr: "Trang N:" va cau "viec app se lam" theo ngon ngu bao cao
from app import i18n as I18N  # noqa: E402

rep = Q.quality_report(
    [
        {
            "page_no": 0,
            "orig": "Hello world here.\n\nSecond para here.",
            "trans": "Xin chào.\n\nSecond para here.",
            "translate_error": True,
            "failed_paras": 1,
            "failed_chars": 17,
            "ocr_conf": 90,
            "warnings": ["Lỗi dịch: 1 đoạn chưa dịch được"],
        }
    ],
    next_action=I18N.get("vi", "report_next_retry"),
)
en = Q.format_report(rep, lang="en")
fr = Q.format_report(rep, lang="fr")
check(
    "E1i bao cao en/fr: tien to 'Page 1' + cau next_action dung ngon ngu",
    "  - Page 1: " in en
    and I18N.get("en", "report_next_retry") in en
    and "  - Page 1 : " in fr
    and I18N.get("fr", "report_next_retry") in fr
    and "Trang 1:" not in en,
)

# E1j: lan thu dau dot moi thanh cong -> mo lai dich vu cho cac doan sau
# UIC: LibreTranslate da AN HOAN TOAN -> dich vu online duy nhat la Google:
# cooldown cu cua Google (lan chay truoc) -> doan 1 dot moi van thu THAT Google,
# thanh cong -> doan 2 VAN dung Google (khong roi xuong offline).
with _isolate.tempdir() as d:
    tr = _mk_translator(d, translate_fallback=True, libretranslate_url=LIBRE_URL)
    tr.cooldown.mark_blocked("google", 3600)
    tr.reset_batch_flags()
    n = []
    with (
        patch.object(T, "_google_translate", side_effect=lambda t, s, dd: n.append(t) or "VI " + t),
        patch.object(T, "_argos_translate", side_effect=AssertionError("khong duoc roi xuong offline")),
        patch.object(T, "_libre_translate", side_effect=AssertionError("Libre da an")),
        patch.object(T, "_BROWSER_WORKER_BROKEN", True),
    ):
        a1 = tr.translate_raw("Hello my friend", "en", "vi")
        a2 = tr.translate_raw("Good morning to you", "en", "vi")
    check(
        "E1j cooldown cu: Google thu that thanh cong o doan 1 -> doan 2 VAN dung Google",
        a1 == "VI Hello my friend"
        and a2 == "VI Good morning to you"
        and len(n) == 2
        and not tr.cooldown.is_blocked("google"),
        repr((a1, a2, n)),
    )

from app import config as CFG  # noqa: E402

for url, want in (
    ("https://translate.argosopentech.com/", ""),
    ("http://libretranslate.de", ""),
    ("http://192.0.2.5:5000", "http://192.0.2.5:5000"),
):
    check(
        f"C1 nap cai dat: libretranslate_url {url} -> {want!r}",
        CFG._drop_dead_libre({"libretranslate_url": url})["libretranslate_url"] == want,
    )


print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
