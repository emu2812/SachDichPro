"""Ho tro ngon ngu RTL (tieng A Rap, Hebrew, Ba Tu, Urdu) khi viet PDF.

PyMuPDF insert_textbox KHONG tu noi chu Arabic va khong dao thu tu
RTL: viet thang text logic se ra chu roi, doc nguoc (loi that gap).
Giai phap mien phi, thuan Python:
  - arabic_reshaper: noi chu Arabic thanh dang trinh bay (presentation forms)
  - python-bidi: dao thu tu hien thi theo thuat toan Unicode Bidi

Neu 2 thu vien chua cai (pip install arabic-reshaper python-bidi),
ham tra ve text goc va ghi chu trong bao cao - khong crash.
"""

try:
    import arabic_reshaper
except ImportError:
    arabic_reshaper = None

try:
    from bidi.algorithm import get_display
except ImportError:
    get_display = None


def rtl_available():
    return arabic_reshaper is not None and get_display is not None


def reshape_for_display(text, dst_lang):
    """Chuyen text logic (dich vu tra ve) sang dang hien thi cho PDF.

    Chi ap dung khi dich SANG ngon ngu RTL. Text da duoc reshape
    phai do chieu rong / xuong dong BANG DANG NAY (ky tu trinh bay
    co chieu rong khac ky tu goc).
    """
    if not text or not rtl_available():
        return text
    try:
        from . import config

        info = config.LANGS.get(dst_lang, {})
        if not info.get("rtl"):
            return text
        # M2: doan RTL phai lay "R" lam huong co so - mac dinh
        # get_display doan huong doan tu ky tu dau: cau bat dau bang
        # ten thuoc/lieu/so Latin ("Vitamin D3 ...", "500 mg ...")
        # bi xep nhu doan LTR, thu tu cac doan sai.
        # m9: text da reshape (chua ky tu presentation form
        # U+FB50-U+FEFF) thi tra ve nguyen - goi 2 lan se dao nguoc
        # thu tu (get_display khong luy dang).
        if any("\ufb50" <= ch <= "\ufeff" for ch in text):
            return text
        return get_display(arabic_reshaper.reshape(text), base_dir="R")
    except Exception:
        return text
