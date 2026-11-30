"""Cau hinh, duong dan va bang ngon ngu day du cho SachDich Pro.

Nguyen tac: moi ngon ngu deu co du 4 ma:
  tess   - ma ngon ngu Tesseract (3 ky tu, vd: vie, chi_sim)
  easy   - ma ngon ngu EasyOCR (vd: vi, ch_sim)
  paddle - ma ngon ngu PaddleOCR (vd: vi, ch, en, ja...)
  google - ma ISO 639-1 cho Google Translate (vd: vi, zh-CN)
  deepl  - ma DeepL (None = DeepL khong ho tro)
  rtl    - True neu viet tu phai sang trai (Arabic, Hebrew, Persian, Urdu...)
  script - he chu: latin / cjk / arabic / indic / cyrillic / thai / other
"""

import json
import os
import re
import sys

APP_NAME = "SachDich Pro"
VERSION = "1.6.7"


# ---------------------------------------------------------------- duong dan
def install_dir():
    """Thu muc CHUONG TRINH (exe + Tesseract + mo hinh goi kem). Chay tu
    source: chinh thu muc du lieu (khong co ban cai)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return None


def _install_mode(folder):
    """Doc [Install] Mode do Setup (Inno) ghi vao install-info.ini: "user",
    "all" hoac "" (portable / khong doc duoc)."""
    try:
        with open(os.path.join(folder, "install-info.ini"), "rb") as handle:
            raw = handle.read()
        text = (
            raw.decode("utf-16")
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff")
            else raw.decode("utf-8-sig", errors="replace")
        )
    except OSError:
        return ""
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip().lower() == "mode":
            return value.strip().lower()
    return ""


def _writable(folder):
    probe = os.path.join(folder, ".sachdich-write-test")
    try:
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False


def user_data_fallback_dir():
    """%LOCALAPPDATA%\\SachDichPro\\data - du lieu nguoi dung khi thu muc
    chuong trinh khong ghi duoc (ban cai cho moi user trong Program Files)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Local"
    )
    return os.path.join(base, "SachDichPro", "data")


def app_dir():
    """Thu muc chua du lieu app (settings, bo nho dich, du an, log, goi tai them).

    - Ban portable (giai nen ZIP) va ban cai rieng cho user (Setup, mac dinh
      %LOCALAPPDATA%\\Programs\\SachDichPro): canh exe, nhu truoc.
    - Ban cai cho MOI user (Setup /ALLUSERS, Program Files) hoac thu muc exe
      khong ghi duoc: %LOCALAPPDATA%\\SachDichPro\\data (truoc day app khong mo
      duoc vi SQLite khong ghi duoc canh exe).
    - Chay tu source: ~/SachDichPro.
    - Bien moi truong SACHDICH_DATA_DIR (CHI cho bo test / nha phat trien,
      KHONG BAO GIO dat trong ban phat hanh): neu co, dung dung thu muc do.
      Ly do: tren Windows os.path.expanduser bo qua HOME (dung USERPROFILE)
      -> bo test truoc day ghi vao ho so THAT cua nguoi dung (realpc D7).
    """
    override = os.environ.get("SACHDICH_DATA_DIR", "").strip()
    if override:
        base = os.path.abspath(os.path.expanduser(override))
        os.makedirs(base, exist_ok=True)
        return base
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        if _install_mode(base) == "all" or not _writable(base):
            base = user_data_fallback_dir()
    else:
        base = os.path.join(os.path.expanduser("~"), "SachDichPro")
    os.makedirs(base, exist_ok=True)
    return base


BASE_DIR = app_dir()
# Thu muc chuong trinh (chi doc): Tesseract goi kem, tessdata_best... nam o
# day ke ca khi BASE_DIR (du lieu) da chuyen sang %LOCALAPPDATA%.
INSTALL_DIR = install_dir() or BASE_DIR
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")
CACHE_DB = os.path.join(BASE_DIR, "translate_cache.db")
VOCAB_DB = os.path.join(BASE_DIR, "vocab.db")
PROJECTS_DIR = os.path.join(BASE_DIR, "projects")
EXPORTS_DIR = os.path.join(BASE_DIR, "exports")
LOG_PATH = os.path.join(BASE_DIR, "sachdich.log")
for _d in (PROJECTS_DIR, EXPORTS_DIR):
    os.makedirs(_d, exist_ok=True)


# ------------------------------------------------------- ten file an toan Windows
# realfix C (realpc: test tao thu muc "con" -> WinError 267): Windows cam ten
# thiet bi CON/PRN/AUX/NUL/COM0-9/LPT0-9 (ca COM¹²³/LPT¹²³, CONIN$/CONOUT$)
# KE CA khi co duoi (vd "nul.pdf", "CON .txt"), khong phan biet hoa thuong,
# va tu cat dau cham/khoang trang cuoi ten (file "Sach." thanh "Sach").
_WIN_RESERVED = (
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{c}" for c in "0123456789\u00b9\u00b2\u00b3"}
    | {f"LPT{c}" for c in "0123456789\u00b9\u00b2\u00b3"}
)
_WIN_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def win_reserved_name(name):
    """True neu `name` (1 thanh phan duong dan) la ten thiet bi Windows."""
    head = str(name or "").split(".", 1)[0].rstrip(" ").upper()
    return head in _WIN_RESERVED


