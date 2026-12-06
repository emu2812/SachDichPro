# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
# Source: pdf2zh/ocr.py (OcrLine 67-77, _ink_mask 391-406, _local_ink_mask
# 409-458, _residual_ink_fraction 797-813, final dilation + cv2.inpaint NS
# 1037-1047, MAX_RESIDUAL_INK). VI's ocr.py carries no per-file copyright
# header; attribution: Lê Ngọc Gia Huy (huyg.ai), pdf2zh core forked from
# PDFMathTranslate 1.9.11 (Byaidu et al.), all AGPL-3.0. See
# THIRD_PARTY_NOTICES.md.
# SachDich Pro is AGPL-3.0 (LICENSE).
"""Xoa chu goc tren anh scan theo DUNG NET CHU (khong che hinh chu nhat).

VI xoa dong OCR bang mat na hinh net chu + cv2.inpaint (Navier-Stokes) va
kiem tra "con muc goc" sau khi xoa; dong nao khong tach duoc net chu an toan
thi KHONG xoa. O SachDich Pro truoc fix45: che bang hinh chu nhat 1 mau (trung
vi vong vien) -> tren nen chuyen mau/anh bia hien ro o chu nhat. Module nay
lam theo VI cho TUNG DONG: tra ve anh vung dong da xoa (PNG) de dat dung cho;
khong duoc (None) -> app quay ve cach cu (che 1 mau) - khong bao gio te hon.

Chi dung cv2 + numpy (da co trong requirements, opencv headless). Moi loi
-> None (fail soft)."""

from __future__ import annotations

import math
from dataclasses import dataclass

MAX_RESIDUAL_INK = 0.02  # VI: >2% diem van con muc goc -> khong dung ban xoa
INPAINT_RADIUS = 3.0  # VI profile "enhanced" (300 dpi - dpi mac dinh cua ta)


@dataclass(frozen=True)
class OcrLine:
    text: str
    polygon: tuple
    confidence: float

    @property
    def bbox(self):
        xs = [point[0] for point in self.polygon]
        ys = [point[1] for point in self.polygon]
        return min(xs), min(ys), max(xs), max(ys)


def _local_ink_mask(image, line):
    """Return a glyph-shaped mask, refusing boxes that cannot be isolated safely."""
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    polygon = np.rint(np.asarray(line.polygon)).astype(np.int32)
    polygon[:, 0] = np.clip(polygon[:, 0], 0, width - 1)
    polygon[:, 1] = np.clip(polygon[:, 1], 0, height - 1)
    region = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(region, polygon, 255)
    area = int(np.count_nonzero(region))
    if area < 16:
        return None

    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    # (fix45: bo trung vi vien toan cuc cua ban goc VI - thay bang nen cuc bo.)
    # fix45 (bia sach thu nghiem, dong nho "SEVENTH EDITION"): nen co gradient doc
    # (sang o tren, toi o duoi) - dung trung vi TOAN CUC lam p65 cua do
    # chenh lech bi day len 24, mat na bo sot net moc mo cua chu (chi
    # chenh 17-21 muc) -> con "bong ma" sau inpaint. Uoc luong nen CUC BO
    # bang anh lam mo manh (loai vung chu), do chenh lech theo tung diem.
    # Nhuong net muc cua chu phai bien mat khoi anh nen: sigma bang ~0.6
    # chieu cao dong (chu nho 53 px -> sigma 30, chu lon 153 px -> sigma 90).
    # Sigma nho (9) de lai "bong" cua chu trong anh nen, day p65 len cao
    # va mat na bo sot net moc mo.
    _sig = max(9.0, 0.6 * max(1.0, line.bbox[3] - line.bbox[1]))
    _bg = cv2.GaussianBlur(gray, (0, 0), _sig)
    _bg = np.where(region > 0, _bg, gray).astype(np.float32)
    difference = np.abs(gray.astype(np.float32) - _bg).astype(np.uint8)
    values = difference[region > 0]
    threshold = max(12, int(np.percentile(values, 65)))
    mask = np.where((region > 0) & (difference >= threshold), 255, 0).astype(np.uint8)

    count = int(np.count_nonzero(mask))
    coverage = count / area
    if count < 8 or not 0.005 <= coverage <= 0.45:
        return None

    components, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
    filtered = np.zeros_like(mask)
    line_height = max(1.0, line.bbox[3] - line.bbox[1])
    for component in range(1, components):
        component_width = stats[component, cv2.CC_STAT_WIDTH]
        component_height = stats[component, cv2.CC_STAT_HEIGHT]
        component_area = stats[component, cv2.CC_STAT_AREA]
        if component_area < 2:
            continue
        if component_width > line_height * 5 and component_height < line_height * 0.25:
            continue
        filtered[labels == component] = 255
    if np.count_nonzero(filtered) < 8:
        return None
    dilation = max(1, int(round(line_height * 0.04)))
    return cv2.dilate(
        filtered,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilation * 2 + 1,) * 2),
        iterations=1,
    )


