"""FIXP (user 2026-11-28 18:56) - DO NO HARM: ban dich lam hong trang (chu de len chu
khac / tran ra ngoai trang / o vuong-tofu / ky tu rac / hong-mat hinh / de vung bao ve)
-> GIU NGUYEN BAN GOC trang do, bao ro "Trang N giu nguyen ban goc vi ..." (vi/en/fr),
KHONG tinh la da dich. PDF song ngu (PyMuPDF): ky tu lieu (μ, β, ≤) khong bi doi thanh '·'.

Goi ham THAT: translate_pdf_layout, _dnh_page_gate, format_layout_report,
warn_i18n.for_user, exporter.export_bilingual_pdf (cai dat mac dinh).
Chay:  python tests/test_do_no_harm.py      (FIXP_TREE=<cay khac> de chay tren cay cu)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXP_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

PASSED, FAILS = 0, []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:600]}")


def guard(name, fn):
    """1 nhom loi (vd ham chua co tren cay cu) -> FAIL nhom do, cac nhom khac van chay."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        FAILS.append(name)
        print(f"[FAIL] {name}: {type(e).__name__}: {e}")


from app import pdf_translate as P  # noqa: E402
from app import warn_i18n as W  # noqa: E402

VI_RAW = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
D = tempfile.mkdtemp(prefix="dnh_")
OPTS = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}


def img_png(w, h):
    pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pm.clear_with(200)
    for x in range(0, w, 7):
        for y in range(0, h, 5):
            pm.set_pixel(x, y, ((x * 3) % 255, (y * 5) % 255, 90))
    return pm.tobytes("png")


def mk(name, builders):
    doc = fitz.open()
    for b in builders:
        b(doc.new_page(width=595, height=842))
    p = os.path.join(D, name + ".pdf")
    doc.save(p)
    return p


def b_plain(pg):
    y = 80
    for i in range(10):
        pg.insert_text((60, y), f"Paragraph line {i} describes the dosage of the medicine.", fontsize=11)
        y += 16


def b_figure(pg):
    pg.insert_text((60, 70), "Figure 1. Anatomy of the heart.", fontsize=11)
    pg.insert_image(fitz.Rect(60, 92, 500, 400), stream=img_png(440, 308))
    pg.insert_text((100, 150), "Left ventricle", fontsize=9)
    pg.insert_text((300, 300), "Right atrium", fontsize=9)
    pg.insert_text((60, 430), "The heart pumps blood through the body.", fontsize=11)


