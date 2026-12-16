"""1.6.8.4 gate MINOR (2026-12-15): doi "Xuat ra" PDF -> Word sau khi xong lam them
dang file tu ban dich da luu. Thong bao hua "khong dich lai" nhung doan tach khac
(chua co trong cache) van bi gui Google 1 lan. Sau sua: reconcile CHI dung ban
dich da luu (cache_only + reuse_flagged): doan chua co giu nguyen goc + to vang,
duoc dem + bao ro, 0 lan goi Google; file Word van lam duoc, phan da dich giu
nguyen ban dich. Kem: _clear_all phai xoa thanh/nhan tien do cu ("100% - Da luu").

GUI THAT, Google GIA dem so lan goi, khong mang that (tripwire socket).
Chay tren PC: python tests/test_v1684_gate_minor.py
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import history as H  # noqa: E402
from app import i18n as I  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
NCALL = [0]


def _gg(text, *a, **k):
    NCALL[0] += 1
    return SEP.join("GG: " + s for s in text.split(SEP))


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


for p in (patch.object(T, "_google_translate", side_effect=_gg),
          patch.object(T.Translator, "_use_browser", lambda self: False),
          patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
          patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
          patch.object(G.messagebox, "askyesno", lambda *a, **k: True),
          patch.object(G.messagebox, "showerror", lambda *a, **k: None),
          patch.object(G, "open_path", lambda p: True),
          patch.object(socket.socket, "connect", _trip),
          patch.object(socket, "create_connection", _trip)):
    p.start()
for nm in ("_open_report_dialog", "_open_layout_done_dialog", "_attn_notify", "_after_done_check"):
    if hasattr(G.App, nm):
        patch.object(G.App, nm, lambda *a, **k: None).start()

# Duong Tesseract THAT tren may chay test ghi vao cai dat truoc khi mo GUI
# (khong de hop "Chua co Tesseract" bat len man hinh user).
_tess = ""
for _cand in (os.environ.get("SD_TESS") or "",
              r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              shutil.which("tesseract") or ""):
    if _cand and os.path.isfile(_cand):
        _tess = _cand
        break
print("tesseract_path =", _tess or "(khong thay - chi PDF chu, khong OCR)", flush=True)
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en",
               "dst_lang": "vi", "open_after": "none", "first_guide_done": True,
               "tesseract_path": _tess}, f)

ROOT = tempfile.mkdtemp(prefix="sd-gate-minor-")
d = os.path.join(ROOT, "book")
os.makedirs(d)
src = os.path.join(d, "sach.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
pg.insert_text((72, 190), "Memory cells respond faster during a second infection.", fontsize=11)
doc.save(src)
doc.close()

H.clear()
app = G.App()
LOG = []
_orig_log = app.log
app.log = lambda m, *a, **k: (LOG.append(str(m)), _orig_log(m, *a, **k))[1]


def wait_export(limit=180):
    t0 = time.time()
    while time.time() - t0 < limit:
        app.update()
        lt = getattr(app, "_layout_thread", None)
        if lt is None and not getattr(app, "_reconcile_busy", False) and time.time() - t0 > 1.0:
            break
        time.sleep(0.05)
    for _ in range(40):
        app.update()
        time.sleep(0.03)


try:
    # ---- Dot 1: chi PDF, dich + ghi xong (Google gia)
    G.set_out_format(app.settings, "pdf", kind="pdf")
    app.bilingual_var.set(False)
    app.settings["bilingual"] = False
    app.layout_var.set(True)
    app.files = [src]
    app._job_files = [src]
    app.pages = [{"source": src, "page_no": 0, "page_in_file": 1, "orig": "x", "trans": "GG: x"}]
    app.file_statuses = {}
    app._job_ran = True
    app._job_ask_dir = None
    app._attn_batch = (1, 1, 0, 0)
    if hasattr(app, "_precheck_save"):
        app._precheck_save(resume=False)
    H.clear()
    app._after_job_outputs()
    wait_export()
    for _ in range(20):
        if not getattr(app, "_job_ran", False):
            break
        wait_export()
    check("M0 dot PDF xong, co file PDF dich, Google gia da duoc goi",
          os.path.exists(os.path.join(d, "sach-vi.pdf")) and NCALL[0] > 0,
          (sorted(os.listdir(d)), NCALL[0]))

    # ---- Doan chua co ban dich da luu (mo phong gate that: luc lam them doan
    # tach khac nen khoa cache khong trung - xoa dung ban dich da luu cua 1 cau,
    # 2 cau con lai van co trong cache nhu that)
    _tm = app.translator.tm
    with _tm._lock:
        _conn = _tm._ensure()
        _n_del = 0
        for _sql in ("DELETE FROM tm WHERE orig LIKE '%Memory cells%'",
                     "DELETE FROM ctx_mem WHERE trans LIKE '%Memory cells%'",
                     "DELETE FROM flag_mem WHERE data LIKE '%Memory cells%'"):
            _n_del += _conn.execute(_sql).rowcount
        _conn.commit()
    for _attr, _val in list(vars(app.translator).items()):
        if isinstance(_val, dict) and _attr not in ("settings", "stats"):
            for _k in [k for k, v in _val.items()
                       if "Memory cells" in str(k) or "Memory cells" in str(v)]:
                _val.pop(_k, None)
    print("da xoa ban dich da luu cua cau Memory:", _n_del, flush=True)
    check("M0b mo phong duoc doan chua co ban dich da luu", _n_del > 0, _n_del)

    n0 = NCALL[0]
    miss0 = int((app.translator.stats or {}).get("cache_only_miss") or 0)
    log0 = len(LOG)
    G.set_out_format(app.settings, "pdf_word", kind="pdf")
    app._reconcile_outputs()
    wait_export()

    docx = os.path.join(d, "sach-vi.docx")
    check("M1 doi PDF -> PDF + Word sau khi xong: lam them duoc file Word",
          os.path.exists(docx), sorted(os.listdir(d)))
    check("M2 lam them 0 lan goi Google moi (chi ban dich da luu, dung loi hua thong bao)",
          NCALL[0] == n0, (n0, NCALL[0]))
    txt = ""
    if os.path.exists(docx):
        try:
            from docx import Document

            txt = " ".join(p.text for p in Document(docx).paragraphs)
            for tb in Document(docx).tables:
                for row in tb.rows:
                    txt += " " + " ".join(c.text for c in row.cells)
        except Exception as e:  # noqa: BLE001
            txt = f"ERR {e}"
    check("M3 Word giu ban dich da luu (GG:) va doan chua co giu nguyen goc (khong mat chu)",
          "GG:" in txt and "Memory cells respond faster" in txt, txt[:400])
    miss1 = int((app.translator.stats or {}).get("cache_only_miss") or 0)
    new_log = LOG[log0:]
    kept_lines = [x for x in new_log if "giữ nguyên" in x and "vàng" in x]
    check("M4 doan chua co ban dich duoc dem + bao ro giu goc + vang trong nhat ky",
          miss1 > miss0 and bool(kept_lines), (miss0, miss1, new_log[-6:]))
    check("M5 khong xep viec nang cap Google ngam sau lam them (khong dich lai o nen)",
          not (getattr(app, "_pending_offline_layout", None) or []),
          getattr(app, "_pending_offline_layout", None))

    # ---- Thong bao trung thuc ca 3 ngon ngu: noi ro doan chua co giu goc + vang
    for lang, kw in (("vi", ("giữ nguyên", "vàng")), ("en", ("kept", "yellow")),
                     ("fr", ("conserv", "jaune"))):
        s = I.get(lang, "log_reconcile_start", n=1) + " " + I.get(lang, "hint_out_format")
        check(f"M6 thong bao reconcile/hint {lang} noi ro giu goc + vang khi chua co ban dich",
              all(k in s.lower() for k in kw), s[:300])

    # ---- Gate doc mat: chi Word thi thong bao khong duoc noi file PDF trung gian
    _disp_fn = getattr(G.App, "_spec_display_dsts", None)
    _disp = _disp_fn(
        os.path.join(d, "sach-vi-trang1.pdf"),
        {"cache_pdf": True, "planned": [os.path.join(d, "sach-vi-trang1.docx")]}) if _disp_fn else []
    check("M9 chi Word: ten hien thi la Word, khong phai PDF trung gian",
          _disp == [os.path.join(d, "sach-vi-trang1.docx")], _disp)
    check("M10 hop xong khong noi 'file PDF' khi dang giao Word",
          all("PDF" not in I.get(lang, "layout_verdict_attn", n=1, a=1)
              for lang in ("vi", "en", "fr")),
          [I.get(lang, "layout_verdict_attn", n=1, a=1) for lang in ("vi", "en", "fr")])

    # ---- _clear_all: khong de nhan/thanh tien do cu
    app.files = [src]
    app._refresh_file_list()
    app.progress["maximum"] = 100
    app.progress["value"] = 100
    app.progress_label.config(text="100% — " + app.t("status_saved_short"))
    app.batch_label.config(text="cu")
    app._clear_all()
    app.update()
    _lbl = app.progress_label.cget("text")
    check("M7 Xoá tất cả: thanh tien do ve 0, nhan khong con '100% — Đã lưu bản dịch'",
          float(app.progress["value"]) == 0 and "100%" not in _lbl
          and app.t("status_saved_short") not in _lbl,
          (app.progress["value"], _lbl))
    check("M8 Xoá tất cả: trang thai San sang, danh sach rong",
          app.files == [] and app.status_var.get() == app.t("status_ready"),
          (app.files, app.status_var.get()))
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass

bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
