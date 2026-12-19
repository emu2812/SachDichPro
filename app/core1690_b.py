"""1.6.9.0 lane B (4)+(5): nhan hinh day du + chinh thang trang quet
nghieng truoc Lens.

(5) Deskew: chi xoay khi goc do duoc CHAC CHAN (du dong chu, diem
projection-profile thang ro hon trang goc va ro hon cac goc ke). Khong
chac -> giu nguyen anh, khong doan. Anh goc khong bao gio bi sua: ham
tra ban sao da xoay + bao cao goc; khung chu Lens doc tren ban da xoay
duoc anh xa nguoc ve toa do anh goc (map_bbox_back) de cho vang/dich
van nam dung cho tren trang goc. Khong OCR, khong mang, khong dich lai.

Quy uoc goc (giong imageprep): ``angle`` = do nghieng nguoc chieu kim
dong ho cua trang; chinh thang bang imageprep.rotate(img, angle)
(tuc PIL rotate(-angle)). Trang thang: angle ~ 0, khong xoay.

(4) Nhan hinh: doi chieu tung dong chu goc trong hinh voi ket qua
(dich duoc / giu goc vang / trung goc vang / vang ngoai hinh). Dong
chua dich duoc = thieu, liet ke kem trang + khung + diem bam de giao
dien nhay toi dung cho; ban than cho thieu da duoc to vang o lop ve
(picture_text.redraw) - module nay chi dem/bao cao, khong tu ve.
"""
from __future__ import annotations

import math
import threading

MAX_DESKEW_DEG = 8.0
MIN_DESKEW_DEG = 0.4

_LOCK = threading.Lock()
_FIGURE_REPORTS = []
_DESKEW_REPORTS = []
_REGISTRY_MAX = 300


# ------------------------------------------------------------------ (5)
def _ink_threshold(arr):
    import numpy as np

    lo = float(np.percentile(arr, 5))
    hi = float(np.percentile(arr, 95))
    return min(210.0, max(70.0, (lo + hi) / 2.0))


def _row_runs(ink):
    """So dong chu uoc tinh tu phep chieu hang (run co muc, cao 4-90px
    o anh thu nho). Trang chi co 1-2 nhan roi rac -> it dong -> khong
    du chac de xoay."""
    import numpy as np

    has = ink.sum(axis=1) >= max(3.0, 0.004 * ink.shape[1])
    runs, start = 0, None
    for y, v in enumerate(has):
        if v and start is None:
            start = y
        elif not v and start is not None:
            if 4 <= y - start <= 90:
                runs += 1
            start = None
    if start is not None and 4 <= len(has) - start <= 90:
        runs += 1
    return runs


def detect_skew(img):
    """Do goc nghieng + do tin cay. Tra dict:
    {angle, confident, gain, peak, lines, ink_ratio, reason_vi}.
    Khong xoay gi o day; angle la goc CHINH THANG theo quy uoc tren."""
    out = {"angle": 0.0, "confident": False, "gain": 0.0, "peak": 1.0,
           "lines": 0, "ink_ratio": 0.0, "reason_vi": "không đo được"}
    try:
        import numpy as np
        from PIL import Image

        gray = img.convert("L")
        w, h = gray.size
        if min(w, h) < 80:
            out["reason_vi"] = "ảnh quá nhỏ, giữ nguyên"
            return out
        if w > 900:
            s = 900.0 / w
            gray = gray.resize((900, max(1, int(h * s))), Image.BILINEAR)
        arr = np.asarray(gray)
        thr = _ink_threshold(arr)
        ink_ratio = float((arr < thr).mean())
        out["ink_ratio"] = round(ink_ratio, 4)
        if ink_ratio < 0.0008 or ink_ratio > 0.40:
            out["reason_vi"] = "quá ít/quá nhiều mực, giữ nguyên"
            return out

        def score(ang):
            if abs(ang) < 0.05:
                rot = arr
            else:
                rot = np.asarray(Image.fromarray(arr).rotate(
                    -ang, resample=Image.BILINEAR, fillcolor=255))
            ink = (rot < thr).astype(np.float32)
            return float(ink.sum(axis=1).var())

        score0 = score(0.0)
        if score0 <= 0:
            return out
        coarse = [(i * 0.5, score(i * 0.5))
                  for i in range(-16, 17) if i]
        best_ang, best = max(coarse, key=lambda t: t[1])
        # Tinh chinh quanh dinh tho, buoc 0,1 do.
        fine = [(best_ang + d, score(best_ang + d))
                for d in (-0.4, -0.3, -0.2, -0.1, 0.1, 0.2, 0.3, 0.4)
                if abs(best_ang + d) <= MAX_DESKEW_DEG]
        for ang, sc in fine:
            if sc > best:
                best_ang, best = ang, sc
        gain = (best - score0) / score0
        rivals = [sc for ang, sc in coarse
                  if abs(ang - best_ang) > 1.0]
        peak = best / max(rivals) if rivals and max(rivals) > 0 else 1.0
        # Dong chu do tren ban DA thang (trang nghieng nhieu thi phep
        # chieu goc gop dong, dem thieu).
        rot = np.asarray(Image.fromarray(arr).rotate(
            -best_ang, resample=Image.BILINEAR, fillcolor=255))
        lines = _row_runs(rot < thr)
        out.update(angle=round(float(best_ang), 2),
                   gain=round(float(gain), 4), peak=round(float(peak), 4),
                   lines=int(lines))
        if abs(best_ang) < MIN_DESKEW_DEG:
            out["reason_vi"] = "trang đã thẳng"
        elif abs(best_ang) >= MAX_DESKEW_DEG - 0.05:
            out["reason_vi"] = "nghiêng quá lớn, không đoán"
        elif lines >= 3 and gain >= 0.03 and peak >= 1.01:
            out["confident"] = True
            out["reason_vi"] = "đủ dòng chữ, góc rõ"
        elif lines == 2 and gain >= 0.15 and peak >= 1.05:
            out["confident"] = True
            out["reason_vi"] = "2 dòng, góc rất rõ"
        else:
            out["reason_vi"] = "chưa đủ chắc, giữ nguyên"
        return out
    except Exception:  # noqa: BLE001 - do loi thi giu nguyen, khong doan
        return out


