"""Do do "giong goc" (faithfulness) cua 1 file dich so voi file goc.
python metrics_b.py <name> <tag> [page]  -> JSON (stdout). tag = <arm>_<name>_f<factor>
Moi so lieu tinh tu chinh 2 file PDF (khong doc bao cao cua app).
"""
import json
import os
import re
import sys

import fitz
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
name, tag = sys.argv[1], sys.argv[2]
pno = int(sys.argv[3]) if len(sys.argv) > 3 else 0
SRC = os.path.join(HERE, "inputs", name + ".pdf")
OUTD = os.environ.get("WT_DIG_OUT", os.path.join(HERE, "out"))
OUT = os.path.join(OUTD, tag + ".pdf")
VI_CH = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹáàãéèíìóòõúùýĂÂĐÊÔƠƯ]", re.I)
DPI = 150
Z = DPI / 72.0
SERIF = ("times", "serif", "roman", "georgia", "garamond", "cambria", "minion")


def render(page, dpi):
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(float)


def lines_of(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            sp = [s for s in ln["spans"] if s["text"].strip()]
            if not sp:
                continue
            txt = "".join(s["text"] for s in ln["spans"])
            big = max(sp, key=lambda s: len(s["text"]))
            out.append({"bbox": fitz.Rect(ln["bbox"]), "text": txt, "size": max(s["size"] for s in sp),
                        "font": big["font"]})
    return out


def regions_of(page):
    """Vung chu goc: block PyMuPDF, gop cac block 1 dong lien tiep cung le trai (doan)."""
    bl = sorted([fitz.Rect(x[:4]) for x in page.get_text("blocks") if x[6] == 0 and x[4].strip()],
                key=lambda r: (round(r.x0), r.y0))
    out = []
    for r in bl:
        if out and abs(out[-1].x0 - r.x0) < 1.5 and 0 <= r.y0 - out[-1].y1 < 0.45 * r.height:
            out[-1] = out[-1] | r
        else:
            out.append(fitz.Rect(r))
    return out


def blur(a, s):
    k = np.exp(-0.5 * (np.arange(-3 * s, 3 * s + 1) / s) ** 2)
    k /= k.sum()
    a = np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 0, a)
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 1, a)


def ssim(x, y):
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    mx, my = blur(x, 1.5), blur(y, 1.5)
    sxx = blur(x * x, 1.5) - mx * mx
    syy = blur(y * y, 1.5) - my * my
    sxy = blur(x * y, 1.5) - mx * my
    m = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    return float(m.mean())


src = fitz.open(SRC)[pno]
dst = fitz.open(OUT)[pno]
H = src.rect.height
slines, dlines = lines_of(src), lines_of(dst)
sreg = regions_of(src)
vlines = [ln for ln in dlines if VI_CH.search(ln["text"])]

# 1) co chu
ratios = []
fam_ok = 0
for ln in vlines:
    c = (ln["bbox"].tl + ln["bbox"].br) / 2
    cand = [s for s in slines if min(s["bbox"].x1, ln["bbox"].x1) - max(s["bbox"].x0, ln["bbox"].x0) > 0] or slines
    best = min(cand, key=lambda s: abs((s["bbox"].y0 + s["bbox"].y1) / 2 - c.y))
    ratios.append(ln["size"] / best["size"])
    fam_ok += int(any(h in best["font"].lower() for h in SERIF) == any(h in ln["font"].lower() for h in SERIF))

# 2) vung: gan dong dich vao vung goc (chua tam, hoac vung gan nhat phia tren cung cot)
assign = {}
for ln in vlines:
    c = (ln["bbox"].tl + ln["bbox"].br) / 2
    hit = [i for i, r in enumerate(sreg) if fitz.Rect(r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2).contains(c)]
    if not hit:
        above = [i for i, r in enumerate(sreg) if r.y0 <= c.y and min(r.x1, ln["bbox"].x1) - max(r.x0, ln["bbox"].x0) > 0]
        hit = [max(above, key=lambda i: sreg[i].y1)] if above else []
    if hit:
        assign.setdefault(hit[0], fitz.Rect(ln["bbox"]))
        assign[hit[0]] |= ln["bbox"]
ious = []
for i, u in assign.items():
    r = sreg[i]
    inter = (u & r).get_area()
    ious.append(inter / max(1e-6, u.get_area() + r.get_area() - inter))

