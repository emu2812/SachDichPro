# SachDich Pro (AGPL-3.0) - fix45 p3, 2026-11-24.
"""Duong ke bang tren TRANG SCAN: tim, bao ve khi xoa chu, tach dong OCR
gop nhieu o bang thanh tung o.

Do that (wintest scan, Linux, 2026-11-24): xoa chu dong OCR lam mat 68.0%
(ours) / 55.2% (hybrid) pixel duong ke bang interior_200 va 12.8% / 6.1%
syn_table. Nguyen nhan goc:
  (1) vung che/inpaint cua 1 dong = khung chu +-2pt -> trum len duong ke
      sat chu (ngay duoi chan chu) va duong ke doc cat ngang dong;
  (2) chi khi mo hinh bo cuc gan nhan "table" moi ve lai duong ke, va ve
      lai bi CAM trong ca vung ban dich se viet (gan nhu toan bo vung che);
  (3) Tesseract gop CA HANG bang thanh 1 dong ("Test Normal range
      Interpretation") -> dich ca hang thanh 1 cau sai nghia, viet de qua
      cac cot.
Module nay: mat na duong ke CA TRANG (khong can mo hinh bo cuc), duong ke
duoc giu nguyen pixel goc o MOI dong; dong OCR bi gop qua khoang trong rong
/ duong ke doc duoc tach thanh tung o. Moi loi -> tra ve nhu cu (fail soft).
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def _median_line_h(blocks):
    hs = sorted(max(1.0, float(b["bbox"][3]) - float(b["bbox"][1])) for b in blocks if b.get("bbox"))
    return hs[(len(hs) - 1) // 2] if hs else 30.0


def page_rule_mask(img, blocks):
    """Mat na (uint8 0/255, kich thuoc trang) cac DUONG KE mảnh dai ngang/doc.

    - muc = toi hon nen cuc bo >= 40 muc (nen = lam mo anh da "dilate" xoa
      net manh) -> duong ke xam nhat cung bat duoc, nen chuyen mau khong;
    - ngang: dai >= max(60, 3 x chieu cao dong trung vi); doc: dai >=
      max(50, 1.6 x ...); day <= max(6, 0.25 x ...) (dai mau / khoi den
      khong phai duong ke);
    - loai net chu: thanh doc ngan hon 1.5 x chieu cao dong OCR no cat
      ngang, thanh ngang ngan hon 3 x (chu lon tren bia: thanh chu "T").
    Tra None neu khong co duong ke nao / thieu cv2."""
    try:
        import cv2
        import numpy as np

        gray = np.asarray(img.convert("L"))
        H, W = gray.shape
        med = _median_line_h(blocks)
        k = max(9, int(round(0.5 * med)) | 1)
        bg = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
        bg = cv2.blur(bg, (k, k))
        ink = ((bg.astype(np.int16) - gray.astype(np.int16)) >= 40).astype(np.uint8) * 255
        Lh = max(60, int(3.0 * med))
        Lv = max(50, int(1.6 * med))
        tmax = max(6, int(0.25 * med))
        # Trang scan bi NGHIENG (0.3-1 do): duong ke 1-3 px thanh bac thang,
        # moi bac ngan hon kernel -> mat. No muc 2 px theo chieu vuong goc
        # truoc khi "mo" (noi cac bac), roi chi giu pixel MUC THAT.
        ink_v = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5)))
        ink_h = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1)))
        hz = cv2.morphologyEx(ink_v, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (Lh, 1)))
        vt = cv2.morphologyEx(ink_h, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, Lv)))
        hz = cv2.dilate(hz, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5))) & ink
        vt = cv2.dilate(vt, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 1))) & ink
        hz_thick = cv2.morphologyEx(hz, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, tmax + 1)))
        vt_thick = cv2.morphologyEx(vt, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (tmax + 1, 1)))
        hz = cv2.subtract(hz, cv2.dilate(hz_thick, np.ones((3, 3), np.uint8)))
        vt = cv2.subtract(vt, cv2.dilate(vt_thick, np.ones((3, 3), np.uint8)))
        boxes = [tuple(int(round(float(v))) for v in b["bbox"]) for b in blocks if b.get("bbox")]

        def _filter(m, vertical):
            n, lab, st, _c = cv2.connectedComponentsWithStats(m, 8)
            out = np.zeros_like(m)
            for i in range(1, n):
                x, y, w, h = st[i, 0], st[i, 1], st[i, 2], st[i, 3]
                ln = h if vertical else w
                bad = False
                for bx0, by0, bx1, by1 in boxes:
                    if x > bx1 or x + w < bx0 or y > by1 or y + h < by0:
                        continue
                    lh = max(1, by1 - by0)
                    if ln < (1.5 if vertical else 3.0) * lh:
                        bad = True
                        break
                if not bad:
                    out[lab == i] = 255
            return out

        rules = _filter(hz, False) | _filter(vt, True)
        # fix45 p3c (do that bia sach thu nghiem: "SEVENTH EDITION" chu TRANG tren nen hong
        # dam): "muc" = toi hon nen cuc bo -> khe NEN TOI giua cac net chu sang
        # cao bi nhan la duong ke doc -> mieng va de trong suot o do -> nua duoi
        # chu goc lo ra duoi ban dich. Duong ke bang chi xet tren nen SANG:
        # bo diem co nen trung binh vung (cua so ~4 dong) toi (< 120).
        K = max(31, int(4 * med) | 1)
        dark_bg = cv2.blur(gray, (K, K)) < 120
        rules[dark_bg] = 0
        if not rules.any():
            return None
        # vien khu rang cua (JPEG/khu rang cua khi quet) - noi 1 diem, chi o
        # cho van toi hon nen (khong ve lai quang sang quanh duong ke).
        grow = cv2.dilate(rules, np.ones((3, 3), np.uint8))
        halo = ((bg.astype(np.int16) - gray.astype(np.int16)) >= 15)
        rules = np.where((rules > 0) | ((grow > 0) & halo), 255, 0).astype(np.uint8)
        return rules
    except Exception:  # noqa: BLE001
        log.warning("page_rule_mask loi", exc_info=True)
        return None


def _ink_columns(img, bbox, rules):
    import cv2
    import numpy as np

    x0, y0, x1, y1 = (int(round(float(v))) for v in bbox)
    W, H = img.size
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    g = np.asarray(img.crop((x0, y0, x1, y1)).convert("L"))
    _t, ink = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    vrule = np.zeros(x1 - x0, bool)
    if rules is not None:
        rm = rules[y0:y1, x0:x1] > 0
        ink[rm] = 0
        # duong ke doc cat ngang >= 60% chieu cao dong
        vrule = rm.sum(axis=0) >= 0.6 * (y1 - y0)
    # bo dom nhieu (vet ban) truoc khi chieu cot
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    col = ink.sum(axis=0) > 0
    return x0, col, vrule


def _tight_rows(img, bbox, rules, cols=False):
    """Thu hop o da tach ve DAI HANG CO MUC CHU (bo duong ke ngang / dem tren
    duoi). Do that syn_table (fix45 p3c): dong gop "Range (g/L) Half-life
    (days)" hop 96 px = ca o tieu de (gom ca ke tren/duoi) -> sau khi tach,
    o "Half-life" van cao 96 px: mieng va che ca duong ke, chu dich dat lech
    dong voi o ben canh. Khong do duoc -> giu nguyen hop."""
    try:
        import cv2
        import numpy as np

        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox)
        W, H = img.size
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 4 or y1 - y0 < 8:
            return bbox
        g = np.asarray(img.crop((x0, y0, x1, y1)).convert("L"))
        _t, ink = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        if rules is not None:
            ink[rules[y0:y1, x0:x1] > 0] = 0
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        if cols:
            # cot muc gan KIN chieu cao o (>= 80% hang) = duong ke doc ma mat na
            # bo sot (cho giao voi ke ngang) - xoa truoc khi do hang/cot
            ink[:, (ink > 0).mean(axis=0) >= 0.8] = 0
        rows = np.where(ink.sum(axis=1) > 0)[0]
        if rows.size == 0:
            return bbox
        ny0, ny1 = y0 + int(rows[0]), y0 + int(rows[-1]) + 1
        if ny1 - ny0 < 0.15 * (y1 - y0) or ny1 - ny0 < 6:
            return bbox
        if cols:
            # fix45 p3c (do that syn_table r9: o "Half-life (days)" Tesseract
            # tra hop x0=1374 = DUNG duong ke doc -> mieng va xoa duong ke, chu
            # dich dat sat/de len ke). Thu ca chieu ngang ve muc chu.
            cs = np.where(ink.sum(axis=0) > 0)[0]
            if cs.size and (int(cs[-1]) + 1 - int(cs[0])) >= 0.3 * (x1 - x0):
                return (x0 + int(cs[0]), ny0, x0 + int(cs[-1]) + 1, ny1)
        return (bbox[0], ny0, bbox[2], ny1)
    except Exception:  # noqa: BLE001
        return bbox


def _runs(arr):
    """[(start, end_exclusive)] cac doan True lien tiep."""
    out, s = [], None
    for i, v in enumerate(arr):
        if v and s is None:
            s = i
        elif not v and s is not None:
            out.append((s, i))
            s = None
    if s is not None:
        out.append((s, len(arr)))
    return out


def _assign_tokens(tokens, segs, col, h):
    """Chia token (theo thu tu) cho cac o. 1) dem cum muc (tu) trong tung o =
    so token -> chia tuan tu; 2) theo ty le be rong uoc luong. None neu khong
    chac chan (khong tach)."""
    # 1) dem tu bang khoang trong >= 0.12 x chieu cao dong
    counts = []
    for a, b in segs:
        r = _runs(col[a:b])
        n = 1
        for (p0, p1), (q0, _q1) in zip(r, r[1:]):
            if q0 - p1 >= max(2, 0.12 * h):
                n += 1
        counts.append(n)
    if sum(counts) == len(tokens):
        out, i = [], 0
        for c in counts:
            out.append(tokens[i:i + c])
            i += c
        return out
    # 2) ty le be rong (Helvetica) - quy hoach dong: moi o >= 1 token
    try:
        import fitz

        f = fitz.Font("helv")
        w = [f.text_length(t, 1.0) + f.text_length(" ", 1.0) for t in tokens]
    except Exception:  # noqa: BLE001
        w = [len(t) + 1.0 for t in tokens]
    segw = [b - a for a, b in segs]
    tw, sw = sum(w), float(sum(segw))
    n, m = len(tokens), len(segs)
    if n < m:
        return None
    import functools

    pre = [0.0]
    for x in w:
        pre.append(pre[-1] + x)

    @functools.cache
    def best(i, j):  # token i.., o j..
        if j == m:
            return (0.0, ()) if i == n else (1e9, ())
        res = (1e9, ())
        for k in range(i + 1, n - (m - j - 1) + 1):
            rel = abs((pre[k] - pre[i]) / tw - segw[j] / sw) / max(1e-6, segw[j] / sw)
            sub = best(k, j + 1)
            c = max(rel, sub[0])
            if c < res[0]:
                res = (c, (k,) + sub[1])
        return res

    err, cuts = best(0, 0)
    if err > 0.35:
        return None
    out, i = [], 0
    for k in cuts:
        out.append(tokens[i:k])
        i = k
    return out


def _assign_boxed_words(words, tight, x0, h):
    """V168-NEXT-5b: chia CHU co toa do that (chu Lens: 'box' = (x0, y0, x1, y1) cung he toa do anh voi hop dong) vao
    cac o theo TAM X. Tra list (moi o) cac dict chu - giu nguyen thu tu chu trong dong (thu tu doc cua Lens) - hoac
    None khi khong dung duoc (thieu toa do / co o khong co chu nao / o khong co muc chu) -> goi cach cu."""
    real = [w for w in (words or []) if str(w.get("text") or "").strip("|")]
    if not real or not tight or any(not isinstance(w.get("box"), (list, tuple)) or len(w["box"]) != 4 for w in real):
        return None
    parts = [[] for _ in tight]
    for w in real:
        try:
            cx = (float(w["box"][0]) + float(w["box"][2])) / 2.0 - float(x0)
        except (TypeError, ValueError):
            return None
        inside = [k for k, (a, e) in enumerate(tight) if a - 0.5 * h <= cx <= e + 0.5 * h]
        if inside:
            k = min(inside, key=lambda c: abs(cx - (tight[c][0] + tight[c][1]) / 2.0))
        else:
            k = min(range(len(tight)), key=lambda c: min(abs(cx - tight[c][0]), abs(cx - tight[c][1])))
        parts[k].append(w)
    if any(not p for p in parts):
        return None
    return parts


def _join_cell_words(texts):
    try:
        from .ocr_engine import join_ocr_words

        return join_ocr_words(list(texts))
    except Exception:  # noqa: BLE001
        return " ".join(texts)


def split_table_cells(img, blocks, rules, rtl=False):
    """Tach dong OCR gop nhieu o (khoang trong >= 2.5 x chieu cao dong hoac
    duong ke doc cat ngang) thanh tung o. Tra (blocks_moi, so_dong_da_tach,
    so_dong_khong_chac_khong_tach)."""
    if rtl:
        return blocks, 0, 0
    out, n_split, n_unsure = [], 0, 0
    for b in blocks:
        text = (b.get("text") or "").strip()
        toks = text.split()
        if rules is not None and b.get("bbox") and not b.get("layout_protected"):
            # hop OCR CHAM duong ke (o bang) -> thu ve muc chu ca 2 chieu
            try:
                bx0, by0, bx1, by1 = (max(0, int(round(float(v)))) for v in b["bbox"])
                _pd = max(4, int(0.5 * (by1 - by0)))
                if rules[max(0, by0 - _pd):by1 + _pd, max(0, bx0 - _pd):bx1 + _pd].any():
                    nbb = _tight_rows(img, b["bbox"], rules, cols=True)
                    if tuple(nbb) != tuple(b["bbox"]):
                        b = dict(b, bbox=nbb)
            except Exception:  # noqa: BLE001
                pass
        if b.get("layout_protected") or len(toks) < 2 or not b.get("bbox"):
            out.append(b)
            continue
        try:
            r = _ink_columns(img, b["bbox"], rules)
        except Exception:  # noqa: BLE001
            r = None
        if r is None:
            out.append(b)
            continue
        x0, col, vrule = r
        h = max(1.0, float(b["bbox"][3]) - float(b["bbox"][1]))
        cuts = []
        for a, e in _runs(~col):
            if a == 0 or e == len(col):
                continue
            if (e - a) >= 2.5 * h or vrule[a:e].any():
                cuts.append((a, e))
        if not cuts:
            out.append(b)
            continue
        segs, s = [], 0
        for a, e in cuts:
            segs.append((s, a))
            s = e
        segs.append((s, len(col)))
        segs = [(a, e) for a, e in segs if col[a:e].any()]
        if len(segs) < 2:
            out.append(b)
            continue
        # cat bien trong cua moi o
        tight = []
        for a, e in segs:
            idx = [i for i in range(a, e) if col[i]]
            tight.append((idx[0], idx[-1] + 1))
        # token "|" la duong ke doc OCR doc nham - bo
        real = [t for t in toks if t.strip("|")]
        words = b.get("words") or []
        # V168-NEXT-5b (PC G2 p3 that, Chi Lens): dong may (Tesseract) doc CA HANG bang 1 dong; chu Lens gan vao
        # dong do xep theo TUNG DONG LENS (Lens doc o cot 2 roi o cot 3, cot 4...) chu KHONG theo x -> chia chu theo
        # TY LE BE RONG (gia dinh trai->phai) dua chu sang o KHAC: "suis Người bệnh tiếp tiêm tĩnh mạch 12 từ lợn
        # không nấu chín." / "2 g/lần, tiêm xúc với thực phẩm giờ/lần". QUY TAC CHUNG: chu co TOA DO that (box) ->
        # chia o theo TAM X cua tung chu (giu thu tu doc cua chu trong o); khong du toa do -> cach cu (ty le).
        parts, wparts = _assign_boxed_words(words, tight, x0, h), None
        if parts is not None:
            wparts = parts
            parts = [[str(w.get("text") or "") for w in p] for p in wparts]
        else:
            parts = _assign_tokens(real, tight, col, h)
        if parts is None:
            n_unsure += 1
            out.append(b)
            continue
        wl = [w for w in words if (w.get("text") or "").strip("|")] if len(words) == len(toks) else None
        wi = 0
        for ci, ((a, e), p) in enumerate(zip(tight, parts)):
            nb = dict(b)
            nb["text"] = _join_cell_words(p) if wparts is not None else " ".join(p)
            nb["bbox"] = _tight_rows(img, (x0 + a, b["bbox"][1], x0 + e, b["bbox"][3]), rules, cols=True)
            nb["cell_split"] = True
            # cho trong ben phai o (toi truoc o ke ben 0.5 x chieu cao dong /
            # truoc duong ke doc) - ban dich duoc viet rong ra trong o, khong
            # bi ep xuong dong khi o con trong (khong lan sang o ke ben).
            if ci + 1 < len(tight):
                room = x0 + tight[ci + 1][0] - 0.5 * h
                vr = [i for i in range(e, tight[ci + 1][0]) if vrule[i]]
                if vr:
                    room = min(room, x0 + vr[0] - 0.25 * h)
                nb["cell_room_x1"] = max(float(x0 + e), room)
            if wparts is not None:
                sub = wparts[ci]
                nb["words"] = sub
                cs = [float(w["conf"]) for w in sub if isinstance(w.get("conf"), (int, float)) and w["conf"] >= 0]
                if cs:
                    nb["conf"] = round(sum(cs) / len(cs), 1)
            elif wl is not None and len(wl) == len(real):
                sub = wl[wi:wi + len(p)]
                nb["words"] = sub
                cs = [float(w["conf"]) for w in sub if isinstance(w.get("conf"), (int, float)) and w["conf"] >= 0]
                if cs:
                    nb["conf"] = round(sum(cs) / len(cs), 1)
            wi += len(p)
            out.append(nb)
        n_split += 1
    return out, n_split, n_unsure


# ------------------------------------------------------------------ fix45 p3c: kieu chu trang scan
# Do that 2026-11-25 (p3c/serif/measure.py, 14 trang wintest + h6h9, 200 va
# 300 dpi): ty le TB be rong than doc / be day net ngang cua chu than bai:
# chu khong chan (Helvetica real_book, bia) 0.95-1.04; chu co chan (Liberation
# Serif / Times: interior, syn_*, medical_p) 1.34-1.49. Nguong 1.2 o giua.
SERIF_CONTRAST_MIN = 1.2
BOLD_STEM_RATIO = 1.3  # than doc dong / than doc trung vi trang -> chu dam


def _stroke_runs(ink, h):
    import numpy as np

    def runs(a):
        a = a.astype(np.int8)
        d = np.diff(np.pad(a, ((0, 0), (1, 1))), axis=1)
        s, e = np.where(d == 1), np.where(d == -1)
        r = e[1] - s[1]
        return r[(r >= 1) & (r <= 0.35 * h)]

    return runs(ink), runs(ink.T)


def _glyph_ink(gray):
    """Muc cua cac thanh phan CO KICH THUOC CHU than bai (bo ke bang, hinh,
    cham bui). Tra (mat_na, chieu_cao_chu_trung_vi) hoac (None, 0)."""
    import cv2
    import numpy as np

    _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ink = ink > 0
    n, lab, st, _c = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    if n < 30:
        return None, 0
    hs = st[1:, 3]
    big = hs[hs > 8]
    if big.size < 20:
        return None, 0
    med = float(np.median(big))
    keep = np.zeros(n, bool)
    keep[1:] = (st[1:, 3] >= 0.6 * med) & (st[1:, 3] <= 1.6 * med) & (st[1:, 2] <= 2 * med)
    return keep[lab], med


def page_font_style(img):
    """{'serif': bool|None, 'stem': be rong than doc TB (px)} cua chu than bai
    trang scan. Khong du chu / loi -> serif None (giu font mac dinh)."""
    try:
        import numpy as np

        gray = np.asarray(img.convert("L"))
        m, med = _glyph_ink(gray)
        if m is None:
            return {"serif": None, "stem": None}
        hr, vr = _stroke_runs(m, med)
        if hr.size < 200 or vr.size < 200:
            return {"serif": None, "stem": None}
        ratio = float(hr.mean()) / max(1e-6, float(vr.mean()))
        return {"serif": ratio >= SERIF_CONTRAST_MIN, "stem": float(hr.mean()), "ratio": round(ratio, 3),
                "glyph_h": med}
    except Exception:  # noqa: BLE001
        log.warning("page_font_style loi", exc_info=True)
        return {"serif": None, "stem": None}


def line_is_bold(img, bbox, page_stem, rules=None, page_rel=None):
    """Dong OCR in DAM: than doc TB >= 1.3 x trung binh trang."""
    if not page_stem:
        return False
    try:
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 10 or y1 - y0 < 6:
            return False
        gray = np.asarray(img.crop((x0, y0, x1, y1)).convert("L")).copy()
        if rules is not None:
            gray[rules[y0:y1, x0:x1] > 0] = 255
        import cv2

        # chu SANG tren nen TOI (bia): dao cuc tinh truoc khi lay muc
        _mode = cv2.THRESH_BINARY if float(np.median(gray)) < 110 else cv2.THRESH_BINARY_INV
        _t, ink = cv2.threshold(gray, 0, 255, _mode + cv2.THRESH_OTSU)
        hr, _vr = _stroke_runs(ink > 0, y1 - y0)
        if hr.size < 30:
            return False
        if page_rel:
            # chu lon hon han than bai (bia): than doc khong so sanh duoc. Do
            # theo CHIEU CAO KY TU (khong theo khung - o tieu de bang 2 dong
            # "Half-life / (days)" co khung cao gap doi nhung chu cung co).
            _n, _lab, _st, _c = cv2.connectedComponentsWithStats((ink > 0).astype(np.uint8), 8)
            _hh = _st[1:, 3][_st[1:, 3] >= 0.5 * float(page_rel)]
            if _hh.size >= 3 and float(np.median(_hh)) > 2.5 * float(page_rel):
                return False
        return float(hr.mean()) >= BOLD_STEM_RATIO * float(page_stem)
    except Exception:  # noqa: BLE001
        return False


def line_is_serif(img, bbox, rules=None):
    """Kieu chu 1 dong OCR: True co chan / False khong chan / None khong du
    muc de ket luan (dong ngan). Cung thuoc do do tuong phan net nhu
    page_font_style; dong can >= 150 doan net moi chieu."""
    try:
        import cv2
        import numpy as np

        W, H = img.size
        x0, y0, x1, y1 = (int(round(float(v))) for v in bbox)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1 - x0 < 20 or y1 - y0 < 8:
            return None
        gray = np.asarray(img.crop((x0, y0, x1, y1)).convert("L")).copy()
        if rules is not None:
            gray[rules[y0:y1, x0:x1] > 0] = 255
        _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        hr, vr = _stroke_runs(ink > 0, y1 - y0)
        if hr.size < 150 or vr.size < 150:
            return None
        ratio = float(hr.mean()) / max(1e-6, float(vr.mean()))
        # do that (p3c): tieu de sans dam interior_200 1.167; serif thuong
        # 1.33; serif dam syn_table 1.55
        if ratio >= SERIF_CONTRAST_MIN + 0.05:
            return True
        if ratio <= SERIF_CONTRAST_MIN - 0.02:
            return False
        return None
    except Exception:  # noqa: BLE001
        return None
