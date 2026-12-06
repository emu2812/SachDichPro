"""Muc doc OCR "Ky nhat" - bo doc lan hai (VLM) cho trang scan (user chot 2026-11-26).

Hai muc doc (Cai dat -> OCR -> "Che do doc"):
  * Chuan (mac dinh): OCR hien tai (app/ocr_engine.py). Them 2 luat to vang re
    ap dung CA HAI muc (goi tu ocr_engine.ocr_page): Q90 (tu co chu so ma do tin
    cay < 90 -> vang) va "x"/"X" dung rieng giua so/don vi/ngoac -> vang (nghi "x").
  * Ky nhat: OCR hien tai + LightOnOCR-3 1B (llama-server, CPU) doc lai CA TRANG,
    can chu VLM vao tung dong bang difflib (window_align), ap LUAT S (ma hoa y
    nguyen tu ~/workspace/v166-gate/ocr_vlm/scripts/plans.py, xem REPORT.md muc 3/9):
      - tu vang goc (0 < conf < ocr_min_conf), bo vang chi khi VLM doc GIONG va tu
        "an toan" (khong so/ky hieu; tieng Viet: khong dau) - luat L;
      - + vang tu co so/ky hieu ma VLM doc khac; + Q90; + moi tu Latin VLM doc khac;
      - THAY chu: chi tu dang vang goc, chi ngon ngu Latin, chi khi VLM doc khac va
        khong rong -> lay chu VLM, chu da thay VAN VANG + ghi log goc -> moi;
      - KHONG BAO GIO thay CJK (zh/ja/ko) - chi to vang; khong bao gio bo chu.
  * Thieu RAM (muc 6 REPORT): >= 3,3 GiB trong -> LightOn-1B; 2,9-3,3 -> PaddleOCR-VL
    luat C (CHI to vang, khong thay chu); < 2,9 -> chi Chuan; dang chay < 0,6 GiB ->
    dung bo doc lan hai, cac trang con lai Chuan. Moi lan lui: dung 1 cau bao.

Tien trinh llama-server: 1 tien trinh/cuon (nap 1 lan), cong 127.0.0.1 trong, uu
tien Below normal (Windows) / nice 10 (Linux), CREATE_NO_WINDOW, Windows Job Object
KILL_ON_JOB_CLOSE (app chet dot ngot -> server chet theo), Linux PDEATHSIG; tat khi
xong cuon / Tam dung (sau trang dang doc) / Dung (ngay) / dong app / loi. Ket qua
tung trang ghi NGAY (ghi nguyen tu) vao <BASE_DIR>/ocr_vlm/<model>/<sha>.json -
khoa = SHA-256 anh trang (sau khi thu nho max-side 2048) + phien ban mo hinh + prompt
=> Tiep tuc / mo lai app / buoc xuat PDF doc lai cung trang KHONG doc lai mo hinh.

Khong lien quan "Chi dich online" (online_only): day la OCR tren may, khong phai
dich offline - bat/tat online_only khong anh huong muc doc nay.
"""

from __future__ import annotations

import atexit
import base64
import copy
import difflib
import hashlib
import html as _html
import io
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request

GIB = 1024**3
# Bang RAM (muc 6 REPORT, do that tren may user: LightOn-1B dinh 3,16-3,21 GB voi
# -c 4096 --cache-ram 0; Paddle dinh <= 2,48 GB). Don vi GiB (chat hon GB).
RAM_LIGHTON = 3.3 * GIB
RAM_PADDLE = 2.9 * GIB
RAM_ABORT = 0.6 * GIB
# Dung GIUA CHUNG (FIXA, G3b MAJOR-V3): moc = RAM trong NGAY SAU khi nap xong
# (ram_base). Chi dung khi RAM trong < RAM_ABORT VA da tut them >= RAM_DROP so
# voi moc (co chuong trinh khac dang an RAM), HOAC < RAM_FLOOR tuyet doi (san an
# toan he dieu hanh). Truoc day: < 0,6 GiB tuyet doi -> o 3,3-3,8 GiB app nap
# LightOn roi tu huy ngay trang dau.
RAM_DROP = 0.5 * GIB
RAM_FLOOR = 0.25 * GIB
FAIL_STREAK_MAX = 3  # >= 3 trang loi LIEN TIEP cua bo doc lan hai -> ngat mach (G3b MAJOR-V5)
SHORT_RATIO = 0.5  # chu VLM < 0,5x chu OCR (trang >= SHORT_MIN_CHARS) -> ban doc cut/thieu
SHORT_MIN_CHARS = 200
PAGE_TIMEOUT = 15 * 60  # giay / trang
# HARDEN G6: nhip theo doi 1 s ma gio he thong nhay > SUSPEND_GAP s (may ngu /
# dong nap roi thuc day, hoac dong bo gio) -> khong tinh khoang do vao han trang.
SUSPEND_GAP = 30.0
CTX = 4096
MAX_SIDE = 2048
FLAG_CONF_Q90 = 90.0
LEN_GUARD = (1.35, 8)  # REPORT muc 9: chu VLM > 1,35x chu goc + 8 ky tu -> khong thay
CJK_LANGS = ("zh", "ja", "ko")

READ_MODES = ("standard", "best")
DEFAULT_READ_MODE = "standard"

# Mo hinh (ghim SHA-256 + kich thuoc: logs/dl_sha.txt + sha256sum file that).
MODELS = {
    "lighton1b": {
        "pkg": "ocr_vlm_lighton1b",
        "name": "LightOnOCR-3 1B (BF16)",
        "licence": "Apache-2.0",
        "hf_repo": "prithivMLmods/LightOnOCR-3-1B-GGUF",
        "hf_commit": "ff5c331ec2cfee9de1c8054c21ccf88b8c5b0faa",
        "model": ("LightOnOCR-3-1B.BF16.gguf", 1198178944,
                  "0e39a2f1b61f496163c5412a9a235463bcbeec72f50a5d2c6a1f777edfa97a5d"),
        "mmproj": ("LightOnOCR-3-1B.mmproj-bf16.gguf", 828905728,
                   "86cd7d80e69e5c00402d3f80137375a534f73bb67e29f29731d1eaaca674afb0"),
        "prompt": "",
        "rule": "S",
        "min_free": RAM_LIGHTON,
    },
    "paddle": {
        "pkg": "ocr_vlm_paddle",
        "name": "PaddleOCR-VL-1.6",
        "licence": "Apache-2.0",
        "hf_repo": "PaddlePaddle/PaddleOCR-VL-1.6-GGUF",
        "hf_commit": "511b09642bb324401f15f97cc23bc67e8f0a291d",
        "model": ("PaddleOCR-VL-1.6-GGUF.gguf", 935769056,
                  "f3ae46ec885050acf4b3d31944431e1fd90d50664fb09126af4a3c050ba14ee8"),
        "mmproj": ("PaddleOCR-VL-1.6-GGUF-mmproj.gguf", 881770560,
                   "204d757d7610d9b3faab10d506d69e5b244e32bf765e2bab2d0167e65e0a058a"),
        "prompt": "OCR:",
        "rule": "C",
        "min_free": RAM_PADDLE,
    },
}


def model_version(key):
    m = MODELS[key]
    return f"{m['hf_repo']}@{m['hf_commit'][:12]}/{m['model'][2][:16]}/{m['mmproj'][2][:16]}"


# ------------------------------------------------------------------ chuan hoa chu VLM
# (port nguyen tu scripts/score.py md_clean + scripts/score2.py latex_norm/prep)
_GROUND = re.compile(r"\[[a-z_]+\]\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)|<\|?(ref|box|det|quad)[^>]*>")


def _latex_norm(t):
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = _html.unescape(t)
    t = re.sub(r"\\(quad|qquad|,|;|!| )", " ", t)
    t = re.sub(r"\\[()\[\]]", " ", t)
    for _ in range(3):
        t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"\1 \2", t)
    t = t.replace("\\times", "×").replace("\\cdot", "·").replace("\\left", "").replace("\\right", "")
    t = re.sub(r"\\text\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", t)
    t = t.replace("\\%", "%").replace("\\leq", "≤").replace("\\geq", "≥").replace("\\lt", "<").replace("\\gt", ">")
    t = re.sub(r"(?<=\S)\\\\(?=\s|$)", "", t)
    t = re.sub(r"(?<=\w)\(", " (", t)
    return t


def _md_clean(t):
    t = unicodedata.normalize("NFC", t)
    t = _GROUND.sub("", t)
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.S)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(td|th)>", " ", t, flags=re.I)
    t = re.sub(r"</?(table|tr|td|th|thead|tbody|div|span|p|sup|sub|b|i|u|img)[^>]*>", "", t, flags=re.I)
    lines = []
    for ln in t.split("\n"):
        if re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*", ln):
            continue
        ln = re.sub(r"^\s{0,3}#{1,6}\s+", "", ln)
        ln = re.sub(r"^\s*>\s?", "", ln)
        ln = ln.replace("**", "").replace("__", "")
        if ln.strip().startswith("|"):
            ln = " ".join(c.strip() for c in ln.strip().strip("|").split("|"))
        ln = re.sub(r"\$\$?(.*?)\$\$?", r"\1", ln)
        ln = re.sub(r"^```\w*$", "", ln)
        lines.append(ln)
    return "\n".join(lines)


def vlm_clean(raw):
    """Chu tho cua VLM (Markdown/LaTeX/HTML) -> van ban thuong de can dong."""
    t = _md_clean(_latex_norm(raw or ""))
    return unicodedata.normalize("NFC", t).replace("\u2212", "-").replace("\ufeff", "")


def lang_family(src_lang):
    s = (src_lang or "").lower()
    if s.startswith("zh"):
        return "zh"
    return s.split("-")[0]


def _norm_tok(t):
    return unicodedata.normalize("NFC", t).replace("\u2212", "-")


def units(lang, text):
    t = _norm_tok(text)
    if lang in CJK_LANGS:
        return [c for c in t if not c.isspace()]
    return t.split()


def window_align(line, seq):
    """line vs seq (list token): alt[i] = token cua seq can voi line[i] hoac None.
    (Y nguyen scripts/plans.py:window_align.)"""
    alt = [None] * len(line)
    if not line or not seq:
        return alt
    sm = difflib.SequenceMatcher(None, line, seq, autojunk=False)
    m = sm.find_longest_match(0, len(line), 0, len(seq))
    if m.size == 0:
        return alt
    j0 = max(0, m.b - m.a - 3)
    j1 = min(len(seq), m.b + (len(line) - m.a) + 3)
    win = seq[j0:j1]
    for tag, i1, i2, k1, k2 in difflib.SequenceMatcher(None, line, win, autojunk=False).get_opcodes():
        if tag == "equal":
            for d in range(i2 - i1):
                alt[i1 + d] = win[k1 + d]
        elif tag == "replace":
            n = min(i2 - i1, k2 - k1)
            for d in range(i2 - i1):
                alt[i1 + d] = win[k1 + d] if d < n else ""
            if (k2 - k1) > (i2 - i1) and i2 - i1 > 0:
                alt[i2 - 1] = " ".join(win[k1 + i2 - i1 - 1:k2])
        elif tag == "delete":
            for d in range(i1, i2):
                alt[d] = ""
    return alt


# ------------------------------------------------------------------ luat to vang muc Chuan
SYM = re.compile(r"[\d<>≤≥±×%/=+·.,()\-–]")
_UNITS = {
    "mg", "g", "kg", "µg", "μg", "mcg", "ml", "mL", "l", "L", "dl", "dL", "cm", "mm", "m", "km",
    "mmol", "mol", "iu", "IU", "ui", "UI", "h", "min", "s", "mmHg", "kcal", "cal", "%",
}

# FIXD (G3d NEW-MAJOR-5): dau cau hai dau token - gom ca ngoac ()[]{}«» -
# phai strip HET truoc khi so don vi / doi nghia / cap nguy hiem, neu khong
# token dinh ngoac ('mg)', '(bid', '(hypokalemia') thoat luat S.
_PUNCT_STRIP = ".,;:!?\"'“”()[]{}«»"


def has_num(text):
    """FIXG-S (G3f S-3): tu co KY TU SO theo Unicode (str.isnumeric): chu so
    0-9 / ٥ / ５ / ² / ① VA ca phan so ½ ¼ ¾ ⅓ ⅛, so La Ma Unicode Ⅳ ⅳ Ⅻ,
    〇, so Han 三 ... - isdigit() bo sot nhom sau (vd '½ tab' khong vang)."""
    return any(ch.isnumeric() for ch in text or "")


# ------------------------------------------------------------------ FIXH-S (G3g G-4 / G-5)
# G-4: luat S CHI duoc THAY khi ngon ngu trang CO TU DIEN (valid_word biet en/fr/vi).
# Moi ngon ngu khac (de es it pt nl ... ru, '', 'auto', ma la) -> CHI TO VANG:
# khong co tu dien thi khong biet chu OCR goc ('Hirn', 'Lösung', 'riñón') la tu
# that hay khong, VLM co the doi tu DUNG thanh tu sai ('Hirn'->'Him').
DICT_LANGS = ("en", "fr", "vi")

# Chu cai (NFD: chu ASCII + dau ket hop cho phep) cua tung ngon ngu co tu dien.
# Token chua chu cai NGOAI bang chu cua ngon ngu trang (vd 'Lösung', 'riñón'
# tren trang 'en') la tu cua ngon ngu khac -> khong thay (G-4 o cap TU).
_ALPHA_MARKS = {
    "en": frozenset(),
    "fr": frozenset("\u0300\u0301\u0302\u0308\u0327"),  # à é â ë ç
    "vi": frozenset("\u0300\u0301\u0302\u0303\u0306\u0309\u031b\u0323"),  # huyen sac mu nga trang hoi moc nang
}
_ALPHA_EXTRA = {"en": frozenset(), "fr": frozenset("œŒæÆ"), "vi": frozenset("đĐ")}

# G-5: ho chu (script) cua ngon ngu trang.
_CYR_LANGS = ("ru", "uk", "bg", "sr", "mk", "be", "kk", "ky", "mn", "tg")
_GREEK_LANGS = ("el",)
_LATIN_LANGS = (
    "en", "fr", "vi", "de", "es", "it", "pt", "nl", "pl", "cs", "sk", "sl", "hr", "bs", "ro", "hu", "tr",
    "az", "sv", "da", "no", "nb", "nn", "fi", "et", "lv", "lt", "id", "ms", "tl", "fil", "sq", "ca", "eu",
    "gl", "ga", "cy", "is", "mt", "la", "sw", "af", "eo", "lb", "fy", "gd", "ht", "haw", "mi", "sm",
    "so", "su", "jv", "uz", "yo", "zu", "xh", "ha", "ig", "st", "sn", "ny", "co", "ceb", "hmn", "ku",
)
# Chu "Latin la" de nham (homoglyph): i khong cham, s dai, j khong cham, chu
# click |/!, khoi IPA, phonetic extensions, fullwidth, letterlike (K Kelvin, Å
# angstrom, ℓ), toan hoc 𝐚.
_ODD_LATIN = frozenset("\u0131\u017f\u0237\u01c0\u01c1\u01c2\u01c3")
_TR_DOTLESS = ("tr", "az")

# FIXI-S (G3h H-7): chu Hy Lap HOA giong het chu Latin (Α Β Ε Ζ Η Ι Κ Μ Ν Ο Ρ Τ Υ Χ)
# va omicron thuong 'ο' - khong dung lam ky hieu y khoa (nhin khong phan biet duoc
# voi chu Latin) -> tren trang Latin la homoglyph, LUON vang (ca khi dung rieng).
_GREEK_LOOKALIKE = frozenset("\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f"
                             "\u03a1\u03a4\u03a5\u03a7\u03bf")
# FIXI-S (G3h H-8): ky tu so dang chu (U+2150-218F Number Forms: so La Ma ⅰ ⅴ ⅹ ⅼ ⅽ
# ⅾ ⅿ Ⅿ, phan so ⅓ ⅛ ...; moi ky tu category Nl/No) - isalpha() = False nen truoc
# day bi bo qua ('ⅿg' = homoglyph cua 'mg'). Mien: chi so tren/duoi va phan so
# Latin-1 (¹ ² ³ ¼ ½ ¾, U+2070-209F: 'kg/m²', 'CO₂', 'mL·min⁻¹') - ky hieu chuan
# trong sach y khoa, khong giong chu cai nao (Q90 van bat khi conf < 90).
_NUMFORM_OK = frozenset("\u00b9\u00b2\u00b3\u00bc\u00bd\u00be")


def _numform(ch):
    """FIXI-S (H-8): True khi ``ch`` la ky tu so dang chu / Number Forms (lop 'N')."""
    o = ord(ch)
    if 0x2150 <= o <= 0x218F:
        return True
    if ch in _NUMFORM_OK or 0x2070 <= o <= 0x209F:
        return False
    return unicodedata.category(ch) in ("Nl", "No")


# ------------------------------------------------------------------ FIXJ-S (G3i H-7, I-3 / I-4)
# I-3a: Enclosed Alphanumerics (U+2460-24FF) + Enclosed Alphanumeric Supplement
# (U+1F100-1F1FF): chu cai khoanh/ngoac/vuong ('ⓜg', '⒨g', '🄼g', chi bao vung
# 🇲) = homoglyph chu Latin -> lop 'O' (LUON vang, khong thay); so khoanh (①, ⑴,
# ⒈, ⓫) -> lop 'N' nhu Number Forms.
def _enclosed(ch):
    o = ord(ch)
    return 0x2460 <= o <= 0x24FF or 0x1F100 <= o <= 0x1F1FF


# I-3b: bang TU LAP (khong co confusables.txt cua Unicode offline tren may build -
# da tim toan he thong 2026-11-27, khong co): chu Latin Extended-A/B nhin giong
# l / I / i / o / 1 ma KHONG thuoc chinh ta chuan cua ngon ngu nao trong
# _LATIN_LANGS (truoc day roi vao dai U+00C0-024F nen bi coi la Latin 'L' sach).
# Tham chieu hinh dang: Unicode confusables (UTS #39) liet ke Ɩ->l, ƚ->l, Ɨ->I/ł,
# ȴ->l, ǀ->l; IPA/Latin Ext-C/D/E (ɩ ɪ ʟ ɫ ꞁ ...) da la 'O' qua dai IPA/ten LATIN.
# Gia tri = chu "xuong" (skeleton) dung khi so DON VI (_is_unit_tok).
_LOOKALIKE_LATIN = {
    "\u0196": "l",  # Ɩ LATIN CAPITAL LETTER IOTA
    "\u0197": "I",  # Ɨ LATIN CAPITAL LETTER I WITH STROKE
    "\u019a": "l",  # ƚ LATIN SMALL LETTER L WITH BAR
    "\u0234": "l",  # ȴ LATIN SMALL LETTER L WITH CURL
    "\u0140": "l", "\u013f": "L",  # ŀ Ŀ (chi hop le o trang 'ca': l·l)
    "\u0132": "IJ", "\u0133": "ij",  # Ĳ ĳ (chi hop le o trang 'nl')
    "\u0149": "n",  # ŉ (da bi Unicode loai bo)
    "\u01c4": "DZ", "\u01c5": "Dz", "\u01c6": "dz", "\u01c7": "LJ", "\u01c8": "Lj", "\u01c9": "lj",
    "\u01ca": "NJ", "\u01cb": "Nj", "\u01cc": "nj", "\u01f1": "DZ", "\u01f2": "Dz", "\u01f3": "dz",
}
_LOOKALIKE_OK_LANGS = {"\u0140": ("ca",), "\u013f": ("ca",), "\u0132": ("nl",), "\u0133": ("nl",)}

# I-3c: ky tu VO HINH / dinh dang (category Cf: ZWSP U+200B, ZWNJ U+200C, ZWJ
# U+200D, LRM/RLM, soft hyphen U+00AD, WORD JOINER U+2060, BOM U+FEFF ...) trong
# token = chu nhin thay khac chu that ('m\u200bg' trong nhu 'mg') -> LUON vang,
# khong bao gio thay. Ngoai le DUY NHAT (chinh ta that, khong phai homoglyph):
# ZWNJ/ZWJ o trang chu A Rap/Ba Tu/An Do (fa: 'می\u200cخواهم'), ZWSP o trang
# Thai/Khmer/Lao/Myanmar/Tang (ZWSP la dau tach tu).
_CF_OK = {
    "\u200c": ("fa", "ar", "ur", "ps", "ku", "sd", "ug", "hi", "bn", "mr", "ne", "sa", "gu", "pa", "or",
               "ta", "te", "kn", "ml", "si", "as"),
    "\u200d": ("fa", "ar", "ur", "ps", "ku", "sd", "ug", "hi", "bn", "mr", "ne", "sa", "gu", "pa", "or",
               "ta", "te", "kn", "ml", "si", "as"),
    "\u200b": ("th", "km", "lo", "my", "bo", "dz"),
}


def _invisible(ch, fam=None):
    """FIXJ-S (I-3c): True khi ``ch`` la ky tu vo hinh/dinh dang (Cf) dang ngo."""
    if unicodedata.category(ch) != "Cf":
        return False
    return fam not in _CF_OK.get(ch, ())


def _skeleton(tok):
    """FIXJ-S: 'xuong' cua token de so don vi: bo ky tu Cf, chu khoanh/ngoac ->
    chu thuong (NFKC, bo ngoac/cham), chu Latin la trong _LOOKALIKE_LATIN -> chu
    ASCII. 'm<ZWSP>g' -> 'mg', '⒨g' -> 'mg', 'mƚ' -> 'ml'."""
    out = []
    for ch in tok or "":
        if unicodedata.category(ch) == "Cf":
            continue
        if _enclosed(ch):
            out.append(unicodedata.normalize("NFKC", ch).strip("().,"))
        else:
            out.append(_LOOKALIKE_LATIN.get(ch, ch))
    return "".join(out)


def _letter_class(ch, fam):
    """'L' Latin thuong, 'O' Latin la/homoglyph, 'C' Cyrillic, 'G' Hy Lap,
    'K' Han/kana/hangul, 'X' he chu khac (Armenian, Cherokee, Coptic ...)."""
    o = ord(ch)
    if o < 128 or ch == "\u00b5":  # ASCII, dau micro Latin-1 (µg)
        return "L"
    if ch in _ODD_LATIN:
        return "L" if (ch == "\u0131" and fam in _TR_DOTLESS) else "O"
    if ch in _LOOKALIKE_LATIN:  # FIXJ-S (I-3b): Ɩ ƚ Ɨ ȴ ŀ ĳ ǉ ...
        return "L" if fam in _LOOKALIKE_OK_LANGS.get(ch, ()) else "O"
    if _enclosed(ch):  # FIXJ-S (I-3a): ⓜ ⒨ 🄼 (isalpha() = False nhung van xu ly)
        return "N" if ch.isnumeric() else "O"
    if 0x00C0 <= o <= 0x024F or 0x1E00 <= o <= 0x1EFF or 0xFB00 <= o <= 0xFB06 or o in (0xAA, 0xBA):
        return "L"  # Latin-1 / Extended-A/B / Extended Additional (tieng Viet) / ligature ﬁ
    if has_cjk(ch):
        return "K"
    if 0xFF21 <= o <= 0xFF5A:
        return "K" if fam in CJK_LANGS else "O"  # chu Latin fullwidth: binh thuong o trang CJK
    try:
        nm = unicodedata.name(ch)
    except ValueError:
        return "X"
    if nm.startswith("CYRILLIC"):
        return "C"
    if nm.startswith("GREEK") or ch == "\u2126":  # ca Ω (OHM SIGN)
        return "G"
    if "LATIN" in nm or 0x2100 <= o <= 0x214F or 0x1D400 <= o <= 0x1D7FF or 0x0250 <= o <= 0x02AF \
            or 0x1D00 <= o <= 0x1DBF:
        return "O"
    return "X"


