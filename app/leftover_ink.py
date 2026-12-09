"""V168-NEXT-6 (Nhom 1a, G-10): kiem "MUC CON SOT" tren trang scan - KHONG phu thuoc trinh doc OCR.

Sau khi trang scan da xoa/ve ban dich, moi net muc cua anh goc phai thuoc mot trong cac nhom:
dong OCR da doc (da dich / giu goc + vang), vung hinh / bang / cong thuc (mo hinh bo cuc), duong ke,
vung OCR hong (da vang). Muc con lai = chu/so OCR KHONG doc (Lens/may bo sot) hoac manh net cua dong
da xoa nam ngoai vung xoa (dau thanh, chan chu) -> tren ban dich se lo ra ma khong ai biet.

Module chi DO va PHAN LOAI (khong doi chu OCR):
  - lead_dashes(): gach dau dong '-'/'–' ngay truoc dong OCR ma chu OCR khong co dau gach (Lens bo dau
    gach, hop dong/ vung xoa lai an mat no) -> app GIU pixel goc cua dau gach (khong xoa).
  - leftover(): cac cum muc con sot -> 'frag' (manh net cua dong da xoa, sat vung xoa -> xoa not) hoac
    'text' (cum giong mot dong chu chua doc -> TO VANG + liet ke 'Can soat'). Cham bui nho -> bo qua.
Moi loi -> tra rong (fail soft, khong bao gio lam hong trang)."""

from __future__ import annotations

_DASH_CHARS = "-–—‐‑‒−•·▪■□○●◦*+"


