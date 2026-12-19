"""1.6.9.4 Lane A - rà soát chất lượng bản dịch (đúng + nhanh,
0 lượt Google/Lens thêm): hàm thuần trên danh mục segment đã có,
không giao diện, không mạng, không đoán chữ, không tự sửa bản dịch
— chỉ gắn cờ vàng + lý do tiếng Việt + liệt kê cho soát:

1. Chữ Anh sót (leftover_english): từ/cụm tiếng Anh chưa dịch còn
   trong bản dịch tiếng Việt, phân biệt với phần được giữ nguyên
   đúng: tên riêng (viết hoa giữa câu / cụm viết hoa), tên thuốc
   (đuôi INN + danh sách thuốc thông dụng), gen/protein (chữ hoa
   kèm số, TP53/BRCA1/CD4/HbA1c), viết tắt in hoa (DNA/PCR/HIV),
   đơn vị (mg/mL, mmHg...), trích dẫn (Smith et al., 2020), URL/
   DOI/email, cụm Latin (in vivo...), từ mượn đã Việt hoá thông
   dụng (virus, protein, vitamin...). Chỉ báo khi chắc: 1 từ thuộc
   danh sách "phải dịch" (the/patient/treatment...), hoặc >= 2 từ
   như vậy, hoặc cụm >= 2 từ ASCII thường liên tiếp không thuộc
   phần giữ nguyên (cụm chưa dịch ngoài danh sách, mỗi từ
   >= 4 chữ). Từ lạ đứng một
   mình không báo (tránh báo sai tên thuốc/gen hiếm).
2. Phủ định/điều kiện/phạm vi (negation_scope): đối chiếu gốc Anh
   với bản dịch Việt theo từng câu khi số câu khớp, không thì theo
   cả đoạn: mất/thêm ý phủ định (not/no/never/without <-> không/
   chẳng/chưa/đừng), never mất "bao giờ", unless dịch thành "nếu"
   thiếu "trừ khi/không", mất/thêm điều kiện (if <-> nếu), mất
   "chỉ" của only / thêm "chỉ" không có only-just, "not all" mất
   "không phải tất cả", lượng từ each/every/all mất mỗi/mọi/tất cả.
   Gốc có từ mang ý phủ định gián tiếp (unable/fail/absent/lack/
   prevent/avoid/free of...) thì không báo "thêm phủ định".
   Không tự viết lại, không đoán phạm vi sâu hơn mức có/không này.
3. Ngoặc/đơn vị (bracket_unit): ngoặc () [] {} trong bản dịch
   đóng/mở lệch hoặc sai thứ tự (gốc đã lệch sẵn y hệt thì bỏ qua
   — lỗi OCR gốc, không phải lỗi dịch), mất cặp ngoặc của gốc,
   ngoặc rỗng, số trong ngoặc lệch gốc; cặp (số, đơn vị) đối
   chiếu gốc-dịch với tương đương cách viết: 5mg = 5 mg,
   mg/ml = mg/mL = mg / mL, mcg = µg = ug, 1,5 = 1.5,
   milligram/miligam = mg, phần trăm = %, giờ = hours... Đơn vị
   mất/đổi/thêm hoặc số mất đơn vị đều báo. Không chấp nhận quy
   đổi giá trị (1000 mg -> 1 g vẫn báo để soát liều, không tự kết
   luận đúng).

Ngưỡng siết 1.6.9.4 (đo bản sao Roitt 144 trang: 156 vàng mới/
960 đoạn đã dịch, mẫu soát tay phần lớn báo sai/biên): chỉ báo
khi chắc — phủ định/điều kiện/lượng từ đối chiếu cả đoạn (dịch
gộp/tách câu làm lệch từng câu), whether/câu hỏi gián tiếp và
just/each other không phải điều kiện/giới hạn, từ mang ý phủ
định gián tiếp (inappropriate/unable/lack/rather than...) và
cụm Việt cố định (không bào/chẳng hạn/chỉ ra...) không tính,
đơn vị đứng riêng chỉ tính dạng ghép mg/mL (g/m/u đứng riêng là
nhãn hình/viết tắt/e.g.), số trong ngoặc chỉ báo khi mất/thừa
so với cả đoạn, thuật ngữ/cách viết mượn (axit amin, defensin,
peptide...) và cụm tên riêng viết hoa không phải Anh sót.

Segment bỏ qua: chưa dịch (pending...), user đã sửa/duyệt (bản sửa
thắng), đánh dấu không cần dịch, bản dịch trống hoặc trùng nguyên
gốc (đã vàng giữ gốc, đếm ở english_left — không báo trùng).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from decimal import Decimal

KIND_LABELS_VI = {
    "leftover_english": "còn chữ Anh chưa dịch trong bản dịch",
    "negation_missing": "mất ý phủ định của bản gốc",
    "negation_added": "thêm ý phủ định không có trong bản gốc",
    "condition_missing": "mất điều kiện/phạm vi của bản gốc",
    "condition_added": "thêm điều kiện/phạm vi không có trong bản gốc",
    "quantifier_scope": "lệch phạm vi lượng từ (tất cả/mỗi/chỉ)",
    "bracket_unpaired": "ngoặc đóng/mở lệch hoặc sai thứ tự",
    "bracket_missing": "mất cặp ngoặc của bản gốc",
    "bracket_number": "số trong ngoặc lệch bản gốc",
    "unit_mismatch": "đơn vị mất/đổi/thêm so với bản gốc",
}

# Bằng chứng dọn giao diện 1.6.9.4 lane A: không thêm điều khiển.
# Mục menu sẵn có "Bảng/công thức/chú thích hình…" (nhóm Danh sách
# trong trình sửa) được đổi tên + mở rộng nội dung hộp thoại để gồm
# cả 3 kiểm tra này; số nhóm menu và số mục giữ nguyên (đo bằng
# test AST + kiểm mắt GUI 125% trên PC).
DECLUTTER_1694 = [
    {"where": "Trình sửa > Danh sách",
     "removed": "(không bỏ mục nào)",
     "merged_into": "Bảng/công thức/Anh sót/phủ định/ngoặc-đơn vị… "
                    "(đổi tên mục cũ, cùng một hộp thoại)",
     "evidence": "cùng một việc liệt kê chỗ cần soát bấm nhảy tới "
                 "đoạn; thêm mục riêng là trùng đường"},
]

_PENDING_STATUSES = {"pending", "queued", "waiting", "not_started"}


def _norm_ws(text):
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def _page(seg):
    try:
        return int(seg.get("page") or 0)
    except (TypeError, ValueError):
        return 0


def _eligible(seg):
    """Segment được rà soát: đã có bản dịch khác gốc, user chưa
    sửa/duyệt/không-cần-dịch (quyết định của user thắng)."""
    if not isinstance(seg, dict):
        return False
    if str(seg.get("status") or "") in _PENDING_STATUSES:
        return False
    if seg.get("edited") or seg.get("reviewed") \
            or seg.get("no_translate") \
            or str(seg.get("status") or "") in ("edited",
                                                "no_translate"):
        return False
    orig, trans = _norm_ws(seg.get("orig")), _norm_ws(seg.get("trans"))
    return bool(orig and trans
                and orig.casefold() != trans.casefold())


def _row(seg, kind, reason, detail=""):
    return {"page": _page(seg), "seg_key": seg.get("seg_key") or "",
            "kind": kind, "reason_vi": reason, "detail": detail,
            "severity": "yellow", "yellow": True}


# ------------------------------------------------------- (1) chữ Anh sót

# Từ tiếng Anh "phải dịch": còn sót trong bản dịch Việt là chưa dịch.
# Cố ý KHÔNG gồm từ trùng âm tiếng Việt (can, man, ban, than, men)
# và từ mượn hay giữ nguyên (antigen, cytokine, placebo...).
_EN_MUST_TRANSLATE = frozenset("""
the and or but with without within between among during before after
because however therefore although though whereas while when where
which who whom whose what this that these those there here then
thus hence moreover furthermore nevertheless otherwise instead rather
should would could must shall might will was were are been being
have has had having does did done done
patient patients treatment treatments disease diseases infection
infections fever pain blood cell cells tissue organ organs body
clinical study studies result results group groups control rate rates
level levels risk risks effect effects cause causes caused associated
compared significantly approximately respectively including included
followed received given used using shown found reported observed
developed required available important common rare early late high
low large small first second third other others each every daily
twice once weekly monthly yearly oral dose doses dosage hospital
doctor doctors nurse nurses child children adult adults women age
years year days day weeks week months month hours hour minutes
minute seconds second table figure chapter page total severe mild
acute chronic normal abnormal positive negative increased decreased
increase decrease higher lower greater less more most many much few
several various certain specific general particular similar different
same new old young severe symptoms symptom sign signs diagnosis cough coughing
headache headaches nausea vomiting diarrhea diarrhoea constipation
fatigue weakness dizziness rash swelling itching numbness tingling
shortness breathlessness wheezing palpitations jaundice anemia
anaemia dehydration malnutrition obesity underweight overweight
therapy drug drugs medicine medicines surgery surgical operation
prevention prevent prevents prevented management care health medical
history physical examination test tests laboratory sample samples
concentration concentrations response responses function functions
system systems process processes development growth death deaths
survival recovery recover recovered improve improved improvement
worsen worsened onset duration period periods time times way ways
part parts type types form forms case cases number numbers amount
amounts value values change changes changed difference differences
present absent presence absence lack lacks lacking failure fails
failed unable able possible possibly probably likely unlikely known
unknown clear clearly mainly mostly often usually sometimes always
never ever already still also only just even now today together
alone itself themselves himself herself their theirs ours yours mine
into onto upon about above below under over through across against
along toward towards from for per via etc namely ie eg
antibody antibodies antigen antigens vaccine vaccines immunity immune
inflammation inflammatory bacteria bacterial virus viruses viral
fungal parasite parasitic cancer tumor tumour tumors diabetes
diabetic hypertension pressure heart cardiac lung lungs pulmonary
liver hepatic kidney renal brain cerebral nerve nerves muscle
muscles bone bones skin joint joints stomach gastric intestinal
bowel colon rectal bladder prostate breast ovarian uterine cervical
pregnancy pregnant birth newborn infant infants elderly mortality
morbidity incidence prevalence outbreak epidemic pandemic syndrome
disorder disorders condition conditions injury injuries wound wounds
bleeding hemorrhage haemorrhage shock coma seizure seizures stroke
asthma allergy allergic reaction reactions adverse safety efficacy
effective effectiveness resistance resistant sensitive sensitivity
screening diagnosis diagnostic prognosis treatment guideline
guidelines recommendation recommendations evidence trial trials
randomized randomised placebo dose dosing administration administered
injection injections infusion infusions tablet tablets capsule
capsules solution solutions powder cream ointment drops spray
""".split())
# antigen/antibody/placebo nằm trong danh sách trên? Không: đã loại
# ở dưới bằng _KEEP_WORDS thắng danh sách phải-dịch.
_KEEP_WORDS = frozenset("""
antigen antigens antibody antibodies placebo cytokine cytokines
interleukin interleukins interferon interferons insulin cortisol
adrenaline noradrenaline dopamine serotonin histamine prostaglandin
prostaglandins leukotriene thromboxane erythropoietin thrombopoietin
virus viruses protein proteins vitamin vitamins hormone hormones
enzyme enzymes receptor receptors lipid lipids cholesterol glucose
lactose fructose sucrose galactose maltose glycogen collagen keratin
melanin hemoglobin haemoglobin myoglobin albumin globulin fibrinogen
fibrin thrombin plasmin elastin actin myosin tubulin keratin
gen gene genes genome dna rna mrna cdna plasmid chromosome
chromosomes mitochondria ribosome ribosomes lysosome lysosomes
apoptosis necrosis mitosis meiosis phagocytosis endocytosis
exocytosis pinocytosis osmosis diffusion perfusion ventilation
metabolism catabolism anabolism homeostasis
acid acids amino nucleotide nucleotides peptide peptides polypeptide
oligonucleotide primer primers probe probes vector vectors clone
clones cloning sequencing polymerase ligase helicase topoisomerase
protease kinase phosphatase synthase reductase oxidase dehydrogenase
transferase hydrolase isomerase lyase
bacterium bacteria bacillus bacilli coccus cocci spirochete
rickettsia chlamydia mycoplasma ureaplasma candida aspergillus
cryptococcus histoplasma coccidioides blastomyces plasmodium
toxoplasma giardia entamoeba trypanosoma leishmania schistosoma
ascaris hookworm tapeworm roundworm
staphylococcus streptococcus pneumococcus meningococcus gonococcus
escherichia klebsiella pseudomonas salmonella shigella vibrio
helicobacter listeria clostridium bacillus mycobacterium
treponema borrelia leptospira haemophilus hemophilus bordetella
corynebacterium legionella chlamydophila
influenza coronavirus adenovirus rhinovirus enterovirus rotavirus
norovirus parvovirus papillomavirus herpesvirus cytomegalovirus
varicella zoster measles mumps rubella poliovirus coxsackievirus
echovirus arbovirus flavivirus dengue zika ebola marburg lassa
rabies hiv aids sars mers covid
lymphocyte lymphocytes neutrophil neutrophils eosinophil eosinophils
basophil basophils monocyte monocytes macrophage macrophages
dendritic nk t b cd4 cd8
axit amin oxit polyme peptit enzym hormon gluxit lipit protit
nucleotit lactic arachidonic sialic retinoic glutamic aspartic
oleic linoleic palmitic stearic uric folic nitric acetic citric
pyruvic oxalic carbonic phosphoric sulfuric hydrochloric anion
cation sulfate phosphate chloride sodium potassium calcium
magnesium locus loci kappa lambda alpha beta gamma delta epsilon
zeta theta iota mu nu xi pi rho sigma tau upsilon phi chi psi
omega defensin defensins idiotype idiotypic epitope epitopes
paratope hapten mitogen lectin opsonin chemokine chemokines
selectin integrin cadherin immunoglobulin immunoglobulins
lysozyme lactoferrin transferrin ferritin ceruloplasmin
haptoglobin plasminogen prothrombin antithrombin bradykinin
kallikrein angiotensin renin aldosterone vasopressin oxytocin
prolactin somatotropin gonadotropin thyroxine triiodothyronine
calcitonin parathormone granulocyte agranulocyte phagocyte
phagocytes complement adjuvant monophosphate diphosphate
triphosphate trisphosphate guanosine adenosine cytosine
thymine uracil inositol triglycerid triglyceride microsome
microsomes stromal lymphopoietin lipoarabinomannan
mycobacteria mycobacterium hexose peroxide sulfonate shunt
""".split())
# Duoi thuat ngu y/sinh hoa: tu la mang duoi nay la ten chat/co
# quan/benh giu nguyen, khong phai Anh sot (tru tu phai-dich).
_TERM_SUFFIXES = ("cyte", "blast", "phage", "globulin", "peptide",
                  "saccharide", "oside", "itis", "osis", "emia",
                  "aemia", "penia", "philia", "pathy", "algia",
                  "ectomy", "otomy", "scopy", "graphy", "metry",
                  "logy", "genic", "tropic", "philic", "phobic",
                  "cidal", "lytic", "genous", "ase", "oma")
_TERM_SUFFIX_EXCEPT = frozenset(
    "disease increase decrease release please phase case base "
    "chase purchase diploma aroma".split())
# Thuốc thông dụng hay giữ nguyên tên gốc trong bản dịch Việt.
_DRUG_KEEP = frozenset("""
paracetamol acetaminophen ibuprofen aspirin diclofenac naproxen
ketoprofen celecoxib meloxicam piroxicam indomethacin tramadol
morphine codeine fentanyl pethidine naloxone diazepam midazolam
lorazepam alprazolam clonazepam zolpidem phenobarbital phenytoin
carbamazepine valproate levetiracetam gabapentin pregabalin
amitriptyline fluoxetine sertraline paroxetine citalopram venlafaxine
duloxetine mirtazapine haloperidol risperidone olanzapine quetiapine
clozapine chlorpromazine lithium
amoxicillin ampicillin penicillin cephalexin cefuroxime ceftriaxone
cefotaxime ceftazidime cefepime meropenem imipenem ertapenem
azithromycin clarithromycin erythromycin doxycycline tetracycline
ciprofloxacin levofloxacin moxifloxacin metronidazole tinidazole
sulfamethoxazole trimethoprim vancomycin gentamicin amikacin
tobramycin streptomycin isoniazid rifampicin pyrazinamide ethambutol
fluconazole itraconazole ketoconazole voriconazole amphotericin
nystatin acyclovir valacyclovir ganciclovir oseltamivir tenofovir
entecavir lamivudine zidovudine efavirenz dolutegravir ritonavir
lopinavir atazanavir darunavir chloroquine hydroxychloroquine
artemisinin artesunate quinine primaquine albendazole mebendazole
praziquantel ivermectin
metformin glibenclamide gliclazide glimepiride sitagliptin vildagliptin
empagliflozin dapagliflozin pioglitazone acarbose repaglinide
atorvastatin rosuvastatin simvastatin pravastatin fenofibrate
gemfibrozil ezetimibe
amlodipine nifedipine felodipine diltiazem verapamil atenolol
metoprolol bisoprolol propranolol carvedilol labetalol enalapril
lisinopril perindopril ramipril captopril losartan valsartan
irbesartan telmisartan candesartan hydrochlorothiazide furosemide
spironolactone indapamide chlorthalidone amiloride digoxin amiodarone
adenosine atropine epinephrine norepinephrine dopamine dobutamine
nitroglycerin isosorbide hydralazine methyldopa clonidine prazosin
doxazosin tamsulosin finasteride dutasteride sildenafil tadalafil
omeprazole esomeprazole pantoprazole lansoprazole rabeprazole
ranitidine famotidine cimetidine domperidone metoclopramide
ondansetron granisetron loperamide lactulose sorbitol polyethylene
sucralfate antacid
prednisolone prednisone methylprednisolone dexamethasone
hydrocortisone betamethasone triamcinolone levothyroxine methimazole
propylthiouracil carbimazole
warfarin heparin enoxaparin dalteparin fondaparinux clopidogrel
ticagrelor prasugrel dipyridamole cilostazol tranexamic phytomenadione
salbutamol terbutaline theophylline aminophylline ipratropium
tiotropium budesonide fluticasone beclomethasone montelukast
cetirizine loratadine fexofenadine chlorpheniramine diphenhydramine
promethazine hydroxyzine
methotrexate cyclophosphamide azathioprine mycophenolate ciclosporin
cyclosporine tacrolimus sirolimus rituximab infliximab adalimumab
etanercept tocilizumab anakinra
allopurinol colchicine febuxostat probenecid
levodopa carbidopa bromocriptine ropinirole pramipexole selegiline
donepezil rivastigmine galantamine memantine
oxybutynin tolterodine solifenacin mirabegron
estradiol progesterone testosterone nandrolone tamoxifen letrozole
anastrozole exemestane leuprorelin goserelin
""".split())
_DRUG_SUFFIXES = (
    "pril", "sartan", "olol", "dipine", "statin", "mycin", "cillin",
    "oxacin", "prazole", "tidine", "olone", "mab", "nib", "cycline",
    "conazole", "zepam", "zolam", "triptan", "gliflozin", "gliptin",
    "parin", "xaban", "lukast", "nazole", "thiazide", "semide",
    "vir", "tide", "done",
)
_LATIN_PHRASES = (
    "in vivo", "in vitro", "in situ", "in utero", "post mortem",
    "ante mortem", "per os", "per se", "et al", "ad hoc", "post hoc",
    "a priori", "a posteriori", "de novo", "in toto", "status quo",
    "vena cava", "corpus callosum", "foramen magnum", "cauda equina",
    "dura mater", "pia mater", "arachnoid mater", "linea alba",
)
_UNIT_WORDS = frozenset("""
mg ml dl mmol mol umol µmol nmol meq iu mmhg cm mm km hz khz mhz bpm
kg mcg ug µg ng pg g l m s ms min h pa kpa mmh2o cmh2o fmol pmol
iu/l mg/dl mg/ml mmol/l g/dl g/l u/l
""".split())

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’\-]*[A-Za-z]|[A-Za-z]")
_CITATION_RE = re.compile(
    r"\([^()]*\b(?:19|20)\d{2}[a-z]?\b[^()]*\)"
    r"|\[[^\[\]]*\b(?:19|20)\d{2}[a-z]?\b[^\[\]]*\]"
    r"|\([^()]*\bet al\.?[^()]*\)", re.IGNORECASE)
_URL_RE = re.compile(
    r"https?://\S+|www\.\S+|\S+@\S+\.\S+"
    r"|\b10\.\d{4,9}/\S+|\bdoi:\s*\S+", re.IGNORECASE)


def _mask_spans(text, patterns):
    chars = list(text)
    for pat in patterns:
        for m in pat.finditer(text):
            for i in range(m.start(), m.end()):
                chars[i] = " "
    return "".join(chars)


@lru_cache(maxsize=8192)
def _singular(word):
    w = word.lower()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("es") and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and len(w) > 3:
        return w[:-1]
    return w


@lru_cache(maxsize=8192)
def _keep_word_low(low):
    base = _singular(low)
    if low in _KEEP_WORDS or base in _KEEP_WORDS \
            or low in _DRUG_KEEP or base in _DRUG_KEEP \
            or low in _UNIT_WORDS:
        return True
    if len(low) >= 6 and low.endswith(_DRUG_SUFFIXES):
        return True
    if len(low) >= 7 and low.endswith(_TERM_SUFFIXES) \
            and low not in _EN_MUST_TRANSLATE \
            and low not in _TERM_SUFFIX_EXCEPT:
        return True
    return False


def _is_keep_token(tok, trans, start):
    """Token được giữ nguyên đúng (không phải Anh sót)."""
    low = tok.lower()
    base = _singular(low)
    if _keep_word_low(low):
        return True
    if tok.isupper() and len(tok) >= 2:
        return True                      # viết tắt DNA/PCR/HIV/ICU
    if any(c.isdigit() for c in tok):
        return True
    # Tên riêng: viết hoa chữ đầu, không ở đầu câu, và không phải
    # từ phải-dịch (The/Patient giữa câu vẫn là Anh sót).
    if tok[:1].isupper() and not tok.isupper() \
            and low not in _EN_MUST_TRANSLATE \
            and base not in _EN_MUST_TRANSLATE:
        before = trans[:start].rstrip()
        if before and before[-1] not in ".!?:;\n":
            return True
        # Đầu câu nhưng token kế tiếp cũng viết hoa -> cụm tên riêng.
        nxt = _WORD_RE.search(trans, start + len(tok))
        if nxt and nxt.group(0)[:1].isupper() \
                and not nxt.group(0).isupper():
            return True
    return False


_VI_SYLLABLE_RE = re.compile(
    r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnprstvx])?"
    r"[aeiouy]{1,3}(?:ch|nh|ng|[cmnpt])?$")


def _is_vi_syllable_ascii(word):
    """Am tiet tieng Viet viet khong dau (trong, danh, theo...):
    xuat hien binh thuong trong ban dich, khong phai Anh sot.
    Tu Anh la (glomerular, filtration, decline) khong khop cau
    truc am tiet Viet."""
    return bool(_VI_SYLLABLE_RE.match(word))


def leftover_english_words(orig, trans):
    """Danh sách từ/cụm Anh sót chắc chắn trong bản dịch (rỗng nếu
    không chắc). Quy tắc ngưỡng ở docstring module."""
    t = unicodedata.normalize("NFC", str(trans or ""))
    masked = _mask_spans(t, [_CITATION_RE, _URL_RE])
    masked_low = masked.lower()
    for phrase in _LATIN_PHRASES:
        if phrase not in masked_low:
            continue
        masked = re.sub(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)",
                        lambda m: " " * len(m.group(0)), masked,
                        flags=re.IGNORECASE)
    tokens = [(m.group(0), m.start()) for m in _WORD_RE.finditer(masked)]

    caps = [tok[:1].isupper() and not tok.isupper()
            for tok, _s in tokens]
    lows = [tok.lower() for tok, _s in tokens]

    def _proper_phrase(i):
        if not caps[i]:
            # and/of/the nam giua hai tu viet hoa: Wiley and Sons
            return (lows[i] in ("and", "of", "the", "for")
                    and 0 < i < len(tokens) - 1
                    and caps[i - 1] and caps[i + 1])
        for j in (i - 1, i + 1):
            if 0 <= j < len(tokens) and caps[j]:
                return True
            if 0 <= j < len(tokens) and lows[j] in (
                    "and", "of", "the", "for"):
                k = j + (1 if j > i else -1)
                if 0 <= k < len(tokens) and caps[k]:
                    return True
        return False

    suspect = []        # (tok, start, strong)
    for i, (tok, start) in enumerate(tokens):
        if _proper_phrase(i):
            continue
        if _is_keep_token(tok, masked, start):
            continue
        low = tok.lower()
        strong = low in _EN_MUST_TRANSLATE \
            or _singular(low) in _EN_MUST_TRANSLATE
        if not strong and _is_vi_syllable_ascii(low):
            continue
        suspect.append((tok, start, strong))
    if not suspect:
        return []
    strong_words = [tok for tok, _s, strong in suspect if strong]
    if strong_words:
        return strong_words
    # Cụm chưa dịch ngoài danh sách: >= 2 từ ASCII thường liên tiếp
    # (mỗi từ >= 4 chữ; tên riêng viết hoa/thuốc/gen đã loại ở trên)
    # (chỉ cách nhau khoảng trắng/gạch nối) và không từ nào giữ nguyên.
    runs, run = [], []
    prev_end = None
    suspect_starts = {s for _t, s, _st in suspect}
    for tok, start in tokens:
        if start in suspect_starts and tok.islower() and len(tok) >= 4:
            if run and prev_end is not None \
                    and masked[prev_end:start].strip() not in ("", "-"):
                runs.append(run)
                run = []
            run.append(tok)
        else:
            if run:
                runs.append(run)
                run = []
        prev_end = start + len(tok)
    if run:
        runs.append(run)
    for r in runs:
        if len(r) >= 2:
            return r
    return []


def leftover_english_issues(segments, _prefiltered=False):
    rows = []
    for seg in segments or []:
        if not _prefiltered and not _eligible(seg):
            continue
        words = leftover_english_words(seg.get("orig"), seg.get("trans"))
        if words:
            shown = ", ".join(dict.fromkeys(words))[:160]
            rows.append(_row(
                seg, "leftover_english",
                "Bản dịch còn chữ Anh chưa dịch: " + shown
                + " — đối chiếu bản gốc, dịch nốt hoặc giữ nguyên "
                  "nếu là tên riêng/thuốc/gen"))
    rows.sort(key=lambda r: (r["page"], r["seg_key"]))
    return rows


# ------------------------------------------- (2) phủ định/điều kiện/phạm vi

_EN_NEG_RE = re.compile(
    r"(?<!\w)(?:not|no|never|none|neither|nor|without|cannot|can't|"
    r"couldn't|shouldn't|wouldn't|don't|doesn't|didn't|isn't|aren't|"
    r"wasn't|weren't|hasn't|haven't|hadn't|won't|mustn't|n't)"
    r"(?!\w)(?!\s*\.)", re.IGNORECASE)
# Tu Anh mang y phu dinh gian tiep: dich thanh khong/chua la dung
# (inappropriate -> khong phu hop, unable -> khong the, immature
# -> chua truong thanh, rather than -> khong phai... ma la).
# Danh sach chon loc, KHONG dung tien to in-/im- chung (infection,
# inflammation, immunoglobulin... khong phai phu dinh).
_EN_WEAK_NEG_RE = re.compile(
    r"(?<!\w)(?:unable|inability|incapable|inappropriate|inactive|"
    r"inadequate|inaccurate|inexact|imprecise|incompatible|"
    r"incomplete|inconsistent|independent|ineffective|inert|"
    r"insensitive|insoluble|unstable|insufficien\w*|intoleran\w*|"
    r"irregular|irreversible|invisible|impossible|fail\w*|absent|"
    r"absence|deficien\w*|lack\w*|prevent\w*|avoid\w*|deny|denied|"
    r"denies|refus\w*|negative|free\s+of|free\s+from|\w+-free|"
    r"loss|lose|lost|defect\w*|impaired|impairment|abnormal|"
    r"atypical|asymptomatic|anergic|anergy|afebrile|aseptic|"
    r"acellular|avascular|aplastic|atrophic|amorphous|mismatch\w*|"
    r"immature|naive|naïve|unprimed|nonself|non-self|"
    r"heterogeneous|invariant|constant|refractory|resistant|"
    r"prohibit\w*|forbidden|contraindicated|ineligible|remember|"
    r"keep\s+in\s+mind|bear\s+in\s+mind|yet|hardly|scarcely|"
    r"barely|rarely|seldom|approximate\w*|rather|instead|"
    r"otherwise|other\s+than|apart\s+from|except|disappear\w*|"
    r"discontinu\w*|non-?\w+|"
    r"un(?!der|til|it|ivers|ited|ique|iform|ion|ilateral)\w{4,})"
    r"(?!\w)", re.IGNORECASE)
# Y phu dinh Viet khong dung khong/chang/chua: goc co phu dinh ma
# dich dung cac cum nay thi khong bao mat phu dinh.
_VI_WEAK_NEG_RE = re.compile(
    r"(?<!\w)(?:âm\s+tính|vắng\s+mặt|vắng|thiếu|mất|tránh|"
    r"ngăn\s+chặn|ngăn\s+ngừa|từ\s+chối|bất\s+khả|vô\s+hiệu|"
    r"loại\s+trừ|ngoại\s+trừ|thay\s+vì|khác\s+với|chống\s+chỉ\s+định|"
    r"cấm)(?!\w)", re.IGNORECASE)
_VI_NEG_RE = re.compile(
    r"(?<!\w)(?:không|chẳng|chưa|đừng|cấm)(?!\w)", re.IGNORECASE)
_VI_NEG_NOT_RE = re.compile(
    r"(?<!\w)(?:không\s+khí|không\s+gian|không\s+trung|"
    r"không\s+phận|hàng\s+không|không\s+quân|không\s+lưu|"
    r"không\s+ngừng|chẳng\s+hạn|không\s+kém|không\s+bào|"
    r"không\s+đổi|không\s+may|không\s+ngờ|không\s+chừng|"
    r"không\s+kể|chưa\s+kể|hay\s+không)(?!\w)",
    re.IGNORECASE)
# Dieu kien that o goc (whether = cau hoi gian tiep, khong phai
# dieu kien: "whether X occurs" -> "lieu X co xay ra hay khong").
_EN_IF_RE = re.compile(
    r"(?<!\w)(?:if|unless|provided\s+that|in\s+case|"
    r"in\s+the\s+event|as\s+long\s+as|on\s+condition)(?!\w)",
    re.IGNORECASE)
# Dau hieu goc co the dich thanh neu/tru khi/trong truong hop.
_EN_COND_CUE_RE = re.compile(
    r"(?<!\w)(?:if|unless|whether|when|whenever|where|once|given|"
    r"upon|depending|provided|assuming|except|case|cases|"
    r"in\s+the\s+event|as\s+long\s+as)(?!\w)", re.IGNORECASE)
_VI_IF_RE = re.compile(
    r"(?<!\w)(?:nếu|trừ\s+khi|trong\s+trường\s+hợp)(?!\w)",
    re.IGNORECASE)
# Dau hieu dich da giu dieu kien/cau hoi gian tiep cua goc.
_VI_COND_CUE_RE = re.compile(
    r"(?<!\w)(?:nếu|trừ\s+khi|trong\s+trường\s+hợp|liệu|"
    r"hay\s+không|bất\s+kể|dù|khi|miễn\s+là|chừng\s+nào|"
    r"tùy\s+thuộc|phụ\s+thuộc)(?!\w)", re.IGNORECASE)
# only that o goc (just = vua/ngay: just as/before/now khong phai
# gioi han; just one/a few moi la gioi han).
_EN_ONLY_RE = re.compile(
    r"(?<!\w)(?:only|merely|solely|alone|"
    r"just\s+(?:one|a|an|two|three|few))(?!\w)", re.IGNORECASE)
# Dau hieu goc co the dich thanh chi/duy nhat.
_EN_ONLY_CUE_RE = re.compile(
    r"(?<!\w)(?:only|just|merely|solely|alone|single|unique|"
    r"exclusively|restricted|limited|confined|selective|"
    r"selectively|specific|specifically|particular|itself)(?!\w)",
    re.IGNORECASE)
_VI_ONLY_RE = re.compile(
    r"(?<!\w)(?:chỉ|duy\s+nhất)(?!\w)"
    r"(?!\s+(?:định|số|tiêu|dẫn|huy|đạo|thị|ra|mục|khâu|trích|"
    r"bảo)(?!\w))", re.IGNORECASE)
_EN_EACH_RE = re.compile(
    r"(?<!\w)(?:each|every)(?!\w)", re.IGNORECASE)
_EN_ALL_RE = re.compile(
    r"(?<!\w)(?:all|entire|whole|overall|total)(?!\w)",
    re.IGNORECASE)
_VI_EACH_RE = re.compile(
    r"(?<!\w)(?:mỗi|mọi|từng|hằng|bất\s+kỳ|bất\s+cứ|"
    r"nào\s+cũng|ai\s+cũng)(?!\w)", re.IGNORECASE)
_VI_ALL_RE = re.compile(
    r"(?<!\w)(?:tất\s+cả|mọi|toàn\s+bộ|toàn\s+thể|toàn\s+thân|"
    r"toàn\s+diện|toàn|cả|hết|đều|bất\s+kỳ|bất\s+cứ)(?!\w)",
    re.IGNORECASE)
_VI_AN_TOAN_RE = re.compile(r"(?<!\w)an\s+toàn(?!\w)", re.IGNORECASE)


def _count(pat, text):
    return len(pat.findall(text or ""))


def _en_neg_count(text):
    t = re.sub(r"(?<!\w)no\s+\d", " ", str(text or ""),
               flags=re.IGNORECASE)
    return _count(_EN_NEG_RE, t)


def _vi_neg_count(text):
    t = _VI_NEG_NOT_RE.sub(" ", str(text or ""))
    return _count(_VI_NEG_RE, t)


def _split_sentences(text):
    t = _norm_ws(text)
    if not t:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ỹ\"“(])", t)
    return [p for p in parts if p.strip()]


def negation_scope_issues_for(orig, trans):
    """[(kind, reason_vi, detail)] cho 1 cặp gốc-dịch. Không tự sửa.

    Đối chiếu cả đoạn, không từng câu: bản dịch hay gộp/tách câu
    nên phủ định/điều kiện của câu này nằm ở câu kia vẫn là đã
    giữ — chỉ báo khi cả đoạn không có dấu hiệu tương ứng (báo
    khi chắc, tránh vàng oan; đổi lại lệch trong đoạn dài có sẵn
    dấu hiệu khác sẽ không bị bắt ở đây)."""
    out = []
    o, t = _norm_ws(orig), _norm_ws(trans)
    o_low, t_low = o.lower(), t.lower()
    en_neg = _en_neg_count(o)
    vi_neg = _vi_neg_count(t)

    def add(kind, reason, detail=""):
        out.append((kind, reason, detail))

    if en_neg and not vi_neg and not _VI_WEAK_NEG_RE.search(t):
        add("negation_missing",
            "Bản gốc có ý phủ định (not/no/never/without…) nhưng "
            "bản dịch không có không/chẳng/chưa — nghi mất phủ "
            "định, đối chiếu bản gốc",
            "gốc: " + o[:120])
    elif vi_neg and not en_neg and not _EN_WEAK_NEG_RE.search(o):
        add("negation_added",
            "Bản dịch có ý phủ định (không/chẳng/chưa…) nhưng "
            "bản gốc không có — nghi thêm phủ định, đối chiếu "
            "bản gốc",
            "dịch: " + t[:120])
    elif re.search(r"(?<!\w)never(?!\w)", o_low) and vi_neg \
            and "bao giờ" not in t_low and "chưa từng" not in t_low \
            and "không từng" not in t_low:
        add("negation_missing",
            "Bản gốc có “never” nhưng bản dịch thiếu “bao giờ” "
            "— phạm vi phủ định có thể bị thu hẹp",
            "gốc: " + o[:120])
    if re.search(r"(?<!\w)unless(?!\w)", o_low):
        if not re.search(r"trừ\s+khi|nếu\s+không|khi\s+không",
                         t_low) and not vi_neg:
            add("condition_missing",
                "Bản gốc có “unless” (trừ khi/nếu không) nhưng "
                "bản dịch thiếu “trừ khi” và ý phủ định — điều "
                "kiện có thể bị đảo",
                "gốc: " + o[:120])
    elif _count(_EN_IF_RE, o) and not _VI_COND_CUE_RE.search(t):
        add("condition_missing",
            "Bản gốc có điều kiện (if…) nhưng bản dịch không có "
            "nếu/khi/liệu — nghi mất điều kiện",
            "gốc: " + o[:120])
    elif _count(_VI_IF_RE, t) and not _EN_COND_CUE_RE.search(o):
        add("condition_added",
            "Bản dịch có điều kiện (nếu/trừ khi) nhưng bản gốc "
            "không có if/when/whether — nghi thêm điều kiện",
            "dịch: " + t[:120])
    if re.search(r"(?<!\w)not\s+(?:all|every|each)(?!\w)", o_low) \
            and re.search(r"tất\s+cả|mọi", t_low) \
            and "không phải" not in t_low:
        add("quantifier_scope",
            "Bản gốc là “not all/every” (không phải tất cả) "
            "nhưng bản dịch thiếu “không phải” — phạm vi lượng "
            "từ có thể bị đảo thành phủ định toàn bộ",
            "gốc: " + o[:120])
    if _count(_EN_ONLY_RE, o) and not _count(_VI_ONLY_RE, t) \
            and not re.search(r"duy\s+nhất|độc\s+nhất|riêng",
                              t_low):
        add("quantifier_scope",
            "Bản gốc có “only” nhưng bản dịch không có "
            "chỉ/duy nhất — nghi mất giới hạn phạm vi",
            "gốc: " + o[:120])
    elif _count(_VI_ONLY_RE, t) \
            and not _EN_ONLY_CUE_RE.search(o):
        add("condition_added",
            "Bản dịch có “chỉ/duy nhất” nhưng bản gốc không có "
            "only/single/unique — nghi thêm giới hạn phạm vi",
            "dịch: " + t[:120])
    o_each = re.sub(r"(?<!\w)each\s+other(?!\w)", " ", o,
                    flags=re.IGNORECASE)
    t_all = _VI_AN_TOAN_RE.sub(" ", t)
    if _count(_EN_EACH_RE, o_each) and not _count(_VI_EACH_RE, t) \
            and not _count(_VI_ALL_RE, t_all):
        add("quantifier_scope",
            "Bản gốc có “each/every” nhưng bản dịch không có "
            "mỗi/mọi/tất cả — nghi mất phạm vi từng đối tượng",
            "gốc: " + o[:120])
    elif re.search(r"(?<!\w)all(?!\w)",
                   re.sub(r"(?<!\w)(?:all\s+right|at\s+all|"
                          r"after\s+all|first\s+of\s+all|"
                          r"above\s+all|all\s+but)(?!\w)", " ",
                          o_low)) \
            and not _count(_VI_ALL_RE, t_all) \
            and not _count(_VI_EACH_RE, t):
        add("quantifier_scope",
            "Bản gốc có “all” nhưng bản dịch không có tất "
            "cả/mọi/toàn bộ — nghi mất phạm vi toàn bộ",
            "gốc: " + o[:120])
    return out


def negation_scope_issues(segments, _prefiltered=False):
    rows = []
    for seg in segments or []:
        if not _prefiltered and not _eligible(seg):
            continue
        for kind, reason, detail in negation_scope_issues_for(
                seg.get("orig"), seg.get("trans")):
            rows.append(_row(seg, kind, reason, detail))
    rows.sort(key=lambda r: (r["page"], r["seg_key"], r["kind"]))
    return rows


# ------------------------------------------------------ (3) ngoặc / đơn vị

_BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}"}
_BRACKET_CLOSE = {v: k for k, v in _BRACKET_PAIRS.items()}


def _bracket_state(text):
    """(lệch: str|'' , số cặp đóng đúng theo loại)."""
    stack, counts, bad = [], Counter(), ""
    for ch in str(text or ""):
        if ch in _BRACKET_PAIRS:
            stack.append(ch)
        elif ch in _BRACKET_CLOSE:
            if stack and stack[-1] == _BRACKET_CLOSE[ch]:
                counts[_BRACKET_CLOSE[ch]] += 1
                stack.pop()
            elif not bad:
                bad = ("thừa ngoặc đóng “" + ch + "”" if not stack
                       else "ngoặc đóng “" + ch + "” sai thứ tự")
    if stack and not bad:
        bad = "thiếu ngoặc đóng cho “" + stack[-1] + "”"
    return bad, counts


def _bracket_contents(text):
    """Nội dung từng cặp ngoặc đóng đúng (kể cả lồng nhau)."""
    out, stack = [], []
    t = str(text or "")
    for i, ch in enumerate(t):
        if ch in _BRACKET_PAIRS:
            stack.append((ch, i))
        elif ch in _BRACKET_CLOSE and stack \
                and stack[-1][0] == _BRACKET_CLOSE[ch]:
            _op, start = stack.pop()
            out.append(t[start + 1:i])
    return out


_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def _number_tokens(text):
    """Token so (core1691) sau khi doi so mu tren 10⁶ -> 10^6 de
    khop dang 10^6 cua goc (khong bao lech ngoac oan)."""
    from .core1691_a import extract_numbers
    t = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
               lambda m: "^" + m.group(1).translate(_SUPERSCRIPT),
               str(text or ""))
    # IL-1 / IL\u20111 / IL -1 la ten chat, khong phai so am -1:
    # goc dung gach noi unicode, dich dung gach ASCII (va nguoc
    # lai) lam extract_numbers doc thanh -1 o mot phia.
    t = re.sub(r"([A-Za-zÀ-ỹ])\s*[-\u2010\u2011\u2012\u2013"
               r"\u2014\u2212]\s*(?=\d)", r"\1 ", t)
    return extract_numbers(t)


def _numbers_in(text):
    vals = []
    for tok in _number_tokens(text):
        v = tok["values"][0]
        vals.append((str(v), tok.get("unit") or ""))
    return Counter(vals)


def _unmatched_numbers(a_tokens, b_tokens):
    """Token cua a khong khop duoc voi b (chap nhan cach doc phu
    1.500 = 1500/1.5 nhu core1691, uu tien khong bao sai)."""
    used = [False] * len(b_tokens)
    out = []
    for x in a_tokens:
        hit = None
        for i, y in enumerate(b_tokens):
            if not used[i] and y.get("unit", "") == x.get("unit", "") \
                    and set(x["values"]) & set(y["values"]):
                hit = i
                break
        if hit is None:
            out.append(x)
        else:
            used[hit] = True
    return out


# Đơn vị: dạng viết -> dạng chuẩn. Dài trước ngắn khi dựng regex.
_UNIT_CANON = {
    "mg": "mg", "milligram": "mg", "milligrams": "mg",
    "miligam": "mg", "mcg": "mcg", "µg": "mcg", "μg": "mcg",
    "ug": "mcg", "microgram": "mcg", "micrograms": "mcg",
    "microgam": "mcg", "ng": "ng", "nanogram": "ng",
    "nanograms": "ng", "pg": "pg", "g": "g", "gram": "g",
    "grams": "g", "gam": "g", "kg": "kg", "kilogram": "kg",
    "kilograms": "kg", "kilôgam": "kg", "kilogam": "kg",
    "ml": "ml", "milliliter": "ml", "milliliters": "ml",
    "millilitre": "ml", "millilitres": "ml", "mililít": "ml",
    "mililit": "ml", "l": "l", "liter": "l", "liters": "l",
    "litre": "l", "litres": "l", "lít": "l", "lit": "l",
    "dl": "dl", "deciliter": "dl", "deciliters": "dl",
    "mmol": "mmol", "mol": "mol", "µmol": "umol", "μmol": "umol",
    "umol": "umol", "nmol": "nmol", "meq": "meq", "iu": "iu",
    "u": "u", "unit": "u", "units": "u", "đơn vị": "u",
    "mmhg": "mmhg", "cm": "cm", "centimeter": "cm",
    "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "xăngtimét": "cm", "mm": "mm", "millimeter": "mm",
    "millimeters": "mm", "milimét": "mm", "m": "m", "meter": "m",
    "meters": "m", "metre": "m", "metres": "m", "mét": "m",
    "met": "m", "km": "km", "kilometer": "km", "kilometers": "km",
    "kilômét": "km", "hz": "hz", "khz": "khz", "mhz": "mhz",
    "bpm": "bpm", "pa": "pa", "kpa": "kpa", "°c": "°c", "°f": "°f",
    "%": "%", "phần trăm": "%", "percent": "%",
    "hour": "giờ", "hours": "giờ", "giờ": "giờ", "h": "giờ",
    "day": "ngày", "days": "ngày", "ngày": "ngày",
    "week": "tuần", "weeks": "tuần", "tuần": "tuần",
    "month": "tháng", "months": "tháng", "tháng": "tháng",
    "year": "năm", "years": "năm", "năm": "năm", "tuổi": "năm",
    "minute": "phút", "minutes": "phút", "phút": "phút",
    "second": "giây", "seconds": "giây", "giây": "giây",
    "cells": "tế bào", "cell": "tế bào", "tế bào": "tế bào",
    "copies": "bản sao", "copy": "bản sao", "bản sao": "bản sao",
    "min": "phút", "mins": "phút", "sec": "giây", "secs": "giây",
    "hr": "giờ", "hrs": "giờ", "yr": "năm", "yrs": "năm",
    "wk": "tuần", "wks": "tuần", "cc": "ml", "ui": "iu",
    "µm": "µm", "μm": "µm", "um": "µm", "micrometer": "µm",
    "micrometers": "µm", "micrometre": "µm", "micrometres": "µm",
    "micromét": "µm", "nm": "nm", "nanometer": "nm",
    "nanometers": "nm", "nanometre": "nm", "nanometres": "nm",
    "µl": "µl", "μl": "µl", "ul": "µl", "microliter": "µl",
    "microliters": "µl", "microlitre": "µl", "microlitres": "µl",
    "kda": "kda", "da": "da", "bp": "bp", "kb": "kb", "rpm": "rpm",
}
_UNIT_ALT = "|".join(
    re.escape(u) for u in sorted(_UNIT_CANON, key=len, reverse=True))
# Cặp (số, đơn vị[/đơn vị]) — khoảng trắng tuỳ ý: 5mg = 5 mg,
# mg/ml = mg / mL. Số thập phân phẩy/chấm như nhau.
_UNIT_PAIR_RE = re.compile(
    r"(?<![\d.,^A-Za-zÀ-ỹ])(\d+(?:[.,]\d+)?)\s*"
    r"(" + _UNIT_ALT + r")"
    r"(?:\s*/\s*(" + _UNIT_ALT + r"))?"
    r"(?![A-Za-zÀ-ỹ])",
    re.IGNORECASE)
_UNIT_TOKEN_RE = re.compile(
    r"(?<![A-Za-zÀ-ỹ])(" + _UNIT_ALT + r")"
    r"(?:\s*/\s*(" + _UNIT_ALT + r"))?(?![A-Za-zÀ-ỹ])",
    re.IGNORECASE)


def _canon_unit(u):
    return _UNIT_CANON.get(str(u or "").lower(), str(u or "").lower())


def _canon_value(raw):
    try:
        d = Decimal(str(raw).replace(",", ".")).normalize()
        return format(d, "f")
    except Exception:
        return str(raw)


def unit_pairs(text):
    """Counter {(giá trị chuẩn, đơn vị chuẩn[/đơn vị]): số lần}.
    Số mũ (10^6 / 10⁶ cells) không phải cặp số-đơn vị."""
    t = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)",
               lambda m: "^" + m.group(1).translate(_SUPERSCRIPT),
               str(text or ""))
    out = Counter()
    for m in _UNIT_PAIR_RE.finditer(t):
        unit = _canon_unit(m.group(2))
        if m.group(3):
            unit += "/" + _canon_unit(m.group(3))
        out[(_canon_value(m.group(1)), unit)] += 1
    return out


def _standalone_units(text):
    """Đơn vị ghép không đi kèm số (vd tiêu đề mg/mL, mmol/L):
    Counter chuẩn. Đơn vị đơn đứng riêng (g/m/u/mol) không tính:
    trên sách thật đó là nhãn trục hình, viết tắt, e.g., tiểu
    đơn vị... — báo sai gần như toàn bộ (72/89 unit_mismatch
    trên Roitt 144 là dạng này)."""
    raw = str(text or "")
    if "/" not in raw:
        return Counter()
    t = _UNIT_PAIR_RE.sub(" ", raw)
    out = Counter()
    for m in _UNIT_TOKEN_RE.finditer(t):
        if not m.group(2):
            continue
        u1 = _canon_unit(m.group(1))
        if u1 in ("năm", "ngày", "tuần", "tháng", "giờ", "phút",
                  "giây", "%"):
            continue
        out[u1 + "/" + _canon_unit(m.group(2))] += 1
    return out


def bracket_unit_issues_for(orig, trans):
    """[(kind, reason_vi, detail)] cho 1 cặp gốc-dịch."""
    out = []
    o, t = str(orig or ""), str(trans or "")
    if not any(c in o or c in t for c in "()[]{}"):
        return _unit_issues_only(o, t, out)
    o_bad, o_counts = _bracket_state(o)
    t_bad, t_counts = _bracket_state(t)
    if t_bad and t_bad != o_bad:
        out.append(("bracket_unpaired",
                    "Ngoặc trong bản dịch bị lệch: " + t_bad
                    + " — đối chiếu bản gốc",
                    "dịch: " + _norm_ws(t)[:120]))
    elif sum(o_counts.values()) > sum(t_counts.values()) \
            and not o_bad and not t_bad:
        out.append(("bracket_missing",
                    "Bản gốc có "
                    + str(sum(o_counts.values()))
                    + " cặp ngoặc nhưng bản dịch chỉ còn "
                    + str(sum(t_counts.values()))
                    + " — nội dung trong ngoặc có thể bị mất",
                    "gốc: " + _norm_ws(o)[:120]))
    if re.search(r"\(\s*\)|\[\s*\]|\{\s*\}", t) \
            and not re.search(r"\(\s*\)|\[\s*\]|\{\s*\}", o):
        out.append(("bracket_missing",
                    "Bản dịch có ngoặc rỗng — nội dung trong ngoặc "
                    "có thể bị mất khi dịch",
                    "dịch: " + _norm_ws(t)[:120]))
    o_btok = [tok for content in _bracket_contents(o)
              for tok in _number_tokens(content)]
    t_btok = [tok for content in _bracket_contents(t)
              for tok in _number_tokens(content)]
    if o_btok and sum(o_counts.values()) == sum(t_counts.values()):
        # Chi bao khi so trong ngoac mat/thua so voi CA DOAN:
        # so doi ra ngoai/vao trong ngoac khi dich khong phai loi.
        miss_cand = _unmatched_numbers(o_btok, t_btok)
        extra_cand = _unmatched_numbers(t_btok, o_btok)
        missing_b = (_unmatched_numbers(miss_cand, _number_tokens(t))
                     if miss_cand else [])
        extra_b = (_unmatched_numbers(extra_cand, _number_tokens(o))
                   if extra_cand else [])
        if missing_b or extra_b:
            fmt = lambda toks: ", ".join(  # noqa: E731
                str(tok["values"][0]) + (tok.get("unit") or "")
                for tok in toks) or "(không có số)"
            out.append(("bracket_number",
                        "Số trong ngoặc lệch bản gốc: gốc có "
                        + fmt(o_btok) + ", bản dịch có "
                        + fmt(t_btok) + " — đối chiếu bản gốc",
                        "gốc: " + _norm_ws(o)[:120]))
    return _unit_issues_only(o, t, out)


def _unit_issues_only(o, t, out):
    o_pairs, t_pairs = unit_pairs(o), unit_pairs(t)
    if o_pairs != t_pairs:
        def fmt_pairs(c):
            return ", ".join(
                f"{v} {u}" for (v, u), n in sorted(c.items())
                for _ in range(n)) or "(không có)"
        missing = o_pairs - t_pairs
        extra = t_pairs - o_pairs
        # "1,11 te bao" thua so voi goc "1.11 x 10^6 cells": so va
        # chu cells deu co o goc, chi khac cach ghep cap so-don vi
        # (nhan truc hinh/chu thich) — khong phai lech lieu.
        o_num_vals = {v for v, _u in _numbers_in(o)} | {
            _canon_value(x) for x in
            re.findall(r"\d+(?:[.,]\d+)?", o)}
        for key in list(extra):
            v, u = key
            if u in ("tế bào", "bản sao") and v in o_num_vals \
                    and re.search(r"(?<!\w)(?:cells?|copies|copy)"
                                  r"(?!\w)", o, re.IGNORECASE):
                del extra[key]
        if not missing and not extra:
            return out
        parts = []
        if missing:
            parts.append("thiếu/đổi " + fmt_pairs(missing))
        if extra:
            parts.append("thừa/đổi thành " + fmt_pairs(extra))
        out.append(("unit_mismatch",
                    "Đơn vị lệch bản gốc (" + "; ".join(parts)
                    + ") — kiểm tra số + đơn vị/liều, app không tự "
                      "quy đổi",
                    "gốc: " + fmt_pairs(o_pairs)
                    + " · dịch: " + fmt_pairs(t_pairs)))
    else:
        o_stand, t_stand = _standalone_units(o), _standalone_units(t)
        if o_stand != t_stand:
            fmt_u = lambda c: ", ".join(  # noqa: E731
                u for u, n in sorted(c.items()) for _ in range(n)) \
                or "(không có)"
            out.append(("unit_mismatch",
                        "Đơn vị đứng riêng lệch bản gốc: gốc có "
                        + fmt_u(o_stand) + ", bản dịch có "
                        + fmt_u(t_stand) + " — đối chiếu bản gốc",
                        "gốc: " + _norm_ws(o)[:120]))
    return out


def bracket_unit_issues(segments, _prefiltered=False):
    rows = []
    for seg in segments or []:
        if not _prefiltered and not _eligible(seg):
            continue
        for kind, reason, detail in bracket_unit_issues_for(
                seg.get("orig"), seg.get("trans")):
            rows.append(_row(seg, kind, reason, detail))
    rows.sort(key=lambda r: (r["page"], r["seg_key"], r["kind"]))
    return rows


# ------------------------------------------------------------------ tổng kết

def collect_issues(segments):
    """Cả ba nhóm kiểm tra trên cùng danh mục segment."""
    eligible = [seg for seg in segments or [] if _eligible(seg)]
    return (leftover_english_issues(eligible, _prefiltered=True)
            + negation_scope_issues(eligible, _prefiltered=True)
            + bracket_unit_issues(eligible, _prefiltered=True))


def summary_counts(issues):
    counts = {}
    for issue in issues or []:
        kind = issue.get("kind") or "?"
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def summary_vi(issues):
    counts = summary_counts(issues)
    if not counts:
        return ("Không phát hiện chữ Anh sót, lệch phủ định/điều "
                "kiện/phạm vi, hay lệch ngoặc/đơn vị.")
    parts = [f"{n} {KIND_LABELS_VI.get(kind, kind)}"
             for kind, n in sorted(counts.items(),
                                   key=lambda kv: (-kv[1], kv[0]))]
    return (f"Phát hiện {sum(counts.values())} chỗ cần soát "
            f"chất lượng: " + " · ".join(parts) + ".")
