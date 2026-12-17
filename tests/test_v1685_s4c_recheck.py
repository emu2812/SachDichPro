"""S4c: kiem lai chi khoi thay doi + khoi ke (audit_page_recheck).

Chung minh tren PC, PDF gia, khong mang:
- Ket qua S4c == audit_page day du (cung ma loi + chi tiet) tren ban
  tot va cac ban co-y-hong: chong khoi ke, tran canvas, mat khoi ke,
  marker/mojibake, tofu, viet de vung bao ve (giu-goc+v vang), hong
  hinh, mat anh, mat mien-tru chu-o-noi-khac (loi xa moi xuat hien),
  sua 1 loi trong khi loi xa con nguyen (mang theo), chuoi 2 vong.
- Checker PASS ban tot, FAIL tung ban hong (ma loi mong doi co mat).
- Thieu trang thai -> tu audit day du (full-fallback), van dung.
- Do thoi gian audit day du vs S4c tren trang nhieu khoi, lap lai.
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


try:
    import pymupdf as fitz
except ImportError:
    import fitz
from app.output_audit import audit_page, audit_page_recheck  # noqa: E402

tmp = tempfile.mkdtemp(prefix="s4c_")
LINE_H = 20
N_LINES = 28


def line_y(j):
    return 70 + j * LINE_H


def make_src(path):
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    for j in range(N_LINES):
        pg.insert_text((60, line_y(j)),
                       f"Line {j+1:02d} immunology clinical dose 500 mg "
                       f"patients infection treatment response care.",
                       fontsize=11)
    # 2 dong CO LAP (doan 1 dong, cach xa doan chinh) cho ca mat-khoi:
    # dong trong doan nhieu dong bi xoa van duoc "covered" boi ca doan.
    pg.insert_text((60, 638),
                   "Isolated alpha paragraph unique marker text for audit.",
                   fontsize=11)
    pg.insert_text((60, 664),
                   "Isolated beta paragraph unique marker text for audit.",
                   fontsize=11)
    # 2 anh dac + vung bao ve (o mau ve bang net, khong phai anh)
    for k, col in enumerate([(0.2, 0.4, 0.9), (0.1, 0.7, 0.3)]):
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20))
        pix.set_rect(pix.irect, tuple(int(c * 255) for c in col))
        pg.insert_image(fitz.Rect(60 + k * 180, 680, 220 + k * 180, 740),
                        pixmap=pix)
    pg.draw_rect(fitz.Rect(420, 680, 540, 740), color=(0, 0, 0),
                 fill=(0.9, 0.8, 0.2), width=1)
    doc.save(path)
    doc.close()


srcp = os.path.join(tmp, "src.pdf")
make_src(srcp)
PROT = [(420, 680, 540, 740)]
src = fitz.open(srcp)


def sig(errs):
    return sorted((e["code"], e.get("detail", "")) for e in errs)


def codes(errs):
    return sorted(e["code"] for e in errs)


def fresh_dst():
    return fitz.open(srcp)


def prev_state_of(dst_doc):
    """Audit day du ban dich truoc dung lai, ghi trang thai S4c."""
    st = {}
    errs, _w = audit_page(src[0], dst_doc[0], 0, prot_rects=PROT,
                          all_overlaps=True, recheck_state=st)
    return errs, st


def equiv(name, prev_doc, new_doc, changed, expect_codes=()):
    """S4c tren new_doc (tu trang thai cua prev_doc) phai giong het
    audit day du tren new_doc; ban hong phai bi bat dung ma mong doi."""
    _pe, st = prev_state_of(prev_doc)
    full, _w = audit_page(src[0], new_doc[0], 0, prot_rects=PROT,
                          all_overlaps=True)
    got, _w2, nst = audit_page_recheck(src[0], new_doc[0], 0, changed, st,
                                       prot_rects=PROT)
    check(f"{name}: S4c == day du (ma+chi tiet)", sig(got) == sig(full),
          f"s4c={sig(got)} full={sig(full)}")
    check(f"{name}: chay duong scoped", nst.get("mode") == "scoped",
          str(nst.get("mode")))
    for c in expect_codes:
        check(f"{name}: bat {c}", c in codes(full) and c in codes(got),
              f"full={codes(full)} s4c={codes(got)}")
    return full, got, nst


good = fresh_dst()
e_good, st_good = prev_state_of(good)
check("biet-tot audit day du 0 loi", e_good == [], str(e_good[:2]))

# 1. Ban tot, 1 khoi thay doi (viet lai dung cho) -> van 0 loi
equiv("tot-1-khoi-doi", fresh_dst(), fresh_dst(),
      [(60, line_y(5) - 12, 500, line_y(5) + 4)])

# 2. Chong khoi KE: chu moi de len dong ke ben duoi (khoi ke ngoai
#    changed_rects, chi vung mo rong 24pt cham toi)
d = fresh_dst()
d[0].insert_text((60, line_y(6) + 2),
                 "Line 99 de len dong ke immunology clinical dose 500 mg "
                 "patients infection treatment response care.",
                 fontsize=11)
equiv("chong-khoi-ke", fresh_dst(), d,
      [(60, line_y(5) - 12, 500, line_y(5) + 4)], ["E-OVERLAP"])

# 3. Tran canvas o khoi ke phai: chu viet vuot mep trang
d = fresh_dst()
d[0].insert_text((520, line_y(3)),
                 "overflow beyond page edge text here",
                 fontsize=11)
equiv("tran-canvas", fresh_dst(), d,
      [(430, line_y(3) - 12, 540, line_y(3) + 4)], ["E-OUT-CANVAS"])

# 4. Mat khoi KE: xoa dong ke, changed_rects chi la khoi tren no
#    (vung ke 24pt phai cham dong bi xoa de kiem lai mat-doan)
d = fresh_dst()
d[0].add_redact_annot(fitz.Rect(40, 664 - 12, 555, 664 + 5))
d[0].apply_redactions()
equiv("mat-khoi-ke", fresh_dst(), d,
      [(60, 638 - 12, 500, 638 + 4)], ["E-LOST-BLOCK"])

# 5. Marker + mojibake trong khoi thay doi (luat vang: rac phai bi bat)
d = fresh_dst()
d[0].insert_text((60, 790), "__SD7__ Ã©", fontsize=11)
equiv("marker-mojibake", fresh_dst(), d, [(60, 778, 200, 794)],
      ["E-MARKER", "E-MOJIBAKE"])

# 6. Tofu: ky tu khong co trong font (o vuong) o khoi thay doi
d = fresh_dst()
_font = _isolate.find_test_font()
d[0].insert_text((60, 790), "中文中文中文", fontsize=11,
                 fontname="s4ctofu", fontfile=_font)
equiv("tofu", fresh_dst(), d, [(60, 778, 200, 794)], ["E-TOFU"])

# 7. Viet de vung bao ve (giu goc + vang bi pha) o khoi ke vung doi
d = fresh_dst()
d[0].draw_rect(fitz.Rect(430, 690, 530, 730), color=(1, 0, 0),
               fill=(1, 0, 0), width=1)
equiv("viet-de-vung-bao-ve", fresh_dst(), d, [(400, 660, 430, 690)],
      ["E-PROTECTED"])

# 8. Hong hinh: to de len anh thu nhat
d = fresh_dst()
d[0].draw_rect(fitz.Rect(80, 690, 200, 730), color=(1, 0, 0),
               fill=(1, 0, 0), width=1)
equiv("hong-hinh", fresh_dst(), d, [(60, 680, 220, 740)],
      ["E-IMAGE-DAMAGED"])

# 9. Mat anh: xoa anh thu hai
d = fresh_dst()
d[0].add_redact_annot(fitz.Rect(240, 680, 400, 740))
d[0].apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE)
equiv("mat-anh", fresh_dst(), d, [(240, 680, 400, 740)],
      ["E-IMAGE-COUNT"])

# 10. Mat mien-tru toan trang: dong 1 bi xoa tai cho nhung chu con o
#     cuoi trang (exempt, khong loi); vong sau xoa ban sao cuoi trang
#     -> loi mat-doan o XA vung thay doi phai xuat hien.
prev = fresh_dst()
line1 = "Isolated alpha paragraph unique marker text for audit."
prev[0].add_redact_annot(fitz.Rect(40, 638 - 12, 555, 638 + 5))
prev[0].apply_redactions()
prev[0].insert_text((60, 790), line1, fontsize=11)
pe, _st = prev_state_of(prev)
check("exempt: ban truoc khong bao mat dong co lap",
      "E-LOST-BLOCK" not in codes(pe), str(codes(pe)))
d = fitz.open(stream=prev.tobytes())
d[0].add_redact_annot(fitz.Rect(40, 778, 555, 796))
d[0].apply_redactions()
equiv("mat-mien-tru-xa", prev, d, [(60, 778, 500, 794)], ["E-LOST-BLOCK"])

# 11. Sua 1 loi, loi xa con nguyen: ban truoc co chong o tren + mat
#     dong o duoi; ban moi sua chong, mat dong phai duoc mang theo.
prev = fresh_dst()
prev[0].insert_text((60, line_y(6) + 2),
                    "Line 99 de len dong ke immunology clinical dose 500 mg "
                    "patients infection treatment response care.",
                    fontsize=11)
prev[0].add_redact_annot(fitz.Rect(40, 664 - 12, 555, 664 + 5))
prev[0].apply_redactions()
pe, _st = prev_state_of(prev)
check("ban truoc co ca chong lan mat",
      "E-OVERLAP" in codes(pe) and "E-LOST-BLOCK" in codes(pe),
      str(codes(pe)))
d = fitz.open(stream=prev.tobytes())
d[0].add_redact_annot(fitz.Rect(40, line_y(6) - 10, 555, line_y(6) + 6))
d[0].apply_redactions()
d[0].insert_text((60, line_y(6)),
                 "Line 07 immunology clinical dose 500 mg patients "
                 "infection treatment response care.", fontsize=11)
full, got, _nst = equiv("sua-1-loi-giu-loi-xa", prev, d,
                        [(60, line_y(5) - 12, 500, line_y(6) + 6)],
                        ["E-LOST-BLOCK"])
check("sua-1-loi: chong da het o ca hai", "E-OVERLAP" not in codes(got),
      str(codes(got)))

# 12. Loi xa mang theo khi khoi khac doi tot: chong o duoi trang,
#     khoi tren doi nhung tot -> chong xa van bao dung nhu day du.
prev = fresh_dst()
prev[0].insert_text((60, line_y(21) + 2),
                    "Line 98 de len dong ke immunology clinical dose 500 mg "
                    "patients infection treatment response care.",
                    fontsize=11)
equiv("loi-xa-mang-theo", prev, fitz.open(stream=prev.tobytes()),
      [(60, line_y(2) - 12, 500, line_y(2) + 4)], ["E-OVERLAP"])

# 13. Chuoi 2 vong: trang thai tu recheck vong 1 dung cho vong 2.
d1 = fresh_dst()
d1[0].insert_text((60, line_y(6) + 2),
                  "Line 99 de len dong ke immunology clinical dose 500 mg "
                  "patients infection treatment response care.",
                  fontsize=11)
_f, _g, st1 = equiv("chuoi-vong1", fresh_dst(), d1,
                    [(60, line_y(5) - 12, 500, line_y(5) + 4)], ["E-OVERLAP"])
d2 = fresh_dst()  # vong 2 dung lai sach
full2, _w = audit_page(src[0], d2[0], 0, prot_rects=PROT, all_overlaps=True)
got2, _w, st2 = audit_page_recheck(
    src[0], d2[0], 0, [(60, line_y(5) - 12, 500, line_y(6) + 6)], st1,
    prot_rects=PROT)
check("chuoi-vong2: S4c == day du va sach loi",
      sig(got2) == sig(full2) == [] and st2.get("mode") == "scoped",
      f"s4c={sig(got2)} full={sig(full2)} mode={st2.get('mode')}")

# 14. Fallback: khong trang thai / trang thai sai chu ky / vung doi
#     phu gan het trang -> audit day du, ket qua van dung.
d = fresh_dst()
d[0].insert_text((60, 790), "__SD7__", fontsize=11)
full, _w = audit_page(src[0], d[0], 0, prot_rects=PROT, all_overlaps=True)
for name, ch, st in [
        ("khong-trang-thai", [(60, 778, 200, 794)], None),
        ("trang-thai-rong", [(60, 778, 200, 794)], {}),
        ("vung-doi-ca-trang", [(0, 0, 595, 842)], st_good)]:
    got, _w, nst = audit_page_recheck(src[0], d[0], 0, ch, st,
                                      prot_rects=PROT)
    check(f"fallback-{name}: day du va dung",
          nst.get("mode") == "full-fallback" and sig(got) == sig(full),
          f"mode={nst.get('mode')} s4c={sig(got)} full={sig(full)}")

# 15. changed_rects rong, ban dich khong doi -> giong day du
equiv("khong-doi-gi", fresh_dst(), fresh_dst(), [])

# --- Do thoi gian: trang nhieu khoi (2 cot x 55 dong + 6 anh + 6 vung
# bao ve), audit lap lai nhu cac vong dung lai. Day du dung src_cache
# S4a (dung thuc te cong), S4c dung src_cache + trang thai, doi 1 khoi.
bigp = os.path.join(tmp, "big.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
for col, x in enumerate((40, 315)):
    for j in range(55):
        pg.insert_text((x, 50 + j * 13),
                       f"C{col} line {j+1:02d} dose 500 mg patients care "
                       f"infection response.", fontsize=9)
big_prot = []
for k in range(6):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 30, 16))
    pix.set_rect(pix.irect, (40 + k * 30, 90, 180))
    pg.insert_image(fitz.Rect(40 + k * 92, 775, 120 + k * 92, 805),
                    pixmap=pix)
    big_prot.append((40 + k * 92, 775, 120 + k * 92, 805))
doc.save(bigp)
doc.close()
bsrc = fitz.open(bigp)
bdst = fitz.open(bigp)
cache = {}
bst = {}
be, _w = audit_page(bsrc[0], bdst[0], 0, prot_rects=big_prot,
                    all_overlaps=True, src_cache=cache, recheck_state=bst)
check("trang lon biet-tot 0 loi", be == [], str(be[:2]))
N = 8
t0 = time.time()
for _ in range(N):
    audit_page(bsrc[0], bdst[0], 0, prot_rects=big_prot,
               all_overlaps=True, src_cache=cache)
t_full = time.time() - t0
st = bst
t0 = time.time()
for _ in range(N):
    _e, _w, st = audit_page_recheck(
        bsrc[0], bdst[0], 0, [(40, 50 + 10 * 13 - 10, 300, 50 + 10 * 13 + 4)],
        st, prot_rects=big_prot, src_cache=cache)
t_s4c = time.time() - t0
print(f"TIME big audit x{N} full(src_cache)={t_full:.2f}s "
      f"s4c={t_s4c:.2f}s mode={st.get('mode')}")
check("S4c nhanh hon audit day du tren trang nhieu khoi",
      t_s4c < t_full and st.get("mode") == "scoped",
      f"full={t_full:.2f} s4c={t_s4c:.2f}")

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
