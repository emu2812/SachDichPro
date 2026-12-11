"""Test hoi quy cho nhom UI + phien ban/dong goi (v1.6.4, ap dung VI-Translate).

Cac muc: A-01 (tag workflow local == version app), A-02 (1 nguon version
duy nhat + gate), A-03 (tach job build khoi job publish), A-12 (hop thoai
Chi tiet loi + sao chep bao cao), A-15 (trang thai tung file 7 mau),
B-02 (Them thu muc nhan ca PDF/Office/anh, thu muc rong thi bao ro).

Chay:  python tests/test_apply_ui.py        (phan GUI can man hinh)
      xvfb-run -a python tests/test_apply_ui.py   (chay du ca phan GUI)
Khong can mang.
"""

import importlib
import json
import os
import queue
import re
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# realfix D7 (realpc): ho so tam MOI cho file test nay - HOME + USERPROFILE +
# APPDATA + LOCALAPPDATA + SACHDICH_DATA_DIR (Windows bo qua HOME -> truoc day
# test ghi vao ho so THAT va ui_lang 'fr' lan giua cac file test), chan mang ra
# ngoai, stdout UTF-8 (cp1252). PHAI truoc moi lenh import app.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)

ROOT = os.path.join(os.path.dirname(__file__), "..")
# Sach that 2 trang dung cho test A-20/A-21/A-22.
_REAL_BOOK = os.path.abspath(os.path.join(ROOT, "tests", "real", "real_book.pdf"))
if not os.path.exists(_REAL_BOOK):
    # File that la binary nen khong day len GitHub duoc qua push_files
    # (chi day text) -> checkout tren CI khong co no, lam 8 check GUI
    # fail o run #22 (hang doi rong, file_info (None, None)). Tu tao
    # ban 2 trang tuong duong tai dung duong dan nay: cac check chi can
    # file ton tai, doc duoc 2 trang va co dung luong > 0.
    import fitz  # noqa: E402

    os.makedirs(os.path.dirname(_REAL_BOOK), exist_ok=True)
    _doc = fitz.open()
    _p1 = _doc.new_page()
    _p1.insert_text(
        (72, 72),
        "Journal of Cardiology - Vol 12\n"
        "Heart Failure: A Clinical Review\n"
        "Heart failure affects over 64 million people worldwide.",
        fontsize=11,
    )
    _doc.new_page()
    _doc.save(_REAL_BOOK)
    _doc.close()

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ A-01/A-02
print("== A-01/A-02: mot nguon version + gate tag == version ==")
from app import __version__ as pkg_version  # noqa: E402
from app import config as _config  # noqa: E402

VERSION = _config.VERSION
check("A-01/A-02: app.config.VERSION co gia tri", bool(VERSION), VERSION)
check(
    "A-02: app.__version__ == app.config.VERSION (1 nguon duy nhat)",
    pkg_version == VERSION,
    f"pkg={pkg_version} config={VERSION}",
)
_init_src = _read("app/__init__.py")
check(
    "A-02: app/__init__.py khong dinh nghia literal __version__ rieng",
    not re.search(r'^__version__\s*=\s*"', _init_src, re.M),
    "con literal -> 2 nguon version",
)
check(
    "A-02: app/__init__.py import VERSION tu .config",
    "from .config import VERSION as __version__" in _init_src,
)
_pyproj = _read("pyproject.toml")
_m = re.search(r'^version\s*=\s*"([^"]+)"', _pyproj, re.M)
check(
    "A-02: pyproject.toml version == VERSION",
    bool(_m) and _m.group(1) == VERSION,
    f"pyproject={_m.group(1) if _m else None} VERSION={VERSION}",
)
_readme = _read("README.md")
check(
    "A-02: tieu de README chua dung version",
    f"v{VERSION}" in _readme.splitlines()[0],
    _readme.splitlines()[0][:80],
)

WF_PATH = os.path.join(ROOT, ".github", "workflows", "build-windows.yml")
_wf = _read(".github/workflows/build-windows.yml")
_tag = re.search(r"tag_name:\s*v([0-9.]+)", _wf)
check(
    "A-01: tag workflow local == version app (B-01: truoc day v1.6.2 vs 1.6.3)",
    bool(_tag) and _tag.group(1) == VERSION,
    f"tag={_tag.group(1) if _tag else None} VERSION={VERSION}",
)
check(
    "A-01: ten release trong workflow chua dung version",
    f"SachDich Pro v{VERSION} (Windows)" in _wf,
)

# ------------------------------------------------------------------ A-03
print("== A-03: tach job build khoi job publish ==")
_jobs = re.findall(r"^  (\w+):\s*$", _wf, re.M)
check("A-03: workflow co job publish rieng", "publish" in _jobs, str(_jobs))
check(
    "A-03: job publish needs job build",
    bool(re.search(r"^  publish:\n    needs:\s*\[?build\]?", _wf, re.M)),
)
# Cat khoi build (tu "  build:" den job tiep theo) va khoi publish.
_build_block = _wf.split("  build:")[1].split("\n  publish:")[0] if "  build:" in _wf else ""
_pub_block = _wf.split("  publish:")[1] if "  publish:" in _wf else ""
check(
    "A-03: job build KHONG publish truc tiep (khong co softprops/action-gh-release)",
    "softprops/action-gh-release" not in _build_block,
)
check(
    "A-03: job build upload artifact thay vi publish",
    "actions/upload-artifact" in _build_block,
    _build_block[:200].replace("\n", " "),
)
check(
    "A-03: job publish moi dang release (co softprops/action-gh-release)",
    "softprops/action-gh-release" in _pub_block,
)
check(
    "A-03: job publish tai artifact ve truoc khi dang",
    "actions/download-artifact" in _pub_block,
)
check(
    "A-02: workflow co buoc kiem tra version dong bo truoc khi build",
    "Kiem tra version" in _wf and "tag" in _wf,
)

# ------------------------------------------------------------------ B-02
print("== B-02: Them thu muc nhan ca PDF/Office/anh ==")
from app import gui as _gui  # noqa: E402

_scan = getattr(_gui, "scan_folder_files", None)
check("B-02: co ham scan_folder_files trong app.gui", _scan is not None)
if _scan is not None:
    _d = tempfile.mkdtemp(prefix="sachdich-folder_")
    for _name in (
        "sach.pdf", "hop-dong.docx", "bang.xlsx", "trinh-chieu.pptx",
        "trang1.png", "trang2.jpg", "ghi-chu.txt",
    ):
        open(os.path.join(_d, _name), "w").close()
    # realpc: "con" la ten thiet bi DANH RIENG tren Windows (CON/PRN/AUX/NUL/
    # COM1...) -> os.makedirs vo (WinError 267). Dung ten thu muc thuong.
    os.makedirs(os.path.join(_d, "thu-muc-con"), exist_ok=True)
    open(os.path.join(_d, "thu-muc-con", "trong.pdf"), "w").close()
    _found = _scan(_d)
    check(
        "B-02: thu muc hon hop -> nhan du 6 file PDF/Office/anh (khong de quy)",
        len(_found) == 6,
        f"tim duoc {len(_found)}: {[os.path.basename(p) for p in _found]}",
    )
    check(
        "B-02: file .txt bi loai",
        not any(p.endswith(".txt") for p in _found),
    )
    check(
        "B-02: file trong thu muc con KHONG bi lay (khong de quy)",
        not any("trong.pdf" in p for p in _found),
    )
    check(
        "B-02: ket qua sap xep theo ten",
        [os.path.basename(p) for p in _found] == sorted(os.path.basename(p) for p in _found),
    )
    _d_empty = tempfile.mkdtemp(prefix="sachdich-folder-empty_")
    check("B-02: thu muc rong -> []", _scan(_d_empty) == [])
    _d_txt = tempfile.mkdtemp(prefix="sachdich-folder-txt_")
    open(os.path.join(_d_txt, "chi-co.txt"), "w").close()
    check("B-02: thu muc chi co .txt -> []", _scan(_d_txt) == [])
    _d_case = tempfile.mkdtemp(prefix="sachdich-folder-case_")
    open(os.path.join(_d_case, "SACH.PDF"), "w").close()
    open(os.path.join(_d_case, "Anh.JPG"), "w").close()
    check(
        "B-02: duoi file HOA van nhan (.PDF/.JPG)",
        len(_scan(_d_case)) == 2,
        str(_scan(_d_case)),
    )

# ------------------------------------------------------------------ A-15
print("== A-15: trang thai tung file 7 mau (+ skipped o v1.6.5) ==")
_STATUS_KEYS = (
    "pending", "ocr", "translating", "done",
    "ocr_error", "translate_error", "warning", "skipped",
)
_psk = getattr(_gui, "page_status_key", None)
_fsk = getattr(_gui, "file_status_key_for_pages", None)
_fss = getattr(_gui, "file_status_style", None)
check("A-15: co ham page_status_key", _psk is not None)
check("A-15: co ham file_status_key_for_pages", _fsk is not None)
check("A-15: co ham file_status_style", _fss is not None)
if _psk is not None:
    _cases = [
        ({"orig": "", "trans": "", "warnings": []}, "pending"),
        ({"orig": "text", "trans": "", "warnings": []}, "translating"),
        ({"orig": "text", "trans": "ban dich", "warnings": []}, "done"),
        ({"orig": "text", "trans": "ban dich", "warnings": ["w1"]}, "warning"),
        ({"orig": "", "trans": "", "warnings": ["loi"], "ocr_error": True}, "ocr_error"),
        ({"orig": "text", "trans": "", "warnings": ["loi"], "translate_error": True}, "translate_error"),
    ]
    for _page, _want in _cases:
        check(f"A-15: page_status_key {_page} -> {_want}", _psk(_page) == _want, str(_psk(_page)))
    # loi dich uu tien hon canh bao; loi OCR uu tien hon canh bao.
    check(
        "A-15: translate_error thang canh bao",
        _psk({"orig": "t", "trans": "", "warnings": ["w"], "translate_error": True}) == "translate_error",
    )
if _fsk is not None:
    check("A-15: file rong -> pending", _fsk([]) == "pending")
    check(
        "A-15: file toan trang xong -> done",
        _fsk([{"trans": "a"}, {"trans": "b"}]) == "done",
    )
    check(
        "A-15: file co 1 trang loi dich -> translate_error",
        _fsk([{"trans": "a"}, {"trans": "", "translate_error": True}]) == "translate_error",
    )
    check(
        "A-15: file co 1 trang loi OCR -> ocr_error",
        _fsk([{"trans": "a"}, {"ocr_error": True}]) == "ocr_error",
    )
    check(
        "A-15: file co canh bao -> warning",
        _fsk([{"trans": "a"}, {"trans": "b", "warnings": ["w"]}]) == "warning",
    )
    # v1.6.6 (CI run #27): trang trang that su (blank) tinh la xong -
    # sach 1 trang chu + 1 trang trang phai ra 'done', khong 'chua xong'.
    check(
        "v1.6.6: trang trang (blank) -> done",
        _psk({"orig": "", "trans": "", "warnings": [], "blank": True}) == "done",
    )
    check(
        "v1.6.6: file 1 trang dich + 1 trang trang -> done",
        _fsk([{"trans": "a"}, {"orig": "", "trans": "", "warnings": [], "blank": True}])
        == "done",
    )
    check(
        "v1.6.6: trang chua xu ly (khong blank) van la pending, khong done",
        _psk({"orig": "", "trans": "", "warnings": []}) == "pending",
    )

# v1.6.6 (CI run #27): pdf_page_is_blank chi True khi trang KHONG co chu,
# KHONG anh, KHONG net ve - trang scan (co anh) OCR hong van phai bao loi.
import fitz as _fitz_blank  # noqa: E402

from app.pdf_tools import pdf_page_is_blank as _is_blank  # noqa: E402

_blank_dir = tempfile.mkdtemp(prefix="sachdich-blank_")
_bd = _fitz_blank.open()
_bd.new_page()  # 0: trang trang
_bp1 = _bd.new_page()  # 1: co chu
_bp1.insert_text((72, 72), "Hello", fontsize=11)
_bp2 = _bd.new_page()  # 2: co anh
_pix = _fitz_blank.Pixmap(_fitz_blank.csRGB, _fitz_blank.IRect(0, 0, 20, 20), 0)
_pix.clear_with(200)
_bp2.insert_image(_fitz_blank.Rect(50, 50, 400, 400), pixmap=_pix)
_bp3 = _bd.new_page()  # 3: chi co net ve (chu ve bang duong cong)
_bp3.draw_line((50, 50), (300, 300))
_blank_pdf = os.path.join(_blank_dir, "blank.pdf")
_bd.save(_blank_pdf)
_bd.close()
check("v1.6.6: pdf_page_is_blank trang trang -> True", _is_blank(_blank_pdf, 0) is True)
check("v1.6.6: pdf_page_is_blank trang co chu -> False", _is_blank(_blank_pdf, 1) is False)
check("v1.6.6: pdf_page_is_blank trang co anh -> False", _is_blank(_blank_pdf, 2) is False)
check("v1.6.6: pdf_page_is_blank trang co net ve -> False", _is_blank(_blank_pdf, 3) is False)
check(
    "v1.6.6: pdf_page_is_blank file khong mo duoc -> False (an toan)",
    _is_blank(os.path.join(_blank_dir, "khong-co.pdf"), 0) is False,
)
if _fss is not None:
    _bgs, _fgs = set(), set()
    for _k in _STATUS_KEYS:
        _bg, _fg = _fss(_k, dark=False)
        _bgs.add(_bg)
        _fgs.add(_fg)
        check(f"A-15: mau nen/fg hop le cho {_k}", bool(_bg) and bool(_fg) and _bg != _fg, f"{_bg}/{_fg}")
    check("A-15: 8 trang thai co 8 mau nen KHAC NHAU", len(_bgs) == 8, str(sorted(_bgs)))
    _bgs_d = {_fss(_k, dark=True)[0] for _k in _STATUS_KEYS}
    check("A-15: che do toi cung co 8 mau nen khac nhau", len(_bgs_d) == 8, str(sorted(_bgs_d)))
    check(
        "A-15: trang thai la tra ve pending",
        _fss("trang_thai_la")[0] == _fss("pending")[0],
    )

