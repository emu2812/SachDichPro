"""1.6.9.1 lane B: tach anh 2 trang sach + bo trang trang/trung.

Ba viec, deu theo nguyen tac CHAC MOI LAM, khong doan (giong
core1690_b): anh goc khong bao gio bi sua, moi quyet dinh kem ly do
tieng Viet de lop goi ghi bao cao/log, trang bi bo van phai xuat hien
trong file ket qua + bao cao (dem ro, khong mat am tham) - module nay
chi PHAN LOAI, lop goi chiu trach nhiem giu trang trong output va chi
bo qua Lens/Google cho trang skip_*.

(1) detect_two_page / split_two_page: anh chup/scan 2 trang sach canh
nhau. Chi chac khi DU cac tin hieu: khung ngang ti le trang sach,
ranh gay doc gan giua (lech tam >12% -> khong chac; yeu cau toi da
15%, lay chat hon), ranh it muc va thang (gan nhu khong dong chu nao
cat qua), ca 2 nua deu co muc + dong chu that, 2 nua can bang, va
ranh hoac toi hon nen trang (bong gay) hoac sang/trang sach ro rang
(khoang cach giua 2 trang). Trang bang ngang 1 trang: duong ke ngang
+ chu cat qua giua -> ranh day muc -> khong chac. Mot ben gan trang
-> khong chac. Tach giu nguyen chieu cao, chong lan vai px de khong
cat chu sat gay.

(2) page_ink_stats / is_blank_page: chi coi trang trang khi muc cuc
thap VA khong co cum muc nao dang ke VA khong co lop chu. Trang chi
co con dau / hinh nho / so trang: cum muc ro -> KHONG trang. Nguong
chat co y: bo sot 1 trang trang chi ton 1 luot Lens, bo nham trang co
chu la mat noi dung.

(3) page_fingerprint / classify_pages: van tay = bam chinh xac cua
anh thu nho chuan hoa + dhash cam nhan + anh thu nho luong tu hoa de
so pixel. Trung = bam chinh xac giong, hoac dhash rat gan + cung lop
kich thuoc + anh thu nho gan nhu khong khac pixel nao. Chu goc khac
chat (ke ca chi khac so trang/so lieu) -> giu, khong bo. Lan xuat
hien dau tien luon giu. Trang 1 (bia) co cum muc -> khong bao gio bo.
"""
from __future__ import annotations

import base64
import hashlib
import re

# --- nguong (chat, co y; xem docstring tung ham) -------------------
TWO_PAGE_MIN_ASPECT = 1.18      # khung ngang hon muc nay moi xet
TWO_PAGE_MAX_ASPECT = 1.85      # ngang hon nua: nua anh khong con la trang doc
TWO_PAGE_MAX_OFFCENTER = 0.12   # gay lech tam qua muc nay: khong chac
TWO_PAGE_MIN_HALF_INK = 0.0035  # moi nua phai co muc that
TWO_PAGE_MIN_ROWS = 3           # moi nua phai co dong chu that
TWO_PAGE_MAX_GUTTER_INK = 0.012  # ranh gay gan nhu khong muc
BLANK_MAX_INK = 0.0004          # ti le muc toi da cua trang trang
BLANK_MAX_CLUSTER = 40          # cum muc lon nhat (px o anh phan tich)
BLANK_MAX_CLUSTERS = 24         # nhieu cum roi = co the la chu mo, giu
COVER_MIN_CLUSTER = 25          # bia co cum muc tu muc nay: khong bo
DHASH_MAX_DIST = 3              # /64 bit, rat chat
THUMB_MAX_MAD = 2.0             # lech xam trung binh toi da (thang 0-255)
THUMB_MAX_DIFF_FRAC = 0.0004    # ti le pixel lech >24 muc xam toi da


# ------------------------------------------------------------------ chung
def _gray(img):
    """Anh xam PIL (ban sao neu can doi mode); chap nhan duong dan file.
    Khong sua anh goc."""
    if isinstance(img, str):
        from PIL import Image

        with Image.open(img) as im:
            return im.convert("L")
    if getattr(img, "mode", None) == "L":
        return img
    return img.convert("L")


def _analysis(img, max_w=1400, max_h=1800):
    """(anh xam thu nho de phan tich, ti le thu). Khong phong to."""
    from PIL import Image

    gray = _gray(img)
    w, h = gray.size
    s = min(1.0, max_w / max(1, w), max_h / max(1, h))
    if s < 1.0:
        gray = gray.resize((max(1, round(w * s)), max(1, round(h * s))),
                           Image.BILINEAR)
    return gray, s


