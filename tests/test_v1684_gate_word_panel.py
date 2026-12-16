"""GATE 1.6.8.4: khung tom tat nen mau lon trong Word (Roitt tr.88 doc mat that).

Loi cu: anh nen da go chu duoc dat nhu 1 anh khong lo truoc cac doan dich -> trang Word
mo dau bang khoang nen trong ~2/3 trang, chu tran trang, so do o day anh nen con chu
thich nam sau toan bo chu (tach khoi so do). Dung la: khung thanh hop chu co nen, doan
dich + so do chay trong hop theo thu tu, chu thich ngay sau hop. Bia/anh it chu ngan
van giu duong anh nen M1 (khong mat anh).
Du lieu tong hop, khong chu sach. Chay tren PC nguoi dung.
"""
import os as _os_g, sys as _sys_g
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import word_flow as W  # noqa: E402

FAIL = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {str(info)[:300]}"))
    if not ok:
        FAIL.append(name)


def rec(rid, role, bbox, order, text, flags=None):
    return {"id": rid, "role": role, "bbox": bbox, "order": order,
            "src_text": text, "trans_text": text, "style": {"size": 10, "font": "Times"},
            "flag_rects": flags or []}


def make_struct():
    records = [rec("hf", "header_footer", [300, 35, 535, 48], 0, "Chương mẫu / 67")]
    order = 1
    for i in range(8):
        col = i % 2
        row = i // 2
        x = 80 if col == 0 else 315
        y = 95 + row * 105
        if i == 2:
            records.append(rec("head", "heading", [x, y, x + 190, y + 16], order,
                               "Tiêu đề tóm tắt cần đọc rõ",
                               flags=[[x, y, x + 190, y + 16, "test_flag"]]))
            order += 1
        text = (f"Đoạn tóm tắt số {i + 1} giải thích cơ chế miễn dịch bằng câu dài rõ ràng, "
                "giữ đúng thứ tự đọc và không bị tách khỏi khung nền màu của trang gốc. "
                "Nội dung này đủ dài để là thân bài thật, không phải nhãn trong hình.")
        records.append(rec(f"body{i}", "body", [x, y + 22, x + 200, y + 92], order, text))
        order += 1
    labels = [("Nhãn một", [140, 620, 210, 638]), ("Nhãn hai", [250, 620, 320, 638]),
              ("Nhãn ba", [360, 620, 430, 638]), ("Kết quả", [250, 660, 320, 678])]
    for i, (text, bbox) in enumerate(labels):
        records.append(rec(f"lab{i}", "body", bbox, order, text))
        order += 1
    records.append(rec("cap", "body", [70, 725, 525, 748], order,
                       "Hình 9.1 Sơ đồ tóm tắt nằm ngay trên chú thích này."))
    page1 = {"size": [595, 842], "records": records,
             "objects": [{"kind": "image", "bbox": [60, 70, 535, 710], "order": 0.5}],
             "graphics": [[110, 600, 485, 695], [130, 612, 455, 645], [230, 650, 340, 688]]}
    cover_records = []
    for i in range(3):
        cover_records.append(rec(f"title{i}", "heading", [90, 120 + i * 70, 505, 165 + i * 70], i + 1,
                                 ("TIÊU ĐỀ BÌA DÀI " + "X" * 140)))
    page2 = {"size": [595, 842], "records": cover_records,
             "objects": [{"kind": "image", "bbox": [0, 0, 595, 842], "order": 0.5}],
             "graphics": []}
    return {"pages": {"1": page1, "2": page2}}


def make_pdf(path):
    import fitz
    doc = fitz.open()
    for _ in range(2):
        page = doc.new_page(width=595, height=842)
        page.draw_rect(fitz.Rect(60, 70, 535, 710), fill=(0.89, 0.88, 0.95), color=None)
        page.draw_rect(fitz.Rect(110, 600, 485, 695), color=(0, 0, 0), fill=(1, 1, 1))
        page.insert_text((140, 632), "Nhan mot", fontsize=10)
        page.insert_text((250, 632), "Nhan hai", fontsize=10)
        page.insert_text((360, 632), "Nhan ba", fontsize=10)
        page.insert_text((250, 672), "Ket qua", fontsize=10)
    doc.save(path)
    doc.close()


