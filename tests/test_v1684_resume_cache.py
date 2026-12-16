"""1.6.8.4 lane A (dem 15/12, gate Roitt 73-88): dong app giua pha GHI, mo lai
bam Tiep tuc (thong bao hua "ghi file, khong dich lai") nhung pha ghi lai goi
Google 1 doan 784 ky tu (tach khac pha dich, khong co trong cache) + doc lai
Lens chu trong hinh (cached=False) -> dinh CAPTCHA. Nguyen nhan: resume pha
ghi khong cache-only; ket qua Lens hinh chi nho trong phien; doan bi kiem tra
loai tach cau / doan gan co khong co thuat ngu+co review khong duoc luu ben.

Sau sua:
- Resume pha ghi (phase="export") = cache-only Google + Lens: doan/hinh chua
  co ban dich da luu giu nguyen goc + vang + dem + bao, 0 lan goi.
- Ket qua Lens (hinh/trang) luu ben tren o theo khoa anh/trang -> mo lai app
  dung lai, khong doc lai.
- Doan tach cau (ke ca con cau giu goc) + doan gan co deu luu ben -> xuat lai
  trong pham vi reuse 0 lan goi.
- Doi dinh dang sau khi xong (reconcile) cung 0 Google/Lens (anh em).

GUI THAT, Google/Lens GIA dem lan goi, khong mang that (tripwire socket).
Chay tren PC: python tests/test_v1684_resume_cache.py
"""
import copy
import io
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

os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # Lens GIA trong file nay (tripwire mang van chan)
sys.path.insert(0, SRC)
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import history as H  # noqa: E402
from app import ocr_lens as OL  # noqa: E402
from app import picture_text as PX  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:600], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
NCALL = [0]
NLENS = [0]


def _gg(text, *a, **k):
    NCALL[0] += 1
    return SEP.join("GG: " + s for s in text.split(SEP))


def _font(px):
    for f in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def _label_png(text, size=(900, 260)):
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 20, 200, 200], outline=(0, 90, 160), width=6)
    d.text((240, 90), text, font=_font(44), fill=(0, 0, 0))
    bb = d.textbbox((240, 90), text, font=_font(44))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue(), bb


def _lens_reply(text, bb, size):
    W, Hh = size
    x0, y0, x1, y1 = bb
    toks = text.split()
    n = sum(len(t) + 1 for t in toks)
    x, words = x0, []
    for t in toks:
        w = (x1 - x0) * len(t) / n
        words.append({"text": t, "separator": " ", "geometry": {
            "center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / Hh,
            "width": w / W, "height": (y1 - y0) / Hh, "angle_deg": 0.0}})
        x += w + (x1 - x0) / n
    return {"detailed_blocks": [{"text": text, "lines": [{"text": text, "words": words}]}],
            "image_size": [W, Hh]}


PIC_TEXT = "Figure label"
_pic_png, _pic_bb = _label_png(PIC_TEXT)
_LENS_BY_SIZE = {(900, 260): _lens_reply(PIC_TEXT, _pic_bb, (900, 260))}


def _fake_lens(img, lang, timeout=None):
    NLENS[0] += 1
    r = _LENS_BY_SIZE.get(tuple(img.size))
    return copy.deepcopy(r) if r is not None else {"detailed_blocks": [],
                                                    "image_size": list(img.size)}


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


