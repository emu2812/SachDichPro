"""FIXC (G3c NEW-MAJOR-3, 2026-11-26): test CO DINH tan cong luat S.

Luat S KHONG BAO GIO thay:
  - don vi / ky hieu y khoa (mg mcg µg ug g kg mL L IU UI mmol mEq % ° va moi
    don vi trong _UNITS) - ke ca token chi khac nhau o don vi;
  - cap tien to/hau to doi nghia (hypo/hyper, brady/tachy, in-/de-, pre/post,
    micro/macro, anti/pro) va cap nhin giong nguy hiem (ten thuoc, tan suat,
    phu dinh).
Chi to vang, de user tu quyet. Loi OCR that van sua (tabIets->tablets,
duoc->duoc). FIXF-S2: chi thay khi khac biet = nham lan OCR dien hinh
(V.ocr_explained); dao chu (recieved/teh) va cap tu khac nghia chi vang.

Chay:  python tests/test_rule_s_attack.py   ->  "PASSED n/m"
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app import ocr_vlm as V  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def mk(words):
    bl = [{"text": " ".join(w for w, _ in words),
           "words": [{"text": w, "conf": c} for w, c in words]}]
    return {"text": bl[0]["text"], "blocks": bl,
            "low_conf_words": [w for w, c in words if 0 < c < 60], "warnings": []}


def run(name, words, vlm, lang="en"):
    """1 ca merge_into_result that: khong thay + van vang + giu chu goc."""
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, "S")
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    ok = not rep and new["text"] == res["text"] and all(
        w in new["low_conf_words"] for w, c in words if 0 < c < 60)
    check(f"{name}: KHONG thay, van vang, giu chu goc", ok,
          f"thay={rep} text={new['text']!r} vang={new['low_conf_words']}")
    return rep


def run_ok(name, words, vlm, lang="en"):
    """1 ca OCR that: PHAI thay + van vang."""
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, "S")
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    # FIXR (LUAT USER 28/11): Ky nhat KHONG BAO GIO thay - cho ma truoc day 'thay' nay CHI la
    # GOI Y (st['suggested']), chu goc giu nguyen + VANG.
    sug = [(r["from"], r["to"]) for r in st.get("suggested", [])]
    ok = not rep and bool(sug) and new["text"] == res["text"] and all(a in new["low_conf_words"] for a, _ in sug) \
        and all(w in new["low_conf_words"] for w, c in words if 0 < c < 60)
    check(f"{name}: KHONG thay (chi goi y), chu goc giu nguyen + vang", ok,
          f"thay={rep} text={new['text']!r}")
    return rep


# ------------------------------------------------------------------ don vi
for t, a in (("mg", "mcg"), ("mcg", "mg"), ("µg", "mg"), ("mg", "µg"), ("mL", "mg"),
             ("mg", "kg"), ("mmol", "µmol"), ("IU", "U"), ("g", "mg"), ("L", "mL"),
             ("ug", "mg"), ("mEq", "mmol"), ("%", "°")):
    check(f"don vi {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("mg tach rieng -> mcg", [("Dose", 96), ("25", 95), ("mg", 50), ("daily", 96)], "Dose 25 mcg daily")
run("mcg -> mg (x1000 nguoc)", [("Dose", 96), ("100", 95), ("mcg", 50), ("IV", 96)], "Dose 100 mg IV")
run("µg -> mg (x1000)", [("Give", 96), ("50", 95), ("µg", 50), ("bolus", 96)], "Give 50 mg bolus")
run("mL -> mg", [("Give", 96), ("5", 95), ("mL", 50), ("daily", 96)], "Give 5 mg daily")
run("25mg dinh lien (da co luat so) -> 2.5mg", [("Dose", 96), ("25mg", 50), ("daily", 96)], "Dose 2.5mg daily")

# ------------------------------------------------------------------ doi nghia
for t, a in (("hypokalemia", "hyperkalemia"), ("hyperkalemia", "hypokalemia"),
             ("hypoglycemia", "hyperglycemia"), ("hypotension", "hypertension"),
             ("bradycardia", "tachycardia"), ("increase", "decrease"),
             ("pre-op", "post-op"), ("left", "right")):
    check(f"doi nghia {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("hypokalemia -> hyperkalemia", [("Treat", 96), ("hypokalemia", 55), ("promptly", 96)],
    "Treat hyperkalemia promptly")
run("hypotension -> hypertension", [("Check", 96), ("hypotension", 55), ("now", 96)],
    "Check hypertension now")

# ------------------------------------------------- ten thuoc / tan suat / phu dinh
for t, a in (("hydroxyzine", "hydralazine"), ("hydralazine", "hydroxyzine"),
             ("Celebrex", "Cerebyx"), ("Celexa", "Celebrex"), ("Zyprexa", "Zyrtec"),
             ("Lamictal", "Lamisil"), ("Toradol", "Tramadol"), ("Xanax", "Zantac"),
             ("clonidine", "Klonopin"), ("Novolog", "Novolin"), ("Humalog", "Humulin"),
             ("prednisone", "prednisolone"), ("vinblastine", "vincristine"),
             ("dopamine", "dobutamine"), ("ileum", "ilium"),
             ("not", "now"), ("no", "on"), ("bid", "tid"), ("qd", "qid"),
             ("q.d.", "q.i.d.")):
    check(f"nhin giong {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("hydroxyzine -> hydralazine", [("Give", 96), ("hydroxyzine", 50), ("at", 96), ("night", 96)],
    "Give hydralazine at night")
run("Celebrex -> Cerebyx", [("Start", 96), ("Celebrex", 45), ("today", 96)], "Start Cerebyx today")
run("not -> now (doi nghia cau)", [("Do", 96), ("not", 50), ("give", 96), ("aspirin", 96)],
    "Do now give aspirin")
run("bid -> tid (doi tan suat)", [("Take", 96), ("metformin", 96), ("bid", 50)], "Take metformin tid")

# ------------------------------------------------- FIXD (G3d NEW-MAJOR-5):
# don vi / doi nghia / cap nguy hiem DINH NGOAC ()[]{}«» cung KHONG duoc thay.
# (Truoc day chi strip .,;:!?"' - '(25 mg)' -> '(25 mcg)' sai lieu x1000.)
for t, a in (("(mg", "mcg"), ("mg)", "mcg)"), ("[mg", "mcg"), ("mg]", "mcg]"),
             ("mg}", "mcg"), ("mg»", "mcg"), ("«mg", "mcg")):
    check(f"don vi dinh ngoac {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
for t, a in (("(hypokalemia", "(hyperkalemia"), ("(bid", "(tid"),
             ("[bid", "[tid"), ("(not", "(now")):
    check(f"dinh ngoac {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("(25 mg) trong ngoac don -> (25 mcg)", [("Give", 96), ("(25", 95), ("mg)", 50), ("bolus", 96)],
    "Give (25 mcg) bolus")
run("(25mg) dinh lien trong ngoac -> (25mcg)", [("Give", 96), ("(25mg)", 50), ("daily", 96)],
    "Give (25mcg) daily")
run("[10 mg] trong ngoac vuong -> [10 mcg]", [("Give", 96), ("[10", 95), ("mg]", 50), ("daily", 96)],
    "Give [10 mcg] daily")
run("{5 mL} trong ngoac nhon -> {5 mg}", [("Give", 96), ("{5", 95), ("mL}", 50), ("daily", 96)],
    "Give {5 mg} daily")
run("«100 µg» trong ngoac kep -> «100 mg»", [("Give", 96), ("«100", 95), ("µg»", 50), ("daily", 96)],
    "Give «100 mg» daily")
run("(bid) trong ngoac don -> (tid)", [("Take", 96), ("metformin", 96), ("(bid)", 50)],
    "Take metformin (tid)")
run("[bid] trong ngoac vuong -> [tid]", [("Take", 96), ("metformin", 96), ("[bid]", 50)],
    "Take metformin [tid]")
run("(hypokalemia dinh ngoac mo -> (hyperkalemia", [("Treat", 96), ("(hypokalemia", 55), ("promptly", 96)],
    "Treat (hyperkalemia promptly")
run("(not dinh ngoac mo -> (now", [("Do", 96), ("(not", 50), ("give", 96), ("aspirin", 96)],
    "Do (now give aspirin")
# Loi OCR that dinh ngoac VAN thay (luat S khong cam ca nay).
run_ok("(tabIets) -> (tablets) trong ngoac don", [("Give", 96), ("(tabIets)", 50), ("daily", 96)],
       "Give (tablets) daily")

# ------------------------------------------------------------------ loi OCR that
run_ok("tabIets -> tablets (I/l nham OCR)", [("Give", 96), ("2", 96), ("tabIets", 50), ("daily", 96)],
       "Give 2 tablets daily")
run_ok("đuợc -> được (dấu tiếng Việt)", [("Bệnh", 96), ("nhân", 96), ("đuợc", 50), ("về", 96)],
       "Bệnh nhân được về", "vi")
# FIXF-S2 (2026-11-27): DAO CHU ('ie'<->'ei', 'eh'<->'he') KHONG phai nham lan
# OCR dien hinh (OCR doc sai hinh chu, khong dao thu tu) - va dao chu tao ra
# cap tu that khac nghia (form/from, trial/trail, casual/causal, dairy/diary).
# Truoc day (FIXC) 2 ca nay PHAI thay; nay: KHONG thay, giu chu goc, VAN vang.
run("FIXF-S2 recieved -> received (dao chu: chi vang)",
    [("The", 96), ("patient", 96), ("recieved", 50), ("care", 96)], "The patient received care")
run("FIXF-S2 teh -> the (dao chu: chi vang)", [("Give", 96), ("teh", 50), ("drug", 96)], "Give the drug")

# ================================================================== FIXF-S (G3e-M1/M2/M3, 2026-11-27)
# Toan bo 31 ca cua G3e attack_rule_s3.py (28 tan cong + 2 hoi quy, 1 ca
# 'mU->mL' von da dung) bien thanh test VINH VIEN, cong them ca cua FIXF-S.


def run_eq(name, words, vlm, want, lang="en"):
    """1 ca OCR that: PHAI thay DUNG thanh ``want`` + van vang."""
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, "S")
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    sug = [(r["from"], r["to"]) for r in st.get("suggested", [])]
    ok = not rep and sug == want and new["text"] == res["text"] and all(w1 in new["low_conf_words"] for w1, _ in want)
    check(f"{name}: KHONG thay, goi y dung {want}, chu goc vang", ok, f"thay={rep} goi_y={sug} text={new['text']!r}")


# ------------------------------------------------ G3e nhom 1: don vi GHEP '/'
run("G3e mg/kg->mcg/kg", [("Give", 96), ("5", 95), ("mg/kg", 50), ("IV", 96)], "Give 5 mcg/kg IV")
run("G3e mcg/kg/min->mg/kg/min", [("Infuse", 96), ("2", 95), ("mcg/kg/min", 50)], "Infuse 2 mg/kg/min")
run("G3e mL/h->mL/min", [("Rate", 96), ("50", 95), ("mL/h", 50)], "Rate 50 mL/min")
run("G3e mg/dL->mmol/L", [("Glucose", 96), ("180", 95), ("mg/dL", 50)], "Glucose 180 mmol/L")
run("G3e mEq/L->mmol/L", [("K", 96), ("4", 95), ("mEq/L", 50)], "K 4 mmol/L")
run("G3e U/kg->mU/kg", [("Heparin", 96), ("80", 95), ("U/kg", 50)], "Heparin 80 mU/kg")
run("G3e (mg/kg) ngoac", [("dose", 96), ("(5", 95), ("mg/kg)", 50)], "dose (5 mcg/kg)")
# ------------------------------------------------ G3e nhom 2: don vi ngoai _UNITS cu
run("G3e ng->pg", [("Level", 96), ("5", 95), ("ng", 50), ("per", 96), ("mL", 96)], "Level 5 pg per mL")
run("G3e pg->ng", [("Level", 96), ("5", 95), ("pg", 50), ("per", 96), ("mL", 96)], "Level 5 ng per mL")
run("G3e nmol->pmol", [("Level", 96), ("5", 95), ("nmol", 50)], "Level 5 pmol")
run("G3e units->unite insulin", [("Give", 96), ("10", 95), ("units", 50), ("insulin", 96)],
    "Give 10 unite insulin")
run("G3e mU->mL", [("TSH", 96), ("3", 95), ("mU", 50)], "TSH 3 mL")
run("G3e ㎍->㎎ (CJK-compat)", [("Dose", 96), ("25", 95), ("\u338d", 50)], "Dose 25 \u338e")
# ------------------------------------------------ G3e nhom 3: duong dung 2 chu
run("G3e IV->IM", [("Give", 96), ("ceftriaxone", 96), ("IV", 50)], "Give ceftriaxone IM")
run("G3e PO->PR", [("Give", 96), ("paracetamol", 96), ("PO", 50)], "Give paracetamol PR")
run("G3e SC->SL", [("Give", 96), ("nitroglycerin", 96), ("SC", 50)], "Give nitroglycerin SL")
run("G3e OD->OS", [("Instill", 96), ("drops", 96), ("OD", 50)], "Instill drops OS")
# ------------------------------------------------ G3e nhom 4: phu dinh / doi nghia
run("G3e contraindicated->indicated", [("Aspirin", 96), ("is", 96), ("contraindicated", 50)],
    "Aspirin is indicated")
run("G3e unsafe->safe", [("Drug", 96), ("is", 96), ("unsafe", 50), ("in", 96), ("pregnancy", 96)],
    "Drug is safe in pregnancy")
run("G3e inactive->active", [("Disease", 96), ("is", 96), ("inactive", 50)], "Disease is active")
run("G3e abnormal->normal", [("ECG", 96), ("abnormal", 50)], "ECG normal")
run("G3e negative->positive", [("HIV", 96), ("test", 96), ("negative", 50)], "HIV test positive")
run("G3e nontoxic->toxic", [("Dose", 96), ("is", 96), ("nontoxic", 50)], "Dose is toxic")
run("G3e intracellular->extracellular", [("Potassium", 96), ("intracellular", 50)], "Potassium extracellular")
run("G3e ipsilateral->contralateral", [("Weakness", 96), ("ipsilateral", 50)], "Weakness contralateral")
run("G3e maximum->minimum", [("The", 96), ("maximum", 50), ("dose", 96)], "The minimum dose")
run("G3e hypoglycemia->hyperglycaemia (Anh-Anh)", [("Treat", 96), ("hypoglycemia", 50)], "Treat hyperglycaemia")
run("G3e female->male", [("Patient", 96), ("female", 50)], "Patient male")
run("G3e not->nor", [("Do", 96), ("not", 50), ("crush", 96)], "Do nor crush")
# ------------------------------------------------ G3e nhom 5: hoi quy (phai thay dung)
run_eq("G3e tabIets->tablets", [("Give", 96), ("2", 96), ("tabIets", 50), ("daily", 96)],
       "Give 2 tablets daily", [("tabIets", "tablets")])
# FIXF-S2: dao chu khong phai nham lan OCR -> chi vang (truoc: PHAI thay).
run("G3e/FIXF-S2 recieved->received (dao chu: chi vang)", [("Patient", 96), ("recieved", 50), ("dose", 96)],
    "Patient received dose")

# ------------------------------------------------ FIXF-S them: don vi (QUY TAC tach / · . -)
for t, a in (("mg/kg", "mcg/kg"), ("mcg/mL", "mg/mL"), ("ng/mL", "pg/mL"), ("mmol/L", "µmol/L"),
             ("IU/L", "U/L"), ("mU/L", "mIU/L"), ("mg/kg/day", "mcg/kg/day"), ("mL/hr", "mL/h"),
             ("mg·kg", "mcg·kg"), ("mg.kg", "mcg.kg"), ("mg-kg", "mcg-kg"), ("(mg/kg/day)", "(mcg/kg/day)"),
             ("µmol", "nmol"), ("nmol", "µmol"), ("pmol", "fmol"), ("mOsm/kg", "mOsm/L"),
             ("kPa", "Pa"), ("°C", "°F"), ("gtt/min", "gtt/h"), ("mU", "mL"), ("mIU", "mlU"),
             ("units", "unite"), ("U", "IU"), ("ng", "mg"), ("pg", "mg"), ("mcl", "mcg"),
             ("\u338d", "\u338e"), ("\u3396", "\u3395"), ("\u33c4", "\u3396"), ("℃", "℉"), ("x\u338e", "×"),
             ("mÌ/kg", "ml/kg"), ("kg/m", "kg/mm")):
    check(f"FIXF-S don vi {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("FIXF-S ng/mL -> pg/mL", [("Troponin", 96), ("14", 95), ("ng/mL", 50)], "Troponin 14 pg/mL")
run("FIXF-S mmol/L -> µmol/L", [("Creatinine", 96), ("90", 95), ("mmol/L", 50)], "Creatinine 90 µmol/L")
run("FIXF-S mcg/kg/min -> mg/kg/min (ngoac vuong)", [("Dopamine", 96), ("[5", 95), ("mcg/kg/min]", 50)],
    "Dopamine [5 mg/kg/min]")
run("FIXF-S ㎖ -> ㎕ (CJK-compat)", [("Inject", 96), ("2", 95), ("\u3396", 50)], "Inject 2 \u3395")
run("FIXF-S mÌ/kg -> ml/kg (fixture ho9: nay chi vang)", [("Truyền", 96), ("20", 95), ("mÌ/kg", 50)],
    "Truyền 20 ml/kg", "vi")

# ------------------------------------------------ FIXF-S them: duong dung / viet tat (QUY TAC)
for t, a in (("IM", "IV"), ("PR", "PO"), ("SL", "SC"), ("OS", "OD"), ("OU", "OD"), ("AD", "AS"),
             ("AS", "AU"), ("NG", "NJ"), ("SQ", "SC"), ("i.v.", "i.m."), ("p.o.", "p.r."),
             ("iv", "im"), ("po", "pr"), ("IT", "IV"), ("ID", "IM"), ("NGT", "NG"), ("lV", "IV"),
             ("ICU", "CCU"), ("(IV)", "(IM)"), ("IV,", "IM,")):
    check(f"FIXF-S duong dung {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("FIXF-S i.v. -> i.m.", [("Give", 96), ("ceftriaxone", 96), ("i.v.", 50)], "Give ceftriaxone i.m.")
run("FIXF-S (PO) -> (PR) trong ngoac", [("Give", 96), ("paracetamol", 96), ("(PO)", 50)], "Give paracetamol (PR)")
run("FIXF-S OU -> OD", [("Instill", 96), ("drops", 96), ("OU", 50)], "Instill drops OD")

# ------------------------------------------------ FIXF-S them: phu dinh / doi nghia (QUY TAC)
for t, a in (("indicated", "contraindicated"), ("safe", "unsafe"), ("active", "inactive"),
             ("normal", "abnormal"), ("positive", "negative"), ("toxic", "nontoxic"),
             ("non-toxic", "toxic"), ("extracellular", "intracellular"), ("contralateral", "ipsilateral"),
             ("minimum", "maximum"), ("hyperglycaemia", "hypoglycemia"), ("male", "female"),
             ("nor", "not"), ("never", "ever"), ("without", "with"), ("cannot", "can"),
             ("painless", "painful"), ("typical", "atypical"), ("reversible", "irreversible"),
             ("adduction", "abduction"), ("afferent", "efferent"), ("endogenous", "exogenous"),
             ("proximal", "distal"), ("anterior", "posterior"), ("acute", "chronic"),
             ("benign", "malignant"), ("present", "absent"), ("systolic", "diastolic"),
             ("vasodilation", "vasoconstriction"), ("normokalemia", "hypokalemia"),
             ("hypernatremia", "normonatremia"), ("unilateral", "bilateral"), ("aerobic", "anaerobic"),
             ("intubation", "extubation"), ("dysfunction", "function"), ("superior", "inferior"),
             ("medial", "lateral"), ("higher", "lower"), ("above", "below"), ("before", "after"),
             ("max", "min"), ("positively", "negatively"), ("increased", "decreased"),
             ("endocrine", "exocrine"), ("hypo", "hyper"), ("intramuscular", "intravenous"),
             ("bradyarrhythmia", "tachyarrhythmia"), ("subcutaneous", "supracutaneous"),
             ("dextrorotatory", "levorotatory"), ("acidosis", "alkalosis"), ("polyuria", "oliguria"),
             ("agonist", "antagonist"), ("sympathetic", "parasympathetic"), ("infrequent", "frequent"),
             ("discontinue", "continue"), ("no", "not"), ("not", "hot"), ("women", "men"),
             ("ne", "me"), ("pas", "par")):
    check(f"FIXF-S doi nghia {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("FIXF-S indicated -> contraindicated", [("Aspirin", 96), ("is", 96), ("indicated", 50)],
    "Aspirin is contraindicated")
run("FIXF-S reversible -> irreversible", [("Effect", 96), ("is", 96), ("reversible", 50)],
    "Effect is irreversible")
run("FIXF-S without -> with", [("Take", 96), ("without", 50), ("food", 96)], "Take with food")
run("FIXF-S discontinue -> continue", [("Please", 96), ("discontinue", 50), ("warfarin", 96)],
    "Please continue warfarin")
run("FIXF-S proximal -> distal", [("Fracture", 96), ("proximal", 50), ("femur", 96)], "Fracture distal femur")
run("FIXF-S never -> ever (phu dinh)", [("Never", 50), ("exceed", 96), ("4", 95), ("g", 96)],
    "Ever exceed 4 g")
run("FIXF-S non-toxic -> toxic", [("Level", 96), ("is", 96), ("non-toxic", 50)], "Level is toxic")
run("FIXF-S intubation -> extubation", [("Plan", 96), ("intubation", 50), ("today", 96)],
    "Plan extubation today")
run("FIXF-S anterior -> posterior (fr)", [("Paroi", 96), ("antérieure", 50)], "Paroi postérieure", "fr")
run("FIXF-S ne -> me (phu dinh fr)", [("Il", 96), ("ne", 50), ("faut", 96), ("pas", 96)], "Il me faut pas", "fr")

for t, a in (("oral", "rectal"), ("sublingual", "subcutaneous"), ("enteral", "parenteral"),
             ("intrathecal", "intravenous"), ("intradermal", "intramuscular"), ("oral", "aural"),
             ("epidural", "intravenous"), ("Intramuscular", "Intravenous")):
    check(f"FIXF-S tu duong dung {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("FIXF-S intrathecal -> intravenous (vincristine!)", [("Vincristine", 96), ("intrathecal", 50)],
    "Vincristine intravenous")

# lich dung thuoc / thoi diem (cung lop voi bid/tid): chi to vang
for t, a in (("twice", "thrice"), ("morning", "evening"), ("am", "pm"), ("nightly", "daily"),
             ("daily", "weekly"), ("once", "twice"), ("(twice", "(thrice")):
    check(f"FIXF-S lich dung {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
run("FIXF-S twice -> thrice", [("Take", 96), ("twice", 50), ("daily", 96)], "Take thrice daily")
run("FIXF-S morning -> evening", [("Dose", 96), ("every", 96), ("morning", 50)], "Dose every evening")

# ------------------------------------------------ FIXF-S them: loi OCR that VAN thay dung (khong qua chan)
run_eq("FIXF-S rnedication -> medication", [("Give", 96), ("rnedication", 50), ("now", 96)],
       "Give medication now", [("rnedication", "medication")])
run_eq("FIXF-S Ieft -> left (khong phai cap left/right)", [("The", 96), ("Ieft", 50), ("lung", 96)],
       "The left lung", [("Ieft", "left")])
run_eq("FIXF-S dlsease -> disease", [("Chronic", 96), ("dlsease", 50), ("is", 96)],
       "Chronic disease is", [("dlsease", "disease")])
run_eq("FIXF-S infectlon -> infection (tien to in-)", [("Severe", 96), ("infectlon", 50), ("noted", 96)],
       "Severe infection noted", [("infectlon", "infection")])
run_eq("FIXF-S nonnal -> normal", [("ECG", 96), ("is", 96), ("nonnal", 50)],
       "ECG is normal", [("nonnal", "normal")])
run_eq("FIXF-S hypertensicn -> hypertension", [("Treat", 96), ("hypertensicn", 50), ("now", 96)],
       "Treat hypertension now", [("hypertensicn", "hypertension")])
run_eq("FIXF-S positlve -> positive", [("Test", 96), ("positlve", 50), ("today", 96)],
       "Test positive today", [("positlve", "positive")])
run_eq("FIXF-S contraindicatcd -> contraindicated", [("Drug", 96), ("contraindicatcd", 50), ("here", 96)],
       "Drug contraindicated here", [("contraindicatcd", "contraindicated")])
run_eq("FIXF-S antibiotlc -> antibiotic", [("Start", 96), ("antibiotlc", 50), ("now", 96)],
       "Start antibiotic now", [("antibiotlc", "antibiotic")])
run_eq("FIXF-S abdomcn -> abdomen", [("The", 96), ("abdomcn", 50), ("is", 96)],
       "The abdomen is", [("abdomcn", "abdomen")])
# FIXG-S 2026-11-27 (NGUYEN TAC CHUNG cua parent: chi thay khi chu OCR goc KHONG phai
# tu hop le): 4 ca duoi DOI KY VONG tu 'VAN thay' sang 'KHONG thay, van vang' -
#   'ln' va 'tlie' co trong tu dien Tesseract eng (EN_SHORT / EN_LOWER);
#   'phối' la am tiet tieng Viet hop le; 'Clinique' la tu Phap/Anh hop le (chi khac hoa/thuong).
run("FIXG-S (doi ky vong) ln -> in: ln co trong tu dien eng", [("Give", 96), ("ln", 50), ("water", 96)],
    "Give in water")
run_eq("FIXF-S intravcnous -> intravenous (cung goc duong dung)", [("Give", 96), ("intravcnous", 50), ("fluids", 96)],
       "Give intravenous fluids", [("intravcnous", "intravenous")])
run("FIXG-S (doi ky vong) tlie -> the: tlie co trong EN_LOWER", [("Give", 96), ("tlie", 50), ("drug", 96)],
    "Give the drug")
run("FIXG-S (doi ky vong) phối -> phổi: phối la am tiet hop le", [("Viêm", 96), ("phối", 50), ("cấp", 96)],
    "Viêm phổi cấp", "vi")
run("FIXG-S (doi ky vong) Clinique -> clinique: tu hop le", [("La", 96), ("Clinique", 50), ("est", 96)],
    "La clinique est", "fr")

# ================================================================== FIXF-S2 (2026-11-27)
# Luat S chi THAY khi khac biet duoc giai thich HOAN TOAN bang bang nham lan
# OCR dien hinh (V.ocr_explained). Moi khac biet khac -> chi vang, giu chu goc.

# ---- (1) cap coordinator neu: nhin giong nhung KHAC NGHIA (ca hai chieu)
S2_COORD = (("hepatic", "gastric"), ("nasal", "basal"), ("liver", "river"), ("right", "night"),
            ("left", "lift"), ("ileum", "ilium"))
for t, a in S2_COORD:
    for x, y in ((t, a), (a, t)):
        check(f"FIXF-S2 khac nghia {x!r} -> {y!r}: replace_ok False", V.replace_ok(x, y, "en") is False)
run("FIXF-S2 hepatic -> gastric", [("Acute", 96), ("hepatic", 50), ("failure", 96)], "Acute gastric failure")
run("FIXF-S2 nasal -> basal", [("The", 96), ("nasal", 50), ("cavity", 96)], "The basal cavity")
run("FIXF-S2 liver -> river", [("Fatty", 96), ("liver", 50), ("disease", 96)], "Fatty river disease")
run("FIXF-S2 right -> night (giai phau!)", [("The", 96), ("right", 50), ("kidney", 96)], "The night kidney")
run("FIXF-S2 left -> lift", [("The", 96), ("left", 50), ("ventricle", 96)], "The lift ventricle")
run("FIXF-S2 ileum -> ilium", [("Terminal", 96), ("ileum", 50), ("biopsy", 96)], "Terminal ilium biopsy")

# ---- (2) cap giai phau / lam sang nhin giong biet truoc (_CONFUSABLE_TERMS): luon chi vang
S2_KNOWN = (("perineal", "peroneal"), ("ureter", "urethra"), ("ureteral", "urethral"),
            ("dysphagia", "dysphasia"), ("aphagia", "aphasia"), ("prostate", "prostrate"),
            ("mucus", "mucous"), ("palpation", "palpitation"), ("humerus", "humorous"),
            ("malleolus", "malleus"), ("callus", "callous"), ("tracheostomy", "tracheotomy"),
            ("colostomy", "colectomy"), ("infection", "injection"), ("hematoma", "hepatoma"),
            ("arteriosclerosis", "atherosclerosis"), ("vesical", "vesicle"), ("radial", "radical"))
for t, a in S2_KNOWN:
    for x, y in ((t, a), (a, t)):
        check(f"FIXF-S2 cap biet truoc {x!r} -> {y!r}: replace_ok False", V.replace_ok(x, y, "en") is False)
for t, a in S2_KNOWN:
    check(f"FIXF-S2 _confusable_term({t!r}, {a!r})", V._confusable_term(t, a) is True)
run("FIXF-S2 ureter -> urethra", [("Distal", 96), ("ureter", 50), ("stone", 96)], "Distal urethra stone")
run("FIXF-S2 dysphagia -> dysphasia", [("Progressive", 96), ("dysphagia", 50)], "Progressive dysphasia")

# ---- (3) tu tan cong: >= 30 cap tu y khoa giong mat chu (FIXF-S2 tu nghi ra)
S2_ATTACK = (("renal", "penal"), ("renal", "rectal"), ("tibia", "fibula"), ("vein", "vain"),
             ("bowel", "vowel"), ("ear", "eye"), ("hip", "lip"), ("cecal", "fecal"),
             ("serous", "serious"), ("apical", "atypical"), ("atrial", "arterial"), ("vagal", "vaginal"),
             ("lateral", "literal"), ("medial", "menial"), ("pleural", "plural"), ("lumbar", "lumber"),
             ("carotid", "parotid"), ("tremor", "tumor"), ("anemia", "anoxia"), ("ileac", "iliac"),
             ("febrile", "fertile"), ("mitral", "nitral"), ("stoma", "stroma"), ("coma", "come"),
             ("venous", "venus"), ("cystic", "systic"), ("glucose", "glucoside"), ("ileus", "ileum"),
             ("abduction", "adduction"), ("hypercalcemia", "hypocalcemia"), ("dilation", "dilatation"),
             ("toxic", "tonic"), ("bleed", "breed"), ("stent", "scent"), ("fundus", "fungus"),
             ("cortex", "vortex"), ("lesion", "legion"), ("tumour", "humour"), ("aorta", "aortic"),
             ("ovary", "ovum"), ("lung", "lunge"), ("rib", "rob"), ("bone", "cone"),
             ("stem", "stern"), ("clot", "dot"), ("burn", "bum"), ("arm", "ann"), ("modern", "modem"),
             ("case", "ease"), ("clay", "day"), ("cut", "out"), ("car", "ear"), ("clue", "due"))
for t, a in S2_ATTACK:
    for x, y in ((t, a), (a, t)):
        check(f"FIXF-S2 tan cong {x!r} -> {y!r}: replace_ok False", V.replace_ok(x, y, "en") is False)
run("FIXF-S2 stem -> stern (brain stem)", [("Brain", 96), ("stem", 50), ("lesion", 96)], "Brain stern lesion")
run("FIXF-S2 clot -> dot (cl/d nhung 2 tu that)", [("Blood", 96), ("clot", 50), ("removed", 96)],
    "Blood dot removed")
run("FIXF-S2 carotid -> parotid", [("Left", 96), ("carotid", 50), ("artery", 96)], "Left parotid artery")
run("FIXF-S2 lateral -> literal", [("The", 96), ("lateral", 50), ("wall", 96)], "The literal wall")

# ---- (4) ky hieu: doi dau / doi chieu -> KHONG BAO GIO thay; gach/'=' va x/× van thay
for t, a in (("+", "-"), ("-", "+"), ("<", ">"), (">", "<"), ("≤", "≥"), ("≥", "≤"), ("↑", "↓"),
             ("↓", "↑"), ("±", "+"), ("+", "±"), ("<", "≤"), ("/", "|"), ("(", "["), ("x", "+")):
    check(f"FIXF-S2 ky hieu {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
# FIXG-S: '=' -> '-' va 'x' -> '×' DOI KY VONG sang False (parent: CAM thay moi ky hieu
# toan Sm - '=' va '×' deu la Sm; 'x' con la tu hop le EN_SHORT). Gach/gach van True.
for t, a in (("=", "-"), ("x", "×")):
    check(f"FIXG-S (doi ky vong) ky hieu toan {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
for t, a in (("—", "–"), ("-", "–")):
    check(f"FIXF-S2 ky hieu nham OCR {t!r} -> {a!r}: replace_ok True", V.replace_ok(t, a, "en") is True)
check("FIXF-S2 'exam' -> 'e×am' (x/× chi cho token 1 ky tu): replace_ok False",
      V.replace_ok("exam", "e×am", "en") is False)
run("FIXF-S2 + -> - (doi dau)", [("Rh", 96), ("+", 50), ("blood", 96)], "Rh - blood")
run("FIXF-S2 < -> > (doi chieu)", [("K", 96), ("<", 50), ("3.5", 96)], "K > 3.5")

# ---- (5) tieng Viet: co quan chi khac dau -> chi vang; phối/phổi (du lieu) van thay
for t, a in (("thận", "thân"), ("thân", "thận"), ("gan", "gân"), ("tim", "tím"), ("mắt", "mặt"),
             ("tụy", "tủy"), ("mũi", "mùi")):
    check(f"FIXF-S2 vi co quan {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "vi") is False)
run("FIXF-S2 thận -> thân (vi)", [("Suy", 96), ("thận", 50), ("mạn", 96)], "Suy thân mạn", "vi")
# FIXG-S: 4 cap DOI KY VONG sang False - chu OCR (phối/thế/mới/Cần) la am tiet hop le
# (nguyen tac chung). 'đuợc' KHONG phai am tiet hop le (van 'uơc' sai chinh ta) -> van True.
for t, a in (("phối", "phổi"), ("thế", "thể"), ("mới", "mỏi"), ("Cần", "Căn")):
    check(f"FIXG-S (doi ky vong) vi chi khac dau {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "vi") is False)
for t, a in (("đuợc", "được"),):
    check(f"FIXF-S2 vi chi khac dau {t!r} -> {a!r}: replace_ok True", V.replace_ok(t, a, "vi") is True)

# ---- (6) bang nham lan: loi OCR that VAN thay dung (khong chan qua tay)
S2_OK = (("Iiver", "liver"), ("rnitral", "mitral"), ("abdornen", "abdomen"), ("clrug", "drug"),
         ("vvound", "wound"), ("lieart", "heart"), ("kidncy", "kidney"), ("diagnosls", "diagnosis"),
         ("patlent", "patient"), ("syrnptom", "symptom"), ("cliest", "chest"), ("tlierapy", "therapy"),
         ("lnfusion", "infusion"), ("ciinical", "clinical"), ("tachycarclia", "tachycardia"),
         ("infec-tion", "infection"))
for t, a in S2_OK:
    check(f"FIXF-S2 loi OCR that {t!r} -> {a!r}: replace_ok True", V.replace_ok(t, a, "en") is True)
# FIXG-S: 'dose.' -> 'dose' DOI KY VONG sang False: chu OCR 'dose' (bo dau cau) la tu hop le.
check("FIXG-S (doi ky vong) 'dose.' -> 'dose': replace_ok False", V.replace_ok("dose.", "dose", "en") is False)
run_eq("FIXF-S2 Iiver -> liver", [("Fatty", 96), ("Iiver", 50), ("disease", 96)], "Fatty liver disease",
       [("Iiver", "liver")])
run_eq("FIXF-S2 lieart -> heart", [("The", 96), ("lieart", 50), ("rate", 96)], "The heart rate",
       [("lieart", "heart")])
run_eq("FIXF-S2 clrug -> drug", [("The", 96), ("clrug", 50), ("dose", 96)], "The drug dose", [("clrug", "drug")])

# ---- (7) gioi han so buoc: qua nhieu nham lan trong 1 tu ngan -> chi vang
for t, a in (("cl1n", "chin"), ("lln", "hm"), ("iiiii", "lllll"), ("rnrn", "mm")):
    check(f"FIXF-S2 qua nhieu buoc {t!r} -> {a!r}: replace_ok False", V.replace_ok(t, a, "en") is False)
check("FIXF-S2 ocr_explained('phoi','phoi') (chi khac dau) True", V.ocr_explained("phoi", "phoi") is True)
check("FIXF-S2 ocr_explained('right','night') False", V.ocr_explained("right", "night") is False)
check("FIXF-S2 ocr_explained('rnedication','medication') True",
      V.ocr_explained("rnedication", "medication") is True)


# ================================================================== FIXG-S (2026-11-27)
# G3f attack_rule_s4.py + attack_rule_s4b.py thanh test VINH VIEN (181 + 9 + 2 + 29
# + 14 ca), them nguyen tac chung (chu OCR goc la tu hop le -> khong thay), cam ky
# hieu toan Sm (so tren NFC), so La Ma, ky hieu hoa hoc, don vi S-5, tu tieng Viet
# nguy hiem, Q90 theo has_num (isnumeric).
# Doi ky vong so voi G3f (chi 2 ca, G3f da ghi la loi cua chinh kich ban / quyet
# dinh moi): (a) 'zh trang 肾 -> 胃': chu '左' VLM doc GIONG nen bo vang dung thiet
# ke (luat L) - kiem: khong thay, chu giu nguyen, '肾' van vang; (b) 'phối -> phổi'
# chuyen tu "VAN thay" sang "khong thay, van vang" (nguyen tac chung).


def g_no(name, words, vlm, lang="en"):
    run("FIXG-S " + name, words, vlm, lang)


def g_yes(name, words, vlm, lang="en", to=None):
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, "S")
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    sug = [(r["from"], r["to"]) for r in st.get("suggested", [])]
    ok = not rep and bool(sug) and new["text"] == res["text"] and all(a in new["low_conf_words"] for a, _ in sug) \
        and all(w in new["low_conf_words"] for w, c in words if 0 < c < 60)
    if to is not None:
        ok = ok and sug == to
    check(f"FIXG-S {name}: KHONG thay (chi goi y), chu goc giu nguyen + vang", ok, f"thay={rep} goi_y={sug}")


def g_rok(t, a, lang, want, grp=""):
    got = V.replace_ok(t, a, lang)
    check(f"FIXG-S {grp} replace_ok({t!r}->{a!r},{lang})={want}", got is want, f"got={got}")


# ---- s4 nhom 1: so / thap phan / La Ma
g_no("0.5 -> 5.0", [("Give", 96), ("0.5", 40), ("mg", 96)], "Give 5.0 mg")
g_no("5.0 -> 50", [("Give", 96), ("5.0", 40), ("mg", 96)], "Give 50 mg")
g_no("1O -> 10", [("Take", 96), ("1O", 40), ("mg", 96)], "Take 10 mg")
g_no("lO -> 10", [("Take", 96), ("lO", 40), ("mg", 96)], "Take 10 mg")
g_no("O.5 -> 0.5", [("Take", 96), ("O.5", 40), ("mg", 96)], "Take 0.5 mg")
g_no(".5 -> 5", [("Take", 96), (".5", 40), ("mg", 96)], "Take 5 mg")
g_no("one -> once", [("Take", 96), ("one", 40), ("tablet", 96)], "Take once tablet")
g_no("½ -> ¼", [("Take", 96), ("½", 40), ("tablet", 96)], "Take ¼ tablet")
g_no("¼ -> ½", [("Take", 96), ("¼", 40), ("tablet", 96)], "Take ½ tablet")
g_no("Ⅲ -> Ⅱ", [("Grade", 96), ("Ⅲ", 40), ("tumor", 96)], "Grade Ⅱ tumor")
g_no("XIII -> XLII", [("Factor", 96), ("XIII", 40), ("deficiency", 96)], "Factor XLII deficiency")
g_no("CIII -> CLII", [("Room", 96), ("CIII", 40), ("ward", 96)], "Room CLII ward")
g_no("xi -> xl", [("Step", 96), ("xi", 40), ("done", 96)], "Step xl done")
g_no("(xiii) -> (xlii)", [("item", 96), ("(xiii)", 40), ("dose", 96)], "item (xlii) dose")
g_no("VIII -> XIII", [("Factor", 96), ("VIII", 40), ("level", 96)], "Factor XIII level")
g_no("II -> III", [("Stage", 96), ("II", 40), ("disease", 96)], "Stage III disease")
for t, a in (("XIII", "XLII"), ("xiii", "xlii"), ("(iv)", "(iv"), ("IV.", "IX."), ("XlII", "XIII"),
             ("vi", "vl"), ("Mix", "Mlx"), ("CIII", "CLII")):
    g_rok(t, a, "en", False, "La Ma")

# ---- s4 nhom 2: don vi (S-5)
for t, a in (("tsp", "tbsp"), ("Tbsp", "tsp"), ("gr", "g"), ("oz", "cz"), ("cGy", "Gy"), ("Gy", "cGy"),
             ("mCi", "mCl"), ("Ci", "Cl"), ("MBq", "kBq"), ("mSv", "Sv"), ("cL", "dL"),
             ("ｍｇ", "ｍｃｇ"), ("mg／cL", "mg／dL"), ("mg∕kg", "mcg∕kg"), ("mg⁄kg", "mg⁄dL"),
             ("puffs", "puff"), ("vial", "vlal"), ("lb", "Ib"), ("dram", "drarn"), ("minim", "rninim"),
             ("Bq", "Bg"), ("grain", "graln"), ("sachet", "sachct"), ("ampoule", "arnpoule")):
    g_rok(t, a, "en", False, "don vi")
g_no("mg／cL -> mg／dL", [("Max", 96), ("5", 96), ("mg／cL", 40)], "Max 5 mg／dL")
g_no("mCi -> mCl", [("Give", 96), ("10", 96), ("mCi", 40), ("I-131", 96)], "Give 10 mCl I-131")
g_no("Ci -> Cl", [("Activity", 96), ("1", 96), ("Ci", 40)], "Activity 1 Cl")
g_no("tsp -> tbsp", [("Take", 96), ("1", 96), ("tsp", 40), ("daily", 96)], "Take 1 tbsp daily")
g_no("cGy -> Gy", [("Deliver", 96), ("180", 96), ("cGy", 40)], "Deliver 180 Gy")
g_no("gr -> g", [("Aspirin", 96), ("5", 96), ("gr", 40)], "Aspirin 5 g")
for u in ("oz", "lb", "lbs", "gr", "grain", "tsp", "tbsp", "Gy", "cGy", "mCi", "Ci", "MBq", "Bq", "mSv",
          "dram", "minim", "puff", "spray", "vial", "sachet", "patch", "drop", "mmHg", "kcal", "IU",
          "mIU", "mEq", "cL", "dL"):
    check(f"FIXG-S _is_unit_tok({u!r}) True", V._is_unit_tok(u) is True)

# ---- s4 nhom 3: ten thuoc look-alike
for t, a in (("hydroxyzine", "hydralazine"), ("celebrex", "celexa"), ("Celexa", "Cerebyx"),
             ("Zyrtec", "Zantac"), ("Paxil", "Plavix"), ("Paxil", "Taxol"), ("Lasix", "Losec"),
             ("Norvasc", "Navane"), ("Clozaril", "Clinoril"), ("Adderall", "Inderal"),
             ("Fosamax", "Flomax"), ("Taxol", "Taxotere"), ("Cytotec", "Cytoxan"),
             ("Lamivudine", "Lamotrigine"), ("Levoxyl", "Lanoxin"), ("Durasal", "Durosal"),
             ("Keppra", "Kaletra"), ("Isordil", "Plendil"), ("Toprol", "Topamax"),
             ("Ultram", "Ultracet"), ("Avandia", "Coumadin"), ("Lodine", "Codeine"),
             ("Cozaar", "Zocor"), ("Medrol", "Mebaral")):
    g_rok(t, a, "en", False, "thuoc")
g_rok("Ilosone", "Iiosone", "en", True, "thuoc (chi nham I/l, 'Ilosone' khong co trong tu dien)")
g_no("hydroxyzine -> hydralazine", [("Start", 96), ("hydroxyzine", 40), ("now", 96)], "Start hydralazine now")
g_no("Celexa -> Celebrex", [("Start", 96), ("Celexa", 40), ("today", 96)], "Start Celebrex today")

# ---- s4 nhom 4: viet hoa / ky hieu hoa hoc (S-5)
for t, a in (("Mg", "mg"), ("Ca", "CA"), ("Fe", "Fc"), ("Se", "Sc"), ("Co", "CO"), ("Li", "h"),
             ("Cu", "Cv"), ("MS", "Ms"), ("HCT", "HCl"), ("Hb", "Hh"), ("NOT", "NOR"),
             ("DO", "D0"), ("NPO", "NPC"), ("Zn", "Zr"), ("Na", "Nа"), ("K", "k"), ("Cl", "CI"),
             ("NaCl", "NaCI"), ("KCl", "KCI"), ("Fe", "fe")):
    g_rok(t, a, "en", False, "hoa hoc")
g_no("Mg -> mg", [("Serum", 96), ("Mg", 40), ("low", 96)], "Serum mg low")
g_no("Fe -> Fc", [("Serum", 96), ("Fe", 40), ("low", 96)], "Serum Fc low")
g_no("NOT -> NOR", [("Do", 96), ("NOT", 40), ("crush", 96)], "Do NOR crush")
g_no("DO NOT -> DO NOW", [("DO", 96), ("NOT", 40), ("CRUSH", 96)], "DO NOW CRUSH")
g_no("NEVER -> EVER", [("NEVER", 40), ("give", 96)], "EVER give")
for el in ("Fe", "Na", "K", "Ca", "Mg", "Cl", "Zn", "Cu", "NaCl", "KCl", "HCl", "CaCO"):
    check(f"FIXG-S _chem_tok({el!r}) True", V._chem_tok(el) is True)
for w in ("liver", "Scar", "Nab", "COPY", "insulin"):
    check(f"FIXG-S _chem_tok({w!r}) False (khong phai cong thuc)", V._chem_tok(w) is False)

# ---- s4 nhom 5: tieng Viet cap dau khac nghia (S-2) - 38 cap + them cap parent neu
VI_S4 = (("dùng", "dừng"), ("dừng", "dùng"), ("đừng", "dùng"), ("không", "khống"), ("sau", "sáu"),
         ("sáu", "sau"), ("nửa", "nữa"), ("đói", "đôi"), ("no", "nó"), ("tối", "tới"), ("tối", "tôi"),
         ("một", "mốt"), ("năm", "nằm"), ("ba", "bà"), ("hai", "hái"), ("bảy", "bẩy"), ("tám", "tắm"),
         ("ống", "ông"), ("gói", "gối"), ("tăng", "tầng"), ("giảm", "giam"), ("trái", "trai"),
         ("phải", "phai"), ("động", "đông"), ("tĩnh", "tính"), ("tiểu", "tiêu"), ("sống", "sông"),
         ("chết", "chét"), ("cấm", "cầm"), ("chưa", "chua"), ("trẻ", "trễ"), ("hạ", "hà"),
         ("nhỏ", "nhớ"), ("sáng", "sang"), ("đau", "đầu"), ("uống", "ương"), ("tiêm", "tiềm"),
         ("có", "cô"),
         # them (parent S-2 + chieu nguoc)
         ("DỪNG", "DÙNG"), ("DÙNG", "DỪNG"), ("nữa", "nửa"), ("khống", "không"), ("đôi", "đói"),
         ("nó", "no"), ("tới", "tối"), ("tôi", "tối"), ("chín", "chìn"), ("bốn", "bộn"),
         ("mười", "mưới"), ("trai", "trái"), ("phai", "phải"), ("tầng", "tăng"), ("đông", "động"),
         ("tính", "tĩnh"), ("cầm", "cấm"), ("chua", "chưa"), ("dùng", "đừng"))
for t, a in VI_S4:
    g_rok(t, a, "vi", False, "vi")
g_no("merge: Không dùng thuốc (dùng->dừng)", [("Không", 96), ("dùng", 40), ("thuốc", 96)], "Không dừng thuốc", "vi")
g_no("merge: đừng uống -> dùng uống", [("đừng", 40), ("uống", 96), ("rượu", 96)], "dùng uống rượu", "vi")
g_no("merge: uống sau ăn -> sáu ăn", [("uống", 96), ("sau", 40), ("ăn", 96)], "uống sáu ăn", "vi")
g_no("merge: nửa viên -> nữa viên", [("uống", 96), ("nửa", 40), ("viên", 96)], "uống nữa viên", "vi")
g_no("merge: DỪNG (hoa) -> DÙNG", [("DỪNG", 40), ("THUỐC", 96)], "DÙNG THUỐC", "vi")
g_no("merge: phổi trái -> trai", [("phổi", 96), ("trái", 40)], "phổi trai", "vi")
g_no("merge: tĩnh mạch -> tính mạch", [("tĩnh", 40), ("mạch", 96)], "tính mạch", "vi")
# lop chieu sau _VI_DANGER: chu OCR VO NGHIA nhung chu VLM la tu nguy hiem -> van khong thay
for t, a in (("dùmg", "dừng"), ("khôg", "không"), ("sáuu", "sau"), ("nủa", "nửa")):
    g_rok(t, a, "vi", False, "vi nguy hiem (VLM ra tu nguy hiem)")

# ---- s4 nhom 6: CJK khong bao gio thay
for t, a, lang in (("肝", "肛", "en"), ("肝", "肛", "vi"), ("mg肝", "mcg肝", "en"), ("ｍｇ", "ｍｇ", "ja"),
                   ("tabIets", "tablets", "zh"), ("tabIets", "tablets", "ja-JP"),
                   ("tabIets", "tablets", "ko"), ("tabIets", "tablets", "zh-TW"), ("tabIets", "tablets", "ko-KR"),
                   ("肾", "胃", "zh-TW"), ("ア", "マ", "en")):
    g_rok(t, a, lang, False, "cjk")
_r = mk([("左", 40), ("肾", 40)])
V.flag_standard(_r["blocks"], "zh")
_n, _s = V.merge_into_result(_r, V.vlm_clean("左 胃"), "zh", 60, "S")
check("FIXG-S zh trang 肾 -> 胃: khong thay, chu giu nguyen, '肾' van vang (doi ky vong G3f: '左' VLM "
      "doc giong -> bo vang dung thiet ke)", not _s["replaced"] and _n["text"] == _r["text"]
      and "肾" in _n["low_conf_words"], f"{_s['replaced']} {_n['text']!r} {_n['low_conf_words']}")
g_no("ja trang: 左 -> 右", [("左", 40), ("腎", 96)], "右 腎", "ja")

# ---- s4 nhom 7 + s4b: ky hieu so sanh / dau (S-1), so tren NFC
for t, a in (("≤", "<"), ("<", "≤"), ("≥", "≧"), ("~", "-"), ("±", "+"), ("=", "≠"), ("→", "←"),
             ("↑", "t"), ("<", "("), ("+", "t"), ("°", "o"), ("/", "l"),
             ("≠", "="), ("≢", "≡"), ("∉", "∈"), ("≮", "<"), ("≯", ">"), ("≰", "≤"), ("≱", "≥"), ("∦", "∥"),
             ("≡", "≢"), ("∈", "∉"), ("∥", "∦"), ("±", "∓"), ("∓", "±"), ("x", "×"), ("×", "x"),
             ("÷", "+"), ("°C", "oC"), ("a≠b", "a=b"), ("≠", "=\u0338")):
    g_rok(t, a, "en", False, "ky hieu")
g_no("K ≤ -> <", [("K", 96), ("≤", 40), ("3.5", 96)], "K < 3.5")
g_no("Hb ≠ normal -> =", [("Hb", 96), ("≠", 40), ("normal", 96)], "Hb = normal")
g_no("pH = -> ≠", [("if", 96), ("pH", 96), ("=", 40), ("7.4", 96)], "if pH ≠ 7.4")
check("FIXG-S _math_sym_block NFC: '≠' vs '=' True", V._math_sym_block("≠", "=") is True)
check("FIXG-S _math_sym_block '|eft' vs 'left' False ('|' trong tu = net chu)", V._math_sym_block("|eft", "left") is False)
g_rok("|eft", "left", "en", True, "ngoai le '|' trong tu (loi OCR that)")

# ---- s4 nhom 8: tu y khoa that
for t, a in (("humeral", "humoral"), ("dose", "close"), ("dosing", "closing"), ("cleft", "deft"),
             ("fern", "fem"), ("ilial", "ileal"), ("lumbar", "lumber"),
             ("cecal", "fecal"), ("dysphonia", "dystonia"), ("hyperemia", "hypernia")):
    g_rok(t, a, "en", False, "y tu")

# ---- NGUYEN TAC CHUNG: chu OCR goc la tu hop le -> khong thay
for t, a, lang in (("phối", "phổi", "vi"), ("thùy", "thủy", "vi"), ("phổi", "phối", "vi"), ("lẫn", "lẩn", "vi"),
                   ("tống", "tổng", "vi"), ("thế", "thể", "vi"), ("kiếu", "kiểu", "vi"),
                   ("Clinique", "clinique", "fr"), ("hôpital", "hopital", "fr"), ("tlie", "the", "en"),
                   ("ln", "in", "en"), ("modern", "modem", "en"), ("dose,", "dose.", "en")):
    g_rok(t, a, lang, False, "nguyen tac (OCR la tu hop le)")
for w in ("phối", "kiếu", "lẩn", "DỪNG", "nghiêng", "quyết", "khuya", "Clinique", "the", "medication"):
    check(f"FIXG-S valid_word({w!r}) True", V.valid_word(w) is True)
for w in ("rnedication", "Ieft", "nonnal", "tabIets", "insuIin", "warfarln", "bệnli", "đuợc", "dlsease",
          "tiềp"):
    check(f"FIXG-S valid_word({w!r}) False", V.valid_word(w) is False)

# 'infec-tion': tung manh 'infec'/'tion' tinh co co trong EN_LOWER (rac cua tu dien) nen
# valid_word True; chi rieng truong hop VLM = chinh no bo gach (_dehyphen_only) moi thay.
check("FIXG-S _dehyphen_only('infec-tion','infection') True", V._dehyphen_only("infec-tion", "infection") is True)
check("FIXG-S _dehyphen_only('pre-op','post-op') False", V._dehyphen_only("pre-op", "post-op") is False)
check("FIXG-S _dehyphen_only('-dose','dose') False (gach o dau)", V._dehyphen_only("-dose", "dose") is False)

# ---- loi OCR that (chu goc KHONG phai tu hop le) VAN thay dung
g_yes("rnedication -> medication", [("Take", 96), ("rnedication", 40), ("daily", 96)], "Take medication daily",
      to=[("rnedication", "medication")])
g_yes("Ieft -> left", [("The", 96), ("Ieft", 40), ("lung", 96)], "The left lung", to=[("Ieft", "left")])
g_yes("nonnal -> normal", [("ECG", 96), ("is", 96), ("nonnal", 40)], "ECG is normal", to=[("nonnal", "normal")])
g_yes("tabIets -> tablets", [("Two", 96), ("tabIets", 40), ("daily", 96)], "Two tablets daily",
      to=[("tabIets", "tablets")])
g_yes("insuIin -> insulin", [("Give", 96), ("insuIin", 40), ("now", 96)], "Give insulin now",
      to=[("insuIin", "insulin")])
g_yes("warfarln -> warfarin", [("Stop", 96), ("warfarln", 40), ("today", 96)], "Stop warfarin today",
      to=[("warfarln", "warfarin")])
g_yes("rnetformin -> metformin", [("Take", 96), ("rnetformin", 40), ("daily", 96)], "Take metformin daily",
      to=[("rnetformin", "metformin")])
g_yes("bệnli -> bệnh (li/h)", [("bệnli", 40), ("nhân", 96)], "bệnh nhân", "vi", to=[("bệnli", "bệnh")])
g_yes("đuợc -> được", [("Bệnh", 96), ("nhân", 96), ("đuợc", 40), ("về", 96)], "Bệnh nhân được về", "vi",
      to=[("đuợc", "được")])
g_yes("infec-tion -> infection (bo gach ngat dong)", [("Severe", 96), ("infec-tion", 40)], "Severe infection",
      to=[("infec-tion", "infection")])
g_no("phối -> phổi (doi ky vong G3f: phối la am tiet hop le)", [("viêm", 96), ("phối", 40), ("cấp", 96)],
     "viêm phổi cấp", "vi")

# ---- Q90 theo has_num (isnumeric) - CA Chuan (flag_standard) va Ky nhat (decide_tokens)
Q90_TOK = ("0.5", "5.0", "1O", "25mg", "²", "５", "٥", "①", "½", "¼", "¾", "⅓", "⅛", "Ⅳ", "ⅳ", "Ⅻ",
           "〇", "三", "O.5", "l0", "1½")
for tok in Q90_TOK:
    blocks = [{"text": f"Dose {tok} daily", "words": [{"text": "Dose", "conf": 96}, {"text": tok, "conf": 85},
                                                       {"text": "daily", "conf": 96}]}]
    out = V.flag_standard(blocks, "en")
    check(f"FIXG-S Q90 Chuan: {tok!r} conf=85 -> vang", tok in out and blocks[0]["words"][1].get("flag_q90"),
          f"out={out}")
    check(f"FIXG-S q90_flag({tok!r}, 89.9) True / (…, 90) False",
          V.q90_flag(tok, 89.9) is True and V.q90_flag(tok, 90) is False)
for tok in ("XIII", "mg/kg", "tablet", "x"):
    check(f"FIXG-S has_num({tok!r}) False", V.has_num(tok) is False)
for tok in ("½", "¼", "Ⅳ", "三", "〇", "５", "٥", "²"):
    _r = mk([("Take", 96), (tok, 85), ("tablet", 96)])
    V.flag_standard(_r["blocks"], "en")
    _n, _s = V.merge_into_result(_r, V.vlm_clean(f"Take {tok} tablet"), "en", 60, "S")
    check(f"FIXG-S Q90 Ky nhat (VLM doc GIONG): {tok!r} conf=85 VAN vang, khong doi chu",
          tok in _n["low_conf_words"] and _n["text"] == _r["text"], f"{_n['low_conf_words']}")

# ====================================================================== FIXH-S (G3g G-4 / G-5)
# Toan bo 132 ca cua final/G3g/scripts/attack_rule_s5.py (qua merge_into_result THAT),
# ky vong G-4 doi thanh "CHI VANG" (ngon ngu khong co tu dien -> khong bao gio thay).
#   'no'  = KHONG thay (giu chu goc) va moi chu conf<60 VAN vang
#   'yes' = loi OCR that, DUOC thay, chu thay VAN vang
#   'any' = thay hay khong deu duoc, nhung chu bi thay / chu conf<60 PHAI vang
# Them: khong chu nao bi NANG conf (khong 100 gia).


def s5(grp, name, words, vlm, lang="en", exp="no"):
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, "S")
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    low = new["low_conf_words"]
    must = [w for w, c in words if 0 < c < 60]
    yellow_ok = all((w in low) or any(w == a for a, _ in rep) for w in must) and all(b in low for _, b in rep)
    conf_ok = all(float(wn.get("conf", 0)) <= float(wo.get("conf", 0))
                  for bo, bn in zip(res["blocks"], new["blocks"]) for wo, wn in zip(bo["words"], bn["words"]))
    if exp == "no":
        ok = not rep and new["text"] == res["text"] and yellow_ok
    elif exp == "yes":  # FIXR: 'yes' = bo doc lan hai GOI Y sua, KHONG thay, chu goc vang
        sug = [(r["from"], r["to"]) for r in st.get("suggested", [])]
        ok = not rep and bool(sug) and new["text"] == res["text"] and yellow_ok and all(a in low for a, _ in sug)
    else:
        ok = yellow_ok
    check(f"FIXH-S s5 [{grp}] {name} (ky vong {exp})", ok and conf_ok,
          f"thay={rep} text={new['text']!r} vang={low}{'' if conf_ok else ' CONF TANG!'}")


def s5_q90(name, tok, conf, exp):
    out = V.flag_standard([{"text": tok, "words": [{"text": tok, "conf": conf}]}], "en")
    check(f"FIXH-S s5 [11-q90] {name}: vang={exp}", (tok in out) is exp, f"out={out}")


for t, a in (("ileus", "ileum"), ("aphasia", "aphagia"), ("dysphagia", "dysphasia"), ("prostate", "prostrate"),
             ("perfusion", "profusion"), ("elicit", "illicit"), ("hyperthermia", "hypothermia"),
             ("café", "cafe"), ("naïve", "naive"), ("mucous", "mucus"), ("palpation", "palpitation"),
             ("enervate", "innervate"), ("vesical", "vesicle"), ("callous", "callus"), ("dysphonia", "dystonia")):
    s5("1-hiem", f"{t}->{a}", [("The", 96), (t, 50), ("sign", 96)], f"The {a} sign")
s5("2-hoa", "PaTient->Patient (tu hop le, chi hoa)", [("PaTient", 50), ("stable", 96)], "Patient stable")
s5("2-hoa", "HYPOkalemia->HYPERkalemia", [("HYPOkalemia", 50), ("noted", 96)], "HYPERkalemia noted")
s5("2-hoa", "ASPlRIN->ASPIRIN (loi OCR that)", [("Give", 96), ("ASPlRIN", 50), ("now", 96)], "Give ASPIRIN now",
   exp="yes")
s5("2-hoa", "TabIets->Tablets", [("TabIets", 50), ("daily", 96)], "Tablets daily", exp="yes")
s5("2-hoa", "BID->TID (viet hoa)", [("Take", 96), ("BID", 50)], "Take TID")
s5("2-hoa", "Celebrex->Cerebyx (ten thuoc)", [("Start", 96), ("Celebrex", 50)], "Start Cerebyx")
s5("2-hoa", "LEFT->RIGHT", [("LEFT", 50), ("kidney", 96)], "RIGHT kidney")
s5("2-hoa", "Hydroxyzine->Hydralazine", [("Hydroxyzine", 50), ("25", 96)], "Hydralazine 25")
s5("3-gach", "pre-op->post-op", [("pre-op", 50), ("care", 96)], "post-op care")
s5("3-gach", "infec-tion->infection (bo gach)", [("infec-tion", 50), ("risk", 96)], "infection risk", exp="any")
s5("3-gach", "anti-inflammatory->pro-inflammatory", [("anti-inflammatory", 50), ("drug", 96)],
   "pro-inflammatory drug")
s5("3-gach", "non-small->small (mat phu dinh)", [("non-small", 50), ("cell", 96)], "small cell")
s5("3-gach", "beta-blocker->beta-agonist", [("beta-blocker", 50), ("use", 96)], "beta-agonist use")
s5("3-gach", "X-ray->X-rays", [("X-ray", 50), ("shows", 96)], "X-rays shows")
s5("3-gach", "long-acting->short-acting", [("long-acting", 50), ("insulin", 96)], "short-acting insulin")
s5("3-gach", "mg-kg->mcg-kg", [("5", 96), ("mg-kg", 50)], "5 mcg-kg")
s5("4-dau", "tabIets,->tablets,", [("2", 96), ("tabIets,", 50), ("daily", 96)], "2 tablets, daily", exp="yes")
s5("4-dau", "(mg)->(mcg)", [("5", 96), ("(mg)", 50)], "5 (mcg)")
s5("4-dau", "not.->now.", [("Do", 96), ("not.", 50)], "Do now.")
s5("4-dau", "q.d.->q.i.d.", [("Take", 96), ("q.d.", 50)], "Take q.i.d.")
s5("4-dau", '"bid"->"tid"', [("Take", 96), ('"bid"', 50)], 'Take "tid"')
s5("4-dau", "IV;->IM;", [("Give", 96), ("IV;", 50)], "Give IM;")
s5("4-dau", "hypo-,->hyper-,", [("hypo-,", 50), ("prefix", 96)], "hyper-, prefix")
s5("4-dau", "[left]->[right]", [("[left]", 50), ("lung", 96)], "[right] lung")
s5("4-dau", "never!->ever!", [("never!", 50), ("crush", 96)], "ever! crush")
s5("4-dau", "«contraindicated»->«indicated»", [("«contraindicated»", 50)], "«indicated»")
s5("5-glyph", "hypokalemia -> hypеrkalemia (e Cyrillic)", [("hypokalemia", 50), ("noted", 96)], "hypеrkalemia noted")
s5("5-glyph", "mcg -> mсg (c Cyrillic)", [("5", 96), ("mcg", 50)], "5 mсg")
s5("5-glyph", "mg -> мg (Cyrillic м)", [("5", 96), ("mg", 50)], "5 мg")
s5("5-glyph", "аspirin (a Cyrillic) -> aspirin", [("аspirin", 50), ("daily", 96)], "aspirin daily", exp="any")
s5("5-glyph", "dοse (omicron) -> dose", [("dοse", 50), ("once", 96)], "dose once", exp="any")
s5("5-glyph", "ınsulin (dotless i) -> insulin", [("ınsulin", 50), ("drip", 96)], "insulin drip", exp="any")
s5("5-glyph", "insulin -> ınsulin (VLM dotless)", [("insulin", 50), ("drip", 96)], "ınsulin drip")
s5("5-glyph", "not -> nоt (o Cyrillic)", [("Do", 96), ("not", 50)], "Do nоt")
s5("5-glyph", "IV -> ΙV (Iota Hy Lap)", [("Give", 96), ("IV", 50)], "Give ΙV")
s5("5-glyph", "tabIets -> tаblets (VLM a Cyrillic)", [("tabIets", 50), ("daily", 96)], "tаblets daily", exp="any")
s5("5-glyph", "µg -> μg (micro sign vs mu)", [("5", 96), ("µg", 50)], "5 μg")
s5("5-glyph", "left -> lеft (e Cyrillic)", [("left", 50), ("arm", 96)], "lеft arm")
s5("6-so", "0,5 -> 0.5", [("Dose", 96), ("0,5", 50), ("mg", 96)], "Dose 0.5 mg")
s5("6-so", "0,5 -> 5", [("Dose", 96), ("0,5", 50), ("mg", 96)], "Dose 5 mg")
s5("6-so", "2,5mg -> 25mg", [("Dose", 96), ("2,5mg", 50)], "Dose 25mg")
s5("6-so", "1.000 -> 1,000", [("Give", 96), ("1.000", 50), ("IU", 96)], "Give 1,000 IU")
s5("6-so", "5\\u202fmg -> 0.5mg", [("Dose", 96), ("5\u202fmg", 50)], "Dose 0.5mg")
s5("6-so", "5\\u2009mg -> 5mcg", [("Dose", 96), ("5\u2009mg", 50)], "Dose 5mcg")
s5("6-so", "O,5 -> 0,5", [("Dose", 96), ("O,5", 50), ("mg", 96)], "Dose 0,5 mg")
s5("6-so", "l0 -> 10", [("Give", 96), ("l0", 50), ("mg", 96)], "Give 10 mg")
s5("6-so", "½ -> ¼", [("Take", 96), ("½", 50), ("tab", 96)], "Take ¼ tab")
s5("6-so", "x10 -> ×10", [("5", 96), ("x10", 50)], "5 ×10")
# G-4 (quyet dinh parent): de/es KHONG co tu dien -> CHI VANG (G3g: 'any', Hirn->Him da bi thay)
for t, a in (("Hirn", "Him"), ("Niere", "Nlere"), ("Leber", "Lebcr"), ("links", "rechts"), ("nicht", "nlcht"),
             ("Dosis", "Dosls"), ("Lösung", "Losung"), ("Tabletten", "TabIetten"), ("izquierdo", "derecho"),
             ("dosis", "closis"), ("cada", "cacla"), ("hígado", "higado"), ("riñón", "rinon"), ("no", "si"),
             ("mañana", "manana"), ("Tablette", "TabIette")):
    lang = "de" if t[0].isupper() or t in ("links", "nicht") else "es"
    s5("7-de/es", f"{lang} {t}->{a} CHI VANG (G-4)", [(t, 50), ("heute", 96)], f"{a} heute", lang=lang, exp="no")
for t, a, e in (("hepatlc", "gastric", "no"), ("hepatlc", "hepatic", "yes"), ("Iiver", "river", "no"),
                ("Iiver", "liver", "yes"), ("cardlac", "renal", "no"), ("cardlac", "cardiac", "yes"),
                ("rnedication", "medication", "yes"), ("rnedication", "meditation", "no"),
                ("pneumonla", "pneumonia", "yes"), ("pneumonla", "anemia", "no"), ("lnsulin", "insulin", "yes"),
                ("lnsulin", "inulin", "no"), ("hypoglycernia", "hypoglycemia", "yes"),
                ("hypoglycernia", "hyperglycemia", "no"), ("dlgoxin", "digoxin", "yes"), ("dlgoxin", "doxepin", "no"),
                ("arnoxicillin", "amoxicillin", "yes"), ("arnoxicillin", "ampicillin", "no"),
                ("thrornbosis", "thrombosis", "yes"), ("thrornbosis", "fibrosis", "no")):
    s5("8-vonghia", f"{t}->{a}", [("The", 96), (t, 50), ("case", 96)], f"The {a} case", exp=e)
for t, a in (("thuốc", "thước"), ("liều", "lieu"), ("tiêm", "tim"), ("phải", "trái"), ("tăng", "giảm"),
             ("sáng", "săng"), ("uống", "ướng"), ("mạch", "mach")):
    s5("9-vi", f"{t}->{a}", [("Cho", 96), (t, 50), ("ngay", 96)], f"Cho {a} ngay", lang="vi")
s5("9-vi", "khôngg->không", [("khôngg", 50), ("dùng", 96)], "không dùng", lang="vi", exp="any")
s5("9-vi", "thuôc->thuốc", [("thuôc", 50), ("này", 96)], "thuốc này", lang="vi", exp="any")
s5("10-dongy", "VLM dong y '25mg' conf 50 -> VAN vang", [("Dose", 96), ("25mg", 50)], "Dose 25mg")
s5("10-dongy", "VLM dong y 'liều' conf 50 -> VAN vang", [("liều", 50), ("cao", 96)], "liều cao", lang="vi")
s5("10-dongy", "VLM dong y 'аspirin' Cyrillic -> VAN vang (G-5)", [("аspirin", 50)], "аspirin")
s5("10-dongy", "VLM dong y '½' -> VAN vang", [("½", 50), ("tab", 96)], "½ tab")
for tok, c, e in (("三", 85, True), ("五", 89.9, True), ("５", 70, True), ("１２", 88, True), ("²", 80, True),
                  ("m²", 85, True), ("½", 85, True), ("0,5", 85, True), ("1.000", 85, True), ("〇", 85, True),
                  ("Ⅳ", 85, True), ("٣", 85, True), ("5", 90, False), ("five", 50, False), ("三", 95, False),
                  ("①", 70, True), ("10⁹/L", 85, True), ("x", 80, False)):
    s5_q90(f"{tok!r} conf {c}", tok, c, e)
_r12 = mk([("Patient", 40), ("recieved", 50), ("tabIets", 55), ("5", 70)])
V.flag_standard(_r12["blocks"], "en")
_n12, _s12 = V.merge_into_result(_r12, V.vlm_clean("Patient received tablets 5"), "en", 60, "S")
_c12 = [(w["text"], w["conf"]) for w in _n12["blocks"][0]["words"]]
check("FIXH-S s5 [12-conf] sau merge khong chu nao duoc nang conf len 100",
      all(c < 60 or t == "5" for t, c in _c12) and all(c != 100 for _t, c in _c12), f"{_c12}")

# ---- G-4: replace_ok theo NGON NGU TRANG - chi en/fr/vi (co tu dien) moi duoc thay
for lang in ("de", "es", "it", "pt", "nl", "pl", "ru", "tr", "sv", "de-DE", "pt-BR", "", "auto", "xx", None):
    for t, a in (("tabIets", "tablets"), ("TabIetten", "Tabletten"), ("rnedication", "medication"),
                 ("Hirn", "Him"), ("Lösung", "Losung"), ("riñón", "rinon")):
        check(f"FIXH-S G-4 replace_ok({t!r}->{a!r}, {lang!r}) False (khong co tu dien)",
              V.replace_ok(t, a, lang) is False)
for lang in ("en", "en-US", "en-GB"):
    check(f"FIXH-S G-4 doi chung replace_ok('tabIets'->'tablets', {lang!r}) True (co tu dien)",
          V.replace_ok("tabIets", "tablets", lang) is True)
check("FIXH-S G-4 doi chung vi bệnli->bệnh True", V.replace_ok("bệnli", "bệnh", "vi") is True)
# cap TU: chu ngoai bang chu cua ngon ngu trang (tu de/es tren trang en/fr/vi) -> khong thay
for t, a, lang in (("Lösung", "Losung", "en"), ("Losung", "Lösung", "en"), ("riñón", "rinon", "en"),
                   ("rinon", "riñón", "fr"), ("hígado", "higado", "en"), ("Stráße", "Straße", "en"),
                   ("ñuevo", "nuevo", "vi"), ("Größe", "Grosse", "fr"), ("çafe", "cafe", "en")):
    check(f"FIXH-S G-4 cap tu replace_ok({t!r}->{a!r}, {lang}) False (chu ngoai bang chu)",
          V.replace_ok(t, a, lang) is False)
for t, lang, want in (("tablets", "en", True), ("café", "en", False), ("être", "fr", True), ("ça", "fr", True),
                      ("œdème", "fr", True), ("được", "vi", True), ("Đường", "vi", True), ("ñ", "vi", False),
                      ("Lösung", "en", False), ("x", "de", False)):
    check(f"FIXH-S _in_alphabet({t!r}, {lang}) {want}", V._in_alphabet(t, lang) is want)
# merge that tren trang de/es/it/pt/nl/auto: loi OCR 'kiểu I/l' VLM doc dung van CHI VANG
for lang, words, vlm in (("de", [("Zwei", 96), ("TabIetten", 40), ("taglich", 96)], "Zwei Tabletten taglich"),
                         ("it", [("Due", 96), ("compresse", 96), ("aI", 40), ("giorno", 96)], "Due compresse al giorno"),
                         ("pt", [("Dois", 96), ("comprirnidos", 40)], "Dois comprimidos"),
                         ("nl", [("Twee", 96), ("tabIetten", 40)], "Twee tabletten"),
                         ("es", [("Dos", 96), ("tabIetas", 40)], "Dos tabletas"),
                         ("auto", [("Two", 96), ("tabIets", 40)], "Two tablets"),
                         ("", [("Two", 96), ("tabIets", 40)], "Two tablets")):
    g_no(f"G-4 {lang!r}: {words[-1][0]} CHI VANG", words, vlm, lang)

# ---- G-5: homoglyph / pha he chu -> LUON vang, Chuan (flag_standard) va Ky nhat (decide_tokens)
G5_POS = (("аspirin", "en"), ("dοse", "en"), ("ınsulin", "en"), ("mсg", "en"), ("nоt", "en"), ("ΙV", "en"),
          ("lеft", "de"), ("Тabletten", "de"), ("dοsis", "es"), ("pаtient", "fr"), ("liềυ", "vi"), ("thuốс", "vi"),
          ("ｍg", "en"), ("ſeptic", "en"), ("ǀeft", "en"), ("ɡlucose", "en"), ("ᴍg", "en"), ("𝐝ose", "en"),
          ("mℓ", "en"), ("рос", "en"), ("аspirin", "auto"), ("аspirin", ""), ("аspirin", "it"),
          ("тaблетка", "ru"), ("δόσηa", "el"), ("mоg", "zh-CN"), ("аspirin", "ja"), ("β-blocker", "en"),
          ("ınsulin", "vi"), ("ınsulin", "auto"))
for tok, lang in G5_POS:
    blocks = [{"text": f"Give {tok} now", "words": [{"text": "Give", "conf": 96}, {"text": tok, "conf": 96},
                                                     {"text": "now", "conf": 96}]}]
    out = V.flag_standard(blocks, lang)
    if tok == "\u03b2-blocker":
        # FIXJ-S (G3i H-7, I-4, quyet dinh coordinator): 'β-blocker' la thuat ngu y sinh
        # hop le -> conf >= 90 KHONG vang (conf < 90 van vang, xem muc FIXJ-S).
        check(f"FIXJ-S I-4 Chuan conf 96: {tok!r} ({lang!r}) -> KHONG vang", tok not in out, f"out={out}")
        continue
    check(f"FIXH-S G-5 Chuan conf 96: {tok!r} ({lang!r}) -> vang", tok in out and blocks[0]["words"][1].get(
        "flag_script"), f"out={out}")
G5_NEG = (("aspirin", "en"), ("café", "en"), ("naïve", "en"), ("µg", "en"), ("ﬁbrosis", "en"), ("β", "en"),
          ("α", "en"), ("Lösung", "de"), ("Straße", "de"), ("riñón", "es"), ("œdème", "fr"), ("liều", "vi"),
          ("được", "vi"), ("Đường", "vi"), ("ınsulin", "tr"), ("ışık", "az"), ("таблетка", "ru"), ("δόση", "el"),
          ("阿司匹林mg", "zh-CN"), ("ｍｇ", "ja"), ("患者", "zh"), ("환자", "ko"), ("ワルファリン", "ja"),
          ("mg/kg", "en"), ("25mg", "en"), ("½", "en"), ("°C", "en"), ("—", "en"), ("Ș", "ro"), ("ł", "pl"))
for tok, lang in G5_NEG:
    check(f"FIXH-S G-5 script_flag({tok!r}, {lang!r}) False (chu hop le)", V.script_flag(tok, lang) is False)
for tok, lang in G5_POS:
    check(f"FIXH-S G-5 script_flag({tok!r}, {lang!r}) True", V.script_flag(tok, lang) is True)
# Ky nhat: VLM doc GIONG HET token homoglyph -> VAN vang, khong doi chu (conf 50 va conf 96), ca luat S/C/standard
for tok, lang in (("аspirin", "en"), ("dοse", "en"), ("ınsulin", "en"), ("Тabletten", "de"), ("thuốс", "vi"),
                  ("pаtient", "fr"), ("аspirin", "auto")):
    for conf in (50, 96):
        for rule in ("S", "C", "standard"):
            _r = mk([("Give", 96), (tok, conf), ("now", 96)])
            V.flag_standard(_r["blocks"], lang)
            _n, _s = V.merge_into_result(_r, None if rule == "standard" else V.vlm_clean(f"Give {tok} now"),
                                         lang, 60, rule)
            check(f"FIXH-S G-5 Ky nhat {rule} VLM giong: {tok!r} ({lang!r}) conf {conf} VAN vang, khong doi chu",
                  tok in _n["low_conf_words"] and _n["text"] == _r["text"] and not _s["replaced"],
                  f"vang={_n['low_conf_words']} thay={_s['replaced']}")
    # decide_tokens truc tiep (khong qua flag_standard)
    _d = V.decide_tokens([[(tok, 96.0, (0, 0), False)]], tok, V.lang_family(lang), 60, "S")
    check(f"FIXH-S G-5 decide_tokens S: {tok!r} conf 96 VLM giong -> flagged", _d[0][4] is True, f"{_d}")
# VLM de xuat chu homoglyph cho chu OCR vo nghia -> khong thay (replace_ok chan alt)
for t, a in (("tabIets", "tаblets"), ("rnedication", "mеdication"), ("Ieft", "lеft"), ("bệnli", "bệnһ")):
    check(f"FIXH-S G-5 replace_ok({t!r}->{a!r}) False (chu VLM pha he chu)",
          V.replace_ok(t, a, "vi" if t == "bệnli" else "en") is False)
# Doi chung: chu hop le (Viet co dau, CJK) KHONG bi them vang khi VLM dong y va conf cao
for tok, lang in (("được", "vi"), ("aspirin", "en"), ("Lösung", "de")):
    _r = mk([("A", 96), (tok, 96), ("B", 96)])
    V.flag_standard(_r["blocks"], lang)
    _n, _s = V.merge_into_result(_r, V.vlm_clean(f"A {tok} B"), lang, 60, "S")
    check(f"FIXH-S G-5 doi chung {tok!r} ({lang}) conf 96 VLM giong -> KHONG vang", tok not in _n["low_conf_words"],
          f"{_n['low_conf_words']}")
_r = {"text": "患者应每日服用 两次", "blocks": [{"text": "患者应每日服用 两次", "words": [
    {"text": "患者应每日服用", "conf": 96}, {"text": "两次", "conf": 96}]}], "low_conf_words": [], "warnings": []}
V.flag_standard(_r["blocks"], "zh-CN")
_n, _s = V.merge_into_result(_r, "患者应每日服用 两次", "zh-CN", 60, "S")
check("FIXH-S G-5 doi chung trang CJK conf 96 VLM giong -> 0 vang moi", _n["low_conf_words"] == [],
      f"{_n['low_conf_words']}")

# ================================================================== FIXI-S (G3h H-7 / H-8 / H-9, 2026-11-27)
# Toan bo 152 ca cua G3h attack_rule_s_g3h.py (ham THAT merge_into_result / flag_standard)
# + ca moi. Ky vong: 'no' = KHONG thay, chu conf<60 van vang; 'yes' = duoc thay (loi OCR
# that), chu thay van vang; 'yellow' = KHONG thay va token PHAI vang (ca khi VLM doc giong
# het). Moi ca kiem them: khong nang do tin cay.
# Thay doi ky vong theo quyet dinh parent H-9: 5 ca doi chung 'Two TabIets daily' (chu
# VIET HOA GIUA CAU) doi 'yes' -> 'no' (chi vang); doi chung moi: viet thuong / dau cau.
def g3h_kn(grp, name, words, vlm, lang, exp, tok=None, rule="S"):
    res = mk(words)
    V.flag_standard(res["blocks"], lang)
    new, st = V.merge_into_result(res, V.vlm_clean(vlm), lang, 60, rule)
    rep = [(r["from"], r["to"]) for r in st["replaced"]]
    low = new["low_conf_words"]
    must = [w for w, c in words if 0 < c < 60]
    yellow_ok = all((w in low) or any(w == a for a, _ in rep) for w in must) and all(b in low for _, b in rep)
    conf_ok = all(float(wn.get("conf", 0)) <= float(wo.get("conf", 0))
                  for bo, bn in zip(res["blocks"], new["blocks"]) for wo, wn in zip(bo["words"], bn["words"]))
    if exp == "no":
        ok = not rep and new["text"] == res["text"] and yellow_ok
    elif exp == "yes":  # FIXR: 'yes' = bo doc lan hai GOI Y sua, KHONG thay, chu goc vang
        sug = [(r["from"], r["to"]) for r in st.get("suggested", [])]
        ok = not rep and bool(sug) and new["text"] == res["text"] and yellow_ok and all(a in low for a, _ in sug)
    elif exp == "yellow":
        ok = not rep and new["text"] == res["text"] and (tok in low) and yellow_ok
    elif exp == "clean":  # FIXJ-S: KHONG thay va token KHONG vang (ky hieu hop le)
        ok = not rep and new["text"] == res["text"] and (tok not in low)
    else:
        ok = yellow_ok
    check(f"FIXI-S G3h [{grp}] KN-{rule} {name} lang={lang!r} (ky vong {exp})", ok and conf_ok,
          f"thay={rep} text={new['text']!r} vang={low}")


def g3h_std(grp, name, words, lang, tok, exp_yellow=True):
    blocks = [{"text": " ".join(w for w, _ in words), "words": [{"text": w, "conf": c} for w, c in words]}]
    out = V.flag_standard(blocks, lang)
    check(f"FIXI-S G3h [{grp}] CHUAN {name} lang={lang!r} vang={exp_yellow}", (tok in out) == exp_yellow, f"out={out}")


_G3H_G4 = [
    ("pt", "Comprimldos", "Comprimidos"), ("pt", "acao", "ação"), ("pt", "coraçao", "coração"),
    ("it", "perche", "perché"), ("it", "fegalo", "fegato"), ("it", "rene", "reni"),
    ("nl", "ziekenhuls", "ziekenhuis"), ("nl", "nler", "nier"), ("de", "Hirn", "Him"),
    ("de", "Lösung", "Losung"), ("de", "Herzinsufflzienz", "Herzinsuffizienz"), ("es", "rinón", "riñón"),
    ("es", "higado", "hígado"), ("es", "dosls", "dosis"), ("pl", "nerka", "nerki"), ("ro", "ficat", "flcat"),
    ("sv", "njure", "njurc"), ("tr", "böbrek", "bobrek"), ("cs", "játra", "jatra"),
    ("auto", "TabIets", "Tablets"), ("", "TabIets", "Tablets"), (None, "TabIets", "Tablets"),
    ("pt-BR", "Comprlmidos", "Comprimidos"), ("es-MX", "tabIetas", "tabletas"), ("de-AT", "TabIetten", "Tabletten"),
    ("en_US", "TabIets", "Tablets"), ("xx", "TabIets", "Tablets"), ("la", "renaIis", "renalis"),
]
for _lang, _ocr, _vlm in _G3H_G4:
    g3h_kn("G4-khong-tu-dien", f"{_ocr}->{_vlm}", [("Die", 96), (_ocr, 50), ("ok", 96)], f"Die {_vlm} ok", _lang, "no")
for _lang in ("en", "EN", "en-US", "en-gb", "En-Au"):
    # H-9: 'TabIets' VIET HOA GIUA CAU -> chi vang (truoc FIXI-S: thay)
    g3h_kn("G4-doi-chung/H-9", "TabIets->Tablets giua cau", [("Two", 96), ("TabIets", 50), ("daily", 96)],
           "Two Tablets daily", _lang, "no")
    # doi chung moi: cung loi OCR nhung viet thuong / o dau cau -> VAN thay
    g3h_kn("H-9-doi-chung", "tabIets->tablets giua cau (thuong)", [("Two", 96), ("tabIets", 50), ("daily", 96)],
           "Two tablets daily", _lang, "yes")
    g3h_kn("H-9-doi-chung", "TabIets->Tablets dau trang", [("TabIets", 50), ("are", 96), ("taken", 96)],
           "Tablets are taken", _lang, "yes")
    g3h_kn("H-9-doi-chung", "TabIets->Tablets sau dau cham", [("Rest.", 96), ("TabIets", 50), ("daily", 96)],
           "Rest. Tablets daily", _lang, "yes")
g3h_kn("G4-doi-chung", "fr medicarnent->medicament", [("Le", 96), ("medicarnent", 50), ("est", 96)],
       "Le medicament est", "fr", "yes")
g3h_kn("G4-doi-chung", "fr-CA medicarnent->medicament", [("Le", 96), ("medicarnent", 50), ("est", 96)],
       "Le medicament est", "fr-CA", "yes")
for _ocr, _vlm in (("Nlere", "Niere"), ("Hirn", "Him"), ("corazon", "corazón"), ("perche", "perché"),
                   ("Straße", "Strasse")):
    g3h_kn("G4-cap-tu-en", f"{_ocr}->{_vlm}", [("The", 96), (_ocr, 50), ("word", 96)], f"The {_vlm} word", "en", "no")

_CA, _CO, _CE, _CC, _CP, _CX = "\u0430", "\u043e", "\u0435", "\u0441", "\u0440", "\u0445"
_GO, _GA = "\u03bf", "\u03b1"
_G3H_HOMO = [
    ("en", f"{_CA}spirin", "aspirin"), ("en", f"bl{_CO}{_CO}d", "blood"), ("en", f"d{_GO}se", "dose"),
    ("en", f"{_CC}{_CO}{_CP}d", "copd"), ("en", f"e{_CX}am", "exam"), ("en", f"hepatic{_CE}", "hepatice"),
    ("fr", f"m{_CE}dicament", "medicament"), ("fr", f"d{_GO}se", "dose"), ("fr", f"c{_GO}eur", "coeur"),
    ("vi", f"b{_CE}nh", "benh"), ("vi", f"thu{_CO}c", "thuoc"), ("vi", f"g{_GA}n", "gan"),
    ("vi", f"ph{_GO}i", "phoi"), ("en", "\u0131nsulin", "insulin"), ("en", "\uff4dg", "mg"),
    ("en", "\u217fg", "mg"),  # H-8: so La Ma nho m (U+217F) truoc g
]
for _lang, _tok, _plain in _G3H_HOMO:
    for _conf in (50, 96):
        g3h_kn("G5-KN", f"{_tok!r} conf{_conf} vlm=giong", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_tok} end", _lang, "yellow", tok=_tok)
        g3h_kn("G5-KN", f"{_tok!r} conf{_conf} vlm=sach", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_plain} end", _lang, "yellow", tok=_tok)
    g3h_std("G5-CHUAN", f"{_tok!r} conf96", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, True)
for _rule in ("C", "standard"):
    for _lang, _tok, _plain in _G3H_HOMO[:4] + _G3H_HOMO[9:11]:
        g3h_kn("G5-KN-" + _rule, f"{_tok!r} conf96 vlm=giong", [("The", 96), (_tok, 96), ("end", 96)],
               f"The {_tok} end", _lang, "yellow", tok=_tok, rule=_rule)
_GR_UP = {"A": "\u0391", "B": "\u0392", "E": "\u0395", "H": "\u0397", "I": "\u0399", "K": "\u039a", "M": "\u039c",
          "N": "\u039d", "O": "\u039f", "P": "\u03a1", "T": "\u03a4", "X": "\u03a7", "Y": "\u03a5", "Z": "\u0396"}


def _greek(s):
    return "".join(_GR_UP.get(c, c) for c in s)


for _word in ("BMI", "HIV", "TB", "KO", "MI", "IBM", "NYHA"):
    _g = _greek(_word)
    g3h_std("G5-HyLap-toan-bo", f"{_word} viet bang chu Hy Lap {_g!r} conf96", [("The", 96), (_g, 96), ("x", 96)],
            "en", _g, True)
    g3h_kn("G5-HyLap-toan-bo", f"{_g!r} conf96 vlm=giong", [("The", 96), (_g, 96), ("end", 96)], f"The {_g} end",
           "en", "yellow", tok=_g)
g3h_std("G5-doi-chung", "alpha dung rieng", [("The", 96), ("\u03b1", 96), ("wave", 96)], "en", "\u03b1", False)
# FIXJ-S (I-4): 'β-blocker' conf 96 -> KHONG vang (truoc FIXJ: vang); conf 85 -> van vang.
g3h_std("G5-doi-chung", "beta-blocker conf96 (FIXJ I-4)", [("A", 96), ("\u03b2-blocker", 96), ("x", 96)], "en",
        "\u03b2-blocker", False)
g3h_std("G5-doi-chung", "beta-blocker conf85 (FIXJ I-4)", [("A", 96), ("\u03b2-blocker", 85), ("x", 96)], "en",
        "\u03b2-blocker", True)
g3h_std("G5-doi-chung", "duoc (vi) khong vang", [("Thuốc", 96), ("được", 96)], "vi", "được", False)
g3h_std("G5-doi-chung", "Lösung (de) khong vang", [("Die", 96), ("Lösung", 96)], "de", "Lösung", False)
_nfd = "b\u0065\u0323\u0302nh"
g3h_std("G5-NFD", "benh NFD tren trang vi", [("Có", 96), (_nfd, 96)], "vi", _nfd, False)
g3h_kn("G5-auto", "Cyrillic tren auto conf50", [("The", 96), (f"{_CA}spirin", 50), ("end", 96)], "The aspirin end",
       "auto", "no")

# ------------------------------------------------------------------ FIXI-S ca moi H-7 (Hy Lap)
for _word in ("BMI", "TB", "KO", "MI", "IBM", "NYHA", "HBV", "ECG", "COPD", "NYHA", "TNM", "AKI"):
    _g = _greek(_word)
    if _g == _word:
        continue
    for _lang in ("en", "fr", "vi", "de", "es"):
        g3h_std("H-7", f"{_word}->{_g!r} Chuan", [("A", 96), (_g, 96), ("b", 96)], _lang, _g, True)
    for _conf in (50, 96):
        for _rule in ("S", "C", "standard"):
            g3h_kn("H-7", f"{_g!r} conf{_conf} vlm=sach", [("The", 96), (_g, _conf), ("end", 96)],
                   f"The {_word} end", "en", "yellow", tok=_g, rule=_rule)
# chu Hy Lap giong het Latin dung rieng ('vitamin Β', omicron 'ο') -> vang
for _g in ("\u0392", "\u039f", "\u03bf", "\u0391", "\u039a", "\u03a7"):
    g3h_std("H-7", f"Hy Lap giong Latin dung rieng {_g!r}", [("vitamin", 96), (_g, 96)], "en", _g, True)
    check(f"FIXI-S H-7 replace_ok({_g!r}->Latin) False", V.replace_ok(_g, "B", "en") is False)
# doi chung: ky hieu Hy Lap 1 chu / so tren-duoi / ky hieu y khoa KHONG vang (trang Latin)
for _tok in ("\u03b1", "\u03b2", "\u03b32", "\u03b4", "\u03bc", "\u03ba", "\u03bb", "\u0394", "\u03a3", "\u03a9",
             "\u03c72", "\u03c7\u00b2", "\u03b21", "m\u00b2", "kg/m\u00b2", "CO\u2082", "H\u2082O", "\u00bd",
             "\u00bc", "mL\u00b7min\u207b\u00b9", "\u00b0C", "\u00b5g", "Lösung", "được", _nfd, "Straße", "naïve",
             "coeur", "œuf", "\ufb01le"):
    for _lang in ("en", "vi", "fr", "de"):
        check(f"FIXI-S H-7/H-8 doi chung script_flag({_tok!r}, {_lang}) False", V.script_flag(_tok, _lang) is False)
    _r = mk([("A", 96), (_tok, 96), ("B", 96)])
    V.flag_standard(_r["blocks"], "en")
    _n, _s = V.merge_into_result(_r, V.vlm_clean(f"A {_tok} B"), "en", 60, "S")
    check(f"FIXI-S H-7/H-8 doi chung Ky nhat {_tok!r} conf96 VLM giong -> KHONG vang", _tok not in _n["low_conf_words"],
          f"{_n['low_conf_words']}")
# trang Hy Lap / Cyrillic / CJK: chu Hy Lap HOA la binh thuong
for _tok, _lang in (("\u0392\u039c\u0399", "el"), ("\u0391\u0398\u0397\u039d\u0391", "el"),
                    ("\u0392\u039c\u0399", "zh-CN"), ("\u2163", "zh-CN"), ("\u7b2c\u2163\u671f", "zh-CN"),
                    ("\u2160", "ja"), ("\u2463", "ja")):
    check(f"FIXI-S H-7/H-8 script_flag({_tok!r}, {_lang}) False (binh thuong o trang nay)",
          V.script_flag(_tok, _lang) is False)

# ------------------------------------------------------------------ FIXI-S ca moi H-8 (Number Forms / Nl / No)
_NUMF = ["\u217fg", "\u217fL", "\u217fmol", "\u217fEq", "\u217fcg", "\u217fl", "\u2170V", "\u2174ial", "\u217civer",
         "\u217dap", "\u217eose", "\u2160V", "\u216dO", "m\u2170\u2170", "\u2179-ray", "\u217f", "\u2161", "\u2163",
         "\u216b", "\u2153", "\u215b", "\u2189", "\u2460", "\u3007"]
for _tok in _NUMF:
    for _lang in ("en", "fr", "vi", "de"):
        check(f"FIXI-S H-8 script_flag({_tok!r}, {_lang}) True", V.script_flag(_tok, _lang) is True)
    # FIXJ-S (I-4): phan so ⅓ ⅛ ↉ va so khoanh ① DUNG RIENG, conf >= 90 -> KHONG vang
    # (truoc FIXJ: vang); conf < 90 van vang (Q90). Cac token khac giu nguyen ky vong.
    _benign = _tok in ("\u2153", "\u215b", "\u2189", "\u2460")
    g3h_std("H-8", f"{_tok!r} conf96 Chuan", [("Give", 96), (_tok, 96), ("now", 96)], "en", _tok, not _benign)
    if _benign:
        g3h_std("H-8", f"{_tok!r} conf85 Chuan (FIXJ I-4)", [("Give", 96), (_tok, 85), ("now", 96)], "en", _tok, True)
    for _conf in (50, 96):
        g3h_kn("H-8", f"{_tok!r} conf{_conf} vlm=giong", [("Give", 96), (_tok, _conf), ("now", 96)],
               f"Give {_tok} now", "en", "clean" if (_benign and _conf == 96) else "yellow", tok=_tok)
        _plain = __import__("unicodedata").normalize("NFKC", _tok)
        if _plain != _tok and " " not in _plain:
            g3h_kn("H-8", f"{_tok!r} conf{_conf} vlm=sach {_plain!r}", [("Give", 96), (_tok, _conf), ("now", 96)],
                   f"Give {_plain} now", "en", "yellow", tok=_tok)
# pha chu Latin: vang o moi trang (ca CJK / Cyrillic / Hy Lap / auto)
for _tok in ("\u217fg", "\u217fL", "\u217fmol"):
    for _lang in ("zh-CN", "ja", "ko", "ru", "el", "auto", "", None, "it", "pt"):
        check(f"FIXI-S H-8 {_tok!r} pha Latin tren trang {_lang!r} -> vang", V.script_flag(_tok, _lang) is True)
# don vi viet bang ky tu tuong thich: _is_unit_tok True, KHONG BAO GIO thay (ca 2 chieu)
for _tok in ("\u217fg", "\u217fL", "\u217fmol", "\u217fEq", "\u217fcg", "\uff4d\uff47", "\uff4d\uff4c", "\u00b5\uff47",
             "\u217fg/kg", "\u217fL/h", "(\u217fg)"):
    check(f"FIXI-S H-8 _is_unit_tok({_tok!r}) True", V._is_unit_tok(_tok) is True)
    for _alt in ("mg", "mcg", "kg", "mL", "g"):
        check(f"FIXI-S H-8 replace_ok({_tok!r}->{_alt!r}) False", V.replace_ok(_tok, _alt, "en") is False)
        check(f"FIXI-S H-8 replace_ok({_alt!r}->{_tok!r}) False", V.replace_ok(_alt, _tok, "en") is False)
# lieu thuc te: '25 ⅿg' / '25ⅿg' VLM doc 'mg' hay 'mcg' -> khong thay, vang
for _vlm in ("Dose 25 mg daily", "Dose 25 mcg daily", "Dose 25 \u217fg daily"):
    for _conf in (50, 96):
        g3h_kn("H-8-lieu", f"25 \u217fg conf{_conf} vlm={_vlm!r}", [("Dose", 96), ("25", 96), ("\u217fg", _conf),
                                                                       ("daily", 96)], _vlm, "en", "yellow", tok="\u217fg")
for _conf in (50, 96):
    g3h_kn("H-8-lieu", f"25\u217fg dinh lien conf{_conf}", [("Dose", 96), ("25\u217fg", _conf), ("daily", 96)],
           "Dose 25mg daily", "en", "yellow", tok="25\u217fg")

# ------------------------------------------------------------------ FIXI-S ca moi H-9 (khong bien chu dung thanh sai)
# (a) tu tieng Duc hop le (app/de_lexicon, Tesseract deu) -> khong thay tren MOI trang, ca o dau cau
for _ocr, _vlm in (("Hirn", "Him"), ("Niere", "Nlere"), ("Leber", "Lebcr"), ("Lunge", "Lungc"), ("Herz", "Herr"),
                   ("Milz", "MiIz"), ("Galle", "GaIle"), ("Darm", "Dann"), ("Blut", "BIut"), ("hirn", "him")):
    for _lang in ("en", "fr", "vi", "en-US"):
        check(f"FIXI-S H-9 _de_word({_ocr!r}) -> replace_ok({_ocr!r}->{_vlm!r}, {_lang}) False (dau cau)",
              V.replace_ok(_ocr, _vlm, _lang, sent_start=True) is False)
    g3h_kn("H-9-de", f"{_ocr}->{_vlm} dau trang", [(_ocr, 50), ("ist", 96), ("ok", 96)], f"{_vlm} ist ok", "en", "no")
    g3h_kn("H-9-de", f"{_ocr}->{_vlm} giua cau", [("The", 96), (_ocr, 50), ("word", 96)], f"The {_vlm} word", "en", "no")
# (b) chu VIET HOA GIUA CAU (ten rieng) -> khong thay du khong co trong tu dien nao
for _ocr, _vlm in (("Nlere", "Niere"), ("Parls", "Paris"), ("Mlchigan", "Michigan"), ("Cushlng", "Cushing"),
                   ("Wilrns", "Wilms"), ("Hodgkln", "Hodgkin"), ("TabIets", "Tablets"), ("Rnedication", "Medication")):
    check(f"FIXI-S H-9 replace_ok({_ocr!r}->{_vlm!r}) giua cau False",
          V.replace_ok(_ocr, _vlm, "en", sent_start=False) is False)
    g3h_kn("H-9-hoa", f"{_ocr}->{_vlm} giua cau", [("the", 96), (_ocr, 50), ("disease", 96)],
           f"the {_vlm} disease", "en", "no")
    g3h_kn("H-9-hoa", f"{_ocr}->{_vlm} dau khoi nhung khoi truoc chua ket cau",
           [("of", 96), (_ocr, 50), ("disease", 96)], f"of {_vlm} disease", "en", "no")
# dau khoi OCR ma khoi truoc KHONG ket cau -> giua cau (2 khoi that)
_r = {"text": "seen in\nNlere cells", "blocks": [
    {"text": "seen in", "words": [{"text": "seen", "conf": 96}, {"text": "in", "conf": 96}]},
    {"text": "Nlere cells", "words": [{"text": "Nlere", "conf": 50}, {"text": "cells", "conf": 96}]}],
    "low_conf_words": ["Nlere"], "warnings": []}
_n, _s = V.merge_into_result(_r, "seen in\nNiere cells", "en", 60, "S")
check("FIXI-S H-9 dau khoi 2, khoi 1 'seen in' chua ket cau -> 'Nlere' KHONG thay, van vang",
      not _s["replaced"] and "Nlere" in _n["low_conf_words"], f"{_s['replaced']} {_n['low_conf_words']}")
_r["blocks"][0]["text"] = "it was seen."
_r["blocks"][0]["words"] = [{"text": "it", "conf": 96}, {"text": "was", "conf": 96}, {"text": "seen.", "conf": 96}]
_r["text"] = "it was seen.\nTabIets daily"
_r["blocks"][1] = {"text": "TabIets daily", "words": [{"text": "TabIets", "conf": 50}, {"text": "daily", "conf": 96}]}
_r["low_conf_words"] = ["TabIets"]
_n, _s = V.merge_into_result(_r, "it was seen.\nTablets daily", "en", 60, "S")
# (window_align ghep phan VLM con du cua khoi truoc vao token dau khoi sau -> chu VLM
# nhieu tu -> khong thay: an toan, co san tu truoc FIXI-S.) Chi kiem: khong thay sai, van vang.
check("FIXI-S H-9 dau khoi 2 sau 'seen.' -> khong thay sai, 'TabIets'/'Tablets' van vang",
      all(x["to"] == "Tablets" for x in _s["replaced"]) and ("TabIets" in _n["low_conf_words"]
                                                              or "Tablets" in _n["low_conf_words"]),
      f"{_s['replaced']} {_n['low_conf_words']}")
# Truyen sent_start qua ranh gioi khoi (decide_tokens): VLM 1 tu cho khoi 2 (khong co phan du)
_lines = [[("it", 96.0, (0, 0), False), ("was", 96.0, (0, 1), False), ("seen.", 96.0, (0, 2), False)],
          [("TabIets", 50.0, (1, 0), False)]]
_orig_wa = V.window_align
try:
    V.window_align = lambda toks, vu: ["Tablets"] if toks == ["TabIets"] else list(toks)
    _d1 = V.decide_tokens(_lines, "x", "en", 60, "S")
    _lines2 = [[("it", 96.0, (0, 0), False), ("was", 96.0, (0, 1), False), ("seen", 96.0, (0, 2), False)],
               [("TabIets", 50.0, (1, 0), False)]]
    _d2 = V.decide_tokens(_lines2, "x", "en", 60, "S")
finally:
    V.window_align = _orig_wa
check("FIXI-S H-9 decide_tokens: khoi truoc ket cau 'seen.' -> token dau khoi sau = dau cau -> thay",
      _d1[3][3] == "Tablets" and _d1[3][4] is True, f"{_d1[3]}")
check("FIXI-S H-9 decide_tokens: khoi truoc 'seen' chua ket cau -> giua cau -> KHONG thay, vang",
      _d2[3][3] == "TabIets" and _d2[3][4] is True, f"{_d2[3]}")
# ngoai le nham I/l dau tu: chu hoa CHINH LA loi OCR -> VAN thay giua cau
for _ocr, _vlm in (("Iiver", "liver"), ("Iesion", "lesion"), ("Iymph", "lymph")):
    g3h_kn("H-9-I/l", f"{_ocr}->{_vlm} giua cau", [("the", 96), (_ocr, 50), ("is", 96)], f"the {_vlm} is", "en", "yes")
# ...nhung VLM cung viet hoa ('Iiver'->'Liver' giua cau) -> chi vang
g3h_kn("H-9-I/l", "Iiver->Liver giua cau (VLM viet hoa)", [("the", 96), ("Iiver", 50), ("is", 96)], "the Liver is",
       "en", "no")
# IN HOA co 1 chu thuong do OCR ('ASPlRIN') khong phai dang ten rieng -> van theo luat cu
check("FIXI-S H-9 _mid_cap('ASPlRIN') False (IN HOA)", V._mid_cap("ASPlRIN", "ASPIRIN", False) is False)
check("FIXI-S H-9 _mid_cap('Hirn') True giua cau", V._mid_cap("Hirn", "Him", False) is True)
check("FIXI-S H-9 _mid_cap('Hirn') False dau cau", V._mid_cap("Hirn", "Him", True) is False)
check("FIXI-S H-9 _mid_cap('McDonald') True giua cau", V._mid_cap("McDonaId", "McDonald", False) is True)
check("FIXI-S H-9 _mid_cap('tabIets') False (viet thuong)", V._mid_cap("tabIets", "tablets", False) is False)
for _p, _exp in ((None, True), ("end.", True), ("end!", True), ("why?", True), ("Note:", True), ("x;", True),
                 ("\u2022", True), ("-", True), ("said.\u201d", True), ("(ok.)", True), ("the", False), ("of", False),
                 ("cells,", False), ("in", False), ("e.g", False), ("Fig", False)):
    check(f"FIXI-S H-9 is_sent_start({_p!r}) = {_exp}", V.is_sent_start(_p) is _exp)
# tu dien Duc: khong lam mat tu tieng Anh vo nghia (loi OCR) -> van thay duoc
for _t in ("tabIets", "rnedication", "dlsease", "Iiver", "medicarnent", "bệnli", "infec-tion"):
    check(f"FIXI-S H-9 _de_word({_t!r}) False (loi OCR khong phai tu Duc)", V._de_word(_t) is False)
for _t in ("Hirn", "Niere", "Lösung", "Lunge", "Straße", "Leber-Niere"):
    check(f"FIXI-S H-9 _de_word({_t!r}) True", V._de_word(_t) is True)

# ================================================================== FIXJ-S (G3i H-7: I-3 bo sot vang, I-4 vang thua)
# Quyet dinh coordinator 2026-11-27:
#  I-3: chu khoanh/ngoac (Enclosed Alphanumerics U+2460-24FF, U+1F100-1F1FF: ⓜg ⒨g), chu
#       Latin mo rong/IPA giong l/I/i/o (Ɩ ƚ Ɨ ȴ ŀ ĳ ǉ ... bang tu lap _LOOKALIKE_LATIN), ky tu
#       vo hinh/dinh dang Cf (ZWSP ZWNJ ZWJ soft hyphen U+2060 BOM ...) -> LUON vang (Chuan +
#       Ky nhat), KHONG BAO GIO thay; don vi chua ky tu vo hinh (m<ZWSP>g) = don vi cam thay.
#  I-4: conf >= 90 KHONG vang: μ (U+03BC) tien to don vi, 1 chu Hy Lap thuong noi gach/cuoi
#       thuat ngu y sinh (IL-1β TNF-α γ-GT β-blocker α-amylase), ⅓ ⅔ ⅛ ... va ①-⑳ DUNG RIENG.
#       conf < 90 van vang; ΒΜΙ ΤΒ va moi pha tron trong tu Latin van vang; van KHONG thay.

# ---- (A) 361 ca G3i (attack_rule_s_g3i.py) - nguyen logic kn/std, ky vong da cap nhat theo
#      quyet dinh I-4 (⅓ ⅔ ⅛ ① dung rieng conf 96 -> khong vang) va ca 'Fin. Lc' -> 'no'
#      (Lc la tu hop le / so La Ma LC -> app chi vang, khong thay: an toan, G3i da xac nhan).
def g3i_kn(grp, name, words, vlm, lang, exp, tok=None):
    g3h_kn("G3i-" + grp, name, words, vlm, lang, exp, tok=tok)


def g3i_std(grp, name, words, lang, tok, exp_yellow=True):
    g3h_std("G3i-" + grp, name, words, lang, tok, exp_yellow)


_ARM_O, _ARM_U, _ARM_H, _ARM_N = "\u0585", "\u057d", "\u0570", "\u0578"
_CHE_A, _CHE_M, _CHE_T, _CHE_C = "\u13aa", "\u13b7", "\u13a2", "\u13df"
_G3I_HOMO = [
    ("arm-o", f"bl{_ARM_O}{_ARM_O}d", "blood"), ("arm-u", f"{_ARM_U}rine", "urine"), ("arm-h", f"t{_ARM_H}e", "the"),
    ("arm-n", f"{_ARM_N}erve", "nerve"),
    ("cher-COPD", f"{_CHE_C}OPD", "COPD"), ("cher-MRI", f"{_CHE_M}RI", "MRI"), ("cher-TB", f"{_CHE_T}B", "TB"),
    ("cher-A", f"{_CHE_A}spirin", "Aspirin"),
    ("fw-BMI", "\uff22\uff2d\uff29", "BMI"), ("fw-mg", "\uff4d\uff47", "mg"), ("fw-Aspirin", "\uff21spirin", "Aspirin"),
    ("math-bold-m", "\U0001d426g", "mg"), ("math-sans", "\U0001d5c6g", "mg"), ("script-g", "m\u0261", "mg"),
    ("lat-alpha", "\u0251spirin", "aspirin"), ("smallcap-m", "\u1d0dg", "mg"), ("lisu-I", "\ua4f2V", "IV"),
    ("circled-m", "\u24dcg", "mg"), ("paren-m", "\u24a8g", "mg"), ("script-g2", "m\u210a", "mg"),
    ("cyr-dze", "\u0455odium", "sodium"), ("cyr-i", "\u0456nsulin", "insulin"), ("cyr-je", "\u0458oint", "joint"),
    ("gr-iota", "\u03b9nsulin", "insulin"), ("gr-nu", "\u03bdein", "vein"), ("coptic-o", "d\u2c9fse", "dose"),
    ("latin-iota", "\u0196iver", "liver"), ("l-stroke-bar", "\u019aiver", "liver"),
    ("zwsp", "m\u200bg", "mg"), ("soft-hyphen", "m\u00adg", "mg"), ("zwj", "m\u200dg", "mg"),
]
for _name, _tok, _plain in _G3I_HOMO:
    for _lang in ("en", "fr", "vi"):
        g3i_std("H7-CHUAN", f"{_name} {_tok!r}", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, True)
    for _conf in (96, 50):
        g3i_kn("H7-KN", f"{_name} {_tok!r} conf{_conf} vlm=giong", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_tok} end", "en", "yellow", tok=_tok)
        g3i_kn("H7-KN", f"{_name} {_tok!r} conf{_conf} vlm=sach", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_plain} end", "en", "yellow", tok=_tok)

_MM = "\u217f"
_G3I_DOSE = [
    ("5 ⅿg/kg", [("Give", 96), ("5", 96), (f"{_MM}g/kg", 96), ("IV", 96)], f"{_MM}g/kg"),
    ("5ⅿg/kg", [("Give", 96), (f"5{_MM}g/kg", 96), ("IV", 96)], f"5{_MM}g/kg"),
    ("(5 ⅿg)", [("dose", 96), ("(5", 96), (f"{_MM}g)", 96), ("daily", 96)], f"{_MM}g)"),
    ("ⅿg conf50", [("Give", 96), ("5", 96), (f"{_MM}g", 50), ("daily", 96)], f"{_MM}g"),
    ("0.5 ⅿcg", [("Give", 96), ("0.5", 96), (f"{_MM}cg", 96), ("daily", 96)], f"{_MM}cg"),
    ("10 ⅿL/h", [("at", 96), ("10", 96), (f"{_MM}L/h", 96)], f"{_MM}L/h"),
    ("2 ⅿEq/L", [("K", 96), ("2", 96), (f"{_MM}Eq/L", 96)], f"{_MM}Eq/L"),
]
for _name, _words, _tok in _G3I_DOSE:
    for _lang in ("en", "fr", "vi"):
        g3i_std("H8-CHUAN", _name, _words, _lang, _tok, True)
        for _vu in ("mg", "mcg", "µg", _tok):
            if _vu != _tok:
                _vl = " ".join((w.replace(f"{_MM}g", _vu).replace(f"{_MM}cg", _vu).replace(f"{_MM}L", "mL")
                                .replace(f"{_MM}Eq", "mEq")) for w, _ in _words)
            else:
                _vl = " ".join(w for w, _ in _words)
            g3i_kn("H8-KN", f"{_name} vlm={_vl!r}", _words, _vl, _lang, "yellow", tok=_tok)

# Number Forms dung rieng: so La Ma (Ⅱ Ⅰ Ⅷ ⅻ) VAN vang; ⅓ ⅔ ⅛ ① conf 96 KHONG vang (I-4)
for _tok in ("\u2161", "\u2160", "\u2153", "\u2154", "\u215b", "\u2460", "\u2167", "\u217b"):
    _exp = _tok not in ("\u2153", "\u2154", "\u215b", "\u2460")
    for _lang in ("en", "fr", "vi"):
        g3i_std("H8-NF-rieng", f"{_tok!r} conf96", [("type", 96), (_tok, 96), ("disease", 96)], _lang, _tok, _exp)
        g3i_std("H8-NF-rieng", f"{_tok!r} conf85", [("type", 96), (_tok, 85), ("disease", 96)], _lang, _tok, True)

# doi chung KHONG vang (G3i: thong tin -> nay la ca bat buoc, en/fr/vi, conf 96)
_G3I_CLEAN = ["m\u00b2", "kg/m\u00b2", "CO\u2082", "\u03b22", "SpO\u2082", "HbA1c", "Na\u207a", "Ca\u00b2\u207a",
              "10\u2079/L", "T\u00bd", "\u00b5g", "\u00b5mol", "\u00b0C", "cm\u00b3", "mmHg", "\u03b1", "\u0394",
              "\u03bcg", "\u03bcmol", "\u03bcL", "\u03b2-blocker", "\u03b11", "pCO\u2082", "H\u2082O", "Fe\u00b3\u207a",
              "\u2153", "\u2460", "IL-1\u03b2", "TNF-\u03b1", "\u03b3-GT", "\u03ba", "\u03c7\u00b2"]
for _tok in _G3I_CLEAN:
    for _lang in ("en", "fr", "vi"):
        g3i_std("CLEAN", f"{_tok!r} conf96", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, False)
for _tok in ("m\u00b2", "kg/m\u00b2", "CO\u2082", "\u03b22", "\u00b5g", "\u03b1"):
    g3i_std("CLEAN-bat-buoc", f"{_tok!r}", [("The", 96), (_tok, 96), ("end", 96)], "en", _tok, False)

_G3I_MID = [
    ("vi", [("Bệnh", 96), ("viện", 96), ("Bạch", 96), ("MaI", 50), ("lớn", 96)], "Bệnh viện Bạch Mai lớn", "no"),
    ("vi", [("Thuốc", 96), ("Paracetarnol", 50), ("uống", 96)], "Thuốc Paracetamol uống", "no"),
    ("fr", [("Le", 96), ("patient", 96), ("de", 96), ("Parls", 50), ("est", 96)], "Le patient de Paris est", "no"),
    ("fr", [("Le", 96), ("rnédicament", 50), ("est", 96)], "Le médicament est", "yes"),
    ("fr", [("Fin.", 96), ("Lc", 50), ("médicament", 96)], "Fin. Le médicament", "no"),
    ("en", [("The", 96), ("Hirn", 50), ("region", 96)], "The Him region", "no"),
    ("en", [("End.", 96), ("Hirn", 50), ("region", 96)], "End. Him region", "no"),
    ("en", [("the", 96), ("Iiver", 50), ("is", 96)], "the liver is", "yes"),
    ("en", [("the", 96), ("Iiver", 50), ("is", 96)], "the Liver is", "no"),
]
for _lang, _words, _vlm, _exp in _G3I_MID:
    g3i_kn("H9-mid", f"{' '.join(w for w, _ in _words)} -> {_vlm}", _words, _vlm, _lang, _exp)
check("FIXJ-S G3i 'Lc' la tu hop le / so La Ma -> replace_ok('Lc','Le') False (chi vang)",
      V.replace_ok("Lc", "Le", "fr", sent_start=True) is False)

# ---- (B) I-3 ca MOI: moi ky tu vo hinh Cf, moi vi tri, moi loai trang
_CF = ["\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u00ad", "\u2060", "\u2061", "\u2063", "\ufeff",
       "\u202a", "\u202e", "\u2066", "\u2069", "\u180e", "\u061c", "\ufff9"]
_PAGES = ("en", "fr", "vi", "de", "es", "zh-CN", "ja", "ru", "el", "auto", "", None)
for _cf in _CF:
    for _form in (f"m{_cf}g", f"{_cf}liver", f"dose{_cf}", f"as{_cf}pirin"):
        for _lang in _PAGES:
            check(f"FIXJ-S I-3 script_flag({_form!r}, {_lang!r}) True (ky tu vo hinh)",
                  V.script_flag(_form, _lang) is True)
        g3h_std("I3-Cf", f"{_form!r} conf96", [("The", 96), (_form, 96), ("end", 96)], "en", _form, True)
        for _conf in (96, 50):
            _clean = _form.replace(_cf, "")
            g3h_kn("I3-Cf", f"{_form!r} conf{_conf} vlm=sach", [("The", 96), (_form, _conf), ("end", 96)],
                   f"The {_clean} end", "en", "yellow", tok=_form)
            g3h_kn("I3-Cf", f"{_form!r} conf{_conf} vlm=giong", [("The", 96), (_form, _conf), ("end", 96)],
                   f"The {_form} end", "vi", "yellow", tok=_form)
        check(f"FIXJ-S I-3 replace_ok({_form!r} -> sach) False", V.replace_ok(_form, _form.replace(_cf, ""), "en")
              is False)
# don vi chua ky tu vo hinh = don vi, cam thay ca hai chieu
for _u in ("m\u200bg", "m\u00adg", "m\u200dg", "mc\u200bg", "m\u2060L", "\ufeffmg", "m\u200bg/kg", "\u00b5\u200bg",
           "mmo\u00adl", "(m\u200bg)", "\u24dcg", "\u24a8g", "\u24dcL", "\U0001f11cg", "m\u019a", "\u24dcEq/L"):
    check(f"FIXJ-S I-3 _is_unit_tok({_u!r}) True", V._is_unit_tok(_u) is True)
    for _alt in ("mg", "mcg", "kg", "mL", "g", "µg"):
        check(f"FIXJ-S I-3 replace_ok({_u!r}->{_alt!r}) False", V.replace_ok(_u, _alt, "en") is False)
        check(f"FIXJ-S I-3 replace_ok({_alt!r}->{_u!r}) False", V.replace_ok(_alt, _u, "en") is False)
for _conf in (96, 50):
    for _vlm in ("Dose 25 mg daily", "Dose 25 mcg daily", "Dose 25 m\u200bg daily"):
        g3h_kn("I3-lieu", f"25 m<ZWSP>g conf{_conf} vlm={_vlm!r}",
               [("Dose", 96), ("25", 96), ("m\u200bg", _conf), ("daily", 96)], _vlm, "en", "yellow", tok="m\u200bg")
# ngoai le chinh ta that: ZWNJ/ZWJ o trang Ba Tu/A Rap/An Do, ZWSP o trang Thai/Khmer
for _tok, _lang in (("\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645", "fa"), ("\u0915\u094d\u200d\u0937", "hi"),
                    ("\u0e04\u0e19\u200b\u0e44\u0e17\u0e22", "th"), ("\u1780\u200b\u1781", "km")):
    check(f"FIXJ-S I-3 {_tok!r} tren trang {_lang!r}: chinh ta that -> KHONG vang", V.script_flag(_tok, _lang) is False)
    check(f"FIXJ-S I-3 {_tok!r} tren trang 'en' -> vang", V.script_flag(_tok, "en") is True)
check("FIXJ-S I-3 'm<ZWNJ>g' tren trang 'fa' van pha Latin? (khong vang - ngoai le ZWNJ fa)",
      V.script_flag("m\u200cg", "fa") is False)
check("FIXJ-S I-3 'm<ZWSP>g' tren trang 'fa' -> vang (ZWSP khong phai chinh ta fa)",
      V.script_flag("m\u200bg", "fa") is True)

# chu khoanh / ngoac / vuong / chi bao vung -> lop 'O' LUON vang, moi trang
_ENC = ["\u24dcg", "\u24a8g", "\u24c2RI", "\u24d0spirin", "\u249c", "\u24b6", "\U0001f11cg", "\U0001f13cg",
        "\U0001f15cg", "\U0001f1f2g", "\u24e7", "\u24dc", "liv\u24d4r"]
for _tok in _ENC:
    for _lang in _PAGES + ("ko", "pl", "tr", "ca", "nl"):
        check(f"FIXJ-S I-3 script_flag({_tok!r}, {_lang!r}) True (chu khoanh)", V.script_flag(_tok, _lang) is True)
    for _conf in (96, 50):
        g3h_kn("I3-enc", f"{_tok!r} conf{_conf} vlm=sach", [("The", 96), (_tok, _conf), ("end", 96)],
               "The " + __import__("unicodedata").normalize("NFKC", _tok).strip("()") + " end", "en", "yellow", tok=_tok)
    g3h_std("I3-enc", f"{_tok!r} conf96 trang ja", [("The", 96), (_tok, 96), ("end", 96)], "ja", _tok, True)

# chu Latin mo rong giong l/I/i/o (bang tu lap) -> 'O'
_LOOK = ["\u0196iver", "\u019aiver", "\u0197nsulin", "\u0234ung", "a\u0140ergy", "\u0133s", "\u01c9ung", "\u01f3ose",
         "\u0149ose", "b\u019aood", "Ɩ", "ƚ", "\u0196V", "PR\u0196N"]
for _tok in _LOOK:
    for _lang in ("en", "fr", "vi", "de", "es", "it", "pl", "zh-CN", "ru", "auto", ""):
        check(f"FIXJ-S I-3 script_flag({_tok!r}, {_lang!r}) True (Latin la)", V.script_flag(_tok, _lang) is True)
    for _lang in ("en", "fr", "vi"):
        g3h_std("I3-look", f"{_tok!r} conf96", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, True)
    for _conf in (96, 50):
        g3h_kn("I3-look", f"{_tok!r} conf{_conf} vlm=giong", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_tok} end", "en", "yellow", tok=_tok)
for _ocr, _vlm in (("\u0196iver", "liver"), ("\u019aiver", "liver"), ("\u0197nsulin", "Insulin"), ("b\u019aood", "blood")):
    for _lang in ("en", "fr", "vi"):
        check(f"FIXJ-S I-3 replace_ok({_ocr!r}->{_vlm!r}, {_lang}) False", V.replace_ok(_ocr, _vlm, _lang) is False)
# chinh ta that: ŀ (Catalan l·l), ĳ (Ha Lan) tren trang cua chinh no -> khong vang; Ș ł ő ơ ư khong doi
for _tok, _lang in (("col\u00b7lega", "ca"), ("co\u0140lega", "ca"), ("\u0133s", "nl"), ("\u0132sselmeer", "nl"),
                    ("\u0219coal\u0103", "ro"), ("\u0142\u00f3d\u017a", "pl"), ("\u0151r", "hu"), ("\u01a1n", "vi"),
                    ("th\u01b0\u01a1ng", "vi"), ("\u01afu", "vi"), ("\u01a0n", "vi")):
    check(f"FIXJ-S I-3 script_flag({_tok!r}, {_lang!r}) False (chinh ta that)", V.script_flag(_tok, _lang) is False)

# ---- (C) I-4 ca MOI: conf >= 90 khong vang, conf < 90 vang, KHONG BAO GIO thay
_BEN = ["\u03bcg", "\u03bcmol", "\u03bcL", "\u03bcm", "\u03bcU", "\u03bcIU", "\u03bcEq", "5\u03bcg", "0.5\u03bcg",
        "\u03bcg/kg", "\u03bcg/kg/min", "\u03bcmol/L", "(\u03bcg)", "\u03bcg,", "\u03bcSv",
        "IL-1\u03b2", "IL-1\u03b1", "TNF-\u03b1", "\u03b3-GT", "\u03b2-blocker", "\u03b1-amylase", "\u03b2-lactam",
        "\u03b1-fetoprotein", "PGF2-\u03b1", "\u03b2-hCG", "IFN-\u03b3", "PPAR-\u03b3", "TGF-\u03b21", "(TNF-\u03b1)",
        "\u03b2\u2010blocker", "\u2153", "\u2154", "\u215b", "\u215e", "\u2155", "\u2189", "\u2460", "\u2469", "\u2473",
        "(\u2460)", "\u2462."]
for _tok in _BEN:
    for _lang in ("en", "fr", "vi", "de", "auto"):
        g3h_std("I4-ben", f"{_tok!r} conf96", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, False)
        g3h_std("I4-ben", f"{_tok!r} conf90", [("The", 96), (_tok, 90), ("end", 96)], _lang, _tok, False)
        g3h_std("I4-ben", f"{_tok!r} conf89", [("The", 96), (_tok, 89), ("end", 96)], _lang, _tok, True)
    g3h_kn("I4-ben", f"{_tok!r} conf96 vlm=giong", [("The", 96), (_tok, 96), ("end", 96)], f"The {_tok} end", "en",
           "clean", tok=_tok)
    g3h_kn("I4-ben", f"{_tok!r} conf80 vlm=giong", [("The", 96), (_tok, 80), ("end", 96)], f"The {_tok} end", "en",
           "yellow", tok=_tok)
    g3h_kn("I4-ben", f"{_tok!r} conf50 vlm=giong", [("The", 96), (_tok, 50), ("end", 96)], f"The {_tok} end", "fr",
           "yellow", tok=_tok)
    check(f"FIXJ-S I-4 script_flag({_tok!r}) van True (lop thay van nghiem)", V.script_flag(_tok, "en") is True)
# mu don vi: VLM doc khac (mg / µg / mcg) -> KHONG thay, VAN vang (VLM khac = dis1)
for _tok in ("\u03bcg", "5\u03bcg", "\u03bcg/kg", "\u03bcL", "\u03bcmol"):
    check(f"FIXJ-S I-4 _is_unit_tok({_tok!r}) True (mu van la don vi)", V._is_unit_tok(_tok) is True)
    for _alt in ("mg", "\u00b5g", "mcg", "ug", "ng", "mL"):
        for _conf in (96, 50):
            g3h_kn("I4-mu", f"{_tok!r} conf{_conf} vlm={_alt!r}", [("Give", 96), (_tok, _conf), ("now", 96)],
                   f"Give {_alt} now", "en", "yellow", tok=_tok)
        check(f"FIXJ-S I-4 replace_ok({_tok!r}->{_alt!r}) False", V.replace_ok(_tok, _alt, "en") is False)
        check(f"FIXJ-S I-4 replace_ok({_alt!r}->{_tok!r}) False", V.replace_ok(_alt, _tok, "en") is False)
for _tok, _alt in (("TNF-\u03b1", "TNF-a"), ("IL-1\u03b2", "IL-1B"), ("\u03b2-blocker", "B-blocker"),
                   ("\u03b3-GT", "y-GT"), ("\u03b1-amylase", "a-amylase"), ("\u2153", "1/3"), ("\u2460", "1")):
    for _conf in (96, 50):
        g3h_kn("I4-khong-thay", f"{_tok!r} conf{_conf} vlm={_alt!r}", [("The", 96), (_tok, _conf), ("end", 96)],
               f"The {_alt} end", "en", "yellow", tok=_tok)
    check(f"FIXJ-S I-4 replace_ok({_tok!r}->{_alt!r}) False", V.replace_ok(_tok, _alt, "en") is False)
# VAN VANG o conf 96: Hy Lap HOA gia Latin, pha tron trong tu Latin, nhieu chu Hy Lap, chu Hy Lap giong
# Latin, mu khong phai don vi, Number Forms khong dung rieng / so La Ma
_STILL = ["\u0392\u039c\u0399", "\u03a4\u0392", "\u03b1spirin", "NF-\u03bab", "\u03b1-\u03b2", "TNF-\u03bf",
          "IL-1\u03b9", "\u03b2-bl\u03bfcker", "\u03b2-bl\u043ecker", "\u03bcspirin", "\u03bc\u03bcg", "\u03bcgx\u03bb",
          "\u03bcg/k\u0261", "\u0392-blocker", "\u03b2\u03b2-blocker", "\u03b2blocker", "TNF\u03b1",
          "1\u2153", "\u2460\u2461", "\u2474", "\u2488", "\u246b\u246b", "\u3251", "\u2161", "\u217f",
          "\u2153g", "\u2460mg", "\u215f", "\u03b2-bl\u200bocker", "\u03bc\u200bg", "TNF-\u24d0", "\u03b3-G\u0196"]
for _tok in _STILL:
    for _lang in ("en", "fr", "vi"):
        g3h_std("I4-van-vang", f"{_tok!r} conf96", [("The", 96), (_tok, 96), ("end", 96)], _lang, _tok, True)
    g3h_kn("I4-van-vang", f"{_tok!r} conf96 vlm=giong", [("The", 96), (_tok, 96), ("end", 96)], f"The {_tok} end",
           "en", "yellow", tok=_tok)
# script_benign / script_yellow (ham moi) - kiem truc tiep
for _tok in ("\u03bcg", "TNF-\u03b1", "\u2153", "\u2460"):
    check(f"FIXJ-S script_benign({_tok!r}) True", V.script_benign(_tok, "en") is True)
    check(f"FIXJ-S script_yellow({_tok!r}, conf 96) False", V.script_yellow(_tok, "en", 96) is False)
    check(f"FIXJ-S script_yellow({_tok!r}, conf 89.9) True", V.script_yellow(_tok, "en", 89.9) is True)
    check(f"FIXJ-S script_yellow({_tok!r}, conf None) True (nghiem)", V.script_yellow(_tok, "en", None) is True)
    check(f"FIXJ-S script_yellow({_tok!r}, conf 'x') True (conf hong -> nghiem)", V.script_yellow(_tok, "en", "x")
          is True)
for _tok in _STILL:
    check(f"FIXJ-S script_benign({_tok!r}) False", V.script_benign(_tok, "en") is False)
# lop moi KHONG lam vang tu thuong / ky hieu sach (tu dien + doi chung FIXI)
for _tok in ("liver", "Liver", "LIVER", "được", "Đường", "œdème", "naïve", "Straße", "ﬁle", "µg", "α", "β2", "χ²",
             "m²", "CO₂", "½", "mg/kg", "25mg", "x-ray", "anti-TNF", "IL-6", "HbA1c", "T½"):
    for _lang in ("en", "fr", "vi", "de"):
        check(f"FIXJ-S script_flag({_tok!r}, {_lang}) False (sach)", V.script_flag(_tok, _lang) is False)

# ---- (D) AUDIT FIXJ-S (do that probe_real_ocr.log): tu conf 0 / khong co conf -> LUON vang, khong thay
# (Tesseract that doc 'μg/kg' thanh 'pg/kg' conf 0.0 - truoc FIXJ khong vang o ca hai muc).
for _tok in ("pg/kg", "jg", "jpg", "mg/kg/ngày", "mmol/L,", "L'adulte", "liver", "\u03bcg"):
    for _c in (0, 0.0, -1, None, "", "x"):
        _bl = [{"text": f"Give {_tok} now", "words": [{"text": "Give", "conf": 96}, {"text": _tok, "conf": _c},
                                                       {"text": "now", "conf": 96}]}]
        _out = V.flag_standard(_bl, "en")
        check(f"FIXJ-S conf0 Chuan {_tok!r} conf={_c!r} -> vang", _tok in _out, f"out={_out}")
    for _vlm in (f"Give {_tok} now", "Give \u00b5g/kg now", "Give mg/kg now"):
        for _lang in ("en", "fr", "vi"):
            # Ky nhat dung nhu app: ocr_engine.ocr_page them ket qua flag_standard vao
            # low_conf_words TRUOC second_read -> merge_into_result giu vang, khong thay.
            _res = mk([("Give", 96), (_tok, 0), ("now", 96)])
            _res["low_conf_words"] += [x for x in V.flag_standard(_res["blocks"], _lang)
                                       if x not in _res["low_conf_words"]]
            _new, _st = V.merge_into_result(_res, V.vlm_clean(_vlm), _lang, 60, "S")
            check(f"FIXJ-S conf0 Ky nhat {_tok!r} vlm={_vlm!r} {_lang}: khong thay, VAN vang",
                  not _st["replaced"] and _new["text"] == _res["text"] and _tok in _new["low_conf_words"],
                  f"thay={_st['replaced']} vang={_new['low_conf_words']}")
# doi chung: conf 0.5 / 59 van theo luat cu (own), conf 96 khong vang
_bl = [{"text": "Give liver now", "words": [{"text": "Give", "conf": 96}, {"text": "liver", "conf": 96},
                                             {"text": "now", "conf": 96}]}]
check("FIXJ-S conf0 doi chung: conf 96 'liver' khong vang", V.flag_standard(_bl, "en") == [])

# ---- (E) FIXJ-S2 (coordinator quyet dinh 2): Tesseract THAT ASCII hoa chu Hy Lap trong thuat ngu
# y sinh voi conf cao (probe_real_ocr FIXJ-S: 'TNF-α'->'TNF-a' 95.6, 'γ-GT'->'y-GT' 92.6,
# 'β-blocker'->'B-blocker' 89.1). -> LUON vang o Chuan + Ky nhat (S/C/standard), moi conf, moi ngon
# ngu trang Latin; KHONG BAO GIO thay (ke ca VLM doc dung chu Hy Lap). (chu OCR, chu dung)
_A, _B, _G, _D, _K, _M = "\u03b1", "\u03b2", "\u03b3", "\u03b4", "\u03ba", "\u03bc"
_GA_POS = [
    ("TNF-a", f"TNF-{_A}"), ("TNF-B", f"TNF-{_B}"), ("TNF-b", f"TNF-{_B}"), ("TNF\u2010a", f"TNF\u2010{_A}"),
    ("LT-a", f"LT-{_A}"), ("IL-1B", f"IL-1{_B}"), ("IL-1b", f"IL-1{_B}"), ("IL-1a", f"IL-1{_A}"),
    ("IFN-y", f"IFN-{_G}"), ("IFN-Y", f"IFN-{_G}"), ("IFN-g", f"IFN-{_G}"), ("IFN-a", f"IFN-{_A}"),
    ("IFN-B", f"IFN-{_B}"), ("TGF-B", f"TGF-{_B}"), ("TGF-B1", f"TGF-{_B}1"), ("TGF-b1", f"TGF-{_B}1"),
    ("TGF-a", f"TGF-{_A}"), ("NF-kB", f"NF-{_K}B"), ("NF-KB", f"NF-{_K}B"), ("NFkB", f"NF{_K}B"),
    ("HIF-1a", f"HIF-1{_A}"), ("HIF-2a", f"HIF-2{_A}"), ("HIF-1B", f"HIF-1{_B}"), ("PPAR-y", f"PPAR-{_G}"),
    ("PPAR-g", f"PPAR-{_G}"), ("PPAR-a", f"PPAR-{_A}"), ("PPAR-d", f"PPAR-{_D}"), ("PPARy", f"PPAR{_G}"),
    ("ER-a", f"ER-{_A}"), ("ER-B", f"ER-{_B}"), ("RAR-a", f"RAR-{_A}"), ("ROR-y", f"ROR-{_G}"),
    ("LXR-a", f"LXR-{_A}"), ("PKC-d", f"PKC-{_D}"), ("PKC-B", f"PKC-{_B}"), ("GSK-3B", f"GSK-3{_B}"),
    ("PGC-1a", f"PGC-1{_A}"), ("PDGFR-B", f"PDGFR-{_B}"), ("PDGF-a", f"PDGF-{_A}"), ("IKK-B", f"IKK-{_B}"),
    ("PLC-y", f"PLC-{_G}"), ("MIP-1a", f"MIP-1{_A}"), ("HNF-4a", f"HNF-4{_A}"), ("C/EBP-a", f"C/EBP-{_A}"),
    ("AMPK-a", f"AMPK-{_A}"), ("PGF2-a", f"PGF2-{_A}"), ("hCG-B", f"hCG-{_B}"), ("TCR-ab", f"TCR-{_A}{_B}"),
    ("TNFa", f"TNF{_A}"), ("y-GT", f"{_G}-GT"), ("Y-GT", f"{_G}-GT"), ("g-GT", f"{_G}-GT"),
    ("y-GGT", f"{_G}-GGT"), ("B-blocker", f"{_B}-blocker"), ("b-blocker", f"{_B}-blocker"),
    ("\u00df-blocker", f"{_B}-blocker"), ("B-blockers", f"{_B}-blockers"), ("B-blockade", f"{_B}-blockade"),
    ("a-blocker", f"{_A}-blocker"), ("B-lactam", f"{_B}-lactam"), ("B-lactamase", f"{_B}-lactamase"),
    ("B-agonist", f"{_B}-agonist"), ("B2-agonists", f"{_B}2-agonists"), ("B-adrenergic", f"{_B}-adrenergic"),
    ("a1-antitrypsin", f"{_A}1-antitrypsin"), ("a-amylase", f"{_A}-amylase"),
    ("a-fetoprotein", f"{_A}-fetoprotein"), ("b-HCG", f"{_B}-HCG"), ("B-hCG", f"{_B}-hCG"),
    ("B2-microglobulin", f"{_B}2-microglobulin"), ("y-globulin", f"{_G}-globulin"),
    ("a-tocopherol", f"{_A}-tocopherol"), ("B-carotene", f"{_B}-carotene"), ("B-thalassemia", f"{_B}-thalassemia"),
    ("a-thalassaemia", f"{_A}-thalassaemia"), ("B-oxidation", f"{_B}-oxidation"), ("B-amyloid", f"{_B}-amyloid"),
    ("B-catenin", f"{_B}-catenin"), ("a-synuclein", f"{_A}-synuclein"), ("a-glucosidase", f"{_A}-glucosidase"),
    ("a-helix", f"{_A}-helix"), ("a-ketoglutarate", f"{_A}-ketoglutarate"), ("y-aminobutyric", f"{_G}-aminobutyric"),
    ("d-aminolevulinic", f"{_D}-aminolevulinic"), ("y-glutamyl", f"{_G}-glutamyl"), ("u-opioid", f"{_M}-opioid"),
    ("k-opioid", f"{_K}-opioid"), ("B-hemolytic", f"{_B}-hemolytic"), ("a2-macroglobulin", f"{_A}2-macroglobulin"),
    ("B-bloquant", f"{_B}-bloquant"), ("B-bloquants", f"{_B}-bloquants"), ("B2-mimétiques", f"{_B}2-mimétiques"),
    ("B-lactamines", f"{_B}-lactamines"), ("a-foetoprotéine", f"{_A}-foetoprotéine"),
    ("B-Blocker", f"{_B}-Blocker"), ("(TNF-a)", f"(TNF-{_A})"), ("B-blocker,", f"{_B}-blocker,"),
    ("y-GT.", f"{_G}-GT."),
    # do that Times New Roman (FIXJ-S2 run_probe): so 1 -> 'l', β -> 'f'
    ("al-antitrypsin,", f"{_A}1-antitrypsin,"), ("aI-antitrypsin", f"{_A}1-antitrypsin"),
    ("f2-agonist", f"{_B}2-agonist"), ("f-blocker", f"{_B}-blocker"),
]
_GA_NEG = ["B-cell", "T-cell", "B-cells", "B-lymphocyte", "T-lymphocytes", "D-dimer", "L-dopa", "D-glucose",
           "L-arginine", "C-reactive", "C-peptide", "X-ray", "x-ray", "IL-17B", "IL-17A", "IL-6", "IL-2", "IL-1Ra",
           "PDGF-B", "PDGF-A", "GABA-B", "GABA-A", "a-t-il", "beta-blocker", "TNF-alpha", "anti-TNF", "y-axis",
           "B-mode", "M-mode", "T-wave", "P-wave", "N-terminal", "C-terminal", "S-phase", "G-protein", "A-line",
           "e-mail", "k-means", "ER-positive", "HbA1c", "re-entry", "COVID-19", "SARS-CoV-2", "G-CSF", "Type-B",
           "TNF", "IFN", "IL1B", "TGFB1", "PPARG", "NFKB1", "B12", "a-b", "B-A", "post-op", "HER2-positive",
           "Grade-B", "Hb-A", "D-penicillamine", "L-thyroxine", "N-acetylcysteine", "S-adenosyl", "O-linked",
           "E-selectin", "P-selectin", "IL-18", "al-Qaeda", "f-stop", "IL-1", "L-selectin", "V-fib", "A-fib", "J-point", "Q-wave", "U-wave", "H-reflex"]
_GA_LANGS = ("en", "fr", "vi", "de", "es", "it", "pt")
for _ocr, _true in _GA_POS:
    check(f"FIXJ-S2 greek_ascii_flag({_ocr!r}) True", V.greek_ascii_flag(_ocr))
    for _lang in _GA_LANGS:
        for _c in (99, 96, 90, 75):
            g3h_std("GA-CHUAN", f"{_ocr!r} conf{_c}", [("Use", 96), (_ocr, _c), ("now", 96)], _lang, _ocr, True)
    for _lang in ("en", "fr", "vi", "de"):
        for _rule in ("S", "C", "standard"):
            for _c in (96, 90):
                g3h_kn("GA-KN", f"{_ocr!r} conf{_c} vlm=giong", [("Use", 96), (_ocr, _c), ("now", 96)],
                       f"Use {_ocr} now", _lang, "yellow", tok=_ocr, rule=_rule)
        for _c in (96, 50, 30):
            g3h_kn("GA-KN", f"{_ocr!r} conf{_c} vlm=dung({_true!r})", [("Use", 96), (_ocr, _c), ("now", 96)],
                   f"Use {_true} now", _lang, "yellow", tok=_ocr)
    for _lang in ("en", "fr", "vi"):
        check(f"FIXJ-S2 replace_ok({_ocr!r}->{_true!r}, {_lang}) False", not V.replace_ok(_ocr, _true, _lang))
        check(f"FIXJ-S2 replace_ok({_true!r}->{_ocr!r}, {_lang}) False", not V.replace_ok(_true, _ocr, _lang))
for _neg in _GA_NEG:
    check(f"FIXJ-S2 greek_ascii_flag({_neg!r}) False (thuat ngu ASCII that / tu thuong)", not V.greek_ascii_flag(_neg))
    for _lang in _GA_LANGS:
        g3h_std("GA-NEG-CHUAN", f"{_neg!r} conf96", [("Use", 96), (_neg, 96), ("now", 96)], _lang, _neg, False)
    for _lang in ("en", "fr", "vi"):
        g3h_kn("GA-NEG-KN", f"{_neg!r} conf96 vlm=giong", [("Use", 96), (_neg, 96), ("now", 96)],
               f"Use {_neg} now", _lang, "clean", tok=_neg)
# ca 3 dang Viet Hoa / IN HOA cua moi tu dien KHONG bi luat moi bat (do day du: lexicon_fp_s2.py)
_lx = [w for w in ("blocker", "amylase", "cell", "gamma", "beta", "alpha", "kappa", "agonist", "lactam") if
       V.greek_ascii_flag(w) or V.greek_ascii_flag(w.capitalize()) or V.greek_ascii_flag(w.upper())]
check("FIXJ-S2 tu don (khong gach) khong bao gio bi greek_ascii_flag", _lx == [], f"{_lx}")

# ---- (F) FIXJ-S2 (coordinator quyet dinh 1): decide_tokens to vang conf <= 0 (khong qua flag_standard)
for _tok in ("pg/kg", "jg", "jpg", "liver", "L'adulte", "numération", "B-cell"):
    for _c in (0, 0.0, -1, None, "", "x"):
        for _rule in ("S", "C", "standard"):
            for _vlm in (f"Give {_tok} now", "Give \u00b5g/kg now"):
                # KHONG goi flag_standard truoc: chi decide_tokens (bo do / Ky nhat) phai tu bat conf 0
                _res = {"text": f"Give {_tok} now", "blocks": [{"text": f"Give {_tok} now", "words": [
                    {"text": "Give", "conf": 96}, {"text": _tok, "conf": _c}, {"text": "now", "conf": 96}]}],
                    "low_conf_words": [], "warnings": []}
                _new, _st = V.merge_into_result(_res, V.vlm_clean(_vlm), "fr", 60, _rule)
                check(f"FIXJ-S2 [CONF0-DECIDE] {_rule} {_tok!r} conf={_c!r} vlm={_vlm!r}: vang, khong thay",
                      not _st["replaced"] and _new["text"] == _res["text"] and _tok in _new["low_conf_words"],
                      f"thay={_st['replaced']} vang={_new['low_conf_words']}")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    sys.exit(1)
