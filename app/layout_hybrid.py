# Ported in part from VI-Translate (breslee1707/VI-Translate, commit 92235db,
# AGPL-3.0), itself derived from PDFMathTranslate 1.9.11 — modified for
# SachDich Pro on 2026-11-24.
# Source: pdf2zh/ocr.py PROTECTED_LAYOUT_CLASSES (28-30), _layout_regions
# (356-366, adapted: PIL image in, tuples out), _overlap_fraction (375-389,
# verbatim). Everything else in this file is SachDich Pro code: VI uses the
# regions as a WHOLE-PAGE veto (any protected region -> whole page left
# untranslated); here they are a per-line HYBRID inside our own OCR overlay.
# VI's ocr.py carries no per-file copyright header; attribution: Lê Ngọc Gia
# Huy (huyg.ai), pdf2zh core forked from PDFMathTranslate 1.9.11 (Byaidu et
# al.), all AGPL-3.0. See THIRD_PARTY_NOTICES.md. SachDich Pro is AGPL-3.0.
"""Mo hinh bo cuc (DocLayout-YOLO) cho trang scan - LAI voi duong OCR cua ta.

Vai tro (khong phai cong chan ca trang nhu VI):
  (a) BAO VE vung hinh / bang / cong thuc: dong OCR nam trong vung do KHONG
      bi xoa/viet de (giu nguyen anh goc + lop chu vo hinh).
  (b) Ranh gioi doan / tieu de + THU TU DOC cho cac dong OCR.
  (c) Vung bang: dong trong o bang dich TUNG O, che phang (khong inpaint de
      khong an duong ke), khong gop dong qua o.
Bo loc rac + dich cua ta van chay tren vung chu. Mo hinh loi / khong co ->
tra None, pipeline chay y nhu cu (bao cho nguoi dung).
"""

from __future__ import annotations

import re
from collections import Counter

# VI pdf2zh/ocr.py 28-30
PROTECTED_LAYOUT_CLASSES = frozenset(
    {"abandon", "figure", "table", "isolate_formula", "formula_caption"}
)
TEXT_LAYOUT_CLASSES = frozenset(
    {"title", "plain text", "figure_caption", "table_caption", "table_footnote"}
)
# Vung "bao ve cung" (khong bao gio ve de chu len): hinh + cong thuc.
HARD_PROTECTED = frozenset({"figure", "isolate_formula", "formula_caption"})
MIN_CONF = 0.25  # nguong cua VI doclayout.predict


def layout_regions(model, img):
    """[(ten_lop, (x0,y0,x1,y1) pixel cua img, conf)] - VI _layout_regions."""
    import numpy as np

    image = np.asarray(img.convert("RGB"))
    prediction = model.predict(
        image[:, :, ::-1], imgsz=min(1024, max(32, int(image.shape[0] / 32) * 32))
    )[0]
    regions = []
    for detection in prediction.boxes:
        name = prediction.names[int(detection.cls)]
        x0, y0, x1, y1 = (float(value) for value in detection.xyxy.squeeze())
        confidence = float(getattr(detection, "conf", 1.0))
        regions.append((name, (x0, y0, x1, y1), confidence))
    return regions


def _overlap_fraction(bbox, protected):
    """VI pdf2zh/ocr.py 375-389 (verbatim logic)."""
    x0, y0, x1, y1 = bbox
    area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if area <= 0:
        return 1.0
    best = 0.0
    for px0, py0, px1, py1 in protected:
        width = max(0.0, min(x1, px1) - max(x0, px0))
        height = max(0.0, min(y1, py1) - max(y0, py0))
        best = max(best, width * height / area)
    return best


# ------------------------------------------------------------ SachDich Pro
ASSIGN_MIN = 0.5  # dong thuoc vung neu >= 50% dien tich dong nam trong vung
SPAN_FRAC = 0.55  # vung rong > 55% trang = vung trai ngang (chia "dai" doc)


