"""1.6.8.2 lan C (vong 2 phan 1) - D1 / N1 / N2 / N5 / N10 / N10b / D12. Ham THAT cua app; chi thay MANG + hop thoai.
  C-D1  Word: tuy chon mac dinh, 4 muc menu (khoang trang / theo chuong / nhap cho sua / Quen cho da sua), Quen co hoi
  C-N1  Cai dat chi liet ke bo doc CO tren may (PaddleOCR/EasyOCR khong co trong ban cai)
  C-N2  Dich thu 3 trang voi danh sach lan loai -> CHI chay PDF (file khac khong chay, bao ngay luc bat dau)
  C-N5  Word: tu kiem khoang trong khi ban dich ngan hon (doan rong / them ngat dong) - dung tren file dung, bao tren file hong
  C-N10 khong bao gio ghi de: overwrite luon False, khong con o "Ghi de"
  C-N10b Doc ky / Tu tach 2 cot giu trong phien sau khi Luu, co dong goi y noi that
  C-D12 doc trang Google treo vinh vien -> bo luong treo, doc lai; doan chi so/placeholder khong gui (ca lo gop)
Chay: OMP_THREAD_LIMIT=1 xvfb-run -a python tests/test_v1682_laneC.py ; SD_SRC=<cay cu> -> FAIL."""
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import zipfile
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


def guarded(fn, limit):
    box = {}

    def r():
        try:
            box["v"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=r, daemon=True)
    t0 = time.monotonic()
    t.start()
    t.join(limit)
    return box, (None if t.is_alive() else time.monotonic() - t0)


# =================================================================== D12 (khong GUI)
print("== C-D12 ==", flush=True)
from app import google_browser as gb  # noqa: E402

gb.EVAL_TIMEOUT = 0.3
_has_ab = hasattr(gb, "EVAL_ABANDON_AFTER")
if _has_ab:
    gb.EVAL_ABANDON_AFTER = 0.8
RES = {"url": gb.build_google_browser_url("Xin chào", "vi", "en"), "hasResult": True, "result": "Xin chào",
       "body": "kq", "consent": False}


class LostCbWin:
    """window pywebview gia: N lan doc dau MAT callback (semaphore khong bao gio nha = treo vinh vien, nhu
    edgechromium.evaluate_js khi ExecuteScriptAsync bi huy giua luc dieu huong); sau do doc binh thuong."""

    def __init__(self, n_lost):
        self.n_lost, self.calls, self.forever = n_lost, 0, threading.Event()

    def run_js(self, script):
        self.calls += 1
        if self.calls <= self.n_lost:
            self.forever.wait()  # khong bao gio tra
        return json.dumps(RES)


def mkdrv(win):
    d = gb.PyWebViewDriver.__new__(gb.PyWebViewDriver)
    d.window, d._destroyed, d._title = win, False, "Google Translate - test"
    return d


def read_until(d, limit):
    t0 = time.monotonic()
    errs = []
    while time.monotonic() - t0 < limit:
        try:
            v = d.evaluate_js(gb._VERDICT_JS)
            return v, errs, time.monotonic() - t0
        except Exception as e:  # noqa: BLE001
            errs.append(type(e).__name__)
            if type(e).__name__ == "GoogleBrowserUnavailableError":
                return None, errs, time.monotonic() - t0
            time.sleep(0.05)
    return None, errs, None


box, dt = guarded(lambda: read_until(mkdrv(LostCbWin(1)), 8.0), 12)
v, errs, took = box.get("v", (None, [], None))
check("C-D12a 1 lan doc mat callback -> bo luong treo, doc lai duoc (khong ket den het gio)",
      isinstance(v, dict) and v.get("result") == "Xin chào" and took is not None and took < 4,
      f"v={v} errs={errs[:6]} took={took}")
box, dt = guarded(lambda: read_until(mkdrv(LostCbWin(99)), 15.0), 20)
v, errs, took = box.get("v", (None, [], None))
check("C-D12b doc treo mai -> bao cua so Google hong (GoogleBrowserUnavailableError), khong cho mu",
      errs and errs[-1] == "GoogleBrowserUnavailableError" and took is not None and took < 12,
      f"errs={errs[-4:]} took={took}")

