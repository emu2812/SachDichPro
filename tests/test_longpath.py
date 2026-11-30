"""HARDEN G4 (v1.6.7): duong dan DAI (> 260 ky tu, OneDrive / thu muc sau /
ten sach dai). Chay:  python tests/test_longpath.py  ->  "PASSED n/m"

Linux: duong dan 300+ ky tu co dau doc/ghi/xuat THAT (ext4: 255 byte/thanh
phan). Logic Windows (MAX_PATH 260, tien to \\\\?\\, registry) mo phong bang
ntpath. Ban that tren Windows = buoc [W] (wintest harden_w.py).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import pymupdf as fitz  # noqa: E402

from app import config  # noqa: E402
from app import longpath as LP  # noqa: E402
from app import pdf_password as PW  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

PASSED = 0
TOTAL = 0
FAILS = []
VI = "ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ"


def check(name, cond, detail=""):
    global PASSED, TOTAL
    TOTAL += 1
    if cond:
        PASSED += 1
        print("ok  ", name)
    else:
        FAILS.append(name)
        print("FAIL", name, str(detail)[:300])


class FakeTranslator:
    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return "[VI] " + text

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_text(text, src, dst, glossary, specialty)


OPTS = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}

# ------------------------------------------------------------ A. logic thuan
print("== A. rut ten / tien to / quyet dinh (mo phong Windows bang ntpath) ==")
long_name = "Giáo trình Nội khoa Tim mạch học lâm sàng tập " * 6 + "-vi.pdf"
n1 = LP.short_name(long_name, 120)
check("A1 ten rut <= 120 UTF-16", LP.u16len(n1) <= 120, LP.u16len(n1))
check("A2 giu duoi -vi.pdf", n1.endswith("-vi.pdf"), n1)
check("A3 co hash ~xxxxxx", "~" in n1 and len(n1.split("~")[1]) == len("xxxxxx-vi.pdf"), n1)
check("A4 tat dinh (cung ten -> cung ket qua)", LP.short_name(long_name, 120) == n1)
n2 = LP.short_name(long_name.replace("tập", "tâp"), 120)
check("A5 2 ten dai khac nhau -> khong trung", n1 != n2, (n1, n2))
check("A6 giu -vi-dual.pdf", LP.short_name("Sach " * 60 + "-vi-dual.pdf", 80).endswith("-vi-dual.pdf"))
check("A7 ten ngan giu nguyen", LP.short_name("Sach-vi.pdf", 120) == "Sach-vi.pdf")
win_dir = "C:\\Users\\Ngọc\\OneDrive - Bệnh viện Đa khoa\\Tài liệu\\" + "Thư mục sâu\\" * 12
win_dst = win_dir + "translated\\" + long_name
out, info = LP.fit_output_path(win_dst, windows=True, fallback_dir="C:\\Users\\Ngọc\\AppData\\Local\\SachDichPro\\exports")
check("A8 Windows: duong dan > 240 -> doi", info is not None and LP.u16len(out) <= LP.OUTPUT_LIMIT, (LP.u16len(out), info))
check("A9 Windows: tmp + dual + enc van <= 259",
      LP.u16len(out) + len("-dual") + len(".enc.tmp") + 1 <= 259, LP.u16len(out))
deep = "C:\\" + "Thư mục rất sâu của bệnh viện\\" * 9
out2, info2 = LP.fit_output_path(deep + "Sach-vi.pdf", windows=True, fallback_dir="C:\\SD\\exports")
check("A10 thu muc qua dai -> chuyen sang exports", info2 and info2["reason"] == "dir"
      and out2.startswith("C:\\SD\\exports\\"), (out2, info2))
out3, info3 = LP.fit_output_path("C:\\Sach\\Sach-vi.pdf", windows=True)
check("A11 duong dan ngan -> khong doi", info3 is None and out3 == "C:\\Sach\\Sach-vi.pdf")
ex = LP.extended("C:\\" + "a" * 300 + "\\b.pdf", windows=True)
check("A12 tien to \\\\?\\ cho duong dan dai", ex.startswith("\\\\?\\C:\\"), ex[:20])
exu = LP.extended("\\\\server\\share\\" + "a" * 300 + ".pdf", windows=True)
check("A13 UNC -> \\\\?\\UNC\\", exu.startswith("\\\\?\\UNC\\server\\share\\"), exu[:30])
check("A14 ngan -> khong tien to", LP.extended("C:\\a.pdf", windows=True) == "C:\\a.pdf")
check("A15 da co tien to -> giu", LP.extended("\\\\?\\C:\\" + "a" * 300, windows=True).count("\\\\?\\") == 1)
check("A16 would_fail: Windows 300 ky tu + registry TAT", LP.would_fail("C:\\" + "a\\" * 150, windows=True, enabled=False))
check("A17 would_fail: Windows 300 ky tu + registry BAT -> khong",
      not LP.would_fail("C:\\" + "a\\" * 150, windows=True, enabled=True))
check("A18 would_fail: thanh phan > 255 (moi he)", LP.would_fail("C:\\" + "b" * 256, windows=True, enabled=True))
if os.name == "nt":
    # Windows: doc registry that, doc lap voi app, so sanh (True/False, khong None).
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as _k:
            _reg = bool(winreg.QueryValueEx(_k, "LongPathsEnabled")[0])
    except OSError:
        _reg = False
    check("A19 long_paths_enabled() tren Windows = gia tri registry LongPathsEnabled (bool)",
          LP.long_paths_enabled() is _reg, f"app={LP.long_paths_enabled()!r} reg={_reg!r}")
else:
    check("A19 long_paths_enabled() tren Linux = None (khong doc registry)", LP.long_paths_enabled() is None)
check("A20 cat dung bien ky tu (khong vo chu co dau)",
      all(ch.isprintable() for ch in LP.short_name("Điều trị ư" * 40 + "-vi.pdf", 50)))

# ------------------------------------------------ B. that tren dia (Linux) 300+ ky tu
print("== B. doc/ghi/xuat THAT voi duong dan 300+ ky tu co dau ==")
base = os.path.join(_isolate.ROOT, "OneDrive - Bệnh viện Đa khoa Trung ương")
d = base
for i in range(4):
    d = os.path.join(d, f"Tài liệu chuyên khoa Nội tim mạch lâm sàng — phần {i + 1} (bản sửa đổi)")
os.makedirs(d, exist_ok=True)
src = os.path.join(d, "Giáo trình Nội khoa Tim mạch học lâm sàng – Tập 1 – Chẩn đoán và điều trị suy tim.pdf")
doc = fitz.open()
p = doc.new_page()
p.insert_text((72, 100), "Heart failure with reduced ejection fraction.", fontsize=12)
doc.save(src)
doc.close()
print("   do dai nguon:", LP.u16len(src), "ky tu")
check("B1 nguon >= 300 ky tu co dau", LP.u16len(src) >= 300 and any(c in src for c in VI), LP.u16len(src))
rep = translate_pdf_layout(src, None, FakeTranslator(), OPTS)
outp = rep.get("output_path")
check("B2 dich xong", rep["translated_blocks"] >= 1, rep["translated_blocks"])
check("B3 output_path trong bao cao + file co that", bool(outp) and os.path.isfile(outp), outp)
check("B4 duong dan ban dich <= 240", outp and LP.u16len(outp) <= LP.OUTPUT_LIMIT, LP.u16len(outp or ""))
check("B5 ban dich doc duoc, co chu da dich", outp and "[VI]" in fitz.open(outp)[0].get_text())
note = [w for w in rep["warnings"] if "Đường dẫn" in w or "Thư mục" in w]
check("B6 bao user (co dau) ten moi / thu muc moi", bool(note), rep["warnings"])
for lg in ("en", "fr"):
    o = W.for_user(note[0], lg) if note else ""
    # Ten file / thu muc la DU LIEU cua user (co dau la dung) -> bo ra truoc khi
    # kiem cau khuon en/fr con tieng Viet hay khong.
    o_tpl = o.replace(os.path.basename(outp or "\0"), "").replace(os.path.dirname(outp or "\0"), "")
    check(f"B7 cau {lg} dich duoc", o and o != note[0]
          and not any(c in o_tpl for c in "ạảấầậắằặẹẻếềệịọỏốồộớờợụủứừựđĐ"), o)
check("B8 thu muc ban dich mo duoc (isdir) - nut 'Mo thu muc'", outp and os.path.isdir(os.path.dirname(outp)))
check("B9 khong rac .tmp", not [f for f in os.listdir(os.path.dirname(outp)) if f.endswith(".tmp")])
rep2 = translate_pdf_layout(src, None, FakeTranslator(), OPTS)
check("B10 lan 2: cung ten rut (tat dinh) -> bo qua file da co, khong tao ban thu 2",
      rep2.get("output_path") == outp and rep2.get("status") == "skipped", (rep2.get("output_path"), rep2.get("status")))
# Ten file > 255 BYTE (ext4 tu choi) -> rut ten
src2 = os.path.join(base, "Sách " + "Điều trị nội khoa " * 12 + ".pdf")
src2 = src2 if len(os.path.basename(src2).encode()) < 255 else os.path.join(base, ("Sách y " * 30)[:120] + ".pdf")
doc = fitz.open()
doc.new_page().insert_text((72, 100), "Lung cancer staging.", fontsize=12)
doc.save(src2)
doc.close()
dst_long = os.path.join(base, "translated", "Bản dịch " + "Điều trị nội khoa " * 14 + "-vi.pdf")
check("B11 ten dich dai > 255 byte", len(os.path.basename(dst_long).encode()) > 255)
rep3 = translate_pdf_layout(src2, dst_long, FakeTranslator(), OPTS)
o3 = rep3.get("output_path")
check("B12 ten > 255 byte -> rut ten, ghi duoc", o3 and os.path.isfile(o3) and o3 != dst_long, o3)
# Ban song ngu + duong dan dai
rep4 = translate_pdf_layout(src, os.path.join(d, "translated", "khac-" + "x" * 200 + "-vi.pdf"), FakeTranslator(),
                            dict(OPTS, bilingual=True))
bil = (rep4.get("bilingual") or {}).get("path")
check("B13 ban song ngu cua duong dan dai cung ghi duoc", bil and os.path.isfile(bil), rep4.get("bilingual"))

# ------------------------------------------------ C. thu muc nguon qua sau -> exports
print("== C. thu muc nguon qua sau -> ban dich vao exports ==")
dd = base
while LP.u16len(dd) < 330:
    dd = os.path.join(dd, "Thư mục lồng nhau rất sâu của khoa Hồi sức tích cực")
os.makedirs(dd, exist_ok=True)
src3 = os.path.join(dd, "Sach.pdf")
doc = fitz.open()
doc.new_page().insert_text((72, 100), "Sepsis bundle.", fontsize=12)
doc.save(src3)
doc.close()
rep5 = translate_pdf_layout(src3, None, FakeTranslator(), OPTS)
o5 = rep5.get("output_path") or ""
check("C1 ban dich vao thu muc exports (ngan)", o5.startswith(config.EXPORTS_DIR) and os.path.isfile(o5), o5)
check("C2 bao user thu muc moi", any("thư mục ngắn hơn" in w for w in rep5["warnings"]), rep5["warnings"])

# ------------------------------------------------ D. hook mo file nguon dai (Windows)
print("== D. mo file nguon dai qua tien to (quyet dinh) ==")
_orig_win = LP.IS_WIN
LP.IS_WIN = True
try:
    _orig_lp = LP.long_paths_enabled
    LP.long_paths_enabled = lambda: False
    got = PW._long("C:\\" + "a\\" * 150 + "x.pdf")
    check("D1 Windows + registry tat -> mo bang \\\\?\\", got.startswith("\\\\?\\"), got[:12])
    LP.long_paths_enabled = lambda: True
    got = PW._long("C:\\" + "a\\" * 150 + "x.pdf")
    check("D2 registry bat -> giu nguyen", not got.startswith("\\\\?\\"))
finally:
    LP.IS_WIN = _orig_win
    LP.long_paths_enabled = _orig_lp

# ------------------------------------------------ E. manifest exe
print("== E. manifest exe co longPathAware ==")
try:
    from PyInstaller.utils.win32 import winmanifest

    xml = winmanifest.create_application_manifest(None, False, False)
    xml = xml.decode() if isinstance(xml, bytes) else xml
    check("E1 manifest PyInstaller (ban ghim) co longPathAware=true", "<longPathAware" in xml and ">true<" in xml, xml[:200])
except Exception as e:  # noqa: BLE001
    check("E1 manifest PyInstaller (ban ghim) co longPathAware=true", False, e)
spec = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "SachDichPro.spec"), encoding="utf-8").read()
check("E2 spec KHONG tat manifest (khong co manifest=/embed_manifest=False rieng)",
      "embed_manifest=False" not in spec, "embed_manifest")

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    sys.exit(1)