a, b = render(src, DPI), render(dst, DPI)
mask = np.zeros_like(a, bool)
for r in sreg:
    x0, y0, x1, y1 = (int(v * Z) for v in (r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2))
    mask[max(0, y0):y1, max(0, x0):x1] = True
ink_out = int(((b < 160) & (a >= 160) & ~mask).sum())

# 3) chong lan
drw = []
for d in src.get_drawings():
    r = fitz.Rect(d["rect"])
    if r.height < 1:
        r.y0, r.y1 = r.y0 - 0.5, r.y1 + 0.5
    if r.width < 1:
        r.x0, r.x1 = r.x0 - 0.5, r.x1 + 0.5
    drw.append(r)
imgs = [fitz.Rect(i["bbox"]) for i in src.get_image_info()]
_body = float(np.median([s["size"] for s in slines]))
hf_src = [s for s in slines if (s["bbox"].y1 <= H * 0.10 or s["bbox"].y0 >= H * 0.90) and s["size"] <= _body * 1.15]
ov = {"text_text": 0, "text_drawing": 0, "text_image": 0, "text_headerfooter": 0, "off_page": 0, "samples": []}
for i in range(len(dlines)):
    for j in range(i + 1, len(dlines)):
        p, q = dlines[i]["bbox"], dlines[j]["bbox"]
        r = p & q
        if r.is_empty:
            continue
        sm = min(p.get_area(), q.get_area())
        if sm > 0 and r.get_area() > 0.15 * sm:
            # cap tu/mau cua phan so goc (giu nguyen) khong tinh
            if not (VI_CH.search(dlines[i]["text"]) or VI_CH.search(dlines[j]["text"])):
                continue
            ov["text_text"] += 1
            ov["samples"].append((dlines[i]["text"][:25], dlines[j]["text"][:25]))
for ln in vlines:
    r = ln["bbox"]
    # bbox dong chu gom ca khoang advance: co 0.5pt moi phia de chu CHAM
    # sat duong ke (khong de len) khong bi tinh la chong lan.
    r = fitz.Rect(r.x0 + 0.5, r.y0 + 0.5, r.x1 - 0.5, r.y1 - 0.5)
    for d in drw:
        if (r & d).get_area() > 1 and not d.contains(r):
            ov["text_drawing"] += 1
            ov["samples"].append(("drw", ln["text"][:25]))
    for im in imgs:
        if (r & im).get_area() > 1:
            ov["text_image"] += 1
    for h in hf_src:
        hb = h["bbox"]
        c = (ln["bbox"].tl + ln["bbox"].br) / 2
        own = fitz.Rect(hb.x0 - 2, hb.y0 - 2, max(hb.x1, ln["bbox"].x1) + 2, hb.y1 + 2).contains(c)
        if not own and (r & hb).get_area() > 1:
            ov["text_headerfooter"] += 1
    if r.x0 < 0 or r.y0 < 0 or r.x1 > dst.rect.width or r.y1 > dst.rect.height:
        ov["off_page"] += 1
ov_total = sum(v for k, v in ov.items() if k != "samples")

# 4) giong hinh (SSIM tren anh 50 dpi lam mo - so bo cuc, khong so chu)
sa, sb = render(src, 50), render(dst, 50)
lay_ssim = ssim(blur(sa, 2), blur(sb, 2))
left_ok = sum(1 for ln in vlines if any(abs(ln["bbox"].x0 - s["bbox"].x0) <= 2 for s in slines))

# 5) header/footer + tieu de bang
hf_kept = []
for h in hf_src:
    hb = h["bbox"]
    # dai header: tu x0 manh toi mep phai trang (ban dich co the dai ra sang phai)
    band = fitz.Rect(hb.x0 - 1, hb.y0 - 1.5, hb.x1 + 1, hb.y1 + 1.5)
    outl = [ln for ln in dlines if band.intersects(ln["bbox"]) and abs(ln["bbox"].x0 - hb.x0) < 2]
    t_out = " ".join(ln["text"] for ln in outl)
    folio = bool(re.fullmatch(r"[\s\dIVXLCivxlc.\-–]+", h["text"]))
    inside = all(ln["bbox"].y0 >= hb.y0 - 1.5 and ln["bbox"].y1 <= hb.y1 + 1.5 for ln in outl)
    if folio:
        ok = re.sub(r"\s+", "", t_out) == re.sub(r"\s+", "", h["text"])
    else:
        ok = bool(VI_CH.search(t_out)) and inside
    hf_kept.append({"src": h["text"], "out": re.sub(r"\s+", " ", t_out).strip(), "folio": folio,
                    "in_band": inside, "kept": ok})
