"""1.6.8.3 LANE B - thong bao tung dot + Dung han / Tam dung / ✕ (user 2026-12-11 10:09-10:15).
GUI App THAT (Tk) + duong dich/ghi THAT (translate_pdf_layout); chi thay MANG Google bang ham gia (dem so lan goi),
khong Lens/Google that, ho so tam (_isolate), duong dan Tesseract dat truoc.
  B0  user 11:13 Chi Lens: mo app khong do / khoi dong am bo doc may (Tesseract, RapidOCR)
  B1  N9  log() giao dien cung ghi vao sachdich.log
  B2  N7  chon 'Xuất ra' / goi y KHONG ghi de dong trang thai
  B3  N6  dong 'Sẽ ra: <ten> (<dang>) · <noi luu>' LUON hien (ca 1 loai file) - ten = ten pha xuat ghi that
  B4  N3  chu tien do ghi co chi tiet trang / chu trong hinh
  B5  K1  dang ghi ma Tam dung -> callback tien do CHO; Dung -> LayoutExportCancelled
  B6  X3  file dang tu ghi -> 'Xuất thêm' tu choi (khong chay luong ghi thu 2)
  B7  K3  ✕ go file khoi paused_job.json + danh sach nang cap; file goc KHONG bi xoa
  B8  K2  Dung han khi nghi: xoa paused_job.json, 1 dong 'Đã dừng…', hoi 1 lan khi con dot tam dung
  B9  R5b Chi Lens khong can Tesseract (khong hoi / khong banner); Chi may can
  B10 1.6.8.3 DON: migration (moi gia tri cu -> cong tac offline TAT), o da bo, nhan Lens·Google, thong bao mat mang
  B11 DOT THAT 1 trang PDF (Chi Lens, khong Tesseract): khong '100% — Hoàn thành' truoc khi file co tren dia, khong
      popup bao cao, khong 'Hoàn thành' lan 2, nut Mo chi bat khi file co, 1 thong bao xong (ten + dang + thu muc)
  B12 K2 DOT THAT 3 trang, Dung han giua chung: khong 'LỖI:', khong popup, paused_job.json khong con, dong 'Đã dừng.',
      trang chua xong hien 'Đã dừng'
Chay (PC, phien nguoi dung co man hinh): python tests/test_v1683_laneB_gui.py ; SD_SRC=<cay 1.6.8.2> -> phai FAIL.
"""
import json
import os
import socket
import sys
import threading
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402

os.makedirs(C.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\v1683\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
BASE_SET = {"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi",
            "open_after": "none", "first_guide_done": True, "tesseract_path": _TESS,
            "ocr_lens": True, "ocr_reader": "lens_only"}
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump(BASE_SET, _f)

from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:600], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
NCALL = [0]
GDELAY = [0.0]


def _gg(text, *a, **k):
    NCALL[0] += 1
    if GDELAY[0]:
        time.sleep(GDELAY[0])
    return SEP.join("GG: " + s for s in text.split(SEP))


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


ASKED = []      # (ham, tieu de)
REPORTS = []    # popup bao cao
NOTIFY = []     # thong bao he thong (kind, msg)


def _ask(name, ret):
    def f(title="", body="", *a, **k):
        ASKED.append((name, str(title), str(body)))
        return ret[0] if isinstance(ret, list) else ret
    return f


ASK_YN = [True]
ASK_YNC = [None]
P = [patch.object(T, "_google_translate", side_effect=_gg),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
     patch.object(G.messagebox, "showerror", lambda *a, **k: None),
     patch.object(G.messagebox, "askyesno", _ask("askyesno", ASK_YN)),
     patch.object(G.messagebox, "askyesnocancel", _ask("askyesnocancel", ASK_YNC)),
     patch.object(G, "open_path", lambda p: True),
     patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)]
for p in P:
    p.start()
patch.object(G.App, "_open_report_dialog", lambda *a, **k: REPORTS.append(1)).start()
patch.object(G.App, "_attn_notify", lambda self, kind, msg="", *a, **k: NOTIFY.append((kind, str(msg)))).start()
for nm in ("_open_layout_done_dialog", "_after_done_check"):
    if hasattr(G.App, nm):
        patch.object(G.App, nm, lambda *a, **k: None).start()

