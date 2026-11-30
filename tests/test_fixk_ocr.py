"""FIXK-S (G3j F5-F8, 2026-11-28): test CO DINH lop to vang OCR - ham THAT app.ocr_vlm
(flag_standard = Chuan, merge_into_result/decide_tokens = Ky nhat S/C/standard, replace_ok)
va duong THAT ocr_engine.ocr_page (cai dat MAC DINH; chi thay bo doc Tesseract bang ket qua co
dinh - lop to vang KHONG mock).

F5: greek_ascii_flag bat dang GHEP (moi gach noi, moi doan, so dung truoc, anti-/pro-, -induced,
    '/IL-6') + goc moi (globin, reductase, estradiol, hydroxylase, arrestin, actinin, iduronidase,
    SMA, GPI, D-glucan, de/it). 76 doi chung am FIXJ-S2 van KHONG vang.
F6: chu O/o/l/I lan trong so ('1O', '5O0', 'l0', 'O.5') va don vi 'rn' thay 'm' ('rng', 'rnL',
    'rnmol', 'rncg', '/rng') -> vang MOI conf, khong bao gio thay; '25 meg', 'mg/kq'.
F7: conf NaN / inf / khong phai so -> vang.
F8: 'Y1-receptor', 'f-block', 'd-block' khong vang; 'f-blocker', 'B-block', 'Y-receptor' van vang.

Chay:  python tests/test_fixk_ocr.py   ->  "PASSED n/m"
"""

import copy
import decimal
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import config, ocr_engine  # noqa: E402
from app import ocr_vlm as V  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    if not cond:
        print(f"[FAIL] {name} {extra}")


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


LANGS4 = ("en", "fr", "vi", "de")
LANGS7 = ("en", "fr", "vi", "de", "es", "it", "pt")

# ------------------------------------------------------------------ F5: 26 ca G3j (chu OCR, chu dung)
G3J = [("anti-TNF-a", "anti-TNF-\u03b1"), ("TNF-a-induced", "TNF-\u03b1-induced"), ("TNF-a/IL-6", "TNF-\u03b1/IL-6"),
       ("IL-1B/IL-6", "IL-1\u03b2/IL-6"), ("NF-kB-dependent", "NF-\u03baB-dependent"),
       ("IFN-y-producing", "IFN-\u03b3-producing"), ("pro-IL-1B", "pro-IL-1\u03b2"), ("5a-reductase", "5\u03b1-reductase"),
       ("17b-estradiol", "17\u03b2-estradiol"), ("11B-hydroxylase", "11\u03b2-hydroxylase"),
       ("B-D-glucan", "\u03b2-D-glucan"), ("a-L-iduronidase", "\u03b1-L-iduronidase"),
       ("a-1-antitrypsin", "\u03b1-1-antitrypsin"), ("B-globin", "\u03b2-globin"), ("a-globin", "\u03b1-globin"),
       ("B2-GPI", "\u03b22-GPI"), ("a-SMA", "\u03b1-SMA"), ("B-arrestin", "\u03b2-arrestin"),
       ("a-actinin", "\u03b1-actinin"), ("TNF\u2013a", "TNF\u2013\u03b1"), ("B\u2013blocker", "\u03b2\u2013blocker"),
       ("B\u2212blocker", "\u03b2\u2212blocker"), ("a-Rezeptor", "\u03b1-Rezeptor"),
       ("B-Rezeptorenblocker", "\u03b2-Rezeptorenblocker"), ("B-bloqueante", "\u03b2-bloqueante"),
       ("B-bloccante", "\u03b2-bloccante")]
