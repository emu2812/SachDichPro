"""FIX-F9 (F8 G1 p8): placeholder cong thuc __SD<n>__ / __SDF<n>__ KHONG phai so.

Goc that cua doan Regulatory-T (G1 p8) giu goc tieng Anh trong ban xuat F8:
text khoi da chua __SDF0__ (CD4+) / __SDF1__ (CD25+) truoc khi dich; cong kiem
tra so (_validate_translation -> check_numbers) dem chi so key (0, 1) thanh so
that -> ban dich dung (CD4+, CD25+) bi loai nham E-NUM-01 ("Thieu so: goc 0"),
doan bi tach cau + giu goc. Sau fix: _prep_num_text loai token placeholder
truoc khi dem so; so that mat van bi bat.
Chay: OMP_THREAD_LIMIT=1 python tests/test_fixf9_numslot.py (exit 0 = pass)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.quality import _numbers, check_numbers, compare_numbers  # noqa: E402

PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} :: {extra}")


SEG = (
    "After initial scepticism in the 1980s regarding the existence of suppressor T cells "
    "(renamed regulatory T cells), there is now good evidence to support the presence of "
    "several subsets of Tregs with distinct phenotypes that play key roles in "
    "immunoregulation by dampening down a wide range of immune responses, including "
    "responses to self- antigens, alloantigens and tumour antigens, as well as to "
    "pathogens and commensals. A number of immunoregulatory cells have been described, "
    "but it is likely that the __SDF0__ Tregs, identified by high levels of the IL- 2 "
    "receptor alpha chain ( __SDF1__ ) and the FOXP3 transcription factor, are the most "
    "important for maintaining peripheral tolerance. These natural regulatory"
)
ANS = (
    "Sau sự hoài nghi ban đầu vào những năm 1980 về sự tồn tại của các tế bào T ức chế "
    "(được đổi tên thành tế bào T điều hòa), giờ đây đã có bằng chứng tốt chứng minh sự "
    "hiện diện của một số tập hợp con Tregs với các kiểu hình riêng biệt đóng vai trò "
    "quan trọng trong việc điều hòa miễn dịch bằng cách làm giảm một loạt các phản ứng "
    "miễn dịch, bao gồm phản ứng với các kháng nguyên tự thân, kháng nguyên đồng loại "
    "và kháng nguyên khối u, cũng như các mầm bệnh và hội sinh. Một số tế bào điều hòa "
    "miễn dịch đã được mô tả, nhưng có khả năng là CD4+ Tregs, được xác định bởi chuỗi "
    "alpha thụ thể IL-2 (CD25+) và yếu tố phiên mã FOXP3 ở mức độ cao, là quan trọng "
    "nhất để duy trì khả năng dung nạp ngoại vi. Những quy định tự nhiên này"
)

# 1. Chi so key 0/1 trong __SDF0__/__SDF1__ khong phai so that.
check("F9-N1 so cua doan co placeholder: chi 1980/2/3, khong co 0/1",
      _numbers(SEG) == ["1980", "2", "3"], _numbers(SEG))
check("F9-N2 ban dich dung cua doan co placeholder KHONG bi loai E-NUM-01",
      check_numbers(SEG, ANS, "en", "vi") == "", check_numbers(SEG, ANS, "en", "vi"))
check("F9-N3 compare_numbers: khong so nao thieu",
      compare_numbers(SEG, ANS, "en", "vi")["missing"] == [],
      compare_numbers(SEG, ANS, "en", "vi")["missing"])
# 2. So that mat van bi bat (khong mat bao ve).
check("F9-N4 so that mat (5 mg) van bi bao",
      check_numbers("Give 5 mg twice daily", "Cho uống hai lần mỗi ngày", "en", "vi") != "")
check("F9-N5 so that mat: bao dung so 5",
      "5" in check_numbers("Give 5 mg twice daily", "Cho uống hai lần mỗi ngày", "en", "vi"))
# 3. Text chi co slot khong co so nao.
check("F9-N6 text chi co slot: khong dem so",
      _numbers("The __SD3__ dose and __SDF12__ value") == [])
check("F9-N7 tien to du phong __SX__/__SY__ cung duoc loai",
      _numbers("Dose __SX0__ and __SY 7 __") == [])
# 4. So that trong gia tri cong thuc van duoc dem khi khong co placeholder.
check("F9-N8 CD4+/CD25+ khong placeholder: dem 4/25",
      _numbers("CD4+ Tregs and CD25+ cells") == ["4", "25"])
check("F9-N9 CD4+ con trong ban dich: khong bao",
      check_numbers("CD4+ Tregs", "Tế bào T CD4+", "en", "vi") == "")
check("F9-N10 CD4+ mat khoi ban dich: bao",
      check_numbers("CD4+ Tregs", "Tế bào T", "en", "vi") != "")

print()
print(f"{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
sys.exit(1 if FAILS else 0)
