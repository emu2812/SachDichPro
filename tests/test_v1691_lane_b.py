"""1.6.9.1 lane B: tach anh 2 trang + bo trang trang/trung.

Synthetic PIL, 0 Google/Lens that, cache cach ly. Chay tren PC that.
Chi kiem module core1691_b (chua noi vao luong dich): chac moi tach/
bo, khong chac thi giu nguyen, anh goc khong bi sua.
"""
import os as _o
import sys as _s
_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402
_isolate.utf8_stdio()
import os  # noqa: E402
import sys  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra if not cond else ''}",
          flush=True)


from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import core1691_b as C  # noqa: E402


def font(px=30):
    for name in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_line(d, x, y, width, words, px=30):
    """Ve 1 dong chu that, lap tu cho vua be ngang (can le trang sach)."""
    f = font(px)
    tokens = words.split()
    text, i = "", 0
    while d.textlength((text + " " + tokens[i % len(tokens)]).strip(),
                       font=f) <= width:
        text = (text + " " + tokens[i % len(tokens)]).strip()
        i += 1
    d.text((x, y), text or words, fill="black", font=f)
    return text


def text_block(d, x, y, width, lines=10, step=74, words="immune cells"):
    for i in range(lines):
        draw_line(d, x, y + i * step, width,
                  f"{words} {i + 1} tissue marrow", px=30)


# ------------------------------------------------------- (1) hai trang
spread = Image.new("RGB", (1600, 900), "white")
d = ImageDraw.Draw(spread)
d.rectangle([775, 0, 825, 900], fill=(175, 175, 175))  # bong gay
text_block(d, 80, 80, 670)
text_block(d, 850, 80, 670, words="antibody response")
before = spread.tobytes()
det = C.detect_two_page(spread)
print("SPREAD", det)
check("anh 2 trang: chac, gay gan giua",
      det["is_two_page"] and det["confident"]
      and abs(det["split_x"] - 0.5) <= 0.03, str(det))
check("anh 2 trang: du truong bao cao",
      all(k in det for k in ("split_x", "gutter_width", "left_ink",
                             "right_ink", "reason_vi"))
      and det["left_ink"] > 0 and det["right_ink"] > 0
      and det["gutter_width"] > 0)
left, right, rep = C.split_two_page(spread, overlap_px=8)
print("SPLIT", rep)
check("tach 2 nua giu nguyen chieu cao + chong lan 8px",
      left is not None and right is not None
      and left.size == (808, 900) and right.size == (808, 900),
      f"{None if left is None else left.size} "
      f"{None if right is None else right.size} {rep}")
check("tach khong sua anh goc", spread.tobytes() == before)

portrait = Image.new("RGB", (900, 1300), "white")
text_block(ImageDraw.Draw(portrait), 90, 90, 720, lines=14)
det = C.detect_two_page(portrait)
print("PORTRAIT", det)
check("1 trang doc: khong tach", not det["confident"]
      and C.split_two_page(portrait)[0] is None, str(det))

# Bang ngang 1 trang: ke ngang/doc + chu cat qua giua.
table = Image.new("RGB", (1400, 900), "white")
d = ImageDraw.Draw(table)
for x in (70, 385, 700, 1015, 1330):
    d.line([(x, 70), (x, 830)], fill="black", width=3)
for i in range(9):
    y = 70 + i * 95
    d.line([(70, y), (1330, y)], fill="black", width=3)
    for x in (85, 400, 715, 1030):
        draw_line(d, x, y + 28, 270, f"dose {i + 1} mg daily", px=26)
det = C.detect_two_page(table)
print("TABLE", det)
check("bang ngang 1 trang: khong tach", not det["confident"], str(det))

one_side = Image.new("RGB", (1600, 900), "white")
d = ImageDraw.Draw(one_side)
d.rectangle([775, 0, 825, 900], fill=(175, 175, 175))
text_block(d, 80, 80, 670)
det = C.detect_two_page(one_side)
print("ONE_SIDE", det)
check("mot ben trang: khong tach", not det["confident"], str(det))

