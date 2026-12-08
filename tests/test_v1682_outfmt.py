"""1.6.8.2 "Xuất ra:" THIET KE CUOI (user 2026-12-07 22:03-22:13). GUI THAT (xvfb), _after_job_outputs /
_run_layout_export / translate_pdf_layout / word_flow / _finish_auto_export / _reconcile_outputs / Lich su THAT;
chi thay MANG (_google_translate tra 'GG: ' + doan, DEM so lan goi) + Office COM (export_pdf gia - PC kiem Office that).
  O1 khoa theo loai (out_format_pdf/_image/_office) + doi cai dat cu + tick song ngu
  O2 combo theo loai file trong danh sach (PDF 3 / anh 3 / 1 anh / Office 3 / tron 5 + dong xam)
  O3 chon -> luu ngay tung loai; Cai dat co 3 combo cung khoa (dong bo)
  O4 KHONG khoa khi dang dich (user 22:05)
  O5 PDF -> chi PDF; O6 PDF + Word -> ca 2 + Lich su; O7 Word -> chi docx, cache sach
  O8 Word + "Kèm bản song ngữ" -> docx + song-ngu.docx (khong PDF); O9 Word loi -> PDF du phong + 1 dong
  O10 PDF + song ngu -> PDF + PDF song ngu
  O12 anh "PDF gop" -> 1 PDF, thu tu ten tu nhien (IMG_1, IMG_9, IMG_10), 1 muc luc / anh, khong giao anh
  O13 doi lua chon SAU khi xong (PDF -> PDF + Word) -> lam them docx, 0 lan goi Google moi
  O14 bo bot dinh dang -> khong xoa file da giao
  O15 Office: chi PDF -> giao PDF, file Office dich o cache; doi "Như gốc" sau -> lay lai file Office (khong dich)
Chay: OMP_THREAD_LIMIT=1 xvfb-run -a python tests/test_v1682_outfmt.py ; SD_SRC=<cay 1.6.8.1> -> FAIL."""
import glob
import json
import os
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import gui as G  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import history as H  # noqa: E402
from app import translator as T  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


SEP = GB.GoogleBatcher.BATCH_SEPARATOR


def _trip(*a, **k):
    raise ConnectionError("TRIPWIRE mang")


NCALL = [0]


def _gg(text, *a, **k):
    NCALL[0] += 1
    return SEP.join("GG: " + s for s in text.split(SEP))


P = [patch.object(T, "_google_translate", side_effect=_gg),
     patch.object(T.Translator, "_use_browser", lambda self: False),
     patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
     patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
     patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
     patch.object(G.messagebox, "showerror", lambda *a, **k: None),
     patch.object(G, "open_path", lambda p: True),
     patch.object(socket.socket, "connect", _trip), patch.object(socket, "create_connection", _trip)]
for p in P:
    p.start()
for nm in ("_open_report_dialog", "_open_layout_done_dialog", "_attn_notify", "_after_done_check"):
    if hasattr(G.App, nm):
        patch.object(G.App, nm, lambda *a, **k: None).start()

ROOT = tempfile.mkdtemp(prefix="sd-v1682-")


def mk_pdf(d):
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "sach.pdf")
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((72, 100), "The immune system protects the body against bacteria.", fontsize=11)
    pg.insert_text((72, 130), "Antibodies bind to antigens on the surface of microbes.", fontsize=11)
    doc.save(src)
    doc.close()
    return src


with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi",
               "open_after": "none", "first_guide_done": True}, f)

with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "src_lang": "en", "dst_lang": "vi",
               "open_after": "none", "first_guide_done": True}, f)