ROOT = os.path.join(_isolate.ROOT, "books")


def mk_pdf(d, name="sach.pdf", pages=1):
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, name)
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 100), f"Page {i + 1}. The immune system protects the body against bacteria.", fontsize=11)
        pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
    doc.save(src)
    doc.close()
    return src


PW, AE = [], []
_real_ae = G.available_engines
patch.object(G.App, "_prewarm_ocr", staticmethod(lambda *a, **k: PW.append(a))).start()
_ae_patch = patch.object(G, "available_engines", lambda *a, **k: (AE.append(1), _real_ae(*a, **k))[1])
_ae_patch.start()
app = G.App()
app.update()
_has = lambda *names: all(hasattr(app, n) for n in names)  # noqa: E731


def pump(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.update()
        time.sleep(0.02)


try:
    # ---------------------------------------------------------------- B0 user 11:13 (Chi Lens: khong dong toi bo may)
    pump(2.5)
    _ae_patch.stop()
    check("B0 Chi Lens: mo app KHONG do Tesseract/RapidOCR (available_engines) va KHONG khoi dong am bo doc may",
          not AE and not PW, (len(AE), PW))
    # ---------------------------------------------------------------- B13 user 11:15 thong bao cu the
    from app.i18n import STRINGS as _S

    _vi = _S["vi"]
    _vague = [k for k in ("status_reocr_done", "status_retrans_done", "status_quick_done", "status_quick_error",
                          "hint_page_live", "stage_preparing", "stage_translating")
              if any(b in _vi.get(k, "") for b in ("Đang xử lý", "Hoàn thành", "Quét ảnh lỗi", "Chạy lại OCR xong",
                                                    "Dịch lại xong", "Đang chuẩn bị"))
              or (k in ("status_reocr_done", "status_retrans_done") and "{n}" not in _vi.get(k, ""))
              or (k == "status_quick_error" and "{e}" not in _vi.get(k, ""))]
    check("B13 cau thong bao cu the (buoc that + trang/ly do), khong 'Hoàn thành'/'Đang xử lý' mo ho", not _vague, _vague)
    # ---------------------------------------------------------------- B1 N9
    marker = "B1-MARKER-%d" % os.getpid()
    app.log("Thử ghi log " + marker)
    try:
        _lt = open(C.LOG_PATH, encoding="utf-8", errors="replace").read()
    except OSError as e:
        _lt = "ERR " + str(e)
    check("B1 N9 log() giao dien ghi vao sachdich.log", marker in _lt, C.LOG_PATH)

    # ---------------------------------------------------------------- B2 N7 / B3 N6
    d3 = os.path.join(ROOT, "b3")
    pdf3 = mk_pdf(d3)
    app.files = [pdf3]
    app._refresh_file_list()
    app._refresh_outfmt_state()
    app.set_status("TRANG-THAI-GOC")
    oc = getattr(app, "outfmt_combo", None)
    if oc is not None:
        app._on_outfmt_pick()
        for w in (getattr(app, "_outfmt_lbl", None), oc):
            if w is not None:
                w.event_generate("<Enter>")
        pump(0.2)
    _st = app.status_var.get() if hasattr(app, "status_var") else ""
    check("B2 N7 chon/di chuot 'Xuất ra' KHONG doi dong trang thai", _st == "TRANG-THAI-GOC", _st)
    pump(0.2)
    ln = getattr(app, "outfmt_line", None)
    _t = ln.cget("text") if ln is not None else ""
    check("B3 N6 dong 'Sẽ ra' hien ca khi chi 1 sach PDF", ln is not None and bool(ln.winfo_manager())
          and _t.startswith("Sẽ ra:"), _t)
    check("B3 N6 'Sẽ ra' = ten pha xuat (sach-vi.pdf) + dang + noi luu",
          "sach-vi.pdf (PDF giữ bố cục)" in _t and "cạnh file gốc" in _t, _t)

    # ---------------------------------------------------------------- B4 N3
    if _has("_export_progress_text"):
        _x = app._export_progress_text("2pdf-vi.pdf", 1, 1, {"step": "pic", "i": 3, "n": 12})
        _y = app._export_progress_text("2pdf-vi.pdf", 1, 1, {"step": "save"})
    else:
        _x = _y = ""
    check("B4 N3 tien do ghi: 'Đang ghi 2pdf-vi.pdf: trang 1/1 · chữ trong hình 3/12'",
          _x.startswith("Đang ghi 2pdf-vi.pdf") and "trang 1/1" in _x and "chữ trong hình 3/12" in _x, _x)
    check("B4 N3 buoc luu file", "đang lưu file" in _y, _y)

    # ---------------------------------------------------------------- B5 K1
    LayoutExportCancelled = getattr(G, "LayoutExportCancelled", RuntimeError)

    cancel = threading.Event()
    out = {}
    try:
        cb = app._layout_progress_cb(pdf3, cancel, os.path.join(d3, "sach-vi.pdf"))
    except TypeError:
        cb = app._layout_progress_cb(pdf3, cancel)

    def _run_cb():
        try:
            cb(1, 3, {"step": "page", "i": 1, "n": 3})
            out["r"] = "returned"
        except TypeError:
            try:
                cb(1, 3)
                out["r"] = "returned"
            except LayoutExportCancelled:
                out["r"] = "cancelled"
        except LayoutExportCancelled:
            out["r"] = "cancelled"

    app._user_pause.set()
    th = threading.Thread(target=_run_cb, daemon=True)
    th.start()
    pump(0.8)
    blocked = th.is_alive()
    cancel.set()
    th.join(5)
    app._user_pause.clear()
    check("B5 K1 dang ghi + Tam dung -> callback tien do CHO (khong ghi tiep)", blocked, out)
    check("B5 K1 Dung khi dang cho -> LayoutExportCancelled", out.get("r") == "cancelled", out)
    pump(0.3)

    # ---------------------------------------------------------------- B6 X3
    app.files = [pdf3]
    app._exporting_srcs = {os.path.normcase(os.path.abspath(pdf3))}
    app.set_status("")
    _lt0 = getattr(app, "_layout_thread", None)
    try:
        app._export_layout()
    except Exception as e:  # noqa: BLE001
        print("  export_layout loi:", e)
    pump(0.3)
    _lt1 = getattr(app, "_layout_thread", None)
    check("B6 X3 file dang tu ghi -> 'Xuất thêm' tu choi, khong chay luong ghi thu 2",
          _lt1 is _lt0 and "Đang ghi file này" in app.status_var.get(), (app.status_var.get(), _lt1))
    app._exporting_srcs = set()
    for _ in range(100):
        _lx = getattr(app, "_layout_thread", None)
        if _lx is None or not _lx.is_alive():
            break
        pump(0.1)

    # ---------------------------------------------------------------- B7 K3
    from app.online_policy import PendingUpgrades

    d7 = os.path.join(ROOT, "b7")
    a7, b7 = mk_pdf(d7, "a.pdf"), mk_pdf(d7, "b.pdf")
    dst7 = os.path.join(d7, "a-vi.pdf")
    open(dst7, "wb").write(open(a7, "rb").read())
    PendingUpgrades().record(a7, dst7, {"src_lang": "en"}, {"pending_blocks": 2}, mode="online_only")
    rs_path = app._resume_state_path()
    json.dump({"version": 1, "files": [a7, b7], "opts": {}, "pages": [{"source": a7, "page_in_file": 1},
               {"source": b7, "page_in_file": 1}], "done": 1, "total": 2, "active": a7, "ts": time.time()},
              open(rs_path, "w", encoding="utf-8"))
    app._resume_state = None
    app.files = [a7, b7]
    app._job_files = [a7, b7]
    app._refresh_file_list()
    app._remove_one(a7)
    pump(0.2)
    try:
        st7 = json.load(open(rs_path, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        st7 = None
    pu7 = [j for j in PendingUpgrades().list(include_offline_only=True)
           if os.path.normcase(j.get("src", "")) == os.path.normcase(os.path.abspath(a7))]
    check("B7 K3 ✕ go file khoi paused_job.json (file con lai giu nguyen)",
          isinstance(st7, dict) and st7.get("files") == [b7] and all(p.get("source") == b7 for p in st7.get("pages")),
          st7)
    check("B7 K3 ✕ go file khoi danh sach nang cap", not pu7, pu7)
    check("B7 K3 ✕ KHONG xoa file goc / ban dich da luu", os.path.exists(a7) and os.path.exists(dst7))
    _lg = open(C.LOG_PATH, encoding="utf-8", errors="replace").read()
    check("B7 K3 1 dong log 'Đã bỏ a.pdf khỏi danh sách'", "Đã bỏ a.pdf khỏi danh sách" in _lg)
    app._clear_all()
    pump(0.2)
    check("B7 K3 Xoá tất cả -> paused_job.json het", not os.path.exists(rs_path))

    # ---------------------------------------------------------------- B8 K2 (dang nghi)
    json.dump({"version": 1, "files": [b7], "opts": {}, "pages": [], "done": 0, "total": 1, "ts": time.time()},
              open(rs_path, "w", encoding="utf-8"))
    app.files = [b7]
    app._job_files = [b7]
    app._resume_state = json.load(open(rs_path, encoding="utf-8"))
    app._job_paused = True
    ASKED.clear()
    ASK_YN[0] = False
    app._stop_job()
    n_ask_no = len([a for a in ASKED if a[0] == "askyesno"])
    kept = os.path.exists(rs_path)
    ASK_YN[0] = True
    ASKED.clear()
    app._stop_job()
    pump(0.3)
    n_ask = len([a for a in ASKED if a[0] == "askyesno"])
    check("B8 K2 con dot tam dung -> hoi 1 lan; 'Không' -> giu nguyen", n_ask_no == 1 and kept, (n_ask_no, kept))
    check("B8 K2 Dung han -> hoi dung 1 lan, xoa paused_job.json, het tam dung",
          n_ask == 1 and not os.path.exists(rs_path) and not app._job_paused, (n_ask, os.path.exists(rs_path)))
    check("B8 K2 1 dong 'Đã dừng'", app.status_var.get().startswith("Đã dừng"), app.status_var.get())
    _aid = getattr(app, "_auto_resume_after_id", None) or getattr(app, "_ar_after_id", None)
    check("B8 K2 khong con hen tu dich tiep", not _aid, _aid)
    check("B8 K2 nut Dung = '■ Dừng hẳn'", app.btn_stop.cget("text") == "■ Dừng hẳn", app.btn_stop.cget("text"))
    app.files = []
    app._job_files = []
    app._refresh_file_list()

    # ---------------------------------------------------------------- B9 R5b / B10 R7b
    def _set(**kw):
        tm = kw.pop("translate_mode", None)
        app.settings.update(kw)
        if tm:
            C.apply_translate_mode(app.settings, tm)  # dat ca 2 khoa phan chieu online_only/offline_only
        if "ocr_reader" in kw:
            C._OCR_READER_LIVE[0] = None

    _set(ocr_lens=True, ocr_reader="lens_only", translate_mode="online_only")
    nt_lens = app._needs_tesseract() if _has("_needs_tesseract") else True
    _set(ocr_reader="machine", ocr_lens=False)  # 1.6.8.3: may chi khi ocr_lens=False tuong minh (tu kiem)
    nt_mach = app._needs_tesseract() if _has("_needs_tesseract") else True
    _set(ocr_lens=True)
    check("B9 R5b Chi Lens khong can Tesseract; Chi may can", nt_lens is False and nt_mach is True, (nt_lens, nt_mach))
    _set(ocr_reader="lens_only")
    _tc = app.tesseract_cmd
    app.tesseract_cmd = None
    app._refresh_banner()
    pump(0.1)
    _bn = getattr(app, "_banner", None)
    check("B9 R5b Chi Lens + chua co Tesseract -> KHONG banner 'Chưa có Tesseract'",
          _bn is not None and not _bn.winfo_manager())
    app.tesseract_cmd = _tc
    app._refresh_banner()

    # ---------------------------------------------------------------- B10 DON + du phong offline (user 11:17-11:22)
    # (R7b "Chi offline + Chi Lens" BO: man hinh chinh khong con chon che do - user 11:18)
    from app import engine_plan as EP
    _old = {"ocr_reader": "machine", "ocr_lens": False, "translate_mode": "offline_only", "online_only": False,
            "offline_only": True, "ui_lang": "en", "dark_mode": True, "notify_sound": False, "notify_flash": True,
            "notify_toast": False, "translate_provider": "mymemory", "specialty": "general", "tray_icon": True}
    _m = dict(_old)
    G.migrate_settings_1683(_m)
    check("B10 migration: moi gia tri cu -> cong tac du phong offline TAT, Lens + Google, vi, sang, 3 bao -> 1",
          _m.get("offline_fallback_on_no_network") is False and C.ocr_reader_of(_m) == "lens_only"
          and C.translate_mode_of(_m) == "online_only" and _m.get("ui_lang") == "vi" and _m.get("dark_mode") is False
          and _m.get("notify_sound") is True and _m.get("notify_toast") is True and _m.get("translate_provider") == "google"
          and _m.get("specialty") == "medical" and _m.get("tray_icon") is False, _m)
    _m["offline_fallback_on_no_network"] = True
    G.migrate_settings_1683(_m)
    check("B10 migration lan 2: user da BAT cong tac -> giu BAT", _m.get("offline_fallback_on_no_network") is True, _m)
    check("B10 mac dinh cong tac TAT", EP.BACKUP_DEFAULT is False and not G.offline_fallback_on(app.settings),
          app.settings.get("offline_fallback_on_no_network"))
    _gone = [n for n in ("ui_lang_combo", "prov_combo", "delay_entry", "offline_policy_combo", "open_with_combo",
                         "btn_notify_test", "ent_ntfy_topic", "_tm_radios") if getattr(app, n, None) is not None
             and getattr(getattr(app, n), "winfo_ismapped", lambda: 1)()]
    check("B10 DON: cac o da bo khong con hien", not _gone, _gone)
    check("B10 man hinh chinh: nhan 'Lens đọc · Google dịch' (khong bam doi che do)",
          app._mode_badge.cget("text").startswith("Lens đọc · Google dịch") and not str(app._mode_badge.cget("cursor")),
          app._mode_badge.cget("text"))
    check("B10 Nang cao co cong tac 'Dịch tạm offline khi mất mạng'", hasattr(app, "offline_fallback_var")
          and app.offline_fallback_var.get() is False)
    _lt = {}
    for _st, _d in (("net_paused", {"file": "C:/x/sach.pdf", "page": 2, "pages": 5}),
                    ("net_retry", {"file": "C:/x/sach.pdf", "page": 2, "pages": 5, "next_retry_s": 5}),
                    ("network_back", {"was_backup": False})):
        _lt[_st] = app._on_net_stage(_st, _d)
    check("B10 TAT + mat mang: 1 dong 'Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — sach.pdf trang 2/5'",
          _lt["net_paused"] == "Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — sach.pdf trang 2/5"
          and _lt["net_retry"] == _lt["net_paused"], _lt)
    check("B10 co mang lai: 'Đã có mạng lại — tiếp tục bằng Lens/Google.'",
          _lt["network_back"] == "Đã có mạng lại — tiếp tục bằng Lens/Google.", _lt)
    app.settings["offline_fallback_on_no_network"] = True
    _r = app._on_net_stage("net_retry", {"file": "a.pdf", "page": 1, "pages": 1, "next_retry_s": 10})
    _b = app._on_net_stage("offline_backup", {"file": "a.pdf", "page": 1, "pages": 1})
    _k = app._on_net_stage("network_back", {"was_backup": True})
    app.settings["offline_fallback_on_no_network"] = False
    check("B10 BAT: thu lai co so lan + giay; du phong 1 thong bao; co mang -> dich lai phan tam",
          "lần 1, thử lại sau 10 giây" in _r and "a.pdf trang 1/1" in _b and "tô vàng" in _b
          and "dịch lại" in _k, (_r, _b, _k))
    _loaded = [m for m in EP.OFFLINE_MODULES if m in sys.modules]
    check("B10 TAT: KHONG nap module offline nao (offline_mt/argos/ctranslate2/llama/rapidocr)", not _loaded, _loaded)

    # ---------------------------------------------------------------- B11 dot that 1 trang
    d11 = os.path.join(ROOT, "b11")
    pdf11 = mk_pdf(d11)
    dst11 = os.path.join(d11, "sach-vi.pdf")
    app.tesseract_cmd = None
    ASKED.clear()
    REPORTS.clear()
    NOTIFY.clear()
    SEEN = []          # (thoi diem, nhan tien do, trang thai, file co tren dia?, nut Mo bat?)
    app.files = [pdf11]
    app._refresh_file_list()
    app.layout_var.set(True)
    G.set_out_format(app.settings, "pdf", kind="pdf") if hasattr(G, "set_out_format") else None
    with patch.object(G, "available_engines", lambda *a, **k: []):
        app._start_job()
    t0 = time.time()
    done_at = None
    while time.time() - t0 < 240:
        app.update()
        row = (getattr(app, "_queue_rows", None) or {}).get(pdf11)
        ob = str(row["open_btn"].cget("state")) if row else "?"
        SEEN.append((round(time.time() - t0, 2), app.progress_label.cget("text"), app.status_var.get(),
                     os.path.exists(dst11), ob))
        jt = app.job_thread
        lt = getattr(app, "_layout_thread", None)
        if (jt is None or not jt.is_alive()) and (lt is None or not lt.is_alive()) and os.path.exists(dst11) \
                and (getattr(app, "_finish_shown_text", "") or ""):
            done_at = done_at or time.time()
            if time.time() - done_at > 1.5:
                break
        time.sleep(0.03)
    pump(0.5)
    tess_q = [a for a in ASKED if "Tesseract" in a[1] + a[2]]
    check("B11 R5b dot Chi Lens: khong hoi 'Chưa có Tesseract'", not tess_q, tess_q)
    check("B11 file ban dich da ghi", os.path.exists(dst11), os.listdir(d11))
    early100 = [s for s in SEEN if not s[3] and ("100%" in s[1] or "Hoàn thành" in s[1] or "Hoàn thành" in s[2])]
    check("B11 N2 khong '100%'/'Hoàn thành' khi file CHUA co tren dia", not early100, early100[:3])
    early_open = [s for s in SEEN if not s[3] and s[4] == "normal"]
    check("B11 N1 nut Mo chi bat khi file co tren dia", not early_open, early_open[:3])
    check("B11 N2 khong tu bat popup bao cao", not REPORTS, len(REPORTS))
    xp = [s for s in SEEN if s[1].startswith("Đang ghi") or s[2].startswith("Đang ghi")]
    check("B11 N3 co dong 'Đang ghi …' trong luc ghi", bool(xp), [s[1:3] for s in SEEN[-5:]])
    fin = (getattr(app, "_finish_shown_text", "") or "")
    check("B11 N2 1 thong bao xong: ten + dang + thu muc", fin.startswith("Đã lưu: sach-vi.pdf (PDF giữ bố cục)")
          and d11 in fin, fin)
    fb = getattr(app, "_finish_bar", None)
    check("B11 N2 thanh thong bao xong co Mở file / Mở thư mục", fb is not None and bool(fb.winfo_manager()))
    check("B11 N2 nhan tien do cuoi '100% — Đã lưu bản dịch'", app.progress_label.cget("text").startswith(
        "100% — Đã lưu bản dịch"), app.progress_label.cget("text"))
    n_done = sum(1 for i in range(1, len(SEEN)) if SEEN[i][2] != SEEN[i - 1][2] and SEEN[i][2].startswith("Hoàn thành"))
    check("B11 N2 khong 'Hoàn thành' lan 2", n_done <= 1, n_done)
    _lg = open(C.LOG_PATH, encoding="utf-8", errors="replace").read()
    check("B11 N9 log file co dong ghi ban dich (PDF giữ bố cục)", "Đang ghi bản dịch (PDF giữ bố cục)" in _lg)
    row = app._queue_rows.get(pdf11)
    check("B11 N1 dong file 'Đã lưu' + nut Mo bat", row is not None and row["status"].cget("text") == "Đã lưu"
          and str(row["open_btn"].cget("state")) == "normal", row and row["status"].cget("text"))

    # ---------------------------------------------------------------- B12 K2 dot that, Dung han giua chung
    d12 = os.path.join(ROOT, "b12")
    a12 = mk_pdf(d12, "mot.pdf", pages=1)
    b12 = mk_pdf(d12, "ba.pdf", pages=4)
    app.files = [a12, b12]
    app._refresh_file_list()
    ASKED.clear()
    REPORTS.clear()
    LOG = []
    _ol = app.log
    app.log = lambda m, *a, **k: (LOG.append(str(m)), _ol(m, *a, **k))[1]
    GDELAY[0] = 0.8
    ASK_YN[0] = True
    with patch.object(G, "available_engines", lambda *a, **k: []):
        app._start_job()
    t0 = time.time()
    stopped = False
    while time.time() - t0 < 240:
        app.update()
        if not stopped and app.file_statuses.get(a12) in (G.FILE_STATUS_DONE, G.FILE_STATUS_WARNING) \
                and app.file_statuses.get(b12) in (G.FILE_STATUS_OCR, G.FILE_STATUS_TRANSLATING):
            app._stop_job()
            stopped = time.time()
        jt = app.job_thread
        lt = getattr(app, "_layout_thread", None)
        if stopped and (jt is None or not jt.is_alive()) and (lt is None or not lt.is_alive()) \
                and time.time() - stopped > 2.0 and not getattr(app, "_hard_stop", False):
            break
        time.sleep(0.03)
    pump(1.0)
    GDELAY[0] = 0.0
    app.log = _ol
    st12 = app.status_var.get()
    print("  B12 status:", st12, "| stopped after", stopped and round(stopped - t0, 1), "s", flush=True)
    check("B12 K2 da bam Dung han giua dot (file 2 dang dich)", bool(stopped))
    check("B12 K2 hoi dung 1 lan", len([a for a in ASKED if a[0] == "askyesno"]) == 1, ASKED)
    check("B12 K2 khong 'LỖI:' trong log", not [m for m in LOG if "LỖI:" in m], [m for m in LOG if "LỖI:" in m][:3])
    check("B12 K2 khong popup bao cao", not REPORTS)
    check("B12 K2 paused_job.json khong con", not os.path.exists(app._resume_state_path()))
    check("B12 K2 1 dong 'Đã dừng. Đã lưu: mot-vi.pdf / Chưa xong: ba.pdf (không tạo file)'",
          st12.startswith("Đã dừng.") and "mot-vi.pdf" in st12 and "ba.pdf" in st12, st12)
    check("B12 K2 file da xong VAN ghi ra dia; file chua xong KHONG tao file",
          os.path.exists(os.path.join(d12, "mot-vi.pdf")) and not os.path.exists(os.path.join(d12, "ba-vi.pdf")),
          os.listdir(d12))
    r12 = app._queue_rows.get(b12)
    check("B12 K2 dong file chua xong hien 'Đã dừng'", r12 is not None and r12["status"].cget("text") == "Đã dừng",
          r12 and r12["status"].cget("text"))
    check("B12 K2 khong 'Hoàn thành' sau Dung han", "Hoàn thành" not in st12 and "Hoàn thành" not in
          app.progress_label.cget("text"), app.progress_label.cget("text"))
    check("B12 K2 khong hen tu dich tiep / nang cap", not getattr(app, "_pending_upgrade_after_id", None)
          and not app._job_paused)
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass

ok = sum(1 for _n, o in R if o)
print(f"\n== {ok}/{len(R)} OK ==", flush=True)
sys.exit(0 if ok == len(R) else 1)