def win_safe_filename(name, fallback="SachDichPro"):
    """Ten FILE/THU MUC (1 thanh phan) dung duoc tren Windows, tao tu ten sach
    / ten file goc: thay ky tu cam bang '_', bo dau cham/khoang trang cuoi,
    them '_' truoc ten thiet bi (CON, NUL, COM1...). Ten hop le giu NGUYEN."""
    s = _WIN_BAD_CHARS.sub("_", str(name or ""))
    s = s.rstrip(" .")
    if not s.strip(" ."):
        s = fallback
    if win_reserved_name(s):
        s = "_" + s
    return s

# ---------------------------------------------------------------- bang ngon ngu
# (ten tieng Viet, tess, easy, paddle, google, deepl, rtl, script)
_LANG_ROWS = [
    ("Tiếng Việt", "vie", "vi", "vi", "vi", None, False, "latin"),
    ("English", "eng", "en", "en", "en", "EN", False, "latin"),
    ("中文 (Giản thể)", "chi_sim", "ch_sim", "ch", "zh-CN", "ZH", False, "cjk"),
    ("中文 (Phồn thể)", "chi_tra", "ch_tra", "ch", "zh-TW", "ZH", False, "cjk"),
    ("日本語", "jpn", "ja", "ja", "ja", "JA", False, "cjk"),
    ("한국어", "kor", "ko", "ko", "ko", "KO", False, "cjk"),
    ("ไทย", "tha", "th", "th", "th", None, False, "thai"),
    ("العربية", "ara", "ar", "ar", "ar", None, True, "arabic"),
    ("हिन्दी", "hin", "hi", "hi", "hi", None, False, "indic"),
    ("বাংলা", "ben", "bn", "bn", "bn", None, False, "indic"),
    ("Русский", "rus", "ru", "ru", "ru", "RU", False, "cyrillic"),
    ("Français", "fra", "fr", "fr", "fr", "FR", False, "latin"),
    ("Deutsch", "deu", "de", "de", "de", "DE", False, "latin"),
    ("Español", "spa", "es", "es", "es", "ES", False, "latin"),
    ("Italiano", "ita", "it", "it", "it", "IT", False, "latin"),
    ("Português", "por", "pt", "pt", "pt", "PT", False, "latin"),
    ("Nederlands", "nld", "nl", "nl", "nl", "NL", False, "latin"),
    ("Polski", "pol", "pl", "pl", "pl", "PL", False, "latin"),
    ("Türkçe", "tur", "tr", "tr", "tr", "TR", False, "latin"),
    ("Bahasa Indonesia", "ind", "id", "id", "id", "ID", False, "latin"),
    ("Bahasa Melayu", "msa", "ms", "ms", "ms", None, False, "latin"),
    ("Filipino", "fil", "tl", "tl", "tl", None, False, "latin"),
    ("Українська", "ukr", "uk", "uk", "uk", "UK", False, "cyrillic"),
    ("Čeština", "ces", "cs", "cs", "cs", "CS", False, "latin"),
    ("Svenska", "swe", "sv", "sv", "sv", "SV", False, "latin"),
    ("Dansk", "dan", "da", "da", "da", "DA", False, "latin"),
    ("Suomi", "fin", "fi", "fi", "fi", "FI", False, "latin"),
    ("Norsk", "nor", "no", "no", "no", "NB", False, "latin"),
    ("Ελληνικά", "ell", "el", "el", "el", "EL", False, "latin"),
    ("עברית", "heb", "he", "he", "he", None, True, "arabic"),
    ("فارسی", "fas", "fa", "fa", "fa", None, True, "arabic"),
    ("اردو", "urd", "ur", "ur", "ur", None, True, "arabic"),
    ("தமிழ்", "tam", "ta", "ta", "ta", None, False, "indic"),
    ("తెలుగు", "tel", "te", "te", "te", None, False, "indic"),
    ("मराठी", "mar", "mr", "mr", "mr", None, False, "indic"),
    ("ગુજરાતી", "guj", "gu", "gu", "gu", None, False, "indic"),
    ("ਪੰਜਾਬੀ", "pan", "pa", "pa", "pa", None, False, "indic"),
    ("മലയാളം", "mal", "ml", "ml", "ml", None, False, "indic"),
    ("ಕನ್ನಡ", "kan", "kn", "kn", "kn", None, False, "indic"),
    ("नेपाली", "nep", "ne", "ne", "ne", None, False, "indic"),
    ("සිංහල", "sin", "si", "si", "si", None, False, "indic"),
    ("ខ្មែរ", "khm", "km", "km", "km", None, False, "other"),
    ("ລາວ", "lao", "lo", "lo", "lo", None, False, "other"),
    ("မြန်မာ", "mya", "my", "my", "my", None, False, "other"),
    ("Монгол", "mon", "mn", "mn", "mn", None, False, "cyrillic"),
    ("Қазақша", "kaz", "kk", "kk", "kk", None, False, "cyrillic"),
    ("O'zbekcha", "uzb", "uz", "uz", "uz", None, False, "latin"),
    ("Azərbaycanca", "aze", "az", "az", "az", None, False, "latin"),
    ("ქართული", "kat", "ka", "ka", "ka", None, False, "other"),
    ("Հայերեն", "hye", "hy", "hy", "hy", None, False, "other"),
    ("አማርኛ", "amh", "am", "am", "am", None, False, "other"),
    ("Kiswahili", "swa", "sw", "sw", "sw", None, False, "latin"),
    ("Afrikaans", "afr", "af", "af", "af", None, False, "latin"),
    ("Shqip", "sqi", "sq", "sq", "sq", None, False, "latin"),
    ("Euskara", "eus", "eu", "eu", "eu", None, False, "latin"),
    ("Беларуская", "bel", "be", "be", "be", None, False, "cyrillic"),
    ("Български", "bul", "bg", "bg", "bg", "BG", False, "cyrillic"),
    ("Català", "cat", "ca", "ca", "ca", "CA", False, "latin"),
    ("Hrvatski", "hrv", "hr", "hr", "hr", None, False, "latin"),
    ("Eesti", "est", "et", "et", "et", "ET", False, "latin"),
    ("Galego", "glg", "gl", "gl", "gl", None, False, "latin"),
    ("Magyar", "hun", "hu", "hu", "hu", "HU", False, "latin"),
    ("Íslenska", "isl", "is", "is", "is", None, False, "latin"),
    ("Gaeilge", "gle", "ga", "ga", "ga", None, False, "latin"),
    ("Latviešu", "lav", "lv", "lv", "lv", "LV", False, "latin"),
    ("Lietuvių", "lit", "lt", "lt", "lt", "LT", False, "latin"),
    ("Македонски", "mkd", "mk", "mk", "mk", None, False, "cyrillic"),
    ("Română", "ron", "ro", "ro", "ro", "RO", False, "latin"),
    ("Српски", "srp", "sr", "sr", "sr", None, False, "cyrillic"),
    ("Slovenčina", "slk", "sk", "sk", "sk", "SK", False, "latin"),
    ("Slovenščina", "slv", "sl", "sl", "sl", "SL", False, "latin"),
    ("Cymraeg", "cym", "cy", "cy", "cy", None, False, "latin"),
    ("Latina", "lat", "la", "la", "la", None, False, "latin"),
    ("Esperanto", "epo", "eo", "eo", "eo", None, False, "latin"),
    ("Kreyòl Ayisyen", "hat", "ht", "ht", "ht", None, False, "latin"),
    ("Kurdî", "kur", "ku", "ku", "ku", None, False, "latin"),
    ("پښتو", "pus", "ps", "ps", "ps", None, True, "arabic"),
    ("سنڌي", "snd", "sd", "sd", "sd", None, True, "arabic"),
    ("ئۇيغۇرچە", "uig", "ug", "ug", "ug", None, True, "arabic"),
    ("isiXhosa", "xho", "xh", "xh", "xh", None, False, "latin"),
    ("Yorùbá", "yor", "yo", "yo", "yo", None, False, "latin"),
    ("isiZulu", "zul", "zu", "zu", "zu", None, False, "latin"),
    ("Hausa", "hau", "ha", "ha", "ha", None, False, "latin"),
    ("Igbo", "ibo", "ig", "ig", "ig", None, False, "latin"),
    ("Soomaali", "som", "so", "so", "so", None, False, "latin"),
    ("Malagasy", "mlg", "mg", "mg", "mg", None, False, "latin"),
    ("Sesotho", "sot", "st", "st", "st", None, False, "latin"),
    ("Basa Jawa", "jav", "jv", "jv", "jv", None, False, "latin"),
    ("Basa Sunda", "sun", "su", "su", "su", None, False, "latin"),
    ("Cebuano", "ceb", "ceb", "ceb", "ceb", None, False, "latin"),
    ("Hmong", "hmn", "hmn", "hmn", "hmn", None, False, "latin"),
    ("Gàidhlig", "gla", "gd", "gd", "gd", None, False, "latin"),
    ("Тоҷикӣ", "tgk", "tg", "tg", "tg", None, False, "cyrillic"),
    ("ትግርኛ", "tir", "ti", "ti", "ti", None, False, "other"),
    ("Oromoo", "orm", "om", "om", "om", None, False, "latin"),
]

