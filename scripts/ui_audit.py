"""fix45 UI (E1/E6/E8): chup + kiem ke + do hinh hoc MOI man hinh cua SachDich Pro.

Chay (1 tien trinh / 1 ti le, tk scaling dung chung theo DISPLAY):
  xvfb-run -a -s "-screen 0 1366x768x24" python scripts/ui_audit.py <outdir> <scale> [langs]

Man hinh ao 1366x768. Cua so chinh 1366x700 tai (0,0) = vung client cua so
phong to tren man 1366x768 cua Windows (taskbar ~40 + thanh tieu de ~28).
scale 1.25 = mo phong Windows 125% (app khai bao DPI-aware -> Tk phong chu
theo tk scaling, kich thuoc pixel co dinh giu nguyen - dung nhu tren Windows).

Ket qua: <outdir>/png/<man>_<lang>_x<scale>.png, <outdir>/inventory_x<scale>.json
(chu cua moi widget theo man/ngon ngu), <outdir>/geometry_x<scale>.json (moi
loi: widget tran ra ngoai cua so/man hinh, chu bi cat, nut phai cuon moi thay).
"""
import json
import os
import re
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
out = sys.argv[1]
scale = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
langs = sys.argv[3].split(",") if len(sys.argv) > 3 else ["vi", "en", "fr"]
os.makedirs(os.path.join(out, "png"), exist_ok=True)
# realfix D7: ho so tam rieng (HOME + USERPROFILE + APPDATA + LOCALAPPDATA +
# SACHDICH_DATA_DIR, chan mang) - tren Windows HOME bi bo qua.
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _isolate  # noqa: E402

tmphome = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(tmphome, "SachDichPro")
os.makedirs(os.path.join(tmphome, "SachDichPro"), exist_ok=True)
# Man hinh muc tieu: mac dinh laptop 1366x768; SACHDICH_AUDIT_SCREEN=1920x1080
# = man hinh that cua user (realpc: 1920x1080 @125%, taskbar 40 px).
_scr = os.environ.get("SACHDICH_AUDIT_SCREEN", "1366x768").lower().split("x")
SCREEN_W, SCREEN_H = int(_scr[0]), int(_scr[1])

import tkinter as tk  # noqa: E402
import tkinter.font as tkfont  # noqa: E402
from tkinter import ttk as _ttk_mod  # noqa: E402
from unittest import mock  # noqa: E402

from PIL import ImageGrab  # noqa: E402

_orig_init = tk.Tk.__init__
_BASE = []


def _target_scaling(base, scale):
    """R2 (realpc2): ti le TUYET DOI. App khai bao DPI-aware tren Windows ->
    tren may 125% tk scaling GOC da la 120/72; truoc day nhan them `scale`
    -> "x1.25" thanh ~156% va "x1" thanh 125%. Nay: x1 = 96 dpi, x1.25 =
    120 dpi tren MOI may. Linux/Xvfb bao DPI > 96 thi giu phan du do (do
    khat hon, khong noi long)."""
    unit = 96 / 72
    extra = 1.0 if sys.platform.startswith("win") else max(1.0, base / unit)
    return unit * scale * extra


def _patched(self, *a, **k):
    _orig_init(self, *a, **k)
    if not _BASE:
        _BASE.append(float(self.tk.call("tk", "scaling")))
    self.tk.call("tk", "scaling", _target_scaling(_BASE[0], scale))


tk.Tk.__init__ = _patched

# Man hinh muc tieu = laptop 1366x768 (giong may user). Xvfb mac dinh cua
# `xvfb-run -a` la man hinh khac (lon hon) -> phan mem tinh kich thuoc hop
# thoai theo man hinh THAT do ra lon hon 768 va audit bao "vuot vung lam viec"
# du tren may 768 that no vua. Gia lap dung man hinh muc tieu (chi khi man
# hinh that LON hon - man nho hon thi giu nguyen de van bat loi that).
_orig_sw, _orig_sh = tk.Misc.winfo_screenwidth, tk.Misc.winfo_screenheight
tk.Misc.winfo_screenwidth = lambda self: min(SCREEN_W, _orig_sw(self))
tk.Misc.winfo_screenheight = lambda self: min(SCREEN_H, _orig_sh(self))

from app import config, gui  # noqa: E402

# UIC: ket qua KHONG phu thuoc gio may chay audit. SACHDICH_AUDIT_CLOCK=day
# (mac dinh, 12:00) | night (01:00 = khung Toan luc 00:00-05:30) | real (gio that).
_AUDIT_CLOCK = os.environ.get("SACHDICH_AUDIT_CLOCK", "day").strip().lower()
if _AUDIT_CLOCK in ("day", "night"):
    _clk_t = time.strptime("2026-11-27 " + ("12:00" if _AUDIT_CLOCK == "day" else "01:00"), "%Y-%m-%d %H:%M")
    gui.App._SPEED_CLOCK = staticmethod(lambda: _clk_t)

TASKBAR = 40


def ttk_style_font(style):
    return _ttk_mod.Style().lookup(style, "font") or ""

# Thanh tieu de cua so PHONG TO tren Windows 10: ~23 px o 100%, ~29 px o 125%.
TITLE = 23 if scale < 1.1 else 29
WORK_BOTTOM = SCREEN_H - TASKBAR  # 728
# R2: Windows co khung cua so that (vien + thanh tieu de nam TRONG rooty);
# Xvfb khong co trinh quan ly cua so -> rooty chi la menu, phai tru TITLE.
_HAS_FRAME = sys.platform.startswith("win")


def client_height(app):
    """Chieu cao client lon nhat de day cua so (ca vien duoi) nam trong vung
    lam viec 1366x728 (do that bang winfo, khong uoc luong)."""
    ry = app.winfo_rooty()
    if _HAS_FRAME:
        border = max(0, app.winfo_rootx() - app.winfo_x())
        return WORK_BOTTOM - ry - border
    return WORK_BOTTOM - TITLE - ry
REAL_BOOK = os.path.join(ROOT, "tests", "real", "real_book.pdf")
TEXT_CLASSES = ("TButton", "TLabel", "TCheckbutton", "Button", "Label", "TRadiobutton")
VIS_CLASSES = TEXT_CLASSES + ("TCombobox", "TEntry", "TLabelframe", "Treeview", "Text", "TProgressbar")


def pump(app, sec=0.25):
    end = time.time() + sec
    while time.time() < end:
        app.update_idletasks()
        app.update()
        time.sleep(0.02)


def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)


def wtext(w):
    try:
        v = str(w.cget("text"))
        if v.strip():
            return v
    except tk.TclError:
        pass
    try:
        cls = w.winfo_class()
        if cls == "TCombobox":
            return "[combo] " + w.get() + "  {values: " + " | ".join(map(str, w.cget("values"))) + "}"
        if cls == "Text":
            t = w.get("1.0", "end").strip()
            return "[text] " + t if t else ""
        if cls == "Treeview":
            cols = w.cget("columns")
            return "[table] " + " | ".join(w.heading(c, "text") for c in cols)
    except tk.TclError:
        pass
    return ""


def canvas_ancestor(w, top):
    p = w.master
    while p is not None and p is not top:
        if isinstance(p, tk.Canvas):
            return p
        p = p.master
    return None