def _residual_ink_fraction(image, line):
    """Measure dark contrast left inside a supposedly cleaned text polygon."""
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    polygon = np.rint(np.asarray(line.polygon)).astype(np.int32)
    polygon[:, 0] = np.clip(polygon[:, 0], 0, width - 1)
    polygon[:, 1] = np.clip(polygon[:, 1], 0, height - 1)
    region = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(region, polygon, 255)
    border = cv2.dilate(region, np.ones((5, 5), dtype=np.uint8), iterations=1)
    border = cv2.subtract(border, region)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    samples = gray[border > 0]
    if samples.size < 8:
        return 1.0
    background = float(np.median(samples))
    residual = (region > 0) & (np.abs(gray.astype(np.float32) - background) >= 24)
    return float(np.count_nonzero(residual)) / max(1, int(np.count_nonzero(region)))


def _residual_ink_fraction_t(image, line, thr):
    """Nhu _residual_ink_fraction nhung nguong chenh lech tuy chon."""
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    polygon = np.rint(np.asarray(line.polygon)).astype(np.int32)
    polygon[:, 0] = np.clip(polygon[:, 0], 0, width - 1)
    polygon[:, 1] = np.clip(polygon[:, 1], 0, height - 1)
    region = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(region, polygon, 255)
    border = cv2.subtract(cv2.dilate(region, np.ones((5, 5), dtype=np.uint8)), region)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    samples = gray[border > 0]
    if samples.size < 8:
        return 1.0
    residual = (region > 0) & (np.abs(gray.astype(np.float32) - float(np.median(samples))) >= thr)
    return float(np.count_nonzero(residual)) / max(1, int(np.count_nonzero(region)))


def _ghost_fraction(image, line):
    """Ty le diem trong vung dong lech khoi nen cuc bo >= 12 muc (net chu
    con sot sau inpaint, ke ca khi kiem tra 24 muc cua VI cho qua)."""
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    polygon = np.rint(np.asarray(line.polygon)).astype(np.int32)
    polygon[:, 0] = np.clip(polygon[:, 0], 0, width - 1)
    polygon[:, 1] = np.clip(polygon[:, 1], 0, height - 1)
    region = np.zeros((height, width), dtype=np.uint8)
    cv2.fillConvexPoly(region, polygon, 255)
    if int(np.count_nonzero(region)) < 16:
        return 1.0
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    # So voi nen LAM MO NHE (sigma 3): net chu con sot la vet DAI (>3 px),
    # con nhieu JPEG nen chi la diem le (<3 px) va bi mo lam mo theo.
    bg = cv2.GaussianBlur(gray, (0, 0), 3).astype(np.float32)
    dev = np.abs(gray.astype(np.float32) - bg)
    return float(np.count_nonzero((region > 0) & (dev >= 12))) / max(1, int(np.count_nonzero(region)))


FLAT_TEXTURE_MAX = 6.0  # do lech chuan (muc xam) cua nen quanh dong de coi la "nen don"