LANGS = {}
for _name, _tess, _easy, _pad, _gg, _dl, _rtl, _script in _LANG_ROWS:
    LANGS[_gg] = {
        "name": _name,
        "tess": _tess,
        "easy": _easy,
        "paddle": _pad,
        "google": _gg,
        "deepl": _dl,
        "rtl": _rtl,
        "script": _script,
    }

# Ma Google -> ma Tesseract (phuc vu tu nhan dien ngon ngu)
GOOGLE_TO_TESS = {v["google"]: v["tess"] for v in LANGS.values()}

# Che do Page Segmentation Mode cua Tesseract (giai thich tieng Viet)
PSM_MODES = {
    3: "3 - Tự động (khuyên dùng)",
    4: "4 - Một cột văn bản",
    6: "6 - Khối văn bản đều",
    11: "11 - Văn bản thưa (sách cũ)",
    12: "12 - Văn bản thưa + OSD",
    1: "1 - Tự động + OSD (xoay trang)",
}

OCR_ENGINES = ["auto", "tesseract", "paddleocr", "easyocr"]
ENGINE_NAMES = {
    "auto": "Tự động (chọn engine tốt nhất theo ngôn ngữ)",
    "tesseract": "Tesseract 5 (nhanh, sách in sạch 95-99%)",
    "paddleocr": "PaddleOCR PP-OCRv6 (mạnh nhất CJK, bố cục phức tạp)",
    "easyocr": "EasyOCR (tốt chữ viết tay, đa ngôn ngữ)",
}