# ---- O1 helpers (khong can GUI)
_has = all(hasattr(G, n) for n in ("out_format_of", "set_out_format", "wanted_formats", "bilingual_on", "file_kind"))
check("O1a co ham Xuat ra theo loai", _has)
if _has:
    check("O1b mac dinh: PDF / anh nhu goc / Office nhu goc", [G.out_format_of({}, k) for k in ("pdf", "image", "office")]
          == ["pdf", "same", "same"])
    check("O1c doi tu khoa cu word_flow_export", [G.out_format_of({"word_flow_export": v}) for v in
                                                 ("off", "translation", "bilingual", True)] == ["pdf", "pdf_word", "pdf_word", "pdf_word"]
          and G.bilingual_on({"word_flow_export": "bilingual"}) and not G.bilingual_on({"word_flow_export": "translation"}))
    check("O1d office_pdf=True (1.6.8.1) -> Office 'Như gốc + PDF'", G.out_format_of({"office_pdf": True}, "office") == "same_pdf")
    _s = {}
    G.set_out_format(_s, "word", kind="pdf")
    G.set_out_format(_s, "pdf", kind="image")
    G.set_out_format(_s, "same_pdf", kind="office")
    check("O1e ghi rieng tung loai (+ khoa cu khop)", _s.get("out_format_pdf") == "word" and _s.get("out_format_image") == "pdf"
          and _s.get("out_format_office") == "same_pdf" and _s.get("word_flow_export") == "translation"
          and _s.get("office_pdf") is True, _s)
    _s["bilingual"] = True
    check("O1f wanted_formats", G.wanted_formats(_s, "pdf") == {"word", "word_bi"}
          and G.wanted_formats(_s, "image") == {"pdf"} and G.wanted_formats(_s, "office") == {"same", "pdf"},
          (G.wanted_formats(_s, "pdf"), G.wanted_formats(_s, "image")))
    check("O1g word_flow_mode cu giu nghia", [G.word_flow_mode({"word_flow_export": v}) for v in
                                             ("off", "translation", "bilingual", True, "x")]
          == ["off", "translation", "bilingual", "translation", "off"])
    check("O1h thu tu ten tu nhien", sorted(["IMG_10.png", "IMG_9.png", "img_1.png"], key=G.natural_key)
          == ["img_1.png", "IMG_9.png", "IMG_10.png"])

H.clear()
app = G.App()


def wait_export(limit=180):
    t0 = time.time()
    while time.time() - t0 < limit:
        app.update()
        lt = getattr(app, "_layout_thread", None)
        busy = getattr(app, "_reconcile_busy", False)
        if lt is None and not busy and time.time() - t0 > 1.0:
            break
        time.sleep(0.05)
    for _ in range(40):
        app.update()
        time.sleep(0.03)


def set_fmt(kind, v, bi=False):
    if _has:
        G.set_out_format(app.settings, v, kind=kind)
    else:
        app.settings["word_flow_export"] = {"pdf": "off", "pdf_word": "translation", "word": "translation"}.get(v, "off")
    app.bilingual_var.set(bool(bi))
    app.settings["bilingual"] = bool(bi)


def start_job(srcs, pages=True):
    app.layout_var.set(True)
    app.files = list(srcs)
    app._job_files = list(srcs)
    app.pages = [{"source": s_, "page_no": i, "page_in_file": 1, "orig": "x", "trans": "GG: x"}
                 for i, s_ in enumerate(srcs)] if pages else []
    app.file_statuses = {}
    app._job_ran = True
    app._job_ask_dir = None
    app._attn_batch = (1, 1, 0, 0)
    app._precheck_save(resume=False) if hasattr(app, "_precheck_save") else None
    H.clear()


