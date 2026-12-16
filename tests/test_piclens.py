"""PICLENS + PICLENS-2 (1.6.8; user 2026-12-04 08:47 "Đồng ý, cho Lens đọc cả hình trong file"): chu TRONG ANH (Word/Excel/
PowerPoint/PDF) doc NHU TRANG SCAN: Tesseract nhieu cach doc + bo phieu + phan xu dau thanh (ocr_engine.ocr_tesseract),
cac lop chi-to-vang, Google Lens (luat B1), Q90, luat to vang trang scan. HAM THAT: picture_text.ocr_lines_checked /
redraw, office.translate_office, ocr_lens.apply_lens/merge (chi ham GUI MANG ocr_lens.fetch duoc thay bang ban tra loi
ghi san - khong co mang that).
  A  Loi that VM 04/12: nhan ro 44 px "Tủy ..." doc thanh "Tuy" KHONG vang -> nay dong do VANG (Lens tat).
  B  Che do "Chi Lens" (mac dinh 1.6.8, user 09:32/09:34): Lens doc "Tủy xương" -> chu anh = DUNG chu Lens; ban dich
     nhan chu Lens. May doc khac (vd 'Tuy') -> chu Lens VANG neu may kha chac (PICLENS-2, chi danh dau).
  C  Chi Lens: so/lieu khac nhau (may 5 mg vs Lens 5 mcg) va chu Hy Lap (may IL-1B vs Lens IL-1β) -> GIU CHU LENS
     (khong tron chu may - B1 cu da bo) + VANG.
  D  Dong chi Lens doc o MEP anh -> giu (anh khong co dau/chan trang); trang scan (picture=False) van loc nhu cu.
  E  Lens tra 'khong co chu' tren anh co chu -> khong tinh la loi (khong tam ngung Lens); dong chu that may thay ->
     GIU NGUYEN net goc + VANG (keep_orig, khong dich chu may) + 1 thong bao cho ca file (PICLENS-2).
  F  "Tu dong": Lens bi chan -> ket qua trong may + 1 thong bao cho ca file (vi/en/fr) - khong im lang.
     "Chi Lens": Lens mat mang -> CHO + thong bao; bam Dung -> LensWaitStopped (F5).
  G  Moi anh gui Lens 1 LAN (anh lap lai / doc lai luc du phong -> dung lai).
  H  Mac dinh that (load_settings: ocr_lens True, Chi online) -> Word: Lens duoc goi; che do (3) Chi offline -> 0 lan;
     ocr_lens False -> 0 lan.
  I  PDF N-B: dong co tu bi bo phieu ha tin cay (vang) KHONG bi bo qua im lang (truoc: chu goc o lai, khong vang).
  J  Dong chu ro "Tuyến ức" KHONG bi mat vi lop mo/dau thanh ha tin cay (bat duoc khi lam).
Chay: OMP_THREAD_LIMIT=1 python tests/test_piclens.py ; SD_SRC=<cay truoc PICLENS> -> phai FAIL."""
import copy
import io
import os
import sys
import tempfile
import zipfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # bo test NAY thu Lens (mang that van bi thay bang ban ghi san)
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import imageprep  # noqa: E402
from app import ocr_lens as OL  # noqa: E402
from app import picture_text as PX  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def font(px):
    for f in (FONT, "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default()


def label(lines, size=(900, 260), y0=50, step=90, px=44):
    """PNG nhan + vong tron (hinh ve) -> (png, [(chu, khung px)]) - khung = khung muc that cua chu da ve."""
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.ellipse([20, 20, 200, 200], outline=(0, 90, 160), width=6)
    gt, y = [], y0
    for t in lines:
        d.text((240, y), t, font=font(px), fill=(0, 0, 0))
        gt.append((t, d.textbbox((240, y), t, font=font(px))))
        y += step
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue(), gt


def reply(gt, W, H):
    """Ban tra loi 'detailed' kieu chrome-lens-py cho cac dong (chu, khung px) - nhu test_lens_reader.mk_reply."""
    blocks = []
    for text, (x0, y0, x1, y1) in gt:
        toks = text.split()
        n = sum(len(t) + 1 for t in toks)
        x, words = x0, []
        for t in toks:
            w = (x1 - x0) * len(t) / n
            words.append({"text": t, "separator": " ", "geometry": {
                "center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / H, "width": w / W, "height": (y1 - y0) / H,
                "angle_deg": 0.0}})
            x += w + (x1 - x0) / n
        blocks.append({"text": text, "lines": [{"text": text, "words": words}]})
    return {"detailed_blocks": blocks, "image_size": [W, H]}


class FakeLens:
    """Thay ocr_lens.fetch (ham GUI MANG duy nhat): tra ban ghi san theo kich thuoc anh; dem so lan goi."""

    def __init__(self):
        self.n, self.by_size, self.exc = 0, {}, None

    def __call__(self, img, lang, timeout=None):
        self.n += 1
        if self.exc is not None:
            raise self.exc
        r = self.by_size.get(tuple(img.size))
        return copy.deepcopy(r) if r is not None else {"detailed_blocks": [], "image_size": list(img.size)}


FAKE = FakeLens()
OL.fetch = FAKE
OL.MIN_GAP_S = 0.0
ON = {"ocr_lens": True, "translate_mode": "online_only", "online_only": True, "offline_only": False}


def fresh():
    OL.reset_state()
    # Lane A 15/12: ban Lens tho luu ben tren o (lens_raw) - kich ban mo phong
    # Lens doi hanh vi tren CUNG anh phai xoa ban da luu (nhu nut xoa nho Lens),
    # khong thi dung lai ban cu la dung thiet ke moi.
    if hasattr(OL, "disk_cache_clear"):
        OL.disk_cache_clear()
    OL.MIN_GAP_S = 0.0
    PX._MEMO.clear() if hasattr(PX, "_MEMO") else None
    if hasattr(PX, "drain_warnings"):
        PX.drain_warnings()
    FAKE.n, FAKE.exc = 0, None


def rgb_of(png):
    return imageprep.load_image(io.BytesIO(png))


def lines_of(png, src="vi", settings=None):
    fn = getattr(PX, "ocr_lines_checked", None)
    if fn is None:
        return [dict(L, doubt=None) for L in PX.ocr_lines(rgb_of(png))]
    return fn(rgb_of(png), src, settings if settings is not None else {})


def find(ls, needle):
    return next((L for L in ls if needle.lower() in L["text"].lower()), None)


# ================================================================ A: loi that "Tủy" -> "Tuy" khong vang
fresh()
PNG_A, GT_A = label(["Tủy xương", "Tuyến ức"])
la = lines_of(PNG_A, "vi", {})
LA = find(la, "xương") or find(la, "xuong")
check("A1 dong 'Tủy xương' doc ra (khong mat dong)", LA is not None, [L["text"] for L in la])
check("A2 Lens tat: dong doc sai 'Tuy' -> VANG (doubt) theo luat trang scan",
      LA is not None and (LA["text"].startswith("Tủy") or LA.get("doubt") is True), LA and (LA["text"], LA.get("doubt")))
check("A3 Lens tat: 0 lan gui Lens", FAKE.n == 0, FAKE.n)
LJ = find(la, "Tuyến") or find(la, "Tuyen")
check("J1 dong ro 'Tuyến ức' KHONG bi mat (lop mo/dau thanh ha tin cay khong bien no thanh 'rac')", LJ is not None,
      [L["text"] for L in la])

# ================================================================ B: Lens doc dung -> dung chu Lens + vang
fresh()
W, H = rgb_of(PNG_A).size
FAKE.by_size[(W, H)] = reply(GT_A, W, H)
lb = lines_of(PNG_A, "vi", ON)
LB = find(lb, "xương")
check("B1 Lens bat: gui Lens dung 1 lan", FAKE.n == 1, FAKE.n)
check("B2 chu Lens 'Tủy xương' duoc dung", LB is not None and LB["text"] == "Tủy xương", [L["text"] for L in lb])
check("B3 chu anh = DUNG chu Lens (khong con chu may 'Tuy')", LB is not None and "Tuy " not in LB["text"] + " ",
      LB and LB["text"])
check("B4 dong Lens co doc -> danh dau 'lens'", LB is not None and LB.get("lens") is True)
# ban dich nhan chu Lens (duong ve that)
SEEN = []


def tl(t):
    SEEN.append(t)
    return {"Tủy xương": "Bone marrow", "Tuyến ức": "Thymus"}.get(t, "[en] " + t)


fresh()
FAKE.by_size[(W, H)] = reply(GT_A, W, H)
try:
    newb, info = PX.redraw(PNG_A, tl, None, dst="en", src="vi", settings=ON)
except TypeError:  # cay truoc PICLENS: redraw khong nhan src/settings (khong doc Lens)
    newb, info = PX.redraw(PNG_A, tl, None, dst="en")
check("B5 redraw: ban dich nhan chu Lens 'Tủy xương'", "Tủy xương" in SEEN, SEEN)
check("B6 redraw: anh duoc ve lai bang ban dich chu Lens (may doc 'Tuy' tin cay 40 < 60 -> khong vang them: chu Lens "
      "dung, khong co tin hieu nghi du manh)", newb is not None and isinstance(info, dict) and info.get("lines", 0) >= 1,
      info)

# ================================================================ C: bao ve B1 (so/lieu, Hy Lap)
fresh()
PNG_C, GT_C = label(["Dose 5 mg/kg", "IL-1β receptor"], size=(1000, 260))
Wc, Hc = rgb_of(PNG_C).size
FAKE.by_size[(Wc, Hc)] = reply([("Dose 5 mcg/kg", GT_C[0][1]), ("IL-1β receptor", GT_C[1][1])], Wc, Hc)
lc = lines_of(PNG_C, "en", ON)
LC1, LC2 = find(lc, "dose"), find(lc, "receptor")
check("C1 Chi Lens: lieu khac nhau -> GIU chu Lens 'mcg' (khong tron chu may)", LC1 is not None and "mcg" in LC1["text"],
      LC1 and LC1["text"])
check("C2 lieu khac nhau -> dong VANG", LC1 is not None and LC1.get("doubt") is True, LC1)
check("C3 Chi Lens: Hy Lap (Lens 'IL-1β') -> GIU chu Lens",
      LC2 is not None and "β" in LC2["text"], LC2 and LC2["text"])
check("C4 Hy Lap -> dong VANG", LC2 is not None and LC2.get("doubt") is True, LC2)

# ================================================================ D: dong chi Lens doc o mep anh
fresh()
res = {"blocks": [{"text": "Antigen receptor", "bbox": (240, 120, 640, 165), "conf": 95,
                   "words": [{"text": "Antigen", "conf": 95.0}, {"text": "receptor", "conf": 95.0}]}],
       "text": "Antigen receptor", "low_conf_words": [], "low_sticky": [], "warnings": []}
rep = reply([("Antigen receptor", (240, 120, 640, 165)), ("Figure 3", (10, 2, 120, 20))], 900, 260)
r1 = copy.deepcopy(res)
try:
    OL.merge(r1, OL.parse_lines(rep, 900, 260), page_size=(900, 260), picture=True)
    d_ok = any(b.get("lens_only") and "Figure" in b["text"] for b in r1["blocks"])
except TypeError as e:
    d_ok = False
check("D1 anh: dong chi Lens doc o MEP tren duoc GIU (khong coi la tieu de trang)", d_ok, [b["text"] for b in r1["blocks"]])

# ================================================================ E: Lens 'khong co chu' tren anh co chu
fresh()
FAKE.by_size[(W, H)] = {"detailed_blocks": [], "image_size": [W, H]}
le = lines_of(PNG_A, "vi", ON)
check("E1 Lens tra rong tren anh: khong tinh la loi (khong tam ngung Lens)", OL._STATE["fails"] == 0 and
      OL._STATE["paused_until"] == 0.0, dict(OL._STATE))
# 1.6.8.3 (user 2026-12-11 10:08 "chi len la moi len doc"): Chi Lens KHONG chay bo doc may -> Lens tra rong thi app
# KHONG co dong chu nao (khong tu doan dong bang Tesseract); hinh giu nguyen nhu goc (gioi han Lens da neu).
check("E2 Chi Lens, Lens khong doc chu nao -> KHONG co dong do may doc (0 dong, khong Tesseract)",
      le == [], [(L["text"], L.get("doubt"), L.get("keep_orig")) for L in le])
check("E3 khong co thong bao 'Lens loi' cho anh tra rong",
      not getattr(PX, "lens_stats", lambda: {"fb": {"x": 1}})()["fb"])
_dw = PX.drain_warnings() if hasattr(PX, "drain_warnings") else []
check("E4 khong co thong bao nhac 'bo doc trong may' o Chi Lens (thong bao dung su that)",
      not any("bộ đọc trong máy" in w for w in _dw), _dw)
fresh()
FAKE.by_size[(W, H)] = {"detailed_blocks": [], "image_size": [W, H]}
SEEN.clear()
try:
    nbE, infoE = PX.redraw(PNG_A, tl, None, dst="en", src="vi", settings=ON)
except TypeError:
    nbE, infoE = PX.redraw(PNG_A, tl, None, dst="en")
check("E5 redraw Chi Lens, Lens rong: KHONG dich bang chu may, hinh KHONG ve lai (giu nguyen goc)",
      not SEEN and nbE is None, (SEEN, infoE if not isinstance(infoE, dict) else {k: infoE.get(k) for k in ("lines", "kept_lines", "yellow")}))

# ================================================================ F/G/H: duong Word that
import docx  # noqa: E402
from docx.shared import Inches  # noqa: E402

from app import office as O  # noqa: E402

PNG_F, GT_F = label(["Bone marrow", "Thymus gland"])
Wf, Hf = rgb_of(PNG_F).size


def build_docx(path, pngs):
    d = docx.Document()
    d.add_paragraph("The figure shows the organs.")
    for p in pngs:
        d.add_picture(io.BytesIO(p), width=Inches(5))
        d.add_paragraph("Caption text.")
    d.save(path)


MAP = {"The figure shows the organs.": "Hình cho thấy các cơ quan.", "Caption text.": "Chú thích.",
       "Bone marrow": "Tủy xương", "Thymus gland": "Tuyến ức"}


def make_tr():
    st = {"translate_provider": "google", "translate_delay": 0, "google_batch": False, "medical_glossary": False,
          "specialty": "general", "libretranslate_url": "", "offline_only": False, "offline_fallback_policy": "wait",
          "translate_mode": "online_only"}
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))

    def raw(text, src, dst):
        tr.last_provider = "google"
        return MAP.get(text.strip(), "[vi] " + text)

    tr.translate_raw = raw
    tr._online_possible = lambda: True
    return tr


