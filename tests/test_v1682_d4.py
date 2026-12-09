"""1.6.8.2 D4 (cross-column sentence split, PC 2026-12-09 12:31-12:37, Google that 30/30 cap giu dung
1 "|||"): cau vat qua 2 cot gui Google kem dau tach " ||| " giua 2 nua goc; Google giu dau tach -> tach ban
dich dung cho ngat, moi nua ve cot cua no, khong vang xcol. Chi tach khi DUNG 1 "|||" va khong dinh trong
tu; moi truong hop khac -> duong cu (tach theo ranh gioi an toan + vang xcol khi can), dau tach bi luoc
sach, khong bao gio lot vao file dich.

(a) dung 1 "|||" -> tach dung cho, 2 nua dat dung cot; (b) 0 "|||" -> fallback; (c) 2 "|||" -> fallback;
(d) "|||" dinh trong tu -> fallback, khong bao gio cat trong tu; (e) 1 nua rong sau tach -> fallback.
Du lieu TU TAO (khong dung chu sach that). PASS cay srcK, FAIL cay srcH (SD_ROOT=<cay cu>).
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

ROOT = os.environ.get("SD_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS = FAIL = 0


def ok(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, str(detail)[:500])


def t_helpers():
    from app import pdf_translate as P

    sep = getattr(P, "_xcol_split_sep", None)
    ok("D4 co _xcol_split_sep", sep is not None)
    ok("D4 co _xcol_strip_sep", getattr(P, "_xcol_strip_sep", None) is not None)
    ok("D4 co _XCOL_SEP='|||'", getattr(P, "_XCOL_SEP", None) == "|||")
    if sep is None:
        return
    # (a) dung 1 "|||" -> tach dung cho
    ok("D4 (a) tach dung 1 '|||'",
       sep("Nửa một đã dịch xong ||| nửa hai bắt đầu đây", "a b", "c d")
       == ("Nửa một đã dịch xong", "nửa hai bắt đầu đây"))
    ok("D4 (a) tach o ranh gioi cau ('.' truoc dau tach van tach)",
       sep("Câu một đã xong. ||| Câu hai tiếp theo.", "a b", "c d")
       == ("Câu một đã xong.", "Câu hai tiếp theo."))
    ok("D4 (a) dau '(' sau dau tach van tach",
       sep("nửa một ||| (nửa hai trong ngoặc)", "a b", "c d")
       == ("nửa một", "(nửa hai trong ngoặc)"))
    # (b) 0 "|||" -> fallback (None)
    ok("D4 (b) 0 '|||' -> None", sep("Nửa một nửa hai không có dấu tách", "a b", "c d") is None)
    ok("D4 (b) chuoi rong -> None", sep("", "a b", "c d") is None)
    # (c) 2 "|||" -> fallback (None)
    ok("D4 (c) 2 '|||' -> None",
       sep("nửa một ||| nửa giữa ||| nửa hai", "a b", "c d") is None)
    # (d) "|||" dinh trong tu -> fallback, khong bao gio cat trong tu
    ok("D4 (d) dinh ca 2 ben tu -> None", sep("từ|||này", "a b", "c d") is None)
    ok("D4 (d) dinh ben truoc tu -> None", sep("từ||| này", "a b", "c d") is None)
    ok("D4 (d) dinh ben sau tu -> None", sep("từ |||này", "a b", "c d") is None)
    ok("D4 (d) dinh so -> None", sep("năm 1894|||2010 sáu", "a b", "c d") is None)
    # (e) 1 nua rong sau tach -> fallback (None)
    ok("D4 (e) nua truoc rong -> None", sep("||| nửa hai", "a b", "c d") is None)
    ok("D4 (e) nua sau rong -> None", sep("nửa một |||", "a b", "c d") is None)
    ok("D4 (e) chi co dau tach -> None", sep("|||", "a b", "c d") is None)
    ok("D4 (e) dau tach + khoang trang -> None", sep("   |||   ", "a b", "c d") is None)
    # strip: dau tach khong bao gio sot vao ban dich duong fallback
    strip = P._xcol_strip_sep
    ok("D4 strip 2 dau tach", strip("a ||| b ||| c") == "a b c" and "|||" not in strip("a ||| b ||| c"))
    ok("D4 strip dinh trong tu", strip("từ|||này") == "từ này")
    ok("D4 strip khong doi chu khong co dau tach", strip("a b c") == "a b c")


def t_send():
    from app import pdf_translate as P

    A = {"text": "alpha beta gamma delta epsilon", "font": "f", "size": 11}
    B = {"text": "zeta eta theta iota kappa", "font": "f", "size": 11}
    send, fab, has_f = P._xcol_pair_send(A, B)
    ok("D4 send noi 2 nua bang ' ||| '",
       send == "alpha beta gamma delta epsilon ||| zeta eta theta iota kappa", send)
    ok("D4 send chi co dung 1 '||'", send.count("|||") == 1, send)


# ---------------------------------------------------------------- e2e: PDF 2 cot tu tao + Google gia
import fitz  # noqa: E402

from app import config  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as P  # noqa: E402
from app import translator as T  # noqa: E402

SENT = []
MODE = {"mode": "keep"}  # keep | drop | double

A_TEXT = ("The small village stands beside a wide river where wooden boats carry baskets of fresh fruit "
          "and vegetables to the market every morning before the sun rises over the green")
B_TEXT = ("hills and wakes the farmers who walk slowly along the narrow road toward their fields with "
          "baskets and tools for the long working day ahead in the quiet countryside")


def fake_google(text, src, dst):
    """Google gia: moi tu -> 'vi'+tu, so giu nguyen; tuy MODE ma giu / bo / nhan doi dau tach."""
    SENT.append(text)
    mode = MODE["mode"]
    if "|||" in text:
        if mode == "drop":
            text = text.replace("|||", " ")
        elif mode == "double":
            text = text.replace("|||", "||| |||")
    out = []
    for p in re.split(r"(\n\s*\n)", text):
        if not p.strip() or re.fullmatch(r"\n\s*\n", p):
            out.append(p)
            continue
        out.append(" ".join(("vi" + w) if re.search(r"[^\W\d_]", w) and "__" not in w else w
                            for w in p.split()))
    return "".join(out)


T._google_translate = fake_google
try:
    GB.GOOGLE_PACE.GAP = 0.0
except Exception:  # noqa: BLE001
    pass


def make_tr():
    try:
        import json

        st = dict(json.load(open(os.path.join(
            "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/FIXEYE3/settings_base.json"),
            encoding="utf-8")))
    except Exception:  # noqa: BLE001
        st = dict(config.DEFAULT_SETTINGS)
    st.update({"translate_provider": "google", "translate_delay": 0, "libretranslate_url": "",
               "tesseract_path": "", "output_dir": tempfile.mkdtemp(), "ocr_layout_model": False})
    tr = T.Translator(settings=st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")))
    tr._use_browser = lambda: False
    tr._online_possible = lambda: True
    tr._glitch_sleep = lambda s: None
    return tr, st


def make_pdf(path):
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_textbox(fitz.Rect(40, 120, 280, 400), A_TEXT, fontname="helv", fontsize=11)
    pg.insert_textbox(fitz.Rect(315, 100, 555, 400), B_TEXT, fontname="helv", fontsize=11)
    doc.save(path)
    return path


def run_pdf(mode):
    MODE["mode"] = mode
    SENT.clear()
    # memo ban dich cua _translate_one giu theo (text, src, dst): xoa giua cac lan chay de fake doi MODE co hieu luc
    try:
        P._DNH_TL.rt = None
    except Exception:  # noqa: BLE001
        pass
    d = tempfile.mkdtemp(prefix="d4_")
    src = make_pdf(os.path.join(d, "two_col.pdf"))
    tr, st = make_tr()
    dst = os.path.join(d, "two_col-out.pdf")
    opts = dict(st, src_lang="auto", dst_lang="vi", specialty="medical", medical_glossary=True, overwrite=True)
    rep = P.translate_pdf_layout(src, dst, tr, opts, "tesseract")
    return src, dst, rep


def check_e2e(mode, expect_sep):
    src, dst, rep = run_pdf(mode)
    sp = fitz.open(src)[0]
    blocks = P.extract_blocks(sp)
    A = next((b for b in blocks if str(b["text"]).rstrip().endswith("green")), None)
    B = next((b for b in blocks if str(b["text"]).startswith("hills")), None)
    ok(f"D4 e2e[{mode}] tim duoc khoi A/B goc", A is not None and B is not None)
    if A is None or B is None:
        return
    ok(f"D4 e2e[{mode}] A+B duoc ghep cap xcol (xcol_pair>=1)",
       (rep.get("xcol_pair") or 0) >= 1, rep.get("xcol_pair"))
    sent_pair = [s for s in SENT if "green" in s and "hills" in s]
    ok(f"D4 e2e[{mode}] cap A+B gui Google 1 lan kem ' ||| '",
       any(s.count("|||") == 1 and " ||| " in s for s in sent_pair), sent_pair)
    out = fitz.open(dst)[0]
    otext = out.get_text("text")
    ok(f"D4 e2e[{mode}] khong co '|||' trong file dich", "|||" not in otext, otext[:200])
    ok(f"D4 e2e[{mode}] xcol_pair_sep={1 if expect_sep else 0}",
       (rep.get("xcol_pair_sep") or 0) == (1 if expect_sep else 0), rep.get("xcol_pair_sep"))
    if expect_sep:
        ok(f"D4 e2e[{mode}] khong vang xcol (xcol_pair_whole=0)",
           (rep.get("xcol_pair_whole") or 0) == 0, rep.get("xcol_pair_whole"))
    ra, rb = fitz.Rect(A["bbox"]), fitz.Rect(B["bbox"])
    wd = out.get_text("words")
    inA = [w[4] for w in wd if fitz.Rect(w[:4]).intersects(ra)]
    inB = [w[4] for w in wd if fitz.Rect(w[:4]).intersects(rb)]
    if expect_sep:
        # (a) tach dung cho ngat goc: tu cuoi A o cot trai, tu dau B o cot phai
        ok(f"D4 e2e[{mode}] nua 1 ve trong khung cot trai (co 'vigreen')",
           any("vigreen" in w for w in inA), inA[:20])
        ok(f"D4 e2e[{mode}] nua 2 ve trong khung cot phai (co 'vihills')",
           any("vihills" in w for w in inB), inB[:20])
    else:
        # fallback (duong cu): ranh gioi tach co the lech khoi cho ngat goc (do la hanh vi cu, khong phai loi
        # D4) - chi doi tu dau B xuat hien O DAU DO tren trang, khong mat
        page_words = [re.sub(r"[^A-Za-z]", "", w) for w in out.get_text("text").split()]
        ok(f"D4 e2e[{mode}] fallback: tu dau B ('vihills') van co tren trang",
           "vihills" in page_words, inB[:20])
    # khong mat / khong lap: moi tu goc A+B xuat hien tren trang dich (dang vi+tu) dung so lan nhu goc
    need = ["vi" + w for w in re.findall(r"[A-Za-z]+", A_TEXT + " " + B_TEXT)]
    have = [re.sub(r"[^A-Za-z]", "", w) for w in out.get_text("text").split()]
    lost = [w for w in set(need) if have.count(w) < need.count(w)]
    dup = [w for w in set(need) if have.count(w) > need.count(w)]
    ok(f"D4 e2e[{mode}] khong mat tu nao cua A+B", not lost, lost[:10])
    ok(f"D4 e2e[{mode}] khong lap tu nao cua A+B", not dup, dup[:10])


def t_e2e():
    check_e2e("keep", True)    # (a) Google giu dung 1 "|||" -> tach, khong vang
    check_e2e("drop", False)   # (b) Google bo dau tach -> fallback duong cu, khong mat chu, khong co "|||"
    check_e2e("double", False)  # (c) Google tra 2 "|||" -> fallback duong cu, khong mat chu, khong co "|||"


for t in (t_helpers, t_send, t_e2e):
    try:
        t()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        ok(t.__name__ + " chay", False, repr(e))
print(f"test_v1682_d4: {PASS} pass, {FAIL} fail")
sys.exit(1 if FAIL else 0)
