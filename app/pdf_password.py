"""PDF co MAT KHAU MO (user password) - HARDEN G3 (v1.6.7).

Truoc day: PDF co mat khau mo bi tu choi thang ("PDF bi khoa bang mat khau").
Gio:

- ``unlock(path)`` hoi mat khau qua ``prompter`` (GUI dang ky bang
  ``set_prompter``; hop thoai che ky tu), authenticate CUC BO bang PyMuPDF, toi
  da ``MAX_ATTEMPTS`` (3) lan; sai 3 lan / bam Huy -> ``PdfPasswordError`` (lop
  con cua PDFError) de dot bo qua RIENG file nay, file khac van chay.
- Mat khau CHI nam trong RAM cua phien (``_ENTRIES``): KHONG ghi dia, KHONG
  ghi log, KHONG dua vao opts (opts duoc luu vao PendingUpgrades /
  paused_job.json), KHONG dua vao chuoi loi. Tat app -> mat; nang cap N3 sau
  khi mo lai app se HOI LAI mat khau (an toan hon giu tren dia).
- Sau khi mo khoa, ``fitz.open(path)`` o BAT KY dau trong app (pdf_tools
  render trang, kiem suc khoe file, xuat song ngu, kiem chung sau xuat...) tra
  ve ban DA GIAI MA trong RAM (``install_open_hook``). Ly do dung ban giai ma
  thay vi tai lieu da authenticate: do that tren PyMuPDF 2.1 / MuPDF 1.28.6
  (HARDEN/logs/g3_needs_pass_bug.log): doc ``doc.needs_pass`` SAU KHI
  authenticate lam hong khoa giai ma -> get_text() rong ("aes padding out of
  range") -> ban dich RONG im lang. Ma cu kiem ``if doc.needs_pass`` o 5 noi.
- Ban dich xuat ra GIU MAT KHAU (mac dinh): ``protect_output`` ma hoa AES-256
  cung mat khau mo, giu quyen (/P) cua file goc; kiem lai (mo + so trang + chu
  tung trang) truoc khi thay file. Chi xuat KHONG mat khau khi user chon
  (``output_plain`` tu hop thoai).
- PDF chi co mat khau CHU (owner, han che in/copy - mo khong can mat khau):
  khong dung toi, mo nhu cu.
"""

import os
import re
import secrets
import threading

MAX_ATTEMPTS = 3

_LOCK = threading.Lock()
_ENTRIES = {}  # key -> _Entry (RAM phien, khong bao gio ghi dia)
_PROMPTER = None
_ORIG_OPEN = None


from .pdf_tools import PDFError  # noqa: E402 - pdf_tools chi nap lazy_mod (khong vong)


class PdfPasswordError(PDFError):
    """PDF can mat khau ma khong mo duoc (huy / sai 3 lan / khong hoi duoc /
    khong ma hoa lai duoc ban dich). La PDFError: moi noi dang bat PDFError van
    bat duoc. ``reason``: cancelled | wrong | decrypt_failed | protect_failed.
    Chuoi loi KHONG BAO GIO chua mat khau."""

    def __init__(self, message, path="", reason=""):
        super().__init__(message)
        self.path = path
        self.reason = reason


class _Entry:
    __slots__ = ("password", "stat", "plain", "rc", "perm", "owner_pw", "output_plain")

    def __init__(self, password, rc, perm, output_plain):
        self.password = password
        self.rc = rc
        self.perm = perm
        self.output_plain = bool(output_plain)
        # Mat khau chu cho ban dich (giu han che quyen cua file goc): user nhap
        # mat khau CHU -> dung lai; nhap mat khau MO -> ngau nhien (khong luu).
        self.owner_pw = password if (rc & 4) else secrets.token_urlsafe(24)
        self.stat = None
        self.plain = None

    def __repr__(self):  # khong bao gio lo mat khau qua repr/log
        return f"<pdf_password entry rc={self.rc} plain={'yes' if self.plain else 'no'}>"


def _fitz():
    try:
        import pymupdf as fz
    except ImportError:  # pragma: no cover
        import fitz as fz
    return fz


def _key(path):
    try:
        return os.path.normcase(os.path.abspath(os.fspath(path)))
    except Exception:  # noqa: BLE001
        return None


