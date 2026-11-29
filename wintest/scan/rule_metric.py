"""Do duong ke bang bi mat: trong hop 'table' cua mo hinh (raw/regions.json),
lay pixel duong ke ngang/doc cua anh GOC (mo hinh thai morphology, nhan >=60px
o 200 dpi) roi dem bao nhieu pixel do khong con toi (>=128) o ban XUAT."""
import json
import os

import cv2
import fitz
import numpy as np

H = os.environ.get("WT_SCAN", os.path.join(os.environ.get("WINTEST_OUT", "wintest_out"), "scan"))
SRC = {"interior_200": f"{H}/pages/interior_200.pdf", "interior_300": f"{H}/pages/interior_300.pdf",
       "syn_table": f"{H}/pages/syn_table.pdf"}
REG = json.load(open(f"{H}/raw/regions.json")); DPI = 200
def gray(pg):
    p = pg.get_pixmap(dpi=DPI, colorspace=fitz.csGRAY); return np.frombuffer(p.samples, np.uint8).reshape(p.height, p.width)
out = {}
missing = []
for n, src in SRC.items():
    ran = any(os.path.isfile(f"{H}/raw/{arm}/{n}.pdf") for arm in ("ours", "hybrid"))
    if not ran:
        # chi bo qua khi trang nay KHONG duoc chay (run_scan --only) - co ghi ro
        out[n] = "bo qua (run_scan --only: trang nay khong chay)"; print(n, out[n]); continue
    if f"{n}_p1" not in REG or not os.path.isfile(src):
        # trang DA chay ma thieu vung mo hinh / file goc -> LOI that, khong im lang bo qua
        missing.append(n); print(f"LOI: {n}: da chay nhung thieu vung mo hinh ({n}_p1) hoac file goc"); continue
    reg = REG[f"{n}_p1"]; spg = fitz.open(src)[0]; s = gray(spg)
    k = spg.rect.width * DPI / 72.0 / reg["size"][0]  # pixel probe -> pixel 200 dpi
    for arm in ("ours", "hybrid"):
        o = gray(fitz.open(f"{H}/raw/{arm}/{n}.pdf")[0])
        tot = lost = 0
        for r in reg["regions"]:
            if r["cls"] != "table": continue
            # hop mo hinh tinh theo pixel anh render cua probe -> doi ve 200 dpi
            x0, y0, x1, y1 = [int(round(v * k)) for v in r["bbox"]]
            sb = (s[y0:y1, x0:x1] < 128).astype(np.uint8) * 255
            hz = cv2.morphologyEx(sb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (60, 1)))
            vt = cv2.morphologyEx(sb, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 60)))
            m = (hz | vt) > 0
            ob = o[y0:y1, x0:x1]
            tot += int(m.sum()); lost += int((ob[m] >= 128).sum())
        out[f"{arm}/{n}"] = {"rule_px_src": tot, "rule_px_lost": lost, "lost_pct": round(100 * lost / tot, 1) if tot else None}
        print(f"{arm}/{n}", out[f"{arm}/{n}"])
json.dump(out, open(f"{H}/raw/rule_metric.json", "w"), indent=1)
import sys  # noqa: E402

sys.exit(1 if missing else 0)