def script_flag(tok, src_lang=None):
    """FIXH-S (G3g G-5): token chu Latin chua ky tu NGOAI ASCII/Latin mo rong
    (homoglyph Cyrillic а о е, Hy Lap ο α, ı khong cham, fullwidth, 𝐚 ...) - tuc
    PHA nhieu he chu hoac ky tu la he chu so voi ngon ngu trang -> LUON to vang
    (ca Chuan lan Ky nhat, moi ngon ngu). Khong doi chu.

    - Trang CJK: chi bat token pha chu Latin voi Cyrillic/Hy Lap/he chu khac
      (chu Han/kana va chu Latin fullwidth la binh thuong; '阿司匹林mg' khong vang).
    - Trang Cyrillic/Hy Lap: bat token pha Latin voi chu cua trang ('аspirin' ok
      o trang en nhung 'тaблетка' pha Latin o trang ru -> vang).
    - Trang Latin (ke ca ''/'auto'): bat Latin la ('O') o bat ky dau, Latin pha
      he chu khac; trang Latin DA BIET: ca token toan Cyrillic / he chu khac (tru
      Hy Lap dung rieng - α β γ la ky hieu y khoa thuong gap).
    Chu Viet co dau hop le (Latin Extended Additional) khong bi anh huong.

    FIXI-S (G3h H-7/H-8): ky tu so dang chu (Number Forms U+2150-218F, Nl/No -
    'ⅿg', 'Ⅿ', '⅓') pha chu Latin -> vang o MOI trang; tren trang Latin da biet
    them: Number Forms dung rieng, token >= 2 chu Hy Lap ('ΒΜΙ' = BMI viet bang
    chu Hy Lap), chu Hy Lap giong het Latin ('Β', 'Ο', 'ο'). Van mien: 1 chu
    Hy Lap ky hieu dung rieng (α, β, Δ, Ω) va so tren/duoi (m², CO₂)."""
    core = unicodedata.normalize("NFC", str(tok or ""))
    fam = lang_family(src_lang)
    cls = set()
    greek_n, greek_look = 0, False
    always = False  # FIXJ-S (I-3): homoglyph "luon vang" o MOI trang
    for ch in core:
        if _invisible(ch, fam):
            cls.add("Z")  # FIXJ-S (I-3c): ZWSP / ZWJ / soft hyphen / BOM ... trong token
            always = True
        elif _enclosed(ch) or (ch in _LOOKALIKE_LATIN and fam not in _LOOKALIKE_OK_LANGS.get(ch, ())):
            c = _letter_class(ch, fam)  # FIXJ-S (I-3a/b): 'O' (ⓜ ⒨ Ɩ ƚ) hoac 'N' (① ⑴)
            cls.add(c)
            always = always or c == "O"
        elif ch.isalpha():
            c = _letter_class(ch, fam)
            cls.add(c)
            if c == "G":
                greek_n += 1
                greek_look = greek_look or ch in _GREEK_LOOKALIKE
        elif _numform(ch):
            cls.add("N")  # FIXI-S (H-8): 'ⅿg', 'Ⅿ', '⅓', '①' ...
    if not cls:
        return False
    if always:
        return True
    latin = "L" in cls or "O" in cls
    foreign = bool(cls & {"C", "G", "X"})
    if fam in CJK_LANGS:
        # So La Ma / Number Forms dung rieng ('第Ⅳ期') la binh thuong o trang CJK;
        # pha voi chu Latin ('ⅿg') -> vang.
        return latin and (foreign or "N" in cls)
    if "O" in cls:
        return True
    if latin and (foreign or "N" in cls):
        return True
    if fam in _CYR_LANGS or fam in _GREEK_LANGS:
        return False
    if fam in _LATIN_LANGS:
        # FIXI-S (G3h H-7/H-8): trang Latin DA BIET - moi token chua ky tu ngoai
        # Latin/Latin mo rong -> vang: Cyrillic / he chu khac, Number Forms (ke ca
        # dung rieng), chu Hy Lap >= 2 chu ('ΒΜΙ', 'ΤΒ', 'αβ') hoac chu Hy Lap giong
        # het Latin ('Β', 'ο'). Chi mien: 1 chu Hy Lap ky hieu dung rieng (α β γ δ
        # μ κ χ Δ Σ Ω, ke ca kem so/dau: 'α1', 'β2', 'Δ').
        return bool(cls & {"C", "X", "N"}) or greek_n >= 2 or greek_look
    return False


# ------------------------------------------------------------------ FIXJ-S (G3i H-7, I-4)
# Giam vang THUA cho ky hieu y sinh hop le - CHI khi do tin cay >= 90 (Q90 van bat
# khi < 90) va CHI o cap TO VANG: replace_ok / decide_tokens 'safe' van dung
# script_flag nghiem (khong bao gio thay cac token nay; mu-don vi van la don vi).
#  - phan so Number Forms (⅐-⅞, ↉) va so khoanh ①-⑳ DUNG RIENG (ca token chi la
#    1 ky tu, sau khi bo dau cau): '1⅓', '①②', 'ⅿ', 'Ⅱ', '⑴' van vang;
#  - mu Hy Lap U+03BC lam TIEN TO DON VI (μg μmol μL μm μU μIU μEq, ke ca '5μg',
#    'μg/kg/min'): moi 'μ' phai dung dau 1 phan don vi; con lai sach;
#  - 1 chu Hy Lap THUONG (khong giong Latin) la THANH PHAN NOI GACH / CUOI cua
#    thuat ngu y sinh: 'TNF-α', 'IL-1β', 'γ-GT', 'β-blocker', 'α-amylase', 'PGF2-α'.
#    Phan con lai CHI chu/so ASCII. 'ΒΜΙ', 'ΤΒ', 'αspirin', 'NF-κB', 'α-β' van vang.
_BENIGN_SINGLE = frozenset([chr(c) for c in range(0x2150, 0x215F)] + ["\u2189"]
                           + [chr(c) for c in range(0x2460, 0x2474)])
_MU_BASES = frozenset(("g", "mol", "l", "m", "u", "iu", "eq", "osm", "sv", "gy", "ci", "s", "v", "w", "a"))
_GREEK_TERM_OK = frozenset("αβγδεζηθκλμξπστφχψω")
_HYPHENS = "-\u2010\u2011"


def script_benign(tok, src_lang=None):
    """FIXJ-S (I-4): token bi script_flag nhung la ky hieu y sinh hop le (xem tren)."""
    core = unicodedata.normalize("NFC", str(tok or "")).strip(_PUNCT_STRIP)
    if not core:
        return False
    if len(core) == 1 and core in _BENIGN_SINGLE:
        return True
    if "\u03bc" in core:
        rep = core.replace("\u03bc", "\u00b5")
        if script_flag(rep, src_lang):
            return False
        for part in _UNIT_SPLIT.split(rep):
            if "\u00b5" not in part:
                continue
            m = re.fullmatch(r"[0-9.,]*\u00b5([A-Za-z]+)", part)
            if not m or m.group(1).lower() not in _MU_BASES:
                return False
        return True
    segs = re.split("[" + _HYPHENS + "]", core)
    if len(segs) < 2 or not all(segs):
        return False
    greek = [ch for ch in core if ch.isalpha() and _letter_class(ch, lang_family(src_lang)) == "G"]
    if len(greek) != 1 or greek[0] not in _GREEK_TERM_OK:
        return False
    if not any(ch.isascii() and ch.isalpha() for ch in core):
        return False
    for sg in segs:
        if greek[0] in sg:
            if not re.fullmatch("[0-9]*" + greek[0] + "[0-9]*", sg):
                return False
        elif not (sg.isascii() and sg.isalnum()):
            return False
    return True


def script_yellow(tok, src_lang=None, conf=None):
    """FIXJ-S: quyet dinh TO VANG theo he chu (Chuan + Ky nhat): script_flag, tru
    ky hieu y sinh hop le (script_benign) khi conf >= 90. conf None -> nghiem."""
    if not script_flag(tok, src_lang):
        return False
    try:
        ok_conf = conf is not None and float(conf) >= FLAG_CONF_Q90
    except (TypeError, ValueError):
        ok_conf = False
    return not (ok_conf and script_benign(tok, src_lang))


# FIXJ-S2 (2026-11-28, coordinator quyet dinh 2): Tesseract THAT 'ASCII hoa' chu
# Hy Lap trong thuat ngu y sinh VOI DO TIN CAY CAO (do that FIXJ-S probe_real_ocr:
# 'TNF-α'->'TNF-a' 95.6, 'γ-GT'->'y-GT' 92.6, 'β-blocker'->'B-blocker' 89.1) -> khong
# luat nao to vang -> doi nghia IM LANG. Luat: token DUNG MAU thuat ngu y sinh co
# chu Hy Lap ma cho chu Hy Lap lai la 1 chu ASCII 'giong' (α->a, β->b/B/ß, γ->y/Y/g,
# δ->d, ε->e, κ->k/K, μ->u, ω->w; dang (2) them β->f, so 1->l/I) -> LUON VANG (Chuan + Ky nhat), KHONG BAO GIO thay
# tu dong (replace_ok chan ca hai chieu). Bang (nguon: danh phap HGNC/UniProt va
# MeSH - ten chuan cua cac protein/enzyme/thuoc nay viet bang chu Hy Lap; xem
# REPORT_FIXJ_S2.md muc 2):
#  (1) <tien to>-<[so]chu[so]>: TNF-α/β, LT-α/β, IL-1α/β, IFN-α/β/γ/ε/κ/ω,
#      TGF-α/β(1-3), HIF-1α/2α/3α/1β, PPAR-α/β/γ/δ, ER-α/β, ERR-α/γ, RAR/RXR/ROR/LXR/
#      TR-α/β/γ, PKC-α/β/γ/δ/ε, GSK-3α/β, PGC-1α/β, PDGFR-α/β, PDGF-α/β (chu thuong:
#      'PDGF-A/-B' HOA la chuoi that), IKK-α/β/γ, PLC-β/γ/δ/ε, MIP-1α/β, HNF-1α/1β/4α,
#      C/EBP-α/β/δ, AMPK-α/β/γ, PGF2-α, hCG-β, FSH/LH/TSH-β, TCR-αβ/γδ; NF-κB.
#  (2) <chu[so]>-<goc tu y sinh>: β-blocker/-lactam/-agonist/-adrenergic/-carotene/
#      -thalassemia/-oxidation/-amyloid/-catenin/-HCG/-hemolytic, α-amylase/
#      -fetoprotein/-tocopherol/-synuclein/-glucosidase/-helix/-ketoglutarate/
#      a1-antitrypsin, γ-GT/-globulin/-aminobutyric/-glutamyl, δ-aminolevulinic,
#      μ/κ/δ-opioid ... (+ goc tieng Phap: bloquant, lactamine, mimétique, ...).
# KHONG vang: 'B-cell', 'T-cell', 'B-lymphocyte', 'D-dimer', 'L-dopa', 'D-glucose',
# 'C-reactive', 'X-ray', 'IL-17B', 'IL-6', 'PDGF-B', 'GABA-B', 'a-t-il' (fr), 'beta-blocker'
# (goc tu khong nam trong bang / chu khong phai chu Hy Lap ASCII hoa).
_GA_ALPHA, _GA_BETA, _GA_GAMMA = ("a",), ("b", "B", "\u00df"), ("y", "Y", "g")
_GA_DELTA, _GA_EPS, _GA_KAPPA, _GA_OMEGA = ("d",), ("e",), ("k", "K"), ("w",)
_GA_ABG = _GA_ALPHA + _GA_BETA + _GA_GAMMA
_GA_PREFIX = {
    "TNF": _GA_ALPHA + _GA_BETA, "LT": _GA_ALPHA + _GA_BETA,
    "IFN": _GA_ABG + _GA_EPS + _GA_KAPPA + _GA_OMEGA, "TGF": _GA_ALPHA + _GA_BETA,
    "PPAR": _GA_ABG + _GA_DELTA, "ER": _GA_ALPHA + _GA_BETA, "ERR": _GA_ALPHA + _GA_GAMMA,
    "RAR": _GA_ABG, "RXR": _GA_ABG, "ROR": _GA_ABG, "LXR": _GA_ALPHA + _GA_BETA, "TR": _GA_ALPHA + _GA_BETA,
    "PKC": _GA_ABG + _GA_DELTA + _GA_EPS, "PDGFR": _GA_ALPHA + _GA_BETA, "PDGF": ("a", "b"),
    "IKK": _GA_ABG, "PLC": _GA_BETA + _GA_GAMMA + _GA_DELTA + _GA_EPS, "C/EBP": _GA_ALPHA + _GA_BETA + _GA_DELTA,
    "AMPK": _GA_ABG, "IKB": _GA_ALPHA + _GA_BETA + _GA_EPS, "PGF2": _GA_ALPHA, "HCG": _GA_BETA, "FSH": _GA_BETA, "LH": _GA_BETA, "TSH": _GA_BETA,
}
# tien to + SO bat buoc truoc chu Hy Lap ('IL-1β' -> 'IL-1B'; 'IL-17B' la IL-17B that -> khong)
_GA_PREFIX_NUM = {
    "IL": {"1": _GA_ALPHA + _GA_BETA}, "HIF": {"1": _GA_ALPHA + _GA_BETA, "2": _GA_ALPHA, "3": _GA_ALPHA},
    "GSK": {"3": _GA_ALPHA + _GA_BETA}, "PGC": {"1": _GA_ALPHA + _GA_BETA}, "MIP": {"1": _GA_ALPHA + _GA_BETA},
    "HNF": {"1": _GA_ALPHA + _GA_BETA, "4": _GA_ALPHA},
}
_GA_TWO = {"TCR": ("ab", "aB", "a\u00df", "yd", "Yd", "gd"), "NF": ("kB", "KB", "kb")}
# FIXL-S (G3k P14): IκB (chat uc che NF-κB, NFKBIA) - OCR doi κ -> 'k'/'K': 'IkB', 'IkB-a' (IκB-α),
# 'IkBa', 'IKB-a', 'lkB' (I doc thanh l). Ban than 'IkB' DA la chu Hy Lap bi ASCII hoa -> vang.
# 'IKB'/'Ikb' (IN HOA / Viet Hoa) khong dung rieng: trung muc tu dien de 'ikb' (fp_measure FIXL-S) -> chi dang
# co gach 'IKB-a' (tien to _GA_PREFIX).
_GA_IKB = frozenset(("IkB", "lkB", "lKB"))
_GA_NOHYPHEN = frozenset(("TNFa", "TNFb", "IFNa", "IFNb", "IFNg", "IFNy", "TGFb", "TGFb1", "HIF1a",
                          "PGC1a", "PPARg", "PPARy", "PPARa", "PPARd", "NFkB", "PGF2a", "IL1a", "IL1b",
                          "IkBa", "IkBb", "IkBe", "IKBa", "IKBb", "IkBz"))
# 'f' = β doc nham (do that Times New Roman, run_probe FIXJ-S2: 'β2-agonist' -> 'f2-agonist')
_GA_WORD_LETTERS = frozenset(("a", "b", "B", "\u00df", "f", "y", "Y", "g", "d", "k", "K", "u"))
_GA_WORD_STEMS = (
    "block", "bloqu", "lactam", "agonis", "antagonis", "adrenerg", "adrénerg", "adrenocept", "mimet", "mimét",
    "sympathomim", "carot", "thalass", "oxidation", "oxydation", "amyloid", "amyloïd", "catenin", "caténin",
    "hemoly", "haemoly", "hémoly", "amylase", "fetoprot", "foetoprot", "fœtoprot", "tocopher", "synuclein",
    "glucosidase", "galactosidase", "glucuronidase", "mannosidase", "helix", "hélice", "ketoglutar",
    "cétoglutar", "antitrypsin", "macroglobulin", "microglobulin", "globulin", "aminobutyr", "glutamyl",
    "aminolevulin", "aminolévulin", "hydroxybutyr", "linolen", "linolén", "lipoic", "lipoïq", "methyldopa",
    "méthyldopa", "endorphin", "interferon", "interféron", "lipoprot", "opioid", "opioïd", "secretase",
    "sécrétase", "tubulin", "glucan", "receptor", "récept", "recept", "sitoster",
    # FIXK-S (G3j F5): goc thieu trong bang FIXJ-S2 - ten chuan co chu Hy Lap (UniProt / IUPAC steroid):
    # β-globin/α-globin (HBB/HBA1), 5α-reductase (SRD5A1), 17β-estradiol, 11β-hydroxylase (CYP11B1),
    # 11β-/17β-hydroxysteroid dehydrogenase, β-arrestin (ARRB1), α-actinin (ACTN1), α-L-iduronidase
    # (IDUA), (1→3)-β-D-glucan; de: α-Rezeptor, β-Rezeptorenblocker, β-Adrenozeptor, 5α-Reduktase,
    # 17β-Östradiol; it: β-bloccante; fr: 5α-réductase, 17β-œstradiol / oestradiol.
    "globin", "reductase", "réductase", "reduktase", "estradiol", "oestradiol", "œstradiol", "östradiol",
    "hydroxylase", "hydroxysteroid", "arrestin", "actinin", "iduronidase", "rezept", "blocc", "adrenozept",
    # FIXL-S (G3k P14): β-sheet / β-pleated sheet (de β-Faltblatt, fr feuillet β), de β-Laktam(ase)
    # (G3k: 'B-Laktam' sot), it β-lattamico; de β-Karotin, hämolytisch, Galaktosidase/Glukosidase/
    # Glukuronidase; α-actin (ACTA1/ACTB 'actin' - goc chung voi actinin), α-MSH (dang EXACT ben duoi),
    # α-/β-defensin, α-crystallin, α-gliadin, β-tryptase, β-alanine, β-lipotropin, α-keto acid.
    "sheet", "pleated", "faltblatt", "feuillet", "laktam", "lattam", "karotin", "hämoly", "haemoly",
    "galaktosidase", "glukosidase", "glukuronidase", "actin", "defensin", "crystallin", "gliadin", "tryptase",
    "alanin", "lipotrop", "keto",
)
# FIXL-S (G3k): goc CHI di voi 1 chu Hy Lap nhat dinh - κ-light chain ('k-light') (chuoi nhe kappa);
# 'a-light' / 'B-light' khong phai thuat ngu -> khong vang.
_GA_WORD_STEMS_BY_LETTER = {"light": ("k", "K")}
# 'gt'/'ggt' = γ-GT, 'hcg' = β-hCG; FIXK-S: 'sma' = α-SMA (α-smooth muscle actin, ACTA2), 'gpi' = β2-GPI
# (β2-glycoprotein I, APOH), 'hsd' = 11β-/17β-HSD, 'dht' = 5α-DHT
_GA_WORD_EXACT = frozenset(("gt", "ggt", "hcg", "sma", "gpi", "hsd", "dht",
                            # FIXL-S: α-MSH (melanocortin), α-gal / β-gal (galactose-α-1,3 / lacZ)
                            "msh", "gal"))
# FIXK-S (G3j F5 c): MOI loai gach noi (gach thuong, U+2010 hyphen, U+2011 non-breaking, U+2012 figure
# dash, U+2013 en-dash, U+2014 em-dash, U+2212 dau tru, U+FE63, U+FF0D) -> '-'.
_GA_DASHES = str.maketrans({ch: "-" for ch in "\u2010\u2011\u2012\u2013\u2014\u2212\ufe63\uff0d"})
# FIXK-S (G3j F5 b): dang SO + chu Hy Lap ('5α-reductase', '17β-estradiol', '11β-hydroxylase') -
# chi α/β (ten steroid IUPAC: 5α, 17β, 11β, 3β ...).
_GA_NUM_LETTERS = frozenset(("a", "b", "B", "\u00df"))
# FIXK-S: '5a'/'17b' DUNG RIENG chi vang khi tu KE TIEP la goc steroid/enzym ('5a reductase');
# '5a' / 'Fig. 17b' / 'muc 3b' (danh so) khong vang.
_GA_STEROID_NEXT = ("reductase", "réductase", "reduktase", "estradiol", "oestradiol", "œstradiol", "östradiol",
                    "hydroxylase", "hydroxysteroid", "hsd", "dht", "dihydrotestosteron")
# FIXK-S (G3j F8): ngoai le bao nham - 'f-block' / 'd-block' (khoi bang tuan hoan), 'Y1-receptor' ..
# 'Y6-receptor' (thu the neuropeptide Y, NPY1R-NPY6R). Chi dung dang nay; 'f-blocker', 'B-block',
# 'Y-receptor' (khong so) VAN vang.
_GA_FD_BLOCK = frozenset(("block", "blocks"))
_GA_Y_RECEPTOR = ("receptor", "récept", "recept", "rezept")


def _ga_seg(seg, letters):
    """'[so]chu[so]' voi chu thuoc ``letters`` (chu Hy Lap ASCII hoa)."""
    m = re.fullmatch(r"([0-9]*)(\D)([0-9]*)", seg)
    return bool(m) and m.group(2) in letters


def _ga_pair(segs, i):
    """Doan ``segs[i]`` + doan ke tiep co la thuat ngu y sinh co chu Hy Lap bi ASCII hoa."""
    head, nxt = segs[i], segs[i + 1]
    if not head or not nxt:
        return False
    hu = head.upper()
    # (1) tien to y sinh - [so]chu[so]
    if hu in _GA_TWO and nxt in _GA_TWO[hu]:
        return True
    if hu in _GA_PREFIX and head in (hu, "hCG") and _ga_seg(nxt, _GA_PREFIX[hu]):
        return True
    if head in _GA_PREFIX_NUM:
        m = re.fullmatch(r"([0-9]+)(\D)", nxt)
        if m and m.group(2) in _GA_PREFIX_NUM[head].get(m.group(1), ()):
            return True
    # (2) [so]chu Hy Lap ASCII hoa[so] - goc tu y sinh ('B-blocker', 'a1-antitrypsin', 'y-GT',
    # FIXK-S: '5a-reductase', '17b-estradiol'); so sau chu co the bi doc thanh l/I ('α1-antitrypsin' ->
    # 'al-antitrypsin', Times New Roman that).
    m = re.fullmatch(r"([0-9]*)(\D)([0-9lI]*)", head)
    if not m or m.group(2) not in _GA_WORD_LETTERS:
        return False
    if m.group(1) and m.group(2) not in _GA_NUM_LETTERS:
        return False
    # FIXK-S (G3j F5): bo qua doan 'D'/'L' (dong phan: 'β-D-glucan', 'α-L-iduronidase') va doan so
    # ('α-1-antitrypsin') giua chu Hy Lap va goc tu.
    j = i + 1
    while j + 1 < len(segs) and (segs[j] in ("D", "L") or re.fullmatch(r"[0-9][0-9,]*", segs[j])):
        j += 1  # 'β-D-glucan', 'α-L-iduronidase', 'α-1-antitrypsin', 'β-1,3-D-glucan'
    word = segs[j].lower()
    for stem, lets in _GA_WORD_STEMS_BY_LETTER.items():
        if word.startswith(stem) and m.group(2) in lets and not m.group(1):
            return True  # FIXL-S: 'k-light' (κ-light chain)
    if m.group(2) in ("f", "g") and word.startswith("actin") and not word.startswith("actinin"):
        return False  # FIXL-S: 'f-actin' / 'g-actin' (F-/G-actin viet thuong) - khong phai chu Hy Lap
    if m.group(2) == "d" and (word.startswith("alanin") or word == "gal"):
        return False  # FIXL-S: 'd-alanine' / 'd-gal' (dong phan D viet thuong)
    if m.group(2) in ("f", "d") and word in _GA_FD_BLOCK:
        return False  # F8: 'f-block' / 'd-block'
    if m.group(2) == "Y" and m.group(3) and word.startswith(_GA_Y_RECEPTOR):
        return False  # F8: 'Y1-receptor' (thu the neuropeptide Y)
    return word in _GA_WORD_EXACT or word.rstrip("0123456789") in _GA_WORD_EXACT \
        or (len(word) >= 4 and word.startswith(_GA_WORD_STEMS))  # 'hsd2' = 11β-HSD2


