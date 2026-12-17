"""Bang ma loi chuan + bao cao loi + ghi log ra file cho SachDich Pro.

Y tuong hoc tu VI-Translate (ma loi dang E-*-NN, moi ma kem 1 hanh
dong cu the cho nguoi dung, bao cao loi sao chep duoc, log ra file
that) - viet lai hoan toan bang code cua SachDich Pro, KHONG copy ma
nguon cua ho (VI-Translate la AGPL-3.0).

Thanh phan:
  - ERROR_CODES: bang ma loi (tieu de + hanh dong + nhom).
  - FAILURE_REASONS: bang ly do doan chua dich CO DINH (11 ly do) -
    khong them ly do moi ngoai danh sach nay.
  - FailureCollector: dem ly do theo trang, dung cho bao cao.
  - classify_exception: anh xa ngoai le sang (ma loi, ly do).
  - format_error_report: bao cao loi day du, sao chep duoc.
  - log_event: ghi log ra file sachdich.log (LOG_PATH trong config).
  - probe_pdf_health: thu mo + luu vong de bat file hong truoc khi dich.
  - light_save_options: che do luu nhe cho sach day (>= 200 trang
    hoac >= 50 MB).

Quy tac: ham log KHONG BAO GIO raise (log loi khong duoc lam hong
qua trinh dich); log KHONG chua noi dung tai lieu, chi metadata
(ten file, trang, provider, ma loi).
"""

import io
import os
import platform
import re
import sys
import threading
import time
from collections import Counter

from . import config