def audit(top, name, must_see=()):
    """Do hinh hoc that (winfo_root*/width/height) - khong nhin bang mat."""
    issues, notes = [], []
    tx, ty, tw, th = top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(), top.winfo_height()
    if _HAS_FRAME:
        # R2: Windows - rooty DA gom vien + thanh tieu de (+ menu); vien trai =
        # vien duoi. Cua so phong to: vien 2 ben nam ngoai man (chi cho phep
        # dung bang be day vien) - day = client + vien duoi <= vung lam viec.
        fx = top.winfo_x()
        border = max(0, tx - fx)
        bad_fit = (fx < 0 and tx < 0) or tw > SCREEN_W or tx + tw > SCREEN_W + border \
            or ty + th + border > WORK_BOTTOM
    else:
        bad_fit = tx < 0 or ty < 0 or tx + tw > SCREEN_W or ty + th > WORK_BOTTOM - TITLE + 1
    if bad_fit:
        issues.append(
            f"{name}: cua so ({tx},{ty},{tw}x{th}) vuot vung lam viec {SCREEN_W}x{WORK_BOTTOM}"
            f" (tru thanh tieu de {TITLE}px)"
        )
    for w in walk(top):
        if w is top:
            continue
        try:
            if not w.winfo_viewable():
                continue
            cls = w.winfo_class()
        except tk.TclError:
            continue
        if isinstance(w, tk.Toplevel) or cls not in VIS_CLASSES:
            continue
        x, y = w.winfo_rootx(), w.winfo_rooty()
        x2, y2 = x + w.winfo_width(), y + w.winfo_height()
        label = f"{cls} {wtext(w)[:40]!r}"
        cv = canvas_ancestor(w, top)
        if cv is not None:
            vx, vy = cv.winfo_rootx(), cv.winfo_rooty()
            vx2, vy2 = vx + cv.winfo_width(), vy + cv.winfo_height()
            if x2 > vx2 + 1:
                issues.append(f"{name}: {label} tran mep phai vung cuon ({x2}>{vx2})")
            if (y2 > vy2 + 1 or y < vy - 1) and w in must_see:
                issues.append(f"{name}: {label} PHAI cuon moi thay (y2={y2} > {vy2})")
            elif y2 > vy2 + 1:
                notes.append(f"{name}: {label} nam duoi vung nhin (cuon duoc)")
        else:
            if x2 > tx + tw + 1 or y2 > ty + th + 1:
                issues.append(f"{name}: {label} tran ra ngoai cua so ({x2},{y2} > {tx + tw},{ty + th})")
        if cls in TEXT_CLASSES:
            try:
                txt = str(w.cget("text"))
            except tk.TclError:
                txt = ""
            try:
                wl = int(str(w.cget("wraplength")) or 0)
            except (tk.TclError, ValueError):
                wl = 0
            if txt.strip() and w.winfo_reqwidth() > w.winfo_width() + 2 and wl == 0:
                issues.append(
                    f"{name}: {label} bi cat chu (can {w.winfo_reqwidth()} co {w.winfo_width()})"
                )
            if txt.strip() and w.winfo_reqheight() > w.winfo_height() + 2:
                issues.append(
                    f"{name}: {label} bi cat theo chieu doc (can {w.winfo_reqheight()} co {w.winfo_height()})"
                )
        if cls in TEXT_CLASSES:
            # final2: do CHU THAT bang font.measure (dong dai nhat) so voi be
            # rong widget - bat ca nhan co wraplength nhung chu 1 tu qua dai.
            try:
                txt = str(w.cget("text"))
                fspec = str(w.cget("font") or "")
                if not fspec:
                    from tkinter import ttk as _ttk
                    try:
                        sty = str(w.cget("style") or "") or cls
                    except tk.TclError:
                        sty = cls
                    fspec = _ttk.Style().lookup(sty, "font") or _ttk.Style().lookup(cls, "font") or "TkDefaultFont"
                fnt = tk.font.Font(font=fspec)
                try:
                    wl = int(str(w.cget("wraplength")) or 0)
                except (tk.TclError, ValueError):
                    wl = 0
                pad = 4
                if txt.strip() and wl == 0:
                    longest = max(fnt.measure(ln) for ln in txt.split("\n"))
                    img_w = 0
                    if cls in ("TButton", "TCheckbutton", "TRadiobutton"):
                        img_w = 30  # chi bao loi khi chac chan (padding ttk)
                    if longest > w.winfo_width() - pad + img_w + 2 and w.winfo_reqwidth() > w.winfo_width() + 2:
                        issues.append(f"{name}: {label} chu dai {longest}px > rong {w.winfo_width()}px")
                    # final3: tk.Label co width CO DINH (so ky tu) -> reqwidth luon
                    # = width nen kiem tra tren bo sot; chu dai hon o thi Tk cat 2
                    # dau (vd dong hang doi fr "…nte du service en ligne").
                    elif cls == "Label" and int(str(w.cget("width")) or 0) > 0 \
                            and longest > w.winfo_width() + 1 and w.winfo_ismapped():
                        issues.append(f"{name}: {label} bi cat 2 dau (chu {longest}px > o {w.winfo_width()}px)")
            except (tk.TclError, ValueError):
                pass
        if cls == "TButton":
            # realfix D (realpc fr 125%): "Journal (1 nouv.)" cham vien phai. Do
            # le trai/phai THAT giua chu (font.measure) va mep nut; < 5 px moi ben
            # (sau vien ~2 px) = chu dinh vien. Bo qua nut co anh/bieu tuong.
            try:
                txt = str(w.cget("text"))
                has_img = bool(str(w.cget("image") or "").strip())
                if txt.strip() and not has_img and "\n" not in txt:
                    from tkinter import ttk as _ttk
                    sty = str(w.cget("style") or "") or "TButton"
                    fspec = _ttk.Style().lookup(sty, "font") or _ttk.Style().lookup("TButton", "font") or "TkDefaultFont"
                    tw_ = tk.font.Font(font=fspec).measure(txt)
                    side = (w.winfo_width() - tw_) / 2.0
                    if side < 5:
                        issues.append(f"{name}: {label} chu sat vien nut (le moi ben {side:.1f}px < 5px)")
            except (tk.TclError, ValueError):
                pass
        if cls == "TScrollbar":
            # realfix D (realpc 1920x1080 @125%): vung "1. Sach can dich" hien
            # thanh cuon khi noi dung VUA (0-1 file). Thanh cuon dang hien ma
            # get() = (0, 1) -> khong co gi de cuon -> loi.
            try:
                lo, hi = (float(v) for v in w.get()[:2])
                if lo <= 0.0001 and hi >= 0.9999 and w.winfo_ismapped():
                    issues.append(f"{name}: {label} thanh cuon hien du noi dung da vua (khong can cuon)")
            except (tk.TclError, ValueError, TypeError):
                pass
        if cls == "Text":
            # final2: o van ban khong xuong dong ma chu dai hon o -> bi cat 2 dau.
            try:
                if str(w.cget("wrap")) == "none" and tuple(round(v, 3) for v in w.xview()) != (0.0, 1.0):
                    issues.append(f"{name}: {label} chu tran ngang (wrap=none, xview={w.xview()})")
            except tk.TclError:
                pass
        if cls == "TCombobox":
            cur = w.get()
            # Chieu rong combo theo ky tu ~ font trung binh; do pixel that:
            f = tk.font.nametofont("TkTextFont") if hasattr(tk, "font") else None
            try:
                need = f.measure(cur) + 30 if f is not None else 0
            except Exception:
                need = 0
            if cur and need and need > w.winfo_width() + 2:
                issues.append(f"{name}: combo {cur!r} bi cat (can ~{need} co {w.winfo_width()})")
    return issues, notes


def grab(top, path):
    top.update_idletasks()
    x, y = top.winfo_rootx(), top.winfo_rooty()
    y0 = 0 if isinstance(top, tk.Tk) else y  # cua so chinh: chup ca thanh menu
    img = ImageGrab.grab(bbox=(x, y0, x + top.winfo_width(), y + top.winfo_height()))
    img.save(path)
    return path


def inventory(top):
    rows = []
    for w in walk(top):
        try:
            if not w.winfo_viewable() and not isinstance(w, tk.Toplevel):
                continue
        except tk.TclError:
            continue
        t = wtext(w)
        if t:
            rows.append([w.winfo_class(), t])
    return rows


def menu_inventory(app):
    rows = []
    mb = app.nametowidget(app.cget("menu")) if app.cget("menu") else None
    if mb is None:
        return rows

    def _m(menu, prefix):
        try:
            last = menu.index("end")
        except tk.TclError:
            return
        if last is None:
            return
        for i in range(last + 1):
            typ = menu.type(i)
            if typ in ("separator", "tearoff"):
                continue
            lbl = menu.entrycget(i, "label")
            rows.append(["Menu", prefix + lbl])
            if typ == "cascade":
                sub = menu.nametowidget(menu.entrycget(i, "menu"))
                _m(sub, prefix + lbl + " › ")

    _m(mb, "")
    return rows


