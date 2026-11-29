"""Bo dich gia LAP LAI DUOC dung CHUNG cho ca 2 nhanh (VI va ta) de so bo cuc
cong bang (sandbox chan dich vu online; offline MT cua ta khong chay duoc trong
venv cua VI).

Quy tac (bat chuoc hanh vi cua may dich that o muc hinh thuc):
 - Tu chu cai thuong / Viet hoa chu dau, dai >= 3  -> 1 chuoi am tiet tieng Viet
   co dau, do dai ~1.3x (xac dinh theo hash, cung tu -> cung ket qua).
 - Giu nguyen: so, ky hieu, tu <= 2 chu, tu VIET HOA (ACE, BNP, ICD), tu hoa-tron
   (eGFR, CrCl), placeholder ({vN}, <bN></bN>, __SDFn__, <sN>), dau cau.
Moi lan goi duoc ghi log (so doan, ky tu vao/ra) de doi chieu.
"""
import hashlib
import os
import re

# digital_b: he so do dai (mac dinh 1.3 nhu digital_h2h; bien the "dai" = 1.6)
FACTOR = float(os.environ.get("FAKE_MT_FACTOR", "1.3"))

SYL = ["nguyên", "thuốc", "bệnh", "nhân", "điều", "trị", "liều", "lượng", "máu",
       "huyết", "tương", "độ", "thải", "trừ", "phân", "bố", "thể", "tích", "chức",
       "năng", "thận", "gan", "giảm", "tăng", "mỗi", "ngày", "của", "được", "trong",
       "theo", "hằng", "số", "tốc", "nồng", "sau", "khi", "những", "người", "lớn"]
SPLIT = re.compile(r"(<[^>]*>|__\s*SDF\s*\d+\s*__|\{\s*v[\d\s]+\})", re.I)
WORD = re.compile(r"[A-Za-z\u00C0-\u024F\u00AD]+")
LOG = []


def _pseudo(word):
    core = word.replace("\u00ad", "")
    if len(core) <= 2 or core.isupper() or any(c.isupper() for c in core[1:]):
        return word
    target = round(len(core) * FACTOR)
    h = int(hashlib.md5(core.lower().encode()).hexdigest(), 16)
    out = []
    while len(" ".join(out)) < target:
        out.append(SYL[h % len(SYL)])
        h //= len(SYL)
        if h == 0:
            h = len(out) * 7919 + len(core)
    s = " ".join(out)
    if core[0].isupper():
        s = s[0].upper() + s[1:]
    return s


def fake_translate(text):
    parts = SPLIT.split(text)
    res = []
    for i, p in enumerate(parts):
        if i % 2 == 1:
            res.append(p)
        else:
            res.append(WORD.sub(lambda m: _pseudo(m.group(0)), p))
    out = "".join(res)
    LOG.append((len(text), len(out), text[:80]))
    return out


class OursFake:
    """Giao dien Translator cua SachDich (translate_paragraph/translate_text)."""
    offline_count = 0
    last_was_offline = False
    last_failed_paragraphs = 0
    last_failed_chars = 0
    stats = {}
    settings = {}

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        return fake_translate(text)

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        return "\n\n".join(fake_translate(p) for p in re.split(r"\n\s*\n", text))
