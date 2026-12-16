"""LANE B dem 14/12/2026 - ra soat sau anh em cua cac lop loi AUDIT 1.6.8.4
tren PC, Google gia dem lan goi, khong mang that, khong dong app da cai.

- NB-1: xoa thuat ngu phai xoa ca tu dien rieng cuon (khong "song lai");
  thuat ngu them khi dang mo 1 cuon khong ro sang cuon khac; cac file
  chuong cung cuon dung chung tu dien rieng.
- NB-2: nut "Xuat file da dich" dung duoc cho Office/anh/danh sach tron,
  khong chi PDF; xuat cache-only 0 lan goi, khong ghi de.
- NB-3: Lens doc lai vung sot ghi so luong goi + cho gian dan khi bi chan.
- NB-4: ngan sach khoi luong dung duoc GIUA file Office lon (khong chi
  ranh gioi trang PDF / sau ca file).
- NB-5: o nhap ngan sach go sai khong im lang giu so cu.
- Sach: song ngu / xuat lai / Office chay lai 0 lan goi Google cho doan
  da dich; header/footer Office dich + giu; so/lieu/don vi nguyen;
  khong ghi de file -vi co san; danh sach chuong/cho vang dung;
  cai dat nhip cham + ngan sach ben qua dong/mo; dem ngay ben.
"""
import collections
import hashlib
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402
import _no_browser  # noqa: E402,F401

TMPHOME = _isolate.ROOT
os.environ["SACHDICH_DATA_DIR"] = os.path.join(TMPHOME, "SachDichPro")
os.makedirs(os.path.join(TMPHOME, "SachDichPro"), exist_ok=True)
_base = os.environ.get("TMPDIR") or None
with open(os.path.join(TMPHOME, "SachDichPro", "settings.json"), "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "auto",
               "dst_lang": "vi", "translate_mode": "online_only",
               "specialty": "medical", "medical_glossary": True}, _f)

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}", flush=True)


import tkinter as tk  # noqa: E402
from unittest import mock  # noqa: E402

import fitz  # noqa: E402

from app import gui as _gui  # noqa: E402

CALLS = collections.Counter()


def fake_raw(text, src, dst):
    CALLS["n"] += 1
    CALLS["chars"] += len(text or "")
    try:  # duong Google that ghi so luong goi o _google_translate_once
        from app import volume_budget as _vb_fake

        _vb_fake.record_request(len(text or ""), kind="google")
    except Exception:  # noqa: BLE001
        pass
    time.sleep(0.01)
    # Gia dich that hon: chu Anh -> chu Viet (giu so + placeholder bao ve),
    # khong thi cong chat luong loai ban "[vi] + nguyen van Anh" -> giu goc
    # + vang (doc mat trang dau phat hien). Lo tach bang "\n\n".
    import re as _re

    _vi_words = ("hệ miễn dịch kháng thể nhiễm trùng bệnh nhân điều trị "
                 "phản ứng cơ thể chống lại vi khuẩn").split()
    _n = [0]

    def _word(_m):
        _n[0] += 1
        return _vi_words[_n[0] % len(_vi_words)]

    def _part(p):
        toks = _re.split(r"(__S\w\d+__)", p)
        return "[vi] " + "".join(
            t if _re.fullmatch(r"__S\w\d+__", t or "")
            else _re.sub(r"[A-Za-z]+", _word, t) for t in toks)

    return "\n\n".join(_part(p) for p in str(text).split("\n\n"))


def _blocks_text(path, pg):
    doc = fitz.open(path)
    try:
        return "\n\n".join(b[4].strip() for b in doc[pg].get_text("blocks") if b[4].strip())
    finally:
        doc.close()


_gui.pdf_page_text = _blocks_text


