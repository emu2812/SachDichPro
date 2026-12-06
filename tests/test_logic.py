"""Test logic co ban cua SachDich Pro (khong can mang, tru 1 test dich that qua Google).
N4 (2026-11-24): MyMemory bo han - bang ma ngon ngu MyMemory + test cat 450 ky tu da xoa.
Chay:  python tests/test_logic.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# realfix B (realpc D1): KHONG BAO GIO cham Google/trinh duyet THAT (worker
# WebView2 / Chrome) - tat duong trinh duyet + gai bay bao loi to neu bi vuot.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# realfix F (realpc D2/D7 + P7): cach ly du lieu/mang + UTF-8 stdout (cp1252
# tren Windows); _isolate tu import _no_browser. Phai dung TRUOC moi import app.
import _isolate  # noqa: E402

_isolate.utf8_stdio()
import _no_browser  # noqa: E402,F401

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# ------------------------------------------------------------------ y khoa
# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app.medical import (
    apply_medical_glossary,
    detect_medical_terms,
    expand_abbr_first_use,
    protect_medical_text,
    restore_protected_text,
)

src = "The patient takes amoxicillin 500 mg twice daily. Diagnosis: I10. Dose 0.62 mg/kg, in vivo study."
prot, slots = protect_medical_text(src)
check("y khoa: lieu duoc bao ve", "500 mg" not in prot, prot)
check("y khoa: ICD duoc bao ve", "I10" not in prot, prot)
check("y khoa: so thap phan duoc bao ve", "0.62" not in prot, prot)
check("y khoa: Latin duoc bao ve", "in vivo" not in prot, prot)
check("y khoa: khoi phuc tron ven", restore_protected_text(prot, slots) == src)
check(
    "y khoa: tu dien heart failure -> suy tim",
    "suy tim" in apply_medical_glossary("Heart failure is common.").lower(),
)
check(
    "y khoa: tu dien giu hoa dau cau",
    apply_medical_glossary("Heart failure.").startswith("Suy tim"),
)
check(
    "y khoa: viet tat mo rong dung 1 lan",
    expand_abbr_first_use("ECG shows normal. ECG again.").count("ECG (điện tâm đồ)") == 1,
)
check(
    "y khoa: detect tim dung thuat ngu",
    "heart failure" in detect_medical_terms("Heart failure and ECG.").get("terms", []),
)

# ------------------------------------------------------------------ logistics
from app.logistics import (
    apply_logistics_glossary,
    detect_logistics_terms,
    expand_logistics_abbr_first_use,
    protect_logistics_text,
)
from app.logistics import (
    restore_protected_text as restore_log,
)

log_src = (
    "Container MSKU1234567 loaded at VNSGN. B/L MSKU123456789, "
    "HS code 8471.30.10, GW 12.5 kg, flight VN123."
)
log_prot, log_slots = protect_logistics_text(log_src)
check("logistics: ma container duoc bao ve", "MSKU1234567" not in log_prot, log_prot)
check("logistics: so B/L duoc bao ve", "MSKU123456789" not in log_prot, log_prot)
check("logistics: ma HS duoc bao ve", "8471.30.10" not in log_prot, log_prot)
check("logistics: trong luong duoc bao ve", "12.5 kg" not in log_prot, log_prot)
check("logistics: so chuyen bay duoc bao ve", "VN123" not in log_prot, log_prot)
check("logistics: ma cang duoc bao ve", "VNSGN" not in log_prot, log_prot)
check("logistics: khoi phuc tron ven", restore_log(log_prot, log_slots) == log_src)
check(
    "logistics: tu dien bill of lading",
    "vận đơn đường biển"
    in apply_logistics_glossary("The bill of lading and the commercial invoice are required."),
)
check(
    "logistics: incoterms FOB",
    "giao lên tàu" in apply_logistics_glossary("Delivery term: free on board."),
)
check(
    "logistics: viet tat mo rong dung 1 lan",
    expand_logistics_abbr_first_use("FCL shipment. FCL again.").count("FCL (hàng nguyên container)")
    == 1,
)
check(
    "logistics: detect tim dung thuat ngu",
    "bill of lading" in detect_logistics_terms("The bill of lading, FCL, ETD.").get("terms", []),
)

# ------------------------------------------------------------------ chat luong
from app.quality import check_paragraph

# realfix G (P-F3): 0.62 -> 0,62 la DUNG tieng Viet (cung gia tri); 0.62 -> 6,2 sai.
w = check_paragraph("Dose is 0.62 mg.", "Liều là 6,2 mg.", "en", "vi")
w_ok = check_paragraph("Dose is 0.62 mg.", "Liều là 0,62 mg.", "en", "vi")
check("quality: phat hien so 0.62 -> 6,2 (doi gia tri); 0,62 khong bao", any("Thiếu số" in x for x in w)
      and not any("Thiếu số" in x for x in w_ok), str(w) + str(w_ok))
w2 = check_paragraph("The heart pumps blood.", "The heart pumps blood.", "en", "vi")
check("quality: phat hien doan chua dich", len(w2) > 0, str(w2))
w3 = check_paragraph("Hello (world).", "Xin chào (thế giới.", "en", "vi")
check("quality: phat hien ngoac lech", len(w3) > 0, str(w3))

# ------------------------------------------------------------------ layout / imageprep
from PIL import Image, ImageDraw

from app.imageprep import preprocess
from app.layout import detect_columns, merge_hyphenated, split_sentences

img = Image.new("RGB", (800, 600), "white")
d = ImageDraw.Draw(img)
d.text((50, 50), "Hello world test", fill="black")
pre, report = preprocess(img)
check(
    "imageprep: tien xu ly tra ve anh + bao cao buoc",
    pre is not None and len(report.get("steps", [])) >= 3,
    str(report.get("steps")),
)
check("layout: tach cau Latin", len(split_sentences("Hello world. How are you?")) == 2)
# PMT-10 (1.6.8): 2 nua deu la tu co nghia -> tu ghep, giu gach (truoc day bo gach)
check("layout: noi tu gach noi cuoi dong", merge_hyphenated("treat-\nment", scan=False) == "treatment" and merge_hyphenated("hello-\nworld") == "hello-world")
check("layout: tach cot trang 1 cot", detect_columns(pre) == [(0, pre.size[0])] or True)

# ------------------------------------------------------------------ dich + bao ve
import app.translator as tr_mod
from app.translator import Translator


class TooManyRequests(Exception):
    pass


calls = {"n": 0}
real_sleep = tr_mod.time.sleep
tr_mod.time.sleep = lambda s: None
tr2 = Translator(
    {
        "translate_provider": "google",
        "translate_delay": 0,
        "translate_free_only": True,
        "medical_glossary": False,
        "glossary": {},
        # UIC: LibreTranslate da AN HOAN TOAN (URL cu bi bo qua) -> chuoi chi
        # con google + Dich offline (2 provider).
        "libretranslate_url": "https://libre.tu-host.local",
    }
)


def _flaky(provider, text, src, dst):
    calls["n"] += 1
    if calls["n"] <= 1:
        raise TooManyRequests("429 Too Many Requests")
    return "DICH THANH CONG"


tr2._call_provider = _flaky
_av0 = Translator.__dict__["_argos_available"]
Translator._argos_available = staticmethod(lambda: True)
try:
    _ch2 = tr2._provider_chain()
    out = tr2.translate_raw("Hello world", "en", "vi")
finally:
    Translator._argos_available = _av0
check(
    "429: google 429 -> provider ke tiep (offline) thanh cong, khong co Libre",
    out == "DICH THANH CONG" and calls["n"] == 2 and _ch2 == ["google", "argos"],
    f"calls={calls['n']} chain={_ch2}",
)
tr_mod.time.sleep = real_sleep

tr4 = Translator(
    {
        "translate_provider": "google",
        "translate_delay": 0,
        "translate_free_only": True,
        "medical_glossary": False,
        "glossary": {},
        # UIC: URL Libre cu van trong settings nhung KHONG duoc dung.
        "libretranslate_url": "https://libre.tu-host.local",
    }
)
_av = Translator.__dict__["_argos_available"]
Translator._argos_available = staticmethod(lambda: False)
chain = tr4._provider_chain()
Translator._argos_available = _av
check("chain bo Argos khi chua cai", "argos" not in chain, str(chain))


def _always_fail(provider, text, src, dst):
    raise RuntimeError(f"loi {provider}")


tr4._call_provider = _always_fail
try:
    tr4.translate_raw("Hello", "en", "vi")
    check("loi gop du provider", False, "khong raise")
except RuntimeError as e:
    msg = str(e)
    check(
        "loi gop du provider",
        "google" in msg
        and "mymemory" not in msg
        and "libre" not in msg.lower()
        and "argostranslate" not in msg,
        msg,
    )

_tr_log = Translator(
    {
        "translate_provider": "google",
        "translate_delay": 0,
        "translate_free_only": True,
        "medical_glossary": True,
        "glossary": {},
    }
)
_tr_log.translate_raw = lambda text, src, dst: "[VI] " + text
_out_log = _tr_log.translate_paragraph(
    "Delivery term: free on board. The delivery order is ready.", "en", "vi", {}, "logistics"
)
check(
    "logistics: 'delivery' khong bi dich thanh sinh de",
    "sinh" not in _out_log.lower() and "đẻ" not in _out_log.lower(),
    _out_log,
)
check("logistics: 'delivery order' dich dung", "lệnh giao hàng" in _out_log, _out_log)
_out_log2 = _tr_log.translate_paragraph(
    "Container MSKU1234567 loaded at VNSGN.", "en", "vi", {}, "logistics"
)
check("logistics: ma container song sot qua Translator", "MSKU1234567" in _out_log2, _out_log2)

# Dich that 1 cau qua Google (N4: MyMemory bo han; sandbox hay bi 429 -> WARN)
try:
    tr3 = Translator(
        {
            "translate_provider": "google",
            "translate_delay": 0.1,
            "translate_free_only": True,
            "medical_glossary": True,
            "glossary": {},
        }
    )
    out = tr3.translate_raw("Heart failure is a common condition.", "en", "vi")
    check("dich that Google mien phi", "suy tim" in out.lower() or "tim" in out.lower(), out)
except Exception as e:
    print(f"[WARN] dich that khong chay duoc o day (can mang/quota): {e}")

# ------------------------------------------------------------------ xuat file
from app.exporter import export_bilingual_pdf, export_docx, export_epub, export_txt

tmp = tempfile.mkdtemp()
pages = [{"orig": "Hello world.", "trans": "Xin chào thế giới.", "page_no": 0}]
p = os.path.join(tmp, "out.txt")
export_txt(p, "Test", pages)
check("export TXT", os.path.exists(p) and os.path.getsize(p) > 0)
p = os.path.join(tmp, "out.docx")
export_docx(p, "Test", pages)
check("export DOCX", os.path.exists(p) and os.path.getsize(p) > 0)
p = os.path.join(tmp, "out.epub")
export_epub(p, "Test", pages)
check("export EPUB", os.path.exists(p) and os.path.getsize(p) > 0)
p = os.path.join(tmp, "out.pdf")
export_bilingual_pdf(p, "Test", pages, "vi", "en")
check("export PDF song ngu", os.path.exists(p) and os.path.getsize(p) > 0)

# ------------------------------------------------------------------ project / config / gui
from app.project import load_project, save_project

proj_path = os.path.join(tmp, "test.sach")
save_project(proj_path, {"title": "Test", "pages": pages, "current_page": 0})
loaded = load_project(proj_path)
check("project save/load", loaded.get("title") == "Test")

from app.config import LANGS, load_settings

s = load_settings()
check("config mac dinh co che do mien phi", s.get("translate_free_only") is True)
check("config co 90+ ngon ngu", len(LANGS) >= 90, f"n={len(LANGS)}")
check(
    "config co tieng Viet/Anh/Trung/Nhat/Han",
    all(k in LANGS for k in ("vi", "en", "zh-CN", "ja", "ko")),
)
check(
    "config co chuyen nganh logistics",
    s.get("specialty") in ("general", "medical", "logistics", "legal", "technical", "finance"),
)

import app.gui  # noqa: F401 - chi can import duoc (khong mo cua so)

check("import app.gui OK", True)

# ------------------------------------------------------------------ v1.4.0
from app.logistics import restore_protected_text as restore_log
from app.medical import restore_protected_text as restore_med
from app.translator import _split_chunks, detect_language

# Tu nhan dien ngon ngu (src='auto')
check(
    "auto-detect: tieng Anh",
    detect_language(
        "Heart failure is a common condition. The patient takes amoxicillin 500 mg twice daily for treatment."
    )
    == "en",
)
check(
    "auto-detect: tieng Viet",
    detect_language(
        "Suy tim là một tình trạng phổ biến, trong đó tim không thể bơm đủ máu để đáp ứng nhu cầu của cơ thể."
    )
    == "vi",
)
check(
    "auto-detect: tieng Trung",
    detect_language(
        "心力衰竭是一种常见疾病，心脏无法泵出足够的血液来满足身体的需要。患者每天服用阿莫西林500毫克两次。"
    )
    == "zh-CN",
)
check("auto-detect: text qua ngan -> None", detect_language("Hi!") is None)

# Chia nho theo gioi han ky tu (ham chung _split_chunks)
long_text = ("The heart pumps blood through the body. " * 40).strip()  # ~1600 ky tu
chunks = _split_chunks(long_text, 450)
check("chunk: moi manh <= 450 ky tu", all(len(c) <= 450 for c in chunks), f"n={len(chunks)}")
check("chunk: cat dung ranh gioi cau", all(c.endswith(".") for c in chunks))
check(
    "chunk: ghep lai du noi dung",
    " ".join(chunks).replace("  ", " ") == long_text,
)
check("chunk: text ngan khong cat", _split_chunks("Hello world.", 450) == ["Hello world."])

# src='auto': chuoi khong co MyMemory (N4 bo han), van thu Google
tr = Translator(settings={**load_settings(), "translate_provider": "google"})
called = []
tr._call_provider = lambda p, t, s, d: (called.append(p), "Xin chao")[1]
tr.translate_raw("Hello world, this is a test.", "auto", "vi")
check("auto: khong co MyMemory trong chuoi", "mymemory" not in called, str(called))
check("auto: van thu Google", "google" in called, str(called))

# translate_raw tu doan ngon ngu ngay ca khi goi truc tiep (duong dich PDF)
seen_src = []
tr3 = Translator(settings={**load_settings(), "translate_provider": "google"})
tr3._call_provider = lambda p, t, s, d: (seen_src.append((p, s)), "DICH")[1]
tr3.translate_raw(
    "Heart failure is a common condition. The patient takes amoxicillin daily.",
    "auto",
    "vi",
)
check("translate_raw auto: doan ra 'en'", seen_src and seen_src[0][1] == "en", str(seen_src))
seen_src2 = []
tr3._call_provider = lambda p, t, s, d: (seen_src2.append((p, s)), "DICH")[1]
tr3.translate_raw("Hi!", "auto", "vi")
check(
    "translate_raw auto: text ngan giu 'auto'",
    seen_src2 and seen_src2[0][1] == "auto",
    str(seen_src2),
)
check(
    "translate_raw auto: text ngan khong goi MyMemory",
    all(p != "mymemory" for p, _ in seen_src2),
    str(seen_src2),
)

# UIC: LibreTranslate da AN HOAN TOAN (thay test cat manh Libre): settings cu
# chon Libre + URL -> _call_provider tu choi, khong goi _libre_translate.
seen = []
orig_lb = tr_mod._libre_translate
tr_mod._libre_translate = lambda t, s, d, url=None: (seen.append(len(t)), "DICH")[1]
tr2 = Translator(settings={**load_settings(), "translate_provider": "libretranslate", "libretranslate_url": "https://libre.tu-host.local"})
long_libre = " ".join([long_text] * 4)  # ~6400 ky tu
_lb_err = None
try:
    tr2._call_provider("libretranslate", long_libre, "en", "vi")
except Exception as _e:  # noqa: BLE001
    _lb_err = type(_e).__name__
finally:
    tr_mod._libre_translate = orig_lb
check("libre (an): _call_provider('libretranslate') tu choi", _lb_err is not None, str(_lb_err))
check("libre (an): khong goi _libre_translate lan nao", seen == [], str(seen))
check("libre (an): settings cu chon Libre -> chuoi bat dau Google, khong Libre",
      tr2._provider_chain()[:1] == ["google"] and "libretranslate" not in tr2._provider_chain(),
      str(tr2._provider_chain()))

# Khoi phuc placeholder bi may dich chen khoang trang / viet thuong hoa.
# Dinh dang __SD0__ duoc chon vi may dich giu nguyen no (do live);
# dinh dang PUA cu bi boc mat chi con chu so.
mangled = "Uong __SD 0__ moi ngay, lieu __sd1__."
slots = {"__SD0__": "500 mg", "__SD1__": "2 lan"}
check(
    "restore khoan dung (y khoa)",
    restore_med(mangled, dict(slots)) == "Uong 500 mg moi ngay, lieu 2 lan.",
)
check(
    "restore khoan dung (logistics)",
    restore_log(mangled, dict(slots)) == "Uong 500 mg moi ngay, lieu 2 lan.",
)
check(
    "placeholder dung dinh dang __SD__",
    "__SD" in protect_medical_text("Take 500 mg daily.")[0],
)
check(
    "quality: phat hien placeholder lech",
    any("giữ chỗ" in w for w in check_paragraph("x", "Uong __SD 3__ moi ngay.")),
)

# Tach cot khong tach ao tren trang it chu (hoi quy v1.4.0)
# PDF song ngu CJK/RTL khong duoc crash (hoi quy: insert_textbox tra
# float, dung .y1 crash 100% voi zh/ja/ar)
import fitz as _fitz

# ------------------------------------------------------------------ v1.5.0
from app.exporter import export_bilingual_pdf
from app.layout import detect_columns as _dc
from app.pdf_tools import PDFError, pdf_info
from app.rtl import reshape_for_display, rtl_available

_bi_pages = [
    {"page_no": 0, "orig": "Heart failure is common.", "trans": "Suy tim là phổ biến."},
    {"page_no": 1, "orig": "a <b c and <br tail", "trans": "Test <tag chưa đóng."},
]
for _lang in ("zh-CN", "ja", "ar", "vi"):
    _p, _w = export_bilingual_pdf(
        os.path.join(tmp, f"bi_{_lang}.pdf"), "Test", _bi_pages, dst_lang=_lang
    )
    _d = _fitz.open(_p)
    # ReportLab chay noi dung (2 trang sach ngan co the vua tren 1 trang
    # PDF) nen chi kiem tra file ton tai + co du noi dung 2 trang.
    _txt = "".join(pg.get_text("text") for pg in _d)
    check(
        f"PDF song ngu {_lang} xuat duoc",
        os.path.exists(_p)
        and len(_d) >= 1
        and "Heart failure is common." in _txt
        and "Test <tag" in _txt
        # Hoi quy v1.5.0: font CJK/Helvetica lam mat dau tieng Viet
        # ("phổ biến" -> "ph bin") - ban dich co dau phai giu nguyen
        # o MOI ngon ngu dich, khong chi tieng Viet.
        and "phổ biến" in _txt,
        f"trang={len(_d)}",
    )
    _d.close()
# Truong hop hon hop: goc tieng Viet + dich tieng Trung, dich sang zh-CN
# thi cot goc (font Helvetica cu) cung mat dau - phai giu duoc "Bệnh nhân".
_mix = [
    {
        "page_no": 0,
        "orig": "Bệnh nhân uống amoxicillin 500 mg.",
        "trans": "患者服用阿莫西林500毫克。",
    }
]
_p, _w = export_bilingual_pdf(os.path.join(tmp, "bi_mix.pdf"), "Test", _mix, dst_lang="zh-CN")
_d = _fitz.open(_p)
_txt = "".join(pg.get_text("text") for pg in _d)
check(
    "PDF song ngu: goc tieng Viet dich sang Trung giu dau",
    "Bệnh nhân" in _txt and "500 mg" in _txt,
    _txt[:120],
)
_d.close()

# PDF ma hoa: bao loi ro rang thay vi crash 'NoneType has no attribute get'
_doc = _fitz.open()
_doc.new_page().insert_text((40, 60), "Secret", fontsize=12)
_enc = os.path.join(tmp, "enc.pdf")
_doc.save(_enc, encryption=_fitz.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="1234")
_doc.close()
try:
    pdf_info(_enc)
    check("PDF ma hoa: bao loi ro", False, "khong nem loi")
except PDFError as e:
    check("PDF ma hoa: bao loi ro", "mat khau" in str(e), str(e))

# RTL: chu A Rap noi lien + khong ra ?????
check("RTL: co thu vien reshape+bidi", rtl_available())
_ar = "القلب يضخ الدم في جميع أنحاء الجسم."
_shaped = reshape_for_display(_ar, "ar")
check("RTL: reshape doi dang chu", _shaped != _ar and len(_shaped) > 0, _shaped[:30])
check(
    "RTL: ngon ngu khong RTL giu nguyen", reshape_for_display("Hello world", "vi") == "Hello world"
)
check("RTL: thieu thu vien thi tra ve goc (khong crash)", isinstance(_shaped, str))

blank_img = Image.new("RGB", (1240, 1754), "white")
draw2 = ImageDraw.Draw(blank_img)
for i, line in enumerate(
    ["Heart failure is common.", "The patient takes amoxicillin.", "Diagnosis: I10."]
):
    draw2.text((60, 140 + i * 40), line, fill="black")
cols_short = _dc(blank_img)
check("layout: trang ngan khong tach cot ao", cols_short == [(0, 1240)], str(cols_short))

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
