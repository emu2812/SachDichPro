"""1.6.8 lean 2: "Báo cáo sau dịch" - đối chiếu LIỀU / ĐƠN VỊ cả sách (DEFERRED_vi mục 2).

CHỈ BÁO CÁO - không sửa chữ nào, không tô thêm vàng, không gửi mạng.

Đối chiếu THEO TRANG (chữ gốc trang i <-> bản dịch trang i):
  - mỗi liều/số đo có đơn vị ở chữ gốc ("5 mg/kg", "0,5 mL", "10⁹/l" không tính - không có đơn vị) phải có
    trong bản dịch với CÙNG giá trị và CÙNG đơn vị (giá trị so theo quy ước dấu thập phân của từng ngôn ngữ,
    dùng chung quality._num_key);
  - thiếu ở bản dịch -> "lệch"; cùng giá trị nhưng đổi sang đơn vị DỄ NHẦM (mg<->mcg/µg, mL<->L, IU<->U,
    mmol<->µmol) -> "đơn vị dễ nhầm" (nguy hiểm nhất, đứng đầu);
  - bảng liều: mỗi liều gốc + các trang có nó + có/không thấy ở bản dịch.
Giới hạn: theo trang, không theo câu; Google có thể đổi "units" thành "đơn vị" (được hiểu là U).
"""

from __future__ import annotations

import re
import unicodedata

MAX_LIST = 20

_NUM = r"\d+(?:[.,]\d+)*"
# don vi -> nhom chuan. Thu tu: dai truoc ngan.
_UNIT_MAP = [
    (r"đơn\s+vị\s+quốc\s+tế", "iu"), (r"unités?\s+internationales?", "iu"), (r"international\s+units?", "iu"),
    (r"mcg|µg|μg|ug", "mcg"), (r"mg", "mg"), (r"ng", "ng"), (r"kg", "kg"), (r"g", "g"),
    (r"mmol", "mmol"), (r"µmol|μmol|umol", "umol"), (r"meq|mEq", "meq"),
    (r"ml|mL", "ml"), (r"dl|dL", "dl"), (r"lít|lit|litres?|liters?|l|L", "l"),
    (r"iu|IU|UI|ui", "iu"), (r"units?|unités?|đơn\s+vị|U", "u"),
    (r"mmHg", "mmhg"),
]
_UNIT_RE = "|".join(f"(?:{p})" for p, _ in _UNIT_MAP)
DOSE_RE = re.compile(
    r"(?<![\w.,])(" + _NUM + r")(?:\s*[-–—]\s*(" + _NUM + r"))?\s*(" + _UNIT_RE + r")"
    r"((?:\s*/\s*(?:kg|m²|m2|ngày|day|jour|j|h|giờ|hour|min|phút|l|L|lít|dL|ml|mL|liều|dose))*)(?![\w])",
    re.IGNORECASE,
)
CONFUSABLE = ({"mg", "mcg", "ng", "g"}, {"ml", "l", "dl"}, {"u", "iu"}, {"mmol", "umol"})
_PER = {"day": "d", "ngày": "d", "jour": "d", "j": "d", "h": "h", "giờ": "h", "hour": "h", "min": "m", "phút": "m",
        "kg": "kg", "m²": "m2", "m2": "m2", "l": "l", "lít": "l", "dl": "dl", "ml": "ml", "liều": "dose", "dose": "dose"}


def _n(s):
    return unicodedata.normalize("NFC", str(s or ""))


def _unit(u):
    u = re.sub(r"\s+", " ", u.strip())
    for p, k in _UNIT_MAP:
        if re.fullmatch(p, u, re.IGNORECASE):
            return k
    return u.lower()


def _conv(lang, text, other=None):
    from .quality import _guess_convention, num_convention

    return num_convention(lang) or _guess_convention(text, other)


def _key(raw, conv):
    from .quality import _num_key

    k = _num_key(raw, conv)
    return k[1] if k[0] == "v" else "~" + raw