import tkinter.font  # noqa: E402,F401

SAMPLE_PAGES = [
    {"page_no": 0, "ocr_conf": 55, "orig": "Heart failure is common in older adults.",
     "trans": "", "translate_error": True,
     "warnings": ["Độ tin cậy trung bình thấp (55%) - nên hiệu chỉnh tay"]},
    {"page_no": 1, "ocr_conf": 93, "orig": "Blood pressure should be checked.",
     "trans": "Cần kiểm tra huyết áp.", "warnings": []},
    {"page_no": 2, "ocr_conf": 91, "orig": "Dose: 5 mg twice daily.",
     "trans": "Liều: 5 mg hai lần mỗi ngày.", "warnings": []},
]

# Ban dich VIET SAN cho trang 1 real_book.pdf (khong goi dich vu trong ui_audit);
# chi dung de chup man hinh - KHONG phai so do chat luong dich.
FIXTURE_TRANS_P1 = (
    "Tạp chí Tim mạch - Tập 12\nTrang 1\nSuy tim: Tổng quan lâm sàng\n"
    "Suy tim ảnh hưởng đến hơn 64 triệu người trên toàn thế giới. Tâm thất trái "
    "không bơm đủ máu để đáp ứng nhu cầu chuyển hóa. Bệnh nhân có biểu hiện khó thở, "
    "mệt mỏi và phù ngoại biên."
)

results = {"scale": scale, "screens": {}, "issues": [], "notes": []}
inv = {}

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))
from fake_model_store import FakeModelStore  # noqa: E402  (N5: backend gia, KHONG mang)


class RealCatalogStore(FakeModelStore):
    """Coordinator (realfix D): man 09/09b chup voi DANH MUC THAT cua
    app/model_store.list_pairs() (13 goi: VinAI en<->vi, Argos, M2M100, OPUS...)
    - chi gia TRUONG TRANG THAI (status) va duong tai (khong mang)."""

    FAKE_STATUS = {"argos_vi_en": "installed", "opus_ja_en": "corrupt"}

    def __init__(self):
        super().__init__()
        from app import model_store as _real_ms

        self.pairs = {}
        for p in _real_ms.list_pairs():
            self.pairs[p["id"]] = {k: p.get(k) for k in ("src", "dst", "kind", "size_bytes", "name", "licence")}
            self.pairs[p["id"]]["status"] = self.FAKE_STATUS.get(p["id"], "missing")

    def ensure_model_for(self, src, dst):
        self.calls.append(("ensure", src, dst))
        opt = ["m2m100"] if f"{src}_{dst}" in ("en_vi", "vi_en", "fr_vi", "vi_fr", "ja_vi", "ko_vi") \
            and self.pairs.get("m2m100", {}).get("status") != "installed" else []
        return {"ready": True, "route": [(src, dst)], "missing": [], "download_bytes": 0, "optional": opt,
                "index_pairs": [], "src": src, "dst": dst}

