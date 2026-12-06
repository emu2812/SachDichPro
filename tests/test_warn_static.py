"""FIXB (G3b MAJOR-7, 2026-11-26): test THUONG TRUC - moi canh bao ``*warn*.append/
extend/insert(<chuoi>)`` trong app/*.py phai hien DUNG ngon ngu giao dien en/fr.

Quet TINH (ast) moi loi goi them canh bao co chuoi hang / f-string, dung lai chuoi
mau (thay moi {bieu thuc} bang "3"), cho qua ``warn_i18n.for_user`` (dung ham GUI
dung) o en va fr. FAIL neu:
  - ban en/fr con chu rieng cua tieng Viet (co dau), HOAC
  - ban en/fr GIONG HET ban tieng Viet ma co >= 2 tu chu cai (= chua dich, bat ca
    chuoi tieng Viet KHONG DAU kieu "Khong dich duoc ...").
Bao truoc FIXB: 55 mau co dau, 38 mau con tieng Viet (G3b probe_warn_static.log).

Chay:  python tests/test_warn_static.py   ->  "PASSED n/m"
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import ast  # noqa: E402
import glob  # noqa: E402
import re  # noqa: E402

from app import warn_i18n as W  # noqa: E402

VI = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĩũãìíòõýĂĐƠƯ]")
WORD = re.compile(r"[A-Za-zÀ-ỹ]{2,}")
PASSED = 0
TOTAL = 0
FAILS = []


def check(name, cond, detail=""):
    global PASSED, TOTAL
    TOTAL += 1
    if cond:
        PASSED += 1
    else:
        FAILS.append(f"{name} {detail}")
        print("FAIL", name, detail)


# Bieu thuc co tap gia tri dong (khong phai so) -> gia tri that de dung mau.
SUBST = {"preserved": "references"}
# Mau OCR tieng Viet NHAC TOI chu Viet nhu DU LIEU (ten dau hoi/sac/nga, vi du
# "suy tìm" -> "suy tim"): en/fr co chu Viet la co chu dich, khong phai chua dich.
ALLOW_VI_DATA = {"ocr_blur_vi", "ocr_vi_medical_tone"}


def render(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                out.append(str(v.value))
            else:
                out.append(SUBST.get(ast.unparse(v.value), "3"))
        return "".join(out)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = render(node.left), render(node.right)
        return None if a is None or b is None else a + b
    if isinstance(node, ast.GeneratorExp):
        return render(node.elt)
    return None


def scan():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "app", "*.py"))):
        tree = ast.parse(open(f, encoding="utf-8").read())
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
                continue
            if n.func.attr not in ("append", "extend", "insert") or not n.args:
                continue
            if "warn" not in ast.unparse(n.func.value):
                continue
            arg = n.args[-1]
            s = render(arg)
            if not s or not WORD.search(s):
                continue
            rows.append((os.path.basename(f), n.lineno, s))
    return rows


rows = scan()
check("quet tinh tim thay canh bao", len(rows) >= 55, f"n={len(rows)}")
bad = []
for fn, ln, s in rows:
    vi = W.for_user(s, "vi")
    for lg in ("en", "fr"):
        out = W.for_user(s, lg)
        untranslated = out == vi and len(WORD.findall(out)) >= 2 and out not in ("3",)
        if VI.search(out) or untranslated:
            bad.append(f"{fn}:{ln} [{lg}] {out[:120]}")
            break
print(f"canh bao quet tinh: {len(rows)} | con tieng Viet / chua dich o en/fr: {len(bad)}")
for b in bad:
    print("   ", b)
check("0 canh bao con tieng Viet o en/fr", not bad, f"{len(bad)} mau")

# Vi du thuc te (G3b) - ban tieng Viet giu nguyen, en/fr dung ngon ngu.
SAMPLES = [
    "Trang 12: bản dịch không vừa khung - giữ nguyên gốc: p0012-b003",
    "Trang 7: 2 đoạn CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%",
    "Trang 9 (scan): không OCR được - giữ nguyên trang gốc (E-OCR-02)",
    "Trang 9 (scan): OCR không tìm được dòng chữ nào - giữ nguyên trang gốc",
    "3 đoạn dịch offline — sẽ tự dịch lại bằng Google khi có mạng",
    "Kiểm chứng sau xuất phát hiện 2 lỗi (mã: E-OUT-04, E-FIT-01) - file vẫn được giao, hãy kiểm tra lại",
    "Song ngữ: Lop Original: 4 link goc khong copy (annotation khong gan OCG duoc - chi lop dich co link)",
    "Trang 3: giữ nguyên cả trang (references) - không dịch",
]
for s in SAMPLES:
    check("vi giu nguyen chuoi phat", W.render(s, "vi") == s, s)
    for lg in ("en", "fr"):
        out = W.for_user(s, lg)
        check(f"mau {lg}", not VI.search(out) and out != s, f"{s!r} -> {out!r}")
        check(f"mau {lg} khong ma tho", not W.TECH_RE.search(out), out)
# Trang giu nguyen ca trang: ca 4 loai deu dich.
for kind in ("toc", "index", "references", "nomenclature"):
    s = f"Trang 3: giữ nguyên cả trang ({kind}) - không dịch"
    for lg in ("en", "fr"):
        out = W.for_user(s, lg)
        check(f"preserved {kind} {lg}", not VI.search(out) and "(" not in out, out)
    check(f"preserved {kind} vi_user", f"({kind})" not in W.for_user(s, "vi"), W.for_user(s, "vi"))
# Kieu song ngu dich ten.
out = W.for_user("Bản song ngữ kiểu side-by-side lỗi - đã tự xuất kiểu alternating thay thế", "en")
check("dual style en", "Side by side" in out and "Alternating pages" in out, out)
# Bao "chua dich 100%" phai noi ro bang tieng nguoi.
check("en noi NOT 100%", "NOT 100%" in W.for_user(SAMPLES[1], "en"), W.for_user(SAMPLES[1], "en"))
check("fr noi PAS 100 %", "100 %" in W.for_user(SAMPLES[1], "fr"), W.for_user(SAMPLES[1], "fr"))
# Moi mau TEMPLATES: en/fr khong co dau tieng Viet, cung bo tham so voi vi.
for key, tr in W.TEMPLATES.items():
    ps = set(re.findall(r"\{(\w+)\}", tr["vi"]))
    for lg in ("en", "fr"):
        if key not in ALLOW_VI_DATA:
            check(f"{key} {lg} khong dau Viet", not VI.search(tr.get(lg, "")), tr.get(lg, ""))
        extra = set(re.findall(r"\{(\w+)\}", tr.get(lg, ""))) - ps
        check(f"{key} {lg} khong them tham so la", not extra, str(extra))

# FIXC (G3c NEW-MINOR-3): gia tri THAT doc (duong dan user + thong bao Windows
# tieng Viet) chen vao {e} khong duoc lo ra cau hien thi o bat ky ngon ngu nao
# (ban day du van nam trong chuoi luu "vi" = bao cao JSON / nhat ky).
EVIL = "[WinError 32] Tiến trình không thể truy cập tệp vì tệp đang được tiến trình khác sử dụng: 'C:\\Users\\Ngọc\\Tài liệu\\sách.docx'"
LEAK = ("\\Users\\", "WinError", "C:\\")
OFFICE_EVIL = [
    ("office_tr_para", {"t": "Heart failure with reduced EF", "e": EVIL}),
    ("office_wr_para", {"t": "Heart failure with reduced EF", "e": EVIL}),
    ("office_chart", {"w": "chart3", "e": EVIL}),
    ("office_cell", {"w": "Sheet1!B12", "e": EVIL}),
    ("office_chart_title", {"e": EVIL}),
    ("office_comment", {"w": "B12", "e": EVIL}),
]
for _key, _params in OFFICE_EVIL:
    _stored = W.wmsg(_key, **_params)
    check(f"office {_key}: chuoi luu giu du loi tho (JSON/log)", EVIL in _stored, _stored[:80])
    for _lg in ("vi", "en", "fr"):
        _out = W.for_user(_stored, _lg)
        check(f"office {_key} {_lg}: khong lo duong dan / loi tho",
              not any(_s in _out for _s in LEAK), _out)
# Quet TINH: khong mau nao con {e} o en/fr/vi_user (loi tho chi o chuoi luu "vi").
for _key, _tr in W.TEMPLATES.items():
    for _lg in ("en", "fr", "vi_user"):
        check(f"{_key} {_lg} khong co {{e}}", "{e}" not in _tr.get(_lg, ""), _tr.get(_lg, ""))
# Duong dich anh: _safe_err chi tra "MA: tieu de", khong lo duong dan / loi tho.
from app import gui as _G  # noqa: E402

for _lg in ("vi", "en", "fr"):
    _out = _G._safe_err(Exception(EVIL), _lg)
    check(f"anh _safe_err {_lg}: khong lo duong dan / loi tho",
          not any(_s in _out for _s in LEAK), _out)

# ---------------------------------------------------------------- HARDEN G3
# Chuoi LOI co the toi tay user (raise <Loi>(...), messagebox.*, set_status)
# con tieng Viet KHONG DAU -> phai co mau warn_i18n: vi_user CO DAU, en/fr
# khong con tieng Viet. Ngoai le: loi NOI BO (bat lai ngay, user chi thay ma
# loi) - liet ke ro ly do. Quet: HARDEN/scan_raw_vi.py (cung thuat toan).
_VIW = set(
    "khong duoc dich loi chua hay bi mo cai trang tep thu muc nguoi dung doan ban goc "
    "dang tai xong can phai van nay nhung hoac truoc sau lai mat khau khoa ghi doc "
    "chon nhap dung sai thieu qua lon nho het con day du kiem tra tim thay".split()
)
_INTERNAL = {
    # gac lap trinh vien: ly do moi phai them vao bang co dinh (khong bao gio toi user)
    ("error_codes.py", "Ly do '3' khong nam trong bang co dinh (3) - khong duoc them ly do moi tuy tien"),
    # khoa kenh noi bo worker trinh duyet (bat trong _worker_main, ghi log)
    ("google_browser.py", "thieu khoa kenh worker"),
    # V168-NEXT-6f: doc trang qua han (BrowserReadTimeout) -> bat ngay trong vong doc cua worker (doc lai / tai lai /
    # nang cua so + bao user bang chuoi co dau), khong bao gio toi user nguyen van
    ("google_browser.py", "doc trang qua 3 s"),
    ("google_browser.py", "lan doc trang truoc van chua xong"),
    # loi nhom doan -> bat ngay, canh bao chi mang MA LOI (pdf_translate V-raw)
    ("pdf_translate.py", "o bang: khong ghep duoc ban dich"),
    ("pdf_translate.py", "chu thich bang/hinh: ban dich trong"),
    ("pdf_translate.py", "[3] doan/tieu de bi tu choi - giu ca doan goc"),
    # phan tich tag phien ban (update._parse bat, tra None)
    ("update.py", "khong phai tag version: 3"),
}


def _raw_vi(s):
    if not s or VI.search(s):
        return False
    return sum(1 for w in re.findall(r"[a-z]+", s.lower()) if w in _VIW) >= 2


_errs = []
for _f in sorted(glob.glob(os.path.join(ROOT, "app", "*.py"))):
    _tree = ast.parse(open(_f, encoding="utf-8").read())
    for _n in ast.walk(_tree):
        _c = []
        if isinstance(_n, ast.Raise) and isinstance(_n.exc, ast.Call) and _n.exc.args:
            _c.append(_n.exc.args[0])
        elif isinstance(_n, ast.Call):
            _fn = ast.unparse(_n.func)
            if _fn.startswith("messagebox.") or _fn.endswith("set_status"):
                _c.extend(_n.args)
        for _a in _c:
            _s = render(_a)
            if _raw_vi(_s):
                _errs.append((os.path.basename(_f), _n.lineno, _s))
check("G3 quet chuoi loi khong dau tim thay (>= 40)", len(_errs) >= 40, len(_errs))
_bad = []
for _fn, _ln, _s in _errs:
    if (_fn, _s) in _INTERNAL:
        continue
    _vu = W.for_user(_s, "vi")
    _ok = _vu != _s and VI.search(_vu)
    for _lg in ("en", "fr"):
        _o = W.for_user(_s, _lg)
        _ok = _ok and _o != _s and not VI.search(_o) and not _raw_vi(_o)
    if not _ok:
        _bad.append(f"{_fn}:{_ln} {_s[:90]}")
print(f"G3 chuoi loi khong dau: {len(_errs)} (noi bo {len(_INTERNAL)}) | chua co mau co dau: {len(_bad)}")
for _b in _bad:
    print("   ", _b)
check("G3 moi chuoi loi khong dau toi user deu co mau vi_user co dau + en/fr", not _bad, _bad)
# Moi mau HARDEN: vi_user co dau, en/fr khac vi.
from app import harden_msgs as _HM  # noqa: E402

for _k, _tr in _HM.HARDEN_TEMPLATES.items():
    _shown = _tr.get("vi_user") or _tr["vi"]
    check(f"HARDEN {_k} vi hien thi co dau", bool(VI.search(_shown)), _shown)
    check(f"HARDEN {_k} da gop vao TEMPLATES", W.TEMPLATES.get(_k) is _tr)

# ---------------------------------------------------------------- FIXI-P2 (G3h H-6)
# Lop loi H-6: cau tieng Viet KHONG DAU hien thang cho nguoi dung o giao dien
# TIENG VIET (truoc day test chi kiem en/fr - "Khong dich duoc doan ..." lot qua).
# (a) moi canh bao quet tinh: ban hien thi vi (for_user) khong con tieng Viet khong dau.
_h6 = []
for fn, ln, s in rows:
    _vu = W.for_user(s, "vi")
    if _raw_vi(_vu):
        _h6.append(f"{fn}:{ln} {_vu[:100]}")
print(f"H-6 canh bao hien thi vi con khong dau: {len(_h6)}")
for _b in _h6:
    print("   ", _b)
check("H-6 (a) 0 canh bao hien thi tieng Viet KHONG DAU (giao dien vi)", not _h6, _h6)
# (b) moi mau TEMPLATES: cau hien thi vi (vi_user neu co, khong thi vi) co dau.
_h6b = [k for k, tr in W.TEMPLATES.items() if _raw_vi(tr.get("vi_user") or tr["vi"])]
check("H-6 (b) moi mau warn_i18n: cau hien thi vi co dau", not _h6b, _h6b)
# (c) moi chuoi giao dien i18n vi + tieu de/huong dan ma loi + bao cao chat luong vi co dau.
from app import error_codes as _EC  # noqa: E402
from app import i18n as _I18N  # noqa: E402
from app import quality as _Q  # noqa: E402

# Tieng Viet DUNG ma khong can dau (vd "Trang sau ▶") - khong phai loi H-6.
_NODAU_OK = {"reader_next"}
_h6c = [f"i18n:{k}" for k, v in _I18N.STRINGS["vi"].items()
        if isinstance(v, str) and _raw_vi(v) and k not in _NODAU_OK]
_h6c += [f"error_codes:{c}.{f}" for c, d in _EC.ERROR_CODES.items() for f in ("title", "action")
         if _raw_vi(str(d.get(f) or ""))]
_h6c += [f"quality:{k}" for k, v in _Q.REPORT_TEXT["vi"].items() if _raw_vi(v)]
_h6c += [f"quality.level:{k}" for k, v in _Q.LEVEL_TEXT["vi"].items() if _raw_vi(v)]
print(f"H-6 chuoi giao dien vi khong dau: {len(_h6c)}", _h6c[:20])
check("H-6 (c) 0 chuoi giao dien / ma loi / bao cao tieng Viet KHONG DAU", not _h6c, _h6c)
# (e) chuoi canh bao LUU (bao cao JSON, nhat ky, file bao cao xuat ra) cung co dau:
# office.py truoc day phat "Khong dich duoc doan ..." khong dau. Chi cho phep cac
# chuoi cu da co mau vi_user co dau VA nam ngoai duong Office (liet ke ro).
_RAW_OK_FILES = set()  # FIXI-P2: rong - moi chuoi canh bao phat ra phai co dau
_h6e = [f"{fn}:{ln} {s[:90]}" for fn, ln, s in rows if _raw_vi(s) and fn not in _RAW_OK_FILES]
print(f"H-6 chuoi canh bao luu khong dau: {len(_h6e)}")
for _b in _h6e:
    print("   ", _b)
check("H-6 (e) office/gui/quality...: chuoi canh bao phat ra co dau", not _h6e, _h6e)
# (d) chuoi Office that (office.py phat) -> hien thi vi co dau, giu ly do o chuoi luu.
for _key in ("office_tr_para_v2", "office_wr_para_v2", "office_chart_v2", "office_chart_title_v2",
             "office_cell_v2", "office_comment_v2"):
    _st = W.wmsg(_key, t="Heart failure", w="B12", e="E-OFF-01")
    for _lg in ("vi", "en", "fr"):
        _o = W.for_user(_st, _lg)
        check(f"H-6 (d) {_key} {_lg}: nhan ra mau + khong khong-dau", _o != _st and not _raw_vi(_o)
              and (_lg == "vi" or not VI.search(_o)), _o)

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    sys.exit(1)
