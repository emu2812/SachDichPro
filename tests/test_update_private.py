"""Truong hop kho phat hanh o che do RIENG TU (private) - van phai xu ly dung.

Kiem tra ban moi an danh nhan 404 -> update_state() phai tra "blocked"
(GUI noi ro + mo trang Releases), KHONG duoc im lang "up-to-date".
Mat mang / bi gioi han luot (403 + X-RateLimit-Remaining: 0) van la
"up-to-date" im lang nhu cu (binh thuong, khong lam phien).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unittest import mock  # noqa: E402

import _isolate  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import update as upd  # noqa: E402
from app.i18n import STRINGS  # noqa: E402

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS", name)
    else:
        FAIL += 1
        print("FAIL", name, extra)


class FakeResp:
    def __init__(self, code, payload=None, headers=None):
        self.status_code = code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"{self.status_code}", response=self)


def run_state(get_side_effect):
    import requests

    with mock.patch.object(upd, "can_self_update", return_value=True), mock.patch.object(
        upd, "staged_version", return_value=None
    ), mock.patch.object(upd, "install_directory", return_value=None), mock.patch.object(
        requests, "get", side_effect=get_side_effect
    ) as g:
        st = upd.update_state("v1.6.7")
    return st, g


# 1. Kho rieng tu: ca /releases?per_page va /latest deu 404.
st, g = run_state(lambda url, timeout=10: FakeResp(404, {"message": "Not Found"}))
check("404 (kho rieng tu) -> status blocked", st["status"] == "blocked", repr(st))
check("blocked -> url la trang Releases", st["url"] == upd.RELEASES_PAGE, st["url"])
check("blocked -> LAST_CHECK=blocked", upd.LAST_CHECK == "blocked", upd.LAST_CHECK)
check("404 -> chi 2 request (list + latest), khong lap", g.call_count == 2, str(g.call_count))

# 2. 401 cung la blocked.
st, _ = run_state(lambda url, timeout=10: FakeResp(401))
check("401 -> blocked", st["status"] == "blocked", repr(st))

# 3. 403 KHONG phai rate-limit -> blocked.
st, _ = run_state(lambda url, timeout=10: FakeResp(403, headers={"X-RateLimit-Remaining": "42"}))
check("403 (cam truy cap) -> blocked", st["status"] == "blocked", repr(st))

# 4. 403 do het luot -> im lang up-to-date (khong phai loi cua kho).
st, _ = run_state(lambda url, timeout=10: FakeResp(403, headers={"X-RateLimit-Remaining": "0"}))
check("403 het luot -> up-to-date im lang", st["status"] == "up-to-date", repr(st))


# 5. Mat mang -> im lang up-to-date.
def boom(url, timeout=10):
    import requests

    raise requests.ConnectionError("no network")


st, _ = run_state(boom)
check("mat mang -> up-to-date im lang", st["status"] == "up-to-date", repr(st))
check("mat mang -> LAST_CHECK=offline", upd.LAST_CHECK == "offline", upd.LAST_CHECK)

# 6. 500 -> offline (loi tam cua GitHub), im lang.
st, _ = run_state(lambda url, timeout=10: FakeResp(500))
check("500 -> up-to-date im lang", st["status"] == "up-to-date", repr(st))

# 7. Kho doc duoc + co ban moi -> available; LAST_CHECK reset ve ok.
rel = {
    "tag_name": "v9.9.9",
    "draft": False,
    "prerelease": False,
    "assets": [{"name": upd.WINDOWS_ASSET, "browser_download_url": "https://x/z.zip", "size": 5}],
}
st, _ = run_state(lambda url, timeout=10: FakeResp(200, [rel] if "per_page" in url else rel))
check("200 co ban moi -> available", st["status"] == "available" and st["tag"] == "v9.9.9", repr(st))
check("sau thanh cong LAST_CHECK=ok (khong dinh blocked cu)", upd.LAST_CHECK == "ok", upd.LAST_CHECK)

# 8. Kho doc duoc, khong co ban moi -> up-to-date (khong bao blocked nham).
old = dict(rel, tag_name="v1.6.7")
st, _ = run_state(lambda url, timeout=10: FakeResp(200, [old] if "per_page" in url else old))
check("200 khong ban moi -> up-to-date", st["status"] == "up-to-date", repr(st))

# 9. Chuoi 3 ngon ngu: day du, co 'GitHub', khong ma ky thuat.
for lang in ("vi", "en", "fr"):
    d = STRINGS[lang]
    keys = ("update_pill_blocked", "update_blocked_line", "update_blocked_title", "update_blocked_body")
    ok = all(k in d and d[k].strip() for k in keys)
    check(f"{lang}: du 4 chuoi blocked", ok)
    txt = d.get("update_blocked_line", "")
    check(f"{lang}: dong bao co GitHub, khong ma HTTP", "GitHub" in txt and "404" not in txt and "HTTP" not in txt, txt)
check(
    "vi: dung cau nguoi dung yeu cau",
    STRINGS["vi"]["update_blocked_line"]
    == "Không kiểm tra được bản mới tự động — tải bản mới tại trang GitHub của bạn (cần đăng nhập).",
)

# 10. FIXT (cong PC that 2026-11-30): kho PUBLIC chua co release nao ->
# /releases?per_page tra 200 [] , /latest tra 404 -> PHAI la up-to-date (khong banner
# gia "Mở trang tải bản mới" / "cần đăng nhập").
st, g = run_state(lambda url, timeout=10: FakeResp(200, []) if "per_page" in url else FakeResp(404, {"message": "Not Found"}))
check("kho public chua co release -> up-to-date, khong blocked", st["status"] == "up-to-date" and upd.LAST_CHECK == "ok", repr(st))
# 11. Chi co release mo hinh (models-v1) -> up-to-date
mrel = {"tag_name": "models-v1", "draft": False, "prerelease": True, "assets": []}
st, g = run_state(lambda url, timeout=10: FakeResp(200, [mrel]) if "per_page" in url else FakeResp(404, {}))
check("chi co models-v1 -> up-to-date, khong blocked", st["status"] == "up-to-date" and upd.LAST_CHECK == "ok", repr(st))

print(f"PASSED {PASS}/{PASS + FAIL}")
sys.exit(1 if FAIL else 0)
