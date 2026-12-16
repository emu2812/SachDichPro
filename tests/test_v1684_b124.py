"""B1/B2/B4 (1.6.8.4) tren PC, khong mang.
B1: ten "Ten H. Ho" giu nguyen qua dich (fake Google doi Delves->Delf neu
khong bao ve); cum Viet Hoa thuong van dich.
B2: dong 1 trang khong thanh chan trang Word; dong lap + so trang giu.
B4: nho Lens xuong o, doc lai duoc, xoa duoc."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from unittest.mock import patch  # noqa: E402

from app import config, ocr_engine, word_flow  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))


def fake_google(text, src, dst):
    return text.replace("Delves", "Delf").replace("Clinical Immunology", "Miễn dịch học lâm sàng")


tr = T.Translator(dict(config.load_settings(), translate_delay=0, google_batch=False,
                       medical_glossary=False, online_only=True))
tr._use_browser = lambda: False
with patch.object(T, "_google_translate", side_effect=fake_google), \
        patch.object(T.time, "sleep", lambda s: None):
    out1 = tr.translate_paragraph("Peter J. Delves", "en", "vi")
    out2 = tr.translate_paragraph("Clinical Immunology", "en", "vi")
    out3 = tr.translate_paragraph("Edited by Ivan M. Roitt and Peter J. Delves", "en", "vi")
check("B1 ten tac gia giu nguyen", "Peter J. Delves" in out1, out1)
check("B1 cum thuong van dich", "Miễn dịch" in out2, out2)
check("B1 hai ten trong cau giu nguyen",
      "Ivan M. Roitt" in out3 and "Peter J. Delves" in out3, out3)

# B2
def rec(role, text, y):
    return {"id": f"{role}-{text}-{y}", "role": role, "bbox": [72, y, 300, y + 12],
            "src_text": text, "trans_text": text, "order": y, "flags": [],
            "flag_rects": [], "style": {"size": 10}}


pages = {}
for n in (1, 2, 3):
    recs = [rec("header_footer", "Clinical Immunology", 30),
            rec("header_footer", str(n), 800),
            rec("body", f"Body text page {n} with enough words here.", 200)]
    if n == 1:
        recs.append(rec("header_footer", "WILEY Blackwell", 780))
    pages[str(n)] = {"size": [595, 842], "records": recs, "objects": []}
pl = word_flow.plan({"pages": pages})
hf_texts = [r["trans_text"] for it in pl["items"] if it["kind"] == "page"
            for r in (it["hf_head"] + it["hf_foot"])]
body_texts = [str(it.get("text") or (it.get("rec") or {}).get("trans_text") or "")
              for it in pl["items"]]
check("B2 WILEY 1 trang khong o chan trang", "WILEY Blackwell" not in hf_texts, str(hf_texts))
check("B2 dong lap giu dau trang", hf_texts.count("Clinical Immunology") == 3, str(hf_texts))
check("B2 so trang giu chan trang", all(str(n) in hf_texts for n in (1, 2, 3)), str(hf_texts))

# B4
key = (("C:/book.pdf", 5, 12345, 999), (1000, 1400), "en", (), "", True, "lens_only")
res = {"text": "hello", "blocks": [], "warnings": [], "avg_conf": 90}
ocr_engine._disk_memo_put(key, res)
got = ocr_engine._disk_memo_get(key)
check("B4 nho Lens xuong o doc lai duoc", got == res, str(got))
ocr_engine.disk_memo_clear()
check("B4 xoa nho Lens", ocr_engine._disk_memo_get(key) is None)
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
