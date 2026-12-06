"""1.6.8 lean 5: "Dịch thử 3 trang" + ước tính thời gian cả sách (DEFERRED_vi mục 5).

Dịch thử = dùng đúng tính năng "Trang:" có sẵn (khoảng "1-3" cho mỗi file) -> cùng đường dịch/xuất thật; khi xong
lấy thời gian THẬT đã chạy chia cho số trang thử, nhân với tổng số trang -> ước tính (ghi rõ là ước tính: Google có
thể chậm/nhanh hơn, trang scan lâu hơn trang chữ). Dịch tiếp ("Tất cả") dùng lại 3 trang đã dịch (RANGE).
Dịch thử KHÔNG kích hoạt ngủ/tắt máy khi xong.
"""

from __future__ import annotations

import os

TRIAL_PAGES = 3


def pdf_page_count(path):
    try:
        import fitz

        d = fitz.open(path)
        try:
            return len(d)
        finally:
            d.close()
    except Exception:  # noqa: BLE001
        return None


def plan(paths, n=TRIAL_PAGES):
    """-> (so_trang_thu, tong_so_trang, so_file_khong_dem_duoc). Chi PDF dem duoc trang."""
    trial, total, unknown = 0, 0, 0
    for p in paths or ():
        c = pdf_page_count(p) if str(p).lower().endswith(".pdf") and os.path.isfile(p) else None
        if not c:
            unknown += 1
            continue
        trial += min(n, c)
        total += c
    return trial, total, unknown


def estimate_s(elapsed_s, trial_pages, total_pages):
    """Thoi gian uoc tinh cho PHAN CON LAI (giay) hoac None khi khong du du lieu."""
    if not trial_pages or not total_pages or elapsed_s is None or elapsed_s <= 0:
        return None
    return elapsed_s / trial_pages * max(0, total_pages - trial_pages)


def fmt_duration(sec, t):
    """t(key, **kw) -> '~ 2 giờ 5 phút' / '< 1 phút'."""
    if sec is None:
        return "?"
    m = int(round(sec / 60.0))
    if m < 1:
        return t("eta_lt1m")
    if m < 60:
        return t("eta_min", m=m)
    return t("eta_hm", h=m // 60, m=m % 60)
