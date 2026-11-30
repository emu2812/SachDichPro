"""FIXJ-P (v1.6.7): lop to vang OCR o muc Chuan - goi ocr_engine.ocr_page THAT.

C0  (FIXJ-S phat hien, sua GOC o ocr_engine): tu co chu/so ma conf <= 0 / None / NaN
    PHAI vao low_conf_words (truoc day chi `0 < conf < min_conf` -> 'pg/kg' conf 0.0
    tu '5 μg/kg' khong vang = sai lieu x10^6 im lang). Anh that (fixtures/
    fixjp_conf0_real.png, chu DejaVu 46pt), Tesseract that, cai dat MAC DINH.
M3  (AUDIT_FIXHI M-3): mac dinh src_lang='auto' -> luat he chu (ΒΜΙ ΤΒ ΚΟ ΝΥΗΑ рос Ⅱ)
    phai co hieu luc: dung ngon ngu DA NHAN DIEN; khong nhan dien duoc -> che do chat
    nhat theo chu viet chu dao cua trang; KHONG BAO GIO thay chu.
Chi thay ENGINE OCR (_ocr_page_impl) o M3 bang ket qua co dinh; lop to vang
(ocr_vlm.flag_standard, _strict_script_flags) chay that.
"""
import copy
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

from app import config, ocr_engine, ocr_vlm  # noqa: E402

PASSED = TOTAL = 0
FAILS = []


def check(name, ok, info=""):
    global PASSED, TOTAL
    TOTAL += 1
    if ok:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} :: {str(info)[:300]}")


S = copy.deepcopy(config.DEFAULT_SETTINGS)
print("mac dinh: src_lang =", S.get("src_lang"), "| ocr_read_mode =", S.get("ocr_read_mode"),
      "| ocr_min_conf =", S.get("ocr_min_conf"))
check("mac dinh that: src_lang='auto'", S.get("src_lang") == "auto", S.get("src_lang"))

# ---------------- C0: tu conf <= 0 -------------------------------------------------
_wcl = getattr(ocr_engine, "_word_conf_low", None)
if callable(_wcl):
    for w, want in [({"text": "pg/kg", "conf": 0.0}, True), ({"text": "IL-1B", "conf": -1}, True),
                    ({"text": "mg", "conf": None}, True), ({"text": "mg", "conf": math.nan}, True),
                    ({"text": "mg", "conf": "x"}, True), ({"text": "mg", "conf": 59.9}, True),
                    ({"text": "mg", "conf": 60}, False), ({"text": "mg", "conf": 96}, False),
                    ({"text": ".", "conf": 0.0}, False), ({"text": "—", "conf": -1}, False),
                    ({"text": "", "conf": 0}, False)]:
        check(f"C0 _word_conf_low({w!r}) == {want}", _wcl(w, 60) == want, _wcl(w, 60))
else:
    check("C0 ocr_engine._word_conf_low ton tai", False, "khong co (ma cu)")

try:
    from PIL import Image

    IMG = Image.open(os.path.join(ROOT, "tests", "fixtures", "fixjp_conf0_real.png")).convert("RGB")
    TESS = config.find_tesseract(S)
except Exception as e:  # noqa: BLE001
    IMG, TESS = None, None
    print("INFO khong mo duoc anh/tesseract:", e)

if IMG is not None and TESS:
    _orig_fs = ocr_vlm.flag_standard
    for lang in ("en", "auto"):
        for iso in (True, False):
            # iso=True: tat lop ocr_vlm (FIXJ-S da chan rieng o do) -> chung minh sua GOC
            # o ocr_engine; iso=False: duong that day du.
            if iso:
                ocr_vlm.flag_standard = lambda blocks, lang=None: []
            try:
                res = ocr_engine.ocr_page(IMG, lang, copy.deepcopy(S), TESS)
            finally:
                ocr_vlm.flag_standard = _orig_fs
            low = list(res.get("low_conf_words") or [])
            zero = [w["text"] for b in res.get("blocks") or [] for w in b.get("words") or []
                    if any(ch.isalnum() for ch in str(w.get("text") or ""))
                    and not (isinstance(w.get("conf"), (int, float)) and w["conf"] > 0)]
            tag = f"{lang}{'/chi ocr_engine' if iso else '/duong that'}"
            print(f"INFO [{tag}] tu conf<=0: {zero} | low_conf_words: {low}")
            check(f"C0 [{tag}] anh that co it nhat 1 tu conf<=0 (dieu kien ca thu)", bool(zero), zero)
            miss = [t for t in zero if t not in low]
            check(f"C0 [{tag}] MOI tu conf<=0 deu vang", zero and not miss, miss)
            if lang == "en":
                check(f"C0 [{tag}] 'pg/kg' (doc nham 5 μg/kg) vang neu Tesseract doc ra",
                      "pg/kg" not in zero or "pg/kg" in low, low)
