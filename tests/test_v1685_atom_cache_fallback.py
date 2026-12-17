"""Loi that 17/12: xuat phan da dich Roitt trang 1-144 giu nguyen ca
doan tieng Anh + vang (686 doan) du ban dich da luu. Goc: pha dich luu
doan thuong ("4 x 1011"), pha ghi bien chi so tren thanh placeholder
__SDF0__ -> khoa cache lech. Fix: thu ban thuong tu cache (0 Google)
roi gan placeholder tro lai.
Kiem tren PC, translator gia, khong mang.
"""
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


from app.pdf_translate import _plain_cache_fallback_ph, _atom_variant_groups  # noqa: E402


class FakeTr:
    def __init__(self, cache):
        self.cache = cache
        self.calls = []
        self.in_cache_only = 0

    @contextmanager
    def cache_only(self):
        self.in_cache_only += 1
        yield self
        self.in_cache_only -= 1

    def translate_paragraph(self, para, src, dst, glossary=None, specialty="general"):
        self.calls.append(para)
        return self.cache.get(para, para)  # miss -> giu goc (cache-only)


PLAIN = ("Make no mistake, this is a large-scale operation with the average "
         "human requiring the production of almost 4 × 1011 leukocytes "
         "(400 billion) per day.")
TRANS = ("Đừng nhầm lẫn, đây là một hoạt động quy mô lớn với người trung "
         "bình cần sản xuất gần 4 × 1011 bạch cầu (400 tỷ) mỗi ngày.")
ATOMS = [{"text": "10", "parts": [("10", False, False, 1.0, 0.0),
                                  ("11", False, False, 0.58, -0.33)]}]

tr = FakeTr({PLAIN: TRANS})
rep = {}
out = _plain_cache_fallback_ph(tr, PLAIN, _atom_variant_groups(ATOMS),
                               "auto", "vi", {}, "medical", rep, "Trang 36")
check("gan placeholder vao ban dich da luu",
      out is not None and "__SDF0__" in out and "1011" not in out, repr(out))
check("giu nguyen phan con lai cua ban dich",
      out is not None and out.replace("__SDF0__", "1011") == TRANS)
check("chi tra cache, khong gui dang placeholder",
      tr.calls == [PLAIN], repr(tr.calls))
check("dem report", rep.get("plain_cache_fallback") == 1)

# Cache khong co ban thuong -> None, duong cu xu ly (khong bia ban dich)
tr2 = FakeTr({})
out2 = _plain_cache_fallback_ph(tr2, PLAIN, _atom_variant_groups(ATOMS),
                                "auto", "vi", {}, "medical", {}, "Trang 36")
check("cache miss -> None", out2 is None)

# Ban dich khong chua atom -> None (khong gan bua)
tr3 = FakeTr({PLAIN: "Ban dich khong co so mu nao ca."})
out3 = _plain_cache_fallback_ph(tr3, PLAIN, _atom_variant_groups(ATOMS),
                                "auto", "vi", {}, "medical", {}, "Trang 36")
check("khong tim thay atom trong ban dich -> None", out3 is None)

# Cong thuc: variant don
FPLAIN = "The dose is 500 mg/m2 daily for adults."
FTRANS = "Liều là 500 mg/m2 mỗi ngày cho người lớn."
tr4 = FakeTr({FPLAIN: FTRANS})
out4 = _plain_cache_fallback_ph(tr4, FPLAIN, [["mg/m2"]],
                                "auto", "vi", {}, "medical", {}, "Trang 1")
check("cong thuc gan placeholder",
      out4 == "Liều là 500 __SDF0__ mỗi ngày cho người lớn.", repr(out4))

# 1.6.8.6 C (Roitt trang 46): cong thuc Hy Lap trong ban dich da luu
# lech khoang trang/gach ("IL-1 β" thay "IL-1β") -> van gan placeholder,
# khong giu nguyen ca doan tieng Anh.
GPLAIN = "Activation leads to processing of the IL-1β precursor into the mature cytokine."
GTRANS = "Hoạt hóa dẫn tới xử lý tiền chất IL-1 β thành cytokine trưởng thành."
tr5 = FakeTr({GPLAIN: GTRANS})
out5 = _plain_cache_fallback_ph(tr5, GPLAIN, [["IL-1β"]],
                                "auto", "vi", {}, "medical", {}, "Trang 46")
check("cong thuc Hy Lap lech khoang trang gan placeholder",
      out5 is not None and "__SDF0__" in out5 and "IL-1" not in out5,
      repr(out5))
# Bien the khac so thi khong gan bua
tr6 = FakeTr({GPLAIN: "Hoạt hóa dẫn tới xử lý tiền chất IL-2 β thành cytokine."})
out6 = _plain_cache_fallback_ph(tr6, GPLAIN, [["IL-1β"]],
                                "auto", "vi", {}, "medical", {}, "Trang 46")
check("cong thuc khac so -> None", out6 is None)

print(f"\n{len(passed)}/{len(passed) + len(failed)} PASS")
sys.exit(1 if failed else 0)
