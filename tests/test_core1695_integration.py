"""1.6.9.5 tich hop: cau truc sach vao danh muc trinh sua + hop
thoai Danh sach + kiem link/muc luc sau xuat + phien ban. Sach
tong hop gieo san (bia/muc luc/than+bang noi trang+chu thich+hop/
tham khao+noi tiep/chi muc/trang chua chac/link hong), 0 mang,
0 Google/Lens, khong GUI."""
import ast
import os
import socket
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name +
          (f"  {extra}" if extra and not cond else ""))


net_calls = []
_real_connect = socket.socket.connect


def counting_connect(self, addr):
    net_calls.append(addr)
    return _real_connect(self, addr)


socket.socket.connect = counting_connect

from app import config, edit_review as ER, user_edits as UE  # noqa: E402
from app.output_audit import audit_layout_pdf  # noqa: E402

CITES = [
    "Smith J, Jones A (2020) Innate immunity revisited. "
    "Nature 580: 12-20. doi:10.1000/xyz123",
    "Brown K et al. (2019) Complement activation in sepsis. "
    "Lancet Infect Dis 19: 441-452.",
    "Nguyen T, Tran H (2021) Vaccine responses in children. "
    "Vaccine 39: 100-108.",
    "Garcia M (2018) Mucosal barriers and tolerance. "
    "Mucosal Immunol 11: 55-63.",
    "Lee S et al. (2022) Cytokine storms reconsidered. "
    "Immunity 55: 900-915. doi:10.1000/abc999",
    "Patel R (2017) Allergy and the hygiene hypothesis. "
    "J Allergy Clin Immunol 140: 1-9.",
]


def row(page, sid, orig, trans=None, status="translated",
        role="body", meta=None):
    return {"page": page, "seg_id": sid, "role": role,
            "orig": orig,
            "trans": orig if trans is None else trans,
            "status": status, "flags": [], "reason_code": "",
            "meta": meta or {}}


rows = [
    # Trang 1: bia. Trang 2: muc luc (dich nhu thuong).
    row(1, "t", "Roitt's Essential Immunology",
        "Miễn dịch học thiết yếu của Roitt", role="heading"),
    row(1, "a", "Peter J. Delves", "Peter J. Delves"),
    row(2, "h", "Contents", "Mục lục", role="heading"),
    row(2, "c1", "1 Introduction to immunity .......... 3",
        "1 Giới thiệu miễn dịch .......... 3"),
    row(2, "c2", "2 Cells of the immune system .......... 21",
        "2 Tế bào hệ miễn dịch .......... 21"),
    row(2, "c3", "3 Antibodies and antigens .......... 45",
        "3 Kháng thể và kháng nguyên .......... 45"),
    row(2, "c4", "4 Complement .......... 78",
        "4 Bổ thể .......... 78"),
    # Trang 3: than sach, dau chu thich mo coi + hop chua dich.
    row(3, "b1", "The dose was adjusted² in renal failure.",
        "Liều được chỉnh² khi suy thận."),
    row(3, "box1", "Warning: do not exceed the maximum dose.",
        status="translated", meta={"box_id": "kb1"}),
]
# Trang 4-5: bang noi trang, tieu de lap dich lech nhau.
for page, dose_trans, cap in (
        (4, "Liều", "Table 5.1 Antibiotics"),
        (5, "Liều dùng", "Table 5.1 (continued)")):
    rows.append(row(page, "cap", cap,
                    "Bảng 5.1 Kháng sinh" if page == 4
                    else "Bảng 5.1 (tiếp theo)",
                    role="caption", meta={"table_id": f"t{page}"}))
    for col, (orig, trans) in enumerate(
            (("Drug", "Thuốc"), ("Dose", dose_trans),
             ("Note", "Ghi chú"))):
        rows.append(row(page, f"h{col}", orig, trans,
                        role="table_cell",
                        meta={"table_id": f"t{page}", "row": 0,
                              "col": col, "is_header": True,
                              "widths": [100, 80, 120]}))
    drug = "Amoxicillin" if page == 4 else "Cefuroxime"
    for col, (orig, trans) in enumerate(
            ((drug, drug), ("500 mg", "500 mg"),
             ("Oral", "Uống"))):
        rows.append(row(page, f"r{col}", orig, trans,
                        role="table_cell",
                        meta={"table_id": f"t{page}", "row": 1,
                              "col": col,
                              "widths": [100, 80, 120]}))