# them: moi loai gach, dang so dung truoc khac, goc moi, dau cau dinh
EXTRA = [("TNF\u2014a", "TNF\u2014\u03b1"), ("TNF\u2012a", "TNF\u2012\u03b1"), ("B\uff0dblocker", "\u03b2\uff0dblocker"),
         ("IL\u22121B", "IL\u22121\u03b2"), ("17b-HSD", "17\u03b2-HSD"), ("11b-HSD2", "11\u03b2-HSD2"),
         ("5a-DHT", "5\u03b1-DHT"), ("3b-hydroxysteroid", "3\u03b2-hydroxysteroid"), ("5a-reductase-2", "5\u03b1-reductase-2"),
         ("17B-oestradiol", "17\u03b2-oestradiol"), ("5a-réductase", "5\u03b1-réductase"), ("5a-Reduktase", "5\u03b1-Reduktase"),
         ("B-Adrenozeptor", "\u03b2-Adrenozeptor"), ("non-B-blocker", "non-\u03b2-blocker"),
         ("anti-IFN-y", "anti-IFN-\u03b3"), ("IL-1B-mediated", "IL-1\u03b2-mediated"),
         ("TGF-B1/Smad", "TGF-\u03b21/Smad"), ("(anti-TNF-a)", "(anti-TNF-\u03b1)"), ("TNF-a/IL-1B,", "TNF-\u03b1/IL-1\u03b2,"),
         ("anti-TNFa", "anti-TNF\u03b1"), ("B-globins", "\u03b2-globins"), ("a-thalassemia-trait", "\u03b1-thalassemia-trait"),
         ("C/EBP-a-dependent", "C/EBP-\u03b1-dependent"), ("B-1,3-D-glucan", "\u03b2-1,3-D-glucan")]
for ocr, true in G3J + EXTRA:
    check(f"F5 greek_ascii_flag({ocr!r}) True", V.greek_ascii_flag(ocr))
    for lg in LANGS7:
        for c in (99, 96, 90):
            check(f"F5 Chuan[{lg}] {ocr!r} conf{c} -> vang", std(ocr, lg, c))
    for lg in LANGS4:
        for rule in ("S", "C", "standard"):
            r, y, same = kn([("Use", 96), (ocr, 96), ("now", 96)], f"Use {ocr} now", lg, rule, ocr)
            check(f"F5 KyNhat-{rule}[{lg}] {ocr!r} conf96 vlm=giong -> vang, khong thay", y and not r and same)
        for c in (96, 50):
            r, y, same = kn([("Use", 96), (ocr, c), ("now", 96)], f"Use {true} now", lg, "S", ocr)
            check(f"F5 KyNhat-S[{lg}] {ocr!r} conf{c} vlm=dung({true!r}) -> vang, khong thay", y and not r and same)
        # Ky nhat ma bo do chi qua decide_tokens (khong flag_standard truoc)
        r, y, same = kn([("Use", 96), (ocr, 96), ("now", 96)], f"Use {ocr} now", lg, "S", ocr, pre_flag=False)
        check(f"F5 decide_tokens-S[{lg}] {ocr!r} -> vang", y and not r and same)
    for lg in ("en", "fr", "vi"):
        check(f"F5 replace_ok({ocr!r}->{true!r}) False", not V.replace_ok(ocr, true, lg))
        check(f"F5 replace_ok({true!r}->{ocr!r}) False", not V.replace_ok(true, ocr, lg))

# '5a' / '17b' DUNG RIENG: chi vang khi tu ke tiep la goc steroid
for tok, nxt in (("5a", "reductase"), ("17b", "estradiol"), ("11B", "hydroxylase"), ("5a", "reductase,"),
                 ("17b", "HSD"), ("5a", "DHT")):
    for lg in LANGS4:
        blocks = [{"text": f"The {tok} {nxt}", "words": [{"text": "The", "conf": 96}, {"text": tok, "conf": 96},
                                                         {"text": nxt, "conf": 96}]}]
        check(f"F5 Chuan[{lg}] '{tok} {nxt}' -> '{tok}' vang", tok in V.flag_standard(blocks, lg))
        r, y, same = kn([("The", 96), (tok, 96), (nxt, 96)], f"The {tok} {nxt}", lg, "S", tok, pre_flag=False)
        check(f"F5 decide_tokens[{lg}] '{tok} {nxt}' -> vang", y and not r)
for tok, prv, nxt in (("5a", "Fig.", "shows"), ("17b", "Table", "lists"), ("3b", "item", "and"), ("5a", "See", ""),
                      ("2b", "Grade", "tumour")):
    for lg in LANGS4:
        blocks = [{"text": f"{prv} {tok} {nxt}", "words": [{"text": prv, "conf": 96}, {"text": tok, "conf": 96}]
                   + ([{"text": nxt, "conf": 96}] if nxt else [])}]
        check(f"F5 doi chung Chuan[{lg}] '{prv} {tok} {nxt}' -> KHONG vang", tok not in V.flag_standard(blocks, lg))