def run_flow(tag, fmt, bilingual=False, builder_boom=False):
    d = os.path.join(ROOT, tag)
    src = mk_pdf(d)
    set_fmt("pdf", fmt, bilingual)
    start_job([src])
    print("  want", sorted(G.wanted_formats(app.settings, "pdf")) if _has else "-", app.bilingual_var.get(), flush=True)
    LOG = []
    _orig_log = app.log
    app.log = lambda m, *a, **k: (LOG.append(str(m)), _orig_log(m, *a, **k))[1]
    from app import word_flow as WF

    ctx = patch.object(WF, "build_docx", side_effect=RuntimeError("boom")) if builder_boom else None
    if ctx:
        ctx.start()
    try:
        app._after_job_outputs()
        wait_export()
        # harness (2026-12-08): _after_job_outputs co the HOAN 500 ms khi luot xuat khac (lam them) dang chay;
        # wait_export co the thoat giua 2 luot khi may cham -> cho den khi lan goi hoan thuc su chay (_job_ran=False).
        for _ in range(20):
            if not getattr(app, "_job_ran", False):
                break
            wait_export()
    finally:
        if ctx:
            ctx.stop()
        app.log = _orig_log
    files = sorted(os.path.basename(x) for x in os.listdir(d))
    outs = [os.path.basename(x) for x in (app._job_outputs or [])]
    hist = [(os.path.basename(i["src"]), os.path.basename(i["dst"])) for i in H.load()]
    print(f"  [{tag}] files={files} outs={outs} hist={hist}", flush=True)
    if os.environ.get("OF_DBG") and not outs:
        print("  DBG", tag, "rr", getattr(app, "_reconcile_run", None), "aep", getattr(app, "_auto_export_pending", None),
              "jr", getattr(app, "_job_ran", None), "lt", getattr(app, "_layout_thread", None), "LOG", LOG[-8:], flush=True)
    return src, files, outs, hist, LOG


def lst(d):
    return sorted(os.path.basename(x) for x in os.listdir(d))


