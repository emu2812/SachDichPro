"""Nhom R3-B - hoi quy project (.sach) + tu vung (SQLite).

Chay:  python tests/test_apply_project_vocab.py   (khong can mang)
Moi check tra ve pass/fail; chay het in "PASSED x/y".

Luu y: file nay chua co trong danh sach test cua CI (workflow chi chay
cac file da co tu truoc) - can them vao job test cua
.github/workflows/build-windows.yml (xem bao cao R3-B).
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402  realfix C: cach ly HOME/du lieu/mang + UTF-8 (realpc D2/D3/D7)

_isolate.utf8_stdio()

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


from app import project as P  # noqa: E402
from app import vocab as V  # noqa: E402

TMP = tempfile.mkdtemp(prefix="r3b-project-vocab-")


def _write(name, content):
    path = os.path.join(TMP, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


# ------------------------------------------------------------------ project: load
def _expect_value_error(name, path):
    try:
        P.load_project(path)
        check(name, False, "load khong raise")
    except ValueError as e:
        check(name, True, str(e)[:80])
    except Exception as e:  # noqa
        check(name, False, f"raise sai loai: {type(e).__name__}: {e}")


_expect_value_error(
    "R3-B project: JSON khong phai dict -> ValueError (khong AttributeError)",
    _write("list.sach", "[1, 2, 3]"),
)
_expect_value_error(
    "R3-B project: JSON chuoi -> ValueError",
    _write("str.sach", '"hello"'),
)
_expect_value_error(
    "R3-B project: JSON null -> ValueError",
    _write("null.sach", "null"),
)
_expect_value_error(
    "R3-B project: pages khong phai list -> ValueError",
    _write("numpages.sach", json.dumps({"title": "T", "pages": "notalist"})),
)
_expect_value_error(
    "R3-B project: muc trang khong phai dict -> ValueError",
    _write("badpage.sach", json.dumps({"title": "T", "pages": ["oops", 5]})),
)
_expect_value_error(
    "R3-B project: current_page khong phai so -> ValueError",
    _write(
        "badcur.sach",
        json.dumps({"title": "T", "pages": [], "current_page": "abc"}),
    ),
)
_expect_value_error(
    "R3-B project: bookmarks khong phai list -> ValueError",
    _write("badbm.sach", json.dumps({"title": "T", "pages": [], "bookmarks": "x"})),
)
_expect_value_error(
    "R3-B project: format la -> ValueError",
    _write("badfmt.sach", json.dumps({"format": "khong-phai-sachdich", "pages": []})),
)

# Thieu field -> dien mac dinh, khong crash (tuong thich project cu).
d = P.load_project(_write("notitle.sach", json.dumps({"pages": []})))
check(
    "R3-B project: thieu field duoc dien mac dinh",
    d["title"] == ""
    and d["src_lang"] == "auto"
    and d["dst_lang"] == "vi"
    and d["specialty"] == "general"
    and d["current_page"] == 0
    and d["bookmarks"] == [],
    str(d),
)
d2 = P.load_project(
    _write("old.sach", json.dumps({"title": "Old", "src_lang": "en", "format": None}))
)
check(
    "R3-B project: project cu (format None) van mo duoc",
    d2["title"] == "Old" and d2["pages"] == [],
    str(d2),
)

# save_project: ghi atomic (tmp + replace), loi giua chung khong de
# lai file tam, khong pha file cu.
p_save = os.path.join(TMP, "s.sach")
P.save_project(p_save, P.new_project("T", "en", "vi"))
check("R3-B project: save atomic viet duoc file", os.path.exists(p_save))
try:
    P.save_project(p_save, {"title": object()})
    check("R3-B project: save du lieu khong JSON duoc -> raise", False)
except TypeError:
    check("R3-B project: save du lieu khong JSON duoc -> raise", True)
check(
    "R3-B project: save loi khong de lai file tam",
    [f for f in os.listdir(TMP) if "sachdich-" in f] == [],
    str([f for f in os.listdir(TMP) if "sachdich-" in f]),
)
check(
    "R3-B project: save loi giu nguyen file cu",
    P.load_project(p_save)["title"] == "T",
)
try:
    P.save_project(os.path.join(TMP, "no-dir", "x.sach"), P.new_project("T", "en", "vi"))
    check("R3-B project: save vao thu muc khong co -> raise", False)
except FileNotFoundError:
    check("R3-B project: save vao thu muc khong co -> raise", True)

# ------------------------------------------------------------------ vocab: add
v = V.VocabDB(os.path.join(TMP, "v.db"))
check("R3-B vocab: add tu thuong -> True", v.add("Hello", "Xin chao") is True)
check("R3-B vocab: add tu rong -> False", v.add("", "rong") is False)
check("R3-B vocab: add tu None -> False", v.add(None, "none") is False)
check("R3-B vocab: add tu chi khoang trang -> False", v.add("   ", "s") is False)
check(
    "R3-B vocab: khong co hang rong/NULL trong DB",
    all(r["word"] for r in v.list_all()),
    str(v.list_all()),
)
check("R3-B vocab: add ' Hello ' chuan hoa khoang trang", v.add(" Hello ", "spaced") is True)
check(
    "R3-B vocab: ' Hello ' gop vao 'Hello' (khong tao hang thua)",
    [r["word"] for r in v.list_all()] == ["Hello"],
    str(v.list_all()),
)
check(
    "R3-B vocab: chu hoa/thuong giu rieng (Apple != apple)",
    v.add("hello", "xin chao") is True and len(v.list_all()) == 2,
    str(v.list_all()),
)
v.delete("khong-co", "en", "vi")
check("R3-B vocab: delete tu khong co khong raise", True)
v.mark_reviewed("khong-co", "en", "vi")
check("R3-B vocab: mark_reviewed tu khong co khong raise", True)
check(
    "R3-B vocab: delete dung cap ngon ngu",
    (v.delete("Hello", "en", "vi"), len(v.list_all()) == 1)[1],
    str(v.list_all()),
)

# DB hong -> cach ly + tao moi, app van chay (khong raise nhu truoc).
cpath = os.path.join(TMP, "corrupt.db")
with open(cpath, "w", encoding="utf-8") as f:
    f.write("this is not a sqlite database" * 10)
try:
    vc = V.VocabDB(cpath)
    check(
        "R3-B vocab: DB hong init khong raise",
        vc.corrupt_backup is not None and os.path.exists(vc.corrupt_backup),
        f"backup={vc.corrupt_backup}",
    )
    check(
        "R3-B vocab: DB hong duoc cach ly xong dung duoc tiep",
        vc.add("sau-hong", "nghia") is True and len(vc.list_all()) == 1,
        str(vc.list_all()),
    )
except Exception as e:  # noqa
    check("R3-B vocab: DB hong init khong raise", False, f"{type(e).__name__}: {e}")
    check("R3-B vocab: DB hong duoc cach ly xong dung duoc tiep", False)

# Duong dan khong ghi duoc -> DB trong bo nho, app van chay.
try:
    vm = V.VocabDB(os.path.join(TMP, "afile", "v.db"))
    check(
        "R3-B vocab: duong dan khong ghi duoc init khong raise (in-memory)",
        vm.in_memory is True,
    )
    check(
        "R3-B vocab: in-memory van them/doc duoc trong phien",
        vm.add("tam", "nghia") is True and len(vm.list_all()) == 1,
        str(vm.list_all()),
    )
except Exception as e:  # noqa
    check("R3-B vocab: duong dan khong ghi duoc init khong raise", False, f"{type(e).__name__}: {e}")
    check("R3-B vocab: in-memory van them/doc duoc trong phien", False)

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
    sys.exit(1)
