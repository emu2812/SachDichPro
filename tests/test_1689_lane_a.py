"""1.6.8.9 lane A: hoc tu sua tay, nhat quan thuat ngu, doan kho,
nhay trang in/chuong, phien soát, uoc luong thoi gian, kiem dau/font,
sao luu/hoan tac phien, don khoang trang/dau cau, viet tat, tran
khung, uu tien soát vang, ten rieng, nhac sao luu. Tong hop, 0 mang."""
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


from app import user_edits as UE  # noqa: E402

ROOT = _isolate.ROOT
store = UE.EditStore(os.path.join(ROOT, "lane_a.db"))
BOOK = "bk-lane-a"


def seg(page, sid, orig, trans, status="translated", role="body",
        flags=None, edited=False, bbox=None):
    return {"page": page, "seg_id": sid, "seg_key": f"{page}:{sid}",
            "orig": orig, "trans": trans, "status": status,
            "role": role, "flags": flags or [], "reason_code": "",
            "edited": edited, "reviewed": False, "bbox": bbox,
            "is_label": len(orig.split()) <= 3 and role == "body"}


# --- danh muc tong hop -----------------------------------------------------
rows = [
    seg(1, "a", "Complement system", "Hệ thống bổ sung",
        role="heading"),
    seg(2, "a", "Complement system", "Hệ bổ thể", role="heading"),
    seg(3, "a", "The complement system activates quickly in serum.",
        "Hệ thống bổ sung hoạt hóa nhanh trong huyết thanh."),
    seg(4, "a", "Complement proteins circulate in blood.",
        "Protein bổ thể lưu thông trong máu."),
    seg(5, "a", "Antibody", "Kháng thể", role="heading"),
    seg(6, "a", "Antibody", "Chất kháng thể", role="heading"),
    seg(7, "a", "The antibody binds the antigen with high affinity.",
        "Chất kháng thể gắn kháng nguyên với ái lực cao."),
    seg(8, "a", "Dose is 5 mg/kg every 8 hours for adults.",
        "Liều 5 mg/kg mỗi 8 giờ cho người lớn."),
]
store.replace_segments(BOOK, rows)
segs = store.list_segments(BOOK)
check("danh muc tong hop", len(segs) == 8, str(len(segs)))

# --- (1) hoc tu sua tay: doan ngan sua lap lai ------------------------------
store.save_edit(BOOK, "Complement system", "Hệ bổ thể",
                scope="occurrence", prev_trans="Hệ thống bổ sung",
                page=1, seg_id="a")
store.save_edit(BOOK, "Complement system", "Hệ bổ thể",
                scope="occurrence", prev_trans="Hệ thống bổ sung",
                page=2, seg_id="a")
# cum sua lap lai trong doan dai
store.save_edit(
    BOOK, "The antibody binds the antigen with high affinity.",
    "Kháng thể gắn kháng nguyên với ái lực cao.", scope="occurrence",
    prev_trans="Chất kháng thể gắn kháng nguyên với ái lực cao.",
    page=7, seg_id="a")
store.save_edit(
    BOOK, "Each antibody molecule has two binding sites in total.",
    "Mỗi phân tử kháng thể có hai vị trí gắn.",
    scope="occurrence",
    prev_trans="Mỗi phân tử chất kháng thể có hai vị trí gắn.",
    page=9, seg_id="a")
segs = store.list_segments(BOOK)
sugg = UE.learned_term_suggestions(store, BOOK, segs, glossary={},
                                   threshold=2)
by_term = {s["term"].lower(): s for s in sugg}
check("goi y thuat ngu doan ngan sua 2 lan",
      "complement system" in by_term
      and by_term["complement system"]["trans"] == "Hệ bổ thể"
      and by_term["complement system"]["times"] >= 2,
      str(sugg))
check("goi y cum sua lap lai co thuat ngu ung vien",
      any(s["trans"] == "kháng thể" or s["trans"] == "Kháng thể"
          for s in sugg), str(sugg))
# nguong 3 thi khong goi y nua
check("nguong nguoi dung chon duoc ton trong",
      UE.learned_term_suggestions(store, BOOK, segs, {}, 3) == []
      or all(s["times"] >= 3 for s in
             UE.learned_term_suggestions(store, BOOK, segs, {}, 3)))