def b_inside(pg):
    """Hinh chiem gan nua trang, chi co 2 nhan chu nam TRONG hinh (trang giai phau)."""
    pg.insert_image(fitz.Rect(60, 92, 500, 400), stream=img_png(440, 308))
    pg.insert_text((100, 150), "Left ventricle", fontsize=9)
    pg.insert_text((300, 300), "Right atrium", fontsize=9)


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def __init__(self, fn):
        self.fn = fn

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.fn(text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.fn(text)


def VI(t):
    return "Bản dịch: " + t


def img_damage_pt2(sp, dp, rect):
    """Dien tich (pt2) pixel hinh bi doi NGOAI khung chu goc - do doc lap voi app."""
    import numpy as np

    def arr(p):
        pm = p.get_pixmap(dpi=72, clip=rect)
        return np.frombuffer(pm.samples, dtype=np.uint8).reshape(pm.h, pm.w, pm.n)[:, :, :3].astype(int)

    a, b = arr(sp), arr(dp)
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    diff = np.abs(a[:h, :w] - b[:h, :w]).max(axis=2) > 40
    mask = np.zeros_like(diff)
    for blk in sp.get_text("dict")["blocks"]:
        if blk["type"] != 0:
            continue
        x0, y0, x1, y1 = blk["bbox"]
        mask[max(0, int(y0 - rect.y0 - 2)):int(y1 - rect.y0 + 2), max(0, int(x0 - rect.x0 - 2)):int(x1 - rect.x0 + 2)] = True
    return int((diff & ~mask).sum())


def tofu_count(page):
    n = 0
    for sp in page.get_texttrace():
        for ch in sp.get("chars", ()):
            if ch[1] == 0 and not chr(ch[0]).isspace():
                n += 1
    return n


def check_report_texts(tag, rep, pages):
    """Luat user 21:47/21:56: canh bao giu goc THEO DOAN ('Trang N: GIU NGUYEN BAN GOC doan nay vi ...')
    + bao cao vi/en/fr dung ngon ngu, co dau; KHONG co canh bao giu goc ca trang."""
    ws = [w for w in rep.get("warnings", []) if "GIỮ NGUYÊN BẢN GỐC đoạn này" in w]
    check(f"{tag}: canh bao 'Trang N: GIU NGUYEN BAN GOC doan nay vi ...' (vi co dau)",
          sorted({int(re.match(r"Trang (\d+)", w).group(1)) for w in ws}) == pages, rep.get("warnings"))
    check(f"{tag}: KHONG canh bao giu goc CA TRANG", not any("cả trang" in w for w in rep.get("warnings", [])),
          rep.get("warnings"))
    for lg in ("en", "fr"):
        o = [W.for_user(w, lg) for w in ws]
        check(f"{tag}: canh bao {lg} da dich, khong lot tieng Viet",
              o and not any(VI_RAW.search(x) for x in o) and all(("ORIGINAL" in x) for x in o), o)
    for lg, needle in (("vi", "GIỮ NGUYÊN BẢN GỐC"), ("en", "KEPT AS THE ORIGINAL"), ("fr", "D'ORIGINE")):
        txt = P.format_layout_report(rep, lg)
        hit = [ln for ln in txt.split("\n") if needle in ln and ("(" in ln)]
        ok = bool(hit) and all(str(p) in hit[0] for p in pages)
        if lg != "vi":
            ok = ok and not VI_RAW.search(hit[0] if hit else "")
        check(f"{tag}: format_layout_report {lg} co dong 'N doan giu nguyen ban goc: trang (so doan: ly do)'", ok,
              txt[-700:])


# ============================================================ A. PDF end-to-end
def a1_junk():
    src = mk("junk", [b_plain])
    dst = os.path.join(D, "junk-vi.pdf")
    rep = P.translate_pdf_layout(src, dst, Tr(lambda t: "Dòng thuốc __SD7__ liều " + VI(t)), dict(OPTS))
    d = fitz.open(dst)
    check("A1 rac '__SD7__': file KHONG chua rac", "__SD7__" not in d[0].get_text(), d[0].get_text()[:200])
    check("A1 rac: doan rac giu chu goc", d[0].get_text() == fitz.open(src)[0].get_text())
    check("A1 rac: giu goc THEO DOAN (dnh_blocks trang 1, ly do junk), KHONG ca trang",
          not rep.get("dnh_pages") and [(x["page"], x["why"]) for x in rep.get("dnh_blocks", [])] == [(1, ["junk"])],
          (rep.get("dnh_pages"), rep.get("dnh_blocks")))
    check("A1 rac: KHONG tinh la da dich (translated_blocks 0)", rep.get("translated_blocks") == 0, rep.get("translated_blocks"))
    pc = (rep.get("page_coverage") or {}).get(1, {})
    check("A1 rac: page_coverage complete False, KHONG whole_page_kept",
          pc.get("complete") is False and not pc.get("whole_page_kept") and pc.get("kept") == 1, pc)
    check("A1 rac: trang 1 trong pages_not_full", 1 in (rep.get("pages_not_full") or []), rep.get("pages_not_full"))
    check("A1 rac: failure_reasons khong co trang_giu_goc_dnh (khong giu ca trang)",
          not (rep.get("failure_reasons") or {}).get("trang_giu_goc_dnh"), rep.get("failure_reasons"))
    check("A1 rac: kiem chung ca file 0 loi", not rep["audit"]["errors"], rep["audit"]["errors"])
    check_report_texts("A1", rep, [1])


def a2_control_and_figure():
    src = mk("ctrl", [b_plain])
    dst = os.path.join(D, "ctrl-vi.pdf")
    rep = P.translate_pdf_layout(src, dst, Tr(VI), dict(OPTS))
    check("A2 doi chung trang thuong: KHONG giu goc", not rep.get("dnh_pages"), rep.get("dnh_pages"))
    check("A2 doi chung: dich du 10 doan", rep.get("translated_blocks", 0) >= 1 and "Bản dịch" in fitz.open(dst)[0].get_text())
    check("A2 doi chung: khong canh bao giu goc", not any("GIỮ NGUYÊN BẢN GỐC cả trang" in w for w in rep["warnings"]))
    # nhan chu NAM TRONG hinh + ban dich dai -> chu phai o trong khung, hinh nguyen
    src = mk("fig", [b_inside])
    dst = os.path.join(D, "fig-vi.pdf")
    rep = P.translate_pdf_layout(src, dst, Tr(lambda t: "Phần mô tả rất dài của " + t + " trong hình minh hoạ giải phẫu"),
                                 dict(OPTS))
    s, d = fitz.open(src), fitz.open(dst)
    dmg = img_damage_pt2(s[0], d[0], fitz.Rect(60, 92, 500, 400))
    check("A3 nhan trong hinh + ban dich dai: hinh KHONG bi che (pixel doi ngoai khung chu goc = 0)", dmg == 0,
          f"{dmg} px, dnh={rep.get('dnh_pages')}")
    check("A3 nhan trong hinh: van dich (khong giu goc ca trang)", not rep.get("dnh_pages") and rep["translated_blocks"] >= 2,
          (rep.get("dnh_pages"), rep["translated_blocks"]))
    check("A3 so anh giu nguyen", len(d[0].get_images()) == len(s[0].get_images()))


def a4_tofu():
    src = mk("tofu", [b_plain])
    dst = os.path.join(D, "tofu-vi.pdf")
    rep = P.translate_pdf_layout(src, dst, Tr(lambda t: "Liều 心臓 thuốc " + t), dict(OPTS))
    d = fitz.open(dst)
    check("A4 ban dich co chu font khong co: 0 o vuong (tofu) trong file", tofu_count(d[0]) == 0, tofu_count(d[0]))
    pc = (rep.get("page_coverage") or {}).get(1, {})
    check("A4 tofu: doan do giu goc + danh dau (khong tinh la da dich, trang chua du)",
          (rep.get("failure_reasons") or {}).get("thieu_glyph", 0) >= 1 and pc.get("complete") is False
          and any("giữ nguyên đoạn" in w for w in rep["warnings"]) and "Paragraph line 0" in fitz.open(dst)[0].get_text(),
          (rep.get("failure_reasons"), pc, rep["warnings"][:3]))


def b_section(pg):
    y = 80
    for i in range(6):
        pg.insert_text((60, y), f"Section B line {i} lists the adverse effects.", fontsize=11)
        y += 16


def a5_multipage_outline():
    src = mk("multi", [b_plain, b_section, b_plain])
    sd = fitz.open(src)
    sd.set_toc([[1, "Chapter one", 1], [1, "Chapter two", 2], [1, "Chapter three", 3]])
    sd[0].insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(60, 70, 200, 85), "page": 2})
    src2 = os.path.join(D, "multi2.pdf")
    sd.save(src2)

    def fn_page2(t):
        return ("__SD7__ " if "Section B" in t else "") + VI(t)

    dst = os.path.join(D, "multi-vi.pdf")
    rep = P.translate_pdf_layout(src2, dst, Tr(fn_page2), dict(OPTS))
    d = fitz.open(dst)
    kept = [x["page"] for x in rep.get("dnh_blocks", [])]
    check("A5 3 trang, chi DOAN hong (trang 2) giu goc, khong trang nao giu ca trang",
          len(kept) == 1 and not rep.get("dnh_pages"), (rep.get("dnh_pages"), rep.get("dnh_blocks")))
    check("A5 so trang giu nguyen 3", len(d) == 3)
    others = [i for i in range(3) if i + 1 not in kept]
    check("A5 cac trang khac van dich", all("Bản dịch" in d[i].get_text() for i in others))
    check("A5 doan giu goc = chu goc", kept and d[kept[0] - 1].get_text() == sd[kept[0] - 1].get_text())
    check("A5 muc luc (bookmark) con du 3 muc", len(d.get_toc()) == 3, d.get_toc())
    check("A5 file khong chua rac", not any("__SD7__" in pg.get_text() for pg in d))
    check("A5 doan giu goc o trang 2", kept == [2], kept)
    check("A5 lien ket noi bo trang 1 con", any(lk.get("page") == 2 for lk in d[0].get_links()), d[0].get_links())
    check("A5 khong con canh bao 'Trang 2' noi ve ban dich da bo (chi con canh bao giu goc)",
          [w for w in rep["warnings"] if w.startswith("Trang 2:")] and all(("GIỮ NGUYÊN BẢN GỐC" in w or "CHƯA DỊCH" in w or "diện tích chữ tô vàng" in w)
          and "__SD7__" not in w for w in rep["warnings"] if w.startswith("Trang 2:")), rep["warnings"])


# ============================================================ B. chot trang truc tiep (_dnh_page_gate)
def _gate(name, damage, prot=None):
    src = mk("g_" + name, [b_figure])
    doc = fitz.open(src)
    out = fitz.open()
    out.insert_pdf(doc)
    damage(out[0])
    rep = {"translated_blocks": 5, "skipped_blocks": 0, "warnings": [], "failure_reasons": {},
           "page_coverage": {1: {"total": 5, "translated": 5, "complete": True}}}
    snap = P._dnh_snapshot({"translated_blocks": 0, "failure_reasons": {}})
    if prot:
        rep["_dnh_prot"] = {0: prot}
    kept = P._dnh_page_gate(doc, out, 0, rep, True, snap)
    return kept, rep, doc, out


