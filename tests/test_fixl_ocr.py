"""FIXL-S (G3k P14-P17, 2026-11-28): test CO DINH lop to vang OCR - ham THAT app.ocr_vlm
(flag_standard = Chuan, merge_into_result/decide_tokens = Ky nhat S/C/standard, replace_ok) va
duong THAT ocr_engine.ocr_page (cai dat MAC DINH; chi thay bo doc Tesseract bang ket qua co dinh).

P15: ca 38 dang lan chu-so / don vi cua G3k K4-B (11 dang truoc day lot o conf 96: 'S00', '2S', 'mg/dI',
     'mI', 'lU/mL', 'pq/mL', 'I0', 'I5', 'O5', 'lV', 'O.l') + S/s/B/Z/G trong so co ngu canh lieu
     ('S00 mg', '1S0 mg', 'B0 mg', 'S00mg') + don vi I<->l ('mEq/I', 'µI', 'mmoI/L', 'mlU/mL', 'fI')
     -> VANG o Chuan va Ky nhat, KHONG BAO GIO thay.
P14: greek_ascii_flag 'IkB-a', 'B-sheet', 'B-Laktam', 'k-light', 'a-actin' ... -> vang.
P16: '131I', 'O157:H7', '150lb', '5l' (tu ke tiep khong la don vi) -> KHONG vang; '5l mg' -> VAN vang.
P17: Ky nhat luat C: VLM doc 'mcg' ma OCR 'meg' (khong co so truoc) -> vang.
FIXN (G3l M-3): '25 µg' doc thanh '25 pg' (Courier, conf 94-95) -> 'pg' sau so LUON vang, khong thay.

Chay:  python tests/test_fixl_ocr.py   ->  "PASSED n/m"
"""

import copy
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, ocr_engine  # noqa: E402
from app import ocr_vlm as V  # noqa: E402

passed, failed = [], []
LANGS4 = ("en", "fr", "vi", "de")
LANGS7 = ("en", "fr", "vi", "de", "es", "it", "pt")
_HAS_NEXT = "next_tok" in inspect.signature(V.digit_confusable_flag).parameters


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    if not cond:
        print(f"[FAIL] {name} {extra}")


def dcf(tok, prev=None, nxt=None):
    return V.digit_confusable_flag(tok, prev, nxt) if _HAS_NEXT else V.digit_confusable_flag(tok, prev)


def std(tok, lang, conf=96.0, before="The", after="dose"):
    blocks = [{"text": f"{before} {tok} {after}", "words": [{"text": before, "conf": 96}, {"text": tok, "conf": conf},
                                                          {"text": after, "conf": 96}]}]
    return tok in V.flag_standard(blocks, lang)


def mk(words):
    bl = [{"text": " ".join(w for w, _ in words), "words": [{"text": w, "conf": c} for w, c in words]}]
    return {"text": bl[0]["text"], "blocks": bl, "low_conf_words": [w for w, c in words if 0 < c < 60],
            "warnings": []}


def kn(words, vlm, lang, rule="S", tok=None, pre_flag=True):
    """Ky nhat nhu app (ocr_page: flag_standard truoc second_read) -> (thay?, vang?, text giu nguyen?)."""
    res = mk(words)
    if pre_flag:
        res["low_conf_words"] += [x for x in V.flag_standard(res["blocks"], lang) if x not in res["low_conf_words"]]
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, rule)
    return bool(st["replaced"]), tok in new["low_conf_words"], new["text"] == res["text"]


# ------------------------------------------------------------------ P15: 38 dang G3k K4-B (tok, tu truoc, dang dung)
G3K_DC = [("1O", None, "10"), ("5O0", None, "500"), ("l0", None, "10"), ("O.5", None, "0.5"), ("rng", "5", "mg"),
          ("rnL", "10", "mL"), ("rneg", "25", "mcg"), ("meg", "25", "mcg"), ("kq", "70", "kg"), ("mg/kq", "5", "mg/kg"),
          ("I0", "5", "10"), ("I5", "x", "15"), ("I0mg", None, "10mg"), ("O5", "dose", "05"), ("mg/dI", "5", "mg/dL"),
          ("mI", "10", "mL"), ("lU/mL", "5", "IU/mL"), ("lV", "give", "IV"), ("S00", "give", "500"),
          ("2S", "give", "25"), ("1OO", None, "100"), ("O,5", None, "0,5"), ("l,5", None, "1,5"), ("5OO", None, "500"),
          ("1.Omg", None, "1.0mg"), ("l2.5", None, "12.5"), ("rnmol/L", "3", "mmol/L"), ("\u00b5rnol/L", "3", "\u00b5mol/L"),
          ("rnU/L", "40", "mU/L"), ("pq/mL", "5", "pg/mL"), ("nq/mL", "5", "ng/mL"), ("rnEq/L", "140", "mEq/L"),
          ("cc/kq", "5", "cc/kg"), ("rng/m2", "100", "mg/m2"), ("mcq", "25", "mcg"), ("rnin", "10", "min"),
          ("O.l", None, "0.1"), ("OO1", None, "001")]
