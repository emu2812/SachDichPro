"""CHAPEL FIX 1.6.8.4 (loi that 15/12, sach Chapel 387 trang):

1) E-IMAGE-COUNT gia: trang goc liet ke ca soft-mask thanh 1 muc anh
   rieng trong Resources (watermark + hinh co SMask: tho 3 muc), trang
   dung lai chi liet ke anh hieu dung (2 muc, mask chi con qua /SMask)
   -> audit bao mat anh -> chot do-no-harm giu goc CA TRANG du ban dich
   co trong cache (19 trang trong file cuoi). Dem anh HIEU DUNG (bo muc
   chi la soft-mask cua anh khac) thi 2 = 2, khong loi. Mat anh THAT
   (thieu 1 anh hieu dung) van phai bao E-IMAGE-COUNT.

2) Treo redact trang mo chuong: PyMuPDF JM_add_annot_id quet danh sach
   ten chu thich bang `in list` trong vong i=0..n cho MOI chu thich them
   -> O(N^3) khi trang co nhieu khung xoa. App phai cap ten /NM O(1)
   (counter + token phien, van duy nhat tren trang) de them hang nghin
   khung redact trong vai giay, apply_redactions xoa dung chu, giu anh.

Fixture tu tao (khong doan sach): anh watermark + hinh co SMask dung
bang xref/Resources nhu sach that.
Ban truoc sua phai FAIL muc 1 (E-IMAGE-COUNT gia) va muc 2 (cham/treo).
"""
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import output_audit  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)


def _png(color, size=(60, 40), mode="RGB"):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, "PNG")
    return buf.getvalue()


def _make_page(mask_in_resources=True, with_figure=True, with_watermark=True):
    """1 trang: watermark (anh thuong) + hinh co SMask. mask_in_resources
    = cach sach goc luu (mask la muc Resources rieng); False = cach trang
    dung lai sau apply_redactions (mask chi qua /SMask cua anh chinh)."""
    doc = fitz.open()
    page = doc.new_page(width=400, height=500)
    page.insert_text((40, 40), "Chapter opening text for translation.", fontsize=11)
    if with_watermark:
        page.insert_image(fitz.Rect(300, 400, 390, 490), stream=_png((220, 220, 240)))
    if with_figure:
        page.insert_image(fitz.Rect(40, 80, 160, 160), stream=_png((180, 60, 60)))
        # gan SMask cho anh hinh + (tuy chon) liet ke mask trong Resources
        infos = page.get_images(full=True)
        fig_xref = infos[-1][0]
        mask_xref = doc.get_new_xref()
        doc.update_object(
            mask_xref,
            "<< /Type /XObject /Subtype /Image /Width 60 /Height 40 "
            "/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode >>",
        )
        doc.update_stream(mask_xref, bytes([200]) * (60 * 40))
        doc.xref_set_key(fig_xref, "SMask", f"{mask_xref} 0 R")
        if mask_in_resources:
            t, v = doc.xref_get_key(page.xref, "Resources")
            if t == "xref":
                rx = int(v.split()[0])
                doc.xref_set_key(rx, "XObject/Rmask", f"{mask_xref} 0 R")
            else:
                doc.xref_set_key(page.xref, "Resources/XObject/Rmask", f"{mask_xref} 0 R")
            page._image_info = None
    return doc


def _codes(errs):
    return [e.get("code") for e in errs]


# ---- 1) SMask: goc tho 3 muc, dung lai tho 2 muc, hieu dung 2 = 2 ----
src = _make_page(mask_in_resources=True)
dst = _make_page(mask_in_resources=False)
si_raw = len(src[0].get_images(full=True))
di_raw = len(dst[0].get_images(full=True))
print(f"raw images src={si_raw} dst={di_raw} src={src[0].get_images(full=True)} "
      f"dst={dst[0].get_images(full=True)}", flush=True)
check("fixture dung mau Chapel (tho goc > tho dung lai)",
      si_raw == di_raw + 1, f"src={si_raw} dst={di_raw}")