# KEYLESS-ONLY (quyet dinh cua user 2026-11-22): CHI dich vu mien phi KHONG
# can ma khoa. DeepL/Microsoft (can key, co goi tra phi) da bi BO HAN khoi
# app (fix45 prov): khong co trong danh sach, khong co ham goi, cai dat cu
# chon chung duoc tu chuyen ve "google" khi nap (xem _migrate_keyless).
# N4 (quyet dinh user 2026-11-24 22:03): MyMemory cung bo HAN - online chi con
# Google (+ LibreTranslate neu user tu nhap URL); cai dat cu chon "mymemory"
# -> "google", o email MyMemory bi xoa khi nap va khong bao gio ghi lai.
# UIC (quyet dinh coordinator theo user "online chi Google"): LibreTranslate AN
# HOAN TOAN - khong con trong danh sach/chuoi dich o moi che do. Settings cu chon
# "libretranslate" -> "google" (_migrate_keyless); khoa libretranslate_url cu GIU
# NGUYEN trong file nhung khong bao gio duoc dung (tests/test_libre_tripwire.py).
TRANSLATE_PROVIDERS = ["google", "argos"]
KEYLESS_PROVIDERS = frozenset(TRANSLATE_PROVIDERS)
# Khoa cai dat cu cua dich vu can key - bo khi nap (khong dung, khong luu lai).
REMOVED_PROVIDER_KEYS = ("deepl_key", "ms_key", "ms_region", "mymemory_email")
PROVIDER_NAMES = {
    "google": "Google Translate (miễn phí, không cần key)",
    # m-15: may dich offline that la VinAI/M2M100/OPUS - nhan cho nguoi dung
    # la "Dịch offline" (khoa noi bo "argos" giu nguyen cho tuong thich).
    "argos": "Dịch offline trên máy (miễn phí, không giới hạn, không cần mạng)",
}

# Chuyen nganh dich (moi chuyen nganh co bo tu dien rieng)
SPECIALTIES = {
    "general": "Tổng hợp",
    "medical": "Y tế (từ điển y khoa Anh-Việt)",
    "logistics": "Logistics (Incoterms, vận tải, hải quan)",
    "legal": "Pháp luật",
    "technical": "Kỹ thuật",
    "finance": "Kinh tế - Tài chính",
}