# duyet: ap doan chua sua, khong ghi de sua tay, hoan tac ca lo
comp = by_term["complement system"]
rep = UE.apply_learned_term(store, BOOK, segs, comp["term"],
                            comp["trans"], comp["old_phrases"])
segs2 = store.list_segments(BOOK)
p3 = [s for s in segs2 if s["page"] == 3][0]
check("duyet thuat ngu ap vao doan dai chua sua",
      "Hệ bổ thể" in p3["trans"] and rep["segments"] >= 1,
      f"{rep} {p3['trans']}")
check("khong goi y lai sau khi duyet",
      all(s["term"].lower() != "complement system" for s in
          UE.learned_term_suggestions(store, BOOK, segs2, {}, 2)))
undone = UE.bulk_replace_undo(store, rep["edit_ids"])
segs3 = store.list_segments(BOOK)
p3b = [s for s in segs3 if s["page"] == 3][0]
check("hoan tac ca lo thuat ngu da duyet",
      undone == rep["segments"] and "Hệ thống bổ sung" in p3b["trans"],
      f"{undone} {p3b['trans']}")
# bo qua goi y
store.set_learned_decision(BOOK, "Antibody", "Kháng thể", "dismissed")
check("bo qua thi khong goi y lai",
      all(not (s["term"] == "Antibody" and s["trans"] == "Kháng thể")
          for s in UE.learned_term_suggestions(store, BOOK, segs3,
                                               {}, 2)))

# --- (2) nhat quan thuat ngu -------------------------------------------------
issues = UE.term_consistency_issues(segs3, glossary={})
terms = {i["term"].lower(): i for i in issues}
check("nhat quan: antibody 2 cach dich + dem/trang",
      "antibody" in terms
      and len([v for v in terms["antibody"]["variants"]
               if v["total"] > 0]) >= 2, str(issues))
if "antibody" in terms:
    variants = [v["trans"] for v in terms["antibody"]["variants"]]
    prev = UE.consistency_preview(segs3, "Antibody", "Kháng thể",
                                  variants)
    check("xem truoc nhat quan dem doan se doi",
          prev["affected"] >= 1, str(prev))
    rep2 = UE.consistency_apply(store, BOOK, segs3, "Antibody",
                                "Kháng thể", variants)
    segs4 = store.list_segments(BOOK)
    p7 = [s for s in segs4 if s["page"] == 7][0]
    check("ap nhat quan khong ghi de doan da sua tay",
          p7["trans"].startswith("Kháng thể")
          and rep2["skipped_edited"] >= 0, f"{rep2} {p7['trans']}")
    UE.bulk_replace_undo(store, rep2["edit_ids"])

# --- (5) doan kho --------------------------------------------------------------
store.set_hard(BOOK, "3:a", 3, rows[2]["orig"],
               note="câu khó, hỏi lại", on=True)
segs5 = store.list_segments(BOOK)
hard = [s for s in segs5 if s.get("hard")]
check("ghim doan kho kem ghi chu, ben trong danh muc",
      len(hard) == 1 and hard[0]["hard_note"] == "câu khó, hỏi lại")
out_txt = os.path.join(ROOT, "doan-kho.txt")
n = UE.export_hard_list(store, BOOK, segs5, out_txt)
check("xuat danh sach doan kho",
      n == 1 and "câu khó" in open(out_txt, encoding="utf-8").read())
# danh muc dung lai doi seg_id: gan lai theo trang + chu goc
rows_b = [dict(r) for r in rows]
rows_b[2] = dict(rows_b[2], seg_id="zz")
store.replace_segments(BOOK, rows_b)
segs6 = store.list_segments(BOOK)
check("doan kho gan lai khi seg_id doi",
      any(s.get("hard") and s["page"] == 3 for s in segs6))
store.set_hard(BOOK, "3:a", 3, rows[2]["orig"], on=False)
check("bo ghim doan kho",
      not any(s.get("hard") for s in store.list_segments(BOOK)))

# --- nhay trang in ---------------------------------------------------------------
hf = [seg(p, "hf", f"Chapter 2 Immunity {p + 50}", f"Chương 2 {p + 50}",
          role="header_footer") for p in range(1, 8)]
