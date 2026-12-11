"""1.6.8.3 LANE A - che do THUAN (user 2026-12-11 10:08 "chỉ len là mỗi len đọc thôi chứ, chỉ google dịch là mỗi google
dịch thôi"; 10:12 "đừng có gọi thử ... nữa, việc ai thì người đó làm") + M1/M2/M3 + X4 + N4a.
KHONG gui gi len Google / Lens: Lens = ham gia (Fetch), mang ngoai bi _isolate chan.

  E  engine_plan 1.6.8.3: luon Lens + Google, backup mac dinh False; khoa che do cu bi bo qua.
  T  trang scan Chi Lens qua ocr_engine.ocr_page THAT: 0 lan Tesseract (ocr_tesseract / tess_run / available_engines /
     pytesseract / tien trinh tesseract), chu = DUNG chu Lens, 2 cot doc trai roi phai, dong vat ranh cot bi tach.
  B  Lens tra la -> giu anh goc ca trang (failed_regions toan trang) + 0 chu may + 0 Tesseract, Lens chi goi 1 lan.
  Q  Quet nhanh Chi Lens: Lens hong -> KHONG goi bo doc may.
  P  chu trong hinh Chi Lens (picture_text.ocr_lines_checked): 0 Tesseract, dong = chu Lens; Lens hong -> LensPictureFailed.
  O  Chi online: translate_paragraph khong mo pham vi offline_mt; check_providers khong do argos; vong provider khong goi argos.
  N  M3: ban giu goc "SEVENTH EDITION"/"CLINICAL IMMUNOLOGY" (src auto, ca trang nhan vi) -> tu that -> vang kept;
     luat ten rieng khong doi.
  K  X1: khoa memo Chi Lens khong phu thuoc duong Tesseract.
  D  N4a: _progress_detail goi detail; cb cu 2 doi so -> goi lai khong detail; ngoai le khac noi len.
  F  M1: _scan_figures giu anh bia tran le (mau, phu >= 97 % trang).
  A  X4: audit_layout_pdf bo qua trang da kiem (skip_pages).
Chay:  python tests/test_v1683_laneA.py  -> "PASSED n/m"
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # Lens = ham gia trong file nay (tripwire mang van chan)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import copy  # noqa: E402
import subprocess  # noqa: E402

from PIL import Image, ImageDraw  # noqa: E402

from app import config  # noqa: E402
from app import ocr_engine as OE  # noqa: E402
from app import ocr_lens as L  # noqa: E402

RES = []
_ORIG_AE = OE.available_engines  # truoc khi gai bay thay the


def check(name, cond, info=""):
    RES.append((name, bool(cond)))
    print(("OK   " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))


ON = {"ocr_lens": True, "ocr_reader": "lens_only", "translate_mode": "online_only", "online_only": True,
      "offline_only": False, "ocr_two_column": True}


# ---------------------------------------------------------------- tripwire Tesseract
TESS = {"n": 0, "where": []}


def _hit(where):
    def f(*a, **k):
        TESS["n"] += 1
        TESS["where"].append(where)
        raise RuntimeError("tripwire: Tesseract bi goi o che do Chi Lens (" + where + ")")
    return f


_orig_popen = subprocess.Popen


class _Popen(_orig_popen):
    def __init__(self, args, *a, **k):
        s = " ".join(map(str, args)) if isinstance(args, (list, tuple)) else str(args)
        if "tesseract" in s.lower():
            TESS["n"] += 1
            TESS["where"].append("Popen")
            raise RuntimeError("tripwire: tien trinh tesseract")
        super().__init__(args, *a, **k)


def arm_tripwire():
    subprocess.Popen = _Popen
    for n in ("ocr_tesseract", "tess_run", "available_engines", "_tess_words", "_tess_tsv_argv", "_tess_tsv_default"):
        if hasattr(OE, n):
            setattr(OE, n, _hit("ocr_engine." + n))
    try:
        import pytesseract

        for n in ("image_to_data", "image_to_string", "image_to_osd", "get_tesseract_version"):
            setattr(pytesseract, n, _hit("pytesseract." + n))
        pytesseract.pytesseract.run_tesseract = _hit("pytesseract.run_tesseract")
    except Exception:  # noqa: BLE001
        pass


class Fetch:
    def __init__(self, reply=None, exc=None):
        self.n, self.reply, self.exc = 0, reply, exc

    def __call__(self, img, lang, *a, **k):
        self.n += 1
        if self.exc is not None:
            raise self.exc
        return copy.deepcopy(self.reply)


def mk_reply(lines, W, H):
    """lines: [(text, (x0,y0,x1,y1))] px -> dict 'detailed' nhu chrome-lens-py."""
    blocks = []
    for text, (x0, y0, x1, y1) in lines:
        toks = text.split()
        n = sum(len(t) + 1 for t in toks)
        x, words = x0, []
        for t in toks:
            w = (x1 - x0) * len(t) / n
            words.append({"text": t, "separator": " ", "geometry": {"center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / H,
                                                                   "width": w / W, "height": (y1 - y0) / H, "angle_deg": 0.0}})
            x += w + (x1 - x0) / n
        blocks.append({"text": text, "lines": [{"text": text, "words": words}]})
    return {"detailed_blocks": blocks, "image_size": [W, H]}


def two_col_page():
    """Trang 1200x1600: 2 cot chu (vach den gia lam dong chu) -> cot diem anh thay 2 cot."""
    W, H = 1200, 1600
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    left, right = [], []
    for i in range(12):
        y = 200 + i * 90
        d.rectangle([100, y, 540, y + 30], fill="black")
        d.rectangle([660, y, 1100, y + 30], fill="black")
        left.append((f"Left column line {i} alpha", (100, y, 540, y + 30)))
        right.append((f"Right column line {i} beta", (660, y, 1100, y + 30)))
    # Lens tra dong PHAI truoc dong TRAI (thu tu Lens khong dang tin) - app phai sap theo cot
    return im, right + left, (W, H)


def reset_lens():
    L.reset_state()
    L.MIN_GAP_S = 0.0
    config._OCR_READER_LIVE[0] = None


# ---------------------------------------------------------------- E
def test_engine_plan():
    from app import engine_plan as EP

    p = EP.plan(ON)
    check("E mac dinh: ocr lens, mt google, backup False, needs_tesseract False",
          p["ocr"] == "lens" and p["mt"] == "google" and p["backup"] is False and p["needs_tesseract"] is False, p)
    p = EP.plan(dict(ON, ocr_reader="machine"))
    check("E khoa cu ocr_reader=machine bi BO QUA (engine van Lens)", p["ocr"] == "lens" and not p["needs_tesseract"], p)
    p = EP.plan(dict(ON, translate_mode="offline_only", online_only=False, offline_only=True))
    check("E khoa cu Chi offline bi BO QUA (mt google, khong conflict)", p["mt"] == "google" and p["conflict"] is None, p)
    p = EP.plan({"ocr_lens": False})
    check("E ocr_lens=False TUONG MINH (tu kiem) -> machine", p["ocr"] == "machine" and p["needs_tesseract"], p)
    check("E google_only + lens_only", EP.google_only(ON) and EP.lens_only(ON))


# ---------------------------------------------------------------- T
def test_scan_lens_only():
    arm_tripwire()
    reset_lens()
    im, lines, (W, H) = two_col_page()
    # 1 dong VAT ranh cot (dong tieu de bang ca 2 cot nhung chu tach o giua)
    f = Fetch(mk_reply(lines, W, H))
    L.fetch = f
    TESS["n"] = 0
    TESS["where"].clear()
    res = OE.ocr_page(im, "en", dict(ON))
    texts = [b.get("text") for b in res.get("blocks") or []]
    check("T 0 lan Tesseract o Chi Lens (trang scan)", TESS["n"] == 0, TESS["where"][:5])
    check("T Lens goi dung 1 lan", f.n == 1, f.n)
    want = {t for t, _ in lines}
    got = set(texts)
    check("T chu = DUNG chu Lens (khong them / doi)", got == want, sorted(got ^ want)[:4])
    li = [i for i, t in enumerate(texts) if t.startswith("Left")]
    ri = [i for i, t in enumerate(texts) if t.startswith("Right")]
    check("T 2 cot: het cot trai roi moi den cot phai", li and ri and max(li) < min(ri), (li[:3], ri[:3]))
    ll = res.get("lens_layout") or {}
    check("T lens_layout ghi cot/so dong (do duoc o cong PC)", ll.get("lines") == len(lines) and len(ll.get("cols") or []) == 2, ll)
    check("T engine lens, khong failed_regions", res.get("ocr_by") == "lens" or res.get("engine") == "lens", res.get("engine"))
    # tach dong vat ranh cot
    ln = {"text": "aaa bbb", "box": (100, 10, 1100, 40),
          "words": [{"text": "aaa", "box": (100, 10, 500, 40)}, {"text": "bbb", "box": (700, 10, 1100, 40)}]}
    parts = L.split_cross_gutter(ln, [(0, 600), (600, 1200)])
    check("T dong vat ranh cot -> 2 doan theo cot", len(parts) == 2 and parts[0]["column"] == 0 and parts[1]["column"] == 1
          and all(p.get("cross_split") for p in parts), parts)


# ---------------------------------------------------------------- W
def test_no_warm():
    """user 11:13: Chi Lens -> khong khoi dong am / do bo doc may."""
    arm_tripwire()
    TESS["n"] = 0
    t = OE.prewarm_async("ja", delay=0, settings=dict(ON))
    check("W Chi Lens: prewarm_async khong chay (RapidOCR)", t is None, t)
    eng = OE._offline_ocr_allowed(dict(ON))
    check("W Chi Lens: _offline_ocr_allowed False", eng is False, eng)
    check("W ocr_lens=False tuong minh: _offline_ocr_allowed True", OE._offline_ocr_allowed({"ocr_lens": False}) is True)
    check("W khoa cu ocr_reader=machine: _offline_ocr_allowed False",
          OE._offline_ocr_allowed(dict(ON, ocr_reader="machine")) is False)
    import inspect

    TESS["n"] = 0
    got = _ORIG_AE(None, settings=dict(ON))  # pytesseract da bi gai bay: neu do -> dem
    check("W available_engines(settings=Chi Lens) -> [] va 0 lan do Tesseract", got == [] and TESS["n"] == 0, (got, TESS["where"][:3]))


# ---------------------------------------------------------------- B
def test_bad_reply():
    arm_tripwire()
    reset_lens()
    im, _lines, _ = two_col_page()
    f = Fetch(reply="khong phai dict")
    L.fetch = f
    TESS["n"] = 0
    res = OE.ocr_page(im.copy().resize((1199, 1600)), "en", dict(ON))  # kich thuoc khac -> khong trung memo
    fr = res.get("failed_regions") or []
    check("B Lens tra la -> 0 chu may", not (res.get("blocks") or []) and not (res.get("text") or "").strip(), res.get("text"))
    check("B giu anh goc ca trang (failed_regions toan trang)", len(fr) >= 1, fr)
    check("B 0 lan Tesseract", TESS["n"] == 0, TESS["where"][:5])
    check("B Lens khong thu lai cung dau vao (1 lan)", f.n == 1, f.n)


# ---------------------------------------------------------------- Q
def test_quick_page():
    reset_lens()
    im, _l, _ = two_col_page()
    called = {"m": 0}

    def machine(st):
        called["m"] += 1
        return {"blocks": [], "text": "MAY"}

    out = L.quick_page(im, "en", dict(ON), machine, fetcher=Fetch(reply=None))
    check("Q Quet nhanh Chi Lens: Lens hong -> khong goi bo doc may", called["m"] == 0, called)
    check("Q co canh bao Lens khong doc duoc", any("Lens" in str(w) for w in out.get("warnings") or []), out.get("warnings"))


# ---------------------------------------------------------------- P
def test_picture():
    arm_tripwire()
    reset_lens()
    from app import picture_text as PT

    im = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(im).rectangle([20, 40, 380, 70], fill="black")
    L.fetch = Fetch(mk_reply([("Helper T cell", (20, 40, 380, 70))], 400, 200))
    TESS["n"] = 0
    out = PT.ocr_lines_checked(im, "en", dict(ON))
    check("P chu trong hinh Chi Lens: 0 Tesseract", TESS["n"] == 0, TESS["where"][:5])
    check("P dong = chu Lens", [x["text"] for x in out or []] == ["Helper T cell"], out)
    reset_lens()
    im2 = im.copy()
    ImageDraw.Draw(im2).rectangle([20, 120, 200, 150], fill="black")
    L.fetch = Fetch(reply="la")
    raised = None
    try:
        PT.ocr_lines_checked(im2, "en", dict(ON))
    except Exception as e:  # noqa: BLE001
        raised = type(e).__name__
    check("P Lens hong -> LensPictureFailed (lop tren giu hinh goc + vang)", raised == "LensPictureFailed", raised)
    check("P van 0 Tesseract khi Lens hong", TESS["n"] == 0, TESS["where"][:5])


# ---------------------------------------------------------------- O
def test_online_only():
    from app import offline_mt
    from app import translator as T

    tr = T.Translator(settings=dict(ON))
    seen = {"scope": 0, "calls": []}
    orig = getattr(offline_mt, "origin_scope", None)

    def bad_scope(*a, **k):
        seen["scope"] += 1
        return orig(*a, **k)

    offline_mt.origin_scope = bad_scope
    tr._translate_paragraph_out = lambda para, src, dst, glossary, specialty: "Xin chao"
    try:
        tr.translate_paragraph("Hello", "en", "vi")
    except Exception as e:  # noqa: BLE001
        print("  (translate_paragraph:", type(e).__name__, e, ")")
    offline_mt.origin_scope = orig
    check("O Chi online: khong mo pham vi offline_mt", seen["scope"] == 0, seen)

    def rec(provider, text, src, dst):
        seen["calls"].append(provider)
        return "Tim bom mau."

    tr2 = T.Translator(settings=dict(ON))
    tr2._call_provider = rec
    try:
        tr2.check_providers()
    except Exception as e:  # noqa: BLE001
        print("  (check_providers:", type(e).__name__, e, ")")
    check("O Chi online: check_providers khong do argos", "argos" not in seen["calls"], seen["calls"])


# ---------------------------------------------------------------- N
def test_names_kept():
    from app import pdf_translate as PTR
    from app import translator as T

    check("N ten nguoi van la ten (khong hoi quy test_fix44 T5)", T._looks_like_names("JOHN A. SMITH | MARY P. JONES"))
    old = PTR._C2_SRC_HINT[0]
    try:
        PTR._C2_SRC_HINT[0] = "en"
        r1 = PTR._same_block_has_word("CLINICAL", "auto")
        PTR._C2_SRC_HINT[0] = "vi"  # bia 2pdf: dong dau tieng Viet -> trang nhan la vi
        r2 = PTR._same_block_has_word("SEVENTH EDITION", "auto")
        r3 = PTR._same_block_has_word("CLINICAL IMMUNOLOGY", "auto")
        PTR._C2_SRC_HINT[0] = None
        r4 = PTR._same_block_has_word("DNA UV", "auto")
    finally:
        PTR._C2_SRC_HINT[0] = old
    check("N 'CLINICAL' (src auto, trang en) la tu that -> vang kept", bool(r1), r1)
    check("N 'SEVENTH EDITION' tren trang nhan vi (tron ngon ngu) -> van la tu that -> vang", bool(r2), r2)
    check("N 'CLINICAL IMMUNOLOGY' trang vi -> vang", bool(r3), r3)
    check("N viet tat 'DNA UV' khong phai tu that (khong vang thua)", not r4, r4)


# ---------------------------------------------------------------- K
def test_memo_key():
    import tempfile

    im = Image.new("RGB", (100, 100), "white")
    fp = os.path.join(tempfile.mkdtemp(), "x.pdf")
    open(fp, "wb").write(b"%PDF-1.4 test")
    with L.page_key((fp, 0)):
        k1 = OE._memo_key(im, "en", dict(ON), r"C:\a\tesseract.exe")
        k2 = OE._memo_key(im, "en", dict(ON), None)
    check("K Chi Lens: khoa memo khong phu thuoc duong Tesseract", k1 is not None and k1 == k2, (k1, k2))


# ---------------------------------------------------------------- D
def test_progress_detail():
    from app import pdf_translate as PTR

    got = []
    PTR._progress_detail(lambda d, t, detail=None: got.append((d, t, detail)), 1, 5, "pic", 2, 7)
    check("D cb moi nhan detail", got == [(1, 5, {"step": "pic", "i": 2, "n": 7})], got)
    old = []
    PTR._progress_detail(lambda d, t: old.append((d, t)), 3, 5, "save")
    check("D cb cu 2 doi so -> goi lai khong detail", old == [(3, 5)], old)

    class Cancelled(Exception):
        pass

    def cancel(d, t, detail=None):
        raise Cancelled()

    ok = False
    try:
        PTR._progress_detail(cancel, 1, 2, "pic", 1, 1)
    except Cancelled:
        ok = True
    check("D ngoai le huy tu cb noi len (khong nuot)", ok)


# ---------------------------------------------------------------- F
def test_scan_cover_figure():
    from app import para_record as PR

    W, H = 612, 792
    im = Image.new("RGB", (W * 2, H * 2), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.rectangle([4, 4, W * 2 - 5, H * 2 - 5], fill=(120, 170, 220))  # anh bia mau xanh tran le
    d.rectangle([200, 300, 1000, 400], fill=(255, 255, 255))
    figs = PR._scan_figures(im, [], W, H, [])
    check("F anh bia tran le (mau) duoc giu trong Word", len(figs) >= 1, figs)


# ---------------------------------------------------------------- A
def test_audit_skip():
    import inspect

    from app import output_audit as OA

    check("A audit_layout_pdf co skip_pages", "skip_pages" in inspect.signature(OA.audit_layout_pdf).parameters)
    import fitz
    import tempfile

    t = tempfile.mkdtemp()
    p = os.path.join(t, "a.pdf")
    doc = fitz.open()
    for _ in range(3):
        doc.new_page().insert_text((72, 72), "Hello world")
    doc.save(p)
    doc.close()
    r = OA.audit_layout_pdf(p, p, skip_pages={0, 1})
    check("A bo qua trang da kiem (2/3), van kiem so trang", r["stats"].get("pages_skipped_checked") == 2 and r["ok"], r)


if __name__ == "__main__":
    sel = sys.argv[1:]
    for name, fn in [("E", test_engine_plan), ("T", test_scan_lens_only), ("W", test_no_warm), ("B", test_bad_reply), ("Q", test_quick_page),
                     ("P", test_picture), ("O", test_online_only), ("N", test_names_kept), ("K", test_memo_key),
                     ("D", test_progress_detail), ("F", test_scan_cover_figure), ("A", test_audit_skip)]:
        if sel and name not in sel:
            continue
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{name} chay khong loi", False, f"{type(e).__name__}: {e}")
    ok = sum(1 for _, c in RES if c)
    print(f"PASSED {ok}/{len(RES)}")
    sys.exit(0 if ok == len(RES) else 1)