# Nhan trang thai du 3 ngon ngu (kiem tra truc tiep STRINGS, khong qua
# get() de tranh roi ve tieng Viet lam gia ket qua).
from app.i18n import STRINGS  # noqa: E402

for _k in _STATUS_KEYS:
    _key = f"status_file_{_k}"
    for _lang in ("vi", "en", "fr"):
        check(
            f"A-15: nhan {_key} co trong { _lang}",
            _key in STRINGS[_lang] and STRINGS[_lang][_key].strip() != "",
        )
    check(
        f"A-15: nhan {_key} en/fr khac vi (da dich that, khong roi ve vi)",
        _key in STRINGS["en"]
        and _key in STRINGS["fr"]
        and STRINGS["en"][_key] != STRINGS["vi"][_key]
        and STRINGS["fr"][_key] != STRINGS["vi"][_key],
        f"en={STRINGS['en'].get(_key)!r} fr={STRINGS['fr'].get(_key)!r}",
    )

# ------------------------------------------------------------------ V1 (consolidate)
print("== V1: kieu song ngu + clear_verification_defer + spec handoff + pill cap nhat ==")
check(
    "V1/A-23: config mac dinh bilingual_style='side-by-side'",
    _config.DEFAULT_SETTINGS.get("bilingual_style") == "side-by-side",
    str(_config.DEFAULT_SETTINGS.get("bilingual_style")),
)
_spec = _read("SachDichPro.spec")
check("V1/A-30: spec hiddenimports co 'app.handoff'", '"app.handoff"' in _spec)
from app.translator import Translator as _Tr  # noqa: E402

check(
    "V1/E: Translator co clear_verification_defer",
    hasattr(_Tr, "clear_verification_defer"),
)
from app import update as _upd  # noqa: E402

_ust = _upd.update_state()
check(
    "V1/A-26: update_state() tra ve dict co status",
    isinstance(_ust, dict) and "status" in _ust,
    str(_ust),
)
check(
    "V1/A-26: tren Linux update_state la 'unsupported' (khong tu cap nhat)",
    _ust.get("status") == "unsupported",
    str(_ust),
)
check(
    "V1/A-26: is_newer so sanh dung (0.9.0 < 0.10.0)",
    _upd.is_newer("0.10.0", "0.9.0") and not _upd.is_newer("0.9.0", "0.10.0"),
)
_req = _read("requirements.txt")
check(
    "V1/DnD: requirements.txt pin tkinterdnd2",
    re.search(r"^tkinterdnd2==\d+\.\d+\.\d+", _req, re.M) is not None,
    _req,
)
_gui_src = _read("app/gui.py")
check(
    "V1/DnD: bo chan frozen cho tkinterdnd2 (da chung minh dong goi an toan)",
    "khong dung DnD trong ban dong goi" not in _gui_src,
)
_V1_KEYS = (
    "lbl_bilingual_style",
    "bilingual_style_side",
    "bilingual_style_alt",
    "bilingual_style_layers",
    "verify_title",
    "verify_body",
    "verify_btn_verified",
    "verify_btn_later",
    "verify_btn_reopen",
    "verify_still_blocked_title",
    "verify_still_blocked_body",
    "update_pill_available",
    "update_pill_staged",
    "update_pill_unsupported",
    "update_pill_downloading",
    "update_confirm_install_title",
    "update_confirm_install_body",
    "update_error",
)
for _k in _V1_KEYS:
    for _lang in ("vi", "en", "fr"):
        check(
            f"V1: khoa {_k} co trong {_lang}",
            _k in STRINGS[_lang] and STRINGS[_lang][_k].strip() != "",
        )
    check(
        f"V1: khoa {_k} en/fr khac vi (da dich that)",
        _k in STRINGS["en"]
        and _k in STRINGS["fr"]
        and STRINGS["en"][_k] != STRINGS["vi"][_k]
        and STRINGS["fr"][_k] != STRINGS["vi"][_k],
        f"en={STRINGS['en'].get(_k)!r} fr={STRINGS['fr'].get(_k)!r}",
    )

print(f"\nTONG (khong GUI): {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAIL:", failed)

