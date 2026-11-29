"""FIXM (user 2026-11-28 "bo phan bao ve rieng tu"): cac ca KHONG thuoc rieng tu, giu lai tu
tests/test_fixjp2_units.py (O1-O4, D) va tests/test_fixkp_units.py (F9/F10/F12/F13) - hai file
cu da go cung lop rieng tu. Phan GUI K6 (paused_job.json hong) chuyen sang test_mode3_simple.py.

Tu test_fixjp2_units.py - FIXJ-P2 (coordinator 2026-11-28): test VINH VIEN (khong GUI) cho
  (2) xuat vao dich KHONG PHAI FILE THUONG (thiet bi /dev/*, thu muc, pipe, ten danh
      rieng Windows CON/NUL/COM1..., '\\\\.\\', luong phu ':') -> chan TRUOC khi ghi,
      cau bao vi/en/fr; kiem SAU khi ghi (ton tai, file thuong, > 0 byte);
  (4) ocr_vlm._de_word: thieu app.de_lexicon -> log E-OCR-02 DUNG 1 lan.

Goi ham THAT (exporter / pdf_translate.translate_pdf_layout / office.translate_office /
save_open.copy_to / project.save_project / gui._safe_err / _safe_err_box). KHONG ghi gi
vao /dev that: thiet bi chi kiem bang ham thuan (bad_reason); duong ghi that dung FIFO /
thu muc / ten NUL.pdf trong thu muc tam.

Tu test_fixkp_units.py:
  F9  App._restorable_pages / _sanitize_resume_state: pages chuoi / phan tu la.
  F10 nhan an toan: lang rac khong lot ra "12→vi"; files chuoi -> khong ten rong.
  F12 outdest.bad_reason: ten ket thuc "." / " " bi chan moi nen tang.
  F13 exporter._atomic_write_dest: file tam rong / PDF hong -> file cu GIU NGUYEN.

Chay:  python tests/test_fixm_kept.py  -> "PASSED n/m"
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import stat  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


# Chuoi mong doi viet TAY (khong lay tu app) - doc lap voi ma dang test.
BAD = {"vi": "không phải là một file thường", "en": "is not a regular file", "fr": "n'est pas un fichier ordinaire"}
UNV = {"vi": "Xuất chưa thành công", "en": "Export did not succeed", "fr": "L'export n'a pas abouti"}

WORK = tempfile.mkdtemp(prefix="fixjp2 units ")
# Windows khong co FIFO tren he thong file (os.mkfifo khong ton tai) -> bo cac ca
# "pipe" o Windows, IN RO so ca bo qua; ca thu muc + ten thiet bi NUL/CON (dung la
# rui ro tren Windows) van chay day du.
IS_NT = os.name == "nt"
if IS_NT:
    FIFO = None
    print("[BO QUA] ca 'pipe' (FIFO) - Windows khong co FIFO tren he thong file")
else:
    FIFO = os.path.join(WORK, "ong dan.txt")
    os.mkfifo(FIFO)


def _tg(*pairs):
    """Bo cac ca co duong dan None (pipe tren Windows)."""
    return tuple(x for x in pairs if x[1] is not None)
DIRP = os.path.join(WORK, "thu muc.pdf")
os.mkdir(DIRP)
NUL = os.path.join(WORK, "NUL.pdf")
OK = os.path.join(WORK, "ban dich.txt")
with open(OK, "w", encoding="utf-8") as _fh:
    _fh.write("x")

try:
    from app import outdest as OD
except Exception as e:  # noqa: BLE001 - mã cũ: chua co module -> FAIL (khong crash)
    OD = None
    print("   import app.outdest loi:", repr(e))
check("O0 co module kiem dich xuat (app.outdest)", OD is not None)

# ---------------------------------------------------------------- O1 bad_reason (ham thuan)
if OD is not None:
    cases = ([] if IS_NT else [("/dev/full", True), ("/dev/null", True), ("/dev/sda", True),
                               ("/proc/version", True), (FIFO, True)]) + [(DIRP, True), (NUL, True), (os.path.join(WORK, "con.txt"), True),
             (os.path.join(WORK, "COM1.docx"), True), (os.path.join(WORK, "lpt9"), True), ("", True),
             (OK, False), (os.path.join(WORK, "console.pdf"), False), (os.path.join(WORK, "nul_le.pdf"), False)]
    for p, bad in cases:
        r = OD.bad_reason(p)
        check(f"O1 bad_reason({os.path.basename(p) or p!r}) {'chan' if bad else 'cho'}", bool(r) == bad, r)
    _w0 = OD.IS_WIN
    OD.IS_WIN = True
    try:
        wcases = [(r"C:\Sach\NUL", True), (r"C:\Sach\nul.pdf", True), (r"C:\Sach\CON .txt", True),
                  (r"\\.\COM1", True), (r"\\.\PhysicalDrive0", True), (r"\\?\GLOBALROOT\Device\Null", True),
                  (r"C:\Sach\ban.pdf:luong", True), (r"C:\COM1\ban.pdf", True), (r"\\?\C:\Sach\AUX.pdf", True),
                  (r"\\may\chia se\COM9.pdf", True), (r"C:\Sach\ban dich.pdf", False),
                  (r"\\may\chia se\ban.pdf", False), (r"\\?\C:\Sach\ban.pdf", False), (r"D:\CONTOSO\a.pdf", False)]
        for p, bad in wcases:
            r = OD._win_bad(p) or (OD.bad_reason(p) if not bad else None)
            check(f"O1w Windows {p} {'chan' if bad else 'cho'}", bool(OD._win_bad(p)) == bad, r)
    finally:
        OD.IS_WIN = _w0

# ---------------------------------------------------------------- O2 cau bao vi/en/fr
from app import gui as G  # noqa: E402

for lg in ("vi", "en", "fr"):
    try:
        OD.check_dest(FIFO or DIRP)
        e = None
    except Exception as ex:  # noqa: BLE001
        e = ex
    box = G._safe_err_box(e, lg, ctx="export") if e else ""
    line = G._safe_err(e, lg) if e else ""
    check(f"O2[{lg}] hop loi dung ngon ngu + ten file, khong Errno/duong dan",
          e is not None and BAD[lg] in box and os.path.basename(FIFO or DIRP) in box and "Errno" not in box and WORK not in box,
          box)
    check(f"O2[{lg}] dong nhat ky (_safe_err) cung cau nguoi dung", e is not None and BAD[lg] in line, line)
if OD is not None:
    from app.error_codes import classify_exception

    try:
        OD.check_dest(DIRP)
    except Exception as ex:  # noqa: BLE001
        check("O2 ma loi E-OUT-01 (nhat ky)", classify_exception(ex)[0] == "E-OUT-01", classify_exception(ex))
    open(os.path.join(WORK, "rong.txt"), "w").close()
    try:
        OD.verify_written(os.path.join(WORK, "rong.txt"))
        check("O3 verify_written: file 0 byte -> loi", False)
    except Exception as ex:  # noqa: BLE001
        check("O3 verify_written: file 0 byte -> loi E-OUT-04 + cau vi/en/fr",
              classify_exception(ex)[0] == "E-OUT-04" and all(UNV[lg] in G._safe_err_box(ex, lg, ctx="export")
                                                               for lg in UNV), G._safe_err_box(ex, "en"))
    for nm, p in _tg(("khong ton tai", os.path.join(WORK, "khong co.txt")), ("thu muc", DIRP), ("pipe", FIFO)):
        try:
            OD.verify_written(p)
            check(f"O3 verify_written: {nm} -> loi", False)
        except Exception:  # noqa: BLE001
            check(f"O3 verify_written: {nm} -> loi", True)
    with open(OK, "w", encoding="utf-8") as fh:
        fh.write("x")
    check("O3 verify_written: file thuong > 0 byte -> dat", OD.verify_written(OK) == OK)

# ---------------------------------------------------------------- O4 ham ghi THAT
from app import exporter as EX  # noqa: E402

PAGES = [{"page_no": 0, "orig": "Hello world.", "trans": "Xin chào thế giới.", "warnings": []}]
for kind, fn in (("txt", lambda p: EX.export_txt(p, "Sach", PAGES)),
                 ("docx", lambda p: EX.export_docx(p, "Sach", PAGES, "vi", "en")),
                 ("epub", lambda p: EX.export_epub(p, "Sach", PAGES, "vi"))):
    for nm, p in _tg(("pipe", FIFO), ("thu muc", DIRP), ("NUL", NUL)):
        err = None
        try:
            fn(p)
        except Exception as ex:  # noqa: BLE001
            err = ex
        st = os.lstat(p) if os.path.lexists(p) else None
        intact = {"pipe": st is not None and stat.S_ISFIFO(st.st_mode),
                  "thu muc": st is not None and stat.S_ISDIR(st.st_mode),
                  # Windows: "NUL.pdf" la THIET BI NUL (lstat thanh cong, khong phai file thuong) ->
                  # nguyen ven = khong tao file thuong nao (Linux: khong ton tai).
                  "NUL": st is None or not stat.S_ISREG(st.st_mode)}[nm]
        check(f"O4 export_{kind} -> {nm}: tu choi TRUOC khi ghi (dich nguyen ven, cau nguoi dung)",
              err is not None and getattr(err, "user_msg", False) and intact, (repr(err)[:120], intact))
    left = [f for f in os.listdir(WORK) if f.startswith(".sachdich-export-")]
    check(f"O4 export_{kind}: khong de lai file tam", not left, left)
    # kiem SAU khi ghi: ghi ra 0 byte (o dia loi am tham) -> bao loi, khong bao xong
    _real = EX._replace_with_retry

    def _empty(tmp, path):
        _real(tmp, path)
        open(path, "w").close()

    dst = os.path.join(WORK, f"rong-{kind}.{kind}")
    err = None
    with patch.object(EX, "_replace_with_retry", _empty):
        try:
            fn(dst)
        except Exception as ex:  # noqa: BLE001
            err = ex
    check(f"O4 export_{kind}: file sau khi ghi 0 byte -> loi (khong bao xong gia)",
          err is not None and UNV["vi"] in G._safe_err_box(err, "vi", ctx="export"), repr(err)[:160])


class _Tr:
    """Translator dem goi - xuat bi chan TRUOC khi dich thi khong goi lan nao."""

    def __init__(self):
        self.calls = 0
        self.settings = {}

    def __getattr__(self, k):
        if "count" in k:
            return 0  # bo dem (private_offline_count...) - khong phai goi dich

        def f(*a, **kw):
            self.calls += 1
            raise RuntimeError("khong duoc goi")
        return f


SRC = os.path.join(WORK, "goc.pdf")
_d = fitz.open()
_d.new_page().insert_text((72, 72), "Hello medical world.")
_d.save(SRC)
_d.close()
from app import pdf_translate as PT  # noqa: E402

for nm, p in _tg(("pipe", FIFO), ("thu muc", DIRP), ("NUL", NUL)):
    tr = _Tr()
    err = None
    try:
        PT.translate_pdf_layout(SRC, p, tr, {"dst_lang": "vi", "overwrite": True})
    except Exception as ex:  # noqa: BLE001
        err = ex
    check(f"O5 translate_pdf_layout -> {nm}: chan truoc khi dich (0 lan goi translator)",
          err is not None and tr.calls == 0 and BAD["en"] in G._safe_err(err, "en"),
          (repr(err)[:120], tr.calls))
# safe_publish: kiem sau khi ghi
tmpf = os.path.join(WORK, ".x.tmp")
open(tmpf, "w").close()
r = PT.safe_publish(tmpf, os.path.join(WORK, "rong.pdf"), overwrite=True)
check("O5 safe_publish: file giao 0 byte -> 'error' (khong 'ok')", r[0] == "error", r)

from app import office as OF  # noqa: E402

DOCX = os.path.join(WORK, "goc.docx")
from docx import Document  # noqa: E402

_doc = Document()
_doc.add_paragraph("Hello medical world.")
_doc.save(DOCX)
for nm, p in _tg(("pipe", FIFO), ("thu muc", DIRP), ("NUL", os.path.join(WORK, "nul.docx"))):
    tr = _Tr()
    err = None
    try:
        OF.translate_office(DOCX, p, tr, {"dst_lang": "vi"})
    except Exception as ex:  # noqa: BLE001
        err = ex
    check(f"O6 translate_office -> {nm}: chan truoc khi dich", err is not None and tr.calls == 0
          and getattr(err, "user_msg", False), (repr(err)[:120], tr.calls))

from app import project as PJ  # noqa: E402
from app import save_open as SO  # noqa: E402

for nm, p in _tg(("pipe", FIFO), ("thu muc", DIRP), ("NUL", os.path.join(WORK, "NUL.sach"))):
    err = None
    try:
        PJ.save_project(p, {"title": "x", "pages": []})
    except Exception as ex:  # noqa: BLE001
        err = ex
    check(f"O7 save_project -> {nm}: chan", err is not None and getattr(err, "user_msg", False), repr(err)[:120])
    err = None
    try:
        SO.copy_to(OK, p)
    except Exception as ex:  # noqa: BLE001
        err = ex
    check(f"O7 copy_to -> {nm}: chan", err is not None and getattr(err, "user_msg", False), repr(err)[:120])
if FIFO is not None:
    check("O7 pipe con nguyen la pipe sau moi lan thu", stat.S_ISFIFO(os.lstat(FIFO).st_mode))
check("O7 khong tao file NUL.*", not any(f.upper().startswith("NUL.") for f in os.listdir(WORK)),
      os.listdir(WORK))
check("O7 doi chung: dich hop le van xuat duoc (txt/docx/sach/copy)",
      bool(EX.export_txt(os.path.join(WORK, "a.txt"), "S", PAGES)) and os.path.getsize(os.path.join(WORK, "a.txt")) > 0
      and bool(EX.export_docx(os.path.join(WORK, "a.docx"), "S", PAGES, "vi", "en"))
      and bool(PJ.save_project(os.path.join(WORK, "a.sach"), {"title": "x", "pages": []}))
      and os.path.isfile(SO.copy_to(OK, os.path.join(WORK, "ban sao.txt"))))

# ---------------------------------------------------------------- D (4) _de_word thieu tu dien
from app import error_codes as EC  # noqa: E402
from app import ocr_vlm as OV  # noqa: E402

LOGS = []
_le0 = EC.log_event


def _rec(level, code, message, context=None, path=None):
    LOGS.append((level, code, message))
    return _le0(level, code, message, context, path)


with patch.object(EC, "log_event", _rec):
    OV._DE = None
    if hasattr(OV, "_DE_MISSING_LOGGED"):
        OV._DE_MISSING_LOGGED.clear()
    _saved = sys.modules.get("app.de_lexicon", "__none__")
    sys.modules["app.de_lexicon"] = None  # import -> ImportError (gia lap ban dong goi thieu module)
    try:
        r = [OV._de_word(w) for w in ("Leber", "Hirn", "xyzq", "Nieren-Arterie")]
    finally:
        if _saved == "__none__":
            sys.modules.pop("app.de_lexicon", None)
        else:
            sys.modules["app.de_lexicon"] = _saved
    de_logs = [x for x in LOGS if x[1] == "E-OCR-02" and "de_lexicon" in x[2]]
    check("D1 thieu de_lexicon: _de_word van an toan (True = khong thay chu)", all(r), r)
    check("D1 thieu de_lexicon: log E-OCR-02 DUNG 1 lan (4 lan goi)", len(de_logs) == 1, LOGS)
    LOGS.clear()
    OV._DE = None
    r2 = [OV._de_word("Leber"), OV._de_word("xyzq")]
    check("D2 co tu dien: tra dung (Leber=True, xyzq=False), 0 log", r2 == [True, False] and not LOGS, (r2, LOGS))

# ---------------------------------------------------------------- tu test_fixkp_units.py
import traceback  # noqa: E402

ROOT = tempfile.mkdtemp(prefix="fixm kept ")


def guard(name, fn):
    """Chay 1 nhom check; exception -> FAIL nhom do (khong vo ca bo test)."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        check(name + " (exception)", False, f"{type(e).__name__}: {e}")
        traceback.print_exc(limit=3)


