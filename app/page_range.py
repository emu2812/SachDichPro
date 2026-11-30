"""RANGE (v1.6.7): dich theo KHOANG TRANG.

O "Trang:" tren man chinh: mac dinh "Tat ca"; nhan "1-50", "120-130",
"1,3,5-9" (khoang trang, dau "–"/"—" deu duoc; trung/chong -> gop).
Kiem hop le TRUOC khi dich (nguoc, ngoai so trang, rong, chu la -> bao ro,
KHONG bat dau).

Quy uoc noi bo:
- "spec" = chuoi chuan 1-based, vd "1-5,8,10-12"; "" = tat ca trang.
  Chuoi (khong phai set) de di qua paused_job.json / PendingUpgrades / opts
  ma khong mat (cac noi do chi giu kieu str/int/bool).
- "pages" = set chi so trang 0-based.

Module thuan (khong Tk) -> test logic khong can giao dien.
"""

from __future__ import annotations

import json
import os
import re

# Moi cach viet "tat ca" o 3 ngon ngu giao dien (+ khong dau, + "*").
_ALL_WORDS = {
    "", "*", "all", "all pages", "tất cả", "tat ca", "tất cả trang", "tat ca trang",
    "toutes", "tout", "toutes les pages", "tous",
}
_DASHES = "-\u2013\u2014\u2212\u2010\u2011"  # - – — − ‐ ‑
_TOKEN = re.compile(r"^(\d+)(?:\s*[" + _DASHES + r"]\s*(\d+))?$")


class RangeError(ValueError):
    """Khoang trang khong hop le. ``code`` = ma ly do (khoa i18n range_err_<code>),
    ``info`` = tham so cho cau bao (token sai, so trang...)."""

    def __init__(self, code, **info):
        super().__init__(code)
        self.code = code
        self.info = info


def is_all(text, all_labels=()):
    """True = o "Trang:" dang la "Tat ca" (bat ky ngon ngu nao)."""
    t = " ".join(str(text or "").split()).strip().lower()
    if t in _ALL_WORDS:
        return True
    return any(t == " ".join(str(lb).split()).strip().lower() for lb in all_labels if lb)


def parse(text, n_pages=None, all_labels=(), allow_empty=False):
    """Doc o "Trang:" -> set chi so 0-based, hoac None = tat ca trang.

    Raise RangeError (khong bao gio doan y user):
      empty   - o trong (chi khi allow_empty=False)
      bad     - chu la / dinh dang sai (info: tok)
      zero    - trang 0 (trang bat dau tu 1)
      reversed- "50-1" (info: tok, a, b)
      beyond  - vuot so trang cua sach (info: n, tok) - chi khi biet n_pages
    """
    raw = str(text if text is not None else "")
    norm = " ".join(raw.split()).strip()
    if not norm:
        if allow_empty:
            return None
        raise RangeError("empty")
    if is_all(norm, all_labels):
        return None
    pages = set()
    for tok in re.split(r"[,;]", norm):
        tok = tok.strip()
        if not tok:
            continue  # "1,,3" / dau phay cuoi -> bo qua phan rong
        m = _TOKEN.match(tok)
        if not m:
            raise RangeError("bad", tok=tok[:20])
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) is not None else a
        if a < 1 or b < 1:
            raise RangeError("zero", tok=tok)
        if b < a:
            raise RangeError("reversed", tok=tok, a=a, b=b)
        if n_pages is not None and b > int(n_pages):
            raise RangeError("beyond", tok=tok, n=int(n_pages))
        if b - a > 200000:  # chan so khong lo (chu la / go nham)
            raise RangeError("bad", tok=tok[:20])
        pages.update(range(a - 1, b))
    if not pages:
        raise RangeError("empty")
    return pages


def to_spec(pages):
    """set 0-based -> chuoi chuan 1-based "1-5,8"; None -> ""."""
    if pages is None:
        return ""
    s = sorted(int(p) for p in pages)
    out = []
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[j] + 1:
            j += 1
        out.append(str(s[i] + 1) if i == j else f"{s[i] + 1}-{s[j] + 1}")
        i = j + 1
    return ",".join(out)


def from_spec(spec, n_pages=None):
    """Chuoi chuan (opts["page_range"]) -> set 0-based (cat ve n_pages), None = tat ca.
    Chuoi hong (vd tay sua file) -> raise RangeError (KHONG doan "tat ca": dich
    ca cuon co the gui di nhung trang user khong chon)."""
    if spec is None or str(spec).strip() == "":
        return None
    pages = parse(spec, None)
    if pages is None:
        return None
    if n_pages is not None:
        pages = {p for p in pages if p < int(n_pages)}
    return pages


def clip(pages, n_pages):
    """Cat khoang ve so trang cua 1 file (dot nhieu file dung chung 1 khoang).
    Tra ve (set_da_cat_hoac_None, so_trang_bi_cat)."""
    if pages is None:
        return None, 0
    inside = {p for p in pages if p < int(n_pages)}
    return inside, len(pages) - len(inside)


def display(pages, sep="–"):
    """set 0-based -> "1–5, 8" cho nguoi doc (dau gach ngan)."""
    spec = to_spec(pages)
    return ", ".join(part.replace("-", sep) for part in spec.split(",")) if spec else ""


def complement(pages, n_pages):
    """Trang KHONG nam trong khoang (0-based) - de bao "chua dich theo lua chon"."""
    if pages is None:
        return set()
    return {p for p in range(int(n_pages)) if p not in pages}


# ---------------------------------------------------------------- trang da dich (qua khoi dong lai)
# Dot dich THEO KHOANG xong -> ghi trang da dich cua tung file (kem dau van tay
# file goc + khoa lua chon dich). Lan sau dich khoang khac (ke ca sau khi tat
# may) -> dung lai cac trang do (khong OCR/dich lai) va ban dich PDF gom DU cac
# trang da dich. Ghi nguyen tu (tmp -> replace); hong/khong doc duoc -> coi nhu
# trong (chi mat phan "dung lai", khong bao gio vo dot dich).
_DONE_FILE = "range_done.json"
_DONE_MAX = 30


def _done_path():
    from . import config

    return os.path.join(config.BASE_DIR, _DONE_FILE)


def file_sig(path):
    try:
        st = os.stat(path)
        return [int(st.st_size), int(st.st_mtime)]
    except OSError:
        return None


def load_done():
    try:
        with open(_done_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_done(data):
    path = _done_path()
    try:
        if len(data) > _DONE_MAX:  # giu cac sach moi nhat
            keep = sorted(data.items(), key=lambda kv: -float((kv[1] or {}).get("ts") or 0))[:_DONE_MAX]
            data = dict(keep)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, default=str)
        os.replace(tmp, path)
        return True
    except Exception:  # noqa: BLE001 - khong ghi duoc chi mat phan "dung lai"
        return False


def done_pages_for(path, key):
    """Trang da dich (list dict) cua file ``path`` voi khoa lua chon ``key`` -
    chi khi file goc chua doi (dau van tay)."""
    ent = load_done().get(os.path.abspath(path))
    if not isinstance(ent, dict) or ent.get("key") != key or ent.get("sig") != file_sig(path):
        return []
    return [p for p in (ent.get("pages") or []) if isinstance(p, dict)]
