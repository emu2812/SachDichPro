"""Cho trong dia TRUOC khi bat dau dot + don file tam sau dot - HARDEN G5 (v1.6.7).

Dung chung cho dot dich (gui) va SAVE (chon noi luu). Khong import GUI.

So lieu (do THAT, HARDEN/logs/g5_*.log, g5/g5_*_30p.json; sach scan that 300 dpi
JPEG, 30 trang, Linux - [W] can do lai tren Windows):
  ban dich = 1.27 x file goc; dinh o thu muc ban dich = 4.94 x ban dich (file
  tam luc ghi, tu xoa khi xong); bo nho dich 0.4 KB/trang; cache Ky nhat
  1.4 KB/trang. 300 trang = NGOAI SUY tuyen tinh (xem REPORT_HARDEN.md).

Chinh sach:
- ``estimate(...)``: byte CAN o thu muc ban dich (file tam .tmp + .part + ban
  chinh + song ngu) va o thu muc du lieu (bo nho dich, cache Ky nhat), co he so
  an toan ``SAFETY`` (x1.5) + ``RESERVE`` (200 MiB de Windows/ung dung khac
  khong bi day o).
- ``check(...)``: doc ``shutil.disk_usage``; 2 thu muc cung o -> cong don.
  Thieu -> ``ok=False`` + cau bao co dau (vi/en/fr qua warn_i18n) -> KHONG bat
  dau dot. Khong doc duoc dung luong -> ok=True + ghi ``unknown`` (fail mem: khong
  chan user vi loi do doc).
- ``cleanup_job_temp(dirs)``: xoa CHI file tam do app tao (ten dung mau, cu hon
  ``min_age_s``), khong bao gio dung file khac cua user; tra (so file, byte).
"""

import os
import re
import shutil
import time

MIB = 1024 * 1024
GIB = 1024 * MIB
RESERVE = 200 * MIB  # de trong cho Windows / app khac (khong lam day o)
SAFETY = 1.5

# ---- So do THAT (g5_standard_30p.json / g5_best_30p.json) - xem REPORT_HARDEN.md
# Ban dich PDF bo cuc ~= kich thuoc file goc x OUT_RATIO (anh scan giu nguyen,
# them lop chu) + PER_PAGE_OUT. Luc publish co toi da PEAK_COPIES ban cung luc
# (.part MEM + .tmp + ban chinh). Do that G5 2026-11-26 (Linux, xem REPORT_HARDEN.md).
OUT_RATIO = 1.30  # do: 24 126 887 / 18 964 141 = 1.27 (30 trang scan, Chuan)
PER_PAGE_OUT = 64 * 1024
PEAK_COPIES = 5  # do: dinh 119 106 433 B / ban cuoi 24 126 887 B = 4.94 (.tmp.part spill ~2.9x + .tmp + ban chinh)
# Bo nho dich (translate_cache.db): byte / trang (chu ca trang + ban dich + chi muc)
PER_PAGE_TM = 4 * 1024  # do: 12 288 B / 30 trang = 0.4 KB/trang (TranslationMemory that, chu OCR that); de du x10
# Ky nhat: 1 file <sha>.json / trang scan
PER_PAGE_VLM = 8 * 1024  # do: 42 953 B / 32 file (30 trang, fake llama tra 954 B chu that/trang) = 1.4 KB; trang day chu ~4 KB chu -> de 8 KB

_TEMP_PATTERNS = (
    re.compile(r"^\..+\.(pdf|docx|xlsx|pptx|epub|txt)\.tmp$", re.I),  # .<ten>.pdf.tmp (publish)
    # AUDIT 1.6.8.4: mau PHAI chat - file user trung mau rong (book.pdf.part
    # tai do, x.enc.tmp, y.sdtmp.docx) tung bi xoa oan luc mo app. Ten tam
    # that cua app luon bat dau bang dau cham hoac chua "-vi".
    re.compile(r"^\..+\.pdf\.tmp\.part$", re.I),  # MEM _SpillDoc (.<ten>-vi.pdf.tmp.part)
    re.compile(r"^\..+\.enc\.tmp$", re.I),  # pdf_password.protect_output (.<ten>.enc.tmp)
    re.compile(r"^\.sachdich-(export-)?.+\.tmp$", re.I),  # exporter / project mkstemp
    re.compile(r".+-vi.*\.sdtmp(\.(pdf|docx|xlsx|pptx|epub|txt))?$", re.I),  # Office tmp cua ban dich
)


