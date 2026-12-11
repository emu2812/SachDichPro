"""1.6.8.3 LANE B - MAT MANG voi cong tac 'Dịch tạm offline khi mất mạng' TAT (mac dinh, user 2026-12-11 11:21).
App THAT (Tk) + dot dich THAT 1 trang PDF (translate_pdf_layout). Mang gia o MUC SOCKET: socket.getaddrinfo nem
socket.gaierror(11001) trong ~8 giay dau (nhu rut day mang), sau do ham Google gia tra ban dich 'GG: ...'.
Khong Lens/Google that, ho so tam (_isolate).
  N1 trong luc mat mang: dong trang thai 'Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — sach.pdf trang 1/1'
  N2 co mang lai: 'Đã có mạng lại — tiếp tục bằng Lens/Google.' va dot TU dich tiep (khong bam gi)
  N3 file ban dich ghi xong, chu da dich bang Google gia ('GG:'), khong doan nao dich offline
  N4 0 dong nhat ky Tesseract / argos / offline / ctranslate2 / rapidocr / llama; 0 tien trinh tesseract
  N5 0 module offline trong sys.modules (engine_plan.OFFLINE_MODULES)
  N6 khong hoi gi (khong hop thoai), khong popup bao cao
Chay (PC): python tests/test_v1683_laneB_net.py ; SD_SRC=<cay 1.6.8.2> -> phai FAIL (khong co cong tac / su kien).
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402

os.makedirs(C.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\v1683\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as _f:  # ho so 1.6.8.2 cu: migration phai dua ve TAT
    json.dump({"ui_lang": "vi", "translate_mode": "online_ask_offline", "src_lang": "en", "dst_lang": "vi",
               "open_after": "none", "first_guide_done": True, "first_run_guide_done": True,
               "tesseract_path": _TESS, "ocr_lens": True, "ocr_reader": "auto"}, _f)

from app import google_batch as GB  # noqa: E402
from app import gui as G  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:800], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR
DOWN_UNTIL = [0.0]
NFAIL, NOK = [0], [0]
_real_gai = socket.getaddrinfo


def _gai(host, *a, **k):
    if time.time() < DOWN_UNTIL[0] and host not in ("127.0.0.1", "localhost", "::1"):
        raise socket.gaierror(11001, "getaddrinfo failed")
    return _real_gai(host, *a, **k)


ARM = [False]


def _gg(text, *a, **k):
    if ARM[0]:  # mat mang bat dau DUNG luc goi Google dau tien (lan chay PC 18:28: 8 s dau da het truoc khi toi Google o 12.5 s)
        ARM[0] = False
        DOWN_UNTIL[0] = time.time() + float(os.environ.get("NET_DOWN_S", "40"))
    try:
        socket.getaddrinfo("translate.googleapis.com", 443)  # = request that: phan giai ten truoc
    except socket.gaierror:
        NFAIL[0] += 1
        raise
    except Exception:  # noqa: BLE001 - _isolate chan mang that khi DA co mang gia -> coi nhu co mang
        pass
    NOK[0] += 1
    return SEP.join("GG: " + s for s in text.split(SEP))


TESS_PROC = []
_real_popen = subprocess.Popen


class _Popen(_real_popen):
    def __init__(self, args, *a, **k):
        if "tesseract" in str(args).lower():
            TESS_PROC.append(str(args)[:200])
        super().__init__(args, *a, **k)


ASKED, REPORTS = [], []
P = [patch.object(socket, "getaddrinfo", _gai),
     patch.object(T, "_google_translate", side_effect=_gg),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(subprocess, "Popen", _Popen),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: ASKED.append(("info",) + a[:2])),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: ASKED.append(("warn",) + a[:2])),
     patch.object(G.messagebox, "showerror", lambda *a, **k: ASKED.append(("err",) + a[:2])),
     patch.object(G.messagebox, "askyesno", lambda *a, **k: (ASKED.append(("yn",) + a[:2]), False)[1]),
     patch.object(G.messagebox, "askyesnocancel", lambda *a, **k: (ASKED.append(("ync",) + a[:2]), None)[1]),
     patch.object(G, "open_path", lambda p: True)]
for p in P:
    p.start()
patch.object(G.App, "_open_report_dialog", lambda *a, **k: REPORTS.append(1)).start()
patch.object(G.App, "_attn_notify", lambda *a, **k: None).start()

d = os.path.join(_isolate.ROOT, "books", "net")
os.makedirs(d, exist_ok=True)
pdf = os.path.join(d, "sach.pdf")
doc = fitz.open()
pg = doc.new_page(width=595, height=842)
pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
doc.save(pdf)
doc.close()
dst = os.path.join(d, "sach-vi.pdf")

app = G.App()
app.update()
try:
    from app import engine_plan as EP

    check("N0 ho so cu (online_ask_offline + OCR auto) -> cong tac TAT sau migration",
          G.offline_fallback_on(app.settings) is False, app.settings.get("offline_fallback_on_no_network"))
    log0 = os.path.getsize(C.LOG_PATH) if os.path.exists(C.LOG_PATH) else 0
    app.files = [pdf]
    app._refresh_file_list()
    G.set_out_format(app.settings, "pdf", kind="pdf") if hasattr(G, "set_out_format") else None
    ARM[0] = True
    app._start_job()
    t0 = time.time()
    SEEN = []
    done_at = None
    while time.time() - t0 < 300:
        app.update()
        st = app.status_var.get()
        if not SEEN or SEEN[-1][1] != st:
            SEEN.append((round(time.time() - t0, 1), st))
        jt = app.job_thread
        lt = getattr(app, "_layout_thread", None)
        if (jt is None or not jt.is_alive()) and (lt is None or not lt.is_alive()) and os.path.exists(dst) \
                and (getattr(app, "_finish_shown_text", "") or ""):
            done_at = done_at or time.time()
            if time.time() - done_at > 1.5:
                break
        time.sleep(0.03)
    for _ in range(20):
        app.update()
        time.sleep(0.02)
    print("-- trang thai da thay:", *SEEN, sep="\n   ", flush=True)
    paused = [s for s in SEEN if s[1].startswith("Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — sach.pdf trang 1/1")]
    check("N1 mat mang: 1 dong 'Mất mạng — đã tạm dừng, có mạng sẽ tự dịch tiếp — sach.pdf trang 1/1'", bool(paused),
          SEEN[:12])
    back = [s for s in SEEN if s[1].startswith("Đã có mạng lại — tiếp tục bằng Lens/Google")]
    # Dong 'Đã có mạng lại' o thanh trang thai chi hien den khi buoc ke tiep (vd 'Đang xuất PDF') thay -> co the
    # ngan hon 1 vong poll; bang chung chinh = nhat ky (1 dong, sau dong mat mang) + thanh trang thai hoac nhat ky.
    with open(C.LOG_PATH, encoding="utf-8", errors="replace") as _lf0:
        _lf0.seek(log0)
        _lg0 = _lf0.read()
    _ip, _ib = _lg0.find("Mất mạng — đã tạm dừng"), _lg0.find("Đã có mạng lại — tiếp tục bằng Lens/Google")
    check("N2 co mang lai: 'Đã có mạng lại — tiếp tục bằng Lens/Google.' (tu dich tiep, sau dong mat mang)",
          (bool(back) or _ib >= 0) and (_ip < 0 or _ib > _ip), (SEEN[:12], _ip, _ib))
    check("N2 that su da mat mang roi co lai (>=1 lan loi gaierror, >=1 lan Google tra loi)", NFAIL[0] >= 1 and NOK[0] >= 1,
          (NFAIL[0], NOK[0]))
    txt = ""
    if os.path.exists(dst):
        with fitz.open(dst) as _o:
            txt = "".join(p.get_text() for p in _o)
    check("N3 file ban dich ghi xong, chu dich bang Google ('GG:')", os.path.exists(dst) and "GG:" in txt, txt[:300])
    with open(C.LOG_PATH, encoding="utf-8", errors="replace") as _lf:
        _lf.seek(log0)
        new_log = _lf.read()
    bad = [ln for ln in new_log.splitlines()
           if re.search(r"tesseract|argos|offline|ctranslate|rapidocr|llama|vinai", ln, re.I)]
    print("-- nhat ky mang:", *[ln[:220] for ln in new_log.splitlines() if re.search(r"NET|Google|mạng|mang", ln)][:40],
          sep="\n   ", flush=True)
    check("N4 0 dong nhat ky Tesseract/argos/offline/ctranslate2/rapidocr/llama", not bad, bad[:8])
    check("N4 0 tien trinh tesseract", not TESS_PROC, TESS_PROC[:3])
    loaded = [m for m in EP.OFFLINE_MODULES if m in sys.modules]
    check("N5 0 module offline da nap", not loaded, loaded)
    check("N6 khong hop thoai nao, khong popup bao cao", not ASKED and not REPORTS, (ASKED[:3], len(REPORTS)))
    n_paused_lines = new_log.count("Mất mạng — đã tạm dừng")
    check("N6 nhat ky: dong 'Mất mạng — đã tạm dừng' chi 1 lan (khong chong)", n_paused_lines == 1, n_paused_lines)
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass

ok = sum(1 for _n, o in R if o)
print(f"\n== {ok}/{len(R)} OK ==", flush=True)
sys.exit(0 if ok == len(R) else 1)