from app import translator as T  # noqa: E402

calls = []


def fake_raw(self, text, src, dst, *a, **k):
    calls.append(text)
    self.last_provider = "google"
    return text


T.Translator.translate_raw = fake_raw
T.Translator._inter_request_delay = lambda self, p: 0
tr = T.Translator({"translate_mode": "online_only", "online_only": True, "medical_glossary": True, "tm_enabled": False})
for para in ("12, 34", "(3)", "1.25", "2–5 %"):
    calls.clear()
    out = tr.translate_paragraph(para, "en", "vi", specialty="medical")
    check(f"C-D12c '{para}' chi so -> KHONG gui Google, ban dich = goc", not calls and out == para, (calls, out))
calls.clear()
out = tr.translate_paragraph("Table 3", "en", "vi", specialty="medical")
check("C-D12d doan co chu -> van gui 1 lan", len(calls) == 1, (calls, out))
_groups = []


def fake_groups(self, groups, dst, label=""):
    _groups.append({k: list(v) for k, v in groups.items()})
    return 0, False


with patch.object(T.Translator, "_prefetch_groups", fake_groups), \
        patch.object(T.Translator, "_use_browser", lambda self: True, create=True):
    try:
        tr.prefetch_google(["10 mg/kg", "12, 34", "The patient takes the drug daily."], "en", "vi",
                           specialty="medical")
    except Exception as e:  # noqa: BLE001
        print("prefetch err", e)
_sent = [x for g in _groups for v in g.values() for x in v]
check("C-D12e lo gop ca trang: doan chi so/placeholder KHONG nam trong lo gui Google",
      _sent and not any(("__SD" in x and not any(c.isalpha() for c in x.replace("__SD", "").replace("__", "")))
                        or x.strip() in ("12, 34",) for x in _sent)
      and any("patient" in x for x in _sent), _sent)

# =================================================================== N5 (khong GUI)
print("== C-N5 ==", flush=True)
import docx  # noqa: E402

from app import office_fit as OF  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="sd-laneC-")


def mk_docx(path, paras):
    d = docx.Document()
    for t in paras:
        if isinstance(t, tuple):
            p = d.add_paragraph(t[0])
            for _ in range(t[1]):
                p.add_run().add_break()
            p.add_run(t[2])
        else:
            d.add_paragraph(t)
    d.save(path)


