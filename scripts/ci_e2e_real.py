"""CI that tren windows-latest (fix44, v1.6.7) - CHAN PHAT HANH.

    python scripts/ci_e2e_real.py <SachDichPro.exe> <file.pdf> [<file.pdf>...]
           [--out-dir ci_e2e] [--src auto] [--vi-baseline vi_coverage.json]
           [--rounds 3] [--cpu-limit 2]

Chay exe DONG GOI (dat trong thu muc co dau cach + ngoac, vd
"SachDichPro-Windows (5)", giong may nguoi dung) voi --e2e-selftest tren
tung PDF, 3 che do:
  normal   : mang that, chuoi day du.
  stale    : file cooldown CU chan moi dich vu online 1 gio (tai hien may
             user) - van phai dich (thu that 1 lan / offline), khong 0%.
  offline  : mat mang (proxy chet 127.0.0.1:9) - offline en<->vi goi kem
             phai dich (khong de trang 0%).
Dieu kien DAT (moi che do, moi PDF):
  - exe tra JSON ok, khong crash;
  - ocr_degraded == 0 tren moi trang (moi lop OCR nang cao chay duoc - loi
    duong dan tessdata_best that tren may user lam lop nay hong im lang);
  - coverage >= nguong (normal/stale: 100% hoac >= ban VI-Translate neu co
    --vi-baseline; offline: > 0 va moi doan dich duoc hoac giu nguyen hop le);
  - "Doan chua dich" trung thuc: coverage < 100 thi untranslated > 0;
  - bao cao vi khong con chu Viet khong dau (CAN HIEU CHINH, TOT, XUAT SAC,
    "tra ve y nguyen"...), en/fr khong con tieng Viet;
  - khong co E-OCR-02 trong canh bao.
fix45 (D5) --rounds N: moi PDF x che do chay N lan LIEN TIEP (tuan tu, khong
song song). Moi lan phai DAT nhu tren VA ket qua phai GIONG HET nhau giua cac
lan: coverage_pct, so doan da dich (stats.translated + cache_hit), so doan
chua dich, avg_ocr_conf, danh sach ma canh bao E-XXX-NN (sap xep). Khac nhau
-> FAIL "KHONG NHAT QUAN" kem bang so sanh tung lan.
fix45 --cpu-limit K: ghim exe (va moi tien trinh con - Windows/Linux deu ke
thua affinity) vao K CPU logic dau tien, gan may van phong cu (2 nhan/4
luong). Windows: SetProcessAffinityMask qua ctypes ngay sau khi tao tien
trinh; Linux: os.sched_setaffinity. Chi gioi han so nhan, KHONG gia lap toc
do xung nhip (CPU runner van nhanh hon CPU 2 nhan doi cu).
Mang that tu runner CI co the bi Google 429: khi do normal van phai dat nho
offline (dung nhu may user; N4: online chi con Google) - script in ro nha cung cap da dung.
"""

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys

UNACCENTED_VI = re.compile(
    r"\b(CAN HIEU CHINH|XUAT SAC|TOT|tra ve y nguyen|ban goc|chua dich|Doan chua dich|"
    r"Trang loi|Do bao phu|Canh bao|nha cung cap|dich lai)\b"
)
VI_CHARS = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệịỉọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)


CODE_RE = re.compile(r"\bE-[A-Z]+-\d+\b")


def _limit_cpu(proc, k):
    """Ghim tien trinh vao k CPU logic dau tien. Tra chuoi mo ta."""
    if not k:
        return ""
    mask = (1 << int(k)) - 1
    try:
        if os.name == "nt":
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.restype = ctypes.c_void_p
            # PROCESS_SET_INFORMATION | PROCESS_QUERY_INFORMATION
            h = k32.OpenProcess(0x0200 | 0x0400, False, proc.pid)
            if not h:
                return f"cpu-limit loi OpenProcess {ctypes.get_last_error()}"
            ok = k32.SetProcessAffinityMask(ctypes.c_void_p(h), ctypes.c_size_t(mask))
            k32.CloseHandle(ctypes.c_void_p(h))
            return f"affinity=0x{mask:x}" if ok else f"cpu-limit loi {ctypes.get_last_error()}"
        os.sched_setaffinity(proc.pid, set(range(int(k))))
        return f"affinity={sorted(os.sched_getaffinity(proc.pid))}"
    except Exception as exc:  # noqa
        return f"cpu-limit loi {exc}"