def pump(app, cond, timeout=180.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def make_pdf(path, pages, tag, toc=None):
    d = fitz.open()
    for pg in range(pages):
        p = d.new_page()
        y = 80
        for k in range(4):
            p.insert_textbox(fitz.Rect(60, y, 540, y + 44),
                             f"{tag} page {pg + 1} paragraph {k + 1}: the immune "
                             f"system responds to infection with antibodies. "
                             f"Dose 2.5 mg twice daily, value 0.62 units.",
                             fontsize=10)
            y += 60
    if toc:
        d.set_toc(toc)
    d.save(path)
    d.close()


def make_docx(path, paras=6, tag="Doc"):
    from docx import Document
    d = Document()
    d.sections[0].header.paragraphs[0].text = f"{tag} running header immunology"
    d.sections[0].footer.paragraphs[0].text = f"{tag} running footer page"
    for i in range(paras):
        d.add_paragraph(f"{tag} paragraph {i + 1}: antibodies bind antigens "
                        f"and the dose is 2.5 mg twice daily for patients.")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text = "Cell alpha infection"
    t.cell(0, 1).text = "Cell beta 10 mg"
    t.cell(1, 0).text = "Cell gamma immune"
    t.cell(1, 1).text = "Cell delta dose"
    d.save(path)


def make_xlsx(path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SheetOne"
    ws["A1"] = "Antibody concentration in serum samples"
    ws["A2"] = "Dose 2.5 mg twice daily"
    ws["B1"] = "Immune response to infection"
    ws.oddHeader.center.text = "Excel header immunology"
    ws.oddFooter.center.text = "Excel footer page"
    wb.save(path)


def make_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2))
    tb.text_frame.text = "Slide title immune system infection antibodies dose 2.5 mg"
    prs.save(path)


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


try:
    _probe = tk.Tk()
    _probe.destroy()
    _has_gui = True
except tk.TclError as e:
    _has_gui = False
    check("co man hinh", False, str(e))

