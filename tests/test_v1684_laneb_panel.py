"""LANE B 1.6.8.4: panel tom tat THAP o cuoi trang (Roitt tr.87 that) + chu thich trong khung (tr.88).

Loi anh em cua panel tr.88: khung tom tat bat dau o cuoi tr.87 chi cao ~0.24 trang,
7 doan dai ~1190 ky tu -> khong du nguong cu (cao >= 0.35 trang, >= 1200 ky tu) nen
van thanh anh nen tim trong + dong ghi chu, chu chay sau anh. Va chu thich Hinh 2.19
nam trong khung anh nen (bbox keo qua chu thich) nen bi hut vao hop, trong khi ban goc
chu thich o ngoai khung, ngay duoi so do. Bia it chu van giu anh nen M1.
Du lieu tong hop, khong chu sach. Chay tren PC nguoi dung.
"""
import os as _os_g, sys as _sys_g
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import os
import sys

sys.path.insert(0, os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import word_flow as W  # noqa: E402

FAIL = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {str(info)[:300]}"))
    if not ok:
        FAIL.append(name)


def rec(rid, role, bbox, order, text):
    return {"id": rid, "role": role, "bbox": bbox, "order": order,
            "src_text": text, "trans_text": text, "style": {"size": 10, "font": "Times"},
            "flag_rects": []}


LONG = ("Đoạn tóm tắt giải thích cơ chế miễn dịch bằng câu dài rõ ràng, giữ đúng thứ tự "
        "đọc và không tách khỏi khung nền màu của trang gốc, đủ dài là thân bài thật.")


def make_struct():
    # Trang 1: panel thap cuoi trang (cao 182/774 = 0.235), 7 doan dai 2 cot.
    records = [rec("hf", "header_footer", [300, 24, 535, 35], 0, "Chương mẫu / 66"),
               rec("above", "body", [41, 394, 283, 503], 1, LONG)]
    order = 2
    for i in range(7):
        col = i % 2
        row = i // 2
        x = 47 if col == 0 else 293
        y = 541 + row * 44
        records.append(rec(f"sum{i}", "body", [x, y, x + 236, y + 36], order,
                           f"• {LONG} ({i + 1})"))
        order += 1
    page1 = {"size": [604, 774], "records": records,
             "objects": [{"kind": "image", "bbox": [40, 537, 533, 719], "order": 20}],
             "graphics": []}
    # Trang 2: panel lon + so do + chu thich NAM TRONG bbox anh nen, duoi so do.
    records2 = [rec("hf2", "header_footer", [300, 24, 535, 35], 0, "Chương mẫu / 67")]
    order = 1
    for i in range(8):
        col = i % 2
        row = i // 2
        x = 80 if col == 0 else 315
        y = 95 + row * 105
        records2.append(rec(f"body{i}", "body", [x, y, x + 200, y + 70], order,
                            f"Đoạn tóm tắt số {i + 1}. {LONG}"))
        order += 1
    for i, (text, bbox) in enumerate([("Nhãn một", [140, 620, 210, 638]),
                                      ("Nhãn hai", [250, 620, 320, 638]),
                                      ("Kết quả", [250, 660, 320, 678])]):
        records2.append(rec(f"lab{i}", "body", bbox, order, text))
        order += 1
    records2.append(rec("cap", "body", [70, 725, 525, 748], order,
                        "Hình 9.1 Sơ đồ tóm tắt nằm ngay trên chú thích này."))
    page2 = {"size": [595, 842], "records": records2,
             "objects": [{"kind": "image", "bbox": [60, 62, 535, 760], "order": 1}],
             "graphics": [[110, 600, 485, 695], [130, 612, 455, 645], [230, 650, 340, 688]]}
    # Trang 3: bia it chu - giu anh nen M1.
    cover = [rec(f"title{i}", "heading", [90, 120 + i * 70, 505, 165 + i * 70], i + 1,
                 "TIÊU ĐỀ BÌA DÀI " + "X" * 140) for i in range(3)]
    page3 = {"size": [595, 842], "records": cover,
             "objects": [{"kind": "image", "bbox": [0, 0, 595, 842], "order": 0.5}],
             "graphics": []}
    return {"pages": {"1": page1, "2": page2, "3": page3}}


def main():
    pl = W.plan(make_struct())
    p1 = [it for it in pl["items"] if it.get("page") == 1]
    boxes1 = [it for it in p1 if it["kind"] == "box"]
    check("panel thap cuoi trang thanh 1 hop chu co nen",
          len(boxes1) == 1 and boxes1[0].get("panel"),
          [(it["kind"], it.get("panel"), it.get("src_crop")) for it in p1])
    check("panel thap khong con anh nen trong src_crop",
          not any(it["kind"] == "image" and it.get("src_crop") for it in p1),
          [(it["kind"], it.get("bbox")) for it in p1])
    if boxes1:
        texts = [" ".join(r.get("trans_text") or "" for r in p.get("recs") or [])
                 for p in boxes1[0]["paras"] if p["kind"] == "para"]
        check("hop panel thap chua du 7 doan tom tat",
              sum("Đoạn tóm tắt giải thích" in t for t in texts) == 7, texts)
    p2 = [it for it in pl["items"] if it.get("page") == 2]
    boxes2 = [it for it in p2 if it["kind"] == "box"]
    check("panel lon van thanh hop", len(boxes2) == 1 and boxes2[0].get("panel"),
          [(it["kind"], it.get("panel")) for it in p2])
    if boxes2:
        kinds = [p["kind"] for p in boxes2[0]["paras"]]
        texts = [" ".join(r.get("trans_text") or "" for r in p.get("recs") or [])
                 for p in boxes2[0]["paras"] if p["kind"] == "para"]
        check("so do la muc cuoi trong hop, chu thich khong trong hop",
              kinds and kinds[-1] == "image" and not any("Hình 9.1" in t for t in texts),
              (kinds, texts[-2:]))
    cap_i = next((i for i, it in enumerate(p2) if it["kind"] == "para"
                  and "Hình 9.1" in " ".join(r.get("trans_text") or "" for r in it["recs"])), None)
    box_i = next((i for i, it in enumerate(p2) if it["kind"] == "box"), None)
    check("chu thich dung ngay sau hop chua so do",
          box_i is not None and cap_i == box_i + 1, (box_i, cap_i, [it["kind"] for it in p2]))
    p3 = [it for it in pl["items"] if it.get("page") == 3]
    check("bia it chu van giu anh nen M1, khong thanh hop",
          any(it["kind"] == "image" and it.get("src_crop") for it in p3)
          and not any(it["kind"] == "box" for it in p3),
          [(it["kind"], it.get("src_crop")) for it in p3])
    print(f"\n{'TAT CA DAT' if not FAIL else str(len(FAIL)) + ' SAI'}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
