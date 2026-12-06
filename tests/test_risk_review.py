"""1.6.8 C3: xep chu vang theo muc nguy hiem. Goi HAM THAT review_nav + App that (xvfb).
Chay: xvfb-run -a python tests/test_risk_review.py"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import review_nav as RN  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


def g(word, text=None):
    t = text if text is not None else word
    s = t.find(word)
    return RN.risk_group(word, t, s, s + len(word))


# --- phan loai (ham thuan)
check("P1 chu co so -> so/lieu", g("500") == "num" and g("10⁹/L") == "num" and g("IL-2") == "num")
check("P2 don vi dung rieng -> so/lieu", g("mg") == "num" and g("mmol/l") == "num" and g("mL") == "num")
check("P3 LIEU nghi do LOI DAU ('lieu' sai dau canh so) -> van nhom so/lieu (do theo dong goc)",
      g("liêu", "Dùng 5 mg/kg/ngày, liêu chia 2 lần") == "num")
check("P4 chu thuong canh so + don vi cung dong -> so/lieu", g("uống", "uống 2 viên mỗi ngày") == "num")
check("P5 so o DONG KHAC khong keo chu sang nhom so", g("phổi", "viêm phổi nặng\n5 mg") == "tone")
check("P6 ten thuoc / viet tat -> thuoc", g("amoxicillin", "dùng amoxicillin cho trẻ") == "drug" and g("HLA-DR", "phân tử HLA-DR") == "drug")
check("P7 Hy Lap / mu -> greek", g("TNF-α", "yếu tố TNF-α") == "greek" and g("µ", "đơn vị µ") in ("greek", "num"))
check("P8 chu Viet co dau -> dau", g("chần", "chẩn đoán chần bệnh") == "tone")
check("P9 con lai -> khac", g("abc", "abc xyz") == "other")
check("P10 ham khong raise voi dau vao la", RN.risk_group(None) == "other" and RN.risk_group("x", "", -1, 0) == "other")

# --- thu tu soat + dem theo nhom
pages = [
    {"orig": "viêm phổi nặng ở trẻ em", "low_words": ["phổi"]},
    {"orig": "chẩn đoán chần bệnh lâu năm ở người lớn tuổi, dùng 5 mg/kg liều đầu", "low_words": ["chần", "5"]},
    {"orig": "yếu tố TNF-α tăng cao; amoxicillin uống", "low_words": ["TNF-α", "amoxicillin"]},
]
order = []
cur = (0, -1)
for _ in range(6):
    hit = RN.find_next_risk(pages, cur[0], cur[1], 1)
    if hit is None:
        break
    pi, it = hit
    order.append(it[2])
    RN.mark(pages[pi], it[3])
    cur = (pi, it[0])
check("O1 thu tu: so/lieu -> thuoc -> Hy Lap -> dau (moi nhom theo vi tri)",
      order == ["5", "amoxicillin", "TNF-α", "phổi", "chần"], order)
check("O2 het muc -> None", RN.find_next_risk(pages, 0, -1, 1) is None)
for p in pages:
    p["low_done"] = []
gc = RN.group_counts(pages)
check("O3 dem MOI nhom (ke ca nhom 0 muc), tong = tong muc",
      set(gc) == set(RN.RISK_GROUPS) and sum(v[1] for v in gc.values()) == RN.counts(pages)[1] == 5
      and gc["num"] == [1, 1] and gc["other"] == [0, 0], gc)
check("O4 khong mat muc nao so voi F3 cu (cung tap khoa)", sorted(
    k for p in pages for _s, _e, _w, k, _d in RN.page_items(p)) == sorted(
    ["phổi#0", "chần#0", "5#0", "TNF-α#0", "amoxicillin#0"]))
back = RN.find_next_risk(pages, 2, 10 ** 6, -1)
check("O5 Shift+F3 (lui) van uu tien nhom so/lieu", back is not None and back[1][2] == "5", back)
# 1.6.8 (sua sau t5): Shift+F3 TU 1 muc dang chon -> muc TRUOC trong chuoi rui ro, khong dung yen
seqf, cur = [], (None, -1)
for _ in range(5):
    h = RN.find_next_risk(pages, cur[0] or 0, cur[1], 1)
    seqf.append(h[1][2])
    cur = (h[0], h[1][0])
back2 = RN.find_next_risk(pages, cur[0], cur[1], -1)
check("O6 Shift+F3 tu muc cuoi ('chần') -> muc truoc ('phổi'), khong dung yen", back2 and back2[1][2] == "phổi",
      (seqf, back2))
ip = [(i, it) for i, p in enumerate(pages) for it in RN.page_items(p) if it[2] == "amoxicillin"][0]
hit = RN.find_next_risk(pages, ip[0], ip[1][0] - 1, 1)
check("O7 bam 1 tu trong danh sach (vi tri ngay truoc tu) -> dung tu do", hit and hit[1][2] == "amoxicillin", hit)

# --- GUI that
import tkinter as tk  # noqa: E402
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

_mb.showinfo = lambda *a, **k: None
with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
try:
    app = G.App()
except tk.TclError as e:
    app = None
    check("G0 can man hinh", False, e)
if app is not None:
    try:
        app.update()
        check("G1 mac dinh BAT 'Soat chu nguy hiem truoc'", app.rv_risk_var.get() is True and C.DEFAULT_SETTINGS["review_risk_first"] is True)
        for p in pages:
            p["low_done"] = []
        app.pages = [dict(p, trans="x", source="a.pdf", page_in_file=i, page_no=i) for i, p in enumerate(pages)]
        app._rv_cache = {}
        app._refresh_review_pages()
        got = []
        for _ in range(6):
            h = app._rv_goto(1)
            if h is None:
                break
            got.append(h[1][2])
            app._rv_mark_current() if False else None
            from app import review_nav as _r

            _r.mark(app.pages[h[0]], h[1][3])
        check("G2 F3 trong app theo nhom nguy hiem", got[:5] == ["5", "amoxicillin", "TNF-α", "phổi", "chần"], got)
        for p in app.pages:
            p["low_done"] = []
        app._rv_cache = {}
        app._rv_cur = None
        app._rv_update_count()
        txt = app.rv_group_label.cget("text")
        check("G3 dong dem theo nhom luon hien du 5 nhom", all(w in txt for w in ("Số/liều/đơn vị 1/1", "Thuốc/viết tắt 1/1",
                                                                              "Hy Lạp/số mũ 1/1", "Dấu 2/2", "Khác 0/0")), txt)
        app.rv_risk_var.set(False)
        app._rv_risk_toggled()
        app._rv_cur = None
        app.review_page.set(app.review_page.cget("values")[0])
        app._load_review_page()
        h = app._rv_goto(1)
        check("G4 tat o -> F3 theo vi tri nhu 1.6.7 (trang 1 'phổi' truoc)", h is not None and h[1][2] == "phổi", h)
        check("G5 lua chon duoc luu", C.load_settings().get("review_risk_first") is False)
        from app import i18n as I

        for lg in ("vi", "en", "fr"):
            ks = ["chk_rv_risk"] + ["rv_grp_" + x for x in RN.RISK_GROUPS]
            check(f"G6 chuoi {lg} du", all(I.STRINGS[lg].get(k) for k in ks))
    finally:
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
