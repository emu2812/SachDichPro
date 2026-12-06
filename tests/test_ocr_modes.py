"""1.6.8 - 3 CHE DO OCR tren DUONG DICH THAT (user 2026-12-04 09:32 "OCR chỉ bằng Lens thôi; OCR offline thì bằng
máy; OCR khi có mạng là Lens, khi mất mạng là máy và có mạng thì OCR Lens tiếp" + 09:34 "Mặc định là chỉ Lens").
Bo sung test_lens_reader (ham ocr_lens / ocr_page) bang file PDF SCAN that + translate_pdf_layout THAT +
online_policy.PendingUpgrades / upgrade_job THAT. Chi 2 ham GUI MANG duoc thay: ocr_lens.fetch (ban tra loi Lens dung
tu Tesseract tren CHINH anh Lens nhan, doi 1 tu de biet chu den tu Lens) va translator._google_translate.
  A  Tu dong + Lens mat mang -> trang doc bang MAY (co chu, dich xong), report ocr_lens_pending_pages=[1],
     pending_blocks >= 1, viec duoc GHI cho doc lai; co thong bao (khong im lang).
  B  Tu dong, Lens van loi khi nang cap -> upgrade_job thu Lens nhe (probe) -> bo qua 'lens_down', KHONG OCR/dich lai,
     file ket qua KHONG doi 1 byte.
  C  Tu dong, Lens dung lai -> upgrade_job DOC LAI trang bang Lens, dich lai, thay file: chu Lens ('LENSFIX') co trong
     ban dich, viec duoc xoa khoi danh sach cho.
  D  Chi may -> 0 lan gui Lens, ket qua = bo doc trong may.
  E  Che do dich (3) "Chỉ dịch offline" + OCR Chi Lens -> 0 lan gui Lens (OCR theo may), khong cho.
  F  Chi Lens + Lens mat mang + user bam Dung khi dang cho -> LensWaitStopped thoat dot, KHONG tao file ket qua, KHONG
     dung chu may lang le.
  G  Chi Lens + Lens doc duoc -> chu trang = chu Lens ('LENSFIX'), ocr_by_pages = lens.
Chay: OMP_THREAD_LIMIT=1 python tests/test_ocr_modes.py ; SD_SRC=<cay cu> -> phai FAIL."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _pcpaths as _PP  # noqa: E402  V168-NEXT-1 (d): duong dan VM + PC
import tempfile
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
os.environ.pop("SACHDICH_TEST_NO_LENS", None)
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
from app import ocr_lens as OL  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:500], flush=True)


HAS_MODES = hasattr(config, "apply_ocr_reader")
FONT = _PP.font("DejaVuSans.ttf")
LINES = ["The patient blood pressure was measured.", "Laboratory results were normal today."]


def make_scan_pdf(path):
    """1 trang PDF chi co ANH (scan gia 200 dpi, chu den tren giay trang) - khong co lop chu."""
    W, H = 1654, 2339  # A4 @200 dpi
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 46)
    y = 300
    for t in LINES:
        d.text((180, y), t, font=f, fill=(0, 0, 0))
        y += 110
    p = path + ".png"
    im.save(p)
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pg.rect, filename=p)
    doc.save(path)
    doc.close()


def lens_reply_from(img):
    """Ban tra loi kieu chrome-lens-py dung tu Tesseract tren CHINH anh Lens nhan; 'measured' -> 'LENSFIX' de biet
    chu cuoi den tu Lens (khong phai bo doc trong may)."""
    import pytesseract

    tcmd = config.find_tesseract(dict(config.DEFAULT_SETTINGS))
    if tcmd:
        pytesseract.pytesseract.tesseract_cmd = tcmd
    W, H = img.size
    dd = pytesseract.image_to_data(img, lang="eng", output_type=pytesseract.Output.DICT)
    rows = {}
    for i, t in enumerate(dd["text"]):
        t = (t or "").strip()
        if not t or float(dd["conf"][i]) < 0:
            continue
        k = (dd["block_num"][i], dd["par_num"][i], dd["line_num"][i])
        rows.setdefault(k, []).append((t, dd["left"][i], dd["top"][i], dd["width"][i], dd["height"][i]))
    blocks = []
    for k in sorted(rows):
        words = []
        for t, x, y, w, h in rows[k]:
            if t.startswith("measured"):
                t = "LENSFIX" + t[len("measured"):]
            words.append({"text": t, "separator": " ", "geometry": {"center_x": (x + w / 2) / W, "center_y": (y + h / 2) / H,
                                                                     "width": w / W, "height": h / H, "angle_deg": 0.0}})
        txt = " ".join(w["text"] for w in words)
        blocks.append({"text": txt, "lines": [{"text": txt, "words": words}]})
    return {"detailed_blocks": blocks, "image_size": [W, H]}


class Lens:
    def __init__(self):
        self.n, self.down = 0, False

    def __call__(self, img, lang, timeout=None):
        self.n += 1
        if self.down:
            raise OL.LensUnavailable("network", "mat mang (gia)")
        if img.size[0] < 300:  # probe (anh 'OK' nho)
            return {"detailed_blocks": [], "image_size": list(img.size)}
        return lens_reply_from(img)


LENS = Lens()
OL.fetch = LENS
OL.MIN_GAP_S = 0.0
SENT = []


def google(text, src, dst):
    SENT.append(text)
    return "VI: " + text


def mk_tr(tmode="online_only"):
    s = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
         "specialty": "general", "libretranslate_url": ""}
    config.apply_translate_mode(s, tmode)
    return T.Translator(settings=s, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))


PATCHES = [patch.object(T, "_google_translate", side_effect=google),
           patch.object(T.Translator, "_use_browser", lambda self: False),
           patch.object(T.time, "sleep", lambda s: None)]
for _p in PATCHES:
    _p.start()


def opts_for(reader, tmode="online_only"):
    s = dict(config.load_settings())  # MAC DINH THAT (thu muc du lieu tam cua _isolate)
    s.update({"src_lang": "en", "dst_lang": "vi", "overwrite": True, "bilingual": False, "specialty": "general",
              "ocr": True})
    config.apply_translate_mode(s, tmode)
    if HAS_MODES:
        config.apply_ocr_reader(s, reader)
    else:
        s["ocr_lens"] = reader != "machine"
    return s


def pdf_text(p):
    d = fitz.open(p)
    t = "\n".join(pg.get_text() for pg in d)
    d.close()
    return t


def rb(p):
    with open(p, "rb") as f:
        return f.read()


WORK = tempfile.mkdtemp(prefix="ocrmodes ")
SRCP = os.path.join(WORK, "scan.pdf")
make_scan_pdf(SRCP)
TESS = config.find_tesseract(dict(config.DEFAULT_SETTINGS))
check("0 can Tesseract tren may test", bool(TESS), TESS)
d0 = config.load_settings()
check("0 mac dinh that: OCR 'Chi Lens'", HAS_MODES and config.ocr_reader_of(d0) == "lens_only",
      (d0.get("ocr_reader"), d0.get("ocr_lens")))

# ------------------------------------------------------------------ A: Tu dong + mat mang -> may + cho doc lai
OL.reset_state()
LENS.n, LENS.down = 0, True
SENT.clear()
OUTA = os.path.join(WORK, "scan_vi.pdf")
tr = mk_tr()
repA = PT.translate_pdf_layout(SRCP, OUTA, tr, opts_for("auto"), TESS)
txtA = pdf_text(OUTA) if os.path.exists(OUTA) else ""
check("A1 Tu dong + mat mang: file ket qua co, trang duoc dich (doc bang may)", "VI:" in txtA or any("patient" in s.lower()
      for s in SENT), (repA.get("status"), SENT[:3]))
check("A2 Lens da duoc thu (khong bo qua Lens)", LENS.n >= 1, LENS.n)
check("A3 report ocr_lens_pending_pages == [1]", repA.get("ocr_lens_pending_pages") == [1], repA.get("ocr_lens_pending_pages"))
check("A4 pending_blocks(report) >= 1 (viec cho doc lai bang Lens)", OP.pending_blocks(repA) >= 1, OP.pending_blocks(repA))
check("A5 co thong bao Tu dong -> may (khong im lang)", any("Google Lens" in w for w in repA.get("warnings") or []),
      (repA.get("warnings") or [])[-5:])
check("A6 chu trang la chu MAY (khong co LENSFIX)", "LENSFIX" not in txtA and not any("LENSFIX" in s for s in SENT), SENT)
store = OP.PendingUpgrades()
for j in store.list():
    store.remove(j["key"])
store.record(SRCP, OUTA, opts_for("auto"), repA, mode="online_only")
jobs = [j for j in store.list() if j["dst"] == os.path.abspath(OUTA)]
check("A7 viec duoc GHI cho doc lai (ocr_lens_pending = 1)", len(jobs) == 1 and int(jobs[0].get("ocr_lens_pending") or 0) == 1,
      jobs)

# ------------------------------------------------------------------ B: nang cap khi Lens VAN loi -> khong dong vao
if jobs:
    before = rb(OUTA)
    LENS.n = 0
    SENT.clear()
    nB, repB = OP.upgrade_job(tr, jobs[0], TESS)
    check("B1 Lens van loi -> bo qua 'lens_down' (khong OCR/dich lai)", nB == 0 and (repB or {}).get("upgrade_skip") ==
          "lens_down" and not SENT, (nB, repB, SENT[:2]))
    check("B2 file ket qua KHONG doi 1 byte", rb(OUTA) == before)
    check("B3 chi gui 1 anh thu nho (probe)", LENS.n == 1, LENS.n)

# ------------------------------------------------------------------ C: Lens dung lai -> doc lai bang Lens + dich lai
if jobs:
    OL.reset_state()
    LENS.n, LENS.down = 0, False
    SENT.clear()
    nC, repC = OP.upgrade_job(tr, jobs[0], TESS)
    txtC = pdf_text(OUTA)
    check("C1 Lens dung lai -> nang cap chay, file duoc thay", nC > 0 and isinstance(repC, dict), (nC, repC if not
          isinstance(repC, dict) else {k: repC.get(k) for k in ("status", "upgrade_skip", "ocr_lens_pending_pages")}))
    check("C2 trang DOC LAI bang Lens: chu Lens 'LENSFIX' duoc gui di dich", any("LENSFIX" in s for s in SENT), SENT[:4])
    check("C3 ban dich moi co chu Lens trong file", "LENSFIX" in txtC, txtC[:300])
    check("C4 khong con trang cho doc lai", not (repC or {}).get("ocr_lens_pending_pages"),
          (repC or {}).get("ocr_lens_pending_pages"))

# ------------------------------------------------------------------ D: Chi may
OL.reset_state()
LENS.n, LENS.down = 0, False
SENT.clear()
OUTD = os.path.join(WORK, "scan_machine_vi.pdf")
repD = PT.translate_pdf_layout(SRCP, OUTD, mk_tr(), opts_for("machine"), TESS)
check("D1 Chi may: 0 lan gui Lens", LENS.n == 0, LENS.n)
check("D2 Chi may: trang van duoc dich (bo doc trong may)", any("patient" in s.lower() for s in SENT), SENT[:3])
check("D3 Chi may: khong co trang cho doc lai", not repD.get("ocr_lens_pending_pages"), repD.get("ocr_lens_pending_pages"))

# ------------------------------------------------------------------ E: che do dich (3) + Chi Lens -> khong mang
OL.reset_state()
LENS.n = 0
OUTE = os.path.join(WORK, "scan_off3_vi.pdf")
try:
    with patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
            patch.object(T, "_argos_translate", side_effect=lambda text, s, d, terms=None: "[OFF] " + text):
        repE = PT.translate_pdf_layout(SRCP, OUTE, mk_tr("offline_only"), opts_for("lens_only", "offline_only"), TESS)
    errE = None
except Exception as e:  # noqa: BLE001
    repE, errE = {}, repr(e)
check("E1 dich (3) Chi offline + OCR Chi Lens: 0 lan gui Lens, khong cho", LENS.n == 0 and errE is None, (LENS.n, errE))

# ------------------------------------------------------------------ F: Chi Lens + mat mang + bam Dung
OL.reset_state()
LENS.n, LENS.down = 0, True
SENT.clear()
OUTF = os.path.join(WORK, "scan_lensonly_stop_vi.pdf")
WAITS = []
if hasattr(OL, "set_wait_hooks"):  # cay cu khong co -> F FAIL (khong vo test)
    OL.set_wait_hooks(should_stop=lambda: len(WAITS) >= 1, on_wait=lambda info: WAITS.append(info), on_ok=None)
got = None
try:
    PT.translate_pdf_layout(SRCP, OUTF, mk_tr(), opts_for("lens_only"), TESS)
except Exception as e:  # noqa: BLE001
    got = type(e).__name__
finally:
    if hasattr(OL, "set_wait_hooks"):
        OL.set_wait_hooks()
check("F1 Chi Lens + mat mang: CHO (co thong bao cho)", len(WAITS) >= 1 and "Google Lens" in str(WAITS[0].get("message")),
      WAITS[:1])
check("F2 bam Dung khi cho -> LensWaitStopped thoat dot", got == "LensWaitStopped", got)
check("F3 khong tao file ket qua, khong gui chu may di dich", not os.path.exists(OUTF) and not SENT, (os.path.exists(OUTF), SENT))

# ------------------------------------------------------------------ G: Chi Lens + Lens doc duoc
OL.reset_state()
LENS.n, LENS.down = 0, False
SENT.clear()
OUTG = os.path.join(WORK, "scan_lensonly_vi.pdf")
repG = PT.translate_pdf_layout(SRCP, OUTG, mk_tr(), opts_for("lens_only"), TESS)
check("G1 Chi Lens: chu trang = chu Lens ('LENSFIX' gui di dich)", any("LENSFIX" in s for s in SENT), SENT[:3])
check("G2 Chi Lens: ocr_by_pages = lens", (repG.get("ocr_by_pages") or {}).get(1) == "lens", repG.get("ocr_by_pages"))

for _p in PATCHES:
    _p.stop()
ok = sum(1 for _, o in R if o)
print(f"PASSED {ok}/{len(R)}" if ok == len(R) else f"FAILED {len(R) - ok}/{len(R)}")
sys.exit(0 if ok == len(R) else 1)