def same_ids(src, dst_path, texts):
    """ban 'dich' = CHINH file goc doi chu tung doan (giu nguyen w14:paraId nhu app ghi de run)."""
    from lxml import etree

    with zipfile.ZipFile(src) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    root = etree.fromstring(parts["word/document.xml"])
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    ps = list(root.iter(W + "p"))
    for p, new in zip(ps, texts):
        if new is None:
            continue
        ts = list(p.iter(W + "t"))
        if isinstance(new, tuple):  # (chu, so w:br them)
            new, nbr = new
            r = ts[-1].getparent() if ts else None
            for _ in range(nbr):
                if r is not None:
                    etree.SubElement(r, W + "br")
        for i, t in enumerate(ts):
            t.text = new if i == 0 else ""
    parts["word/document.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    with zipfile.ZipFile(dst_path, "w") as zo:
        for n, b in parts.items():
            zo.writestr(n, b)


_has_gap = hasattr(OF, "_docx_gap_check")
_src = os.path.join(_tmp, "goc.docx")
mk_docx(_src, ["The immune system protects the body.", ("Line one", 1, "Line two"), "", "Antibodies bind antigens."])
_cases = {
    "dung": ["Hệ miễn dịch bảo vệ cơ thể.", "Dòng một", None, "Kháng thể gắn kháng nguyên."],
    "rong": ["Hệ miễn dịch bảo vệ cơ thể.", "Dòng một", None, ""],
    "br": [("Hệ miễn dịch bảo vệ cơ thể.", 2), "Dòng một", None, "Kháng thể gắn kháng nguyên."],
}
_res = {}
for k, texts in _cases.items():
    p = os.path.join(_tmp, f"dich-{k}.docx")
    same_ids(_src, p, texts)
    rep = {"warnings": []}
    OF.selfcheck(_src, p, ".docx", rep)
    _res[k] = (rep.get("gap_check"), [w for w in rep["warnings"] if "Word:" in w])
check("C-N5a co bo tu kiem khoang trong Word", _has_gap)
check("C-N5b file dich dung (giu doan rong goc, giu ngat dong goc) -> 0 bao",
      _res["dung"][0] == {"empty": 0, "extra_br": 0, "skip": []} and not _res["dung"][1], _res["dung"])
check("C-N5c doan co chu thanh rong -> 1 dong Can soat", (_res["rong"][0] or {}).get("empty") == 1
      and any("đoạn trống" in w for w in _res["rong"][1]), _res["rong"])
check("C-N5d them ngat dong -> 1 dong Can soat", (_res["br"][0] or {}).get("extra_br") == 1
      and any("ngắt dòng" in w for w in _res["br"][1]), _res["br"])
with zipfile.ZipFile(os.path.join(_tmp, "dich-dung.docx")) as z1, zipfile.ZipFile(_src) as z0:
    pass
_before = open(os.path.join(_tmp, "dich-rong.docx"), "rb").read()
same_ids(_src, os.path.join(_tmp, "dich-rong2.docx"), _cases["rong"])
_b0 = open(os.path.join(_tmp, "dich-rong2.docx"), "rb").read()
OF.selfcheck(_src, os.path.join(_tmp, "dich-rong2.docx"), ".docx", {"warnings": []})
check("C-N5e tu kiem khoang trong CHI bao, khong sua file", open(os.path.join(_tmp, "dich-rong2.docx"), "rb").read() == _b0)

# =================================================================== GUI
print("== GUI ==", flush=True)
from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402

check("C-D1a tuy chon Word mac dinh = nhu cu", all(C.DEFAULT_SETTINGS.get(k) == v for k, v in (
    ("word_font", "Times New Roman"), ("word_font_size", 0), ("word_line_spacing", "default"),
    ("word_paper", "default"), ("word_glossary_table", False), ("word_dose_table", False)))
      if hasattr(C, "DEFAULT_SETTINGS") else False, getattr(C, "DEFAULT_SETTINGS", {}).get("word_font"))


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


P = [patch.object(T, "_google_translate", side_effect=lambda text, *a, **k: text),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
     patch.object(G.messagebox, "showerror", lambda *a, **k: None),
     patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)]
for p in P:
    p.start()
for nm in ("_open_report_dialog", "_open_layout_done_dialog", "_attn_notify", "_after_done_check"):
    if hasattr(G.App, nm):
        patch.object(G.App, nm, lambda *a, **k: None).start()
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi",
               "open_after": "none", "first_guide_done": True}, f)

_real_find = __import__("importlib.util").util.find_spec


def _no_paddle(name, *a, **k):
    if name in ("paddleocr", "easyocr"):
        return None
    return _real_find(name, *a, **k)


with patch("importlib.util.find_spec", _no_paddle):
    app = G.App()
app.update()
_vals = list(app.engine_combo.cget("values"))
check("C-N1a may khong co PaddleOCR/EasyOCR -> Cai dat chi liet ke Tu dong + Tesseract", len(_vals) == 2
      and not any("Paddle" in str(x) or "Easy" in str(x) for x in _vals), _vals)
check("C-N1b ham kiem goi co san", hasattr(G, "_ocr_pkg_present")
      and G._ocr_pkg_present("json") and not G._ocr_pkg_present("khong_co_goi_nay_xyz"))
check("C-N1c dong bao tieng Viet khi dot cu tro bo doc khong co", "bộ đọc" in app.t("log_engine_missing", e="EasyOCR")
      and "Tự động" in app.t("log_engine_missing", e="EasyOCR"), app.t("log_engine_missing", e="EasyOCR"))

# ---- D1 menu + Quen cho da sua
_labels = []
for nm in ("btn_word_flow_range", "btn_word_flow_chap", "btn_word_import", "btn_word_forget"):
    _labels.append(app.t(nm))
check("C-D1b 4 muc Word moi co nhan tieng Viet", all(x and not x.startswith("btn_") for x in _labels), _labels)