from app import gui as G  # noqa: E402

# ============================================================ F9 / F10
print("\n===== F9/F10: du lieu tam dung hong")


def _f9():
    for name, st in (("pages chuoi", {"files": [], "pages": "abc"}),
                     ("phan tu la", {"files": [], "pages": [1, None, "x", {"source": "/a.pdf", "page_in_file": 0}]})):
        try:
            G.App._restorable_pages(st)
            ok = True
        except Exception as e:  # noqa: BLE001
            ok = False
            print("  ", name, type(e).__name__, e)
        check(f"F9 _restorable_pages({name}) khong raise", ok)
    clean, bad = G.App._sanitize_resume_state({"files": "C:/x.pdf", "pages": "abc", "opts": 5, "done": "x"})
    check("F9 _sanitize_resume_state: files/pages/opts sai kieu -> bao hong + ban sach",
          bad and clean["files"] == [] and clean["pages"] == [] and clean["opts"] == {} and clean["done"] == 0, clean)
    check("F9 _sanitize_resume_state(list) -> None (hong toan bo)", G.App._sanitize_resume_state([1, 2])[0] is None)
    c2, b2 = G.App._sanitize_resume_state({"files": ["/a.pdf"], "pages": [{"source": "/a.pdf", "lang": 12,
                                                                           "page_in_file": "3"}]})
    check("F10 lang=12 / page_in_file='3' bi bo (khong lot ra nhan)", b2 and "lang" not in c2["pages"][0]
          and "page_in_file" not in c2["pages"][0], c2)

    class Fake:
        pages = [{"lang": 12}, {"lang": "en"}]

    check("F10 _job_src_guess bo qua lang rac", G.App._job_src_guess(Fake()) == "en")
    Fake.pages = [{"lang": 12}]
    check("F10 _job_src_guess chi co lang rac -> khong tra 12", G.App._job_src_guess(Fake()) != 12)