def run_docx(settings_over, pngs, name):
    d0 = tempfile.mkdtemp()
    src, dst = os.path.join(d0, name + ".docx"), os.path.join(d0, name + "_vi.docx")
    build_docx(src, pngs)
    s = C.load_settings()  # MAC DINH THAT (thu muc du lieu tam cua _isolate)
    s.update(settings_over)
    s.update({"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"})
    rep = O.translate_office(src, dst, make_tr(), s)
    return rep, dst


fresh()
FAKE.by_size[(Wf, Hf)] = reply(GT_F, Wf, Hf)
d = C.load_settings()
check("H0 mac dinh that: ocr_lens True, picture_text_redraw True", d.get("ocr_lens") is True and
      d.get("picture_text_redraw") is True, (d.get("ocr_lens"), d.get("picture_text_redraw")))
rep_h, out_h = run_docx({}, [PNG_F, PNG_F], "h_default")
check("H1 mac dinh that (Chi online): Word -> Lens DUOC goi", FAKE.n >= 1, FAKE.n)
check("G1 2 anh GIONG nhau trong 1 file -> gui Lens dung 1 lan", FAKE.n == 1, FAKE.n)
check("H2 anh duoc ve lai", int(rep_h.get("pictures_redrawn", 0) or 0) >= 1, rep_h.get("pictures_redrawn"))
fresh()
FAKE.by_size[(Wf, Hf)] = reply(GT_F, Wf, Hf)
run_docx({"translate_mode": "offline_only", "offline_only": True, "online_only": False}, [PNG_F], "h_off3")
check("H3 che do (3) Chi offline: 0 lan gui Lens", FAKE.n == 0, FAKE.n)
fresh()
FAKE.by_size[(Wf, Hf)] = reply(GT_F, Wf, Hf)
run_docx({"ocr_lens": False}, [PNG_F], "h_lensoff")
check("H4 tat 'ocr_lens': 0 lan gui Lens", FAKE.n == 0, FAKE.n)
check("H5 mac dinh that: che do OCR = 'Chi Lens'", getattr(C, "ocr_reader_of", lambda s: None)(d) == "lens_only",
      (d.get("ocr_reader"), d.get("ocr_lens")))