def doses(text, conv):
    """[(khoa, nhan_hien_thi, don_vi_chuan)] cua 1 doan chu."""
    out = []
    for m in DOSE_RE.finditer(_n(text)):
        a, b, u, per = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        uk = _unit(u)
        pk = "/".join(_PER.get(x.strip().lower(), x.strip().lower()) for x in per.split("/") if x.strip())
        val = _key(a, conv) + ("-" + _key(b, conv) if b else "")
        out.append(((val, uk, pk), m.group(0).strip(), uk))
    return out


def check(pages, src_lang="en", dst_lang="vi"):
    """Tra dict: doses (bang lieu), mismatch, confusable, n_pages, n_doses."""
    table = {}  # nhan goc chuan -> {"label", "pages", "miss_pages"}
    mismatch, confusable = [], []
    n_pages = 0
    for i, p in enumerate(pages or ()):
        if not isinstance(p, dict) or p.get("office") or p.get("blank"):
            continue
        o, t = _n(p.get("orig")), _n(p.get("trans"))
        if not o.strip() or not t.strip():
            continue
        n_pages += 1
        pno = int(p.get("page_no", i)) + 1
        co = _conv(src_lang, o)
        ct = _conv(dst_lang, t, co)
        src = doses(o, co)
        dst = doses(t, ct)
        left = [d[0] for d in dst]
        for key, label, uk in src:
            ent = table.setdefault(key, {"label": label, "pages": [], "miss_pages": []})
            if pno not in ent["pages"]:
                ent["pages"].append(pno)
            if key in left:
                left.remove(key)
                continue
            if pno not in ent["miss_pages"]:
                ent["miss_pages"].append(pno)
            twin = next((k for k in left if k[0] == key[0] and k[2] == key[2] and k[1] != uk
                         and any(uk in g and k[1] in g for g in CONFUSABLE)), None)
            if twin is not None:
                left.remove(twin)
                lab_t = next(d[1] for d in dst if d[0] == twin)
                confusable.append({"page": pno, "src": label, "dst": lab_t})
            else:
                mismatch.append({"page": pno, "src": label})
    rows = sorted(table.values(), key=lambda e: (not e["miss_pages"], e["pages"][0]))
    return {"doses": rows, "mismatch": mismatch, "confusable": confusable, "n_pages": n_pages,
            "n_doses": sum(len(e["pages"]) for e in rows)}


def _pages(ps):
    ps = list(ps)
    return ", ".join(str(x) for x in ps[:12]) + (" …" if len(ps) > 12 else "")


def format_lines(rep, t):
    """t(key, **kw). Tra (dong tom tat | None, [dong chi tiet]). Khong co lieu nao -> (None, [])."""
    if not rep or not rep.get("doses"):
        return None, []
    nc, nm = len(rep["confusable"]), len(rep["mismatch"])
    head = t("dose_head", p=rep["n_pages"], n=rep["n_doses"], bad=nm, conf=nc)
    det = [t("dose_detail_head")]
    for c in rep["confusable"][:MAX_LIST]:
        det.append(t("dose_line_conf", page=c["page"], src=c["src"], dst=c["dst"]))
    for m in rep["mismatch"][:MAX_LIST]:
        det.append(t("dose_line_miss", page=m["page"], src=m["src"]))
    more = max(0, nc - MAX_LIST) + max(0, nm - MAX_LIST)
    if more:
        det.append(t("term_more", n=more))
    det.append(t("dose_table_head"))
    for e in rep["doses"][:MAX_LIST * 2]:
        det.append(t("dose_row_miss" if e["miss_pages"] else "dose_row_ok", dose=e["label"], pages=_pages(e["pages"]),
                     miss=_pages(e["miss_pages"])))
    if len(rep["doses"]) > MAX_LIST * 2:
        det.append(t("term_more", n=len(rep["doses"]) - MAX_LIST * 2))
    det.append(t("dose_limit"))
    return head, det