errs, _w = output_audit.audit_page(src[0], dst[0], 0)
check("SMask khong bao E-IMAGE-COUNT gia",
      "E-IMAGE-COUNT" not in _codes(errs), f"errors={_codes(errs)}")

# ---- 1b) mat anh THAT van bao ----
dst_loss = _make_page(mask_in_resources=False, with_figure=False)
errs2, _w2 = output_audit.audit_page(src[0], dst_loss[0], 0)
check("mat hinh that van bao E-IMAGE-COUNT",
      "E-IMAGE-COUNT" in _codes(errs2), f"errors={_codes(errs2)}")

# ---- 1c) mat watermark that van bao ----
dst_loss2 = _make_page(mask_in_resources=False, with_watermark=False)
errs3, _w3 = output_audit.audit_page(src[0], dst_loss2[0], 0)
check("mat watermark that van bao E-IMAGE-COUNT",
      "E-IMAGE-COUNT" in _codes(errs3), f"errors={_codes(errs3)}")

# ---- 1d) them anh la van bao ----
dst_extra = _make_page(mask_in_resources=False)
dst_extra[0].insert_image(fitz.Rect(200, 80, 280, 160), stream=_png((40, 160, 40)))
errs4, _w4 = output_audit.audit_page(src[0], dst_extra[0], 0)
check("them anh la van bao E-IMAGE-COUNT",
      "E-IMAGE-COUNT" in _codes(errs4), f"errors={_codes(errs4)}")

# ---- 2) nhieu khung redact: khong treo, xoa dung chu, giu anh ----
from app import pdf_translate  # noqa: E402,F401  (cai cap ten chu thich nhanh)

doc = fitz.open()
page = doc.new_page(width=600, height=800)
page.insert_image(fitz.Rect(450, 650, 580, 780), stream=_png((60, 60, 180)))
rects = []
for i in range(3000):
    x = 20 + (i % 20) * 28
    y = 20 + (i // 20) * 5
    page.insert_text((x, y + 4), "x", fontsize=4)
    rects.append(fitz.Rect(x - 1, y - 1, x + 6, y + 6))
# Duong app that: _redact_apply (khu trung + goi thang MuPDF C).
# Ban truoc sua: add 3000 khung treo >200 s (PC 15/12), vo Python
# apply_redactions mat 43,9 s. Nguong 25 s tong de khong flaky tren
# PC i5-5300U, van FAIL ro tren ban cu.
t0 = time.time()
n_added = pdf_translate._redact_apply(page, [(r, (1, 1, 1)) for r in rects])
t_all = time.time() - t0
check("3000 khung redact xoa nhanh (<25s tong)", t_all < 25.0 and n_added == 3000,
      f"t_all={t_all:.2f}s added={n_added}")
check("xoa het chu + giu anh sau redact",
      "x" not in page.get_text() and len(page.get_images(full=True)) == 1,
      f"text={page.get_text()[:30]!r} imgs={len(page.get_images(full=True))}")

# Khu trung: 5702 khung nhan ban cua 97 khung that (trang mo chuong
# Chapel) phai con dung 97 khung them vao.
doc2 = fitz.open()
page2 = doc2.new_page(width=600, height=800)
page2.insert_text((40, 40), "Chapter opening duplicated rects.", fontsize=11)
uniq_rects = [fitz.Rect(20 + (i % 10) * 50, 60 + (i // 10) * 30,
                        60 + (i % 10) * 50, 80 + (i // 10) * 30)
              for i in range(97)]
dup_rects = [uniq_rects[i % 97] for i in range(5702)]
t0 = time.time()
n_dup = pdf_translate._redact_apply(page2, [(r, (1, 1, 1)) for r in dup_rects])
t_dup = time.time() - t0
check("5702 khung nhan ban khu trung con 97 + nhanh (<10s)",
      n_dup == 97 and t_dup < 10.0, f"added={n_dup} t={t_dup:.2f}s")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
