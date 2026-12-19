"""1.6.9.4 Lane A: rà soát chất lượng — chữ Anh sót / phủ định-
điều kiện-phạm vi / ngoặc-đơn vị. Dữ liệu tổng hợp, 0 mạng, 0 GUI
(trừ đếm menu bằng AST). Cặp tốt phải 0 lỗi (known-good), cặp lỗi
gieo sẵn phải bắt đúng loại (known-bad); in số bắt được/tổng +
báo sai trên cặp tốt để cổng PC đo."""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


from app import core1694_a as C  # noqa: E402


def seg(page, sid, orig, trans, **kw):
    d = {"page": page, "seg_id": sid, "seg_key": f"{page}:{sid}",
         "orig": orig, "trans": trans, "status": "translated",
         "role": "body", "flags": [], "reason_code": "",
         "edited": False, "reviewed": False, "is_label": False}
    d.update(kw)
    return d


def kinds_of(orig, trans):
    return [i["kind"] for i in C.collect_issues(
        [seg(1, "a", orig, trans)])]


# ------------------------------------------------ known-good: 0 lỗi
GOOD = [
    # tên riêng / thuốc / gen / viết tắt / đơn vị / trích dẫn / Latin
    ("Smith and Jones (2020) gave metformin 500 mg to patients "
     "with HbA1c above 7%.",
     "Smith và Jones (2020) cho bệnh nhân có HbA1c trên 7% dùng "
     "metformin 500 mg."),
    ("DNA PCR detected HIV in CD4 cells (Smith et al., 2019).",
     "PCR DNA phát hiện HIV trong tế bào CD4 (Smith và cộng sự, "
     "2019)."),
    ("TP53 and BRCA1 mutations were studied in vivo and in vitro.",
     "Đột biến TP53 và BRCA1 được nghiên cứu in vivo và in vitro."),
    ("The dose was 5mg/mL, given as 1,5 mL every 8 hours.",
     "Liều là 5 mg / ml, cho 1.5 ml mỗi 8 giờ."),
    ("Insulin 10 IU and vitamin D 1000 IU daily.",
     "Insulin 10 IU và vitamin D 1000 IU mỗi ngày."),
    ("Amoxicillin 500 milligrams three times a day for 7 days.",
     "Amoxicillin 500 mg ba lần mỗi ngày trong 7 ngày."),
    ("Blood pressure was 120/80 mmHg (normal range).",
     "Huyết áp là 120/80 mmHg (khoảng bình thường)."),
    ("Glucose was 5.5 mmol/L (99 mg/dL).",
     "Glucose là 5,5 mmol/l (99 mg/dl)."),
    ("The virus protein and cytokine levels rose.",
     "Nồng độ protein của virus và cytokine tăng."),
    ("Enalapril and losartan were compared with placebo.",
     "Enalapril và losartan được so sánh với placebo."),
    ("See https://example.com/guide and doi:10.1000/xyz123.",
     "Xem https://example.com/guide và doi:10.1000/xyz123."),
    ("Fever (38.5 °C) lasted 3 days.",
     "Sốt (38,5 °C) kéo dài 3 ngày."),
    ("Weight 70 kilograms, height 170 centimeters.",
     "Cân nặng 70 kilôgam, chiều cao 170 xăngtimét."),
    ("Dose 250 micrograms twice daily.",
     "Liều 250 µg hai lần mỗi ngày."),
    # phủ định / điều kiện / phạm vi đúng
    ("No fever was observed in any patient.",
     "Không quan sát thấy sốt ở bất kỳ bệnh nhân nào."),
    ("Patients without diabetes were excluded.",
     "Bệnh nhân không mắc đái tháo đường bị loại khỏi nghiên cứu."),
    ("The drug never caused bleeding.",
     "Thuốc không bao giờ gây chảy máu."),
    ("If fever persists, seek care.",
     "Nếu sốt kéo dài, hãy đi khám."),
    ("Unless treated early, the disease progresses.",
     "Trừ khi được điều trị sớm, bệnh sẽ tiến triển."),
    ("Only adults were included in the study.",
     "Chỉ người lớn được đưa vào nghiên cứu."),
    ("Each patient received one tablet daily.",
     "Mỗi bệnh nhân nhận một viên mỗi ngày."),
    ("All patients recovered within 2 weeks.",
     "Tất cả bệnh nhân hồi phục trong vòng 2 tuần."),
    ("Not all patients respond to treatment.",
     "Không phải tất cả bệnh nhân đều đáp ứng điều trị."),
    ("The patient was unable to swallow tablets.",
     "Bệnh nhân không thể nuốt viên thuốc."),
    ("Treatment failed in 3 cases.",
     "Điều trị không thành công ở 3 trường hợp."),
    ("The result was negative.",
     "Kết quả âm tính."),
    ("Not only fever but also cough was present.",
     "Không chỉ sốt mà cả ho cũng xuất hiện."),
    ("Air pollution increases risk.",
     "Ô nhiễm không khí làm tăng nguy cơ."),
    ("The dose is given every day.",
     "Liều được cho hằng ngày."),
    ("Indications and index values are listed.",
     "Chỉ định và chỉ số được liệt kê."),
    ("When fever occurs, drink water.",
     "Khi sốt, hãy uống nước."),
    ("No. 5 in the list was excluded.",
     "Mục số 5 trong danh sách bị loại."),
    ("Patients do not need antibiotics.",
     "Bệnh nhân không cần kháng sinh."),
    ("The wound has not yet healed.",
     "Vết thương chưa lành."),
    # ngoặc / đơn vị đúng, gồm gốc lệch sẵn
    ("Dose (5 mg) [see Table 2] {note}.",
     "Liều (5 mg) [xem Bảng 2] {ghi chú}."),
    ("Label Y) from the figure.",
     "Nhãn Y) trong hình."),
    ("Rate was 50 percent in 2020.",
     "Tỷ lệ là 50 phần trăm vào năm 2020."),
    ("Child aged 5 years, weight 20 kg.",
     "Trẻ 5 tuổi, cân nặng 20 kg."),
    ("Infusion at 10 mL/hour for 24 hours.",
     "Truyền với tốc độ 10 ml/giờ trong 24 giờ."),
    # Roitt 144 mẫu soát tay 1.6.9.4: chẳng hạn = such as (không phải
    # phủ định), except -> trừ khi, all -> đều: không báo sai.
    ("Mediators such as IL-8 recruit neutrophils.",
     "Các chất trung gian chẳng hạn như IL-8 thu hút bạch cầu "
     "trung tính."),
    ("No part may be copied, except as permitted by law.",
     "Không phần nào được sao chép, trừ khi luật cho phép."),
    ("TLR3 and TLR7 all appear functional in NK cells.",
     "TLR3 và TLR7 dường như đều có chức năng trong tế bào NK."),
    # Siet bao sai 1.6.9.4 (cap tong hop, dien dat lai mau that):
    # phu dinh gian tiep / cum co dinh / whether / just / each other
    ("An inappropriate response can damage tissue.",
     "Phản ứng không phù hợp có thể gây tổn thương mô."),
    ("These cells lack surface receptors.",
     "Các tế bào này không có thụ thể bề mặt."),
    ("Immature cells leave the marrow early.",
     "Tế bào chưa trưởng thành rời tủy sớm."),
    ("It is a marker rather than a cause.",
     "Đó là dấu ấn chứ không phải nguyên nhân."),
    ("The vacuole contains enzymes.",
     "Không bào chứa các enzym."),
    ("The rate remained invariant over time.",
     "Tỷ lệ không đổi theo thời gian."),
    ("It is unclear whether fever occurs.",
     "Chưa rõ liệu sốt có xảy ra hay không."),
    ("Doctors checked if fever was present.",
     "Bác sĩ kiểm tra liệu có sốt hay không."),
    ("Just as fever rises, the pulse rises.",
     "Ngay khi sốt tăng, mạch cũng tăng."),
    ("Cells signal to each other.",
     "Các tế bào truyền tín hiệu cho nhau."),
    ("A single clone produced the antibody.",
     "Chỉ một dòng tế bào sản xuất kháng thể."),
    ("The receptor is specific for insulin.",
     "Thụ thể chỉ đặc hiệu với insulin."),
    ("When fever is high, rest is needed.",
     "Nếu sốt cao, cần nghỉ ngơi."),
    ("In severe cases, surgery is needed.",
     "Trong trường hợp nặng, cần phẫu thuật."),
    ("Results indicate a clear trend.",
     "Kết quả chỉ ra một xu hướng rõ ràng."),
    ("The index lists drug names.",
     "Chỉ mục liệt kê tên thuốc."),
    ("Fever was present. No cough was observed.",
     "Không quan sát thấy ho. Sốt vẫn xuất hiện."),
    ("No virus was detected.",
     "Kết quả âm tính với virus."),
    ("The drug never caused fever.",
     "Thuốc chưa từng gây sốt."),
    ("All skin areas were examined.",
     "Toàn thân được khám."),
    ("Every patient was checked.",
     "Bất kỳ bệnh nhân nào cũng được kiểm tra."),
    # Anh sot: cach viet muon / thuat ngu / ten rieng / may man
    ("Amino acids form proteins.",
     "Các axit amin tạo thành protein."),
    ("Lactic acid accumulated in muscle.",
     "Axit lactic tích tụ trong cơ."),
    ("Defensin peptides kill bacteria.",
     "Các peptide defensin diệt vi khuẩn."),
    ("Fortunately, the patient recovered.",
     "May mắn là bệnh nhân đã hồi phục."),
    ("The guide was issued by Example Publishing Group "
     "in New York.",
     "Hướng dẫn do Example Publishing Group ở New York "
     "phát hành."),
    # don vi tuong duong / dung rieng / ngoac doi cho / so mu tren
    ("Wait 30 min before eating.",
     "Chờ 30 phút trước khi ăn."),
    ("Particles were 2 um wide.",
     "Hạt rộng 2 µm."),
    ("Inject 5 cc slowly.",
     "Tiêm 5 ml từ từ."),
    ("Subunits form the complex (e.g. in vitro).",
     "Các tiểu đơn vị tạo thành phức hợp (chẳng hạn in vitro)."),
    ("Dose (5 mg) was given daily.",
     "Liều 5 mg (mỗi ngày) được cho."),
    ("Count (5 \u00d7 10^6 cells) rose.",
     "Số lượng (5 \u00d7 10\u2076 tế bào) tăng."),
    ("The count reached 1.2 \u00d7 10^6 cells.",
     "Số lượng đạt 1,2 tế bào \u00d7 10\u2076."),
    ("Cytokines (IL-1 and IL-2) rose.",
     "Các cytokine (IL\u20111 và IL\u20112) tăng."),
    ("Markers (CD4 and CD8) were counted.",
     "Các dấu ấn (CD4 và CD8) được đếm."),
]
good_bad = [(o, t, kinds_of(o, t)) for o, t in GOOD
            if kinds_of(o, t)]