# ---------------------------------------------------------------- cai dat mac dinh
DEFAULT_SETTINGS = {
    "ui_lang": "vi",
    "src_lang": "auto",
    "dst_lang": "vi",
    "ocr_engine": "auto",
    "ocr_psm": 3,
    "ocr_dpi": 300,
    "ocr_min_conf": 60,
    "ocr_cross_check": True,
    "ocr_two_column": True,
    "ocr_remove_header_footer": True,
    "ocr_deskew": True,
    "ocr_auto_rotate": True,
    "ocr_denoise": True,
    "ocr_upscale": True,
    "translate_provider": "google",
    "translate_fallback": True,
    "translate_free_only": True,
    "translate_delay": 0.4,
    # v1.6.6: dich OFFLINE (app/offline_mt.py) - luon la buoc tu dong cuoi
    # chuoi khi online het han muc/bi chan/mat mang. offline_only=True:
    # CHI dich offline (khong goi mang, khong gioi han).
    "offline_only": False,
    # G3a (user 2026-11-25 18:20): CHI dich online (Google) - tat HOAN TOAN
    # dich offline: khong bao gio goi bo dich offline (ke ca thu lai / du
    # phong / kiem tra lai), Google loi thi CHO Google roi tu dich tiep. Thang
    # "offline_only" va lua chon da nho "offline".
    # ONL (user 2026-11-26 14:10 + 14:12): MOT lua chon 3 che do
    # "translate_mode" (nguon goc, ghi vao settings.json) - "online_only"
    # (MAC DINH) | "online_ask_offline" (N3 cu) | "offline_only". Hai khoa cu
    # online_only / offline_only la BAN PHAN CHIEU luon dong bo voi no (moi
    # cho doc cu trong translator/online_policy/gui giu nguyen) - xem
    # apply_translate_mode / translate_mode_of / _migrate_translate_mode.
    "translate_mode": "online_only",
    "online_only": True,
    # v1.6.6 (Buoc 2): khong con URL LibreTranslate cong cong mac dinh -
    # cac public instance chet han; de trong = khong dung LibreTranslate
    # (chi dung khi user tu host roi nhap URL o day).
    "libretranslate_url": "",
    # N3 (user 2026-11-24 22:00): online mat giua chung -> "ask" (mac dinh:
    # hoi, trong luc chua chon thi CHO Google) | "wait" | "offline".
    "offline_fallback_policy": "ask",
    "specialty": "general",
    "medical_glossary": True,
    "ocr_careful": False,
    # OCRV (v1.6.7, user duyet 2026-11-26 06:48): muc doc OCR - "standard"
    # (Chuẩn, mac dinh) | "best" (Kỹ nhất: LightOnOCR-3 1B doc lai CA trang).
    # NHO qua khoi dong lai (khong bi ep ve mac dinh nhu ocr_engine/ocr_careful).
    "ocr_read_mode": "standard",
    # A-08: che do OCR trang scan - "off" (tat) / "auto" (mac dinh, OCR
    # khi trang co it hon 40 ky tu) / "forced" (OCR moi trang). Ca GUI
    # preview va xuat PDF deu doc qua decide_page_ocr() (app/ocr_engine.py).
    "ocr_mode": "auto",
    # A-11 (gop): mac dinh KHONG ghi de file dich da co khi xuat hang
    # loat - tick checkbox "Ghi de" o khung Xuat moi dich lai.
    "overwrite": False,
    # A-21 (v1.6.5): xuat them ban song ngu (PDF 2 ngon ngu). Day la 1
    # trong 3 lua chon DUOC NHO qua lan mo app (ui_lang, dst_lang,
    # bilingual) - OCR co tinh KHONG luu (xem gui._persist_choices).
    "bilingual": False,
    # A-23 (v1.6.5): kieu song ngu - "side-by-side" (2 ngon ngu canh
    # nhau) / "alternating" (xen ke tung trang) / "layers" (2 lop
    # bat/tat). Engine doc qua settings (exporter.py).
    "bilingual_style": "side-by-side",
    "layout_preserve": True,
    "tesseract_path": "",
    "output_dir": EXPORTS_DIR,
    # SAVE (user 2026-11-26 22:46-22:48): "Lưu & mở kết quả". save_location:
    # "beside_source" (MAC DINH) | "fixed" (output_dir) | "ask"; open_after:
    # "file" (MAC DINH) | "folder" | "none"; open_with: "" = chuong trinh mac
    # dinh cua Windows. Nguoi nang cap da tu dat output_dir -> "fixed"
    # (save_open.migrate_settings, goi trong load_settings).
    "save_location": "beside_source",
    "open_after": "file",
    "open_with": "",
    "last_open_dir": "",
    # T5 (user 2026-11-26 22:56): giu may thuc khi dang dich (KHONG giu man hinh
    # sang) + bao xong / bao can ban qua tieng, nhay nut thanh tac vu, thong bao
    # Windows. Mac dinh BAT het; tat tung muc o Cai dat > "Khi dich & khi xong".
    "keep_awake": True,
    "notify_sound": True,
    "notify_flash": True,
    "notify_toast": True,
    # (D) tu dich tiep sau mat dien / khoi dong lai (user 2026-11-26 23:00): con dot
    # dang chay -> HKCU Run --resume; lan dang nhap sau dem nguoc 60 s roi dich tiep.
    "auto_resume_reboot": True,
    # P5 (user 2026-11-26 22:57-22:59): toc do khi dich. speed_mode "auto" (MAC
    # DINH: Nhuong may khi co nguoi dung, Toan luc trong khung gio may ranh
    # 00:00-05:30 va khi roi may >= 10 phut) | "yield" | "full". KHONG doi ket qua.
    "speed_mode": "auto",
    "full_power_window": True,
    "full_power_from": "00:00",
    "full_power_to": "05:30",
    "full_power_idle": True,
    "dark_mode": False,
    "font_size": 12,
    "glossary": {},
    "keep_numbers": True,
}


# fix44: may chu LibreTranslate cong cong DA CHET (do 21-22/11/2026, xem
# translator.py). Cai dat cu (v1.6.5 tro ve truoc) con giu URL nay -> bo
# khi nap de khong goi vo ich / khong bao loi gia cho nguoi dung.
DEAD_LIBRE_HOSTS = (
    "translate.argosopentech.com",
    "libretranslate.com",
    "libretranslate.de",
    "translate.terraprint.co",
    "translate.fedilab.app",
    "lt.vern.cc",
)


