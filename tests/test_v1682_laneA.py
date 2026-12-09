"""1.6.8.2 lane A (PC laneA d_old2 2026-12-08, replay Lens + Google that da ghi, trang G2 p3 / G5 p4 sach user).

A6 VANG THUA 'num': doan da dich DUNG nhung so viet bang chu khong khop 1-1 -> ca doan to vang:
   "cả 2 nhóm" -> "both groups", "nhóm thứ 3" -> "the third group", "một loại" -> "a type",
   "nấu chín" -> "undercooked" (chin = chin, khong phai so 9). Sua: quality.number_words_explained - chi bo vang
   khi MOI so thieu co cap tuong ung 2 ben; chu so that bi mat / 'năm' OCR sai / 'cả 2' mat 'both' VAN vang.
A2 TIEU DE MAT DAM: nguong dam tuyet doi (wh 0.098) chan dong tieu de chu HOA co dau; them bang chung net ngang
   tuong doi cua chinh trang (net >= 1.6 x than bai VA wh >= 1.2 x than bai) - chi THEM dam.
A5 DAU SOT: dau thanh tren 'ế' cua dong thut le bi cat khi khung xoa bi kep vao dong tren ->
   leftover_ink.diacritic_marks_above tra tung net dau de xoa rieng.
Du lieu TU TAO (khong dung chu sach that). PASS cay moi, FAIL cay 06cae00 (SD_ROOT=<cay cu>).
"""
import os
import sys

