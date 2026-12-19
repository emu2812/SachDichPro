"""1.6.9.1 Lane A: kiem tra o bang / cong thuc / chu thich hinh-bang.
Ham thuan, du lieu tong hop, 0 mang, 0 GUI. Chi gan co + liet ke,
khong doan chu. Gom ca toa do o suy tu seg_id catalog Office:
docx-t{ti}-r{ri}-c{ci}, pptx-s{si}-t{hi}-r{ri}-c{ci},
xlsx-{sheet}!{coordinate}."""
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


from app import core1691_a as C  # noqa: E402


def seg(page, sid, orig, trans, role="body", status="translated",
        **kw):
    d = {"page": page, "seg_id": sid, "seg_key": f"{page}:{sid}",
         "orig": orig, "trans": trans, "status": status,
         "role": role, "flags": [], "reason_code": "",
         "edited": False, "reviewed": False, "bbox": None,
         "is_label": False}
    d.update(kw)
    return d


def cell(page, sid, orig, trans, table_id="t1", row=0, col=0, **kw):
    return seg(page, sid, orig, trans, role="table_cell",
               table_id=table_id, row=row, col=col, **kw)


def kinds(issues):
    return [i["kind"] for i in issues]


# --- (1) so trong o bang -----------------------------------------------------
check("bang: so dung thi khong bao",
      C.table_cell_issues([cell(1, "a", "5 mg/kg", "5 mg/kg")]) == [])
check("bang: lieu doi bi bat, neu ro o + so thieu",
      kinds(C.table_cell_issues(
          [cell(1, "a", "5 mg/kg", "10 mg/kg", row=2, col=1)]))
      == ["cell_number_mismatch"])
check("bang: dau thap phan phay/cham la mot (1,5 = 1.5)",
      C.table_cell_issues([cell(1, "a", "1,5 mg", "1.5 mg")]) == []
      and C.table_cell_issues([cell(1, "a", "1.5 mg", "1,5 mg")])
      == [])
check("bang: nhom nghin 1.000 = 1,000 = 1000",
      C.table_cell_issues(
          [cell(1, "a", "1.000 cells", "1000 tế bào")]) == []
      and C.table_cell_issues(
          [cell(1, "a", "1,000 cells", "1.000 tế bào")]) == [])
check("bang: mo ho 1.500 chap nhan cach doc thap phan 1,5",
      C.table_cell_issues([cell(1, "a", "1.500", "1,5")]) == [])
check("bang: 0.125 luon la thap phan, khong phai 125",
      C.table_cell_issues([cell(1, "a", "0.125", "0,125")]) == []
      and kinds(C.table_cell_issues([cell(1, "a", "0.125", "125")]))
      == ["cell_number_mismatch"])
check("bang: 1.000,5 = 1,000.5",
      C.table_cell_issues([cell(1, "a", "1.000,5", "1,000.5")]) == [])
check("bang: mat dau % la lech so (50% khac 50)",
      kinds(C.table_cell_issues([cell(1, "a", "50%", "50")]))
      == ["cell_number_mismatch"]
      and C.table_cell_issues([cell(1, "a", "50%", "50 %")]) == [])
check("bang: khoang 5-10 giu nguyen, doi dau khoang la lech",
      C.table_cell_issues([cell(1, "a", "5-10", "5–10")]) == []
      and kinds(C.table_cell_issues([cell(1, "a", "5-10", "5-12")]))
      == ["cell_number_mismatch"])
check("bang: so am mat dau tru la lech",
      kinds(C.table_cell_issues([cell(1, "a", "-5", "5")]))
      == ["cell_number_mismatch"])
check("bang: 10^-3 = 0,001",
      C.table_cell_issues([cell(1, "a", "10^-3 M", "0,001 M")]) == [])
check("bang: so muc 3.2.1 khop nguyen van",
      C.table_cell_issues([cell(1, "a", "3.2.1", "3.2.1")]) == []
      and kinds(C.table_cell_issues([cell(1, "a", "3.2.1", "3.2.2")]))
      == ["cell_number_mismatch"])
