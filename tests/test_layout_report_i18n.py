"""B5 / MAJOR-5: bao cao xuat PDF (pdf_translate.format_layout_report) theo ngon
ngu giao dien vi/en/fr - phan dau ("Số trang", "Trạng thái"...), ma ly do,
loai trang giu nguyen, trang scan, kiem chung, song ngu. Kiem ca DUONG GUI
(App._user_report_text: dich dong "  - ..." + bo ma loi/ma doan).
Chay: python tests/test_layout_report_i18n.py
"""

import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import _isolate  # noqa: E402  cach ly du lieu/mang + UTF-8 + _no_browser

_isolate.utf8_stdio()
sys.path.insert(0, ROOT)

from app import i18n  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app.warn_i18n import TEMPLATES  # noqa: E402

# Chu CHI tieng Viet co (bo a^ e^ o^ vi tieng Phap cung dung: "être", "côté").
VI_ONLY = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.IGNORECASE)
TONE_NAMES = "hỏi/sắc/ngã"  # ten dau thanh tieng Viet trong canh bao OCR (co y)
passed, failed = [], []


def check(name, cond, info=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name + ("" if cond else f"  {str(info)[:400]}"))


SRC = open(os.path.join(ROOT, "app", "pdf_translate.py"), encoding="utf-8").read()
LAYOUT_SRC = open(os.path.join(ROOT, "app", "layout.py"), encoding="utf-8").read()
REASONS = sorted(set(re.findall(r'failure_reasons"\]\["([a-z_]+)"\]', SRC))
                 | set(re.findall(r'_note_skip\("([a-z_]+)"\)', SRC)))
STATUSES = sorted(set(re.findall(r'report\["status"\] = "([a-z_]+)"', SRC)) | {"ok", "skipped"})
KINDS = sorted(set(re.findall(r'return "([a-z_]+)"', LAYOUT_SRC[LAYOUT_SRC.index("def classify_preserved_page"):][:2500])))

check(f"moi ma ly do trong pdf_translate co nhan 3 ngon ngu ({len(REASONS)} ma: {','.join(REASONS)})",
      len(REASONS) >= 9 and all(f"lrep_r_{r}" in i18n.STRINGS[lg] for r in REASONS for lg in ("vi", "en", "fr")),
      [r for r in REASONS if f"lrep_r_{r}" not in i18n.STRINGS["en"]])
check("tim thay trang thai trong nguon (>= ok, skipped, loi_kiem_chung)", "loi_kiem_chung" in STATUSES, STATUSES)
check(f"moi trang thai bao cao co nhan ({','.join(STATUSES)})",
      all(f"lrep_st_{s}" in i18n.STRINGS[lg] for s in STATUSES for lg in ("vi", "en", "fr")))
check(f"moi loai trang giu nguyen co nhan ({','.join(KINDS)})",
      len(KINDS) == 4 and all(f"lrep_k_{k}" in i18n.STRINGS[lg] for k in KINDS for lg in ("vi", "en", "fr")))

# Canh bao THAT cua app: moi mau warn_i18n co ban vi, dien tham so "1".
warns = []
for key, tr in TEMPLATES.items():
    try:
        warns.append(tr["vi"].format(**{f: "1" for f in re.findall(r"\{(\w+)", tr["vi"])}))
    except (KeyError, IndexError, ValueError):
        pass
    if len(warns) >= 20:
        break


def full_report(status):
    return {
        "src": "/home/user/Sách/a b.pdf", "pages": 7, "status": status,
        "translated_blocks": 120, "skipped_blocks": 9, "offline_blocks": 3, "review_blocks": 2,
        "num_fallback_blocks": 1, "num_kept_blocks": 1,
        "failure_reasons": {r: i + 1 for i, r in enumerate(REASONS)},
        "preserved_pages": [(i + 2, k) for i, k in enumerate(KINDS)],
        "scan_pages": [{"page": 5, "blocks": 30, "low_conf": 4}],
        "audit": {"errors": [{"code": "E-LOST-BLOCK", "page": 1, "detail": "doan goc bien mat"},
                             {"code": "E-LOST-BLOCK", "detail": "x"}], "warnings": [1]},
        "bilingual": {"path": "/out/a_song_ngu.pdf", "style": "side-by-side", "links_total": 4, "links_kept": 4,
                      "skipped": True},
        "warnings": warns,
    }


try:
    from app import gui

    def user_text(txt, lg):
        return gui.App._user_report_text(types.SimpleNamespace(_lang=lg), txt)
except Exception as e:  # noqa: BLE001
    check("import gui de dung _user_report_text", False, e)

    def user_text(txt, lg):
        return txt

