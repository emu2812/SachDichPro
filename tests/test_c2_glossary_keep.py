"""PREP-8 C2: nhan la thuat ngu tu dien CO Y giu nguyen (Monomer/Dimer/Trimer/Pentamer - quyet dinh user
2026-12-03 16:42) -> KHONG vang 'chua dich'. Doi chung: khoi giong goc co tu that khac (Google tra nguyen
"Hendra" / "Dimer form") van VANG. Goi HAM THAT translate_pdf_layout + Translator that (Google gia o worker).
Chay: python tests/test_c2_glossary_keep.py  (SD_SRC=<cay> de so sanh)."""
import os
import sys

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, SRC)
import tempfile  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore")
import fitz  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0
FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


SAME = {"Hendra", "Dimer form"}


class W:
    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        out = []
        for x in text.split("\n"):
            k = x.strip()
            if not k or k in SAME or k.startswith("__"):
                out.append(x)
            elif "antibody" in k.lower():
                out.append("Kháng thể IgM tiết ra dưới dạng phân tử lớn trong huyết thanh.")
            else:
                out.append(x)
        return "\n".join(out)

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_tr():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google", "medical_glossary": True}
    C.apply_translate_mode(st, "online_only")
    tr = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=W)
    tr._browser_unavailable = False
    tr._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return tr


LABELS = [("Monomer", 90), ("Dimer", 160), ("Pentamer", 230), ("Trimer", 300), ("Hendra", 370), ("Dimer form", 440)]
D = tempfile.mkdtemp(prefix="c2gk_")
sp = os.path.join(D, "g.pdf")
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_text((72, 60), "The IgM antibody is secreted as a large molecule in serum.", fontsize=11, fontname="helv")
for t, y in LABELS:
    pg.insert_text((400, y), t, fontsize=9, fontname="helv")
d.save(sp)
# FIX-PC1 (PC 2026-12-04 G1 p2: Monomer x4/Dimer/Pentamer VAN vang): app va replay dung src_lang = "auto" (mac dinh
# that, DEFAULT_SETTINGS) -> tu dien y khoa chi ap khi src bat dau "en" -> C2 khong bao gio chay. Kiem CA "auto".
for SL in ("en", C.DEFAULT_SETTINGS.get("src_lang", "auto")):
    dst = os.path.join(D, f"g-vi-{SL}.pdf")
    rep = PT.translate_pdf_layout(sp, dst, mk_tr(), {"src_lang": SL, "dst_lang": "vi", "overwrite": True,
                                                     "specialty": "medical"})
    o = fitz.open(dst)[0]
    ann = [(a.rect, a.info.get("content") or "") for a in o.annots() or ()]
    print("  text:", " ".join(o.get_text("text").split())[:300])
    print("  annots:", [(tuple(round(v) for v in r), c[:50]) for r, c in ann])


    def kept_on(y):  # noqa: E306
        return any("chưa dịch" in c and r.y0 - 3 <= y <= r.y1 + 6 and r.x1 > 395 for r, c in ann)


    check(f"[{SL}] T0 doan van duoc dich", "Kháng thể" in o.get_text("text"))
    for t, y in LABELS[:4]:
        check(f"[{SL}] K {t}: khong vang 'chua dich' (tu dien co y giu nguyen)", not kept_on(y))
        check(f"[{SL}] K {t}: chu con tren trang", t in o.get_text("text"))
    for t, y in LABELS[4:]:
        check(f"[{SL}] Y {t}: VAN vang 'chua dich' (doi chung)", kept_on(y))


print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