assert len(G3K_DC) == 38
for ocr, prv, true in G3K_DC:
    before = prv or "The"
    for lg in LANGS7:
        for c in (99, 96, 91, 75):
            check(f"P15 Chuan[{lg}] '{before} {ocr} dose' conf{c} -> vang", std(ocr, lg, c, before))
    for lg in LANGS4:
        for rule in ("S", "C", "standard"):
            r, y, same = kn([(before, 96), (ocr, 96), ("dose", 96)], f"{before} {ocr} dose", lg, rule, ocr)
            check(f"P15 KyNhat-{rule}[{lg}] {ocr!r} vlm=giong -> vang, khong thay", y and not r and same)
            r, y, same = kn([(before, 96), (ocr, 96), ("dose", 96)], f"{before} {true} dose", lg, rule, ocr)
            check(f"P15 KyNhat-{rule}[{lg}] {ocr!r} vlm=dung({true!r}) -> vang, KHONG thay", y and not r and same)
    for lg in ("en", "fr", "vi"):
        check(f"P15 replace_ok({ocr!r}->{true!r}) False", not V.replace_ok(ocr, true, lg))

# coordinator: S/s/B/Z/G trong so dung truoc DON VI + don vi I<->l + duong dung l<->I
P15_EXTRA = [("S00", "mg"), ("1S0", "mg"), ("2S", "mg"), ("B0", "mg"), ("S0", "mcg"), ("2SO", "mg"), ("1Z", "mg"),
             ("G0", "mg"), ("S.5", "mg"), ("2s", "mL"), ("S00mg", "daily"), ("1S0mg/kg", "daily"), ("2Smcg", "daily"),
             ("mg/dI", "daily"), ("mI", "daily"), ("dI", "daily"), ("lU/mL", "daily"), ("lU", "daily"),
             ("mlU/mL", "daily"), ("klU", "daily"), ("mEq/I", "daily"), ("mmol/I", "daily"), ("g/I", "daily"),
             ("\u00b5I", "daily"), ("\u03bcI", "daily"), ("uI", "daily"), ("mmoI/L", "daily"), ("\u00b5moI/L", "daily"),
             ("fI", "daily"), ("nI", "daily"), ("mg/dI,", "daily"), ("(mI)", "daily"), ("lV", "daily"), ("lM", "daily"),
             ("pq", "daily"), ("5l", "mg"), ("10l", "mL")]
for tok, nxt in P15_EXTRA:
    prv = "5" if tok in ("pq",) else "give"
    check(f"P15x digit_confusable_flag({tok!r}, {prv!r}, {nxt!r}) True", bool(dcf(tok, prv, nxt)))
    for lg in LANGS7:
        for c in (99, 96):
            check(f"P15x Chuan[{lg}] '{prv} {tok} {nxt}' conf{c} -> vang", std(tok, lg, c, prv, nxt))
    for lg in LANGS4:
        for rule in ("S", "C"):
            r, y, same = kn([(prv, 96), (tok, 96), (nxt, 96)], f"{prv} {tok} {nxt}", lg, rule, tok)
            check(f"P15x KyNhat-{rule}[{lg}] {tok!r} -> vang, khong thay", y and not r and same)
# do that probe_l_real (Tesseract 5.3.4/5.5.4, Times/Courier MS core): '10 1U', '5000 1U/mL', '1 g 1V', 'Give l g',
# 'Na 140 mEq/I' (conf 75-87, truoc day KHONG vang), 'mEg/I' (DejaVu)
P15_REAL = [("10", "1U", "now"), ("5000", "1U/mL,", "insulin"), ("g", "1V", "now"), ("Give", "l", "g"),
            ("Give", "I", "mg"), ("take", "O", "mL"), ("140", "mEq/I.", "Give"), ("140", "mEg/I.", "Give"),
            ("90", "mg/dI,", "urea"), ("and", "2S-mg", "at"), ("5", "mmoI/L,", "drink"), ("10", "mI", "per"), ("2.1", "mlU/L,", "Na")]
