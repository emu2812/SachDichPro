"""FIXJ-P (AUDIT_FIXHI M-2 + m-3): Office - o / ghi chu / doan co NHIEU doan con, 1 doan
loi ma translate_text KHONG raise (giu goc doan do) -> phai dem trung thuc.

Translator THAT (translate_text that), translate_office THAT, quality_report THAT,
PendingUpgrades THAT (BASE_DIR cach ly). Chi thay ENGINE dich (translate_paragraph):
doan chua 'REJECT' -> loi nhu cong so lieu chan (E-NUM-01) / Google bi chan.
Cai dat MAC DINH that (online_only, src_lang 'auto').
"""
import copy
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import openpyxl  # noqa: E402
from docx import Document  # noqa: E402
from openpyxl.chart import BarChart, Reference  # noqa: E402
from openpyxl.comments import Comment  # noqa: E402

from app import config, office, quality  # noqa: E402
from app import warn_i18n as W  # noqa: E402
from app.online_policy import PendingUpgrades  # noqa: E402
from app.translator import Translator  # noqa: E402

PASSED = TOTAL = 0
FAILS = []


def check(name, ok, info=""):
    global PASSED, TOTAL
    TOTAL += 1
    if ok:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} :: {str(info)[:300]}")


VI_RAW = __import__("re").compile(r"\b(Khong|dich duoc|giu nguyen|ban goc)\b")


def mk_tr(mode=None):
    s = copy.deepcopy(config.DEFAULT_SETTINGS)
    if mode == "offline_only":
        s["online_only"] = False
        s["offline_only"] = True
        s["translate_mode"] = "offline_only"
    tr = Translator(settings=s)

    def fake_tp(para, src, dst, glossary=None, specialty="general"):
        if "REJECT" in para or "CHARTFAIL" in para or "AXISFAIL" in para:
            raise RuntimeError("E-NUM-01: so lieu lech (gia lap)")
        if mode == "offline_only":
            # FIXM: nhu translate_paragraph THAT o (3): ban offline + dem offline3_count
            tr.last_was_offline = True
            tr.offline3_count = int(getattr(tr, "offline3_count", 0) or 0) + 1
        else:
            tr.last_was_offline = False
        return "VI: " + para

    tr.translate_paragraph = fake_tp
    return tr, s


S0 = copy.deepcopy(config.DEFAULT_SETTINGS)
check("mac dinh that: online_only + src 'auto'", config.translate_mode_of(S0) == "online_only"
      and S0.get("src_lang") == "auto", (config.translate_mode_of(S0), S0.get("src_lang")))
OPTS = {"src_lang": S0.get("src_lang", "auto"), "dst_lang": "vi", "glossary": {}, "specialty": "general"}
D = tempfile.mkdtemp(prefix="fixjp_office_")
TWO = "Dose instructions for adults are listed here.\n\nREJECT this second paragraph 5 mg twice daily."


def page_of(rep):
    """Trang Office nhu gui._process_office_file tao (cac truong quality_report doc)."""
    return {"page_no": 0, "file": rep.get("file"), "orig": "x", "trans": "y", "office": True, "no_ocr": True,
            "ocr_conf": None, "office_src_chars": int(rep.get("src_chars") or 0),
            "office_ok_chars": int(rep.get("ok_chars") or 0),
            "failed_paras": int(rep.get("failed_blocks") or 0),
            "failure_reasons": dict(rep.get("failure_reasons") or {}), "warnings": list(rep["warnings"])}


def common(tag, rep, out_text, want_pending=True, src=None, dst=None):
    print(f"INFO [{tag}]", {k: rep.get(k) for k in ("translated", "failed_blocks", "partial_blocks",
                                                     "src_chars", "ok_chars", "pending_blocks",
                                                     "mode3_offline_file", "warnings")})
    kept = "REJECT this second paragraph" in out_text and "VI: REJECT" not in out_text
    check(f"{tag}: doan 2 that su giu goc (dieu kien ca thu)", kept, out_text)
    check(f"{tag}: failed_blocks > 0", int(rep.get("failed_blocks") or 0) > 0, rep.get("failed_blocks"))
    check(f"{tag}: ok_chars < src_chars", int(rep.get("ok_chars") or 0) < int(rep.get("src_chars") or 0),
          (rep.get("ok_chars"), rep.get("src_chars")))
    check(f"{tag}: doan 1 VAN dich (khong mat phan dich duoc)", "VI: Dose instructions" in out_text, out_text)
    part = [w for w in rep["warnings"] if "một phần" in w]
    check(f"{tag}: canh bao 'dich duoc mot phan' (vi co dau)", bool(part), rep["warnings"])
    for lg in ("vi", "en", "fr"):
        o = [W.for_user(w, lg) for w in part]
        check(f"{tag}: canh bao {lg} co dau / dung ngon ngu", o and not any(VI_RAW.search(x) for x in o)
              and (lg == "vi" or not any("một phần" in x for x in o)), o)
    q = quality.quality_report([page_of(rep)])
    check(f"{tag}: bao phu < 100%", float(q.get("coverage_pct", 100)) < 100.0, q.get("coverage_pct"))
    pend = PendingUpgrades().list(include_offline_only=True)
    mine = [j for j in (pend if isinstance(pend, list) else list(pend.values()))
            if os.path.abspath(str(j.get("dst", ""))) == os.path.abspath(dst)]
    if want_pending:
        check(f"{tag}: N3 ghi viec nang cap Google (pending)", bool(mine) and mine[0].get("pending_blocks", 0) > 0,
              mine)
    else:
        auto = PendingUpgrades().list()
        auto_mine = [j for j in (auto if isinstance(auto, list) else list(auto.values()))
                     if os.path.abspath(str(j.get("dst", ""))) == os.path.abspath(dst)]
        check(f"{tag}: file (3) KHONG co viec tu gui Google", not auto_mine, auto_mine)
        check(f"{tag}: report mode3_offline_file", bool(rep.get("mode3_offline_file")), rep)