check("bang: o goc khong so, dich them so giai thich khong bao",
      C.table_cell_issues(
          [cell(1, "a", "Negative", "Âm tính (nhóm 2)")]) == [])
check("bang: than bai khong phai o bang thi bo qua",
      C.table_cell_issues(
          [seg(1, "a", "Dose 5 mg daily.", "Liều 10 mg mỗi ngày.")])
      == [])

# --- (1) trung o / lo luoi / sai o / chua dich --------------------------------
dup = C.table_cell_issues([
    cell(3, "a", "Age (years)", "Tuổi (năm)", row=0, col=0),
    cell(3, "b", "Sex", "Giới tính", row=0, col=0)])
check("bang: hai doan cung o goc khac nhau bi bat",
      kinds(dup) == ["cell_duplicate_coord"]
      and dup[0]["row"] == 0 and dup[0]["col"] == 0, str(dup))
check("bang: o gop lap lai goc giong het khong bao",
      C.table_cell_issues([
          cell(3, "a", "Total", "Tổng", row=0, col=0),
          cell(3, "b", "Total", "Tổng", row=0, col=0)]) == [])

grid = [cell(4, f"c{r}{c}", f"v{r}{c}", f"v{r}{c}", row=r, col=c)
        for r in range(3) for c in range(3) if (r, c) != (1, 1)]
gaps = C.table_cell_issues(grid)
check("bang: lo giua luoi 3x3 bi bat dung toa do",
      kinds(gaps) == ["cell_grid_gap"] and gaps[0]["row"] == 1
      and gaps[0]["col"] == 1 and gaps[0]["seg_key"] == "",
      str(gaps))
sparse = [cell(4, "a", "x", "x", row=0, col=0),
          cell(4, "b", "x", "x", row=0, col=5),
          cell(4, "c", "x", "x", row=5, col=0),
          cell(4, "d", "x", "x", row=5, col=5)]
check("bang: luoi thua (o gop/layout) khong bao lo",
      C.table_cell_issues(sparse) == [])

swap = C.table_cell_issues([
    cell(5, "a", "5", "10", row=1, col=0),
    cell(5, "b", "10", "5", row=1, col=1)])
check("bang: hai o trao gia tri bao doi cho, neu ro o kia",
      kinds(swap) == ["cell_value_swapped"]
      and "hàng 1, cột 1" in swap[0]["reason_vi"], str(swap))
cycle = C.table_cell_issues([
    cell(5, "a", "1", "2", row=0, col=0),
    cell(5, "b", "2", "3", row=0, col=1),
    cell(5, "c", "3", "1", row=0, col=2)])
check("bang: vong xoay 3 o bao sai o tung o",
      kinds(cycle) == ["cell_value_wrong_cell"] * 3, str(cycle))
not_swap = C.table_cell_issues([
    cell(5, "a", "5", "10", row=1, col=0),
    cell(5, "b", "10", "10", row=1, col=1)])
check("bang: tong so ca bang sai thi bao lech so thuong, khong doi cho",
      kinds(not_swap) == ["cell_number_mismatch"], str(not_swap))

check("bang: o dich trong bi bat chua dich",
      kinds(C.table_cell_issues(
          [cell(6, "a", "Patient group", "")]))
      == ["cell_untranslated"])
check("bang: o con nguyen tieng Anh dai bi bat",
      kinds(C.table_cell_issues([cell(
          6, "a", "Patients with severe renal impairment",
          "Patients with severe renal impairment")]))
      == ["cell_untranslated"])
check("bang: nhan ngan giu nguyen (Total/CD4) khong bao",
      C.table_cell_issues([cell(6, "a", "Total", "Total"),
                           cell(6, "b", "CD4", "CD4", col=1)]) == [])
check("bang: user da sua/duyet giu nguyen thi khong bao",
      C.table_cell_issues([cell(
          6, "a", "Patients with severe renal impairment",
          "Patients with severe renal impairment", edited=True)])
      == [])