if _has_gui:
    WORK = tempfile.mkdtemp(prefix="sd-nightb_", dir=_base)
    mock.patch.object(_gui.App, "_open_report_dialog", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showinfo", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "showerror", lambda *a, **k: None).start()
    mock.patch.object(_gui.messagebox, "askyesno", lambda *a, **k: True).start()
    with mock.patch.object(_gui, "open_verification_in_browser", return_value=True):
        a = _gui.App()
    a.layout_var.set(True)
    a.update()
    a.translator.translate_raw = fake_raw
    # gia ca duong dong lo (prefetch goi thang _google_translate)
    from app import translator as _tr_mod
    _tr_mod._google_translate = fake_raw
    _tr_mod._google_translate_once = fake_raw

    # ---------- NB-1 tu dien rieng cuon ----------
    book = os.path.join(WORK, "Roitt chuong 1.pdf")
    make_pdf(book, 2, "Roitt")
    a.files = [book]
    a.settings["glossary"] = {}
    a.settings["book_glossaries"] = {}
    with mock.patch("tkinter.simpledialog.askstring",
                    side_effect=["antigen", "khang nguyen rieng"]):
        a._gloss_add()
    opts = a._current_options()
    check("NB-1 them thuat ngu khi mo cuon: ap dung cho cuon do",
          (opts.get("glossary") or {}).get("antigen") == "khang nguyen rieng",
          str(opts.get("glossary")))
    check("NB-1 thuat ngu rieng cuon khong ro vao tu dien chung",
          "antigen" not in (a.settings.get("glossary") or {}),
          str(a.settings.get("glossary")))
    a.files = [os.path.join(WORK, "Roitt chuong 2.pdf")]
    opts2 = a._current_options()
    check("NB-1 file chuong khac cung cuon dung chung tu dien rieng",
          (opts2.get("glossary") or {}).get("antigen") == "khang nguyen rieng",
          str(opts2.get("glossary")))
    a.files = [os.path.join(WORK, "Chapel.pdf")]
    opts3 = a._current_options()
    check("NB-1 cuon khac khong bi ap thuat ngu rieng",
          "antigen" not in (opts3.get("glossary") or {}), str(opts3.get("glossary")))
    # xoa: chon dong trong bang roi xoa -> khong song lai o dot sau
    a.files = [book]
    a._refresh_gloss()
    rows = a.gloss_tree.get_children()
    check("NB-1 bang thuat ngu hien ca muc rieng cuon dang mo", len(rows) >= 1,
          f"rows={len(rows)}")
    if rows:
        a.gloss_tree.selection_set(rows[0])
        a._gloss_delete()
    opts4 = a._current_options()
    check("NB-1 xoa thuat ngu xong khong song lai",
          "antigen" not in (opts4.get("glossary") or {}), str(opts4.get("glossary")))

    # ---------- danh sach chuong / cho vang ----------
    toc_pdf = os.path.join(WORK, "tocbook.pdf")
    make_pdf(toc_pdf, 6, "Toc", toc=[[1, "Chapter One", 1], [1, "Chapter Two", 4]])
    ch = a._chapter_list(toc_pdf)
    check("E1 danh sach chuong dung khoang trang",
          ch == [("Chapter One", 1, 3), ("Chapter Two", 4, 6)], str(ch))
    a.pages = [{"source": toc_pdf, "page_in_file": 1, "needs_review": 2},
               {"source": toc_pdf, "page_in_file": 4, "needs_review": 0},
               {"source": toc_pdf, "page_in_file": 5, "needs_review": 3}]
    a._show_yellow_list()
    a.update()
    wins = [w for w in a.winfo_children() if isinstance(w, tk.Toplevel)]
    check("E5 danh sach cho vang mo duoc", bool(wins), f"wins={len(wins)}")
    for w in wins:
        w.destroy()
    a.pages = []

    # ---------- NB-3 Lens reread ghi so ----------
    from app import ocr_lens as _ol
    from app import volume_budget as _vb
    _vb._path_override = os.path.join(WORK, "vol.jsonl")
    _ol._STATE["paused_until"] = 0.0
    _ol._STATE["last"] = 0.0
    from PIL import Image
    img = Image.new("RGB", (400, 200), "white")
    _no_lens = os.environ.pop("SACHDICH_TEST_NO_LENS", None)
    try:
        with mock.patch.object(_ol, "fetch", return_value={"lines": []}):
            _ol.reread_region(img, (10, 10, 100, 40), "en",
                              {"ocr_reader": "lens_only", "ocr_lens": True,
                               "translate_mode": "online_only"})
    finally:
        if _no_lens is not None:
            os.environ["SACHDICH_TEST_NO_LENS"] = _no_lens
    check("NB-3 Lens doc lai vung sot ghi so luong goi",
          _vb.today_totals()["lens"] >= 1, str(_vb.today_totals()))
    _vb._path_override = None

    # ---------- NB-6 cache_only chi cua luong xuat ----------
    import threading as _th6
    _seg6 = "Unique segment for cache only thread isolation check in immunology."
    _res6 = {}

    def _other_thread():
        _res6["out"] = a.translator.translate_paragraph(
            _seg6, "auto", "vi", {}, "medical")

    n1 = CALLS["n"]
    with a.translator.cache_only():
        _t6 = _th6.Thread(target=_other_thread)
        _t6.start()
        _t6.join(60)
    check("NB-6 cache_only khong lam luong khac giu goc im lang",
          str(_res6.get("out", "")).startswith("[vi]") and CALLS["n"] > n1,
          f"out={_res6.get('out')!r} calls {n1}->{CALLS['n']}")

    # ---------- luong tron PDF + Office, song ngu, ghi de, so lieu ----------
    pdf = os.path.join(WORK, "mixbook.pdf")
    make_pdf(pdf, 4, "Mix")
    docx = os.path.join(WORK, "mixdoc.docx")
    make_docx(docx)
    xlsx = os.path.join(WORK, "mixsheet.xlsx")
    make_xlsx(xlsx)
    pptx = os.path.join(WORK, "mixslide.pptx")
    make_pptx(pptx)
    # file -vi co san phai giu nguyen tung byte
    pre = os.path.join(WORK, "mixbook-vi.pdf")
    with open(pre, "wb") as fh:
        fh.write(b"PRE-EXISTING USER FILE - DO NOT OVERWRITE")
    pre_sha = sha(pre)
    a.files = []
    a.add_paths([pdf, docx, xlsx, pptx])
    a._refresh_start_button()
    a.bilingual_var.set(True)
    n0 = CALLS["n"]
    a._start_job()
    finished = pump(a, lambda: not (a.job_thread and a.job_thread.is_alive())
                    and not (getattr(a, "_layout_thread", None)
                             and a._layout_thread.is_alive()), 300)
    a.update()
    outs = sorted(os.listdir(WORK))
    check("luong tron xong", finished, str(outs))
    check("khong ghi de file -vi co san", sha(pre) == pre_sha)
    check("co ban song ngu PDF", any("dual" in f for f in outs), str(outs))
    check("co ban dich docx/xlsx/pptx",
          any(f.startswith("mixdoc-vi") for f in outs)
          and any(f.startswith("mixsheet-vi") for f in outs)
          and any(f.startswith("mixslide-vi") for f in outs), str(outs))
    calls_mix = CALLS["n"] - n0
    print(f"INFO calls_mixed_job={calls_mix} outs={outs}", flush=True)
    _shots = (os.environ.get("SD_NIGHTB_SHOTS") or "").strip() or None
    if _shots:
        os.makedirs(_shots, exist_ok=True)
        for _f in outs:
            if _f.startswith("mixbook-vi (2)") and _f.endswith(".pdf") and "dual" not in _f:
                _d = fitz.open(os.path.join(WORK, _f))
                _d[0].get_pixmap(dpi=110).save(os.path.join(_shots, "mix_p1.png"))
                _d.close()
    # header/footer + so lieu trong docx dich
    from docx import Document
    dvi = [f for f in outs if f.startswith("mixdoc-vi") and f.endswith(".docx")]
    if dvi:
        dd = Document(os.path.join(WORK, dvi[0]))
        hdr = dd.sections[0].header.paragraphs[0].text
        ftr = dd.sections[0].footer.paragraphs[0].text
        body = "\n".join(p.text for p in dd.paragraphs)
        check("header/footer Word dich + giu cho",
              "[vi]" in hdr and "[vi]" in ftr, f"hdr={hdr!r} ftr={ftr!r}")
        check("so/lieu/don vi nguyen trong Word", "2.5 mg" in body, body[:200])
    # NB-2: da xong het (tron) -> nut xuat bat, xuat 0 lan goi, co ca Office
    pump(a, lambda: str(a.btn_export_now.cget("state")) == "normal", 15)
    check("NB-2 xong dot tron: nut Xuat file da dich bat",
          str(a.btn_export_now.cget("state")) == "normal")
    before = set(os.listdir(WORK))
    n1 = CALLS["n"]
    a.btn_export_now.invoke()
    pump(a, lambda: not getattr(a, "_partial_exporting", False)
         and len(set(os.listdir(WORK)) - before) >= 1, 240)
    newf = sorted(set(os.listdir(WORK)) - before)
    check("NB-2 xuat sau khi xong: 0 lan goi Google", CALLS["n"] == n1,
          f"{n1}->{CALLS['n']}")
    check("NB-2 xuat tron co ca file Office da dich",
          any(f.endswith(".docx") for f in newf), str(newf))
    print(f"INFO export_now_new={newf}", flush=True)
    a.bilingual_var.set(False)

    # ---------- NB-2 Office-only: nut bat sau khi dich xong ----------
    docx2 = os.path.join(WORK, "onlydoc.docx")
    make_docx(docx2, tag="Only")
    a.files = []
    a.add_paths([docx2])
    a._refresh_start_button()
    a._start_job()
    pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()), 180)
    a.update()
    pump(a, lambda: str(a.btn_export_now.cget("state")) == "normal", 15)
    check("NB-2 dot chi Office xong: nut Xuat bat",
          str(a.btn_export_now.cget("state")) == "normal",
          str(a.btn_export_now.cget("state")))
    before = set(os.listdir(WORK))
    n1 = CALLS["n"]
    a.btn_export_now.invoke()
    pump(a, lambda: not getattr(a, "_partial_exporting", False)
         and len(set(os.listdir(WORK)) - before) >= 1, 180)
    newf = sorted(set(os.listdir(WORK)) - before)
    check("NB-2 Office-only xuat ra file, 0 lan goi",
          bool(newf) and CALLS["n"] == n1, f"new={newf} calls {n1}->{CALLS['n']}")

    # ---------- Office chay lai cung file: cache 0 lan goi ----------
    n1 = CALLS["n"]
    a.files = []
    a.add_paths([docx2])
    a._start_job()
    pump(a, lambda: not (a.job_thread and a.job_thread.is_alive()), 180)
    check("Office dich lai cung noi dung: 0 lan goi Google (cache khop khoa)",
          CALLS["n"] == n1, f"{n1}->{CALLS['n']}")

    # ---------- NB-4 ngan sach dung giua file Office lon ----------
    big = os.path.join(WORK, "bigdoc.docx")
    make_docx(big, paras=120, tag="Big")
    a.settings["volume_budget_enabled"] = True
    a.settings["volume_budget_session_chars"] = 5000
    a.settings["volume_budget_day_chars"] = 20000000
    a.files = []
    a.add_paths([big])
    a._refresh_start_button()
    a._start_job()
    paused = pump(a, lambda: a._user_pause.is_set()
                  and bool(getattr(a, "_budget_notice", None)), 120)
    check("NB-4 ngan sach dung giua file Office lon (bao ro ly do)", paused,
          f"pause={a._user_pause.is_set()} notice={getattr(a, '_budget_notice', None)}")
    if paused:
        # moi lan Tiep tuc cap them 1 phien -> bam lai khi dung tiep
        _end = time.time() + 240
        while time.time() < _end and a.job_thread and a.job_thread.is_alive():
            if a._user_pause.is_set():
                a._resume_job()
            a.update()
            time.sleep(0.05)
        done_big = not (a.job_thread and a.job_thread.is_alive())
        check("NB-4 bam Tiep tuc dich het file Office lon", done_big,
              str(sorted(f for f in os.listdir(WORK) if f.startswith("bigdoc"))))
    a.settings["volume_budget_session_chars"] = 100000

    check("NB-7 ham _export_now khong bi thuoc tinh dict de len sau khi ghi file",
          callable(getattr(a, "_export_now", None)))

    # ---------- xuat khi TAM DUNG (ke ca Google chan = tam dung) ----------
    ppdf = os.path.join(WORK, "pausebook.pdf")
    make_pdf(ppdf, 6, "Pause")
    a.files = []
    a.add_paths([ppdf])
    a._refresh_start_button()
    a._start_job()
    pump(a, lambda: len(a._partial_done_pages(ppdf)) >= 2, 180)
    a._pause_job()
    pump(a, lambda: getattr(a, "_pause_idle_seen", False), 60)
    before = set(os.listdir(WORK))
    n1 = CALLS["n"]
    a.btn_export_now.invoke()
    got = pump(a, lambda: not getattr(a, "_partial_exporting", False)
               and len(set(os.listdir(WORK)) - before) >= 1, 240)
    check("xuat khi tam dung: co file, 0 lan goi trong luc xuat",
          got and CALLS["n"] == n1,
          f"new={sorted(set(os.listdir(WORK)) - before)} calls {n1}->{CALLS['n']}")
    a._resume_job()
    pump(a, lambda: not (a.job_thread and a.job_thread.is_alive())
         and not (getattr(a, "_layout_thread", None)
                  and a._layout_thread.is_alive()), 300)

    # ---------- xuat khi DANG GHI FILE (luong ghi gia dang song) ----------
    import threading as _th
    a.files = [ppdf]
    a.pages = [{"source": ppdf, "page_in_file": i} for i in range(6)]
    _cancel = _th.Event()
    a._layout_cancel = _cancel
    _dummy = _th.Thread(target=lambda: time.sleep(1.0), daemon=True)
    a._layout_thread = _dummy
    _dummy.start()
    before = set(os.listdir(WORK))
    ok_press = a._export_now()
    check("xuat khi dang ghi: huy ghi do", bool(ok_press) and _cancel.is_set())
    got = pump(a, lambda: not getattr(a, "_partial_exporting", False)
               and len(set(os.listdir(WORK)) - before) >= 1, 240)
    check("xuat khi dang ghi: xong co file phan da dich", got,
          str(sorted(set(os.listdir(WORK)) - before)))
    a._layout_thread = None
    a.pages = []

    # ---------- anh da giao: nut bat + chep ban da dich ----------
    from PIL import Image as _Img
    imgp = os.path.join(WORK, "scan1.png")
    _Img.new("RGB", (300, 200), "white").save(imgp)
    imgd = os.path.join(WORK, "scan1-vi.png")
    _Img.new("RGB", (300, 200), "yellow").save(imgd)
    a.files = [imgp]
    a._made = {imgp: {"kind": "image", "have": {"img"}, "tried": set(),
                      "files": {"img": imgd}}}
    check("NB-2 anh da dich xong: nut Xuat bat duoc",
          a._export_now_available())
    before = set(os.listdir(WORK))
    n1 = CALLS["n"]
    a._export_now()
    got = pump(a, lambda: not getattr(a, "_partial_exporting", False)
               and len(set(os.listdir(WORK)) - before) >= 1, 120)
    check("NB-2 anh: xuat ban da dich, 0 lan goi",
          got and CALLS["n"] == n1,
          f"new={sorted(set(os.listdir(WORK)) - before)} calls {n1}->{CALLS['n']}")
    a._made = {}

    # ---------- NB-5 o ngan sach go sai ----------
    try:
        a.budget_session_entry.delete(0, "end")
        a.budget_session_entry.insert(0, "abc")
        a._save_settings()
        a.update()
        shown = a.budget_session_entry.get()
        check("NB-5 o ngan sach go sai: o hien so that dang dung (khong noi doi)",
              shown.strip().isdigit(), f"shown={shown!r}")
    except Exception as e:  # noqa: BLE001
        check("NB-5 o ngan sach go sai", False, f"{type(e).__name__}: {e}")

    # ---------- cai dat ben qua dong/mo + dem ngay ----------
    a.settings["slow_pace_long_book"] = True
    from app import config as _cfg
    _cfg.save_settings(a.settings)
    s2 = _cfg.load_settings()
    check("nhip cham + ngan sach ben trong settings",
          s2.get("slow_pace_long_book") is True
          and int(s2.get("volume_budget_session_chars") or 0) == 100000,
          f"slow={s2.get('slow_pace_long_book')} sess={s2.get('volume_budget_session_chars')}")
    from app import daily_stats as _ds
    _ds.add(pages=3, paras=10)
    d = _ds.load()
    check("dem ngay ben (doc lai tu o)", d["pages"] >= 3 and d["paras"] >= 10, str(d))

    # ---------- NB-9 Dung han o pha ghi khong hoi (treo apply_ui) ----------
    # Dich xong, trang thai pha "export" (AUD-3) + hen tu dich tiep:
    # bam Dung phai huy hen ngay, KHONG mo hop hoi "dot tam dung"
    # (truoc sua: _stop_job hoi that -> test treo vo han o hop thoai).
    a.job_thread = None
    a._job_files = [book]
    a._resume_state = {"phase": "export", "files": [book]}
    a._schedule_auto_resume("job", 1)
    _asks = []
    with mock.patch.object(_gui.messagebox, "askyesno",
                           side_effect=lambda *x, **k: _asks.append(1) or True):
        _stopped = a._stop_job()
    check("NB-9 Dung o pha ghi: khong hoi, huy hen tu dich tiep",
          _stopped is True and not _asks
          and getattr(a, "_auto_resume_after_id", None) is None,
          f"stopped={_stopped} asks={len(_asks)}")
    # Dot TAM DUNG that (phase khong phai export) van hoi 1 lan;
    # tra loi Khong -> khong dung, trang thai giu nguyen.
    a._resume_state = {"files": [book]}
    a.job_stop.clear()
    with mock.patch.object(_gui.messagebox, "askyesno", return_value=False) as _ask2:
        _stopped2 = a._stop_job()
    check("NB-9 Dung dot tam dung that: van hoi, Khong = giu trang thai",
          _stopped2 is False and _ask2.call_count == 1
          and a._resume_state == {"files": [book]},
          f"stopped={_stopped2} asks={_ask2.call_count}")
    a._resume_state = None
    a.job_stop.clear()
    a.destroy()

print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", " | ".join(failed))
sys.exit(1 if failed else 0)