def deskew_for_lens(img, settings=None, page=None):
    """(anh_gui_Lens, bao_cao). Chi xoay khi detect_skew chac chan va
    cai dat ocr_deskew khong tat. Anh goc khong bi sua (tra ban sao
    khi xoay, tra chinh anh goc khi giu nguyen). Bao cao ghi so trang
    neu lop goi biet, de giao dien/log bao dung trang + goc."""
    rep = {"angle": 0.0, "applied": False, "confident": False,
           "gain": 0.0, "peak": 1.0, "lines": 0, "page": page,
           "reason_vi": "", "summary_vi": ""}
    if settings is not None and not settings.get("ocr_deskew", True):
        rep["reason_vi"] = "đã tắt chỉnh thẳng trong Cài đặt"
        rep["summary_vi"] = "Giữ nguyên trang (đã tắt chỉnh thẳng)."
        return img, rep
    det = detect_skew(img)
    rep.update({k: det[k] for k in
                ("angle", "confident", "gain", "peak", "lines",
                 "reason_vi")})
    if not det["confident"]:
        rep["angle"] = det["angle"] if abs(det["angle"]) >= MIN_DESKEW_DEG else 0.0
        rep["summary_vi"] = (
            f"Giữ nguyên trang, không xoay ({det['reason_vi']}).")
        return img, rep
    from . import imageprep

    out = imageprep.rotate(img.copy(), det["angle"])
    rep["applied"] = True
    where = f"Trang {page}: " if page else ""
    rep["summary_vi"] = (
        f"{where}trang nghiêng {det['angle']:+.1f}°, đã xoay chỉnh "
        f"thẳng trước khi Lens đọc (bản gốc giữ nguyên).")
    record_deskew(rep)
    return out, rep


def _rot_point(x, y, size, theta_deg):
    """Quay diem theo chieu nguoc kim dong ho theta do quanh tam anh
    (he toa do anh, y huong xuong) - cung chieu PIL rotate(theta)."""
    w, h = size
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    t = math.radians(theta_deg)
    dx, dy = x - cx, y - cy
    return (cx + dx * math.cos(t) + dy * math.sin(t),
            cy - dx * math.sin(t) + dy * math.cos(t))


def map_bbox(bbox, size, angle, back=False):
    """Anh xa khung giua anh goc va anh da chinh thang.

    back=False: khung tren anh GOC -> anh da thang.
    back=True:  khung Lens doc tren anh da thang -> anh GOC (dung de
    to vang/ve dich dung cho tren trang goc)."""
    if not bbox or abs(angle or 0.0) < 0.05:
        return [float(v) for v in bbox] if bbox else bbox
    theta = angle if back else -angle
    x0, y0, x1, y1 = (float(v) for v in bbox)
    pts = [_rot_point(x, y, size, theta)
           for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    return [min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts)]


# ------------------------------------------------------------------ (4)
_MISSING_REASONS = {
    "kept_yellow": "Lens không đọc được dòng này, giữ gốc + tô vàng",
    "same_yellow": "bản dịch trùng nguyên văn gốc, giữ gốc + tô vàng",
    "yellow_outside": "nằm trên nét hình, không tô lên hình, đã ghi khung vàng quanh hình",
    "missing": "chưa có bản dịch cho nhãn này, giữ gốc + tô vàng",
    "failed": "không vẽ được bản dịch lên hình, giữ gốc + tô vàng",
}