check("bang: segment dang cho dich bo qua",
      C.table_cell_issues([cell(6, "a", "Patient group", "",
                                status="pending")]) == [])

# --- (1) toa do suy tu seg_id catalog Office ----------------------------------
check("seg_id docx-t{ti}-r{ri}-c{ci} suy dung toa do",
      C.parse_cell_seg_id("docx-t2-r3-c1") == ("docx-t2", 3, 1, "docx"))
check("seg_id pptx-s{si}-t{hi}-r{ri}-c{ci} suy dung toa do",
      C.parse_cell_seg_id("pptx-s4-t1-r0-c2")
      == ("pptx-s4-t1", 0, 2, "pptx"))
check("seg_id xlsx-{sheet}!B3 suy dung hang/cot",
      C.parse_cell_seg_id("xlsx-Data!B3") == ("xlsx-Data", 3, 2, "xlsx")
      and C.parse_cell_seg_id("xlsx-Sheet 1!AA10")
      == ("xlsx-Sheet 1", 10, 27, "xlsx"))
check("seg_id thuong khong phai o bang",
      C.parse_cell_seg_id("body-12") is None)

docx_cells = [
    seg(7, "docx-t1-r1-c0", "5", "10"),
    seg(7, "docx-t1-r1-c1", "10", "5"),
]
docx_issues = C.table_cell_issues(docx_cells)
check("catalog docx thieu truong toa do van bat doi cho dung o",
      kinds(docx_issues) == ["cell_value_swapped"]
      and docx_issues[0]["table_id"] == "docx-t1"
      and docx_issues[0]["row"] == 1 and docx_issues[0]["col"] == 0,
      str(docx_issues))
pptx_cells = [
    seg(8, "pptx-s2-t0-r0-c0", "Age", "Tuổi"),
    seg(8, "pptx-s2-t0-r0-c0", "Sex", "Giới"),
]
# hai segment trung seg_id nhung seg_key khac trang de phan biet
pptx_cells[1]["page"] = 8
pptx_cells[1]["seg_key"] = "8:pptx-s2-t0-r0-c0-b"
pptx_issues = C.table_cell_issues(pptx_cells)
check("catalog pptx thieu truong toa do van bat trung o",
      kinds(pptx_issues) == ["cell_duplicate_coord"]
      and pptx_issues[0]["table_id"] == "pptx-s2-t0", str(pptx_issues))
xlsx_cells = [
    seg(1, "xlsx-Data!B2", "5", "10"),
    seg(1, "xlsx-Data!B4", "10", "5"),
]
xlsx_issues = C.table_cell_issues(xlsx_cells)
check("catalog xlsx bat doi cho, khong bao lo hang trong cua sheet thua",
      kinds(xlsx_issues) == ["cell_value_swapped"]
      and xlsx_issues[0]["row"] == 2 and xlsx_issues[0]["col"] == 2,
      str(xlsx_issues))
check("toa do trong seg_key (trang:seg_id) cung suy duoc",
      C.cell_coord({"seg_key": "9:docx-t0-r2-c3"})["row"] == 2)
check("truong toa do thang truong suy tu seg_id",
      C.cell_coord({"seg_id": "docx-t0-r2-c3", "row": 9,
                    "table_id": "bang-rieng"})["row"] == 9)

# --- (2) cong thuc -------------------------------------------------------------
check("cong thuc: van xuoi thuong khong bao",
      C.formula_issues(
          "The well-known T-cell response increased over time.",
          "Đáp ứng tế bào T quen thuộc tăng theo thời gian.") == [])
check("cong thuc: Hy Lap giu nguyen thi khong bao",
      C.formula_issues("TNF-α and IFN-γ levels rose.",
                       "Nồng độ TNF-α và IFN-γ tăng.") == [])
