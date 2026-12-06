"""Tu kiem DAU-CUOI cua ban dong goi (fix44, v1.6.7) - chay khong GUI.

    SachDichPro.exe --e2e-selftest <file.pdf> <out.json> [--src en] [--dst vi]
                    [--dpi 300] [--stale-cooldown]

Lam DUNG nhu nguoi dung bam Dich: dung anh trang PDF -> ocr_page() (engine +
mo hinh goi kem, ke ca tessdata_best) -> App._translate_page_data() (CHINH ham
GUI dung, Translator that, mang THAT, chuoi Google -> offline; N4: MyMemory da bo) ->
quality_report() -> format_report() vi/en/fr. Ghi JSON de CI kiem:
  - coverage / doan chua dich / so lop OCR bi loi (degraded_layers)
  - nhan muc do va moi chuoi bao cao (CI quet chu Viet khong dau)
  - nha cung cap da dung, cac lan loi
--stale-cooldown: ghi truoc file cooldown CU chan moi dich vu online 1 gio
(tai hien may user dung lai sau nhieu lan 429) - app van phai thu that 1 lan
roi dich (online hoac offline), khong bao gio E-NET-03 ngay tu dau.
Mat mang (CI dat proxy chet): offline en<->vi goi kem phai dich du.
--offline (realfix B, D10): CHAN MANG ngay trong tien trinh (moi ket noi /
phan giai ten toi dia chi khong phai loopback -> ConnectionError, ghi so lan
vao JSON "network_blocked_attempts") - chung minh 0 request ra mang tren MOI
duong. Proxy chet cua CI van duoc ho tro nhung khong du: Chromium/WebView2
khong doc HTTP(S)_PROXY.
Khong mo cua so nao: duong trinh duyet Google TAT HAN cho tien trinh
(translator.disable_browser - reset_batch_flags KHONG xoa duoc; truoc day
_BROWSER_WORKER_BROKEN=True bi reset_batch_flags xoa -> exe mo WebView2 len
google.com/sorry tren may user va cho im lang). Cua so Google kiem tra rieng
bang scripts/ci_google_window.py / ci_worker_smoke.
Khong co nguoi bam nut N3 -> offline_fallback_policy="offline" (doan offline
duoc danh dau + bao cao), khong bao gio cho vo han chinh sach "ask".
"""

import json
import os
import sys
import tempfile
import time
import traceback


def _arg(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


class _PageRunner:
    """Doi tuong toi thieu de goi App._translate_page_data (ham GUI that)."""

    def __init__(self, translator, lang="vi"):
        from . import i18n

        self.translator = translator
        self._lang = lang
        self._i18n = i18n
        self.events = []
        runner = self

        class _Q:
            def put(self, item):
                runner.events.append(item)

        self.job_queue = _Q()

    def t(self, key, **kw):
        return self._i18n.get(self._lang, key, **kw)


class _NetGuard:
    """--offline: chan moi ket noi ra ngoai (loopback van duoc)."""

    def __init__(self):
        import socket

        self._socket = socket
        self.attempts = []
        self._orig = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo)

    @staticmethod
    def _loopback(host):
        if host is None:
            return True
        if isinstance(host, bytes):
            host = host.decode("ascii", "replace")
        h = str(host).strip("[]").lower()
        return h in ("localhost", "", "::1") or h.startswith(("127.", "::ffff:127."))

    def install(self):
        sk = self._socket
        guard = self
        o_connect, o_connect_ex, o_gai = self._orig

        def _chk(sock, address):
            if getattr(sock, "family", None) not in (sk.AF_INET, sk.AF_INET6):
                return
            host = address[0] if isinstance(address, tuple) and address else address
            if not guard._loopback(host):
                guard.attempts.append(str(host))
                raise ConnectionError(f"e2e --offline: chặn kết nối mạng ({host})")

        def connect(s, address):
            _chk(s, address)
            return o_connect(s, address)

        def connect_ex(s, address):
            _chk(s, address)
            return o_connect_ex(s, address)

        def getaddrinfo(host, *a, **kw):
            if not guard._loopback(host):
                guard.attempts.append(str(host))
                raise sk.gaierror(f"e2e --offline: chặn phân giải tên ({host})")
            return o_gai(host, *a, **kw)

        sk.socket.connect = connect
        sk.socket.connect_ex = connect_ex
        sk.getaddrinfo = getaddrinfo
        return self

    def uninstall(self):
        sk = self._socket
        sk.socket.connect, sk.socket.connect_ex, sk.getaddrinfo = self._orig