# --- X1: o XLSX 2 doan -------------------------------------------------------------
src = os.path.join(D, "cell.xlsx")
dst = os.path.join(D, "cell-vi.xlsx")
wb = openpyxl.Workbook()
ws = wb.active
ws["A1"] = TWO
ws["A2"] = "Plain cell text here for the nurse."
wb.save(src)
tr, _ = mk_tr()
rep = office.translate_office(src, dst, tr, dict(OPTS))
common("X1 o XLSX 2 doan", rep, str(openpyxl.load_workbook(dst).active["A1"].value), src=src, dst=dst)

# --- X2: ghi chu o 2 doan ----------------------------------------------------------
src = os.path.join(D, "note.xlsx")
dst = os.path.join(D, "note-vi.xlsx")
wb = openpyxl.Workbook()
ws = wb.active
ws["A1"] = "Header text for the sheet."
ws["A1"].comment = Comment(TWO, "nurse")
wb.save(src)
tr, _ = mk_tr()
rep = office.translate_office(src, dst, tr, dict(OPTS))
common("X2 ghi chu 2 doan", rep, str(openpyxl.load_workbook(dst).active["A1"].comment.text), src=src, dst=dst)

# --- X3: DOCX doan co 2 xuong dong (<w:br/>) -> '\n\n' --------------------------------
src = os.path.join(D, "brk.docx")
dst = os.path.join(D, "brk-vi.docx")
doc = Document()
p = doc.add_paragraph()
r = p.add_run("Dose instructions for adults are listed here.")
r.add_break()
r.add_break()
p.add_run("REJECT this second paragraph 5 mg twice daily.")
doc.save(src)
tr, _ = mk_tr()
rep = office.translate_office(src, dst, tr, dict(OPTS))
_txt = "\n".join(pp.text for pp in Document(dst).paragraphs)
if "REJECT this second paragraph" in _txt and ("\n\n" in Document(src).paragraphs[0].text):
    common("X3 DOCX 2 <w:br/>", rep, _txt, src=src, dst=dst)
else:
    print("INFO X3: DOCX doan <w:br/> khong tach thanh 2 doan con -> khong ap dung", repr(_txt))

# --- X4: (3) Chi offline: dem trung thuc nhung KHONG ghi viec tu gui Google ---------
src = os.path.join(D, "priv.xlsx")
dst = os.path.join(D, "priv-vi.xlsx")
wb = openpyxl.Workbook()
wb.active["A1"] = TWO
wb.save(src)
tr, _ = mk_tr("offline_only")
rep = office.translate_office(src, dst, tr, dict(OPTS))
common("X4 (3) o 2 doan", rep, str(openpyxl.load_workbook(dst).active["A1"].value), want_pending=False,
       src=src, dst=dst)

# --- X5: doi chung - o 2 doan dich het -> 100%, khong canh bao ---------------------
src = os.path.join(D, "ok.xlsx")
dst = os.path.join(D, "ok-vi.xlsx")
wb = openpyxl.Workbook()
wb.active["A1"] = "Dose instructions for adults.\n\nSecond paragraph is fine too."
wb.save(src)
tr, _ = mk_tr()
rep = office.translate_office(src, dst, tr, dict(OPTS))
check("X5 doi chung: failed_blocks 0, ok==src, khong canh bao",
      rep.get("failed_blocks") == 0 and rep.get("ok_chars") == rep.get("src_chars") and not rep["warnings"], rep)

# --- m3: tieu de bieu do / truc loi -> khong chen 'chart'/'axis' tieng Anh ------------
src = os.path.join(D, "chart.xlsx")
dst = os.path.join(D, "chart-vi.xlsx")
wb = openpyxl.Workbook()
ws = wb.active
for i in range(1, 5):
    ws.append([f"Item {i}", i])
ch = BarChart()
ch.title = "CHARTFAIL title of the chart"
ch.x_axis.title = "AXISFAIL category axis"
ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=4))
ws.add_chart(ch, "D2")
wb.save(src)
tr, _ = mk_tr()
rep = office.translate_office(src, dst, tr, dict(OPTS))
cw = [w for w in rep["warnings"] if "biểu đồ" in w]
print("INFO m3 warnings:", rep["warnings"])
check("m3: co canh bao tieu de bieu do", bool(cw), rep["warnings"])
for lg in ("vi", "en", "fr"):
    o = [W.for_user(w, lg) for w in cw]
    bad = [x for x in o if (lg != "en" and ("chart" in x.lower().split() or " axis" in x.lower()))
           or "chart title chart" in x.lower() or "biểu đồ chart" in x or "biểu đồ axis" in x
           or VI_RAW.search(x)]
    check(f"m3 {lg}: khong lot 'chart'/'axis' tieng Anh, co dau", o and not bad, o)

print(f"PASSED {PASSED}/{TOTAL}")
if FAILS:
    sys.exit(1)
