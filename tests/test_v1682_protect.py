"""1.6.8.2 (PC 2026-12-08, 4 chuong sach that cua user, ban Word giu bo cuc): 3 loi tim thay khi chay that, sua tan goc.

P1 MAT CHU PDF: khoi A bi tra ve GIU GOC o buoc 'bao ve chu ben canh', nhung chu cua A da duoc tinh 'se viet lai'
   khi thu nho khung xoa cua khoi B ben canh -> khung xoa cua B van xoa dong cuoi cua A (Roitt tr.79: dong
   "abolish antibody production to a given antigen stimulus." mat khoi PDF, khong to vang).
   Sua: _protect_neighbor_text_all lap den khi on dinh.
P2 Word song ngu HONG: chu goc tu PDF co ky tu dieu khien (\\x08) -> python-docx "All strings must be XML compatible"
   -> ca file Word song ngu khong tao duoc. Sua: word_flow._xml_safe (bo ky tu dieu khien khong hien thi).
P3 Word LAP CHU: vung hinh (khung net ve) chum ca chu thich hinh rong hon khung -> anh cat ra chua nua chu thich +
   chu thich lai vao Word = lap + chu bi cat cut (Roitt tr.87 Hinh 2.18). Sua: cat vung den sat mep doan khong phai
   nhan nam tron chieu doc trong vung.
P4 Word LAP CHU (Chapel tr.120, Truyen nhiem tr.19): 1 doi tuong bang cua PDF gom 2 BANG xep chong + doan than bai
   cot ben -> luoi khong dung -> ca vung thanh anh + doan lai vao Word. Sua: _cell_clusters tach bang o khe co tieu de.
P5 Word LAP CHU (Chapel tr.118 trang mo chuong): anh trang tri tran le nam DUOI muc luc chuong -> vung anh chum chu.
   Sua: anh tran ra ngoai trang co >= 3 doan cham -> cat vung truoc mep trai chu.
Du lieu TU TAO (khong dung trang sach that - sach user khong len repo). PASS cay moi, FAIL cay 1.6.8.1.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402
from app import word_flow as W  # noqa: E402

PASS = FAIL = 0


def check(name, ok, info=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, info)


# ---------------------------------------------------------------- P1
def _page():
    d = fitz.open()
    pg = d.new_page(width=300, height=300)
    a_lines = ["alpha bravo charlie delta", "echo foxtrot golf hotel", "MMMM WWWW MMMM WWWW"]
    for i, t in enumerate(a_lines):
        pg.insert_text((40, 100 + 12 * i), t, fontsize=10, fontname="helv")
    for i, t in enumerate(["november oscar papa quebec", "romeo sierra tango uniform", "victor whiskey xray yankee"]):
        pg.insert_text((40, 142 + 12 * i), t, fontsize=10, fontname="helv")
    d2 = fitz.open("pdf", d.tobytes())
    pg = d2[0]
    lines = []
    for b in pg.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                lines.append((sp["bbox"], "".join(c["c"] for c in sp["chars"])))
    lines.sort(key=lambda x: x[0][1])
    return d2, pg, lines


try:
    d, pg, lines = _page()
    a_sp = [list(b) for b, _t in lines[:3]]
    b_sp = [list(b) for b, _t in lines[3:6]]
    ax0 = min(s[0] for s in a_sp)
    ay0, ay1 = min(s[1] for s in a_sp), max(s[3] for s in a_sp)
    # chu 'W' KHONG thuoc khoi nao se viet (vd so mu/nhan cua khoi giu goc): tam nam ngoai A, de len nua chu dau cua A
    pg.insert_text((ax0 - 5.6, 100), "W", fontsize=10, fontname="helv")
    A = {"kind": "block", "ref": "A", "block": {"spans": [[{"bbox": s} for s in a_sp]]},
         "orig_rect": [ax0, ay0, max(s[2] for s in a_sp), ay1],
         "redact_rects": [(ax0 - 6, ay0 - 1, max(s[2] for s in a_sp) + 1, ay1 + 1)]}
    bb = [min(s[0] for s in b_sp), min(s[1] for s in b_sp), max(s[2] for s in b_sp), max(s[3] for s in b_sp)]
    B = {"kind": "block", "ref": "B", "block": {"spans": [[{"bbox": s} for s in b_sp]]}, "orig_rect": list(bb),
         "redact_rects": [(bb[0] - 1, ay1 - 2.5, bb[2] + 1, bb[3] + 1)]}  # khung xoa cua B lan len dong cuoi cua A
    planned = [A, B]
    fn = getattr(P, "_protect_neighbor_text_all", None)
    check("P1a co ham lap den on dinh _protect_neighbor_text_all", fn is not None)
    if fn:
        uns = fn(pg, planned)
    else:  # hanh vi 1.6.8.1: 1 vong
        uns = P._protect_neighbor_text(pg, planned)
        for e in uns:
            planned.remove(e)
    check("P1b khoi A (cham chu 'W' khong thu nho duoc) -> giu goc", [e["ref"] for e in uns] == ["A"],
          [e["ref"] for e in uns])
    for e in planned:
        for r in e["redact_rects"]:
            pg.add_redact_annot(fitz.Rect(r), fill=(1, 1, 1))
    pg.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    txt = pg.get_text()
    for t in ("alpha bravo charlie delta", "echo foxtrot golf hotel", "MMMM WWWW MMMM WWWW"):
        check(f"P1c chu khoi giu goc con nguyen: {t!r}", t in txt, txt[:200])
    check("P1d chu cua khoi B (se viet lai) da duoc xoa", "november" not in txt, txt[:200])
except Exception as e:  # noqa: BLE001
    check("P1 chay duoc", False, repr(e))

# ---------------------------------------------------------------- P2
check("P2a co word_flow._xml_safe", hasattr(W, "_xml_safe"))
if hasattr(W, "_xml_safe"):
    check("P2b bo ky tu dieu khien \\x08 \\x00, giu chu + tab/xuong dong",
          W._xml_safe("Antigens\x08 a\x00b\tc\nd\x0be") == "Antigens ab\tc\nd e", repr(W._xml_safe("Antigens\x08 a\x00b\tc\nd\x0be")))
rec = {"src_text": "Clonal selection\x08", "trans_text": "Chọn lọc dòng", "status": "translated"}
runs = W.para_runs(rec)
check("P2c para_runs khong con ky tu dieu khien", all("\x08" not in t for t, *_ in runs), runs)
check("P2d src_line (dong goc song ngu) khong con \\x08", "\x08" not in W.src_line([rec]), repr(W.src_line([rec])))
try:
    from docx import Document

    doc = Document()
    doc.add_paragraph().add_run(W._xml_safe("Clonal selection\x08") if hasattr(W, "_xml_safe") else "Clonal selection\x08")
    doc.save(os.path.join(tempfile.mkdtemp(), "x.docx"))
    check("P2e Word ghi duoc chu goc co \\x08 sau khi lam sach", True)
except Exception as e:  # noqa: BLE001
    check("P2e Word ghi duoc chu goc co \\x08 sau khi lam sach", False, repr(e))
check("P2f _nows bo gach noi mem U+00AD (an)", W._nows("immu\xadnity a") == "immunitya", repr(W._nows("immu\xadnity a")))

# ---------------------------------------------------------------- P3
flow = [
    {"bbox": [130, 120, 160, 130], "trans_text": "Nhãn A", "order": 1},          # nhan trong hinh
    {"bbox": [110, 250, 330, 290], "trans_text": "Hình 2.18 Chú thích dài hơn khung hình " * 3, "order": 2},
    {"bbox": [130, 300, 160, 310], "trans_text": "x", "order": 3},
]
from collections import Counter  # noqa: E402

st = Counter()
regs = W._figures(flow, [], [[120, 100, 300, 295]], st)  # khung net ve chum ca chu thich (rong 110-330 > 120-300)
check("P3a co 1 vung hinh", len(regs) == 1, regs)
if regs:
    g = regs[0]
    check("P3b vung hinh duoc cat tren chu thich (khong chua nua chu thich)", g["bbox"][3] <= 250, g["bbox"])
    check("P3c nhan trong hinh van nam trong vung", 0 in g["labels"] and g["bbox"][1] <= 120, g)
# nhan sat MEP (loi ra ngoai chieu doc) -> KHONG cat vao hinh (giu nhu cu)
flow2 = [{"bbox": [130, 120, 160, 130], "trans_text": "Nhãn A", "order": 1},
         {"bbox": [60, 95, 340, 106], "trans_text": "(b) (a)", "order": 0}]
regs2 = W._figures(flow2, [], [[120, 100, 300, 295]], Counter())
check("P3d doan loi ra mep tren (nhan sat dinh so do) -> vung giu nguyen", regs2 and regs2[0]["bbox"][1] <= 100,
      regs2)

# ---------------------------------------------------------------- P4
def _c(y0, y1, x0=60, x1=300):
    return {"id": "c%d" % y0, "bbox": [x0, y0, x1, y1]}


cl = [_c(80, 100), _c(100, 120), _c(120, 140), _c(170, 190), _c(190, 210)]
fl4 = [{"bbox": [60, 150, 290, 160], "trans_text": "Bảng 5.2 Tiêu đề bảng thứ hai"}]
_cc = getattr(W, "_cell_clusters", lambda tc, fl=(): [tc])
k4 = _cc(cl, fl4)
check("P4a 2 bang xep chong co tieu de o giua -> tach 2 cum", len(k4) == 2 and len(k4[0]) == 3, [len(x) for x in k4])
k4b = _cc([_c(80, 100), _c(110, 130), _c(140, 160)], [])
check("P4b khe giua hang khong co doan chu -> 1 bang (khong tach)", len(k4b) == 1, [len(x) for x in k4b])

# ---------------------------------------------------------------- P5
# toa do (x0, y0, x1, y1) nhu trang mo chuong that, chu tu tao
_bx = [(144, 61, 221, 78), (144, 85, 367, 121), (144, 182, 210, 195), (144, 205, 359, 214), (144, 218, 289, 227),
       (153, 231, 317, 240), (153, 244, 333, 253), (153, 257, 262, 266), (144, 270, 288, 279), (144, 283, 280, 292),
       (153, 296, 304, 305), (153, 309, 249, 318), (153, 322, 259, 331), (153, 335, 244, 344), (144, 348, 294, 357),
       (144, 361, 276, 370), (153, 374, 242, 383), (153, 387, 265, 396), (144, 400, 282, 409), (144, 413, 294, 422),
       (180, 435, 456, 453), (144, 707, 466, 732)]
fl5 = [{"bbox": list(b), "trans_text": "■5.%d Mục tự tạo dài hơn sáu mươi ký tự để không phải là nhãn ngắn của hình số %d" % (i, i), "order": i} for i, b in enumerate(_bx)]
import inspect  # noqa: E402

_kw = {"page_size": [595, 842]} if "page_size" in inspect.signature(W._figures).parameters else {}
r5 = W._figures(fl5, [{"kind": "image", "bbox": [-260, -9, 247, 791]}], [], Counter(), **_kw)
bad = [g for g in r5 for r in fl5 if W._ov(r["bbox"], g["bbox"]) > 0]
check("P5a anh trang tri tran le duoi muc luc -> vung anh khong chum doan chu nao", not bad, r5)
r5b = W._figures([{"bbox": [60, 200, 90, 210], "trans_text": "Nhãn", "order": 0}] + fl5[-1:], [{"kind": "image", "bbox": [40, 150, 400, 400]}], [], Counter(), **_kw)
check("P5b hinh that NAM TRONG trang -> giu nguyen nhu 1.6.8.1", r5b and r5b[0]["bbox"] == [40, 150, 400, 400], r5b)

print(f"\n{PASS} pass, {FAIL} fail")
print("TAT CA DAT" if not FAIL else "CO LOI")
sys.exit(1 if FAIL else 0)
