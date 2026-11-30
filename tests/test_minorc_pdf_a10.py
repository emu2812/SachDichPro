"""MINORFIX-C A10: trang MUC LUC / Index / Bang viet tat - co chu ten muc.

Truoc day: moi dong muc luc duoc co rieng -> ten muc dai co con 7-8pt va KHONG DEU (fixture:
7.25..8.5pt / goc 11pt); ten muc chi duoc viet toi DAU CHAM DAN dau tien (phan cham la manh giu
goc); giai nghia bang viet tat chi mo toi mep chu xa nhat trang; muc luc 2 dong (sach user
b03_p009) co con 8pt/12pt.
Nay: 1 co chung cho danh sach 1 dong; ten muc duoc dung cho trong toi sat so trang (dau cham
ve lai toi so trang); giai nghia mo toi le phai doi xung; muc 2 dong dung du so dong goc.
Bat bien: MOI so muc / so trang / chu viet tat giu Y NGUYEN toa do, 0 chu chong nhau, 0 chu ra
ngoai trang, moi dong muc luc van co dau cham dan (>= 3) giua ten muc va so trang.
Phan PRIVATE (trang that b03_p009 cua user): private_golden/minorc_a10/b03_p009.pdf (khong co
trong repo public) - thieu thi BO QUA phan do (in ro).
Font Windows bat buoc (Linux ~/workspace/winfonts; Windows %WINDIR%\\Fonts) - thieu -> FAIL.
Chay: python tests/test_minorc_pdf_a10.py
"""
import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
if _iso_os.name == "nt":
    WIN = _iso_os.path.join(_iso_os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
else:
    WIN = _iso_os.environ.get("SD_WINFONTS") or _iso_os.path.expanduser("~/workspace/winfonts")
PRIV = _iso_os.environ.get("SD_PRIVATE_A10") or _iso_os.path.join(
    _iso_os.path.dirname(_iso_os.path.abspath(__file__)), "..", "private_golden", "minorc_a10", "b03_p009.pdf")
import _isolate  # noqa: E402, F401, I001

import hashlib
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz  # noqa: E402

from app import config  # noqa: E402
from app import pdf_translate as P  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASS = FAIL = 0


def check(name, cond, info=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[OK] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}  {info}")


def windows_env():
    for k in ("_DEJAVU", "_DEJAVU_B", "_DEJAVU_I", "_DEJAVU_BI", "_LIBER", "_LIBER_B", "_LIBER_I", "_LIBER_BI"):
        if hasattr(P, k):
            setattr(P, k, "")
    P._TIMES_SET = tuple(os.path.join(WIN, n) for n in ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"))
    P.ARIAL, P.ARIAL_BD, P.ARIAL_I, P.ARIAL_BI = (os.path.join(WIN, n) for n in
                                                  ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"))
    if hasattr(P, "_WIN_FALLBACKS"):
        P._WIN_FALLBACKS = tuple(t for t in P._WIN_FALLBACKS if t[0] and os.path.isfile(t[0]))


# ------------------------------------------------------------------ bo dich gia x1.3 (giu so, IN HOA)
SYL = ["nguyên", "thuốc", "bệnh", "nhân", "điều", "trị", "liều", "lượng", "máu", "huyết",
       "tương", "độ", "thải", "trừ", "phân", "bố", "thể", "tích", "chức", "năng"]
WORD = re.compile(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]+")


def _pseudo(w):
    if len(w) <= 2 or w.isupper() or any(c.isupper() for c in w[1:]):
        return w
    h = int(hashlib.md5(w.lower().encode()).hexdigest(), 16)
    out = []
    while len(" ".join(out)) < round(len(w) * 1.3):
        out.append(SYL[h % len(SYL)])
        h = h // len(SYL) or (len(out) * 7919 + len(w))
    s = " ".join(out)
    return s[0].upper() + s[1:] if w[0].isupper() else s


class Fake:
    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return WORD.sub(lambda m: _pseudo(m.group(0)), text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst)


# ------------------------------------------------------------------ fixture tu tao
TOC = [(0, "1", "Introduction to immunology", 1), (1, "1.1", "Cells of the immune system", 3),
       (1, "1.2", "Innate and adaptive immunity", 9), (0, "2", "Antigens and antibodies", 15),
       (1, "2.1", "Structure of immunoglobulins", 17), (1, "2.2", "Antigen recognition by receptors", 24),
       (0, "3", "The complement system", 31), (1, "3.1", "Classical pathway activation", 33),
       (1, "3.2", "Regulation of complement", 40), (0, "4", "Hypersensitivity reactions", 47)]
ABBR = [("ACE", "angiotensin converting enzyme in the kidney"), ("ADCC", "antibody dependent cellular cytotoxicity"),
        ("APC", "antigen presenting cell of the lymph node"), ("CRP", "C reactive protein measured in serum"),
        ("HLA", "human leukocyte antigen system"), ("MHC", "major histocompatibility complex molecules")]
INDEX = [("antibody", "12, 45"), ("antigen presentation", "33"), ("basophil", "8"), ("complement", "31, 40"),
         ("cytokines", "52, 77"), ("dendritic cell", "6"), ("eosinophil", "9"), ("histamine", "50")]


def build(path):
    doc = fitz.open()
    reg = os.path.join(WIN, "arial.ttf")
    F = dict(fontsize=11, fontname="AR", fontfile=reg)
    fo = fitz.Font(fontfile=reg)
    p = doc.new_page(width=595, height=842)  # 1: muc luc dau cham dan cung chuoi voi ten muc
    p.insert_text((60, 70), "Contents", fontsize=18, fontname="AR", fontfile=reg)
    for k, (lvl, num, title, pg) in enumerate(TOC):
        x = 60 + 20 * lvl
        head = f"{num} {title} "
        nd = int((520 - fo.text_length(str(pg), 11) - 6 - x - fo.text_length(head, 11)) / fo.text_length(".", 11))
        p.insert_text((x, 110 + 24 * k), head + "." * nd + " " + str(pg), **F)
    H = dict(fontsize=11, fontname="helv")  # nguon helv (Arial chen '-' thanh U+00AD khi trich)
    p = doc.new_page(width=595, height=842)  # 2: bang chu viet tat
    p.insert_text((60, 70), "Abbreviations", fontsize=18, fontname="helv")
    for k, (a, d) in enumerate(ABBR):
        p.insert_text((60, 110 + 24 * k), f"{a} - {d}", **H)
    p = doc.new_page(width=595, height=842)  # 3: index
    p.insert_text((60, 70), "Index", fontsize=18, fontname="helv")
    for k, (t, n) in enumerate(INDEX):
        p.insert_text((60, 110 + 22 * k), f"{t}, {n}", **H)
    doc.save(path)
    doc.close()


def _words(pg):
    return [w for w in pg.get_text("words") if w[4].strip()]


def _overlaps(words):
    bad = []
    for i, a in enumerate(words):
        for b in words[i + 1:]:
            ix = min(a[2], b[2]) - max(a[0], b[0])
            iy = min(a[3], b[3]) - max(a[1], b[1])
            if ix > 1.0 and iy > 0.35 * min(a[3] - a[1], b[3] - b[1]):
                bad.append((a[4], b[4]))
    return bad


def _line_sizes(pg, y_lo, y_hi, x_max=9e9):
    """Co chu cac span co CHU CAI (ban dich) cua tung dong (theo baseline) trong dai y."""
    rows = {}
    for b in pg.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                t = sp["text"]
                if sp["bbox"][1] < y_lo or sp["bbox"][3] > y_hi or sp["bbox"][0] > x_max:
                    continue
                if sum(c.isalpha() for c in t) >= 3:
                    rows.setdefault(round(sp["origin"][1]), []).append(round(sp["size"], 2))
    return {y: min(v) for y, v in rows.items()}


def _same_xy(src_pg, out_pg, pred):
    sw = [w for w in _words(src_pg) if pred(w[4])]
    ow = _words(out_pg)
    miss = [w[4] for w in sw if not any(o[4] == w[4] and abs(o[0] - w[0]) < 0.5 and abs(o[3] - w[3]) < 0.5 for o in ow)]
    return len(sw), miss


def t_fixture():
    tmp = tempfile.mkdtemp(prefix="minorc_a10_")
    src, out = os.path.join(tmp, "src.pdf"), os.path.join(tmp, "out.pdf")
    build(src)
    rep = P.translate_pdf_layout(src, out, Fake(), dict(config.DEFAULT_SETTINGS, src_lang="en", dst_lang="vi",
                                                         overwrite=True))
    S, O = fitz.open(src), fitz.open(out)  # noqa: E741
    # --- trang 1: muc luc dau cham dan
    sz = _line_sizes(O[0], 95, 400, x_max=480)
    vals = sorted(set(sz.values()))
    check(f"muc luc cham dan: {len(TOC)} ten muc deu duoc viet", len(sz) == len(TOC), sz)
    check(f"muc luc cham dan: MOT co chu chung cho moi ten muc (co: {vals})", len(vals) == 1, vals)
    check(f"muc luc cham dan: ten muc >= 90% co goc 11pt (min {min(vals) if vals else None})",
          vals and min(vals) >= 0.9 * 11, vals)
    n, miss = _same_xy(S[0], O[0], lambda t: bool(re.fullmatch(r"\d+", t)) and True)
    nums = [w for w in _words(S[0]) if re.fullmatch(r"\d{1,2}", w[4]) and w[0] > 450]
    check(f"muc luc cham dan: so trang giu Y NGUYEN toa do ({len(nums)})",
          not [w for w in nums if not any(o[4] == w[4] and abs(o[0] - w[0]) < 0.5 and abs(o[3] - w[3]) < 0.5
                                          for o in _words(O[0]))], miss[:5])
    secn = [w for w in _words(S[0]) if re.fullmatch(r"\d(\.\d)?", w[4]) and w[0] < 100]
    check(f"muc luc cham dan: so muc con du ({len(secn)}), cung dong, mep trai +-1pt",
          all(any(o[4] == w[4] and abs(o[0] - w[0]) < 1.0 and abs(o[3] - w[3]) < 1.0 for o in _words(O[0]))
              for w in secn), [w[4] for w in secn])
    ow = _words(O[0])
    lead_ok = []
    for w in nums:
        row = [o for o in ow if abs((o[1] + o[3]) / 2 - (w[1] + w[3]) / 2) < 4 and o[2] <= w[0] + 0.5]
        dots = [o for o in row if set(o[4]) <= {"."} and len(o[4]) >= 3]
        txt = [o for o in row if any(c.isalpha() for c in o[4])]
        lead_ok.append(bool(dots) and bool(txt) and min(d[0] for d in dots) >= max(t[2] for t in txt) - 0.5)
    check(f"muc luc cham dan: moi dong con dau cham dan (>=3) giua ten muc va so trang ({sum(lead_ok)}/{len(nums)})",
          lead_ok and all(lead_ok))
    ov = _overlaps(ow)
    check("muc luc cham dan: 0 chu chong nhau", not ov, ov[:5])
    # --- trang 2: bang viet tat
    sz2 = _line_sizes(O[1], 95, 400)
    v2 = sorted(set(sz2.values()))
    check(f"viet tat: MOT co chung cho giai nghia (co: {v2})", len(v2) == 1, v2)
    check(f"viet tat: giai nghia >= 90% co goc 11pt (min {min(v2) if v2 else None})", v2 and min(v2) >= 9.9, v2)
    n2, miss2 = _same_xy(S[1], O[1], lambda t: t in {a for a, _ in ABBR})
    check(f"viet tat: chu viet tat giu Y NGUYEN toa do ({n2 - len(miss2)}/{n2})", n2 == len(ABBR) and not miss2, miss2)
    ov2 = _overlaps(_words(O[1]))
    check("viet tat: 0 chu chong nhau", not ov2, ov2[:5])
    # --- trang 3: index
    sz3 = _line_sizes(O[2], 95, 400)
    v3 = sorted(set(sz3.values()))
    check(f"index: MOT co chung cho moi thuat ngu (co: {v3})", len(v3) == 1, v3)
    n3, miss3 = _same_xy(S[2], O[2], lambda t: bool(re.fullmatch(r"\d+,?", t)))
    check(f"index: so trang giu Y NGUYEN toa do ({n3 - len(miss3)}/{n3})", n3 > 0 and not miss3, miss3)
    ov3 = _overlaps(_words(O[2]))
    check("index: 0 chu chong nhau", not ov3, ov3[:5])
    for i in range(3):
        r = O[i].rect
        out_of = [w[4] for w in _words(O[i]) if w[0] < -0.5 or w[2] > r.x1 + 0.5 or w[3] > r.y1 + 0.5]
        check(f"trang {i + 1}: 0 chu ra ngoai trang", not out_of, out_of[:5])
    check("khong khoi nao bi giu goc vi khong vua / tran",
          not rep["failure_reasons"].get("khong_vua_khung") and not rep["failure_reasons"].get("tran_khung_sau_xuat"),
          dict(rep["failure_reasons"]))
    S.close()
    O.close()


def t_private():
    if not os.path.isfile(PRIV):
        print(f"[SKIP] trang that b03_p009 (private) khong co: {PRIV}")
        return
    tmp = tempfile.mkdtemp(prefix="minorc_a10p_")
    out = os.path.join(tmp, "out.pdf")
    rep = P.translate_pdf_layout(PRIV, out, Fake(), dict(config.DEFAULT_SETTINGS, src_lang="vi", dst_lang="en",
                                                          overwrite=True))
    S, O = fitz.open(PRIV), fitz.open(out)  # noqa: E741
    nums = [w for w in _words(S[0]) if re.fullmatch(r"\d{1,3}", w[4]) and w[0] > 420]
    ow = _words(O[0])
    moved = [w[4] for w in nums if not any(o[4] == w[4] and abs(o[0] - w[0]) < 1.0 and abs(o[3] - w[3]) < 1.0 for o in ow)]
    check(f"b03_p009: so trang cot phai dung cho ({len(nums) - len(moved)}/{len(nums)})", len(nums) >= 28 and not moved, moved)
    secn = [w for w in _words(S[0]) if re.fullmatch(r"\d{1,2}\.", w[4]) and w[0] < 80]
    lost = [w[4] for w in secn if not any(o[4] == w[4] and abs(o[0] - w[0]) < 1.0 and abs(o[3] - w[3]) < 1.0 for o in ow)]
    check(f"b03_p009: so muc '1.'..'14.' dung cho ({len(secn) - len(lost)}/{len(secn)})", len(secn) >= 14 and not lost, lost)
    # muc 1 dong dau trang (Loi gioi thieu .. 14. ...): MOT co chung (khong hoi quy - ban cu cung dat)
    sz = _line_sizes(O[0], 95, 395, x_max=420)
    vals = sorted(set(sz.values()))
    check(f"b03_p009 (khong hoi quy): muc 1 dong cung 1 co (co: {vals})", len(sz) >= 15 and len(vals) == 1, vals)
    ov = _overlaps(ow)
    check("b03_p009: 0 chu chong nhau", not ov, ov[:5])
    r = O[0].rect
    out_of = [w[4] for w in ow if w[0] < -0.5 or w[2] > r.x1 + 0.5 or w[3] > r.y1 + 0.5]
    check("b03_p009: 0 chu ra ngoai trang", not out_of, out_of[:5])
    check("b03_p009: khong khoi nao giu goc vi khong vua",
          not rep["failure_reasons"].get("khong_vua_khung"), dict(rep["failure_reasons"]))
    S.close()
    O.close()


def main():
    if not all(os.path.isfile(os.path.join(WIN, n)) for n in ("arial.ttf", "arialbd.ttf", "times.ttf")):
        check("co font Windows (arial/arialbd/times)", False, f"WIN={WIN}")
        print(f"PASSED {PASS}/{PASS + FAIL}")
        return 1
    windows_env()
    t_fixture()
    t_private()
    print(f"\nPASSED {PASS}/{PASS + FAIL}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
