"""FIXEYE F4 (EYEBALL 01/12/2026, 4 file Word/Excel that cua nguoi dung, Viet -> Anh):
Google dich sai IM LANG chu viet tat / diem so / ten nguoi tieng Viet:
  "KN" (khang nguyen) -> "skills", "TB mast" -> "TB (lao) mast", "MD ĐH" -> "university MD",
  "ĐHY" -> "Cardinal University", "1,5đ" (diem) -> "1.5 VND", "Thoa" -> "Dao",
  "Điều" -> "Article", "Hoa, Hương" -> "Flower, Incense", "Giờ" -> "Now", "Thứ" -> "Stuff".

Nguyen tac (luat nguoi dung "tha giu lai con hon sua sai"): cai gi khong dich chac dung thi
GIU NGUYEN (nguoi doc chuyen nganh van hieu "KN", "1,5đ", ten nguoi) - khong doan nghia.
  * protect_vi_source(): chu viet tat IN HOA khong phai am tiet tieng Viet (KN, TB, ĐHY,
    YHCT-YHDP...) + diem "1,5đ" + ten nguoi trong ngoac "(Điều)" -> placeholder (giu goc).
  * name_cell(): o/doan CHI gom ten nguoi Viet ("Thoa", "Điều, Huyền, Khoa") -> giu goc.
  * cell_word(): o 1 tu tieu de bang lich (Thứ/Giờ/Ngày...) -> tu dien nho, dung nghia.
  * lone_word(): o 1-2 tu viet hoa con lai -> dich nhung DANH DAU vang (thieu ngu canh).
Chi ap dung khi ngon ngu GOC la tieng Viet.
"""

import re
import unicodedata

from .vi_syllable import is_syllable

_VI_UP = "A-ZĐÀ-ỸÂĂÊÔƠƯÁÉÍÓÚÝÃẼĨÕŨỸẠ-ỹ"
# Tu IN HOA 2-6 ky tu (co the kem so: TAP1, CD4) - tach theo ranh gioi chu.
_CAPS_RE = re.compile(r"(?<![\w])([A-ZĐ][A-ZĐ0-9]{1,5})(?![\w])")
# Diem "1,5đ" / "1,0 đ" / "(1.5 đ)" / "10đ" - KHONG doi (diem hay tien deu giu goc).
_SCORE_RE = re.compile(r"(?<![\w.,])\d{1,3}(?:[.,]\d{1,2})?\s?đ(?![\w])", re.IGNORECASE)

# Ten rieng (ten goi) tieng Viet thuong gap - nhieu ten trung tu thuong (Hoa = hoa, Điều = dieu,
# Thoa = xoa...) nen Google dich nham. Danh sach tu du lieu ten pho bien, khong phai bo kiem tra.
VI_GIVEN_NAMES = frozenset("""
an anh ánh bảo bích bình cầm châu chi chinh chung cúc cường dân diễm diệp diệu dịu dung dũng
duy duyên dương đào đạt điều điệp định đông đức giang giao hà hạ hải hân hằng hạnh hào hậu hiền
hiển hiếu hiệp hòa hoà hoa hoài hoan hoàn hoàng hồng huệ hùng hưng hương hường huy huyền khang
khanh khánh khiêm khoa khôi khuê kiên kiều kim lài lam lan lâm liên liễu linh loan lộc lợi long
luân lực lương ly lý mai mạnh minh my mỹ nam nga ngân nghĩa ngọc nguyên nguyệt nhàn nhân nhật nhi
nhung như oanh phát phong phú phúc phụng phương phượng quân quang quế quốc quý quyên quỳnh sang
sâm sơn sương tài tâm tân thạch thái thắm thắng thanh thành thảo thắm thi thịnh thoa thơ thoại thu
thuận thủy thúy thùy thương thy tiên tiến tín toàn trà trang trâm trí trinh trọng trúc trung
tú tuấn tuệ tùng tường tuyền tuyết uyên vân văn vi việt vinh vũ vy xuân yến
""".split())