raw_codes = re.compile(r"\b(" + "|".join(REASONS + ["loi_kiem_chung", "toc"]) + r")\b")
for st in STATUSES:
    rep = full_report(st)
    vi = PT.format_layout_report(rep)
    check(f"[{st}] mac dinh (khong truyen lang) = vi", vi == PT.format_layout_report(rep, "vi"))
    check(f"[{st}] lang la ('de') -> vi, khong vo", PT.format_layout_report(rep, "de") == vi)
    for lg in ("en", "fr"):
        t = user_text(PT.format_layout_report(rep, lg), lg)
        bad = [ln for ln in t.splitlines() if VI_ONLY.search(ln.replace(TONE_NAMES, "")) and "/out/" not in ln]
        check(f"[{st}] {lg}: KHONG con chu tieng Viet trong bao cao nguoi dung thay", not bad, bad[:3])
        check(f"[{st}] {lg}: khong ma ly do/trang thai tho, khong ma loi E-", not raw_codes.search(t)
              and "E-LOST" not in t, raw_codes.findall(t)[:5])
    tv = user_text(vi, "vi")
    check(f"[{st}] vi nguoi dung: khong ma ly do tho / ma loi", not raw_codes.search(tv) and "E-LOST" not in tv,
          raw_codes.findall(tv)[:5])

rep = full_report("ok")
vi = PT.format_layout_report(rep)
en = PT.format_layout_report(rep, "en")
fr = PT.format_layout_report(rep, "fr")
check("vi giu nguyen cac cau cu (test cu dua vao): 'Số trang: 7', 'nên dịch lại online', '⚑ Đoạn cần kiểm tra', "
      "'Đoạn giữ nguyên bản gốc vì số', 'bị loại vì số không khớp bản gốc, đã dịch offline', 'trang 1:'",
      all(x in vi for x in ("File: a b.pdf", "Số trang: 7", "Trạng thái: hoàn tất", "nên dịch lại online",
                            "⚑ Đoạn cần kiểm tra", "Đoạn giữ nguyên bản gốc vì số",
                            "bị loại vì số không khớp bản gốc, đã dịch offline", "[E-LOST-BLOCK] trang 1: doan goc",
                            "/out/a_song_ngu.pdf")), vi)
check("en: nhan tieng Anh", all(x in en for x in ("File: a b.pdf", "Pages: 7", "Status: done", "Paragraphs translated: 120",
                                                 "Scanned pages: 5 (30 lines, 4 low-confidence)", "Pages kept whole:",
                                                 "table of contents", "Post-export check: 2 errors, 1 warnings",
                                                 "unknown page", "Bilingual copy (side-by-side): /out/a_song_ngu.pdf",
                                                 "links kept 4/4", "(already existed)")), en)
check("fr: nhan tieng Phap", all(x in fr for x in ("Fichier : a b.pdf", "Pages : 7", "État : terminé",
                                                  "Paragraphes traduits : 120", "Pages numérisées :",
                                                  "table des matières", "Version bilingue")), fr)
check("khong lo duong dan nguon (chi ten file) o ca 3 ngon ngu",
      all("/home/user" not in x for x in (vi, en, fr)))
check("so dong giong nhau 3 ngon ngu (khong mat dong nao)",
      len(vi.splitlines()) == len(en.splitlines()) == len(fr.splitlines()), (len(vi.splitlines()), len(en.splitlines())))
r2 = dict(rep, warnings=[], bilingual={"error": "disk full"}, audit=None, failure_reasons={"ma_moi_la": 2})
t = PT.format_layout_report(r2, "en")
check("khong canh bao / song ngu loi / ma ly do LA (giu ma, khong vo)",
      "No warnings - layout preserved." in t and "Bilingual copy: error (disk full)" in t and "ma_moi_la: 2" in t, t)
check("gui truyen ngon ngu giao dien vao format_layout_report",
      'format_layout_report(rep, getattr(self, "_lang", "vi"))' in open(os.path.join(ROOT, "app", "gui.py"),
                                                                   encoding="utf-8").read())

AUD_SRC = open(os.path.join(ROOT, "app", "output_audit.py"), encoding="utf-8").read()
ACODES = sorted(set(re.findall(r'"code": "(E-[A-Z-]+)"', AUD_SRC)))
check(f"moi ma loi kiem chung (output_audit, {len(ACODES)} ma) co cau en/fr",
      len(ACODES) >= 9 and all("lrep_ac_" + c.replace("-", "_") in i18n.STRINGS[lg] for c in ACODES
                               for lg in ("vi", "en", "fr")), ACODES)
ra = dict(rep, audit={"errors": [{"code": c, "page": 3, "detail": "doan goc bien mat khoi file dich: 'Bệnh nhân...'"}
                                 for c in ACODES], "warnings": []})
for lg in ("en", "fr"):
    t = user_text(PT.format_layout_report(ra, lg), lg)
    check(f"{lg}: chi tiet kiem chung theo ngon ngu, KHONG chu Viet khong dau / trich doan sach / ma E-",
          "doan goc" not in t and "Bệnh nhân" not in t and not re.search(r"\[E-[A-Z]", t)
          and t.count("page 3") >= len(ACODES), [ln for ln in t.splitlines() if "page 3" in ln][:3])
tv = PT.format_layout_report(ra, "vi")
check("vi (bao cao ky thuat): giu chi tiet goc + ma (B-01)", "E-LOST-BLOCK" in tv and "trang 3: doan goc bien mat" in tv)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
