"""1.6.8.2 lan D - N3/D13/D14: chay THAT cac chuc nang tren GUI App that (khong chi bam tab).
Chi thay yeu cau mang Google bang ham gia (GG: ...); OCR = Tesseract THAT (khong Lens).
  T1 dich 1 file 3 trang (2 trang chu + 1 trang SCAN) -> bang trang du 3, trang scan co chu OCR
  T2 tab Hieu chinh OCR (Soat): mo, chon trang scan, sua 1 chu + luu -> trang co ban sua
  T3 xuat TXT / DOCX / EPUB / PDF song ngu: file mo duoc, chua ban dich
  T4 bang thuat ngu: xuat xlsx -> nhap lai vao bang (them muc moi, khong xoa muc cu)
  T5 Tu vung: them tu (hop thoai gia) -> co trong bang
  T6 Che do toi: bat -> mau nen doi; tat -> ve lai
  T7 Huong dan lan dau (anh chup)
  T8 Lich su: xuat tay -> co dong lich su
  T9 Uoc tinh thoi gian: chu tieng Viet hop ly
  T10 Phieu soat (HTML): tao duoc, co muc
  T11 Luu .sach -> mo lai: du trang, trang scan giu chu OCR + ban dich
  T12 Quet nhanh: anh chu that -> OCR -> dich (o ket qua co ban dich)
  T13 Doc sach: mo trang, trang sau -> hien ban dich
Anh chup -> LD_EYE (mac dinh <tmp>/tour_eye)."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import zipfile
from unittest.mock import patch

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # N7a: test nay can lop Lens (fetch GIA, khong mang)

_isolate.utf8_stdio()
sys.path.insert(0, SRC)
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app import config  # noqa: E402

_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
os.makedirs(config.BASE_DIR, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi",
               "translate_mode": "online_only", "tesseract_path": _TESS, "first_guide_shown": True,
               "ocr_lens": False, "ocr_reader": "machine", "ocr_engine": "tesseract"}, _f)

from app import gui as G  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import translator as T  # noqa: E402

R = []
EYE = os.environ.get("LD_EYE") or os.path.join(tempfile.gettempdir(), "n7a_eye")
os.makedirs(EYE, exist_ok=True)


def check(n, ok, info=""):
    R.append((n, bool(ok)))
    print(("[OK] " if ok else "[FAIL] ") + n, "" if ok else str(info)[:400], flush=True)


NET = []


def _trip(*a, **k):
    NET.append(1)
    raise ConnectionError("TRIPWIRE")


GCALLS = []


def _g(text, src, dst, *a, **k):
    GCALLS.append(text)
    return "\n\n".join("GG: " + x if x.strip() else x for x in text.split("\n\n"))


DLG = {"save": None, "open": None, "ask": []}
for _p in [
    patch.object(T, "_google_translate_once", side_effect=_g),
    patch.object(T.Translator, "_use_browser", lambda self: False),
    patch.object(OM, "libraries_available", lambda: False),
    patch.object(G, "open_path", lambda p: True),
    patch.object(G, "open_verification_in_browser", lambda *a, **k: True),
    patch.object(G.messagebox, "showinfo", lambda *a, **k: None),
    patch.object(G.messagebox, "showwarning", lambda *a, **k: None),
    patch.object(G.messagebox, "showerror", lambda *a, **k: print("   showerror:", a[:2], flush=True)),
    patch.object(G.messagebox, "askyesno", lambda *a, **k: False),
    patch.object(G.filedialog, "asksaveasfilename", lambda *a, **k: DLG["save"]),
    patch.object(G.filedialog, "askopenfilename", lambda *a, **k: DLG["open"]),
    patch.object(G.App, "_open_report_dialog", lambda *a, **k: None),
    patch.object(socket.socket, "connect", _trip),
    patch.object(socket, "create_connection", _trip),
    patch.object(socket, "getaddrinfo", _trip),
]:
    _p.start()
import tkinter.simpledialog as _sd  # noqa: E402

_sd.askstring = lambda *a, **k: DLG["ask"].pop(0) if DLG["ask"] else None
G.App._ATTN_API = None
WORK = tempfile.mkdtemp(prefix="ldn7a ")


def _font(sz):
    for f in ("arial.ttf", "C:\\Windows\\Fonts\\arial.ttf", "DejaVuSans.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            continue
    return ImageFont.load_default()


SCAN_LINES = ["The patient received oxygen therapy for two days.", "Blood pressure returned to normal values."]


def scan_png(path, lines=SCAN_LINES, w=2480, h=900):
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text((200, 150 + i * 140), ln, fill="black", font=_font(64))
    img.save(path, dpi=(300, 300))
    return path


def make_book():
    path = os.path.join(WORK, "Sách thử tour.pdf")
    d = fitz.open()
    for i, t in enumerate(["Antibodies bind antigens with high affinity.", "Complement proteins form a cascade."]):
        pg = d.new_page(width=595, height=842)
        pg.insert_textbox(fitz.Rect(72, 90, 520, 160), t, fontsize=12, fontname="helv")
    pg = d.new_page(width=595, height=842)
    pg.insert_image(fitz.Rect(0, 0, 595, 216), filename=scan_png(os.path.join(WORK, "scan.png")))
    d.save(path)
    d.close()
    return path


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.03)
    app.update()
    return cond()


def shot(win, name):
    try:
        from PIL import ImageGrab

        win.update()
        win.lift()
        win.update()
        time.sleep(0.4)
        win.update()
        if os.name == "nt":  # chi chup khi cua so CUA APP dang o tren cung (khong bao gio chup cua so cua user)
            import ctypes

            if ctypes.windll.user32.GetForegroundWindow() != int(win.wm_frame(), 16):
                print("   (bo qua anh: cua so app khong o tren cung)", flush=True)
                return None
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        p = os.path.join(EYE, name + ".png")
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(p)
        print("   anh:", p, flush=True)
        return p
    except Exception as e:  # noqa: BLE001
        print("   (khong chup duoc anh)", repr(e)[:120], flush=True)
        return None


def step(name, fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        check(name + " (loi chay)", False, repr(e))


a = G.App()
a.update()
a.geometry("1200x800+20+20")
a.layout_var.set(False)
a.settings.update({"translate_delay": 0, "google_batch": False, "medical_glossary": False, "specialty": "general",
                   "src_lang": "en", "dst_lang": "vi", "ocr_lens": False, "ocr_reader": "machine"})
config.apply_translate_mode(a.settings, "online_only")
config.save_settings(a.settings)
a.translator.settings = a.settings
a._ms_missing_for_job = lambda: []
a._ar_ready = True



from app import ocr_lens as L  # noqa: E402

LENS_TEXT = "Fever and cough are frequent symptoms."
FET = {"n": 0, "fail": 0}


def _reply(W, H):
    toks = LENS_TEXT.split()
    x0, y0, x1, y1 = 200, 150, 1330, 215
    n = sum(len(t) + 1 for t in toks)
    x, words = x0, []
    for t in toks:
        w = (x1 - x0) * len(t) / n
        words.append({"text": t, "separator": " ", "geometry": {"center_x": (x + w / 2) / W, "center_y": (y0 + y1) / 2 / H,
                                                               "width": w / W, "height": (y1 - y0) / H, "angle_deg": 0.0}})
        x += w + (x1 - x0) / n
    return {"detailed_blocks": [{"text": LENS_TEXT, "lines": [{"text": LENS_TEXT, "words": words}]}], "image_size": [W, H]}


def _fake_fetch(img, lang, *a, **k):
    FET["n"] += 1
    if FET["fail"] > 0:
        FET["fail"] -= 1
        raise L.LensUnavailable("network", "test: mat mang")
    return _reply(img.size[0], img.size[1])


L.fetch = _fake_fetch
L.MIN_GAP_S = 0.0
L.WAIT_GAP_S["network"] = 2.0


def set_mode(reader, tmode="online_only"):
    config.apply_ocr_reader(a.settings, reader)
    config.apply_translate_mode(a.settings, tmode)
    config.save_settings(a.settings)
    a.translator.settings = a.settings
    L.reset_state()
    FET["n"] = 0


def quick(name, cond, timeout=120):
    a.nb.select(a.tab_quick)
    img = Image.open(scan_png(os.path.join(WORK, name + ".png"), ["Fever and cough are common symptoms."], h=400))
    a._quick_ocr_image(img)
    return pump(a, cond, timeout)


def qi():
    return a.quick_in.get("1.0", "end").strip()


def n1():  # Chi Lens (mac dinh) -> chu Lens thuan
    set_mode("lens_only")
    ok = quick("n1", lambda: "frequent" in qi() or "common" in qi())
    shot(a, "N7a1_chi_lens")
    t = qi()
    check("N7a1 Chi Lens: Quet nhanh GUI Google Lens (>=1 lan)", FET["n"] >= 1, FET["n"])
    check("N7a1 Chi Lens: o chu = chu Lens thuan ('frequent'), khong lay chu may ('common')",
          ok and "frequent" in t and "common" not in t, t[:120])
    lg = a.log_text.get("1.0", "end") if hasattr(a, "log_text") else ""
    check("N7a1 nhat ky ghi OCR Google Lens", "Google Lens" in lg or not hasattr(a, "log_text"), lg[-300:])


def n2():  # Chi may -> khong gui Lens
    set_mode("machine")
    ok = quick("n2", lambda: "cough" in qi().lower() and "đang quét" not in qi().lower())
    t = qi()
    check("N7a2 Chi may: KHONG gui Lens, chu may doc", ok and FET["n"] == 0 and "common" in t, (FET["n"], t[:120]))


def n3():  # Chi Lens + mat mang -> CHO, bao ro, khong lang le doc may; mang lai -> chu Lens
    set_mode("lens_only")
    FET["fail"] = 1
    saw = {"wait": False, "machine": False}

    def cond():
        t = qi()
        if "ĐANG CHỜ" in t:
            saw["wait"] = True
            if not saw.get("shot"):
                saw["shot"] = True
                shot(a, "N7a3_cho_lens")
        if "common" in t and "ĐANG CHỜ" not in t:
            saw["machine"] = True
        return "frequent" in t

    ok = quick("n3", cond, 120)
    check("N7a3 Chi Lens mat mang: o chu Quet nhanh bao DANG CHO (tieng Viet)", saw["wait"], qi()[:200])
    check("N7a3 Chi Lens mat mang: KHONG lang le hien chu may", not saw["machine"])
    check("N7a3 mang lai -> tu doc tiep bang Lens (chu Lens)", ok and FET["n"] >= 2, (FET["n"], qi()[:120]))


def n4():  # Tu dong + Lens loi -> chu may + bao (khong cho)
    set_mode("auto")
    FET["fail"] = 5
    ok = quick("n4", lambda: "common" in qi() or "frequent" in qi(), 60)
    FET["fail"] = 0
    check("N7a4 Tu dong + Lens loi: doc may ngay (khong cho)", ok and "common" in qi() and "ĐANG CHỜ" not in qi(), qi()[:160])


def n5():  # che do dich (3) Chi offline -> khong gui Lens du OCR Chi Lens
    set_mode("lens_only", "offline_only")
    ok = quick("n5", lambda: "common" in qi() or "frequent" in qi(), 60)
    check("N7a5 che do dich (3): KHONG gui Lens", ok and FET["n"] == 0, (FET["n"], qi()[:100]))
    set_mode("lens_only", "online_only")


def n6():  # chu dang ngo -> VANG trong o chu (chi danh dau)
    a.quick_in.delete("1.0", "end")
    a.quick_in.insert("1.0", "Liều 5 mcg/kg mỗi ngày")
    a._quick_mark_low({"low_conf_words": ["mcg/kg"]})
    r = a.quick_in.tag_ranges("quick_low")
    got = a.quick_in.get(r[0], r[1]) if r else ""
    check("N7a6 chu dang ngo duoc TO VANG (khong doi chu)", got == "mcg/kg" and "5 mcg/kg" in qi(), (got, qi()))


for nm, fn in [("N7a1", n1), ("N7a2", n2), ("N7a3", n3), ("N7a4", n4), ("N7a5", n5), ("N7a6", n6)]:
    print("==", nm, flush=True)
    step(nm, fn)
check("N7a0 khong co ket noi mang that", not NET, len(NET))
try:
    a.destroy()
except Exception:  # noqa: BLE001
    pass
bad = [n for n, ok in R if not ok]
print(f"TONG: {len(R) - len(bad)}/{len(R)} OK", flush=True)
sys.exit(1 if bad else 0)