# Trang 6-7: tham khao chac chan + noi tiep (giu goc, vang san).
rows.append(row(6, "h", "References", status="kept_original",
                role="heading"))
for i, cite in enumerate(CITES):
    rows.append(row(6, f"r{i}", cite, status="kept_original"))
for i, cite in enumerate(CITES[:5]):
    rows.append(row(7, f"r{i}", cite, status="kept_original"))
# Trang 8: chi muc (dich nhu thuong).
rows.append(row(8, "h", "Index", "Chỉ mục", role="heading"))
for i, line in enumerate(("antibody, 45, 52", "antigen, 45, 90",
                          "complement, 78, 81", "cytokine, 30, 112",
                          "macrophage, 21, 25", "vaccine, 120, 131")):
    rows.append(row(8, f"i{i}", line, line))
# Trang 9: tieu de References nhung van xuoi -> chua chac, dich.
rows.append(row(9, "h", "References", "Tài liệu tham khảo",
                role="heading"))
rows.append(row(9, "p", "This section discusses how earlier work "
                "shaped the field and why it still matters for "
                "clinical practice in hospitals today.",
                "Phần này bàn về ảnh hưởng của các công trình "
                "trước tới thực hành lâm sàng ngày nay."))

tmp = tempfile.mkdtemp(prefix="gate1695int_")
store = UE.EditStore(os.path.join(tmp, "edits.db"))
store.replace_segments("gate1695", rows)
segs = store.list_segments("gate1695")
by_key = {s["seg_key"]: s for s in segs}

ref_segs = [s for s in segs if s["page"] in (6, 7)]
check("tham khao chac chan: giu goc, khong vang, ly do dem ro",
      ref_segs and all(
          s["status"] == "no_translate"
          and s["reason_code"] == "references_kept"
          and not s["flags"] and s["trans"] == s["orig"]
          for s in ref_segs),
      str([(s["seg_key"], s["status"], s["reason_code"])
           for s in ref_segs]))
check("trang chua chac (References + van xuoi): dich nhu cu",
      by_key["9:p"]["status"] == "translated"
      and by_key["9:h"]["status"] == "translated")
check("hop kien thuc chua dich: vang + ly do",
      by_key["3:box1"]["status"] == "yellow"
      and "box_text_untranslated" in by_key["3:box1"]["flags"],
      str(by_key["3:box1"]))
check("moi kind cau truc co nhan ly do tieng Viet",
      all(k in UE.REASON_VI for k in (
          "references_kept", "table_header_trans_inconsistent",
          "footnote_marker_orphan", "box_text_untranslated")))

report = ER.page_type_report(segs, total_pages=9)
counts = report["counts"]
print("PAGE_TYPES", counts, report["summary_vi"])
check("loai trang: bia/muc luc/tham khao/chi muc dung",
      counts.get("cover") == 1 and counts.get("toc") == 1
      and counts.get("references") == 2
      and counts.get("index") == 1, str(counts))
check("references_pages chi trang chac chan",
      ER.references_pages(segs, total_pages=9) == {6, 7})
check("tiet kiem Google duoc dem (ky tu + luot uoc tinh)",
      report["google_saved"]["pages"] == 2
      and report["google_saved"]["chars"] > 500
      and report["google_saved"]["calls_est"] >= 1,
      str(report["google_saved"]))

issues = ER.core1695_issues(segs)
kinds = [i["kind"] for i in issues]
print("STRUCTURE_ISSUES", kinds)
check("bang noi trang: tieu de lap dich lech bi bat",
      "table_header_trans_inconsistent" in kinds, str(kinds))
check("dau chu thich mo coi bi bat",
      "footnote_marker_orphan" in kinds, str(kinds))
# Danh muc da gan vang hop (tren) nen lane B khong bao trung;
# kiem tren ban tho chua vang thi phai bat dung kind.
_raw_segs = [dict(r, seg_key=f"{r['page']}:{r['seg_id']}",
                  **(r.get("meta") or {})) for r in rows]
_raw_kinds = [i["kind"] for i in ER.core1695_issues(_raw_segs)]
check("hop chua dich bi bat trong danh sach cau truc (ban tho)",
      "box_text_untranslated" in _raw_kinds, str(_raw_kinds))
check("hop da vang san van liet ke trong danh sach soát",
      "box_text_untranslated" in kinds, str(kinds))
check("moi van de cau truc co trang + ly do tieng Viet",
      all(i.get("page") and i.get("reason_vi") for i in issues))

