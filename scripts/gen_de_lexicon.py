"""Sinh app/de_lexicon.py (FIXI-S 2026-11-27, G3h H-9) tu danh sach tu
(lstm-word-dawg) cua Tesseract deu.traineddata (Apache-2.0) - cung cach lam
app/en_lexicon.py / app/word_lexicon.py.

    combine_tessdata -u deu.traineddata deu.
    dawg2wordlist deu.lstm-unicharset deu.lstm-word-dawg deu_words.txt
    python scripts/gen_de_lexicon.py deu_words.txt app/de_lexicon.py

(Danh sach tu trong file tessdata_fast va tessdata_best la mot - da doi chieu
tren eng: 338.080 tu, trung tung tu.)

DE_WORDS = moi tu tieng Duc (chu cai, co the co ' hoac -), viet thuong, NFC.
Dung cho luat S (app/ocr_vlm.replace_ok): chu OCR la tu tieng Duc hop le
('Hirn', 'Niere') -> khong thay (chi to vang), ke ca tren trang en/fr/vi.
"""
import sys
import unicodedata

src, dst = sys.argv[1], sys.argv[2]
de = set()
for w in open(src, encoding="utf-8"):
    lw = unicodedata.normalize("NFC", w.strip()).lower()
    if lw and all(ch.isalpha() or ch in "'’-" for ch in lw) and any(ch.isalpha() for ch in lw):
        de.add(lw)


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
        "# Generated (fix45 FIXI-S) by scripts/gen_de_lexicon.py from the word list\n"
        "# (lstm-word-dawg) inside Tesseract deu.traineddata (tesseract-ocr/tessdata,\n"
        "# Apache-2.0), extracted with combine_tessdata -u + dawg2wordlist.\n"
        "# Do not edit by hand.\n"
        '"""Tu dien tieng Duc cho luat S (app/ocr_vlm.replace_ok): chu OCR la tu\n'
        'tieng Duc hop le -> khong thay, chi to vang.\n\n'
        'DE_WORDS = tu tieng Duc, viet thuong, NFC (giu umlaut / ß)."""\n\n'
    )
    f.write('DE_WORDS = frozenset(\n    """\n' + block(de) + '\n""".split()\n)\n')
print(len(de), "DE_WORDS")
