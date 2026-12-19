"""1.6.9.4 lane B: danh sach soat thuoc/lieu rieng + goi y tu dien
cuon tai cho vang + bang chung don giao dien. Tong hop, biet dung/
biet sai, 0 Google/Lens."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import _isolate  # noqa: F401,E402

from app import review1694 as R  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS " if cond else "FAIL ") + name, extra)


def seg(key, page, orig, trans, status="translated"):
    return {"seg_key": key, "seg_id": key, "page": page, "orig": orig,
            "trans": trans, "status": status, "role": "body",
            "flags": [], "edited": False}


SEGS = [
    # biet sai: don vi de nham mg -> mcg (nang nhat, xep dau)
    seg("conf", 9, "Give metformin 500 mg twice daily.",
        "Cho metformin 500 mcg, 2 lần/ngày."),
    # biet sai: mat lieu + mat ten thuoc + lech tan suat
    seg("miss", 3, "Amoxicillin 250 mg three times daily.",
        "Dùng thuốc 1 lần/ngày."),
    # biet sai: duong dung IV -> uong, tan suat moi 12 gio mat
    seg("route", 5, "Vancomycin 1 g IV every 12 hours.",
        "Vancomycin 1 g uống."),
    # biet sai: so vien lech
    seg("form", 7, "Take 2 tablets of paracetamol 500 mg.",
        "Uống 1 viên paracetamol 500 mg."),
    # biet dung: viet hoa le ten thuoc + du lieu/duong/tan suat
    seg("ok1", 2, "Amoxicillin 500 mg orally twice daily.",
        "Amoxicilin 500 mg đường uống, 2 lần/ngày."),
    seg("ok2", 4, "Vancomycin 1 g IV every 12 hours.",
        "Vancomycin 1 g tiêm tĩnh mạch mỗi 12 giờ."),
    # vang giu goc: chua dich thi khong lech thuoc/lieu, xep sau lech
    seg("kept", 6, "Insulin 10 IU subcutaneously once daily.",
        "Insulin 10 IU subcutaneously once daily.",
        status="kept_original"),
    # khong lien quan: khoang mieng + tu thuong trung goc INN
    seg("none1", 1, "The oral cavity and the magazine article.",
        "Khoang miệng và bài tạp chí."),
    seg("none2", 1, "Cholesterol rises after the eventide meal.",
        "Cholesterol tăng sau bữa tối."),
]

rows = R.drug_dose_rows(SEGS)
by_key = {r["seg_key"]: r for r in rows}
check("chi doan thuoc/lieu vao danh sach",
      set(by_key) == {"conf", "miss", "route", "form", "ok1", "ok2",
                      "kept"}, str(sorted(by_key)))
check("don vi de nham xep dau tien",
      rows[0]["seg_key"] == "conf" and rows[0]["rank"] == 0
      and "đơn vị dễ nhầm" in rows[0]["issues"][0],
      str(rows[0]["issues"]))
check("mat lieu + mat ten thuoc + lech tan suat deu bat",
      len(by_key["miss"]["issues"]) == 3, str(by_key["miss"]["issues"]))
check("lech duong dung + tan suat bat",
      len(by_key["route"]["issues"]) == 2
      and any("tĩnh mạch" in i for i in by_key["route"]["issues"]),
      str(by_key["route"]["issues"]))
check("so vien lech bat", len(by_key["form"]["issues"]) == 1,
      str(by_key["form"]["issues"]))
check("doan dung khong bao oan (viet hoa le ten thuoc)",
      by_key["ok1"]["issues"] == [] and by_key["ok2"]["issues"] == []
      and by_key["ok1"]["rank"] == 5)
check("vang giu goc xep sau lech, truoc doan khop",
      by_key["kept"]["issues"] == [] and by_key["kept"]["rank"] == 4
      and [r["seg_key"] for r in rows].index("kept")
      < [r["seg_key"] for r in rows].index("ok1"))
check("lech xep truoc khop toan danh sach",
      [r["rank"] for r in rows] == sorted(r["rank"] for r in rows),
      str([(r["seg_key"], r["rank"]) for r in rows]))
line = R.row_line(rows[0])
check("dong danh sach co trang + vang lech + goc/dich",
      "Trang 9" in line and "VÀNG LỆCH" in line and "Gốc:" in line
      and "Dịch:" in line)
check("tom tat dem lech + don vi de nham",
      "4 đoạn lệch" in R.summary_vi(rows)
      and "1 chỗ đơn vị dễ nhầm" in R.summary_vi(rows),
      R.summary_vi(rows))

# bo loc trinh sua dung chung danh sach
from app.edit_window import FILTERS, segment_matches  # noqa: E402

check("bo loc Thuoc/lieu co trong trinh sua",
      ("drug_dose", "Thuốc/liều (soát riêng)") in FILTERS)
check("segment_matches drug_dose dung/sai",
      segment_matches(SEGS[0], "drug_dose")
      and not segment_matches(SEGS[7], "drug_dose"))

# ---- goi y tu dien cuon tai cho vang
GLOSS = {"immune system": "hệ miễn dịch", "antibody": "kháng thể",
         "plasma cell": "tương bào", "bone marrow": "tủy xương"}
orig = "Antibodies from plasma cells support the immune system."
sug = R.glossary_suggestions(
    orig, "Antibody do tương bào tạo ra hỗ trợ hệ thống.", GLOSS)
states = {s["term"]: s["state"] for s in sug}
check("goi y: sot goc / thieu / da co phan biet dung",
      states.get("antibody") == "leftover"
      and states.get("immune system") == "missing"
      and states.get("plasma cell") == "present", str(states))
check("goi y sot goc xep truoc thieu, da co cuoi",
      [s["state"] for s in sug] == ["leftover", "missing", "present"])
check("khong khop chu goc thi khong goi y",
      all(s["term"] != "bone marrow" for s in sug))
cur = "Antibody do tương bào tạo ra hỗ trợ hệ thống."
check("chi goi y khong tu sua chu dang sua",
      R.glossary_suggestions(orig, cur, GLOSS) and cur.startswith("Antibody"))
new = R.apply_suggestion(cur, "antibody", "kháng thể")
check("bam goi y sot goc thay dung cho sot",
      new == "kháng thể do tương bào tạo ra hỗ trợ hệ thống.", new)
new2 = R.apply_suggestion(new, "immune system", "hệ miễn dịch",
                          cursor=len(new))
check("bam goi y thieu chen tai con tro",
      new2.endswith("hệ thống. hệ miễn dịch"), new2)
check("da co cach dich thi bam khong chen trung (sua tay thang)",
      R.apply_suggestion(new2, "immune system", "hệ miễn dịch") == new2)
mid = R.apply_suggestion("Hỗ trợ  cơ thể.", "immune system",
                         "hệ miễn dịch", cursor=7)
check("chen giua cau tu them khoang trang dung",
      mid == "Hỗ trợ hệ miễn dịch cơ thể.", mid)

# ---- don giao dien: bang chung co duong con lai
check("bang chung don giao dien du 3 muc, moi muc co duong con lai",
      len(R.DECLUTTER_1694B) == 3
      and all(d["kept_at"] and d["evidence"]
              for d in R.DECLUTTER_1694B))

# ---- do toc do + so bat duoc tren tap tong hop lon (0 mang)
big = []
for i in range(4000):
    if i % 10 == 0:
        big.append(seg(f"b{i}", i // 20 + 1,
                       "Metformin 500 mg twice daily.",
                       "Metformin 500 mcg, 2 lần/ngày."))
    elif i % 10 == 1:
        big.append(seg(f"b{i}", i // 20 + 1,
                       "Amoxicillin 500 mg orally twice daily.",
                       "Amoxicilin 500 mg đường uống, 2 lần/ngày."))
    else:
        big.append(seg(f"b{i}", i // 20 + 1,
                       "Cells divide and grow in the tissue.",
                       "Tế bào phân chia và phát triển trong mô."))
t0 = time.perf_counter()
big_rows = R.drug_dose_rows(big)
elapsed = time.perf_counter() - t0
n_bad = sum(1 for r in big_rows if r["mismatch"])
check("tap lon: bat dung 400 lech / 800 doan thuoc-lieu",
      len(big_rows) == 800 and n_bad == 400,
      f"rows={len(big_rows)} bad={n_bad}")
check("tap lon: quet 4000 doan nhanh (<3s, khong mang)",
      elapsed < 3.0, f"{elapsed * 1000:.0f}ms")
print(f"MEASURE drug_dose_rows 4000 segs: {elapsed * 1000:.0f}ms, "
      f"rows={len(big_rows)}, mismatch={n_bad}")

print("\n%d/%d PASS" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    print("FAIL:", FAIL)
    sys.exit(1)
