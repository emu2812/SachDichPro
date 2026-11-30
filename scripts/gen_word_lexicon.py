"""Sinh app/word_lexicon.py (FIXG-S 2026-11-27) tu danh sach tu (lstm-word-dawg)
cua Tesseract tessdata_best (Apache-2.0) - cung cach lam app/en_lexicon.py.

    combine_tessdata -u eng.traineddata eng.
    dawg2wordlist eng.lstm-unicharset eng.lstm-word-dawg eng_words.txt
    combine_tessdata -u fra.traineddata fra.
    dawg2wordlist fra.lstm-unicharset fra.lstm-word-dawg fra_words.txt
    python scripts/gen_word_lexicon.py eng_words.txt fra_words.txt app/word_lexicon.py

EN_SHORT = tu tieng Anh 1-3 chu cai ASCII (en_lexicon chi giu >= 4 chu).
FR_WORDS = moi tu tieng Phap (chu cai, co the co ' hoac -), viet thuong, NFC.
Dung cho luat S (app/ocr_vlm): chu OCR la tu hop le -> khong thay."""
import re
import sys
import unicodedata

eng, fra, dst = sys.argv[1], sys.argv[2], sys.argv[3]


def load(p):
    return [unicodedata.normalize("NFC", w.strip()) for w in open(p, encoding="utf-8") if w.strip()]


short = {w.lower() for w in load(eng) if re.fullmatch(r"[A-Za-z]{1,3}", w)}
fr = set()
for w in load(fra):
    lw = w.lower()
    if all(ch.isalpha() or ch in "'’-" for ch in lw) and any(ch.isalpha() for ch in lw):
        fr.add(lw)


def block(ws):
    ws = sorted(ws)
    lines, cur = [], ""
    for w in ws:
        if len(cur) + len(w) + 1 > 78:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)


with open(dst, "w", encoding="utf-8") as f:
    f.write(
        "# Generated (fix45 FIXG-S) by scripts/gen_word_lexicon.py from the word lists\n"
        "# (lstm-word-dawg) inside tessdata_best eng.traineddata and fra.traineddata\n"
        "# (tesseract-ocr/tessdata_best, Apache-2.0), extracted with combine_tessdata -u +\n"
        "# dawg2wordlist. Do not edit by hand.\n"
        '"""Tu dien bo sung cho luat S (app/ocr_vlm.valid_word).\n\n'
        "EN_SHORT = tu tieng Anh 1-3 chu cai (en_lexicon.py chi co tu >= 4 chu).\n"
        'FR_WORDS = tu tieng Phap, viet thuong, NFC (giu dau).\"\"\"\n\n'
    )
    f.write('EN_SHORT = frozenset(\n    """\n' + block(short) + '\n""".split()\n)\n\n')
    f.write('FR_WORDS = frozenset(\n    """\n' + block(fr) + '\n""".split()\n)\n')
print(len(short), "EN_SHORT,", len(fr), "FR_WORDS")
