"""B2 (fix45 final, 2026-11-26) - tu nang cap offline -> Google (N3) ben vung.

Chay:  python tests/test_b2_upgrade_robust.py      (khong can mang, khong GUI)

  U. upgrade_all: 1 viec loi (exception) KHONG dung cac viec con lai trong luot;
     viec loi duoc ghi lai (last_error / errors) + giu de thu lai luot sau; file
     tam cua viec loi duoc don; file cu giu nguyen; file user da xoa khong tao
     lai; user bam Dung (OnlineWaitStopped) -> dung luot, giu moi viec.
  K. Doan bi CONG CHAT LUONG chan (E-TR-04, giu goc - vd zh->vi offline sai
     thuat ngu) cung phai vao danh sach dich lai bang Google: truoc B2 chi doan
     DA dich offline moi duoc ghi (offline_blocks) -> doan giu goc khong bao gio
     duoc tu dich lai du bao cao noi "sẽ dịch lại khi có dịch vụ trực tuyến".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

import fitz  # noqa: E402

from app import config  # noqa: E402
from app import offline_mt as OM  # noqa: E402
from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {extra}")


# ====================================================================== U
print("== U. upgrade_all: loi tung viec khong dung ca luot ==")
W = tempfile.mkdtemp(prefix="b2 u ")


class _Pol:
    session_choice = None


def _mk_tr():
    tr = type("Tr", (), {})()
    tr.online_policy = _Pol()
    tr._upgrading_offline = False
    tr.provider_notices = {}
    tr.probe_online = lambda: True
    tr.upgraded = []
    tr.on_offline_upgraded = lambda n, msg: tr.upgraded.append(n)
    return tr


def _job_files(i):
    s = os.path.join(W, f"book{i}.pdf")
    d = os.path.join(W, f"book{i}_vi.pdf")
    with open(s, "wb") as f:
        f.write(b"%PDF-SRC")
    with open(d, "wb") as f:
        f.write(b"%PDF-OFFLINE")
    return s, d


def _tmp_left():
    return [f for f in os.listdir(W) if "nang-cap-online" in f]


store = OP.PendingUpgrades(os.path.join(W, "pending.json"))
files = [_job_files(i) for i in (1, 2, 3)]
for s, d in files:
    store.record(s, d, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 5})
calls = []


def tf_middle_raises(src, tmp, translator, opts, tess):
    calls.append(os.path.basename(src))
    with open(tmp, "wb") as f:  # file tam da ghi do dang roi moi loi
        f.write(b"%PDF-PART")
    if src.endswith("book2.pdf"):
        raise RuntimeError("PDF hong giua chung (gia lap)")
    with open(tmp, "wb") as f:
        f.write(b"%PDF-UPGRADED")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 7}


tr = _mk_tr()
try:
    n = OP.upgrade_all(tr, store=store, translate_fn=tf_middle_raises)
    raised = None
except Exception as e:  # noqa: BLE001
    n, raised = None, e
check("U1 viec 2 raise -> upgrade_all KHONG raise", raised is None, repr(raised))
check("U2 ... ca 3 viec deu duoc thu (viec 3 van chay sau viec 2 loi)",
      calls == ["book1.pdf", "book2.pdf", "book3.pdf"], str(calls))
check("U3 ... viec 1 va 3 nang cap xong (n = 4), file that da thay",
      n == 4 and open(files[0][1], "rb").read() == b"%PDF-UPGRADED"
      and open(files[2][1], "rb").read() == b"%PDF-UPGRADED", str(n))
check("U4 ... file cua viec loi GIU NGUYEN, file tam da don", open(files[1][1], "rb").read() == b"%PDF-OFFLINE"
      and not _tmp_left(), str(_tmp_left()))
left = store.list()
check("U5 ... viec loi VAN trong danh sach (thu lai luot sau), 2 viec xong da bo",
      len(left) == 1 and left[0]["dst"] == os.path.abspath(files[1][1]), str([j["dst"] for j in left]))
check("U6 ... loi duoc GHI LAI vao viec (errors=1, last_error co noi dung, khong duong dan)",
      left and left[0].get("errors") == 1 and "PDF hong" in (left[0].get("last_error") or "")
      and W not in (left[0].get("last_error") or ""), str(left[0] if left else None))
check("U7 ... van bao nguoi dung so doan da nang cap (on_offline_upgraded 4)", tr.upgraded == [4], str(tr.upgraded))

# luot sau: viec 2 het loi -> nang cap
calls.clear()


def tf_ok(src, tmp, translator, opts, tess):
    with open(tmp, "wb") as f:
        f.write(b"%PDF-UPGRADED")
    return {"status": "ok", "offline_blocks": 0, "translated_blocks": 7}


n = OP.upgrade_all(tr, store=store, translate_fn=tf_ok)
check("U8 luot sau viec 2 dich duoc -> nang cap, danh sach rong",
      n == 2 and open(files[1][1], "rb").read() == b"%PDF-UPGRADED" and not store.list(), str(n))

# loi 2 lan lien tiep -> errors dem tang, viec van giu
s4, d4 = _job_files(4)
store.record(s4, d4, {"dst_lang": "vi"}, {"offline_blocks": 1, "translated_blocks": 3})


def tf_raise(src, tmp, translator, opts, tess):
    raise MemoryError("het RAM (gia lap)")


OP.upgrade_all(tr, store=store, translate_fn=tf_raise)
OP.upgrade_all(tr, store=store, translate_fn=tf_raise)
j4 = store.list()
check("U9 loi 2 luot -> errors=2, viec van giu, file khong doi",
      len(j4) == 1 and j4[0].get("errors") == 2 and open(d4, "rb").read() == b"%PDF-OFFLINE", str(j4))
check("U10 ... translator._upgrading_offline tra ve False sau loi", tr._upgrading_offline is False)
store.remove(j4[0]["key"])

# user bam Dung giua luot -> dung luot, giu moi viec, khong file tam
files5 = [_job_files(i) for i in (5, 6)]
for s, d in files5:
    store.record(s, d, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 5})
calls.clear()


def tf_stop(src, tmp, translator, opts, tess):
    calls.append(os.path.basename(src))
    with open(tmp, "wb") as f:
        f.write(b"%PDF-PART")
    raise OP.OnlineWaitStopped("Đã dừng", blocked=["google"])


n = OP.upgrade_all(tr, store=store, translate_fn=tf_stop)
check("U11 user bam Dung -> dung luot (chi 1 viec duoc thu), 0 doan, khong file tam",
      n == 0 and len(calls) == 1 and not _tmp_left(), f"{calls} {_tmp_left()}")
check("U12 ... ca 2 viec van giu de lan sau, khong tinh la loi", len(store.list()) == 2
      and all(not j.get("errors") for j in store.list()))
for j in store.list():
    store.remove(j["key"])

# viec loi + viec user da xoa file trong cung luot
s7, d7 = _job_files(7)
s8, d8 = _job_files(8)
store.record(s7, d7, {"dst_lang": "vi"}, {"offline_blocks": 1, "translated_blocks": 3})
store.record(s8, d8, {"dst_lang": "vi"}, {"offline_blocks": 1, "translated_blocks": 3})
os.remove(d8)
OP.upgrade_all(tr, store=store, translate_fn=tf_raise)
check("U13 viec loi + viec file da xoa: file da xoa KHONG tao lai, bo viec; viec loi giu",
      not os.path.exists(d8) and [os.path.basename(j["dst"]) for j in store.list()] == ["book7_vi.pdf"])
for j in store.list():
    store.remove(j["key"])

# ====================================================================== K
print("== K. doan bi cong chat luong chan (giu goc) -> vao danh sach dich lai Google ==")
_pb = getattr(OP, "pending_blocks", None)
check("K0a online_policy.pending_blocks ton tai", _pb is not None)
_pb = _pb or (lambda r: int((r or {}).get("offline_blocks") or 0))
check("K0 pending_blocks: offline 2 + loi_dich 3 = 5; khong co gi = 0; ban ghi cu chi co offline_blocks",
      _pb({"offline_blocks": 2, "failure_reasons": {"loi_dich": 3}}) == 5
      and _pb({"offline_blocks": 0, "failure_reasons": {}}) == 0
      and _pb({"offline_blocks": 4}) == 4 and _pb(None) == 0)
WK = tempfile.mkdtemp(prefix="b2 k ")
src = os.path.join(WK, "sach.pdf")
dst = os.path.join(WK, "sach_vi.pdf")
doc = fitz.open()
pg = doc.new_page()
pg.insert_text((72, 100), "The heart pumps blood through the body.", fontsize=12)
pg.insert_text((72, 160), "Serum immunoglobulin levels should be measured.", fontsize=12)
doc.save(src)
doc.close()
_GOOD = {
    "The heart pumps blood through the body.": "Tim bơm máu đi khắp cơ thể.",
    "Serum immunoglobulin levels should be measured.": "Cần đo nồng độ immunoglobulin huyết thanh.",
}
google_ok = [False]
google_calls = []


def fake_offline_rejected(text, s, t, terms=None):
    raise OM.OfflineQualityError("Bản dịch offline không đạt kiểm tra chất lượng", ["sai/mất thuật ngữ"])


def fake_google(text, s, t):
    google_calls.append(text)
    if not google_ok[0]:
        raise ConnectionError("mat mang (gia lap)")
    return "\n".join(_GOOD.get(x.strip(), "Đoạn đã dịch.") for x in text.split("\n"))


st = dict(config.load_settings())
st.update(offline_fallback_policy="offline", src_lang="en", dst_lang="vi", translate_delay=0, google_batch=False)
# ONL (user 2026-11-26 14:12): "user chon offline" chi co nghia o che do (2) - dat TUONG MINH
# (mac dinh moi "Chỉ dịch online" khong bao gio goi bo dich offline).
config.apply_translate_mode(st, "online_ask_offline")
with patch.object(T, "_argos_translate", fake_offline_rejected), \
        patch.object(T.Translator, "_argos_available", staticmethod(lambda: True)), \
        patch.object(T, "_google_translate", fake_google), \
        patch.object(T.Translator, "_use_browser", lambda self: False):
    trK = T.Translator(st, tm=T.TranslationMemory(os.path.join(WK, "tm.db")))
    rep = PT.translate_pdf_layout(src, dst, trK, {"src_lang": "en", "dst_lang": "vi", "overwrite": True})
    fr = dict(rep.get("failure_reasons") or {})
    check("K1 Google sap + user chon offline + cong chat luong chan -> 0 doan dich, 2 giu goc (dem trung thuc)",
          rep["translated_blocks"] == 0 and fr.get("loi_dich") == 2 and rep["offline_blocks"] == 0,
          f"tr={rep['translated_blocks']} fr={fr} off={rep['offline_blocks']}")
    check("K2 ... bao cao noi ro doan CHUA dich (khong im lang)",
          any("lỗi dịch" in w or "CHƯA" in w for w in rep["warnings"]), str(rep["warnings"][:3]))
    pend = trK.pending_offline_upgrades()
    check("K3 ... file VAO danh sach tu dich lai bang Google (pending_blocks 2)",
          len(pend) == 1 and pend[0]["dst"] == os.path.abspath(dst) and _pb(pend[0]) == 2,
          json.dumps(pend, ensure_ascii=False, default=str)[:300])
    before_bytes = open(dst, "rb").read()
    # Google con loi -> luot nang cap khong dong vao file
    n = OP.upgrade_all(trK)
    check("K4 Google van loi -> 0 doan nang cap, file giu nguyen, viec van cho",
          n == 0 and open(dst, "rb").read() == before_bytes and len(trK.pending_offline_upgrades()) == 1)
    # Google co lai -> tu dich lai 2 doan giu goc
    google_ok[0] = True
    google_calls.clear()
    n = OP.upgrade_all(trK)
    txt = "".join(p.get_text() for p in fitz.open(dst))
    check("K5 Google co lai -> 2 doan giu goc duoc dich lai, file da thay, danh sach rong",
          n == 2 and "Tim bơm máu" in txt and "huyết thanh" in txt and not trK.pending_offline_upgrades(),
          f"n={n} pend={len(trK.pending_offline_upgrades())} txt={txt[:120]!r}")
    check("K6 ... khong con file tam trong thu muc user",
          not [f for f in os.listdir(WK) if "nang-cap-online" in f or f.startswith(".")], str(os.listdir(WK)))

print("== L. nhan engine offline cho user ==")
check("L1 'đã thử unknown, M2M100' -> 'Dịch offline (đã thử M2M100)'; chi 'unknown' -> 'Dịch offline'",
      T._offline_engine_text(tried=["unknown", "m2m100"]) == "Dịch offline (đã thử M2M100)"
      and T._offline_engine_text(tried=["unknown"]) == "Dịch offline"
      and T._offline_engine_text(used="vinai") == "Dịch offline (VinAI)",
      f"{T._offline_engine_text(tried=['unknown', 'm2m100'])!r}")

print()
print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
if failed:
    print("FAILED:", failed)
sys.exit(1 if failed else 0)