def _inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def order_regions(boxes, page_w):
    """Thu tu doc cua cac hop (list bbox) -> list chi so theo thu tu doc.

    Vung trai ngang (rong > 55% trang) chia trang thanh cac DAI theo chieu
    doc; trong moi dai: gom cot (hop chong nhau theo truc x), cot trai truoc,
    moi cot tren -> duoi. Trang 1 cot: ket qua = tren -> duoi."""
    idx = list(range(len(boxes)))
    span = sorted((i for i in idx if boxes[i][2] - boxes[i][0] > SPAN_FRAC * page_w),
                  key=lambda i: boxes[i][1])
    rest = [i for i in idx if i not in span]
    out = []
    cuts = [boxes[i][1] for i in span] + [float("inf")]
    prev = float("-inf")
    for k, cut in enumerate(cuts):
        band = [i for i in rest if prev <= (boxes[i][1] + boxes[i][3]) / 2 < cut]
        # gom cot: sap theo x0, hop chong nhau theo x (>30% hop hep hon) cung cot
        cols = []
        for i in sorted(band, key=lambda i: boxes[i][0]):
            b = boxes[i]
            for c in cols:
                cx0, cx1 = c["x"]
                ov = min(cx1, b[2]) - max(cx0, b[0])
                if ov > 0.3 * min(cx1 - cx0, b[2] - b[0]):
                    c["m"].append(i)
                    c["x"] = (min(cx0, b[0]), max(cx1, b[2]))
                    break
            else:
                cols.append({"x": (b[0], b[2]), "m": [i]})
        for c in sorted(cols, key=lambda c: c["x"][0]):
            out.extend(sorted(c["m"], key=lambda i: (boxes[i][1], boxes[i][0])))
        if k < len(span):
            out.append(span[k])
            prev = (boxes[span[k]][1] + boxes[span[k]][3]) / 2
    return out


def annotate_blocks(blocks, regions, page_w):
    """Gan cho moi dong OCR (dict co 'bbox' pixel) cac khoa:
      layout_class     lop vung chua dong (None = khong thuoc vung nao)
      layout_region    so hieu vung (dong cung doan/tieu de cung so hieu)
      layout_order     thu tu doc (0..n-1)
      layout_protected None | 'figure' | 'formula' - KHONG ve de
    Tra dict thong ke. Khong doi bbox/text/conf (bo loc rac + dich cua ta
    van chay nhu cu tren dong khong bi bao ve)."""
    regs = [(c, tuple(b), cf) for c, b, cf in regions if cf >= MIN_CONF and _area(b) > 0]
    hard = [r for r in regs if r[0] in HARD_PROTECTED]
    stats = {"regions": len(regs), "protected": Counter(), "classes": Counter(r[0] for r in regs)}
    assign = []
    for b in blocks:
        bb = tuple(float(v) for v in b["bbox"])
        a = _area(bb) or 1.0
        best, best_s = None, 0.0
        for k, (c, rb, cf) in enumerate(regs):
            f = _inter(bb, rb) / a
            if f >= ASSIGN_MIN and (f * (0.5 + cf)) > best_s:
                best, best_s = k, f * (0.5 + cf)
        # Uu tien vung CHU neu dong nam du trong 1 vung chu (vd tieu de bia
        # nam trong hop "figure" phu ca bia): chu that khong bi bao ve nham.
        txt = [k for k, (c, rb, cf) in enumerate(regs)
               if c in TEXT_LAYOUT_CLASSES and _inter(bb, rb) / a >= ASSIGN_MIN]
        if txt:
            best = max(txt, key=lambda k: _inter(bb, regs[k][1]) / a * (0.5 + regs[k][2]))
        cls = regs[best][0] if best is not None else None
        prot = None
        if cls in HARD_PROTECTED:
            prot = "formula" if "formula" in cls else "figure"
        # "abandon" (dau/chan trang, logo, so trang): KHONG bao ve - do that
        # tren bia sach thu nghiem: vung abandon chi chua "ELSEVIER Saunders" (chu that,
        # ta giu nguyen anh vi ban dich trung goc) va huy hieu "with website"
        # ma bo loc net ve cua ta da bo; bao ve chi lam mat dong dich. Bo loc
        # rac + cong tin cay cua ta van ap dung nhu moi dong khac.
        elif cls not in TEXT_LAYOUT_CLASSES and cls != "table":
            # khong thuoc vung chu nao: cham hinh/cong thuc > 1% -> bao ve
            # (nhu VI: chu trong hinh/nhieu nen hinh de doc nham).
            if hard and _overlap_fraction(bb, [r[1] for r in hard]) > 0.01:
                hc = max(hard, key=lambda r: _inter(bb, r[1]))[0]
                prot = "formula" if "formula" in hc else "figure"
        b["layout_class"] = cls
        b["layout_region"] = best
        b["layout_bbox"] = regs[best][1] if best is not None else None
        b["layout_protected"] = prot
        if prot:
            stats["protected"][prot] += 1
        assign.append(best)
    # Thu tu doc: vung (co dong) + dong le (khong vung) lam vung gia.
    units, members = [], []
    seen = {}
    for i, (b, k) in enumerate(zip(blocks, assign)):
        if k is None:
            units.append(tuple(b["bbox"]))
            members.append([i])
        elif k in seen:
            members[seen[k]].append(i)
        else:
            seen[k] = len(units)
            units.append(regs[k][1])
            members.append([i])
    rank = 0
    for u in order_regions(units, page_w):
        for i in sorted(members[u], key=lambda i: (blocks[i]["bbox"][1], blocks[i]["bbox"][0])):
            blocks[i]["layout_order"] = rank
            rank += 1
    return stats


