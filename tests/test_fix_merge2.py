# FIX-MERGE2 (1.6.8.2, c5q tren PC 2026-12-10): "Xuat ra: PDF gop" cua 2 anh = 1 file chung cua 2 viec nang cap.
# Nang cap online thay trang anh 1 -> dau van tay file gop doi -> viec anh 2 tuong user da sua -> trang anh 2 giu ban
# offline (ban Google bi bo). Kiem: sau upgrade_all CA 2 trang la ban moi; user sua file gop -> khong dong vao.
# Chay: python tests/test_fix_merge2.py   (srcP: phai FAIL o 'trang 2'; srcQ: PASS)
import os, sys, shutil, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fitz  # noqa: E402
from app import online_policy as OP  # noqa: E402

FAILS = []


def ok(name, cond, info=""):
    print(("OK   " if cond else "FAIL ") + name + ("" if cond else "  " + str(info)))
    if not cond:
        FAILS.append(name)


def pdf(path, text):
    d = fitz.open(); p = d.new_page(); p.insert_text((72, 72), text); d.save(path); d.close()


def texts(path):
    with fitz.open(path) as d:
        return [pg.get_text().strip() for pg in d]


class Tr:
    provider_notices = {}

    def probe_online(self):
        return True


def scenario(tmp, user_edits_merged=False):
    srcs, dsts = [], []
    for k in ("A", "B"):
        s = os.path.join(tmp, k + ".png"); open(s, "wb").write(b"x"); srcs.append(s)
        d = os.path.join(tmp, k + ".pdf"); pdf(d, "old " + k); dsts.append(d)
    merged = os.path.join(tmp, "in-vi.pdf")
    m = fitz.open()
    for d in dsts:
        with fitz.open(d) as x:
            m.insert_pdf(x)
    m.set_toc([[1, "A.png", 1], [1, "B.png", 2]]); m.save(merged); m.close()
    store = OP.PendingUpgrades(os.path.join(tmp, "pending.json"))
    for s, d, t in zip(srcs, dsts, ("A.png", "B.png")):
        store.record(s, d, {}, {"offline_blocks": 1, "translated_blocks": 1}, mode="online_ask_offline")
        store.attach_extras(d, merged={"path": merged, "title": t})
    if user_edits_merged:
        with fitz.open(merged) as m2:
            m2[0].insert_text((72, 200), "user note"); m2.saveIncr()

    def fake_upgrade(translator, job, tesseract_cmd=None, translate_fn=None):
        d = job["dst"]; k = os.path.splitext(os.path.basename(d))[0]
        pdf(d + ".n.pdf", "new " + k); os.replace(d + ".n.pdf", d)
        rep = {"offline_blocks": 0, "translated_blocks": 1}
        OP._remake_extras(job, d, rep)
        return 1, rep

    real = OP.upgrade_job
    OP.upgrade_job = fake_upgrade
    try:
        n = OP.upgrade_all(Tr(), store=store)
    finally:
        OP.upgrade_job = real
    return n, texts(merged)


tmp = tempfile.mkdtemp(prefix="fixmerge2_")
try:
    os.makedirs(os.path.join(tmp, "s1"))
    n, t = scenario(os.path.join(tmp, "s1"))
    ok("upgrade_all nang cap 2 viec", n == 2, n)
    ok("PDF gop van 2 trang", len(t) == 2, t)
    ok("trang 1 = ban moi cua anh A", len(t) > 0 and t[0] == "new A", t)
    ok("trang 2 = ban moi cua anh B (FIX-MERGE2)", len(t) > 1 and t[1] == "new B", t)
    os.makedirs(os.path.join(tmp, "s2"))
    n2, t2 = scenario(os.path.join(tmp, "s2"), user_edits_merged=True)
    ok("user da sua PDF gop -> khong dong trang 1", len(t2) > 0 and t2[0].startswith("old A"), t2)
    ok("user da sua PDF gop -> khong dong trang 2", len(t2) > 1 and t2[1] == "old B", t2)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("TONG: %d FAIL" % len(FAILS))
sys.exit(1 if FAILS else 0)
