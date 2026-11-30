"""fix45 FINAL S4 - hai loi "giong ban goc nhat" (do that bench scan, v166-gate/fix45/final/S4):

  E  thong tin sach: bia that 1.pdf "SEVENTH EDITION" -> "PHIÊN BẢN THỨ BẢY" ("phiên bản"
     = version phan mem). An ban sach = "ẤN BẢN THỨ BẢY". Quy tac TAT DINH (medical.
     book_metadata_vi) cho moi engine: offline khong qua mo hinh; Google chi bi sua
     khi dung SAI tu ("phiên bản"); cau thuong co edition/version khong bi dong toi;
     cong offline bat "phiên bản" cho "edition" la nghia sai.
  C  mau chu trang scan: ban dich ve DEN trong khi chu goc xanh navy (cover_300) ->
     lay mau MUC THAT cua dong goc (pdf_translate._scan_text_color), chu sang tren nen
     toi lay mau muc sang, tuong phan >= 4.5:1 (WCAG), khong do duoc -> den/trang.

Chay: python tests/test_final_s4.py   (khong can mang, khong can OCR, khong can mo hinh)
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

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


# ------------------------------------------------------------------ E1 quy tac tat dinh
def _e1():
    from app.medical import book_metadata_vi as bm

    cases = {
        "SEVENTH EDITION": "ẤN BẢN THỨ BẢY",
        "Seventh Edition": "Ấn bản thứ bảy",
        "seventh edition": "Ấn bản thứ bảy",
        "FIRST EDITION": "ẤN BẢN THỨ NHẤT",
        "Second Edition": "Ấn bản thứ hai",
        "FOURTH EDITION": "ẤN BẢN THỨ TƯ",
        "Tenth edition": "Ấn bản thứ mười",
        "TWENTIETH EDITION": "ẤN BẢN THỨ HAI MƯƠI",
        "7th Edition": "Ấn bản thứ 7",
        "1st edition": "Ấn bản thứ 1",
        "2nd Ed.": "Ấn bản thứ 2",
        "3rd edition": "Ấn bản thứ 3",
        "20th EDITION": "ẤN BẢN THỨ 20",
        "REVISED EDITION": "ẤN BẢN SỬA ĐỔI",
        "Revised and Expanded Edition": "Ấn bản sửa đổi, bổ sung",
        "International Edition": "Ấn bản quốc tế",
        "Edition 3": "Ấn bản thứ 3",
        "Volume 2": "Tập 2",
        "VOL. II": "TẬP II",
        "Vol. 3": "Tập 3",
        "Chapter 12": "Chương 12",
        "CHAPTER 4": "CHƯƠNG 4",
        "Part IV": "Phần IV",
        "PART ONE": "PHẦN MỘT",
    }
    bad = {k: (bm(k), v) for k, v in cases.items() if bm(k) != v}
    check(f"E1 thong tin sach -> tat dinh, giu kieu chu ({len(cases)} mau)", not bad, bad)
    # dong co chu khac / cau thuong -> KHONG phai dong thong tin sach
    plain = ["The seventh edition adds new chapters.", "SEVENTH EDITION with website", "Chapter 3: Heart failure",
             "Version 2.0", "Part of the problem", "edition", "Volume of distribution is large",
             "Chapter twelve covers asthma in detail"]
    hit = {p: bm(p) for p in plain if bm(p) is not None}
    check("E2 cau thuong / dong co noi dung -> None", not hit, hit)


# ------------------------------------------------------------------ E3 hau kiem moi engine
def _e3():
    from app.medical import fix_edition_wording as fx

    check("E3a Google sai 'PHIÊN BẢN THỨ BẢY' -> 'ẤN BẢN THỨ BẢY'",
          fx("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY") == ("ẤN BẢN THỨ BẢY", True), fx("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY"))
    r = fx("SEVENTH EDITION with website", "PHIÊN BẢN THỨ BẢY với trang web")
    check("E3b cum trong dong dai -> chi doi 'phiên bản'", r == ("ẤN BẢN THỨ BẢY với trang web", True), r)
    r = fx("This edition adds new chapters.", "Phiên bản này bổ sung các chương mới.")
    check("E3c 'This edition' -> 'Ấn bản này'", r == ("Ấn bản này bổ sung các chương mới.", True), r)
    keep = [
        ("SEVENTH EDITION", "TÁI BẢN LẦN THỨ BẢY"),  # Google dung tu khac (khong sai) -> khong dong
        ("SEVENTH EDITION", "ẤN BẢN THỨ BẢY"),
        ("Version 2.0 of the software", "Phiên bản 2.0 của phần mềm"),
        ("The new version of the 3rd edition", "Phiên bản mới của phiên bản thứ 3"),  # co 'version' -> khong doan
        ("A shorter form of the drug", "Một phiên bản ngắn hơn của thuốc"),  # goc khong co edition
        ("The heart pumps blood.", "Tim bơm máu."),
    ]
    bad = [(s, o, fx(s, o)) for s, o in keep if fx(s, o) != (o, False)]
    check("E3d ban dich dung / cau 'version' / cau khong co edition -> KHONG doi", not bad, bad)


def _tr(offline):
    from app import translator as T

    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False,
          "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
          "offline_only": bool(offline), "offline_fallback_policy": "offline"}
    return T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))


# ------------------------------------------------------------------ E4 duong Translator that
def _e4():
    from app import offline_mt as om

    calls = []

    def fake_model(t, s, d, terms=None, allow_download=True):
        calls.append((t, dict(terms or {})))
        if t.lower().strip() == "seventh edition":
            return "PHIÊN BẢN THỨ BẢY"  # dung loi that cua mo hinh
        if "website" in t.lower():
            v = (terms or {}).get("seventh edition")
            return (v.upper() if v else "PHIÊN BẢN THỨ BẢY") + " với trang web"
        return "Tim bơm máu."

    tr = _tr(offline=True)
    with patch.object(om, "translate", fake_model):
        a = tr.translate_paragraph("SEVENTH EDITION", "en", "vi")
        n_after_a = len(calls)
        b = tr.translate_paragraph("SEVENTH EDITION with website", "en", "vi")
        c = tr.translate_paragraph("The heart pumps blood.", "en", "vi")
    check("E4a offline: 'SEVENTH EDITION' -> 'ẤN BẢN THỨ BẢY' (khong qua mo hinh)",
          a == "ẤN BẢN THỨ BẢY" and n_after_a == 0, (a, calls))
    terms_b = calls[0][1] if calls else {}
    check("E4b offline: cum an ban trong dong -> thuat ngu bat buoc cho mo hinh",
          terms_b.get("seventh edition") == "ấn bản thứ bảy" and b == "ẤN BẢN THỨ BẢY với trang web", (b, terms_b))
    check("E4c offline: cau thuong khong bi dong", c == "Tim bơm máu.", c)

    # Google: sai -> sua; dung -> giu nguyen
    def google_said(text_out):
        tr = _tr(offline=False)

        def raw(text, src, dst):
            tr.last_provider = "google"
            return text_out

        tr.translate_raw = raw
        tr._online_possible = lambda: True
        return tr, tr.translate_paragraph("SEVENTH EDITION", "en", "vi")

    tr1, g1 = google_said("PHIÊN BẢN THỨ BẢY")
    check("E4d Google 'PHIÊN BẢN THỨ BẢY' -> hau kiem sua 'ẤN BẢN THỨ BẢY'",
          g1 == "ẤN BẢN THỨ BẢY" and tr1.stats.get("edition_fix") == 1, (g1, tr1.stats.get("edition_fix")))
    tr2, g2 = google_said("TÁI BẢN LẦN THỨ BẢY")
    check("E4e Google dung tu khac -> KHONG dong", g2 == "TÁI BẢN LẦN THỨ BẢY" and not tr2.stats.get("edition_fix"), g2)

    # TM cu da luu ban sai -> van duoc sua khi lay ra
    tr3 = _tr(offline=False)
    tr3.tm.put("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY", "en", "vi", "general", None, False, "google")
    tr3._online_possible = lambda: True
    g3 = tr3.translate_paragraph("SEVENTH EDITION", "en", "vi")
    check("E4f ban sai cu trong bo nho dich (TM) -> duoc sua khi dung lai", g3 == "ẤN BẢN THỨ BẢY", g3)
    # chieu khac (vi->en, en->fr) khong ap
    tr4 = _tr(offline=False)

    def raw4(text, src, dst):
        tr4.last_provider = "google"
        return "phiên bản"

    tr4.translate_raw = raw4
    tr4._online_possible = lambda: True
    g4 = tr4.translate_paragraph("edition", "en", "fr")
    check("E4g chi ap cho en->vi", g4 == "phiên bản", g4)


# ------------------------------------------------------------------ E5 cong offline
def _e5():
    from app import offline_quality as oq

    w = oq.wrong_sense_problems
    check("E5a cong offline: 'phiên bản' cho 'edition' = nghia sai",
          any("phiên bản" in x for x in w("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY", "en", "vi")),
          w("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY", "en", "vi"))
    check("E5b cong offline: nguon Phap 'septième édition' -> 'phiên bản' cung bi bat",
          bool(w("septième édition", "phiên bản thứ bảy", "fr", "vi")), "")
    ok = [("Version 2 of the app", "Phiên bản 2 của ứng dụng"),
          ("The latest release fixes bugs.", "Phiên bản mới nhất sửa lỗi."),
          ("SEVENTH EDITION", "ẤN BẢN THỨ BẢY"),
          ("A shorter form of the drug", "Một phiên bản ngắn hơn của thuốc")]
    bad = [(s, w(s, o, "en", "vi")) for s, o in ok if any("phiên bản" in x for x in w(s, o, "en", "vi"))]
    check("E5c cong offline: version/release/ban dung/goc khong co edition -> khong chan", not bad, bad)
    probs = oq.validate("SEVENTH EDITION", "PHIÊN BẢN THỨ BẢY", "en", "vi")
    check("E5d validate() bao loi nghia sai cho 'PHIÊN BẢN THỨ BẢY'",
          any("phiên bản" in p for p in probs), probs)


guard("E1 thong tin sach", _e1)
guard("E3 hau kiem", _e3)
guard("E4 duong Translator", _e4)
guard("E5 cong offline", _e5)


# ================================================================== C mau chu scan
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


SANS_B = ["LiberationSans-Bold.ttf", "arialbd.ttf", "Arialbd.TTF"]
SANS = ["LiberationSans-Regular.ttf", "arial.ttf", "Arial.TTF"]
PW, PH = 595.2, 841.9
W, H = 2480, 3508
NAVY = (18, 27, 56)


def page_with(lines, bg=(255, 255, 255), noise=0, seed=5, blur=False):
    """lines = [(text, (x, y), fill, size)] -> (anh, blocks OCR co dem 7 px)."""
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    blocks = []
    for text, (x, y), fill, size in lines:
        f = _font(SANS_B, size)
        d.text((x, y), text, fill=fill, font=f)
        lft, t, r, b = d.textbbox((x, y), text, font=f)
        blocks.append({"text": text, "bbox": [lft - 4, t - 7, r + 4, b + 7], "conf": 95.0})
    a = np.asarray(im, dtype=np.int16)
    if noise:
        rnd = np.random.default_rng(seed)
        a = np.clip(a + rnd.normal(0, noise, a.shape), 0, 255)
    im = Image.fromarray(a.astype(np.uint8))
    if blur:
        from PIL import ImageFilter

        im = im.filter(ImageFilter.GaussianBlur(1.2))
        im = im.convert("RGB")
    return im, blocks


def _rgb(c):
    return tuple(round(v * 255) for v in c)


def _close(c, ref, tol=14):
    return all(abs(a - b) <= tol for a, b in zip(_rgb(c), ref))


def _c1():
    im, bl = page_with([("CLINICAL IMMUNOLOGY", (600, 800), NAVY, 90)], noise=6)
    b = bl[0]["bbox"]
    bg = P._sample_bg_color(im, (b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2))
    rep = {}
    c = P._scan_text_color(im, b, bg, rep)
    check("C1 chu navy tren giay trang (nhieu scan) -> mau navy, khong den", _close(c, NAVY), (_rgb(c), rep))
    check("C1b dem ink_color_source", rep.get("ink_color_source") == 1, rep)


def _c2():
    bgc = (139, 38, 89)  # nen hong dam bia that 1.pdf
    im, bl = page_with([("SEVENTH EDITION", (600, 800), (252, 248, 252), 60)], bg=bgc, noise=4)
    b = bl[0]["bbox"]
    bg = P._sample_bg_color(im, (b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2))
    c = P._scan_text_color(im, b, bg)
    check("C2 chu sang tren nen toi -> lay muc SANG (khong lay mau nen)", _close(c, (252, 248, 252)), _rgb(c))


def _c3():
    im, bl = page_with([("faint grey caption text", (600, 800), (185, 185, 185), 60)])
    b = bl[0]["bbox"]
    bg = P._sample_bg_color(im, (b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2))
    rep = {}
    c = P._scan_text_color(im, b, bg, rep)
    cr = P._wcag_contrast(c, bg)
    check("C3 chu goc qua nhat (tuong phan < 4.5) -> day ve den toi khi >= 4.5:1",
          cr >= 4.5 and rep.get("ink_color_boosted") == 1 and _rgb(c)[0] < 185, (_rgb(c), round(cr, 2), rep))


def _c4():
    # chu tren anh chup nhieu mau (khong tin duoc) -> den/trang theo nen
    rnd = np.random.default_rng(1)
    a = rnd.integers(0, 256, (300, 900, 3), dtype=np.uint8)
    im = Image.fromarray(a)
    bg = P._sample_bg_color(im, (100, 100, 800, 200))
    rep = {}
    c = P._scan_text_color(im, (100, 100, 800, 200), bg, rep)
    check("C4 vung anh nhieu mau -> khong tin, dung den/trang theo nen",
          c == P._text_color_for_bg(bg) and rep.get("ink_color_fallback") == 1, (_rgb(c), rep))
    check("C4b hop rong / ngoai anh -> fallback, khong loi",
          P._scan_text_color(im, (5000, 5000, 5001, 5001), (1.0, 1.0, 1.0)) == (0.0, 0.0, 0.0), "")


def _c5():
    # mau den that (scan) -> gan den, khong lech sang mau khac
    im, bl = page_with([("Primary immunodeficiencies are uncommon", (300, 900), (0, 0, 0), 40)], noise=6, blur=True)
    b = bl[0]["bbox"]
    bg = P._sample_bg_color(im, (b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2))
    c = P._scan_text_color(im, b, bg)
    r, g, bb = _rgb(c)
    check("C5 chu den scan mo -> xam trung tinh dam (|R-G|,|G-B| <= 6, <= 90), tuong phan >= 4.5",
          max(abs(r - g), abs(g - bb)) <= 6 and r <= 90 and P._wcag_contrast(c, bg) >= 4.5, (r, g, bb))


def _run_overlay(im, blocks, tr):
    import fitz

    def fake_one(translator, text, src, dst, *a, **k):
        return tr.get(" ".join(text.split()), text)

    old1, old2 = P._translate_one, P._prefetch_page
    P._translate_one, P._prefetch_page = fake_one, (lambda *a, **k: None)
    try:
        doc = fitz.open()
        page = doc.new_page(width=PW, height=PH)
        rep = {"warnings": [], "skipped_blocks": 0, "translated_blocks": 0}
        P.overlay_ocr_page(page, im, [dict(b) for b in blocks], None,
                           {"src_lang": "en", "dst_lang": "vi", "ocr_layout_model": False}, rep, 0)
        sp = [s for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]
              if s["text"].strip() and s.get("alpha", 255) > 0]
        return sp, rep
    finally:
        P._translate_one, P._prefetch_page = old1, old2


def _c6():
    red = (170, 20, 30)
    im, bl = page_with([
        ("CLINICAL IMMUNOLOGY", (500, 700), NAVY, 90),
        ("The heart pumps blood through the body.", (300, 1200), red, 40),
    ], noise=5)
    sp, rep = _run_overlay(im, bl, {"CLINICAL IMMUNOLOGY": "MIỄN DỊCH HỌC LÂM SÀNG",
                                    "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể."})
    got = {s["text"].strip(): s["color"] for s in sp}

    def hx(c):
        return ((c >> 16) & 255, (c >> 8) & 255, c & 255)

    t = got.get("MIỄN DỊCH HỌC LÂM SÀNG")
    check("C6 overlay that: tieu de navy -> chu dich navy (truoc: den 0x000000)",
          t is not None and all(abs(a - b) <= 14 for a, b in zip(hx(t), NAVY)), {k: hx(v) for k, v in got.items()})
    r = got.get("Tim bơm máu đi khắp cơ thể.")
    check("C6b overlay that: chu do -> chu dich do",
          r is not None and all(abs(a - b) <= 18 for a, b in zip(hx(r), red)), {k: hx(v) for k, v in got.items()})


def _c7():
    # tuong phan WCAG: ham do chuan (trang/den = 21, cung mau = 1)
    check("C7 _wcag_contrast chuan", abs(P._wcag_contrast((1, 1, 1), (0, 0, 0)) - 21.0) < 0.01
          and abs(P._wcag_contrast((0.5, 0.5, 0.5), (0.5, 0.5, 0.5)) - 1.0) < 1e-6, "")


def _c8():
    # muc trung tinh sat trang/den (khu rang keo ve nen) -> trang/den tuyet doi
    im = Image.new("RGB", (1190, 400), (20, 20, 40))
    ImageDraw.Draw(im).text((80, 160), "The heart pumps blood.", fill=(255, 255, 255), font=_font(SANS, 14))
    bg = P._sample_bg_color(im, (78, 158, 702, 202))
    c = P._scan_text_color(im, (80, 160, 700, 200), bg)
    check("C8 chu trang nho tren navy -> trang tuyet doi (B-11)", c == (1.0, 1.0, 1.0), _rgb(c))
    im2 = Image.new("RGB", (1190, 400), (255, 255, 255))
    ImageDraw.Draw(im2).text((80, 160), "The heart pumps blood.", fill=(8, 8, 8), font=_font(SANS, 40))
    c2 = P._scan_text_color(im2, (76, 150, 700, 215), (1.0, 1.0, 1.0))
    check("C8b chu den (8,8,8) -> den tuyet doi", c2 == (0.0, 0.0, 0.0), _rgb(c2))


for nm, fn in [("C1", _c1), ("C2", _c2), ("C3", _c3), ("C4", _c4), ("C5", _c5), ("C6", _c6), ("C7", _c7), ("C8", _c8)]:
    guard(nm + " mau chu scan", fn)

# ================================================================== G: theo doi G3 review
# BLOCKER-1 (cong thuat ngu en->vi), MAJOR-4 (footer "Page 1" + dem), m-7..m-13.
G3_BAD = [  # nguyen van PDF S2b out_final (G3/scripts/probe_en_vi_gate.py)
    ("Antibodies are glycoproteins produced by plasma cells in response to antigen. Each immunoglobulin molecule "
     "consists of two identical heavy chains and two identical light chains linked by disulfide bonds. The variable "
     "regions form the antigen binding site, whereas the constant region of the heavy chain determines the effector "
     "functions of the molecule, including complement activation and binding to Fc receptors.",
     "Kháng thể là glycoprotein được sản xuất bởi các tế bào huyết tương để đáp ứng với kháng nguyên. Mỗi phân tử miễn "
     "dịch bao gồm hai chuỗi nặng giống hệt nhau và hai chuỗi ánh sáng giống hệt nhau liên kết với nhau bởi các liên "
     "kết di tích. Các vùng biến hình thành vị trí liên kết kháng nguyên, trong khi khu vực liên tục của chuỗi nặng xác "
     "định các chức năng hiệu ứng của phân tử, bao gồm kích hoạt bổ sung và ràng buộc với thụ thể Fc."),
    ("Serum immunoglobulin levels should be measured, and specific antibody responses to vaccination should be "
     "assessed before replacement therapy is started.",
     "Nồng độ immunoglobulin huyết thanh nên được đo và cần đánh giá đáp ứng kháng thể cụ thể đối với tiêm chủng trước "
     "khi bắt đầu thay thế liệu pháp."),
    ("Figure 2.1 Antigen stimulates B cells, which differentiate into plasma cells that secrete antibody.",
     "Hình 2.1 Kháng nguyên kích thích các tế bào B, phân biệt thành các tế bào huyết tương tiết ra kháng thể."),
]
G3_GOOD = [
    ("Each immunoglobulin molecule consists of two identical heavy chains and two identical light chains linked by "
     "disulfide bonds.",
     "Mỗi phân tử immunoglobulin gồm hai chuỗi nặng và hai chuỗi nhẹ giống hệt nhau, nối với nhau bằng cầu disulfua."),
    ("Complement activation leads to opsonization and lysis of bacteria.",
     "Hoạt hóa bổ thể dẫn đến opsonin hóa và ly giải vi khuẩn."),
    ("IgG binds to Fc receptors on phagocytes.", "IgG gắn với thụ thể Fc trên tế bào thực bào."),
    ("Activated B cells differentiate into plasma cells.", "Các tế bào B được hoạt hoá biệt hoá thành tương bào."),
    ("Specific antibody responses to vaccination should be assessed before replacement therapy is started.",
     "Cần đánh giá đáp ứng kháng thể đặc hiệu với tiêm chủng trước khi bắt đầu điều trị thay thế."),
    ("Keep the vaccine away from direct light.", "Bảo quản vắc-xin tránh ánh sáng trực tiếp."),
    ("This agreement is legally binding on both parties.", "Thỏa thuận này ràng buộc pháp lý đối với cả hai bên."),
    ("Ultrasound complements the physical examination.", "Siêu âm bổ sung cho thăm khám lâm sàng."),
    ("It is difficult to differentiate between viral and bacterial pneumonia.",
     "Khó phân biệt viêm phổi do virus với viêm phổi do vi khuẩn."),
    ("A specific diagnosis requires biopsy.", "Chẩn đoán cụ thể cần sinh thiết."),
    ("Vitamin D supplementation is recommended; complement levels were normal.",
     "Khuyến cáo bổ sung vitamin D; nồng độ bổ thể bình thường."),
    ("Low complement levels are found in active lupus nephritis.",
     "Nồng độ bổ thể thấp gặp trong viêm thận lupus đang hoạt động."),
]


def _g1():
    from app import offline_quality as oq

    lot = [o[:60] for s_, o in G3_BAD if not oq.validate(s_, o, "en", "vi")]
    check(f"G1a BLOCKER-1: {len(G3_BAD)} ban dich sai nghia y khoa that (S2b) -> cong CHAN", not lot, lot)
    p = oq.validate(*G3_BAD[0], "en", "vi")
    txt = " ".join(p)
    want = ["chuỗi ánh sáng", "di tích", "khu vực liên tục", "bổ sung", "ràng buộc"]
    check("G1b ly do chan neu dung tung nghia sai", all(w in txt for w in want), p)
    nham = [(o[:50], oq.validate(s_, o, "en", "vi")) for s_, o in G3_GOOD if oq.validate(s_, o, "en", "vi")]
    check(f"G1c {len(G3_GOOD)} ban dich DUNG (ca tu nghia thuong light/binding/complements) -> KHONG chan", not nham, nham)
    check("G1d cjk_vi_problems nhan nguon en (truoc: return [] ngay)", oq.cjk_vi_problems(*G3_BAD[2], "en", "vi"), "")


def _g2():
    # BLOCKER-1 duong that: cong cuoi THAT cua offline_mt (_translate_checked) voi mo hinh gia
    # tra dung ban sai da in trong S2b -> phai RAISE (giu goc, cho Google), khong tra ban sai.
    from app import offline_mt as om

    bad_out = []
    for src_, bad in G3_BAD:
        with patch.object(om, "_translate_impl", side_effect=lambda *a, _b=bad, **k: _b):
            try:
                r = om._translate_checked(src_, "en", "vi", None, False, modes=[(False, True)],
                                          plans=[(("en", "vi", "vinai"),)], roundtrip=False)
            except om.OfflineQualityError:
                continue
            bad_out.append(r[:60])
    check(f"G2 cong cuoi offline_mt: {len(G3_BAD)} ban sai S2b -> OfflineQualityError (khong in)", not bad_out, bad_out)


def _mk_digital(path, pages):
    import fitz

    d = fitz.open()
    for body, foot in pages:
        pg = d.new_page(width=420, height=595)
        pg.insert_textbox(fitz.Rect(40, 60, 380, 200), body, fontsize=11, fontname="helv")
        pg.insert_text((190, 570), foot, fontsize=9, fontname="helv")
    d.save(path)


def _g3():
    # MAJOR-4: footer "Page N" PDF so -> "Trang N"; khoi loi -> dem skipped + page_coverage
    import fitz

    from app import offline_mt as om
    from app import translator as T

    d = tempfile.mkdtemp()
    src_pdf, out_pdf = os.path.join(d, "in.pdf"), os.path.join(d, "out.pdf")
    body1 = "The heart pumps blood through the body every minute of the day."
    body2 = "The kidneys filter the blood and remove waste products from it."
    _mk_digital(src_pdf, [(body1, "Page 1"), (body2, "Page 2")])
    MAP = {body1: "Tim bơm máu đi khắp cơ thể mỗi phút trong ngày.",
           body2: "Thận lọc máu và loại bỏ chất thải khỏi máu."}
    seen = []

    def fake(text, src, dst, terms=None):
        seen.append((text, src))
        if str(src) in ("", "auto"):
            raise om.OfflineUnavailableError("Dịch offline cần biết ngôn ngữ gốc (chưa nhận diện được)")
        t = text.strip()
        if t.startswith("Page "):
            return "Trang " + t.split()[1]
        return MAP.get(t, t)

    tr = _tr(offline=True)
    with patch.object(T, "_argos_translate", side_effect=fake):
        rep = P.translate_pdf_layout(src_pdf, out_pdf, tr, {"src_lang": "auto", "dst_lang": "vi", "overwrite": True})
    txt = [fitz.open(out_pdf)[i].get_text() for i in range(2)]
    check("G3a footer PDF so 'Page 1'/'Page 2' -> 'Trang 1'/'Trang 2' (truoc: giu 'Page 1', E-UNK-99)",
          "Trang 1" in txt[0] and "Trang 2" in txt[1] and "Page" not in txt[0] + txt[1],
          (txt, [x for x in seen if x[0].startswith("Page")]))
    pc = rep.get("page_coverage") or {}
    check("G3b page_coverage co cho trang SO, ca 2 trang complete",
          set(pc) >= {1, 2} and all(pc[k].get("complete") for k in (1, 2)) and pc[1].get("digital"), pc)
    check("G3c khong con loi_dich", not (rep.get("failure_reasons") or {}).get("loi_dich"), rep.get("failure_reasons"))

    # khoi dich loi -> skipped_blocks tang + trang CHUA 100%
    def fake2(text, src, dst, terms=None):
        if text.strip().startswith("The kidneys"):
            raise om.OfflineUnavailableError("mo hinh gia: loi")
        return fake(text, src, dst, terms)

    tr2 = _tr(offline=True)
    out2 = os.path.join(d, "out2.pdf")
    with patch.object(T, "_argos_translate", side_effect=fake2):
        rep2 = P.translate_pdf_layout(src_pdf, out2, tr2, {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    pc2 = rep2.get("page_coverage") or {}
    check("G3d khoi loi dich -> skipped_blocks >= 1 (truoc: 0 du loi_dich=1)",
          rep2.get("skipped_blocks", 0) >= 1 and rep2["failure_reasons"].get("loi_dich", 0) >= 1,
          (rep2.get("skipped_blocks"), rep2.get("failure_reasons")))
    check("G3e trang co khoi loi -> page_coverage complete=False + pages_not_full",
          pc2.get(2, {}).get("complete") is False and pc2.get(2, {}).get("kept", 0) >= 1
          and 2 in (rep2.get("pages_not_full") or []) and pc2.get(1, {}).get("complete") is True, (pc2, rep2.get("pages_not_full")))
    check("G3f translator.src_lang_hint duoc tra lai sau trang", getattr(tr, "src_lang_hint", "x") is None, tr.src_lang_hint)


def _g4():
    from app import translator as T

    check("G4a goi y ngon ngu chi cho khoi cung he chu",
          T._hint_script_ok("Page 1", "en") and not T._hint_script_ok("图1", "en")
          and not T._hint_script_ok("12", "en") and T._hint_script_ok("图一", "zh-CN"), "")


def _g5():
    from app import offline_quality as oq
    from app import translator as T

    p = oq.validate("SEVERE ANEMIA", "SEVERE thiếu máu", "en", "vi")
    check("G5a m-7 dong IN HOA: 'SEVERE' con nguyen = chua dich (khong phai viet tat)", p, p)
    ok = [oq.validate(s_, o, "en", "vi") for s_, o in [("ACE INHIBITORS", "THUỐC ỨC CHẾ ACE"),
                                                       ("Patients with CAD need statins.", "Bệnh nhân CAD cần statin."),
                                                       ("SEVERE ANEMIA", "THIẾU MÁU NẶNG")]]
    check("G5b m-7 viet tat that (ACE, CAD) van giu duoc", not any(ok), ok)
    names = {x: T._looks_like_names(x) for x in ["SEVERE ANEMIA", "ACUTE KIDNEY INJURY", "Heart Failure", "BLOOD TESTS"]}
    keep = {x: T._looks_like_names(x) for x in ["ELSEVIER Saunders", "JOHN SMITH", "Oxford University Press"]}
    check("G5c m-8 cum tu thuong y khoa KHONG phai ten rieng", not any(names.values()), names)
    check("G5d m-8 ten nguoi / nha xuat ban van la ten", all(keep.values()), keep)
    check("G5e m-9 Mendelian/Freudian khong giu nguyen; Parkinson/Alzheimer la ten (giu trong 'bệnh Parkinson')",
          not oq.en_proper_name("Mendelian") and not oq.en_proper_name("Freudian") and oq.en_proper_name("Parkinson"), "")
    from app.medical import MEDICAL_GLOSSARY as G

    check("G5f m-9 dang Viet chuan: bệnh Parkinson / bệnh Alzheimer / nghiệm pháp Coombs / di truyền theo Mendel",
          G.get("parkinson disease") == "bệnh Parkinson" and G.get("alzheimer disease") == "bệnh Alzheimer"
          and G.get("coombs test") == "nghiệm pháp Coombs" and G.get("mendelian inheritance") == "di truyền theo Mendel", "")


def _g6():
    check("G6 m-10 khong ngat dong giua tu ghep: 'MIỄN DỊCH HỌC / LÂM SÀNG' (truoc: 'MIỄN DỊCH / HỌC LÂM SÀNG')",
          P.split_by_weights_vi("MIỄN DỊCH HỌC LÂM SÀNG", [8, 10]) == ["MIỄN DỊCH HỌC", "LÂM SÀNG"],
          P.split_by_weights_vi("MIỄN DỊCH HỌC LÂM SÀNG", [8, 10]))
    check("G6b m-10 'NHỮNG ĐIỀU CỐT YẾU' khong bi tach",
          P.split_by_weights_vi("CHAPMAN VÀ HOLLIS – NHỮNG ĐIỀU CỐT YẾU VỀ", [20, 13])
          == ["CHAPMAN VÀ HOLLIS –", "NHỮNG ĐIỀU CỐT YẾU VỀ"], "")


def _g7():
    from app.medical import fix_vi_minute_unit as f

    cases = [("below 60 mL/min, and", "dưới 60 mL/min và", "dưới 60 mL/phút và"),
             ("infuse over 30 min", "truyền trong 30 min", "truyền trong 30 phút"),
             ("eGFR 5 mL/min/1.73 m2", "eGFR 5 mL/min/1.73 m2", "eGFR 5 mL/phút/1.73 m2"),
             ("CO in L/min", "CO tính bằng L/phút", "CO tính bằng L/phút"),
             ("min(a, b)", "min(a, b)", "min(a, b)"), ("Vitamin D", "Vitamin D", "Vitamin D")]
    bad = [(o, f(s_, o)[0]) for s_, o, w in cases if f(s_, o)[0] != w]
    check("G7a m-11 1 quy tac: giu ky hieu SI, chi 'min' -> 'phút'", not bad, bad)
    tr = _tr(offline=False)
    tr.translate_raw = lambda text, src, dst: "Giảm liều khi độ thanh thải dưới 60 mL/min."
    tr._online_possible = lambda: True
    g = tr.translate_paragraph("Reduce the dose when clearance falls below 60 mL/min.", "en", "vi")
    check("G7b m-11 ap cho moi engine (Google 'mL/min' -> 'mL/phút')", g.endswith("60 mL/phút."), g)


def _g8():
    import json
    import time

    from app import translator as T

    d = tempfile.mkdtemp()
    pth = os.path.join(d, "cd.json")
    now = time.time()
    with open(pth, "w") as fh:
        fh.write('{"google": %r, "libre": 1e400, "x": true, "y": "abc"}' % (now + 864000))
    cd = T.ProviderCooldown(path=pth) if "path" in T.ProviderCooldown.__init__.__code__.co_varnames else None
    if cd is None:
        check("G8 m-13 ProviderCooldown(path=)", False, T.ProviderCooldown.__init__.__code__.co_varnames)
        return
    u = dict(getattr(cd, "_until", {}))
    check("G8 m-13 _load: kep now+max, bo inf/bool/chuoi",
          set(u) == {"google"} and u["google"] <= now + T._COOLDOWN_MAX_SECONDS + 5, (u, json.dumps(str(u))))


for nm, fn in [("G1", _g1), ("G2", _g2), ("G3", _g3), ("G4", _g4), ("G5", _g5), ("G6", _g6), ("G7", _g7), ("G8", _g8)]:
    guard(nm + " G3-review", fn)

n_ok = sum(1 for _, ok in RESULTS if ok)
print(f"\nPASSED {n_ok}/{len(RESULTS)}")
if n_ok != len(RESULTS):
    print("FAILED:", [n for n, ok in RESULTS if not ok])
    sys.exit(1)
