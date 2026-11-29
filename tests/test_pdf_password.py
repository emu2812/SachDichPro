"""HARDEN G3 (v1.6.7): PDF co mat khau MO.

Chay:  python tests/test_pdf_password.py   ->  "PASSED n/m"

Kiem: hoi mat khau (toi da 3 lan), sai 3 lan / Huy -> bo qua RIENG file do
(file khac van dich), ban dich giu mat khau (AES-256, giu /P) hoac khong mat
khau khi user dong y, PDF chi co mat khau chu mo nhu cu, mat khau KHONG nam
trong bat ky file nao app ghi (log, settings, PendingUpgrades, bao cao, ban
dich), loi PyMuPDF needs_pass-sau-authenticate khong lam rong ban dich.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import pymupdf as fitz  # noqa: E402

from app import pdf_password as PW  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.error_codes import classify_exception, probe_pdf_health  # noqa: E402
from app.pdf_tools import PDFError, pdf_info, pdf_render_page  # noqa: E402
from app.pdf_translate import translate_pdf_layout  # noqa: E402

PASSED = 0
TOTAL = 0
FAILS = []


def check(name, cond, detail=""):
    global PASSED, TOTAL
    TOTAL += 1
    if cond:
        PASSED += 1
        print("ok  ", name)
    else:
        FAILS.append(name)
        print("FAIL", name, str(detail)[:300])


TMP = os.path.join(_isolate.ROOT, "pw")
os.makedirs(TMP, exist_ok=True)
PWD = "Mk-HARDEN-g3-7731"
PWD_VI = "Bí mật y khoa 2026"
OWNER = "Chu-0wner-9"
OPTS = {"src_lang": "en", "dst_lang": "vi", "glossary": {}, "specialty": "general"}
VI = W.__dict__.get("VI_CHARS") or "ạảấầậắằặẹẻếềệịọỏốồộớờợụủứừựỳỵỷỹđĐ"


class FakeTranslator:
    def translate_text(self, text, src, dst, glossary=None, specialty="general"):
        return "[VI] " + text

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self.translate_text(text, src, dst, glossary, specialty)


def make_pdf(path, user_pw=PWD, owner_pw=OWNER, perm=None, pages=2):
    d = fitz.open()
    for i in range(pages):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), f"Heart failure page {i + 1}.", fontsize=12)
        p.insert_text((72, 140), "Patients received 5 mg daily.", fontsize=12)
    plain = path + ".plain.pdf"
    d.save(plain)
    d.close()
    d = fitz.open(plain)
    kw = {"encryption": fitz.PDF_ENCRYPT_AES_256, "owner_pw": owner_pw}
    if user_pw:
        kw["user_pw"] = user_pw
    kw["permissions"] = perm if perm is not None else (fitz.PDF_PERM_PRINT | fitz.PDF_PERM_ACCESSIBILITY)
    d.save(path, **kw)
    d.close()
    os.remove(plain)
    return path


class Prompter:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, path, attempt, max_attempts, wrong):
        self.calls.append((os.path.basename(path), attempt, max_attempts, wrong))
        return self.answers.pop(0) if self.answers else None


def text_of(path, pw=None):
    d = PW._raw_open(path) if PW._ORIG_OPEN else fitz.open(path)
    try:
        if pw is not None:
            d.authenticate(pw)
        return "".join(d[i].get_text() for i in range(len(d)))
    finally:
        d.close()


def p_of(path, pw):
    d = PW._raw_open(path)
    try:
        d.authenticate(pw)
        return PW._read_perm(d)
    finally:
        d.close()


PW.install_open_hook()

# ------------------------------------------------------------- A. khong hop hoi
print("== A. khong co hop hoi mat khau (script/handoff) -> hanh vi cu ==")
PW.set_prompter(None)
a = make_pdf(os.path.join(TMP, "a.pdf"))
try:
    translate_pdf_layout(a, os.path.join(TMP, "a-vi.pdf"), FakeTranslator(), OPTS)
    check("A1 raise PDFError", False, "khong raise")
except PDFError as e:
    check("A1 raise PDFError (giu tuong thich 'mat khau')", "mat khau" in str(e), str(e))
    check("A2 cau cho user vi CO DAU", "mật khẩu" in W.for_user(str(e), "vi"), W.for_user(str(e), "vi"))
    for lg in ("en", "fr"):
        out = W.for_user(str(e), lg)
        check(f"A3 cau {lg} khong con tieng Viet", "mat khau" not in out and "mật" not in out, out)
check("A4 khong tao file dich", not os.path.exists(os.path.join(TMP, "a-vi.pdf")))

# ---------------------------------------------------------- B. dung mat khau
print("== B. dung mat khau -> dich + ban dich GIU mat khau, giu quyen ==")
PW.forget_all()
b = make_pdf(os.path.join(TMP, "b.pdf"))
pr = Prompter([PWD])
PW.set_prompter(pr)
opts_b = dict(OPTS, bilingual=True)
opts_b_before = json.dumps(opts_b, sort_keys=True)
rep = translate_pdf_layout(b, os.path.join(TMP, "b-vi.pdf"), FakeTranslator(), opts_b)
out_b = os.path.join(TMP, "b-vi.pdf")
check("B1 hoi dung 1 lan", len(pr.calls) == 1 and pr.calls[0][1:] == (1, 3, False), pr.calls)
check("B2 file dich co", os.path.exists(out_b))
check("B3 ban dich CAN mat khau mo", PW.needs_password(out_b))
check("B4 mo ban dich bang mat khau goc -> co chu da dich", "[VI]" in text_of(out_b, PWD), text_of(out_b, PWD)[:200])
check("B5 khong mat khau -> khong doc duoc", PW._raw_open(out_b).authenticate("") == 0)
check("B6 giu quyen /P cua goc", p_of(out_b, PWD) == p_of(b, PWD), (p_of(out_b, PWD), p_of(b, PWD)))
check("B7 bao cao ghi 'protected' + cau co dau", rep.get("password") == "protected"
      and any("cùng mật khẩu" in w for w in rep["warnings"]), rep.get("warnings"))
check("B8 khong doan nao rong (needs_pass bug)", rep["translated_blocks"] >= 4, rep["translated_blocks"])
bil = rep.get("bilingual") or {}
check("B9 ban song ngu co va CUNG mat khau", bool(bil.get("path")) and PW.needs_password(bil["path"])
      and "[VI]" in text_of(bil["path"], PWD), bil)
check("B10 opts khong bi them mat khau", json.dumps(opts_b, sort_keys=True) == opts_b_before)
check("B11 audit khong loi", not (rep.get("audit") or {}).get("errors"), rep.get("audit"))
check("B12 mat khau CHU cua goc KHONG mo duoc quyen chu ban dich (ngau nhien)",
      PW._raw_open(out_b).authenticate(OWNER) == 0)

# ------------------------------------------- C. sau khi mo khoa: moi duong mo file
print("== C. cac duong mo file khac (pdf_info, render, probe) sau khi mo khoa ==")
try:
    inf = pdf_info(b)
    check("C1 pdf_info khong bao khoa", inf["pages"] == 2, inf)
except Exception as e:  # noqa: BLE001
    check("C1 pdf_info khong bao khoa", False, e)
ok, code, det = probe_pdf_health(b)
check("C2 probe_pdf_health OK", ok, (code, det))
try:
    img = pdf_render_page(b, 0, dpi=72)
    check("C3 render trang (OCR) chay", img is not None)
except Exception as e:  # noqa: BLE001
    check("C3 render trang (OCR) chay", False, e)
d = fitz.open(b)
_np = d.needs_pass  # doc needs_pass (loi PyMuPDF) roi moi doc chu
check("C4 fitz.open(path) -> ban giai ma, doc needs_pass van doc duoc chu",
      not _np and "Heart failure" in d[0].get_text(), (_np, d[0].get_text()[:80]))
d.close()
# Do that loi PyMuPDF (ly do phai giai ma vao RAM): doc needs_pass SAU authenticate.
raw = PW._raw_open(b)
raw.authenticate(PWD)
_ = raw.needs_pass
_bug_txt = raw[0].get_text()
raw.close()
print("   [do that] needs_pass sau authenticate -> get_text =", repr(_bug_txt[:40]))

# --------------------------------------------------------- D. sai 3 lan -> bo qua
print("== D. sai 3 lan -> bo qua file, cau vi/en/fr ==")
PW.forget_all()
c = make_pdf(os.path.join(TMP, "c.pdf"))
pr = Prompter(["sai1", "sai2", "sai3", PWD])
PW.set_prompter(pr)
try:
    translate_pdf_layout(c, os.path.join(TMP, "c-vi.pdf"), FakeTranslator(), OPTS)
    check("D1 raise", False)
except PW.PdfPasswordError as e:
    check("D1 PdfPasswordError reason=wrong", e.reason == "wrong", e.reason)
    check("D2 la PDFError", isinstance(e, PDFError))
    check("D3 hoi dung 3 lan, co co 'sai'", [x[1:] for x in pr.calls] == [(1, 3, False), (2, 3, True), (3, 3, True)],
          pr.calls)
    s = str(e)
    check("D4 cau vi co dau + ten file", "sai mật khẩu 3 lần" in s and "c.pdf" in s, s)
    check("D5 khong lo mat khau trong loi", "sai1" not in s and "sai3" not in s)
    for lg in ("en", "fr"):
        out = W.for_user(s, lg)
        check(f"D6 {lg} dich duoc", out != s and not any(ch in out for ch in "ạảấầậắằặẹẻếềệịọỏốồộớờợụủứừựđ"), out)
    check("D7 ma loi E-PDF-03", classify_exception(e)[0] == "E-PDF-03", classify_exception(e))
check("D8 khong tao file", not os.path.exists(os.path.join(TMP, "c-vi.pdf")))
check("D9 khong de rac .tmp", not [f for f in os.listdir(TMP) if f.endswith(".tmp")], os.listdir(TMP))

# -------------------------------------------------------- E. sai 1 lan roi dung
print("== E. sai roi dung; Huy ==")
PW.forget_all()
pr = Prompter(["sai", PWD])
PW.set_prompter(pr)
rep = translate_pdf_layout(c, os.path.join(TMP, "c-vi.pdf"), FakeTranslator(), OPTS)
check("E1 sai 1 lan roi dung -> dich xong", rep["translated_blocks"] >= 4 and len(pr.calls) == 2, pr.calls)
PW.forget_all()
pr = Prompter([None])
PW.set_prompter(pr)
try:
    translate_pdf_layout(c, os.path.join(TMP, "c2-vi.pdf"), FakeTranslator(), OPTS)
    check("E2 Huy -> raise", False)
except PW.PdfPasswordError as e:
    check("E2 Huy -> reason cancelled, 1 lan hoi", e.reason == "cancelled" and len(pr.calls) == 1, (e.reason, pr.calls))
    check("E3 cau Huy co dau", "bạn đã bỏ qua" in str(e), str(e))

# ----------------------------------------------------- F. user dong y bo mat khau
print("== F. ban dich KHONG mat khau khi user dong y ==")
PW.forget_all()
PW.set_prompter(Prompter([(PWD, True)]))
rep = translate_pdf_layout(c, os.path.join(TMP, "c3-vi.pdf"), FakeTranslator(), OPTS)
check("F1 ban dich khong can mat khau", not PW.needs_password(os.path.join(TMP, "c3-vi.pdf")))
check("F2 bao cao noi ro KHONG mat khau", rep.get("password") == "plain"
      and any("KHÔNG có mật khẩu" in w for w in rep["warnings"]), rep["warnings"])

# --------------------------------------------------------- G. chi co mat khau chu
print("== G. PDF chi co mat khau CHU (han che in/copy) -> mo nhu cu ==")
PW.forget_all()
pr = Prompter([])
PW.set_prompter(pr)
g = make_pdf(os.path.join(TMP, "g.pdf"), user_pw=None)
rep = translate_pdf_layout(g, os.path.join(TMP, "g-vi.pdf"), FakeTranslator(), OPTS)
check("G1 khong hoi mat khau", not pr.calls, pr.calls)
check("G2 dich xong", rep["translated_blocks"] >= 4, rep["translated_blocks"])
check("G3 khong them ghi chu mat khau", "password" not in rep)

# ----------------------------------------------------------- H. mat khau tieng Viet
print("== H. mat khau co dau tieng Viet ==")
PW.forget_all()
h = make_pdf(os.path.join(TMP, "h.pdf"), user_pw=PWD_VI)
PW.set_prompter(Prompter([PWD_VI]))
rep = translate_pdf_layout(h, os.path.join(TMP, "h-vi.pdf"), FakeTranslator(), OPTS)
check("H1 dich xong + ban dich mo bang mat khau co dau",
      "[VI]" in text_of(os.path.join(TMP, "h-vi.pdf"), PWD_VI), rep.get("warnings"))

# ------------------------------------------------- I. dot nhieu file: file khoa bo qua
print("== I. dot 3 file: file khoa sai mat khau bi bo qua, 2 file con lai van dich ==")
PW.forget_all()
plain1 = os.path.join(TMP, "p1.pdf")
dd = fitz.open()
dd.new_page().insert_text((72, 100), "Plain heart page.", fontsize=12)
dd.save(plain1)
dd.close()
plain2 = os.path.join(TMP, "p2.pdf")
dd = fitz.open()
dd.new_page().insert_text((72, 100), "Plain lung page.", fontsize=12)
dd.save(plain2)
dd.close()
locked = make_pdf(os.path.join(TMP, "k.pdf"))
PW.set_prompter(Prompter(["x", "y", "z"]))
done, skipped = [], []
for src in (plain1, locked, plain2):
    try:
        translate_pdf_layout(src, src[:-4] + "-vi.pdf", FakeTranslator(), OPTS)
        done.append(os.path.basename(src))
    except PW.PdfPasswordError as e:
        skipped.append((os.path.basename(src), e.reason))
check("I1 2 file thuong dich xong", done == ["p1.pdf", "p2.pdf"], done)
check("I2 file khoa bi bo qua (wrong)", skipped == [("k.pdf", "wrong")], skipped)

# ------------------------------------------------- J. file doi tren dia sau khi mo khoa
print("== J. file goc bi thay (mat khau khac) sau khi mo khoa -> hoi lai ==")
PW.forget_all()
j = make_pdf(os.path.join(TMP, "j.pdf"))
PW.set_prompter(Prompter([PWD]))
PW.unlock(j)
os.remove(j)
make_pdf(j, user_pw="khac-hoan-toan")
pr = Prompter(["khac-hoan-toan"])
PW.set_prompter(pr)
st = PW.unlock(j)
check("J1 hoi lai va mo duoc", st == "unlocked" and len(pr.calls) == 1, (st, pr.calls))
check("J2 doc dung noi dung moi", "Heart failure" in fitz.open(j)[0].get_text())

# ------------------------------------------------- K. mat khau KHONG nam trong file nao
print("== K. ro ri: mat khau khong co trong bat ky file nao app ghi ==")
from app import config  # noqa: E402
from app.error_codes import log_event  # noqa: E402

log_event("WARNING", "E-PDF-03", "test log sau khi mo khoa")
leaks = []
for base in (_isolate.DATA_DIR, _isolate.ROOT):
    for root, _dirs, files in os.walk(base):
        for fn in files:
            fp = os.path.join(root, fn)
            try:
                data = open(fp, "rb").read()
            except OSError:
                continue
            for secret in (PWD, PWD_VI, "khac-hoan-toan"):
                for enc in ("utf-8", "utf-16-le"):
                    if secret.encode(enc) in data:
                        leaks.append((fp, secret))
check("K1 0 file chua mat khau (log, settings, PendingUpgrades, ban dich, tam)", not leaks, leaks)
check("K2 log ton tai va da quet", os.path.exists(config.LOG_PATH), config.LOG_PATH)
check("K3 repr entry khong lo mat khau", all(PWD not in repr(e) for e in PW._ENTRIES.values()))
pend = os.path.join(_isolate.DATA_DIR, "pending_upgrades.json")
check("K4 PendingUpgrades (neu co) khong chua mat khau",
      not os.path.exists(pend) or PWD not in open(pend, encoding="utf-8").read())
# Chuoi loi / bao cao: dump JSON bao cao co mat khau?
check("K5 bao cao JSON khong chua mat khau", PWD_VI not in json.dumps(rep, ensure_ascii=False))

# ------------------------------------------------- L. chuoi cu khong dau -> co dau
print("== L. chuoi cu khong dau (pdf_tools/handoff/probe) -> cau co dau ==")
for s in ("PDF bi khoa bang mat khau - hay mo khoa truoc khi dich", "E-PDF-03: PDF bi khoa bang mat khau"):
    out = W.for_user(s, "vi")
    check(f"L1 vi co dau: {s[:30]}", "mật khẩu" in out, out)
check("L2 classify PDFError cu -> khong crash", classify_exception(PDFError("PDF bi khoa"))[0].startswith("E-"))

PW.set_prompter(None)
print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    sys.exit(1)
