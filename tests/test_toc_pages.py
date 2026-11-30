"""FIXS-4: trang Muc luc / Index / Bang chu viet tat DUOC DICH nhu trang thuong
(luat user 2026-11-28 21:46-21:57: chi giu goc dung cho loi), so trang / so muc /
dau cham dan / chu viet tat GIU NGUYEN DUNG VI TRI; trang Tai lieu tham khao GIU
GOC ca trang (dich trich dan lam sai ten tac gia/ten bai/tap chi) + bao ro ly do.

Chay: python tests/test_toc_pages.py  (goi translate_pdf_layout THAT, bo dich gia
dai x1.3 - khong mang).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import hashlib  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz  # noqa: E402

from app import handoff as H  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

passed, failed = [], []


def check(name, cond, info=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name + ("" if cond else f"  {str(info)[:500]}"))


# ------------------------------------------------------------------ bo dich gia x1.3
SYL = ["nguyên", "thuốc", "bệnh", "nhân", "điều", "trị", "liều", "lượng", "máu", "huyết",
       "tương", "độ", "thải", "trừ", "phân", "bố", "thể", "tích", "chức", "năng"]
WORD = re.compile(r"[A-Za-z]+")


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
    calls = []

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        Fake.calls.append(text)
        return WORD.sub(lambda m: _pseudo(m.group(0)), text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


# ------------------------------------------------------------------ fixture tu tao
TOC = [(0, "1", "Introduction to immunology", 1), (1, "1.1", "Cells of the immune system", 3),
       (1, "1.2", "Innate and adaptive immunity", 9), (0, "2", "Antigens and antibodies", 15),
       (1, "2.1", "Structure of immunoglobulins", 17), (1, "2.2", "Antigen recognition by receptors", 24),
       (0, "3", "The complement system", 31), (1, "3.1", "Classical pathway activation", 33),
       (1, "3.2", "Regulation of complement", 40), (0, "4", "Hypersensitivity reactions", 47),
       (1, "4.1", "Type I immediate hypersensitivity", 49), (1, "4.2", "Delayed type hypersensitivity", 58)]
INDEX = [("antibody", "12, 45"), ("antigen presentation", "33"), ("basophil", "8"),
         ("complement", "31, 40"), ("cytokines", "52, 77"), ("dendritic cell", "6"),
         ("eosinophil", "9"), ("histamine", "50"), ("interferon", "61"),
         ("lymphocyte", "4, 18"), ("macrophage", "5"), ("neutrophil", "7")]
ABBR = [("ACE", "angiotensin converting enzyme in the kidney"),
        ("ADCC", "antibody dependent cellular cytotoxicity"),
        ("APC", "antigen presenting cell of the lymph node"),
        ("CRP", "C reactive protein measured in serum"),
        ("HLA", "human leukocyte antigen system"),
        ("IgE", "immunoglobulin E bound to mast cells"),
        ("MHC", "major histocompatibility complex molecules"),
        ("TNF", "tumour necrosis factor released by macrophages")]
REFS = ["[1] Nguyen A, Tran B. Basic Immunology. 6th ed. London: Example Press; 2001. pp. 45-60.",
        "[2] Smith J, Lee K. Clinical Immunology Handbook. ISBN 978-0-00-000000-2",
        "[3] Janeway CA. How the immune system works. Nature. 2001;412:1-4. doi:10.1038/35085000",
        "[4] Abbas AK. Cellular and Molecular Immunology. Vol. 8, pp. 101-120."]
F = dict(fontsize=11, fontname="helv")


def build(path):
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)  # 1: muc luc 2 cap, dau cham dan cung dong
    p.insert_text((60, 70), "Contents", fontsize=18, fontname="helv")
    for k, (lvl, num, title, pg) in enumerate(TOC):
        x = 60 + 20 * lvl
        head = f"{num} {title} "
        nd = int((520 - fitz.get_text_length(str(pg), **F) - 6 - x - fitz.get_text_length(head, **F))
                 / fitz.get_text_length(".", **F))
        p.insert_text((x, 110 + 24 * k), head + "." * nd + " " + str(pg), **F)
    p = doc.new_page(width=595, height=842)  # 2: muc luc so trang canh phai (span rieng)
    p.insert_text((60, 70), "Contents", fontsize=18, fontname="helv")
    for k, (lvl, num, title, pg) in enumerate(TOC):
        p.insert_text((60 + 20 * lvl, 110 + 24 * k), f"{num}  {title}", **F)
        p.insert_text((530 - fitz.get_text_length(str(pg), **F), 110 + 24 * k), str(pg), **F)
    p = doc.new_page(width=595, height=842)  # 3: index
    p.insert_text((60, 70), "Index", fontsize=18, fontname="helv")
    for k, (t, n) in enumerate(INDEX):
        p.insert_text((60, 110 + 22 * k), f"{t}, {n}", **F)
    p = doc.new_page(width=595, height=842)  # 4: bang chu viet tat
    p.insert_text((60, 70), "Abbreviations", fontsize=18, fontname="helv")
    for k, (a, d) in enumerate(ABBR):
        p.insert_text((60, 110 + 24 * k), f"{a} - {d}", **F)
    p = doc.new_page(width=595, height=842)  # 5: tai lieu tham khao
    p.insert_text((60, 70), "References", fontsize=18, fontname="helv")
    for k, r in enumerate(REFS):
        p.insert_text((60, 110 + 22 * k), r, fontsize=9, fontname="helv")
    doc.save(path)
    doc.close()
    return path


NUM = re.compile(r"^\d+(\.\d+)*[.,]?$")


def _same_pos(w, words, txt=None):
    t = (txt or w[4]).rstrip(".,")
    return any(x[4].rstrip(".,") == t and abs(x[0] - w[0]) < 0.6 and abs(x[3] - w[3]) < 0.6 for x in words)


def _overlaps(words):
    bad = []
    rs = [(fitz.Rect(w[:4]), w[4]) for w in words]
    for i in range(len(rs)):
        for j in range(i + 1, len(rs)):
            a, b = rs[i][0], rs[j][0]
            inter = a & b
            if not inter.is_empty and inter.get_area() > 0.15 * min(a.get_area(), b.get_area()):
                bad.append((rs[i][1], rs[j][1]))
    return bad


tmp = tempfile.mkdtemp(prefix="toc_pages_")
try:
    src = build(os.path.join(tmp, "toc.pdf"))
    dst = os.path.join(tmp, "toc-vi.pdf")
    rep = translate_pdf_layout(src, dst, Fake(), {"src_lang": "en", "dst_lang": "vi", "specialty": "medical",
                                                  "glossary": {}, "ocr_dpi": 200})
    S, OUT = fitz.open(src), fitz.open(dst)
    names = {0: "muc luc dau cham", 1: "muc luc so canh phai", 2: "index", 3: "viet tat"}
    pc = rep.get("page_coverage") or {}
    for i, nm in names.items():
        sw, ow = S[i].get_text("words"), OUT[i].get_text("words")
        nums = [w for w in sw if NUM.match(w[4])]
        if nums:
            # so trang / so Index: KHONG xoa, KHONG viet lai -> dung y toa do goc.
            # so muc dau dong (1.1) cung chuoi voi ten muc co the duoc viet lai cung ten muc
            # (MuPDF lech chu khi xoa giua chuoi) -> phai con, cung dong, cung le trai +-1pt.
            def _ok(w):
                if _same_pos(w, ow):
                    return True
                return w[0] < 150 and any(x[4].rstrip(".,") == w[4].rstrip(".,") and abs(x[0] - w[0]) < 1.0
                                          and x[1] < w[3] and x[3] > w[1] for x in ow)
            kept = [w for w in nums if _ok(w)]
            exact = [w for w in nums if w[0] > 300 and _same_pos(w, ow)]
            check(f"{nm}: moi so (so muc + so trang) con nguyen dung cho ({len(kept)}/{len(nums)})",
                  len(kept) == len(nums), [w[4] for w in nums if w not in kept])
            check(f"{nm}: so trang cot phai giu Y NGUYEN toa do ({len(exact)}/{sum(1 for w in nums if w[0] > 300)})",
                  len(exact) == sum(1 for w in nums if w[0] > 300))
        eng = [w[4] for w in sw if WORD.fullmatch(w[4]) and len(w[4]) >= 3 and w[4].islower()]
        left = [w for w in eng if any(x[4] == w for x in ow)]
        check(f"{nm}: chu duoc dich (con {len(left)}/{len(eng)} tu tieng Anh thuong)", eng and not left, left[:10])
        ov = _overlaps(ow)
        check(f"{nm}: 0 chu chong nhau", not ov, ov[:5])
        r = OUT[i].rect
        out_of = [w[4] for w in ow if w[0] < r.x0 - 0.5 or w[2] > r.x1 + 0.5 or w[3] > r.y1 + 0.5]
        check(f"{nm}: 0 chu tran ra ngoai trang", not out_of, out_of[:5])
        c = pc.get(i + 1) or {}
        check(f"{nm}: khong bi giu ca trang", not c.get("whole_page_kept") and c.get("translated", 0) > 0, c)
    # dau cham dan con nguyen (muc luc kieu 1)
    dots_s = sum(w[4].count(".") for w in S[0].get_text("words") if set(w[4]) <= {"."})
    dots_o = sum(w[4].count(".") for w in OUT[0].get_text("words") if set(w[4]) <= {"."})
    # MINORFIX-C A10 (30/11): the exact dot count is no longer required.
    # Translated titles now use the free space up to the leader (one common
    # size per TOC block), so the leader is redrawn shorter/longer. The
    # user-visible requirement is: every leader line keeps a dot leader
    # (>=3 dots between title and page number) and the page number stays
    # at exactly its original position.
    def _leader_lines(pg):
        ws = pg.get_text("words")
        rows = {}
        for w in ws:
            rows.setdefault((w[5], w[6]), []).append(w)
        return ws, rows
    sws, srows = _leader_lines(S[0])
    ows, _ = _leader_lines(OUT[0])
    _pn = []
    for row in srows.values():
        row = sorted(row, key=lambda w: w[0])
        if len(row) >= 2 and row[-1][4].isdigit() and set(row[-2][4]) <= {"."}:
            _pn.append(row[-1])
    _ok = 0
    for pn in _pn:
        same = [w for w in ows if w[4] == pn[4] and abs(w[0] - pn[0]) < 0.6 and abs(w[1] - pn[1]) < 0.6]
        cy = (pn[1] + pn[3]) / 2
        dots = sum(w[4].count(".") for w in ows if set(w[4]) <= {"."} and w[2] <= pn[0] + 0.5
                   and w[1] - 1 <= cy <= w[3] + 1)
        _ok += bool(same) and dots >= 3
    check(f"muc luc: dau cham dan con, so trang dung cho ({_ok}/{len(_pn)}; cham {dots_o}/{dots_s})",
          dots_s > 0 and len(_pn) > 0 and _ok == len(_pn))
    # chu viet tat IN HOA giu nguyen dung cho
    sw3, ow3 = S[3].get_text("words"), OUT[3].get_text("words")
    ab = [w for w in sw3 if w[4] in {a for a, _ in ABBR}]
    check(f"viet tat: {len(ab)}/8 chu viet tat giu nguyen dung vi tri",
          len(ab) == 8 and all(_same_pos(w, ow3) for w in ab), [w[4] for w in ab if not _same_pos(w, ow3)])
    check("viet tat: chu viet tat KHONG gui di dich (giu goc)", not any(t.strip() in {a for a, _ in ABBR}
                                                                        for t in Fake.calls))
    # References giu goc ca trang + bao ro
    check("references: giu nguyen ca trang (chu y het goc)",
          S[4].get_text("words") and [w[4] for w in S[4].get_text("words")] == [w[4] for w in OUT[4].get_text("words")])
    check("references: bao cao preserved_pages chi co trang 5",
          rep.get("preserved_pages") == [(5, "references")], rep.get("preserved_pages"))
    wref = [w for w in rep.get("warnings", []) if w.startswith("Trang 5:") and "references" in w]
    check("references: co canh bao trang 5", len(wref) == 1, rep.get("warnings"))
    if wref:
        vi, en, fr = W.for_user(wref[0], "vi"), W.for_user(wref[0], "en"), W.for_user(wref[0], "fr")
        check("references: vi noi ro ly do (tac gia/ten bai)", "tài liệu tham khảo" in vi and "tác giả" in vi, vi)
        check("references: en noi ro ly do", "references" in en and "author" in en, en)
        check("references: fr noi ro ly do", "références" in fr and "auteur" in fr, fr)
    S.close()
    OUT.close()
    # handoff: cung quy tac (muc luc pending, references skipped, so/viet tat skipped)
    segs = H.extract_segments(src)
    by = {p: [s for s in segs if s["page"] == p] for p in range(1, 6)}
    check("handoff: muc luc/index/viet tat co doan pending (duoc dich)",
          all(any(s["status"] == "pending" for s in by[p]) for p in (1, 2, 3, 4)))
    check("handoff: references -> toan bo skipped", by[5] and all(s["status"] == "skipped" for s in by[5]))
    check("handoff: so trang / chu viet tat -> skipped (dst = src)",
          any(s["status"] == "skipped" and s["src"].split()[0] == "ACE" and s["dst"] == s["src"] for s in by[4])
          and not any(s["status"] == "pending" and re.search(r"\.{3,}", s["src"]) for s in by[1]))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
