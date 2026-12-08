"""1.6.8.1 R0 - phan GUI THAT (xvfb): dot dich xong -> anh tu ghi PDF; file Office -> them PDF bang Office.
  G1 _after_job_outputs: anh (png/tif/gif) da dich -> vao danh sach xuat, ten "<ten>-vi.<duoi goc>" (GIF -> .pdf)
  G2 anh loi OCR / chua dich duoc -> KHONG xuat file rong
  G3 xuat TAY ("Xuất PDF giữ bố cục") chap nhan anh
  G4 Office mac dinh "Như gốc" (R0); cai dat cu office_pdf=True -> "Như gốc + PDF" (1.6.8.2)
  G5 khong co Office -> bao 1 dong / dot (2 file -> 1 dong), khong loi dot
  G6 co Office (export_pdf gia) -> goi dung (file dich Office -> <ten>-vi.pdf), ghi log "Đã lưu thêm bản PDF"
  G7 "Như gốc" -> khong goi Office
  G8 Office bao loi -> 1 dong canh bao, khong loi dot
  G9 thong bao cuoi dot: anh DA co PDF -> khong con cau "chưa lưu được"
  G10 Them thu muc nhan ca .tif / .gif
Chay: xvfb-run -a python tests/test_v1681_out.py   (SD_SRC=<cay 1.6.8> -> FAIL)
"""
import json
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  [{info}]"))


from tkinter import messagebox as _mb, filedialog as _fd  # noqa: E402

from app import gui as G  # noqa: E402

_mb.showinfo = _mb.showwarning = _mb.showerror = lambda *a, **k: None
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "first_guide_done": True}, f)
app = G.App()
D = tempfile.mkdtemp(prefix="v1681out_")
from PIL import Image  # noqa: E402

files = {}
for n in ("a.png", "b.tif", "c.gif", "bad.jpg"):
    p = os.path.join(D, n)
    Image.new("RGB", (100, 80), "white").save(p)
    files[n] = p
pdfx = os.path.join(D, "book.pdf")
open(pdfx, "wb").write(b"%PDF-1.4\n")
LOGS = []


def drain():
    while True:
        try:
            k, v = app.job_queue.get_nowait()
        except Exception:  # noqa: BLE001
            return
        if k == "log":
            LOGS.append(str(v))


