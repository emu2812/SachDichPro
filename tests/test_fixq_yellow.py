"""FIXQ (2026-11-28, user 18:58 "loi OCR / dich nho ... BAT BUOC phai boi vang de tim thay"; 19:13 vang thua
khong tinh la loi): test CO DINH cho lop to vang moi - ham THAT, cai dat MAC DINH.

A. OCR (app.ocr_vlm.fixq_flag qua flag_standard = Chuan, merge_into_result = Ky nhat S/C/standard, va duong THAT
   ocr_engine.ocr_page - chi thay bo doc Tesseract bang ket qua co dinh lay tu lan doc THAT cua FIXQ/G3l/FIXL-S):
   (1) '150 mg and mg at night' (mat so 25) -> 'mg' vang; (7) '25 at night' (mat don vi) -> '25' vang;
   (2) 'Give l g V1 now' -> 'V1' vang, 'leads V1 to V4' (ECG) khong vang; (3) 'meg' dung rieng vang;
   (4) fr '10 Ul' / 'mUl/mL' vang; (5) '70 ke', 'give | tab', '1: 1:1000' vang;
   (6) vi 'màng phối' (phổi), 'thủy dưới' (thùy), 'thùy đậu' (thủy), 'phái' (phải), 'tỉnh mạch' vang;
   'phối hợp', 'thủy đậu', 'thùy dưới' (dung) khong vang. Ky nhat: 0 lan thay token.
(Phan B - to vang doan dich nghi sai - CHUA dua vao 1.6.7, xem final/FIXQ/backlog_B/.)

Chay:  python tests/test_fixq_yellow.py  ->  "PASSED n/m"
"""

import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, ocr_engine, review_nav  # noqa: E402
from app import ocr_vlm as V  # noqa: E402

passed, failed = [], []
# chay duoc ca tren ma CU (do do): ham chua co -> coi nhu "khong vang" (FAIL), khong crash
_FQ = getattr(V, "fixq_flag", lambda *a, **k: False)
LANGS4 = ("en", "fr", "vi", "de")


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    if not cond:
        print(f"[FAIL] {name} {extra}")


def blocks_of(text, conf=96.0):
    ws = text.split()
    return [{"text": text, "words": [{"text": w, "conf": conf} for w in ws]}]


def std_low(text, lang):
    return V.flag_standard(blocks_of(text), lang)


def kn(text, vlm, lang, rule):
    words = text.split()
    bl = [{"text": text, "words": [{"text": w, "conf": 96.0} for w in words]}]
    res = {"text": text, "blocks": bl, "low_conf_words": [], "warnings": []}
    res["low_conf_words"] += [x for x in V.flag_standard(res["blocks"], lang) if x not in res["low_conf_words"]]
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, rule)
    return new["low_conf_words"], len(st["replaced"]), new["text"] == text


def yellow_spans(text, low):
    return [text[s:e] for s, e, *_ in review_nav.page_items({"orig": text, "low_words": low})]


