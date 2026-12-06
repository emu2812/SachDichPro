"""1.6.8 y 4 - phieu soat chu vang. Du lieu THAT: 14 trang scan GT (anh) + ket qua OCR
that tren PC (B1, lens_pc_b1c/out/*.json: text, blocks, low_conf_words). Goi ham THAT
gui._ocr_meta + review_sheet.write_sheet + review_nav.counts.
Chay: python tests/test_review_sheet.py"""
import os as _os_g, sys as _sys_g  # V168-NEXT-2: chan mo cua so ngoai
_sys_g.path.insert(0, _os_g.path.dirname(_os_g.path.abspath(__file__)))
import _no_open  # noqa: E402,F401
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC
import tempfile

ROOT = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from PIL import Image  # noqa: E402

from app import gui, review_nav, review_sheet  # noqa: E402

G = os.environ.get("RS_PAGES") or os.path.join(_PP.glens(), "pages")
B1 = _PP.b1c()
W = tempfile.mkdtemp(prefix="rs_", dir=os.environ.get("SD_SCRATCH") or None)
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


names = [f"G2_p{i:02d}" for i in range(1, 11)] + [f"G5_p{i:02d}" for i in range(1, 5)]
pages = []
for n in names:
    res = json.load(open(os.path.join(B1, n + ".json"), encoding="utf-8"))
    img = Image.open(os.path.join(G, n + ".jpg")).convert("RGB")
    page = {"page_no": len(pages), "file": n + ".jpg", "source": os.path.join(G, n + ".jpg"), "page_in_file": None,
            "orig": res["text"], "trans": "", "low_words": res.get("low_conf_words") or [], "warnings": [],
            "image": os.path.join(G, n + ".jpg")}
    gui._ocr_meta(page, res, img)
    pages.append(page)

with_boxes = sum(1 for p in pages if p.get("ocr_boxes"))
with_low = sum(1 for p in pages if p.get("low_words"))
check("A1 _ocr_meta ghi ocr_boxes cho moi trang co chu vang", with_boxes == with_low and with_low > 0,
      f"{with_boxes}/{with_low}")
left, total = review_nav.counts(pages)
items = review_sheet.collect(pages)
check("A2 so muc phieu = bo dem 'con N' cua app", len(items) == left, f"{len(items)} vs {left}")
# moi anh cat: khoi chua dung tu vang
wrong_box = [(it[3], it[7][4][:40]) for it in items if it[7] is not None
             and not review_nav._pattern(it[3]).search(it[7][4])]
with_box = sum(1 for it in items if it[7] is not None)
check("A3 moi khoi cat chua dung chu vang", not wrong_box, wrong_box[:3])
print(f"   muc={len(items)} co_vi_tri={with_box} khong_vi_tri={len(items) - with_box}")
check("A4 phan lon muc co vi tri (>=70%)", with_box >= 0.7 * len(items), f"{with_box}/{len(items)}")
order = [review_nav.RISK_GROUPS.index(it[0]) for it in items]
check("A5 xep nhom nguy hiem truoc", order == sorted(order))

dest = os.path.join(os.environ.get("RS_OUT") or W, "phieu.html")
r = review_sheet.write_sheet(pages, dest, lang="vi", title_file="G2")
check("B1 ghi phieu ok", r["ok"], r)
h = open(r["path"], encoding="utf-8").read()
check("B2 so <mark> = so muc", h.count("<mark ") == len(items), (h.count("<mark "), len(items)))
ub = len({(it[1], tuple(it[7][:4])) for it in items if it[7] is not None})
check("B3 so anh = so khoi khac nhau co chu vang (1 anh/khoi)", h.count("data:image/jpeg;base64,") == r["crops"] == ub,
      (r["crops"], ub))
nums = [int(x) for x in re.findall(r"</mark><sup>(\d+)</sup>", h)]
check("B3b moi muc danh so dung 1 lan (1..N)", sorted(nums) == list(range(1, len(items) + 1)))
links = re.findall(r"<a href='#e(\d+)'>(\d+)</a>", h)
check("B3c moi muc co 1 lien ket o danh sach nhom", sorted(int(b) for a, b in links) == list(range(1, len(items) + 1)))
check("B3d moi lien ket tro toi muc co that", all(f"id='e{a}'" in h for a, b in links))
check("B4 khong tham chieu ngoai (http/src= tep)", not re.search(r"(?:src|href)=['\"](?:https?:|file:|/)", h))
check("B5 kich thuoc hop ly (<40 MB)", os.path.getsize(r["path"]) < 40e6, os.path.getsize(r["path"]))
print(f"   size={os.path.getsize(r['path'])} B crops={r['crops']}")
r2 = review_sheet.write_sheet(pages, dest, lang="vi")
check("B6 khong ghi de", r2["ok"] and r2["path"] != r["path"] and os.path.exists(r["path"]))
for lg in ("en", "fr"):
    rr = review_sheet.write_sheet(pages, os.path.join(W, f"p_{lg}.html"), lang=lg)
    hh = open(rr["path"], encoding="utf-8").read()
    check(f"B7 {lg}", rr["ok"] and review_sheet._T[lg]["title"] in hh and "Phiếu soát" not in hh)

# C: chu da soat bi bo; HTML duoc thoat
p0 = next(p for p in pages if review_nav.page_items(p))
it0 = review_nav.page_items(p0)[0]
review_nav.mark(p0, it0[3])
check("C1 muc da soat khong con tren phieu", len(review_sheet.collect(pages)) == len(items) - 1)
evil = {"orig": "dong <script>alert(1)</script> x", "low_words": ["<script>alert(1)</script>"], "file": "e"}
re_ = review_sheet.write_sheet([evil], os.path.join(W, "evil.html"))
he = open(re_["path"], encoding="utf-8").read()
check("C2 chu goc duoc thoat HTML", "<script>alert" not in he and "&lt;script&gt;" in he)
# D: user sua chu (so lan lech) -> khong cat anh (khong doan vi tri)
p1 = next(p for p in pages if p.get("ocr_boxes"))
w1 = review_nav.page_items(p1)[0][2]
p1c = dict(p1)
p1c["orig"] = p1["orig"] + "\n" + w1
p1c["low_done"] = []
its = [x for x in review_sheet.collect([p1c]) if x[3] == w1]
check("D1 so lan lech -> khong co anh cat", its and all(x[7] is None for x in its), [x[7] is None for x in its])
# E: trang khong co vi tri (vd du an cu) -> van co muc, chi dong chu
p2 = dict(p1)
p2.pop("ocr_boxes")
r3 = review_sheet.write_sheet([p2], os.path.join(W, "nobox.html"))
check("E1 du an cu (khong ocr_boxes) -> muc chi co dong chu", r3["ok"] and r3["crops"] == 0 and r3["items"] > 0)
# F: chuoi app 3 ngon ngu
from app import i18n  # noqa: E402
for k in ("menu_review_sheet", "rs_title", "rs_no_pages", "rs_ok", "rs_fail"):
    check(f"F {k}", all(k in i18n.STRINGS[lg] for lg in ("vi", "en", "fr")))
print(json.dumps({"pass": len(OK), "fail": len(BAD), "failed": BAD, "items": len(items), "with_box": with_box,
                  "sheet": r["path"]}, ensure_ascii=False))
sys.exit(1 if BAD else 0)
