"""FIXEYE-2 (EYEBALL 01/12/2026): app dem 987 tu OCR tin cay thap + 13 dong giu goc nhung
file PDF xuat ra co 0 vet vang -> moi cho "da danh dau" thuc chat la IM LANG voi nguoi chi
mo file. Kiem: cho giu goc / tu OCR khong chac PHAI co chu thich vang that trong file,
chu duoi van doc duoc, cho dich tot KHONG bi to, bao cao van ghi JSON duoc.

Goi ham THAT translate_pdf_layout / overlay_ocr_page (translator gia).
Chay: python tests/test_fixeye_flags_pdf.py   (FIXEYE_TREE=<cay cu> de chay tren cay cu)
"""

import os as _o
import sys as _s

_s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()

import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

ROOT = os.path.abspath(os.environ.get("FIXEYE_TREE") or os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import fitz  # noqa: E402

from app import pdf_translate as P  # noqa: E402

PASSED, FAILS = 0, []
D = os.environ.get("FIXEYE_OUT") or tempfile.mkdtemp(prefix="fixeye2_")
os.makedirs(D, exist_ok=True)


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
        print(f"[OK] {name}")
    else:
        FAILS.append(name)
        print(f"[FAIL] {name} {str(extra)[:400]}")


class Tr:
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def _t(self, text):
        if "FAILME" in text:
            raise RuntimeError("Google trả lời nhưng bản dịch bị loại (giả lập)")
        if "REVIEWME" in text:
            # giong translator that: ban online "can kiem tra" (ky hieu y khoa lech) -> review_count
            self.review_count = getattr(self, "review_count", 0) + 1
            return "Bản dịch cần kiểm tra ≥ 5 mg"
        return "Bản dịch: " + text.replace("Normal", "Thường")

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return self._t(text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return self._t(text)


def annots_of(pg):
    return [(a.type[1], fitz.Rect(a.rect), a.info.get("content", "")) for a in (pg.annots() or [])]


def text_layer():
    src = os.path.join(D, "flags_src.pdf")
    dst = os.path.join(D, "flags_out.pdf")
    doc = fitz.open()
    pg = doc.new_page(width=420, height=300)
    rects = {
        "ok": fitz.Rect(30, 30, 390, 70),
        "fail": fitz.Rect(30, 110, 390, 150),
        "long": fitz.Rect(30, 190, 390, 230),
    }
    pg.insert_textbox(rects["ok"], "Normal paragraph that translates well into the target.", fontsize=10)
    pg.insert_textbox(rects["fail"], "FAILME paragraph rejected by the quality check today.", fontsize=10)
    pg.insert_textbox(rects["long"], "REVIEWME dose must be at least 5 mg daily.", fontsize=10)
    doc.save(src)
    doc.close()
    rep = P.translate_pdf_layout(src, dst, Tr(), {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    out = fitz.open(dst)
    an = annots_of(out[0])
    print("  annots:", [(t, tuple(round(v) for v in r), c[:40]) for t, r, c in an])
    hl = [r for t, r, c in an if t == "Highlight"]

    def hit(key):
        return any(r.intersects(rects[key]) for r in hl)

    check("PDF chu: doan bi loai (giu goc) CO highlight vang", hit("fail"), an)
    check("PDF chu: doan 'can kiem tra' (ky hieu lech) CO highlight vang", hit("long"), an)
    check("PDF chu: ghi chu doan can kiem tra noi ro ly do",
          any("cần kiểm tra" in c for t, r, c in an if t == "Highlight"), an)
    check("PDF chu: doan dich tot KHONG bi to", not hit("ok"), an)
    check("PDF chu: ghi chu noi ro 'giữ nguyên bản gốc'",
          any("giữ nguyên" in c for t, r, c in an if t == "Highlight"), an)
    txt = out[0].get_text("text")
    check("PDF chu: chu goc duoi vet vang van doc duoc (khong bi che/xoa)", "FAILME paragraph" in txt, txt[:300])
    check("PDF chu: bao cao dem flag_marks", int(rep.get("flag_marks") or 0) >= 2, rep.get("flag_marks"))
    try:
        json.dumps(rep, default=lambda o: dict(o) if isinstance(o, dict) else list(o) if isinstance(o, (set, tuple)) else (_ for _ in ()).throw(TypeError(type(o))))
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        print("  json:", e)
    check("PDF chu: bao cao van ghi JSON duoc (khong con Rect noi bo)", ok)
    check("PDF chu: kiem chung sau xuat khong bao loi vi vet vang",
          not (rep.get("audit") or {}).get("errors"), (rep.get("audit") or {}).get("errors"))
    pm = out[0].get_pixmap(dpi=60, clip=rects["fail"], alpha=False)
    ys = sum(1 for i in range(0, len(pm.samples), 3)
             if pm.samples[i] > 200 and pm.samples[i + 1] > 180 and pm.samples[i + 2] < 120)
    check("PDF chu: vet vang THAY duoc khi xem (diem anh vang)", ys > 50, ys)
    out.close()


def scan_page():
    """Dong OCR co tu tin cay thap: so '5' (lieu) -> highlight; chu thuong -> gach song;
    dong khong co tu thap -> khong danh dau."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1200, 600), "white")
    dr = ImageDraw.Draw(img)
    lines = [
        ("Liều dùng 5 mg mỗi ngày", (60, 60, 700, 110), [("Liều", 96), ("dùng", 95), ("5", 41), ("mg", 93), ("mỗi", 94), ("ngày", 95)]),
        ("Bệnh nhân hen atopi nặng", (60, 200, 700, 250), [("Bệnh", 96), ("nhân", 95), ("hen", 94), ("atopi", 52), ("nặng", 93)]),
        ("Theo dõi hằng tuần", (60, 340, 700, 390), [("Theo", 96), ("dõi", 95), ("hằng", 96), ("tuần", 95)]),
    ]
    blocks = []
    for t, bb, ws in lines:
        dr.text((bb[0], bb[1]), t, fill="black")
        blocks.append({"text": t, "bbox": list(bb), "conf": sum(c for _w, c in ws) / len(ws),
                       "words": [{"text": w, "conf": c} for w, c in ws], "line_h": 50})
    doc = fitz.open()
    page = doc.new_page(width=600, height=300)
    rep = {"warnings": [], "failure_reasons": __import__("collections").Counter(), "translated_blocks": 0,
           "skipped_blocks": 0}
    opts = {"src_lang": "vi", "dst_lang": "en", "_low_words": ["5", "atopi"]}

    class TrS(Tr):
        def _t(self, text):
            return "EN " + text

    try:
        P.overlay_ocr_page(page, img, blocks, TrS(), opts, rep, 0)
        n = getattr(P, "_apply_flag_marks", lambda *a: 0)(page, rep, 0)  # cay cu: khong co -> 0
    except Exception as e:  # noqa: BLE001
        check("PDF scan: chay overlay + danh dau", False, repr(e))
        return
    an = annots_of(page)
    print("  scan annots:", [(t, tuple(round(v) for v in r), c[:30]) for t, r, c in an])
    sx = 600 / 1200

    def at(i):
        bb = lines[i][1]
        r = fitz.Rect(bb[0] * sx, bb[1] * sx, bb[2] * sx, bb[3] * sx)
        return [t for t, rr, c in an if rr.intersects(r)]

    check("PDF scan: dong co so lieu tin cay thap -> highlight", "Highlight" in at(0), at(0))
    # FIXEYE-5 nhom 10 (tieu chi user 18:13 "moi loi doc to vang DAC"): chu tin cay thap -> highlight (truoc: gach song)
    check("PDF scan: dong co chu tin cay thap -> to vang dac (FIXEYE-5 nhom 10)", "Highlight" in at(1) and "Squiggly" not in at(1), at(1))
    check("PDF scan: dong doc chac chan -> khong danh dau", not at(2), at(2))
    check("PDF scan: so danh dau tra ve", n >= 2, n)


text_layer()
scan_page()
print(f"\n{PASSED} pass, {len(FAILS)} fail")
if FAILS:
    print("FAIL:", FAILS)
    sys.exit(1)