for prv, tok, nxt in P15_REAL:
    check(f"P15r digit_confusable_flag({tok!r}, {prv!r}, {nxt!r}) True", bool(dcf(tok, prv, nxt)))
    for lg in LANGS4:
        for c in (96, 87, 75):
            check(f"P15r Chuan[{lg}] '{prv} {tok} {nxt}' conf{c} -> vang", std(tok, lg, c, prv, nxt))
        for rule in ("S", "C"):
            r, y, same = kn([(prv, 96), (tok, 87), (nxt, 96)], f"{prv} {tok} {nxt}", lg, rule, tok)
            check(f"P15r KyNhat-{rule}[{lg}] {tok!r} -> vang, khong thay", y and not r and same)
for prv, tok, nxt in (("lead", "1V", "and"), ("insulin", "1U", None), ("then", "I", "am"), ("type", "O", "blood"),
                      ("group", "O", "Rh"), ("ECG", "V1", "lead"), ("I", "I", "think")):
    check(f"P15r-NEG digit_confusable_flag({tok!r}, {prv!r}, {nxt!r}) False", not dcf(tok, prv, nxt))
# doi chung am P15 (ma / ky hieu / don vi dung / tu thuong) - tu ke tiep la don vi hoac 'dose'
P15_NEG = [("B12", "mcg"), ("B6", "mg"), ("S1", "dose"), ("S2", "mg"), ("G3", "dose"), ("HLA-B27", "dose"),
           ("HLA-B5701", "dose"), ("IL-17B", "dose"), ("G6PD", "dose"), ("1st", "dose"), ("2nd", "dose"),
           ("IgG1", "mg"), ("CYP2D6", "dose"), ("SO4", "mg"), ("H2SO4", "mg"), ("2S", "configuration"), ("5s", "later"),
           ("1990s", "the"), ("MI", "dose"), ("CI", "dose"), ("pI", "dose"), ("mL", "dose"), ("ml", "dose"), ("IU", "dose"),
           ("mIU/mL", "dose"), ("UI", "dose"), ("mUI/mL", "dose"), ("dL", "dose"), ("mg/dL", "dose"), ("mmol/l", "dose"),
           ("I", "have"), ("In", "2005"), ("Il", "dose"), ("Io", "dose"), ("IO", "dose"), ("lO", "dose"), ("Ol", "dose"),
           ("Ul", "dose"), ("IV", "dose"), ("IM", "dose"), ("ln", "dose"), ("SS", "mg"), ("BB", "mg"),
           ("131I", "therapy"), ("123I", "scan"), ("125I", "seeds"), ("O157:H7", "was"), ("O104:H4", "was"),
           ("150lb", "weight"), ("2lb", "weight"), ("5l", "per"), ("10l", "of"), ("2l", "per"), ("150lb,", "fluid"),
           ("O2", "dose"), ("I2", "dose"), ("CO2", "mg"), ("SpO2", "dose"), ("B-cell", "dose"), ("Grade", "2S")]
for tok, nxt in P15_NEG:
    check(f"P15-NEG digit_confusable_flag({tok!r}, 'the', {nxt!r}) False", not dcf(tok, "the", nxt))
    for lg in LANGS4:
        check(f"P15-NEG Chuan[{lg}] 'the {tok} {nxt}' conf96 -> KHONG vang", not std(tok, lg, 96, "the", nxt))
# P16 doan y khoa thuong (G3k K4-E): 0 vang o conf 96
TEXT = ("The patient had CO2 retention with SpO2 of 88% on room air and HbA1c of 7.2% at baseline. "
        "Fig. 5a shows the T2-weighted MRI; 131I therapy was given for Graves disease after the IL-6 and CD4 "
        "counts were reviewed. Vitamin B12 and D3 were supplemented. PaO2/FiO2 ratio was 180 and pO2 was 60 mmHg. "
        "Blood group O+ and HLA-B27 positive. Weight 150lb, fluid intake 2l per day. Stage cT2N0M0, L4-L5 disc. "
        "E. coli O157:H7 was isolated. The B-cell and T-cell counts and D-dimer were normal; B-lines on ultrasound. "
        "Le patient a reçu 5 mg de warfarine. Bệnh nhân dùng 500 mg paracetamol mỗi 6 giờ.")