for lang in langs:
    _fk = FakeModelStore()
    gui.App._MS_OVERRIDE = _fk
    with open(os.path.join(tmphome, "SachDichPro", "settings.json"), "w", encoding="utf-8") as f:
        # ONL (user 2026-11-26 14:12): cac man N3 ("Dịch offline ngay"/"Chờ Google") can
        # che do (2) TUONG MINH; nut "Chế độ: …" (luon hien) duoc do o MOI man chinh
        # voi nhan dai nhat (che do 2). Man che do mac dinh (1) chup rieng (02j/09c/09d).
        json.dump({"ui_lang": lang, "translate_mode": "online_ask_offline"}, f)
    with mock.patch.object(gui, "open_verification_in_browser", return_value=True):
        app = gui.App()
        app.geometry("1366x600+0+0")
        pump(app, 0.4)
        # Menu bar Tk/X11 nam TREN vung client (rooty = chieu cao menu). Tren
        # Windows menu cung chiem cho trong cua so -> client = 728 - tieu de
        # - menu. Menu X11 cao hon menu Windows (32 vs ~20 px) -> do khat hon.
        menu_h = app.winfo_rooty()
        client_h = client_height(app)
        app.geometry(f"1366x{client_h}+0+0")
        pump(app, 0.4)
        results.setdefault("client", {})[lang] = [1366, client_h, menu_h]
        tag = f"{lang}_x{scale:g}"

        def shot(name, top=None, must=()):
            top = top or app
            pump(app, 0.3)
            p = grab(top, os.path.join(out, "png", f"{name}_{tag}.png"))
            iss, nts = audit(top, f"{name}[{tag}]", must)
            if top is app:
                # coordinator 23:01: cua so chinh KHONG hien ma ky thuat
                # (HTTP 429 / E-NET-05) - ma chi o nhat ky / hop Chi tiet loi.
                for _w in walk(app):
                    if not isinstance(_w, tk.Toplevel) and _w.winfo_toplevel() is app and _w.winfo_ismapped():
                        _tx = wtext(_w) or ""
                        if re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|\b429\b", _tx) and _w.winfo_class() != "Text":
                            iss.append(f"{name}[{tag}]: {_w.winfo_class()} hien ma ky thuat: {_tx[:80]!r}")
                if re.search(r"HTTP \d{3}|E-[A-Z]+-\d+|\b429\b", app.status_var.get()):
                    iss.append(f"{name}[{tag}]: thanh trang thai hien ma ky thuat: {app.status_var.get()[:80]!r}")
                # UIC (coordinator): dong trang thai KHONG BAO GIO >2 dong (moi trang thai, ngay/dem)
                _sl = app._status_label
                if _sl.winfo_ismapped():
                    try:
                        _sf = str(_sl.cget("font") or "") or ttk_style_font("Status.TLabel")
                        _ls = tkfont.Font(font=_sf or "TkDefaultFont").metrics("linespace")
                    except tk.TclError:
                        _ls = tkfont.nametofont("TkDefaultFont").metrics("linespace")
                    _nl = round(_sl.winfo_height() / max(1, _ls))
                    results.setdefault("status_lines", {})[f"{name}_{tag}"] = _nl
                    if _nl > 2:
                        iss.append(f"{name}[{tag}]: dong trang thai {_nl} dong (>2): {(str(_sl.cget('text')) or app.status_var.get())[:110]!r}")
            results["issues"].extend(iss)
            results["notes"].extend(nts)
            results["screens"][f"{name}_{tag}"] = {
                "png": os.path.relpath(p, out),
                "size": [top.winfo_width(), top.winfo_height()],
                "pos": [top.winfo_rootx(), top.winfo_rooty()],
                "issues": len(iss),
            }
            inv.setdefault(name, {})[lang] = inventory(top)
            return p

        def badge_issue(name):
            # FIXE (user 22:27): nut "Chế độ: …" LUON bam duoc (dang chay / tam dung / cho Google)
            if str(app._mode_badge.cget("state")) != "normal" or not app._mode_badge.winfo_ismapped():
                results["issues"].append(f"{name}[{tag}]: nut Chế độ bi khoa/an ({app._mode_badge.cget('state')})")

        def pause_card_must(name):
            # FIXE (user 22:44): the tam dung = 3 radio (danh dau che do dang dung) + Tiep tuc dich
            _mode = gui.config.translate_mode_of(app.settings)
            if not app._pause_card.winfo_ismapped():
                results["issues"].append(f"{name}[{tag}]: the tam dung (3 lua chon che do) khong hien")
            _sel = [m for m, r in app._pause_radios.items() if r.instate(["selected"])]
            if _sel != [_mode]:
                results["issues"].append(f"{name}[{tag}]: radio dang chon {_sel} != che do {_mode}")
            if app.t("pause_mode_hint") in app.status_var.get():
                results["issues"].append(f"{name}[{tag}]: thanh trang thai lap cau goi y khi the dang hien")
            # UIC: the hien -> nut Tiep tuc hang tren AN, khung giu cho cung kich thuoc (khong lap, khong xo lech)
            if app.btn_resume.winfo_ismapped() or not app._resume_slot.winfo_ismapped():
                results["issues"].append(f"{name}[{tag}]: nut Tiep tuc hang tren van hien / khong giu cho khi the hien")
            elif abs(app._resume_slot.winfo_width() - app.btn_resume.winfo_reqwidth()) > 2:
                results["issues"].append(f"{name}[{tag}]: khung giu cho {app._resume_slot.winfo_width()} px"
                                         f" != nut {app.btn_resume.winfo_reqwidth()} px")
            return list(app._pause_radios.values()) + [app.btn_pause_card_resume, app._pause_card_msg, app._mode_badge]

        # ---- cua so chinh: rong
        app.nb.select(0)
        must_main = [app.btn_start, app.btn_stop, app.btn_open_google, app.google_mode_combo,
                     app.btn_open_result, app.btn_open_outdir, app._speed_badge]  # P5: nut "Tốc độ:"
        if hasattr(app, "range_combo"):  # RANGE: o "Trang:" luon thay du tren cua so chinh
            must_main = must_main + [app._range_lbl, app.range_combo]
        shot("01-main-empty", must=must_main)
        inv.setdefault("00-menu", {})[lang] = menu_inventory(app)
        # ---- SAVE: the Ket qua sau khi dich xong (ban dich da luu + tu mo):
        # tieu de co dong "Luu … · Xong: …" + "Doi…", nut Mo file / Mo thu muc /
        # Xuat them (co "Luu ban sao…") phai thay du, khong cat chu.
        _save_must = [app._save_summary, app.btn_save_change, app.btn_open_result,
                      app.btn_open_outdir, app.btn_export_more]
        if app.t("btn_save_copy") not in [app.export_menu.entrycget(i, "label")
                                          for i in range(app.export_menu.index("end") + 1)
                                          if app.export_menu.type(i) == "command"]:
            results["issues"].append(f"01b-main-result[{tag}]: menu Xuat them thieu 'Luu ban sao'")
        app.set_status(app.t("result_saved_opened", name="Harrison_Noi_khoa_chuong_12-vi.pdf"))
        shot("01b-main-result", must=must_main + _save_must)
        # dong tom tat theo 3 cach luu (thu muc co dinh dai nhat co dau tieng Viet)
        _sv = dict(app.settings)
        for _m, _oa in (("fixed", "folder"), ("ask", "none")):
            app.settings["save_location"] = _m
            app.settings["open_after"] = _oa
            app.settings["output_dir"] = "D:\\Tài liệu\\Sách y khoa đã dịch\\Nội khoa Harrison 2026"
            app._refresh_save_summary()
            shot(f"01c-main-save-{_m}", must=_save_must)
        app.settings.clear()
        app.settings.update(_sv)
        app._refresh_save_summary()
        app.set_status(app.t("status_ready") if "status_ready" in gui.i18n.STRINGS.get(lang, {}) else "")
        # ---- co sach + dang dich (tien do that qua _poll_queue) + Google can xac minh
        if os.path.exists(REAL_BOOK):
            app.add_paths([REAL_BOOK])
        # ---- RANGE (co sach -> hang nut the 1 hien o Trang): o "Trang:" voi khoang dai + dong trang thai "Xong khoang da chon"
        # dai nhat (sach 1200 trang) -> khong cat chu, dong trang thai toi da 2 dong.
        if hasattr(app, "range_combo"):
            _rbak = app.range_combo.get()
            app.range_combo.set("120-130, 200")
            app.set_status(app.t("range_done_status", r="120–130, 200",
                                 rest="1–119, 131–199, 201–1200"))
            pump(app, 0.2)
            if not (app.range_combo.winfo_viewable() and app._range_lbl.winfo_viewable()):
                results["issues"].append(f"01d-main-range[{tag}]: o Trang khong hien khi da co sach")
            shot("01d-main-range", must=must_main)
            results.setdefault("screens_extra", {})[f"01d-main-range_{tag}"] = results["screens"].pop(
                f"01d-main-range_{tag}", None)
            _sl = app._status_label
            _ls = tkfont.Font(font=_sl.cget("font") or "TkDefaultFont").metrics("linespace")
            _nl = round(_sl.winfo_height() / max(1, _ls))
            results.setdefault("states", {})[f"range_{tag}"] = {"status_lines": _nl,
                                                                "box": app.range_combo.get()}
            if _nl > 2:
                results["issues"].append(f"01d-main-range[{tag}]: dong trang thai {_nl} dong (>2)")
            app.range_combo.set(_rbak)
            app.set_status("")
        # final2: dot DANG CHAY that: luong song + khoa dieu khien + chuoi su
        # kien GIONG _run_job (file_status / file_progress / progress) ->
        # dong hang doi phai hien "Dang dich" + thanh rieng, nut chinh xam.
        _job_ev = threading.Event()
        app.job_thread = threading.Thread(target=_job_ev.wait, daemon=True)
        app.job_thread.start()
        app._set_running_locked(True)
        app._refresh_start_button()
        # real_book.pdf 2 trang, trang 1 xong, dang dich trang 2: dong trang
        # thai, bo dem tung file va thanh tong deu khop nhau (1/2).
        app._eta_state = (time.monotonic() - 90, 0, 2)
        # final3: chuoi su kien + du lieu trang DUNG nhu _run_job: trang 1 di qua
        # _process_pdf_page THAT (doc lop chu PDF, quyet dinh OCR, dung dict
        # trang, them vao app.pages); chi buoc goi dich vu duoc thay bang ban
        # dich viet san (khong co mang trong may do) - xem FIXTURE_TRANS_P1.
        app.job_queue.put(("file_progress", (REAL_BOOK, 0, 2, "translating")))
        _opts = app._current_options()

        def _fake_translate(page, opts):
            page["trans"] = FIXTURE_TRANS_P1

        with mock.patch.object(app, "_translate_page_data", _fake_translate):
            app._process_pdf_page(REAL_BOOK, 0, _opts, 2)
        app.job_queue.put(("progress", (1, 2, "translating", "real_book.pdf • 1/2", "Google")))
        app.job_queue.put(("file_progress", (REAL_BOOK, 1, 2, "translating")))
        app.job_queue.put(("page", None))
        app.job_queue.put(("file_progress", (REAL_BOOK, 1, 2, "translating")))
        app._poll_queue()
        _tree_rows = app.page_tree.get_children()
        _orig_now = app.orig_text.get("1.0", "end").strip()
        if len([r for r in _tree_rows if r != "live"]) != 1 or "live" not in _tree_rows:
            results["issues"].append(f"02-main-running[{tag}]: bang trang {list(_tree_rows)} (can 1 trang xong + dong dang do)")
        if _orig_now == app.t("hint_orig") or "Heart" not in _orig_now:
            results["issues"].append(f"02-main-running[{tag}]: Ban goc khong hien trang 1: {_orig_now[:60]!r}")
        app._google_status_apply("verify")
        app._apply_update_state({"status": "available", "tag": "v1.6.8"})
        # Truong hop xau nhat (N4: online chi con Google): CUNG LUC Google can xac minh
        # + mat ket noi Google (dong bao cam dai nhat tren thanh trang thai) -
        # moi nut van phai thay khong can cuon va dong bao khong bi cat chu.
        from app.warn_i18n import wmsg as _wmsg0
        app._show_provider_notice("google", _wmsg0("google_outage_wait", s=48, n=3), None)
        # export buttons PHAI thay khong can cuon (E6)
        ex_btns = [w for w in walk(app._export_card) if w.winfo_class() in ("TButton", "TMenubutton")]
        badge_issue("02-main-running")
        shot("02-main-running", must=must_main + ex_btns)
        results.setdefault("states", {})[f"running_{tag}"] = {
            "start": str(app.btn_start.cget("state")), "pause": str(app.btn_pause.cget("state")),
            "resume": str(app.btn_resume.cget("state")), "stop": str(app.btn_stop.cget("state")),
            "google": str(app.btn_open_google.cget("state")), "row": app.queue_row_text(REAL_BOOK),
        }
        app._apply_update_state({"status": "up-to-date"})
        app._google_status_apply("open")
        app._provider_notice = None
        app._status_label.configure(textvariable=app.status_var, foreground="", font="")
        # ---- final2: Google mat ket noi (OutageBackoff) + app tu mo lai cua so
        from app.warn_i18n import wmsg as _wmsg
        app.job_queue.put(("provider_notice", ("google", _wmsg("google_outage_wait", s=8, n=2), None)))
        app._poll_queue()
        shot("02c-main-outage", must=must_main + ex_btns)
        app.job_queue.put(("provider_notice", ("google", _wmsg("google_outage_recovered"), None)))
        app._poll_queue()
        app.translator.browser_reopened_notice = "x"
        app._check_mid_job_verification()
        shot("02d-main-reopened", must=must_main + ex_btns)
        # ---- N3: Google khong dung duoc giua chung -> the bao 2 lua chon (su kien
        # THAT qua job_queue nhu translator goi on_offline_decision trong luong dich)
        # Dung thu tu backend that (app/online_policy.py gate): on_online_status
        # "waiting" roi on_offline_decision(reason, retry_at) - reason = nhom.
        _ra = time.time() + 25 * 60
        app.translator.on_online_status({"state": "waiting", "reason": "blocked", "retry_at": _ra})
        app.translator.on_offline_decision("blocked", _ra)
        app._poll_queue()
        pump(app, 0.2)
        if not app._offline_card.winfo_ismapped():
            results["issues"].append(f"02f-main-n3-ask[{tag}]: the bao N3 khong hien")
        _lv = app.page_tree.item("live", "values")[2] if app.page_tree.exists("live") else ""
        if _lv != app.t("status_file_wait_online"):
            results["issues"].append(f"02f-main-n3-ask[{tag}]: dong trang dang do = {_lv!r} (can 'cho Google')")
        shot("02f-main-n3-ask", must=must_main + ex_btns + [app.btn_offline_now, app.btn_wait_online,
                                                           app.chk_n3_remember])
        results.setdefault("states", {})[f"n3_{tag}"] = {"row": app.queue_row_text(REAL_BOOK),
                                                        "status": app.status_var.get()}
        app.btn_wait_online.invoke()
        pump(app, 0.2)
        badge_issue("02g-main-n3-waiting")
        shot("02g-main-n3-waiting", must=must_main + ex_btns + [app._mode_badge])
        # ---- N5: bam "Dich offline ngay" khi CHUA co bo dich en->vi -> de nghi tai
        _src_prev = app.src_combo.get()
        app.src_combo.set(next(v for v in app.src_combo.cget("values") if v.startswith("en ")))
        app._choose_offline_now(remember=False)
        pump(app, 0.2)
        if not app.btn_n3_download.winfo_ismapped():
            results["issues"].append(f"02h-main-n3-download[{tag}]: khong hien nut tai bo dich offline")
        shot("02h-main-n3-download", must=must_main + ex_btns + [app.btn_n3_download, app.btn_wait_online])
        _fk.mode = "hold"
        _fk.release.clear()
        app.btn_n3_download.invoke()
        _end = time.time() + 5
        while time.time() < _end and int(float(app._n3_dl_bar.cget("value"))) != 42:
            pump(app, 0.05)
        shot("02i-main-n3-downloading", must=must_main + ex_btns + [app._n3_dl_bar, app.btn_wait_online])
        app._choose_wait_online()
        _fk.release.set()
        _end = time.time() + 5
        while time.time() < _end and app._ms_dl:
            pump(app, 0.05)
        _fk.mode = "ok"
        _fk.pairs["en_vi"]["status"] = "missing"
        app.src_combo.set(_src_prev)
        app.translator.on_online_back()
        app._poll_queue()
        # ---- final2: Tam dung (nut that _pause_job)
        app._pause_job()
        pump(app, 0.2)
        _tree_rows = app.page_tree.get_children()
        _live_state = app.page_tree.item("live", "values")[2] if "live" in _tree_rows else ""
        if len([r for r in _tree_rows if r != "live"]) != 1 or _live_state != app.t("status_file_paused"):
            results["issues"].append(f"02b-main-paused[{tag}]: bang trang {list(_tree_rows)} dong dang do={_live_state!r}")
        if app.orig_text.get("1.0", "end").strip() == app.t("hint_orig"):
            results["issues"].append(f"02b-main-paused[{tag}]: Ban goc van la chu 'chua co noi dung'")
        badge_issue("02b-main-paused")
        shot("02b-main-paused", must=must_main + ex_btns + pause_card_must("02b-main-paused"))
        # final3: giu dung file paused_job.json ma _pause_job THAT vua ghi -> mo
        # lai phan mem o cuoi vong (man 02e) de kiem tra khoi phuc bang/xem truoc.
        with open(app._resume_state_path(), encoding="utf-8") as _fh:
            _saved_pause = _fh.read()
        results.setdefault("states", {})[f"paused_{tag}"] = {
            "start": str(app.btn_start.cget("state")), "pause": str(app.btn_pause.cget("state")),
            "resume": str(app.btn_resume.cget("state")), "stop": str(app.btn_stop.cget("state")),
            "google": str(app.btn_open_google.cget("state")), "row": app.queue_row_text(REAL_BOOK),
            "status": app.status_var.get(),
        }
        app._user_pause.clear()
        app._hide_pause_card()  # FIXE: dot gia ket thuc - su kien "done" that cung an the tam dung
        _job_ev.set()
        app.job_thread.join(2)
        app.job_thread = None
        app._clear_resume_state()
        app._set_running_locked(False)
        app._refresh_start_button()
        app._provider_notice = None
        app._status_label.configure(textvariable=app.status_var, foreground="", font="")
        app.set_status(app.t("status_ready") if "status_ready" in gui.i18n.STRINGS.get(lang, {}) else "")
        # ---- G3a: che do "Chỉ dịch online" - the N3 chi co "Chờ Google" (khong
        # "Dịch offline ngay", khong "Nhớ lựa chọn", khong tai bo dich) + nhan che do.
        app._hide_offline_card()
        app.settings["online_only"] = True
        app._refresh_mode_badge()
        app._n3_reset_card()
        app.translator.on_online_status({"state": "waiting", "reason": "blocked", "retry_at": _ra})
        app._poll_queue()
        pump(app, 0.2)
        _oo_bad = [n for n in ("btn_offline_now", "chk_n3_remember", "btn_n3_download", "_n3_dl_bar")
                   if getattr(app, n).winfo_ismapped()]
        if not app._offline_card.winfo_ismapped() or not app.btn_wait_online.winfo_ismapped() or _oo_bad:
            results["issues"].append(f"02j-main-n3-online-only[{tag}]: the N3 sai {_oo_bad}")
        shot("02j-main-n3-online-only", must=must_main + ex_btns + [app.btn_wait_online, app._offline_msg,
                                                                   app._mode_badge])
        # man hinh BO SUNG (G3a): tach khoi "screens" de so man chuan (75) cua
        # test_fix45_ui khong doi; loi bi cat chu van vao "issues" binh thuong.
        results.setdefault("screens_extra", {})[f"02j-main-n3-online-only_{tag}"] = results["screens"].pop(
            f"02j-main-n3-online-only_{tag}", None)
        results.setdefault("states", {})[f"n3_oo_{tag}"] = {"msg": app._offline_msg.cget("text"),
                                                           "badge": app._mode_badge.cget("text"),
                                                           "status": app.status_var.get()}
        app._hide_offline_card()
        app.settings["online_only"] = False
        app._refresh_mode_badge()
        app._n3_reset_card()
        app._waiting_online = None
        # ---- P5: thanh trang thai voi chu toc do DAI nhat (roi may) va "đến 05:30"
        class _AwayApi:
            def idle_seconds(self):
                return 900.0

            def set_priority(self, cls):
                return True

        _g = app._speed()
        _api_bak = _g.api
        _g.api = _AwayApi()
        app.nb.select(0)
        app._speed_tick(force=True)
        shot("02p-main-speed-away", must=must_main + [app._mode_badge])
        results.setdefault("screens_extra", {})[f"02p-main-speed-away_{tag}"] = results["screens"].pop(
            f"02p-main-speed-away_{tag}", None)
        results.setdefault("states", {})[f"speed_away_{tag}"] = app._speed_badge.cget("text")
        _g.api = _api_bak
        _clk_bak = gui.App._SPEED_CLOCK
        gui.App._SPEED_CLOCK = staticmethod(lambda: time.strptime("2026-11-27 01:00", "%Y-%m-%d %H:%M"))
        _g.clock = gui.App._SPEED_CLOCK
        app._speed_tick(force=True)
        shot("02q-main-speed-night", must=must_main + [app._mode_badge])
        results.setdefault("screens_extra", {})[f"02q-main-speed-night_{tag}"] = results["screens"].pop(
            f"02q-main-speed-night_{tag}", None)
        results.setdefault("states", {})[f"speed_night_{tag}"] = app._speed_badge.cget("text")
        gui.App._SPEED_CLOCK = _clk_bak
        _g.clock = _clk_bak
        app._speed_tick(force=True)
        # ---- (D) tu dich tiep sau khoi dong lai: the dem nguoc (cung cho the tam dung)
        if hasattr(app, "_ar_show_card"):
            app.nb.select(0)
            app._ar_left = 57
            app._ar_show_card()
            app._ar_render()
            shot("02r-main-ar-countdown", must=must_main + [app.btn_ar_now, app.btn_ar_cancel, app._ar_card_msg])
            results.setdefault("screens_extra", {})[f"02r-main-ar-countdown_{tag}"] = results["screens"].pop(
                f"02r-main-ar-countdown_{tag}", None)
            app._ar_hide_card()
            app._ar_title(None)
            app.set_status("")
        # ---- FIXJ-P (AUDIT_FIXHI m-5): the cho bo dich offline (che do (3) thieu bo;
        # mac dinh "Tu nhan dien" -> the hien cap THAT en→vi) + dong Tra nghia (thieu
        # bo -> nut Tai bo; loi khac -> cau dai nhat). Man BO SUNG.
        # FIXM: the cho bo CHI khi DANG o che do (3) -> dat (3) tam thoi, tra lai sau.
        if hasattr(app, "_packwait_check"):
            app.nb.select(0)
            _pg_bak2 = app.pages
            _mode_bak2 = config.translate_mode_of(app.settings)
            config.apply_translate_mode(app.settings, "offline_only")
            app.src_combo.set(app.t("auto_detect"))
            app.pages = [{"page_no": i, "file": "sach_y_khoa.pdf", "source": "/x/sach_y_khoa.pdf",
                          "page_in_file": i, "orig": "The patient should take the tablets twice daily.",
                          "trans": "", "translate_error": True, "offline_missing": True,
                          "offline_only_mode": True, "lang": "en", "warnings": [], "ocr_conf": None}
                         for i in range(3)]
            try:
                app._packwait_check()
                shot("02s-main-packwait", must=must_main + [app._packwait_msg, app.btn_packwait_get])
                if "auto→" in app._packwait_msg.cget("text"):
                    results["issues"].append(f"02s-main-packwait[{tag}]: the hien 'auto→' (cap khong ton tai)")
                results.setdefault("screens_extra", {})[f"02s-main-packwait_{tag}"] = results["screens"].pop(
                    f"02s-main-packwait_{tag}", None)
            finally:
                app._hide_packwait_card()
                app.set_status("")
            # FIXJ-P2 (RS2): MO LAI app sau dot (3) thieu bo -> the cho bo SUY RA lai tu trang da luu
            if hasattr(app, "_packwait_restore"):
                _fb, _sb = list(app.files), dict(app.file_statuses)
                app.files[:] = ["/x/sach_y_khoa.pdf"]
                app.file_statuses["/x/sach_y_khoa.pdf"] = gui.FILE_STATUS_PAUSED
                try:
                    app._show_pause_card()
                    pump(app, 0.2)
                    if not app._packwait_restore({"done": 3, "total": 3}):
                        results["issues"].append(f"02t-main-packwait-reopen[{tag}]: the cho bo KHONG suy ra lai")
                    shot("02t-main-packwait-reopen", must=must_main + [app._packwait_msg, app.btn_packwait_get])
                    if app._pause_card.winfo_ismapped():
                        results["issues"].append(f"02t-main-packwait-reopen[{tag}]: the tam dung van hien (chong 2 the)")
                    if app.status_var.get() != app.t("status_wait_offline_pack",
                                                     what=app._packwait_what(app._ms_missing_for_job()), n=3):
                        results["issues"].append(f"02t-main-packwait-reopen[{tag}]: trang thai khong noi cho bo:"
                                                 f" {app.status_var.get()[:90]!r}")
                    results.setdefault("screens_extra", {})[f"02t-main-packwait-reopen_{tag}"] = \
                        results["screens"].pop(f"02t-main-packwait-reopen_{tag}", None)
                finally:
                    app._hide_packwait_card()
                    app._hide_pause_card()
                    app.files[:] = _fb
                    app.file_statuses.clear()
                    app.file_statuses.update(_sb)
                    app.set_status("")
            # Tra nghia (tab Doc sach) - che do (3), may thieu bo / loi bo offline
            from app.offline_mt import OfflineUnavailableError as _OUE

            def _raise_missing(*_a, **_k):
                _e = _OUE("missing pack")
                _e.offline_missing = True
                raise _e

            def _raise_other(*_a, **_k):
                raise RuntimeError("E-OFF-03: offline engine failed")

            app.nb.select(2)
            for _nm, _fn in (("04b-reader-lookup-nopack", _raise_missing), ("04c-reader-lookup-failed", _raise_other)):
                app.lookup_entry.delete(0, "end")
                app.lookup_entry.insert(0, "hepatosplenomegaly")
                with mock.patch.object(app.translator, "translate_word", _fn):
                    app._lookup_word()
                _must = [app.lookup_result] + ([app.lookup_get_offline_btn] if _fn is _raise_missing else [])
                shot(_nm, must=_must)
                results.setdefault("screens_extra", {})[f"{_nm}_{tag}"] = results["screens"].pop(
                    f"{_nm}_{tag}", None)
            app.lookup_entry.delete(0, "end")
            app.lookup_result.config(text="")
            try:
                app.lookup_get_offline_btn.pack_forget()
                app._lookup_row.pack_forget()
            except tk.TclError:
                pass
            app.pages = _pg_bak2
            config.apply_translate_mode(app.settings, _mode_bak2)
            app.src_combo.set(app.t("auto_detect"))
        # ---- cac tab con lai
        for idx, nm in ((1, "03-tab-review"), (2, "04-tab-reader"), (3, "05-tab-quick"), (4, "06-tab-vocab")):
            app.nb.select(idx)
            shot(nm)
        # ---- T5: tab Hieu chinh OCR co chu vang + thanh soat nhanh (F3 / Shift+F3 / F4).
        # Man BO SUNG (screens_extra) -> so man chuan cua test_fix45_ui khong doi.
        _pg_bak = app.pages
        app.pages = [
            {"page_no": 0, "file": "real_book.pdf", "source": "", "trans": "x", "low_words": ["phổi", "ran", "thùy"],
             "orig": "Bệnh nhân nam 58 tuổi, sốt cao 39,5 °C, ho đờm vàng. Nghe phổi có ran nổ ở đáy phổi phải; "
                     "X-quang: đám mờ thùy dưới phải. Liều amoxicillin 1 g × 3 lần/ngày."},
            {"page_no": 1, "file": "real_book.pdf", "source": "", "orig": "Không có chữ vàng.", "trans": "x",
             "low_words": []},
        ]
        app.review_page.set("")
        app._refresh_tree()
        app.nb.select(1)
        pump(app, 0.2)
        app._rv_goto(1)
        app._rv_mark_current()
        shot("03b-review-nav", must=[app.btn_rv_prev, app.btn_rv_next, app.btn_rv_ok, app.rv_count_label,
                                       app.low_list])
        if app.rv_count_label.cget("text") != app.t("rv_left", n=3):
            results["issues"].append(f"03b-review-nav[{tag}]: nhan dem = {app.rv_count_label.cget('text')!r}")
        results.setdefault("screens_extra", {})[f"03b-review-nav_{tag}"] = results["screens"].pop(
            f"03b-review-nav_{tag}", None)
        app.pages = _pg_bak
        app.review_page.set("")
        app._rv_cur = None
        app._refresh_tree()
        # ---- Cai dat: dau + cuoi
        app.nb.select(5)
        shot("07-settings-top", must=[app.btn_save_settings])
        # SAVE: Cai dat > "Luu & mo ket qua" (mo bang nut "Doi…" cua the Ket qua)
        app.nb.select(0)
        pump(app, 0.1)
        app._goto_save_settings()
        pump(app, 0.2)
        shot("07s-settings-save", must=list(app.save_loc_radios) + [
            app.outdir_entry, app.open_after_combo, app.open_with_combo, app.btn_save_settings])
        # T5: Cai dat > "Khi dang dich & khi dich xong" (giu may thuc + 3 kenh bao + Thu)
        _af = getattr(app, "_attn_frame", None)
        if _af is not None:
            pump(app, 0.1)
            _bdy = _af.master
            _y = _af.winfo_rooty() - _bdy.winfo_rooty() - 40
            app._settings_canvas.yview_moveto(max(0.0, _y / max(1, _bdy.winfo_height())))
            shot("07t-settings-attention", must=[app.chk_keep_awake, app.btn_notify_test] + app._notify_checks
                 + ([app.chk_auto_resume_reboot] if hasattr(app, "chk_auto_resume_reboot") else []))
            results.setdefault("screens_extra", {})[f"07t-settings-attention_{tag}"] = results["screens"].pop(
                f"07t-settings-attention_{tag}", None)
        # P5: Cai dat > toc do (Tu dong / Nhuong may / Toan luc + khung gio + roi may)
        _sc = getattr(app, "speed_mode_combo", None)
        if _sc is not None:
            pump(app, 0.1)
            _bdy = app._attn_frame.master
            _y = _sc.winfo_rooty() - _bdy.winfo_rooty() - 60
            app._settings_canvas.yview_moveto(max(0.0, _y / max(1, _bdy.winfo_height())))
            shot("07p-settings-speed", must=[_sc, app.chk_full_window, app.full_from_entry, app.full_to_entry,
                                             app.chk_full_idle])
            results.setdefault("screens_extra", {})[f"07p-settings-speed_{tag}"] = results["screens"].pop(
                f"07p-settings-speed_{tag}", None)
        app._settings_canvas.yview_moveto(0.0)
        # OCRV: Cai dat > OCR "Che do doc" (Chuan / Ky nhat) + 2 dong mo hinh OCR
        # phai thay tron (khong cat) - cuon toi dau muc.
        _of = getattr(app, "_ocrm_frame", None)
        if _of is not None:
            pump(app, 0.1)
            _bdy = app._ms_frame.master  # than muc Cai dat (cuon), nhu man 09
            _y = _of.winfo_rooty() - _bdy.winfo_rooty() - 40
            app._settings_canvas.yview_moveto(max(0.0, _y / max(1, _bdy.winfo_height())))
            _om = [w for r in app._ocrm_radios for w in r if hasattr(w, "winfo_manager") and w.winfo_manager()]
            _om += [app._ocrm_hint] + [w for r in app._ocrm_rows.values() for w in (r["status"], r["btn"])
                                       if w.winfo_manager()]
            shot("07c-settings-ocr-mode", must=_om)
        app._settings_canvas.yview_moveto(1.0)
        shot("08-settings-bottom", must=[app.btn_save_settings])
        # ---- N5: Cai dat > Dich offline: chua tai / dang tai 42% / da tai / hong
        # (danh muc THAT 13 goi; chi trang thai la gia - xem RealCatalogStore)
        _fk_n3 = _fk
        _fk = RealCatalogStore()
        gui.App._MS_OVERRIDE = _fk
        app._build_offline_models(app._ms_frame)
        _fk.mode = "hold"
        _fk.release.clear()
        app._ms_action("vinai_en_vi")
        _end = time.time() + 5
        while time.time() < _end and int(float(app._ms_rows["vinai_en_vi"]["bar"].cget("value"))) != 42:
            pump(app, 0.05)
        _body = app._ms_frame.master
        pump(app, 0.1)
        app._settings_canvas.yview_moveto(max(0.0, (app._ms_frame.winfo_y() - 8) / max(1, _body.winfo_height())))
        # Danh muc that 13 goi dai hon 1 man hinh (muc Cai dat co cuon, dung
        # thiet ke): 09 = dau muc (5 goi dau: VinAI en<->vi dang tai 42%, Argos
        # en<->vi co 1 goi 'da tai', M2M100) phai thay khong cuon; 09b = cuoi muc
        # (8 goi OPUS co 1 goi 'hong' + o tai kem M2M100 + dong loi) sau khi cuon.
        def _row_ws(rows):
            return [w for r in rows for w in (r["btn"], r["del"], r["status"]) if w.winfo_manager()]

        _rows_l = list(app._ms_rows.values())
        _ms_must = _row_ws(_rows_l[:5])
        shot("09-settings-offline", must=_ms_must)
        results.setdefault("states", {})[f"ms_{tag}"] = {
            p: [r["status"].cget("text"), r["btn"].cget("text") if r["btn"].winfo_manager() else "",
                bool(r["del"].winfo_manager())] for p, r in app._ms_rows.items()}
        _fk.release.set()
        _end = time.time() + 5
        while time.time() < _end and app._ms_dl:
            pump(app, 0.05)
        # N6: tai xong VinAI en->vi tu Cai dat -> M2M100 duoc tai KEM o nen (o tick san)
        results["states"][f"ms_m2m_auto_{tag}"] = [c for c in _fk.calls if c[0] == "download"]
        _fk.pairs["m2m100"]["status"] = "missing"  # chup 09b voi o 'tai kem' dang hien
        app._build_offline_models(app._ms_frame)
        pump(app, 0.1)
        _rows_l = list(app._ms_rows.values())
        _fk.mode = "net"
        app._ms_action("opus_fr_en")
        _end = time.time() + 5
        while time.time() < _end and app._ms_dl:
            pump(app, 0.05)
        pump(app, 0.1)
        _vis_h = app._settings_canvas.winfo_height()
        _bot = app._ms_frame.winfo_y() + app._ms_frame.winfo_height() + 8
        app._settings_canvas.yview_moveto(max(0.0, (_bot - _vis_h) / max(1, _body.winfo_height())))
        _ms_must_b = _row_ws(_rows_l[5:]) + [app._ms_err]
        if getattr(app, "_ms_m2m_chk", None) is not None:
            _ms_must_b.append(app._ms_m2m_chk)  # N6: o 'tai kem bo du phong M2M100'
        shot("09b-settings-offline-nonet", must=_ms_must_b)
        results["states"][f"ms_err_{tag}"] = app._ms_err.cget("text")
        results["states"][f"ms_m2m_chk_{tag}"] = (app._ms_m2m_chk.cget("text")
                                                  if getattr(app, "_ms_m2m_chk", None) is not None else "")
        # ---- G3a: Cai dat > Dich offline voi o "Chỉ dịch online" dang tick:
        # o "Chỉ dịch offline" + chinh sach N3 tat, khong con nut Tai bo dich.
        app.online_only_var.set(True)
        pump(app, 0.2)
        app._settings_canvas.yview_moveto(max(0.0, (app._ms_frame.winfo_y() - 8) / max(1, _body.winfo_height())))
        _oo_dl = [p for p, r in app._ms_rows.items() if r["btn"].winfo_manager()
                  and r["btn"].cget("text") != app.t("ms_btn_cancel")]
        if _oo_dl or app.translate_mode_var.get() != "online_only" or str(
                app.offline_policy_combo.cget("state")) != "disabled":
            results["issues"].append(f"09c-settings-online-only[{tag}]: van moi tai {_oo_dl} / che do/chinh sach N3 sai")
        shot("09c-settings-online-only", must=[app._ms_hint_lbl])
        results.setdefault("screens_extra", {})[f"09c-settings-online-only_{tag}"] = results["screens"].pop(
            f"09c-settings-online-only_{tag}", None)
        results.setdefault("states", {})[f"oo_settings_{tag}"] = {
            "check": app._online_only_label.cget("text"), "hint": app._ms_hint_lbl.cget("text"),
            "policy_combo": str(app.offline_policy_combo.cget("state")), "dl_buttons": _oo_dl}
        # ---- ONL: 3 nut chon che do dich (Cai dat > Dich vu dich)
        _tm_fr = app._tm_radios["online_only"][0].master
        app._settings_canvas.yview_moveto(max(0.0, (_tm_fr.winfo_y() - 8) / max(1, _body.winfo_height())))
        pump(app, 0.2)
        shot("09d-settings-translate-mode", must=[r[0] for r in app._tm_radios.values()] + [app._tm_hint])
        results.setdefault("screens_extra", {})[f"09d-settings-translate-mode_{tag}"] = results["screens"].pop(
            f"09d-settings-translate-mode_{tag}", None)
        results["states"][f"tm_{tag}"] = {
            "radios": {k: r[1].cget("text") for k, r in app._tm_radios.items()},
            "menu": [app._mode_menu.entrycget(i, "label") for i in range(app._mode_menu.index("end") + 1) if app._mode_menu.type(i) != "separator"],  # 1.6.8.2: menu co vach ngan (muc OCR 1.6.8) -> TclError -label
            "badge": app._mode_badge.cget("text")}
        app.online_only_var.set(False)
        pump(app, 0.1)
        _fk.mode = "ok"
        _fk = _fk_n3
        gui.App._MS_OVERRIDE = _fk
        # inventory du ca phan cuon khuat
        inv.setdefault("07-settings-all", {})[lang] = [
            [w.winfo_class(), wtext(w)] for w in walk(app.tab_settings) if wtext(w)
        ]
        app._settings_canvas.yview_moveto(0.0)
        app.nb.select(0)
        pump(app, 0.2)
        # ---- hop thoai
        app._show_verification_dialog("https://translate.google.com/m?sl=en&tl=vi&q=x")
        shot("10-dlg-verify", app._verify_dialog)
        app._verify_dialog.destroy()
        app._verify_dialog = None
        app._show_browser_wait_notice()
        shot("11-dlg-browser-wait", app._browser_wait_dialog, must=[app._bw_btn_offline])
        # realfix D2: "Dịch offline ngay" tren thong bao khi CHUA co bo dich ->
        # thong bao doi sang nut "Tải bộ dịch offline (N MB)" + giai thich (N5).
        _prev_ms = gui.App._MS_OVERRIDE

        class _MissStore:
            def list_pairs(self):
                return [{"id": "vinai_en_vi", "src": "en", "dst": "vi", "size_bytes": 262144000,
                         "status": "missing", "name": "VinAI"}]

            def ensure_model_for(self, src, dst):
                return {"ready": False, "missing": ["vinai_en_vi"], "optional": []}

        gui.App._MS_OVERRIDE = _MissStore()
        app._browser_wait_offline()
        shot("11b-dlg-browser-wait-dl", app._browser_wait_dialog, must=[app._bw_btn_offline, app._bw_msg])
        results["states"][f"bw_dl_{tag}"] = [app._bw_btn_offline.cget("text"), app._bw_msg.cget("text")]
        gui.App._MS_OVERRIDE = _prev_ms
        app._n3_dl_active = False
        app._n3_reset_card()
        app._hide_offline_card()
        app.set_status("")
        app._browser_wait_dialog.destroy()
        app._browser_wait_dialog = None
        app.pages = [dict(p) for p in SAMPLE_PAGES]
        app._show_report(silent=False)
        shot("12-dlg-report", app._report_dialog)
        if app._report_toggle_btn is not None:
            app._report_toggle_btn.invoke()
            shot("13-dlg-report-details", app._report_dialog)
        inv.setdefault("12-report-text", {})[lang] = [["text", app._report_text_full]]
        app._report_dialog.destroy()
        # UIC E7: hop "Xuat PDF giu nguyen bo cuc xong" (ket luan + tom tat, chi tiet gap)
        from app.pdf_translate import format_layout_report as _flr

        _r1 = {"src": "/x/real_book.pdf", "pages": 2, "status": "ok", "translated_blocks": 40,
               "skipped_blocks": 2, "warnings": ["p2: font fallback", "p2: text shrunk 85%"],
               "outline": {"entries": 6, "translated": 4, "kept": 2}}
        _txt = app._layout_report_text(_r1, _flr)
        app._layout_done_meta = {"files": 1, "skipped": 0, "errors": 0,
                                 "attn": int(app._layout_rep_needs_attention(_r1))}
        _ld = app._open_layout_done_dialog(_txt)
        shot("12b-dlg-layout-done", _ld)
        if app._layout_details_btn is not None:
            app._layout_details_btn.invoke()
            shot("12c-dlg-layout-done-details", _ld)
        _ld.destroy()
        app._layout_done_meta = None
        app.show_error_details({"code": "E-NET-03", "file": "real_book.pdf", "details": "HTTP 429 Too Many Requests"})
        shot("14-dlg-error-details", app._error_dialog)
        app._error_dialog.destroy()
        ev = threading.Event()
        app.job_thread = threading.Thread(target=ev.wait, daemon=True)
        app.job_thread.start()
        app._on_close()
        shot("15-dlg-close-confirm", app._close_dialog)
        app._close_dialog_cancel()
        ev.set()
        app.job_thread.join(2)
        app.job_thread = None
        _state_path = app._resume_state_path()
        app.destroy()
        # ---- final3: mo lai phan mem voi paused_job.json that (tat roi mo lai)
        with open(_state_path, "w", encoding="utf-8") as _fh:
            _fh.write(_saved_pause)
        app = gui.App()
        app.geometry(f"1366x{client_h}+0+0")
        pump(app, 0.4)
        app.nb.select(0)
        _tree_rows = app.page_tree.get_children()
        _live_state = app.page_tree.item("live", "values")[2] if "live" in _tree_rows else ""
        if len([r for r in _tree_rows if r != "live"]) != 1 or _live_state != app.t("status_file_paused"):
            results["issues"].append(f"02e-main-restored[{tag}]: bang trang {list(_tree_rows)} dong dang do={_live_state!r}")
        if "Heart" not in app.orig_text.get("1.0", "end"):
            results["issues"].append(f"02e-main-restored[{tag}]: Ban goc khong hien trang 1")
        results.setdefault("states", {})[f"footer02e_{tag}"] = {
            "stacked": getattr(app, "_badges_stacked", None), "log": app._btn_log.cget("text"),
            "speed": app._speed_badge.cget("text"), "status": app.status_var.get(),
            "bottom_h": app._status_label.master.winfo_height(),
            "should": app._badges_should_stack(app._speed_badge, app._mode_badge),
            "bw": app._status_label.master.winfo_width(), "logw": app._btn_log.winfo_reqwidth(),
            "sw": app._speed_badge.winfo_reqwidth(), "mw": app._mode_badge.winfo_reqwidth(),
            "lbl_h": app._status_label.winfo_height(), "wrap": str(app._status_label.cget("wraplength"))}
        shot("02e-main-restored", must=[app.btn_start, app.btn_open_result]
             + pause_card_must("02e-main-restored"))
        app._clear_resume_state()
        app.destroy()

with open(os.path.join(out, f"geometry_x{scale:g}.json"), "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=1)
with open(os.path.join(out, f"inventory_x{scale:g}.json"), "w", encoding="utf-8") as f:
    json.dump(inv, f, ensure_ascii=False, indent=1)
print(f"[dong ho {_AUDIT_CLOCK}] scale {scale}: {len(results['screens'])} man hinh, {len(results['issues'])} loi, {len(results['notes'])} ghi chu"
      f" (+{len(results.get('screens_extra', {}))} man bo sung)")
for i in results["issues"]:
    print("  LOI", i)
sys.exit(1 if results["issues"] else 0)
