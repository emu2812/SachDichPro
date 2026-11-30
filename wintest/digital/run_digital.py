"""wintest: do bo cuc trang co lop chu (A vs S vs M) tren Windows that.

python wintest/digital/run_digital.py [--arms A,S,M] [--factors 1.3,1.6] [--out DIR]

Moi arm x trang x he so do dai ban dich: chay run_arm_win.py (tien trinh rieng),
do metrics_b.py (cỡ chữ so goc median/min, dong < 70 %, IoU, muc ngoai khung,
chong lan, SSIM bo cuc, so dong, can trai, ho font, header DICH dung dai + so
trang giu, tieu de bang, cong thuc noi dong), ghep PNG goc | arm... va in bang
tong hop Markdown -> <out>/SUMMARY.md + summary.json.
"""
import argparse
import json
import os
import subprocess
import sys

import fitz
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = (("formula_page", 1), ("table_page", 1), ("real_book_p1", 1), ("dense_book", 2), ("two_column", 1))


def page_img(path, pno, dpi):
    p = fitz.open(path)[pno]
    pix = p.get_pixmap(dpi=dpi)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def compose(outd, imgd, name, pno, f, arms, dpi):
    ims = []
    for a in ["SRC"] + arms:
        path = os.path.join(HERE, "inputs", name + ".pdf") if a == "SRC" else os.path.join(outd, f"{a}_{name}_f{f}.pdf")
        if not os.path.exists(path):
            continue
        im = page_img(path, pno, dpi)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 70, 18), fill=(255, 230, 0))
        d.text((4, 3), "GOC" if a == "SRC" else a, fill=(0, 0, 0))
        ims.append(im)
    if not ims:
        return None
    W = sum(i.width for i in ims) + 6 * (len(ims) - 1)
    o = Image.new("RGB", (W, max(i.height for i in ims)), (120, 120, 120))
    x = 0
    for i in ims:
        o.paste(i, (x, 0))
        x += i.width + 6
    fn = os.path.join(imgd, f"cmp_{name}_p{pno}_f{f}_dpi{dpi}.png")
    o.save(fn)
    return fn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", default="A,S,M")
    ap.add_argument("--factors", default="1.3,1.6")
    ap.add_argument("--out", default=os.path.join(os.environ.get("WINTEST_STAGE_DIR", "wintest_out/digital")))
    a = ap.parse_args()
    arms = [x for x in a.arms.split(",") if x]
    outd = os.path.abspath(os.path.join(a.out, "pdf"))
    imgd = os.path.abspath(os.path.join(a.out, "img"))
    os.makedirs(outd, exist_ok=True)
    os.makedirs(imgd, exist_ok=True)
    env = dict(os.environ, WT_DIG_OUT=outd, PYTHONIOENCODING="utf-8")
    rows, allm, fails = [], [], 0
    for f in a.factors.split(","):
        for name, np_ in PAGES:
            for arm in arms:
                tag = f"{arm}_{name}_f{f}"
                env["FAKE_MT_FACTOR"] = f
                r = subprocess.run([sys.executable, "-W", "ignore", os.path.join(HERE, "run_arm_win.py"), arm,
                                    os.path.join(HERE, "inputs", name + ".pdf"), os.path.join(outd, tag + ".pdf")],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   env=env, timeout=1800)
                open(os.path.join(outd, tag + ".json"), "w", encoding="utf-8").write(r.stdout)
                open(os.path.join(outd, tag + ".err"), "w", encoding="utf-8").write(r.stderr)
                if r.returncode != 0:
                    fails += 1
                    rows.append(f"| {name} | {f} | {arm} | LOI rc={r.returncode} (xem pdf/{tag}.err) |")
                    continue
                for p in range(np_):
                    m = subprocess.run([sys.executable, "-W", "ignore", os.path.join(HERE, "metrics_b.py"), name, tag, str(p)],
                                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
                    open(os.path.join(outd, f"m_{tag}_p{p}.json"), "w", encoding="utf-8").write(m.stdout)
                    open(os.path.join(outd, f"m_{tag}_p{p}.err"), "w", encoding="utf-8").write(m.stderr)
                    try:
                        d = json.loads(m.stdout)
                    except ValueError:
                        fails += 1
                        rows.append(f"| {name} p{p + 1} | {f} | {arm} | metrics LOI (xem m_{tag}_p{p}.err) |")
                        continue
                    d.update(page=name, pno=p, factor=f, arm=arm)
                    allm.append(d)
                    ex = ""
                    if "table_title_size_ratio" in d:
                        ex += f"tieu de bang={d['table_title_size_ratio']} "
                    if "inline_intact" in d:
                        ex += f"cong thuc noi dong={d['inline_intact']}/8 "
                    rows.append(
                        f"| {name} p{p + 1} | {f} | {arm} | {d.get('size_ratio_median')} / {d.get('size_ratio_min')} | "
                        f"{d.get('lines_below_70pct')} | {d.get('iou_median')} | {d.get('ink_outside_text_boxes_px@150')} | "
                        f"{d.get('overlaps_total')} | {d.get('layout_ssim')} | {d.get('out_lines')}/{d.get('src_lines')} | "
                        f"{d.get('left_align_match')} | {d.get('font_family_match')} | {d.get('hf_kept')}/{d.get('hf_total')} | {ex}|")
            for p in range(np_):
                for dpi in (70, 150):
                    compose(outd, imgd, name, p, f, arms, dpi)
    head = ("| Trang | he so dai | arm | co chu median/min | dong <70% | IoU median | muc ngoai khung px@150 | "
            "chong lan | SSIM bo cuc | so dong ra/goc | can trai khop | ho font khop | header dich dung dai | khac |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
    md = "# Bo cuc trang co lop chu - Windows that\n\n" + head + "\n".join(rows) + "\n"
    open(os.path.join(a.out, "SUMMARY.md"), "w", encoding="utf-8").write(md)
    json.dump(allm, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(md)
    # Gate thong tin: chong lan > 0 o arm S = loi that (pha bo cuc).
    bad = [m for m in allm if m["arm"] == "S" and (m.get("overlaps_total") or 0) > 0]
    if bad:
        print("CHONG LAN o arm S:", [(m["page"], m["factor"], m["overlaps_total"]) for m in bad])
    return 1 if (fails or bad) else 0


if __name__ == "__main__":
    sys.exit(main())