# ------------------------------------------------------------------ F5 doi chung am (76 FIXJ-S2 + G3j A2 + ghep)
GA_NEG = ["B-cell", "T-cell", "B-cells", "B-lymphocyte", "T-lymphocytes", "D-dimer", "L-dopa", "D-glucose",
          "L-arginine", "C-reactive", "C-peptide", "X-ray", "x-ray", "IL-17B", "IL-17A", "IL-6", "IL-2", "IL-1Ra",
          "PDGF-B", "PDGF-A", "GABA-B", "GABA-A", "a-t-il", "beta-blocker", "TNF-alpha", "anti-TNF", "y-axis",
          "B-mode", "M-mode", "T-wave", "P-wave", "N-terminal", "C-terminal", "S-phase", "G-protein", "A-line",
          "e-mail", "k-means", "ER-positive", "HbA1c", "re-entry", "COVID-19", "SARS-CoV-2", "G-CSF", "Type-B",
          "TNF", "IFN", "IL1B", "TGFB1", "PPARG", "NFKB1", "B12", "a-b", "B-A", "post-op", "HER2-positive",
          "Grade-B", "Hb-A", "D-penicillamine", "L-thyroxine", "N-acetylcysteine", "S-adenosyl", "O-linked",
          "E-selectin", "P-selectin", "IL-18", "al-Qaeda", "f-stop", "IL-1", "L-selectin", "V-fib", "A-fib", "J-point",
          "Q-wave", "U-wave", "H-reflex"]
assert len(GA_NEG) == 76, len(GA_NEG)
G3J_A2 = ["Y1-receptor", "Y2-receptor", "f-block", "d-block", "u-PA", "K-ras", "B-mode", "D2-receptor", "H2-receptor",
          "a-priori", "B-vitamins", "B-type", "A-fib", "E-selectin", "P-selectin", "L-selectin", "B-lines",
          "Y-chromosome"]
COMPOUND_NEG = ["anti-B-cell", "pre-B-cell", "B-cell-mediated", "D-dimer-negative", "L-dopa-induced",
                "T-cell-dependent", "IL-6-induced", "COVID-19-associated", "IL-17A/IL-6", "IL-6/IL-17A", "5-HT", "5-FU",
                "11-deoxycortisol", "17-OHP", "anti-IL-6", "pro-BNP", "NT-proBNP", "anti-HBs", "HBs-Ag", "Y5-receptor",
                "Y4-receptors", "f-block-element", "d-block", "s-block", "p-block", "CD4-T-cell", "B-cell/T-cell",
                "x-ray-guided", "D-dimer/CRP", "B\u2013cell", "D\u2212dimer", "L\u2014dopa", "IL\u20136", "Y1\u2013receptor"]
for neg in GA_NEG + G3J_A2 + COMPOUND_NEG:
    check(f"F5-NEG greek_ascii_flag({neg!r}) False", not V.greek_ascii_flag(neg))
    for lg in LANGS7:
        check(f"F5-NEG Chuan[{lg}] {neg!r} conf96 -> KHONG vang", not std(neg, lg))
    for lg in ("en", "fr", "vi"):
        r, y, same = kn([("Use", 96), (neg, 96), ("now", 96)], f"Use {neg} now", lg, "S", neg)
        check(f"F5-NEG KyNhat-S[{lg}] {neg!r} -> KHONG vang, khong thay", not y and not r and same)
# F8 xung dot: cac dang gan giong VAN vang (an toan hon)
for still in ("f-blocker", "f2-agonist", "B-block", "B-blocks", "Y-receptor", "y-receptor", "b-block", "B-receptor",
              "a-receptor", "B2-receptor", "a1-receptor"):
    check(f"F8 van vang {still!r}", V.greek_ascii_flag(still))
    check(f"F8 Chuan[en] {still!r} conf96 -> vang", std(still, "en"))

# ------------------------------------------------------------------ F6: lan chu-so / 'rn' thay 'm'
F6_POS = [("rng/kg", "mg/kg"), ("rnL", "mL"), ("rnmol/L", "mmol/L"), ("1O", "10"), ("l0", "10"), ("5O0", "500"),
          ("rncg", "mcg"), ("0.5rng", "0.5mg"), ("rnEq", "mEq"), ("IU/rnL", "IU/mL"), ("O.5", "0.5"), ("1.O", "1.0"),
          ("2O0", "200"), ("3O", "30"), ("l5", "15"), ("1Omg", "10mg"), ("5O0mg", "500mg"), ("rng", "mg"),
          ("/rng", "/mg"), ("rnl", "ml"), ("rnin", "min"), ("rnmHg", "mmHg"), ("nrnol/L", "nmol/L"),
          ("\u00b5rnol", "\u00b5mol"), ("rng/dL", "mg/dL"), ("rncg/kg/rnin", "mcg/kg/min"), ("1,O00", "1,000"),
          ("0.l", "0.1"), ("1o", "10"), ("2.5rng", "2.5mg"), ("(1O", "(10"),
          ("5O0,", "500,"), ("COVID-l9", "COVID-19"), ("rnEq/L", "mEq/L"), ("U/rnL", "U/mL"), ("rnU", "mU")]
