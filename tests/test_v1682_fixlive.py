"""1.6.8.2 V1682-FIXLIVE (UNDERSTAND §17): loi tim thay o lan chay Google THAT 2026-12-09. Ham THAT cua app (GUI Tk that
- xvfb tren VM / man hinh that tren PC); chi thay MANG (Google / Lens gia) + Office (xuat PDF gia). Khong mang that.
  FL1 (L1a) che do (2) + offline dang hieu luc: Google doi xac minh (duong requests) -> KHONG tam dung dot, KHONG hop
       (chi bao khong chan), cuoi dot cung khong hop; chinh sach "Hỏi" -> hop van mo nhung KHONG tam dung; Chi online
       giu nhu cu (tam dung + hop).
  FL2 (L1b) che do (2) + offline hieu luc + trang loi, cooldown Google DA HET -> chot NGAY (giao file), 0 lan hen dich
       lai ca dot; chinh sach "Chờ" van cho (L8).
  FL3 (L1c) tu dich tiep dot ("job") -> trang/file DA XONG giu nguyen (khong lam lai), trang loi / trang offline lam lai.
  FL4 (L1c) Office xuat "chi PDF", dot tu dich tiep cua CUNG dot -> ghi lai DUNG file PDF da giao (khong "(2)").
  FL5 (L2) doan chi placeholder + ma ("__SD0__-E", "M5", "C2"...) -> 0 yeu cau Google; doan co tu -> van gui.
  FL6 (L3) Quet nhanh Chi Lens -> Lens NGAY, KHONG doc may; chu theo khoi Lens (2 cot khong xen dong); Lens tra la 2 lan
       -> doc may + vang ca o + bao; Chi may -> khong gui Lens.
Chay: [xvfb-run -a] python tests/test_v1682_fixlive.py -> "PASSED n/m".  SD_SRC=<cay cu (srcF)> -> FAIL.
"""
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _isolate  # noqa: E402,F401