# ------------------------------------------------------------------ bang ma loi
# Moi ma: tieu de tieng Viet + 1 hanh dong CU THE nguoi dung lam duoc.
ERROR_CODES = {
    "E-PDF-01": {
        "title": "File không tồn tại hoặc không phải PDF",
        "action": "Kiểm tra lại đường dẫn file, chọn đúng file .pdf rồi thêm lại.",
        "category": "pdf",
    },
    "E-PDF-02": {
        "title": "File PDF hỏng, không mở được",
        "action": "Mở file bằng trình đọc PDF rồi chọn In (Print to PDF) để tạo file mới, sau đó dịch lại.",
        "category": "pdf",
    },
    "E-PDF-03": {
        "title": "PDF bị khóa bằng mật khẩu",
        "action": "Mở khóa file bằng mật khẩu đúng rồi dịch lại.",
        "category": "pdf",
    },
    "E-PDF-04": {
        "title": "Trang scan mà OCR đang tắt",
        "action": "Chọn engine OCR ở mục Đọc chữ (OCR) trong phần Cài đặt dịch trên tab Dịch rồi dịch lại.",
        "category": "pdf",
    },
    "E-OCR-01": {
        "title": "Không tìm thấy engine OCR nào",
        "action": "Cài Tesseract OCR theo hướng dẫn trong README (mục Cài đặt), rồi mở lại ứng dụng.",
        "category": "ocr",
    },
    "E-OCR-02": {
        "title": "OCR thất bại trên trang",
        "action": "Thử tăng DPI scan hoặc chuyển Engine OCR khác trong Cài đặt rồi dịch lại.",
        "category": "ocr",
    },
    "E-OCR-03": {
        "title": "Độ tin cậy OCR thấp",
        "action": "Mở tab Hiệu chỉnh OCR để sửa tay các từ tô vàng trước khi dịch.",
        "category": "ocr",
    },
    "E-OCR-04": {
        "title": "Nghi ngờ chữ OCR bị lỗi mã",
        "action": "Kiểm tra lại trang gốc; nếu chữ gốc đúng thì bỏ qua cảnh báo này.",
        "category": "ocr",
    },
    "E-NET-01": {
        "title": "Nhà cung cấp tạm chặn (gửi quá nhiều yêu cầu)",
        "action": "Nhà cung cấp này đang bị chặn; app đã tự chuyển sang nhà cung cấp khác. Khi hết chặn, app tự dùng lại nó.",
        "category": "mang",
    },
    "E-NET-02": {
        "title": "Không kết nối được nhà cung cấp",
        "action": "Kiểm tra mạng rồi bấm Tiếp tục dịch.",
        "category": "mang",
    },
    "E-NET-03": {
        "title": "Tất cả nhà cung cấp đều đang bị chặn",
        "action": "App sẽ tự dịch tiếp khi hết chặn (đồng hồ tự chạy lại hiện ở trạng thái); hoặc bấm Tiếp tục dịch để thử ngay.",
        "category": "mang",
    },
    "E-NET-04": {
        "title": "Nhà cung cấp trả về rỗng (không có bản dịch)",
        "action": "Bấm Tiếp tục dịch để app tự thử lại với nhà cung cấp khác; nếu vẫn rỗng, thử đổi nhà cung cấp trong Cài đặt.",
        "category": "mang",
    },
    "E-NET-06": {
        "title": "Dịch vụ dịch trả về dữ liệu lạ (không phải JSON)",
        "action": "Mạng, tường lửa hoặc proxy có thể đang chặn dịch vụ dịch trực tuyến (trả về trang lỗi thay vì dữ liệu). Kiểm tra mạng rồi bấm Tiếp tục dịch.",
        "category": "mang",
    },
    "E-VERIFY-01": {
        "title": "Đã để xác minh Google sau",
        "action": "Khi sẵn sàng, bấm Tiếp tục dịch để mở lại xác minh Google.",
        "category": "mang",
    },
    "E-VERIFY-02": {
        "title": "Google yêu cầu xác minh (CAPTCHA)",
        "action": "Hoàn tất xác minh trong trình duyệt đã mở rồi bấm Đã xác minh, dịch tiếp.",
        "category": "mang",
    },
    "E-TR-01": {
        "title": "Đoạn dịch lỗi",
        "action": "Bấm Tiếp tục dịch để app tự thử lại đoạn đó với nhà cung cấp khác; nếu vẫn lỗi, thử đổi nhà cung cấp trong Cài đặt.",
        "category": "dich",
    },
    "E-TR-02": {
        "title": "Đoạn dịch ra rỗng",
        "action": "Bấm Tiếp tục dịch để app tự thử lại đoạn này; nếu vẫn rỗng, thử đổi nhà cung cấp trong Cài đặt.",
        "category": "dich",
    },
    "E-TR-03": {
        "title": "Đoạn quá dài, không cắt nhỏ được",
        "action": "Bấm Tiếp tục dịch để app tự thử lại đoạn này với nhà cung cấp khác; nếu vẫn lỗi, đoạn được giữ nguyên gốc.",
        "category": "dich",
    },
    "E-TR-04": {
        "title": "Bản dịch offline không đạt kiểm tra chất lượng",
        "action": "App không dùng bản dịch sai này (sai số liệu, đơn vị, mã hoặc lẫn chữ lạ). Đoạn được giữ lại và tự dịch lại khi Google dùng được; bấm Tiếp tục dịch để thử ngay.",
        "category": "dich",
    },
    "E-TR-05": {
        "title": "Bản dịch Google không qua kiểm tra số / thuật ngữ",
        "action": "Google đã trả lời nhưng bản dịch làm lệch số, liều, đơn vị hoặc thuật ngữ được bảo vệ. App giữ nguyên bản gốc ĐÚNG câu/đoạn đó và tô vàng để bạn dịch tay; phần còn lại vẫn dịch bình thường. Không phải lỗi mạng.",
        "category": "dich",
    },
    "E-TR-06": {
        "title": "Đã dùng bản dịch gần khớp lệch 1–2 ký tự",
        "action": "Đoạn này đã được dịch bằng bản dịch đã lưu của đoạn gần giống hệt và tô vàng; đối chiếu bản gốc ở chỗ vàng trước khi dùng.",
        "category": "dich",
    },
    "E-OFF-01": {
        "title": "Chưa có bộ dịch offline cho cặp ngôn ngữ này",
        "action": "Chế độ «Chỉ dịch offline» không dùng mạng và không gửi gì lên Google. Cần tải bộ dịch offline cho cặp ngôn ngữ này (nút «Tải bộ dịch offline…» hoặc Cài đặt › Dịch offline); tải xong, ứng dụng tự dịch tiếp các đoạn chưa dịch.",
        "category": "dich",
    },
    "E-GLOSS-01": {
        "title": "Thuật ngữ từ điển được áp sau khi dịch",
        "action": "Không cần làm gì: app gửi bản gốc nguyên vẹn rồi áp thuật ngữ từ điển vào bản dịch; nếu dịch vụ không giữ được thuật ngữ, app giữ bản dịch đã qua kiểm tra số liệu và ghi lại trong nhật ký.",
        "category": "dich",
    },
    "E-FIT-01": {
        "title": "Bản dịch không vừa khung",
        "action": "Đoạn này được giữ nguyên tiếng gốc vì bản dịch dài hơn khung dù app đã thử co chữ và mượn khoảng trống; bấm Tiếp tục dịch để app thử lại.",
        "category": "bo-cuc",
    },
    "E-GLYPH-01": {
        "title": "Thiếu ký tự trong font đích",
        "action": "Ký tự đặc biệt được giữ nguyên từ bản gốc; thử đổi ngôn ngữ đích.",
        "category": "bo-cuc",
    },
    "E-NUM-01": {
        "title": "Thiếu số trong bản dịch",
        "action": "Câu có số lệch được giữ nguyên bản gốc và tô vàng; kiểm tra lại số/liều trước khi dùng.",
        "category": "dich",
    },
    "E-NUM-02": {
        "title": "Đoạn chỉ có số, giữ nguyên",
        "action": "Đây là hành vi đúng, không cần làm gì.",
        "category": "dich",
    },
    "E-FORM-01": {
        "title": "Công thức được giữ nguyên",
        "action": "Công thức không cần dịch; kiểm tra lại nếu công thức có chữ cần dịch.",
        "category": "bo-cuc",
    },
    "E-PLACE-01": {
        "title": "Bản dịch làm mất/lệch thuật ngữ, liều hoặc số được bảo vệ",
        "action": "Câu đó được giữ nguyên bản gốc và tô vàng (các câu khác vẫn dịch); sửa tay ở tab Hiệu chỉnh rồi bấm “Áp dụng sửa & dịch lại”.",
        "category": "dich",
    },
    "E-OUT-01": {
        "title": "Không ghi được file đích",
        "action": "Đóng file đích đang mở trong chương trình khác, kiểm tra quyền ghi thư mục rồi xuất lại.",
        "category": "xuat",
    },
    "E-OUT-02": {
        "title": "File đích đã tồn tại",
        "action": "Chọn ô 'Ghi đè file đã dịch' ở phần Xuất file trên tab Dịch nếu muốn thay file cũ, hoặc đổi tên file nguồn.",
        "category": "xuat",
    },
    "E-OUT-03": {
        "title": "Không có đoạn nào dịch được",
        "action": "Kiểm tra lại file gốc và nhà cung cấp dịch, rồi dịch lại.",
        "category": "xuat",
    },
    "E-OUT-04": {
        "title": "File xuất không qua kiểm chứng",
        "action": "Mở file xuất để kiểm tra thủ công; xem chi tiết lỗi trong báo cáo chất lượng.",
        "category": "xuat",
    },
    "E-UNK-99": {
        "title": "Lỗi chưa phân loại",
        "action": "Sao chép báo cáo lỗi và gửi kèm mã lỗi này khi cần hỗ trợ.",
        "category": "chung",
    },
}

