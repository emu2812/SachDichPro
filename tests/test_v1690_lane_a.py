"""1.6.9.0 Lane A: (1) doan trung lap dich 1 lan dung lai ca sach,
sua tay thang ban dung lai; (2) trang OCR/Lens kem xep soát truoc kem
ly do tieng Viet; (3) kiem tra noi cau qua cot/qua trang truoc khi
dich. Google gia dem luot, 0 mang that."""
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


from app import core1690_a as C  # noqa: E402
from app import edit_review as ER  # noqa: E402
from app import user_edits as UE  # noqa: E402
from app.translator import Translator, TranslationMemory  # noqa: E402

ROOT = _isolate.ROOT
SETTINGS = {"translate_provider": "google", "translate_mode": "online_only",
            "online_only": True, "offline_only": False,
            "medical_glossary": False, "specialty": "general",
            "google_batch": False}


def seg(page, sid, orig, trans, status="translated", flags=None,
        edited=False):
    return {"page": page, "seg_id": sid, "seg_key": f"{page}:{sid}",
            "orig": orig, "trans": trans, "status": status,
            "role": "body", "flags": flags or [], "reason_code": "",
            "edited": edited, "reviewed": False, "bbox": None,
            "is_label": False}


# --- (1) chuan hoa trung lap: chi hinh thuc, khong noi dung ----------------
check("trung: khoang trang/dau cau cong/ligature la cung 1 doan",
      C.dup_norm("The  “ﬁrst” cell ,  binds.") ==
      C.dup_norm('The "first" cell, binds.'))
check("trung: tu cat gach noi cuoi dong la cung 1 doan",
      C.dup_norm("The polypep- tide chain folds.") ==
      C.dup_norm("The polypeptide chain folds."))
check("trung: tu ghep gach noi khong bi noi sai",
      C.dup_norm("Insulin- dependent cells respond.") ==
      C.dup_norm("Insulin-dependent cells respond."))
check("khac lieu la khac doan (khong dung lai)",
      C.dup_norm("Dose is 5 mg/kg daily.") !=
      C.dup_norm("Dose is 10 mg/kg daily."))
check("khac phu dinh la khac doan",
      C.dup_norm("Cells do not bind here.") !=
      C.dup_norm("Cells do bind here."))
check("khac hoa/thuong la khac doan",
      C.dup_norm("Complement system") != C.dup_norm("complement system"))

segs = [
    seg(1, "a", "Complement system", "Hệ bổ thể"),
    seg(5, "a", "Complement  system", "Hệ thống bổ sung"),
    seg(9, "a", "Complement system", "Hệ bổ thể"),
    seg(2, "a", "Antibody binds antigen.", "Kháng thể gắn kháng nguyên."),
    seg(7, "a", "Antibody binds antigen.", "Kháng thể gắn kháng nguyên."),
    seg(3, "a", "Unique segment about serum proteins.", "Đoạn riêng."),
]
groups = C.duplicate_groups(segs)
stats = C.duplicate_stats(segs)
check("nhom trung + trang + tiet kiem luot",
      len(groups) == 2 and groups[0]["count"] == 3
      and groups[0]["pages"] == [1, 5, 9]
      and stats["saved_calls"] == 3 and stats["unique"] == 3,
      f"{groups} {stats}")
check("cung goc dich khac nhau bi danh dau khong nhat quan",
      groups[0]["inconsistent"] and stats["inconsistent_groups"] == 1)
applied_segs, n_applied = C.apply_edit_to_duplicates(
    segs, "Complement system", "Hệ bổ thể (đã sửa)")
check("sua tay ap moi cho trung, het vang",
      n_applied == 3 and all(
          s["trans"] == "Hệ bổ thể (đã sửa)" and s["edited"]
          for s in applied_segs if "Complement" in s["orig"]))
occ_segs, n_occ = C.apply_edit_to_duplicates(
    segs, "Complement system", "Chỉ chỗ này", scope="occurrence",
    page=5, seg_id="a")
check("sua mot cho chi ap dung cho do (lua chon co chu dich)",
      n_occ == 1 and occ_segs[1]["trans"] == "Chỉ chỗ này"
      and occ_segs[0]["trans"] == "Hệ bổ thể")

# --- (1) Translator: dich 1 lan, bien the dung lai, dem luot gia -----------
tr = Translator(dict(SETTINGS),
                tm=TranslationMemory(os.path.join(ROOT, "tm1690.db")))
calls = []
tr.translate_raw = lambda text, src, dst: calls.append(text) or \
    "Bản dịch: " + text
tr._inter_request_delay = lambda provider: 0
PARA = ("Cells of the immune system originate first in the bone marrow "
        "and circulate through blood and lymph to peripheral tissues.")
out1 = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
out2 = tr.translate_paragraph(PARA.replace(
    "first", "\ufb01rst"), "en", "vi", {}, "general")
