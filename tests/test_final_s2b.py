"""fix45 FINAL S2b - hoi quy cho phan BO CUC trang scan con ton sau S2 (do that bench
scan 12 trang, v166-gate/fix45/final/S2b):

  K  co chu van xuoi = CO GOC (do muc that, khong 0.95 x hop OCR co dem + nghieng):
     interior_300 than bai 9.97 pt vs goc 8.64 pt (1.15x).
  B  baseline chu dich = duong chan chu THAT cua dong goc; chan chu khong cham duong
     ke duoi o bang (interior_200 hang tieu de \"Xét nghiệm\").
  C  uoc co chu dong chu Han (0.92 em, khong phai \"chu thap\" 0.53 em).
  S  cung kieu doan tren trang -> cung co (min vua, san 70% co goc) - syn_cjk_zh 8.35
     vs 11.85 pt.
  L  nhan cung hang trong hinh: cung font, cung co, >= 70% neu nen trong cho phep
     (syn_figure 0.622-0.682, \"Tế bào B\" khac font).
  T  tieu de IN HOA (hop = cao chu hoa 0.72 em): co khong bi ep 0.95 x hop; dong
     canh giua van canh giua (cover_300 \"MIỄN DỊCH\" 0.698).

Chay: python tests/test_final_s2b.py   (khong can mang, khong can OCR)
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
        import traceback

        traceback.print_exc()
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
SANS_B = ["LiberationSans-Bold.ttf", "arialbd.ttf", "Arialbd.TTF"]
PW, PH = 595.2, 841.9
W, H = 2480, 3508
K = PW / W  # pt / px (300 dpi)


def speckled(w=W, h=H, seed=7, density=1 / 400):
    rnd = np.random.default_rng(seed)
    a = np.full((h, w), 255, np.uint8)
    n = int(w * h * density)
    a[rnd.integers(0, h, n), rnd.integers(0, w, n)] = rnd.integers(150, 200, n)
    return Image.fromarray(a).convert("RGB")


def skewed_line(im, xy, text, font, angle=0.4, pad=7, fill=(0, 0, 0)):
    """Ve 1 dong chu nghieng `angle` do (nhu trang scan lech) len im; tra hop
    OCR (kieu RapidOCR: bao ca dong nghieng + dem `pad` px) va baseline that o
    dau dong (px)."""
    d0 = ImageDraw.Draw(im)
    lft, t, r, b = d0.textbbox((0, 0), text, font=font)
    lay = Image.new("L", (r + 40, b + 400), 0)
    ImageDraw.Draw(lay).text((20, 200), text, fill=255, font=font)
    lay = lay.rotate(angle, resample=Image.BICUBIC, center=(20, 200 + font.getmetrics()[0]))
    bb = lay.getbbox()
    x, y = xy
    im.paste(Image.new("RGB", lay.size, fill), (x - 20, y - 200), lay)
    box = [x - 20 + bb[0], y - 200 + bb[1] - pad, x - 20 + bb[2], y - 200 + bb[3] + pad]
    return box, y + font.getmetrics()[0]


def spans_of(page):
    return [s for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]
            if s["text"].strip() and s.get("alpha", 255) > 0]


def overlaps(sp):
    boxes = [(s["bbox"][0], s["origin"][1] - 0.72 * s["size"], s["bbox"][2], s["origin"][1] + 0.2 * s["size"])
             for s in sp]
    ov = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5:
                ov += 1
    return ov


def run_overlay(im, blocks, tr, default=None, opts=None):
    import fitz

    def fake_one(translator, text, src, dst, *a, **k):
        t = " ".join(text.split())
        if t in tr:
            return tr[t]
        if default is not None:
            return default(t)
        return t

    old1, old2 = P._translate_one, P._prefetch_page
    P._translate_one, P._prefetch_page = fake_one, (lambda *a, **k: None)
    try:
        doc = fitz.open()
        page = doc.new_page(width=PW, height=PH)
        rep = {"warnings": [], "skipped_blocks": 0, "translated_blocks": 0}
        o = {"src_lang": "en", "dst_lang": "vi", "ocr_layout_model": False}
        o.update(opts or {})
        P.overlay_ocr_page(page, im, [dict(b) for b in blocks], None, o, rep, 0)
        return spans_of(page), rep, doc
    finally:
        P._translate_one, P._prefetch_page = old1, old2


# ------------------------------------------------------------------ K
def _k():
    im = speckled(seed=3)
    body = _font(SERIF, 36)  # 8.64 pt
    paras = [["Primary immunodeficiencies are uncommon but important disorders of the immune system that",
              "present with recurrent or unusual infections, and early diagnosis prevents organ damage."],
             ["The first investigations are a full blood count, serum immunoglobulins and specific",
              "antibody responses to tetanus and pneumococcal vaccines in every adult with infections."]]
    blocks, y = [], 300
    for para in paras:
        for t in para:
            box, _bl = skewed_line(im, (220, y), t, body)
            blocks.append({"text": t, "bbox": box, "conf": 96.0})
            y += 60
        y += 40
    src_pt = 36 * 72 / 300.0
    hb = sorted(b["bbox"][3] - b["bbox"][1] for b in blocks)[len(blocks) // 2] * K
    check("K0 dieu kien: hop OCR (nghieng + dem) cao hon chu goc >= 1.2x", hb >= 1.2 * src_pt, (hb, src_pt))
    # ban dich NGAN hon ban goc -> khong bi gioi han be rong: co = tran co
    sp, rep, _d = run_overlay(im, [dict(b) for b in blocks], {}, default=lambda t: "Bản dịch ngắn của đoạn văn.")
    szs = sorted({round(s["size"], 2) for s in sp})
    check("K2 van xuoi: co chu dich <= 1.03 x co goc (truoc: 0.95 x hop = 1.15x)",
          szs and max(szs) <= 1.03 * src_pt, (szs, src_pt))
    check("K3 van xuoi: co chu dich >= 0.95 x co goc (khong nho vo ly)", szs and min(szs) >= 0.95 * src_pt,
          (szs, src_pt))
    est = [P._src_line_pt(dict(b), im, K) for b in blocks]
    check("K1 _src_line_pt: co goc uoc tu muc that trong +-5%", all(abs(e / src_pt - 1) <= 0.05 for e in est),
          [round(e, 2) for e in est])


guard("K co chu van xuoi = co goc", _k)


# ------------------------------------------------------------------ B
def _b():
    im = speckled(seed=5)
    d = ImageDraw.Draw(im)
    body = _font(SERIF, 36)
    x0, cw, ty, rh = 220, [520, 560, 700], 600, 86
    rows = [("Test", "Normal range", "Interpretation"), ("Serum IgG", "6.0-16.0 g/L", "Low in CVID")]
    blocks, bases = [], {}
    for i, r in enumerate(rows):
        yy = ty + i * rh
        xx = x0
        for j, c in enumerate(r):
            pos = (xx, yy)
            d.text(pos, c, fill=(0, 0, 0), font=body)
            lft, t, rr, bb = d.textbbox(pos, c, font=body)
            # hop kieu RapidOCR: dem 7 px tren/duoi
            blocks.append({"text": c, "bbox": [lft - 3, t - 7, rr + 3, bb + 7], "conf": 96.0})
            bases[c] = yy + body.getmetrics()[0]
            xx += cw[j]
        yl = yy + int(36 * 1.6) - 8
        d.line((x0, yl, x0 + sum(cw), yl), fill=(0, 0, 0), width=2)
    # 1 doan van de co than bai
    para = ["Laboratory evaluation should begin with a full blood count and serum immunoglobulins",
            "measured in every patient with recurrent bacterial infections of the respiratory tract."]
    y = 300
    for t in para:
        d.text((x0, y), t, fill=(0, 0, 0), font=body)
        lft, tt, rr, bb = d.textbbox((x0, y), t, font=body)
        blocks.append({"text": t, "bbox": [lft - 3, tt - 7, rr + 3, bb + 7], "conf": 96.0})
        y += 52
    tr = {"Test": "Xét nghiệm", "Normal range": "Giá trị bình thường", "Interpretation": "Ý nghĩa",
          "Serum IgG": "IgG huyết thanh", "Low in CVID": "Thấp trong CVID"}
    sp, rep, _d = run_overlay(im, [dict(b) for b in blocks], tr,
                              default=lambda t: "Cần đánh giá xét nghiệm công thức máu.")
    cell = {s["text"]: s for s in sp if s["text"] in tr.values()}
    check("B2 du 5 o bang da dich", len(cell) == 5, sorted(cell))
    bad = []
    for en, vi in tr.items():
        s = cell.get(vi)
        if s is None:
            continue
        if abs(s["origin"][1] - bases[en] * K) > 0.8:
            bad.append((vi, round(s["origin"][1], 2), round(bases[en] * K, 2)))
    check("B3 baseline chu dich = baseline goc (+-0.8 pt)", not bad, bad)
    rule_y = (ty + int(36 * 1.6) - 8 - 1) * K  # mep tren duong ke duoi hang tieu de
    hdr = [cell[v] for v in ("Xét nghiệm", "Giá trị bình thường", "Ý nghĩa") if v in cell]
    low = max((s["origin"][1] + 0.24 * s["size"] for s in hdr), default=99)
    check("B4 chan chu xuong hang tieu de khong cham duong ke duoi (khe >= 0.5 pt)", low <= rule_y - 0.5,
          (round(low, 2), round(rule_y, 2)))
    check("B5 0 chong lan", overlaps(sp) == 0, overlaps(sp))
    # baseline do tren anh
    for bl in blocks[:6]:
        m = P._line_baseline_px(im, bl["bbox"])
        if m is None or abs(m - bases[bl["text"]]) > 2:
            check("B1 _line_baseline_px = baseline that (+-2 px)", False, (bl["text"], m, bases[bl["text"]]))
            break
    else:
        check("B1 _line_baseline_px = baseline that (+-2 px)", True)


guard("B baseline that / khong cham ke", _b)


# ------------------------------------------------------------------ C
def _c():
    s, _ = P._scan_line_metrics("抗体是浆细胞在抗原刺激下产生的糖蛋白", 11 * 0.92)
    check("C1 dong chu Han: co uoc = chieu cao muc / 0.92 (11 pt)", abs(s - 11) <= 0.3, s)
    s2, _ = P._scan_line_metrics("Primary immunodeficiencies", 8.64 * 0.93)
    check("C2 dong Latin khong doi", abs(s2 - 8.64) <= 0.1, s2)


guard("C uoc co chu Han", _c)


# ------------------------------------------------------------------ S
def ocr_box(bb, pad=7):
    """hop OCR that co dem (Tesseract/RapidOCR: ~5-8 px o 300 dpi)."""
    x0, y0, x1, y1 = bb
    return [x0 - 3, y0 - pad, x1 + 3, y1 + pad]


EXTRA1, EXTRA2 = "", ""


def _s():
    im = speckled(seed=9)
    d = ImageDraw.Draw(im)
    body = _font(SERIF, 46)  # 11.04 pt
    p1 = ["Antibodies are glycoproteins produced by plasma cells in response",
          "to antigen and each molecule consists of two heavy chains."]
    p2 = ["Serum immunoglobulin levels should be measured in every patient",
          "with more than two episodes of pneumonia in one year at least."]
    blocks, y = [], 300
    for t in p1:
        d.text((250, y), t, fill=(0, 0, 0), font=body)
        blocks.append({"text": t, "bbox": ocr_box(d.textbbox((250, y), t, font=body)), "conf": 96.0})
        y += 66
    # hinh ngay duoi doan 1 -> doan 1 khong duoc them dong
    d.rectangle((250, y + 4, 2200, y + 600), outline=(0, 0, 0), width=4, fill=(205, 222, 245))
    y += 700
    for t in p2:
        d.text((250, y), t, fill=(0, 0, 0), font=body)
        blocks.append({"text": t, "bbox": ocr_box(d.textbbox((250, y), t, font=body)), "conf": 96.0})
        y += 66
    # chuoi dich: doan 1 dai hon doan 2 ~ 17% (phai nho lai ~ 0.8x de vua 2 dong)
    t1 = ("Kháng thể là các glycoprotein được tạo ra bởi tương bào để đáp ứng với kháng nguyên và mỗi phân "
          "tử gồm hai chuỗi nặng giống hệt nhau cùng hai chuỗi nhẹ." + EXTRA1)
    # doan 2 dich NGAN -> khong bi ep; code cu lay tran = 0.95 x hop OCR co dem
    # (> co goc) va nguong gop 0.75 x co lon nhat -> 2 doan cung kieu ra 2 co.
    t2 = "Đo globulin miễn dịch ở bệnh nhân viêm phổi tái diễn." + EXTRA2

    def tr(t):
        return t1 if t.startswith("Antibodies") else t2

    sp, rep, _d = run_overlay(im, blocks, {}, default=tr)
    src_pt = 46 * 72 / 300.0
    szs = sorted({round(s["size"], 2) for s in sp})
    check("S0 dieu kien: doan 1 bi ep (co < 0.9 x goc)", szs and min(szs) < 0.9 * src_pt, szs)
    check("S1 2 doan cung kieu goc -> CUNG 1 co chu", len(szs) == 1, szs)
    check("S2 co chung >= 70% co goc", szs and min(szs) >= 0.70 * src_pt, (szs, src_pt))
    check("S3 0 chong lan", overlaps(sp) == 0, overlaps(sp))
    check("S4 khong doan nao to hon co goc > 3% (hop OCR co dem)", szs and max(szs) <= 1.03 * src_pt, (szs, src_pt))


guard("S thong nhat co theo kieu", _s)


# ------------------------------------------------------------------ L
def _l():
    im = speckled(seed=13)
    d = ImageDraw.Draw(im)
    body = _font(SERIF, 44)
    lab = _font(SANS, 46)  # 11 pt sans thuong (nhu make_pages.figure)
    blocks, y = [], 300
    para = ["Antibodies are glycoproteins produced by plasma cells in response to antigen.",
            "Each molecule consists of two identical heavy chains and two light chains."]
    for t in para:
        d.text((250, y), t, fill=(0, 0, 0), font=body)
        blocks.append({"text": t, "bbox": list(d.textbbox((250, y), t, font=body)), "conf": 96.0})
        y += 62
    fy = 700
    rects = []
    for bx, t in ((333, "Antigen"), (1000, "B cell"), (1667, "Plasma cell")):
        r = (bx, fy, bx + 460, fy + 210)
        d.rectangle(r, outline=(30, 40, 120), width=5, fill=(205, 222, 245))
        d.text((bx + 75, fy + 75), t, fill=(0, 0, 0), font=lab)
        lft, tt, rr, bb = d.textbbox((bx + 75, fy + 75), t, font=lab)
        blocks.append({"text": t, "bbox": [lft - 2, tt - 6, rr + 2, bb + 6], "conf": 96.0})
        rects.append((r, t))
    for a, b in ((793, 1000), (1460, 1667)):
        d.line((a, fy + 105, b, fy + 105), fill=(0, 0, 0), width=5)
    # cot doc tu "B cell" xuong vong tron
    d.line((1230, fy + 210, 1230, fy + 330), fill=(0, 0, 0), width=5)
    d.ellipse((1130, fy + 330, 1330, fy + 530), outline=(120, 30, 30), width=5, fill=(245, 215, 220))
    tr = {"Antigen": "Kháng nguyên", "B cell": "Tế bào B", "Plasma cell": "Tế bào huyết tương"}
    sp, rep, _d = run_overlay(im, blocks, tr, default=lambda t: "Kháng thể là glycoprotein do tương bào tạo ra.")
    labs = {s["text"]: s for s in sp if s["text"] in tr.values()}
    check("L1 3 nhan dich, moi nhan 1 dong (khong ngat 2 dong)", len(labs) == 3, sorted(s["text"] for s in sp))
    fonts = {s["font"] for s in labs.values()}
    check("L2 3 nhan CUNG 1 font", len(fonts) == 1, fonts)
    szs = sorted({round(s["size"], 2) for s in labs.values()})
    check("L3 3 nhan CUNG 1 co", len(szs) == 1, szs)
    src_pt = 46 * 72 / 300.0
    check("L4 co nhan >= 70% co goc", szs and min(szs) >= 0.70 * src_pt, (szs, src_pt))
    inside = all(labs[tr[t]]["bbox"][2] <= (r[2] - 5) * K and labs[tr[t]]["bbox"][0] >= r[0] * K
                 for r, t in rects if tr[t] in labs)
    check("L5 nhan nam TRONG khung hinh (khong de len vien)", inside,
          [(t, labs.get(tr[t], {}).get("bbox"), r) for r, t in rects])
    check("L6 0 chong lan", overlaps(sp) == 0, overlaps(sp))
    g = P._label_row_groups(blocks, set(), None)
    check("L7 _label_row_groups: 3 nhan cung hang = 1 nhom, doan van khong vao nhom",
          len({g.get(i) for i in (2, 3, 4)}) == 1 and 2 in g and 0 not in g and 1 not in g, g)


guard("L nhan trong hinh", _l)


# ------------------------------------------------------------------ T
def _t():
    im = speckled(seed=17)
    d = ImageDraw.Draw(im)
    big = _font(SANS_B, 80)  # 19.2 pt
    small = _font(SANS, 30)
    lines = [(big, "CLINICAL", 520), (big, "IMMUNOLOGY", 650), (small, "SEVENTH EDITION", 870),
             (small, "with website", 936)]
    blocks = []
    for f, t, y in lines:
        w = d.textlength(t, font=f)
        x = (W - w) / 2
        d.text((x, y), t, fill=(20, 30, 60), font=f)
        lft, tt, rr, bb = d.textbbox((x, y), t, font=f)
        blocks.append({"text": t, "bbox": [lft, tt, rr, bb], "conf": 96.0})
    hb = (blocks[0]["bbox"][3] - blocks[0]["bbox"][1]) * K
    check("T0 dieu kien: hop chu HOA < 0.8 x co chu", hb < 0.8 * 19.2, hb)
    tr = {"CLINICAL IMMUNOLOGY": "MIỄN DỊCH HỌC LÂM SÀNG", "SEVENTH EDITION": "PHIÊN BẢN THỨ BẢY",
          "with website": "với trang web"}
    sp, rep, _d = run_overlay(im, blocks, tr)
    tl = [s for s in sp if s["text"] in ("MIỄN DỊCH HỌC", "LÂM SÀNG")]
    check("T1 tieu de tach 2 dong", len(tl) == 2, [s["text"] for s in sp])
    szs = sorted({round(s["size"], 2) for s in tl})
    check("T2 tieu de >= 0.9 x co goc 19.2 pt (truoc: 0.95 x hop = 0.70)", szs and min(szs) >= 0.9 * 19.2, szs)
    check("T3 2 dong cung nhom tieu de CUNG co", len(szs) == 1, szs)
    cen = [abs((s["bbox"][0] + s["bbox"][2]) / 2 - PW / 2) for s in sp]
    check("T4 moi dong canh giua van canh giua (lech tam <= 3 pt)", cen and max(cen) <= 3.0,
          [(s["text"], round(c, 1)) for s, c in zip(sp, cen)])
    check("T5 0 chong lan", overlaps(sp) == 0, overlaps(sp))


guard("T tieu de IN HOA + canh giua", _t)


# ------------------------------------------------------------------ G
# (coordinator 7) bia that cover_300: "ESSENTIALS OF" (15.36 pt) / "CLINICAL" /
# "IMMUNOLOGY" (19.2 pt) bi dich TUNG MANH "CẦN THIẾT CỦA / MIỄN DỊCH / HỌC LÂM
# SÀNG": nhom tieu de doi CUNG co chu -> dong "OF" (tu noi, cum chua het) bi tach.
def _g():
    real = [  # hop OCR THAT cua bench cover_300 (S2/wtt/out_after2/raw/ours/cover_300.json)
        {"text": "CHAPMAN AND HOLLIS'S", "bbox": [837, 270, 1624, 322], "conf": 92.3},
        {"text": "ESSENTIALS OF", "bbox": [980, 392, 1484, 442], "conf": 96.5},
        {"text": "CLINICAL", "bbox": [1049, 518, 1416, 577], "conf": 96.3},
        {"text": "IMMUNOLOGY", "bbox": [958, 669, 1511, 729], "conf": 96.5},
        {"text": "HELEN R. MARSH | DAVID P. OKAFOR | ANNAM.J.K. VERHOEVEN", "bbox": [771, 810, 1698, 841],
         "conf": 92.6},
        {"text": "SEVENTH EDITION", "bbox": [1073, 870, 1395, 897], "conf": 96.3},
        {"text": "with website", "bbox": [1154, 936, 1316, 960], "conf": 96.9},
        {"text": "NORTHGATE Medical", "bbox": [1033, 994, 1437, 1027], "conf": 94.1},
    ]
    g = P.ocr_title_groups(real)
    # cum "CHAPMAN AND HOLLIS'S" + "ESSENTIALS OF" (cung co 15.36) = TEN SACH theo
    # mau (book_title_eponym_vi) -> 1 nhom rieng, dich bang mau; "CLINICAL IMMUNOLOGY"
    # (19.2 pt) = nhom thu 2. (lan sua truoc [[1,2,3]] cat "CHAPMAN AND HOLLIS'S"
    # khoi "ESSENTIALS OF" -> may dich "CHAPMAN VÀ HOLLIS CỦA" + "YẾU TỐ CẦN THIẾT".)
    check("G1 bia that: [CHAPMAN AND HOLLIS'S + ESSENTIALS OF] = 1 nhom ten sach (mau), "
          "[CLINICAL + IMMUNOLOGY] = 1 nhom", g == [[0, 1], [2, 3]], g)
    check("G1b cum ten sach khop mau -> 'CHAPMAN VÀ HOLLIS – NHỮNG ĐIỀU CỐT YẾU VỀ'",
          getattr(P, "_title_template_vi", lambda *a: None)("CHAPMAN AND HOLLIS'S ESSENTIALS OF", "en", "vi")
          == "CHAPMAN VÀ HOLLIS – NHỮNG ĐIỀU CỐT YẾU VỀ", "")
    check("G2 tu noi khong lam gop van xuoi / dong khac co chu",
          P.ocr_title_groups([{"text": "THE", "bbox": [100, 100, 300, 160], "conf": 96},
                              {"text": "small caption line", "bbox": [100, 170, 500, 190], "conf": 96},
                              {"text": "X", "bbox": [100, 200, 120, 220], "conf": 96}]) == [], "")
    im = speckled(seed=21)
    d = ImageDraw.Draw(im)
    mid, big, small = _font(SANS_B, 64), _font(SANS_B, 80), _font(SANS, 30)
    lines = [(mid, "ESSENTIALS OF", 380), (big, "CLINICAL", 500), (big, "IMMUNOLOGY", 650),
             (small, "SEVENTH EDITION", 870), (small, "with website", 936), (small, "NORTHGATE Medical", 1000)]
    blocks = []
    for f, t, y in lines:
        w = d.textlength(t, font=f)
        x = (W - w) / 2
        d.text((x, y), t, fill=(20, 30, 60), font=f)
        lft, tt, rr, bb = d.textbbox((x, y), t, font=f)
        blocks.append({"text": t, "bbox": [lft - 3, tt - 6, rr + 3, bb + 6], "conf": 96.0})
    calls = []

    def tr(t):
        calls.append(t)
        return {"ESSENTIALS OF CLINICAL IMMUNOLOGY": "CƠ SỞ MIỄN DỊCH HỌC LÂM SÀNG"}.get(t, t)

    sp, rep, _d = run_overlay(im, blocks, {}, default=tr)
    check("G3 ca cum tieu de dich 1 LAN (khong dich rieng 'ESSENTIALS OF')",
          "ESSENTIALS OF CLINICAL IMMUNOLOGY" in calls and "ESSENTIALS OF" not in calls, calls)
    tl = [s for s in sp if s["origin"][1] < 800 * K]
    joined = " ".join(s["text"] for s in sorted(tl, key=lambda s: s["origin"][1]))
    check("G4 3 dong tieu de = ban dich ca cum, dung thu tu", joined == "CƠ SỞ MIỄN DỊCH HỌC LÂM SÀNG",
          [s["text"] for s in tl])
    by = sorted(tl, key=lambda s: s["origin"][1])
    if len(by) == 3:
        r = by[1]["size"] / by[0]["size"]
        check("G5 moi co chu goc giu co rieng (19.2/15.36 = 1.25 +-12%)", 1.1 <= r <= 1.4,
              [round(s["size"], 2) for s in by])
        check("G6 2 dong cung co 19.2 pt -> CUNG co", abs(by[1]["size"] - by[2]["size"]) < 0.01,
              [round(s["size"], 2) for s in by])
    else:
        check("G5 moi co chu goc giu co rieng (19.2/15.36 = 1.25 +-12%)", False, len(by))
    check("G7 0 chong lan", overlaps(sp) == 0, overlaps(sp))

    # G8-G11: bia du 4 dong nhu bia that (ten tac gia + "ESSENTIALS OF" o co nho,
    # "CLINICAL"/"IMMUNOLOGY" co lon, canh giua). May dich "vung" cum ten sach
    # (VinAI that: "CHAPMAN VÀ HOLLIS CẦN THIẾT CỦA") -> phai dung mau ten sach.
    im = speckled(seed=22)
    d = ImageDraw.Draw(im)
    lines = [(mid, "CHAPMAN AND HOLLIS'S", 260), (mid, "ESSENTIALS OF", 380), (big, "CLINICAL", 500),
             (big, "IMMUNOLOGY", 650), (small, "HELEN R. MARSH | DAVID P. OKAFOR", 800),
             (small, "SEVENTH EDITION", 870), (small, "with website", 936),
             (small, "NORTHGATE Medical", 1000)]
    blocks = []
    for f, t, y in lines:
        w = d.textlength(t, font=f)
        x = (W - w) / 2
        d.text((x, y), t, fill=(20, 30, 60), font=f)
        lft, tt, rr, bb = d.textbbox((x, y), t, font=f)
        blocks.append({"text": t, "bbox": [lft - 3, tt - 6, rr + 3, bb + 6], "conf": 96.0})
    calls = []
    mt = {"CHAPMAN AND HOLLIS'S ESSENTIALS OF": "CHAPMAN VÀ HOLLIS CẦN THIẾT CỦA",
          "CHAPMAN AND HOLLIS'S": "CHAPMAN VÀ HOLLIS CỦA", "ESSENTIALS OF": "YẾU TỐ CẦN THIẾT",
          "HELEN R. MARSH | DAVID P. OKAFOR": "HELEN R. MARSH | DAVID P. OKAFOR",
          "CLINICAL IMMUNOLOGY": "MIỄN DỊCH HỌC LÂM SÀNG", "SEVENTH EDITION": "PHIÊN BẢN THỨ BẢY"}

    def tr2(t):
        calls.append(t)
        return mt.get(t, t)

    sp, rep, _d = run_overlay(im, blocks, {}, default=tr2)
    tl = sorted([s for s in sp if s["origin"][1] < 760 * K], key=lambda s: s["origin"][1])
    joined = " ".join(s["text"] for s in tl)
    check("G8 ten sach 2 dong dung MAU (khong may dich): 'CHAPMAN VÀ HOLLIS – NHỮNG ĐIỀU CỐT YẾU VỀ "
          "MIỄN DỊCH HỌC LÂM SÀNG'", joined == "CHAPMAN VÀ HOLLIS – NHỮNG ĐIỀU CỐT YẾU VỀ MIỄN DỊCH HỌC LÂM SÀNG",
          [s["text"] for s in tl])
    check("G9 khong goi may dich cho cum ten sach / manh dong", not any(
        c in calls for c in ("CHAPMAN AND HOLLIS'S ESSENTIALS OF", "CHAPMAN AND HOLLIS'S", "ESSENTIALS OF")), calls)

    cen = [(s["bbox"][0] + s["bbox"][2]) / 2 for s in tl]
    check("G10 moi dong tieu de canh giua (tam lech < 1.5% trang)",
          bool(cen) and all(abs(c - PW / 2) < 0.015 * PW for c in cen), [round(c, 1) for c in cen])
    check("G11 0 chong lan", overlaps(sp) == 0, overlaps(sp))


guard("G tieu de qua tu noi (bia that)", _g)


# ------------------------------------------------------------------ N
# (coordinator 6) so trang THUAN o mep trang giu nguyen (khong dich): arabic +
# La Ma + co trang tri; nhan co CHU ("Page 1", "Page 3 of 300") PHAI dich.
def _n():
    from app.layout import filter_header_footer

    keep_as_is = ["287", "xii", "iv", "XLIV", "- 12 -", "12 |", "| 12", "(iv)", "— xii —", "3/300", "12-13"]
    translate = ["Page 1", "Page 3 of 300", "Trang 2", "CLINICAL IMMUNOLOGY 287", "MIX", "Contents xii"]
    bl = [{"text": t, "bbox": (250, 1170, 350, 1186)} for t in keep_as_is + translate]
    bl.append({"text": "xii", "bbox": (250, 600, 350, 616)})  # giua trang -> khong phai so trang
    k, r = filter_header_footer(bl, 1200)
    rt = [b["text"] for b in r]
    kt = [b["text"] for b in k]
    check("N1 so trang thuan (arabic/La Ma/trang tri) o mep trang -> giu nguyen", rt == keep_as_is, rt)
    check("N2 nhan co chu o mep trang -> dich", all(t in kt for t in translate), kt)
    check("N3 'xii' giua trang -> khong loc", kt.count("xii") == 1, kt)


guard("N so trang thuan", _n)

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