def run_mode(exe, pdf, out, mode, src, cpu_limit=0):
    cmd = [exe, "--e2e-selftest", pdf, out, "--src", src, "--dst", "vi"]
    env = dict(os.environ)
    if mode == "stale":
        cmd.append("--stale-cooldown")
    if mode == "offline":
        # realfix B2: --offline = chan mang o muc socket TRONG exe (e2e_selftest
        # _NetGuard: moi ket noi/phan giai ten ra ngoai bi chan truoc khi gui);
        # van giu proxy chet (lop thu 2, giong may mat mang).
        cmd.append("--offline")
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env[k] = "http://127.0.0.1:9"
        env["NO_PROXY"] = ""
    if os.path.isfile(out):
        os.remove(out)  # khong bao gio doc nham JSON cu cua lan truoc
    proc = subprocess.Popen(
        cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    lim = _limit_cpu(proc, cpu_limit)
    try:
        rc = proc.wait(timeout=1800)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return None, "timeout 1800 s"
    lim = f", {lim}" if lim else ""
    if not os.path.isfile(out):
        return None, f"exe rc={rc}, khong ghi JSON{lim}"
    with open(out, encoding="utf-8") as f:
        return json.load(f), f"rc={rc}{lim}"


def signature(d):
    """Cac gia tri phai GIONG HET giua cac lan chay (--rounds)."""
    rep = d.get("report") or {}
    st = d.get("stats") or {}
    codes = set()
    for w in rep.get("warnings") or []:
        codes.update(CODE_RE.findall(str(w)))
    for p in d.get("pages") or []:
        for w in p.get("warnings") or []:
            codes.update(CODE_RE.findall(str(w)))
        codes.update(CODE_RE.findall(str(p.get("translate_error") or "")))
    return {
        "ok": bool(d.get("ok")),
        "coverage_pct": rep.get("coverage_pct"),
        "translated": int(st.get("translated") or 0) + int(st.get("cache_hit") or 0),
        "untranslated": rep.get("untranslated_paragraphs"),
        "avg_ocr_conf": rep.get("avg_ocr_conf"),
        "warning_codes": sorted(codes),
    }


def compare_rounds(sigs):
    """sigs: list[(round_no, dict|None)]. Tra danh sach dong loi (rong = nhat quan)."""
    if len(sigs) < 2:
        return []
    fails = []
    missing = [r for r, s in sigs if s is None]
    if missing and len(missing) < len(sigs):
        fails.append(f"lan {missing} khong co ket qua trong khi lan khac co")
    have = [(r, s) for r, s in sigs if s is not None]
    if not have:
        return fails
    for key in have[0][1]:
        vals = [(r, s[key]) for r, s in have]
        if len({json.dumps(v, sort_keys=True) for _r, v in vals}) > 1:
            fails.append(
                f"{key} khac nhau giua cac lan: " + "; ".join(f"lan {r}={v}" for r, v in vals)
            )
    return fails


def offline_engines(d):
    """fix45 final S1: {engine_that: so_khoi} cua lop dich offline (vinai /
    m2m100 / opus-argos / none=giu ten rieng khong qua mo hinh). Exe cu khong
    ghi -> None."""
    st = d.get("stats") or {}
    oe = st.get("offline_engines")
    return dict(oe) if isinstance(oe, dict) else None


GOOGLE_BLOCKED = re.compile(r"Google tạm chặn|E-NET-01|unreachable|ProxyError|HTTP 429|google\.com/sorry", re.I)


def google_blocked(d):
    """TRIAGE3: runner CI bi Google chan (429/sorry) hoac khong toi duoc - giong buoc [8]."""
    errs = (d.get("stats") or {}).get("errors") or []
    return any(GOOGLE_BLOCKED.search(str(e)) for e in errs)


def real_offline_engines(d):
    """Engine offline THAT (bo 'none' = chi thuat ngu/bang tu, khong nap mo hinh)."""
    oe = offline_engines(d) or {}
    return {k: v for k, v in oe.items() if k and k != "none" and v}


def judge(d, mode, vi_cov, expect_engine=None, require_model=False):
    fails = []
    if not d.get("ok"):
        return [f"exe loi: {d.get('error')}"]
    # fix45 final S1 (realpc2: bao cao ghi "argos" trong khi may chi co VinAI):
    # --expect-offline-engine vinai -> moi khoi dich offline PHAI ghi engine that
    # va phai co engine do (chung minh VinAI duoc dung that tren may).
    n_off = int((d.get("stats") or {}).get("offline") or 0)
    if expect_engine and n_off:
        oe = offline_engines(d)
        if oe is None:
            fails.append("exe khong ghi stats.offline_engines (exe cu?) - khong chung minh duoc engine offline")
        elif not any(expect_engine in k.split("+") or expect_engine in k.split(",") for k in oe):
            fails.append(f"engine offline that {oe} khong co '{expect_engine}'")
    # realfix B (D10) / B2: e2e KHONG BAO GIO mo cua so Google; offline phai
    # that su chan mang trong exe (exe cu bo qua --offline -> bao loi, khong qua).
    if d.get("browser_disabled") is not True:
        fails.append(f"exe khong tat duong trinh duyet (browser_disabled={d.get('browser_disabled')!r})")
    if mode == "offline" and d.get("mode_offline_guard") is not True:
        fails.append("che do offline: exe khong bat chan mang --offline (mode_offline_guard khong phai True)")
    rep = d.get("report") or {}
    cov = float(rep.get("coverage_pct") or 0)
    unt = int(rep.get("untranslated_paragraphs") or 0)
    # TRIAGE4 (wintest #6, 1.pdf): coverage la ti le KY TU (quality.py: trans
    # len / orig len), KHONG phai ti le khoi da dich. Ban dich tieng Viet co
    # the NGAN HON goc tieng Anh (1.pdf: 139/149 ky tu = 93.3%) du moi khoi da
    # dich xong (stats.translated=5, untranslated=0, failed_paras=None).
    # -> coverage < 100 KHONG co nghia la co khoi chua dich. Chi khi that su
    # co khoi loi/chua dich moi doi danh dau loi + hua tu dich lai.
    n_tr = int((d.get("stats") or {}).get("translated") or 0)
    n_failed = sum(int(p.get("failed_paras") or 0) for p in d.get("pages") or [])
    has_failure = unt > 0 or n_failed > 0
    for p in d.get("pages") or []:
        if p.get("ocr_degraded"):
            fails.append(
                f"trang {p['page_no'] + 1}: {p['ocr_degraded']} lop OCR loi ({p.get('ocr_layer_error')})"
            )
        if any("E-OCR-02" in str(w) for w in p.get("warnings") or []):
            fails.append(f"trang {p['page_no'] + 1}: co E-OCR-02")
        if any("E-UNK-99" in str(w) for w in p.get("warnings") or []):
            fails.append(f"trang {p['page_no'] + 1}: loi chua phan loai E-UNK-99")
    need = 100.0 if mode != "offline" else 1.0
    if vi_cov is not None and mode != "offline":
        need = min(need, vi_cov)
    blocked = mode != "offline" and google_blocked(d)
    d["_google_blocked"] = blocked
    if blocked:
        # TRIAGE3: Google chan runner (khong nguoi tick xac minh) - 100% KHONG the dat dung
        # thiet ke: che do (2) dich offline phan dich duoc, doan bo kiem offline loai giu
        # NGUYEN ban goc + dem + tu dich lai khi Google tro lai. Kiem CHAT thay the:
        need = 1.0
        if not real_offline_engines(d) and require_model:
            fails.append("Google bi chan nhung KHONG doan nao dich bang mo hinh offline that "
                         f"(engine {offline_engines(d)}) - mo hinh khong nap duoc?")
        if cov < 100 and has_failure:
            pages_err = [p for p in d.get("pages") or [] if p.get("failed_paras")]
            if not pages_err or not all(p.get("translate_error") for p in pages_err):
                fails.append("doan chua dich khong duoc danh dau loi/tu dich lai (translate_error)")
            if "tự động dịch lại" not in str(rep.get("next_action") or ""):
                fails.append(f"bao cao khong hua tu dich lai: next_action={rep.get('next_action')!r}")
    if mode == "offline" and require_model and not real_offline_engines(d):
        fails.append(f"che do offline: khong doan nao dich bang mo hinh that (engine {offline_engines(d)}) "
                     "- mo hinh o <thu muc exe>\\offline_models khong nap duoc")
    if cov < need:
        fails.append(f"coverage {cov}% < {need}%")
    # TRIAGE4: "mau thuan" cu (coverage < 100 ma chua-dich = 0) sai tien de nhu
    # tren: ban dich ngan hon van cho coverage < 100 du moi khoi da dich xong.
    # Chi con la mau thuan THAT khi KHONG khoi nao duoc dem la da dich, khong
    # khoi loi nao, ma trang van co chu goc (vd khoi bi mat khoi so sach ma
    # khong dem vao dau) - truong hop nay giu nguyen bao loi. Khoi bi mat
    # rieng le trong khi cac khoi khac dich xong van duoc bat bang
    # untranslated/failed_paras + canh bao net chu chua doc (ocr_ink_unread).
    if cov < 100 and unt == 0 and n_failed == 0 and n_tr == 0:
        if any((p.get("orig") or "").strip() for p in d.get("pages") or []):
            fails.append(f"bao cao mau thuan: coverage {cov}% nhung khong co khoi nao duoc dem la da dich "
                         f"(translated=0) ma trang van co chu goc")
    texts = d.get("report_text") or {}
    m = UNACCENTED_VI.findall(texts.get("vi", ""))
    if m:
        fails.append(f"bao cao vi con chu khong dau: {sorted(set(m))}")
    for lg in ("en", "fr"):
        # Cac dong co dinh cua bao cao (truoc phan canh bao chi tiet - canh
        # bao chi tiet cua tung trang van sinh bang tieng Viet nhu v1.6.6).
        body = re.split(
            r"\n(?:Detailed warnings:|Avertissements détaillés :)", texts.get(lg) or ""
        )[0]
        if VI_CHARS.search(body):
            fails.append(f"bao cao {lg} con tieng Viet: {body[:120]!r}")
    return fails


def _utf8_console():
    """fix45: runner Windows (en-US) co stdout = cp1252 -> in chu Viet (loi
    provider, 'Cua so ... da bi dong') se UnicodeEncodeError lam script chet.
    Chi doi stdout/stderr cua SCRIPT nay, khong doi moi truong cua exe (exe
    van chay voi cp1252 nhu may user)."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass


def main():
    _utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--out-dir", default="ci_e2e")
    ap.add_argument("--src", default="auto")
    ap.add_argument("--modes", default="normal,stale,offline")
    ap.add_argument("--vi-baseline", default="")
    ap.add_argument("--rounds", type=int, default=1, help="so lan chay moi PDF x che do (tuan tu)")
    ap.add_argument("--cpu-limit", type=int, default=0, help="ghim exe vao K CPU logic (0 = khong)")
    ap.add_argument("--require-offline-model", action="store_true",
                    help="TRIAGE3: offline / Google-bi-chan phai co doan dich bang mo hinh that")
    ap.add_argument(
        "--expect-offline-engine",
        default="",
        help="vd vinai: khoi dich offline phai do engine nay dich (stats.offline_engines)",
    )
    a = ap.parse_args()
    a.rounds = max(1, a.rounds)
    os.makedirs(a.out_dir, exist_ok=True)
    base = {}
    if a.vi_baseline and os.path.isfile(a.vi_baseline):
        with open(a.vi_baseline, encoding="utf-8") as f:
            base = json.load(f)
    bad = 0
    incons = 0
    for pdf in a.pdfs:
        name = os.path.splitext(os.path.basename(pdf))[0]
        for mode in a.modes.split(","):
            sigs = []
            for rnd in range(1, a.rounds + 1):
                tag = f"{name} {mode}" + (f" lan {rnd}/{a.rounds}" if a.rounds > 1 else "")
                suffix = f".r{rnd}" if a.rounds > 1 else ""
                out = os.path.abspath(os.path.join(a.out_dir, f"{name}.{mode}{suffix}.json"))
                d, info = run_mode(a.exe, os.path.abspath(pdf), out, mode, a.src, a.cpu_limit)
                if d is None:
                    print(f"[FAIL] {tag}: {info}")
                    bad += 1
                    sigs.append((rnd, None))
                    continue
                sigs.append((rnd, signature(d)))
                fails = judge(d, mode, base.get(name), a.expect_offline_engine or None,
                              a.require_offline_model)
                rep = d.get("report") or {}
                st = d.get("stats") or {}
                gb = " GOOGLE-CHAN-RUNNER (dung thiet ke, kiem thay the)" if d.get("_google_blocked") else ""
                print(
                    f"[{'FAIL' if fails else 'OK'}{gb}] {tag}: coverage {rep.get('coverage_pct')}% "
                    f"chua dich {rep.get('untranslated_paragraphs')} conf {rep.get('avg_ocr_conf')} "
                    f"provider cuoi {d.get('last_provider')} offline {st.get('offline')} "
                    f"engine offline {offline_engines(d)} "
                    f"ma canh bao {sigs[-1][1]['warning_codes']} "
                    f"{d.get('seconds')} s ({info})"
                )
                for f_ in fails:
                    print("    -", f_)
                for e in (st.get("errors") or [])[-5:]:
                    print("    . loi provider:", str(e)[:160])
                bad += bool(fails)
                sys.stdout.flush()
            if a.rounds > 1:
                diff = compare_rounds(sigs)
                if diff:
                    incons += 1
                    print(f"[FAIL] KHONG NHAT QUAN {name} {mode} qua {a.rounds} lan:")
                    for f_ in diff:
                        print("    -", f_)
                else:
                    print(f"[OK] nhat quan {name} {mode}: {a.rounds}/{a.rounds} lan giong het")
                sys.stdout.flush()
    msg = []
    if bad:
        msg.append(f"{bad} lan chay KHONG DAT")
    if incons:
        msg.append(f"{incons} truong hop KHONG NHAT QUAN giua {a.rounds} lan")
    print("KET QUA:", "DAT" if not msg else "; ".join(msg))
    return 1 if (bad or incons) else 0


if __name__ == "__main__":
    sys.exit(main())