# O 1 tu tieu de bang / lich (Viet -> Anh): nghia trong NGU CANH bang (Google dich tu don
# "Giờ" -> "Now", "Thứ" -> "Stuff"). Chi dung khi CA o dung bang tu nay.
_CELL_WORDS_EN = {
    "thứ": "Day", "giờ": "Time", "ngày": "Date", "tháng": "Month", "năm": "Year", "tuần": "Week",
    "buổi": "Session", "ca": "Shift", "phòng": "Room", "lớp": "Class", "tổ": "Team", "nhóm": "Group",
    "tiết": "Period", "điểm": "Points", "tổng": "Total", "stt": "No.", "tt": "No.",
    "họ tên": "Full name", "họ và tên": "Full name", "ghi chú": "Notes", "nội dung": "Content",
    "địa điểm": "Location", "giảng viên": "Lecturer", "người dạy": "Teacher", "thời gian": "Time",
}


def is_vi_source(src, text):
    s = str(src or "").lower()
    if s.startswith("vi"):
        return True
    if s not in ("", "auto"):
        return False
    t = unicodedata.normalize("NFC", text or "")
    return bool(re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", t, re.IGNORECASE))


def _caps_abbr(tok):
    """Tu IN HOA nay la chu viet tat (khong phai am tiet tieng Viet viet hoa nhu 'ĐỀ', 'THI')?"""
    letters = re.sub(r"[0-9]", "", tok)
    if len(letters) < 2:
        return False
    if re.search(r"\d", tok):
        return True  # TAP1, CD4, IL2
    return not is_syllable(letters.lower())


def _name_token(tok):
    """1 ten nguoi: 1-3 am tiet viet hoa (am tiet cuoi la ten goi pho bien) + chu cai dau
    tuy chon ('Bình C')."""
    parts = tok.split()
    if not parts or len(parts) > 4:
        return False
    if len(parts) >= 2 and len(parts[-1]) == 1 and parts[-1].isupper():
        parts = parts[:-1]  # "Bình C" (chu cai phan biet 2 nguoi trung ten)
    for p in parts:
        if not (p[:1].isupper() and p[1:].islower() and is_syllable(p.lower())):
            return False
    return parts[-1].lower() in VI_GIVEN_NAMES


def name_cell(text):
    """O / doan CHI gom ten nguoi Viet, ngan bang dau phay: 'Thoa' / 'Điều, Huyền, Khoa' /
    'Thoa, Nga, Bình C' -> True (giu nguyen, khong dich)."""
    t = unicodedata.normalize("NFC", (text or "").strip())
    if not t or len(t) > 80 or "\n" in t:
        return False
    toks = [x.strip() for x in re.split(r"\s*[,;/]\s*|\s+-\s+", t) if x.strip()]
    return bool(toks) and all(_name_token(x) for x in toks)


def cell_word(text, dst):
    """O chi gom 1 tu tieu de bang (Thứ/Giờ/...) -> ban dich dung nghia bang (hoac None)."""
    if not str(dst or "").lower().startswith("en"):
        return None
    t = unicodedata.normalize("NFC", (text or "").strip())
    m = re.fullmatch(r"([^\W\d_][^\W\d_ ]*(?: [^\W\d_]+){0,2})(\s*[:.]?)", t)
    if not m:
        return None
    w = _CELL_WORDS_EN.get(m.group(1).lower())
    if w is None:
        return None
    if m.group(1).isupper():
        w = w.upper()
    return w + m.group(2)


def lone_word(text):
    """O 1-2 tu tieng Viet viet hoa dung mot minh (khong so, khong dau cau): Google dich thieu
    ngu canh de sai -> van dich nhung DANH DAU vang de nguoi dung xem."""
    t = unicodedata.normalize("NFC", (text or "").strip())
    parts = t.split()
    if not 1 <= len(parts) <= 2:
        return False
    if not parts[0][:1].isupper():
        return False
    return all(re.fullmatch(r"[^\W\d_]+", p) and is_syllable(p.lower()) for p in parts)


# FIXEYE-4 (FULLREAD 01/12: G2 tr.2/7 + Word 2 that): chu viet tat Y KHOA tieng Viet giu nguyen sang
# ban tieng Anh -> nguoi doc Anh khong hieu ("infusion TM", "KN.A", "hệ MD"). Trong CAU VAN (>= 4 tu)
# cua tai lieu y khoa: viet DAY DU tieng Viet truoc khi gui -> Google dich dung nghia trong ngu canh.
VI_MED_ABBR = {
    "KN": "kháng nguyên", "KT": "kháng thể", "VK": "vi khuẩn", "KST": "ký sinh trùng",
    "MD": "miễn dịch", "BC": "bạch cầu", "TB": "tế bào", "NST": "nhiễm sắc thể", "TM": "tĩnh mạch",
    "HC": "hồng cầu", "ĐTB": "đại thực bào", "ĐH": "đặc hiệu",
}
# "ĐH" (dac hieu) chi khi dung sau "MD"/"miễn dịch" ("MD ĐH"), con lai co the la "đại học".
# "TB" sau cac tu nay = "trung bình" (diem TB) -> giu.
_TB_AVG_PREV = {"điểm", "mức", "giá", "trị", "loại", "lực", "khá"}
_ABBR_TOK_RE = re.compile(r"(?<![\w-])(" + "|".join(sorted(VI_MED_ABBR, key=len, reverse=True)) + r")(?![\w-])")


def expand_vi_med_abbr(text):
    """Viet day du chu viet tat y khoa tieng Viet trong cau van (>= 4 tu). Tra (text, so lan)."""
    t = text or ""
    if len(re.findall(r"[^\W\d_]+", t)) < 4:
        return t, 0
    n = [0]

    def _rep(m):
        tok = m.group(1)
        before = t[: m.start()]
        prev = re.findall(r"[^\W\d_]+", before)
        pw = prev[-1].lower() if prev else ""
        if tok == "ĐH" and not (pw == "md" or before.rstrip().lower().endswith("miễn dịch")):
            return tok
        if tok == "TB" and pw in _TB_AVG_PREV:
            return tok
        n[0] += 1
        return VI_MED_ABBR[tok]

    out = _ABBR_TOK_RE.sub(_rep, t)
    if n[0]:
        out = re.sub(r"(kháng nguyên|kháng thể)\.(?=[A-Z]\b)", r"\1 ", out)
    return out, n[0]


def protect_vi_source(text, slots, slot_open, slot_close="__", medical=False):
    """Che chu viet tat IN HOA / diem 'xđ' / ten trong ngoac bang placeholder (giu goc)."""
    if medical:
        text, _n = expand_vi_med_abbr(text)

    def _slot(v):
        key = f"{slot_open}{len(slots)}{slot_close}"
        slots[key] = v
        return key

    def _paren(m):
        inner = m.group(1)
        if name_cell(inner):
            return "(" + _slot(inner) + ")"
        return m.group(0)

    out = _SCORE_RE.sub(lambda m: _slot(m.group(0)), text)
    out = re.sub(r"\(([^()\d]{2,40})\)", _paren, out)
    # Cum viet tat noi gach: "YHCT-YHDP" -> giu ca cum
    out = re.sub(r"(?<![\w])([A-ZĐ][A-ZĐ0-9]{1,5}(?:-[A-ZĐ][A-ZĐ0-9]{1,5})+)(?![\w])",
                 lambda m: _slot(m.group(0)) if all(_caps_abbr(x) for x in m.group(0).split("-")) else m.group(0),
                 out)
    out = _CAPS_RE.sub(lambda m: _slot(m.group(0)) if _caps_abbr(m.group(1)) else m.group(0), out)
    return out, slots


# Thuat ngu y khoa Viet -> Anh Google hay nham giua cap de lan (do that o01.docx: "bach cau ai
# kiem" -> "eosinophils", dung la basophils). Ap qua co che tu dien san co (_enforce_glossary:
# ban dich da dung -> giu; thieu -> dich lai voi thuat ngu che placeholder).
VI_EN_MEDICAL = {
    "bạch cầu ái kiềm": "basophils",
    "ái kiềm": "basophils",
    "bạch cầu ái toan": "eosinophils",
    "ái toan": "eosinophils",
    "bạch cầu đa nhân trung tính": "neutrophils",
    "bạch cầu trung tính": "neutrophils",
    # FIXEYE F5: Google dich sai IM LANG tren sach scan cua nguoi dung (PC gate G2 30/11):
    # "atopi" -> "alopecia", "bổ thể" -> "bovine bodies", "hiệu giá" -> "high price",
    # "Chống A" -> "Husband A", "sốt mò" -> "Typhoid fever", "lỵ trực khuẩn" -> "Bacillus lysis",
    # "sốc nhiễm khuẩn" bi mat y. Chi thuat ngu 1 nghia trong y khoa.
    "atopi": "atopy",
    "hệ thống bổ thể": "complement system",
    "bổ thể": "complement",
    "hiệu giá kháng thể": "antibody titer",
    "hiệu giá": "titer",
    "chống A": "anti-A",
    "chống B": "anti-B",
    "sốt mò": "scrub typhus",
    "lỵ trực khuẩn": "shigellosis",
    "sốc nhiễm khuẩn": "septic shock",
    # FIXEYE-3 (eyeball v2 01/12, 2 file Word that + G2 scan, Google that dich sai IM LANG):
    # "Vấn đề cơ địa" -> "Mechanical problem", "Có sẵn trong hạt" -> "Available in seeds",
    # "Mới được tổng hợp" -> "Newly compiled", "hạt chứa hoá chất trung gian" -> "particles
    # containing intermediate chemicals", "Phân tử lượng" -> "Quantum fraction".
    "cơ địa": "constitutional predisposition",
    # FIXEYE-4 (FULLREAD #94/#138/#139): "con đường cạnh" -> "edge pathway", "tế bào gây độc" ->
    # "toxic cells", "không đo được" -> "were not measured" (dung: undetectable)
    "con đường cạnh": "alternative pathway",
    "con đường cổ điển": "classical pathway",
    "con đường lectin": "lectin pathway",
    "tế bào gây độc": "cytotoxic cells",
    "tế bào T gây độc": "cytotoxic T cells",
    "không đo được": "undetectable",
    "sốc phản vệ": "anaphylactic shock",
    "phản vệ": "anaphylaxis",
    "hệ ABO": "ABO system",
    "nhóm máu": "blood group",
    "mày đay": "urticaria",
    "trong hạt": "in granules",
    "hạt chứa hoá chất trung gian": "granules containing mediators",
    "hạt chứa hóa chất trung gian": "granules containing mediators",
    "hoá chất trung gian": "mediators",
    "hóa chất trung gian": "mediators",
    "mới được tổng hợp": "newly synthesized",
    "được tổng hợp mới": "newly synthesized",
    "phân tử lượng": "molecular weight",
    "trọng lượng phân tử": "molecular weight",
}

# FIXEYE-3 (G2 scan that, Google that): DOAN NGAN DUNG MOT MINH (tieu de muc, tieu de cot
# bang) khong co ngu canh -> Google doan nghia sai: "5. DỰ PHÒNG" -> "5. BACKUP" (dung: phong
# benh), "Phân tử lượng" -> "Quantum fraction". Chi ap khi CA doan (bo so thu tu / dau cau) dung
# bang 1 muc duoi day -> ban dich dung nghia y khoa, khong goi Google.
VI_EN_HEADINGS = {
    # FIXEYE-4 (FULLREAD #79/#124/#131): "4. TIẾN TRIỂN VÀ BIẾN CHỨNG" -> "PROCEDURES...", "ĐỀ 1" -> "TOPIC 1"
    "tiến triển và biến chứng": "Course and complications", "tiến triển": "Course",
    "đề": "Exam", "đề thi": "Exam", "câu hỏi": "Questions", "đáp án": "Answers",
    "xử trí": "Management", "điều trị và dự phòng": "Treatment and prevention",
    "dự phòng": "Prevention", "phòng bệnh": "Prevention", "điều trị": "Treatment",
    "chẩn đoán": "Diagnosis", "chẩn đoán xác định": "Definitive diagnosis",
    "chẩn đoán phân biệt": "Differential diagnosis", "triệu chứng": "Symptoms",
    "lâm sàng": "Clinical features", "triệu chứng lâm sàng": "Clinical features",
    "cận lâm sàng": "Laboratory findings", "nguyên nhân": "Causes", "biến chứng": "Complications",
    "tiên lượng": "Prognosis", "định nghĩa": "Definition", "đại cương": "Overview",
    "dịch tễ": "Epidemiology", "dịch tễ học": "Epidemiology", "sinh bệnh học": "Pathogenesis",
    "cơ chế bệnh sinh": "Pathogenesis", "bệnh sinh": "Pathogenesis", "nguyên tắc điều trị": "Principles of treatment",
    "điều trị cụ thể": "Specific treatment", "điều trị hỗ trợ": "Supportive treatment",
    "phân tử lượng": "Molecular weight", "trọng lượng phân tử": "Molecular weight",
    "nồng độ": "Concentration", "hiệu giá": "Titer", "tài liệu tham khảo": "References",
    "mục lục": "Contents", "kết luận": "Conclusion", "mục tiêu": "Objectives", "tóm tắt": "Summary",
    "phân loại": "Classification", "cấu trúc": "Structure", "chức năng": "Function",
    "xét nghiệm": "Tests", "liều lượng": "Dosage", "chỉ định": "Indications",
    "chống chỉ định": "Contraindications", "tác dụng phụ": "Side effects",
}

_ENUM_RE = re.compile(r"(\s*(?:(?:\d{1,2}(?:\.\d{1,2})*|[IVXLC]{1,5}|[a-zđ])[.)]\s*|[-–•+*]\s*)?)(.+?)(\s*[:.]?\s*)",
                      re.S)


def heading_gloss(text, dst):
    """FIXEYE-3: doan ngan dung 1 minh = tieu de y khoa trong VI_EN_HEADINGS -> ban dich dung (giu
    so thu tu, dau cau, kieu chu HOA/Hoa dau); khong phai -> None (dich binh thuong)."""
    if not str(dst or "").lower().startswith("en"):
        return None
    t = unicodedata.normalize("NFC", text or "")
    if not t.strip() or len(t) > 60 or "\n" in t.strip():
        return None
    ms = re.fullmatch(r"\s*([^\W\d_][^\d]*?)(\s+\d{1,3}[.:]?\s*)", t)
    if ms and ms.group(1).strip().lower() in ("đề", "đề thi", "câu hỏi", "phần", "chương", "bài"):
        # FIXEYE-4: "ĐỀ 1" (so dung SAU) -> "EXAM 1"
        core = ms.group(1).strip()
        val = VI_EN_HEADINGS.get(core.lower()) or {"phần": "Part", "chương": "Chapter", "bài": "Lesson"}.get(core.lower())
        if val is None:
            return None
        val = val.upper() if core.isupper() else val
        return val + ms.group(2)
    m = _ENUM_RE.fullmatch(t)
    if not m:
        return None
    core = m.group(2).strip()
    val = VI_EN_HEADINGS.get(" ".join(core.lower().split()))
    if val is None:
        return None
    if core.isupper():
        val = val.upper()
    elif core[:1].isupper():
        val = val[:1].upper() + val[1:]
    return m.group(1) + val + m.group(3)


def short_vi_segment(text):
    """FIXEYE-3: doan tieng Viet NGAN dung 1 minh (1-3 tu, khong so; bo so thu tu/dau cau): Google
    dich thieu ngu canh -> neu khong co trong tu dien thi DANH DAU vang de xem lai."""
    t = unicodedata.normalize("NFC", (text or "").strip())
    if not t or len(t) > 40 or re.search(r"\d", _ENUM_RE.fullmatch(t).group(2) if _ENUM_RE.fullmatch(t) else t):
        return False
    m = _ENUM_RE.fullmatch(t)
    core = (m.group(2) if m else t).strip()
    parts = core.split()
    if not 1 <= len(parts) <= 3:
        return False
    if not all(re.fullmatch(r"[^\W\d_]+", p) for p in parts):
        return False
    if all(_caps_abbr(p) for p in parts):
        return False  # chu viet tat (da giu nguyen)
    return any(is_syllable(p.lower()) for p in parts)
