"""PREP-11 (1.6.8, 0b trang SCAN): ban ghi cau truc Word cho trang scan (don vi OCR -> ban ghi doan), MAC DINH TAT.
Ham THAT: translate_pdf_layout (trang scan that tao tu anh: tieu de, 2 doan, so trang, 1 hinh ve), Tesseract that,
para_record.build_scan_page, word_flow.build_docx/check_docx. Bo dich gia (dao tu viet hoa, khong mang).
Kiem: S1 mac dinh khong ghi; S2 bat -> trang scan co ban ghi (scan=True); S3 trans_text = DUNG chu HIEN da ve (khong
lay lop chu an tim kiem, khong thieu chu tran khung); S4 moi don vi OCR co 1 ban ghi, moi chu OCR goc co trong ho so;
S5 hinh ve -> vat the image, chu khong nam trong hinh; S6 PDF dich GIONG HET khi bat/tat (chi ghi); S7 dich trong ->
giu goc: ban ghi kept, co vang dung nhu PDF; S8 Word: check_docx C1..C7 dat; S9 so trang -> header_footer.
Chay: python tests/test_ws_scan.py ; SD_SRC=<cay cu> -> phai FAIL."""
import json
import os
import re
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import pdf_translate as P  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:600], flush=True)


KEEP = re.compile(r"(<\s*/?\s*b\s*\d+\s*>|__SDF?\d+__)", re.I)


def fake(p):
    return re.sub(r"\b[^\W\d_]{3,}\b", lambda m: m.group(0)[::-1].upper(), p)


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}
    empty_for = ()

    def translate_paragraph(self, t, src, dst, glossary=None, specialty="general"):
        if any(w in t for w in self.empty_for):
            return ""  # -> giu goc + vang (dich loi)
        return "".join(p if KEEP.fullmatch(p or "") else fake(p) for p in KEEP.split(t))

    def translate_text(self, t, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(t, src, dst)


def _font(sz):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
              "C:/Windows/Fonts/times.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, sz)
    return ImageFont.load_default()


TITLE = "Chapter Four Complement System"
P1 = ["The complement system is a group of plasma proteins that", "work together to destroy invading bacteria and help",
      "antibodies clear immune complexes from the blood."]
P2 = ["Macrophages engulf particles coated with fragments and", "release signals that recruit more white cells to the site."]


def make_scan(path):
    W, H = 1700, 2200  # 200 dpi A-ish
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    d.text((200, 150), TITLE, font=_font(56), fill=0)
    y = 330
    for ln in P1:
        d.text((200, y), ln, font=_font(38), fill=0)
        y += 58
    # hinh ve (so do khong chu)
    d.rectangle((420, 620, 1280, 1180), outline=0, width=6)
    d.ellipse((560, 720, 860, 1020), outline=0, width=5)
    d.line((860, 870, 1180, 870), fill=0, width=5)
    d.polygon([(1180, 840), (1240, 870), (1180, 900)], fill=0)
    y = 1300
    for ln in P2:
        d.text((200, y), ln, font=_font(38), fill=0)
        y += 58
    d.text((200, 2080), "Immunology Notes 127", font=_font(34), fill=0)
    doc = fitz.open()
    pg = doc.new_page(width=W * 72 / 200, height=H * 72 / 200)
    import io
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=92)
    pg.insert_image(pg.rect, stream=b.getvalue())
    doc.save(path)


def run(tmp, name, ws, tr):
    src = os.path.join(tmp, "scan.pdf")
    if not os.path.exists(src):
        make_scan(src)
    od = os.path.join(tmp, name)
    os.makedirs(od, exist_ok=True)
    o = {"src_lang": "en", "dst_lang": "vi", "overwrite": True}
    if ws:
        o["word_struct_dir"] = od
    out = os.path.join(od, "scan_vi.pdf")
    rep = P.translate_pdf_layout(src, out, tr, o)
    sp = os.path.join(od, "scan_vi.sdstruct.json")
    return out, (json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else None), rep


