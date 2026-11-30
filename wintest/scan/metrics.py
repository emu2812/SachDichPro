"""Tinh chi so cho 2 nhanh (ours / hybrid). python metrics.py ours hybrid
Doc raw/<arm>/<name>.json + .pdf, raw/regions.json (hop mo hinh 300 dpi),
pages/<name>.gt.json (trang tong hop). Ghi raw/metrics.json + in bang."""
import json
import os
import re
import sys

import fitz
import numpy as np

H = os.environ.get("WT_SCAN", os.path.join(os.environ.get("WINTEST_OUT", "wintest_out"), "scan"))
SRC = {n: f"{H}/pages/{n}.pdf" for n in ("1", "cover_300", "interior_200", "interior_300", "real_book", "real_book_scan300")}
for n in ("syn_twocol", "syn_table", "syn_formula", "syn_figure", "syn_cjk_zh", "syn_cjk_zh_srczh"):
    SRC[n] = f"{H}/pages/{n}.pdf"
REG = json.load(open(f"{H}/raw/regions.json"))
PROT = {"figure", "isolate_formula", "formula_caption", "abandon"}
RDPI = 100
K = RDPI / 300.0


def raster(page):
    pix = page.get_pixmap(dpi=RDPI)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(np.int16)


def visible_lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            sp = l["spans"]
            if not sp or sp[0].get("alpha", 255) == 0:
                continue
            t = "".join(s["text"] for s in sp).strip()
            if t:
                out.append((t, fitz.Rect(l["bbox"])))
    return out


def is_junk(t):
    sym = sum(1 for c in t if not (c.isalnum() or c.isspace()))
    return (not re.search(r"[^\W\d_]{3,}", t) and not re.fullmatch(r"[\d\s.,:/-]+", t)) or sym > 0.4 * len(t)


def page_metrics(name, arm, pno, src_pg, out_pg, scale_pt_per_px):
    key = f"{name.replace('_srczh', '')}_p{pno+1}" if name != "real_book_scan300" else f"real_book_p{pno+1}"
    regs = REG.get(key, {}).get("regions", [])
    gtp = f"{H}/pages/{name}.gt.json"
    gt = json.load(open(gtp)) if os.path.exists(gtp) else None
    a, b = raster(src_pg), raster(out_pg)
    h = min(a.shape[0], b.shape[0]); w = min(a.shape[1], b.shape[1])
    diff = (np.abs(a[:h, :w] - b[:h, :w]).max(axis=2) > 48)
    vis = visible_lines(out_pg)
    m = {"visible_lines": len(vis), "junk_lines": sum(is_junk(t) for t, _ in vis),
         "junk": [t for t, _ in vis if is_junk(t)][:12]}
    boxes = [(r["cls"], r["bbox"]) for r in regs if r["cls"] in PROT or r["cls"] == "table"]
    if gt:
        boxes += [("GT_" + r["cls"], r["bbox"]) for r in gt["regions"]]
    res = {}
    for cls, bb in boxes:
        x0, y0, x1, y1 = [int(round(v * K)) for v in bb]
        x0, y0 = max(0, x0), max(0, y0)
        px = int(diff[y0:y1, x0:x1].sum())
        tot = max(1, (y1 - y0) * (x1 - x0))
        rpt = fitz.Rect(bb[0] * scale_pt_per_px, bb[1] * scale_pt_per_px, bb[2] * scale_pt_per_px, bb[3] * scale_pt_per_px)
        nl = sum(1 for t, r in vis if (r & rpt).get_area() > 0.3 * max(1e-6, r.get_area()))
        g = "table" if "table" in cls else cls
        e = res.setdefault(g, {"boxes": 0, "changed_px": 0, "area_px": 0, "visible_lines_written": 0})
        e["boxes"] += 1; e["changed_px"] += px; e["area_px"] += tot; e["visible_lines_written"] += nl
    m["regions"] = res
    return m


def order_metrics(name, cap):
    gtp = f"{H}/pages/{name}.gt.json"
    if not os.path.exists(gtp) or not cap:
        return None
    gt = json.load(open(gtp))["lines"]
    seq = []
    for blk in cap[0]["blocks"]:
        bx = blk["bbox"]; a = max(1.0, (bx[2] - bx[0]) * (bx[3] - bx[1]))
        best, bs = None, 0.0
        for i, g in enumerate(gt):
            gb = g["bbox"]
            iw = min(bx[2], gb[2]) - max(bx[0], gb[0]); ih = min(bx[3], gb[3]) - max(bx[1], gb[1])
            f = max(0, iw) * max(0, ih) / a
            if f > bs:
                best, bs = i, f
        if best is not None and bs >= 0.3:
            seq.append(best)
    breaks = sum(1 for x, y in zip(seq, seq[1:]) if y < x)
    inv = sum(1 for i in range(len(seq)) for j in range(i + 1, len(seq)) if seq[j] < seq[i])
    n = len(seq)
    return {"matched": n, "gt_lines": len(gt), "order_breaks": breaks,
            "kendall_inversions": inv, "kendall_norm": round(inv / max(1, n * (n - 1) / 2), 3)}


def main(arms):
    allm = {}
    for arm in arms:
        for name, src in SRC.items():
            jp = f"{H}/raw/{arm}/{name}.json"
            if not os.path.exists(jp):
                continue
            try:
                j = json.load(open(jp))
            except Exception as e:  # noqa: BLE001
                allm[f"{arm}/{name}"] = {"error": str(e)}
                continue
            sd, od = fitz.open(src), fitz.open(f"{H}/raw/{arm}/{name}.pdf")
            pages = []
            for i in range(len(sd)):
                sc = sd[i].rect.width / (sd[i].rect.width * 300 / 72)
                pages.append(page_metrics(name, arm, i, sd[i], od[i], sc))
            allm[f"{arm}/{name}"] = {
                "sec": j["sec"], "peak_rss_mb": j["peak_rss_mb"], "peak_child_rss_mb": j.get("peak_child_rss_mb"),
                "translated": j["translated_blocks"], "kept": j["skipped_blocks"],
                "failure_reasons": j["failure_reasons"], "layout": j.get("layout"),
                "ocr_lines": sum(len(c["blocks"]) for c in j["captured"]),
                "order": order_metrics(name, j["captured"]), "pages": pages}
    json.dump(allm, open(f"{H}/raw/metrics.json", "w"), ensure_ascii=False, indent=1)
    for k, v in allm.items():
        if "error" in v:
            print(k, v); continue
        pr = {g: (e["changed_px"], e["visible_lines_written"]) for p in v["pages"] for g, e in p["regions"].items()}
        print(f"{k:28s} tr={v['translated']:3d} kept={v['kept']:3d} ocr={v['ocr_lines']:3d} "
              f"junk={sum(p['junk_lines'] for p in v['pages'])} vis={sum(p['visible_lines'] for p in v['pages'])} "
              f"prot(px,lines)={pr} order={v['order'] and (v['order']['order_breaks'], v['order']['kendall_norm'])} "
              f"sec={v['sec']} rss={v['peak_rss_mb']}/{v['peak_child_rss_mb']}")


if __name__ == "__main__":
    main(sys.argv[1:])