res = {"page": name, "pno": pno, "tag": tag,
       "size_ratio_median": round(float(np.median(ratios)), 3) if ratios else None,
       "size_ratio_min": round(min(ratios), 3) if ratios else None,
       "lines_below_70pct": sum(1 for r in ratios if r < 0.7),
       "iou_median": round(float(np.median(ious)), 3) if ious else None,
       "iou_min": round(min(ious), 3) if ious else None,
       "ink_outside_text_boxes_px@150": ink_out,
       "overlaps_total": ov_total, "overlaps": ov,
       "layout_ssim": round(lay_ssim, 4),
       "src_lines": len(slines), "out_lines": len(dlines), "vn_lines": len(vlines),
       "left_align_match": f"{left_ok}/{len(vlines)}",
       "font_family_match": f"{fam_ok}/{len(vlines)}",
       "header_footer": hf_kept, "hf_kept": sum(h["kept"] for h in hf_kept), "hf_total": len(hf_kept)}
if name == "table_page":
    tl = [ln for ln in vlines if 80 < (ln["bbox"].y0 + ln["bbox"].y1) / 2 < 102]
    res["table_title_size_ratio"] = round(max(ln["size"] for ln in tl) / 11.0, 3) if tl else None
    res["table_title_lines"] = len(tl)


# Do deu co chu trong nhom kieu: nhom dong dich theo co goc gan nhat;
# nhom lon nhat (nhieu dong nhat) -> khoang co chu / trung vi.
from collections import defaultdict as _dd  # noqa: E402

_grp = _dd(list)
for ln in vlines:
    c = (ln["bbox"].tl + ln["bbox"].br) / 2
    cand = [s for s in slines if min(s["bbox"].x1, ln["bbox"].x1) - max(s["bbox"].x0, ln["bbox"].x0) > 0] or slines
    best = min(cand, key=lambda s: abs((s["bbox"].y0 + s["bbox"].y1) / 2 - c.y))
    _grp[round(best["size"] * 2) / 2].append(ln["size"])
if _grp:
    _g = max(_grp.values(), key=len)
    res["uniformity"] = {"group_lines": len(_g), "size_min": round(min(_g), 2),
                         "size_max": round(max(_g), 2),
                         "spread_pct": round(100 * (max(_g) - min(_g)) / float(np.median(_g)), 1)}

if name == "formula_page":
    # Cong thuc noi dong: tim trong file dich chuoi ky tu lien tiep giong goc, voi
    # ky tu nghieng van nghieng va chi so (co < 85% ky tu goc) van NHO + LECH baseline.
    truth = json.load(open(os.path.join(HERE, "inputs", "truth.json")))["formula_page"]["inline"]

    def rawchars(page):
        out = []
        for bb in page.get_text("rawdict")["blocks"]:
            for ln in bb.get("lines", []):
                for sp in ln["spans"]:
                    for c in sp["chars"]:
                        if c["c"].strip():
                            out.append((c["c"], bool(sp["flags"] & 2) or "Italic" in sp["font"], sp["size"],
                                        c["origin"][1], fitz.Rect(c["bbox"])))
        return out

    sc, dc = rawchars(src), rawchars(dst)
    inl = []
    for r in truth:
        rr = fitz.Rect(r)
        f = [c for c in sc if rr.contains((c[4].tl + c[4].br) / 2)]
        base = max(c[2] for c in f)
        ok = False
        for k in range(len(dc) - len(f) + 1):
            seg = dc[k:k + len(f)]
            if any(a[0] != b[0] for a, b in zip(f, seg)):
                continue
            bsz = max(c[2] for c in seg)
            boy = [c[3] for c in seg if c[2] >= bsz * 0.85][0]
            good = True
            for a, b in zip(f, seg):
                if a[1] and not b[1]:
                    good = False
                if a[2] < base * 0.85 and not (b[2] < bsz * 0.85 and b[3] - boy > 0.3):
                    good = False
            if good:
                ok = True
                break
        inl.append({"src": "".join(c[0] for c in f), "intact": ok})
    res["inline_formulas"] = inl
    res["inline_intact"] = sum(x["intact"] for x in inl)
print(json.dumps(res, ensure_ascii=False, indent=1))