# ------------------------------------------------------------------ ly do doan chua dich (CO DINH - 11 ly do)
# Khong them ly do moi ngoai danh sach nay: test hoi quy se fail neu
# xuat hien ly do la. Moi ly do anh xa sang 1 ma loi trong ERROR_CODES.
FAILURE_REASONS = {
    "khong_vua_khung": "E-FIT-01",
    "cong_thuc": "E-FORM-01",
    "chi_so": "E-NUM-02",
    "loi_dich": "E-TR-01",
    "trang_scan_ocr_loi": "E-OCR-02",
    "rong": "E-TR-02",
    "thieu_glyph": "E-GLYPH-01",
    "o_khong_vua": "E-FIT-01",
    "placeholder_hong": "E-PLACE-01",
    "tran_khung_sau_xuat": "E-FIT-01",
    "mat_so_tren_file": "E-NUM-01",
}

# Cau tieng Viet hien thi cho tung ly do (dung trong bao cao/GUI).
FAILURE_REASON_TEXT = {
    "khong_vua_khung": "Bản dịch không vừa khung, giữ nguyên gốc",
    "cong_thuc": "Công thức, giữ nguyên",
    "chi_so": "Đoạn chỉ có số, giữ nguyên",
    "loi_dich": "Lỗi dịch",
    "trang_scan_ocr_loi": "Trang scan OCR lỗi, giữ nguyên trang",
    "rong": "Đoạn dịch ra rỗng",
    "thieu_glyph": "Thiếu ký tự trong font đích, giữ nguyên ký tự gốc",
    "o_khong_vua": "Ô bảng không vừa, giữ nguyên ô",
    "placeholder_hong": "Bản dịch làm mất/lệch thuật ngữ, liều hoặc số được bảo vệ - giữ gốc chỗ đó",
    "tran_khung_sau_xuat": "Tràn khung sau khi xuất",
    "mat_so_tren_file": "Số bị mất/lệch trong bản dịch hoặc file đích - giữ gốc chỗ đó",
}


