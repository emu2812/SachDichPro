#!/usr/bin/env python3
"""Diem vao chinh cua SachDich Pro (Windows).

Chay:  python run.py
Yeu cau: Python 3.10+ ; cai thu vien: pip install -r requirements.txt
         + Tesseract OCR (de OCR trang scan) - xem README.md
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _marker_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _write_error_marker(msg):
    """Ghi file .sachdich_error de build script biet dung loi (thay vi
    chi thay tien trinh thoat)."""
    try:
        with open(os.path.join(_marker_dir(), ".sachdich_error"), "w", encoding="utf-8") as f:
            f.write(str(msg)[:1000])
    except Exception:
        pass


def _missing_hint(err):
    print("=" * 70)
    print("SachDich Pro chua chay duoc:")
    print(f"  {err}")
    print()
    print("Hay cai thu vien thieu:")
    print("  pip install -r requirements.txt")
    print()
    print("Neu thieu Tkinter (thu vien giao dien cua Python):")
    print("  - Cai lai Python tu python.org va tick 'tcl/tk and IDLE'")
    print("    (ban Microsoft Store thuong thieu Tkinter).")
    print("=" * 70)
    _write_error_marker(f"Thieu thu vien: {err}")
    try:
        import tkinter.messagebox as _mb

        _root = tkinter.Tk()
        _root.withdraw()
        _mb.showerror(
            "SachDich Pro chưa chạy được",
            f"{err}\n\nHãy cài thư viện thiếu:\n  pip install -r requirements.txt\n\n"
            "Nếu thiếu Tkinter: cài lại Python từ python.org và tick 'tcl/tk and IDLE'.",
        )
        _root.destroy()
    except Exception:
        pass


# Giu mutex suot thoi gian GUI chay (v1.6.7): Setup/Uninstall (Inno, AppMutex)
# nhin mutex nay de biet app dang mo -> yeu cau dong app truoc khi thay file,
# khong ghi de DLL dang bi khoa. Ten PHAI khop app/update.py APP_MUTEX_NAME va
# AppMutex trong installer/SachDichPro.iss (tests/test_installer.py kiem tra).
_APP_MUTEX_HANDLES = []
# GUARD G1 (v1.6.7): ban chinh (app/single_instance.py) - giu mutex + kenh nhan
# tin hieu "hien cua so / them file" tu lan mo app thu 2.
_INSTANCE = None


def _claim_single_instance():
    """Chi 1 ban GUI chay cung luc. Da co ban chay -> chuyen file (argv) cho ban
    do + hien cua so cua no, roi thoat 0 (``--resume``: thoat 0, khong lam gi).
    Moi loi o day -> van mo app (khong bao gio chan user mo app)."""
    global _INSTANCE
    try:
        from app import single_instance
    except Exception:  # noqa: BLE001 - thieu module -> mutex cu ben duoi
        return
    inst = single_instance.claim(sys.argv[1:])
    if inst is None:
        sys.exit(0)
    _INSTANCE = inst


def _hold_app_mutex():
    if sys.platform != "win32":
        return
    if _INSTANCE is not None and getattr(_INSTANCE.lock, "_local", None):
        return  # single_instance da tao + giu ca 2 mutex (local + Global\)
    try:
        import ctypes

        from app.update import APP_MUTEX_NAME

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        # Ca ban local (phien hien tai) lan Global\ (moi phien) - Inno
        # khuyen tao ca 2 de Setup chay o phien khac van thay.
        for name in (APP_MUTEX_NAME, "Global\\" + APP_MUTEX_NAME):
            handle = kernel32.CreateMutexW(None, False, name)
            if handle:
                _APP_MUTEX_HANDLES.append(handle)
    except Exception:  # noqa: BLE001 - khong co mutex khong duoc chan app mo
        pass


def _write_paths_json(target):
    """--paths-json <file>: ghi thu muc cai + thu muc du lieu ra JSON (CI
    kiem tra ban cai cho moi user de du lieu o %LOCALAPPDATA%, khong o
    Program Files). Khong mo GUI."""
    import json

    from app import config, update

    info = {
        "version": config.VERSION,
        "base_dir": config.BASE_DIR,
        "install_dir": getattr(config, "INSTALL_DIR", config.BASE_DIR),
        "install_kind": update.install_kind(update.install_directory()),
        "tesseract": config.find_tesseract(None),
    }
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(info, handle, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    if "--paths-json" in sys.argv:
        _i = sys.argv.index("--paths-json")
        sys.exit(_write_paths_json(sys.argv[_i + 1] if _i + 1 < len(sys.argv) else "paths.json"))
    # Worker trinh duyet Google (R5, v1.6.6): khi exe dong lanh goi lai
    # chinh no voi co nay thi chay vong lap worker JSON-lines thay vi
    # mo GUI - tien trinh worker giu main thread cho webview.start()
    # (pywebview bat buoc), noi voi app chinh qua kenh rieng co xac thuc
    # (--channel, named pipe - fix38) hoac stdin/stdout cu.
    if "--google-browser-worker" in sys.argv:
        from app.google_browser import _worker_main

        sys.exit(_worker_main())
    # Tu kiem OCR cua ban dong goi (CI, v1.6.6): exe dong lanh OCR 1 anh
    # bang dung engine/mo hinh da goi kem roi ghi ket qua JSON ra file
    # (exe windowed khong co stdout). Khong mo GUI.
    if "--ocr-selftest" in sys.argv:
        from app.ocr_engine import selftest_main

        sys.exit(selftest_main(sys.argv[sys.argv.index("--ocr-selftest") + 1 :]))
    # Tu kiem DICH OFFLINE cua ban dong goi (CI, v1.6.6): exe dong lanh
    # dich 1 cau y khoa en->vi bang mo hinh dong goi kem (KHONG mang, KHONG
    # tai goi), ghi JSON ra file. Khong mo GUI.
    if "--offline-selftest" in sys.argv:
        from app.offline_mt import selftest_main as _off_selftest

        sys.exit(_off_selftest(sys.argv[sys.argv.index("--offline-selftest") + 1 :]))
    # Tu kiem MO HINH BO CUC (CI, fix45): nap DocLayout-YOLO dong goi kem,
    # tim vung tren 1 trang tong hop, ghi JSON. Khong mo GUI.
    if "--layout-selftest" in sys.argv:
        from app.layout_hybrid import selftest_main as _layout_selftest

        sys.exit(_layout_selftest(sys.argv[sys.argv.index("--layout-selftest") + 1 :]))

    # Tu kiem DAU-CUOI (CI, fix44 v1.6.7): OCR + dich (mang that, chuoi day
    # du) + bao cao chat luong 1 file PDF, ghi JSON. Khong mo GUI.
    if "--e2e-selftest" in sys.argv:
        from app.e2e_selftest import main as _e2e_main

        sys.exit(_e2e_main(sys.argv[sys.argv.index("--e2e-selftest") + 1 :]))
    # --help/--version thoat ngay, KHONG mo GUI: truoc day
    # `python run.py --help` mo thang cua so chinh (gui.main doc
    # sys.argv[1:] nhu file keo-tha) roi crash neu khong co man hinh.
    if "--help" in sys.argv or "-h" in sys.argv:
        print("SachDich Pro - dich sach, OCR, giu nguyen bo cuc (mien phi 100%)")
        print()
        print("Chay:  python run.py [--help | --version | <file>...]")
        print("  Khong doi so: mo giao dien chinh.")
        print("  <file>...: mo thang file do (keo-tha file len icon exe).")
        sys.exit(0)
    if "--version" in sys.argv:
        from app.config import VERSION

        print(f"SachDich Pro v{VERSION}")
        sys.exit(0)
    # GUARD G1: moi co CLI/selftest o tren (--paths-json, --google-browser-worker,
    # --ocr-selftest, --offline-selftest, --layout-selftest, --e2e-selftest,
    # --help/-h, --version) da thoat TRUOC dong nay -> khong bao gio bi chan boi
    # kiem 1 ban. Kiem TRUOC khi nap giao dien (ban thu 2 thoat nhanh).
    _claim_single_instance()
    # GUARD G2: bat loi toan cuc (sys.excepthook + threading.excepthook) som nhat.
    try:
        from app import crash_guard

        crash_guard.install_early()
    except Exception:  # noqa: BLE001
        pass
    try:
        import tkinter  # noqa
    except ImportError as e:
        _missing_hint(f"Thieu Tkinter: {e}")
        sys.exit(1)
    try:
        from app.gui import main
    except ImportError as e:
        _missing_hint(e)
        sys.exit(1)
    # Xoa marker cua lan chay truoc de kiem tra khoi dong khong bi lua.
    for _m in (".sachdich_started", ".sachdich_error"):
        try:
            os.remove(os.path.join(_marker_dir(), _m))
        except Exception:
            pass
    # Loi khoi dong (vd: SQLite khong ghi duoc khi EXE nam trong thu
    # muc khong co quyen ghi): voi EXE windowed (console=False) nguoi
    # dung se khong thay gi neu chi in traceback - hien hop thoai bao
    # loi ro rang thay vi im lang khong mo app.
    _hold_app_mutex()
    try:
        main()
    except Exception as e:
        import traceback

        traceback.print_exc()
        _write_error_marker(f"Loi khoi dong: {e}")
        try:
            import tkinter.messagebox as _mb

            _root = tkinter.Tk()
            _root.withdraw()
            _mb.showerror(
                "SachDich Pro không mở được",
                f"App gặp lỗi khi khởi động:\n{e}\n\n"
                "Thử: chạy lại bằng quyền Admin, hoặc chuyển thư mục app ra "
                "chỗ ghi được (vd: Desktop), rồi chạy lại.",
            )
            _root.destroy()
        except Exception:
            pass
        sys.exit(1)