check(f"known-good: {len(GOOD)} cặp tốt, 0 báo sai",
      not good_bad, str(good_bad[:5]))

# ------------------------------------------------ known-bad: bắt đúng loại
BAD = [
    # (1) Anh sót
    ("The patient received treatment daily.",
     "Bệnh nhân received treatment daily.", "leftover_english"),
    ("Blood pressure increased significantly.",
     "Blood pressure tăng đáng kể.", "leftover_english"),
    ("Fever and cough were common symptoms.",
     "Sốt và cough là triệu chứng thường gặp.", "leftover_english"),
    ("The glomerular filtration rate fell.",
     "Mức lọc glomerular filtration giảm.", "leftover_english"),
    ("Treatment was given in hospital.",
     "Điều trị được thực hiện in hospital.", "leftover_english"),
    # (2) phủ định / điều kiện / phạm vi
    ("No fever was observed.",
     "Quan sát thấy sốt.", "negation_missing"),
    ("Patients without diabetes were included.",
     "Bệnh nhân mắc đái tháo đường được đưa vào.",
     "negation_missing"),
    ("The drug never caused bleeding.",
     "Thuốc không gây chảy máu.", "negation_missing"),
    ("Fever was observed in all patients.",
     "Không quan sát thấy sốt ở bệnh nhân.",
     "negation_added"),
    ("Unless treated, patients die.",
     "Nếu điều trị, bệnh nhân tử vong.", "condition_missing"),
    ("If fever persists, seek care.",
     "Sốt kéo dài, hãy đi khám.", "condition_missing"),
    ("Fever persists in children.",
     "Nếu sốt kéo dài ở trẻ em.", "condition_added"),
    ("Only adults were included.",
     "Người lớn được đưa vào.", "quantifier_scope"),
    ("Adults were included.",
     "Chỉ người lớn được đưa vào.", "condition_added"),
    ("Not all patients respond.",
     "Tất cả bệnh nhân đều không đáp ứng.", "quantifier_scope"),
    ("Each patient received one tablet.",
     "Bệnh nhân nhận một viên.", "quantifier_scope"),
    ("All patients recovered.",
     "Bệnh nhân hồi phục.", "quantifier_scope"),
    # (3) ngoặc / đơn vị
    ("Dose (5 mg) daily.",
     "Liều (5 mg mỗi ngày.", "bracket_unpaired"),
    ("Dose [5 mg] daily.",
     "Liều (5 mg] mỗi ngày.", "bracket_unpaired"),
    ("Dose (5 mg) daily.",
     "Liều 5 mg mỗi ngày.", "bracket_missing"),
    ("Dose (5 mg) daily.",
     "Liều () 5 mg mỗi ngày.", "bracket_missing"),
    ("Dose (5 mg) daily.",
     "Liều (10 mg) mỗi ngày.", "bracket_number"),
    ("Dose 5 mg/kg daily.",
     "Liều 5 mg mỗi ngày.", "unit_mismatch"),
    ("Dose 5 mg daily.",
     "Liều 5 mỗi ngày.", "unit_mismatch"),
    ("Glucose 5.5 mmol/L.",
     "Glucose 5,5 mg/dl.", "unit_mismatch"),
    ("Dose 500 mg twice daily.",
     "Liều 500 g hai lần mỗi ngày.", "unit_mismatch"),
    ("Infusion 10 mL/hour.",
     "Truyền 10 ml.", "unit_mismatch"),
    ("Fever lasted 3 days.",
     "Sốt kéo dài 3.", "unit_mismatch"),
    ("Concentration in mg/mL was measured.",
     "Nồng độ được đo.", "unit_mismatch"),
    ("The particle measured 1 \u00b5m across.",
     "Hạt có kích thước 1 mm.", "unit_mismatch"),
    ("Fever and cough lasted three days.",
     "Sốt kéo dài, and cough lasted three days.",
     "leftover_english"),
]
caught = 0
for o, t, want in BAD:
    got = kinds_of(o, t)
    ok = want in got
    caught += ok
    check(f"known-bad bắt {want}: {t[:44]}", ok, f"got={got}")
