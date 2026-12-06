"""1.6.8: "Khi dịch xong" - cho máy NGỦ hoặc TẮT MÁY sau khi cả đợt dịch xong.

Quy tắc (an toàn trước):
  * Chỉ chọn cho PHIÊN này (không lưu vào settings): mở lại app luôn là "Không làm gì",
    tránh hôm sau máy tự tắt khi người dùng đã quên.
  * Chỉ hành động khi cả đợt KẾT THÚC THẬT (file đã lưu + đã mở): không khi người dùng
    bấm Dừng, không khi còn file chờ mật khẩu (cần người), không khi app còn việc khác
    đang chạy (xuất bố cục, PDF tìm được chữ...).
  * Luôn đếm ngược COUNTDOWN_S giây với nút Huỷ trước khi làm.
  * Chỉ Windows; máy khác -> báo "không hỗ trợ", không làm gì.
  * Tắt máy = lệnh Windows "shutdown /s /t 0" (Windows tự đóng chương trình, KHÔNG /f
    để không ép mất dữ liệu chưa lưu của chương trình khác). Ngủ = powrprof
    SetSuspendState(0,0,0) (nếu Windows bật ngủ đông - hibernate - máy có thể ngủ đông
    thay vì ngủ: giới hạn của Windows, ghi trong chuỗi giải thích).
"""

from __future__ import annotations

import os
import subprocess

ACTIONS = ("none", "sleep", "shutdown")
COUNTDOWN_S = 60


def normalize(action):
    a = str(action or "none").strip().lower()
    return a if a in ACTIONS else "none"


def should_act(action, batch, stopped=False, pw_pending=None, busy=False):
    """True khi được phép làm action sau đợt dịch. batch = (done, total, part, err)
    hoặc None (không phải cuối đợt thật)."""
    if normalize(action) == "none" or not batch:
        return False
    if stopped or busy or (pw_pending or []):
        return False
    return True


def command_for(action, os_name=None):
    """Lệnh (argv) cho tắt máy; None cho ngủ (dùng API) / none / không hỗ trợ."""
    os_name = os_name or os.name
    if os_name != "nt":
        return None
    if normalize(action) == "shutdown":
        return ["shutdown", "/s", "/t", "0"]
    return None


def _suspend():  # pragma: no cover - chi Windows
    import ctypes

    return bool(ctypes.windll.powrprof.SetSuspendState(0, 0, 0))


def run(action, os_name=None, _runner=None, _suspender=None):
    """Thực hiện. Trả 'done' / 'unsupported' / 'none' / 'error:<Loai>'. Không ném lỗi."""
    a = normalize(action)
    if a == "none":
        return "none"
    if (os_name or os.name) != "nt":
        return "unsupported"
    try:
        if a == "shutdown":
            runner = _runner or (lambda argv: subprocess.run(argv, check=True,
                                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
            runner(command_for(a, "nt"))
        else:
            ok = (_suspender or _suspend)()
            if ok is False:
                return "error:SetSuspendState"
        return "done"
    except Exception as e:  # noqa: BLE001
        return "error:" + type(e).__name__