# PREP-6b (1.6.8, B1 Lens tren PC 2026-12-03): 8 cho Hy Lap -> Latin KHONG vang tren sach that
# (G2 p5 'B1'/'B2' = β1/β2 canh 'chuỗi'; G5 p1 'RFce' = RFcε, 'œ,B và y' = α,β và γ; G5 p2 'TGFB' = TGFβ,
# 'y globulin' = γ globulin). Luat CHI TO VANG (khong doan, khong thay chu).
_GL_CHAIN = ("chuỗi", "chain", "chains", "chaîne", "chaînes", "kette", "ketten", "subunit", "subunits",
             "receptor", "receptors", "thụ", "integrin", "integrins")
_GL_CHAIN_TOK = re.compile(r"(?:[Bßy][0-9]{0,2}|a[0-9]{1,2}|y[0-9]{0,2}|Y[0-9]{1,2})")
_GL_FC = re.compile(r"(?:R?Fc[eyaE]R?[I1l]{0,3}|FcR[eyaE][I1l]{0,3})")  # PHAI co chu giong Hy Lap ("FcR" khong vang)
_GL_SPACE_LETTERS = frozenset(("y", "Y", "B", "\u00df"))


def greek_lookalike_ctx_flag(tok, prev_toks=(), next_tok=None):
    """PREP-6b: token Latin co HINH chu Hy Lap trong ngu canh y sinh -> True (TO VANG, khong thay).
    (a) tien to + chu dinh lien, ca chu HOA: 'TGFB', 'TNFB', 'IFNY' (bo sung _GA_NOHYPHEN chi co chu thuong);
    (b) thu the Fc: 'RFce', 'FceRI', 'FcRy', 'Fcy' (ε/γ/α);
    (c) 'B1','B2','B','y1','a2' dung RIENG khi 4 tu truoc co 'chuỗi'/'chain'/'receptor'/'thụ (thể)';
    (d) 'y'/'Y'/'B'/'ß' dung rieng ngay truoc goc tu y sinh ('y globulin', 'B receptor');
    (e) 'y' (thuong) dung rieng khi 4 tu truoc co chu Hy Lap/œ/ß ('œ,B và y'); 'Y' hoa = tyrosine -> khong."""
    core = unicodedata.normalize("NFC", str(tok or "")).strip(_PUNCT_STRIP).translate(_GA_DASHES)
    if not core:
        return False
    # (a)
    m = re.fullmatch(r"([A-Z]{2,5})([A-Za-z\u00df])([0-9]{0,2})", core)
    _nxg = unicodedata.normalize("NFC", str(next_tok or "")).strip(_PUNCT_STRIP).lower()
    if m and m.group(2).isupper() and (m.group(3) or _nxg.startswith(("gene", "gen"))):
        m = None  # ky hieu GEN viet hoa ('TGFB1', 'PLCG2', 'IFNG gene' - Roitt) la dung -> khong vang
    if m and m.group(1) in _GA_PREFIX and m.group(1) not in ("ER", "TR", "LH", "LT") \
            and m.group(2) in _GA_PREFIX[m.group(1)]:
        # chi chu CO HINH giong Hy Lap (B/ß=β, Y/y=γ, K=κ, a/e/d...): 'G' hoa KHONG giong γ -> 'PPARG',
        # 'IFNG' la ky hieu gen that (test_fixk F5-NEG) -> khong vang
        return True
    # (b)
    if _GL_FC.fullmatch(core):
        return True
    prev = [unicodedata.normalize("NFC", str(x or "")).strip(_PUNCT_STRIP).lower() for x in list(prev_toks)[-4:]]
    # (c)
    if _GL_CHAIN_TOK.fullmatch(core):
        # chu tran ('B', 'y') chi canh 'chuỗi'/'chain' (Roitt: 'receptor B', 'B cells' la ten that);
        # co so ('B1', 'a2', 'y1') thi them receptor/integrin. Khong bao gio truoc 'cell(s)'/'lympho'.
        _bare = not re.search(r"[0-9]", core)
        _nx0 = unicodedata.normalize("NFC", str(next_tok or "")).strip(_PUNCT_STRIP).lower()
        if not _nx0.startswith(("cell", "lympho")):
            if any(p.startswith(_GL_CHAIN[:7]) for p in prev if p):  # chuỗi/chain/kette: moi dang
                return True
            # receptor/subunit/integrin: CHI co so 1-2 (β1/β2 integrin; 'B7' (CD80) la ten that, Roitt)
            if not _bare and re.fullmatch(r"\D[12]", core) and any(p.startswith(_GL_CHAIN) for p in prev if p):
                return True
    nx = unicodedata.normalize("NFC", str(next_tok or "")).strip(_PUNCT_STRIP).lower()
    # (d)
    if core in _GL_SPACE_LETTERS and len(nx) >= 4 and (nx.startswith(_GA_WORD_STEMS) or nx in _GA_WORD_EXACT):
        return True
    # (e)
    if core == "y":  # 'Y' hoa = tyrosine ('ITAM Y Y', 'a Y shape') -> khong
        win = " ".join(unicodedata.normalize("NFC", str(x or "")) for x in list(prev_toks)[-4:])
        if re.search(r"[\u03b1-\u03c9\u0153\u00df]", win) and not re.search(r"[\u03b3]", win):
            return True
    return False


def greek_ascii_flag(tok, next_tok=None):
    """FIXJ-S2: token la thuat ngu y sinh co chu Hy Lap da bi OCR doi thanh chu ASCII
    giong ('TNF-a', 'IL-1B', 'y-GT', 'B-blocker', 'NF-kB', 'ß-lactam') -> True (TO
    VANG, khong bao gio thay). Xem bang _GA_* ngay tren.

    FIXK-S (G3j F5): xet MOI doan cua token ghep - tach o MOI loai gach noi (- ‐ ‑ ‒ – — −)
    va o '/', thu MOI cap doan ke nhau ('anti-TNF-a', 'TNF-a-induced', 'TNF-a/IL-6',
    'IL-1B/IL-6', 'pro-IL-1B', 'NF-kB-dependent', 'B-D-glucan', 'a-1-antitrypsin'); dang so
    dung truoc ('5a-reductase', '17b-estradiol', '11B-hydroxylase'). ``next_tok``: tu ke tiep
    cung dong - '5a'/'17b' dung rieng chi vang khi tu do la goc steroid ('5a reductase')."""
    core = unicodedata.normalize("NFC", str(tok or "")).strip(_PUNCT_STRIP).translate(_GA_DASHES)
    if not core:
        return False
    if next_tok is not None and re.fullmatch(r"[0-9]+[abB\u00df]", core):
        nx = unicodedata.normalize("NFC", str(next_tok or "")).strip(_PUNCT_STRIP).lower()
        if nx.startswith(_GA_STEROID_NEXT):
            return True
    # 'C/EBP-a' la 1 tien to co '/': giu nguyen truoc khi tach theo '/'
    for part in core.replace("C/EBP", "C\x00EBP").split("/"):
        part = part.replace("\x00", "/")
        segs = part.split("-")
        if any(sg in _GA_NOHYPHEN or sg in _GA_IKB for sg in segs):
            return True
        for i in range(len(segs) - 1):
            if _ga_pair(segs, i):
                return True
    return False


# FIXK-S (G3j F6, coordinator): lan chu-so trong so lieu / don vi 'rn' thay 'm'. Do that (FIXK-S
# probe_f6_real, Tesseract 5.3.4 + 5.5.4, Arial/Times/DejaVu): 'rng/kg', 'rnmol/L', 'rncg', '0.5rng'
# doc ra conf 91-93 -> truoc day KHONG vang (Q90 chi bat conf < 90). Luat: VANG o Chuan + Ky nhat bat ke
# conf, KHONG BAO GIO thay.
#  (a) chuoi so co chu O/o/l/I lan vao ('1O', '5O0', 'l0', 'O.5', '1.O', 'l5') - tru khi chuoi dinh sau
#      mot chu cai (ky hieu hoa hoc / ma: 'CO2', 'SpO2', 'H2O2', 'ISO9001') hoac la 'O2'/'O3'/'I2' dung rieng.
#  (b) mot phan don vi co 'rn' (chu thuong) ma doi 'rn'->'m' ra don vi y khoa ('rng', 'rnL', 'rnmol',
#      'rncg', 'rnEq', 'IU/rnL', '0.5rng', 'rnin', 'rnrnHg', 'nrnol').
#  (c) NGU CANH LIEU (so dung truoc / token bat dau bang so / token co phan don vi that): mot phan la
#      don vi doc nham 'e'<-'c' / 'q'<-'g' trong danh sach _DC_CTX_UNITS ('25 meg' = mcg, 'mg/kq' = mg/kg)
#      - do that scan Arial: 'meg' conf 87.1/87.6 KHONG vang, 'mg/kq' conf 34-37 (probe_f6_real T/scan).
_DC_RUN = re.compile(r"[0-9OoIl]+(?:[.,][0-9OoIl]+)*")
# FIXL-S (G3k P15): truoc day mien '[OI][0-9]' (moi chu O/I + 1 so) -> 'I0', 'I5', 'O5' lot. Nay CHI mien dung
# 3 ky hieu hoa hoc dung rieng: O2 (oxy), O3 (ozon), I2 (iod).
_DC_CHEM_OK = frozenset(("O2", "O3", "I2"))
# tu THAT co 'rn' ma doi 'rn'->'m' ra don vi ('urn' -> 'um'): do tren 267.088 tu dien (fp_measure.py)
_DC_RN_WORDS = frozenset(("urn", "urns"))
# (c) danh sach CO DINH (do tren tu dien: doi 'e'->'c' tong quat lam vang 'em' tieng Viet ('5 em'), 'el',
# 'ce' -> khong dung luat tong quat): mcg->'meg'/'mcq'/'rneg', kg->'kq', mg->'mq'/'rnq', µg->'uq'/'µq', ng->'nq'.
# FIXL-S (G3k P15): + 'pq' (pg/mL -> 'pq/mL').
_DC_CTX_UNITS = frozenset(("meg", "megs", "rneg", "mcq", "kq", "mq", "rnq", "uq", "\u00b5q", "\u03bcq", "nq", "pq",
                           "mEg",  # FIXL-S: 'mEq' doc 'mEg' (do that DejaVu: 'Na 140 mEg/I')
                           # FIXN (G3l M-3, do that Courier New sach: '25 µg' -> '25 pg' conf 94.1 / 95.4,
                           # KHONG vang -> sai lieu x10^6 ngam): 'pg' sau so / trong token co so -> LUON vang
                           # (Chuan + Ky nhat), khong bao gio thay. Gia: vang them 'pg/mL' (BNP, PTH), 'MCH 30 pg'.
                           # KHONG them 'ng' / 'pmol' (don vi that rat hay gap: ng/mL, FT4 pmol/L -> vang nham
                           # nhieu) va 'fg' (khong co bang chung OCR doc µ thanh f).
                           "pg"))
# FIXL-S (G3k P16): vang nham da biet - so khoi dong vi phong xa iod ('131I' = iod-131, '123I', '125I', '124I')
# va kieu huyet thanh E. coli ('O157:H7', 'O104:H4', 'O26:H11', 'O157:NM').
_DC_ISOTOPE_I = frozenset(("123I", "124I", "125I", "131I"))
_DC_SEROTYPE = re.compile(r"O[0-9]{1,3}:(?:[HK][0-9]{1,2}|NM|H-)")
# FIXL-S (G3k P15/coordinator): don vi co chu 'I' (i hoa) thay 'l'/'L' ('mg/dI', 'mI', 'mEq/I', 'µI', 'mmoI') hoac
# 'l' thay 'I' ('lU/mL', 'mlU', 'Ul'). So khop PHAN BIET HOA THUONG voi dang chuan duoi day ('MI', 'CI', 'pI' khong
# khop -> khong vang). 'l'/'L' dung rieng: 'mEq/I' chi vang khi token co phan don vi khac.
_DC_IL_CANON = frozenset((
    "mL", "ml", "dL", "dl", "cL", "cl", "L", "l", "\u00b5L", "\u03bcL", "uL", "\u00b5l", "\u03bcl", "ul", "nL", "nl",
    "mcL", "mcl", "fL", "IU", "mIU", "kIU", "\u00b5IU", "\u03bcIU", "uIU", "MIU", "UI", "mUI", "kUI",
    "mol", "mmol", "\u00b5mol", "\u03bcmol", "umol", "nmol", "pmol", "fmol", "mcmol", "mosmol", "kcal", "cal",
))
# FIXL-S: duong dung co 'l' thay 'I' ('lV' = IV, 'lM' = IM). Khong gom 'IO' ('lO' la doi chung am FIXK-S).
_DC_ROUTE_I = frozenset(("IV", "IM", "IU", "ID", "IT", "IN", "IA", "IP", "IVP", "IVPB", "IVI"))
# FIXL-S (G3k P15, coordinator): S/s/B/Z/G lan trong so ('S00' = 500, '1S0' = 150, '2S' = 25, 'B0' = 80,
# 'Z0' = 20, 'G0' = 60) - CHI khi co ngu canh lieu (don vi dinh lien hoac tu ke tiep la don vi / 'dose' /
# 'lieu') de khong vang nham ma/ky hieu. Mien: vitamin B1-B12, tieng tim/phan thuy S1-S4, do G1-G4,
# HLA-B27 ... (chu dau + 1-2 chu so khac 0).
_DC_S_RUN = re.compile(r"[0-9SsBZGOoIl]+(?:[.,][0-9SsBZGOoIl]+)*")  # ca '2SO' (= 250)
_DC_S_CODE_OK = re.compile(r"[BSGZ][1-9][0-9]?")
# FIXL-S (g): don vi lieu chuan (phan biet hoa thuong) cho 'l g' / 'I mg' / 'O mL'.
_DC_DOSE_UNITS = frozenset(("mg", "g", "kg", "mcg", "\u00b5g", "\u03bcg", "ug", "ng", "ml", "mL", "dl", "dL", "L",
                            "IU", "U", "mmol", "mEq", "units", "mg/kg", "mL/kg", "mcg/kg"))
_DC_DOSE_WORDS = frozenset(("dose", "doses", "dosis", "dosen", "dosage", "posologie", "liều", "lieu", "dosi",
                            "tab", "tabs", "viên", "vien"))


def _dc_unit_part(p):
    """Mot phan token (da bo so dau) la don vi: chu thuong trong _UNIT_LIKE / dang 'rn' / I-l doc nham."""
    if not p:
        return False
    return p.lower() in _UNIT_LIKE or p.replace("rn", "m").lower() in _UNIT_LIKE or p in _DC_CTX_UNITS \
        or _dc_il_part(p) or p in _DC_IL_CANON


def _dc_il_part(p):
    """'mI' / 'dI' / 'mmoI' / 'lU' / 'mlU' / 'Ul' (I<->l trong don vi). 'I' dung rieng -> 'bare'."""
    if not p or p in _DC_IL_CANON:
        return False
    if "I" in p:
        for v in (p.replace("I", "l"), p.replace("I", "L")):
            if v in _DC_IL_CANON:
                return "bare" if v in ("l", "L") else True
    if "l" in p and "IU" in p.replace("l", "I") and p.replace("l", "I") in _DC_IL_CANON:
        return True  # 'lU', 'mlU', 'klU' ('Ul' = muc tu dien 'ul' viet hoa -> khong; 'UI' fr bi bo, ghi gioi han)
    return False


def digit_confusable_flag(tok, prev_tok=None, next_tok=None):
    """FIXK-S (G3j F6): True -> TO VANG (khong doi chu). Xem chu thich ngay tren.

    (c) ``prev_tok`` la so (hoac token bat dau bang so / co phan don vi that): mot phan thuoc
    _DC_CTX_UNITS ('25 meg' = mcg doc nham, do that Arial scan conf 87.1/87.6 KHONG vang;
    'mg/kq', '5 kq').

    FIXL-S (G3k P15/P16): ``next_tok`` = tu ke tiep cung dong (ngu canh lieu cho luat S/B/Z/G va
    de giu vang '5l mg' khi mien '5l' = 5 lit); (d) don vi I<->l ('mg/dI', 'mI', 'lU/mL', 'mEq/I');
    (e) duong dung 'lV'/'lM'; (f) S/s/B/Z/G lan trong so co ngu canh lieu ('S00 mg', '2S mg', '1S0mg').
    Mien: '131I' (iod-131), 'O157:H7', '5l'/'150lb' (lit/pound dinh so) khi tu ke tiep KHONG la don vi."""
    core = unicodedata.normalize("NFC", str(tok or "")).strip(_PUNCT_STRIP)
    if not core:
        return False
    nx = unicodedata.normalize("NFC", str(next_tok or "")).strip(_PUNCT_STRIP)
    nx_first = _UNIT_SPLIT.split(nx)[0].lstrip("0123456789.,") if nx else ""
    next_unit = bool(nx) and _dc_unit_part(nx_first)  # tu ke tiep la don vi ('5l mg')
    next_dose = next_unit or nx.lower() in _DC_DOSE_WORDS  # ... hoac tu chi lieu ('S00 dose', '2S lieu')
    if core in _DC_ISOTOPE_I or _DC_SEROTYPE.fullmatch(core):
        return False  # FIXL-S (G3k P16): '131I', 'O157:H7'
    for m in _DC_RUN.finditer(core):
        run = m.group(0)
        if not any(ch in "OoIl" for ch in run):
            continue
        if m.start() and core[m.start() - 1].isalpha():
            continue  # 'CO2', 'H2O2', 'SpO2', 'HbA1c'
        if not any("0" <= ch <= "9" for ch in run):
            # FIXL-S (G3k P15): 'O.l' = 0.1 (khong co chu so nao) - chi khi co dau thap phan va chuoi la CA token
            # (hoac phan sau la don vi); 'lO' / 'Ol' / 'Io' (khong dau thap phan) van khong bat (doi chung FIXK-S).
            if re.search(r"[.,]", run) and (m.end() == len(core) or _dc_unit_part(core[m.end():])):
                return True
            continue
        if run in _DC_CHEM_OK and (m.end() == len(core) or not core[m.end()].isalnum()):
            continue  # 'O2', 'O3', 'I2' (oxy / ozon / iod)
        # FIXL-S (G3k P16): chu O/I/l CHI o CUOI chuoi so va phan con lai cua token tu do la don vi chuan
        # ('5l' = 5 lit, '150lb', '2lb') -> khong vang; NHUNG neu tu ke tiep la don vi ('5l mg' = 51 mg?) thi
        # giu vang (an toan). 'I' khong phai don vi ('131I' xu ly rieng ben tren).
        k = len(run.rstrip("OoIl"))
        tail = core[m.start() + k:]
        if any("0" <= ch <= "9" for ch in run[:k]) and run[:k][-1:].isdigit() and not next_unit \
                and _UNIT_SPLIT.split(tail)[0] in ("l", "lb", "lbs") and not run[:k].count(".") > 1:
            continue
        return True
    parts = [x.lstrip("0123456789.,") for x in _UNIT_SPLIT.split(core)]
    for p in parts:
        if "rn" in p and p.lower() not in _DC_RN_WORDS and p.replace("rn", "m").lower() in _UNIT_LIKE:
            return True
    # (d) FIXL-S: don vi I<->l
    nonempty = [p for p in parts if p]
    for p in nonempty:
        il = _dc_il_part(p)
        if il is True:
            return True
        if il == "bare" and len(nonempty) > 1 and any(q.lower() in _UNIT_LIKE or q in _DC_CTX_UNITS for q in nonempty if q != p):
            return True  # 'mEq/I', 'mmol/I', 'g/I'
    # (e) FIXL-S: duong dung 'lV' / 'lM' / 'lU'
    if "l" in core and core.replace("l", "I") in _DC_ROUTE_I:
        return True
    # (g) FIXL-S (do that probe_l_real, Times scan: 'Give 1 g' -> 'Give l g'): 'l' / 'I' / 'O' DUNG RIENG
    # ngay truoc don vi lieu chuan -> so 1/0 doc nham.
    if core in ("l", "I", "O") and nx in _DC_DOSE_UNITS:
        return True
    # (h) FIXL-S (do that probe_l_real, Times/Courier: 'insulin 10 IU' -> '10 1U', '5000 IU/mL' -> '5000 1U/mL',
    # 'IV' -> '1V'): '1U' / '1V' (I doc thanh 1) khi tu TRUOC la so hoac don vi ('1 g 1V').
    pv = str(prev_tok or "").strip(_PUNCT_STRIP)
    if re.fullmatch(r"1[UV](?:/\S*)?", core) and pv and (has_num(pv) or _dc_unit_part(pv)):
        return True
    # ngu canh lieu: so dung truoc, token bat dau bang so, hoac token co mot phan la don vi that ('mg/kq')
    after_num = ("0" <= core[0] <= "9") or has_num(str(prev_tok or "").strip(_PUNCT_STRIP)) \
        or (len(parts) > 1 and any(x.lower() in _UNIT_LIKE for x in parts))
    # chu THUONG dung nhu viet ('Meg' / 'MEG' = ten / magnetoencephalography -> khong)
    if after_num and any(x in _DC_CTX_UNITS for x in parts):
        return True
    # (f) FIXL-S: S/s/B/Z/G lan trong so + ngu canh lieu
    for m in _DC_S_RUN.finditer(core):
        run = m.group(0)
        if not any(ch.isdigit() for ch in run) or not any(ch in "SsBZG" for ch in run):
            continue
        if m.start() and core[m.start() - 1].isalpha():
            continue  # ma dinh sau chu ('HbS0', 'Na2SO4')
        if run[0].isalpha() and len(run) > 1 and run[1].isalpha():
            continue  # 2 chu dau ('SO4' sulfat, 'SO2', 'BO3', 'Il5') - khong phai so
        if _DC_S_CODE_OK.fullmatch(run) or (m.start() >= 2 and core[m.start() - 1] in "-/"
                                             and core[m.start() - 2].isalpha()):
            continue  # 'B12', 'S1', 'G3'; ma sau 'chu-': 'HLA-B27', 'HLA-B5701', 'IL-17B', 'CYP-2S'
        rest = core[m.end():].lstrip("-\u2013/\u00b7")  # FIXL-S: '2S-mg' (do that Times scan, conf 80-82)
        rest0 = _UNIT_SPLIT.split(rest)[0] if rest else ""
        if rest0 and rest0[0].isalpha() and not _dc_unit_part(rest0):
            continue  # 'G6PD', '1st', '2nd' (chu dinh sau khong phai don vi)
        if (rest0 and _dc_unit_part(rest0)) or next_dose:
            return True
    return False


