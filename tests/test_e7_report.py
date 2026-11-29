"""OCRV E7 (checklist "Quality report: summary first, details collapsed").

Chay:  xvfb-run -a python tests/test_e7_report.py

  K1 dong DAU hop = ket luan: du / chua du + so doan chua dich + trang (mau rieng)
  K2 dong 2 = so canh bao chinh (dem dung so muc trong "Can ban chu y")
  K3 tieu de hop = dong "=== ... ===" (khong phai dong offline chen truoc), "===" khong lot vao than
  K4 tom tat (do bao phu, trang xong, Can ban chu y) hien truoc; chi tiet GAP LAI, bam mo / gap duoc
  K5 du het -> "Du" mau xanh; chi co doan offline -> "Du nhung N doan offline"
  K6 vi/en/fr: ket luan dung ngon ngu giao dien
"""

import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import _isolate  # noqa: E402

_isolate.utf8_stdio()
os.environ["SACHDICH_DATA_DIR"] = os.path.join(_isolate.ROOT, "SachDichPro")
os.makedirs(os.environ["SACHDICH_DATA_DIR"], exist_ok=True)

import tkinter as tk  # noqa: E402

from app import gui as G  # noqa: E402
from app.i18n import STRINGS  # noqa: E402
from app.quality import REPORT_TEXT  # noqa: E402
from app.warn_i18n import wmsg  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:300]}")


def _clear_log(a):
    """FIXH-P2: xoa o nhat ky de chi xet bao cao vua tao."""
    a.log_text.config(state="normal")
    a.log_text.delete("1.0", "end")
    a.log_text.config(state="disabled")


def pump(a, t=0.3):
    end = time.time() + t
    while time.time() < end:
        a.update()
        time.sleep(0.02)


MISSING = [
    {"page_no": 0, "ocr_conf": 96, "orig": "Heart failure is common.", "trans": "Suy tim.", "warnings": []},
    {"page_no": 1, "ocr_conf": 71, "orig": "Dose 5 mg/kg.", "trans": "Liều 5 mg/kg.", "offline": True,
     "warnings": [wmsg("pt_offline", ref="p2#1")]},
    {"page_no": 2, "ocr_conf": 58, "orig": "Blood pressure 120/80.", "trans": "", "translate_error": True,
     "warnings": [wmsg("pt_offline", ref="p3#2")]},
]
COMPLETE = [{"page_no": i, "ocr_conf": 96, "orig": "Renal function.", "trans": "Chức năng thận.", "warnings": []}
            for i in range(3)]
OFFLINE = [dict(COMPLETE[0]), dict(COMPLETE[1], offline=True, warnings=[wmsg("pt_offline", ref="p2#1")])]

try:
    tk.Tk().destroy()
    has_gui = True
except tk.TclError as e:
    has_gui = False
    check("GUI: co man hinh (xvfb-run)", False, e)

