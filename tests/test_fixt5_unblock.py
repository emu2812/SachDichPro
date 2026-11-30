"""FIXT-5 (real PC 2026-11-30 11:04-11:15, run A4): request 1 het gio cho xac minh
600 s -> browser_block 600 s; user tich, request 2 CUNG cua so tra loi -> Google dung
duoc, nhung chan bo nho van giu -> doan tiep theo bao "cho Google" them ~10 phut.
Goi HAM THAT Translator.translate_raw, Google GIA o lop worker.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import translator as T  # noqa: E402
from app.google_browser import GoogleBrowserTimeoutError  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name, extra)


PLAN = []
CALLS = []


class W:
    def __init__(self, on_verification_needed=None):
        self.alive = True

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        act = PLAN.pop(0) if PLAN else "ok"
        if act == "timeout":
            raise GoogleBrowserTimeoutError("het 600 s cho xac minh")
        if act == "empty":
            return ""
        return "vi:" + text

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    return tr


# U1-U3: timeout -> chan; tra loi that ke tiep -> bo chan, doan sau dich ngay
tr = mk_tr()
PLAN[:] = ["timeout"]
CALLS.clear()
try:
    tr._google_translate_via_browser_once("The heart pumps blood through the body.", "en", "vi")
    raised = False
except Exception as e:  # noqa: BLE001
    raised = isinstance(e, T.RateLimitedError)
check("U1 het gio xac minh -> RateLimitedError + chan bo nho", raised and tr.browser_block.is_blocked("google"))
# request dang bay (vd lo ca trang da qua kiem tra truoc khi chan) tra loi that
out = tr._google_translate_via_browser_once("Antibodies bind antigen.", "en", "vi")
check("U2 tra loi that sau khi user tich -> bo chan bo nho", out.startswith("vi:") and not tr.browser_block.is_blocked("google"),
      f"blocked={tr.browser_block.is_blocked('google')}")
n0 = len(CALLS)
try:
    out3 = tr.translate_raw("Complement lyses bacteria.", "en", "vi")
except Exception as e:  # noqa: BLE001
    out3 = f"EXC {type(e).__name__}: {e}"
check("U3 doan tiep theo dich ngay (khong cho them ~10 phut)", isinstance(out3, str) and out3.startswith("vi:") and len(CALLS) == n0 + 1,
      repr(out3)[:120])

# U4: tra loi RONG khong duoc bo chan
tr = mk_tr()
PLAN[:] = ["timeout", "empty"]
try:
    tr._google_translate_via_browser_once("x one", "en", "vi")
except Exception:  # noqa: BLE001
    pass
try:
    tr._google_translate_via_browser_once("x two", "en", "vi")
except Exception:  # noqa: BLE001
    pass
check("U4 tra loi rong -> VAN chan (khong bo chan nham)", tr.browser_block.is_blocked("google"))

# U5: chua chan + tra loi that -> khong doi gi
tr = mk_tr()
PLAN[:] = []
tr._google_translate_via_browser_once("plain", "en", "vi")
check("U5 khong chan -> van khong chan", not tr.browser_block.is_blocked("google"))

# ---- P: khoi Google DA tra loi nhung bi kiem tra loai (mat so) -> KHONG ghi viec
# nang cap (real PC A4 11:27: dich lai ca file 3 luot ~77 s/luot o nen, vo ich)
import re  # noqa: E402

from app import online_policy as OP  # noqa: E402


class WD(W):
    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        out = []
        for ln in text.split("\n"):
            if ln.strip() and "dose" in ln:
                ln = re.sub(r"\d+", "", ln, count=1)  # Google lam mat 1 so
            out.append(("vi:" + ln) if ln.strip() else ln)
        return "\n".join(out)


def mk_tr2():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=WD)
    tr._browser_unavailable = False
    tr.reset_batch_flags()
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


tr = mk_tr2()
try:
    tr.translate_paragraph("The dose was 500 mg twice daily.", "en", "vi")
    exc = None
except Exception as e:  # noqa: BLE001
    exc = e
check("P1 Google mat so -> loi co danh dau online_rejected", exc is not None and T.is_online_rejection(exc),
      f"{type(exc).__name__}: {str(exc)[:80]}")
wrapped = None
try:
    try:
        raise exc
    except Exception as e0:  # noqa: BLE001
        raise RuntimeError("giu goc") from e0
except Exception as e1:  # noqa: BLE001
    wrapped = e1
check("P2 lop tren boc lai (raise ... from e) -> van nhan ra", T.is_online_rejection(wrapped))

# (duong cho Google that su - online-only gate cho vo han -> kiem tra o muc loi)
exc2 = T.AllProvidersBlocked("Tất cả nhà cung cấp đều bị giới hạn tốc độ", blocked=["google"])
check("P3 loi chan / cho xac minh -> KHONG phai online_rejected (van cho nang cap)", not T.is_online_rejection(exc2))
check("P4 pending_blocks tru khoi bi kiem tra loai",
      OP.pending_blocks({"failure_reasons": {"loi_dich": 3}, "online_rejected_blocks": 2, "offline_blocks": 1}) == 2
      and OP.pending_blocks({"failure_reasons": {"loi_dich": 3}}) == 3)

# P5: PDF THAT (translate_pdf_layout) - 1 khoi mat so -> bao cao giu goc, khong cho nang cap
import fitz  # noqa: E402, I001
from app import pdf_translate as PT  # noqa: E402

d = tempfile.mkdtemp(prefix="sd-fixt5-")
pdf = os.path.join(d, "p.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_textbox(fitz.Rect(60, 80, 530, 160), "The immune system protects the body against infection by bacteria and viruses.", fontsize=11)
pg.insert_textbox(fitz.Rect(60, 200, 530, 280), "The dose of amoxicillin was 500 mg given three times daily for seven days.", fontsize=11)
doc.save(pdf)
tr = mk_tr2()
rep = PT.translate_pdf_layout(pdf, os.path.join(d, "p-vi.pdf"), tr, {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}})
ld = (rep.get("failure_reasons") or {}).get("loi_dich", 0)
check("P5 PDF: khoi mat so giu goc + dem loi_dich (trung thuc)", ld >= 1, f"loi_dich={ld}")
check("P6 PDF: khoi do dem online_rejected_blocks -> pending_blocks = 0 (khong dich lai ca file o nen)",
      rep.get("online_rejected_blocks", 0) == ld and OP.pending_blocks(rep) == 0,
      f"online_rejected={rep.get('online_rejected_blocks')} pending={OP.pending_blocks(rep)}")

# P7: DOCX THAT (translate_office) - 1 doan mat so
import docx  # noqa: E402

from app import office as O  # noqa: E402

dd = docx.Document()
dd.add_paragraph("The immune system protects the body.")
dd.add_paragraph("The dose was 250 mg every 8 hours.")
dsrc = os.path.join(d, "a.docx")
dd.save(dsrc)
tr = mk_tr2()
rep = O.translate_office(dsrc, os.path.join(d, "a_vi.docx"), tr, {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}})
check("P7 DOCX: doan mat so giu goc (failed>=1), pending_blocks = 0",
      int(rep.get("failed_blocks", 0)) >= 1 and OP.pending_blocks(rep) == 0,
      f"failed={rep.get('failed_blocks')} rej={rep.get('online_rejected_blocks')} pending={rep.get('pending_blocks')}")

# ---- D: ngay d/m/y duoc bao ve (Google doi "23/11/2026" -> "November 23, 2026")
import openpyxl  # noqa: E402


class WDate(W):
    def translate(self, text, src, dst, timeout=None):
        CALLS.append(text)
        t = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", r"November \1, \3", text)
        t = re.sub(r"\b(\d{1,2})/(\d{1,2})\b", r"November \1", t)
        return "\n".join(("en:" + ln) if ln.strip() else ln for ln in t.split("\n"))


def mk_tr3():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=WDate)
    tr._browser_unavailable = False
    tr.reset_batch_flags()
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


wb = openpyxl.Workbook()
ws = wb.active
cells = ["Thứ 2\n23/11/2026", "Thứ 3\n24/11/2026", "Thứ 3 (24/11): nghỉ cả ngày", "Sáng\n7:30 - 12:00"]
for k, v in enumerate(cells, 1):
    ws.cell(row=1, column=k, value=v)
xsrc = os.path.join(d, "lich.xlsx")
wb.save(xsrc)
tr = mk_tr3()
rep = O.translate_office(xsrc, os.path.join(d, "lich_en.xlsx"), tr, {"src_lang": "vi", "dst_lang": "en", "specialty": "general", "glossary": {}})
ws2 = openpyxl.load_workbook(os.path.join(d, "lich_en.xlsx")).active
got = [ws2.cell(row=1, column=k).value for k in range(1, 5)]
check("D1 o lich co ngay: DICH (khong giu goc) + ngay giu nguyen chu so",
      all(str(g).startswith("en:") for g in got) and "23/11/2026" in got[0] and "24/11" in got[2]
      and int(rep.get("failed_blocks", 0)) == 0, repr(got))
check("D2 khong bao ve nham: 7:30, 5/325 mg, 1.5/2, CD4/CD8",
      T.DATE_RE.findall("7:30 5/325 mg 1.5/2 CD4/CD8 12/2026") == [])

# ---- D3/D4: "Thứ 2" -> "Monday" la dung (khong mat so); sai thu van bi bat
from app import quality as Q  # noqa: E402

check("D3 'Thứ 2\\n23/11/2026' -> 'Monday\\n23/11/2026' khong bi coi la mat so",
      not Q.check_numbers("Thứ 2\n23/11/2026", "Monday\n23/11/2026")
      and not Q.check_numbers("Tuần từ thứ 2 đến thứ 6", "Week from Monday to Friday")
      and not Q.check_numbers("Lundi", "Thứ 2"))
check("D4 sai thu (Thứ 2 -> Tuesday) VAN bi bat; so khac van bi bat",
      bool(Q.check_numbers("Thứ 2", "Tuesday")) and bool(Q.check_numbers("Thứ 2 ngày 23", "Monday ngày 24")))

check("D5 'Việt Nam' khong phai so 5; 'THÁNG 12/2026' -> 'DECEMBER 2026' khong mat so",
      not Q.check_numbers("Thứ 3 (24/11): Ngày Văn hoá Việt Nam — nghỉ cả ngày", "Tuesday (24/11): Vietnamese Culture Day — all day off")
      and not Q.check_numbers("LỊCH THỰC HÀNH THÁNG 12/2026 – THÁNG 01/2027", "PRACTICE SCHEDULE DECEMBER 2026 – JANUARY 2027")
      and not Q.check_numbers("take 1/2 tablet", "uống nửa viên") and not Q.check_numbers("dùng năm viên", "take 5 tablets"))
check("D6 sai thang / mat so / 'nam' thay so 5 VAN bi bat",
      bool(Q.check_numbers("THÁNG 12/2026", "NOVEMBER 2026")) and bool(Q.check_numbers("uống 5 viên", "uống nam viên"))
      and bool(Q.check_numbers("Thứ 3 (24/11)", "Tuesday (25/11)")))

check("D7 'two‐thirds' -> '2/3' (sach A p.545 that) khong lech so; 'half-life' van la thuat ngu",
      not Q.check_numbers("in approximately two\u2010thirds of progressive MS patients for 5 years",
                          "ở khoảng 2/3 số bệnh nhân MS tiến triển trong 5 năm")
      and not Q.check_numbers("a half-life of 2 h", "thời gian bán hủy 2 giờ")
      and bool(Q.check_numbers("one third of cells", "2/3 tế bào")))

check("D8 'không' (phu dinh) khong phai so 0; 'một' = mao tu a/an (de thi Word that cua user)",
      not Q.check_numbers("2. Chức năng hoạt hóa hệ miễn dịch không đặc hiệu", "2. Non-specific immune system activation function")
      and not Q.check_numbers("Là bệnh không có γ-globulin trong máu;", "A disease where there is no γ-globulin in the blood;")
      and not Q.check_numbers("cho một ví dụ phân tích", "give an analytical example"))
check("D9 an toan lieu: 'một viên'->'two tablets', '1 viên'->'a tablet', 'không phẩy năm'->'5' VAN bi bat",
      bool(Q.check_numbers("uống một viên", "take two tablets")) and bool(Q.check_numbers("uống 1 viên", "take a tablet"))
      and bool(Q.check_numbers("không phẩy năm mg", "5 mg")))

check("D10 'thứ hai' -> 'second' (so thu tu) khong lech; 'thứ hai'->'third' / '2 lần'->'second' VAN bi bat",
      not Q.check_numbers("cơ chế quá mẫn với kháng nguyên vào lần thứ nhất và thứ hai", "hypersensitivity to antigen in the first and second exposure")
      and bool(Q.check_numbers("lần thứ hai", "the third time")) and bool(Q.check_numbers("tiêm 2 lần", "inject a second time")))

check("D11 'over one‐third' -> 'hơn một phần ba' / 'un tiers' khong lech (A4 p.545 that); 'một phần ba'->'two-thirds' VAN bi bat",
      not Q.check_numbers("Overall, over one\u2010third of difficult cases of SLE achieve drug\u2010free remission. Mortality is around 5%.",
                          "Nhìn chung, hơn một phần ba các trường hợp khó mắc bệnh SLE đạt được sự thuyên giảm. Tỷ lệ tử vong là khoảng 5%.")
      and not Q.check_numbers("two-thirds of patients", "les deux tiers des patients")
      and not Q.check_numbers("1/3 số ca", "one-third of cases")
      and bool(Q.check_numbers("một phần ba số ca", "two-thirds of cases")))

print(f"\n{len(passed)}/{len(passed) + len(failed)} {'PASS' if not failed else 'FAIL'}")
sys.exit(1 if failed else 0)