def main():
    struct = make_struct()
    pl = W.plan(struct)
    p1 = [it for it in pl["items"] if it.get("page") == 1]
    boxes = [it for it in p1 if it["kind"] == "box"]
    check("khung tom tat lon thanh 1 hop chu co nen", len(boxes) == 1 and boxes[0].get("panel"),
          [(it["kind"], it.get("panel"), it.get("src_crop")) for it in p1])
    check("khong con anh nen khong lo src_crop tren trang tom tat",
          not any(it["kind"] == "image" and it.get("src_crop") for it in p1),
          [(it["kind"], it.get("bbox")) for it in p1])
    if boxes:
        kinds = [p["kind"] for p in boxes[0]["paras"]]
        texts = [" ".join(r.get("trans_text") or "" for r in p.get("recs") or [])
                 for p in boxes[0]["paras"] if p["kind"] == "para"]
        check("hop chua du 8 doan than bai + 1 tieu de",
              sum("Đoạn tóm tắt số" in t for t in texts) == 8
              and any("Tiêu đề tóm tắt" in t for t in texts), texts)
        check("so do nam trong hop, sau than bai",
              kinds.count("image") == 1 and kinds[-1] == "image", kinds)
        check("nhan so do khong lap thanh doan Word",
              not any(t.strip() in ("Nhãn một", "Nhãn hai", "Nhãn ba", "Kết quả") for t in texts), texts)
    cap_i = next((i for i, it in enumerate(p1) if it["kind"] == "para"
                  and "Hình 9.1" in " ".join(r.get("trans_text") or "" for r in it["recs"])), None)
    box_i = next((i for i, it in enumerate(p1) if it["kind"] == "box"), None)
    check("chu thich dung ngay sau hop chua so do",
          box_i is not None and cap_i == box_i + 1, (box_i, cap_i, [it["kind"] for it in p1]))
    p2 = [it for it in pl["items"] if it.get("page") == 2]
    check("bia it chu van giu anh nen M1, khong thanh hop",
          any(it["kind"] == "image" and it.get("src_crop") for it in p2)
          and not any(it["kind"] == "box" for it in p2),
          [(it["kind"], it.get("src_crop")) for it in p2])

    tmp = tempfile.mkdtemp(prefix="gate_panel_")
    pdf = os.path.join(tmp, "panel.pdf")
    out = os.path.join(tmp, "panel.docx")
    make_pdf(pdf)
    struct1 = {"pages": {"1": struct["pages"]["1"]}}  # bia trang 2 chi kiem ke hoach o tren
    rep = W.build_docx(struct1, pdf, out)
    check("dung Word xong khong loi", rep["ok"], rep["errors"][:3])
    if rep["ok"]:
        with zipfile.ZipFile(out) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        check("Word khong con dong ghi chu anh nen khong lo", "Ảnh nền gốc" not in xml)
        check("hop tom tat co nen tim nhat + cho tach qua trang",
              'w:fill="E3E0F2"' in xml and 'w:cantSplit w:val="false"' in xml)
        check("anh so do nam truoc chu thich trong XML",
              0 <= xml.find("<pic:pic") < xml.find("Hình 9.1"),
              (xml.find("<pic:pic"), xml.find("Hình 9.1")))
        check("tieu de to vang mau den, khong xanh tren vang",
              'w:color w:val="000000"' in xml and 'w:highlight w:val="yellow"' in xml)
        res = W.check_docx(struct1, out)
        for key in ("C1", "C2", "C3", "C4", "C9", "C10"):
            check(f"check_docx {key}", res[key][0], res[key][1])
    print(f"\n{'TAT CA DAT' if not FAIL else str(len(FAIL)) + ' SAI'}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
