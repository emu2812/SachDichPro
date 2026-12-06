"""1.6.8 D1: bao sang dien thoai qua ntfy. Goi HAM THAT app.notify_phone + App that (xvfb).
Kiem: mac dinh TAT (0 gui); chi gui ten kenh + 1 cau co dinh (khong ten file/chu sach);
che do (3) khong gui; cach nhau 90 s; nut "Thu thong bao" tren may khong bao dien thoai;
tripwire mang: mac dinh that 0 ket noi. Chay: xvfb-run -a python tests/test_ntfy_phone.py
"""
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import config as C  # noqa: E402
from app import notify_phone as NP  # noqa: E402

R = []


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else info)


NET = []
_orig_conn = socket.socket.connect
_orig_gai = socket.getaddrinfo


def _trip_conn(self, *a, **k):
    NET.append(("connect", a))
    raise OSError("tripwire: khong duoc ket noi mang")


def _trip_gai(*a, **k):
    NET.append(("dns", a[:1]))
    raise OSError("tripwire: khong duoc tra DNS")


socket.socket.connect = _trip_conn
socket.getaddrinfo = _trip_gai

SENT = []


def poster(url, body, headers):
    SENT.append((url, body, dict(headers)))
    return 200


def st(**kw):
    s = dict(C.DEFAULT_SETTINGS)
    C.apply_translate_mode(s, "online_only")
    s.update(kw)
    return s


TOPIC = NP.new_topic()
# --- mac dinh that
d = dict(C.DEFAULT_SETTINGS)
check("A1 mac dinh that: notify_phone = False, kenh rong", d.get("notify_phone") is False and d.get("notify_phone_topic") == "")
NP.reset_rate()
check("A2 mac dinh -> khong gui (off)", NP.send("captcha", st(), poster=poster, wait=True) == "off" and not SENT)
check("A3 bat nhung kenh rong/sai -> khong gui", NP.send("captcha", st(notify_phone=True, notify_phone_topic="abc"), poster=poster, wait=True) == "topic")
check("A4 notify_phone='1' (khong phai True) -> khong gui", NP.send("captcha", st(notify_phone="1", notify_phone_topic=TOPIC), poster=poster, wait=True) == "off")
s3 = dict(C.DEFAULT_SETTINGS, notify_phone=True, notify_phone_topic=TOPIC)
C.apply_translate_mode(s3, "offline_only")
check("A5 che do (3) Chi dich offline -> khong gui", NP.send("captcha", s3, poster=poster, wait=True) == "offline_mode" and not SENT)
check("A6 settings hong -> khong gui", NP.send("captcha", None, poster=poster, wait=True) == "settings")
_al = NP.allowed
NP.allowed = lambda s: (True, "")
_n = len(SENT)
NP.send("captcha", st(notify_phone_topic=TOPIC), poster=poster, wait=True)
check("A7 doi chung: bo cong -> co gui (test A2 bat duoc ro ri)", len(SENT) == _n + 1)
del SENT[_n:]
NP.allowed = _al
NP.reset_rate()
# --- gui dung noi dung
r = NP.send("captcha", st(notify_phone=True, notify_phone_topic=TOPIC), lang="vi", poster=poster, wait=True)
check("B1 bat + kenh dung -> gui", r == "sent" and len(SENT) == 1, r)
url, body, hd = SENT[-1]
check("B2 dia chi = https://ntfy.sh/<kenh> (khong tham so khac)", url == "https://ntfy.sh/" + TOPIC, url)
check("B3 noi dung = dung 1 cau co dinh", body.decode("utf-8") == "SachDich Pro: Google yêu cầu xác minh", body)
check("B4 header chi Content-Type + Priority", set(hd) <= {"Content-Type", "Priority"}, hd)
check("B5 cung loai trong 90 s -> khong gui lai", NP.send("consent", st(notify_phone=True, notify_phone_topic=TOPIC), poster=poster, wait=True) == "rate")
r = NP.send("done", st(notify_phone=True, notify_phone_topic=TOPIC), lang="fr", poster=poster, wait=True)
check("B6 loai khac (xong, fr) van gui", r == "sent" and SENT[-1][1].decode() == "SachDich Pro : traduction terminée")
check("B7 loai la -> khong gui", NP.send("weird", st(notify_phone=True, notify_phone_topic=TOPIC), poster=poster, wait=True) == "kind")
t2 = NP.new_topic()
check("B8 ten kenh ngau nhien, dai, hop le, moi lan khac", NP.valid_topic(TOPIC) and TOPIC != t2 and len(TOPIC) >= 30)
for k in ("verify", "done", "need", "test"):
    check(f"B9 cau '{k}' du vi/en/fr, khong chua cho chen", all(NP.MESSAGES[k].get(lg) for lg in ("vi", "en", "fr"))
          and not any("{" in v for v in NP.MESSAGES[k].values()))
