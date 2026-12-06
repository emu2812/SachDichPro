"""1.6.8 E3/G2 (De_xuat_moi_sau_167 E3): cho "except ...: pass" trong ocr_engine / translator / office ghi log
kem ma loi thay vi im lang.

- note(where, err): ghi 1 dong log E-INT-02 (toi da _MAX lan moi cho / moi lan chay app), CHI ten cho + loai loi
  (khong ghi noi dung loi: co the chua chu cua tai lieu - quy tac error_codes.log_event).
- counted=True: loi co the anh huong ket qua (phan file bi chep nguyen, kiem vang khong chay...) -> them vao
  report["internal_errors"] (neu co report) de bao cao cuoi luot co dong "App gap N loi nho".
Khong bao gio raise; khong doi luong xu ly cua cho goi.
"""

from __future__ import annotations

import threading
from collections import Counter

_MAX = 3
_LOCK = threading.Lock()
_SEEN = Counter()

# PREP-6 (E3): cho co the lam ket qua khac (bo qua 1 phep kiem / chep nguyen 1 phan / thieu vang) -> DEM vao luot
# dich dang chay, de cuoi luot co dong "App gap N loi nho..." (giong G2/N15 cua PDF). Cac cho chi la toi uu,
# ngu cho, dong tai nguyen -> chi ghi log.
COUNTED_SITES = frozenset({
    "office._translate_para_text",   # phep kiem so-viet-bang-chu / tu lap / tu choi online bi bo qua -> co the thieu vang
    "office._write_para_runs",       # khong xoa duoc ngat dong goc -> co the lap ngat dong
    "office._xlsx_flag_unit",        # khong ghi nho duoc o can to vang
    "office._xlsx_apply_flags",      # khong to vang duoc o Excel
    "office._inplace_xml_pass",      # phan XML hong -> chep nguyen, khong dich phan do
    "translator._rep",               # bao ve chu Viet nguon khong chay
    "translator._gloss_strict",      # danh sach thuat ngu chat thieu -> kiem thuat ngu yeu hon
    "ocr_engine._strip_protected_word",  # thieu tu dien -> bao ve chu OCR chi theo do dai
})
_JOB = None  # list khi dang co luot dich (begin_job ... end_job)


def note(where, err=None, report=None, counted=None, page=None):
    try:
        if counted is None:
            counted = where in COUNTED_SITES
        with _LOCK:
            _SEEN[where] += 1
            n = _SEEN[where]
            if counted and _JOB is not None and not isinstance(report, dict):
                _JOB.append({"where": where, "page": page,
                             "error": type(err).__name__ if err is not None else "-"})
        if n <= _MAX:
            from .error_codes import log_event

            log_event("WARNING" if counted else "INFO", "E-INT-02",
                      f"G2: loi nho da xu ly an toan o {where}: {type(err).__name__ if err is not None else '-'}")
        if counted and isinstance(report, dict):
            report.setdefault("internal_errors", []).append(
                {"where": where, "page": page, "error": type(err).__name__ if err is not None else "-"})
    except Exception:  # noqa: BLE001 - bo ghi log khong bao gio lam hong luot dich
        return


def seen(where=None):
    """So lan da gap (de test)."""
    with _LOCK:
        return _SEEN[where] if where is not None else sum(_SEEN.values())


def begin_job():
    """Bat dau dem loi nho cho 1 luot dich (PDF / Office). Goi lai = bat dau lai."""
    global _JOB
    with _LOCK:
        _JOB = []


def end_job():
    """Ket thuc luot: tra ve danh sach loi da dem (co the rong) va ngung dem."""
    global _JOB
    with _LOCK:
        items, _JOB = (_JOB or []), None
    return items


def summary_warning(report):
    """Them 1 dong canh bao g2_internal_errors neu report co internal_errors (dung chung PDF/Office)."""
    allr = (report or {}).get("internal_errors") or []
    if not allr:
        return None
    from .warn_i18n import wmsg as _w

    pages = sorted({r["page"] for r in allr if r.get("page")})
    msg = _w("g2_internal_errors", n=len(allr), p=", ".join(str(x) for x in pages[:20]) or "-")
    report.setdefault("warnings", []).append(msg)
    return msg