for ocr, true in F6_POS:
    check(f"F6 digit_confusable_flag({ocr!r}) True", V.digit_confusable_flag(ocr))
    for lg in LANGS7:
        for c in (99, 96, 91, 75):
            check(f"F6 Chuan[{lg}] {ocr!r} conf{c} -> vang", std(ocr, lg, c, "Give"))
    for lg in LANGS4:
        for rule in ("S", "C", "standard"):
            r, y, same = kn([("Give", 96), (ocr, 96), ("now", 96)], f"Give {ocr} now", lg, rule, ocr)
            check(f"F6 KyNhat-{rule}[{lg}] {ocr!r} conf96 vlm=giong -> vang, khong thay", y and not r and same)
        for c in (96, 50):
            r, y, same = kn([("Give", 96), (ocr, c), ("now", 96)], f"Give {true} now", lg, "S", ocr)
            check(f"F6 KyNhat-S[{lg}] {ocr!r} conf{c} vlm=dung({true!r}) -> vang, KHONG thay", y and not r and same)
        r, y, same = kn([("Give", 96), (ocr, 96), ("now", 96)], f"Give {ocr} now", lg, "S", ocr, pre_flag=False)
        check(f"F6 decide_tokens-S[{lg}] {ocr!r} -> vang", y and not r and same)
    for lg in ("en", "fr", "vi"):
        check(f"F6 replace_ok({ocr!r}->{true!r}) False", not V.replace_ok(ocr, true, lg))
        check(f"F6 replace_ok({true!r}->{ocr!r}) False", not V.replace_ok(true, ocr, lg))
# ngu canh lieu (c): so dung truoc / token co phan don vi
for prv, tok in (("25", "meg"), ("0.5", "meg"), ("5", "kq"), ("10", "mq"), ("2", "rnq"), ("5", "uq")):
    for lg in LANGS4:
        blocks = [{"text": f"{prv} {tok}", "words": [{"text": prv, "conf": 96}, {"text": tok, "conf": 96}]}]
        check(f"F6c Chuan[{lg}] '{prv} {tok}' -> vang", tok in V.flag_standard(blocks, lg))
        r, y, same = kn([(prv, 96), (tok, 96)], f"{prv} {tok}", lg, "S", tok, pre_flag=False)
        check(f"F6c decide_tokens[{lg}] '{prv} {tok}' -> vang, khong thay", y and not r)
for tok in ("mg/kq", "meg/kg", "25meg", "5kq"):
    check(f"F6c digit_confusable_flag({tok!r}) True (tu chua ngu canh)", V.digit_confusable_flag(tok))
# doi chung am F6 (ky hieu hoa hoc / ma / tu that / don vi dung)
F6_NEG = ["CO2", "O2", "O3", "I2", "SpO2", "FiO2", "PaO2/FiO2", "H2O2", "HbA1c", "IL1B", "IL-10", "T1", "I-131",
          "mg", "mL", "mg/kg", "10", "500", "0.5", "1.0", "mmol/L", "mcg", "mEq", "min", "urn", "turn", "learn",
          "born", "corn", "Kern", "Gehirn", "modern", "pattern", "eastern", "B12", "COVID-19", "CD4", "T4", "Ca2+",
          "NaCl", "K+", "PO4", "SO4", "NO2", "NO", "IV", "IgG1", "G6PD", "CYP2D6", "HLA-B27", "ApoE4", "1st", "2nd",
          "3rd", "10th", "Il", "Ol\u00e9", "lol", "Io", "IO", "lO", "Ol", "l'O2", "Meg", "meg", "em", "el", "ce", "seq"]
for neg in F6_NEG:
    check(f"F6-NEG digit_confusable_flag({neg!r}) False", not V.digit_confusable_flag(neg))
for neg in ("em", "el", "ce", "ee", "Meg", "MEG"):
    for lg in LANGS4:
        blocks = [{"text": f"5 {neg}", "words": [{"text": "5", "conf": 96}, {"text": neg, "conf": 96}]}]
        V.flag_standard(blocks, lg)
        check(f"F6c-NEG '5 {neg}' [{lg}] -> khong flag_digit", not blocks[0]["words"][1].get("flag_digit"))