check("cong thuc: mat chu Hy Lap bi bat",
      kinds(C.formula_issues("TNF-α levels rose.",
                             "Nồng độ TNF tăng."))
      == ["formula_greek"])
check("cong thuc: α phien am thanh alpha/anpha van bao (giu Hy Lap)",
      kinds(C.formula_issues("TNF-α levels rose.",
                             "Nồng độ TNF-alpha tăng."))
      == ["formula_greek"]
      and kinds(C.formula_issues("TNF-α levels rose.",
                                 "Nồng độ TNF-anpha tăng."))
      == ["formula_greek"])
check("cong thuc: Hy Lap doi thu tu bi bat",
      kinds(C.formula_issues("α then β subunits",
                             "tiểu đơn vị β rồi α"))
      == ["formula_greek"])
check("cong thuc: µ (micro) = μ (Hy Lap) khong bao",
      C.formula_issues("5 µg/mL", "5 μg/mL") == [])
check("cong thuc: dich them Hy Lap thua bi bat",
      kinds(C.formula_issues("TNF levels rose.",
                             "Nồng độ TNF-α tăng."))
      == ["formula_greek"])

check("cong thuc: x² = x^2, H₂O = H2O, Ca²⁺ = Ca2+ khong bao",
      C.formula_issues("x² + H₂O + Ca²⁺", "x^2 + H2O + Ca2+") == [])
check("cong thuc: 10^-3 = 10⁻³ khong bao",
      C.formula_issues("10^-3 M solution", "dung dịch 10⁻³ M") == [])
check("cong thuc: mat chi so duoi H2O -> HO bi bat",
      kinds(C.formula_issues("H2O was added.", "HO được thêm vào."))
      == ["formula_script"])
check("cong thuc: x_2 mat chi so bi bat, a_n giu nguyen khong bao",
      kinds(C.formula_issues("value x_2 here", "giá trị x2 ở đây"))
      == ["formula_script"]
      and C.formula_issues("term a_n here", "số hạng a_n ở đây") == [])
check("cong thuc: dien tich CD4+ mat dau + chi bao chi so, khong bao toan tu",
      kinds(C.formula_issues("CD4+ T cells", "Tế bào T CD4"))
      == ["formula_script"])
check("cong thuc: IFN-α2 doi so chi so bi bat",
      "formula_script" in kinds(C.formula_issues(
          "IFN-α2 treatment", "điều trị IFN-α3")))

check("cong thuc: placeholder giu du + dung thu tu khong bao",
      C.formula_issues("dose __SD0__ and __SDF1__ here",
                       "liều __SD0__ và __SDF1__ ở đây") == [])
check("cong thuc: placeholder mat bi bat",
      kinds(C.formula_issues("dose __SDF0__ here", "liều ở đây"))
      == ["formula_placeholder"])
check("cong thuc: placeholder doi thu tu bi bat",
      kinds(C.formula_issues("__SD0__ then __SD1__",
                             "__SD1__ rồi __SD0__"))
      == ["formula_placeholder"])
check("cong thuc: placeholder lech khoang trang __ SD 0 __ van nhan",
      C.formula_issues("dose __SD0__ here",
                       "liều __ SD 0 __ ở đây") == [])

check("cong thuc: mat toan tu + bi bat",
      kinds(C.formula_issues("a = b + c", "a = b"))
      == ["formula_operator"])
check("cong thuc: ≤ = <=, → giu nguyen khong bao",
      C.formula_issues("p ≤ 0.05, A → B", "p <= 0,05, A → B") == [])
check("cong thuc: mat mui ten duong truyen bi bat",
      kinds(C.formula_issues("A → B → C", "A → B C"))
      == ["formula_operator"])
check("cong thuc: khoang so 5-10 doi gach en-dash khong bao toan tu",
      C.formula_issues("dose 5-10 mg", "liều 5–10 mg") == [])
check("cong thuc: gach ngang van xuoi 'word - word' khong dem toan tu",
      C.formula_issues("cells - patients were grouped by age.",
                       "tế bào, bệnh nhân được nhóm theo tuổi.") == []
      and kinds(C.formula_issues("value x - y here",
                                 "giá trị x y ở đây"))
      == ["formula_operator"])