# FIXQ (user 18:58 "BAT BUOC phai boi vang de tim thay"; 19:13 vang thua KHONG tinh la loi): loi NGAM con lai do
# that (G3l m-5, FIXL-S muc 4, FIXQ probe_q_real) -> LUON VANG o Chuan + Ky nhat, KHONG BAO GIO thay:
#  (1) don vi lieu DUNG MA KHONG CO SO ngay truoc ('150 mg and mg at night' = 25 mg mat so, Arial/Courier scan);
#      mien: so dung truoc / token dinh so, trong ngoac ('(mg)' tieu de cot), sau gioi tu 'in/per/en/par/bang/theo'.
#  (2) V1..V6 trong ngu canh LIEU (Times scan 'Give 1 g IV' -> 'g V1 now'): tu truoc la don vi lieu / dong tu
#      dung thuoc, hoac tu sau la 'now/stat/push/bolus'. Chuyen dao ECG ('leads V1 to V4') khong khop.
#  (3) 'meg' / 'megs' / 'rneg' / 'mcq' (mcg doc nham) dung RIENG, khong can so (Chuan; tu dien co 'meg').
#  (4) 'Ul' / 'mUl' (UI tieng Phap doc nham) sau so hoac trong don vi ghep ('Ul/mL').
#  (5) 'ke' (kg doc nham) sau so / trong don vi ghep; token co '|' / '¦' ('give | tab' = 1 tab); ty le lap
#      '1: 1:1000' / ty le tach '1: 1000' (token 'so:' ma tu sau bat dau bang so).
#  (6) tieng Viet: cap dau DE NHAM ma ca hai deu la tu that, mot ben la thuat ngu y khoa (do that ho_vi_stain_200:
#      'phổi' -> 'phối' conf 96,9 KHONG vang o Chuan): 'phối' (tru 'phối hợp/trộn/...'), 'thủy'/'thùy' theo tu ke
#      tiep, 'phái' (phải), 'tỉnh/tính/đông mạch' (tĩnh/động mạch).
_FQ_DOSE_BARE = frozenset(("mg", "mcg", "\u00b5g", "\u03bcg", "ug", "g", "kg", "mL", "ml", "L", "IU", "UI", "U",
                           "mmol", "mEq", "ng", "%", "units", "unités"))
_FQ_PREP = frozenset(("in", "per", "en", "par", "bằng", "theo", "tính", "of", "as", "x", "\u00d7", "/", "or", "ou",
                      "hoặc", "và/hoặc",
                      # mao tu / chi dinh tu: 'the mL', 'le mg' = noi ve DON VI (khong phai lieu mat so)
                      "the", "a", "an", "this", "that", "each", "le", "la", "les", "un", "une", "des", "du", "ce",
                      "der", "die", "das", "den", "dem", "ein", "eine", "các", "những", "một", "đơn", "vị"))
_FQ_V = re.compile(r"V[1-6]")
_FQ_GIVE = frozenset(("give", "given", "inject", "injected", "administer", "administered", "infuse", "push", "tiêm",
                      "truyền", "dùng", "donner", "injecter", "administrer", "geben", "verabreichen"))
_FQ_V_NEXT = frozenset(("now", "stat", "push", "bolus", "infusion", "q4h", "q6h", "q8h", "q12h", "q24h", "daily",
                        "once", "twice", "ngay", "lập", "tức", "maintenant"))
_FQ_MEG = frozenset(("meg", "megs", "rneg", "mcq"))
_FQ_UL = frozenset(("Ul", "mUl", "kUl", "\u00b5Ul", "\u03bcUl", "UT", "Ut", "mUT"))
# 'ICD-10' / 'ICD10' / '{CD-10' / 'I¢D-10' / '160-10' (Courier) / 'CIM-10' (fr) / 'ICD-9'
_FQ_ICD = re.compile(r"(?:\S{0,2}D-|ICD|1[6G][0OD]-|CIM-?)(?:1[0O]|9)\b", re.I)
_FQ_DOTUNIT = re.compile(r"[0-9A-Za-z]\.(?:mg|mcg|g|kg|mL|ml|L|IU|U|mmol|mEq|kg|°C|°F|°|h|min)\b|"
                         r"\b(?:per|mg|mL|g)\.(?:kg|day|h|min|dose|m2)\b")
_FQ_SPLITDEC = re.compile(r"\d+[.,]")
_FQ_BARS = "|\u00a6"
_FQ_RATIO_HEAD = re.compile(r"\d+:")
_FQ_RATIO_NEXT = re.compile(r"\d")
_FQ_NUM = re.compile(r"\d+(?:[.,]\d+)?")
# chi tu chi THOI DIEM / DUONG DUNG ('25 at night', '25 orally'); KHONG gom lien tu ('ratio was 180 and')
_FQ_NUM_NEXT = frozenset(("at", "orally", "daily", "once", "twice", "every", "iv", "im", "po", "sc",
                          "nightly", "bid", "tid", "qid", "qd", "q8h", "q12h", "au", "vào", "mỗi", "uống", "tiêm"))
_FQ_NUM_PREV_OK = frozenset(("page", "pages", "p", "pp", "trang", "chapter", "chương", "fig", "figure", "hình",
                             "table", "bảng", "tableau", "step", "bước", "section", "mục", "level", "grade", "độ",
                             "stage", "giai", "type", "loại", "phase", "class", "lớp", "version", "box"))
_FQ_VI_PHOI_OK = frozenset(("hợp", "trộn", "cảnh", "màu", "giống", "ngẫu", "thuộc", "âm", "khí", "liệu"))
_FQ_VI_PHOI_PREV_OK = frozenset(("phân", "chi", "điều", "kết", "giao", "cung"))
_FQ_VI_THUY = frozenset(("tinh", "đậu", "ngân", "phân", "triều", "sản", "lợi", "điện", "quân", "thũng", "lực",
                         "văn", "tạ", "chung", "ngưu", "liệu", "tai", "trị"))
_FQ_VI_PHAI_OK_NEXT = frozenset(("đoàn", "nữ", "nam", "sinh", "viên", "cử", "mạnh", "yếu"))
_FQ_VI_PHAI_OK_PREV = frozenset(("trường", "đảng", "môn", "giáo", "tông"))
_FQ_VI_MACH = frozenset(("tỉnh", "tính", "đông", "đồng"))


def _fq_core(t):
    return unicodedata.normalize("NFC", str(t or "")).strip(_PUNCT_STRIP)


def fixq_flag(tok, prev_tok=None, next_tok=None, window=None):
    """FIXQ: True -> TO VANG (khong doi chu). Xem chu thich ngay tren (1)-(10). ``window``: toi da 6 token
    dung truoc (thu tu doc) - cho luat (8) ma ICD."""
    raw = unicodedata.normalize("NFC", str(tok or "")).strip()
    if not raw:
        return False
    # (5b) '|' / '¦' / '_' trong token ('mg_at')
    if any(ch in _FQ_BARS or ch == "_" for ch in raw):
        return True
    # (8) trong 6 token sau nhan 'ICD' ('{CD-10 110; 150.9, 024; 4;' = I10 I50.9 O24.4) moi token co chu so
    #     -> vang (ma ICD bi doc I->1 / O->0 / tach doi)
    if window and has_num(raw) and any(_FQ_ICD.search(str(x or "")) for x in window):
        return True
    # (9) dau '.' dinh giua so / chu va DON VI ('per.kg.', '10.mL/h', '38.5.°C', '5.mg/kg') va so thap phan bi
    #     tach ('TSH 2. 1 mIU/L' = 2.1)
    if _FQ_DOTUNIT.search(raw):
        return True
    if _FQ_SPLITDEC.fullmatch(raw) and _FQ_RATIO_NEXT.match(str(next_tok or "").strip()):
        return True
    core = _fq_core(raw)
    if not core:
        return False
    pv, nx = _fq_core(prev_tok), _fq_core(next_tok)
    pvl, nxl, cl = pv.lower(), nx.lower(), core.lower()
    parts = [x for x in _UNIT_SPLIT.split(core) if x]
    first = core.split("/")[0]  # don vi ghep bang '/' ('mg/kg'); 'L-dopa' / 'U-Bahn' khong phai don vi
    after_num = has_num(pv) or core[:1].isdigit()
    # (1) don vi lieu khong co so dung truoc
    if first in _FQ_DOSE_BARE and not after_num and not raw.startswith(("(", "[")) \
            and pvl not in _FQ_PREP and not pv.endswith(("(", "/", "x", "\u00d7")) \
            and not (len(pv) == 1 and pv.isascii() and pv.isalpha()):  # trang CJK: token tung ky tu 'm' 'g'
        return True
    # (2) V1-V6 o ngu canh lieu / duong dung
    if _FQ_V.fullmatch(core):
        pv_unit = pv in _DC_DOSE_UNITS or pvl in ("mg", "g", "kg", "mcg", "ml", "l", "iu", "u", "units", "mmol")
        if pv_unit or pvl in _FQ_GIVE or nxl in _FQ_V_NEXT:
            return True
    # (3) 'meg' dung rieng
    if core in _FQ_MEG:
        return True
    # (4) 'Ul' / 'UT' (UI fr / IU) sau so / trong don vi ghep
    if any(x.lstrip("0123456789.,") in _FQ_UL for x in parts) and (after_num or len(parts) > 1):
        return True
    # (10) 'J' dau tu thay 'l' ('Jeads' = leads): tu khong co trong tu dien, 'l'+phan con lai co
    if len(core) > 2 and core[0] == "J" and core[1:].isalpha() and core[1:].islower() \
            and not valid_word(core) and valid_word("l" + core[1:]):
        return True
    # (5a) 'ke' (kg) sau so / trong don vi ghep
    if any(x.lstrip("0123456789.,") == "ke" for x in parts) and (after_num or len(parts) > 1):
        return True
    # (5c) ty le lap / tach: '1:' + tu sau bat dau bang so ('1: 1:1000', '1: 1000')
    if _FQ_RATIO_HEAD.fullmatch(raw.rstrip(",;")) and _FQ_RATIO_NEXT.match(str(next_tok or "").strip()):
        return True
    # (7) SO TRAN ma tu sau la tu chi thoi diem / duong dung / lien tu (don vi bi MAT: Courier scan '25 mg at
    #     night' -> '25 at night'). Mien: so trang / hinh / bang / buoc dung truoc.
    if _FQ_NUM.fullmatch(core) and nxl in _FQ_NUM_NEXT and pvl not in _FQ_NUM_PREV_OK:
        return True
    # (6) tieng Viet: cap dau de nham co thuat ngu y khoa
    if cl == "phối" and nxl not in _FQ_VI_PHOI_OK and pvl not in _FQ_VI_PHOI_PREV_OK:
        return True
    if cl == "thủy" and nxl not in _FQ_VI_THUY:
        return True  # 'thùy' (thuy phoi) doc thanh 'thủy'
    if cl == "thùy" and nxl in _FQ_VI_THUY:
        return True  # 'thủy đậu' doc thanh 'thùy đậu'
    if cl == "phái" and nxl not in _FQ_VI_PHAI_OK_NEXT and pvl not in _FQ_VI_PHAI_OK_PREV:
        return True  # 'phải' (ben phai) doc thanh 'phái'
    if cl in _FQ_VI_MACH and nxl == "mạch":
        return True  # 'tĩnh mạch' / 'động mạch'
    if cl == "cần" and nxl == "nặng":
        return True  # 'cân nặng'
    return False


def _conf_num(c):
    """FIXK-S (G3j F7): conf -> so thuc HUU HAN; None / '' / chuoi / NaN / ±inf -> 0.0
    (= 'khong cham duoc' -> to vang, khong bao gio thay)."""
    try:
        c = float(c or 0)
    except (TypeError, ValueError):
        return 0.0
    return c if math.isfinite(c) else 0.0


def _in_alphabet(tok, lang):
    """FIXH-S (G-4 cap tu): moi chu cai cua ``tok`` thuoc bang chu cua ngon ngu
    co tu dien ``lang`` (en: a-z; fr: + à â ç é è ê ë î ï ô ù û ü ÿ œ æ; vi: + dau
    thanh/dau phu tieng Viet, đ). Sai -> tu cua ngon ngu khac -> khong thay."""
    marks = _ALPHA_MARKS.get(lang)
    if marks is None:
        return False
    extra = _ALPHA_EXTRA.get(lang, frozenset())
    for ch in unicodedata.normalize("NFC", tok or ""):
        if not ch.isalpha():
            continue
        if ch in extra or (ord(ch) < 128):
            continue
        d = unicodedata.normalize("NFD", ch)
        base = d[0].lower()
        if not (len(d) > 1 and all(m in marks for m in d[1:])):
            return False
        if not (base in "aeiouy" or (lang == "fr" and d[1:] == "\u0327" and base == "c")):
            return False  # dau chi tren nguyen am (ç cua fr); 'ñ' tren trang vi -> khong
    return True


def q90_flag(text, conf, threshold=FLAG_CONF_Q90):
    """Q90: tu co KY TU SO (has_num) ma do tin cay < 90 -> to vang (ca 2 muc)."""
    return has_num(text) and float(conf) < threshold


def _numish(tok):
    if not tok:
        return False
    core = tok.strip(_PUNCT_STRIP)
    return has_num(core) or any(ch in core for ch in "()[]=/×*+") or core in _UNITS


def x_flag(prev_tok, tok, next_tok):
    """'x'/'X' DUNG RIENG ma ben canh la so / don vi / ngoac / phep tinh -> nghi '×'."""
    core = (tok or "").strip("()[]{},;:«»")
    if core not in ("x", "X"):
        return False
    return _numish(prev_tok) or _numish(next_tok)


# 'x'/'X' DINH LIEN giua 2 chu so trong 1 tu ('5x10^9/L', '2x10', '(3x4)') -> nghi
# dau nhan '×' doc nham (G3b MINOR-3). Khong to: 'Xa', 'factor X' (khong co so
# hai ben), 'x2'/'10x' (chi 1 ben co so - de luat x_flag dung rieng xu ly theo tu
# ke ben). '0x1F' (hex) BI to vang: vo hai (chi to vang, khong doi chu), hiem
# trong sach y khoa.
_X_INWORD = re.compile(r"\d[xX]\d")


def x_inword_flag(tok):
    return bool(_X_INWORD.search(tok or ""))


def flag_standard(blocks, src_lang=None):
    """Ap Q90 + luat 'x' len cac tu (KHONG doi do tin cay, KHONG doi chu) ->
    danh sach chu can to vang them. Danh dau w['flag_q90'] / w['flag_x']."""
    out = []
    fam = lang_family(src_lang)
    flat = [w for b in blocks for w in (b.get("words") or []) if str(w.get("text", "")).strip()]
    for i, w in enumerate(flat):
        t = str(w.get("text", ""))
        c = _conf_num(w.get("conf", 0))  # FIXK-S (F7): NaN / inf / chuoi -> 0 -> vang
        if q90_flag(t, c):
            w["flag_q90"] = True
            out.append(t)
        elif c <= 0:
            # FIXJ-S (AUDIT, do that probe_real_ocr): tu co do tin cay 0 / khong co
            # (Tesseract khong cham duoc) truoc day KHONG vang o ca hai muc vi danh
            # sach vang cua ocr_engine chi lay 0 < conf < min_conf ('μg/kg' doc ra
            # 'pg/kg' conf 0 -> sai lieu x10^6 IM LANG). Nay -> LUON vang, khong doi chu.
            w["flag_conf0"] = True
            out.append(t)
        if script_yellow(t, src_lang, c):
            # FIXH-S (G3g G-5): homoglyph / pha he chu -> LUON vang (ca Chuan).
            # FIXJ-S (I-4): tru ky hieu y sinh hop le (μg, TNF-α, ⅓, ①) khi conf >= 90.
            w["flag_script"] = True
            if t not in out:
                out.append(t)
        next_t = str(flat[i + 1].get("text", "")) if i + 1 < len(flat) else ""
        if greek_ascii_flag(t, next_t):
            # FIXJ-S2: 'TNF-a' / 'y-GT' / 'B-blocker' (chu Hy Lap bi ASCII hoa, conf
            # cao) -> LUON vang, khong doi chu. FIXK-S (F5): ca dang ghep / so dung truoc.
            w["flag_greek"] = True
            if t not in out:
                out.append(t)
        if greek_lookalike_ctx_flag(t, [str(x.get("text", "")) for x in flat[max(0, i - 4):i]], next_t):
            w["flag_greek"] = True  # PREP-6b: Hy Lap -> Latin theo ngu canh (chi vang)
            if t not in out:
                out.append(t)
        prev_t = str(flat[i - 1].get("text", "")) if i > 0 else ""
        if digit_confusable_flag(t, prev_t, next_t):  # FIXL-S: + tu ke tiep (ngu canh lieu)
            # FIXK-S (G3j F6): '1O' / '5O0' / 'l0' / 'rng/kg' / 'rnL' -> LUON vang (moi conf), khong doi chu.
            w["flag_digit"] = True
            if t not in out:
                out.append(t)
        if fixq_flag(t, prev_t, next_t, [str(x.get("text", "")) for x in flat[max(0, i - 6):i]]):  # FIXQ: mat so / V1 lieu / meg / Ul / ke / '|' / ty le / dau tieng Viet
            w["flag_fixq"] = True
            if t not in out:
                out.append(t)
        xf = x_inword_flag(t)
        if not xf and fam not in CJK_LANGS:
            prev_t = str(flat[i - 1].get("text", "")) if i > 0 else ""
            next_t = str(flat[i + 1].get("text", "")) if i + 1 < len(flat) else ""
            xf = x_flag(prev_t, t, next_t)
        if xf:
            w["flag_x"] = True
            if t not in out:
                out.append(t)
    return out


# ------------------------------------------------------------------ dong OCR -> token
def build_lines(res, lang):
    """Chia tu cua trang OCR thanh "dong" de can voi VLM: MOI KHOI OCR = 1 dong
    (Latin: tung tu; CJK: tung ky tu). Do that (REPORT_OCRV): can theo dong van
    ban res['text'] (2 cot cua syn_twocol chung 1 dong) thi bo CHAM window_align
    can lech ca dong (do lech nay la cua bo cham, khong phai cua app); can theo
    khoi thi khop voi plans.py chia theo '\\n' (23 trang: S 4/0 vs 6/0 - khac
    nhau o cach chia, xem REPORT_OCRV muc 3). Tra (lines, "blocks"); lines = [[(tok, conf, ref, xflag)]],
    ref = (bi, wi) hoac (bi, wi, ci) voi CJK."""
    lines = []
    cjk = lang in CJK_LANGS
    for bi, b in enumerate(res.get("blocks") or []):
        ln = []
        for wi, w in enumerate(b.get("words") or []):
            t = str(w.get("text", ""))
            if not t.strip():
                continue
            c = _conf_num(w.get("conf", 0))  # FIXK-S (F7): NaN / inf -> 0
            t = _norm_tok(t)
            xf = bool(w.get("flag_x"))
            if cjk:
                ln.extend((ch, c, (bi, wi, ci), xf) for ci, ch in enumerate(t) if not ch.isspace())
            else:
                ln.append((t, c, (bi, wi), xf))
        if ln:
            lines.append(ln)
    return lines, "blocks"


def _base(x):
    return "".join(
        ch for ch in unicodedata.normalize("NFD", x or "") if unicodedata.category(ch) != "Mn"
    ).replace("đ", "d").replace("Đ", "D")


# Han / kana / hangul (ca dang nua do rong): KHONG BAO GIO thay, bat ke ngon ngu trang.
_CJK_RE = re.compile(
    r"[\u1100-\u11ff\u2e80-\u2fdf\u3040-\u30ff\u3100-\u318f\u31a0-\u31ff\u3400-\u4dbf"
    r"\u4e00-\u9fff\ua960-\ua97f\uac00-\ud7ff\uf900-\ufaff\uff66-\uff9f]|[\U00020000-\U0003134f]")
SIM_MIN = 0.5  # (G3b) luat do giong cu - FIXF-S2: KHONG con dung de quyet dinh thay (xem ocr_explained)


def has_cjk(s):
    return bool(_CJK_RE.search(s or ""))


