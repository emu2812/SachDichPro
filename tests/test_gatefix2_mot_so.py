"""GATEFIX-2 (cong PC that 2026-11-30 G2, sach scan tieng Viet -> en, Google that):
'một số' (= some / a number of), 'một vài' (a few), 'một cách' (-ly) bi dem la so 1
-> cau bi loai + giu goc (G2b: 12/16 cau bi loai la bao dong gia).
Test goi ham THAT app.quality.check_numbers voi cau goc/ban dich THAT cua Google.
Chay: python tests/test_gatefix2_mot_so.py  (in PASS/FAIL, exit 1 neu fail)."""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.quality import check_numbers  # noqa: E402

OK, BAD = 0, 0


def chk(name, cond):
    global OK, BAD
    if cond:
        OK += 1
        print("PASS", name)
    else:
        BAD += 1
        print("FAIL", name)


# --- bao dong gia (cau THAT tu G2) -> phai KHONG bao
FALSE = [
    ("Đó là hình thức hoạt động của một số virus sinh u.",
     "That is the active form of some tumor-producing viruses."),
    ("Nói chung, kháng thể dịch thể trong một số trường hợp chứng tỏ có hiểu quả.",
     "In general, humoral antibodies have been shown to be effective in some cases."),
    ("Vì vậy một sô vaccin thực sự có ý nghĩa trong phòng chống bệnh như vaccin bại hệt...",
     "Therefore, some vaccines are truly meaningful in disease prevention such as the polio vaccine..."),
    ("là những phát hiện được ở một sô bệnh nhân.", "are findings in some patients."),
    ("Hiện đã gặp hen với phần hoa, bụi nhà (chứa protein của một số động vật chân đốt), vầy, da hoặc lông súc vật nuôi, nấm Aspergillus.",
     "There have been asthma cases with flowers, house dust (containing proteins of some arthropods), dander, skin or fur of pets, and Aspergillus fungi."),
    ("Một sÔ niêm mạc (mắt, miệng, đường tiết niệu) thường xuyên được rửa sạch bởi các dịch tiết.",
     "Some mucous membranes (eyes, mouth, urinary tract) are regularly washed by secretions."),
    ("HƯỚNG DẪN CHẨN ĐOÁN VÀ ĐIỀU TRỊ MỘT SỐ BỆNH TRUYỀN NHIỄM",
     "GUIDELINES FOR DIAGNOSIS AND TREATMENT OF SOME INFECTIOUS DISEASES"),
    ("Một số yếu tố đông máu, phân tử lượng và nồng độ của chúng",
     "Several coagulation factors, their molecular weights and concentrations"),
    ("Bệnh nhân được theo dõi một cách chặt chẽ.", "The patient is closely monitored."),
    ("Có một vài trường hợp dị ứng.", "There are a few cases of allergy."),
    # mao tu + mot so trong cung cau
    ("tạo nên một màng bảo vệ, mà sự bám này là một điều kiện ở một số loài.",
     "creating a protective membrane, which is a prerequisite in some species."),
]
for i, (s, t) in enumerate(FALSE):
    chk("false_alarm_%02d" % i, check_numbers(s, t, "vi", "en") == "")  # noqa: UP031

# --- loi THAT -> van phai bao
REAL = [
    ("Uống một viên mỗi ngày.", "Take two tablets a day."),
    ("Tiêm một số 1 mg adrenalin.", "Inject some adrenaline."),  # mat '1 mg' that
    ("Một số bệnh nhân dùng 5 mg.", "Some patients use mg."),  # mat 5
    ("Một số bệnh nhân bị sốt.", "Patients have a fever for 2 days."),  # khong co 'some' -> 'một số' khong giai thich duoc? (co mao tu 'a')
    ("Dùng một liều.", "Use two doses."),
    ("một số", "one number"),
]
chk("real_one_tablet", check_numbers(*REAL[0], "vi", "en") != "")
chk("real_digit_1mg_lost", check_numbers(*REAL[1], "vi", "en") != "")
chk("real_5mg_lost", check_numbers(*REAL[2], "vi", "en") != "")
chk("real_one_dose", check_numbers(*REAL[4], "vi", "en") != "")
# 'một số' khi ban dich KHONG co tu chi so luong (some/several/...) -> khong duoc mien
chk("mot_so_without_quantifier_still_flag", check_numbers("Uống một số thuốc.", "Take the medicine.", "vi", "en") != "")

print("TOTAL %d/%d" % (OK, OK + BAD))  # noqa: UP031
sys.exit(1 if BAD else 0)