def b_gate():
    cases = {
        "image_damaged": (lambda p: p.draw_rect(fitz.Rect(200, 180, 330, 260), color=(0, 0, 0), fill=(1, 1, 1)), None, "image"),
        "overflow": (lambda p: p.insert_text((560, 600), "Bản dịch tràn ra ngoài mép phải trang giấy", fontsize=11), None,
                     "overflow"),
        # font TTF (nhu app dung) KHONG co chu Han -> glyph 0 = o vuong
        "tofu": (lambda p: p.insert_text((60, 600), "Liều 心臓 thuốc", fontsize=11, fontname="FT",
                                         fontfile=_isolate.find_test_font()), None, "tofu"),
        "overlap": (lambda p: p.insert_text((62, 432), "Chữ dịch chồng lên chữ khác ở dòng này", fontsize=11), None, "overlap"),
        "protected": (lambda p: p.insert_text((80, 520), "Chữ viết đè lên công thức", fontsize=11),
                      [fitz.Rect(70, 500, 400, 540)], "protected"),
        "junk": (lambda p: p.insert_text((60, 600), "liều __SD9__ thuốc", fontsize=11), None, "junk"),
    }
    for name, (dmg, prot, want) in cases.items():
        kept, rep, doc, out = _gate(name, dmg, prot)
        whys = [w for x in rep.get("dnh_pages", []) for w in x["why"]]
        check(f"B {name}: trang bi THAY bang ban goc, ly do '{want}'", kept and want in whys,
              (kept, rep.get("dnh_pages")))
        check(f"B {name}: trang ket qua = ban goc", out[0].get_text() == doc[0].get_text())
        check(f"B {name}: so doan da dich tru ve 0 + complete False",
              rep["translated_blocks"] == 0 and rep["page_coverage"][1]["complete"] is False, rep)
    kept, rep, doc, out = _gate("intact", lambda p: None)
    check("B doi chung: trang dich khong hong -> KHONG thay", not kept and not rep.get("dnh_pages"), rep.get("dnh_pages"))
    # chu MOI o vung trong cua trang (khong de hinh/chu) -> khong phai hong
    kept, rep, doc, out = _gate("free", lambda p: p.insert_text((60, 700), "Ghi chú dịch ở chỗ trống", fontsize=11))
    check("B doi chung: chu dich o vung trong -> KHONG thay", not kept, rep.get("dnh_pages"))


# ============================================================ E. REALBOOK (2026-11-28): giu goc THEO KHOI, khong ca trang
def e_merged_block_not_overlap():
    """Sach that 2 cot (hinh 13.9): PyMuPDF GOP nhan hinh goc ('AK', 'SCID') voi dong dich ben
    canh thanh 1 block -> bbox block phu nhan '15%' du KHONG dong nao de dong nao -> chot cu bao
    E-OVERLAP va giu goc CA TRANG (5/10 trang sach that 0% dich). Tai hien bang trang tu tao."""
    from app.output_audit import audit_page

    src = fitz.open()
    sp = src.new_page(width=595, height=842)
    sp.insert_text((190, 443), "15%", fontsize=7, fontname="cour", color=(0.8, 0, 0))
    sp.insert_text((60, 700), "Figure 13.9 Causes of immunodeficiency", fontsize=8)
    sp.insert_text((156, 447), "AK", fontsize=8)
    sp.insert_text((215, 447), "SCID", fontsize=8)
    sp.insert_text((245, 447), "Large amounts of blood each day", fontsize=8)
    dst = fitz.open()
    dst.insert_pdf(src)
    dp = dst[0]
    dp.add_redact_annot(fitz.Rect(243, 438, 560, 470))
    dp.apply_redactions()
    dp.insert_text((245, 447), "Luong mau lon moi ngay duoc loc qua than va", fontsize=8)
    dp.insert_text((156, 457), "tai hap thu o ong than gan roi tro ve tuan hoan", fontsize=8)
    dp.insert_text((156, 467), "chung qua tinh mach than", fontsize=8)
    blocks = [b for b in dp.get_text("dict")["blocks"] if b["type"] == 0]
    check("E1 tai hien: nhan '15%' rieng 1 block, nhan 'AK'+dong dich gop 1 block", len(blocks) == 3,
          [[round(v) for v in b["bbox"]] for b in blocks])
    errs = audit_page(sp, dp, 0)[0]
    check("E1 bbox block giao nhau nhung KHONG dong nao de dong nao -> KHONG bao E-OVERLAP", errs == [], errs)
    # doi chung: dong dich de THAT len nhan '15%' -> VAN bao chong
    dp.insert_text((186, 444), "chu de len nhan", fontsize=8)
    errs = audit_page(sp, dp, 0)[0]
    check("E1 doi chung: dong de len dong that -> VAN bao E-OVERLAP", any(e["code"] == "E-OVERLAP" for e in errs), errs)


def b_twocol(pg):
    pg.insert_text((50, 60), "Chapter 13 Immunodeficiency", fontsize=12)
    for col, x in enumerate((50, 310)):
        y = 100
        for k in range(4):
            for i in range(5):
                pg.insert_text((x, y), f"Column {col} paragraph {k} line {i} on dosing", fontsize=9)
                y += 12
            y += 14


def e_block_level_keep():
    """Chong THAT khoanh duoc vao khoi -> chi khoi do giu chu goc (+ bao), phan con lai van dich,
    trang KHONG bi giu goc ca trang, kiem lai 0 chong / 0 tran."""
    from app.output_audit import audit_page

    src = mk("e_twocol", [b_twocol])
    doc = fitz.open(src)
    out = fitz.open()
    out.insert_pdf(doc)
    tr = Tr(VI)
    opts = {"src_lang": "en", "dst_lang": "vi"}
    rep = {"warnings": [], "failure_reasons": __import__("collections").Counter(), "translated_blocks": 0,
           "skipped_blocks": 0}
    snap = P._dnh_snapshot(rep)
    P.translate_text_page(out[0], doc[0], tr, opts, rep, 0)
    n_full = rep["translated_blocks"]
    # mo phong 1 khoi dich bi tran de len khoi ben duoi (cot phai)
    out[0].insert_text((312, 136), "Ban dich qua dai tran xuong de len doan duoi day", fontsize=9)
    kept = P._dnh_page_gate(doc, out, 0, rep, True, snap,
                            retry=lambda pg, keep: P.translate_text_page(pg, doc[0], tr, dict(opts, _dnh_keep=keep), rep, 0))
    pc = rep["page_coverage"][1]
    check("E2 trang KHONG bi giu goc ca trang", not kept and not rep.get("dnh_pages"), rep.get("dnh_pages"))
    check("E2 chi vai khoi giu goc, da so van dich", 1 <= pc["kept"] < n_full and pc["translated"] >= n_full - pc["kept"],
          (n_full, pc))
    check("E2 trang chua 100% (complete False) + ghi dnh_blocks", pc["complete"] is False and rep.get("dnh_blocks"), pc)
    errs = audit_page(doc[0], out[0], 0)[0]
    check("E2 kiem lai trang ket qua: 0 chong / 0 tran / 0 loi", errs == [], errs)
    txt = out[0].get_text()
    check("E2 chu goc cua khoi giu goc con nguyen + phan khac da dich",
          "Column 1 paragraph 0" in txt and "Bản dịch" in txt, txt[:300])
    w = [x for x in rep["warnings"] if "GIỮ NGUYÊN BẢN GỐC đoạn này" in x]
    check("E2 bao ro tung khoi giu goc (vi/en/fr)", w and all(
        W.for_user(w[0], lg) != w[0] for lg in ("en", "fr")), rep["warnings"][-3:])