NP.reset_rate()
n0 = len(SENT)
fail = NP.send("captcha", st(notify_phone=True, notify_phone_topic=TOPIC), poster=None, wait=True)
check("B10 poster that + tripwire -> 'fail', khong raise (mat mang khong lam hong app)", fail == "fail" and NET, (fail, NET[:1]))
NET.clear()

# --- GUI that
import tkinter as tk  # noqa: E402
from tkinter import messagebox as _mb  # noqa: E402

from app import gui as G  # noqa: E402

_mb.showinfo = lambda *a, **k: None
import json  # noqa: E402

with open(C.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_mode": "online_only"}, f)
G.App._NTFY_POSTER = staticmethod(poster)
try:
    app = G.App()
except tk.TclError as e:
    app = None
    check("G0 can man hinh (xvfb-run -a)", False, e)
if app is not None:
    try:
        app.update()
        NP.reset_rate()
        SENT.clear()
        check("G1 Cai dat: o bao dien thoai mac dinh TAT, kenh rong",
              app.notify_phone_var.get() is False and app._ntfy_topic_value() == "")
        app._attn_notify("captcha")
        app._attn_state["last_attention"] = -1e9
        app._attn_done_sent = False
        app._attn_notify("done", "Đã dịch xong secret_book_ABC.pdf (12 trang)")
        import time as _t

        _t.sleep(0.5)
        check("G2 mac dinh TAT: bao tren may van chay, 0 tin dien thoai, 0 mang", not SENT and not NET, (SENT, NET[:1]))
        app.notify_phone_var.set(True)
        check("G3 bat o -> tu tao ten kenh ngau nhien (chua gui gi)", NP.valid_topic(app._ntfy_topic_value()) and not SENT)
        app._save_settings()
        saved = C.load_settings()
        check("G4 Luu -> settings notify_phone=True + dung kenh", saved.get("notify_phone") is True
              and saved.get("notify_phone_topic") == app._ntfy_topic_value())
        app.settings.update(saved)
        app._attn_state["last_attention"] = -1e9
        app._attn_done_sent = False
        NP.reset_rate()
        app._attn_notify("done", "Đã dịch xong secret_book_ABC.pdf (12 trang)")
        _t.sleep(0.5)
        check("G5 dich xong -> 1 tin, KHONG co ten file/noi dung", len(SENT) == 1 and b"secret_book" not in SENT[-1][1]
              and SENT[-1][1].decode() == "SachDich Pro: đã dịch xong", SENT)
        n = len(SENT)
        app._attn_test()
        _t.sleep(0.5)
        check("G6 nut 'Thu thong bao' tren may -> KHONG bao dien thoai", len(SENT) == n, SENT[n:])
        NP.reset_rate()
        r = app._ntfy_test(poster=poster)
        check("G7 nut 'Gui thu' -> gui cau thu", r == "sent" and SENT[-1][1].decode() == "SachDich Pro: thử báo điện thoại")
        C.apply_translate_mode(app.settings, "offline_only")
        r = app._ntfy_test(poster=poster)
        check("G8 nut 'Gui thu' o che do (3) -> khong gui, bao ro", r == "offline_mode")
        C.apply_translate_mode(app.settings, "online_only")
        old = app._ntfy_topic_value()
        app._ntfy_new_topic()
        check("G9 'Tao kenh moi' -> kenh khac", app._ntfy_topic_value() != old and NP.valid_topic(app._ntfy_topic_value()))
        for lg in ("vi", "en", "fr"):
            from app import i18n as I

            tb = I.STRINGS.get(lg)
            keys = ("chk_notify_phone", "hint_notify_phone", "lbl_ntfy_topic", "btn_ntfy_new", "btn_ntfy_copy",
                    "btn_ntfy_test", "ntfy_sent", "ntfy_fail", "ntfy_off", "ntfy_offline", "ntfy_copied")
            if tb is not None:
                check(f"G10 chuoi {lg} du", all(tb.get(k) for k in keys), [k for k in keys if not tb.get(k)])
        check("G11 tripwire: 0 ket noi mang that trong phan GUI", not NET, NET[:2])
    finally:
        try:
            app.destroy()
        except Exception:  # noqa: BLE001
            pass

bad = [n for n, ok in R if not ok]
print(f"\n{'PASSED' if not bad else 'FAILED'} {len(R) - len(bad)}/{len(R)}")
sys.exit(1 if bad else 0)