out3 = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
check("doan trung 3 lan chi 1 luot Google gia, ban dich nhat quan",
      len(calls) == 1 and out1 == out2 == out3
      and tr.dup_saved_calls >= 1,
      f"calls={len(calls)} saved={tr.dup_saved_calls}")
need = tr.needed_segments(
    ["A brand new segment about cytokine signalling pathways here.",
     "A brand  new segment about cytokine signalling pathways here.",
     "Another new segment about complement activation in serum."],
    "en", "vi", {}, "general")
check("danh sach gui Google gom bien the trung thanh 1",
      len(need) == 2, str(need))
need2 = tr.needed_segments([PARA], "en", "vi", {}, "general")
check("doan trung da dich khong vao danh sach gui lai", need2 == [])
# ban co co vang: dung lai + phat lai co, 0 luot
FLAGGED = ("The dose of the drug is adjusted according to renal "
           "function and body weight in elderly patients.")
tr._dup_remember(FLAGGED, "Liều thuốc được chỉnh theo chức năng thận.",
                 "en", "vi", "general", {}, False, "google",
                 term=["renal function"],
                 review=("cần kiểm tra", "google"))
n0 = len(calls)
out_f = tr.translate_paragraph(
    FLAGGED.replace("renal function", "renal  function"),
    "en", "vi", {}, "general")
check("doan trung co vang dung lai, vang phat lai, 0 luot Google",
      len(calls) == n0 and tr.last_needs_review
      and tr.last_term_flag == ["renal function"]
      and out_f.startswith("Liều thuốc"))
# sua tay thang ban dung lai trung
store = UE.EditStore(os.path.join(ROOT, "edits1690.db"))
tr._edit_store = store
book_path = os.path.join(ROOT, "book1690.pdf")
with open(book_path, "wb") as f:
    f.write(b"%PDF-fake-1690-lane-a")
book = tr.set_book_context(book_path)
store.save_edit(book, PARA, "Bản sửa tay cho mọi chỗ giống hệt.",
                scope="identical", prev_trans=out1, page=3, seg_id="a")
n0 = len(calls)
out_e = tr.translate_paragraph(PARA, "en", "vi", {}, "general")
check("sua tay thang ban dung lai trung, 0 luot, het vang",
      out_e == "Bản sửa tay cho mọi chỗ giống hệt."
      and len(calls) == n0 and not tr.last_needs_review)
with tr.cache_only():
    out_c = tr.translate_paragraph(FLAGGED, "en", "vi", {}, "general")
check("xuat phan da dich dung lai doan trung, 0 luot",
      out_c.startswith("Liều thuốc") and len(calls) == n0)
# khac lieu phai dich rieng
n0 = len(calls)
tr.translate_paragraph("Dose is 5 mg per kilogram every eight hours.",
                       "en", "vi", {}, "general")
tr.translate_paragraph("Dose is 10 mg per kilogram every eight hours.",
                       "en", "vi", {}, "general")
check("khac lieu dich rieng tung doan", len(calls) == n0 + 2,
      f"calls={len(calls)} n0={n0}")

# --- (2) trang OCR/Lens kem xep soát truoc -----------------------------------
pages_info = [
    {"page": 10, "blocks": 40, "low_conf": 2, "low_conf_words": 1,
     "ocr_by": "lens"},
    {"page": 11, "blocks": 40, "low_conf": 18, "low_conf_words": 25,
     "failed_regions": 2, "ocr_by": "machine", "mean_conf": 55},
    {"page": 12, "blocks": 0, "low_conf": 0, "error": "ocr failed"},
    {"page": 13, "blocks": 40, "low_conf": 0, "lens_pending": True},
    {"page": 14, "blocks": 40, "low_conf": 0, "ocr_by": "lens"},
]
ocr_segs = [
    seg(10, "a", "Segment with doubtful number here.", "Đoạn.",
        status="yellow", flags=["ocr_num"]),
    seg(11, "a", "Segment with unread region here.", "Đoạn.",
        status="kept_original", flags=["unread"]),
    seg(14, "a", "Clean segment about immunity here.", "Đoạn sạch."),
]
ranked = C.rank_ocr_pages(pages_info, ocr_segs)
check("xep trang OCR kem nhat len dau, trang sach khong vao danh sach",
      [r["page"] for r in ranked[:2]] == [11, 12]
      and all(r["page"] != 14 for r in ranked),
      str(ranked))
check("ly do tieng Viet ro rang tung trang",
      "tin cậy thấp" in ranked[0]["text"]
      and "không đọc được" in ranked[0]["text"]
      and "Lens chưa đọc được" in
      [r for r in ranked if r["page"] == 13][0]["text"],
      str(ranked))
check("dong bao cao soát truoc tieng Viet",
      C.ocr_review_text(ranked).startswith(
          "Trang quét/Lens nên soát trước"))