def nows(s):
    return re.sub(r"\s", "", s or "")


def main():
    tmp = os.path.join(os.environ.get("SD_SCRATCH") or tempfile.gettempdir(), "t_ws_scan")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    out0, st0, rep0 = run(tmp, "off", False, Tr())
    check("S1 mac dinh TAT: khong co .sdstruct.json, report khong co para_records",
          st0 is None and not (rep0 or {}).get("para_records"), (st0 is not None, list((rep0 or {}).keys())[:40]))
    out1, st1, rep1 = run(tmp, "on", True, Tr())
    pg = ((st1 or {}).get("pages") or {}).get("1") or {}
    recs = pg.get("records") or []
    check("S2 bat: trang scan co ban ghi (scan=True)", st1 is not None and pg.get("scan") is True and len(recs) >= 4,
          (st1 is not None, pg.get("scan"), len(recs), (rep1 or {}).get("word_struct_errors")))
    if not recs:
        return
    # S3: trans_text = dung chu HIEN da ve trong pham vi ban ghi, khong co chu cua lop an
    dp = fitz.open(out1)[0]
    vis = "".join(c["c"] for bl in dp.get_text("rawdict")["blocks"] for ln in bl.get("lines", [])
                  for sp in ln["spans"] if sp.get("alpha", 255) != 0 for c in sp["chars"])
    hid = "".join(c["c"] for bl in dp.get_text("rawdict")["blocks"] for ln in bl.get("lines", [])
                  for sp in ln["spans"] if sp.get("alpha", 255) == 0 for c in sp["chars"])
    tr_all = "".join(r["trans_text"] for r in recs if r.get("trans_from") == "drawn_center")
    check("S3a chu Word = DUNG chu HIEN tren trang (so ky tu bang nhau, lop an tim kiem khong bi tinh)",
          nows(tr_all) and sorted(nows(tr_all)) == sorted(nows(vis)), (len(nows(tr_all)), len(nows(vis)), len(nows(hid))))
    bad = [(r["src_text"][:50], r["trans_text"][:60]) for r in recs if r["status"] == "translated"
           and nows(fake(r["src_text"])) != nows(r["trans_text"])]
    check("S3b moi ban ghi da dich = DUNG ban dich cua chinh chu goc (khong thieu chu tran khung, khong lan chu don vi ke)",
          not bad, bad[:4])
    check("S3c khong co chu hien nao vo chu (stray_chars = 0)", pg.get("stray_chars") == 0, pg.get("stray_chars"))
    # S4: moi tu goc OCR co mat
    src_all = " ".join(r["src_text"] for r in recs)
    want = [w for w in re.findall(r"[A-Za-z]{4,}", TITLE + " " + " ".join(P1 + P2))]
    miss = [w for w in want if w not in src_all]
    check("S4 moi tu goc (OCR) co trong ho so (<= 1 tu OCR doc khac)", len(miss) <= 1, miss)
    ids = [r["id"] for r in recs]
    check("S4b id ban ghi duy nhat", len(ids) == len(set(ids)), ids)
    objs = pg.get("objects") or []
    imgs = [o for o in objs if o.get("kind") == "image"]
    fig = (420 * 72 / 200, 620 * 72 / 200, 1280 * 72 / 200, 1180 * 72 / 200)
    hit = [o for o in imgs if o["bbox"][0] <= fig[0] + 6 and o["bbox"][1] <= fig[1] + 6 and o["bbox"][2] >= fig[2] - 6
           and o["bbox"][3] >= fig[3] - 6 and (o["bbox"][2] - o["bbox"][0]) < 1.4 * (fig[2] - fig[0])]
    check("S5 hinh ve -> 1 vat the image dung vung hinh", len(imgs) == 1 and hit, (imgs, fig, pg.get("scan_figure_error")))
    check("S5b khong chu nao nam trong vung hinh", not any(
        r["bbox"][0] >= fig[0] and r["bbox"][2] <= fig[2] and r["bbox"][1] >= fig[1] and r["bbox"][3] <= fig[3] for r in recs))
    roles = {r["src_text"].strip(): r["role"] for r in recs}
    hf = [v for k, v in roles.items() if "127" in k]
    check("S9 dong chan trang 'Immunology Notes 127' -> header_footer", hf == ["header_footer"], roles)
    ti = [r for r in recs if "Complement" in r["src_text"] and "Chapter" in r["src_text"]]
    check("S9b tieu de -> heading", ti and ti[0]["role"] == "heading", [(r["role"], r["src_text"][:30]) for r in ti])
    # S6: PDF dich giong het khi bat/tat
    a = [p.get_text("rawdict") for p in fitz.open(out0)]
    b = [p.get_text("rawdict") for p in fitz.open(out1)]
    pix0 = fitz.open(out0)[0].get_pixmap(dpi=60).samples
    pix1 = fitz.open(out1)[0].get_pixmap(dpi=60).samples
    check("S6 PDF dich giong het khi bat/tat ban ghi Word (chu + anh)", json.dumps(a, default=str) == json.dumps(b, default=str)
          and pix0 == pix1)
    # S7: dich trong cho doan 2 -> giu goc, ban ghi kept, co vang tu PDF
    t2 = Tr()
    t2.empty_for = ("Macrophages",)
    out2, st2, rep2 = run(tmp, "kept", True, t2)
    r2 = ((st2 or {}).get("pages") or {}).get("1", {}).get("records") or []
    kp = [r for r in r2 if "Macrophages" in r["src_text"]]
    check("S7 dich loi -> ban ghi kept, trans_text = chu OCR goc, co co vang (giong PDF)",
          kp and kp[0]["status"] == "kept" and nows(kp[0]["trans_text"]) == nows(kp[0]["src_text"]) and kp[0]["flag_rects"]
          and not kp[0]["kept_unflagged"], [(r["status"], r["flags"], r["src_text"][:40]) for r in kp])
    # S7b (loi PDF bat duoc 2026-12-04): dong GIU ANH GOC phai co vang giu-goc DUNG dong do, dong dich ke ben khong
    pk = fitz.open(out2)[0]
    l1 = next((r for r in r2 if r["src_text"].startswith("Macrophages")), None)
    l2 = next((r for r in r2 if r["src_text"].startswith("release")), None)
    kann = [a.rect for a in pk.annots() if "gốc" in (a.info.get("content") or "")]

    def _cov(rr, b):
        x = max(0, min(rr.x1, b[2]) - max(rr.x0, b[0])) * max(0, min(rr.y1, b[3]) - max(rr.y0, b[1]))
        return x / max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    check("S7b PDF: vang 'giu nguyen ban goc' nam DUNG dong giu goc (khong roi sang dong dich ke ben)",
          l1 and l2 and any(_cov(a, l1["bbox"]) >= 0.6 for a in kann) and not any(_cov(a, l2["bbox"]) >= 0.6 for a in kann),
          (kann, l1 and l1["bbox"], l2 and l2["bbox"]))
    # S8: Word
    from app import word_flow as WF
    sp1 = os.path.join(tmp, "on", "scan_vi.sdstruct.json")
    dx = os.path.join(tmp, "on", "scan_vi.docx")
    WF.build_docx(sp1, out1, dx, {"lang": "vi"})
    res = WF.check_docx(sp1, dx, "vi", pdf_path=out1)
    badc = {k: v for k, v in res.items() if not v[0]}
    check("S8 Word tu trang scan: check_docx C0..C7 dat", os.path.exists(dx) and not badc, badc)
    sp2 = os.path.join(tmp, "kept", "scan_vi.sdstruct.json")
    dx2 = os.path.join(tmp, "kept", "scan_vi.docx")
    WF.build_docx(sp2, out2, dx2, {"lang": "vi"})
    res2 = WF.check_docx(sp2, dx2, "vi", pdf_path=out2)
    badc2 = {k: v for k, v in res2.items() if not v[0]}
    check("S8b Word co doan giu goc: check_docx dat (doan giu goc co vang trong Word)", not badc2, badc2)

    s10(tmp)


