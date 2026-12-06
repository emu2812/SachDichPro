"""1.6.8 lean 4: bảng thuật ngữ <-> Excel + danh sách tên KHÔNG BAO GIỜ dịch.
Hàm THẬT: glossary_xlsx.export_xlsx/import_xlsx/merged_glossary, Translator.translate_paragraph (chỉ thay đường
mạng Google bằng hàm giả ghi lại chữ gửi đi), GUI thật _current_options/_gloss_import_xlsx/_gloss_export_xlsx.
Chạy: xvfb-run -a python tests/test_lean4_glossary_xlsx.py ; SD_SRC=<1.6.7> ... phải FAIL."""
import json
import os
import re
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from unittest.mock import patch  # noqa: E402

import requests  # noqa: E402

from app import config as C  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


TMP = tempfile.mkdtemp(prefix="l4_")
try:
    from app import glossary_xlsx as GX
except ImportError as e:
    GX = None
    check("L4-0 co module glossary_xlsx", False, e)

if GX:
    p = os.path.join(TMP, "g.xlsx")
    n, m = GX.export_xlsx(p, {"heart failure": "suy tim", "antigen": "kháng nguyên"}, ["Ceftriaxone", "Rituximab"])
    check("L4-1 xuat: 2 thuat ngu + 2 ten", (n, m) == (2, 2), (n, m))
    g, nv, st = GX.import_xlsx(p)
    check("L4-2 nhap lai = dung bang cu (khu hang tieu de)",
          g == {"heart failure": "suy tim", "antigen": "kháng nguyên"} and nv == ["Ceftriaxone", "Rituximab"], (g, nv))
    before = open(p, "rb").read()
    # file nguoi dung tu lam: 1 trang tinh ten la, hang thieu ban dich, trung, o so, khoang trang thua
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for row in (["Term", "Translation"], ["  Heart   failure ", "suy tim mạn"], ["sepsis", None], [None, None],
                ["sepsis", "nhiễm khuẩn huyết"], ["CD4", 4], ["sepsis", "nhiễm trùng huyết"]):
        ws.append(row)
    q = os.path.join(TMP, "user.xlsx")
    wb.save(q)
    g2, nv2, st2 = GX.import_xlsx(q, {"heart failure": "suy tim"}, ["Ceftriaxone"])
    check("L4-3 file 1 trang tinh khong ten quen -> coi la thuat ngu; gop khoang trang", g2.get("heart failure") == "suy tim mạn", g2)
    check("L4-4 trung thuat ngu -> hang sau thang", g2.get("sepsis") == "nhiễm trùng huyết", g2)
    check("L4-5 dem: them 2 (sepsis, cd4), doi 2 (heart failure, sepsis lan 2), bo qua 1 hang thieu ban dich",
          (st2["added"], st2["changed"], st2["skipped"]) == (2, 2, 1), st2)
    check("L4-6 o so 4 -> '4' (khong '4.0')", g2.get("cd4") == "4", g2)
    check("L4-7 danh sach khong dich cu giu nguyen", nv2 == ["Ceftriaxone"], nv2)
    check("L4-8 file nguon khong bi sua", open(p, "rb").read() == before)
    bad = os.path.join(TMP, "bad.xlsx")
    open(bad, "wb").write(b"not a zip")
    try:
        GX.import_xlsx(bad)
        raised = False
    except Exception:  # noqa: BLE001
        raised = True
    check("L4-9 file hong -> bao loi (khong tra bang rong gia)", raised)
    mg = GX.merged_glossary({"ceftriaxone": "ceftriaxon (tự đặt)"}, ["Ceftriaxone", "Rituximab", " "])
    check("L4-10 ghep: ten -> chinh no; bang nguoi dung thang khi trung; bo ten rong",
          mg == {"ceftriaxone": "ceftriaxon (tự đặt)", "rituximab": "Rituximab"}, mg)

# ---- dich that (Translator), Google gia
from app import translator as T  # noqa: E402


def _settings():
    s = dict(C.DEFAULT_SETTINGS)
    s.update({"translate_delay": 0, "medical_glossary": False, "specialty": "general"})
    C.apply_translate_mode(s, "online_ask_offline")
    return s


def run(para, responder, glossary):
    sent = []

    def fake(text, src, d):
        sent.append(text)
        return responder(text, len(sent))

    tr = T.Translator(settings=_settings(), tm=T.TranslationMemory(db_path=os.path.join(tempfile.mkdtemp(), "tm.db")))
    with patch.object(T, "_google_translate", fake), patch.object(T.Translator, "_use_browser", lambda self: False), \
            patch.object(T.Translator, "_argos_available", staticmethod(lambda: False)), \
            patch.object(T.time, "sleep", lambda s: None), \
            patch.object(requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("no net"))):
        out = tr.translate_paragraph(para, "en", "vi", glossary=glossary, specialty="general")
    return out, sent