def replace_ok(t, alt, lang, sent_start=True):
    """Luat S: chu VLM ``alt`` co duoc THAY chu OCR ``t`` (dang vang) khong.

    FIXG-S 2026-11-27 (NGUYEN TAC CHUNG, parent): CHI thay khi chu OCR goc
    KHONG phai tu hop le (valid_word: en_lexicon + word_lexicon EN_SHORT/
    FR_WORDS + am tiet tieng Viet vi_lexicon/vi_syllable). Them: KHONG BAO GIO
    thay ky hieu toan/so sanh (Sm) / ky hieu So khac nhau (so tren NFC), so La
    Ma, ky hieu hoa hoc/nguyen to, don vi S-5 (oz lb gr tsp tbsp Gy cGy mCi
    Bq mSv dram minim puff vial ...), tu tieng Viet nguy hiem (_VI_DANGER);
    so theo has_num (isnumeric: ca ½ Ⅳ 三).

    FIXH-S 2026-11-27 (G3g G-4/G-5, parent): CHI thay khi ngon ngu trang CO TU
    DIEN (DICT_LANGS en/fr/vi; ngon ngu khac / ''/'auto'/ma la -> chi to vang),
    moi chu cai cua ca hai thuoc bang chu cua ngon ngu do (_in_alphabet), va
    khong ben nao pha he chu / homoglyph (script_flag).

    Chi True khi TAT CA dung (FIXA 2026-11-26, G3b BLOCKER-1/V1/MINOR-4;
    FIXC 2026-11-26, G3c NEW-MAJOR-3):
      - ngon ngu trang Latin DA BIET (khong zh/ja/ko, khong ''/'auto');
      - ca hai KHONG chua ky tu Han/kana/hangul (bat ke ngon ngu trang);
      - ca hai KHONG chua chu so (lieu/so do/ma: chi to vang - 1 nguon VLM
        khong du de doi '25mg' thanh '2.5mg');
      - KHONG BAO GIO thay khi mot trong hai la DON VI / KY HIEU Y KHOA
        (mg mcg µg ug g kg mL L IU UI mmol mEq % ° va moi don vi trong
        _UNITS - ke ca token chi khac nhau o don vi: '25 µg' -> '25 mg'
        la sai lieu x1000; ke ca token DINH NGOAC: '(25 mg)' -> '(25 mcg)'
        cung bi chan - FIXD G3d NEW-MAJOR-5; FIXF-S G3e-M1: token co BAT KY
        PHAN nao la don vi khi tach theo / · . - ('mg/kg', 'mcg/kg/min',
        'mL/h', 'U/kg'), don vi ng/pg/nmol/U/units/mOsm..., ky tu U+3380-33FF);
      - FIXF-S G3e-M2: KHONG thay duong dung / viet tat 2-3 chu (IV IM PO PR SC
        SL OD OS ... va moi tu 2-3 chu VIET HOA) hay tu duong dung day du khac
        goc ('intramuscular' -> 'intravenous');
      - FIXF-S G3e-M3: KHONG thay khi mot ben la tu phu dinh (not/no/nor/never/
        without...) hoac cap doi nghia theo quy tac (_antonym_swap: tien to
        doi nghia, tien to/hau to phu dinh tran, goc tu doi nghia);
      - KHONG thay khi hai tu la cap DOI NGHIA (tien to/hau to doi nghia:
        hypo/hyper, brady/tachy, pre/post, in-/de-, micro/macro, anti/pro
        - phan con lai giong het) hoac cap nhin giong nguy hiem (ten thuoc
        hydroxyzine/hydralazine, Celebrex/Cerebyx, ...; tan suat bid/tid,
        qd/qid; phu dinh not/now, no/on): chi to vang, de user tu quyet;
      - chu VLM la 1 tu, khong dai bat thuong (LEN_GUARD);
      - FIXF-S2 (2026-11-27): khong phai cap tu y khoa nhin giong biet truoc
        (_CONFUSABLE_TERMS: ileum/ilium, ureter/urethra, thận/thân ...) va
        khong phai 2 TU THAT tieng Anh khac nhau (_both_en_words: stern/stem);
      - FIXF-S2: khac biet duoc giai thich HOAN TOAN bang nham lan OCR dien
        hinh (ocr_explained: I/l/1/|/i/!, c/e, c/o, u/v, rn/m, cl/d, vv/w,
        li/h, ri/n, rm/nn, roi/them . , - ', gach/'=' , token 1 ky tu x/×;
        dau thanh/dau phu va hoa/thuong mien phi), toi da 1/2/3 buoc theo
        do dai. Thay luat cu "do giong >= SIM_MIN" (cho ca 'hepatic' ->
        'gastric', 'liver' -> 'river', 'right' -> 'night', '+' -> '-').
    """
    if not alt or alt == t or not t:
        return False
    if lang in ("", "auto") or lang in CJK_LANGS or lang_family(lang) in CJK_LANGS:
        return False  # FIXG-S: ca 'ja-JP' / 'zh-TW' / 'ko-KR'
    fam = lang_family(lang)
    if fam not in DICT_LANGS:
        # FIXH-S (G3g G-4): ngon ngu KHONG co tu dien (de es it pt nl ru ..., ma
        # la) -> khong biet chu OCR goc co phai tu that -> CHI TO VANG, khong thay.
        return False
    if not (_in_alphabet(t, fam) and _in_alphabet(alt, fam)):
        # FIXH-S (G-4 cap tu): chu ngoai bang chu cua ngon ngu trang ('Lösung',
        # 'riñón' tren trang en) = tu cua ngon ngu khong co tu dien -> chi vang.
        return False
    if script_flag(t, fam) or script_flag(alt, fam):
        return False  # FIXH-S (G3g G-5): homoglyph / pha he chu -> chi vang
    if greek_ascii_flag(t) or greek_ascii_flag(alt):
        return False  # FIXJ-S2: 'TNF-a' <-> 'TNF-α' / 'B-blocker': chi vang, khong thay
    if digit_confusable_flag(t) or digit_confusable_flag(alt):
        return False  # FIXK-S (F6): '1O' <-> '10', 'rng' <-> 'mg': chi vang, khong thay
    if has_cjk(t) or has_cjk(alt):
        return False
    if has_num(t) or has_num(alt):
        return False  # FIXG-S (S-3): ca ½ ¼ Ⅳ 三 ... (isnumeric), khong chi isdigit
    # FIXG-S (G3f S-1): ky hieu toan / so sanh (Sm) hoac ky hieu So khac nhau
    # - so tren NFC (NFD tach '≠' thanh '=' + U+0338 roi _base bo dau gach).
    if _math_sym_block(t, alt):
        return False
    # FIXG-S (G3f S-4/S-5): so La Ma, ky hieu hoa hoc / nguyen to.
    if _roman_tok(t) or _roman_tok(alt) or _chem_tok(t) or _chem_tok(alt):
        return False
    if _is_unit_tok(t) or _is_unit_tok(alt):
        return False  # don vi lieu / ky hieu y khoa (ke ca don vi ghep mg/kg): chi to vang
    if _route_abbr(t) or _route_abbr(alt):
        return False  # FIXF-S (G3e-M2): duong dung / viet tat 2-3 chu: chi to vang
    # FIXG-S (G3f S-2, lop chieu sau): tu tieng Viet nguy hiem (phu dinh / so
    # dem / thoi diem dung thuoc / trai-phai / tang-giam ...) so tren NFC.
    if _vi_danger(t, alt):
        return False
    # FIXG-S (NGUYEN TAC CHUNG, parent 2026-11-27): CHI thay khi chu OCR goc
    # KHONG phai tu hop le (en/fr/vi). Chu OCR da la tu co nghia -> doi sang tu
    # khac (ke ca chi khac dau 'phối'->'phổi', hoa/thuong, dau cau) = 1 nguon VLM
    # khong du -> chi to vang, giu chu goc.
    if valid_word(t) and not _dehyphen_only(t, alt):
        return False
    # FIXI-S (G3h H-9): khong bien chu DUNG thanh chu sai ('Hirn'->'Him' tren trang
    # en). (a) Chu OCR VIET HOA GIUA CAU (ten rieng / danh tu tieng Duc) -> chi
    # vang; (b) chu OCR la tu hop le tieng Duc (app/de_lexicon, Tesseract deu)
    # -> chi vang, tren moi trang.
    if _mid_cap(t, alt, sent_start) or _de_word(t):
        return False
    a, b = _base(t).lower(), _base(alt).lower()
    if _negation_pair(a, b):
        return False  # FIXF-S (G3e-M3): tu phu dinh (not/nor/no/never...): chi to vang
    # FIXD (G3d NEW-MAJOR-5): strip dau cau hai dau TRUOC khi so doi nghia /
    # cap nguy hiem - '(hypokalemia' / '(bid' giu nguyen dau '(' thi tien to
    # doi nghia / tan suat khong khop. _antonym_swap/_dangerous_pair strip
    # lai ben trong (phong ve kep) nen so truc tiep cung an toan.
    if _antonym_swap(a, b):
        return False  # cap tien to doi nghia, phan con lai giong het
    if _dangerous_pair(a, b):
        return False  # ten thuoc nhin giong / tan suat / phu dinh: chi to vang
    if len(alt.split()) != 1:
        # VLM gop sang cum tu KE (vd 'crop' -> 'equation shown below. CrCl'):
        # thay se NHAN DOI chu cua khoi ben canh trong sach.
        return False
    if LEN_GUARD and len(alt) > LEN_GUARD[0] * len(t) + LEN_GUARD[1]:
        return False
    # FIXF-S2: cap tu y khoa nhin giong biet truoc (ileum/ilium, thận/thân...)
    # va cap 2 TU THAT tieng Anh (stern/stem): chi to vang.
    if _confusable_term(t, alt) or _both_en_words(a, b):
        return False
    # FIXF-S2: THAY chi khi khac biet duoc giai thich HOAN TOAN bang nham lan
    # OCR dien hinh (ocr_explained) - thay luat do giong >= SIM_MIN cu (cho
    # 'hepatic'->'gastric', 'liver'->'river', 'right'->'night', '+'->'-').
    return ocr_explained(a, b)


# ------------------------------------------------------------------ FIXC (G3c NEW-MAJOR-3)
# Don vi / ky hieu y khoa + cap doi nghia + cap nhin giong nguy hiem:
# KHONG BAO GIO duoc thay boi luat S (chi to vang). Danh sach cap nhin giong
# lay tu tan cong G3c (attack_rule_s.py) + cac cap ten thuoc nhin giong kieu
# ISMP (ten khac nhau nhung viet gan giong nhau): VLM co the dung hon OCR,
# nhung 1 nguon doc khong du de doi ten thuoc / lieu / chieu / tan suat.
_UNIT_LIKE = {u.lower() for u in _UNITS} | {
    # FIXF-S (G3e-M1): don vi y khoa ngoai _UNITS. So sanh chu thuong.
    "ug", "meq", "eq", "°", "°c", "°f", "℃", "℉",
    "ng", "pg", "fg", "nmol", "pmol", "fmol", "µmol", "μmol", "umol", "kmol",
    "u", "mu", "miu", "kiu", "ku", "unit", "units", "iu/ml",
    "mosm", "osm", "mosmol", "kpa", "pa", "cmh2o", "mmh2o", "atm", "bar",
    "µl", "μl", "ul", "nl", "cl", "mcl", "dal", "hl",
    "mcmol", "mcmg", "µm", "μm", "um", "nm",
    "hr", "hrs", "wk", "wks", "sec", "msec", "ms", "mo",
    "kj", "j", "w", "mw", "kw", "v", "mv", "hz", "khz", "mhz", "bpm",
    "gtt", "gtts", "drop", "drops", "tab", "tabs", "cap", "caps", "amp", "amps",
    "mm3", "cm3", "m2", "cc", "ppm", "ppb", "‰", "ω",
    # FIXG-S (G3f S-5): don vi la / xa tri / lieu dang dung
    "oz", "lb", "lbs", "gr", "grain", "grains", "tsp", "tsps", "tbsp", "tbsps", "dram", "drams",
    "dr", "minim", "minims", "floz", "fl", "pint", "pints", "pt", "qt", "quart", "gal", "gallon",
    "gy", "cgy", "mgy", "sv", "msv", "µsv", "μsv", "usv", "rad", "rem", "mrem",
    "ci", "mci", "µci", "μci", "uci", "bq", "kbq", "mbq", "gbq", "tbq",
    "puff", "puffs", "vial", "vials", "amp", "ampule", "ampules", "ampoule", "ampoules",
    "sachet", "sachets", "patch", "patches", "spray", "sprays", "lozenge", "lozenges",
    "suppository", "suppositories", "supp", "inh", "neb", "kcal", "mmhg", "cmh2o",
}

# FIXF-S (G3e-M1): token chua BAT KY phan nao la don vi khi tach theo / · . -
# (va ngoac, ^, *) -> la "token don vi" ('mg/kg', 'mcg/kg/min', 'mL/h', 'mg/dL',
# 'mEq/L', 'U/kg', 'mg/kg)'). Ky tu khoi CJK Compatibility U+3380-U+33FF
# (㎍ ㎎ ㎖ ㏄ ...) va µ/μ -> luon la don vi.
_UNIT_SPLIT = re.compile(r"[/·.\-()\[\]{}^*×]")


def _is_unit_char(ch):
    return "\u3380" <= ch <= "\u33ff" or ch in "µμ℃℉‰Ω"


# FIXF-S (G3e-M2): duong dung / mat / tai / viet tat lam sang 2-3 chu.
# Doi 1 chu = doi duong dung (IV->IM, PO->PR, SC->SL, OD->OS) -> chi to vang.
# _ROUTE_ABBR so CHU HOA (dang viet tat): IN/IT/AS/ID/AD cung la tu tieng Anh
# thuong ('in', 'it', 'as') nen chi chan khi viet hoa. _ROUTE_ABBR_LC: viet
# thuong cung chan (khong phai tu thuong: 'iv', 'po', 'p.o.').
_ROUTE_ABBR = {
    "IV", "IM", "PO", "PR", "SC", "SQ", "SL", "ID", "OD", "OS", "OU", "AD", "AS", "AU",
    "IT", "IN", "NG", "NGT", "IO", "IA", "IP", "TD", "TOP", "INH", "NEB", "ET", "GT",
    "PEG", "NJ", "OG", "IVP", "IVPB", "IVI", "SUBQ", "SUBCUT", "BUC", "VAG", "PV",
}
_ROUTE_ABBR_LC = {
    "iv", "im", "po", "pr", "sc", "sq", "sl", "od", "ou", "au", "ngt", "ivp", "ivpb",
    "subq", "subcut", "inh", "neb", "top", "pv",
}

# FIXF-S (G3e-M3): tu phu dinh - neu MOT trong hai la tu phu dinh va hai tu
# khac nhau -> khong thay ('not'->'nor'/'now'/'hot', 'no'->'on').
_NEGATION_WORDS = {
    "not", "no", "nor", "non", "never", "neither", "none", "nothing", "without",
    "cannot", "can't", "cant", "don't", "dont", "doesn't", "doesnt", "didn't", "didnt",
    "isn't", "isnt", "aren't", "arent", "wasn't", "wasnt", "won't", "wont",
    "shouldn't", "mustn't", "n't", "ne", "pas", "jamais", "nicht", "kein", "keine",
    "khong", "chua", "cam", "ko",
}

_FREQ_ABBR = {
    # tan suat dung thuoc (qd/bid/tid/qid/...): doi 1 chu la doi ca lieu trinh
    "qd", "bid", "tid", "qid", "qod", "qhs", "prn", "qam", "qpm", "qw", "qday",
    # FIXF-S: tu lich dung thuoc / thoi diem (doi 1 tu = doi lieu trinh):
    # 'twice'->'thrice', 'morning'->'evening', 'am'->'pm', 'nightly'->'daily'.
    "once", "twice", "thrice", "daily", "weekly", "monthly", "hourly", "nightly", "yearly",
    "biweekly", "fortnightly", "morning", "evening", "night", "noon", "midnight", "bedtime",
    "am", "pm", "stat", "hs", "ac", "pc", "q4h", "q6h", "q8h", "q12h", "q24h", "q2h", "q3h",
}

_DANGEROUS_PAIRS = {
    # ten thuoc nhin giong (chi 1 chieu cung du: frozenset khong co thu tu)
    frozenset({"hydroxyzine", "hydralazine"}),
    frozenset({"celebrex", "cerebyx"}),
    frozenset({"celexa", "celebrex"}),
    frozenset({"zyprexa", "zyrtec"}),
    frozenset({"lamictal", "lamisil"}),
    frozenset({"toradol", "tramadol"}),
    frozenset({"xanax", "zantac"}),
    frozenset({"clonidine", "klonopin"}),
    frozenset({"novolog", "novolin"}),
    frozenset({"humalog", "humulin"}),
    frozenset({"prednisone", "prednisolone"}),
    frozenset({"vinblastine", "vincristine"}),
    frozenset({"dopamine", "dobutamine"}),
    # co quan / chieu / phu dinh: 1 chu sai la sai ca nghia lam sang
    frozenset({"ileum", "ilium"}),
    frozenset({"left", "right"}),
    frozenset({"not", "now"}),
    frozenset({"no", "on"}),
    frozenset({"increase", "decrease"}),
    frozenset({"pre-op", "post-op"}),
}

# Cap tien to / goc tu DOI NGHIA. a bat dau bang p1, b bat dau bang p2 (hoac
# nguoc lai) va PHAN CON LAI giong nhau (bang nhau hoac do giong >= 0,7 de bat
# ca bien the Anh-Anh 'hypoglycemia'/'hyperglycaemia') -> chi to vang.
# FIXF-S (G3e-M3): mo rong THEO QUY TAC - moi cap tien to doi nghia y khoa
# (intra/extra, ipsi/contra, endo/exo, hyper/hypo/normo, brady/tachy/normo,
# ad/ab, af/ef, in/ex, sub/supra, mono/poly, uni/bi, dextro/levo ...) va cap
# goc tu doi nghia (pos/neg, max/min, high/low, anter/poster, proxim/dist,
# acute/chronic, benign/malignant, present/absent ...). Phan con lai rong
# cung tinh ('max'/'min', 'acute'/'chronic').
_ANTONYM_PREFIXES = (
    ("hypo", "hyper"), ("hypo", "normo"), ("hyper", "normo"), ("hypo", "eu"), ("hyper", "eu"),
    ("brady", "tachy"), ("brady", "normo"), ("tachy", "normo"), ("brady", "eu"), ("tachy", "eu"),
    ("pre", "post"), ("ante", "post"), ("in", "de"), ("in", "ex"), ("im", "ex"), ("in", "out"),
    ("micro", "macro"), ("anti", "pro"), ("intra", "extra"), ("intra", "inter"), ("inter", "extra"),
    ("ipsi", "contra"), ("endo", "exo"), ("endo", "ecto"), ("ad", "ab"), ("af", "ef"),
    ("sub", "supra"), ("infra", "supra"), ("sub", "super"), ("over", "under"), ("up", "down"),
    ("mono", "poly"), ("mono", "bi"), ("olig", "poly"), ("uni", "bi"), ("uni", "multi"),
    ("dextro", "levo"), ("dextro", "sinistro"), ("acid", "alkal"), ("vasodilat", "vasoconstrict"),
    ("dilat", "constrict"), ("inspir", "expir"), ("inhal", "exhal"), ("agon", "antagon"),
    ("sympath", "parasympath"), ("hyperton", "hypoton"),
    ("pos", "neg"), ("max", "min"), ("high", "low"), ("upper", "lower"), ("more", "less"),
    ("most", "least"), ("above", "below"), ("before", "after"), ("always", "never"),
    ("anter", "poster"), ("superi", "inferi"), ("proxim", "dist"), ("medi", "later"),
    ("dors", "ventr"), ("dors", "palm"), ("dors", "plant"), ("systol", "diastol"),
    ("arterial", "venous"), ("artery", "vein"), ("acute", "chronic"), ("benign", "malignant"),
    ("present", "absent"), ("presence", "absence"), ("sensitive", "resistant"),
    ("true", "false"), ("yes", "no"), ("on", "off"), ("open", "closed"), ("start", "stop"),
    ("allow", "forbid"), ("add", "omit"), ("include", "exclude"), ("left", "right"),
    ("female", "male"), ("woman", "man"), ("women", "men"), ("girl", "boy"), ("mother", "father"),
    ("adult", "child"), ("adult", "pediatric"), ("adult", "paediatric"), ("maternal", "paternal"),
    ("increase", "decrease"), ("rise", "fall"), ("gain", "loss"), ("excess", "deficiency"),
    ("excess", "deficit"), ("active", "passive"), ("central", "peripheral"),
    ("internal", "external"), ("superficial", "deep"), ("primary", "secondary"),
    ("wet", "dry"), ("hot", "cold"), ("warm", "cold"), ("fast", "slow"), ("full", "empty"),
    ("major", "minor"), ("strong", "weak"), ("safe", "toxic"), ("stable", "unstable"),
)

# Tien to PHU DINH "tran": mot ben = tien to + ben kia ('unsafe'/'safe',
# 'contraindicated'/'indicated', 'nontoxic'/'toxic', 'abnormal'/'normal',
# 'inactive'/'active', 'atypical'/'typical', 'female'/'male').
_NEG_PREFIXES = (
    "contra", "counter", "anti", "non", "un", "in", "im", "il", "ir", "ab", "an", "a",
    "de", "dis", "dys", "mal", "mis", "fe", "wo",
)
# Hau to phu dinh "tran": 'with'/'without', 'can'/'cannot', 'pain'/'painless'.
_NEG_SUFFIXES = ("less", "out", "not", "n't", "free")
_NEG_REST_MIN = 3  # phan con lai toi thieu (tranh 'a'+'n' = 'an')

# FIXF-S (G3e-M2, quy tac): TU duong dung viet day du. Hai tu bat dau bang hai
# goc duong dung KHAC nhau ('intramuscular'/'intravenous', 'oral'/'rectal',
# 'sublingual'/'subcutaneous') -> doi duong dung -> chi to vang.
_ROUTE_STEMS = (
    "intraven", "intramusc", "intraderm", "intrathec", "intraoss", "intraarter", "intra-arter",
    "intraperiton", "intravitre", "intranas", "intracardi", "intraartic", "intra-artic",
    "intravesic", "intracavern", "subcut", "subderm", "subling", "subconj", "epidur", "transderm",
    "transmucos", "oral", "rectal", "nasal", "vagin", "topic", "bucc", "inhal", "nebul",
    "ophthalm", "otic", "aural", "cutane", "parenter", "enteral",
)


def _rest_same(x, y):
    """Phan con lai sau tien to: bang nhau, hoac do giong >= 0,7 (bien the
    chinh ta Anh-Anh/Anh-My 'glycemia'/'glycaemia')."""
    x, y = x.lstrip("-"), y.lstrip("-")
    if x == y:
        return True
    if not x or not y:
        return False
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.7


def _is_unit_tok(tok):
    """True khi token la (hoac CHUA mot phan) don vi / ky hieu y khoa.

    FIXF-S (G3e-M1): tach theo / · . - (va ngoac, ^, *, ×) - BAT KY phan nao
    la don vi -> True ('mg/kg', 'mcg/kg/min', 'mL/h', 'U/kg', 'mg/kg)');
    ky tu khoi U+3380-U+33FF (㎍ ㎎ ...) hoac µ/μ/℃/‰ -> True."""
    raw = tok or ""
    if any(_is_unit_char(ch) for ch in raw):
        return True
    sk = _skeleton(raw)
    if sk != raw and _is_unit_tok(sk):
        # FIXJ-S (I-3): don vi viet bang ky tu vo hinh / chu khoanh / Latin la
        # ('m<ZWSP>g', 'm<SHY>g', 'ⓜg', '⒨g', 'mƚ') = don vi -> khong bao gio thay.
        return True
    nk = unicodedata.normalize("NFKC", raw)
    if nk != raw and _is_unit_tok(nk):
        # FIXI-S (G3h H-8): don vi viet bang ky tu tuong thich ('ⅿg', 'ⅿL',
        # 'ⅿmol', 'ｍｇ', 'µｇ') = don vi -> khong bao gio thay.
        return True
    core = raw.strip(_PUNCT_STRIP).lower()
    if core in _UNIT_LIKE:
        return True
    parts = [p for p in _UNIT_SPLIT.split(core) if p]
    if len(parts) > 1 or (parts and parts[0] != core):
        return any(p.strip(_PUNCT_STRIP) in _UNIT_LIKE for p in parts)
    return False


def _route_abbr(tok):
    """FIXF-S (G3e-M2): token la duong dung / viet tat lam sang 2-3 chu.

    True khi: (a) chu hoa trong _ROUTE_ABBR ('IV', 'PO', 'OD', 'IN'); (b) bo
    dau cham, chu thuong trong _ROUTE_ABBR_LC ('iv', 'p.o.', 'i.m.'); (c) QUY
    TAC chung: 2-3 chu cai Latin VIET HOA TOAN BO (viet tat - 'IV', 'NGT',
    'ICU') - doi 1 chu la doi nghia, 1 nguon VLM khong du."""
    core = (tok or "").strip(_PUNCT_STRIP)
    nodot = core.replace(".", "")
    if nodot in _ROUTE_ABBR or nodot.upper() in _ROUTE_ABBR and "." in core:
        return True
    if nodot.lower() in _ROUTE_ABBR_LC:
        return True
    return 2 <= len(nodot) <= 3 and nodot.isascii() and nodot.isalpha() and nodot.isupper()


def _negation_pair(a, b):
    """FIXF-S (G3e-M3): mot trong hai la tu phu dinh, hai tu khac nhau."""
    a, b = (a or "").strip(_PUNCT_STRIP), (b or "").strip(_PUNCT_STRIP)
    return a != b and (a in _NEGATION_WORDS or b in _NEGATION_WORDS)


