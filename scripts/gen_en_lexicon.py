"""Sinh app/en_lexicon.py tu danh sach tu (lstm-word-dawg) cua Tesseract
tessdata_best eng.traineddata (Apache-2.0) - cung cach lam app/vi_lexicon.py.

    combine_tessdata -u eng.traineddata eng.
    dawg2wordlist eng.lstm-unicharset eng.lstm-word-dawg words.txt
    python scripts/gen_en_lexicon.py words.txt app/en_lexicon.py

Chi giu tu chu cai ASCII >= 4 ky tu (chi dung de nhan dien TEN RIENG viet IN
HOA / Hoa dau >= 4 chu cai - xem app/en_lexicon.py)."""
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
words = [w.strip() for w in open(src, encoding="utf-8") if w.strip()]
alpha = re.compile(r"^[A-Za-z]{4,}$")
low = {w for w in words if alpha.match(w) and w.islower()}
cap = {w.lower() for w in words if alpha.match(w) and w[0].isupper() and (w[1:].islower() or w[1:].isupper())}
cap_only = cap - low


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
        "# Generated (fix45 final S1) by scripts/gen_en_lexicon.py from the word list\n"
        "# (lstm-word-dawg) inside tessdata_best eng.traineddata (tesseract-ocr/\n"
        "# tessdata_best, Apache-2.0), extracted with combine_tessdata -u +\n"
        "# dawg2wordlist. ASCII letters only, >= 4 letters. Do not edit by hand.\n"
        '"""Tu dien tieng Anh cua chinh mo hinh Tesseract eng.\n\n'
        "EN_LOWER   = tu co dang viet THUONG (tu thuong: heart, medical, marsh).\n"
        "EN_CAP_ONLY = tu CHI co dang Viet Hoa / IN HOA, khong co dang thuong\n"
        "              (ten rieng: Northgate, Elsevier, Lippincott, Holloway).\n"
        'Chi dung de PHAN BIET ten rieng voi tu thuong (app/offline_quality.en_proper_name)."""\n\n'
    )
    f.write('EN_LOWER = frozenset(\n    """\n' + block(low) + '\n""".split()\n)\n\n')
    f.write('EN_CAP_ONLY = frozenset(\n    """\n' + block(cap_only) + '\n""".split()\n)\n')
print(len(words), "->", len(low), "lower,", len(cap_only), "cap-only")