def resp(t, n):
    keys = re.findall(r"__S[A-Z]\d+__", t)
    if keys:
        return f"Dùng {keys[0]} 1 g mỗi ngày."
    return "Dùng Xeftriaxon 1 g mỗi ngày."  # Google "dich" ten thuoc


never = ["Ceftriaxone"]
gl = GX.merged_glossary({}, never) if GX else {}
out, sent = run("Give Ceftriaxone 1 g daily.", resp, gl)
check("L4-11 ten thuoc bi Google doi -> khoi phuc dung 'Ceftriaxone'", "Ceftriaxone" in out and "Xeftriaxon" not in out,
      (out, sent))
check("L4-12 lan 1 gui ban goc THUAN (khong chen gi)", sent and sent[0] == "Give Ceftriaxone 1 g daily.", sent)
out2, sent2 = run("Give Ceftriaxone 1 g daily.", lambda t, n: "Dùng Ceftriaxone 1 g mỗi ngày.", gl)
check("L4-13 Google da giu ten -> 1 request, giu nguyen", out2 == "Dùng Ceftriaxone 1 g mỗi ngày." and len(sent2) == 1,
      (out2, sent2))
out3, sent3 = run("Give Ceftriaxone 1 g daily.", resp, {})
check("L4-14 doi chung: khong co danh sach -> giong 1.6.7 (ten bi doi)", "Xeftriaxon" in out3, out3)

# ---- GUI
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402
from app import i18n as I  # noqa: E402

for _nm in ("showinfo", "showwarning", "showerror"):
    setattr(G.messagebox, _nm, lambda *a, **k: None)
    setattr(_mb, _nm, lambda *a, **k: None)
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only", "glossary": {"sepsis": "nhiễm khuẩn huyết"},
               "never_translate": ["Rituximab"]}, f)
a = G.App()
try:
    a.update()
    o = a._current_options()
    check("G1 _current_options: ten khong dich ghep vao bang dich", o["glossary"].get("rituximab") == "Rituximab", o["glossary"])
    check("G2 bang luu trong cai dat KHONG bi ghep (chi luc dich)", "rituximab" not in (a.settings.get("glossary") or {}))
    if hasattr(a, "_gloss_import_xlsx") and GX:
        st = a._gloss_import_xlsx(os.path.join(TMP, "g.xlsx"))
        check("G3 nhap Excel qua GUI: them, khong xoa muc cu", a.settings["glossary"].get("sepsis") == "nhiễm khuẩn huyết"
              and a.settings["glossary"].get("antigen") == "kháng nguyên" and "Ceftriaxone" in a.settings["never_translate"]
              and "Rituximab" in a.settings["never_translate"], (a.settings.get("glossary"), a.settings.get("never_translate")))
        check("G4 danh sach hien trong o 'khong dich'", set(a.never_list.get(0, "end")) >= {"Ceftriaxone", "Rituximab"})
        e = os.path.join(TMP, "out.xlsx")
        a._gloss_export_xlsx(e)
        g3, nv3, _ = GX.import_xlsx(e)
        check("G5 xuat Excel qua GUI doc lai du", g3 == a.settings["glossary"] and sorted(nv3) == sorted(a.settings["never_translate"]))
        g_before = dict(a.settings["glossary"])
        a._gloss_import_xlsx(os.path.join(TMP, "bad.xlsx"))
        check("G6 file hong qua GUI -> bang giu nguyen", a.settings["glossary"] == g_before)
    else:
        check("G3 GUI co nhap/xuat Excel", False)
finally:
    a.destroy()
ks = ["btn_gloss_import_xlsx", "btn_gloss_export_xlsx", "lbl_never_translate", "btn_never_add", "btn_never_delete",
      "dlg_never_prompt", "err_gloss_xlsx", "log_gloss_exported", "info_gloss_imported", "xlsx_sheet_gloss",
      "xlsx_sheet_never", "xlsx_col_term", "xlsx_col_trans", "xlsx_col_never"]
for lg in ("vi", "en", "fr"):
    check(f"S {lg} du {len(ks)} chuoi", all(I.STRINGS[lg].get(k) for k in ks))
check("S sheet tieng Anh/Phap duoc nhan khi nhap", GX is not None and all(
    I.STRINGS[lg]["xlsx_sheet_gloss"].lower() in GX.GLOSS_SHEETS and I.STRINGS[lg]["xlsx_sheet_never"].lower() in GX.NEVER_SHEETS
    for lg in ("vi", "en", "fr")))
bad_ = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad_ else 'FAILED'} {len(R) - len(bad_)}/{len(R)}")
sys.exit(1 if bad_ else 0)