def _cleanup(doc, tm, work):
    """realfix F (D2): dong PDF + TM roi xoa thu muc work. Khong bao gio
    raise (ket qua selftest van duoc ghi); loi don dep duoc GHI RO vao JSON
    (``cleanup.error``) thay vi nuot im lang."""
    import shutil

    info = {"tm_closed": None, "doc_closed": None, "work_removed": None}
    if doc is not None:
        try:
            doc.close()
            info["doc_closed"] = True
        except Exception as e:  # noqa
            info["doc_closed"] = False
            info["error"] = f"doc.close: {type(e).__name__}: {e}"
    if tm is not None:
        try:
            tm.close()
            info["tm_closed"] = bool(getattr(tm, "closed", True))
        except Exception as e:  # noqa
            info["tm_closed"] = False
            info["error"] = f"tm.close: {type(e).__name__}: {e}"
    if work and os.path.isdir(work):
        try:
            shutil.rmtree(work)
            info["work_removed"] = True
        except Exception as e:  # noqa
            info["work_removed"] = False
            info["error"] = f"rmtree work: {type(e).__name__}: {e}"
    return info


def run(argv):
    from PIL import Image

    from . import config, gui, ocr_engine, quality
    from . import translator as T

    pdf, out = argv[0], argv[1]
    src = _arg(argv, "--src", "auto")
    dst = _arg(argv, "--dst", "vi")
    dpi = int(_arg(argv, "--dpi", "300"))
    result = {"ok": False, "pdf": os.path.basename(pdf), "src": src, "dst": dst, "dpi": dpi}
    t0 = time.time()
    # realfix B (D10): tat duong trinh duyet TRUOC moi viec khac, co nay
    # khong bi reset_batch_flags()/reset_browser_backends() xoa.
    T.disable_browser("e2e selftest - không mở cửa sổ nào")
    offline = "--offline" in argv or os.environ.get("SACHDICH_E2E_OFFLINE") == "1"
    guard = _NetGuard().install() if offline else None
    result["mode_offline_guard"] = bool(guard)
    # realfix F (realpc D2): TM (SQLite tm.db) va PDF nguon phai DONG o MOI
    # nhanh (ca khi loi) - tren Windows handle con mo -> WinError 32, khong
    # xoa duoc thu muc work.
    work = tm = doc = None
    try:
        import fitz

        settings = config.load_settings()
        settings.update(
            {
                "translate_provider": "google",
                "translate_fallback": True,
                "translate_free_only": True,
                "translate_delay": 0,
                "google_browser": "app_window",
                "ocr_engine": settings.get("ocr_engine") or "auto",
                # Khong co nguoi bam nut N3 (exe chay khong GUI).
                "offline_fallback_policy": "offline",
                # 1.6.8 B1: tu kiem cua exe KHONG goi Google Lens (trang tu ve, ket
                # qua phai on dinh; Lens do rieng bang goi do tren PC).
                "ocr_lens": False,
                "first_run_guide_done": True,
            }
        )
        # ONL (user 2026-11-26 14:10/14:12): mac dinh moi "Chỉ dịch online" KHONG BAO
        # GIO dich offline -> selftest chuoi Google -> offline phai chon TUONG MINH
        # che do (2) "Online, Google loi thi hoi dich offline" (+ da nho "offline").
        config.apply_translate_mode(settings, "online_ask_offline")
        work = tempfile.mkdtemp(prefix="sachdich-e2e-")
        cd = T.ProviderCooldown(path=os.path.join(work, "provider_cooldown.json"))
        if "--stale-cooldown" in argv:
            for p in ("google", "libretranslate"):
                cd.mark_blocked(p, 3600)
            result["stale_cooldown"] = sorted(cd._until)
        tm = T.TranslationMemory(os.path.join(work, "tm.db"))
        tr = T.Translator(settings, tm=tm, cooldown=cd)
        tr.reset_batch_flags()
        # Bat bien (D10): reset KHONG duoc mo lai duong trinh duyet.
        result["browser_disabled"] = bool(T.browser_disabled()) and not tr._use_browser()
        if not result["browser_disabled"]:
            raise RuntimeError("đường trình duyệt Google vẫn bật sau reset_batch_flags (D10)")
        tess = config.find_tesseract(settings)
        pages = []
        doc = fitz.open(pdf)
        for i, pg in enumerate(doc):
            pix = pg.get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            o0 = time.time()
            res = ocr_engine.ocr_page(img, src, settings, tess)
            page = {
                "page_no": i,
                "orig": res.get("text", ""),
                "ocr_conf": res.get("avg_conf"),
                "warnings": list(res.get("warnings") or []),
            }
            gui._ocr_meta(page, res)
            page["ocr_seconds"] = round(time.time() - o0, 1)
            opts = {"src_lang": src, "dst_lang": dst, "glossary": {}, "specialty": "medical"}
            t1 = time.time()
            gui.App._translate_page_data(_PageRunner(tr), page, opts)
            page["translate_seconds"] = round(time.time() - t1, 1)
            pages.append(page)
        nxt = None
        if any(p.get("translate_error") for p in pages):
            nxt = _PageRunner(tr).t("report_next_retry")
        rep = quality.quality_report(pages, next_action=nxt)
        result["report"] = {
            k: v for k, v in rep.items() if isinstance(v, (int, float, str, list, bool))
        }
        result["report_text"] = {
            lg: quality.format_report(rep, lang=lg, src_lang=src) for lg in ("vi", "en", "fr")
        }
        result["pages"] = [
            {
                k: p.get(k)
                for k in (
                    "page_no",
                    "ocr_conf",
                    "ocr_lang",
                    "ocr_degraded",
                    "ocr_layer_error",
                    "ocr_seconds",
                    "translate_seconds",
                    "translate_error",
                    "failed_paras",
                    "offline",
                    "warnings",
                )
            }
            | {"orig": p.get("orig", ""), "trans": p.get("trans", "")}
            for p in pages
        ]
        result["stats"] = {k: (v[-20:] if isinstance(v, list) else v) for k, v in tr.stats.items()}
        result["last_provider"] = tr.last_provider
        # fix45 final S1: "argos" chi la khoa CA lop offline - ghi ENGINE THAT
        # (vinai / m2m100 / opus-argos) de lan chay may that chung minh duoc.
        result["offline_engines"] = dict(tr.stats.get("offline_engines") or {})
        result["last_offline_engine"] = getattr(tr, "last_offline_engine", None)
        result["last_failure"] = str(getattr(tr, "last_failure", "") or "")[:500]
        result["ok"] = True
    except Exception as e:  # noqa
        result["error"] = f"{type(e).__name__}: {e}"
        result["traceback"] = traceback.format_exc()[-3000:]
    finally:
        result["cleanup"] = _cleanup(doc, tm, work)
    if guard is not None:
        guard.uninstall()
        result["network_blocked_attempts"] = len(guard.attempts)
        result["network_blocked_hosts"] = sorted(set(guard.attempts))[:20]
    result["seconds"] = round(time.time() - t0, 1)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return 0 if result["ok"] else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print(__doc__)
        return 2
    return run(argv)