def s10(tmp):
    """S10: cho GIU ANH GOC khong vang (so app coi khong can dich; chu OCR chua ai kiem) -> Word dung ANH CAT, khong
    ghi chu OCR. Goi THAT para_record.build_scan_page + word_flow.build_docx tren 1 trang PDF that (anh + chu ve)."""
    from app import para_record as PR
    from app import word_flow as WF
    from docx import Document
    import io
    im = Image.new("RGB", (850, 1100), "white")
    dr = ImageDraw.Draw(im)
    dr.text((100, 300), "70.000", font=_font(30), fill="black")
    dr.text((100, 500), "12.000", font=_font(30), fill="black")
    b = io.BytesIO()
    im.save(b, "PNG")
    pdf = os.path.join(tmp, "s10.pdf")
    doc = fitz.open()
    pg = doc.new_page(width=425, height=550)
    pg.insert_image(pg.rect, stream=b.getvalue())
    pg.insert_textbox(fitz.Rect(50, 60, 380, 120), "Phan dich cua doan van ban nay dai hon mot chut de kiem tra.",
                      fontsize=10)
    doc.save(pdf)
    doc = fitz.open(pdf)
    plan = [{"block": {"bbox": (50, 60, 380, 90)}, "kind": "prose", "src": ["Doan goc mot", "doan goc hai"],
             "lines": [[50, 60, 380, 72], [50, 76, 380, 90]]},
            {"block": {"bbox": (50, 150, 85, 162)}, "kind": "line", "src": ["0.000"], "lines": [[50, 150, 85, 162]]},
            {"block": {"bbox": (50, 250, 85, 262)}, "kind": "line", "src": ["12.000"], "lines": [[50, 250, 85, 262]]}]
    rep = {"_ws_on": True, "_flag_marks": {0: [((50, 250, 85, 262), "ocr_num")]}}
    recs = PR.build_scan_page(rep, 0, doc[0], plan, im)
    meta = rep["word_struct"][1]
    by = {r["src_text"]: r for r in recs}
    crops = {o.get("scan_kept_crop") for o in meta["objects"]}
    check("S10 so giu anh goc KHONG vang ('0.000' OCR doc sai '70.000') -> anh cat; so giu goc CO vang -> chu + vang",
          by["0.000"].get("word_as_image") and by["0.000"]["id"] in crops and not by["12.000"].get("word_as_image")
          and by["12.000"]["flag_rects"], [(r["src_text"], r["status"], r.get("word_as_image"), r["flags"]) for r in recs])
    meta = dict(meta)
    meta["records"] = recs
    sp = os.path.join(tmp, "s10.sdstruct.json")
    json.dump({"version": 1, "source": pdf, "pages": {"1": meta}}, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
    dx = os.path.join(tmp, "s10.docx")
    WF.build_docx(sp, pdf, dx, {"lang": "vi"})
    wt = " ".join(WF.dump_text(dx, "vi"))
    res = WF.check_docx(sp, dx, "vi", pdf_path=pdf)
    nimg = len(Document(dx).inline_shapes)
    check("S10b Word: KHONG co chu OCR chua kiem '0.000', co anh cat; '12.000' (vang) la chu; check_docx dat",
          "0.000" not in wt.replace("12.000", "") and "12.000" in wt and nimg >= 1
          and all(v[0] for v in res.values()), (wt[:200], nimg, {k: v for k, v in res.items() if not v[0]}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("khong loi bat ngo", False, e)
    np_ = sum(1 for _n, ok in R if ok)
    print(json.dumps({"pass": np_, "fail": len(R) - np_}))
    sys.exit(0 if R and np_ == len(R) else 1)