def _menu_labels(widget, acc):
    try:
        m = widget
        end = m.index("end")
        for i in range(0, (end or 0) + 1):
            try:
                acc.append(m.entrycget(i, "label"))
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass
    for ch in widget.winfo_children():
        _menu_labels(ch, acc)


_acc = []
_menu_labels(app, _acc)
check("C-D1c menu Xuat co 'Quen cac cho da sua' + 3 muc Word moi", all(x in _acc for x in _labels), [x for x in _labels if x not in _acc])
try:
    from app import word_extras as WX

    with open(WX._corr_path(), "w", encoding="utf-8") as f:
        json.dump({"pairs": {"a": {"src": "A", "mine": "B"}, "b": {"src": "C", "mine": "D"}}}, f)
    _log = []
    _ol = app.log
    app.log = lambda m, *a, **k: _log.append(str(m))
    with patch.object(G.messagebox, "askyesno", lambda *a, **k: False):
        app._forget_word_fixes()
    _kept = os.path.exists(WX._corr_path())
    with patch.object(G.messagebox, "askyesno", lambda *a, **k: True):
        app._forget_word_fixes()
    app.log = _ol
    check("C-D1d Quen: hoi truoc (Khong -> giu), Co -> xoa + nhat ky", _kept and not os.path.exists(WX._corr_path())
          and any("2" in x for x in _log), (_kept, _log))
except Exception as e:  # noqa: BLE001
    check("C-D1d Quen cho da sua", False, repr(e))

# ---- N10 / N10b
check("C-N10a overwrite luon False", app._current_options().get("overwrite") is False)
app.overwrite_var.set(True)
check("C-N10b ke ca bien cu = True van khong ghi de", app._current_options().get("overwrite") is False)
app.overwrite_var.set(False)
_acc2 = []


def _texts(w, acc):
    try:
        acc.append(str(w.cget("text")))
    except Exception:  # noqa: BLE001
        pass
    for ch in w.winfo_children():
        _texts(ch, acc)


_texts(app, _acc2)
check("C-N10c Cai dat khong con o 'Ghi de file da dich'", not any(app.t("chk_overwrite") == x for x in _acc2)
      if app.t("chk_overwrite") != "chk_overwrite" else True)
check("C-N10d co dong goi y OCR chi trong phien", any("lần mở ứng dụng này" in x for x in _acc2))
app.careful_var.set(True)
app.twocol_var.set(False)
app._persist_choices()
check("C-N10e Doc ky / 2 cot giu trong phien sau Luu", app.careful_var.get() is True and app.twocol_var.get() is False
      and app._current_options().get("ocr_careful") is True)
app.careful_var.set(False)
app.twocol_var.set(True)

# ---- N2 Dich thu voi danh sach lan
import fitz  # noqa: E402

_d = os.path.join(_tmp, "mix")
os.makedirs(_d, exist_ok=True)
_pdf = os.path.join(_d, "sach.pdf")
doc = fitz.open()
for i in range(5):
    doc.new_page().insert_text((72, 100), f"Page {i + 1}: The immune system protects the body.", fontsize=11)
doc.save(_pdf)
doc.close()
_dx = os.path.join(_d, "bai.docx")
mk_docx(_dx, ["The immune system protects the body."])
app.files = [_pdf, _dx]
app.file_statuses = {}
app._refresh_file_list()
_log = []
_ol = app.log
app.log = lambda m, *a, **k: (_log.append(str(m)), _ol(m, *a, **k))[1]
_seen = {}
_orig_start = G.App._start_job


def _spy_start(self, *a, **k):
    r = _orig_start(self, *a, **k)
    _seen["job_files"] = list(getattr(self, "_job_files", []) or [])
    return r


with patch.object(G.App, "_start_job", _spy_start):
    try:
        app._trial_start()
    except Exception as e:  # noqa: BLE001
        _seen["err"] = repr(e)
_t0 = time.time()
while time.time() - _t0 < 240:
    app.update()
    if not app._job_active():
        break
    time.sleep(0.1)
for _ in range(30):
    app.update()
    time.sleep(0.03)