off = Image.new("RGB", (1600, 900), "white")
d = ImageDraw.Draw(off)
d.rectangle([1045, 0, 1095, 900], fill=(175, 175, 175))  # gay o 67%
text_block(d, 80, 80, 930)
text_block(d, 1130, 80, 390, words="antibody")
det = C.detect_two_page(off)
print("OFFCENTER", det)
check("gay lech tam >15%: khong tach", not det["confident"], str(det))

# ------------------------------------------------- (2) trang trang
blank = Image.new("RGB", (900, 1200), "white")
res = C.is_blank_page(blank)
print("BLANK", res["reason_vi"], res["ink_ratio"])
check("trang trang sach: chac trang",
      res["is_blank"] and res["confident"] and res["ink_ratio"] == 0.0)

speck = Image.new("RGB", (900, 1200), "white")
d = ImageDraw.Draw(speck)
for i in range(12):
    x, y = 90 + i * 61, 120 + i * 83
    d.rectangle([x, y, x + 1, y + 1], fill=(90, 90, 90))
res = C.is_blank_page(speck)
print("SPECK", res["reason_vi"], res["clusters"], res["largest_cluster"])
check("trang trang co vai vet ban nho: van trang", res["is_blank"],
      str(res))

border = Image.new("RGB", (900, 1200), "white")
ImageDraw.Draw(border).rectangle([0, 0, 899, 1199], outline="black",
                                 width=5)
res = C.is_blank_page(border)
print("BORDER", res["reason_vi"], res["ink_ratio"])
check("chi vet den mep scan: trang trang", res["is_blank"], str(res))

stamp = Image.new("RGB", (900, 1200), "white")
d = ImageDraw.Draw(stamp)
d.ellipse([380, 500, 520, 640], outline=(180, 30, 30), width=6)
d.text((408, 552), "DA DUYET", fill=(180, 30, 30), font=font(26))
res = C.is_blank_page(stamp)
stats = C.page_ink_stats(stamp)
print("STAMP", res["reason_vi"], stats)
check("chi con dau: KHONG trang",
      not res["is_blank"] and stats["largest_cluster"] > 40, str(res))

pageno = Image.new("RGB", (900, 1200), "white")
ImageDraw.Draw(pageno).text((425, 1120), "127", fill="black",
                            font=font(36))
res = C.is_blank_page(pageno)
print("PAGENO", res["reason_vi"], res["ink_ratio"],
      res["largest_cluster"])
check("chi so trang: KHONG trang", not res["is_blank"], str(res))

figure = Image.new("RGB", (900, 1200), "white")
d = ImageDraw.Draw(figure)
d.rectangle([350, 500, 550, 650], outline="black", width=4)
d.line([(350, 650), (550, 500)], fill="black", width=4)
d.ellipse([420, 545, 480, 605], outline="black", width=4)
res = C.is_blank_page(figure)
print("FIGURE", res["reason_vi"], res["ink_ratio"])
check("chi hinh nho: KHONG trang", not res["is_blank"], str(res))

res = C.is_blank_page(blank, text_chars=120)
check("anh trang nhung co lop chu: KHONG trang", not res["is_blank"])

dark = Image.new("RGB", (900, 1200), (60, 60, 60))
check("trang toi dac: KHONG coi la trang trang",
      not C.is_blank_page(dark)["is_blank"])

# ------------------------------------------- (3) van tay / phan loai
def text_page(words="immune cells", footer="12"):
    img = Image.new("RGB", (900, 1200), "white")
    d = ImageDraw.Draw(img)
    text_block(d, 90, 90, 720, lines=12, step=78, words=words)
    d.text((435, 1120), footer, fill="black", font=font(32))
    return img


page_a = text_page()
page_b = text_page(words="antibody antigen vaccine", footer="13")
fp_a, fp_a2 = C.page_fingerprint(page_a), C.page_fingerprint(page_a.copy())
print("FP", fp_a["exact"][:12], fp_a["dhash"], fp_a["size_class"],
      fp_a["ink_ratio"])