# ------------------------------------------------------------ nhan chu trong hinh
LABEL_MAX_WORDS = 5     # nhan so do: "Plasma cell", "Left ventricle"
LABEL_MIN_CONF = 80.0   # tin cay OCR cua dong (0-100)


def _label_text_ok(text):
    t = (text or "").strip()
    toks = [w for w in t.split() if w]
    letters = sum(ch.isalpha() for ch in t)
    return (1 <= len(toks) <= LABEL_MAX_WORDS and letters >= 3 and len(t) <= 40
            and letters >= 0.6 * len(t.replace(" ", ""))
            and max(len(w.strip(".,;:()")) for w in toks) >= 3
            and 2 * sum(1 for w in toks if len(w.strip(".,;:()")) <= 1) <= len(toks))


def _label_bg_safe(img, bbox, pad=None):
    """Nen QUANH nhan chu la 1 MAU PHANG (o mau trong so do): vanh rong ~0.5 x
    chieu cao dong quanh hop chu, <= 1.5% diem lech trung vi > 40 muc va do
    lech chuan nho. Khong do duoc / nen co net ve (mui ten, vien, anh) -> False
    (giu bao ve: KHONG xoa, KHONG viet de len hinh)."""
    try:
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (float(v) for v in bbox)
        h = max(4.0, y1 - y0)
        p = pad if pad is not None else 0.5 * h
        X0, Y0, X1, Y1 = int(max(0, x0 - p)), int(max(0, y0 - p)), int(min(W, x1 + p)), int(min(H, y1 + p))
        if X1 - X0 < 8 or Y1 - Y0 < 8:
            return False
        g = np.asarray(img.crop((X0, Y0, X1, Y1)).convert("L")).astype(np.int16)
        m = np.ones(g.shape, bool)
        ix0, iy0 = int(x0) - X0 - 1, int(y0) - Y0 - 1
        ix1, iy1 = int(x1) - X0 + 2, int(y1) - Y0 + 2
        m[max(0, iy0):max(0, iy1), max(0, ix0):max(0, ix1)] = False
        ring = g[m]
        if ring.size < 50:
            return False
        med = float(np.median(ring))
        off = np.abs(ring - med) > 40
        return float(off.mean()) <= 0.015 and float(ring[~off].std()) <= 12.0
    except Exception:  # noqa: BLE001
        return False


def _ring_line_mask(dark, frac=0.6):
    """V168-NEXT-7 (b): hang/cot TOI LIEN TUC >= frac chieu dai vung = DUONG KE / VIEN O (khong phai chu, khong phai
    net ve nho) -> mat na (bool) cac hang/cot do (+-1 px)."""
    import numpy as np

    h, w = dark.shape
    rows = dark.mean(axis=1) >= frac if w >= 8 else np.zeros(h, bool)
    cols = dark.mean(axis=0) >= frac if h >= 8 else np.zeros(w, bool)
    rows = rows | np.r_[rows[1:], False] | np.r_[False, rows[:-1]]
    cols = cols | np.r_[cols[1:], False] | np.r_[False, cols[:-1]]
    return rows[:, None] | cols[None, :], rows, cols