app.log = _ol
_jf = [os.path.basename(x) for x in _seen.get("job_files", [])]
check("C-N2a Dich thu: CHI file PDF chay (Word khong chay trong dot thu)", _jf == ["sach.pdf"], (_jf, _seen.get("err")))
_i_start = next((i for i, x in enumerate(_log) if "Word/Excel/PowerPoint" in x or "không chạy" in x), None)
check("C-N2b bao ngay luc bat dau: file khac khong chay trong dot thu", _i_start is not None and _i_start < 5,
      _log[:8])
_vi_docs = [n for n in os.listdir(_d) if n.startswith("bai") and n != "bai.docx"]
check("C-N2c khong tao ban dich Word trong dot thu", not _vi_docs, _vi_docs)

# ---- D7: dot nang cap (tick) xong, trang ANH con 1 doan that bai -> dot anh dich lai -> CHI 1 thong bao, dung tong
print("== D7 ==", flush=True)
try:
    import time as _t
    _wait_job = getattr(app, "job_thread", None)
    for _ in range(300):
        if not app._gui_busy():
            break
        app.update()
        _t.sleep(0.05)
    _log7 = []
    _ol7 = app.log
    app.log = lambda m, *a, **k: _log7.append(str(m))
    app.translator.pending_offline_upgrades = lambda *a, **k: []
    app.translator.upgrade_offline_blocks = lambda cb, *a, **k: None
    app.settings["translate_mode"] = "online_ask"
    _img = {"source": os.path.join(_tmp, "hinh.png"), "page_in_file": 1, "page_no": 0, "trans": "cu", "offline": 0, "failed_paras": 1}
    _pdf = {"source": os.path.join(_tmp, "sach.pdf"), "page_in_file": 1, "page_no": 1, "trans": "cu", "offline": 0}
    app.pages = [_img, _pdf]

    def _tpd(p, opts):
        p["trans"] = "ban Google"
        p["offline"] = 0
        p["failed_paras"] = 0

    app._translate_page_data = _tpd
    app._tick_upgrade_before = 4          # dot nang cap vua dua 4 doan len Google (PDF), trang anh con 1 doan
    app._tick_upgraded = 0
    app._upgrade_reported = False
    app.job_stop.clear()
    _busy0 = app._gui_busy()
    _imgp0 = app._image_upgrade_pages()
    app._tick_upgrade_finish()
    _tick0 = getattr(app, "_tick_upgraded", None)
    app._pending_upgrade_tick()            # = lich _schedule_pending_upgrade(2.0) sau dot
    _th0 = getattr(app, "_image_upgrade_thread", None) is not None
    for _ in range(200):
        app.update()
        _t.sleep(0.02)
        _th7 = getattr(app, "_image_upgrade_thread", None)
        if _th7 is not None and not _th7.is_alive() and app.job_queue.empty():
            app.update()
            break
    for _ in range(20):
        app.update()
        _t.sleep(0.02)
    app.log = _ol7
    _n7 = [x for x in _log7 if "nâng cấp" in x.lower()]
    check("C-D7a dot nang cap + dot anh ngay sau -> dung 1 thong bao 'Da nang cap', tong 5", len(_n7) == 1 and "5" in _n7[0],
          (_n7, "busy", _busy0, app._gui_busy(), "imgpages", len(_imgp0), "tick", _tick0, "th", _th0, _log7[-6:]))
    # khong co trang anh cho -> bao ngay 1 lan (nhu cu)
    _log7.clear()
    app.log = lambda m, *a, **k: _log7.append(str(m))
    app.pages = [dict(_pdf)]
    app._tick_upgrade_before = 3
    app._upgrade_reported = False
    app._tick_upgrade_finish()
    app._pending_upgrade_tick()
    for _ in range(20):
        app.update()
        _t.sleep(0.02)
    app.log = _ol7
    _n7 = [x for x in _log7 if "nâng cấp" in x.lower()]
    check("C-D7b khong con trang anh -> 1 thong bao ngay, tong 3", len(_n7) == 1 and "3" in _n7[0], _n7)
except Exception as e:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    check("C-D7 nang cap 1 thong bao", False, repr(e))

try:
    app.destroy()
except Exception:  # noqa: BLE001
    pass
nf = sum(1 for _n, c in R if not c)
print(f"TONG {len(R) - nf}/{len(R)} PASS, {nf} FAIL", flush=True)
os._exit(1 if nf else 0)
