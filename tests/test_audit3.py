"""Test vong kiem tra thu 3 (2026-11-20) - hoi quy cho cac loi that tim duoc.

Chay:  python tests/test_audit3.py
Khong can mang. OCR that chi dung Tesseract (da cai san).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# ------------------------------------------------------------------ 1. medical: LATIN_KEEP phai co ranh gioi tu
# N3 (2026-11-24): suite nay kiem chuoi failover CU (offline = mat xich cuoi,
# khong hoi). Chinh sach mac dinh "ask" (cho Google, hoi user) duoc kiem rieng
# trong tests/test_n3_online_policy.py -> o day chon "offline" de khong cho that.
import app.config as _N3_CFG  # noqa: E402
import app.online_policy as _N3_OP  # noqa: E402

_N3_OP.DEFAULT_POLICY = "offline"
_N3_CFG.DEFAULT_SETTINGS["offline_fallback_policy"] = "offline"

from app.medical import (
    detect_medical_terms,
    expand_abbr_first_use,
    protect_medical_text,
)

for s in [
    "hyper sensitive skin",
    "main situation",
    "a prioritized approach",
    "super set of symptoms",
]:
    prot, slots = protect_medical_text(s)
    check(f"latin: khong che doi tu trong {s!r}", prot == s, prot)
for s, want in [("in vivo study", True), ("The patient was in vitro.", True)]:
    prot, slots = protect_medical_text(s)
    check(f"latin: van bao ve {s!r}", "__SD" in prot and slots, prot)
prot, slots = protect_medical_text("Smith et al. reported this.")
check("latin: 'et al.' van duoc bao ve", "__SD" in prot and slots, prot)

# ------------------------------------------------------------------ 2. medical: mo rong viet tat sai nghia
out = expand_abbr_first_use("Stage IV lung cancer. IV fluids were given.")
check(
    "abbr: 'Stage IV' (so La Ma) khong bi mo rong, 'IV fluids' van mo rong",
    "Stage IV lung cancer" in out and "IV (đường tĩnh mạch) fluids" in out,
    out,
)
out = expand_abbr_first_use("Send the parcel to PO Box 123.")
check("abbr: 'PO Box' khong bi mo rong", out == "Send the parcel to PO Box 123.", out)
out = expand_abbr_first_use("TAKE ONE TABLET OR TWO")
check("abbr: van ban TOAN CHU HOA khong mo rong 'OR'", out == "TAKE ONE TABLET OR TWO", out)
out = expand_abbr_first_use("The ECG showed MI.")
check(
    "abbr: 'ECG'/'MI' binh thuong van mo rong",
    out == "The ECG (điện tâm đồ) showed MI (nhồi máu cơ tim).",
    out,
)
# C1 (R1): expand chay tren BAN DICH tieng Viet - guard phai hieu
# ca tu Viet ("doan", "do", "loai"...) va tu them (Phase/Chapter).
out = expand_abbr_first_use("Giai đoạn IV ung thư phổi. IV fluids were given.")
check(
    "C1: 'Giai doan IV' khong mo rong, 'IV fluids' sau van mo rong",
    out == "Giai đoạn IV ung thư phổi. IV (đường tĩnh mạch) fluids were given.",
    out,
)
out = expand_abbr_first_use("Bệnh nhân cấp độ IV.")
check("C1: 'Cap do IV' khong mo rong", "IV (" not in out, out)
out = expand_abbr_first_use("See Chapter IV for details. Phase IV trial started.")
check("C1: 'Chapter IV'/'Phase IV' khong mo rong", "IV (" not in out, out)
out = expand_abbr_first_use("Gửi tới PO Hộp 123.")
check("C1: 'PO Hop' (ban dich) khong mo rong", "PO (" not in out, out)
out = expand_abbr_first_use("Uống thuốc A OR thuốc B.")
check("C1: 'OR' lien tu khong mo rong", "OR (" not in out, out)
out = expand_abbr_first_use("Bệnh nhân đang trong OR.")
check("C1: 'trong OR' (phong mo) van mo rong", "OR (" in out, out)

# ------------------------------------------------------------------ 3. logistics: KEEP_TERMS phai co ranh gioi tu
from app.logistics import detect_logistics_terms, protect_logistics_text

prot, slots = protect_logistics_text("The goods remain unsurrendered.")
check("logistics: 'unsurrendered' khong bi che", prot == "The goods remain unsurrendered.", prot)
# M6 (R1): 'bill of lading'/'air waybill' KHONG con trong KEEP_TERMS
# (chung co trong LOGISTICS_GLOSSARY - protect truoc se khoa chet
# tu dien). Cum KHONG co trong tu dien ('telex release') van giu.
prot, slots = protect_logistics_text("The bill of lading was issued.")
check(
    "M6: 'bill of lading' KHONG bi khoa (de glossary dich)",
    prot == "The bill of lading was issued.",
    prot,
)
from app.logistics import apply_logistics_glossary

check(
    "M6: glossary dich 'bill of lading'",
    apply_logistics_glossary("The bill of lading was issued.")
    == "The vận đơn đường biển was issued.",
    apply_logistics_glossary("The bill of lading was issued."),
)
check(
    "M6: glossary dich 'air waybill'",
    "vận đơn hàng không" in apply_logistics_glossary("The air waybill is required."),
    apply_logistics_glossary("The air waybill is required."),
)
prot, slots = protect_logistics_text("Telex release issued.")
check("M6: 'telex release' van duoc bao ve", "__SD" in prot and slots, prot)

# ------------------------------------------------------------------ 4. logistics: PORT_RE chap nhan / va -
prot, slots = protect_logistics_text("POL/VNSGN")
check("port: 'POL/VNSGN' duoc bao ve", slots == {"__SD0__": "VNSGN"}, prot)
prot, slots = protect_logistics_text("POD-VNSGN")
check("port: 'POD-VNSGN' duoc bao ve", slots == {"__SD0__": "VNSGN"}, prot)
prot, slots = protect_logistics_text("POL: VNSGN and loaded at CNSHA")
check(
    "port: dang ':' va 'loaded at' van duoc bao ve",
    slots == {"__SD0__": "VNSGN", "__SD1__": "CNSHA"},
    prot,
)

# ------------------------------------------------------------------ 5. logistics: WEIGHT_RE them lbs/ft/oz
for s, want in [("gross weight 50 lbs", "50 lbs"), ("size 40 ft", "40 ft"),
                ("dose 8 oz", "8 oz"), ("weight 12.5 kg", "12.5 kg")]:
    prot, slots = protect_logistics_text(s)
    check(f"weight: {want!r} duoc bao ve", want in slots.values(), prot)
# M4 (R1): trong luong >= 1000 khong co dau phan cach nghin.
for s, want in [("weight 1000 kg", "1000 kg"), ("weight 2500 tons", "2500 tons"),
                ("weight 10000 CBM", "10000 CBM"), ("weight 5000 pcs", "5000 pcs"),
                ("weight 1000000 kg", "1000000 kg")]:
    prot, slots = protect_logistics_text(s)
    check(f"M4: {want!r} duoc bao ve nguyen cum", want in slots.values(), prot)
# M3 (R1): PORT_RE chi khop ma HOA - tu thuong sau tu khoa khong bi khoa.
prot, slots = protect_logistics_text("Port of loading: ready for shipment.")
check("M3: 'ready' sau tu khoa khong bi khoa", prot == "Port of loading: ready for shipment.", prot)
prot, slots = protect_logistics_text("Port of discharge: ships tomorrow.")
check("M3: 'ships' sau tu khoa khong bi khoa", prot == "Port of discharge: ships tomorrow.", prot)
prot, slots = protect_logistics_text("POL VNSGN, POD CNSHA")
check("M3: ma HOA van duoc bao ve", slots == {"__SD0__": "VNSGN", "__SD1__": "CNSHA"}, prot)
prot, slots = protect_logistics_text("POL vnsgn")
check("M3: ma thuong khong khop", prot == "POL vnsgn", prot)
# m6 (R1): tracking dai 26 ky tu.
prot, slots = protect_logistics_text("Tracking ABCDEFGHIJKLMNOP1234567890 delivered.")
check("m6: tracking 26 ky tu duoc bao ve", "ABCDEFGHIJKLMNOP1234567890" in slots.values(), prot)
# m5 (R1): logistics 'PO Box' khong mo rong thanh don dat hang.
from app.logistics import expand_logistics_abbr_first_use

out = expand_logistics_abbr_first_use("PO Box 123, FCL shipment.")
check("m5: 'PO Box' khong mo rong, 'FCL' van mo rong", "PO (" not in out and "FCL (" in out, out)
out = expand_logistics_abbr_first_use("PO 456 for the goods.")
check("m5: 'PO' don hang van mo rong", "PO (" in out, out)

# ------------------------------------------------------------------ 6. medical: dau gach ngang em-dash
prot, slots = protect_medical_text("Dose 10—20 mg daily.")
check(
    "em-dash: '10—20 mg' duoc bao ve nguyen cum",
    slots == {"__SD0__": "10—20 mg"},
    prot,
)
prot, slots = protect_medical_text("The range was 10—20.")
check("em-dash: khoang '10—20' duoc bao ve", slots == {"__SD0__": "10—20"}, prot)
# M7 (R1): tu thuong trung hau to thuoc khong bi slot.
prot, slots = protect_medical_text("The treatment was overdone and eventide came.")
check("M7: 'overdone'/'eventide' khong bi slot", prot == "The treatment was overdone and eventide came.", prot)
prot, slots = protect_medical_text("Give methadone 10 mg and semaglutide 1 mg.")
check("M7: thuoc that van duoc bao ve", "methadone" in slots.values() and "semaglutide" in slots.values(), prot)
# m4 (R1): huyet ap khong kem don vi nhung co ngu canh.
prot, slots = protect_medical_text("Blood pressure 120/80 today.")
check("m4: 'Blood pressure 120/80' bao ve phan so", "120/80" in slots.values() and "Blood pressure" in prot, prot)
prot, slots = protect_medical_text("Ratio 120/80 today.")
check("m4: '120/80' tran khong ngu canh khong slot", prot == "Ratio 120/80 today.", prot)
prot, slots = protect_medical_text("Dose 10–20 mg daily.")
check("en-dash: '10–20 mg' van duoc bao ve", slots == {"__SD0__": "10–20 mg"}, prot)

# ------------------------------------------------------------------ 6b. C-2 (R1): literal trung dinh dang slot
# Doan goc chua '__SD0__': key bao ve phai doi tien to, literal phai
# con nguyen sau khoi phuc (truoc day: literal bien mat, lieu nhan doi).
from app.medical import choose_slot_prefix, restore_protected_text

check(
    "C-2: chon __SX khi doan chua __SD0__",
    choose_slot_prefix("Take __SD0__ and amoxicillin 500 mg daily.") == "__SX",
)
check(
    "C-2: doan thuong van __SD",
    choose_slot_prefix("Take amoxicillin 500 mg daily.") == "__SD",
)
lit = "Take __SD0__ and amoxicillin 500 mg daily."
prot, slots = protect_medical_text(lit, {}, choose_slot_prefix(lit))
check(
    "C-2: key bao ve dung tien to __SX",
    slots == {"__SX0__": "500 mg", "__SX1__": "amoxicillin"},
    prot,
)
check(
    "C-2: khoi phuc giu nguyen literal goc",
    restore_protected_text(prot, slots) == lit,
    restore_protected_text(prot, slots),
)
check(
    "C-2: khoi phuc khoan dung tien to phu",
    restore_protected_text("Uong __SX 0__ moi ngay.", {"__SX0__": "500 mg"})
    == "Uong 500 mg moi ngay.",
)
check(
    "C-2: literal khong phai key duoc giu nguyen",
    restore_protected_text("Uong __SD0__ moi ngay.", {"__SX0__": "500 mg"})
    == "Uong __SD0__ moi ngay.",
)

# ------------------------------------------------------------------ 7. translator: cat chunk khong che doi tu
from app.translator import TranslationMemory, Translator, _split_chunks

long_text = "word " * 1200  # 6000 ky tu, khong dau cau
chunks = _split_chunks(long_text, 450)
joined = " ".join(chunks)
check("split: cat khoi dai khong dau cau, ghep lai y nguyen", joined == long_text)
check("split: moi chunk <= 450 ky tu", all(len(c) <= 450 for c in chunks))

# ------------------------------------------------------------------ 8. translator: tu dien y khoa khong ro sang chuyen nganh khac
tmpdb = tempfile.mktemp(suffix=".db")
tr = Translator(
    settings={"translate_free_only": True, "medical_glossary": False,
              "translate_provider": "google", "translate_delay": 0},
    tm=TranslationMemory(tmpdb),
)
tr.translate_raw = lambda text, src, dst: text  # gia lap may dich tra ve y nguyen
out = tr.translate_paragraph(
    "discharge of the contract", "en", "vi",
    glossary={"contract": "hợp đồng"}, specialty="legal",
)
check(
    "glossary: 'discharge' trong van ban PHAP LY khong dich thanh 'xuat vien'",
    out == "discharge of the hợp đồng",
    out,
)
out = tr.translate_paragraph(
    "heart failure", "en", "vi", glossary=None, specialty="medical",
)
check(
    "glossary: chuyen nganh Y TE van dung tu dien y khoa",
    out == "suy tim",
    out,
)

# ------------------------------------------------------------------ 9. quality: so hang nghin doi dau phan cach khong phai mat so
from app.quality import check_numbers, check_paragraph

check(
    "numbers: '1,000' dich thanh '1.000' khong canh bao",
    check_numbers("There were 1,000 patients.", "Có 1.000 bệnh nhân.") == "",
)
check(
    "numbers: '1,000.50' dich thanh '1.000,50' khong canh bao",
    check_numbers("Cost 1,000.50 dollars.", "Giá 1.000,50 đô la.") == "",
)
# realfix G (P-F3): '0,62' la cach viet DUNG cua tieng Viet cho 0.62 (cung gia
# tri) -> KHONG canh bao; doi GIA TRI ('0,62' -> '6,2') moi la sai lieu.
check(
    "numbers: '0.62' dich thanh '0,62' (dau phay thap phan tieng Viet) khong canh bao; '6,2' VAN canh bao",
    check_numbers("Give 0.62 mg.", "Cho 0,62 mg.") == ""
    and check_numbers("Give 0.62 mg.", "Cho 6,2 mg.") != "",
)
check(
    "numbers: mat so that van canh bao",
    check_numbers("Give 500 mg twice, 500 mg total.", "Cho 500 mg hai lần.") != "",
)

# ------------------------------------------------------------------ 10. quality: check_paragraph bot canh bao sai
warns = check_paragraph("He said:", "“Anh ấy nói rằng ngày mai sẽ đến.")
check("para: trich dan keo dai sang doan sau khong canh bao", warns == [], warns)
warns = check_paragraph("Amoxicillin 500 mg", "Amoxicillin 500 mg")
check("para: doan chi gom thuoc/lieu khong canh bao 'chua dich'", warns == [], warns)
warns = check_paragraph(
    "The patient takes medicine daily.", "The patient takes medicine daily."
)
check("para: doan thuong giong het goc VAN canh bao", len(warns) > 0, warns)
# fix45: chi bao khi BAN DICH lam lech ngoac (ban goc can bang); ban goc da
# lech san (rac OCR "Y)") thi khong bao - xem tests/test_fix45.py B1/B2.
warns = check_paragraph("Take (500 mg) daily.", "Uống (500 mg mỗi ngày.")
check("para: ngoac tron lech VAN canh bao", any("không cân bằng" in w for w in warns), warns)

# ------------------------------------------------------------------ 9b. M-5 (R1): so 1 chu so + so viet bang chu + phan so
check(
    "numbers: mat lieu 5mg VAN canh bao",
    check_numbers("Give 5 mg daily.", "Cho uong moi ngay.") != "",
)
check(
    "numbers: '2 tablets' -> 'hai vien' khong canh bao",
    check_numbers("Take 2 tablets.", "Uong hai vien.") == "",
)
check(
    "numbers: '10 tablets' -> 'muoi vien' khong canh bao",
    check_numbers("Take 10 tablets.", "Uong muoi vien.") == "",
)
check(
    "numbers: '1 000' kieu Phap -> '1000' khong canh bao",
    check_numbers("There were 1 000 patients.", "Co 1000 benh nhan.") == "",
)
check(
    "numbers: '1/2' -> 'nua vien' khong canh bao",
    check_numbers("Give 1/2 tablet.", "Cho nua vien.") == "",
)
check(
    "numbers: '1/2' mat VAN canh bao",
    check_numbers("Give 1/2 tablet.", "Cho mot vien.") != "",
)
check(
    "numbers: 'twenty-three' -> 23 khong canh bao",
    check_numbers("Take twenty-three tablets.", "Uong 23 vien.") == "",
)
check(
    "numbers: 'mot tram hai muoi ba' -> 123 khong canh bao",
    check_numbers("Take 123 tablets.", "Uong mot tram hai muoi ba vien.") == "",
)
check(
    "numbers: '2.5' -> '2 ruoi' khong canh bao",
    check_numbers("Give 2.5 mg.", "Cho 2 ruoi mg.") == "",
)
check(
    "numbers: 'Nam 2024' khong phai so 5",
    check_numbers("In 2024, patients recovered.", "Nam 2024, benh nhan hoi phuc.") == "",
)
check(
    "numbers: 'Nam 2024' khong che duoc so 5 bi mat",
    check_numbers("Take 5 tablets in 2024.", "Nam 2024, uong thuoc.") != "",
)
check(
    "numbers: 'nam nam' = 5 nam (khong phai 10)",
    check_numbers("After 5 years, he recovered.", "Sau nam nam, anh ay hoi phuc.") == "",
)
check(
    "numbers: 'sau' (after) khong phai so 6",
    check_numbers("Give 6 mg daily.", "Sau khi dieu tri, cho uong thuoc.") != "",
)
check(
    "numbers: 'ba' (cha) khong phai so 3",
    check_numbers("Give 3 mg daily.", "Ba toi uong thuoc.") != "",
)

# ------------------------------------------------------------------ 10b. m-8 (R1): check_paragraph bot canh bao sai, bat canh bao that
warns = check_paragraph("Take 10 tablets.", "Uong muoi vien.", "en", "vi")
check(
    "para: '10' -> 'muoi' khong canh bao thieu so",
    not any("Thiếu số" in w for w in warns),
    warns,
)
warns = check_paragraph("See report.pdf for details.", "Xem report.pdf de biet chi tiet.", "en", "vi")
check(
    "para: 'report.pdf' khong canh bao thieu khoang trang",
    not any("Thiếu khoảng trắng" in w for w in warns),
    warns,
)
warns = check_paragraph("Contact a@b.com please.", "Lien he a@b.com nhe.", "en", "vi")
check(
    "para: 'a@b.com' khong canh bao thieu khoang trang",
    not any("Thiếu khoảng trắng" in w for w in warns),
    warns,
)
warns = check_paragraph("He said that that was fine.", "He said that that was fine.", "en", "en")
check("para: 'that that' khong canh bao tu lap", not any("lặp" in w for w in warns), warns)
warns = check_paragraph("The heart pumps blood.", "the heart pumps blood.", "en", "en")
check(
    "para: chi doi hoa/thuong VAN canh bao giong het",
    any("giống hệt" in w for w in warns),
    warns,
)
warns = check_paragraph("The heart pumps blood.", "The heart pumps blood..", "en", "en")
check(
    "para: thua dau cham VAN canh bao giong het",
    any("giống hệt" in w for w in warns),
    warns,
)

# ------------------------------------------------------------------ 10c. M-7/M-8 (R1): quality_report muc do + dem chua dich
from app.quality import quality_report

rep = quality_report(
    [
        {
            "page_no": 0,
            "ocr_conf": 95,
            "orig": "x" * 1000,
            "trans": "y" * 20,
            "warnings": ["Ban dich qua ngan"],
        }
    ]
)
check("report: bao phu 2% khong duoc XUAT SAC", rep["level"] == "CAN HIEU CHINH", rep["level"])
rep = quality_report(
    [
        {
            "page_no": 0,
            "ocr_conf": 95,
            "orig": "Amoxicillin 500 mg, paracetamol 500 mg.",
            "trans": "Amoxicillin 500 mg, paracetamol 500 mg.",
            "warnings": [],
        }
    ]
)
check(
    "report: doan chi thuoc/lieu khong dem la chua dich",
    rep["untranslated_paragraphs"] == 0,
    rep["untranslated_paragraphs"],
)
rep = quality_report(
    [
        {
            "page_no": 0,
            "ocr_conf": 95,
            "orig": "The heart pumps blood.",
            "trans": "Trái tim bơm máu mỗi ngày.",
            "warnings": [],
        }
    ]
)
check("report: truong hop tot VAN XUAT SAC", rep["level"] == "XUAT SAC", rep["level"])

# ------------------------------------------------------------------ 11. detect: khop theo ranh gioi tu
check(
    "detect: 'Spain' khong nhan thanh 'pain'",
    detect_medical_terms("The patient lives in Spain.")["terms"] == [],
)
check(
    "detect: 'livestock' khong nhan thanh 'stock'",
    detect_logistics_terms("The livestock shipment arrived.")["terms"] == [],
)
check(
    "detect: 'heart failure' that van nhan duoc",
    "heart failure" in detect_medical_terms("The patient has heart failure.")["terms"],
)

# ------------------------------------------------------------------ 12. imageprep: bao cao khong ghi buoc chua chay
from app.imageprep import preprocess

try:
    import cv2 as _cv2
    has_cv2 = _cv2 is not None
except ImportError:
    has_cv2 = False
from PIL import Image, ImageDraw, ImageFont

_img = Image.new("RGB", (900, 300), "white")
_d = ImageDraw.Draw(_img)
_d.text((40, 40), "Test page for report.", fill="black",
        font=ImageFont.truetype(_isolate.find_test_font("sans"), 36))
_, _rep = preprocess(_img, {})
# v1.6.6: khu nen o LUON chay bang flatten_background (numpy+PIL, khong
# can OpenCV) -> bao cao ghi buoc nay du co hay khong co cv2 (cv2 nay di
# kem RapidOCR); buoc remove_shadow cu (chi khi co cv2) da bo.
check(
    f"preprocess: ghi nhan khu nen o (cv2={'co' if has_cv2 else 'khong'})",
    "Khu nen o / vet o / bong" in _rep["steps"] and "Xoa bong / nen khong deu" not in _rep["steps"],
    _rep["steps"],
)

# m8 (R1): upscale theo chieu cao chu that, khong theo chieu rong.
# Anh hep chu to 60px khong duoc phong (bao cao cu bao nham
# "chu qua nho"); anh rong chu nho 15px phai duoc phong len ~30px.
from app.imageprep import _median_line_height
from app.imageprep import upscale as _upscale

_img_m8a = Image.new("RGB", (1000, 700), "white")
_dm8a = ImageDraw.Draw(_img_m8a)
_f60 = ImageFont.truetype(_isolate.find_test_font("sans"), 60)
_y = 60
for _i in range(4):
    _dm8a.text((60, _y), "Big title text here", font=_f60, fill="black")
    _y += 130
_, _sc_m8a = _upscale(_img_m8a)
check("m8: anh hep chu to 60px khong phong (scale 1.0)", _sc_m8a == 1.0, f"scale={_sc_m8a}")
_, _rep_m8a = preprocess(_img_m8a, {"ocr_upscale": True, "ocr_deskew": False})
check(
    "m8: bao cao khong bao nham 'chu qua nho' khi chu to",
    not any("Phong anh" in s for s in _rep_m8a["steps"]),
    _rep_m8a["steps"],
)
_img_m8b = Image.new("RGB", (2500, 1200), "white")
_dm8b = ImageDraw.Draw(_img_m8b)
_f16 = ImageFont.truetype(_isolate.find_test_font("sans"), 16)
_y = 40
for _i in range(12):
    _dm8b.text((60, _y), "The heart pumps blood through the body.", font=_f16, fill="black")
    _y += 55
_lh_m8b = _median_line_height(_img_m8b.convert("L"))
_, _sc_m8b = _upscale(_img_m8b)
check(
    "m8: anh rong chu nho 15px duoc phong len ~30px",
    _lh_m8b is not None and 10 <= _lh_m8b <= 20 and 1.5 <= _sc_m8b <= 3.0,
    f"line_h={_lh_m8b} scale={_sc_m8b}",
)
_, _rep_m8b = preprocess(_img_m8b, {"ocr_upscale": True, "ocr_deskew": False})
check(
    "m8: bao cao phong anh khi chu that su nho",
    any("Phong anh" in s and "chu qua nho" in s for s in _rep_m8b["steps"]),
    _rep_m8b["steps"],
)

# ------------------------------------------------------------------ 13. ocr: tach cot ao lam MAT chu (trang it dong)
# Bug: detect_columns nhan khe giua cac tu tren trang it dong, chu to
# thanh ranh cot; tu roi vao giua 2 bien cot khong thuoc cot nao nen
# bien mat khoi OCR (trang 2 dong: mat 'lazy'; trang 3 dong chu to:
# tach thanh 5 manh, mat ~60% tu). Fix: _merge_false_splits gop cac
# cot khi blank-run quanh bien hep hon chieu cao dong chu.
from app.ocr_engine import _merge_false_splits, available_engines, ocr_page

# 13a. Muc don vi: 2 vach muc doc, ranh hep -> gop; ranh rong -> giu
_img = Image.new("L", (200, 100), 255)
_d = ImageDraw.Draw(_img)
_d.rectangle([20, 0, 80, 100], fill=0)
_d.rectangle([110, 0, 180, 100], fill=0)
check(
    "cot ao (don vi): ranh 30px < chieu cao dong 100px thi gop",
    _merge_false_splits([(0, 95), (105, 200)], _img) == [(0, 200)],
)
_img2 = Image.new("L", (200, 100), 255)
_d2 = ImageDraw.Draw(_img2)
_d2.rectangle([20, 0, 50, 100], fill=0)
_d2.rectangle([170, 0, 190, 100], fill=0)
check(
    "cot ao (don vi): ranh 120px > chieu cao dong 100px thi giu 2 cot",
    _merge_false_splits([(0, 110), (110, 200)], _img2) == [(0, 110), (110, 200)],
)

# M5 (R1): 2 cot THAT ranh hep (25px, nho hon chieu cao dong 33px)
# khong duoc gop - quy tac cu chi do do rong ranh nen gop mat 2 cot.
# Phan biet tan goc: ranh tai moi dong (25px) rong hon han khe tu
# trong dong (12-17px, ty le 1.7x) nen la ranh that, giu 2 cot.
from app.imageprep import otsu_threshold as _otsu
from app.imageprep import to_grayscale as _togray
from app.layout import detect_columns as _detect_columns

_F34 = _isolate.find_test_font("sans")
_M34 = _isolate.find_test_font("mono")
_img_m5 = Image.new("L", (1000, 600), 255)
_dm5 = ImageDraw.Draw(_img_m5)
_y = 60
for _i in range(6):
    _dm5.text((50, _y), "Left column line number one", font=ImageFont.truetype(_F34, 34), fill=0)
    _dm5.text((560, _y), "Right column text here", font=ImageFont.truetype(_F34, 34), fill=0)
    _y += 60
_bin_m5, _ = _otsu(_togray(_img_m5.convert("RGB")))
_cols_m5 = _detect_columns(_bin_m5)
check(
    "M5: 2 cot that ranh hep giu nguyen 2 cot (khong gop)",
    len(_merge_false_splits(_cols_m5, _bin_m5)) == 2,
    f"detect={_cols_m5} merge={_merge_false_splits(_cols_m5, _bin_m5)}",
)
# Tach sai (khe tu mono thang hang): ranh tai moi dong ~ khe tu
# (ty le 1.0x) nen van phai gop ve 1 cot.
_img_m5b = Image.new("L", (1000, 600), 255)
_dm5b = ImageDraw.Draw(_img_m5b)
_y = 60
for _i in range(6):
    _dm5b.text((50, _y), "AAAA BBBB CCCC DDDD", font=ImageFont.truetype(_M34, 34), fill=0)
    _y += 60
_bin_m5b, _ = _otsu(_togray(_img_m5b.convert("RGB")))
_cols_m5b = _detect_columns(_bin_m5b)
check(
    "M5: tach sai (khe tu thang hang) van gop ve 1 cot",
    len(_merge_false_splits(_cols_m5b, _bin_m5b)) == 1,
    f"detect={_cols_m5b} merge={_merge_false_splits(_cols_m5b, _bin_m5b)}",
)

# fix35 (CI run #34/#35 dieu tra 2026-11-23, Courier New tieng Viet):
# (a) detect_columns XOA cot hep < 12% trang -> chu trong do mat im lang.
#     Nay cot hep duoc gop vao cot ke ben: hop cac cot luon phu het muc.
# (b) Font net manh: khe TRONG chu (10-14 px) lam "khe tu dien hinh" bi
#     danh gia thap -> tach sai khong gop. Gia lap: 2 dong, moi "chu" la
#     3 vach cach 12 px, khe tu 30 px, dong 2 ngan hon dong 1.
def _fake_line(draw, y, x0, n_words, h=34):
    x = x0
    for _ in range(n_words):
        for _k in range(5):  # 5 chu / tu
            for _b in range(3):  # 3 net / chu, khe trong chu 12 px
                draw.rectangle([x, y, x + 3, y + h], fill=0)
                x += 4 + 12
            x += 2
        x += 30 - 12  # khe tu ~30 px
    return x


_img_f35 = Image.new("L", (2480, 600), 255)
_df35 = ImageDraw.Draw(_img_f35)
_end1 = _fake_line(_df35, 220, 120, 26)
_fake_line(_df35, 278, 120, 10)
_cols_f35 = _detect_columns(_img_f35)
_ink_x = [x for x in range(_img_f35.size[0]) if _img_f35.crop((x, 0, x + 1, 600)).getextrema()[0] < 128]
check(
    "fix35a: cot hep khong bi vut - hop cac cot phu het muc",
    all(any(a <= x < b for a, b in _cols_f35) for x in (_ink_x[0], _ink_x[-1])),
    f"cols={_cols_f35} ink=({_ink_x[0]},{_ink_x[-1]})",
)
_m35 = _merge_false_splits(_cols_f35, _img_f35)
check(
    "fix35b: khe tu thang hang + khe trong chu (net manh) -> gop ve 1 cot",
    len(_m35) == 1 and _m35[0][0] <= _ink_x[0] and _m35[0][1] > _ink_x[-1],
    f"detect={_cols_f35} merge={_m35}",
)

if "tesseract" not in available_engines():
    print("SKIP: phan OCR cua muc 13 (may nay chua cai Tesseract).")
else:
    _SET = {"ocr_engine": "tesseract", "ocr_psm": 3, "ocr_min_conf": 60,
            "ocr_careful": False, "ocr_two_column": True, "ocr_upscale": True,
            "ocr_deskew": True, "ocr_denoise": True,
            "ocr_remove_header_footer": True, "ocr_auto_rotate": True}
    _F = _isolate.find_test_font("sans")
    # 13b. Trang 2 dong chu to: tu 'lazy' truoc day bien mat
    _img = Image.new("RGB", (1400, 400), "white")
    _d = ImageDraw.Draw(_img)
    _f = ImageFont.truetype(_F, 48)
    _d.text((60, 60), "The quick brown fox jumps over the lazy dog", fill="black", font=_f)
    _d.text((60, 180), "Second line of the book page here.", fill="black", font=_f)
    _res = ocr_page(_img, "en", dict(_SET))
    _txt = _res["text"].lower()
    check("cot ao: trang 2 dong giu duoc 'lazy'", "lazy" in _txt, _res["text"])
    check(
        "cot ao: trang 2 dong dung thu tu (lazy truoc dog)",
        0 <= _txt.find("lazy") < _txt.find("dog"),
        _res["text"],
    )
    # 13c. Trang 3 dong chu to, cau lap lai: khong mat tu nao
    _SENT = ("The treatment of hypertension requires careful monitoring of blood "
             "pressure and renal function in all patients.")
    _img = Image.new("RGB", (2800, 60 + 3 * 120), "white")
    _d = ImageDraw.Draw(_img)
    _y = 40
    for _ in range(3):
        _d.text((70, _y), _SENT, fill="black", font=_f)
        _y += 120
    _res = ocr_page(_img, "en", dict(_SET))
    from collections import Counter as _Counter
    _lost = list((_Counter(_SENT.lower().split() * 3) - _Counter(_res["text"].lower().split())).elements())
    check("cot ao: trang 3 dong chu to khong mat tu", _lost == [], f"mat {_lost[:8]}")
    # 13d. Trang 2 cot THAT (ranh rong) van phai 2 cot, dung thu tu
    _img = Image.new("L", (2480, 3508), 255)
    _d = ImageDraw.Draw(_img)
    _f34 = ImageFont.truetype(_F, 34)
    _left = ["Heart failure affects over 64 million", "people worldwide. The left ventricle",
             "fails to pump sufficient blood to", "meet metabolic demands. Patients",
             "present with dyspnea and fatigue."]
    _right = ["Mortality remains high despite modern", "therapy. Recent trials show that",
              "sacubitril-valsartan reduces death by", "20 percent compared with enalapril.",
              "Dosage: start 49/51 mg twice daily."]
    _y = 220
    for _ln in _left:
        _d.text((120, _y), _ln, font=_f34, fill=0)
        _y += 55
    _y = 220
    for _ln in _right:
        _d.text((1300, _y), _ln, font=_f34, fill=0)
        _y += 55
    _res = ocr_page(_img.convert("RGB"), "en", dict(_SET))
    _txt = _res["text"]
    check("cot ao: trang 2 cot that van 2 cot", _res["columns"] == 2, f"cols={_res['columns']}")
    check(
        "cot ao: trang 2 cot that doc trai truoc phai sau",
        0 <= _txt.find("Heart failure affects") < _txt.find("Mortality remains"),
        _txt[:120],
    )
    check("cot ao: trang 2 cot that giu lieu 49/51 mg", "49/51 mg" in _txt, _txt[:200])
    # 13e. Trang 2 cot THAT ranh hep 40px (2.06x chieu cao dong) van 2 cot
    _WORDS = ("The treatment of hypertension requires careful monitoring of blood "
              "pressure and renal function in all patients every day. ").split()
    _img = Image.new("L", (2480, 1500), 255)
    _d = ImageDraw.Draw(_img)
    _col_w = (2480 - 240 - 40) // 2
    _lines, _cur = [], ""
    for _w in _WORDS * 6:
        _t = (_cur + " " + _w).strip()
        if _d.textlength(_t, font=_f34) <= _col_w:
            _cur = _t
        else:
            _lines.append(_cur)
            _cur = _w
    if _cur:
        _lines.append(_cur)
    _y = 120
    for _ln in _lines[:12]:
        _d.text((120, _y), _ln, font=_f34, fill=0)
        _y += 55
    _y = 120
    for _ln in _lines[:12]:
        _d.text((120 + _col_w + 40, _y), _ln, font=_f34, fill=0)
        _y += 55
    _res = ocr_page(_img.convert("RGB"), "en", dict(_SET))
    check("cot ao: trang 2 cot ranh 40px van 2 cot", _res["columns"] == 2, f"cols={_res['columns']}")
    # V-raw (R1): warning OCR cho user chi noi ket qua + hanh dong,
    # khong nhung raw exception (traceback/duong dan) ra.
    from unittest.mock import patch as _patch

    from app import ocr_engine as _OE

    _img_vr = Image.new("RGB", (1000, 300), "white")
    _d_vr = ImageDraw.Draw(_img_vr)
    _d_vr.text((60, 60), "The quick brown fox jumps over the lazy dog", fill="black", font=_f)
    _d_vr.text((60, 160), "Second line of the book page here.", fill="black", font=_f)
    with (
        _patch.object(_OE, "available_engines", return_value=["tesseract", "easyocr"]),
        _patch.object(
            _OE,
            "ocr_easyocr",
            return_value=[{"text": "x", "bbox": (60, 60, 200, 100), "conf": 90}],
        ),
        _patch.object(
            _OE,
            "merge_engine_results",
            side_effect=RuntimeError(
                "merge crashed: numpy.linalg.LinAlgError: Singular matrix in _overlap"
            ),
        ),
    ):
        _res_vr = ocr_page(_img_vr, "en", dict(_SET, ocr_careful=True))
    check(
        "V-raw: so sanh cheo loi -> warning khong raw exception",
        any("so sánh chéo lỗi" in w for w in _res_vr["warnings"])
        and not any("Singular matrix" in w for w in _res_vr["warnings"]),
        str(_res_vr["warnings"]),
    )
    _img_vr2 = Image.new("RGB", (400, 120), "white")
    ImageDraw.Draw(_img_vr2).text(
        (10, 10), "tiny blurry text here", font=ImageFont.truetype(_F, 14), fill=(150, 150, 150)
    )
    # v1.6.6 (failover tu dong): engine chinh loi -> TU CHUYEN sang
    # engine tiep theo, trang van OCR duoc, khong chet ca trang.
    with (
        _patch.object(_OE, "available_engines", return_value=["tesseract", "easyocr"]),
        _patch.object(
            _OE, "ocr_tesseract", side_effect=RuntimeError("Tesseract crashed: tessdata missing")
        ),
        _patch.object(
            _OE,
            "ocr_easyocr",
            return_value=[{"text": "fallback text here", "bbox": (60, 60, 300, 100), "conf": 88}],
        ),
    ):
        _res_fo = ocr_page(_img_vr, "en", dict(_SET, ocr_careful=False))
    check(
        "v1.6.6: Tesseract loi -> tu chuyen EasyOCR, trang van co chu",
        "fallback text here" in _res_fo["text"]
        and any("tự chuyển sang easyocr" in w for w in _res_fo["warnings"]),
        str(_res_fo["warnings"]),
    )
    # Tat ca engine deu loi -> raise ro rang (da thu het, khong nuot im).
    with (
        _patch.object(_OE, "available_engines", return_value=["tesseract", "easyocr"]),
        _patch.object(
            _OE, "ocr_tesseract", side_effect=RuntimeError("Tesseract crashed")
        ),
        _patch.object(_OE, "ocr_easyocr", side_effect=RuntimeError("EasyOCR crashed")),
    ):
        try:
            ocr_page(_img_vr, "en", dict(_SET, ocr_careful=False))
            _fo_all_ok = False
            _fo_all_msg = "khong raise khi tat ca engine loi"
        except RuntimeError as _fo_e:
            _fo_all_ok = "tesseract" in str(_fo_e) and "easyocr" in str(_fo_e)
            _fo_all_msg = str(_fo_e)
    check("v1.6.6: tat ca engine loi -> raise kem danh sach da thu", _fo_all_ok, _fo_all_msg)
    _calls_vr = {"n": 0}
    _orig_cols_vr = _OE._ocr_columns

    def _fake_cols_vr(*_a, **_kw):
        _calls_vr["n"] += 1
        if _calls_vr["n"] >= 2:
            raise RuntimeError(
                "PSM 6 crashed: pytesseract.TesseractError: (1, 'Error opening data file "
                "/usr/share/tesseract-ocr/5/tessdata/eng.traineddata')"
            )
        return _orig_cols_vr(*_a, **_kw)

    with _patch.object(_OE, "_ocr_columns", side_effect=_fake_cols_vr):
        _res_vr2 = ocr_page(_img_vr2, "en", dict(_SET, ocr_min_conf=99))
    check(
        "V-raw: thu lai lan 2 loi -> warning khong raw exception, khong jargon PSM",
        any("Đọc lại lần 2 lỗi" in w for w in _res_vr2["warnings"])
        and not any("tessdata" in w for w in _res_vr2["warnings"])
        and not any("PSM" in w for w in _res_vr2["warnings"]),
        str(_res_vr2["warnings"]),
    )

# ------------------------------------------------------------------ TRIAGE3 dong bi sot ca dong
# CI wintest #5 (Server 2025, Times 200 dpi mo nang, fr): luot CHINH (nhi phan/nhanh,
# quyet dinh bo cuc) bo sot NGUYEN 1 doan 3 dong (co lieu "500 mg") - cac view phu (xam /
# mo hinh tot) DOC DUOC nhung bo phieu chi sua tu da co -> doan bien mat, KHONG to vang
# (bench silent 1). Tai hien tren VM bang dung anh JPEG cua CI. Dong bi sot phai duoc
# lay lai tu view phu VA to vang toan bo (de nguoi dung kiem), khong them dong rac.
import app.ocr_engine as _OE3  # noqa: E402
from app.ocr_engine import ocr_page as _ocr_page3  # noqa: E402

_fx3 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ocr_missing_para_fr_blur200.jpg")
if "fra" not in _OE3._installed_tess_langs():
    print("[SKIP] T3-ML: may khong co tessdata 'fra' (KHONG tinh la dat)")
else:
    from PIL import Image as _Img3

    _set3 = dict(_N3_CFG.DEFAULT_SETTINGS, ocr_engine="tesseract")
    _r3 = _ocr_page3(_Img3.open(_fx3).convert("RGB"), "fr", _set3)
    _t3 = _r3["text"]
    _low3 = " ".join(str(w) for w in (_r3.get("low_conf_words") or []))
    check("T3-ML doan bi luot chinh bo sot duoc lay lai (amoxicilline 500 mg)",
          "amoxicilline" in _t3 and "500 mg" in _t3, _t3[-400:])
    check("T3-ML dong lay lai duoc TO VANG (khong im lang)",
          "amoxicilline" in _low3 or "500" in _low3, _low3[:300])
    check("T3-ML thu tu doc giu dung (doan 3 nam giua doan 2 va doan 4)",
          0 < _t3.find("12,5 mg") < _t3.find("amoxicilline") < _t3.find("130/80"), _t3[:200])
    check("T3-ML khong them dong rac / lap lai doan (moi doan dung 1 lan)",
          _t3.count("amoxicilline") == 1 and _t3.count("métoprolol") == 1, _t3)

print()
print(f"TONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