pmap = UE.printed_page_map(hf + rows)
check("do lech trang in tu dau trang",
      pmap["offset"] == -50 and pmap["map"].get(53) == 3, str(pmap))
check("thieu bang chung thi khong doan trang in",
      UE.printed_page_map(rows)["offset"] is None)

# --- uoc luong thoi gian + chuong soát truoc --------------------------------------
yellow = [seg(i, "y", f"Segment number {i} about cells and tissues.",
              f"Đoạn {i} về tế bào.", status="yellow",
              flags=["term"]) for i in range(1, 31)]
eta0 = UE.review_eta(yellow, actions=1, elapsed_sec=30)
check("chua du du lieu thi khong bia uoc luong",
      eta0["eta_minutes"] is None and eta0["remaining"] == 30)
eta = UE.review_eta(yellow, actions=10, elapsed_sec=600)
check("uoc luong theo toc do phien that",
      eta["per_hour"] == 60.0 and eta["eta_minutes"] == 30, str(eta))
ch_prio = UE.chapter_priority(
    yellow[:1] + [seg(60, "n", "Dose text here for testing purposes.",
                      "Liều.", status="number_mismatch",
                      flags=["num"])],
    [("Chương 1", 1, 50), ("Chương 2", 51, 100)])
check("chuong lech so soát truoc chuong vang thuong",
      ch_prio[0]["title"] == "Chương 2", str(ch_prio))

# --- kiem dau/font + tran khung -----------------------------------------------------
bad = [
    seg(1, "a", "Cells produce antibodies in lymphoid tissue today.",
        "Tế bào sản xuất kháng thể � trong mô bạch huyết."),
    seg(2, "a", "The serum contains many different proteins here.",
        "Huy\u1ebft thanh ch\u01b0\u0301a nhi\u1ec1u protein kha\u0301c nhau."),
    seg(3, "a", "A normal translated segment about immunity here.",
        "Một đoạn dịch bình thường về miễn dịch ở đây."),
    seg(4, "a", "A short source segment about cells in tissue.",
        "Bản dịch rất dài " * 12),
]
vi = UE.vi_text_issues(bad)
kinds = {i["kind"] for i in vi}
check("kiem dau/font bat ky tu thay the",
      "replacement" in kinds, str(vi))
check("doan sach khong bi bao loi",
      all(i["page"] != 3 for i in vi), str(vi))
over = UE.overflow_risks(bad)
check("canh bao doan dich dai tran khung + goi y rut gon",
      len(over) == 1 and over[0]["page"] == 4
      and "Rút gọn" in over[0]["suggestion"], str(over))

# --- don khoang trang/dau cau/viet hoa ----------------------------------------------
dirty = [
    seg(1, "a", "Cells bind antigens. Then they divide quickly.",
        "tế bào gắn kháng nguyên .rồi  chúng phân chia nhanh ,rất nhanh.."),
    seg(2, "a", "Dose 5 mg/kg every 8 hours, ratio 1.5 in adults.",
        "Liều 5 mg/kg mỗi 8 giờ , tỉ lệ 1.5 ở người lớn !!"),
    seg(3, "a", "Edited segment stays exactly as the user wrote it.",
        "đoạn  đã sửa tay .giữ nguyên", edited=True),
]
prev_c = UE.cleanup_preview(dirty)
check("xem truoc don dep theo tung loai",
      prev_c["types"]["double_space"]["count"] >= 1
      and prev_c["types"]["space_before_punct"]["count"] >= 2
      and prev_c["types"]["repeated_punct"]["count"] >= 2
      and prev_c["skipped_edited"] == 1, str(prev_c))
store.replace_segments("bk-clean", dirty)
rep_c = UE.cleanup_apply(store, "bk-clean", dirty,
                         list(UE.CLEANUP_LABELS))
cleaned = {s["page"]: s["trans"]
           for s in store.list_segments("bk-clean")}
check("don dep dung, so/lieu khong doi",
      cleaned[2].startswith("Liều 5 mg/kg")
      and "1.5" in cleaned[2] and "!!" not in cleaned[2]
      and UE.numbers_in(cleaned[2]) == UE.numbers_in(dirty[1]["trans"]),
      str(cleaned))