class AllProvidersBlocked(RuntimeError):
    """Tat ca provider deu bi chan (429/cooldown) - batch tam dung,
    cho nguoi dung bam "Tiep tuc dich" (GUI bat ngoai le nay).

    verification_url: neu Google nam trong so provider bi chan thi kem
    link translate.google.com/m de GUI mo trinh duyet cho nguoi dung
    xac minh (CAPTCHA) roi dich tiep - khong bao gio tu giai CAPTCHA."""

    code = "E-NET-03"

    def __init__(self, message, blocked=None, verification_url=None):
        super().__init__(message)
        self.blocked = list(blocked or [])
        self.verification_url = verification_url


class GoogleVerificationNeeded(RuntimeError):
    """Google tra trang CAPTCHA / redirect /sorry/ - can nguoi dung
    xac minh trong trinh duyet cua ho roi dich tiep.

    verification_url: link translate.google.com/m voi sl/tl/q cua block
    dang dich (GUI mo bang webbrowser). KHONG BAO GIO tu click hay
    giai CAPTCHA, khong doc profile trinh duyet cua nguoi dung."""

    code = "E-VERIFY-02"

    def __init__(self, message, verification_url=None):
        super().__init__(message)
        self.verification_url = verification_url
        self.verification_needed = True
        self.provider = "google"


class VerificationDeferredError(RuntimeError):
    """Nguoi dung bam 'De sau' o hop xac minh Google - dich tam dung,
    cho den khi ho bam 'Tiep tuc dich' de mo lai xac minh."""

    code = "E-VERIFY-01"

    def __init__(self, message="Da de xac minh Google sau"):
        super().__init__(message)
        self.provider = "google"


class FailureCollector:
    """Dem ly do doan chua dich theo trang, dung cho bao cao (A-07)."""

    def __init__(self):
        self.counts = Counter()
        self.items = []

    def record(self, reason, page=None, detail=""):
        if reason not in FAILURE_REASONS:
            raise ValueError(
                f"Ly do '{reason}' khong nam trong bang co dinh "
                f"({sorted(FAILURE_REASONS)}) - khong duoc them ly do moi tuy tien"
            )
        self.counts[reason] += 1
        self.items.append(
            {
                "reason": reason,
                "code": FAILURE_REASONS[reason],
                "page": page,
                "detail": detail,
            }
        )

    def summary(self):
        return dict(self.counts)

    def total(self):
        return sum(self.counts.values())

    def as_dict(self):
        return {"failure_reasons": dict(self.counts), "items": list(self.items)}

    def format(self, limit=25):
        lines = []
        for reason, n in self.counts.most_common():
            lines.append(
                f"  - {FAILURE_REASON_TEXT.get(reason, reason)} "
                f"[{FAILURE_REASONS[reason]}]: {n} doan"
            )
        for it in self.items[:limit]:
            pg = f"trang {it['page'] + 1}" if it["page"] is not None else "khong ro trang"
            lines.append(f"    * {pg}: {it['detail']}" if it["detail"] else f"    * {pg}")
        return "\n".join(lines)


def _strip_diacritics(text):
    """Bo dau tieng Viet de so sanh message (v1.6.6 Buoc 4): message
    runtime gio co dau day du ("trả về rỗng") nhung classify_exception
    match bang marker ASCII ("tra ve rong") — chuan hoa truoc khi match
    thi ca hai dang deu bat duoc, khong phu thuoc cach viet."""
    import unicodedata

    decomposed = unicodedata.normalize("NFD", str(text or ""))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")