for p in (patch.object(T, "_google_translate", side_effect=_gg),
          patch.object(T.Translator, "_use_browser", lambda self: False),
          patch.object(OL, "fetch", _fake_lens),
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
OL.MIN_GAP_S = 0.0

_tess = ""
for _cand in (os.environ.get("SD_TESS") or "",
              r"C:\SachDichTest\v1683\tesseract\tesseract.exe",
              r"C:\Program Files\Tesseract-OCR\tesseract.exe",
              r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              shutil.which("tesseract") or ""):
    if _cand and os.path.isfile(_cand):
        _tess = _cand
        break
print("tesseract_path =", _tess or "(khong thay)", flush=True)
SETTINGS = {"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en",
            "dst_lang": "vi", "open_after": "none", "first_guide_done": True,
            "tesseract_path": _tess, "ocr_reader": "lens_only", "ocr_lens": True,
            "picture_text_redraw": True, "specialty": "general",
            "medical_glossary": False, "slow_pace_long_book": False,
            "bilingual": False, "export_reuse_flagged": True}
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump(SETTINGS, f)

# ---------- U1: Lens hinh ben tren o + cache-only khong goi Lens ----------
from app import imageprep  # noqa: E402

_rgb = imageprep.load_image(io.BytesIO(_pic_png))
_st = dict(SETTINGS)
_lines = PX.ocr_lines_checked(_rgb, "en", _st)
check("U1a Lens gia doc duoc chu trong hinh lan dau",
      NLENS[0] == 1 and any(PIC_TEXT in L["text"] for L in _lines),
      (NLENS[0], [L["text"] for L in _lines]))
OL.reset_state()
OL.MIN_GAP_S = 0.0
PX._MEMO.clear()
_lines2 = PX.ocr_lines_checked(_rgb, "en", _st)
check("U1b mo lai app (xoa nho phien): Lens hinh dung ban da luu, 0 lan goi moi",
      NLENS[0] == 1 and any(PIC_TEXT in L["text"] for L in _lines2),
      (NLENS[0], [L["text"] for L in _lines2]))
OL.reset_state()
OL.MIN_GAP_S = 0.0
PX._MEMO.clear()
_lines3 = PX.ocr_lines_checked(_rgb, "en", dict(_st, _cache_only=True))
check("U1c cache-only + hinh da doc: dung ban da luu, 0 lan goi Lens",
      NLENS[0] == 1 and any(PIC_TEXT in L["text"] for L in _lines3),
      (NLENS[0], [L["text"] for L in _lines3]))
_other_png, _other_bb = _label_png("Other caption", size=(800, 240))
_LENS_BY_SIZE[(800, 240)] = _lens_reply("Other caption", _other_bb, (800, 240))
try:
    PX.ocr_lines_checked(imageprep.load_image(io.BytesIO(_other_png)), "en",
                         dict(_st, _cache_only=True))
    _u1d = ("no-raise", NLENS[0])
except OL.LensPictureFailed as e:
    _u1d = (str(e), NLENS[0])
check("U1d cache-only + hinh chua doc: giu goc (LensPictureFailed), 0 lan goi Lens",
      _u1d[1] == 1 and "cache_only" in _u1d[0], _u1d)

# ---------- U2: doan tach cau con cau giu goc + doan gan co luu ben ----------
_DB = os.path.join(_isolate.ROOT, "resume_cache.db")
_tr = T.Translator({"translate_provider": "google", "translate_mode": "online_only",
                    "medical_glossary": False, "google_batch": False})
_tr.tm = T.TranslationMemory(_DB)
_U2CALL = [0]


def _fake_raw(text, src, dst):
    _U2CALL[0] += 1
    if "20" in text:
        return "[vi] " + text.replace("20", "").replace("  ", " ")
    return "[vi] " + text


_tr.translate_raw = _fake_raw
_para = "The dose is 10 mg for adults. The dose is 20 mg for children."
_out = _tr.translate_text(_para, "en", "vi", specialty="general")
check("U2a doan bi loai vi mat so: tach cau, cau loi giu goc",
      "10" in _out and "20 mg for children" in _out, _out)
_tr.tm.close()
_tr2 = T.Translator({"translate_provider": "google", "translate_mode": "online_only",
                     "medical_glossary": False, "google_batch": False})
_tr2.tm = T.TranslationMemory(_DB)
_tr2.translate_raw = _fake_raw
_n0 = _U2CALL[0]
try:
    with _tr2.reuse_flagged():
        _out2 = _tr2.translate_paragraph(_para, "en", "vi", specialty="general")
except RuntimeError as _e:
    _out2 = f"RAISE {_e}"
check("U2b xuat lai sau mo lai app: doan tach cau dung ban da luu, 0 lan goi Google",
      _U2CALL[0] == _n0 and _out2 == _out, (_U2CALL[0] - _n0, _out2, _out))
check("U2c co vang dat lai cho doan tach cau con cau giu goc",
      getattr(_tr2, "review_count", 0) >= 1, getattr(_tr2, "review_count", 0))
_para_f = "Flagged segment without term or review counters recorded here."
_tr2._flag_memo_put(_para_f, "[vi] flagged", "en", "vi", "general", None, False,
                    "google", 0, 0)
_fk = _tr2._flag_memo_key(_para_f, "en", "vi", "general", None, False, "google")
check("U2d doan gan co khong co thuat ngu/review van luu ben (khong gui lai)",
      _tr2.tm.flag_get(_fk) is not None, _tr2.tm.flag_get(_fk))
_tr2.tm.close()

# ---------- GUI: ghi lan 1 -> dong/mo -> resume pha ghi cache-only ----------
ROOT = tempfile.mkdtemp(prefix="sd-resume-cache-")
d = os.path.join(ROOT, "book")
os.makedirs(d)
src = os.path.join(d, "sach.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
pg.insert_text((72, 190), "Memory cells respond faster during a second infection.", fontsize=11)
pg.insert_image(fitz.Rect(72, 300, 472, 416), stream=_pic_png)
doc.save(src)
doc.close()

H.clear()
app = G.App()
LOG = []
_orig_log = app.log
app.log = lambda m, *a, **k: (LOG.append(str(m)), _orig_log(m, *a, **k))[1]


def wait_all(limit=240):
    t0 = time.time()
    while time.time() - t0 < limit:
        app.update()
        jt = getattr(app, "job_thread", None)
        lt = getattr(app, "_layout_thread", None)
        busy = (jt is not None and jt.is_alive()) or (lt is not None and lt.is_alive()) \
            or getattr(app, "_reconcile_busy", False)
        if not busy and time.time() - t0 > 2.0:
            break
        time.sleep(0.05)
    for _ in range(40):
        app.update()
        time.sleep(0.03)


try:
    G.set_out_format(app.settings, "pdf", kind="pdf")
    app.bilingual_var.set(False)
    app.settings["bilingual"] = False
    app.layout_var.set(True)
    app.files = [src]
    app._job_files = [src]
    app.pages = [{"source": src, "page_no": 0, "page_in_file": 0,
                  "orig": "The immune system protects the body against bacteria.",
                  "trans": "GG: x"}]
    app.file_statuses = {}
    app._job_ran = True
    app._job_ask_dir = None
    app._attn_batch = (1, 1, 0, 0)
    if hasattr(app, "_precheck_save"):
        app._precheck_save(resume=False)
    H.clear()
    _g0, _l0 = NCALL[0], NLENS[0]
    app._after_job_outputs()
    wait_all()
    check("R0 ghi lan 1 xong: co file PDF, Google gia da duoc goi (Lens co the dung ban da luu o U1)",
          os.path.exists(os.path.join(d, "sach-vi.pdf")) and NCALL[0] > _g0,
          (sorted(os.listdir(d)), NCALL[0] - _g0, NLENS[0] - _l0))

    # Mo phong doan tach khac/chua co ban dich da luu + dong/mo app:
    _tm = app.translator.tm
    with _tm._lock:
        _conn = _tm._ensure()
        _n_del = 0
        for _sql in ("DELETE FROM tm WHERE orig LIKE '%Memory cells%'",
                     "DELETE FROM ctx_mem WHERE trans LIKE '%Memory cells%'",
                     "DELETE FROM flag_mem WHERE data LIKE '%Memory cells%'"):
            _n_del += _conn.execute(_sql).rowcount
        _conn.commit()
    check("R0b mo phong duoc doan chua co ban dich da luu", _n_del > 0, _n_del)
    OL.reset_state()
    OL.MIN_GAP_S = 0.0
    PX._MEMO.clear()
    try:
        from app import ocr_engine as _OE

        _OE.memo_clear()
    except Exception:
        pass
    app.translator = T.Translator(app.settings)  # phien moi, cung DB cache tren o
    app._auto_exported = {}
    app._made = {}
    app._target_spec = {}
    app._spec_done = {}
    app.files = [src]
    app._job_files = [src]
    _state = {"version": 1, "files": [src], "phase": "export", "done": 1, "total": 1,
              "active": src,
              "opts": {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                       "medical_glossary": False, "glossary": {}, "page_range": ""},
              "pages": [{"source": src, "page_no": 0, "page_in_file": 0,
                         "orig": "The immune system protects the body against bacteria.",
                         "trans": "GG: x", "warnings": []}]}
    app._resume_state = _state
    _g1, _l1 = NCALL[0], NLENS[0]
    _log1 = len(LOG)
    _before = set(os.listdir(d))
    app._start_job(from_state=_state)
    wait_all()
    _new_pdfs = [f for f in sorted(set(os.listdir(d)) - _before) if f.endswith(".pdf")]
    check("R1 resume pha ghi: ghi duoc file PDF moi", bool(_new_pdfs),
          (sorted(os.listdir(d)), LOG[_log1:][-8:]))
    check("R2 resume pha ghi: 0 lan goi Google moi (doan chua co khong gui lai)",
          NCALL[0] == _g1, (_g1, NCALL[0], LOG[_log1:][-8:]))
    check("R3 resume pha ghi: 0 lan goi Lens moi (chu trong hinh dung ban da luu)",
          NLENS[0] == _l1, (_l1, NLENS[0]))
    _txt = ""
    if _new_pdfs:
        _doc = fitz.open(os.path.join(d, _new_pdfs[0]))
        _txt = "\n".join(p.get_text() for p in _doc)
        _n_annot = sum(len(list(p.annots() or [])) for p in _doc)
        _doc.close()
    else:
        _n_annot = 0
    check("R4 file resume giu ban dich da luu + doan chua co giu nguyen goc (khong mat chu)",
          "GG:" in _txt
          and any(_ln.strip().startswith("Memory cells respond faster")
                  for _ln in _txt.splitlines()), _txt[:500])
    _miss = int((app.translator.stats or {}).get("cache_only_miss") or 0)
    _kept_log = [x for x in LOG[_log1:] if "giữ nguyên" in x and "vàng" in x]
    check("R5 doan chua co duoc dem + bao ro giu goc + vang",
          _miss > 0 and bool(_kept_log), (_miss, _n_annot, LOG[_log1:][-8:]))

    # Anh em: doi dinh dang sau khi xong (reconcile) cung 0 Google/Lens
    OL.reset_state()
    OL.MIN_GAP_S = 0.0
    PX._MEMO.clear()
    _g2, _l2 = NCALL[0], NLENS[0]
    G.set_out_format(app.settings, "pdf_word", kind="pdf")
    app._reconcile_outputs()
    wait_all()
    check("R6 doi PDF -> PDF + Word sau khi xong: lam them duoc file Word",
          os.path.exists(os.path.join(d, "sach-vi.docx")), sorted(os.listdir(d)))
    check("R7 lam them dang file: 0 lan goi Google/Lens moi",
          NCALL[0] == _g2 and NLENS[0] == _l2,
          ((_g2, NCALL[0]), (_l2, NLENS[0])))
finally:
    try:
        app.destroy()
    except Exception:
        pass

_ok = sum(1 for _n, _v in R if _v)
print(f"PASSED {_ok}/{len(R)}", flush=True)
sys.exit(0 if _ok == len(R) else 1)
