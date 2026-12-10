"""Project sach (.sach): luu tien do doc/dich de mo lai doc tiep.

Dinh dang JSON (de doc, de sua tay neu can):
{
  "title": "...", "src_lang": "en", "dst_lang": "vi",
  "specialty": "medical", "current_page": 12, "bookmarks": [3, 27],
  "pages": [{"page_no": 0, "orig": "...", "trans": "...",
             "ocr_conf": 96.5, "reviewed": true, "warnings": [...]}]
}
"""

import json
import os
import tempfile


def save_project(path, data):
    """Ghi project theo kieu ATOMIC: viet file tam cung thu muc roi
    os.replace() - mat dien / day o / crash giua chung thi file cu van
    nguyen ven. Truoc day ghi truc tiep vao file dich: crash giua
    chung de lai file JSON dut doan, mo lai bao loi va mat ca project."""
    from . import outdest

    outdest.check_dest(path)  # FIXJ-P2: thiet bi / thu muc / ten danh rieng -> chan truoc khi ghi
    data = dict(data)
    data["format"] = "sachdich-project-v1"
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".sachdich-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        outdest.verify_written(path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def load_project(path):
    """Doc project (.sach) co kiem chung kieu du lieu (R3-B): file JSON
    hong cau truc (khong phai dict, ``pages`` khong phai list, muc
    trang khong phai dict, ``bookmarks`` khong phai list,
    ``current_page`` khong phai so) thi raise ValueError ro rang thay
    vi tra ve dict nua voi de GUI crash SAU khoi try/except (loi that:
    ``pages`` la chuoi thi ``for p in pages: p.get(...)`` o
    ``gui._open_project`` vo AttributeError ngoai vung bat loi).
    Thieu field thi dien mac dinh nhu ``new_project`` (tuong thich
    project cu, format=None)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(
            f"File project khong dung dinh dang SachDich Pro (can 1 JSON object, duoc {type(data).__name__})"
        )
    if data.get("format") not in (None, "sachdich-project-v1"):
        raise ValueError("File project khong dung dinh dang SachDich Pro")
    pages = data.get("pages", [])
    if not isinstance(pages, list):
        raise ValueError("File project hong: 'pages' phai la danh sach")
    for i, entry in enumerate(pages):
        if not isinstance(entry, dict):
            raise ValueError(f"File project hong: muc trang {i} khong phai object")
        # 1.6.8.2 (E3 D14 PC 2026-12-10 20:16: project thieu 'page_no' -> _refresh_review_pages KeyError, E-APP-03
        # giua luc mo, tab Doc sach khong nap trang): 'page_no' la so thu tu trang trong project (cac duong ghi cua app
        # deu dat = vi tri) -> thieu / khong phai so nguyen thi dien = vi tri (nhu cac field mac dinh khac).
        if not isinstance(entry.get("page_no"), int) or isinstance(entry.get("page_no"), bool):
            entry["page_no"] = i
    data["pages"] = pages
    bookmarks = data.get("bookmarks", [])
    if not isinstance(bookmarks, list):
        raise ValueError("File project hong: 'bookmarks' phai la danh sach")
    data["bookmarks"] = bookmarks
    try:
        data["current_page"] = int(data.get("current_page", 0))
    except (TypeError, ValueError):
        raise ValueError("File project hong: 'current_page' phai la so nguyen") from None
    data.setdefault("title", "")
    data.setdefault("src_lang", "auto")
    data.setdefault("dst_lang", "vi")
    data.setdefault("specialty", "general")
    return data


def new_project(title, src_lang, dst_lang, specialty="general"):
    return {
        "title": title,
        "src_lang": src_lang,
        "dst_lang": dst_lang,
        "specialty": specialty,
        "current_page": 0,
        "bookmarks": [],
        "pages": [],
    }
