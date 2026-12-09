"""MEM (G11): RAM sach dai - test NHE (40 trang, OCR gia) cho suite thuong.

Goc loi (do that MEM/REPORT_MEM.md): file dich `out = fitz.open()` nam TRON
trong RAM - moi trang chen vao (anh scan goc + mieng va + font) o lai den luc
save cuoi -> RAM tang tuyen tinh theo dung luong sach. Sua: pdf_translate.
_SpillDoc ghi tam ra dia moi SPILL_EVERY trang (saveIncr) roi mo lai tu file.

Test (OCR thay bang ket qua gia -> khong can Tesseract; duong overlay/inpaint
that van chay; translator Google gia):
  L1  KHONG spill: RAM trang 10->30 tang >= 50% du lieu anh 20 trang (chung
      minh phep do bat duoc loi cu).
  L2  CO spill: RAM trang 10->30 tang <= 25% du lieu anh.
  L3  2 ban (spill / khong) giong het: so trang, pixel 30 dpi + get_text moi trang.
  L4  khong con file .part; bao cao co mem_spills.
  L5  spill loi (saveIncr nem loi) -> van xong du 40 trang, ghi mem_spill_error.
python tests/test_mem_leak_short.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glob
import io
import re
import shutil
import tempfile

import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fitz  # noqa: E402
import psutil  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config as C  # noqa: E402
from app import ocr_engine as OE  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import scan_rules as SR  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


_MAP = str.maketrans({"a": "á", "e": "ề", "o": "ơ", "u": "ư", "i": "ị", "d": "đ"})


class _FakeBrowser:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None, wait_timeout=None, **k):
        return re.sub(
            r"__\w+?__|[a-z]+",
            lambda m: m.group(0) if m.group(0).startswith("__") else m.group(0).translate(_MAP),
            text,
        )

    def is_open(self):
        return True

    def show(self):
        return True

    def cancel(self):
        return True

    def close(self):
        return True


N = int(os.environ.get("MEM_TEST_PAGES", "40"))
WP, HP = 1654, 2339  # 200 dpi (anh lon -> du lieu trang vuot xa nhieu RSS)
_ft = _isolate.find_test_font()
_font = ImageFont.truetype(_ft, 22) if _ft else None
LINES = ["Heart failure affects the left ventricle.", "Treatment starts with beta-blockers."]
CHILD = os.environ.get("MEM_TEST_CHILD")  # moi bien the chay trong 1 tien trinh RIENG
# HARDEN kiem cho trong truoc khi dich (~0.6 GB cho sach thu nay): /tmp nho (tmpfs) -> dung thu muc nha.
_base = tempfile.gettempdir()
if shutil.disk_usage(_base).free < 2 * 2**30:
    _base = os.path.dirname(
        os.path.abspath(__file__)
    )  # thu muc tests/ (o dia that; HOME bi _isolate dua vao /tmp)
work = os.environ.get("MEM_TEST_WORK") or tempfile.mkdtemp(prefix="sachdich_memtest_", dir=_base)
if not os.environ.get("MEM_TEST_WORK"):
    # Don thu muc tam ca khi test hong/bi ngat giua chung (truoc day sot ~95 MB trong tests/).
    import atexit  # noqa: E402

    atexit.register(shutil.rmtree, work, True)
src = os.path.join(work, "book.pdf")
d = fitz.open() if not CHILD else None
img_bytes = []
for k in range(N if not CHILD else 0):
    im = Image.effect_noise((WP, HP), 18 + k % 5).convert("RGB")
    dr = ImageDraw.Draw(im)
    dr.rectangle((80, 120, 1100, 300), fill=(245, 245, 240))
    for j, t in enumerate(LINES):
        dr.text((100, 150 + j * 60), t, fill=(10, 10, 10), font=_font)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    img_bytes.append(len(buf.getvalue()))
    d.new_page(width=595, height=842).insert_image(fitz.Rect(0, 0, 595, 842), stream=buf.getvalue())
if not CHILD:
    d.save(src)
    d.close()
    data_20_40 = sum(img_bytes[10:30]) / 2**20
    print(f"sach thu: {N} trang, anh trang 11-30 = {data_20_40:.1f} MB")


def _fake_ocr(img, src_lang, settings, tesseract_cmd=None, progress=None):
    s = img.size[0] / WP
    dr = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    blocks = []
    for j, t in enumerate(LINES):
        bb = dr.textbbox((100, 150 + j * 60), t, font=_font)
        blocks.append({"text": t, "bbox": [v * s for v in bb], "conf": 96, "lang": "en"})
    return {"blocks": blocks, "text": "\n".join(LINES), "warnings": [], "low_conf_words": []}


def run(dst, spill=True, break_incr=False):
    st = dict(C.load_settings())
    st.update({"translate_delay": 0.0, "glossary": {}, "ocr_layout_model": False, "ocr_dpi": 150})
    tr = T.Translator(
        st,
        tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")),
        browser_client_factory=_FakeBrowser,
    )
    tr._browser_unavailable = False
    rss = {}
    proc = psutil.Process()

    try:
        import ctypes

        _trim = ctypes.CDLL("libc.so.6").malloc_trim
    except Exception:  # noqa: BLE001
        _trim = None

    def prog(i, n):
        if i in (10, 20, 30, 40):
            if _trim:
                _trim(0)  # tra bo nho da free ve OS -> RSS = bo nho con giu that
            _mi = proc.memory_info()
            # PC 2026-12-09 (final/final_x 4/5): tren Windows .rss = working set, OS cat (trim) khi may thieu RAM
            # -> ban KHONG spill van thay RAM 'giam' (118->99 MB) -> L1 (phep do tu kiem) sai. Windows: dung
            # .private (commit, khong bi trim) = bo nho tien trinh giu that. Linux: rss + malloc_trim nhu cu.
            rss[i] = (getattr(_mi, "private", None) or _mi.rss) / 2**20

    saved = (OE.ocr_page, P.SPILL_EVERY, fitz.Document.saveIncr, SR.page_rule_mask)
    OE.ocr_page = _fake_ocr
    # nen nhieu ngau nhien: page_rule_mask (_filter O(so manh x so diem anh)) mat ~50 s/trang
    # tren VM -> tat trong test RAM nay (khong lien quan bo nho; xem REPORT_MEM).
    SR.page_rule_mask = lambda img, blocks: None
    # spill moi 10 trang trong test (app: SPILL_EVERY=20) -> 3 lan: save + 2 saveIncr
    P.SPILL_EVERY = 10 if spill else 10**9
    if break_incr:

        def _boom(self, *a, **k):
            raise RuntimeError("o dia day (gia)")

        fitz.Document.saveIncr = _boom
    try:
        rep = P.translate_pdf_layout(
            src,
            dst,
            tr,
            {**st, "src_lang": "en", "dst_lang": "vi", "overwrite": True},
            tesseract_cmd="tesseract",
            progress=prog,
        )
    finally:
        OE.ocr_page, P.SPILL_EVERY, fitz.Document.saveIncr, SR.page_rule_mask = saved
    return rep, rss


if CHILD:
    import json

    _dst = {"nospill": "a_nospill.pdf", "spill": "b_spill.pdf", "break": "c_break.pdf"}[CHILD]
    _rep, _rss = run(
        os.path.join(work, _dst), spill=CHILD != "nospill", break_incr=CHILD == "break"
    )
    _keep = ("translated_blocks", "mem_spills", "mem_spill_error")
    print("MEMRESULT " + json.dumps({"rep": {k: _rep.get(k) for k in _keep}, "rss": _rss}))
    sys.exit(0)


def _child(kind):
    import json
    import subprocess

    env = dict(os.environ, MEM_TEST_CHILD=kind, MEM_TEST_WORK=work)
    r = subprocess.run(
        [sys.executable, "-W", "ignore", os.path.abspath(__file__)],
        env=env,
        capture_output=True,
        text=True,
        timeout=1500,
    )
    line = [x for x in r.stdout.splitlines() if x.startswith("MEMRESULT ")]
    if not line:
        print(r.stdout[-2000:], r.stderr[-2000:])
        return {}, {}
    res = json.loads(line[-1][10:])
    return res["rep"], {int(k): v for k, v in res["rss"].items()}


out_a = os.path.join(work, "a_nospill.pdf")
out_b = os.path.join(work, "b_spill.pdf")
rep_a, rss_a = _child("nospill")
rep_b, rss_b = _child("spill")
# so sanh tai cac moc spill (trang 10 -> 30; trang 40 la trang cuoi, luu that ngay sau do)
ga, gb = rss_a[30] - rss_a[10], rss_b[30] - rss_b[10]
print(
    "RSS khong spill:",
    {k: round(v) for k, v in rss_a.items()},
    " co spill:",
    {k: round(v) for k, v in rss_b.items()},
)
check(
    "L1 khong spill: RAM 10->30 tang >= 50% du lieu anh (phep do bat duoc loi cu)",
    ga >= 0.5 * data_20_40,
    f"+{ga:.1f} MB / du lieu {data_20_40:.1f} MB",
)
check(
    "L2 co spill: RAM 10->30 tang <= 25% du lieu anh",
    gb <= 0.25 * data_20_40,
    f"+{gb:.1f} MB / du lieu {data_20_40:.1f} MB",
)
a, b = fitz.open(out_a), fitz.open(out_b)
bad = [
    i + 1
    for i in range(min(len(a), len(b)))
    if a[i].get_pixmap(dpi=30).samples != b[i].get_pixmap(dpi=30).samples
    or a[i].get_text() != b[i].get_text()
]
check(
    "L3 ban spill giong het ban khong spill (so trang, pixel 30 dpi, chu - moi trang)",
    len(a) == len(b) == N
    and not bad
    and rep_a.get("translated_blocks") == rep_b.get("translated_blocks"),
    f"{len(a)}/{len(b)} trang, lech {bad[:5]}, dich {rep_a.get('translated_blocks')}/{rep_b.get('translated_blocks')}",
)
a.close()
b.close()
check(
    "L4 khong con file .part / .tmp; bao cao co mem_spills",
    not glob.glob(os.path.join(work, ".*part"))
    and not glob.glob(os.path.join(work, ".*.tmp"))
    and rep_b.get("mem_spills") == (N - 1) // 10,
    f"mem_spills={rep_b.get('mem_spills')} files={os.listdir(work)}",
)
out_c = os.path.join(work, "c_break.pdf")
rep_c, _ = _child("break")
c = fitz.open(out_c)
check(
    "L5 spill loi giua chung -> van xong du trang (giu trong RAM), ghi mem_spill_error",
    len(c) == N
    and "o dia day" in (rep_c.get("mem_spill_error") or "")
    and rep_c.get("translated_blocks") == rep_b.get("translated_blocks")
    and not glob.glob(os.path.join(work, ".*part")),
    f"{len(c)} trang, {rep_c.get('mem_spill_error')}",
)
c.close()

shutil.rmtree(work, ignore_errors=True)
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