toks = TEXT.split()
for lg in ("en", "fr", "vi"):
    y = V.flag_standard([{"text": TEXT, "words": [{"text": t, "conf": 96} for t in toks]}], lg)
    check(f"P16 doan y khoa thuong [{lg}] conf96: 0 vang", y == [], f"{y}")

# ------------------------------------------------------------------ P14 greek
P14_POS = [("IkB-a", "I\u03baB-\u03b1"), ("IkB", "I\u03baB"), ("IkBa", "I\u03baB\u03b1"), ("IKB-a", "I\u03baB-\u03b1"),
           ("IkB-B", "I\u03baB-\u03b2"), ("lkB-a", "I\u03baB-\u03b1"), ("B-sheet", "\u03b2-sheet"),
           ("B-sheets", "\u03b2-sheets"), ("B-pleated", "\u03b2-pleated"), ("B-Faltblatt", "\u03b2-Faltblatt"),
           ("B-Laktam", "\u03b2-Laktam"), ("B-Laktamase", "\u03b2-Laktamase"), ("B-Laktam-Antibiotika", None),
           ("B-lattamici", "\u03b2-lattamici"), ("B-Karotin", "\u03b2-Karotin"), ("k-light", "\u03ba-light"),
           ("a-actin", "\u03b1-actin"), ("a-MSH", "\u03b1-MSH"), ("B-defensin", "\u03b2-defensin"),
           ("a-crystallin", "\u03b1-crystallin"), ("a-gliadin", "\u03b1-gliadin"), ("B-tryptase", "\u03b2-tryptase"),
           ("B-alanine", "\u03b2-alanine"), ("B-lipotropin", "\u03b2-lipotropin"), ("a-keto", "\u03b1-keto"),
           ("B-gal", "\u03b2-gal"), ("a-gal", "\u03b1-gal"), ("anti-IkB-a", None), ("IkB-a-dependent", None),
           ("NF-kB/IkB", None), ("B\u2013sheet", "\u03b2\u2013sheet"), ("B-lactam", "\u03b2-lactam"),
           ("a-helix", "\u03b1-helix"), ("NF-kB", "NF-\u03baB")]
for ocr, true in P14_POS:
    check(f"P14 greek_ascii_flag({ocr!r}) True", V.greek_ascii_flag(ocr))
    for lg in LANGS7:
        check(f"P14 Chuan[{lg}] {ocr!r} conf96 -> vang", std(ocr, lg))
    for lg in LANGS4:
        for rule in ("S", "C", "standard"):
            r, y, same = kn([("Use", 96), (ocr, 96), ("now", 96)], f"Use {true or ocr} now", lg, rule, ocr)
            check(f"P14 KyNhat-{rule}[{lg}] {ocr!r} -> vang, KHONG thay", y and not r and same)
    if true:
        for lg in ("en", "fr", "vi"):
            check(f"P14 replace_ok({ocr!r}->{true!r}) False", not V.replace_ok(ocr, true, lg))
P14_NEG = ["F-actin", "G-actin", "f-actin", "g-actin", "D-alanine", "d-alanine", "L-alanine", "d-gal", "D-gal",
           "a-light", "B-light", "light", "sheet", "B-cell", "PDGF-B", "Ikb", "IKB", "ikb", "keto", "T-sheet",
           "A-actin", "X-linked", "A-line", "C-reactive"]
for neg in P14_NEG:
    check(f"P14-NEG greek_ascii_flag({neg!r}) False", not V.greek_ascii_flag(neg))
    for lg in LANGS4:
        check(f"P14-NEG Chuan[{lg}] {neg!r} conf96 -> KHONG vang", not std(neg, lg, 96, "The", "now"))

