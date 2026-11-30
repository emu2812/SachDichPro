"""fix45 FINAL S5 (MAJOR-6) - trang SCAN giu KIEU CHU goc (dam / nghieng), 1 quyet
dinh cho ca khoi (doan, hang tieu de bang, tieu de, nhom nhan), khong tran / chong.

  D  dong DAM (tieu de sans dam tren trang chu co chan, hang tieu de bang dam)
     -> font Bold; ca hang tieu de bang cung kieu (G3: chi "Lớp" dam).
  I  dong NGHIENG (chu thich hinh) -> font Italic (G3: chu thich ra chu dung).
  N  than bai thuong (co chan) -> KHONG dam, KHONG nghieng (precision).
  P  ca doan van = 1 font (khong tron dam/thuong trong doan).
  O  0 chong lan, moi o da dich.
  F  _line_style_features / _style_decide tren dong tong hop 200 + 300 dpi.

Chay: python tests/test_final_s5.py   (khong can mang, khong can OCR)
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

from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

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
    raise RuntimeError(f"thieu font {names}")


SERIF = ["LiberationSerif-Regular.ttf", "times.ttf"]
SERIF_B = ["LiberationSerif-Bold.ttf", "timesbd.ttf"]
SERIF_I = ["LiberationSerif-Italic.ttf", "timesi.ttf"]
SANS_B = ["LiberationSans-Bold.ttf", "arialbd.ttf"]
PW, PH = 595.2, 841.9
W, H = 2480, 3508
K = PW / W  # pt / px (300 dpi)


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


def is_bold(s):
    return "bold" in s["font"].lower() or bool(s.get("flags", 0) & 16)


def is_ital(s):
    f = s["font"].lower()
    return "italic" in f or "oblique" in f or bool(s.get("flags", 0) & 2)


def scan_like(im, dpi):
    """lam cu nhu scan: ha ve dpi, mo nhe, phong lai 300 dpi (app render scan 300 dpi)."""
    if dpi != 300:
        w, h = im.size
        im = im.resize((int(w * dpi / 300), int(h * dpi / 300)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.6))
        im = im.resize((w, h), Image.BICUBIC)
    else:
        im = im.filter(ImageFilter.GaussianBlur(0.5))
    return im


def build_page(dpi=300):
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    body, bodyb, bodyi, head = _font(SERIF, 44), _font(SERIF_B, 44), _font(SERIF_I, 40), _font(SANS_B, 66)
    items = []  # (text, font, kind)

    def put(x, y, t, f, kind):
        d.text((x, y), t, fill=(0, 0, 0), font=f)
        lft, tt, rr, bb = d.textbbox((x, y), t, font=f)
        items.append({"text": t, "bbox": [lft - 3, tt - 7, rr + 3, bb + 7], "conf": 96.0, "kind": kind})

    put(220, 220, "Chapter 3 Primary immunodeficiency", head, "head")
    y = 400
    for para in (["Primary immunodeficiencies are uncommon disorders of the immune system that",
                  "present with recurrent or unusual infections, and early diagnosis prevents",
                  "damage to the lungs and other organs in children and in adults alike."],
                 ["The first investigations are a full blood count and the serum immunoglobulins",
                  "with specific antibody responses to tetanus and pneumococcal vaccines in adults",
                  "who have recurrent bacterial infections of the respiratory tract or the gut."]):
        for t in para:
            put(220, y, t, body, "body")
            y += 64
        y += 50
    # bang: hang tieu de DAM, hang du lieu thuong
    x0, cw, ty, rh = 220, [520, 600, 700], y + 60, 92
    for i, r in enumerate([("Class", "Range (g/L)", "Half-life (days)"), ("IgG", "6.0-16.0", "21")]):
        yy = ty + i * rh
        xx = x0
        for j, c in enumerate(r):
            put(xx, yy, c, bodyb if i == 0 else body, "th" if i == 0 else "td")
            xx += cw[j]
        yl = yy + 76
        d.line((x0, yl, x0 + sum(cw), yl), fill=(0, 0, 0), width=3)
    d.line((x0, ty - 14, x0 + sum(cw), ty - 14), fill=(0, 0, 0), width=3)
    put(220, ty + 2 * rh + 120, "Figure 3.1 Structure of an immunoglobulin molecule.", bodyi, "cap")
    return scan_like(im, dpi), items


TR = {"Chapter 3 Primary immunodeficiency": "Chương 3 Suy giảm miễn dịch nguyên phát",
      "Class": "Lớp", "Range (g/L)": "Khoảng (g/L)", "Half-life (days)": "Bán thải (ngày)",
      "IgG": "IgG", "6.0-16.0": "6,0-16,0", "21": "21",
      "Figure 3.1 Structure of an immunoglobulin molecule.": "Hình 3.1 Cấu trúc phân tử globulin miễn dịch."}


def run_overlay(im, blocks):
    import fitz

    def fake_one(translator, text, src, dst, *a, **k):
        t = " ".join(text.split())
        return TR.get(t, "Bản dịch của đoạn văn bản này ngắn hơn bản gốc.")

    old1, old2 = P._translate_one, P._prefetch_page
    P._translate_one, P._prefetch_page = fake_one, (lambda *a, **k: None)
    try:
        doc = fitz.open()
        page = doc.new_page(width=PW, height=PH)
        rep = {"warnings": [], "skipped_blocks": 0, "translated_blocks": 0}
        o = {"src_lang": "en", "dst_lang": "vi", "ocr_layout_model": False}
        P.overlay_ocr_page(page, im, [{k: v for k, v in b.items() if k != "kind"} for b in blocks], None, o, rep, 0)
        return spans_of(page), rep
    finally:
        P._translate_one, P._prefetch_page = old1, old2


def _page(dpi):
    im, items = build_page(dpi)
    sp, rep = run_overlay(im, items)
    # gan span -> dong goc theo vi tri (ban dich co the doi theo bang thuat ngu)
    kinds = {}
    for s in sp:
        cy = (s["bbox"][1] + s["bbox"][3]) / 2 / K
        cx = (s["bbox"][0] + 1) / K
        it = min(items, key=lambda b: abs((b["bbox"][1] + b["bbox"][3]) / 2 - cy) + 0.05 * abs(b["bbox"][0] - cx))
        kinds.setdefault(it["kind"], []).append(s)
    tag = f"[{dpi}dpi]"
    h = kinds.get("head", [])
    check(f"D1 {tag} tieu de sans dam -> Bold", h and all(is_bold(s) for s in h), [s["font"] for s in h])
    th = kinds.get("th", [])
    check(f"D2 {tag} ca 3 o hang tieu de bang dam (nhat quan)", len(th) == 3 and all(is_bold(s) for s in th),
          [s["font"] for s in th])
    td = kinds.get("td", [])
    check(f"N1 {tag} o du lieu bang (neu ve lai) thuong", all(not is_bold(s) and not is_ital(s) for s in td),
          [s["font"] for s in td])
    cap = kinds.get("cap", [])
    check(f"I1 {tag} chu thich nghieng -> Italic, khong dam", cap and all(is_ital(s) and not is_bold(s) for s in cap),
          [s["font"] for s in cap])
    bodysp = kinds.get("body", [])
    check(f"N2 {tag} than bai: co ban dich, khong dam, khong nghieng",
          bodysp and not any(is_bold(s) or is_ital(s) for s in bodysp), sorted({s["font"] for s in bodysp}))
    check(f"P1 {tag} ca than bai dung 1 font", len({s["font"] for s in bodysp}) == 1,
          sorted({s["font"] for s in bodysp}))
    check(f"O1 {tag} 0 chong lan", overlaps(sp) == 0, overlaps(sp))
    st = rep.get("scan_style") or {}
    check(f"R1 {tag} report scan_style dem dam >= 4, nghieng >= 1",
          st.get("bold_lines", 0) >= 4 and st.get("italic_lines", 0) >= 1, st)


guard("trang 300 dpi", lambda: _page(300))
guard("trang 200 dpi", lambda: _page(200))


def _f():
    # dac trung tung dong: cung 1 chu, 4 kieu x 2 dpi
    fonts = {"reg": SERIF, "bold": SERIF_B, "ital": SERIF_I}
    for dpi in (300, 200):
        res = {}
        for kname, fn in fonts.items():
            im = Image.new("RGB", (1600, 200), (255, 255, 255))
            f = _font(fn, 44)
            d = ImageDraw.Draw(im)
            t = "Serum immunoglobulin levels"
            d.text((40, 60), t, fill=(0, 0, 0), font=f)
            lft, tt, rr, bb = d.textbbox((40, 60), t, font=f)
            im = scan_like(im, dpi)
            b = {"text": t, "bbox": [lft - 3, tt - 7, rr + 3, bb + 7]}
            res[kname] = P._style_decide([P._line_style_features(im, b, K)])
        check(f"F1 [{dpi}dpi] thuong/dam/nghieng tach dung",
              res == {"reg": (False, False), "bold": (True, False), "ital": (False, True)}, res)
    check("F2 khong do duoc -> (None, None) (giu kieu cu)", P._style_decide([None]) == (None, None))
    bi = P._style_decide([{"wh": 0.11, "slant": 0, "gain": 1, "w": 100}], body_wh=0.10)
    check("F3 trang muc dam: net 0.11 em < 1.2 x than bai 0.10 -> khong dam", bi[0] is False, bi)
    tiny = Image.new("RGB", (8, 5), (255, 255, 255))
    check("F4 dong qua nho -> None", P._line_style_features(tiny, {"bbox": [0, 0, 8, 5]}, K) is None)


guard("F dac trung dong", _f)

def _k():
    # hop OCR SAT muc (RapidOCR syn_twocol: hop 41 px, chu 10.5 pt = 43.75 px):
    # co van xuoi phai ~ co goc (truoc S5: 0.95 x hop = 0.868 x goc)
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = _font(SERIF, 44)
    src_pt = 44 * 72 / 300.0
    lines = ["Antibodies are glycoproteins produced by plasma cells in response",
             "to antigen. Each immunoglobulin molecule consists of two identical",
             "heavy chains and two identical light chains linked by disulfide bonds."]
    blocks, y = [], 400
    for t in lines:
        d.text((220, y), t, fill=(0, 0, 0), font=f)
        lft, tt, rr, bb = d.textbbox((220, y), t, font=f)
        blocks.append({"text": t, "bbox": [lft - 2, tt - 1, rr + 2, bb + 1], "conf": 96.0})
        y += 59
    im = scan_like(im, 300)
    hb = sorted(b["bbox"][3] - b["bbox"][1] for b in blocks)[1] * K
    check("K0 dieu kien: hop OCR sat muc (0.95 x hop < 0.93 x co goc)", 0.95 * hb < 0.93 * src_pt, (hb, src_pt))
    import fitz

    old1, old2 = P._translate_one, P._prefetch_page
    P._translate_one = lambda *a, **k: "Kháng thể là glycoprotein do tương bào tạo ra."
    P._prefetch_page = lambda *a, **k: None
    try:
        doc = fitz.open()
        page = doc.new_page(width=PW, height=PH)
        rep = {"warnings": [], "skipped_blocks": 0, "translated_blocks": 0}
        P.overlay_ocr_page(page, im, [dict(b) for b in blocks], None,
                           {"src_lang": "en", "dst_lang": "vi", "ocr_layout_model": False}, rep, 0)
        sp = spans_of(page)
    finally:
        P._translate_one, P._prefetch_page = old1, old2
    szs = sorted({round(s["size"], 2) for s in sp})
    check("K1 hop sat muc: co van xuoi >= 0.95 x co goc", szs and min(szs) >= 0.95 * src_pt, (szs, src_pt))
    check("K2 hop sat muc: co van xuoi <= 1.03 x co goc", szs and max(szs) <= 1.03 * src_pt, (szs, src_pt))
    check("K3 0 chong lan", overlaps(sp) == 0, overlaps(sp))


guard("K co chu van xuoi voi hop OCR sat muc", _k)

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