def _ink(gray_np):
    import cv2
    import numpy as np

    thr, _ = cv2.threshold(gray_np, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return (gray_np < min(max(float(thr), 90.0), 200.0)).astype(np.uint8)  # anh 2 muc (den/trang tuyet doi): Otsu = 0


def body_height(boxes):
    hs = sorted(float(b[3]) - float(b[1]) for b in boxes if b and float(b[3]) > float(b[1]))
    return hs[len(hs) // 2] if hs else 0.0


def lead_dashes(img, blocks, rules=None):
    """{chi_so_khoi: (x0,y0,x1,y1[,"multi"]) px} ("multi" = khoi nhieu dong, gach o dong dau) - dau gach dau dong ben trai (hoac sat mep trai TRONG hop) cua dong
    OCR co chu KHONG bat dau bang dau gach. Net ngang mong (cao <= 0.16 dong), dai 0.25-1.4 dong, nam o
    giua chieu cao dong, sau no la khoang trang roi moi den chu."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    try:
        boxes = [b.get("bbox") for b in blocks]
        bh = body_height([b for b in boxes if b])
        if bh <= 4:
            return {}
        g = np.asarray(img.convert("L"))
        H, W = g.shape
        for i, b in enumerate(blocks):
            bb = b.get("bbox")
            t = str(b.get("text") or "").lstrip()
            if not bb or not t or t[0] in _DASH_CHARS:
                continue
            X0, Y0, X1, Y1 = (float(v) for v in bb)
            H0 = Y1 - Y0
            if H0 <= 4 or H0 > 3.5 * bh:
                continue
            tries = [] if H0 > 2.2 * bh else [(Y1, H0, False)]
            if H0 > 1.1 * bh:
                # V168-NEXT-8b (live PC G2 p3 06/12): khoi NHIEU dong (muc '–' dai 2 dong, dong 2 thut ra TRAI hon dau
                # gach) -> net dau tien ben trai la chu dong 2, khong phai gach -> truoc day bo sot. Thu lai CHI dai dong dau.
                tries.append((Y0 + bh, bh, True))
            for y1, h, multi in tries:
                r = _lead_dash_one(g, W, H, rules, blocks, b, X0, Y0, X1, y1, h, bh, cv2, 4.0 if multi else 1.6)
                if r is not None:
                    out[i] = r + (("multi",) if multi else ())
                    break
    except Exception:  # noqa: BLE001
        return {}
    return out


def _lead_dash_one(g, W, H, rules, blocks, b, x0, y0, x1, y1, h, bh, cv2, reach=1.6):
    """1 lan do dau gach trong dai [y0, y1) cua khoi b (h = chieu cao dong dung cho luat kich thuoc). None = khong.
    reach: vung xet keo sang phai x0 + reach*bh (khoi nhieu dong: x0 = dau dong 2, dong dau thut vao sau gach)."""
    sx0 = int(max(0, x0 - 1.6 * bh))
    sx1 = int(min(W, x0 + reach * bh, x1))
    sy0, sy1 = int(max(0, y0)), int(min(H, y1))
    if sx1 - sx0 < 4 or sy1 - sy0 < 4:
        return None
    ink = _ink(g[sy0:sy1, sx0:sx1])
    if rules is not None:
        try:
            ink[rules[sy0:sy1, sx0:sx1] > 0] = 0
        except Exception:  # noqa: BLE001
            pass
    n, lab, st, _c = cv2.connectedComponentsWithStats(ink, 8)
    comps = sorted((tuple(int(v) for v in st[k]) for k in range(1, n) if st[k][4] >= 4), key=lambda c: c[0])
    if not comps:
        return None
    cx, cy, cw, chh, _a = comps[0]
    gx0, gx1 = sx0 + cx, sx0 + cx + cw
    if not (0.25 * h <= cw <= 1.4 * h and chh <= max(2, 0.16 * h) and cw >= 3 * chh):
        return None
    mid = (cy + chh / 2.0) / max(1.0, (sy1 - sy0))
    if not (0.3 <= mid <= 0.85):
        return None
    # cach chu sau no >= 0.15 dong, khong cham net nao khac
    rest = [c for c in comps[1:] if c[4] >= 6]
    if rest:
        nx = min(c[0] for c in rest) + sx0
        if nx - gx1 < 0.15 * h:
            return None
    elif gx1 > x0:  # gach trong hop ma ben phai khong co chu -> khong chac
        return None
    dy0, dy1 = sy0 + cy, sy0 + cy + chh
    # dau gach da la 1 KHOI OCR rieng (Lens/may doc '—' thanh dong rieng -> app ve lai '—') -> khong dung
    if any(o is not b and o.get("bbox") and float(o["bbox"][2]) > gx0 - 2 and float(o["bbox"][0]) < gx1 + 2
           and float(o["bbox"][1]) < dy1 + 0.25 * h and float(o["bbox"][3]) > dy0 - 0.25 * h for o in blocks):
        return None
    return (float(gx0), float(dy0), float(gx1), float(dy1))


def diacritic_above(img, bbox, others=(), rules=None):
    """y (px) dinh cua dau tren hop dong (xem diacritic_marks_above). None = khong co."""
    m = diacritic_marks_above(img, bbox, others, rules)
    return min(v[1] for v in m) if m else None


def diacritic_marks_above(img, bbox, others=(), rules=None):
    """[(x0, y0, x1, y1) px] cac net DAU THANH / mu chu nam NGAY TREN hop dong OCR (hop da 'snap' sat than chu -> dau hoi cua 'ẩ'
    nam ngoai hop, khong vao vung xoa -> con vet sau khi ve ban dich, PC G2 p10 'Chẩn đoán' 06/12). [] = khong co.
    Chi nhan net NHO (cao <= 0.45 dong, rong <= 0.8 dong), day net cach dinh hop <= 0.35 dong, khong cham hop OCR khac."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return []
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox)
        h = y1 - y0
        if h <= 6:
            return []
        g = np.asarray(img.convert("L"))
        H, W = g.shape
        sx0, sx1 = int(max(0, x0)), int(min(W, x1))
        sy0, sy1 = int(max(0, y0 - 0.6 * h)), int(min(H, y0 + 1))
        if sx1 - sx0 < 4 or sy1 - sy0 < 3:
            return []
        ink = _ink(g[sy0:sy1, sx0:sx1])
        if rules is not None:
            try:
                ink[rules[sy0:sy1, sx0:sx1] > 0] = 0
            except Exception:  # noqa: BLE001
                pass
        n, _lab, st, _c = cv2.connectedComponentsWithStats(ink, 8)
        marks = []
        pad = 0.15 * h
        for k in range(1, n):
            cx, cy, cw, chh, ca = (int(v) for v in st[k])
            if ca < 3 or chh > 0.45 * h or cw > 0.8 * h:
                continue
            gx0, gy0, gx1, gy1 = sx0 + cx, sy0 + cy, sx0 + cx + cw, sy0 + cy + chh
            if gy1 < y0 - 0.35 * h or gy0 >= y0:
                continue
            if cy == 0 and sy0 > 0:  # cut o mep tren vung tim -> la net cua dong tren, khong phai dau
                continue
            if any(o and float(o[2]) + pad > gx0 and float(o[0]) - pad < gx1 and float(o[3]) + pad > gy0
                   and float(o[1]) - pad < gy1 for o in others):
                continue
            marks.append((float(gx0), float(gy0), float(gx1), float(gy1)))
        return marks
    except Exception:  # noqa: BLE001
        return []


def leftover(img, covered, accounted, rules=None, regions=(), bh=None):
    """Cum muc con sot. covered: vung DA xoa/ve (px); accounted: hop dong OCR + vung giu nguyen co chu dich
    (px, khong xoa nhung da tinh); regions: vung hinh/bang/cong thuc (px). -> [{kind, bbox}]."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return []
    try:
        g = np.asarray(img.convert("L"))
        H, W = g.shape
        if not bh:
            bh = body_height(list(covered) + list(accounted))
        if not bh or bh < 6:
            bh = max(12.0, 0.012 * H)
        ink = _ink(g)
        # le trang (vien den do may quet / mep giay) khong tinh
        m = int(0.02 * min(W, H))
        ink[:m, :] = 0
        ink[-m:, :] = 0
        ink[:, :m] = 0
        ink[:, -m:] = 0
        if rules is not None:
            try:
                ink[np.asarray(rules) > 0] = 0
            except Exception:  # noqa: BLE001
                pass
        pad = 0.06 * bh
        for r in list(covered) + list(accounted) + list(regions):
            x0, y0, x1, y1 = (float(v) for v in r[:4])
            ink[max(0, int(y0 - pad)):max(0, int(y1 + pad) + 1), max(0, int(x0 - pad)):max(0, int(x1 + pad) + 1)] = 0
        n, lab, st, _c = cv2.connectedComponentsWithStats(ink, 8)
        comps = [tuple(int(v) for v in st[k]) for k in range(1, n)]
        # bo cham bui / nhieu: ca hai chieu < 0.2 dong hoac qua it diem
        comps = [c for c in comps if max(c[2], c[3]) >= 0.2 * bh and c[4] >= max(6, 0.004 * bh * bh)]
        # net doc/ngang rat dai, mong (vien khung, duong ke sot) -> khong phai chu
        comps = [c for c in comps if not ((c[2] > 6 * bh and c[3] < 0.15 * bh) or (c[3] > 6 * bh and c[2] < 0.15 * bh))]
        # net LON (hinh ve / anh chup / khung): khong phai chu -> bo, va bo luon moi net nam trong vung cua no (so do co
        # nhieu dau mui ten / cham; chu trong hinh do Lens/mo hinh bo cuc lo - khong doan o day)
        big = [c for c in comps if c[3] > 2.5 * bh or c[2] > 8 * bh or c[4] > 12 * bh * bh]
        if big:
            def _inside(c):
                for g_ in big:
                    if (c[0] >= g_[0] - 0.5 * bh and c[1] >= g_[1] - 0.5 * bh and c[0] + c[2] <= g_[0] + g_[2] + 0.5 * bh
                            and c[1] + c[3] <= g_[1] + g_[3] + 0.5 * bh):
                        return True
                return False

            comps = [c for c in comps if c not in big and not _inside(c)]
        out = []

        def _near(c):
            x, y, w, h = c[0], c[1], c[2], c[3]
            for r in covered:
                rx0, ry0, rx1, ry1 = (float(v) for v in r[:4])
                gap = max(ry0 - (y + h), y - ry1)
                # manh net (dau thanh/chan chu) cua dong da xoa: nam TRON trong be ngang vung xoa, sat tren/duoi
                if h <= 0.4 * bh and x >= rx0 - 2 and x + w <= rx1 + 2 and gap <= 0.35 * bh:
                    return True
            return False

        # gom cum theo hang (khoang ngang <= 0.8 dong, chong doc)
        rest = sorted(comps, key=lambda c: (c[1], c[0]))
        used = [False] * len(rest)
        for i, c in enumerate(rest):
            if used[i]:
                continue
            mem = [c]
            x0, y0, x1, y1 = c[0], c[1], c[0] + c[2], c[1] + c[3]
            used[i] = True
            changed = True
            while changed:
                changed = False
                for j, d in enumerate(rest):
                    if used[j]:
                        continue
                    dx0, dy0, dx1, dy1 = d[0], d[1], d[0] + d[2], d[1] + d[3]
                    vov = min(y1, dy1) - max(y0, dy0)
                    hgap = max(dx0 - x1, x0 - dx1)
                    if vov > 0.3 * min(y1 - y0, dy1 - dy0) and hgap <= 0.8 * bh:
                        x0, y0, x1, y1 = min(x0, dx0), min(y0, dy0), max(x1, dx1), max(y1, dy1)
                        mem.append(d)
                        used[j] = True
                        changed = True
            ch, cw = y1 - y0, x1 - x0
            tall = max(m[3] for m in mem)
            if 0.45 * bh <= tall and ch <= 2.5 * bh and cw >= 0.2 * bh:
                # cum co net cao bang chu that (chu so le, chu, ngoac) -> chu CHUA DOC
                out.append({"kind": "text", "bbox": (float(x0), float(y0), float(x1), float(y1)), "n": len(mem)})
            elif all(_near(m) for m in mem):
                for m in mem:
                    out.append({"kind": "frag", "bbox": (float(m[0]), float(m[1]), float(m[0] + m[2]), float(m[1] + m[3]))})
        return out
    except Exception:  # noqa: BLE001
        return []