for neg in F6_NEG:
    for lg in LANGS4:
        blocks = [{"text": f"The {neg} dose", "words": [{"text": "The", "conf": 96}, {"text": neg, "conf": 96},
                                                        {"text": "dose", "conf": 96}]}]
        V.flag_standard(blocks, lg)
        check(f"F6-NEG Chuan[{lg}] {neg!r} -> khong flag_digit", not blocks[0]["words"][1].get("flag_digit"))

# ------------------------------------------------------------------ F7: conf NaN / inf / khong phai so
NANS = [float("nan"), float("-nan"), float("inf"), float("-inf"), "nan", "NaN", "inf", decimal.Decimal("NaN"),
        None, "", "abc", [], {}, object()]
try:
    import numpy as _np  # noqa: E402

    NANS += [_np.float32("nan"), _np.float64("nan"), _np.nan]
except ImportError:  # pragma: no cover
    pass
for c in NANS:
    for tok in ("warfarin", "mg/kg", "liver"):
        blocks = [{"text": tok, "words": [{"text": tok, "conf": c}]}]
        check(f"F7 Chuan conf={c!r} {tok!r} -> vang", tok in V.flag_standard(blocks, "en"))
        for rule in ("S", "C", "standard"):
            res = {"text": f"Give {tok} now", "blocks": [{"text": f"Give {tok} now", "words": [
                {"text": "Give", "conf": 96}, {"text": tok, "conf": c}, {"text": "now", "conf": 96}]}],
                "low_conf_words": [], "warnings": []}
            new, st = V.merge_into_result(res, V.vlm_clean("Give heparin now"), "en", 60, rule)
            check(f"F7 KyNhat-{rule} conf={c!r} {tok!r} -> vang, khong thay",
                  not st["replaced"] and new["text"] == res["text"] and tok in new["low_conf_words"],
                  f"thay={st['replaced']} vang={new['low_conf_words']}")
    # decide_tokens nhan truc tiep conf hong (khong qua build_lines)
    for rule in ("S", "C", "standard"):
        try:
            d = V.decide_tokens([[("Give", 96.0, (0, 0), False), ("warfarin", c, (0, 1), False)]],
                                "Give heparin", "en", 60, rule)
            check(f"F7 decide_tokens-{rule} conf={c!r} -> vang, khong thay", d[1][4] and d[1][3] == "warfarin", f"{d}")
        except Exception as e:  # noqa: BLE001
            check(f"F7 decide_tokens-{rule} conf={c!r} khong crash", False, repr(e))
# doi chung: conf so huu han binh thuong khong doi
check("F7 doi chung conf 96 'liver' khong vang", not std("liver", "en"))
check("F7 _conf_num(55.5) == 55.5", V._conf_num(55.5) == 55.5)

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
    PAGE = [("Give", 96), ("5", 96), ("rng/kg", 92.4), ("then", 96), ("1O", 95.5), ("mg", 96), ("and", 96),
            ("anti-TNF-a", 96), ("TNF\u2013a", 96), ("5a-reductase", 96), ("B-globin", 96), ("25", 96), ("meg", 87.1),
            ("warfarin", float("nan")), ("B-cell", 96), ("D-dimer", 96), ("Y1-receptor", 96), ("f-block", 96),
            ("CO2", 96), ("SpO2", 96)]
    for lg in ("en", "fr", "vi", "de", "auto"):
        _FIXED[:] = [{"text": t, "conf": c} for t, c in PAGE]
        res = ocr_engine.ocr_page(None, lg, settings, None)
        low = res.get("low_conf_words") or []
        for t in ("rng/kg", "1O", "anti-TNF-a", "TNF\u2013a", "5a-reductase", "B-globin", "meg", "warfarin"):
            check(f"ocr_page[{lg}] mac dinh: {t!r} vang", t in low, f"low={low}")
        for t in ("B-cell", "D-dimer", "Y1-receptor", "f-block", "CO2", "SpO2", "Give", "mg"):
            check(f"ocr_page[{lg}] mac dinh: {t!r} KHONG vang", t not in low, f"low={low}")
        check(f"ocr_page[{lg}] chu giu nguyen", res["text"] == " ".join(t for t, _ in PAGE))
finally:
    ocr_engine._ocr_page_impl = _orig_impl

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    sys.exit(1)