def _flatten_if_plain(cleaned, mask, line_h):
    """Vung mask (+ halo) -> nen min tu diem khong phai chu, CHI khi nen
    quanh do la nen don (do lech chuan <= FLAT_TEXTURE_MAX sau khi bo
    gradient). Tra anh (co the la anh cu)."""
    import cv2
    import numpy as np

    try:
        h = max(4.0, float(line_h))
        halo_k = max(3, 2 * int(round(h * 0.06)) + 1)
        reg = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (halo_k, halo_k))) > 0
        w = (~reg).astype(np.float32)
        if w.sum() < 50:
            return cleaned
        sig = max(3.0, h * 0.5)
        img = cleaned.astype(np.float32)
        wb = cv2.GaussianBlur(w, (0, 0), sig)
        bg = np.empty_like(img)
        for c in range(img.shape[2]):
            bg[..., c] = cv2.GaussianBlur(img[..., c] * w, (0, 0), sig) / np.maximum(wb, 1e-3)
        ring = cv2.dilate(reg.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        ring &= ~reg
        if ring.sum() < 30 or (wb[reg] < 0.002).any():
            return cleaned  # nen khong du thong tin quanh vung xoa
        dev = (img - bg)[ring]
        if float(np.std(dev)) > FLAT_TEXTURE_MAX:
            return cleaned  # nen co hoa van/anh -> giu NS
        out = cleaned.copy()
        out[reg] = np.clip(np.rint(bg[reg]), 0, 255).astype(np.uint8)
        return out
    except Exception:  # noqa: BLE001
        return cleaned


def _clean_with_mask(cv2, crop, mask, line, lh):
    """Inpaint vung dong voi 1 mat na + 3 kiem tra (con muc / bong ma). Tra anh da xoa hoac None."""
    # VI 1040-1047: no them 1 diem (vien chu khu rang cua) roi inpaint NS.
    # SachDich (do that bia sach thu nghiem): vien JPEG quanh chu trang co lon tren
    # nen mau con "bong ma" voi 3x3 cua VI; no them ~10% chieu cao dong
    # (k=15 o dong 153px) -> sach (img/clinical_dilate.png).
    _k = max(3, 2 * int(round(lh * 0.05)) + 1)
    mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_k, _k)), iterations=1)
    cleaned = cv2.inpaint(crop, mask, INPAINT_RADIUS, cv2.INPAINT_NS)
    # fix45 p3 (do that bia sach thu nghiem, "IMMUNOLOGY" -> vet "OGY" mo con lai
    # 8-12 muc sau inpaint NS; trang y khoa: vet "on/confirms" ~8 muc):
    # NS keo vien chu/halo JPEG vao giua vung xoa thanh vet loang. Nen
    # DON (giay, mang mau, gradient nhe) -> thay vung xoa (+ vien halo)
    # bang NEN MIN uoc tu diem KHONG phai chu (tich chap chuan hoa - chu
    # khong lot vao). Nen co hoa van (anh) -> giu ket qua NS nhu cu.
    cleaned = _flatten_if_plain(cleaned, mask, lh)
    chk = cleaned
    if _residual_ink_fraction(chk, line) > MAX_RESIDUAL_INK:
        return None
    # SachDich (do that tren bia sach thu nghiem 2026-11-24): chu IN HOA dam co lon
    # tren nen mau - mat na nguong p65 cua VI bo sot vien chu -> con "bong
    # ma" ma kiem tra 24 muc cua VI khong bat. Kiem tra chat hon (12 muc);
    # khong dat -> None -> che 1 mau (sach hon bong ma).
    if _residual_ink_fraction_t(chk, line, 12) > MAX_RESIDUAL_INK:
        return None
    # fix45: kiem tra "bong ma" sau inpaint theo tung dong (nen gradient):
    # net chu con sot lai lech khoi nen cuc bo >= 12 muc. Vuot 0.5% thi
    # khong dung ban xoa (che 1 mau sach hon).
    if _ghost_fraction(chk, line) > 0.005:
        return None
    return cleaned