print(f"SEEDED caught={caught}/{len(BAD)} "
      f"false_positives_good={len(good_bad)}/{len(GOOD)}")

# ------------------------------------------------ quy tắc bỏ qua / ngưỡng
check("bỏ qua: bản dịch trùng gốc (đã vàng giữ gốc, không báo trùng)",
      C.collect_issues([seg(1, "a", "The patient has fever.",
                            "The patient has fever.")]) == [])
check("bỏ qua: user đã sửa / đã duyệt / không cần dịch / pending",
      C.collect_issues([
          seg(1, "a", "No fever.", "Sốt.", edited=True),
          seg(1, "b", "No fever.", "Sốt.", reviewed=True),
          seg(1, "c", "No fever.", "Sốt.", status="no_translate"),
          seg(1, "d", "No fever.", "Sốt.", status="pending")]) == [])
check("từ lạ đứng một mình không báo (tên thuốc/gen hiếm)",
      C.leftover_english_words("Dose of xyzabc given.",
                               "Cho liều xyzabc.") == [])
check("cụm lạ 3 từ liên tiếp bị báo",
      C.leftover_english_words(
          "Glomerular filtration decline occurred.",
          "Hiện tượng glomerular filtration decline xảy ra.")
      == ["glomerular", "filtration", "decline"])