def _label_bg_safe2(img, bbox, others=(), pad=None):
    """V168-NEXT-7 (b, G5 p4 Hinh XI.2 that: 13/22 nhan trong o so do 'Bước 1', 'Ung thư / bất hoạt',
    'Phát triển / u do polyoma' giu goc vi vanh 0.5 x dong quanh chu cham VIEN O (ke ngang/doc thang) hoac DONG CHU
    KE BEN cua cung nhan): cung tieu chi nen phang nhu _label_bg_safe nhung trong vanh BO (1) pixel thuoc hop chu cac
    dong OCR khac (others, +2 px) va (2) hang/cot toi lien tuc >= 60 % vung (duong ke / vien o thang). Them dieu kien:
    KHONG co duong ke nao cat qua vung se xoa (hop chu +-2 px) -> xoa/viet lai khong bao gio cat vien. Mui ten, net
    cong, anh, chu sat vien van lam vanh 'khong phang' -> False (giu bao ve)."""
    try:
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (float(v) for v in bbox)
        h = max(4.0, y1 - y0)
        p = pad if pad is not None else 0.5 * h
        X0, Y0, X1, Y1 = int(max(0, x0 - p)), int(max(0, y0 - p)), int(min(W, x1 + p)), int(min(H, y1 + p))
        if X1 - X0 < 8 or Y1 - Y0 < 8:
            return False
        g = np.asarray(img.crop((X0, Y0, X1, Y1)).convert("L")).astype(np.int16)
        med0 = float(np.median(g))
        dark = (med0 - g) > 60
        lm, rows, cols = _ring_line_mask(dark)
        ix0, iy0 = int(x0) - X0 - 2, int(y0) - Y0 - 2
        ix1, iy1 = int(x1) - X0 + 3, int(y1) - Y0 + 3
        cy0, cy1, cx0, cx1 = max(0, iy0), max(0, iy1), max(0, ix0), max(0, ix1)
        if rows[cy0:cy1].any() or cols[cx0:cx1].any():
            return False  # duong ke cat qua vung xoa
        m = np.ones(g.shape, bool)
        m[cy0:cy1, cx0:cx1] = False
        m &= ~lm
        for ob in others or ():
            try:
                ox0, oy0, ox1, oy1 = (float(v) for v in ob[:4])
            except (TypeError, ValueError):
                continue
            a0, b0 = int(ox0) - X0 - 2, int(oy0) - Y0 - 2
            a1, b1 = int(ox1) - X0 + 3, int(oy1) - Y0 + 3
            if a1 > 0 and b1 > 0 and a0 < m.shape[1] and b0 < m.shape[0]:
                m[max(0, b0):max(0, b1), max(0, a0):max(0, a1)] = False
        ring = g[m]
        if ring.size < 50:
            return False
        med = float(np.median(ring))
        off = np.abs(ring - med) > 40
        return float(off.mean()) <= 0.015 and float(ring[~off].std()) <= 12.0
    except Exception:  # noqa: BLE001
        return False


_FIG_CODE_RE = re.compile(r"^[A-Z]{1,5}-?[0-9]{1,4}[a-z]?(?:[-/][A-Z0-9]{1,5})?$")


def figure_code_label(text):
    """V168-NEXT-7 (b, G5 p4: 'MC1', 'MC2' tinh la '17 dong chu trong hinh CHUA dich'): nhan chi la MA KY HIEU (chu
    HOA + so, vd MC1, CD4, IL-2, SV40) - ban dich = chinh no -> khong phai 'chua dich'."""
    t = (text or "").strip()
    return bool(t) and all(_FIG_CODE_RE.match(w) for w in t.split()) and len(t.split()) <= 2