else:
    check("C0 can Tesseract + anh fixture", False, "thieu")

# ---------------- M3: 'auto' va homoglyph -----------------------------------------
TOK = ["ΒΜΙ", "ΤΒ", "ΚΟ", "ΝΥΗΑ", "рос", "Ⅱ"]
BODY = ("The patient was examined in the clinic and the value was recorded "
        "carefully by the nurse during the morning visit")


def fake_impl(detected, tok, body=BODY, lang_words=None):
    words = [{"text": t, "conf": 96.0} for t in (lang_words or body.split())] + [{"text": tok, "conf": 96.0}]
    text = " ".join(w["text"] for w in words)

    def _impl(img, src_lang, settings, tesseract_cmd=None, progress=None):
        return {"text": text, "avg_conf": 96.0, "blocks": [{"text": text, "conf": 96.0, "words": words,
                                                            "bbox": [0, 0, 10, 10]}],
                "low_conf_words": [], "warnings": [], "ocr_lang_detected": detected}
    return _impl, text


_orig_impl = ocr_engine._ocr_page_impl
try:
    for det in ("en", None):
        for tok in TOK:
            impl, text = fake_impl(det, tok)
            ocr_engine._ocr_page_impl = impl
            res = ocr_engine.ocr_page(None, "auto", copy.deepcopy(S), None)
            low = res.get("low_conf_words") or []
            check(f"M3 auto (nhan dien={det}) '{tok}' conf 96 -> VANG", tok in low, low)
            check(f"M3 auto (nhan dien={det}) '{tok}' KHONG bi thay chu", res["text"] == text
                  and res["blocks"][0]["words"][-1]["text"] == tok, res["text"][-30:])
            if det is None:
                ok_words = [w for w in BODY.split() if w in low]
                check(f"M3 che do chat nhat: chu Latin thuong KHONG vang ({tok})", not ok_words, ok_words)
    # doi chung: trang chu dao Hy Lap / Nga (khong nhan dien) -> khong to vang hang loat
    for nm, words in (("Hy Lap", "Ο ασθενής εξετάστηκε στην κλινική και η τιμή καταγράφηκε προσεκτικά".split()),
                      ("Nga", "Пациент был осмотрен в клинике и значение записано очень тщательно".split())):
        impl, text = fake_impl(None, "ΚΟ" if nm == "Hy Lap" else "рос", lang_words=words)
        ocr_engine._ocr_page_impl = impl
        res = ocr_engine.ocr_page(None, "auto", copy.deepcopy(S), None)
        low = res.get("low_conf_words") or []
        check(f"M3 doi chung trang {nm} (khong nhan dien): khong vang hang loat", len(low) <= 1, low)
    # doi chung: trang tieng Viet nhan dien 'vi' van giu luat cu
    impl, text = fake_impl("vi", "ΒΜΙ", lang_words="Bệnh nhân được khám tại phòng khám và chỉ số được ghi lại".split())
    ocr_engine._ocr_page_impl = impl
    res = ocr_engine.ocr_page(None, "auto", copy.deepcopy(S), None)
    check("M3 auto nhan dien 'vi': 'ΒΜΙ' vang", "ΒΜΙ" in (res.get("low_conf_words") or []),
          res.get("low_conf_words"))
finally:
    ocr_engine._ocr_page_impl = _orig_impl

# ---------------- m-4: thieu de_lexicon -> log 1 lan (khong im lang) ------------------
_chk = getattr(ocr_engine, "_de_lexicon_check_once", None)
if callable(_chk):
    _logs = []
    _le0 = ocr_engine._log_event
    ocr_engine._log_event = lambda *a, **k: _logs.append(a)
    _saved = sys.modules.get("app.de_lexicon", "__none__")
    try:
        ocr_engine._DE_LEX_CHECKED.clear()
        check("m4 co de_lexicon: True, khong log", _chk() is True and not _logs, _logs)
        ocr_engine._DE_LEX_CHECKED.clear()
        sys.modules["app.de_lexicon"] = None  # gia lap ban dong goi thieu module
        r1, r2 = _chk(), _chk()
        check("m4 thieu de_lexicon: False + log E-OCR-02 dung 1 lan",
              r1 is False and r2 is False and len(_logs) == 1 and _logs[0][1] == "E-OCR-02", _logs)
    finally:
        ocr_engine._log_event = _le0
        if _saved == "__none__":
            sys.modules.pop("app.de_lexicon", None)
        else:
            sys.modules["app.de_lexicon"] = _saved
        ocr_engine._DE_LEX_CHECKED.clear()
else:
    check("m4 ocr_engine._de_lexicon_check_once ton tai", False, "khong co (ma cu)")

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    sys.exit(1)