def classify_exception(err):
    """Anh xa 1 ngoai le sang (ma loi, ly do). Khong bao gio raise."""
    try:
        # FIXJ-P (G3i I-5): ngoai le TU MANG ma ("E-PDF-02: File PDF bi cat dut...")
        # -> giu dung ma do (truoc day roi xuong E-UNK-99, mat ma + loi khuyen).
        _m = re.match(r"\s*(E-[A-Z]+-\d+)\s*:", str(err))
        if _m and _m.group(1) in ERROR_CODES:
            return _m.group(1), "loi_dich"
        # FIXT (cong PC that 2026-11-30): ban dich bi KIEM TRA loai mang ma o CUOI
        # \"... (E-NUM-01)\" / \"(E-PLACE-01)\" -> truoc day roi xuong E-UNK-99
        # \"Lỗi chưa phân loại\" (user khong biet chuyen gi xay ra).
        _m2 = re.search(r"\((E-NUM-01|E-PLACE-01)\)\s*$", str(err))
        if _m2 and type(err).__name__ == "RuntimeError":
            return _m2.group(1), ("mat_so_tren_file" if _m2.group(1) == "E-NUM-01" else "placeholder_hong")
        if type(err).__name__ == "OutputDestError":  # FIXJ-P2: dich xuat khong phai file thuong
            return ("E-OUT-04" if getattr(err, "reason", "") == "not-written" else "E-OUT-01"), "loi_dich"
        if isinstance(err, GoogleVerificationNeeded):
            return "E-VERIFY-02", "loi_dich"
        if isinstance(err, VerificationDeferredError):
            return "E-VERIFY-01", "loi_dich"
        if isinstance(err, AllProvidersBlocked):
            if getattr(err, "offline_missing", False):
                return "E-OFF-01", "loi_dich"  # che do chi offline thieu goi - khong phai loi mang
            if getattr(err, "offline_qa_only", False):
                return "E-TR-04", "loi_dich"  # fix45 p3: khong phai loi mang
            if getattr(err, "code", "") == "E-TR-05":
                return "E-TR-05", "loi_dich"  # FIXEYE-5: Google tra loi nhung bi kiem tra loai
            return "E-NET-03", "loi_dich"
        # Ban dich offline bi cong kiem tra tu choi (app/offline_mt) - so
        # ten lop de khong import vong.
        if type(err).__name__ == "OfflineQualityError":
            return "E-TR-04", "loi_dich"
        # HARDEN G3: PDF co mat khau mo (huy / sai 3 lan / khong khoa duoc ban dich).
        if type(err).__name__ == "PdfPasswordError":
            return "E-PDF-03", "loi_dich"
        # V-raw: file khong ton tai (vd: ban song ngu mo file goc da
        # bi xoa) phai ra E-PDF-01 (co hanh dong ro: kiem tra duong
        # dan) thay vi roi xuong E-UNK-99. Ly do giu "loi_dich" (nam
        # trong FAILURE_REASONS co dinh, khong them ly do moi).
        if isinstance(err, FileNotFoundError) or "no such file" in str(err).lower():
            return "E-PDF-01", "loi_dich"
        msg = _strip_diacritics(str(err).lower())
        name = type(err).__name__.lower()
        if "khong phai json" in msg or "not json" in msg:
            return "E-NET-06", "loi_dich"
        if (
            "429" in msg
            or "too many requests" in name
            or "too many requests" in msg
            or "rate limit" in msg
            or "rate_limited" in name
        ):
            return "E-NET-01", "loi_dich"
        if (
            isinstance(err, (ConnectionError, TimeoutError))
            or "connection" in msg
            or "timed out" in msg
            or "timeout" in msg
            or "timeout" in name
            or "name resolution" in msg
            or "unreachable" in msg
            or "network" in msg
            or "max retries" in msg
            # M-4: requests.* KHONG phai builtin - isinstance
            # (ConnectionError, TimeoutError) khong bat duoc chung
            # (requests thua ke IOError, khong phai TimeoutError).
            # Ten class la dau vet duy nhat khi msg rong (ReadTimeout
            # thuong co msg rong). Dung substring de ca urllib3
            # (NewConnectionError) cung duoc bat.
            or any(
                k in name
                for k in (
                    "connectionerror",
                    "connecttimeout",
                    "readtimeout",
                    "sslerror",
                    "chunkedencodingerror",
                    "toomanyredirects",
                    "requestexception",
                    "proxyerror",
                )
            )
            or "certificate" in msg
            # M-4: JSONDecodeError - msg "Expecting value..." khong
            # chua "not json" nen truoc day roi xuong E-UNK-99.
            or "jsondecodeerror" in name
            or "expecting value" in msg
            # M-4: loi HTTP 4xx/5xx (tru 429 da xu ly o tren) - nha
            # cung cap tu choi/loi, user can biet la loi mang.
            or re.search(r"http [45]\d\d", msg)
            or "forbidden" in msg
            or "bad gateway" in msg
            or "service unavailable" in msg
            or "internal server error" in msg
        ):
            return "E-NET-02", "loi_dich"
        if "tra ve rong" in msg or "empty response" in msg or "empty" in name:
            return "E-NET-04", "rong"
        if "placeholder" in msg:
            return "E-PLACE-01", "placeholder_hong"
        if "khong vua khung" in msg:
            return "E-FIT-01", "khong_vua_khung"
    except Exception:
        pass
    return "E-UNK-99", "loi_dich"