check("don dep khong ghi de sua tay",
      cleaned[3] == dirty[2]["trans"], str(cleaned))
check("don dep hoa sau dau cau, khong hoa dau doan (co the la "
      "phan tiep cau bi cat)",
      cleaned[1].startswith("tế bào") and "Rồi" in cleaned[1]
      and "  " not in cleaned[1] and " ." not in cleaned[1],
      cleaned[1])
UE.bulk_replace_undo(store, rep_c["edit_ids"])
back = {s["page"]: s["trans"] for s in store.list_segments("bk-clean")}
check("hoan tac ca loat don dep", back[1] == dirty[0]["trans"])

# --- viet tat ------------------------------------------------------------------------
abbr_segs = [
    seg(1, "a", "Immunoglobulin G (IgG) is the main antibody class.",
        "IgG là lớp kháng thể chính."),
    seg(2, "a", "IgG and TNF-α levels rise during infection here.",
        "IgG và TNF-α tăng khi nhiễm trùng."),
    seg(3, "a", "The mRNA vaccine induces strong IgG responses.",
        "Vắc xin mRNA tạo đáp ứng IgG mạnh."),
]
abbrs = {a["abbr"]: a for a in UE.abbreviation_list(abbr_segs)}
check("danh sach viet tat + giai thich lan dau + trang",
      abbrs.get("IgG", {}).get("count") == 3
      and abbrs["IgG"]["first_page"] == 1
      and "Immunoglobulin" in abbrs["IgG"]["expansion"]
      and "mRNA" in abbrs, str(abbrs))

# --- uu tien soát vang ------------------------------------------------------------------
prio_segs = [
    seg(1, "a", "Label", "Nhãn", status="yellow", flags=["lone"]),
    seg(2, "a", "A term segment about complement activation here.",
        "Đoạn thuật ngữ.", status="yellow", flags=["term"]),
    seg(3, "a", "Dose segment with wrong numbers in translation.",
        "Đoạn liều.", status="number_mismatch", flags=["num"]),
    seg(4, "a", "A long segment whose translation lost a sentence.",
        "Đoạn ngắn.", status="yellow", flags=["missing_sentence"]),
]
order = [s["page"] for s in UE.priority_order(prio_segs)]
check("uu tien soát: so/lieu > sot cau > thuat ngu > nhan",
      order == [3, 4, 2, 1], str(order))

# --- ten rieng giu nguyen (co che khong-can-dich) ----------------------------------------
store.mark_no_translate(BOOK, "Roitt")
segs7 = store.list_segments(BOOK)
check("ten rieng trong danh sach giu nguyen",
      "Roitt" in store.list_no_translate(BOOK))
store.unmark_no_translate(BOOK, "Roitt")
check("xoa ten rieng khoi danh sach",
      "Roitt" not in store.list_no_translate(BOOK))

# --- phien sua + sao luu + nhac sao luu -----------------------------------------------------
store.record_session_edits(BOOK, "sess-1", ["x1", "x2"])
check("ghi phien sua ben", len(store.edit_sessions(BOOK)) >= 1)
eid = store.save_edit(BOOK, "Session segment original text here.",
                      "Đoạn phiên sửa.", scope="occurrence",
                      prev_trans="Bản máy.", page=20, seg_id="s")
store.record_session_edits(BOOK, "sess-2", [eid])
n_undo = store.undo_edit_session(BOOK, "sess-2")
check("hoan tac ca phien sua (co sao luu truoc)",
      n_undo == 1
      and os.path.exists(store.db_path + ".bak1"))
rem = UE.backup_reminder_state(store, BOOK, threshold=2)
check("nhac sao luu khi du nguong ban sua chua sao luu",
      rem["should_remind"] and rem["pending"] >= 2, str(rem))
store.set_editor_state(BOOK, "backup_remind_off", True)
check("tat nhac sao luu duoc",
      not UE.backup_reminder_state(store, BOOK, 2)["should_remind"])
store.set_editor_state(BOOK, "backup_remind_off", False)
store.set_editor_state(BOOK, "last_backup_edit_count",
                       rem["total_edits"])
check("sao luu xong thi het nhac",
      not UE.backup_reminder_state(store, BOOK, 2)["should_remind"])

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
