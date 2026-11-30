"""Am tiet tieng Viet HOP LE theo quy tac chinh ta (FIXG-S 2026-11-27).

Dung cho luat S (app/ocr_vlm.replace_ok): chu OCR goc la am tiet tieng Viet
hop le -> KHONG BAO GIO thay bang chu VLM (chi to vang). Bo sung cho
app/vi_lexicon.TESS_WORDS (tu dien cua mo hinh Tesseract vie, 4.143 muc - thieu
nhieu am tiet that, vd 'lẩn'): mot chuoi duoc coi la am tiet hop le khi tach
duoc thanh PHU AM DAU + VAN (theo bang duoi) va THANH dieu hop le voi van.

Nguon: quy tac chinh ta tieng Viet chuan (bang phu am dau 27 dang viet, bang
van, luat c/k/q, g/gh, ng/ngh, luat van tac p/t/c/ch chi mang thanh sac/nang).
Ma nay tu viet (AGPL-3.0 nhu app), khong dung du lieu ben ngoai.

Co chu y RONG TAY: mot chuoi dung chinh ta nhung it gap (vd 'kiếu') cung bi coi
la hop le -> luat S khong thay (chi to vang). Day la phia an toan: mat 1 lan sua
dung (van vang) thay vi co the in sai 1 tu co nghia.
"""
import unicodedata

# dau THANH (tach khoi dau phu nguyen am a/ă/â, e/ê, o/ô/ơ, u/ư)
_TONES = {
    "\u0300": "huyen", "\u0301": "sac", "\u0309": "hoi", "\u0303": "nga", "\u0323": "nang",
    "\u0340": "huyen", "\u0341": "sac",
}

_INITIALS = (
    "ngh", "ng", "nh", "ch", "gh", "gi", "kh", "ph", "qu", "th", "tr",
    "b", "c", "d", "đ", "g", "h", "k", "l", "m", "n", "p", "r", "s", "t", "v", "x", "",
)

_A_RHYMES = (
    "a ac ach ai am an ang anh ao ap at au ay "
    "ă ăc ăm ăn ăng ăp ăt "
    "â âc âm ân âng âp ât âu ây"
).split()
_E_RHYMES = "e ec em en eng eo ep et".split()

_RHYMES = set(
    _A_RHYMES + _E_RHYMES + (
        "ê êch êm ên ênh êp êt êu "
        "i ia ich iêc iêm iên iêng iêp iêt iêu im in inh ip it iu "
        "o oc oi om on ong ooc oong op ot "
        "ô ôc ôi ôm ôn ông ôp ôt "
        "ơ ơi ơm ơn ơp ơt "
        "u ua uc uê uêch uênh ui um un ung uơ uôc uôi uôm uôn uông uôt up ut "
        "uy uya uych uyên uyêt uynh uyp uyt uyu "
        "ư ưa ưc ưi ưm ưn ưng ươ ươc ươi ươm ươn ương ươp ươt ươu ưt ưu "
        "y yêm yên yêt yêu ych ynh yt"
    ).split()
)
# am dem o/u + van a/ă/e (oa, oan, oăn, oe, uê... va dang sau 'qu': quan = qu+an)
_RHYMES |= {"o" + r for r in _A_RHYMES if r[0] in "aă"} | {"o" + r for r in _E_RHYMES}
_RHYMES |= {"u" + r for r in _A_RHYMES} | {"u" + r for r in _E_RHYMES}

_STOP_FINALS = ("p", "t", "c", "ch")
_FRONT = ("i", "e", "ê", "y")  # sau k/gh/ngh


def _strip_tone(s):
    """-> (am tiet khong dau THANH (NFC, giu dau phu), danh sach dau thanh)."""
    tones = []
    out = []
    for ch in unicodedata.normalize("NFD", s):
        if ch in _TONES:
            tones.append(_TONES[ch])
        else:
            out.append(ch)
    return unicodedata.normalize("NFC", "".join(out)), tones


def _initial_ok(ini, rhyme):
    first = rhyme[:1]
    if ini == "k":
        return first in _FRONT
    if ini in ("gh", "ngh"):
        return first in ("i", "e", "ê")
    if ini == "c":
        return first not in _FRONT
    if ini in ("g", "ng"):
        return first not in ("e", "ê") and not (ini == "g" and first == "i")
    if ini == "q":
        return False
    if ini == "qu":
        return first not in ("u", "o")  # 'quu', 'quo' khong co
    return True


def is_syllable(word):
    """True khi ``word`` (1 am tiet, khong dau cau) dung chinh ta tieng Viet."""
    w = unicodedata.normalize("NFC", word or "").lower()
    if not w or len(w) > 8 or not all(ch.isalpha() for ch in w):
        return False
    base, tones = _strip_tone(w)
    if len(tones) > 1:
        return False
    tone = tones[0] if tones else "ngang"
    for ini in _INITIALS:
        if not base.startswith(ini):
            continue
        rhyme = base[len(ini):]
        cands = [rhyme]
        if ini == "gi":  # 'gì' = gi + i, 'gìn' = gi + in, 'giá' = gi + a
            cands.append("i" + rhyme)
        for r in cands:
            if r not in _RHYMES or not _initial_ok(ini, r):
                continue
            if r.endswith(_STOP_FINALS) and tone not in ("sac", "nang"):
                continue
            return True
    return False