def b_table(pg):
    pg.insert_text((60, 70), "Table 2. Drug doses for adults", fontsize=11)
    xs, ys = (60, 220, 400, 540), (90, 115, 140, 165)
    for x in xs:
        pg.draw_line((x, ys[0]), (x, ys[-1]))
    for y in ys:
        pg.draw_line((xs[0], y), (xs[-1], y))
    rows = (("Drug", "Dose", "Route"), ("Amoxicillin", "500 mg", "oral"), ("Ceftriaxone", "1 g", "intravenous"))
    for r, row in enumerate(rows):
        for c, t in enumerate(row):
            pg.insert_text((xs[c] + 4, ys[r] + 17), t, fontsize=10)
    pg.insert_text((60, 200), "Adjust the dose in patients with renal failure.", fontsize=11)


def e_table_page():
    """REALBOOK lan chay 10 trang (2026-11-28 ~20:50): trang co BANG -> KeyError 'bbox' (o bang khong
    co 'bbox') lam hong ca file. Trang bang phai dich binh thuong qua duong that."""
    src = mk("e_table", [b_table])
    doc = fitz.open(src)
    cells, _h = P._detect_table_cells(doc[0], P.sort_blocks(P.extract_blocks(doc[0]), 595, 842))
    check("E3 tai hien: trang co o bang duoc nhan ra", len(cells) >= 6, len(cells))
    dst = os.path.join(D, "e_table.vi.pdf")
    rep = P.translate_pdf_layout(src, dst, Tr(VI), {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    check("E3 trang bang: dich duoc, khong giu goc ca trang", rep["translated_blocks"] > 0 and not rep.get("dnh_pages"),
          (rep["translated_blocks"], rep.get("dnh_pages")))


# ============================================================ D. PDF song ngu (PyMuPDF, cap ngon ngu CJK)
def d_bilingual():
    from app.exporter import export_bilingual_pdf

    pages = [{"page_no": 0, "orig": "心臓 5 μg/kg IV, α-blocker ≥ 2 mg", "trans": "Tim 5 μg/kg IV, thuốc chẹn α ≥ 2 mg"},
             {"page_no": 1, "orig": "Dose 5 μg/kg, β ≤ 3", "trans": "Dose 5 μg/kg β ≤ 3"}]
    for sl, dl in (("ja", "vi"), ("en", "zh-CN"), ("vi", "ja"), ("auto", "vi")):
        p = os.path.join(D, f"bil_{sl}_{dl}.pdf")
        _path, warn = export_bilingual_pdf(p, "T", pages, dl, sl)
        d = fitz.open(p)
        txt = "".join(pg.get_text() for pg in d)
        check(f"D {sl}->{dl}: lieu 'μg/kg', 'β ≤ 3' con NGUYEN (khong thanh '·')",
              txt.count("5 μg/kg") == 4 and "β ≤ 3" in txt and "·" not in txt, repr(txt[:300]))
        check(f"D {sl}->{dl}: 0 o vuong", sum(tofu_count(pg) for pg in d) == 0)
        check(f"D {sl}->{dl}: khong canh bao thua", not warn, warn)
    p = os.path.join(D, "bil_miss.pdf")
    _path, warn = export_bilingual_pdf(p, "T", [{"page_no": 0, "orig": "心臓 \U00013000", "trans": "Tim"}], "vi", "ja")
    check("D ky tu khong font nao co -> BAO (khong lang le), vi/en/fr",
          "không font nào" in warn and all(W.for_user(warn, lg) != warn and not VI_RAW.search(W.for_user(warn, lg))
                                            for lg in ("en", "fr")), warn)



# ============================================================ F. luat user 21:47/21:54/21:56: loi KHONG toa do -> chia doi
class CountTr(Tr):
    def __init__(self, fn):
        super().__init__(fn)
        self.calls = 0

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        self.calls += 1
        return self.fn(text)


def b_paras(pg):
    """8 doan rieng (moi doan 1 block, cach xa nhau) + 1 hinh o duoi, khong chu nao cham hinh."""
    for k in range(8):
        pg.insert_text((60, 80 + k * 44), f"Paragraph {k} explains the dose of drug number {k}.", fontsize=11)
    pg.insert_image(fitz.Rect(60, 520, 300, 720), stream=img_png(240, 200))


def _src_bbox(src, needle):
    r = fitz.open(src)[0].search_for(needle)[0]
    return fitz.Rect(r)


def _kept(opts, bb):
    c = fitz.Point((bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2)
    return any(c in fitz.Rect(r[:4]) for r in (opts.get("_dnh_keep") or ()))


def _run_damaged(name, damage, culprit="Paragraph 5"):
    """translate_pdf_layout THAT; khoi 'culprit' (khi duoc dich) gay hong KHONG toa do / khong cham no."""
    src = mk(name, [b_paras])
    cb = _src_bbox(src, culprit)
    orig = P.translate_text_page

    def wrapped(page, src_page, translator, opts, report, pno):
        orig(page, src_page, translator, opts, report, pno)
        if not _kept(opts, cb):
            damage(page, src)

    P.translate_text_page = wrapped
    try:
        tr = CountTr(VI)
        dst = os.path.join(D, name + "-vi.pdf")
        rep = P.translate_pdf_layout(src, dst, tr, dict(OPTS))
    finally:
        P.translate_text_page = orig
    return src, dst, rep, tr


def _check_one_block(tag, src, dst, rep, tr, culprit="Paragraph 5", spared=None):
    d, s = fitz.open(dst), fitz.open(src)
    txt = d[0].get_text()
    nb = [b for b in s[0].get_text("dict")["blocks"] if b["type"] == 0]
    check(f"{tag}: KHONG giu goc ca trang", not rep.get("dnh_pages"), rep.get("dnh_pages"))
    check(f"{tag}: DUNG 1 khoi giu goc (dnh_blocks)", [x["blocks"] for x in rep.get("dnh_blocks", [])] == [1],
          rep.get("dnh_blocks"))
    check(f"{tag}: khoi gay loi giu CHU GOC", culprit + " explains" in txt, txt[:400])
    others = [k for k in range(8) if f"Paragraph {k}" != culprit]
    check(f"{tag}: 7 khoi con lai VAN DICH", all(f"Bản dịch: Paragraph {k}" in txt.replace("\n", " ") for k in others),
          txt[:600])
    if spared:
        check(f"{tag}: khoi bi hai ({spared}) KHONG bi giu goc oan (da tra lai ban dich)",
              f"Bản dịch: {spared}" in txt.replace("\n", " "), txt[:600])
    check(f"{tag}: 0 luot goi bo dich them khi dung lai trang (moi doan goi dung 1 lan)",
          tr.calls == len(nb) and not rep.get("dnh_retry_calls"), (tr.calls, len(nb), rep.get("dnh_retry_calls")))
    check(f"{tag}: so anh = goc", len(d[0].get_images()) == len(s[0].get_images()))
    check(f"{tag}: kiem chung ca file 0 loi", not rep["audit"]["errors"], rep["audit"]["errors"])
    check(f"{tag}: trang chua 100% (complete False)", rep["page_coverage"][1]["complete"] is False, rep["page_coverage"])


def f1_image_lost_unlocated():
    def dmg(page, src):  # xoa HINH (khong co toa do chu nao lien quan) -> E-IMAGE-COUNT
        page.add_redact_annot(fitz.Rect(150, 600, 160, 610))
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=0, text=1)

    src, dst, rep, tr = _run_damaged("f1_img", dmg)
    _check_one_block("F1 mat hinh (khong toa do)", src, dst, rep, tr)


def f2_tofu_unlocated():
    def dmg(page, src):  # o vuong o LE TRANG (khong thuoc khoi nao)
        page.insert_text((20, 820), "心臓", fontsize=9, fontname="FT", fontfile=_isolate.find_test_font())

    src, dst, rep, tr = _run_damaged("f2_tofu", dmg)
    _check_one_block("F2 o vuong an (khong gan khoi)", src, dst, rep, tr)
    check("F2: 0 o vuong trong file", tofu_count(fitz.open(dst)[0]) == 0)


def f3_lost_paragraph():
    def dmg(page, src):  # khoi 5 xoa mat doan 2 (doan khac) khoi trang
        page.add_redact_annot(_src_bbox(src, "Paragraph 2") + (-1, -1, 300, 1))
        page.apply_redactions(images=0, graphics=0)

    src, dst, rep, tr = _run_damaged("f3_lost", dmg)
    _check_one_block("F3 mat doan (do khoi khac)", src, dst, rep, tr, spared="Paragraph 2")


# ---- trang scan tu dung (OCR gia lap = dong that cua trang ve) ----
def _scan_setup(name, nlines=10, low=()):
    tp = fitz.open().new_page(width=595, height=842)
    for k in range(nlines):
        tp.insert_text((60, 90 + k * 60), f"Scan line {k} lists the dose of drug {k}.", fontsize=12)
    pix = tp.get_pixmap(dpi=300)
    from PIL import Image

    img = Image.frombytes("RGB", (pix.w, pix.h), pix.samples)
    f = 300 / 72
    blocks = []
    for b in tp.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"])
            x0, y0, x1, y1 = ln["bbox"]
            k = int(re.search(r"line (\d+)", t).group(1))
            blocks.append({"text": t, "bbox": [x0 * f, y0 * f, x1 * f, y1 * f], "conf": 30 if k in low else 95})
    sd = fitz.open()
    sp = sd.new_page(width=595, height=842)
    sp.insert_image(sp.rect, pixmap=pix)
    src = os.path.join(D, name + ".pdf")
    sd.save(src)
    return src, img, blocks


def _scan_run(name, damage=None, culprit="line 4", low=()):
    src, img, blocks = _scan_setup(name, low=low)
    import copy

    from app import ocr_engine as OE
    from app import pdf_tools as PT

    o_ocr, o_render, o_ov = OE.ocr_page, PT.pdf_render_page, P.overlay_ocr_page
    cb = next(b for b in blocks if culprit in b["text"])["bbox"]
    cbb = fitz.Rect(cb[0] * 72 / 300, cb[1] * 72 / 300, cb[2] * 72 / 300, cb[3] * 72 / 300)
    OE.ocr_page = lambda im, lang, opts, cmd=None: {"blocks": copy.deepcopy(blocks), "warnings": []}
    PT.pdf_render_page = lambda path, pno, dpi=300: img.copy()

    def ov(page, im, bl, translator, opts, report, pno):
        o_ov(page, im, bl, translator, opts, report, pno)
        if damage is not None and not _kept(opts, cbb):
            damage(page)

    P.overlay_ocr_page = ov
    try:
        tr = CountTr(VI)
        dst = os.path.join(D, name + "-vi.pdf")
        rep = P.translate_pdf_layout(src, dst, tr, dict(OPTS))
    finally:
        OE.ocr_page, PT.pdf_render_page, P.overlay_ocr_page = o_ocr, o_render, o_ov
    return src, dst, rep, tr, cbb


def _px_same(sp, dp, rect):
    import numpy as np

    # FIXEYE F2: o vang danh dau (annotation highlight/ghi chu, xoa duoc) KHONG phai noi dung trang ->
    # so noi dung voi annots=False; viec co danh dau duoc kiem rieng.
    a, b = sp.get_pixmap(clip=rect, dpi=72), dp.get_pixmap(clip=rect, dpi=72, annots=False)
    A = np.frombuffer(a.samples, np.uint8).reshape(a.h, a.w, a.n)[:, :, :3].astype(int)
    B = np.frombuffer(b.samples, np.uint8).reshape(b.h, b.w, b.n)[:, :, :3].astype(int)
    h, w = min(A.shape[0], B.shape[0]), min(A.shape[1], B.shape[1])
    return int((np.abs(A[:h, :w] - B[:h, :w]).max(axis=2) > 40).sum())


def f4_scan_block():
    def dmg(page):  # o vuong o le trang, khong gan dong nao -> chia doi tren cac DON VI OCR
        page.insert_text((20, 830), "心臓", fontsize=9, fontname="FT", fontfile=_isolate.find_test_font())

    src, dst, rep, tr, cbb = _scan_run("f4_scan", dmg)
    d, s = fitz.open(dst), fitz.open(src)
    txt = d[0].get_text()
    check("F4 scan: KHONG giu goc ca trang", not rep.get("dnh_pages") and not rep["page_coverage"][1].get("whole_page_kept"),
          (rep.get("dnh_pages"), rep["page_coverage"].get(1)))
    check("F4 scan: DUNG 1 don vi giu goc", [x["blocks"] for x in rep.get("dnh_blocks", [])] == [1], rep.get("dnh_blocks"))
    check("F4 scan: vung anh goc cua dong giu goc NGUYEN (0 pixel doi)", _px_same(s[0], d[0], cbb) == 0,
          _px_same(s[0], d[0], cbb))
    check("F4 scan: 9 dong con lai VAN DICH", sum(f"Bản dịch: Scan line {k}" in txt.replace("\n", " ")
                                                 for k in range(10) if k != 4) == 9, txt[:500])
    check("F4 scan: 0 luot goi bo dich them", not rep.get("dnh_retry_calls") and tr.calls <= 10,
          (tr.calls, rep.get("dnh_retry_calls")))
    check("F4 scan: 0 o vuong", tofu_count(d[0]) == 0)
    pc = rep["page_coverage"][1]
    check("F4 scan: do phu: 1 dong giu goc, chua 100%", pc["kept"] == 1 and pc["complete"] is False, pc)
    check("F4 scan: bao rieng doan giu goc (vi/en/fr)", any("GIỮ NGUYÊN BẢN GỐC đoạn này" in w for w in rep["warnings"])
          and all(not VI_RAW.search(W.for_user(next(w for w in rep["warnings"] if "GIỮ NGUYÊN BẢN GỐC đoạn này" in w),
                                               lg)) for lg in ("en", "fr")), rep["warnings"][-4:])


def f5_scan_low_region():
    """OCR hong MOT VUNG LON (6/10 dong tin cay thap): chi cac dong do giu anh goc + bao, 4 dong con lai dich."""
    low = (2, 3, 4, 5, 6, 7)
    src, dst, rep, tr, _c = _scan_run("f5_low", None, low=low)
    d, s = fitz.open(dst), fitz.open(src)
    txt = d[0].get_text().replace("\n", " ")
    pc = rep["page_coverage"][1]
    check("F5 OCR hong vung lon: KHONG giu goc ca trang", not pc.get("whole_page_kept") and not rep.get("dnh_pages"), pc)
    check("F5: 4 dong doc duoc VAN DICH", all(f"Bản dịch: Scan line {k}" in txt for k in (0, 1, 8, 9)), txt[:500])
    check("F5: 6 dong tin cay thap GIU anh goc (0 pixel doi) + khong dich",
          all(f"Bản dịch: Scan line {k}" not in txt for k in low) and all(
              _px_same(s[0], d[0], fitz.Rect(55, 90 + k * 60 - 12, 400, 90 + k * 60 + 4)) == 0 for k in low), txt[:300])
    check("F5: do phu kept 6, chua 100%", pc["kept"] == 6 and pc["complete"] is False, pc)
    check("F5: bao rieng tung dong tin cay thap", sum("tin cậy thấp (30)" in w for w in rep["warnings"]) == 6,
          rep["warnings"][-8:])


# ============================================================ G. FIXR R2 (muc luc that b03_p009): so muc khong bi xoa
def _glyph_img(text, start_char, off=0.0):
    """Anh 300 dpi 1 dong chu + hop OCR bat dau TU ky tu thu start_char (OCR bo sot cac ky tu truoc)."""
    tp = fitz.open().new_page(width=400, height=60)
    tp.insert_text((40, 40), text, fontsize=14)
    pix = tp.get_pixmap(dpi=300)
    from PIL import Image

    img = Image.frombytes("RGB", (pix.w, pix.h), pix.samples)
    f = 300 / 72
    chars = [c for b in tp.get_text("rawdict")["blocks"] for ln in b["lines"] for sp in ln["spans"] for c in sp["chars"]]
    x0 = chars[start_char]["bbox"][0] * f + off
    y0 = min(c["bbox"][1] for c in chars) * f
    y1 = max(c["bbox"][3] for c in chars) * f
    x1 = chars[-1]["bbox"][2] * f
    return img, {"text": text[start_char:], "bbox": [x0, y0, x1, y1], "conf": 95}, chars[start_char - 1]["bbox"][0] * f


def g_snap_toc_number():
    img, b, num_x = _glyph_img("2. Benh than", 1)  # OCR doc ". Benh than", bo sot so muc '2'
    x0 = b["bbox"][0]
    P._snap_glyph_edges(img, [b])
    check("G1 so muc '2' bo sot: hop OCR KHONG noi sang so (khong bi xoa nen + viet de)", b["bbox"][0] >= x0 - 1,
          (round(x0), round(b["bbox"][0]), round(num_x)))
    img, b, _x = _glyph_img("IMMUNOLOGY", 1, -1.0)
    b["text"] = "IMMUNOLOGY"
    b["bbox"][0] = b["bbox"][0] + 0.0
    x0 = b["bbox"][0]
    P._snap_glyph_edges(img, [b])
    check("G1 doi chung: hop cat net chu dau (chu cai) VAN noi toi net chu (cover_300)", b["bbox"][0] < x0 - 3,
          (round(x0), round(b["bbox"][0])))


# ============================================================ H. FIXP-FIN: loi pixel chi giu DUNG khoi co pixel doi
def h1_pixel_fine_hit():
    """Hinh lon bi doi o 2 cho nho (trong khung khoi A va D); khung bao loi trum ca B, C.
    _dnh_blocks_hit (co trang) chi duoc tra A va D - B, C khong lam hong gi thi VAN dich."""
    sd = fitz.open()
    sp = sd.new_page(width=595, height=842)
    sp.insert_image(fitz.Rect(40, 300, 555, 800), stream=img_png(500, 480))
    dd = fitz.open()
    dd.insert_pdf(sd)
    dp = dd[0]
    boxes = {k: (100, y, 300, y + 30) for k, y in zip("ABCD", (350, 450, 550, 650))}
    for k in "AD":  # pixel doi THAT chi trong khung A, D
        x0, y0, x1, y1 = boxes[k]
        dp.draw_rect(fitz.Rect(x0 + 150, y0 + 5, x0 + 170, y0 + 25), color=(1, 0, 0), fill=(1, 0, 0))
    rep = {"_dnh_plan": {0: [{"block": {"bbox": b}, "rect": None} for b in boxes.values()]}}
    err = {"code": "E-IMAGE-DAMAGED", "page": 1, "rects": [(250, 355, 270, 675)]}  # khung BAO 2 cho doi
    coarse = P._dnh_blocks_hit(rep, 0, [err], {})
    fine = P._dnh_blocks_hit(rep, 0, [err], {}, pages=(sp, dp))
    check("H1 doi chung: khung bao trum 4 khoi (cach cu)", len(coarse) == 4, coarse)
    check("H1 loi pixel: chi giu DUNG 2 khoi co pixel doi (A, D), B/C van dich",
          set(fine) == {boxes["A"], boxes["D"]}, fine)
    check("H1 ly do = hinh (image)", set(fine.values()) == {"image"}, fine)
    errp = dict(err, code="E-PROTECTED")
    finep = P._dnh_blocks_hit(rep, 0, [errp], {}, pages=(sp, dp))
    check("H1 vung bao ve bi viet de: chi giu DUNG khoi co pixel doi", set(finep) == {boxes["A"], boxes["D"]}, finep)
    dclean = fitz.open()
    dclean.insert_pdf(sd)
    fb = P._dnh_blocks_hit(rep, 0, [err], {}, pages=(sp, dclean[0]))
    # 1.6.8.3 (phan loai 1 lan, khong vong lap): khong co pixel nao doi ngoai khung chu -> khong quy loi cho khoi nao
    check("H1 khong pixel nao doi (ngoai khung chu) -> 0 khoi bi giu goc (1.6.8.3)", len(fb) == 0, fb)
    # hong THAT: hinh bi phu trang o cho KHONG co chu nao, khong khoi nao co pixel doi trong khung -> cach cu (cham khung bao)
    dw = fitz.open()
    dw.insert_pdf(sd)
    dw[0].draw_rect(fitz.Rect(420, 360, 520, 660), color=(1, 1, 1), fill=(1, 1, 1))
    errw = {"code": "E-IMAGE-DAMAGED", "page": 1, "rects": [(250, 355, 520, 675)]}
    fw = P._dnh_blocks_hit(rep, 0, [errw], {}, pages=(sp, dw[0]))
    check("H1 hinh bi phu trang ngoai moi khung chu -> van giu goc cac khoi cham vung (khong bo sot hong that)",
          len(fw) == 4, fw)
    check("H1 trang scan: pixel doi ngoai moi don vi = nhieu render -> 0 khoi",
          len(P._dnh_blocks_hit(rep, 0, [errw], {}, pages=(sp, dw[0]), scan=True)) == 0)


def h2_ocr_failed_region():
    """FIXR R6 -> FIXP-FIN: ocr_page tra failed_regions (1 cot hong o moi bo doc). Vung do giu NGUYEN anh
    goc (0 pixel doi), cot trai van dich, tieu de bac qua 2 cot (cham vung hong) giu goc, bao rieng, chua 100%."""
    tp = fitz.open().new_page(width=595, height=842)
    tp.insert_text((60, 70), "Wide title spanning both columns of the scanned page here", fontsize=12)
    for k in range(8):
        tp.insert_text((50, 140 + k * 60), f"Left line {k} dose {k}.", fontsize=12)
        tp.insert_text((330, 140 + k * 60), f"Right col {k} unread {k}.", fontsize=12)
    pix = tp.get_pixmap(dpi=150)  # 150 dpi: /tmp tmpfs 512 MB cua VM (kiem cho trong dia)
    from PIL import Image

    img = Image.frombytes("RGB", (pix.w, pix.h), pix.samples)
    f = 150 / 72
    blocks = []
    for b in tp.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(sp["text"] for sp in ln["spans"])
            if t.startswith("Right"):
                continue  # cot phai: OCR hong -> khong co dong nao
            x0, y0, x1, y1 = ln["bbox"]
            blocks.append({"text": t, "bbox": [x0 * f, y0 * f, x1 * f, y1 * f], "conf": 95})
    fr_px = [int(320 * f), 0, int(560 * f), pix.h]
    sd = fitz.open()
    sp_ = sd.new_page(width=595, height=842)
    sp_.insert_image(sp_.rect, pixmap=pix)
    src = os.path.join(D, "h2_failed.pdf")
    sd.save(src, deflate=True)
    import copy

    from app import ocr_engine as OE
    from app import pdf_tools as PT

    warn = W.wmsg("ocr_region_failed", n=1, c="2")
    o_ocr, o_render = OE.ocr_page, PT.pdf_render_page
    OE.ocr_page = lambda im, lang, opts, cmd=None: {
        "blocks": copy.deepcopy(blocks), "warnings": [warn],
        "failed_regions": [{"bbox": fr_px, "column": 2, "reason": "ocr_engine_error"}]}
    PT.pdf_render_page = lambda path, pno, dpi=300: img.copy()
    try:
        tr = CountTr(VI)
        dst = os.path.join(D, "h2_failed-vi.pdf")
        rep = P.translate_pdf_layout(src, dst, tr, dict(OPTS))
    finally:
        OE.ocr_page, PT.pdf_render_page = o_ocr, o_render
    d, s = fitz.open(dst), fitz.open(src)
    txt = d[0].get_text().replace("\n", " ")
    region = fitz.Rect(320, 0, 560, 842)
    check("H2 vung OCR hong: 0 pixel doi trong vung (giu nguyen anh goc)", _px_same(s[0], d[0], region) == 0,
          _px_same(s[0], d[0], region))
    _ann = [a for a in d[0].annots() if a.rect.intersects(region)]
    check("H2 vung hong CO danh dau vang nhin thay (FIXEYE F2)", len(_ann) >= 1, [a.type for a in d[0].annots()])
    check("H2 cot trai VAN DICH (8/8 dong)", all(f"Bản dịch: Left line {k}" in txt for k in range(8)), txt[:400])
    check("H2 tieu de bac qua vung hong: giu goc (khong dich, khong viet de)", "Bản dịch: Wide title" not in txt,
          txt[:200])
    pc = rep["page_coverage"][1]
    check("H2 KHONG giu goc ca trang", not rep.get("dnh_pages") and not pc.get("whole_page_kept"),
          (rep.get("dnh_pages"), pc))
    check("H2 trang chua 100% + ghi vung hong (page_coverage, ocr_failed_regions, pages_not_full)",
          pc["complete"] is False and pc.get("ocr_failed_regions") == 1 and len(rep.get("ocr_failed_regions") or []) == 1
          and 1 in (rep.get("pages_not_full") or []), (pc, rep.get("ocr_failed_regions"), rep.get("pages_not_full")))
    ws = [w for w in rep["warnings"] if "Không đọc được 1 vùng" in w]
    _vi_only = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)  # bo â/ê/ô (co trong tieng Phap)
    check("H2 bao rieng vung hong vi/en/fr", ws and all(not _vi_only.search(W.for_user(ws[0], lg)) and
                                                      W.for_user(ws[0], lg) != ws[0] for lg in ("en", "fr")), rep["warnings"][-6:])
    check("H2 bao rieng tieu de giu goc", any("GIỮ NGUYÊN BẢN GỐC đoạn này" in w for w in rep["warnings"]), rep["warnings"][-6:])
    check("H2 kiem chung ca file 0 loi", not rep["audit"]["errors"], rep["audit"]["errors"])


def h3_invisible_cjk_fit():
    """FIXP-FIN (do that ocr_vlm book_ja_blur_heavy_200): lop chu VO HINH cua dong giu goc tieng Nhat (font
    dung san china-s/Heiti) phai nam trong khung + trong trang. Truoc: make_font do bang Droid Fallback hep
    hon -> span 69..606 pt > trang 595 -> E-OUT-CANVAS -> chot giu goc CA trang. Goi ham THAT."""
    from app import output_audit as OA

    t = "高血圧患者の降圧目標は通常130/80mmHg未満であり、高齢者では140/90mmHg未満と"
    sd = fitz.open()
    sp_ = sd.new_page(width=595.44, height=841.68)
    dd = fitz.open()
    dp = dd.new_page(width=595.44, height=841.68)
    b = {"text": t, "bbox": [69 * 300 / 72 + 8, 248 * 300 / 72, 560 * 300 / 72, 262 * 300 / 72]}
    P._invisible_text(dp, b, t, 72 / 300, 72 / 300)
    x1 = max(s["bbox"][2] for bl in dp.get_text("rawdict")["blocks"] for ln in bl.get("lines", []) for s in ln["spans"])
    check("H3 chu vo hinh CJK trong trang (x1 <= 595)", x1 <= 595.44 + 0.5, x1)
    check("H3 chu vo hinh CJK trong khung dong (x1 <= 562)", x1 <= 562.5, x1)
    errs, _w = OA.audit_page(sp_, dp, 0, None, None, None, all_overlaps=True)
    check("H3 kiem chung trang: 0 E-OUT-CANVAS", not [e for e in errs if e["code"] == "E-OUT-CANVAS"], errs)
    # chu Latin: van nhu cu (khong doi co chu khi vua)
    dp2 = dd.new_page(width=595.44, height=841.68)
    P._invisible_text(dp2, {"bbox": [300, 1000, 2300, 1060]}, "Short line", 72 / 300, 72 / 300)
    sz = [s["size"] for bl in dp2.get_text("rawdict")["blocks"] for ln in bl.get("lines", []) for s in ln["spans"]]
    check("H3 dong Latin ngan: co chu theo chieu cao (khong bi thu nho)", sz and abs(sz[0] - max(4.0, (60 * 72 / 300 + 4) * 0.7)) < 0.2, sz)


# ============================================================ H4 (CI wintest #1, test_e2e tren Windows)
def h4_scan_rerendered_background():
    """Anh scan 3:4 dat tren trang A4 (phu 94% < 95%) -> overlay_ocr_page chen lai nen render ca
    trang + viet chu dich len anh scan. Chot cu coi anh scan la 'hinh minh hoa' -> E-IMAGE-DAMAGED,
    giu goc CA TRANG ('nocand') du dich dung. Doi chung: hinh minh hoa NHO (khong phai anh scan)
    bi viet de tren trang co nen render lai -> VAN bao."""
    import io as _io

    from PIL import Image as _Im
    from PIL import ImageDraw as _Dr

    from app.output_audit import audit_page

    img = _Im.new("RGB", (1200, 1600), "white")
    _Dr.Draw(img).rectangle((80, 100, 700, 130), fill="black")
    buf = _io.BytesIO()
    img.save(buf, format="PNG")
    src = fitz.open()
    sp = src.new_page(width=595, height=842)
    sp.insert_image(sp.rect, stream=buf.getvalue())
    r_img = fitz.Rect(sp.get_image_info()[0]["bbox"])
    check("H4 tai hien: anh scan phu 90-95% trang", 0.90 <= r_img.get_area() / sp.rect.get_area() < 0.95,
          r_img.get_area() / sp.rect.get_area())
    dst = fitz.open()
    dp = dst.new_page(width=595, height=842)
    # giong overlay_ocr_page: nen = anh trang render lai phu CA trang, roi xoa dong + viet dich
    pix = sp.get_pixmap(dpi=150)
    dp.insert_image(dp.rect, pixmap=pix)
    dp.draw_rect(fitz.Rect(38, 70, 360, 92), color=None, fill=(1, 1, 1))
    dp.insert_text((40, 86), "Huyet ap tang trong luc tap the duc.", fontsize=11)
    errs = audit_page(sp, dp, 0, None, None, None, all_overlaps=True)[0]
    check("H4 trang scan nen render lai + chu dich tren anh scan -> KHONG bao E-IMAGE-DAMAGED",
          not any(e["code"] == "E-IMAGE-DAMAGED" for e in errs), errs)
    # doi chung: hinh minh hoa nho (25% trang) tren trang co nen render lai, bi viet de -> VAN bao
    src2 = fitz.open()
    sp2 = src2.new_page(width=595, height=842)
    fig = _Im.new("RGB", (400, 400), (30, 120, 200))
    b2 = _io.BytesIO()
    fig.save(b2, format="PNG")
    sp2.insert_image(fitz.Rect(150, 300, 450, 600), stream=b2.getvalue())
    dst2 = fitz.open()
    dp2 = dst2.new_page(width=595, height=842)
    dp2.insert_image(dp2.rect, pixmap=sp2.get_pixmap(dpi=150))
    dp2.draw_rect(fitz.Rect(160, 400, 440, 440), color=None, fill=(1, 1, 1))
    errs2 = audit_page(sp2, dp2, 0, None, None, None, all_overlaps=True)[0]
    check("H4 doi chung: hinh minh hoa nho bi xoa/viet de -> VAN bao E-IMAGE-DAMAGED",
          any(e["code"] == "E-IMAGE-DAMAGED" for e in errs2), errs2)


def h5_scan_tiled_strips():
    """Trang scan = 12 dai anh ghep phu kin trang (may scan luu kieu dai; bia sach that 1.pdf: 20
    dai), nen anh goc giu nguyen + chu dich viet len -> KHONG phai hong hinh (truoc: moi doan cham
    dai -> giu goc, 0% dich). Doi chung: dai chi phu NUA trang (khong phai trang scan) -> VAN bao."""
    import io as _io

    from PIL import Image as _Im

    from app.output_audit import audit_page

    def _mk(nstrip, cover):
        src = fitz.open()
        sp = src.new_page(width=595, height=842)
        for k in range(nstrip):
            im = _Im.new("RGB", (600, 70), (250, 250, 250) if k % 2 else (240, 240, 235))
            b = _io.BytesIO()
            im.save(b, format="JPEG", quality=85)
            y0, y1 = 842 * cover * k / nstrip, 842 * cover * (k + 1) / nstrip
            sp.insert_image(fitz.Rect(0, y0, 595, y1), stream=b.getvalue())
        dst = fitz.open()
        dst.insert_pdf(src)
        dp = dst[0]
        dp.draw_rect(fitz.Rect(40, 100, 400, 125), color=None, fill=(1, 1, 1))
        dp.insert_text((42, 118), "Suy tim anh huong that trai.", fontsize=12)
        return audit_page(sp, dp, 0, None, None, None, all_overlaps=True)[0]

    e1 = _mk(12, 1.0)
    check("H5 trang scan 12 dai phu kin + chu dich -> KHONG bao E-IMAGE-DAMAGED",
          not any(e["code"] == "E-IMAGE-DAMAGED" for e in e1), e1)
    e2 = _mk(6, 0.5)
    check("H5 doi chung: dai chi phu nua trang bi viet de -> VAN bao E-IMAGE-DAMAGED",
          any(e["code"] == "E-IMAGE-DAMAGED" for e in e2), e2)


guard("A1", a1_junk)
guard("A2/A3", a2_control_and_figure)
guard("A4", a4_tofu)
guard("A5", a5_multipage_outline)
guard("B", b_gate)
guard("D", d_bilingual)
guard("E1", e_merged_block_not_overlap)
guard("E2", e_block_level_keep)
guard("E3", e_table_page)
guard("F1", f1_image_lost_unlocated)
guard("F2", f2_tofu_unlocated)
guard("F3", f3_lost_paragraph)
guard("F4", f4_scan_block)
guard("F5", f5_scan_low_region)
guard("G1", g_snap_toc_number)
guard("H1", h1_pixel_fine_hit)
guard("H2", h2_ocr_failed_region)
guard("H3", h3_invisible_cjk_fit)
guard("H4", h4_scan_rerendered_background)
guard("H5", h5_scan_tiled_strips)
shutil.rmtree(D, ignore_errors=True)
print(f"PASSED {PASSED}/{PASSED + len(FAILS)}")
if FAILS:
    print("FAILS:", FAILS)
    sys.exit(1)
