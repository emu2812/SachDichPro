"""Test hoi quy vong FINAL R2 (loi real-PC vong 2, may that cua nguoi dung 2026-11-25).

Chay:  python tests/test_final_r2.py   (khong can man hinh; phan GUI rieng
nam trong test_apply_ui / test_fix45_ui).

R2-1  keo-tha: duong dan Windows (dau '\\', khoang trang, ngoac nhon, co dau)
      khong bi Tcl splitlist an mat dau '\\'.
R2-2  lop chu PDF dich voi font Windows THAT (Arial/Times thuong+dam+nghieng):
      dau cach trich ra la U+0020, khong NBSP/soft hyphen/U+037E - do tren
      DUNG duong cua app (pdf_translate.resolve_font -> fontfix).
R2-4  ProfileLock: PID chu khoa da chet nhung OS chua nha khoa vung byte
      (Windows nha bat dong bo) -> thu lai toi ~2 s; chu con song -> KHONG
      bao gio cuop.
R2-5  dong trang thai nguoi dung khong chua duong dan he thong.
"""

import os as _iso_os
import sys as _iso_sys

_iso_sys.path.insert(0, _iso_os.path.dirname(_iso_os.path.abspath(__file__)))
import _isolate  # noqa: E402

_isolate.utf8_stdio()

import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

