"""Test CONG KIEM TRA CHAT LUONG ban dich offline (app/offline_quality.py)
va cach app dung no (offline_mt.translate -> raise; translator -> giu block).

Cac "ban dich hong" duoi day la OUTPUT THAT cua mo hinh OPUS-MT (di vong
qua tieng Anh) do ngay 22/11/2026 (~/workspace/offline-mt-work/
pivot_ja.json, pivot_ja_v2.json) - bo kiem cu bao "dat" cho ban vi->en->ja
co URL + "250 インチ". Tat ca phai bi TU CHOI; ban dich dung phai DAT.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app import offline_mt as om  # noqa: E402
from app import offline_quality as oq  # noqa: E402
from app import translator as T  # noqa: E402

# fix45/heavy: ban dong goi co VinAI Translate (en<->vi) - test nay kiem logic
# M2M / che-so / cong kiem tra KHI KHONG co VinAI (thu tu VinAI: test_heavy_defaults).
om.vinai_available = lambda *a, **k: False
from app.error_codes import classify_exception  # noqa: E402
from app.medical import MEDICAL_GLOSSARY  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail if not ok else ''}")


JA = (
    "心不全は世界で6400万人以上が罹患している。"
    "アモキシシリンの通常の開始用量は500mgを1日3回、7日間である。"
    "クレアチニンクリアランスが30 mL/min未満の患者には12時間ごとに250 mgを投与する。"
    "高血圧(ICD-10 I10)は脳卒中のリスクを高める。"
)
VI = (
    "Suy tim ảnh hưởng đến hơn 64 triệu người trên thế giới. "
    "Liều khởi đầu thường dùng của amoxicillin là 500 mg, ngày uống ba lần trong 7 ngày. "
    "Bệnh nhân có độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi 12 giờ. "
    "Tăng huyết áp (ICD-10 I10) làm tăng nguy cơ đột quỵ."
)
EN = (
    "Heart failure affects more than 64 million people worldwide. The usual starting dose "
    "of amoxicillin is 500 mg three times a day for 7 days. Patients with creatinine "
    "clearance below 30 mL/min should receive 250 mg every 12 hours. Hypertension "
    "(ICD-10 I10) increases the risk of stroke."
)
GOOD_VI = (
    "Suy tim ảnh hưởng đến hơn 64 triệu người trên thế giới. Liều khởi đầu thông thường "
    "của amoxicillin là 500 mg, 3 lần mỗi ngày trong 7 ngày. Bệnh nhân có độ thanh thải "
    "creatinin dưới 30 mL/phút được dùng 250 mg mỗi 12 giờ. Tăng huyết áp (ICD-10 I10) "
    "làm tăng nguy cơ đột quỵ."
)
GOOD_JA = (
    "心不全は世界で6400万人以上に影響を及ぼしている。アモキシシリンの通常の開始用量は"
    "500mgで、1日3回、7日間服用する。クレアチニンクリアランスが30 mL/分未満の患者は"
    "12時間ごとに250 mgを使用すべきである。高血圧(ICD-10 I10)は脳卒中のリスクを高める。"
)
# --- output THAT, bi hong (22/11/2026)
BAD_JA_VI_1 = (
    "Suy tim đang ảnh hưởng đến hơn 1.7 triệu bệnh nhân ZQ trên toàn thế giới. Tốc độ bắt "
    "đầu bình thường của amoxicin là 500mg và 3 và 7. Quyền giải phóng Chrythin thực hiện "
    "30 mL/min mỗi 250 mg mỗi 22 giờ. Huyết áp cao. ICD-10 I10 - tăng nguy cơ đột quỵ."
)
BAD_JA_EN_2 = (
    "Heart failure is affecting more than three ZQ's worldwide. The normal start rate of "
    "amoxicin is for 500mg and 3 and 7 days. Chrythinin clearance administers 30 mL/min "
    "patients every 250 mg every eight hours. High blood pressure. ICD-10 I10 - It "
    "increases risk for stroke."
)
BAD_VI_JA_1 = (
    "心臓の機能不全は世界中の 64 万人以上の人々に影響を及ぼしています。 (2018年3月25日). "
    "http://www.oricon.co.jp/news/article/news/news/2017/ 2018年3月15日閲覧. ^ "
    '""アモキシリン"のいつもの開始は". 500 Mg,3度の飲酒の日 7 数日患者はクレチチンの'
    "放出バーを 30 mL 9 を使う 250 インチ 12 1時間血圧を上げる (ICD-10 I10) "
    "脳卒中の危険性を増加させる."
)
BAD_VI_JA_2 = (
    "心不全は , 世界中の 6400万人以上に影響を及ぼします。 (2018年3月25日). "
    "http://www.oricon.co.jp/news/article/news/news/2017/ 2018年3月15日閲覧. ^ "
    '""アモキシリン"のいつもの開始は". 500 Mg,三度飲む日付 7 数日患者はクレチチンの'
    "放出バーを 30 mL 9 を使う 250 インチ 12 何時間も血圧を上げる (ICD-10 I10) "
    "脳卒中の危険性を増加させる."
)


def has(probs, word):
    return any(word in p for p in probs)


# ------------------------------------------------------------------ 1. ban hong THAT -> tu choi
p = oq.validate(JA, BAD_JA_VI_1, "ja", "vi")
check("that ja->vi: 6400万 -> '1.7 triệu' bi bat", has(p, "6400万") and has(p, "1.7 triệu"), p)
check("that ja->vi: 12時間 -> '22 giờ' bi bat", has(p, "12") and has(p, "22"), p)
check("that ja->vi: ma che 'ZQ' lot ra bi bat", has(p, "mã che"), p)
check("that ja->vi: '1日3回' -> '3 và 7' (mat 'moi ngay') bi bat", has(p, ", 1"), p)
p = oq.validate(JA, BAD_JA_EN_2, "ja", "en")
check(
    "that ja->en: 'three ZQ's' (mat 6400万 + lot ma) bi bat", has(p, "6400万") and has(p, "ZQ"), p
)
for name, bad in (("lan 1", BAD_VI_JA_1), ("lan 2", BAD_VI_JA_2)):
    p = oq.validate(VI, bad, "vi", "ja")
    check(f"that vi->ja {name}: URL/ten mien bi bat", has(p, "URL") and has(p, "tên miền"), p)
    check(
        f"that vi->ja {name}: '^ \"' + 閲覧 (rac wiki) bi bat",
        has(p, "wiki") and has(p, "chú thích"),
        p,
    )
    check(
        f"that vi->ja {name}: '250 インチ' (mat mg) bi bat", has(p, "đơn vị") and has(p, "250"), p
    )
    check(f"that vi->ja {name}: ngay thang bia 2018/2017 bi bat", has(p, "2018"), p)
p = oq.validate(VI, BAD_VI_JA_1, "vi", "ja")
check("that vi->ja: '64 万' (= 640.000, sai thang) bi bat", has(p, "64 triệu"), p)

# --- output THAT tu tac vu opus-pairs (pairs_pivot_fr_base.json, ko_mask_debug.txt)
KO = (
    "전 세계적으로 6400만 명 이상이 심부전을 앓고 있다. 아목시실린의 일반적인 시작 용량은 "
    "500 mg을 하루 3회, 7일간 투여하는 것이다. 크레아티닌 청소율이 30 mL/min 미만인 환자는 "
    "12시간마다 250 mg을 투여해야 한다. 고혈압(ICD-10 I10)은 뇌졸중 위험을 높인다."
)
BAD_KO_EN_DOSE = (
    "Worldwide, more than 64 million suffer from heart failure. The usual starting dose of "
    "amoxicillin is 500 mg once daily for 3 and 7 days. Patients with a creatinine cleaning "
    "rate below 30 mL/min should be given 250 mg every 12 hours. High blood pressure "
    "(ICD-10 I10) increases stroke risk."
)
GOOD_KO_EN = (
    "More than 64 million people worldwide suffer from heart failure. The usual starting dose "
    "of amoxicillin is 500 mg three times a day for 7 days. Patients with a creatinine "
    "cleaning rate of less than 30 mL/min should be given 250 mg every 12 hours. High blood "
    "pressure (ICD-10 I10) increases the risk of stroke."
)
BAD_VI_FR = (
    "L'insuffisance cardiaque touche plus que les 64 millions dans le monde. Le début habituel "
    "de l'amoxicilline est 500 mg, la date de consommation trois fois en 7 jours. Le patient a "
    "une barre de créatiine inférieure 30 mL/250 mg par 12 maintenant. Augmenter la pression "
    "artérielle (ICD-10 I10) augmente le risque d'accident vasculaire cérébral."
)
ZH = (
    "心力衰竭影响着全球超过6400万人。阿莫西林的常用起始剂量为500 mg，每日3次，连用7天。"
    "肌酐清除率低于30 mL/min的患者应每12小时给予250 mg。高血压(ICD-10 I10)会增加中风的风险。"
)
BAD_ZH_EN_TERMS = (
    "Globally, more than 64 million suffer from heart failure. The commonly used starting dose "
    "for Amorim is 500 mg, with 3 per day and 7 days. Patients with a removal rate of less than "
    "30 mL/min should take 250 mg every 12 hours. High blood pressure (ICD-10 I10) increases "
    "the risk of stroke."
)
BAD_VI_ZH_M2M = (
    "58岁的女性患者患有2型糖尿病(ICD-10 E11.9)和HbA1c 8.2%。您的医生在饮食后每天两次处方 "
    "850 mg 的甲状腺素。血压测量为150/95 mmHg。4周后重新检查肾功能。"
)
VI2 = (
    "Bệnh nhân nữ 58 tuổi bị đái tháo đường típ 2 (ICD-10 E11.9) với HbA1c 8,2%. Bác sĩ kê "
    "metformin 850 mg hai lần mỗi ngày sau ăn. Huyết áp đo được là 150/95 mmHg. Tái khám "
    "sau 4 tuần để kiểm tra chức năng thận."
)
p = oq.validate(KO, BAD_KO_EN_DOSE, "ko", "en")
check("that ko->en: '3회/ngay, 7 ngay' -> 'once daily for 3 and 7 days' bi bat", has(p, "liều"), p)
p = oq.validate(KO, GOOD_KO_EN, "ko", "en")
check("that ko->en (ban big, dung nghia) DAT", p == [], p)
p = oq.validate(VI, BAD_VI_FR, "vi", "fr")
check("that vi->en->fr cau 3 sai nghia ('par 12 maintenant') bi bat", has(p, "liều"), p)
p = oq.validate(ZH, BAD_ZH_EN_TERMS, "zh", "en")
check("that zh->en: amoxicillin -> 'Amorim' bi bat (chang ->en)", has(p, "amoxicillin"), p)
check("that zh->en: '3 per day and 7 days' bi bat", has(p, "liều"), p)
p = oq.validate(VI2, BAD_VI_ZH_M2M, "vi", "zh")
check("that M2M100 vi->zh: metformin -> 甲状腺素 (thyroxine) bi bat", has(p, "metformin"), p)

# ------------------------------------------------------------------ 2. ban dung -> dat
T_MED = {k.lower(): v for k, v in MEDICAL_GLOSSARY.items()}
for name, s, o, a, b, terms in (
    ("ja->vi", JA, GOOD_VI, "ja", "vi", None),
    ("ja->en", JA, EN, "ja", "en", None),
    ("vi->ja", VI, GOOD_JA, "vi", "ja", None),
    ("vi->en", VI, EN, "vi", "en", None),
    ("en->vi + tu dien y khoa", EN, GOOD_VI, "en", "vi", T_MED),
    ("en->ja", EN, GOOD_JA, "en", "ja", None),
):
    p = oq.validate(s, o, a, b, terms=terms)
    check(f"ban dich dung {name} DAT", p == [], p)

# ------------------------------------------------------------------ 3. truong hop bien
cases_ok = [
    ("'ba lần' -> 3回", "Ngày uống ba lần.", "1日3回服用する。", "vi", "ja"),
    ("thap phan 4,0 (Viet) = 4.0 (Anh)", "Kali 4,0 mmol/L.", "Potassium 4.0 mmol/L.", "vi", "en"),
    ("percent -> %", "It falls by 20 percent.", "Giảm 20%.", "en", "vi"),
    ("so thu tu 1st -> 'thứ 1'", "The 1st dose.", "Liều thứ 1.", "en", "vi"),
    ("so toan goc ５００ｍｇ", "500 mg daily.", "１日５００ｍｇ。", "en", "ja"),
    ("64 million -> 6400万", "64 million people.", "6400万人。", "en", "ja"),
    ("1,000 (Anh) = 1.000 (Viet)", "About 1,000 patients.", "Khoảng 1.000 bệnh nhân.", "en", "vi"),
    (
        "58-year-old (khong phai ma)",
        "Bệnh nhân nữ 58 tuổi.",
        "A 58-year-old female patient.",
        "vi",
        "en",
    ),
    ("2-4 weeks", "Double every 2-4 weeks.", "Tăng gấp đôi mỗi 2-4 tuần.", "en", "vi"),
    ("毫克 = mg (tieng Trung chuan)", "Dùng 500 mg.", "服用500毫克。", "vi", "zh"),
    ("64 백만 = 64 triệu", "Hơn 64 triệu người.", "64 백만 명 이상.", "vi", "ko"),
]
for name, s, o, a, b in cases_ok:
    p = oq.validate(s, o, a, b)
    check(f"bien DAT: {name}", p == [], p)
cases_bad = [
    ("mat so", "Give 250 mg.", "Dùng thuốc.", "en", "vi", "số"),
    (
        "chu so 3 -> chu 'ba' (sach y khoa giu chu so)",
        "Take 3 tablets.",
        "Uống ba viên.",
        "en",
        "vi",
        "số",
    ),
    ("doi so 12 -> 21", "Every 12 hours.", "Mỗi 21 giờ.", "en", "vi", "số"),
    ("mg -> g", "Give 250 mg.", "Dùng 250 g.", "en", "vi", "đơn vị"),
    ("ma I50.9 -> I50. 9", "Code I50.9.", "Mã I50. 9.", "en", "vi", "mã"),
    ("chua dich (con kana)", "心不全です。", "心不全 là bệnh.", "ja", "vi", "chưa dịch"),
    ("vi->ja ra chu Latin", "Suy tim là bệnh.", "Heart failure.", "vi", "ja", "không có chữ Nhật"),
    ("lap tu", "Heart failure.", "suy tim tim tim tim tim", "en", "vi", "lặp"),
    ("placeholder __SD0__ lot", "Take it.", "Uống __SD0__ đi.", "en", "vi", "mã che"),
    (
        "do dai bat thuong",
        "Heart failure is a common chronic disease in adults.",
        "Suy.",
        "en",
        "vi",
        "độ dài",
    ),
]
for name, s, o, a, b, word in cases_bad:
    p = oq.validate(s, o, a, b)
    check(f"bien TU CHOI: {name}", has(p, word), p)
check(
    "'triệu chứng' KHONG phai thang so (2019 triệu chứng)",
    oq.validate("In 2019 symptoms rose.", "Năm 2019 triệu chứng tăng.", "en", "vi") == [],
    oq.validate("In 2019 symptoms rose.", "Năm 2019 triệu chứng tăng.", "en", "vi"),
)
p = oq.validate(
    "Bác sĩ kê metformin 850 mg.", "Le médecin prescrit 850 mg de méthformine.", "vi", "fr"
)
check("that M2M100 vi->fr: metformin -> 'méthformine' bi bat", has(p, "tên thuốc"), p)
p = oq.validate(
    "Bác sĩ kê metformin 850 mg.", "Le médecin prescrit la metformine 850 mg.", "vi", "fr"
)
check("vi->fr: metformin -> 'metformine' (dung chinh ta Phap) DAT", p == [], p)
p = oq.validate("Heart failure is common.", "Bệnh tim là phổ biến.", "en", "vi", terms=T_MED)
check("thieu thuat ngu tu dien (heart failure -> suy tim) bi bat", has(p, "suy tim"), p)

# ------------------------------------------------------------------ 4. hien so co thang
for v, d, want in (
    (64e6, "vi", "64 triệu"),
    (64e6, "en", "64 million"),
    (64e6, "ja", "6400万"),
    (64e6, "zh-CN", "6400万"),
    (64e6, "ko", "6400만"),
    (1.7e6, "vi", "1,7 triệu"),
    (3e8, "ja", "3億"),
):
    got = oq.render_scaled(v, d)
    check(f"render_scaled {v:g} {d} = {want}", got == want, got)
m = om._Masker("x")
masked = m.mask_scaled("世界で6400万人以上", "vi")
check(
    "mask_scaled: 6400万 -> ma, tra lai '64 triệu' (vi)",
    "6400万" not in masked and m.unmask(masked).endswith("64 triệu人以上"),
    f"{masked!r} -> {m.unmask(masked)!r}",
)

# ------------------------------------------------------------------ 5. offline_mt.translate: KHONG BAO GIO tra ban sai
calls = []


def fake_impl(text, src, dst, terms=None, allow_download=True, strict=False, scaled=True):
    calls.append((strict, scaled))
    return GOOD_VI if strict else BAD_JA_VI_1


with patch.object(om, "_translate_impl", side_effect=fake_impl):
    out = om.translate(JA, "ja", "vi")
check(
    "lan 1 hong -> tu dich lai che chat (strict) -> tra ban DAT",
    out == GOOD_VI and calls == [(False, True), (False, False), (True, True)],
    f"calls={calls}",
)
calls.clear()
with patch.object(om, "_translate_impl", side_effect=lambda *a, **k: BAD_VI_JA_1):
    try:
        om.translate(VI, "vi", "ja")
        raised = None
    except om.OfflineQualityError as e:
        raised = e
check(
    "2 lan deu hong -> raise OfflineQualityError (khong tra ban sai)",
    raised is not None and raised.problems and raised.output == BAD_VI_JA_1,
    repr(raised),
)
check(
    "OfflineQualityError -> ma loi E-TR-04 (khong phai loi mang)",
    raised is not None and classify_exception(raised)[0] == "E-TR-04",
    classify_exception(raised) if raised else "",
)

# ------------------------------------------------------------------ 6. translator: block KHONG duoc coi la xong
with _isolate.tempdir() as d:
    settings = {"translate_provider": "google", "translate_delay": 0, "offline_only": True}
    tm = T.TranslationMemory(os.path.join(d, "tm.db"))
    tr = T.Translator(settings=settings, tm=tm)
    err = om.OfflineQualityError("Bản dịch offline không đạt kiểm tra", problems=["mất/sai số: 12"])
    with (
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T, "_argos_translate", side_effect=err),
    ):
        try:
            res = tr.translate_paragraph("Give 250 mg every 12 hours.", "en", "vi", {}, "medical")
            failed = False
        except Exception as e:  # noqa: BLE001
            res, failed = str(e), True
    cached = None
    try:
        cached = tm.get("Give 250 mg every 12 hours.", "en", "vi", "argos")
    except Exception:  # noqa: BLE001
        try:
            cached = tm.get("Give 250 mg every 12 hours.", "en", "vi")
        except Exception:  # noqa: BLE001
            cached = None
check(
    "translator: offline bi tu choi -> doan LOI (vao hang doi dich lai), khong tra ban sai",
    failed and "E-TR-04" in res or (failed and "không đạt" in res),
    res,
)
check("translator: ban bi tu choi KHONG luu bo nho dich", not cached, repr(cached))

with _isolate.tempdir() as d:
    settings = {"translate_provider": "google", "translate_delay": 0}
    tr = T.Translator(settings=settings, tm=T.TranslationMemory(os.path.join(d, "tm.db")))
    with (
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(
            T, "_google_translate", side_effect=lambda t, s, d2: "Dùng 250 mg mỗi 12 giờ."
        ),
        patch.object(T, "_argos_translate", side_effect=AssertionError("khong duoc goi")),
    ):
        out = tr.translate_raw("Give 250 mg every 12 hours.", "en", "vi")
check("online dung duoc -> khong dung offline", out == "Dùng 250 mg mỗi 12 giờ.", out)

# ------------------------------------------------------------------ 7. mo hinh THAT (neu co tren may)
if om.libraries_available() and om.find_model("en", "vi"):
    TXT = (
        "Heart failure affects more than 64 million people worldwide. Patients with a "
        "creatinine clearance below 30 mL/min should receive 250 mg every 12 hours "
        "(ICD-10 I50.9)."
    )
    try:
        out = om.translate(TXT, "en", "vi", terms=T_MED, allow_download=False)
        probs = oq.validate(TXT, out, "en", "vi", terms=T_MED)
        check("THAT en->vi: ban dich qua cong kiem tra (0 loi)", probs == [], f"{out!r} {probs}")
        check("THAT en->vi: '64 million' -> '64 triệu'", "64 triệu" in out, out)
        print("   output:", out)
    except om.OfflineQualityError as e:
        check("THAT en->vi: ban dich qua cong kiem tra", False, f"{e.problems} {e.output!r}")
else:
    print("[BO QUA] khong co mo hinh en->vi tren may")

# ------------------------------------------------------------------ 8. kiem NGHIA (v1.6.6, ban dich THAT)
# tests/real/offline_semantic_cases.json: 8 ban SAI NGHIA + 14 ban DUNG la
# output THAT cua M2M100/OPUS/MADLAD do 22/11/2026 (nhan doc tay), + van ban
# song song do nguoi viet o 6 ngon ngu.
import itertools  # noqa: E402
import json  # noqa: E402

with open(
    os.path.join(ROOT, "tests", "real", "offline_semantic_cases.json"), encoding="utf-8"
) as f:
    CASES = json.load(f)


def _gate(src_text, out, a, b):
    return oq.validate(src_text, oq.repair(out, src_text, a, b), a, b)


for c in CASES["bad"]:
    p = _gate(c["src_text"], c["out"], c["src"], c["dst"])
    check(f"SAI NGHIA that #{c['id']} {c['src']}->{c['dst']} bi tu choi", bool(p), c["out"][:90])
for c in CASES["good"]:
    p = _gate(c["src_text"], c["out"], c["src"], c["dst"])
    check(f"ban DUNG that #{c['id']} {c['src']}->{c['dst']} dat", p == [], f"{p} {c['out'][:90]}")
H = CASES["human_parallel"]
fp = []
for a, b in itertools.permutations(H, 2):
    for i in range(2):
        p = _gate(H[a][i], H[b][i], a, b)
        if p:
            fp.append((a, b, i, p))
check("60 cap van ban NGUOI VIET (6 ngon ngu) -> 0 bao nham", not fp, str(fp[:3]))

# Tung loi that, kiem rieng (thong diep dung loai loi)
p = _gate(H["fr"][0], "Thiếu " + H["vi"][0][:1].lower() + H["vi"][0][1:], "fr", "vi")
check("'Thiếu suy tim' (them y thieu hut) -> loi phu dinh", any("phủ định" in x for x in p), p)
p = _gate(H["en"][1], H["vi"][1].replace("58 tuổi", "58-year-old"), "en", "vi")
check("'58-year-old' sot trong ban Viet -> con chu chua dich", any("chưa dịch" in x for x in p), p)
p = _gate(H["en"][0], H["vi"][0].replace("hơn 64 triệu người", "hơn người 64 triệu"), "en", "vi")
check("'hơn người 64 triệu' -> sai trat tu so", any("trật tự" in x for x in p), p)
p = _gate(H["vi"][1], H["en"][1].replace("type 2 diabetes", "2 diabetes"), "vi", "en")
check("'a 2 diabetes' (mat chu type) -> loi type", any("type" in x for x in p), p)
p = _gate(H["fr"][1], H["vi"][1].replace("Huyết áp", "Áp suất máu"), "fr", "vi")
check(
    "'Áp suất máu' (sai thuat ngu huyet ap) -> loi thuat ngu", any("thuật ngữ" in x for x in p), p
)
# phu dinh BI MAT
p = oq.validate("The patient does not have diabetes.", "Bệnh nhân có đái tháo đường.", "en", "vi")
check(
    "mat y phu dinh ('does not' -> khong co 'không') -> tu choi",
    any("mất ý phủ định" in x for x in p),
    p,
)
p = oq.validate(
    "The patient does not have diabetes.", "Bệnh nhân không bị đái tháo đường.", "en", "vi"
)
check("giu y phu dinh -> dat", p == [], p)
# cum co chu phu dinh nhung KHONG phu dinh
p = oq.validate(
    "Iron deficiency anemia is common.", "Thiếu máu do thiếu sắt thường gặp.", "en", "vi"
)
check("'thiếu máu do thiếu sắt' (nguon co 'deficiency') -> dat", p == [], p)
p = oq.validate("Air pollution harms the lungs.", "Ô nhiễm không khí gây hại cho phổi.", "en", "vi")
check("'không khí' khong phai phu dinh -> dat", p == [], p)
p = oq.validate("L'insuffisance rénale est grave.", "Suy thận là nghiêm trọng.", "fr", "vi")
check("'insuffisance rénale' (thuat ngu co chu thieu) -> 'Suy thận' dat", p == [], p)
# tieng Phap DUNG khong bi coi la 'lan chu Viet' (loi cu: 'é')
p = oq.validate(H["en"][0], H["fr"][0], "en", "fr")
check("ban Phap co 'é/è/à' khong bi coi la lan chu Viet", p == [], p)
p = oq.validate(
    "Hypertension increases risk.", "L'hypertension augmente le risque của.", "en", "fr"
)
check("ban Phap lan chu RIENG tieng Viet ('của') -> tu choi", bool(p), p)

# Sua trat tu thuat ngu (tat dinh, khong doi nghia)
r = oq.repair("Bệnh nhân có loại 2 đái tháo đường.", "type 2 diabetes", "en", "vi")
check("repair: 'loại 2 đái tháo đường' -> 'đái tháo đường típ 2'", "đái tháo đường típ 2" in r, r)
r = oq.repair("Bệnh nhân bị tiểu đường loại 2.", "type 2 diabetes", "en", "vi")
check("repair: 'tiểu đường loại 2' -> 'tiểu đường típ 2'", "tiểu đường típ 2" in r, r)
r = oq.repair("BNP trên 100 pg / ml.", "BNP above 100 pg/mL.", "en", "vi")
check("repair: 'pg / ml' -> 'pg/mL' (lay dung cach viet ban goc)", "100 pg/mL" in r, r)
r = oq.repair("Loại 2 là phổ biến.", "Type 2 is common.", "en", "vi")
check("repair: 'loại 2' khong canh ten benh -> giu nguyen", r == "Loại 2 là phổ biến.", r)
from app.medical import apply_medical_glossary  # noqa: E402

g = apply_medical_glossary("A woman with type 2 diabetes. Diabetes type 1, heart failure.")
check(
    "tu dien: 'type 2 diabetes' -> 'đái tháo đường típ 2' (ca 2 trat tu)",
    "đái tháo đường típ 2" in g and "Đái tháo đường típ 1" in g and "type" not in g,
    g,
)

# Dich nguoc (luoi chan rac)
check(
    "chrF giong het = 100",
    round(oq.chrf("abc def", "abc def"), 1) == 100.0,
    oq.chrf("abc def", "abc def"),
)
p = oq.roundtrip_problems(H["en"][0], "The cat sat on the mat and sang a song about the sea.", "en")
check("dich nguoc lac de (rac) -> tu choi", any("chrF" in x for x in p), p)
# Bao nham THAT da gap (22/11/2026): cau ngan dich dung, dich nguoc lech chu
p = oq.roundtrip_problems("The patient has edema.", "He's got a swelling.", "en")
check("cau ngan: 'He's got a swelling.' (dich nguoc ban DUNG) -> khong tu choi", p == [], p)
# Bao nham THAT (rt_human.json): nguon Trung, ban Nhat DUNG, chrF dich nguoc 22.2
p = oq.roundtrip_problems(H["zh"][0], H["zh"][0][:12] + "。" * 4 + "。", "zh")
check("nguon CJK: khong dung nguong chrF (khong tach duoc dung/sai)", p == [], p)
check("nguon CJK: _translate_checked khong dich nguoc", not oq.roundtrip_applies("ja"), "")
p = oq.roundtrip_problems(H["en"][0], H["en"][0].replace("affects", "does not affect"), "en")
check("dich nguoc co phu dinh ma goc khong co -> tu choi", any("phủ định" in x for x in p), p)
p = oq.roundtrip_problems(H["en"][0], H["en"][0], "en")
check("dich nguoc dung -> dat", p == [], p)

# _translate_checked: dich nguoc rac -> KHONG tra ban dich (raise E-TR-04)
GOOD_VI = H["vi"][0]
with (
    patch.object(om, "_translate_impl", side_effect=lambda *a, **k: GOOD_VI),
    patch.object(om, "back_translate", side_effect=lambda *a, **k: ("Nothing to see here.", ())),
):
    try:
        om._translate_checked(H["en"][0], "en", "vi", None, False, plans=[(("en", "vi", "argos"),)])
        rt_raised = None
    except om.OfflineQualityError as e:
        rt_raised = e
check("_translate_checked: dich nguoc rac -> raise E-TR-04", rt_raised is not None, repr(rt_raised))
with (
    patch.object(om, "_translate_impl", side_effect=lambda *a, **k: GOOD_VI),
    patch.object(om, "back_translate", side_effect=lambda *a, **k: (H["en"][0], ())),
):
    o = om._translate_checked(H["en"][0], "en", "vi", None, False, plans=[(("en", "vi", "argos"),)])
check("_translate_checked: dich nguoc khop -> tra ban dich", o == GOOD_VI, o)
with (
    patch.object(om, "_translate_impl", side_effect=lambda *a, **k: GOOD_VI),
    patch.object(om, "back_translate", side_effect=lambda *a, **k: (None, None)),
):
    o = om._translate_checked(H["en"][0], "en", "vi", None, False, plans=[(("en", "vi", "argos"),)])
check("_translate_checked: khong co mo hinh dich nguoc -> dung kiem tra tinh", o == GOOD_VI, o)

# ------------------------------------------------------------------ 9. do trung thuc: offline KHONG BAO GIO la ban cuoi am tham
PARA = "Give 250 mg every 12 hours."
with _isolate.tempdir() as d:
    settings = {"translate_provider": "google", "translate_delay": 0}
    tm = T.TranslationMemory(os.path.join(d, "tm.db"))
    tr = T.Translator(settings=settings, tm=tm)
    with (
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T, "_google_translate", side_effect=RuntimeError("mat mang")),
        patch.object(T, "_argos_translate", side_effect=lambda *a, **k: "Dùng 250 mg mỗi 12 giờ."),
    ):
        o1 = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
    check(
        "mat mang -> dich offline + danh dau offline",
        tr.last_was_offline and tr.offline_count == 1,
        (o1, tr.offline_count),
    )
    # Online van chan (cooldown) -> dung lai ban offline trong cache, KHONG dich lai offline
    for p_ in ("google", "libretranslate"):
        tr.cooldown.mark_blocked(p_, seconds=600)
    with patch.object(T, "_argos_translate", side_effect=AssertionError("khong duoc dich lai")):
        o2 = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
    check(
        "online con chan -> dung lai ban offline (van danh dau offline)",
        o2 == o1 and tr.last_was_offline and tr.offline_count == 2,
        (o2, tr.offline_count),
    )
    # Online tro lai -> TU NANG CAP len ban online (cache offline o khoa rieng)
    tr.cooldown = T.ProviderCooldown(disk=False)
    with (
        patch.object(
            T, "_google_translate", side_effect=lambda t, s, d2: "Cho dùng 250 mg mỗi 12 giờ."
        ),
        patch.object(T, "_argos_translate", side_effect=AssertionError("khong duoc goi")),
    ):
        o3 = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
    check(
        "online tro lai -> dich lai online, het danh dau offline",
        o3 == "Cho dùng 250 mg mỗi 12 giờ." and not tr.last_was_offline and tr.offline_count == 2,
        (o3, tr.offline_count),
    )
    # Online loi giua chung khi da co ban offline -> dung lai ban offline, khong dich lai offline
    tm2 = T.TranslationMemory(os.path.join(d, "tm2.db"))
    tr2 = T.Translator(settings=settings, tm=tm2)
    tm2.put(PARA, o1, "en", "vi", "general", {}, False, "argos")
    with (
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T, "_google_translate", side_effect=RuntimeError("mat mang")),
        patch.object(T, "_argos_translate", side_effect=AssertionError("khong duoc dich lai")),
    ):
        o4 = tr2.translate_paragraph(PARA, "en", "vi", {}, "general")
    check(
        "thu nang cap that bai -> dung lai ban offline + van danh dau",
        o4 == o1 and tr2.last_was_offline,
        o4,
    )

# Bao cao PDF + QA: khoi offline duoc ghi ro, khong tinh 'xong'
from app import pdf_translate as PT  # noqa: E402
from app.quality import format_report, quality_report  # noqa: E402


class _FakeTr:
    offline_count = 0

    def translate_paragraph(self, text, src, dst, glossary, specialty):
        self.offline_count += 1
        return "bản dịch"


rep = {"warnings": []}
PT._translate_one(_FakeTr(), "x", "en", "vi", {}, "general", rep, "Trang 1: b0")
check(
    "PDF: khoi dich offline -> canh bao 'dịch offline — nên dịch lại online'",
    rep.get("offline_blocks") == 1 and PT.OFFLINE_MARK in rep["warnings"][0],
    rep,
)
check(
    "PDF: bao cao bo cuc ghi so khoi offline",
    "nên dịch lại online"
    in PT.format_layout_report(
        {
            "src": "a.pdf",
            "pages": 1,
            "translated_blocks": 1,
            "skipped_blocks": 0,
            "offline_blocks": 1,
            "warnings": [],
        }
    ),
    "",
)
qr = quality_report(
    [
        {
            "page_no": 0,
            "ocr_conf": 99,
            "orig": "Hello world there",
            "trans": "Xin chào thế giới",
            "warnings": [],
            "offline": 2,
        }
    ]
)
check(
    "QA: trang co doan offline -> khong XUAT SAC + dong 'nên dịch lại online'",
    qr["level"] != "XUAT SAC"
    and qr["offline_paragraphs"] == 2
    and "nên dịch lại online" in format_report(qr),
    qr,
)

# ---- fix42 (23/11/2026): ban dich THAT cua M2M lot cong cu.
_SRC42 = (
    "Patients with a creatinine clearance below 30 mL/min should receive 250 mg every 12 hours, "
    "and serum potassium should be kept at 4.0 to 5.0 mmol/L. Diastolic dysfunction impairs "
    "ventricular filling. Hypertension (ICD-10 I10) increases the risk of stroke."
)
_OUT42 = (
    "Bệnh nhân có độ thanh thải creatinin dưới 30 mL/phút nên nhận 250 mg mỗi 12 giờ, và kali "
    "huyết thanh nên được giữ ở mức 4.0 đến 5.0 mmol/l. Rối loạn chức năng tâm trương Đánh giá "
    "đổ đầy thất Tăng huyết áp (ICD-10 I10) làm tăng nguy cơ đột quỵ."
)
check(
    "fix42: ban that M2M gop cau (mat dau cham) bi tu choi",
    any("câu" in p and "bản gốc" in p for p in oq.validate(_SRC42, _OUT42, "en", "vi")),
    str(oq.validate(_SRC42, _OUT42, "en", "vi")),
)
_S64 = "Heart failure affects more than 64 million people worldwide."
for bad in (
    "Suy tim ảnh hưởng đến nhiều người hơn 64 triệu trên toàn thế giới.",
    "Suy tim ảnh hưởng đến người hơn 64 triệu.",
):
    check(
        f"fix42: '{bad[24:52]}' sai trat tu so bi tu choi", bool(oq.validate(_S64, bad, "en", "vi"))
    )
for good in (
    "Suy tim ảnh hưởng đến hơn 64 triệu người trên toàn thế giới.",
    "Suy tim ảnh hưởng tới trên 64 triệu người trên khắp thế giới.",
):
    check(f"fix42: '{good[24:56]}' dung -> dat", oq.validate(_S64, good, "en", "vi") == [])
check(
    "fix42: '2 million in 2020' (khong co danh tu dem) khong bao nham",
    oq.validate(
        "Sales reached 2 million in 2020.", "Doanh số đạt 2 triệu vào năm 2020.", "en", "vi"
    )
    == [],
)
check(
    "fix42: chu viet tat Dr./e.g./Fig. khong lam dem cau sai",
    oq.sentence_problems(
        "Dr. Smith gave aspirin, e.g. 100 mg daily. See Fig. 2.",
        "Bác sĩ Smith cho aspirin, ví dụ 100 mg mỗi ngày. Xem Hình 2.",
        "en",
        "vi",
    )
    == [],
)
check(
    "fix42: 1 cau goc -> khong xet so cau",
    oq.sentence_problems("Take it.", "Uống nó", "en", "vi") == [],
)
check(
    "fix42: ban dich nhieu cau hon (tach cau) khong bi bao",
    oq.sentence_problems("A b c. D e f.", "A b. C d. E f.", "en", "vi") == [],
)
# Kiem on dinh cau thieu ngu canh (khong can mo hinh: run gia).
_m = om._Masker("x")
_k = [_m._put_term("rối loạn chức năng tâm trương"), _m._put_term("đổ đầy thất")]
_in = [f"{_k[0]} impairs {_k[1]}."]
check(
    "fix42: cau thieu ngu canh, 2 bien the khac nhau -> khong on dinh",
    bool(
        om._starved_unstable(
            _in,
            [f"{_k[0]} Đánh giá {_k[1]}"],
            _m,
            "en",
            lambda b: [f"{_k[0]} sẽ thay đổi {_k[1]}."],
        )
    ),
)
check(
    "fix42: 2 bien the giong nhau nhung lan 1 (du ngu canh) khong xac nhan -> khong on dinh",
    bool(
        om._starved_unstable(
            _in,
            [f"{_k[0]} phá hoại {_k[1]}."],
            _m,
            "en",
            lambda b: [f"{_k[0]} phá hoại {_k[1]}."],
            ["Rối loạn tâm lý tâm thu làm tê liệt ống thông khí."],
        )
    ),
)
check(
    "fix42: on dinh + lan 1 xac nhan -> chap nhan",
    om._starved_unstable(
        [f"{_k[0]} reduces {_k[1]}."],
        [f"{_k[0]} làm giảm {_k[1]}."],
        _m,
        "en",
        lambda b: [f"{_k[0]} giảm {_k[1]}."],
        ["Rối loạn chức năng diastolic làm giảm việc lấp đầy ventricular."],
    )
    == [],
)
check(
    "fix42: cau du ngu canh (>2 tu) khong bi kiem",
    om._starved_unstable(
        [f"Patients with {_k[0]} often need careful {_k[1]}."], ["x"], _m, "en", lambda b: 1 / 0
    )
    == [],
)
check("fix42: tra dau ket cau bi mat", om._restore_end_punct("Take it.", "Uống nó") == "Uống nó.")
check(
    "fix42: khong them dau khi da co",
    om._restore_end_punct("Is it?", "Phải không?") == "Phải không?",
)
check(
    "fix42: cau goc khong co dau -> giu nguyen",
    om._restore_end_punct("Table 1", "Bảng 1") == "Bảng 1",
)

# ---------------------------------------------------------------- n6 D6: ky hieu
# Output THAT cua mo hinh (realfix C symbol_measure.jsonl, 2026-11-25): OPUS
# en->vi lam mat < ≤ ≥ ± µ; cong cu cho qua 8/14 ca. tc-big fr->en: "<" -> ".".
print("== n6 D6: cong kiem tra ky hieu < > ≤ ≥ ± × µ ° % ==")
_SYM_BAD = [
    ("HbA1c < 7,0%", "HbA1c . 7,0%", "fr", "en"),
    ("CrCl < 30 mL/min", "CrCl . 30 mL/min", "fr", "en"),
    ("Start treatment if systolic blood pressure is ≥ 140 mmHg.",
     "Bắt đầu điều trị nếu huyết áp tâm thu ở mức 140 mmHg.", "en", "vi"),
    ("The mean age was 54 ± 12 years.", "Tuổi trung bình là 54 tuổi 12 năm.", "en", "vi"),
    ("Children < 2 years should not receive this drug.",
     "Trẻ em không nên nhận thuốc này trong 2 năm.", "en", "vi"),
    ("Blood pressure ≤ 130/80 mmHg is the goal in diabetes.",
     "Huyết áp 130/80 mmHg là mục tiêu của bệnh tiểu đường.", "en", "vi"),
    ("Give vitamin B12 1000 µg intramuscularly once a month.",
     "Tiêm bắp vitamin B12 1000 mg mỗi tháng một lần.", "en", "vi"),
    ("Potassium > 5.5 mmol/L is hyperkalaemia.", "Kali < 5,5 mmol/L là tăng kali máu.", "en", "vi"),
]
for _s, _o, _a, _b in _SYM_BAD:
    _p = oq.validate(_s, _o, _a, _b)
    check(f"D6 chan mat/dao ky hieu: {_s[:40]!r}", any("ký hiệu" in x for x in _p), str(_p))
_SYM_OK = [
    ("Target HbA1c < 7.0% in most adults.", "Mục tiêu HbA1c < 7,0% ở hầu hết người lớn."),
    ("A fasting glucose ≥ 126 mg/dL confirms it.", "Đường huyết lúc đói >= 126 mg/dL xác nhận."),
    ("Give 1000 µg once a month.", "Dùng 1000 mcg mỗi tháng một lần."),
    ("Give 1000 µg once a month.", "Dùng 1000 μg mỗi tháng một lần."),
    ("The mean age was 54 ± 12 years.", "Tuổi trung bình là 54 +/- 12 tuổi."),
    ("Store at 2-8 °C.", "Bảo quản ở 2-8 độ C."),
    ("Fever is a temperature > 38.0 ℃.", "Sốt là nhiệt độ > 38,0 °C."),
    ("Sensitivity was 92%.", "Độ nhạy là 92 phần trăm."),
    ("Platelets < 50 × 10^9/L.", "Tiểu cầu < 50 x 10^9/L."),
    ("Troponin > 99th percentile.", "Troponin > bách phân vị thứ 99."),
    ("Step 1 -> step 2.", "Bước 1 → bước 2."),
]
for _s, _o in _SYM_OK:
    check(f"D6 khong chan oan: {_s[:40]!r}", oq.symbol_problems(_s, _o) == [],
          str(oq.symbol_problems(_s, _o)))
check("D6 chu 'dưới' KHONG thay duoc '<' (tranh che loi)",
      oq.symbol_problems("HbA1c < 7%", "HbA1c dưới 7%") != [])

# ---------------------------------------------------------------- n6 D7: tu vung
print("== n6 D7: kiem tu vung ky hieu khi cai mo hinh ==")
try:
    import json as _json

    import sentencepiece as _spm

    with _isolate.tempdir() as _d:
        _corpus = os.path.join(_d, "c.txt")
        with open(_corpus, "w", encoding="utf-8") as _f:
            for _i in range(300):
                _f.write(f"dose {_i} mg every {_i % 24} hours with water and food {_i * 7}\n")
                _f.write("the patient was treated in the hospital for heart failure\n")
        for _tag, _extra in (("thieu", ""), ("du", "<>≤≥±µ°%")):
            _md = os.path.join(_d, _tag)
            os.makedirs(os.path.join(_md, "model"))
            _spm.SentencePieceTrainer.train(
                input=_corpus, model_prefix=os.path.join(_md, "sp"), vocab_size=120,
                user_defined_symbols=list(_extra) if _extra else [], character_coverage=1.0,
                minloglevel=2,
            )
            os.replace(os.path.join(_md, "sp.model"), os.path.join(_md, "sentencepiece.model"))
            _sp = _spm.SentencePieceProcessor(model_file=os.path.join(_md, "sentencepiece.model"))
            _voc = [_sp.id_to_piece(i) for i in range(_sp.get_piece_size())]
            if not _extra:  # mo phong tc-big: tu vung CT2 khong co manh ky hieu
                _voc = [v for v in _voc if not any(c in v for c in "<>≤≥±µμ°%")]
            with open(os.path.join(_md, "model", "shared_vocabulary.json"), "w",
                      encoding="utf-8") as _f:
                _json.dump(_voc, _f)
            with open(os.path.join(_md, "metadata.json"), "w", encoding="utf-8") as _f:
                _json.dump({"from_code": "fr", "to_code": "en"}, _f)
        _g1 = om.record_symbol_gaps(os.path.join(_d, "thieu"))
        _g2 = om.record_symbol_gaps(os.path.join(_d, "du"))
        check("D7 mo hinh thieu '<' -> bao thieu", _g1 and "<" in _g1["target"], str(_g1))
        check("D7 mo hinh du ky hieu -> khong thieu", _g2 == {"source": [], "target": []}, str(_g2))
        with open(os.path.join(_d, "thieu", "metadata.json"), encoding="utf-8") as _f:
            _meta = _json.load(_f)
        check("D7 ghi symbol_gaps vao metadata.json, giu khoa cu",
              _meta.get("from_code") == "fr" and "<" in _meta["symbol_gaps"]["target"], str(_meta))
        check("D7 thu muc khong phai mo hinh -> None (khong vo)",
              om.vocab_symbol_gaps(os.path.join(_d, "khongco")) is None)
except ImportError as _e:
    check("D7 can sentencepiece", False, repr(_e))
_REAL = [p for p in (os.path.join(ROOT, "offline_models", "en_vi"),) if os.path.isdir(p)]
for _p in _REAL:
    check(f"D7 goi that {os.path.basename(_p)} du ky hieu",
          om.vocab_symbol_gaps(_p) == {"source": [], "target": []}, str(om.vocab_symbol_gaps(_p)))

# ---------------------------------------------------------------- n6 D2: kieu tinh
print("== n6 D2: kieu tinh CT2 lay tu size_policy ==")
import inspect as _inspect  # noqa: E402

from app import size_policy as _sizep  # noqa: E402

for _fn, _eng in ((om._load_vinai, "vinai"), (om._load_m2m, "m2m"), (om._load, "argos")):
    _src = _inspect.getsource(_fn)
    check(f"D2 {_fn.__name__} dung size_policy.ct2_compute_type('{_eng}')",
          f'ct2_compute_type("{_eng}"' in _src and '"int8" if "int8" in types' not in _src)
check("D2 kieu uu tien khong ho tro -> float32",
      _sizep.ct2_compute_type("vinai", {"float32"}) == "float32")

print(f"\nPASSED {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