try:
    app.update()
    app.files = list(files.values())
    app._job_files = list(files.values())
    app.pages = [{"source": files[n], "trans": "Bản dịch", "page_in_file": None} for n in ("a.png", "b.tif", "c.gif")]
    app.pages.append({"source": files["bad.jpg"], "trans": "", "page_in_file": None})
    app.file_statuses = {}
    app._job_ran = True
    app._job_outputs = []
    app._auto_exported = {}
    app._job_ask_dir = None
    CAP = []
    app._run_layout_export = lambda targets, **k: CAP.append(list(targets))
    app.layout_var.set(True)
    app._after_job_outputs()
    srcs = [s for s, _d in (CAP[0] if CAP else [])]
    dsts = [os.path.basename(d) for _s, d in (CAP[0] if CAP else [])]
    check("G1 anh da dich -> xuat PDF giu bo cuc", all(files[n] in srcs for n in ("a.png", "b.tif", "c.gif")), CAP)
    check("G1b R0 (user 11:09): anh -> ANH cung dinh dang (a-vi.png, b-vi.tif); GIF -> du phong c-vi.pdf",
          "a-vi.png" in dsts and "b-vi.tif" in dsts and "c-vi.pdf" in dsts, dsts)
    check("G2 anh chua dich -> khong xuat", files["bad.jpg"] not in srcs, srcs)
    # G3 xuat tay
    CAP.clear()
    app.files = [files["a.png"]]
    DLG = []
    _fd.asksaveasfilename = lambda **k: (DLG.append(k), os.path.join(D, "manual-vi.png"))[1]
    try:
        app._export_layout_pdf() if hasattr(app, "_export_layout_pdf") else None
    except Exception as e:  # noqa: BLE001
        print("  manual err", e)
    if not CAP:
        for nm in dir(app):
            if nm.startswith("_export_layout") or nm in ("export_layout", "_on_export_layout"):
                try:
                    getattr(app, nm)()
                except Exception:  # noqa: BLE001
                    pass
                if CAP:
                    break
    check("G3 xuat tay chap nhan anh", bool(CAP) and CAP[0][0][0] == files["a.png"], CAP)
    check("G3b hop Luu de xuat dung duoi anh (.png), PDF chi la lua chon them", bool(DLG) and DLG[0].get("defaultextension") == ".png"
          and str(DLG[0].get("initialfile", "")).endswith(".png") and CAP and CAP[0][0][1].endswith(".png"), (DLG, CAP))
    # G4 cai dat (1.6.8.2: o tick "lưu thêm 1 bản PDF" thay bang "Xuất ra:" Office = Như gốc / PDF / Như gốc + PDF)
    from app import gui as _G
    check("G4a Office mac dinh 'Như gốc' (R0 user 11:09)", _G.out_format_of({}, "office") == "same",
          _G.out_format_of({}, "office"))
    check("G4b cai dat cu office_pdf=True -> 'Như gốc + PDF'", _G.out_format_of({"office_pdf": True}, "office") == "same_pdf")
    from app import office_pdf as OP

    docs = []
    for n in ("o1-vi.docx", "o2-vi.xlsx"):
        p = os.path.join(D, n)
        open(p, "wb").write(b"PK")
        docs.append(p)
    OP.office_installed = lambda p: False
    _G.set_out_format(app.settings, "same_pdf", "office")  # nguoi dung chon Như gốc + PDF
    app._office_pdf_noticed = False
    LOGS.clear()
    for dp in docs:
        app._office_extra_pdf(dp.replace("-vi", ""), dp)
    drain()
    check("G5 khong co Office -> dung 1 dong bao", sum("chưa cài Microsoft Office" in x for x in LOGS) == 1, LOGS)
    CALL = []

    def _fake_export(src, dst, **k):
        CALL.append((src, dst))
        open(dst, "wb").write(b"%PDF-1.7\n")
        return "ok", dst

    OP.office_installed = lambda p: True
    OP.export_pdf = _fake_export
    _G.set_out_format(app.settings, "same_pdf", "office")  # nguoi dung chon Như gốc + PDF
    LOGS.clear()
    r = app._office_extra_pdf(os.path.join(D, "o1.docx"), docs[0])
    drain()
    check("G6a co Office -> goi xuat PDF tu file dich Office", CALL and CALL[0][0] == docs[0]
          and os.path.basename(CALL[0][1]) == "o1-vi.pdf", CALL)
    check("G6b log 'Đã lưu thêm bản PDF'", any("Đã lưu thêm bản PDF" in x for x in LOGS), LOGS)
    CALL.clear()
    _G.set_out_format(app.settings, "same", "office")
    app._office_extra_pdf(os.path.join(D, "o1.docx"), docs[0])
    check("G7 Cai dat TAT -> khong goi Office", not CALL, CALL)
    _G.set_out_format(app.settings, "same_pdf", "office")
    OP.export_pdf = lambda src, dst, **k: ("failed", "timeout")
    LOGS.clear()
    app._office_extra_pdf(os.path.join(D, "o2.xlsx"), docs[1])
    drain()
    check("G8 Office loi -> 1 dong canh bao, ban dich van con", sum("Không lưu thêm được bản PDF" in x for x in LOGS) == 1
          and os.path.exists(docs[1]), LOGS)
    # G9 thong bao cuoi dot
    out_pdf = os.path.join(D, "a-vi.pdf")
    open(out_pdf, "wb").write(b"%PDF")
    app._output_paths[files["a.png"]] = out_pdf
    app._job_files = [files["a.png"]]
    app.pages = [{"source": files["a.png"], "trans": "Bản dịch", "page_in_file": None}]
    app._attn_batch = (1, 1, 0, 0)
    SENT = []
    app._attn_notify = lambda kind, body, **k: SENT.append(body)
    app._attn_batch_end([out_pdf])
    check("G9 anh da co PDF -> thong bao khong noi 'chưa lưu được'", SENT and "chưa lưu được" not in SENT[0]
          and "không tự lưu" not in SENT[0], SENT)
    check("G10 Them thu muc nhan .tif/.gif", ".tif" in G.FOLDER_EXTS and ".gif" in G.FOLDER_EXTS, G.FOLDER_EXTS)
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
ok = sum(1 for _, v in R if v)
print(f"\n{ok}/{len(R)} PASS")
sys.exit(0 if ok == len(R) else 1)