# ------------------------------------------------------------------ GUI (can Xvfb)
print("== GUI: hop Chi tiet loi + trang thai file + Them thu muc ==")
try:
    import tkinter as tk
    from unittest import mock

    def _run_gui(ui_lang="vi"):
        with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"ui_lang": ui_lang}, f)
        return _gui.App()

    try:
        _app = _run_gui("vi")
        _has_gui = True
    except tk.TclError as _e:
        _has_gui = False
        print(f"  (bo qua test GUI: khong co man hinh: {_e})")

    if _has_gui:
        # ---- A-14 (gop): GUI dung cooldown ghi dia (nho block qua lan chay)
        from app.translator import ProviderCooldown as _PC  # noqa: E402

        _cd = getattr(getattr(_app, "translator", None), "cooldown", None)
        check(
            "A-14 (gop): GUI Translator dung ProviderCooldown ghi dia",
            isinstance(_cd, _PC) and bool(getattr(_cd, "disk", False)),
            f"cooldown={type(_cd).__name__} disk={getattr(_cd, 'disk', None)}",
        )
        # ---- A-12: hop Chi tiet loi
        check("A-12: App co phuong thuc show_error_details", hasattr(_app, "show_error_details"))
        # Tich hop ma loi that tu app/error_codes.py (nhom backend): neu
        # module da co thi _error_info phai tra duoc tom tat + loi khuyen.
        try:
            from app import error_codes as _ec  # noqa: F401

            _has_ec = True
        except ImportError:
            _has_ec = False
        if _has_ec:
            _s, _a = _app._error_info("E-OCR-02")
            check(
                "A-12: _error_info('E-OCR-02') tra duoc tom tat + loi khuyen tu error_codes.py",
                bool(_s) and bool(_a),
                f"summary={_s!r} advice={_a!r}",
            )
            _s2, _a2 = _app._error_info("E-KHONG-CO")
            check("A-12: _error_info ma la tra (None, None)", (_s2, _a2) == (None, None))
        else:
            print("  (bo qua tich hop error_codes: module chua co)")
        _err = {
            "code": "E-UNK-99",
            "file": "sach-y-khoa.pdf",
            "summary": "Loi chua xac dinh khi xuat file",
            "advice": "Thu dong file dich dang mo roi xuat lai.",
            "details": "Traceback (test): FakeError o buoc ghi file",
            "log_path": "/tmp/sachdich-test.log",
        }
        if hasattr(_app, "_build_error_report"):
            _rep = _app._build_error_report(_err)
            check("A-12: bao cao loi chua phien ban app", VERSION in _rep, _rep[:120])
            check("A-12: bao cao loi chua ma loi", "E-UNK-99" in _rep)
            check("A-12: bao cao loi chua ten file", "sach-y-khoa.pdf" in _rep)
            check("A-12: bao cao loi chua thong tin Python", "Python" in _rep)
            check("A-12: bao cao loi chua duong dan log", "/tmp/sachdich-test.log" in _rep)
            check("A-12: bao cao loi chua chi tiet ky thuat", "FakeError" in _rep)
        else:
            check("A-12: App co _build_error_report", False)
        if hasattr(_app, "show_error_details"):
            _app.show_error_details(_err)
            _app.update_idletasks()
            _app.update()
            _dlg = getattr(_app, "_error_dialog", None)
            check("A-12: hop Chi tiet loi mo duoc", _dlg is not None and _dlg.winfo_exists())
            if _dlg is not None:
                check(
                    "A-12: tieu de hop chua ma loi",
                    "E-UNK-99" in _dlg.title(),
                    _dlg.title(),
                )
                _geo = _dlg.geometry()
                # fix45 E6: hop gian theo noi dung + ti le man hinh (_place_dialog),
                # khong con co dinh 640x500 (125% thi chu bi cat) -> kiem khoang
                # hop ly va nam tron trong man hinh.
                _gw, _gh = (int(v) for v in _geo.split("+")[0].split("x"))
                check(
                    "A-12: hop co kich thuoc hop ly (>=640x500, nam trong man hinh)",
                    640 <= _gw <= _dlg.winfo_screenwidth() and 500 <= _gh <= _dlg.winfo_screenheight(),
                    _geo,
                )
                # Hoi quy anh chup Xvfb: o text ScrolledText mac dinh cao
                # ~24 dong day nut Sao chep xuong duoi mep hop (500px) -
                # nut phai nam gon trong hop.
                _copy_btn0 = getattr(_app, "_error_copy_btn", None)
                if _copy_btn0 is not None:
                    _btn_bottom = (
                        _copy_btn0.winfo_rooty() + _copy_btn0.winfo_height()
                    )
                    _dlg_bottom = _dlg.winfo_rooty() + _dlg.winfo_height()
                    check(
                        "A-12: nut Sao chep nam gon trong hop (khong bi day ra ngoai)",
                        _btn_bottom <= _dlg_bottom,
                        f"nut bottom={_btn_bottom} hop bottom={_dlg_bottom}",
                    )
                _txt = getattr(_app, "_error_report_text", None)
                check(
                    "A-12: o text bao cao chua du ma loi + loi khuyen",
                    _txt is not None
                    and "E-UNK-99" in _txt.get("1.0", "end")
                    and "Thu dong file" in _txt.get("1.0", "end"),
                )
                _copy_btn = getattr(_app, "_error_copy_btn", None)
                check("A-12: co nut Sao chep bao cao", _copy_btn is not None)
                if _copy_btn is not None:
                    _copy_btn.invoke()
                    _app.update()
                    try:
                        _clip = _app.clipboard_get()
                    except tk.TclError:
                        _clip = ""
                    check(
                        "A-12: nut Sao chep dua dung bao cao vao clipboard",
                        _clip == _app._error_report,
                        f"clipboard {len(_clip)} ky tu, report {len(_app._error_report)} ky tu",
                    )
                _dlg.destroy()
        # Hop loi voi ma that (khong truyen advice): phai lay loi khuyen
        # that tu error_codes.py, khong roi ve chuoi chung.
        if hasattr(_app, "show_error_details") and _has_ec:
            _app.show_error_details({"code": "E-OCR-02", "file": "scan.pdf", "details": "test"})
            _app.update_idletasks()
            _app.update()
            _txt2 = getattr(_app, "_error_report_text", None)
            check(
                "A-12: hop loi E-OCR-02 hien loi khuyen that tu error_codes.py",
                _txt2 is not None and "OCR" in _txt2.get("1.0", "end"),
                (_txt2.get("1.0", "end")[:150] if _txt2 is not None else "khong co o text"),
            )
            _dlg2 = getattr(_app, "_error_dialog", None)
            if _dlg2 is not None:
                _dlg2.destroy()
        # ---- A-15: trang thai file trong danh sach
        check("A-15: App co _refresh_file_list", hasattr(_app, "_refresh_file_list"))
        check("A-15: App co _set_file_status", hasattr(_app, "_set_file_status"))
        # Hoi quy anh chup Xvfb: cot Trang thai rong 150 lam cat chu
        # "Canh bao (1 canh bao)" - phai du rong cho nhan dai nhat.
        check(
            "A-15: cot Trang thai du rong (>=190) de khong cat nhan",
            int(_app.page_tree.column("state", "width")) >= 190,
            str(_app.page_tree.column("state", "width")),
        )
        if hasattr(_app, "_refresh_file_list"):
            _f1 = "/tmp/sach-a.pdf"
            _f2 = "/tmp/sach-b.pdf"
            _app.files = [_f1, _f2]
            _app.file_statuses = {}
            _app._refresh_file_list()
            _app.update_idletasks()
            check(
                "A-15: hang doi co du 2 dong",
                len(_app._queue_rows) == 2,
                str(sorted(_app._queue_rows)),
            )
            _items = [_app.queue_row_text(f) for f in (_f1, _f2)]
            check(
                "A-15: dong file hien nhan trang thai cho",
                all("Chờ" in it for it in _items),
                str(_items),
            )
            _bg0 = _app.queue_row_badge_bg(_f1)
            _pend_bg = _gui.file_status_style("pending", dark=False)[0]
            check(
                "A-15: badge file cho co mau nen xam pending",
                _bg0 == _pend_bg,
                f"{_bg0} vs {_pend_bg}",
            )
            if hasattr(_app, "_set_file_status"):
                _app._set_file_status(_f1, "done")
                _app._set_file_status(_f2, "ocr_error")
                _app.update_idletasks()
                check(
                    "A-15: badge file xong doi mau xanh done",
                    _app.queue_row_badge_bg(_f1)
                    == _gui.file_status_style("done", dark=False)[0],
                    _app.queue_row_badge_bg(_f1),
                )
                check(
                    "A-15: badge file loi OCR doi mau do ocr_error",
                    _app.queue_row_badge_bg(_f2)
                    == _gui.file_status_style("ocr_error", dark=False)[0],
                    _app.queue_row_badge_bg(_f2),
                )
                check(
                    "A-15: nhan dong file xong doi theo trang thai",
                    "Dịch xong" in _app.queue_row_text(_f1),
                    _app.queue_row_text(_f1),
                )
                # A-21: trang thai "Da bo qua" (them o v1.6.5).
                _app._set_file_status(_f1, "skipped")
                _app.update_idletasks()
                check(
                    "A-21: dong file bo qua hien 'Đã bỏ qua'",
                    "Đã bỏ qua" in _app.queue_row_text(_f1),
                    _app.queue_row_text(_f1),
                )
                check(
                    "A-21: badge skipped co mau rieng (khac pending)",
                    _app.queue_row_badge_bg(_f1)
                    != _gui.file_status_style("pending", dark=False)[0],
                    _app.queue_row_badge_bg(_f1),
                )
        # ---- A-15: bang trang co tag mau theo trang thai
        if hasattr(_app, "_refresh_tree"):
            _app.pages = [
                {"page_no": 0, "file": "a.pdf", "source": "/tmp/a.pdf", "page_in_file": 0,
                 "orig": "t", "trans": "d", "ocr_conf": 99, "reviewed": False, "warnings": []},
                {"page_no": 1, "file": "a.pdf", "source": "/tmp/a.pdf", "page_in_file": 1,
                 "orig": "", "trans": "", "ocr_conf": 0, "reviewed": False,
                 "warnings": ["loi ocr"], "ocr_error": True},
                {"page_no": 2, "file": "a.pdf", "source": "/tmp/a.pdf", "page_in_file": 2,
                 "orig": "t", "trans": "d", "ocr_conf": 90, "reviewed": False,
                 "warnings": ["canh bao"]},
            ]
            _app._refresh_tree()
            _app.update_idletasks()
            _rows = _app.page_tree.get_children()
            check("A-15: bang trang co du 3 dong", len(_rows) == 3, str(len(_rows)))
            if len(_rows) == 3:
                _tags = [_app.page_tree.item(r, "tags") for r in _rows]
                check("A-15: dong xong co tag done", "done" in _tags[0], str(_tags[0]))
                check("A-15: dong loi OCR co tag ocr_error", "ocr_error" in _tags[1], str(_tags[1]))
                check("A-15: dong canh bao co tag warning", "warning" in _tags[2], str(_tags[2]))
                _vals = [_app.page_tree.item(r, "values") for r in _rows]
                check(
                    "A-15: cot trang thai dong loi OCR hien chu loi OCR",
                    "OCR" in str(_vals[1][2]),
                    str(_vals[1]),
                )
        # ---- B-02: Them thu muc qua GUI
        _d_mix = tempfile.mkdtemp(prefix="sachdich-gui-folder_")
        for _name in ("sach.pdf", "hop-dong.docx", "trang1.png", "ghi-chu.txt"):
            open(os.path.join(_d_mix, _name), "w").close()
        _app.files = []
        _app.file_statuses = {}
        _app._refresh_file_list()
        with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_d_mix):
            with mock.patch.object(_gui.messagebox, "showwarning") as _mw:
                _app._add_folder()
        check(
            "B-02: Them thu muc hon hop them du 3 file (pdf/docx/png, loai txt)",
            len(_app.files) == 3,
            str([os.path.basename(p) for p in _app.files]),
        )
        check("B-02: thu muc co file thi KHONG hien canh bao", not _mw.called)
        _d_txt_only = tempfile.mkdtemp(prefix="sachdich-gui-folder-txt_")
        open(os.path.join(_d_txt_only, "chi-co.txt"), "w").close()
        with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_d_txt_only):
            with mock.patch.object(_gui.messagebox, "showwarning") as _mw2:
                _app._add_folder()
        check("B-02: thu muc chi co .txt thi them 0 file", len(_app.files) == 3)
        check("B-02: thu muc khong co file nhan duoc thi BAO RO (hien canh bao)", _mw2.called)
        if _mw2.called:
            _warn_text = str(_mw2.call_args)
            check(
                "B-02: canh bao neu ro thu muc + loai file chap nhan",
                "chi-co" in _warn_text or ".txt" in _warn_text or "PDF" in _warn_text,
                _warn_text[:200],
            )
        # Them lai cung thu muc: khong nhan doi, khong canh bao vo co.
        with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_d_mix):
            with mock.patch.object(_gui.messagebox, "showwarning") as _mw3:
                _app._add_folder()
        check("B-02: them lai thu muc cu khong nhan doi file", len(_app.files) == 3)
        check("B-02: them lai (toan file trung) khong hien canh bao", not _mw3.called)
        # ---- A-11 (gop) - SUA 1.6.8.2 N10: quy tac user "khong bao gio ghi de ban dich" (MEMORY Save options
        # 2026-11-26 "never overwrite"). Ban cu: o "Ghi de" tat -> xuat nhieu file LANG LE BO QUA file da co, bat -> LANG
        # LE GHI DE. Nay: bo o danh dau, luon tao ten moi "(2)"; chi ghi de khi chinh user chon ten do trong hop Luu.
        check(
            "A-11: _current_options co khoa overwrite = False (luon)",
            _app._current_options().get("overwrite") is False,
        )
        import time as _time

        import app.pdf_translate as _pt

        _d_out = tempfile.mkdtemp(prefix="sachdich-gui-layout_")
        _seen_opts = []
        _seen_dst = []

        def _fake_layout(src, dst, tr, opts, tess=None, progress=None):
            _seen_opts.append(dict(opts))
            _seen_dst.append(dst)
            return {
                "src": os.path.basename(src),
                "pages": 1,
                "status": "ok",
                "translated_blocks": 1,
                "skipped_blocks": 0,
                "warnings": [],
                "failure_reasons": {},
                "preserved_pages": [],
                "scan_pages": [],
                "audit": None,
            }

        _p2 = os.path.join(_d_mix, "sach2.pdf")
        open(_p2, "w").close()
        _app.files = [os.path.join(_d_mix, "sach.pdf"), _p2]
        _app.file_statuses = {}
        _app._refresh_file_list()
        with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_d_out):
            with mock.patch.object(_pt, "translate_pdf_layout", side_effect=_fake_layout):
                _app._export_layout()
                _deadline = _time.time() + 10
                while len(_seen_opts) < 2 and _time.time() < _deadline:
                    _time.sleep(0.05)
        check(
            "A-11: xuat batch goi dung 2 file",
            len(_seen_opts) == 2,
            str(len(_seen_opts)),
        )
        if len(_seen_opts) == 2:
            check(
                "A-11: overwrite=False",
                all(o.get("overwrite") is False for o in _seen_opts),
                str([o.get("overwrite") for o in _seen_opts]),
            )
            # file dich da co san o thu muc dich -> ten MOI "(2)", file cu giu nguyen
            _old = list(_seen_dst)
            for _d in _old:
                with open(_d, "w") as _fh:
                    _fh.write("old")
            _seen_opts.clear()
            _seen_dst.clear()
            with mock.patch.object(_gui.filedialog, "askdirectory", return_value=_d_out):
                with mock.patch.object(_pt, "translate_pdf_layout", side_effect=_fake_layout):
                    _app._export_layout()
                    _deadline = _time.time() + 10
                    while len(_seen_opts) < 2 and _time.time() < _deadline:
                        _time.sleep(0.05)
            check(
                "A-11: file da co -> ten moi (2), khong ghi de, khong bo qua",
                len(_seen_dst) == 2 and all(d not in _old and "(2)" in os.path.basename(d) for d in _seen_dst)
                and all(o.get("overwrite") is False for o in _seen_opts),
                str([os.path.basename(d) for d in _seen_dst]),
            )
            check("A-11: file cu con nguyen", all(open(_d).read() == "old" for _d in _old))

        # ------------------------------------------------------------ A-20
        print("== A-20: bo cuc 5 vung tab 1 ==")
        check("A-20: App co 5 vung (header/banner/opts/queue/footer)",
              all(hasattr(_app, _a) for _a in
                  ("_header", "_banner", "_opts_card", "queue_card", "_footer")),
              str([hasattr(_app, _a) for _a in
                   ("_header", "_banner", "_opts_card", "queue_card", "_footer")]))
        # fix45: bo doc OCR (it dung) chuyen sang Cai dat > Nang cao; cua so
        # chinh con 3 menu ngon ngu/chuyen nganh tren CUNG 1 hang.
        _combo_rows = set()
        for _c in (_app.src_combo, _app.dst_combo):  # 1.6.8.3 DON: Chuyen nganh bo khoi man hinh chinh
            try:
                _combo_rows.add(int(_c.grid_info().get("row", -1)))
            except Exception:
                _combo_rows.add(-9)
        check("A-20: 3 menu ngon ngu tren CUNG 1 hang (fix45: OCR -> Nang cao)",
              # 1.6.8.3 DON: o chon bo doc OCR da bo (chi Lens + Google) -> khong con engine_combo
              _combo_rows == {1} and not hasattr(_app, "engine_combo"),
              f"{_combo_rows}")
        check("A-20: tieu de 2 buoc hien o header",
              "2 bước" in _app._header_steps.cget("text"),
              _app._header_steps.cget("text"))
        check("A-20: tieu de 2 buoc noi ro nut mau xanh",
              "màu xanh" in _app._header_steps.cget("text"),
              _app._header_steps.cget("text"))
        # Banner an khi co Tesseract, hien khi khong co.
        _app.tesseract_cmd = "/usr/bin/tesseract"
        _app._refresh_banner()
        _app.update_idletasks()
        check("A-20: banner an khi co Tesseract",
              not _app._banner.winfo_ismapped(), "banner mapped")
        _app.tesseract_cmd = ""
        _app._refresh_banner()
        _app.update_idletasks()
        # 1.6.8.3 R5b (user 11:13): Chi Lens KHONG can Tesseract -> KHONG banner thieu Tesseract (mac dinh Lens+Google)
        check("A-20: Chi Lens: thieu Tesseract KHONG hien banner",
              not _app._banner.winfo_ismapped(), "banner mapped")
        _app.tesseract_cmd = "/usr/bin/tesseract"
        _app._refresh_banner()
        # Trang thai rong: hien huong dan, an khi co file.
        _app.files = []
        _app.file_statuses = {}
        _app._refresh_file_list()
        _app.update_idletasks()
        check("A-20: trang thai rong hien khi chua co file",
              _app._queue_empty is not None and _app._queue_empty.winfo_ismapped(),
              "empty state hidden")
        check("A-20: tieu de hang doi dem 0 file",
              "(0)" in _app.queue_card.cget("text"), _app.queue_card.cget("text"))
        _app.add_paths([_REAL_BOOK])
        _app.update_idletasks()
        check("A-20: trang thai rong an khi co file",
              _app._queue_empty is None or not _app._queue_empty.winfo_ismapped(),
              "empty state still mapped")
        check("A-20: tieu de hang doi dem 1 file",
              "(1)" in _app.queue_card.cget("text"), _app.queue_card.cget("text"))
        check("A-20: nut Dich hien so file (— 1 file)",
              "1 file" in _app.btn_start.cget("text"), _app.btn_start.cget("text"))
        # Chuoi moi phai co du 3 ngon ngu, khong rong.
        _NEW_KEYS = [
            "header_title", "header_steps", "banner_no_tesseract",
            "banner_open_settings", "queue_title", "btn_add_file",
            "btn_clear_all", "btn_open_outdir", "queue_empty_title",
            "queue_empty_sub", "btn_choose_file", "btn_choose_folder",
            "queue_details_pdf", "queue_details_office", "queue_details_image",
            "queue_details_unknown", "queue_details_folder", "btn_open",
            "btn_open_dir", "queue_no_output", "queue_opened",
            "queue_opened_folder", "confirm_clear_title", "confirm_clear_body",
            "log_dropped", "queue_added", "dlg_add_file", "ft_all",
            "chk_bilingual", "hint_careful", "hint_bilingual",
            "btn_start_count_1", "btn_start_count_n", "btn_resume",
            "stage_preparing", "stage_ocr", "stage_layout",
            "stage_translating", "stage_request", "stage_pacing",
            "stage_verification", "stage_verified", "stage_waiting",
            "stage_saving", "stage_bilingual", "progress_pages",
            "batch_summary", "close_confirm_title", "close_confirm_body",
            "close_confirm_close", "close_confirm_continue",
            "status_file_skipped",
        ]
        _SAME_OK = {"header_title", "queue_details_office", "btn_start_count_1"}
        _missing = [k for k in _NEW_KEYS
                    if k not in STRINGS["vi"] or k not in STRINGS["en"]
                    or k not in STRINGS["fr"]]
        check("A-20: chuoi moi co du vi/en/fr", not _missing, str(_missing))
        _empty = [k for k in _NEW_KEYS
                  if not STRINGS["vi"].get(k) or not STRINGS["en"].get(k)
                  or not STRINGS["fr"].get(k)]
        check("A-20: chuoi moi khong rong", not _empty, str(_empty))
        _same = [k for k in _NEW_KEYS if k not in _SAME_OK and
                 (STRINGS["en"].get(k) == STRINGS["vi"].get(k) or
                  STRINGS["fr"].get(k) == STRINGS["vi"].get(k))]
        check("A-20: chuoi moi en/fr that su dich (khac vi)", not _same, str(_same))
        # Nut chinh khoi dong dung van ban cu (test_i18n giu nguyen).
        check("A-20: btn_start van chua 'BẮT ĐẦU'",
              "BẮT ĐẦU" in STRINGS["vi"]["btn_start"], STRINGS["vi"]["btn_start"])

        # ------------------------------------------------------------ DE HIEU
        print("== DE HIEU: nguoi khong ranh may cung hieu ==")
        _app.geometry("1260x920")
        # Chi update_idletasks la du de do kich thuoc/vi tri widget.
        _app.update_idletasks()
        _off = _app.btn_start.winfo_rooty() - _app._scroll_canvas.winfo_rooty()
        check("DE HIEU: nut Dich thay duoc khong can cuon o 1260x920",
              0 <= _off and _off + _app.btn_start.winfo_height()
              <= _app._scroll_canvas.winfo_height(),
              f"off={_off} btn_h={_app.btn_start.winfo_height()} "
              f"canvas_h={_app._scroll_canvas.winfo_height()}")
        # Khong cat chu o cac nut/nhan chinh cua tab 1.
        _trunc = []
        for _w, _name in (
            (_app.btn_start, "btn_start"), (_app.btn_add_file, "btn_add_file"),
            (_app.btn_add_folder, "btn_add_folder"),
            (_app.btn_clear_all, "btn_clear_all"),
            (_app.btn_open_outdir, "btn_open_outdir"),
            (_app._header_steps, "header_steps"),
            (_app.queue_card, "queue_title"),
        ):
            _app.update_idletasks()
            if _w.winfo_reqwidth() > _w.winfo_width() + 2:
                _trunc.append(f"{_name}: req={_w.winfo_reqwidth()} w={_w.winfo_width()}")
        check("DE HIEU: khong cat chu o nut/nhan chinh tab 1", not _trunc, str(_trunc))
        # Khong co thuat ngu kho trong chu hien o tab 1.
        _JARGON = ("PSM", "API", "SQLite", "JSON", "regex", "endpoint",
                   "Traceback", "localhost", "OEM", "LSTM")
        _texts = []
        def _collect(_w):
            try:
                if _w.winfo_class() in ("Label", "Button", "Checkbutton",
                                        "TLabel", "TButton", "TCheckbutton"):
                    _texts.append(str(_w.cget("text")))
                elif _w.winfo_class() == "Text":
                    _texts.append(_w.get("1.0", "end"))
                elif _w.winfo_class() == "TCombobox":
                    _texts.append(str(_w.get()))
            except Exception:
                pass
            for _ch in _w.winfo_children():
                _collect(_ch)
        _collect(_app.tab_translate)
        _found = sorted({j for j in _JARGON if any(j in t for t in _texts)})
        check("DE HIEU: tab 1 khong co thuat ngu kho", not _found, str(_found))
        # Kich ban chuan chi 2 thao tac: tha file (1) + bam Dich (1).
        _app.files = []
        _app.file_statuses = {}
        _app._refresh_file_list()
        _ev_drop = SimpleNamespace(data=_REAL_BOOK)
        _app._on_drop_files(_ev_drop)
        _app.update_idletasks()
        check("DE HIEU: thao tac 1 - tha file them thang vao hang doi",
              _app.files == [_REAL_BOOK], str(_app.files))

        # ------------------------------------------------------------ A-21
        print("== A-21: phim tat, argv, hang doi ==")
        check("A-21: co helper short_name", hasattr(_gui, "short_name"))
        check("A-21: ten ngan giu nguyen",
              _gui.short_name("sach.pdf") == "sach.pdf", _gui.short_name("sach.pdf"))
        _long = "mot-cuon-sach-y-khoa-rat-dai-ten-qua-dai-de-hien.pdf"
        _short = _gui.short_name(_long, limit=44)
        check("A-21: ten dai cat con 44 ky tu", len(_short) == 44,
              f"{len(_short)}: {_short}")
        check("A-21: ten dai giu 12 ky tu cuoi",
              _short.endswith(_long[-12:]), _short)
        check("A-21: format_size 532 B", _gui.format_size(532) == "532 B",
              _gui.format_size(532))
        check("A-21: format_size 1536 -> 1.5 KB",
              _gui.format_size(1536) == "1.5 KB", _gui.format_size(1536))
        check("A-21: format_size 2.5 MB",
              _gui.format_size(2_500_000) == "2.4 MB", _gui.format_size(2_500_000))
        check("A-21: format_size None -> —", _gui.format_size(None) == "—",
              str(_gui.format_size(None)))
        _pgs, _sz = _gui.file_info(_REAL_BOOK)
        check("A-21: file_info PDF that doc 2 trang", _pgs == 2 and _sz > 0,
              f"pages={_pgs} size={_sz}")
        check("A-21: file_info file khong ton tai -> (None, None)",
              _gui.file_info("/tmp/khong-co.pdf") == (None, None),
              str(_gui.file_info("/tmp/khong-co.pdf")))
        # add_paths: khu trung + sap xep + loc kieu khong ho tro.
        _d21 = tempfile.mkdtemp(prefix="sd-a21-")
        _a = os.path.join(_d21, "b-sach.pdf")
        _b = os.path.join(_d21, "a-sach.pdf")
        _c = os.path.join(_d21, "ghi-chu.txt")
        for _p in (_a, _b, _c):
            open(_p, "w").close()
        _app.files = []
        _app.file_statuses = {}
        _n = _app.add_paths([_a, _b, _a, _c, "/tmp/khong-co.pdf"])
        check("A-21: add_paths them 2 file (loai txt + trung + khong ton tai)",
              _n == 2, str(_n))
        check("A-21: hang doi sap xep theo ten",
              _app.files == [_b, _a], str(_app.files))
        _detail = _app._queue_detail_text(_REAL_BOOK)
        check("A-21: dong file hien 2 trang", "2 trang" in _detail, _detail)
        check("A-21: dong file hien dung luong", "KB" in _detail or "MB" in _detail,
              _detail)
        # paths_from_argv: file + thu muc.
        _argv_files = _gui.paths_from_argv([_a, _d21, "/tmp/khong-co.pdf"])
        check("A-21: paths_from_argv mo rong thu muc, loai txt",
              sorted(_argv_files) == sorted([_a, _b]),
              str(_argv_files))
        # Tha file co dau cach trong ten (splitlist xu ly dau ngoac).
        _sp = os.path.join(_d21, "sach co dau cach.pdf")
        open(_sp, "w").close()
        _app.files = []
        _app.file_statuses = {}
        # Tha file co dau cach trong ten: payload that cua tkinterdnd2
        # la dang Tcl-list, duong dan co khoang trang duoc boc bang {}.
        _app._on_drop_files(SimpleNamespace(data=f"{{{_sp}}}"))
        check("A-21: tha file ten co dau cach van nhan",
              _app.files == [_sp], str(_app.files))
        # Phim tat Ctrl+O / Ctrl+Enter da dang ky.
        check("A-21: Ctrl+O da dang ky", bool(_app.bind("<Control-o>")),
              str(_app.bind("<Control-o>"))[:40])
        check("A-21: Ctrl+Enter da dang ky", bool(_app.bind("<Control-Return>")),
              str(_app.bind("<Control-Return>"))[:40])
        # Khong phu thuoc cung vao tkinterdnd2.
        if importlib.util.find_spec("tkinterdnd2") is None:
            check("A-21: khong co tkinterdnd2 thi app van chay (DND_FILES=None)",
                  _gui.DND_FILES is None, str(_gui.DND_FILES))
        # _clear_all: dong y thi xoa, tu choi thi giu.
        _app.files = [_a, _b]
        _app.file_statuses = {}
        _app._refresh_file_list()
        with mock.patch.object(_gui.messagebox, "askyesno", return_value=False):
            _app._clear_all()
        check("A-21: tu choi Xoa tat ca thi giu file", len(_app.files) == 2,
              str(len(_app.files)))
        with mock.patch.object(_gui.messagebox, "askyesno", return_value=True):
            _app._clear_all()
        check("A-21: dong y Xoa tat ca thi het file", len(_app.files) == 0,
              str(len(_app.files)))
        # _remove_one / _remove_file.
        _app.files = [_a, _b]
        _app.file_statuses = {}
        _app._refresh_file_list()
        _app._select_queue_row(_a)
        _app._remove_file()
        check("A-21: Xoa 1 file da chon", _app.files == [_b], str(_app.files))
        # Nho dung 3 lua chon: ui_lang + dst_lang + bilingual; OCR ve mac dinh.
        # 1.6.8.3 DON: giao dien CO DINH tieng Viet (khong con ui_lang_combo / engine_combo)
        _app.dst_combo.set("fr - Français")
        _app.bilingual_var.set(True)
        _app.careful_var.set(True)
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        _s2 = _config.load_settings()
        check("A-21: giao dien co dinh tieng Viet (ui_lang van vi)",
              _s2.get("ui_lang", "vi") == "vi", str(_s2.get("ui_lang")))
        check("A-21: nho ngon ngu dich (fr)",
              _s2.get("dst_lang") == "fr", str(_s2.get("dst_lang")))
        check("A-21: nho song ngu (True)", _s2.get("bilingual") is True,
              str(_s2.get("bilingual")))
        check("A-21: KHONG nho OCR engine (ve auto)",
              _s2.get("ocr_engine") == "auto", str(_s2.get("ocr_engine")))
        check("A-21: KHONG nho OCR can than (ve False)",
              _s2.get("ocr_careful") is False, str(_s2.get("ocr_careful")))
        _app.dst_combo.set("vi - Tiếng Việt")
        _app.bilingual_var.set(False)
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        # _open_file_output: chua co file dich -> False, khong crash.
        check("A-21: mo file dich khi chua co -> False",
              _app._open_file_output(_REAL_BOOK) is False, "returned True")

        # ------------------------------------------------------------ A-22
        print("== A-22: tien do 3 tang + 11 stage ==")
        check("A-22: co dung 11 stage", len(_gui.STAGES) == 11,
              str(sorted(_gui.STAGES)))
        _stage_labels = set()
        for _k in _gui.STAGES:
            _v = STRINGS["vi"].get("stage_" + _k, "")
            _e = STRINGS["en"].get("stage_" + _k, "")
            _f = STRINGS["fr"].get("stage_" + _k, "")
            check(f"A-22: stage {_k} co nhan du 3 ngon ngu",
                  bool(_v) and bool(_e) and bool(_f),
                  f"vi={_v!r} en={_e!r} fr={_f!r}")
            _stage_labels.add(_v)
        check("A-22: 11 stage co nhan vi KHAC NHAU",
              len(_stage_labels) == 11, str(sorted(_stage_labels)))
        # _start_job: indeterminate trong luc chuan bi, roi % trong tieu de.
        def _drain_q():
            _evs = []
            try:
                while True:
                    _evs.append(_app.job_queue.get_nowait())
            except queue.Empty:
                pass
            return _evs
        _drain_q()
        _app.files = [_REAL_BOOK]
        _app.file_statuses = {}
        _app._refresh_file_list()
        _app.update_idletasks()
        _base_title = _app._base_title
        with mock.patch.object(_gui.App, "_run_job",
                               lambda self, files, opts: _time.sleep(1)):
            _app._start_job()
            _app.update_idletasks()
            check("A-22: luc chuan bi thanh tien do chay vo dinh",
                  str(_app.progress.cget("mode")) == "indeterminate",
                  str(_app.progress.cget("mode")))
            check("A-22: nut Dich tat trong luc chay",
                  str(_app.btn_start.cget("state")) == "disabled",
                  str(_app.btn_start.cget("state")))
            _app.job_queue.put(("progress", (5, 10, "translating", "sach.pdf", None)))
            with mock.patch.object(_gui.messagebox, "showinfo"):
                _app._poll_queue()
            _app.update_idletasks()
            check("A-22: co % trong nhan tien do",
                  _app.progress_label.cget("text").startswith("50%"),
                  _app.progress_label.cget("text"))
            check("A-22: co % trong tieu de cua so",
                  "50%" in _app.title(), _app.title())
            check("A-22: thanh tien do chuyen sang determinate",
                  str(_app.progress.cget("mode")) == "determinate",
                  str(_app.progress.cget("mode")))
            # Thu tu stage: chuan bi -> bo cuc -> dich -> cho nha cung cap.
            _seen_stages = []
            for _st, _prov in (("preparing", None), ("layout", None),
                               ("translating", None), ("request", "Google")):
                _app.job_queue.put(("stage", (_st, "", _prov)))
                with mock.patch.object(_gui.messagebox, "showinfo"):
                    _app._poll_queue()
                _seen_stages.append(_app.progress_label.cget("text"))
            check("A-22: stage chuan bi hien truoc",
                  "mở file" in _seen_stages[0].lower(), _seen_stages[0])  # 1.6.8.3 N8: buoc that
            check("A-22: stage bo cuc hien sau",
                  "bố cục" in _seen_stages[1], _seen_stages[1])
            check("A-22: stage dich hien tiep",
                  "đi dịch" in _seen_stages[2], _seen_stages[2])  # 1.6.8.3 N8: 'Đang gửi các đoạn của trang đi dịch'
            check("A-22: stage request hien ten nha cung cap",
                  "Google" in _seen_stages[3], _seen_stages[3])
            # file_progress: dem "12/48" o dong file.
            _app.job_queue.put(("file_progress", (_REAL_BOOK, 12, 48, "translating")))
            with mock.patch.object(_gui.messagebox, "showinfo"):
                _app._poll_queue()
            _app.update_idletasks()
            check("A-22: dong file hien dem 12/48",
                  _app._queue_rows[_REAL_BOOK]["counter"].cget("text") == "12/48",
                  _app._queue_rows[_REAL_BOOK]["counter"].cget("text"))
            # Ket thuc dot: tieu de phuc hoi, nut bat lai.
            _app.job_queue.put(("done", None))
            with mock.patch.object(_gui.messagebox, "showinfo"):
                _app._poll_queue()
            _app.update_idletasks()
            check("A-22: xong dot thi tieu de phuc hoi (khong % tien do)",
                  _app.title() == _base_title
                  and not _app.title().rstrip().endswith("%"),
                  _app.title())
            check("A-22: xong dot thi nut Dich bat lai",
                  str(_app.btn_start.cget("state")) == "normal",
                  str(_app.btn_start.cget("state")))
        # _set_running_locked tat/bat dieu khien.
        _app._set_running_locked(True)
        check("A-22: khoa khi chay -> nut Them file tat",
              str(_app.btn_add_file.cget("state")) == "disabled",
              str(_app.btn_add_file.cget("state")))
        _app._set_running_locked(False)
        check("A-22: mo khoa sau khi chay -> nut Them file bat",
              str(_app.btn_add_file.cget("state")) == "normal",
              str(_app.btn_add_file.cget("state")))
        # _on_close: co job dang chay thi hoi truoc khi dong.
        _fake_thread = mock.Mock()
        _fake_thread.is_alive.return_value = True
        _app.job_thread = _fake_thread
        _app._on_close()
        _app.update_idletasks()
        check("A-22: dang chay ma dong thi hien hop hoi",
              getattr(_app, "_close_dialog", None) is not None and
              _app._close_dialog.winfo_exists(), "no dialog")
        _app._close_dialog_cancel()
        _app.update_idletasks()
        check("A-22: chon Tiep tuc dich thi hop dong, app van song",
              (getattr(_app, "_close_dialog", None) is None or
               not _app._close_dialog.winfo_exists()) and _app.winfo_exists(),
              "dialog still open or app dead")
        _app._on_close()
        _app.update_idletasks()
        with mock.patch.object(_app, "destroy") as _m_destroy:
            _app._close_dialog_confirm()
            check("A-22: chon Dong ung dung thi dong that",
                  _m_destroy.called, "destroy not called")
        _app.job_thread = None
        with mock.patch.object(_app, "destroy") as _m_destroy:
            _app._on_close()
            check("A-22: khong co job thi dong ngay khong hoi",
                  _m_destroy.called, "destroy not called")
        # Trang thai "Da bo qua" qua _export_layout (status skipped).
        _drain_q()
        _seen_skip = []
        def _fake_skip(src, dst, translator, opts, tess_cmd=None, **_kw):  # G-24: progress=
            _seen_skip.append(src)
            return {
                "src": os.path.basename(src),
                "pages": 1, "status": "skipped", "translated_blocks": 0,
                "skipped_blocks": 0, "warnings": [], "failure_reasons": {},
                "preserved_pages": [], "scan_pages": [], "audit": None,
            }
        _app.files = [_REAL_BOOK]
        _app.file_statuses = {}
        _app._refresh_file_list()
        # 1 file PDF -> _export_layout dung asksaveasfilename (khong
        # phai askdirectory nhu truong hop nhieu file o A-11).
        _dst_skip = os.path.join(_d_out, "real_book-vi-layout.pdf")
        with mock.patch.object(
            _gui.filedialog, "asksaveasfilename", return_value=_dst_skip
        ):
            with mock.patch.object(_pt, "translate_pdf_layout", side_effect=_fake_skip):
                _app._export_layout()
                _deadline = _time.time() + 10
                _evs = []
                while _time.time() < _deadline:
                    _evs.extend(_drain_q())
                    if any(k == "layout_done" for k, _ in _evs):
                        break
                    _time.sleep(0.05)
        for _k, _v in _evs:
            _app.job_queue.put((_k, _v))
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._poll_queue()
        _app.update_idletasks()
        check("A-22: file bi bo qua qua xuat layout -> trang thai skipped",
              _app.file_statuses.get(_REAL_BOOK) == "skipped",
              str(_app.file_statuses.get(_REAL_BOOK)))
        check("A-22: dong file bo qua hien 'Đã bỏ qua'",
              "Đã bỏ qua" in _app.queue_row_text(_REAL_BOOK),
              _app.queue_row_text(_REAL_BOOK))
        # Hang doi 30 file: cuon toi file cuoi + lam moi nhanh.
        _d30 = tempfile.mkdtemp(prefix="sd-a22-")
        _many = []
        for _i in range(30):
            _p = os.path.join(_d30, f"sach-{_i:02d}.pdf")
            import shutil as _sh
            _sh.copy(_REAL_BOOK, _p)
            _many.append(_p)
        _t0 = _time.perf_counter()
        _app.add_paths(_many)
        _app.update_idletasks()
        _t1 = _time.perf_counter() - _t0
        check("A-22: them 30 file < 2s (co doc so trang that)",
              _t1 < 2.0, f"{_t1:.2f}s")
        _t0 = _time.perf_counter()
        _app._refresh_file_list()
        _app.update_idletasks()
        _t2 = _time.perf_counter() - _t0
        check("DE HIEU: lam moi hang doi 30 file < 0.5s (khong khung)",
              _t2 < 0.5, f"{_t2:.2f}s")
        _app._queue_ensure_visible(_many[-1])
        _app.update_idletasks()
        _yv = _app.queue_canvas.yview()
        check("A-22: cuon xuong duoc file cuoi (30 file)",
              _yv[1] > 0.5, f"yview={_yv}")
        _app._queue_ensure_visible(_many[0])
        _app.update_idletasks()
        _yv = _app.queue_canvas.yview()
        check("A-22: cuon len duoc file dau",
              _yv[0] < 0.1, f"yview={_yv}")
        # ---- V1 (consolidate): combobox kieu song ngu + trang thai file
        # dang dich + hop xac minh Google (E27) + pill cap nhat + xoa
        # cooldown MyMemory khi doi email.
        _app.files = []
        _app.file_statuses = {}
        _app._refresh_file_list()
        _app.add_paths([_REAL_BOOK])
        _app.update_idletasks()
        # A-23: combobox kieu song ngu.
        check(
            "V1/A-23: co combobox kieu song ngu",
            hasattr(_app, "bilingual_style_combo"),
        )
        check(
            "V1/A-23: mac dinh kieu song ngu la side-by-side",
            _app._bilingual_style_key() == "side-by-side",
            _app._bilingual_style_key(),
        )
        check(
            "V1/A-23: combo tat khi chua tick song ngu",
            str(_app.bilingual_style_combo.cget("state")) == "disabled",
            str(_app.bilingual_style_combo.cget("state")),
        )
        _app.bilingual_var.set(True)
        _app.update_idletasks()
        check(
            "V1/A-23: combo bat khi tick song ngu",
            str(_app.bilingual_style_combo.cget("state")) == "readonly",
            str(_app.bilingual_style_combo.cget("state")),
        )
        _app.bilingual_style_combo.set(_app.t("bilingual_style_alt"))
        check(
            "V1/A-23: chon 'Xen kẽ' -> _current_options tra 'alternating'",
            _app._current_options().get("bilingual_style") == "alternating",
            str(_app._current_options().get("bilingual_style")),
        )
        _app._persist_choices()
        check(
            "V1/A-23: _persist_choices luu bilingual_style",
            _app.settings.get("bilingual_style") == "alternating",
        )
        _app.bilingual_style_combo.set(_app.t("bilingual_style_side"))
        _app.bilingual_var.set(False)
        _app.update_idletasks()
        # Trang thai file dang dich (soat lai quan sat o anh a22-progress):
        # cap nhat tien do (24/48) KHONG duoc ghi de nhan trang thai.
        _app._set_file_status(_REAL_BOOK, "translating")
        _app._update_file_progress(_REAL_BOOK, 24, 48)
        _app.update_idletasks()
        _row_txt = _app.queue_row_text(_REAL_BOOK)
        check(
            "V1: file dang dich hien 'Đang dịch' (khong phai 'Chờ dịch')",
            "Đang dịch" in _row_txt,
            _row_txt,
        )
        check(
            "V1: bo dem file hien 24/48",
            _app._queue_rows[_REAL_BOOK]["counter"].cget("text") == "24/48",
            _app._queue_rows[_REAL_BOOK]["counter"].cget("text"),
        )
        # Keo-tha trong cua so (V1 - tkinterdnd2, da chung minh dong goi
        # PyInstaller an toan + chay duoc ban frozen tren Linux).
        try:
            from tkinterdnd2 import TkinterDnD as _TkDnD  # noqa

            _has_dnd = True
        except ImportError:
            _has_dnd = False
        check(
            "V1/DnD: App dung TkinterDnD.Tk khi co lib",
            (not _has_dnd) or _gui._BASE_TK is _TkDnD.Tk,
            str(_gui._BASE_TK),
        )
        if _has_dnd:
            check(
                "V1/DnD: the hang doi co binding <<Drop>>",
                bool(_app.queue_card.bind("<<Drop>>")),
                str(_app.queue_card.bind("<<Drop>>"))[:60],
            )
            _dnd_tmp = os.path.join(tempfile.mkdtemp(prefix="sd-dnd-"), "sach-dnd.pdf")
            import shutil as _sh2

            _sh2.copy(_REAL_BOOK, _dnd_tmp)
            _n_before = len(_app.files)

            class _DropEv:
                data = "{" + _dnd_tmp + "}"

            _app._on_drop_files(_DropEv())
            check(
                "V1/DnD: tha file vao cua so them duoc file",
                len(_app.files) == _n_before + 1 and _dnd_tmp in _app.files,
                f"{_n_before} -> {len(_app.files)}",
            )
        # Hop xac minh Google (Nhom E) + E27.
        check(
            "V1/E: Translator co mark_google_verified/defer/clear_defer",
            all(
                hasattr(_app.translator, _m)
                for _m in (
                    "mark_google_verified",
                    "defer_google_verification",
                    "clear_verification_defer",
                    "clear_provider_block",
                )
            ),
        )
        _fake_url = "https://translate.google.com/m?sl=auto&tl=vi&q=test"
        _app.translator.last_verification_url = _fake_url
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob:
            _app._maybe_offer_verification()
            _app.update_idletasks()
            _vdlg = getattr(_app, "_verify_dialog", None)
            check(
                "V1/E: co CAPTCHA -> hop xac minh mo duoc",
                _vdlg is not None and _vdlg.winfo_exists(),
            )
            check(
                "V1/E: hop xac minh mo trinh duyet 1 lan",
                _mob.call_count == 1,
                str(_mob.call_count),
            )
            check(
                "V1/E: tieu de hop la 'Google yêu cầu xác minh'",
                "Google yêu cầu xác minh" in _vdlg.title(),
                _vdlg.title(),
            )
        # Nut 'De sau' -> defer + dong hop.
        _app._verify_deferred(_vdlg)
        check(
            "V1/E: bam 'Để sau' -> verification_deferred=True",
            _app.translator.verification_deferred is True,
        )
        check("V1/E: bam 'Để sau' -> hop dong", not _vdlg.winfo_exists())
        # E27: da xac minh 1 lan ma van chan -> KHONG mo lai trinh duyet.
        _app._verified_once = True
        _app.translator.last_verification_url = _fake_url
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob2, mock.patch.object(_gui.messagebox, "showinfo") as _msi:
            _app._maybe_offer_verification()
            check(
                "E27: da xac minh roi ma van chan -> khong mo lai trinh duyet",
                _mob2.call_count == 0,
                str(_mob2.call_count),
            )
            # 1.6.8.2 §11: thong bao KHONG con la hop modal (showinfo chan giao file) ->
            # dong trang thai + thong bao, cung cau chu.
            _ln = getattr(_app, "_last_auto_notice", None)
            check(
                "E27: hien thong bao 'Google vẫn đang chặn' (khong hop chan)",
                (not _msi.called) and _ln is not None and "Google vẫn đang chặn" in str(_ln),
                "showinfo=%s notice=%s" % (_msi.called, str(_ln)[:100]),
            )
            check(
                "E27: co da-xac-minh duoc reset ve False",
                _app._verified_once is False,
            )
        # Nut 'Da xac minh, dich tiep' -> xoa cooldown Google + dich tiep.
        _app.translator.cooldown.mark_blocked("google", seconds=600)
        _app.translator.last_verification_url = _fake_url
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ):
            _app._maybe_offer_verification()
            _vdlg2 = getattr(_app, "_verify_dialog", None)
        with mock.patch.object(_app, "_start_job") as _msj:
            _app._verify_confirmed(_vdlg2)
            check(
                "V1/E: 'Đã xác minh' -> xoa cooldown Google",
                not _app.translator.cooldown.is_blocked("google"),
            )
            check(
                "V1/E: 'Đã xác minh' -> danh dau _verified_once",
                _app._verified_once is True,
            )
            check(
                "V1/E: 'Đã xác minh' -> dich tiep (resume=True)",
                _msj.called and _msj.call_args[1].get("resume") is True,
                str(_msj.call_args),
            )
            check("V1/E: 'Đã xác minh' -> hop dong", not _vdlg2.winfo_exists())
        # Dot bam tay moi xoa co 'de xac minh sau' (chi xoa co, GIU cooldown).
        _app.translator.defer_google_verification()
        _app.translator.cooldown.mark_blocked("google", seconds=600)
        with mock.patch.object(_app, "_run_job", lambda *_a, **_k: None):
            _app._start_job()
        check(
            "V1/E: dot moi xoa co 'de xac minh sau'",
            _app.translator.verification_deferred is False,
        )
        check(
            "V1/E: dot moi GIU cooldown Google (khong goi vo ich)",
            _app.translator.cooldown.is_blocked("google"),
        )
        check("V1/E: dot moi reset _verified_once", _app._verified_once is False)
        # R2: xac minh Google GIUA DOT (khong doi toi cuoi dot).
        import threading as _th
        import time as _time

        def _fake_alive_job():
            # Luong gia dang chay (ngu 30s, daemon) de _poll_queue thay
            # dot dang chay; test tu don no sau.
            _t = _th.Thread(target=_time.sleep, args=(30,), daemon=True)
            _t.start()
            _app.job_thread = _t
            return _t

        def _end_fake_job():
            _app.job_thread = None
            _app._job_pause.clear()
            _app._verify_offered_url = None
            _app._verify_restart_pending = False
            _app.job_stop.clear()

        # 1) Co URL giua dot -> poll mo hop + mo trinh duyet 1 lan + tam dung dot.
        _fake_alive_job()
        _app.translator.last_verification_url = _fake_url
        _app._verified_once = False
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob3:
            _app._poll_queue()
            _app.update_idletasks()
            _vdlg3 = getattr(_app, "_verify_dialog", None)
            check(
                "R2: giua dot co URL xac minh -> hop mo ngay (khong doi cuoi dot)",
                _vdlg3 is not None and _vdlg3.winfo_exists(),
            )
            check(
                "R2: giua dot -> trinh duyet tu mo 1 lan",
                _mob3.call_count == 1,
                str(_mob3.call_count),
            )
            check(
                "R2: giua dot -> dot tam dung (_job_pause set)",
                _app._job_pause.is_set(),
            )
            check(
                "R2: giua dot -> ghi nho URL da mo",
                _app._verify_offered_url == _fake_url,
                str(_app._verify_offered_url),
            )
        # Poll lan nua trong khi hop dang mo -> khong mo hop thu 2 / trinh duyet thu 2.
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob4:
            _app._poll_queue()
            check(
                "R2: hop dang mo -> poll sau khong mo lai trinh duyet",
                _mob4.call_count == 0,
                str(_mob4.call_count),
            )
        # 2) Bam 'De sau' giua dot -> defer + mo khoa + xoa URL (cuoi dot khong hoi lai).
        _app._verify_deferred(_vdlg3)
        check(
            "R2: 'Để sau' giua dot -> verification_deferred=True",
            _app.translator.verification_deferred is True,
        )
        check(
            "R2: 'Để sau' giua dot -> mo khoa dot",
            not _app._job_pause.is_set(),
        )
        check(
            "R2: 'Để sau' giua dot -> xoa URL xac minh",
            _app.translator.last_verification_url is None,
        )
        check("R2: 'Để sau' giua dot -> hop dong", not _vdlg3.winfo_exists())
        # 3) Bam 'Da xac minh' giua dot -> dat co khoi dong lai + dung dot hien tai.
        _app.translator.clear_verification_defer()
        _app.translator.cooldown.mark_blocked("google", seconds=600)
        _app.translator.last_verification_url = _fake_url
        _app._verify_offered_url = None
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ):
            _app._poll_queue()
            _vdlg4 = getattr(_app, "_verify_dialog", None)
        check(
            "R2: mo lai hop giua dot de test nut xac minh",
            _vdlg4 is not None and _vdlg4.winfo_exists(),
        )
        with mock.patch.object(_app, "_start_job") as _msj2:
            _app._verify_confirmed(_vdlg4)
            check(
                "R2: 'Đã xác minh' giua dot -> KHONG goi _start_job ngay (thread van song)",
                not _msj2.called,
            )
        check(
            "R2: 'Đã xác minh' giua dot -> dat co khoi dong lai",
            _app._verify_restart_pending is True,
        )
        check(
            "R2: 'Đã xác minh' giua dot -> dung dot hien tai (job_stop)",
            _app.job_stop.is_set(),
        )
        check(
            "R2: 'Đã xác minh' giua dot -> mo khoa tam dung",
            not _app._job_pause.is_set(),
        )
        check(
            "R2: 'Đã xác minh' giua dot -> xoa cooldown Google",
            not _app.translator.cooldown.is_blocked("google"),
        )
        # 4) Handler 'done' thay co khoi dong lai -> goi resume, KHONG hien bao cao.
        _app.job_thread = None
        _app.job_queue.put(("done", None))
        with mock.patch.object(_app, "_start_job") as _msj3, mock.patch.object(
            _app, "_show_report"
        ) as _msr:
            _app._poll_queue()
            check(
                "R2: het dot co khoi dong lai -> _start_job(resume=True)",
                _msj3.called and _msj3.call_args[1].get("resume") is True,
                str(_msj3.call_args),
            )
            check(
                "R2: het dot co khoi dong lai -> KHONG hien bao cao giua chung",
                not _msr.called,
            )
        check(
            "R2: co khoi dong lai duoc xoa sau khi dung",
            _app._verify_restart_pending is False,
        )
        # 5) E27 giua dot: da xac minh 1 lan -> khong tam dung, khong mo trinh duyet.
        _fake_alive_job()
        _app._verified_once = True
        _app.translator.last_verification_url = _fake_url
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob5:
            _app._poll_queue()
            check(
                "R2/E27: giua dot da xac minh roi -> khong mo trinh duyet",
                _mob5.call_count == 0,
                str(_mob5.call_count),
            )
        check(
            "R2/E27: giua dot da xac minh roi -> khong tam dung dot",
            not _app._job_pause.is_set(),
        )
        check(
            "R2/E27: giua dot da xac minh roi -> khong mo hop",
            not _app._verify_dialog_open(),
        )
        _end_fake_job()
        # 6) Khong co URL -> poll khong lam gi.
        _fake_alive_job()
        _app._verified_once = False
        _app.translator.last_verification_url = None
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob6:
            _app._poll_queue()
            check(
                "R2: giua dot khong co URL -> khong mo hop/trinh duyet",
                _mob6.call_count == 0 and not _app._verify_dialog_open(),
            )
        _end_fake_job()
        # 7) _pause_point (luong nen): co URL moi -> dat co tam dung.
        _app.translator.last_verification_url = _fake_url
        _app._verified_once = False
        _app._verify_offered_url = None
        _app.job_stop.clear()
        _t_pp = _th.Thread(target=_app._pause_point, daemon=True)
        _t_pp.start()
        _time.sleep(0.6)
        check("R2: _pause_point thay URL moi -> tam dung dot", _app._job_pause.is_set())
        _app._job_pause.clear()
        _t_pp.join(timeout=3)
        check("R2: _pause_point thoat khi mo khoa", not _t_pp.is_alive())
        _app.translator.last_verification_url = None
        # 8) Thong bao van chan co so phut cho cu the (E27).
        _app.translator.cooldown.mark_blocked("google", seconds=600)
        _wait = _app._verify_wait_text()
        check(
            "R2/E27: thong bao cho co so phut ('10 phút')",
            "10 phút" in _wait,
            _wait,
        )
        _body = _app.t("verify_still_blocked_body", wait=_wait)
        check(
            "R2/E27: thong bao van chan ghi ro so phut cho",
            "10 phút" in _body,
            _body[:100],
        )
        _app.translator.cooldown.clear("google")
        _app._verified_once = False
        # R2/UI: hop xac minh vua noi dung (khong thua khoang trong xam).
        _app.translator.last_verification_url = _fake_url
        with mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ):
            _app._maybe_offer_verification()
            _app.update_idletasks()
            _vdlg_u = getattr(_app, "_verify_dialog", None)
        check(
            "R2/UI: hop xac minh vua noi dung (cao < 300px, cu 340px)",
            _vdlg_u is not None and _vdlg_u.winfo_height() < 300,
            str(_vdlg_u.winfo_height() if _vdlg_u is not None else None),
        )
        if _vdlg_u is not None:
            _app._verify_deferred(_vdlg_u)
        # R2/UI: log bat dau khong con True/False/engine.
        _log1 = _app.t(
            "log_start", n=1, s="auto", d="vi", sp="general", e="auto", c=""
        )
        _log2 = _app.t(
            "log_start",
            n=1,
            s="auto",
            d="vi",
            sp="general",
            e="auto",
            c=_app.t("log_careful_on"),
        )
        check(
            "R2/UI: log_start khong con True/False/engine",
            "True" not in _log1 and "False" not in _log1 and "engine" not in _log1,
            _log1,
        )
        check(
            "R2/UI: log_start che do doc ky hien bang chu",
            "đọc kỹ" in _log2,
            _log2,
        )
        # R2/UI: tieu de cot OCR % di qua i18n (khong con chu cung trong code).
        check(
            "R2/UI: cot OCR % dung key col_conf",
            _app.page_tree.heading("conf", "text") == _app.t("col_conf"),
            _app.page_tree.heading("conf", "text"),
        )
        # R2/UI: nut Xuat thay duoc khong can cuon (1260x920).
        _app.nb.select(0)
        _app.update_idletasks()
        _app.update()
        _ex = _app._export_card
        check(
            "R2/UI: khung Xuat thay duoc khong can cuon o 1260x920",
            _ex.winfo_y() + _ex.winfo_height() <= _app._scroll_canvas.winfo_height(),
            f"bottom={_ex.winfo_y() + _ex.winfo_height()} "
            f"viewport={_app._scroll_canvas.winfo_height()}",
        )
        # R2/UI: cua so hep tieng Phap (1080 = toi thieu) - footer xuong
        # 2 hang, nut Luu cai dat + checkbox khong bi cat.
        _app_fr = _run_gui("fr")
        _app_fr.geometry("1080x768")
        _app_fr.update_idletasks()
        _app_fr.update()
        # fix45: hang 1 = nut Dich + Dung (+ thanh tien do), hang Google Dich
        # luon nam DUOI (bo cuc co dinh, khong con nhay hang theo be rong).
        check(
            "R2/UI: fr 1080 hep -> hang Google nam duoi nut Dich",
            _app_fr._run_row2.winfo_rooty() - _app_fr._run_row1.winfo_rooty() > 30,
            f"row1y={_app_fr._run_row1.winfo_rooty()} "
            f"row2y={_app_fr._run_row2.winfo_rooty()}",
        )
        check(
            "R2/UI: fr 1080 -> nut Mo file da dich thay du (khong bi bop)",
            _app_fr.btn_open_result.winfo_width()
            >= _app_fr.btn_open_result.winfo_reqwidth(),
            f"w={_app_fr.btn_open_result.winfo_width()} "
            f"req={_app_fr.btn_open_result.winfo_reqwidth()}",
        )
        _app_fr.nb.select(_app_fr.tab_settings)  # 1.6.8.3 DON: bo tab Tu vung -> chi so tab doi
        _app_fr.update_idletasks()
        _app_fr.update()
        check(
            "R2/UI: fr 1080 -> nut Luu cai dat du rong",
            _app_fr.btn_save_settings.winfo_width()
            >= _app_fr.btn_save_settings.winfo_reqwidth(),
            f"w={_app_fr.btn_save_settings.winfo_width()} "
            f"req={_app_fr.btn_save_settings.winfo_reqwidth()}",
        )
        # KEYLESS-ONLY: o "chi dung dich vu mien phi" da bo -> kiem checkbox
        # dai nhat con lai (CHI dich offline) cung quy tac xuong dong.
        _lbl = getattr(_app_fr, "_offline_only_label", None)  # 1.6.8.3 DON: o "Chi dich offline" da bo -> bo qua
        if _lbl is None:
            print("  (SKIP 1.6.8.3: checkbox Chi dich offline da bo)")
        else:
            check(
                "R2/UI: fr 1080 -> chu checkbox dich offline khong tran mep phai",
                _lbl.winfo_rootx() + _lbl.winfo_width()
                <= _app_fr.winfo_rootx() + _app_fr.winfo_width(),
                f"right={_lbl.winfo_rootx() + _lbl.winfo_width()} "
                f"winright={_app_fr.winfo_rootx() + _app_fr.winfo_width()}",
            )
            check(
                "R2/UI: fr 1080 -> checkbox xuong dong that (wraplength <= rong label)",
                0 < _lbl.cget("wraplength") <= _lbl.winfo_width(),
                f"wraplength={_lbl.cget('wraplength')} w={_lbl.winfo_width()}",
            )
        _app_fr.nb.select(0)
        _app_fr.update_idletasks()
        _app_fr.update()

        def _btns(_w):
            _out = []
            for _c in _w.winfo_children():
                if _c.winfo_class() == "TButton":
                    _out.append(_c)
                else:
                    _out.extend(_btns(_c))
            return _out

        _exbtns = _btns(_app_fr._export_card)
        _ex_right = _app_fr._export_card.winfo_rootx() + _app_fr._export_card.winfo_width()
        _ex_bad = [
            _b.cget("text")
            for _b in _exbtns
            if _b.winfo_rootx() + _b.winfo_width() > _ex_right
        ]
        check(
            "R2/UI: fr 1080 -> khong nut Xuat nao tran khung",
            not _ex_bad,
            "; ".join(_ex_bad),
        )
        # R2/UI: khung Xuat thay duoc khong can cuon ca o 1080x768 tieng
        # Phap (cua so nho nhat + ngon ngu dai nhat).
        _ex_bottom = (
            _app_fr._export_card.winfo_rooty() + _app_fr._export_card.winfo_height()
        )
        _win_bottom = _app_fr.winfo_rooty() + _app_fr.winfo_height()
        check(
            "R2/UI: fr 1080 -> khung Xuat thay duoc khong can cuon",
            _ex_bottom <= _win_bottom,
            f"export_bottom={_ex_bottom} win_bottom={_win_bottom}",
        )
        check(
            "R2/UI: fr 1080 -> vung trong hang doi gon (bo cuc ngang)",
            _app_fr._queue_empty.winfo_height() <= 115,
            f"h={_app_fr._queue_empty.winfo_height()}",
        )
        _app_fr.geometry("1260x920")
        # Chon lai tab 1 truoc khi do: footer o tab an thi khong nhan
        # su kien Configure (chua map) nen trang thai wrap khong doi.
        _app_fr.nb.select(0)
        _app_fr.update_idletasks()
        _app_fr.update()
        _g_right = (
            _app_fr.btn_open_google.winfo_rootx() + _app_fr.btn_open_google.winfo_width()
        )
        check(
            "R2/UI: fr 1260 -> hang Google Dich gon 1 dong, khong tran khung",
            abs(_app_fr.btn_open_google.winfo_rooty() - _app_fr.google_mode_combo.winfo_rooty()) < 15
            and _g_right <= _app_fr._footer.winfo_rootx() + _app_fr._footer.winfo_width(),
            f"right={_g_right} footer_right="
            f"{_app_fr._footer.winfo_rootx() + _app_fr._footer.winfo_width()}",
        )
        _app_fr.destroy()
        # N4 (user 22:03): MyMemory bo hẳn -> 2 check cu "doi email MyMemory
        # xoa/giu cooldown" thay bang: Luu cai dat xoa khoa email cu + Luu cai
        # dat KHONG xoa cooldown cua dich vu con lai (Google).
        _app.settings["mymemory_email"] = "cu@example.com"
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        check(
            "N4: Luu cai dat -> xoa khoa mymemory_email cu khoi settings",
            "mymemory_email" not in _app.settings
            and "mymemory_email" not in open(_gui.config.SETTINGS_PATH, encoding="utf-8").read(),
        )
        _app.translator.cooldown.mark_blocked("google", seconds=3600)
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        check(
            "N4: Luu cai dat -> cooldown Google GIU nguyen (khong goi Google vo ich)",
            _app.translator.cooldown.is_blocked("google"),
        )
        _app.translator.cooldown.clear("google")
        # UIC (v1.6.7): LibreTranslate AN HOAN TOAN - khong con o URL; URL cu
        # (neu user da nhap o ban truoc) giu nguyen trong file, khong bi xoa/dung.
        check("UIC: khong con o nhap URL LibreTranslate", not hasattr(_app, "libre_url_entry"))
        _app.settings["libretranslate_url"] = "https://libre.tu-host.local"
        with mock.patch.object(_gui.messagebox, "showinfo"):
            _app._save_settings()
        check(
            "UIC: Luu cai dat -> URL Libre cu GIU NGUYEN trong file (khong dung, khong xoa)",
            _app.settings.get("libretranslate_url") == "https://libre.tu-host.local"
            # 1.6.8.3 DON: o chon nha cung cap da bo (chi Google) -> khong con prov_combo
            and "libretranslate" not in str(getattr(_app, "prov_combo", None) and _app.prov_combo.cget("values")).lower(),
            f"url={_app.settings.get('libretranslate_url')!r}",
        )
        _app.settings.pop("libretranslate_url", None)
        # Pill cap nhat (A-26).
        _app._apply_update_state(
            {"status": "available", "tag": "v9.9.9", "url": "", "size": 0}
        )
        _app.update_idletasks()
        check(
            "V1/A-26: co ban moi -> pill hien, chua tag",
            "v9.9.9" in _app._update_pill.cget("text")
            and _app._update_pill.winfo_manager() == "pack",
            _app._update_pill.cget("text"),
        )
        _app._apply_update_state(
            {"status": "staged", "tag": "v9.9.9", "url": "", "size": 0}
        )
        _app.update_idletasks()
        check(
            "V1/A-26: da staging -> pill bao 'Đã tải'",
            "Đã tải" in _app._update_pill.cget("text"),
            _app._update_pill.cget("text"),
        )
        _app._apply_update_state(
            {"status": "up-to-date", "tag": None, "url": "", "size": 0}
        )
        _app.update_idletasks()
        check(
            "V1/A-26: da la ban moi nhat -> pill an",
            _app._update_pill.winfo_manager() == "",
            _app._update_pill.winfo_manager(),
        )
        _app._apply_update_state(
            {"status": "unsupported", "tag": None, "url": "", "size": 0}
        )
        _app.update_idletasks()
        check(
            "V1/A-26: khong tu cap nhat duoc -> pill bao 'Tải bản mới'",
            "Tải bản mới" in _app._update_pill.cget("text"),
            _app._update_pill.cget("text"),
        )
        # 2026-11-25 06:30: kho RIENG TU -> kiem tra an danh bi 404 -> KHONG
        # im lang: pill "Mở trang tải bản mới" + 1 dong nhat ky (1 lan) + bam
        # pill -> hoi -> mo dung trang Releases.
        _logged = []
        _app._update_blocked_logged = False
        with mock.patch.object(_app, "log", side_effect=_logged.append):
            for _i in range(2):
                _app._apply_update_state(
                    {"status": "blocked", "tag": None, "url": "", "size": 0}
                )
        _app.update_idletasks()
        check(
            "PRIVATE: kho rieng tu -> pill hien 'Mở trang tải bản mới'",
            _app._update_pill.cget("text") == "Mở trang tải bản mới"
            and _app._update_pill.winfo_manager() == "pack",
            _app._update_pill.cget("text"),
        )
        check(
            "PRIVATE: dong nhat ky ro rang, dung 1 lan",
            _logged
            == [
                "Không kiểm tra được bản mới tự động — tải bản mới tại trang "
                "GitHub của bạn (cần đăng nhập)."
            ],
            repr(_logged),
        )
        with mock.patch.object(
            _gui.messagebox, "askyesno", return_value=True
        ) as _ask, mock.patch.object(_gui.webbrowser, "open") as _wb:
            _app._on_update_pill_click()
        check(
            "PRIVATE: bam pill -> hoi -> mo trang Releases",
            _ask.call_count == 1
            and "cần đăng nhập" in _ask.call_args[0][1]
            and _wb.call_args is not None
            and _wb.call_args[0][0] == _upd.RELEASES_PAGE,
            f"ask={_ask.call_args} wb={_wb.call_args}",
        )
        with mock.patch.object(
            _gui.messagebox, "askyesno", return_value=False
        ), mock.patch.object(_gui.webbrowser, "open") as _wb2:
            _app._on_update_pill_click()
        check(
            "PRIVATE: bam 'Khong' -> khong mo trinh duyet",
            _wb2.call_count == 0,
            str(_wb2.call_count),
        )
        # Kiem tra that qua luong nen (mock update_state - khong mang).
        with mock.patch.object(
            _gui.update_mod,
            "update_state",
            return_value={"status": "available", "tag": "v9.9.9", "url": "", "size": 0},
        ):
            _app._start_update_check()
            _deadline = _time.time() + 5
            while (
                _time.time() < _deadline
                and "v9.9.9" not in _app._update_pill.cget("text")
            ):
                _app._poll_queue()
                _app.update_idletasks()
                _time.sleep(0.05)
        check(
            "V1/A-26: _start_update_check dua ket qua ve pill qua queue",
            "v9.9.9" in _app._update_pill.cget("text"),
            _app._update_pill.cget("text"),
        )
        # v1.6.6 (R5 + tu dich tiep, 11:26/11:30/11:31): duong trinh
        # duyet that + hen gio tu dich tiep + xuat layout tu thu lai.
        import app.translator as _Tmod  # noqa: E402
        from app.error_codes import AllProvidersBlocked as _APB  # noqa: E402
        from app.error_codes import VerificationDeferredError as _VDE  # noqa: E402
        from app.translator import TranslationMemory as _TM  # noqa: E402

        def _per_line(text):
            # FIXT: Google that dich TUNG dong cua lo gop (doan noi bang dong trong);
            # gia lap cu chi them tien to 1 lan -> doan 2.. 'giong goc' (gia, khong phai loi app).
            return "\n".join(("Bản dịch: " + ln) if ln.strip() else ln for ln in text.split("\n"))

        class _FakeGuiBrowserWorker:
            """Worker trinh duyet gia cho test GUI: goi callback
            verifying (mo cua so webview) roi tra ban dich."""

            def __init__(self, on_verification_needed=None, wait_cancel=None):
                self.on_verification_needed = on_verification_needed
                self.wait_cancel = wait_cancel
                self.started = False
                self.closed = False
                self.cancel_calls = 0
                self.verify_calls = 0

            def start(self):
                self.started = True
                return True

            def translate(self, text, src, dst, timeout=600.0, wait_timeout=None):
                self.verify_calls += 1
                if self.on_verification_needed:
                    self.on_verification_needed(
                        "https://translate.google.com/m?sl=en&tl=vi&q=x"
                    )
                if self.wait_cancel is not None:
                    # Doi user bam 'De sau' (cancel) toi da 10s.
                    if self.wait_cancel.wait(timeout=10):
                        raise _VDE()
                    return _per_line(text)
                _time.sleep(0.6)  # user tich CAPTCHA trong webview (gia lap)
                return _per_line(text)

            def cancel(self):
                self.cancel_calls += 1
                if self.wait_cancel is not None:
                    self.wait_cancel.set()

            def close(self):
                self.closed = True

        _orig_tr = _app.translator
        _tmp_tm1 = tempfile.mkdtemp(prefix="sd-gui-browser1-")
        _tmp_tm2 = tempfile.mkdtemp(prefix="sd-gui-browser2-")

        def _mk_gui_browser_translator(holder, wait_cancel=None, tm_dir=None):
            _settings = {
                "translate_provider": "google",
                "translate_free_only": True,
                "mymemory_email": "",
                "translate_delay": 0,
                "libretranslate_url": "https://libre.tu-host.local",
            }

            def _factory(on_verification_needed=None):
                _w = _FakeGuiBrowserWorker(
                    on_verification_needed=on_verification_needed,
                    wait_cancel=wait_cancel,
                )
                holder.append(_w)
                return _w

            return _Tr(
                settings=_settings,
                # Moi dot dung TM RIENG: dung chung file TM thi dot sau
                # toan cache-hit, worker khong duoc goi (loi that gap
                # khi viet test - dot 2 khong co verifying de bam).
                tm=_TM(os.path.join(tm_dir or _tmp_tm1, "tm.db")),
                browser_client_factory=_factory,
            )

        def _drive_job_until_done(timeout_s=30):
            _deadline = _time.time() + timeout_s
            while _app.job_thread is not None and _time.time() < _deadline:
                _app._poll_queue()
                _app.update_idletasks()
                _time.sleep(0.05)
            if _app.job_thread is not None:
                # Chan doan: het gio -> in stack moi luong (biet dot dung o dau).
                import faulthandler as _fh

                print("R5/GUI: HET GIO - stack cac luong:", flush=True)
                _fh.dump_traceback(all_threads=True)
            return _app.job_thread is None

        # 1) Dot that voi worker browser: thong bao cho xac minh hien,
        # KHONG mo trinh duyet he thong, xac minh xong tu dich tiep.
        _holder1 = []
        # SAVE (v1.6.7): sau dot that app TU GHI PDF giu bo cuc canh file goc
        # (= tests/real/) + tu mo. R5 chi kiem DUONG TRINH DUYET cua dot dich ->
        # tat tu xuat (layout_var) de khong ghi file vao cay ma va khong chay
        # luong xuat song song voi dot R5 thu 2; tu xuat duoc kiem rieng o
        # tests/test_save_location.py (G1-G17).
        _r5_layout_prev = _app.layout_var.get()
        _app.layout_var.set(False)
        _app.translator = _mk_gui_browser_translator(_holder1)
        _shown1 = []
        _orig_show_notice = _app._show_browser_wait_notice
        _app._show_browser_wait_notice = lambda: (
            _shown1.append(1),
            _orig_show_notice(),
        )
        _app.files = [_REAL_BOOK]
        _app.file_statuses = {}
        _app._refresh_file_list()
        # fix45 E7: bao cao chat luong la hop rieng (_open_report_dialog,
        # tom tat truoc + chi tiet gap lai), khong con la messagebox.showinfo.
        with mock.patch.object(
            _gui.messagebox, "showinfo"
        ) as _msi1, mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob1, mock.patch.object(_app, "_open_report_dialog") as _mrd1:
            _app._start_job()
            # Cho toi da 180 s (thoat ngay khi xong): VM 1.5 CPU dung chung
            # voi worker OCR khac -> 30 s cu het gio giua chung (log baseline
            # 2026-11-24: dung o "50% — Đang nhận dạng chữ (OCR)").
            _done1 = _drive_job_until_done(180)
            _report_calls1 = _mrd1.call_count + sum(
                1 for _c in _msi1.call_args_list if "Báo cáo chất lượng" in str(_c)
            )
        _app._show_browser_wait_notice = _orig_show_notice
        check(
            "R5/GUI: dot that voi worker browser chay xong",
            _done1,
            f"job_thread={_app.job_thread}",
        )
        check(
            "R5/GUI: thong bao cho xac minh hien it nhat 1 lan",
            len(_shown1) >= 1,
            f"shown={len(_shown1)}",
        )
        check(
            "R5/GUI: duong browser KHONG mo trinh duyet he thong",
            _mob1.call_count == 0,
            str(_mob1.call_count),
        )
        check(
            "R5/GUI: worker browser duoc goi (co verifying)",
            bool(_holder1) and _holder1[0].verify_calls >= 1,
            f"verify_calls={_holder1[0].verify_calls if _holder1 else 0}",
        )
        check(
            "R5/GUI: trang 1 dich xong, khong loi dich",
            any(p.get("trans") for p in _app.pages)
            and not any(p.get("translate_error") for p in _app.pages),
            f"pages={len(_app.pages)} trans={[bool(p.get('trans')) for p in _app.pages]}",
        )
        check(
            "R5/GUI: xong 100% thi nhan '100% — Hoàn thành'",
            _app.progress_label.cget("text").startswith("100%"),
            _app.progress_label.cget("text"),
        )
        check(
            # 1.6.8.3 N2 (user 10:09 "quá nhiều cái thừa"): bao cao chat luong KHONG tu bat (chi mo khi bam "Báo cáo")
            "R5/GUI: bao cao chat luong KHONG tu bat popup (N2)",
            _report_calls1 == 0,
            f"calls={_report_calls1}",
        )
        # 2) Bam 'Để sau' o thong bao cho: gui cancel toi worker ->
        # dich tiep bang dich vu du phong (N4: MyMemory da bo -> LibreTranslate
        # URL user tu cau hinh), khong mo trinh duyet he thong.
        # UIC: Libre da an -> dich vu du phong = Dich offline (che do "online,
        # loi thi hoi offline" + chinh sach offline) chi cho dot 2, tra lai sau.
        from app import config as _cfg_u

        _prev_oo_u = _cfg_u._ONLINE_ONLY[0]
        _prev_set_u = {k: _app.settings.get(k) for k in
                       ("translate_mode", "online_only", "offline_only", "offline_fallback_policy")}
        _cfg_u.apply_translate_mode(_app.settings, "online_ask_offline")
        _app.settings["offline_fallback_policy"] = "offline"
        _holder2 = []
        _cancel_ev = _th.Event()
        _app.translator = _mk_gui_browser_translator(
            _holder2, wait_cancel=_cancel_ev, tm_dir=_tmp_tm2
        )
        _app.files = [_REAL_BOOK]
        _app.file_statuses = {}
        _app._refresh_file_list()
        _clicked_later = []

        def _click_later_when_notice():
            _dlg = getattr(_app, "_browser_wait_dialog", None)
            if _dlg is not None and _dlg.winfo_exists() and not _clicked_later:
                for _c in _dlg.winfo_children():
                    for _b in _c.winfo_children():
                        if _b.winfo_class() == "TButton":
                            _b.invoke()
                            _clicked_later.append(1)
                            return

        with mock.patch.object(
            _gui.messagebox, "showinfo"
        ), mock.patch.object(_app, "_open_report_dialog"), mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob2, mock.patch.object(
            # N4: MyMemory bo hẳn (create=True: van chay khi ham da bi xoa) -
            # neu con thi coi nhu loi; dich vu du phong = LibreTranslate echo
            # lai text (giu so) - tra chu co dinh se bi loai vi mat so.
            _Tmod,
            "_mymemory_translate",
            side_effect=RuntimeError("removed"),
            create=True,
        ), mock.patch.object(
            _Tmod, "_libre_translate", side_effect=AssertionError("Libre da an - khong duoc goi")
        ), mock.patch.object(
            _Tmod, "_argos_translate", side_effect=lambda t, *a, **k: "Bản dịch dự phòng: " + t
        ), mock.patch.object(
            _Tmod.Translator, "_argos_available", staticmethod(lambda: True)
        ):
            _cfg_u.apply_translate_mode(_app.translator.settings, "online_ask_offline")
            _app.translator.settings["offline_fallback_policy"] = "offline"
            _app._start_job()
            _deadline = _time.time() + 180  # xem ghi chu dot 1 (VM dung chung CPU)
            while _app.job_thread is not None and _time.time() < _deadline:
                _app._poll_queue()
                _app.update_idletasks()
                _click_later_when_notice()
                _time.sleep(0.05)
            _done2 = _app.job_thread is None
        check(
            "R5/GUI: bam 'Để sau' -> dot van chay xong",
            _done2,
            f"job_thread={_app.job_thread}",
        )
        check(
            "R5/GUI: 'Để sau' gui cancel toi worker dung 1 lan",
            bool(_holder2) and _holder2[0].cancel_calls == 1,
            f"cancel={_holder2[0].cancel_calls if _holder2 else 0}",
        )
        check(
            "R5/GUI: 'Để sau' -> dich tiep bang dich vu du phong (Dich offline; Libre da an)",
            any(
                (p.get("trans") or "").startswith("Bản dịch dự phòng: ")
                for p in _app.pages
            ),
            f"trans={[p.get('trans')[:40] for p in _app.pages]}",
        )
        check(
            "R5/GUI: 'Để sau' -> khong mo trinh duyet he thong",
            _mob2.call_count == 0,
            str(_mob2.call_count),
        )
        # UIC: tra lai che do mac dinh sau dot 2
        _cfg_u._ONLINE_ONLY[0] = _prev_oo_u
        for _k_u, _v_u in _prev_set_u.items():
            if _v_u is None:
                _app.settings.pop(_k_u, None)
            else:
                _app.settings[_k_u] = _v_u
        check(
            "R5/GUI: 'Để sau' -> thong bao cho da an",
            getattr(_app, "_browser_wait_dialog", None) is None,
        )
        _app.translator = _orig_tr
        _app.layout_var.set(_r5_layout_prev)  # SAVE: tra lai lua chon cu
        # 3) Trang thai 'chua xong hoan toan' + hen gio tu dich tiep.
        _app.job_stop.clear()
        _app.translator.last_verification_url = None
        _app.pages = [
            {
                "page_no": 0,
                "file": os.path.basename(_REAL_BOOK),
                "source": _REAL_BOOK,
                "page_in_file": 0,
                "orig": "Hello world",
                "trans": "",
                "ocr_conf": 100.0,
                "reviewed": False,
                "warnings": ["Lỗi dịch"],
                "low_words": [],
                "image": "",
                "translate_error": True,
            }
        ]
        _app.file_statuses = {_REAL_BOOK: "translate_error"}
        _app.job_queue.put(("done", None))
        with mock.patch.object(
            _gui.messagebox, "showinfo"
        ), mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ):
            _app._poll_queue()
            _app.update_idletasks()
        check(
            "AUTO: con trang loi dich -> KHONG ghi '100% — Hoàn thành'",
            "Chưa xong hoàn toàn" in _app.progress_label.cget("text"),
            _app.progress_label.cget("text"),
        )
        check(
            "AUTO: con trang loi dich -> hen gio tu dich tiep",
            getattr(_app, "_auto_resume_after_id", None) is not None
            and getattr(_app, "_auto_resume_action", None) == "job",
            f"id={getattr(_app, '_auto_resume_after_id', None)} "
            f"action={getattr(_app, '_auto_resume_action', None)}",
        )
        check(
            "AUTO: trang thai hien gio tu dich tiep",
            "Sẽ tự dịch tiếp lúc" in _app.status_var.get(),
            _app.status_var.get(),
        )
        _app._cancel_auto_resume()
        check(
            "AUTO: huy hen -> id ve None",
            getattr(_app, "_auto_resume_after_id", None) is None,
        )
        # 4) Xong 100% thi khong hen gio.
        _app.pages = [
            {
                "page_no": 0,
                "file": os.path.basename(_REAL_BOOK),
                "source": _REAL_BOOK,
                "page_in_file": 0,
                "orig": "Hello world",
                "trans": "Xin chào",
                "ocr_conf": 100.0,
                "reviewed": False,
                "warnings": [],
                "low_words": [],
                "image": "",
            }
        ]
        _app.file_statuses = {_REAL_BOOK: "done"}
        _app.job_queue.put(("done", None))
        with mock.patch.object(
            _gui.messagebox, "showinfo"
        ), mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ):
            _app._poll_queue()
            _app.update_idletasks()
        check(
            # 1.6.8.3 N1/N2: dich xong nhung file CON DANG GHI -> nhan noi "Đang ghi file", KHONG "Hoàn thành"
            "AUTO: dich xong, con ghi file -> nhan 'Đang ghi file' (khong 'Hoàn thành' som)",
            ("Đang ghi" in _app.progress_label.cget("text") or _app.progress_label.cget("text").startswith("100%"))
            and "Hoàn thành" not in _app.progress_label.cget("text"),
            _app.progress_label.cget("text"),
        )
        check(
            "AUTO: xong 100% thi khong hen gio",
            getattr(_app, "_auto_resume_after_id", None) is None,
        )
        # 5) Doi cho theo cooldown + huy hen khi bam Dung.
        # Clear HET cac provider truoc khi do truong hop khong cooldown.
        for _p in ("google", "libretranslate", "argos"):
            _app.translator.cooldown.clear(_p)
        _app.translator.cooldown.mark_blocked("google", seconds=600)
        _d600 = _app._auto_resume_delay_s()
        _app.translator.cooldown.clear("google")
        check(
            "AUTO: Google chan 600s -> hen dung ~600s (khong dich lai som)",
            590 <= _d600 <= 600,
            f"delay={_d600}",
        )
        check(
            "AUTO: khong co cooldown -> hen 60s",
            _app._auto_resume_delay_s() == 60,
            f"delay={_app._auto_resume_delay_s()}",
        )
        _app._schedule_auto_resume("job", 1)
        check(
            "AUTO: hen gio dat duoc",
            getattr(_app, "_auto_resume_after_id", None) is not None,
        )
        _app._stop_job()
        check(
            "AUTO: bam Dung -> huy hen tu dich tiep",
            getattr(_app, "_auto_resume_after_id", None) is None,
        )
        _app.job_stop.clear()
        _app._job_paused = False
        # 6) Xuat layout bi chan vi provider -> tu thu lai.
        _app.files = [_REAL_BOOK]
        _app.file_statuses = {}
        _app._refresh_file_list()
        _dst_layout = os.path.join(_d_out, "real_book-vi-layout.pdf")
        _good_rep = {
            "src": os.path.basename(_REAL_BOOK),
            "pages": 1,
            "status": "ok",
            "translated_blocks": 1,
            "skipped_blocks": 0,
            "warnings": [],
            "failure_reasons": {},
            "preserved_pages": [],
            "scan_pages": [],
            "audit": None,
        }
        _blocked_exc = _APB(
            "Tat ca nha cung cap deu loi", blocked=["google", "libretranslate"]
        )
        with mock.patch.object(
            _gui.filedialog, "asksaveasfilename", return_value=_dst_layout
        ), mock.patch.object(
            _pt,
            "translate_pdf_layout",
            side_effect=[_blocked_exc, _good_rep],
        ) as _m_layout, mock.patch.object(
            _gui.messagebox, "showinfo"
        ) as _msi_l, mock.patch.object(
            _gui, "open_verification_in_browser", return_value=True
        ) as _mob_l:
            _app._export_layout()
            _deadline = _time.time() + 10
            _evs = []
            while _time.time() < _deadline:
                _evs.extend(_drain_q())
                if any(k == "layout_blocked" for k, _ in _evs):
                    break
                _time.sleep(0.05)
            for _k, _v in _evs:
                _app.job_queue.put((_k, _v))
            _app._poll_queue()
            _app.update_idletasks()
            check(
                "AUTO/XUAT: xuat layout bi chan -> giu lai targets",
                bool(getattr(_app, "_pending_layout_targets", None)),
                str(getattr(_app, "_pending_layout_targets", None)),
            )
            check(
                "AUTO/XUAT: xuat layout bi chan -> hen tu xuat lai",
                getattr(_app, "_auto_resume_action", None) == "layout"
                and getattr(_app, "_auto_resume_after_id", None) is not None,
                f"action={getattr(_app, '_auto_resume_action', None)}",
            )
            check(
                "AUTO/XUAT: xuat layout bi chan -> ghi log 'tạm dừng'",
                "tạm dừng" in _app.log_text.get("1.0", "end"),
            )
            check(
                "AUTO/XUAT: xuat layout bi chan -> khong mo trinh duyet (khong URL)",
                _mob_l.call_count == 0,
                str(_mob_l.call_count),
            )
            # Het hen -> tu chay lai xuat, lan 2 thanh cong.
            _app._auto_resume_tick()
            _deadline = _time.time() + 10
            _evs2 = []
            while _time.time() < _deadline:
                _evs2.extend(_drain_q())
                if any(k == "layout_done" for k, _ in _evs2):
                    break
                _time.sleep(0.05)
            for _k, _v in _evs2:
                _app.job_queue.put((_k, _v))
            _app._poll_queue()
            _app.update_idletasks()
            check(
                "AUTO/XUAT: het hen -> tu xuat lai thanh cong",
                _m_layout.call_count == 2
                # UIC E7: hop "Xuat xong" nay la hop E7 (khong con messagebox)
                and getattr(_app, "_layout_done_dialog", None) is not None
                and _app._layout_done_dialog.winfo_exists()
                and "Đã ghi xong" in _app._layout_done_dialog.title(),  # 1.6.8.3 N3: tieu de theo dang that
                f"calls={_m_layout.call_count}",
            )
            check(
                "AUTO/XUAT: xuat xong -> khong con targets cho",
                getattr(_app, "_pending_layout_targets", None) is None,
            )
        # 7) 'Đã xác minh' khi xuat dang cho -> xuat lai thay vi dich lai dot.
        _app._pending_layout_targets = [(_REAL_BOOK, _dst_layout)]
        _app._verified_once = False
        with mock.patch.object(
            _app, "_run_layout_export"
        ) as _m_re, mock.patch.object(_app, "_start_job") as _msj4:
            _app._verify_confirmed(mock.Mock())
            check(
                "AUTO/XUAT: 'Đã xác minh' khi xuat cho -> xuat lai PDF",
                _m_re.called,
            )
            check(
                "AUTO/XUAT: 'Đã xác minh' khi xuat cho -> KHONG dich lai dot",
                not _msj4.called,
            )
        _app._pending_layout_targets = None
        _app._verified_once = False
        _app._cancel_auto_resume()
        _app.files = []
        _app.file_statuses = {}
        _app._refresh_file_list()
        _app.destroy()
except Exception as _ge:
    print(f"  (test GUI gap loi ngoai y: {_ge})")
    failed.append("GUI: loi ngoai y khi chay test GUI")

print(f"\nTONG: {len(passed)} pass, {len(failed)} fail")
if failed:
    print("FAIL:", failed)
    sys.exit(1)
print("TAT CA DEU PASS")
