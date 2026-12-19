"""Giao dien Windows cho SachDich Pro (Tkinter - chay ngay, khong can cai them).

6 tab: Dich sach | Hieu chinh OCR | Doc sach | Quet nhanh | Tu vung | Cai dat.
Moi tac vu nang (OCR/dich) chay o luong rieng, giao dien khong bi treo.
"""

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import config, i18n
from . import update as update_mod
from .config import LANGS, SPECIALTIES
from .exporter import export_bilingual_pdf, export_docx, export_epub, export_txt
from .imageprep import load_image
from .ocr_engine import available_engines, decide_page_ocr, ocr_page, scan_ocr_dpi_path
from .pdf_tools import (
    pdf_page_count,
    pdf_page_has_scan_image,
    pdf_page_visible_chars,
    pdf_page_is_blank,
    pdf_page_paragraphs,
    pdf_page_text,
    pdf_render_page,
)
from .project import load_project, new_project, save_project
from .quality import check_paragraph, format_report, quality_report
from .translator import ProviderCooldown, Translator, open_verification_in_browser

try:  # realfix D2: "Dung" giua luc cho Google = dung trang, KHONG phai loi dich vu
    from .online_policy import OnlineWaitStopped as _OnlineWaitStopped
except ImportError:  # pragma: no cover - ban cu khong co

    class _OnlineWaitStopped(Exception):
        pass

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

# Keo-tha file vao cua so (A-21 + V1): bat khi co san tkinterdnd2.
# V1 da chung minh dong goi PyInstaller an toan: tkinterdnd2 tu ship
# hook (tkinterdnd2/__pyinstaller/hook-tkinterdnd2.py) gom dung thu muc
# tkdnd cua tung nen (win-x64 / linux-x64); build Linux frozen chay
# duoc + CI smoke test chan publish neu ban dong goi hong. Neu khong co
# lib thi app chay nhu cu, chi mat keo-tha trong cua so - tha file len
# icon exe (sys.argv) van chay. Handler _on_drop_files duoc test rieng.
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _BASE_TK = TkinterDnD.Tk
except Exception:
    DND_FILES = None
    TkinterDnD = None
    _BASE_TK = tk.Tk


# ------------------------------------------------------------------ theme
# Giao dien hien dai chi bang stdlib: ttk theme "clam" + bang mau tu chon
# (khong them thu vien pip nao de build PyInstaller an toan, mien phi).
# Font Segoe UI tren Windows, DejaVu Sans tren Linux (may Windows nao
# cung co Segoe UI; Linux khong co thi DejaVu Sans la fallback an toan,
# van hien du dau tieng Viet/Phap).
_FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
_MONO = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"


# final3 (coordinator 23:01): nguoi dung cuoi KHONG thay ma ky thuat (HTTP 429,
# E-NET-05...) o thanh trang thai / dong tien do / the bao - ma chi nam trong
# nhat ky. Loc ngay tai widget (an toan tu cau truc: moi duong ghi chu deu qua
# day, ke ca chuoi translator/backend gui len).
_TECH_CODE_RES = (
    re.compile(r"\s*\((?:HTTP\s*)?\d{3}\)"),           # "(HTTP 429)", "(429)"
    re.compile(r"\s*\[?\(?\bE-[A-Z]+-\d+\b\)?\]?:?"),  # "E-NET-05", "[E-TR-04]"
    re.compile(r"\s*\bHTTP\s*\d{3}\b"),
    re.compile(r"(?<![\d.,:])\b429\b(?![\d.,:])"),
)
USER_CODE_RE = re.compile(r"HTTP \d{3}|E-[A-Z]+-\d+|429")
# Tien to provider ky thuat ma backend gan vao cau bao, vd "google [E-NET-01]: ..."
# (o dau chuoi hoac sau ky hieu ⚠/✓/ⓘ/;) -> bo khi hien cho nguoi dung.
_PROV_PREFIX_RE = re.compile(
    r"(?i)(^|[⚠✓ⓘ•;]\s*)(?:google|libre(?:translate)?|argos|offline_mt|offline|online)"
    r"\s*(?:\[[^\]]*\])?\s*:\s+"
)


def _translate_mode_of(obj):
    """Che do dich hien tai cua App (hoac doi tuong gia trong test/probe):
    doc settings cua App truoc, neu khong co thi doc settings cua translator
    (cung 1 dict o App that). Khong bao gio nem loi vi thieu settings."""
    s = getattr(obj, "settings", None)
    tr = getattr(obj, "translator", None)
    if s is None:
        s = getattr(tr, "settings", None) or {}
    return config.translate_mode_of(s)


def _user_visible(text):
    """Bo ma ky thuat + tien to provider khoi chu hien cho nguoi dung (giu
    nguyen phan con lai). Ban day du van vao nhat ky/bao cao."""
    if not text or not isinstance(text, str):
        return text
    if not USER_CODE_RE.search(text) and not _PROV_PREFIX_RE.search(text):
        return text
    out = _PROV_PREFIX_RE.sub(r"\1", text)
    for rx in _TECH_CODE_RES:
        out = rx.sub("", out)
    out = re.sub(r"\(\s*\)", "", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,;:.])", r"\1", out)
    # giu dau ":" cuoi (vd "⚠ Google tạm chặn:" tren the N3), chi bo rac o 2 dau
    return out.strip(" -—").lstrip(":").strip() or text


def _fmt_local_hhmm(ts):
    """Gio HH:MM theo mui gio CUA MAY (khong bao gio UTC). ts = epoch giay,
    datetime (co/khong tz) hoac chuoi ISO. Tra None neu khong doc duoc."""
    import datetime as _dt

    try:
        if isinstance(ts, _dt.datetime):
            d = ts if ts.tzinfo else ts.astimezone()  # naive = gio may
        elif isinstance(ts, str) and not ts.replace(".", "", 1).isdigit():
            d = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            d = d if d.tzinfo else d.astimezone()
        else:
            d = _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc)
        return d.astimezone().strftime("%H:%M")  # astimezone() = mui gio may
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _ts_epoch(ts):
    import datetime as _dt

    try:
        if isinstance(ts, _dt.datetime):
            return (ts if ts.tzinfo else ts.astimezone()).timestamp()
        if isinstance(ts, str) and not ts.replace(".", "", 1).isdigit():
            d = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return (d if d.tzinfo else d.astimezone()).timestamp()
        return float(ts)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _upgrade_count(v):
    """So doan tu ket qua backend N3: int, list (cac doan/viec), dict
    ({n|count|upgraded|blocks: ...}) hoac None -> int >= 0."""
    if v is None or isinstance(v, bool):
        return 0
    if isinstance(v, dict):
        for k in ("n", "count", "upgraded", "blocks", "offline_blocks"):
            if k in v:
                return _upgrade_count(v[k])
        return 0
    if isinstance(v, (list, tuple, set)):
        return len(v)
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0



class LayoutExportCancelled(Exception):
    """G-24: user bam Dung trong luc xuat giu bo cuc (tu callback tien do, o ranh gioi trang)."""


def _ui_file_log(msg):
    """1.6.8.3 N9: 1 dong nhat ky giao dien -> sachdich.log (ma I-UI-LOG). Nhieu dong -> noi bang ' ⏎ '. Khong raise."""
    try:
        from .error_codes import log_event

        txt = str(msg if msg is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        if not txt:
            return
        log_event("INFO", "I-UI-LOG", txt.replace("\n", " ⏎ ")[:4000])
    except Exception:  # noqa: BLE001
        pass


class _HoverTip:
    """1.6.8.3 N7: goi y kieu tooltip (o nho canh chuot) - KHONG ghi vao dong trang thai (dong trang thai chi thuoc
    ve dot dich). text = chuoi hoac ham tra chuoi (tinh luc hien)."""

    DELAY_MS = 450

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        self._after = None
        for ev, fn in (("<Enter>", self._schedule), ("<Leave>", self.hide), ("<ButtonPress>", self.hide),
                       ("<FocusOut>", self.hide)):
            try:
                widget.bind(ev, fn, add="+")
            except tk.TclError:
                pass

    def current_text(self):
        try:
            return str(self.text() if callable(self.text) else self.text or "")
        except Exception:  # noqa: BLE001
            return ""

    def _schedule(self, _e=None):
        self._cancel()
        try:
            self._after = self.widget.after(self.DELAY_MS, self.show)
        except tk.TclError:
            self._after = None

    def _cancel(self):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except (tk.TclError, ValueError):
                pass
            self._after = None

    def show(self, _e=None):
        self._after = None
        txt = self.current_text()
        if not txt or self.tip is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 8
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{y}")
            tk.Label(tw, text=txt, justify="left", wraplength=420, bg="#FFFBEB", fg="#1F2937",
                     relief="solid", borderwidth=1, padx=6, pady=3).pack()
            self.tip = tw
        except tk.TclError:
            self.tip = None

    def hide(self, _e=None):
        self._cancel()
        tw, self.tip = self.tip, None
        if tw is not None:
            try:
                tw.destroy()
            except tk.TclError:
                pass

class _UserLabel(ttk.Label):
    """ttk.Label loc ma ky thuat khoi 'text' (thanh trang thai, dong tien do,
    the bao N3)."""

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = _user_visible(kw["text"])
        return super().configure(cnf, **kw)

    config = configure


# MIGRATION N4 (user 22:03): khoa cai dat cu cua dich vu da bo - chi de xoa.
_LEGACY_EMAIL_KEY = "mymemory_email"


def _ui_font(size=10, bold=False):
    return (_FONT, size, "bold" if bold else "normal")


def _mono_font(size=10, bold=False):
    return (_MONO, size, "bold" if bold else "normal")


_LIGHT = {
    "bg": "#EDF1F7",  # nen cua so
    "surface": "#FFFFFF",  # nen khung/the
    "text": "#1E293B",
    "muted": "#64748B",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "accent_fg": "#FFFFFF",
    "border": "#CBD5E1",
    "input_bg": "#FFFFFF",
    "input_fg": "#1E293B",
    "sel_bg": "#DBEAFE",
    "sel_fg": "#1E3A8A",
    "tree_alt": "#F1F5F9",
    "log_bg": "#FFFFFF",
    "log_fg": "#334155",
    "danger_bg": "#FEE2E2",
    "danger_fg": "#B91C1C",
    "danger_hover": "#FECACA",
    "progress": "#2563EB",
}

_DARK = {
    "bg": "#1E293B",
    "surface": "#273449",
    "text": "#F1F5F9",
    "muted": "#94A3B8",
    "accent": "#3B82F6",
    "accent_hover": "#2563EB",
    "accent_fg": "#FFFFFF",
    "border": "#475569",
    "input_bg": "#1E293B",
    "input_fg": "#F1F5F9",
    "sel_bg": "#1E40AF",
    "sel_fg": "#DBEAFE",
    "tree_alt": "#2B3B52",
    "log_bg": "#111827",
    "log_fg": "#E5E7EB",
    "danger_bg": "#7F1D1D",
    "danger_fg": "#FCA5A5",
    "danger_hover": "#991B1B",
    "progress": "#3B82F6",
}


# ------------------------------------------------------------------ trang thai file
# Trang thai tung file trong hang doi (A-15, hoc VI-Translate: badge mau
# theo trang thai file; SachDich mo rong them phan biet loi OCR / loi
# dich / canh bao). Moi trang thai 1 mau nen + 1 mau chu, khac nhau ro
# ca o che do sang lan toi.
FILE_STATUS_PENDING = "pending"  # cho
FILE_STATUS_OCR = "ocr"  # dang OCR
FILE_STATUS_TRANSLATING = "translating"  # dang dich
FILE_STATUS_DONE = "done"  # xong
FILE_STATUS_OCR_ERROR = "ocr_error"  # loi OCR
FILE_STATUS_TRANSLATE_ERROR = "translate_error"  # loi dich
FILE_STATUS_WARNING = "warning"  # canh bao (xong nhung co canh bao)
FILE_STATUS_SKIPPED = "skipped"  # da bo qua (file dich da co, khong ghi de - A-21)
# final2: user bam Tam dung giua dot (khong thuoc 8 trang thai ket qua A-15).
FILE_STATUS_PAUSED = "paused"
# N3 (user 22:00): Google khong dung duoc giua chung -> dot dang CHO Google
# (mac dinh) thay vi lang le chuyen sang dich offline.
FILE_STATUS_WAIT_ONLINE = "wait_online"
# FIXF-P (G3e-M5): PDF can mat khau ma khong ai tra loi (tu dich tiep khi vang
# nguoi / het han hop) -> bo RIENG file nay, giu trong danh sach, bao cuoi dot.
FILE_STATUS_NEED_PASSWORD = "need_password"
# FIXF-P (G3e-M5): hop mat khau tu dong sau (giay) neu khong ai tra loi.
PW_PROMPT_TIMEOUT_S = 300.0


class JobStopped(Exception):
    """User bam Dung trong luc dot dang TAM DUNG: thoat khoi doan dang cho
    ma khong goi dich vu (KHONG ke thua RuntimeError de translate_text
    khong nuot no nhu loi 1 doan)."""

FILE_STATUSES = (
    FILE_STATUS_PENDING,
    FILE_STATUS_OCR,
    FILE_STATUS_TRANSLATING,
    FILE_STATUS_DONE,
    FILE_STATUS_OCR_ERROR,
    FILE_STATUS_TRANSLATE_ERROR,
    FILE_STATUS_WARNING,
    FILE_STATUS_SKIPPED,
)

# (mau sang, mau toi) cho tung trang thai: (nen, chu).
_FILE_STATUS_COLORS = {
    "pending": (("#E2E8F0", "#475569"), ("#334155", "#CBD5E1")),
    "ocr": (("#DBEAFE", "#1E40AF"), ("#1E3A8A", "#BFDBFE")),
    "translating": (("#DDD6FE", "#5B21B6"), ("#4C1D95", "#DDD6FE")),
    "done": (("#DCFCE7", "#166534"), ("#14532D", "#BBF7D0")),
    "ocr_error": (("#FEE2E2", "#991B1B"), ("#7F1D1D", "#FECACA")),
    "translate_error": (("#FFEDD5", "#9A3412"), ("#7C2D12", "#FED7AA")),
    "warning": (("#FEF9C3", "#854D0E"), ("#713F12", "#FEF08A")),
    # Bo qua: xam nhat hon "cho" (de phan biet bang ca mau lan chu).
    "skipped": (("#F1F5F9", "#64748B"), ("#1E293B", "#94A3B8")),
    # Tam dung: vang hoi phach (khac "canh bao" vang chanh).
    "paused": (("#FFEDD5", "#C2410C"), ("#431407", "#FDBA74")),
    # Cho online: xanh da troi nhat (dang cho, khong phai loi).
    "wait_online": (("#E0F2FE", "#0369A1"), ("#0C4A6E", "#BAE6FD")),
    # FIXF-P: can mat khau - tim nhat (can user, khong phai loi dich).
    "need_password": (("#F3E8FF", "#6B21A8"), ("#3B0764", "#E9D5FF")),
    # 1.6.8.3 N1/K2: pha HIEN THI cua dong file (lop phu, khong doi file_statuses): dang ghi file / da luu / da dung.
    "exporting": (("#DBEAFE", "#1E40AF"), ("#1E3A8A", "#BFDBFE")),
    "saved": (("#DCFCE7", "#166534"), ("#14532D", "#BBF7D0")),
    "stopped": (("#F1F5F9", "#64748B"), ("#1E293B", "#94A3B8")),
}

# 1.6.8.3 N1/K2: lop phu hien thi cho dong file (App._file_phase) - KHONG phai trang thai dich (file_statuses giu nguyen
# de moi logic cu: dem xong / loi / tiep tuc ... khong doi).
FILE_PHASE_EXPORTING = "exporting"
FILE_PHASE_SAVED = "saved"
FILE_PHASE_STOPPED = "stopped"


def out_kind_label(path, src=None):
    """1.6.8.3 N2/N3/N6: ten DANG file ra theo duoi file (Vietnamese UI): 'PDF giữ bố cục', 'Word', 'Excel'...
    src = file goc (neu biet): sach PDF -> 'PDF giữ bố cục'; Office -> 'PDF tìm kiếm được'."""
    p = str(path or "").lower()
    if p.endswith(".pdf") and src:
        s = str(src).lower()
        if s.endswith(".pdf"):
            return "PDF giữ bố cục"
        if s.endswith(OFFICE_FILE_EXTS):
            return "PDF tìm kiếm được"
    if p.endswith(".song-ngu.docx"):
        return "Word song ngữ"
    if p.endswith(".docx") or p.endswith(".doc"):
        return "Word"
    if p.endswith(".xlsx") or p.endswith(".xls"):
        return "Excel"
    if p.endswith(".pptx") or p.endswith(".ppt"):
        return "PowerPoint"
    if p.endswith(".pdf"):
        return "PDF"
    if p.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")):
        return "ảnh"
    return os.path.splitext(p)[1].lstrip(".").upper() or "file"


def file_status_style(status, dark=False):
    """(mau nen, mau chu) cho 1 trang thai; trang thai la -> mau pending."""
    pair = _FILE_STATUS_COLORS.get(status) or _FILE_STATUS_COLORS["pending"]
    return pair[1] if dark else pair[0]


def _offline_count(translator):
    """So doan da tra ve ban dich OFFLINE (giong pdf_translate.offline_count;
    viet lai o day de GUI khong phai nap PyMuPDF luc khoi dong)."""
    n = getattr(translator, "offline_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "offline_count", 0) or 0
    return n if isinstance(n, int) else 0


def _review_count(translator):
    """realfix D2 (F/P-F2): so doan ONLINE bi gan co "cần kiểm tra" vi ky hieu
    y khoa (< > ≤ ≥ ± ° %) lech so voi ban goc (giong translator.review_count)."""
    n = getattr(translator, "review_count", 0) or 0
    fb = getattr(translator, "fallback", None)
    if fb is not None and fb is not translator:
        n += getattr(fb, "review_count", 0) or 0
    return n if isinstance(n, int) else 0


def _page_review_n(page):
    try:
        return max(0, int(page.get("needs_review") or 0))
    except (TypeError, ValueError):
        return 0


def _conf_cell(app, page):
    """FIXH-P (G3g G-6): o "do tin cay" cua bang trang: trang khong qua OCR (lop
    chu / Office / trang trang) -> "không cần OCR", khong bao gio "100%" gia."""
    c = page.get("ocr_conf", 0)
    if page.get("no_ocr") or c is None:
        return app.t("conf_no_ocr")
    return f"{c}%"


def _page_mode3(page):
    """FIXH-P (G3g G-3) / FIXM: trang/file co khoi dich OFFLINE theo che do (3)
    "Chỉ dịch offline" (khoi do giu nguyen, khong tu nang cap N3)."""
    return bool(page.get("offline_only_mode"))


def _ncpath(p):
    """FIX-UPG2 §23: so sanh duong dan nguon (Windows khong phan biet hoa/thuong)."""
    try:
        return os.path.normcase(os.path.abspath(str(p or "")))
    except Exception:  # noqa: BLE001
        return str(p or "")


def _mode3_sources(pages):
    """FIXN (G3l M-2): file (source) co it nhat 1 trang dich offline o che do (3). Khoi offline
    DU PHONG cua (2) trong file nay KHONG tu nang cap: PendingUpgrades ghi ca file "offline_only"
    (pdf_translate) -> app khong hua "se tu dich lai bang Google", noi ro: bam Dich lai."""
    return {p.get("source") for p in pages if p.get("offline") and p.get("offline_only_mode") and p.get("source")}


def _mark_offline_manual(app):
    """FIXN (G3l M-2): dat/xoa co ``offline_manual`` cho trang offline du phong (2) nam trong file
    co trang (3) + doi canh bao trang 'se tu dich lai bang Google' -> 'bam Dich lai'. Chi doi
    CHU hien thi (bao cao / canh bao), khong doi gi trong duong dich / gui Google."""
    m3 = _mode3_sources(app.pages)
    for p in app.pages:
        n = p.get("offline")
        manual = bool(n) and not p.get("offline_only_mode") and p.get("source") in m3
        if manual:
            p["offline_manual"] = True
        else:
            p.pop("offline_manual", None)
        if not n or p.get("offline_only_mode"):
            continue
        auto_w, man_w = app.t("warn_offline_block", n=n), app.t("warn_offline_block_manual", n=n)
        old, new = (auto_w, man_w) if manual else (man_w, auto_w)
        ws = p.get("warnings") or []
        if old in ws:
            p["warnings"] = [new if w == old else w for w in ws]


_INFO_WARN_RES = None


def _info_warn_res():
    """FIXH-P (G3g G-3): mau (vi/en/fr) cua cau THONG TIN "dich offline theo che
    do Chi dich offline" (lua chon cua user, khong phai phan chua dich) -> khong
    lam trang/file thanh "còn phần chưa dịch"."""
    global _INFO_WARN_RES
    if _INFO_WARN_RES is None:
        from . import i18n as _i18n

        out = []
        for lg in ("vi", "en", "fr"):
            for key in ("warn_mode3_offline_block", "warn_pt_mode3_offline"):
                tpl = _i18n.STRINGS.get(lg, {}).get(key)
                if isinstance(tpl, str):
                    pat = re.escape(tpl)
                    pat = re.sub(r"\\\{(\w+)\\\}", ".+?", pat)
                    out.append(re.compile("^(?:Trang \\d+(?: \\(scan\\))?: )?" + pat + "$", re.S))
        _INFO_WARN_RES = out
    return _INFO_WARN_RES


def _is_info_warning(w):
    return isinstance(w, str) and any(r.match(w) for r in _info_warn_res())


def _real_warnings(page):
    return [w for w in (page.get("warnings") or []) if not _is_info_warning(w)]


def page_status_key(page):
    """Trang thai 1 trang, suy ra tu co loi OCR / loi dich / canh bao /
    da dich xong. Loi dich uu tien hon loi OCR, loi uu tien hon canh bao."""
    if page.get("translate_error"):
        return FILE_STATUS_TRANSLATE_ERROR
    if page.get("ocr_error"):
        return FILE_STATUS_OCR_ERROR
    if _real_warnings(page):
        return FILE_STATUS_WARNING
    if page.get("trans") or page.get("blank"):
        return FILE_STATUS_DONE
    if page.get("orig"):
        return FILE_STATUS_TRANSLATING
    return FILE_STATUS_PENDING


def file_status_key_for_pages(pages):
    """Trang thai tong hop cua 1 file tu cac trang cua no: trang loi nang
    nhat quyet dinh trang thai file (loi dich > loi OCR > canh bao)."""
    if not pages:
        return FILE_STATUS_PENDING
    if any(p.get("translate_error") for p in pages):
        return FILE_STATUS_TRANSLATE_ERROR
    if any(p.get("ocr_error") for p in pages):
        return FILE_STATUS_OCR_ERROR
    if any(_real_warnings(p) for p in pages):
        return FILE_STATUS_WARNING
    if all(p.get("trans") or p.get("blank") for p in pages):
        return FILE_STATUS_DONE
    if any(p.get("orig") for p in pages):
        return FILE_STATUS_TRANSLATING
    return FILE_STATUS_PENDING


# Dinh dang file "Them thu muc" chap nhan (B-02): PDF, Office, anh.
# 1.6.8.2 B6: + .doc/.xls/.ppt (dinh dang Office cu - doi sang dang moi bang Office tren may roi dich)
OFFICE_FILE_EXTS = (".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt")
FOLDER_EXTS = (".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif")


def scan_folder_files(folder):
    """Liet ke file dich/OCR duoc trong thu muc (chi tang hien tai, khong
    de quy): PDF, Office, anh - sap xep theo ten. File khac loai bi loai."""
    out = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith(FOLDER_EXTS):
            out.append(os.path.join(folder, name))
    return out


# ------------------------------------------------------------------ A-20/A-21/A-22
# 11 stage co ten (A-22, hoc VI-Translate §6.3). verification/verified
# hien chi dinh nghia nhan (SachDich chua co che do browser CAPTCHA);
# pacing/waiting can hook trong translator.py (ngoai pham vi Nhom A)
# nen hien cung chi dinh nghia nhan, chua phat su kien.
STAGES = (
    "preparing",
    "ocr",
    "ocr_lens",  # 1.6.8.3 N8: "Lens đang đọc chữ" (Chi Lens)
    "layout",
    "translating",
    "request",
    # 1.6.8.3 N10: "pacing" (Dang nghi giua cac yeu cau) bo - khong ai phat, nhan thua.
    "verification",
    "verified",
    "waiting",
    "saving",
    "bilingual",
)

# Ten ngan provider hien trong nhan stage "request" (A-22).
# FIXK-P (G3j F10): ma ngon ngu hop le (en, vi, zh-CN, fil...) - du lieu luu rac khong lot ra nhan
_LANG_CODE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")

PROVIDER_SHORT = {
    "google": "Google",
    "libretranslate": "LibreTranslate",
    "argos": "Offline",
}

# Ky hieu badge tung trang thai trong hang doi (A-15/A-21).
_STATUS_BADGE = {
    "pending": "○",
    "ocr": "↻",
    "translating": "▶",
    "done": "✓",
    "ocr_error": "✕",
    "translate_error": "✕",
    "warning": "!",
    "skipped": "–",
    "paused": "⏸",
    "wait_online": "◷",
    "need_password": "◆",
    "exporting": "↓",
    "saved": "✓",
    "stopped": "■",
}


def format_size(n):
    """Dung luong file dang doc duoc: 532 B, 2.3 KB, 48.1 MB."""
    if n is None:
        return "—"
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{n / 1024:.1f} KB"
    if n < 1024**3:
        return f"{n / 1024**2:.1f} MB"
    return f"{n / 1024**3:.1f} GB"


def short_name(name, limit=44):
    """Cat ten dai o giua, giu toi da 12 ky tu cuoi (vi 'v2', '-final'
    nam o cuoi ten - hoc VI-Translate). Ten ngan hon limit thi giu nguyen."""
    if len(name) <= limit:
        return name
    return name[: limit - 13] + "…" + name[-12:]


def file_info(path):
    """(so_trang, kich_thuoc_byte) cua 1 file trong hang doi: PDF doc so
    trang that, Office/anh tinh 1 trang; file loi/khong doc duoc -> so
    trang None (khong bao gio raise)."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return None, None
    if path.lower().endswith(".pdf"):
        try:
            return pdf_page_count(path), size
        except Exception:
            return None, size
    return 1, size


def paths_from_argv(argv):
    """File/thu muc keo-tha len icon exe (sys.argv[1:]): chi lay file
    dich/OCR duoc con ton tai; thu muc mo rong nhu Them thu muc.
    Khu trung ngay tai day (file vua truyen thang vua nam trong thu muc)."""
    out, seen = [], set()
    for a in argv:
        if os.path.isdir(a):
            try:
                cands = scan_folder_files(a)
            except OSError:
                continue
        elif os.path.isfile(a) and a.lower().endswith(FOLDER_EXTS):
            cands = [a]
        else:
            continue
        for p in cands:
            ap = os.path.abspath(p)
            if os.path.normcase(ap) in seen:
                continue
            seen.add(os.path.normcase(ap))
            out.append(ap)
    return out


_DROP_TOKEN_RE = re.compile(r"\{([^{}]*)\}|(\S+)")


def split_drop_data(data, splitlist=None):
    """Tach payload keo-tha (tkinterdnd2 event.data) thanh danh sach duong dan.

    Payload chuan la Tcl-list (ngoac nhon quanh duong dan co khoang trang),
    nhung Tcl splitlist THAY THE dau '\\' o phan tu KHONG co ngoac nhon
    ("C:\\Sach\\a.pdf" -> "C:Sacha.pdf", realpc2 tren Windows) -> file bi bo
    qua im lang. Phong ngua tu cau truc: thu nhieu cach doc (ca chuoi la 1
    duong dan / Tcl splitlist / tach tho giu nguyen '\\') va chon cach cho
    NHIEU duong dan TON TAI nhat (hoa -> giu Tcl splitlist). Khong bao gio
    bia duong dan: chi tra phan tu cua dung 1 cach doc."""
    if isinstance(data, (list, tuple)):
        return [str(a) for a in data]
    data = data if isinstance(data, str) else str(data or "")
    s = data.strip()
    if not s:
        return []
    whole = s[1:-1] if s.startswith("{") and s.endswith("}") and s.count("{") == 1 else s
    if os.path.exists(whole):
        return [whole]
    cands = []
    if splitlist is not None:
        try:
            cands.append([str(a) for a in splitlist(s)])
        except Exception:
            pass
    cands.append([m.group(1) if m.group(1) is not None else m.group(2)
                  for m in _DROP_TOKEN_RE.finditer(s)])
    best, best_n = cands[0], -1
    for c in cands:
        n = sum(1 for a in c if os.path.exists(a))
        if n > best_n:
            best, best_n = c, n
    return best


def _file_stat(path):
    """(mtime_ns, size) hoac None - nhan biet file ban dich da bi user sua/xoa."""
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


WORD_FLOW_MODES = ("off", "translation", "bilingual")

# 1.6.8.2 "Xuất ra:" (user 2026-12-07 20:35 .. 22:09, thiet ke CUOI - xem v1682/UNDERSTAND.md muc 5):
# 1 combo tren man chinh canh "Trang:", gia tri THEO LOAI file trong hang doi, nho RIENG tung loai:
#   out_format_pdf    : "pdf" (mac dinh) | "word" | "pdf_word"          - sach PDF/scan
#   out_format_image  : "same" (mac dinh) | "pdf" | "same_pdf"          - anh (PDF = 1 file GOP moi anh)
#   out_format_office : "same" (mac dinh) | "pdf" | "same_pdf"          - Word/Excel/PowerPoint (PDF qua Office)
# + 1 o tick "Kèm bản song ngữ" (khoa cu "bilingual"): THEM ban song ngu cho moi PDF/Word cua sach PDF, ban chi
# dich van luon giao. Doi lua chon khi dang dich / sau khi xong -> file da xong tu lam THEM dinh dang moi tu ban
# dich da luu (khong OCR / khong goi Google lai); khong bao gio xoa file da giao.
PDF_FORMATS = ("pdf", "word", "pdf_word")
OTHER_FORMATS = ("same", "pdf", "same_pdf")
# Lua chon HIEN tren combo cho anh / Office (bo "same_pdf" = chi sua 2 dong nay; gia tri cu da luu "same_pdf"
# khi khong con hien -> doc thanh "same" + giu nguyen file).
IMAGE_FORMATS = ("same", "pdf", "same_pdf")
OFFICE_FORMATS = ("same", "pdf", "same_pdf")
_KIND_FORMATS = {"pdf": PDF_FORMATS, "image": IMAGE_FORMATS, "office": OFFICE_FORMATS}
OUT_KEYS = {"pdf": "out_format_pdf", "image": "out_format_image", "office": "out_format_office"}
_LEGACY_OUT = {"pdf": ("pdf", False), "pdf_word": ("pdf_word", False), "word": ("word", False),
               "pdf_word_bi": ("pdf_word", True), "word_bi": ("word", True)}
_LEGACY_WF_TO_OUT = {"off": "pdf", "translation": "pdf_word", "bilingual": "pdf_word_bi"}
OUT_FORMATS = PDF_FORMATS  # ten cu (bo test / cong cu cu)


def out_format_of(settings, kind="pdf"):
    """Lua chon "Xuất ra:" cua 1 LOAI file ("pdf" | "image" | "office"). Chua co khoa moi -> doi tu khoa cu:
    out_format (ban dev 1.6.8.2) / word_flow_export (1.6.8, 1.6.8.1: off -> PDF; translation/bilingual ->
    PDF + Word); office_pdf=True (1.6.8.1) -> Office "Như gốc + PDF"."""
    s = settings or {}
    v = s.get(OUT_KEYS.get(kind, "out_format_pdf"))
    if kind == "pdf":
        if v in PDF_FORMATS:
            return v
        o = s.get("out_format")
        if o in _LEGACY_OUT:
            return _LEGACY_OUT[o][0]
        w = s.get("word_flow_export")
        if w is True:
            w = "translation"
        return _LEGACY_OUT[_LEGACY_WF_TO_OUT.get(w, "pdf")][0]
    allowed = _KIND_FORMATS.get(kind, OTHER_FORMATS)
    if v in allowed:
        return v
    if v is None and kind == "office" and s.get("office_pdf") is True and "same_pdf" in allowed:
        return "same_pdf"
    return "same"


def bilingual_on(settings):
    """O tick "Kèm bản song ngữ" (khoa "bilingual"). Cai dat cu chon Word song ngu (word_flow_export=bilingual /
    out_format *_bi) ma chua co khoa moi -> coi la BAT (khong mat lua chon cu)."""
    s = settings or {}
    if s.get("bilingual"):
        return True
    if s.get("out_format_pdf") in PDF_FORMATS:
        return False
    o = s.get("out_format")
    if o in _LEGACY_OUT:
        return _LEGACY_OUT[o][1]
    return s.get("word_flow_export") == "bilingual"


def set_out_format(settings, key, kind="pdf"):
    """Ghi lua chon 1 loai file (+ khoa cu cho khop: ban cu doc van dung nghia)."""
    vals = _KIND_FORMATS.get(kind, OTHER_FORMATS)
    if kind == "pdf" and key in _LEGACY_OUT:
        key = _LEGACY_OUT[key][0]
    if key not in vals:
        key = vals[0]
    if kind == "pdf" and OUT_KEYS["pdf"] not in settings and bilingual_on(settings):
        settings["bilingual"] = True  # doi tu cai dat cu (Word song ngu) -> giu o tick
    settings[OUT_KEYS[kind]] = key
    if kind == "pdf":
        settings.pop("out_format", None)
        settings["word_flow_export"] = "off" if key == "pdf" else (
            "bilingual" if settings.get("bilingual") else "translation")
    elif kind == "office":
        settings["office_pdf"] = key != "same"
    return key


def file_kind(path):
    """"pdf" | "image" | "office" | None (loai file cho "Xuất ra:")."""
    p = str(path or "").lower()
    if p.endswith(".pdf"):
        return "pdf"
    if p.endswith(OFFICE_FILE_EXTS):
        return "office"
    try:
        from . import image_pdf as _ipx

        if _ipx.is_image(p):
            return "image"
    except Exception:  # noqa: BLE001
        pass
    return None


def wanted_formats(settings, kind):
    """Tap dinh dang can giao cho 1 file theo lua chon HIEN TAI.
    pdf: {"pdf","word","pdf_bi","word_bi"}; image: {"img","pdf"}; office: {"same","pdf"}."""
    v = out_format_of(settings, kind)
    if kind == "pdf":
        out = {"pdf"} if v == "pdf" else ({"word"} if v == "word" else {"pdf", "word"})
        if bilingual_on(settings):
            out |= {f + "_bi" for f in list(out)}
        return out
    if kind == "image":
        return {"same": {"img"}, "pdf": {"pdf"}, "same_pdf": {"img", "pdf"}}[v]
    if kind == "office":
        return {"same": {"same"}, "pdf": {"pdf"}, "same_pdf": {"same", "pdf"}}[v]
    return set()




def planned_outputs(files, settings, lang="vi", ask_dir=None):
    """1.6.8.3 N6: [(ten file se ra, dang, thu muc)] cho danh sach file, TINH BANG CHINH quy uoc ten cua pha xuat
    (save_open.preferred_dir + output_name + unique_path KHONG giu cho; _plan_spec_targets: Word '.docx', Word song
    ngu '.song-ngu.docx', anh 'PDF gop' 2+ anh cung thu muc -> '<thu muc>-<ngon ngu>.pdf'; Office: legacy_target_ext).
    Khong tao file, khong giu ten. Che do 'Hỏi mỗi lần' chua chon thu muc -> thu muc = None."""
    from . import save_open

    out = []
    groups = {}
    for f in files or []:
        kind = file_kind(f)
        if kind is None:
            continue
        want = wanted_formats(settings, kind)
        if save_open.save_mode_of(settings) == "ask" and not ask_dir:
            d = None
        else:
            d = save_open.preferred_dir(f, settings, ask_dir)

        def _nm(ext, _f=f, _d=d):
            n = save_open.output_name(_f, lang, ext)
            if _d:
                try:
                    n = os.path.basename(save_open.unique_path(os.path.join(_d, n), reserve=False))
                except Exception:  # noqa: BLE001
                    pass
            return n

        if kind == "pdf":
            if "pdf" in want:
                out.append((_nm(".pdf"), "PDF giữ bố cục", d))
            if "word" in want:
                out.append((_nm(".docx"), "Word giữ bố cục", d))
            if "word_bi" in want:
                out.append((_nm(".song-ngu.docx"), "Word song ngữ", d))
            if "pdf_bi" in want:
                out.append((os.path.splitext(_nm(".pdf"))[0] + "-dual.pdf", "PDF song ngữ", d))
        elif kind == "image":
            if "img" in want:
                try:
                    from . import image_pdf as _ipx

                    ext = _ipx.preferred_ext(f) if _ipx.same_format_ok(f) else ".pdf"
                except Exception:  # noqa: BLE001
                    ext = os.path.splitext(f)[1]
                out.append((_nm(ext), "ảnh như gốc" if ext != ".pdf" else "PDF", d))
            if "pdf" in want:
                groups.setdefault((os.path.normcase(os.path.dirname(os.path.abspath(f))), d), []).append(f)
        else:
            try:
                from .office_pdf import legacy_target_ext

                ext = legacy_target_ext(f)
            except Exception:  # noqa: BLE001
                ext = os.path.splitext(f)[1]
            if "same" in want:
                out.append((_nm(ext), out_kind_label("x" + str(ext)), d))
            if "pdf" in want:
                out.append((_nm(".pdf"), "PDF tìm kiếm được", d))
    for (_k, d), grp in groups.items():
        grp = sorted(grp, key=natural_key)
        if len(grp) > 1:
            folder = os.path.basename(os.path.dirname(os.path.abspath(grp[0]))) or "anh"
            nm = config.win_safe_filename(f"{folder}-{lang}.pdf")
            if d:
                try:
                    nm = os.path.basename(save_open.unique_path(os.path.join(d, nm), reserve=False))
                except Exception:  # noqa: BLE001
                    pass
            out.append((nm, "PDF gộp %d ảnh" % len(grp), d))
        else:
            nm = save_open.output_name(grp[0], lang, ".pdf")
            out.append((nm, "PDF tìm kiếm được", d))
    return out


def word_flow_mode(settings):
    """V168-NEXT-2: "off" | "translation" | "bilingual" - kieu Word CHINH (1.6.8.2: suy tu "Xuất ra:" + tick
    song ngu; ca 2 ban Word xem wanted_formats). Ban cu luu True/False (PREP-9) -> True = chi ban dich."""
    if out_format_of(settings, "pdf") == "pdf":
        return "off"
    return "bilingual" if bilingual_on(settings) and OUT_KEYS["pdf"] not in (settings or {}) else "translation"


def pending_blocks_of(rep):
    try:
        from .online_policy import pending_blocks

        return int(pending_blocks(rep) or 0) if isinstance(rep, dict) and rep.get("status") != "skipped" else 0
    except Exception:  # noqa: BLE001
        return 0


def natural_key(path):
    """Thu tu ten file tu nhien (IMG_9 truoc IMG_10), khong phan biet hoa/thuong."""
    import re as _re

    b = os.path.basename(str(path)).lower()
    return [int(t) if t.isdigit() else t for t in _re.split(r"(\d+)", b)]


def merge_image_pdfs(items, out_path):
    """Gop cac PDF dich cua anh [(anh goc, pdf dich)] thanh 1 PDF (thu tu ten tu nhien), 1 muc luc (bookmark)
    / anh. Ghi file tam roi doi ten; tra (duong dan, so trang). Loi -> raise (nguoi goi bao + giao tung file)."""
    import fitz

    items = sorted(items, key=lambda it: natural_key(it[0]))
    out = fitz.open()
    toc = []
    try:
        for img, pdf in items:
            with fitz.open(pdf) as d:
                start = out.page_count
                out.insert_pdf(d)
            toc.append([1, os.path.basename(img), start + 1])
        if out.page_count < 1:
            raise ValueError("Không có trang nào để gộp")
        out.set_toc(toc)
        tmp = os.path.join(os.path.dirname(out_path), "." + os.path.basename(out_path) + ".tmp")
        out.save(tmp, garbage=3, deflate=True)
        n = out.page_count
    finally:
        out.close()
    os.replace(tmp, out_path)
    return out_path, n


def _ocr_pkg_present(name):
    """1.6.8.2 N1: goi bo doc (paddleocr/easyocr) co tren may khong - chi tim goi (find_spec), KHONG import nang
    tren luong giao dien."""
    try:
        import importlib.util

        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001
        return False


def build_word_flow(rep, mode, lang="vi", _builder=None, out_path=None, keep_struct=False, extra=None):
    """Dung file Word giu bo cuc canh PDF dich. Tra (docx_path|None, note_key|None, report|None).
    KHONG BAO GIO lam hong PDF dich: moi loi -> (None, "word_flow_err", ...) + ghi log.
    extra (1.6.8.2 D1 = 0b (j)-(m)): font/co/gian dong/kho giay, bang thuat ngu/lieu, "pages" = chi cac trang
    chon, "split" = "chapters" -> 1 file / chuong (report["paths"] = moi file). Khong co extra -> y nhu cu."""
    if mode not in ("translation", "bilingual"):
        return None, None, None
    sp = rep.get("word_struct_path")
    pdf = rep.get("output_path")
    if rep.get("status") == "skipped" or not pdf or not os.path.exists(pdf):
        return None, None, None
    if rep.get("password") == "protected":
        return None, "word_flow_locked", None
    if not sp or not os.path.exists(sp):
        return None, "word_flow_err", None
    from . import save_open
    from . import word_flow as _wf

    extra = dict(extra or {})
    split = extra.pop("split", None)
    wopts = dict(extra, lang=lang, bilingual=mode == "bilingual")
    if out_path:
        base = os.path.splitext(out_path)[0]
    else:
        base = os.path.splitext(pdf)[0] + (".song-ngu" if mode == "bilingual" else "")
    try:
        if split == "chapters":
            return _build_word_chapters(sp, pdf, base, wopts, _builder or _wf.build_docx, keep_struct)
        if wopts.get("pages"):
            base += ".trang-" + _pages_tag(wopts["pages"])
            out = save_open.unique_path(base + ".docx", reserve=False)
        elif out_path and not os.path.exists(out_path):
            out = out_path  # 1.6.8.2 "Chi Word": ten da lap san o cho "Luu ban dich vao" (PDF nguon o cache app)
        else:
            out = save_open.unique_path(base + ".docx", reserve=False)
        wr = (_builder or _wf.build_docx)(sp, pdf, out, wopts)
    except Exception as e:  # noqa: BLE001
        try:
            from . import silent_log as _sl

            _sl.note("gui.build_word_flow", e)
        except Exception:  # noqa: BLE001
            pass
        return None, "word_flow_err", None
    if not wr.get("ok") or not wr.get("path"):
        return None, "word_flow_err", wr
    if not keep_struct:  # 1.6.8.2: con dung ban Word thu 2 (song ngu) -> giu den lan cuoi
        _rm_struct(sp)
    return wr["path"], None, wr


def _pages_tag(pages):
    """[1,2,3,7] -> '1-3_7' (ten file)."""
    ps = sorted(int(x) for x in pages)
    out, a = [], None
    for i, p in enumerate(ps):
        if a is None:
            a = p
        if i + 1 == len(ps) or ps[i + 1] != p + 1:
            out.append(str(a) if a == p else f"{a}-{p}")
            a = None
    t = "_".join(out)
    return t if len(t) <= 40 else f"{ps[0]}-{ps[-1]}"


def _build_word_chapters(sp, pdf, base, wopts, builder, keep_struct=False):
    """0b (m): 1 file Word / chuong (de muc cap 1). < 2 chuong -> 1 file ca sach + note 'word_flow_nochap'."""
    from . import save_open
    from . import word_extras as WX

    struct = json.load(open(sp, encoding="utf-8"))
    chs = WX.chapters(struct)
    if not chs:
        out = save_open.unique_path(base + ".docx", reserve=False)
        wr = builder(sp, pdf, out, wopts)
        if not wr.get("ok") or not wr.get("path"):
            return None, "word_flow_err", wr
        if not keep_struct:
            _rm_struct(sp)
        return wr["path"], "word_flow_nochap", wr
    paths, last = [], None
    for i, (_t, a, b) in enumerate(chs, 1):
        out = save_open.unique_path(f"{base}.chuong-{i:02d}.docx", reserve=False)
        last = builder(struct, pdf, out, dict(wopts, pages=list(range(a, b + 1))))
        if not last.get("ok") or not last.get("path"):
            last["paths"] = paths  # cac chuong da xong van bao; struct giu lai (khong xoa) de xuat lai
            return (paths[0] if paths else None), "word_flow_err", last
        paths.append(last["path"])
    if not keep_struct:
        _rm_struct(sp)
    last["paths"] = paths
    return paths[0], None, last


def _rm_struct(sp):
    try:  # ban ghi cau truc la file tam cua app - xoa sau khi dung xong
        os.remove(sp)
    except OSError:
        pass


def open_path(path):
    """Mo file/thu muc bang app mac dinh cua he dieu hanh."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def lang_choices(with_auto=False, lang="vi"):
    items = []
    if with_auto:
        items.append(i18n.get(lang, "auto_detect"))
    for code in sorted(LANGS, key=lambda c: LANGS[c]["name"]):
        items.append(f"{code} - {LANGS[code]['name']}")
    return items


def code_of(choice):
    return choice.split(" - ")[0] if choice else "vi"


# FIXJ-P (G3i I-5): ngon ngu giao dien hien tai (App dat luc mo / Luu Cai dat) -
# _safe_err(e) khong truyen lang van ra tieu de dung ngon ngu (truoc day luon vi).
_UI_LANG = ["vi"]


def _err_title(code, lang):
    """Tieu de ma loi theo ngon ngu (vi: error_codes; en/fr: warn_i18n)."""
    try:
        if lang in ("en", "fr"):
            from .warn_i18n import ERROR_TITLES

            tt = ERROR_TITLES.get(code)
            if tt:
                return tt[0] if lang == "en" else tt[1]
        from .error_codes import ERROR_CODES

        return ERROR_CODES.get(code, {}).get("title", "")
    except Exception:  # noqa: BLE001
        return ""


# MINORFIX-C A18b: o DAY khi ghi file. errno 28 = ENOSPC; Windows winerror 112 =
# ERROR_DISK_FULL, 39 = ERROR_HANDLE_DISK_FULL. Xet ca chuoi __cause__/__context__
# (lop xuat co the boc lai loi ghi file tam).
def _google_outage_pause_left():
    """MINORFIX-C A5(7): so giay con lai cua khoang nghi GOOGLE_OUTAGE khi bo dem da
    HET KIEN NHAN (luc do moi doan bi tu choi ngay, tru 1 request do / khoang nghi).
    0 = khong o khoang nghi (hoac khong doc duoc -> hanh vi cu)."""
    try:
        from .google_batch import GOOGLE_OUTAGE as _o

        if not _o.exhausted:
            return 0.0
        left = float(getattr(_o, "_resume_at", 0.0)) - float(_o._clock())
        return left if 0 < left < 3600 else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


_DISK_FULL_ERRNO = (28,)
_DISK_FULL_WINERR = (112, 39)


def _is_disk_full(e):
    seen = 0
    while e is not None and seen < 6:
        seen += 1
        if isinstance(e, OSError):
            if getattr(e, "winerror", None) in _DISK_FULL_WINERR:
                return True
            if getattr(e, "errno", None) in _DISK_FULL_ERRNO and getattr(e, "winerror", None) in (None, 0):
                return True
        e = getattr(e, "__cause__", None) or getattr(e, "__context__", None)
    return False


def _disk_full_text(lang, ctx=None):
    try:
        from .warn_i18n import ui_text

        return ui_text("export_disk_full" if ctx == "export" else "disk_full", lang or "vi")
    except Exception:  # noqa: BLE001
        return "Ổ đĩa đã đầy - không ghi được file."


def _safe_err_box(e, lang=None, ctx=None):
    """FIXJ-P (G3i I-5/I-6): noi dung HOP LOI cho nguoi dung - khong bao gio cau
    tho / khong dau / Errno / duong dan tam. Mau da biet -> cau cho nguoi dung
    (vi/en/fr); con lai -> 'MA: tieu de' + loi khuyen (erract_<ma>) theo ngon ngu.
    ctx="export": loi ghi file -> E-OUT-01, file xuat khong qua kiem tra -> E-OUT-04."""
    lang = lang or _UI_LANG[0] or "vi"
    if _is_disk_full(e):  # MINORFIX-C A18b: o day -> cau rieng (khong phai E-OUT-01)
        return _disk_full_text(lang, ctx)
    try:
        from .warn_i18n import for_user, template_hit

        if template_hit(str(e)):
            return for_user(str(e), lang)
    except Exception:  # noqa: BLE001
        pass
    code = None
    if ctx == "export" and type(e).__name__ != "PdfPasswordError":
        if isinstance(e, OSError) and not str(e).startswith("Ổ đĩa không đủ chỗ trống"):
            code = "E-OUT-01"
        elif isinstance(e, ValueError):
            code = "E-OUT-04"
    if code is None:
        txt = _safe_err(e, lang)
        try:
            from .error_codes import ERROR_CODES

            head = txt.split(":", 1)[0].strip()
            if head not in ERROR_CODES:
                return txt  # cau cho nguoi dung da co (mat khau, o day, thieu bo...)
            code = head
        except Exception:  # noqa: BLE001
            return txt
    title = _err_title(code, lang)
    advice = ""
    try:
        advice = i18n.STRINGS.get(lang, {}).get("erract_" + code) or i18n.STRINGS["vi"].get("erract_" + code, "")
    except Exception:  # noqa: BLE001
        pass
    head = f"{code}: {title}" if title else code
    return f"{head}\n{advice}" if advice else head


def _user_text(text, lang=None):
    """FIXJ-P: chuoi ly do (khong phai ngoai le) -> cau cho nguoi dung theo ngon ngu."""
    if not text:
        return text
    try:
        from .warn_i18n import for_user

        return for_user(str(text), lang or _UI_LANG[0] or "vi")
    except Exception:  # noqa: BLE001
        return text


def _is_content_reject(e):
    """FIXT: ban dich bi KIEM TRA loai (E-NUM-01 / E-PLACE-01), khong phai loi mang."""
    try:
        from .translator import Translator as _T

        return bool(_T._is_content_reject(e))
    except Exception:  # noqa: BLE001
        return False


def _safe_err(e, lang=None):
    """v1.6.6 (Buoc 4, g): thay raw exception bang 'MA: tieu de tieng
    Viet' khi dua loi ra user (log/status/warning/hop loi) — khong bao
    gio lo traceback, duong dan hay noi dung goc. Khong bao gio raise.
    FIXB (FIXA MINOR-8): OcrModelMissing -> cau cho nguoi dung (nguyen nhan +
    cach sua, khong ma/duong dan) theo ngon ngu `lang`."""
    lang = lang or _UI_LANG[0] or "vi"
    if _is_disk_full(e):  # MINORFIX-C A18b: o day (xuat bo cuc / Office / tu luu) -> cau rieng
        return _disk_full_text(lang)
    try:  # HARDEN: PdfPasswordError / o day (disk_low) mang san cau co dau, khong lo mat khau
        from .pdf_password import PdfPasswordError
        from .warn_i18n import for_user

        if isinstance(e, PdfPasswordError) or str(e).startswith("Ổ đĩa không đủ chỗ trống"):
            return for_user(str(e), lang or "vi")
    except Exception:  # noqa: BLE001
        pass
    try:
        from .ocr_engine import OcrModelMissing

        if isinstance(e, OcrModelMissing):
            from .warn_i18n import for_user

            return for_user(str(e), lang or "vi")
    except Exception:  # noqa: BLE001
        pass
    if getattr(e, "user_msg", False):
        # FIXJ-P2: loi da co cau cho nguoi dung theo mau vi/en/fr (vd dich xuat
        # khong phai file thuong - outdest.OutputDestError).
        try:
            from .warn_i18n import for_user

            return for_user(str(e), lang or "vi")
        except Exception:  # noqa: BLE001
            pass
    if getattr(e, "offline_missing", False):
        # FIXI-P2 (G3h H-2): (3) thieu bo offline -> cau cho nguoi dung theo ngon ngu
        # (truoc day "E-OFF-01: <tieu de tieng Viet>" ca o en/fr, khong noi cach tai bo).
        try:
            from .warn_i18n import for_user

            return for_user(str(e), lang or "vi")
        except Exception:  # noqa: BLE001
            pass
    try:
        from .error_codes import ERROR_CODES, classify_exception

        code, _reason = classify_exception(e)
        title = _err_title(code, lang) or ERROR_CODES.get(code, {}).get("title", "")
        return f"{code}: {title}" if title else code
    except Exception:
        return "E-UNK-99"


def _ocr_memo(img, src, opts, tesseract_cmd):
    """FIXC5B §20.7: dot nang cap (ocr_engine.reuse_scope dang mo) -> ket qua OCR da co cua trang, KHONG quet lai."""
    try:
        from .ocr_engine import memo_get

        return memo_get(img, src, opts, tesseract_cmd)
    except Exception:  # noqa: BLE001
        return None


def _ocr_meta(page, res, img=None):
    """fix44: ghi ngon ngu OCR da dung + so lan lop OCR nang cao bi loi vao
    trang de bao cao chat luong noi that voi nguoi dung."""
    # 1.6.8 y 4: vi tri cac khoi co chu vang -> anh cat tren phieu soat (app/review_sheet.py)
    try:
        from .review_sheet import boxes_from_result

        _ob = boxes_from_result(res, img)
        if _ob:
            page["ocr_boxes"] = _ob
        else:
            page.pop("ocr_boxes", None)
    except Exception:  # noqa: BLE001
        page.pop("ocr_boxes", None)
    page["ocr_lang"] = res.get("tess_lang") or page.get("ocr_lang")
    page["ocr_degraded"] = int(res.get("degraded_layers") or 0)
    if res.get("layer_error"):
        page["ocr_layer_error"] = str(res["layer_error"])[:300]
    # OCRV: trang bi Dung giua luc doc lai (Kỹ nhất) -> lan Tiep tuc doc lai trang nay.
    if res.get("ocr_vlm_incomplete"):
        page["ocr_vlm_incomplete"] = True
    else:
        page.pop("ocr_vlm_incomplete", None)
    if res.get("ocr_vlm"):
        page["ocr_vlm"] = {k: res["ocr_vlm"].get(k) for k in ("model", "rule", "replaced", "flagged")}


def _enable_windows_dpi_awareness():
    """fix45: may Windows dat 125%/150% -> Tk mac dinh KHONG biet DPI nen
    Windows phong to ca cua so bang bitmap (chu mo nhoe, vung lam viec
    logic chi con ~1093x614 tren man 1366x768). Bao Windows app tu ve
    theo DPI (giong IDLE): chu sac net, Tk tu nhan ty le chu dung.
    Goi TRUOC khi tao cua so Tk. Khong bao gio raise."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        # 1.6.8.7: SetProcessDpiAwareness tra HRESULT chu khong nem loi -
        # ban cu khong kiem nen that bai (vd awareness da bi khoa) van
        # tuong thanh cong, cua so/co chu lech ti le o 125% va nut o mep
        # phai bi cat. That bai thi thu SetProcessDPIAware.
        _hr = ctypes.windll.shcore.SetProcessDpiAwareness(1)
        if _hr != 0:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_AUDIT_CODE_RE = re.compile(r"\[[EW]-[A-Z]+(?:-[A-Z0-9]+)*\]\s*")  # B5: ma kiem chung trong bao cao


def _mod_if_loaded(name):
    """1.6.8.3 (user 11:13/11:21): module offline/bo doc lai CHI dung khi da duoc nap (do du phong mat mang / user bam
    tai). Giao dien KHONG BAO GIO tu nap no de kiem trang thai / gan hook / tat."""
    return sys.modules.get((__package__ or "app") + "." + name)


def offline_fallback_on(settings):
    """Cong tac Nang cao "Dịch tạm offline khi mất mạng" (mac dinh TAT, user 11:21)."""
    try:
        from . import engine_plan as _ep

        return bool(_ep.backup_enabled(settings))
    except Exception:  # noqa: BLE001
        s = settings or {}
        return not s.get("_settings_unreadable") and s.get("offline_fallback_on_no_network") is True


# 1.6.8.3 DON (DON_MENU_CAIDAT.md, user 11:19 giao quyen): gia tri co dinh cho cac lua chon da BO khoi giao dien.
_DON_FORCED = {
    "layout_preserve": True,       # o "Giữ nguyên bố cục PDF gốc" bo, luon BAT (Xuat ra lo dang file)
    "ui_lang": "vi",               # Ngon ngu giao dien bo, co dinh tieng Viet (user 2026-12-08 22:55)
    "dark_mode": False,            # Che do toi bo
    "open_with": "",               # Mo bang: bo -> chuong trinh mac dinh Windows
    "notify_phone": False,         # Bao sang dien thoai (ntfy) bo
    "tray_icon": False,            # Bieu tuong khay bo
    "tray_minimize": False,
    "translate_provider": "google",  # Dich vu chinh bo - online luon Google
    "ocr_read_mode": "standard",   # Ky nhat (doc lai bang AI / llama) bo
    "ocr_engine": "auto",          # Chon bo OCR bo
    "ocr_careful": False,          # Doc ky (OCR 2 lan) bo
    "ocr_two_column": True,        # Tu tach 2 cot luon BAT
    "translate_delay": 0.4,        # Nghi giua cac lan dich: app tu giu nhip
}


def migrate_settings_1683(settings):
    """Chuyen cai dat cu (1.6.8.2) sang 1.6.8.3 TAI CHO (giu nguyen object dict - Translator dung chung).
    - engine_plan.migrate (LANE A): ocr_reader/translate_mode/online_only/offline_only/offline_fallback_policy -> gia tri
      THUAN Lens + Google; MOI gia tri cu -> offline_fallback_on_no_network = False (user 11:21).
    - _DON_FORCED: lua chon da bo khoi giao dien.
    - 3 o bao (sound/flash/toast) gop 1: co 1 o bat -> ca 3 bat.
    Khong dung: Luu vao, Xuat ra, song ngu, tu dien, glossary. Khong bao gio raise. Tra ve dict settings."""
    s = settings
    if not isinstance(s, dict) or s.get("_settings_unreadable"):
        return s
    try:
        from . import engine_plan as _ep

        new = _ep.migrate(s)
    except Exception:  # noqa: BLE001 - engine_plan thieu/loi -> cung luat
        new = dict(s)
        new.update({"ocr_reader": "lens_only", "ocr_lens": True, "translate_mode": "online_only", "online_only": True,
                    "offline_only": False, "offline_fallback_policy": "wait"})
        if not isinstance(new.get("offline_fallback_on_no_network"), bool) or new.get("engine_schema") != "1.6.8.3":
            new["offline_fallback_on_no_network"] = False
        new["engine_schema"] = "1.6.8.3"
    new.update(_DON_FORCED)
    if new.get("specialty") in (None, "", "general"):
        new["specialty"] = "medical"  # Chuyen nganh an vao Nang cao, mac dinh Y te (sach cua user deu la sach y)
    _on = any(bool(new.get(k, True)) for k in ("notify_sound", "notify_flash", "notify_toast"))
    for k in ("notify_sound", "notify_flash", "notify_toast"):
        new[k] = _on
    s.clear()
    s.update(new)
    return s


def _guard_combobox_wheel(root):
    """1.6.8.4 MINOR (cong that 16/12): cuon chuot trong Cai dat di qua o
    tha xuong lam doi gia tri (Chuyen nganh medical -> logistics, kho giay
    A4 -> Letter) du user chi muon cuon tab; chuyen nganh nam trong khoa
    cache dich nen doi am tham lam tra truot cache + goi Google that.
    Banh xe tren moi TCombobox chi cuon khung chua no, khong bao gio doi
    gia tri; chon bang bam chuot / phim mui ten van nhu cu."""

    def _on_combobox_wheel(event):
        widget = getattr(event, "widget", None)
        delta = getattr(event, "delta", 0) or 0
        num = getattr(event, "num", 0) or 0
        step = -1 if delta > 0 or num == 4 else 1 if delta < 0 or num == 5 else 0
        if step:
            node = widget
            while node is not None:
                try:
                    if isinstance(node, tk.Canvas):
                        node.yview_scroll(step, "units")
                        break
                    node = node.master
                except tk.TclError:
                    break
        return "break"

    for _seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind_class("TCombobox", _seq, _on_combobox_wheel)

    def _on_combobox_alt_down(event):
        # 1.6.8.6 kiem lai Alt+mũi tên: mo danh sach ro rang ke ca khi o
        # chua co tieu diem hoan toan (su kien tong hop tren PC 6/7).
        widget = getattr(event, "widget", None)
        try:
            # Cuon khung chua de o hien ra truoc khi mo danh sach (o nam
            # duoi mep cuon thi popdown mo ngoai man hinh, phim khong an).
            node = widget
            while node is not None:
                if isinstance(node, tk.Canvas):
                    try:
                        _y = widget.winfo_rooty() - node.winfo_rooty()
                        if _y < 0 or _y > node.winfo_height():
                            _bbox = node.bbox("all")
                            if _bbox and _bbox[3] > 0:
                                _top = node.canvasy(0)
                                _frac = max(0.0, min(1.0,
                                    (_top + _y - 40) / _bbox[3]))
                                node.yview_moveto(_frac)
                    except tk.TclError:
                        pass
                    break
                node = node.master
            widget.focus_force()
            widget.update_idletasks()
            widget.tk.call("ttk::combobox::Post", widget)
            # Dong bo lua chon trong danh sach voi gia tri hien tai de
            # mui ten xuong di tu dung cho (khong quay ve muc dau).
            _pop = str(widget.tk.call("ttk::combobox::PopdownWindow", widget))
            _lb = _pop + ".f.l"
            if widget.tk.call("winfo", "exists", _lb):
                _cur = widget.current()
                if _cur >= 0:
                    widget.tk.call(_lb, "selection", "clear", "0", "end")
                    widget.tk.call(_lb, "selection", "set", _cur)
                    widget.tk.call(_lb, "activate", _cur)
                    widget.tk.call(_lb, "see", _cur)
        except Exception:  # noqa: BLE001
            return None
        return "break"

    root.bind_class("TCombobox", "<Alt-Down>", _on_combobox_alt_down)
    root.bind_class("TCombobox", "<Alt-KeyPress-Down>", _on_combobox_alt_down)

    def _on_combobox_focus(event):
        # O tha xuong nhan tieu diem (Tab/phim) thi cuon khung chua de o
        # hien ra - o duoi mep cuon khong nhan phim Alt+mũi tên duoc.
        widget = getattr(event, "widget", None)
        node = widget
        while node is not None:
            if isinstance(node, tk.Canvas):
                try:
                    _y = widget.winfo_rooty() - node.winfo_rooty()
                    if _y < 0 or _y > node.winfo_height():
                        _bbox = node.bbox("all")
                        if _bbox and _bbox[3] > 0:
                            _frac = max(0.0, min(1.0,
                                (node.canvasy(0) + _y - 40) / _bbox[3]))
                            node.yview_moveto(_frac)
                except tk.TclError:
                    pass
                break
            node = node.master

    root.bind_class("TCombobox", "<FocusIn>", _on_combobox_focus, add="+")


class App(_BASE_TK):
    def __init__(self):
        _enable_windows_dpi_awareness()
        super().__init__()
        self.settings = config.load_settings()
        migrate_settings_1683(self.settings)  # 1.6.8.3 DON + du phong offline (mac dinh TAT)
        # A-21: chi nho 3 lua chon (ui_lang, dst_lang, bilingual) - OCR
        # CO TINH KHONG LUU: lua chon OCR chi co tac dung trong lan
        # chay hien tai, mo lai app la ve mac dinh an toan (auto/tat).
        # File settings.json cu co the con gia tri OCR cu -> ep ve
        # mac dinh ngay khi khoi dong (chi trong bo nho; _persist_choices
        # se ghi de mac dinh nay khi luu).
        self.settings["ocr_engine"] = "auto"
        self.settings["ocr_careful"] = False
        self.settings["ocr_two_column"] = True
        self._lang = self.settings.get("ui_lang", "vi") or "vi"
        _UI_LANG[0] = self._lang  # FIXJ-P
        self._style = ttk.Style(self)
        try:
            self._style.theme_use("clam")
        except tk.TclError:
            pass
        self._setup_style_defaults()
        self._base_title = f"{config.APP_NAME} v{config.VERSION} - {self.t('app_title_suffix')}"
        self.title(self._base_title)
        # fix45: man hinh 1366x768 (laptop pho thong) - cua so 1260x920 cu
        # cao hon man hinh, mep duoi (thanh trang thai) bi cat. Kep theo
        # kich thuoc man hinh (tru taskbar ~40px + thanh tieu de ~30px).
        try:
            _sw, _sh = self.winfo_screenwidth(), self.winfo_screenheight()
        except Exception:
            _sw, _sh = 1920, 1080
        # fix45 E6 (do lai): Windows 1366x768 -> vung lam viec 728 (taskbar
        # 40); thanh tieu de ~23-29 + menu ~20-25 -> vung client toi da
        # ~675. Truoc: _h = sh-80 = 688 + minsize 688 -> cua so 740 > 728,
        # mep duoi nam duoi taskbar va KHONG thu nho duoc. Gio: sh-130,
        # minsize cao toi da 560, dat sat mep tren man hinh.
        _w = min(1260, max(800, _sw - 20))
        _h = min(920, max(520, _sh - 130))
        self.geometry(f"{_w}x{_h}+{max(0, (_sw - _w) // 2)}+0")
        self.minsize(min(1000, _w), min(560, _h))
        # A-14: cooldown ghi dia - provider bi chan 429 thi nho qua lan
        # chay sau, khong phai cho lai tu dau moi lan mo app.
        self.translator = Translator(self.settings, cooldown=ProviderCooldown())
        # 1.6.8.6: sao luu xoay vong hang ngay TM + ban sua; changelog khi
        # mo ban moi. Chay sau khi giao dien dung xong, loi khong chan app.
        try:
            self.after(1500, self._lane_b_startup)
        except Exception:  # noqa: BLE001
            pass
        # HARDEN G3: PDF co mat khau mo -> hoi trong hop thoai (che ky tu).
        try:
            from . import pdf_password

            pdf_password.set_prompter(self._ask_pdf_password)
        except Exception:  # noqa: BLE001
            pass
        self._hook_offline()
        self.files = []
        self.file_statuses = {}  # duong dan file -> 1 trong 8 trang thai (A-15/A-21)
        self.pages = []  # [{page_no, file, orig, trans, ocr_conf, reviewed, warnings}]
        # final3: trang DANG xu ly / dang tam dung (chua vao self.pages):
        # (duong_dan, chi_so_trang_trong_file, tong_trang_file, stage_key).
        self._live_page = None
        self._user_page_pick = None  # trang user tu chon trong bang (None = theo trang moi nhat)
        self._auto_sel_iid = None  # dong app tu chon (de phan biet voi user bam)
        self._waiting_online = None  # N3: (ly_do, retry_at) khi dang cho Google
        self._reader_page = 0  # trang dang xem o tab Doc sach
        self.project = None
        self.job_thread = None
        self.job_stop = threading.Event()
        # final2 (user 20:56): nut Tam dung / Tiep tuc dich. Dat co -> luong
        # dich DUNG truoc lan goi dich vu ke tiep (doan dang goi thi cho xong),
        # khong goi dich vu nao trong luc tam dung; giu moi doan da dich.
        self._user_pause = threading.Event()
        self._paused_at = None  # (done, total) luc tam dung
        self._resume_state = None  # dot tam dung luu tren dia (mo lai app van tiep tuc)
        self._active_file = None
        self.job_queue = queue.Queue()
        self._hook_net_stages()  # 1.6.8.3: su kien mat mang / du phong / co mang lai tu engine_plan (LANE A)
        self._start_model_migration()
        self.tesseract_cmd = config.find_tesseract(self.settings)
        self._photo = None
        # A-20/A-21/A-22: trang thai hang doi + tien do.
        self._queue_rows = {}  # duong dan -> widget tung dong hang doi
        self._file_info = {}  # duong dan -> (mtime, size, so_trang)
        self._file_progress = {}  # duong dan -> (da_xong, tong_so_trang)
        self._output_paths = {}  # duong dan goc -> duong dan file dich da xuat
        # SAVE: ban dich da GHI trong dot hien tai (de tu mo 1 lan khi ca dot
        # xong), thu muc chon o che do "Hoi moi lan", co dang tu xuat sau Dich.
        self._job_outputs = []
        self._job_ask_dir = None
        self._real_out = {}  # HARDEN G4: dst du kien -> duong dan THAT (da rut ten)
        self._auto_export_pending = None
        self._selected_file = None  # file dang chon trong hang doi
        self._job_paused = False  # dot dich bi dung giua chung (nut doi thanh "Tiep tuc dich")
        self._locked = False  # khoa dieu khien khi dang chay (A-22)
        self._progress_indeterminate = False
        # V1 (consolidate): user da xac minh Google 1 lan trong dot nay
        # (E27 - xac minh xong ma Google van chan thi KHONG mo lai trinh
        # duyet, chi bao se tu thu lai); trang thai cap nhat (pill).
        self._verified_once = False
        # R2 (xac minh giua dot): tam dung dot dich khi Google doi xac
        # minh (luong nen cho o _pause_point); URL da mo hop trong dot
        # nay (tranh mo lai); co doi dot moi (resume) sau khi xac minh.
        self._job_pause = threading.Event()
        self._verify_offered_url = None
        self._verify_restart_pending = False
        # R5 (v1.6.6, duong browser): hop thong bao nhe khi cua so
        # webview dang doi user xac minh (chi co nut 'De sau', khong
        # mo them trinh duyet he thong).
        self._browser_wait_dialog = None
        # v1.6.6 (tu dich tiep, 11:26/11:30): dot KHONG duoc ket thuc
        # o trang thai 'xong' khi con trang chua dich do loi provider
        # - hen gio tu chay lai (sau cooldown / het quota) thay vi
        # doi user bam nut. action = viec se lam khi het hen: "job"
        # (dich tiep dot) hoac "layout" (xuat lai PDF giu bo cuc).
        self._auto_resume_after_id = None
        self._auto_resume_at = 0.0
        self._auto_resume_attempts = 0
        self._auto_resume_action = None
        self._auto_resume_failures_before = 0
        # Hen tu dich tiep khi cham ngan sach khoi luong (sua 16/12/2026:
        # truoc day chi bao gio dich tiep roi dung cho bam tay qua ca gio do).
        self._budget_sched = None
        self._budget_sched_token = 0
        self._pending_layout_targets = None
        self._update_state = None
        self._update_downloading = False
        self._build_menu()
        self._build_tabs()
        self._build_statusbar()
        # A-21: phim tat - Ctrl+O them file, Ctrl+Enter bat dau dich.
        self.bind("<Control-o>", lambda _e: self._add_any_file())
        self.bind("<Control-O>", lambda _e: self._add_any_file())
        self.bind("<Control-Return>", lambda _e: self._start_job())
        self.bind("<Control-KP_Enter>", lambda _e: self._start_job())
        # A-22: dong app khi dang dich -> hoi lai (Esc = tiep tuc dich).
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        # (D) tu dich tiep: Windows sap tat may / dang xuat / khoi dong lai (Tk bien
        # WM_QUERYENDSESSION thanh WM_SAVE_YOURSELF) -> luu tien do + GIU dang ky.
        try:
            self.protocol("WM_SAVE_YOURSELF", self._ar_session_ending)
        except tk.TclError:
            pass
        self.after(200, self._poll_queue)
        self._verify_watch_after_id = self.after(int(self.VERIFY_WATCH_S * 1000), self._verify_watch_tick)  # FIXC5B §20
        # V1: kiem tra ban moi o luong nen (khong chan mo app) - ket qua
        # ve qua queue ("update_state") de ve pill o header.
        self.after(3000, self._start_update_check)
        self.after(1500, self._check_setup_failure)
        # G3a BLOCKER-2 (N3, user: "cung phien hoac sau khoi dong lai"): con
        # doan dich offline tu lan truoc -> thu Google nhe roi tu nang cap.
        self.after(5000, self._schedule_pending_upgrade)
        # HARDEN G5: file tam SOT tu lan truoc (mat dien / tat ngang) -> don luc mo app
        # (sau khi khoi phuc dot tam dung; chi mau ten tam cua app, cu hon 60 s).
        self.after(4000, lambda: self._cleanup_job_temp(startup=True))
        self._apply_theme()
        self._refresh_banner()
        _mig = self.settings.get("_migrated_provider")
        if _mig:
            # config.load_settings da chuyen DeepL/Microsoft cu -> Google:
            # noi ro 1 lan (khong im lang doi dich vu cua user).
            self.log(self.t("log_migrated_provider", old=_mig))
        # ONL: nang cap len 1.6.7 -> mac dinh "Chỉ dịch online" (bao 1 lan neu
        # may con bo dich offline da tai).
        try:
            self._tm_upgrade_notice()
        except Exception:  # noqa: BLE001
            pass
        # m-12 (G3a): settings.json hong -> da giu lai (doi ten), bao user 1 lan.
        try:
            _bad_set = config.consume_corrupt_notice()
        except Exception:
            _bad_set = None
        if _bad_set:
            _msg = self.t("settings_corrupt_notice", f=_bad_set)
            self.log("⚠ " + _msg)
            self.set_status(_msg)
        # FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa boi chuong trinh
        # khac -> chua doc duoc lua chon cua user: bao ro + khoa dich / chon
        # che do cho toi khi doc lai duoc (khong gui Google, khong ghi de file).
        self._settings_locked = bool(self.settings.get("_settings_unreadable"))
        if self._settings_locked:
            _msg = self.t("settings_locked")
            self.log("⚠ " + _msg)
            self.set_status(self.t("settings_locked_status"))
            self.after(300, self._show_settings_locked)
        # R2 (realpc2 N5): dong nhat ky nguoi dung KHONG lo duong dan he
        # thong (truoc day " | Tesseract: C:\...\tesseract.EXE"). Co Tesseract
        # -> danh sach engine da noi du; duong dan chi ghi vao file log.
        # 1.6.8.3 (user 11:13 "OCR len và google dịch đã là tốt nhất rồi nên đừng để cái offline làm ảnh hưởng"):
        # Chi Lens -> KHONG do Tesseract / RapidOCR / EasyOCR luc mo app (available_engines goi tesseract --version).
        _engs = available_engines(self.tesseract_cmd) if self._needs_tesseract() else ["Google Lens"]
        self.log(
            self.t("log_ready_prefix")
            + ", ".join(_engs or [self.t("log_no_engine")])
            + ("" if (self.tesseract_cmd or not self._needs_tesseract()) else self.t("log_no_tesseract"))
        )
        if self.tesseract_cmd:
            try:
                from .error_codes import log_event as _le

                _le("INFO", "OCR-READY", "Tesseract", {"path": self.tesseract_cmd})
            except Exception:  # noqa: BLE001
                pass
        # final2: con dot tam dung tu lan mo truoc -> bat "Tiep tuc dich".
        try:
            self._load_resume_state()
        except Exception:
            pass
        # PERF G2 (UIC ap): import san RapidOCR o luong nen SAU khi cua so hien
        # (chi khi nguon CJK / tu nhan) -> lan bam Dich dau khong cho ~2,5 s.
        # Chi import thu vien, KHONG nap mo hinh; doi nguon -> goi lai (idempotent).
        try:
            # 1.6.8.3 (user 11:13): khoi dong am RapidOCR CHI khi che do OCR dung bo doc may (Chi may / Tu dong).
            self.after(1500, lambda: self._needs_tesseract()
                       and self._prewarm_ocr(self.settings.get("src_lang", "auto")))
            self.src_combo.bind(
                "<<ComboboxSelected>>",
                lambda _e: self._needs_tesseract() and self._prewarm_ocr(code_of(self.src_combo.get()), delay=0),
                add="+",
            )
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _prewarm_ocr(src_lang, delay=2.0):
        """PERF G2: khoi dong am RapidOCR (khong bao gio nem loi)."""
        try:
            from .ocr_engine import prewarm_async

            return prewarm_async(src_lang, delay=delay)
        except Exception:  # noqa: BLE001
            return None

    # PERF G3 (UIC ap): xong dot -> giai phong mo hinh OCR/dich/bo cuc sau 10
    # phut RANH (giu mo hinh suot 1 cuon / 1 dot cho nhanh).
    IDLE_RELEASE_MS = 10 * 60 * 1000

    def _arm_idle_release(self):
        self._cancel_idle_release()
        try:
            self._idle_release_id = self.after(self.IDLE_RELEASE_MS, self._idle_release)
        except tk.TclError:
            self._idle_release_id = None

    def _cancel_idle_release(self):
        old = getattr(self, "_idle_release_id", None)
        self._idle_release_id = None
        if old:
            try:
                self.after_cancel(old)
            except tk.TclError:
                pass

    def _idle_release(self):
        self._idle_release_id = None
        _jt = getattr(self, "job_thread", None)
        _lt = getattr(self, "_layout_thread", None)
        if (_jt is not None and _jt.is_alive()) or (_lt is not None and _lt.is_alive()):
            self._arm_idle_release()  # dang dich / xuat -> khong giai phong, hen lai
            return
        try:
            from . import perf_policy

            n = perf_policy.release_idle_models()
            self._idle_released = int(n or 0)
        except Exception:  # noqa: BLE001
            pass

    def t(self, key, **kw):
        """Chuoi giao dien theo ngon ngu hien tai (xem app/i18n.py)."""
        return i18n.get(self._lang, key, **kw)

    def _spec_name(self, code):
        """Ten hien thi cua chuyen nganh theo ngon ngu giao dien."""
        return self.t("spec_" + code) if code in SPECIALTIES else self.t("spec_general")

    # ------------------------------------------------------------------ UI goc
    def _build_menu(self):
        m = tk.Menu(self)
        fm = tk.Menu(m, tearoff=0)
        fm.add_command(label=self.t("menu_open_project"), command=self._open_project)
        fm.add_command(label=self.t("menu_save_project"), command=self._save_project)
        fm.add_separator()
        # 1.6.8.3 DON (user 11:19 giao quyen, DON_MENU_CAIDAT.md): BO "PDF tìm được chữ (chỉ OCR)", "Xuất phiếu soát
        # chữ vàng", "Hẹn giờ bắt đầu dịch" + "Huỷ hẹn giờ", "Khi dịch xong → ngủ/tắt máy"; "Quên các chữ đã sửa"
        # GOP voi "Quên các chỗ đã sửa trong Word" -> 1 nut trong Cai dat > Nang cao.
        fm.add_command(label=self.t("menu_history"), command=self._show_history)  # 1.6.8
        fm.add_separator()
        # 1.6.9.0 don giao dien: "Kiem tra nhanh truoc khi dich" +
        # "Dich tiep hom nay" trung dung 2 nut o man hinh chinh
        # (btn_preflight/btn_today) -> bo khoi menu, khong mat duong.
        # 1.6.8.9 don giao dien: 4 nut Sao luu/Khoi phuc/Don dem/Quay lai
        # trung y het nut trong Cai dat > Nang cao -> bo khoi menu (van con
        # duong o Nang cao). Thay bang gop/tach/nen trong luong san co.
        fm.add_command(label="Gộp các chương PDF thành 1 sách…",
                       command=self._merge_chapters_dialog)
        fm.add_command(label="Tách sách PDF thành chương…",
                       command=self._split_book_dialog)
        fm.add_command(label="Nén ảnh quét trong PDF đã dịch…",
                       command=self._compress_pdf_dialog)
        fm.add_command(label="Kiểm tra Hình/Bảng được nhắc trong sách…",
                       command=self._figure_refs_dialog)
        fm.add_command(label="Kiểm tra bản xuất so với gốc…",
                       command=self._compare_export_dialog)
        # 1.6.9.3 don giao dien: bo muc menu "Nhan hinh con thieu..."
        # trung hop thoai trong trinh sua (Danh sach) + bao cao chat
        # luong; menu 14 -> 13 muc, khong mat duong nao.
        fm.add_separator()
        fm.add_command(label=self.t("menu_exit"), command=self.destroy)
        m.add_cascade(label=self.t("menu_file"), menu=fm)
        hm = tk.Menu(m, tearoff=0)
        hm.add_command(label=self.t("menu_user_guide"), command=self._show_help)
        # 1.6.8.3 DON: "Hướng dẫn nhanh (4 bước)" GOP vao "Hướng dẫn sử dụng" (trung noi dung).
        hm.add_command(label=self.t("menu_crash_bundle"), command=self._crash_bundle)  # 1.6.8 lean 6
        hm.add_command(label=self.t("menu_check_update"), command=self._manual_update_check)  # 1.6.8 R11
        hm.add_command(
            label=self.t("menu_about"),
            command=lambda: messagebox.showinfo(
                self.t("menu_about"),
                self.t("about_body", app=config.APP_NAME, ver=config.VERSION),
            ),
        )
        m.add_cascade(label=self.t("menu_help"), menu=hm)
        self.config(menu=m)

    def _build_tabs(self):
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(8, 4))
        self.tab_translate = ttk.Frame(self.nb)
        self.tab_review = ttk.Frame(self.nb)
        self.tab_reader = ttk.Frame(self.nb)
        self.tab_quick = ttk.Frame(self.nb)
        self.tab_settings = ttk.Frame(self.nb)
        self.nb.add(self.tab_translate, text=self.t("tab_translate"))
        self.nb.add(self.tab_review, text=self.t("tab_review"))
        self.nb.add(self.tab_reader, text=self.t("tab_reader"))
        self.nb.add(self.tab_quick, text=self.t("tab_quick"))
        self.nb.add(self.tab_settings, text=self.t("tab_settings"))
        self._build_tab_translate()
        self._build_tab_review()
        self._build_tab_reader()
        self._build_tab_quick()
        self._build_tab_settings()

    def _palette(self):
        return _DARK if self.settings.get("dark_mode", False) else _LIGHT

    def _setup_style_defaults(self):
        """Font mac dinh cho widget tk (Listbox/Menu) + mau dropdown
        cua Combobox. Goi TRUOC khi tao widget (option_add chi co
        tac dung luc widget moi duoc tao)."""
        p = self._palette()
        # Ten font co khoang trang (DejaVu Sans / Segoe UI) phai dat
        # trong ngoac nhon theo cu phap Tk, neu khong Tk hieu nham
        # "Sans"/"UI" la co chu -> loi "expected integer".
        self.option_add("*Font", f"{{{_FONT}}} 10")
        self.option_add("*Menu.font", f"{{{_FONT}}} 10")
        self.option_add("*TCombobox*Listbox.background", p["input_bg"])
        self.option_add("*TCombobox*Listbox.foreground", p["input_fg"])
        self.option_add("*TCombobox*Listbox.selectBackground", p["sel_bg"])
        self.option_add("*TCombobox*Listbox.selectForeground", p["sel_fg"])
        self.option_add("*TCombobox*Listbox.font", f"{{{_FONT}}} 10")
        _guard_combobox_wheel(self)

    def _build_statusbar(self):
        # fix45: pack TRUOC notebook (before=self.nb) - truoc day pack sau
        # notebook nen cua so thap (man 1366x768) thi thanh trang thai +
        # nhat ky bi day ra ngoai, khong con thay.
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", side="bottom", before=self.nb)
        ttk.Separator(self, orient="horizontal").pack(fill="x", side="bottom", before=self.nb)
        self.status_var = tk.StringVar(value=self.t("status_ready"))
        # final2 (review 02-main-running): truoc day o nhat ky 2 dong (chu
        # mono, ngat GIUA tu) nam canh dong trang thai -> chu bi cat 2 dau
        # ("êm tự dịch…", "(miễ"). Nay: thanh day = 1 dong trang thai DAY DU
        # (tu xuong dong, khong bao gio cat ngang) + nut "Nhat ky (N moi)"
        # mo cua so nhat ky day du (xuong dong theo tu, sao chep duoc).
        # realpc (fr 125%): "Journal (1 nouv.)" cham vien phai -> dat le ngang
        # ro rang + be rong (ky tu) du cho chu dai nhat (N = 999) de nut khong
        # nhay kich thuoc khi so dem doi.
        _log_w = max(len(self.t("btn_log")), len(self.t("btn_log_new", n="99+"))) + 1
        self._btn_log = ttk.Button(bottom, text=self.t("btn_log"), command=self._open_log_window,
                                   width=_log_w, padding=(8, 2))
        self._btn_log.pack(side="right", padx=(6, 10), pady=(3, 3))
        # G3a: nhan "Chế độ: chỉ dịch online" luon thay o thanh trang thai.
        # ONL (user 2026-11-26 14:12): nut "Chế độ: …" LUON hien (ca 3 che do) -
        # bam vao mo menu nho doi nhanh che do (khong them hang, khong doi bo cuc).
        # 1.6.8.3 DON (user 11:17-11:21): BO nut "Chế độ: …" (3 che do dich + 3 che do OCR). Man chinh chi Lens + Google:
        # nhan nho KHONG bam duoc "Lens đọc · Google dịch" (+ "· mất mạng: dịch tạm offline" khi cong tac Nang cao BAT).
        self._mode_badge = ttk.Label(bottom, text=self._engine_label_text(), style="Muted.TLabel")
        self._mode_badge_before = self._btn_log
        self._refresh_mode_badge()
        self._status_label = _UserLabel(
            bottom, textvariable=self.status_var, style="Status.TLabel", anchor="w", justify="left"
        )
        self._status_label.pack(side="left", fill="x", expand=True, padx=10, pady=(4, 3))
        # 1.6.8.3 DON: nut "Tốc độ: …" o thanh duoi AN (chon Toc do o Cai dat > Nang cao) - _build_speed_badge khong goi.

        def _wrap_status(_e=None, lb=self._status_label):
            try:
                w = lb.winfo_width()
                if w > 60:
                    lb.configure(wraplength=w - 4)
            except tk.TclError:
                pass

        self._status_label.bind("<Configure>", _wrap_status, add="+")
        # Bo dem nhat ky that (khong hien tren cua so chinh; cua so Nhat ky
        # chep tu day). Van la ScrolledText de moi cho doc log_text cu chay.
        self.log_text = ScrolledText(bottom, height=2, state="disabled", wrap="word", font=_mono_font(9))
        self._log_unseen = 0
        self._log_win = None
        self._log_win_text = None

    def _engine_label_text(self):
        """1.6.8.3 DON: nhan thanh duoi (khong bam duoc) - noi that app doc/dich bang gi."""
        txt = self.t("engine_label")
        if offline_fallback_on(self.settings):
            txt += " · " + self.t("engine_label_offline")
        return txt

    def _refresh_mode_badge(self):
        """1.6.8.3 DON: nhan "Lens đọc · Google dịch" (khong con menu che do)."""
        b = getattr(self, "_mode_badge", None)
        if b is None:
            return
        try:
            b.configure(text=self._engine_label_text())
            if not b.winfo_manager():
                b.pack(side="right", padx=(6, 0), pady=(3, 3), before=self._mode_badge_before)
        except tk.TclError:
            pass

    def _set_translate_mode(self, mode, origin="main"):
        """ONL (user 2026-11-26 14:12): doi che do dich (menu nhanh o man chinh
        hoac Cai dat). Ap dung NGAY cho cac doan CHUA dich (dict settings dung
        chung voi Translator), doan da dich giu nguyen; nho qua khoi dong lai.
        Che do (2)/(3) ma may chua co bo dich offline -> de nghi tai.

        FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa -> KHONG doi che do
        (che do dang la "chua biet"): mo hop bao + de user bam Thu lai."""
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            self._show_settings_locked()
            return config.translate_mode_of(self.settings)
        old = config.translate_mode_of(self.settings)
        new = config.apply_translate_mode(self.settings, mode)
        tmv = getattr(self, "translate_mode_var", None)
        try:
            if tmv is not None and tmv.get() != new:
                tmv.set(new)
        except tk.TclError:
            pass
        self._refresh_mode_badge()
        if old == new:
            return new
        self.log("ⓘ " + self.t("log_mode_changed", mode=self.t("tm_" + new)))
        self._warn_mode_conflict()  # 1.6.8.3 R7b
        if old == "offline_only":
            # FIXB (G3b MAJOR-6) / FIXM: sach da dich o "Chỉ dịch offline" giu nguyen
            # ban offline (khong tu nang cap N3) sau khi doi che do - noi ro 1 lan.
            try:
                from .online_policy import PendingUpgrades, is_offline_only_job

                _m3 = [j for j in PendingUpgrades().list(include_offline_only=True) if is_offline_only_job(j)]
                if _m3:
                    self.log("ⓘ " + self.t("tm_offline_books_kept", n=len(_m3)))
            except Exception:  # noqa: BLE001
                pass
        if origin in ("main", "conflict"):
            config.save_settings(self.settings)
        # FIXE (user 2026-11-26 22:27): doi che do GIUA DOT (dang chay / dang tam
        # dung / dang cho Google). Dict settings dung chung voi Translator nen
        # luot goi dich KE TIEP doc che do moi (doan dang goi do hoan tat theo
        # che do luc no bat dau; config.apply_translate_mode ghi theo thu tu an
        # toan luong). Lan cho Google dang do duoc danh thuc de doc lai che do
        # ngay: sang (3) -> thoi cho, KHONG thu Google them lan nao.
        self._translator_call("notify_mode_changed")
        waiting = getattr(self, "_waiting_online", None) is not None
        card = getattr(self, "_offline_card", None)
        try:
            if new == "online_only":
                if card is not None and card.winfo_manager():
                    self._n3_card_online_only()
            elif new == "offline_only":
                if waiting or (card is not None and card.winfo_manager()):
                    # Khong goi _choose_offline_now (no dat lua chon phien
                    # "offline" -> sau nay doi ve (2) se khong hoi nua): che do (3)
                    # tu ket thuc lan cho (online_policy.effective). Chi don the.
                    self._hide_offline_card()
                    self._waiting_online = None
                    try:
                        self._bw_sync("offline")
                    except Exception:  # noqa: BLE001
                        pass
                    self._restore_active_row()
            elif waiting and card is not None and card.winfo_manager():
                self._n3_card_full()
        except (tk.TclError, AttributeError):
            pass
        if self._job_active() and self._user_pause.is_set():
            # dang tam dung: nhac lai cach lam tiep tren thanh trang thai
            self._show_paused_status()
        if new != "online_only":
            self.after_idle(lambda: self._tm_offer_offline(new))
        return new

    def _set_ocr_reader(self, mode, origin="main"):
        """1.6.8 (user 2026-12-04 09:32/09:35): doi che do OCR (menu nhanh / the cho Lens / Cai dat). Co hieu luc NGAY
        (ca giua dot: trang / anh ke tiep; lan CHO Lens dang do doc lai che do moi trong <= 1 s)."""
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            self._show_settings_locked()
            return config.ocr_reader_of(self.settings)
        old = config.ocr_reader_of(self.settings)
        new = config.apply_ocr_reader(self.settings, mode, live=True)
        for _vn in ("_ocr_reader_var", "ocr_reader_set_var"):
            _v = getattr(self, _vn, None)
            try:
                if _v is not None and _v.get() != new:
                    _v.set(new)
            except tk.TclError:
                pass
        if old == new:
            return new
        self.log("ⓘ " + self.t("log_ocr_reader_changed", mode=self.t("or_" + new)))
        if origin in ("main", "conflict"):
            config.save_settings(self.settings)
        self._warn_mode_conflict()  # 1.6.8.3 R7b
        try:
            self._refresh_banner()  # 1.6.8.3 R5b: canh bao Tesseract theo che do moi
        except Exception:  # noqa: BLE001
            pass
        return new

    def _warn_mode_conflict(self):
        """1.6.8.3 R7b: vua chon thanh cap Chi dich offline + Chi Lens -> 1 dong ro rang (khong doi gi thay user)."""
        try:
            if self._mode_conflict() == "offline_lens":
                msg = self.t("conflict_status")
                self.log("⚠ " + msg)
                self.set_status(msg)
        except Exception:  # noqa: BLE001
            pass

    def _build_lens_card(self, parent):
        """1.6.8 (user 09:35): the CHO GOOGLE LENS (che do Chi Lens, mat mang / Lens bi chan) - thong bao ro ly do + gio
        thu lai, 3 lua chon che do OCR (radio, nhu the tam dung) + nut "Tiếp tục" (thu Lens NGAY / ap dung che do vua
        chon). Thay cho dong tien do khi hien (chi cao them 1 hang)."""
        card = ttk.Frame(parent)
        self._lens_card_msg = _UserLabel(card, text=self.t("lens_card_lead"), style="Warn.TLabel", justify="left")
        self._lens_card_msg.grid(row=0, column=0, columnspan=4, sticky="we", padx=(2, 6))
        self._lens_card_msg.bind("<Configure>", lambda _e: self._lens_card_msg.winfo_width() > 100
                                 and self._lens_card_msg.configure(wraplength=self._lens_card_msg.winfo_width() - 4),
                                 add="+")
        if getattr(self, "_ocr_reader_var", None) is None:
            self._ocr_reader_var = tk.StringVar(value=config.ocr_reader_of(self.settings))
        self._lens_radios = {}  # 1.6.8.3 DON: bo 3 lua chon bo doc trong the cho Lens (man chinh chi Lens)
        self.btn_lens_continue = ttk.Button(card, text=self.t("btn_lens_continue"), command=self._lens_card_continue,
                                            style="Resume.TButton", padding=(10, 1))
        self.btn_lens_continue.grid(row=1, column=3, sticky="e", padx=2, pady=(1, 0))
        card.columnconfigure(3, weight=1)
        return card

    def _show_lens_card(self, info=None):
        card = getattr(self, "_lens_card", None)
        if card is None:
            return
        info = info or {}
        try:
            msg = str(info.get("message") or self.t("lens_card_lead"))
            if info.get("clock"):
                msg += " (" + self.t("lens_card_retry", t=info["clock"]) + ")"
            if self._lang != "vi":
                try:
                    from .warn_i18n import render as _rnd

                    msg = _rnd(msg, self._lang)
                except Exception:  # noqa: BLE001
                    pass
            self._lens_card_msg.configure(text=msg)
            v = getattr(self, "_ocr_reader_var", None)
            if v is not None and v.get() != config.ocr_reader_of(self.settings):
                v.set(config.ocr_reader_of(self.settings))
            # 1.6.8.3 N8 (user 10:08/10:12): Chi Lens = chi Lens doc -> the cho KHONG moi doi bo doc giua chung
            # (an 3 radio); doi che do van o Cai dat / nut "Chế độ" nhu moi khi.
            _pure = config.ocr_reader_of(self.settings) == "lens_only"
            for _r in (getattr(self, "_lens_radios", None) or {}).values():
                try:
                    if _pure:
                        _r.grid_remove()
                    else:
                        _r.grid()
                except tk.TclError:
                    pass
            self._net_wait_toast(msg)
            if not card.winfo_manager():
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and _pr.winfo_manager():
                    _pr.pack_forget()
                card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)
            if not getattr(self, "_lens_wait_logged", False):
                self._lens_wait_logged = True
                self.log("⚠ " + msg)
            self.set_status(msg)
            if getattr(self, "_quick_busy", False) and getattr(self, "quick_in", None) is not None:
                # N7a: dang Quet nhanh (nguoi dung o tab Quet nhanh) -> o chu cung bao ro dang cho Lens
                self.quick_in.delete("1.0", "end")
                self.quick_in.insert("1.0", msg + "\n\n" + self.t("quick_lens_card_hint"))
        except (tk.TclError, AttributeError):
            pass

    NET_WAIT_TOAST_S = 120

    def _net_wait_toast(self, msg):
        """1.6.8.3 N8: cho mang / Lens / Google LAU (>= 2 phut) -> 1 thong bao loai loi CHO MOI LAN mat ket noi
        (khong chuong / khong nhay them). Lan cho moi bat dau khi the cho an roi hien lai."""
        now = time.monotonic()
        t0 = getattr(self, "_net_wait_since", None)
        if t0 is None:
            self._net_wait_since = now
            self._net_wait_told = False
            try:
                self.after(int(self.NET_WAIT_TOAST_S * 1000) + 500,
                           lambda t=now, m=msg: getattr(self, "_net_wait_since", None) == t and self._net_wait_toast(m))
            except (tk.TclError, AttributeError):
                pass
            return
        if not getattr(self, "_net_wait_told", False) and now - t0 >= self.NET_WAIT_TOAST_S:
            self._net_wait_told = True
            try:
                self._attn_notify("error", self.t("notify_body_wait_net", m=int((now - t0) // 60), msg=msg),
                                  title=self.t("notify_title_wait_net"))
            except Exception:  # noqa: BLE001
                pass

    def _hide_lens_card(self, info=None):
        self._net_wait_since = None  # 1.6.8.3 N8: het cho -> lan sau la lan mat ket noi moi
        card = getattr(self, "_lens_card", None)
        was = bool(card is not None and card.winfo_manager())
        try:
            if was:
                card.pack_forget()
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and not _pr.winfo_manager():
                    _pr.pack(fill="x", padx=8, pady=(0, 1), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass
        if was and (info or {}).get("why") == "lens_ok":
            self.log("✓ " + self.t("log_lens_back"))
            self.set_status(self.t("log_lens_back"))
        self._lens_wait_logged = False

    def _lens_card_continue(self):
        """Nut "Tiếp tục" cua the cho Lens: thu Google Lens NGAY (hoac doc bang may neu vua chon che do khac)."""
        try:
            from . import ocr_lens as _ol

            _ol.retry_now()
        except Exception:  # noqa: BLE001
            pass

    def _job_active(self):
        """FIXE: dang co dot dich (dang chay hoac dang tam dung)."""
        th = getattr(self, "job_thread", None)
        return bool(th is not None and th.is_alive())

    def _show_settings_locked(self):
        """FIXC (G3c NEW-MAJOR-4): hop bao file cai dat bi khoa + nut Thu lai
        (askretrycancel). Retry -> doc lai file ngay; Cancel -> giu trang thai
        khoa (user bam nut \"Che do\" hoac nut Dich de thu lai sau)."""
        if self.settings.get("_settings_unreadable"):
            self._settings_locked = True
        if not getattr(self, "_settings_locked", False) or getattr(self, "_destroying", False):
            return
        try:
            retry = self._modal_or_notice(messagebox.askretrycancel, self.t("settings_locked_title"),
                                          self.t("settings_locked"), auto_value=False)
        except tk.TclError:
            return
        if retry:
            self._retry_settings_load()

    def _retry_settings_load(self):
        """FIXC (G3c NEW-MAJOR-4): doc lai settings.json sau khi user dong
        chuong trinh dang khoa file. Doc duoc -> mo khoa: dung DUNG lua chon da
        luu, bat lai nut Dich / chon Che do. Van khoa -> giu khoa + bao lai."""
        try:
            s = config.load_settings()
        except Exception:  # noqa: BLE001 - doc lai loi khong duoc vo app
            return False
        if s.get("_settings_unreadable"):
            self._settings_locked = True
            self.set_status(self.t("settings_locked_status"))
            return False
        # Giu NGUYEN object dict settings (Translator cam chung) + ep lai cac
        # lua chon OCR chi co tac dung trong lan chay (nhu __init__).
        self.settings.clear()
        self.settings.update(s)
        migrate_settings_1683(self.settings)
        self.settings["ocr_engine"] = "auto"
        self.settings["ocr_careful"] = False
        self.settings["ocr_two_column"] = True
        self._lang = self.settings.get("ui_lang", "vi") or "vi"
        _UI_LANG[0] = self._lang  # FIXJ-P
        self._settings_locked = False
        self._refresh_mode_badge()
        self._refresh_settings_mode()
        self._refresh_start_button()
        msg = self.t("settings_unlocked")
        self.log("✓ " + msg)
        self.set_status(msg)
        return True

    def _refresh_settings_mode(self):
        """FIXC (G3c NEW-MAJOR-4): khoa/mo 3 radio Che do trong hop Cai dat
        theo trang thai khoa settings (hop mo truoc khi khoa thi khoa ngay)."""
        locked = bool(getattr(self, "_settings_locked", False))
        for _r in (getattr(self, "_tm_radios", None) or {}).values():
            try:
                _r[2].configure(state="disabled" if locked else "normal")
            except (tk.TclError, AttributeError):
                pass

    def _tm_job_start_check(self):
        """ONL: bat dau dot o che do "Chỉ dịch offline" ma thieu bo dich offline
        cho cap dang chon -> noi RO (khong hop thoai chan): doan nao khong dich
        offline duoc KHONG gui Google (che do 3 = khong mang, FIXB MINOR-6) - giu
        goc, tinh chua dich, bao ro cach khac phuc; tai bo dich trong Cai dat.
        Tra ve danh sach thieu / None."""
        if config.translate_mode_of(self.settings) != "offline_only":
            return None
        try:
            missing = self._ms_missing_for_job()
        except Exception:  # noqa: BLE001
            return None
        if not missing:
            return None
        if missing == "unroutable":
            what = "—"
        else:
            what = ", ".join(dict.fromkeys(self._ms_name(it, short=True) for it in missing))
        msg = self.t("tm_offline_missing_start", what=what)
        self.log("⚠ " + msg)
        # cau day du vao Nhat ky; thanh trang thai chi cau NGAN (cau dai xuong
        # dong lam thanh day cao len, day hang Ket qua ra ngoai 1366x768@125%).
        self.set_status(self.t("tm_offline_missing_status", what=what))
        return missing

    def _n3_card_full(self):
        """The N3 day du (che do 2): hien lai "Dịch offline ngay" + "Nhớ lựa chọn"
        (sau khi the dang o dang chi-online)."""
        try:
            if not self.btn_offline_now.winfo_manager():
                self.btn_offline_now.pack(side="left", padx=2, before=self.btn_wait_online)
            if not self.chk_n3_remember.winfo_manager():
                self.chk_n3_remember.pack(side="left", padx=(6, 2))
        except (tk.TclError, AttributeError):
            pass

    def _tm_offer_offline(self, mode):
        """ONL: chon (2)/(3) ma chua co bo dich offline cho cap ngon ngu dang
        chon -> hoi tai (dung luong, chat luong thap hon Google, canh bao
        Nhat/Trung/Han -> Viet sach y khoa). Tra ve "ready" | "unroutable" |
        "offered" | "declined" | "unknown"."""
        missing = self._ms_missing_for_job()
        try:
            src = code_of(self.src_combo.get())
            dst = code_of(self.dst_combo.get())
        except Exception:  # noqa: BLE001
            src, dst = "auto", "vi"
        cjk = dst == "vi" and src in ("ja", "zh", "ko", "zh-cn", "zh-tw")
        warn = ("\n\n" + self.t("tm_cjk_medical_warn")) if cjk else ""
        if missing is None:
            return "unknown"
        if missing == "unroutable":
            msg = self.t("tm_no_offline_route", mode=self.t("tm_" + mode))
            self.log("⚠ " + msg)
            self.set_status(self.t("tm_no_offline_route_status"))
            return "unroutable"
        if not missing:
            if cjk:
                self.log("⚠ " + self.t("tm_cjk_medical_warn"))
            return "ready"
        size = sum(int(it.get("size") or 0) for it in missing)
        what = ", ".join(dict.fromkeys(self._ms_name(it, short=True) for it in missing))
        q = self.t("tm_dl_offer", mode=self.t("tm_" + mode), what=what, mb=self._ms_mb(size)) + warn
        self._tm_last_offer = q  # test/bao cao
        if getattr(self, "_tm_auto_answer", None) is not None:  # test: khong mo hop thoai
            yes = bool(self._tm_auto_answer)
        elif self._job_active():
            # FIXE: dang dich / dang tam dung -> de nghi tai KHONG CHAN (khong hop
            # thoai modal): nut Tiep tuc / Tam dung / Dung / Che do van bam duoc.
            self._tm_offer_nonmodal(q, missing, size, what)
            return "offered_nonmodal"
        else:
            yes = messagebox.askyesno(self.t("tm_dl_title"), q, parent=self)
        if not yes:
            msg = self.t("tm_dl_later", what=what)
            self.log("ⓘ " + msg)
            self.set_status(self.t("tm_dl_later_status", what=what))
            return "declined"
        for it in missing:
            self._ms_download(it["pair"], size=int(it.get("size") or 0))
        return "offered"

    def _tm_offer_nonmodal(self, q, missing, size, what):
        """FIXE: cua so nho KHONG modal (khong grab) de nghi tai bo dich offline
        khi dang dich / tam dung. Dong cua so = De sau (bao 1 cau, nhu hop cu)."""
        old = getattr(self, "_tm_offer_win", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except tk.TclError:
            pass
        win = tk.Toplevel(self)
        self._tm_offer_win = win
        win.title(self.t("tm_dl_title"))
        win.resizable(False, False)
        try:
            win.transient(self)
        except tk.TclError:
            pass
        frm = ttk.Frame(win, padding=14)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=q, wraplength=460, justify="left").pack(anchor="w", fill="x")
        row = ttk.Frame(frm)
        row.pack(anchor="e", pady=(12, 0))

        def _later():
            try:
                win.destroy()
            except tk.TclError:
                pass
            self._tm_offer_win = None
            msg = self.t("tm_dl_later", what=what)
            self.log("ⓘ " + msg)
            if not (self._job_active() and self._user_pause.is_set()):
                self.set_status(self.t("tm_dl_later_status", what=what))

        def _yes():
            try:
                win.destroy()
            except tk.TclError:
                pass
            self._tm_offer_win = None
            for it in missing:
                self._ms_download(it["pair"], size=int(it.get("size") or 0))

        self._tm_offer_yes = _yes  # test
        self._tm_offer_later = _later  # test
        ttk.Button(row, text=self.t("btn_n3_download", mb=self._ms_mb(size)), command=_yes,
                   style="Primary.TButton").pack(side="left", padx=(0, 8))
        ttk.Button(row, text=self.t("verify_btn_later"), command=_later).pack(side="left")
        win.protocol("WM_DELETE_WINDOW", _later)
        return win

    def _tm_upgrade_notice(self):
        """ONL: nguoi nang cap bi chuyen sang mac dinh moi "Chỉ dịch online" ma
        may con bo dich offline da tai -> bao DUNG 1 lan (roi luu "translate_mode"
        xuong dia nen lan sau khong con chuyen doi nua)."""
        why = self.settings.pop("_migrated_translate_mode", None)
        if why is None:
            return False
        shown = False
        if why == "default" and config.translate_mode_of(self.settings) == "online_only" and offline_fallback_on(self.settings):
            have = False
            try:
                have = any(it.get("status") == "installed" for it in (self._ms_pairs() or []))
                if not have:
                    from . import offline_mt as _om

                    have = bool(_om.installed_pairs())
            except Exception:  # noqa: BLE001
                have = False
            if have:
                msg = self.t("mode_notice_167")
                self.log("ⓘ " + msg)
                # thanh trang thai: cau NGAN 1 dong (cau day du 3 dong o fr lam thanh
                # day cao 121 px, day hang Ket qua ra ngoai 1366x768@125% - do o
                # ONL/logs/measure_live.txt); cau day du nam trong Nhat ky.
                short = self.t("mode_notice_167_status")
                self.set_status(short)
                # thanh trang thai luc mo app con bi cac dong khoi dong ghi de ->
                # nhac lai 1 lan sau khi mo xong (cung cau, khong them hop thoai).
                # FIXF-P: KHONG ghi de cau user vua tro chuot xem (vd canh bao thieu
                # Tesseract) - chi nhac lai khi user chua tro vao dau tu luc mo app.
                _t_sched = time.monotonic()

                def _remind(m=short, t0=_t_sched):
                    if getattr(self, "_status_hover_ts", 0.0) <= t0:
                        self.set_status(m)

                self.after(2500, _remind)
                shown = True
        config.save_settings(self.settings)
        return shown

    def log(self, msg):
        # 1.6.8.3 N9 (AU 12): moi dong nhat ky giao dien GHI THEM vao sachdich.log (truoc chi o o Nhat ky -> mat khi
        # tat app, khong kiem lai duoc cac khoang im lang). Loi ghi file khong bao gio lam hong giao dien.
        _ui_file_log(msg)
        self.log_text.config(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")
        win_txt = getattr(self, "_log_win_text", None)
        if win_txt is not None:
            try:
                win_txt.config(state="normal")
                win_txt.insert("end", msg + "\n")
                win_txt.see("end")
                win_txt.config(state="disabled")
                return
            except tk.TclError:
                self._log_win_text = None
        self._log_unseen = getattr(self, "_log_unseen", 0) + 1
        btn = getattr(self, "_btn_log", None)
        if btn is not None:
            try:
                # UIC: toi da "99+" -> be rong nut co dinh nho hon (truoc dat cho 999)
                btn.configure(text=self.t("btn_log_new", n=self._log_unseen if self._log_unseen <= 99 else "99+"))
            except tk.TclError:
                pass

    def _open_log_window(self):
        """Cua so Nhat ky day du: xuong dong theo TU (khong cat chu), cuon
        duoc, nut Sao chep + Dong. Mo roi thi bo dem 'moi' ve 0."""
        win = getattr(self, "_log_win", None)
        try:
            if win is not None and win.winfo_exists():
                win.deiconify()
                win.lift()
                return win
        except tk.TclError:
            pass
        win = tk.Toplevel(self)
        win.title(self.t("log_win_title"))
        win.transient(self)
        p = self._palette()
        win.configure(bg=p["bg"])
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(900, sw - 80), min(480, sh - 160)
        win.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        btns = ttk.Frame(win)
        btns.pack(side="bottom", fill="x", padx=10, pady=(4, 10))
        txt = ScrolledText(win, wrap="word", font=_mono_font(10), bg=p["log_bg"], fg=p["log_fg"])
        txt.pack(fill="both", expand=True, padx=10, pady=(10, 0))
        txt.insert("1.0", self.log_text.get("1.0", "end-1c"))
        txt.see("end")
        txt.config(state="disabled")

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(self.log_text.get("1.0", "end-1c"))
            except tk.TclError:
                pass

        def _close():
            self._log_win_text = None
            self._log_win = None
            try:
                win.destroy()
            except tk.TclError:
                pass

        ttk.Button(btns, text=self.t("btn_log_close"), command=_close).pack(side="right")
        ttk.Button(btns, text=self.t("btn_log_copy"), command=_copy).pack(side="right", padx=6)
        win.protocol("WM_DELETE_WINDOW", _close)
        self._log_win = win
        self._log_win_text = txt
        self._log_unseen = 0
        try:
            self._btn_log.configure(text=self.t("btn_log"))
        except tk.TclError:
            pass
        return win

    def set_status(self, msg):
        clean = _user_visible(msg)
        if clean != msg and msg != getattr(self, "_last_tech_status", None):
            # ban co ma ky thuat -> chi vao nhat ky (1 lan moi chuoi)
            self._last_tech_status = msg
            try:
                self.log("ⓘ " + msg)
            except Exception:
                pass
        self.status_var.set(clean)

    def _provider_notice_text(self, provider, text, remaining, short=0):
        """Cau bao het han muc theo NGON NGU giao dien (translator chi co
        ban tieng Viet). remaining = so giay con bi chan (None = khong ro).
        short=0: ban day du (log); 1: 1 dong cho thanh trang thai; 2: ngan nhat."""
        if provider == "google":
            # final2: trang thai mat ket noi Google (OutageBackoff, port VI):
            # translator luu tieng Viet -> hien theo ngon ngu giao dien.
            try:
                from .warn_i18n import render as _wrender

                out = _wrender(text, self._lang)
            except Exception:
                out = text
            # Ban ngan cho thanh trang thai (ban day du vao nhat ky):
            # 1 = bo ve sau ';', 2 = bo them phan trong ngoac (ban GON giu so
            # giay: _google_notice_compact).
            if short >= 1:
                out = out.split(";")[0].strip()
            if short >= 2:
                out = re.sub(r"\s*\([^)]*\)", "", out).strip()
            return out
        # N4 (user 22:03): dich vu thu 2 da bo hẳn -> khong con thong bao het han
        # muc rieng; dich vu khac (Libre do user cau hinh) hien nguyen van.
        return text

    def _google_notice_compact(self, text, level):
        """Cau gon cho thanh trang thai, GIU con so (giay cho / giay thu lai)
        cua thong bao Google mat ket noi. level 3 = gon, 4 = ngan nhat.
        Khong nhan ra mau -> None (dung cac ban cat ngan cu)."""
        try:
            from . import warn_i18n as _wi

            for _key, _ik in (("google_outage_wait", "status_g_wait"),
                              ("google_outage_fallback", "status_g_fallback")):
                m = _wi._compile(_wi.TEMPLATES[_key]["vi"]).match(str(text))
                if m:
                    return "⚠ " + self.t(f"{_ik}_{'short' if level <= 3 else 'min'}", **m.groupdict())
        except Exception:  # noqa: BLE001 - chi la ban hien thi gon
            return None
        return None

    def _show_provider_notice(self, provider, text, remaining=None):
        """Hien NGAY thong bao dich vu (vd Google mat ket noi): thanh
        trang thai duoi day cua so (thay o MOI tab, khong them hang -> khong
        day nut nao ra ngoai) chuyen sang chu cam dam 1 dong va GIU den khi
        het bi chan (tien do khong ghi de); ban day du (ca cach tang han
        muc) vao nhat ky. Khong chan, khong hop thoai."""
        full = self._provider_notice_text(provider, text, remaining)
        lb = getattr(self, "_status_label", None)
        if provider == "google":
            try:
                from .warn_i18n import wmsg as _wmsg

                _recovered = text == _wmsg("google_outage_recovered")
            except Exception:
                _recovered = False
            if _recovered:
                # final2: Google da ket noi lai -> bo dong bao cam, ve trang
                # thai thuong + 1 dong xanh trong nhat ky.
                self.log("✓ " + full)
                if getattr(self, "_provider_notice", None) and self._provider_notice[0] == "google":
                    self._provider_notice = None
                    try:
                        lb.configure(textvariable=self.status_var, foreground="", font="")
                    except (tk.TclError, AttributeError):
                        pass
                self.set_status(full)
                return
        self.log("⚠ " + full)
        if lb is None:
            return
        dark = bool(self.settings.get("dark_mode", False))
        try:
            import tkinter.font as _tkf

            msg = ""
            _fnt = _tkf.Font(font=_ui_font(10, bold=True))
            lb.update_idletasks()
            avail = self._status_text_width()
            # final2: chon ban 1 DONG vua thanh trang thai (do pixel that bang
            # font.measure - truoc day nhan tu xuong dong nen luon "vua" ->
            # thanh day cao 2 dong, day nut Ket qua ra khoi vung nhin 125%).
            # UIC: be rong THAT con lai cho chu (tru ca nut Nhật ký + Tốc độ +
            # Chế độ - truoc chi tru Nhật ký -> tuong vua 1 dong, thuc te 3
            # dong o en/fr). Khong ban nao vua 1 dong -> ban vua 2 dong, cuoi
            # cung la ve dau (truoc \" - \") - KHONG BAO GIO 3 dong.
            _cands = [("⚠ " + self._provider_notice_text(provider, text, remaining, short=k)) for k in (1, 2)]
            _head = _cands[-1].split(" - ")[0].strip()
            # TRIAGE1 (CI Windows fr 125%: chi con "⚠ Connexion à Google Traduction
            # perdue", MAT "pause de 48 secondes"): them 2 ban GON van giu so giay
            # (3 = gon, 4 = ngan nhat). Moi ban 1 DONG duoc thu truoc moi ban 2 dong
            # (thanh day khong cao them); het cho thi dung ban ngan nhat CO SO,
            # khong roi ve "dau cau" bo mat con so.
            for _k in (3, 4):
                _c = self._google_notice_compact(text, _k) if provider == "google" else None
                if _c and _c not in _cands:
                    _cands.append(_c)
            if len(_cands) > 2:
                _head = _cands[-1]
            msg = None
            if avail > 50:
                for _lim in (avail, 2 * avail - _fnt.measure("MMMMMM")):
                    msg = next((c for c in _cands if _fnt.measure(c) <= _lim), None)
                    if msg:
                        break
            msg = msg or (_head if avail > 50 else _cands[0])
            lb.configure(
                textvariable="",
                text=msg,
                foreground="#FBBF24" if dark else "#B45309",
                font=_ui_font(10, bold=True),
            )
            self._provider_notice = (provider, msg)
        except tk.TclError:
            pass

    def _status_text_width(self):
        """UIC: be rong (px) danh cho chu thanh trang thai = rong thanh duoi tru
        MOI nut ben phai (Nhật ký, o [Tốc độ][Chế độ]) va le - do bang reqwidth."""
        lb = getattr(self, "_status_label", None)
        if lb is None:
            return 0
        bottom = lb.master
        used = 0
        for w in bottom.pack_slaves():
            if w is lb:
                continue
            try:
                used += w.winfo_reqwidth() + 12
            except tk.TclError:
                pass
        return bottom.winfo_width() - used - 24

    def _clear_provider_notice(self):
        """Dot dich moi: tra thanh trang thai ve binh thuong neu dich vu da
        het bi chan (con bi chan thi giu dong bao)."""
        if not getattr(self, "_provider_notice", None):
            return
        prov = self._provider_notice[0]
        try:
            blocked = bool(self.translator.cooldown.is_blocked(prov))
        except Exception:
            blocked = False
        if blocked:
            return
        self._provider_notice = None
        try:
            self._status_label.configure(textvariable=self.status_var, foreground="", font="")
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ N3 cho Google / dich offline
    _OFFLINE_POLICIES = ("ask", "wait", "offline")

    def _online_only(self):
        """G3a (user 2026-11-25 18:20): che do "Chỉ dịch online" - khong bao gio
        dich offline, khong de nghi tai bo dich offline."""
        return bool(self.settings.get("online_only"))

    def _offline_policy(self):
        v = self.settings.get("offline_fallback_policy", "ask")
        return v if v in self._OFFLINE_POLICIES else "ask"

    def _build_offline_card(self, parent):
        """The bao N3 (an mac dinh): 1 dong chu (ly do + luc tu thu lai) +
        2 nut + o 'Nho lua chon nay'. Nam NGAY trong khung 3. Dich (khong mo
        hop thoai, khong chan cua so) - user van bam Tam dung/Dung/Google."""
        card = ttk.Frame(parent)
        # 1 HANG duy nhat (thay cho dong tien do): "Google tam khong dung duoc
        # - luc HH:MM tu thu lai:" + 2 nut + o nho. Ly do day du o thanh trang
        # thai (luon thay) + nhat ky; chu dai qua thi tu xuong dong.
        row = card
        self._offline_msg = _UserLabel(card, text="", style="Warn.TLabel")
        self._offline_msg.pack(side="left", padx=(4, 6))
        self.btn_offline_now = ttk.Button(row, text=self.t("btn_n3_offline"), command=self._choose_offline_now)
        self.btn_offline_now.pack(side="left", padx=2)
        self.btn_wait_online = ttk.Button(
            row, text=self.t("btn_n3_wait"), command=self._choose_wait_online, style="Resume.TButton"
        )
        # N5: nut "Tai bo dich offline (N MB)" + thanh tien do (an mac dinh)
        self.btn_n3_download = ttk.Button(row, text="", command=self._n3_start_download)
        self._n3_dl_bar = ttk.Progressbar(row, mode="determinate", maximum=100, length=90)
        self.btn_wait_online.pack(side="left", padx=2)
        self.btn_n3_partial = ttk.Button(row, text=self.t("btn_export_partial"),
                                         command=self._export_partial)
        self.btn_n3_partial.pack(side="left", padx=2)
        self.n3_remember_var = tk.BooleanVar(value=False)
        self.chk_n3_remember = ttk.Checkbutton(row, text=self.t("chk_n3_remember"), variable=self.n3_remember_var)
        self.chk_n3_remember.pack(side="left", padx=(6, 2))
        # N6 (realfix D): bo du phong chat luong cao M2M100 goi y KEM khi phai
        # tai bo dich (tick san, tuy chon, ghi dung luong) - dong rieng ben duoi
        # de the 1 hang khong bi day ra ngoai cua so o 125%.
        self.n3_m2m_var = tk.BooleanVar(value=True)
        self.chk_n3_m2m = ttk.Checkbutton(card, text="", variable=self.n3_m2m_var)
        # TRIAGE1 (CI Windows vi 125%: o "Nhớ lựa chọn này" bi ep con 79/157 px):
        # pack ep widget dong goi SAU CUNG khi hang chat -> cau bao (dau hang,
        # tu xuong dong duoc) nhuong cho: wraplength = phan con lai sau nut + o.
        _fit = lambda _e=None: self._schedule_fit_offline_card()  # noqa: E731
        for _w in (card, self.btn_offline_now, self.btn_wait_online, self.btn_n3_download,
                   self._n3_dl_bar, self.chk_n3_remember):
            _w.bind("<Configure>", _fit, add="+")
        return card

    def _schedule_fit_offline_card(self):
        if getattr(self, "_fit_oc_pending", False):
            return
        self._fit_oc_pending = True

        def _run():
            self._fit_oc_pending = False
            self._fit_offline_card()

        try:
            self.after_idle(_run)
        except tk.TclError:
            self._fit_oc_pending = False

    def _fit_offline_card(self):
        """Cau bao the N3 chi xuong dong khi hang KHONG du cho cho ca 2 nut + o
        nho (khong bao gio de o/nut bi cat chu)."""
        card = getattr(self, "_offline_card", None)
        msg = getattr(self, "_offline_msg", None)
        if card is None or msg is None:
            return
        try:
            cw = card.winfo_width()
            if cw < 200 or not card.winfo_manager():
                return
            import tkinter.font as _tkf

            def _padx(w):
                p = w.pack_info().get("padx", 0)
                if isinstance(p, (tuple, list)):
                    return sum(int(x) for x in p)
                return sum(int(x) for x in str(p).split())

            others = sum(
                w.winfo_reqwidth() + _padx(w)
                for w in card.pack_slaves()
                if w is not msg and str(w.pack_info().get("side")) in ("left", "right")
            )
            room = cw - others - _padx(msg) - 8
            f = _tkf.Font(font=ttk.Style().lookup("Warn.TLabel", "font") or "TkDefaultFont")
            need = f.measure(str(msg.cget("text")))
            wl = 0 if need <= room else max(120, room)
            if int(str(msg.cget("wraplength") or 0) or 0) != wl:
                msg.configure(wraplength=wl)
        except (tk.TclError, ValueError):
            pass

    def _build_pause_card(self, parent):
        """FIXE (user 2026-11-26 22:27 + 22:44): the TAM DUNG - hien NGAY khi bam
        Tam dung (va khi mo lai app con dot tam dung): 3 lua chon che do dich
        (radio, danh dau che do dang dung, moi dong co mo ta ngan) + nut \"Tiếp
        tục dịch\". Chon radio = doi che do THAT (_set_translate_mode: luu cai
        dat, dong bo nut nhanh \"Chế độ: …\" + Cai dat, giu chan mang khi o (3),
        de nghi tai bo dich offline khong chan). The THAY CHO dong tien do (nhu
        the N3) -> chi cao them 1 hang; nut Ket qua van thay o 1366x768@125%."""
        # Bo cuc 2 hang (do o 1366x768@125%, ca fr dai nhat): hang 1 = chu dam
        # + radio (1) + radio (2); hang 2 = radio (3) + nut Tiep tuc dich ben phai.
        # Cung chieu cao voi the N3; khong them hang tieu de rieng.
        card = ttk.Frame(parent)
        self._pause_card_msg = _UserLabel(card, text=self.t("pause_card_lead"), style="Heading.TLabel")
        self._pause_card_msg.grid(row=0, column=0, sticky="w", padx=(2, 10))
        # 1.6.8.3 DON (user 11:18): BO 3 lua chon che do dich trong the tam dung - chi con cau + nut Tiep tuc dich.
        self._pause_radios = {}
        self.btn_pause_card_resume = ttk.Button(card, text=self.t("btn_resume"), command=self._resume_job,
                                                style="Resume.TButton", padding=(10, 1))
        self.btn_pause_card_partial = ttk.Button(card, text=self.t("btn_export_partial"),
                                                 command=self._export_partial)
        self.btn_pause_card_partial.grid(row=0, column=2, sticky="e", padx=2, pady=(1, 0))
        # P1: sua ngay phan da dich trong luc tam dung/bi chan.
        self.btn_pause_card_edit = ttk.Button(
            card, text="Sửa đã dịch", padding=(4, 1),
            command=lambda: self.open_edit_window(initial_filter="yellow"))
        self.btn_pause_card_edit.grid(row=0, column=1, sticky="e",
                                      padx=2, pady=(1, 0))
        self.btn_pause_card_resume.grid(row=0, column=3, sticky="e", padx=2, pady=(1, 0))
        card.columnconfigure(3, weight=1)
        return card


    def _show_pause_card(self, done=None, total=None):
        card = getattr(self, "_pause_card", None)
        if card is None:
            return
        if done is None:
            done, total = self._paused_at or (0, 0)
        try:
            # khong lap chu voi thanh trang thai (da co "Đã tạm dừng — trang x/y")
            self._pause_card_msg.configure(text=self.t("pause_card_lead"))
            self._refresh_mode_badge()  # radio danh dau DUNG che do dang dung
            self.btn_pause_card_resume.configure(
                state="normal" if (self._user_pause.is_set() or self._can_resume()) else "disabled")
            # the N3 dang hien (tam dung luc dang cho Google) -> an tam, Tiep tuc thi hien lai
            oc = getattr(self, "_offline_card", None)
            if oc is not None and oc.winfo_manager():
                oc.pack_forget()
                self._pause_hid_offline_card = True
            if not card.winfo_manager():
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and _pr.winfo_manager():
                    _pr.pack_forget()
                card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass
        self._sync_resume_slot()

    def _sync_resume_slot(self):
        """UIC: nut Tiep tuc hang tren <-> khung giu cho (khong xo lech hang nut)."""
        card = getattr(self, "_pause_card", None)
        slot = getattr(self, "_resume_slot", None)
        btn = getattr(self, "btn_resume", None)
        if slot is None or btn is None:
            return
        try:
            card_on = bool(card is not None and card.winfo_manager())
            if card_on and btn.winfo_manager():
                slot.configure(width=btn.winfo_reqwidth(), height=btn.winfo_reqheight())
                slot.pack(side="left", padx=3, after=btn)
                btn.pack_forget()
            elif not card_on and slot.winfo_manager():
                btn.pack(side="left", padx=3, after=slot)
                slot.pack_forget()
        except tk.TclError:
            pass

    def _hide_pause_card(self):
        card = getattr(self, "_pause_card", None)
        try:
            if card is not None and card.winfo_manager():
                card.pack_forget()
                if getattr(self, "_pause_hid_offline_card", False) and getattr(self, "_waiting_online", None):
                    self._offline_card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)
                else:
                    _pr = getattr(self, "_progress_row", None)
                    if _pr is not None and not _pr.winfo_manager():
                        _pr.pack(fill="x", padx=8, pady=(0, 1), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass
        self._pause_hid_offline_card = False
        self._sync_resume_slot()

    def _retry_text(self, retry_at):
        try:
            _e = _ts_epoch(retry_at) if retry_at else None
            if _e and _e > time.time():
                return self.t("n3_retry_at", t=_fmt_local_hhmm(_e))
        except (TypeError, ValueError):
            pass
        return self.t("n3_retry_soon")

    def _reason_kind(self, reason):
        """Nhom ly do cho nguoi dung cuoi (khong ma ky thuat): chan tam thoi /
        mat mang / khac. Ma that (HTTP 429...) chi vao nhat ky."""
        r = str(reason or "").lower()
        if r in ("blocked", "network", "verification", "verification_timeout"):
            return {"blocked": "n3_what_blocked", "network": "n3_what_net"}.get(r, "n3_what_verify")
        if re.search(r"xác minh|xac minh|verif", r):
            return "n3_what_verify"
        if re.search(r"429|rate|limit|block|chặn|chan|captcha|sorry|unusual|quota|hạn mức", r):
            return "n3_what_blocked"
        if re.search(r"connect|network|timeout|timed out|dns|resolve|offline|mạng|kết nối|ket noi|urlopen|ssl", r):
            return "n3_what_net"
        return "n3_what_down"

    def _reason_text(self, reason):
        if not reason:
            return self.t("n3_reason_unknown")
        # 1.6.8.4 A1: ma phan loai noi bo ("blocked"/"verification"/"network")
        # KHONG bao gio hien thang cho user (loi 13/12: "(verification)").
        if str(reason).strip().lower() in ("blocked", "network", "verification",
                                           "verification_timeout"):
            return self.t(self._reason_kind(reason))
        try:
            from .warn_i18n import render as _wrender

            return _wrender(str(reason), self._lang)
        except Exception:
            return str(reason)

    def _wait_status_msg(self, reason, when):
        """1.6.8.4 A1: cau trang thai dung su that tung truong hop + trang
        dang dung (neu biet). Bi chan: noi ro khong co o xac minh de tich,
        user khong can lam gi. Co o that: noi ro can tich o dau."""
        r = str(reason or "").strip().lower()
        if r == "blocked":
            msg = self.t("status_wait_blocked", when=when)
        elif r == "verification":
            msg = self.t("status_wait_verify", when=when)
        elif r == "verification_timeout":
            msg = self.t("status_wait_verify_timeout", when=when)
        else:
            msg = self.t("status_wait_online", what=self.t(self._reason_kind(reason)), when=when)
        try:
            _d, _t = int(self.progress["value"]), int(self.progress["maximum"])
        except Exception:
            _d, _t = 0, 0
        if _t > 1 and 0 < _d <= _t:
            msg = msg + " " + self.t("n3_paused_page", done=_d, total=_t)
        return msg

    def _show_offline_decision(self, reason=None, retry_at=None, prompt=True, force_card=False):
        """translator bao online khong dung duoc va dang CHO (mac dinh). Chinh
        sach 'ask' -> hien the bao 2 lua chon; 'wait' -> chi bao dang cho;
        'offline' -> chon offline ngay (user da nho lua chon)."""
        self._waiting_online = (reason, retry_at)
        if getattr(self, "_net_down_logged", False) or getattr(self, "_net_back_recent", 0) > time.monotonic():
            # 1.6.8.3 (user 11:21: MAT MANG = 1 thong bao duy nhat; PC 2026-12-11 19:00 bat duoc dong cu
            # 'Mất kết nối mạng — tự thử lại lúc …' + 'Google tạm không dùng được (network)… Bạn muốn:' de len dong
            # 'Mất mạng — đã tạm dừng…'): mat mang da bao bang _on_net_stage -> giu dong do, khong the/khong log trung.
            f = getattr(self, "_active_file", None)
            if f in self.files:
                self.file_statuses[f] = FILE_STATUS_WAIT_ONLINE
                row = self._queue_rows.get(f)
                if row is not None:
                    self._update_queue_row(f, row)
            return
        why, when = self._reason_text(reason), self._retry_text(retry_at)
        policy = self._offline_policy()
        _oo = self._online_only()
        if _oo:
            # G3a: chi online -> KHONG BAO GIO chon offline (ke ca lua chon da nho
            # "offline"); the bao chi co "Chờ Google", hien 1 lan moi lan cho.
            policy = "wait"
            force_card = force_card or not getattr(self, "_oo_card_dismissed", False)
        if policy == "offline" and prompt and not force_card:
            self._choose_offline_now(remember=False)
            return
        _prev = getattr(self, "_last_wait_log", None)
        f = getattr(self, "_active_file", None)
        if f in self.files:
            self.file_statuses[f] = FILE_STATUS_WAIT_ONLINE
            row = self._queue_rows.get(f)
            if row is not None:
                self._update_queue_row(f, row)
        self._update_live_row()
        what = self.t(self._reason_kind(reason))
        msg = self._wait_status_msg(reason, when)
        if _prev != (reason, when):  # moi lich thu lai -> 1 dong nhat ky (khong lap)
            self._last_wait_log = (reason, when)
            self.log("ⓘ " + self.t("n3_notice", reason=why, when=when))  # ly do day du chi o nhat ky
            if self._reason_kind(reason) == "n3_what_blocked":
                # D4: dem lan bi chan trong ngay. E3: thong bao Windows ro
                # trang dang dung (1 lan moi lich thu lai moi).
                try:
                    from . import daily_stats as _ds

                    _ds.add(blocked=1)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    # 1.6.8.4 huong 3: log tu hoc nguong - luot goi + ky tu
                    # cua so 10 phut/1 gio/24 gio + nhip + trang dang dung.
                    from . import slow_pace as _sp_b
                    from . import volume_budget as _vb_b

                    _bd, _bt = int(self.progress["value"]), int(self.progress["maximum"])
                    _entry, _line = _vb_b.record_block(
                        pace_mode="slow" if _sp_b.enabled(self.settings) else "normal",
                        pages_done=_bd or None, pages_total=_bt or None)
                    self.log("ⓘ " + _line)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    self._attn_notify("error", msg, title=self.t("notify_title_blocked"))
                except Exception:  # noqa: BLE001
                    pass
        self.set_status(msg)
        self._eta_state = None  # dang cho: bo "con khoang N phut" (dong ho dung)
        try:
            self.progress_label.config(text=msg)
            _d, _t = int(self.progress["value"]), int(self.progress["maximum"])
            if _t:
                self.batch_label.config(text=self.t("progress_pages", done=_d, total=_t))
        except (tk.TclError, AttributeError, ValueError):
            pass
        card = getattr(self, "_offline_card", None)
        if card is not None and ((prompt and policy == "ask") or force_card):
            if _oo:
                self._n3_card_online_only()
                self._offline_msg.configure(text=self.t("n3_notice_online_only", what=what))
            else:
                self._offline_msg.configure(text=self.t("n3_notice_short", what=what))
            if not card.winfo_manager():
                # The bao THAY CHO dong tien do (cung noi dung: ly do + gio thu
                # lai, van o thanh trang thai) -> chi cao them 1 dong, nut Ket
                # qua van thay khong can cuon o 125%.
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and _pr.winfo_manager():
                    _pr.pack_forget()
                card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)

    def _hide_offline_card(self):
        card = getattr(self, "_offline_card", None)
        if card is not None and card.winfo_manager():
            card.pack_forget()
            _pr = getattr(self, "_progress_row", None)
            if _pr is not None and not _pr.winfo_manager():
                _pr.pack(fill="x", padx=8, pady=(0, 1), before=self._run_row2)

    def _remember_policy(self, policy):
        self.settings["offline_fallback_policy"] = policy
        try:
            config.save_settings(self.settings)
        except Exception:
            pass
        combo = getattr(self, "offline_policy_combo", None)
        if combo is not None:
            try:
                combo.set(self.t("offline_policy_" + policy))
            except tk.TclError:
                pass

    def _restore_active_row(self, key=FILE_STATUS_TRANSLATING):
        if not getattr(self, "_waiting_online", None):
            self._update_live_row()
        f = getattr(self, "_active_file", None)
        if f in self.files and self.file_statuses.get(f) == FILE_STATUS_WAIT_ONLINE:
            self.file_statuses[f] = FILE_STATUS_PAUSED if self._user_pause.is_set() else key
            row = self._queue_rows.get(f)
            if row is not None:
                self._update_queue_row(f, row)

    def _choose_offline_now(self, remember=None, _models_ok=False):
        if self._online_only():
            # G3a: "Chỉ dịch online" -> khong dich offline, khong de nghi tai.
            return "online_only"
        if remember is None:
            remember = bool(self.n3_remember_var.get())
        if not _models_ok:
            # N5: bo dich offline tai khi can - chua co thi de nghi tai NGAY
            # trong the bao (job van CHO Google, khong mat gi).
            missing = self._ms_missing_for_job()
            if missing == "unroutable":
                if getattr(self, "_offline_card", None) is not None and not self._offline_card.winfo_manager():
                    self._show_offline_decision(*(getattr(self, "_waiting_online", None) or (None, None)), force_card=True)
                msg = self.t("n3_no_offline_route")
                try:
                    self._offline_msg.configure(text="⚠ " + msg)
                except (tk.TclError, AttributeError):
                    pass
                self.set_status(msg)
                self.log("⚠ " + msg)
                self._bw_sync("unroutable")
                return "unroutable"
            if missing:
                if getattr(self, "_offline_card", None) is not None and not self._offline_card.winfo_manager():
                    self._show_offline_decision(*(getattr(self, "_waiting_online", None) or (None, None)), force_card=True)
                self._n3_offer_download(missing, remember)
                self._bw_sync("download")
                return "download"
        if remember:
            self._remember_policy("offline")
        self._hide_offline_card()
        self._waiting_online = None
        try:
            fn = getattr(self.translator, "choose_offline_now", None)
            if callable(fn):
                fn(remember=bool(remember))
        except Exception as e:  # noqa: BLE001
            self.log(self.t("log_error", e=_safe_err(e)))
        # realfix D2: thong bao "dang cho xac minh" (neu dang mo) dong lai -
        # lan cho Google vua bi cat ngang, viec dich chuyen offline ngay.
        self._bw_sync("offline")
        self._restore_active_row()
        msg = self.t("n3_chose_offline")
        self.set_status(msg)
        self.log(msg)
        return "offline"

    def _choose_wait_online(self):
        self._oo_card_dismissed = self._online_only()  # G3a: khong hien lai lan cho nay
        self._n3_dl_active = False  # dang tai bo dich (N5) -> tai xong KHONG tu chuyen offline
        self._n3_reset_card()
        self._bw_sync("wait")
        _rem = bool(self.n3_remember_var.get())
        if _rem:
            self._remember_policy("wait")
        self._hide_offline_card()
        try:
            fn = getattr(self.translator, "choose_wait_online", None)
            if callable(fn):
                fn(remember=_rem)
        except Exception as e:  # noqa: BLE001
            self.log(self.t("log_error", e=_safe_err(e)))
        reason, retry_at = getattr(self, "_waiting_online", None) or (None, None)
        msg = self._wait_status_msg(reason, self._retry_text(retry_at))
        self.set_status(msg)
        self.log(self.t("n3_chose_wait"))

    def _on_online_back(self):
        self._oo_card_dismissed = False
        self._n3_dl_active = False
        self._n3_reset_card()
        was_waiting = bool(getattr(self, "_waiting_online", None))
        self._waiting_online = None
        self._hide_offline_card()
        self._restore_active_row()
        if was_waiting and getattr(self, "_net_back_recent", 0) <= time.monotonic():
            msg = self.t("n3_online_back")
            self.set_status(msg)
            self.log("✓ " + msg)
        # Khong co viec nao dang chay (dich / xuat PDF giu bo cuc / nang cap)
        # ma con doan dich offline -> tu dich lai online NGAY (Google vua dung
        # duoc). G3a BLOCKER-2: dang co viec chay (Google co lai GIUA dot - ca
        # khi user da chon "Dịch offline ngay") -> hen nang cap ngay SAU khi
        # viec do ket thuc (khong chen vao dot dang chay).
        try:
            n = _upgrade_count(self.translator.pending_offline_upgrades())
        except Exception:
            n = 0
        if n:
            if self._gui_busy():
                self._upgrade_after_job = True
            else:
                self._start_pending_upgrade()
        # FIXC (G2 muc 6): trang ANH con doan offline/that bai khong vao kho
        # PendingUpgrades (kho chi ghi FILE) -> tu dich lai online ngay.
        # Dang ban -> hen sau khi dot xong (tick sau dot se goi lai).
        if not self._gui_busy():
            self._start_image_upgrade()

    def _n3_offline_paras(self):
        """MINORFIX-C A5(1): so doan dich offline DU PHONG (che do (2)) con trong bang
        trang - khong tinh doan dich o che do (3) (khong bao gio tu nang cap)."""
        n = 0
        for p in getattr(self, "pages", None) or []:
            if p.get("offline_only_mode"):
                continue
            try:
                n += int(p.get("offline") or 0)
            except (TypeError, ValueError):
                pass
        return n

    def _tick_upgrade_finish(self):
        """MINORFIX-C A5(1): dot nang cap (tick 'offline_job') vua xong -> so doan da len
        ban Google = truoc - sau. Kho con viec -> gop vao lan bao cua kho (lay so lon hon,
        1 thong bao); kho het viec -> bao ngay 1 lan."""
        before = getattr(self, "_tick_upgrade_before", None)
        self._tick_upgrade_before = None
        if before is None:
            return
        n = max(0, int(before) - self._n3_offline_paras())
        if not n:
            return
        try:
            left = _upgrade_count(self.translator.pending_offline_upgrades())
        except Exception:
            left = 0
        # 1.6.8.2 D7 (Q3 "2 thong bao 4 + 1"): trang ANH con doan offline/that bai (doan dau vuong cooldown)
        # -> sau dot nay app tu dich lai trang anh (_pending_upgrade_tick -> _start_image_upgrade), dot do
        # dat lai _upgrade_reported va bao lan 2. Con trang anh cho -> GOP vao lan bao cua dot anh (1 lan,
        # tong so). Dot bi dung (Dung) -> khong co dot anh tiep -> bao ngay.
        try:
            _img_left = bool(self._image_upgrade_pages()) and not self.job_stop.is_set()
        except Exception:  # noqa: BLE001
            _img_left = False
        if left or _img_left:
            self._tick_upgraded = n  # _on_pending_upgrade_done gop va bao 1 lan
        else:
            self._on_offline_upgraded(n)

    def _flush_tick_upgraded(self):
        """1.6.8.2 D7: so doan dot nang cap da giu lai cho dot anh ma dot anh khong chay -> bao 1 lan."""
        n = int(getattr(self, "_tick_upgraded", 0) or 0)
        if n and not getattr(self, "_upgrade_pending_sources", None):
            self._tick_upgraded = 0
            self._upgrade_reported = False
            self._on_offline_upgraded(n)

    def _on_offline_upgraded(self, n):
        """Bao 1 LAN moi dot nang cap: 'Da nang cap N doan dich offline...'.
        n: so doan (int) / danh sach doan da nang cap (list) / dict."""
        n = _upgrade_count(n)
        if n <= 0 or getattr(self, "_upgrade_reported", False):
            return
        self._upgrade_reported = True
        msg = self.t("n3_upgraded", n=n)
        self.set_status(msg)
        self.log("✓ " + msg)

    # ------------------------------------------------------------------ G3a BLOCKER-2 (N3)
    # Tu nang cap doan dich offline len ban Google KHONG can user bam gi:
    #   - luc mo app (con viec tu lan truoc) va luc ket thuc moi viec (dot
    #     dich / xuat PDF giu bo cuc): 1 lan thu Google nhe o luong nen ->
    #     dung duoc thi dich lai + thay file nguyen tu, bao 1 lan;
    #   - Google con bi chan (cooldown 429 / cho xac minh) -> hen lai dung luc
    #     het chan (khong goi vo ich); loi mang -> gian cach tang dan (toi 1 gio).
    def _gui_busy(self):
        """Dang co viec dung translator: dot dich, xuat PDF giu bo cuc, nang cap."""
        th = getattr(self, "job_thread", None)
        if th is not None and th.is_alive():
            return True
        lt = getattr(self, "_layout_thread", None)
        if lt is not None and lt.is_alive():
            return True
        ut = getattr(self.translator, "_upgrade_thread", None)
        return bool(ut is not None and ut.is_alive())

    def _schedule_pending_upgrade(self, delay=0.0):
        if getattr(self, "_destroying", False) or getattr(self, "_stop_upgrades", False):
            return  # 1.6.8.3 K2: da Dung han -> khong hen nang cap trong phien nay (lan mo app sau van nang cap)
        aid = getattr(self, "_pending_upgrade_after_id", None)
        if aid is not None:
            try:
                self.after_cancel(aid)
            except Exception:
                pass
        try:
            ms = max(0, int(float(delay) * 1000))
        except (TypeError, ValueError):
            ms = 0
        self._pending_upgrade_due = time.time() + ms / 1000.0  # bao cao/test
        self._pending_upgrade_after_id = self.after(ms, self._pending_upgrade_tick)

    def _pending_upgrade_tick(self):
        self._pending_upgrade_after_id = None
        # FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa -> chua biet user
        # chon che do gi -> KHONG tu nang cap len Google (doi mo khoa roi hen lai).
        if (
            getattr(self, "_destroying", False)
            or self.settings.get("offline_only")
            or self.settings.get("_settings_unreadable")
        ):
            if not getattr(self, "_destroying", False):
                self._flush_tick_upgraded()  # 1.6.8.2 D7: so da giu cho dot anh khong bi mat
            return
        try:
            n = _upgrade_count(self.translator.pending_offline_upgrades())
        except Exception:
            n = 0
        if not n:
            self._upgrade_after_job = False
            # FIXC (G2 muc 6): het viec trong kho nhung van co the con trang
            # ANH cho dich lai (trang anh khong vao kho).
            if not self._start_image_upgrade() and not self._gui_busy():
                self._flush_tick_upgraded()  # 1.6.8.2 D7: khong co dot anh -> bao so da giu
            return
        if self._gui_busy():
            # Dang dich / dang xuat: viec ket thuc se goi lai (va hen du phong).
            self._schedule_pending_upgrade(60)
            return
        try:
            wait = float(self.translator.online_policy.upgrade_wait())
        except Exception:
            wait = 0.0
        if wait > 0 and not getattr(self, "_upgrade_after_job", False):
            # Google con bi chan: hen dung luc het chan (ton trong cooldown).
            self._schedule_pending_upgrade(wait)
            return
        self._upgrade_after_job = False
        self._start_pending_upgrade()
        # FIXC (G2 muc 6): cung luc do, dich lai cac trang ANH con doan cho.
        self._start_image_upgrade()

    def _start_pending_upgrade(self):
        if getattr(self, "_stop_upgrades", False):
            return False  # 1.6.8.3 K2
        fn = getattr(self.translator, "upgrade_offline_blocks", None)
        if not callable(fn):
            return False
        _q = self.job_queue
        # 1 dot nang cap = 1 lan bao: backend goi CA on_done(...) LAN
        # on_offline_upgraded(n, notice) cho cung 1 dot.
        self._upgrade_reported = False
        # FIXC (G2 muc 6): dang ky nguon "store" truoc khi chay - de bao GOP
        # 1 lan voi nang cap trang anh ("image") neu ca 2 chay song song.
        _srcs = getattr(self, "_upgrade_pending_sources", None)
        if _srcs is None:
            _srcs = self._upgrade_pending_sources = set()
        _srcs.add("store")
        # FIX-UPG2 §23: chup danh sach nguon trong kho TRUOC luot -> luot xong biet nguon nao da nang cap xong
        try:
            self._store_upg_srcs = {_ncpath(j.get("src")) for j in (self.translator.pending_offline_upgrades() or [])}
        except Exception:  # noqa: BLE001
            self._store_upg_srcs = set()
        try:
            r = fn(lambda k=0, *a: _q.put(("pending_upgrade_done", k)))
        except Exception as e:  # noqa: BLE001
            _srcs.discard("store")
            self.log(self.t("log_error", e=_safe_err(e)))
            return False
        if r != "started":
            _srcs.discard("store")
        return r == "started"

    # ------------------------------------------------------------------ FIXC (G2 muc 6)
    # Trang ANH con doan dich offline / that bai: khong vao kho
    # PendingUpgrades (kho chi ghi FILE) nen phai tu dich lai rieng khi
    # Google ve. Trang Office trong bang trang chi la bao cao (noi dung that
    # nam trong file .docx/.xlsx/.pptx) -> file Office duoc nang cap qua kho
    # (upgrade_job dich lai ca file), o day chi dich lai trang ANH.
    _IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")

    def _image_upgrade_pages(self):
        """Trang anh con doan offline/that bai, DUOC phep tu dich lai online."""
        if _translate_mode_of(self) in ("offline_only", "unknown"):
            return []
        out = []
        for p in self.pages:
            if p.get("offline_only_mode"):
                continue  # NEW-MAJOR-1 / FIXM: khoi dich offline o che do (3) giu nguyen, khong tu nang cap
            if not (p.get("offline") or p.get("failed_paras")):
                continue
            if p.get("source") in (getattr(self, "_skip_files", None) or set()):
                continue  # 1.6.8.3 K3: file da bo khoi danh sach -> khong tu nang cap
            if (p.get("source") or "").lower().endswith(self._IMAGE_EXTS):
                out.append(p)
        return out

    def _start_image_upgrade(self):
        if getattr(self, "_stop_upgrades", False):
            return False  # 1.6.8.3 K2
        pages = self._image_upgrade_pages()
        if not pages:
            return False
        if self._gui_busy():
            return False  # dot xong tick se goi lai
        _th = getattr(self, "_image_upgrade_thread", None)
        if _th is not None and _th.is_alive():
            return False
        _srcs = getattr(self, "_upgrade_pending_sources", None)
        if _srcs is None:
            _srcs = self._upgrade_pending_sources = set()
        _srcs.add("image")
        # 1 dot nang cap = 1 lan bao (xem _start_pending_upgrade): reset o day
        # de dot CHI co trang anh (khong co viec kho) van bao duoc.
        self._upgrade_reported = False
        # _current_options doc combo Tk -> CHI goi o luong GUI, truyen vao luong nen.
        _opts = self._current_options()
        _th = threading.Thread(target=self._image_upgrade_run, args=(pages, _opts),
                              daemon=True, name="sachdich-image-upgrade")
        self._image_upgrade_thread = _th
        _th.start()
        return True

    def _image_upgrade_run(self, pages, opts):
        n = 0
        try:
            for p in pages:
                before = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
                if before <= 0:
                    continue
                _old_trans = p.get("trans")
                _old_off = p.get("offline")
                _old_fail = p.get("failed_paras")
                try:
                    self._translate_page_data(p, opts)
                except Exception:
                    pass
                if not (p.get("trans") or "").strip():
                    # Dich lai loi giua chung (mang rot lai...): GIU BAN CU,
                    # khong dem la da nang cap, khong de trang mat ban dich.
                    p["trans"] = _old_trans
                    if _old_off:
                        p["offline"] = _old_off
                    if _old_fail:
                        p["failed_paras"] = _old_fail
                    p["translate_error"] = True
                    continue
                after = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
                # MINORFIX-C A5(3): doan DAU cua trang thuong vuong luot do Google (cooldown /
                # khoang nghi vua het) -> giu offline trong khi cac doan sau da len Google;
                # truoc day doan do duoc nang cap o 1 dot KHAC khong bao -> thong bao ghi
                # "3" khi 4 doan len Google. Co tien trien ma con doan -> dich lai trang ngay
                # (toi 2 lan nua; TM giu doan da xong, khong gui lai) -> 1 thong bao, dung so.
                _round = 0
                while 0 < after < before and _round < 2:
                    _round += 1
                    _prev = after
                    _keep = (p.get("trans"), p.get("offline"), p.get("failed_paras"))
                    try:
                        self._translate_page_data(p, opts)
                    except Exception:
                        pass
                    if not (p.get("trans") or "").strip():
                        p["trans"], _o, _f = _keep
                        if _o:
                            p["offline"] = _o
                        if _f:
                            p["failed_paras"] = _f
                        break
                    after = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
                    if after >= _prev:
                        break
                n += max(0, before - after)
                self.job_queue.put(("page", None))
        finally:
            self.job_queue.put(("pending_upgrade_done", ("image", n)))

    def _on_pending_upgrade_done(self, n):
        # FIXC (G2 muc 6): bao GOP 1 lan - nang cap kho ("store") va nang cap
        # trang anh ("image") co the chay song song; doi ca 2 nguon bao xong
        # moi bao tong 1 lan (tranh bao 2 lan / bao thieu so doan).
        if isinstance(n, tuple):
            _src, _n = n
        else:
            _src, _n = "store", n
        _n = _upgrade_count(_n)
        _srcs = getattr(self, "_upgrade_pending_sources", None)
        if _srcs is None:
            _srcs = self._upgrade_pending_sources = set()
        # 1.6.8.2 D7: dem rieng kho ("store") va trang anh ("image"). Dot tick va kho dem CUNG cac doan
        # (lay so lon hon); doan trang anh dich lai sau dot tick la doan KHAC (cong them).
        if _src == "image":
            self._upgrade_pending_img = getattr(self, "_upgrade_pending_img", 0) + _n
        else:
            self._upgrade_pending_total = getattr(self, "_upgrade_pending_total", 0) + _n
        _srcs.discard(_src)
        if _srcs:
            return  # doi nguon con lai bao xong moi bao 1 lan
        _store_n = getattr(self, "_upgrade_pending_total", 0)
        _img_n = getattr(self, "_upgrade_pending_img", 0)
        self._upgrade_pending_total = 0
        self._upgrade_pending_img = 0
        # MINORFIX-C A5(1): so doan dot nang cap (tick) vua dua len Google - lay so LON hon
        # (cung cac doan do: kho dem lai khi xuat lai file PDF; file Office kho tra 0).
        _tick_n = int(getattr(self, "_tick_upgraded", 0) or 0)
        self._tick_upgraded = 0
        _total = max(_store_n, _tick_n) + _img_n
        self._on_offline_upgraded(_total)
        try:
            left = _upgrade_count(self.translator.pending_offline_upgrades())
        except Exception:
            left = 0
        try:  # FIX-UPG2 §23: kho vua lam xong file -> huy hen 'offline_job' cu, chi cap nhat bang trang (khong chay lai dot)
            self._after_store_upgrade()
        except Exception:  # noqa: BLE001
            pass
        if not left:
            self._pending_upgrade_attempts = 0
            return
        # Con viec (Google chua dung duoc / file dang mo...): thu lai sau, gian
        # cach tang dan 2-4-8... phut, toi da 1 gio; co tien trien -> lam lai tu dau.
        k = 0 if _total else getattr(self, "_pending_upgrade_attempts", 0) + 1
        self._pending_upgrade_attempts = k
        self._schedule_pending_upgrade(min(3600, 60 * (2 ** min(k + 1, 6))))

    # ------------------------------------------------------------------ FIX-UPG2 §23 (ALL-11 2026-12-10)
    # PC c5r 09:02: kho (PendingUpgrades) da nang cap + thay MOI file, bao "Da nang cap 75" -> 25 s sau hen
    # 'offline_job' cu (dat cuoi pha 1, khong ai huy) chay ca dot _start_job(resume=True): OCR dung lai, gui lai
    # ~44 doan Google, khong ghi file nao, ket "Chua xong hoan toan" + bao "Da nang cap" lan 2. Dung la: nguon nao
    # kho da lam xong -> huy hen do, chi cap nhat BANG TRANG (khong OCR, khong ghi file, khong tom tat, khong bao lai).
    _OFFICE_EXTS = (".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt")

    def _upgrade_left_pages(self):
        """Trang trong bang trang con doan offline / that bai DUOC tu nang cap (khong tinh che do (3))."""
        m3 = _mode3_sources(self.pages)
        return [p for p in (self.pages or [])
                if (p.get("offline") or p.get("failed_paras")) and not p.get("offline_only_mode")
                and p.get("source") not in m3]

    def _after_store_upgrade(self):
        snap = getattr(self, "_store_upg_srcs", None)
        self._store_upg_srcs = None
        if snap is None:
            return  # bao nay khong phai cua 1 luot kho (vd chi trang anh)
        if getattr(self, "_auto_resume_action", None) != "offline_job" or self.settings.get("offline_only"):
            return
        try:
            still = {_ncpath(j.get("src")) for j in (self.translator.pending_offline_upgrades() or [])}
        except Exception:  # noqa: BLE001
            return  # khong biet kho con gi -> giu cach cu (hen van chay)
        done = set(snap) - still
        pages = self._upgrade_left_pages()
        if any(_ncpath(p.get("source")) not in done for p in pages):
            return  # con nguon kho CHUA lam xong / khong co trong kho -> giu hen cu (dot GUI van can)
        self._cancel_auto_resume()
        if pages:
            self._table_refresh_try(pages, 0)

    def _table_refresh_try(self, pages, k):
        if getattr(self, "_destroying", False):
            return
        th = getattr(self, "job_thread", None)
        if th is not None and th.is_alive():
            return  # user vua bam Dich: dot moi lam bang trang moi -> bo
        _ith = getattr(self, "_image_upgrade_thread", None)
        if self._gui_busy() or (_ith is not None and _ith.is_alive()):
            if k < 120:  # luong kho goi on_done TRUOC khi ket thuc -> cho no thoat (toi da 2 phut)
                self.after(1000, lambda: self._table_refresh_try(pages, k + 1))
            return
        pages = [p for p in pages if any(p is q for q in (self.pages or []))]
        if not pages:
            return
        _opts = self._current_options()
        _reps = dict(getattr(self.translator, "last_upgrade_reports", None) or {})
        _th = threading.Thread(target=self._table_refresh_run, args=(pages, _opts, _reps),
                               daemon=True, name="sachdich-table-refresh")
        self._image_upgrade_thread = _th  # chan dot nang cap trang anh song song
        _th.start()

    def _strip_translate_warnings(self, page, src, dst):
        """Bo canh bao cua BUOC DICH cu (offline / loi dich / lech so doan / ky hieu / goi y QA tinh tren ban
        cu) - giu canh bao OCR. Dich lai se them canh bao moi dung ban moi."""
        from collections import Counter

        ws = list(page.get("warnings") or [])
        n_off = page.get("offline")
        kill = set()
        if n_off:
            for key in ("warn_offline_block", "warn_mode3_offline_block", "warn_offline_block_manual"):
                try:
                    kill.add(self.t(key, n=n_off))
                except Exception:  # noqa: BLE001
                    pass
        if page.get("needs_review"):
            try:
                kill.add(self.t("warn_symbol_review", n=page.get("needs_review")))
            except Exception:  # noqa: BLE001
                pass
        pref = []
        if page.get("failed_paras"):
            try:
                pref.append(self.t("warn_partial_failed", n=page.get("failed_paras"), e="").rsplit(" - ", 1)[0])
            except Exception:  # noqa: BLE001
                pass
        try:
            _pm = self.t("warn_para_mismatch", a="\x00", b="\x00").split("\x00", 1)[0]
            if len(_pm) >= 4:
                pref.append(_pm)
        except Exception:  # noqa: BLE001
            pass
        qa = Counter()
        try:
            o_p = [x for x in re.split(r"\n\s*\n", page.get("orig") or "") if x.strip()]
            t_p = [x for x in re.split(r"\n\s*\n", page.get("trans") or "") if x.strip()]
            for o, t_ in zip(o_p, t_p):
                qa.update(check_paragraph(o, t_, src, dst))
        except Exception:  # noqa: BLE001
            qa = Counter()
        out = []
        for w in ws:
            if w in kill or any(p_ and isinstance(w, str) and w.startswith(p_) for p_ in pref):
                continue
            if qa.get(w, 0) > 0:
                qa[w] -= 1
                continue
            out.append(w)
        page["warnings"] = out

    def _table_refresh_office(self, p, reps):
        it = reps.get(_ncpath(p.get("source")))
        if not it:
            return 0
        dst, rep = it
        if pending_blocks_of(rep) > 0:
            return 0
        before = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
        p["trans"] = self._office_report_text(rep) + "\n" + self.t("page_office_saved", path=dst)
        p["office_src_chars"] = int(rep.get("src_chars") or 0)
        p["office_ok_chars"] = int(rep.get("ok_chars") or 0)
        p["failed_paras"] = int(rep.get("failed_blocks") or 0)
        p["failure_reasons"] = dict(rep.get("failure_reasons") or {})
        p["offline_missing"] = bool(rep.get("offline_missing"))
        p["warnings"] = list(rep.get("warnings") or [])
        p["offline"] = 0
        p.pop("translate_error", None)
        return before

    def _table_refresh_run(self, pages, opts, reps):
        n = 0
        touched = set()
        try:
            for p in pages:
                try:
                    if p.get("office") or str(p.get("source") or "").lower().endswith(self._OFFICE_EXTS):
                        k = self._table_refresh_office(p, reps)
                        if k:
                            n += k
                            touched.add(p.get("source"))
                        continue
                    if not (p.get("orig") or "").strip():
                        continue
                    before = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
                    _keep = {k_: (list(v) if isinstance(v, list) else v) for k_, v in p.items()}
                    self._strip_translate_warnings(p, opts.get("src_lang"), opts.get("dst_lang"))
                    try:
                        self._translate_page_data(p, opts)
                    except Exception:  # noqa: BLE001
                        pass
                    if not (p.get("trans") or "").strip():
                        p.clear()
                        p.update(_keep)  # loi giua chung: GIU nguyen ban cu + co cu (khong mat ban dich)
                        continue
                    after = int(p.get("offline") or 0) + int(p.get("failed_paras") or 0)
                    n += max(0, before - after)
                    touched.add(p.get("source"))
                    self.job_queue.put(("page", None))
                except Exception:  # noqa: BLE001
                    continue
        finally:
            self.job_queue.put(("table_refresh_done", (n, sorted(str(s) for s in touched if s))))

    def _on_table_refresh_done(self, payload):
        try:
            n, srcs = payload
        except (TypeError, ValueError):
            n, srcs = 0, []
        for s in srcs:
            try:
                self._set_file_status(s, self._file_status_for(s))
            except Exception:  # noqa: BLE001
                pass
        try:
            self._refresh_tree()
        except Exception:  # noqa: BLE001
            pass
        try:
            from .error_codes import log_event

            log_event("INFO", "E-NET-03", "Bảng trang đã cập nhật bản Google sau nâng cấp (không chạy lại đợt)",
                      {"paras": n, "files": len(srcs)})
        except Exception:  # noqa: BLE001
            pass

    def _on_upgrade_skipped(self, notice):
        """MAJOR-3: file ket qua user da sua -> khong ghi de, bao 1 cau."""
        try:
            from .warn_i18n import for_user

            msg = for_user(notice, getattr(self, "_lang", "vi"))
        except Exception:
            msg = notice
        self.set_status(msg)
        self.log("ⓘ " + msg)

    def _user_warn(self, w):
        """Canh bao trang -> cau cho nguoi dung (ngon ngu giao dien, khong ma
        loi / ma doan noi bo). Ban day du van trong bao cao JSON + file log."""
        try:
            from .warn_i18n import for_user

            return _user_visible(for_user(w, getattr(self, "_lang", "vi")))
        except Exception:
            return _user_visible(w)

    def _user_report_text(self, text):
        """Bao cao (nhieu dong) cho nguoi dung: dong canh bao '  - ...' dich
        theo ngon ngu giao dien; moi dong bo ma loi / ma doan noi bo."""
        try:
            from .warn_i18n import for_user, strip_tech
        except Exception:
            return text
        lang = getattr(self, "_lang", "vi")
        out = []
        for line in str(text or "").split("\n"):
            # B5: ma kiem chung sau xuat "[E-LOST-BLOCK] " (khong co so -> strip_tech
            # khong bat) chi de cho bao cao ky thuat, khong hien cho nguoi dung.
            line = _AUDIT_CODE_RE.sub("", line)
            if line.startswith("  - "):
                line = "  - " + for_user(line[4:], lang)
            out.append(strip_tech(line))
        return "\n".join(out)

    def _hook_offline(self):
        """Bao trang thai dich offline ve GUI qua job_queue (an toan luong):
        luc tu chuyen sang offline + tien do tai goi ngon ngu lan dau."""
        # FIXH-P (G3g G-3): goi tren LUONG dich -> che do hien tai cho biet doan nay
        # dich offline vi che do (3) hay vi Google loi (dang o (3): khong hua Google).
        self.translator.on_offline = lambda: self.job_queue.put(
            ("offline_active", "mode3" if _translate_mode_of(self) == "offline_only" else None))
        # Thong bao dich vu (Google mat ket noi...): translator goi trong LUONG DICH ->
        # day qua job_queue (an toan luong), GUI hien NGAY (dong cam o the
        # Dich + log + thanh trang thai), khong cho het dot dich.
        _tr = self.translator

        def _notice(provider, text, _tr=_tr):
            try:
                rem = float(_tr.cooldown.remaining(provider))
            except Exception:
                rem = None
            self.job_queue.put(("provider_notice", (provider, text, rem)))

        self.translator.on_provider_notice = _notice
        # N3 (user 22:00) - giao dien voi translator (backend), moi ham goi tu
        # LUONG DICH nen day qua job_queue:
        #   on_offline_decision(reason, retry_at)  Google/online khong dung duoc,
        #       translator dang CHO (mac dinh) - hoi user co dich offline ngay?
        #   on_online_back()                       online dung lai -> dich tiep
        #   on_offline_upgraded(n)                 da dich lai n doan offline
        # GUI goi lai: choose_offline_now(), choose_wait_online(),
        #   pending_offline_upgrades(), upgrade_offline_blocks(on_done).
        try:
            _tr.on_offline_decision = lambda reason=None, retry_at=None: self.job_queue.put(
                ("offline_decision", (reason, retry_at))
            )
            _tr.on_online_back = lambda *a: self.job_queue.put(("online_back", None))

            # API that cua backend (app/online_policy.py): on_online_status(info)
            # state "waiting" (moi lan doi lich thu lai) / "resumed" (Google co lai).
            # (job_queue doc LUC GOI - _hook_offline chay trong __init__ truoc khi
            # job_queue duoc tao; doc som -> AttributeError bi nuot = mat hook.)
            def _status(info):
                _q = self.job_queue
                st = (info or {}).get("state")
                if st == "waiting":
                    _q.put(("online_wait", ((info or {}).get("reason"), (info or {}).get("retry_at"))))
                elif st == "resumed":
                    _q.put(("online_back", None))

            _tr.on_online_status = _status
            from . import ocr_lens as _olw  # 1.6.8: cho Google Lens (che do OCR Chi Lens)

            _olw.set_wait_hooks(should_stop=self._translator_should_stop,
                                on_wait=lambda info=None: self.job_queue.put(("lens_wait", info)),
                                on_ok=lambda info=None: self.job_queue.put(("lens_back", info)))
            _tr.on_offline_upgraded = lambda n=0, *a: self.job_queue.put(("offline_upgraded", n))
            _tr.on_offline_upgrade_skipped = lambda notice="": self.job_queue.put(("upgrade_skipped", notice))
            # OCRV: ngung tu thu 1 file sau MAX_STALLS luot khong tien trien -> 1 cau.
            _tr.on_offline_upgrade_gave_up = lambda notice="": self.job_queue.put(("upgrade_skipped", notice))
        except Exception:
            pass
        try:
            _omt = _mod_if_loaded("offline_mt")  # 1.6.8.3 (user 11:21): khong nap bo dich offline chi de gan hook
            if _omt is None:
                raise ImportError("offline_mt not loaded")
            _omt.progress_hook = lambda pair, got, total: self.job_queue.put(
                ("offline_dl", (pair, got, total))
            )
        except Exception:
            pass

    # ------------------------------------------------------------------ N5 bo dich offline (tai khi can)
    # User 23:07: bo dich offline KHONG con kem san - tai theo cap ngon ngu.
    # Giao dien voi backend (app/model_store.py, worker dong goi):
    #   list_pairs() -> [{pair, src, dst, size_bytes, status}]  status: missing |
    #                   installed | broken (| downloading)
    #   download(pair, on_progress(got, total), cancel: threading.Event)  CHAN,
    #                   GUI goi o luong nen; raise khi loi; tra ve khi xong/huy
    #   delete(pair)
    #   ensure_model_for(src, dst) -> list cap CON THIEU de dich src->dst
    #                   (rong = san sang). KHONG tai.
    # Chua co module -> muc "Dich offline" bao ro, khong loi.
    _MS_OVERRIDE = None  # test gan backend gia
    _MIGRATION_STARTED = False  # migrate_legacy chi 1 lan moi tien trinh

    def _start_model_migration(self):
        """N5: luc khoi dong, CHEP mo hinh offline dong goi trong ban cu sang
        thu muc du lieu (model_store.migrate_legacy - khong xoa nguon). Chay o
        luong nen (chep co the mat vai giay), 1 lan moi tien trinh; ket qua vao
        nhat ky. Loi khong bao gio chan phan mem."""
        if App._MIGRATION_STARTED:
            return
        if not offline_fallback_on(self.settings):
            return  # 1.6.8.3 (user 11:21): cong tac du phong TAT -> khong nap model_store/offline_mt luc khoi dong
        # Ban cu chi ton tai o ban DONG GOI (.exe: _internal/offline_models, .old
        # sau cap nhat). Chay tu ma nguon (dev/test) "ban cu" lai la thu muc
        # offline_models cua repo -> chep hang tram MB vao thu muc nguoi dung
        # moi lan chay test: bo qua (tru khi test gan backend gia).
        if not (getattr(sys, "frozen", False) or self._MS_OVERRIDE is not None
                or os.environ.get("SACHDICH_MIGRATE_MODELS") == "1"):
            return
        App._MIGRATION_STARTED = True
        ms = self._model_store()
        fn = getattr(ms, "migrate_legacy", None) if ms is not None else None
        if not callable(fn):
            return
        q = self.job_queue

        def _work():
            try:
                for line in fn() or []:
                    # "id: nguon -> dich" / "id: lỗi chép ..." -> cau thuong, khong duong dan
                    pid, _, rest = str(line).partition(":")
                    key = "log_ms_migrate_failed" if "lỗi" in rest else "log_ms_migrated"
                    q.put(("log", "ⓘ " + self.t(key, name=pid.strip())))
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=_work, name="sachdich-model-migrate", daemon=True).start()

    def _model_store(self):
        if self._MS_OVERRIDE is not None:
            return self._MS_OVERRIDE
        try:
            from . import model_store as _ms  # noqa: F401

            return _ms
        except Exception:
            return None

    @staticmethod
    def _ms_norm(item):
        """Chuan hoa 1 muc tu list_pairs()/ensure_model_for() (dict hoac chuoi)."""
        if isinstance(item, str):
            item = {"pair": item}
        d = dict(item or {})
        pair = str(d.get("id") or d.get("pair") or f"{d.get('src', '?')}_{d.get('dst', '?')}")
        src, _, dst = pair.replace("→", "_").replace("-", "_").partition("_")
        size = d.get("size_bytes")
        if size is None and d.get("size_mb") is not None:
            size = float(d["size_mb"]) * 1024 * 1024
        st = str(d.get("status") or ("installed" if d.get("installed") else "missing")).lower()
        if st not in ("missing", "installed", "broken", "downloading"):
            st = "broken" if st in ("corrupt", "damaged", "invalid", "error") else "missing"
        return {"pair": pair, "src": d.get("src") or src, "dst": d.get("dst") or dst,
                "size": int(size) if size else 0, "status": st, "kind": d.get("kind"),
                "label": d.get("name"),
                # model_store: % dang tai (ca khi tai o cua so khac) + phan da tai
                # do (tai tiep, khong tai lai tu dau)
                "pct": d.get("pct"), "resumable": int(d.get("resumable_bytes") or 0)}

    def _ms_name(self, it, short=False):
        """Ten 1 goi: cap ngon ngu (+ ten bo dich khi co nhieu goi cung cap,
        vd VinAI / Argos). Goi da ngon ngu (src '*') -> ten goi."""
        if it.get("src") in ("*", None, "") or it.get("dst") in ("*", None, ""):
            return str(it.get("label") or it["pair"])
        base = f"{self._lang_label(it['src'])} → {self._lang_label(it['dst'])}"
        if short:  # the N3 / thanh trang thai: chi cap ngon ngu (1 dong o 125%)
            return base
        lab = str(it.get("label") or "")
        short = lab.split(" ")[0] if lab else ""
        return f"{base} ({short})" if short and it.get("kind") else base

    def _lang_label(self, code):
        """Ten ngon ngu (ten goc cua chinh ngon ngu do, nhu o chon ngon ngu;
        bo phan chu thich trong ngoac de khong lan chu Viet o giao dien en/fr)."""
        try:
            code = code if code in LANGS else {"zh": "zh-CN", "zt": "zh-TW", "he": "iw", "nb": "no", "tl": "fil"}.get(code, code)
            nm = LANGS[code]["name"]
            return re.sub(r"\s*\([^)]*\)", "", nm).strip() or code
        except Exception:
            return str(code)

    @staticmethod
    def _pct(got, tot):
        """% tai (lam tron, 0..100; chi 100 khi xong that)."""
        if not tot:
            return 0
        v = int(round(got * 100.0 / tot))
        return 99 if v >= 100 and got < tot else max(0, min(100, v))

    @staticmethod
    def _ms_mb(size):
        return f"{max(1, round(size / (1024 * 1024)))} MB" if size else "?"

    def _ms_error_text(self, err, name):
        """Loi tai -> cau de hieu (khong ma ky thuat); ban ky thuat vao nhat ky.
        Backend that (app/model_store.py) gan i18n_key cho moi loi."""
        ik = str(getattr(err, "i18n_key", "") or "")
        # model_store gan i18n_key: model_dl_no_network / _integrity / _not_pinned
        # / _disk_space / _busy / _failed, model_unknown -> chuoi cung ten.
        if ik and ik in i18n.STRINGS.get(getattr(self, "_lang", "vi"), {}):
            return self.t(ik, name=name)
        r = str(err or "").lower()
        if re.search(r"no space|disk|errno 28|đầy|het cho|hết chỗ", r):
            key = "model_dl_disk_space"
        elif re.search(r"connect|network|timeout|timed out|dns|resolve|getaddrinfo|unreachable|urlopen|ssl|mạng|offline|11001|10060", r):
            key = "model_dl_no_network"
        else:
            key = "model_dl_failed"
        return self.t(key, name=name)

    def _ms_pairs(self):
        ms = self._model_store()
        if ms is None or not callable(getattr(ms, "list_pairs", None)):
            return None
        try:
            out = [self._ms_norm(x) for x in (ms.list_pairs() or [])]
        except Exception as e:  # noqa: BLE001
            self.log("ⓘ model_store.list_pairs: " + _safe_err(e))
            return None
        dl = getattr(self, "_ms_dl", {})
        for it in out:
            if it["pair"] in dl:
                it["status"] = "downloading"
        return out

    def _ms_cur_pct(self, it):
        """% dang tai: tu tien do cua chinh cua so nay; neu goi dang duoc tai o
        cua so/tien trinh khac -> 'pct' ma list_pairs() bao (toi da 99)."""
        pair = it["pair"]
        got, tot = (getattr(self, "_ms_prog", {}) or {}).get(pair, (0, 0))
        mine = pair in (getattr(self, "_ms_dl", {}) or {})
        if not mine and not tot and it.get("pct") is not None:
            try:
                return max(0, min(99, int(it["pct"])))
            except (TypeError, ValueError):
                return 0
        return self._pct(got, tot)

    def _ms_status_text(self, it):
        if it["status"] == "downloading":
            return self.t("ms_st_downloading", pct=self._ms_cur_pct(it))
        if it["status"] == "broken" and self._oo_view():
            return self.t("ms_st_broken_oo")  # chi online: khong moi tai lai
        return self.t("ms_st_" + it["status"])

    def _build_offline_models(self, f):
        """Muc Cai dat > Dich offline: moi cap 1 dong (ten, dung luong, trang
        thai, thanh tien do, nut Tai/Huy/Xoa) + dong loi de hieu."""
        self._ms_frame = f
        self._ms_rows = {}
        for w in f.winfo_children():
            w.destroy()
        # ONL (user 2026-11-26 14:12): o "Chỉ dịch online" cu o day da gop vao
        # lua chon 3 che do o muc "Dịch vụ dịch" ngay tren; con dong goi y tai.
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=6, sticky="we", padx=0, pady=(2, 0))
        hint = ttk.Label(top, text=self.t("ms_hint_online_only" if self._oo_view() else "ms_hint"),
                         style="Muted.TLabel", wraplength=900, justify="left")
        self._ms_hint_lbl = hint
        hint.pack(fill="x", padx=6, pady=(2, 4))
        for _lb in (hint,):
            _lb.bind("<Configure>", lambda _e, lb=_lb: lb.winfo_width() > 100
                     and lb.configure(wraplength=lb.winfo_width() - 4), add="+")
        pairs = self._ms_pairs()
        if pairs is None:
            ttk.Label(f, text=self.t("ms_unavailable"), style="Muted.TLabel").grid(
                row=1, column=0, columnspan=6, sticky="w", padx=6, pady=4)
            self._ms_err = ttk.Label(f, text="", style="Warn.TLabel")
            return
        if not pairs:
            ttk.Label(f, text=self.t("ms_empty"), style="Muted.TLabel").grid(
                row=1, column=0, columnspan=6, sticky="w", padx=6, pady=4)
        f.columnconfigure(0, weight=0)
        f.columnconfigure(3, weight=1)
        # Cot trang thai: rong theo trang thai THUONG (chua tai / da tai / hong /
        # dang tai 100%); chuoi dai hiem gap (ms_st_broken_oo, ~45 ky tu) XUONG
        # DONG thay vi xin rong ca cot -> truoc day cot nay xin 382px va luoi bop
        # cot dung luong con 45px ("152 MB" bi cat, ui_audit 1366@1.25).
        try:
            import tkinter.font as _tkf

            _sty = ttk.Style()

            def _fm(style):  # font THAT cua style (Ok/Warn = dam, rong hon)
                fn = _sty.lookup(style, "font") or "TkDefaultFont"
                try:
                    return _tkf.nametofont(fn)
                except Exception:
                    return _tkf.Font(font=fn)

            _st_w = max(_fm(sty).measure(t) for sty, t in (
                ("TLabel", self.t("ms_st_missing")), ("Ok.TLabel", self.t("ms_st_installed")),
                ("Warn.TLabel", self.t("ms_st_broken")), ("TLabel", self.t("ms_st_downloading", pct=100)))) + 8
        except Exception:
            _st_w = 200
        f.columnconfigure(2, minsize=_st_w)
        for i, it in enumerate(pairs, start=1):
            name = ttk.Label(f, text=self._ms_name(it))
            name.grid(row=i, column=0, sticky="w", padx=6, pady=2)
            size = ttk.Label(f, text=self._ms_mb(it["size"]), style="Muted.TLabel")
            size.grid(row=i, column=1, sticky="e", padx=6, pady=2)
            st = ttk.Label(f, text="", wraplength=_st_w, justify="left")
            st.grid(row=i, column=2, sticky="w", padx=6, pady=2)
            bar = ttk.Progressbar(f, mode="determinate", maximum=100, length=160)
            bar.grid(row=i, column=3, sticky="we", padx=6, pady=2)
            btn = ttk.Button(f, text="", command=lambda p=it["pair"]: self._ms_action(p))
            btn.grid(row=i, column=4, sticky="we", padx=3, pady=2)
            dele = ttk.Button(f, text=self.t("ms_btn_delete"), command=lambda p=it["pair"]: self._ms_delete(p))
            dele.grid(row=i, column=5, sticky="we", padx=3, pady=2)
            self._ms_rows[it["pair"]] = {"item": it, "status": st, "bar": bar, "btn": btn, "del": dele}
            self._ms_paint(it["pair"])
        # N6 (realfix D): tai bo dich co tieng Viet -> tai KEM bo du phong chat
        # luong cao M2M100 (tick san, tuy chon, ghi dung luong). Do that: M2M100
        # cuu cac cau bo chinh bi cong chat luong tu choi.
        self._ms_m2m_chk = None
        if not hasattr(self, "ms_m2m_var"):
            self.ms_m2m_var = tk.BooleanVar(value=True)
        _m2m = self._ms_rows.get("m2m100")
        if _m2m is not None and _m2m["item"]["status"] != "installed":
            self._ms_m2m_chk = ttk.Checkbutton(
                f, variable=self.ms_m2m_var,
                text=self.t("ms_m2m_opt", mb=self._ms_mb(_m2m["item"]["size"])))
            self._ms_m2m_chk.grid(row=len(pairs) + 1, column=0, columnspan=6, sticky="w", padx=6, pady=(4, 0))
            self._ms_m2m_why = ttk.Label(f, text=self.t("ms_m2m_why"), style="Muted.TLabel",
                                         wraplength=900, justify="left")
            self._ms_m2m_why.grid(row=len(pairs) + 2, column=0, columnspan=6, sticky="we", padx=(28, 6))
        self._ms_err = ttk.Label(f, text="", style="Warn.TLabel", wraplength=900, justify="left")
        self._ms_err.grid(row=len(pairs) + 3, column=0, columnspan=6, sticky="we", padx=6, pady=(2, 4))

    def _ms_paint(self, pair):
        r = (getattr(self, "_ms_rows", {}) or {}).get(pair)
        if not r:
            return
        it = r["item"]
        try:
            r["status"].configure(text=self._ms_status_text(it),
                                  style={"installed": "Ok.TLabel", "broken": "Warn.TLabel"}.get(it["status"], "TLabel"))
            got, tot = (getattr(self, "_ms_prog", {}) or {}).get(pair, (0, 0))
            mine = pair in (getattr(self, "_ms_dl", {}) or {})
            if it["status"] == "downloading":
                r["bar"].grid()
                r["bar"].configure(value=self._ms_cur_pct(it))
            elif it["status"] == "installed":
                r["bar"].grid()
                r["bar"].configure(value=100)
            else:
                r["bar"].grid_remove()
            key = {"missing": "ms_btn_download", "broken": "ms_btn_redownload",
                   "downloading": "ms_btn_cancel", "installed": None}[it["status"]]
            if key:
                if key == "ms_btn_download" and 0 < it.get("resumable", 0) < it["size"]:
                    txt = self.t("ms_btn_resume_mb", mb=self._ms_mb(it["size"] - it["resumable"]))
                elif key == "ms_btn_download":
                    txt = self.t("ms_btn_download_mb", mb=self._ms_mb(it["size"]))
                else:
                    txt = self.t(key)
                # dang tai o cua so/tien trinh khac -> khong huy duoc tu day
                _st = "disabled" if (key == "ms_btn_cancel" and not mine) else "normal"
                r["btn"].configure(text=txt, state=_st)
                if self._oo_view() and key != "ms_btn_cancel":
                    r["btn"].grid_remove()  # G3a chi online: khong moi tai bo dich
                else:
                    r["btn"].grid()
            else:
                r["btn"].grid_remove()
            if it["status"] in ("installed", "broken"):
                r["del"].grid()
            else:
                r["del"].grid_remove()
        except tk.TclError:
            pass

    def _ms_set_status(self, pair, status):
        r = (getattr(self, "_ms_rows", {}) or {}).get(pair)
        if r:
            r["item"]["status"] = status
            self._ms_paint(pair)

    def _ms_action(self, pair):
        if pair in getattr(self, "_ms_dl", {}):
            self._ms_cancel(pair)
        else:
            self._ms_download(pair)

    def _ms_download(self, pair, on_done=None, size=0):
        """Tai 1 cap o luong nen. on_done(ok, err_text) chay tren luong GUI."""
        ms = self._model_store()
        if ms is None or not callable(getattr(ms, "download", None)):
            if on_done:
                on_done(False, self.t("ms_unavailable"))
            return False
        self._ms_dl = dict(getattr(self, "_ms_dl", {}) or {})
        self._ms_prog = dict(getattr(self, "_ms_prog", {}) or {})
        if pair in self._ms_dl:
            return True
        cancel = threading.Event()
        self._ms_dl[pair] = (cancel, on_done)
        self._ms_prog[pair] = (0, size)
        self._ms_set_status(pair, "downloading")
        if getattr(self, "_ms_err", None) is not None:
            try:
                self._ms_err.configure(text="")
            except tk.TclError:
                pass
        q = self.job_queue

        def _work():
            err = None
            try:
                ms.download(pair, lambda got, total: q.put(("ms_progress", (pair, got, total))), cancel)
            except Exception as e:  # noqa: BLE001
                err = None if cancel.is_set() else e  # DownloadCancelled = huy, khong phai loi
            q.put(("ms_done", (pair, err, cancel.is_set())))

        threading.Thread(target=_work, name="sachdich-model-dl", daemon=True).start()
        return True

    def _ms_cancel(self, pair):
        ent = (getattr(self, "_ms_dl", {}) or {}).get(pair)
        if ent:
            ent[0].set()
            r = (getattr(self, "_ms_rows", {}) or {}).get(pair)
            if r:
                try:
                    r["btn"].configure(state="disabled")
                except tk.TclError:
                    pass

    def _ms_on_progress(self, pair, got, total):
        self._ms_prog = dict(getattr(self, "_ms_prog", {}) or {})
        self._ms_prog[pair] = (int(got or 0), int(total or 0))
        self._ms_paint(pair)
        if getattr(self, "_n3_dl_pair", None) == pair:
            self._n3_dl_paint()

    def _ms_on_done(self, pair, err, cancelled):
        ent = (getattr(self, "_ms_dl", {}) or {}).pop(pair, None)
        on_done = ent[1] if ent else None
        r = (getattr(self, "_ms_rows", {}) or {}).get(pair)
        name = self._ms_name(r["item"]) if r else pair.replace("_", " → ")
        if cancelled:
            self._ms_set_status(pair, "missing")
            msg = self.t("ms_cancelled", name=name)
            ok = False
        elif err is not None:
            # chi tiet ky thuat chi o nhat ky: loi model_store -> ma i18n + loai loi
            # (khong chuoi loi tho/duong dan); loi khac -> ma E-XXX qua _safe_err.
            _ik = getattr(err, "i18n_key", None)
            self.log("ⓘ " + (f"{_ik} ({type(err).__name__})" if _ik else _safe_err(err)))
            # backend de lai file hong? -> doc lai trang thai that
            st = "missing"
            for it in self._ms_pairs() or []:
                if it["pair"] == pair:
                    st = it["status"] if it["status"] != "downloading" else "missing"
            self._ms_set_status(pair, st)
            msg = self._ms_error_text(err, name)
            ok = False
        else:
            self._ms_set_status(pair, "installed")
            msg = self.t("ms_done", name=name)
            ok = True
            if pair == "m2m100" and getattr(self, "_ms_m2m_chk", None) is not None:
                try:  # da co M2M100 -> bo o goi y kem
                    self._ms_m2m_chk.grid_remove()
                    self._ms_m2m_why.grid_remove()
                except (tk.TclError, AttributeError):
                    pass
        self.log(("✓ " if ok else "⚠ ") + msg)
        if ok:
            try:  # FIXI-P (H-2): dang cho bo offline cho trang (3) -> tu dich tiep
                self.after(50, self._packwait_on_pack_ready)
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "_ms_err", None) is not None:
            try:
                self._ms_err.configure(text="" if ok else msg)
            except tk.TclError:
                pass
        if not on_done:
            self.set_status(msg)
            if ok and pair != "m2m100" and r is not None:
                # N6: tai tu Cai dat > Dich offline -> tai kem M2M100 neu duoc tick
                self._start_optional_m2m(self._ms_settings_wants_m2m(r["item"]))
        if on_done:
            # the N3 / thanh trang thai: ten ngan (chi cap ngon ngu) -> 1 dong o 125%
            sname = self._ms_name(r["item"], short=True) if r else name
            if ok:
                smsg = None
            elif err is not None and not cancelled:
                smsg = self._ms_error_text(err, sname)
            else:
                smsg = self.t("ms_cancelled", name=sname)
            on_done(ok, smsg)

    def _ms_settings_wants_m2m(self, it):
        """N6: muc M2M100 can tai kem sau khi tai xong goi `it` tu Cai dat, hoac
        None. Chi khi o 'tai kem' dang tick, M2M100 chua co/chua tai, va
        model_store.ensure_model_for() cua cap co tieng Viet ma goi nay phuc vu
        (vd goi fr->en phuc vu fr->vi qua tieng Anh) goi y 'm2m100'."""
        chk = getattr(self, "_ms_m2m_chk", None)
        try:
            if chk is None or not chk.winfo_manager() or not bool(self.ms_m2m_var.get()):
                return None
        except tk.TclError:
            return None
        ms = self._model_store()
        fn = getattr(ms, "ensure_model_for", None)
        if not callable(fn):
            return None
        a, b = str(it.get("src") or ""), str(it.get("dst") or "")
        if a in ("", "*") or b in ("", "*"):
            return None
        cands = [(a, b)]
        if b == "en" and a != "vi":
            cands.append((a, "vi"))
        if a == "en" and b != "vi":
            cands.append(("vi", b))
        for s_, d_ in cands:
            try:
                res = fn(s_, d_)
            except Exception as e:  # noqa: BLE001
                self.log("ⓘ model_store.ensure_model_for: " + _safe_err(e))
                continue
            if isinstance(res, dict) and "m2m100" in (res.get("optional") or []):
                self._ms_last_optional = list(res.get("optional") or [])
                return self._ms_optional_m2m()
        return None

    def _ms_delete(self, pair):
        ms = self._model_store()
        r = (getattr(self, "_ms_rows", {}) or {}).get(pair)
        name = self._ms_name(r["item"]) if r else pair
        try:
            ok = ms.delete(pair)
        except Exception as e:  # noqa: BLE001
            self.log("ⓘ " + _safe_err(e))
            ok = False
        if ok is False:  # model_store.delete -> bool (None = backend cu, coi la xong)
            self.set_status(self.t("ms_err_delete", name=name))
            self.log("⚠ " + self.t("ms_err_delete", name=name))
            return
        self._ms_set_status(pair, "missing")
        msg = self.t("ms_deleted", name=name)
        self.log(msg)
        self.set_status(msg)

    def _job_src_guess(self):
        """FIXJ-P (AUDIT_FIXHI M-1): ngon ngu goc THAT cua dot khi user de "Tự nhận
        diện" (mac dinh): ngon ngu translator da nhan dien cho trang (page['lang'],
        ghi o _translate_page_data); khong co -> nhan dien tu chu goc cac trang
        (bo trang Office: 'orig' la cau tom tat); van khong ro -> 'auto'."""
        pages = list(getattr(self, "pages", []) or [])
        for pg in reversed(pages):
            lg = pg.get("lang") if isinstance(pg, dict) else None
            # FIXK-P (G3j F10): chi nhan ma ngon ngu hop le (truoc day lang=12 -> "12→vi")
            if isinstance(lg, str) and lg != "auto" and _LANG_CODE_RE.match(lg):
                return lg
        try:
            from .translator import _detect_doc_language

            paras = [str(pg.get("orig") or "") for pg in pages[-8:] if not pg.get("office")]
            paras = [q for q in paras if q.strip()]
            return (_detect_doc_language(paras) if paras else None) or "auto"
        except Exception:  # noqa: BLE001
            return "auto"

    def _ms_missing_for_job(self):
        """Cac cap con thieu de dich offline viec dang chay (rong = san sang,
        None = khong biet / khong co backend)."""
        ms = self._model_store()
        if ms is None:
            return None
        try:
            src = code_of(self.src_combo.get())
            dst = code_of(self.dst_combo.get())
        except Exception:
            src, dst = "auto", "vi"
        if src == "auto":
            src = self._job_src_guess()  # FIXJ-P (AUDIT M-1)
        fn = getattr(ms, "ensure_model_for", None)
        try:
            if callable(fn):
                res = fn(src, dst)
                if isinstance(res, dict):
                    # N6: goi tuy chon (vd M2M100) model_store goi y cho cap nay
                    self._ms_last_optional = list(res.get("optional") or [])
                    # API that: {ready, missing:[id], download_bytes, index_pairs...}
                    ids = list(res.get("missing") or [])
                    if not ids:
                        if res.get("ready") is False:
                            # Khong co goi nao trong kho tai duoc cho cap nay (dich
                            # offline chay voi allow_download=False -> khong tu tai
                            # ngam) -> KHONG chuyen offline, van cho Google.
                            return "unroutable"
                        return []  # san sang
                    by_id = {it["pair"]: it for it in (self._ms_pairs() or [])}
                    return [by_id.get(i) or self._ms_norm({"id": i}) for i in ids]
                return [self._ms_norm(x) for x in (res or [])]
        except Exception as e:  # noqa: BLE001
            self.log("ⓘ model_store.ensure_model_for: " + _safe_err(e))
            return None
        pairs = self._ms_pairs() or []
        want = [it for it in pairs if it["src"] == src and it["dst"] == dst]
        return [it for it in want if it["status"] != "installed"]

    # --- N3 + N5: bam "Dich offline ngay" khi chua co bo dich -> de nghi tai ngay
    def _n3_offer_download(self, missing, remember):
        self._n3_dl_active = True
        self._n3_dl_list = list(missing)
        self._n3_dl_remember = bool(remember)
        size = sum(it["size"] for it in missing)
        self._n3_dl_size = size
        try:
            self._offline_msg.configure(text=self.t("n3_dl_need"))
            self.btn_offline_now.pack_forget()
            self.btn_n3_download.configure(text=self.t("btn_n3_download", mb=self._ms_mb(size)), state="normal")
            self.btn_n3_download.pack(side="left", padx=2, before=self.btn_wait_online)
            self._n3_dl_bar.pack_forget()
        except (tk.TclError, AttributeError):
            pass
        self._n3_dl_what = ", ".join(dict.fromkeys(self._ms_name(it, short=True) for it in missing))
        self.set_status(self.t("n3_dl_offer_status", what=self._n3_dl_what, mb=self._ms_mb(size)))
        # N6: goi y kem bo du phong chat luong cao (tick san) neu model_store
        # bao 'optional' co m2m100 va may chua co.
        m2m = self._ms_optional_m2m(exclude=[it["pair"] for it in missing])
        self._n3_dl_m2m = m2m
        try:
            if m2m is not None:
                self.n3_m2m_var.set(True)
                self.chk_n3_m2m.configure(text=self.t("n3_m2m_opt", mb=self._ms_mb(m2m["size"])))
                if not self.chk_n3_m2m.winfo_manager():
                    self.chk_n3_m2m.pack(side="bottom", anchor="w", padx=(4, 2), pady=(2, 0),
                                         before=self._offline_msg)
            elif self.chk_n3_m2m.winfo_manager():
                self.chk_n3_m2m.pack_forget()
        except (tk.TclError, AttributeError):
            pass

    def _ms_optional_m2m(self, exclude=()):
        """N6: muc M2M100 (bo du phong chat luong cao) neu lan hoi model_store
        gan nhat (ensure_model_for()['optional']) goi y no, may chua co va chua
        dang tai; nguoc lai None."""
        if "m2m100" not in (getattr(self, "_ms_last_optional", None) or []) or "m2m100" in exclude:
            return None
        if "m2m100" in (getattr(self, "_ms_dl", {}) or {}):
            return None
        it = next((x for x in (self._ms_pairs() or []) if x["pair"] == "m2m100"), None)
        if it is None:
            it = self._ms_norm({"id": "m2m100", "src": "*", "dst": "*", "kind": "m2m", "name": "M2M100"})
        return None if it["status"] in ("installed", "downloading") else it

    def _start_optional_m2m(self, it):
        """Tai M2M100 o NEN sau khi bo dich chinh da xong (khong bat viec dich
        phai cho 1,2 GB). Tien do/loi/huy dung chung duong Cai dat > Dich offline."""
        if it is None or "m2m100" in (getattr(self, "_ms_dl", {}) or {}):
            return False
        msg = self.t("log_m2m_opt_start", mb=self._ms_mb(it.get("size") or 0))
        self.log("ⓘ " + msg)
        return self._ms_download("m2m100", size=int(it.get("size") or 0))

    def _n3_start_download(self):
        lst = list(getattr(self, "_n3_dl_list", []) or [])
        if not lst:
            return
        it = lst[0]
        self._n3_dl_pair = it["pair"]
        self._bw_sync("downloading")  # realfix D2: thong bao cho xac minh (neu mo) cung bao dang tai
        try:
            self.btn_n3_download.configure(state="disabled", text=self.t("ms_st_downloading", pct=0))
            self._n3_dl_bar.configure(value=0)
            self._n3_dl_bar.pack(side="left", padx=4, before=self.btn_wait_online)
        except (tk.TclError, AttributeError):
            pass
        self._ms_download(it["pair"], on_done=self._n3_download_done, size=it["size"])

    def _n3_dl_paint(self):
        got, tot = (getattr(self, "_ms_prog", {}) or {}).get(getattr(self, "_n3_dl_pair", None), (0, 0))
        pct = self._pct(got, tot)
        try:
            self._n3_dl_bar.configure(value=pct)
            self.btn_n3_download.configure(text=self.t("ms_st_downloading", pct=pct))
        except (tk.TclError, AttributeError):
            pass
        self.set_status(self.t("n3_dl_running", what=getattr(self, "_n3_dl_what", ""), pct=pct))

    def _n3_download_done(self, ok, err_text):
        self._n3_dl_pair = None
        if not getattr(self, "_n3_dl_active", False):
            # User da chon "Cho Google" / Google co lai trong luc tai -> bo dich
            # van duoc giu (dung lan sau) nhung KHONG tu chuyen sang offline.
            self._n3_reset_card()
            return
        lst = list(getattr(self, "_n3_dl_list", []) or [])
        if ok and lst:
            lst.pop(0)
            self._n3_dl_list = lst
            if lst:  # con cap khac (vd qua tieng Anh) -> tai tiep
                self._n3_start_download()
                return
            _m2m = getattr(self, "_n3_dl_m2m", None)
            try:
                _m2m = _m2m if bool(self.n3_m2m_var.get()) else None
            except (tk.TclError, AttributeError):
                _m2m = None
            self._n3_dl_m2m = None
            self._n3_reset_card()
            self._n3_dl_active = False
            self.log(self.t("n3_dl_ok"))
            self._choose_offline_now(remember=getattr(self, "_n3_dl_remember", False), _models_ok=True)
            if _m2m is not None:  # N6: sau khi da dich tiep offline -> tai kem o nen
                self._start_optional_m2m(_m2m)
            return
        # Khong tai duoc -> noi ro, VAN CHO Google, khong mat doan nao.
        self._n3_dl_active = False
        self._n3_reset_card()
        self._bw_sync("dl_fail")
        msg = self.t("n3_dl_fail", err=err_text or "")
        try:
            self._offline_msg.configure(text=self.t("n3_dl_fail_short"))
        except (tk.TclError, AttributeError):
            pass
        self.log("⚠ " + msg)
        self.set_status(msg)

    def _n3_reset_card(self):
        try:
            self.btn_n3_download.pack_forget()
            self._n3_dl_bar.pack_forget()
            self.chk_n3_m2m.pack_forget()
            if self._online_only():
                self._n3_card_online_only()
            else:
                if not self.btn_offline_now.winfo_manager():
                    self.btn_offline_now.pack(side="left", padx=2, before=self.btn_wait_online)
                if not self.chk_n3_remember.winfo_manager():
                    self.chk_n3_remember.pack(side="left", padx=(6, 2), after=self.btn_wait_online)
        except (tk.TclError, AttributeError):
            pass

    def _report_online_only_stop(self, waiting=True):
        """G3a: chi online + user bam Dung (thuong la luc dang cho Google) -> noi
        ro con bao nhieu doan chua dich va "Tiếp tục dịch" se dich not bang
        Google. Khong bao gio bao "xong" khi con doan."""
        n = 0
        for p in self.pages:
            if p.get("translate_error") or not (p.get("trans") or "").strip():
                n += len([x for x in str(p.get("orig") or "").split("\n\n") if x.strip()]) or 1
            else:
                n += int(p.get("failed_paras") or 0)
        try:
            left = max(0, int(self.progress["maximum"]) - len(self.pages))
        except (tk.TclError, ValueError, TypeError):
            left = 0
        if not n and not left:
            return None
        msg = (self.t("online_only_stopped_pages", n=n, p=left) if left
               else self.t("online_only_stopped", n=n))
        _pwf = getattr(self, "_job_pw_stopped", None)
        if _pwf and not waiting:
            # FIXG-P (G3f-M5-e): Dung khi hop MAT KHAU dang mo - khong phai cho
            # Google: noi dung ly do + file "Cần mật khẩu".
            msg = self.t("stopped_pw", name=os.path.basename(_pwf), n=n, p=left)
        self.set_status(msg)
        self.log("ⓘ " + msg)
        try:
            self.progress_label.config(text=msg)
        except (tk.TclError, AttributeError):
            pass
        return msg

    def _oo_view(self):
        """Che do chi online dang HIEN trong hop Cai dat (o tick chua luu) - hop
        da dong thi theo cai dat da luu."""
        fr = getattr(self, "_ms_frame", None)
        var = getattr(self, "online_only_var", None)
        try:
            if fr is not None and var is not None and fr.winfo_exists():
                return bool(var.get())
        except tk.TclError:
            pass
        # 1.6.8.3 DON: muc tai bo dich offline nam o Nang cao (duoi cong tac du phong) - LUON cho tai khi user muon
        # (user chot giu tai mo hinh); khong con "che do chi online" an nut Tai.
        return False




    def _n3_card_online_only(self):
        """G3a: the N3 o che do chi online - chi nut "Chờ Google" (khong
        "Dịch offline ngay", khong "Nhớ lựa chọn", khong tai bo dich)."""
        for w in ("btn_offline_now", "chk_n3_remember", "btn_n3_download", "_n3_dl_bar", "chk_n3_m2m"):
            try:
                getattr(self, w).pack_forget()
            except (tk.TclError, AttributeError):
                pass
        self._n3_dl_active = False

    def _download_m2m(self):
        """N5: M2M100 tai qua model_store.download("m2m100") - cung duong voi
        muc Cai dat > Dich offline (tien do/loi/huy dung chung, chay o luong nen)."""
        return self._ms_download("m2m100")

    def _apply_theme(self):
        """Ap dung bang mau + style cho ca 2 che do sang/toi.
        Goi sau khi tao widget (ttk style cap nhat ngay lap tuc);
        widget tk (Listbox/ScrolledText) duoc config tay o day."""
        p = self._palette()
        self.configure(bg=p["bg"])
        s = self._style
        s.configure("TFrame", background=p["surface"])
        s.configure("TLabel", background=p["surface"], foreground=p["text"], font=_ui_font(10))
        s.configure(
            "Heading.TLabel",
            background=p["surface"],
            foreground=p["text"],
            font=_ui_font(10, bold=True),
        )
        s.configure(
            "Muted.TLabel", background=p["surface"], foreground=p["muted"], font=_ui_font(10)
        )
        # SAVE: nut dang lien ket "Doi…" tren tieu de the Ket qua.
        s.configure(
            "Link.TLabel", background=p["surface"], foreground=p["accent"],
            font=(_FONT, 10, "normal", "underline"),
        )
        # FIXF-P (banner B3): ban khong vien cho dong tom tat tren tieu de the Ket qua.
        s.configure(
            "CardMuted.TLabel", background=p["surface"], foreground=p["muted"], font=_ui_font(10), borderwidth=0
        )
        s.configure(
            "CardLink.TLabel", background=p["surface"], foreground=p["accent"],
            font=(_FONT, 10, "normal", "underline"), borderwidth=0,
        )
        s.configure(
            "Status.TLabel",
            background=p["surface"],
            foreground=p["muted"],
            font=_ui_font(10, bold=True),
        )
        s.configure(
            "Progress.TLabel",
            background=p["surface"],
            foreground=p["text"],
            font=_ui_font(10, bold=True),
        )
        # N3: chu the bao "Google tam khong dung duoc" (cam dam, de thay).
        _dk = bool(self.settings.get("dark_mode", False))
        s.configure(
            "Warn.TLabel",
            background=p["surface"],
            foreground="#FBBF24" if _dk else "#B45309",
            font=_ui_font(10, bold=True),
        )
        # N5: trang thai "Da tai" (xanh, de thay).
        s.configure(
            "Ok.TLabel",
            background=p["surface"],
            foreground="#4ADE80" if _dk else "#15803D",
            font=_ui_font(10, bold=True),
        )
        s.configure(
            "TLabelframe",
            background=p["surface"],
            bordercolor=p["border"],
            relief="solid",
            borderwidth=1,
        )
        s.configure(
            "TLabelframe.Label",
            background=p["surface"],
            foreground=p["accent"],
            font=_ui_font(11, bold=True),
        )
        # fix45 E6: padding doc 6 -> 4 (do that: o 1366x768 125% hang
        # "4. Ket qua" thieu ~20px, phai cuon moi thay).
        s.configure(
            "TButton",
            background=p["surface"],
            foreground=p["text"],
            font=_ui_font(10),
            padding=(12, 4),
            borderwidth=1,
            relief="solid",
            bordercolor=p["border"],
        )
        s.map(
            "TButton",
            background=[("active", p["tree_alt"]), ("pressed", p["sel_bg"])],
            foreground=[("disabled", p["muted"])],
        )
        # fix45: nut menu "Xuat them ▾" trong giong nut thuong (sang/toi).
        s.configure(
            "TMenubutton",
            background=p["surface"],
            foreground=p["text"],
            font=_ui_font(10),
            padding=(12, 4),
            borderwidth=1,
            relief="solid",
            bordercolor=p["border"],
            arrowcolor=p["text"],
        )
        s.map(
            "TMenubutton",
            background=[("active", p["tree_alt"]), ("pressed", p["sel_bg"])],
            foreground=[("disabled", p["muted"])],
        )
        s.configure(
            "Primary.TButton",
            background=p["accent"],
            foreground=p["accent_fg"],
            font=_ui_font(11, bold=True),
            # TRIAGE1: 8 -> 6 (hang nut Dich thap 4 px; hang Ket qua 1366x768@125%).
            padding=(18, 6),
            borderwidth=0,
        )
        s.map(
            "Primary.TButton",
            background=[
                ("active", p["accent_hover"]),
                ("pressed", p["accent_hover"]),
                ("disabled", p["border"]),
            ],
            # final2: tat = xam nhat ro rang (truoc day xam dam ~ van nhu bat).
            foreground=[("disabled", p["muted"])],
        )
        s.configure(
            "Danger.TButton",
            background=p["danger_bg"],
            foreground=p["danger_fg"],
            font=_ui_font(10),
            padding=(12, 4),
            borderwidth=0,
        )
        s.map(
            "Danger.TButton",
            background=[
                ("disabled", p["tree_alt"]),
                ("active", p["danger_hover"]),
                ("pressed", p["danger_hover"]),
            ],
            foreground=[("disabled", p["muted"])],
        )
        # final2: dang chay -> "Dung" la viec chinh: nen do dam, chu trang dam.
        _dk = p is _DARK
        s.configure(
            "DangerOn.TButton",
            background="#DC2626" if not _dk else "#B91C1C",
            foreground="#FFFFFF",
            font=_ui_font(10, bold=True),
            padding=(12, 4),
            borderwidth=0,
        )
        s.map(
            "DangerOn.TButton",
            background=[("active", "#B91C1C"), ("pressed", "#991B1B"), ("disabled", p["tree_alt"])],
            foreground=[("disabled", p["muted"])],
        )
        # Tam dung (cam) / Tiep tuc (xanh la): ro rang, xam khi khong dung duoc.
        for _nm, _bg, _fg, _hv in (
            ("Pause.TButton", "#FFEDD5" if not _dk else "#7C2D12", "#9A3412" if not _dk else "#FED7AA",
             "#FED7AA" if not _dk else "#9A3412"),
            ("Resume.TButton", "#16A34A" if not _dk else "#15803D", "#FFFFFF", "#15803D" if not _dk else "#166534"),
        ):
            s.configure(_nm, background=_bg, foreground=_fg, font=_ui_font(10, bold=True),
                        padding=(12, 4), borderwidth=0)
            s.map(
                _nm,
                background=[("disabled", p["tree_alt"]), ("active", _hv), ("pressed", _hv)],
                foreground=[("disabled", p["muted"])],
            )
        s.configure(
            "TEntry",
            fieldbackground=p["input_bg"],
            foreground=p["input_fg"],
            bordercolor=p["border"],
            padding=4,
            font=_ui_font(10),
        )
        s.configure(
            "TCombobox",
            fieldbackground=p["input_bg"],
            foreground=p["input_fg"],
            bordercolor=p["border"],
            padding=4,
            font=_ui_font(10),
        )
        s.map(
            "TCombobox",
            fieldbackground=[("readonly", p["input_bg"])],
            selectbackground=[("readonly", p["sel_bg"])],
            selectforeground=[("readonly", p["sel_fg"])],
        )
        s.configure(
            "TCheckbutton",
            background=p["surface"],
            foreground=p["text"],
            font=_ui_font(10),
            padding=2,
        )
        # FIXE: radio (the tam dung, Cai dat) cung nen voi khung - khong o xam
        s.configure("TRadiobutton", background=p["surface"], foreground=p["text"], font=_ui_font(10), padding=1)
        s.map("TRadiobutton", background=[("active", p["surface"])])
        s.configure("TNotebook", background=p["bg"], borderwidth=0)
        s.configure(
            "TNotebook.Tab",
            background=p["tree_alt"],
            foreground=p["muted"],
            font=_ui_font(10, bold=True),
            # TRIAGE1: tab doc 8 -> 6 (them cho doc cho tab Dich o 1366x768@125%).
            padding=(14, 6),
            borderwidth=0,
        )
        s.map(
            "TNotebook.Tab",
            background=[("selected", p["surface"]), ("active", p["sel_bg"])],
            foreground=[("selected", p["accent"]), ("active", p["text"])],
        )
        s.configure(
            "Treeview",
            background=p["input_bg"],
            fieldbackground=p["input_bg"],
            foreground=p["text"],
            font=_ui_font(10),
            rowheight=26,
            bordercolor=p["border"],
        )
        s.configure(
            "Treeview.Heading",
            background=p["tree_alt"],
            foreground=p["text"],
            font=_ui_font(10, bold=True),
            relief="flat",
            padding=6,
        )
        s.map(
            "Treeview",
            background=[("selected", p["sel_bg"])],
            foreground=[("selected", p["sel_fg"])],
        )
        s.configure(
            "TProgressbar",
            background=p["progress"],
            troughcolor=p["tree_alt"],
            borderwidth=0,
            thickness=14,
        )
        s.configure("TScale", background=p["surface"], troughcolor=p["tree_alt"])
        s.configure("TSeparator", background=p["border"])
        # Widget tk (khong theo ttk style): Listbox + ScrolledText.
        lb = getattr(self, "low_list", None)
        if lb is not None:
            lb.config(
                bg=p["input_bg"],
                fg=p["text"],
                selectbackground=p["sel_bg"],
                selectforeground=p["sel_fg"],
                font=_ui_font(10),
                relief="solid",
                borderwidth=1,
                highlightthickness=0,
            )
        _qc = getattr(self, "queue_canvas", None)
        if _qc is not None:
            _qc.config(bg=p["surface"])
        _hint_size = {"read_orig": 12, "read_trans": 12}
        for name in (
            "log_text",
            "orig_text",
            "trans_text",
            "read_orig",
            "read_trans",
            "review_text",
            "quick_in",
            "quick_out",
        ):
            st = getattr(self, name, None)
            if st is not None:
                st.config(
                    bg=p["input_bg"],
                    fg=p["text"],
                    insertbackground=p["text"],
                    selectbackground=p["sel_bg"],
                    selectforeground=p["sel_fg"],
                    relief="solid",
                    borderwidth=1,
                    highlightthickness=0,
                )
                st.tag_config(
                    "hint",
                    foreground=p["muted"],
                    font=(_FONT, _hint_size.get(name, 11), "italic"),
                )
        for _cn in ("_scroll_canvas", "_settings_canvas"):
            _sc = getattr(self, _cn, None)
            if _sc is not None:
                _sc.config(bg=p["surface"])
        # Mau dong bang trang theo trang thai file (A-15) + mau muc file
        # trong danh sach: doi theme thi cap nhat lai cho dung sang/toi.
        self._apply_file_status_tags()
        self._refresh_file_list()

    def _apply_file_status_tags(self):
        """Gan mau dong cho bang trang theo 7 trang thai file (A-15)."""
        tree = getattr(self, "page_tree", None)
        if tree is None:
            return
        dark = bool(self.settings.get("dark_mode", False))
        # final3: + "paused" cho dong trang dang do khi Tam dung.
        for key in FILE_STATUSES + (FILE_STATUS_PAUSED, FILE_STATUS_WAIT_ONLINE, FILE_STATUS_NEED_PASSWORD):
            bg, fg = file_status_style(key, dark=dark)
            tree.tag_configure(key, background=bg, foreground=fg)

    def _scrollable_tab(self, parent, register=True):
        """Khung cuon doc cho 1 tab: noi dung dai hon cua so thi cuon
        xuong duoc (vd: nut xuat o muc 3 truoc day bi cat mat o mep
        duoi, khong voi toi duoc). Khi cua so du rong, noi dung van
        gian ra het chieu cao nhu binh thuong, khong thua khoang trang."""
        canvas = tk.Canvas(parent, highlightthickness=0, bg=self._palette()["surface"])
        vsb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        if register:
            self._scroll_canvas = canvas
        else:
            self._settings_canvas = canvas

        def _sync():
            # fix45: dat kich thuoc khung TRUOC roi moi tinh vung cuon
            # (truoc day tinh nguoc -> vung cuon cu, cuon xuong thay
            # khoang trang thua duoi cung).
            canvas.itemconfigure(win, width=canvas.winfo_width())
            req = inner.winfo_reqheight()
            # fix45 E8: noi dung cao hon khung -> height=0 (= theo kich thuoc
            # yeu cau that). Truoc day ep cung = req cu: nhan tu xuong dong
            # (wraplength) lam req NHO lai nhung khung khong co lai -> cuon
            # xuong cuoi Cai dat thay ~200px trang (thay tren anh chup).
            canvas.itemconfigure(win, height=canvas.winfo_height() if req < canvas.winfo_height() else 0)
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), max(req, canvas.winfo_height())))

        def _on_wheel(event):
            if event.delta:
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            elif event.num == 4:
                canvas.yview_scroll(-1, "units")
            elif event.num == 5:
                canvas.yview_scroll(1, "units")

        def _bind_wheel(_e):
            canvas.bind_all("<MouseWheel>", _on_wheel, add="+")
            canvas.bind_all("<Button-4>", _on_wheel, add="+")
            canvas.bind_all("<Button-5>", _on_wheel, add="+")

        def _unbind_wheel(_e):
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Configure>", lambda e: _sync())
        inner.bind("<Configure>", lambda e: _sync())
        # Noi dung doi chieu cao ma khung khong doi kich thuoc (vd them file
        # vao hang doi khi khung dang ep = chieu cao canvas) -> khong co
        # su kien Configure. Kiem tra re moi 400 ms, chi khi tab dang hien.
        _last = {"req": -1}

        def _watch():
            try:
                if canvas.winfo_ismapped():
                    r = inner.winfo_reqheight()
                    if r != _last["req"]:
                        _last["req"] = r
                        _sync()
                canvas.after(400, _watch)
            except tk.TclError:
                pass

        canvas.after(400, _watch)
        canvas.bind("<Enter>", _bind_wheel)
        canvas.bind("<Leave>", _unbind_wheel)
        return inner

    def _pane_set(self, widget, text, hint_key, **hint_kw):
        """Ghi chu vao o text; neu rong thi hien chu goi y mo thay vi
        de trang tron (nguoi dung moi mo app khong biet phai lam gi)."""
        widget.delete("1.0", "end")
        if text.strip():
            widget.insert("1.0", text)
        else:
            widget.insert("1.0", self.t(hint_key, **hint_kw))
            widget.tag_add("hint", "1.0", "end")
        # G9: noi dung moi (trang/khoi khac) -> xoa lich su hoan tac: Ctrl+Z
        # khong bao gio quay sang chu cua trang truoc.
        try:
            widget.edit_reset()
            widget.edit_modified(False)
        except tk.TclError:
            pass

    # ---------------------------------------------------------- A-20/A-21/A-22
    def _refresh_banner(self):
        """Banner canh bao chi hien khi can (hien tai: chua co Tesseract).
        Khong can thi khung an di, khong chiem cho."""
        b = getattr(self, "_banner", None)
        op = getattr(self, "_opts_card", None)
        if b is None or op is None:
            return
        if self.tesseract_cmd or not (self._needs_tesseract() or offline_fallback_on(self.settings)):
            # 1.6.8.3 R5b + DON: Lens khong can Tesseract -> chi canh bao khi cong tac du phong offline BAT ma thieu.
            b.pack_forget()
        else:
            # OCRV: nam trong hang header (khong them chieu cao tab chinh).
            b.pack(side="right", padx=(0, 8))
        self._fit_header()

    def _set_title_progress(self, pct):
        """% tien do trong tieu de cua so (A-22); pct=None -> ve tieu de goc."""
        if pct is None:
            self.title(self._base_title)
        else:
            self.title(f"{self._base_title} — {pct}%")

    def _update_batch_progress(self, done, total, stage_key, detail="", provider=None):
        """Cap nhat thanh tien do DOT (A-22): total<=0 (chua biet so trang)
        -> che do cho (indeterminate); co total -> determinate + % + stage
        + % trong tieu de. Dung chung cho _poll_queue va test."""
        if total is None or total <= 0:
            if not self._progress_indeterminate:
                self.progress.configure(mode="indeterminate")
                self.progress.start(12)
                self._progress_indeterminate = True
            stage_text = self.t("stage_" + stage_key, provider=provider or "")
            self.progress_label.config(text=stage_text + (f" — {detail}" if detail else ""))
            self._set_title_progress(None)
            return
        if self._progress_indeterminate:
            self.progress.stop()
            self._progress_indeterminate = False
        self.progress.configure(mode="determinate")
        self.progress["maximum"] = max(total, 1)
        self.progress["value"] = done
        pct = 100 * done // max(total, 1)
        stage_text = self.t("stage_" + stage_key, provider=provider or "")
        label = f"{pct}% — {stage_text}"
        if detail:
            label += f" — {detail}"
        self.progress_label.config(text=label)
        self.set_status(stage_text)
        self._set_title_progress(pct)

    def _refresh_start_button(self):
        """Nhan nut chinh dong theo hang doi (A-21/A-22): rong -> tat +
        nhan goc; co file -> nhan goc + ' — N file'; dot bi dung giua
        chung -> 'Tiep tuc dich'. Nut tat khi dang chay."""
        if not hasattr(self, "btn_start"):
            return
        n = len(self.files)
        running = bool(self.job_thread and self.job_thread.is_alive())
        paused = running and self._user_pause.is_set()
        # final2: nut chinh tat (xam) khi dot dang chay HOAC dang tam dung;
        # "Tiep tuc dich" la nut rieng (truoc day nhan nut chinh doi thanh
        # "Tiep tuc dich" sau khi Dung).
        if n == 0:
            self.btn_start.configure(text=self.t("btn_start"), state="disabled")
        else:
            suffix = self.t("btn_start_count_1") if n == 1 else self.t("btn_start_count_n", n=n)
            self.btn_start.configure(
                text=self.t("btn_start") + suffix,
                # FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa -> nut Dich tat
                # (khong biet user chon che do gi nen khong duoc dich).
                state="disabled" if (running or getattr(self, "_settings_locked", False)) else "normal",
            )
        self._refresh_run_buttons(running, paused)

    def _can_resume(self):
        """Co viec de 'Tiep tuc dich' khi KHONG co dot dang chay: dot bi
        Dung giua chung (_job_paused) hoac dot tam dung luu tren dia."""
        if not self.files:
            return False
        if self._job_paused:
            return True
        if getattr(self, "_packwait_active", False):
            # FIXI-P2: the cho bo offline dang hien -> "Tiep tuc dich" van bam duoc
            # (vd user da cai bo bang cach khac); dang o (3) thi van chi offline.
            return True
        st = self._resume_state
        if st and st.get("phase") == "export":
            # AUDIT 1.6.8.4: trang thai pha ghi chi de mo lai app ghi tiep;
            # dang ghi trong phien nay thi khong cho "Tiep tuc" khoi dong dot
            # moi chay song song luong ghi (tam dung giua ghi van di duong
            # paused rieng o _refresh_run_buttons).
            _lt = getattr(self, "_layout_thread", None)
            if _lt is not None and _lt.is_alive():
                return False
        return bool(st) and any(f in self.files for f in st.get("files", []))

    def _refresh_run_buttons(self, running=None, paused=None):
        """Tam dung: chi bat khi dang chay (chua tam dung). Tiep tuc: chi bat
        khi dang tam dung / co dot dang do. Dung: bat khi dang chay, dang tam
        dung hoac dang hen tu dich tiep (Dung de huy hen) - luc khong co
        viec gi thi xam. Dang chay -> Dung doi sang kieu dam (viec chinh)."""
        if not hasattr(self, "btn_pause"):
            return
        if running is None:
            running = bool(self.job_thread and self.job_thread.is_alive())
        if paused is None:
            paused = running and self._user_pause.is_set()
        # 1.6.8.3 K1: dang GHI FILE (luong xuat tu dong / Xuat them) -> Tam dung / Tiep tuc cung dung duoc.
        _ltk = getattr(self, "_layout_thread", None)
        _xp = bool(_ltk is not None and _ltk.is_alive()) and not running
        if _xp:
            paused = self._user_pause.is_set()
        # FIXC (G3c NEW-MINOR-1): dot dang chay ma bo doc lai bi NGAT MACH /
        # THIEU RAM -> nut "Tiep tuc" BAT de user bat lai Kỹ nhất ngay (cau
        # ocr_vlm_circuit noi "Bam Tiep tuc de thu lai" - truoc day nut bi khoa
        # khi dot dang chay nen cau nay khong lam duoc; phai bam Tam dung roi
        # Tiep tuc). Chon cach nay (khong doi cau bao) vi cau bao da dung.
        _vlm_off = False
        try:
            _ov = _mod_if_loaded("ocr_vlm")  # 1.6.8.3: chi xem khi DA nap (khong nap llama de kiem nut)
            _vlm_off = _ov is not None and getattr(getattr(_ov, "MANAGER", None), "disabled", None) in ("circuit", "ram")
        except Exception:  # noqa: BLE001 - khong co ocr_vlm thi nhu cu
            _vlm_off = False
        can_resume = paused or (not running and self._can_resume()) or (running and _vlm_off)
        pending_auto = getattr(self, "_auto_resume_after_id", None) is not None
        try:
            # FIXE: nut "Chế độ: …" LUON bam duoc (dang chay / tam dung / cho
            # Google / the N3) - doi che do ap cho doan chua dich.
            _mb = getattr(self, "_mode_badge", None)
            if _mb is not None and str(_mb.cget("state")) != "normal":
                _mb.configure(state="normal")
            self.btn_pause.configure(state="normal" if ((running or _xp) and not paused) else "disabled")
            try:
                self.btn_export_now.configure(
                    state="normal" if self._export_now_available() else "disabled")
            except (tk.TclError, AttributeError):
                pass
            if _xp and paused:
                can_resume = True
            self.btn_resume.configure(state="normal" if can_resume else "disabled")
            _rc = getattr(self, "range_combo", None)
            if _rc is not None:  # RANGE: dang dich -> khoa; Tam dung / ranh -> doi duoc
                _rs = "disabled" if (running and not paused) else "normal"
                if str(_rc.cget("state")) != _rs:
                    _rc.configure(state=_rs)
            self._refresh_outfmt_state()  # 1.6.8.2: "Xuất ra:" khoa khi dang dich, mo khi Tam dung
            _lt = getattr(self, "_layout_thread", None)  # G-24: dang xuat giu bo cuc -> Dung bam duoc (huy xuat)
            _exporting = bool(_lt is not None and _lt.is_alive())
            self.btn_stop.configure(
                state="normal" if (running or pending_auto or _exporting) else "disabled",
                style="DangerOn.TButton" if running else "Danger.TButton",
            )
            # 1.6.8.3 X3: moi file trong danh sach dang duoc ghi -> "Xuất thêm" xam (goi y: dang ghi file nay).
            _bx = getattr(self, "btn_export_more", None)
            if _bx is not None:
                _all_busy = bool(self.files) and all(self._file_exporting(f) for f in self.files)
                _want = "disabled" if _all_busy else "normal"
                if str(_bx.cget("state")) != _want and not getattr(self, "_locked", False):
                    _bx.configure(state=_want)
                if getattr(self, "_export_more_tip", None) is None:
                    self._export_more_tip = _HoverTip(
                        _bx, lambda: self.t("export_busy_same") if (self.files and all(
                            self._file_exporting(f) for f in self.files)) else "")
        except tk.TclError:
            pass

    def _set_running_locked(self, locked):
        """Khoa/mo dieu khien khi dang chay (A-22): nut them/xoa, 4 combo,
        checkbox tuy chon, nut mo thu muc ket qua; nut Dung luon mo."""
        self._locked = locked
        state = "disabled" if locked else "normal"
        for w in (
            getattr(self, "btn_add_file", None),
            getattr(self, "btn_add_folder", None),
            getattr(self, "btn_clear_all", None),
            getattr(self, "btn_open_outdir", None),
            getattr(self, "src_combo", None),
            getattr(self, "dst_combo", None),
            getattr(self, "spec_combo", None),
            getattr(self, "engine_combo", None),
            getattr(self, "range_combo", None),  # RANGE (mo lai khi Tam dung: _refresh_run_buttons)
        ):
            if w is not None:
                w.configure(state=state)
        for cb in getattr(self, "_opt_checkbuttons", []):
            cb.configure(state=state)
        self._refresh_file_list()
        self._refresh_outfmt_state()  # 1.6.8.2

    def destroy(self):
        """Dong app: huy hen tu dich tiep + tat worker trinh duyet truoc
        khi huy cua so (khong de tien trinh worker song sot sau khi
        app thoat)."""
        # T5: thoat app -> tra may ve che do ngu binh thuong + go bieu tuong
        # thong bao (truoc moi buoc khac; khong bao gio raise).
        self._attn_shutdown()
        # (D) tu dich tiep: dong app -> dong bo lan cuoi (user dong giua dot = go
        # dang ky; Windows dang tat may = giu). Khong bao gio raise.
        self._ar_sync()
        try:
            self._cancel_auto_resume()
        except Exception:
            pass
        # OCRV: tat MOI llama-server (khong de tien trinh ~3 GB song sot sau app).
        self._vlm_call("shutdown_all")
        try:
            if getattr(self, "_g_tick_id", None):
                self.after_cancel(self._g_tick_id)
                self._g_tick_id = None
        except Exception:
            pass
        # fix45 (user 07:22) + GWIN: close_browser_worker() CHI NGAT ket noi o
        # CA 2 che do - trinh duyet that (CDP) va "Cua so rieng cua phan mem"
        # (worker WebView2 BEN, chay tach roi, app_window_worker.json). Cua so
        # Google o lai toi khi user tu dong; mo app lai thi gan lai
        # (tests/test_fix45 G4-G6, tests/test_gwin_persist A/C). KHONG doi
        # thanh shutdown(): shutdown chi dung truoc khi cap nhat (GWIN P3).
        try:
            self.translator.close_browser_worker()
        except Exception:
            pass
        # realfix C/D2 (realpc D2): dong bo nho dich tm.db (SQLite) - Windows
        # khoa file dang mo (WinError 32: khong xoa/di chuyen/go cai duoc thu
        # muc du lieu). Sau khi dong, TM tu mo lai neu luong nen con goi.
        try:
            self.translator.close_memory()
        except Exception:
            pass
        # realpc (Windows): hen after() con treo sau khi huy cua so -> Tcl bao
        # 'invalid command name ..._watch / ..._poll_queue' (lenh Python cua hen
        # da bi xoa cung widget). Huy MOI hen cua trinh thong dich nay truoc.
        self._destroying = True
        self._cancel_all_after()
        super().destroy()

    # ------------------------------------------------------------------ T5
    # Giu may thuc khi dang dich + bao xong / bao can ban (app/attention.py).
    # Moi lenh Win32 chi goi tu LUONG CHINH (SetThreadExecutionState gan voi luong).
    _ATTN_API = None  # test thay bang Win32 gia (tests/test_t5_attention.py)

    def _attn(self):
        a = getattr(self, "_attn_state", None)
        if a is None:
            from . import attention

            api = type(self)._ATTN_API
            if api is None:
                api = attention.default_api()
            a = self._attn_state = {
                "awake": attention.KeepAwake(api),
                "notify": attention.Notifier(api),
                "warned": set(),
                "last_attention": -1e9,
                "toast_after": None,
                "last": None,
            }
        return a

    def _attn_hwnd(self):
        try:
            return int(self.wm_frame(), 16) or self.winfo_id()
        except (tk.TclError, ValueError, TypeError):
            try:
                return self.winfo_id()
            except tk.TclError:
                return 0

    def _keep_awake_wanted(self):
        if not self.settings.get("keep_awake", True):
            return False
        if self._user_pause.is_set():
            return False  # Tam dung: may duoc ngu (user 22:56)
        lt = getattr(self, "_layout_thread", None)
        # Dot chua xong nhung app da HEN tu dich tiep (Google het cho / het han
        # muc) -> van giu thuc de may tu chay tiep (vd qua dem); Dung = huy hen = tha.
        return (self._job_active() or bool(lt is not None and lt.is_alive())
                or bool(getattr(self, "_auto_resume_after_id", None))
                or bool(getattr(self, "_ar_count_id", None))  # (D) tu dich tiep: dang dem nguoc
                or bool(getattr(self, "_sched_at", None)))  # 1.6.8: dang cho gio hen bat dau

    def _keep_awake_tick(self):
        """Goi moi 200 ms tu _poll_queue: giu / tha theo trang thai THAT cua dot."""
        self._ar_sync()  # (D) tu dich tiep
        try:
            a = self._attn()
            want = self._keep_awake_wanted()
            held = a["awake"].set(want)
            if want and not held and a["awake"].failed and "awake" not in a["warned"]:
                a["warned"].add("awake")
                self.log("ⓘ " + self.t("log_keep_awake_failed"))
        except Exception:  # noqa: BLE001
            pass

    def _attn_notify(self, kind, body=None, title=None):
        """Bao 1 su kien: done / partial (het dot - 1 lan/dot) hoac captcha /
        consent / error (can ban; cung loai cach nhau >= 90 s). Tra ket qua kenh."""
        try:
            a = self._attn()
            if kind in ("done", "partial", "password"):
                if getattr(self, "_attn_done_sent", False):
                    return None
                self._attn_done_sent = True
            else:
                now = time.monotonic()
                if now - a["last_attention"] < 90:
                    return None
                a["last_attention"] = now
            s = self.settings
            title = title or self.t("notify_title_" + kind)
            body = body or self.t("notify_body_" + kind)
            hwnd = self._attn_hwnd()
            res = a["notify"].notify(
                hwnd, kind, title, body, tip="SachDich Pro",
                sound=bool(s.get("notify_sound", True)), flash=bool(s.get("notify_flash", True)),
                toast=bool(s.get("notify_toast", True)),
            )
            a["last"] = (kind, title, body, res)
            if res.get("toast"):
                if a["toast_after"]:
                    try:
                        self.after_cancel(a["toast_after"])
                    except (tk.TclError, ValueError):
                        pass
                from .attention import TOAST_KEEP_MS

                a["toast_after"] = self.after(TOAST_KEEP_MS, lambda: a["notify"].remove_toast(hwnd))
            for ch in sorted(a["notify"].broken - a["warned"]):
                a["warned"].add(ch)
                self.log("ⓘ " + self.t("log_notify_failed_" + ch))
            return res
        except Exception:  # noqa: BLE001
            return None

    def _attn_batch_end(self, outs):
        """Het dot THAT (sau khi tu luu + tu mo): bao 1 lan cho ca dot."""
        st = getattr(self, "_attn_batch", None)
        if not st:
            return None
        self._attn_batch = None
        x, tot, part, err = st
        outs = [o for o in (outs or []) if o]
        _pw = list(getattr(self, "_attn_pw", None) or [])
        self._attn_pw = None
        if _pw:
            # FIXF-P (G3e-M5): cuoi dot bao ro file PDF con cho mat khau.
            _nm = os.path.basename(_pw[0])
            if part + err:
                # FIXG-P (G3f-m-n): CUNG dot con file loi / con phan chua dich ->
                # KHONG noi "Các file khác đã xong" va khong giau so file do: gop
                # 1 thong bao (mat khau + x file loi/con phan chua dich).
                _b = self.t("notify_body_password_partial" if len(_pw) == 1 else "notify_body_password_partial_n",
                            n=len(_pw), name=_nm, k=part + err)
            else:
                _b = self.t("notify_body_password", n=len(_pw), name=_nm) if len(_pw) == 1 else \
                    self.t("notify_body_password_n", n=len(_pw), name=_nm)
            return self._attn_notify("password", _b)
        if part + err:
            return self._attn_notify("partial", self.t("notify_body_partial", x=x, t=tot, p=part, e=err))
        body = self.t("notify_body_done", n=tot)
        _title = None
        _rg = getattr(self, "_attn_range", None)
        if _rg:
            # RANGE: dot theo khoang -> noi ro "xong khoang da chon", khong "xong" ca cuon
            from . import page_range as _PR

            _rl = self._range_limited_files()
            # FIXF-P (G3e-m1): nhieu file -> "... ở {n} file" (truoc day "(2)" = so
            # FILE doc nhu "trang 2"); tieu de toast noi ro "khoang trang".
            if len(_rl) == 1:
                body = self.t("notify_body_range_done", r=_PR.display(_rl[0][3]))
            else:
                body = self.t("notify_body_range_done_many", n=len(_rl))
            _title = self.t("notify_title_range_done")
        # 1.6.8.3 N2: thong bao Windows = CUNG dong ket qua (ten + dang + thu muc); bo cau "ảnh chưa lưu" cu
        # (anh nay da tu ghi file - cau do sai tu 1.6.8.1).
        _fin = getattr(self, "_finish_last_text", None)
        if _fin and outs:
            body += " " + _fin
        elif len(outs) == 1:
            body += " " + self.t("notify_saved_one", name=os.path.basename(outs[0]))
        elif outs:
            body += " " + self.t("notify_saved_many", n=len(outs))
        self._finish_last_text = None
        return self._attn_notify("done", body, title=_title)


    def _attn_shutdown(self):
        try:
            g = getattr(self, "_speed_gov", None)
            if g is not None:
                g.shutdown()  # P5: tra tien trinh ve Normal
        except Exception:  # noqa: BLE001
            pass
        try:
            a = getattr(self, "_attn_state", None)
            if a is None:
                return
            a["awake"].release()
            a["notify"].remove_toast(self._attn_hwnd())
        except Exception:  # noqa: BLE001
            pass

    def _build_attention_section(self, f, _wrap_self):
        """Cai dat > "Khi dich & khi xong": 1 o giu may thuc + 3 kenh bao + nut thu."""
        self._attn_frame = f
        row = 0
        self.keep_awake_var = tk.BooleanVar(value=bool(self.settings.get("keep_awake", True)))
        _fr, _lb, _cb = self._mk_check(f, self.t("chk_keep_awake"), self.keep_awake_var)
        _fr.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=2)
        _wrap_self(_lb)
        self.chk_keep_awake = _cb
        row += 1
        # (D) tu dich tiep sau mat dien / khoi dong lai (mac dinh BAT)
        self.auto_resume_reboot_var = tk.BooleanVar(value=bool(self.settings.get("auto_resume_reboot", True)))
        _fr, _lb, _cb = self._mk_check(f, self.t("chk_auto_resume_reboot"), self.auto_resume_reboot_var)
        _fr.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=2)
        _wrap_self(_lb)
        self.chk_auto_resume_reboot = _cb
        row += 1
        # 1.6.8.3 DON: 3 o (Phát tiếng / Nháy nút / Thông báo nhỏ) GOP -> 1 o "Báo khi xong hoặc khi cần bạn" (dieu khien
        # ca 3 khoa notify_*; BAT = thong bao noi + tieng nhu cu). BO: nut Thử thông báo, Báo sang điện thoại (ntfy),
        # biểu tượng khay / thu nhỏ xuống khay. "Tốc độ khi dịch" AN vao Nang cao. Khong them chuong CAPTCHA.
        self._notify_checks = []
        self.notify_any_var = tk.BooleanVar(value=any(bool(self.settings.get(k, True))
                                                      for k in ("notify_sound", "notify_flash", "notify_toast")))
        for key in ("notify_sound", "notify_flash", "notify_toast"):
            setattr(self, key + "_var", self.notify_any_var)  # 3 khoa cu theo 1 o
        _fr, _lb, _cb = self._mk_check(f, self.t("chk_notify_any"), self.notify_any_var)
        _fr.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=2)
        _wrap_self(_lb)
        self._notify_checks.append(_cb)







    def _save_settings_attention(self):
        for key in ("keep_awake", "notify_sound", "notify_flash", "notify_toast", "auto_resume_reboot"):
            v = getattr(self, key + "_var", None)
            if v is not None:
                self.settings[key] = bool(v.get())
        if not self.settings.get("auto_resume_reboot", True) and getattr(self, "_ar_count_id", None):
            self._ar_cancel()  # (D) tat tuy chon luc dang dem nguoc = huy

    # ------------------------------------------------------------------ P5
    # "Nhường máy" / "Toàn lực" (app/speed_mode.py). Moi lenh Win32 tu LUONG CHINH.
    _SPEED_API = None  # test: Win32 gia (tests/test_p5_speed.py)
    _SPEED_CLOCK = None  # test: ham tra time.struct_time (gio he thong gia)

    def _speed(self):
        g = getattr(self, "_speed_gov", None)
        if g is None:
            from . import speed_mode

            api = type(self)._SPEED_API
            if api is None:
                api = speed_mode.default_api()
            g = self._speed_gov = speed_mode.Governor(api, clock=type(self)._SPEED_CLOCK)
            self._speed_last_tick = -1e9
            try:
                speed_mode.install_launch_guard()  # trinh duyet / trinh xem file luon o Normal
            except Exception:  # noqa: BLE001
                pass
        return g

    def _speed_busy(self):
        lt = getattr(self, "_layout_thread", None)
        return bool(self._job_active() or (lt is not None and lt.is_alive()))

    def _speed_tick(self, force=False):
        """Goi moi 200 ms tu _poll_queue; tinh lai 1 lan/giay (doi gio he
        thong / qua nua dem / roi may deu tu dung o lan kiem ke tiep)."""
        try:
            from . import speed_mode

            now = time.monotonic()
            busy = self._speed_busy()
            # bat dau / het dot -> ap NGAY (khong cho lan kiem 1 s): dot ngan cung
            # chay o dung muc uu tien, het dot tra Normal ngay.
            if busy != getattr(self, "_speed_busy_last", None):
                force = True
            if not force and now - getattr(self, "_speed_last_tick", -1e9) < speed_mode.TICK_S:
                return None
            g = self._speed()
            self._speed_last_tick = now
            self._speed_busy_last = busy
            old = g.decision
            d = g.tick(self.settings, busy)
            if g.prio_failed and not getattr(self, "_speed_prio_warned", False):
                self._speed_prio_warned = True
                self.log("ⓘ " + self.t("log_speed_prio_failed"))
            if old is None or tuple(old) != tuple(d):
                if old is not None and old.mode != d.mode and self._speed_busy():
                    self.log("ⓘ " + self.t("log_speed_changed", mode=self._speed_detail_text(d).split(":", 1)[-1].strip()))
            return d
        except Exception:  # noqa: BLE001
            return None

    def _speed_decision(self, d=None):
        d = d if d is not None else getattr(getattr(self, "_speed_gov", None), "decision", None)
        if d is None:
            from . import speed_mode

            d = speed_mode.decide(self.settings, type(self)._SPEED_CLOCK() if type(self)._SPEED_CLOCK else None)
        return d


    def _speed_detail_text(self, d=None):
        d = self._speed_decision(d)
        if d.mode == "yield":
            return self.t("speed_badge_yield")
        if d.reason == "window":
            return self.t("speed_badge_full_until", t=d.until)
        if d.reason == "idle":
            return self.t("speed_badge_full_idle")
        return self.t("speed_badge_full")






    def _speed_mode_labels(self):
        from . import speed_mode

        return [(m, self.t("speed_menu_" + m)) for m in speed_mode.MODES]


    def _build_speed_section(self, f, row, _wrap_self):
        """Cai dat > "Khi dang dich & khi dich xong": toc do (gon: 4 hang)."""
        from . import speed_mode

        v = speed_mode.settings_view(self.settings)
        ttk.Label(f, text=self.t("lbl_speed")).grid(row=row, column=0, sticky="w", padx=6, pady=(6, 2))
        labels = self._speed_mode_labels()
        self.speed_mode_combo = ttk.Combobox(f, values=[lb for _m, lb in labels], state="readonly",
                                             width=max(len(lb) for _m, lb in labels) + 2)
        self.speed_mode_combo.set(dict(labels)[v["mode"]])
        self.speed_mode_combo.grid(row=row, column=1, columnspan=3, sticky="w", padx=6, pady=(6, 2))
        row += 1
        wf = ttk.Frame(f)
        wf.grid(row=row, column=0, columnspan=4, sticky="w", padx=(18, 6), pady=1)
        self.full_window_var = tk.BooleanVar(value=v["window_on"])
        self.chk_full_window = ttk.Checkbutton(wf, text=self.t("chk_full_window"), variable=self.full_window_var)
        self.chk_full_window.pack(side="left")
        self.full_from_entry = ttk.Entry(wf, width=6, justify="center")
        self.full_from_entry.insert(0, speed_mode.fmt_hhmm(v["from"]))
        self.full_from_entry.pack(side="left", padx=(4, 4))
        ttk.Label(wf, text=self.t("lbl_full_to")).pack(side="left")
        self.full_to_entry = ttk.Entry(wf, width=6, justify="center")
        self.full_to_entry.insert(0, speed_mode.fmt_hhmm(v["to"]))
        self.full_to_entry.pack(side="left", padx=(4, 0))
        row += 1
        self.full_idle_var = tk.BooleanVar(value=v["idle_on"])
        _fr, _lb, _cb = self._mk_check(f, self.t("chk_full_idle"), self.full_idle_var)
        _fr.grid(row=row, column=0, columnspan=4, sticky="we", padx=(18, 6), pady=1)
        _wrap_self(_lb)
        self.chk_full_idle = _cb
        row += 1
        hint = ttk.Label(f, text=self.t("hint_speed"), style="Muted.TLabel")
        hint.grid(row=row, column=0, columnspan=4, sticky="we", padx=(18, 6), pady=(2, 6))
        _wrap_self(hint)
        return row + 1

    def _apply_budget_suggestion(self):
        """1.6.9.3: ap goi y ngan sach hoc tu so chan vao o nhap +
        cai dat; user bam Luu cai dat nhu thuong de ghi ben."""
        sug = getattr(self, "_budget_suggestion", None)
        if not sug:
            return
        for attr, key in (("budget_session_entry", "session_chars"),
                          ("budget_day_entry", "day_chars")):
            ent = getattr(self, attr, None)
            if ent is not None and sug.get(key):
                ent.delete(0, "end")
                ent.insert(0, str(int(sug[key])))
        self.log("Đã điền ngân sách gợi ý từ sổ chặn: "
                 "%s ký tự/phiên, %s ký tự/ngày. Bấm LƯU CÀI ĐẶT để giữ."
                 % (sug.get("session_chars"), sug.get("day_chars")))

    def _save_settings_speed(self):
        """Gio sai / trung nhau -> GIU gia tri cu + noi ro (khong bao gio luu gio hong)."""
        from . import speed_mode

        cb = getattr(self, "speed_mode_combo", None)
        if cb is None:
            return
        inv = {lb: m for m, lb in self._speed_mode_labels()}
        mode = inv.get(cb.get())
        if mode:
            self.settings["speed_mode"] = mode
            v = getattr(self, "_speed_quick_var", None)
            if v is not None:
                v.set(mode)
        self.settings["full_power_window"] = bool(self.full_window_var.get())
        self.settings["full_power_idle"] = bool(self.full_idle_var.get())
        cur = speed_mode.settings_view(self.settings)
        old_a, old_b = speed_mode.fmt_hhmm(cur["from"]), speed_mode.fmt_hhmm(cur["to"])
        ra, rb = self.full_from_entry.get().strip(), self.full_to_entry.get().strip()
        a, b = speed_mode.parse_hhmm(ra), speed_mode.parse_hhmm(rb)
        err = None
        if a is None:
            err = self.t("err_speed_time", v=ra, old=old_a)
        elif b is None:
            err = self.t("err_speed_time", v=rb, old=old_b)
        elif a == b:
            err = self.t("err_speed_same", a=old_a, b=old_b)
        if err is None:
            self.settings["full_power_from"] = speed_mode.fmt_hhmm(a)
            self.settings["full_power_to"] = speed_mode.fmt_hhmm(b)
        else:
            self.log("⚠ " + err)
            try:
                messagebox.showwarning(self.t("lbl_speed"), err, parent=self)
            except tk.TclError:
                pass
        for e, val in ((self.full_from_entry, self.settings.get("full_power_from", old_a)),
                       (self.full_to_entry, self.settings.get("full_power_to", old_b))):
            try:
                e.delete(0, "end")
                e.insert(0, speed_mode.fmt_hhmm(speed_mode.parse_hhmm(val) or 0))
            except tk.TclError:
                pass
        self._speed_tick(force=True)
        return err

    def _cancel_all_after(self):
        """Huy moi hen after()/after_idle() con cho cua cua so nay (moi App =
        1 trinh thong dich Tcl rieng -> chi dung toi hen cua chinh no).
        Tra ve so hen da huy. Khong bao gio raise."""
        try:
            ids = self.tk.splitlist(self.tk.call("after", "info"))
        except Exception:
            return 0
        n = 0
        for aid in ids:
            try:
                # CHI huy hen o muc Tcl; KHONG dung after_cancel() vi no xoa lenh
                # Python khoi self - lenh do co the thuoc widget con (vd canvas
                # .after(_watch)) -> widget con destroy() bao "can't delete Tcl
                # command". Lenh cua widget duoc xoa khi chinh widget bi huy.
                self.tk.call("after", "cancel", aid)
                n += 1
            except Exception:
                pass
        return n

    def _on_close(self):
        """Dong app (A-22): dang dich -> hoi lai bang hop thoai rieng
        (nut 'Dong ung dung' / 'Tiep tuc dich', Esc = tiep tuc dich)."""
        if self.job_thread and self.job_thread.is_alive() and getattr(self, "_ar_session_end", False):
            # (D) tu dich tiep: Windows dang tat may -> khong hop thoai (chan tat may),
            # luu tien do co danh dau tu dich tiep roi dong; dang ky Run van giu.
            self._ar_session_ending()
            self.destroy()
            return
        if self.job_thread and self.job_thread.is_alive():
            if getattr(self, "_close_dialog", None) is not None:
                return
            dlg = tk.Toplevel(self)
            self._close_dialog = dlg
            dlg.title(self.t("close_confirm_title"))
            dlg.transient(self)
            dlg.resizable(False, False)
            ttk.Label(
                dlg, text=self.t("close_confirm_body"), wraplength=int(400 * self._ui_scale())
            ).pack(padx=16, pady=14)
            row = ttk.Frame(dlg)
            row.pack(fill="x", padx=16, pady=8)
            ttk.Button(
                row,
                text=self.t("close_confirm_continue"),
                command=self._close_dialog_cancel,
            ).pack(side="right", padx=4)
            ttk.Button(
                row,
                text=self.t("close_confirm_close"),
                style="Danger.TButton",
                command=self._close_dialog_confirm,
            ).pack(side="right", padx=4)
            self._place_dialog(dlg, 440, 150, 260)
            dlg.bind("<Escape>", lambda _e: self._close_dialog_cancel())
            dlg.protocol("WM_DELETE_WINDOW", self._close_dialog_cancel)
            try:
                dlg.grab_set()
            except tk.TclError:
                pass
            return
        _lt = getattr(self, "_layout_thread", None)
        if _lt is not None and _lt.is_alive():
            # 1.6.8.3 M5 (MAT FILE THAT 2026-12-11 09:00-09:19, userfb/LOST_OUTPUT_0900.md): chi con luong GHI FILE
            # (Xuat them / xuat cuoi dot) -> truoc day destroy() thang, luong daemon chet, KHONG file, KHONG Lich su,
            # KHONG log. Nay: hoi ro; mac dinh (Enter/Esc/nut X cua hop) = Cho ghi xong.
            self._show_close_export_dialog()
            return
        self.destroy()

    def _show_close_export_dialog(self):
        if getattr(self, "_close_dialog", None) is not None:
            return
        now = getattr(self, "_export_now_info", None) or {}
        f = now.get("f") or ""
        p, n = (now.get("page") or (0, 0))[:2]
        where = (" (" + self.t("net_page", i=p, n=n) + ")") if n else ""
        if not f:
            try:
                f = ", ".join(sorted(os.path.basename(x) for x in (getattr(self, "_exporting_srcs", None) or set())))
            except Exception:  # noqa: BLE001
                f = ""
        dlg = tk.Toplevel(self)
        self._close_dialog = dlg
        self._close_export_name = f
        dlg.title(self.t("close_export_title"))
        dlg.transient(self)
        dlg.resizable(False, False)
        ttk.Label(dlg, text=self.t("close_export_body", f=f, where=where),
                  wraplength=int(400 * self._ui_scale())).pack(padx=16, pady=14)
        row = ttk.Frame(dlg)
        row.pack(fill="x", padx=16, pady=8)
        b_wait = ttk.Button(row, text=self.t("close_export_wait"), command=self._close_export_wait)
        b_wait.pack(side="right", padx=4)
        ttk.Button(row, text=self.t("close_export_close"), style="Danger.TButton",
                   command=self._close_export_confirm).pack(side="right", padx=4)
        self._place_dialog(dlg, 440, 150, 260)
        dlg.bind("<Escape>", lambda _e: self._close_export_wait())
        dlg.bind("<Return>", lambda _e: self._close_export_wait())
        dlg.protocol("WM_DELETE_WINDOW", self._close_export_wait)
        try:
            b_wait.focus_set()
            dlg.grab_set()
        except tk.TclError:
            pass

    def _close_export_wait(self):
        self._close_dialog_cancel()
        try:
            self.set_status(self.t("close_export_waiting", f=getattr(self, "_close_export_name", "") or ""))
        except Exception:  # noqa: BLE001
            pass

    def _close_export_confirm(self):
        """M5: 'Đóng, bỏ file này' -> huy ghi sach (co huy cua luong xuat), 1 dong sachdich.log, roi dong."""
        self._close_dialog_cancel()
        f = getattr(self, "_close_export_name", "") or ""
        try:
            from .error_codes import log_event as _le

            _le("WARNING", "I-CLOSE-EXPORT", f"Dong ung dung khi dang ghi ban dich {f} - nguoi dung chon bo file, "
                "chua co file", {"file": f})
        except Exception:  # noqa: BLE001
            pass
        c = getattr(self, "_layout_cancel", None)
        if c is not None:
            c.set()
        _lt = getattr(self, "_layout_thread", None)
        t_end = time.monotonic() + 5.0
        while _lt is not None and _lt.is_alive() and time.monotonic() < t_end:
            _lt.join(0.1)
            try:
                self.update()
            except tk.TclError:
                break
        self.destroy()

    def _close_dialog_cancel(self):
        dlg = getattr(self, "_close_dialog", None)
        self._close_dialog = None
        if dlg is not None:
            dlg.destroy()

    def _close_dialog_confirm(self):
        dlg = getattr(self, "_close_dialog", None)
        self._close_dialog = None
        if dlg is not None:
            dlg.destroy()
        self.job_stop.set()
        self._vlm_call("cancel")  # OCRV: dong app -> cat request doc lai ngay
        self._translator_call("stop_online_wait")  # realfix D2: dong app -> lan cho Google ket thuc ngay
        # final2: dong app giua dot -> luu tien do de lan sau "Tiep tuc dich".
        try:
            if self.job_thread and self.job_thread.is_alive():
                self._save_resume_state()
        except Exception:
            pass
        self.destroy()

    # ------------------------------------------------------------ fix45 UI
    # ------------------------------------------------------------ OCRV: Kỹ nhất










    def _vlm_page_label(self, label):
        try:
            from . import ocr_vlm

            ocr_vlm.set_page(label)
        except Exception:  # noqa: BLE001
            pass

    def _vlm_call(self, name):
        try:
            ocr_vlm = _mod_if_loaded("ocr_vlm")  # 1.6.8.3: khong nap bo doc lai (llama) chi de tat/huy
            if ocr_vlm is None:
                return
            getattr(ocr_vlm, name)()
        except Exception:  # noqa: BLE001
            pass

    def _vlm_notify(self, key, kw):
        """Goi tu luong OCR (ocr_vlm) -> day vao hang doi GUI."""
        try:
            if key == "stage_ocr_vlm":  # nhan stage "Đang đọc lại cả trang bằng AI"
                self.job_queue.put(("stage", ("ocr_vlm", str((kw or {}).get("p") or ""), None)))
                return
            self.job_queue.put(("vlm_notice", (key, dict(kw or {}))))
        except Exception:  # noqa: BLE001
            pass

    def _vlm_on_notice(self, key, kw):
        """Moi lan lui / loi / sua chu cua bo doc lai: 1 cau, nhat ky + thanh trang thai."""
        kw = dict(kw or {})
        if "why" in kw:
            wk = "ocr_vlm_why_" + str(kw["why"])
            kw["why"] = self.t(wk) if wk in i18n.STRINGS["vi"] else str(kw["why"])
        try:
            msg = self.t(key, **kw)
        except Exception:  # noqa: BLE001
            msg = key
        self.log("ⓘ " + msg)
        self.set_status(msg)


    def _mk_check(self, parent, text, var):
        """Checkbox co chu tu xuong dong: ttk.Checkbutton KHONG ho tro
        wraplength nen dung Checkbutton khong chu + Label rieng; bam vao
        chu cung doi duoc checkbox. Tra (frame, label, checkbutton)."""
        fr = ttk.Frame(parent)
        cb = ttk.Checkbutton(fr, variable=var)
        cb.pack(side="left", anchor="n")
        lb = ttk.Label(fr, text=text)
        lb.pack(side="left", anchor="w", fill="x", expand=True)
        lb.bind("<Button-1>", lambda _e, v=var: v.set(not v.get()))
        return fr, lb, cb

    # ------------------------------------------------------------------ SAVE
    # "Lưu & mở kết quả" (user 2026-11-26 22:46-22:48). Logic thuan o
    # app/save_open.py; o day chi noi GUI (Tk chi o luong chinh).
    def _src_initialdir(self):
        """Hop chon file nguon mo o thu muc lan truoc (con ton tai)."""
        d = str(self.settings.get("last_open_dir") or "")
        return d if d and os.path.isdir(d) else None

    def _remember_src_dir(self, paths, is_dir=False):
        try:
            p = list(paths)[0]
        except (IndexError, TypeError):
            return
        d = p if is_dir else os.path.dirname(p)
        if d and os.path.isdir(d) and d != self.settings.get("last_open_dir"):
            self.settings["last_open_dir"] = d
            config.save_settings(self.settings)  # FIXC: khong ghi khi settings chua doc duoc

    def _save_where_text(self):
        from . import save_open

        m = save_open.save_mode_of(self.settings)
        if m == "fixed":
            d = str(self.settings.get("output_dir") or "").strip() or config.EXPORTS_DIR
            return self.t("save_sum_fixed", d=d if len(d) <= 44 else d[:18] + "…" + d[-24:])
        return self.t("save_sum_" + m)

    def _refresh_save_summary(self):
        lb = getattr(self, "_save_summary", None)
        if lb is None:
            return
        from . import save_open

        txt = self.t(
            "save_sum",
            where=self._save_where_text(),
            after=self.t("after_sum_" + save_open.open_after_of(self.settings)),
        )
        try:
            lb.configure(text="· " + txt)
        except tk.TclError:
            pass

    def _goto_save_settings(self):
        """Nut "Doi…" tren the Ket qua: mo Cai dat dung nhom "Luu & mo ket qua"."""
        try:
            self.nb.select(self.tab_settings)
            self.update_idletasks()
            sec = getattr(self, "_save_section", None)
            c = getattr(self, "_settings_canvas", None)
            if sec is not None and c is not None:
                h = max(1, sec.master.winfo_height())
                c.yview_moveto(max(0.0, (sec.winfo_y() - 8) / h))
            rb = getattr(self, "save_loc_radios", None)
            if rb:
                rb[0].focus_set()
        except tk.TclError:
            pass


    # ------------------------------------------------ 1.6.8.9 lane B
    def _on_export_preset(self, _event=None):
        """Chon mau xuat -> cap nhat tom tat xem truoc + dong bo o Word/
        cong tac nen (luu khi bam Luu cai dat). Khong doi "Xuat ra:"."""
        from . import book1689 as BK

        cb = getattr(self, "export_preset_combo", None)
        if cb is None or cb.current() < 0:
            return
        name = BK.PRESET_ORDER[cb.current()]
        lb = getattr(self, "export_preset_summary", None)
        if lb is not None:
            lb.configure(text=BK.preset_summary(name))
        p = BK.EXPORT_PRESETS[name]
        if name != "none":
            for attr, val in (("word_paper_combo", self.t("word_paper_" + p["paper"])),
                              ("word_size_combo", str(p["font_size"])),
                              ("word_spacing_combo",
                               self.t("word_spacing_" + p["line_spacing"].replace(".", "_")))):
                c = getattr(self, attr, None)
                if c is not None:
                    try:
                        c.set(val)
                    except Exception:  # noqa: BLE001
                        pass
            v = getattr(self, "compress_scan_var", None)
            if v is not None:
                v.set(bool(p["compress"]))

    def _merge_chapters_dialog(self):
        """Gop nhieu PDF chuong thanh 1 sach lien tuc roi them vao hang
        doi dich (trang da dich dung lai bo nho, khong dich lai)."""
        from . import book1689 as BK

        files = filedialog.askopenfilenames(
            title="Chọn các file PDF chương để gộp (thứ tự theo tên file)",
            initialdir=self._src_initialdir(), filetypes=[("PDF", "*.pdf")])
        if not files or len(files) < 2:
            if files:
                messagebox.showinfo("Gộp chương", "Cần chọn ít nhất 2 file PDF chương.")
            return
        try:
            plan = BK.plan_merge(list(files))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Gộp chương", _safe_err_box(e, self._lang, ctx="export"))
            return
        lines = [f"• {f['title']}: {f['pages']} trang" for f in plan["files"]]
        msg = ("Gộp thành 1 sách liên tục theo thứ tự:\n" + "\n".join(lines)
               + f"\n\nTổng {plan['total_pages']} trang"
               + (f", {plan['dup_pages']} trang trùng nhau (đã dịch thì dùng lại bộ nhớ, không dịch lại)"
                  if plan["dup_pages"] else "")
               + ".\nMỗi chương có trang ngăn + mục lục. File gộp sẽ được thêm vào hàng đợi dịch.")
        if not messagebox.askyesno("Gộp chương thành 1 sách", msg):
            return
        first = plan["files"][0]["path"]
        out = os.path.join(os.path.dirname(first), "Sach-gop.pdf")
        try:
            rep = BK.merge_pdfs(list(files), out, separator=True)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Gộp chương", _safe_err_box(e, self._lang, ctx="export"))
            return
        self.add_paths([rep["path"]], sort=False)
        self.log(f"Đã gộp {len(rep['chapters'])} chương, {rep['total_pages']} trang "
                 f"(+ trang ngăn) thành {os.path.basename(rep['path'])}; "
                 f"{rep['dup_pages']} trang trùng dùng lại bộ nhớ dịch.")
        self.set_status(f"Đã gộp thành {os.path.basename(rep['path'])} — bấm Dịch để dịch cả sách.")

    def _split_book_dialog(self):
        """Tach sach thanh tung chuong (theo muc luc, khong co thi nhap
        khoang trang) roi them cac chuong vao hang doi dich dan."""
        from tkinter import simpledialog

        from . import book1689 as BK

        p = filedialog.askopenfilename(
            title="Chọn sách PDF để tách thành chương",
            initialdir=self._src_initialdir(), filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        try:
            chapters, total = BK.plan_split(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Tách chương", _safe_err_box(e, self._lang, ctx="export"))
            return
        ranges = ""
        if len(chapters) < 2:
            ranges = simpledialog.askstring(
                "Tách chương",
                f"Sách {total} trang không có mục lục chương. Nhập khoảng trang "
                "mỗi chương cách nhau bằng dấu chấm phẩy, vd: 1-20; 21-45; 46-70",
                parent=self)
            if not ranges:
                return
            try:
                chapters, total = BK.plan_split(p, ranges)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Tách chương", _safe_err_box(e, self._lang, ctx="export"))
                return
        lines = [f"• {t}: trang {a}–{b}" for t, a, b in chapters[:20]]
        if len(chapters) > 20:
            lines.append(f"… và {len(chapters) - 20} chương nữa")
        if not messagebox.askyesno(
                "Tách sách thành chương",
                f"Tách {os.path.basename(p)} ({total} trang) thành "
                f"{len(chapters)} chương:\n" + "\n".join(lines)
                + "\n\nCác chương được thêm vào hàng đợi, dịch dần từng chương "
                  "(ngân sách ngày vẫn tự dừng/tiếp)."):
            return
        out_dir = os.path.join(os.path.dirname(p),
                               os.path.splitext(os.path.basename(p))[0] + "-chuong")
        try:
            rep = BK.split_pdf(p, out_dir, ranges)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Tách chương", _safe_err_box(e, self._lang, ctx="export"))
            return
        n = self.add_paths([f["path"] for f in rep["files"]])
        self.log(f"Đã tách thành {len(rep['files'])} chương trong {out_dir} "
                 f"({n} chương vào hàng đợi dịch dần).")
        self.set_status(f"Đã tách {len(rep['files'])} chương — bấm Dịch để dịch dần từng chương.")

    def _compress_pdf_dialog(self):
        """Nen anh quet trong 1 PDF da dich thanh ban nhe de gui (file goc
        giu nguyen, ban nen la file moi -nhe.pdf)."""
        from . import book1689 as BK

        p = filedialog.askopenfilename(
            title="Chọn PDF đã dịch để nén ảnh quét (bản nhẹ để gửi)",
            initialdir=self._src_initialdir(), filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        dst = BK._unique(os.path.splitext(p)[0] + "-nhe.pdf")
        self.set_status("Đang nén ảnh quét…")
        self.update_idletasks()
        rep = BK.compress_scan_pdf(p, dst)
        if rep.get("ok"):
            msg = (f"Đã nén {rep['images_changed']} ảnh quét: "
                   f"{rep['before'] / 1048576:.1f} MB → {rep['after'] / 1048576:.1f} MB "
                   f"(giảm {rep['saved_pct']}%). Giữ nguyên lớp chữ + chỗ vàng.\n{dst}")
            self.log(msg)
            messagebox.showinfo("Nén ảnh quét", msg)
        else:
            try:
                if os.path.exists(dst):
                    os.remove(dst)
            except OSError:
                pass
            messagebox.showinfo(
                "Nén ảnh quét",
                "Không nén thêm được (" + (rep.get("reason") or "ảnh đã vừa") +
                "). File gốc giữ nguyên.")

    def _figure_refs_dialog(self):
        """Kiem Hinh/Bang duoc nhac co ton tai/dung trang khong; bam dup
        dong lech/thieu de nhay toi trang nhac (dat o Trang:)."""
        from . import book1689 as BK

        pdfs = [f for f in (getattr(self, "files", None) or [])
                if file_kind(f) == "pdf"]
        p = pdfs[0] if pdfs else filedialog.askopenfilename(
            title="Chọn sách PDF để kiểm tra Hình/Bảng",
            initialdir=self._src_initialdir(), filetypes=[("PDF", "*.pdf")])
        if not p:
            return
        try:
            rep = BK.check_figure_refs(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Kiểm tra Hình/Bảng",
                                 _safe_err_box(e, self._lang, ctx="export"))
            return
        win = tk.Toplevel(self)
        win.title(f"Hình/Bảng trong {os.path.basename(p)}")
        win.transient(self)
        rows = []  # (trang nhay, dong chu)
        for it in rep["missing"]:
            ten = "Bảng" if it["kind"] == "table" else "Hình"
            rows.append((it["mention_pages"][0],
                         f"THIẾU: {ten} {it['num']} được nhắc ở trang "
                         f"{', '.join(map(str, it['mention_pages']))} "
                         "nhưng không thấy chú thích"))
        for it in rep["duplicates"]:
            ten = "Bảng" if it["kind"] == "table" else "Hình"
            rows.append((it["caption_pages"][0],
                         f"TRÙNG: {ten} {it['num']} có chú thích ở nhiều "
                         f"trang {', '.join(map(str, it['caption_pages']))}"))
        for it in rep["captions"]:
            ten = "Bảng" if it["kind"] == "table" else "Hình"
            rows.append((it["caption_pages"][0],
                         f"OK: {ten} {it['num']} ở trang "
                         f"{', '.join(map(str, it['caption_pages']))}"
                         + (f", nhắc ở trang {', '.join(map(str, it['mention_pages']))}"
                            if it["mention_pages"] else ", chưa thấy nhắc trong chữ")))
        if not rows:
            rows = [(1, "Không thấy Hình/Bảng nào được nhắc trong lớp chữ "
                        f"({rep['pages_with_text']}/{rep['pages']} trang có chữ; "
                        "sách scan chưa OCR thì không kiểm được bằng cách này).")]
        lb = tk.Listbox(win, width=92, height=min(24, len(rows)))
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for _pg, line in rows:
            lb.insert("end", line)
        ttk.Label(win, text=f"{len(rep['captions'])} hình/bảng có chú thích · "
                            f"{len(rep['missing'])} thiếu · "
                            f"{len(rep['duplicates'])} trùng số. "
                            "Bấm đúp một dòng để nhảy tới trang đó.",
                  style="Muted.TLabel").pack(pady=(0, 8))

        def _jump(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            pg = rows[sel[0]][0]
            self._range_set_box(str(pg))
            self.set_status(f"Đã đặt ô Trang: = {pg} (trang PDF) để xem/dịch/xuất.")
            win.destroy()

        lb.bind("<Double-Button-1>", _jump)

    def _figure_labels_dialog(self):
        """1.6.9.0 (4)+(5): danh sach nhan hinh con thieu (giu goc +
        vang) kem trang/khung, bam dup nhay toi trang; kem cac trang
        da xoay chinh thang truoc Lens (goc do that)."""
        from . import core1690_b as _c1690

        reps = _c1690.figure_reports()
        missing = _c1690.missing_figure_labels()
        rows = []  # (trang nhay hoac None, dong chu)
        for rep in reps:
            rows.append((rep.get("page"), rep.get("summary_vi") or ""))
        for it in missing:
            pg = it.get("page")
            bb = it.get("bbox") or [0, 0, 0, 0]
            rows.append((pg,
                         f"THIẾU nhãn: “{it.get('text') or ''}”"
                         + (f" ở trang {pg}" if pg else "")
                         + f" (khung {bb[0]:.0f},{bb[1]:.0f}–"
                           f"{bb[2]:.0f},{bb[3]:.0f} trên hình) — "
                         + str(it.get("reason_vi") or "")))
        for rep in _c1690.deskew_reports():
            rows.append((rep.get("page"), rep.get("summary_vi") or ""))
        if not rows:
            rows = [(None, "Chưa có hình nào được kiểm nhãn trong phiên "
                           "này. Dịch/xuất một sách có hình, nhãn nào "
                           "chưa dịch được sẽ hiện ở đây (giữ gốc + "
                           "tô vàng, không mất chữ).")]
        win = tk.Toplevel(self)
        win.title("Nhãn hình còn thiếu")
        win.transient(self)
        lb = tk.Listbox(win, width=96, height=min(24, len(rows)))
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for _pg, line in rows:
            lb.insert("end", line)
        total = sum(int(r.get("total") or 0) for r in reps)
        done = sum(int(r.get("translated") or 0) for r in reps)
        ttk.Label(win, text=f"Nhãn hình đã dịch {done}/{total} · "
                            f"còn thiếu {len(missing)} (giữ gốc + vàng). "
                            "Bấm đúp một dòng có trang để nhảy tới trang đó.",
                  style="Muted.TLabel").pack(pady=(0, 8))

        def _jump(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            pg = rows[sel[0]][0]
            if pg:
                self._range_set_box(str(pg))
                self.set_status(
                    f"Đã đặt ô Trang: = {pg} (trang PDF) để xem chỗ vàng.")
                win.destroy()

        lb.bind("<Double-Button-1>", _jump)
        return win

    def _compare_export_dialog(self):
        """Kiem ban xuat so goc (trang/doan/hinh/bang), bam dup dong lech
        de nhay toi trang do."""
        from . import book1689 as BK

        pdfs = [f for f in (getattr(self, "files", None) or [])
                if file_kind(f) == "pdf"]
        src = pdfs[0] if pdfs else filedialog.askopenfilename(
            title="Chọn file gốc", initialdir=self._src_initialdir(),
            filetypes=[("PDF/Word", "*.pdf *.docx")])
        if not src:
            return
        out = self._delivered_file_for(src) if pdfs else None
        if not out or not os.path.exists(out):
            out = filedialog.askopenfilename(
                title="Chọn bản xuất để so với gốc",
                initialdir=os.path.dirname(src),
                filetypes=[("PDF/Word", "*.pdf *.docx")])
        if not out:
            return
        try:
            rep = BK.compare_export(src, out)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Kiểm tra bản xuất",
                                 _safe_err_box(e, self._lang, ctx="export"))
            return
        win = tk.Toplevel(self)
        win.title(f"Bản xuất so với gốc — {os.path.basename(out)}")
        win.transient(self)
        rows = [(x["page"] or 1, x["text"]) for x in rep["issues"]] or [
            (1, f"✓ Khớp gốc: {rep['out']} (gốc {rep['src']}).")]
        lb = tk.Listbox(win, width=92, height=min(20, len(rows)))
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for _pg, line in rows:
            lb.insert("end", line)
        ttk.Label(win, text="Bấm đúp một dòng lệch để nhảy tới trang đó.",
                  style="Muted.TLabel").pack(pady=(0, 8))

        def _jump(_e=None):
            sel = lb.curselection()
            if sel:
                self._range_set_box(str(rows[sel[0]][0]))
                self.set_status(f"Đã đặt ô Trang: = {rows[sel[0]][0]}.")
                win.destroy()

        lb.bind("<Double-Button-1>", _jump)

    def _build_save_section(self, f, _hint, _wrap_self):
        """Nhom "Luu & mo ket qua" trong Cai dat (chi tiet DUY NHAT o day; man
        chinh chi hien lua chon dang dung + nut Doi…)."""
        from . import save_open

        self._save_section = f
        row = 0
        ttk.Label(f, text=self.t("lbl_save_to")).grid(row=row, column=0, sticky="nw", padx=6, pady=4)
        self.save_loc_var = tk.StringVar(value=save_open.save_mode_of(self.settings))
        r1 = ttk.Radiobutton(f, text=self.t("save_beside"), value="beside_source", variable=self.save_loc_var)
        r1.grid(row=row, column=1, columnspan=3, sticky="w", padx=6, pady=(4, 0))
        row += 1
        fr = ttk.Frame(f)
        fr.grid(row=row, column=1, columnspan=3, sticky="we", padx=6)
        r2 = ttk.Radiobutton(fr, text=self.t("save_fixed"), value="fixed", variable=self.save_loc_var)
        r2.pack(side="left")
        self.outdir_entry = ttk.Entry(fr, width=40)
        self.outdir_entry.pack(side="left", fill="x", expand=True, padx=4)
        _od = str(self.settings.get("output_dir") or "")
        # Thu muc exports noi bo cua app (an trong AppData) khong phai cho de
        # user tim ban dich -> goi y Documents\SachDich cho "Thu muc co dinh".
        self.outdir_entry.insert(0, save_open.documents_dir() if save_open.is_default_exports_dir(_od) else _od)
        ttk.Button(fr, text=self.t("btn_browse"), command=self._browse_outdir).pack(side="left")
        row += 1
        r3 = ttk.Radiobutton(f, text=self.t("save_ask"), value="ask", variable=self.save_loc_var)
        r3.grid(row=row, column=1, columnspan=3, sticky="w", padx=6, pady=(0, 2))
        self.save_loc_radios = [r1, r2, r3]
        row += 1
        _hint(f, row, "hint_save")
        row += 1
        ttk.Label(f, text=self.t("lbl_open_after")).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        self.open_after_combo = ttk.Combobox(
            f, values=[self.t("open_after_" + k) for k in save_open.OPEN_AFTER], state="readonly", width=44
        )
        self.open_after_combo.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        self.open_after_combo.set(self.t("open_after_" + save_open.open_after_of(self.settings)))
        row += 1
        # 1.6.8.3 DON: BO "Mở bằng: (chọn chương trình)" - mo bang chuong trinh mac dinh cua Windows (open_with="").
        # 1.6.8.2: "Xuất ra:" - CUNG 3 khoa voi combo man chinh (1 nguon, dong bo 2 chieu)
        self._set_outfmt_combos = {}
        for _k, _lk in (("pdf", "lbl_out_kind_pdf"), ("image", "lbl_out_kind_image"), ("office", "lbl_out_kind_office")):
            ttk.Label(f, text=self.t(_lk)).grid(row=row, column=0, sticky="w", padx=6, pady=2)
            _cb = ttk.Combobox(f, state="readonly", width=44,
                               values=[self._outfmt_label(_k, v, True) for v in _KIND_FORMATS[_k]])
            _cb.set(self._outfmt_label(_k, out_format_of(self.settings, _k), True))
            _cb.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=2)
            self._set_outfmt_combos[_k] = _cb
            row += 1
        _hint(f, row, "hint_out_format")
        row += 1
        # 1.6.8.9: mau xuat theo muc dich, ngay duoi "Xuat ra:" (khong doi
        # dinh dang cung nhu goc) + tom tat xem truoc truoc khi xuat.
        from . import book1689 as _BK

        ttk.Label(f, text="Mẫu xuất theo mục đích:").grid(
            row=row, column=0, sticky="w", padx=6, pady=2)
        self.export_preset_combo = ttk.Combobox(
            f, state="readonly", width=44,
            values=[_BK.EXPORT_PRESETS[k]["label"] for k in _BK.PRESET_ORDER])
        self.export_preset_combo.current(
            _BK.PRESET_ORDER.index(_BK.preset_of(self.settings)))
        self.export_preset_combo.grid(row=row, column=1, columnspan=2,
                                      sticky="w", padx=6, pady=2)
        self.export_preset_combo.bind("<<ComboboxSelected>>",
                                      self._on_export_preset)
        row += 1
        self.export_preset_summary = ttk.Label(
            f, text=_BK.preset_summary(_BK.preset_of(self.settings)),
            style="Muted.TLabel")
        self.export_preset_summary.grid(row=row, column=1, columnspan=3,
                                        sticky="we", padx=6, pady=(0, 4))
        _wrap_self(self.export_preset_summary)

    def _build_word_look(self, f, row, _hint):
        """1.6.8.3 DON: "Tuỳ chỉnh Word" AN vao Cai dat > Nang cao (truoc o nhom Luu & mo). Tra ve hang ke tiep."""
        # 1.6.8.2 D1 (0b (j)(k)(l)): kieu chu / co / gian dong / kho giay cua file Word + bang thuat ngu, bang lieu cuoi file
        from . import word_extras as _WX

        ttk.Label(f, text=self.t("lbl_word_look")).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        _wl = ttk.Frame(f)
        _wl.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        self.word_font_combo = ttk.Combobox(_wl, values=list(_WX.FONT_CHOICES), state="readonly", width=16)
        _cf = self.settings.get("word_font")
        self.word_font_combo.set(_cf if _cf in _WX.FONT_CHOICES else "Times New Roman")
        self.word_font_combo.pack(side="left")
        self._word_size_vals = [self.t("word_size_default")] + [str(z) for z in _WX.SIZE_CHOICES if z]
        self.word_size_combo = ttk.Combobox(_wl, values=self._word_size_vals, state="readonly", width=12)
        try:
            _z = int(self.settings.get("word_font_size") or 0)
        except (TypeError, ValueError):
            _z = 0
        self.word_size_combo.set(str(_z) if _z in _WX.SIZE_CHOICES and _z else self._word_size_vals[0])
        self.word_size_combo.pack(side="left", padx=(6, 0))
        row += 1
        ttk.Label(f, text=self.t("lbl_word_page")).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        _wp = ttk.Frame(f)
        _wp.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        self.word_spacing_combo = ttk.Combobox(
            _wp, values=[self.t("word_spacing_" + k.replace(".", "_")) for k in _WX.SPACING_CHOICES],
            state="readonly", width=18)
        _ls = str(self.settings.get("word_line_spacing") or "default")
        _ls = _ls if _ls in _WX.SPACING_CHOICES else "default"
        self.word_spacing_combo.set(self.t("word_spacing_" + _ls.replace(".", "_")))
        self.word_spacing_combo.pack(side="left")
        self.word_paper_combo = ttk.Combobox(
            _wp, values=[self.t("word_paper_" + k) for k in _WX.PAPER_CHOICES], state="readonly", width=18)
        _pp = str(self.settings.get("word_paper") or "default")
        self.word_paper_combo.set(self.t("word_paper_" + (_pp if _pp in _WX.PAPER_CHOICES else "default")))
        self.word_paper_combo.pack(side="left", padx=(6, 0))
        row += 1
        self.word_gloss_var = tk.BooleanVar(value=bool(self.settings.get("word_glossary_table")))
        self.word_dose_var = tk.BooleanVar(value=bool(self.settings.get("word_dose_table")))
        _wt = ttk.Frame(f)
        _wt.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=2)
        ttk.Checkbutton(_wt, text=self.t("chk_word_glossary"), variable=self.word_gloss_var).pack(side="left")
        ttk.Checkbutton(_wt, text=self.t("chk_word_dose"), variable=self.word_dose_var).pack(side="left", padx=(12, 0))
        row += 1
        _hint(f, row, "hint_word_look")
        return row + 1

    def _save_settings_word_look(self):
        """0b (j)(k)(l): luu kieu file Word. Chua mo Cai dat (khong co o chon) -> giu nguyen."""
        from . import word_extras as _WX

        c = getattr(self, "word_font_combo", None)
        if c is not None and c.get() in _WX.FONT_CHOICES:
            self.settings["word_font"] = c.get()
        c = getattr(self, "word_size_combo", None)
        if c is not None:
            v = c.get()
            self.settings["word_font_size"] = int(v) if v.isdigit() and int(v) in _WX.SIZE_CHOICES else 0
        c = getattr(self, "word_spacing_combo", None)
        if c is not None:
            for k in _WX.SPACING_CHOICES:
                if c.get() == self.t("word_spacing_" + k.replace(".", "_")):
                    self.settings["word_line_spacing"] = k
        c = getattr(self, "word_paper_combo", None)
        if c is not None:
            for k in _WX.PAPER_CHOICES:
                if c.get() == self.t("word_paper_" + k):
                    self.settings["word_paper"] = k
        for key, attr in (("word_glossary_table", "word_gloss_var"), ("word_dose_table", "word_dose_var")):
            v = getattr(self, attr, None)
            if v is not None:
                self.settings[key] = bool(v.get())



    def _save_settings_saveopen(self):
        from . import save_open

        v = getattr(self, "save_loc_var", None)
        if v is not None and v.get() in save_open.SAVE_MODES:
            if v.get() == "fixed" and not str(self.settings.get("output_dir") or "").strip():
                self.settings["output_dir"] = save_open.documents_dir()
                try:
                    self.outdir_entry.insert(0, self.settings["output_dir"])
                except tk.TclError:
                    pass
            self.settings["save_location"] = v.get()
        c = getattr(self, "open_after_combo", None)
        if c is not None:
            for k in save_open.OPEN_AFTER:
                if c.get() == self.t("open_after_" + k):
                    self.settings["open_after"] = k
        for _k, _cb in (getattr(self, "_set_outfmt_combos", None) or {}).items():
            try:
                _v = _cb.get()
                for _val in _KIND_FORMATS[_k]:
                    if _v == self._outfmt_label(_k, _val, True):
                        set_out_format(self.settings, _val, kind=_k)
            except tk.TclError:
                pass
        self._refresh_outfmt_state()
        self.after(300, self._reconcile_outputs)
        self._save_settings_word_look()
        if getattr(self, "open_with_combo", None) is not None:
            i = getattr(self, "_open_with_idx", 0)
            ch = getattr(self, "_open_with_choices", None) or []
            self.settings["open_with"] = ch[i][1] if 0 <= i < len(ch) else ""
        self._refresh_save_summary()

    def _save_note_text(self, note):
        if not note:
            return ""
        why = self.t("save_why_" + str(note.get("reason") or "readonly"))
        if not note.get("used"):
            return self.t("save_nowhere", wanted=note.get("wanted") or "?", why=why)
        return self.t("save_fallback", wanted=note.get("wanted") or "?", why=why, used=note["used"])

    def _report_save_note(self, note):
        if not note:
            return
        msg = self._save_note_text(note)
        self.set_status(msg)
        self.log("⚠ " + msg)

    def _plan_output(self, path, ext=None, from_thread=False):
        """(duong dan ban dich MOI, note) theo "Luu ban dich vao" - kiem ghi
        duoc + du cho, lui + bao 1 dong, ten khong trung (khong ghi de)."""
        from . import save_open

        lang = (getattr(self, "_job_opts", None) or {}).get("dst_lang") or "vi"
        dst, note = save_open.plan_output(path, self.settings, lang=lang, ext=ext, ask_dir=self._job_ask_dir)
        if note:
            msg = self._save_note_text(note)
            if isinstance(getattr(self, "_job_save_notes", None), dict):
                self._job_save_notes[msg] = True
            if from_thread:
                self.job_queue.put(("log", "⚠ " + msg))
            else:
                self._report_save_note(note)
        return dst, note

    def _precheck_save(self, resume=False):
        """PHONG LOI TRUOC KHI DICH: che do "Hoi moi lan" -> hoi thu muc 1 lan
        cho ca dot (Huy = khong dich); kiem moi thu muc dich ghi duoc + du cho;
        khong duoc -> lui + bao 1 dong; khong cho nao ghi duoc -> bao, KHONG dich."""
        from . import save_open

        self._job_is_resume = bool(resume)
        if not resume or not isinstance(getattr(self, "_job_save_notes", None), dict):
            self._job_save_notes = {}  # cau "da lui thu muc" -> nhac lai o dong ket qua
        if not resume:
            self._stuck_n, self._stuck_prev = 0, None
            self._upg_n, self._upg_prev, self._upg_ran = 0, None, False
            self._m3_retry_n = 0  # 1.6.8.2 (UNDERSTAND §8): dot moi do user bam -> dem lai so lan tu thu lai (3)
            self._job_outputs = []
            self._auto_export_pending = None
            self._auto_exported = {}
            self._office_pdf_prev = {}  # FIXLIVE L1c
            self._made = {}  # 1.6.8.2: file da giao cua DOT NAY (lam them khi doi "Xuất ra")
            self._target_spec = {}
            self._spec_done = {}
        mode = save_open.save_mode_of(self.settings)
        if mode == "ask":
            # Tu dich tiep / nang cap (resume) KHONG bat hop thoai khi user vang
            # mat: dung thu muc da chon cua dot; chua co -> canh file goc.
            if not resume:
                first = self.files[0] if self.files else None
                d = filedialog.askdirectory(
                    title=self.t("dlg_ask_outdir"),
                    initialdir=os.path.dirname(first) if first else None,
                )
                if not d:
                    self.set_status(self.t("save_ask_cancel"))
                    return False
                self._job_ask_dir = d
        elif not resume:
            self._job_ask_dir = None
        seen = set()
        dirs_files = {}
        for f in self.files:
            if not f.lower().endswith((".pdf",) + OFFICE_FILE_EXTS):
                continue  # anh: ket qua hien trong app, khong ghi file
            want = save_open.preferred_dir(f, self.settings, self._job_ask_dir)
            key = os.path.normcase(os.path.abspath(want))
            if key in seen:
                continue
            seen.add(key)
            d, note = save_open.resolve_dir(f, self.settings, self._job_ask_dir)
            if d is None:
                self._modal_or_notice(messagebox.showerror, self.t("set_sec_save"), self._save_note_text(note))
                return False
            self._report_save_note(note)
            if note:
                self._job_save_notes[self._save_note_text(note)] = True
            dirs_files.setdefault(d, []).append(f)
        # HARDEN G5: uoc dung luong ca dot (PDF scan / Ky nhat / song ngu) theo
        # thu muc luu THAT + thu muc du lieu; thieu -> bao ro, KHONG bat dau.
        try:
            from . import disk_budget
            from .warn_i18n import for_user

            for d, fs in dirs_files.items():
                fp = []
                for f in fs:
                    try:
                        n = pdf_page_count(f) if f.lower().endswith(".pdf") else 1
                    except Exception:  # noqa: BLE001 - PDF ma hoa: uoc theo kich thuoc
                        n = None
                    try:
                        sz = os.path.getsize(f)
                    except OSError:
                        sz = 0
                    fp.append((f, n or max(1, sz // (600 * 1024)), None))
                dk = disk_budget.check_job(fp, d, config.BASE_DIR,
                                           best=self.settings.get("ocr_read_mode") == "best",
                                           dual=bool(getattr(self, "bilingual_var", None) and self.bilingual_var.get()))
                if not dk.get("ok"):
                    self._modal_or_notice(messagebox.showwarning, self.t("disk_low_title"),
                                          for_user(dk.get("msg", ""), self._lang))
                    return False
        except Exception:  # noqa: BLE001 - khong doc duoc dung luong -> khong chan
            pass
        return True

    def _end_export_phase(self):
        """1.6.8.3 N1: het pha ghi: dong 'Đang xuất' -> 'Đã lưu' CHI khi file ban dich CO tren dia, nguoc lai bo nhan."""
        self._export_phase = False
        _lt = getattr(self, "_layout_thread", None)
        if _lt is None or not _lt.is_alive():
            self._exporting_srcs = set()  # X3: het ghi -> mo khoa Xuat them / ✕
        try:
            self._refresh_run_buttons()
        except Exception:  # noqa: BLE001
            pass
        ph = getattr(self, "_file_phase", None) or {}
        for f, v in list(ph.items()):
            if v == FILE_PHASE_EXPORTING:
                try:
                    has = self._output_path_for(f) is not None
                except Exception:  # noqa: BLE001
                    has = False
                if has:
                    ph[f] = FILE_PHASE_SAVED
                elif f in (getattr(self, "_export_cancelled_srcs", None) or set()):
                    # FIX-GREAL K2b (G-REAL 12/12: Dung han giua luc ghi -> dong file hien 'Xong · có chỗ cần soát'
                    # du khong co file) -> 'Đã dừng'
                    ph[f] = FILE_PHASE_STOPPED
                else:
                    ph.pop(f, None)
        try:
            self._refresh_file_list()
        except Exception:  # noqa: BLE001
            pass

    def _has_export_work(self, only=None):
        """1.6.8.3 N1: True khi cuoi dot con file sach PDF / anh CAN GHI ra dia (cung bo loc voi _after_job_outputs:
        da dich duoc it nhat 1 trang, khong loi, chua ghi o dot nay). Khong ghi gi, khong hoi gi."""
        done = getattr(self, "_auto_exported", None) or {}
        lay = getattr(self, "layout_var", None) is not None and self.layout_var.get()
        for f in (only if only is not None else (getattr(self, "_job_files", None) or list(self.files))):
            low = str(f).lower()
            if f in done or not ((lay and low.endswith(".pdf")) or low.endswith(self._IMAGE_EXTS)):
                continue
            if self.file_statuses.get(f) in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR):
                continue
            if f in (getattr(self, "_skip_files", None) or set()):
                continue
            if any(p.get("source") == f and str(p.get("trans") or "").strip() for p in self.pages):
                return True
        return False

    def _after_job_outputs(self, only=None):
        """Dot xong DU (khong Dung, khong trang loi): ghi ban dich PDF giu bo
        cuc cho moi PDF cua dot theo "Luu ban dich vao" roi tu mo 1 lan.
        File da tu ghi trong dot nay (vd dot tu dich tiep / nang cap) khong ghi
        lai lan 2 - nang cap ban do di qua PendingUpgrades (ghi dung file do)."""
        from . import save_open

        if not getattr(self, "_job_ran", False):
            return  # "done" khong den tu dot dich that (vd chi hien thi) -> khong ghi gi
        _lt = getattr(self, "_layout_thread", None)
        # 1.6.8.2 (PC reg 2026-12-08): luot "lam them" (reconcile) da xong luong nhung "layout_done" CUA NO con trong
        # hang doi -> neu dot nay dat _auto_export_pending truoc, layout_done cua reconcile se "nuot" danh sach do (file
        # cua dot nay khong vao Lich su / khong tu mo). Cho ca luc do. Gioi han 240 lan x 500 ms (2 phut) - khong lap mai.
        _busy = (_lt is not None and _lt.is_alive()) or getattr(self, "_reconcile_run", False)
        if _busy and int(getattr(self, "_ajo_defer_n", 0) or 0) < 240:
            # 1.6.8.2: dang co 1 luot xuat khac (vd lam them dinh dang sau khi doi "Xuất ra") -> cho xong roi moi xuat
            # dot nay (2 luong xuat cung luc dung chung ban ghi cau truc <ten>.sdstruct.json -> Word loi).
            self._ajo_defer_n = int(getattr(self, "_ajo_defer_n", 0) or 0) + 1
            self.after(500, lambda: self._after_job_outputs(only))
            return
        self._ajo_defer_n = 0
        self._reconcile_run = False
        self._job_ran = False
        # Thanh trang thai luc het dot co the dang noi dieu QUAN TRONG (doan can
        # kiem tra ky hieu y khoa, doan dich offline + tu thu lai...). Cau "Dang
        # xuat" / "Da luu va mo" NOI THEM vao sau, khong de mat cau do.
        self._status_keep = self.status_var.get().strip()
        done = getattr(self, "_auto_exported", None)
        if done is None:
            done = self._auto_exported = {}
        pdfs = []
        _skip = getattr(self, "_skip_files", None) or set()
        _cands = [f for f in (only if only is not None else (getattr(self, "_job_files", None) or list(self.files)))
                  if f not in _skip]  # 1.6.8.3 K2/K3: Dung han -> chi file DA XONG; file da bo (✕) -> khong ghi
        if getattr(self, "layout_var", None) is not None and self.layout_var.get():
            for f in _cands:
                if not f.lower().endswith(".pdf") or f in done:
                    continue
                if self.file_statuses.get(f) in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR):
                    continue
                if not any(p.get("source") == f and str(p.get("trans") or "").strip() for p in self.pages):
                    continue  # file khong co trang nao dich duoc trong dot -> khong ghi file rong
                if not os.path.exists(f):
                    msg = self.t("save_src_gone", name=os.path.basename(f))
                    self.set_status(msg)
                    self.log("⚠ " + msg)
                    continue
                pdfs.append(f)
        # 1.6.8.1 (R0): file ANH -> luon tu ghi ban dich PDF giu bo cuc (+ anh dich cung dinh dang)
        # qua duong PDF scan (khong phu thuoc o "giu bo cuc" vi anh khong co dinh dang ra nao khac).
        for f in _cands:
            if not str(f).lower().endswith(self._IMAGE_EXTS) or f in done or f in pdfs:
                continue
            if self.file_statuses.get(f) in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR):
                continue
            if not any(p.get("source") == f and str(p.get("trans") or "").strip() for p in self.pages):
                continue
            if not os.path.exists(f):
                msg = self.t("save_src_gone", name=os.path.basename(f))
                self.set_status(msg)
                self.log("⚠ " + msg)
                continue
            pdfs.append(f)
        if (pdfs and save_open.save_mode_of(self.settings) == "ask" and not self._job_ask_dir
                and not getattr(self, "_job_is_resume", False)):
            # user doi sang "Hoi moi lan" GIUA dot -> hoi bay gio (file chua xuat).
            d = filedialog.askdirectory(
                title=self.t("dlg_ask_outdir"), initialdir=os.path.dirname(pdfs[0])
            )
            self._job_ask_dir = d or None
            if not d:
                # 1.6.8.3 N5 (S5): Huy hop chon thu muc -> NOI RO chua luu (truoc: im lang, khong file nao).
                msg = self.t("save_ask_cancel_after")
                self.set_status(msg)
                self.log("⚠ " + msg)
                self.progress_label.config(text=msg)
                self._end_export_phase()
                return
        # 1.6.8.2 "Xuất ra:": moi file CHUP lua chon cua loai no NGAY LUC NAY (buoc xuat cua file) -> spec rieng;
        # doi lua chon sau luc nay -> file da xong duoc lam them (_reconcile_outputs), khong doi giua chung 1 file.
        targets = self._plan_spec_targets(pdfs, {f: None for f in pdfs}, done=done)
        if targets:
            self._auto_export_pending = [d for _s, d in targets]
            # 1.6.8.3 N3: dong nhat ky theo DANG that (PDF giu bo cuc / Word / anh / PDF gop), khong ghi cung "PDF".
            _fmts = []
            for _s, _d in targets:
                _sp = (getattr(self, "_target_spec", None) or {}).get(_d) or {}
                for _x in ([_d] if not _sp.get("cache_pdf") else []) + [_sp.get("word_dst"), _sp.get("word_bi_dst")]:
                    if _x:
                        _lab = out_kind_label(_x, _s)
                        if _lab not in _fmts:
                            _fmts.append(_lab)
            self.log(self.t("log_auto_export", n=len(targets), fmt=", ".join(_fmts) or "PDF"))
            self.set_status(self._with_kept_status(self.t("status_layout")))
            # N1: thanh tien do bat dau lai cho pha GHI (chay theo trang da ghi - "export_progress").
            self._export_phase = True
            self._job_flag_n = 0
            try:
                if self._progress_indeterminate:
                    self.progress.stop()
                    self._progress_indeterminate = False
                self.progress.configure(mode="determinate", maximum=1, value=0)
                self.progress_label.config(text=self.t("status_layout"))
            except (tk.TclError, AttributeError):
                pass
            # Lane A 15/12: resume pha ghi (phase="export") -> cache-only.
            _resume_co = {s for s, _d in targets
                          if s in (getattr(self, "_resume_export_cache_only", None) or set())}
            self._resume_export_cache_only = set()
            self._run_layout_export(targets, cache_only_srcs=_resume_co or None)
        else:
            self._resume_export_cache_only = set()
            self._auto_open_outputs(list(self._job_outputs))
            self.after(300, self._reconcile_outputs)  # vd file Office da xong ma user doi "Xuất ra" trong luc dich

    def _cache_out_dir(self, sub):
        import uuid as _uuid

        d = os.path.join(config.BASE_DIR, "cache", sub, _uuid.uuid4().hex[:12])
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
        return d

    def _plan_spec_targets(self, srcs, want_map, done=None):
        """Lap (src, dst) + spec cho sach PDF / anh. want_map[src] = tap dinh dang CAN LAM (None = theo lua chon
        hien tai). dst = file giao (PDF / anh) hoac PDF NGUON o cache app khi user khong chon file do.
        Anh can PDF -> 1 ke hoach GOP chung (1 anh = 1 PDF; 2+ anh = 1 PDF gop, ten tu nhien)."""
        from . import image_pdf as _ipx
        from . import save_open

        specs = getattr(self, "_target_spec", None)
        if specs is None:
            specs = self._target_spec = {}
        targets = []
        merge_srcs = []
        for f in srcs:
            kind = file_kind(f)
            want = want_map.get(f)
            if want is None:
                want = wanted_formats(self.settings, kind)
            spec = {"kind": kind, "want": set(want), "planned": []}
            if kind == "pdf":
                if "pdf" in want:
                    dst, _n = self._plan_output(f, ext=".pdf")
                    if dst is None:
                        continue
                else:
                    cd = self._cache_out_dir("word_only")
                    dst = os.path.join(cd, os.path.splitext(os.path.basename(f))[0] + ".pdf")
                    spec["cache_pdf"] = True
                for fmt, ext in (("word", ".docx"), ("word_bi", ".song-ngu.docx")):
                    if fmt in want:
                        wd, _n = self._plan_output(f, ext=ext)
                        if wd is not None:
                            spec[fmt + "_dst"] = wd
                            spec["planned"].append(wd)
                if "pdf_bi" in want and "pdf" not in want:
                    spec["move_bi"] = True  # PDF mono o cache -> ban song ngu chuyen ra cho luu
            else:  # anh
                if "img" in want and _ipx.same_format_ok(f):
                    dst, _n = self._plan_output(f, ext=_ipx.preferred_ext(f))
                    if dst is None:
                        continue
                elif "img" in want:  # GIF / nhieu khung: khong ve lai anh duoc -> PDF (R0 du phong)
                    dst, _n = self._plan_output(f, ext=".pdf")
                    if dst is None:
                        continue
                    spec["img_is_pdf"] = True
                else:
                    cd = self._cache_out_dir("img_pdf")
                    dst = os.path.join(cd, os.path.splitext(os.path.basename(f))[0] + ".pdf")
                    spec["cache_pdf"] = True
                if "pdf" in want:
                    merge_srcs.append(f)
                    spec["merge"] = True
            specs[dst] = spec
            targets.append((f, dst))
            if done is not None:
                done[f] = dst
        # 1.6.8.2 (parent muc 17): 1 PDF gop / THU MUC anh nguon ("Thêm thư mục" co thu muc con -> moi thu muc 1 file),
        # ten = <ten thu muc>-<ngon ngu>.pdf o cho luu cua anh dau; trung ten -> danh so (khong ghi de).
        groups = {}
        for f in merge_srcs:
            groups.setdefault(os.path.normcase(os.path.dirname(os.path.abspath(f))), []).append(f)
        for _k, grp in groups.items():
            ordered = sorted(grp, key=natural_key)
            mdst, _n = self._plan_output(ordered[0], ext=".pdf")
            if mdst is not None and len(ordered) > 1:
                save_open.release(mdst)
                folder = os.path.basename(os.path.dirname(os.path.abspath(ordered[0]))) or "anh"
                lang = (getattr(self, "_job_opts", None) or {}).get("dst_lang") or "vi"
                mdst = save_open.unique_path(os.path.join(os.path.dirname(mdst), f"{folder}-{lang}.pdf"))
            plan = {"dst": mdst, "srcs": list(ordered), "items": {}}
            for s0, d0 in targets:
                if s0 in grp:
                    specs[d0]["merge_plan"] = plan
        return targets

    def _finish_auto_export(self, dsts, payload):
        from . import save_open

        for d in dsts:
            save_open.release(d)
        # 1.6.8.2: moi dich -> DUNG cac file da giao (theo "Xuất ra:") do luong xuat ghi lai (_delivered).
        _dl = getattr(self, "_delivered", None) or {}
        _sd = getattr(self, "_spec_done", None) or {}
        outs, n_ok = [], 0
        for d0 in dsts:
            d = self._real_out.get(d0, d0)  # HARDEN G4: ten da rut
            _f = _dl.pop(d0, None)
            if _f is None:
                _f = [] if (_sd.get(d0) or {}).get("cache_pdf") else [d]
            files = [x for x in _f if x and os.path.exists(x)]
            if files:
                n_ok += 1
            outs.extend(files)
        if n_ok < len(dsts):
            # Ghi khong du -> hien bao cao xuat (loi khong duoc im lang).
            _miss = [d0 for d0 in dsts if not any(os.path.exists(x) for x in ([self._real_out.get(d0, d0)]))]
            if _miss and not getattr(self, "_export_fail_told", False):
                self._notify_export_failed(_miss, self.t("export_fail_see_report"))
            self._export_fail_told = False
            self._open_layout_done_dialog(payload, written=n_ok, wanted=len(dsts))  # UIC E7
        self._job_outputs = list(dict.fromkeys(list(self._job_outputs) + outs))
        self._auto_open_outputs(self._job_outputs)

    def _notify_export_failed(self, dsts, why):
        """1.6.8.3 N5 (S4): loi ghi file -> 1 dong + 1 thong bao loai loi: 'Chưa ghi được bản dịch: tên — lý do'."""
        names = ", ".join(os.path.basename(str(d)) for d in (dsts or [])[:3]) or "?"
        if len(dsts or []) > 3:
            names += f" (+{len(dsts) - 3})"
        msg = self.t("export_fail", name=names, why=str(why or "").strip() or "?")
        self._export_fail_told = True
        self.set_status(msg)
        self.log("⚠ " + msg)
        try:
            self.progress_label.config(text=msg)
        except (tk.TclError, AttributeError):
            pass
        try:
            self._attn_notify("error", msg, title=self.t("notify_title_export_fail"))
        except Exception:  # noqa: BLE001
            pass
        return msg

    def _open_output(self, path, saved=False):
        """Mo 1 ban dich theo "Mo bang" (chuong trinh da chon khong con -> mac
        dinh Windows + bao 1 dong). Loi -> bao 1 dong, tra False."""
        from . import save_open

        try:
            _how, note = save_open.open_file(
                path, self.settings.get("open_with", ""), _default=lambda p: open_path(p)
            )
        except FileNotFoundError:
            msg = self.t("open_file_gone", name=os.path.basename(path))
            self.set_status(msg)
            self.log("⚠ " + msg)
            return False
        except Exception as e:  # noqa: BLE001
            msg = self.t("open_failed", e=_safe_err(e), path=path)
            self.set_status(msg)
            self.log("⚠ " + msg)
            return False
        msg = self.t("result_saved_opened" if saved else "queue_opened", name=os.path.basename(path))
        if note == "program_missing":
            msg += " — " + self.t("open_prog_missing")
            self.log("⚠ " + msg)
        self.set_status(msg)
        return True

    def _auto_open_outputs(self, outs):
        """Khi dich xong: mo 1 LAN cho ca dot (khong bat hang loat cua so).
        Dot phai lui thu muc luu -> dong ket qua nhac lai ly do (khong de cau
        bao luc bat dau bi cau "Dang dich" de mat)."""
        try:
            self._auto_open_outputs_inner(outs)
        finally:
            if [o for o in outs if o]:
                self.set_status(self._with_kept_status(self.status_var.get()))
            self._status_keep = ""
            notes = list((getattr(self, "_job_save_notes", None) or {}).keys())
            if notes and [o for o in outs if o]:
                cur = self.status_var.get()
                extra = " — ".join(n for n in notes if n not in cur)
                if extra:
                    self.set_status(cur + " — " + extra if cur else extra)
            _ad_batch = getattr(self, "_attn_batch", None)
            _ad_pw = list(getattr(self, "_attn_pw", None) or [])
            self._attn_batch_end(outs)  # T5: bao xong 1 lan cho ca dot
            if _ad_batch:
                self._history_record(outs)  # 1.6.8: lich su ban dich
            self._trial_finish()  # 1.6.8.4 trim: khong con ngu/tat may sau khi xong

    def _with_kept_status(self, msg):
        keep = (getattr(self, "_status_keep", "") or "").strip()
        for _gen in (self.t("status_layout"), self.t("status_done"), self.t("status_saved_short")):
            if keep.startswith(_gen):
                keep = keep[len(_gen):].lstrip(" ·—")  # 1.6.8.3: bo cau chung chung, giu phan luu y phia sau
        if keep in (self.t("status_done"), self.t("status_layout"), self.t("status_ready")):
            keep = ""  # cau chung chung -> khong noi them
        if not keep or keep in msg:
            return msg
        return keep + " · " + msg if msg else keep

    def _finish_notice_text(self, ex):
        """1.6.8.3 N2 (S2/T7): 1 dong ket qua: 'Đã lưu: tên (dạng) — thư mục'; nhieu file gom theo dang:
        'Đã lưu 3 file: 2 PDF giữ bố cục, 1 Word — thư mục'. + 'còn N chỗ tô vàng' + ghi chu (vd thieu Office)."""
        _sm = getattr(self, "_deliv_src", None) or {}

        def _src_of(o):
            return _sm.get(os.path.normcase(os.path.abspath(o)))

        dirs = list(dict.fromkeys(os.path.dirname(o) for o in ex))
        where = dirs[0] if len(dirs) == 1 else self.t("finish_many_dirs", n=len(dirs))
        if len(ex) == 1:
            msg = self.t("finish_saved_one", name=os.path.basename(ex[0]), fmt=out_kind_label(ex[0], _src_of(ex[0])),
                         d=where)
        else:
            cnt = {}
            for o in ex:
                lab = out_kind_label(o, _src_of(o))
                cnt[lab] = cnt.get(lab, 0) + 1
            groups = ", ".join(f"{n} {lab}" for lab, n in cnt.items())
            msg = self.t("finish_saved_many", n=len(ex), groups=groups, d=where)
        try:
            k = int(getattr(self, "_job_flag_n", 0) or 0)
            k += sum(int(p.get("failed_paras") or 0) for p in self.pages if p.get("office"))
        except (TypeError, ValueError):
            k = 0
        if k > 0:
            msg += self.t("finish_flagged", n=k)
        for note in list(getattr(self, "_finish_notes", None) or []):
            if note and note not in msg:
                msg += " · " + note
        return msg

    def _show_finish_bar(self, ex):
        """1.6.8.3 N2: 2 nut nho 'Mở file' / 'Mở thư mục' canh dong trang thai cho ket qua vua luu (an khi dot moi)."""
        self._finish_paths = list(ex or [])
        bar = getattr(self, "_finish_bar", None)
        if bar is None:
            try:
                parent = self._status_label.master
                bar = self._finish_bar = ttk.Frame(parent)
                ttk.Button(bar, text=self.t("btn_finish_open_file"), command=self._finish_open_file).pack(side="left", padx=2)
                ttk.Button(bar, text=self.t("btn_finish_open_folder"), command=self._finish_open_folder).pack(side="left", padx=2)
            except Exception:  # noqa: BLE001
                self._finish_bar = None
                return
        try:
            if self._finish_paths:
                bar.pack(side="left", before=self._status_label, padx=(6, 0))
            else:
                bar.pack_forget()
        except tk.TclError:
            pass

    def _hide_finish_bar(self):
        self._finish_paths = []
        bar = getattr(self, "_finish_bar", None)
        if bar is not None:
            try:
                bar.pack_forget()
            except tk.TclError:
                pass

    def _finish_open_file(self):
        ex = [o for o in (getattr(self, "_finish_paths", None) or []) if os.path.exists(o)]
        if not ex:
            self.set_status(self.t("queue_no_output"))
            return
        self._open_output(ex[0], saved=True)

    def _finish_open_folder(self):
        from . import save_open

        ex = [o for o in (getattr(self, "_finish_paths", None) or []) if os.path.exists(o)]
        if not ex:
            self.set_status(self.t("queue_no_output"))
            return
        try:
            save_open.open_folder(ex[0], _default=lambda p: open_path(p))
        except Exception as e:  # noqa: BLE001
            self.set_status(self.t("open_failed", e=_safe_err(e), path=ex[0]))

    def _auto_open_outputs_inner(self, outs):
        from . import save_open

        outs = [o for o in outs if o]
        if not outs:
            return
        ex = [o for o in outs if os.path.exists(o)]
        if not ex:
            msg = self.t("open_file_gone", name=os.path.basename(outs[-1]))
            self.set_status(msg)
            self.log("⚠ " + msg)
            return
        # 1.6.8.3 N1: dong file co ban dich tren dia -> "Đã lưu"; thanh tien do 100% CHI luc nay.
        _sm = getattr(self, "_deliv_src", None) or {}
        _have = {os.path.normcase(os.path.abspath(o)) for o in ex}
        for f in list(self.files):
            op = (getattr(self, "_output_paths", None) or {}).get(f)
            if (op and os.path.normcase(os.path.abspath(op)) in _have) or f in _sm.values():
                self._set_file_phase(f, FILE_PHASE_SAVED)
        try:
            # AUDIT 1.6.8.4: chi 100% khi MOI file du kien deu co tren dia;
            # 1 file xong + 1 file loi truoc day van hien "100% — Đã lưu".
            if len(ex) >= len(outs):
                self.progress["value"] = self.progress["maximum"]
                self.progress_label.config(text="100% — " + self.t("status_saved_short"))
            else:
                self.progress_label.config(
                    text=self.t("status_saved_partial", x=len(ex), n=len(outs)))
            _db = getattr(self, "_deferred_batch", None)
            if _db:
                self.batch_label.config(text=_db)
                self._deferred_batch = None
        except (tk.TclError, AttributeError):
            pass
        msg = self._finish_notice_text(ex)
        self._finish_last_text = self._finish_shown_text = msg  # shown: giu lai cho Mo file / test
        self._show_finish_bar(ex)
        last = ex[-1]
        how = save_open.open_after_of(self.settings)
        opened = False
        if how == "file":
            _srcs = {_sm.get(os.path.normcase(os.path.abspath(o)), o) for o in ex}
            if len(ex) == 1 or len(_srcs) == 1:
                # 1.6.8.2: 1 file goc ra 2 dinh dang -> mo file DAU cua lua chon.
                opened = self._open_output(ex[0], saved=True)
                self.set_status(msg)
                self.log(msg)
                return
        if how in ("file", "folder"):
            try:
                save_open.open_folder(last, _default=lambda p: open_path(p))
                opened = True
            except Exception as e:  # noqa: BLE001
                m2 = self.t("open_failed", e=_safe_err(e), path=last)
                self.log("⚠ " + m2)
                msg += " · " + m2
        self.set_status(msg)
        self.log(msg)
        return opened

    def _save_copy(self):
        """"Luu ban sao o cho khac…": SAO CHEP ban dich da luu (khong di chuyen;
        nang cap N3 / PendingUpgrades van theo file goc da luu, khong theo ban sao)."""
        from . import save_open

        cands = ([self._selected_file] if self._selected_file else []) + [
            f for f in self.files if f != self._selected_file
        ]
        out = next((o for o in (self._output_path_for(f) for f in cands) if o), None)
        if not out:
            messagebox.showinfo(self.t("btn_save_copy"), self.t("queue_no_output"))
            return None
        init = str(self.settings.get("last_copy_dir") or "")
        p = filedialog.asksaveasfilename(
            title=self.t("dlg_save_copy"),
            initialdir=init if os.path.isdir(init) else save_open.documents_dir().rsplit(os.sep, 1)[0],
            initialfile=os.path.basename(out),
            defaultextension=os.path.splitext(out)[1],
        )
        if not p:
            return None
        try:
            dst = save_open.copy_to(out, p)
        except Exception as e:  # noqa: BLE001
            msg = self.t("open_failed", e=_safe_err(e), path=out)
            self.set_status(msg)
            self.log("⚠ " + msg)
            return None
        self.settings["last_copy_dir"] = os.path.dirname(dst)
        config.save_settings(self.settings)
        msg = self.t("save_copy_done", path=dst)
        self.set_status(msg)
        self.log(msg)
        return dst

    def _bind_undo(self, w):
        """G9: Ctrl+Z hoan tac, Ctrl+Y / Ctrl+Shift+Z lam lai (ca khi bat Caps)."""

        def _undo(_e=None):
            try:
                w.edit_undo()
            except tk.TclError:
                pass  # het lich su -> khong lam gi
            return "break"

        def _redo(_e=None):
            try:
                w.edit_redo()
            except tk.TclError:
                pass
            return "break"

        def _z_upper(e):
            return _redo() if (e.state & 0x1) else _undo()  # Shift -> lam lai; Caps Lock -> hoan tac

        w.bind("<Control-z>", _undo)
        w.bind("<Control-Z>", _z_upper)
        w.bind("<Control-y>", _redo)
        w.bind("<Control-Y>", _redo)

    def _open_result_file(self):
        """Nut 'Mo file da dich' (fix45): mo file dich cua file dang chon,
        khong co thi file dich dau tien trong hang doi. Chua co -> bao ro."""
        cands = []
        if self._selected_file:
            cands.append(self._selected_file)
        cands.extend(f for f in self.files if f not in cands)
        for f in cands:
            out = self._output_path_for(f)
            if out:
                return self._open_output(out)  # SAVE: theo "Mo bang"
        gone = next((self._output_paths[f] for f in cands if self._output_paths.get(f)), None)
        if gone:
            # SAVE: ban dich DA LUU nhung user xoa / di chuyen -> noi ro, khong
            # bao chung chung "chua co ban dich".
            msg = self.t("open_file_gone", name=os.path.basename(gone))
            self.set_status(msg)
            self.log("⚠ " + msg)
            return False
        messagebox.showinfo(self.t("btn_open_result"), self.t("queue_no_output"))
        return False

    # -- thoi gian con lai (fix45: tien do = trang X/Y + % + con bao lau)
    def _eta_text(self, done, total):
        """Uoc luong thoi gian con lai tu toc do that cua dot hien tai.
        Chua du du lieu (moi bat dau / <5 s) -> chuoi rong."""
        now = time.monotonic()
        st = getattr(self, "_eta_state", None)
        if st is None or done < st[1] or total != st[2] or done == 0:
            self._eta_state = (now, done, total)
            return ""
        t0, d0, _tot = st
        elapsed = now - t0
        if done <= d0 or elapsed < 5 or done >= total:
            return ""
        left = elapsed / (done - d0) * (total - done)
        mins = int(left // 60)
        if mins < 1:
            t = self.t("eta_lt1m")
        elif mins < 60:
            t = self.t("eta_min", m=mins)
        else:
            t = self.t("eta_hm", h=mins // 60, m=mins % 60)
        return self.t("eta_left", t=t)

    # -- hang Google Dich tren cua so chinh (fix45, user 07:24/07:25)
    _GOOGLE_MODES = ("default", "app_window", "real_profile")

    def _google_default_label(self):
        """Nhan lua chon 'trinh duyet mac dinh' kem ten trinh duyet that
        cua may (vd 'Google Chrome'); mac dinh la Firefox/khong ho tro ->
        noi ro dung Edge. Phat hien 1 lan, khong bao gio raise."""
        lbl = getattr(self, "_g_default_lbl", None)
        if lbl is not None:
            return lbl
        try:
            from . import system_browser

            info, note = system_browser.resolve_browser("default")
            name = getattr(info, "name", None)
        except Exception:
            info, note, name = None, "", None
        # Mac dinh cua may la Firefox (khong nhan Chromium) -> noi THANG ten
        # no: "Firefox chua ho tro — dung Microsoft Edge" (E4).
        dflt = None
        if name and note:
            try:
                from . import system_browser

                d = system_browser.detect_default_browser()
                if d is not None and not d.chromium and d.name:
                    dflt = d.name
            except Exception:
                dflt = None
        if name and dflt:
            # Ten ngan cho vua combo: "Microsoft Edge" -> "Edge".
            short = name[len("Microsoft "):] if name.startswith("Microsoft ") else name
            lbl = self.t("g_mode_default_unsupported", default=dflt, name=short)
        elif name and note:
            lbl = self.t("g_mode_default_fallback", name=name)
        elif name:
            lbl = self.t("g_mode_default", name=name)
        else:
            lbl = self.t("g_mode_default_unknown")
        self._g_default_lbl = lbl
        return lbl

    def _google_mode_label(self, key):
        if key == "app_window":
            return self.t("g_mode_app")
        if key == "real_profile":
            return self.t("g_mode_real")
        return self._google_default_label()

    def _google_mode_key(self, label):
        for k in self._GOOGLE_MODES:
            if label == self._google_mode_label(k):
                return k
        return "default"

    def _google_current_mode(self):
        k = self.settings.get("google_browser") or "default"
        return k if k in self._GOOGLE_MODES else "default"

    def _google_main_modes(self):
        """Cua so chinh chi 2 lua chon don gian; che do ho so Chrome hang
        ngay (Nang cao) chi hien them khi dang duoc chon trong Cai dat."""
        modes = ["default", "app_window"]
        if self._google_current_mode() == "real_profile":
            modes.append("real_profile")
        return modes

    def _sync_google_combos(self):
        cur = self._google_current_mode()
        c = getattr(self, "google_mode_combo", None)
        if c is not None:
            labels = [self._google_mode_label(k) for k in self._google_main_modes()]
            self._g_combo_want = min(46, max(len(x) for x in labels) + 2)
            c.configure(values=labels, width=self._g_combo_want)
            c.set(self._google_mode_label(cur))
            self._fit_google_combo()
        a = getattr(self, "google_mode_adv_combo", None)
        if a is not None:
            a.set(self._google_mode_label(cur))

    def _ui_scale(self):
        """He so phong chu that (1.0 = 96 dpi, 1.25 = Windows 125%): dung de
        noi rong hop thoai co kich thuoc pixel co dinh (fix45 E6 - do that:
        o 125% nut 'Plus tard'/'Fermer l'application' bi cat)."""
        try:
            return max(1.0, float(self.tk.call("tk", "scaling")) / (96 / 72))
        except (tk.TclError, ValueError):
            return 1.0

    def _place_dialog(self, win, base_w, min_h, max_h, center=True):
        """Dat hop: rong = base_w x he so phong (>= noi dung), cao = theo noi
        dung trong [min_h, max_h], khong bao gio vuot man hinh."""
        # Nen hop = nen the (surface): truoc day Toplevel xam mac dinh lo
        # ra quanh nhan/nut ttk trang (anh chup fix45 E8).
        try:
            win.configure(bg=self._palette()["surface"])
        except (tk.TclError, KeyError):
            pass
        win.update_idletasks()
        sc = self._ui_scale()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = int(max(base_w * sc, win.winfo_reqwidth()))
        w = min(w, sw - 20)
        h = int(max(min_h, min(max_h * sc, win.winfo_reqheight() + 8)))
        h = min(h, sh - 80)
        try:
            x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2) if center else 20
            y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 2) if center else 20
            x = max(0, min(x, sw - w))
            y = max(0, min(y, sh - 40 - h))
            win.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            win.geometry(f"{w}x{h}")
        return w, h

    def _fit_google_combo(self, _event=None):
        """fix45 E6 + TRIAGE1: combo "Mo o" chi rong toi da phan con trong cua
        hang -> nut "Mo cua so Google Dich" (ben phai) KHONG BAO GIO bi cat chu.
        Do bang PIXEL voi DUNG font cua combo (truoc day dem ky tu theo
        TkTextFont: tren Windows TkTextFont = Segoe UI 9 con combo = Segoe UI 10
        -> combo rong hon tinh toan ~2 px/ky tu -> CI Windows fr 125% nut bi cat
        req=301 w=221). Combo da o muc toi thieu ma van chat -> nut dung nhan
        ngan "Mo Google Dich" (cung lenh); du cho thi tra lai nhan day du."""
        c = getattr(self, "google_mode_combo", None)
        row = getattr(self, "_run_row2", None)
        btn = getattr(self, "btn_open_google", None)
        if c is None or row is None:
            return
        try:
            rw = row.winfo_width()
            if rw < 200:
                return
            import tkinter.font as _tkf

            def _padx(w):
                try:
                    p = w.pack_info().get("padx", 0)
                except tk.TclError:
                    return 0
                if isinstance(p, (tuple, list)):
                    return sum(int(x) for x in p)
                return sum(int(x) for x in str(p).split())

            head = getattr(self, "_g_head", None)
            tail = getattr(self, "_g_tail", None)
            parts = tail.winfo_children() if tail is not None else row.winfo_children()
            fixed_tail = sum(
                w.winfo_reqwidth() + _padx(w)
                for w in parts
                if w is not c and w is not btn and w.winfo_manager()
            ) + _padx(c)
            # MINORFIX-C A11: phan dau (Google Dich: + trang thai) - do bang reqwidth cua
            # tung con (khong phu thuoc dang 1 hay 2 dong) -> quyet dinh on dinh.
            head_w = (sum(w.winfo_reqwidth() + _padx(w) for w in head.winfo_children() if w.winfo_manager())
                      if head is not None else 0)
            fixed = fixed_tail + head_w
            cf = _tkf.Font(font=c.cget("font") or "TkTextFont")
            per = max(5, cf.measure("0"))
            cur = int(str(c.cget("width")))
            c_over = max(0, c.winfo_reqwidth() - cur * per)  # mui ten + vien + dem
            want = getattr(self, "_g_combo_want", 30)
            full, short = self.t("btn_open_google"), self.t("btn_open_google_short")
            b_w = {"full": 0, "short": 0}
            if btn is not None:
                bf = _tkf.Font(font=ttk.Style().lookup("TButton", "font") or "TkDefaultFont")
                b_over = max(0, btn.winfo_reqwidth() - bf.measure(str(btn.cget("text"))))
                b_w = {"full": bf.measure(full) + b_over, "short": bf.measure(short) + b_over}
            margin = 16
            _MIN_CH = 12
            label = "full"
            avail_px = rw - fixed - margin - b_w["full"] - (_padx(btn) if btn is not None else 0)
            # TRIAGE2: o chon phai HIEN DU chu dang chon (nguoi dung can biet app
            # mo Google o dau) - uu tien hon nhan dai cua nut. Nhan day du khong
            # con cho cho chu cua o chon (do bang PIXEL font cua o chon) -> nut
            # dung nhan ngan "Mo Google Dich" (cung lenh). Truoc day chi doi nhan
            # khi o chon < 12 ky tu -> cua so hep (CI 1024 px, fr 125%) o chon
            # con 27 ky tu, cat "Navigateur par defaut (Microsoft Edge)".
            try:
                need_px = max(cf.measure(str(v)) for v in self.tk.splitlist(c.cget("values"))) + per
            except (tk.TclError, ValueError):
                need_px = 0
            if btn is not None and (
                (avail_px - c_over) // per < _MIN_CH or avail_px - c_over < need_px
            ):
                label = "short"
                avail_px = rw - fixed - margin - b_w["short"] - _padx(btn)
            # MINORFIX-C A11 (TRIAGE2: fr 1024 px o chon thieu ~10 px, 125% thieu ~120 px):
            # nhan ngan van khong du cho chu o chon -> dua phan duoi xuong DONG 2 (khong
            # con phan dau tren cung dong) va tinh lai; du cho tren 1 dong -> tra ve 1 dong.
            wrap = bool(head is not None and tail is not None and avail_px - c_over < need_px)
            if wrap:
                label = "full"
                avail_px = rw - fixed_tail - margin - b_w["full"] - (_padx(btn) if btn is not None else 0)
                if btn is not None and (
                    (avail_px - c_over) // per < _MIN_CH or avail_px - c_over < need_px
                ):
                    label = "short"
                    avail_px = rw - fixed_tail - margin - b_w["short"] - _padx(btn)
            if head is not None and tail is not None and wrap != bool(getattr(self, "_g_wrapped", False)):
                head.pack_forget()
                tail.pack_forget()
                if wrap:
                    head.pack(side="top", anchor="w")
                    tail.pack(side="top", anchor="w", pady=(2, 0))
                else:
                    head.pack(side="left")
                    tail.pack(side="left")
                self._g_wrapped = wrap
            new = max(6, min(want, (avail_px - c_over) // per))
            if cur != new:
                c.configure(width=new)
            if btn is not None:
                txt = full if label == "full" else short
                if str(btn.cget("text")) != txt:
                    btn.configure(text=txt)
        except (tk.TclError, ValueError):
            pass

    def _build_google_row(self, parent):
        """1 dong gon: 'Google Dich:' + trang thai + 'Mo o:' [combo] + nut."""
        fr = ttk.Frame(parent)
        # MINORFIX-C A11: 2 phan - dau ('Google Dich:' + trang thai) va duoi ('Mo o:' +
        # o chon + nut). Cua so hep (1024 px, fr 125%) khong du 1 dong cho o chon hien
        # du chu ngay ca khi nut dung nhan ngan -> _fit_google_combo dua phan duoi xuong
        # dong 2 (khong cat chu); du cho thi tra ve 1 dong.
        self._g_head = ttk.Frame(fr)
        self._g_tail = ttk.Frame(fr)
        self._g_head.pack(side="left")
        self._g_tail.pack(side="left")
        self._g_wrapped = False
        ttk.Label(self._g_head, text=self.t("g_row_label"), style="Heading.TLabel").pack(
            side="left", padx=(4, 6)
        )
        self.google_status_label = ttk.Label(self._g_head, text=self.t("g_status_closed"), style="Muted.TLabel")
        self.google_status_label.pack(side="left", padx=(0, 14))
        ttk.Label(self._g_tail, text=self.t("g_where"), style="Muted.TLabel").pack(side="left", padx=(0, 4))
        self.google_mode_combo = ttk.Combobox(self._g_tail, state="readonly", width=30)
        self.google_mode_combo.pack(side="left", padx=(0, 8))
        self.google_mode_combo.bind("<<ComboboxSelected>>", self._on_google_mode_selected)
        self.btn_open_google = ttk.Button(
            self._g_tail, text=self.t("btn_open_google"), command=self._open_google_window
        )
        self.btn_open_google.pack(side="left")
        self._g_busy = False
        self._g_result = None
        self._g_status = "closed"
        self._g_status_thread = None
        self._g_status_result = None
        self._sync_google_combos()
        # GWIN P2: che do "Cua so rieng" + cua so tu lan mo app truoc con song ->
        # gan lai NGAY (luong nen, khong bao gio spawn) de trang thai dung.
        try:
            _gm = self._google_current_mode()
        except Exception:  # noqa: BLE001
            _gm = None
        if _gm == "app_window":
            def _reattach(tr=self.translator):
                try:
                    from .google_browser import GoogleBrowserWorker, persistent_worker_alive

                    if persistent_worker_alive():
                        w = GoogleBrowserWorker.attach_existing(
                            on_verification_needed=tr._on_browser_verifying
                        )
                        if w is not None:
                            tr.adopt_browser_worker(w)
                            if tr._browser_worker is not w:
                                w.detach()  # luong dich da kip tao/gan worker
                            else:
                                tr.google_browser_label = "cửa sổ riêng của app (WebView2)"
                except Exception:  # noqa: BLE001
                    pass

            threading.Thread(target=_reattach, daemon=True).start()
        self._g_tick_id = self.after(2000, self._google_status_tick)
        return fr

    def _google_status_apply(self, status):
        """Ve trang thai cua so Google: dang mo (xanh) / da dong (xam) /
        can xac minh (cam dam - viec CAN user lam)."""
        lb = getattr(self, "google_status_label", None)
        if lb is None:
            return
        self._g_status = status
        key = {"open": "g_status_open", "verify": "g_status_verify"}.get(status, "g_status_closed")
        if status == "verify" and self._google_step_is_consent():
            key = "g_status_consent"  # GWIN P4 (G8)
        dark = bool(self.settings.get("dark_mode", False))
        color = {
            "open": "#4ADE80" if dark else "#15803D",
            "verify": "#FBBF24" if dark else "#B45309",
        }.get(status, self._palette()["muted"])
        try:
            lb.configure(
                text=self.t(key),
                foreground=color,
                font=_ui_font(10, bold=status != "closed"),
            )
            self.after_idle(self._fit_google_combo)
        except tk.TclError:
            pass

    def _google_status_tick(self):
        """Moi ~2 s: ve ket qua lan kiem tra truoc, roi kiem tra lai o luong
        nen (is_open cua trinh duyet that co the hoi CDP toi 5 s - khong
        duoc treo giao dien)."""
        self._g_tick_id = None
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        res = self._g_status_result
        if res is not None:
            self._g_status_result = None
            if not self._g_busy:
                self._google_status_apply(res)
        th = self._g_status_thread
        if th is None or not th.is_alive():
            tr = self.translator

            def _work():
                try:
                    self._g_status_result = tr.google_window_status()
                except Exception:
                    self._g_status_result = "closed"

            th = threading.Thread(target=_work, daemon=True)
            self._g_status_thread = th
            th.start()
        try:
            self._g_tick_id = self.after(2000, self._google_status_tick)
        except tk.TclError:
            pass

    def _run_google_action(self, fn, async_start=None):
        """Chay fn (mo/doi cua so Google, co the cho toi ~30 s) o luong nen;
        dang chay thi bam them KHONG lam gi (khong bao gio mo phien thu 2).
        async_start(on_done): backend tu chay nen (reopen_google_window) va
        goi on_done(ok, info) khi xong."""
        if self._g_busy:
            return False
        self._g_busy = True
        self._g_result = None
        try:
            # final2 (user 20:56): nut Google LUON bat (bam lai khi dang mo =
            # khong lam gi, xem _g_busy) - chi khoa combo doi noi mo.
            self.google_mode_combo.configure(state="disabled")
            self.google_status_label.configure(text=self.t("g_opening"))
        except tk.TclError:
            pass
        self.set_status(self.t("g_opening"))

        if async_start is not None:

            def _done(ok=False, info="", *_a):
                self._g_result = (bool(ok), info or "")

            try:
                async_start(_done)
            except Exception as e:  # noqa: BLE001
                self._g_result = (False, _safe_err(e))
            self.after(150, self._google_action_poll)
            return True

        def _work():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001 - khong bao gio vo app
                res = (False, _safe_err(e))
            if not isinstance(res, tuple) or len(res) != 2:
                res = (bool(res), "")
            self._g_result = res

        threading.Thread(target=_work, daemon=True).start()
        self.after(150, self._google_action_poll)
        return True

    def _google_action_poll(self):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        res = self._g_result
        if res is None:
            self.after(150, self._google_action_poll)
            return
        self._g_result = None
        self._g_busy = False
        try:
            self.google_mode_combo.configure(state="readonly")
        except tk.TclError:
            pass
        ok, info = res
        if ok:
            where = info or self._google_mode_label(self._google_current_mode())
            self.set_status(self.t("g_opened", where=where))
            self._google_status_apply("open")
        else:
            self._google_status_apply("closed")
            self.set_status(self.t("g_fail_title"))
            messagebox.showwarning(
                self.t("g_fail_title"),
                self.t("g_fail_body", reason=_user_text(info, self._lang) or self.t("g_fail_unknown")),
            )

    def _open_google_window(self):
        """Nut 'Mo cua so Google Dich': dua cua so dang mo len truoc, hoac
        mo/gan lai dung phien ma viec dich dang dung."""
        tr = self.translator
        # final2: mo lai / gan lai cua so (ke ca khi user lo tay dong giua dot
        # dich) - dot dich KHONG bi dung. Uu tien diem vao reopen cua backend
        # (neu co), khong thi open_google_window (tu bo phien cu + mo lai).
        reopen = getattr(tr, "reopen_google_window", None)
        if callable(reopen):
            return self._run_google_action(None, async_start=lambda cb: reopen(on_done=cb))
        return self._run_google_action(tr.open_google_window)

    def _set_google_mode(self, key):
        """Doi noi mo cua so Google: luu cai dat + doi NGAY (mo o noi moi)."""
        if key not in self._GOOGLE_MODES:
            key = "default"
        if self._g_busy:
            # dang mo cua so -> khong doi giua chung (tranh 2 phien)
            self._sync_google_combos()
            return False
        self.settings["google_browser"] = key
        try:
            config.save_settings(self.settings)
        except Exception:
            pass
        self._sync_google_combos()
        tr = self.translator
        return self._run_google_action(lambda: tr.set_google_window_mode(key))

    def _on_google_mode_selected(self, _event=None):
        key = self._google_mode_key(self.google_mode_combo.get())
        return self._set_google_mode(key)

    def _refresh_opts_hint(self):
        """Hint duoi 4 menu tuy chon (A-20): chi hien khi DOC KY hoac
        song ngu bat - giai thich chi phi bang loi thuong."""
        hint = getattr(self, "opts_hint", None)
        if hint is None:
            return
        if self.careful_var.get():
            hint.configure(text=self.t("hint_careful"))
            hint.grid()
        # TRIAGE1: bo goi y song ngu tren man - LAP y o tick "Xuất thêm bản song
        # ngữ (PDF 2 ngôn ngữ)" va them 1 hang (day hang Ket qua ra ngoai 125%).
        else:
            hint.grid_remove()

    def _bilingual_style_key(self):
        """Kieu song ngu dang chon tren combo -> key engine ("side-by-side" /
        "alternating" / "layers"). La thi ve mac dinh "side-by-side"."""
        combo = getattr(self, "bilingual_style_combo", None)
        if combo is None:
            return self.settings.get("bilingual_style", "side-by-side")
        label = combo.get()
        for key, key_i18n in getattr(self, "_bilingual_styles", []):
            if self.t(key_i18n) == label:
                return key
        return "side-by-side"

    def _refresh_bilingual_style_state(self):
        """Combo kieu song ngu chi hien + bat khi tick 'Xuat them ban song ngu'.
        R2: an ca hang khi tat (thay vi chi disable) - tab 1 gon hon ~30px,
        nho do khung Xuat thay duoc khong can cuon o cua so nho nhat."""
        combo = getattr(self, "bilingual_style_combo", None)
        if combo is None:
            return
        _on = bool(self.bilingual_var.get())
        combo.configure(state="readonly" if _on else "disabled")
        _fr = getattr(self, "_bilingual_style_frame", None)
        if _fr is not None:
            if _on and not _fr.winfo_manager():
                _fr.pack(side="left", anchor="n", padx=(4, 0))
            elif not _on and _fr.winfo_manager():
                _fr.pack_forget()
            _wrap = getattr(self, "_wrap_option_checks", None)
            if _wrap is not None:
                try:
                    self.after_idle(_wrap)
                except tk.TclError:
                    pass

    def _queue_file_info(self, path):
        """(so_trang, kich_thuoc) co cache theo (mtime, size) de ve lai
        hang doi khong phai mo lai PDF moi lan (A-21)."""
        try:
            st = os.stat(path)
        except OSError:
            return None, None
        cached = self._file_info.get(path)
        if cached is not None and (cached[0], cached[1]) == (st.st_mtime, st.st_size):
            return cached[2], cached[1]
        pages, _size = file_info(path)
        self._file_info[path] = (st.st_mtime, st.st_size, pages)
        return pages, st.st_size

    def _queue_detail_text(self, path):
        """Dong chi tiet 1 file: '48 trang • 2.3 MB • trong Downloads'."""
        pages, size = self._queue_file_info(path)
        if pages is None:
            kind = self.t("queue_details_unknown")
        elif path.lower().endswith(".pdf"):
            kind = self.t("queue_details_pdf", n=pages, size=format_size(size))
        elif path.lower().endswith(OFFICE_FILE_EXTS):
            kind = self.t("queue_details_office", size=format_size(size))
        else:
            kind = self.t("queue_details_image", size=format_size(size))
        folder = os.path.basename(os.path.dirname(path)) or ""
        # realfix D2 (F/P-F2): file co doan "cần kiểm tra" ky hieu y khoa -> bao
        # NGAY tren dong file (thay cho ten thu muc - dong van 1 hang o 125%).
        _rv = sum(_page_review_n(p) for p in (getattr(self, "pages", None) or []) if p.get("source") == path)
        try:
            from . import job_plan1688 as _jp_q
            if _jp_q.queue_priority_of(self.settings, path):
                kind += " • Ưu tiên cao"
        except Exception:  # noqa: BLE001
            pass
        if _rv:
            return f"{kind} • ⚑ {self.t('queue_symbol_review', n=_rv)}"
        if folder:
            return f"{kind} • {self.t('queue_details_folder', folder=folder)}"
        return kind

    def _output_path_for(self, path):
        """Duong dan file dich cua 1 file goc (neu da xuat): duong dan
        da ghi nho truoc, roi cac vi tri quy uoc (translated/ canh goc,
        thu muc xuat). Khong co -> None."""
        rec = self._output_paths.get(path)
        if rec and os.path.exists(rec):
            return rec
        stem = os.path.splitext(os.path.basename(path))[0]
        src_dir = os.path.dirname(path)
        outdir = self.settings.get("output_dir") or config.EXPORTS_DIR
        # realfix D2 (C/D8): ten that do pdf_translate/office ghi = win_safe_filename(...)
        _sf = config.win_safe_filename
        for cand in dict.fromkeys((
            os.path.join(src_dir, _sf(f"{stem}-vi.pdf")),  # SAVE: canh file goc (mac dinh moi)
            os.path.join(src_dir, "translated", _sf(f"{stem}-vi.pdf")),
            os.path.join(src_dir, "translated", _sf(f"{stem}-vi-layout.pdf")),
            os.path.join(outdir, _sf(f"{stem}-vi-layout.pdf")),
            os.path.join(outdir, _sf(f"{stem}-vi.pdf")),
            os.path.join(src_dir, "translated", f"{stem}-vi.pdf"),  # ban cu (truoc realfix C)
            os.path.join(outdir, f"{stem}-vi-layout.pdf"),
        )):
            if os.path.exists(cand):
                return cand
        return None

    def _open_file_output(self, path):
        """Nut [Mo] tren dong file (A-21): co file dich thi mo bang app
        mac dinh (True); chua co thi mo trang dau cua file trong bang
        xem truoc (False)."""
        out = self._output_path_for(path)
        if out:
            if not self._open_output(out):  # SAVE: theo "Mo bang"
                return False
            self.log(self.t("queue_opened", name=out))
            return True
        self._select_file_pages(path)
        self.set_status(self.t("queue_no_output"))
        return False

    def _open_dir_for(self, path):
        """Nut [Thu muc] tren dong file (A-21): mo thu muc chua file dich
        neu co, neu khong thi thu muc chua file goc."""
        out = self._output_path_for(path)
        d = os.path.dirname(out) if out else os.path.dirname(path)
        try:
            if out:
                from . import save_open

                save_open.open_folder(out)  # SAVE: chon san file ban dich
            else:
                open_path(d)
        except Exception as e:
            messagebox.showerror(self.t("err_export_title"), _safe_err_box(e, self._lang))  # FIXJ-P
            return
        self.set_status(self.t("queue_opened_folder", d=d))

    def _open_outdir(self):
        """Nut 'Mo thu muc ket qua' (A-20): thu muc translated canh file
        dau tien neu co, neu khong thi thu muc chua file / thu muc xuat."""
        from . import save_open

        _out = None
        for _f in ([self._selected_file] if self._selected_file else []) + list(self.files):
            _out = self._output_path_for(_f)
            if _out:
                break
        if _out:
            d = os.path.dirname(_out)
        elif self.files:
            # SAVE: thu muc theo lua chon "Luu ban dich vao" (chua co ban dich).
            d = save_open.preferred_dir(self.files[0], self.settings, self._job_ask_dir)
        else:
            d = self.settings.get("output_dir") or config.EXPORTS_DIR
        try:
            if _out:
                save_open.open_folder(_out)
            else:
                os.makedirs(d, exist_ok=True)
                open_path(d)
        except Exception as e:
            messagebox.showerror(self.t("err_export_title"), _safe_err_box(e, self._lang))  # FIXJ-P
            return
        self.set_status(self.t("queue_opened_folder", d=d))

    def _select_file_pages(self, path):
        """Chon trang dau cua 1 file trong bang trang + hien goc/dich."""
        rows = self.page_tree.get_children()
        for i, p in enumerate(self.pages):
            if p.get("source") == path and i < len(rows):
                self.page_tree.selection_set(rows[i])
                self.page_tree.see(rows[i])
                self._on_page_select(None)
                return

    def _queue_ensure_visible(self, path):
        """Tu cuon hang doi toi file dang chay (A-22)."""
        row = self._queue_rows.get(path)
        canvas = getattr(self, "queue_canvas", None)
        inner = getattr(self, "queue_inner", None)
        if row is None or canvas is None or inner is None:
            return
        canvas.update_idletasks()
        total = inner.winfo_height()
        if total <= 0:
            return
        y0 = row["frame"].winfo_y()
        h = max(row["frame"].winfo_height(), 1)
        top, bottom = canvas.yview()
        frac0, frac1 = y0 / total, (y0 + h) / total
        if frac0 < top:
            canvas.yview_moveto(max(frac0 - 0.05, 0.0))
        elif frac1 > bottom:
            canvas.yview_moveto(min(frac1 - (bottom - top) + 0.05, 1.0))

    def _queue_status_chars(self):
        """Do rong (so ky tu '0') cot trang thai cua dong hang doi = nhan DAI
        NHAT cua ngon ngu hien tai (do pixel that) -> 'Traduction en cours'
        (fr) khong bi cat nhu khi co dinh 12 ky tu (final2)."""
        # final3: cache theo ngon ngu + font - truoc day do lai 11 nhan cho MOI
        # dong (30 file = 330 lan font.measure ~5.9 s duoi Xvfb, A-22 vuot 2 s).
        _ck = (getattr(self, "_lang", None), str(_ui_font(10, bold=True)), str(self.tk.call("tk", "scaling")))
        _c = getattr(self, "_qsc_cache", None)
        if _c and _c[0] == _ck:
            return _c[1]
        try:
            import tkinter.font as _tkf

            f = _tkf.Font(font=_ui_font(10, bold=True))
            zero = max(1, f.measure("0"))
            px = max(
                f.measure(self.t("status_file_" + k))
                for k in FILE_STATUSES + (FILE_STATUS_PAUSED, FILE_STATUS_WAIT_ONLINE, FILE_STATUS_NEED_PASSWORD)
            )
            n = max(8, -(-px // zero) + 1)
            self._qsc_cache = (_ck, n)
            return n
        except Exception:
            return 14

    def _update_file_progress(self, path, done, total, stage_key=None):
        """Cap nhat bo dem '12/48' + thanh rieng cua 1 file (A-22).
        final2: su kien tien do nghia la file DANG chay -> dong dang 'Cho
        dich' (hoac 'Tam dung' sau khi tiep tuc) chuyen ngay sang 'Dang
        OCR'/'Dang dich' (truoc day nhan trang thai va thanh tien do co the
        lech voi dong trang thai '48% - dang dich ...')."""
        self._file_progress[path] = (done, total)
        self._active_file = path
        cur = self.file_statuses.get(path, FILE_STATUS_PENDING)
        if path in self.files and cur in (FILE_STATUS_PENDING, FILE_STATUS_PAUSED, FILE_STATUS_OCR,
                                          FILE_STATUS_TRANSLATING):
            want = FILE_STATUS_OCR if stage_key == "ocr" else FILE_STATUS_TRANSLATING
            if getattr(self, "_user_pause", None) is not None and self._user_pause.is_set():
                want = FILE_STATUS_PAUSED
            if want != cur:
                self.file_statuses[path] = want
                row0 = self._queue_rows.get(path)
                if row0 is not None:
                    self._update_queue_row(path, row0)
        row = self._queue_rows.get(path)
        if row is None:
            return
        row["counter"].configure(text=f"{done}/{total}")
        w = 112
        frac = (done / total) if total else 0.0
        row["bar"].coords(row["bar_rect"], 0, 0, int(w * max(0.0, min(frac, 1.0))), 6)

    def queue_row_text(self, path):
        """Text hien thi cua 1 dong hang doi (ten + chi tiet + nhan trang
        thai) - dung cho test, khong phu thuoc widget Listbox cu."""
        row = self._queue_rows.get(path)
        if row is None:
            return ""
        return (
            row["name"].cget("text")
            + " | "
            + row["detail"].cget("text")
            + " | "
            + row["status"].cget("text")
        )

    def queue_row_badge_bg(self, path):
        """Mau nen badge cua 1 dong (dung cho test mau trang thai)."""
        row = self._queue_rows.get(path)
        if row is None:
            return ""
        return row["badge"].cget("background")

    def _select_queue_row(self, path):
        self._selected_file = path
        p = self._palette()
        for f, row in self._queue_rows.items():
            sel = f == path
            row["frame"].configure(
                highlightbackground=p["accent"] if sel else p["border"],
                highlightthickness=2 if sel else 1,
            )

    def add_paths(self, paths, sort=True):
        """Them nhieu file vao hang doi (A-21): khu trung theo duong dan
        tuyet doi, sap xep theo ten file, bo qua file khong ton tai /
        khong ho tro. Tra ve so file them duoc."""
        seen = {os.path.normcase(os.path.abspath(p)) for p in self.files}
        added = 0
        for p in paths:
            ap = os.path.abspath(p)
            if os.path.normcase(ap) in seen:
                continue
            if not os.path.isfile(ap) or not ap.lower().endswith(FOLDER_EXTS):
                continue
            seen.add(os.path.normcase(ap))
            self.files.append(ap)
            added += 1
        if sort and added:
            self.files.sort(key=lambda p: os.path.basename(p).lower())
        if added:
            self._refresh_file_list()
            self._recognise_added(paths)
            if getattr(self, "gloss_tree", None) is not None:
                try:
                    self._refresh_gloss()  # NB-1: bang thuat ngu theo cuon dang mo
                except Exception:  # noqa: BLE001
                    pass
        return added

    def _add_any_file(self):
        """Nut 'Them file' (A-21): 1 hop thoai cho moi loai ho tro."""
        files = filedialog.askopenfilenames(
            title=self.t("dlg_add_file"),
            initialdir=self._src_initialdir(),  # SAVE: nho thu muc lan truoc
            filetypes=[
                (
                    self.t("ft_all"),
                    "*.pdf *.docx *.xlsx *.pptx *.doc *.xls *.ppt *.png *.jpg *.jpeg *.bmp *.tiff *.webp",
                ),
                ("PDF", "*.pdf"),
                ("Word", "*.docx *.doc"),
                ("Excel", "*.xlsx *.xls"),
                ("PowerPoint", "*.pptx *.ppt"),
                (self.t("ft_image"), "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp *.gif"),
            ],
        )
        if files:
            self._remember_src_dir(files)  # SAVE
            n = self.add_paths(files)
            if n:
                self.set_status(self.t("queue_added", n=n))
                self.log(self.t("queue_added", n=n))

    def _clear_all(self):
        """Nut 'Xoa tat ca' (A-21): hoi lai neu co file, roi xoa sach."""
        if not self.files:
            return
        if not messagebox.askyesno(
            self.t("confirm_clear_title"),
            self.t("confirm_clear_body", n=len(self.files)),
        ):
            return
        _gone = list(self.files)
        running = bool(self.job_thread and self.job_thread.is_alive())
        if running:
            self._skip_files = set(getattr(self, "_skip_files", None) or set()) | set(_gone)
            self._stop_job(ask=False)  # 1.6.8.3 K3: xoa tat ca khi dang dich = dung han, khong ghi file nao
        self.files = []
        self.file_statuses = {}
        self._file_progress = {}
        self._file_phase = {}
        self._selected_file = None
        # 1.6.8.3 K3: go MOI dang ky (dot tam dung, tu dich tiep, nang cap, viec cho ghi) TRUOC khi bao "Sẵn sàng".
        self._forget_file_registrations(_gone)
        self._clear_resume_state()
        self._job_paused = False
        try:
            self._cancel_auto_resume()
        except Exception:  # noqa: BLE001
            pass
        self._refresh_file_list()
        self._update_live_row()  # final3: file da xoa -> khong con dong "dang do"
        # Gate MINOR 15/12: khong de thanh/nhan tien do cu ("100% - Da luu ban
        # dich") sau khi da xoa sach danh sach.
        self._deferred_batch = None
        try:
            self.progress["value"] = 0
            self.progress_label.config(
                text=self.t("status_stopping") if running else self.t("status_ready"))
            self.batch_label.config(text="")
            self._set_title_progress(None)
        except (tk.TclError, AttributeError):
            pass
        self.log(self.t("log_removed_all", n=len(_gone)))
        self.set_status(self.t("status_stopping") if running else self.t("status_ready"))

    def _on_drop_files(self, event):
        """Keo-tha file/thu muc vao cua so (A-21, tuy chon): event.data
        la chuoi duong dan kieu Tk (ngoac nhon neu co khoang trang)."""
        # realpc2: KHONG dung thang tk.splitlist (an dau '\' cua duong dan
        # Windows khong co ngoac nhon) - xem split_drop_data.
        raw = split_drop_data(getattr(event, "data", ""), self.tk.splitlist)
        paths = []
        for a in raw:
            if os.path.isdir(a):
                try:
                    paths.extend(scan_folder_files(a))
                except OSError:
                    continue
            elif os.path.isfile(a):
                paths.append(a)
        n = self.add_paths(paths)
        if n:
            self.set_status(self.t("log_dropped", n=n))
            self.log(self.t("log_dropped", n=n))

    # ------------------------------------------------------------------ TAB 1
    def _build_tab_translate(self):
        """Tab 1 ve lai theo bo cuc 5 vung (A-20, hoc VI-Translate §6.1):
        header -> banner (chi khi can) -> the tuy chon (4 menu 1 hang
        + hint + checkbox) -> the hang doi co gian -> footer (trang thai
        + thanh tien do + nut chinh). Xuat (diem SachDich co them) nam
        ngay sau footer de thay duoc khong can cuon; bang trang + xem
        truoc nam duoi cung.
        Cua so 1260x920: nut Dich phai thay duoc khong can cuon khi
        hang doi rong (kiem tra trong tests/test_apply_ui.py)."""
        t = self.tab_translate
        # Tab chinh cuon doc duoc: cua so nho hon noi dung thi nut xuat
        # o muc 3 van voi toi duoc (loi that: truoc day bi cat o mep duoi).
        body = self._scrollable_tab(t)
        # --- Vung 1: header (ten app + huong dan 2 buoc bang loi thuong).
        head = ttk.Frame(body)
        head.pack(fill="x", padx=10, pady=(4, 0))
        self._header = head
        ttk.Label(head, text=self.t("header_title"), style="Heading.TLabel").pack(side="left")
        self._header_steps = ttk.Label(head, text=self.t("header_steps"), style="Muted.TLabel")
        self._header_steps.pack(side="left", padx=(12, 0))
        ttk.Label(head, text=f"v{config.VERSION}", style="Muted.TLabel").pack(side="right")
        # V1 (A-26): pill cap nhat - an khi da la ban moi nhat, hien khi
        # co ban moi / da tai xong / khong tu cap nhat duoc. Bam de tai,
        # cai dat, hoac mo trang Releases.
        self._update_pill = tk.Label(
            head,
            text="",
            cursor="hand2",
            font=_ui_font(10, bold=True),
            bg="#DBEAFE",
            fg="#1E40AF",
            padx=8,
            # RANGE: pady=0 - pill KHONG lam hang header cao them (truoc: +2 px
            # -> o 1366x768@125% nut "Mở file đã dịch" phai cuon 3 px khi co ban moi).
            pady=0,
        )
        self._update_pill.pack(side="right", padx=(0, 8))
        self._update_pill.pack_forget()
        self._update_pill.bind("<Button-1>", self._on_update_pill_click)
        head.bind("<Configure>", lambda _e: self._fit_header(), add="+")
        # --- Vung 2: canh bao thieu Tesseract (chi hien khi can).
        # OCRV (2026-11-26): truoc day la 1 hang banner RIENG trong than tab
        # (~45-55 px) -> o 1366x768 @125% hang 4. Ket qua phai cuon moi thay
        # (vi -13 px, bat song ngu fr -58 px). Nay nam NGAY TRONG hang header
        # (cung chieu cao) duoi dang "pill" vang + nut Mo Cai dat; _fit_header
        # an dong huong dan 2 buoc neu chat. Cau day du van o nhat ky luc mo
        # app (log_no_tesseract) va o thanh trang thai khi re chuot.
        banner = tk.Frame(head, bg="#FEF3C7", highlightbackground="#F59E0B", highlightthickness=1)
        self._banner = banner
        _bn_lbl = tk.Label(
            banner,
            text=self.t("banner_no_tesseract_short"),
            bg="#FEF3C7",
            fg="#92400E",
            font=_ui_font(10),
            padx=6,
            pady=1,
        )
        _bn_lbl.pack(side="left")
        # Nut dang lien ket (tk.Label): ttk.Button cao hon dong header -> lam
        # header cao them; van bam duoc bang chuot + Enter/Space khi co focus.
        self.banner_settings_btn = tk.Label(
            banner,
            text=self.t("banner_open_settings"),
            bg="#FEF3C7",
            fg="#1D4ED8",
            font=_ui_font(10, bold=True),
            cursor="hand2",
            takefocus=1,
            padx=6,
            pady=1,
        )
        self.banner_settings_btn.pack(side="left")
        _go = lambda _e=None: self.nb.select(self.tab_settings)  # noqa: E731
        for _w in (_bn_lbl, self.banner_settings_btn):
            _w.bind("<Button-1>", _go)
        self.banner_settings_btn.bind("<Return>", _go)
        self.banner_settings_btn.bind("<space>", _go)
        # 1.6.8.3 N7: re chuot -> cau day du (cach cai) hien dang tooltip, khong ghi de dong trang thai.
        self._banner_tip = _HoverTip(_bn_lbl, lambda: self.t("banner_no_tesseract"))
        # fix45 (07:27 "dep, gon, logic hon"): bo cuc di theo DUNG luong
        # lam viec tu tren xuong: 1. Chon sach -> 2. Ngon ngu -> 3. Dich
        # (nut lon + tien do + Google Dich) -> 4. Ket qua. Tuy chon it dung
        # (bo doc OCR, doc ky, tach 2 cot, ghi de) chuyen sang Cai dat >
        # Nang cao; Luu/Mo project da co trong menu File (bo nut trung lap).
        # --- 1. Sach can dich (hang doi co gian).
        qcard = ttk.LabelFrame(body, text=self.t("queue_title", n=0))
        qcard.pack(fill="x", padx=10, pady=(2, 2))
        self.queue_card = qcard
        qbar = ttk.Frame(qcard)
        qbar.pack(fill="x", padx=4, pady=(4, 2))
        self._queue_bar = qbar
        self.btn_add_file = ttk.Button(
            qbar, text=self.t("btn_add_file"), command=self._add_any_file
        )
        self.btn_add_file.pack(side="left", padx=3)
        self.btn_add_folder = ttk.Button(
            qbar, text=self.t("btn_add_folder"), command=self._add_folder
        )
        self.btn_add_folder.pack(side="left", padx=3)
        self.btn_clear_all = ttk.Button(qbar, text=self.t("btn_clear_all"), command=self._clear_all)
        self.btn_clear_all.pack(side="left", padx=3)
        self.btn_preflight = ttk.Button(
            qbar, text="Kiểm tra nhanh", command=self._show_preflight)
        self.btn_preflight.pack(side="left", padx=3)
        # RANGE (v1.6.7): o "Trang:" (mac dinh "Tat ca") ben phai hang nut cua the
        # "1. Sach can dich" - KHONG them hang nao (man chinh khong cao them).
        self._build_range_box(qbar)
        # Vung cuon cua hang doi: nhieu file thi cuon trong the, the
        # khong phi to ra vo han (chieu cao dan hoi 90-240px).
        self.queue_canvas = tk.Canvas(qcard, highlightthickness=0, bg=self._palette()["surface"])
        self.queue_scroll = ttk.Scrollbar(qcard, orient="vertical", command=self.queue_canvas.yview)
        self.queue_canvas.configure(yscrollcommand=self.queue_scroll.set)
        self.queue_scroll.pack(side="right", fill="y", padx=(0, 4), pady=(2, 4))
        self.queue_canvas.pack(side="left", fill="x", expand=True, padx=4, pady=(2, 4))
        self.queue_inner = ttk.Frame(self.queue_canvas)
        self._queue_win = self.queue_canvas.create_window(
            (0, 0), window=self.queue_inner, anchor="nw"
        )

        def _sync_queue(_e=None):
            self.queue_canvas.configure(scrollregion=self.queue_canvas.bbox("all"))
            self.queue_canvas.itemconfigure(self._queue_win, width=self.queue_canvas.winfo_width())
            # realpc (1920x1080 @125%): chieu cao noi dung doi SAU luc ve lan dau
            # (chu xuong dong, ti le chu) -> canvas thap hon noi dung -> thanh cuon
            # hien du chi co 0-1 file. Moi lan noi dung doi: do lai + an/hien cuon.
            self._fit_queue_height()

        self.queue_canvas.bind("<Configure>", _sync_queue)
        self.queue_inner.bind("<Configure>", _sync_queue)
        # Keo-tha tuy chon (chi khi co tkinterdnd2, xem dau file).
        if DND_FILES is not None:
            try:
                qcard.drop_target_register(DND_FILES)
                qcard.dnd_bind("<<Drop>>", self._on_drop_files)
            except Exception:
                pass
        # --- 2. Ngon ngu: 3 menu 1 hang + 3 checkbox 1 hang.
        op = ttk.LabelFrame(body, text=self.t("t1_opts_title"))
        op.pack(fill="x", padx=10, pady=2)
        self._opts_card = op
        # R2 (realpc2, 1366x768 @125%): nhan dat CUNG HANG ben trai menu (truoc
        # day 1 hang nhan rieng phia tren) -> the gon ~25 px, hang Google + nut
        # Ket qua thay ngay khong can cuon. 6 cot: nhan (co dinh) + menu (gian
        # deu); checkbox / goi y trai 2 cot cua cap tuong ung.
        for c in range(3):
            op.columnconfigure(2 * c, weight=0)
            op.columnconfigure(2 * c + 1, weight=1, uniform="opts")
        _row1_labels = []
        # 1.6.8.3 DON: "Chuyên ngành" AN vao Cai dat > Nang cao (mac dinh Y te) -> hang 1 chi 2 nhan.
        for _c, _k in enumerate(("lbl_src_lang", "lbl_dst_lang")):
            _l1 = ttk.Label(op, text=self.t(_k))
            _l1.grid(row=1, column=2 * _c, sticky="w", padx=(6, 0), pady=(4, 2))
            _row1_labels.append(_l1)
        self.src_combo = ttk.Combobox(
            op, values=lang_choices(with_auto=True, lang=self._lang), state="readonly", width=24
        )
        self.src_combo.grid(row=1, column=1, sticky="we", padx=(4, 6), pady=(4, 2))
        # Khoi phuc lua chon da luu (loi that: truoc day combo luon ve
        # mac dinh auto/vi/general moi lan mo app).
        _src = self.settings.get("src_lang", "auto")
        self.src_combo.set(
            self.t("auto_detect")
            if _src == "auto"
            else f"{_src} - {LANGS.get(_src, {}).get('name', _src)}"
        )
        self.dst_combo = ttk.Combobox(op, values=lang_choices(), state="readonly", width=24)
        self.dst_combo.grid(row=1, column=3, sticky="we", padx=(4, 6), pady=(4, 2))
        _dst = self.settings.get("dst_lang", "vi")
        self.dst_combo.set(f"{_dst} - {LANGS.get(_dst, {}).get('name', _dst)}")
        self._spec_var = tk.StringVar(self)
        self.spec_combo = ttk.Combobox(
            op,
            textvariable=self._spec_var,
            values=[f"{k} - {self.t('spec_' + k)}" for k in SPECIALTIES],
            state="readonly",
            width=24,
        )  # 1.6.8.3 DON: khong dat len man chinh; o Nang cao dung chung _spec_var
        _spec = self.settings.get("specialty", "medical")
        _spec = _spec if _spec in SPECIALTIES else "medical"
        self.spec_combo.set(f"{_spec} - {self._spec_name(_spec)}")
        # Hint theo lua chon (chi hien khi DOC KY / song ngu bat) - nhac
        # ca khi Doc ky duoc bat tu Cai dat > Nang cao.
        self.opts_hint = ttk.Label(op, text="", style="Muted.TLabel")
        # R2: goi y nam CUNG HANG voi menu kieu song ngu (hang 4) - bat song ngu
        # chi them 1 hang (truoc: 2 hang, ~66 px o 125% -> hang Ket qua bi day
        # xuong duoi vung nhin o 1366x768).
        self.opts_hint.grid(row=4, column=0, columnspan=4, sticky="w", padx=6, pady=(0, 4))
        self.opts_hint.grid_remove()
        # Bien OCR van o day (Cai dat > Nang cao ve widget cho chung).
        self.careful_var = tk.BooleanVar(value=self.settings.get("ocr_careful", False))
        self.twocol_var = tk.BooleanVar(value=self.settings.get("ocr_two_column", True))
        self.medical_var = tk.BooleanVar(value=self.settings.get("medical_glossary", True))
        self.layout_var = tk.BooleanVar(value=self.settings.get("layout_preserve", True))
        # 1.6.8.2: doi cai dat cu ("Word song ngữ" / word_flow_export=bilingual) -> o tick "Kèm bản song ngữ" BAT
        for _k in ("pdf", "image", "office"):
            if OUT_KEYS[_k] not in self.settings:
                set_out_format(self.settings, out_format_of(self.settings, _k), kind=_k)
        self.bilingual_var = tk.BooleanVar(value=bool(self.settings.get("bilingual", False)))
        self.layout_var.trace_add("write", lambda *_a: self._refresh_outfmt_state())  # 1.6.8.2

        _fr_medical, _lb_medical, _cb_medical = self._mk_check(op, self.t("chk_medical"), self.medical_var)
        _fr_medical.grid(row=3, column=0, columnspan=2, sticky="we", padx=6, pady=(2, 2))
        # 1.6.8.3 DON: o "Giữ nguyên bố cục PDF gốc khi xuất" BO (luon BAT - trung "Xuất ra"); widget tao nhung khong dat.
        _fr_layout, _lb_layout, _cb_layout = self._mk_check(op, self.t("chk_layout"), self.layout_var)
        _fr_bilingual, _lb_bilingual, _cb_bilingual = self._mk_check(
            op, self.t("chk_bilingual"), self.bilingual_var
        )
        _fr_bilingual.grid(row=3, column=2, columnspan=2, sticky="we", padx=6, pady=(2, 2))
        self._opt_checkbuttons = [_cb_medical, _cb_layout, _cb_bilingual]

        def _wrap_option_checks(_event=None):
            # Chu checkbox dai (nhat la tieng Phap) tu xuong dong theo
            # chieu rong cot, khong bi cat o mep phai.
            # TRIAGE1: do THAT be rong o (grid_bbox cot 2c..2c+1) tru o tick va
            # (o song ngu) combo kieu - truoc day uoc (w // 3) - 50 hep hon o that
            # ~30 px -> "Dùng từ điển y khoa (…Y tế)" xuong 2 dong vo ich (+23 px).
            w = op.winfo_width()
            if w > 100:
                # Be rong o tinh tu be rong the + nhan hang 1 (KHONG tu chinh chu
                # o tick) -> khong vong lap Configure <-> wraplength.
                _l1w = [_l.winfo_reqwidth() + 6 for _l in _row1_labels]
                _share = max(40, (w - 4 - sum(_l1w)) // max(1, len(_l1w)))
                for _c, (_fr, _lb, _cb) in enumerate(_opt_cells):
                    cell = _l1w[_c] + _share - 12
                    extra = 0
                    for _x in _fr.pack_slaves():
                        if _x is not _lb:
                            try:
                                _p = _x.pack_info().get("padx", 0)
                                _p = sum(int(v) for v in (_p if isinstance(_p, (tuple, list)) else str(_p).split()))
                            except (tk.TclError, ValueError):
                                _p = 0
                            extra += _x.winfo_reqwidth() + _p
                    _wl = max(80, cell - extra - 4)
                    if abs(int(str(_lb.cget("wraplength") or 0) or 0) - _wl) > 2:
                        _lb.configure(wraplength=_wl)
                self.opts_hint.configure(wraplength=max(120, (w * 2 // 3) - 30))

        # 1.6.8.3: o "Giu bo cuc" khong dat (DON) va hang 1 chi con 2 nhan ->
        # chi 2 o dang hien; truoc day 3 o -> IndexError _l1w[2] moi lan Configure.
        _opt_cells = (
            (_fr_medical, _lb_medical, _cb_medical),
            (_fr_bilingual, _lb_bilingual, _cb_bilingual),
        )
        self._wrap_option_checks = _wrap_option_checks
        op.bind("<Configure>", _wrap_option_checks, add="+")
        self.careful_var.trace_add("write", lambda *_a: self._refresh_opts_hint())
        self.bilingual_var.trace_add("write", lambda *_a: self._refresh_opts_hint())
        # V1 (A-23): chon kieu song ngu - chi bat khi tick song ngu.
        self._bilingual_styles = [
            ("side-by-side", "bilingual_style_side"),
            ("alternating", "bilingual_style_alt"),
            ("layers", "bilingual_style_layers"),
        ]
        # TRIAGE1 (CI Windows 1366x768 @125%: bat song ngu them 1 HANG ~41 px ->
        # hang "4. Ket qua" phai cuon 19-42 px): combo kieu song ngu nam NGAY
        # TRONG o "Xuat them ban song ngu" (cung hang 3), khong them hang nao.
        # Nhan "Kiểu song ngữ:" bo khoi man (o tick ngay ben trai da noi ro).
        _style_fr = ttk.Frame(_fr_bilingual)
        self._bilingual_style_frame = _style_fr
        self.bilingual_style_combo = ttk.Combobox(
            _style_fr,
            values=[self.t(k) for _k, k in self._bilingual_styles],
            state="readonly",
            width=16,
        )
        self.bilingual_style_combo.pack(side="left", padx=(6, 0))
        _cur_style = self.settings.get("bilingual_style", "side-by-side")
        _cur_label = dict((k, self.t(lbl)) for k, lbl in self._bilingual_styles).get(
            _cur_style, self.t("bilingual_style_side")
        )
        self.bilingual_style_combo.set(_cur_label)
        self.bilingual_var.trace_add("write", lambda *_a: self._refresh_bilingual_style_state())
        self.bilingual_var.trace_add("write", lambda *_a: self._on_bilingual_toggle())  # 1.6.8.2
        self._refresh_bilingual_style_state()
        # --- 3. Dich: nut chinh LON + Dung, thanh tien do, buoc hien tai,
        # hang Google Dich gon 1 dong.
        foot = ttk.LabelFrame(body, text=self.t("t1_run_title"))
        foot.pack(fill="x", padx=10, pady=2)
        self._footer = foot
        run = ttk.Frame(foot)
        run.pack(fill="x", padx=4, pady=(4, 2))
        self._run_frame = run
        self._progress_wrapped = False
        self._run_row1 = ttk.Frame(run)
        self._run_row1.pack(side="left")
        self.btn_start = ttk.Button(
            self._run_row1,
            text=self.t("btn_start"),
            command=self._start_job,
            style="Primary.TButton",
        )
        self.btn_start.pack(side="left", padx=3)
        self.btn_pause = ttk.Button(
            self._run_row1,
            text=self.t("btn_pause"),
            command=self._pause_job,
            style="Pause.TButton",
            state="disabled",
        )
        self.btn_pause.pack(side="left", padx=3)
        self.btn_resume = ttk.Button(
            self._run_row1,
            text=self.t("btn_resume"),
            command=self._resume_job,
            style="Resume.TButton",
            state="disabled",
        )
        self.btn_resume.pack(side="left", padx=3)
        # UIC (coordinator 01:10, luat \"khong lap\"): the Tam dung dang hien -> nut
        # Tiep tuc o hang nay AN nhung GIU CHO (khung trong cung kich thuoc) - chi
        # con nut trong the; the khong hien -> nut hien nhu cu. Cung ham _resume_job.
        self._resume_slot = ttk.Frame(self._run_row1)
        self.btn_stop = ttk.Button(
            self._run_row1,
            text=self.t("btn_stop"),
            command=self._stop_job,
            style="Danger.TButton",
        )
        self.btn_stop.pack(side="left", padx=3)
        # H1 (user 22:20 14/12 "thêm cái xuất file bất cứ khi nào muốn"): nut
        # LUON hien o hang nut chinh, bat khi da co trang dich xong - dang
        # dich / tam dung / Google chan / dang ghi file / da xong deu bam
        # duoc, xuat ngay tu ban dich da co, khong goi Google/Lens.
        self.btn_export_now = ttk.Button(
            self._run_row1,
            text=self.t("btn_export_now"),
            command=self._export_now,
            state="disabled",
        )
        self.btn_export_now.pack(side="left", padx=3)
        # 1.6.8.8 R3-1: mot nut dich vua phan ngan sach ngay con lai.
        self.btn_today = ttk.Button(
            self._run_row1, text="Dịch tiếp hôm nay",
            command=self._today_start)
        self.btn_today.pack(side="left", padx=3)
        self.progress = ttk.Progressbar(run, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(10, 3))
        run.bind("<Configure>", lambda _e: self._fit_run_row(), add="+")
        # Dong duoi: buoc hien tai (% + viec dang lam, chu dam) ben trai,
        # trang X/Y + thoi gian con lai ben phai.
        _st = ttk.Frame(foot)
        _st.pack(fill="x", padx=8, pady=(0, 1))
        self._progress_row = _st
        self.batch_label = ttk.Label(_st, text="", style="Progress.TLabel")
        self.batch_label.pack(side="right")
        # 1.6.8.8 R2-3/C4: Google hom nay + ngay du kien xong, cung hang
        # tien do (khong them hang, man 125% khong bi day xuong).
        self.budget_label = ttk.Label(_st, text="", style="Muted.TLabel")
        self.budget_label.pack(side="right", padx=(8, 8))
        self.progress_label = _UserLabel(_st, text="", style="Progress.TLabel")
        self.progress_label.pack(side="left", fill="x", expand=True)
        foot.bind(
            "<Configure>",
            lambda _e: foot.winfo_width() > 100
            and self.progress_label.configure(
                wraplength=max(200, foot.winfo_width() - self.batch_label.winfo_reqwidth() - 40)
            ),
            add="+",
        )
        # N3 (user 22:00): the bao "Google tam khong dung duoc" - KHONG phai hop
        # thoai chan; an cho toi khi translator hoi (xem _show_offline_decision).
        self._run_foot = foot
        self._offline_card = self._build_offline_card(foot)
        # FIXE (user 2026-11-26 22:44 "Đổi chế độ là có lựa chọn trong đó đấy nhé"):
        # the TAM DUNG (an mac dinh) - 3 lua chon che do + nut Tiep tuc dich.
        self._pause_card = self._build_pause_card(foot)
        self._lens_card = self._build_lens_card(foot)  # 1.6.8: the cho Google Lens (che do OCR Chi Lens, an)
        self._ar_card = self._build_ar_card(foot)  # (D) tu dich tiep: the dem nguoc (an)
        self._packwait_card = self._build_packwait_card(foot)  # FIXI-P (H-2): cho tai bo offline (an)
        self._wait_panel = self._build_wait_panel(foot)  # 1.6.8.8 (2): bang chan/CAPTCHA/mat mang (an)
        # Hang Google Dich (fix45, user 07:24/07:25).
        self._run_row2 = self._build_google_row(foot)
        self._run_row2.pack(fill="x", padx=4, pady=(2, 3))
        self._run_row2.bind("<Configure>", self._fit_google_combo, add="+")
        # --- 4. Ket qua: mo file/thu muc/bao cao (hang 1) + xuat them (hang 2).
        # SAVE: tieu de the = "4. Ket qua" + dong tom tat lua chon "Luu & mo"
        # dang dung + nut "Doi…" (chi tiet chi o Cai dat -> khong lap noi dung).
        _exl = ttk.Frame(body)
        ttk.Label(
            _exl, text=self.t("t1_export_title"), style="TLabelframe.Label", font=_ui_font(11, bold=True)
        ).pack(side="left")
        # FIXF-P (banner B3): 2 nhan tom tat dung kieu KHONG vien (CardMuted/CardLink,
        # borderwidth 0) -> tieu de the cao bang chu tieu de "4. Kết quả" (do Linux
        # x1.25: 23 px thay vi 26 px). Truoc day vien 2 px cua TLabel lam the cao
        # them 3 px; bat song ngu (hang chon kieu song ngu) day hang nut Ket qua ra
        # ngoai man hinh 1366x768 @125% 1 px.
        self._save_summary = ttk.Label(_exl, text="", style="CardMuted.TLabel")
        self._save_summary.pack(side="left", padx=(10, 4))
        self.btn_save_change = ttk.Label(
            _exl, text=self.t("btn_save_change"), style="CardLink.TLabel", cursor="hand2"
        )
        self.btn_save_change.pack(side="left")
        self.btn_save_change.bind("<Button-1>", lambda _e: self._goto_save_settings())
        ex = ttk.LabelFrame(body, labelwidget=_exl)
        ex.pack(fill="x", padx=10, pady=2)
        self._export_card = ex
        self._refresh_save_summary()
        _ex_util = ttk.Frame(ex)
        _ex_util.pack(fill="x", pady=(4, 0))
        self.btn_open_result = ttk.Button(
            _ex_util, text=self.t("btn_open_result"), command=self._open_result_file
        )
        self.btn_open_result.pack(side="left", padx=4)
        self.btn_open_outdir = ttk.Button(
            _ex_util, text=self.t("btn_open_outdir"), command=self._open_outdir
        )
        self.btn_open_outdir.pack(side="left", padx=4)
        ttk.Button(
            _ex_util, text=self.t("btn_report"), command=lambda: self._show_report(silent=False)
        ).pack(
            side="left", padx=4
        )
        # 1.6.8.3 DON: "Chi tiết lỗi" GOP vao nut "Báo cáo" (bao cao da liet ke trang/doan loi + ly do).
        # fix45 E2/E6: 5 dinh dang "Xuat them" gom vao 1 nut menu cung hang
        # (truoc: ca 1 hang nut rieng ~45px -> o 1366x768 125% hang nay nam
        # duoi mep, phai cuon moi thay - do bang tests/test_fix45_ui.py).
        # SAVE: ban dich chinh (PDF giu bo cuc) TU GHI sau khi dot dich xong
        # (_after_job_outputs, theo "Luu ban dich vao") roi tu mo; truoc v1.6.7
        # cau nay noi "da tu tao khi dich" nhung thuc te chi co khi bam Xuat
        # them (do 2026-11-27). Xuat them dinh dang khac la viec it dung.
        self.btn_export_more = ttk.Menubutton(
            _ex_util, text=self.t("lbl_export_more").rstrip(" :\u00a0")
        )  # TMenubutton tu ve mui ten ▾
        _m = tk.Menu(self.btn_export_more, tearoff=False)
        # SAVE: "Luu ban sao o cho khac…" (SAO CHEP file da luu, khong di chuyen).
        # 1.6.8.3 DON: BO "Lưu bản sao ở chỗ khác", "PDF giữ nguyên bố cục", "PDF song ngữ", "DOCX", "Word giữ bố cục
        # (bản dịch / song ngữ)", "EPUB", "TXT" (trung "Xuất ra" + "Kèm bản song ngữ"; doi lua chon la tu tao dang moi tu
        # ban dich da luu); "Quên các chỗ đã sửa trong Word" GOP vao Cai dat > Nang cao. Giu 3 muc D1 cua 1.6.8.2.
        # 1.6.8.2 D1 (0b (m)(n)): Word theo khoang trang / theo chuong; nhap / quen cho ban da sua trong Word
        _m.add_command(label=self.t("btn_word_flow_range"), command=lambda: self._export_word_range("translation"))
        _m.add_command(label=self.t("btn_word_flow_chap"), command=lambda: self._export_word_chapters("translation"))
        _m.add_command(label=self.t("btn_word_import"), command=lambda: self._import_word_fixes())
        self.btn_export_more["menu"] = _m
        self.export_menu = _m
        self.btn_export_more.pack(side="left", padx=(12, 4))
        _ex_util.pack_configure(pady=(3, 3))
        # Bang trang + xem truoc (SachDich co them, giu nguyen).
        mid = ttk.PanedWindow(body, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=10, pady=6)
        left = ttk.Frame(mid)
        self.page_tree = ttk.Treeview(
            left, columns=("page", "conf", "state"), show="headings", height=7
        )
        self.page_tree.heading("page", text=self.t("col_page"))
        self.page_tree.heading("conf", text=self.t("col_conf"))
        self.page_tree.heading("state", text=self.t("col_state"))
        self.page_tree.column("page", width=60)
        # 1.6.8.3 N10 (AU 15): "không cần OCR" bi cat o 96 px @125% -> do bang chieu rong chu that + khong co lai.
        try:
            import tkinter.font as _tkf_c

            _cw = max(_tkf_c.nametofont("TkDefaultFont").measure(self.t(_k)) for _k in ("conf_no_ocr", "col_conf")) + 24
        except Exception:  # noqa: BLE001
            _cw = 140
        self.page_tree.column("conf", width=max(120, _cw), minwidth=max(120, _cw), stretch=False)
        self.page_tree.column("state", width=200)
        self.page_tree.bind("<<TreeviewSelect>>", self._on_page_select)
        # Double-click dong trang co loi/canh bao -> mo hop Chi tiet loi (A-12).
        self.page_tree.bind("<Double-1>", self._on_page_double_click)
        self.tree_hint = ttk.Label(
            left, text=self.t("hint_pages"), style="Muted.TLabel", wraplength=260
        )
        # fix45 E6: goi y pack o DAY truoc bang -> thieu cho thi bang co lai,
        # chu goi y khong bi ep con 10px (do that o 1366x768).
        self.tree_hint.pack(side="bottom", fill="x", padx=2, pady=(6, 0))
        self.page_tree.pack(fill="both", expand=True)
        mid.add(left, weight=1)
        right = ttk.Frame(mid)
        ttk.Label(right, text=self.t("lbl_orig"), style="Heading.TLabel").pack(
            anchor="w", pady=(0, 2)
        )
        self.orig_text = ScrolledText(
            right, height=5, width=40, wrap="word", font=_ui_font(11), undo=True, maxundo=-1, autoseparators=True
        )  # G9: Ctrl+Z / Ctrl+Y; width=40 (1.6.8.7) khong keo reqwidth cua so
        self.orig_text.pack(fill="both", expand=True)
        ttk.Label(right, text=self.t("lbl_trans"), style="Heading.TLabel").pack(
            anchor="w", pady=(4, 2)
        )
        self.trans_text = ScrolledText(
            right, height=5, width=40, wrap="word", font=_ui_font(11), undo=True, maxundo=-1, autoseparators=True
        )
        self.trans_text.pack(fill="both", expand=True)
        self._bind_undo(self.orig_text)
        self._bind_undo(self.trans_text)
        mid.add(right, weight=3)
        self._pane_set(self.orig_text, "", "hint_orig")
        self._pane_set(self.trans_text, "", "hint_trans")
        self._refresh_file_list()
        self._refresh_opts_hint()

    # ------------------------------------------------------------------ TAB 2
    def _build_tab_review(self):
        t = self.tab_review
        top = ttk.Frame(t)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Label(top, text=self.t("lbl_page")).pack(side="left")
        self.review_page = ttk.Combobox(top, state="readonly", width=10)
        self.review_page.pack(side="left", padx=4)
        self.review_page.bind("<<ComboboxSelected>>", lambda e: self._load_review_page())
        ttk.Button(top, text=self.t("btn_reocr"), command=self._reocr_page).pack(
            side="left", padx=6
        )
        ttk.Button(top, text=self.t("btn_apply_review"), command=self._apply_review).pack(
            side="left", padx=6
        )
        ttk.Button(top, text=self.t("btn_mark_reviewed"), command=self._mark_reviewed).pack(
            side="left", padx=6
        )
        # T5 (user 22:56): soat chu vang nhanh - dong rieng duoi (khong lam dai
        # hang nut tren); F3 / Shift+F3 / F4 bat o ca cua so (xem _rv_bind_keys).
        nav = ttk.Frame(t)
        nav.pack(fill="x", padx=10, pady=(0, 6))
        self.btn_rv_prev = ttk.Button(nav, text=self.t("btn_rv_prev"), command=lambda: self._rv_goto(-1))
        self.btn_rv_prev.pack(side="left")
        self.btn_rv_next = ttk.Button(nav, text=self.t("btn_rv_next"), command=lambda: self._rv_goto(1))
        self.btn_rv_next.pack(side="left", padx=(6, 0))
        self.btn_rv_ok = ttk.Button(nav, text=self.t("btn_rv_ok"), command=self._rv_mark_current)
        self.btn_rv_ok.pack(side="left", padx=(6, 0))
        # 1.6.8 lean 3: dich lai DUNG 1 khoi (Ctrl+R) - khoi chua chu vang dang chon / con tro
        self.btn_rv_block = ttk.Button(nav, text=self.t("btn_rv_block"), command=self._retranslate_block)
        self.btn_rv_block.pack(side="left", padx=(6, 0))
        self.rv_count_label = ttk.Label(nav, text="", style="Heading.TLabel")
        self.rv_count_label.pack(side="left", padx=(12, 0))
        # 1.6.8 C3: soat theo muc nguy hiem (so/lieu/don vi truoc) - mac dinh BAT; dem
        # theo TUNG NHOM luon hien (khong an nhom nao).
        self.rv_risk_var = tk.BooleanVar(value=self.settings.get("review_risk_first", True) is not False)
        self.chk_rv_risk = ttk.Checkbutton(nav, text=self.t("chk_rv_risk"), variable=self.rv_risk_var,
                                           command=self._rv_risk_toggled)
        self.chk_rv_risk.pack(side="left", padx=(12, 0))
        self.rv_group_label = ttk.Label(t, text="", style="Muted.TLabel")
        self.rv_group_label.pack(fill="x", padx=10, pady=(0, 4))
        self._rv_cur = None  # (page_idx, start, end, key) muc dang chon
        self._rv_cache = {}
        self._rv_bind_keys()
        mid = ttk.PanedWindow(t, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        lf = ttk.Frame(mid)
        _oi = ttk.Label(lf, text=self.t("lbl_orig_image"), style="Heading.TLabel", wraplength=300)
        _oi.pack(anchor="w", pady=(0, 2))
        # fix45 E6: tieu de dai (fr 125%) tu xuong dong theo be rong khung.
        lf.bind("<Configure>", lambda e, w=_oi: w.configure(wraplength=max(120, e.width - 8)), add="+")
        self.img_label = ttk.Label(lf, text=self.t("lbl_no_page"), wraplength=300, justify="center")
        # final3: chu thay anh (fr 125% "(Page de texte — pas d'image scannée)")
        # tu xuong dong theo be rong khung, khong bi cat.
        lf.bind("<Configure>", lambda e: self.img_label.configure(wraplength=max(120, e.width - 8)), add="+")
        self.img_label.pack(fill="both", expand=True)
        mid.add(lf, weight=1)
        rf = ttk.Frame(mid)
        ttk.Label(rf, text=self.t("lbl_ocr_text"), style="Heading.TLabel").pack(
            anchor="w", pady=(0, 2)
        )
        self.review_text = ScrolledText(
            rf, width=40, wrap="word", font=_mono_font(11), undo=True, maxundo=-1, autoseparators=True
        )  # G9
        # T5: danh sach "Tu can xem lai" pack o DAY khung TRUOC o chu (o chu gian ra
        # sau) - truoc day o chu chiem het chieu cao, danh sach bi day ra ngoai man
        # 1366x768@125% (anh 03-tab-review cua SAVE khong thay danh sach).
        self._low_list_box = ttk.Frame(rf)
        self._low_list_box.pack(side="bottom", fill="x")
        self.review_text.pack(fill="both", expand=True)
        self._bind_undo(self.review_text)
        self.review_text.tag_config("low", background="#fff3a3", foreground="#000000")
        # T5: chu vang da soat -> bo nen vang, gach chan cham (van thay la tu tung bi
        # gan co); chu dang chon (F3) -> nen cam dam, noi tren cung.
        self.review_text.tag_config("lowdone", underline=True)
        self.review_text.tag_config("lowcur", background="#ff9e3d", foreground="#000000")
        self.review_text.tag_raise("lowcur")
        ttk.Label(self._low_list_box, text=self.t("lbl_low_words"), style="Heading.TLabel").pack(
            anchor="w", pady=(6, 0)
        )
        self.low_list = tk.Listbox(self._low_list_box, height=4)
        self.low_list.pack(fill="x")
        # T5: bam 1 tu trong danh sach -> nhay toi lan dau (chua soat) cua tu do.
        self.low_list.bind("<<ListboxSelect>>", lambda _e: self._rv_goto_word())
        mid.add(rf, weight=2)

    def _refresh_review_pages(self):
        vals = [self.t("review_page_fmt", n=p["page_no"] + 1) for p in self.pages]
        self.review_page["values"] = vals
        if vals and not self.review_page.get():
            self.review_page.set(vals[0])
            self._load_review_page()
        self._rv_update_count()  # T5: "con N chu vang can soat" theo trang moi den

    def _load_review_page(self):
        sel = self.review_page.get()
        if not sel:
            return
        idx = int(sel.split()[1]) - 1
        if idx >= len(self.pages):
            return
        p = self.pages[idx]
        self.review_text.delete("1.0", "end")
        self.review_text.insert("1.0", p.get("orig", ""))
        try:  # G9: trang khac -> Ctrl+Z khong quay ve chu trang truoc
            self.review_text.edit_reset()
            self.review_text.edit_modified(False)
        except tk.TclError:
            pass
        # To vang tu tin cay thap. T5: khop NGUYEN TU (truoc: chuoi con -> to ca
        # 'the' trong 'there'); chu da soat -> gach chan, khong nen vang.
        low = set(p.get("low_words", []))
        self._rv_paint(idx)
        self.low_list.delete(0, "end")
        for w in sorted(low):  # fix45/heavy: liet ke DU (truoc chi 80 tu dau)
            self.low_list.insert("end", w)
        # Anh xem truoc (neu co duong dan anh trang)
        img_path = p.get("image")
        if img_path and os.path.exists(img_path) and ImageTk is not None:
            try:
                im = Image.open(img_path)
                im.thumbnail((520, 640))
                self._photo = ImageTk.PhotoImage(im)
                self.img_label.config(image=self._photo, text="")
            except Exception:
                self.img_label.config(text=self.t("lbl_img_unreadable"), image="")
        else:
            self.img_label.config(text=self.t("lbl_img_text_page"), image="")
        self._rv_update_count()

    # -- T5: soat chu vang nhanh -------------------------------------------
    def _rv_bind_keys(self):
        for seq, fn in (("<F3>", lambda: self._rv_goto(1)), ("<Shift-F3>", lambda: self._rv_goto(-1)),
                        ("<F4>", self._rv_key_ok), ("<Control-r>", self._rv_key_block),
                        ("<Control-R>", self._rv_key_block)):
            self.bind(seq, lambda _e, f=fn: (f(), "break")[1])

    def _rv_key_ok(self):
        try:
            on_review = self.nb.select() == str(self.tab_review)
        except tk.TclError:
            on_review = False
        if on_review and self._rv_cur is not None:
            self._rv_mark_current()
        else:
            self._rv_goto(1)

    def _rv_key_block(self):
        """1.6.8 lean 3: Ctrl+R chi co tac dung khi dang o tab Hieu chinh."""
        try:
            if self.nb.select() != str(self.tab_review):
                return None
        except tk.TclError:
            return None
        return self._retranslate_block()

    def _rv_review_idx(self):
        sel = self.review_page.get() if getattr(self, "review_page", None) is not None else ""
        try:
            idx = int(sel.split()[1]) - 1
        except (ValueError, IndexError, AttributeError):
            return None
        return idx if 0 <= idx < len(self.pages) else None

    def _rv_current_items(self, idx):
        from . import review_nav

        try:
            txt = self.review_text.get("1.0", "end-1c")
        except tk.TclError:
            txt = None
        return review_nav.page_items(self.pages[idx], text=txt)

    def _rv_paint(self, idx):
        rt = self.review_text
        for tg in ("low", "lowdone", "lowcur"):
            rt.tag_remove(tg, "1.0", "end")
        cur = getattr(self, "_rv_cur", None)
        for s0, e0, _w, key, done in self._rv_current_items(idx):
            a, b = f"1.0+{s0}c", f"1.0+{e0}c"
            rt.tag_add("lowdone" if done else "low", a, b)
            if cur is not None and cur[0] == idx and cur[3] == key:
                rt.tag_add("lowcur", a, b)

    def _rv_update_count(self):
        from . import review_nav

        lb = getattr(self, "rv_count_label", None)
        if lb is None:
            return (0, 0)
        left, total = review_nav.counts(self.pages, getattr(self, "_rv_cache", None))
        self._rv_update_groups()
        if total == 0:
            txt = self.t("rv_none")
        elif left == 0:
            txt = self.t("rv_all_done")
        else:
            txt = self.t("rv_left", n=left)
        try:
            lb.config(text=txt)
            st = "normal" if left else "disabled"
            for b in (self.btn_rv_prev, self.btn_rv_next):
                b.config(state=st)
            self.btn_rv_ok.config(state="normal" if (left and self._rv_cur is not None) else "disabled")
        except tk.TclError:
            pass
        return left, total

    def _rv_risk_toggled(self):
        self.settings["review_risk_first"] = bool(self.rv_risk_var.get())
        try:
            config.save_settings(self.settings)
        except Exception:  # noqa: BLE001
            pass
        self._rv_update_count()

    def _rv_group_text(self):
        """1.6.8 C3: 'Số/liều/đơn vị 2/5 · Thuốc/viết tắt 0/1 · ...' (con/tong) cho MOI nhom."""
        from . import review_nav

        idx = self._rv_review_idx()
        cur = None
        if idx is not None:
            try:
                cur = (idx, self.review_text.get("1.0", "end-1c"), self._rv_current_items(idx))
            except tk.TclError:
                cur = None
        gc = review_nav.group_counts(self.pages, getattr(self, "_rv_cache", None), current=cur)
        if not sum(v[1] for v in gc.values()):
            return "", gc
        parts = [self.t("rv_grp_" + g, l=gc[g][0], n=gc[g][1]) for g in review_nav.RISK_GROUPS]
        return " · ".join(parts), gc

    def _rv_update_groups(self):
        lb = getattr(self, "rv_group_label", None)
        if lb is None:
            return None
        try:
            txt, gc = self._rv_group_text()
            lb.config(text=txt)
            return gc
        except Exception:  # noqa: BLE001
            return None

    def _rv_select_page(self, idx):
        vals = list(self.review_page.cget("values") or ())
        if idx < len(vals) and self.review_page.get() != vals[idx]:
            self.review_page.set(vals[idx])
            self._load_review_page()

    def _rv_goto(self, direction=1):
        """F3 / Shift+F3: nhay toi chu vang CHUA soat ke tiep / truoc (qua trang,
        vong lai dau sach), mo tab Hieu chinh OCR, to cam + chon chu."""
        from . import review_nav

        if not self.pages:
            self._rv_update_count()
            return None
        try:
            self._refresh_review_pages()
        except tk.TclError:
            pass
        idx = self._rv_review_idx()
        if idx is None:
            idx = 0
        cur = getattr(self, "_rv_cur", None)
        if cur is not None and cur[0] == idx:
            pos = cur[1]
        else:
            # chua chon chu nao tren trang nay -> F3 tu DAU trang, Shift+F3 tu CUOI trang
            pos = -1 if direction >= 0 else 1 << 30
        if getattr(self, "rv_risk_var", None) is not None and self.rv_risk_var.get():
            try:
                _ct = self.review_text.get("1.0", "end-1c")
            except tk.TclError:
                _ct = None
            hit = review_nav.find_next_risk(self.pages, idx, pos, direction, cache=self._rv_cache,
                                            current_items=self._rv_current_items(idx), current_text=_ct)
        else:
            hit = review_nav.find_next(self.pages, idx, pos, direction, cache=self._rv_cache,
                                       current_items=self._rv_current_items(idx))
        try:
            self.nb.select(self.tab_review)
        except tk.TclError:
            pass
        if hit is None:
            self._rv_cur = None
            left, total = self._rv_update_count()
            self.set_status(self.t("rv_all_done") if total else self.t("rv_none"))
            return None
        pi, it = hit
        self._rv_select_page(pi)
        # trang vua mo: tinh lai vi tri tren chu dang hien (khoa giu nguyen)
        items = self._rv_current_items(pi)
        it = next((x for x in items if x[3] == it[3]), it)
        self._rv_cur = (pi, it[0], it[1], it[3])
        self._rv_paint(pi)
        a, b = f"1.0+{it[0]}c", f"1.0+{it[1]}c"
        rt = self.review_text
        try:
            rt.tag_remove("sel", "1.0", "end")
            rt.tag_add("sel", a, b)
            rt.mark_set("insert", b)
            rt.see(a)
            rt.focus_set()
        except tk.TclError:
            pass
        left, _t = self._rv_update_count()
        _msg = self.t("rv_at", w=it[2], p=pi + 1, n=left)
        try:  # 1.6.8 y 5: goi y tu chu user da sua truoc day (chu VAN vang, khong tu thay)
            from . import user_fixes

            _sg = user_fixes.suggest(it[2], self.settings)
            if _sg:
                _msg += self.t("rv_fix_hint", y=_sg[0], n=_sg[1])
        except Exception:  # noqa: BLE001
            pass
        self.set_status(_msg)
        return hit

    def _rv_goto_word(self):
        try:
            sel = self.low_list.curselection()
            w = self.low_list.get(sel[0]) if sel else None
        except tk.TclError:
            w = None
        idx = self._rv_review_idx()
        if not w or idx is None:
            return None
        items = self._rv_current_items(idx)
        it = next((x for x in items if x[2] == w and not x[4]), None) or next(
            (x for x in items if x[2] == w), None)
        if it is None:
            return None
        self._rv_cur = (idx, it[0] - 1, it[1], None)
        return self._rv_goto(1)

    def _rv_mark_current(self):
        """F4 / nut "Da soat": chu dang chon -> da soat (N giam 1), nhay tiep."""
        from . import review_nav

        cur = getattr(self, "_rv_cur", None)
        if cur is None or cur[3] is None or not (0 <= cur[0] < len(self.pages)):
            return self._rv_goto(1)
        review_nav.mark(self.pages[cur[0]], cur[3])
        left, total = self._rv_update_count()
        if left == 0:
            self._rv_cur = None
            self._rv_paint(cur[0])
            self._rv_update_count()
            self.set_status(self.t("rv_all_done"))
            self.log("✓ " + self.t("rv_all_done"))
            return None
        return self._rv_goto(1)

    def _reocr_page(self):
        """Chay lai OCR that cho trang dang chon (che do DOC KY: 2 engine
        so sanh cheo), roi dich lai ngay. Chay o luong rieng de khong treo UI."""
        sel = self.review_page.get()
        if not sel:
            return
        idx = int(sel.split()[1]) - 1
        if idx >= len(self.pages):
            return
        page = self.pages[idx]
        src_path = page.get("source")
        if not src_path or not os.path.exists(src_path):
            messagebox.showwarning(
                self.t("warn_no_src_title"),
                self.t("warn_no_src_body"),
            )
            return
        if self._needs_tesseract() and not available_engines(self.tesseract_cmd):  # 1.6.8.3: Chi Lens khong do may
            messagebox.showwarning(
                self.t("warn_no_engine_title"),
                self.t("warn_no_engine_body"),
            )
            return
        self.set_status(self.t("status_reocr", n=idx + 1))
        self.log(self.t("log_reocr", n=idx + 1))
        # FIXH-P (G3g G-2, duong "Chay lai OCR trang nay"): doc tuy chon tren LUONG
        # GIAO DIEN; giu ban truoc khi OCR lai de chi dich lai khoi DOI chu (theo che
        # do HIEN TAI, khong hoi - FIXM).
        _opts0 = self._current_options()
        _old_orig, _old_trans = page.get("orig"), page.get("trans")

        def _run():
            try:
                opts = dict(_opts0)
                opts["ocr_careful"] = True
                pg_in_file = page.get("page_in_file")
                if pg_in_file is not None:
                    img = pdf_render_page(src_path, pg_in_file, dpi=scan_ocr_dpi_path(
                        src_path, pg_in_file, int(opts.get("ocr_dpi", 300))))
                else:
                    img = load_image(src_path)
                # OCRV: OCR lai 1 trang ngoai dot dich -> tu mo/dong vong doi bo
                # doc lai (thong bao + tat llama-server khi xong); trong dot thi dung chung.
                vlm_own = False
                try:
                    ocr_vlm = _mod_if_loaded("ocr_vlm")  # 1.6.8.3: "Kỹ nhất" bo -> khong nap
                    if ocr_vlm is None:
                        raise ImportError("ocr_vlm not loaded")
                    if not ocr_vlm.job_active():
                        ocr_vlm.begin_job(self._vlm_notify)
                        vlm_own = True
                    ocr_vlm.set_page(str(idx + 1))
                except Exception:  # noqa: BLE001
                    ocr_vlm = None
                try:
                    res = ocr_page(img, opts["src_lang"], opts, self.tesseract_cmd)
                finally:
                    if vlm_own:
                        try:
                            ocr_vlm.end_job()
                        except Exception:  # noqa: BLE001
                            pass
                page["orig"] = res["text"]
                page["ocr_conf"] = res["avg_conf"]
                page["low_words"] = res["low_conf_words"]
                page["low_done"] = []  # T5: OCR lai -> chu vang moi, soat lai tu dau
                page["warnings"] = list(res["warnings"])
                _ocr_meta(page, res, img)
                page["reviewed"] = False
                self._translate_page(idx, _old_orig, _old_trans, opts=opts)
                self.job_queue.put(("log", self.t("log_reocr_done", n=idx + 1, c=res["avg_conf"])))
                self.job_queue.put(("reocr_done", idx))
            except Exception as e:
                self.job_queue.put(("log", self.t("log_reocr_error", n=idx + 1, e=_safe_err(e, self._lang))))
                self.job_queue.put(("reocr_done", idx))

        threading.Thread(target=_run, daemon=True).start()

    def _apply_review(self):
        sel = self.review_page.get()
        if not sel:
            return
        try:
            idx = int(sel.split()[1]) - 1
        except (ValueError, IndexError):
            return
        if idx < 0 or idx >= len(self.pages):
            messagebox.showwarning(self.t("warn_expired_title"), self.t("warn_expired_body"))
            return
        p = self.pages[idx]
        new_orig = self.review_text.get("1.0", "end").strip()
        if new_orig == p.get("orig", "").strip():
            messagebox.showinfo(self.t("info_nochange_title"), self.t("info_nochange_body"))
            return
        # FIXH-P (G3g G-2): nho ban goc + ban dich TRUOC khi sua -> Ap dung chi
        # dich lai DUNG cac khoi user da sua, khoi khong sua giu nguyen ban hien co.
        _old_orig, _old_trans = p.get("orig", ""), p.get("trans", "")
        try:  # 1.6.8 y 5: nho chu vang -> chu user sua (chi de GOI Y lan sau, khong tu thay)
            from . import user_fixes

            user_fixes.learn(_old_orig, new_orig, p.get("low_words"), self.settings)
        except Exception:  # noqa: BLE001
            pass
        p["orig"] = new_orig
        p["reviewed"] = True
        # Dich lai o LUONG NEN (nhu nut Chay lai OCR): dich dong bo tren
        # UI thread se dong bang ca giao dien trong luc cho mang.
        self.set_status(self.t("status_retrans", n=idx + 1))
        self.log(self.t("log_retrans", n=idx + 1))

        # FIXH-P: doc tuy chon tren LUONG GIAO DIEN (Tk khong an toan tu luong nen).
        _opts = self._current_options()

        def _run(idx=idx, _oo=_old_orig, _ot=_old_trans, _op=_opts):
            try:
                self._translate_page(idx, _oo, _ot, opts=_op)
                self.job_queue.put(("log", self.t("log_retrans_done", n=idx + 1)))
                self.job_queue.put(("page", None))
            except Exception as e:
                self.job_queue.put(("log", self.t("log_retrans_error", n=idx + 1, e=_safe_err(e))))
            self.job_queue.put(("reapply_done", idx))

        threading.Thread(target=_run, daemon=True).start()

    def _rv_block_at_cursor(self):
        """1.6.8 lean 3: so thu tu khoi (doan cach nhau '\n\n', cung cach _retranslate_edited) chua con tro
        trong o chu goc cua tab Hieu chinh. None khi khong xac dinh."""
        try:
            pos = self.review_text.index("insert")
            before = self.review_text.get("1.0", pos)
        except (tk.TclError, AttributeError):
            return None
        return before.count("\n\n")

    def _retranslate_block(self):
        """1.6.8 lean 3: dich lai DUNG 1 khoi (khoi chua con tro / chu vang dang chon), theo che do HIEN
        TAI; cac khoi khac giu nguyen, khong gui di dau. Ctrl+R hoac nut "Dich lai khoi nay"."""
        idx = self._rv_review_idx()
        if idx is None:
            return None
        p = self.pages[idx]
        cur = getattr(self, "_rv_cur", None)
        if cur is not None and cur[0] == idx and cur[1] is not None and cur[1] >= 0:
            try:
                self.review_text.mark_set("insert", f"1.0+{int(cur[1])}c")
            except tk.TclError:
                pass
        j = self._rv_block_at_cursor()
        shown = self.review_text.get("1.0", "end").strip()
        if shown != str(p.get("orig") or "").strip():
            messagebox.showinfo(self.t("info_block_unapplied_title"), self.t("info_block_unapplied_body"))
            return None
        blocks = str(p.get("orig") or "").split("\n\n")
        if j is None or not (0 <= j < len(blocks)) or not blocks[j].strip():
            self.set_status(self.t("status_block_none"))
            return None
        if self._busy_block_retrans():
            return None
        self.set_status(self.t("status_block_retrans", b=j + 1, n=idx + 1))
        self.log(self.t("status_block_retrans", b=j + 1, n=idx + 1))
        _opts = self._current_options()
        _oo, _ot = p.get("orig", ""), p.get("trans", "")
        self._block_retrans_running = True

        def _run(idx=idx, j=j, _op=_opts, _oo=_oo, _ot=_ot):
            try:
                ok = App._retranslate_edited(self, self.pages[idx], _op, _oo, _ot, force={j})
                self.job_queue.put(("log", self.t("log_block_retrans_done" if ok else "log_block_retrans_nomap",
                                                  b=j + 1, n=idx + 1)))
                self.job_queue.put(("page", None))
            except Exception as e:  # noqa: BLE001
                self.job_queue.put(("log", self.t("log_retrans_error", n=idx + 1, e=_safe_err(e))))
            finally:
                self._block_retrans_running = False
            self.job_queue.put(("reapply_done", idx))

        threading.Thread(target=_run, daemon=True).start()
        return j

    def _busy_block_retrans(self):
        if getattr(self, "_block_retrans_running", False) or self._job_active():
            self.set_status(self.t("status_block_busy"))
            return True
        return False

    def _mark_reviewed(self):
        sel = self.review_page.get()
        if not sel:
            return
        try:
            idx = int(sel.split()[1]) - 1
        except (ValueError, IndexError):
            return
        if idx < 0 or idx >= len(self.pages):
            messagebox.showwarning(self.t("warn_expired_title"), self.t("warn_expired_body"))
            return
        self.pages[idx]["reviewed"] = True
        try:  # T5: duyet ca trang = moi chu vang cua trang da soat
            from . import review_nav

            review_nav.mark_page(self.pages[idx])
            if getattr(self, "_rv_cur", None) and self._rv_cur[0] == idx:
                self._rv_cur = None
            if self._rv_review_idx() == idx:
                self._rv_paint(idx)
        except Exception:  # noqa: BLE001
            pass
        self._refresh_tree()
        self._rv_update_count()
        self.log(self.t("log_reviewed", n=idx + 1))

    # ------------------------------------------------------------------ file
    def _add_pdf(self):
        files = filedialog.askopenfilenames(
            title=self.t("dlg_pdf"), filetypes=[("PDF", "*.pdf")], initialdir=self._src_initialdir()
        )
        if files:
            self._remember_src_dir(files)
            self.add_paths(files)



    def _add_folder(self):
        # B-02: nhan ca PDF/Office/anh trong thu muc (truoc day chi nhan anh,
        # thu muc toan PDF them 0 file ma khong bao gi).
        d = filedialog.askdirectory(title=self.t("dlg_folder"), initialdir=self._src_initialdir())
        if not d:
            return
        self._remember_src_dir([d], is_dir=True)  # SAVE
        found = scan_folder_files(d)
        if not found:
            messagebox.showwarning(
                self.t("folder_no_files_title"),
                self.t("folder_no_files_body", d=d),
            )
            return
        added = self.add_paths(found)
        if added:
            self.set_status(self.t("folder_added", n=added))
            self.log(self.t("folder_added", n=added))
        else:
            # Toan file trung: bao o thanh trang thai + log, khong bat
            # hop thoai vo co.
            self.set_status(self.t("folder_all_dup", n=len(found)))
            self.log(self.t("folder_all_dup", n=len(found)))

    def _remove_file(self):
        """Xoa file dang chon trong hang doi (nut X tren tung dong goi
        _remove_one truc tiep)."""
        if self._selected_file and self._selected_file in self.files:
            self._remove_one(self._selected_file)

    def _remove_one(self, path):
        """✕ cua 1 dong (1.6.8.3 K3): bo file khoi danh sach VA khoi moi dang ky (dot tam dung tren dia, tu dich tiep,
        nang cap, viec ghi file dang cho). File dang dich -> dung RIENG file do (dot chay tiep file khac).
        KHONG BAO GIO xoa file goc hay ban dich da luu."""
        if path not in self.files:
            return
        if self._file_exporting(path):
            self.set_status(self.t("export_busy_same"))
            return
        running = bool(self.job_thread and self.job_thread.is_alive())
        in_job = path in (getattr(self, "_job_files", None) or [])
        self.files.remove(path)
        self.file_statuses.pop(path, None)
        self._file_progress.pop(path, None)
        (getattr(self, "_file_phase", None) or {}).pop(path, None)
        if self._selected_file == path:
            self._selected_file = None
        self._forget_file_registrations([path])
        self._refresh_file_list()
        msg = self.t("log_removed", name=os.path.basename(path))
        if running and in_job:
            msg += self.t("log_removed_running")
        self.log(msg)
        self.set_status(msg)
        if running and in_job and not [f for f in (self._job_files or []) if f in self.files]:
            self._stop_job(ask=False)  # khong con file nao cua dot -> dung han

    def _forget_file_registrations(self, paths):
        """1.6.8.3 K3: go file khoi: paused_job.json (ghi lai khong co file do, het file -> xoa), tu dich tiep, danh sach
        nang cap (PendingUpgrades theo file goc), viec ghi cho (_pending_layout_targets / _pending_offline_layout /
        _target_spec / _auto_exported), dot dang chay (_skip_files). Chi sua ban ghi CUA APP, khong dung file nguoi dung."""
        if not paths:
            return
        keys = {os.path.normcase(os.path.abspath(p)) for p in paths}

        def _is(p):
            try:
                return os.path.normcase(os.path.abspath(str(p))) in keys
            except (TypeError, ValueError):
                return False

        if getattr(self, "_skip_files", None) is None:
            self._skip_files = set()
        self._skip_files |= set(paths)
        # 1. dot tam dung tren dia
        st = getattr(self, "_resume_state", None)
        if st is None:
            try:
                with open(self._resume_state_path(), encoding="utf-8") as fh:
                    st = json.load(fh)
            except Exception:  # noqa: BLE001
                st = None
        if isinstance(st, dict) and any(_is(f) for f in st.get("files") or []):
            left = [f for f in st.get("files") or [] if not _is(f)]
            if not left:
                self._clear_resume_state()
                self._job_paused = False
            else:
                st = dict(st, files=left, pages=[p for p in st.get("pages") or [] if not _is(p.get("source"))])
                if _is(st.get("active")):
                    st["active"] = None
                self._resume_state = st
                try:
                    path = self._resume_state_path()
                    tmp = path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as fh:
                        json.dump(st, fh, ensure_ascii=False, default=str)
                    os.replace(tmp, path)
                except Exception:  # noqa: BLE001
                    pass
        # 2. danh sach nang cap (file goc da bo -> khong tu dich lai / ghi lai)
        try:
            from .online_policy import PendingUpgrades as _PU

            _pu = _PU()
            for j in _pu.list(include_offline_only=True):
                if _is(j.get("src")):
                    _pu.remove(j["key"])
        except Exception:  # noqa: BLE001
            pass
        # 3. viec ghi file dang cho
        for attr in ("_pending_layout_targets", "_pending_offline_layout"):
            lst = getattr(self, attr, None)
            if lst:
                lst2 = [t for t in lst if not _is(t[0])]
                setattr(self, attr, lst2 or None)
        ts = getattr(self, "_target_spec", None) or {}
        for d, sp in list(ts.items()):
            if isinstance(sp, dict) and _is(sp.get("src")):
                ts.pop(d, None)
        # 4. tu dich tiep: khong con file nao can -> huy hen + dang ky tu chay
        jf = [f for f in (getattr(self, "_job_files", None) or []) if f in self.files]
        running = bool(self.job_thread and self.job_thread.is_alive())
        if not running and not jf:
            try:
                self._cancel_auto_resume()
            except Exception:  # noqa: BLE001
                pass
            try:
                self._ar_stop_countdown()
                self._ar_sync()
            except Exception:  # noqa: BLE001
                pass
        if not running:
            try:
                self.pages[:] = [p for p in self.pages if not _is(p.get("source"))]
                for _i, _p in enumerate(self.pages):
                    _p["page_no"] = _i
                self._refresh_tree()
            except Exception:  # noqa: BLE001
                pass
        try:
            self._refresh_start_button()
        except Exception:  # noqa: BLE001
            pass

    def _on_page_select(self, event):
        sel = self.page_tree.selection()
        if not sel:
            return
        if sel[0] == "live":
            # final3: dong trang dang dich / tam dung -> noi ro, khong hien
            # chu "Chua co noi dung - hay them file" (sai voi trang thai).
            self._show_live_preview()
            return
        try:
            idx = int(self.page_tree.item(sel[0], "values")[0]) - 1
        except (ValueError, IndexError, tk.TclError):
            return
        if 0 <= idx < len(self.pages):
            if sel[0] != self._auto_sel_iid:
                self._user_page_pick = idx  # user tu chon -> khong tu nhay trang
            self._show_page_preview(idx)

    def _show_page_preview(self, idx):
        """final3: Ban goc / Ban dich cua trang idx. Trang co that nhung
        khong co chu / chua co ban dich -> goi y DUNG voi trang do, khong
        dung chu 'hay them file roi bam Bat dau' (chi danh cho luc chua co
        dot dich nao)."""
        p = self.pages[idx]
        n = idx + 1
        self._pane_set(self.orig_text, p.get("orig", "") or "", "hint_page_no_text", n=n)
        if p.get("translate_error"):
            _hk = "hint_page_trans_error"
        elif p.get("blank") or not (p.get("orig") or "").strip():
            _hk = "hint_page_no_text"
        else:
            _hk = "hint_page_no_trans"
        self._pane_set(self.trans_text, p.get("trans", "") or "", _hk, n=n)

    def _live_page_info(self, pages=None):
        """(so_trang_toan_dot, stage_key_hien_thi) cua trang dang do, hoac None.
        So trang = so trang da xong cua cac file KHAC + chi so trong file + 1
        (cac file chay lan luot) -> dung ca khi su kien 'page' chua toi."""
        lp = getattr(self, "_live_page", None)
        if not lp:
            return None
        path, local_idx, total, stage_key = lp
        if (total and local_idx >= total) or path not in self.files:
            return None
        pages = list(self.pages) if pages is None else pages
        others = sum(1 for p in pages if p.get("source") != path)
        mine = sum(1 for p in pages if p.get("source") == path)
        if local_idx < mine:
            return None  # trang nay da xong (su kien tien do toi truoc)
        no = others + local_idx + 1
        running = bool(self.job_thread and self.job_thread.is_alive())
        if self._user_pause.is_set() or not running:
            key = FILE_STATUS_PAUSED
        elif getattr(self, "_waiting_online", None):
            key = FILE_STATUS_WAIT_ONLINE  # N3: khop dong hang doi "Cho online"
        elif stage_key == "ocr":
            key = FILE_STATUS_OCR
        else:
            key = FILE_STATUS_TRANSLATING
        return no, key

    def _show_live_preview(self):
        info = self._live_page_info()
        if info is None:
            self._pane_set(self.orig_text, "", "hint_orig")
            self._pane_set(self.trans_text, "", "hint_trans")
            return
        no, key = info
        hk = "hint_page_live_paused" if key == FILE_STATUS_PAUSED else "hint_page_live"
        self._pane_set(self.orig_text, "", hk, n=no)
        self._pane_set(self.trans_text, "", hk, n=no)

    def _update_live_row(self):
        """final3: chi ve lai DONG trang dang do (khong dung lai ca bang moi
        su kien tien do - sach 500 trang van muot)."""
        tree = getattr(self, "page_tree", None)
        if tree is None:
            return
        pages = list(self.pages)
        if tree.exists("live"):
            tree.delete("live")
        info = self._live_page_info(pages)
        if info is not None:
            no, key = info
            tree.insert("", "end", iid="live", values=(no, "—", self.t("status_file_" + key)), tags=(key,))
            if hasattr(self, "tree_hint"):
                self.tree_hint.pack_forget()
        if not tree.get_children() or (info is not None and len(tree.get_children()) == 1):
            # chua co trang nao xong: dong dang do la noi dung duy nhat
            if info is not None:
                self._auto_sel_iid = "live"
                tree.selection_set("live")
            self._show_live_preview()

    def _refresh_file_list(self):
        """Ve lai hang doi (A-20/A-21): moi file 1 dong (badge mau + ten
        cat ngan + chi tiet trang/dung luong + bo dem + thanh rieng +
        nhan trang thai + nut Mo/Thu muc/X). Cap nhat tai cho (khong pha
        het widget) de chay muot; man hinh trong khi chua co file."""
        self._refresh_outfmt_state()  # 1.6.8.2: hang doi doi -> "Xuất ra:" (co PDF hay chi cung dinh dang)
        inner = getattr(self, "queue_inner", None)
        if inner is None:
            return
        for path in list(self._queue_rows):
            if path not in self.files:
                self._queue_rows[path]["frame"].destroy()
                del self._queue_rows[path]
        for f in self.files:
            row = self._queue_rows.get(f)
            if row is None:
                row = self._build_queue_row(f)
                self._queue_rows[f] = row
            self._update_queue_row(f, row)
            row["frame"].pack(fill="x", padx=2, pady=2)
        # fix45: hang doi rong -> an thanh nut tren (man hinh trong da co
        # nut Chon file/Chon thu muc - khong hien 2 bo nut trung nhau).
        qbar = getattr(self, "_queue_bar", None)
        if qbar is not None:
            if self.files and not qbar.winfo_manager():
                # thanh cuon chi duoc pack khi can (_fit_queue_height) -> dat
                # thanh nut truoc widget dau tien DANG duoc pack.
                _first = self.queue_scroll if self.queue_scroll.winfo_manager() else self.queue_canvas
                qbar.pack(fill="x", padx=4, pady=(4, 2), before=_first)
            elif not self.files and qbar.winfo_manager():
                qbar.pack_forget()
            self._refresh_outfmt_state()  # 1.6.8.2: dong xam "Xuất ra" theo thanh nut
        empty = getattr(self, "_queue_empty", None)
        if not self.files:
            if empty is None:
                empty = self._build_queue_empty()
                self._queue_empty = empty
            empty.pack(fill="x", padx=8, pady=8)
        elif empty is not None:
            empty.pack_forget()
        if hasattr(self, "queue_card"):
            self.queue_card.configure(text=self.t("queue_title", n=len(self.files)))
        inner.update_idletasks()
        self._fit_queue_height()
        self._refresh_start_button()

    def _queue_cap(self):
        """Chieu cao toi da vung hang doi (px): man thap (<900) ~2 dong."""
        try:
            return 240 if self.winfo_screenheight() >= 900 else 130
        except tk.TclError:
            return 240

    def _fit_queue_height(self):
        """The hang doi co gian theo noi dung: it file thi vua dung noi dung
        (KHONG thanh cuon), nhieu hon toi da _queue_cap() thi cuon trong the.
        Thanh cuon CHI hien khi noi dung cao hon vung nhin (realpc: truoc day
        luon hien, ca khi chi co 1 file / chua co file). Tra ve True neu can cuon."""
        canvas = getattr(self, "queue_canvas", None)
        inner = getattr(self, "queue_inner", None)
        sb = getattr(self, "queue_scroll", None)
        if canvas is None or inner is None:
            return False
        try:
            req = inner.winfo_reqheight()
            cap = self._queue_cap()
            want = min(max(req, 40), cap)
            if int(float(canvas.cget("height"))) != want:
                canvas.configure(height=want)
            need = req > want
            if sb is not None:
                if need and not sb.winfo_manager():
                    sb.pack(side="right", fill="y", padx=(0, 4), pady=(2, 4), before=canvas)
                elif not need and sb.winfo_manager():
                    sb.pack_forget()
                    canvas.yview_moveto(0)
            return need
        except tk.TclError:
            return False

    def _build_queue_row(self, path):
        """Tao 1 dong hang doi: badge 22 + ten/chi tiet + bo dem + thanh
        rieng 112x6 + nhan trang thai + nut Mo/Thu muc/X (A-20/A-21)."""
        p = self._palette()
        row = tk.Frame(
            self.queue_inner,
            bg=p["surface"],
            highlightbackground=p["border"],
            highlightthickness=1,
        )
        badge = tk.Label(
            row,
            text="•",
            bg=p["surface"],
            fg=p["text"],
            font=_ui_font(12, bold=True),
            width=2,
        )
        badge.pack(side="left", padx=(6, 2), pady=8)
        mid_f = tk.Frame(row, bg=p["surface"])
        mid_f.pack(side="left", fill="x", expand=True, padx=2, pady=4)
        name = tk.Label(
            mid_f,
            text="",
            bg=p["surface"],
            fg=p["text"],
            font=_ui_font(11, bold=True),
            anchor="w",
        )
        name.pack(fill="x")
        detail = tk.Label(
            mid_f,
            text="",
            bg=p["surface"],
            fg=p["muted"],
            font=_ui_font(9),
            anchor="w",
        )
        detail.pack(fill="x")
        counter = tk.Label(
            row,
            text="",
            bg=p["surface"],
            fg=p["text"],
            font=_ui_font(10, bold=True),
            width=7,
        )
        counter.pack(side="left", padx=4)
        bar = tk.Canvas(row, width=112, height=6, bg=p["tree_alt"], highlightthickness=0)
        bar.pack(side="left", padx=2)
        bar_rect = bar.create_rectangle(0, 0, 0, 6, fill=p["accent"], outline="")
        status = tk.Label(
            row,
            text="",
            bg=p["surface"],
            fg=p["text"],
            font=_ui_font(10, bold=True),
            width=self._queue_status_chars(),
            anchor="e",
        )
        status.pack(side="left", padx=4)
        open_btn = ttk.Button(
            row,
            text=self.t("btn_open"),
            width=6,
            command=lambda: self._open_file_output(path),
        )
        open_btn.pack(side="left", padx=2)
        folder_btn = ttk.Button(
            row,
            text=self.t("btn_open_dir"),
            width=8,
            command=lambda: self._open_dir_for(path),
        )
        folder_btn.pack(side="left", padx=2)
        x_btn = ttk.Button(row, text="✕", width=3, command=lambda: self._remove_one(path))
        x_btn.pack(side="left", padx=2)
        for w in (row, badge, mid_f, name, detail, counter, status):
            w.bind("<Button-1>", lambda _e, p=path: self._select_queue_row(p))
        row.bind("<Double-Button-1>", lambda _e, p=path: self._open_file_output(p))
        for w in (row, badge, mid_f, name, detail, counter, status):
            w.bind("<Button-3>", lambda e, pth=path: self._queue_context_menu(e, pth))
        return {
            "frame": row,
            "mid": mid_f,
            "badge": badge,
            "name": name,
            "detail": detail,
            "counter": counter,
            "bar": bar,
            "bar_rect": bar_rect,
            "status": status,
            "open_btn": open_btn,
            "folder_btn": folder_btn,
            "x_btn": x_btn,
        }

    def _update_queue_row(self, path, row):
        """Cap nhat noi dung 1 dong theo trang thai hien tai (A-15/A-21)."""
        p = self._palette()
        dark = bool(self.settings.get("dark_mode", False))
        key = self.file_statuses.get(path, FILE_STATUS_PENDING)
        # 1.6.8.3 N1/K2: lop phu pha (Đang xuất / Đã lưu / Đã dừng) chi de HIEN THI.
        phase = (getattr(self, "_file_phase", None) or {}).get(path)
        shown = phase or key
        st_bg, st_fg = file_status_style(shown, dark=dark)
        row["badge"].configure(text=_STATUS_BADGE.get(shown, "•"), bg=st_bg, fg=st_fg)
        row["name"].configure(text=short_name(os.path.basename(path)))
        row["detail"].configure(text=self._queue_detail_text(path))
        row["status"].configure(text=self.t("status_file_" + shown), fg=st_fg)
        done, total = self._file_progress.get(path, (0, 0))
        row["counter"].configure(text=f"{done}/{total}" if total else "")
        frac = (done / total) if total else 0.0
        row["bar"].coords(row["bar_rect"], 0, 0, int(112 * max(0.0, min(frac, 1.0))), 6)
        has_out = self._output_path_for(path) is not None
        # 1.6.8.3 N1 (S3): nut Mo CHI bat khi file ban dich CO TREN DIA (truoc: bat ngay khi het pha dich).
        can_open = has_out and phase != FILE_PHASE_EXPORTING
        row["open_btn"].configure(state="normal" if (can_open and not self._locked) else "disabled")
        row["folder_btn"].configure(state="disabled" if self._locked else "normal")
        # 1.6.8.3 K3: ✕ bam duoc ca khi dang dich / tam dung (dung rieng file do); chi khoa khi file dang GHI ra dia.
        row["x_btn"].configure(state="disabled" if self._file_exporting(path) else "normal")
        sel = path == self._selected_file
        row["frame"].configure(
            highlightbackground=p["accent"] if sel else p["border"],
            highlightthickness=2 if sel else 1,
            bg=p["surface"],
        )
        # LD-N3 (tour PC 2026-12-09): doi Che do toi khi da co file -> dong hang doi giu mau NEN SANG luc tao
        # (chu 'Dich xong' xanh nhat tren nen trang, kho doc). Nay moi lan cap nhat dat lai mau nen/chu theo bang mau.
        for _k, _fg in (("name", "text"), ("detail", "muted"), ("counter", "text")):
            if row.get(_k) is not None:
                row[_k].configure(bg=p["surface"], fg=p[_fg])
        if row.get("mid") is not None:
            row["mid"].configure(bg=p["surface"])
        row["status"].configure(bg=p["surface"])
        row["bar"].configure(bg=p["tree_alt"])
        row["bar"].itemconfigure(row["bar_rect"], fill=p["accent"])

    def _build_queue_empty(self):
        """Man hinh trong cua hang doi (A-20): icon + loi keo-tha + 2 nut
        chon file/thu muc - nguoi moi nhin vao biet ngay phai lam gi.
        R2: bo cuc NGANG (icon trai, chu + nut phai) thay vi doc - cao
        ~85px thay vi ~155px, nho do khung Xuat van thay duoc khong can
        cuon o cua so nho nhat (1024x768, tieng Phap)."""
        empty = ttk.Frame(self.queue_inner)
        # TRIAGE1 (CI Windows 1366x768 @125%: hang "4. Ket qua" phai cuon 3-42 px):
        # icon + tieu de + 2 nut tren CUNG 1 HANG (truoc: tieu de 1 hang, nut 1
        # hang ben duoi -> cao ~87 px; nay ~ chieu cao 1 nut). Cung chu, cung nut.
        ttk.Label(empty, text="📄", font=_ui_font(16)).pack(side="left", padx=(8, 8))
        ttk.Label(empty, text=self.t("queue_empty_title"), font=_ui_font(13, bold=True)).pack(
            side="left", padx=(0, 14)
        )
        btns = ttk.Frame(empty)
        btns.pack(side="left", pady=2)
        ttk.Button(
            btns,
            text=self.t("btn_choose_file"),
            command=self._add_any_file,
            style="Primary.TButton",
        ).pack(side="left", padx=(0, 4))
        ttk.Button(btns, text=self.t("btn_choose_folder"), command=self._add_folder).pack(
            side="left", padx=4
        )
        # UIC: bo dong "Dich xong, ban dich tu luu va tu mo theo lua chon o muc
        # 4. Ket qua" (queue_empty_sub) - LAP dung dong tom tat ngay o tieu de
        # "4. Ket qua · Luu canh file goc · Xong: tu mo file  Doi…". Khoa i18n giu lai.
        return empty

    def _set_file_status(self, path, key):
        """Cap nhat trang thai 1 file trong hang doi + ve lai danh sach (A-15)."""
        if path not in self.files:
            return
        if (
            self._user_pause.is_set()
            and key in (FILE_STATUS_OCR, FILE_STATUS_TRANSLATING)
            and self.file_statuses.get(path) == FILE_STATUS_PAUSED
        ):
            return  # dang tam dung: giu nhan "Tam dung" (final2)
        if (
            getattr(self, "_waiting_online", None)
            and key in (FILE_STATUS_OCR, FILE_STATUS_TRANSLATING)
            and self.file_statuses.get(path) == FILE_STATUS_WAIT_ONLINE
        ):
            return  # N3: dang cho Google -> giu nhan "Cho online"
        self.file_statuses[path] = key
        if key in (FILE_STATUS_PENDING, FILE_STATUS_OCR, FILE_STATUS_TRANSLATING):
            (getattr(self, "_file_phase", None) or {}).pop(path, None)  # 1.6.8.3: dich lai -> bo nhan pha cu
        self._refresh_file_list()

    def _set_file_phase(self, path, phase):
        """1.6.8.3 N1/K2: nhan pha hien thi cua dong file: FILE_PHASE_EXPORTING ('Đang xuất'), FILE_PHASE_SAVED
        ('Đã lưu'), FILE_PHASE_STOPPED ('Đã dừng'); None = bo. Khong doi file_statuses."""
        if not hasattr(self, "_file_phase") or self._file_phase is None:
            self._file_phase = {}
        if phase:
            self._file_phase[path] = phase
        else:
            self._file_phase.pop(path, None)
        try:
            self._refresh_file_list()
        except Exception:  # noqa: BLE001
            pass

    def _file_exporting(self, path):
        """1.6.8.3 X3/K3: True khi file nay dang duoc GHI ra dia (xuat tu dong hoac Xuat them)."""
        try:
            k = os.path.normcase(os.path.abspath(path))
        except (TypeError, ValueError):
            return False
        return k in (getattr(self, "_exporting_srcs", None) or set())

    def _file_review_only(self, path):
        # 1.6.8.3: dong 'def' bi mat khi ghep X3 (_file_exporting chen vao) -> cuoi dot co file WARNING thi AttributeError
        # (PC test_apply_ui X14 2026-12-11 20:4x). Khoi phuc nguyen ham cua 1.6.8.2.
        """realfix D2 (F/P-F2): True khi MOI trang cua file da dich xong va canh
        bao DUY NHAT la "cần kiểm tra ký hiệu" (doan da dich, chi can doi chieu)."""
        pages = [p for p in (self.pages or []) if p.get("source") == path]
        if not pages or not any(_page_review_n(p) for p in pages):
            return False
        for p in pages:
            if p.get("translate_error") or p.get("ocr_error") or p.get("offline") or p.get("failed_paras"):
                return False
            if not (p.get("trans") or p.get("blank")):
                return False
            ok_w = {self.t("warn_symbol_review", n=_page_review_n(p))} if _page_review_n(p) else set()
            if any(w not in ok_w for w in (p.get("warnings") or [])):
                return False
        return True

    def _file_fully_translated(self, path):
        """1.6.8.2 (E3 H_vi PC 2026-12-10: real.docx / real.xlsx DICH DU 875/875, 899/899 ky tu, canh bao DUY NHAT la
        luu y thong tin - "bang so lieu nhung cua bieu do van tieng goc", "1 o da bat Thu nho cho vua o" - van bi dem
        \"còn phần chưa dịch\"): True khi MOI trang cua file da dich xong, KHONG con doan nao giu goc cho dich lai
        (loi dich/OCR, doan offline, doan loi, doan bi kiem tra loai giu goc, Office thieu ky tu) - canh bao con lai
        chi la LUU Y (file van giao, cot Trang thai van hien canh bao)."""
        pages = [p for p in (self.pages or []) if p.get("source") == path]
        if not pages:
            return False
        for p in pages:
            if (p.get("translate_error") or p.get("ocr_error") or p.get("offline") or p.get("failed_paras")
                    or p.get("rejected") or p.get("offline_missing")):
                return False
            if not (p.get("trans") or p.get("blank")):
                return False
            if p.get("office") and int(p.get("office_ok_chars") or 0) < int(p.get("office_src_chars") or 0):
                return False
        return True

    def _file_status_for(self, path):
        """Trang thai tong hop cua 1 file tu cac trang cua no (A-15)."""
        return file_status_key_for_pages([p for p in self.pages if p.get("source") == path])

    def _refresh_tree(self):
        tree = self.page_tree
        _prev = None
        _sel = tree.selection()
        if _sel and _sel[0] != "live":
            try:
                _prev = int(tree.item(_sel[0], "values")[0]) - 1
            except (ValueError, IndexError, tk.TclError):
                _prev = None
        for row in tree.get_children():
            tree.delete(row)
        pages = list(self.pages)
        for i, p in enumerate(pages):
            # Trang thai tung trang theo 7 muc (A-15): mau dong + nhan chu
            # theo trang thai; trang da duyet giu nhan "Da duyet" cu.
            key = page_status_key(p)
            state = self.t("status_file_" + key)
            if p.get("reviewed"):
                state = self.t("state_reviewed")
            if p.get("warnings"):
                state += self.t("state_warnings", n=len(p["warnings"]))
            if _page_review_n(p) and not p.get("reviewed"):
                state += self.t("state_symbol_review", n=_page_review_n(p))  # realfix D2 (F/P-F2)
            self.page_tree.insert(
                "", "end", iid=f"p{i}", values=(i + 1, _conf_cell(self, p), state), tags=(key,)
            )
        # final3: trang dang dich / dang tam dung cung co dong (kem trang thai).
        info = self._live_page_info(pages)
        if info is not None:
            no, lkey = info
            tree.insert("", "end", iid="live", values=(no, "—", self.t("status_file_" + lkey)), tags=(lkey,))
        self._refresh_review_pages()
        if hasattr(self, "tree_hint"):
            if pages or info is not None:
                self.tree_hint.pack_forget()
            else:
                self.tree_hint.pack(side="bottom", fill="x", padx=2, pady=(6, 0))
        # final3: Ban goc / Ban dich luon khop bang trang. Dang co dot (chay /
        # tam dung / mo lai sau khi tat) -> theo trang XONG moi nhat, tru khi
        # user da tu chon 1 trang; khong co dot -> giu trang dang chon, mac
        # dinh trang 1. Chi hien chu "hay them file roi bam Bat dau" khi that
        # su chua co trang nao.
        in_job = info is not None or bool(self.job_thread and self.job_thread.is_alive())
        pick = self._user_page_pick
        if pick is None or not (0 <= pick < len(pages)):
            pick = None
            if pages:
                if in_job:
                    pick = len(pages) - 1
                elif _prev is not None and 0 <= _prev < len(pages):
                    pick = _prev
                else:
                    pick = 0
        if pick is not None:
            iid = f"p{pick}"
            self._auto_sel_iid = iid if self._user_page_pick is None else None
            tree.selection_set(iid)
            tree.see(iid)
            self._show_page_preview(pick)
        elif info is not None:
            self._auto_sel_iid = "live"
            tree.selection_set("live")
            self._show_live_preview()
        else:
            self._auto_sel_iid = None
            self._pane_set(self.orig_text, "", "hint_orig")
            self._pane_set(self.trans_text, "", "hint_trans")

    # ------------------------------------------------------------------ job
    @staticmethod
    def _book_key(path):
        """E2: khoa cuon sach = ten file chuan hoa (bo duoi, thuong, gom
        khoang trang, bo duoi chuong/phan/tap + so o cuoi) - cac file
        chuong cung cuon ("Roitt chuong 1", "Roitt - Chapter 2") dung
        chung tu dien rieng; cuon khac ten khac khoa."""
        stem = os.path.splitext(os.path.basename(str(path or "")))[0]
        key = " ".join(stem.lower().split())
        # 1.6.8.6: chi bo so cuoi khi co tu chuong/phan/tap di kem. Truoc
        # day "Sach 1" va "Sach 2" cung thanh khoa "sach" -> tu dien rieng
        # hai cuon tron nhau (gioi han Sách1/Sách2). "Roitt chuong 1" va
        # "Roitt - Chapter 2" van chung khoa nhu cu.
        key = re.sub(
            r"[\s\-_–—]*(chuong|chương|chapter|phan|phần|part|tap|tập|vol|volume)"
            r"[\s\-_–—]*\d{1,3}$", "", key).strip(" -_–—")
        return key or " ".join(stem.lower().split())

    def _current_options(self):
        s = dict(self.settings)
        s["src_lang"] = code_of(self.src_combo.get())
        s["dst_lang"] = code_of(self.dst_combo.get())
        s["specialty"] = code_of(self.spec_combo.get())
        s["ocr_engine"] = "auto"  # 1.6.8.3 DON: o chon bo OCR bo
        s["ocr_careful"] = self.careful_var.get()
        s["ocr_two_column"] = self.twocol_var.get()
        s["medical_glossary"] = self.medical_var.get()
        # Checkbox "Giu nguyen bo cuc PDF goc" truoc day khong ai doc -
        # bo chon cung khong co tac dung gi.
        s["layout_preserve"] = self.layout_var.get()
        # 1.6.8.2 N10: KHONG BAO GIO ghi de ban dich da co (luat user 2026-11-26). O "Ghi de" cu (A-11) da bo khoi
        # Cai dat: dot dich luon dat ten moi (save_open.plan_output), xuat nhieu file -> ten (2)...; chi ghi de khi ban
        # chon "Thay the" trong hop Luu cua Windows (1 file).
        s["overwrite"] = False
        # A-21: xuat them ban song ngu (1 trong 3 lua chon duoc nho).
        s["bilingual"] = self.bilingual_var.get()
        # V1 (A-23): kieu song ngu - engine doc key nay (mac dinh side-by-side).
        s["bilingual_style"] = self._bilingual_style_key()
        # 1.6.8 lean 4: ten KHONG DICH (vd ten thuoc) -> thuat ngu -> chinh no (bang cua nguoi dung thang khi trung)
        # E2 (1.6.8.4): tu dien rieng tung cuon - gop tu dien cua cac cuon
        # trong danh sach vao tu dien chung cua dot (rieng thang chung).
        try:
            _books = s.get("book_glossaries") or {}
            if _books:
                _g = dict(s.get("glossary") or {})
                for _f in (getattr(self, "files", None) or []):
                    _g.update(_books.get(self._book_key(_f)) or {})
                s["glossary"] = _g
        except Exception:  # noqa: BLE001
            pass
        if s.get("never_translate"):
            try:
                from .glossary_xlsx import merged_glossary

                s["glossary"] = merged_glossary(s.get("glossary") or {}, s.get("never_translate"))
            except Exception:  # noqa: BLE001
                pass
        return s

    def _opts_for_file(self, opts, path):
        """1.6.8.6: opts rieng cho 1 file - tu dien = chung + rieng DUNG
        cuon nay (truoc day _current_options gop tu dien moi cuon trong
        danh sach -> thuat ngu Sach 1 ro sang Sach 2). Cung ap cai dat
        nho theo file (hang doi nhieu sach) neu co."""
        try:
            out = dict(opts or {})
            _g = dict(self.settings.get("glossary") or {})
            _books = self.settings.get("book_glossaries") or {}
            _g.update(_books.get(self._book_key(path)) or {})
            if out.get("never_translate"):
                from .glossary_xlsx import merged_glossary

                _g = merged_glossary(_g, out.get("never_translate"))
            out["glossary"] = _g
            from . import lane_b_extras as _lx

            for _k, _v in _lx.recall_file_settings(
                    self.settings.get("file_settings"), path).items():
                if _k in ("src_lang", "dst_lang", "specialty"):
                    out[_k] = _v
            return out
        except Exception:  # noqa: BLE001
            return opts

    def _persist_choices(self):
        """Luu lua chon tab 1 xuong settings.json de mo lai app van giu
        nguyen. CHI NHO 3 lua chon (A-21, hoc VI-Translate): ui_lang,
        dst_lang, bilingual - cong them src_lang/specialty/tuy chon
        khac (da sua o audit round 3, khong muon nguoi dung chon lai
        moi lan). OCR CO TINH KHONG LUU: engine/doc ky/2 cot ve mac
        dinh moi lan mo app (lua chon OCR chi co tac dung trong lan
        chay hien tai)."""
        opts = self._current_options()
        for k in (
            "src_lang",
            "dst_lang",
            "specialty",
            "medical_glossary",
            "layout_preserve",
            "overwrite",
            "bilingual",
            "bilingual_style",
        ):
            self.settings[k] = opts[k]
        # Ep OCR ve mac dinh truoc khi ghi (xoa ca gia tri cu neu co).
        self.settings["ocr_engine"] = "auto"
        self.settings["ocr_careful"] = False
        self.settings["ocr_two_column"] = True
        config.save_settings(self.settings)


    # ------------------------------------------------------------------ RANGE: dich theo khoang trang (v1.6.7)
    # O "Trang:" mac dinh "Tat ca"; "1-50", "120-130", "1,3,5-9" (app/page_range.py).
    # Kiem hop le TRUOC khi dich; trang ngoai khoang giu nguyen ban goc trong file
    # ket qua (KHONG tinh la "chua dich"); dich khoang khac sau do dung lai trang da
    # dich (cung lua chon dich + cung che do) - khong OCR/dich lai.
    _RANGE_KEY_FIELDS = ("src_lang", "dst_lang", "specialty", "medical_glossary", "glossary",
                         "translate_provider", "ocr_engine", "ocr_careful", "ocr_two_column",
                         "ocr_read_mode", "layout_preserve")

    def _chapter_list(self, path):
        """[(tieu de, trang dau, trang cuoi)] DUNG CHUNG du lieu chuong
        voi tach chuong (book1689.plan_split, gom ca phan dau)."""
        try:
            from . import book1689 as _bk_ch

            chapters, _total = _bk_ch.plan_split(path)
            return chapters
        except Exception:  # noqa: BLE001
            return []

    def _show_chapters(self, path=None):
        # 1.6.8.9: dung file dang chon (menu chuot phai truyen dung file),
        # chuong + trang in dung chung du lieu voi tach chuong.
        pdfs = [f for f in (getattr(self, "files", None) or []) if file_kind(f) == "pdf"]
        target = path if path in pdfs else (
            getattr(self, "_selected_file", None)
            if getattr(self, "_selected_file", None) in pdfs
            else (pdfs[0] if pdfs else None))
        if not target:
            self.set_status(self.t("chapters_none"))
            return
        pdfs = [target]
        try:
            from . import book1689 as _bk_ch

            rows, _total, has_printed = _bk_ch.chapters_with_printed(target)
        except Exception:  # noqa: BLE001
            rows, has_printed = [], False
        chapters = [(r["title"], r["a"], r["b"]) for r in rows]
        if not chapters:
            self.set_status(self.t("chapters_none"))
            return
        done = {int(p["page_in_file"]) + 1 for p in (getattr(self, "pages", None) or [])
                if p.get("source") == pdfs[0] and isinstance(p.get("page_in_file"), int)}
        win = tk.Toplevel(self)
        win.title(self.t("chapters_title", f=os.path.basename(pdfs[0])))
        win.transient(self)
        lb = tk.Listbox(win, width=72, height=min(24, len(chapters)))
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for r in rows:
            a, b = r["a"], r["b"]
            n_done = sum(1 for p in range(a, b + 1) if p in done)
            mark = self.t("chapters_done", n=n_done, total=b - a + 1) if n_done else ""
            printed = (f" · trang in {r['printed_a']}–{r['printed_b']}"
                       if has_printed else "")
            lb.insert("end", f"{r['title']}  —  trang PDF {a}–{b}{printed}{mark}")

        def _pick(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            _t, a, b = chapters[sel[0]]
            self._range_set_box(f"{a}-{b}" if b > a else str(a))
            self.set_status(self.t("chapters_picked", a=a, b=b))
            win.destroy()

        lb.bind("<Double-Button-1>", _pick)
        _row = ttk.Frame(win)
        _row.pack(pady=(0, 8))
        ttk.Button(_row, text=self.t("btn_chapters_pick"), command=_pick).pack(side="left", padx=3)
        # 1.6.8.8 R2-2: dich chuong nay truoc / xuat rieng chuong nay.
        ttk.Button(_row, text="Dịch chương này trước",
                   command=lambda: self._chapter_first(pdfs[0], chapters, lb, win)).pack(side="left", padx=3)
        ttk.Button(_row, text="Xuất riêng chương này",
                   command=lambda: self._chapter_export(pdfs[0], chapters, lb, win)).pack(side="left", padx=3)
        # 1.6.8.9: nhay toi dau chuong + chon khoang trang IN (trong hop
        # thoai nay, khong them dieu khien len man hinh chinh).
        def _jump():
            sel = lb.curselection()
            if not sel:
                return
            _t, a, b = chapters[sel[0]]
            self._range_set_box(f"{a}-{b}" if b > a else str(a))
            try:
                for idx, p in enumerate(getattr(self, "pages", None) or []):
                    if p.get("source") == pdfs[0] and \
                            int(p.get("page_in_file") or -1) + 1 == a:
                        self.page_tree.selection_set(f"p{idx}")
                        self.page_tree.see(f"p{idx}")
                        self._on_page_select(None)
                        break
            except Exception:  # noqa: BLE001
                pass
            self.set_status(f"Đã nhảy tới đầu chương “{_t}” (trang PDF {a}) — "
                            "ô Trang: đã đặt khoảng chương.")
            win.destroy()

        ttk.Button(_row, text="Nhảy tới đầu chương",
                   command=_jump).pack(side="left", padx=3)
        _prow = ttk.Frame(win)
        _prow.pack(pady=(0, 8))
        ttk.Label(_prow, text="Khoảng trang in:").pack(side="left", padx=3)
        _pent = ttk.Entry(_prow, width=14)
        _pent.pack(side="left", padx=3)

        def _pick_printed():
            from . import book1689 as _bk_ch

            try:
                a, b = _bk_ch.printed_range_to_pdf(pdfs[0], _pent.get())
            except ValueError as e:
                messagebox.showwarning("Khoảng trang in", str(e), parent=win)
                return
            self._range_set_box(f"{a}-{b}" if b > a else str(a))
            self.set_status(f"Trang in {_pent.get().strip()} = trang PDF {a}–{b} "
                            "— bấm Dịch/Xuất để làm khoảng này.")
            win.destroy()

        ttk.Button(_prow, text="Chọn khoảng trang in",
                   command=_pick_printed).pack(side="left", padx=3)
        if not has_printed:
            ttk.Label(_prow, text="(sách không có nhãn trang in riêng — "
                                  "số trang in = trang PDF)",
                      style="Muted.TLabel").pack(side="left", padx=3)


    # -- sua ban dich trong app (EDIT_TRANSLATION_DESIGN.md) -------------
    def _queue_context_menu(self, event, path):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Sửa bản dịch…",
                         command=lambda: self.open_edit_window(path))
        menu.add_command(label="Mở bản dịch",
                         command=lambda: self._open_file_output(path))
        menu.add_command(label="Mở thư mục",
                         command=lambda: self._open_dir_for(path))
        menu.add_separator()
        menu.add_command(label="Ưu tiên cao (dịch trước)",
                         command=lambda: self._set_queue_priority(path, 10))
        menu.add_command(label="Ưu tiên thường",
                         command=lambda: self._set_queue_priority(path, 0))
        menu.add_command(label="Chương… (dịch trước / xuất riêng)",
                         command=lambda: self._show_chapters(path))
        # 1.6.9.2: dich uu tien 1 phan Office (sheet/trang chieu/
        # chuong Word) - trong menu chuot phai cua file, khong them
        # dieu khien len man hinh chinh (don giao dien).
        if str(path).lower().endswith((".docx", ".xlsx", ".pptx")):
            menu.add_command(
                label="Dịch ưu tiên một phần…",
                command=lambda: self._partial_priority_dialog(path))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def open_edit_window(self, src_path=None, initial_filter="yellow",
                         initial_page=None, initial_seg_key=None):
        src = src_path
        if not src:
            for p in (getattr(self, "pages", None) or []):
                if p.get("source"):
                    src = p["source"]
                    break
        if not src and getattr(self, "files", None):
            src = self.files[0]
        if not src or not os.path.exists(src):
            self.set_status("Chưa có file nào để sửa bản dịch — chọn file "
                            "đã dịch trước.")
            return None
        from .edit_window import EditWindow
        # P1: dang dich/tam dung/bi chan ma da xuat phan da dich ->
        # trinh sua mo tren file phan do, chi trang da dich xong;
        # sua luu vao cuon, dich tiep khong mat, khong gui Google.
        partial_out = (getattr(self, "_partial_out", None) or {}).get(src)
        done_pages = [p + 1 for p in self._partial_done_pages(src)] \
            if file_kind(src) == "pdf" else []
        job_live = bool(getattr(self, "job_thread", None)
                        and self.job_thread.is_alive()) or \
            bool(getattr(self, "_user_pause", None)
                 and self._user_pause.is_set())
        partial_pages = done_pages if (partial_out and done_pages
                                       and job_live) else None
        prev = partial_out if partial_pages else \
            (self._delivered_file_for(src) or self._output_path_for(src))
        win = EditWindow(self, src, prev_out=prev,
                         initial_filter=initial_filter,
                         partial_pages=partial_pages,
                         initial_page=initial_page,
                         initial_seg_key=initial_seg_key)
        self._edit_window = win
        return win

    def add_book_glossary_term(self, src_path, term, trans):
        books = self.settings.setdefault("book_glossaries", {})
        books.setdefault(self._book_key(src_path), {})[term] = trans
        config.save_settings(self.settings)

    def set_book_glossary(self, src_path, glossary):
        """1.6.8.6: dat toan bo tu dien rieng cua cuon trong 1 lan luu
        (hop thoai tu dien chung nap kho chung vao cuon). Tu dien cuon
        thang khi trung khoa vi ben goi da gop san theo thu tu do."""
        books = self.settings.setdefault("book_glossaries", {})
        books[self._book_key(src_path)] = {
            str(k): str(v) for k, v in dict(glossary or {}).items()
            if str(k).strip()}
        config.save_settings(self.settings)
        return len(books[self._book_key(src_path)])

    def reexport_edited(self, src_path, prev_out, book_id):
        """Xuat lai ban da sua: file moi -da-sua, khong ghi de, cache-only
        0 luot Google/Lens. PDF chi dung lai trang co sua; Office/anh chay
        lai cache-only (ban sua thang trong Translator)."""
        from . import user_edits as UE
        opts = self._current_options()
        self.translator.set_book_context(src_path)
        store = self.translator.edit_store()
        kind = file_kind(src_path)
        base = prev_out if prev_out and os.path.exists(prev_out) else None
        if base:
            dst = UE.unique_da_sua_path(base)
        else:
            planned, _n = self._plan_output(src_path)
            dst = UE.unique_da_sua_path(planned) if planned else None
        if not dst:
            raise ValueError("Không xác định được nơi lưu bản đã sửa")
        if kind == "pdf" and base and base.lower().endswith(".docx"):
            # Word giu bo cuc: dung lai cau truc cache-only (ban sua thang)
            # roi build_docx; PDF trung gian o thu muc tam canh file dich.
            from .pdf_translate import translate_pdf_layout
            tmp_pdf = dst + ".tmp.pdf"
            wopts = dict(opts, overwrite=True,
                         word_struct_dir=os.path.join(
                             config.BASE_DIR, "cache", "word_struct"))
            try:
                with self.translator.cache_only(), \
                        self.translator.reuse_flagged():
                    rep = translate_pdf_layout(
                        src_path, tmp_pdf, self.translator, wopts,
                        self._tesseract_cmd())
                out, note, wr = build_word_flow(
                    rep, "translation", lang=opts.get("dst_lang", "vi"),
                    out_path=dst)
                if not out:
                    raise ValueError(f"Dựng Word đã sửa chưa được ({note})")
                return out, dict(rep or {},
                                 edited_pages=store.reexport_pages(book_id),
                                 rebuild_mode="word_from_structure")
            finally:
                try:
                    os.remove(tmp_pdf)
                except OSError:
                    pass
        if kind == "pdf":
            rep = UE.rebuild_pdf_edited(
                src_path, base, dst, self.translator, opts,
                store.reexport_pages(book_id),
                tesseract_cmd=self._tesseract_cmd())
            return dst, rep
        if kind == "office":
            from .office import translate_office
            with self.translator.cache_only(), self.translator.reuse_flagged():
                rep = translate_office(src_path, dst, self.translator, opts)
            rep = self._office_1692_finish(src_path, dst, rep)
            store.clear_dirty_pages(book_id)
            return dst, dict(rep or {}, edited_pages=store.reexport_pages(book_id))
        # anh: dung lai qua duong PDF bo cuc roi tra anh/PDF theo duoi dich
        rep = UE.rebuild_pdf_edited(
            src_path, base if str(base or "").lower().endswith(".pdf") else None,
            dst if dst.lower().endswith(".pdf") else dst + ".pdf",
            self.translator, opts, store.reexport_pages(book_id),
            tesseract_cmd=self._tesseract_cmd())
        return rep.get("output_path") or dst, rep

    def _tesseract_cmd(self):
        try:
            return self.settings.get("tesseract_path") or None
        except Exception:
            return None

    def _show_yellow_list(self):
        """Nut Cho vang mo trinh sua ban dich loc san cho vang; chua co
        file thi bao ro (danh sach trang cu duoi day la du phong)."""
        if getattr(self, "files", None) or getattr(self, "pages", None):
            self.open_edit_window(initial_filter="yellow")
            return
        rows = []
        for i, p in enumerate(getattr(self, "pages", None) or []):
            n = int(p.get("needs_review") or 0)
            if n:
                rows.append((i, p, n))
        if not rows:
            self.set_status(self.t("yellow_none"))
            return
        win = tk.Toplevel(self)
        win.title(self.t("yellow_title", n=sum(n for _i, _p, n in rows)))
        win.transient(self)
        lb = tk.Listbox(win, width=72, height=min(24, len(rows)))
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for _i, p, n in rows:
            pg = int(p.get("page_in_file") or 0) + 1
            lb.insert("end", self.t("yellow_row", f=os.path.basename(str(p.get("source") or "")),
                                    p=pg, n=n))

        def _pick(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            idx = rows[sel[0]][0]
            try:
                self.page_tree.selection_set(f"p{idx}")
                self.page_tree.see(f"p{idx}")
                self._on_page_select(None)
            except Exception:  # noqa: BLE001
                pass
            win.destroy()

        lb.bind("<Double-Button-1>", _pick)
        ttk.Button(win, text=self.t("btn_yellow_jump"), command=_pick).pack(pady=(0, 8))

    def _build_range_box(self, parent):
        box = ttk.Frame(parent)
        box.pack(side="right", padx=(6, 3))
        self._range_frame = box
        # 1.6.8.7 (MAJOR 1): 2 cum con - cum chon (Xuat ra/Trang) va cum
        # nut (Chuong/Cho vang/Dich thu). Cua so hep thi cum nut xuong
        # hang rieng thay vi tran mep phai (nut Cho vang khong bam duoc).
        _top = ttk.Frame(box)
        _top.pack(side="left")
        self._range_top = _top
        _btns = ttk.Frame(box)
        _btns.pack(side="left")
        self._range_btns = _btns
        # 1.6.8.2 (user 2026-12-07 20:35 .. 22:13): "Xuất ra:" canh "Trang:" (cung hang). Gia tri THEO LOAI file
        # trong danh sach (sach PDF / anh / Word-Excel-PowerPoint), nho rieng tung loai; doi duoc bat cu luc nao
        # (ca khi dang dich, sau khi xong - file da xong tu lam them dinh dang moi tu ban dich da luu).
        self._outfmt_lbl = ttk.Label(_top, text=self.t("lbl_out_format"))
        self._outfmt_lbl.pack(side="left", padx=(0, 4))
        self.outfmt_combo = ttk.Combobox(_top, values=[], state="readonly", width=19)
        self.outfmt_combo.pack(side="left", padx=(0, 10))
        self.outfmt_combo.bind("<<ComboboxSelected>>", self._on_outfmt_pick, add="+")
        self._outfmt_entries = []  # [(nhan, {loai: gia tri})] dang hien
        # 1.6.8.3 N7/N10: goi y NGAN dang tooltip - khong ghi de dong trang thai (truoc: hint_out_format dai, khong tra lai).
        self._outfmt_tips = [_HoverTip(_w, lambda: self.t("hint_out_format")) for _w in (self._outfmt_lbl, self.outfmt_combo)]
        # Dong xam duoi hang nut: 1.6.8.3 N6 - LUON hien "Sẽ ra: ten (dang) · thu muc" (tinh bang quy uoc ten pha xuat).
        self.outfmt_line = ttk.Label(parent.master, text="", style="Muted.TLabel", wraplength=760, justify="right")
        self._outfmt_line_parent_bar = parent
        _card, _line = parent.master, self.outfmt_line
        _card.bind(
            "<Configure>",
            lambda _e, c=_card, ln=_line: c.winfo_width() > 100
            and ln.winfo_exists()
            and ln.configure(
                wraplength=min(760, max(200, c.winfo_width() - 24))),
            add="+")
        self._range_lbl = ttk.Label(_top, text=self.t("lbl_page_range"))
        self._range_lbl.pack(side="left", padx=(0, 4))
        self.range_combo = ttk.Combobox(_top, values=[self.t("range_all")], width=11)
        self.range_combo.set(self.t("range_all"))
        self.range_combo.pack(side="left")
        self._range_from_state = None
        # 1.6.8.3 N7: goi y o Trang = tooltip (khong de dong trang thai).
        self._range_tips = [_HoverTip(_w, self._range_hint) for _w in (self._range_lbl, self.range_combo)]
        self.range_combo.bind("<FocusOut>", lambda _e: self._range_normalize_box(), add="+")
        self.range_combo.bind("<Return>", lambda _e: self._range_normalize_box(), add="+")
        # 1.6.8 lean 5: dich thu 3 trang + uoc tinh thoi gian ca sach
        # E1/E5 (1.6.8.4): danh sach chuong (bam -> chon khoang trang chuong)
        # + danh sach cho vang theo trang (bam -> nhay toi trang).
        self.btn_chapters = ttk.Button(_btns, text=self.t("btn_chapters"), command=self._show_chapters)
        self.btn_chapters.pack(side="left", padx=(6, 0))
        self.btn_yellow = ttk.Button(_btns, text=self.t("btn_yellow_list"), command=self._show_yellow_list)
        self.btn_yellow.pack(side="left", padx=(4, 0))
        self.btn_trial = ttk.Button(_btns, text=self.t("btn_trial"), command=self._trial_start)
        self.btn_trial.pack(side="left", padx=(6, 0))
        self._trial = None
        # 1.6.8.2: cua so HEP (vd 1000 px o 125%) khong du 1 hang -> khung "Xuất ra / Trang" xuong hang rieng ben
        # phai (khong cat nut "Dịch thử 3 trang"); du rong -> ve lai cung hang. Cua so thuong (>= ~1280 o 125%) 1 hang.
        self._range_wrapped = False
        self._range_state = 0  # 0=cung hang, 1=hop xuong hang, 2=tach 2 hang
        parent.bind("<Configure>", lambda _e: self._fit_range_row(), add="+")
        return box

    def _fit_range_row(self):
        """1.6.8.7 (MAJOR 1): 3 trang thai theo be ngang that cua hang nut:
        0 du rong - hop Xuat ra/Trang/Chuong/Cho vang/Dich thu cung hang
        voi nut Them file; 1 hep - ca hop xuong hang duoi can phai;
        2 rat hep (hop tu no da rong hon hang) - cum nut Chuong/Cho vang/
        Dich thu xuong hang rieng. Moi trang thai nut Cho vang deu nam
        trong cua so, bam chuot duoc (khong phai Tab)."""
        box = getattr(self, "_range_frame", None)
        if box is None:
            return
        qbar = box.master
        try:
            w = qbar.winfo_width()
            if w <= 1:
                return
            others = [c for c in qbar.pack_slaves() if c is not box]
            left = sum(c.winfo_reqwidth() + 6 for c in others)
            top_req = self._range_top.winfo_reqwidth()
            btns_req = self._range_btns.winfo_reqwidth()
            box_req = top_req + btns_req
            if left + box_req + 12 <= w:
                state = 0
            elif box_req + 12 <= w:
                state = 1
            else:
                state = 2
            if state == getattr(self, "_range_state", 0):
                return
            self._range_state = state
            self._range_wrapped = state != 0
            infos = [(c, c.pack_info()) for c in others]
            for c, _i in infos:
                c.pack_forget()
            box.pack_forget()
            self._range_top.pack_forget()
            self._range_btns.pack_forget()
            if state == 2:
                self._range_top.pack(side="top", anchor="e")
                self._range_btns.pack(side="top", anchor="e", pady=(2, 0))
            else:
                self._range_top.pack(side="left")
                self._range_btns.pack(side="left")
            if state != 0:  # goi truoc = hang duoi (thu tu pack quyet dinh)
                box.pack(side="bottom", anchor="e", padx=(6, 3), pady=(2, 0))
            for c, i in infos:
                i.pop("in", None)
                c.pack(**i)
            if state == 0:
                box.pack(side="right", padx=(6, 3))
        except tk.TclError:
            pass

    def _fit_run_row(self):
        """1.6.8.7: hang nut Dich hep -> thanh tien do xuong hang rieng
        tron be ngang thay vi bi ep con 0/cut mep phai."""
        run = getattr(self, "_run_frame", None)
        if run is None:
            return
        try:
            w = run.winfo_width()
            if w <= 1:
                return
            wrap = w < self._run_row1.winfo_reqwidth() + 170
            if wrap == self._progress_wrapped:
                return
            self._progress_wrapped = wrap
            self.progress.pack_forget()
            self._run_row1.pack_forget()
            if wrap:
                self._run_row1.pack(side="top", anchor="w")
                self.progress.pack(side="top", fill="x", padx=3, pady=(4, 0))
            else:
                self._run_row1.pack(side="left")
                self.progress.pack(side="left", fill="x", expand=True,
                                   padx=(10, 3))
        except tk.TclError:
            pass

    def _run_files_now(self):
        """1.6.8.2 N2: file CHAY trong dot. Dich thu ("Dich thu 3 trang" = trang 1-3 cua moi file PDF) -> CHI file PDF;
        file Word/Excel/PowerPoint/anh khong chay trong dot thu (truoc day duoc dich TRON file trong khi uoc tinh va
        thong bao noi chung khong duoc tinh). Dot thuong -> moi file."""
        files = list(self.files)
        if getattr(self, "_trial", None):
            return [f for f in files if str(f).lower().endswith(".pdf")]
        # 1.6.8.6: hang doi nhieu sach co uu tien (settings file_priorities
        # {duong dan: so, cao truoc}); khong dat uu tien -> thu tu cu.
        try:
            from .lane_b_extras import order_queue

            return order_queue(files, self.settings.get("file_priorities"))
        except Exception:  # noqa: BLE001
            return files

    def _trial_start(self):
        """Dat khoang "1-3" (tinh nang Trang: co san) roi bam Dich nhu thuong; xong -> uoc tinh ca sach."""
        import time as _t

        from . import trial_run as TR

        if self._job_active():
            self.set_status(self.t("trial_busy"))
            return False
        if not self.files:
            messagebox.showwarning(self.t("warn_no_files_title"), self.t("warn_no_files_body"))
            return False
        n_trial, n_total, n_unk = TR.plan(self.files)
        if not n_trial:
            messagebox.showinfo(self.t("btn_trial"), self.t("trial_no_pdf"))
            return False
        prev = self.range_combo.get()
        self.range_combo.set(f"1-{TR.TRIAL_PAGES}")
        self._trial = {"t0": _t.monotonic(), "trial": n_trial, "total": n_total, "unknown": n_unk, "prev": prev}
        self.log("ⓘ " + self.t("trial_started", n=n_trial, total=n_total))
        if n_unk:  # 1.6.8.2 N2: noi ngay tu dau - file khong phai PDF khong chay trong dot thu
            self.log("ⓘ " + self.t("trial_unknown_files", k=n_unk))
        try:
            self._start_job()
        finally:
            if not self._job_active():  # khong bat dau duoc (hop bao / thieu file) -> tra lai nhu cu
                self._trial = None
                self.range_combo.set(prev)
        return self._trial is not None

    def _trial_finish(self):
        """Cuoi dot dich thu: tinh uoc luong tu thoi gian THAT. Tra True neu day la dot dich thu."""
        import time as _t

        from . import trial_run as TR

        tr = getattr(self, "_trial", None)
        if not tr:
            return False
        self._trial = None
        try:
            stopped = bool(getattr(self, "job_stop", None) is not None and self.job_stop.is_set())
            if stopped:
                msg = self.t("trial_stopped")
            else:
                el = _t.monotonic() - tr["t0"]
                rest = TR.estimate_s(el, tr["trial"], tr["total"])
                msg = self.t("trial_done", n=tr["trial"], t=TR.fmt_duration(el, self.t), total=tr["total"],
                             rest=TR.fmt_duration(rest, self.t))
                if tr.get("unknown"):
                    msg += " " + self.t("trial_unknown_files", k=tr["unknown"])
            self.log("ⓘ " + msg)
            self.set_status(msg)
            try:
                self.range_combo.set(tr.get("prev") or self.t("range_all"))
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001 - khong bao gio lam hong luong ket thuc dot
            pass
        return True

    def _outfmt_kinds(self):
        """Cac loai file dang co trong danh sach (theo thu tu pdf, image, office). O "Giu nguyen bo cuc" tat ->
        sach PDF khong tu xuat file giu bo cuc -> bo loai "pdf" khoi combo."""
        ks = {file_kind(f) for f in (getattr(self, "files", None) or [])}
        lv = getattr(self, "layout_var", None)
        if lv is not None and not lv.get():
            ks.discard("pdf")
        return [k for k in ("pdf", "image", "office") if k in ks]

    def _outfmt_n_images(self):
        return sum(1 for f in (getattr(self, "files", None) or []) if file_kind(f) == "image")

    def _outfmt_label(self, kind, val, generic=False):
        if not generic and kind == "image" and val in ("pdf", "same_pdf") and self._outfmt_n_images() == 1:
            return self.t("out_img1_" + val)  # 1 anh: "PDF tìm kiếm được" / "Ảnh + PDF" (khong noi "gop")
        return self.t({"pdf": "out_pdf_", "image": "out_img_", "office": "out_off_"}[kind] + val)

    def _outfmt_build_entries(self, kinds):
        """[(nhan, {loai: gia tri})]. 1 loai -> lua chon cua loai do. Tron -> bo chung "Như gốc" / "PDF" /
        "Như gốc + PDF" (sach PDF: "Như gốc" = PDF giu bo cuc) + 2 muc Word (CHI ap file PDF)."""
        if not kinds:
            kinds = ["pdf"]
        if len(kinds) == 1:
            k = kinds[0]
            return [(self._outfmt_label(k, v), {k: v}) for v in _KIND_FORMATS[k]]
        others = [k for k in kinds if k != "pdf"]
        ent = []
        for v in OTHER_FORMATS:
            m = {k: v for k in others if v in _KIND_FORMATS[k]}
            if len(m) != len(others):
                continue
            if "pdf" in kinds:
                m["pdf"] = "pdf"
            ent.append((self.t("out_mix_" + v), m))
        if "pdf" in kinds:
            for v in ("word", "pdf_word"):
                ent.append((self.t("out_mix_" + v), {"pdf": v}))
        return ent

    def _outfmt_current_label(self, entries, kinds):
        """Nhan cua lua chon dang luu. Muc khop = moi loai trong muc trung gia tri dang luu (muc Word cua danh sach
        tron chi noi ve file PDF). Khong muc nao khop (vd anh "PDF", Excel "Như gốc") -> "Tùy loại" + dong xam."""
        cur = {k: out_format_of(self.settings, k) for k in (kinds or ["pdf"])}
        for lab, m in entries:
            if all(cur.get(k) == v for k, v in m.items()):
                return lab
        return self.t("out_mix_custom")

    def _outfmt_summary(self, kinds):
        """Dong xam: 'Sách PDF → PDF + Word · Ảnh → 1 PDF gộp · Excel → như gốc' (+ song ngu)."""
        parts = []
        bi = bilingual_on(self.settings)
        for k in kinds:
            v = out_format_of(self.settings, k)
            if k == "office":
                exts = sorted({os.path.splitext(str(f))[1].lower() for f in self.files if file_kind(f) == "office"})
                _nm = {".docx": "Word", ".xlsx": "Excel", ".pptx": "PowerPoint", ".doc": "Word", ".xls": "Excel",
                       ".ppt": "PowerPoint"}
                name = "/".join(dict.fromkeys(_nm[e] for e in exts))
            else:
                name = self.t("outsum_kind_" + k)
            what = self.t("outsum_" + k + "_" + v, n=self._outfmt_n_images())
            if k == "pdf" and bi:
                what += " " + self.t("outsum_bi")
            parts.append(f"{name} → {what}")
        return " · ".join(parts)

    def _will_output_text(self, kinds=None):
        """1.6.8.3 N6 (S6/T6): 'Sẽ ra: 2pdf-vi.pdf (PDF giữ bố cục) · cạnh file gốc' - luon hien khi co file.
        Tinh bang planned_outputs (cung quy uoc ten voi pha xuat). Danh sach tron: them tom tat tung loai."""
        files = [f for f in (getattr(self, "files", None) or []) if file_kind(f)]
        if kinds is None:
            kinds = self._outfmt_kinds()
        files = [f for f in files if file_kind(f) in kinds]
        if not files:
            return ""
        # FIX-GREAL (G-REAL 12/12 loi nho 3): dang dich / dang GHI file -> giu nguyen dong da bao (truoc: file dau vua tao
        # tren dia la ten tinh lai nhay sang '(2)' = ten cua LAN CHAY SAU, gay hieu nham)
        try:  # khoa gom ca lua chon 'Xuất ra' / noi luu (doi giua chung -> tinh lai ngay)
            _ck = (tuple(files), tuple(kinds), tuple(str(out_format_of(self.settings, k)) for k in kinds),
                   repr(sorted((k, str(v)) for k, v in (self.settings or {}).items()
                               if k.startswith(("save_", "out_", "bilingual")))))
        except Exception:  # noqa: BLE001
            _ck = None
        _busy = False
        try:
            _jt, _lt = getattr(self, "job_thread", None), getattr(self, "_layout_thread", None)
            _busy = bool((_jt is not None and _jt.is_alive()) or (_lt is not None and _lt.is_alive()))
        except Exception:  # noqa: BLE001
            _busy = False
        _cache = getattr(self, "_will_out_cache", None)
        if _busy and _ck is not None and _cache and _cache[0] == _ck:
            return _cache[1]
        from . import save_open

        lang = (getattr(self, "_job_opts", None) or {}).get("dst_lang") or self.settings.get("dst_lang") or "vi"
        if not isinstance(lang, str) or not re.match(r"^[A-Za-z-]{2,8}$", lang):
            lang = "vi"
        try:
            outs = planned_outputs(files, self.settings, lang=lang, ask_dir=getattr(self, "_job_ask_dir", None))
        except Exception:  # noqa: BLE001 - dong goi y khong bao gio lam hong giao dien
            outs = []
        mode = save_open.save_mode_of(self.settings)
        dirs = {d for _n, _l, d in outs}
        if mode == "ask" and not getattr(self, "_job_ask_dir", None):
            where = self.t("will_out_ask")
        elif mode != "beside_source" and len(dirs) == 1 and None not in dirs:
            where = self.t("will_out_in", d=next(iter(dirs)))
        else:
            where = self.t("will_out_beside")
        if outs and len(outs) <= 3:
            what = ", ".join(f"{n} ({lab})" for n, lab, _d in outs)
        else:
            what = self.t("will_out_n", n=len(outs))
        txt = self.t("will_out", what=what, where=where)
        if len(kinds) > 1:
            txt += " — " + self._outfmt_summary(kinds)
        self._will_out_cache = (_ck, txt)
        return txt

    def _on_outfmt_pick(self, _e=None):
        """Luu ngay lua chon (tung loai rieng). Doi khi dang dich / sau khi xong -> file chua xuat theo lua chon
        moi; file DA xong thieu dinh dang moi -> lam them tu ban dich da luu (_reconcile_outputs)."""
        c = getattr(self, "outfmt_combo", None)
        if c is None:
            return
        v = c.get()
        for lab, m in getattr(self, "_outfmt_entries", None) or []:
            if v == lab:
                for k, val in m.items():
                    set_out_format(self.settings, val, kind=k)
                try:
                    config.save_settings(self.settings)
                except Exception:  # noqa: BLE001 - khong luu duoc van dung trong phien
                    pass
                self._refresh_outfmt_state()
                self._sync_settings_outfmt()
                # 1.6.8.3 N7/N6: khong ghi goi y vao dong trang thai; dong "Sẽ ra:" da cap nhat o tren.
                self._reconcile_outputs()
                return

    def _on_bilingual_toggle(self):
        """1.6.8.2 "Kèm bản song ngữ": luu ngay, dong xam cap nhat, file da xong -> lam them ban song ngu."""
        try:
            self.settings["bilingual"] = bool(self.bilingual_var.get())
            if OUT_KEYS["pdf"] not in self.settings:
                set_out_format(self.settings, out_format_of(self.settings, "pdf"), kind="pdf")
            self.settings["word_flow_export"] = "off" if out_format_of(self.settings, "pdf") == "pdf" else (
                "bilingual" if self.settings["bilingual"] else "translation")
        except (tk.TclError, AttributeError):
            return
        self._refresh_outfmt_state()
        self._reconcile_outputs()

    def _sync_settings_outfmt(self):
        """Combo man chinh doi -> 3 combo trong Cai dat (neu dang mo) hien dung gia tri moi."""
        for _k, _cb in (getattr(self, "_set_outfmt_combos", None) or {}).items():
            try:
                _cb.set(self._outfmt_label(_k, out_format_of(self.settings, _k), True))
            except tk.TclError:
                pass


    def _refresh_outfmt_state(self):
        """Combo "Xuất ra:" theo loai file trong danh sach; KHONG khoa khi dang dich (user 22:05)."""
        c = getattr(self, "outfmt_combo", None)
        if c is None:
            return
        try:  # 1.6.8.9: kiem lien tuc trang/chuong truoc khi dich
            from . import book1689 as _bk_pf

            _pdfs = [f for f in files if str(f).lower().endswith(".pdf")]
            if _pdfs:
                warnings += _bk_pf.check_continuity(_pdfs)["issues"]
        except Exception:  # noqa: BLE001 - kiem phu khong chan dich
            pass
        try:
            kinds = self._outfmt_kinds()
            entries = self._outfmt_build_entries(kinds)
            self._outfmt_entries = entries
            vals = [lab for lab, _m in entries]
            cur = self._outfmt_current_label(entries, kinds)
            if cur not in vals:
                vals = vals + [cur]
            if tuple(c.cget("values") or ()) != tuple(vals):
                c.configure(values=vals)
            if c.get() != cur:
                c.set(cur)
            _w = max(19, min(28, max(len(x) for x in vals) + 1))
            if int(str(c.cget("width")) or 0) != _w:
                c.configure(width=_w)
            st = "readonly" if kinds else "disabled"
            if str(c.cget("state")) != st:
                c.configure(state=st)
            ln = getattr(self, "outfmt_line", None)
            if ln is not None:
                # 1.6.8.3 N6: LUON hien "Sẽ ra: ..." (ca khi 1 loai) - ten tinh bang quy uoc pha xuat.
                txt = self._will_output_text(kinds)
                if ln.cget("text") != txt:
                    ln.configure(text=txt)
                _bar = self._outfmt_line_parent_bar
                if txt and _bar.winfo_manager() and not ln.winfo_manager():
                    ln.pack(after=_bar, anchor="e", padx=8, pady=(0, 2))
                elif (not txt or not _bar.winfo_manager()) and ln.winfo_manager():
                    ln.pack_forget()
        except (tk.TclError, AttributeError):
            pass

    def _range_hint(self):
        running = bool(self.job_thread and self.job_thread.is_alive())
        if running and not self._user_pause.is_set():
            return self.t("range_locked_tip")
        return self.t("range_tip")

    def _range_all_labels(self):
        return tuple(i18n.get(lg, "range_all") for lg in ("vi", "en", "fr"))

    def _range_box_text(self):
        w = getattr(self, "range_combo", None)
        if w is None:
            return self.t("range_all")
        try:
            return str(w.get())
        except tk.TclError:
            return self.t("range_all")

    def _range_set_box(self, spec):
        """Hien khoang (chuoi chuan) trong o; "" -> "Tat ca" (ngon ngu giao dien)."""
        w = getattr(self, "range_combo", None)
        if w is None:
            return
        try:
            _st = str(w.cget("state"))
            if _st == "disabled":
                w.configure(state="normal")
            w.set(spec if spec else self.t("range_all"))
            if _st == "disabled":
                w.configure(state="disabled")
        except tk.TclError:
            pass

    def _range_normalize_box(self):
        """Roi o / Enter: viet lai gon ("1 - 5, 3–9" -> "1-9"); sai thi de nguyen
        (bao khi bam Dich - khong bat loi giua luc user dang go)."""
        from . import page_range as PR

        txt = self._range_box_text()
        try:
            pages = PR.parse(txt, None, self._range_all_labels())
        except PR.RangeError:
            return
        new = PR.to_spec(pages)
        if (new or self.t("range_all")) != txt:
            self._range_set_box(new)

    def _range_error(self, code, **info):
        from . import page_range as PR  # noqa: F401 - cung module voi ma loi

        info.setdefault("tok", "")
        info.setdefault("a", "")
        info.setdefault("b", "")
        info.setdefault("n", "")
        info.setdefault("name", "")
        info.setdefault("r", "")
        try:
            body = self.t("range_err_" + code, **info)
        except Exception:  # noqa: BLE001
            body = self.t("range_err_bad", **info)
        self.set_status(body)
        self.log("⚠ " + body)
        messagebox.showwarning(self.t("range_err_title"), body + "\n\n" + self.t("range_err_tail"))
        try:
            self.range_combo.focus_set()
        except (tk.TclError, AttributeError):
            pass

    def _range_validate(self, files, text=None, quiet=False):
        """Kiem o "Trang:" TRUOC khi dich. Tra ve (spec, notes) - spec "" = tat ca;
        None = khong hop le (da bao ro vi/en/fr, KHONG bat dau)."""
        from . import page_range as PR

        text = self._range_box_text() if text is None else text
        labels = self._range_all_labels()
        try:
            pages = PR.parse(text, None, labels)
        except PR.RangeError as e:
            if not quiet:
                self._range_error(e.code, **e.info)
            return None
        if pages is None:
            return "", []
        pdfs = [f for f in files if str(f).lower().endswith(".pdf")]
        others = [f for f in files if not str(f).lower().endswith(".pdf")]
        notes = []
        known = {}
        for f in pdfs:
            try:
                known[f] = int(pdf_page_count(f))
            except Exception:  # noqa: BLE001 - mat khau / hong: luong dich tu cat + bao
                pass
        if len(pdfs) == 1 and pdfs[0] in known:
            f, n = pdfs[0], known[pdfs[0]]
            try:
                PR.parse(text, n, labels)
            except PR.RangeError as e:
                if not quiet:
                    self._range_error(e.code, name=os.path.basename(f), **e.info)
                return None
        elif known:
            empty = [(f, n) for f, n in known.items() if min(pages) >= n]
            part = [(f, n) for f, n in known.items() if max(pages) >= n and min(pages) < n]
            if len(empty) == len(pdfs):
                if not quiet:
                    self._range_error("none", r=PR.display(pages), n=max(known.values()))
                return None
            if empty:
                notes.append(self.t("range_skip_note", k=len(empty), name=os.path.basename(empty[0][0]),
                                    n=empty[0][1]))
            if part:
                notes.append(self.t("range_clip_note", k=len(part), name=os.path.basename(part[0][0]),
                                    n=part[0][1]))
        if others:
            notes.append(self.t("range_nonpdf_note"))
        return PR.to_spec(pages), notes

    def _range_job_key(self, opts):
        """Khoa 'cung cach dich': ngon ngu, chuyen nganh, bang thuat ngu, nha cung
        cap, OCR, che do dich. Khac khoa -> khong dung lai trang cu."""
        import hashlib

        d = {k: (opts or {}).get(k) for k in self._RANGE_KEY_FIELDS}
        try:
            d["mode"] = config.translate_mode_of(opts or {})
        except Exception:  # noqa: BLE001
            d["mode"] = "unknown"
        raw = json.dumps(d, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    @staticmethod
    def _range_page_ok(p, offline_only):
        """Trang dung lai duoc: xong (co the co canh bao), khong loi, khong dang
        doc lai do, khong phai ban offline cho nang cap; trang dich o che do (3)
        chi dung lai khi dot moi cung o che do (3)."""
        if not isinstance(p, dict) or p.get("translate_error") or p.get("ocr_error"):
            return False
        if p.get("ocr_vlm_incomplete"):
            return False
        if page_status_key(p) not in (FILE_STATUS_DONE, FILE_STATUS_WARNING):
            return False
        if p.get("offline_only_mode") and not offline_only:
            return False
        if p.get("offline") and not (offline_only and p.get("offline_only_mode")):
            return False
        return True

    def _range_carry(self, files, opts, spec):
        """Dot MOI (bam Dich): trang da dich o dot truoc (trong bo nho hoac ghi tren
        dia sau dot theo khoang) cua cung file + cung khoa -> {path: [trang]}.
        Ca 2 dot deu 'Tat ca' -> khong dung lai (giu hanh vi cu)."""
        from . import page_range as PR

        key = self._range_job_key(opts)
        oo = config.translate_mode_of(opts or {}) == "offline_only"
        pdfs = [f for f in files if str(f).lower().endswith(".pdf")]
        mem_ok = getattr(self, "_job_key", None) == key and (spec or getattr(self, "_job_ranged", False))
        out = {}
        for f in pdfs:
            got = {}
            if spec:
                for p in PR.done_pages_for(f, key):
                    if self._range_page_ok(p, oo) and isinstance(p.get("page_in_file"), int):
                        got[p["page_in_file"]] = p
            if mem_ok:
                for p in self.pages:
                    if p.get("source") == f and isinstance(p.get("page_in_file"), int) and self._range_page_ok(p, oo):
                        got[p["page_in_file"]] = p
            if not got and not spec:
                # dot 'Tat ca' sau 1 dot theo khoang cua phien truoc (da tat app)
                for p in PR.done_pages_for(f, key):
                    if self._range_page_ok(p, oo) and isinstance(p.get("page_in_file"), int):
                        got[p["page_in_file"]] = p
            if not got:
                # R2-1: file doi ten/di chuyen - tra trang da dich theo
                # dinh danh noi dung (duong dan cu trong so nhan dien).
                try:
                    from . import job_plan1688 as _jp_c
                    _rec = _jp_c.recognise(config.BASE_DIR, f)
                    _old = (_rec.get("entry") or {}).get("path")
                    if _rec["kind"] == "resume" and _old and _old != f:
                        for p in PR.done_pages_for(_old, key):
                            if self._range_page_ok(p, oo) and isinstance(
                                    p.get("page_in_file"), int):
                                q = dict(p)
                                q["source"] = f
                                got[q["page_in_file"]] = q
                except Exception:  # noqa: BLE001
                    pass
            if got:
                out[f] = [dict(got[k]) for k in sorted(got)]
        return out

    def _range_pages_for(self, f, n, keep=()):
        """Trang (0-based) se co trong ban dich cua file ``f`` (n trang): khoang
        DANG chon (doi duoc khi Tam dung) + trang da xong/dung lai (``keep``).
        None = tat ca trang. Khoang hong -> chi trang da xong (an toan)."""
        from . import page_range as PR

        spec = getattr(self, "_job_range_spec", "") or ""
        if not spec:
            return None
        try:
            sel = PR.from_spec(spec, n) or set()
        except PR.RangeError:
            sel = set()
        return set(sel) | {int(p) for p in keep if 0 <= int(p) < n}

    def _range_limited_files(self):
        """[(file, so_trang_trong_ban_dich, tong_trang, set_trang)] cho file PDF cua
        dot co trang NGOAI khoang (theo lua chon cua user)."""
        out = []
        if not getattr(self, "_job_ranged", False):
            return out
        for f, n in (getattr(self, "_job_npages", None) or {}).items():
            got = {p.get("page_in_file") for p in self.pages if p.get("source") == f}
            got.discard(None)
            if n and len(got) < n:
                out.append((f, len(got), n, got))
        return out

    def _range_done_text(self, limited):
        from . import page_range as PR

        if len(limited) == 1:
            f, _k, n, got = limited[0]
            return self.t("range_done_status", r=PR.display(got) or "-",
                          rest=PR.display(PR.complement(got, n)))
        return self.t("range_done_status_n", k=len(limited))

    def _range_export_opts(self, src, opts):
        """Xuat PDF giu bo cuc: dot vua dich theo khoang -> chi dich lai cac trang
        co trong dot (trang ngoai khoang giu nguyen ban goc, khong gui di dich)."""
        from . import page_range as PR

        _partial = getattr(self, "_partial_export", None) or {}
        if src in _partial:
            return dict(opts, page_range=_partial[src])
        if not getattr(self, "_job_ranged", False) or src not in (getattr(self, "_job_npages", None) or {}):
            return opts
        n = self._job_npages[src]
        got = {p.get("page_in_file") for p in self.pages if p.get("source") == src}
        got.discard(None)
        if n and len(got) >= n:
            return dict(opts, page_range="")
        return dict(opts, page_range=PR.to_spec(got) or "0")

    def _mode3_export_opts(self, src, opts):
        """FIXM: trang cua file ``src`` da dich o che do (3) (co ``offline_only_mode``) ->
        opts["_mode3_pages"] (so trang, 0-based): xuat PDF giu bo cuc / muc luc dung lai ban
        offline cho cac trang do (khoi da dich o (3) giu nguyen sau khi doi che do)."""
        pg = sorted({int(p["page_in_file"]) if isinstance(p.get("page_in_file"), int) else 0
                     for p in self.pages
                     if p.get("source") == src and p.get("offline_only_mode")
                     and (isinstance(p.get("page_in_file"), int)
                          or str(src).lower().endswith(self._IMAGE_EXTS))})  # 1.6.8.1: anh = trang 0 cua PDF boc
        return dict(opts, _mode3_pages=pg) if pg else opts

    def _range_record_done(self):
        """Dot xong (khong Dung): ghi trang da dich cua dot theo khoang (dung lai sau
        khi tat may); dot 'Tat ca' khong dung lai gi -> xoa ghi cu cua file."""
        from . import page_range as PR

        files = list((getattr(self, "_job_npages", None) or {}).keys())
        if not files:
            return
        key = getattr(self, "_job_key", None)
        data = PR.load_done()
        oo = config.translate_mode_of(getattr(self, "_job_opts", None) or {}) == "offline_only"
        changed = False
        for f in files:
            k = os.path.abspath(f)
            pages = [dict(p) for p in self.pages if p.get("source") == f and self._range_page_ok(p, oo)]
            if not getattr(self, "_job_ranged", False) or not key or not pages:
                if data.pop(k, None) is not None:
                    changed = True
                continue
            data[k] = {"sig": PR.file_sig(f), "key": key, "pages": pages, "ts": time.time()}
            changed = True
        if changed:
            PR.save_done(data)

    # ------------------------------------------------------------------ 1.6.8.3 mat mang / du phong offline
    def _hook_net_stages(self):
        """engine_plan.STAGE_HOOK (LANE A) goi tu LUONG NEN -> day vao job_queue (Tk chi o luong chinh)."""
        try:
            from . import engine_plan as _ep

            q = self.job_queue
            _ep.STAGE_HOOK[0] = lambda stage, d: q.put(("net_stage", (stage, dict(d or {}))))
        except Exception:  # noqa: BLE001
            pass

    def _net_where(self, d):
        """'<file> trang i/n' (+ ' · hình i/n') tu CTX cua engine_plan."""
        f = d.get("file") or self._active_file or ""
        name = os.path.basename(str(f)) if f else ""
        parts = []
        if d.get("page") and d.get("pages"):
            parts.append(self.t("net_page", i=d["page"], n=d["pages"]))
        else:
            # Duong dich (Google gop lo ca trang) khong co CTX trang -> lay trang dang lam tu thanh tien do
            # (PC 2026-12-11 19:02: dong mat mang thieu 'trang i/n').
            # (thanh tien do la %, KHONG phai so trang - PC 19:15 ra 'trang 100/100') -> dung _live_page
            # (duong_dan, so_trang_da_xong, tong_trang) cua su kien file_progress.
            try:
                _lp = getattr(self, "_live_page", None)
                if _lp and (not f or _lp[0] == f):
                    _done, _tot = int(_lp[1] or 0), int(_lp[2] or 0)
                    if _tot > 0:
                        parts.append(self.t("net_page", i=min(_done + 1, _tot), n=_tot))
            except (AttributeError, ValueError, TypeError, IndexError):
                pass
        if d.get("picture") and d.get("pictures"):
            parts.append(self.t("net_picture", i=d["picture"], n=d["pictures"]))
        where = " · ".join(parts)
        return (name + (" " + where if where else "")).strip()

    def _on_net_stage(self, stage, d):
        """User 11:20-11:22: 1 dong cu the, CAP NHAT TAI CHO (khong chong):
        - net_retry: 'Mất mạng — đang thử lại Google/Lens (lần n, thử lại sau Xs) — <file> trang i/n' (cong tac BAT);
          cong tac TAT: 'Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — <file> trang i/n'.
        - offline_backup: 1 thong bao (dich tam offline, to vang, tu dich lai bang Google).
        - network_back: 'Đã có mạng lại — tiếp tục bằng Lens/Google…'.
        Moi su kien 1 dong nhat ky (net_retry: chi lan dau moi dot mat mang)."""
        d = d or {}
        where = self._net_where(d)
        if stage in ("net_retry", "net_paused"):
            first = not getattr(self, "_net_down_logged", False)
            self._net_down_logged = True
            self._net_tries = int(getattr(self, "_net_tries", 0) or 0) + (1 if stage == "net_retry" else 0)
            if offline_fallback_on(self.settings) and stage == "net_retry":
                msg = self.t("net_retry_line", n=max(1, self._net_tries),
                             s=int(round(float(d.get("next_retry_s") or 0))), where=where)
            else:
                msg = self.t("net_paused_line", where=where)
            msg = msg.rstrip(" —")
            self.set_status(msg)
            if first:
                self.log("⚠ " + msg)
                self._net_wait_toast(msg)
            return msg
        if stage == "page_recheck":
            # 1.6.8.3 (PC roitt: ~28 phut im lang khi chot do-no-harm dung lai trang): 1 dong trang thai cap nhat tai
            # cho; nhat ky chi 1 dong cho moi trang.
            msg = self.t("page_recheck_line", where=where, k=int(d.get("round") or 1),
                         m=int(d.get("max") or 1)).rstrip(" —")
            self.set_status(msg)
            _key = (str(d.get("file") or self._active_file or ""), d.get("page"))
            if getattr(self, "_recheck_logged", None) != _key:
                self._recheck_logged = _key
                self.log("… " + msg)
            return msg
        if stage == "offline_backup":
            msg = self.t("net_backup_line", where=where).replace(" ,", ",").replace("  ", " ")
            self.set_status(msg)
            self.log("⚠ " + msg)
            return msg
        if stage == "network_back":
            self._net_down_logged = False
            self._net_tries = 0
            self._net_wait_since = None
            self._net_back_recent = time.monotonic() + 30.0  # 1 thong bao 'Đã có mạng lại' (khong kem dong Google cu)
            msg = self.t("net_back_line_backup" if d.get("was_backup") else "net_back_line")
            self.set_status(msg)
            self.log("✓ " + msg)
            return msg
        return None

    def _ms_show_lazy(self):
        """Nang cao: danh sach bo dich offline CHI dung khi user bam (khong nap offline_mt/model_store luc mo app)."""
        h = getattr(self, "_ms_holder", None)
        if h is None:
            return
        try:
            for w in h.winfo_children():
                w.destroy()
            self._build_offline_models(h)
            self._hook_offline()  # bao tien do tai
        except Exception as e:  # noqa: BLE001
            self.log("⚠ " + self.t("ms_unavailable") + " — " + _safe_err(e))

    def _forget_all_fixes(self):
        """1.6.8.3 DON: GOP "Quên các chữ đã sửa đã nhớ" + "Quên các chỗ đã sửa trong Word" -> 1 nut, hoi 1 lan.
        Chi xoa du lieu cua app (user_fixes.json + danh sach cho sua Word); khong dong vao file Word / ban dich nao."""
        n1 = n2 = 0
        try:
            from . import user_fixes

            n1 = int(user_fixes.count() or 0)
        except Exception:  # noqa: BLE001
            user_fixes = None
        try:
            from . import word_extras as WX

            n2 = int(WX.count_corrections() or 0)
        except Exception:  # noqa: BLE001
            WX = None
        if n1 + n2 <= 0:
            self.set_status(self.t("forget_all_none"))
            return None
        if not messagebox.askyesno(self.t("btn_forget_all_fixes"), self.t("forget_all_ask", a=n1, b=n2),
                                   default="no", parent=self):
            return None
        ok = True
        if n1 and user_fixes is not None:
            ok = bool(user_fixes.forget_all()) and ok
        if n2 and WX is not None:
            ok = bool(WX.forget_corrections()) and ok
        msg = self.t("forget_all_done", a=n1, b=n2) if ok else self.t("forget_fixes_fail")
        self.log(("ⓘ " if ok else "⚠ ") + msg)
        self.set_status(msg)
        return ok

    def _needs_tesseract(self):
        """1.6.8.3 R5b: engine_plan.plan(settings)['needs_tesseract']; khong co engine_plan -> khong phai Chi Lens."""
        try:
            from . import engine_plan

            return bool(engine_plan.plan(self.settings).get("needs_tesseract"))
        except Exception:  # noqa: BLE001
            try:
                return config.ocr_reader_of(self.settings) != "lens_only"
            except Exception:  # noqa: BLE001
                return True

    def _mode_conflict(self):
        """1.6.8.3 R7b: 'offline_lens' khi Chi dich offline + Chi Lens."""
        try:
            from . import engine_plan

            return engine_plan.plan(self.settings).get("conflict")
        except Exception:  # noqa: BLE001
            try:
                if _translate_mode_of(self) == "offline_only" and config.ocr_reader_of(self.settings) == "lens_only":
                    return "offline_lens"
            except Exception:  # noqa: BLE001
                pass
            return None

    def _resolve_mode_conflict(self):
        """1.6.8.3 R7b: hoi RO 1 lan: Co = Chi may + dich offline; Khong = Chi Lens + Chi online; Huy = chua dich.
        Dot tu dong (khong ai ngoi may) -> KHONG doi gi, khong dich, bao 1 dong. Tra True = duoc bat dau."""
        if self._mode_conflict() != "offline_lens":
            return True
        msg = self.t("conflict_status")
        if getattr(self, "_auto_start", False):
            self._auto_notice(self.t("conflict_title"), msg)
            self.set_status(msg)
            self.log("⚠ " + msg)
            return False
        ans = messagebox.askyesnocancel(self.t("conflict_title"), self.t("conflict_body"))
        if ans is None:
            self.set_status(msg)
            self.log("⚠ " + msg)
            return False
        if ans:
            self._set_ocr_reader("machine", origin="conflict")
            self.log("ⓘ " + self.t("conflict_chose_machine"))
        else:
            self._set_translate_mode("online_only", origin="conflict")
            self.log("ⓘ " + self.t("conflict_chose_online"))
        return self._mode_conflict() != "offline_lens"

    def _start_job(self, resume=False, from_state=None, keep_done=False):
        """Bat dau dot dich. resume=True chi dung khi user bam 'Da xac minh,
        dich tiep' o hop xac minh Google (giu co _verified_once de E27
        khong mo lai trinh duyet vo han)."""
        try:  # S10: dem thoi gian theo giai doan tu dau dot
            from . import stage_timing as _st10
            _st10.reset()
        except Exception:
            pass
        # FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa -> chua biet user
        # chon che do gi -> KHONG dich (ke ca phim tat Ctrl+Enter): mo hop bao
        # + de user bam Thu lai truoc.
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            self._show_settings_locked()
            return
        if not self.files:
            self._modal_or_notice(messagebox.showwarning, self.t("warn_no_files_title"), self.t("warn_no_files_body"))
            return
        # FIXM (user 2026-11-28): dot dich lai tu dong (tu dich tiep, sau xac minh Google, sau
        # khi tai xong bo offline...) -> trang/file da dich offline o che do (3) (co
        # offline_only_mode) GIU NGUYEN, chi khoi chua dich / that bai moi dich lai theo che
        # do hien tai. (User bam "Dich"/"Dich lai" tay = dot moi, resume=False -> dich lai.)
        if resume and not from_state and not getattr(self, "_offline_only_restore", None):
            self._offline_only_restore = {
                (p.get("source"), p.get("page_in_file")): dict(p)
                for p in self.pages
                if p.get("offline") and p.get("offline_only_mode")
                and not p.get("translate_error") and not p.get("failed_paras")
            } or None
        # SAVE: ban dich PDF cua dot TRUOC dang duoc ghi (tu xuat sau dot) -> chua
        # bat dot moi (2 luong cung dung Google = de bi chan hon); bao 1 dong.
        _lt = getattr(self, "_layout_thread", None)
        if (not resume and from_state is None and getattr(self, "_auto_export_pending", None)
                and _lt is not None and _lt.is_alive()):
            self.set_status(self.t("save_busy_prev"))
            return
        if self.job_thread and self.job_thread.is_alive():
            self._modal_or_notice(messagebox.showinfo, self.t("info_running_title"), self.t("info_running_body"))
            return
        # Dot bam tay moi thay the hen tu dich tiep (neu co): huy hen
        # cu de khong chay chong 2 dot.
        try:
            self._cancel_auto_resume()
        except Exception:
            pass
        self._ar_stop_countdown()  # (D) tu dich tiep: dot bat dau -> het dem nguoc
        try:
            self._hide_packwait_card()  # FIXI-P (H-2): dot bat dau -> the cho bo offline an
        except Exception:  # noqa: BLE001
            pass
        # 1.6.8.3 R7b: Chi dich offline + Chi Lens MAU THUAN (Lens can mang) -> noi ro, KHONG am tham doi che do.
        if not self._resolve_mode_conflict():
            return
        if self._needs_tesseract() and not self.tesseract_cmd and "tesseract" not in available_engines():
            # 1.6.8.3 R5b: CHI hoi Tesseract khi che do OCR can may (Chi may / Tu dong) - Chi Lens khong bao gio hoi.
            # 1.6.8.2 §11: dot tu dong -> nguoi dung DA dong y dich luc bat dau dot nay -> di tiep + bao.
            if not self._modal_or_notice(
                messagebox.askyesno,
                self.t("ask_no_tess_title"),
                self.t("ask_no_tess_body"),
                auto_value=True,
            ):
                return
        # SAVE: phong loi TRUOC khi dich - thu muc luu ghi duoc + du cho; che do
        # "Hoi moi lan" -> hoi 1 lan cho ca dot (Huy = khong dich).
        # RANGE: kiem o "Trang:" TRUOC khi dich (sai -> bao ro, KHONG bat dau).
        # Tiep tuc dot cu: o van la khoang cua dot (hien luc mo lai) -> dung dung
        # khoang da luu; user sua o roi Tiep tuc -> khoang moi (trang da xong giu).
        # Tu dich lai (resume=True: sau xac minh / nang cap / hen gio) -> giu
        # khoang cua dot vua chay (o co the da bi sua sau do).
        _range_notes = []
        if resume and not from_state:
            _range_spec = getattr(self, "_job_range_spec", "") or ""
        elif from_state and self._range_box_text() == (getattr(self, "_range_from_state", None) or object()):
            _range_spec = str((from_state.get("opts") or {}).get("page_range") or "")
        else:
            _rv = self._range_validate(self._run_files_now())
            if _rv is None:
                return
            _range_spec, _range_notes = _rv
        if not self._precheck_save(resume=bool(resume or from_state)):
            return
        # V1: dot bam tay moi thi 'de xac minh sau' cua dot cu het tac dung
        # (chi xoa co, KHONG xoa cooldown Google - van chan goi vo ich
        # den khi het thoi gian cho) + reset co E27.
        if not resume:
            self._maybe_end_ocr_reuse(force=True)  # FIXC5B §20.7: dot bam tay moi -> OCR moi nhu thuong
            try:  # C6-PDF (ALL-9): dot moi bo ket qua OCR cu cua cac dot truoc
                from .ocr_engine import memo_clear as _memo_clear

                _memo_clear()
            except Exception:  # noqa: BLE001
                pass
            self._clear_provider_notice()
            self._verified_once = False
            self._auto_resume_attempts = 0
            self._auto_resume_failures_before = 0
            try:
                if self.translator.verification_deferred:
                    self.translator.clear_verification_defer()
            except Exception:
                pass
            # fix44: dot bam tay moi -> cooldown cu khong chan im lang (thu
            # that 1 lan moi dich vu) + thu lai trinh duyet Google.
            try:
                self.translator.reset_batch_flags()
            except Exception:
                pass
        # URL xac minh cua dot cu khong duoc roi sang dot moi - tin hieu
        # CAPTCHA o cuoi dot phai la cua dot nay.
        try:
            self.translator.last_verification_url = None
        except Exception:
            pass
        self.job_stop.clear()
        self._job_pause.clear()
        self._user_pause.clear()
        # realfix D2 (B2 API): lenh Dung/Tam dung cua dot truoc khong cat dot
        # nay (ke ca "Tiep tuc dich" tu trang thai da luu, khong qua
        # reset_batch_flags) + nut Dung duoc thay trong MOI lan cho cua
        # translator (cho xac minh Google toi 600 s, cho mat mang, cho N3).
        self._bw_offline_chosen = False
        self._wire_translator_waits()
        self._paused_at = None
        self._install_pause_gate()
        self._verify_offered_url = None
        self._verify_restart_pending = False
        self._job_paused = False
        opts = self._current_options()
        # OCRV: muc Kỹ nhất ma chua tai mo hinh nao -> moi tai (dot van chay voi OCR Chuẩn).
        # Nho lua chon lan nay de lan sau mo app khoi chon lai.
        self._persist_choices()
        restored = None
        if keep_done and resume and not from_state:
            # FIXLIVE L1c (UNDERSTAND §17-L1c): tu dich tiep dot ("job" / sau "Da xac minh") -> GIU trang/file da xong
            # (khong OCR/dich/ghi lai - truoc day lam lai MOI file -> Office ghi trung "<ten>-vi (2).pdf"). Trang loi /
            # trang offline cho nang cap -> lam lai nhu cu.
            try:
                restored = self._restorable_pages({"pages": [p for p in (self.pages or []) if not p.get("offline")
                                                             and not p.get("failed_paras")]}) or None
            except Exception:  # noqa: BLE001
                restored = None
        if from_state:
            # final2: tiep tuc dot tam dung/dung: dung lai DUNG lua chon dich
            # cua dot cu (khoa TM gom ngon ngu/chuyen nganh/nha cung cap ->
            # doan da dich lay lai tu TM, khong goi dich vu lan 2).
            # (D): "page_range" = cho san cho RANGE (khoang trang cua dot) - khong co thi bo qua.
            for _k in ("src_lang", "dst_lang", "specialty", "medical_glossary", "translate_provider",
                       "ocr_engine", "ocr_careful", "ocr_two_column", "layout_preserve", "glossary",
                       "page_range"):
                if _k in (from_state.get("opts") or {}):
                    opts[_k] = from_state["opts"][_k]
            restored = self._restorable_pages(from_state) or None
            # 1.6.8.2 N1: dot cu luu bo doc khong co trong ban cai nay (PaddleOCR/EasyOCR) -> dung Tu dong + bao 1 dong
            # (truoc day choose_engine lang le doi sang bo doc khac).
            _oe = str(opts.get("ocr_engine") or "auto")
            if _oe in ("paddleocr", "easyocr") and not _ocr_pkg_present(_oe):
                opts["ocr_engine"] = "auto"
                self.log("ⓘ " + self.t("log_engine_missing", e={"paddleocr": "PaddleOCR",
                                                                  "easyocr": "EasyOCR"}[_oe]))
            opts["page_range"] = _range_spec  # RANGE: khoang dang chon (xem tren)
            _n_rest = sum(len(v) for v in (restored or {}).values())
            self.log(self.t("log_resumed", done=_n_rest, total=from_state.get("total") or "?"))
            # Lane A 15/12 (gate Roitt 73-88): dot da DICH XONG, dong app giua
            # pha GHI (phase="export", thong bao hua "ghi file, khong dich
            # lai") -> pha ghi cua dot resume nay CHI dung ban dich da luu
            # (cache-only Google + Lens nhu lam them dang file): doan tach
            # khac/chua co trong cache giu nguyen goc + vang + dem, tuyet doi
            # khong goi Google/Lens lai (truoc day goi 1 doan 784 ky tu +
            # doc lai Lens hinh -> CAPTCHA).
            if from_state.get("phase") == "export":
                self._resume_export_cache_only = {
                    f for f in (from_state.get("files") or []) if isinstance(f, str)}
            else:
                self._resume_export_cache_only = set()
        else:
            self._clear_resume_state()
            if not resume:
                self._resume_export_cache_only = set()
        # RANGE: dot MOI -> dung lai trang da dich (cung file + cung cach dich) cua
        # dot truoc (theo khoang) - khong OCR/dich lai; gop vao trang da xong.
        opts["page_range"] = _range_spec
        if not from_state and not resume:
            _carry = self._range_carry(self._run_files_now(), opts, _range_spec)
            if _carry:
                restored = _carry
                self.log(self.t("log_range_reuse", n=sum(len(v) for v in _carry.values())))
        elif resume and not from_state and getattr(self, "_job_ranged", False):
            # tu dich lai cung dot (sau xac minh / nang cap): giu trang xong cua dot
            _carry = self._range_carry(self._run_files_now(), opts, _range_spec or "")
            if _carry:
                restored = _carry
        self._job_range_spec = _range_spec
        self._job_npages = {}
        self._job_key = self._range_job_key(opts)
        self._job_ranged = bool(_range_spec) or bool(restored and any(
            str(f).lower().endswith(".pdf") for f in (restored or {})))
        if from_state and str((from_state.get("opts") or {}).get("page_range") or ""):
            self._job_ranged = True
        self._range_from_state = None
        self._range_set_box(_range_spec)
        self._job_paused = False
        self._job_opts = opts
        self._daily_done_seen = 0
        self._job_files = self._run_files_now()
        # 1.6.8.6: nho cai dat theo tung file (ngon ngu/chuyen nganh/khoang
        # trang) de lan sau mo lai dung lai; chi ghi settings, khong chan dot.
        try:
            from . import lane_b_extras as _lx_r

            _store = self.settings.get("file_settings")
            for _f in self._job_files:
                _store = _lx_r.remember_file_settings(_store, _f, opts)
            self.settings["file_settings"] = _store
            config.save_settings(self.settings)
        except Exception:  # noqa: BLE001
            pass
        if not resume and not from_state:
            # D2 (1.6.8.4): chon >~50 trang mot luot -> nhac nhe dich tung
            # chuong 15-20 trang (Google de chan khi dich dai); chi nhac,
            # khong chan, dot van chay nhu user chon.
            try:
                from . import page_range as _PR2

                _sel_n = 0
                for _f in self._job_files:
                    if file_kind(_f) != "pdf":
                        _sel_n += 1
                        continue
                    _n = pdf_page_count(_f)
                    _sel_n += len(_PR2.from_spec(_range_spec, _n)) if _range_spec else _n
                # 1.6.8.4 huong 1: uoc luong khoi luong truoc dot (trang ->
                # ky tu/luot goi) + ngan sach phien/ngay + da dung hom nay.
                try:
                    from . import volume_budget as _vb_e

                    _en, _sess_b, _day_b, _rest_m = _vb_e.settings_of(self.settings)
                    if _en and _sel_n > 0:
                        _chars, _req = _vb_e.estimate(_sel_n)
                        self.log("ⓘ " + self.t(
                            "log_volume_estimate", n=_sel_n,
                            chars=_vb_e.fmt_chars(_chars), req=_req,
                            sess=_vb_e.fmt_chars(_sess_b),
                            day=_vb_e.fmt_chars(_day_b),
                            used=_vb_e.fmt_chars(_vb_e.today_totals()["chars"])))
                        # 1.6.8.6: uoc luong thoi gian theo nhip + ngan sach
                        # ngay con lai + lich nhieu ngay + kiem tra truoc.
                        from . import lane_b_extras as _lx_e
                        from . import slow_pace as _sp_e

                        _est = _lx_e.estimate_job(
                            pages=_sel_n, chars=_chars,
                            slow_pace=_sp_e.enabled(self.settings),
                            pace_level=_sp_e.level_of(self.settings),
                            session_budget=_sess_b, day_budget=_day_b,
                            day_used=_vb_e.today_totals()["chars"],
                            rest_min=_rest_m)
                        self._job_estimate = _est
                        self.log("ⓘ " + self.t(
                            "log_estimate_extra",
                            mins=max(1, round(_est["translate_s"] / 60)),
                            remain=_vb_e.fmt_chars(_est["day_remaining"] or 0),
                            days=max(1, _est["days"])))
                        if _est["exceeds_day_remaining"]:
                            self.log(self.t("log_estimate_day_warn"))
                        # R2-4: dung luong xuat + o con trong truoc sach lon.
                        try:
                            from . import job_plan1688 as _jp_d
                            from . import save_open as _so_d
                            _dst = _so_d.preferred_dir(
                                self._job_files[0], self.settings,
                                getattr(self, "_job_ask_dir", None))
                            _disk = _jp_d.disk_estimate(
                                [(f, pdf_page_count(f) or 1)
                                 for f in self._job_files],
                                _dst, config.BASE_DIR,
                                dual=bool(self.bilingual_var.get()))
                            self._job_disk_estimate = _disk
                            self.log("ⓘ " + _jp_d.disk_line(_disk))
                            if _disk["level"] == "low":
                                self.log("⚠ Ổ đĩa còn ít chỗ so với dung "
                                         "lượng xuất ước tính — cân nhắc "
                                         "Dọn đệm an toàn (menu Tệp).")
                        except Exception:  # noqa: BLE001
                            pass
                        for _f in self._job_files:
                            _pf = _lx_e.preflight(_f)
                            if _pf["warnings"]:
                                self.log("ⓘ " + self.t(
                                    "log_preflight", f=os.path.basename(_f),
                                    warn="; ".join(self.t("preflight_" + _w)
                                                   for _w in _pf["warnings"])))
                except Exception:  # noqa: BLE001
                    pass
                if _sel_n > 50:
                    self.log("ⓘ " + self.t("warn_many_pages", n=_sel_n))
                    # 1.6.8.4 nhip cham: moi bat 1 cham, khong bao gio ep;
                    # dot tu dong (vang nguoi) -> giu nguyen lua chon cu.
                    from . import slow_pace as _sp_d2

                    if not _sp_d2.enabled(self.settings) and self._modal_or_notice(
                        messagebox.askyesno,
                        self.t("ask_slow_pace_title"),
                        self.t("ask_slow_pace_body", n=_sel_n),
                        auto_value=False,
                    ):
                        self.settings["slow_pace_long_book"] = True
                        try:
                            config.save_settings(self.settings)
                        except Exception:  # noqa: BLE001
                            pass
            except Exception:  # noqa: BLE001 - nhac nhe, khong bao gio chan dot
                pass
        # 1.6.8.4 nhip cham: ap nhip cho ca dot + 1 dong thong bao dung su that
        # (nhip hien tai + luong dich trong ngay D4).
        try:
            from . import daily_stats as _ds_sp
            from . import slow_pace as _sp

            _g, _l = _sp.apply(_sp.enabled(self.settings),
                               _sp.level_of(self.settings))
            self._slow_rest = _sp.RestController()
            if _sp.enabled(self.settings):
                _d = _ds_sp.load()
                self.log("ⓘ " + self.t(
                    "log_slow_pace_on", g=int(_g), l=int(_l),
                    m=int(_sp.REST_S // 60), e=_sp.REST_EVERY_PAGES,
                    pages=_d["pages"], paras=_d["paras"], blocked=_d["blocked"]))
        except Exception:  # noqa: BLE001 - nhip cham khong bao gio chan dot
            self._slow_rest = None
        # 1.6.8.4 huong 1: cong ngan sach khoi luong cho dot nay. Dot MOI ->
        # dem lai phien + cong moi; dich tiep (resume) -> giu cong cu (so lan
        # user da bam Tiep tuc qua ngan sach) neu con.
        try:
            from . import volume_budget as _vb_g

            if not resume and not from_state:
                _vb_g.reset_session()
                self._budget_gate = _vb_g.BudgetGate(self.settings)
                self._budget_notice = None
                self._budget_cancel_auto_resume()
            elif getattr(self, "_budget_gate", None) is None:
                self._budget_gate = _vb_g.BudgetGate(self.settings)
                # Mo lai app roi dich tiep: khoi phuc so phien/quyen vuot
                # tran cua dung ngay do (khac ngay thi tran ngay tu ledger).
                _snap = (from_state or {}).get("budget") if isinstance(
                    from_state, dict) else None
                if _snap:
                    self._budget_gate.restore(_snap)
        except Exception:  # noqa: BLE001 - ngan sach khong bao gio chan dot
            self._budget_gate = None
        self._attn_done_sent = False  # T5: moi dot (ke ca dich tiep) bao xong 1 lan o cuoi
        self._attn_batch = None
        self.pages = []
        self._live_page = None
        self._user_page_pick = None
        self._waiting_online = None
        self._hide_pause_card()  # FIXE
        self._hide_offline_card()
        self._tm_job_start_check()
        self._refresh_tree()
        # Dat lai trang thai tat ca file ve "cho" truoc khi chay dot moi.
        self.file_statuses = {f: FILE_STATUS_PENDING for f in self.files}
        self._file_progress = {}
        # 1.6.8.3: dot moi -> bo nhan pha cu, ket qua cu, co dung han / file da bo.
        self._file_phase = {}
        self._hard_stop = False
        self._stop_upgrades = False  # bam Dich lai = cho phep nang cap tro lai
        self._skip_files = set()
        self._finish_notes = []
        self._finish_shown_text = None
        self._finish_office_missing = set()
        self._job_flag_n = 0
        self._export_cancelled_name = None
        self._export_cancelled_srcs = set()  # FIX-GREAL K2b
        self._export_error = None
        self._deferred_batch = None
        self._hide_finish_bar()
        self._refresh_file_list()
        # A-22: chua biet so trang -> thanh cho (indeterminate) trong
        # luc chuan bi; co so trang roi moi chuyen sang determinate.
        self._update_batch_progress(0, 0, "preparing")
        self._set_running_locked(True)
        _args = (self._run_files_now(), opts) if not restored else (self._run_files_now(), opts, restored)
        self._cancel_idle_release()  # PERF G3: dot moi -> giu mo hinh
        # C6-PDF (ALL-9 2026-12-10, PC d12f2P: trang scan doc 2 lan - luc dich 146 s + luc xuat 130 s): ca dot (dich ->
        # xuat -> tu dich tiep) dung lai ket qua OCR cua chinh trang do (cung anh, cung cai dat) - 1 trang chi doc 1 lan.
        self._begin_ocr_reuse()
        self.job_thread = threading.Thread(target=self._run_job, args=_args, daemon=True)
        self.job_thread.start()
        self._speed_tick(force=True)  # P5: muc uu tien cua dot ap ngay tu dau
        # Nut chinh tat ngay khi dot dang chay (khong doi event dau tien).
        self._refresh_start_button()
        self.set_status(self.t("status_scanning") + "".join(" · " + _n for _n in _range_notes[:1]))
        if _range_spec:
            from . import page_range as _PR

            self.log(self.t("log_range", r=_PR.display(_PR.parse(_range_spec))))
        for _n in _range_notes:
            self.log("ⓘ " + _n)
        self.log(
            self.t(
                "log_start",
                n=len(self.files),
                s=opts["src_lang"],
                d=opts["dst_lang"],
                sp=opts["specialty"],
                e=self._ocr_log_label(opts),
                c=self.t("log_careful_on") if opts["ocr_careful"] else "",
            )
        )

    def _ocr_log_label(self, opts):
        """FIX-GREAL (G-REAL 12/12 loi nho): dong 'Bat dau' ghi 'OCR auto' (ocr_engine cu luon bi ep 'auto') du bo doc
        that la Chi Lens -> ghi ten che do doc THAT (cung nhan voi menu). Loi -> gia tri cu."""
        try:
            _l = str(self.t("or_" + config.ocr_reader_of(self.settings)))
            return re.sub(r"^\s*OCR\s*:\s*", "", _l)  # log_start da co chu 'OCR '
        except Exception:  # noqa: BLE001
            return opts.get("ocr_engine", "")

    def _wire_translator_waits(self, tr=None):
        """realfix D2: noi translator voi nut Dung (should_stop) va xoa lenh
        Dung/Tam dung cu cua lan cho (resume_online_wait). Translator cu
        khong co API -> bo qua, khong bao gio lam hong viec bat dau dot."""
        tr = tr if tr is not None else self.translator
        if tr is None:
            return
        try:
            fn = getattr(tr, "resume_online_wait", None)
            if callable(fn):
                fn()
        except Exception:
            pass
        try:
            tr.should_stop = self._translator_should_stop
        except Exception:
            pass
        try:  # FIX-GREAL K1: luong dich dung TAI CHO trong translator (hold_while_paused) -> bao 'paused_idle'
            tr.on_paused_idle = self._translator_paused_idle
        except Exception:
            pass

    def _translator_paused_idle(self):
        """FIX-GREAL K1 (G-REAL 12/12 08:30-08:32: bam Tam dung, luong dich dung o lan goi Google ke tiep trong
        online_policy.hold_while_paused - khong qua _wait_if_paused nen khong ai bao 'paused_idle' -> dong trang thai
        ket 'Đang tạm dừng…' toi luc Tiep tuc). Goi tu luong dich; chi xep 1 tin vao hang doi giao dien."""
        try:
            if self._user_pause.is_set():
                self.job_queue.put(("paused_idle", None))
        except Exception:  # noqa: BLE001
            pass

    def _translator_should_stop(self):
        """Goi tu luong nen cua translator. Chi True khi user bam Dung (hoac
        dong app) TRONG LUC dot dang chay: lenh Dung cua dot da xong khong duoc
        cat ngang viec Xuat PDF giu bo cuc / nang cap offline chay sau do."""
        if not self.job_stop.is_set():
            return False
        th = getattr(self, "job_thread", None)
        return bool(th is not None and th.is_alive())

    def _translator_call(self, name):
        """Goi 1 API cat-ngang-lan-cho cua translator (B2); khong co / loi -> False."""
        try:
            fn = getattr(self.translator, name, None)
            if callable(fn):
                fn()
                return True
        except Exception as e:  # noqa: BLE001
            try:
                self.log("ⓘ translator." + name + ": " + _safe_err(e))
            except Exception:
                pass
        return False

    def _unfinished_files(self):
        """1.6.8.3 K2: file cua dot CHUA dich xong (con trang / chua bat dau) - de hoi 1 lan + dong 'Chưa xong'."""
        jf = list(getattr(self, "_job_files", None) or [])
        out = []
        for f in jf:
            if f not in self.files or f in (getattr(self, "_skip_files", None) or set()):
                continue
            st = self.file_statuses.get(f)
            if st in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR) and getattr(self, "_hard_stop", False):
                # Dung han GIUA file: trang dang do bi danh 'loi dich' (doan bi cat) -> la file CHUA XONG, khong phai
                # file loi (PC SD83_B1 11:09: dong 'Chưa xong: không có' + dong file 'Lỗi dịch').
                _pg = [p for p in self.pages if p.get("source") == f]
                _n = int((getattr(self, "_job_npages", None) or {}).get(f) or 0)
                if (_n and len([p for p in _pg if p.get("trans") or p.get("blank")]) < _n) or any(
                        p.get("translate_error") and not p.get("trans") for p in _pg):
                    out.append(f)
                    continue
            if st in (FILE_STATUS_DONE, FILE_STATUS_WARNING, FILE_STATUS_SKIPPED, FILE_STATUS_OCR_ERROR,
                      FILE_STATUS_TRANSLATE_ERROR, FILE_STATUS_NEED_PASSWORD):
                continue
            out.append(f)
        return out

    def _stop_job(self, ask=True):
        """1.6.8.3 K2 "■ Dừng hẳn" (user 10:15 "rõ ràng hiệu quả"): dung NHANH; file DA dich xong van ghi ra dia; huy
        tu dich tiep, hen nang cap, luong nang cap dang chay, dang ky tu chay khi dang nhap; xoa paused_job.json;
        1 dong ket qua. Chi hoi 1 lan khi CON viec chua xong (dot dang chay / tam dung)."""
        running = bool(self.job_thread and self.job_thread.is_alive())
        if ask and not getattr(self, "_auto_start", False):
            _unf = self._unfinished_files() if running else []
            _rs = getattr(self, "_resume_state", None) or {}
            if not running and (getattr(self, "_job_paused", False)
                                or (_rs and _rs.get("phase") != "export")):
                # dot TAM DUNG (ca dot tu lan mo app truoc) = con viec chua xong -> cung hoi 1 lan truoc khi bo.
                # Trang thai pha "export" (AUDIT 1.6.8.4) KHONG phai tam dung: dich da xong,
                # chi con ghi file / hen tu dich tiep -> Dung = huy ghi + huy hen ngay,
                # khong hoi (hoi o day lam test_apply_ui treo o hop thoai sau khi dich xong).
                _unf = list(_rs.get("files") or self._job_files or [None])
            if _unf:
                if not messagebox.askyesno(self.t("ask_stop_title"), self.t("ask_stop_body", n=len(_unf))):
                    return False
        self._hard_stop = True
        self.job_stop.set()
        _lc = getattr(self, "_layout_cancel", None)  # G-24: dang xuat giu bo cuc -> huy o ranh gioi hinh/trang
        if _lc is not None:
            _lc.set()
        self._hide_pause_card()  # FIXE
        self._vlm_call("cancel")  # OCRV: cat ngay request doc lai + tat llama-server
        # realfix D2: lan cho Google dang chay (xac minh toi 600 s, mat mang,
        # N3) ket thuc NGAY (<= 1 s) thay vi o ranh gioi doan ke tiep.
        self._translator_call("stop_online_wait")
        # Dang tam dung: nha co de luong thoat ngay (cong tam dung thay
        # job_stop -> dung, KHONG goi dich vu).
        self._user_pause.clear()
        self._cancel_all_followups()
        # K2: Dung HAN = khong de lai viec "Tiep tuc dich" (truoc: _job_paused=True + paused_job.json giu).
        self._job_paused = False
        if running:
            self.set_status(self.t("status_stopping"))
        else:
            _lt = getattr(self, "_layout_thread", None)
            if not (_lt is not None and _lt.is_alive()):
                # Khong co dot / khong ghi file: chi huy hen (tu dich tiep / nang cap) -> 1 dong, xong ngay.
                self._clear_resume_state()
                self._hard_stop = False
                self.job_stop.clear()
                self.set_status(self.t("stopped_idle"))
                self.log(self.t("stopped_idle"))
            else:
                self.set_status(self.t("status_stopping"))
        self._refresh_start_button()
        return True

    def _cancel_all_followups(self):
        """1.6.8.3 K2: huy MOI viec hen sau cua dot: tu dich tiep, hen nang cap (PendingUpgrades / offline / anh),
        luong nang cap dang chay (qua cong tam dung -> OnlineWaitStopped), dang ky tu chay khi dang nhap.
        KHONG xoa danh sach nang cap tren dia (ban dich offline da giao van nang cap duoc o lan mo app sau)."""
        try:
            self._cancel_auto_resume()
        except Exception:  # noqa: BLE001
            pass
        self._budget_cancel_auto_resume()
        for _attr in ("_pending_upgrade_after_id", "_offline_upgrade_after_id", "_image_upgrade_after_id"):
            _aid = getattr(self, _attr, None)
            if _aid is not None:
                try:
                    self.after_cancel(_aid)
                except (tk.TclError, ValueError):
                    pass
                setattr(self, _attr, None)
        self._stop_upgrades = True  # cong tam dung: luong nang cap gap co nay -> dung
        try:
            self._translator_call("stop_online_wait")
        except Exception:  # noqa: BLE001
            pass
        try:
            self._ar_stop_countdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._ar_sync()  # job_stop + het hen -> _ar_want False -> bo dang ky tu chay khi dang nhap Windows
        except Exception:  # noqa: BLE001
            pass

    def _finish_hard_stop(self):
        """1.6.8.3 K2: goi o 'done' sau Dung han. Ghi ra dia file DA dich xong het (chua ghi); file chua xong -> 'Đã dừng',
        khong tao file. Co file can ghi -> dong ket qua o 'layout_done' (_finish_hard_stop_line)."""
        unf = set(self._unfinished_files())
        self._hard_unfinished = sorted(unf, key=natural_key)
        for f in unf:
            self._set_file_phase(f, FILE_PHASE_STOPPED)
        done_files = [f for f in (getattr(self, "_job_files", None) or []) if f in self.files and f not in unf]
        self._job_paused = False
        self._clear_resume_state()
        ready = [f for f in done_files if self._has_export_work(only=[f])]
        if ready:
            # luong ghi dung co huy RIENG (_layout_cancel) - job_stop van dat toi khi xong (khong hen gi them).
            self._job_ran = True
            self._after_job_outputs(only=ready)
            if getattr(self, "_auto_export_pending", None):
                return
        self._finish_hard_stop_line(None)

    def _finish_hard_stop_line(self, auto):
        """1.6.8.3 K2: 'Đã dừng. Đã lưu: … / Chưa xong: … (không tạo file)' - 1 dong, khong popup, khong 'Hoàn thành'."""
        saved = []
        for d0 in (auto or []):
            for x in ((getattr(self, "_delivered", None) or {}).get(d0) or [self._real_out.get(d0, d0)]):
                if x and os.path.exists(x):
                    saved.append(x)
        saved += [o for o in (getattr(self, "_job_outputs", None) or []) if o and os.path.exists(o)]
        saved = list(dict.fromkeys(saved))
        self._end_export_phase()
        unf = list(getattr(self, "_hard_unfinished", None) or [])
        # FIX-GREAL K2b: file dich xong nhung DUNG GHI giua chung (chua tao file) cung la 'Chua xong' (truoc: 'Chưa xong:
        # không có' canh 'Đã dừng ghi … — chưa tạo file' = mau thuan)
        for _cs in sorted(getattr(self, "_export_cancelled_srcs", None) or (), key=natural_key):
            if _cs not in unf:
                unf.append(_cs)
        self._export_cancelled_srcs = set()
        none = self.t("stopped_none")
        _cx = getattr(self, "_export_cancelled_name", None)
        if _cx and not saved:
            msg = self.t("stopped_export", name=_cx)
        else:
            msg = self.t("stopped_line", saved=", ".join(os.path.basename(x) for x in saved[:4]) or none,
                         unfinished=", ".join(os.path.basename(x) for x in unf[:4]) or none)
            if _cx:
                msg += " · " + self.t("stopped_export", name=_cx)
        self._export_cancelled_name = None
        try:
            self.progress_label.config(text=msg)
            self.batch_label.config(text="")
        except (tk.TclError, AttributeError):
            pass
        self.set_status(msg)
        self.log("■ " + msg)
        if saved:
            self._show_finish_bar(saved)
        self._hard_stop = False
        self._hard_unfinished = []
        self._job_paused = False
        self._clear_resume_state()
        if not (self.job_thread and self.job_thread.is_alive()):
            self.job_stop.clear()
        self._refresh_start_button()

    # ------------------------------------------------------------------ tam dung / tiep tuc (final2)
    def _install_pause_gate(self, tr=None):
        """Boc translate_paragraph/prefetch_google cua translator (moi duong
        goi dich vu cua dot dich + xuat PDF giu bo cuc deu qua 2 ham nay) bang
        cong tam dung: dang tam dung thi CHO truoc khi goi - khong 1 request
        nao di ra trong luc tam dung; doan dang goi do thi cho xong."""
        tr = tr if tr is not None else self.translator
        if tr is None or getattr(tr, "_sd_pause_gated", False):
            return
        for name in ("translate_paragraph", "prefetch_google"):
            orig = getattr(tr, name, None)
            if not callable(orig):
                continue

            def _gated(*a, _orig=orig, **k):
                self._pause_gate()
                _out = _orig(*a, **k)
                self._budget_mid_check()
                return _out

            try:
                setattr(tr, name, _gated)
            except Exception:
                return
        try:
            tr._sd_pause_gated = True
        except Exception:
            pass

    # ------------------------------------------------ hen tu dich tiep ngan sach
    def _budget_scheduler(self):
        _sched = getattr(self, "_budget_sched", None)
        if _sched is None:
            from . import volume_budget as _vb_s

            _sched = _vb_s.BudgetResumeScheduler()
            self._budget_sched = _sched
        return _sched

    def _budget_arm_auto_resume(self, dec):
        """Cham ngan sach -> hen TU dich tiep dung gio resume_at da bao.

        Luong hen chi danh thuc luong chinh qua hang doi; quyet dinh day
        (cap them phien, mo cong tam dung) lam tren luong chinh trong
        _budget_auto_fire. Bam Tiep tuc som / Tam dung tay / Dung han deu
        huy hen (token doi) nen khong cap phien hai lan.
        """
        try:
            _sched = self._budget_scheduler()
            _token = _sched.arm(dec["resume_at"], dec.get("kind"))
            self._budget_sched_token = _token

            def _waiter(_tok=_token):
                while True:
                    if getattr(self, "_budget_sched_token", None) != _tok:
                        return
                    if self.job_stop.is_set():
                        return
                    _left = _sched.seconds_left(time.time())
                    if _left is None:
                        return
                    if _left <= 0:
                        self.job_queue.put(("budget_auto_resume", _tok))
                        return
                    time.sleep(min(30.0, max(0.2, _left)))

            threading.Thread(target=_waiter, daemon=True,
                             name="budget-auto-resume").start()
        except Exception:  # noqa: BLE001 - hen loi khong hong dot, van bam tay duoc
            pass

    def _budget_cancel_auto_resume(self):
        try:
            self._budget_sched_token = self._budget_scheduler().cancel()
        except Exception:  # noqa: BLE001
            pass

    def _budget_auto_fire(self, token):
        """Luồng chính, tới giờ nghỉ ngân sách: tự dịch tiếp đúng chỗ.

        Đang xuất phần đã dịch / hộp xác minh đang mở -> hoãn 60 s rồi xét
        lại, không nuốt mất hẹn. Đợt đã dừng hoặc đã bấm Tiếp tục sớm thì
        hẹn tự hết nghĩa (scheduler.poll tự huỷ).
        """
        if getattr(self, "_budget_sched_token", None) != token:
            return
        _gate = getattr(self, "_budget_gate", None)
        _sched = self._budget_scheduler()
        _verify_open = False
        try:
            _verify_open = bool(self._verify_dialog_open())
        except Exception:  # noqa: BLE001 - dialog da huy con tham chieu
            _verify_open = False
        if getattr(self, "_partial_exporting", False) or _verify_open:
            _kind = _sched.kind
            _tok = _sched.arm(time.time() + 60.0, _kind)
            self._budget_sched_token = _tok

            def _retry(_t=_tok):
                time.sleep(60.0)
                if getattr(self, "_budget_sched_token", None) == _t:
                    self.job_queue.put(("budget_auto_resume", _t))

            threading.Thread(target=_retry, daemon=True,
                             name="budget-auto-resume-retry").start()
            return
        if not (self.job_thread and self.job_thread.is_alive()):
            # Luong dot da chet: khong nuot hen im lang (kiem toan dem
            # 16/12) - huy hen va bao ro, cong van cho bam tay.
            self._budget_cancel_auto_resume()
            try:
                self.log("⏸ " + self.t("log_budget_auto_cancelled"))
            except Exception:  # noqa: BLE001
                pass
            return
        _fire = _sched.poll(
            time.time(),
            waiting=bool(_gate is not None and _gate.waiting),
            paused=self._user_pause.is_set(),
            stopped=self.job_stop.is_set())
        self._budget_sched_token = _sched._token
        if not _fire:
            return
        _gate.auto_continue()
        self._budget_notice = None
        self._user_pause.clear()
        self._hide_pause_card()
        _done, _total = self._paused_at or (0, 0)
        _msg = self.t("status_budget_auto_resume",
                      done=_done, total=_total or "?")
        self.set_status(_msg)
        self.log("▶ " + self.t("log_budget_auto_resume",
                               done=_done, total=_total or "?"))
        self._paused_at = None
        _f = getattr(self, "_active_file", None)
        if _f in self.files and self.file_statuses.get(_f) == FILE_STATUS_PAUSED:
            self.file_statuses[_f] = FILE_STATUS_TRANSLATING
            _row = self._queue_rows.get(_f)
            if _row is not None:
                self._update_queue_row(_f, _row)
        self._update_live_row()
        self._refresh_start_button()

    def _budget_mid_check(self):
        """NB-4 (dem 14/12): cham ngan sach phien/ngay GIUA file (Office
        lon, trang PDF dai) -> dung em bang co che Tam dung san co ngay
        sau doan vua dich, khong doi ranh gioi trang / het ca file.
        Chi luong dot dich; pha ghi file + xuat phan da dich (cache-only)
        khong bi chan. Bam Tiep tuc cap them phien nhu cu."""
        try:
            if threading.current_thread() is not getattr(self, "job_thread", None):
                return
            if getattr(self, "_partial_exporting", False) or self.job_stop.is_set():
                return
            if self._user_pause.is_set():
                return
            _gate = getattr(self, "_budget_gate", None)
            if _gate is None:
                return
            _dec = _gate.check_volume()
            if _dec is None:
                return
            from . import volume_budget as _vb_m

            _when = _vb_m.clock_str(_dec["resume_at"])
            if _dec["kind"] == "day":
                _chars, _budget = _dec["day_chars"], _dec["day_budget"]
            else:
                _chars, _budget = _dec["session_chars"], _dec["session_budget"]
            _f = os.path.basename(str(getattr(self, "_active_file", "") or ""))
            self.job_queue.put(("log", "ⓘ " + self.t(
                "log_budget_pause_mid", chars=_vb_m.fmt_chars(_chars),
                budget=_vb_m.fmt_chars(_budget), f=_f or "?", when=_when)))
            self._budget_notice = self.t(
                "status_budget_pause_mid", f=_f or "?", when=_when)
            self._paused_at = getattr(self, "_job_done_total", None) or (0, 0)
            self._pause_idle_seen = False
            self._user_pause.set()
            self._budget_arm_auto_resume(_dec)
        except Exception:  # noqa: BLE001 - ngan sach khong bao gio hong dot
            pass

    def _pause_gate(self):
        """Goi tu luong nen truoc moi lan goi dich vu. Tam dung -> cho; bam
        Dung trong luc tam dung -> JobStopped (khong goi dich vu nua).
        realfix D2: da bam Dung (dot dang chay, goi tu CHINH luong dot) ->
        JobStopped truoc moi request moi: sau Dung khong doan nao duoc gui di
        nua (doan da dich nam trong bo nho dich, "Tiep tuc dich" lay lai)."""
        if (
            self.job_stop.is_set()
            and threading.current_thread() is getattr(self, "job_thread", None)
            and self._translator_should_stop()
        ):
            raise JobStopped()
        if getattr(self, "_stop_upgrades", False):
            # 1.6.8.3 K2: Dung han -> luong NANG CAP dang chay dung o doan ke tiep (khong gui them request).
            _ct = threading.current_thread()
            if _ct is getattr(self.translator, "_upgrade_thread", None) or _ct is getattr(self, "_image_upgrade_thread", None):
                try:
                    from .online_policy import OnlineWaitStopped as _OWS
                except Exception:  # noqa: BLE001
                    raise JobStopped() from None
                raise _OWS("Đã dừng hẳn - nâng cấp dừng, đoạn đã dịch giữ nguyên", blocked=["google"])
        if threading.current_thread() is not threading.main_thread():
            # P5: diem an toan GIUA 2 khoi dich -> ap toc do da hen (so luong;
            # khoi dang dich giu so luong cu). Khong doi ket qua.
            try:
                from . import perf_policy

                perf_policy.checkpoint()
            except Exception:  # noqa: BLE001
                pass
        if not self._user_pause.is_set():
            return
        if getattr(self, "_partial_exporting", False) and threading.current_thread() in (
                getattr(self, "_layout_thread", None),
                getattr(self, "_partial_thread", None)):
            return  # D1/NB-2: luong xuat phan da dich (cache_only, 0 request) khong bi cong tam dung chan
        if threading.current_thread() is threading.main_thread():
            return  # khong bao gio treo giao dien
        self.job_queue.put(("paused_idle", None))
        while self._user_pause.is_set() and not self.job_stop.is_set():
            time.sleep(0.05)
        if self.job_stop.is_set():
            raise JobStopped()

    def _pause_job(self):
        """Nut Tam dung: dot dang chay HOAC dang ghi file (1.6.8.3 K1). Bao "Đang tạm dừng…" toi khi luong dung han
        (paused_idle) roi moi "Đã tạm dừng — trang x/y. Đã lưu tiến độ." (truoc: bao 'da tam dung' ngay luc bam)."""
        if self._user_pause.is_set():
            # Dang cho ngan sach ma user bam Tam dung = giu tay: huy hen tu
            # dich tiep, chi dich lai khi user bam Tiep tuc.
            _sched = getattr(self, "_budget_sched", None)
            if _sched is not None and _sched.armed:
                self._budget_cancel_auto_resume()
                self._budget_notice = None
                self.log("⏸ " + self.t("log_budget_auto_cancelled"))
                self._show_paused_status()
                self._refresh_start_button()
                return True
            return False
        _lt = getattr(self, "_layout_thread", None)
        if not (self.job_thread and self.job_thread.is_alive()):
            if _lt is not None and _lt.is_alive():
                # K1: tam dung GIUA LUC GHI FILE - luong ghi dung o ranh gioi hinh/trang ke tiep (_export_pause_wait).
                self._user_pause.set()
                self._pause_idle_seen = False
                msg = self.t("status_pausing")
                self.set_status(msg)
                try:
                    self.progress_label.config(text=msg)
                except (tk.TclError, AttributeError):
                    pass
                self._refresh_start_button()
                return True
            return False
        self._user_pause.set()
        self._pause_idle_seen = bool(getattr(self, "_waiting_online", None))  # dang CHO Google -> khong request nao dang chay
        # OCRV: dang doc lai 1 trang -> doc xong trang do roi tat llama-server;
        # khong doc -> tat ngay (giai phong ~3,2 GB RAM trong luc tam dung).
        self._vlm_call("request_pause")
        # realfix D2: lan cho Google dang chay dung TAI CHO ngay (<= 1 s), luong
        # dich giu nguyen doan dang do; "Tiep tuc dich" gui lai DUNG doan do.
        self._translator_call("pause_online_wait")
        try:
            done = int(self.progress["value"])
            total = int(self.progress["maximum"])
        except (tk.TclError, ValueError):
            done, total = 0, 0
        self._paused_at = (done, total)
        f = self._active_file
        if f in self.files:
            self.file_statuses[f] = FILE_STATUS_PAUSED
            row = self._queue_rows.get(f)
            if row is not None:
                self._update_queue_row(f, row)
        self._show_paused_status()
        self._save_resume_state()
        self._update_live_row()  # final3: dong trang dang do -> "Tam dung"
        self.log(self.t("log_paused_saved", done=done, total=total or "?"))
        self._refresh_start_button()
        return True

    def _show_paused_status(self):
        done, total = self._paused_at or (0, 0)
        if not getattr(self, "_pause_idle_seen", True):
            # 1.6.8.3 K1: luong chua dung han (dang xong hinh/doan dang lam) -> noi THAT "Đang tạm dừng…".
            msg = self.t("status_pausing")
            try:
                self.progress_label.config(text=msg)
            except (tk.TclError, AttributeError):
                pass
            self.set_status(msg)
            return
        msg = self.t("status_paused", done=done, total=total or "?")
        _bn = getattr(self, "_budget_notice", None)
        if _bn:
            # 1.6.8.4 ngan sach khoi luong: dung em theo ngan sach -> thanh
            # trang thai noi ro ly do + gio nen dich tiep (khong chi "tam dung").
            msg = _bn
        # final2: dang tam dung -> bo "con khoang N phut" (dong ho dung) va
        # do lai toc do tu luc tiep tuc (thoi gian tam dung khong tinh).
        self._eta_state = None
        try:
            self.progress_label.config(text=msg)
            if total:
                self.batch_label.config(text=self.t("progress_pages", done=done, total=total))
        except (tk.TclError, AttributeError):
            pass
        # FIXE (user 2026-11-26 22:27): goi y NGAN - dang tam dung co the doi che
        # do dich (nut "Chế độ: …" ngay ben phai) roi bam Tiep tuc.
        # Coord 22:52: the tam dung (3 radio + Tiep tuc) hien thi chinh no la goi y
        # -> thanh trang thai chi con "Đã tạm dừng — trang x/y" (khong lap chu);
        # khong hien duoc the thi thanh trang thai mang cau goi y.
        if self._user_pause.is_set() and self._job_active():
            self._show_pause_card(done, total)
        _card = getattr(self, "_pause_card", None)
        try:
            _shown = _card is not None and _card.winfo_manager() != ""
        except tk.TclError:
            _shown = False
        self.set_status(msg if _shown else msg + " · " + self.t("pause_mode_hint"))

    def _partial_done_pages(self, src):
        """D1: trang (0-based) cua file PDF ``src`` da dich xong trong dot."""
        return sorted({int(p["page_in_file"]) for p in (getattr(self, "pages", None) or [])
                       if p.get("source") == src and isinstance(p.get("page_in_file"), int)})

    def _export_now_files(self):
        """NB-8 (dem 14/12): file de xuat phan da dich = file dot dang chay
        con trong danh sach; dot xong user doi danh sach thi theo danh
        sach hien tai (truoc day _job_files cu thang -> nut tat/xuat nham
        file dot truoc)."""
        job = list(getattr(self, "_job_files", None) or [])
        cur = list(getattr(self, "files", None) or [])
        if self._job_active():
            return [f for f in job if f in cur] or job or cur
        return cur or job

    def _export_now_available(self):
        """H1 + NB-2 (dem 14/12): nut "Xuất file đã dịch" bam duoc khi co
        bat ky phan nao da dich - trang PDF xong, file Office dang/da
        dich (doan da dich nam trong cache), anh da dich xong - bat ke
        dang o trang thai nao. Truoc day chi PDF: dot chi Office/anh nut
        tat vinh vien, dot tron im lang bo qua Office."""
        try:
            for src in self._export_now_files():
                kind = file_kind(src)
                if kind == "pdf" and self._partial_done_pages(src):
                    return True
                if kind == "office" and (
                        self._job_active()
                        or any(p.get("source") == src and p.get("office")
                               for p in (getattr(self, "pages", None) or []))
                        or self._delivered_file_for(src)):
                    return True
                if kind == "image" and (
                        self._delivered_file_for(src)
                        or any(p.get("source") == src
                               for p in (getattr(self, "pages", None) or []))):
                    return True
            st = getattr(self, "_resume_state", None) or {}
            return bool(st.get("pages"))
        except Exception:  # noqa: BLE001
            return False

    def _delivered_file_for(self, src):
        """File dich da giao cua src (Office/anh) neu con tren dia."""
        try:
            rec = (getattr(self, "_made", None) or {}).get(src) or {}
            for cand in [rec.get("office_file")] + list((rec.get("files") or {}).values()):
                if cand and os.path.exists(cand):
                    return cand
            cand = (getattr(self, "_auto_exported", None) or {}).get(src)
            if cand and os.path.exists(cand):
                return cand
            cand = (getattr(self, "_output_paths", None) or {}).get(src)
            if cand and os.path.exists(cand):
                return cand
        except Exception:  # noqa: BLE001
            pass
        return None

    def _export_now(self, only_pages=None, only_label=""):
        """H1 (user 22:20 14/12): xuat file BAT CU KHI NAO tu ban dich DA CO.
        Chi dung du lieu da dich (cache_only: 0 lan goi Google/Lens), trang
        chua dich giu goc + vang, ten file ghi khoang trang, khong ghi de
        file cuoi/goc. Dang dich -> tam dung noi bo, xuat xong tu dich tiep;
        dang ghi file do (Google chan giua pha ghi nhu toi 14/12) -> dung ghi
        do, xuat ngay, tien do dot van giu de ghi tiep sau."""
        if getattr(self, "_partial_exporting", False):
            self.set_status(self.t("status_partial_exporting"))
            return False
        if not only_pages and not self._export_now_available():
            self.set_status(self.t("status_partial_none"))
            return False
        self._export_only_pages = only_pages
        self._export_only_label = only_label
        _lt = getattr(self, "_layout_thread", None)
        if _lt is not None and _lt.is_alive():
            # Dang ghi file do: huy ghi do (file .tmp bi xoa, ban dich giu
            # nguyen trong cache/trang thai), cho luong ghi dung han roi xuat.
            self.log("ⓘ " + self.t("log_export_now_cancel_write"))
            self.set_status(self.t("status_export_now_wait"))
            _cancel = getattr(self, "_layout_cancel", None)
            if _cancel is not None:
                _cancel.set()
            self._user_pause.clear()  # luong ghi dang tam dung cung thoat duoc

            def _wait_write(_n=[0]):
                _t = getattr(self, "_layout_thread", None)
                if _t is not None and _t.is_alive() and _n[0] < 300:
                    _n[0] += 1
                    self.after(200, _wait_write)
                    return
                self._export_partial()

            self.after(200, _wait_write)
            return True
        if self._job_active() and not self._user_pause.is_set():
            # Dang dich: cache_only la co toan cuc cua translator -> phai tam
            # dung dot truoc, khong thi doan dang dich cung thanh giu goc.
            self.log("ⓘ " + self.t("log_export_now_pause"))
            self.set_status(self.t("status_export_now_wait"))
            self._export_now_resume_after = True
            self._pause_job()

            def _wait_pause(_n=[0]):
                if not getattr(self, "_pause_idle_seen", False) and _n[0] < 300:
                    _n[0] += 1
                    self.after(200, _wait_pause)
                    return
                self._export_partial()

            self.after(200, _wait_pause)
            return True
        return self._export_partial()

    @staticmethod
    def _spec_display_dsts(dst, spec):
        """Ten file THAY cho user: chi Word thi PDF trung gian (cache_pdf) khong
        duoc bao nhu file cuoi (gate 15/12: log/tien do/hop xong noi PDF trong
        khi file giao la Word)."""
        planned = [p for p in ((spec or {}).get("planned") or []) if p]
        if (spec or {}).get("cache_pdf") and planned:
            return planned
        return [dst] + planned

    def _export_partial(self):
        """D1 (1.6.8.4): xuat phan DA DICH khi tam dung / Google chan.
        Ten file ghi ro khoang trang, khong ghi de file cuoi; chi dung ban
        dich da co (cache_only - khong goi Google), trang chua dich giu
        nguyen ban goc trong file (nhu dich theo khoang)."""
        from . import page_range as PR
        from . import save_open

        if getattr(self, "_partial_exporting", False):
            self.set_status(self.t("status_partial_exporting"))
            return False
        _lt = getattr(self, "_layout_thread", None)
        if _lt is not None and _lt.is_alive():
            self.set_status(self.t("status_partial_exporting"))
            return False
        targets = []
        partial = {}
        display_targets = {}
        office_jobs = []  # NB-2: (src, dst, file_da_giao|None)
        for src in self._export_now_files():
            _kind = file_kind(src)
            if _kind == "office":
                # NB-2: Office da giao -> chep ban da giao; dang dich do
                # -> ghi tu cache (doan chua dich giu goc + vang). Ten
                # "-da-dich", khong ghi de file cuoi/goc.
                from .office_pdf import legacy_target_ext

                dst, _n = self._plan_output(src, ext=legacy_target_ext(src))
                if dst is None:
                    continue
                save_open.release(dst)
                stem, ext = os.path.splitext(dst)
                dst = save_open.unique_path(f"{stem}-da-dich{ext}")
                office_jobs.append((src, dst, self._delivered_file_for(src)))
                continue
            if _kind == "image":
                _deliv = self._delivered_file_for(src)
                if not _deliv:
                    # Anh chua ghi xong: noi that + nho de TU xuat khi anh
                    # ghi xong (1.6.8.6, truoc day user phai tu bam lai).
                    self.log("ⓘ " + self.t("log_export_now_image_wait",
                                            f=os.path.basename(src)))
                    self.set_status(self.t("log_export_now_image_wait",
                                           f=os.path.basename(src)))
                    _pend = getattr(self, "_export_now_pending_images", None)
                    if _pend is None:
                        _pend = self._export_now_pending_images = set()
                    _pend.add(src)
                    continue
                dst, _n = self._plan_output(src, ext=os.path.splitext(_deliv)[1])
                if dst is None:
                    continue
                save_open.release(dst)
                stem, ext = os.path.splitext(dst)
                dst = save_open.unique_path(f"{stem}-da-dich{ext}")
                office_jobs.append((src, dst, _deliv))
                continue
            if _kind != "pdf":
                continue
            done = self._partial_done_pages(src)
            _only = (getattr(self, "_export_only_pages", None) or {}).get(src)
            if _only is not None:
                # R2-2 xuat rieng chuong: dung ban dich da co cho trang
                # chuong, trang chua dich giu goc + vang (cache-only).
                done = sorted(_only)
            if not done:
                continue
            spec_str = PR.to_spec(set(done))
            want = wanted_formats(self.settings, "pdf")
            dst, _n = self._plan_output(src, ext=".pdf")
            if dst is None:
                continue
            save_open.release(dst)
            stem, ext = os.path.splitext(dst)
            _lbl = getattr(self, "_export_only_label", "") or f"trang{spec_str}"
            dst = save_open.unique_path(f"{stem}-{_lbl}{ext}")
            spec = {"kind": "pdf", "want": set(want), "planned": [], "partial": True}
            if "pdf" not in want:
                spec["cache_pdf"] = True
            for fmt, wext in (("word", ".docx"), ("word_bi", ".song-ngu.docx")):
                if fmt in want:
                    wd, _n2 = self._plan_output(src, ext=wext)
                    if wd is None:
                        continue
                    save_open.release(wd)
                    wstem, wext2 = os.path.splitext(wd)
                    wd = save_open.unique_path(f"{wstem}-trang{spec_str}{wext2}")
                    spec[fmt + "_dst"] = wd
                    spec["planned"].append(wd)
            if getattr(self, "_target_spec", None) is None:
                self._target_spec = {}
            self._target_spec[dst] = spec
            partial[src] = spec_str
            display_targets[src] = self._spec_display_dsts(dst, spec)
            targets.append((src, dst))
        if not targets and not office_jobs:
            self.set_status(self.t("status_partial_none"))
            return False
        self._partial_export = partial
        self._partial_exporting = True
        # P1: nho file phan da dich de mo trinh sua tren dung file do.
        if getattr(self, "_partial_out", None) is None:
            self._partial_out = {}
        for _src, _dst in targets:
            self._partial_out[_src] = _dst
        for _src, _dst, _deliv in office_jobs:
            self._partial_out[_src] = _dst
        for src, dst in targets:
            for _shown in display_targets.get(src) or [dst]:
                self.log(self.t("log_partial_start", f=os.path.basename(_shown), r=partial[src]))
            try:
                _tot = pdf_page_count(src)
                _done_n = len(self._partial_done_pages(src))
                self.log("ⓘ " + self.t("log_export_now_counts", done=_done_n,
                                        total=_tot, kept=max(0, _tot - _done_n)))
            except Exception:  # noqa: BLE001
                pass
        _first = ((display_targets.get(targets[0][0]) or [targets[0][1]])[0]
                  if targets else office_jobs[0][1])
        self.set_status(self.t("status_partial_start", f=os.path.basename(_first)))
        if office_jobs:
            _opts = self._current_options()
            _th = threading.Thread(
                target=self._partial_office_run,
                args=(office_jobs, targets, _opts), daemon=True)
            self._partial_thread = _th
            _th.start()
        else:
            self._run_layout_export(targets, manual=False)
        return True

    def _partial_office_run(self, office_jobs, pdf_targets, opts):
        """NB-2: ghi file Office/anh da dich o luong nen, cache-only
        (0 lan goi Google/Lens), roi moi ghi PDF (neu co) o luong giao
        dien. Loi 1 file khong hong cac file con lai."""
        import shutil

        for src, dst, delivered in office_jobs:
            kept = 0
            try:
                if delivered and os.path.exists(delivered):
                    shutil.copyfile(delivered, dst)
                else:
                    from .office import translate_office

                    _o = dict(opts, picture_text_redraw=False, _cache_only=True)
                    _co = getattr(self.translator, "cache_only", None)
                    _reuse = getattr(self.translator, "reuse_flagged", None)
                    if _co is not None and _reuse is not None:
                        # Lane A 15/12: doan gan co da luu cung duoc dung lai
                        # (truoc day thieu reuse -> giu goc oan khi xuat Office).
                        with _co(), _reuse():
                            rep = translate_office(src, dst, self.translator, _o)
                    elif _co is not None:
                        with _co():
                            rep = translate_office(src, dst, self.translator, _o)
                    else:
                        rep = translate_office(src, dst, self.translator, _o)
                    # 1.6.9.2: xuat mot phan PowerPoint cung kiem
                    # tran khung (0 Google/Lens, chi sua file da ghi).
                    rep = self._office_1692_finish(src, dst, rep)
                    kept = int(rep.get("failed_blocks") or 0)
                self.job_queue.put(("log", "ⓘ " + self.t(
                    "log_export_now_office", f=os.path.basename(dst), kept=kept)))
            except Exception as e:  # noqa: BLE001
                self.job_queue.put(("log", "⚠ " + _safe_err(e)))
        self.job_queue.put(("partial_office_done", pdf_targets))

    def _finish_partial_export(self):
        """Ket thuc xuat phan da dich khi khong co pha ghi PDF (NB-2)."""
        self._partial_exporting = False
        self._partial_export = {}
        self._partial_thread = None
        self.log(self.t("log_partial_done"))
        if getattr(self, "_export_now_resume_after", False):
            self._export_now_resume_after = False
            self.job_queue.put(("export_now_resume", None))
        self._refresh_start_button()

    def _resume_job(self):
        """Nut Tiep tuc dich: (1) dot dang tam dung -> mo cong, luong dich
        chay tiep DUNG cho cu (khong dich lai, khong bo trang); (2) khong co
        dot chay nhung co dot do dang (Dung / tam dung roi tat app) -> chay
        lai, trang da xong lay lai tu trang thai da luu, doan da dich lay tu
        bo nho dich (TM) -> khong goi lai dich vu cho phan da xong."""
        if getattr(self, "_partial_exporting", False):
            self.set_status(self.t("status_partial_exporting"))
            return False
        running = bool(self.job_thread and self.job_thread.is_alive())
        _lt = getattr(self, "_layout_thread", None)
        if not running and _lt is not None and _lt.is_alive() and self._user_pause.is_set():
            # 1.6.8.3 K1: dang tam dung GHI FILE -> ghi tiep DUNG cho (khong bat dau lai dot dich).
            self._user_pause.clear()
            self._pause_idle_seen = True
            msg = self.t("status_layout")
            self.set_status(msg)
            try:
                self.progress_label.config(text=msg)
            except (tk.TclError, AttributeError):
                pass
            self._refresh_start_button()
            return True
        if running:
            if not self._user_pause.is_set():
                # FIXC (G3c NEW-MINOR-1): dot dang chay, khong tam dung, nhung bo
                # doc lai bi ngat mach / thieu RAM -> "Tiep tuc" chi bat lai Kỹ
                # nhat (clear_pause), dot van chay binh thuong (khong dich lai,
                # khong doi trang thai tam dung).
                try:
                    _ov = _mod_if_loaded("ocr_vlm")
                    _dis = getattr(getattr(_ov, "MANAGER", None), "disabled", None) if _ov is not None else None
                except Exception:  # noqa: BLE001
                    _dis = None
                if _dis in ("circuit", "ram"):
                    self._vlm_call("clear_pause")
                    self.log(self.t("log_vlm_resumed"))
                    self._refresh_start_button()
                    return True
                return False
            # RANGE: dang Tam dung ma user sua o "Trang:" -> kiem truoc; sai thi bao
            # va VAN tam dung; dung thi phan con lai dich theo khoang moi (trang da
            # dich giu nguyen trong ban dich).
            _rv = self._range_validate(list(getattr(self, "_job_files", None) or self.files))
            if _rv is None:
                return False
            _new = _rv[0]
            _old = getattr(self, "_job_range_spec", "") or ""
            if _new != _old:
                from . import page_range as _PR

                self._job_range_spec = _new
                if isinstance(getattr(self, "_job_opts", None), dict):
                    self._job_opts["page_range"] = _new
                if _new:
                    self._job_ranged = True
                _all = self.t("range_all")
                self.log(self.t("log_range_changed", old=_PR.display(_PR.parse(_old)) if _old else _all,
                                new=_PR.display(_PR.parse(_new)) if _new else _all))
                self._range_set_box(_new)
            done, total = self._paused_at or (0, 0)
            # 1.6.8.4 ngan sach: bam Tiep tuc qua diem dung ngan sach ->
            # cap them mot phien nua, khong bao gio khoa cung user.
            # Bam som thi huy hen tu dich tiep, khong cap phien hai lan.
            self._budget_cancel_auto_resume()
            try:
                _gate = getattr(self, "_budget_gate", None)
                if _gate is not None and _gate.user_continue():
                    _ov = getattr(_gate, "last_override", None)
                    if _ov:  # 1.6.8.6 B: vuot tran ngay phai noi ro so lieu
                        from . import volume_budget as _vb_ov

                        self.log("⚠ " + self.t(
                            "log_budget_day_override",
                            chars=_vb_ov.fmt_chars(_ov["day_chars"]),
                            budget=_vb_ov.fmt_chars(_ov["day_budget"]),
                            until=_vb_ov.fmt_chars(_ov["until_chars"])))
            except Exception:  # noqa: BLE001
                pass
            self._budget_notice = None
            self._user_pause.clear()
            self._hide_pause_card()  # FIXE
            self._vlm_call("clear_pause")  # OCRV: Tiep tuc -> bo doc lai duoc mo lai khi can
            self._translator_call("resume_online_wait")  # realfix D2: gui lai DUNG doan dang do
            f = self._active_file
            if f in self.files and self.file_statuses.get(f) == FILE_STATUS_PAUSED:
                self.file_statuses[f] = FILE_STATUS_TRANSLATING
                row = self._queue_rows.get(f)
                if row is not None:
                    self._update_queue_row(f, row)
            self.set_status(self.t("status_resumed", done=done, total=total or "?"))
            self.log(self.t("log_resumed", done=done, total=total or "?"))
            self._paused_at = None
            self._update_live_row()  # final3: dong trang dang do -> "Dang dich"
            self._refresh_start_button()
            return True
        if not self._can_resume():
            return False
        st = self._resume_state
        if not st and self._job_paused:
            st = self._snapshot_state()
        self._start_job(from_state=st)
        return True


    # ------------------------------------------------------------------ (D) tu dich tiep sau khoi dong lai
    # app/auto_resume.py: dang ky HKCU\...\Run (--resume) khi con dot DANG CHAY;
    # lan dang nhap sau: mo thu nho, dem nguoc 60 s (Huy duoc), dich tiep dung cho.
    _AR_CHECKPOINT_MIN_S = 10.0

    def _ar_flag(self):
        """True = dot dang chay that (khong Tam dung/Dung) hoac dang hen dich lai do
        loi Google / dang dem nguoc -> neu mat dien bay gio thi lan sau tu dich tiep."""
        try:
            th = self.job_thread
            running = bool(th and th.is_alive()) and not self.job_stop.is_set() and not self._user_pause.is_set()
            pending = (getattr(self, "_auto_resume_after_id", None) is not None
                       and getattr(self, "_auto_resume_action", None) == "job")
            counting = getattr(self, "_ar_count_id", None) is not None
            return bool(running or pending or counting)
        except Exception:  # noqa: BLE001
            return False

    def _ar_boot_fields(self):
        b = getattr(self, "_ar_boot_info", None) or {}
        return {k: b[k] for k in ("ar_boots", "ar_boot_done") if k in b}

    def _ar_want(self):
        """None = khong dung toi dang ky (cai dat chua doc duoc / chua san sang)."""
        if not getattr(self, "_ar_ready", False):
            return None
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            return None  # khong biet lua chon cua user -> giu nguyen nhu dang co
        if not self.settings.get("auto_resume_reboot", True):
            return False
        if getattr(self, "_ar_session_end", False):
            return True
        return self._ar_flag()

    def _ar_sync(self):
        """Dang ky / go HKCU Run theo trang thai THAT (chi goi registry khi doi)."""
        try:
            want = self._ar_want()
            if want is None or want == getattr(self, "_ar_reg", None):
                return
            from . import auto_resume as _ar

            self._ar_reg = want
            if want:
                ok = _ar.register()
                if not ok and _ar.available() and not getattr(self, "_ar_warned", False):
                    self._ar_warned = True
                    self.log("ⓘ " + self.t("ar_reg_failed"))
            else:
                _ar.unregister()
                _ar.mark_state(config.BASE_DIR, False)
        except Exception:  # noqa: BLE001 - khong bao gio vo vong lap giao dien
            pass

    def _ar_checkpoint(self, force=False):
        """Ghi paused_job.json DINH KY khi dot dang chay (khong doi self._resume_state
        -> nut Tiep tuc khong doi trong phien). Mat dien giua trang -> lan sau tiep
        tu trang xong cuoi (doan da dich lay tu bo nho dich)."""
        try:
            if not self.settings.get("auto_resume_reboot", True):
                return False
            if not self._ar_flag():
                return False
            now = time.monotonic()
            last = getattr(self, "_ar_ck_last", None)
            gap = max(self._AR_CHECKPOINT_MIN_S, 20.0 * getattr(self, "_ar_ck_cost", 0.0))
            try:
                _key = (id(self.job_thread), int(self.progress["value"]))
            except (tk.TclError, ValueError):
                _key = None
            # Moi trang XONG (so trang doi) -> ghi ngay; ngoai ra toi da 1 lan / gap giay.
            if not force and _key == getattr(self, "_ar_ck_key", None) and last is not None and now - last < gap:
                return False
            self._ar_ck_key = _key
            from . import auto_resume as _ar

            t0 = time.monotonic()
            ok = _ar.write_state(config.BASE_DIR, self._snapshot_state())
            self._ar_ck_cost = time.monotonic() - t0
            self._ar_ck_last = now
            return ok
        except Exception:  # noqa: BLE001
            return False

    def _ar_session_ending(self):
        """Windows sap tat may / khoi dong lai: luu tien do (co tu dich tiep) + giu dang ky."""
        try:
            running = bool(self.job_thread and self.job_thread.is_alive()) and not self.job_stop.is_set()
            if not running or self._user_pause.is_set() or not self.settings.get("auto_resume_reboot", True):
                return
            self._ar_session_end = True
            from . import auto_resume as _ar

            _ar.write_state(config.BASE_DIR, self._snapshot_state())
            if getattr(self, "_ar_ready", False) and not (
                    getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable")):
                self._ar_reg = _ar.register() or None
        except Exception:  # noqa: BLE001
            pass

    def _build_ar_card(self, parent):
        """The dem nguoc (cung cho voi the tam dung, chi 1 hang): cau + 2 nut."""
        card = ttk.Frame(parent)
        self._ar_card_msg = _UserLabel(card, text="", style="Heading.TLabel", justify="left")
        self._ar_card_msg.pack(side="left", fill="x", expand=True, padx=(2, 8))
        self.btn_ar_cancel = ttk.Button(card, text=self.t("btn_ar_cancel"), command=self._ar_cancel)
        self.btn_ar_cancel.pack(side="right", padx=2)
        self.btn_ar_now = ttk.Button(card, text=self.t("btn_ar_now"), command=self._ar_fire,
                                     style="Resume.TButton", padding=(10, 1))
        self.btn_ar_now.pack(side="right", padx=2)
        card.bind("<Configure>", lambda _e: card.winfo_width() > 100 and self._ar_card_msg.configure(
            wraplength=max(160, card.winfo_width() - self.btn_ar_now.winfo_reqwidth()
                           - self.btn_ar_cancel.winfo_reqwidth() - 30)), add="+")
        return card

    def _build_packwait_card(self, parent):
        """FIXI-P (G3h H-2): the 'cho tai bo dich offline' (an mac dinh) - trang
        dich o che do (3) con doan chua dich vi THIEU bo offline: KHONG hen gio
        tu dich tiep (khong co duong nao dich duoc, Google bi cam), noi that +
        nut Tai bo dich offline (mo Cai dat > Dich offline). Tai xong -> tu dich
        tiep (chi offline). Cung cho voi the N3/tam dung (thay dong tien do)."""
        card = ttk.Frame(parent)
        self._packwait_msg = _UserLabel(card, text="", style="Warn.TLabel", justify="left")
        self._packwait_msg.pack(side="left", fill="x", expand=True, padx=(4, 8))
        self.btn_packwait_get = ttk.Button(card, text=self.t("btn_lookup_get_offline"),
                                           command=self._goto_offline_settings, style="Resume.TButton",
                                           padding=(10, 1))
        self.btn_packwait_get.pack(side="right", padx=2)
        card.bind("<Configure>", lambda _e: card.winfo_width() > 100 and self._packwait_msg.configure(
            wraplength=max(160, card.winfo_width() - self.btn_packwait_get.winfo_reqwidth() - 30)), add="+")
        return card

    def _offline_bound_page(self, p):
        """Trang chi duoc dich OFFLINE: FIXM - CHI khi DANG o che do (3) (doi sang
        (1)/(2) -> trang chua dich / that bai dich online binh thuong)."""
        return _translate_mode_of(self) == "offline_only"

    def _packwait_what(self, missing):
        try:
            if isinstance(missing, list) and missing:
                return ", ".join(dict.fromkeys(self._ms_name(it, short=True) for it in missing))
        except Exception:  # noqa: BLE001
            pass
        try:
            _s = code_of(self.src_combo.get())
            if _s == "auto":
                _s = self._job_src_guess()  # FIXJ-P (M-1): khong bao gio hien "auto→vi"
            if _s == "auto" or not (isinstance(_s, str) and _LANG_CODE_RE.match(_s)):
                return code_of(self.dst_combo.get())
            return f"{_s}→{code_of(self.dst_combo.get())}"
        except Exception:  # noqa: BLE001
            return ""

    def _packwait_check(self, trust_flags=True):
        """Cuoi dot con trang loi: trang loi chi dich offline duoc + THIEU bo
        offline -> hien the cho tai bo. Tra True khi MOI trang loi deu nhu vay
        (nguoi goi KHONG hen 'Se tu dich tiep luc ...' - khong co duong nao dich
        duoc); False khi khong ap dung / con trang khac dich duoc (van hen)."""
        # FIXI-P2: + trang Office con doan giu goc (failed_paras) - file Office khong
        # dat translate_error khi chi 1 phan doan loi.
        failed = [p for p in self.pages if p.get("translate_error")
                  or (p.get("office") and int(p.get("failed_paras") or 0) > 0)]
        bound = [p for p in failed if self._offline_bound_page(p)]
        if not bound:
            return False
        try:
            missing = self._ms_missing_for_job()
        except Exception:  # noqa: BLE001
            missing = None
        # FIXK-P (G3j F11): MO LAI app (trust_flags=False, tu _packwait_restore) -> chi tin
        # bo offline THAT hien co (model_store): biet chac da du bo (missing == []) ->
        # KHONG hien the cho du trang luu co co offline_missing CU (bo da tai sau do) -
        # nut Tiep tuc dich offline. Khong kiem duoc (None) moi dua vao co da luu.
        # Cuoi dot DANG CHAY (trust_flags=True): co offline_missing vua xay ra trong dot
        # (engine bao thieu bo) van tinh nhu cu.
        if not trust_flags and missing == []:
            return False
        _flags = any(p.get("offline_missing") for p in bound) and (trust_flags or missing is None)
        if not (missing or _flags):
            return False
        what = self._packwait_what(missing)
        n = len(bound)
        self._packwait_active = True
        self._packwait_n = n
        self.after_idle(self._refresh_run_buttons)
        try:
            self._packwait_msg.configure(text=self.t("packwait_card_msg", what=what, n=n))
            card = self._packwait_card
            if not card.winfo_manager():
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and _pr.winfo_manager():
                    _pr.pack_forget()
                card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass
        if len(bound) == len(failed):
            self.log("⚠ " + self.t("log_wait_offline_pack", what=what, n=n))
            self.set_status(self.t("status_wait_offline_pack", what=what, n=n))
            return True
        self.log("⚠ " + self.t("log_packwait_partial", what=what, n=n))
        return False

    def _hide_packwait_card(self):
        self._packwait_active = False
        try:
            self.after_idle(self._refresh_run_buttons)
        except (tk.TclError, AttributeError):
            pass
        card = getattr(self, "_packwait_card", None)
        try:
            if card is not None and card.winfo_manager():
                card.pack_forget()
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and not _pr.winfo_manager():
                    _pr.pack(fill="x", padx=8, pady=(0, 1), before=self._run_row2)
        except tk.TclError:
            pass

    def _review_packwait(self):
        """FIXJ-P3: sau Ap dung / Chay lai OCR trong o soat (ngoai dot dich): con trang
        (che do (3)) giu chu vi THIEU bo offline -> hien the "cần tải bộ dịch offline" + nut
        Tai (cung the FIXI-P H-2; tai xong tu dich tiep, chi offline). Tra True khi the hien."""
        try:
            if self.job_thread and self.job_thread.is_alive():
                return False
            idx = {i for i, p in enumerate(self.pages) if p.get("offline_missing") and self._offline_bound_page(p)}
            if not idx:
                return False
            shown = bool(self._packwait_check())
            if shown:
                # tai xong bo -> dich lai DUNG cac trang nay (giu chu user da sua), chi offline
                self._packwait_review_idx = set(getattr(self, "_packwait_review_idx", None) or ()) | idx
            return shown
        except Exception:  # noqa: BLE001
            return False

    def _packwait_on_pack_ready(self):
        """Vua tai xong 1 bo offline: dang cho bo + cap cua dot da du -> tu dich
        tiep (che do (3): chi offline). Con thieu -> giu the."""
        if not getattr(self, "_packwait_active", False):
            return False
        try:
            missing = self._ms_missing_for_job()
        except Exception:  # noqa: BLE001
            missing = None
        # FIXJ-P (M-1): "unroutable" (kho khong biet cap nay) khong phai "con thieu bo"
        # -> thu dich tiep (che do (3): chi offline - vo hai); lai thieu -> the hien lai.
        if missing and missing != "unroutable":
            return False
        self._hide_packwait_card()
        self.log("✓ " + self.t("log_packwait_resume"))
        # FIXJ-P3: the hien tu o soat (Ap dung / Chay lai OCR, ngoai dot dich, khong co tien
        # do dang do) -> dich lai DUNG cac trang do tu chu user da sua (theo che do hien tai;
        # (3): chi offline/TM). Truoc day _start_job(resume=True) doc lai file goc -> mat chu da sua.
        _rv = sorted(getattr(self, "_packwait_review_idx", None) or ())
        self._packwait_review_idx = set()
        _busy = bool(self.job_thread and self.job_thread.is_alive())
        _has_state = False
        try:
            _has_state = os.path.exists(self._resume_state_path())
        except Exception:  # noqa: BLE001
            _has_state = True
        if _rv and not _busy and not _has_state:
            self._review_retry_offline(_rv)
            return True
        if self.files and not _busy:
            self._start_job(resume=True)
        return True

    def _review_retry_offline(self, idxs):
        """FIXJ-P3: dich lai (luong nen) cac trang o soat con giu chu vi thieu bo offline."""
        opts = self._current_options()  # doc combo Tk tren LUONG GIAO DIEN

        def _run():
            for idx in idxs:
                try:
                    if not (0 <= idx < len(self.pages)) or not self._offline_bound_page(self.pages[idx]):
                        continue
                    self._translate_page(idx, opts=opts)
                    self.job_queue.put(("log", self.t("log_retrans_done", n=idx + 1)))
                    self.job_queue.put(("page", None))
                except Exception as e:  # noqa: BLE001
                    self.job_queue.put(("log", self.t("log_retrans_error", n=idx + 1, e=_safe_err(e))))
                self.job_queue.put(("reapply_done", idx))

        threading.Thread(target=_run, daemon=True, name="sachdich-review-offline").start()

    def _ar_show_card(self):
        card = getattr(self, "_ar_card", None)
        if card is None:
            return
        try:
            self._hide_pause_card()
            _pr = getattr(self, "_progress_row", None)
            if _pr is not None and _pr.winfo_manager():
                _pr.pack_forget()
            if not card.winfo_manager():
                card.pack(fill="x", padx=6, pady=(0, 2), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass

    def _ar_hide_card(self):
        card = getattr(self, "_ar_card", None)
        try:
            if card is not None and card.winfo_manager():
                card.pack_forget()
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and not _pr.winfo_manager():
                    _pr.pack(fill="x", padx=8, pady=(0, 1), before=self._run_row2)
        except (tk.TclError, AttributeError):
            pass

    def _ar_title(self, left=None):
        try:
            base = getattr(self, "_ar_base_title", None)
            if base is None:
                base = self._ar_base_title = self.title()
            self.title(base if left is None else self.t("ar_title", n=left))
        except tk.TclError:
            pass

    def _ar_boot(self, plan):
        """Lan mo --resume (main): -> "exit" (khong co gi, dong im) | "countdown" | "show"."""
        from . import auto_resume as _ar

        plan = dict(plan or {})
        self._ar_boot_info = {"ar_boots": int(plan.get("boots") or 0)}
        st = getattr(self, "_resume_state", None) or {}
        if "ar_boot_done" in st:
            self._ar_boot_info["ar_boot_done"] = st.get("ar_boot_done")
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            # khong biet che do dich user chon -> KHONG tu dich (ke ca offline), giu dang ky
            self._ar_notice(self.t("ar_locked"))
            return "show"
        if not self.settings.get("auto_resume_reboot", True) or plan.get("kind") == "exit":
            _ar.unregister()
            _ar.mark_state(config.BASE_DIR, False)
            return "exit"
        kind = plan.get("kind")
        if kind == "countdown" and not st:
            kind = "missing"  # tep nguon mat sau preflight / doc lai hong
        if kind != "countdown":
            _ar.unregister()
            _ar.mark_state(config.BASE_DIR, False)
            names = ", ".join(os.path.basename(f) for f in plan.get("missing") or []) or "?"
            msg = {"corrupt": self.t("ar_corrupt"), "loop": self.t("ar_loop", n=plan.get("boots") or 0)}.get(
                kind, self.t("ar_missing", names=names))
            self._ar_notice(msg)
            return "show"
        if plan.get("missing"):
            names = ", ".join(os.path.basename(f) for f in plan["missing"])
            self.log("⚠ " + self.t("ar_missing_some", names=names))
        try:
            self.iconify()  # mo thu nho: khong chen ngang user vua dang nhap
        except tk.TclError:
            pass
        self._ar_start_countdown()
        return "countdown"

    def _ar_notice(self, msg):
        """Bao ro (khong im lang): nhat ky + thanh trang thai, cua so mo binh thuong."""
        try:
            self.log("⚠ " + msg)
            self.set_status(msg)
        except Exception:  # noqa: BLE001
            pass

    def _ar_start_countdown(self, seconds=None):
        from . import auto_resume as _ar

        self._ar_stop_countdown()
        self._ar_left = int(_ar.COUNTDOWN_S if seconds is None else seconds)
        self._ar_show_card()
        self._ar_render()
        self._ar_count_id = self.after(1000, self._ar_count_tick)
        try:
            self.log(self.t("ar_log_countdown", n=self._ar_left))
        except Exception:  # noqa: BLE001
            pass

    def _ar_render(self):
        try:
            self._ar_card_msg.configure(text=self.t("ar_countdown", n=self._ar_left))
            self.set_status(self.t("ar_countdown", n=self._ar_left))
        except (tk.TclError, AttributeError):
            pass
        self._ar_title(self._ar_left)

    def _ar_count_tick(self):
        self._ar_count_id = None
        self._ar_left = int(getattr(self, "_ar_left", 0)) - 1
        if self._ar_left <= 0:
            self._ar_fire()
            return
        self._ar_render()
        self._ar_count_id = self.after(1000, self._ar_count_tick)

    def _ar_stop_countdown(self):
        aid = getattr(self, "_ar_count_id", None)
        self._ar_count_id = None
        if aid is not None:
            try:
                self.after_cancel(aid)
            except Exception:  # noqa: BLE001
                pass
        if getattr(self, "_ar_base_title", None) is not None:
            self._ar_title(None)
        self._ar_hide_card()

    def _ar_cancel(self):
        """User bam Huy: khong tu dich nua, tien do VAN GIU (Tiep tuc dich bang tay)."""
        from . import auto_resume as _ar

        was = getattr(self, "_ar_count_id", None) is not None
        self._ar_stop_countdown()
        _ar.mark_state(config.BASE_DIR, False)
        if isinstance(getattr(self, "_resume_state", None), dict):
            self._resume_state["auto_resume"] = False
        if getattr(self, "_ar_ready", False):
            _ar.unregister()
            self._ar_reg = False
        if was:
            self._show_pause_card()
            msg = self.t("ar_cancelled")
            self.log(msg)
            self.set_status(msg)

    def _ar_fire(self):
        """Het dem nguoc / bam Dich tiep ngay: kiem lai roi Tiep tuc DUNG CHO."""
        self._ar_stop_countdown()
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            self._ar_notice(self.t("ar_locked"))
            return False
        if self.job_thread and self.job_thread.is_alive():
            return False  # user da bat dot khac
        st = getattr(self, "_resume_state", None) or {}
        try:
            active = st.get("active") or (st.get("files") or ["?"])[0]
            self.log(self.t("ar_started", name=os.path.basename(str(active)), done=int(st.get("done") or 0),
                            total=int(st.get("total") or 0) or "?"))
        except Exception:  # noqa: BLE001
            pass
        # FIXF-P (G3e-M5): dot tu dich tiep (khong ai ngoi may) -> PDF can mat
        # khau KHONG hoi (khong ai tra loi), bo rieng file do + bao cuoi dot.
        self._ar_unattended = True
        self._auto_start = True  # 1.6.8.2 §11: hop o duong bat dau dot -> bao khong chan
        try:
            ok = bool(self._resume_job())
        finally:
            self._auto_start = False
        if not ok:
            self._ar_unattended = False
            self._show_pause_card()
        return ok

    # -- luu / doc dot tam dung -----------------------------------------
    @staticmethod
    def _resume_state_path():
        return os.path.join(config.BASE_DIR, "paused_job.json")

    def _snapshot_state(self, phase=None):
        try:
            done = int(self.progress["value"])
            total = int(self.progress["maximum"])
        except (tk.TclError, ValueError):
            done, total = 0, 0
        opts = getattr(self, "_job_opts", None) or self._current_options()
        return {
            "version": 1,
            "files": list(getattr(self, "_job_files", None) or self.files),
            "opts": {k: v for k, v in opts.items() if isinstance(v, (str, int, float, bool, list, dict))
                     or v is None},
            "pages": [dict(p) for p in list(self.pages)],
            "done": done,
            "total": total,
            "active": self._active_file,
            "ts": time.time(),
            # D3: ly do dung (blocked/verification/network) de mo lai app
            # tom tat dung su that; khong co -> user tam dung.
            "wait_reason": (getattr(self, "_waiting_online", None) or (None, None))[0],
            # AUDIT 1.6.8.4: "export" = da dich xong, dang ghi file -> mo lai
            # app noi dung su that va chi ghi lai, khong dich lai.
            "phase": phase,
            # (D) tu dich tiep: True = dot bi NGAT khi dang chay (khong phai user
            # Tam dung/Dung) -> lan dang nhap sau duoc tu dich tiep.
            "auto_resume": self._ar_flag(),
            # 1.6.8.6: ngan sach phien/ngay + quyen vuot tran co gioi han di
            # cung dot dang do -> mo lai app khong cap phien moi am tham.
            "budget": (self._budget_gate.snapshot()
                       if getattr(self, "_budget_gate", None) is not None
                       and hasattr(self._budget_gate, "snapshot") else None),
            **self._ar_boot_fields(),
        }

    def _save_resume_state(self, phase=None):
        """Ghi dot dang do ra dia (tat app / mat dien van dich tiep duoc).
        Ghi file tam roi doi ten (khong bao gio de file hong nua chung)."""
        st = self._snapshot_state(phase=phase)
        self._resume_state = st
        path = self._resume_state_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(st, fh, ensure_ascii=False, default=str)
            os.replace(tmp, path)
        except Exception as e:  # noqa: BLE001 - luu loi khong duoc vo dot dich
            try:
                self.log(self.t("log_error", e=_safe_err(e)))
            except Exception:
                pass
        try:
            from . import job_plan1688 as _jp_r
            for _f in st.get("files") or []:
                if file_kind(_f) == "pdf":
                    _jp_r.register_partial(
                        config.BASE_DIR, _f, self._done_pages_for(_f),
                        pdf_page_count(_f) or 0, phase=phase or "translate")
        except Exception:  # noqa: BLE001
            pass
        return st

    def _clear_resume_state(self):
        self._resume_state = None
        try:
            os.remove(self._resume_state_path())
        except OSError:
            pass

    def _load_resume_state(self):
        """Mo app: con dot tam dung tu lan truoc -> dua file vao hang doi,
        bat nut 'Tiep tuc dich' + bao ro tren thanh trang thai."""
        path = self._resume_state_path()
        try:
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            return None
        # FIXK-P (G3j F9/F10): du lieu tam dung HONG (sai kieu: pages la chuoi, phan tu
        # la, files la chuoi, lang rac...) -> lam sach, bao ro 1 lan; phan hong bo qua
        # (trang do dich lai tu dau), khong crash nut Tiep tuc, khong hien nhan rac.
        st, _bad = App._sanitize_resume_state(st)
        if st is None:
            self._resume_corrupt_notice(path, rename=True)
            return None
        if _bad:
            self._resume_corrupt_notice(path)
        files = [f for f in st.get("files", []) if isinstance(f, str) and os.path.isfile(f)]
        if not files:
            self._clear_resume_state()
            return None
        st["files"] = files
        self._resume_state = st
        new = [f for f in files if f not in self.files]
        if new:
            try:
                self.add_paths(new)
            except Exception:
                self.files.extend(new)
        for f in files:
            if self.file_statuses.get(f) in (None, FILE_STATUS_PENDING):
                self.file_statuses[f] = FILE_STATUS_PAUSED
        done, total = int(st.get("done") or 0), int(st.get("total") or 0)
        active = st.get("active") if st.get("active") in files else files[0]
        # RANGE: o "Trang:" hien khoang cua dot dang do (Tiep tuc = dung khoang do).
        _rspec = str((st.get("opts") or {}).get("page_range") or "")
        self._range_set_box(_rspec)
        self._range_from_state = self._range_box_text()
        if _rspec:
            self._job_range_spec = _rspec
        try:
            self._job_key = self._range_job_key(st.get("opts") or {})
            self._job_ranged = bool(_rspec)
        except Exception:  # noqa: BLE001
            pass
        self._refresh_file_list()
        # final3: mo lai phan mem -> bang trang hien lai cac trang DA XONG cua
        # dot tam dung + dong trang dang do ("Tam dung"), Ban goc/Ban dich hien
        # trang xong moi nhat (truoc day bang trong + chu "hay them file").
        try:
            _shown = []
            for _p in st.get("pages") or []:
                if isinstance(_p, dict) and _p.get("source") in files:
                    _q = dict(_p)
                    _q["page_no"] = len(_shown)
                    _shown.append(_q)
            if not self.pages:
                self.pages = _shown
            _mine = sum(1 for _p in self.pages if _p.get("source") == active)
            try:
                _n_active = pdf_page_count(active) if active.lower().endswith(".pdf") else 1
            except Exception:
                _n_active = None
            self._live_page = (active, _mine, _n_active, "translating") if (not total or done < total) else None
            if _n_active and _rspec:
                # RANGE: bo dem theo so trang trong khoang (+ trang da xong)
                from . import page_range as _PR

                try:
                    _sel = _PR.from_spec(_rspec, _n_active) or set()
                except _PR.RangeError:
                    _sel = set()
                _sel |= {_p.get("page_in_file") for _p in self.pages if _p.get("source") == active
                         and isinstance(_p.get("page_in_file"), int)}
                _n_active = len(_sel) or _n_active
            if _n_active:
                # dong hang doi hien lai bo dem "1/2" + thanh rieng nhu luc tam dung
                self._file_progress[active] = (_mine, _n_active)
                self._refresh_file_list()
            self._user_page_pick = None
            self._refresh_tree()
        except (tk.TclError, AttributeError, TypeError, ValueError):
            pass
        try:
            if total:
                self.progress.configure(mode="determinate", maximum=total)
                self.progress["value"] = done
            if st.get("phase") == "export":
                msg = self.t("resume_export_status", name=os.path.basename(active), done=done, total=total or "?")
            else:
                msg = self.t("resume_saved_status", name=os.path.basename(active), done=done, total=total or "?")
            # D3: tom tat luc dung + ly do (neu co) ngay tren thanh trang thai.
            try:
                _wr = st.get("wait_reason")
                _ts = float(st.get("ts") or 0)
                _when = time.strftime("%H:%M %d/%m", time.localtime(_ts)) if _ts else ""
                if _wr:
                    msg += " · " + self.t("resume_saved_why", when=_when,
                                           why=self.t(self._reason_kind(_wr)))
                elif _when:
                    msg += " · " + self.t("resume_saved_when", when=_when)
                self.log("ⓘ " + msg + " · " + self.t("resume_saved_hint"))
            except Exception:  # noqa: BLE001
                pass
            self.progress_label.config(text=msg)
            self.set_status(msg)
        except tk.TclError:
            pass
        self._refresh_start_button()
        # FIXE (user 22:44): mo lai app con dot tam dung -> the tam dung voi 3
        # lua chon che do (danh dau che do da luu) + nut Tiep tuc dich.
        self._show_pause_card(done, total)
        self._packwait_restore(st)  # FIXJ-P2 (RS2)
        return st

    def _packwait_restore(self, st):
        """FIXJ-P2 (G3i RS2): mo lai app / nap dot dang do -> SUY RA lai the 'cho tai
        bo dich offline' tu chinh du lieu da luu (khong luu co rieng): dot da di HET
        cac trang (done >= total) + con trang loi chi dich offline duoc (che do
        (3)) + may THIEU bo cho cap ngon ngu THAT (page['lang']) -> hien the +
        trang thai noi that (thay the tam dung); tai bo xong -> tu dich tiep (chi
        offline). Khong du dieu kien -> giu the tam dung nhu cu. Khong bao gio raise."""
        try:
            done, total = int(st.get("done") or 0), int(st.get("total") or 0)
            if not total or done < total:
                return False  # dot dung giua chung -> the tam dung (Tiep tuc) la dung
            if not self._packwait_check(trust_flags=False):  # FIXK-P F11: bo offline THAT
                return False
            self._hide_pause_card()
            # _hide_pause_card dat lai hang tien do -> the cho bo da thay cho no
            # (nhu _packwait_check): an lai, khong chong 2 hang (ui_audit 02t, 125%).
            try:
                _pr = getattr(self, "_progress_row", None)
                if _pr is not None and _pr.winfo_manager() and self._packwait_card.winfo_manager():
                    _pr.pack_forget()
            except (tk.TclError, AttributeError):
                pass
            for p in self.pages:
                src = p.get("source")
                if src in self.files and (p.get("translate_error") or int(p.get("failed_paras") or 0) > 0) \
                        and self.file_statuses.get(src) == FILE_STATUS_PAUSED:
                    self.file_statuses[src] = FILE_STATUS_WARNING
            try:
                self._refresh_file_list()
                self.progress_label.config(text=self.status_var.get())
            except (tk.TclError, AttributeError):
                pass
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _sanitize_resume_state(st):
        """FIXK-P (G3j F9/F10): (ban sach, co_hong). Khong phai dict -> (None, True).
        files / pages / opts sai kieu, trang khong phai dict, lang / source / so
        trang rac -> bo phan do (trang bi bo = dich lai). Khong bao gio raise."""
        if not isinstance(st, dict):
            return None, True
        bad = False
        st = dict(st)
        f = st.get("files", [])
        if not isinstance(f, list):
            st["files"], bad = [], True
        else:
            ok = [x for x in f if isinstance(x, str) and x.strip()]
            bad = bad or len(ok) != len(f)
            st["files"] = ok
        pg = st.get("pages", [])
        if not isinstance(pg, list):
            st["pages"], bad = [], True
        else:
            keep = []
            for p in pg:
                if not isinstance(p, dict) or not isinstance(p.get("source"), str):
                    bad = True
                    continue
                q = dict(p)
                lg = q.get("lang")
                if lg is not None and not (isinstance(lg, str) and _LANG_CODE_RE.match(lg)):
                    q.pop("lang", None)
                    bad = True
                pif = q.get("page_in_file")
                if pif is not None and not (isinstance(pif, int) and not isinstance(pif, bool) and pif >= 0):
                    q.pop("page_in_file", None)
                    bad = True
                for k in ("orig", "trans"):
                    if q.get(k) is not None and not isinstance(q.get(k), str):
                        q[k] = ""
                        bad = True
                if not isinstance(q.get("warnings", []), list):
                    q["warnings"] = []
                    bad = True
                keep.append(q)
            st["pages"] = keep
        if not isinstance(st.get("opts", {}), dict):
            st["opts"], bad = {}, True
        for k in ("done", "total"):
            v = st.get(k)
            if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
                try:
                    st[k] = max(0, int(v))
                except (TypeError, ValueError):
                    st[k] = 0
                bad = True
        a = st.get("active")
        if a is not None and not isinstance(a, str):
            st.pop("active", None)
            bad = True
        return st, bad

    def _resume_corrupt_notice(self, path, rename=False):
        """Bao ro (1 lan / phien) du lieu tam dung hong; khong doc duoc gi -> doi ten
        file sang .corrupt-<gio> (khong xoa) de Bat dau lai sach."""
        if rename:
            try:
                q = path + ".corrupt-" + time.strftime("%Y%m%d-%H%M%S")
                os.replace(path, q)
            except OSError:
                pass
        if getattr(self, "_resume_corrupt_told", False):
            return
        self._resume_corrupt_told = True
        msg = self.t("paused_state_corrupt")
        try:
            self.log("⚠ " + msg)
            self.set_status(msg)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _restorable_pages(state):
        """{duong_dan: [trang da XONG lien tiep tu dau file]} tu trang thai da
        luu - trang loi/dang do thi dich lai (doan da dich lay tu TM).
        FIXK-P (G3j F9): pages / phan tu sai kieu -> bo qua (khong AttributeError)."""
        out = {}
        stopped = set()
        _pages = (state or {}).get("pages", []) if isinstance(state, dict) else []
        if not isinstance(_pages, list):
            _pages = []
        for p in _pages:
            if not isinstance(p, dict):
                continue
            src = p.get("source")
            if not isinstance(src, str):
                continue
            if not src or src in stopped:
                continue
            ok = page_status_key(p) in (FILE_STATUS_DONE, FILE_STATUS_WARNING) and not p.get(
                "translate_error"
            ) and not p.get("ocr_error")
            # RANGE: dot theo khoang khong bat dau tu trang 1 -> chi can so trang
            # TANG dan (truoc day bat buoc 0,1,2...; dot 'Tat ca' van y nhu cu).
            _prev = out.get(src) or []
            _pg = p.get("page_in_file")
            if _pg is None:  # FIXM: trang Office/anh luu page_in_file=None -> vi tri thu tu
                _pg = len(_prev)
            _last = _prev[-1].get("page_in_file", len(_prev) - 1) if _prev else -1
            if ok and isinstance(_pg, int) and _pg > _last:
                out.setdefault(src, []).append(p)
            else:
                stopped.add(src)
        return out

    # ------------------------------------------------------------------ tu dich tiep (v1.6.6)
    def _auto_resume_delay_s(self):
        """Thoi gian cho truoc khi tu dich tiep: uu tien cho het
        cooldown cua provider (Google 600s
        quota ngay) - dich lai som chi bi chan tiep. Khong co
        cooldown (vd: mat mang) thi thu lai sau 60s, tang dan toi
        600s neu nhieu lan lien tiep khong tien trien."""
        try:
            _rems = []
            for _p in ("google", "argos"):
                if self.translator.cooldown.is_blocked(_p):
                    _rems.append(self.translator.cooldown.remaining(_p))
            if _rems:
                return max(5, int(min(_rems)))
        except Exception:
            pass
        return min(60 * (2 ** min(self._auto_resume_attempts, 3)), 600)

    # 1.6.8.2 (user 2026-12-08 07:05): bo dich offline la BEN THU 3 nhu Google/Lens -> ban dich khong dat kiem tra la
    # GIOI HAN: KHONG tu thu lai (tu choi tat dinh, thu lai chi ton thoi gian + OCR lai), giu goc + vang ngay, giao file.
    MODE3_RETRY_MAX = 0

    def _mode3_failed_pages(self):
        """Trang loi dich o che do (3) co the chot giu goc (khong tinh trang thieu bo offline - co the tai bo)."""
        return [p for p in (self.pages or []) if p.get("translate_error") and not p.get("offline_missing")
                and (str(p.get("trans") or "").strip() or str(p.get("orig") or "").strip())]

    # 1.6.8.2 (user 2026-12-08 07:40 "lap vo han"): che do (1)/(2) - tu dich tiep KHONG tien trien trong khi Google
    # VAN DUNG DUOC (khong chan/cooldown/su co/xac minh) = loi khong phai do cho Google -> toi da STUCK_RETRY_MAX lan
    # roi chot giu goc + vang + 1 dong (cho Google that su van cho nhu cu - user dieu khien, Dung de huy).
    STUCK_RETRY_MAX = 3

    def _google_wait_now(self):
        """True khi loi hien tai la CHO GOOGLE (bi chan / cooldown / su co mang / dang cho xac minh / khong online)."""
        tr = getattr(self, "translator", None)
        try:
            if tr is not None and tr.cooldown.is_blocked("google"):
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            if tr is not None and not tr._online_possible():
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            if _google_outage_pause_left() > 0:
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._verify_dialog_open() or getattr(self, "_browser_wait_dialog", None):
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def _stuck_finalize_due(self):
        """Che do (1)/(2): True khi da tu dich tiep STUCK_RETRY_MAX lan lien tiep KHONG giam so trang loi ma Google
        van dung duoc. Cho Google / co tien trien -> dem lai tu 0."""
        failed = self._mode3_failed_pages()
        if not failed:
            self._stuck_n, self._stuck_prev = 0, 0
            return False
        nf = len(failed)
        prev = getattr(self, "_stuck_prev", None)
        self._stuck_prev = nf
        if self._google_wait_now() or prev is None or nf < prev:
            self._stuck_n = 0
            return False
        self._stuck_n = int(getattr(self, "_stuck_n", 0) or 0) + 1
        return self._stuck_n >= self.STUCK_RETRY_MAX

    def _m2_offline_refused_now(self):
        """1.6.8.2 (UNDERSTAND §8c): che do (2) - Google dang KHONG dung duoc va bo dich offline DANG duoc dung cho phan
        con lai ("Dịch offline ngay" / da nho) ma van con trang loi (bo offline tu choi = gioi han ben thu 3, cung dau vao
        -> cung tu choi) -> True: chot giu goc + vang, giao file ngay; Google dich lai sau qua duong nang cap.
        Chinh sach "ask" chua chon / "wait" -> False (van CHO Google nhu cu - N3: khong bao gio am tham offline)."""
        if _translate_mode_of(self) != "online_ask_offline":
            return False
        if not self._mode3_failed_pages():
            return False
        try:
            if self.translator.online_policy.effective() != "offline":
                return False
        except Exception:  # noqa: BLE001 - khong doc duoc chinh sach -> an toan: cho nhu cu
            return False
        # FIXLIVE L1b (UNDERSTAND §17-L1b, live C5 06:37): truoc day con doi _google_wait_now() - cooldown 429 het
        # (06:15) truoc cuoi dot, 'de sau' khong tinh -> False -> hen chay lai CA dot (OCR lai, offline tu choi y het,
        # 3/4 file khong giao, kho nang cap rong). Offline DA hieu luc cho dot nay -> trang loi con lai = bo offline tu
        # choi (gioi han ben thu 3) -> chot NGAY, Google dich lai qua duong nang cap (khong OCR lai).
        return True

    def _mode3_finalize_due(self):
        """1.6.8.2 (UNDERSTAND §8): True khi o che do (3) con trang loi ma da tu thu lai MODE3_RETRY_MAX lan (0 = chot ngay, khong thu lai).
        Che do (1)/(2): xem _stuck_finalize_due (vong tu dich tiep khong tien trien khi Google van dung duoc);
        che do (2) + Google chan + offline dang dung ma bo offline tu choi -> chot ngay (§8c)."""
        if _translate_mode_of(self) != "offline_only":
            if self._m2_offline_refused_now():
                return True
            return self._stuck_finalize_due()
        if not self._mode3_failed_pages():
            return False
        n = int(getattr(self, "_m3_retry_n", 0) or 0)
        if n >= self.MODE3_RETRY_MAX:
            return True
        self._m3_retry_n = n + 1
        return False

    def _mode3_finalize_failed(self):
        """Chot: doan loi GIU BAN GOC (da nam trong trans; trang trong -> trans = orig), bo co loi -> file duoc giao,
        bo xuat to vang khoi giu goc; 1 dong trang thai + nhat ky. Khong hen tu dich tiep nua."""
        pf = self.t("warn_partial_failed", n=0, e="").split("0", 1)[0]
        m3 = _translate_mode_of(self) == "offline_only"
        m2 = (not m3) and self._m2_offline_refused_now()  # §8c: giu goc + vang ngay, Google dich lai sau (nang cap)
        _wk = "warn_m3_kept_final" if m3 else ("warn_m2_kept_upgrade" if m2 else "warn_stuck_kept_final")
        _sk = "status_m3_kept_final" if m3 else ("status_m2_kept_upgrade" if m2 else "status_stuck_kept_final")
        total = 0
        srcs = []
        for p in self._mode3_failed_pages():
            n = int(p.get("failed_paras") or 0) or max(1, len([x for x in re.split(r"\n\s*\n", str(p.get("orig") or ""))
                                                              if x.strip()]))
            if not str(p.get("trans") or "").strip():
                p["trans"] = p.get("orig") or ""
            p.pop("translate_error", None)
            p["m3_kept"] = n
            p["warnings"] = [w for w in (p.get("warnings") or []) if not (pf and str(w).startswith(pf))] + [
                self.t(_wk, n=n)]
            total += n
            if p.get("source") not in srcs:
                srcs.append(p.get("source"))
        for f in srcs:
            try:
                self._set_file_status(f, self._file_status_for(f))
            except Exception:  # noqa: BLE001
                pass
        self._m3_retry_n = 0
        self._stuck_n, self._stuck_prev = 0, None
        self._cancel_auto_resume()
        msg = self.t(_sk, n=total, k=self.STUCK_RETRY_MAX)
        self.set_status(msg)
        self.log("⚠ " + msg)
        return total

    def _schedule_auto_resume(self, action, failed_count, min_delay=0.0):
        """Hen gio tu chay lai viec dang do (action 'job' = dich tiep
        dot, 'layout' = xuat lai PDF giu bo cuc). Trang thai luon hien
        ro se tu lam tiep luc may - user bam Dung de huy."""
        if not failed_count:
            return
        # Tien trien so voi lan hen truoc (so loi giam) -> reset backoff.
        if failed_count < getattr(self, "_auto_resume_failures_before", 0):
            self._auto_resume_attempts = 0
        self._auto_resume_failures_before = failed_count
        _delay = self._auto_resume_delay_s()
        try:
            # FIXC5B §20: nang cap -> khong chay truoc khi Google het chan (cooldown / chan cua so trinh duyet)
            _delay = max(_delay, int(float(min_delay or 0) + 0.999))
        except (TypeError, ValueError):
            pass
        self._cancel_auto_resume()
        self._auto_resume_action = action
        self._auto_resume_at = time.time() + _delay
        self._auto_resume_after_id = self.after(int(_delay * 1000), self._auto_resume_tick)
        self._refresh_run_buttons()  # final2: Dung bat de huy hen
        _when = _fmt_local_hhmm(self._auto_resume_at) or "--:--"
        try:
            self.set_status(self.t("status_auto_resume", time=_when))
        except Exception:
            pass
        try:
            self.log(self.t("log_auto_resume", time=_when, n=failed_count))
        except Exception:
            pass

    def _offline_upgradable_pages(self):
        """FIXC (G3c NEW-MAJOR-1): so trang co doan dich offline DUOC TU NANG
        CAP len Google - trang dich o che do (3) \"Chi dich offline\"
        (offline_only_mode) KHONG dem: giu nguyen ban offline, chi dich lai khi user
        BAM RO RANG dich lai file do."""
        # FIXN (G3l M-2): file co trang (3) -> ca file ghi "offline_only", khong tu nang cap
        # (khong hen, khong hua) - user bam Dich lai neu muon ban Google.
        m3 = _mode3_sources(self.pages)
        return sum(1 for p in self.pages if p.get("offline") and not p.get("offline_only_mode")
                   and p.get("source") not in m3)

    def _end_upgrade_attempt(self):
        """FIXC5B §20: het 1 dot nang cap (job / xuat lai) -> bo co _upgrade_attempt cua translator."""
        try:
            self.translator._upgrade_attempt = False
        except Exception:  # noqa: BLE001
            pass
        try:  # §20.7: dot xong -> dong pham vi dung lai OCR khi KHONG con buoc xuat nao cua dot (xuat chay sau 'done')
            self.after(0, self._maybe_end_ocr_reuse)
        except Exception:  # noqa: BLE001
            self._maybe_end_ocr_reuse()

    def _begin_ocr_reuse(self):
        """FIXC5B §20.7: mo (1 lan) pham vi ocr_engine.reuse_scope cho dot nang cap - OCR + xuat lai dung ket qua cu."""
        if getattr(self, "_ocr_reuse_cm", None) is not None:
            return
        try:
            from .ocr_engine import reuse_scope

            cm = reuse_scope()
            cm.__enter__()
            self._ocr_reuse_cm = cm
        except Exception:  # noqa: BLE001
            self._ocr_reuse_cm = None

    def _maybe_end_ocr_reuse(self, force=False):
        cm = getattr(self, "_ocr_reuse_cm", None)
        if cm is None:
            return
        if not force:
            _jt, _lt = getattr(self, "job_thread", None), getattr(self, "_layout_thread", None)
            if (_jt is not None and _jt.is_alive()) or (_lt is not None and _lt.is_alive()):
                return  # con buoc xuat / dot dang chay -> dong o 'layout_done' / 'done' sau
        self._ocr_reuse_cm = None
        try:
            cm.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass

    # FIXC5B §20 (c5g 16:45-16:50): user tick CAPTCHA that SAU khi lan cho da bi cat/het gio -> khong ai nhin cua so
    # Google nen tick bi bo qua. Moi VERIFY_WATCH_S giay, CHI khi: che do co Google + con viec nang cap + khong ban +
    # Google dang bi chan cua so trinh duyet -> hoi TRANG THAI cua so (chi doc, 0 request toi Google, o luong nen);
    # cua so da qua xac minh -> bo chan + chay nang cap NGAY (dich lai bang Google, lam lai moi dang 'Xuất ra').
    VERIFY_WATCH_S = 15

    def _verify_watch_due(self):
        """True khi dang co ly do nhin cua so Google (xem tren). Khong goi mang."""
        if getattr(self, "_destroying", False) or getattr(self, "_stop_upgrades", False):
            return False
        if self.settings.get("offline_only") or _translate_mode_of(self) in ("offline_only", "unknown"):
            return False
        if self._gui_busy():
            return False
        tr = getattr(self, "translator", None)
        try:
            if tr is None or not tr.browser_block.is_blocked("google"):
                return False
        except Exception:  # noqa: BLE001
            return False
        try:
            if self._offline_upgradable_pages() > 0 or self._image_upgrade_pages():
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            return _upgrade_count(tr.pending_offline_upgrades()) > 0
        except Exception:  # noqa: BLE001
            return False

    def _verify_watch_tick(self):
        self._verify_watch_after_id = None
        if getattr(self, "_destroying", False):
            return
        try:
            _th = getattr(self, "_verify_watch_thread", None)
            if (_th is None or not _th.is_alive()) and self._verify_watch_due():
                pol = self.translator.online_policy
                _q = self.job_queue

                def _run():
                    try:
                        ok = bool(pol._window_verified())
                    except Exception:  # noqa: BLE001
                        ok = False
                    if ok:
                        _q.put(("call_ui", self._on_window_verified))

                _th = threading.Thread(target=_run, daemon=True, name="sachdich-verify-watch")
                self._verify_watch_thread = _th
                _th.start()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._verify_watch_after_id = self.after(int(self.VERIFY_WATCH_S * 1000), self._verify_watch_tick)
        except Exception:  # noqa: BLE001
            pass

    def _on_window_verified(self):
        """Cua so Google da qua xac minh (user tick) -> nang cap NGAY: dot GUI (trang offline) + kho (file da giao)."""
        self._upg_n, self._upg_prev = 0, None
        self._auto_resume_attempts = 0
        if self._gui_busy():
            return  # dot dang chay tu dung Google (da bo chan)
        _act = getattr(self, "_auto_resume_action", None)
        if _act in ("job", "layout"):
            # dang hen dich tiep do loi -> chay ngay (Google da dung duoc)
            self._cancel_auto_resume()
            self._auto_resume_action = _act
            self._auto_resume_after_id = self.after(500, self._auto_resume_tick)
            return
        try:
            n = self._offline_upgradable_pages()
        except Exception:  # noqa: BLE001
            n = 0
        if _act in ("offline_job", "offline_layout") or n:
            self._cancel_auto_resume()
            self._auto_resume_action = _act if _act in ("offline_job", "offline_layout") else "offline_job"
            self._auto_resume_failures_before = n or 1
            self._auto_resume_after_id = self.after(500, self._auto_resume_tick)
        else:
            self._schedule_pending_upgrade(1.0)

    def _schedule_offline_upgrade(self, action, n):
        """Do trung thuc (v1.6.6): con khoi/trang dich OFFLINE thi KHONG coi
        la ban cuoi - hen tu dich lai bang dich vu online (TM luu ban offline
        o khoa rieng nen lan sau goi online that). Bat 'Chỉ dịch offline' thi
        khong hen (user chu dong chon offline; canh bao van hien)."""
        if not n or self.settings.get("offline_only"):
            return
        if getattr(self, "_auto_resume_action", None) in ("job", "layout"):
            return  # dang co hen dich tiep do loi - uu tien, khong de len
        # 1.6.8.2 (user 07:40 "lap vo han"): dot nang cap da CHAY (Google dung duoc) ma so doan offline khong giam ->
        # toi da STUCK_RETRY_MAX lan roi ngung hen; ban offline (da to vang) giu nguyen + 1 dong. Cho Google -> khong dem.
        _prev = getattr(self, "_upg_prev", None)
        _ran_before = bool(getattr(self, "_upg_ran", False))  # FIXC5D §21
        _n_before = int(getattr(self, "_upg_n", 0) or 0)
        # FIXC5B §20 (c5g 16:19-16:37): dot nang cap ma Google KHONG tra loi lan nao (bi chan / xac minh bi cat /
        # 429 / mat mang) KHONG phai "ket" - truoc day _google_wait_now() khong biet chan cua so trinh duyet
        # (browser_block) nen 3 dot bi chan gia tinh la 3 lan ket -> ngung nang cap vinh vien. Chi tinh ket khi
        # Google THAT tra loi trong dot do ma so trang VA so doan offline khong giam.
        _tr = getattr(self, "translator", None)
        try:
            _ga = int(getattr(_tr, "google_answers", 0) or 0)
        except (TypeError, ValueError):
            _ga = 0
        _g_answered = _ga > int(getattr(self, "_upg_g0", _ga) or 0)
        try:
            _paras = self._n3_offline_paras()
        except Exception:  # noqa: BLE001
            _paras = None
        _p0 = getattr(self, "_upg_p0", None)
        _para_progress = _paras is not None and _p0 is not None and _paras < _p0
        if (getattr(self, "_upg_ran", False) and _prev is not None and n >= _prev and not _para_progress
                and _g_answered and not self._google_wait_now()):
            self._upg_n = int(getattr(self, "_upg_n", 0) or 0) + 1
        elif _prev is None or n < _prev or _para_progress:
            self._upg_n = 0
        self._upg_prev, self._upg_ran = n, False
        # FIXC5D §21 (PC c5n 2026-12-09 21:09-21:54): user bam 'Để sau' (hop/thong bao cho xac minh) trong 1 dot ->
        # translator.verification_deferred = True CA PHIEN -> moi dot nang cap sau bi chan ngay (E-NET-03, 0 request
        # Google), khong tinh 'ket' (Google khong tra loi) -> hen lai ~8 phut MAI MAI + hien Bao cao chat luong moi dot.
        # Dung la: 'Để sau' chi cho dot do; dot nang cap SAU thu lai Google (nhu bam Dich moi - clear_verification_defer),
        # va moi dot user tu choi DEM vao gioi han STUCK_RETRY_MAX -> toi da 3 lan hoi roi ngung + 1 dong (khong vo han).
        if _tr is not None and getattr(_tr, "verification_deferred", False):
            if _ran_before:
                self._upg_n = _n_before + 1
            try:
                _tr.clear_verification_defer()
            except Exception:  # noqa: BLE001
                pass
        if self._upg_n >= self.STUCK_RETRY_MAX:
            self._upg_n, self._upg_prev = 0, None
            try:
                self.log("⚠ " + self.t("log_upgrade_stuck", n=n, k=self.STUCK_RETRY_MAX))
                self.set_status(self.t("log_upgrade_stuck", n=n, k=self.STUCK_RETRY_MAX))
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            _wait = float(self.translator.online_policy.upgrade_wait())
        except Exception:  # noqa: BLE001
            _wait = 0.0
        self._schedule_auto_resume(action, n, min_delay=_wait)
        try:
            self.log(self.t("log_offline_upgrade", n=n))
        except Exception:
            pass

    def _cancel_auto_resume(self):
        _aid = getattr(self, "_auto_resume_after_id", None)
        self._auto_resume_after_id = None
        self._auto_resume_action = None
        if _aid is not None:
            try:
                self.after_cancel(_aid)
            except Exception:
                pass
        try:
            self._refresh_run_buttons()
        except Exception:
            pass

    def _auto_resume_tick(self):
        """1.6.8.2 §11: moi hop o duong bat dau dot (cai dat khoa, thieu Tesseract, thu muc
        luu) trong luot TU DONG nay -> bao khong chan (_modal_or_notice)."""
        self._auto_start = True
        try:
            return self._auto_resume_tick_inner()
        finally:
            self._auto_start = False

    def _auto_resume_tick_inner(self):
        """Het hen tu dich tiep: chay lai viec dang do. Hop xac minh
        dang mo (user dang lam tay) hoac dot dang chay thi doi them
        60s, khong chen ngang."""
        self._auto_resume_after_id = None
        if self._verify_dialog_open() or getattr(self, "_browser_wait_dialog", None):
            self._auto_resume_after_id = self.after(60000, self._auto_resume_tick)
            return
        if self.job_thread and self.job_thread.is_alive():
            self._auto_resume_after_id = self.after(60000, self._auto_resume_tick)
            return
        if self._auto_resume_action in ("offline_job", "offline_layout"):
            # MINORFIX-C A5(2): luong nang cap KHO (translator._upgrade_thread) hoac xuat bo
            # cuc dang chay -> KHONG chay dot nang cap song song (2 luong cung ghi 1 file ->
            # bao nham "khong tu nang cap vi file da sua"). Doi no xong roi chay.
            if self._gui_busy():
                self._auto_resume_after_id = self.after(60000, self._auto_resume_tick)
                return
            # MINORFIX-C A5(7): bo dem su co Google (GOOGLE_OUTAGE) da het kien nhan va dang
            # trong khoang nghi -> moi doan se bi tu choi ngay -> chay dot luc nay la vo ich.
            # Hen lai DUNG luc het khoang nghi (+1 s), giu nguyen viec.
            _wait = _google_outage_pause_left()
            if _wait > 0:
                _ms = int((_wait + 1.0) * 1000)
                self._auto_resume_due = time.time() + _ms / 1000.0
                self._auto_resume_after_id = self.after(_ms, self._auto_resume_tick)
                return
        action = self._auto_resume_action
        self._auto_resume_action = None
        if action in ("offline_job", "offline_layout"):
            n = getattr(self, "_auto_resume_failures_before", 0) or 1
            if self.settings.get("offline_only"):
                return
            try:
                online = self.translator._online_possible()
            except Exception:
                online = True
            try:
                # FIXC5B §20: Google con bi chan cua so trinh duyet (browser_block) -> dot nay chi OCR lai + dich
                # offline y het (c5g 16:26: 1 dot ~3 phut vo ich) -> hen lai luc het chan, khong chay.
                if online and float(self.translator.online_policy.upgrade_wait()) > 0:
                    online = False
            except Exception:  # noqa: BLE001
                pass
            if not online:
                # Dich vu online van dang bi chan -> hen lai, khong chay vo ich.
                self._auto_resume_attempts += 1
                self._schedule_offline_upgrade(action, n)
                return
            self._auto_resume_attempts += 1
            self._upg_ran = True  # 1.6.8.2: dot nang cap that su chay (dem khong tien trien o _schedule_offline_upgrade)
            # FIXC5B §20: moc de biet dot nay Google co THAT tra loi khong + so doan offline truoc dot;
            # dang thu nang cap -> chinh sach offline da nho khong cat lan cho xac minh (cho user tick).
            try:
                self._upg_g0 = int(getattr(self.translator, "google_answers", 0) or 0)
            except (TypeError, ValueError):
                self._upg_g0 = 0
            try:
                self._upg_p0 = self._n3_offline_paras()
            except Exception:  # noqa: BLE001
                self._upg_p0 = None
            try:
                self.translator._upgrade_attempt = True
            except Exception:  # noqa: BLE001
                pass
            if action == "offline_job" and not self._upgrade_left_pages():
                # FIX-UPG2 §23: bang trang khong con doan offline / that bai nao (kho da lam xong file) -> khong chay
                # dot vo ich (OCR dung lai + gui lai Google + tom tat "Chua xong hoan toan").
                try:
                    _left = _upgrade_count(self.translator.pending_offline_upgrades())
                except Exception:  # noqa: BLE001
                    _left = 1
                if not _left:
                    self._upg_ran = False
                    try:
                        self.translator._upgrade_attempt = False
                    except Exception:  # noqa: BLE001
                        pass
                    self._refresh_run_buttons()
                    return
            self._begin_ocr_reuse()  # FIXC5B §20.7: dot nang cap dung lai ket qua OCR da co (khong quet lai)
            self.log(self.t("log_offline_upgrade_start", n=n))
            if action == "offline_layout":
                targets = getattr(self, "_pending_offline_layout", None)
                self._pending_offline_layout = None
                if targets:
                    self._offline_upgrade_run = True
                    self._run_layout_export(targets, force_overwrite=True)
                return
            if self.files:
                # FIXC (G3c NEW-MAJOR-1): hen nang cap chi chay vi co trang dich
                # offline o che do cho phep online - trang dich o (3) giu nguyen
                # nhu cu (khong gui len Google) khi dich lai ca dot.
                self._offline_only_restore = {
                    (p.get("source"), p.get("page_in_file")): dict(p)
                    for p in self.pages
                    if p.get("offline") and p.get("offline_only_mode")
                } or None
                # MINORFIX-C A5(1): nho so doan offline (che do (2)) TRUOC dot nang cap -
                # dot xong bao "✓ Đã nâng cấp N" ca khi kho khong co gi de bao (file Office
                # do chinh dot nay ghi lai -> kho tra 0 -> truoc day KHONG co dong nao).
                self._tick_upgrade_before = self._n3_offline_paras()
                self._tick_upgraded = 0
                self._upgrade_reported = False
                self._start_job(resume=True)
            return
        self._auto_resume_attempts += 1
        if action == "layout":
            targets = getattr(self, "_pending_layout_targets", None)
            self._pending_layout_targets = None
            if targets:
                self._run_layout_export(targets, word_mode=getattr(self, "_pending_layout_word_mode", None),
                                        word_req=getattr(self, "_pending_layout_word_req", None),
                                        cache_only_srcs=getattr(self, "_pending_layout_cache_only_srcs", None))
            return
        # Mac dinh: dich tiep dot (resume) - TM bo qua phan da dich xong.
        if self.files:
            self._start_job(resume=True, keep_done=True)  # FIXLIVE L1c: file/trang da xong giu nguyen

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.job_queue.get_nowait()
                if kind == "call_ui":
                    # HARDEN G3: hop mat khau PDF yeu cau tu luong nen
                    try:
                        payload()
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                if kind == "progress":
                    # (da_xong, tong, stage_key, chi_tiet, provider) - A-22.
                    done, total, stage_key, detail, provider = payload
                    self._job_done_total = (done, total)  # NB-4: luong nen doc duoc
                    # D4: dem trang xong trong ngay (chi khi done tang).
                    try:
                        _pd = getattr(self, "_daily_done_seen", 0)
                        if done > _pd:
                            from . import daily_stats as _ds2

                            _ds2.add(pages=done - _pd)
                        self._daily_done_seen = max(_pd, done)
                    except Exception:  # noqa: BLE001
                        pass
                    self._update_batch_progress(done, total, stage_key, detail, provider)
                    self._ar_checkpoint()  # (D) luu tien do dinh ky (mat dien / khoi dong lai)
                    self._checkpoint1688()  # A5: moi pha, ke ca tat tu dich tiep
                    self._refresh_budget_line()
                    _bt = self.t("progress_pages", done=done, total=total) if total else ""
                    _eta = self._eta_text(done, total) if total and not self._waiting_online else ""
                    self.batch_label.config(text=_bt + (f"  ·  {_eta}" if _eta else ""))
                    if self._user_pause.is_set():
                        # trang dang do vua xong truoc khi dung -> cap nhat moc
                        self._paused_at = (done, total)
                        self._show_paused_status()
                elif kind == "budget_auto_resume":
                    self._budget_auto_fire(payload)
                elif kind == "slow_rest":
                    _done, _total, _when = payload
                    _msg = self.t("status_slow_pace_rest", done=_done,
                                  total=_total, when=_when)
                    self.set_status(_msg)
                    try:
                        self.progress_label.config(text=_msg)
                    except (tk.TclError, AttributeError):
                        pass
                elif kind == "paused_idle":
                    # final2: luong dich da dung han (khong con request nao) ->
                    # "Da tam dung - trang X/Y" + luu tien do ra dia.
                    if self._user_pause.is_set() and self.job_thread and self.job_thread.is_alive():
                        self._save_resume_state()
                        self._pause_idle_seen = True
                        self._show_paused_status()
                    elif self._user_pause.is_set() and isinstance(payload, dict) and payload.get("export"):
                        # 1.6.8.3 K1: luong GHI FILE da dung o ranh gioi hinh/trang.
                        self._pause_idle_seen = True
                        _pm = self.t("status_paused_export", name=payload.get("export"))
                        self.set_status(_pm)
                        try:
                            self.progress_label.config(text=_pm)
                        except (tk.TclError, AttributeError):
                            pass
                elif kind == "file_progress":
                    # (duong_dan, da_xong, tong, stage_key) - tien do tung file.
                    path, done, total, stage_key = payload
                    self._update_file_progress(path, done, total, stage_key)
                    self._queue_ensure_visible(path)
                    # final3: trang dang xu ly = trang ke tiep cua file nay.
                    self._live_page = (path, done, total, stage_key) if (not total or done < total) else None
                    self._update_live_row()
                elif kind == "stage":
                    # (stage_key, chi_tiet, provider) - chi doi nhan stage.
                    stage_key, detail, provider = payload
                    if stage_key == "pacing":
                        continue  # 1.6.8.3 N10: nhan thua - khong hien
                    stage_text = self.t("stage_" + stage_key, provider=provider or "")
                    if stage_key == "saving" and detail and str(detail).startswith(self.t("export_progress_head")):
                        # 1.6.8.3 N3/N4: dong tien do xuat da du nghia ("Đang ghi X: trang 1/1 · chữ trong hình 3/12").
                        stage_text, detail = str(detail), ""
                    elif stage_key == "saving" and detail:
                        stage_text = self.t("stage_saving_fmt", fmt=out_kind_label(detail))
                    if self._progress_indeterminate:
                        self.progress_label.config(
                            text=stage_text + (f" — {detail}" if detail else "")
                        )
                    else:
                        pct = (
                            100
                            * int(self.progress["value"])
                            // max(int(self.progress["maximum"]), 1)
                        )
                        if getattr(self, "_export_phase", False):
                            # 1.6.8.3 N1: dang ghi file -> chua bao gio 100% (100% chi khi file da co tren dia).
                            pct = min(pct, 99)
                        self.progress_label.config(
                            text=f"{pct}% — {stage_text}" + (f" — {detail}" if detail else "")
                        )
                    if stage_key == "ocr_lens" and detail:
                        stage_text = stage_text + " — " + str(detail)  # N8: "Lens đang đọc — sach.pdf: trang 3/20"
                    self.set_status(stage_text)
                    if self._user_pause.is_set():
                        self._show_paused_status()
                elif kind == "export_progress":
                    # 1.6.8.3 N1: thanh tien do pha GHI FILE chay theo viec that (trang da ghi / tong trang).
                    _src, _d, _t = payload
                    if getattr(self, "_export_phase", False) and _t:
                        try:
                            if self._progress_indeterminate:
                                self.progress.stop()
                                self._progress_indeterminate = False
                                self.progress.configure(mode="determinate")
                            self.progress.configure(maximum=max(int(_t), 1), value=min(int(_d), int(_t)))
                        except (tk.TclError, ValueError, TypeError):
                            pass
                elif kind == "file_status":
                    # Luong nen bao trang thai tung file (A-15).
                    self._set_file_status(payload[0], payload[1])
                elif kind == "page":
                    self._refresh_tree()
                elif kind == "log":
                    self.log(payload)
                elif kind == "offline_active":
                    # Da tu chuyen sang dich offline: bao ro (log + status).
                    # FIXH-P (G-3): che do (3) -> KHONG hua "tu dich lai bang Google".
                    self.log(self.t("log_offline_mode3_active" if payload == "mode3" else "log_offline_active"))
                    self.set_status(self.t("stage_offline"))
                elif kind == "chapter_export_done":
                    self.set_status(f"Đã xuất riêng chương: {os.path.basename(str(payload))}")
                elif kind == "provider_notice":
                    self._show_provider_notice(*payload)
                elif kind == "offline_decision":
                    self._show_offline_decision(*payload)
                elif kind == "ms_progress":
                    self._ms_on_progress(*payload)
                elif kind == "ms_done":
                    self._ms_on_done(*payload)
                elif kind == "vlm_notice":
                    self._vlm_on_notice(*payload)  # OCRV: bo doc lai (Kỹ nhất)
                elif kind == "lens_wait":
                    self._show_lens_card(payload)
                elif kind == "lens_back":
                    self._hide_lens_card(payload)
                elif kind == "online_wait":
                    self._show_offline_decision(*payload, prompt=False)
                    self._net_wait_toast(self.t("stage_waiting"))  # 1.6.8.3 N8: cho Google lau -> 1 thong bao/lan mat
                elif kind == "online_back":
                    self._net_wait_since = None
                    self._on_online_back()
                elif kind == "net_stage":
                    self._on_net_stage(*payload)
                elif kind == "offline_upgraded":
                    self._on_offline_upgraded(payload)
                elif kind == "pending_upgrade_done":
                    self._on_pending_upgrade_done(payload)
                elif kind == "table_refresh_done":
                    self._on_table_refresh_done(payload)  # FIX-UPG2 §23
                elif kind == "upgrade_skipped":
                    self._on_upgrade_skipped(payload)
                elif kind == "offline_dl":
                    _pair, _got, _total = payload
                    if _got < 0:
                        # Moi nguon tai deu loi (offline_mt.download_pair).
                        self.log(self.t("offline_dl_all_failed", pair=_pair, n=_total))
                    elif _total and _got >= _total:
                        self.log(self.t("log_offline_dl_done", pair=_pair))
                    elif _got == 0:
                        self.log(self.t("log_offline_dl_start", pair=_pair))
                    else:
                        self.set_status(
                            self.t(
                                "log_offline_dl_progress",
                                pair=_pair,
                                got=_got // 1_000_000,
                                total=max(_total // 1_000_000, 1),
                            )
                        )
                elif kind == "reocr_done":
                    idx = payload
                    if 0 <= idx < len(self.pages):
                        self._user_page_pick = idx  # final3: giu dung trang vua sua
                    self._refresh_tree()
                    self._load_review_page()
                    if 0 <= idx < len(self.pages):
                        p = self.pages[idx]
                        self._pane_set(self.orig_text, p.get("orig", ""), "hint_orig")
                        self._pane_set(self.trans_text, p.get("trans", ""), "hint_trans")
                    self.set_status(self.t("status_reocr_done", n=(idx + 1) if isinstance(idx, int) else "?"))
                    self._review_packwait()  # FIXJ-P3
                elif kind == "reapply_done":
                    idx = payload
                    if 0 <= idx < len(self.pages):
                        self._user_page_pick = idx  # final3: giu dung trang vua sua
                    self._refresh_tree()
                    self._load_review_page()
                    if 0 <= idx < len(self.pages):
                        p = self.pages[idx]
                        self._pane_set(self.orig_text, p.get("orig", ""), "hint_orig")
                        self._pane_set(self.trans_text, p.get("trans", ""), "hint_trans")
                    self.set_status(self.t("status_retrans_done", n=(idx + 1) if isinstance(idx, int) else "?"))
                    # FIXJ-P3: khoi (3) giu chu vi thieu bo offline -> the "cần tải bộ dịch offline" + nut Tai.
                    # 1.6.8.3 (user 11:15): bo hop "Xong / Đã dịch lại trang n" - lap lai dong trang thai.
                    self._review_packwait()
                elif kind == "quick_ocr_done":
                    res = payload
                    if res.get("_quick_gen", getattr(self, "_quick_gen", 0)) != getattr(self, "_quick_gen", 0):
                        continue  # ket qua cua lan Quet nhanh cu (da co lan moi)
                    self._quick_busy = False
                    self.quick_in.delete("1.0", "end")
                    self.quick_in.insert("1.0", res["text"])
                    self._quick_mark_low(res)  # N7a: cho dang ngo -> VANG (chi danh dau, khong sua chu)
                    _lens_used = bool((res.get("lens") or {}).get("used"))
                    self.log(self.t("log_quick_done", e="Google Lens" if _lens_used else res["engine"], c=res["avg_conf"]))
                    for _w in res.get("warnings") or []:
                        if "Lens" in str(_w):  # N7a: bao that ve Lens (cho xong / Lens loi -> vang ca trang ...)
                            self.log("⚠ " + str(_w))
                    # C1 (1.6.8.4): Lens khong doc duoc anh -> noi ro tren
                    # thanh trang thai + o chu (truoc: o trong + "da quet
                    # xong", user khong biet vi sao). Giu anh, khong dich
                    # chu trong, khong dung bo doc may o Che do Chi Lens.
                    _bad = [str(_w) for _w in (res.get("warnings") or [])
                            if "không đọc được" in str(_w)]
                    if _bad and not str(res.get("text") or "").strip():
                        self.quick_in.delete("1.0", "end")
                        self.quick_in.insert("1.0", _bad[0])
                        self.set_status(_bad[0])
                    else:
                        self.set_status(self.t("status_quick_done", e="Google Lens" if _lens_used else res["engine"]))
                        self._quick_translate_text()
                elif kind == "quick_ocr_error":
                    self._quick_busy = False
                    self.quick_in.delete("1.0", "end")
                    # 1.6.8.3 (user 11:15): 1 dong co ly do (truoc: "Quét ảnh lỗi" + hop loi lap lai).
                    self.set_status(self.t("status_quick_error", e=_safe_err(payload, getattr(self, "_lang", "vi"))))
                    self.log("⚠ " + self.status_var.get())
                elif kind == "layout_done":
                    self._layout_thread = None  # luong xuat da xong (dat layout_done cuoi cung)
                    try:  # D4: 1 dong luong dich trong ngay o cuoi dot
                        from . import daily_stats as _ds3

                        _d = _ds3.load()
                        from . import volume_budget as _vb3

                        self.log("ⓘ " + self.t(
                            "daily_stats_line", pages=_d["pages"], blocked=_d["blocked"],
                            chars=_vb3.fmt_chars(_d.get("chars") or 0),
                            req=_d.get("requests") or 0, lens=_d.get("lens") or 0))
                    except Exception:  # noqa: BLE001
                        pass
                    self._end_upgrade_attempt()  # FIXC5B §20
                    try:
                        self._refresh_run_buttons()  # G-24: het xuat -> nut Dung tro lai trang thai cu
                    except Exception:  # noqa: BLE001
                        pass
                    # 1.6.8.3 N10: bo "Hoàn thành" lan 2 - dong ket qua that do _auto_open_outputs / dong loi noi.
                    self._end_export_phase()
                    _upgrading = getattr(self, "_offline_upgrade_run", False)
                    _xerr = getattr(self, "_export_error", None)
                    self._export_error = None
                    self._offline_upgrade_run = False
                    # G3a MAJOR-5: bao cao cho nguoi dung khong ma loi / ma doan.
                    payload = self._user_report_text(payload)
                    if self._online_only():  # G3a: bao cao ghi ro che do
                        payload = self.t("mode_online_only") + "\n" + payload
                    _auto = self._auto_export_pending
                    self._auto_export_pending = None
                    # AUDIT 1.6.8.4: ghi xong that (khong loi, khong Dung han)
                    # moi xoa trang thai pha ghi; loi ghi -> giu de mo lai ghi tiep.
                    if _auto is not None and not _xerr \
                            and not getattr(self, "_hard_stop", False) and (
                                getattr(self, "_export_state_pending", False)
                                or (getattr(self, "_resume_state", None) or {}).get("phase") == "export"):
                        # ke ca phien mo lai ghi tiep (khong co co pending)
                        self._export_state_pending = False
                        self._clear_resume_state()
                    # 1.6.8.2: co "lam them" chi song toi het luot xuat nay (moi nhanh) - khong de dinh lai chan dot sau.
                    _rr = getattr(self, "_reconcile_run", False)
                    self._reconcile_run = False
                    if getattr(self, "_hard_stop", False) and not _upgrading:
                        # 1.6.8.3 K2: dang Dung han -> ghi file da xong xong -> 1 dong "Đã dừng. Đã lưu: … / Chưa xong: …"
                        self.log(payload)
                        self._finish_hard_stop_line(_auto)
                    elif _auto is not None and not _upgrading and _rr:
                        # 1.6.8.2: lam THEM dinh dang cho file da xong (doi "Xuất ra") -> 1 dong, khong mo file
                        self.log(payload)
                        self._finish_reconcile(_auto)
                    elif _auto is not None and not _upgrading:
                        # SAVE: ban dich chinh TU GHI sau khi bam Dich -> khong bat
                        # them hop thoai (bao cao chat luong da hien); ghi ra -> tu mo.
                        self.log(payload)
                        if _xerr:
                            self._notify_export_failed(_auto, _xerr)  # 1.6.8.3 N5
                        self._finish_auto_export(_auto, payload)
                    elif not _upgrading:
                        self._open_layout_done_dialog(payload)  # UIC E7
                    else:
                        self.log(payload)
                    _off_t = getattr(self, "_pending_offline_layout", None) or []
                    # G3a BLOCKER-2: file da ghi vao danh sach nang cap (PendingUpgrades
                    # - co kiem file user da sua/xoa) -> nang cap qua duong do, KHONG xuat
                    # lai de len file (duong cu chi con cho file khong ghi duoc danh sach).
                    # FIXC (G3c NEW-MAJOR-1): lay CA viec offline_only trong kho de loai
                    # khoi danh sach xuat lai bang Google - list() mac dinh (FIXB) BO
                    # viec offline_only nen file "chi offline" truoc day LOT QUA bo loc
                    # nay va bi xuat lai bang Google.
                    try:
                        from .online_policy import PendingUpgrades as _PU

                        _pend_dst = {
                            os.path.abspath(j.get("dst") or "")
                            for j in _PU().list(include_offline_only=True)
                        }
                    except Exception:
                        _pend_dst = set()
                    _off_t = [t for t in _off_t if os.path.abspath(t[1]) not in _pend_dst]
                    self._pending_offline_layout = _off_t or None
                    if _off_t and not self.job_stop.is_set():
                        self._schedule_offline_upgrade("offline_layout", len(_off_t))
                    if _pend_dst and not self.job_stop.is_set():
                        self._schedule_pending_upgrade(1.0)
                    if not _upgrading:
                        self.after(200, self._reconcile_outputs)  # 1.6.8.2: lua chon doi trong luc xuat
                    # 1.6.8.6: anh cho xuat-anytime da ghi xong -> tu xuat
                    # ban -da-dich ngay, user khong phai bam lai.
                    # 1.6.8.6: bao cao chat luong 1 trang + bao cao phien
                    # (file JSON trong thu muc app, khong chua noi dung sach).
                    try:
                        from . import lane_b_extras as _lx_q
                        from . import stage_timing as _st_q

                        _qr = _lx_q.quality_report(
                            pages=getattr(self, "pages", None),
                            calls={"google": getattr(self.translator, "google_calls", None),
                                   "lens": getattr(self.translator, "lens_calls", None)},
                            phase_times=(_st_q.snapshot().get("secs") or {})
                            if hasattr(_st_q, "snapshot") else {})
                        _lx_q.write_quality_report(
                            os.path.join(config.BASE_DIR, "quality_report.json"), _qr)
                        _sr = _lx_q.session_report(
                            getattr(self, "_job_estimate", None),
                            done_pages=len(getattr(self, "pages", None) or []))
                        _lx_q.write_quality_report(
                            os.path.join(config.BASE_DIR, "session_report.json"), _sr)
                    except Exception:  # noqa: BLE001
                        pass
                    _pend_img = getattr(self, "_export_now_pending_images", None) or set()
                    if _pend_img and any(self._delivered_file_for(_s) for _s in list(_pend_img)):
                        self._export_now_pending_images = set()
                        self.after(400, self._export_partial)
                elif kind == "export_now_resume":
                    self.log("ⓘ " + self.t("log_export_now_resumed"))
                    self._resume_job()
                elif kind == "partial_office_done":
                    # NB-2: Office/anh xong -> ghi tiep PDF (neu co), khong
                    # thi ket thuc xuat + tu dich tiep nhu H1.
                    if payload:
                        self._run_layout_export(payload, manual=False)
                    else:
                        self._finish_partial_export()
                elif kind == "reconcile_office_done":
                    self._reconcile_busy = False
                    self._finish_reconcile(None, extra=payload)
                    self.after(200, self._reconcile_outputs)
                elif kind == "layout_blocked":
                    self._layout_thread = None
                    self._end_export_phase()  # 1.6.8.3 N1: dong "Đang xuất" -> tra ve (file chua co)
                    self._reconcile_run = False  # 1.6.8.2: luot lam them ket thuc (bi chan) -> khong giu co
                    # Xuat PDF giu bo cuc bi chan vi nha cung cap loi
                    # (AllProvidersBlocked / de xac minh): KHONG chet o
                    # day - bao user ngay neu Google can xac minh (mo
                    # hop nhu cuoi dot) + hen gio tu xuat lai.
                    _exc = payload
                    try:
                        # FIXB (MINOR-6/MAJOR-7): ly do theo ngon ngu giao dien, khong ma tho.
                        self.log(self.t("log_layout_blocked", e=self._user_warn(str(_exc))))
                    except Exception:
                        pass
                    self._maybe_offer_verification()
                    _n = len(getattr(self, "_pending_layout_targets", None) or [])
                    if _n and not self.job_stop.is_set():
                        self._schedule_auto_resume("layout", _n)
                elif kind == "update_state":
                    # Luong kiem tra ban moi gui ve (A-26) - ve pill o header.
                    self._apply_update_state(payload)
                    if getattr(self, "_update_manual_pending", False):
                        self._report_manual_update(payload)
                elif kind == "update_staged":
                    # Ban moi da tai + giai nen xong - pill doi sang "bam de cai".
                    self._update_downloading = False
                    self._apply_update_state(
                        {"status": "staged", "tag": payload, "url": "", "size": 0}
                    )
                elif kind == "update_error":
                    _was_dl = bool(getattr(self, "_update_downloading", False))
                    self._update_downloading = False
                    self.log(self.t("update_error", e=payload))
                    if _was_dl:
                        # v1.6.8.1: tai/kiem SHA hong -> pill KHONG duoc dung mai o
                        # "Dang tai..."; ve lai nut thu lai + bao ro (ban cu giu nguyen).
                        self._on_update_download_failed(payload)
                    if getattr(self, "_update_manual_pending", False):
                        self._report_manual_update({"status": "error"})
                elif kind == "done":
                    self._end_upgrade_attempt()  # FIXC5B §20: dot (nang cap) da xong -> bo co cho tick khi nang cap
                    # GUARD G2: dot ket thuc vi loi bat ngo -> TAM DUNG co the
                    # Tiep tuc (khong xoa tien do, khong "100%", khong hen tu chay).
                    try:
                        from . import crash_guard as _cg

                        if _cg.take_job_crash(self):
                            _cg.finish_crashed_job(self)
                            self._attn_notify("error")  # T5: dot dung vi loi -> can ban bam Tiep tuc
                            continue
                    except Exception:  # noqa: BLE001
                        pass
                    self._cleanup_job_temp()  # HARDEN G5
                    try:
                        self._tick_upgrade_finish()  # MINORFIX-C A5(1)
                    except Exception:  # noqa: BLE001 - chi la thong bao
                        pass
                    # Luong nen da xong viec (no dat "done" cuoi cung) nen
                    # xoa job_thread truoc khi mo khoa - neu khong nut
                    # Dich van thay thread con song va giu trang thai tat.
                    self.job_thread = None
                    self._hide_pause_card()  # FIXE
                    self._user_pause.clear()
                    self._paused_at = None
                    # realfix D2: lenh Dung/Tam dung cua lan cho chi thuoc dot
                    # vua xong -> xoa, de Xuat PDF giu bo cuc / nang cap offline
                    # chay sau do khong bi cat ngang.
                    self._translator_call("resume_online_wait")
                    # final3: het dot -> khong con trang dang do; bang chi con
                    # cac trang da xong (Ban goc/Ban dich giu trang dang xem).
                    self._live_page = None
                    _stopped_waiting = bool(self._waiting_online) and self.job_stop.is_set()
                    self._waiting_online = None
                    self._oo_card_dismissed = False
                    self._hide_offline_card()
                    try:
                        self._refresh_tree()
                    except tk.TclError:
                        pass
                    # final2: dot bi Dung giua chung -> luu de "Tiep tuc dich"
                    # (ca sau khi tat app); dot chay het -> xoa trang thai cu.
                    if getattr(self, "_hard_stop", False) and self.job_stop.is_set():
                        self._clear_resume_state()  # 1.6.8.3 K2: Dung HAN -> xoa paused_job.json, khong tu dich tiep
                    elif self.job_stop.is_set() and not getattr(self, "_verify_restart_pending", False):
                        self._save_resume_state()
                    elif (not getattr(self, "_verify_restart_pending", False)
                            and self._has_export_work()):
                        # AUDIT 1.6.8.4 (loi that 14/12): dich xong nhung CHUA ghi
                        # file -> KHONG xoa paused_job.json o day. Dong app giua
                        # pha ghi (387 trang ghi ~20 phut) truoc day mat het tien
                        # do ghi, mo lai khong con gi de tiep tuc. Giu trang thai
                        # pha "export", chi xoa khi file da co tren dia
                        # (layout_done). Mo lai: trang da dich khoi phuc, ghi lai
                        # tu bo nho dich (~0 luot goi Google).
                        self._export_state_pending = True
                        self._save_resume_state(phase="export")
                    else:
                        self._clear_resume_state()
                    if self._progress_indeterminate:
                        self.progress.stop()
                        self._progress_indeterminate = False
                    self.progress.configure(mode="determinate")
                    # 1.6.8.2 (UNDERSTAND §8): che do (3) - doan bo dich offline khong dich duoc (gioi han ben thu 3)
                    # -> giu ban goc + to vang, giao file, KHONG hen dich lai (truoc day hen lai mai mai, 0 file ra).
                    # Lam TRUOC tom tat de so file/trang thai dung.
                    _m3_msg = ""
                    if not self.job_stop.is_set() and not getattr(self, "_verify_restart_pending", False):
                        try:
                            if self._mode3_finalize_due() and self._mode3_finalize_failed():
                                _m3_msg = self.status_var.get()
                        except Exception:  # noqa: BLE001 - khong bao gio lam hong luong ket thuc dot
                            pass
                    # Tom tat cuoi dot (A-15): x/y xong · p mot phan · e loi.
                    _done_n = sum(1 for s in self.file_statuses.values() if s == FILE_STATUS_DONE)
                    _part_n = sum(
                        1 for s in self.file_statuses.values() if s == FILE_STATUS_WARNING
                    )
                    # realfix D2 (F/P-F2): file da dich DU, canh bao DUY NHAT la
                    # "cần kiểm tra ký hiệu" -> KHONG phai "còn phần chưa dịch"
                    # (bao rieng o duoi: "N đoạn cần kiểm tra ký hiệu y khoa").
                    _rv_only = sum(
                        1 for f, s in self.file_statuses.items()
                        if s == FILE_STATUS_WARNING and self._file_review_only(f)
                    )
                    # 1.6.8.2: file DICH DU, canh bao chi la luu y (giu goc + vang dung quy tac, Excel thu nho o, bang
                    # so lieu bieu do...) -> tinh XONG + ghi "N file có lưu ý" (khong phai "còn phần chưa dịch").
                    _note_n = sum(
                        1 for f, s in self.file_statuses.items()
                        if s == FILE_STATUS_WARNING and not self._file_review_only(f) and self._file_fully_translated(f)
                    )
                    _done_n += _rv_only + _note_n
                    _part_n -= _rv_only + _note_n
                    _err_n = sum(
                        1
                        for s in self.file_statuses.values()
                        if s in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR)
                    )
                    # v1.6.6 (11:26): CHI ghi 'Hoan thanh 100%' khi that su
                    # 100% file xong. Con file mot phan/loi thi ghi ro
                    # 'Chua xong hoan toan' + so file - KHONG duoc hien
                    # 100% trong khi con doan chua dich.
                    # RANGE: dot theo khoang -> "Xong khoang da chon (trang x-y) · trang
                    # con lai chua dich theo lua chon cua ban" - KHONG BAO GIO "100%" cho
                    # ca cuon; trang ngoai khoang khong tinh la loi chua dich.
                    _rlim = self._range_limited_files() if not self.job_stop.is_set() else []
                    # 1.6.8.3 N1: dot nay CON buoc ghi file (sach PDF / anh) -> tom tat + 100% doi toi khi file co tren dia.
                    _will_export = (not self.job_stop.is_set() and not getattr(self, "_verify_restart_pending", False)
                                    and self._has_export_work())
                    _hard = bool(getattr(self, "_hard_stop", False)) and self.job_stop.is_set()
                    if not self.job_stop.is_set():
                        try:
                            self._range_record_done()
                        except Exception:  # noqa: BLE001 - chi mat phan dung lai
                            pass
                    # FIXF-P (G3e-M5): file PDF can mat khau chua dich (khong ai tra
                    # loi) -> dot KHONG phai 100%, noi ro ten file.
                    _pw_files = [f for f, s in self.file_statuses.items() if s == FILE_STATUS_NEED_PASSWORD]
                    _pw_n = len(_pw_files)
                    if _part_n + _err_n + _pw_n == 0 and _rlim:
                        self.progress["value"] = self.progress["maximum"]
                        _rtxt = self._range_done_text(_rlim)
                        self.progress_label.config(text=_rtxt)
                        self.set_status(_rtxt)
                    elif _part_n + _err_n + _pw_n == 0:
                        _nt = self.t("batch_file_notes", n=_note_n) if _note_n else ""
                        if _will_export:
                            # 1.6.8.3 N1 (S1): het pha DICH nhung CHUA co file -> KHONG "100% — Hoàn thành";
                            # noi that "Đang ghi file…" (thanh tien do pha ghi chay theo trang that).
                            self.progress_label.config(text=self.t("status_layout"))
                            self.set_status(self.t("status_layout") + _nt)
                        else:
                            self.progress["value"] = self.progress["maximum"]
                            self.progress_label.config(text="100% — " + self.t("status_saved_short") + _nt)
                            self.set_status(self.t("status_saved_short") + _nt)
                    else:
                        _not_done_txt = self.t(
                            "batch_not_complete",
                            x=_done_n,
                            t=len(self.files),
                            p=_part_n,
                            e=_err_n,
                        )
                        if _pw_n:
                            _pw_txt = self.t("batch_pw_note", n=_pw_n,
                                             name=os.path.basename(_pw_files[0]))
                            _not_done_txt = (_not_done_txt + " · " + _pw_txt) if _part_n + _err_n else _pw_txt
                        self.progress_label.config(text=_not_done_txt)
                        self.set_status(_not_done_txt)
                    if _m3_msg:  # tom tat ghi de -> giu 1 dong noi ro doan giu goc
                        self.set_status(self.status_var.get() + " · " + _m3_msg)
                    self._set_title_progress(None)
                    self._set_running_locked(False)
                    # T5: so lieu de bao xong 1 lan (sau khi tu luu + tu mo).
                    self._attn_batch = (_done_n, len(self.files), _part_n, _err_n)
                    self._attn_pw = list(_pw_files)  # FIXF-P (G3e-M5)
                    self._attn_range = self._range_done_text(_rlim) if _rlim else None  # RANGE
                    if self._online_only() and self.job_stop.is_set() and not _hard:
                        self._report_online_only_stop(_stopped_waiting)
                    # G3a BLOCKER-2: het dot -> con doan offline da xuat (ke ca khi
                    # Google co lai giua dot) thi tu nang cap len ban Google.
                    if not self.job_stop.is_set():
                        self._schedule_pending_upgrade(2.0)
                    # fix45 (user 07:22): dot xong KHONG dong cua so Google -
                    # cua so mo mai den khi user tu tay dong. Chi an thong
                    # bao cho xac minh (neu con mo).
                    self._hide_browser_wait_notice()
                    # 1.6.8.3 (user 11:15): tom tat dot CHI khi co file con phan chua dich / loi (moi file xong -> thong
                    # bao xong da noi ten + dang + thu muc; "Hoàn thành 1/1 · 0 · 0" la thua).
                    try:  # S10: mot dong thoi gian theo giai doan cuoi dot
                        from . import stage_timing as _st10
                        self.log(_st10.format_line())
                    except Exception:
                        pass
                    _bsum = self.t("batch_summary", x=_done_n, t=len(self.files), p=_part_n, e=_err_n) \
                        if (_part_n or _err_n) else ""
                    if _will_export or _hard:
                        # 1.6.8.3 N1/K2: chua co file -> chua hien tom tat (hien sau khi ghi xong / dong "Đã dừng").
                        self._deferred_batch = _bsum
                        self.batch_label.config(text="")
                    else:
                        self._deferred_batch = None
                        self.batch_label.config(text=_bsum)
                    # realfix D2 (F/P-F2): doan co ky hieu y khoa can kiem tra ->
                    # noi ro trong tom tat cuoi dot + thanh trang thai + nhat ky.
                    _rv_tot = sum(_page_review_n(p) for p in self.pages)
                    if _rv_tot:
                        _rv_txt = self.t("batch_symbol_review", n=_rv_tot)
                        try:
                            self.batch_label.config(text=self.batch_label.cget("text") + _rv_txt)
                        except tk.TclError:
                            pass
                        self.set_status(self.status_var.get() + _rv_txt)
                        self.log("⚑ " + self.t("log_symbol_review", n=_rv_tot))
                    self._refresh_tree()
                    # R2: user vua xac minh giua dot -> dot moi (resume)
                    # dich lai khoi loi thay vi hien bao cao giua chung.
                    if getattr(self, "_verify_restart_pending", False):
                        self._verify_restart_pending = False
                        self._start_job(resume=True, keep_done=True)  # FIXLIVE L1c
                    else:
                        # fix44: hop xac minh Google TRUOC bao cao (quy tac:
                        # bao NGAY khi Google can xac minh - truoc day bao cao
                        # modal hien truoc, nguoi dung chi thay "loi").
                        self._maybe_offer_verification()
                        # 1.6.8.3 N2: bao cao chat luong KHONG tu bat - chi mo khi bam nut "Báo cáo" (van ghi nhat ky).
                        self._show_report(silent=True)
                        # v1.6.6 (11:26/11:30): con trang chua dich do loi
                        # provider thi KHONG dung o day - hen gio tu dich
                        # tiep (sau cooldown / het quota). User bam Dung
                        # thi huy hen (xem _stop_job).
                        _failed_pages = sum(1 for p in self.pages if p.get("translate_error"))
                        if _hard:
                            self._finish_hard_stop()  # 1.6.8.3 K2: ghi file DA XONG het, 1 dong "Đã dừng…"
                        if not self.job_stop.is_set():
                            # SAVE: luong chinh "chon file -> Dich -> tu mo ban dich":
                            # dot xong -> ghi PDF giu bo cuc theo "Luu ban dich vao"
                            # (truoc day Dich KHONG ghi file PDF nao - AUDIT S5).
                            # 1.6.8.2 (UNDERSTAND §8): giao NGAY moi file da xong het trang - truoc day chi khi
                            # KHONG con trang loi nao trong ca dot (1 trang loi chan moi file). File con trang loi
                            # bi _after_job_outputs bo qua (trang thai loi) -> giao sau khi tu dich tiep xong.
                            self._after_job_outputs()
                        _office_left = any(p.get("office") and int(p.get("failed_paras") or 0) > 0
                                           and self._offline_bound_page(p) for p in self.pages)
                        if (_failed_pages or _office_left) and not self.job_stop.is_set() \
                                and self._packwait_check():
                            # FIXI-P (G3h H-2): moi trang loi chi dich OFFLINE duoc ma may
                            # THIEU bo -> khong hen "Se tu dich tiep luc ..." (khong co duong
                            # nao dich duoc); the cho tai bo + tu dich tiep khi tai xong.
                            # FIXJ-P2 (RS2): dot CHUA xong (con doan (3) chua dich) ->
                            # GIU tien do (paused_job.json - dinh dang co san, khong them
                            # truong moi; auto_resume=False: khong tu chay sau khoi dong lai)
                            # -> mo lai app suy ra lai the tu chinh cac trang (_packwait_restore).
                            self._save_resume_state()
                        elif _failed_pages and not self.job_stop.is_set():
                            self._schedule_auto_resume("job", _failed_pages)
                            self._ar_checkpoint(force=True)  # (D) hen dich lai -> khoi dong lai van tiep
                        elif not self.job_stop.is_set():
                            # Con trang dich OFFLINE -> hen tu dich lai online.
                            # FIXC (NEW-MAJOR-1): chi dem trang KHONG phai (3).
                            _off_pages = self._offline_upgradable_pages()
                            self._schedule_offline_upgrade("offline_job", _off_pages)
        except queue.Empty:
            pass
        # R2: giua dot, translator vua bao can xac minh Google (ke ca
        # 429) -> tam dung dot + mo hop NGAY, khong doi toi cuoi dot.
        self._check_mid_job_verification()
        self._keep_awake_tick()  # T5: giu / tha may thuc theo trang thai dot
        self._speed_tick()  # P5: Nhuong may / Toan luc (kiem 1 lan/giay)
        try:  # H1: nut xuat bat ngay khi co trang dich xong dau tien
            _en = "normal" if self._export_now_available() else "disabled"
            if str(self.btn_export_now.cget("state")) != _en:
                self.btn_export_now.configure(state=_en)
        except Exception:  # noqa: BLE001
            pass
        if not getattr(self, "_destroying", False):  # dang dong -> khong hen lai
            self._sync_wait_panel()
            self.after(200, self._poll_queue)

    def _run_job(self, files, opts, restored=None):
        restored = restored or {}
        # OCRV: 1 dot = 1 vong doi bo doc lai (thong bao 1 lan/loai, tat server o cuoi)
        ocr_vlm = _mod_if_loaded("ocr_vlm")  # 1.6.8.3: "Kỹ nhất" bo -> khong nap bo doc lai khi bat dau dot
        try:
            if ocr_vlm is not None:
                ocr_vlm.begin_job(self._vlm_notify)
        except Exception:  # noqa: BLE001
            ocr_vlm = None
        try:
            self._run_job_inner(files, opts, restored)
        finally:
            self._ar_unattended = False  # FIXF-P (G3e-M5): chi dung cho 1 dot tu dich tiep
            # FIXC (G3c NEW-MAJOR-1): ban do trang (3) giu lai chi co tac dung
            # trong dot nang cap vua chay - xoa de dot sau khong giu nham.
            self._offline_only_restore = None
            if ocr_vlm is not None:
                try:
                    ocr_vlm.end_job()
                except Exception:  # noqa: BLE001
                    pass
            # PERF G3: hen giai phong mo hinh sau 10 phut ranh (luong chinh).
            try:
                self.after(0, self._arm_idle_release)
            except Exception:  # noqa: BLE001
                pass

    def _run_job_inner(self, files, opts, restored):
        self._job_ran = True  # SAVE: "done" nay den tu 1 dot dich THAT -> duoc tu ghi ban dich
        self._office_pdf_noticed = False  # 1.6.8.1: "khong co Office" chi bao 1 lan / dot
        # RANGE: goi truc tiep (khong qua _start_job, vd test/script) -> khoang lay tu opts.
        if not isinstance(getattr(self, "_job_npages", None), dict) or getattr(self, "_job_opts", None) is not opts:
            self._job_npages = {}
            if "page_range" in (opts or {}):
                self._job_range_spec = str(opts.get("page_range") or "")
        try:
            self.job_queue.put(("stage", ("preparing", "", None)))
            total_pages = 0
            plan = []
            # FIXF-P (G3e-M5): PDF can mat khau KHONG hoi o buoc lap ke hoach (truoc
            # day: hop hoi ngay day, ca dot dung cho vo han khi vang nguoi) - xep
            # CUOI dot, hoi khi TOI file do (file khac dich truoc).
            _locked = []
            self._job_pw_skipped = []
            self._job_pw_stopped = None  # FIXG-P (G3f-M5-e)
            for f in files:
                # File hong / ma hoa / da bi xoa: BO QUA + ghi log,
                # khong duoc giet ca dot dich (cac file tot van chay).
                try:
                    if f.lower().endswith(".pdf"):
                        from . import pdf_password  # HARDEN G3

                        if pdf_password.needs_password(f):
                            _locked.append(f)
                            continue
                        pdf_password.unlock(f)  # file thuong: chi cai hook mo file
                        n = pdf_page_count(f)
                        # RANGE: chi tinh trang trong khoang (+ trang da xong).
                        self._job_npages[f] = n
                        _keep = {p.get("page_in_file", i) for i, p in enumerate(restored.get(f) or [])}
                        _sel = self._range_pages_for(f, n, _keep)
                        if _sel is not None and not _sel:
                            # file ngan hon khoang: khong co trang nao -> bo qua (da bao 1 dong)
                            self._job_npages.pop(f, None)
                            self.job_queue.put(("file_status", (f, FILE_STATUS_SKIPPED)))
                            continue
                        total_pages += n if _sel is None else len(_sel)
                        plan.append(("pdf", f, n))
                    elif f.lower().endswith(OFFICE_FILE_EXTS):
                        # 1.6.8.6: uoc luong trang Office (truoc tinh 1 trang
                        # cho ca file -> ngan sach/nhip/ETA sai voi file dai).
                        from .lane_b_extras import estimate_office_pages

                        _est = estimate_office_pages(f)
                        total_pages += _est
                        plan.append(("office", f, _est))
                    else:
                        total_pages += 1
                        plan.append(("img", f, 1))
                except Exception as e:
                    self.job_queue.put(
                        ("log", self.t("log_skip_file", name=os.path.basename(f),
                                       e=_safe_err(e, getattr(self, "_lang", "vi"))))
                    )
                    # File khong doc duoc: danh dau loi de hang doi hien do.
                    self.job_queue.put(("file_status", (f, FILE_STATUS_TRANSLATE_ERROR)))
            for f in _locked:  # FIXF-P (G3e-M5): so trang chua biet -> tinh tam 1
                total_pages += 1
                plan.append(("pdf_locked", f, 0))
            done = 0

            def _range_total():
                # RANGE: tong trang cua dot tinh lai (khoang doi duoc khi Tam dung)
                _t = 0
                for _k, _f, _n in plan:
                    if _k != "pdf":
                        _t += 1
                        continue
                    _kp = {p.get("page_in_file", i) for i, p in enumerate(restored.get(_f) or [])}
                    _s = self._range_pages_for(_f, _n, _kp)
                    _t += _n if _s is None else len(_s)
                return _t

            for kind, f, n in plan:
                if f in (getattr(self, "_skip_files", None) or set()):
                    continue  # 1.6.8.3 K3: file da bo khoi danh sach (✕) -> khong dich
                if kind == "pdf_locked":
                    # FIXF-P (G3e-M5): TOI file can mat khau -> hoi bay gio (co han).
                    _ul = self._unlock_deferred_pdf(f, restored)
                    if _ul is None:
                        continue
                    n, _sel0 = _ul
                    plan[plan.index(("pdf_locked", f, 0))] = ("pdf", f, n)
                    total_pages += (n if _sel0 is None else len(_sel0)) - 1
                    kind = "pdf"
                saved = restored.get(f) or []
                # RANGE: trang da xong tra theo SO TRANG (khoang co the khong bat dau tu 1)
                _saved_by = {}
                for _i, _p in enumerate(saved):
                    _saved_by.setdefault(_p.get("page_in_file", _i), _p)
                if kind != "pdf" and saved and not self.job_stop.is_set():
                    # final2: file Office/anh da xong o dot truoc -> giu nguyen.
                    self.pages.extend(saved[:1])
                    done += 1
                    self.job_queue.put(("progress", (done, total_pages, "translating",
                                                     os.path.basename(f), None)))
                    self.job_queue.put(("file_progress", (f, 1, 1, "translating")))
                    self.job_queue.put(("page", None))
                    self.job_queue.put(("file_status", (f, self._file_status_for(f))))
                    continue
                # FIXC (G3c NEW-MAJOR-1): file Office/anh dich o che do (3) "Chi
                # dich offline" -> giu nguyen khi hen nang cap dich lai dot.
                _oo = (getattr(self, "_offline_only_restore", None) or {}).get((f, None)) if kind != "pdf" else None
                if _oo is not None and not self.job_stop.is_set():
                    _sp = dict(_oo)
                    _sp["page_no"] = len(self.pages)
                    self.pages.append(_sp)
                    done += 1
                    self.job_queue.put(("progress", (done, total_pages, "translating",
                                                     os.path.basename(f), None)))
                    self.job_queue.put(("file_progress", (f, 1, 1, "translating")))
                    self.job_queue.put(("page", None))
                    self.job_queue.put(("file_status", (f, self._file_status_for(f))))
                    continue
                if kind != "pdf" and not self.job_stop.is_set():
                    # final2: dong hang doi hien "Dang dich" NGAY khi file bat
                    # dau (truoc day Office/anh giu "Cho dich" toi luc xong).
                    self.job_queue.put(("file_status", (f, FILE_STATUS_TRANSLATING)))
                    self.job_queue.put(("file_progress", (f, 0, 1, "translating")))
                if kind == "pdf":
                    _processed = set()
                    # LD-D11 (G-29): nguoi dung LUU DE file nguon trong luc dang dich -> truoc day cac trang
                    # sau lay tu ban MOI, trang truoc tu ban CU (ban dich lan 2 phien ban). Nay: thay chu ky
                    # file (kich thuoc + gio sua) doi -> bo cac trang da lam cua file nay, dich lai tu dau
                    # theo ban moi (bo nho dich giu doan khong doi -> khong gui Google lai). Toi da 3 lan.
                    def _src_sig(_p=f):
                        try:
                            _st = os.stat(_p)
                            return (_st.st_size, _st.st_mtime_ns)
                        except OSError:
                            return None

                    _sig0 = _src_sig()
                    _src_restarts = 0
                    while True:
                        if self.job_stop.is_set() or f in (getattr(self, "_skip_files", None) or set()):
                            break  # 1.6.8.3 K3: ✕ giua chung -> dung RIENG file nay sau trang dang lam
                        _sig = _src_sig() if _sig0 else None
                        if _sig and _sig != _sig0 and _src_restarts < 3:
                            _src_restarts += 1
                            _sig0 = _sig
                            _mine = [p for p in self.pages if p.get("source") == f]
                            if _mine:
                                self.pages[:] = [p for p in self.pages if p.get("source") != f]
                                for _i, _p in enumerate(self.pages):
                                    _p["page_no"] = _i
                            done -= len(_mine)
                            try:
                                _n2 = pdf_page_count(f)
                            except Exception:  # noqa: BLE001 - file dang ghi do: giu so trang cu
                                _n2 = n
                            total_pages += _n2 - n
                            n = _n2
                            _processed = set()
                            _saved_by = {}
                            self.job_queue.put(("log", self.t("log_src_changed_restart", f=os.path.basename(f))))
                            self.job_queue.put(("page", None))
                            continue
                        # RANGE: trang ke tiep CHUA xu ly trong khoang DANG chon (doi khi
                        # Tam dung -> trang moi them truoc vi tri hien tai cung duoc dich).
                        _sel = self._range_pages_for(f, n, _saved_by.keys())
                        _order = range(n) if _sel is None else sorted(_sel)
                        pg = next((p for p in _order if p not in _processed), None)
                        if pg is None:
                            break
                        _processed.add(pg)
                        if _sel is not None:
                            total_pages = _range_total()
                        # FIXC (G3c NEW-MAJOR-1): trang dich o che do (3) "Chi
                        # dich offline" -> giu nguyen khi hen nang cap dich lai dot.
                        _oo = (getattr(self, "_offline_only_restore", None) or {}).get((f, pg))
                        if _oo is not None:
                            _sp = dict(_oo)
                            _sp["page_no"] = len(self.pages)
                            self.pages.append(_sp)
                            done += 1
                            self.job_queue.put(("progress", (done, total_pages, "translating",
                                                             f"{os.path.basename(f)} • {pg + 1}/{n}", None)))
                            self.job_queue.put(("file_progress", (f, len(_processed), n if _sel is None else len(_sel),
                                                                  "translating")))
                            self.job_queue.put(("page", None))
                            continue
                        if pg in _saved_by and not _saved_by[pg].get("ocr_vlm_incomplete"):
                            # final2: trang da XONG o dot truoc (tam dung / tat
                            # app) -> lay lai nguyen, khong OCR/dich lai.
                            # OCRV: trang bi Dung GIUA luc doc lai (Kỹ nhất) -> doc lai.
                            _sp = dict(_saved_by[pg])
                            _sp["page_no"] = len(self.pages)
                            self.pages.append(_sp)
                            done += 1
                            self.job_queue.put(("progress", (done, total_pages, "translating",
                                                             f"{os.path.basename(f)} • {pg + 1}/{n}", None)))
                            self.job_queue.put(("file_progress", (f, len(_processed), n if _sel is None else len(_sel),
                                                                  "translating")))
                            # final3: trang lay lai cung hien NGAY trong bang trang.
                            self.job_queue.put(("page", None))
                            continue
                        # R2: diem dung an toan giua cac trang - Google
                        # doi xac minh thi tam dung dot tai day.
                        self._pause_point()
                        if self.job_stop.is_set():
                            break
                        # final2: dong hang doi hien "Dang dich" + thanh rieng
                        # pg/n NGAY khi trang bat dau (khong doi trang xong).
                        self.job_queue.put(("file_progress", (f, len(_processed) - 1,
                                                              n if _sel is None else len(_sel), "translating")))
                        # 1.6.8.4 dong lo day xuyen trang: trang ke tiep chua
                        # xu ly (de lay truoc van xuoi trang sau gop chung lo
                        # voi trang nay; chi trang co lop chu, khong OCR truoc).
                        self._lookahead_next_pg = next(
                            (p for p in _order if p not in _processed and p not in _saved_by), None)
                        # S3 (1.6.8.6): trong luc cho nhip Google cua trang
                        # nay, chuan bi CPU trang ke (trich text/do scan vao
                        # nho dem) - khong goi Google/Lens, khong doi thu tu.
                        try:
                            from .google_batch import GOOGLE_PACE as _gp_s3
                            from .pdf_tools import prepare_page as _prep_s3

                            _nx = self._lookahead_next_pg
                            _gp_s3.prepare = (
                                (lambda _f=f, _p=_nx: _prep_s3(_f, _p))
                                if _nx is not None else None)
                        except Exception:  # noqa: BLE001
                            pass
                        # 1.6.8.8 toc do: chuan bi trang ke o luong
                        # nen (text/scan/render + Lens trang scan vao
                        # nho dem) trong luc trang nay cho/dap Google.
                        # Khong goi Google o luong nen, Lens van theo
                        # khoa nhip rieng, dau ra khong doi.
                        self._overlap_prepare_next(
                            f, self._lookahead_next_pg,
                            self._opts_for_file(opts, f))
                        self._process_pdf_page(f, pg, self._opts_for_file(opts, f), n)
                        done += 1
                        self.job_queue.put(
                            (
                                "progress",
                                (
                                    done,
                                    total_pages,
                                    "translating",
                                    f"{os.path.basename(f)} • {pg + 1}/{n}",
                                    None,
                                ),
                            )
                        )
                        self.job_queue.put(("file_progress", (f, len(_processed), n if _sel is None else len(_sel),
                                                              "translating")))
                        self.job_queue.put(("page", None))
                        self._slow_pace_after_page(done, total_pages)
                    # S1-full: tieu thu phan cua so doan phu con lai cua file
                    # vao TM ben truoc khi sang pha ghi (pha ghi 0 luot goi).
                    try:
                        if not self.job_stop.is_set():
                            _wc = getattr(self.translator, "window_consume", None)
                            if callable(_wc):
                                _wc()
                    except Exception:  # noqa: BLE001
                        pass
                    # Xong 1 file PDF: chot trang thai tong hop cua no.
                    self.job_queue.put(("file_status", (f, self._file_status_for(f))))
                elif kind == "office":
                    if self.job_stop.is_set():
                        break
                    self._pause_point()
                    if self.job_stop.is_set():
                        break
                    self._process_office_file(f, self._opts_for_file(opts, f))
                    self._slow_pace_after_page(done + max(1, n), total_pages)
                    done += max(1, n)
                    self.job_queue.put(
                        (
                            "progress",
                            (done, total_pages, "translating", os.path.basename(f), None),
                        )
                    )
                    self.job_queue.put(("file_progress", (f, 1, 1, "translating")))
                    self.job_queue.put(("page", None))
                    self.job_queue.put(("file_status", (f, self._file_status_for(f))))
                else:
                    if self.job_stop.is_set():
                        break
                    self._pause_point()
                    if self.job_stop.is_set():
                        break
                    self._process_image_file(f, self._opts_for_file(opts, f))
                    self._slow_pace_after_page(done + 1, total_pages)
                    done += 1
                    self.job_queue.put(
                        (
                            "progress",
                            (done, total_pages, "translating", os.path.basename(f), None),
                        )
                    )
                    self.job_queue.put(("file_progress", (f, 1, 1, "translating")))
                    self.job_queue.put(("page", None))
                    self.job_queue.put(("file_status", (f, self._file_status_for(f))))
            self.job_queue.put(("done", None))
        except Exception as e:
            # GUARD G2: truoc day loi bat ngo chi thanh 1 dong nhat ky roi dot bi
            # xu ly nhu XONG (xoa paused_job.json, co the hien "100%"). Gio: ghi
            # log day du + dot vao TAM DUNG (luu tien do, "Tiep tuc dich").
            _crashed = False
            if not isinstance(e, (JobStopped, _OnlineWaitStopped)) and not self.job_stop.is_set():
                try:
                    from . import crash_guard

                    _crashed = crash_guard.job_crashed(self, e) is not None
                except Exception:  # noqa: BLE001
                    _crashed = False
            if not _crashed and not (isinstance(e, (JobStopped, _OnlineWaitStopped)) or self.job_stop.is_set()):
                self.job_queue.put(("log", self.t("log_error", e=_safe_err(e))))
            elif not _crashed:
                # 1.6.8.3 K2: dung theo lenh user -> khong phai loi, khong "LỖI:" (1 dong ghi file log de tra lai).
                _ui_file_log(f"I-JOB-STOPPED: {type(e).__name__}")
            self.job_queue.put(("done", None))

    def _overlap_prepare_next(self, path, next_pg, opts):
        if next_pg is None or self.job_stop.is_set():
            return
        ov = getattr(self, "_overlap", None)
        if ov is None:
            from .pipeline_overlap import Overlap
            ov = self._overlap = Overlap()
        key = (path, int(next_pg))

        def prepare():
            from .pdf_tools import prepare_page
            prepare_page(path, next_pg)
            # Trang scan + Lens: doc truoc vao nho dem OCR (dung ham
            # trang ke se goi, ket qua memo theo anh+ngon ngu+cai dat).
            try:
                if str(opts.get("ocr_engine") or "auto") == "off":
                    return
                text = pdf_page_text(path, next_pg)
                needs, _why = decide_page_ocr(
                    text, opts,
                    has_scan_image=pdf_page_has_scan_image(path, next_pg),
                    visible_char_count=pdf_page_visible_chars(path, next_pg))
                if not needs or self.job_stop.is_set():
                    return
                img = pdf_render_page(
                    path, next_pg,
                    dpi=scan_ocr_dpi_path(path, next_pg,
                                          int(opts.get("ocr_dpi", 300))))
                from .ocr_lens import page_key as _lens_key
                with _lens_key((path, next_pg)):
                    if _ocr_memo(img, opts["src_lang"], opts,
                                 self.tesseract_cmd) is None:
                        ocr_page(img, opts["src_lang"], opts,
                                 self.tesseract_cmd)
            except Exception:  # noqa: BLE001 - chuan bi loi thi trang ke lam nhu cu
                pass

        ov.submit(key, prepare)

    def _process_pdf_page(self, path, pg, opts, total_pages=None):
        src = opts["src_lang"]
        n = total_pages or 1
        page = {
            "page_no": len(self.pages),
            "file": os.path.basename(path),
            "source": path,
            "page_in_file": pg,
            "orig": "",
            "trans": "",
            "ocr_conf": 0,
            "reviewed": False,
            "warnings": [],
            "low_words": [],
            "image": "",
        }
        # A-08: dung chung decide_page_ocr() voi duong xuat PDF (khong
        # tu so nguong rieng) - che do "off" thi khong OCR trang nao,
        # "forced" thi OCR ca trang da co text, "auto" thi OCR khi
        # trang co it hon 40 ky tu VA co anh scan phu kin trang
        # (trang text ngan co hinh nho thi giu duong text - A-16, A5).
        _ov = getattr(self, "_overlap", None)
        if _ov is not None:
            _ov.wait((path, int(pg)), timeout=180)
        _page_text = pdf_page_text(path, pg)
        if not _page_text.strip() and pdf_page_is_blank(path, pg):
            # Trang trang that su (khong chu/anh/net ve): khong co gi de
            # OCR hay dich -> danh dau 'blank' = da xong, khong OCR (OCR
            # se cho canh bao 'do tin cay 0%' gia lam ca file bi bao chua
            # xong - loi CI run #27).
            page["blank"] = True
            page["ocr_conf"] = None  # FIXH-P (G-6): khong OCR -> khong co do tin cay
            page["no_ocr"] = True
            self.pages.append(page)
            return
        _needs_ocr, _ocr_reason = decide_page_ocr(
            _page_text, opts, has_scan_image=pdf_page_has_scan_image(path, pg),
            visible_char_count=pdf_page_visible_chars(path, pg),  # PMT-8b: lop OCR an cu
        )
        if _needs_ocr:
            # Trang scan: bao file dang OCR (A-15); loi OCR thi danh dau
            # ocr_error de bang trang/bang file hien do, khong chi warning.
            self.job_queue.put(("file_status", (path, FILE_STATUS_OCR)))
            # A-22: stage OCR + bo dem tung file truoc khi OCR trang nay.
            self.job_queue.put(("file_progress", (path, pg, n, "ocr")))
            # 1.6.8.3 N8: noi DUNG ai dang lam: "Lens đang đọc trang x/y" (Chi Lens) / "Đang nhận dạng chữ" (may).
            self.job_queue.put(("stage", (self._ocr_stage_key(), self.t("stage_page_of", f=os.path.basename(path),
                                                                         p=pg + 1, n=n), None)))
            try:
                img = pdf_render_page(path, pg, dpi=scan_ocr_dpi_path(path, pg, int(opts.get("ocr_dpi", 300))))
                self._vlm_page_label(f"{pg + 1} ({os.path.basename(path)})")
                from .ocr_lens import page_key as _lens_key  # 1.6.8 B1: luc xuat dung lai, khong gui lan 2

                with _lens_key((path, pg)):
                    res = _ocr_memo(img, src, opts, self.tesseract_cmd) or ocr_page(img, src, opts, self.tesseract_cmd)
                page["orig"] = res["text"]
                page["ocr_conf"] = res["avg_conf"]
                page["low_words"] = res["low_conf_words"]
                page["warnings"].extend(res["warnings"])
                _ocr_meta(page, res, img)
                self.job_queue.put(
                    (
                        "log",
                        self.t(
                            "log_ocr_page",
                            p=pg + 1,
                            e=res["engine"],
                            c=res["columns"],
                            cf=res["avg_conf"],
                            steps="; ".join(res["prep"]["steps"]),
                        ),
                    )
                )
            except Exception as e:
                page["ocr_error"] = True
                page["warnings"].append(self.t("warn_ocr_scan", e=_safe_err(e, self._lang)))
                self.job_queue.put(("log", self.t("log_ocr_scan_error", p=pg + 1, e=_safe_err(e, self._lang))))
        else:
            self.job_queue.put(("file_status", (path, FILE_STATUS_TRANSLATING)))
            # A-22: stage phan tich bo cuc + bo dem tung file.
            self.job_queue.put(("file_progress", (path, pg, n, "layout")))
            self.job_queue.put(("stage", ("layout", os.path.basename(path), None)))
            # FIXT (cong PC that 2026-11-30): DOAN theo khoi chu (truoc day get_text
            # 'text' khong co dong trong giua doan -> ca trang = 1 doan, 1 gia tri lech
            # la bo ca trang). Loi doc khoi -> lui ve chu tho nhu cu.
            try:
                page["orig"] = pdf_page_paragraphs(path, pg) or _page_text
            except Exception:  # noqa: BLE001
                page["orig"] = _page_text
            # 1.6.8 C5/N10: cap (tu phang, tu co chi so) cho ban xuat chu thuong (chi them thong tin)
            try:
                from .script_text import pdf_page_pairs as _spp

                _sc = _spp(path, pg)
                if _sc:
                    page["scripts"] = _sc
            except Exception:  # noqa: BLE001
                pass
            # FIXH-P (G3g G-6): trang co lop chu KHONG qua OCR -> khong co do tin
            # cay OCR (truoc day 100.0 gia -> "100% XUẤT SẮC" cho file chua OCR).
            page["ocr_conf"] = None
            page["no_ocr"] = True
        if page["orig"].strip():
            # 1.6.8.4 dong lo day xuyen trang + 1.6.9.3 gom lo theo
            # chuong: van xuoi dai (>=200 ky tu) cua cac trang lop chu
            # ke tiep trong cung chuong lay truoc chung, toi da 4 trang /
            # ~9.600 ky tu (2 lo day) de lo day hon, it luot hon; dung
            # o trang scan, dau chuong moi, hoac khi user dung. Chi lay
            # truoc: thu tu doan + kiem tra tung doan khong doi, dau ra
            # giong het; doan da cache khong bao gio gui lai.
            try:
                _next_pg = getattr(self, "_lookahead_next_pg", None)
                if page.get("no_ocr") and _next_pg is not None and not self.job_stop.is_set():
                    _cur_paras = [x for x in re.split(r"\n\s*\n", page["orig"]) if x.strip()]
                    _next_prose = []
                    _ahead_chars = sum(len(x) for x in _cur_paras)
                    for _apg in range(_next_pg, _next_pg + 4):
                        if _ahead_chars >= 9600 or self.job_stop.is_set():
                            break
                        _atext = pdf_page_text(path, _apg)
                        if not _atext.strip():
                            break
                        _aocr, _ = decide_page_ocr(
                            _atext, opts,
                            has_scan_image=pdf_page_has_scan_image(path, _apg),
                            visible_char_count=pdf_page_visible_chars(path, _apg))
                        if _aocr:
                            break
                        if _apg > _next_pg and re.match(
                                r"\s*(chapter|chuong|chương)\s+\d+",
                                _atext, re.I):
                            break  # dau chuong moi: khong gom qua chuong
                        _aorig = pdf_page_paragraphs(path, _apg) or _atext
                        _apro = [x for x in re.split(r"\n\s*\n", _aorig)
                                 if len(x.strip()) >= 200]
                        _next_prose.extend(_apro)
                        _ahead_chars += sum(len(x) for x in _apro)
                    if _cur_paras and _next_prose:
                        _src_la = opts["src_lang"]
                        if _src_la == "auto":
                            _hint = getattr(self.translator, "last_src_lang", None)
                            if isinstance(_hint, str) and _hint and _hint != "auto":
                                _src_la = _hint
                        self.translator.prefetch_google(
                            _cur_paras + _next_prose, _src_la, opts["dst_lang"],
                            dict(opts.get("glossary", {})), opts["specialty"])
            except Exception:  # noqa: BLE001 - lay truoc chi la toi uu
                pass
            self._translate_page_data(page, opts)
            if page.get("no_ocr"):
                self._discover_aux(path, pg, opts)
        self.pages.append(page)

    def _discover_aux(self, path, pg, opts):
        """S1-full: phat hien doan phu (chu trong hinh + muc luc) NGAY trong
        pha dich, cung ham liet ke voi pha ghi (pdf_translate.enumerate_*),
        gom vao cua so miss chung; du ~1 lo day thi tieu thu vao TM ben.
        Pha ghi sau do chi hit cache (0 luot Google/Lens cho cac doan nay).
        Chi trang co lop chu (trang scan khong ve lai hinh rieng). Loi bat
        ky -> bo qua, pha ghi lam nhu cu. Khong chay khi user da bam Dung."""
        try:
            if self.job_stop.is_set() or not opts.get("picture_text_redraw", True):
                return
            tr = self.translator
            wq = getattr(tr, "window_queue", None)
            if not callable(wq):
                return
            from .pdf_translate import enumerate_pdf_picture_lines, enumerate_toc_titles

            lines = enumerate_pdf_picture_lines(path, pg, opts)
            toc_done = getattr(self, "_aux_toc_done", None)
            if toc_done is None:
                toc_done = self._aux_toc_done = set()
            if path not in toc_done:
                toc_done.add(path)
                lines = lines + enumerate_toc_titles(path, opts)
            if lines:
                wq(lines, opts["src_lang"], opts["dst_lang"],
                   dict(opts.get("glossary", {})), opts["specialty"],
                   flush_chars=10 ** 9)  # khong tu flush: tieu thu ben o duoi
            win = getattr(tr, "_miss_window", None) or []
            if sum(len(p) for p, *_r in win) >= 4400:  # 1.6.8.8 lo day hon
                wc = getattr(tr, "window_consume", None)
                if callable(wc):
                    wc()
        except Exception:  # noqa: BLE001 - phat hien chi la toi uu
            pass

    def _office_report_text(self, rep):
        """FIXB (G3b MAJOR-7): tom tat file Office theo NGON NGU GIAO DIEN (truoc day
        office.format_office_report in chuoi tieng Viet khong dau ca o en/fr);
        canh bao qua _user_warn (dung mau warn_i18n, khong ma loi tho)."""
        kind = {"docx": "Word", "xlsx": "Excel", "pptx": "PowerPoint"}.get(rep.get("kind"), rep.get("kind"))
        lines = [
            self.t("office_rep_file", kind=kind, name=rep.get("file", "")),
            self.t("office_rep_counts", t=rep.get("translated", 0), s=rep.get("skipped", 0)),
        ]
        warns = list(rep.get("warnings") or [])
        if warns:
            lines.append(self.t("office_rep_warns", n=len(warns)))
            lines += ["  - " + self._user_warn(w) for w in warns[:10]]
        # 1.6.9.2: liet ke tung khung PowerPoint tran/vang + phan
        # chua dich (khong chi dem tong) ngay trong bao cao file.
        _ov = rep.get("pptx_overflow_1692") or {}
        for _it in _ov.get("items") or []:
            if _it.get("action") in ("yellow", "no_box", "preexisting"):
                lines.append("  - " + str(_it.get("reason_vi") or ""))
        _part = rep.get("partial_1692") or {}
        if _part:
            lines.append("  - " + str(_part.get("summary_vi") or ""))
        return "\n".join(lines)

    def _office_lang(self, opts):
        """FIXJ-P (M-1): ngon ngu goc that translator dung cho file Office (khi 'auto')."""
        if (opts or {}).get("src_lang") != "auto":
            return None
        _lg = getattr(self.translator, "last_src_lang", None)
        return _lg if isinstance(_lg, str) and _lg and _lg != "auto" else None

    def _office_1692_wrap(self, path):
        """1.6.9.2: neu user da chon dich uu tien 1 phan file nay ->
        boc translator (phan con lai khong gui dich, giu goc).
        Tra (translator_dung, plan|None, proxy|None)."""
        try:
            from . import core1692_b as _c1692
            from . import job_plan1688 as _jp

            entry = _jp.partial_priority_for(config.BASE_DIR, path)
            if not entry:
                return self.translator, None, None
            units = _c1692.list_units(path)
            plan = _c1692.plan_partial(units, entry.get("selected") or [])
            if not plan["selected"] or not plan["deferred"]:
                return self.translator, None, None
            proxy = _c1692.PriorityTranslator(self.translator, plan)
            return proxy, plan, proxy
        except Exception:  # noqa: BLE001 - loi thi dich ca file nhu cu
            return self.translator, None, None

    def _office_1692_finish(self, path, dst, rep, plan=None, proxy=None):
        """1.6.9.2 sau khi ghi file Office: PowerPoint kiem tran
        tung khung (thu nho/xuong dong trong khung goc, tran het
        muc thi vang + liet ke tung trang/khung, gom ghi chu); dich
        uu tien thi to vang phan chua dich + dem, sua so da dich
        cho trung thuc, ghi phan da xong de dich tiep khong dich
        lai. Loi o buoc nay khong hong file dich."""
        try:
            from . import core1692_b as _c1692
            from . import job_plan1688 as _jp

            if plan is not None and proxy is not None:
                stats = dict(proxy.stats1692)
                rep["partial_deferred_blocks"] = int(
                    stats.get("deferred") or 0)
                rep["translated"] = max(
                    0, int(rep.get("translated") or 0)
                    - int(stats.get("deferred") or 0))
                rep["translated_blocks"] = rep["translated"]
                _c1692.mark_deferred_yellow(dst, plan, rep)
                _jp.mark_partial_done(config.BASE_DIR, path,
                                      plan["selected"])
            if str(dst).lower().endswith(".pptx"):
                _c1692.fit_pptx_overflow(path, dst, rep)
        except Exception as e:  # noqa: BLE001
            rep.setdefault("warnings", []).append(
                "Chưa kiểm được tràn khung/phần chưa dịch "
                f"({type(e).__name__}); file dịch giữ nguyên, hãy "
                "soát bằng mắt.")
        return rep

    def _process_office_file(self, path, opts):
        """Dich file Office (DOCX/XLSX/PPTX) giu nguyen dinh dang.
        File dich luu canh file goc voi hau to -vi; loi thi ghi log
        va di tiep chu khong dung ca dot."""
        from .office import office_output_path, translate_office

        # SAVE (AUDIT S3): truoc day vao thu muc exports cua app va GHI DE file
        # cu. Gio: theo "Luu ban dich vao" (kiem ghi duoc + lui + bao) va ten
        # moi khong trung ((2), (3)...).
        # Dot TU dich tiep / nang cap cua CUNG dot (resume) -> ghi lai dung file
        # app vua ghi cho file nay, CHI KHI file do chua bi user sua/xoa (so
        # mtime+co); khong thi ten moi (khong ghi de).
        _prev = (getattr(self, "_auto_exported", None) or {}).get(path)
        _st = (getattr(self, "_written_stat", None) or {}).get(_prev)
        if getattr(self, "_job_is_resume", False) and _prev and _st and _file_stat(_prev) == _st:
            dst, _snote = _prev, None
        else:
            from .office_pdf import legacy_target_ext

            # B6: .doc/.xls/.ppt -> ban dich dang MOI (.docx/.xlsx/.pptx), cung ho (R0)
            dst, _snote = self._plan_output(path, ext=legacy_target_ext(path), from_thread=True)
        if dst is None:
            dst = office_output_path(path, "")  # chi de bao loi ro (khong ghi gi)
            raise_nowhere = True
        else:
            raise_nowhere = False
        # A-22: stage dich + bo dem tung file (Office tinh 1 trang).
        self.job_queue.put(("file_progress", (path, 0, 1, "translating")))
        self.job_queue.put(("stage", ("translating", os.path.basename(path), None)))
        try:
            self.translator.last_src_lang = None
        except Exception:  # noqa: BLE001
            pass
        try:
            if raise_nowhere:
                raise OSError(self.t("save_nowhere_short"))
            # 1.6.8.6: nghi nhip cham ngay trong 1 file Office dai.
            self.translator.office_slow_rest = True
            _tr1692, _plan1692, _proxy1692 = self._office_1692_wrap(path)
            try:
                rep = translate_office(path, dst, _tr1692, opts)
            finally:
                self.translator.office_slow_rest = False
            rep = self._office_1692_finish(path, dst, rep,
                                           _plan1692, _proxy1692)
            self._output_paths[path] = dst  # SAVE: nut Mo file / Mo thu muc
            self._job_outputs.append(dst)
            if getattr(self, "_auto_exported", None) is None:
                self._auto_exported = {}
            self._auto_exported[path] = dst
            if getattr(self, "_written_stat", None) is None:
                self._written_stat = {}
            self._written_stat[dst] = _file_stat(dst)
            self.pages.append(
                {
                    "page_no": len(self.pages),
                    "file": os.path.basename(path),
                    "source": path,
                    "page_in_file": None,
                    "orig": self.t("page_office_done", name=os.path.basename(path)),
                    "trans": self._office_report_text(rep)
                    + "\n"
                    + self.t("page_office_saved", path=dst),
                    "ocr_conf": None,  # FIXH-P (G-6): file Office khong qua OCR
                    "no_ocr": True,
                    "office": True,
                    # FIXI-P2 (G3h H-3): 'trans' cua trang Office la CAU TOM TAT -> bao
                    # cao chat luong tinh do bao phu theo ky tu goc that cua file
                    # (doan dich/ghi loi = chua dich) + dem doan that bai.
                    "office_src_chars": int(rep.get("src_chars") or 0),
                    "office_ok_chars": int(rep.get("ok_chars") or 0),
                    "failed_paras": int(rep.get("failed_blocks") or 0),
                    "failure_reasons": dict(rep.get("failure_reasons") or {}),
                    "offline_missing": bool(rep.get("offline_missing")),
                    "reviewed": False,
                    "warnings": list(rep["warnings"]),
                    "offline": rep.get("offline_blocks", 0),
                    # FIXC (G3c NEW-MAJOR-1) / FIXM: file Office co doan dich OFFLINE
                    # o che do (3) -> giu nguyen, khong tu dich lai online khi hen gio.
                    "offline_only_mode": bool(rep.get("mode3_offline_file")),
                    "lang": self._office_lang(opts),  # FIXJ-P (M-1)
                    "low_words": [],
                    "image": "",
                }
            )
            self.job_queue.put(("log", self.t("log_office_done", path=dst)))
            self._office_extra_pdf(path, dst)
        except Exception as e:
            self.job_queue.put(
                ("log", self.t("log_office_error", name=os.path.basename(path), e=_safe_err(e)))
            )
            self.pages.append(
                {
                    "page_no": len(self.pages),
                    "file": os.path.basename(path),
                    "source": path,
                    "page_in_file": None,
                    "orig": self.t("page_office_file", name=os.path.basename(path)),
                    "trans": self.t("page_office_error", e=_safe_err(e)),
                    "ocr_conf": None,  # FIXH-P (G-6)
                    "no_ocr": True,
                    "office": True,  # FIXI-P2 (H-3/H-4): trang Office (ca file loi)
                    "reviewed": False,
                    "warnings": [_safe_err(e)],  # FIXJ-P (I-6): khong cau tho / duong dan
                    "translate_error": True,
                    "lang": self._office_lang(opts),  # FIXJ-P (M-1)
                    "low_words": [],
                    "image": "",
                }
            )

    def _office_extra_pdf(self, src, dst, want=None):
        """1.6.8.2 "Xuất ra:" cho file Office da dich (chup lua chon Office NGAY buoc nay, hoac want truyen vao khi
        lam them sau): "Như gốc" -> khong lam gi; "PDF tìm kiếm được" / "Như gốc + PDF" -> PDF bang Office tren
        may. Chi PDF + PDF dat -> file Office dich chuyen vao cache app (doi y sau lay lai, khong dich lai).
        Khong co Office / loi -> VAN giao file Office (khong mat ban dich) + 1 dong ly do. Tra duong PDF|None."""
        rec = self._made_rec(src, "office")
        in_job = want is None
        if want is None:
            want = wanted_formats(self.settings, "office")
            rec["have"].add("same")
            rec["files"]["same"] = dst
            rec["office_file"] = dst
        rec["tried"] |= set(want)
        if "pdf" not in want or not os.path.exists(dst):
            return None
        info = None
        try:
            from . import office_pdf as _opdf
            from . import save_open

            if not _opdf.supported_ext(dst):
                return None
            if not _opdf.office_installed(dst):
                # 1.6.8.3 N5: noi trong DONG KET QUA (khong chi nhat ky) - moi file Office thieu ban PDF duoc dem.
                _fn = getattr(self, "_finish_office_missing", None)
                if _fn is None:
                    _fn = self._finish_office_missing = set()
                _fn.add(src)
                _notes = getattr(self, "_finish_notes", None)
                if _notes is None:
                    _notes = self._finish_notes = []
                _txt = self.t("finish_no_office", n=len(_fn))
                _notes[:] = [x for x in _notes if not x.startswith(self.t("finish_no_office_head"))] + [_txt]
                if not getattr(self, "_office_pdf_noticed", False):
                    self._office_pdf_noticed = True
                    self.job_queue.put(("log", "ⓘ " + self.t("log_office_pdf_no_office")))
                return None
            # FIXLIVE L1c (UNDERSTAND §17-L1c): dot tu dich tiep / nang cap cua CUNG dot -> ghi lai DUNG file PDF app vua
            # giao cho file nay (chua bi user sua/xoa: so mtime+co) - truoc day luon ten moi -> trung "<ten>-vi (2).pdf".
            _pp = (getattr(self, "_office_pdf_prev", None) or {}).get(src)
            _ps = (getattr(self, "_written_stat", None) or {}).get(_pp) if _pp else None
            _reuse = bool(in_job and getattr(self, "_job_is_resume", False) and _pp and _ps and _file_stat(_pp) == _ps)
            if _reuse:
                pdf = _pp
            else:
                pdf, _n = self._plan_output(src, ext=".pdf", from_thread=True)
            if pdf is None:
                return None
            self.job_queue.put(("stage", ("saving", os.path.basename(pdf), None)))
            try:
                import time as _time

                _t0 = _time.monotonic()
                st, info = _opdf.export_pdf(dst, pdf, overwrite=_reuse)
                if _reuse and st != "ok" and info == "locked":
                    # file PDF cu dang mo (vd trinh doc PDF) -> khong ghi de duoc -> ten moi nhu truoc (khong mat ban dich)
                    pdf2, _n = self._plan_output(src, ext=".pdf", from_thread=True)
                    if pdf2 is not None:
                        try:
                            st, info = _opdf.export_pdf(dst, pdf2)
                        finally:
                            save_open.release(pdf2)
                _sec = _time.monotonic() - _t0
            finally:
                save_open.release(pdf)
            if st == "ok":
                self.job_queue.put(("log", self.t("log_office_pdf_done", path=info)))
                try:  # FIXLIVE L1c: nho file PDF da giao (+ mtime/co) de dot tu dich tiep ghi lai dung file nay
                    if getattr(self, "_office_pdf_prev", None) is None:
                        self._office_pdf_prev = {}
                    if getattr(self, "_written_stat", None) is None:
                        self._written_stat = {}
                    self._office_pdf_prev[src] = info
                    self._written_stat[info] = _file_stat(info)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    from . import silent_log as _sl

                    _sl.note("office_pdf.time", f"{os.path.basename(dst)} {_sec:.1f}s")
                except Exception:  # noqa: BLE001
                    pass
                rec["have"].add("pdf")
                rec["files"]["pdf"] = info
                self._job_outputs.append(info)
                self._deliv_src_map()[os.path.normcase(os.path.abspath(info))] = src
                self._deliv_src_map()[os.path.normcase(os.path.abspath(dst))] = src
                try:
                    from .online_policy import PendingUpgrades

                    PendingUpgrades().attach_extra_pdf(dst, info)
                except Exception:  # noqa: BLE001
                    pass
                if in_job and "same" not in want and rec.get("office_file") == dst and dst in self._job_outputs:
                    # Chi PDF: file Office dich KHONG giao -> giu o cache app (doi y "Như gốc" sau: lay lai ngay)
                    import shutil

                    cd = self._cache_out_dir("office_only")
                    keep = os.path.join(cd, os.path.basename(dst))
                    try:
                        shutil.move(dst, keep)
                        rec["office_file"] = keep
                        rec["have"].discard("same")
                        rec["files"].pop("same", None)
                        self._job_outputs = [x for x in self._job_outputs if x != dst]
                        self._output_paths[src] = info
                    except OSError:
                        pass  # khong chuyen duoc -> de nguyen file Office (thua 1 file, khong mat gi)
                return info
            self.job_queue.put(("log", "⚠ " + self.t("log_office_pdf_failed", name=os.path.basename(dst))))
        except Exception:  # noqa: BLE001 - buoc phu: khong bao gio lam hong dot dich
            self.job_queue.put(("log", "⚠ " + self.t("log_office_pdf_failed", name=os.path.basename(dst))))
        return None

    def _process_image_file(self, path, opts):
        src = opts["src_lang"]
        # 1.6.9.1: anh 2 trang tach 2 muc; trang trang/trung bo qua
        # Lens/Google kem ly do, van co muc trang trong danh sach.
        try:
            _img0 = load_image(path)
        except Exception:
            _img0 = None
        _subs = [(_img0, "")]
        if _img0 is not None:
            try:
                from .core1691_b import split_two_page as _split2

                _l, _r, _rep2 = _split2(_img0)
                if _l is not None and _r is not None:
                    _subs = [(_l, " (trang trái)"), (_r, " (trang phải)")]
            except Exception:  # noqa: BLE001 - khong chac -> 1 trang
                pass
        self.job_queue.put(("file_progress", (path, 0, len(_subs), "ocr")))
        self.job_queue.put(("stage", (self._ocr_stage_key(), os.path.basename(path), None)))
        for _idx, (_sub_img, _suffix) in enumerate(_subs):
            page = {
                "page_no": len(self.pages),
                "file": os.path.basename(path) + _suffix,
                "source": path,
                "page_in_file": _idx if len(_subs) > 1 else None,
                "orig": "", "trans": "", "ocr_conf": 0,
                "reviewed": False, "warnings": [], "low_words": [],
                "image": path,
            }
            if _suffix:
                page["warnings"].append(
                    "Ảnh hai trang sách đã tách" + _suffix
                    + " để đọc và dịch riêng.")
            _skip = None
            if _sub_img is not None:
                try:
                    from .core1691_b import (classify_pages as _cls1691,
                                              page_fingerprint as _fp1691)

                    _fp = _fp1691(_sub_img)
                    page["_fp1691"] = _fp
                    _prev = [{"page": int(q.get("page_no") or 0) + 1,
                              "fingerprint": q["_fp1691"],
                              "orig_text": q.get("orig") or ""}
                             for q in self.pages if q.get("_fp1691")]
                    _rows = _cls1691(_prev + [{
                        "page": page["page_no"] + 1, "fingerprint": _fp}])
                    if _rows and _rows[-1].get("action") in (
                            "skip_blank", "skip_duplicate"):
                        _skip = _rows[-1]
                except Exception:  # noqa: BLE001 - khong chac -> doc nhu cu
                    _skip = None
            if _skip is not None:
                page["skipped1691"] = _skip.get("action")
                page["warnings"].append(
                    str(_skip.get("reason_vi") or "Bỏ qua trang trắng/trùng")
                    + " (không gửi Lens/Google).")
                _dup = _skip.get("duplicate_of")
                if _dup:
                    for q in self.pages:
                        if int(q.get("page_no") or 0) + 1 == int(_dup):
                            page["orig"] = q.get("orig") or ""
                            page["trans"] = q.get("trans") or ""
                            page["ocr_conf"] = q.get("ocr_conf") or 0
                            break
                self.pages.append(page)
                continue
            try:
                img = _sub_img if _sub_img is not None else load_image(path)
                self._vlm_page_label(os.path.basename(path) + _suffix)
                from .ocr_lens import page_key as _lens_key

                with _lens_key((path, _idx)):
                    res = _ocr_memo(img, src, opts, self.tesseract_cmd) or ocr_page(img, src, opts, self.tesseract_cmd)
                page["orig"] = res["text"]
                page["ocr_conf"] = res["avg_conf"]
                page["warnings"] += list(res["warnings"])
                page["low_words"] = res["low_conf_words"]
                _ocr_meta(page, res, img)
            except Exception as e:
                page["ocr_error"] = True
                page["warnings"].append(self.t("warn_ocr_image", e=_safe_err(e, self._lang)))
                self.job_queue.put(
                    ("log", self.t("log_ocr_image_error", name=os.path.basename(path), e=_safe_err(e, self._lang)))
                )
            if page["orig"].strip():
                self._translate_page_data(page, opts)
            self.pages.append(page)

    def _apply_rejected(self, page, items, exc):
        """FIXT: cau/doan GIU GOC vi ban dich bi kiem tra loai (so / lieu / thuat ngu
        bao ve lech) -> luu page["rejected"] (cau + ma), to vang dung cau do (qua
        low_words -> tab Hieu chinh + F3), 1 canh bao co ly do that. KHONG dat
        translate_error (khong tu gui lai) - lop bao cao dem la doan chua dich."""
        old = [str(r.get("text") or "") for r in (page.get("rejected") or []) if isinstance(r, dict)]
        low = [w for w in (page.get("low_words") or []) if w not in old]
        _pref = self.t("warn_rejected_kept", n=0, e="").split("0", 1)[0]
        page["warnings"] = [w for w in (page.get("warnings") or []) if not (_pref and w.startswith(_pref))]
        rej = []
        for it in items or []:
            try:
                txt, code = str(it[0]), str(it[1])
            except (TypeError, IndexError):
                continue
            if txt.strip() and txt not in [r["text"] for r in rej]:
                rej.append({"text": txt, "code": code})
        if not rej:
            page.pop("rejected", None)
            page["low_words"] = low
            return
        page["rejected"] = rej
        page["low_words"] = low + [r["text"] for r in rej if r["text"] not in low]
        page["warnings"].append(self.t("warn_rejected_kept", n=len(rej), e=_safe_err(exc or "")))

    def _translate_page_data(self, page, opts, explicit=False):
        src = opts["src_lang"]
        dst = opts["dst_lang"]
        glossary = dict(opts.get("glossary", {}))
        try:
            # A-22: stage request - dang cho ban dich tu provider (ten
            # provider trong nhan, vi SachDich co 4 provider).
            # FIXJ-P (G3i I-8): dang o che do (3) -> KHONG ghi "Đang chờ bản dịch tu
            # Google" (khong dung mang) - nhan "Đang dịch offline".
            _st_m3 = _translate_mode_of(self) == "offline_only"
            self.job_queue.put(
                (
                    "stage",
                    ("offline_mode3", "", "") if _st_m3 else (
                        "request",
                        "",
                        PROVIDER_SHORT.get(opts.get("translate_provider", "google"), "Google"),
                    ),
                )
            )
            _off0 = _offline_count(self.translator)
            _rv0 = _review_count(self.translator)
            # FIXE/FIXM: so doan dich OFFLINE o che do (3) truoc trang nay (user doi
            # che do GIUA trang / giua luc tam dung -> doan dich o (3) van nhan ra).
            _o3_0 = int(getattr(self.translator, "offline3_count", 0) or 0)
            page.pop("offline", None)
            page.pop("needs_review", None)
            page.pop("offline_only_mode", None)
            self.translator.last_src_lang = None
            try:
                page["trans"] = self.translator.translate_text(
                    page["orig"], src, dst, glossary, opts["specialty"]
                )
            finally:
                # FIXJ-P (AUDIT M-1): ngon ngu goc THAT (ca khi dich loi / thieu bo)
                _lg = getattr(self.translator, "last_src_lang", None)
                if src == "auto" and isinstance(_lg, str) and _lg and _lg != "auto":
                    page["lang"] = _lg
            _off_n = _offline_count(self.translator) - _off0
            _rv_n = _review_count(self.translator) - _rv0
            # FIXC (G3c NEW-MAJOR-1) / FIXM: trang co doan dich OFFLINE khi che do (3)
            # co hieu luc -> khoi do giu nguyen: khong dem vao so trang cho nang cap,
            # khong tu dich lai online khi hen gio (chi offline du phong cua (2)).
            _oo_now = int(getattr(self.translator, "offline3_count", 0) or 0) > _o3_0
            if _oo_now:
                page["offline_only_mode"] = True
            if _rv_n > 0:
                # realfix D2 (F/P-F2): doan online co ky hieu y khoa lech ban goc
                # (khong chen lai duoc chac chan) -> doan van giu, bao ro "can
                # kiem tra" o bang trang / dong file / tom tat cuoi dot / bao cao.
                page["needs_review"] = _rv_n
                page["warnings"].append(self.t("warn_symbol_review", n=_rv_n))
            page.pop("failed_paras", None)
            page.pop("failed_chars", None)
            page.pop("offline_missing", None)
            _fail_n = int(getattr(self.translator, "last_failed_paragraphs", 0) or 0)
            App._apply_rejected(self, page, getattr(self.translator, "last_rejected_items", None) or [],
                                getattr(self.translator, "last_rejection", None))
            if _fail_n > 0:
                # fix44: 1 so doan loi (cac doan khac da dich) - giu ban goc
                # TAM THOI cho doan loi, dem trung thuc, danh dau loi de dot
                # sau tu dich lai dung cac doan nay (khong lam ca trang 0%).
                page["failed_paras"] = _fail_n
                page["failed_chars"] = int(getattr(self.translator, "last_failed_chars", 0) or 0)
                page["translate_error"] = True
                if getattr(getattr(self.translator, "last_failure", None), "offline_missing", False):
                    page["offline_missing"] = True  # FIXI-P (H-2): thieu bo offline
                page["warnings"].append(
                    self.t(
                        "warn_partial_failed",
                        n=_fail_n,
                        e=_safe_err(getattr(self.translator, "last_failure", None) or ""),
                    )
                )
            else:
                page.pop("translate_error", None)
            if _off_n > 0:
                # Do trung thuc: doan dich offline -> danh dau ro + trang KHONG
                # tinh xong 100% + tu dich lai online khi dich vu tro lai.
                page["offline"] = _off_n
                # FIXH-P (G3g G-3): doan dich offline o che do (3) KHONG hua "tu dich
                # lai bang Google" - noi dung: dich offline theo che do (3).
                page["warnings"].append(self.t("warn_mode3_offline_block" if _oo_now else "warn_offline_block",
                                               n=_off_n))
        except (JobStopped, _OnlineWaitStopped):
            # final2: user bam Dung trong luc tam dung - khong phai loi dich vu:
            # trang chua xong (Tiep tuc dich se dich lai, doan da xong lay tu TM).
            # realfix D2: cung vay khi bam Dung giua luc cho Google (B2).
            page["trans"] = ""
            page["translate_error"] = True
            page["warnings"].append(self.t("warn_stopped_page"))
            return
        except Exception as e:
            _rtxt = getattr(self.translator, "last_rejected_text", None)
            if _is_content_reject(e) and isinstance(_rtxt, str) and _rtxt.strip():
                # FIXT: MOI doan bi kiem tra loai (khong phai loi mang) -> giu goc +
                # to vang + bao ly do; KHONG danh dau loi dich (khong tu gui lai
                # y het moi ~2 phut - cung ban goc ra cung ket qua, chi them 429).
                page["trans"] = _rtxt
                page.pop("translate_error", None)
                page.pop("failed_paras", None)
                page.pop("failed_chars", None)
                App._apply_rejected(self, page, getattr(self.translator, "last_rejected_items", None) or [], e)
                return
            page["trans"] = ""
            page["translate_error"] = True
            if getattr(e, "offline_missing", False):
                page["offline_missing"] = True  # FIXI-P (H-2): thieu bo offline
                # FIXI-P2: cau ro "can tai bo dich offline" theo ngon ngu, khong ma loi tho
                page["warnings"].append(_safe_err(e, getattr(self, "_lang", "vi")))
            else:
                page["warnings"].append(self.t("warn_translate_error", e=_safe_err(e)))
            return
        # FIXT: CUNG cach tach doan voi translate_text (r"\n\s*\n", bo doan rong) -
        # truoc day split("\n\n") o ban goc / ban dich khac nhau -> bao "so doan
        # lech" + so sanh ca trang goc voi doan dich dau (thieu so gia).
        orig_paras = [x for x in re.split(r"\n\s*\n", page["orig"]) if x.strip()]
        trans_paras = [x for x in re.split(r"\n\s*\n", page["trans"]) if x.strip()]
        # Dich vu co the gop/tach doan lam lech so luong - zip() se cat
        # ngam, canh bao chat luong bi lech/thieu. Bao ro thay vi im lang.
        if len(orig_paras) != len(trans_paras):
            page["warnings"].append(
                self.t("warn_para_mismatch", a=len(orig_paras), b=len(trans_paras))
            )
        for o_para, t_para in zip(orig_paras, trans_paras):
            page["warnings"].extend(check_paragraph(o_para, t_para, src, dst))

    def _translate_page(self, idx, old_orig=None, old_trans=None, opts=None):
        # "Dịch lại" / Áp dụng RO RANG cua user -> theo che do HIEN TAI, khong hoi
        # (FIXM: ke ca trang co khoi dich o (3) - dang o (1)/(2) thi dich online).
        # FIXH-P (G3g G-2): co ban truoc khi sua -> CHI dich lai cac khoi DA SUA.
        opts = opts or self._current_options()
        page = self.pages[idx]
        if old_orig is not None and App._retranslate_edited(self, page, opts, old_orig, old_trans):
            return
        self._translate_page_data(page, opts, explicit=True)

    def _retranslate_edited(self, page, opts, old_orig, old_trans, force=()):
        """FIXH-P (G3g G-2): Ap dung trong o soat -> dich lai DUNG cac khoi da sua.

        - Khoi khong sua: giu NGUYEN ban hien co (ke ca khoi dang giu chu goc) -
          khong gui di dau.
        - Khoi da sua: theo che do HIEN TAI (FIXM: khong hoi, khong co rieng tu).
        Tra False khi khong doi chieu duoc tung khoi (so khoi goc / dich lech).
        1.6.8 lean 3: ``force`` = chi so khoi (theo split("\n\n")) PHAI dich lai du khong sua
        (nut / Ctrl+R "Dich lai khoi nay")."""
        import difflib

        force = set(force or ())

        old_p = str(old_orig or "").split("\n\n")
        old_t = str(old_trans or "").split("\n\n")
        new_p = str(page.get("orig") or "").split("\n\n")
        _old_failed = int(page.get("failed_paras") or 0)
        if not str(old_trans or "").strip():
            # Trang chua co ban dich (loi ca trang): moi khoi dang giu chu goc.
            old_t = list(old_p)
            _old_failed = sum(1 for q in old_p if q.strip())
        if len(old_p) != len(old_t):
            return False
        src, dst = opts["src_lang"], opts["dst_lang"]
        glossary = dict(opts.get("glossary", {}))
        _o3_0 = int(getattr(self.translator, "offline3_count", 0) or 0)
        sm = difflib.SequenceMatcher(None, [q.strip() for q in old_p], [q.strip() for q in new_p], autojunk=False)
        mapped, replaced_from = {}, {}
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    mapped[j1 + k] = i1 + k
            elif tag == "replace":
                for k in range(j2 - j1):
                    replaced_from[j1 + k] = old_p[i1 + min(k, i2 - i1 - 1)]
        out, n_edit, n_fail, n_off = [], 0, 0, 0
        _miss_pack = False
        unedited_failed = 0
        _fchars = 0
        _old_off = int(page.get("offline") or 0)
        _letters = re.compile(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
        for j, para in enumerate(new_p):
            if j in mapped and j not in force:
                i = mapped[j]
                out.append(old_t[i])
                if _old_failed and _letters.search(old_p[i]) and old_t[i].strip() == old_p[i].strip():
                    unedited_failed += 1
                    _fchars += len(old_p[i])
                continue
            if not para.strip() or not _letters.search(para):
                out.append(para)
                continue
            n_edit += 1
            _off0 = _offline_count(self.translator)
            try:
                res = self.translator.translate_text(para, src, dst, glossary, opts["specialty"])
                failed = int(getattr(self.translator, "last_failed_paragraphs", 0) or 0) > 0
                if failed and getattr(getattr(self.translator, "last_failure", None), "offline_missing", False):
                    _miss_pack = True  # FIXJ-P3: khoi thieu bo offline -> the tai bo
            except Exception as e:  # noqa: BLE001 - khoi loi: giu chu goc, dem trung thuc
                res, failed = para, True
                if getattr(e, "offline_missing", False):
                    _miss_pack = True
                self.job_queue.put(("log", self.t("log_retrans_error", n=page.get("page_no", 0) + 1,
                                                  e=_safe_err(e))))
            if _offline_count(self.translator) > _off0:
                n_off += 1
            if failed:
                n_fail += 1
                _fchars += len(para)
            out.append(res)
        page["trans"] = "\n\n".join(out)
        # Co trang thai: khoi khong sua giu so cu, khoi sua dem lai.
        _fail_total = min(unedited_failed, _old_failed) + n_fail
        _off_total = min(_old_off, len(mapped)) + n_off
        _kw = (self.t("warn_offline_block", n=_old_off), self.t("warn_mode3_offline_block", n=_old_off),
               self.t("warn_offline_block_manual", n=_old_off))  # FIXN (G3l M-2)
        _pf = self.t("warn_partial_failed", n=_old_failed, e="").rsplit(" - ", 1)[0]
        page["warnings"] = [w for w in (page.get("warnings") or [])
                            if w not in _kw and not (_old_failed and w.startswith(_pf))]
        _old_miss = page.pop("offline_missing", None)
        if _fail_total:
            page["failed_paras"] = _fail_total
            page["failed_chars"] = _fchars
            page["translate_error"] = True
            if _miss_pack or (_old_miss and unedited_failed):
                page["offline_missing"] = True  # FIXJ-P3 (= FIXI-P H-2): the "cần tải bộ" + nut Tai
            page["warnings"].append(self.t("warn_partial_failed", n=_fail_total,
                                           e=_safe_err(getattr(self.translator, "last_failure", None) or "")))
        else:
            for k in ("failed_paras", "failed_chars", "translate_error"):
                page.pop(k, None)
        # FIXM: khoi offline cua trang: khoi cu khong sua giu co cu; khoi sua dich
        # offline o (3) -> trang mang co offline_only_mode (khong tu nang cap N3).
        if int(getattr(self.translator, "offline3_count", 0) or 0) > _o3_0:
            page["offline_only_mode"] = True
        elif not min(_old_off, len(mapped)):
            page.pop("offline_only_mode", None)
        if _off_total:
            page["offline"] = _off_total
            page["warnings"].append(self.t("warn_mode3_offline_block" if page.get("offline_only_mode")
                                           else "warn_offline_block", n=_off_total))
        else:
            page.pop("offline", None)
            page.pop("offline_only_mode", None)
        for j, para in enumerate(new_p):
            if (j not in mapped or j in force) and j < len(out):
                page["warnings"].extend(check_paragraph(para, out[j], src, dst))
        return True

    # ------------------------------------------------------------------ xuat
    def _export(self, kind):
        if not self.pages:
            messagebox.showwarning(self.t("warn_nothing_title"), self.t("warn_nothing_body"))
            return
        title = "SachDichPro"
        if self.files:
            title = os.path.splitext(os.path.basename(self.files[0]))[0]
        ext = {"pdf": ".pdf", "docx": ".docx", "epub": ".epub", "txt": ".txt"}[kind]
        # SAVE: goi y thu muc theo "Luu ban dich vao" (da kiem ghi duoc, tu lui
        # + bao) va ten CHUA ton tai ((2), (3)... - khong ghi de ban cu).
        from . import save_open

        if self.files:
            outdir, _snote = save_open.resolve_dir(self.files[0], self.settings, self._job_ask_dir)
            self._report_save_note(_snote)
        else:
            outdir = self.settings.get("output_dir") or config.EXPORTS_DIR
        if not outdir:
            outdir = config.EXPORTS_DIR
        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as e:
            messagebox.showerror(
                self.t("err_outdir_title"),
                self.t("err_outdir_body", d=outdir, e=_safe_err(e)),
            )
            return
        _init = save_open.unique_path(
            os.path.join(outdir, config.win_safe_filename(f"{title}-vi{ext}")), reserve=False
        )
        path = filedialog.asksaveasfilename(
            title=self.t("dlg_save_export"),
            initialdir=outdir,
            initialfile=os.path.basename(_init),  # realfix D2 (C/D8) + SAVE
            filetypes=[(kind.upper(), f"*{ext}")],
            defaultextension=ext,
        )
        if not path:
            return
        dst = code_of(self.dst_combo.get())
        src = code_of(self.src_combo.get())
        try:
            from . import outdest

            outdest.check_dest(path)  # FIXJ-P2: thiet bi / thu muc / pipe / CON, NUL... -> chan truoc khi ghi
            try:
                from . import pdf_password  # HARDEN G3

                _locked = [f for f in self.files if pdf_password.output_policy(f) == "keep"]
            except Exception:  # noqa: BLE001
                _locked = []
            if kind in ("docx", "epub", "txt") and _locked and not messagebox.askyesno(
                    self.t("dlg_pw_title"), self.t("dlg_pw_export_plain", k=kind.upper()), default="no"):
                return
            if kind == "pdf":
                path, warn = export_bilingual_pdf(path, title, self.pages, dst, src)
                if _locked:
                    pdf_password.protect_output(path, _locked[0])  # AES-256, kiem lai; loi -> xoa + raise
                if warn:
                    messagebox.showwarning(self.t("warn_font_title"), _user_text(warn, self._lang))
            elif kind == "docx":
                export_docx(path, title, self.pages, dst, src)
            elif kind == "epub":
                export_epub(path, title, self.pages, dst)
            else:
                export_txt(path, title, self.pages)
            self.log(self.t("log_exported", path=path))
            # PREP-6b: xuat tay -> Lich su (goc = file dau cua dot neu co; nhieu file -> de trong goc)
            self._history_add_manual([((self.files[0] if len(self.files) == 1 else ""), path, "ok")])
            messagebox.showinfo(self.t("info_done_title"), self.t("info_exported", path=path))
        except Exception as e:
            # FIXJ-P (G3i I-6): truoc day str(e) tho ("[Errno 2] ... .sachdich-export-xxx.tmp")
            try:
                self.log(self.t("log_error", e=_safe_err(e)))
            except Exception:  # noqa: BLE001
                pass
            messagebox.showerror(self.t("err_export_title"), _safe_err_box(e, self._lang, ctx="export"))

    def _export_word_flow(self, mode, word_req=None):
        """V168-NEXT-2 (0b): Tep > Xuat > Word giu bo cuc (chi ban dich / song ngu). Dung lai luong xuat PDF giu bo cuc
        (ban dich da co -> khong gui lai Google, lean 1) roi dung file .docx canh PDF dich.
        word_req (1.6.8.2 D1 = 0b (m)): {"pages": [...]} hoac {"split": "chapters"}."""
        return self._export_layout(word_mode=mode, word_req=word_req)

    def _word_extra_opts(self, opts, word_req=None):
        """1.6.8.2 D1 (0b (j)(k)(l)(m)): tuy chon file Word tu Cai dat + yeu cau xuat (khoang trang / chuong).
        Cai dat mac dinh -> chi src/dst (chi dung cho bang phu) = file Word y nhu cu."""
        try:
            from . import word_extras as WX

            ex = WX.layout_opts(getattr(self, "settings", None))
            if ex.get("glossary_table"):
                ex["user_glossary"] = dict(self.settings.get("glossary") or {})
                ex["medical"] = bool(opts.get("medical_glossary") or opts.get("specialty") == "medical")
            ex["src_lang"] = opts.get("src_lang") or "en"
            ex["dst_lang"] = opts.get("dst_lang") or "vi"
            for k in ("pages", "split"):
                if (word_req or {}).get(k):
                    ex[k] = word_req[k]
            return ex
        except Exception as e:  # noqa: BLE001 - tuy chon phu khong bao gio chan viec xuat
            try:
                from . import silent_log as _sl

                _sl.note("gui._word_extra_opts", e)
            except Exception:  # noqa: BLE001
                pass
            return {}

    def _export_word_range(self, mode):
        """0b (m): Xuat Word chi mot khoang trang (vd 1-5, 8)."""
        from tkinter import simpledialog

        while True:
            v = simpledialog.askstring(self.t("dlg_word_range_title"), self.t("dlg_word_range_body"), parent=self)
            if v is None:
                return None
            try:
                from . import word_extras as WX

                pages = WX.parse_pages(v)
                break
            except ValueError:
                messagebox.showwarning(self.t("dlg_word_range_title"), self.t("dlg_word_range_bad", v=v))
        return self._export_word_flow(mode, {"pages": pages})

    def _export_word_chapters(self, mode):
        """0b (m): Xuat Word thanh nhieu file, moi chuong 1 file."""
        return self._export_word_flow(mode, {"split": "chapters"})

    def _import_word_fixes(self):
        """0b (n): Nhap cho ban da sua trong file Word app xuat. CHI DOC file; chi luu khi ban bam Ghi nho;
        khong bao gio thay chu trong file nao."""
        from . import word_extras as WX

        p = filedialog.askopenfilename(title=self.t("dlg_word_import_title"), filetypes=[("Word", "*.docx")])
        if not p:
            return
        r = WX.import_corrections(p)
        if not r["ok"]:
            messagebox.showwarning(self.t("dlg_word_import_title"), self.t("word_import_" + r["reason"]))
            return
        items = [it for it in r["items"] if it.get("src")]
        if not items:
            messagebox.showinfo(self.t("dlg_word_import_title"), self.t("word_import_none"))
            return
        lines = [self.t("word_import_line", page=it.get("page") or "?", old=it["old"][:120], new=it["new"][:120])
                 for it in items[:30]]
        if len(items) > 30:
            lines.append(self.t("term_more", n=len(items) - 30))
        if messagebox.askyesno(self.t("dlg_word_import_title"),
                               self.t("word_import_ask", n=len(items)) + "\n\n" + "\n".join(lines)):
            n = WX.remember(items)
            self.log(self.t("word_import_saved", n=n))

    def _forget_word_fixes(self):
        """1.6.8.2 D1: 'Quen cac cho da sua' - xoa danh sach cho sua da Ghi nho (chi file du lieu cua app;
        khong dong vao file Word nao). Hoi truoc; khong co gi -> bao."""
        from . import word_extras as WX

        n = WX.count_corrections()
        if n <= 0:
            messagebox.showinfo(self.t("dlg_word_forget_title"), self.t("word_forget_none"))
            return
        if not messagebox.askyesno(self.t("dlg_word_forget_title"), self.t("word_forget_ask", n=n), default="no"):
            return
        if WX.forget_corrections():
            self.log(self.t("word_forget_done", n=n))
        else:
            self.log("⚠ " + self.t("word_forget_err"))

    def _export_layout(self, word_mode=None, word_req=None):
        """Xuat PDF dich GIU NGUYEN bo cuc goc (dich de len vi tri cu)."""
        # Checkbox "Giu nguyen bo cuc" da tat thi nut nay khong co tac
        # dung - bao ro thay vi im lang dich bo cuc (truoc day checkbox
        # khong duoc doc nen nut luon dich bo cuc bat ke lua chon).
        if not self.layout_var.get():
            messagebox.showinfo(
                self.t("info_layout_off_title"),
                self.t("info_layout_off_body"),
            )
            return
        pdfs = [f for f in self.files if f.lower().endswith(".pdf") or f.lower().endswith(self._IMAGE_EXTS)]
        if not pdfs:
            messagebox.showwarning(
                self.t("warn_no_pdf_title"),
                self.t("warn_no_pdf_body"),
            )
            return
        # 1.6.8.3 X3 (AU 7): file DANG duoc tu ghi -> khong chay Xuat them song song cung file (truoc: ra 2 ban
        # 2pdf-vi.pdf + 2pdf-vi-layout.pdf cung luc, ca 2 doc lai hinh).
        _busy = [f for f in pdfs if self._file_exporting(f)]
        if _busy:
            pdfs = [f for f in pdfs if f not in _busy]
            if not pdfs:
                self.set_status(self.t("export_busy_same"))
                return
        from . import save_open

        _ldir, _snote = save_open.resolve_dir(pdfs[0], self.settings, self._job_ask_dir)
        self._report_save_note(_snote)
        _ldir = _ldir or config.EXPORTS_DIR
        from . import image_pdf as _ipx

        def _oext(p):  # R0 (user 2026-12-07 11:09): anh -> anh cung dinh dang; khong lam duoc -> PDF
            return _ipx.preferred_ext(p) if _ipx.is_image(p) else ".pdf"

        if len(pdfs) == 1:
            stem = os.path.splitext(os.path.basename(pdfs[0]))[0]
            _ext = _oext(pdfs[0])
            _init = save_open.unique_path(
                os.path.join(_ldir, config.win_safe_filename(f"{stem}-vi-layout{_ext}")), reserve=False
            )
            _ft = [("PDF", "*.pdf")] if _ext == ".pdf" else [(_ext[1:].upper(), "*" + _ext), ("PDF", "*.pdf")]
            path = filedialog.asksaveasfilename(
                title=self.t("dlg_save_layout_pdf"),
                initialdir=_ldir,  # SAVE
                initialfile=os.path.basename(_init),  # realfix D2 (C/D8) + SAVE: khong trung
                filetypes=_ft,
                defaultextension=_ext,
            )
            targets = [(pdfs[0], path)] if path else []
            # 1.6.8.2 N10: hop "Luu" cua Windows da hoi "Thay the?" va ban chon Co -> do la lua chon RO -> ghi de dung
            # file nay (truoc day: o "Ghi de" tat -> lang le bo qua, file cu van nam do ma app bao xuat xong).
            if path and os.path.exists(path):
                self._layout_replace_ok = set(getattr(self, "_layout_replace_ok", None) or ()) | {path}
        else:
            d = filedialog.askdirectory(title=self.t("dlg_save_layout_dir"), initialdir=_ldir)
            if not d:
                return
            # 1.6.8.2 N10 (luat user: KHONG BAO GIO ghi de ban dich): nhieu file vao 1 thu muc -> ten da co thi them
            # (2), (3)... (truoc day: o "Ghi de" tat -> lang le bo qua file do; bat -> lang le ghi de, khong hoi).
            targets = []
            for p in pdfs:  # giu cho trong luc lap (2 nguon cung ten o 2 thu muc khac -> khong trung nhau)
                targets.append((p, save_open.unique_path(os.path.join(d, config.win_safe_filename(
                    os.path.splitext(os.path.basename(p))[0] + "-vi-layout" + _oext(p))), reserve=True)))
            for _s0, _t in targets:
                save_open.release(_t)
        if not targets:
            return
        # FIXJ-P2: dich khong phai file thuong -> bao ro NGAY, khong dich / gui gi.
        from . import outdest

        for _s, _d in targets:
            try:
                outdest.check_dest(_d)
            except outdest.OutputDestError as _e:
                self.log("⚠ " + _safe_err(_e, self._lang))
                messagebox.showerror(self.t("err_export_title"), _safe_err_box(_e, self._lang, ctx="export"))
                return
        self.set_status(self.t("status_layout"))
        self.log(self.t("log_layout_start", n=len(targets)))
        self._run_layout_export(targets, manual=True, word_mode=word_mode, word_req=word_req)  # PREP-6b: xuat TAY

    def _ocr_stage_key(self):
        """1.6.8.3 N8: nhan buoc doc chu theo NGUOI LAM THAT: Chi Lens -> 'ocr_lens' ("Lens đang đọc chữ"); con lai 'ocr'."""
        try:
            from . import engine_plan

            return "ocr_lens" if engine_plan.plan(self.settings).get("ocr") == "lens" else "ocr"
        except Exception:  # noqa: BLE001
            return "ocr"

    def _layout_progress_cb(self, src, cancel, dst=None, page_range=None):
        """G-24 + 1.6.8.3 N3/N4/K1: tien do xuat theo VIEC THAT. cb(done, total, detail=None); detail =
        {"step": "pic"|"ocr"|"page"|"save", "i": i, "n": n} (LANE A pdf_translate._progress_detail).
        Dong buoc: "Đang ghi 2pdf-vi.pdf: trang 1/1 · chữ trong hình 3/12". Tam dung -> CHAN o day (ranh gioi hinh/trang)
        toi khi Tiep tuc; Dung -> raise LayoutExportCancelled (ca khi dang chan)."""
        base = os.path.basename(src)
        shown = os.path.basename(dst) if dst else base
        # 1.6.8.6 B: xuat theo khoang (vd 144/578 trang da dich) thi mau so
        # tien do la so trang TRONG KHOANG XUAT, khong phai ca cuon.
        _sel = None
        try:
            if page_range:
                from . import page_range as _PR_cb

                _s = _PR_cb.from_spec(page_range)
                if _s:
                    _sel = sorted(_s)
        except Exception:  # noqa: BLE001
            _sel = None
        st = {"page": (0, 0), "sel": _sel}

        def _check():
            if cancel is not None and cancel.is_set():
                raise LayoutExportCancelled(base)

        def _cb(done, total, detail=None):
            _check()
            try:
                txt = self._export_progress_text(shown, done, total, detail, st)
                # NB-7: _export_now_info (khong trung ten ham _export_now H1)
                self._export_now_info = {"f": shown, "page": tuple(st.get("page") or (0, 0))}
                self.job_queue.put(("stage", ("saving", txt, None)))
                if _sel:
                    _md = sum(1 for _p in _sel if _p < int(done))
                    self.job_queue.put(("export_progress", (src, _md, len(_sel))))
                else:
                    self.job_queue.put(("export_progress", (src, done, total)))
            except Exception:  # noqa: BLE001 - tien do khong bao gio lam hong viec xuat
                pass
            # K1: Tam dung giua luc xuat -> dung o ranh gioi nay (khong ghi do dang), Dung hen = thoat ngay.
            self._export_pause_wait(cancel, shown)
            _check()

        return _cb

    def _export_progress_text(self, shown, done, total, detail=None, st=None):
        """1.6.8.3 N4: chu tien do xuat. st (dict) nho trang dang ghi de dong 'chữ trong hình i/n' giu so trang."""
        st = st if st is not None else {}
        d = detail if isinstance(detail, dict) else {}
        step = d.get("step")
        try:
            i, n = int(d.get("i") or 0), int(d.get("n") or 0)
        except (TypeError, ValueError):
            i, n = 0, 0
        _sel = st.get("sel")
        if _sel:
            # Mau so = trang trong khoang xuat (144 chu khong phai 578).
            pn = len(_sel)
            if step in ("ocr", "page") and i:
                p = sum(1 for _q in _sel if _q < i - 1) + 1
            else:
                _completed = sum(1 for _q in _sel if _q < int(done or 0))
                p = min(_completed + 1, pn)
            st["page"] = (max(1, min(p, pn)), pn)
            _mdone, _mtotal = sum(1 for _q in _sel if _q < int(done or 0)), pn
        else:
            if step == "page" and n:
                st["page"] = (i, n)
            elif not step and total:
                st["page"] = (min(int(done) + 1, int(total)) if int(done) < int(total) else int(total), int(total))
            _mdone, _mtotal = int(done or 0), int(total or 0)
        if step == "save":
            return self.t("export_progress_save", f=shown)
        p, pn = st.get("page") or (0, 0)
        if not pn and total:
            p, pn = (min(int(done) + 1, int(total)), int(total))
        txt = self.t("export_progress", f=shown, p=max(p, 1), n=pn) if pn else self.t("export_progress_nopage", f=shown)
        if step in ("pic", "ocr") and n and step == "pic":
            txt += self.t("export_progress_pic", i=i, n=n)
        # ETA that tu toc do ghi trang cua chinh lan xuat nay; chua du
        # 2 trang / 5 giay thi khong hien so doan.
        try:
            _now = time.monotonic()
            if "eta_t0" not in st:
                st["eta_t0"], st["eta_d0"] = _now, _mdone
            _elapsed = _now - st["eta_t0"]
            _done_n = _mdone - st["eta_d0"]
            if _done_n >= 2 and _elapsed >= 5 and 0 < _mdone < _mtotal:
                _left = _elapsed / _done_n * (_mtotal - _mdone)
                _mins = int(_left // 60)
                if _mins < 1:
                    _t = self.t("eta_lt1m")
                elif _mins < 60:
                    _t = self.t("eta_min", m=_mins)
                else:
                    _t = self.t("eta_hm", h=_mins // 60, m=_mins % 60)
                txt += " · " + self.t("eta_left", t=_t)
        except Exception:  # noqa: BLE001
            pass
        return txt

    def _export_pause_wait(self, cancel, shown):
        """1.6.8.3 K1: goi tu luong xuat. Dang Tam dung -> bao 'paused_idle' (1 lan) roi CHO; Dung -> tra ve ngay."""
        if getattr(self, "_partial_exporting", False):
            return  # D1: xuat phan da dich chay NGAY trong luc tam dung
        if not self._user_pause.is_set() or threading.current_thread() is threading.main_thread():
            return
        try:
            self.job_queue.put(("paused_idle", {"export": shown}))
        except Exception:  # noqa: BLE001
            pass
        while self._user_pause.is_set():
            if (cancel is not None and cancel.is_set()) or self.job_stop.is_set() and getattr(self, "_hard_stop", False):
                return
            if getattr(self, "_destroying", False):
                return
            time.sleep(0.2)

    def _history_add_manual(self, entries):
        """PREP-6b (1.6.8, BO SUNG parent 19:45): Lich su ghi CA ban xuat TAY (nut Xuat PDF giu bo cuc,
        Tep > Xuat PDF/DOCX/EPUB/TXT) - truoc day chi ghi cuoi dot dich. entries: [(goc, ban dich, trang thai)].
        Loi ghi lich su KHONG bao gio lam hong viec xuat (ghi log)."""
        try:
            from . import history

            return history.add([e for e in entries or [] if e and e[1]])
        except Exception as _e_h:  # noqa: BLE001
            try:
                from . import silent_log as _sl

                _sl.note("gui._history_add_manual", _e_h)
            except Exception:  # noqa: BLE001
                pass
            return 0

    def _run_layout_export(self, targets, force_overwrite=False, manual=None, word_mode=None, word_req=None,
                           cache_only_srcs=None):
        """Chay xuat PDF giu bo cuc o luong nen (co the goi lai khi tu
        thu lai sau khi bi chan). Nha cung cap loi giua luc xuat thi
        giu lai targets + bao 'layout_blocked' de GUI hen gio tu xuat
        lai, KHONG chet o buoc xuat.
        cache_only_srcs (gate MINOR 15/12, luot lam them dang file): cac file
        goc nay CHI dung ban dich da luu (cache_only + reuse_flagged) - doan
        tach khac/chua co trong cache giu nguyen goc + vang + dem, tuyet doi
        khong goi Google dich lai nhu thong bao da hua."""
        opts = self._current_options()
        self._wextra = self._word_extra_opts(opts, word_req)  # 1.6.8.2 D1: doc o luong giao dien, truoc luong nen
        if force_overwrite:
            # Nang cap ban offline -> online: ghi de dung file app da xuat.
            opts = dict(opts, overwrite=True)
        if manual is None:  # tu thu lai sau khi bi chan: giu dung nguon goc (tay / cuoi dot)
            manual = bool(getattr(self, "_pending_layout_manual", False))
        _hist = []  # PREP-6b: (goc, ban dich, trang thai) cho Lich su - chi khi xuat TAY

        _cancel = threading.Event()  # G-24: nut Dung huy xuat (khong dung chung job_stop cua dot dich)
        self._layout_cancel = _cancel
        if getattr(self, "_delivered", None) is None:
            self._delivered = {}  # 1.6.8.2: dich (cache/cho luu) -> cac file THAT da giao

        def _run():
            # 1.6.8.3 X1b (S7): CA pha xuat (PDF + Word + PDF gop) nam trong ocr_engine.reuse_scope() -> ket qua
            # Lens/OCR cua pha dich duoc dung lai, khong doc lai cung 1 hinh (AU: 2pdf.pdf xuat >8 phut vi doc lai).
            try:
                from .ocr_engine import reuse_scope as _rs

                _scope = _rs()
            except Exception:  # noqa: BLE001
                _scope = None
            try:
                if _scope is not None:
                    _scope.__enter__()
            except Exception:  # noqa: BLE001
                _scope = None
            try:
                _run_inner()
            finally:
                if _scope is not None:
                    try:
                        _scope.__exit__(None, None, None)
                    except Exception:  # noqa: BLE001
                        pass
                self._exporting_srcs = (getattr(self, "_exporting_srcs", None) or set()) - _xsrcs
                if getattr(self, "_partial_exporting", False):
                    self._partial_exporting = False
                    self._partial_export = {}
                    try:
                        self.job_queue.put(("log", self.t("log_partial_done")))
                    except Exception:  # noqa: BLE001
                        pass
                    if getattr(self, "_export_now_resume_after", False):
                        # H1: da tam dung noi bo de xuat -> tu dich tiep dung cho.
                        self._export_now_resume_after = False
                        try:
                            self.job_queue.put(("export_now_resume", None))
                        except Exception:  # noqa: BLE001
                            pass

        def _run_inner():
            try:
                from .error_codes import (
                    AllProvidersBlocked,
                    GoogleVerificationNeeded,
                    VerificationDeferredError,
                )
                from .pdf_tools import PDFError
                from .pdf_translate import format_layout_report, translate_pdf_layout

                summaries = []
                offline_targets = []
                # UIC E7: so lieu cho dong ket luan hop "Xuat xong"
                _meta = {"files": 0, "skipped": 0, "errors": 0, "attn": 0}
                for src, dst in targets:
                    # FIXC (G3c NEW-MAJOR-1): chup che do LUC BAT DAU xuat file
                    # nay - user co the doi che do GIUA luc file dang xuat (vd
                    # bam "Che do" trong luc xuat); doc che do SAU KHI xuat xong
                    # se thay che do MOI va vo tinh dua file (3) vao danh sach
                    # tu xuat lai bang Google. File bat dau o che do (3) / khi
                    # chua biet che do KHONG vao danh sach du user doi sau do.
                    _mode_at_start = _translate_mode_of(self)
                    _spec0 = None if (manual or word_mode is not None) else \
                        (getattr(self, "_target_spec", None) or {}).get(dst)
                    _shown_dst = self._spec_display_dsts(dst, _spec0)[0]
                    # A-22: stage xuat; A-21: file bi bo qua (da co
                    # ban dich + khong ghi de) thi hien ro "Da bo qua".
                    self.job_queue.put(("stage", ("saving", os.path.basename(_shown_dst), None)))  # ten file RA that
                    try:
                        # RANGE: dot theo khoang -> chi dich lai trang co trong dot
                        _ropts = self._range_export_opts(src, opts)
                        _ropts = self._mode3_export_opts(src, _ropts)  # FIXM
                        _rok = getattr(self, "_layout_replace_ok", None) or set()
                        if dst in _rok:  # 1.6.8.2 N10: ban da chon "Thay the" trong hop Luu cua Windows
                            _rok.discard(dst)
                            _ropts = dict(_ropts, overwrite=True)
                        # 1.6.8.2 "Xuất ra:": spec chup luc lap ke hoach file nay (_plan_spec_targets) - khong doc lai
                        # cai dat giua chung (user doi lua chon -> lam them sau, _reconcile_outputs).
                        _spec = None if (manual or word_mode is not None) else \
                            (getattr(self, "_target_spec", None) or {}).get(dst)
                        if _spec is not None:
                            _wmode = "translation" if (_spec.get("word_dst") or _spec.get("word_bi_dst")) else "off"
                            _ropts = dict(_ropts, bilingual=bool("pdf_bi" in _spec["want"]
                                                                and _spec["kind"] == "pdf"))
                            if _spec.get("cache_pdf"):
                                _ropts = dict(_ropts, _word_only=True)  # PDF an: khong ghi viec nang cap
                        else:
                            _wmode = word_mode or word_flow_mode(getattr(self, "settings", None))
                        _wo_dst = None
                        if _wmode != "off" and str(src).lower().endswith(".pdf"):
                            _ropts = dict(_ropts, word_struct_dir=os.path.join(config.BASE_DIR, "cache", "word_struct"))
                        _reuse = getattr(self.translator, "reuse_flagged", None)  # lean 1: chi khi xuat file
                        _prog = self._layout_progress_cb(
                            src, _cancel, dst=_shown_dst,
                            page_range=_ropts.get("page_range"))  # G-24 + N4/K1 + mau so khoang xuat
                        _co_srcs = set(cache_only_srcs or ())
                        _is_co = src in (getattr(self, "_partial_export", None) or {}) \
                            or src in _co_srcs
                        _co = getattr(self.translator, "cache_only", None) if _is_co else None
                        if _is_co:
                            # Lane A 15/12: cache_only cua translator chi chan
                            # Google; co nay chan ca Lens (chu trong hinh/trang
                            # scan chi dung ban da luu, chua co -> giu goc + vang).
                            _ropts = dict(_ropts, _cache_only=True)
                        _miss0 = int((getattr(self.translator, "stats", None) or {})
                                     .get("cache_only_miss") or 0)
                        if _co is not None and _reuse is not None:
                            # cache_only chan Google; reuse_flagged tra lai ban dich
                            # gan co DA LUU (khong co thi doan do thanh giu goc oan).
                            with _co(), _reuse():
                                rep = translate_pdf_layout(src, dst, self.translator, _ropts, self.tesseract_cmd,
                                                           progress=_prog)
                        elif _co is not None:
                            with _co():
                                rep = translate_pdf_layout(src, dst, self.translator, _ropts, self.tesseract_cmd,
                                                           progress=_prog)
                        elif _reuse is not None:
                            with _reuse():
                                rep = translate_pdf_layout(src, dst, self.translator, _ropts, self.tesseract_cmd,
                                                           progress=_prog)
                        else:
                            rep = translate_pdf_layout(src, dst, self.translator, _ropts, self.tesseract_cmd,
                                                       progress=_prog)
                        if _is_co:  # dem doan giu goc + vang de bao ro (khong im lang)
                            _miss1 = int((getattr(self.translator, "stats", None) or {})
                                         .get("cache_only_miss") or 0)
                            _kept_n = max(0, _miss1 - _miss0)
                            if src in _co_srcs:
                                self._reconcile_kept_n = int(
                                    getattr(self, "_reconcile_kept_n", 0) or 0) + _kept_n
                            # Luot lam them dang file da bao o _finish_reconcile;
                            # resume pha ghi / xuat phan da dich bao ngay tai day.
                            if _kept_n and not getattr(self, "_reconcile_run", False):
                                self.job_queue.put(
                                    ("log", "ⓘ " + self.t("log_cache_only_kept", n=_kept_n)))
                    except LayoutExportCancelled:  # G-24: user bam Dung khi dang xuat -> dung sach (tep .tmp da xoa)
                        _m = self.t("log_layout_cancelled", f=os.path.basename(src))
                        self._export_cancelled_name = os.path.basename(_shown_dst)  # 1.6.8.3 K2: noi ro file chua tao
                        try:  # FIX-GREAL K2b: dong file nay -> 'Đã dừng' (khong 'Xong' khi chua co file)
                            self._export_cancelled_srcs = (getattr(self, "_export_cancelled_srcs", None) or set()) | {src}
                        except Exception:  # noqa: BLE001
                            pass
                        summaries.append(_m)
                        self.job_queue.put(("log", "⚠ " + _m))
                        break
                    except PDFError as _fe:  # HARDEN G3/G5: mat khau sai/Bo qua, o day -> bo RIENG file nay
                        _m = _safe_err(_fe, getattr(self, "_lang", "vi"))
                        summaries.append(f"{os.path.basename(src)}: {_m}")
                        _meta["errors"] += 1
                        self.job_queue.put(("file_status", (src, FILE_STATUS_TRANSLATE_ERROR)))
                        self.job_queue.put(("log", "⚠ " + _m))
                        if manual and os.path.exists(dst):
                            _hist.append((src, dst, "error"))
                        continue
                    # 1.6.9.0: tin hieu trang quet/Lens cho soát truoc
                    # (trinh sua + hop bao cao dung khi co).
                    if rep.get("scan_pages"):
                        self._ocr_pages = list(rep["scan_pages"])
                    summaries.append(self._layout_report_text(rep, format_layout_report))  # B5 + AE
                    try:  # 1.6.8.9: kiem ban xuat so goc ngay sau xuat
                        _outp = rep.get("output_path") or dst
                        if _outp and os.path.exists(_outp) and \
                                str(src).lower().endswith(".pdf"):
                            from . import book1689 as _bk_ce

                            _cmp = _bk_ce.compare_export(src, _outp)
                            if _cmp["ok"]:
                                _m = (f"✓ Kiểm bản xuất: khớp gốc "
                                      f"({_cmp['out']['pages']} trang, "
                                      f"{_cmp['out']['images']} hình).")
                            else:
                                _m = ("⚠ Kiểm bản xuất lệch gốc: "
                                      + "; ".join(x["text"] for x in _cmp["issues"][:6]))
                            self.job_queue.put(("log", _m))
                            summaries.append(_m)
                    except Exception:  # noqa: BLE001
                        pass
                    try:  # 1.6.8.3 N2: so cho to vang (giu goc / can soat) cho dong ket qua
                        self._job_flag_n = int(getattr(self, "_job_flag_n", 0) or 0) + int(rep.get("flag_marks") or 0)
                    except (TypeError, ValueError, AttributeError):
                        pass
                    if rep.get("image_output"):  # 1.6.8.1: anh dich cung dinh dang (canh PDF)
                        self.job_queue.put(("log", self.t("log_image_same_done", path=rep["image_output"])))
                        summaries.append(self.t("log_image_same_done", path=rep["image_output"]))
                        if manual:
                            _hist.append((src, rep["image_output"], "ok"))
                    _wpath = None
                    if _spec is not None:
                        # 1.6.8.2: giao DUNG cac dinh dang user chon cho file nay (spec) - xem _deliver_spec
                        _deliv = self._deliver_spec(src, dst, rep, _spec)
                        for _m in _deliv.get("logs", ()):
                            self.job_queue.put((("log", _m)))
                            summaries.append(_m)
                        self._delivered[dst] = _deliv["files"]
                        _sd = getattr(self, "_spec_done", None)
                        if _sd is None:
                            _sd = self._spec_done = {}
                        _sd[dst] = (getattr(self, "_target_spec", None) or {}).pop(dst, None) or _spec  # xong file
                        _wo_dst = bool(_spec.get("cache_pdf"))
                        if _deliv["files"] and _wo_dst:
                            rep = dict(rep, output_path=_deliv["files"][0])
                    elif _wmode != "off" and str(src).lower().endswith(".pdf"):
                        # V168-NEXT-2: file Word giu bo cuc canh PDF dich (loi -> bao ro, PDF van giao)
                        _wpath, _wnote, _wrep = build_word_flow(rep, _wmode, getattr(self, "_lang", "vi"),
                                                                extra=getattr(self, "_wextra", None))
                        for _wp in ((_wrep or {}).get("paths") or ([_wpath] if _wpath else [])):
                            self.job_queue.put(("log", self.t("log_word_flow_done", path=_wp)))
                            summaries.append(self.t("log_word_flow_done", path=_wp))
                            if manual:
                                _hist.append((src, _wp, "ok"))
                        if _wnote:  # loi / "khong chia duoc chuong" (van ra 1 file ca sach)
                            self.job_queue.put(("log", "⚠ " + self.t(_wnote, f=os.path.basename(src))))
                            summaries.append("⚠ " + self.t(_wnote, f=os.path.basename(src)))
                    if rep.get("status") == "skipped":
                        _meta["skipped"] += 1
                    else:
                        _meta["files"] += 1
                        if self._layout_rep_needs_attention(rep):
                            _meta["attn"] += 1
                    from .online_policy import MAX_STALLS, pending_blocks

                    # B2: doan offline + doan giu goc vi dich loi deu cho Google.
                    _pend = pending_blocks(rep) if rep.get("status") != "skipped" else 0
                    # OCRV: duong du phong nay cung ngung sau MAX_STALLS luot tu xuat
                    # lai lien tiep khong giam doan cho (khong dich lai ca file mai mai).
                    _stl = getattr(self, "_layout_stalls", None)
                    if _stl is None:
                        _stl = self._layout_stalls = {}
                    if not getattr(self, "_offline_upgrade_run", False):
                        _stl[dst] = (_pend, 0)  # user tu xuat (lai) -> dem lai tu 0
                    elif _pend:
                        _prev = _stl.get(dst)
                        _cnt = (_prev[1] + 1) if _prev and _pend >= _prev[0] else 0
                        _stl[dst] = (_pend, _cnt)
                        if _cnt >= MAX_STALLS:
                            _pend = 0
                            _stl.pop(dst, None)
                            from .warn_i18n import wmsg

                            self.job_queue.put(("upgrade_skipped", wmsg(
                                "offline_upgrade_gave_up", f=os.path.basename(dst),
                                n=pending_blocks(rep), k=MAX_STALLS)))
                    if _pend:
                        # FIXC (G3c NEW-MAJOR-1): che do LUC BAT DAU XUAT FILE
                        # nay quyet dinh - file bat dau o che do (3) "Chi dich
                        # offline" (hoac khi chua biet che do vi settings.json
                        # dang bi khoa) KHONG vao danh sach tu xuat lai bang
                        # Google, ke ca khi user doi sang (1) truoc khi dot
                        # xong. Chi file bat dau o che do cho phep online moi
                        # duoc tu nang cap.
                        # Gate MINOR 15/12: luot lam them (cache_only) khong xep
                        # nang cap Google o nen - khong dich lai ngam sau lung user.
                        if _mode_at_start not in ("offline_only", "unknown") \
                                and src not in set(cache_only_srcs or ()):
                            offline_targets.append((src, dst))
                    if rep.get("status") == "skipped":
                        self.job_queue.put(("file_status", (src, FILE_STATUS_SKIPPED)))
                    else:
                        # HARDEN G4: duong dan dai -> pdf_translate co the da rut ten
                        self._output_paths[src] = rep.get("output_path") or dst
                        if rep.get("output_path") and rep["output_path"] != dst:
                            self._real_out[dst] = rep["output_path"]
                        if manual:
                            _hist.append((src, rep.get("output_path") or dst,
                                          "partial" if (_pend or self._layout_rep_needs_attention(rep)) else "ok"))
                    if not _wo_dst:  # "Chi Word": dong "Da tao file Word" da noi (khong noi "da xuat PDF")
                        self.job_queue.put(("log", self.t("log_layout_done", path=rep.get("output_path") or dst)))
                # 1.6.8.2: anh chon PDF -> gop cac PDF dich cua anh (thu tu ten tu nhien) thanh 1 file
                for _m in self._finish_merges(targets):
                    self.job_queue.put(("log", _m))
                    summaries.append(_m)
                # File co khoi dich offline (bat dau xuat o che do cho phep online):
                # giu lai de tu xuat lai (ghi de dung file app vua xuat) khi dich
                # vu online tro lai. (FIXC: khong xoa ca danh sach o cuoi dot nua
                # - moi file da duoc xet rieng luc bat dau xuat o tren; xoa o cuoi
                # dot se vo tinh bo ca file bat dau luc con online.)
                self._pending_offline_layout = offline_targets or None
                self._layout_done_meta = _meta
                self._pending_layout_manual = False
                if manual and _hist:
                    self._history_add_manual(_hist)
                self.job_queue.put(("layout_done", "\n\n".join(summaries)))
            except (AllProvidersBlocked, VerificationDeferredError, GoogleVerificationNeeded) as e:
                # Nha cung cap loi: giu targets de tu thu lai sau khi
                # het chan / xac minh xong (xem handler layout_blocked).
                self._pending_layout_targets = list(targets)
                self._pending_layout_manual = bool(manual)
                self._pending_layout_word_mode = word_mode  # V168-NEXT-2: xuat Word tay bi chan -> tu xuat lai van ra Word
                self._pending_layout_word_req = word_req  # 1.6.8.2 D1: khoang trang / theo chuong giu khi tu xuat lai
                self._pending_layout_cache_only_srcs = set(cache_only_srcs or ())  # gate MINOR: thu lai van cache-only
                if manual and _hist:  # file da xuat xong truoc khi bi chan van vao Lich su
                    self._history_add_manual(_hist)
                self.job_queue.put(("layout_blocked", e))
            except Exception as e:
                try:
                    from . import crash_guard

                    crash_guard.log_exception(e, where="export")  # GUARD: traceback vao log
                except Exception:  # noqa: BLE001
                    pass
                self._layout_done_meta = None  # loi -> hop chi hien cau loi
                self._export_error = _safe_err(e)  # 1.6.8.3 N5: "Chưa ghi được bản dịch" + ly do (toast loi)
                self.job_queue.put(("layout_done", self.t("log_layout_error", e=_safe_err(e))))

        # G3a: giu luong xuat de biet "dang ban" (khong chay nang cap offline
        # song song tren cung translator).
        # 1.6.8.3 X3/N1: danh dau file DANG GHI (khoa Xuat them cung file, nut ✕, nut Mo) + dong "Đang xuất".
        _xsrcs = set()
        for _s, _d in targets:
            try:
                _xsrcs.add(os.path.normcase(os.path.abspath(_s)))
            except (TypeError, ValueError):
                pass
        self._exporting_srcs = (getattr(self, "_exporting_srcs", None) or set()) | _xsrcs
        if not getattr(self, "_offline_upgrade_run", False):
            for _s, _d in targets:
                if _s in self.files:
                    self._set_file_phase(_s, FILE_PHASE_EXPORTING)
        self._layout_thread = threading.Thread(target=_run, daemon=True)
        self._layout_thread.start()
        try:
            self._refresh_run_buttons()  # G-24: nut Dung bat trong luc xuat
        except Exception:  # noqa: BLE001
            pass

    def _deliv_src_map(self):
        m = getattr(self, "_deliv_src", None)
        if m is None:
            m = self._deliv_src = {}
        return m

    def _made_rec(self, src, kind):
        """1.6.8.2: so ghi file DA GIAO cua 1 file goc trong phien (de lam them khi user doi "Xuất ra")."""
        m = getattr(self, "_made", None)
        if m is None:
            m = self._made = {}
        r = m.get(src)
        if r is None or r.get("kind") != kind:
            r = m[src] = {"kind": kind, "have": set(), "files": {}, "tried": set()}
        return r

    def _deliver_spec(self, src, dst, rep, spec):
        """Goi trong luong xuat, sau translate_pdf_layout cua 1 file co spec. Tra {"files": [...], "logs": [...]}.
        Sach PDF: Word (ban dich / song ngu) dung tu ban ghi cau truc; PDF o cache (khong chon) -> xoa sau khi dung
        Word; MOI Word loi + khong chon PDF -> chuyen PDF ra cho luu (khong mat ban dich) + 1 dong ly do.
        Anh: anh dich (neu chon) + ghi PDF cua anh vao ke hoach gop (_finish_merges)."""
        import shutil

        from . import save_open

        files, logs = [], []
        rec = self._made_rec(src, spec["kind"])
        want = spec["want"]
        rec["tried"] |= set(want)
        if rep.get("status") == "skipped":
            return {"files": files, "logs": logs}
        out_pdf = rep.get("output_path") or dst
        if spec["kind"] == "pdf":
            builds = [(m, spec.get(k)) for m, k in (("translation", "word_dst"), ("bilingual", "word_bi_dst"))
                      if spec.get(k)]
            words = []
            for i, (mode, wd) in enumerate(builds):
                _wx = {k: v for k, v in (getattr(self, "_wextra", None) or {}).items() if k not in ("pages", "split")}
                wp, wnote, _wr = build_word_flow(rep, mode, getattr(self, "_lang", "vi"), out_path=wd,
                                                 keep_struct=i < len(builds) - 1, extra=_wx)
                save_open.release(wd)
                if wp:
                    words.append(wp)
                    rec["have"].add("word" if mode == "translation" else "word_bi")
                    rec["files"]["word" if mode == "translation" else "word_bi"] = wp
                    logs.append(self.t("log_word_flow_done", path=wp))
                elif wnote and not spec.get("cache_pdf"):
                    logs.append("⚠ " + self.t(wnote, f=os.path.basename(src)))
            # 1.6.8.2 (parent muc 12): file con doan cho Google -> gan Word vao viec nang cap (nang cap online lam lai
            # ca Word); PDF nguon o cache GIU LAI cho viec do (het doan cho -> online_policy._drop_cache_dst xoa).
            keep_cache = False
            if words and pending_blocks_of(rep):
                try:
                    from .online_policy import PendingUpgrades as _PUx

                    keep_cache = _PUx().attach_extras(
                        out_pdf, words=[{"path": wp_, "mode": ("bilingual" if wp_.lower().endswith(".song-ngu.docx")
                                                               else "translation"),
                                         "lang": getattr(self, "_lang", "vi")} for wp_ in words])
                except Exception:  # noqa: BLE001
                    keep_cache = False
            sp = rep.get("word_struct_path")
            if sp and os.path.exists(sp) and not builds:
                pass
            elif sp and os.path.exists(sp):
                try:
                    os.remove(sp)
                except OSError:
                    pass
            if spec.get("cache_pdf") and not builds:
                # Lam them CHI ban PDF song ngu (PDF mono da giao truoc do): chuyen ban song ngu ra cho luu.
                _bi = rep.get("bilingual") if isinstance(rep.get("bilingual"), dict) else {}
                _dp = _bi.get("path")
                if _dp and os.path.exists(_dp):
                    fb, _n = self._plan_output(src, ext=".pdf", from_thread=True)
                    if fb is not None:
                        try:
                            _to = save_open.unique_path(os.path.join(os.path.dirname(fb), os.path.basename(_dp)),
                                                        reserve=False)
                            shutil.move(_dp, _to)
                            files.append(_to)
                            rec["have"].add("pdf_bi")
                            rec["files"]["pdf_bi"] = _to
                        except OSError:
                            pass
                        finally:
                            save_open.release(fb)
                for _x in (() if keep_cache else (out_pdf,)):
                    try:
                        os.remove(_x)
                        os.rmdir(os.path.dirname(_x))
                    except OSError:
                        pass
            elif spec.get("cache_pdf"):
                d = self._word_only_deliver(src, out_pdf, rep, words[0] if words else None, keep_pdf=keep_cache)
                files.extend(d["files"])
                logs.extend(d["logs"])
                for w in words[1:]:
                    if w not in files:
                        files.append(w)
                if not words and d["files"]:
                    rec["have"].add("pdf")  # du phong: PDF da ra cho luu
                    rec["files"]["pdf"] = d["files"][0]
                for f in files:
                    if f.lower().endswith(".pdf") and f not in rec["files"].values():
                        rec["have"].add("pdf_bi")
                        rec["files"]["pdf_bi"] = f
            else:
                files.append(out_pdf)
                rec["have"].add("pdf")
                rec["files"]["pdf"] = out_pdf
                _bi = rep.get("bilingual") if isinstance(rep.get("bilingual"), dict) else {}
                if _bi.get("path") and os.path.exists(_bi["path"]):
                    files.append(_bi["path"])
                    rec["have"].add("pdf_bi")
                    rec["files"]["pdf_bi"] = _bi["path"]
                files.extend(words)
            _m = self._deliv_src_map()
            for f in files:
                _m[os.path.normcase(os.path.abspath(f))] = src
            if files:
                self._output_paths[src] = files[0]
            return {"files": files, "logs": logs}
        # --- anh
        if "img" in want and not spec.get("cache_pdf"):
            if os.path.exists(out_pdf):
                files.append(out_pdf)
                rec["have"].add("img")
                rec["files"]["img"] = out_pdf
        plan = spec.get("merge_plan")
        if plan is not None:
            ip = rep.get("image_pdf_internal") or rep.get("image_fallback_pdf") or (
                out_pdf if str(out_pdf).lower().endswith(".pdf") else None)
            if ip and os.path.exists(ip):
                plan["items"][src] = (ip, bool(spec.get("cache_pdf")), dst)
        if files:
            self._output_paths[src] = files[0]
            self._deliv_src_map()[os.path.normcase(os.path.abspath(files[0]))] = src
        return {"files": files, "logs": logs}

    def _finish_merges(self, targets):
        """Gop PDF cua anh (1 ke hoach / dot xuat). 1 anh -> chep PDF dich ra cho luu; 2+ anh -> 1 PDF gop
        (thu tu ten tu nhien, 1 muc luc / anh). Gop loi -> giao TUNG PDF (khong mat ban dich) + 1 dong ly do."""
        import shutil

        from . import save_open

        logs = []
        plans = []
        for _s, d in targets:
            sp = (getattr(self, "_spec_done", None) or {}).get(d)
            if sp and sp.get("merge_plan") is not None and sp["merge_plan"] not in plans:
                plans.append(sp["merge_plan"])
        for plan in plans:
            items = plan["items"]
            if not items or not plan.get("dst"):
                continue
            order = [x for x in plan["srcs"] if x in items]
            out = plan["dst"]
            made = []
            try:
                if len(order) == 1:
                    tmp = os.path.join(os.path.dirname(out), "." + os.path.basename(out) + ".tmp")
                    shutil.copyfile(items[order[0]][0], tmp)
                    os.replace(tmp, out)
                    logs.append(self.t("log_img_pdf_done", path=out))
                else:
                    _p, n = merge_image_pdfs([(x, items[x][0]) for x in order], out)
                    logs.append(self.t("log_img_merged", n=len(order), p=n, path=out))
                made = [out]
            except Exception as e:  # noqa: BLE001 - gop loi -> giao tung PDF
                logs.append("⚠ " + self.t("log_img_merge_failed", e=_safe_err(e)))
                for x in order:
                    fb, _n = self._plan_output(x, ext=".pdf", from_thread=True)
                    if fb is None:
                        continue
                    try:
                        shutil.copyfile(items[x][0], fb)
                        made.append(fb)
                    except OSError:
                        pass
                    finally:
                        save_open.release(fb)
            finally:
                save_open.release(out)
            for x in order:
                rec = self._made_rec(x, "image")
                if made:
                    rec["have"].add("pdf")
                    rec["files"]["pdf"] = made[0] if len(made) == 1 else made[order.index(x)]
                ip, is_cache, d = items[x]
                if made:
                    self._delivered.setdefault(d, [])
                    for f in (made if len(made) == 1 else [made[min(order.index(x), len(made) - 1)]]):
                        if f not in self._delivered[d]:
                            self._delivered[d].append(f)
                if made and len(made) == 1:
                    try:  # 1.6.8.2 muc 12: anh con doan cho Google -> nang cap online thay DUNG trang anh nay trong PDF gop
                        from .online_policy import PendingUpgrades as _PUm

                        if _PUm().attach_extras(ip, merged={"path": made[0],
                                                            "title": os.path.basename(x) if len(order) > 1 else ""}):
                            continue  # giu PDF cua anh (viec nang cap dung no); het doan cho -> tu xoa
                    except Exception:  # noqa: BLE001
                        pass
                if is_cache:
                    try:  # PDF cua anh o cache (user khong chon tung file) -> xoa, da nam trong file gop
                        os.remove(ip)
                        os.rmdir(os.path.dirname(ip))
                    except OSError:
                        pass
            for f in made:
                self._deliv_src_map()[os.path.normcase(os.path.abspath(f))] = order[0]
        return logs

    def _reconcile_outputs(self):
        """1.6.8.2 (user 22:05 "chọn sau khi bắt đầu dịch"): file DA XONG trong phien ma lua chon "Xuất ra" hien
        tai can dinh dang no chua co -> lam THEM tu ban dich da luu: sach PDF / anh = xuat lai CHI tu ban dich da luu
        (cache_only + reuse_flagged: doan tach khac/chua co trong cache giu nguyen goc + vang + dem, 0 lan goi
        Google dich lai - gate MINOR 15/12); Office = tu file da dich
        (PDF qua Office / lay lai file Office tu cache). Bo bot dinh dang -> KHONG xoa file nao da giao.
        Dang dich / dang xuat -> hoan lai, chay khi xong (layout_done / het dot)."""
        made = getattr(self, "_made", None) or {}
        if not made:
            return 0
        _lt = getattr(self, "_layout_thread", None)
        if self._job_active() or (_lt is not None and _lt.is_alive()) or getattr(self, "_reconcile_busy", False):
            self._reconcile_pending = True
            return 0
        self._reconcile_pending = False
        lv = getattr(self, "layout_var", None)
        layout_on = True if lv is None else bool(lv.get())
        in_list = {os.path.normcase(os.path.abspath(f)) for f in (getattr(self, "files", None) or [])}
        want_map, office_jobs = {}, []
        for src, rec in list(made.items()):
            if os.path.normcase(os.path.abspath(src)) not in in_list:
                continue  # file da bo khoi danh sach -> khong lam them
            kind = rec.get("kind")
            if kind == "pdf" and not layout_on:
                continue
            miss = wanted_formats(self.settings, kind) - rec["have"] - rec["tried"]
            if not miss:
                continue
            if kind == "office":
                office_jobs.append((src, rec, miss))
            elif os.path.exists(src):
                want_map[src] = miss
        if not want_map and not office_jobs:
            return 0
        n = sum(len(m) for m in want_map.values()) + sum(len(m) for _s, _r, m in office_jobs)
        self.log("ⓘ " + self.t("log_reconcile_start", n=n))
        self.set_status(self.t("log_reconcile_start", n=n))
        self._reconcile_busy = bool(office_jobs)
        if want_map:
            targets = self._plan_spec_targets(list(want_map), want_map)
            for s0, d0 in targets:  # ghi "tried" ngay (khong lap vo tan neu 1 dinh dang loi)
                made[s0]["tried"] |= set(want_map[s0])
            if targets:
                self._reconcile_run = True
                self._reconcile_kept_n = 0
                self._auto_export_pending = [d for _s, d in targets]
                self._run_layout_export(targets, cache_only_srcs=set(want_map))
        if office_jobs:
            threading.Thread(target=self._reconcile_office, args=(office_jobs,), daemon=True).start()
        return n

    def _finish_reconcile(self, dsts, extra=None):
        """Ket thuc 1 luot lam them: Lich su + 1 dong trang thai (khong tu mo file, khong hop thoai)."""
        from . import save_open

        outs = list(extra or [])
        _dl = getattr(self, "_delivered", None) or {}
        for d0 in dsts or []:
            save_open.release(d0)
            outs.extend(x for x in (_dl.pop(d0, None) or []) if x and os.path.exists(x))
        outs = list(dict.fromkeys(outs))
        if outs:
            self._history_record(outs)
            self._job_outputs = list(dict.fromkeys(list(self._job_outputs) + outs))
            msg = self.t("log_reconcile_done", n=len(outs), names=", ".join(os.path.basename(o) for o in outs[:4])
                         + (" …" if len(outs) > 4 else ""))
        else:
            msg = self.t("log_reconcile_none")
        self.log("ⓘ " + msg)
        self.set_status(msg)
        if dsts:  # luot sach PDF/anh: bao ro so doan giu goc + vang (gate MINOR 15/12)
            _kept = int(getattr(self, "_reconcile_kept_n", 0) or 0)
            self._reconcile_kept_n = 0
            if _kept:
                self.log("ⓘ " + self.t("log_reconcile_kept", n=_kept))

    def _reconcile_office(self, jobs):
        """Luong nen: lam them dinh dang cho file Office da dich (khong dich lai)."""
        import shutil

        from . import save_open

        outs = []
        try:
            for src, rec, miss in jobs:
                rec["tried"] |= set(miss)
                of = rec.get("office_file")
                if not of or not os.path.exists(of):
                    continue
                if "same" in miss:  # file Office dich dang o cache (truoc chon chi PDF) -> chep ra cho luu
                    dst, _n = self._plan_output(src, ext=os.path.splitext(src)[1], from_thread=True)
                    if dst is not None:
                        try:
                            shutil.copyfile(of, dst)
                            rec["have"].add("same")
                            rec["files"]["same"] = dst
                            outs.append(dst)
                            self._deliv_src_map()[os.path.normcase(os.path.abspath(dst))] = src
                            self.job_queue.put(("log", self.t("log_office_done", path=dst)))
                        except OSError as e:
                            self.job_queue.put(("log", "⚠ " + _safe_err(e)))
                        finally:
                            save_open.release(dst)
                if "pdf" in miss:
                    _jo = list(self._job_outputs)
                    p = self._office_extra_pdf(src, of, want={"pdf"})
                    self._job_outputs = _jo  # lam them: khong doi danh sach file cua dot
                    if p:
                        outs.append(p)
        finally:
            self.job_queue.put(("reconcile_office_done", outs))

    def _word_only_deliver(self, src, cache_pdf, rep, wpath, keep_pdf=False):
        """1.6.8.2 "Xuất ra: Word / Word song ngữ" (goi trong luong xuat). Tra {"files": [...], "logs": [...]}.
        - Word dung duoc -> giao Word; PDF nguon (cache app) xoa.
        - Word loi / PDF co mat khau -> KHONG mat ban dich: chuyen PDF ra cho "Luu ban dich vao" + 1 dong ly do.
        - Ban PDF song ngu (user tick "Xuất thêm PDF song ngữ") -> luon chuyen ra canh file giao.
        Khong bao gio ghi de file cua user (ten trung -> (2), (3))."""
        import shutil

        from . import save_open

        files, logs = [], []
        pdf = rep.get("output_path") or cache_pdf
        if rep.get("status") == "skipped" or not os.path.exists(pdf):
            return {"files": files, "logs": logs}
        if wpath and os.path.exists(wpath):
            files.append(wpath)
            out_dir = os.path.dirname(wpath)
        else:
            fb, _n = self._plan_output(src, ext=".pdf", from_thread=True)
            if fb is None:
                return {"files": files, "logs": logs}
            try:
                shutil.move(pdf, fb)
                files.append(fb)
                key = "word_flow_locked" if rep.get("password") == "protected" else "word_flow_err"
                logs.append("⚠ " + self.t(key, f=os.path.basename(src)) + " "
                            + self.t("log_word_only_fallback", path=fb))
                pdf = None
            finally:
                save_open.release(fb)
            out_dir = os.path.dirname(fb)
        _bi = (rep.get("bilingual") or {}) if isinstance(rep.get("bilingual"), dict) else {}
        _dp = _bi.get("path")
        if _dp and os.path.exists(_dp) and os.path.normcase(os.path.dirname(os.path.abspath(_dp))) != \
                os.path.normcase(os.path.abspath(out_dir)):
            try:
                _to = save_open.unique_path(os.path.join(out_dir, os.path.basename(_dp)), reserve=False)
                shutil.move(_dp, _to)
                files.append(_to)
            except OSError:
                pass
        if pdf and os.path.exists(pdf) and not keep_pdf:
            try:
                os.remove(pdf)  # PDF nguon an (khong phai ban giao)
            except OSError:
                pass
        try:
            os.rmdir(os.path.dirname(cache_pdf))
        except OSError:
            pass
        _m = self._deliv_src_map()
        for f in files:
            _m[os.path.normcase(os.path.abspath(f))] = src
        if files:
            self._output_paths[src] = files[0]
        return {"files": files, "logs": logs}

    def _layout_report_text(self, rep, fmt):
        """Bao cao xuat 1 file (format_layout_report theo giao dien) + AE: dong
        muc luc (bookmark) CHI khi PDF co muc luc - dat ngay truoc dong canh bao."""
        format_layout_report = fmt  # pdf_translate.format_layout_report (truyen vao: nap tre)
        text = format_layout_report(rep, getattr(self, "_lang", "vi"))  # ngon ngu giao dien
        ol = rep.get("outline") or {}
        try:
            n = int(ol.get("entries") or 0)
        except (TypeError, ValueError, AttributeError):
            n = 0
        if n <= 0:
            return text
        k = int(ol.get("kept") or 0)
        if k:
            line = self.t("report_outline_partial", a=int(ol.get("translated") or 0) + int(ol.get("no_text") or 0),
                          n=n, k=k)
        else:
            line = self.t("report_outline_ok", n=n)
        lines = text.split("\n")
        heads = (self.t("lrep_nowarn"), self.t("lrep_warn", n=len(rep.get("warnings") or [])))
        idx = next((i for i, ln in enumerate(lines) if ln in heads), len(lines))
        lines.insert(idx, line)
        return "\n".join(lines)

    @staticmethod
    def _layout_rep_needs_attention(rep):
        """File xuat xong nhung co dieu user nen xem (offline, doan can kiem tra,
        so lech, giu nguyen vi loi, loi kiem chung, canh bao)."""
        try:
            return bool(
                rep.get("offline_blocks") or rep.get("review_blocks") or rep.get("num_fallback_blocks")
                or rep.get("num_kept_blocks") or rep.get("failure_reasons")
                or (rep.get("audit") or {}).get("errors") or rep.get("warnings")
                or rep.get("status") not in ("ok", "skipped", None)
            )
        except AttributeError:
            return True

    @staticmethod
    def _split_layout_report(text):
        """Bao cao xuat -> (tom tat, chi tiet, so muc chi tiet). Tom tat = moi
        dong khong thut le (ten file, so trang, trang thai, so doan, tieu de
        nhom co dem so); chi tiet = cac dong '  - ...' kem ten file + tieu de
        nhom cua chung. Khong bao gio lam mat dong nao."""
        summary, details, n = [], [], 0
        file_line = head = None
        for ln in text.split("\n"):
            if ln.startswith("  "):
                if file_line is not None:
                    details.append(file_line)
                    file_line = None
                if head is not None:
                    details.append(head)
                    head = None
                details.append(ln)
                n += 1
                continue
            summary.append(ln)
            if not ln.strip():
                file_line = head = None
                if details and details[-1] != "":
                    details.append("")
            elif file_line is None and head is None and (not summary[:-1] or not summary[-2].strip()):
                file_line, head = ln, None  # dong dau moi khoi = ten file
            else:
                head = ln
        while details and not details[-1].strip():
            details.pop()
        return "\n".join(summary).strip("\n"), "\n".join(details), n

    def _open_layout_done_dialog(self, text, written=None, wanted=None):
        """Hop "Xuat PDF giu nguyen bo cuc xong" kieu E7 (UIC): DONG KET LUAN
        truoc, tom tat tung file, chi tiet canh bao GAP sau nut '▸ Xem canh bao
        chi tiet (N)'; Sao chep (ca bao cao) + Dong. Truoc: messagebox dai."""
        meta = getattr(self, "_layout_done_meta", None)
        self._layout_done_meta = None
        old = getattr(self, "_layout_done_dialog", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except tk.TclError:
            pass
        summary, details, n_det = self._split_layout_report(text)
        if written is not None and wanted is not None and written < wanted:
            verdict, good = self.t("layout_verdict_write_fail", k=written, n=wanted), False
        elif isinstance(meta, dict):
            nf = int(meta.get("files") or 0)
            if meta.get("errors"):
                verdict, good = self.t("layout_verdict_errors", n=nf, e=int(meta["errors"])), False
            elif meta.get("attn"):
                verdict, good = self.t("layout_verdict_attn", n=nf, a=int(meta["attn"])), False
            elif nf:
                verdict, good = self.t("layout_verdict_ok", n=nf), True
            else:
                verdict, good = self.t("layout_verdict_skipped", k=int(meta.get("skipped") or 0)), True
        else:
            verdict, good = None, True
        pal = self._palette()
        win = tk.Toplevel(self)
        self._layout_done_dialog = win
        self._layout_done_text = text
        self._layout_done_verdict = verdict
        win.title(self.t("info_layout_done_title"))
        win.transient(self)
        try:
            win.configure(bg=pal["surface"])
        except (tk.TclError, KeyError):
            pass
        sh = max(360, self.winfo_screenheight() - 120)
        sw = max(480, self.winfo_screenwidth() - 80)
        _sc = self._ui_scale()
        win.geometry(f"{min(int(640 * _sc), sw)}x{min(int(420 * _sc), sh)}")
        win.minsize(min(440, sw), min(280, sh))
        btns = ttk.Frame(win)  # nut pack TRUOC -> luon thay du o cua so nho
        btns.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        ttk.Button(btns, text=self.t("report_close"), command=win.destroy).pack(side="right", padx=4)

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(((verdict + "\n\n") if verdict else "") + text)
                self.set_status(self.t("report_copied"))
            except tk.TclError:
                pass

        ttk.Button(btns, text=self.t("report_copy"), command=_copy).pack(side="right", padx=4)
        ttk.Button(btns, text="Sửa bản dịch",
                   command=lambda: (win.destroy(),
                                    self.open_edit_window(initial_filter="yellow"))).pack(side="left", padx=4)
        ttk.Label(win, text=self.t("info_layout_done_title"), font=_ui_font(13, bold=True)).pack(
            anchor="w", padx=12, pady=(12, 4)
        )
        body = ScrolledText(win, wrap="word", height=10, font=_ui_font(10), relief="flat")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        dark = bool(self.settings.get("dark_mode", False))
        try:
            body.configure(bg=pal["surface"], fg=pal["text"], insertbackground=pal["text"])
        except (tk.TclError, KeyError):
            pass
        body.tag_configure("verdict_ok", font=_ui_font(12, bold=True), foreground="#34D399" if dark else "#047857")
        body.tag_configure("verdict_bad", font=_ui_font(12, bold=True), foreground="#FBBF24" if dark else "#B45309")
        body.tag_configure("key", font=_ui_font(10, bold=True))
        if verdict:
            body.insert("end", verdict + "\n\n", "verdict_ok" if good else "verdict_bad")
        first = True
        for ln in summary.split("\n"):
            if not ln.strip():
                body.insert("end", "\n")
                first = True
                continue
            body.insert("end", ln + "\n", "key" if first else ())
            first = False
        self._layout_details_shown = False
        if details and n_det:
            tog = ttk.Button(btns, text=self.t("report_details_show", n=n_det))
            mark = {"i": None}

            def _toggle():
                body.configure(state="normal")
                if self._layout_details_shown:
                    body.delete(mark["i"], "end-1c")
                    tog.configure(text=self.t("report_details_show", n=n_det))
                    self._layout_details_shown = False
                else:
                    mark["i"] = body.index("end-1c")
                    body.insert("end", "\n" + details)
                    body.see(mark["i"])
                    tog.configure(text=self.t("report_details_hide"))
                    self._layout_details_shown = True
                body.configure(state="disabled")

            tog.configure(command=_toggle)
            tog.pack(side="left", padx=4)
            self._layout_details_btn = tog
        else:
            self._layout_details_btn = None
        body.configure(state="disabled")
        self._layout_done_body = body
        win.bind("<Escape>", lambda _e: win.destroy())
        try:
            win.lift()
            win.focus_set()
        except tk.TclError:
            pass
        return win

    def _show_report(self, silent=True):
        if not self.pages:
            if not silent:
                messagebox.showinfo(self.t("report_title"), self.t("report_none"))
            return
        # FIXH-P (G3g G-3) / FIXM: DANG o che do (3) -> doan that bai: goi y tai bo
        # offline, KHONG nhac Google; (1)/(2) -> tu dich lai khi dich vu ve.
        _failed = any(p.get("translate_error") for p in self.pages)
        _mark_offline_manual(self)  # FIXN (G3l M-2): truoc khi dem / viet bao cao
        rep = quality_report(
            self.pages,
            next_action=(self.t("report_next_retry_mode3") if _translate_mode_of(self) in ("offline_only", "unknown")
                         else self.t("report_next_retry")) if _failed else None,
        )
        text = format_report(
            rep,
            lang=getattr(self, "_lang", "vi"),
            src_lang=self._current_options().get("src_lang"),
        )
        # N3: danh dau ro trang co doan dich OFFLINE (chat luong thap hon) ngay
        # dau bao cao - se tu dich lai bang Google khi co lai.
        # FIXH-P (G3g G-3): trang dich offline theo che do (3) KHONG duoc hua "tu
        # dich lai bang Google" (khong tu nang cap) - dong rieng, khong co co ⚑.
        _offp = [str(i + 1) for i, p in enumerate(self.pages)
                 if p.get("offline") and not _page_mode3(p) and not p.get("offline_manual")]
        _offm = [str(i + 1) for i, p in enumerate(self.pages)
                 if p.get("offline") and not _page_mode3(p) and p.get("offline_manual")]
        if _offm:  # FIXN (G3l M-2): khong hua tu dich lai - bam Dich lai
            _shown = ", ".join(_offm[:12]) + (" …" if len(_offm) > 12 else "")
            text = self.t("report_offline_line_manual", n=len(_offm), pages=_shown) + "\n" + text
        _offq = [str(i + 1) for i, p in enumerate(self.pages) if p.get("offline") and _page_mode3(p)]
        if _offq:
            _shown = ", ".join(_offq[:12]) + (" …" if len(_offq) > 12 else "")
            text = self.t("report_mode3_offline_line", n=len(_offq), pages=_shown) + "\n" + text
        if _offp:
            _shown = ", ".join(_offp[:12]) + (" …" if len(_offp) > 12 else "")
            text = self.t("report_offline_line", n=len(_offp), pages=_shown) + "\n" + text
        # realfix D2 (F/P-F2): doan online co ky hieu y khoa lech ban goc.
        _rvp = [(i + 1, _page_review_n(p)) for i, p in enumerate(self.pages) if _page_review_n(p)]
        if _rvp:
            _shown = ", ".join(str(i) for i, _n in _rvp[:12]) + (" …" if len(_rvp) > 12 else "")
            text = self.t("report_symbol_review_line", n=sum(n for _i, n in _rvp), pages=_shown) + "\n" + text
        # 1.6.8: kiem thuat ngu thong nhat ca sach (chi bao cao) - app/term_consistency.py
        try:
            from . import term_consistency as _tc

            _o = self._current_options()
            _tr = _tc.check(self.pages, user_glossary=self.settings.get("glossary") or {},
                            medical=bool(_o.get("medical_glossary") or _o.get("specialty") == "medical"),
                            src_lang=_o.get("src_lang") or "en", dst_lang=_o.get("dst_lang") or "vi")
            _th, _td = _tc.format_lines(_tr, self.t)
            self._term_report = _tr
            if _th:
                text = _th + "\n" + text + "\n\n" + "\n".join(_td)
        except Exception:  # noqa: BLE001 - bao cao phu khong bao gio lam hong bao cao chinh
            pass
        # 1.6.8 lean 2: doi chieu lieu / don vi ca sach (chi bao cao) - app/dose_report.py
        try:
            from . import dose_report as _dr

            _o = self._current_options()
            _drr = _dr.check(self.pages, src_lang=_o.get("src_lang") or "en", dst_lang=_o.get("dst_lang") or "vi")
            _dh, _dd = _dr.format_lines(_drr, self.t)
            self._dose_report = _drr
            if _dh:
                text = _dh + "\n" + text + "\n\n" + "\n".join(_dd)
        except Exception:  # noqa: BLE001 - bao cao phu khong bao gio lam hong bao cao chinh
            pass
        if self._online_only():  # G3a: bao cao ghi ro che do
            text = self.t("mode_online_only") + "\n" + text
        text = self._user_report_text(text)  # G3a MAJOR-5: khong ma loi / ma doan
        # OCRV E7: dong KET LUAN dau hop (du / chua du + so doan chua dich + trang).
        _un = int(rep.get("untranslated_paragraphs") or 0)
        _fp = rep.get("failed_pages") or []
        if _un:
            _pg = ", ".join(str(x) for x in _fp[:12]) + (" …" if len(_fp) > 12 else "")
            verdict = (self.t("report_verdict_missing", n=_un, pages=_pg or "?"), False)
        elif int(rep.get("offline_paragraphs") or 0) + int(rep.get("offline_manual_paragraphs") or 0):
            verdict = (self.t("report_verdict_offline", n=int(rep.get("offline_paragraphs") or 0)
                              + int(rep.get("offline_manual_paragraphs") or 0)), False)
        elif int(rep.get("mode3_offline_paragraphs") or 0) and not self._range_limited_files():
            # FIXH-P (G-3): (3) la lua chon cua user -> du = du (khong ha muc).
            verdict = (self.t("report_verdict_mode3", p=int(rep.get("pages") or len(self.pages)),
                              n=int(rep["mode3_offline_paragraphs"])), True)
        elif self._range_limited_files():
            verdict = (self.t("report_verdict_range_ok", p=int(rep.get("pages") or len(self.pages))), True)
        else:
            verdict = (self.t("report_verdict_ok", p=int(rep.get("pages") or len(self.pages))), True)
        # RANGE: trang ngoai khoang = theo lua chon cua user (khong phai loi).
        _rl = self._range_limited_files()
        if _rl:
            from . import page_range as _PR

            text = "\n".join(self.t("range_report_line", name=os.path.basename(f), r=_PR.display(g) or "-",
                                     rest=_PR.display(_PR.complement(g, n))) for f, _k, n, g in _rl[:10]) + "\n" + text
        self._report_verdict = verdict
        self.log(verdict[0] + "\n" + text)
        if not silent:
            self._open_report_dialog(text, verdict=verdict)

    # Tieu de phan chi tiet trong format_report (vi/en/fr) - tach o day.
    @staticmethod
    def _report_heads(key):
        """Tieu de trong format_report (quality.REPORT_TEXT) o ca 3 ngon ngu."""
        from .quality import REPORT_TEXT

        return tuple(REPORT_TEXT[lg][key] for lg in ("vi", "en", "fr") if lg in REPORT_TEXT)

    @classmethod
    def _split_report(cls, text):
        """Tach bao cao: (tom tat, chi tiet). Khong co tieu de chi tiet ->
        (toan bo, ""). Khong bao gio lam mat dong nao."""
        for head in cls._report_heads("warn_head"):
            key = "\n" + head
            i = text.find(key)
            if i >= 0:
                return text[:i].rstrip("\n"), text[i + 1 :]
        return text, ""

    def _open_report_dialog(self, text, verdict=None):
        """Hop Bao cao chat luong (fix45 E7): TOM TAT truoc (do bao phu,
        trang xong, OCR, 'Can ban chu y' in dam), chi tiet tung trang GAP
        LAI sau nut '▸ Xem chi tiet (N muc)'. Co nut Sao chep + Dong.
        Truoc day: messagebox dai ca trang, chi tiet lan vao tom tat."""
        old = getattr(self, "_report_dialog", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except tk.TclError:
            pass
        summary, details = self._split_report(text)
        pal = self._palette()
        win = tk.Toplevel(self)
        self._report_dialog = win
        self._report_text_full = text
        win.title(self.t("report_quality_title"))
        win.transient(self)
        try:
            win.configure(bg=pal["surface"])
        except (tk.TclError, KeyError):
            pass
        sh = max(400, self.winfo_screenheight() - 120)
        sw = max(480, self.winfo_screenwidth() - 80)
        _sc = self._ui_scale()
        win.geometry(f"{min(int(720 * _sc), sw)}x{min(int(560 * _sc), sh)}")
        win.minsize(min(480, sw), min(320, sh))
        # Nut duoi cung pack TRUOC -> luon thay du cua so nho.
        btns = ttk.Frame(win)
        btns.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        ttk.Button(btns, text=self.t("report_close"), command=win.destroy).pack(side="right", padx=4)

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(text)
                self.set_status(self.t("report_copied"))
            except tk.TclError:
                pass

        self._report_copy_btn = ttk.Button(btns, text=self.t("report_copy"), command=_copy)
        self._report_copy_btn.pack(side="right", padx=4)
        lines = summary.split("\n")
        # OCRV E7: tieu de = dong "=== ... ===" (KHONG phai dong dau: truoc do co
        # the chen dong offline / ky hieu / che do -> tieu de dai bi cat, "===" lot
        # vao than). Cac dong chen truoc tieu de -> dua xuong ngay duoi ket luan.
        _ti = next((i for i, ln in enumerate(lines) if ln.strip().startswith("===")), None)
        if _ti is None:
            title, pre, lines = self.t("report_quality_title"), [], [""] + lines
        else:
            title, pre = lines[_ti].strip("= ").strip(), [ln for ln in lines[:_ti] if ln.strip()]
            lines = [lines[_ti]] + lines[_ti + 1:]
        ttk.Label(win, text=title, font=_ui_font(13, bold=True)).pack(
            anchor="w", padx=12, pady=(12, 4)
        )
        body = ScrolledText(win, wrap="word", height=12, font=_ui_font(10), relief="flat")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 4))
        dark = bool(self.settings.get("dark_mode", False))
        body.tag_configure("key", font=_ui_font(10, bold=True))
        body.tag_configure(
            "attn", font=_ui_font(10, bold=True), foreground="#FBBF24" if dark else "#B45309"
        )
        body.tag_configure("head", font=_ui_font(10, bold=True))
        try:
            body.configure(bg=pal["surface"], fg=pal["text"], insertbackground=pal["text"])
        except (tk.TclError, KeyError):
            pass
        attn_heads = self._report_heads("attention_head")
        body.tag_configure("verdict_ok", font=_ui_font(12, bold=True), foreground="#34D399" if dark else "#047857")
        body.tag_configure("verdict_bad", font=_ui_font(12, bold=True), foreground="#FBBF24" if dark else "#B45309")
        if verdict:
            body.insert("end", verdict[0] + "\n", "verdict_ok" if verdict[1] else "verdict_bad")
            _nw = 0
            _in_attn = False
            for ln in lines[1:]:
                if ln.strip() in attn_heads:
                    _in_attn = True
                elif _in_attn and ln.startswith("  • "):
                    _nw += 1
                elif _in_attn and ln.strip() and not ln.startswith(" "):
                    _in_attn = False
            if _nw:
                body.insert("end", self.t("report_verdict_warns", w=_nw) + "\n", "key")
        for ln in pre:
            body.insert("end", ln + "\n", "attn")
        if verdict or pre:
            body.insert("end", "\n")
        for i, ln in enumerate(lines[1:]):
            if not ln.strip():
                body.insert("end", "\n")
                continue
            if i < 2 and ":" in ln:
                # 2 dong dau: do bao phu + so trang xong -> in dam (y trong tam).
                body.insert("end", ln + "\n", "key")
            elif ln.strip() in attn_heads:
                body.insert("end", ln + "\n", "attn")
            elif not ln.startswith(" ") and ln.rstrip().endswith(":"):
                body.insert("end", ln + "\n", "head")
            else:
                body.insert("end", ln + "\n")
        n_det = sum(1 for ln in details.split("\n")[1:] if ln.strip())
        self._report_details_shown = False
        self._report_details_mark = None
        if details and n_det:
            self._report_toggle_btn = ttk.Button(
                btns, text=self.t("report_details_show", n=n_det)
            )

            def _toggle():
                if self._report_details_shown:
                    body.configure(state="normal")
                    body.delete(self._report_details_mark, "end-1c")  # giu newline cuoi cua Tk
                    body.configure(state="disabled")
                    self._report_toggle_btn.configure(text=self.t("report_details_show", n=n_det))
                    self._report_details_shown = False
                else:
                    body.configure(state="normal")
                    self._report_details_mark = body.index("end-1c")
                    body.insert("end", "\n" + details, "detail")
                    body.configure(state="disabled")
                    body.see(self._report_details_mark)
                    self._report_toggle_btn.configure(text=self.t("report_details_hide"))
                    self._report_details_shown = True

            self._report_toggle_btn.configure(command=_toggle)
            self._report_toggle_btn.pack(side="left", padx=4)
        else:
            self._report_toggle_btn = None
        body.configure(state="disabled")
        self._report_body = body
        # C3: dong bao cao bam duoc -> mo trinh sua dung trang/doan.
        try:
            from . import edit_review as _ER
            from . import user_edits as _UE
            _src = None
            for _p in (getattr(self, "pages", None) or []):
                if _p.get("source"):
                    _src = _p["source"]
                    break
            if not _src and getattr(self, "files", None):
                _src = self.files[0]
            _rows = []
            if _src:
                _store = self.translator.edit_store()
                _book = self.translator.set_book_context(_src)
                _segs = _store.list_segments(_book)
                _ocr_pages = getattr(self, "_ocr_pages", None) or [
                    {"page": _i + 1, "mean_conf": _p.get("ocr_conf")}
                    for _i, _p in enumerate(
                        getattr(self, "pages", None) or [])
                    if isinstance(_p.get("ocr_conf"), (int, float))]
                _rows = _ER.quality_rows(_segs, ocr_pages=_ocr_pages)
            if _rows:
                ttk.Label(win, text="Trang cần soát trước — bấm đúp để "
                                    "mở sửa đúng trang:",
                          font=_ui_font(10, bold=True)).pack(
                              anchor="w", padx=12, pady=(6, 2))
                _lb = tk.Listbox(win, height=min(8, len(_rows)))
                for _r in _rows:
                    _lb.insert("end", _r["text"])
                _lb.pack(fill="x", padx=12, pady=(0, 8))
                self._report_rows = _rows
                self._report_listbox = _lb

                def _jump(_e=None, _rows=_rows, _lb=_lb, _src=_src):
                    _sel = _lb.curselection()
                    if not _sel:
                        return
                    _r = _rows[_sel[0]]
                    self.open_edit_window(
                        _src, initial_filter="yellow",
                        initial_page=_r["page"],
                        initial_seg_key=_r["seg_key"] or None)
                _lb.bind("<Double-Button-1>", _jump)
        except Exception:  # noqa: BLE001 - bao cao phu khong hong hop chinh
            pass
        win.bind("<Escape>", lambda _e: win.destroy())
        try:
            win.lift()
            win.focus_set()
        except tk.TclError:
            pass
        return win

    # ------------------------------------------------------------------ cap nhat (A-26, V1)
    def _start_update_check(self, manual=False):
        """Kiem tra ban moi o luong nen: latest_release() co the mat ~10s
        khi mat mang nen khong goi o luong chinh. Ket qua ve queue.

        FIXN (G3l M-1): dang o che do (3) "Chỉ dịch offline" (chuoi hua "khong dung
        mang khi dang o che do nay") -> KHONG tu kiem tra luc mo app. ``manual=True``
        = user tu bam (vd "Thu lai" sau khi cap nhat that bai) -> van kiem."""
        if not manual and _translate_mode_of(self) == "offline_only":
            return

        def _run():
            try:
                state = update_mod.update_state()
            except Exception as e:  # noqa
                self.job_queue.put(("update_error", str(e)))
                return
            state = dict(state or {})
            # R11: "up-to-date" cung la ket qua khi mat mang -> ghi lai de nut "Kiem tra ban moi" noi dung
            state["last_check"] = getattr(update_mod, "LAST_CHECK", "ok")
            self.job_queue.put(("update_state", state))

        threading.Thread(target=_run, daemon=True).start()

    def _manual_update_check(self):
        """1.6.8 R11: Tro giup > Kiem tra ban moi. User tu bam -> kiem ca o che do Chi offline; ket qua noi ro
        (da moi nhat / co ban moi -> pill + tai nhu cu / khong ket noi duoc GitHub)."""
        if getattr(self, "_update_downloading", False):
            messagebox.showinfo(self.t("menu_check_update"), self.t("update_manual_busy"))
            return
        self._update_manual_pending = True
        self.log(self.t("update_manual_checking"))
        self._start_update_check(manual=True)

    def _report_manual_update(self, state):
        """R11: hien ket qua lan kiem tra do user bam (chi goi khi _update_manual_pending)."""
        self._update_manual_pending = False
        st = (state or {}).get("status")
        title = self.t("menu_check_update")
        if st == "up-to-date":
            if (state or {}).get("last_check") == "offline":
                messagebox.showwarning(title, self.t("update_manual_offline"))
            else:
                messagebox.showinfo(title, self.t("update_manual_latest", ver=config.VERSION))
        elif st in ("available", "staged"):
            key = "update_manual_staged" if st == "staged" else "update_manual_available"
            if messagebox.askyesno(title, self.t(key, tag=state.get("tag") or "", ver=config.VERSION)):
                self._on_update_pill_click()
        elif st == "blocked":
            messagebox.showwarning(title, self.t("update_manual_blocked"))
        elif st == "error":
            messagebox.showwarning(title, self.t("update_manual_offline"))
        else:
            messagebox.showinfo(title, self.t("update_manual_unsupported", ver=config.VERSION))

    def _apply_update_state(self, state):
        """Ve pill cap nhat o header theo trang thai (A-26)."""
        self._update_state = state or {}
        status = self._update_state.get("status", "up-to-date")
        tag = self._update_state.get("tag") or ""
        pill = getattr(self, "_update_pill", None)
        if pill is None:
            return
        if status == "up-to-date":
            pill.pack_forget()
            self.after_idle(self._fit_header)
            return
        if status == "available":
            pill.configure(
                text=self.t("update_pill_available", tag=tag),
                bg="#DBEAFE",
                fg="#1E40AF",
            )
        elif status == "staged":
            pill.configure(
                text=self.t("update_pill_staged", tag=tag),
                bg="#DCFCE7",
                fg="#166534",
            )
        elif status == "blocked":
            # Kho rieng tu: khong doc duoc release an danh -> noi ro 1 lan
            # trong nhat ky, pill mo trang Releases (khong im lang "moi nhat").
            pill.configure(
                text=self.t("update_pill_blocked"),
                bg="#FEF3C7",
                fg="#92400E",
            )
            if not getattr(self, "_update_blocked_logged", False):
                self._update_blocked_logged = True
                self.log(self.t("update_blocked_line"))
        else:  # "unsupported": khong tu cap nhat duoc (Linux / chua dong goi).
            pill.configure(
                text=self.t("update_pill_unsupported"),
                bg="#F1F5F9",
                fg="#475569",
            )
        pill.pack(side="right", padx=(0, 8))
        self.after_idle(self._fit_header)
        if getattr(self, "_retry_update_pending", False) and status in ("available", "staged"):
            self._retry_update_pending = False
            self._on_update_pill_click()

    def _fit_header(self):
        """fix45 E6: header chat (en/fr 125% + pill cap nhat) -> an dong huong
        dan '2 buoc' (da co cac the danh so 1-4) de pill KHONG bi cat chu.
        Pill cap nhat la thong tin can bam, uu tien hon dong huong dan."""
        head = getattr(self, "_header", None)
        steps = getattr(self, "_header_steps", None)
        if head is None or steps is None:
            return
        try:
            hw = head.winfo_width()
            if hw < 200:
                return
            others = sum(
                c.winfo_reqwidth() + 16 for c in head.winfo_children()
                if c is not steps and c.winfo_manager()
            )
            fits = others + steps.winfo_reqwidth() + 20 <= hw
            if fits and not steps.winfo_manager():
                first = head.winfo_children()[0]
                steps.pack(side="left", padx=(12, 0), after=first)
            elif not fits and steps.winfo_manager():
                steps.pack_forget()
        except tk.TclError:
            pass

    def _check_setup_failure(self):
        """v1.6.7: lan cap nhat bang Setup truoc that bai (app da tu mo lai ban
        cu) -> bao 1 cau de hieu + cho thu lai, khong de loi chi nam trong log."""
        try:
            line = update_mod.last_setup_failure()
        except Exception:
            line = None
        if not line:
            return
        update_mod.ack_setup_failure(line)
        self.log(line)
        if messagebox.askyesno(self.t("update_failed_title"), self.t("update_setup_failed")):
            self._retry_update_pending = True
            self._start_update_check(manual=True)  # FIXN: user bam co -> kiem ca o (3)

    def _on_update_pill_click(self, _event=None):
        """Bam pill cap nhat (A-26): co ban moi -> tai + staging o luong nen;
        da staging -> hoi roi cai; khong tu cap nhat duoc -> mo Releases."""
        if self._update_downloading:
            return
        state = self._update_state or {}
        status = state.get("status")
        if status == "available":
            self._update_downloading = True
            pill = getattr(self, "_update_pill", None)
            if pill is not None:
                pill.configure(
                    text=self.t("update_pill_downloading", tag=state.get("tag") or ""),
                    bg="#FEF3C7",
                    fg="#92400E",
                )
            threading.Thread(target=self._download_update_bg, daemon=True).start()
        elif status == "staged":
            self._install_staged_update()
        elif status == "unsupported":
            try:
                webbrowser.open(update_mod.RELEASES_PAGE)
            except Exception:
                pass
        elif status == "blocked":
            if messagebox.askyesno(
                self.t("update_blocked_title"), self.t("update_blocked_body")
            ):
                try:
                    webbrowser.open(update_mod.RELEASES_PAGE)
                except Exception:
                    pass

    def _on_update_download_failed(self, err):
        """v1.6.8.1: tai ban moi that bai (mang, sai kich thuoc, sai SHA-256...).
        Trang thai van la "available" -> bam pill la tai lai; pill doi chu
        "bam de thu lai"; hop canh bao noi ro ban dang dung khong bi doi."""
        state = dict(self._update_state or {})
        tag = state.get("tag") or ""
        if state.get("status") not in ("available", "staged"):
            state["status"] = "available"
        self._update_state = state
        pill = getattr(self, "_update_pill", None)
        if pill is not None:
            try:
                pill.configure(
                    text=self.t("update_pill_retry", tag=tag),
                    bg="#FEE2E2",
                    fg="#991B1B",
                )
                pill.pack(side="right", padx=(0, 8))
                self.after_idle(self._fit_header)
            except Exception:  # noqa: BLE001
                pass
        try:
            messagebox.showwarning(
                self.t("update_dl_failed_title"),
                self.t("update_dl_failed_body", tag=tag, ver=config.VERSION, e=str(err or "")),
            )
        except Exception:  # noqa: BLE001
            pass

    def _download_update_bg(self):
        """Tai + staging ban moi o luong nen (A-26)."""
        try:
            release = update_mod.latest_release()
            if release is None:
                raise RuntimeError(self.t("update_err_no_release"))
            install = update_mod.install_directory()
            if install is None:
                raise RuntimeError(self.t("update_err_no_install"))
            update_mod.stage_update(release, install)
        except Exception as e:  # noqa
            self.job_queue.put(("update_error", str(e)))
            return
        self.job_queue.put(("update_staged", release.tag))

    def _install_staged_update(self):
        """Cai ban da staging: hoi xac nhan -> khoi dong helper doi cho ->
        dong app (helper tu mo lai ban moi, co rollback)."""
        state = self._update_state or {}
        tag = state.get("tag") or ""
        if not messagebox.askyesno(
            self.t("update_confirm_install_title"),
            self.t("update_confirm_install_body", tag=tag),
        ):
            return
        try:
            install = update_mod.install_directory()
            if install is None:
                raise RuntimeError(self.t("update_err_no_install"))
            # GWIN P3: "Cua so rieng" chay tach roi (o lai sau khi app thoat) va
            # giu file SachDichPro.exe/_internal -> dong THAT truoc khi thay file,
            # va noi cho user biet (lan dich sau tu mo lai). Trinh duyet that
            # cua user KHONG bi dong (chi worker cua so rieng cua app).
            try:
                from .google_browser import persistent_worker_alive, shutdown_app_window

                if persistent_worker_alive():
                    self.set_status(self.t("update_closing_google"))
                    self.update_idletasks()
                    shutdown_app_window(worker=self.translator.take_browser_worker())
            except Exception:  # noqa: BLE001
                pass
            # R3-5: sao luu truoc cap nhat (dot/ban sua/TM/cai dat) de
            # quay lai mot cham neu ban moi co van de.
            try:
                from . import job_plan1688 as _jp_up
                _bk = _jp_up.backup_before_update(
                    config.BASE_DIR, config.VERSION, self.settings)
                self.log(f"ⓘ Đã sao lưu trước cập nhật vào {_bk['dir']}.")
            except Exception:  # noqa: BLE001 - sao luu loi khong chan cap nhat
                pass
            update_mod.launch_updater(install)
        except Exception as e:  # noqa
            messagebox.showerror(
                self.t("update_confirm_install_title"), self.t("update_error", e=_safe_err(e))
            )
            return
        self.destroy()

    # ------------------------------------------------------------------ xac minh Google (Nhom E, V1)
    def _lane_b_startup(self):
        """1.6.8.6: sao luu tu dong hang ngay + changelog ban moi (1 lan)."""
        try:
            from . import lane_b_extras as _lx

            _bk = _lx.backup_databases(config.BASE_DIR)
            if _bk.get("created") and _bk.get("files"):
                self.log("ⓘ Đã sao lưu tự động bộ nhớ dịch và bản sửa "
                         f"({', '.join(_bk['files'])}) vào {_bk['dir']}.")
            _lines = _lx.changelog_for(
                config.VERSION, self.settings.get("last_seen_version"))
            if _lines:
                self.log(f"ⓘ Có gì mới trong bản {config.VERSION}:")
                for _ln in _lines:
                    self.log("• " + _ln)
                self._auto_notice(
                    f"Có gì mới trong bản {config.VERSION}",
                    " ".join(_lines),
                    status=f"Bản {config.VERSION}: xem nhật ký để biết có gì mới.")
            if self.settings.get("last_seen_version") != config.VERSION:
                self.settings["last_seen_version"] = config.VERSION
                config.save_settings(self.settings)
            # C4/C5/R2-3: bao buoi sang + tu sao luu ban sua/tu dien.
            self._auto_backup_edits_tick()
            self._refresh_budget_line()
            _st = getattr(self, "_resume_state", None) or {}
            if _st.get("files"):
                from . import job_plan1688 as _jp_m
                from . import volume_budget as _vb_m
                _en, _se, _day, _re = _vb_m.settings_of(self.settings)
                _msg = _jp_m.morning_status(
                    os.path.basename(str(_st["files"][0])),
                    int(_st.get("done") or 0), int(_st.get("total") or 0),
                    _vb_m.today_totals()["chars"], _day, self._pace_cpp())
                self.log("ⓘ " + _msg)
                self.set_status(_msg)
        except Exception:  # noqa: BLE001 - sao luu/changelog khong chan app
            pass

    def restore_latest_backup(self):
        """Khoi phuc mot cham ban sao luu moi nhat (TM + ban sua)."""
        from . import lane_b_extras as _lx

        _list = _lx.list_backups(os.path.join(config.BASE_DIR, "backups"))
        if not _list:
            return []
        return _lx.restore_backup(config.BASE_DIR, _list[0]["dir"])

    # ------------------------------------------------ 1.6.8.8 lane B
    def _recognise_added(self, paths):
        """R2-1: them lai file dich do -> nhan dien theo noi dung, bao ro
        dich tiep (khong bat dau lai); cung ten khac noi dung -> canh bao,
        khong tron tien do."""
        try:
            from . import job_plan1688 as _jp
            for p in paths or []:
                ap = os.path.abspath(str(p))
                if ap not in self.files:
                    continue
                rec = _jp.recognise(config.BASE_DIR, ap)
                if rec["kind"] == "resume" and rec["done_pages"]:
                    self._recognised = getattr(self, "_recognised", {})
                    self._recognised[ap] = rec
                    msg = (f"Đã nhận ra sách dịch dở “{os.path.basename(ap)}”: "
                           f"{len(rec['done_pages'])}/{rec['total'] or '?'} trang đã xong"
                           + (" (file đã đổi tên/di chuyển)" if rec["moved"] else "")
                           + " — bấm “Dịch tiếp hôm nay” hoặc “Tiếp tục dịch”, "
                             "trang đã xong không dịch lại.")
                    self.log("ⓘ " + msg)
                    self.set_status(msg)
                    if not getattr(self, "_resume_state", None):
                        self._load_resume_state()
                elif rec["kind"] == "same_name_different":
                    msg = (f"Cảnh báo: “{os.path.basename(ap)}” trùng tên với sách "
                           "đang dịch dở nhưng nội dung khác — app không dùng "
                           "tiến độ của sách cũ cho file này.")
                    self.log("⚠ " + msg)
                    self._modal_or_notice(messagebox.showwarning,
                                          "File trùng tên, khác nội dung", msg,
                                          auto_value=None)
            self._refresh_budget_line()
        except Exception:  # noqa: BLE001 - nhan dien khong chan them file
            pass

    def _done_pages_for(self, path):
        done = set(self._partial_done_pages(path))
        rec = (getattr(self, "_recognised", {}) or {}).get(path)
        if rec:
            done |= {int(p) for p in rec.get("done_pages") or []}
        st = getattr(self, "_resume_state", None) or {}
        for p in st.get("pages") or []:
            if isinstance(p, dict) and p.get("source") == path and \
                    isinstance(p.get("page_in_file"), int):
                done.add(int(p["page_in_file"]))
        return sorted(done)

    def _pace_cpp(self):
        try:
            from . import daily_stats as _ds
            from . import job_plan1688 as _jp
            from . import volume_budget as _vb
            return _jp.pace_chars_per_page(_ds.load().get("pages", 0),
                                           _vb.today_totals()["chars"])
        except Exception:  # noqa: BLE001
            return 3200

    def _refresh_budget_line(self):
        """R2-3/C4: dong man hinh chinh - Google hom nay + trang con lai +
        ngay du kien xong (nhip that)."""
        lb = getattr(self, "budget_label", None)
        if lb is None:
            return
        try:
            from . import job_plan1688 as _jp
            from . import volume_budget as _vb
            _en, _sess, day_budget, _rest = _vb.settings_of(self.settings)
            used = _vb.today_totals()["chars"]
            remaining = 0
            done_total = ""
            for f in getattr(self, "files", []) or []:
                if file_kind(f) == "pdf":
                    total = pdf_page_count(f) or 0
                    done = len(self._done_pages_for(f))
                    remaining += max(0, total - done)
                    if total and not done_total:
                        done_total = f"Trang {done}/{total} · "
            lb.configure(text=done_total + _jp.budget_line(
                used, day_budget, remaining, self._pace_cpp()))
        except Exception:  # noqa: BLE001
            pass

    def _today_plan(self):
        from . import job_plan1688 as _jp
        from . import volume_budget as _vb
        pdfs = [f for f in (self.files or []) if file_kind(f) == "pdf"]
        if not pdfs:
            return None, None
        path = pdfs[0]
        total = pdf_page_count(path) or 0
        _en, _sess, day_budget, _rest = _vb.settings_of(self.settings)
        used = _vb.today_totals()["chars"]
        priority = (self.settings.get("priority_chapters") or {}).get(path)
        # Diem loai tru lane A: trang/doan danh dau khong can dich nam o
        # settings["no_translate_pages"][path] khi tich hop -> khong gui.
        excluded = list(((self.settings.get("no_translate_pages") or {})
                         .get(path) or []))
        try:
            from . import user_edits as _UE
            _segs = self.translator.edit_store().list_segments(
                _UE.book_id_for_file(path))
            excluded += _jp.excluded_pages_from_segments(_segs)
        except Exception:  # noqa: BLE001 - danh muc loi thi ke hoach nhu cu
            pass
        plan = _jp.plan_today_excluding(
            total, self._done_pages_for(path), excluded,
            day_remaining=max(0, day_budget - used),
            chars_per_page=self._pace_cpp(), priority=priority)
        return path, plan

    def _today_start(self):
        """R3-1+C4: mot nut - chon trang vua ngan sach ngay con lai (chuong
        uu tien truoc), dich ngay, cong ngan sach tu dung o tran ngay."""
        if self._job_active():
            self.set_status("Đang dịch — “Dịch tiếp hôm nay” dùng khi đợt "
                            "hiện tại tạm dừng hoặc đã xong.")
            return False
        if not self.files:
            self._modal_or_notice(messagebox.showwarning,
                                  self.t("warn_no_files_title"),
                                  self.t("warn_no_files_body"))
            return False
        try:
            path, plan = self._today_plan()
        except Exception as e:  # noqa: BLE001
            self.set_status(f"Chưa tính được phần dịch hôm nay: {_safe_err(e)}")
            return False
        if path is None:
            # Office/anh: khong chia trang duoc -> dich thuong, cong ngan
            # sach van dung o tran ngay giua file.
            self.log("ⓘ Dịch tiếp hôm nay: file không phải PDF nên dịch "
                     "theo đợt thường, vẫn tự dừng khi chạm trần ngày.")
            self._start_job()
            return True
        if not plan["pages"]:
            msg = ("Hôm nay đã hết ngân sách Google an toàn "
                   f"(còn {plan['day_remaining']} ký tự) hoặc sách đã xong — "
                   "mai bấm “Dịch tiếp hôm nay” để dịch tiếp đúng chỗ.")
            self.log("ⓘ " + msg)
            self.set_status(msg)
            self._refresh_budget_line()
            return False
        from . import page_range as _PR
        spec = _PR.to_spec(set(plan["pages"]))
        self._range_set_box(spec)
        self.log(f"ⓘ Dịch tiếp hôm nay: trang {spec} "
                 f"(ước tính {plan['est_chars']} ký tự, còn lại hôm nay "
                 f"{plan['day_remaining']} ký tự; tự dừng khi chạm trần ngày).")
        if getattr(self, "_resume_state", None) and self._can_resume():
            return bool(self._resume_job())
        self._start_job()
        return True

    def _set_queue_priority(self, path, level):
        """A1: uu tien hang doi bang nut/menu that, luu settings, sap lai."""
        from . import job_plan1688 as _jp
        _jp.set_queue_priority(self.settings, path, level)
        config.save_settings(self.settings)
        self.files = self._run_files_now() if not self._job_active() else self.files
        self._refresh_file_list()
        self.set_status("Đã đặt ưu tiên cao — file này dịch trước."
                        if level else "Đã bỏ ưu tiên cao.")

    def _chapter_pick(self, chapters, lb):
        sel = lb.curselection()
        return chapters[sel[0]] if sel else None

    def _chapter_first(self, path, chapters, lb, win):
        ch = self._chapter_pick(chapters, lb)
        if not ch:
            return
        _title, a, b = ch
        prio = dict(self.settings.get("priority_chapters") or {})
        prio[path] = [a, b]
        self.settings["priority_chapters"] = prio
        config.save_settings(self.settings)
        self._range_set_box(f"{a}-{b}" if b > a else str(a))
        win.destroy()
        self.log(f"ⓘ Ưu tiên dịch chương “{_title}” (trang {a}–{b}) trước; "
                 "trang đã xong của chương không dịch lại.")
        if not self._job_active():
            self._start_job()

    def _chapter_export(self, path, chapters, lb, win):
        ch = self._chapter_pick(chapters, lb)
        if not ch:
            return
        _title, a, b = ch
        win.destroy()
        self.log(f"ⓘ Xuất riêng chương “{_title}” (trang {a}–{b}) từ bản "
                 "dịch đã có, không gọi Google/Lens.")
        if self._job_active() and not self._user_pause.is_set():
            self._export_now_resume_after = True
            self._pause_job()

            def _wait(_n=[0]):
                if not getattr(self, "_pause_idle_seen", False) and _n[0] < 300:
                    _n[0] += 1
                    self.after(200, _wait)
                    return
                self._export_chapter_run(path, _title, a, b)
            self.after(200, _wait)
            return
        self._export_chapter_run(path, _title, a, b)

    def _export_chapter_run(self, path, title, a, b):
        """Xuat 1 file CHI gom trang chuong: dung ban dich da co
        (cache-only 0 Google/Lens), trang chua dich giu goc + vang."""
        from . import save_open
        dst, _n = self._plan_output(path, ext=".pdf")
        if dst is None:
            self.set_status("Chưa xác định được nơi lưu file chương.")
            return False
        save_open.release(dst)
        stem, ext = os.path.splitext(dst)
        dst = save_open.unique_path(f"{stem}-chuong{a}-{b}{ext}")
        opts = dict(self._current_options(), overwrite=True,
                    page_range=f"{a}-{b}", _cache_only=True)
        self.set_status(f"Đang xuất riêng chương trang {a}–{b}…")

        def _run():
            tmp = dst + ".tmp.pdf"
            try:
                from .pdf_translate import translate_pdf_layout
                with self.translator.cache_only(), \
                        self.translator.reuse_flagged():
                    rep = translate_pdf_layout(
                        path, tmp, self.translator, opts,
                        self._tesseract_cmd())
                import fitz
                with fitz.open(tmp) as doc:
                    out = fitz.open()
                    out.insert_pdf(doc, from_page=a - 1, to_page=b - 1)
                    # 1.6.8.9: dau trang chuong + muc luc con doi ve trang file
                    _toc = [[1, title, 1]] + [
                        [min(lvl + 1, 6), t, pg - a + 1]
                        for lvl, t, pg in doc.get_toc() if a <= pg <= b]
                    out.set_toc(_toc)
                    out.save(dst, garbage=3, deflate=True)
                    out.close()
                os.remove(tmp)
                self.job_queue.put(("log",
                    f"✓ Đã xuất riêng chương “{title}” trang {a}–{b}: "
                    f"{os.path.basename(dst)} "
                    f"({int(rep.get('flag_marks') or 0)} chỗ vàng)."))
                self.job_queue.put(("chapter_export_done", dst))
            except Exception as e:  # noqa: BLE001
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                self.job_queue.put(("log",
                    f"⚠ Xuất riêng chương chưa được: {_safe_err(e)}"))
            finally:
                if getattr(self, "_export_now_resume_after", False):
                    self._export_now_resume_after = False
                    self.job_queue.put(("export_now_resume", None))
        threading.Thread(target=_run, daemon=True).start()
        return True

    def _partial_priority_dialog(self, path):
        """1.6.9.2: chon sheet/trang chieu/chuong dich truoc, xuat
        mot phan (phan con lai goc + vang + dem), dich tiep sau
        khong dich lai phan da xong (bo nho dich). Chuong PDF dung
        hop thoai Chuong san co."""
        from . import core1692_b as _c1692
        from . import job_plan1688 as _jp

        units = _c1692.list_units(path)
        if not units:
            self.set_status("File này không chia được thành "
                            "sheet/trang chiếu/chương để dịch ưu tiên.")
            return False
        entry = _jp.partial_priority_for(config.BASE_DIR, path)
        chosen = set(entry.get("selected") or []) if entry else set()
        done = set(entry.get("done") or []) if entry else set()
        win = tk.Toplevel(self)
        win.title(f"Dịch ưu tiên một phần — {os.path.basename(path)}")
        win.transient(self)
        ttk.Label(
            win, wraplength=640, justify="left",
            text="Chọn phần dịch trước (bấm giữ Ctrl để chọn nhiều). "
                 "Phần còn lại giữ nguyên gốc + tô vàng + đếm rõ khi "
                 "xuất; dịch tiếp sau không dịch lại phần đã xong.").pack(
            anchor="w", padx=10, pady=(10, 4))
        lb = tk.Listbox(win, width=84, height=min(20, len(units)),
                        selectmode="extended", exportselection=False)
        lb.pack(fill="both", expand=True, padx=10, pady=6)
        for i, u in enumerate(units):
            mark = " · đã dịch xong" if u["id"] in done else ""
            lb.insert("end", f"{u['label']} — {u['chars']} ký tự{mark}")
            if u["id"] in chosen:
                lb.selection_set(i)
        status = ttk.Label(win, text="", style="Muted.TLabel",
                           wraplength=640)
        status.pack(anchor="w", padx=10)

        def _selected():
            return [units[i]["id"] for i in lb.curselection()]

        def _first():
            sel = _selected()
            if not sel:
                status.configure(text="Hãy chọn ít nhất một phần.")
                return
            _jp.set_partial_priority(config.BASE_DIR, path, sel,
                                     done_ids=sorted(done))
            plan = _c1692.plan_partial(units, sel)
            win.destroy()
            self.log("ⓘ " + plan["summary_vi"])
            self.set_status(plan["summary_vi"])
            if not self._job_active():
                self._start_job()

        def _rest():
            _jp.set_partial_priority(config.BASE_DIR, path, [],
                                     done_ids=sorted(done | chosen))
            win.destroy()
            msg = ("Dịch tiếp phần còn lại của "
                   f"{os.path.basename(path)}; phần đã xong lấy từ bộ "
                   "nhớ dịch, không gọi Google lại.")
            self.log("ⓘ " + msg)
            self.set_status(msg)
            if not self._job_active():
                self._start_job()

        def _export_partial():
            win.destroy()
            if not self._export_now():
                self.set_status(
                    "Chưa có phần đã dịch để xuất; hãy dịch phần đã "
                    "chọn trước, rồi bấm “Xuất file đã dịch”.")

        row = ttk.Frame(win)
        row.pack(pady=(4, 10))
        ttk.Button(row, text="Dịch phần đã chọn trước",
                   command=_first).pack(side="left", padx=3)
        ttk.Button(row, text="Xuất phần đã dịch ngay",
                   command=_export_partial).pack(side="left", padx=3)
        ttk.Button(row, text="Dịch tiếp phần còn lại",
                   command=_rest).pack(side="left", padx=3)
        ttk.Button(row, text="Đóng",
                   command=win.destroy).pack(side="left", padx=3)
        return True

    def _backup_now(self):
        """A1: sao luu ngay (TM + ban sua + dot do + cai dat)."""
        try:
            from . import lane_b_extras as _lx
            # Ban sao cung ngay da co thi tao ban pre-update rieng co gio.
            from . import job_plan1688 as _jp
            res = _jp.backup_before_update(config.BASE_DIR, config.VERSION,
                                           self.settings)
            msg = (f"Đã sao lưu {len(res['files'])} mục vào {res['dir']}.")
            self.log("ⓘ " + msg)
            self.set_status(msg)
            return res
        except Exception as e:  # noqa: BLE001
            self.set_status(f"Sao lưu chưa được: {_safe_err(e)}")
            return None

    def _restore_backup_dialog(self):
        """A1: chon ban sao luu -> xac nhan -> khoi phuc mot cham."""
        if self._job_active():
            self.set_status("Đang dịch — hãy tạm dừng/dừng hẳn trước khi "
                            "khôi phục sao lưu.")
            return False
        from . import job_plan1688 as _jp
        from . import lane_b_extras as _lx
        cands = []
        for b in _lx.list_backups(os.path.join(config.BASE_DIR, "backups")):
            cands.append((f"{b.get('date', '')} — {os.path.basename(b['dir'])}",
                          b["dir"], "daily"))
        for b in _jp.list_state_backups(config.BASE_DIR):
            # 1.6.9.2 don giao dien: ban truoc cap nhat ghi ro o day
            # (truoc la nut rieng "Quay lai ban truoc cap nhat" trung
            # dung danh sach nay) + ban tu sao luu ban sua/tu dien
            # thanh 1 dong (truoc la nut rieng) - khong mat duong nao.
            _tag = (" — trước cập nhật" if b.get("kind") == "pre-update"
                    else "")
            cands.append((f"{b.get('created_at', '')} — "
                          f"{os.path.basename(b['dir'])}{_tag}",
                          b["dir"], "state"))
        _auto_dir = str(self.settings.get("auto_backup_dir") or "").strip()
        if _auto_dir and _jp.latest_auto_backup(_auto_dir):
            cands.append(("Bản tự sao lưu bản sửa/từ điển mới nhất "
                          f"({_auto_dir})", _auto_dir, "auto"))
        if not cands:
            messagebox.showinfo("Khôi phục sao lưu",
                                "Chưa có bản sao lưu nào. Bấm “Sao lưu ngay” "
                                "trước, hoặc để app tự sao lưu mỗi ngày.")
            return False
        win = tk.Toplevel(self)
        win.title("Khôi phục sao lưu")
        win.transient(self)
        ttk.Label(win, text="Chọn bản sao lưu để khôi phục (bản hiện tại "
                            "được giữ lại riêng trước khi ghi đè):",
                  wraplength=520).pack(anchor="w", padx=10, pady=(10, 4))
        lb = tk.Listbox(win, width=76, height=min(14, len(cands)))
        lb.pack(fill="both", expand=True, padx=10, pady=6)
        for label, _d, _k in cands:
            lb.insert("end", label)
        lb.selection_set(0)

        def _do():
            sel = lb.curselection()
            if not sel:
                return
            _label, d, kind = cands[sel[0]]
            if not messagebox.askyesno(
                    "Khôi phục sao lưu",
                    f"Khôi phục bản {_label}?\nBộ nhớ dịch, bản sửa, đợt "
                    "dang dở và cài đặt sẽ về đúng bản đó."):
                return
            if kind == "auto":
                win.destroy()
                self._restore_auto_backup()
                return
            restored = (_lx.restore_backup(config.BASE_DIR, d)
                        if kind == "daily"
                        else _jp.restore_state_backup(config.BASE_DIR, d))
            win.destroy()
            if restored:
                msg = (f"Đã khôi phục {len(restored)} mục: "
                       f"{', '.join(restored)}. Hãy mở lại app để dùng "
                       "đúng trạng thái đã khôi phục.")
                self.log("ⓘ " + msg)
                messagebox.showinfo("Khôi phục sao lưu", msg)
            else:
                messagebox.showerror(
                    "Khôi phục sao lưu",
                    "Bản sao lưu không qua kiểm tra nên app không ghi đè "
                    "gì cả. Hãy chọn bản khác.")
        ttk.Button(win, text="Khôi phục bản đã chọn", command=_do).pack(pady=(0, 10))
        return True

    def _cleanup_cache_dialog(self):
        """R3-4: xem danh sach dem se xoa + xac nhan truoc khi xoa."""
        from . import job_plan1688 as _jp
        plan = _jp.cache_cleanup_plan(config.BASE_DIR, min_age_days=0)
        if not plan["items"]:
            messagebox.showinfo("Dọn đệm an toàn",
                                "Không có đệm cũ nào để dọn. Bản dịch, bản "
                                "sửa và từ điển luôn được giữ.")
            return False
        win = tk.Toplevel(self)
        win.title("Dọn đệm an toàn")
        win.transient(self)
        ttk.Label(win, text="Chỉ xoá đệm dựng lại được dưới đây. Bản dịch, "
                            "bản sửa, từ điển và đợt dang dở không bị đụng tới:",
                  wraplength=560).pack(anchor="w", padx=10, pady=(10, 4))
        lb = tk.Listbox(win, width=82, height=min(16, len(plan["items"])))
        lb.pack(fill="both", expand=True, padx=10, pady=6)
        for it in plan["items"]:
            lb.insert("end", f"{it['label']} — {_jp.fmt_bytes(it['bytes'])}")
        ttk.Label(win, text=f"Tổng sẽ giải phóng khoảng "
                            f"{_jp.fmt_bytes(plan['total_bytes'])}.").pack(
            anchor="w", padx=10)

        def _do():
            res = _jp.cache_cleanup_execute(config.BASE_DIR, plan)
            win.destroy()
            msg = (f"Đã dọn đệm, giải phóng {_jp.fmt_bytes(res['freed_bytes'])} "
                   f"({len(res['removed'])} mục).")
            self.log("ⓘ " + msg)
            messagebox.showinfo("Dọn đệm an toàn", msg)
        row = ttk.Frame(win)
        row.pack(pady=10)
        ttk.Button(row, text="Xoá đúng danh sách trên", command=_do).pack(side="left", padx=4)
        ttk.Button(row, text="Huỷ", command=win.destroy).pack(side="left", padx=4)
        return True

    def _rollback_update_dialog(self):
        """R3-5: quay lai trang thai truoc cap nhat, giu dot/ban sua."""
        if self._job_active():
            self.set_status("Đang dịch — hãy dừng hẳn trước khi quay lại "
                            "bản trước cập nhật.")
            return False
        from . import job_plan1688 as _jp
        backs = [b for b in _jp.list_state_backups(config.BASE_DIR)
                 if b.get("kind") == "pre-update"]
        if not backs:
            messagebox.showinfo(
                "Quay lại bản trước cập nhật",
                "Chưa có bản sao lưu trước cập nhật nào. App tự sao lưu "
                "trước mỗi lần cài bản mới.")
            return False
        b = backs[0]
        if not messagebox.askyesno(
                "Quay lại bản trước cập nhật",
                f"Khôi phục trạng thái trước cập nhật lúc "
                f"{b.get('created_at', '')} (bản {b.get('version', '?')})?\n"
                "Đợt dang dở, bản sửa và bộ nhớ dịch về đúng lúc đó."):
            return False
        restored = _jp.restore_state_backup(config.BASE_DIR, b["dir"])
        if restored:
            msg = (f"Đã quay lại trạng thái trước cập nhật "
                   f"({len(restored)} mục). Hãy mở lại app.")
            self.log("ⓘ " + msg)
            messagebox.showinfo("Quay lại bản trước cập nhật", msg)
            return True
        messagebox.showerror("Quay lại bản trước cập nhật",
                             "Bản sao lưu không qua kiểm tra nên app không "
                             "ghi đè gì cả.")
        return False

    def _auto_backup_edits_tick(self):
        """C5: tu sao luu ban sua/tu dien sang thu muc user chon (1 lan/ngay)."""
        folder = str(self.settings.get("auto_backup_dir") or "").strip()
        if not folder:
            return None
        try:
            from . import job_plan1688 as _jp
            latest = _jp.latest_auto_backup(folder)
            if latest and time.strftime("%Y%m%d") in os.path.basename(latest):
                return None
            res = _jp.auto_backup_edits(config.BASE_DIR, folder, self.settings)
            if res:
                self.log(f"ⓘ Đã tự sao lưu bản sửa và từ điển vào {res['dir']}.")
            return res
        except Exception:  # noqa: BLE001
            return None

    def _restore_auto_backup(self):
        folder = str(self.settings.get("auto_backup_dir") or "").strip()
        if not folder:
            messagebox.showinfo("Khôi phục bản sửa/từ điển",
                                "Hãy chọn thư mục sao lưu tự động trước "
                                "(Cài đặt > Nâng cao).")
            return False
        from . import job_plan1688 as _jp
        res = _jp.restore_auto_backup(config.BASE_DIR, folder)
        if not res["restored"]:
            messagebox.showerror("Khôi phục bản sửa/từ điển",
                                 "Chưa có bản sao lưu hợp lệ trong thư mục đó.")
            return False
        gloss = res.get("glossary") or {}
        for k in ("glossary", "book_glossaries", "never_translate"):
            if k in gloss:
                self.settings[k] = gloss[k]
        config.save_settings(self.settings)
        msg = f"Đã khôi phục bản sửa và từ điển từ {res['dir']}."
        self.log("ⓘ " + msg)
        messagebox.showinfo("Khôi phục bản sửa/từ điển", msg)
        return True

    def _checkpoint1688(self, phase=None):
        """A5: ghi tien do moi pha (dich/ghi/xuat) + nhan dien sach, ke ca
        khi tat tu dich tiep sau khoi dong lai. Mat dien -> mo lai tiep
        dung cho; ban sua nam trong user_edits.db (commit tung lan luu)."""
        try:
            job = self._job_active()
            layout = getattr(self, "_layout_thread", None)
            writing = bool(layout is not None and layout.is_alive())
            exporting = bool(getattr(self, "_partial_exporting", False))
            if not (job or writing or exporting):
                return False
            if phase is None:
                phase = "export" if (writing or exporting) and not job else None
            now = time.monotonic()
            key = (phase, len(getattr(self, "pages", []) or []),
                   int(self.progress["value"]) if hasattr(self, "progress") else 0)
            if key == getattr(self, "_ck1688_key", None) and \
                    now - getattr(self, "_ck1688_at", 0) < 15:
                return False
            self._ck1688_key, self._ck1688_at = key, now
            from . import auto_resume as _ar
            from . import job_plan1688 as _jp
            st = self._snapshot_state(phase=phase)
            ok = _ar.write_state(config.BASE_DIR, st)
            for f in st.get("files") or []:
                if file_kind(f) == "pdf":
                    _jp.register_partial(
                        config.BASE_DIR, f, self._done_pages_for(f),
                        pdf_page_count(f) or 0,
                        phase=phase or "translate",
                        opts_key=str(getattr(self, "_job_key", "") or ""))
            return ok
        except Exception:  # noqa: BLE001 - checkpoint khong hong dot
            return False

    # ---- (2) bang trang thai khi Google chan / CAPTCHA / mat mang ----
    def _build_wait_panel(self, parent):
        card = ttk.Frame(parent)
        self._wait_panel_msg = _UserLabel(card, text="", style="Warn.TLabel",
                                          justify="left")
        self._wait_panel_msg.pack(side="left", fill="x", expand=True,
                                  padx=(4, 6))
        self.btn_wait_verify = ttk.Button(
            card, text="Mở cửa sổ xác minh",
            command=self._open_verify_window)
        self.btn_wait_verify.pack(side="right", padx=4)
        card.bind("<Configure>", lambda _e: card.winfo_width() > 100 and
                  self._wait_panel_msg.configure(
                      wraplength=max(200, card.winfo_width() - 190)), add="+")
        return card

    def _open_verify_window(self):
        """Mo DUNG cua so xac minh: hop xac minh dang mo thi dua len truoc,
        khong thi mo cua so Google cua phien dich. Khong tu bam CAPTCHA."""
        win = getattr(self, "_verify_dialog", None)
        try:
            if win is not None and win.winfo_exists():
                win.lift()
                win.focus_force()
                return True
        except Exception:  # noqa: BLE001
            pass
        url = getattr(self.translator, "last_verification_url", None)
        if url:
            try:
                open_verification_in_browser(url)
                return True
            except Exception:  # noqa: BLE001
                pass
        return self._open_google_window()

    def _sync_wait_panel(self):
        """Cap nhat bang trang thai + dem nguoc moi giay khi dang cho.
        Khong chuong, khong nhap nhay (user da tu choi 2026-12-09)."""
        card = getattr(self, "_wait_panel", None)
        if card is None:
            return
        try:
            waiting = getattr(self, "_waiting_online", None)
            budget = getattr(self, "_budget_notice", None)
            if not waiting and not budget:
                if card.winfo_manager():
                    card.pack_forget()
                return
            from . import job_plan1688 as _jp
            reason, retry_at = waiting or ("blocked", None)
            if budget and not waiting:
                gate = getattr(self, "_budget_gate", None)
                dec = getattr(gate, "last_decision", None) or {}
                retry_at = dec.get("resume_at")
            try:
                done = int(self.progress["value"])
                total = int(self.progress["maximum"])
            except Exception:  # noqa: BLE001
                done, total = 0, 0
            kind = _jp.classify_wait(
                reason, has_verify_box=self._verify_dialog_open())
            panel = _jp.wait_panel(kind, done, total, retry_at)
            self._wait_panel_kind = kind
            self._wait_panel_msg.configure(text=panel["text"])
            # Nut mo cua so xac minh chi khi co o that can tich.
            if kind == "verify":
                if not self.btn_wait_verify.winfo_manager():
                    self.btn_wait_verify.pack(side="right", padx=4)
            elif self.btn_wait_verify.winfo_manager():
                self.btn_wait_verify.pack_forget()
            if not card.winfo_manager():
                card.pack(fill="x", padx=6, pady=(0, 2),
                          before=self._run_row2)
        except Exception:  # noqa: BLE001
            pass

    # ---- (3) man hinh kiem tra nhanh truoc khi dich ----
    def _preflight_data(self):
        from . import job_plan1688 as _jp
        from . import save_open
        from . import volume_budget as _vb
        files = list(self.files or [])
        warnings = []
        for f in files:
            rec = (getattr(self, "_recognised", {}) or {}).get(f)
            if rec and rec.get("done_pages"):
                warnings.append(
                    f"{os.path.basename(f)}: đã dịch dở "
                    f"{len(rec['done_pages'])}/{rec['total'] or '?'} trang — "
                    "trang đã xong không dịch lại.")
        try:
            kinds = self._outfmt_kinds()
            entries = self._outfmt_build_entries(kinds)
            out_format = self._outfmt_current_label(entries, kinds)
        except Exception:  # noqa: BLE001
            out_format = ""
        save_dir = ""
        if files:
            try:
                save_dir = save_open.preferred_dir(
                    files[0], self.settings, getattr(self, "_job_ask_dir", None))
            except Exception:  # noqa: BLE001
                save_dir = ""
        fp = [(f, pdf_page_count(f) or 1) for f in files]
        disk = None
        if files:
            try:
                disk = _jp.disk_estimate(
                    fp, save_dir or os.path.dirname(files[0]),
                    config.BASE_DIR,
                    dual=bool(getattr(self, "bilingual_var", None)
                              and self.bilingual_var.get()))
            except Exception:  # noqa: BLE001
                disk = None
        _en, _sess, day_budget, _rest = _vb.settings_of(self.settings)
        return _jp.preflight_summary(
            files=files,
            page_range=self._range_box_text() if hasattr(self, "_range_box_text") else "",
            out_format=out_format, save_dir=save_dir,
            day_used=_vb.today_totals()["chars"], day_budget=day_budget,
            disk=disk, warnings=warnings)

    def _show_preflight(self):
        """Mot man hinh: file/khoang/dinh dang/thu muc/ngan sach/o dia +
        canh bao ro muc co van de truoc khi bam Dich."""
        data = self._preflight_data()
        win = tk.Toplevel(self)
        win.title("Kiểm tra nhanh trước khi dịch")
        win.transient(self)
        body = ttk.Frame(win)
        body.pack(fill="both", expand=True, padx=12, pady=10)
        marks = {"ok": "✓", "warn": "⚠", "bad": "✕"}
        for i, (label, value, level) in enumerate(data["rows"]):
            ttk.Label(body, text=f"{marks.get(level, '•')} {label}:",
                      font=_ui_font(10, bold=True)).grid(
                row=i, column=0, sticky="nw", padx=(0, 8), pady=2)
            ttk.Label(body, text=value, wraplength=520,
                      justify="left").grid(row=i, column=1, sticky="nw", pady=2)
        r = len(data["rows"])
        if data["warnings"]:
            ttk.Label(body, text="Cần lưu ý:", style="Warn.TLabel",
                      font=_ui_font(10, bold=True)).grid(
                row=r, column=0, sticky="nw", pady=(8, 2))
            ttk.Label(body, text="\n".join("• " + w for w in data["warnings"]),
                      wraplength=520, justify="left").grid(
                row=r, column=1, sticky="nw", pady=(8, 2))
        else:
            ttk.Label(body, text="✓ Mọi mục đều ổn, sẵn sàng dịch.",
                      wraplength=520).grid(row=r, column=0, columnspan=2,
                                           sticky="w", pady=(8, 2))
        row = ttk.Frame(win)
        row.pack(pady=(0, 10))
        ttk.Button(row, text="Dịch ngay",
                   command=lambda: (win.destroy(), self._start_job()),
                   state="normal" if data["can_start"] else "disabled").pack(
            side="left", padx=4)
        ttk.Button(row, text="Dịch tiếp hôm nay",
                   command=lambda: (win.destroy(), self._today_start())).pack(
            side="left", padx=4)
        ttk.Button(row, text="Đóng", command=win.destroy).pack(side="left", padx=4)
        self._preflight_win = win
        return data

    def _verify_dialog_open(self):
        """Hop xac minh co dang mo khong (de tranh mo trung 2 hop)."""
        win = getattr(self, "_verify_dialog", None)
        if win is None:
            return False
        try:
            return bool(win.winfo_exists())
        except Exception:
            return False

    def _verify_wait_text(self):
        """Thoi gian cho Google mo lai (vd '10 phút') cho thong bao E27:
        lay tu cooldown Google con lai, mac dinh 600s neu chua co."""
        try:
            sec = self.translator.cooldown.remaining("google")
        except Exception:
            sec = 0
        if not sec or sec <= 0:
            sec = 600.0
        m = max(1, (int(sec) + 59) // 60)
        return self.t("verify_wait_minutes", m=m)

    def _slow_pace_after_page(self, done, total):
        """1.6.8.4 nhip cham: dem doan trong ngay (D4) + nghi 4 phut sau moi
        20 trang khi cong tac BAT. Goi tu luong nen sau moi trang vua dich;
        Tam dung/Dung han cat nghi ngay. Loi o day khong bao gio hong dot."""
        try:
            _pg = self.pages[-1] if getattr(self, "pages", None) else {}
            _np = len(_pg.get("blocks") or [])
            if _np:
                from . import daily_stats as _ds_p

                _ds_p.add(paras=_np)
        except Exception:  # noqa: BLE001
            pass
        # 1.6.8.4 huong 1: cham ngan sach phien/ngay o ranh gioi trang ->
        # dung em bang co che Tam dung san co (tien do luu qua paused_idle),
        # bao ro ly do + gio nen dich tiep; bam Tiep tuc la di tiep ngay.
        try:
            _gate = getattr(self, "_budget_gate", None)
            if _gate is not None and not self.job_stop.is_set():
                _dec = _gate.after_page(done, total)
                if _dec is not None:
                    from . import volume_budget as _vb_p

                    _when = _vb_p.clock_str(_dec["resume_at"])
                    if _dec["kind"] == "day":
                        _chars, _budget = _dec["day_chars"], _dec["day_budget"]
                    else:
                        _chars, _budget = _dec["session_chars"], _dec["session_budget"]
                    self.job_queue.put(("log", "ⓘ " + self.t(
                        "log_budget_pause_" + _dec["kind"],
                        chars=_vb_p.fmt_chars(_chars),
                        budget=_vb_p.fmt_chars(_budget),
                        done=done, total=total, when=_when)))
                    self._budget_notice = self.t(
                        "status_budget_pause", done=done, total=total, when=_when)
                    self._paused_at = (done, total)
                    self._pause_idle_seen = False
                    self._user_pause.set()
                    self._budget_arm_auto_resume(_dec)
                    return
        except Exception:  # noqa: BLE001 - ngan sach khong bao gio hong dot
            pass
        try:
            from . import slow_pace as _sp

            if not _sp.enabled(self.settings):
                return
            _ctl = getattr(self, "_slow_rest", None) or _sp.RestController()
            self._slow_rest = _ctl

            def _notify(_done, _total, _rest_s, _when):
                from . import daily_stats as _ds_r

                _d = _ds_r.load()
                self.job_queue.put(("log", "ⓘ " + self.t(
                    "log_slow_pace_rest", done=_done, total=_total,
                    m=int(_rest_s // 60), when=_when,
                    pages=_d["pages"], paras=_d["paras"])))
                self.job_queue.put(("slow_rest", (_done, _total, _when)))
                # tien do da luu qua hang doi progress truoc khi nghi

            _ctl.after_page(
                done, total,
                should_stop=lambda: self.job_stop.is_set(),
                should_pause=lambda: self._user_pause.is_set(),
                notify=_notify)
        except Exception:  # noqa: BLE001
            pass

    def _pause_point(self):
        """Diem dung an toan giua cac trang/file (chi goi tu luong nen).
        Neu translator vua bao can xac minh Google (CAPTCHA hoac 429)
        thi TAM DUNG dot tai day: luong cho den khi user tra loi hop
        xac minh (mo khoa) hoac bam Dung. E27: da xac minh 1 lan trong
        dot nay thi khong dung lai nua (tranh mo trinh duyet vong lap).
        Gioi han: neu URL xuat hien GIUA 1 trang dang dich (vd: request
        30s) thi dot chi dung o trang ke tiep, khong cat ngang request."""
        try:
            url = getattr(self.translator, "last_verification_url", None)
        except Exception:
            url = None
        if url and not self._verified_once and url != getattr(self, "_verify_offered_url", None) \
                and not self._m2_verify_nonblocking():
            self._job_pause.set()
        while self._job_pause.is_set() and not self.job_stop.is_set():
            time.sleep(0.2)
        # final2: user bam Tam dung -> cho giua 2 trang (khong goi dich vu).
        if self._user_pause.is_set():
            self.job_queue.put(("paused_idle", None))
        while self._user_pause.is_set() and not self.job_stop.is_set():
            time.sleep(0.05)

    def _check_mid_job_verification(self):
        """Giua dot (goi tu _poll_queue, luong chinh): translator vua bao
        can xac minh Google -> tam dung dot + mo hop xac minh NGAY (mo
        trinh duyet 1 lan trong _show_verification_dialog), khong doi
        toi cuoi dot. E27: da xac minh 1 lan thi khong mo lai."""
        if not (self.job_thread and self.job_thread.is_alive()):
            return
        # fix45: user tu dong cua so Google, app vua mo lai -> bao 1 lan.
        try:
            if getattr(self.translator, "browser_reopened_notice", None):
                self.translator.browser_reopened_notice = None
                self.set_status(self.t("browser_reopened"))
                self.log("↻ " + self.t("browser_reopened"))
                self._google_status_apply("open")
        except Exception:
            pass
        # R5 (v1.6.6, duong browser): cua so webview TU hien khi gap
        # CAPTCHA; GUI chi hien thong bao nhe + nut 'De sau', KHONG mo
        # them trinh duyet he thong, KHONG mo lap. Khi worker bao het
        # cho xac minh thi an thong bao.
        try:
            browser_active = bool(getattr(self.translator, "browser_verification_active", False))
        except Exception:
            browser_active = False
        if browser_active:
            # realfix D2: user da chon "Dich offline ngay" o thong bao -> khong
            # mo lai trong lan cho nay (worker co the con bao active ~1 s).
            if not getattr(self, "_browser_wait_dialog", None) and not getattr(self, "_bw_offline_chosen", False):
                self._show_browser_wait_notice()
            return
        self._bw_offline_chosen = False
        if getattr(self, "_browser_wait_dialog", None):
            self._hide_browser_wait_notice()
        if self._verify_dialog_open():
            return
        if self._verified_once:
            return
        try:
            url = getattr(self.translator, "last_verification_url", None)
        except Exception:
            url = None
        if not url or url == getattr(self, "_verify_offered_url", None):
            return
        self._verify_offered_url = url
        if self._m2_verify_nonblocking():
            # FIXLIVE L1a (UNDERSTAND §17-L1a): che do (2) -> KHONG tam dung dot vi xac minh (truoc day hop + _job_pause
            # dung luong dich o diem dung ke tiep ~17 phut). Offline dang hieu luc -> chi bao (khong hop); "Hỏi"/"Chờ" ->
            # hop xac minh van mo cho user (khong chan dot), the N3 lo phan con lai.
            self._m2_verify_notice_or_dialog(url)
            return
        self._job_pause.set()
        try:
            self.progress_label.config(text=self.t("stage_verification"))
            self.set_status(self.t("stage_verification"))
        except Exception:
            pass
        self._show_verification_dialog(url)

    def _maybe_offer_verification(self):
        """Cuoi dot: neu dot nay Google tra CAPTCHA thi mo hop xac minh.
        E27: user da xac minh 1 lan trong dot nay ma Google van chan thi
        KHONG mo lai trinh duyet (cookie xac minh khong chuyen sang app)
        - chi bao app se tu thu lai sau khi het thoi gian cho."""
        if self._verify_dialog_open():
            return
        try:
            url = getattr(self.translator, "last_verification_url", None)
        except Exception:
            url = None
        if not url:
            return
        if self._m2_verify_nonblocking():
            # FIXLIVE L1a: che do (2) cuoi dot -> khong hop chan (offline hieu luc) / da bao giua dot thi thoi.
            if url != getattr(self, "_verify_offered_url", None):
                self._verify_offered_url = url
                self._m2_verify_notice_or_dialog(url)
            return
        if self._verified_once:
            self._verified_once = False
            # 1.6.8.2 §11: KHONG hop modal - truoc day showinfo chan luong chinh (giao file,
            # hen tu dich tiep dung cho toi khi co nguoi bam OK; do PC gui8 ~18 phut 0 file).
            self._auto_notice(
                self.t("verify_still_blocked_title"),
                self.t("verify_still_blocked_body", wait=self._verify_wait_text()),
                status=self.t("verify_still_blocked_status", wait=self._verify_wait_text()),
            )
            return
        self._show_verification_dialog(url)

    def _m2_verify_nonblocking(self):
        """FIXLIVE L1a (UNDERSTAND §17-L1a): che do (2) "Online, hỏi offline khi Google lỗi" -> xac minh Google KHONG BAO
        GIO tam dung dot (phan con lai di bo dich offline theo chinh sach N3). Che do (1) giu nhu cu."""
        try:
            return _translate_mode_of(self) == "online_ask_offline"
        except Exception:  # noqa: BLE001
            return False

    def _m2_verify_notice_or_dialog(self, url):
        """Che do (2): offline dang hieu luc -> chi bao khong chan (KHONG hop, KHONG 'de sau' -> duong nang cap van thu
        lai Google); chinh sach "Hỏi"/"Chờ" -> hop xac minh (khong tam dung dot) de user xac minh neu muon."""
        try:
            eff = self.translator.online_policy.effective()
        except Exception:  # noqa: BLE001
            eff = None
        if eff == "offline":
            self._auto_notice(self.t("verify_m2_title"), self.t("verify_m2_body"), status=self.t("verify_m2_status"))
            return
        self._show_verification_dialog(url)

    def _auto_notice(self, title, body, status=None):
        """1.6.8.2 §11: bao KHONG chan (thay hop modal o duong tu dong): 1 dong trang thai
        + 1 dong nhat ky + thong bao (am bao / nhay / toast / dien thoai neu bat). Tra ve ngay.
        Thanh trang thai chi 1 DONG (PC 125 %: cau dai xuong dong 2 bi cat o day cua so): dung
        status (ban ngan) neu co; khong co ma body dai > 70 ky tu -> hien title; ban DAY DU luon vao nhat ky."""
        self._last_auto_notice = (title, body)
        try:
            self.set_status(status or (body if len(str(body)) <= 70 else title))
        except Exception:  # noqa: BLE001
            pass
        try:
            self.log("⚠ " + str(title) + ": " + str(body))
        except Exception:  # noqa: BLE001
            pass
        try:
            self._attn_notify("error", body=body, title=title)
        except Exception:  # noqa: BLE001
            pass

    def _modal_or_notice(self, fn, title, body, auto_value=None, **kw):
        """1.6.8.2 §11: dot TU DONG (tu dich tiep / nang cap / hen gio - khong ai ngoi may) ->
        _auto_notice + tra auto_value (KHONG mo hop); nguoi dung bam tay -> hop nhu cu."""
        if getattr(self, "_auto_start", False):
            self._auto_notice(title, body)
            return auto_value
        return fn(title, body, **kw)

    def _show_verification_dialog(self, url):
        """Hop xac minh Google: mo trinh duyet 1 lan khi hop hien, 3 nut:
        Da xac minh -> mark_google_verified + dich tiep (chi dich lai
        khoi loi, khoi da dich nho TM); De sau -> defer; Mo lai trinh
        duyet -> mo lai URL. KHONG tu dong dong sau 600s (hop do user
        chu dong dong - timeout 600s cua VI chi ap dung cho cho tu dong)."""
        self._attn_notify("captcha")  # T5: Google can ban xac minh -> bao ngay
        win = tk.Toplevel(self)
        self._verify_dialog = win
        win.title(self.t("verify_title"))
        win.transient(self)
        # Tat hop bang nut X = 'De sau' (defer + mo khoa dot neu dang
        # tam dung giua dot) - khong duoc de dot treo mai mai.
        win.protocol("WM_DELETE_WINDOW", lambda: self._verify_deferred(win))
        ttk.Label(win, text=self.t("verify_title"), font=_ui_font(12, bold=True)).pack(
            anchor="w", padx=12, pady=(12, 4)
        )
        ttk.Label(
            win, text=self.t("verify_body"), wraplength=int(590 * self._ui_scale()), justify="left"
        ).pack(
            anchor="w", padx=12, pady=(0, 12)
        )
        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(
            btns,
            text=self.t("verify_btn_verified"),
            command=lambda: self._verify_confirmed(win),
            style="Primary.TButton",
        ).pack(side="left", padx=3)
        ttk.Button(
            btns,
            text=self.t("verify_btn_reopen"),
            command=lambda: open_verification_in_browser(url),
        ).pack(side="left", padx=3)
        ttk.Button(
            btns,
            text=self.t("verify_btn_later"),
            command=lambda: self._verify_deferred(win),
        ).pack(side="left", padx=3)
        # Vua noi dung: hop co dinh 620x340 cu de lai khoang trong xam
        # lon phia duoi (R2 - chup that thay khoang trong ~150px); do
        # chieu cao theo noi dung thuc (khoa 220..460 de tieng Phap
        # dai van vua) roi moi can giua cua so chinh.
        # fix45 E6: rong/cao theo he so phong chu (125% khong cat nut).
        self._place_dialog(win, 620, 220, 460)
        # v1.6.6 (11:31): hop PHAI hien truoc cua so chinh, khong duoc
        # chim sau - user phai thay ngay khi Google can xac minh.
        # Ghi log ro de sau nay doan duoc (dot tam dung, doan da dich
        # duoc giu nguyen, cho xac minh xong dich tiep).
        try:
            win.lift()
            win.focus_force()
        except Exception:
            pass
        try:
            self.log(self.t("log_wait_verification"))
        except Exception:
            pass
        # Mo trinh duyet ngay khi hop hien (VI: cua so Google tu mo).
        open_verification_in_browser(url)
        # S9 (1.6.8.6): hop tu dong khi cua so Google xac nhan da qua tich
        # (trang ket qua/dang tai) - user khong phai quay lai bam nut.
        # Chi dong khi co xac nhan ro; khong biet/van CAPTCHA -> giu hop.
        # KHONG bao gio tu tich thay user.
        def _poll_verified(_win=win):
            if getattr(self, "_verify_dialog", None) is not _win:
                return
            try:
                if not _win.winfo_exists():
                    return
            except Exception:  # noqa: BLE001
                return
            if self._verify_auto_close_ready(
                    getattr(self.translator, "google_window_state", lambda: None)()):
                self._verify_confirmed(_win)
                return
            try:
                self.after(2000, _poll_verified)
            except Exception:  # noqa: BLE001
                pass

        try:
            self.after(2000, _poll_verified)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _verify_auto_close_ready(state):
        """S9: chi trang ket qua/dang tai moi chung minh da qua tich."""
        return state in ("result", "loading")

    def _verify_confirmed(self, win):
        """User bam 'Da xac minh, dich tiep': xoa cooldown Google + co 'de
        sau', danh dau da xac minh 1 lan (E27), dong hop, dich tiep dot
        (resume=True - TM bo qua khoi da dich).
        Giua dot (dot dang tam dung cho xac minh): KHONG mo dot moi ngay
        (thread van song se bao 'dang chay') - dat co khoi dong lai, dung
        dot hien tai; handler 'done' se goi _start_job(resume=True) de
        dich lai khoi loi."""
        try:
            self.translator.mark_google_verified()
        except Exception:
            pass
        self._verified_once = True
        try:
            win.destroy()
        except Exception:
            pass
        self._verify_dialog = None
        if self._job_pause.is_set() and self.job_thread and self.job_thread.is_alive():
            self._verify_restart_pending = True
            self.job_stop.set()
            self._job_pause.clear()
            try:
                self.set_status(self.t("stage_verified"))
            except Exception:
                pass
            return
        # v1.6.6: hop xac minh mo ra vi XUAT PDF bi chan (khong phai dot
        # dich) -> xuat lai PDF thay vi dich lai dot.
        if getattr(self, "_pending_layout_targets", None):
            targets = self._pending_layout_targets
            self._pending_layout_targets = None
            try:
                self._cancel_auto_resume()
            except Exception:
                pass
            self._run_layout_export(
                targets, cache_only_srcs=getattr(self, "_pending_layout_cache_only_srcs", None))
            return
        self._start_job(resume=True)

    def _verify_deferred(self, win):
        """User bam 'De sau' (hoac tat hop bang X): nho de dot sau bo qua
        Google; neu dot dang tam dung giua dot thi mo khoa de dich tiep
        bang provider khac + xoa URL xac minh de cuoi dot khong hoi lai."""
        try:
            self.translator.defer_google_verification()
        except Exception:
            pass
        try:
            self.translator.last_verification_url = None
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass
        self._verify_dialog = None
        if getattr(self, "_job_pause", None) is not None:
            self._job_pause.clear()

    # ------------------------------------------------------------------ cho xac minh (duong browser R5)
    def _cleanup_job_temp(self, startup=False):
        """HARDEN G5: xoa file tam SOT cua app (mau ten tam, cu hon 60 s) trong
        thu muc ban dich + exports. Khong dung file nao khac. startup=True (mo
        app): them thu muc cac file nguon (dot tam dung) + thu muc luu co dinh."""
        if getattr(self, "_destroying", False):
            return
        if startup and self._gui_busy():
            return  # dang co viec ghi file -> khong dung vao (lan sau don)
        try:
            from . import disk_budget
            from .warn_i18n import for_user, wmsg

            dirs = {os.path.dirname(p) for p in (self._output_paths or {}).values() if p}
            if startup:
                dirs |= {os.path.dirname(f) for f in (self.files or []) if f}
                _fx = (self.settings.get("output_dir") or "").strip()
                if self.settings.get("save_location") == "fixed" and _fx:
                    dirs.add(_fx)
            dirs = {d for d in dirs if d and os.path.isdir(d)}
            n, b = disk_budget.cleanup_job_temp(dirs | {config.EXPORTS_DIR})
            if n:
                self.log("ⓘ " + for_user(wmsg("disk_cleaned", n=n, mb=f"{b / 1048576:.1f}"),
                                         getattr(self, "_lang", "vi")))
        except Exception:  # noqa: BLE001
            pass

    def _unlock_deferred_pdf(self, f, restored):
        """FIXF-P (G3e-M5): mo khoa PDF can mat khau LUC TOI file do. Tra ve
        (so trang, trang chon|None) de dich tiep, hoac None = bo RIENG file nay:
        - dot tu dich tiep (sau mat dien / khoi dong lai, khong ai ngoi may) hoac
          hop mat khau het han khong ai tra loi -> trang thai "Cần mật khẩu",
          giu trong danh sach, bao cuoi dot (thong bao T5);
        - user bam "Bỏ qua file này" / sai 3 lan -> bo file nhu truoc.
        Mat khau khong bao gio vao log / opts / self.*."""
        from . import pdf_password
        from .pdf_password import PdfPasswordError

        if self.job_stop.is_set():
            return None
        try:
            if getattr(self, "_ar_unattended", False):
                raise PdfPasswordError("unattended", f, "unattended")
            self.job_queue.put(("file_status", (f, FILE_STATUS_TRANSLATING)))
            pdf_password.unlock(f)
            n = pdf_page_count(f)
        except PdfPasswordError as e:
            if getattr(e, "reason", "") in ("timeout", "unattended", "stopped"):
                self._job_pw_skipped = list(getattr(self, "_job_pw_skipped", None) or []) + [f]
                _lk = "log_pw_stopped" if getattr(e, "reason", "") == "stopped" else "log_pw_need"
                if _lk == "log_pw_stopped":
                    self._job_pw_stopped = f  # FIXG-P (G3f-M5-e): cau ket qua noi dung ly do
                self.job_queue.put(("log", "ⓘ " + self.t(_lk, name=os.path.basename(f))))
                self.job_queue.put(("file_status", (f, FILE_STATUS_NEED_PASSWORD)))
                return None
            self.job_queue.put(("log", self.t("log_skip_file", name=os.path.basename(f),
                                              e=_safe_err(e, getattr(self, "_lang", "vi")))))
            self.job_queue.put(("file_status", (f, FILE_STATUS_TRANSLATE_ERROR)))
            return None
        except Exception as e:  # noqa: BLE001 - file hong: bo RIENG file nay
            self.job_queue.put(("log", self.t("log_skip_file", name=os.path.basename(f),
                                              e=_safe_err(e, getattr(self, "_lang", "vi")))))
            self.job_queue.put(("file_status", (f, FILE_STATUS_TRANSLATE_ERROR)))
            return None
        self._job_npages[f] = n
        _keep = {p.get("page_in_file", i) for i, p in enumerate(restored.get(f) or [])}
        _sel = self._range_pages_for(f, n, _keep)
        if _sel is not None and not _sel:
            self._job_npages.pop(f, None)
            self.job_queue.put(("file_status", (f, FILE_STATUS_SKIPPED)))
            return None
        return n, _sel

    def _ask_pdf_password(self, path, attempt, max_attempts, wrong):
        """HARDEN G3: -> None (Bo qua file) | (mat_khau, ban_dich_khong_mat_khau).
        Mat khau chi nam trong bien cuc bo: KHONG log, KHONG settings, KHONG self.*.
        Goi tu LUONG NEN: tu chuyen sang luong Tk, cho bang Event.

        FIXF-P (G3e-M5): hop co HAN (PW_PROMPT_TIMEOUT_S, test: bien moi truong
        SACHDICH_TEST_PW_TIMEOUT): khong ai tra loi -> tu dong, raise
        PdfPasswordError(reason="timeout") -> dot bo RIENG file nay ("Cần mật
        khẩu"), khong dung ca dot; mo hop thi bao Windows (T5) ngay."""
        from .pdf_password import PdfPasswordError

        done = threading.Event()
        box = {}
        # FIXG-P (G3f-M5-e): nut Dung chi ap cho hop hoi TU DOT DICH dang chay (job_stop
        # con bat sau 1 dot da dung khong duoc dong hop cua viec khac, vd xuat bo cuc).
        _in_job = threading.current_thread() is getattr(self, "job_thread", None)

        def _stopping():
            return _in_job and self.job_stop.is_set()
        try:
            _limit = float(os.environ.get("SACHDICH_TEST_PW_TIMEOUT") or PW_PROMPT_TIMEOUT_S)
        except ValueError:
            _limit = PW_PROMPT_TIMEOUT_S
        _mins = max(1, int(round(_limit / 60.0)))

        def _show():
            try:
                if box.get("stopped") or _stopping():
                    return  # FIXG-P (G3f-M5-e): user da bam Dung truoc khi hop kip mo
                top = tk.Toplevel(self)
                box["top"] = top
                top.title(self.t("dlg_pw_title"))
                top.transient(self)
                top.resizable(False, False)
                _wl = int(420 * self._ui_scale())
                ttk.Label(top, text=self.t("dlg_pw_body", f=os.path.basename(path)),
                          wraplength=_wl, justify="left").pack(padx=14, pady=(12, 6), anchor="w")
                if wrong:
                    ttk.Label(top, text=self.t("dlg_pw_wrong", a=attempt, n=max_attempts),
                              foreground="#b00020").pack(padx=14, anchor="w")
                ttk.Label(top, text=self.t("dlg_pw_timeout_note", m=_mins), style="Muted.TLabel",
                          wraplength=_wl, justify="left").pack(padx=14, anchor="w")
                pw_var = tk.StringVar()
                ent = ttk.Entry(top, textvariable=pw_var, show="•", width=36)
                ent.pack(padx=14, pady=6, fill="x")
                plain_var = tk.BooleanVar(value=False)  # MAC DINH: ban dich GIU mat khau
                ttk.Checkbutton(top, text=self.t("dlg_pw_plain"), variable=plain_var).pack(padx=14, anchor="w")
                row = ttk.Frame(top)
                row.pack(padx=14, pady=10, anchor="e")

                def _ok(_e=None):
                    box["ans"] = (pw_var.get(), bool(plain_var.get()))
                    pw_var.set("")
                    top.destroy()

                def _skip(_e=None):
                    box["ans"] = None
                    pw_var.set("")
                    top.destroy()

                ttk.Button(row, text=self.t("dlg_pw_open"), command=_ok).pack(side="right", padx=4)
                ttk.Button(row, text=self.t("dlg_pw_skip"), command=_skip).pack(side="right", padx=4)
                top.bind("<Return>", _ok)
                top.bind("<Escape>", _skip)
                top.protocol("WM_DELETE_WINDOW", _skip)

                def _expire():
                    if "ans" not in box:
                        box["timeout"] = True
                        pw_var.set("")
                        try:
                            top.destroy()
                        except tk.TclError:
                            pass

                top.after(int(_limit * 1000), _expire)

                def _watch_stop():
                    # FIXG-P (G3f-M5-e): hop dang chay vong su kien LONG (wait_window)
                    # nen job_queue khong duoc doc -> tu kiem tren luong Tk: user bam
                    # Dung / app dong -> dong hop NGAY (tha grab), file "Cần mật khẩu".
                    if "ans" in box:
                        return
                    if box.get("stopped") or _stopping() or getattr(self, "_destroying", False):
                        box["stopped"] = True
                        pw_var.set("")
                        try:
                            top.grab_release()
                        except tk.TclError:
                            pass
                        try:
                            top.destroy()
                        except tk.TclError:
                            pass
                        return
                    try:
                        top.after(250, _watch_stop)
                    except tk.TclError:
                        pass

                top.after(250, _watch_stop)
                try:
                    self._attn_notify("pwask", self.t("notify_body_pwask", f=os.path.basename(path), m=_mins))
                except Exception:  # noqa: BLE001
                    pass
                top.grab_set()
                ent.focus_set()
                top.wait_window()
            except Exception:  # noqa: BLE001
                box["ans"] = None
            finally:
                done.set()

        if threading.current_thread() is threading.main_thread():
            _show()
        else:
            # Goi Tk tu luong nen la khong an toan (Tcl khong chay mainloop -> loi
            # "main thread is not in main loop" = file bi bo voi E-UNK-99): dua hop
            # thoai qua job_queue, _poll_queue (luong Tk) mo no.
            self.job_queue.put(("call_ui", _show))
            _hard = time.monotonic() + _limit + 30.0  # luong Tk khong mo duoc hop -> van het han
            while not done.wait(0.5):
                if getattr(self, "_destroying", False):
                    return None  # app dong -> coi nhu Bo qua file
                if _stopping():
                    # FIXG-P (G3f-M5-e): user bam Dung khi hop mat khau DANG MO ->
                    # dong hop NGAY (truoc day hop modal/grab con mo toi het han 5
                    # phut, go mat khau vo tac dung); file nay = "Cần mật khẩu"
                    # (chua xong, khong phai loi dich).
                    box["stopped"] = True

                    def _close():
                        _t = box.get("top")
                        if _t is not None:
                            try:
                                _t.grab_release()
                            except tk.TclError:
                                pass
                            try:
                                _t.destroy()
                            except tk.TclError:
                                pass

                    self.job_queue.put(("call_ui", _close))
                    raise PdfPasswordError("stopped", path, "stopped")
                if time.monotonic() > _hard:
                    box["timeout"] = True
                    break
        if box.get("stopped") and "ans" not in box:
            # FIXG-P (G3f-M5-e): hop bi dong VI user bam Dung (vd luong Tk dong hop
            # truoc khi luong nen kip thay job_stop) -> "Cần mật khẩu", KHONG phai
            # "Bỏ qua file" (translate_error).
            raise PdfPasswordError("stopped", path, "stopped")
        if box.get("timeout") and "ans" not in box:
            raise PdfPasswordError("timeout", path, "timeout")
        return box.get("ans")

    def _google_step_is_consent(self):
        """GWIN P4 (G8): buoc Google dang cho user la trang dong y cookie?"""
        try:
            from .google_browser import human_step_kind

            return human_step_kind(
                getattr(self.translator, "last_browser_verification_url", "") or ""
            ) == "consent"
        except Exception:  # noqa: BLE001
            return False

    def _show_browser_wait_notice(self):
        """Thong bao nhe khi cua so webview dang doi user xac minh
        CAPTCHA trong do: khong mo them trinh duyet he thong, chi co
        nut 'De sau' (gui cancel toi worker -> dich tiep bang provider
        khac). Tat hop bang X = 'De sau'."""
        if getattr(self, "_browser_wait_dialog", None):
            return
        # GWIN P4 (G8): trang dong y cookie "Before you continue" != CAPTCHA.
        _consent = self._google_step_is_consent()
        _tk = "browser_wait_title_consent" if _consent else "browser_wait_title"
        _bk = "browser_wait_body_consent" if _consent else "browser_wait_body"
        if not _consent and self._online_only():  # v1.6.8.1: chi online -> khong nhac nut "Dich offline ngay" (nut khong hien)
            _bk = "browser_wait_body_online"
        self._attn_notify("consent" if _consent else "captcha")  # T5
        win = tk.Toplevel(self)
        self._browser_wait_dialog = win
        win.title(self.t(_tk))
        win.transient(self)
        win.protocol("WM_DELETE_WINDOW", lambda: self._browser_wait_deferred(win))
        _wl = int(590 * self._ui_scale())
        ttk.Label(
            win, text=self.t(_tk), font=_ui_font(12, bold=True), wraplength=_wl
        ).pack(
            anchor="w", padx=12, pady=(12, 4)
        )
        ttk.Label(win, text=self.t(_bk), wraplength=_wl, justify="left").pack(
            anchor="w", padx=12, pady=(0, 12)
        )
        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=12, pady=(0, 12))
        # realfix D2 (N3): trong luc cho xac minh (toi 600 s) user cung co
        # lua chon "Dich offline ngay" - mac dinh van CHO Google (khong bam gi
        # thi khong doi gi). Di cung duong N5 voi the N3 (thieu bo dich ->
        # de nghi tai, van cho Google, khong mat doan nao).
        self._bw_msg = ttk.Label(win, text="", style="Warn.TLabel", wraplength=_wl, justify="left")
        ttk.Button(
            btns,
            text=self.t("browser_wait_later"),
            command=lambda: self._browser_wait_deferred(win),
        ).pack(side="left", padx=3)
        self._bw_btn_offline = ttk.Button(
            btns,
            text=self.t("btn_n3_offline"),
            command=lambda: self._browser_wait_offline(win),
        )
        if not self._online_only():  # G3a: chi online -> khong co nut dich offline
            self._bw_btn_offline.pack(side="left", padx=3)
        ttk.Label(win, text=self.t("browser_wait_default"), style="Muted.TLabel", wraplength=_wl, justify="left").pack(
            anchor="w", padx=12, pady=(0, 8), before=btns
        )
        self._place_dialog(win, 620, 160, 360)
        # v1.6.6 (11:31): dua thong bao len truoc cua so chinh NHUNG
        # khong cuop focus khoi cua so webview (user dang tich CAPTCHA
        # o do) - chi lift, khong focus_force.
        try:
            win.lift()
        except Exception:
            pass
        try:
            self.log(self.t("log_wait_verification"))
        except Exception:
            pass

    def _browser_wait_offline(self, win=None):
        """realfix D2: nut "Dich offline ngay" o thong bao cho xac minh.
        Cung duong N5 nhu the N3: du bo dich -> cat ngang lan cho Google
        (translator.choose_offline_now) ngay; thieu -> de nghi tai (van cho
        Google, khong mat doan nao); khong co bo dich nao -> noi ro."""
        self.log("ⓘ " + self.t("log_bw_offline_click"))
        return self._choose_offline_now(remember=False)

    def _bw_sync(self, state):
        """Dong bo thong bao cho xac minh voi lua chon N3/N5 (neu dang mo)."""
        win = getattr(self, "_browser_wait_dialog", None)
        if state == "offline":
            if win is not None:
                self._bw_offline_chosen = True  # khong mo lai trong lan cho nay
                self._hide_browser_wait_notice()
            return
        if win is None or self._online_only():
            return
        btn = getattr(self, "_bw_btn_offline", None)
        lbl = getattr(self, "_bw_msg", None)
        try:
            if state == "download":
                mb = self._ms_mb(getattr(self, "_n3_dl_size", 0) or 0)
                lbl.configure(text=self.t("bw_dl_need", what=getattr(self, "_n3_dl_what", ""), mb=mb))
                btn.configure(text=self.t("btn_n3_download", mb=mb), command=self._bw_start_download, state="normal")
            elif state == "downloading":
                lbl.configure(text=self.t("bw_dl_running"))
                btn.configure(state="disabled")
            elif state == "unroutable":
                lbl.configure(text="⚠ " + self.t("n3_no_offline_route"))
                btn.configure(state="disabled")
            elif state in ("dl_fail", "wait"):
                lbl.configure(text=self.t("bw_dl_fail") if state == "dl_fail" else "")
                btn.configure(
                    text=self.t("btn_n3_offline"), command=lambda: self._browser_wait_offline(win), state="normal"
                )
            if lbl.cget("text"):
                if not lbl.winfo_manager():
                    lbl.pack(anchor="w", padx=12, pady=(0, 8), before=btn.master)
            elif lbl.winfo_manager():
                lbl.pack_forget()
            self._place_dialog(win, 620, 160, 360)
        except (tk.TclError, AttributeError):
            pass

    def _bw_start_download(self):
        self._n3_start_download()

    def _hide_browser_wait_notice(self):
        win = getattr(self, "_browser_wait_dialog", None)
        self._browser_wait_dialog = None
        self._bw_btn_offline = None
        self._bw_msg = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    def _browser_wait_deferred(self, win):
        """User bam 'De sau' o thong bao cho xac minh (duong browser):
        gui cancel toi worker (translate dang cho se tra 'deferred' de
        dich tiep bang provider khac) + danh dau de sau."""
        try:
            self.translator.cancel_browser_verification()
        except Exception:
            pass
        self._hide_browser_wait_notice()

    # ------------------------------------------------------------------ chi tiet loi (A-12)
    def _error_info(self, code):
        """Tra (tom_tat, loi_khuyen) cho ma loi tu app/error_codes.py
        (nhom backend lam). Module chua co thi tra (None, None) - caller
        dung gia tri truyen vao hoac chuoi chung. KHONG tu dinh nghia
        lai ma loi o day."""
        try:
            from . import error_codes
        except ImportError:
            return None, None
        info = None
        try:
            info = error_codes.get_error_info(code)
        except Exception:
            info = None
        if info is None:
            try:
                info = error_codes.ERROR_CODES.get(code)
            except Exception:
                return None, None
        if isinstance(info, dict):
            # error_codes dung khoa title/action; dang tuple/dict khac
            # dung summary/advice - chap nhan ca hai dang.
            summary = info.get("summary") or info.get("title")
            advice = info.get("advice") or info.get("action")
            # fix45 E1/E7: error_codes chi co tieng Viet -> en/fr lay tieu de
            # tu warn_i18n.ERROR_TITLES + loi khuyen tu i18n "erract_<ma>"
            # (truoc day hop Chi tiet loi tieng Phap/Anh in nguyen chu Viet).
            lang = getattr(self, "_lang", "vi")
            key = "erract_" + code
            if key in i18n.STRINGS.get(lang, {}):
                advice = i18n.STRINGS[lang][key]
            if lang in ("en", "fr"):
                try:
                    from .warn_i18n import ERROR_TITLES

                    tt = ERROR_TITLES.get(code)
                    if tt:
                        summary = tt[0] if lang == "en" else tt[1]
                except Exception:
                    pass
            return summary, advice
        if isinstance(info, (tuple, list)) and len(info) >= 2:
            return info[0], info[1]
        return None, None

    def _build_error_report(self, error):
        """Bao cao loi day du (text) de sao chep: thoi gian, phien ban,
        HĐH, Python, file, ma, tom tat, loi khuyen, chi tiet ky thuat,
        duong dan log. Khong chua noi dung tai lieu cua nguoi dung."""
        import datetime
        import platform

        # FIXB (G3b MINOR-2): trang chi co canh bao thong tin -> khong co ma loi.
        code = error.get("code") or ("" if error.get("info_only") else "E-UNK-99")
        _title = self.t("err_details_title", code=code) if code else self.t("pgnote_title")
        lines = [
            f"{config.APP_NAME} v{config.VERSION} — {_title}",
            f"{self.t('err_rep_time')}: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"{self.t('err_rep_os')}: {platform.platform()}",
            f"{self.t('err_rep_python')}: {platform.python_version()}",
            f"{self.t('err_rep_file')}: {error.get('file', '')}",
            f"{self.t('err_rep_code')}: {code or '—'}",
            f"{self.t('err_rep_summary')}: {error.get('summary', '')}",
            f"{self.t('err_rep_advice')}: {error.get('advice', '')}",
            f"{self.t('err_rep_details')}:",
            str(error.get("details", "")),
            f"{self.t('err_rep_log')}: {error.get('log_path', config.LOG_PATH)}",
        ]
        return "\n".join(lines)

    def show_error_details(self, error):
        """Hop thoai Chi tiet loi (~640x500, A-12): ma chip + ten file +
        loi khuyen + o text bao cao day du + nut Sao chep bao cao /
        Mo file log. error: dict {code, file, summary, advice, details,
        log_path}; thieu truong nao thi lay tu error_codes (neu co)
        hoac chuoi chung."""
        # FIXB (G3b MINOR-2): info_only (trang KHONG co loi, chi canh bao thong tin)
        # -> khong chip do "E-UNK-99 Loi chua phan loai", chip trung tinh "Cảnh báo".
        info_only = bool(error.get("info_only")) and not error.get("code")
        code = "" if info_only else (error.get("code") or "E-UNK-99")
        summary, advice = (None, self.t("pgnote_advice")) if info_only else self._error_info(code)
        error = dict(error)
        error.setdefault("log_path", config.LOG_PATH)
        if not error.get("summary"):
            error["summary"] = summary or self.t("err_details_no_summary")
        if not error.get("advice"):
            error["advice"] = advice or self.t("err_details_no_advice")
        report = self._build_error_report(error)
        self._error_report = report
        win = tk.Toplevel(self)
        self._error_dialog = win
        win.title(self.t("pgnote_title") if info_only else self.t("err_details_title", code=code))
        win.transient(self)
        # fix45 E6: nut duoi cung pack TRUOC o text gian -> luon thay.
        btns = ttk.Frame(win)
        btns.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        top = ttk.Frame(win)
        top.pack(fill="x", padx=12, pady=(12, 4))
        chip = tk.Label(
            top,
            text=self.t("pgnote_chip") if info_only else code,
            bg="#FEF3C7" if info_only else "#FEE2E2",
            fg="#92400E" if info_only else "#991B1B",
            font=_ui_font(11, bold=True),
            padx=8,
            pady=2,
        )
        chip.pack(side="left")
        ttk.Label(top, text=error.get("file", ""), font=_ui_font(11, bold=True)).pack(
            side="left", padx=10
        )
        ttk.Label(win, text=self.t("err_details_advice"), font=_ui_font(10, bold=True)).pack(
            anchor="w", padx=12
        )
        ttk.Label(win, text=error["advice"], wraplength=int(610 * self._ui_scale())).pack(
            anchor="w", padx=12, pady=(0, 8)
        )
        ttk.Label(win, text=self.t("err_details_report"), font=_ui_font(10, bold=True)).pack(
            anchor="w", padx=12
        )
        txt = ScrolledText(win, height=12, wrap="word", font=_mono_font(10))
        txt.pack(fill="both", expand=True, padx=12, pady=4)
        txt.insert("1.0", report)
        txt.config(state="disabled")
        self._error_report_text = txt
        self._error_copy_btn = ttk.Button(
            btns, text=self.t("err_btn_copy_report"), command=self._copy_error_report
        )
        self._error_copy_btn.pack(side="left", padx=3)
        ttk.Button(btns, text=self.t("err_btn_open_log"), command=self._open_error_log).pack(
            side="left", padx=3
        )
        self._error_log_path = error.get("log_path", config.LOG_PATH)
        sc = self._ui_scale()
        try:
            win.configure(bg=self._palette()["surface"])
        except (tk.TclError, KeyError):
            pass
        w = min(int(640 * sc), self.winfo_screenwidth() - 20)
        h = min(int(500 * sc), self.winfo_screenheight() - 80)
        win.geometry(f"{w}x{h}")

    def _copy_error_report(self):
        """Sao chep bao cao loi day du vao clipboard (A-12)."""
        self.clipboard_clear()
        self.clipboard_append(getattr(self, "_error_report", ""))
        self.set_status(self.t("err_copy_done"))

    def _open_error_log(self):
        """Mo file log bang chuong trinh mac dinh cua he dieu hanh."""
        path = getattr(self, "_error_log_path", config.LOG_PATH)
        if not path or not os.path.exists(path):
            messagebox.showinfo(self.t("err_btn_open_log"), self.t("err_no_log", p=path))
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                os.system(f"open {path!r}")
            else:
                os.system(f"xdg-open {path!r}")
        except Exception as e:
            messagebox.showerror(self.t("err_btn_open_log"), _safe_err_box(e, self._lang))

    def _on_page_double_click(self, event):
        """Double-click dong trang co loi/canh bao -> mo hop Chi tiet loi (A-12)."""
        sel = self.page_tree.selection()
        if not sel:
            return
        idx = int(self.page_tree.item(sel[0], "values")[0]) - 1
        if 0 <= idx < len(self.pages):
            self._show_page_error_details(idx)

    def _show_page_error_details(self, idx):
        """Mo hop Chi tiet loi cho trang idx (lay tu warnings cua trang)."""
        p = self.pages[idx]
        if not p.get("warnings"):
            return
        # G3a MAJOR-5: tom tat + chi tiet theo ngon ngu giao dien, bo ma loi /
        # ma doan noi bo (p0001-s002, E-TR-04) - ban day du chi o file log.
        _ws = [self._user_warn(w) for w in p["warnings"]]
        # FIXB (G3b MINOR-2): trang KHONG loi (khong ma loi, khong loi dich) chi co
        # canh bao thong tin -> hop "Cảnh báo" trung tinh, khong chip E-UNK-99.
        _info_only = not any(p.get(k) for k in ("error_code", "translate_error", "ocr_error", "failed_paras"))
        self.show_error_details(
            {
                "code": p.get("error_code") or (None if _info_only else "E-UNK-99"),
                "info_only": _info_only,
                "file": p.get("file", ""),
                "summary": _ws[0],
                "advice": "",
                "details": "\n".join(_ws),
                "log_path": config.LOG_PATH,
            }
        )


    # ------------------------------------------------------------------ project
    def _save_project(self):
        if not self.pages:
            messagebox.showwarning(self.t("warn_nothing_title"), self.t("warn_nothing_save_body"))
            return
        path = filedialog.asksaveasfilename(
            title=self.t("dlg_save_project"),
            initialdir=config.PROJECTS_DIR,
            filetypes=[("SachDich project", "*.sach")],
            defaultextension=".sach",
        )
        if not path:
            return
        data = new_project(
            os.path.basename(self.files[0]) if self.files else "Sach",
            code_of(self.src_combo.get()),
            code_of(self.dst_combo.get()),
            code_of(self.spec_combo.get()),
        )
        data["pages"] = self.pages
        # Giu vi tri doc + bookmark (loi that: truoc day chi chep pages,
        # mo lai project la mat trang dang doc va bookmark - nguoi dung
        # phai tim lai tu dau cuon sach day).
        data["current_page"] = getattr(self, "_reader_page", 0)
        data["bookmarks"] = list((self.project or {}).get("bookmarks", []) or [])
        try:
            save_project(path, data)
        except Exception as e:
            messagebox.showerror(
                self.t("err_save_project_title"),
                self.t("err_save_project_body", p=path, e=_safe_err(e)),
            )
            return
        self.project = data
        self.log(self.t("log_project_saved", p=path))










    def _forget_fixes(self):
        """1.6.8 y 5: xoa cac chu da nho (tep user_fixes.json)."""
        from . import user_fixes

        n = user_fixes.count()
        if n and not messagebox.askyesno(self.t("menu_forget_fixes"), self.t("forget_fixes_ask", n=n), parent=self):
            return None
        ok = user_fixes.forget_all()
        messagebox.showinfo(self.t("menu_forget_fixes"), self.t("forget_fixes_done", n=n) if ok
                            else self.t("forget_fixes_fail"), parent=self)
        return ok

    def _review_sheet(self):
        """1.6.8 y 4: phieu soat chu vang (HTML tu chua) de xem tren dien thoai. Chi doc du an."""
        from . import review_sheet

        pages = getattr(self, "pages", None) or []
        if not pages:
            messagebox.showinfo(self.t("rs_title"), self.t("rs_no_pages"), parent=self)
            return None
        try:
            src = pages[0].get("source") or pages[0].get("image") or ""
            init = os.path.dirname(src) if src and os.path.isdir(os.path.dirname(src)) else os.path.expanduser("~")
            stem = os.path.splitext(os.path.basename(src))[0] if src else "SachDichPro"
            path = filedialog.asksaveasfilename(
                parent=self, title=self.t("rs_title"), initialdir=init,
                initialfile=config.win_safe_filename(stem + " - " + self.t("rs_title")) + ".html",
                defaultextension=".html", filetypes=[("HTML", "*.html")])
        except Exception:  # noqa: BLE001
            path = None
        if not path:
            return None
        res = review_sheet.write_sheet(pages, path, lang=getattr(self, "_lang", "vi"),
                                       title_file=os.path.basename(pages[0].get("file") or ""))
        if res.get("ok"):
            messagebox.showinfo(self.t("rs_title"), self.t("rs_ok", path=res["path"], n=res["items"],
                                                           c=res["crops"]), parent=self)
        else:
            messagebox.showerror(self.t("rs_title"), self.t("rs_fail", err=res.get("error") or "?"), parent=self)
        return res

    def _crash_bundle(self):
        """1.6.8 lean 6 (#45): zip nhat ky + thong tin may, che ten nguoi dung; KHONG tu gui."""
        from . import crash_bundle

        try:
            init = os.path.join(os.path.expanduser("~"), "Documents")
            if not os.path.isdir(init):
                init = os.path.expanduser("~")
            path = filedialog.asksaveasfilename(
                parent=self, title=self.t("bundle_title"), initialdir=init,
                initialfile=crash_bundle.default_name(), defaultextension=".zip",
                filetypes=[("ZIP", "*.zip")])
        except Exception:  # noqa: BLE001
            path = None
        if not path:
            return None
        res = crash_bundle.make_bundle(path, settings=getattr(self, "settings", None))
        if res.get("ok"):
            messagebox.showinfo(self.t("bundle_title"), self.t("bundle_ok", path=res["path"]), parent=self)
            try:
                d = os.path.dirname(res["path"])
                if sys.platform == "win32":
                    os.startfile(d)  # noqa: S606
            except Exception:  # noqa: BLE001
                pass
        else:
            messagebox.showerror(self.t("bundle_title"), self.t("bundle_fail", err=res.get("error") or "?"),
                                 parent=self)
        return res


    # ------------------------------------------------------------------ 1.6.8 Lich su ban dich
    def _history_record(self, outs):
        """Cuoi dot that: ghi (goc, ban dich, trang thai) - khong ghi chu sach."""
        from . import history

        try:
            rev = {os.path.normcase(os.path.abspath(d)): s_ for s_, d in (getattr(self, "_output_paths", None) or {}).items() if d}
            rev.update(getattr(self, "_deliv_src", None) or {})  # 1.6.8.2: Word / song ngu da giao cung vao Lich su
            ent = []
            for o in outs or []:
                if not o:
                    continue
                src = rev.get(os.path.normcase(os.path.abspath(o)), "")
                fs = (getattr(self, "file_statuses", None) or {}).get(src)
                st = "error" if fs in (FILE_STATUS_OCR_ERROR, FILE_STATUS_TRANSLATE_ERROR) else (
                    "partial" if (fs in (FILE_STATUS_WAIT_ONLINE, FILE_STATUS_PAUSED) or (
                        fs == FILE_STATUS_WARNING and not self._file_fully_translated(src))) else "ok")
                ent.append((src, o, st))
            return history.add(ent)
        except Exception:  # noqa: BLE001 - lich su khong bao gio lam hong ket thuc dot
            return 0

    def _show_history(self):
        from . import history
        from . import save_open

        top = tk.Toplevel(self)
        top.title(self.t("history_title"))
        top.transient(self)
        top.geometry("760x380")
        cols = ("time", "src", "dst", "status")
        tv = ttk.Treeview(top, columns=cols, show="headings", selectmode="browse")
        for c, w in zip(cols, (120, 230, 260, 120)):
            tv.heading(c, text=self.t("history_col_" + c))
            tv.column(c, width=w, stretch=(c in ("src", "dst")))
        sb = ttk.Scrollbar(top, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        bar = ttk.Frame(top)
        bar.pack(side="bottom", fill="x", padx=8, pady=8)
        sb.pack(side="right", fill="y")
        tv.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=(8, 0))
        info = ttk.Label(bar, text="")
        rows = {}

        def _fill():
            tv.delete(*tv.get_children())
            rows.clear()
            items = history.view()
            for it in items:
                stt = self.t("history_st_" + it.get("status", "ok"))
                if not it["exists"]:
                    stt += " · " + self.t("history_gone")
                iid = tv.insert("", "end", values=(it.get("time", ""), os.path.basename(it.get("src") or "") or "-",
                                                   os.path.basename(it["dst"]), stt))
                rows[iid] = it
            info.config(text=self.t("history_count", n=len(items)) if items else self.t("history_empty"))
            return items

        def _sel():
            s_ = tv.selection()
            return rows.get(s_[0]) if s_ else None

        def _open():
            it = _sel()
            if it:
                if not os.path.exists(it["dst"]):
                    info.config(text=self.t("open_file_gone", name=os.path.basename(it["dst"])))
                else:
                    self._open_output(it["dst"])

        def _folder():
            it = _sel()
            if it:
                d = it["dst"] if os.path.exists(it["dst"]) else os.path.dirname(it["dst"])
                if os.path.exists(d):
                    save_open.open_folder(d, _default=lambda p: open_path(p))
                else:
                    info.config(text=self.t("open_file_gone", name=os.path.basename(it["dst"])))

        def _remove():
            it = _sel()
            if it:
                history.remove(it["dst"])
                _fill()

        def _clear():
            if messagebox.askyesno(self.t("history_title"), self.t("history_clear_ask"), parent=top):
                history.clear()
                _fill()

        for key, fn in (("btn_history_open", _open), ("btn_history_folder", _folder),
                        ("btn_history_remove", _remove), ("btn_history_clear", _clear)):
            ttk.Button(bar, text=self.t(key), command=fn).pack(side="left", padx=(0, 6))
        info.pack(side="left", padx=8)
        tv.bind("<Double-1>", lambda e: _open())
        _fill()
        self._history_win = {"top": top, "tv": tv, "fill": _fill, "open": _open, "folder": _folder,
                             "remove": _remove, "clear": _clear, "info": info, "rows": rows}
        return self._history_win

    # ------------------------------------------------------------------ 1.6.8 Hen gio bat dau dich
    _SCHED_NOW = None  # test: ham tra datetime gia






    # ------------------------------------------------------------------ 1.6.8 Khi dich xong





    # ------------------------------------------------------------------ 1.6.8 PDF tim duoc chu

    def _open_project(self):
        path = filedialog.askopenfilename(
            title=self.t("dlg_open_project"),
            initialdir=config.PROJECTS_DIR,
            filetypes=[("SachDich project", "*.sach")],
        )
        if not path:
            return
        try:
            data = load_project(path)
        except Exception as e:
            messagebox.showerror(self.t("err_open_title"), self.t("err_open_body", e=_safe_err(e)))
            return
        self.project = data
        self.pages = data.get("pages", [])
        self._live_page = None  # final3
        self._user_page_pick = None
        self._reader_page = data.get("current_page", 0)
        # FIXJ-P: du an 'auto' truoc day hien "auto - " (LANGS khong co 'auto').
        _psrc = data.get("src_lang", "auto") or "auto"
        self.src_combo.set(
            self.t("auto_detect") if _psrc == "auto"
            else f"{_psrc} - {LANGS.get(_psrc, {}).get('name', '')}"
        )
        self.dst_combo.set(
            f"{data.get('dst_lang', 'vi')} - "
            f"{LANGS.get(data.get('dst_lang', 'vi'), {}).get('name', '')}"
        )
        # Khoi phuc ca chuyen nganh va danh sach file goc (truoc day
        # chi khoi phuc 2 combo ngon ngu -> mo project y khoa bi mat
        # chuyen nganh, nut PDF giu bo cuc bao "Chua co PDF").
        spec = data.get("specialty", "general")
        self.spec_combo.set(f"{spec} - {self._spec_name(spec)}")
        self.files = []
        for p in self.pages:
            src = p.get("source", "")
            if src and src not in self.files:
                self.files.append(src)
        # A-21: hang doi luon sap xep theo ten (ke ca khi mo project).
        self.files.sort(key=lambda p: os.path.basename(p).lower())
        # Trang thai file suy ra tu cac trang da dich trong project.
        self.file_statuses = {src: self._file_status_for(src) for src in self.files}
        self._refresh_file_list()
        self._refresh_tree()
        self.log(self.t("log_project_opened", p=path, n=len(self.pages)))
        self.nb.select(self.tab_reader)
        self._load_reader_page()

    def _show_help(self):
        messagebox.showinfo(self.t("help_title"), self.t("help_body"))

    # ------------------------------------------------------------------ TAB 3
    def _build_tab_reader(self):
        t = self.tab_reader
        bar = ttk.Frame(t)
        bar.pack(fill="x", padx=10, pady=8)
        ttk.Button(bar, text=self.t("btn_open_project"), command=self._open_project).pack(
            side="left", padx=3
        )
        ttk.Button(bar, text=self.t("reader_prev"), command=lambda: self._reader_nav(-1)).pack(
            side="left", padx=3
        )
        self.reader_label = ttk.Label(bar, text=self.t("reader_no_book"))
        self.reader_label.pack(side="left", padx=10)
        ttk.Button(bar, text=self.t("reader_next"), command=lambda: self._reader_nav(1)).pack(
            side="left", padx=3
        )
        ttk.Button(bar, text=self.t("reader_bookmark"), command=self._reader_bookmark).pack(
            side="left", padx=10
        )
        ttk.Label(bar, text=self.t("reader_font_size")).pack(side="left", padx=4)
        self.font_scale = ttk.Scale(
            bar,
            from_=10,
            to=20,
            orient="horizontal",
            command=lambda v: self._reader_font(int(float(v))),
        )
        self.font_scale.pack(side="left")
        mid = ttk.PanedWindow(t, orient="horizontal")
        mid.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        lf = ttk.Frame(mid)
        ttk.Label(lf, text=self.t("lbl_orig"), style="Heading.TLabel").pack(anchor="w", pady=(0, 2))
        # fix45 E6: height=8 (mac dinh Tk = 24 dong) - truoc day 2 o chu doi
        # ~600px, o 1366x768 khung "Tra tu nhanh" ben duoi bi ep con 6px
        # (nut Tra nghia / Luu vao tu vung khong bam duoc). O chu van gian
        # het cho trong nho expand=True.
        self.read_orig = ScrolledText(
            lf, wrap="word", font=_ui_font(12), state="disabled", height=8, width=40
        )
        self.read_orig.pack(fill="both", expand=True)
        mid.add(lf, weight=1)
        rf = ttk.Frame(mid)
        ttk.Label(rf, text=self.t("lbl_trans"), style="Heading.TLabel").pack(
            anchor="w", pady=(0, 2)
        )
        self.read_trans = ScrolledText(
            rf, wrap="word", font=_ui_font(12), state="disabled", height=8, width=40
        )
        self.read_trans.pack(fill="both", expand=True)
        mid.add(rf, weight=1)
        # Dat gia tri SAU khi 2 o text da tao xong: Scale.set() goi ngay
        # callback _reader_font, dat truoc se loi AttributeError.
        self.font_scale.set(12)
        for _w, _hk in ((self.read_orig, "hint_orig"), (self.read_trans, "hint_trans")):
            _w.config(state="normal")
            self._pane_set(_w, "", _hk)
            _w.config(state="disabled")
        look = ttk.LabelFrame(t, text=self.t("lookup_title"))
        # Pack o DAY tab, truoc khung giua -> luon du cho (khong bi ep).
        look.pack(side="bottom", fill="x", padx=6, pady=4, before=mid)
        self.lookup_entry = ttk.Entry(look, width=40)
        self.lookup_entry.pack(side="left", padx=4, pady=4)
        ttk.Button(look, text=self.t("btn_lookup"),
                   command=self._lookup_word).pack(
            side="left", padx=3
        )
        # 1.6.8.3 DON: nut "＋ Lưu vào từ vựng" BO cung tab Từ vựng (vocab.db cu giu nguyen tren o).
        # FIXH-P2 (do that: cau dai tieng Phap day nut "Enregistrer…" ra ngoai): ket qua
        # tra o DONG RIENG ben duoi (chi hien sau lan tra dau), xuong dong theo be rong;
        # nut tai bo offline o cuoi dong do, chi hien khi may thieu bo offline.
        self._lookup_row = ttk.Frame(look)
        self.lookup_result = ttk.Label(self._lookup_row, text="", wraplength=900, justify="left")
        self.lookup_result.pack(side="left", fill="x", expand=True, padx=(10, 8), pady=(0, 4))
        self.lookup_result.bind("<Configure>", lambda _e: self.lookup_result.winfo_width() > 100
                                and self.lookup_result.configure(
                                    wraplength=self.lookup_result.winfo_width() - 4), add="+")
        self.lookup_get_offline_btn = ttk.Button(self._lookup_row, text=self.t("btn_lookup_get_offline"),
                                                 command=self._goto_offline_settings)
        self.read_orig.bind("<Double-Button-1>", self._reader_pick_word)
        self.read_trans.bind("<Double-Button-1>", self._reader_pick_word)

    def _reader_nav(self, step):
        if not self.pages:
            return
        # Trang hien tai phai luon duoc luu, ke ca khi chua mo project
        # (truoc day chi luu khi co project -> bam "Trang sau" mai van
        # o trang 2 vi moi lan deu tinh tu 0).
        cur = (self.project or {}).get("current_page", self._reader_page)
        cur = max(0, min(len(self.pages) - 1, cur + step))
        self._reader_page = cur
        if self.project is not None:
            self.project["current_page"] = cur
        self._load_reader_page()

    def _load_reader_page(self):
        if not self.pages:
            return
        cur = (self.project or {}).get("current_page", self._reader_page)
        cur = max(0, min(len(self.pages) - 1, cur))
        p = self.pages[cur]
        self.reader_label.config(
            text=self.t("reader_page_fmt", c=cur + 1, n=len(self.pages))
            + (
                self.t("reader_bookmarked")
                if cur in (self.project or {}).get("bookmarks", [])
                else ""
            )
        )
        # 1.6.8 C5/N10 (PREP-7): o Doc sach (chi doc) hien 10⁹/CD4⁺/H₂O nhu ban xuat chu thuong
        try:
            from .script_text import display_text as _disp
        except Exception:  # noqa: BLE001
            _disp = None
        for w, txt, hk in (
            (self.read_orig, _disp(p, "orig") if _disp else p.get("orig", ""), "hint_orig"),
            (self.read_trans, _disp(p, "trans") if _disp else p.get("trans", ""), "hint_trans"),
        ):
            w.config(state="normal")
            self._pane_set(w, txt, hk)
            w.config(state="disabled")

    def _reader_font(self, size):
        # Phong thu: callback Scale co the chay truoc khi o text tao xong
        # (vd: khoi tao giao dien) - khi do bo qua, khong bao loi.
        for w in (getattr(self, "read_orig", None), getattr(self, "read_trans", None)):
            if w is not None:
                w.config(font=_ui_font(size))

    def _reader_bookmark(self):
        if not self.pages or self.project is None:
            messagebox.showinfo(self.t("reader_no_book"), self.t("info_no_book_body"))
            return
        cur = self.project.get("current_page", 0)
        bm = self.project.setdefault("bookmarks", [])
        if cur in bm:
            bm.remove(cur)
        else:
            bm.append(cur)
        self._load_reader_page()

    def _reader_pick_word(self, event):
        w = event.widget
        try:
            word = w.get(f"@{event.x},{event.y} wordstart", f"@{event.x},{event.y} wordend")
        except tk.TclError:
            return
        word = word.strip(".,;:!?()\"“”'[]")
        if word:
            self.lookup_entry.delete(0, "end")
            self.lookup_entry.insert(0, word)
            self._lookup_word()

    def _lookup_word(self):
        word = self.lookup_entry.get().strip()
        if not word:
            return
        src = code_of(self.src_combo.get())
        dst = code_of(self.dst_combo.get())
        # FIXM: tra nghia theo che do HIEN TAI (dang o (3) -> chi offline/TM, 0 mang).
        _m3 = _translate_mode_of(self) in ("offline_only", "unknown")
        if src == "auto" and _m3:
            # FIXJ-P (M-1 cung loai): 1 tu le khong nhan dien duoc ngon ngu -> dung
            # ngon ngu da nhan dien cua sach (trang) de bo offline dung cap.
            try:
                src = self._job_src_guess()
            except Exception:  # noqa: BLE001
                src = "auto"
        _btn = getattr(self, "lookup_get_offline_btn", None)
        _row = getattr(self, "_lookup_row", None)
        if _row is not None and not _row.winfo_manager():
            try:  # dong ket qua: DUOI o nhap/nut, trong khung "Tra nhanh"
                _row.pack(side="bottom", fill="x", before=self.lookup_entry)
            except tk.TclError:
                pass
        if _btn is not None:
            try:
                _btn.pack_forget()
            except tk.TclError:
                pass
        try:
            mean = self.translator.translate_word(word, src, dst)
            self.lookup_result.config(text=f"{word} = {mean}")
            self._last_lookup = (word, mean, src, dst)
        except Exception as e:
            if getattr(e, "offline_missing", False):
                # FIXH-P2: may chua co bo offline cho cap nay -> cau ro rang (khong
                # ma loi), nut toi tai bo dich offline.
                self.lookup_result.config(text=self.t("lookup_no_offline_pack"))
                if _btn is not None:
                    try:
                        _btn.pack(side="right", padx=(3, 6), pady=(0, 4), before=self.lookup_result)
                    except tk.TclError:
                        pass
            else:
                # FIXJ-P (ui_audit 04c): cua so chinh KHONG hien ma ky thuat (E-XXX-nn) -
                # ma day du vao nhat ky, nhan chi hien ly do co dau theo ngon ngu.
                _full = _safe_err(e)
                try:
                    self.log(_full)
                except Exception:  # noqa: BLE001
                    pass
                _why = re.sub(r"^\s*E-[A-Z]+-\d+\s*:\s*", "", _full) or _full
                self.lookup_result.config(text=self.t("lookup_error", e=_why))

    def _goto_offline_settings(self):
        """FIXH-P2: mo Cai dat dung muc "Dich offline" (tai bo dich theo cap)."""
        try:
            self.nb.select(self.tab_settings)
            self.update_idletasks()
            sec = getattr(self, "_ms_frame", None)
            c = getattr(self, "_settings_canvas", None)
            if sec is not None and c is not None:
                h = max(1, sec.master.winfo_height())
                c.yview_moveto(max(0.0, (sec.winfo_y() - 8) / h))
        except tk.TclError:
            pass


    # ------------------------------------------------------------------ TAB 4
    def _build_tab_quick(self):
        t = self.tab_quick
        ttk.Label(
            t,
            text=self.t("quick_intro"),
            wraplength=1150,
        ).pack(anchor="w", padx=10, pady=8)
        bar = ttk.Frame(t)
        bar.pack(fill="x", padx=10, pady=6)
        ttk.Button(bar, text=self.t("btn_fullscreen"), command=self._quick_fullscreen).pack(
            side="left", padx=3
        )
        ttk.Button(bar, text=self.t("btn_region"), command=self._quick_region).pack(
            side="left", padx=3
        )
        ttk.Button(bar, text=self.t("btn_clipboard"), command=self._quick_clipboard).pack(
            side="left", padx=3
        )
        ttk.Button(
            bar, text=self.t("btn_translate_pasted"), command=self._quick_translate_text
        ).pack(side="left", padx=3)
        ttk.Label(t, text=self.t("lbl_quick_in"), style="Heading.TLabel").pack(anchor="w", padx=10)
        self.quick_in = ScrolledText(t, height=8, width=40, wrap="word", font=_ui_font(11))
        self.quick_in.pack(fill="x", padx=10, pady=4)
        ttk.Label(t, text=self.t("lbl_quick_out"), style="Heading.TLabel").pack(anchor="w", padx=10)
        self.quick_out = ScrolledText(t, height=10, width=40, wrap="word", font=_ui_font(11))
        self.quick_out.pack(fill="both", expand=True, padx=10, pady=4)

    def _quick_ocr_image(self, img):
        """OCR anh chup trong luong chay nen (khong dong bang giao dien:
        anh toan man hinh 300 DPI OCR mat 5-15 giay). Loi OCR bao rieng,
        khong do cho 'chup man hinh' / 'clipboard' nua."""
        opts = self._current_options()
        # OCRV: OCR nhanh anh chup = tuong tac tuc thi -> luon muc Chuẩn (Kỹ nhất ~5 phut/trang).
        opts["ocr_read_mode"] = "standard"
        # N7a (user 2026-12-09 05:46 "Quét nhanh dùng Lens như mặc định"): theo DUNG che do OCR cua app (Chi Lens mac
        # dinh / Chi may / Tu dong) nhu OCR chinh - truoc day ep ocr_lens=False (luon doc may). Chi Lens + Lens khong
        # dung duoc -> ocr_lens.apply_lens CHO + bao (the cho / thanh trang thai / o chu nay), khong lang le doc may.
        self._quick_busy = True
        self._quick_gen = getattr(self, "_quick_gen", 0) + 1
        gen = self._quick_gen
        if not self._job_active():
            # N7a: chua co dot dich -> hook cho Lens chua duoc dat (chi dat khi bat dau dot) -> dat o day de the cho /
            # thanh trang thai / o chu Quet nhanh bao ro dang cho Lens (khong cho lang le). Dot dich sau dat lai hook.
            try:
                from . import ocr_lens as _olq

                _olq.set_wait_hooks(should_stop=lambda: self._quick_gen != gen and not self._job_active(),
                                    on_wait=lambda info=None: self.job_queue.put(("lens_wait", info)),
                                    on_ok=lambda info=None: self.job_queue.put(("lens_back", info)))
            except Exception:  # noqa: BLE001
                pass
        self.set_status(self.t("status_quick_ocr"))
        self.quick_in.delete("1.0", "end")
        self.quick_in.insert("1.0", self.t("quick_waiting"))

        def _run():
            try:
                res = None
                try:
                    from . import ocr_lens as _olq2

                    _lens_first = config.ocr_reader_of(opts) == "lens_only" and _olq2.lens_allowed(opts)[0]
                except Exception:  # noqa: BLE001
                    _lens_first = False
                if _lens_first:
                    # FIXLIVE L3 (UNDERSTAND §17-L3): Chi Lens = CHI Lens - gui Lens NGAY (truoc day doc may ~2-3 phut
                    # roi moi goi Lens; chu Lens bi do vao khoi may -> anh chup nghieng 2 cot xen dong). Lens khong doc
                    # duoc -> doc may + vang ca o + bao (quick_page).
                    res = _olq2.quick_page(img, opts["src_lang"], opts,
                                           lambda o2: ocr_page(img, o2["src_lang"], o2, self.tesseract_cmd))
                if res is None:
                    res = ocr_page(img, opts["src_lang"], opts, self.tesseract_cmd)
                res["_quick_gen"] = gen
                self.job_queue.put(("quick_ocr_done", res))
            except Exception as e:
                if type(e).__name__ == "LensWaitStopped" and self._quick_gen != gen:
                    return  # lan Quet nhanh cu dang cho Lens bi thay bang lan moi -> bo im
                self.job_queue.put(("quick_ocr_error", _safe_err_box(e)))  # FIXJ-P (G3i I-6)

        threading.Thread(target=_run, daemon=True).start()

    def _quick_mark_low(self, res):
        """N7a: to VANG cac chu OCR danh dau dang ngo (low_conf_words: Lens/may) trong o chu Quet nhanh."""
        try:
            from . import review_nav

            w = self.quick_in
            w.tag_remove("quick_low", "1.0", "end")
            txt = w.get("1.0", "end-1c")
            n = 0
            for s0, e0, _wd, _k in review_nav.occurrences(txt, list(res.get("low_conf_words") or [])):
                w.tag_add("quick_low", f"1.0+{s0}c", f"1.0+{e0}c")
                n += 1
            w.tag_config("quick_low", background="#FFE066", foreground="#000000")
            self._quick_low_n = n
        except Exception:  # noqa: BLE001 - chi la danh dau
            pass

    def _quick_fullscreen(self):
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab()
        except Exception as e:
            messagebox.showerror(self.t("err_screenshot_title"), _safe_err_box(e, self._lang))
            return
        self._quick_ocr_image(img)

    def _quick_clipboard(self):
        try:
            from PIL import ImageGrab

            img = ImageGrab.grabclipboard()
        except Exception as e:
            messagebox.showerror(self.t("err_clipboard_title"), _safe_err_box(e, self._lang))
            return
        if img is None:
            messagebox.showinfo(
                self.t("info_no_clip_img_title"),
                self.t("info_no_clip_img_body"),
            )
            return
        if isinstance(img, list):
            # Copy FILE trong Explorer: grabclipboard tra ve list duong dan
            messagebox.showinfo(
                self.t("info_clip_file_title"),
                self.t("info_clip_file_body"),
            )
            return
        self._quick_ocr_image(img)

    def _quick_region(self):
        overlay = tk.Toplevel(self)
        overlay.attributes("-fullscreen", True)
        overlay.attributes("-alpha", 0.35)
        overlay.configure(bg="black")
        canvas = tk.Canvas(overlay, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        start = {}

        def on_down(e):
            start["x"], start["y"] = e.x, e.y
            canvas.delete("sel")

        def on_drag(e):
            canvas.delete("sel")
            canvas.create_rectangle(
                start["x"], start["y"], e.x, e.y, outline="red", width=2, tag="sel"
            )

        def on_up(e):
            try:
                # Nha chuot ma chua tung nhan xuong (vd: nha trong luc
                # overlay vua mo): start rong -> truoc day KeyError lam
                # kẹt lop phu den toan man hinh.
                if "x" not in start or "y" not in start:
                    return
                x0, y0 = min(start["x"], e.x), min(start["y"], e.y)
                x1, y1 = max(start["x"], e.x), max(start["y"], e.y)
                if x1 - x0 > 20 and y1 - y0 > 20:
                    try:
                        from PIL import ImageGrab

                        img = ImageGrab.grab(bbox=(x0, y0, x1, y1))
                    except Exception as ex:
                        messagebox.showerror(self.t("err_region_title"), _safe_err_box(ex, self._lang))
                        return
                    self._quick_ocr_image(img)
            finally:
                overlay.destroy()

        canvas.bind("<ButtonPress-1>", on_down)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_up)
        overlay.bind("<Escape>", lambda e: overlay.destroy())
        overlay.focus_set()

    def _quick_translate_text(self):
        """GLANE-Q1 (PC 2026-12-10 00:59, hang dump E-APP-04 62 s): truoc day goi translator.translate_text NGAY TREN
        LUONG GIAO DIEN -> Google doi CAPTCHA = cua so dong cung toi 600 s. Nay dich o LUONG NEN (nhu buoc OCR), ket
        qua tra ve qua job_queue 'call_ui'; giao dien van bam duoc. Lan bam moi khi lan cu chua xong -> bo qua lan moi
        (bao trang thai), ket qua lan cu van ve dung o."""
        text = self.quick_in.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo(self.t("info_no_text_title"), self.t("info_no_text_body"))
            return
        if getattr(self, "_quick_tr_busy", False):
            self.set_status(self.t("quick_translating"))
            return
        opts = self._current_options()
        self._quick_tr_busy = True
        if not (self.job_thread and self.job_thread.is_alive()):
            self.set_status(self.t("quick_translating"))
        tr = self.translator

        def _work():
            try:
                out = tr.translate_text(
                    text,
                    opts["src_lang"],
                    opts["dst_lang"],
                    dict(opts.get("glossary", {})),
                    opts["specialty"],
                )
                err = None
            except Exception as e:  # noqa: BLE001
                out, err = None, e
            self.job_queue.put(("call_ui", lambda: self._quick_translate_done(out, err)))

        threading.Thread(target=_work, name="quick-translate", daemon=True).start()

    def _quick_translate_done(self, out, err):
        self._quick_tr_busy = False
        if err is None:
            self.quick_out.delete("1.0", "end")
            self.quick_out.insert("1.0", out)
            _qok = True
        else:
            _qok = False
            messagebox.showerror(self.t("err_translate_title"), _safe_err_box(err, self._lang))
        # LD-N3 (tour PC 2026-12-09): truoc day thanh trang thai dung mai o "Quet xong, dang dich..." sau khi
        # da dich xong. Chi doi khi KHONG co dot dich sach dang chay (thanh trang thai la cua dot do).
        if not (self.job_thread and self.job_thread.is_alive()):
            self.set_status(self.t("status_quick_translated" if _qok else "status_ready"))

    # ------------------------------------------------------------------ TAB 5






    # ------------------------------------------------------------------ TAB 6
    def _build_tab_settings(self):
        """Cai dat (fix45): chia 4 nhom ro rang - Chung / Dich / Nang cao /
        Tu dien thuat ngu; cuon doc duoc (man 1366x768 truoc day bi cat mat
        tu dien + nut Luu); nut Luu cai dat CO DINH o day tab, luon thay."""
        t = self.tab_settings
        bar = ttk.Frame(t)
        bar.pack(side="bottom", fill="x", padx=14, pady=(4, 8))
        ttk.Separator(t, orient="horizontal").pack(side="bottom", fill="x")
        self.btn_save_settings = ttk.Button(
            bar,
            text=self.t("btn_save_settings"),
            command=self._save_settings,
            style="Primary.TButton",
        )
        self.btn_save_settings.pack(side="left")
        body = self._scrollable_tab(t, register=False)

        def _section(key):
            sec = ttk.LabelFrame(body, text=self.t(key))
            sec.pack(fill="x", padx=12, pady=(8, 2))
            sec.columnconfigure(1, weight=1)
            return sec

        def _wrap_self(lb):
            # wraplength theo CHINH label (rong cua no chi doi khi cua so
            # doi co, khong lap khi xuong dong - chi cao doi).
            lb.bind(
                "<Configure>",
                lambda _e: lb.winfo_width() > 100 and lb.configure(wraplength=lb.winfo_width() - 4),
            )
            return lb

        def _hint(sec, row, key, **kw):
            lb = ttk.Label(sec, text=self.t(key, **kw), style="Muted.TLabel")
            lb.grid(row=row, column=1, columnspan=3, sticky="we", padx=6, pady=(0, 4))
            return _wrap_self(lb)

        # 1.6.8.3 DON (DON_MENU_CAIDAT.md, user 11:19 giao quyen): nhom "Chung" BO - Ngon ngu giao dien (co dinh tieng
        # Viet) + Che do toi bo; Duong dan Tesseract AN vao Nang cao (duoi cong tac du phong offline).
        self.dark_var = tk.BooleanVar(value=False)
        # ---- Luu & mo ket qua (SAVE, user 2026-11-26 22:46-22:48) - bo "Mở bằng"; "Tuỳ chỉnh Word" vao Nang cao
        self._build_save_section(_section("set_sec_save"), _hint, _wrap_self)
        # ---- T5 (user 22:56): giu may thuc + tu dich tiep + 1 o bao (3 o gop); ntfy / khay / thu thong bao bo
        self._build_attention_section(_section("set_sec_attention"), _wrap_self)
        # 1.6.8.3 DON (user 11:17-11:21): nhom "Dich" (Dich vu chinh + 3 che do dich) va "OCR" (3 che do doc, Chuan /
        # Ky nhat + mo hinh doc lai) BO - man chinh chi Lens + Google; du phong offline = 1 cong tac o Nang cao.
        # ---- Nang cao
        f = _section("adv_title")
        row = 0
        ttk.Label(f, text=self.t("lbl_google_where")).grid(
            row=row, column=0, sticky="w", padx=6, pady=4
        )
        _gl = [self._google_mode_label(k) for k in self._GOOGLE_MODES]
        self.google_mode_adv_combo = ttk.Combobox(
            f, values=_gl, state="readonly", width=min(48, max(len(x) for x in _gl) + 2)
        )
        self.google_mode_adv_combo.grid(row=row, column=1, columnspan=2, sticky="w", padx=6, pady=4)
        self.google_mode_adv_combo.set(self._google_mode_label(self._google_current_mode()))
        row += 1
        _hint(f, row, "hint_real_profile")
        row += 1
        # MOI: 1 cong tac du phong offline (mac dinh TAT, user 11:21 "thực sự tôi không muốn dùng nó")
        self.offline_fallback_var = tk.BooleanVar(value=offline_fallback_on(self.settings))
        _fr, _lb, _cb = self._mk_check(f, self.t("chk_offline_fallback"), self.offline_fallback_var)
        _fr.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=(6, 1))
        _wrap_self(_lb)
        self.chk_offline_fallback = _cb
        row += 1
        _hint(f, row, "hint_offline_fallback")
        row += 1
        # 1.6.8.4: nhip cham cho sach dai (mac dinh TAT, user duyet 14/12)
        from . import slow_pace as _sp_ui

        self.slow_pace_var = tk.BooleanVar(value=_sp_ui.enabled(self.settings))
        _fr2, _lb2, _cb2 = self._mk_check(f, self.t("chk_slow_pace"), self.slow_pace_var)
        _fr2.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=(6, 1))
        _wrap_self(_lb2)
        self.chk_slow_pace = _cb2
        row += 1
        _hint(f, row, "hint_slow_pace")
        row += 1
        # S11 (1.6.8.6): muc nhip cham - mac dinh than trong nhu cu; nhanh
        # hon la lua chon cua user, nhan ghi ro nguy co bi chan cao hon.
        ttk.Label(f, text=self.t("lbl_slow_pace_level")).grid(
            row=row, column=0, sticky="w", padx=6, pady=(2, 6))
        self.slow_pace_level_combo = ttk.Combobox(
            f, state="readonly", width=52,
            values=[self.t("slow_pace_level_careful"),
                    self.t("slow_pace_level_faster")])
        self.slow_pace_level_combo.current(
            1 if _sp_ui.level_of(self.settings) == "faster" else 0)
        self.slow_pace_level_combo.grid(
            row=row, column=1, columnspan=3, sticky="we", padx=6, pady=(2, 6))
        row += 1
        # 1.6.8.6: preset theo loai sach (chi ap khi user chon + luu).
        ttk.Label(f, text=self.t("lbl_preset")).grid(
            row=row, column=0, sticky="w", padx=6, pady=(2, 6))
        self.preset_combo = ttk.Combobox(
            f, state="readonly", width=52,
            values=[self.t("preset_none"), self.t("preset_medical"),
                    self.t("preset_novel"), self.t("preset_scan"),
                    self.t("preset_office")])
        _preset_keys = ("", "medical", "novel", "scan", "office")
        self.preset_combo.current(
            _preset_keys.index(self.settings.get("preset"))
            if self.settings.get("preset") in _preset_keys else 0)
        self.preset_combo.grid(
            row=row, column=1, columnspan=3, sticky="we", padx=6, pady=(2, 6))
        row += 1
        # 1.6.8.4 huong 1: ngan sach khoi luong dich (mac dinh BAT, so la
        # diem khoi dau bao thu - xem hint; bam Tiep tuc la qua duoc ngay)
        from . import volume_budget as _vb_ui

        _vb_en, _vb_sess, _vb_day, _vb_rest = _vb_ui.settings_of(self.settings)
        self.volume_budget_var = tk.BooleanVar(value=_vb_en)
        _fr3, _lb3, _cb3 = self._mk_check(f, self.t("chk_volume_budget"), self.volume_budget_var)
        _fr3.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=(6, 1))
        _wrap_self(_lb3)
        self.chk_volume_budget = _cb3
        row += 1
        _hint(f, row, "hint_volume_budget")
        row += 1
        self.budget_session_entry = None
        self.budget_day_entry = None
        self.budget_rest_entry = None
        for _lbl_key, _val, _attr in (
                ("lbl_budget_session", _vb_sess, "budget_session_entry"),
                ("lbl_budget_day", _vb_day, "budget_day_entry"),
                ("lbl_budget_rest", _vb_rest, "budget_rest_entry")):
            ttk.Label(f, text=self.t(_lbl_key)).grid(
                row=row, column=0, sticky="w", padx=(18, 6), pady=2)
            _ent = ttk.Entry(f, width=16)
            _ent.grid(row=row, column=1, sticky="w", padx=6, pady=2)
            _ent.insert(0, str(_val))
            setattr(self, _attr, _ent)
            row += 1
        # 1.6.9.3: hoc nguong chan tu so so lieu -> goi y ngan sach
        # than trong; chi doi khi user bam Ap dung (khong tu nang tran).
        self._budget_suggestion = _vb_ui.budget_suggestion(self.settings)
        if self._budget_suggestion:
            _sug_lb = ttk.Label(
                f, text=self._budget_suggestion["line"],
                style="Muted.TLabel")
            _sug_lb.grid(row=row, column=0, columnspan=3, sticky="we",
                         padx=(18, 6), pady=(2, 6))
            _wrap_self(_sug_lb)
            self.btn_apply_budget_suggestion = ttk.Button(
                f, text="Áp dụng gợi ý",
                command=self._apply_budget_suggestion)
            self.btn_apply_budget_suggestion.grid(
                row=row, column=3, sticky="w", padx=6, pady=(2, 6))
            row += 1
        # duoi cong tac: Duong dan Tesseract (chi can khi du phong) + tai bo dich offline (chi khi user bam)
        ttk.Label(f, text=self.t("lbl_tess_path")).grid(row=row, column=0, sticky="w", padx=(18, 6), pady=4)
        self.tess_entry = ttk.Entry(f, width=50)
        self.tess_entry.grid(row=row, column=1, sticky="we", padx=6, pady=4)
        self.tess_entry.insert(0, self.tesseract_cmd or "")
        ttk.Button(f, text=self.t("btn_browse"), command=self._browse_tesseract).grid(row=row, column=2, padx=4)
        ttk.Button(f, text=self.t("btn_auto_find"), command=self._auto_tesseract).grid(row=row, column=3, padx=4)
        row += 1
        self._ms_holder = ttk.Frame(f)
        self._ms_holder.grid(row=row, column=0, columnspan=4, sticky="we", padx=(18, 6), pady=(0, 4))
        self.btn_ms_show = ttk.Button(self._ms_holder, text=self.t("btn_ms_show"), command=self._ms_show_lazy)
        self.btn_ms_show.grid(row=0, column=0, sticky="w")
        row += 1
        # Chuyen nganh (an tu man chinh, mac dinh Y te)
        ttk.Label(f, text=self.t("lbl_specialty")).grid(row=row, column=0, sticky="w", padx=6, pady=4)
        ttk.Combobox(f, textvariable=self._spec_var, values=list(self.spec_combo.cget("values")), state="readonly",
                     width=30).grid(row=row, column=1, sticky="w", padx=6, pady=4)
        row += 1
        # Toc do (an tu thanh duoi + nhom Khi dang dich)
        row = self._build_speed_section(f, row, _wrap_self)
        # Tuy chinh Word (an tu nhom Luu & mo)
        row = self._build_word_look(f, row, _hint)
        # 1.6.8.9: nen anh quet khi xuat PDF (mac dinh TAT; mau "Gui chia
        # se nhe" tu bat). Giu lop chu + cho vang, san doc ro 120 DPI.
        self.compress_scan_var = tk.BooleanVar(
            value=bool(self.settings.get("compress_scan_pdf")))
        _fr9, _lb9, _cb9 = self._mk_check(
            f, "Nén ảnh quét khi xuất PDF (file nhẹ hơn, giữ lớp chữ + chỗ vàng)",
            self.compress_scan_var)
        _fr9.grid(row=row, column=0, columnspan=4, sticky="we", padx=6, pady=(6, 1))
        _wrap_self(_lb9)
        self.chk_compress_scan = _cb9
        row += 1
        # 1.6.9.0 (5): chinh thang trang/hinh nghieng truoc Lens, chi
        # khi goc chac chan; mac dinh BAT (ocr_deskew san co), tat duoc.
        self.deskew_var = tk.BooleanVar(
            value=bool(self.settings.get("ocr_deskew", True)))
        _fr10, _lb10, _cb10 = self._mk_check(
            f, "Chỉnh thẳng trang/hình nghiêng trước khi Lens đọc "
               "(chỉ khi đo chắc góc, bản gốc giữ nguyên)",
            self.deskew_var)
        _fr10.grid(row=row, column=0, columnspan=4, sticky="we",
                   padx=6, pady=(6, 1))
        _wrap_self(_lb10)
        self.chk_deskew = _cb10
        row += 1
        # 1.6.9.2: kiem tra bang Word/Excel THAT (mac dinh TAT; mo an
        # chi doc ban dich sau khi dich, may khong co Office thi bo qua,
        # loi chi liet ke Can soat, khong bao gio chan file ra).
        self.office_com_verify_var = tk.BooleanVar(
            value=bool(self.settings.get("office_com_verify")))
        _fr11, _lb11, _cb11 = self._mk_check(
            f, "Kiểm tra bản dịch Word/Excel bằng Word/Excel thật trên máy "
               "(mở ẩn chỉ đọc sau khi dịch; máy không có Office thì bỏ "
               "qua, lỗi chỉ liệt kê Cần soát, không bao giờ chặn file ra)",
            self.office_com_verify_var)
        _fr11.grid(row=row, column=0, columnspan=4, sticky="we",
                   padx=6, pady=(6, 1))
        _wrap_self(_lb11)
        self.chk_office_com_verify = _cb11
        row += 1
        # Quen moi cho da sua (gop 2 nut Quen)
        ttk.Button(f, text=self.t("btn_forget_all_fixes"), command=self._forget_all_fixes).grid(
            row=row, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 6))
        row += 1
        # 1.6.8.8 lane B A1/R3-4/R3-5/C5: nut that sao luu/khoi phuc/don
        # dem/quay lai + thu muc tu sao luu ban sua/tu dien.
        _lb_row = ttk.Frame(f)
        _lb_row.grid(row=row, column=0, columnspan=4, sticky="w", padx=6, pady=(4, 2))
        self.btn_backup_now = ttk.Button(_lb_row, text="Sao lưu ngay",
                                         command=self._backup_now)
        self.btn_backup_now.pack(side="left", padx=3)
        self.btn_restore_backup = ttk.Button(
            _lb_row, text="Khôi phục sao lưu…",
            command=self._restore_backup_dialog)
        self.btn_restore_backup.pack(side="left", padx=3)
        self.btn_cleanup_cache = ttk.Button(
            _lb_row, text="Dọn đệm an toàn…",
            command=self._cleanup_cache_dialog)
        self.btn_cleanup_cache.pack(side="left", padx=3)
        # 1.6.9.2 don giao dien: bo nut "Quay lai ban truoc cap
        # nhat" + "Khoi phuc ban sua/tu dien" - ca hai la 1 dong
        # trong hop thoai "Khoi phuc sao luu" (bang chung trong
        # core1692_b.DECLUTTER_1692), khong mat duong khoi phuc nao.
        row += 1
        ttk.Label(f, text="Thư mục tự sao lưu bản sửa/từ điển:").grid(
            row=row, column=0, sticky="w", padx=6, pady=4)
        self.auto_backup_entry = ttk.Entry(f, width=44)
        self.auto_backup_entry.grid(row=row, column=1, sticky="we", padx=6, pady=4)
        self.auto_backup_entry.insert(
            0, str(self.settings.get("auto_backup_dir") or ""))
        ttk.Button(f, text=self.t("btn_browse"),
                   command=self._browse_auto_backup).grid(row=row, column=2, padx=4)
        row += 1
        # UIC: bo o nhap URL LibreTranslate (an hoan toan; gia tri cu giu nguyen trong settings.json, khong dung).
        # fix45 E2: bo o "Ma khoa DeepL" (user chot KEYLESS-ONLY 2026-11-22).
        # ---- Tu dien thuat ngu
        f = _section("lbl_glossary")
        self.gloss_tree = ttk.Treeview(f, columns=("term", "trans"), show="headings", height=6)
        self.gloss_tree.heading("term", text=self.t("col_term"))
        self.gloss_tree.heading("trans", text=self.t("col_gloss_trans"))
        self.gloss_tree.grid(row=0, column=0, columnspan=4, sticky="we", padx=6, pady=4)
        gb = ttk.Frame(f)
        gb.grid(row=1, column=0, columnspan=4, sticky="w", padx=6, pady=(0, 6))
        ttk.Button(gb, text=self.t("btn_gloss_add"), command=self._gloss_add).pack(
            side="left", padx=3
        )
        ttk.Button(gb, text=self.t("btn_gloss_delete"), command=self._gloss_delete).pack(
            side="left", padx=3
        )
        # 1.6.8 lean 4: nhap / xuat Excel + danh sach ten khong bao gio dich
        ttk.Button(gb, text=self.t("btn_gloss_import_xlsx"), command=self._gloss_import_xlsx).pack(side="left", padx=3)
        ttk.Button(gb, text=self.t("btn_gloss_export_xlsx"), command=self._gloss_export_xlsx).pack(side="left", padx=3)
        ttk.Label(f, text=self.t("lbl_never_translate"), style="Muted.TLabel").grid(
            row=2, column=0, columnspan=4, sticky="w", padx=6)
        self.never_list = tk.Listbox(f, height=4, exportselection=False)
        self.never_list.grid(row=3, column=0, columnspan=4, sticky="we", padx=6, pady=2)
        nb_ = ttk.Frame(f)
        nb_.grid(row=4, column=0, columnspan=4, sticky="w", padx=6, pady=(0, 6))
        ttk.Button(nb_, text=self.t("btn_never_add"), command=self._never_add).pack(side="left", padx=3)
        ttk.Button(nb_, text=self.t("btn_never_delete"), command=self._never_delete).pack(side="left", padx=3)
        f.columnconfigure(0, weight=1)
        self._refresh_gloss()

    def _browse_auto_backup(self):
        d = filedialog.askdirectory(title="Thư mục tự sao lưu bản sửa/từ điển")
        if d:
            self.auto_backup_entry.delete(0, "end")
            self.auto_backup_entry.insert(0, d)
            self.settings["auto_backup_dir"] = d
            config.save_settings(self.settings)
            self._auto_backup_edits_tick()

    def _browse_tesseract(self):
        p = filedialog.askopenfilename(
            title=self.t("dlg_choose_tess"), filetypes=[("tesseract.exe", "tesseract.exe")]
        )
        if p:
            self.tess_entry.delete(0, "end")
            self.tess_entry.insert(0, p)

    def _auto_tesseract(self):
        p = config.find_tesseract(self.settings)
        self.tess_entry.delete(0, "end")
        self.tess_entry.insert(0, p or "")
        messagebox.showinfo(
            self.t("info_auto_find_title"),
            self.t("info_auto_find_found", p=p) if p else self.t("info_auto_find_missing"),
        )

    def _browse_outdir(self):
        _cur = self.outdir_entry.get().strip()
        d = filedialog.askdirectory(
            title=self.t("dlg_choose_outdir"), initialdir=_cur if os.path.isdir(_cur) else None
        )
        if d:
            self.outdir_entry.delete(0, "end")
            self.outdir_entry.insert(0, d)
            _v = getattr(self, "save_loc_var", None)
            if _v is not None:
                _v.set("fixed")  # SAVE: chon thu muc = chon "Thu muc co dinh"

    def _refresh_gloss(self):
        # NB-1 (dem 14/12): bang hien tu dien chung + tu dien rieng cua
        # cuon dang mo (rieng thang chung) - muc rieng phai NHIN THAY va
        # xoa duoc, khong an trong settings roi "song lai" sau khi xoa.
        for row in self.gloss_tree.get_children():
            self.gloss_tree.delete(row)
        merged = dict(self.settings.get("glossary") or {})
        try:
            books = self.settings.get("book_glossaries") or {}
            for _f in (getattr(self, "files", None) or []):
                merged.update(books.get(self._book_key(_f)) or {})
        except Exception:  # noqa: BLE001
            pass
        for k, v in merged.items():
            self.gloss_tree.insert("", "end", values=(k, v))
        self._refresh_never()

    def _refresh_never(self):
        lb = getattr(self, "never_list", None)
        if lb is None:
            return
        lb.delete(0, "end")
        for n in self.settings.get("never_translate") or []:
            lb.insert("end", n)

    def _never_add(self):
        from tkinter import simpledialog

        name = simpledialog.askstring(self.t("btn_never_add"), self.t("dlg_never_prompt"))
        name = " ".join(str(name or "").split())
        if not name:
            return
        cur = list(self.settings.get("never_translate") or [])
        if name.lower() not in {x.lower() for x in cur}:
            cur.append(name)
        self.settings["never_translate"] = cur
        self._refresh_never()

    def _never_delete(self):
        lb = getattr(self, "never_list", None)
        sel = lb.curselection() if lb is not None else ()
        if not sel:
            return
        name = lb.get(sel[0])
        self.settings["never_translate"] = [x for x in self.settings.get("never_translate") or [] if x != name]
        self._refresh_never()

    def _gloss_xlsx_labels(self):
        return {k: self.t("xlsx_" + k) for k in ("sheet_gloss", "sheet_never", "col_term", "col_trans", "col_never")}

    def _gloss_export_xlsx(self, path=None):
        from . import glossary_xlsx as GX

        path = path or filedialog.asksaveasfilename(title=self.t("btn_gloss_export_xlsx"),
                                                    filetypes=[("Excel", "*.xlsx")], defaultextension=".xlsx",
                                                    initialfile="thuat_ngu.xlsx")
        if not path:
            return None
        try:
            n, m = GX.export_xlsx(path, self.settings.get("glossary") or {}, self.settings.get("never_translate") or [],
                                  self._gloss_xlsx_labels())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(self.t("btn_gloss_export_xlsx"), self.t("err_gloss_xlsx", e=_safe_err(e)))
            return None
        self.log(self.t("log_gloss_exported", n=n, m=m, p=os.path.basename(path)))
        return n, m

    def _gloss_import_xlsx(self, path=None):
        """Nhap them vao bang hien co (KHONG xoa muc cu); file nguon chi doc. Bao ro so muc them/doi/bo qua."""
        from . import glossary_xlsx as GX

        path = path or filedialog.askopenfilename(title=self.t("btn_gloss_import_xlsx"),
                                                  filetypes=[("Excel", "*.xlsx")])
        if not path:
            return None
        try:
            g, nv, st = GX.import_xlsx(path, self.settings.get("glossary") or {},
                                       self.settings.get("never_translate") or [])
        except Exception as e:  # noqa: BLE001 - file hong / khong phai xlsx: bang cu giu nguyen
            messagebox.showerror(self.t("btn_gloss_import_xlsx"), self.t("err_gloss_xlsx", e=_safe_err(e)))
            return None
        self.settings["glossary"] = g
        self.settings["never_translate"] = nv
        self._refresh_gloss()
        msg = self.t("info_gloss_imported", a=st["added"], c=st["changed"], s=st["skipped"], n=st["never_added"])
        self.log(msg)
        messagebox.showinfo(self.t("btn_gloss_import_xlsx"), msg)
        return st

    def _gloss_add(self):
        from tkinter import simpledialog

        term = simpledialog.askstring(self.t("dlg_add_term"), self.t("dlg_term_prompt"))
        if not term:
            return
        trans = simpledialog.askstring(
            self.t("dlg_add_term"), self.t("dlg_term_trans_prompt", term=term)
        )
        if trans is None:
            return
        # E2 + NB-1: dang mo 1 cuon -> thuat ngu vao tu dien RIENG cua
        # cuon do (khong ro sang cuon khac qua tu dien chung); khong mo
        # cuon nao -> tu dien chung nhu cu.
        if getattr(self, "files", None):
            _bk = self._book_key(self.files[0])
            self.settings.setdefault("book_glossaries", {}).setdefault(_bk, {})[
                term.strip().lower()] = trans.strip()
        else:
            self.settings.setdefault("glossary", {})[term.strip().lower()] = trans.strip()
        self._refresh_gloss()

    def _gloss_delete(self):
        sel = self.gloss_tree.selection()
        if not sel:
            return
        term = self.gloss_tree.item(sel[0], "values")[0]
        # NB-1: xoa khoi MOI noi (chung + moi tu dien rieng cuon) - truoc
        # day chi xoa chung, muc rieng cuon song lai o dot sau im lang.
        self.settings.get("glossary", {}).pop(term, None)
        for _bg in (self.settings.get("book_glossaries") or {}).values():
            if isinstance(_bg, dict):
                _bg.pop(term, None)
        self._refresh_gloss()

    def _save_settings(self):
        # FIXC (G3c NEW-MAJOR-4): settings.json dang bi khoa -> khong luu gi
        # (ke ca ngon ngu / thu muc): mo hop bao + de user bam Thu lai truoc.
        if getattr(self, "_settings_locked", False) or self.settings.get("_settings_unreadable"):
            self._show_settings_locked()
            return
        # Luu ca lua chon tab 1 (ngon ngu/chuyen nganh/bo cuc) - truoc
        # day chi luu cai dat tab nay nen mo lai app la mat het.
        self._persist_choices()
        # fix45: chup lai cai dat trinh duyet TRUOC khi sua (Translator dung
        # chung dict settings nen so sanh sau khi sua luon thay "giong").
        _gb_keys = ("google_browser", "google_browser_custom", "google_browser_real")
        _old_gb = tuple(self.settings.get(k) for k in _gb_keys)
        _adv = getattr(self, "google_mode_adv_combo", None)
        if _adv is not None and _adv.get():
            self.settings["google_browser"] = self._google_mode_key(_adv.get())
        self.settings["tesseract_path"] = self.tess_entry.get().strip()
        # 1.6.8.3 DON: Ngon ngu giao dien / Dich vu chinh / 3 che do dich / Nghi giua lan dich / chinh sach khi Google
        # loi / Che do toi / Chuan-Ky nhat / 3 che do OCR BO khoi Cai dat -> gia tri co dinh (migrate_settings_1683).
        self.settings.pop(_LEGACY_EMAIL_KEY, None)  # MIGRATION N4
        _ofv = getattr(self, "offline_fallback_var", None)
        if _ofv is not None:
            _was = offline_fallback_on(self.settings)
            self.settings["offline_fallback_on_no_network"] = bool(_ofv.get())
            if _was != bool(_ofv.get()):
                self.log("ⓘ " + self.t("log_offline_fallback_" + ("on" if _ofv.get() else "off")))
        _spv = getattr(self, "slow_pace_var", None)
        if _spv is not None:
            self.settings["slow_pace_long_book"] = bool(_spv.get())
            _spl = getattr(self, "slow_pace_level_combo", None)
            if _spl is not None:
                self.settings["slow_pace_level"] = (
                    "faster" if _spl.current() == 1 else "careful")
            _pre = getattr(self, "preset_combo", None)
            if _pre is not None and _pre.current() > 0:
                from . import lane_b_extras as _lx_pre

                _name = ("", "medical", "novel", "scan", "office")[_pre.current()]
                self.settings = _lx_pre.apply_preset(self.settings, _name)
                self.slow_pace_var.set(bool(self.settings.get("slow_pace_long_book")))
            try:
                from . import slow_pace as _sp_save

                _sp_save.apply(bool(_spv.get()),
                               _sp_save.level_of(self.settings))
            except Exception:  # noqa: BLE001
                pass
        _vbv = getattr(self, "volume_budget_var", None)
        if _vbv is not None:
            self.settings["volume_budget_enabled"] = bool(_vbv.get())
            for _attr, _key in (
                    ("budget_session_entry", "volume_budget_session_chars"),
                    ("budget_day_entry", "volume_budget_day_chars"),
                    ("budget_rest_entry", "volume_budget_rest_min")):
                _ent = getattr(self, _attr, None)
                if _ent is not None:
                    try:
                        self.settings[_key] = int(str(_ent.get()).replace(".", "").replace(",", "").strip())
                    except (TypeError, ValueError):
                        # NB-5: so go sai -> giu gia tri cu NHUNG o nhap
                        # hien lai so that dang dung + 1 dong nhat ky,
                        # khong de user tuong so vua go da duoc luu.
                        _cur = self.settings.get(_key)
                        try:
                            _ent.delete(0, "end")
                            _ent.insert(0, str(_cur if _cur is not None else ""))
                        except Exception:  # noqa: BLE001
                            pass
                        self.log("⚠ " + self.t("log_budget_entry_invalid",
                                                v=str(_cur)))
        self.settings["output_dir"] = self.outdir_entry.get().strip()
        _ab = getattr(self, "auto_backup_entry", None)
        if _ab is not None:
            self.settings["auto_backup_dir"] = _ab.get().strip()
        self._save_settings_saveopen()  # SAVE: Luu & mo ket qua
        _ep = getattr(self, "export_preset_combo", None)
        if _ep is not None and _ep.current() >= 0:
            from . import book1689 as _bk_save

            _bk_save.apply_preset(
                self.settings, _bk_save.PRESET_ORDER[_ep.current()])
        _cv = getattr(self, "compress_scan_var", None)
        if _cv is not None:
            # Cong tac Nang cao la lua chon cuoi cua user (ke ca tat nen
            # khi dang dung mau chia se).
            self.settings["compress_scan_pdf"] = bool(_cv.get())
        _dv = getattr(self, "deskew_var", None)
        if _dv is not None:
            self.settings["ocr_deskew"] = bool(_dv.get())
        _ocv = getattr(self, "office_com_verify_var", None)
        if _ocv is not None:
            self.settings["office_com_verify"] = bool(_ocv.get())
        self._save_settings_attention()  # T5
        self._save_settings_speed()  # P5
        migrate_settings_1683(self.settings)  # giu gia tri thuan Lens + Google + lua chon da bo
        self._refresh_mode_badge()
        config.save_settings(self.settings)
        self.tesseract_cmd = config.find_tesseract(self.settings)
        # Duong dan Tesseract doi -> banner canh bao co the can an/hien lai.
        self._refresh_banner()
        # A-14: giu cooldown ghi dia khi luu cai dat (tao moi Translator).
        # R5: dong worker trinh duyet cua Translator cu truoc khi tao
        # moi (khong de tien trinh worker cu song sot).
        # fix45: GIU cua so Google khi luu Cai dat (chuyen sang Translator
        # moi); chi ngat khi user doi trinh duyet dung cho Google.
        _keep_w = None
        try:
            if _old_gb == tuple(self.settings.get(k) for k in _gb_keys):
                _keep_w = self.translator.take_browser_worker()
            else:
                self.translator.close_browser_worker()
        except Exception:
            pass
        # realfix C/D2: dung LAI TM cu (1 ket noi SQLite duy nhat toi tm.db,
        # khong de ket noi cu mo treo -> Windows khoa file); App van la chu
        # -> destroy() dong. Dot dang chay (Translator cu) dung chung TM nay.
        _old_tm = getattr(self.translator, "tm", None)
        _old_tr = self.translator
        self.translator = Translator(self.settings, cooldown=ProviderCooldown(), tm=_old_tm)
        if _old_tm is not None:
            self.translator._owns_tm = True
        # FIXM: giu bo dem doan dich offline o (3) (Luu Cai dat giua dot -> trang dang
        # dich van nhan ra khoi (3), khong tu nang cap N3).
        try:
            self.translator.offline3_count = int(getattr(_old_tr, "offline3_count", 0) or 0)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.translator.adopt_browser_worker(_keep_w)
        except Exception:
            pass
        self._wire_translator_waits()  # realfix D2: nut Dung van cat duoc lan cho
        self._hook_offline()
        self._sync_google_combos()
        self._apply_theme()
        # Doi ngon ngu giao dien chi ap dung sau khi khoi dong lai app
        # (khong live-refresh toan bo widget) - bao ro bang ngon ngu
        # hien tai de nguoi dung biet.
        # 1.6.8.3 (user 11:15): bo hop "Đã lưu cài đặt" (lap) - 1 dong trang thai noi ro.
        self.set_status(self.t("status_settings_saved"))


def _startup_marker_path():
    """File danh dau app da mo cua so chinh thanh cong (de build.bat /
    build.ps1 kiem tra khoi dong that, thay vi chi biet tien trinh con
    song - hop thoai loi modal cung lam tien trinh song)."""
    import os
    import sys

    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, ".sachdich_started")


def main(argv=None):
    """Mo app; file keo-tha len icon exe (sys.argv[1:]) thi them thang
    vao hang doi (A-21, hoc VI-Translate: tha len icon = 0 click trong app)."""
    _argv = list(sys.argv[1:] if argv is None else argv)
    _ar_plan = None
    try:
        from . import auto_resume as _ar

        if _ar.RESUME_FLAG in _argv:
            # (D) tu dich tiep: mo tu HKCU Run sau khi dang nhap. Khong co gi de
            # lam -> go dang ky + thoat im (khong dung giao dien).
            _off = _ar.setting_off_on_disk(config.SETTINGS_PATH)
            _ar_plan = _ar.preflight(config.BASE_DIR, setting_on=not _off)
            if _ar_plan.get("kind") == "exit":
                _ar.unregister()
                if _off:
                    _ar.mark_state(config.BASE_DIR, False)
                return 0
    except Exception:  # noqa: BLE001
        _ar_plan = None
    app = App()
    # GUARD (v1.6.7): bat loi toan cuc (Tk + luong nen) + nhan tin hieu tu lan
    # mo app thu 2 (hien cua so, them file). Ca 2 khong bao gio raise.
    try:
        from . import crash_guard, single_instance

        crash_guard.install(app)
        single_instance.serve(app)
        from . import crash_bundle  # 1.6.8 lean 6: ghi ngan xep khi treo + fatal.txt

        crash_bundle.start_hang_watch(app)
    except Exception:  # noqa: BLE001
        pass
    if _ar_plan is not None:
        try:
            if app._ar_boot(_ar_plan) == "exit":
                app.destroy()
                return 0
        except Exception:  # noqa: BLE001
            pass
    app._ar_ready = True  # (D) tu dich tiep: tu day _ar_sync moi dong toi dang ky Run
    dropped = paths_from_argv(list(sys.argv[1:] if argv is None else argv))
    if dropped:
        n = app.add_paths(dropped)
        if n:
            app.log(app.t("log_dropped", n=n))
    try:
        app.update_idletasks()
        app.update()
        with open(_startup_marker_path(), "w", encoding="utf-8") as f:
            f.write("ok")
    except Exception:
        pass
    app.mainloop()


if __name__ == "__main__":
    main()