# ------------------------------------------------------------------ A. OCR - dong OCR THAT (log FIXQ/FIXL-S/G3l)
# (chu OCR, dung, token PHAI vang, token KHONG duoc vang, ngon ngu)
POS = [
    ("Give 500 mg orally, then 150 mg and mg at night.", "25 mg", ["mg"], [], ("en",)),
    ("Give 500 mg orally, then 150. mg and 25 at 'night.", "25 mg at", ["25"], [], ("en",)),
    ("Heparin 5000 IU/mL, insulin 10 1U, TSH 2.1 mlU/L, Na. 140 mEq | Give l g V1 now;", "1 g IV", ["V1", "|"], [],
     ("en",)),
    ("Give 5 mg/kg IV, 70 ke adult, 25 pg daily.", "70 kg", ["ke"], ["IV"], ("en",)),
    ("Adrenaline 1: 1:1000 0.5 mL IM: give | tab ash.", "1:1000 / 1 tab", ["1:", "|"], [], ("en",)),
    ("Adrenaline 1: 1000. 0. 5. mL IM; give 1 tab qo", "1:1000", ["1:"], [], ("en",)),
    ("Then 25 meg daily and meg once.", "mcg", ["meg"], [], ("en",)),
    ("Héparine 5000 Ul/mL, insuline 10 Ul, puis 5 mUl/mL.", "UI", ["Ul/mL,", "Ul,", "mUl/mL."], [], ("fr",)),
    ("Viêm phổi thùy dưới, tràn dịch màng phối, áp xe phối và nhiễm khuẩn.", "phổi", ["phối,", "phối"], ["phổi"],
     ("vi",)),
    ("Viêm phổi thủy dưới phải; thùy đậu ở trẻ em.", "thùy / thủy", ["thủy", "thùy"], [], ("vi",)),
    ("Tràn dịch màng phổi phái; tiêm tỉnh mạch 5 mg.", "phải / tĩnh", ["phái;", "tỉnh"], [], ("vi",)),
    # FIXQ probe_q_real (logs/probe_before) - dong OCR THAT con lot truoc FIXQ
    ("drink 10 mL per.kg. Heparin 5000 units.", "per kg", ["per.kg."], [], ("en",)),
    ("insulin, 10 units. -{CD-10 110; 150.9, 024.4; heparin", "ICD-10 I10 I50.9 O24.4", ["110;", "150.9,", "024.4;"],
     [], ("en",)),
    ("insulin 10. units. I¢D-10 110, 150.9; \u201c024; 4; heparin 5000.", "ICD-10", ["150.9;", "4;"], [], ("en",)),
    ("insulin 10. units. 160-10 110, 150.9, \u201c024; 4; heparin", "ICD-10", ["150.9,", "4;"], [], ("en",)),
    ("ST elevation in Jeads V1 to V4;", "leads", ["Jeads"], ["V1"], ("en",)),
    ("then 150 mg and 25 mg_at night.", "mg at", ["mg_at"], [], ("en",)),
    ("10: \u201c10; TSH 2. 1 mIU/L, ferritin", "2.1", ["2."], [], ("en",)),
    ("2 mg/kg/h; temperature 38.5.°C. Give", "38.5 °C", ["38.5.°C."], [], ("en",)),
    ("Hépärine 5000 UT /mL, insuline", "UI", ["UT"], [], ("fr",)),
    ("Phối hợp thuốc; cần nặng 70 kg;", "cân nặng", ["cần"], ["Phối"], ("vi",)),
]
NEG = [
    ("ST elevation in leads V1 to V4; give 300 mg aspirin.", ["V1", "V4;", "mg"], ("en",)),
    ("Dose (mg) per kg; report the dose in mg per day.", ["(mg)", "mg"], ("en",)),
    ("Morphine 2.5 mg IV every 4 h; max 15 mg per day.", ["mg", "IV"], ("en",)),
    ("Phối hợp thuốc; thủy đậu ở trẻ em; thùy trán; phổi phải; tĩnh mạch; động mạch.",
     ["Phối", "thủy", "thùy", "phải;", "tĩnh", "động"], ("vi",)),
    ("Insuline 10 UI, glycémie 90 mg/dL, 1 comprimé matin.", ["UI,", "mg/dL,"], ("fr",)),
    ("See page 25 and table 3 at the end.", ["25", "3"], ("en",)),
    ("Patients need care and Jones said so; the ICD codes are listed.", ["Jones", "need"], ("en",)),
    ("Give 2.5 mg orally; 10 patients enrolled.", ["2.5", "10"], ("en",)),
    ("Cân nặng 70 kg; cần theo dõi.", ["Cân", "cần"], ("vi",)),
]
for text, true, must, mustnot, langs in POS:
    for lg in langs:
        low = std_low(text, lg)
        for t in must:
            check(f"A Chuan[{lg}] {text[:40]!r}: {t!r} vang (dung: {true})", t in low, f"low={low}")
        for t in mustnot:
            check(f"A Chuan[{lg}] {text[:40]!r}: {t!r} KHONG vang", t not in low, f"low={low}")
        for t in must:
            check(f"A GUI to vang [{lg}] {t!r} hien vang trong o soat", any(t.strip(V._PUNCT_STRIP) in y
                                                                            for y in yellow_spans(text, low)))
        for rule in ("S", "C", "standard"):
            for vlm in (text, text.replace(must[0], true.split()[0]) if must else text):
                lw, nrep, same = kn(text, vlm, lg, rule)
                for t in must:
                    check(f"A KyNhat-{rule}[{lg}] {t!r} vang (vlm={'giong' if vlm == text else 'dung'})",
                          t in lw, f"low={lw}")
                check(f"A KyNhat-{rule}[{lg}] 0 lan thay, chu giu nguyen", nrep == 0 and same)