check("tên riêng đầu câu + từ thường sau không báo sai",
      kinds_of("Smith reported recovery in 2020.",
               "Smith báo cáo hồi phục vào năm 2020.") == [])
check("đơn vị tương đương: 5mg = 5 mg, mg/ml = mg / mL, mcg = µg",
      C.unit_pairs("5mg 2 mcg 3 mg/ml")
      == C.unit_pairs("5 mg 2 µg 3 mg / mL"))
check("không tự sửa bản dịch: issue chỉ có lý do + chi tiết",
      all(set(i) == {"page", "seg_key", "kind", "reason_vi",
                     "detail", "severity", "yellow"}
          for i in C.collect_issues(
              [seg(2, "x", "No fever.", "Sốt.")])))
check("tổng kết tiếng Việt + đếm theo kind",
      C.summary_vi(C.collect_issues(
          [seg(2, "x", "No fever.", "Sốt."),
           seg(3, "y", "Dose 5 mg.", "Liều 5.")]))
      .startswith("Phát hiện 2 chỗ cần soát chất lượng")
      and C.summary_vi([]).startswith("Không phát hiện"))

# ------------------------------------------------ nối dây catalog/report
from app import edit_review as ER  # noqa: E402

segs = [seg(4, "a", "No fever was observed.", "Quan sát thấy sốt."),
        seg(4, "b", "Dose 5 mg daily.", "Liều 5 mg mỗi ngày.")]