guard("F9/F10", _f9)

# ============================================================ F12
print("\n===== F12: ten ket thuc '.' / ' '")


def _f12():
    from app import outdest

    W = os.path.join(ROOT, "f12")
    os.makedirs(W, exist_ok=True)
    for nm in ("Sach-vi.pdf.", "Sach-vi.pdf ", "Sach-vi.pdf. . "):
        r = outdest.bad_reason(os.path.join(W, nm))
        check(f"F12 bad_reason({nm!r}) bi chan", bool(r), r)
    for win in (True, False):
        with patch.object(outdest, "IS_WIN", win):
            r = outdest.bad_reason(os.path.join(W, "Sach-vi.pdf."))
            check(f"F12 IS_WIN={win}: 'Sach-vi.pdf.' bi chan", bool(r), r)
    check("F12 ten binh thuong khong bi chan", outdest.bad_reason(os.path.join(W, "Sach-vi.pdf")) is None)
    try:
        outdest.check_dest(os.path.join(W, "Sach-vi.pdf."))
        ok = False
    except outdest.OutputDestError as e:
        ok = "dấu chấm" in str(e) or "chấm" in str(e)
    check("F12 check_dest raise voi cau ro (dau cham / khoang trang)", ok)


guard("F12", _f12)

# ============================================================ F13
print("\n===== F13: file tam hong -> giu file cu")