check("cong thuc: 3 x 4 = 3 × 4 khong bao",
      C.formula_issues("grid 3 x 4 cells", "lưới 3 × 4 ô") == [])
seg_formula = C.formula_issues_segments([
    seg(11, "a", "TNF-α rose.", "TNF tăng."),
    seg(12, "b", "Plain prose here.", "Văn xuôi thường ở đây.")])
check("cong thuc theo danh muc kem trang/seg_key",
      len(seg_formula) == 1 and seg_formula[0]["page"] == 11
      and seg_formula[0]["seg_key"] == "11:a", str(seg_formula))

# --- (3) chu thich hinh/bang ----------------------------------------------------
def caption(page, sid, orig, trans):
    return seg(page, sid, orig, trans, role="caption")


book_ok = [
    seg(20, "b1", "As shown in Figure 3.2 and Table 3.1, cells divide.",
        "Như Hình 3.2 và Bảng 3.1, tế bào phân chia."),
    caption(20, "c1", "Figure 3.2. Activation of complement.",
            "Hình 3.2. Hoạt hoá bổ thể."),
    caption(21, "c2", "Table 3.1. Patient characteristics.",
            "Bảng 3.1. Đặc điểm bệnh nhân."),
]
check("chu thich: dung so + duoc dan chieu thi khong bao",
      C.caption_number_issues(book_ok) == [],
      str(C.caption_number_issues(book_ok)))
check("chu thich: sai so o ban dich bi bat",
      kinds(C.caption_number_issues([
          seg(20, "b1", "See Figure 3.2 for details.",
              "Xem Hình 3.2 để biết chi tiết."),
          caption(20, "c1", "Figure 3.2. Activation.",
                  "Hình 3.3. Hoạt hoá.")]))
      == ["caption_number_mismatch"])
check("chu thich: Figure dich thanh Bang bi bat sai loai",
      kinds(C.caption_number_issues([
          caption(20, "c1", "Figure 3.2. Activation.",
                  "Bảng 3.2. Hoạt hoá.")]))
      == ["caption_number_mismatch"])
check("chu thich: mat dau so o ban dich bi bat",
      kinds(C.caption_number_issues([
          caption(20, "c1", "Figure 3.2. Activation of complement.",
                  "Hoạt hoá bổ thể.")]))
      == ["caption_number_mismatch"])
dup_cap = C.caption_number_issues([
    seg(20, "b1", "See Figure 3.2.", "Xem Hình 3.2."),
    caption(20, "c1", "Figure 3.2. Activation.", "Hình 3.2. Hoạt hoá."),
    caption(25, "c2", "Figure 3.2. Another activation.",
            "Hình 3.2. Hoạt hoá khác.")])
check("chu thich: trung so bi bat o chu thich sau",
      kinds(dup_cap) == ["caption_duplicate"]
      and dup_cap[0]["page"] == 25, str(dup_cap))
check("chu thich: muc luc hinh khong tinh trung so",
      C.caption_number_issues([
          seg(2, "lof", "Figure 3.2. Activation of complement .... 20",
              "Hình 3.2. Hoạt hoá bổ thể .... 20"),
          seg(20, "b1", "See Figure 3.2.", "Xem Hình 3.2."),
          caption(20, "c1", "Figure 3.2. Activation.",
                  "Hình 3.2. Hoạt hoá.")]) == [])
gap_cap = C.caption_number_issues([
    seg(20, "b1", "See Figures 3.1-3.4.", "Xem Hình 3.1-3.4."),
    caption(20, "c1", "Figure 3.1. First.", "Hình 3.1. Thứ nhất."),
    caption(21, "c2", "Figure 3.2. Second.", "Hình 3.2. Thứ hai."),
    caption(22, "c4", "Figure 3.4. Fourth.", "Hình 3.4. Thứ tư.")])
