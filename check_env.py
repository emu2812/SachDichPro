#!/usr/bin/env python3
"""Kiem tra moi truong: Python, thu vien, Tesseract, font.
Chay:  python check_env.py
In bao cao [OK] / [THIEU] de biet can cai gi truoc khi dung.
"""

import importlib
import importlib.util
import os
import shutil
import subprocess
import sys

LIBS = [
    ("PIL", "Pillow (anh)", True),
    ("fitz", "PyMuPDF (doc PDF)", True),
    ("pytesseract", "pytesseract (goi Tesseract)", True),
    ("deep_translator", "deep-translator (thu vien cu, N4: khong con dung de dich)", True),
    ("docx", "python-docx (Word)", True),
    ("openpyxl", "openpyxl (Excel)", True),
    ("pptx", "python-pptx (PowerPoint)", True),
    ("reportlab", "reportlab (xuat PDF)", True),
    ("requests", "requests (LibreTranslate/DeepL)", True),
    ("langdetect", "langdetect (tu nhan dien ngon ngu goc)", True),
    ("arabic_reshaper", "arabic-reshaper (noi chu A Rap khi viet PDF)", False),
    ("bidi", "python-bidi (hien thi RTL A Rap/Hebrew)", False),
    ("tkinterdnd2", "tkinterdnd2 (keo-tha file vao cua so)", True),
    ("numpy", "numpy (xu ly anh)", False),
    ("cv2", "opencv (deskew/xoa bong tot hon)", False),
    ("easyocr", "EasyOCR (engine OCR 2)", False),
    ("paddleocr", "PaddleOCR (engine OCR 3 - manh CJK)", False),
    ("argostranslate", "Argos Translate (dich OFFLINE)", False),
]