for text, mustnot, langs in NEG:
    for lg in langs:
        low = std_low(text, lg)
        for t in mustnot:
            check(f"A NEG Chuan[{lg}] {text[:40]!r}: {t!r} KHONG vang", t not in low, f"low={low}")

# ham truc tiep (ranh gioi)
check("A fixq '(mg)' tieu de khong vang", not _FQ("(mg)", "Dose", "per"))
check("A fixq 'mg' sau '25' khong vang", not _FQ("mg", "25", "daily"))
check("A fixq 'mg' dau trang (khong co tu truoc) vang", _FQ("mg", None, "daily"))
check("A fixq 'mg' sau 'in' khong vang", not _FQ("mg", "in", "per"))
check("A fixq 'V1' sau 'lead' khong vang", not _FQ("V1", "lead", "shows"))
check("A fixq 'V2' sau 'mg' vang", _FQ("V2", "mg", None))
check("A fixq 'V1' + 'now' vang", _FQ("V1", "Give", "now"))
check("A fixq '¦' vang", _FQ("\u00a6", "give", "tab"))
check("A fixq '|tab' vang", _FQ("|tab", "give", "q8h"))
check("A fixq 'ke' khong sau so khong vang ('ke' tu thuong)", not _FQ("ke", "the", "word"))
check("A fixq 'mg/ke' vang", _FQ("mg/ke", "5", None))
check("A fixq '1:' + 'Patients' khong vang", not _FQ("1:", "Step", "Patients"))
check("A fixq 'meg' dau dong vang", _FQ("meg", None, None))
check("A fixq 'MEG' (viet tat) khong vang", not _FQ("MEG", "the", "scan"))
check("A fixq '3' sau 'table' + 'at' khong vang", not _FQ("3", "table", "at"))
check("A replace_ok giu: Ky nhat khong thay token fixq ('meg'->'mcg')",
      kn("Then meg once", "Then mcg once", "en", "S")[1] == 0)

# duong THAT ocr_engine.ocr_page (cai dat mac dinh, chi thay bo doc)
_FIXED = []


def _fake_impl(img, src_lang, settings, tesseract_cmd=None, progress=None):
    words = copy.deepcopy(_FIXED)
    t = " ".join(w["text"] for w in words)
    return {"text": t, "blocks": [{"text": t, "words": words}],
            "low_conf_words": [w["text"] for w in words if 0 < float(w["conf"]) < 60], "warnings": [],
            "engine": "tesseract"}


_orig_impl = ocr_engine._ocr_page_impl
ocr_engine._ocr_page_impl = _fake_impl
try:
    settings = copy.deepcopy(config.DEFAULT_SETTINGS)
    check("A mac dinh ocr_read_mode = standard", str(settings.get("ocr_read_mode", "standard")) == "standard")
    for text, true, must, mustnot, langs in POS:
        for lg in langs + ("auto",):
            _FIXED[:] = [{"text": w, "conf": 96.0} for w in text.split()]
            res = ocr_engine.ocr_page(None, lg, settings, None)
            low = res.get("low_conf_words") or []
            for t in must:
                if lg == "auto" and langs == ("vi",):
                    continue  # auto co the nhan dien khac 'vi' - luat (6) van chay theo chu (xem duoi)
                check(f"A ocr_page[{lg}] mac dinh {t!r} vang", t in low, f"low={low}")
            check(f"A ocr_page[{lg}] chu giu nguyen", res["text"] == text)
    _FIXED[:] = [{"text": w, "conf": 96.0} for w in "tràn dịch màng phối và áp xe".split()]
    res = ocr_engine.ocr_page(None, "auto", settings, None)
    check("A ocr_page[auto] 'phối' vang", "phối" in (res.get("low_conf_words") or []), res.get("low_conf_words"))
finally:
    ocr_engine._ocr_page_impl = _orig_impl

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