# ------------------------------------------------------------------ P17 Ky nhat luat C: don vi doc khac
for ocr, vlm in (("meg", "mcg"), ("rnL", "mL"), ("mI", "mL"), ("kq", "kg")):
    for lg in LANGS4:
        for c in (96, 75):
            r, y, same = kn([("Give", 96), (ocr, c), ("today", 96)], f"Give {vlm} today", lg, "C", ocr)
            check(f"P17 KyNhat-C[{lg}] {ocr!r} conf{c} vlm={vlm!r} -> vang, khong thay", y and not r and same)
            r, y, same = kn([("Give", 96), (ocr, c), ("today", 96)], f"Give {vlm} today", lg, "S", ocr)
            check(f"P17 KyNhat-S[{lg}] {ocr!r} conf{c} vlm={vlm!r} -> vang, khong thay", y and not r and same)

# ------------------------------------------------------------------ AUDIT: 'S00' cuoi khoi, 'mg' o khoi sau
# flag_standard xet tu ke tiep theo CA trang, decide_tokens chi trong khoi -> Ky nhat KHONG duoc bo vang.
for rule in ("S", "C", "standard"):
    for c in (96, 50):
        for vlm in ("Give 500\nmg now", "Give S00\nmg now"):
            res = {"text": "Give S00\nmg now", "warnings": [], "low_conf_words": [],
                   "blocks": [{"text": "Give S00", "words": [{"text": "Give", "conf": 96}, {"text": "S00", "conf": c}]},
                              {"text": "mg now", "words": [{"text": "mg", "conf": 96}, {"text": "now", "conf": 96}]}]}
            res["low_conf_words"] += V.flag_standard(res["blocks"], "en")
            new, st = V.merge_into_result(res, V.vlm_clean(vlm), "en", 60, rule)
            check(f"AUDIT ranh gioi khoi KyNhat-{rule} conf{c} vlm={vlm!r}: 'S00' van vang, khong thay",
                  "S00" in new["low_conf_words"] and not st["replaced"] and new["text"] == res["text"],
                  f"{new['low_conf_words']} {st['replaced']}")

# ------------------------------------------------------------------ FIXN (G3l M-3): 'µg' doc thanh 'pg'
# Do that G3l (Tesseract 5.3.4 + 5.5.4, Courier New sach): '25 µg' -> '25 pg' conf 94.1 / 95.4, KHONG vang
# -> sai lieu x10^6 ngam. 'pg' sau so / dinh so / 'pg/...' -> VANG o Chuan va Ky nhat, KHONG BAO GIO thay.
M3_POS = [("25", "pg", "IV"), ("25", "pg", "daily"), ("100", "pg/mL", "BNP"), ("give", "25pg", "now"),
          ("5", "pg/kg/min", "infusion"), ("0.5", "pg.", "Then"), ("(25", "pg)", "daily"), ("30", "pg", "MCH")]
for prv, tok, nxt in M3_POS:
    check(f"M3 digit_confusable_flag({tok!r}, {prv!r}, {nxt!r}) True", bool(dcf(tok, prv, nxt)))
    for lg in LANGS7:
        for c in (99, 95.4, 94.1, 75):
            check(f"M3 Chuan[{lg}] '{prv} {tok} {nxt}' conf{c} -> vang", std(tok, lg, c, prv, nxt))
    for lg in LANGS4:
        for rule in ("S", "C", "standard"):
            for vlm_tok in (tok, tok.replace("pg", "\u00b5g"), tok.replace("pg", "mg")):
                r, y, same = kn([(prv, 96), (tok, 95), (nxt, 96)], f"{prv} {vlm_tok} {nxt}", lg, rule, tok)
                check(f"M3 KyNhat-{rule}[{lg}] {tok!r} vlm={vlm_tok!r} -> vang, KHONG thay", y and not r and same)
for alt in ("\u00b5g", "\u03bcg", "mcg", "mg", "ng"):
    for lg in ("en", "fr", "vi"):
        check(f"M3 replace_ok('pg'->{alt!r}) False", not V.replace_ok("pg", alt, lg))
# doi chung am: 'pg' KHONG co so dung truoc (so trang 'pg 25', ten rieng) -> khong vang; 'PG'/'PGE1' -> khong
for prv, tok, nxt in (("see", "pg", "25"), ("the", "PG", "level"), ("give", "PGE1", "now"), ("the", "pgp", "pump")):
    check(f"M3-NEG digit_confusable_flag({tok!r}, {prv!r}, {nxt!r}) False", not dcf(tok, prv, nxt))
    for lg in LANGS4:
        check(f"M3-NEG Chuan[{lg}] '{prv} {tok} {nxt}' conf96 -> KHONG vang", not std(tok, lg, 96, prv, nxt))