if has_gui:
    for lg in ("vi", "en", "fr"):
        with open(os.path.join(os.environ["SACHDICH_DATA_DIR"], "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"ui_lang": lg}, f)
        a = G.App()
        pump(a)
        S = STRINGS[lg]
        # --- chua du
        a.pages = [dict(p) for p in MISSING]
        a._show_report(silent=False)
        pump(a)
        body = a._report_body.get("1.0", "end")
        lines = body.split("\n")
        want = S["report_verdict_missing"].format(n=1, pages="3")
        check(f"K1 [{lg}] dong dau = chua du + so doan + trang", lines[0] == want, lines[0])
        check(f"K1 [{lg}] ... to mau canh bao (verdict_bad)", "verdict_bad" in a._report_body.tag_names("1.0"))
        attn = REPORT_TEXT[lg]["attention_head"]
        full = a._report_text_full
        sec = full.split(attn, 1)[1].split("\n")
        n_items = 0
        for ln in sec[1:]:
            if ln.startswith("  • "):
                n_items += 1
            elif ln.strip() and not ln.startswith(" "):
                break
        check(f"K2 [{lg}] dong 2 = so canh bao chinh ({n_items})",
              lines[1] == S["report_verdict_warns"].format(w=n_items) and n_items >= 3, lines[1])
        title = [w for w in a._report_dialog.winfo_children() if w.winfo_class() == "TLabel"][0].cget("text")
        check(f"K3 [{lg}] tieu de = '{REPORT_TEXT[lg]['title'] if 'title' in REPORT_TEXT[lg] else '==='}' (khong phai dong offline)",
              not title.startswith("⚑") and "===" not in body and len(title) < 40, title)
        cov = REPORT_TEXT[lg]["coverage"].split("{")[0]
        i_cov, i_att = body.find(cov), body.find(attn)
        check(f"K4 [{lg}] tom tat: do bao phu roi 'Can ban chu y' hien ngay", 0 < i_cov < i_att, (i_cov, i_att))
        summ, det = a._split_report(full)
        d1 = det.split("\n")[1].strip()
        check(f"K4 [{lg}] chi tiet GAP LAI luc mo", d1 and d1 not in body and a._report_toggle_btn is not None)
        a._report_toggle_btn.invoke()
        check(f"K4 [{lg}] bam -> hien chi tiet", d1 in a._report_body.get("1.0", "end"))
        a._report_toggle_btn.invoke()
        check(f"K4 [{lg}] bam lai -> gap", a._report_body.get("1.0", "end") == body)
        a._report_dialog.destroy()
        # --- du het
        a.pages = [dict(p) for p in COMPLETE]
        a._show_report(silent=False)
        pump(a)
        b2 = a._report_body.get("1.0", "end").split("\n")
        check(f"K5 [{lg}] du het -> dong dau 'Du' mau xanh",
              b2[0] == S["report_verdict_ok"].format(p=3) and "verdict_ok" in a._report_body.tag_names("1.0"), b2[0])
        a._report_dialog.destroy()
        a.pages = [dict(p) for p in OFFLINE]
        a._show_report(silent=False)
        pump(a)
        b3 = a._report_body.get("1.0", "end").split("\n")
        check(f"K5 [{lg}] chi doan offline -> 'du nhung 1 doan offline'",
              b3[0] == S["report_verdict_offline"].format(n=1), b3[0])
        if lg != "vi":
            vi = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]")
            check(f"K6 [{lg}] ket luan khong co chu Viet", not vi.search(lines[0] + lines[1] + b2[0] + b3[0]))
        a._report_dialog.destroy()
        # --- FIXH-P (G3g G-6): trang KHONG qua OCR (lop chu / Office) -> khong 100% gia
        TEXT = [{"page_no": i, "ocr_conf": None, "no_ocr": True, "orig": "Renal function.",
                 "trans": "Chức năng thận.", "warnings": []} for i in range(3)]
        a.pages = [dict(p) for p in TEXT]
        a._show_report(silent=False)
        pump(a)
        full7 = a._report_text_full
        _ocr_head = REPORT_TEXT[lg]["ocr"].split("{")[0]
        check(f"K7 [{lg}] file toan trang chu: KHONG dong 'Do tin cay OCR trung binh ... XUAT SAC'",
              _ocr_head not in full7 and not [ln for ln in full7.splitlines() if "OCR" in ln and "100" in ln],
              [ln for ln in full7.splitlines() if "OCR" in ln])
        from app.quality import level_text as _lt

        _l7 = full7.splitlines()
        check(f"K7 [{lg}] file toan trang chu: dong 'khong can OCR (PDF co lop chu)'",
              REPORT_TEXT[lg]["ocr_none"] in _l7, full7[:400])
        # FIXH-P2: dong OCR KHONG mang nhan muc; muc tong o DONG RIENG ngay sau, trong tom tat, 1 lan.
        _ocr_ln = [ln for ln in _l7 if ln.startswith(REPORT_TEXT[lg]["ocr_none"].split(":")[0].split(" :")[0])]
        check(f"K7P2 [{lg}] file toan trang chu: dong OCR khong co nhan muc [..]",
              _ocr_ln and all("[" not in ln and _lt("XUAT SAC", lg) not in ln for ln in _ocr_ln), _ocr_ln)
        _lvl = REPORT_TEXT[lg]["level_line"].format(level=_lt("XUAT SAC", lg))
        check(f"K7P2 [{lg}] file toan trang chu: dong muc tong rieng, ngay sau dong OCR, dung 1 lan",
              _l7.count(_lvl) == 1 and _l7.index(_lvl) == _l7.index(REPORT_TEXT[lg]["ocr_none"]) + 1, _l7[:8])
        check(f"K7P2 [{lg}] file toan trang chu: nhan muc xuat hien dung 1 lan (khong lap)",
              full7.count("[" + _lt("XUAT SAC", lg) + "]") == 1, full7[:400])
        _sum7 = a._report_body.get("1.0", "end")
        check(f"K7P2 [{lg}] hop bao cao: dong muc tong nam trong TOM TAT (truoc chi tiet)",
              _lvl in _sum7.split(REPORT_TEXT[lg]["warn_head"])[0] and REPORT_TEXT[lg]["ocr_none"] in _sum7, _sum7[:400])
        a._refresh_tree()
        _cells = [a.page_tree.item(i, "values")[1] for i in a.page_tree.get_children() if i != "live"]
        check(f"K7 [{lg}] bang trang: o OCR = '{S['conf_no_ocr']}' (khong '100.0%')",
              _cells and all(c == S["conf_no_ocr"] for c in _cells), _cells)
        a._report_dialog.destroy()
        # File tron: 9 trang chu + 1 trang scan 62% -> trung binh CHI tren trang scan = 62
        MIX = [dict(TEXT[0], page_no=i) for i in range(9)] + [
            {"page_no": 9, "ocr_conf": 62.0, "orig": "Renal function.", "trans": "Chức năng thận.", "warnings": []}]
        from app.quality import quality_report as _qr

        r7 = _qr([dict(p) for p in MIX])
        check(f"K7 [{lg}] file tron: trung binh chi tren trang scan (62.0, 1 trang OCR), khong XUAT SAC",
              r7["avg_ocr_conf"] == 62.0 and r7["ocr_pages"] == 1 and r7["level"] != "XUAT SAC", r7)
        _clear_log(a)  # FIXH-P2: chi xet bao cao nay
        a.pages = [dict(p) for p in MIX]
        a._show_report(silent=True)
        check(f"K7 [{lg}] file tron: dong OCR ghi ro chi 1 trang scan",
              REPORT_TEXT[lg]["ocr_mixed"].format(c=62.0, k=1, level=_lt(r7["level"], lg)) in a.log_text.get("1.0", "end"))
        _logm = a.log_text.get("1.0", "end")
        _lv7 = _lt(r7["level"], lg)
        _lp = REPORT_TEXT[lg]["level_line"].split("{")[0]
        check(f"K7P2 [{lg}] file tron: nhan muc CHI di kem dong trung binh trang scan, khong dong muc rieng",
              _lp not in _logm and _logm.count("[" + _lv7 + "]") >= 1
              and all(("[" + _lv7 + "]") not in ln or ln == REPORT_TEXT[lg]["ocr_mixed"].format(c=62.0, k=1, level=_lv7)
                      for ln in _logm.splitlines() if ("[" + _lv7 + "]") in ln), _logm[-600:])
        # Toan trang scan 95% -> dong 'trung binh' + nhan muc, khong dong muc rieng.
        _clear_log(a)
        a.pages = [{"page_no": i, "ocr_conf": 95.0, "orig": "Renal function.", "trans": "Chức năng thận.",
                    "warnings": []} for i in range(2)]
        a._show_report(silent=True)
        _logs = a.log_text.get("1.0", "end")
        _rs = _qr([dict(p) for p in a.pages])
        check(f"K7P2 [{lg}] toan trang scan: dong OCR trung binh kem nhan muc, khong dong muc rieng",
              REPORT_TEXT[lg]["ocr"].format(c=95.0, level=_lt(_rs["level"], lg)) in _logs.splitlines() and _lp not in _logs,
              _logs[-500:])
        # --- FIXH-P (G3g G-3): trang dich offline theo che do (3) -> 'du' xanh, khong hua Google
        PRIV = [dict(COMPLETE[0]), dict(COMPLETE[1], offline=2, offline_only_mode=True,
                                         warnings=[S["warn_mode3_offline_block"].format(n=2)])]
        a.pages = [dict(p) for p in PRIV]
        a._show_report(silent=False)
        pump(a)
        b8 = a._report_body.get("1.0", "end").split("\n")
        full8 = a._report_text_full
        check(f"K8 [{lg}] (3) offline -> dong dau 'Du' xanh (report_verdict_mode3)",
              b8[0] == S["report_verdict_mode3"].format(p=2, n=2) and "verdict_ok" in a._report_body.tag_names("1.0"),
              b8[0])
        check(f"K8 [{lg}] (3) offline: khong dong report_offline_line / 'nen dich lai online'",
              S["report_offline_line"].split("{")[0] not in full8 and REPORT_TEXT[lg]["offline"].split("{")[0] not in full8
              and REPORT_TEXT[lg]["offline_mode3"].format(n=2) in full8, full8[:500])
        a._report_dialog.destroy()
        a.destroy()

# ---------------------------------------------------------------- FIXI-P2 (G3h H-3/H-4/H-5)
# Ham THAT quality_report/format_report voi trang dung DUNG dang gui.py tao ra.
from app.quality import format_report as _fmt  # noqa: E402
from app.quality import level_text as _lvt  # noqa: E402
from app.quality import quality_report as _qr9  # noqa: E402


def _office_page(i, src, ok, failed_n, **k):
    # dung y truong ma gui._process_office_file ghi (trans = CAU TOM TAT, khong phai noi dung)
    d = {"page_no": i, "file": "a.docx", "source": "/x/a.docx", "page_in_file": None,
         "orig": "File Word: a.docx", "trans": "File Word: a.docx\nĐã dịch: 0 · Bỏ qua: 0\nĐã lưu: /x/a-vi.docx",
         "ocr_conf": None, "no_ocr": True, "office": True, "office_src_chars": src, "office_ok_chars": ok,
         "failed_paras": failed_n, "failure_reasons": {"loi_dich": failed_n} if failed_n else {}, "warnings": []}
    d.update(k)
    return d


_IMG_FAIL = {"page_no": 1, "file": "b.png", "source": "/x/b.png", "page_in_file": None, "ocr_conf": 95.0,
             "orig": "Alpha the weather is pleasant.\n\nBravo the weather is pleasant.", "trans": "",
             "translate_error": True, "warnings": []}
_PDF_OK = {"page_no": 2, "ocr_conf": None, "no_ocr": True, "orig": "Renal function is normal today.",
           "trans": "Chức năng thận hôm nay bình thường.", "warnings": []}
r9 = _qr9([_office_page(0, 150, 0, 3), dict(_IMG_FAIL), dict(_PDF_OK)])
check("K9 H-3 dot [DOCX 3 doan loi, PNG loi, PDF ok]: do bao phu < 100%", r9["coverage_pct"] < 100.0, r9)
check("K9 H-3 doan chua dich dem DU: 3 DOCX + 2 anh = 5", r9["untranslated_paragraphs"] == 5, r9)
check("K9 H-3 trang DOCX (1) + anh (2) trong danh sach trang chua xong", r9["failed_pages"] == [1, 2], r9)
check("K9 H-3 muc CAN HIEU CHINH", r9["level"] == "CAN HIEU CHINH", r9["level"])
r9b = _qr9([_office_page(0, 500, 200, 3)])
check("K9 H-3 DOCX 3/5 doan loi: bao phu theo ky tu goc that = 40%", r9b["coverage_pct"] == 40.0, r9b)
r9c = _qr9([_office_page(0, 500, 500, 0), dict(_PDF_OK)])
check("K9 H-3 doi chung DOCX du + PDF du: 100%, 0 doan chua dich, XUAT SAC",
      r9c["coverage_pct"] == 100.0 and r9c["untranslated_paragraphs"] == 0 and r9c["level"] == "XUAT SAC", r9c)
# 1 doan loi tren 1 trieu ky tu -> lam tron 100.0 truoc day: con doan chua dich -> KHONG 100%.
_big = dict(_PDF_OK, orig="x" * 2_000_000, trans="y" * 2_000_000)
r9d = _qr9([_office_page(0, 20, 0, 1), _big])
check("K9 H-3 con 1 doan chua dich -> khong bao gio hien 100%", r9d["coverage_pct"] < 100.0
      and r9d["untranslated_paragraphs"] == 1, (r9d["coverage_pct"], r9d["untranslated_paragraphs"]))
# Trang Office ca file loi (gui: translate_error, trans = cau bao loi) -> khong tinh la da dich.
r9e = _qr9([{"page_no": 0, "orig": "File Word: a.docx", "trans": "Lỗi: không mở được file Word a.docx (hỏng)",
             "ocr_conf": None, "no_ocr": True, "office": True, "translate_error": True, "warnings": []}])
check("K9 H-3 file Office loi ca file: bao phu 0%, 1 trang chua xong", r9e["coverage_pct"] == 0.0
      and r9e["failed_pages"] == [1], r9e)
_NONE_OFFICE = {"vi": "không cần OCR (file Word/Excel/PowerPoint)", "en": "no OCR needed (Word/Excel/PowerPoint file)",
                "fr": "OCR inutile (fichier Word/Excel/PowerPoint)"}
for lg in ("vi", "en", "fr"):
    t_off = _fmt(_qr9([_office_page(0, 100, 100, 0)]), lg)
    check(f"K9 H-4 [{lg}] chi Office: 'khong can OCR (file Word/Excel/PowerPoint)', khong '(PDF co lop chu)'",
          _NONE_OFFICE[lg] in t_off and REPORT_TEXT[lg]["ocr_none"] not in t_off, t_off[:300])
    t_pdf = _fmt(_qr9([dict(_PDF_OK)]), lg)
    check(f"K9 H-4 [{lg}] doi chung PDF chu: van 'PDF co lop chu'", REPORT_TEXT[lg]["ocr_none"] in t_pdf, t_pdf[:300])
    t_mix = _fmt(_qr9([dict(_PDF_OK), _office_page(1, 100, 100, 0)]), lg)
    check(f"K9 H-4 [{lg}] PDF chu + Office: dong noi ca hai", REPORT_TEXT[lg]["ocr_none_mixed"] in t_mix, t_mix[:300])
    # H-5: 1 trang 95% + 1 trang OCR loi (conf 0, ocr_error)
    _p5 = [{"page_no": 0, "ocr_conf": 95.0, "orig": "Renal function.", "trans": "Chức năng thận.", "warnings": []},
           {"page_no": 1, "ocr_conf": 0, "orig": "", "trans": "", "ocr_error": True, "warnings": []}]
    r5 = _qr9([dict(p) for p in _p5])
    t5 = _fmt(r5, lg)
    _main = [ln for ln in t5.splitlines() if REPORT_TEXT[lg]["ocr"].split("{")[0] in ln]
    check(f"K9 H-5 [{lg}] trang OCR loi tinh vao trung binh: 47.5%, khong muc TOT/XUAT SAC",
          r5["avg_ocr_conf"] == 47.5 and r5["level"] == "CAN HIEU CHINH" and r5["ocr_failed_pages"] == [2], r5)
    check(f"K9 H-5 [{lg}] dong OCR CHINH noi 'trang OCR that bai: [2]'",
          len(_main) == 1 and REPORT_TEXT[lg]["ocr_failed"].format(k=1, p=[2]) in _main[0]
          and "[" + _lvt("TOT", lg) + "]" not in t5, _main)
    r5b = _qr9([dict(_p5[0], page_no=0), {"page_no": 1, "ocr_conf": 0.0, "orig": "", "trans": "", "warnings": []}])
    check(f"K9 H-5 [{lg}] trang OCR khong ra chu (conf 0, khong ocr_error) cung tinh + bao",
          r5b["avg_ocr_conf"] == 47.5 and r5b["ocr_failed_pages"] == [2]
          and REPORT_TEXT[lg]["ocr_failed"].format(k=1, p=[2]) in _fmt(r5b, lg), r5b)
    r5c = _qr9([dict(_p5[0], page_no=i) for i in range(2)])
    check(f"K9 H-5 [{lg}] doi chung 2 trang 95%: khong dong 'OCR that bai'",
          REPORT_TEXT[lg]["ocr_failed"].split("}")[1].split("{")[0] not in _fmt(r5c, lg) and r5c["avg_ocr_conf"] == 95.0, r5c)


# ---- K10 FIXJ-P (G3i I-7): trang scan OCR LOI khong tinh "trang xong" / 100%; file loi ca file noi ten
_TXT10 = "The patient presented with fever and cough for three days. " * 12
_VI10 = "Bệnh nhân sốt và ho ba ngày. " * 22


def _pdf10(i, src="/b/sach.pdf"):
    return {"page_no": i, "source": src, "page_in_file": i, "orig": _TXT10, "trans": _VI10, "ocr_conf": None,
            "no_ocr": True, "warnings": []}


def _ocrfail10(i, src="/b/scan.pdf"):
    # gui.py _process_pdf / _process_image: OCR raise -> ocr_error, orig/trans rong
    return {"page_no": i, "source": src, "page_in_file": i, "orig": "", "trans": "", "ocr_conf": 0,
            "ocr_error": True, "warnings": ["E-OCR-01"]}


def _docxfail10(i, name="bao_cao.docx"):
    return {"page_no": i, "file": name, "source": "/b/" + name, "page_in_file": None, "orig": f"File Word: {name}",
            "trans": "Lỗi", "ocr_conf": None, "no_ocr": True, "office": True, "warnings": ["x"], "translate_error": True}


for lg in ("vi", "en", "fr"):
    _T10 = REPORT_TEXT[lg]
    r = _qr9([_pdf10(i) for i in range(20)] + [_ocrfail10(20)])
    t = _fmt(r, lg)
    check(f"K10 I-7 [{lg}] 20 trang chu + 1 trang scan OCR loi: <100%, 20/21 trang xong, trang 21 loi",
          r["coverage_pct"] < 100 and 21 in r["failed_pages"] and r["untranslated_paragraphs"] >= 1
          and _T10["pages_done"].format(d=20, n=21) in t, (r["coverage_pct"], r["failed_pages"]))
    r = _qr9([_ocrfail10(0), _ocrfail10(1)])
    t = _fmt(r, lg)
    check(f"K10 I-7 [{lg}] TAT CA trang OCR loi: 0%, 0/2 (khong '2/2 trang xong'), file noi ten",
          r["coverage_pct"] == 0 and _T10["pages_done"].format(d=0, n=2) in t
          and _T10["pages_done"].format(d=2, n=2) not in t and "scan.pdf" in t, t[:400])
    r = _qr9([_pdf10(i) for i in range(300)] + [_docxfail10(300)])
    t = _fmt(r, lg)
    _top = "\n".join(t.splitlines()[:5])
    check(f"K10 I-7 [{lg}] 300 trang + 1 DOCX loi ca file: <=99.9% va TEN file o dong chinh (5 dong dau)",
          r["coverage_pct"] <= 99.9 and "bao_cao.docx" in _top
          and _T10["failed_files"].format(f="bao_cao.docx") in _top, _top)
    r = _qr9([_pdf10(i) for i in range(3)])
    check(f"K10 I-7 [{lg}] doi chung 3 trang dich du: khong dong 'file loi'",
          not r.get("failed_files") and _T10["failed_files"].split("{")[0] not in _fmt(r, lg))
    r = _qr9([_pdf10(i) for i in range(3)] + [dict(_pdf10(3), translate_error=True, failed_paras=1)])
    check(f"K10 I-7 [{lg}] file chi loi 1 trang (khong phai ca file) -> khong noi 'loi ca file'",
          not r.get("failed_files"), r.get("failed_files"))

for lg in ("vi", "en", "fr"):
    check(f"K6 [{lg}] du 4 chuoi report_verdict_*", all(STRINGS[lg].get(k) for k in (
        "report_verdict_ok", "report_verdict_missing", "report_verdict_offline", "report_verdict_warns")))

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
