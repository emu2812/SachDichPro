"""V168-NEXT-3 (1.6.8) - HAM THAT, khong mang. Chay: python tests/test_next3.py ; SD_SRC=<cay src168n1> -> phai FAIL.
Luat CHI TO VANG chu Lens trong ANH (che do Chi Lens), xet tren dong Lens (ocr_lens.lens_line_suspects + merge_pure):
 M1 ma cong thuc ('K ^ +', 'C l^ -', 'H_{2}*O', 'dot')   G  'a'/'y'/'u'/'g' don (Hy Lap) dong tieng Viet / cuoi dong
 R1 'THO'/'THo'/'TH' (TH0/TH1)                           R2 ion tran Na/K/H/Ca/Cl/Mg/Fe/'Cat'
Vi du lay tu du lieu PC that 04/12 (pc5/lensre/ocr_on.json): ck1 anh 76e8564c506e, 183834b524c2, f1021fbe5f1e, e0cd84b16c7e.
Chu KHONG bao gio doi; trang (picture=False) khong doi.
"""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)

from app import ocr_lens as OL  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300])


fn = getattr(OL, "lens_line_suspects", None)
check("N0 co ham lens_line_suspects", fn is not None)
if fn is not None:
    L1 = ["HHb", "K ^ +", "K ^ +", "KHCO3", "KCI", "C l^ -"]
    check("M1 ma cong thuc -> vang dung cho", fn(L1) == {1, 2, 5}, fn(L1))
    check("M1 'H_{2}*O', 'dot' -> vang", fn(["H_{2}*O", "và", "dot"]) == {0, 2}, fn(["H_{2}*O", "và", "dot"]))
    check("G 'Thụ thể a' (α) -> vang 'a'", fn(["Thụ", "thể", "a"]) == {2}, fn(["Thụ", "thể", "a"]))
    check("G 'factor a' cuoi dong -> vang", fn(["factor", "a"]) == {1})
    check("G 'a chain genes' (tieng Anh, giua dong) -> KHONG", fn(["a", "chain", "genes"]) == set())
    check("G '(B)', 'a.', 'B' nhan hinh -> KHONG", fn(["(B)", "a.", "B"]) == set(), fn(["(B)", "a.", "B"]))
    check("R1 'THo', 'THO', 'TH' -> vang", fn(["THo", "APC", "THO", "TH", "cell"]) == {0, 2, 3})
    check("R1 'THEO', 'TH1', 'TH2' -> KHONG", fn(["THEO", "TH1", "TH2"]) == set(), fn(["THEO", "TH1", "TH2"]))
    check("R2 'thải Na' (Na+) -> vang", fn(["thải", "Na"]) == {1})
    check("R2 'Na+', 'K+', 'NaCl', 'Nam' -> KHONG", fn(["Na+", "K+", "NaCl", "Nam"]) == set())
    no = ["Huyết", "tương", "IgG", "CD4+", "IL-2", "mg/kg", "10", "HIV", "PCR", "interferon", "gamma,", "TNF,", "β"]
    check("chu thuong / ma dung -> KHONG vang", fn(no) == set(), [no[i] for i in fn(no)])


def _res():
    return {"blocks": [{"text": "x", "bbox": (10, 10, 290, 30), "conf": 80,
                        "words": [{"text": "Thụ", "conf": 90}, {"text": "thể", "conf": 90}, {"text": "oe", "conf": 40},
                                  {"text": "K+", "conf": 30}]}], "text": "x"}

lines = [{"box": (10, 10, 290, 30), "words": [{"text": "Thụ", "box": (10, 10, 50, 30)},
                                               {"text": "thể", "box": (60, 10, 100, 30)},
                                               {"text": "a", "box": (110, 10, 125, 30)},
                                               {"text": "K ^ +", "box": (140, 10, 200, 30)}]}]
for pic in (True, False):
    res = _res()
    OL.merge_pure(res, [{"box": x["box"], "words": [dict(w) for w in x["words"]]} for x in lines],
                  page_size=(300, 100), picture=pic)
    words = [w["text"] for b in res["blocks"] for w in b.get("words") or []]
    check(f"merge_pure picture={pic}: chu giu DUNG Lens", words == ["Thụ", "thể", "a", "K ^ +"], words)
    check(f"merge_pure picture={pic}: khong con khoa tam lens_sym",
          not any("lens_sym" in w for b in res["blocks"] for w in b.get("words") or []))
    low = set(res.get("low_conf_words") or [])
    if pic:
        check("merge_pure anh: 'a' va 'K ^ +' vang", {"a", "K ^ +"} <= low, low)
        check("merge_pure anh: 'Thụ', 'thể' KHONG vang", not ({"Thụ", "thể"} & low), low)
    else:
        check("merge_pure trang (khong phai anh): luat moi KHONG ap", not ({"a"} & low), low)

bad = [n for n, ok in R if not ok]
print(f"\nPASSED {len(R) - len(bad)}/{len(R)}")
if bad:
    print("FAILED:", bad)
sys.exit(1 if bad else 0)