def clean_line_patch(img, bbox_px, out_px, extra=2, protect=None):
    """SachDich: xoa net chu 1 dong OCR tren anh PIL `img`.

    bbox_px: khung chu cua dong (pixel); out_px: vung tra ve (pixel) - dung
    bang vung truoc day bi che 1 mau (khong lan sang dong ben canh).
    Tra (png_bytes, bg_rgb_0_1) - anh vung out_px da xoa net chu; hoac None
    neu khong tach duoc net chu an toan / con muc goc > 2% / thieu cv2
    (app quay ve che 1 mau nhu cu - khong bao gio te hon).
    protect: mat na uint8 CA TRANG (app/scan_rules.page_rule_mask) - pixel
    duong ke bang: KHONG dua vao mat na xoa (giu nguyen pixel goc) va khong
    tinh la "muc con sot" khi kiem tra (fix45 p3: truoc day duong ke trong
    vung dong -> kiem tra "con muc goc" truot -> che 1 mau xoa luon duong ke)."""
    try:
        import cv2
        import numpy as np
    except Exception:  # noqa: BLE001
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox_px)
        # fix45 p3: chu lon (tieu de bia ~150 px) - hop Tesseract hut vai px o
        # chan/dinh chu -> phan net ngoai hop khong vao mat na, con lai thanh
        # vet mo (bia sach thu nghiem chan "CLINICAL"). Le theo ty le chieu cao dong,
        # van bi gioi han trong out_px (vung che) nen khong lan sang dong khac.
        extra = max(float(extra), 0.04 * (y1 - y0))
        x0, y0, x1, y1 = x0 - extra, y0 - extra, x1 + extra, y1 + extra
        ox0, oy0, ox1, oy1 = (int(round(float(v))) for v in out_px)
        W, H = img.size
        # VI _ink_mask: cat vung dong co le (khong xu ly ca trang).
        margin = max(8, int((y1 - y0) * 0.1) + 4)
        left = max(0, min(int(x0), ox0) - margin)
        top = max(0, min(int(y0), oy0) - margin)
        right = min(W, max(int(math.ceil(x1)), ox1) + margin)
        bottom = min(H, max(int(math.ceil(y1)), oy1) + margin)
        ox0, oy0 = max(ox0, 0), max(oy0, 0)
        ox1, oy1 = min(ox1, W), min(oy1, H)
        if right <= left or bottom <= top or ox1 <= ox0 or oy1 <= oy0:
            return None
        crop = np.asarray(img.crop((left, top, right, bottom)).convert("RGB")).copy()
        poly = ((x0 - left, y0 - top), (x1 - left, y0 - top), (x1 - left, y1 - top), (x0 - left, y1 - top))
        line = OcrLine("", poly, 1.0)
        prot = None
        if protect is not None:
            prot = protect[top:bottom, left:right] > 0
            if prot.shape != crop.shape[:2] or not prot.any():
                prot = None
        orig_crop = crop
        if prot is not None:
            # duong ke tam lap bang nen xung quanh -> mat na net chu / inpaint
            # / kiem tra chi thay CHU; pixel duong ke goc dan lai o cuoi.
            crop = cv2.inpaint(crop, prot.astype(np.uint8) * 255, INPAINT_RADIUS, cv2.INPAINT_TELEA)
        mask = _local_ink_mask(crop, line)
        if mask is None:
            return None
        # V168-NEXT-5b (PC G2 p6 that: vet xam "(" o le trai dong "bacterium progidisum"): net chu cua DONG BEN
        # (duoi chu 'y' cua "tuyến" dong tren) cham sat mep tren vung dong -> khong nam trong mat na -> inpaint NS
        # KEO net do vao vung xoa thanh vet xam ma 3 kiem tra (chi do trong hop dong) khong bat. QUY TAC CHUNG: muc
        # chu trong DAI LE (vung cat quanh out_px) cung vao mat na - chi lam NGUON inpaint sach hon, anh tra ve van
        # chi la out_px (khong dong vao dong ben ngoai vung che).
        masks = [mask]
        try:
            _ex = OcrLine("", ((max(0, ox0 - left), 0), (min(right, ox1) - left, 0),
                               (min(right, ox1) - left, bottom - top), (max(0, ox0 - left), bottom - top)), 1.0)
            _em = _local_ink_mask(crop, _ex)
            if _em is not None:
                _mb = cv2.bitwise_or(mask, _em)
                if int(np.count_nonzero(_mb)) != int(np.count_nonzero(mask)):
                    # V168-NEXT-5c (PC G2 p10 that: mat na DAI LE lam 3 kiem tra truot -> None -> app ve lai net 'ẩ'
                    # cua "Chẩn" thanh dau mau den): thu mat na dai le TRUOC, khong dat thi thu mat na CU (nhu 5b
                    # truoc) - khong bao gio te hon duong cu.
                    masks = [_mb, mask]
        except Exception:  # noqa: BLE001
            pass
        cleaned = None
        for _m0 in masks:
            _c = _clean_with_mask(cv2, crop, _m0, line, y1 - y0)
            if _c is not None:
                cleaned = _c
                break
        if cleaned is None:
            return None
        if prot is not None:
            cleaned = cleaned.copy()
            cleaned[prot] = orig_crop[prot]  # duong ke bang: pixel goc
        out = cleaned[oy0 - top:oy1 - top, ox0 - left:ox1 - left]
        if out.size == 0:
            return None
        ok, enc = cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
        if not ok:
            return None
        ix0, iy0 = max(0, int(x0 - left)), max(0, int(y0 - top))
        reg = cleaned[iy0:int(math.ceil(y1 - top)), ix0:int(math.ceil(x1 - left))].reshape(-1, 3)
        if reg.size == 0:
            reg = out.reshape(-1, 3)
        bg = tuple(float(v) / 255.0 for v in np.median(reg, axis=0))
        return enc.tobytes(), bg
    except Exception:  # noqa: BLE001
        return None