_isolate.utf8_stdio()
os.environ.pop("SACHDICH_TEST_NO_LENS", None)  # FL6 can lop Lens (fetch GIA, khong mang)
sys.path.insert(0, os.environ.get("SD_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import json  # noqa: E402
from unittest.mock import patch  # noqa: E402

from app import config  # noqa: E402

os.makedirs(config.BASE_DIR, exist_ok=True)
_TESS = os.environ.get("TESSERACT_CMD") or next((p for p in (r"C:\SachDichTest\tesseract\tesseract.exe",
                                                              "/usr/bin/tesseract") if os.path.exists(p)), "")
with open(config.SETTINGS_PATH, "w", encoding="utf-8") as _f:
    json.dump({"ui_lang": "vi", "src_lang": "en", "dst_lang": "vi", "first_guide_shown": True,
               "tesseract_path": _TESS, "translate_mode": "online_ask_offline"}, _f)

from PIL import Image  # noqa: E402

from app import gui as G  # noqa: E402
from app import ocr_lens as L  # noqa: E402
from app import translator as T  # noqa: E402

passed, failed = [], []
NET = []


def check(name, cond, extra=""):
    (passed if cond else failed).append(name)
    print(f"[{'OK' if cond else 'FAIL'}] {name} {'' if cond else extra}", flush=True)


def pump(a, cond, timeout=30.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            a.update()
        except Exception:  # noqa: BLE001
            pass
        if cond():
            return True
        time.sleep(0.05)
    return False


def mode(a, m, pol=None):
    config.apply_translate_mode(a.settings, m)
    if pol is not None:
        a.settings["offline_fallback_policy"] = pol
    a.translator.settings = a.settings
    a.translator.online_policy.session_choice = None
    a._stuck_n, a._stuck_prev, a._m3_retry_n = 0, None, 0
    a._cancel_auto_resume()


URL = "https://www.google.com/sorry/index?continue=fixlive"


def fl1(a):
    hold = threading.Event()
    for m, pol, want_pause, want_dialog, tag in (("online_ask_offline", "offline", False, False, "(2)+offline"),
                                                 ("online_ask_offline", "ask", False, True, "(2)+Hỏi"),
                                                 ("online_only", None, True, True, "(1) Chi online")):
        mode(a, m, pol)
        a._job_pause.clear()
        a._verified_once = False
        a._verify_offered_url = None
        a._last_auto_notice = None
        a.translator.last_verification_url = URL
        hold.clear()
        a.job_thread = threading.Thread(target=hold.wait, daemon=True)
        a.job_thread.start()
        a._check_mid_job_verification()
        a.update()
        paused = a._job_pause.is_set()
        dlg = bool(a._verify_dialog_open())
        check(f"FL1 {tag}: giua dot tam dung = {want_pause}", paused == want_pause, paused)
        check(f"FL1 {tag}: hop xac minh = {want_dialog}", dlg == want_dialog, dlg)
        if tag == "(2)+offline":
            nt = getattr(a, "_last_auto_notice", None) or ("", "")
            check("FL1 (2)+offline: bao KHONG chan bang tieng Viet (thanh trang thai + nhat ky)",
                  "offline" in str(nt[1]) and a.status_var.get() == a.t("verify_m2_status")
                  and nt[1] in a.log_text.get("1.0", "end"), (nt, a.status_var.get()))
            # thanh trang thai 1 DONG (PC 125 %: dong 2 bi cat o day cua so - fl1_notice.png): ban ngan, ban day du vao nhat ky
            check("FL1 (2)+offline: thanh trang thai 1 dong ngan (<= 70 ky tu)", len(a.status_var.get()) <= 70, a.status_var.get())
            # luong dich toi diem dung giua 2 trang: KHONG duoc dung (truoc day cho toi khi co nguoi tra loi hop)
            a._verify_offered_url = None  # ca truong hop luong dich toi diem dung TRUOC khi luong chinh kip xu ly
            done = threading.Event()
            threading.Thread(target=lambda: (a._pause_point(), done.set()), daemon=True).start()
            check("FL1 (2)+offline: diem dung giua trang KHONG giu luong dich", done.wait(3.0))
            a._job_pause.clear()
            a._verify_offered_url = URL
            hold.set()
            a.job_thread.join(2)
            a._maybe_offer_verification()
            a.update()
            check("FL1 (2)+offline: cuoi dot KHONG mo hop xac minh", not a._verify_dialog_open())
            check("FL1 (2)+offline: KHONG danh dau 'de sau' (duong nang cap con thu Google)",
                  not getattr(a.translator, "verification_deferred", False))
        win = getattr(a, "_verify_dialog", None)
        if win is not None:
            try:
                win.destroy()
            except Exception:  # noqa: BLE001
                pass
            a._verify_dialog = None
        a._job_pause.clear()
        hold.set()
        a.job_thread.join(2)
    a.job_thread = None
    a.translator.last_verification_url = None
    a.translator.verification_deferred = False


def err_pages(src="X.pdf"):
    out = []
    for i in range(3):
        p = {"source": src, "page_in_file": i, "orig": f"Orig text {i}.", "trans": f"Ban dich {i}."}
        if i < 2:
            p.update(translate_error="E-XX loi gia", trans="", failed_paras=1)
        out.append(p)
    return out


def fl2(a):
    a.files = ["X.pdf"]
    a.file_statuses = {"X.pdf": G.FILE_STATUS_TRANSLATE_ERROR}
    a.translator.cooldown.clear("google")
    a.translator.browser_block.clear("google")
    with patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None, create=True):
        mode(a, "online_ask_offline", "offline")
        a.pages = err_pages()
        check("FL2 tien de: Google KHONG con chan (cooldown da het - nhu C5 luc 06:37)", not a._google_wait_now())
        due = a._mode3_finalize_due()
        check("FL2 (2)+offline hieu luc + trang loi -> chot NGAY (khong hen chay lai ca dot)", due, due)
        if due:
            a._mode3_finalize_failed()
        check("FL2 doan loi giu ban goc, het co loi (file duoc giao)",
              a.pages[0]["trans"] == "Orig text 0." and not any(p.get("translate_error") for p in a.pages), a.pages[0])
        check("FL2 khong con hen tu dich tiep", not getattr(a, "_auto_resume_action", None), a._auto_resume_action)
        mode(a, "online_ask_offline", "wait")
        a.pages = err_pages()
        check("FL2 chinh sach 'Chờ' (offline khong dung) -> KHONG chot (L8 giu nguyen)", not a._m2_offline_refused_now()
              if hasattr(a, "_m2_offline_refused_now") else True)
        mode(a, "online_only")
        a.pages = err_pages()
        check("FL2 Chi online -> khong chot kieu (2)", not a._m2_offline_refused_now()
              if hasattr(a, "_m2_offline_refused_now") else True)
    a.settings["offline_fallback_policy"] = "ask"


def fl3(a, work):
    imgs = []
    for k in range(3):
        pth = os.path.join(work, f"img{k}.png")
        Image.new("RGB", (60, 40), "white").save(pth)
        imgs.append(pth)
    a.files = list(imgs)
    a.file_statuses = {f: G.FILE_STATUS_PENDING for f in imgs}
    mode(a, "online_only")
    a.pages = [
        {"source": imgs[0], "page_in_file": None, "orig": "Fever.", "trans": "Sot."},  # xong
        {"source": imgs[1], "page_in_file": None, "orig": "Cough.", "trans": "", "translate_error": "E-NET-01",
         "failed_paras": 1},  # loi -> lam lai
        {"source": imgs[2], "page_in_file": None, "orig": "Pain.", "trans": "Dau.", "offline": 1},  # offline -> lam lai
    ]
    got = {}

    def fake_run(self, files, opts, restored=None):
        got["files"], got["restored"] = list(files), dict(restored or {})

    with patch.object(G.App, "_run_job", fake_run), patch.object(G.App, "_ar_checkpoint", lambda *a_, **k: None,
                                                                    create=True):
        a._auto_resume_action = "job"
        a._auto_resume_tick_inner()
        if a.job_thread is not None:
            a.job_thread.join(5)
    r = got.get("restored")
    check("FL3 tu dich tiep dot: dot moi THAT su chay", r is not None, got)
    r = r or {}
    check("FL3 file DA XONG giu nguyen (khong OCR/dich/ghi lai)", imgs[0] in r, sorted(r))
    check("FL3 file LOI dich lam lai", imgs[1] not in r, sorted(r))
    check("FL3 file dich OFFLINE (cho nang cap) lam lai nhu cu", imgs[2] not in r, sorted(r))
    a._job_running = False
    try:
        a._set_running_locked(False)
    except Exception:  # noqa: BLE001
        pass
    a.job_thread = None


def fl4(a, work):
    from app import office_pdf as OP
    from app import save_open

    src = os.path.join(work, "real.docx")
    open(src, "wb").write(b"PK fake docx")
    a.settings["out_format_office"] = "pdf"
    a.settings["save_mode"] = a.settings.get("save_mode") or "beside"

    def fake_export(office_path, pdf_dst, timeout=None, overwrite=False):
        final = pdf_dst
        if os.path.exists(final) and not overwrite:
            final = save_open.unique_path(final, reserve=False)
        with open(final, "wb") as fh:
            fh.write(b"%PDF-1.4 fake " + os.path.basename(office_path).encode())
        return "ok", final

    outs = []
    with patch.object(OP, "supported_ext", lambda p: True), patch.object(OP, "office_installed", lambda p: True), \
            patch.object(OP, "export_pdf", fake_export):
        for k, resume in enumerate((False, True)):
            a._precheck_save(resume=resume)
            a._job_outputs = list(getattr(a, "_job_outputs", []) or [])
            a._output_paths = getattr(a, "_output_paths", None) or {}
            dst = os.path.join(work, "real-vi.docx")
            open(dst, "wb").write(b"PK translated " + str(k).encode())
            outs.append(a._office_extra_pdf(src, dst))
    pdfs = sorted(x for x in os.listdir(work) if x.lower().endswith(".pdf"))
    check("FL4 lan dau: giao real-vi.pdf", outs and outs[0] and os.path.basename(outs[0]) == "real-vi.pdf", outs)
    check("FL4 dot tu dich tiep cua cung dot: ghi lai DUNG file da giao (khong '(2)')",
          len(outs) == 2 and outs[1] == outs[0] and pdfs == ["real-vi.pdf"], (outs, pdfs))


def fl5():
    calls = []

    def fake_raw(self, text, src, dst, *a_, **k):
        calls.append(text)
        self.last_provider = "google"
        return {"Kháng thể IgM tăng": "IgM antibodies increase"}.get(text, text)

    with patch.object(T.Translator, "translate_raw", fake_raw), \
            patch.object(T.Translator, "_inter_request_delay", lambda self, p: 0):
        tr = T.Translator({"translate_mode": "online_only", "online_only": True, "medical_glossary": True,
                           "tm_enabled": False})
        for para in ("M5", "C2", "A/A", "(3)", "c."):
            calls.clear()
            out = tr.translate_paragraph(para, "vi", "en", specialty="medical")
            check(f"FL5 '{para}' (ma/nhan, khong co tu) -> KHONG gui Google, ban dich = goc", not calls and out == para,
                  (calls, out))
        calls.clear()
        out = tr.translate_paragraph("Kháng thể IgM tăng", "vi", "en", specialty="medical")
        check("FL5 doan co tu -> van gui Google", len(calls) == 1, (calls, out))
    f = getattr(T, "_nothing_to_translate")
    skip = ["__SD0__-E", "__SD0__-M", "__SD0__ M5", "__SD0__ (<50%)", "__SD0__ M1-__SD1__-4", "__SD0__ 70", "B/O",
            "__SD0__ × 109/l"]
    keep = ["__SD0__-Mega", "__SD0__ + __SD1__ + Urê", "B- lympho __SD0__", "__SD0__ do __SD1__",
            "(có lúc __SD0__/phút)", "ở __SD0__", "à", "IL-2 receptor", "__SD0__ β", "Tế bào"]
    bad_s = [x for x in skip if not f(x)]
    bad_k = [x for x in keep if f(x)]
    check("FL5 placeholder + ma (live D12) -> khong gui", not bad_s, bad_s)
    check("FL5 doan co tu (ke ca 1 chu co dau / Hy Lap) -> van gui", not bad_k, bad_k)


def _two_col_reply(W, H):
    """2 khoi Lens (cot trai / cot phai) - dong 2 cot CUNG do cao (anh chup sach 2 cot)."""
    def blk(x0, texts):
        lines = []
        for i, t in enumerate(texts):
            y0 = 40 + i * 40
            ws, x = [], x0
            for tok in t.split():
                w = 12 * len(tok)
                ws.append({"text": tok, "separator": " ", "geometry": {"center_x": (x + w / 2) / W,
                                                                       "center_y": (y0 + 12) / H, "width": w / W,
                                                                       "height": 24 / H, "angle_deg": 0.0}})
                x += w + 10
            lines.append({"text": t, "words": ws})
        return {"text": " ".join(texts), "lines": lines}
    return {"detailed_blocks": [blk(20, ["Left one alpha", "left two beta."]),
                                blk(520, ["Right one gamma", "right two delta."])], "image_size": [W, H]}


def fl6(a):
    FET = {"n": 0, "bad": 0}
    MACH = {"n": 0, "lens_flag": []}

    def fake_fetch(img, lang, *a_, **k):
        FET["n"] += 1
        if FET["bad"] > 0:
            FET["bad"] -= 1
            raise L.LensUnavailable("bad_reply", "test: du lieu la")
        return _two_col_reply(img.size[0], img.size[1])

    def fake_ocr_page(img, src_lang, settings, tesseract_cmd=None, progress=None):
        MACH["n"] += 1
        MACH["lens_flag"].append(settings.get("ocr_lens"))
        return {"text": "Machine words here", "engine": "tesseract", "avg_conf": 80.0, "low_conf_words": [],
                "blocks": [{"text": "Machine words here", "bbox": (0, 0, 100, 20),
                            "words": [{"text": t, "conf": 80} for t in ("Machine", "words", "here")]}],
                "warnings": []}

    a.translator.translate_text = lambda text, *a_, **k: "DICH: " + str(text)
    old_fetch, old_gap = L.fetch, L.MIN_GAP_S
    L.fetch, L.MIN_GAP_S = fake_fetch, 0.0
    img = Image.new("RGB", (1000, 400), "white")
    try:
        with patch.object(G, "ocr_page", fake_ocr_page):
            for case in ("lens_only", "lens_bad", "machine"):
                config.apply_ocr_reader(a.settings, "lens_only" if case != "machine" else "machine")
                config.apply_translate_mode(a.settings, "online_only")
                a.translator.settings = a.settings
                L.reset_state()
                FET["n"], MACH["n"], MACH["lens_flag"] = 0, 0, []
                FET["bad"] = 5 if case == "lens_bad" else 0
                a.nb.select(a.tab_quick)
                a.quick_in.delete("1.0", "end")
                a._quick_ocr_image(img)
                ok = pump(a, lambda: not getattr(a, "_quick_busy", False) and a.quick_in.get("1.0", "end").strip()
                          and a.t("quick_waiting").strip() not in a.quick_in.get("1.0", "end"), 60)
                t = a.quick_in.get("1.0", "end").strip()
                if case == "lens_only":
                    check("FL6 Chi Lens: Quet nhanh xong", ok, t[:200])
                    check("FL6 Chi Lens: KHONG doc may truoc (0 lan ocr_page)", MACH["n"] == 0, MACH)
                    check("FL6 Chi Lens: gui Lens 1 lan", FET["n"] == 1, FET)
                    check("FL6 Chi Lens: chu theo khoi Lens - cot trai roi cot phai, khong xen dong",
                          t.replace("\n\n", " | ") == "Left one alpha left two beta. | Right one gamma right two delta.",
                          repr(t))
                elif case == "lens_bad":
                    check("FL6 Lens tra la 2 lan: doc may (1 lan, khong gui Lens lan nua)",
                          ok and MACH["n"] == 1 and MACH["lens_flag"] == [False] and FET["n"] == L.BAD_REPLY_TRIES,
                          (MACH, FET, t[:100]))
                    rng = a.quick_in.tag_ranges("quick_low")
                    check("FL6 Lens tra la: chu may TO VANG ca o", len(rng) >= 2 and getattr(a, "_quick_low_n", 0) >= 3,
                          (rng, getattr(a, "_quick_low_n", None)))
                    lg = a.log_text.get("1.0", "end") if hasattr(a, "log_text") else ""
                    check("FL6 Lens tra la: nhat ky bao that (tieng Viet)", "Lens" in lg[-1500:], lg[-400:])
                else:
                    check("FL6 Chi may: khong gui Lens, doc may", ok and FET["n"] == 0 and MACH["n"] == 1, (FET, MACH))
    finally:
        L.fetch, L.MIN_GAP_S = old_fetch, old_gap


def main():
    import socket

    _orig_conn = socket.socket.connect

    def _no_net(self, addr, *a_, **k):
        NET.append(addr)
        raise OSError("test: khong mang")

    socket.socket.connect = _no_net
    work = tempfile.mkdtemp(prefix="fixlive_")
    a = G.App()
    a.update()
    a._ms_missing_for_job = lambda: []
    a._ar_ready = True
    try:
        for nm, fn in (("FL1", lambda: fl1(a)), ("FL2", lambda: fl2(a)), ("FL3", lambda: fl3(a, work)),
                       ("FL4", lambda: fl4(a, os.path.join(work, "o"))), ("FL5", fl5), ("FL6", lambda: fl6(a))):
            print("==", nm, flush=True)
            if nm == "FL4":
                os.makedirs(os.path.join(work, "o"), exist_ok=True)
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                check(nm + " (loi chay)", False, repr(e))
    finally:
        socket.socket.connect = _orig_conn
        a._cancel_auto_resume()
        try:
            a.destroy()
        except Exception:  # noqa: BLE001
            pass
    check("FL0 khong co ket noi mang that", not [x for x in NET if not str(x).startswith(("127.", "('127."))], NET[:3])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        failed.append(f"EXC {e!r}")
    print(f"PASSED {len(passed)}/{len(passed) + len(failed)}")
    if failed:
        print("FAILED:", failed)
    sys.exit(1 if failed else 0)