def format_error_report(code, file_name, detail, context=None):
    """Bao cao loi day du, dang text thuong de sao chep (nut "Sao chep
    bao cao" o hop Chi tiet loi se dung ham nay)."""
    info = ERROR_CODES.get(code, ERROR_CODES["E-UNK-99"])
    # v1.6.6 (Buoc 4, H4): bao cao copy duoc chi ghi TEN FILE, khong
    # ghi full path (lo duong dan cua user + dai vo dung).
    file_name = os.path.basename(str(file_name or "?")) if file_name else "?"
    try:
        os_name = f"{platform.system()} {platform.release()}"
    except Exception:
        os_name = "?"
    try:
        py_ver = sys.version.split()[0]
    except Exception:
        py_ver = "?"
    detail = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", str(detail or ""))
    detail = _redact_url_queries(detail)
    ctx = ""
    if context:
        parts = []
        for k, v in context.items():
            parts.append(f"{k}={str(v).replace(chr(10), ' ').replace(chr(13), ' ')[:200]}")
        ctx = " | ".join(parts)
    lines = [
        "=== BAO CAO LOI SachDich Pro ===",
        f"Thoi gian: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Phien ban: {config.VERSION}",
        f"He dieu hanh: {os_name}",
        f"Python: {py_ver}",
        f"File: {file_name or '?'}",
        f"Ma loi: {code} - {info['title']}",
        f"Hanh dong: {info['action']}",
        f"Chi tiet: {detail}",
    ]
    if ctx:
        lines.append(f"Ngu canh: {ctx}")
    lines.append(f"File log: {DEFAULT_LOG_PATH}")
    return "\n".join(lines)


# ------------------------------------------------------------------ ghi log ra file (A-13, loi B-03)
DEFAULT_LOG_PATH = config.LOG_PATH
_LOG_LOCK = threading.Lock()
_LOG_MAX_BYTES = 2_000_000  # 2 MB: vuot thi doi ten thanh .1 roi ghi moi