def _drop_dead_libre(s):
    url = str(s.get("libretranslate_url") or "").strip().lower()
    if url:
        host = url.split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]
        if host in DEAD_LIBRE_HOSTS or host.startswith("www.") and host[4:] in DEAD_LIBRE_HOSTS:
            s["libretranslate_url"] = ""
    return s


def _migrate_keyless(s):
    """KEYLESS-ONLY (fix45 prov): cai dat cu chon DeepL/Microsoft (hoac ten
    la) -> chuyen ve "google"; bo khoa deepl_key/ms_key/ms_region (khong con
    duong nao dung chung, luu lai chi de mot ma bi mat nam tren dia).
    Ghi s["_migrated_provider"] = ten cu de GUI bao 1 lan neu muon."""
    prov = str(s.get("translate_provider") or "google").strip().lower()
    if prov not in KEYLESS_PROVIDERS:
        s["_migrated_provider"] = prov
        s["translate_provider"] = "google"
    else:
        s["translate_provider"] = prov
    for k in REMOVED_PROVIDER_KEYS:
        s.pop(k, None)
    return s


# m-12 (G3a): settings.json hong (doc khong duoc / khong phai dict) -> KHONG
# am tham ve mac dinh roi ghi de mat file cu. Doi ten thanh
# "settings.hong.json" (giu lai cho user / ho tro), bao user 1 lan.
_CORRUPT_BACKUP = None  # ten file da doi (chua bao user)
_CORRUPT_PENDING = False  # hong nhung CHUA doi ten duoc -> cam ghi de


def _corrupt_backup_path(path):
    root, _ext = os.path.splitext(path)
    cand = root + ".hong.json"
    k = 1
    while os.path.exists(cand):
        cand = f"{root}.hong-{k}.json"
        k += 1
    return cand


def _preserve_corrupt(path):
    """Doi ten (hoac sao chep neu file dang bi khoa) file cai dat hong. Tra
    ve duong dan ban giu lai, None neu khong giu duoc (khi do cam ghi de)."""
    global _CORRUPT_BACKUP, _CORRUPT_PENDING
    dst = _corrupt_backup_path(path)
    try:
        os.replace(path, dst)
    except OSError:
        try:
            import shutil

            shutil.copyfile(path, dst)
        except OSError:
            _CORRUPT_PENDING = True
            return None
    _CORRUPT_PENDING = False
    _CORRUPT_BACKUP = dst
    return dst


def consume_corrupt_notice():
    """Ten file cai dat hong da duoc giu lai (de GUI bao 1 lan), roi xoa co."""
    global _CORRUPT_BACKUP
    name, _CORRUPT_BACKUP = _CORRUPT_BACKUP, None
    return os.path.basename(name) if name else None


# G3a: ban sao trong bo nho cua "online_only" (cai dat dang dung) cho cac cho
# khong cam duoc dict settings (offline_mt.translate, translator._argos_translate)
# - cap nhat khi doc/luu cai dat va moi lan Translator dung chuoi dich vu.
_ONLINE_ONLY = [False]

# FIXC (G3c NEW-MAJOR-4): settings.json KHONG DOC DUOC (dang bi khoa boi
# chuong trinh khac) o lan doc gan nhat. Khi co nay bat: che do dich la
# "chua biet" (KHONG phai online_only), KHONG duoc gui Google, KHONG duoc ghi
# de file. Co duoc xoa khi doc lai thanh cong (load_settings / retry).
_SETTINGS_UNREADABLE = [False]


def settings_unreadable():
    """True = lan doc settings.json gan nhat THAT BAI vi file bi khoa."""
    return bool(_SETTINGS_UNREADABLE[0])


def set_online_only(value):
    _ONLINE_ONLY[0] = bool(value)


def offline_disabled(settings=None):
    """True = che do "Chỉ dịch online": KHONG duoc goi bo dich offline nao.
    settings (dict) co thi doc tu do (va dong bo ban trong bo nho)."""
    if settings is not None:
        try:
            v = bool(settings.get("online_only"))
        except Exception:  # noqa: BLE001
            v = False
        _ONLINE_ONLY[0] = v
        return v
    return _ONLINE_ONLY[0]


# ONL (user 2026-11-26 14:10 "Được đặt chỉ dịch online làm mặc định" + 14:12
# "Vẫn phải thêm chế độ dịch offline khi muốn lựa chọn chứ"): 3 che do dich.
TRANSLATE_MODES = ("online_only", "online_ask_offline", "offline_only")
DEFAULT_TRANSLATE_MODE = "online_only"


def normalise_translate_mode(value):
    """Ten che do hop le hoac None (gia tri la/hong)."""
    v = str(value or "").strip().lower()
    return v if v in TRANSLATE_MODES else None