def _stat(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _long(fn):
    """HARDEN G4: duong dan nguon > 259 tren Windows chua bat LongPathsEnabled
    -> tien to \\\\?\\ (MuPDF goi _wfopen -> CreateFileW nhan tien to)."""
    try:
        from . import longpath

        if longpath.IS_WIN and longpath.would_fail(fn):
            return longpath.extended(fn)
    except Exception:  # noqa: BLE001
        pass
    return fn


def _raw_open(*a, **kw):
    if len(a) == 1 and not kw and isinstance(a[0], (str, os.PathLike)):
        a = (_long(os.fspath(a[0])),)
    return (_ORIG_OPEN or _fitz().open)(*a, **kw)


def set_prompter(cb):
    """GUI dang ky ham hoi mat khau: ``cb(path, attempt, max_attempts, wrong)``
    -> ``None`` (Huy) | ``"mat khau"`` | ``("mat khau", output_plain_bool)``.
    Duoc goi tu LUONG NEN - GUI tu chuyen sang luong Tk."""
    global _PROMPTER
    _PROMPTER = cb


def get_prompter():
    return _PROMPTER


def _msg(key, path, **kw):
    from .warn_i18n import wmsg

    return wmsg(key, f=os.path.basename(str(path)), **kw)


def _read_perm(doc):
    try:
        t = doc.xref_get_key(-1, "Encrypt")
        if t[0] == "xref":
            t = ("dict", doc.xref_object(int(t[1].split()[0]), compressed=True))
        m = re.search(r"/P\s*(-?\d+)", t[1] or "")
        if m:
            return int(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    try:
        return int(doc.permissions)
    except Exception:  # noqa: BLE001
        return -4


def _decrypt_bytes(path, password):
    """Mo + authenticate + tra (rc, perm, bytes da giai ma) | (0, None, None).
    KHONG doc doc.needs_pass sau authenticate (loi PyMuPDF, xem dau file)."""
    fz = _fitz()
    doc = _raw_open(path)
    try:
        rc = doc.authenticate(password)
        if not rc:
            return 0, None, None
        perm = _read_perm(doc)
        n = len(doc)
        data = doc.tobytes(encryption=fz.PDF_ENCRYPT_NONE)
        sample = [doc[i].get_text("text") for i in range(min(n, 3))]
    finally:
        doc.close()
    chk = _raw_open("pdf", data)
    try:
        ok = len(chk) == n and [chk[i].get_text("text") for i in range(min(n, 3))] == sample
    finally:
        chk.close()
    if not ok:
        raise PdfPasswordError(_msg("pdf_pw_decrypt_failed", path), path, "decrypt_failed")
    return rc, perm, data


def needs_password(path):
    """True neu file can mat khau MO (owner-only -> False). Khong raise."""
    try:
        doc = _raw_open(path)
    except Exception:  # noqa: BLE001
        return False
    try:
        return bool(doc.needs_pass)
    except Exception:  # noqa: BLE001
        return False
    finally:
        doc.close()


def is_unlocked(path):
    k = _key(path)
    with _LOCK:
        return k in _ENTRIES


def unlock(path, prompter=None):
    """Mo khoa ``path`` neu can mat khau mo. Tra ve:
    - ``"plain"``: file khong can mat khau (hoac chi co mat khau chu) - khong lam gi;
    - ``"unlocked"``: da mo khoa (hoac da mo khoa tu truoc trong phien);
    - ``"no_prompt"``: can mat khau nhung khong co ham hoi (script/handoff) ->
      giu hanh vi cu (lop goi tu bao "PDF bi khoa bang mat khau").
    Huy / sai ``MAX_ATTEMPTS`` lan -> raise PdfPasswordError."""
    install_open_hook()
    k = _key(path)
    with _LOCK:
        e = _ENTRIES.get(k)
    if e is not None and e.stat == _stat(path):
        return "unlocked"
    if not needs_password(path):
        return "plain"
    cb = prompter or _PROMPTER
    if e is not None:  # file doi tren dia: thu lai mat khau cu (RAM) truoc
        rc, perm, data = _decrypt_bytes(path, e.password)
        if rc:
            _store(k, path, e.password, rc, perm, data, e.output_plain)
            return "unlocked"
    if cb is None:
        return "no_prompt"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        ans = cb(path, attempt, MAX_ATTEMPTS, attempt > 1)
        if ans is None:
            raise PdfPasswordError(_msg("pdf_pw_cancelled", path), path, "cancelled")
        pw, plain = (ans if isinstance(ans, tuple) else (ans, False))
        if not isinstance(pw, str) or pw == "":
            continue
        rc, perm, data = _decrypt_bytes(path, pw)
        if rc:
            _store(k, path, pw, rc, perm, data, plain)
            return "unlocked"
        pw = None  # noqa: F841 - khong giu mat khau sai
    raise PdfPasswordError(_msg("pdf_pw_wrong", path, n=MAX_ATTEMPTS), path, "wrong")


def _store(k, path, pw, rc, perm, data, plain):
    e = _Entry(pw, rc, perm, plain)
    e.stat = _stat(path)
    e.plain = data
    with _LOCK:
        _ENTRIES[k] = e


def register_derived(dst_path, src_path):
    """File app vua xuat tu ``src_path`` (da ma hoa cung mat khau) -> mo lai
    trong phien (xuat song ngu, nang cap N3) khong phai hoi lai."""
    ks, kd = _key(src_path), _key(dst_path)
    with _LOCK:
        e = _ENTRIES.get(ks)
        if e is None or e.output_plain:
            return False
        d = _Entry(e.password, e.rc, e.perm, False)
        d.owner_pw = e.owner_pw
        d.stat = None  # giai ma lan dau mo (lazy)
        _ENTRIES[kd] = d
    return True


def forget(path):
    with _LOCK:
        _ENTRIES.pop(_key(path), None)


def forget_all():
    with _LOCK:
        _ENTRIES.clear()


def output_policy(src_path):
    """"none" (goc khong co mat khau mo) | "keep" (xuat co mat khau) | "plain"."""
    with _LOCK:
        e = _ENTRIES.get(_key(src_path))
    if e is None:
        return "none"
    return "plain" if e.output_plain else "keep"


def protect_output(path, src_path):
    """Ma hoa file vua xuat ``path`` bang mat khau cua ``src_path`` (AES-256,
    giu /P cua goc), KIEM LAI roi thay the. Tra ve "none"/"plain"/"protected".
    Ma hoa/kiem that bai (ca AES-256 x2 va AES-128) -> XOA file chua ma hoa va
    raise PdfPasswordError (khong bao gio de lai ban dich KHONG mat khau khi
    user khong dong y)."""
    with _LOCK:
        e = _ENTRIES.get(_key(src_path))
    if e is None:
        return "none"
    if e.output_plain:
        return "plain"
    fz = _fitz()
    tmp = path + ".enc.tmp"
    src = _raw_open(path)
    try:
        if src.needs_pass:  # da ma hoa tu truoc (vd ban song ngu cu) - khong dung
            return "protected"
        n = len(src)
        texts = [src[i].get_text("text") for i in range(n)]
        for algo in (fz.PDF_ENCRYPT_AES_256, fz.PDF_ENCRYPT_AES_256, fz.PDF_ENCRYPT_AES_128):
            try:
                src.save(tmp, encryption=algo, user_pw=e.password, owner_pw=e.owner_pw,
                         permissions=e.perm, garbage=1)
                chk = _raw_open(tmp)
                try:
                    ok = bool(chk.authenticate(e.password)) and len(chk) == n and all(
                        chk[i].get_text("text") == texts[i] for i in range(n)
                    )
                finally:
                    chk.close()
                if ok:
                    break
            except Exception:  # noqa: BLE001
                ok = False
        else:
            ok = False
    finally:
        src.close()
    if not ok:
        for p in (tmp, path):
            try:
                os.remove(p)
            except OSError:
                pass
        raise PdfPasswordError(_msg("pdf_pw_protect_failed", src_path), src_path, "protect_failed")
    os.replace(tmp, path)
    return "protected"


def protect_report_outputs(report, src_path):
    """Sau ``_build_dual_pdf``: ban song ngu VUA xuat cua PDF co mat khau ->
    khoa cung mat khau; khong khoa duoc -> da xoa (protect_output) + ghi canh
    bao, ban mono van giao. Tra ve trang thai cua ban song ngu."""
    if output_policy(src_path) != "keep":
        return "none"
    bil = (report or {}).get("bilingual") or {}
    p = bil.get("path")
    if not p or bil.get("skipped") or not os.path.exists(p):
        return "none"
    try:
        return protect_output(p, src_path)
    except PdfPasswordError:
        from .warn_i18n import wmsg

        bil["path"] = None
        bil["error"] = "E-PDF-03"
        report.setdefault("warnings", []).append(wmsg("pdf_pw_dual_removed"))
        return "removed"


def _hooked_open(*args, **kwargs):
    """fitz.open(duong_dan) cho file DA MO KHOA trong phien -> ban giai ma
    (RAM). Moi dang goi khac (tai lieu moi, stream, filetype) -> nguyen ban."""
    fn = args[0] if len(args) == 1 else kwargs.get("filename") if not args else None
    if fn is not None and len(args) <= 1 and not kwargs.get("stream") and isinstance(fn, (str, os.PathLike)):
        k = _key(fn)
        with _LOCK:
            e = _ENTRIES.get(k) if k else None
        if e is not None:
            st = _stat(fn)
            data = e.plain if (e.plain is not None and e.stat == st) else None
            if data is None and st is not None:
                try:
                    rc, perm, data = _decrypt_bytes(fn, e.password)
                except Exception:  # noqa: BLE001
                    rc, data = 0, None
                if rc and data is not None:
                    with _LOCK:
                        e.plain, e.stat = data, st
                else:
                    data = None
            if data is not None:
                return _ORIG_OPEN("pdf", data)
        if len(args) == 1 and not kwargs:
            return _ORIG_OPEN(_long(os.fspath(fn)))
    return _ORIG_OPEN(*args, **kwargs)


def install_open_hook():
    """Cai 1 lan: pymupdf.open (+ module ``fitz`` cu neu da nap) -> _hooked_open."""
    global _ORIG_OPEN
    import sys

    fz = _fitz()
    if _ORIG_OPEN is None:
        cur = fz.open
        _ORIG_OPEN = getattr(cur, "_harden_orig", cur)
    _hooked_open._harden_orig = _ORIG_OPEN
    for name in ("pymupdf", "fitz"):
        m = sys.modules.get(name)
        if m is not None and getattr(m, "open", None) is not _hooked_open:
            try:
                m.open = _hooked_open
            except Exception:  # noqa: BLE001
                pass
    return True