def _antonym_swap(a, b):
    """True khi a/b la cap DOI NGHIA (chi to vang, khong thay).

    ``a``/``b`` da qua _base + chu thuong. FIXD: strip dau cau hai dau (ke ca
    ngoac). FIXF-S (G3e-M3) - QUY TAC, khong phai danh sach ca thu:
      1. cap tien to / goc tu doi nghia (_ANTONYM_PREFIXES) o DAU tu, phan con
         lai giong nhau (_rest_same) - 'hypoglycemia'/'hyperglycaemia',
         'intracellular'/'extracellular', 'maximum'/'minimum',
         'positive'/'negative';
      2. cung cap do o GIUA tu sau phan dau chung ('vasodilation' /
         'vasoconstriction', 'nonhypotensive'...) - chi voi goc >= 4 chu;
      3. tien to phu dinh tran: mot ben = tien to + ben kia
         ('unsafe'/'safe', 'contraindicated'/'indicated', 'female'/'male');
      4. hau to phu dinh tran: 'with'/'without', 'can'/'cannot', va
         cap hau to -ful/-less ('painful'/'painless');
      5. hai TU duong dung khac goc (_ROUTE_STEMS): 'intramuscular' /
         'intravenous', 'oral'/'rectal', 'sublingual'/'subcutaneous'."""
    a, b = (a or "").strip(_PUNCT_STRIP), (b or "").strip(_PUNCT_STRIP)
    if not a or not b or a == b:
        return False
    for p1, p2 in _ANTONYM_PREFIXES:
        for x, y in ((a, b), (b, a)):
            if x.startswith(p1) and y.startswith(p2):
                if _rest_same(x[len(p1):], y[len(p2):]):
                    return True
            if len(p1) >= 4 and len(p2) >= 4:
                i = x.find(p1)
                if i > 0 and y[:i] == x[:i] and y[i:].startswith(p2) and \
                        _rest_same(x[i + len(p1):], y[i + len(p2):]):
                    return True
    for x, y in ((a, b), (b, a)):
        for p in _NEG_PREFIXES:
            if x.startswith(p) and len(y) >= _NEG_REST_MIN:
                rest = x[len(p):].lstrip("-")
                if rest == y:
                    return True
        for s in _NEG_SUFFIXES:
            if x.endswith(s) and len(y) >= 2 and x[:-len(s)].rstrip("-") == y:
                return True
        if x.endswith("ful") and y.endswith("less") and x[:-3] == y[:-4] and x[:-3]:
            return True
    ra = next((r for r in _ROUTE_STEMS if a.startswith(r)), None)
    rb = next((r for r in _ROUTE_STEMS if b.startswith(r)), None)
    return bool(ra and rb and ra != rb)


def _dangerous_pair(a, b):
    """True khi a/b la cap nhin giong nguy hiem (ten thuoc / tan suat /
    phu dinh). So ca dang bo dau cham (q.d. == qd). FIXD: strip dau cau
    hai dau (ke ca ngoac) truoc khi so - '(bid' / '[bid' phai khop 'bid'."""
    a, b = (a or "").strip(_PUNCT_STRIP), (b or "").strip(_PUNCT_STRIP)
    na, nb = a.replace(".", ""), b.replace(".", "")
    if frozenset({a, b}) in _DANGEROUS_PAIRS or frozenset({na, nb}) in _DANGEROUS_PAIRS:
        return True
    return na in _FREQ_ABBR or nb in _FREQ_ABBR


# ------------------------------------------------------------------ FIXG-S (2026-11-27)
# G3f S-1: ky hieu toan / so sanh. Ky tu loai Sm (= < > ≤ ≥ ± ∓ ≠ ≡ ≢ ∈ ∉ ≮ ≯ ≰ ≱
# ∥ ∦ + × ÷ ...) trong BAT KY ben nao -> khong thay; ky tu So (° ↑ ↓ → ...)
# khac nhau giua hai ben -> khong thay. So tren NFC: NFD tach '≠' thanh '=' +
# U+0338 (dau Mn) roi _base() bo dau gach -> '≠' == '='.
# Ngoai le hep: '|' / '¦' nam TRONG 1 tu co >= 2 chu cai ('|eft', 'he|p') la
# net chu I/l doc nham (bang _OCR_CONF_GROUPS), khong phai ky hieu toan.
_BAR_CHARS = "|\u00a6"


def _sym_set(tok):
    s = unicodedata.normalize("NFC", tok or "")
    letters = sum(1 for ch in s if ch.isalpha())
    sm, so = set(), set()
    for ch in s:
        if ch in _BAR_CHARS and letters >= 2:
            continue
        cat = unicodedata.category(ch)
        if cat == "Sm":
            sm.add(ch)
        elif cat == "So":
            so.add(ch)
    return sm, so


def _math_sym_block(t, alt):
    sm_t, so_t = _sym_set(t)
    sm_a, so_a = _sym_set(alt)
    return bool(sm_t or sm_a) or so_t != so_a


# G3f S-4: so La Ma ('XIII', 'xi', '(xiii)', 'IV.'): doi 1 chu = doi so (yeu to
# dong mau XIII -> XLII, do/giai doan II -> III) -> khong thay.
_ROMAN_RE = re.compile(r"[IVXLCDMivxlcdm]+")


def _roman_tok(tok):
    core = (tok or "").strip(_PUNCT_STRIP)
    return bool(core) and bool(_ROMAN_RE.fullmatch(core))


# G3f S-5: ky hieu nguyen to hoa hoc (so CO PHAN BIET hoa/thuong: 'Fe' 'Na' 'K'
# 'Ca' 'Mg' 'Cl' 'Zn' 'Cu') va cong thuc ghep tu ky hieu ('NaCl', 'KCl',
# 'HCl', 'CaCO'): 'Fe' -> 'Fc', 'Cu' -> 'Cv' -> khong thay.
_ELEMENTS = frozenset("""
H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge
As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm
Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th
Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og
""".split())
_CHEM_CHUNK = re.compile(r"[A-Z][a-z]?")


def _chem_tok(tok):
    core = (tok or "").strip(_PUNCT_STRIP)
    if not core or not core.isascii() or not core.isalpha():
        return False
    if core in _ELEMENTS:
        return True
    chunks = _CHEM_CHUNK.findall(core)
    if "".join(chunks) != core or len(chunks) < 2:
        return False
    if not all(c in _ELEMENTS for c in chunks):
        return False
    # cong thuc: co it nhat 1 ky hieu 2 chu ('NaCl', 'KCl') hoac <= 3 ky tu ('HCl' da
    # o tren; 'CO', 'NO') - tranh coi moi tu IN HOA dai ('COPY') la cong thuc.
    return any(len(c) == 2 for c in chunks) or len(core) <= 3


# G3f S-2 (lop chieu sau, nguyen tac valid_word da chan phan lon): tu tieng Viet
# NGUY HIEM - mot ben thuoc danh sach va hai ben khac nhau (so tren NFC, chu
# thuong, GIU dau) -> khong thay.
_VI_DANGER = frozenset("""
không chưa chẳng chả đừng chớ cấm cầm ngừng dừng dùng phải
có cô cố khống chua chùa
một mốt hai hái ba bà bá bốn bộn năm nằm nắm sáu sau bảy bẩy bày tám tắm chín chìn
mười mươi trăm nghìn ngàn vạn triệu linh lẻ rưỡi nửa nữa đôi đối đói no nó nỏ
sáng sang trưa chiều tối tới tôi đêm khuya trước sau ngày tuần tháng giờ phút
lần liều viên ống ông gói gối giọt chai lọ
uống ương tiêm tiềm bôi nhỏ nhớ ngậm đặt truyền
trái trai phải phai tăng tầng giảm giam hạ hà cao thấp nhiều ít
động đông tĩnh tính mạch
trẻ trễ già lớn sống sông chết chét thai đau đầu
""".split())


def _vi_danger(t, alt):
    a = unicodedata.normalize("NFC", t or "").strip(_PUNCT_STRIP).lower()
    b = unicodedata.normalize("NFC", alt or "").strip(_PUNCT_STRIP).lower()
    return a != b and (a in _VI_DANGER or b in _VI_DANGER)


# NGUYEN TAC CHUNG (parent 2026-11-27): chu OCR goc la TU HOP LE -> luat S
# KHONG BAO GIO thay (chi to vang). Tu dien (deu dong goi trong app, giay phep tu
# do): app/en_lexicon (Tesseract eng, >= 4 chu) + app/word_lexicon EN_SHORT (eng
# 1-3 chu) / FR_WORDS (Tesseract fra) + app/vi_lexicon VI_WORDS (Tesseract vie +
# tu dien y khoa) + app/vi_syllable (quy tac chinh ta am tiet tieng Viet).
# Ap dung CHO MOI trang Latin (khong chi theo ngon ngu trang): sach tieng Viet
# co tu tieng Anh, sach tieng Anh co the bi dat sai ngon ngu - rong tay = an toan.
_LEX = None


def _lexicons():
    global _LEX
    if _LEX is None:
        from .en_lexicon import EN_CAP_ONLY, EN_LOWER
        from .vi_lexicon import VI_WORDS
        from .vi_syllable import is_syllable
        from .word_lexicon import EN_SHORT, FR_WORDS
        _LEX = (EN_LOWER, EN_CAP_ONLY, EN_SHORT, FR_WORDS, VI_WORDS, is_syllable)
    return _LEX


def _valid_part(w, lex):
    en_low, en_cap, en_short, fr, vi, is_syl = lex
    if w in en_low or w in en_cap or w in en_short or w in fr or w in vi:
        return True
    return is_syl(w)


def valid_word(tok):
    """True khi ``tok`` (bo dau cau hai dau) la tu hop le tieng Anh / Phap /
    am tiet tieng Viet. Tu ghep gach noi: ca tu co trong tu dien, hoac MOI phan
    deu hop le ('pre-op'); 'infec-tion' (vo nghia) -> False. Thieu tu dien
    (loi import) -> True = an toan (khong thay)."""
    core = unicodedata.normalize("NFC", tok or "").strip(_PUNCT_STRIP + _OCR_DASHES).lower()
    core = core.replace("\u2019", "'")
    if not core:
        return False
    try:
        lex = _lexicons()
    except Exception:  # pragma: no cover - thieu tu dien: an toan = coi nhu tu hop le
        return True
    if _valid_part(core, lex):
        return True
    parts = [p for p in re.split(r"[-\u2010\u2011\u2013\u2014']", core) if p]
    return len(parts) > 1 and all(p.isalpha() and _valid_part(p, lex) for p in parts)


_DE = None
_DE_MISSING_LOGGED = []  # FIXJ-P2 (m-4): thieu tu dien -> log E-OCR-02 dung 1 lan / phien


def _de_word(tok):
    """FIXI-S (G3h H-9): ``tok`` (bo dau cau) la tu tieng Duc hop le theo tu dien
    cua chinh Tesseract deu (app/de_lexicon.DE_WORDS) - ca tu ghep gach noi ma
    moi phan deu la tu Duc. Thieu tu dien (loi import) -> True = an toan."""
    global _DE
    core = unicodedata.normalize("NFC", tok or "").strip(_PUNCT_STRIP + _OCR_DASHES).lower()
    core = core.replace("\u2019", "'")
    if not core:
        return False
    if _DE is None:
        try:
            from .de_lexicon import DE_WORDS
        except Exception as e:  # thieu tu dien: an toan = khong thay
            if not _DE_MISSING_LOGGED:
                _DE_MISSING_LOGGED.append(True)  # FIXJ-P2: khong im lang - ghi log 1 lan
                try:
                    from .error_codes import log_event

                    log_event("WARNING", "E-OCR-02", "ocr_vlm: khong nap duoc tu dien tieng Duc (de_lexicon: "
                              f"{type(e).__name__}) - luat tu tieng Duc chay o che do lui", {"layer": "de_lexicon"})
                except Exception:  # noqa: BLE001
                    pass
            return True
        _DE = DE_WORDS
    if core in _DE:
        return True
    parts = [p for p in re.split(r"[-\u2010\u2011\u2013\u2014']", core) if p]
    return len(parts) > 1 and all(p in _DE for p in parts)


# FIXI-S (H-9): dau ket cau / dau dau dong -> token sau la DAU CAU.
_SENT_END = tuple(".!?:;\u2026\u2022")
_BULLETS = {"\u2022", "-", "\u2013", "\u2014", "*", "\u00b7", "\u25cb", "\u25aa", "\u25a0", "\u25ba", "\u2023"}
_CLOSERS = "\"'\u201d\u2019)]}\u00bb"


def is_sent_start(prev_tok):
    """FIXI-S (H-9): token dung sau ``prev_tok`` co the la DAU CAU (None = dau
    trang). Dau khoi OCR ma khoi truoc khong ket cau -> GIUA CAU (an toan)."""
    if prev_tok is None:
        return True
    p = str(prev_tok).strip()
    if not p or p in _BULLETS:
        return True
    return p.rstrip(_CLOSERS).endswith(_SENT_END)


def _mid_cap(t, alt, sent_start):
    """FIXI-S (G3h H-9): chu OCR VIET HOA GIUA CAU (chu dau hoa + co chu thuong:
    'Hirn', 'Niere', 'Paris', 'TabIets') -> co the la ten rieng / danh tu tieng
    Duc ma tu dien en/fr/vi khong biet -> khong thay. Ngoai le duy nhat: chu dau
    'I' ma chu VLM bat dau bang chu thuong (nham I/l dau tu: 'Iiver'->'liver' -
    chinh chu hoa la loi OCR). Chu IN HOA toan bo do luat viet tat lo."""
    if sent_start:
        return False
    core = (t or "").strip(_PUNCT_STRIP)
    letters = [ch for ch in core if ch.isalpha()]
    if not letters or not letters[0].isupper():
        return False
    rest = letters[1:]
    n_low = sum(1 for ch in rest if ch.islower())
    if not n_low or n_low < len(rest) - n_low:
        return False  # IN HOA (ke ca 'ASPlRIN' co 1 chu thuong do OCR) - khong phai dang Ten rieng
    a_letters = [ch for ch in (alt or "").strip(_PUNCT_STRIP) if ch.isalpha()]
    if letters[0] == "I" and a_letters and a_letters[0].islower():
        return False
    return True


def _dehyphen_only(t, alt):
    """Chu OCR la 1 tu bi ngat dong co gach giua ('infec-tion') va chu VLM CHINH
    LA no bo gach ('infection'): cung 1 tu, khong doi nghia -> nguyen tac
    valid_word khong ap (tung manh 'infec'/'tion' tinh co co trong tu dien)."""
    a = unicodedata.normalize("NFC", t or "").strip(_PUNCT_STRIP)
    b = unicodedata.normalize("NFC", alt or "").strip(_PUNCT_STRIP)
    inner = a[1:-1]
    if not inner or not any(ch in _OCR_DASHES for ch in inner):
        return False
    return "".join(ch for ch in a if ch not in _OCR_DASHES) == b and b.isalpha()

# ------------------------------------------------------------------ FIXF-S2 (2026-11-27)
# Luat S chi duoc THAY khi khac biet giua chu OCR va chu VLM duoc giai thich
# HOAN TOAN bang cac nham lan OCR dien hinh (bang duoi). Moi khac biet khac
# ('hepatic'->'gastric' h/g, 'liver'->'river' l/r, 'nasal'->'basal' n/b,
# 'right'->'night' r/n, 'left'->'lift' e/i, 'ileum'->'ilium' e/i, dao chu
# 'recieved'->'received', 'teh'->'the') -> chi to vang, giu chu goc.
# Thay the luat do giong SequenceMatcher >= SIM_MIN (0,5) - luat cu cho thay
# moi cap tu nhin "giong mot nua" ke ca cap khac nghia giai phau.
# So sanh tren dang _base().lower(): dau thanh / dau phu (Viet: phối/phổi,
# Latin: é/e) va hoa/thuong la MIEN PHI (chi phi 0).
# Moi phep sua duoi day ton 1 "buoc"; tong so buoc <= _ocr_max_steps(do dai).
_OCR_CONF_GROUPS = (
    "il1|!",  # I/l/1/|/i/! (sau .lower(): 'I' -> 'i')
    "ce", "co",  # c<->e, c<->o (KHONG e<->o)
    "o0", "s5", "b8", "z2",  # chu <-> so (token co chu so da bi chan truoc do)
    "uv",
)
_OCR_DASHES = "-\u2010\u2011\u2013\u2014\u2212"  # - ‐ ‑ – — −
_OCR_SYM_GROUPS = (_OCR_DASHES + "=", "'\u2019\u2018`\u00b4", "\u00b7\u2022")  # gach(+ '='), nhay, cham giua
_OCR_PAIRS = frozenset(
    frozenset((x, y)) for g in _OCR_CONF_GROUPS + _OCR_SYM_GROUPS for x in g for y in g if x != y)
# nham lan NHIEU ky tu (hai chieu): rn<->m, cl<->d, vv<->w, li<->h, ri<->n, rm<->nn
_OCR_MULTI = (("rn", "m"), ("cl", "d"), ("vv", "w"), ("li", "h"), ("ri", "n"), ("rm", "nn"))
# roi / them 1 dau cau nho de nham (cham, phay, gach, nhay, cham giua)
_OCR_INDEL = frozenset(".,'\u2019\u00b7" + _OCR_DASHES)
# ky hieu DUNG RIENG 1 minh (token 1 ky tu): 'x' -> '×' (dau nhan), '*' -> '×'.
# KHONG BAO GIO: + <-> -, < <-> >, ≤ <-> ≥, ↑ <-> ↓ (doi dau / doi chieu).
_OCR_TOKEN_SYM = frozenset((frozenset(("x", "\u00d7")), frozenset(("*", "\u00d7"))))

# Cap tu y khoa / giai phau NHIN GIONG biet truoc: LUON chi to vang (ke ca khi
# bang nham lan giai thich duoc). So tren chu thuong, bo dau cau hai dau,
# GIU dau tieng Viet (thận/thân khac nhau o dau).
_CONFUSABLE_TERMS = tuple(frozenset(g) for g in (
    # giai phau / co quan (tieng Anh)
    ("ileum", "ilium"), ("ileal", "iliac"), ("ileus", "ileum"), ("perineal", "peroneal"),
    ("ureter", "urethra"), ("ureters", "urethras"), ("ureteral", "urethral"), ("humerus", "humorous"),
    ("malleolus", "malleus"), ("callus", "callous"), ("vesical", "vesicle"), ("cord", "chord"),
    ("radial", "radical"), ("apophysis", "epiphysis"), ("metaphysis", "epiphysis"),
    ("diaphysis", "epiphysis"), ("prostate", "prostrate"), ("mucus", "mucous"),
    ("stem", "stern"), ("clot", "dot"), ("clots", "dots"), ("arm", "ann"), ("arms", "anns"),
    ("left", "lift"), ("right", "night"), ("right", "fight"), ("right", "light"),
    ("liver", "river"), ("liver", "lever"), ("hepatic", "gastric"), ("nasal", "basal"),
    ("renal", "penal"), ("renal", "rectal"), ("tibia", "fibula"), ("tibial", "fibular"),
    ("vein", "vain"), ("veins", "vains"),
    ("lung", "lunge"), ("bowel", "vowel"), ("gall", "gait"), ("hip", "lip"), ("ear", "eye"),
    ("hearing", "bearing"), ("burn", "bum"), ("burns", "bums"), ("corn", "com"),
    ("lead", "load"), ("modern", "modem"), ("case", "ease"), ("cast", "east"),
    # FIXF-S2 tu tan cong (scripts/enum_pairs*.py): MOI cap tu that tieng Anh
    # cach 1 buoc nham lan OCR ma _both_en_words khong bat (1 ben <= 3 chu, tu
    # dien en_lexicon chi co tu >= 4 chu) - liet ke DAY DU theo bang _OCR_*
    # tren 485 tu ngan thong dung + EN_LOWER, bo cac muc rac cua tu dien.
    ("ail", "all"), ("arc", "are"), ("car", "ear"), ("car", "oar"), ("cat", "eat"),
    ("cat", "oat"), ("cur", "our"), ("cut", "out"), ("doc", "doe"), ("he", "lie"), ("tic", "tie"),
    ("arid", "and"), ("burn", "bum"), ("clad", "dad"), ("clam", "dam"), ("darn", "dam"),
    ("clay", "day"), ("clip", "dip"), ("clog", "dog"), ("club", "dub"), ("clue", "due"),
    ("lien", "hen"), ("morn", "mom"), ("riot", "not"), ("torn", "tom"), ("yarn", "yam"),
    # trieu chung / thu thuat (tieng Anh)
    ("dysphagia", "dysphasia"), ("aphagia", "aphasia"), ("dysphagic", "dysphasic"),
    ("palpation", "palpitation"), ("palpations", "palpitations"), ("dyskinesia", "dyslexia"),
    ("tracheostomy", "tracheotomy"), ("gastrostomy", "gastrotomy"), ("cystostomy", "cystotomy"),
    ("enterostomy", "enterotomy"), ("colostomy", "colectomy"), ("ileostomy", "ileectomy"),
    ("arteriosclerosis", "atherosclerosis"), ("hemostasis", "homeostasis"),
    ("oral", "aural"), ("infection", "injection"), ("infections", "injections"),
    ("hematoma", "hepatoma"),
    ("cholangitis", "cholecystitis"), ("osteomyelitis", "osteomalacia"),
    # co quan / ben (tieng Viet) - chi khac dau: doi co quan
    ("thận", "thân"), ("gan", "gân"), ("tim", "tím"), ("tim", "tìm"), ("mắt", "mặt"),
    ("mắt", "mất"), ("tụy", "tủy"), ("tuỵ", "tuỷ"), ("tụy", "tuỷ"), ("tuỵ", "tủy"),
    ("mũi", "mùi"), ("tai", "tái"),
))


def _confusable_term(t, alt):
    """FIXF-S2: cap tu y khoa nhin giong biet truoc (_CONFUSABLE_TERMS)."""
    a = unicodedata.normalize("NFC", (t or "")).strip(_PUNCT_STRIP).lower()
    b = unicodedata.normalize("NFC", (alt or "")).strip(_PUNCT_STRIP).lower()
    if a == b:
        return False
    pair = frozenset((a, b))
    return any(pair == g for g in _CONFUSABLE_TERMS)


def _both_en_words(a, b):
    """FIXF-S2: ca chu OCR lan chu VLM (dang _base + thuong, bo dau cau) deu la
    TU THAT trong tu dien eng cua Tesseract (app/en_lexicon.py, >= 4 chu) va
    khac nhau o chu cai -> chu OCR tu no da la 1 tu hop le ('stern' / 'stem',
    'modern' / 'modem'): doi tu nay sang tu kia la DOI NGHIA, 1 nguon VLM
    khong du -> chi to vang. Loi OCR that thuong tao ra chu VO NGHIA
    ('rnedication', 'dlsease')."""
    ca = (a or "").strip(_PUNCT_STRIP + _OCR_DASHES)
    cb = (b or "").strip(_PUNCT_STRIP + _OCR_DASHES)
    if ca == cb or not ca or not cb:
        return False
    try:
        from .en_lexicon import EN_LOWER
    except Exception:  # pragma: no cover - thieu tu dien: an toan = coi nhu tu that
        return True
    return ca in EN_LOWER and cb in EN_LOWER


def _ocr_max_steps(b):
    """So buoc nham lan toi da theo so chu cai/so cua chu dich."""
    n = sum(1 for ch in b if ch.isalnum())
    return 1 if n <= 4 else 2 if n <= 8 else 3