def translate_mode_of(settings):
    """Che do DANG CO HIEU LUC cua dict settings, suy tu 2 khoa phan chieu
    (la thu translator/online_policy that su doc): online_only thang
    offline_only (nhu G3a); ca hai False = che do (2) N3. Dict khong co khoa
    phan chieu nao -> theo "translate_mode" (hoac mac dinh).

    FIXC (G3c NEW-MAJOR-4): file cai dat chua doc duoc (bi khoa) -> tra
    \"unknown\" (che do CHUA BIET), KHONG phai online_only: mac dinh trong
    dict khong phai lua chon cua user, khong duoc dung de gui Google."""
    s = settings or {}
    if s.get("_settings_unreadable"):
        return "unknown"
    if "online_only" not in s and "offline_only" not in s:
        return normalise_translate_mode(s.get("translate_mode")) or DEFAULT_TRANSLATE_MODE
    if s.get("online_only"):
        return "online_only"
    if s.get("offline_only"):
        return "offline_only"
    return "online_ask_offline"


def apply_translate_mode(settings, mode):
    """Dat che do (gia tri la -> mac dinh) + dong bo 2 khoa phan chieu va ban
    trong bo nho. Tra ve che do da dat. Dict dang dung chung voi Translator
    -> doan CHUA dich ke tiep theo che do moi, doan da dich giu nguyen."""
    m = normalise_translate_mode(mode) or DEFAULT_TRANSLATE_MODE
    # FIXE (user 2026-11-26 22:27 - doi che do GIUA DOT dang chay): dict nay
    # dung chung voi luong dich (Translator doc 2 khoa phan chieu, khong khoa).
    # Moi phep gan 1 khoa la nguyen tu duoi GIL; THU TU GHI bao dam luong dich
    # doc giua chung KHONG BAO GIO thay che do rong hon ca cu lan moi: bat khoa
    # True TRUOC (ca hai True = translate_mode_of coi la (1) chi online), roi
    # moi xoa khoa kia. Vd (1)->(3): online_only=True,offline_only=True (=(1))
    # -> online_only=False (=(3)); truoc day di qua (2) (cho phep offline LAN
    # Google) trong mot khoanh khac.
    if m == "online_only":
        settings["online_only"] = True
        settings["offline_only"] = False
    elif m == "offline_only":
        settings["offline_only"] = True
        settings["online_only"] = False
    else:
        settings["online_only"] = False
        settings["offline_only"] = False
    settings["translate_mode"] = m
    set_online_only(settings["online_only"])
    return m


def _migrate_translate_mode(data):
    """settings.json KHONG co "translate_mode" (v1.6.6 / ban thu 1.6.7 truoc
    14:12) -> che do tu cac lua chon cu. Tra (mode, ly_do).
      - online_only=True (ke ca khi offline_only cung True: G3a cho
        online_only thang)                          -> (1) online_only
      - offline_only=True                           -> (3) offline_only
      - N3 da nho "Dịch offline ngay" (offline_fallback_policy="offline")
        hoac dich vu chinh = dich offline ("argos") -> (2) online_ask_offline
      - chua tu chon gi (ke ca online_only=False do save_settings ghi ca dict
        mac dinh cu)                                -> (1) MAC DINH moi."""
    d = data if isinstance(data, dict) else {}
    if d.get("online_only") is True:
        return "online_only", "chose_online_only"
    if d.get("offline_only") is True:
        return "offline_only", "chose_offline_only"
    if str(d.get("offline_fallback_policy") or "") == "offline":
        return "online_ask_offline", "remembered_offline"
    if str(d.get("translate_provider") or "").strip().lower() == "argos":
        return "online_ask_offline", "provider_offline"
    return DEFAULT_TRANSLATE_MODE, "default"


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    data = None
    unreadable = False
    if os.path.exists(SETTINGS_PATH):
        data = None
        # FIXC (G3c NEW-MAJOR-4): file co the dang bi khoa TAM THOI (phan mem
        # diet vi-rut / OneDrive / WinError 32) -> doc lai 5 lan x 0,2 s truoc
        # khi ket luan. Van loi -> KHONG coi la hong (khong doi ten file),
        # KHONG ve mac dinh lang le: danh dau "_settings_unreadable" (che do
        # "chua biet", khong phai online_only) de GUI bao + khoa dich.
        _os_err = None
        for _try in range(5):
            try:
                # FIXB (G3b MINOR-7): "utf-8-sig" doc ca file CO BOM (Notepad cu luu
                # UTF-8 kem BOM khi user sua tay) - truoc day bi coi la hong -> mat
                # toan bo cai dat. File khong BOM doc y nhu cu.
                with open(SETTINGS_PATH, encoding="utf-8-sig") as f:
                    data = json.load(f)
                _os_err = None
                break
            except OSError as e:
                _os_err = e
                data = {}
                import time as _time

                _time.sleep(0.2)
            except Exception:  # noqa: BLE001 - JSON hong / ma hoa hong
                data = None
                _os_err = None
                break
        if _os_err is not None:
            unreadable = True
            _SETTINGS_UNREADABLE[0] = True
        else:
            _SETTINGS_UNREADABLE[0] = False
        if isinstance(data, dict):
            s.update(data)
        else:
            _preserve_corrupt(SETTINGS_PATH)
    else:
        _SETTINGS_UNREADABLE[0] = False
    if unreadable:
        # Che do giu "chua biet": KHONG ap mac dinh len dict (mac dinh khong
        # phai lua chon cua user); translate_mode_of tra "unknown" nho co nay.
        s["_settings_unreadable"] = True
        return s
    s = _migrate_keyless(_drop_dead_libre(s))
    # SAVE: cho luu / cach mo (sau nhanh unreadable o tren -> khong bao gio suy
    # tu cai dat chua doc duoc).
    try:
        from .save_open import migrate_settings as _migrate_save

        _migrate_save(s, data)
    except Exception:  # noqa: BLE001
        s["save_location"] = s.get("save_location") or "beside_source"
    if s.get("ocr_read_mode") not in ("standard", "best"):
        s["ocr_read_mode"] = "standard"  # gia tri la/hong -> mac dinh an toan
    # ONL: che do dich - file moi co "translate_mode" hop le thi theo no (2 khoa
    # phan chieu cu bi ghi de cho khop); khong co / la -> chuyen tu lua chon cu.
    _saved = normalise_translate_mode(data.get("translate_mode")) if isinstance(data, dict) else None
    if _saved:
        apply_translate_mode(s, _saved)
    else:
        _mode, _why = _migrate_translate_mode(data)
        apply_translate_mode(s, _mode)
        if isinstance(data, dict) and data:
            # Nguoi NANG CAP (co file cai dat cu): GUI bao 1 lan neu ho bi
            # chuyen sang mac dinh moi ma tung tai bo dich offline. Khoa
            # "_migrated*" khong bao gio ghi xuong dia (save_settings bo).
            s["_migrated_translate_mode"] = _why
    return s


