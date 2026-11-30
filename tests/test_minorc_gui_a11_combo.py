"""MINORFIX-C A11 (2026-11-30): hang "Google Dich" tren tab Dich - o chon "Mo o:" phai HIEN
DU chu dang chon, nut "Mo cua so Google Dich" khong bi cat, khong widget nao tran mep - o cua
so 1024 / 1366 / 1920 px, ti le 100% / 125%, vi/en/fr, trang thai dong/mo/can xac minh.
Truoc sua (TRIAGE2): fr 1024 px o chon thieu ~10 px (100%) / ~120 px (125%).
Sau sua: cua so qua hep -> phan "Mo o: [o chon] [nut]" xuong dong 2; 1920 px (PC user) va
1366 px vi/en giu 1 dong nhu cu. GUI THAT (G.App duoi xvfb).

Chay: xvfb-run -a -s "-screen 0 1920x1080x24" python tests/test_minorc_gui_a11_combo.py
"""
import os, sys, json, time  # noqa: E401, I001
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tests")); sys.path.insert(0, ROOT)  # noqa: E702
import _isolate  # noqa
_isolate.utf8_stdio()
os.environ["SACHDICH_DATA_DIR"] = os.path.join(_isolate.ROOT, "SachDichPro")
os.makedirs(os.environ["SACHDICH_DATA_DIR"], exist_ok=True)
import tkinter as tk, tkinter.font as tkf  # noqa: E401, I001
from app import config
from app import gui as G
G.App._SPEED_CLOCK = staticmethod(lambda: time.strptime("2026-11-27 12:00", "%Y-%m-%d %H:%M"))
SC = {"v": 1.0}; BASE = []  # noqa: E702
_o = tk.Tk.__init__
def _i(self, *a, **k):
    _o(self, *a, **k)
    if not BASE: BASE.append(float(self.tk.call("tk", "scaling")))  # noqa: E701
    unit = 96 / 72
    self.tk.call("tk", "scaling", unit * SC["v"] * max(1.0, BASE[0] / unit))
tk.Tk.__init__ = _i
LBL = {"vi": ["Trình duyệt mặc định (Microsoft Edge)", "Trình duyệt mặc định (Google Chrome)", "Firefox chưa hỗ trợ — dùng Edge"],
       "en": ["Default browser (Microsoft Edge)", "Default browser (Google Chrome)", "Firefox not supported — uses Edge"],
       "fr": ["Navigateur par défaut (Microsoft Edge)", "Navigateur par défaut (Google Chrome)", "Firefox non pris en charge — utilise Edge"]}
res = []; bad = []  # noqa: E702
def pump(a, t=0.25):
    e = time.time() + t
    while time.time() < e:
        a.update(); time.sleep(0.02)  # noqa: E702
for lg in ("vi", "en", "fr"):
    for sc in (1.0, 1.25):
        with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump({"ui_lang": lg, "translate_mode": "online_ask_offline"}, f)
        SC["v"] = sc
        a = G.App(); a.update()  # noqa: E702
        for W in (1024, 1366, 1920):
            a.geometry(f"{W}x660+0+0"); a.nb.select(0); pump(a)  # noqa: E702
            for lab in LBL[lg] + [a.t("g_mode_app")]:
                for st in ("closed", "verify"):
                    a._g_default_lbl = lab if lab != a.t("g_mode_app") else LBL[lg][0]
                    a._sync_google_combos()
                    c = a.google_mode_combo
                    c.set(lab)
                    a._google_status_apply(st); pump(a, 0.15); a._fit_google_combo(); pump(a, 0.1)  # noqa: E702
                    cf = tkf.Font(font=c.cget("font") or "TkTextFont")
                    per = max(5, cf.measure("0")); chars = int(str(c.cget("width")))  # noqa: E702
                    over = max(0, c.winfo_reqwidth() - chars * per)
                    shown = c.winfo_width() - over; need = cf.measure(c.get())  # noqa: E702
                    row = a._run_row2; b = a.btn_open_google  # noqa: E702
                    rx2 = max(w.winfo_x() + w.winfo_width() for w in row.winfo_children() if w.winfo_manager())
                    ok_c = shown >= need; ok_b = b.winfo_reqwidth() <= b.winfo_width() + 1  # noqa: E702
                    ok_r = rx2 <= row.winfo_width() and row.winfo_rootx() + row.winfo_width() <= a.winfo_rootx() + a.winfo_width()
                    lbls_ok = all(w.winfo_reqwidth() <= w.winfo_width() + 1 for w in row.winfo_children()
                                  if w.winfo_manager() and w.winfo_class() in ("TLabel", "TButton"))
                    r = dict(lg=lg, sc=sc, W=W, win=a.winfo_width(), lab=lab, st=st, chars=chars, shown=shown, need=need,
                             btn=str(b.cget("text")), wrapped=bool(getattr(a, "_g_wrapped", False)),
                             ok=ok_c and ok_b and ok_r and lbls_ok)
                    res.append(r)
                    if not r["ok"]:
                        bad.append(r)
        a.destroy()
passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}")


for r in res:
    check(f"{r['lg']} x{r['sc']:g} {r['W']}px [{r['st']}] '{r['lab']}': o chon hien du, nut + nhan khong cat, khong tran",
          r["ok"], f"hien={r['shown']}px can={r['need']}px rong={r['chars']} nut={r['btn']!r}")
# PC user 1920x1080 @125% + 1366 vi/en: giu 1 dong nhu cu (khong doi bo cuc khong can thiet)
check("1920 px (moi ngon ngu, 100%/125%): hang Google 1 dong",
      all(not r["wrapped"] for r in res if r["W"] == 1920), [r for r in res if r["W"] == 1920 and r["wrapped"]][:2])
check("1366 px vi/en: hang Google 1 dong", all(not r["wrapped"] for r in res if r["W"] == 1366 and r["lg"] != "fr"),
      [r for r in res if r["W"] == 1366 and r["lg"] != "fr" and r["wrapped"]][:2])
print(f"   (xuong dong: {sorted({(r['lg'], r['sc'], r['W']) for r in res if r['wrapped']})})")
print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed[:20])
sys.exit(1 if failed else 0)