def _f13():
    from app import exporter

    W = os.path.join(ROOT, "f13")
    os.makedirs(W, exist_ok=True)
    for ext, write in ((".txt", lambda p: open(p, "wb").close()),
                       (".pdf", lambda p: open(p, "wb").write(b"%PDF-1.4 hong khong co trang")),
                       (".docx", lambda p: open(p, "wb").write(b"PK khong phai zip")),
                       (".epub", lambda p: open(p, "wb").close())):
        dst = os.path.join(W, "ban dich" + ext)
        open(dst, "wb").write(b"BAN CU TOT")
        raised = False
        try:
            with exporter._atomic_write_dest(dst) as tmp:
                write(tmp)
        except Exception:  # noqa: BLE001
            raised = True
        check(f"F13[{ext}] file tam hong -> bao loi", raised)
        check(f"F13[{ext}] file dich CU giu nguyen", open(dst, "rb").read() == b"BAN CU TOT", open(dst, "rb").read()[:20])
        left = [f for f in os.listdir(W) if f.startswith(".sachdich-export-")]
        check(f"F13[{ext}] khong de lai file tam", not left, left)
    # doi chung: PDF tot thay duoc
    dst = os.path.join(W, "tot.pdf")
    open(dst, "wb").write(b"BAN CU")
    with exporter._atomic_write_dest(dst) as tmp:
        d = fitz.open()
        d.new_page()
        d.save(tmp)
        d.close()
    check("F13 doi chung: PDF tot -> thay file dich", open(dst, "rb").read()[:4] == b"%PDF")


guard("F13", _f13)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