def _ink_threshold(arr):
    """Nguong muc Otsu, kep [50, 220]. Trang gan nhu 1 mau (trang
    trang / xam deu): tra duoi muc nen de muc ~0 (khong bia muc).
    Bong gay xam vua nam tren nguong khi chu den ro (Otsu tach chu
    den khoi nen+bong), nen ranh gay khong bi dem la muc."""
    import numpy as np

    lo = float(np.percentile(arr, 5))
    hi = float(np.percentile(arr, 95))
    if hi - lo < 25.0:
        return lo - 5.0
    hist = np.bincount(arr.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total <= 0:
        return 210.0
    weight = np.cumsum(hist)
    mean_cum = np.cumsum(hist * np.arange(256))
    mean_total = mean_cum[-1] / total
    denom = weight * (total - weight)
    with np.errstate(divide="ignore", invalid="ignore"):
        between = np.where(
            denom > 0,
            (mean_total * weight - mean_cum) ** 2 / np.maximum(denom, 1),
            0.0)
    thr = float(np.argmax(between)) + 1.0
    return min(220.0, max(50.0, thr))


def _row_runs(ink):
    """So dong chu uoc tinh tu phep chieu hang (run co muc, cao vua
    phai). Khoi hinh dac cao khong dem la dong chu."""
    import numpy as np

    if ink.size == 0:
        return 0
    has = ink.sum(axis=1) >= max(3.0, 0.004 * ink.shape[1])
    max_run = max(30.0, 0.10 * ink.shape[0])
    runs, start = 0, None
    for y, v in enumerate(has):
        if v and start is None:
            start = y
        elif not v and start is not None:
            if 3 <= y - start <= max_run:
                runs += 1
            start = None
    if start is not None and 3 <= len(has) - start <= max_run:
        runs += 1
    return runs


def _clusters(ink):
    """(so cum, cum lon nhat px) lien thong 8 huong. Chi goi khi muc
    it (trang trang/dau/so trang); muc nhieu thi tra (None, None) -
    chac chan khong phai trang trang, khong can dem."""
    import numpy as np

    ys, xs = np.nonzero(ink)
    n = len(ys)
    if n == 0:
        return 0, 0
    if n > 20000:
        return None, None
    pts = set(zip(ys.tolist(), xs.tolist()))
    count, largest = 0, 0
    while pts:
        count += 1
        stack = [pts.pop()]
        size = 0
        while stack:
            y, x = stack.pop()
            size += 1
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (y + dy, x + dx)
                    if nb in pts:
                        pts.discard(nb)
                        stack.append(nb)
        largest = max(largest, size)
    return count, largest


# ------------------------------------------------- (2) muc / trang trang
def page_ink_stats(img):
    """Thong ke muc cua 1 trang (anh phan tich thu nho <=1200px ngang,
    bo khung vien ngoai 0,8% - vet den mep may scan khong lam trang
    trang thanh co chu; so trang/dau inset sau hon nen van thay).

    Tra {width, height, aspect, ink_ratio, ink_pixels, clusters,
    largest_cluster, text_rows, ink_bbox (ti le), mean_gray,
    threshold, scale}. clusters=None khi muc nhieu (khong can dem)."""
    out = {"width": 0, "height": 0, "aspect": 0.0, "ink_ratio": 0.0,
           "ink_pixels": 0, "clusters": None, "largest_cluster": None,
           "text_rows": 0, "ink_bbox": None, "mean_gray": 255.0,
           "threshold": 210.0, "scale": 1.0}
    try:
        import numpy as np

        gray, scale = _analysis(img, max_w=1200, max_h=1600)
        w, h = gray.size
        arr = np.asarray(gray)
        thr = _ink_threshold(arr)
        ink = arr < thr
        mx = max(2, round(w * 0.008))
        my = max(2, round(h * 0.008))
        if w > 4 * mx and h > 4 * my:
            ink[:my, :] = False
            ink[-my:, :] = False
            ink[:, :mx] = False
            ink[:, -mx:] = False
        n_ink = int(ink.sum())
        clusters, largest = (None, None)
        if n_ink <= 20000:
            clusters, largest = _clusters(ink)
        bbox = None
        if n_ink:
            ys, xs = np.nonzero(ink)
            bbox = [round(float(xs.min()) / w, 4),
                    round(float(ys.min()) / h, 4),
                    round(float(xs.max()) / w, 4),
                    round(float(ys.max()) / h, 4)]
        out.update(width=int(w), height=int(h),
                   aspect=round(w / max(1, h), 4),
                   ink_ratio=round(n_ink / max(1, w * h), 6),
                   ink_pixels=n_ink, clusters=clusters,
                   largest_cluster=largest, text_rows=_row_runs(ink),
                   ink_bbox=bbox, mean_gray=round(float(arr.mean()), 1),
                   threshold=round(float(thr), 1), scale=round(scale, 4))
        return out
    except Exception:  # noqa: BLE001 - khong do duoc thi coi nhu co chu
        out["ink_ratio"] = 1.0
        return out


def _blank_decision(stats, text_chars=0):
    """Quyet dinh trang trang tu thong ke muc. Chat: chi trang khi
    muc <=0,04%, cum lon nhat <=40px, <=24 cum, <=1 dong chu, khong
    lop chu, nen khong toi (anh toi deu khong phai trang trang)."""
    ink = float(stats.get("ink_ratio") or 0.0)
    largest = stats.get("largest_cluster")
    clusters = stats.get("clusters")
    base = {"is_blank": False, "blank": False, "confident": False,
            "ink_ratio": ink, "clusters": clusters,
            "largest_cluster": largest,
            "text_chars": int(text_chars or 0), "stats": stats}
    if int(text_chars or 0) > 0:
        base["reason_vi"] = "trang có lớp chữ, không phải trang trắng"
        return base
    if float(stats.get("mean_gray") or 255.0) < 160.0:
        base["reason_vi"] = "trang tối/màu đặc, không coi là trang trắng"
        return base
    if ink > BLANK_MAX_INK:
        base["reason_vi"] = (
            f"trang có mực ({ink * 100:.2f}% diện tích), "
            "không phải trang trắng")
        return base
    if largest is None or largest > BLANK_MAX_CLUSTER:
        base["reason_vi"] = (
            "trang có cụm mực rõ (dấu/hình/số trang), "
            "không phải trang trắng")
        return base
    if clusters is not None and clusters > BLANK_MAX_CLUSTERS:
        base["reason_vi"] = (
            "nhiều cụm mực rời (có thể là chữ mờ), giữ lại cho chắc")
        return base
    if int(stats.get("text_rows") or 0) > 1:
        base["reason_vi"] = "trang có dòng chữ mờ, giữ lại cho chắc"
        return base
    base.update(is_blank=True, blank=True, confident=True,
                reason_vi=("trang trắng (mực "
                           f"{ink * 100:.3f}%, không cụm mực, "
                           "không lớp chữ)"))
    return base


def is_blank_page(img, text_chars=0):
    """{is_blank, confident, ink_ratio, clusters, largest_cluster,
    text_chars, reason_vi, stats}. confident=True chi khi chac trang
    trang theo _blank_decision; con lai giu trang nhu thuong."""
    return _blank_decision(page_ink_stats(img), text_chars=text_chars)


# ------------------------------------------------------- (1) hai trang
def detect_two_page(img):
    """Nhan anh 2 trang sach canh nhau. Tra {is_two_page, confident,
    split_x (ti le), gutter_width (ti le), gutter_width_px, left_ink,
    right_ink, left_rows, right_rows, gutter_ink, aspect, reason_vi}.
    is_two_page == confident: chi True khi du moi tin hieu, con lai
    False kem ly do (khong doan, khong tach)."""
    out = {"is_two_page": False, "confident": False, "split_x": 0.5,
           "gutter_width": 0.0, "gutter_width_px": 0, "left_ink": 0.0,
           "right_ink": 0.0, "left_rows": 0, "right_rows": 0,
           "gutter_ink": 0.0, "aspect": 0.0,
           "reason_vi": "không đo được, giữ nguyên một trang"}
    try:
        import numpy as np

        gray0 = _gray(img)
        w0, h0 = gray0.size
        if min(w0, h0) < 160:
            out["reason_vi"] = "ảnh quá nhỏ, giữ nguyên một trang"
            return out
        aspect = w0 / float(h0)
        out["aspect"] = round(aspect, 4)
        if aspect < TWO_PAGE_MIN_ASPECT:
            out["reason_vi"] = (
                "khung dọc/gần vuông, là một trang, không tách")
            return out
        if aspect > TWO_PAGE_MAX_ASPECT:
            out["reason_vi"] = (
                "khung ngang quá rộng, nửa ảnh không phải trang sách "
                "dọc, không tách")
            return out
        gray, _s = _analysis(gray0, max_w=1600, max_h=1600)
        w, h = gray.size
        arr = np.asarray(gray)
        thr = _ink_threshold(arr)
        ink = arr < thr
        col = ink.mean(axis=0)  # ti le muc theo cot
        # Mat do muc 2 vung trang du kien (ngoai ranh giua).
        left_zone = ink[:, int(w * 0.04):int(w * 0.42)]
        right_zone = ink[:, int(w * 0.58):int(w * 0.96)]
        zone_ink = min(float(left_zone.mean()) if left_zone.size else 0.0,
                       float(right_zone.mean()) if right_zone.size else 0.0)
        # Tim tam ranh: cua so hep it muc nhat quanh giua, phat nhe
        # lech tam de chon ranh that gan giua nhat khi nhieu cho trang.
        half_win = max(2, round(w * 0.007))
        csum = np.concatenate(([0.0], np.cumsum(col)))
        lo_x, hi_x = int(w * 0.35), int(w * 0.65)
        best_x, best_score = w // 2, None
        for x in range(lo_x, hi_x + 1):
            a, b = max(0, x - half_win), min(w, x + half_win + 1)
            band = float((csum[b] - csum[a]) / max(1, b - a))
            score = band + 0.02 * abs(x / w - 0.5)
            if best_score is None or score < best_score:
                best_x, best_score = x, score
        # Mo rong ranh khi cot con it muc.
        col_thr = max(0.005, 0.18 * zone_ink)
        smooth_k = max(3, (w // 200) | 1)
        kernel = np.ones(smooth_k) / smooth_k
        col_s = np.convolve(col, kernel, mode="same")
        gx0 = best_x
        while gx0 > int(w * 0.30) and col_s[gx0 - 1] <= col_thr:
            gx0 -= 1
        gx1 = best_x
        while gx1 < int(w * 0.70) and col_s[gx1 + 1] <= col_thr:
            gx1 += 1
        split_x = (gx0 + gx1) / 2.0 / w
        # Bong gay la dai toi ro rang: tam dai toi moi la gay that,
        # vung trang hai ben le trang khong doi xung lam lech tam
        # vung it muc (do PC: 47,9% thay vi 50%).
        try:
            _col_mean = arr.mean(axis=0)
            _bg0 = float(np.median(arr))
            _dark = _col_mean < _bg0 - 6.0
            if _dark[best_x]:
                _dx0 = best_x
                while _dx0 > int(w * 0.30) and _dark[_dx0 - 1]:
                    _dx0 -= 1
                _dx1 = best_x
                while _dx1 < int(w * 0.70) and _dark[_dx1 + 1]:
                    _dx1 += 1
                if 0.004 <= (_dx1 - _dx0 + 1) / w <= 0.13:
                    split_x = (_dx0 + _dx1) / 2.0 / w
        except Exception:  # noqa: BLE001 - giu tam vung it muc
            pass
        gutter_w = (gx1 - gx0 + 1) / w
        left = ink[:, :gx0]
        right = ink[:, gx1 + 1:]
        left_ink = float(left.mean()) if left.size else 0.0
        right_ink = float(right.mean()) if right.size else 0.0
        gutter = ink[:, gx0:gx1 + 1]
        gutter_ink = float(gutter.mean()) if gutter.size else 0.0
        gutter_rows = (float((gutter.sum(axis=1) > 0).mean())
                       if gutter.size else 0.0)
        left_rows = _row_runs(left)
        right_rows = _row_runs(right)

        def _span(region):
            ys = np.nonzero(region.any(axis=1))[0]
            if len(ys) == 0:
                return 0.0, 0.0, 0.0
            return (float(ys.min()) / h, float(ys.max()) / h,
                    float(ys.max() - ys.min()) / h)

        l_top, _lb, l_span = _span(left)
        r_top, _rb, r_span = _span(right)
        gutter_mean = float(arr[:, gx0:gx1 + 1].mean())
        bg_median = float(np.median(arr))
        out.update(split_x=round(float(split_x), 4),
                   gutter_width=round(float(gutter_w), 4),
                   gutter_width_px=int(round(gutter_w * w0)),
                   left_ink=round(left_ink, 4),
                   right_ink=round(right_ink, 4),
                   left_rows=int(left_rows), right_rows=int(right_rows),
                   gutter_ink=round(gutter_ink, 4),
                   gutter_rows=round(gutter_rows, 4),
                   gutter_mean=round(gutter_mean, 1),
                   bg_median=round(bg_median, 1))

        def _no(reason):
            out["reason_vi"] = reason
            return out

        if abs(split_x - 0.5) > TWO_PAGE_MAX_OFFCENTER:
            return _no("rãnh giữa lệch tâm quá nhiều, không chắc là "
                       "gáy sách, không tách")
        if not (0.008 <= gutter_w <= 0.18):
            # Le trang sach rong lam vung it muc quanh gay rong toi
            # ~18% be ngang (do cong PC); bang ngang van bi loai boi
            # kiem muc cat qua ranh o duoi.
            return _no("không thấy rãnh gáy rõ ở giữa, không tách")
        if left_ink < TWO_PAGE_MIN_HALF_INK or \
                right_ink < TWO_PAGE_MIN_HALF_INK:
            return _no("một bên gần như trắng, không chắc là hai "
                       "trang, không tách")
        if min(left_ink, right_ink) < 0.30 * max(left_ink, right_ink):
            return _no("hai bên mực lệch nhau quá nhiều, không chắc "
                       "là hai trang, không tách")
        if left_rows < TWO_PAGE_MIN_ROWS or \
                right_rows < TWO_PAGE_MIN_ROWS:
            return _no("một bên ít dòng chữ, không chắc là trang "
                       "sách, không tách")
        if min(left_rows, right_rows) < 0.35 * max(left_rows, right_rows):
            return _no("số dòng hai bên lệch nhau quá nhiều, không "
                       "tách")
        if gutter_ink > TWO_PAGE_MAX_GUTTER_INK or \
                gutter_ink > 0.30 * min(left_ink, right_ink) or \
                gutter_rows > 0.10:
            return _no("chữ/đường kẻ cắt qua giữa (giống một trang "
                       "bảng ngang), không tách")
        if l_span < 0.30 or r_span < 0.30 or abs(l_top - r_top) > 0.10:
            return _no("hai bên không thẳng hàng như hai trang sách, "
                       "không tách")
        shadow = gutter_mean <= bg_median - 6.0
        light_gap = gutter_mean >= bg_median + 8.0
        clean_gap = gutter_w >= 0.02 and gutter_ink <= 0.004
        if not (shadow or light_gap or clean_gap):
            return _no("chưa thấy rãnh gáy tối/sáng rõ, không tách")
        out.update(is_two_page=True, confident=True,
                   reason_vi=("ảnh hai trang sách: rãnh gáy ở "
                              f"{split_x * 100:.1f}% bề ngang, hai bên "
                              f"đều có chữ ({left_rows}/{right_rows} "
                              "dòng)"))
        return out
    except Exception:  # noqa: BLE001 - do loi thi giu nguyen, khong doan
        return out


def split_two_page(img, overlap_px=8):
    """(trai, phai, bao_cao) khi chac 2 trang; (None, None, bao_cao)
    khi khong chac. Hai nua giu nguyen chieu cao, chong lan
    overlap_px quanh gay de khong cat chu sat gay. Anh goc khong bi
    sua (crop tra ban sao)."""
    rep = detect_two_page(img)
    rep = dict(rep, overlap_px=int(overlap_px or 0), split_px=None,
               left_size=None, right_size=None, summary_vi="")
    if not rep["confident"]:
        rep["summary_vi"] = ("Giữ nguyên một trang, không tách ("
                             + rep["reason_vi"] + ").")
        return None, None, rep
    w, h = img.size
    split_px = min(w - 2, max(1, round(rep["split_x"] * w)))
    ov = max(0, int(overlap_px or 0))
    left = img.crop((0, 0, min(w, split_px + ov), h))
    right = img.crop((max(0, split_px - ov), 0, w, h))
    rep.update(split_px=int(split_px), left_size=list(left.size),
               right_size=list(right.size),
               summary_vi=(f"Đã tách ảnh hai trang tại "
                           f"{rep['split_x'] * 100:.1f}% bề ngang "
                           f"(chồng lấn {ov}px, bản gốc giữ nguyên)."))
    return left, right, rep


# ------------------------------------------- (3) van tay / phan loai
def page_fingerprint(img):
    """Van tay 1 trang: {exact, dhash, width, height, aspect,
    size_class, ink_ratio, clusters, largest_cluster, blank_confident,
    mean_gray, thumb}. exact = sha256 anh thu nho xam 64x80 chuan
    hoa; dhash 64 bit (9x8); thumb = anh thu nho luong tu hoa 8 muc
    (base64) de classify_pages so pixel chat hon dhash."""
    from PIL import Image

    gray = _gray(img)
    w, h = gray.size
    thumb_img = gray.resize((64, 80), Image.BILINEAR)
    thumb_bytes = thumb_img.tobytes()
    exact = hashlib.sha256(b"64x80:" + thumb_bytes).hexdigest()
    small = gray.resize((9, 8), Image.BILINEAR)
    px = list(small.tobytes())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1]
                                  else 0)
    stats = page_ink_stats(gray)
    blank = _blank_decision(stats, text_chars=0)
    quant = bytes(v // 8 for v in thumb_bytes)
    aspect = w / max(1, h)
    return {"exact": exact, "dhash": f"{bits:016x}",
            "width": int(w), "height": int(h),
            "aspect": round(aspect, 4), "size_class": f"{aspect:.2f}",
            "ink_ratio": stats["ink_ratio"],
            "clusters": stats["clusters"],
            "largest_cluster": stats["largest_cluster"],
            "blank_confident": bool(blank["confident"]),
            "mean_gray": stats["mean_gray"],
            "thumb": base64.b64encode(quant).decode("ascii")}


def _dhash_dist(a, b):
    try:
        return bin(int(str(a), 16) ^ int(str(b), 16)).count("1")
    except (TypeError, ValueError):
        return 64


def _same_size_class(a, b):
    try:
        return abs(float(a["aspect"]) - float(b["aspect"])) <= 0.04
    except (KeyError, TypeError, ValueError):
        return bool(a.get("size_class")) and \
            a.get("size_class") == b.get("size_class")


def _thumb_diff(a, b):
    """(lech xam trung binh, ti le pixel lech >24) giua 2 thumb luong
    tu hoa; (None, None) khi thieu thumb (van tay ben ngoai cap)."""
    try:
        ta = base64.b64decode(a["thumb"])
        tb = base64.b64decode(b["thumb"])
    except Exception:  # noqa: BLE001
        return None, None
    if not ta or len(ta) != len(tb):
        return None, None
    diffs = [abs(x - y) for x, y in zip(ta, tb)]
    mad = sum(diffs) / len(diffs) * 8.0
    frac = sum(1 for d in diffs if d > 3) / len(diffs)
    return mad, frac


def _text_differs_materially(a, b):
    """Chu goc khac chat: khac day so (so trang/so lieu/dose) hoac
    tuong dong <98,5%. Mot ben trong, ben kia co chu -> khac chat."""
    ta = " ".join(str(a or "").split()).casefold()
    tb = " ".join(str(b or "").split()).casefold()
    if not ta and not tb:
        return False
    if not ta or not tb:
        return True
    if re.findall(r"\d+(?:[.,]\d+)?", ta) != \
            re.findall(r"\d+(?:[.,]\d+)?", tb):
        return True
    if ta == tb:
        return False
    import difflib

    return difflib.SequenceMatcher(None, ta, tb).ratio() < 0.985


def _is_duplicate(fp, page, kept_fp, kept_page):
    """(trung?, khoang cach dhash). Chat: chu goc khac chat thi khong
    bao gio trung; dhash gan phai kem cung lop kich thuoc va anh thu
    nho gan nhu khong khac pixel (khac so trang o goc trang lam thumb
    khac du de giu lai ke ca khi khong co chu goc)."""
    dist = _dhash_dist(fp.get("dhash"), kept_fp.get("dhash"))
    if _text_differs_materially(page.get("orig_text"),
                                 kept_page.get("orig_text")):
        return False, dist
    ca, cb = int(page.get("text_chars") or 0), \
        int(kept_page.get("text_chars") or 0)
    if ca > 0 and cb > 0 and abs(ca - cb) > max(20, 0.02 * max(ca, cb)):
        return False, dist
    if fp.get("exact") and fp.get("exact") == kept_fp.get("exact"):
        return True, dist
    if dist > DHASH_MAX_DIST or not _same_size_class(fp, kept_fp):
        return False, dist
    mad, frac = _thumb_diff(fp, kept_fp)
    if mad is None:
        # Van tay ngoai cap khong co thumb: chi dhash cuc gan moi bo.
        return dist <= 2, dist
    if mad > THUMB_MAX_MAD or frac > THUMB_MAX_DIFF_FRAC:
        return False, dist
    ia, ib = fp.get("ink_ratio"), kept_fp.get("ink_ratio")
    if ia is not None and ib is not None and abs(ia - ib) > 0.005:
        return False, dist
    return True, dist


def classify_pages(pages):
    """Phan loai danh sach trang truoc Lens/Google.

    pages: [{page, img va/hoac fingerprint, text_chars, orig_text?}].
    Tra list cung thu tu [{page, action: keep|skip_blank|
    skip_duplicate, duplicate_of, reason_vi, ink_ratio,
    dhash_distance}]. Trang dau tien cua moi noi dung luon giu; trang
    trang chi bo khi chac trang; bia trang 1 co cum muc khong bao gio
    bo. Lop goi VAN phai giu trang skip_* trong file ket qua + bao cao
    (dem ro ly do), chi bo qua Lens/Google."""
    rows = []
    kept = []  # (fp, page_dict) cua trang da giu, de so trung
    for entry in pages or []:
        entry = dict(entry or {})
        page_no = entry.get("page")
        fp = entry.get("fingerprint")
        if fp is None and entry.get("img") is not None:
            try:
                fp = page_fingerprint(entry["img"])
            except Exception:  # noqa: BLE001 - khong do duoc thi giu
                fp = None
        fp = dict(fp or {})
        text_chars = int(entry.get("text_chars") or 0)
        row = {"page": page_no, "action": "keep", "duplicate_of": None,
               "reason_vi": "giữ trang, dịch như thường",
               "ink_ratio": fp.get("ink_ratio"), "dhash_distance": None}
        largest = fp.get("largest_cluster")
        cover_with_ink = (
            page_no == 1
            and ((largest is not None and largest >= COVER_MIN_CLUSTER)
                 or float(fp.get("ink_ratio") or 0.0) > BLANK_MAX_INK))
        if cover_with_ink:
            row["reason_vi"] = ("trang 1 (bìa) có mực, luôn giữ, "
                                "không bỏ")
            rows.append(row)
            if fp:
                kept.append((fp, entry))
            continue
        if fp.get("blank_confident") and text_chars == 0:
            row.update(action="skip_blank",
                       reason_vi=("trang trắng, bỏ qua Lens/Google, "
                                  "vẫn giữ trang trong file kết quả"))
            rows.append(row)
            continue
        dup_of, dup_dist = None, None
        if fp:
            for kept_fp, kept_entry in kept:
                is_dup, dist = _is_duplicate(fp, entry,
                                             kept_fp, kept_entry)
                if is_dup:
                    dup_of, dup_dist = kept_entry.get("page"), dist
                    break
        if dup_of is not None:
            row.update(action="skip_duplicate", duplicate_of=dup_of,
                       dhash_distance=dup_dist,
                       reason_vi=(f"trùng trang {dup_of}, bỏ qua "
                                  "Lens/Google, vẫn giữ trang trong "
                                  "file kết quả"))
            rows.append(row)
            continue
        rows.append(row)
        if fp:
            kept.append((fp, entry))
    return rows


def summary_vi(rows):
    """Tom tat tieng Viet cho log/bao cao: dem giu/bo trang trang/bo
    trung kem so trang. Trang bo van nam trong file ket qua."""
    rows = list(rows or [])
    keep = [r for r in rows if r.get("action") == "keep"]
    blank = [r for r in rows if r.get("action") == "skip_blank"]
    dup = [r for r in rows if r.get("action") == "skip_duplicate"]
    parts = [f"{len(rows)} trang: giữ {len(keep)}"]
    if blank:
        parts.append("bỏ trang trắng " + ", ".join(
            str(r.get("page")) for r in blank))
    if dup:
        parts.append("bỏ trang trùng " + ", ".join(
            f"{r.get('page')} (trùng {r.get('duplicate_of')})"
            for r in dup))
    if not blank and not dup:
        parts.append("không bỏ trang nào")
    return "; ".join(parts) + " (trang bỏ vẫn giữ trong file kết quả)."