def _ocr_steps(a, b):
    """So buoc nham lan OCR (bang _OCR_*) it nhat de bien a thanh b; 99 = khong
    giai thich duoc. a/b da qua _base + lower."""
    inf = 99
    n, m = len(a), len(b)
    d = [[inf] * (m + 1) for _ in range(n + 1)]
    d[0][0] = 0
    single = len(a.strip(_PUNCT_STRIP)) == 1 and len(b.strip(_PUNCT_STRIP)) == 1

    def upd(i, j, c):
        if c < d[i][j]:
            d[i][j] = c

    for i in range(n + 1):
        for j in range(m + 1):
            c = d[i][j]
            if c >= inf:
                continue
            if i < n and j < m:
                pr = frozenset((a[i], b[j]))
                if a[i] == b[j]:
                    upd(i + 1, j + 1, c)
                elif pr in _OCR_PAIRS or (single and pr in _OCR_TOKEN_SYM):
                    upd(i + 1, j + 1, c + 1)
            for x, y in _OCR_MULTI:
                for p, q in ((x, y), (y, x)):
                    if a.startswith(p, i) and b.startswith(q, j):
                        upd(i + len(p), j + len(q), c + 1)
            if i < n and a[i] in _OCR_INDEL:
                upd(i + 1, j, c + 1)
            if j < m and b[j] in _OCR_INDEL:
                upd(i, j + 1, c + 1)
    return d[n][m]


def ocr_explained(a, b):
    """FIXF-S2: True khi khac biet a -> b (da qua _base + lower) duoc giai
    thich HOAN TOAN bang bang nham lan OCR, trong gioi han _ocr_max_steps."""
    if a == b:
        return True  # chi khac dau thanh / dau phu / hoa-thuong
    return _ocr_steps(a, b) <= _ocr_max_steps(b)


def decide_tokens(lines, vlm_text, lang, min_conf, rule="S"):
    """Luat S / C / standard cho tung token. Tra list [(line_idx, tok_idx, orig,
    final, flagged, own, vlm_alt)]. Y nguyen plans.py (S = R + dis1 Latin)."""
    vu = units(lang, vlm_text) if vlm_text is not None else None
    cjk = lang in CJK_LANGS
    out = []
    prev_tok = None  # FIXI-S (H-9): token truoc theo thu tu doc (qua ca ranh gioi khoi)
    recent = []  # FIXQ: 6 token truoc (luat ICD)
    for li, line in enumerate(lines):
        toks = [t for t, _c, _r, _x in line]
        a1 = window_align(toks, vu) if (vu is not None and rule != "standard") else [None] * len(toks)
        for i, (t, c, _ref, xf) in enumerate(line):
            c = _conf_num(c)  # FIXK-S (F7): NaN / None / chuoi -> 0 -> vang, khong bao gio thay
            sstart = is_sent_start(prev_tok)
            prev_any = prev_tok  # FIXQ: tu truoc theo thu tu doc (qua ranh gioi khoi), giong flag_standard
            win = list(recent)
            recent.append(t)
            del recent[:-6]
            prev_tok = t
            own = 0 < c < min_conf
            q = q90_flag(t, c)  # FIXG-S (S-3): has_num, khong chi isdigit
            # FIXH-S (G3g G-5): homoglyph / pha he chu -> LUON vang o moi luat
            # (standard / C / S), ke ca khi VLM doc giong het.
            q = q or script_yellow(t, lang, c)  # FIXJ-S (I-4): μg/TNF-α/⅓/① conf>=90 khong vang
            # FIXJ-S2 (coordinator quyet dinh 1): conf <= 0 / khong co (build_lines dua
            # None/loi ve 0.0) -> vang, giong flag_standard (bo do phan anh dung app);
            # own = 0 < c nen tu conf 0 KHONG BAO GIO bi thay.
            q = q or c <= 0
            # FIXJ-S2 (quyet dinh 2): chu Hy Lap ASCII hoa trong thuat ngu y sinh -> vang.
            q = q or greek_ascii_flag(t, toks[i + 1] if i + 1 < len(toks) else "")
            # FIXK-S (G3j F6): lan chu-so / 'rn' thay 'm' trong don vi -> vang moi conf.
            q = q or digit_confusable_flag(t, toks[i - 1] if i else None, toks[i + 1] if i + 1 < len(toks) else None)
            # FIXQ: mat so / V1 lieu / meg / Ul / ke / '|' / ty le / dau tieng Viet -> vang moi luat, khong thay.
            fq = fixq_flag(t, prev_any, toks[i + 1] if i + 1 < len(toks) else None, win)
            q = q or fq
            alt = a1[i]
            dis1 = alt is not None and alt != t
            num = bool(SYM.search(t)) or has_num(t) or bool(alt and (SYM.search(alt) or has_num(alt)))
            if rule == "standard":
                out.append((li, i, t, t, own or q or xf, own, None))
                continue
            if rule == "C":
                # FIXL-S (G3k P17): VLM doc khac ma mot ben la DON VI ('meg' <-> 'mcg' khong co so dung truoc)
                # -> vang (truoc day chi khi co so/ky hieu -> 'meg' ngam o luat C).
                unit = dis1 and (_is_unit_tok(t) or _is_unit_tok(alt) or digit_confusable_flag(alt))
                out.append((li, i, t, t, own or (dis1 and num) or unit or q or xf, own, alt))
                continue
            ag1 = alt is not None and alt == t
            core = t.strip(_PUNCT_STRIP)
            nodia = all(ord(ch) < 128 for ch in core)
            safe = (not SYM.search(core)) and not has_num(core) and (lang != "vi" or nodia) \
                and not script_flag(core, lang)
            fl_l = (own and not (ag1 and safe)) or (dis1 and num)
            # THAY chi khi replace_ok (FIXA: do giong >= 0,5; khong CJK; khong so;
            # 1 tu; khong dai bat thuong; ngon ngu Latin da biet). Khong thay ->
            # giu chu goc, VAN VANG (own/dis1).
            fixd = alt if (own and dis1 and not fq and replace_ok(t, alt, lang, sent_start=sstart)) else t
            fixl = t if cjk else fixd
            flagged = fl_l or q or (dis1 and not cjk) or xf
            out.append((li, i, t, fixl, flagged, own, alt))
    return out


def _replace_tokens(text, repl):
    """repl: {token_index_in_text: new}. Giu nguyen khoang trang/xuong dong."""
    parts = re.split(r"(\s+)", text)
    k = 0
    for pi, p in enumerate(parts):
        if not p or p.isspace():
            continue
        if k in repl:
            parts[pi] = repl[k]
        k += 1
    return "".join(parts)


def merge_into_result(res, vlm_text, src_lang, min_conf, rule="S"):
    """Ap luat len KET QUA ocr_page (ban sao). Tra (res_moi, stats)."""
    lang = lang_family(src_lang)
    new = copy.deepcopy(res)
    lines, gran = build_lines(new, lang)
    dec = decide_tokens(lines, vlm_text, lang, min_conf, rule)
    blocks = new.get("blocks") or []
    # FIXR (LUAT USER 28/11 21:46-21:47): Ky nhat KHONG BAO GIO thay chu. Moi cho bo doc lan
    # hai doc KHAC OCR chinh -> CHI TO VANG chu GOC (giu nguyen trong chu trang / ban dich);
    # chu cua bo doc lan hai chi luu lam GOI Y (w['vlm_suggest'], stats['suggested']).
    suggested = []
    flagged_texts, unflag_texts = [], set()
    for li, i, t, final, flagged, own, _alt in dec:
        ref = lines[li][i][2]
        differs = lang not in CJK_LANGS and final != t
        w = blocks[ref[0]]["words"][ref[1]]
        raw = str(w.get("text", ""))
        if differs:
            w["vlm_suggest"] = final
            suggested.append({"from": raw, "to": final})
        if flagged or differs:
            flagged_texts.append(raw)
            # FIXK-S (AUDIT): build_lines chuan hoa token (NFC, U+2212 -> '-') - to ca chu da
            # chuan hoa lan chu GOC dang hien ('B−blocker', '−5').
            if lang not in CJK_LANGS and t != raw:
                flagged_texts.append(t)
        elif own:
            unflag_texts.add(t)
    replaced = []  # luon rong: khong thay chu nao (giu khoa cho tuong thich)
    orig_low = list(res.get("low_conf_words") or [])
    # FIX-F9 (ROOTCAUSE-2b item 6a / E3): Kỹ nhất KHONG BAO GIO duoc GO vang cua Tesseract
    # vi VLM "dong y" - dong y co the la can token sai (G2 p4: "(VII)" sai cua dong
    # Antihemophilic bi ghep voi "(VII)" dung cua dong Proconvertin -> mat vang o so
    # lieu sai). Truoc: tu VLM dong y + an toan (unflag_texts) bi go khoi low (chi tru
    # low_sticky cua FIXR). Gio: giu NGUYEN toan bo low goc, chi THEM vang moi.
    # "unflagged" trong stats chi con la thong tin (VLM dong y voi cac tu nay) - chung
    # VAN vang tren file.
    keep = list(orig_low)
    seen, low = set(), []
    for x in keep + flagged_texts:
        if x not in seen:
            seen.add(x)
            low.append(x)
    new["low_conf_words"] = low
    stats = {
        "rule": rule,
        "granularity": gran,
        "tokens": len(dec),
        "flagged": sum(1 for d in dec if d[4]),
        "replaced": replaced,
        "suggested": suggested,
        "unflagged": sorted(unflag_texts - set(flagged_texts)),
    }
    return new, stats


