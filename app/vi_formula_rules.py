# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
# Source: pdf2zh/rules.py lines 18-28 (MATH_OPERATOR_PATTERN, PROSE_WORD_PATTERN,
# MATH_FUNCTION_PATTERN, STACKED_TOKEN_PATTERN) and 119-218 (_rect, _inside_any,
# formula_regions), copied verbatim. VI's rules.py carries no per-file
# copyright header; attribution: Lê Ngọc Gia Huy (huyg.ai), pdf2zh core forked
# from PDFMathTranslate 1.9.11 (Byaidu et al.), all AGPL-3.0. See
# THIRD_PARTY_NOTICES.md. SachDich Pro is AGPL-3.0 (LICENSE).
# SachDich Pro additions (marked "SachDich:") are below the verbatim part:
# block_is_formula_region() maps VI's pixel-mask regions onto our text blocks,
# is_display_equation() catches one-line display equations whose operands are
# words ("F · Dose / CL", "(140 − age) × weight") which VI only protects through
# its DocLayout-YOLO model (not shipped in SachDich Pro).
"""Bao ve cong thuc viet bang FONT VAN XUOI (khong co font toan hoc).

Do H2H 2026-11-24 (fix45/digital_h2h): trang cong thuc duoc dong dang Word
(Times + chi so duoi), SachDich truoc ban va nay gui 3/5 cong thuc hien thi
di dich va viet lai -> hong (mat vi tri chi so, "Dose" bi dich, phan so lech
gach ngang). VI giu nguyen ca 5. Module nay la phan VI-verbatim + 1 luat hinh
hoc cua ta; khoi bi nhan la cong thuc -> GIU NGUYEN chu goc (khong redact,
khong dich) - an toan theo cau tao: sai thi chi de lai cong thuc tieng Anh.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

MATH_OPERATOR_PATTERN = re.compile(
    r"[=≤≥≈≠±×÷·∑∫√∞∝+*/^]"
)
PROSE_WORD_PATTERN = re.compile(r"[a-z]{3,}")
MATH_FUNCTION_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:sin|cos|tan|cot|sec|csc|log|ln|exp|min|max|lim|det|mod)(?![A-Za-z])",
    re.IGNORECASE,
)
STACKED_TOKEN_PATTERN = re.compile(
    r"[A-Za-z\u0370-\u03ff][A-Za-z\u0370-\u03ff0-9%]*"
)


def _rect(value: Sequence[Any]) -> tuple[float, float, float, float] | None:
    if len(value) < 4:
        return None
    try:
        return tuple(float(item) for item in value[:4])
    except (TypeError, ValueError):
        return None


def _inside_any(
    rectangle: tuple[float, float, float, float],
    regions: Iterable[Sequence[Any]],
) -> bool:
    x0, y0, x1, y1 = rectangle
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for region in regions:
        bounds = _rect(region)
        if bounds is None:
            continue
        rx0, ry0, rx1, ry1 = bounds
        if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
            return True
    return False


def formula_regions(
    blocks: Iterable[Sequence[Any]],
    words: Iterable[Sequence[Any]],
    *,
    stacked_exclusions: Iterable[Sequence[Any]] = (),
) -> list[tuple[float, float, float, float]]:
    """Return ordinary-font regions whose exact mathematical layout must survive.

    The layout model catches dedicated formula fonts well, but technical PDFs
    often typeset equations in the same font as their prose. Operator-heavy
    blocks without prose words are equations. A second geometry rule catches an
    inline stacked fraction such as F1/b0 even when it sits inside a prose block.
    """
    protected: list[tuple[float, float, float, float]] = []
    for block in blocks:
        bounds = _rect(block)
        if bounds is None or len(block) < 5:
            continue
        compact = " ".join(str(block[4]).split())
        prose_candidate = MATH_FUNCTION_PATTERN.sub("", compact)
        if (
            compact
            and MATH_OPERATOR_PATTERN.search(compact)
            and PROSE_WORD_PATTERN.search(prose_candidate) is None
        ):
            protected.append(bounds)

    candidates = list(words)
    exclusions = tuple(stacked_exclusions)
    for index, upper in enumerate(candidates):
        upper_bounds = _rect(upper)
        if upper_bounds is None or len(upper) < 8:
            continue
        upper_text = str(upper[4])
        if (
            len(upper_text) > 4
            or STACKED_TOKEN_PATTERN.fullmatch(upper_text) is None
            or not any(character.isdigit() for character in upper_text)
            or _inside_any(upper_bounds, exclusions)
        ):
            continue
        ux0, uy0, ux1, uy1 = upper_bounds
        for lower in candidates[index + 1 :]:
            lower_bounds = _rect(lower)
            if lower_bounds is None or len(lower) < 8:
                continue
            if upper[5] != lower[5] or upper[6] == lower[6]:
                continue
            lower_text = str(lower[4])
            if (
                len(lower_text) > 4
                or STACKED_TOKEN_PATTERN.fullmatch(lower_text) is None
                or not any(character.isdigit() for character in lower_text)
                or _inside_any(lower_bounds, exclusions)
            ):
                continue
            lx0, ly0, lx1, ly1 = lower_bounds
            overlap = max(0.0, min(ux1, lx1) - max(ux0, lx0))
            smaller_width = min(ux1 - ux0, lx1 - lx0)
            centre_gap = abs((uy0 + uy1) / 2 - (ly0 + ly1) / 2)
            max_height = max(uy1 - uy0, ly1 - ly0)
            if (
                smaller_width > 0
                and overlap / smaller_width >= 0.6
                and 2 < centre_gap <= 1.5 * max_height
            ):
                protected.append(
                    (
                        min(ux0, lx0),
                        min(uy0, ly0),
                        max(ux1, lx1),
                        max(uy1, ly1),
                    )
                )
    return protected


# ---------------------------------------------------------------- SachDich:
# Ap vung cong thuc (VI ve len mat na pixel) vao khoi chu cua ta: khoi duoc
# bao ve khi >= 60% dien tich khoi nam trong 1 vung (vung phan so xep chong
# nho nam giua doan van KHONG lam ca doan bi giu nguyen).
BLOCK_COVER_MIN = 0.60
# Phuong trinh hien thi: 1 dong, co toan tu quan he, <= 2 tu van xuoi va
# (co so phuong trinh "(4.3)" o cuoi HOAC nam giua vung chu).
RELATION_PATTERN = re.compile(r"[=≤≥≈≠]")
EQUATION_NUMBER_PATTERN = re.compile(r"\(\s*\d+(?:[.\-]\d+)*[a-z]?\s*\)\s*$")
DISPLAY_MAX_PROSE_WORDS = 2
CENTRE_TOLERANCE = 0.08
MIN_INDENT = 0.10


def block_is_formula_region(bbox, regions) -> bool:
    x0, y0, x1, y1 = bbox
    area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if area <= 0:
        return False
    for r in regions:
        ix = min(x1, r[2]) - max(x0, r[0])
        iy = min(y1, r[3]) - max(y0, r[1])
        if ix > 0 and iy > 0 and ix * iy >= BLOCK_COVER_MIN * area:
            return True
    return False


def is_display_equation(block, text_left, text_right) -> bool:
    """1 dong cong thuc hien thi viet bang font van xuoi.

    block: khoi cua pdf_translate.extract_blocks (can 'text', 'bbox',
    'spans'). text_left/right: le trai/phai vung chu cua trang."""
    lines = block.get("spans") or []
    if not lines:
        return False
    # 1 HANG nhin thay: chi so duoi/tren va so phuong trinh co the la
    # "dong" rieng trong dict cua PyMuPDF -> do chieu cao thay vi dem dong.
    x0, y0, x1, y1 = block["bbox"]
    size = float(block.get("size") or 0) or max(
        (float(sp.get("size") or 0) for ln in lines for sp in ln), default=0.0
    )
    if len(lines) > 1 and (size <= 0 or (y1 - y0) > 1.8 * size):
        return False
    text = " ".join(str(block.get("text", "")).split())
    if not text or not RELATION_PATTERN.search(text):
        return False
    words = PROSE_WORD_PATTERN.findall(MATH_FUNCTION_PATTERN.sub("", text))
    if len(words) > DISPLAY_MAX_PROSE_WORDS:
        return False
    if EQUATION_NUMBER_PATTERN.search(text):
        return True
    width = text_right - text_left
    if width <= 0:
        return False
    centre = (x0 + x1) / 2
    return (
        abs(centre - (text_left + text_right) / 2) <= CENTRE_TOLERANCE * width
        and x0 >= text_left + MIN_INDENT * width
    )
