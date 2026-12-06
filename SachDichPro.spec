# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec cho SachDich Pro (Windows).

Build tren Windows (file .exe CHI build duoc tren Windows):
  pyinstaller SachDichPro.spec
  hoac don gian hon: nhay dup chuot vao build.bat

Ket qua: dist\\SachDichPro\\SachDichPro.exe (+ cac file .dll kem theo).
Copy ca thu muc dist\\SachDichPro di dau cung chay duoc.
Neu build.bat da copy Tesseract vao dist\\SachDichPro\\tesseract thi
OCR chay ngay, khong can cai them gi.

Luu y: EXE gom Tesseract (chu Latin...) + RapidOCR/onnxruntime (tieng
Trung/Nhat/Han, ~60 MB mo hinh) + DICH OFFLINE (ctranslate2 + sentencepiece,
goi en<->vi ~157 MB mo hinh). EasyOCR / PaddleOCR chi dung khi chay tu source
(python run.py) vi chung keo theo torch/paddle (vai GB) - khong dong goi.
Goi argostranslate KHONG con dung (dich offline chay thang ctranslate2).
"""

import os

block_cipher = None

# Phong thu: langdetect / arabic_reshaper / bidi hien chay duoc trong
# ban frozen nho hook cua pyinstaller-hooks-contrib, NHUNG neu mot ngay
# hook do bi bo thi tu nhan dien ngon ngu + chu A Rap se lang le hong
# (detect_language nuot exception). Gom thang vao spec de khong phu
# thuoc hook ngoai. Neu thu vien chua cai thi datas = [] (khong loi).
try:
    from PyInstaller.utils.hooks import collect_data_files

    _langdetect_datas = collect_data_files("langdetect")
except Exception:
    _langdetect_datas = []

# v1.6.6: OCR tieng Trung/Nhat/Han = RapidOCR (onnxruntime). Gom file cau
# hinh cua rapidocr (config.yaml, default_models.yaml...) + DUNG 4 mo hinh
# app dung (app/ocr_engine.py RAPIDOCR_MODEL_FILES) - bo mo hinh khong
# dung (cls, v4...) cho goi nhe. Mo hinh phai co san truoc khi build:
# python scripts/fetch_rapidocr_models.py (doi chieu SHA-256). Thieu goi
# rapidocr -> datas rong, exe van build (OCR CJK tu roi ve Tesseract) -
# nhung buoc CI "OCR CJK" se FAIL nen khong bao gio phat hanh ban thieu.
_RAPID_MODELS = (
    "PP-OCRv6_det_medium.onnx",
    "PP-OCRv6_rec_medium.onnx",
    "PP-OCRv6_rec_small.onnx",
    "ch_PP-OCRv5_rec_mobile.onnx",
    "korean_PP-OCRv5_rec_mobile.onnx",
)
_rapid_datas, _ort_bins = [], []
try:
    from PyInstaller.utils.hooks import collect_dynamic_libs

    import rapidocr as _rapidocr

    _rapid_dir = os.path.dirname(_rapidocr.__file__)
    _rapid_datas = collect_data_files("rapidocr", excludes=["models/*"])
    for _m in _RAPID_MODELS:
        _p = os.path.join(_rapid_dir, "models", _m)
        if os.path.isfile(_p):
            _rapid_datas.append((_p, os.path.join("rapidocr", "models")))
    _ort_bins = collect_dynamic_libs("onnxruntime")
except Exception:
    _rapid_datas, _ort_bins = [], []

# N5 (user 2026-11-24 23:07): MO HINH DICH OFFLINE KHONG DONG GOI NUA (VinAI,
# Argos/OPUS-MT, M2M100) - nguoi dung tai khi can qua app/model_store.py vao
# thu muc du lieu (khong bao gio _internal). Chi gom THU VIEN (ctranslate2 +
# sentencepiece, duoi) + app/model_data (config.json + shared_vocabulary.json
# cua VinAI CT2, 1 MB - nguon tai du phong HF chi co model.bin).
# OCR/bo cuc (tessdata_best, RapidOCR, DocLayout) GIU chat luong toi da.
_offline_datas, _ct2_bins = [], []
for _f in ("vinai_config.json", "vinai_shared_vocabulary.json"):
    _p = os.path.join("app", "model_data", _f)
    if os.path.isfile(_p):
        _offline_datas.append((_p, os.path.join("app", "model_data")))
try:
    from PyInstaller.utils.hooks import collect_dynamic_libs

    _ct2_bins = collect_dynamic_libs("ctranslate2")
except Exception:
    _ct2_bins = []

# fix45: MO HINH BO CUC TRANG (DocLayout-YOLO ONNX, app/doclayout.py) - bao ve
# vung hinh/cong thuc + thu tu doc tren trang scan. Phai co san truoc khi
# build: python scripts/fetch_layout_model.py (doi chieu SHA-256, ghi vao
# layout_models/ - KHONG commit). Chay bang onnxruntime da gom cho RapidOCR
# (khong them DLL). KHONG gom ban .optimized (phu thuoc may). Thieu file ->
# datas rong, exe van build (app chay duong cu + bao nguoi dung) - nhung buoc
# CI "mo hinh bo cuc" se FAIL nen khong phat hanh ban thieu.
_layout_datas = []
# AGPL-3.0 + giay phep ben thu ba PHAI di kem moi ban phan phoi: ZIP portable chi
# duoc co 3 muc goc (H8 allowlist) -> dat vao _internal\licenses\ (Setup con chep
# them ra {app}\LICENSE.txt qua [Files]).
_legal_datas = [(_f, "licenses") for _f in ("LICENSE", "THIRD_PARTY_NOTICES.md") if os.path.isfile(_f)]
_lm = os.path.join("layout_models", "doclayout_yolo_docstructbench_imgsz1024.onnx")
if os.path.isfile(_lm):
    _layout_datas.append((_lm, "layout_models"))

# OCRV (v1.6.7): llama-server (llama.cpp b12722, MIT) cho muc OCR "Ky nhat"
# (app/ocr_vlm.py tim _internal/llama/llama-server.exe). Phai co san truoc khi
# build: python scripts/fetch_llama_server.py (ghim SHA-256 ZIP + tung file, ghi
# vao llama/ - KHONG commit). Gom nhu DATA (khong qua phan tich DLL cua
# PyInstaller) de giu nguyen cau truc thu muc canh llama-server.exe - ggml tu
# nap ggml-cpu-*.dll tu chinh thu muc nay. Thieu -> exe van build, muc Ky nhat
# lui ve Chuan + bao nguoi dung (ma 'no_exe'); buoc CI "llama-server" se FAIL nen
# khong phat hanh ban thieu.
_llama_datas = []
if os.path.isdir("llama"):
    for _f in sorted(os.listdir("llama")):
        if os.path.isfile(os.path.join("llama", _f)):
            _llama_datas.append((os.path.join("llama", _f), "llama"))


try:
    from PyInstaller.utils.hooks import collect_submodules

    _fonttools_mods = ["fontTools.ttLib", "fontTools.fontBuilder"] + collect_submodules(
        "fontTools.ttLib.tables"
    )
except Exception:
    _fonttools_mods = ["fontTools.ttLib"]


# 1.6.8 B1: Google Lens (chrome-lens-py 4.1.0, MIT). __init__ cua thu vien import DONG
# (importlib) nen PyInstaller khong tu thay -> gom ro moi module con (tru CLI/may chu/tu cap nhat
# khong dung) + httpx/h2/socksio (httpx[http2,socks]).
try:
    from PyInstaller.utils.hooks import collect_submodules as _cs_lens

    _lens_mods = _cs_lens(
        "chrome_lens_py",
        filter=lambda n: not any(n.startswith("chrome_lens_py." + x) for x in ("cli", "server", "daemon", "manage", "update", "__main__")),
    ) + _cs_lens("httpx") + _cs_lens("h2") + ["socksio", "anyio", "filetype", "rich"]
except Exception:
    _lens_mods = ["chrome_lens_py", "chrome_lens_py.api", "chrome_lens_py.exceptions", "httpx", "h2", "socksio"]


a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=_ort_bins + _ct2_bins,
    datas=_langdetect_datas + _rapid_datas + _offline_datas + _layout_datas + _legal_datas + _llama_datas,
    hiddenimports=[
        "fitz",
        "pymupdf",
        "PIL",
        "PIL.Image",
        "PIL.ImageTk",
        "pytesseract",
        "deep_translator",
        "deep_translator.constants",
        "docx",
        "docx.oxml",
        "docx.oxml.ns",
        "openpyxl",
        "pptx",
        "reportlab",
        "reportlab.lib",
        "reportlab.pdfbase",
        "reportlab.pdfbase.ttfonts",
        "numpy",
        "requests",
        "sqlite3",
        "tkinter",
        "tkinter.filedialog",
        "tkinter.messagebox",
        "tkinter.scrolledtext",
        "tkinter.ttk",
        "langdetect",
        "arabic_reshaper",
        "bidi",
        # A-26: module tu cap nhat (chua co GUI goi truc tiep o v1.6.4,
        # parent se gan pill cap nhat luc consolidate) - gom thang de
        # ban frozen nao cung co, khong phu thuoc phan tich import.
        "app.update",
        # A-30 (v1.6.5): engine Handoff (dich tiep sach dai) - GUI goi
        # qua import dong khi can, gom thang nhu app.update.
        "app.handoff",
        # R5 (v1.6.6): backend trinh duyet Google - Translator import
        # dong khi can, gom thang de exe dong lanh co worker
        # --google-browser-worker.
        "app.google_browser",
        # P5 (v1.6.7): Nhuong may / Toan luc - GUI import trong ham (gom thang, phong xa).
        "app.speed_mode",
        "app.auto_resume",
        # FIXK-P (v1.6.7): kiem noi ghi ban dich - exporter/office/pdf import trong ham (gom thang).
        "app.outdest",
        # 1.6.8 B1: bo doc Google Lens - ocr_engine import trong ham (gom thang).
        "app.ocr_lens",
        "app.notify_phone",
        "app.searchable_pdf",
        "app.after_done",
        "app.history",
        "app.tray",
        "app.schedule_start",
        "app.term_consistency",
        # 1.6.8 (PREP-11): module moi 1.6.8 import trong ham - gom thang (phong xa)
        "app.crash_bundle",
        "app.review_sheet",
        "app.user_fixes",
        "app.dose_report",
        "app.glossary_xlsx",
        "app.picture_text",
        "app.para_record",
        "app.reading_order",
        "app.review_nav",
        "app.script_text",
        "app.silent_log",
        "app.style_tags",
        "app.trial_run",
        "app.word_flow",
        # FIXG-S (v1.6.7): tu dien luat S Ky nhat - ocr_vlm import trong ham (gom thang).
        "app.word_lexicon",
        "app.vi_syllable",
        "app.en_lexicon",
        "app.vi_lexicon",
        # FIXI-S (v1.6.7, G3h H-9): tu dien tieng Duc cho luat S (ocr_vlm import trong ham).
        "app.de_lexicon",
        # FIXEYE/FIX-F9 (v1.6.7): bao ve nguon tieng Viet + bigram OCR - import trong ham (gom thang, phong xa).
        "app.vi_protect",
        "app.vi_bigrams",
        # v1.6.6: RapidOCR nap lop RapidOCR bang import dong (lazy
        # __getattr__) - PyInstaller khong tu thay, phai gom thang.
        "rapidocr",
        "rapidocr.main",
        "rapidocr.inference_engine.onnxruntime",
        "rapidocr.inference_engine.onnxruntime.main",
        "onnxruntime",
        "cv2",
        "shapely",
        "pyclipper",
        "omegaconf",
        "yaml",
        # v1.6.6: dich offline - Translator import dong app.offline_mt.
        "app.offline_mt",
        "app.doclayout",
        "app.layout_hybrid",
        "ctranslate2",
        "sentencepiece",
        # v1.6.6 fix43: app.fontfix tach glyph dung chung cua font Windows
        # (PDF xuat trich xuat dung dau cach/gach noi). fontTools nap bang
        # bang import dong theo ten bang (getTableModule) -> gom thang.
        "app.fontfix",
    ]
    + _fonttools_mods
    + _lens_mods
    + ["pystray", "pystray._win32", "pystray._base", "pystray._util", "pystray._util.win32"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "tensorflow", "paddle", "openvino", "tensorrt", "MNN"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SachDichPro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # upx=False: nen UPX lam tang ti le Windows Defender bao nham EXE
    # PyInstaller la virus (file to hon 1 chut nhung it bi chan hon).
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Icon tuy chon: neu file icon khong co (vd: build tren may chi co
    # source text) thi dung icon mac dinh thay vi lam hong ca ban build.
    icon="assets\\icon.ico" if os.path.exists("assets\\icon.ico") else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SachDichPro",
)