# --- link/muc luc PDF sau xuat: sua an toan + liet ke hong -------
import fitz  # noqa: E402


def make_pdf(path, toc, links):
    doc = fitz.open()
    for i in range(3):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((60, 80), f"Page {i + 1} body text here.")
    for from_page, target in links:
        doc[from_page].insert_link({
            "kind": 1, "from": fitz.Rect(60, 100, 200, 120),
            "page": target, "to": fitz.Point(60, 80)})
    if toc:
        doc.set_toc(toc)
    doc.save(path)
    doc.close()


src_pdf = os.path.join(tmp, "src.pdf")
out_pdf = os.path.join(tmp, "out.pdf")
make_pdf(src_pdf, [[1, "Chapter 1", 1], [1, "Chapter 2", 3]],
         [(0, 2), (0, 1)])
# Ban xuat: muc luc trang 2 sai (dung 3), link 1 sai trang, link 2 mat.
make_pdf(out_pdf, [[1, "Chương 1", 1], [1, "Chương 2", 2]],
         [(0, 1)])
before = ER.check_export_links(src_pdf, out_pdf)
print("LINKS_BEFORE", before["summary_vi"],
      [i["kind"] for i in before["issues"]])
check("kiem link/muc luc: bat dich sai + mat",
      {"link_wrong_page", "link_missing", "outline_wrong_page"}
      <= {i["kind"] for i in before["issues"]},
      str(before["issues"]))
audit = audit_layout_pdf(src_pdf, out_pdf, fix_links=True)
stats = audit["stats"]
print("AUDIT_LINKS", stats.get("links_checked"),
      stats.get("links_fixed"), stats.get("link_issues"))
check("sua an toan: it nhat 3 dich duoc dat lai dung trang goc",
      (stats.get("links_fixed") or 0) >= 3, str(stats))
check("sau sua: 0 dich link/muc luc con hong",
      not stats.get("link_issues"), str(stats.get("link_issues")))
doc = fitz.open(out_pdf)
toc_after = doc.get_toc()
links_after = sorted(l["page"] for l in doc[0].get_links()
                     if l.get("kind") == 1)
doc.close()
check("file sau sua: muc luc + link dung trang, tieu de da dich giu",
      toc_after[1][1] == "Chương 2" and toc_after[1][2] == 3
      and links_after == [1, 2], f"{toc_after} {links_after}")
# Dich hong ngoai khoang: chi liet ke, khong bia dich moi.
# PyMuPDF tu kep trang muc luc ngoai khoang khi ghi file nen
# kiem dich hong o tang doi chieu (cung ham check_doc_links dung).
from app.core1695_a import check_outline as _check_outline  # noqa: E402
bad = _check_outline([[1, "Chương 2", 99]], [[1, "Chương 2", 99]],
                     {1: 1, 2: 2, 3: 3}, 3, src_pages=3)
check("muc luc tro ngoai khoang trang: liet ke hong",
      any(i["kind"] == "outline_broken" for i in bad["issues"]),
      str(bad["issues"]))

# --- phien ban + giao dien khong them dieu khien -----------------
check("phien ban dong bo 1.6.9.5",
      config.VERSION == "1.6.9.5"
      and 'version = "1.6.9.5"' in open(
          os.path.join(ROOT, "pyproject.toml"),
          encoding="utf-8").read()
      and "v1.6.9.5" in open(os.path.join(ROOT, "README.md"),
                             encoding="utf-8").read()[:200])
from app.lane_b_extras import CHANGELOG  # noqa: E402
check("nhat ky thay doi trong app co 1.6.9.5",
      bool(CHANGELOG.get("1.6.9.5")))
ew_src = open(os.path.join(ROOT, "app", "edit_window.py"),
              encoding="utf-8").read()
tree = ast.parse(ew_src)
groups = None
for node in ast.walk(tree):
    if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Attribute)
            and t.attr == "_tool_groups" for t in node.targets):
        groups = node.value
        break
item_counts = [len(el.elts[1].elts) for el in groups.elts]
check("giao dien: 5 nhom menu 9/12/4/4/5, cau truc vao muc cu",
      item_counts == [9, 12, 4, 4, 5]
      and "Bảng/công thức/cấu trúc/Anh sót/phủ định/link…"
      in ew_src, str(item_counts))
check("0 ket noi mang trong tich hop", not net_calls, str(net_calls))

print(f"\n{len(passed)} PASS, {len(failed)} FAIL")
sys.exit(1 if failed else 0)
