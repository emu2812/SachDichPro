"""G3a (fix45 final, 2026-11-25) - BLOCKER-2, MAJOR-3, MAJOR-5, m-12, m-14,
m-15, m-16.

Chay:  xvfb-run -a -s "-screen 0 1366x768x24" python tests/test_final_g3a.py
Khong can mang (Google gia lap: patch translator._google_translate).

  A. OnlinePolicy dang "offline": thu Google 1 lan moi next_probe_gap()
     (khong thu som hon), co lai -> phat "resumed"; "Chỉ dịch offline" -> 0 lan.
  B. MAJOR-3 nang cap an toan: file user da sua -> khong ghi de + bao 1 cau;
     file da xoa -> bo viec, khong tao lai; thay file loi (WinError 32 gia lap)
     -> don file tam; file trung ten file tam cua user -> khong dung toi.
  C. MAJOR-5: 71 canh bao THAT tu bench -> for_user en/fr: 0 chu rieng tieng
     Viet, 0 ma loi / ma doan; vi: 0 ma loi / ma doan.
  D. m-12 settings.json hong -> doi ten .hong.json, bao 1 lan, khong ghi de;
     luu nguyen tu (khong con file .tmp). m-14/m-15/m-16.
  E. GUI THAT (BLOCKER-2 dau-cuoi, KHONG goi _on_online_back bang tay):
     E1 xuat PDF giu bo cuc -> Google sap -> bam "Dịch offline ngay" -> Google
        co lai SAU dot -> het dot app tu nang cap file -> 0 doan offline.
     E2 Google co lai GIUA dot (dang dich offline) -> lan thu dinh ky phat
        "resumed" -> nang cap chay SAU khi dot xong -> file 0 doan offline.
     E3 tat app khi con viec cho nang cap -> mo app moi: Google con bi chan
        (cooldown) -> 0 request, hen lai; het chan -> tu nang cap.
     E4 hop Chi tiet loi (en): khong ma loi / ma doan.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402

_DATA = config.BASE_DIR
os.makedirs(_DATA, exist_ok=True)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump(
        {
            "ui_lang": "vi",
            "translate_provider": "google",
            "src_lang": "en",
            "dst_lang": "vi",
            "translate_delay": 0,
            "google_batch": False,
            "medical_glossary": False,
            "specialty": "general",
            "libretranslate_url": "",
            "offline_fallback_policy": "ask",
            # ONL (user 2026-11-26 14:12): bo test N3 -> che do (2) TUONG MINH
            # (mac dinh moi la "Chỉ dịch online").
            "translate_mode": "online_ask_offline",
        },
        _f,
    )

from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402
from app import warn_i18n  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ====================================================================== A
print("== A. dang dich offline: thu Google dinh ky, lich lich su ==")


class _Tr:
    def __init__(self, **settings):
        self.settings = dict({OP.SETTING_KEY: "ask"}, **settings)
        self.provider_notices = {}
        self._upgrading_offline = False
        self.events = []
        self.on_online_status = lambda info: self.events.append(info["state"])

    def _provider_chain(self):
        return ["google", "argos"]


class _NoBlock:
    def is_blocked(self, p):
        return False

    def remaining(self, p):
        return 0


_tr = _Tr()
_tr.cooldown = _NoBlock()
_tr.browser_block = _NoBlock()
pol = OP.OnlinePolicy(_tr)
_clk = [1_000_000.0]
pol.now = lambda: _clk[0]
probes = []
_google_ok = [False]


def _probe():
    probes.append(_clk[0])
    return "Bản dịch" if _google_ok[0] else None


pol.choose_offline_now()
gap = pol.next_probe_gap()
r1 = [pol.gate("t", "en", "vi", ["google: mất mạng"], _probe) for _ in range(5)]
check("A1 ngay sau 'Dịch offline ngay': dich offline, 0 lan thu Google (chua toi lich)",
      all(r == ("offline", None) for r in r1) and not probes, f"gap={gap} probes={len(probes)}")
_clk[0] += gap + 0.5
r2 = pol.gate("t", "en", "vi", ["x"], _probe)
check("A2 toi lich, Google van loi -> thu DUNG 1 lan, van offline, khong 'resumed'",
      r2 == ("offline", None) and len(probes) == 1 and "resumed" not in _tr.events, str(probes))
r3 = [pol.gate("t", "en", "vi", ["x"], _probe) for _ in range(5)]
check("A3 vua thu xong -> 5 doan sau 0 lan thu them (ton trong gian cach)",
      len(probes) == 1 and all(r == ("offline", None) for r in r3))
_google_ok[0] = True
_clk[0] += gap + 0.5
r4 = pol.gate("t", "en", "vi", ["x"], _probe)
check("A4 Google co lai -> doan nay lay ban online + phat 'resumed' (1 lan)",
      r4 == ("online", "Bản dịch") and _tr.events.count("resumed") == 1, f"{r4} {_tr.events}")
check("A5 lua chon offline cua user giu nguyen (khong doi luong dot dang chay)", pol.session_choice == "offline")
check("A6 thu Google khi dang offline: moi lan cho bi cat ngang ngay (khong treo dot)",
      pol._probing_offline is False and pol.abort_reason() == "offline")
_tr2 = _Tr(offline_only=True)
_tr2.cooldown = _tr2.browser_block = _NoBlock()
p2 = OP.OnlinePolicy(_tr2)
p2.now = lambda: _clk[0] + 10_000
p2.choose_offline_now()
_clk[0] += 99_999
p2.gate("t", "en", "vi", ["x"], _probe)
check("A7 'Chỉ dịch offline' -> khong bao gio thu Google", len(probes) == 2, str(len(probes)))


class _Blocked(_NoBlock):
    def is_blocked(self, p):
        return p == "google"

    def remaining(self, p):
        return 500.0


_tr3 = _Tr()
_tr3.cooldown = _Blocked()
_tr3.browser_block = _NoBlock()
p3 = OP.OnlinePolicy(_tr3)
check("A8 Google dang cooldown 500 s -> upgrade_wait = 501 s, next_probe_gap >= 501 s",
      p3.upgrade_wait() == 501.0 and p3.next_probe_gap() >= 501.0, f"{p3.upgrade_wait()} {p3.next_probe_gap()}")
check("A9 Google khong bi chan -> upgrade_wait = 0", pol.upgrade_wait() == 0.0)

# ====================================================================== B
print("== B. MAJOR-3 nang cap khong pha du lieu user ==")
WB = tempfile.mkdtemp(prefix="g3a_b ")


class _FakePol:
    session_choice = None


skips = []
probe_calls = []
trB = type("TrB", (), {})()
trB.online_policy = _FakePol()
trB._upgrading_offline = False
trB.provider_notices = {}
trB.probe_online = lambda: probe_calls.append(1) or True
trB.on_offline_upgrade_skipped = lambda notice: skips.append(notice)
upgraded = []
trB.on_offline_upgraded = lambda n, msg: upgraded.append(n)


def fake_translate(src, tmp, translator, opts, tess):
    assert translator._upgrading_offline
    with open(tmp, "wb") as f:
        f.write(b"%PDF-UPGRADED")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 10}


srcB = os.path.join(WB, "Sách gốc (1).pdf")
dstB = os.path.join(WB, "Sách gốc (1)_vi.pdf")
open(srcB, "wb").write(b"%PDF-SRC")
open(dstB, "wb").write(b"%PDF-OFFLINE")
store = OP.PendingUpgrades(os.path.join(WB, "pending.json"))
rec = store.record(srcB, dstB, {"dst_lang": "vi"}, {"offline_blocks": 3, "translated_blocks": 10})
check("B1 record luu dau van tay file ket qua (sha256 + mtime + size)",
      isinstance(rec.get("dst_fp"), dict) and len(rec["dst_fp"].get("sha256", "")) == 64 and rec["dst_fp"].get("mtime"))
time.sleep(0.02)
open(dstB, "wb").write(b"%PDF-OFFLINE+USER-ANNOTATIONS")
n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B2 user da sua file -> 0 doan nang cap, ghi chu cua user CON NGUYEN",
      n == 0 and open(dstB, "rb").read() == b"%PDF-OFFLINE+USER-ANNOTATIONS")
check("B3 ... bao user DUNG 1 cau (co ten file, khong duong dan / ma loi)",
      len(skips) == 1 and "Sách gốc (1)_vi.pdf" in skips[0] and WB not in skips[0]
      and not warn_i18n.TECH_RE.search(skips[0]), str(skips))
check("B4 ... cau bao co ban en/fr", "not upgraded" in warn_i18n.for_user(skips[0], "en")
      and "pas été mise à niveau" in warn_i18n.for_user(skips[0], "fr"), warn_i18n.for_user(skips[0], "en"))
check("B5 ... bo viec khoi danh sach + KHONG goi mang (khong thu Google vo ich)", not store.list() and not probe_calls)
n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B6 lan sau: khong bao lai", len(skips) == 1 and n == 0)
# (2) publish loi
open(dstB, "wb").write(b"%PDF-OFFLINE")
store.record(srcB, dstB, {"dst_lang": "vi"}, {"offline_blocks": 3, "translated_blocks": 10})
with patch.object(PT, "safe_publish", lambda tmp, dst, overwrite=False, retries=9: ("error", "WinError 32 (giả lập)")):
    n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
left = [f for f in os.listdir(WB) if "nang-cap-online" in f]
check("B7 thay file loi (WinError 32 gia lap) -> 0 doan, file tam DA DON, file cu giu nguyen",
      n == 0 and not left and open(dstB, "rb").read() == b"%PDF-OFFLINE", str(left))
check("B8 ... viec van cho (thu lai lan sau)", len(store.list()) == 1)
with patch.object(PT, "safe_publish", side_effect=OSError("WinError 32")):
    n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B9 safe_publish raise -> khong vo, file tam da don",
      n == 0 and not [f for f in os.listdir(WB) if "nang-cap-online" in f])
# (3) file trung ten file tam cua user
user_tmp = os.path.join(WB, "Sách gốc (1)_vi.nang-cap-online.pdf")
open(user_tmp, "wb").write(b"USER-OWN-FILE")
n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B10 user co file trung ten file tam -> file do KHONG bi dung toi; nang cap van xong",
      n == 3 and open(user_tmp, "rb").read() == b"USER-OWN-FILE" and open(dstB, "rb").read() == b"%PDF-UPGRADED"
      and not store.list(), str(os.listdir(WB)))
os.remove(user_tmp)
# (4) file da xoa
store.record(srcB, dstB, {"dst_lang": "vi"}, {"offline_blocks": 3, "translated_blocks": 10})
os.remove(dstB)
probe_calls.clear()
n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B11 user da xoa file ket qua -> KHONG tao lai, bo viec, 0 request",
      n == 0 and not os.path.exists(dstB) and not store.list() and not probe_calls)
# (5) user sua file TRONG luc dang dich lai (truoc khi thay)
open(dstB, "wb").write(b"%PDF-OFFLINE")
store.record(srcB, dstB, {"dst_lang": "vi"}, {"offline_blocks": 3, "translated_blocks": 10})


def translate_and_user_edits(src, tmp, translator, opts, tess):
    out = fake_translate(src, tmp, translator, opts, tess)
    time.sleep(0.02)
    with open(dstB, "ab") as f:
        f.write(b"+NOTE")
    return out


n = OP.upgrade_all(trB, store=store, translate_fn=translate_and_user_edits)
check("B12 user sua file trong luc app dang dich lai -> khong ghi de, file tam da don",
      n == 0 and open(dstB, "rb").read() == b"%PDF-OFFLINE+NOTE"
      and not [f for f in os.listdir(WB) if "nang-cap-online" in f])
# (6) viec cu (chua co dau van tay) + file khong doi -> van nang cap
open(dstB, "wb").write(b"%PDF-OFFLINE")
store.record(srcB, dstB, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 10})
_d = json.load(open(store.path, encoding="utf-8"))
for v in _d.values():
    v.pop("dst_fp", None)
    v["recorded_at"] = time.time() + 5
json.dump(_d, open(store.path, "w", encoding="utf-8"))
n = OP.upgrade_all(trB, store=store, translate_fn=fake_translate)
check("B13 viec tu ban cu (khong co dau van tay), file khong doi -> van nang cap", n == 2, str(n))

# ====================================================================== C
print("== C. MAJOR-5 canh bao cho nguoi dung ==")
VI_ONLY = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹĩũĂĐƠƯ]", re.I)
TECH = re.compile(r"E-[A-Z]+-\d+|\bp\d{4}-[sbc]\d{3}\b|HTTP \d{3}|[A-Za-z]:\\|/home/|\.json\b|\.py\b")

BENCH_WARNINGS = [
    "Trang 1 (scan): 1 dòng chữ trong hình/vùng bảo vệ giữ nguyên (không dịch để không phá hình) - trang này CHƯA dịch 100%: 4",
    "Trang 1 (scan): 13/28 dòng CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%: Mortality remains high despite modern | therapy. Recent trials show that | sacubitril-valsartan reduces death by | 20 percent compared with enalapril. | Dosage: start 49/51 mg twice daily, | double every 2-4 weeks to 97/103 mg. | Renal function (eGFR) must be checked | before each titration. Serum potassium",
    "Trang 1 (scan): 6/6 dòng CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%: 第三章免疫球蛋白 | 抗体是浆细胞在抗原刺激下产生的糖蛋白。每个免疫球蛋白分子由两条相同的重链和两条相 | 轻链组成，并通过二硫键连接。可变区构成抗原结合部位，而重链恒定区决定分子的效应功 | 图3.1 浆细胞分泌抗体的示意图 | 血清免疫球蛋白水平应在每一位一年内发生两次以上肺炎的患者中检测，并且在开始替代治 | 前应评估疫苗接种后的特异性抗体反应。",
    "Trang 1 (scan): Có 13 ô bảng mà lần đọc cả trang bỏ sót (bộ đọc coi vùng bảng là hình) - đã đọc lại riêng từng ô để không mất chữ",
    "Trang 1 (scan): Có 4 chỗ trên trang có nét chữ mà lần đọc đầu bỏ sót - đã đọc lại riêng và tô vàng chữ ở đó (hoặc chữ ngay cạnh) để bạn kiểm tra",
    "Trang 1 (scan): Giữ nguyên vùng hình/công thức theo mô hình bố cục: 1 dòng nằm trong hình/ảnh minh hoạ (không dịch, không viết đè lên hình)",
    "Trang 1 (scan): Giữ nguyên vùng hình/công thức theo mô hình bố cục: 4 dòng công thức (không dịch, không viết đè lên hình)",
    "Trang 1 (scan): Giữ nguyên vùng hình/trang trí: bỏ qua 1 dòng nét vẽ bị máy đọc nhầm thành chữ rác (không dịch, không viết đè lên hình)",
    "Trang 1 (scan): Giữ nguyên vùng hình/trang trí: bỏ qua 10 dòng nét vẽ bị máy đọc nhầm thành chữ rác (không dịch, không viết đè lên hình)",
    "Trang 1 (scan): Kiểm chéo 2 mô hình: 1 từ hai mô hình đọc khác nhau - đã chọn bản tin cậy hơn và tô vàng để bạn liếc lại",
    "Trang 1 (scan): Kiểm chéo 2 mô hình: 2 từ hai mô hình đọc khác nhau - đã chọn bản tin cậy hơn và tô vàng để bạn liếc lại",
    "Trang 1 (scan): Kiểm chéo 2 mô hình: 3 từ hai mô hình đọc khác nhau - đã chọn bản tin cậy hơn và tô vàng để bạn liếc lại",
    "Trang 1 (scan): Trang quá mờ (độ nét 244): dấu ngoặc/dấu câu toàn khoảng và nửa khoảng không phân biệt được bằng mắt máy - đã tô vàng 3 chữ có các dấu này để bạn kiểm tra (nên quét lại trang ở 300 dpi nếu được)",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s001",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s002",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s003",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s004",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s005",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s006",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s008",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s010",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s012",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s014",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s016",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s017",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s018",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s019",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s020",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s021",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s022",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s023",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s024",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s025",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s026",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s027",
    "Trang 1 (scan): lỗi dịch dòng scan - giữ nguyên dòng gốc (E-TR-04): p0001-s028",
    "Trang 1 (scan): Đã bỏ 1 mảnh chữ rác dính ở đầu/cuối dòng (nét vẽ/biểu tượng cạnh chữ thật)",
    "Trang 1 (scan): Đã tự sửa 1 chỗ chữ số bị đọc nhầm thành chữ cái (ví dụ S00 mg → 500 mg) - nên liếc lại các số đã tô vàng",
    "Trang 1 (scan): đoạn p0001-s002 (2 dòng) dịch không đạt (E-TR-04) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
    "Trang 1 (scan): đoạn p0001-s004 (13 dòng) dịch không đạt (E-TR-04) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
    "Trang 1 (scan): đoạn p0001-s005 (2 dòng) dịch không đạt (E-TR-04) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
    "Trang 1 (scan): đoạn p0001-s016 (13 dòng) dịch không đạt (E-TR-04) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
    "Trang 1: lỗi dịch đoạn p0001-b004: Tất cả nhà cung cấp miễn phí đều lỗi: Dịch offline (đã thử unknown) [E-UNK-99]: Dịch offline cần biết ngôn ngữ gốc (chưa nhận diện được)",
    "Trang 1: p0001-b001: dịch offline — nên dịch lại online",
    "Trang 1: p0001-b002: dịch offline — nên dịch lại online",
    "Trang 1: p0001-b003: dịch offline — nên dịch lại online",
    "Trang 1: p0001-b005: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s001: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s002: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s003: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s004: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s005: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s006: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s007: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s008: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s009: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s010: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s011: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s012: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s013: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s014: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s015: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s016: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s017: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s018: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s019: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s020: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s023: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s027: dịch offline — nên dịch lại online",
    "Trang 1: p0001-s028: dịch offline — nên dịch lại online",
    "Trang 2: p0002-s001: dịch offline — nên dịch lại online",
]

check("C0 du 71 canh bao that tu bench", len(BENCH_WARNINGS) == 71, str(len(BENCH_WARNINGS)))
for _lg in ("en", "fr"):
    _bad_vi = [warn_i18n.for_user(w, _lg) for w in BENCH_WARNINGS if VI_ONLY.search(warn_i18n.for_user(w, _lg))]
    _bad_t = [warn_i18n.for_user(w, _lg) for w in BENCH_WARNINGS if TECH.search(warn_i18n.for_user(w, _lg))]
    check(f"C1 {_lg}: 71/71 khong con chu rieng tieng Viet", not _bad_vi, str(_bad_vi[:2]))
    check(f"C2 {_lg}: 71/71 khong ma loi / ma doan noi bo", not _bad_t, str(_bad_t[:2]))
    _raw_vi = [w for w in BENCH_WARNINGS if VI_ONLY.search(warn_i18n.render(w, _lg))]
    check(f"C3 {_lg}: render() (bao cao chat luong) 71/71 khong con tieng Viet", not _raw_vi, str(_raw_vi[:1]))
_bad_v = [warn_i18n.for_user(w, "vi") for w in BENCH_WARNINGS if TECH.search(warn_i18n.for_user(w, "vi"))]
check("C4 vi: 71/71 khong ma loi / ma doan noi bo", not _bad_v, str(_bad_v[:2]))
check("C5 vi: noi dung giu nguyen y (khong mat cau)",
      all(len(warn_i18n.for_user(w, "vi")) >= 15 for w in BENCH_WARNINGS))
_w = "Trang 2 (scan): Giữ nguyên vùng hình/công thức theo mô hình bố cục: 1 dòng nằm trong hình/ảnh minh hoạ; 4 dòng công thức (không dịch, không viết đè lên hình)"
check("C6 danh sach ly do '; ' dich tung phan (en)",
      warn_i18n.for_user(_w, "en") == "Page 2 (scan): Picture/formula areas kept as is (found by the page layout model): "
      "1 line(s) inside a picture/illustration; 4 formula line(s) (not translated, nothing written over the picture)",
      warn_i18n.for_user(_w, "en"))
_w2 = "Trang 1: lỗi dịch đoạn p0001-b004: Tất cả nhà cung cấp miễn phí đều lỗi: Dịch offline (đã thử unknown) [E-UNK-99]: x"
check("C7 'lỗi dịch đoạn' -> vi cau don gian, khong chi tiet ky thuat",
      warn_i18n.for_user(_w2, "vi") == "Trang 1: một đoạn không dịch được - giữ nguyên bản gốc, CHƯA DỊCH (chi tiết trong file nhật ký)",
      warn_i18n.for_user(_w2, "vi"))
check("C8 ban luu (JSON / file log) giu nguyen ma de ho tro", warn_i18n.wmsg("pt_scan_tr_err", code="E-TR-04", ref="p0001-s001").endswith("p0001-s001"))
# cac mau i18n moi deu khop dung chuoi noi phat trong pdf_translate.py
_src = open(os.path.join(ROOT, "app", "pdf_translate.py"), encoding="utf-8").read()
for _needle in ("dòng CHƯA DỊCH (giữ nguyên tiếng gốc)", "trang này CHƯA dịch 100%: ", "Giữ nguyên vùng hình/công thức theo mô hình ",
                "giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)", "lỗi dịch đoạn {bref}: {e}",
                "dòng nằm trong hình/ảnh minh hoạ", "dòng công thức", "giữ NGUYÊN tiêu đề gốc, CHƯA DỊCH"):
    check(f"C9 chuoi noi phat con trong pdf_translate.py: {_needle[:40]}", _needle in _src)

# ====================================================================== D
print("== D. m-12 settings / m-14 / m-15 / m-16 ==")
_good = config.load_settings()
check("D1 settings.json doc duoc binh thuong", _good.get("ui_lang") == "vi" and config.consume_corrupt_notice() is None)
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    f.write('{"ui_lang": "fr", "dst_lang": "vi", BROKEN')
_broken = open(config.SETTINGS_PATH, encoding="utf-8").read()
s_bad = config.load_settings()
_bak = os.path.join(_DATA, "settings.hong.json")
check("D2 settings.json hong -> doi ten thanh settings.hong.json (noi dung nguyen ven)",
      os.path.exists(_bak) and open(_bak, encoding="utf-8").read() == _broken and not os.path.exists(config.SETTINGS_PATH))
check("D3 ... app chay voi mac dinh (khong crash)", s_bad.get("ui_lang") == config.DEFAULT_SETTINGS.get("ui_lang"))
_nm = config.consume_corrupt_notice()
check("D4 ... bao user 1 lan (ten file, khong duong dan)", _nm == "settings.hong.json" and config.consume_corrupt_notice() is None, str(_nm))
check("D5 ... luu lai -> file moi, ban hong KHONG bi ghi de",
      config.save_settings(dict(s_bad, ui_lang="vi")) and open(_bak, encoding="utf-8").read() == _broken
      and json.load(open(config.SETTINGS_PATH, encoding="utf-8")).get("ui_lang") == "vi")
check("D6 luu nguyen tu: khong con file .tmp", not os.path.exists(config.SETTINGS_PATH + ".tmp"))
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    f.write("[1, 2]")
config.load_settings()
check("D7 lan hong thu 2 -> ten khac (settings.hong-1.json), khong de ban truoc",
      os.path.exists(os.path.join(_DATA, "settings.hong-1.json")) and open(_bak, encoding="utf-8").read() == _broken)
config.consume_corrupt_notice()
_rep_calls = []
_real_replace = os.replace


def _replace_fail(a, b):
    _rep_calls.append(a)
    if a.endswith(".tmp"):
        raise OSError("WinError 32 (giả lập)")
    return _real_replace(a, b)


_before = open(config.SETTINGS_PATH, encoding="utf-8").read() if os.path.exists(config.SETTINGS_PATH) else None
config.save_settings({"ui_lang": "vi"})
_before = open(config.SETTINGS_PATH, encoding="utf-8").read()
with patch.object(os, "replace", _replace_fail), patch("time.sleep", lambda s: None):
    ok = config.save_settings({"ui_lang": "en"})
check("D8 luu loi giua chung (file khoa) -> tra False, file cu nguyen, khong de file .tmp",
      ok is False and open(config.SETTINGS_PATH, encoding="utf-8").read() == _before
      and not os.path.exists(config.SETTINGS_PATH + ".tmp"))
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as f:
    json.dump({"ui_lang": "vi", "translate_provider": "google", "src_lang": "en", "dst_lang": "vi", "translate_delay": 0,
               "google_batch": False, "medical_glossary": False, "specialty": "general", "libretranslate_url": "",
               "offline_fallback_policy": "ask", "translate_mode": "online_ask_offline"}, f)
check("D9 m-14: app/quality.py.orig da bo", not os.path.exists(os.path.join(ROOT, "app", "quality.py.orig")))
_m15 = []
for _rel in ("README.md", "scripts/ui_audit.py", "scripts/ci_e2e_real.py"):
    if re.search(r"(?i)mymemory|deepl", open(os.path.join(ROOT, _rel), encoding="utf-8").read()):
        _m15.append(_rel)
check("D10 m-15: README/ui_audit/ci_e2e_real khong con nhac MyMemory/DeepL", not _m15, str(_m15))
from app import i18n  # noqa: E402

check("D11 m-15: nhan dich vu offline = 'Dịch offline' (khong 'Argos'), khoa noi bo giu 'argos'",
      "argos" in config.PROVIDER_NAMES and config.PROVIDER_NAMES["argos"].startswith("Dịch offline")
      and "argos" not in config.PROVIDER_NAMES["argos"].lower()
      and all("argos" not in i18n.get(lg, "prov_argos").lower() for lg in ("vi", "en", "fr"))
      and i18n.get("en", "prov_argos").startswith("Offline") and i18n.get("fr", "prov_argos").startswith("Traduction hors ligne"),
      config.PROVIDER_NAMES["argos"])
# B2: ten thu muc test tren may that ghep tu 2 manh -> file nay khong tu chua
# duong dan rieng cua moi truong nao (chi kiem vang mat trong test_final_r2).
_PC_TEST_DIR = "SachDich" + "Test"
check("D12 m-16: test_final_r2 khong con duong dan rieng cua may nguoi dung",
      _PC_TEST_DIR not in open(os.path.join(ROOT, "tests", "test_final_r2.py"), encoding="utf-8").read())
check("D13 i18n settings_corrupt_notice co du vi/en/fr, cung tham so {f}",
      all("{f}" in i18n.STRINGS[lg]["settings_corrupt_notice"] for lg in ("vi", "en", "fr")))

# ====================================================================== E (GUI)
print("== E. GUI that: N3 tu nang cap dau-cuoi (khong goi _on_online_back bang tay) ==")
import tkinter as tk  # noqa: E402

try:
    _p = tk.Tk()
    _p.destroy()
    _has_gui = True
except tk.TclError as _e:
    _has_gui = False
    check("co man hinh (chay bang xvfb-run)", False, str(_e))

PARAS = [
    ["The heart pumps blood through the body.", "Healthy arteries carry oxygen to every organ."],
    ["Doctors measure blood pressure at each visit.", "Regular exercise keeps the heart strong."],
    ["Patients should sleep well every night.", "A balanced diet supports recovery after illness."],
]
N_BLOCKS = sum(len(p) for p in PARAS)


def make_pdf(path, tag=""):
    # tag khac nhau moi kich ban: bo nho dich (TM) khong tra ket qua kich ban truoc.
    doc = fitz.open()
    for page_paras in PARAS:
        page = doc.new_page(width=595, height=842)
        y = 90
        for p in page_paras:
            page.insert_textbox(fitz.Rect(72, y, 520, y + 60), p[:-1] + tag + ".", fontsize=12, fontname="helv")
            y += 120
    doc.save(path)
    doc.close()


def page_texts(path):
    d = fitz.open(path)
    out = "\n".join(p.get_text("text") for p in d)
    d.close()
    return out


class World:
    """Google gia lap: dung toi lan goi thu down_from, sau do 429 cho toi khi back."""

    def __init__(self, down_from=3):
        self.google_calls = 0
        self.argos_calls = 0
        self.down_from = down_from
        self.back = False
        self.on_argos = None
        self.lock = threading.Lock()

    def google(self, text, src, dst):
        with self.lock:
            self.google_calls += 1
            n = self.google_calls
        if n >= self.down_from and not self.back:
            raise T.RateLimitedError("Google giới hạn tốc độ (HTTP 429)")
        return "Bản dịch: " + text

    def argos(self, text, src, dst, terms=None):
        with self.lock:
            self.argos_calls += 1
        if self.on_argos:
            self.on_argos(self.argos_calls)
        return "[OFF] " + text


W = {"w": World()}


def _g(*a, **k):
    return W["w"].google(*a, **k)


def _a(*a, **k):
    return W["w"].argos(*a, **k)


def pump(app, cond, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            app.update()
        except tk.TclError:
            return cond()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def clear_cooldown():
    for fn in ("provider_cooldown.json",):
        p = os.path.join(config.BASE_DIR, fn)
        if os.path.exists(p):
            os.remove(p)


class _ReadyStore:
    def list_pairs(self):
        return []

    def ensure_model_for(self, src, dst):
        return {"ready": True, "missing": []}


if _has_gui:
    from app import gui as _gui  # noqa: E402

    _gui.App._MS_OVERRIDE = _ReadyStore()
    _infos = []
    _P = [
        patch.object(T, "_google_translate", side_effect=_g),
        patch.object(T, "_argos_translate", side_effect=_a),
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)),
        patch.object(T.Translator, "_use_browser", lambda self: False),
        patch.object(_gui.messagebox, "showinfo", lambda *a, **k: _infos.append(a)),
    ]
    for _pp in _P:
        _pp.start()
    WE = tempfile.mkdtemp(prefix="g3a_e ")
    store_g = OP.PendingUpgrades()

    def _status(c):
        try:
            return c.status_var.get()
        except tk.TclError:
            return ""

    def _layout_and_choose_offline(c, out, tag):
        """Xuat PDF giu bo cuc; Google sap -> the N3 hien -> bam 'Dịch offline ngay'."""
        src = os.path.join(WE, f"Sách tim mạch{tag}.pdf")
        make_pdf(src, tag)
        c._run_layout_export([(src, out)])
        shown = pump(c, lambda: c._offline_card.winfo_ismapped(), 60)
        if shown:
            c.btn_offline_now.invoke()
        ok = pump(c, lambda: getattr(c, "_layout_thread", None) is None, 120)
        return shown, ok

    # ---------------------------------------------------------------- E1
    print("-- E1: chon offline -> Google co lai SAU dot -> tu nang cap khi het dot")
    clear_cooldown()
    W["w"] = World(down_from=3)
    c = _gui.App()
    c.update()
    c.settings["offline_fallback_policy"] = "ask"
    c.translator.settings["offline_fallback_policy"] = "ask"
    OUT1 = os.path.join(WE, "Sách tim mạch_vi.pdf")
    # Google co lai ngay khi doan offline cuoi cung dich xong (truoc khi dot xong).
    W["w"].on_argos = lambda n: setattr(W["w"], "back", True) if n >= N_BLOCKS - 2 else None

    _orig_upg = c.translator.upgrade_offline_blocks
    _upg_calls = []

    def _spy_upgrade(*a, **k):
        _upg_calls.append(time.time())
        return _orig_upg(*a, **k)

    c.translator.upgrade_offline_blocks = _spy_upgrade
    _spy_back = []
    _orig_back = c._on_online_back
    c._on_online_back = lambda: (_spy_back.append(1), _orig_back())
    shown, ok = _layout_and_choose_offline(c, OUT1, "")
    check("E1a the N3 hien khi Google sap, bam 'Dịch offline ngay'", shown)
    check("E1b xuat xong voi doan offline (danh dau + ghi viec cho nang cap)",
          ok and "[OFF]" in page_texts(OUT1) and len(store_g.list()) == 1, f"argos={W['w'].argos_calls}")
    # Google bi 429 luc sap -> cooldown (>= 600 s, ghi dia): het dot app KHONG
    # goi Google ngay ma hen dung luc het chan.
    pump(c, lambda: getattr(c, "_pending_upgrade_due", 0) > time.time() + 300, 10)
    _due = getattr(c, "_pending_upgrade_due", 0) - time.time()
    check("E1c0 het dot: Google con cooldown -> hen nang cap luc het chan (~10 phut), 0 request vo ich",
          _due > 300 and not _upg_calls, f"due={_due:.0f}s upg={len(_upg_calls)}")
    # Thay cho 10 phut that: het chan (xoa cooldown) + hen gio toi han ngay.
    c.translator.cooldown.clear("google")
    c._schedule_pending_upgrade(0)
    got = pump(c, lambda: not store_g.list() and "Đã nâng cấp" in _status(c), 90)
    txt1 = page_texts(OUT1)
    check("E1c KHONG ai goi _on_online_back -> het dot app TU nang cap (upgrade_offline_blocks 1 lan)",
          got and not _spy_back and len(_upg_calls) == 1, f"back={len(_spy_back)} upg={len(_upg_calls)} st={_status(c)!r}")
    check("E1d file da nang cap: 0 doan offline, moi doan ban Google",
          "[OFF]" not in txt1 and txt1.count("Bản dịch") >= N_BLOCKS, repr(txt1[:120]))
    check("E1e bao user 1 lan 'Đã nâng cấp N đoạn...'",
          c.log_text.get("1.0", "end").count("Đã nâng cấp") == 1, _status(c))
    check("E1f khong file tam sot trong thu muc user",
          not [f for f in os.listdir(WE) if "nang-cap-online" in f or f.endswith(".tmp")], str(os.listdir(WE)))
    c.destroy()

    # ---------------------------------------------------------------- E2
    print("-- E2: Google co lai GIUA dot dang dich offline -> 'resumed' -> nang cap SAU dot")
    clear_cooldown()
    W["w"] = World(down_from=3)
    c = _gui.App()
    c.update()
    OUT2 = os.path.join(WE, "Sách tim mạch_vi_2.pdf")
    pol_g = c.translator.online_policy
    _off = [0.0]
    pol_g.now = lambda: time.time() + _off[0]

    def _on_argos2(n):
        # sau doan offline dau tien: Google co lai + dong ho chinh sach qua lich thu
        # (thay cho ~10 phut that); cooldown Google (dia) van con -> chi lan thu
        # dinh ky moi goi duoc Google.
        if n == 1:
            W["w"].back = True
            _off[0] = 4000.0

    W["w"].on_argos = _on_argos2
    _back2 = []
    _orig_back2 = c._on_online_back
    c._on_online_back = lambda: (_back2.append(c._gui_busy()), _orig_back2())
    # UIC: anh chup viec cho NGAY LUC ghi (record) - su kien 'resumed' co the toi GUI
    # SAU khi luong dich vua xong (xem E2a) -> GUI ranh -> nang cap chay NGAY, viec cho
    # bi xoa truoc khi test kip doc store_g.list() (chap chon theo toc do may).
    _rec_snap = []
    _orig_rec = OP.PendingUpgrades.record

    def _spy_rec(self, src_path, dst_path, *a, **k):
        r = _orig_rec(self, src_path, dst_path, *a, **k)
        _rec_snap.extend(j for j in self.list() if os.path.abspath(j["dst"]) == os.path.abspath(dst_path))
        return r

    with patch.object(OP.PendingUpgrades, "record", _spy_rec):
        shown, ok = _layout_and_choose_offline(c, OUT2, " today")
    rep_off = [j for j in _rec_snap if os.path.abspath(j["dst"]) == os.path.abspath(OUT2)][-1:]
    check("E2a dang dich offline, lan thu dinh ky thay Google co lai -> 'resumed' khi dot DANG chay",
          # lan thu dinh ky chay TRONG dot (offline_probes>=1 chi tang trong gate cua dot);
          # su kien GUI co the toi sau khi luong dich vua xong khi may tai nang -> khong doi _back2[0] is True
          shown and ok and _back2 and pol_g.offline_probes >= 1,
          f"back={_back2} probes={pol_g.offline_probes}")
    check("E2b phan con lai cua dot dich bang Google (chi 1 doan offline)",
          W["w"].argos_calls == 1 and len(rep_off) == 1 and rep_off[0]["offline_blocks"] == 1,
          f"argos={W['w'].argos_calls} pend={[j.get('offline_blocks') for j in rep_off]}")
    got = pump(c, lambda: not store_g.list(), 90)
    txt2 = page_texts(OUT2)
    check("E2c nang cap tu chay SAU khi dot xong -> file 0 doan offline",
          got and "[OFF]" not in txt2 and txt2.count("Bản dịch") >= N_BLOCKS, repr(txt2[:100]))
    c.destroy()

    # ---------------------------------------------------------------- E3
    print("-- E3: tat app khi con viec cho nang cap -> mo lai app")
    clear_cooldown()
    W["w"] = World(down_from=3)
    c = _gui.App()
    c.update()
    OUT3 = os.path.join(WE, "Sách tim mạch_vi_3.pdf")
    shown, ok = _layout_and_choose_offline(c, OUT3, " again")
    _n_off3 = sum(int(j.get("offline_blocks") or 0) for j in store_g.list())
    check("E3a dot xong con viec cho nang cap (Google van sap)", ok and len(store_g.list()) == 1, f"off={_n_off3}")
    pump(c, lambda: False, 3.0)  # hen het dot chay: Google bi chan -> khong goi
    c.destroy()  # "tat app"
    g_before = W["w"].google_calls
    W["w"].back = True
    c = _gui.App()  # mo lai app: Google con cooldown 429 (ghi dia)
    pump(c, lambda: False, 7.0)
    check("E3b mo app: Google con bi chan -> 0 request, khong dong vao file, hen lai",
          W["w"].google_calls == g_before and len(store_g.list()) == 1
          and getattr(c, "_pending_upgrade_after_id", None) is not None and "[OFF]" in page_texts(OUT3),
          f"calls={W['w'].google_calls - g_before}")
    c.destroy()
    clear_cooldown()  # "het chan" (thay cho 10 phut that)
    c = _gui.App()
    got = pump(c, lambda: not store_g.list() and "Đã nâng cấp" in _status(c), 60)
    txt3 = page_texts(OUT3)
    check("E3c mo app sau khi het chan -> TU nang cap (khong bam gi), bao 1 lan",
          got and "[OFF]" not in txt3 and c.log_text.get("1.0", "end").count("Đã nâng cấp") == 1, _status(c))
    check("E3d 1 lan thu nhe + chi doan offline gui Google",
          W["w"].google_calls - g_before == 1 + _n_off3, f"{W['w'].google_calls - g_before} vs 1+{_n_off3}")

    # ---------------------------------------------------------------- E4
    print("-- E4: hop Chi tiet loi / bao cao khong ma ky thuat")
    c.pages = [{"page_no": 1, "file": "a.pdf", "orig": "x", "trans": "y", "warnings": [
        "Trang 1 (scan): đoạn p0001-s002 (2 dòng) dịch không đạt (E-TR-04) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
        "Trang 1: lỗi dịch đoạn p0001-b004: Tất cả nhà cung cấp miễn phí đều lỗi: Dịch offline (đã thử unknown) [E-UNK-99]: x",
    ]}]
    for _lg in ("vi", "en", "fr"):
        c._lang = _lg
        _seen = {}
        with patch.object(c, "show_error_details", lambda e: _seen.update(e)):
            c._show_page_error_details(0)
        _t = (_seen.get("summary") or "") + "\n" + (_seen.get("details") or "")
        check(f"E4 {_lg}: Chi tiet loi khong ma loi / ma doan" + (", khong tieng Viet" if _lg != "vi" else ""),
              _t.strip() and not TECH.search(_t) and (_lg == "vi" or not VI_ONLY.search(_t)), _t[:160])
    _rt = c._user_report_text("Cảnh báo (2):\n  - Trang 1: p0001-b001: dịch offline — nên dịch lại online\n  - [E-OUT-04] trang 3: x")
    check("E5 bao cao xuat PDF (nhat ky): bo ma doan / ma loi", not TECH.search(_rt), _rt)
    c._lang = "vi"
    c.destroy()
    for _pp in _P:
        _pp.stop()

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
