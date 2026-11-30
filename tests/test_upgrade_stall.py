"""OCRV (coordinator 2026-11-26 13:32) - tu nang cap offline -> Google KHONG lap mai.

Chay:  python tests/test_upgrade_stall.py      (khong can mang, khong GUI)

  S. Google van tra ban bi loai (loi_dich con nguyen) -> sau MAX_STALLS=3 luot LIEN
     TIEP khong giam doan cho: ngung tu thu file do (khong dich lai ca file / OCR
     lai nua), bao nguoi dung DUNG 1 cau (vi/en/fr: file nao, con bao nhieu doan,
     chat luong, app da lam gi, bam Dich lai de thu tay). Co tien trien -> dem lai
     tu 0. Loi exception cung tinh la khong tien trien. File dang mo
     (publish_failed) KHONG tinh. Xuat lai file (record) -> thu lai tu dau.
  G. Duong du phong trong gui (_pending_offline_layout) dung pending_blocks va
     cung ngung sau 3 luot (kiem nguon).
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(HERE, ".."))

import tempfile  # noqa: E402

from app import online_policy as OP  # noqa: E402
from app.warn_i18n import TEMPLATES, for_user  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else str(extra)[:300]}")


W = tempfile.mkdtemp(prefix="stall ")


class _Pol:
    session_choice = None


def _mk_tr():
    tr = type("Tr", (), {})()
    tr.online_policy = _Pol()
    tr._upgrading_offline = False
    tr.provider_notices = {}
    tr.probe_online = lambda: True
    tr.gave_up = []
    tr.upgraded = []
    tr.on_offline_upgraded = lambda n, msg: tr.upgraded.append(n)
    tr.on_offline_upgrade_gave_up = lambda notice: tr.gave_up.append(notice)
    return tr


def _files(name):
    s, d = os.path.join(W, f"{name}.pdf"), os.path.join(W, f"{name}_vi.pdf")
    open(s, "wb").write(b"%PDF-SRC")
    open(d, "wb").write(b"%PDF-OFFLINE")
    return s, d


calls = []


def tf_still_rejected(src, tmp, translator, opts, tess):
    """Google dung duoc nhung van cho ban bi cong chat luong loai: loi_dich giu nguyen."""
    calls.append(os.path.basename(src))
    open(tmp, "wb").write(b"%PDF-SAME")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 5, "failure_reasons": {"loi_dich": 2}}


store = OP.PendingUpgrades(os.path.join(W, "pending.json"))
s1, d1 = _files("zh")
store.record(s1, d1, {"dst_lang": "vi"}, {"offline_blocks": 0, "translated_blocks": 5,
                                         "failure_reasons": {"loi_dich": 2}})
check("S0 MAX_STALLS = 3", OP.MAX_STALLS == 3)
check("S0 viec co pending_blocks = 2 (doan giu goc vi dich loi)", OP.pending_blocks(store.list()[0]) == 2,
      store.list())
tr = _mk_tr()
for i in (1, 2):
    OP.upgrade_all(tr, store=store, translate_fn=tf_still_rejected)
    j = store.list()[0]
    check(f"S{i} luot {i} khong tien trien -> stalls={i}, chua ngung, chua bao", j.get("stalls") == i
          and not j.get("gave_up") and not tr.gave_up, j)
OP.upgrade_all(tr, store=store, translate_fn=tf_still_rejected)
j = store.list()[0]
check("S3 luot 3 -> gave_up, bao DUNG 1 cau", j.get("gave_up") is True and len(tr.gave_up) == 1, (j, tr.gave_up))
check("S3 ... file cu giu nguyen, khong rac file tam",
      open(d1, "rb").read() == b"%PDF-OFFLINE" and not [f for f in os.listdir(W) if "nang-cap" in f])
n_calls = len(calls)
for _ in range(3):
    OP.upgrade_all(tr, store=store, translate_fn=tf_still_rejected)
check("S4 sau khi ngung: 3 luot nua KHONG dich lai file (khong OCR lai)", len(calls) == n_calls == 3, calls)
check("S4 ... va KHONG bao lai (van dung 1 cau)", len(tr.gave_up) == 1, tr.gave_up)
check("S4 ... viec van trong danh sach (khong mat thong tin), provider_notices co cau",
      len(store.list()) == 1 and tr.provider_notices.get("offline_upgrade_gave_up") == tr.gave_up[0])

msg = tr.gave_up[0]
check("S5 cau vi: ten file, so doan, so lan, chat luong, app da lam gi, cach thu tay",
      all(x in msg for x in ("zh_vi.pdf", "còn 2 đoạn", "3 lần", "chất lượng thấp hơn", "đã ngừng tự thử",
                             "Dịch lại")), msg)
for lg, need in (("en", ("zh_vi.pdf", "2 passage", "3 automatic attempts", "quality is lower", "stopped retrying",
                         "translate the file again")),
                 ("fr", ("zh_vi.pdf", "2 passage", "3 essais", "qualité est donc moindre", "cessé de réessayer",
                         "retraduire"))):
    t = for_user(msg, lg)
    check(f"S6 cau {lg} dich dung mau, khong con tieng Viet", all(x in t for x in need)
          and not re.search(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", t), t)
tp = TEMPLATES["offline_upgrade_gave_up"]
check("S7 mau co du vi/en/fr, cung tham so", all(set(re.findall(r"\{(\w+)\}", tp[k])) == {"f", "n", "k"}
                                                for k in ("vi", "en", "fr")))

# Xuat lai file (user bam Dich) -> record -> dem lai tu 0, lai tu thu
store.record(s1, d1, {"dst_lang": "vi"}, {"offline_blocks": 0, "translated_blocks": 5,
                                         "failure_reasons": {"loi_dich": 2}})
j = store.list()[0]
check("S8 xuat lai file -> stalls/gave_up xoa, tu thu lai", not j.get("gave_up") and not j.get("stalls"), j)
OP.upgrade_all(tr, store=store, translate_fn=tf_still_rejected)
check("S8 ... luot ke tiep co dich lai", len(calls) == 4, calls)

# Tien trien -> dem lai tu 0
s2, d2 = _files("prog")
store2 = OP.PendingUpgrades(os.path.join(W, "pending2.json"))
store2.record(s2, d2, {}, {"offline_blocks": 3, "translated_blocks": 5})
seq = iter([3, 2, 2, 2, 2])


def tf_seq(src, tmp, translator, opts, tess):
    open(tmp, "wb").write(b"%PDF-X")
    return {"status": "ok", "offline_blocks": next(seq), "translated_blocks": 5}


tr2 = _mk_tr()
OP.upgrade_all(tr2, store=store2, translate_fn=tf_seq)  # 3 -> 3: stall 1
OP.upgrade_all(tr2, store=store2, translate_fn=tf_seq)  # 3 -> 2: tien trien -> record (dem 0)
j = store2.list()[0]
check("S9 co tien trien -> dem lai tu 0", not j.get("stalls") and j.get("pending_blocks") == 2, j)
for _ in range(2):
    OP.upgrade_all(tr2, store=store2, translate_fn=tf_seq)
check("S9 ... 2 luot khong tien trien sau do -> chua ngung", not store2.list()[0].get("gave_up")
      and not tr2.gave_up, store2.list()[0])
OP.upgrade_all(tr2, store=store2, translate_fn=tf_seq)
check("S9 ... luot thu 3 -> ngung + 1 cau", store2.list()[0].get("gave_up") and len(tr2.gave_up) == 1)

# Loi exception cung tinh; file dang mo (publish_failed) KHONG tinh
s3, d3 = _files("err")
store3 = OP.PendingUpgrades(os.path.join(W, "pending3.json"))
store3.record(s3, d3, {}, {"offline_blocks": 1, "translated_blocks": 2})


def tf_raise(src, tmp, translator, opts, tess):
    raise MemoryError("het RAM (gia lap)")


tr3 = _mk_tr()
for _ in range(3):
    OP.upgrade_all(tr3, store=store3, translate_fn=tf_raise)
check("S10 3 lan loi lien tiep -> ngung + 1 cau (errors=3)", store3.list()[0].get("gave_up")
      and store3.list()[0].get("errors") == 3 and len(tr3.gave_up) == 1, store3.list()[0])

s4, d4 = _files("locked")
store4 = OP.PendingUpgrades(os.path.join(W, "pending4.json"))
store4.record(s4, d4, {}, {"offline_blocks": 1, "translated_blocks": 2})


def tf_ok(src, tmp, translator, opts, tess):
    open(tmp, "wb").write(b"%PDF-UP")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 2}


from app import pdf_translate as PT  # noqa: E402

_sp = PT.safe_publish
PT.safe_publish = lambda *a, **k: ("error", "WinError 32 (gia lap)")
tr4 = _mk_tr()
try:
    for _ in range(4):
        OP.upgrade_all(tr4, store=store4, translate_fn=tf_ok)
finally:
    PT.safe_publish = _sp
j = store4.list()[0]
check("S11 file dang mo (publish_failed) x4 -> KHONG tinh la khong tien trien, khong ngung",
      not j.get("gave_up") and not j.get("stalls") and not tr4.gave_up, j)

# Probe that bai (Google chua dung duoc) -> khong tinh
s5, d5 = _files("offline")
store5 = OP.PendingUpgrades(os.path.join(W, "pending5.json"))
store5.record(s5, d5, {}, {"offline_blocks": 1, "translated_blocks": 2})
tr5 = _mk_tr()
tr5.probe_online = lambda: False
for _ in range(5):
    OP.upgrade_all(tr5, store=store5, translate_fn=tf_still_rejected)
check("S12 Google chua dung duoc (probe that bai) x5 -> khong tinh, khong ngung",
      not store5.list()[0].get("stalls") and not tr5.gave_up, store5.list()[0])

# G. GUI
G = open(os.path.join(HERE, "..", "app", "gui.py"), encoding="utf-8").read()
check("G1 duong du phong _pending_offline_layout dung pending_blocks (khong chi offline_blocks)",
      "_pend = pending_blocks(rep)" in G and 'if rep.get("offline_blocks") and rep.get("status") != "skipped"' not in G)
check("G2 duong du phong cung ngung sau MAX_STALLS + bao offline_upgrade_gave_up",
      "_cnt >= MAX_STALLS" in G and '"offline_upgrade_gave_up", f=os.path.basename(dst)' in G)
check("G3 GUI noi on_offline_upgrade_gave_up -> hien 1 cau (status + nhat ky)",
      "_tr.on_offline_upgrade_gave_up = lambda" in G)

print(f"\nPASSED {len(passed)}/{len(passed) + len(failed)}")
sys.exit(1 if failed else 0)