def estimate(pages, src_bytes=0, scan_pages=None, best=False, dual=False):
    """{"dst": byte, "data": byte} CAN co (da nhan SAFETY, chua cong RESERVE)."""
    pages = max(0, int(pages or 0))
    scan = pages if scan_pages is None else max(0, int(scan_pages))
    out = int(src_bytes * OUT_RATIO) + pages * PER_PAGE_OUT
    dst = out * PEAK_COPIES + (src_bytes + out if dual else 0)
    data = pages * PER_PAGE_TM + (scan * PER_PAGE_VLM if best else 0)
    return {"dst": int(dst * SAFETY), "data": int(data * SAFETY)}


def _existing(path):
    p = os.path.abspath(path or ".")
    while p and not os.path.isdir(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return p


def _dev(path):
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


def free_bytes(path):
    try:
        return shutil.disk_usage(_existing(path)).free
    except OSError:
        return None


def check(dst_dir, data_dir, need, reserve=RESERVE):
    """need = estimate(...). Tra ve dict: ok, unknown, free_dst, free_data,
    need_dst, need_data, short (byte thieu), msg (None neu ok)."""
    from .warn_i18n import wmsg

    d1, d2 = _existing(dst_dir), _existing(data_dir)
    f1, f2 = free_bytes(d1), free_bytes(d2)
    nd, nt = int(need.get("dst", 0)), int(need.get("data", 0))
    res = {"ok": True, "unknown": False, "free_dst": f1, "free_data": f2, "need_dst": nd,
           "need_data": nt, "short": 0, "msg": None}
    if f1 is None or f2 is None:
        res["unknown"] = True
        return res
    same = _dev(d1) is not None and _dev(d1) == _dev(d2)
    if same:
        short = (nd + nt + reserve) - f1
        where = d1
    else:
        s1 = (nd + reserve) - f1
        s2 = (nt + reserve) - f2
        short, where = (s1, d1) if s1 >= s2 else (s2, d2)
    if short > 0:
        res["ok"] = False
        res["short"] = int(short)
        need_total = (nd + nt) if same else (nd if where == d1 else nt)
        res["msg"] = wmsg("disk_low", d=where, need=_gb(need_total + reserve),
                          free=_gb(f1 if where == d1 else f2), short=_gb(short))
    return res


def _gb(n):
    return f"{max(0, n) / GIB:.2f}"


def check_job(files_pages, dst_dir, data_dir, best=False, dual=False):
    """files_pages = [(duong_dan, so_trang, so_trang_scan|None), ...]."""
    tot = {"dst": 0, "data": 0}
    biggest_dst = 0
    for path, pages, scan in files_pages:
        try:
            sz = os.path.getsize(path)
        except OSError:
            sz = 0
        e = estimate(pages, sz, scan, best, dual)
        # Cac file dich LAN LUOT: file tam chi ton tai cho 1 file 1 luc, ban
        # chinh + song ngu cua moi file thi o lai.
        keep = int((int(sz * OUT_RATIO) + pages * PER_PAGE_OUT) * (2 if dual else 1) * SAFETY)
        tot["dst"] += keep
        biggest_dst = max(biggest_dst, e["dst"] - keep)
        tot["data"] += e["data"]
    tot["dst"] += biggest_dst
    return check(dst_dir, data_dir, tot)


def is_app_temp(name):
    return any(p.match(name) for p in _TEMP_PATTERNS)


def cleanup_job_temp(dirs, min_age_s=60):
    """Xoa file tam CUA APP (mau ten o tren) con sot trong ``dirs`` (vd app
    bi tat ngang / mat dien). Chi file cu hon ``min_age_s`` (khong dung file
    dang ghi). Tra (so_file, so_byte)."""
    n = b = 0
    now = time.time()
    for d in dirs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for name in names:
            if not is_app_temp(name):
                continue
            p = os.path.join(d, name)
            try:
                st = os.stat(p)
                if not os.path.isfile(p) or now - st.st_mtime < min_age_s:
                    continue
                os.remove(p)
                n += 1
                b += st.st_size
            except OSError:
                pass
    return n, b