fresh()
FAKE.by_size[(Wf, Hf)] = reply(GT_F, Wf, Hf)
run_docx({"ocr_reader": "machine", "ocr_lens": False}, [PNG_F], "h_machine")
check("H6 che do OCR 'Chi may': 0 lan gui Lens", FAKE.n == 0, FAKE.n)

fresh()
FAKE.exc = OL.LensUnavailable("blocked", "429 (gia)")
# 3 che do OCR: file-level du phong (bo doc trong may + 1 thong bao) la cua che do "Tu dong"; "Chi Lens" CHO mang (F5).
rep_f, _ = run_docx({"ocr_reader": "auto"}, [PNG_F], "f_blocked")
ws = rep_f.get("warnings") or []
fb = [w for w in ws if "Google Lens tạm không dùng được" in w and "ảnh" in w and "«Tự động»" not in w]
check("F1 Lens bi chan -> anh van duoc ve (bo doc trong may)", int(rep_f.get("pictures_redrawn", 0) or 0) >= 1,
      rep_f.get("pictures_redrawn"))
check("F2 Lens bi chan -> 1 thong bao cho ca file (khong im lang)", len(fb) == 1, ws[-6:])
check("F2b Tu dong: 1 thong bao 'se doc lai bang Lens khi dung lai duoc'", sum("«Tự động»" in w for w in ws) == 1, ws[-6:])
try:
    from app import warn_i18n as W_

    en = W_.for_user(fb[0], "en") if fb else ""
    fr = W_.for_user(fb[0], "fr") if fb else ""