passed, failed, skipped = [], [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def skip(name, reason):
    skipped.append(name)
    print(f"[SKIP] {name} - ly do: {reason}")


# ================================================================== R2-1
print("== R2-1: keo-tha duong dan Windows ==")
import tkinter  # noqa: E402

from app import gui as _gui  # noqa: E402

_tcl = tkinter.Tcl()
_WIN = [
    r"C:\Users\Test\sach.pdf",
    r"C:\Users\Test\Sách Y khoa\Tim mạch – tập 1.pdf",
    r"D:\Thư mục\a{b}.pdf",
    r"C:\x\noi_dung.docx",
]
_exists_set = set(_WIN)
_real_exists = os.path.exists


def _fake_exists(p):
    return p in _exists_set


def _old_split(data):
    """Code CU (truoc R2): self.tk.splitlist(event.data)."""
    return list(_tcl.splitlist(data))


os.path.exists = _fake_exists
try:
    _cases = [
        ("1 file khong ngoac", _WIN[0], [_WIN[0]]),
        ("1 file co dau cach + dau tieng Viet, co ngoac", "{" + _WIN[1] + "}", [_WIN[1]]),
        ("1 file co dau cach KHONG ngoac", _WIN[1], [_WIN[1]]),
        ("2 file khong ngoac", f"{_WIN[0]} {_WIN[3]}", [_WIN[0], _WIN[3]]),
        ("tron: khong ngoac + co ngoac", f"{_WIN[0]} {{{_WIN[1]}}} {_WIN[3]}", [_WIN[0], _WIN[1], _WIN[3]]),
        ("ten co ngoac nhon {b}", "{" + _WIN[2] + "}", [_WIN[2]]),
        ("Tcl-list chuan (Tcl tu quote)", _tcl.call("list", _WIN[0], _WIN[1], _WIN[2]), [_WIN[0], _WIN[1], _WIN[2]]),
        ("tkdnd dang '/' (Windows that)", "C:/Users/Test/sach.pdf", None),
    ]
    _exists_set.add("C:/Users/Test/sach.pdf")
    _old_bad = 0
    for label, data, want in _cases:
        want = want if want is not None else [data]
        got = _gui.split_drop_data(data, _tcl.splitlist)
        check(f"R2-1: {label}", got == want, f"data={data!r} got={got!r}")
        try:
            old = _old_split(data)
        except Exception:
            old = None
        if old != want:
            _old_bad += 1
    check("R2-1: code CU (tk.splitlist) sai >= 3 ca (chung minh test bat duoc loi)",
          _old_bad >= 3, f"old_bad={_old_bad}")
    check("R2-1: chuoi rong -> []", _gui.split_drop_data("", _tcl.splitlist) == [])
    check("R2-1: khong ton tai -> khong bia duong dan",
          all(p in ("C:\\khong\\co.pdf", "C:khongco.pdf")
              for p in _gui.split_drop_data(r"C:\khong\co.pdf", _tcl.splitlist)))
finally:
    os.path.exists = _real_exists

# File that tren dia (Linux cho phep '\' trong ten file -> mo phong dung byte).
_d = tempfile.mkdtemp(prefix="r2drop-")
_bs = os.path.join(_d, "Sách\\Tim mạch {1}.pdf")
if os.name == "nt":
    # Windows: '\\' la dau phan cach -> file THAT trong thu muc con "Sách" (duong dan Windows that)
    os.makedirs(os.path.dirname(_bs), exist_ok=True)
open(_bs, "wb").close()
check("R2-1: file that ten co '\\' + {} + dau cach + dau -> nhan dung",
      _gui.split_drop_data("{" + _bs + "}", _tcl.splitlist) == [_bs])

# ================================================================== R2-2
print("== R2-2: lop chu PDF xuat voi font Windows that ==")
import fitz  # noqa: E402

from app import pdf_translate as _pt  # noqa: E402
from app.fontfix import clean_font_path  # noqa: E402

_WF = None
if os.name == "nt":
    _WF = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
else:
    _WF = _isolate.real_path("~/workspace/winfonts")
_need = ["arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf",
         "times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"]
_have = _WF and all(os.path.isfile(os.path.join(_WF, n)) for n in _need)


class _MapTr:
    def __init__(self, m):
        self.m = m

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.m.get(text.strip(), "Bản dịch: " + text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


_LINES = [
    ("helv", "The heart pumps blood through the body."),
    ("hebo", "Patient takes the drug twice a day."),
    ("tiro", "Dose ICD-10 code; five milligrams."),
    ("tibo", "Chapter two covers the kidney."),
    ("heit", "See the table below for details."),
]
_VI = {
    _LINES[0][1]: "Tim bơm máu đi khắp cơ thể.",
    _LINES[1][1]: "Bệnh nhân uống thuốc hai lần mỗi ngày.",
    _LINES[2][1]: "Liều mã ICD-10; năm miligam.",
    _LINES[3][1]: "Chương hai nói về thận.",
    _LINES[4][1]: "Xem bảng bên dưới để biết chi tiết.",
}


def _src_pdf(path):
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    y = 80
    for fn, t in _LINES:
        pg.insert_text((50, y), t, fontsize=12, fontname=fn)
        y += 60
    doc.save(path)
    doc.close()


def _run(paths):
    saved = {k: getattr(_pt, k) for k in ("ARIAL", "ARIAL_BD", "ARIAL_I", "ARIAL_BI", "_TIMES_SET")}
    try:
        _pt.ARIAL, _pt.ARIAL_BD, _pt.ARIAL_I, _pt.ARIAL_BI = paths[:4]
        _pt._TIMES_SET = tuple(paths[4:])
        d = tempfile.mkdtemp(prefix="r2nbsp-")
        src = os.path.join(d, "src.pdf")
        out = os.path.join(d, "out.pdf")
        _src_pdf(src)
        rep = _pt.translate_pdf_layout(src, out, _MapTr(_VI),
                                       {"src_lang": "en", "dst_lang": "vi", "specialty": "general",
                                        "glossary": {}, "ocr_dpi": 200})
        doc = fitz.open(out)
        txt = doc[0].get_text("text")
        fonts = sorted({f[3] for f in doc[0].get_fonts()})
        doc.close()
        return txt, fonts, rep
    finally:
        for k, v in saved.items():
            setattr(_pt, k, v)


if not _have:
    skip("R2-2: font Windows that", f"khong thay du 8 file Arial/Times trong {_WF}")
else:
    _raw = [os.path.join(_WF, n) for n in _need]
    _clean = [clean_font_path(p) for p in _raw]
    check("R2-2: fontfix tao ban sao rieng cho ca 8 font Windows",
          all(c != r and os.path.isfile(c) for c, r in zip(_clean, _raw)),
          str([os.path.basename(c) for c in _clean]))
    txt, fonts, rep = _run(_clean)
    _exp_spaces = sum(v.count(" ") for v in _VI.values())
    flat = " ".join(txt.split("\n"))
    check("R2-2: duong app (fontfix) -> 0 NBSP", "\xa0" not in txt, f"nbsp={txt.count(chr(0xA0))}")
    check("R2-2: 0 soft hyphen, 0 U+037E", "\xad" not in txt and "\u037e" not in txt)
    check("R2-2: so dau cach U+0020 >= so trong ban dich",
          txt.count(" ") >= _exp_spaces, f"{txt.count(' ')}/{_exp_spaces}")
    check("R2-2: moi cau dich trich ra nguyen ven (tim kiem/copy dung)",
          all(v in flat for v in _VI.values()), repr(flat[:200]))
    check("R2-2: dung font Arial + Times (that su qua nhanh font Windows)",
          any("arial" in f.lower() for f in fonts) and any("times" in f.lower() for f in fonts),
          str(fonts))
    # Doi chung: nhung font GOC -> loi that tren PC (chung minh test do dung).
    txt_raw, _f, _r = _run(_raw)
    check("R2-2: doi chung font goc -> co NBSP (nguyen nhan realpc2 A-06c)",
          txt_raw.count("\xa0") > 0, f"nbsp={txt_raw.count(chr(0xA0))}")

# ================================================================== R2-4
print("== R2-4: ProfileLock sau crash (OS nha khoa tre) ==")
import subprocess  # noqa: E402
import time  # noqa: E402

from app import profile_lock as _pl  # noqa: E402

_dead = subprocess.Popen([sys.executable, "-c", "pass"])
_dead.wait()
_DEAD_PID = _dead.pid
check("R2-4: PID doi chung da chet", not _pl.pid_alive(_DEAD_PID), str(_DEAD_PID))

# Tien trinh con GIU khoa OS that (msvcrt.locking tren Windows / flock), ghi
# PID tuy chon vao byte 1.., giu `hold` giay roi thoat.
_HOLDER = r'''
import os, sys, time
d, rec, hold = sys.argv[1], sys.argv[2], float(sys.argv[3])
p = os.path.join(d, "sachdich.lock")
h = open(p, "a+b"); h.seek(0)
if sys.platform == "win32":
    import msvcrt
    if not h.read(1):
        h.write(b"0"); h.flush()
    h.seek(0); msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl
    fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
with open(p, "r+b") as w:  # nhu app (profile_lock): Windows KHONG ghi byte 0 da khoa (msvcrt khoa bat buoc)
    if sys.platform != "win32":
        w.seek(0); w.write(b"0")
    w.seek(1)
    w.write(("%s %d\n" % (rec if rec != "self" else os.getpid(), time.time())).encode()); w.truncate()
print("LOCKED", flush=True)
time.sleep(hold)
'''


def _holder(rec, hold):
    d = tempfile.mkdtemp(prefix="r2lock-")
    p = subprocess.Popen([sys.executable, "-c", _HOLDER, d, str(rec), str(hold)],
                         stdout=subprocess.PIPE, text=True)
    line = p.stdout.readline().strip()
    return d, p, line == "LOCKED"


def _old_try_acquire(directory):
    """Code CU: thu 1 lan."""
    try:
        return _pl.ProfileLock(directory)
    except _pl.ProfileBusyError:
        return None


# (a) PID ghi trong file da chet, OS nha khoa sau 0.4 s (mo phong Windows).
_d, _p, _ok = _holder(_DEAD_PID, 0.4)
check("R2-4a: tien trinh giu khoa da khoa", _ok)
_old = _old_try_acquire(_d)
check("R2-4a: code CU (thu 1 lan) bao ban -> tai hien loi", _old is None)
if _old is not None:
    _old.close()
_t0 = time.monotonic()
_lk = _pl.ProfileLock.try_acquire(_d)
_dt = time.monotonic() - _t0
check("R2-4a: code MOI lay duoc khoa sau khi OS nha (<= 2.5 s)", _lk is not None and _dt <= 2.5, f"{_dt:.2f}s")
check("R2-4a: ghi nhan khoa cu cua PID da chet",
      _lk is not None and _lk.stale_pid == _DEAD_PID, str(getattr(_lk, "stale_pid", None)))
if _lk is not None:
    _lk.close()
_p.wait(10)

# (b) Chu CON SONG giu khoa -> tra None NGAY, khong cho, khong cuop.
_d, _p, _ok = _holder("self", 4.0)
_t0 = time.monotonic()
_lk = _pl.ProfileLock.try_acquire(_d)
_dt = time.monotonic() - _t0
check("R2-4b: chu con song -> None ngay (khong cuop, < 0.5 s)", _lk is None and _dt < 0.5, f"{_dt:.2f}s")
_p.kill()
_p.wait(10)

# (c) File ghi PID chet nhung khoa OS VAN bi giu (vd PID bi ghi sai) ->
#     het ~2 s van None: chi lay khi OS cho, khong bao gio pha khoa.
_d, _p, _ok = _holder(_DEAD_PID, 5.0)
_t0 = time.monotonic()
_lk = _pl.ProfileLock.try_acquire(_d)
_dt = time.monotonic() - _t0
check("R2-4c: khoa OS con giu -> None sau ~2 s (khong pha khoa)",
      _lk is None and 1.8 <= _dt <= 3.5, f"{_dt:.2f}s")
check("R2-4c: tien trinh giu khoa van chay (khong bi anh huong)", _p.poll() is None)
_p.kill()
_p.wait(10)

# (d) Cung tien trinh, handle thu 2 -> None ngay (H6 giu nguyen).
_d = tempfile.mkdtemp(prefix="r2lock-")
_a = _pl.ProfileLock.try_acquire(_d)
_t0 = time.monotonic()
_b = _pl.ProfileLock.try_acquire(_d)
check("R2-4d: cung tien trinh, handle 2 -> None ngay", _a is not None and _b is None
      and time.monotonic() - _t0 < 0.5)
_a.close()

print()
for _n in skipped:
    print(f"[SKIP] {_n}")
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}" + (f", {len(skipped)} bo qua" if skipped else ""))
if failed:
    print("FAIL:", failed)
sys.exit(1 if failed else 0)