try:
    app.update()
    oc = getattr(app, "outfmt_combo", None)
    rf = getattr(app, "_range_frame", None)
    check("O2a 'Xuất ra:' cung khung voi 'Trang:'", oc is not None and rf is not None and str(oc.winfo_parent()) == str(rf))
    from PIL import Image, ImageDraw

    dimg = os.path.join(ROOT, "imgs")
    os.makedirs(dimg, exist_ok=True)
    ims = []
    for nm in ("IMG_10.png", "IMG_9.png", "IMG_1.png"):
        im = Image.new("RGB", (600, 300), "white")
        ImageDraw.Draw(im).text((20, 120), "Cells " + nm, fill="black")
        pth = os.path.join(dimg, nm)
        im.save(pth)
        ims.append(pth)
    dx = os.path.join(ROOT, "off", "bang.xlsx")
    os.makedirs(os.path.dirname(dx), exist_ok=True)
    import openpyxl

    _wb = openpyxl.Workbook()
    _wb.active["A1"] = "Antibodies bind antigens"
    _wb.save(dx)
    pdf0 = mk_pdf(os.path.join(ROOT, "o2"))

    def vals_for(files):
        app.files = list(files)
        app._refresh_file_list()
        app._refresh_outfmt_state()
        app.update()
        return list(oc.cget("values")), oc.get(), app.outfmt_line.winfo_manager(), app.outfmt_line.cget("text")

    if oc is not None:
        v, cur, ln, _t = vals_for([pdf0])
        check("O2b chi sach PDF -> 3 lua chon", v == ["PDF giữ bố cục", "Word giữ bố cục", "PDF + Word"] and cur == "PDF giữ bố cục"
              and not ln, (v, cur, ln))
        v, cur, ln, _t = vals_for(ims)
        check("O2c nhieu anh -> Ảnh (như gốc) / PDF gộp 1 file / Ảnh + PDF gộp", v == ["Ảnh (như gốc)", "PDF gộp 1 file", "Ảnh + PDF gộp"]
              and cur == "Ảnh (như gốc)", (v, cur))
        v, cur, ln, _t = vals_for(ims[:1])
        check("O2d 1 anh -> 'PDF tìm kiếm được' (khong noi gop)", v == ["Ảnh (như gốc)", "PDF tìm kiếm được", "Ảnh + PDF"], v)
        v, cur, ln, _t = vals_for([dx])
        check("O2e Office -> Như gốc / PDF tìm kiếm được / Như gốc + PDF", v == ["Như gốc", "PDF tìm kiếm được", "Như gốc + PDF"], v)
        v, cur, ln, txt = vals_for([pdf0] + ims + [dx])
        check("O2f tron -> bo chung + Word (rieng sach PDF) + dong xam tung loai",
              v[:5] == ["Như gốc", "PDF", "Như gốc + PDF", "Word (riêng sách PDF)", "PDF + Word (riêng sách PDF)"]
              and ln and "Sách PDF → PDF giữ bố cục" in txt and "Ảnh → như gốc" in txt and "Excel → như gốc" in txt, (v, txt))
        oc.set("PDF + Word (riêng sách PDF)")
        app._on_outfmt_pick()
        app.update()
        saved = json.load(open(C.SETTINGS_PATH, encoding="utf-8"))
        check("O3a chon (tron) -> luu ngay, chi doi loai PDF", saved.get("out_format_pdf") == "pdf_word"
              and saved.get("out_format_image") == "same" and saved.get("out_format_office") == "same", saved)
        _t = app.outfmt_line.cget("text")
        check("O3b dong xam cap nhat", "Sách PDF → PDF + Word" in _t, _t)
        v, cur, ln, _t = vals_for(ims)
        oc.set("PDF gộp 1 file")
        app._on_outfmt_pick()
        v, cur, ln, _t = vals_for([pdf0])
        check("O3c nho RIENG tung loai (anh 'PDF', PDF van 'PDF + Word')", cur == "PDF + Word"
              and G.out_format_of(app.settings, "image") == "pdf", (cur, G.out_format_of(app.settings, "image")))
        try:
            app.nb.select(app.tab_settings)
            app.update()
        except Exception:  # noqa: BLE001
            pass
        sc = getattr(app, "_set_outfmt_combos", None) or {}
        check("O3d Cai dat co 3 combo cung khoa, dang hien dung gia tri", sorted(sc) == ["image", "office", "pdf"]
              and sc["pdf"].get() == "PDF + Word" and sc["image"].get() == "PDF gộp 1 file", {k: c.get() for k, c in sc.items()})
        # ---- O4 khong khoa khi dang dich
        _ev = threading.Event()
        th = threading.Thread(target=_ev.wait, daemon=True)
        th.start()
        _jt = app.job_thread
        app.job_thread = th
        app._user_pause.clear()
        app._refresh_outfmt_state()
        s_run = str(oc.cget("state"))
        _ev.set()
        th.join()
        app.job_thread = _jt
        app._refresh_outfmt_state()
        check("O4 dang dich -> van chon duoc", s_run == "readonly", s_run)
    else:
        check("O2-O4 (khong co combo)", False)

    # ---- O5..O10 sach PDF xuat THAT
    src, files, outs, hist, _l = run_flow("o5", "pdf")
    check("O5 PDF -> chi PDF", files == ["sach-vi.pdf", "sach.pdf"] and outs == ["sach-vi.pdf"]
          and hist == [("sach.pdf", "sach-vi.pdf")], (files, outs, hist))
    src, files, outs, hist, _l = run_flow("o6", "pdf_word")
    check("O6 PDF + Word -> ca 2 + Lich su", files == ["sach-vi.docx", "sach-vi.pdf", "sach.pdf"] and
          sorted(hist) == [("sach.pdf", "sach-vi.docx"), ("sach.pdf", "sach-vi.pdf")], (files, hist))
    src, files, outs, hist, _l = run_flow("o7", "word")
    _wo = glob.glob(os.path.join(C.BASE_DIR, "cache", "word_only", "*", "*"))
    check("O7a Word -> chi docx, Lich su = docx", files == ["sach-vi.docx", "sach.pdf"] and outs == ["sach-vi.docx"]
          and hist == [("sach.pdf", "sach-vi.docx")], (files, outs, hist))
    check("O7b PDF nguon o cache da don", _wo == [], _wo)
    try:
        from docx import Document

        txt = " ".join(p.text for p in Document(os.path.join(ROOT, "o7", "sach-vi.docx")).paragraphs)
    except Exception as e:  # noqa: BLE001
        txt = f"ERR {e}"
    check("O7c docx co ban dich", "GG:" in txt and "bacteria" in txt, txt[:300])
    src, files, outs, hist, _l = run_flow("o8", "word", bilingual=True)
    check("O8 Word + Kèm song ngữ -> docx + song-ngu.docx, khong PDF", files == ["sach-vi.docx", "sach-vi.song-ngu.docx", "sach.pdf"]
          and sorted(outs) == ["sach-vi.docx", "sach-vi.song-ngu.docx"], (files, outs))
    src, files, outs, hist, LOG = run_flow("o9", "word", builder_boom=True)
    check("O9 Word LOI -> PDF du phong + 1 dong ly do", files == ["sach-vi.pdf", "sach.pdf"] and outs == ["sach-vi.pdf"]
          and any("Không tạo được file Word" in x and "PDF thay thế" in x for x in LOG), (files, outs, LOG[-4:]))
    src, files, outs, hist, _l = run_flow("o10", "pdf", bilingual=True)
    _dual = [f for f in files if f.endswith(".pdf") and f not in ("sach.pdf", "sach-vi.pdf")]
    check("O10 PDF + song ngu -> PDF + PDF song ngu", "sach-vi.pdf" in files and len(_dual) == 1 and len(outs) == 2, (files, outs))

    # ---- O11 (loi that PC reg 2026-12-08): layout_done cua luot "lam them" con trong hang doi khi dot moi xuat ->
    # dot moi phai CHO (khong dat _auto_export_pending de bi nuot) - file dot moi vao Lich su.
    if _has:
        app._reconcile_run = True
        app._job_ran = True
        app._auto_export_pending = None
        app._after_job_outputs()
        check("O11 luot lam them chua chot -> dot moi cho, khong de danh sach xuat bi nuot",
              app._job_ran is True and app._auto_export_pending is None, (app._job_ran, app._auto_export_pending))
        app._reconcile_run = False
        app._job_ran = False
        for _ in range(30):
            app.update(); time.sleep(0.03)
        wait_export()

    # ---- O13/O14 doi SAU khi xong
    src, files, outs, hist, _l = run_flow("o13", "pdf")
    n0 = NCALL[0]
    set_fmt("pdf", "pdf_word")
    app._reconcile_outputs()
    wait_export()
    f13 = lst(os.path.join(ROOT, "o13"))
    check("O13a doi PDF -> PDF + Word sau khi xong -> lam them docx", f13 == ["sach-vi.docx", "sach-vi.pdf", "sach.pdf"], f13)
    check("O13b 0 lan goi Google moi (dung ban dich da luu)", NCALL[0] == n0, (n0, NCALL[0]))
    check("O13c file lam them vao Lich su", ("sach.pdf", "sach-vi.docx") in
          [(os.path.basename(i["src"]), os.path.basename(i["dst"])) for i in H.load()])
    set_fmt("pdf", "pdf")
    app._reconcile_outputs()
    wait_export()
    check("O14 bo Word khoi lua chon -> docx da giao KHONG bi xoa", lst(os.path.join(ROOT, "o13")) == f13)

    # ---- O12 anh -> 1 PDF gop (dich that qua duong anh; OCR offline tesseract)
    set_fmt("image", "pdf")
    app.settings["ocr_reader"] = app.settings.get("ocr_reader")
    start_job(ims)
    app._after_job_outputs()
    wait_export(400)
    fi = lst(dimg)
    merged = [f for f in fi if f.endswith(".pdf")]
    check("O12a anh 'PDF gộp' -> dung 1 PDF, khong giao anh dich", len(merged) == 1 and
          not [f for f in fi if "-vi" in f and f.endswith(".png")], fi)
    if merged:
        with fitz.open(os.path.join(dimg, merged[0])) as dd:
            toc = [t[1] for t in dd.get_toc()]
            npg = dd.page_count
        check("O12b 3 trang, muc luc theo thu tu ten tu nhien", npg == 3 and toc == ["IMG_1.png", "IMG_9.png", "IMG_10.png"],
              (npg, toc))
        check("O12d ten PDF gop = <ten thu muc>-vi.pdf", merged[0] == "imgs-vi.pdf", merged)
    _ic = glob.glob(os.path.join(C.BASE_DIR, "cache", "img_pdf", "*", "*"))
    check("O12c PDF tung anh o cache da don", _ic == [], _ic)

    # ---- O16 "Thêm thư mục" co thu muc con -> 1 PDF gop / thu muc nguon, ten theo thu muc, khong ghi de
    sub_ims = []
    for sd_ in ("chuong1", "chuong2"):
        os.makedirs(os.path.join(dimg, "tm", sd_), exist_ok=True)
        for nm in ("p2.png", "p1.png"):
            im = Image.new("RGB", (500, 200), "white")
            ImageDraw.Draw(im).text((20, 80), "Cells " + sd_ + nm, fill="black")
            pth = os.path.join(dimg, "tm", sd_, nm)
            im.save(pth)
            sub_ims.append(pth)
    open(os.path.join(dimg, "tm", "chuong1", "chuong1-vi.pdf"), "wb").write(b"%PDF-1.4 cu cua user")
    start_job(sub_ims)
    app._after_job_outputs()
    wait_export(400)
    f1, f2 = lst(os.path.join(dimg, "tm", "chuong1")), lst(os.path.join(dimg, "tm", "chuong2"))
    check("O16a moi thu muc con 1 PDF gop rieng, ten theo thu muc, khong ghi de file co san",
          [f for f in f1 if f.endswith(".pdf")] == ["chuong1-vi (2).pdf", "chuong1-vi.pdf"]
          and [f for f in f2 if f.endswith(".pdf")] == ["chuong2-vi.pdf"]
          and open(os.path.join(dimg, "tm", "chuong1", "chuong1-vi.pdf"), "rb").read() == b"%PDF-1.4 cu cua user",
          (f1, f2))
    if "chuong2-vi.pdf" in f2:
        with fitz.open(os.path.join(dimg, "tm", "chuong2", "chuong2-vi.pdf")) as dd:
            check("O16b PDF gop thu muc 2 trang, thu tu p1, p2", [t[1] for t in dd.get_toc()] == ["p1.png", "p2.png"],
                  dd.get_toc())

    # ---- O15 Office (Office COM gia: PC kiem Office that)
    from app import office_pdf as OP

    def _fake_export(src_, dst_, *a, **k):
        d_ = fitz.open()
        d_.new_page().insert_text((72, 72), "PDF of " + os.path.basename(src_))
        d_.save(dst_)
        d_.close()
        return "ok", dst_

    with patch.object(OP, "office_installed", lambda p: True), patch.object(OP, "export_pdf", _fake_export):
        set_fmt("office", "pdf")
        start_job([dx], pages=False)
        offd = os.path.dirname(dx)
        app._job_outputs = []
        tr = os.path.join(offd, "bang-vi.xlsx")
        import shutil as _sh

        _sh.copyfile(dx, tr)  # = ket qua translate_office (da kiem o bo test Office rieng)
        app._job_outputs.append(tr)
        app._office_extra_pdf(dx, tr)
        f15 = lst(offd)
        check("O15a Office 'PDF tìm kiếm được' -> giao PDF, file Office dich KHONG o cho luu", f15 == ["bang-vi.pdf", "bang.xlsx"]
              and [os.path.basename(x) for x in app._job_outputs] == ["bang-vi.pdf"], (f15, app._job_outputs))
        set_fmt("office", "same_pdf")
        app._reconcile_outputs()
        wait_export()
        f15b = lst(offd)
        check("O15b doi 'Như gốc + PDF' sau -> lay lai file Office tu cache (khong dich lai)",
              f15b == ["bang-vi.pdf", "bang-vi.xlsx", "bang.xlsx"], f15b)
finally:
    try:
        app.destroy()
    except Exception:  # noqa: BLE001
        pass
bad = [n for n, ok in R if not ok]
print(f"\n{len(R) - len(bad)} pass, {len(bad)} fail")
sys.exit(1 if bad else 0)