def _replace_retry(tmp, dst, tries=6):
    import time as _time

    delay = 0.05
    for i in range(tries):
        try:
            os.replace(tmp, dst)
            return
        except OSError:
            if i == tries - 1:
                raise
            _time.sleep(delay)
            delay = min(delay * 2, 1.0)


def save_settings(settings):
    """Ghi NGUYEN TU (file tam + os.replace): mat dien / tat may giua luc ghi
    khong bao gio de lai settings.json do dang.

    FIXC (G3c NEW-MAJOR-4): file cai dat dang bi khoa (chua doc duoc lua chon
    cua user) -> TUYET DOI KHONG GHI: ghi de luc nay se xoa sach lua chon da
    luu cua user (che do (3) thanh (1)). Tra False, giu nguyen file tren dia.
    """
    if settings is not None and dict(settings).get("_settings_unreadable"):
        return False
    if _SETTINGS_UNREADABLE[0]:
        return False
    tmp = SETTINGS_PATH + ".tmp"
    try:
        if _CORRUPT_PENDING and os.path.exists(SETTINGS_PATH):
            # File hong chua giu lai duoc: giu lai truoc, khong duoc thi KHONG ghi de.
            if _preserve_corrupt(SETTINGS_PATH) is None:
                return False
        data = {
            k: v
            for k, v in dict(settings).items()
            if k not in REMOVED_PROVIDER_KEYS and not str(k).startswith("_migrated")
            and k != "_settings_unreadable"  # co tam trong bo nho, khong bao gio ghi xuong dia
        }
        if str(data.get("translate_provider") or "google") not in KEYLESS_PROVIDERS:
            data["translate_provider"] = "google"
        # ONL: "translate_mode" luon khop 2 khoa phan chieu (code cu dat thang
        # settings["online_only"]/["offline_only"] van luu dung che do).
        apply_translate_mode(data, translate_mode_of(data))
        os.makedirs(os.path.dirname(SETTINGS_PATH) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        _replace_retry(tmp, SETTINGS_PATH)
        set_online_only(data.get("online_only"))
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def find_tesseract(settings=None):
    """Tim tesseract.exe: cai dat cua user -> ban GOI KEM -> PATH -> Program Files."""
    import shutil

    if settings and settings.get("tesseract_path"):
        p = settings["tesseract_path"]
        if os.path.isfile(p):
            return p
    # realfix A (D12): ban GOI KEM truoc (co du 6 ngon ngu + tessdata_best,
    # dung phien ban da kiem). Truoc day tesseract tren PATH / Program Files
    # duoc uu tien -> may co Tesseract cu/thieu ngon ngu se dung ban do (va CI
    # "thu muc co dau" dat nho tesseract choco ASCII, che loi D12).
    for cand in (
        os.path.join(INSTALL_DIR, "tesseract", "tesseract.exe"),
        os.path.join(BASE_DIR, "tesseract", "tesseract.exe"),
    ):
        if os.path.isfile(cand):
            return cand
    p = shutil.which("tesseract")
    if p:
        return p
    for cand in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if os.path.isfile(cand):
            return cand
    return ""