def _stacked_pair(a, c):
    """2 dong nhan xep chong (dong duoi bat dau chu thuong, khe <= 0.8 dong, tam ngang lech it, co chu +-35 %)."""
    ax0, ay0, ax1, ay1 = [float(v) for v in a["bbox"][:4]]
    cx0, cy0, cx1, cy1 = [float(v) for v in c["bbox"][:4]]
    ha, hc = max(1.0, ay1 - ay0), max(1.0, cy1 - cy0)
    if not (0.65 <= hc / ha <= 1.55) or cy0 <= ay0:
        return False
    if not (c.get("text") or "").strip()[:1].islower():
        return False
    if re.search(r"[.!?:;]$", (a.get("text") or "").strip()):
        return False
    gap = cy0 - ay1
    if not (-0.45 * max(ha, hc) <= gap <= 0.8 * max(ha, hc)):
        return False
    wmin = max(1.0, min(ax1 - ax0, cx1 - cx0))
    return abs((ax0 + ax1) / 2 - (cx0 + cx1) / 2) < 0.5 * wmin + 0.25 * max(ha, hc)


def release_figure_labels(blocks, img):
    """fix45 S2 (do that wintest syn_figure, nhanh hybrid: \"Antigen\", \"B cell\",
    \"Plasma cell\" giu tieng Anh vi nam trong vung `figure`): NHAN CHU THAT
    trong hinh duoc dich khi AN TOAN - dong ngan (<= 5 tu, chu cai that), tin
    cay OCR >= 80, khong phai net ve doc nham, nen quanh nhan la 1 mau phang
    (xoa/viet lai chi trong hop chu, khong cham net ve). Moi dieu kien khac ->
    giu bao ve nhu cu (hinh khong bao gio bi xoa). Cong thuc khong dong toi.
    Dong duoc mo: layout_protected=None, figure_label=True. Tra so dong mo."""
    n = 0
    for b in blocks:
        if b.get("layout_protected") != "figure" or not b.get("bbox"):
            continue
        try:
            conf = float(b.get("conf"))
        except (TypeError, ValueError):
            continue
        if conf < LABEL_MIN_CONF or not _label_text_ok(b.get("text")):
            continue
        _oth = [o["bbox"] for o in blocks if o is not b and o.get("bbox")]
        if not (_label_bg_safe(img, b["bbox"]) or _label_bg_safe2(img, b["bbox"], _oth)):
            b["figure_label_unsafe"] = True
            continue
        b["layout_protected"] = None
        b["figure_label"] = True
        n += 1
    # V168-NEXT-7 (b, G5 p4 'Phát triển' / 'u do polyoma': dong 1 mo -> dich 1 minh 'Development', dong 2 giu goc =
    # nhan dich NUA VOI): 2 dong cua CUNG 1 nhan xep chong -> mo CA HAI hoac giu CA HAI (khong bao gio nua nhan).
    fig = [b for b in blocks if b.get("bbox") and (b.get("figure_label") or b.get("layout_protected") == "figure")]
    for a in fig:
        for c in fig:
            if a is c or not _stacked_pair(a, c):
                continue
            if bool(a.get("figure_label")) != bool(c.get("figure_label")):
                for k in (a, c):
                    if k.get("figure_label"):
                        k["figure_label"] = False
                        k["layout_protected"] = "figure"
                        k["figure_label_unsafe"] = True
                        n -= 1
    return n


