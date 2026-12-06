"""V168-NEXT-2: (a) bo test KHONG mo cua so ngoai (tests/_no_open.py); (b) Xuat Word giu bo cuc gan giao dien
(gui.word_flow_mode / gui.build_word_flow, chuoi vi/en/fr, song ngu trong word_flow). Ham THAT, cai dat THAT.
Chay: python tests/test_next2.py  (PC: C:\\SachDichTest\\venv)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_open  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import subprocess  # noqa: E402
import webbrowser  # noqa: E402

from app import config as C  # noqa: E402
from app import i18n  # noqa: E402

P, F = [], []


def check(name, ok, info=""):
    (P if ok else F).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))


# ---------------- (a) chan mo cua so
n0 = len(_no_open.HITS)
os.startfile("khong_ton_tai.pdf")  # khong mo, khong nem loi
check("os.startfile bi chan + ghi lai", len(_no_open.HITS) == n0 + 1, _no_open.HITS[-1:])
check("webbrowser.open bi chan, tra True", webbrowser.open("https://example.invalid") is True)
r = subprocess.run(["explorer", "/select,", "x.pdf"])
check("explorer bi chan (tien trinh gia rc 0)", r.returncode == 0 and "explorer" in _no_open.HITS[-1])
r = subprocess.run([sys.executable, "-c", "import os;os.startfile('con.pdf');print('ok')"], capture_output=True,
                   text=True)
check("tien trinh Python CON cung bi chan (sitecustomize)", "[NO_OPEN] blocked" in r.stderr and "ok" in r.stdout,
      r.stderr[-300:])
r = subprocess.run([sys.executable, "-c", "print(1+1)"], capture_output=True, text=True)
check("Python/tien trinh binh thuong van chay", r.stdout.strip() == "2", r.stdout)
from app import after_done  # noqa: E402

# KHONG goi that (neu chan hong se lam ngu/tat may user): chi kiem lop chan da gan dung cho
check("ngu may that (SetSuspendState) da duoc thay bang ham chan", getattr(after_done._suspend, "_sd_guard", False))
check("lenh tat may 'shutdown /s /t 0' se bi chan",
      _no_open._should_block(after_done.command_for("shutdown", os_name="nt") or ["shutdown", "/s", "/t", "0"], {}))
check("cmd /c start <file> se bi chan", _no_open._should_block(["cmd", "/c", "start", "", "x.pdf"], {}))
check("trinh xem ngoai (FineReader.exe) se bi chan",
      _no_open._should_block([r"C:\Program Files (x86)\ABBYY FineReader 15\FineReader.exe", "x.pdf"], {}))
check("tesseract.exe KHONG bi chan", not _no_open._should_block([r"C:\SachDichTest\tesseract\tesseract.exe", "a"], {}))

# ---------------- (b) Word giu bo cuc: cai dat + chuoi
from app import gui as G  # noqa: E402

check("mac dinh word_flow_export = off", C.DEFAULT_SETTINGS.get("word_flow_export") == "off")
for v, want in ((False, "off"), (True, "translation"), (None, "off"), ("bilingual", "bilingual"),
                ("translation", "translation"), ("xyz", "off")):
    check(f"word_flow_mode({v!r}) = {want}", G.word_flow_mode({"word_flow_export": v}) == want)
check("cai dat cu (khong co khoa) -> off", G.word_flow_mode(C.load_settings() if hasattr(C, "load_settings") else {})
      in ("off",))
KEYS = ["lbl_word_flow", "word_flow_off", "word_flow_translation", "word_flow_bilingual", "hint_word_flow",
        "btn_word_flow_tr", "btn_word_flow_bi", "log_word_flow_done", "word_flow_err", "word_flow_locked"]
for lang in ("vi", "en", "fr"):
    miss = [k for k in KEYS if i18n.get(lang, k) in (None, "", k)]
    check(f"chuoi {lang} du {len(KEYS)} khoa", not miss, miss)
check("chuoi vi co dau tieng Viet", "Word giữ bố cục" in i18n.get("vi", "btn_word_flow_tr"))

# build_word_flow: duong loi KHONG lam hong PDF
import tempfile  # noqa: E402

d = tempfile.mkdtemp()
pdf = os.path.join(d, "a-vi.pdf")
open(pdf, "wb").write(b"%PDF-1.4 test")
size0 = os.path.getsize(pdf)
p, note, _ = G.build_word_flow({"status": "ok", "output_path": pdf}, "translation")
check("khong co ban ghi cau truc -> word_flow_err, PDF nguyen", p is None and note == "word_flow_err"
      and os.path.getsize(pdf) == size0, (p, note))
p, note, _ = G.build_word_flow({"status": "ok", "output_path": pdf, "password": "protected",
                                "word_struct_path": pdf}, "bilingual")
check("PDF co mat khau -> word_flow_locked", p is None and note == "word_flow_locked", note)
p, note, _ = G.build_word_flow({"status": "ok", "output_path": pdf}, "off")
check("che do off -> khong lam gi", p is None and note is None)
p, note, _ = G.build_word_flow({"status": "skipped", "output_path": pdf, "word_struct_path": pdf}, "translation")
check("file bi bo qua -> khong lam gi", p is None and note is None)
sj = os.path.join(d, "a-vi.sdstruct.json")
open(sj, "w").write("{}")


def boom(*a, **k):
    raise RuntimeError("x")


p, note, _ = G.build_word_flow({"status": "ok", "output_path": pdf, "word_struct_path": sj}, "translation", _builder=boom)
check("bo dung loi -> word_flow_err, PDF nguyen, ban ghi con (de thu lai)",
      p is None and note == "word_flow_err" and os.path.getsize(pdf) == size0 and os.path.exists(sj))
seen = {}


def ok_builder(sp, pdfp, out, opts):
    seen.update(opts)
    open(out, "wb").write(b"docx")
    return {"ok": True, "path": out}


p, note, _ = G.build_word_flow({"status": "ok", "output_path": pdf, "word_struct_path": sj}, "bilingual", "fr",
                               _builder=ok_builder)
check("song ngu: ten .song-ngu.docx canh PDF, opts bilingual+lang, ban ghi tam bi xoa",
      p and p.endswith("a-vi.song-ngu.docx") and seen.get("bilingual") is True and seen.get("lang") == "fr"
      and not os.path.exists(sj), (p, seen))
open(sj, "w").write("{}")
p2, _n, _ = G.build_word_flow({"status": "ok", "output_path": pdf, "word_struct_path": sj}, "bilingual",
                              _builder=ok_builder)
check("khong ghi de file Word cu (ten moi (2))", p2 and p2 != p and os.path.exists(p), p2)

# song ngu trong word_flow: src_line chi khi khac ban dich
from app import word_flow as W  # noqa: E402

check("src_line: goc khac ban dich -> co", W.src_line([{"src_text": "Serum", "trans_text": "Huyết thanh"}]) == "Serum")
check("src_line: giu nguyen goc -> khong lap", W.src_line([{"src_text": "IgG (γ)", "trans_text": "IgG (γ)"}]) == "")
check("src_line: rong -> rong", W.src_line([{"src_text": "", "trans_text": "x"}]) == "")

# PDF tim duoc chu: lop chu an phai co DAU CACH THAT giua cac tu (truoc day "tếbào", "Ởngười" -> tim "tế bào" = 0)
try:
    import pymupdf as fitz  # noqa: E402
except ImportError:  # pragma: no cover
    import fitz  # noqa: E402
from PIL import Image as _Img  # noqa: E402
from app import searchable_pdf as SP  # noqa: E402

_d = fitz.open()
_pg = _d.new_page(width=595, height=842)
_img = _Img.new("RGB", (1240, 1754), "white")
_line = "Ở người tế bào vị trí đơn vị quốc tế là 10 từ 20 sự sản xuất"
_st = SP.add_text_layer(_pg, _img, [{"text": _line, "bbox": [100, 200, 1140, 250]}], SP._Fonts())
_d2 = fitz.open("pdf", _d.tobytes())
_p2 = _d2[0]
_ws = [w[4] for w in _p2.get_text("words")]
check("lop chu: so tu trich ra = so tu OCR (khong dinh tu)", len(_ws) == len(_line.split()), (len(_ws), _ws))
for _q in ("tế bào", "Ở người", "vị trí", "từ 20", "quốc tế là"):
    check(f"lop chu: tim duoc '{_q}'", len(_p2.search_for(_q)) >= 1, _q)

print(f"\nTONG: {len(P)} pass, {len(F)} fail")
if F:
    print("FAIL:", F)
    sys.exit(1)
