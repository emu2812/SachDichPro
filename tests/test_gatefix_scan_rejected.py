"""GATEFIX (real PC gate G2 2026-11-30 22:24-22:26): 10 trang scan tieng Viet -> en, Google
DA tra loi nhung kiem tra so loai CA DOAN (E-NUM-01 "Dich ca doan scan loi - giu ca doan goc")
-> 48 khoi bi dem la "cho Google dich lai" (offline_upgrades.json pending_blocks 48) -> app tu
OCR + xuat lai CA FILE o nen (0 request Google, ket qua y het) toi 3 luot. Cung lop loi FIXT-5 3.9
nhung duong scan "ca doan / ca cum tieu de bi tu choi" lam mat dau online_rejected.
Goi HAM THAT PT._overlay_ocr_blocks / online_policy.pending_blocks; chi bo dich la gia.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401
import _no_browser  # noqa: E402,F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

import fitz  # noqa: E402
from PIL import Image  # noqa: E402

from app import online_policy as OP  # noqa: E402
from app import pdf_translate as PT  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(("[OK] " if cond else "[FAIL] ") + name, extra)


def _rejected(msg="Thiếu số trong bản dịch: 500 (E-NUM-01)"):
    e = RuntimeError(msg)
    e.online_rejected = True  # nhu translator.py: Google DA tra loi, kiem tra loai
    return e


class RejectTr:
    """Google tra loi nhung moi ban dich bi kiem tra loai (mat so)."""

    def __init__(self):
        self.calls = []

    def translate_paragraph(self, text, *a, **k):
        self.calls.append(text)
        raise _rejected()


class NetTr:
    """Loi mang that (chua co ban dich) -> VAN la viec cho Google dich lai."""

    def translate_paragraph(self, text, *a, **k):
        raise RuntimeError("Tất cả nhà cung cấp đều lỗi: network down")


PROSE = [
    "Bệnh nhân được điều trị bằng amoxicillin liều 500 mg mỗi ngày ba lần trong bảy",
    "ngày liên tục, sau đó theo dõi nhiệt độ và số lượng bạch cầu trong máu hằng ngày",
    "để đánh giá đáp ứng điều trị của cơ thể người bệnh với kháng sinh đã dùng.",
]
TITLE = ["MIỄN DỊCH", "HỌC LÂM SÀNG"]


def mk_blocks():
    bl = []
    # cum tieu de 2 dong (cung co chu, in hoa) - kieu bia/tieu de chuong
    bl.append({"text": TITLE[0], "bbox": [700, 100, 1500, 230], "conf": 92,
               "words": [{"text": w, "conf": 92} for w in TITLE[0].split()]})
    bl.append({"text": TITLE[1], "bbox": [600, 240, 1600, 370], "conf": 92,
               "words": [{"text": w, "conf": 92} for w in TITLE[1].split()]})
    y = 600
    for i, t in enumerate(PROSE):
        x1 = 2200 if i < len(PROSE) - 1 else 1700
        bl.append({"text": t, "bbox": [200, y, x1, y + 50], "conf": 92,
                   "words": [{"text": w, "conf": 92} for w in t.split()]})
        y += 62
    return bl


def run(tr):
    doc = fitz.open()
    page = doc.new_page(width=1240, height=1754)
    img = Image.new("RGB", (2480, 3508), (255, 255, 255))
    blocks = mk_blocks()
    rep = PT._new_report("x.pdf", 1)
    sdoc = fitz.open()
    PT._overlay_ocr_blocks(page, img, blocks, tr, {}, rep, 0, "vi", "en", "medical", None, "latin", False,
                           0.5, 0.5, sdoc)
    return rep, blocks


bl = mk_blocks()
_tg = PT.ocr_title_groups(bl)
_pg = PT.ocr_prose_groups(bl, exclude={i for g in _tg for i in g})
check("G0 du lieu thu: co 1 cum tieu de + 1 doan van nhieu dong (dung duong 'ca doan')",
      _tg == [[0, 1]] and any(len(g) >= 2 for g in _pg), f"title={_tg} prose={_pg}")

tr = RejectTr()
rep, blocks = run(tr)
ld = (rep.get("failure_reasons") or {}).get("loi_dich", 0)
check("G1 Google tra loi nhung bi loai ca doan -> moi dong giu goc + dem loi_dich (trung thuc)",
      ld == len(bl) and rep.get("skipped_blocks", 0) == len(bl), f"loi_dich={ld} skipped={rep.get('skipped_blocks')}")
check("G2 khoi giu goc vi bi kiem tra loai duoc dem online_rejected_blocks",
      int(rep.get("online_rejected_blocks") or 0) == ld, f"online_rejected={rep.get('online_rejected_blocks')}")
check("G3 pending_blocks = 0 -> KHONG tu OCR + xuat lai ca file o nen",
      OP.pending_blocks(rep) == 0, f"pending={OP.pending_blocks(rep)}")
check("G4 dong trong doan loi KHONG gui lai Google tung dong (chi 1 lan/cum + 1 lan/doan)",
      len(tr.calls) == 2, f"calls={len(tr.calls)}")
check("G5 van bao nguoi dung: warning 'giữ NGUYÊN CẢ ĐOẠN gốc' + kept_original ly do group",
      any("CẢ ĐOẠN" in w for w in rep["warnings"])
      and sum(1 for k in rep.get("kept_original", []) if k.get("reason") == "group") == len(bl),
      f"kept={len(rep.get('kept_original', []))}")

rep2, _ = run(NetTr())
ld2 = (rep2.get("failure_reasons") or {}).get("loi_dich", 0)
check("G6 loi mang that (chua co ban dich) -> VAN cho dich lai (pending = so khoi loi)",
      ld2 == len(bl) and int(rep2.get("online_rejected_blocks") or 0) == 0 and OP.pending_blocks(rep2) == ld2,
      f"loi_dich={ld2} rej={rep2.get('online_rejected_blocks')} pending={OP.pending_blocks(rep2)}")

# loi bi boc lai nhieu lop (raise ... from e) van nhan ra
try:
    try:
        raise _rejected()
    except Exception as e0:  # noqa: BLE001
        raise RuntimeError("[E-NUM-01] doan/tieu de bi tu choi - giu ca doan goc") from e0
except Exception as e1:  # noqa: BLE001
    check("G7 is_online_rejection doc qua chuoi __cause__", T.is_online_rejection(e1))

# ---- H: cong PC that G1 (Google that, sach A tr.177 chu thich hinh 5.19 + 2 doan; Chapel
# tr.130): 4 khoi giu goc CA KHOI vi E-PLACE-01 GIA: (a) "peptides" -> Google "các peptide"
# = them 1 lan nhac gia tri bao ve "peptide" (khong mat gi); (b) tu ghep ngat dong
# "peptide- containing" -> noi gach "peptidecontaining" lam mat lan nhac goc.
import tempfile  # noqa: E402

from app import config as C  # noqa: E402
from app import google_batch as GB  # noqa: E402

GB.GOOGLE_PACE.GAP = 0.0


class WG:
    """Google gia: tra loi giong Google that tren cac trang do (so nhieu -> 'các peptide',
    tu ghep ngat dong noi lai); MODE 'drop' = Google lam mat ten thuoc/gia tri."""
    MODE = "ok"

    def __init__(self, on_verification_needed=None):
        pass

    def start(self):
        return True

    def translate(self, text, src, dst, timeout=None):
        out = text.replace("peptides", "các peptide").replace("- containing", " chứa")
        if WG.MODE == "drop":
            out = re.sub(r"__SD\d+__", "", out, count=1)
        return out

    def is_open(self):
        return True

    def show(self):
        pass

    def cancel(self):
        pass

    def close(self):
        pass


def mk_g():
    st = {"translate_delay": 0, "google_batch": True, "translate_provider": "google"}
    C.apply_translate_mode(st, "online_only")
    t = T.Translator(st, tm=T.TranslationMemory(os.path.join(tempfile.mkdtemp(), "tm.db")), browser_client_factory=WG)
    t._browser_unavailable = False
    t.reset_batch_flags()
    t._google_batcher = GB.GoogleBatcher(send=None, pace=GB.RequestPace(sleep=lambda s: None))
    return t


import re  # noqa: E402

CAP = ("Binding of peptides to the MHC cleft. (a) Peptide 309–317 from HIV‐1 bound within the class I "
       "cleft. One to four of the peptide side‐chains point towards the TCR.")
GROOVE = "The drug may bind directly to the peptide- containing groove in MHC molecules, as with penicillamine."
for nm, para in (("H1 so nhieu 'peptides' -> 'các peptide' (them lan nhac thuat ngu)", CAP),
                 ("H2 tu ghep ngat dong 'peptide- containing'", GROOVE)):
    WG.MODE = "ok"
    try:
        out = mk_g().translate_paragraph(para, "en", "vi", specialty="medical")
        ok = "309–317" in out if para is CAP else "peptide" in out
        check(nm + " -> dich duoc, KHONG giu goc ca khoi", ok, out[:90])
    except Exception as e:  # noqa: BLE001
        check(nm + " -> dich duoc, KHONG giu goc ca khoi", False, f"EXC {e}")

WG.MODE = "drop"
try:
    mk_g().translate_paragraph(CAP, "en", "vi", specialty="medical")
    check("H3 Google lam MAT 1 gia tri bao ve -> VAN loai (E-PLACE-01/E-NUM-01)", False, "khong loai")
except Exception as e:  # noqa: BLE001
    check("H3 Google lam MAT 1 gia tri bao ve -> VAN loai (E-PLACE-01/E-NUM-01)", "E-PLACE-01" in str(e) or "E-NUM-01" in str(e), str(e)[:80])
WG.MODE = "ok"
pc = T._protected_count_ok
check("H4 gia tri CO chu so bi nhan doi (CD4 x2) -> loai", not pc("anti-CD4 given", "anti-CD4 anti-CD4 cho", "CD4"))
check("H5 gia tri CO chu so bi mat -> loai", not pc("dose 500 mg of CD4", "liều của", "CD4"))
check("H6 ten thuoc ngat dong 'alemtu- zumab' bi MAT -> loai", not pc("give alemtu- zumab now", "cho ngay", "alemtuzumab"))
check("H7 ten thuoc ngat dong 'alemtu- zumab' -> Google noi lai -> qua", pc("give alemtu- zumab now", "cho alemtuzumab ngay", "alemtuzumab"))
check("H8 ten thuoc (khong so) mat 1 trong 2 lan -> loai", not pc("amoxicillin then amoxicillin", "amoxicillin rồi", "amoxicillin"))
check("H9 'peptides' (so nhieu) -> Google 'các peptide' = them 1 lan -> qua", pc("peptides bind peptide", "các peptide gắn peptide", "peptide"))
check("H9b ten thuoc (khong so) THUA THAT (goc khong co so nhieu) -> VAN loai (F1)",
      not pc("alemtuzumab was given", "alemtuzumab alemtuzumab đã dùng", "alemtuzumab"))
check("H10 'peptide- containing' (tu ghep ngat dong) -> giu 1 lan -> qua", pc("the peptide- containing groove", "rãnh chứa peptide", "peptide"))

print(f"\n{len(passed)}/{len(passed) + len(failed)} OK")
sys.exit(1 if failed else 0)