check("van tay trang giong het: exact + dhash trung",
      fp_a["exact"] == fp_a2["exact"] and fp_a["dhash"] == fp_a2["dhash"])
check("van tay trang khac: exact khac",
      fp_a["exact"] != C.page_fingerprint(page_b)["exact"])

rows = C.classify_pages([
    {"page": 1, "img": page_a, "text_chars": 800,
     "orig_text": "immune cells 12"},
    {"page": 2, "img": page_a.copy(), "text_chars": 800,
     "orig_text": "immune cells 12"},
    {"page": 3, "img": page_b, "text_chars": 820,
     "orig_text": "antibody antigen 13"},
])
print("CLASSIFY dup", rows)
check("trung het: giu lan dau, bo lan sau kem trang goc",
      [r["action"] for r in rows] == ["keep", "skip_duplicate", "keep"]
      and rows[1]["duplicate_of"] == 1, str(rows))

rows = C.classify_pages([
    {"page": 1, "img": page_a, "orig_text": "immune cells page 12"},
    {"page": 2, "img": page_b, "orig_text": "antibody antigen page 13"},
])
print("CLASSIFY near", rows)
check("gan trung nhung chu khac: giu ca hai",
      [r["action"] for r in rows] == ["keep", "keep"], str(rows))

# Cung bo cuc, chi khac so trang o chan trang + chu goc khac so.
page_a13 = text_page(footer="13")
body = "immune cells in tissue " * 20
rows = C.classify_pages([
    {"page": 12, "img": page_a, "orig_text": body + "12"},
    {"page": 13, "img": page_a13, "orig_text": body + "13"},
])
print("CLASSIFY pageno", rows)
check("chi khac so trang (chu goc khac so): giu ca hai",
      [r["action"] for r in rows] == ["keep", "keep"], str(rows))

rows = C.classify_pages([
    {"page": 1, "img": stamp},
    {"page": 2, "img": blank},
    {"page": 3, "img": page_a},
    {"page": 4, "img": blank.copy()},
])
print("CLASSIFY blank", rows)
check("trang trang giua sach: bo trang trang, giu con lai",
      [r["action"] for r in rows]
      == ["keep", "skip_blank", "keep", "skip_blank"], str(rows))

# Bia chi co logo nho (du nho de coi la trang trang o trang thuong)
# van khong bao gio bi bo; cung anh do o trang 2 thi bo trang trang.
logo = Image.new("RGB", (900, 1200), "white")
ImageDraw.Draw(logo).rectangle([447, 597, 452, 602], fill="black")
rows = C.classify_pages([{"page": 1, "img": logo},
                         {"page": 2, "img": logo.copy()}])
print("CLASSIFY cover", rows)
check("bia trang 1 co cum muc: khong bo; trang 2 trang: bo",
      [r["action"] for r in rows] == ["keep", "skip_blank"], str(rows))

rows = C.classify_pages([
    {"page": 1, "fingerprint": fp_a},
    {"page": 2, "fingerprint": dict(fp_a)},
])
check("chi co van tay (khong anh): van nhan trung",
      [r["action"] for r in rows] == ["keep", "skip_duplicate"],
      str(rows))

summary = C.summary_vi(C.classify_pages([
    {"page": 1, "img": page_a},
    {"page": 2, "img": blank},
    {"page": 3, "img": page_a.copy()},
]))
print("SUMMARY", summary)
check("tom tat dem du giu/trang trang/trung kem so trang",
      "giữ 1" in summary and "trắng 2" in summary
      and "3 (trùng 1)" in summary, summary)

stats = C.page_ink_stats(page_a)
print("STATS", stats)
check("thong ke muc trang chu: muc + dong chu ro",
      stats["ink_ratio"] > 0.005 and stats["text_rows"] >= 8
      and stats["aspect"] < 1.0, str(stats))

print(f"\n{len(passed)} passed, {len(failed)} failed: {failed}")
sys.exit(1 if failed else 0)
