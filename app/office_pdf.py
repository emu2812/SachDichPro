"""v1.6.8.1 (R0): file Office da dich (.docx/.xlsx/.pptx) -> xuat THEM 1 ban PDF bang chinh
Word / Excel / PowerPoint dang cai tren may (ExportAsFixedFormat / SaveAs PDF qua COM).

Nguoi dung 2026-12-07 09:28 "Ảnh vs tất cả các cái khác xuất pdf và chính nó": file Office ra
CUNG dinh dang (nhu cu) + them PDF. Hieu ro truoc (v1681/UNDERSTAND.md muc "OFFICE -> PDF"):
  * PDF do Office ve -> giong het file khi mo bang Office (font, xuong dong, ngat trang that);
    app KHONG tu ve lai (se lech). Khong co Office -> KHONG co PDF (khong co cach tu do nao ve
    dung Word); bao 1 dong ro rang, dot dich KHONG loi, file Office van giao.
  * Chay bang PowerShell an (khong can goi them thu vien vao ban dong goi): tao 1 phien Office
    RIENG, an (Visible=false, tat hop thoai, tat macro), mo file CHI DOC, xuat, dong, thoat.
    PowerPoint chi co 1 phien tren may: neu user DANG mo PowerPoint thi dung chung nhung KHONG
    thoat / khong giet (chi dong dung file cua app).
  * Het thoi gian -> chi giet DUNG tien trinh Office app vua tao (PID ghi ra file khi tao; PID co
    tu truoc thi khong bao gio giet) + tien trinh PowerShell cua app.
  * Ghi vao file tam canh dich roi doi ten; KHONG BAO GIO ghi de file da co (ten (2), (3)...),
    tru khi nguoi goi truyen overwrite=True (nang cap online ghi lai dung PDF app da xuat).
  * Kiem PDF ra: bat dau "%PDF", mo duoc, >= 1 trang; khong dat -> xoa, bao loi.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import uuid

TIMEOUT_S = 240
_PROGID = {".docx": "Word.Application", ".xlsx": "Excel.Application", ".pptx": "PowerPoint.Application"}
_PROC = {".docx": "WINWORD", ".xlsx": "EXCEL", ".pptx": "POWERPNT"}

_PS = r"""
param([string]$kind, [string]$src, [string]$dst, [string]$pidfile, [string]$notesdst = "")
$ErrorActionPreference = 'Stop'
$procName = @{ docx = 'WINWORD'; xlsx = 'EXCEL'; pptx = 'POWERPNT' }[$kind]
$before = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null; $own = $true
function Mark() {
  $after = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $new = @($after | Where-Object { $before -notcontains $_ })
  if ($new.Count -eq 1) { [string]$new[0] | Out-File -Encoding ascii $pidfile }
}
try {
  if ($kind -eq 'docx') {
    $app = New-Object -ComObject Word.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = 0
    try { $app.AutomationSecurity = 3 } catch {}
    $d = $app.Documents.Open($src, $false, $true, $false)
    if ($env:SD_OPDF_TEST_STALL) { Start-Sleep -Seconds 90 }  # chi bo test (kiem duong het thoi gian)
    $d.ExportAsFixedFormat($dst, 17)
    $d.Close([ref]0)
  } elseif ($kind -eq 'xlsx') {
    $app = New-Object -ComObject Excel.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = $false
    try { $app.AutomationSecurity = 3 } catch {}
    $b = $app.Workbooks.Open($src, 0, $true)
    # 1.6.8.2: moi trang tinh vua 1 trang NGANG (khong cat cot), chieu doc tu nhieu trang. Chi trong bo nho
    # (file mo CHI DOC, khong luu) -> file Excel dich khong doi.
    try { $app.PrintCommunication = $false } catch {}
    foreach ($ws in $b.Worksheets) {
      try { $ws.PageSetup.Zoom = $false; $ws.PageSetup.FitToPagesWide = 1; $ws.PageSetup.FitToPagesTall = $false } catch {}
    }
    try { $app.PrintCommunication = $true } catch {}
    # 1.6.8.2 (muc 14): PDF phai DU noi dung da dich -> hien ca trang tinh / trang bieu do AN (chi trong bo nho), bo
    # qua vung in (IgnorePrintAreas) de khong cat o nao; trang tinh ban dich chu-trong-anh cua app da hien san.
    foreach ($sh in @($b.Sheets)) { try { if ($sh.Visible -ne -1) { $sh.Visible = -1 } } catch {} }
    $b.ExportAsFixedFormat(0, $dst, 0, $true, $true)
    $b.Close($false)
  } else {
    $own = ($before.Count -eq 0)
    $app = New-Object -ComObject PowerPoint.Application
    if ($own) { Mark }
    try { $app.AutomationSecurity = 3 } catch {}
    $p = $app.Presentations.Open($src, -1, 0, 0)
    $p.SaveAs($dst, 32)
    # 1.6.8.2: trang chieu co ban dich chu-trong-anh nam o GHI CHU -> Python (_add_notes_pages) chen trang ghi chu.
    $p.Close()
    # user vua mo PowerPoint trong luc xuat (phien do la cua minh) -> KHONG thoat (khong dong file cua user)
    try { if ($own -and $app.Presentations.Count -gt 0) { $own = $false } } catch {}
  }
  'SD_OK'
} catch {
  'SD_ERR ' + $_.Exception.GetType().Name
  exit 3
} finally {
  if ($app -ne $null -and $own) { try { $app.Quit() } catch {} }
  if ($app -ne $null) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
}
"""


# ------------------------------------------------------------------ 1.6.8.2 B6: nhan file .doc / .xls / .ppt (dinh dang cu)
# python-docx / openpyxl / python-pptx chi doc dinh dang MOI. File cu -> doi sang .docx/.xlsx/.pptx bang CHINH Office tren
# may (SaveAs, phien RIENG an nhu xuat PDF o tren; mo CHI DOC, mat khau gia de file co mat khau bao loi ngay thay vi hien
# hop thoai), roi dich nhu file moi. File dich ra dang MOI (cung ho: Word/Excel/PowerPoint) - R0. Khong co Office ->
# khong doi duoc -> 1 dong ly do, khong dich file do (khong bao gio hong ca dot).
LEGACY_EXTS = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}
_LEGACY_PROGID = {".doc": "Word.Application", ".xls": "Excel.Application", ".ppt": "PowerPoint.Application"}

_PS_CONV = r"""
param([string]$kind, [string]$src, [string]$dst, [string]$pidfile)
$ErrorActionPreference = 'Stop'
$procName = @{ doc = 'WINWORD'; xls = 'EXCEL'; ppt = 'POWERPNT' }[$kind]
$before = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null; $own = $true
function Mark() {
  $after = @(Get-Process -Name $procName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $new = @($after | Where-Object { $before -notcontains $_ })
  if ($new.Count -eq 1) { [string]$new[0] | Out-File -Encoding ascii $pidfile }
}
try {
  if ($kind -eq 'doc') {
    $app = New-Object -ComObject Word.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = 0
    try { $app.AutomationSecurity = 3 } catch {}
    $d = $app.Documents.Open($src, $false, $true, $false, 'sd-no-password')
    $d.SaveAs2($dst, 16)
    $d.Close([ref]0)
  } elseif ($kind -eq 'xls') {
    $app = New-Object -ComObject Excel.Application; Mark
    $app.Visible = $false; $app.DisplayAlerts = $false
    try { $app.AutomationSecurity = 3 } catch {}
    $b = $app.Workbooks.Open($src, 0, $true, [Type]::Missing, 'sd-no-password')
    $b.SaveAs($dst, 51)
    $b.Close($false)
  } else {
    $own = ($before.Count -eq 0)
    $app = New-Object -ComObject PowerPoint.Application
    if ($own) { Mark }
    try { $app.AutomationSecurity = 3 } catch {}
    $p = $app.Presentations.Open($src + '::sd-no-password', -1, 0, 0)
    $p.SaveAs($dst, 24)
    $p.Close()
    try { if ($own -and $app.Presentations.Count -gt 0) { $own = $false } } catch {}
  }
  'SD_OK'
} catch {
  'SD_ERR ' + $_.Exception.GetType().Name
  exit 3
} finally {
  if ($app -ne $null -and $own) { try { $app.Quit() } catch {} }
  if ($app -ne $null) { try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {} }
}
"""


def is_legacy(path) -> bool:
    return os.path.splitext(str(path or ""))[1].lower() in LEGACY_EXTS


def legacy_target_ext(path):
    """.doc -> .docx, .xls -> .xlsx, .ppt -> .pptx; khac -> chinh duoi do."""
    e = os.path.splitext(str(path or ""))[1].lower()
    return LEGACY_EXTS.get(e, e)


def _legacy_installed(ext) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, _LEGACY_PROGID[ext] + "\\CLSID"):
            return True
    except (OSError, KeyError):
        return False


def convert_legacy(src, work_dir, timeout=TIMEOUT_S):
    """Doi file Office cu sang dinh dang moi (trong work_dir). Tra (status, path_or_reason):
    ("ok", duong_file_moi) | ("no_office", "") | ("failed", ly_do) | ("unsupported", ""). Khong bao gio raise.
    Test (khong Office): bien SACHDICH_TEST_LEGACY_CONV = lenh python gia (duoc goi: <lenh> src dst)."""
    try:
        ext = os.path.splitext(str(src))[1].lower()
        if ext not in LEGACY_EXTS:
            return "unsupported", ""
        if not os.path.isfile(src):
            return "failed", "src_missing"
        os.makedirs(work_dir, exist_ok=True)
        dst = os.path.join(work_dir, "src" + LEGACY_EXTS[ext])
        fake = os.environ.get("SACHDICH_TEST_LEGACY_CONV")
        if fake:
            r = subprocess.run([sys.executable, fake, os.path.abspath(src), dst], capture_output=True, timeout=timeout)
            if r.returncode == 0 and os.path.isfile(dst):
                return "ok", dst
            return ("no_office", "") if r.returncode == 9 else ("failed", "rc=%d" % r.returncode)
        if sys.platform != "win32" or not _legacy_installed(ext):
            return "no_office", ""
        ps1 = os.path.join(work_dir, "c.ps1")
        pidf = os.path.join(work_dir, "pid.txt")
        with open(ps1, "w", encoding="utf-8-sig") as fh:
            fh.write(_PS_CONV)
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-WindowStyle", "Hidden", "-File", ps1, ext[1:], os.path.abspath(src), dst, pidf]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            out, _err = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            try:
                own = open(pidf, encoding="ascii").read().strip()
            except OSError:
                own = ""
            _kill(proc.pid)
            if own.isdigit():
                _kill(own)  # CHI phien Office app vua tao
            try:
                proc.communicate(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            rc, out = -1, b"timeout"
        text = (out or b"").decode("utf-8", "replace")
        if rc != 0 or "SD_OK" not in text or not os.path.isfile(dst):
            why = "timeout" if rc == -1 else (text.strip().splitlines()[-1][:80] if text.strip() else f"rc={rc}")
            return "failed", why
        import zipfile

        if not zipfile.is_zipfile(dst):
            return "failed", "not_ooxml"
        return "ok", dst
    except Exception as e:  # noqa: BLE001
        return "failed", type(e).__name__


def supported_ext(path) -> bool:
    return os.path.splitext(str(path or ""))[1].lower() in _PROGID


def office_installed(path) -> bool:
    """Office tuong ung (Word/Excel/PowerPoint) co dang ky COM tren may khong."""
    if sys.platform != "win32":
        return False
    prog = _PROGID.get(os.path.splitext(str(path))[1].lower())
    if not prog:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + "\\CLSID"):
            return True
    except OSError:
        return False


def _valid_pdf(p) -> bool:
    try:
        with open(p, "rb") as fh:
            if fh.read(5) != b"%PDF-":
                return False
        import fitz

        with fitz.open(p) as d:
            return d.page_count >= 1
    except Exception:  # noqa: BLE001
        return False


def _kill(pid):
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(pid))], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=30)
    except Exception:  # noqa: BLE001
        pass


NOTE_MARK = "[SachDich]"  # office._pptx_add_notes: ban dich chu trong anh ghi vao ghi chu trang chieu


def _app_note_slides(pptx_path):
    """[(thu tu trang trong PDF 0-based - chi trang chieu khong an, ghi chu)] cac trang chieu co ghi chu cua app."""
    try:
        from pptx import Presentation

        prs = Presentation(pptx_path)
        res, k = [], 0
        for sl in prs.slides:
            if sl._element.get("show") == "0":
                continue  # trang an: PDF khong in
            if sl.has_notes_slide:
                t = sl.notes_slide.notes_text_frame.text or ""
                if NOTE_MARK in t:
                    res.append((k, t))
            k += 1
        return res
    except Exception:  # noqa: BLE001
        return None  # khong doc duoc -> goi ham bao loi (khong giao PDF co the thieu)


def _add_notes_pages(pdf, notes):
    """1.6.8.2 (muc 13): PowerPoint "Lưu PDF" chi in trang chieu -> ban dich chu-trong-anh nam o GHI CHU se mat. Chen
    ngay SAU moi trang chieu do 1 trang cung kich thuoc: tieu de + toan bo ghi chu (nen vang = cho can soat). Lam bang
    PyMuPDF (ExportAsFixedFormat notes pages cua PowerPoint khong goi duoc qua PowerShell COM - do tren PC 12-07).
    True neu xong (moi ghi chu deu ghi du chu vao trang)."""
    import fitz

    try:
        from .exporter import ARIAL
    except Exception:  # noqa: BLE001
        ARIAL = None
    try:
        with fitz.open(pdf) as d:
            o = fitz.open()
            o.insert_pdf(d)
            n0 = d.page_count
        add = 0
        for k, text in sorted(notes):
            at = min(k + 1, n0) + add
            ref = o[min(at - 1, o.page_count - 1)].rect
            pg = o.new_page(pno=at, width=ref.width, height=ref.height)
            m = 36
            box = fitz.Rect(m, m + 34, ref.width - m, ref.height - m)
            pg.draw_rect(box, color=None, fill=(1, 1, 0.55))
            kw = {"fontname": "sdvi", "fontfile": ARIAL} if ARIAL else {"fontname": "helv"}
            pg.insert_textbox(fitz.Rect(m, m, ref.width - m, m + 30), f"Ghi chú trang chiếu {k + 1}", fontsize=16, **kw)
            body = text.replace(NOTE_MARK, "").strip()
            fs = 14.0
            while fs >= 5 and pg.insert_textbox(box + (6, 6, -6, -6), body, fontsize=fs, **kw) < 0:
                fs -= 1.5  # khong vua -> PyMuPDF khong ghi gi -> thu co nho hon
            if fs < 5:
                return False
            add += 1
        o.save(pdf + ".m", garbage=3, deflate=True)
        o.close()
        os.replace(pdf + ".m", pdf)
        return True
    except Exception:  # noqa: BLE001
        return False


def export_pdf(office_path, pdf_dst, timeout=TIMEOUT_S, overwrite=False):
    """Xuat PDF tu file Office bang Office tren may.
    Tra ve (status, path_or_reason): ("ok", duong_pdf) | ("no_office", "") | ("failed", ly_do)
    | ("unsupported", ""). Khong bao gio raise."""
    try:
        ext = os.path.splitext(str(office_path))[1].lower()
        if ext not in _PROGID or sys.platform != "win32":
            return "unsupported", ""
        if not office_installed(office_path):
            return "no_office", ""
        if not os.path.isfile(office_path):
            return "failed", "src_missing"
        dst_dir = os.path.dirname(os.path.abspath(pdf_dst)) or "."
        os.makedirs(dst_dir, exist_ok=True)
        tag = uuid.uuid4().hex[:10]
        tmp_pdf = os.path.join(dst_dir, f"~sdpdf_{tag}.pdf")
        work = tempfile.mkdtemp(prefix="sd_officepdf_")
        ps1 = os.path.join(work, "x.ps1")
        pidf = os.path.join(work, "pid.txt")
        with open(ps1, "w", encoding="utf-8-sig") as fh:
            fh.write(_PS)
        note_slides = _app_note_slides(office_path) if ext == ".pptx" else []
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
               "-WindowStyle", "Hidden", "-File", ps1, ext[1:], os.path.abspath(office_path), tmp_pdf, pidf]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            out, _err = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            try:
                own = open(pidf, encoding="ascii").read().strip()
            except OSError:
                own = ""
            _kill(proc.pid)
            if own.isdigit():
                _kill(own)  # CHI phien Office app vua tao (PID co tu truoc khong bao gio vao file nay)
            try:
                proc.communicate(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            rc, out = -1, b"timeout"
        text = (out or b"").decode("utf-8", "replace")
        if note_slides is None:
            rc, text = 4, "SD_ERR notes_read"  # khong doc duoc ghi chu -> KHONG giao PDF co the thieu noi dung
        elif note_slides and rc == 0 and "SD_OK" in text and _valid_pdf(tmp_pdf):
            if not _add_notes_pages(tmp_pdf, note_slides):
                rc, text = 4, "SD_ERR notes_pages"  # khong dua duoc ghi chu vao PDF -> KHONG giao PDF thieu noi dung
        try:
            import shutil

            shutil.rmtree(work, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
        if rc != 0 or "SD_OK" not in text or not _valid_pdf(tmp_pdf):
            try:
                if os.path.exists(tmp_pdf):
                    os.remove(tmp_pdf)
            except OSError:
                pass
            why = "timeout" if rc == -1 else (text.strip().splitlines()[-1][:80] if text.strip() else f"rc={rc}")
            return "failed", why
        final = pdf_dst
        if os.path.exists(final) and not overwrite:
            from . import save_open

            final = save_open.unique_path(final, reserve=False)
        for _i in range(10):
            try:
                os.replace(tmp_pdf, final)
                break
            except PermissionError:
                time.sleep(0.5)
        else:
            try:
                os.remove(tmp_pdf)
            except OSError:
                pass
            return "failed", "locked"
        return "ok", final
    except Exception as e:  # noqa: BLE001
        return "failed", type(e).__name__
