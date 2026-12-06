"""PREP-7 (1.6.8 C5/N10 phan con lai): chi so tren/duoi SONG SOT qua LUU / MO LAI project .sach
va hien dung o tab Doc sach (chi doc). Ham THAT: pdf_page_paragraphs, script_text.pdf_page_pairs,
project.save_project/load_project, exporter.export_txt/export_docx, GUI that (xvfb) _load_reader_page.
Chay: OMP_THREAD_LIMIT=1 xvfb-run -a python tests/test_c5b_project.py ; SD_SRC=<1.6.7> -> phai FAIL.
Trang scan: OCR khong co co chu -> khong doi chu (khong doan); xem prep7/c5_scan_measure.txt."""
import json
import os
import socket
import sys
import tempfile
import zipfile
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import exporter as EX  # noqa: E402
from app.pdf_tools import pdf_page_paragraphs  # noqa: E402
from app.project import load_project, new_project, save_project  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:300], flush=True)


TMP = tempfile.mkdtemp(prefix="c5b_")
PDF = os.path.join(TMP, "sup.pdf")
d = fitz.open()
p = d.new_page()


def run(x, y, t, fs):
    p.insert_text((x, y), t, fontsize=fs)
    return x + fitz.get_text_length(t, fontsize=fs)


x = run(72, 100, "Leukocytes 4-10 x 10", 11)
x = run(x, 96, "9", 7)
x = run(x, 100, "/l in adults and CD4", 11)
x = run(x, 96, "+", 7)
run(x, 100, " cells.", 11)
x = run(72, 130, "Room 109 is here.", 11)
d.save(PDF)
d.close()

orig = pdf_page_paragraphs(PDF, 0)
try:
    from app.script_text import pdf_page_pairs

    pairs = pdf_page_pairs(PDF, 0)
except ImportError:
    pairs = []
trans = "Bạch cầu 4-10 x 109/l ở người lớn và tế bào CD4+.\n\nPhòng 109 ở đây."
page = {"source": PDF, "page_no": 0, "page_in_file": 1, "orig": orig, "trans": trans, "warnings": []}
if pairs:
    page["scripts"] = pairs
data = new_project("sup.pdf", "en", "vi", "medical")
data["pages"] = [page]
sp = os.path.join(TMP, "b.sach")
save_project(sp, data)
raw = json.load(open(sp, encoding="utf-8"))
check("P1 file .sach luu cap chi so (scripts)", raw["pages"][0].get("scripts"), raw["pages"][0].keys())
ld = load_project(sp)
pg = ld["pages"][0]
check("P2 mo lai: chu goc + ban dich KHONG doi (chi so chi o ban xuat/hien thi)",
      pg["orig"] == orig and pg["trans"] == trans)
txt = os.path.join(TMP, "o.txt")
EX.export_txt(txt, "T", ld["pages"])
t = open(txt, encoding="utf-8").read()
check("P3 xuat TXT sau khi MO LAI project: 10⁹/l + CD4⁺", "10⁹/l" in t and "CD4⁺" in t, t)
check("P4 so thuong 'Phòng 109' giu nguyen", "Phòng 109 " in t, t)
dx = os.path.join(TMP, "o.docx")
EX.export_docx(dx, "T", ld["pages"], "vi", "en")
xml = zipfile.ZipFile(dx).read("word/document.xml").decode("utf-8")
check("P5 xuat Word sau khi MO LAI: 10⁹/l ca goc lan dich", xml.count("10⁹/l") >= 2, xml.count("10⁹/l"))

# project CU (1.6.7, khong co 'scripts') -> mo + xuat giong 1.6.7
old = new_project("old", "en", "vi")
old["pages"] = [{"source": PDF, "page_no": 0, "orig": "a 109 b", "trans": "x 109/l y", "warnings": []}]
op = os.path.join(TMP, "old.sach")
save_project(op, old)
EX.export_txt(txt, "T", load_project(op)["pages"])
check("P6 project cu khong co cap: TXT giong 1.6.7", "x 109/l y" in open(txt, encoding="utf-8").read())

# GUI that: tab Doc sach
from app import gui as G  # noqa: E402


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


for pt in (patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip),
           patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
           patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
           patch.object(G.messagebox, "showerror", lambda *a, **k: None)):
    pt.start()
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
app = G.App()
try:
    app.update()
    with patch.object(G.filedialog, "askopenfilename", lambda *a, **k: sp):
        app._open_project()  # mo project THAT qua menu
    app.update()
    shown_t = app.read_trans.get("1.0", "end")
    shown_o = app.read_orig.get("1.0", "end")
    check("P7 tab Doc sach (mo .sach): ban dich hien 10⁹/l, CD4⁺", "10⁹/l" in shown_t and "CD4⁺" in shown_t, shown_t)
    check("P8 tab Doc sach: chu goc hien 10⁹/l", "10⁹/l" in shown_o, shown_o)
    check("P9 du lieu trang trong app KHONG bi sua", app.pages[0]["trans"] == trans and app.pages[0]["orig"] == orig)
    with patch.object(G.filedialog, "askopenfilename", lambda *a, **k: op):
        app._open_project()
    app.update()
    check("P10 project cu: tab Doc sach hien nguyen chu (khong doi)",
          "x 109/l y" in app.read_trans.get("1.0", "end"), app.read_trans.get("1.0", "end"))
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