def figure_label_report(original_lines, outcomes, page=None,
                        image_size=None, image_key=None):
    """Doi chieu nhan goc vs ket qua tung dong.

    original_lines: [{'text','bbox'}...] (thu tu = outcomes).
    outcomes: [{'status','translation','reason_vi'}...]; status
    'translated'/'translated_yellow' = da dich; con lai = thieu.
    Tra bao cao + danh sach thieu kem trang/khung/diem bam."""
    rows, missing = [], []
    translated = 0
    for i, line in enumerate(original_lines or []):
        oc = (outcomes or [{}] * len(original_lines or []))[i] \
            if i < len(outcomes or []) else {}
        status = str(oc.get("status") or "missing")
        bbox = [float(v) for v in (line.get("bbox") or [0, 0, 0, 0])]
        row = {"index": i, "text": str(line.get("text") or ""),
               "translation": str(oc.get("translation") or ""),
               "status": status, "bbox": bbox, "page": page,
               "click": {"page": page, "bbox": bbox,
                         "center": [(bbox[0] + bbox[2]) / 2.0,
                                    (bbox[1] + bbox[3]) / 2.0]}}
        if status in ("translated", "translated_yellow", "kept_ok"):
            translated += 1
        else:
            row["reason_vi"] = str(
                oc.get("reason_vi")
                or _MISSING_REASONS.get(status, _MISSING_REASONS["missing"]))
            missing.append(row)
        rows.append(row)
    total = len(rows)
    where = f"Trang {page}: " if page else ""
    summary = (f"{where}nhãn hình {translated}/{total} đã dịch"
               + (f", còn {len(missing)} nhãn giữ gốc + tô vàng."
                  if missing else ", đủ hết."))
    return {"total": total, "translated": translated,
            "missing_count": len(missing), "missing": missing,
            "rows": rows, "complete": not missing, "page": page,
            "image_size": list(image_size) if image_size else None,
            "image_key": image_key, "summary_vi": summary}


def compare_label_sets(original_texts, translated_texts):
    """Doi chieu tap nhan goc vs tap da dich (dem theo so lan xuat
    hien, khong phan biet hoa/thuong/khoang trang). Cho lop goi chi
    co danh sach chu, khong co khung."""
    def norm(t):
        return " ".join(str(t or "").split()).casefold()

    pool = {}
    for t in translated_texts or []:
        pool[norm(t)] = pool.get(norm(t), 0) + 1
    missing = []
    for t in original_texts or []:
        k = norm(t)
        if pool.get(k):
            pool[k] -= 1
        else:
            missing.append(str(t))
    return {"total": len(original_texts or []),
            "translated": len(original_texts or []) - len(missing),
            "missing_count": len(missing), "missing_texts": missing,
            "complete": not missing}


# ------------------------------------------------------------- so ghi
def _record(store, rep, key_fields):
    if not rep:
        return rep
    sig = tuple(rep.get(k) for k in key_fields)
    with _LOCK:
        for old in store:
            if tuple(old.get(k) for k in key_fields) == sig:
                return old
        store.append(rep)
        del store[:-_REGISTRY_MAX]
    return rep


def record_figure_report(rep):
    """Ghi bao cao nhan hinh de giao dien liet ke (chong trung theo
    bam hinh + trang + tong so nhan khi xuat lai tu ban luu)."""
    if rep and rep.get("total"):
        return _record(_FIGURE_REPORTS, rep,
                       ("image_key", "page", "total", "missing_count"))
    return rep


def figure_reports():
    with _LOCK:
        return list(_FIGURE_REPORTS)


def missing_figure_labels():
    out = []
    for rep in figure_reports():
        out.extend(rep.get("missing") or [])
    return out


def record_deskew(rep):
    if rep and rep.get("applied"):
        return _record(_DESKEW_REPORTS, rep, ("page", "angle"))
    return rep


def deskew_reports():
    with _LOCK:
        return list(_DESKEW_REPORTS)


def clear_registries():
    with _LOCK:
        _FIGURE_REPORTS.clear()
        _DESKEW_REPORTS.clear()


# ------------------------------------------------------- don giao dien
# Bang chung gon giao dien 1.6.9.0 lane B: moi muc bo/gop deu co
# duong con lai (khong mat tinh nang). Test dem truoc/sau tren may
# that va doi chieu bang nay.
DECLUTTER_1690 = (
    {"where": "Menu Tệp", "removed": "Kiểm tra nhanh trước khi dịch",
     "kept_at": "nút Kiểm tra nhanh ở màn hình chính (btn_preflight)"},
    {"where": "Menu Tệp", "removed": "Dịch tiếp hôm nay",
     "kept_at": "nút Dịch tiếp hôm nay ở màn hình chính (btn_today)"},
    {"where": "Trình sửa", "removed": "nút Lọc",
     "kept_at": "đổi bộ lọc tự lọc; Enter ở ô Tìm/trang từ/trang đến"},
)