check("chu thich: thieu 3.3 trong day + dan chieu khoang bat thieu",
      sorted(kinds(gap_cap)) == ["caption_ref_missing",
                                 "caption_sequence_gap"],
      str(gap_cap))
check("chu thich: trich doan thua so khong bao thieu day",
      "caption_sequence_gap" not in kinds(C.caption_number_issues([
          caption(20, "c1", "Figure 1. First.", "Hình 1. Thứ nhất."),
          caption(30, "c5", "Figure 5. Fifth.", "Hình 5. Thứ năm."),
          caption(40, "c9", "Figure 9. Ninth.", "Hình 9. Thứ chín.")])))
check("chu thich: dan chieu khong co chu thich bi bat",
      kinds(C.caption_number_issues([
          seg(20, "b1", "Results are summarised in Table 7.3 below.",
              "Kết quả tóm tắt ở Bảng 7.3 dưới đây.")]))
      == ["caption_ref_missing"])
check("chu thich: dan chieu panel 3.2A khop chu thich 3.2",
      C.caption_number_issues([
          seg(20, "b1", "See Figure 3.2A for the pathway.",
              "Xem Hình 3.2A về con đường này."),
          caption(20, "c1", "Figure 3.2. Activation.",
                  "Hình 3.2. Hoạt hoá.")]) == [])
check("chu thich: cau than bai mo dau Figure...shows la dan chieu, khong phai chu thich trung",
      C.caption_number_issues([
          seg(20, "b1", "Figure 3.2 shows the activation pathway.",
              "Hình 3.2 cho thấy con đường hoạt hoá."),
          caption(21, "c1", "Figure 3.2. Activation pathway.",
                  "Hình 3.2. Con đường hoạt hoá.")]) == [])
unref = C.caption_number_issues([
    seg(20, "b1", "See Figure 3.1.", "Xem Hình 3.1."),
    caption(20, "c1", "Figure 3.1. First.", "Hình 3.1. Thứ nhất."),
    caption(21, "c2", "Figure 3.2. Second.", "Hình 3.2. Thứ hai.")])
check("chu thich: khong ai dan la info rieng",
      kinds(unref) == ["caption_unreferenced"]
      and unref[0]["page"] == 21, str(unref))
check("chu thich: sach khong dan chieu nao thi khong bao info loan",
      C.caption_number_issues([
          caption(20, "c1", "Figure 3.1. First.", "Hình 3.1. Thứ nhất."),
          caption(21, "c2", "Figure 3.2. Second.",
                  "Hình 3.2. Thứ hai.")]) == [])
check("chu thich: so La Ma va so A-rap la hai day rieng",
      C.caption_number_issues([
          seg(5, "b1", "See Table IV and Table 4.", "Xem Bảng IV và Bảng 4."),
          caption(5, "c1", "Table IV. Front matter table.",
                  "Bảng IV. Bảng phần đầu."),
          caption(50, "c2", "Table 4. Body table.",
                  "Bảng 4. Bảng thân bài.")]) == [])

# --- tong ket -------------------------------------------------------------------
all_issues = C.collect_issues(book_ok + [
    cell(30, "x", "5 mg", "10 mg"),
    seg(31, "y", "TNF-α rose.", "TNF tăng.")])
counts = C.summary_counts(all_issues)
check("tong ket: dem theo kind dung",
      counts == {"cell_number_mismatch": 1, "formula_greek": 1},
      str(counts))
check("tong ket: dong tieng Viet co tong + nhan kind",
      C.summary_vi(all_issues).startswith("Phát hiện 2 chỗ cần soát")
      and "ô bảng lệch/thiếu số" in C.summary_vi(all_issues)
      and "chữ Hy Lạp" in C.summary_vi(all_issues),
      C.summary_vi(all_issues))
check("tong ket: khong loi thi noi ro khong phat hien",
      C.summary_vi([]).startswith("Không phát hiện")
      and C.summary_counts([]) == {})

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