except Exception as e:  # noqa: BLE001
    en, fr = "", str(e)
check("F3 thong bao co ban en/fr", en.startswith("Google Lens was temporarily unavailable") and
      fr.startswith("Google Lens était"), (en[:60], fr[:60]))

fresh()
FAKE.exc = OL.LensUnavailable("network", "mat mang (gia)")
_W5 = []
if hasattr(OL, "set_wait_hooks"):
    OL.set_wait_hooks(should_stop=lambda: len(_W5) >= 1, on_wait=lambda info: _W5.append(info), on_ok=None)
_g5 = None
try:
    run_docx({}, [PNG_F], "f_lensonly")
except Exception as e:  # noqa: BLE001
    _g5 = type(e).__name__
finally:
    if hasattr(OL, "set_wait_hooks"):
        OL.set_wait_hooks()
check("F5 Chi Lens (mac dinh) + mat mang khi doc anh trong Word -> CHO (co thong bao), bam Dung -> LensWaitStopped "
      "(khong lang le dung bo doc trong may)", _W5 and _g5 == "LensWaitStopped", (_W5[:1], _g5))

# ================================================================ I: PDF N-B - dong co tu vang khong bi bo im lang
import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

fresh()
PNG_I, GT_I = label(["Tủy sống chủ động"], size=(900, 200))
pdfp = os.path.join(tempfile.mkdtemp(), "nb.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 72), "Vector body text on the page.", fontsize=11)
pg.insert_image(fitz.Rect(72, 120, 72 + 400, 120 + 400 * 200 / 900), stream=PNG_I)
doc.save(pdfp)
doc.close()
doc = fitz.open(pdfp)
pg = doc[0]
TL_SEEN = []


class TrI:
    last_needs_review = False
    last_was_offline = False


def _tone(*a, **k):
    pass


orig_t1 = P._translate_one


def fake_one(translator, t, src, dst, gl, sp, report, key):
    TL_SEEN.append(t)
    return "Active spinal cord" if "sống" in t else "[en] " + t


P._translate_one = fake_one
report = {"warnings": []}
try:
    n = P._redraw_pdf_pictures(pg, TrI(), {"src_lang": "vi", "dst_lang": "en", "glossary": {}, "specialty": "general"},
                               report, 0, {})
finally:
    P._translate_one = orig_t1
hit = [t for t in TL_SEEN if "sống" in t]
check("I1 PDF: dong nhan co tu bo phieu ha tin cay (vang) VAN duoc xu ly (truoc PICLENS: bo qua, chu goc o lai)",
      bool(hit), (TL_SEEN, report.get("flags")))
yel = int(report.get("pic_doubt_lines", 0) or 0) > 0 or "pic_kept" in str(report.get("flags"))
check("I2 PDF: dong do co khung VANG (pic_doubt/pic_kept)", yel, {k: report.get(k) for k in ("pic_doubt_lines", "flags")})

ok = sum(1 for _, o in R if o)
print(f"PASSED {ok}/{len(R)}" if ok == len(R) else f"FAILED {len(R) - ok}/{len(R)}")
sys.exit(0 if ok == len(R) else 1)
