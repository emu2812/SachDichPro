"""SachDich Pro - Phan mem dich sach moi ngon ngu, OCR cuc chuan (Windows).

Goi nay chua toan bo logic: OCR da engine, dich da nha cung cap,
xuat file song ngu, tu vung va giao dien Tkinter.
"""

# MOT nguon version duy nhat: app/config.py::VERSION (A-02).
# Moi noi khac (pyproject.toml, workflow, README) phai khop voi gia tri
# nay; test tests/test_apply_ui.py lam gate, lech la fail.
from .config import VERSION as __version__

__author__ = "SachDich Pro"

__all__ = ["__version__", "__author__"]
