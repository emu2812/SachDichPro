"""fix45 FINAL S2 - hoi quy cho loi BO CUC trang scan (do that bench scan 11 trang,
v166-gate/fix45/final/S2):

  N  _ink_free: hat nhieu 1-2 px cua anh scan khong lam vung TRANG thanh \"co muc\"
     (interior_300: \"Xét nghiệm\" 2.8 pt vi khong duoc viet rong ra cho trong).
  V  o bang: mep phai mo rong dung truoc duong ke DOC (syn_table: \"Khoảng giá trị
     (g/L)\" 6.1 pt).
  L  dong cuoi doan canh trai khong bi canh phai theo cot bang (\"tháng đầu đời.\").
  C  ban goc Trung/Nhat: gop doan theo ky tu, noi dong khong chen dau cach
     (syn_cjk_zh dong 1 = 4.5 pt, dong 5 = 6.2 pt).
  F  nhan chu that trong hinh (hybrid, vung figure) duoc dich khi an toan; net ve /
     nen anh van bao ve (syn_figure: \"Antigen\", \"B cell\", \"Plasma cell\").
  P  chan trang \"Page 1\" la chu -> dich \"Trang 1\" (chi so trang thuan giu nguyen).
  E  end-to-end overlay trang scan tong hop: co chu o bang >= 70% co goc, cung co
     cho moi o, khong chong lan, khong de len duong ke doc.

Chay: python tests/test_final_s2.py   (khong can mang, khong can OCR)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))


def guard(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - code cu thieu ham -> FAIL, khong dung ca suite
        check(name, False, f"{type(e).__name__}: {e}")


from app import pdf_translate as P  # noqa: E402

FONT_DIRS = ["/usr/share/fonts/truetype/liberation", _isolate.real_path("~/workspace/winfonts"),
             r"C:\Windows\Fonts"]


def _font(names, size):
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


SERIF = ["LiberationSerif-Regular.ttf", "times.ttf", "Times.TTF"]
SANS = ["LiberationSans-Regular.ttf", "arial.ttf", "Arial.TTF"]


def speckled(w, h, seed=7, density=1 / 400):
    rnd = np.random.default_rng(seed)
    a = np.full((h, w), 255, np.uint8)
    n = int(w * h * density)
    a[rnd.integers(0, h, n), rnd.integers(0, w, n)] = rnd.integers(150, 200, n)
    return Image.fromarray(a).convert("RGB")


# ------------------------------------------------------------------ N
def _n():
    im = speckled(600, 80)
    check("N1 vung trang co hat nhieu 1 px rai rac = khong muc", P._ink_free(im, (10, 10, 590, 70)))
    im2 = im.copy()
    ImageDraw.Draw(im2).line((300, 0, 300, 79), fill=(0, 0, 0), width=1)
    check("N2 duong ke doc 1 px cat qua vung = CO muc", not P._ink_free(im2, (10, 10, 590, 70)))
    im3 = im.copy()
    ImageDraw.Draw(im3).text((100, 20), "ink", fill=(0, 0, 0), font=_font(SANS, 30))
    check("N3 chu that trong vung = CO muc", not P._ink_free(im3, (10, 10, 590, 70)))
    im4 = im.copy()
    ImageDraw.Draw(im4).rectangle((200, 30, 204, 34), fill=(0, 0, 0))
    check("N4 cham muc 5x5 px (khong phai hat nhieu) = CO muc", not P._ink_free(im4, (10, 10, 590, 70)))


guard("N ink_free", _n)


# ------------------------------------------------------------------ V
def _v():
    im = speckled(1500, 200)
    d = ImageDraw.Draw(im)
    d.line((0, 20, 1499, 20), fill=(0, 0, 0), width=3)
    d.line((0, 120, 1499, 120), fill=(0, 0, 0), width=3)
    d.line((700, 20, 700, 120), fill=(0, 0, 0), width=3)  # ke doc giua 2 cot
    f = _font(SERIF, 40)
    d.text((300, 50), "Range (g/L)", fill=(0, 0, 0), font=f)
    d.text((760, 50), "Half-life", fill=(0, 0, 0), font=f)
    rules = np.zeros((200, 1500), np.uint8)
    rules[19:23, :] = 255
    rules[119:123, :] = 255
    rules[20:121, 699:703] = 255
    b = {"text": "Range (g/L)", "bbox": (300, 55, 520, 95)}
    o = {"text": "Half-life", "bbox": (760, 55, 920, 95)}
    r = P._cell_room_right([b, o], b, rules, im)
    check("V1 o bang duoc mo rong sang phai toi TRUOC ke doc", 600 < r < 700, r)
    check("V2 khong bao gio vuot qua ke doc", r < 699, r)


guard("V cell_room_right", _v)


# ------------------------------------------------------------------ L
def _l():
    W = 2480
    # bang 3 cot (cot 3 mep phai x1 ~ 938) + doan van ben duoi, dong cuoi ngan x1=938
    blocks = [{"text": t, "bbox": bb} for t, bb in [
        ("Range (g/L)", (780, 381, 996, 421)), ("6.0 - 16.0", (777, 472, 941, 503)),
        ("0.8 - 3.0", (776, 563, 919, 594)), ("< 0.0002", (776, 747, 929, 778)),
        ("Five classes of immunoglobulin are recognised in humans", (253, 921, 2072, 962)),
        ("abundant class in serum and is the only class that crosses", (251, 980, 2087, 1021)),
        ("newborn during the first months of life.", (251, 1039, 938, 1080)),
    ]]
    b = blocks[-1]
    check("L1 dong cuoi doan canh trai KHONG bi coi la canh phai",
          not P._right_aligned_line(blocks, b["bbox"][2], W, b), b)
    cov = [{"bbox": bb} for bb in ((792, 248, 2359, 328), (1678, 376, 2359, 529), (1340, 566, 2357, 721),
                                   (549, 774, 2357, 826), (1926, 875, 2356, 928))]
    check("L2 bia canh phai van duoc nhan (co b)", P._right_aligned_line(cov, 2357, 2481, cov[2]))


guard("L right_aligned", _l)


# ------------------------------------------------------------------ C
def _c():
    j = P._join_prose(["每个免疫球蛋白分子由两条相同的重链和两条相同的", "轻链组成，并通过二硫键连接。"])
    check("C1 noi 2 dong Trung khong chen dau cach", " " not in j, j)
    check("C2 noi dong Latin van co dau cach", P._join_prose(["a b", "c d"]) == "a b c d")
    lines = [
        ("抗体是浆细胞在抗原刺激下产生的糖蛋白。每个免疫球蛋白分子由两条相同的重链和两条相同的", (248, 410, 2178, 462)),
        ("轻链组成，并通过二硫键连接。可变区构成抗原结合部位，而重链恒定区决定分子的效应功能。", (246, 484, 2151, 536)),
    ]
    bl = [{"text": t, "bbox": bb, "conf": 99.0} for t, bb in lines]
    g = P.ocr_prose_groups(bl, cjk=True)
    check("C3 2 dong doan Trung -> 1 nhom (cjk=True)", g == [[0, 1]], g)
    check("C4 khong cjk -> nhu cu (dong Trung khong co dau cach = 1 'tu')", P.ocr_prose_groups(bl) == [])


guard("C cjk prose", _c)


# ------------------------------------------------------------------ F
def _f():
    from app.layout_hybrid import _label_bg_safe, annotate_blocks, release_figure_labels

    im = Image.new("RGB", (2480, 1400), "white")
    d = ImageDraw.Draw(im)
    f = _font(SANS, 46)
    boxes = []
    for bx, lab in ((333, "Antigen"), (1000, "B cell"), (1667, "Plasma cell")):
        d.rectangle((bx, 200, bx + 458, 408), fill=(204, 222, 247), outline=(26, 51, 128), width=5)
        d.text((bx + 75, 270), lab, fill=(0, 0, 0), font=f)
        tb = d.textbbox((bx + 75, 270), lab, font=f)
        boxes.append((lab, tb))
    # anh chup (nhieu mau) co chu chen len -> khong an toan
    rnd = np.random.default_rng(3)
    photo = Image.fromarray(rnd.integers(0, 255, (300, 700, 3), dtype=np.uint8))
    im.paste(photo, (300, 800))
    d.text((400, 900), "Left ventricle", fill=(255, 255, 255), font=f)
    tb_photo = d.textbbox((400, 900), "Left ventricle", font=f)
    blocks = [{"text": lab, "bbox": tb, "conf": 95.0} for lab, tb in boxes]
    blocks.append({"text": "Left ventricle", "bbox": tb_photo, "conf": 92.0})
    blocks.append({"text": "a OE a", "bbox": (1200, 1000, 1400, 1040), "conf": 30.0})
    blocks.append({"text": "4", "bbox": (1500, 1000, 1530, 1040), "conf": 96.0})
    regs = [("figure", (300, 180, 2160, 1150), 0.9)]
    annotate_blocks(blocks, regs, 2480.0)
    check("F0 truoc khi mo: ca 6 dong bi bao ve (figure)",
          all(b["layout_protected"] == "figure" for b in blocks), [b["layout_protected"] for b in blocks])
    n = release_figure_labels(blocks, im)
    check("F1 3 nhan trong o mau phang duoc mo de dich", n == 3 and all(b.get("figure_label") for b in blocks[:3]),
          (n, [b.get("layout_protected") for b in blocks]))
    check("F2 nhan tren nen anh chup van bao ve (khong xoa anh)", blocks[3]["layout_protected"] == "figure")
    check("F3 net ve doc nham (tin cay thap) van bao ve", blocks[4]["layout_protected"] == "figure")
    check("F4 chu so le trong hinh van bao ve", blocks[5]["layout_protected"] == "figure")
    check("F5 nen sat vien o (mui ten/vien) -> khong an toan",
          not _label_bg_safe(im, (333 + 2, 205, 333 + 200, 260), pad=10))
    fl = [b for b in blocks if b.get("figure_label")]
    check("F6 nhan da mo khong bi gop vao doan/tieu de", P.ocr_prose_groups(fl) == [] and P.ocr_title_groups(fl) == [])


guard("F figure labels", _f)


# ------------------------------------------------------------------ P
def _p():
    from app.layout import filter_header_footer

    hb = [{"text": "Page 1", "bbox": (167, 3360, 270, 3400)}, {"text": "287", "bbox": (1200, 3360, 1260, 3400)},
          {"text": "Page 3 of 300", "bbox": (1000, 30, 1300, 70)}, {"text": "Body", "bbox": (200, 1000, 400, 1040)}]
    k, r = filter_header_footer(hb, 3509)
    kt = [b["text"] for b in k]
    check("P1 'Page 1' o chan trang duoc giu lai de DICH", "Page 1" in kt and "Page 3 of 300" in kt, kt)
    check("P2 so trang thuan '287' van giu nguyen (khong dich)", [b["text"] for b in r] == ["287"], r)
    check("P3 khuon 'Page 1' -> 'Trang 1'", P.page_label_vi("Page 1") == "Trang 1")
    check("P4 khuon 'Page 3 of 300' -> 'Trang 3/300'", P.page_label_vi("Page 3 of 300") == "Trang 3/300")
    check("P5 cau thuong khong khop khuon", P.page_label_vi("Page layout matters") is None)


guard("P page label", _p)


# ------------------------------------------------------------------ G (hop OCR hut chu cai dau)
def _g():
    f = _font(["LiberationSans-Bold.ttf", "arialbd.ttf"], 60)
    img = Image.new("RGB", (1200, 300), "white")
    d = ImageDraw.Draw(img)
    d.text((100, 100), "IMMUNOLOGY", font=f, fill=(20, 25, 60))
    a = np.asarray(img.convert("L"))
    cols = np.where((a < 128).any(0))[0]
    rows = np.where((a < 128).any(1))[0]
    gx0 = int(cols[0])
    # hop OCR bat dau SAU chu "I" (nhu cover_300 that): tim cot trang dau tien sau "I"
    k = gx0
    while (a[:, k] < 128).any():
        k += 1
    b = {"text": "IMMUNOLOGY", "bbox": [k + 1, int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1], "conf": 96}
    n = P._snap_glyph_edges(img, [b])
    check("G1 hop OCR hut chu 'I' dau -> noi toi net chu (xoa het, khong vet '|')",
          n == 1 and b["bbox"][0] <= gx0, (n, b["bbox"], gx0))
    # bullet + DAU CACH truoc dong: khong noi (bullet khong bi xoa mat)
    img2 = Image.new("RGB", (1200, 300), "white")
    d2 = ImageDraw.Draw(img2)
    f2 = _font(["LiberationSans-Regular.ttf", "arial.ttf"], 40)
    d2.text((100, 100), "\u2022", font=f2, fill="black")
    d2.text((140, 100), "Serum level", font=f2, fill="black")
    a2 = np.asarray(img2.convert("L"))
    c2 = np.where((a2[:, 135:] < 128).any(0))[0] + 135
    r2 = np.where((a2 < 128).any(1))[0]
    b2 = {"text": "Serum level", "bbox": [int(c2[0]), int(r2[0]), int(c2[-1]) + 1, int(r2[-1]) + 1], "conf": 95}
    old = list(b2["bbox"])
    P._snap_glyph_edges(img2, [b2])
    check("G2 bullet cach 1 dau cach -> KHONG noi (bullet giu nguyen)", b2["bbox"] == old, (b2["bbox"], old))
    # duong ke doc dai sat o bang -> khong noi (vuot dai dong)
    img3 = Image.new("RGB", (800, 400), "white")
    d3 = ImageDraw.Draw(img3)
    d3.line([(98, 50), (98, 350)], fill="black", width=2)
    d3.text((102, 180), "Test", font=f2, fill="black")
    a3 = np.asarray(img3.convert("L"))
    c3 = np.where((a3[:, 101:] < 128).any(0))[0] + 101
    r3 = np.where((a3[150:250] < 128).any(1))[0] + 150
    b3 = {"text": "Test", "bbox": [int(c3[0]), int(r3[0]), int(c3[-1]) + 1, int(r3[-1]) + 1], "conf": 95}
    old3 = list(b3["bbox"])
    P._snap_glyph_edges(img3, [b3])
    check("G3 duong ke doc sat o -> KHONG noi", b3["bbox"] == old3, (b3["bbox"], old3))


guard("G snap glyph edges", _g)


# ------------------------------------------------------------------ E (end-to-end overlay)
def _e():
    import fitz

    W, H = 2480, 3508
    im = speckled(W, H, seed=11)
    d = ImageDraw.Draw(im)
    body = _font(SERIF, 36)
    para = ["Five classes of immunoglobulin are recognised in humans: IgG, IgA, IgM, IgD and",
            "IgE. IgG is the most abundant class in serum and is the only class that crosses the",
            "placenta, providing passive immunity to the newborn during the first months of life."]
    y = 300
    pblocks = []
    for t in para:
        d.text((250, y), t, fill=(0, 0, 0), font=body)
        pblocks.append({"text": t, "bbox": d.textbbox((250, y), t, font=body), "conf": 96.0})
        y += 52
    # bang 3 cot co ke ngang + ke doc
    x0, cw, ty, rh = 250, [500, 625, 625], 600, 92
    rows = [("Class", "Range (g/L)", "Half-life (days)"), ("Serum IgG", "6.0 - 16.0", "21"),
            ("Serum IgA", "0.8 - 3.0", "6")]
    cblocks = []
    for i, r in enumerate(rows):
        yy = ty + i * rh
        d.line((x0, yy, x0 + sum(cw), yy), fill=(0, 0, 0), width=3)
        xx = x0
        for j, c in enumerate(r):
            d.text((xx + 25, yy + 25), c, fill=(0, 0, 0), font=body)
            cblocks.append({"text": c, "bbox": d.textbbox((xx + 25, yy + 25), c, font=body), "conf": 96.0})
            xx += cw[j]
    yb = ty + len(rows) * rh
    d.line((x0, yb, x0 + sum(cw), yb), fill=(0, 0, 0), width=3)
    for xx in (x0, x0 + cw[0], x0 + cw[0] + cw[1], x0 + sum(cw)):
        d.line((xx, ty, xx, yb), fill=(0, 0, 0), width=3)
    tr = {"Class": "Lớp", "Range (g/L)": "Khoảng giá trị (g/L)", "Half-life (days)": "Thời gian bán thải (ngày)",
          "Serum IgG": "IgG huyết thanh", "Serum IgA": "IgA huyết thanh"}

    def fake_one(translator, text, src, dst, *a, **k):
        t = text.strip()
        if t in tr:
            return tr[t]
        if t in ("6.0 - 16.0", "0.8 - 3.0", "21", "6"):
            return t
        return "Có năm loại globulin miễn dịch ở người: IgG, IgA, IgM, IgD và IgE. IgG là loại nhiều nhất " \
               "trong huyết thanh và là loại duy nhất đi qua nhau thai, cho trẻ sơ sinh miễn dịch thụ động " \
               "trong những tháng đầu đời."

    old1, old2 = P._translate_one, P._prefetch_page
    P._translate_one, P._prefetch_page = fake_one, (lambda *a, **k: None)
    try:
        doc = fitz.open()
        page = doc.new_page(width=595.2, height=841.9)
        rep = {"warnings": [], "skipped_blocks": 0, "translated_blocks": 0}
        P.overlay_ocr_page(page, im, [dict(b) for b in pblocks + cblocks], None,
                           {"src_lang": "en", "dst_lang": "vi", "ocr_layout_model": False}, rep, 0)
        sp = [s for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]
              if s["text"].strip() and s.get("alpha", 255) > 0]
    finally:
        P._translate_one, P._prefetch_page = old1, old2
    src_pt = 36 * 72 / 300.0  # co chu goc = 8.64 pt
    cell = {s["text"]: s for s in sp if s["text"] in tr.values()}
    check("E1 du 5 o bang da dich duoc ve", len(cell) == 5, sorted(cell))
    mins = min((s["size"] for s in cell.values()), default=0)
    check("E2 co chu o bang >= 70% co goc", mins >= 0.70 * src_pt, (round(mins, 2), src_pt))
    szs = sorted({round(s["size"], 1) for s in cell.values()})
    check("E3 MOI o cung 1 co chu", len(szs) == 1, szs)
    rng = cell.get("Khoảng giá trị (g/L)")
    vx = (x0 + cw[0] + cw[1]) * 595.2 / W
    check("E4 o 'Khoảng giá trị (g/L)' khong de len ke doc", rng is not None and rng["bbox"][2] < vx, rng and rng["bbox"])
    pz = sorted({round(s["size"], 2) for s in sp if s["text"] not in tr.values() and s["bbox"][1] < 600 * 841.9 / H})
    check("E5 doan van: 1 co chu chung, >= 70% goc", len(pz) == 1 and pz[0] >= 0.7 * src_pt, pz)
    last = [s for s in sp if "đầu đời" in s["text"]]
    check("E6 dong cuoi doan canh trai theo le doan", last and abs(last[0]["bbox"][0] - 250 * 595.2 / W) < 3,
          last and last[0]["bbox"])
    boxes = [(s["bbox"][0], s["origin"][1] - 0.72 * s["size"], s["bbox"][2], s["origin"][1] + 0.2 * s["size"])
             for s in sp]
    ov = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5:
                ov += 1
    check("E7 0 chong lan chu", ov == 0, ov)


guard("E overlay end-to-end", _e)

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