ROOT = os.environ.get("SD_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS = FAIL = 0


def ok(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, detail)


def t_num():
    from app import pdf_translate as P
    from app.quality import check_numbers

    false_yellow = [
        ("Kết quả ở cả 2 nhóm đều tốt.", "The results were good in both groups."),
        ("Nhóm thứ 3 được theo dõi thêm.", "The third group was followed further."),
        ("Thịt lợn chưa nấu chín.", "Undercooked pork."),
        ("Sau đó mỗi nhóm nhận một loại thuốc (bước 1).", "Then each group received a type of drug (step 1)."),
        ("Lần thứ 2, thứ 3... đáp ứng mạnh hơn một lượng lớn.", "The second, third time... responds more, a large amount."),
    ]
    for q, a in false_yellow:
        ok("A6 num dung khong vang: " + q[:30], not P._num_words_differ(q, a, "vi", "en"),
           check_numbers(q, a, "vi", "en"))
    # true yellow must stay: digit lost (keep original path), OCR 'năm', 'cả 2' without 'both', 'chín người', '1' digit -> 'one'
    keep = [
        ("Uống 5 viên mỗi ngày.", "Take tablets daily."),
        ("Chúng năm trong tế bào.", "They lie in cells."),
        ("Ở cả 2 nhóm đều tốt.", "It was good in the groups."),
        ("Có chín người bệnh.", "There are patients."),
        ("Lấy một mẫu và 1 ống.", "Take a sample and a tube."),
    ]
    for q, a in keep:
        # vang 'num' (doan da dich) hoac giu goc (check_numbers bao, number_words_only False) - deu la BAO
        flagged = P._num_words_differ(q, a, "vi", "en") or (
            bool(check_numbers(q, a, "vi", "en")) and not __import__("app.quality", fromlist=["x"]).number_words_only(
                q, a, "vi", "en"))
        ok("A6 num that van bao: " + q[:30], flagged)


def t_bold():
    from app import pdf_translate as P

    body = {"w": 1.0, "wh": 0.073, "slant": 0.0, "gain": 0.0, "run": 4.0}
    head = {"w": 1.0, "wh": 0.088, "slant": 0.0, "gain": 0.0, "run": 8.0}
    plain = {"w": 1.0, "wh": 0.080, "slant": 0.0, "gain": 0.0, "run": 4.0}
    try:
        b_head = P._style_decide([head], 0.073, 4.0)[0]
        b_plain = P._style_decide([plain], 0.073, 4.0)[0]
        b_body = P._style_decide([body], 0.073, 4.0)[0]
    except TypeError as e:
        ok("A2 _style_decide nhan net than bai", False, e)
        return
    ok("A2 tieu de net 2x than bai -> dam", b_head is True)
    ok("A2 dong thuong wh cao, net = than bai -> khong dam", b_plain is False)
    ok("A2 than bai -> khong dam", b_body is False)
    # thieu bang chung net -> hanh vi cu (chi nguong wh)
    ok("A2 khong co net -> nhu cu", P._style_decide([dict(head, run=0)], 0.073, 4.0)[0] is False)


def t_marks():
    from PIL import Image, ImageDraw

    from app import leftover_ink as L

    img = Image.new("RGB", (400, 200), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((20, 40, 380, 70), fill="black")  # dong tren (kep khung)
    d.rectangle((60, 100, 380, 130), fill="black")  # than dong thut le
    d.rectangle((90, 90, 95, 97), fill="black")  # net dau nam tren hop dong
    fn = getattr(L, "diacritic_marks_above", None)
    ok("A5 co diacritic_marks_above", fn is not None)
    if fn is None:
        return
    m = fn(img, (60, 100, 380, 130), others=[(20, 40, 380, 70)])
    ok("A5 tim dung 1 net dau", len(m) == 1 and m[0][0] <= 90 and m[0][2] >= 95 and m[0][1] <= 90, m)
    ok("A5 diacritic_above (vo boc) van tra dinh", L.diacritic_above(img, (60, 100, 380, 130),
                                                                     others=[(20, 40, 380, 70)]) is not None)


def t_fine_marks():
    """A6: copy_lost (1 tu Google lam mat chu) + xcol (cau vat cot) -> vang DUNG tu / cau tren trang da ve, khong ca khoi;
    khong tim chac -> ca khoi nhu cu."""
    import fitz

    from app import pdf_translate as P

    def run(why, key, val):
        doc = fitz.open()
        pg = doc.new_page(width=400, height=300)
        bb = fitz.Rect(20, 20, 380, 200)
        pg.insert_textbox(bb, "Alpha beta gamma delta. Epsilon zeta endnuclease theta iota kappa lambda mu nu xi "
                              "omicron pi rho. Sigma tau upsilon phi chi psi omega", fontsize=11)
        w = "Trang 1: p0001-b0"
        rep = {"_flag_bb": {0: {"p0001-b0": tuple(bb)}}, "_flag_where": [(w, why)], key: {w: val}}
        P._flag_where_to_marks(rep, 0, pg)
        return [m[0] for m in rep.get("_flag_marks", {}).get(0, [])], bb

    rs, bb = run("copy_lost", "_copy_lost_words", ["endnuclease"])
    ok("A6 copy_lost -> vang dung tu", len(rs) == 1 and rs[0].get_area() < 0.2 * bb.get_area(), rs)
    rs, bb = run("copy_lost", "_copy_lost_words", ["khongco"])
    ok("A6 copy_lost khong tim thay -> ca khoi", len(rs) == 1 and abs(rs[0].get_area() - bb.get_area()) < 1, rs)
    rs, bb = run("xcol", "_xcol_sent", "Sigma tau upsilon phi chi psi omega")
    ok("A6 xcol -> vang dung cau vat", 1 <= len(rs) <= 2 and sum(r.get_area() for r in rs) < 0.5 * bb.get_area(), rs)
    rs, bb = run("xcol", "_xcol_sent", "Sigma khong co")
    ok("A6 xcol khong tim thay -> ca khoi", len(rs) == 1 and abs(rs[0].get_area() - bb.get_area()) < 1, rs)


def t_xcell():
    """A6: khoi Tesseract trai 2 o bang ('|' la ke doc) -> lech thu tu chu so qua ke o khong phai bat dong so."""
    from app import ocr_lens as O

    fn = getattr(O, "_xcell_reorder", None)
    ok("A6 co _xcell_reorder", fn is not None)
    if fn is None:
        return
    tt = ["A", "|", "Ceftriaxon:", "2g/lần,", "B"]
    lt = ["A", "tiêm", "B", "Ceftriaxon:", "2g/lần,"]
    ok("A6 lech thu tu qua ke o -> khong vang", fn(tt, lt, 1, 4, 1, 2) is True)
    ok("A6 so chi may thay -> van vang", fn(tt, ["A", "tiêm", "B", "Ceftriaxon:", "g/lần,"], 1, 4, 1, 2) is False)
    ok("A6 khong co ke '|' -> van vang", fn(["A", "x", "Ceftriaxon:", "2g/lần,", "B"], lt, 1, 4, 1, 2) is False)
    ok("A6 so Lens khac -> van vang", fn(tt, ["A", "5", "B", "Ceftriaxon:", "2g/lần,"], 1, 4, 1, 2) is False)


def t_below_table():
    """A1: dong CHI co ke ngang o tren (ngay duoi day bang) khong phai o bang; o giua 2 ke / hang tieu de (ke duoi) van la o."""
    import numpy as np

    from app import pdf_translate as P

    fn = getattr(P, "_cell_rule_sides", None)
    ok("A1 co _cell_rule_sides", fn is not None)
    if fn is None:
        return
    r = np.zeros((400, 400), np.uint8)
    r[100, 10:390] = 255  # ke tren
    r[160, 10:390] = 255  # ke duoi o
    ok("A1 o giua 2 ke", fn(r, (20, 120, 300, 150)) == (True, True))
    ok("A1 dong ngay duoi day bang: chi ke tren", fn(r, (20, 170, 300, 200)) == (True, False))
    fb = getattr(P, "_below_table_line", None)
    ok("A1 co _below_table_line", fb is not None)
    if fb is None:
        return
    t = np.zeros((400, 400), np.uint8)
    t[100, 10:390] = 255
    t[160, 10:390] = 255  # day bang
    t[100:161, 10] = 255
    t[100:161, 389] = 255  # ke doc bang dung o day bang
    ok("A1 dong duoi day bang (ke doc dung o tren) -> ngoai bang", fb(t, (20, 170, 300, 200)) is True)
    ok("A1 o giua 2 ke -> khong", fb(t, (20, 120, 300, 150)) is False)
    t2 = t.copy()
    t2[160:400, 10] = 255  # ke doc cat qua hang cua dong -> van trong bang
    ok("A1 ke doc cat qua hang -> van la o bang", fb(t2, (20, 170, 300, 200)) is False)
    ok("A1 bang khong ke doc (chi ke ngang) -> van la o bang", fb(r, (20, 170, 300, 200)) is False)


for t in (t_num, t_bold, t_marks, t_fine_marks, t_xcell, t_below_table):
    try:
        t()
    except Exception as e:  # noqa: BLE001
        ok(t.__name__ + " chay", False, repr(e))
print(f"test_v1682_laneA: {PASS} pass, {FAIL} fail")
sys.exit(1 if FAIL else 0)