# 'ng' / 'pmol' (don vi that hay gap: ng/mL, FT4 pmol/L) -> KHONG vang them (quyet dinh FIXN, xem REPORT_FIXN)
for prv, tok in (("5", "ng/mL"), ("15", "pmol/L"), ("90", "fL")):
    for lg in LANGS4:
        check(f"M3-NEG Chuan[{lg}] '{prv} {tok}' conf96 -> KHONG vang", not std(tok, lg, 96, prv, "daily"))

# ------------------------------------------------------------------ duong THAT ocr_engine.ocr_page (mac dinh)
_FIXED = []


def _fake_impl(img, src_lang, settings, tesseract_cmd=None, progress=None):
    """Chi thay BO DOC (Tesseract); ket qua di qua lop to vang THAT cua ocr_page."""
    words = copy.deepcopy(_FIXED)
    return {"text": " ".join(w["text"] for w in words), "blocks": [{"text": " ".join(w["text"] for w in words),
                                                                   "words": words}],
            "low_conf_words": [w["text"] for w in words if 0 < float(w["conf"]) < 60], "warnings": [],
            "engine": "tesseract"}


_orig_impl = ocr_engine._ocr_page_impl
ocr_engine._ocr_page_impl = _fake_impl
try:
    settings = copy.deepcopy(config.DEFAULT_SETTINGS)
    check("mac dinh ocr_read_mode = standard (Chuan)", str(settings.get("ocr_read_mode", "standard")) == "standard")
    PAGE = [("Give", 96), ("S00", 96), ("mg", 96), ("then", 96), ("5", 96), ("mg/dI", 96), ("and", 96), ("10", 96),
            ("mI", 96), ("of", 96), ("lU/mL", 96), ("lV", 96), ("IkB-a", 96), ("B-sheet", 96), ("B-Laktam", 96),
            ("131I", 96), ("therapy", 96), ("E.", 96), ("coli", 96), ("O157:H7", 96), ("Weight", 96), ("150lb,", 96),
            ("intake", 96), ("2l", 96), ("per", 96), ("day", 96), ("B12", 96), ("mcg", 96), ("HLA-B27", 96), ("MI", 96)]
    for lg in ("en", "fr", "vi", "de", "auto"):
        _FIXED[:] = [{"text": t, "conf": c} for t, c in PAGE]
        res = ocr_engine.ocr_page(None, lg, settings, None)
        low = res.get("low_conf_words") or []
        for t in ("S00", "mg/dI", "mI", "lU/mL", "lV", "IkB-a", "B-sheet", "B-Laktam"):
            check(f"ocr_page[{lg}] mac dinh: {t!r} vang", t in low, f"low={low}")
        for t in ("131I", "O157:H7", "150lb,", "2l", "B12", "mcg", "HLA-B27", "MI", "Give", "mg"):
            check(f"ocr_page[{lg}] mac dinh: {t!r} KHONG vang", t not in low, f"low={low}")
        check(f"ocr_page[{lg}] chu giu nguyen", res["text"] == " ".join(t for t, _ in PAGE))
    # FIXN (G3l M-3): dong OCR THAT cua G3l (Courier New sach, Tesseract 5.5.4) - '25 pg' conf 95.4
    PAGE_M3 = [("Give", 96), ("25", 96), ("pg", 95.4), ("IV", 96), ("now.", 96), ("BNP", 96), ("100", 96),
               ("pg/mL", 94.1), ("ferritin", 96), ("30", 96), ("ng/mL", 96)]
    for lg in ("en", "fr", "vi", "de", "auto"):
        _FIXED[:] = [{"text": t, "conf": c} for t, c in PAGE_M3]
        res = ocr_engine.ocr_page(None, lg, settings, None)
        low = res.get("low_conf_words") or []
        for t in ("pg", "pg/mL"):
            check(f"M3 ocr_page[{lg}] mac dinh: {t!r} vang", t in low, f"low={low}")
        for t in ("Give", "IV", "BNP", "ng/mL"):
            check(f"M3 ocr_page[{lg}] mac dinh: {t!r} KHONG vang", t not in low, f"low={low}")
        check(f"M3 ocr_page[{lg}] chu giu nguyen", res["text"] == " ".join(t for t, _ in PAGE_M3))
finally:
    ocr_engine._ocr_page_impl = _orig_impl

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    sys.exit(1)