# ------------------------------------------------------------------ RAM
def free_ram_bytes():
    """RAM vat ly con trong (Windows: GlobalMemoryStatusEx.ullAvailPhys = cot
    "Available" cua Task Manager; Linux: MemAvailable). None neu khong doc duoc."""
    override = os.environ.get("SACHDICH_FAKE_FREE_RAM_GB")
    if override:
        try:
            return int(float(override) * GIB)
        except ValueError:
            pass
    if sys.platform.startswith("win"):
        try:
            import ctypes

            class _MS(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            st = _MS()
            st.dwLength = ctypes.sizeof(_MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return int(st.ullAvailPhys)
        except Exception:  # noqa: BLE001
            return None
        return None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        return None
    return None


def ram_too_low(free, base):
    """Luat dung bo doc lan hai GIUA CHUNG (sau khi da nap). free/base: byte | None."""
    if free is None:
        return False
    if free < RAM_FLOOR:
        return True
    if base is None:
        return False
    return free < RAM_ABORT and (base - free) >= RAM_DROP


def vlm_too_short(vlm_text, ocr_text, lang):
    """Ban doc VLM ngan bat thuong so voi chu OCR -> coi la doc CUT (khong dung,
    khong cache). Do that 32 trang x 2 mo hinh (fixture): ti le 0,97-1,11."""
    n_ocr = len("".join((ocr_text or "").split()))
    if n_ocr < SHORT_MIN_CHARS:
        return False
    n_vlm = len("".join(vlm_clean(vlm_text or "").split()))
    return n_vlm < SHORT_RATIO * n_ocr


def choose_reader(free, installed):
    """free (byte|None), installed {key: bool} -> (key|None, ly_do|None).

    ly_do: None (LightOn-1B binh thuong) | "low_ram" (Paddle vi thieu RAM) |
    "no_lighton" (Paddle vi chua tai LightOn) | "no_model" | "low_ram_standard"."""
    free = 0 if free is None else free
    lo, pa = bool(installed.get("lighton1b")), bool(installed.get("paddle"))
    if not lo and not pa:
        return None, "no_model"
    if lo and free >= RAM_LIGHTON:
        return "lighton1b", None
    if pa and free >= RAM_PADDLE:
        return "paddle", ("low_ram" if lo else "no_lighton")
    return None, "low_ram_standard"


# ------------------------------------------------------------------ duong dan
def models_dir():
    """Cung thu muc du lieu mo hinh voi model_store (song qua moi lan cap nhat)."""
    from . import model_store

    return model_store.models_root()


def model_paths(key):
    d = os.path.join(models_dir(), MODELS[key]["pkg"])
    return os.path.join(d, MODELS[key]["model"][0]), os.path.join(d, MODELS[key]["mmproj"][0])


def is_installed(key):
    """Kiem nhanh: 2 file dung kich thuoc + bien lai cai dat (SHA da kiem luc tai)."""
    try:
        from . import model_store

        return model_store.get(MODELS[key]["pkg"])["status"] == "installed"
    except Exception:  # noqa: BLE001
        return False


def cache_dir(key):
    from . import config

    return os.path.join(config.BASE_DIR, "ocr_vlm", key)


def find_llama_server():
    """llama-server dong goi kem app (MIT, llama.cpp b12722)."""
    exe = "llama-server.exe" if sys.platform.startswith("win") else "llama-server"
    cands = []
    env = os.environ.get("SACHDICH_LLAMA_SERVER")
    if env:
        cands.append(env)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(os.path.join(meipass, "llama", exe))
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.join(os.path.dirname(here), "llama", exe))
    try:
        from . import config

        inst = getattr(config, "INSTALL_DIR", None)
        if inst:
            cands.append(os.path.join(inst, "_internal", "llama", exe))
            cands.append(os.path.join(inst, "llama", exe))
    except Exception:  # noqa: BLE001
        pass
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def _atomic_write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def page_image_png(img):
    """Anh trang -> PNG (max-side 2048, LANCZOS) nhu luc do (scripts/run_vlm.py)."""
    from PIL import Image

    im = img.convert("RGB")
    if max(im.size) > MAX_SIDE:
        s = MAX_SIDE / max(im.size)
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue(), im.size


def max_tokens_for(res, lang, img_size):
    """Gioi han token sinh: do that toi da 350 token/trang (ty le <= 0,81 token/ky
    tu CJK, <= 0,30 Latin - TRU tieng Viet co dau); cho du 1,5x + 128, toi thieu 600, khong vuot ctx.
    FIX-F9 (ROOTCAUSE-2b item 6b / E2): tieng Viet can toi ~1,2 token/ky tu (dau thanh
    tach token) - muc cu 0,35 x 1,5 = 0,525 lam G2 p1/p4 ket thuc finish=length sau
    ~9 phut, khong doc duoc gi. Tieng Viet: ty le 0,8 (-> 1,2 hieu dung, da do that
    G2 p4 doc xong); Latin khac giu 0,35; CJK giu 0,85."""
    n = len(res.get("text") or "")
    ratio = 0.85 if lang in CJK_LANGS else (0.8 if lang == "vi" else 0.35)
    want = max(600, int(1.5 * ratio * n) + 128)
    prompt_est = int(img_size[0] * img_size[1] / (1449 * 2048) * 2159) + 64
    return min(want, CTX - prompt_est - 32)


_LOOP = re.compile(r"(.{3,40}?)\1{6,}", re.S)


def looks_looping(text):
    tail = text[-600:]
    if _LOOP.search(tail):
        return True
    lines = [x.strip() for x in text.split("\n") if x.strip()]
    return len(lines) >= 6 and len(set(lines[-6:])) == 1


# ------------------------------------------------------------------ tien trinh llama-server
# 127.0.0.1 KHONG BAO GIO qua proxy he thong (HTTP_PROXY / proxy Windows).
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_BELOW_NORMAL = 0x00004000
_NO_WINDOW = 0x08000000


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _port_busy(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _linux_child_setup():  # pragma: no cover - chay trong tien trinh con
    try:
        os.nice(10)
    except OSError:
        pass
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(1, 15)  # PR_SET_PDEATHSIG = SIGTERM: app chet -> server chet theo
    except Exception:  # noqa: BLE001
        pass


class _WinJob:
    """Windows Job Object KILL_ON_JOB_CLOSE: app thoat/chet dot ngot -> he dieu
    hanh tu giet llama-server (khong bao gio co tien trinh mo coi)."""

    def __init__(self):
        self.h = None
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            h = k32.CreateJobObjectW(None, None)
            if not h:
                return

            class _BASIC(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class _IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

            class _EXT(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _BASIC), ("IoInfo", _IO),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = _EXT()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
                self.h = h
            else:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001
            self.h = None

    def assign(self, proc):
        if not self.h:
            return False
        try:
            import ctypes

            return bool(ctypes.windll.kernel32.AssignProcessToJobObject(self.h, int(proc._handle)))
        except Exception:  # noqa: BLE001
            return False

    def close(self):
        if self.h:
            try:
                import ctypes

                ctypes.windll.kernel32.CloseHandle(self.h)
            except Exception:  # noqa: BLE001
                pass
            self.h = None


class ServerError(RuntimeError):
    pass


class PageReadError(RuntimeError):
    def __init__(self, why, restart=False):
        super().__init__(why)
        self.why = why
        self.restart = restart


class Cancelled(RuntimeError):
    pass


class LowRam(RuntimeError):
    def __init__(self, free):
        super().__init__("low ram")
        self.free = free


def _llama_threads():
    """-t 4 nhu do tren may user (REPORT 7.1: i5-5300U 2 nhan/4 luong, 4 luong).
    PERF: MOT diem perf_policy.threads_for("llama") = min(4, CPU logic, han muc
    container); SACHDICH_LLAMA_THREADS (nha phat trien / test) van ep duoc."""
    from . import perf_policy

    return perf_policy.threads_for("llama")


class LlamaServer:
    """1 tien trinh llama-server cho 1 mo hinh."""

    def __init__(self, key, exe=None, threads=None, log_path=None):
        self.key = key
        self.exe = exe or find_llama_server()
        self.threads = threads or _llama_threads()
        self.proc = None
        self.port = None
        self.job = None
        self.log_path = log_path
        self._log = None
        self._resp = None
        self._resp_lock = threading.Lock()
        self._inflight = False  # dang co 1 request /v1/chat/completions
        self.cut_reason = None  # "pause": Tam dung cat request chua co header (coi nhu Dung trang nay)
        self.ram_before = None  # RAM trong TRUOC khi nap (byte) - log
        self.ram_base = None  # RAM trong NGAY SAU khi nap xong (byte) - moc dung giua chung

    def cmd(self, port):
        mp, pp = model_paths(self.key)
        pre = [sys.executable] if self.exe.endswith(".py") else []  # chi test (tests/fake_llama_server.py)
        return pre + [self.exe, "-m", mp, "--mmproj", pp, "--temp", "0", "-t", str(self.threads),
                "-c", str(CTX), "--cache-ram", "0", "--port", str(port), "--host", "127.0.0.1",
                "-np", "1", "--no-webui"]

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, load_timeout=600, cancel=None, pause=None):
        """Nap mo hinh (doi /health = 200). ``cancel`` (Dung) hoac ``pause``
        (Tam dung, FIXC G3c NEW-MINOR-2) duoc dat trong luc nap -> tat server
        + nem Cancelled NGAY, khong cho nap xong (truoc day Tam dung phai cho
        nap xong + doc tron 1 trang moi co hieu luc)."""
        if not self.exe:
            raise ServerError("no_exe")
        mp, pp = model_paths(self.key)
        if not (os.path.isfile(mp) and os.path.isfile(pp)):
            raise ServerError("no_files")
        last = None
        for _attempt in range(3):
            port = _free_port()
            if _port_busy(port):
                continue
            env = dict(os.environ)
            if not sys.platform.startswith("win"):
                d = os.path.dirname(self.exe)
                env["LD_LIBRARY_PATH"] = d + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
            if self.log_path:
                os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
                self._log = open(self.log_path, "ab")
            out = self._log if self._log else subprocess.DEVNULL
            kw = {"stdout": out, "stderr": out, "stdin": subprocess.DEVNULL, "env": env,
                  "cwd": os.path.dirname(self.exe)}
            if sys.platform.startswith("win"):
                # P5: Nhuong may / chua dat -> Below normal; Toan luc -> Normal.
                from . import perf_policy as _perf

                kw["creationflags"] = (_perf.child_priority_flag("llama") or _BELOW_NORMAL) | _NO_WINDOW
            else:
                kw["preexec_fn"] = _linux_child_setup
            self.proc = subprocess.Popen(self.cmd(port), **kw)
            self.job = _WinJob()
            self.job.assign(self.proc)
            self.port = port
            t0 = time.time()
            while time.time() - t0 < load_timeout:
                if cancel is not None and cancel.is_set():
                    self.stop()
                    raise Cancelled()
                if pause is not None and pause.is_set():
                    self.stop()
                    raise Cancelled()
                if self.proc.poll() is not None:
                    last = "exited"
                    break
                try:
                    with _LOCAL.open(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                        if r.status == 200:
                            self.ram_base = free_ram_bytes()  # moc RAM ngay sau khi nap xong
                            return True
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.5)
            else:
                last = "not_ready"
            self.stop()
        raise ServerError(last or "no_port")

    def abort_request(self, kill_pending=False):
        """Cat request dang chay. Da co header (self._resp) -> shutdown socket.
        CHUA co header (server dang xu ly anh, co the vai phut) ma
        ``kill_pending`` -> tat tien trinh server: urlopen loi ngay (G3b
        MAJOR-V4: truoc day Dung phai cho toi han trang + 30 s)."""
        with self._resp_lock:
            r = self._resp
            pending = self._inflight
        if r is not None:
            # close() tu luong khac KHONG danh thuc recv() dang cho (Linux) ->
            # shutdown socket truoc, roi moi close.
            try:
                sock = r.fp.raw._sock  # http.client: SocketIO._sock
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:  # noqa: BLE001
                pass
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass
        elif kill_pending and pending:
            self.stop()

    def read_page(self, png, prompt, max_tokens, cancel=None, ram_watch=None, deadline=PAGE_TIMEOUT,
                  max_chars=None):
        """1 request / trang (stream) -> (text, finish, seconds). Loi -> PageReadError."""
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]
        if prompt:
            content.append({"type": "text", "text": prompt})
        body = {"messages": [{"role": "user", "content": content}], "temperature": 0,
                "max_tokens": int(max_tokens), "cache_prompt": False, "stream": True}
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        t0 = time.time()
        stop_reason = {}
        done = threading.Event()
        # HARDEN G6: may ngu giua trang -> gio nhay; t0b[0] doi theo de han trang
        # chi tinh thoi gian MAY THUC. self.suspended_s = tong giay ngu da thay.
        t0b = [t0]
        lastb = [t0]
        self.suspended_s = 0.0

        def _woke():
            return bool(self.suspended_s) or abs(time.time() - lastb[0]) > SUSPEND_GAP

        def _watch():
            # 1 s / lan (truoc 2 s): Dung / het han / RAM -> cat request, ke ca khi
            # server chua tra header (abort_request(kill_pending=True) tat server).
            while not done.wait(1.0):
                now = time.time()
                gap = now - lastb[0]
                lastb[0] = now
                if gap > SUSPEND_GAP or gap < -1.0:
                    t0b[0] += gap - 1.0
                    self.suspended_s += abs(gap)
                if cancel is not None and cancel.is_set():
                    stop_reason["r"] = "cancel"
                elif time.time() - t0b[0] > deadline:
                    stop_reason["r"] = "timeout"
                elif ram_watch is not None:
                    fr = ram_watch()
                    if fr is not None and ram_too_low(fr, self.ram_base):
                        stop_reason["r"] = "ram"
                        stop_reason["free"] = fr
                if stop_reason:
                    self.abort_request(kill_pending=True)
                    return

        wt = threading.Thread(target=_watch, daemon=True)
        parts, finish = [], None
        with self._resp_lock:
            self._inflight = True
        wt.start()
        try:
            r = None
            try:
                # Doc anh (prompt ~2200 token) tren CPU yeu co the > 2 phut truoc token dau
                # -> timeout socket = han 1 trang (luong _watch van cat som khi Dung/RAM/het han).
                r = _LOCAL.open(req, timeout=deadline + 30)
            except Exception as e:  # noqa: BLE001
                if not stop_reason and ((cancel is not None and cancel.is_set()) or self.cut_reason):
                    stop_reason["r"] = "cancel"
                if not stop_reason:
                    raise PageReadError("wake" if _woke() else "send", restart=True) from e
            if r is not None:
                with self._resp_lock:
                    self._resp = r
                try:
                    for raw in r:
                        line = raw.decode("utf-8", "replace").strip()
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            ev = json.loads(data)
                        except ValueError:
                            continue
                        ch = (ev.get("choices") or [{}])[0]
                        d = (ch.get("delta") or {}).get("content")
                        if d:
                            parts.append(d)
                        if ch.get("finish_reason"):
                            finish = ch["finish_reason"]
                        if len(parts) % 16 == 0 and parts:
                            txt = "".join(parts)
                            if looks_looping(txt):
                                stop_reason["r"] = "loop"
                                break
                            if max_chars and len(txt) > max_chars:
                                stop_reason["r"] = "too_long"
                                break
                except Exception as e:  # noqa: BLE001
                    if not stop_reason and ((cancel is not None and cancel.is_set()) or self.cut_reason):
                        stop_reason["r"] = "cancel"  # Dung / Tam dung: cat socket / tat server truc tiep
                    if not stop_reason:
                        raise PageReadError("wake" if _woke() else "conn", restart=True) from e
                finally:
                    with self._resp_lock:
                        self._resp = None
                    try:
                        r.close()
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            with self._resp_lock:
                self._inflight = False
            done.set()
        why = stop_reason.get("r")
        if why is None and cancel is not None and cancel.is_set():
            why = "cancel"
        if why == "cancel":
            raise Cancelled()
        if why == "ram":
            raise LowRam(stop_reason.get("free"))
        text = "".join(parts)
        if why is None and finish != "stop" and _woke():
            why = "wake"  # HARDEN G6: ket noi dut ngay sau khi may thuc day -> doc lai trang
        if why == "wake":
            raise PageReadError("wake", restart=True)
        if why == "timeout":
            raise PageReadError("timeout", restart=True)
        if why == "loop" or (why is None and looks_looping(text)):
            raise PageReadError("loop", restart=True)
        if why == "too_long" or (max_chars and len(text) > max_chars):
            raise PageReadError("too_long", restart=True)
        if finish == "length":
            raise PageReadError("length")
        if finish != "stop":
            # G3b MAJOR-V2: stream ket thuc (server chet / socket dong) ma KHONG co
            # finish_reason "stop" -> ban doc CUT, khong dung, khong ghi cache.
            raise PageReadError("cut", restart=True)
        if not text.strip():
            raise PageReadError("empty")
        return text, finish, round(time.time() - t0b[0], 1)

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None:
            self.abort_request()
            try:
                if p.poll() is None:
                    p.terminate()
                    try:
                        p.wait(10)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(10)
            except Exception:  # noqa: BLE001
                try:
                    p.kill()
                except Exception:  # noqa: BLE001
                    pass
        if self.job is not None:
            self.job.close()
            self.job = None
        if self._log is not None:
            try:
                self._log.close()
            except Exception:  # noqa: BLE001
                pass
            self._log = None


# ------------------------------------------------------------------ quan ly (1 cuon / dot)
_LIVE = set()  # moi LlamaServer dang song (de shutdown_all / atexit)
_LIVE_LOCK = threading.Lock()


class Manager:
    def __init__(self):
        self.lock = threading.RLock()
        self.server = None
        self.notify = None
        self.notified = set()
        self.disabled = None  # ly do da tat bo doc lan hai cho dot nay
        self.pause_requested = False
        self.pause_event = threading.Event()  # FIXC (NEW-MINOR-2): Tam dung dat trong luc NAP mo hinh
        self.cancel_event = threading.Event()
        self.busy = False
        self.page_label = threading.local()
        self.log = []  # (thoi diem, ma, tham so) - cho test/bao cao
        self.idle_timer = None
        self.job_active = False
        self.fail_streak = 0  # so trang loi LIEN TIEP cua bo doc lan hai (ngat mach)
        self.ram_log = []  # (thoi diem, nhan, RAM trong byte|None) - truoc nap / sau nap / moi trang

    # -- thong bao: dung 1 cau / loai / dot
    def _say(self, key, once=True, **kw):
        if once and key in self.notified:
            return
        self.notified.add(key)
        self.log.append((time.time(), key, kw))
        cb = self.notify
        if cb is not None:
            try:
                cb(key, kw)
            except Exception:  # noqa: BLE001
                pass

    # -- vong doi
    def begin_job(self, notify=None):
        with self.lock:
            self.notify = notify
            self.notified = set()
            self.disabled = None
            self.pause_requested = False
            self.pause_event = threading.Event()
            self.cancel_event = threading.Event()
            self.job_active = True
            self.fail_streak = 0
            self._cancel_idle()

    def end_job(self):
        with self.lock:
            self.job_active = False
            self._stop_server()
            self.pause_requested = False
            self.pause_event = threading.Event()
            self.cancel_event = threading.Event()
            self.disabled = None

    def request_pause(self):
        """Tam dung: dang doc 1 trang -> doc xong trang do roi tat server; khong doc
        -> tat ngay. FIXA (G3b MAJOR-V4): server CHUA tra header sau 2 s (dang xu ly
        anh, co the vai phut / treo toi het han) -> cat ngay, trang danh dau chua
        xong (Tiep tuc doc lai trang do)."""
        with self.lock:
            self.pause_requested = True
            self.pause_event.set()  # FIXC (NEW-MINOR-2): srv.start dang nap se thay + dung ngay
            if not self.busy:
                self._stop_server()
                return
            srv = self.server
        if srv is not None:
            threading.Thread(target=self._pause_cut, args=(srv,), daemon=True, name="ocr_vlm_pause").start()

    def _pause_cut(self, srv, grace=2.0):
        t0 = time.time()
        while time.time() - t0 < grace:
            if srv._resp is not None:
                return  # dang stream token -> doc xong trang nay (vai giay - vai phut)
            time.sleep(0.1)
        if self.pause_requested and srv._inflight and srv._resp is None:
            srv.cut_reason = "pause"
            srv.stop()

    def clear_pause(self):
        """Tiep tuc: bo co tam dung; neu Kỹ nhất da bi tat vi THIEU RAM hoac vi
        NGAT MACH (bo doc lan hai loi lien tuc) thi bat lai (cau bao noi "bấm Tiếp
        tục để bật lại / thử lại")."""
        with self.lock:
            self.pause_requested = False
            self.pause_event.clear()
            if self.disabled in ("low_ram_standard", "ram", "circuit"):
                self.disabled = None
                self.fail_streak = 0
                for k in ("ocr_vlm_fb_standard", "ocr_vlm_lowram_stop", "ocr_vlm_fb_paddle", "ocr_vlm_circuit"):
                    self.notified.discard(k)

    def cancel(self):
        """Dung: cat ngay request dang chay + tat server - KE CA khi server chua tra
        header (dang xu ly anh): khi dang doc thi tat tien trinh server (urlopen loi
        ngay; G3b MAJOR-V4). Tat trong luong rieng: nut Dung khong treo giao dien."""
        self.cancel_event.set()
        srv = self.server
        if srv is not None:
            srv.abort_request()
        with self.lock:
            if not self.busy:
                self._stop_server()
            elif srv is not None:
                threading.Thread(target=srv.stop, daemon=True, name="ocr_vlm_cancel").start()

    def shutdown_all(self):
        self.cancel_event.set()
        self._cancel_idle()
        with _LIVE_LOCK:
            live = list(_LIVE)
        for s in live:
            s.abort_request()
            s.stop()
            with _LIVE_LOCK:
                _LIVE.discard(s)
        self.server = None

    def _stop_server(self):
        s, self.server = self.server, None
        if s is not None:
            s.stop()
            with _LIVE_LOCK:
                _LIVE.discard(s)

    def _cancel_idle(self):
        t, self.idle_timer = self.idle_timer, None
        if t is not None:
            t.cancel()

    def _arm_idle(self):
        # Ngoai dot dich (vd doc lai 1 trang): tat server sau 120 s ranh.
        if self.job_active:
            return
        self._cancel_idle()
        t = threading.Timer(120, self._idle_stop)
        t.daemon = True
        self.idle_timer = t
        t.start()

    def _idle_stop(self):
        with self.lock:
            if not self.busy and not self.job_active:
                self._stop_server()

    def set_page(self, label):
        self.page_label.v = label

    def _label(self):
        return getattr(self.page_label, "v", None)

    # -- 1 trang
    def second_read(self, img, res, src_lang, settings):
        if (settings or {}).get("ocr_read_mode", DEFAULT_READ_MODE) != "best":
            return res
        if not (res.get("text") or "").strip():
            return res
        lang = lang_family(src_lang or res.get("ocr_lang_detected") or "")
        if src_lang == "auto" and res.get("ocr_lang_detected"):
            lang = lang_family(res["ocr_lang_detected"])
        min_conf = float((settings or {}).get("ocr_min_conf", 60))
        p = self._label()
        try:
            png, size = page_image_png(img)
        except Exception:  # noqa: BLE001
            self._say("ocr_vlm_page_fail", once=False, p=p or "?", why="error")
            return res
        sha = hashlib.sha256(png).hexdigest()
        # 1) da doc trang nay roi (Tiep tuc / khoi dong lai / buoc xuat PDF) -> khong doc lai
        for key in ("lighton1b", "paddle"):
            rec = self._cache_get(key, sha)
            if rec is not None and not vlm_too_short(rec["vlm_raw"], res.get("text"), lang):
                return self._apply(res, rec, key, lang, min_conf, p, cached=True)
        with self.lock:
            if self.disabled:
                # FIX-F9 (ROOTCAUSE-2b item 6c): cac trang sau trong cung job van phai NOI
                # RO la dang dung Chuẩn vi thieu RAM (truoc: return res im lang).
                if self.disabled in ("low_ram_standard", "ram"):
                    return self._warn_lowram(res, free_ram_bytes())
                return res
            if self.cancel_event.is_set():
                return self._mark_incomplete(res, p)
            installed = {k: is_installed(k) for k in MODELS}
            srv = self.server
            if srv is not None and not srv.alive():
                self._stop_server()
                srv = None
            if srv is not None and srv.threads != _llama_threads():
                # P5: che do toc do doi (Nhuong may -t 2 / Toan luc -t 4) - -t chi
                # doc luc khoi dong -> khoi lai server GIUA 2 trang (trang truoc da
                # doc xong; ket qua cac trang da doc nam trong cache, khong doc lai).
                self.thread_restarts = getattr(self, "thread_restarts", []) + [(srv.threads, _llama_threads())]
                self._stop_server()
                srv = None
            if srv is None:
                fr0 = free_ram_bytes()
                key, why = choose_reader(fr0, installed)
                if key is None:
                    self._fallback_standard(why)
                    # FIX-F9 (ROOTCAUSE-2b item 6c): RAM guard (3.3 GB) ve Chuẩn -> NOI RO
                    # qua warnings cua trang (truoc: chi _say, khong co callback thi im lang).
                    if why == "low_ram_standard":
                        return self._warn_lowram(res, fr0)
                    return res
                if why == "low_ram":
                    self._say("ocr_vlm_fb_paddle")
                elif why == "no_lighton":
                    self._say("ocr_vlm_no_lighton_paddle")
                srv = LlamaServer(key, log_path=os.path.join(cache_dir(key), "server.log"))
                srv.ram_before = fr0
                self._ram_note(srv, "before_load", fr0)
                with _LIVE_LOCK:
                    _LIVE.add(srv)
                self.server = srv
                need_start = True
            else:
                need_start = False
            self.busy = True
            cancel_ev = self.cancel_event
        if need_start:
            # Nap mo hinh (co the vai phut) NGOAI khoa: Tam dung/Dung tu GUI khong bi treo.
            try:
                srv.start(cancel=cancel_ev, pause=self.pause_event)
            except Cancelled:
                with self.lock:
                    self.busy = False
                    self._stop_server()
                return self._mark_incomplete(res, p)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.busy = False
                    self._stop_server()
                    self.disabled = "server"
                self._say("ocr_vlm_srv_fail", why=(str(e) if isinstance(e, ServerError) else "error"))
                return res
            self._ram_note(srv, "after_load", srv.ram_base)
        # FIXC (NEW-MINOR-2): Tam dung dat GIUA luc nap xong va luc doc trang
        # (nap vua xong truoc khi user bam) -> khong doc trang nay, danh dau
        # chua xong de Tiep tuc doc lai (nhu khi Dung giua luc doc).
        if self.pause_requested:
            with self.lock:
                self.busy = False
                self._stop_server()
            return self._mark_incomplete(res, p)
        # RAM truoc MOI trang (ke ca trang dau ngay sau khi nap): luat ram_too_low
        fr = free_ram_bytes()
        self._ram_note(srv, f"page {p or '?'}", fr)
        if ram_too_low(fr, srv.ram_base):
            with self.lock:
                self.busy = False
                self._stop_server()
                self.disabled = "ram"
            self._say("ocr_vlm_lowram_stop", gb=f"{fr / GIB:.1f}", p=p or "?")
            # FIX-F9 (ROOTCAUSE-2b item 6c): dung giua chung vi thieu RAM -> NOI RO qua warnings.
            return self._warn_lowram(res, fr)
        key = srv.key
        spec = MODELS[key]
        cb = self.notify
        if cb is not None:
            try:
                cb("stage_ocr_vlm", {"p": p or ""})
            except Exception:  # noqa: BLE001
                pass
        try:
            mt = max_tokens_for(res, lang, size)
            text, finish, secs = srv.read_page(
                png, spec["prompt"], mt, cancel=cancel_ev, ram_watch=free_ram_bytes,
                max_chars=3 * len(res.get("text") or "") + 600)
            if vlm_too_short(text, res.get("text"), lang):
                raise PageReadError("short")  # ban doc thieu bat thuong -> khong dung, khong cache
        except Cancelled:
            with self.lock:
                self.busy = False
                self._stop_server()
            return self._mark_incomplete(res, p)
        except LowRam as e:
            with self.lock:
                self.busy = False
                self._stop_server()
                self.disabled = "ram"
            self._say("ocr_vlm_lowram_stop", gb=f"{(e.free or 0) / GIB:.1f}", p=p or "?")
            # FIX-F9 (ROOTCAUSE-2b item 6c): het RAM giua luc doc -> NOI RO qua warnings.
            return self._warn_lowram(res, e.free)
        except PageReadError as e:
            with self.lock:
                self.busy = False
                if e.restart:
                    self._stop_server()
                elif self.pause_requested:
                    self._stop_server()
            if e.why == "wake" and not getattr(self, "_wake_retry", False):
                # HARDEN G6: may vua ngu/thuc day lam dut ket noi -> doc lai trang
                # nay 1 lan bang server moi (khong bao loi, khong tinh ngat mach).
                self._wake_retry = True
                try:
                    return self.second_read(img, res, src_lang, settings)
                finally:
                    self._wake_retry = False
            # "wake" lan 2: hien nhu "kết nối bị ngắt" (i18n da co khoa ocr_vlm_why_conn)
            self._say("ocr_vlm_page_fail", once=False, p=p or "?", why="conn" if e.why == "wake" else e.why)
            self._count_fail(e.why, p)
            return res
        except Exception:  # noqa: BLE001
            with self.lock:
                self.busy = False
                self._stop_server()
            self._say("ocr_vlm_page_fail", once=False, p=p or "?", why="error")
            self._count_fail("error", p)
            return res
        self.fail_streak = 0
        rec = {"version": model_version(key), "model": key, "sha256_png": sha, "img_size": list(size),
               "prompt": spec["prompt"], "max_tokens": mt, "ctx": CTX, "finish": finish,
               "seconds": secs, "page": p, "vlm_raw": text, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        try:
            _atomic_write_json(os.path.join(cache_dir(key), sha + ".json"), rec)
        except OSError:
            pass
        with self.lock:
            self.busy = False
            if self.pause_requested or self.cancel_event.is_set():
                self._stop_server()
            else:
                self._arm_idle()
        return self._apply(res, rec, key, lang, min_conf, p, cached=False)

    def _count_fail(self, why, p):
        """Ngat mach (G3b MAJOR-V5; FIXC G3c NEW-MAJOR-2 them \"length\" /
        \"empty\"): >= FAIL_STREAK_MAX trang loi LIEN TIEP (chet / khong ket
        noi / het han / lap / cut / thieu / loi bat ngo / doc toi gioi han
        token / ban doc rong) -> tat bo doc lan hai cho phan con lai cua dot
        + 1 cau bao; Tiep tuc (clear_pause) bat lai. \"length\" = mo hinh sinh
        toi max_tokens o MOI trang (lau nhat co the/trang) ma khong xong trang
        nao - khong ngat thi ca cuon 300 trang chay het han muc tung trang."""
        if why not in ("send", "conn", "wake", "timeout", "loop", "too_long", "cut", "short", "error",
                       "length", "empty"):
            return
        with self.lock:
            self.fail_streak += 1
            if self.fail_streak < FAIL_STREAK_MAX or self.disabled:
                return
            self.disabled = "circuit"
            self._stop_server()
        self._say("ocr_vlm_circuit", n=self.fail_streak, p=p or "?")

    def _ram_note(self, srv, what, fr):
        """Ghi RAM trong (truoc nap / sau nap / moi trang) vao self.ram_log va
        <cache_dir>/ram.log (de do that tren Windows)."""
        self.ram_log.append((time.time(), what, fr))
        try:
            d = cache_dir(srv.key)
            os.makedirs(d, exist_ok=True)
            gb = "?" if fr is None else f"{fr / GIB:.2f}"
            with open(os.path.join(d, "ram.log"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {srv.key} {what}: free={gb} GiB\n")
        except OSError:
            pass

    def _cache_get(self, key, sha):
        fp = os.path.join(cache_dir(key), sha + ".json")
        try:
            with open(fp, encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            return None
        if rec.get("version") != model_version(key) or rec.get("prompt") != MODELS[key]["prompt"]:
            return None
        if not (rec.get("vlm_raw") or "").strip():
            return None
        if rec.get("finish") != "stop":
            return None  # ban ghi cu bi CAT CUT (server chet giua stream) -> doc lai
        return rec

    def _apply(self, res, rec, key, lang, min_conf, p, cached):
        new, stats = merge_into_result(res, vlm_clean(rec["vlm_raw"]), lang, min_conf,
                                       rule=MODELS[key]["rule"])
        new["ocr_vlm"] = {"model": key, "cached": cached, "rule": stats["rule"],
                          "replaced": stats["replaced"], "flagged": stats["flagged"],
                          "granularity": stats["granularity"], "seconds": rec.get("seconds")}
        new["ocr_vlm"]["suggested"] = len(stats.get("suggested") or [])
        if stats.get("suggested"):
            from .warn_i18n import wmsg

            pairs = ", ".join(f"{r['from']}→{r['to']}" for r in stats["suggested"][:12])
            n = len(stats["suggested"])
            new.setdefault("warnings", []).append(wmsg("ocr_vlm_flagged", n=n, pairs=pairs))
            if not cached:
                self._say("ocr_vlm_flagged", once=False, p=p or "?", n=n, pairs=pairs)
        return new

    def _mark_incomplete(self, res, p):
        new = dict(res)
        new["ocr_vlm_incomplete"] = True
        self._say("ocr_vlm_cancelled", once=False, p=p or "?")
        return new

    def _fallback_standard(self, why):
        self.disabled = why or "standard"
        if why == "no_model":
            self._say("ocr_vlm_no_model")
        else:
            self._say("ocr_vlm_fb_standard")

    def _warn_lowram(self, res, free):
        """FIX-F9 (ROOTCAUSE-2b item 6c): RAM guard ve Chuẩn -> phai NOI RO cho user qua
        warnings cua trang (kenh ben vung, toi duoc QA panel / bao cao), khong chi _say
        (chi toi GUI callback neu co - chay script/headless thi im lang). Tra res moi
        (khong sua res goc). free: byte con trong | None."""
        try:
            from .warn_i18n import wmsg

            gb = f"{free / GIB:.1f}" if free else "?"
            new = dict(res)
            ws = list(new.get("warnings") or [])
            ws.append(wmsg("ocr_vlm_lowram", gb=gb))
            new["warnings"] = ws
            return new
        except Exception:  # noqa: BLE001 - canh bao khong bao gio lam hong trang
            return res


MANAGER = Manager()


def second_read(img, res, src_lang, settings):
    """Goi tu ocr_engine.ocr_page. Moi loi -> giu ket qua Chuan (khong bao gio nem)."""
    try:
        return MANAGER.second_read(img, res, src_lang, settings)
    except Exception as e:  # noqa: BLE001
        try:
            from .error_codes import log_event

            log_event("WARNING", "E-OCR-02", f"ocr_vlm: {type(e).__name__}: {e}"[:300], {"layer": "ocr_vlm"})
        except Exception:  # noqa: BLE001
            pass
        MANAGER._say("ocr_vlm_page_fail", once=False, p=MANAGER._label() or "?", why="error")
        return res


def begin_job(notify=None):
    MANAGER.begin_job(notify)


def end_job():
    MANAGER.end_job()


def request_pause():
    MANAGER.request_pause()


def clear_pause():
    MANAGER.clear_pause()


def cancel():
    MANAGER.cancel()


def shutdown_all():
    MANAGER.shutdown_all()


def set_page(label):
    MANAGER.set_page(label)


def job_active():
    return bool(MANAGER.job_active)


def live_servers():
    with _LIVE_LOCK:
        return [s for s in _LIVE if s.alive()]


def _register_ui_strings():
    """Cau bao moi cua FIXA (ngat mach, ly do 'cut'/'short') -> i18n.STRINGS
    (giao dien hien qua App._vlm_on_notice -> self.t(key)). Chuoi goc nam o
    warn_i18n.TEMPLATES (vi/en/fr); i18n.py da co thi KHONG ghi de."""
    try:
        from . import i18n
        from .warn_i18n import TEMPLATES

        for key in ("ocr_vlm_circuit", "ocr_vlm_why_cut", "ocr_vlm_why_short"):
            for lg in ("vi", "en", "fr"):
                tbl = i18n.STRINGS.get(lg)
                if tbl is not None and key not in tbl:
                    tbl[key] = TEMPLATES[key][lg]
    except Exception:  # noqa: BLE001
        pass


def _apply_live_priority():
    """P5: Nhuong may <-> Toan luc -> doi NGAY do uu tien llama-server dang chay
    (SetPriorityClass tren handle tien trinh; -t thi doi giua 2 trang)."""
    if not sys.platform.startswith("win"):
        return
    from . import perf_policy as _perf

    cls = _perf.child_priority_flag("llama") or _BELOW_NORMAL
    for s in live_servers():
        try:
            import ctypes

            ctypes.windll.kernel32.SetPriorityClass(int(s.proc._handle), cls)
        except Exception:  # noqa: BLE001
            pass


def _perf_register():
    try:
        from . import perf_policy as _perf

        _perf.on_priority(_apply_live_priority)
    except Exception:  # noqa: BLE001
        pass


_register_ui_strings()
_perf_register()
atexit.register(shutdown_all)