check("edit_review.core1694_issues bắt đúng 1",
      [i["kind"] for i in ER.core1694_issues(segs)]
      == ["negation_missing"])
rows = ER.review_first_pages(segs)
check("review_first: trang 4 có core1694=1 và điểm > 0",
      rows and rows[0]["page"] == 4 and rows[0]["core1694"] == 1
      and rows[0]["score"] > 0, str(rows))
qrows = ER.quality_rows(segs)
check("quality_rows: dòng báo cáo nhắc Anh sót/phủ định/ngoặc-đơn vị",
      qrows and "Anh sót/phủ định/ngoặc-đơn vị" in qrows[0]["text"],
      str(qrows))

from app import user_edits as UE  # noqa: E402

check("user_edits: mọi kind có nhãn lý do tiếng Việt",
      all(k in UE.REASON_VI for k in C.KIND_LABELS_VI),
      str([k for k in C.KIND_LABELS_VI
           if k not in UE.REASON_VI]))

# Menu trình sửa: không thêm điều khiển (5 nhóm, mục Danh sách giữ
# nguyên số lượng, chỉ đổi tên mục cũ).
_src = open(os.path.join(os.path.dirname(__file__), "..", "app",
                         "edit_window.py"), encoding="utf-8").read()
_tree = ast.parse(_src)
_groups = None
for _node in ast.walk(_tree):
    if isinstance(_node, ast.Assign) and any(
            isinstance(t, ast.Attribute) and t.attr == "_tool_groups"
            for t in _node.targets):
        _groups = _node.value
        break
_group_labels = [el.elts[0].value for el in _groups.elts]
_item_counts = [len(el.elts[1].elts) for el in _groups.elts]
check("giao diện: 5 nhóm menu, số mục từng nhóm sau hợp nhất "
      "(9/12/4/4/5: Danh sách +1 Thuốc/liều lane B), "
      "mục lane A là đổi tên mục cũ",
      _group_labels == ["Thuật ngữ ▾", "Danh sách ▾",
                        "Cấu trúc đoạn ▾", "Xuất & so ▾",
                        "Hiển thị ▾"]
      and _item_counts == [9, 12, 4, 4, 5]
      and "Bảng/công thức/cấu trúc/Anh sót/phủ định/link…"
      in _src
      and "Thuốc/liều soát riêng…" in _src
      and "Bảng/công thức/chú thích hình…" not in _src,
      f"{_group_labels} {_item_counts}")

# 0 mạng / 0 Google-Lens trong module mới (kiểm nguồn).
_core_src = open(os.path.join(os.path.dirname(__file__), "..", "app",
                              "core1694_a.py"),
                 encoding="utf-8").read()
check("core1694_a: không import mạng/Google/Lens",
      not any(w in _core_src for w in
              ("import socket", "urllib", "requests", "http.client",
               "google_browser", "ocr_lens", "translate_paragraph")))

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
