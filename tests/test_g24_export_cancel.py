"""1.6.8 G-24 (gop y #2): xuat PDF giu bo cuc (va file Word di kem) chay o luong nen nhung KHONG co tien do tung trang
va bam Dung KHONG huy duoc (user phai cho het file). Test goi HAM THAT:
  A  gui.App._layout_progress_cb: moi trang -> 1 tin 'stage' (saving, 'ten: trang X/Y'); sau khi Dung -> nem huy.
  B  translate_pdf_layout THAT + callback do: huy o trang 2/4 -> KHONG tao file dich, KHONG de lai .tmp, may dich
     khong bi goi them sau trang huy.
  C  _stop_job dat co huy xuat; nut Dung bat khi luong xuat con chay (doc ma nguon _refresh_run_buttons).
  D  chuoi i18n vi/en/fr co du (vi co dau, en/fr khong con tieng Viet).
Chay:  python tests/test_g24_export_cancel.py
       SD_SRC=<cay cu> python tests/test_g24_export_cancel.py   (phai FAIL)
"""
import inspect
import os
import queue
import re
import sys
import threading

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, SRC)
import _isolate  # noqa: E402,F401
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

FAILS = []
N = [0]
TMP = _isolate.ROOT
VI = re.compile(r"[ăđơưạảãẹẻẽịỉĩọỏõụủũỳỵỷỹắằẳẵặấầẩẫậếềểễệốồổỗộớờởỡợứừửữự]", re.I)  # chi chu RIENG tieng Viet (fr co a/e/o dau)


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


try:
    from app import gui as G
    from app import i18n as I
    from app import pdf_translate as PT
except Exception as e:  # noqa: BLE001
    print("import loi:", type(e).__name__, e)
    raise

T = getattr(I, "TRANSLATIONS", None) or getattr(I, "STRINGS", None) or {}


class _Fake:
    def __init__(self):
        self.job_queue = queue.Queue()
        self._lang = "vi"

    def t(self, key, **kw):
        s = (T.get("vi") or {}).get(key, key)
        try:
            return s.format(**kw)
        except Exception:  # noqa: BLE001
            return s


# ---------------- A
cb_fn = getattr(G.App, "_layout_progress_cb", None)
check("A0 co _layout_progress_cb", callable(cb_fn))
Cancel = getattr(G, "LayoutExportCancelled", None)
check("A0b co LayoutExportCancelled", Cancel is not None)
if callable(cb_fn) and Cancel is not None:
    f = _Fake()
    ev = threading.Event()
    cb = cb_fn(f, os.path.join(TMP, "sach.pdf"), ev)
    cb(1, 4)
    cb(2, 4)
    msgs = []
    while not f.job_queue.empty():
        msgs.append(f.job_queue.get())
    check("A1 2 trang -> 2 tin stage 'saving'", len(msgs) == 2 and all(m[0] == "stage" and m[1][0] == "saving" for m in msgs),
          msgs)
    check("A2 tin ghi 'trang 2/4' + ten tep", bool(msgs) and "2/4" in str(msgs[-1][1][1]) and "sach.pdf" in str(msgs[-1][1][1]),
          msgs[-1:] if msgs else None)
    ev.set()
    try:
        cb(3, 4)
        check("A3 sau Dung -> nem huy", False, "khong nem")
    except Cancel:
        check("A3 sau Dung -> nem huy", True)

# ---------------- B
pdf = os.path.join(TMP, "g24_src.pdf")
d = fitz.open()
for i in range(4):
    p = d.new_page()
    p.insert_text((72, 100), f"Page {i + 1}. The patient was treated with antibiotics for ten days.", fontsize=11)
    p.insert_text((72, 130), "Blood cultures were negative and he recovered well afterwards.", fontsize=11)
d.save(pdf)
d.close()
dst = os.path.join(TMP, "g24_src_vi.pdf")


class _Tr:
    calls = []

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        _Tr.calls.append(text)
        return "Bản dịch tiếng Việt: " + text

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self.translate_paragraph(text, src, dst, glossary, specialty)


seen = []
calls_at_cancel = [None]


class _Stop(Exception):
    pass


StopExc = Cancel or _Stop


def _prog(done, total):
    seen.append((done, total))
    if done >= 2:
        calls_at_cancel[0] = len(_Tr.calls)
        raise StopExc("huy")


opts = {"src_lang": "en", "dst_lang": "vi", "specialty": "general", "glossary": {}, "ocr_dpi": 200}
err = None
try:
    PT.translate_pdf_layout(pdf, dst, _Tr(), opts, None, progress=_prog)
except StopExc:
    err = "cancel"
except Exception as e:  # noqa: BLE001
    err = f"{type(e).__name__}: {e}"
check("B1 huy truyen ra ngoai (khong bi nuot)", err == "cancel", err)
check("B2 progress goi tung trang, dung o 2/4", seen == [(1, 4), (2, 4)], seen)
check("B3 KHONG tao file dich", not os.path.exists(dst))
left = [n for n in os.listdir(TMP) if n.endswith(".tmp")]
check("B4 KHONG de lai .tmp", not left, left)
check("B5 khong goi may dich them sau khi huy", calls_at_cancel[0] is not None and len(_Tr.calls) == calls_at_cancel[0],
      (calls_at_cancel[0], len(_Tr.calls)))

# ---------------- C
src_stop = inspect.getsource(G.App._stop_job)
check("C1 _stop_job dat co huy xuat", "_layout_cancel" in src_stop)
src_btn = inspect.getsource(G.App._refresh_run_buttons)
check("C2 nut Dung bat khi dang xuat", "_layout_thread" in src_btn)
src_exp = inspect.getsource(G.App)
check("C3 luong xuat truyen progress= vao translate_pdf_layout", "progress=_prog" in src_exp)
check("C4 luong xuat bat LayoutExportCancelled", "except LayoutExportCancelled" in src_exp)

# ---------------- D
for k in ("log_layout_cancelled", "layout_page_progress"):
    v = (T.get("vi") or {}).get(k)
    e = (T.get("en") or {}).get(k)
    fr = (T.get("fr") or {}).get(k)
    ok = bool(v and e and fr) and not VI.search(e or "") and not VI.search(fr or "")
    if k == "log_layout_cancelled":
        ok = ok and bool(VI.search(v or ""))
    check(f"D {k} vi/en/fr", ok, (v, e, fr))

print(f"\nTONG {N[0]} | FAIL {len(FAILS)}")
if FAILS:
    print("FAILED:", FAILS)
    sys.exit(1)