def main():
    # Che do --pre-install (build.bat / build.ps1 buoc 0): chi kiem tra
    # nhung thu ma pip KHONG cai duoc (Python, Tkinter, font, quyen ghi).
    # Thu vien pip va Tesseract se do chinh script build cai o buoc sau,
    # nen o day chi bao thong tin chu khong tinh la THIEU - neu khong,
    # may moi (chua cai gi) se chet ngay o buoc 0 va khong bao gio toi
    # duoc buoc pip install / cai Tesseract (loi that: build 1-clic
    # khong chay duoc tren may moi).
    pre_install = "--pre-install" in sys.argv
    if pre_install:
        print("Che do kiem tra truoc khi cai (chi thu pip khong cai duoc)")
    print(f"Python: {sys.version.split()[0]}")
    ok_all = True
    # Kiem tra that phien ban Python: co y giu lai du ruff UP036 bao
    # "outdated" (pyproject target py310) - nguoi dung chay Python cu
    # (vd 3.9) can bao loi ro rang thay vi crash kho hieu o cho khac.
    if sys.version_info < (3, 10):  # noqa: UP036
        print("  [THIEU] Python 3.10 tro len (ban dang dung qua cu) - tai python.org")
        ok_all = False
    else:
        print("  [OK]    Python >= 3.10")
    if pre_install:
        print("  [i]     Thu vien pip (Pillow, PyMuPDF...) se duoc cai o buoc sau")
    else:
        for mod, label, required in LIBS:
            try:
                importlib.import_module(mod)
                print(f"  [OK]    {label}")
            except ImportError:
                print(f"  [{'THIEU' if required else 'thieu?'}]  {label}")
                if required:
                    ok_all = False
    tess = shutil.which("tesseract")
    if not tess:
        # Cung danh sach cho cai dat voi Find-Tesseract trong
        # install_tesseract.ps1 (R3-B): chi kiem tra 2 cho Program
        # Files thi ban cai per-user (LOCALAPPDATA/scoop) khong nam
        # trong PATH se bi bao [THIEU] oan du Tesseract da cai du.
        cands = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.join(
                os.environ.get("LOCALAPPDATA", ""),
                r"Programs\Tesseract-OCR\tesseract.exe",
            ),
            os.path.join(
                os.path.expanduser("~"),
                r"scoop\apps\tesseract\current\tesseract.exe",
            ),
        ]
        for cand in cands:
            if os.path.isfile(cand):
                tess = cand
                break
    if tess:
        print(f"  [OK]    Tesseract OCR: {tess}")
        try:
            out = subprocess.run([tess, "--list-langs"], capture_output=True, text=True, timeout=15)
            langs = [
                lang for lang in out.stdout.splitlines() if lang and not lang.startswith("List")
            ]
            print(
                f"          Goi ngon ngu da cai ({len(langs)}): "
                f"{', '.join(langs[:20])}{'...' if len(langs) > 20 else ''}"
            )
            for need in ("vie", "eng", "chi_sim", "jpn", "kor", "fra"):
                if need not in langs:
                    print(f"          [?] Chua co goi '{need}' - cai them neu can OCR tieng do")
        except Exception as e:
            print(f"          (khong liet ke duoc goi ngon ngu: {e})")
    else:
        if pre_install:
            # Build se tu cai Tesseract o buoc sau (install_tesseract.ps1)
            print("  [i]     Chua co Tesseract OCR - build se tu cai o buoc sau")
        else:
            print(
                "  [THIEU] Tesseract OCR - cai tai: https://github.com/UB-Mannheim/tesseract/wiki"
            )
            ok_all = False
    # Kiem tra THAT (import + tao Tk an) thay vi chi find_spec: co may
    # find_spec pass nhung DLL _tkinter thieu, mo app moi loi.
    # Ngoai le: may khong co man hinh (server/headless, khong co
    # $DISPLAY) thi Tk() loi "no display" du tkinter da cai du -
    # truong hop nay chi canh bao, khong tinh la THIEU.
    try:
        import tkinter

        _root = tkinter.Tk()
        _root.withdraw()
        _root.destroy()
        print("  [OK]    Tkinter (giao dien) - mo cua so thu thanh cong")
    except Exception as e:
        if "display" in str(e).lower() and not os.environ.get("DISPLAY"):
            print("  [?]     Khong co man hinh (may headless) - bo qua kiem tra Tkinter")
        else:
            print(f"  [THIEU] Tkinter - cai lai Python tu python.org (tick tcl/tk): {e}")
            ok_all = False
    # Font viet tieng Viet / A Rap
    font_hits = []
    for base in (
        r"C:\Windows\Fonts",
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/truetype/liberation",
    ):
        for name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
            if os.path.isfile(os.path.join(base, name)):
                font_hits.append(os.path.join(base, name))
    if font_hits:
        print(f"  [OK]    Font chu (Viet/A Rap): {font_hits[0]}")
    else:
        print("  [THIEU] Khong tim thay font Arial/DejaVu - ban dich co the mat dau/mat chu")
        ok_all = False
    # Quyen ghi thu muc du lieu (cache dich + project + xuat file)
    try:
        from app import config as _cfg

        test = os.path.join(_cfg.BASE_DIR, "._write_test")
        with open(test, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test)
        print(f"  [OK]    Ghi duoc thu muc du lieu: {_cfg.BASE_DIR}")
    except Exception as e:
        print(f"  [THIEU] Khong ghi duoc thu muc du lieu ({e}) - app co the khong luu duoc")
        ok_all = False
    print()
    if pre_install:
        print(
            "Ket luan: "
            + (
                "DU DIEU KIEN DE BUILD - tiep tuc cai thu vien + Tesseract"
                if ok_all
                else "CON THIEU - cai cac muc [THIEU] theo README.md roi chay lai"
            )
        )
    else:
        print(
            "Ket luan: "
            + (
                "SAN SANG - chay: python run.py"
                if ok_all
                else "CON THIEU - cai cac muc [THIEU] theo README.md roi chay lai"
            )
        )
    # Tra ma thoat 1 khi con thieu muc BAT BUOC de build.bat/build.ps1
    # dung lai ngay tu dau thay vi build xong moi phat hien app loi.
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
