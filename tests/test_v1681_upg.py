"""1.6.8.1: nang cap online file Office co ban PDF xuat them -> xuat lai DUNG file PDF do (khong ghi de ban
user da sua). Goi HAM THAT online_policy.PendingUpgrades / upgrade_job / upgrade_all; chi thay ham dich file
Office (translate_fn) va office_pdf.export_pdf (Office that chi co tren Windows - xem pc4/opdf_pc.py).
  U1 attach_extra_pdf ghi duong + dau van tay PDF vao viec dang cho
  U2 nang cap xong -> export_pdf(file Office vua nang cap, DUNG PDF cu, overwrite=True)
  U3 viec ghi lai sau nang cap van nho PDF + dau van tay MOI (lan sau con xuat lai duoc)
  U4 user da sua PDF -> KHONG xuat lai (khong dong vao file cua user)
Chay: python tests/test_v1681_upg.py   (SD_SRC=<cay 1.6.8> -> FAIL)
"""
import os
import sys
import tempfile

SRC = os.environ.get("SD_SRC") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

sys.path.insert(0, SRC)
from app import online_policy as OPL  # noqa: E402

FAILS, N = [], [0]


def check(name, cond, info=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info and not cond else ""))
    if not cond:
        FAILS.append(name)


D = tempfile.mkdtemp(prefix="v1681upg_")
store = OPL.PendingUpgrades(os.path.join(D, "pending.json"))


class Pol:
    session_choice = None


class Tr:
    online_policy = Pol()
    _upgrading_offline = False


def run_case(user_edits_pdf):
    src = os.path.join(D, "o1.docx")
    dst = os.path.join(D, "o1-vi%s.docx" % ("_e" if user_edits_pdf else ""))
    pdf = os.path.splitext(dst)[0] + ".pdf"
    open(src, "wb").write(b"src")
    open(dst, "wb").write(b"offline version")
    open(pdf, "wb").write(b"%PDF-1.7 old")
    store.record(src, dst, {"dst_lang": "vi"}, {"offline_blocks": 2, "translated_blocks": 5}, mode="online_only")
    ok_attach = False
    try:
        ok_attach = store.attach_extra_pdf(dst, pdf)
    except AttributeError:
        pass
    job = [j for j in store.list() if os.path.abspath(j["dst"]) == os.path.abspath(dst)][0]
    if not user_edits_pdf:
        check("U1 attach_extra_pdf ghi PDF + dau van tay", ok_attach and job.get("extra_pdf") == os.path.abspath(pdf)
              and job.get("extra_pdf_fp"), job)
    if user_edits_pdf:
        open(pdf, "wb").write(b"%PDF-1.7 user edited")
    CALL = []

    def fake_export(o, p, **k):
        CALL.append((o, p, k.get("overwrite")))
        open(p, "wb").write(b"%PDF-1.7 new from upgraded")
        return "ok", p

    try:
        from app import office_pdf

        office_pdf.export_pdf = fake_export
    except ImportError:
        pass

    def tfn(s, t, tr, o, tess=None):
        open(t, "wb").write(b"online version")
        return {"offline_blocks": 0, "translated_blocks": 5, "status": "ok"}

    n, rep = OPL.upgrade_job(Tr(), job, None, translate_fn=tfn)
    return dst, pdf, CALL, n, rep


dst, pdf, CALL, n, rep = run_case(False)
check("U2 nang cap xong -> xuat lai DUNG PDF cu tu file vua nang cap", n > 0 and CALL
      and CALL[0][0] == dst and CALL[0][1] == os.path.abspath(pdf) and CALL[0][2] is True, (n, CALL))
store.record(os.path.join(D, "o1.docx"), dst, {"dst_lang": "vi"}, dict(rep or {}, offline_blocks=1), mode="online_only")
job2 = [j for j in store.list() if os.path.abspath(j["dst"]) == os.path.abspath(dst)]
fp_now = OPL.file_fingerprint(pdf)
check("U3 viec ghi lai van nho PDF + dau van tay moi", job2 and job2[0].get("extra_pdf") == os.path.abspath(pdf)
      and (job2[0].get("extra_pdf_fp") or {}).get("sha256") == (fp_now or {}).get("sha256"), job2)
dst, pdf, CALL, n, rep = run_case(True)
check("U4 user da sua PDF -> khong xuat lai", n > 0 and not CALL and open(pdf, "rb").read() == b"%PDF-1.7 user edited",
      (n, CALL))
print(f"TOTAL {N[0] - len(FAILS)}/{N[0]}")
sys.exit(1 if FAILS else 0)