review = ER.review_first_pages(ocr_segs, ocr_pages=pages_info)
check("danh sach soát truoc gom ca trang OCR loi chua co doan",
      review[0]["page"] == 11
      and any(r["page"] == 12 for r in review)
      and review[0]["ocr_reasons"], str(review))
rows = ER.quality_rows(ocr_segs, ocr_pages=pages_info)
check("dong chat luong kem ly do OCR tieng Viet",
      any("OCR:" in r["text"] for r in rows), str(rows))

# --- (3) noi cau qua cot / qua trang ------------------------------------------
def verdict(a, b, **kw):
    return C.join_verdict(a, b, **kw)["verdict"]


check("noi: A dung dau phay + B mo dau so",
      verdict("The antibody binds to the receptor on the cell surface,",
              "CD4 positive T cells then become activated rapidly.")
      == "join")
check("noi: A dung tu noi + B mo dau ten rieng hoa",
      verdict("These cells migrate from the blood into the tissue and",
              "Macrophages then present antigen to T lymphocytes.")
      == "join")
check("noi: A gach noi + B chu thuong",
      verdict("The polypep-", "tide chain folds into a compact domain.")
      == "join")
check("noi qua trang: A chua het cau + B chu thuong",
      verdict("Complement activation proceeds through a cascade of "
              "proteolytic enzymes that",
              "cleave C3 into two fragments with distinct functions.",
              relation="cross_page") == "join")
check("khong noi: A het cau + B cau moi",
      verdict("The cells divide rapidly in the lymph node.",
              "Antibodies appear in serum a few days later.") == "none")
check("khong noi: tieu de + doan than hoa",
      verdict("Complement system",
              "The complement system consists of many plasma proteins.")
      == "none")
check("khong noi: B la muc danh sach/hinh",
      verdict("The main components are listed below and",
              "Figure 3.2 shows the activation pathways in detail.")
      == "none")
check("soat: A dau hai cham + B chu thuong chua chac",
      verdict("The pathway has three main stages:",
              "recognition, activation and membrane attack follow.")
      == "review")
check("khong bao sai: nhan ngan khong noi khong soát",
      verdict("T cell,", "CD4 marker") == "none")

blocks = [
    {"text": "Natural regulatory T cells suppress immune responses "
             "through several mechanisms,",
     "bbox": (40, 100, 290, 700), "font": "Times", "size": 10},
    {"text": "CD25 high expression identifies this population in "
             "peripheral blood samples.",
     "bbox": (310, 60, 560, 300), "font": "Times", "size": 10},
    {"text": "A completely separate paragraph follows here now.",
     "bbox": (310, 320, 560, 420), "font": "Times", "size": 10},
]
cands = C.find_join_candidates(blocks)
check("hinh hoc qua cot: bat dung cap A cot trai -> B dau cot phai",
      len(cands) == 1 and cands[0]["a"] == 0 and cands[0]["b"] == 1
      and cands[0]["verdict"] == "join"
      and cands[0]["relation"] == "cross_column", str(cands))
from app import pdf_translate as PT  # noqa: E402

report = {"warnings": []}
joined, review_n = PT._join_check_1690(blocks, report, pno=4)
check("tich hop PDF: cap chac chan danh dau dich chung 1 lan",
      joined == 1 and blocks[0].get("_xcol_pid") is not None
      and blocks[0]["_xcol_pid"] == blocks[1]["_xcol_pid"]
      and report.get("join1690_pair") == 1)
blocks2 = [
    {"text": "The cascade proceeds through three sequential stages:",
     "bbox": (40, 100, 290, 300), "font": "Times", "size": 10},
    {"text": "recognition of the target surface comes first here.",
     "bbox": (40, 310, 290, 420), "font": "Times", "size": 10},
]
report2 = {"warnings": []}
joined2, review2 = PT._join_check_1690(blocks2, report2, pno=6)
check("tich hop PDF: nghi ngo thi canh bao soát tieng Viet, khong noi",
      joined2 == 0 and review2 == 1
      and "nghi câu bị cắt" in report2["warnings"][0]
      and blocks2[0].get("_xcol_pid") is None,
      str(report2))
xp = C.cross_page_candidate(
    {"text": "Antigen presentation occurs mainly in secondary "
             "lymphoid organs,",
     "bbox": (40, 600, 290, 760), "font": "Times", "size": 10},
    {"text": "Dendritic cells carry antigen from tissues to nodes.",
     "bbox": (40, 60, 290, 200), "font": "Times", "size": 10})
check("qua trang: A dau phay + B ten rieng la 1 cau",
      xp["verdict"] == "join", str(xp))

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
print(f"Google gia: {len(calls)} luot, tiet kiem trung lap "
      f"{tr.dup_saved_calls} luot / {tr.dup_saved_chars} ky tu")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