def _clean_log_text(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", str(text or ""))


# Query string trong URL co the chua NGUYEN VAN text tai lieu (C-1):
# exception cua requests nhung full URL kem 'q=<chunk sach>' vao
# str(e); log_event ghi nguyen str(e) -> noi dung sach (vd benh an)
# lot vao file log ma user co the gui cho nguoi khac. Cat bo moi
# query string va tham so q=/query= truoc khi ghi - giu lai
# scheme/host/path de van doan duoc loi (trang nao, provider nao).
_URL_QUERY_RE = re.compile(r"(https?://[^\s?#]+)\?[^\s]*")
_Q_PARAM_RE = re.compile(r"([?&](?:q|query)=)[^&\s]*")


def _redact_url_queries(text):
    """Cat query string khoi URL de noi dung tai lieu khong lot vao
    log/bao cao loi. Khong bao gio raise."""
    try:
        s = str(text or "")
        s = _URL_QUERY_RE.sub(r"\1?[query]", s)
        s = _Q_PARAM_RE.sub(r"\1[redacted]", s)
        return s
    except Exception:
        return ""


def log_event(level, code, message, context=None, path=None):
    """Ghi 1 dong log vao file. KHONG BAO GIO raise - log loi khong
    duoc lam hong qua trinh dich. KHONG truyen noi dung tai lieu vao
    message/context (chi metadata: ten file, trang, provider, ma loi).
    Dinh dang: 2026-11-21 16:40:01 [ERROR] [E-NET-01] noi dung | file=x.pdf page=3
    """
    try:
        level = str(level or "INFO").upper()
        if level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            level = "INFO"
        p = path or DEFAULT_LOG_PATH
        try:
            if os.path.exists(p) and os.path.getsize(p) > _LOG_MAX_BYTES:
                try:
                    os.replace(p, p + ".1")
                except OSError:
                    pass
        except OSError:
            pass
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        ctx = ""
        if context:
            parts = []
            for k, v in context.items():
                v = (
                    _redact_url_queries(_clean_log_text(str(v)))
                    .replace("\n", " ")
                    .replace("\r", " ")[:200]
                )
                parts.append(f"{k}={v}")
            ctx = " | " + " ".join(parts)
        line = f"{ts} [{level}] [{code}] {_redact_url_queries(_clean_log_text(message))}{ctx}\n"
        parent = os.path.dirname(p)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with _LOG_LOCK:
            with open(p, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        pass


# ------------------------------------------------------------------ suc khoe file PDF (A-27)
def probe_pdf_health(path):
    """Thu mo + luu vong (round-trip) de phat hien file hong TRUOC khi
    dich, thay vi crash giua chung. Tra ve (ok, code, detail):
    ok=True thi code=''. Bat: khong phai PDF, rac giua file, ma hoa,
    0 trang, va file CAT DUT (B-09: fitz tu sua duoc file mat trailer
    - mo + luu van duoc nhung noi dung cuoi co the mat lang, do that
    cat 15% mat 106 ky tu ma probe cu van bao OK - nen kiem tra them
    %%EOF trong 4096 byte cuoi; file co rac thua sau %%EOF van qua
    vi chi can %%EOF xuat hien trong duoi file)."""
    if not os.path.isfile(path):
        return False, "E-PDF-01", f"Khong tim thay file: {os.path.basename(path)}"
    try:
        with open(path, "rb") as f:
            head = f.read(5)
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 4096))
            tail = f.read()
        # Chi file bat dau bang %PDF- moi xet cat dut: file rac khong
        # phai PDF thi de buoc mo duoi bao "Khong mo duoc file PDF"
        # cho dung ban chat (khong bao nham la "bi cat dut").
        if head == b"%PDF-" and b"%%EOF" not in tail:
            return (
                False,
                "E-PDF-02",
                "File PDF bi cat dut (thieu %%EOF cuoi file) - hay tai lai file day du",
            )
    except OSError:
        pass
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            return False, "E-PDF-02", "Chua cai PyMuPDF nen khong kiem tra duoc file"
    try:
        doc = fitz.open(path)
    except Exception as e:  # noqa
        return False, "E-PDF-02", f"Khong mo duoc file PDF: {e}"
    try:
        if getattr(doc, "needs_pass", False):
            return False, "E-PDF-03", "PDF bi khoa bang mat khau"
        if len(doc) == 0:
            return False, "E-PDF-02", "PDF co 0 trang"
        buf = io.BytesIO()
        doc.save(buf)
        return True, "", f"OK, {len(doc)} trang"
    except Exception as e:  # noqa
        return False, "E-PDF-02", f"File PDF hong (khong luu vong duoc): {e}"
    finally:
        try:
            doc.close()
        except Exception:
            pass


# ------------------------------------------------------------------ luu nhe cho sach day (A-27)
LIGHT_SAVE_MIN_PAGES = 200
LIGHT_SAVE_MIN_BYTES = 50 * 1024 * 1024  # 50 MB


def light_save_options(page_count, file_size_bytes):
    """Che do luu cho file dich: sach day (>= 200 trang) hoac file lon
    (>= 50 MB) thi luu nhe (garbage=1, khong nen) de buoc save cuoi
    khong ket/chet RAM; sach thuong luu day du (garbage=3, deflate)."""
    if page_count >= LIGHT_SAVE_MIN_PAGES or (file_size_bytes or 0) >= LIGHT_SAVE_MIN_BYTES:
        return {"garbage": 1, "deflate": False}
    return {"garbage": 3, "deflate": True}