# ------------------------------------------------------------ (c) vung bang
def table_rules_mask(img, bbox):
    """Mat na DUONG KE bang (ngang/doc dai) trong vung bang - toa do trang.
    Tra (x0, y0, mask uint8) hoac None. Dung de VE LAI duong ke sau khi xoa
    chu 1 o (inpaint / che 1 mau an mat duong ke sat chu)."""
    try:
        import cv2
        import numpy as np

        W, H = img.size
        x0, y0 = max(0, int(bbox[0]) - 4), max(0, int(bbox[1]) - 4)
        x1, y1 = min(W, int(bbox[2]) + 4), min(H, int(bbox[3]) + 4)
        if x1 - x0 < 20 or y1 - y0 < 10:
            return None
        g = np.asarray(img.crop((x0, y0, x1, y1)).convert("L"))
        ink = (g < 150).astype(np.uint8) * 255
        hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(60, (x1 - x0) // 12), 1))
        vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(60, (y1 - y0) // 6)))
        rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, hk) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, vk)
        if not rules.any():
            return None
        # chinh net duong ke (khu rang cua JPEG) - noi 1 diem
        rules = cv2.dilate(rules, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
        return x0, y0, rules
    except Exception:  # noqa: BLE001
        return None


def restore_rules(img, cover_px, rules, patch_png=None, bg=None, exclude_px=None):
    """Anh vung cover_px (pixel) da xoa chu, VE LAI pixel duong ke tu anh goc.
    patch_png None -> nen 1 mau `bg` (0-1). exclude_px: vung (pixel) ban dich
    se viet vao - KHONG ve duong ke o do (duong ke nghieng/sat chu se gach
    ngang chu dich, do that tren interior_300). Tra (png_bytes, so_pixel) hoac
    None neu khong co duong ke nao trong vung (dung ban cu)."""
    try:
        import cv2
        import numpy as np

        rx0, ry0, mask = rules
        W, H = img.size
        ox0, oy0, ox1, oy1 = (int(round(v)) for v in cover_px)
        ox0, oy0, ox1, oy1 = max(0, ox0), max(0, oy0), min(W, ox1), min(H, oy1)
        if ox1 <= ox0 or oy1 <= oy0:
            return None
        m = np.zeros((oy1 - oy0, ox1 - ox0), np.uint8)
        sx0, sy0 = max(ox0, rx0), max(oy0, ry0)
        sx1, sy1 = min(ox1, rx0 + mask.shape[1]), min(oy1, ry0 + mask.shape[0])
        if sx1 <= sx0 or sy1 <= sy0:
            return None
        m[sy0 - oy0:sy1 - oy0, sx0 - ox0:sx1 - ox0] = mask[sy0 - ry0:sy1 - ry0, sx0 - rx0:sx1 - rx0]
        if exclude_px is not None:
            ex0, ey0, ex1, ey1 = (int(round(v)) for v in exclude_px)
            ex0, ey0 = max(ex0, ox0) - ox0, max(ey0, oy0) - oy0
            ex1, ey1 = min(ex1, ox1) - ox0, min(ey1, oy1) - oy0
            if ex1 > ex0 and ey1 > ey0:
                m[ey0:ey1, ex0:ex1] = 0
        n = int(np.count_nonzero(m))
        if not n:
            return None
        orig = np.asarray(img.crop((ox0, oy0, ox1, oy1)).convert("RGB")).copy()
        if patch_png is not None:
            base = cv2.cvtColor(cv2.imdecode(np.frombuffer(patch_png, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            if base.shape[:2] != orig.shape[:2]:
                return None
        else:
            c = [int(round(255 * v)) for v in (bg or (1.0, 1.0, 1.0))]
            base = np.empty_like(orig)
            base[:] = c
        base[m > 0] = orig[m > 0]
        ok, enc = cv2.imencode(".png", cv2.cvtColor(base, cv2.COLOR_RGB2BGR))
        return (enc.tobytes(), n) if ok else None
    except Exception:  # noqa: BLE001
        return None


def selftest_main(argv):
    """`SachDichPro.exe --layout-selftest <out.json>` (CI, ban dong goi): nap
    mo hinh bo cuc that, chay tren 1 trang tong hop (doan van + hinh), ghi
    JSON. Ma thoat 0 chi khi mo hinh nap duoc VA tim thay >= 1 vung - de ban
    dong goi hong bi CI bat, khong lang le roi ve duong cu."""
    import json
    import time

    from PIL import Image, ImageDraw

    from . import doclayout

    out = argv[0] if argv else "layout_selftest.json"
    t0 = time.time()
    res = {"ok": False, "regions": [], "reason": None, "path": None}
    try:
        res["path"] = doclayout.layout_model_path()
        model = doclayout.get_layout_model()
        res["reason"] = doclayout.get_layout_status()[1]
        if model is not None:
            img = Image.new("RGB", (1240, 1754), "white")
            d = ImageDraw.Draw(img)
            for i in range(18):
                d.rectangle((120, 160 + i * 34, 1120 - (i % 3) * 60, 178 + i * 34), fill=(20, 20, 20))
            d.rectangle((300, 900, 940, 1400), outline=(0, 0, 0), width=6)
            d.ellipse((420, 980, 820, 1320), fill=(90, 120, 200))
            regs = layout_regions(model, img)
            res["regions"] = [[n, [round(v) for v in b], round(c, 3)] for n, b, c in regs]
            res["ok"] = bool(regs)
    except Exception as e:  # noqa: BLE001
        res["reason"] = f"{type(e).__name__}: {e}"
    res["sec"] = round(time.time() - t0, 2)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 1
