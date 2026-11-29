# SachDich Pro - DONG GOI THANH FILE EXE (PowerShell)
# Cach dung: GIAI NEN file ZIP ra thu muc truoc, roi nhay phai chuot vao
#  file -> "Run with PowerShell", hoac chay:
#    powershell -ExecutionPolicy Bypass -File build.ps1
# Ket qua: dist\SachDichPro\SachDichPro.exe
# Moi buoc deu ghi vao build.log trong cung thu muc. Neu loi, hay gui
# file build.log (hoac chup anh man hinh loi) de duoc sua chinh xac.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$logFile = Join-Path $PSScriptRoot "build.log"
"[$(Get-Date)] Bat dau dong goi SachDich Pro" | Out-File $logFile -Encoding utf8
function Log($msg) { $msg | Out-File $logFile -Append -Encoding utf8 }

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " SachDich Pro - Dong goi thanh file EXE cho Windows" -ForegroundColor Cyan
Write-Host " (Moi buoc duoc ghi vao build.log)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 0. Kiem tra thu muc co ghi duoc khong (hay gap: chay trong file ZIP chua giai nen)
try {
    "test" | Out-File (Join-Path $PSScriptRoot "._write_test") -Encoding utf8
    Remove-Item (Join-Path $PSScriptRoot "._write_test") -Force
} catch {
    Write-Host ""
    Write-Host "[LOI] Khong ghi duoc vao thu muc nay." -ForegroundColor Red
    Write-Host "      Ban co the dang chay file TU TRONG file ZIP chua giai nen."
    Write-Host "      Hay GIAI NEN file ZIP ra mot thu muc (vd: Desktop\SachDichPro)"
    Write-Host "      roi chay lai build.ps1 trong thu muc do."
    Log "[LOI] Thu muc khong ghi duoc."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

# Canh bao duong dan qua dai (gioi han MAX_PATH 260 ky tu cua Windows)
if ($PSScriptRoot.Length -gt 90) {
    Write-Host "[CANH BAO] Duong dan thu muc dai ($($PSScriptRoot.Length) ky tu): $PSScriptRoot" -ForegroundColor Yellow
    Write-Host "      Nen giai nen ra duong dan NGAN (vd: C:\SachDichPro) de tranh loi gioi han 260 ky tu." -ForegroundColor Yellow
    Log "[CANH BAO] Duong dan dai $($PSScriptRoot.Length) ky tu."
}
# Canh bao o dia sap day (can ~2 GB)
try {
    $drv = (Get-Item $PSScriptRoot).PSDrive.Name
    $free = (Get-PSDrive $drv).Free
    if ($free -lt 2GB) {
        Write-Host "[CANH BAO] O ${drv}: con trong duoi 2 GB - dong goi co the that bai vi thieu cho." -ForegroundColor Yellow
        Log "[CANH BAO] O dia sap day."
    }
} catch {}

# 1. Kiem tra Python
python --version 2>&1 | Tee-Object -FilePath $logFile -Append | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Khong tim thay Python. Tai Python 3.10+ tai https://www.python.org (tick Add to PATH)" -ForegroundColor Red
    Log "[LOI] Khong tim thay Python."
    Read-Host "Nhan Enter de thoat"
    exit 1
}
$ver = python -c "import sys; print(sys.version_info[0] * 100 + sys.version_info[1])"
if ([int]$ver -lt 310) {
    Write-Host "[LOI] Can Python 3.10 tro len." -ForegroundColor Red
    Log "[LOI] Python qua cu."
    Read-Host "Nhan Enter de thoat"
    exit 1
}
$exePath = python -c "import sys; print(sys.executable)"
if ($exePath -like "*WindowsApps*") {
    Write-Host "[LOI] Python cua ban la ban Microsoft Store (khong dung duoc)." -ForegroundColor Red
    Write-Host "      Go cai no di, roi tai Python tu https://www.python.org (tick Add to PATH va tcl/tk and IDLE)."
    Log "[LOI] Python Microsoft Store."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

# Chi kiem tra thu pip KHONG cai duoc (Python, Tkinter, font, quyen
# ghi) - thu vien pip va Tesseract se do chinh script nay cai o buoc
# sau. Neu chay check_env day du o day, may moi (chua cai gi) se chet
# ngay buoc 0 va khong bao gio toi duoc buoc cai dat.
Write-Host "[0/8] Kiem tra moi truong (Python, Tkinter, font, quyen ghi)..."
python check_env.py --pre-install 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Moi truong chua du (xem chi tiet cuoi build.log)." -ForegroundColor Red
    Write-Host "      Thuong gap nhat: thieu Tkinter - cai lai Python tu python.org va tick 'tcl/tk and IDLE'." -ForegroundColor Red
    Log "[LOI] check_env that bai."
    Read-Host "Nhan Enter de thoat"
    exit 1
}
Write-Host "      Moi truong OK."

Write-Host "[1/8] Nang cap pip..."
python -m pip install --upgrade pip 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Khong nang cap duoc pip (mat mang hoac pip hong). Xem build.log." -ForegroundColor Red
    Log "[LOI] pip upgrade that bai."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

Write-Host "[2/8] Cai thu vien Python (requirements.txt)..."
python -m pip install -r requirements.txt 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Khong cai duoc thu vien. Xem chi tiet trong build.log." -ForegroundColor Red
    Log "[LOI] pip install requirements that bai."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

Write-Host "[3/8] Cai PyInstaller..."
# Pin ==6.22.3 nhu workflow (build-windows.yml) va build.bat: ban moi
# chua test co the doi hanh vi dong goi, build local/cloud phai giong nhau.
python -m pip install pyinstaller==6.22.3 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Khong cai duoc PyInstaller. Xem build.log." -ForegroundColor Red
    Log "[LOI] pip install pyinstaller that bai."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

Write-Host "[4/8] Kiem tra / cai Tesseract OCR (de OCR trang scan)..."
& "$PSScriptRoot\install_tesseract.ps1" 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "      [CANH BAO] Chua cai duoc Tesseract tu dong (xem build.log)." -ForegroundColor Yellow
    Write-Host "      Van tiep tuc dong goi EXE - PDF co lop chu van dich duoc, trang scan se can cai Tesseract sau (xem README.md buoc 2)." -ForegroundColor Yellow
} else {
    Write-Host "      Da co Tesseract."
}

Write-Host "      Tai goi dich offline Anh<->Viet (doi chieu SHA-256)..."
python scripts\fetch_offline_models.py 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "      [CANH BAO] Chua tai duoc goi dich offline (xem build.log). EXE van dong goi; lan dau can dich offline app se tu tai goi (can mang)." -ForegroundColor Yellow
} else {
    Write-Host "      Da co goi dich offline Anh<->Viet."
}

Write-Host "      Tai llama-server (llama.cpp b12722, cho muc OCR Ky nhat, doi chieu SHA-256)..."
python scripts\fetch_llama_server.py 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "      [CANH BAO] Chua tai duoc llama-server (xem build.log). EXE van dong goi; muc OCR Ky nhat se tu lui ve Chuan va bao nguoi dung." -ForegroundColor Yellow
} else {
    Write-Host "      Da co llama-server."
}

Write-Host "[5/8] Dong goi EXE (co the mat 2-5 phut)..."
python -m PyInstaller --clean --noconfirm SachDichPro.spec 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Dong goi that bai. 10 dong cuoi cua build.log:" -ForegroundColor Red
    Write-Host "------------------------------------------------------------"
    Get-Content $logFile -Tail 10
    Write-Host "------------------------------------------------------------"
    Write-Host "Hay gui file build.log de duoc sua chinh xac."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

Write-Host "[6/8] Gom Tesseract portable vao cung thu muc EXE..."
$tessDir = $null
if (Test-Path "C:\Program Files\Tesseract-OCR\tesseract.exe") { $tessDir = "C:\Program Files\Tesseract-OCR" }
elseif (Test-Path "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe") { $tessDir = "C:\Program Files (x86)\Tesseract-OCR" }
elseif (Test-Path "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe") { $tessDir = "$env:LOCALAPPDATA\Programs\Tesseract-OCR" }
elseif (Test-Path "$env:USERPROFILE\scoop\apps\tesseract\current\tesseract.exe") { $tessDir = "$env:USERPROFILE\scoop\apps\tesseract\current" }
else {
    $w = (Get-Command tesseract -ErrorAction SilentlyContinue).Source
    if ($w) { $tessDir = Split-Path $w -Parent }
}
if ($tessDir) {
    # Luon copy de (khong bo qua khi dist da co tesseract): chay lai
    # build sau khi cai them goi ngon ngu (vd: fra) thi bundle moi co
    # goi moi (loi that R3-B: ban cu bo qua copy khi dist da co
    # tesseract, goi moi khong bao gio vao bundle; build.bat da sua
    # tu truoc). Xoa thu muc cu truoc de file ngon ngu thua khong sot.
    Remove-Item "dist\SachDichPro\tesseract" -Recurse -Force -ErrorAction SilentlyContinue
    Copy-Item $tessDir "dist\SachDichPro\tesseract" -Recurse -Force
    Write-Host "      Da copy Tesseract vao dist\SachDichPro\tesseract"
} else {
    Write-Host "      [CANH BAO] Khong tim thay Tesseract de copy kem." -ForegroundColor Yellow
    Write-Host "      (Tesseract cai kieu la - vd: ban portable cua choco - se khong duoc copy;" -ForegroundColor Yellow
    Write-Host "      may khac van can cai Tesseract rieng de OCR.)" -ForegroundColor Yellow
}

Write-Host "[7/8] Kiem tra payload day du (checklist A-28)..."
# Kiem THAT tung muc (exe PE, ZIP mo duoc, traineddata >= 100 KB,
# thu muc goi du dung luong) - khong chi dem file ton tai. Build local
# van chay duoc khi thieu Tesseract (PDF co lop chu van dich duoc)
# nen chi yeu cau tesseract khi buoc 6 tim duoc Tesseract de gom kem.
$env:SD_REQUIRE_TESS = if ($tessDir) { "1" } else { "0" }
@'
import os, sys
sys.path.insert(0, '.')
from app.update import build_payload_entries, check_build_payload
missing = check_build_payload(
    'dist/SachDichPro',
    require_tesseract=os.environ.get('SD_REQUIRE_TESS') == '1',
)
if missing:
    print('THIEU PAYLOAD:')
    for m in missing:
        print('  - ' + m)
    sys.exit(1)
print(f"Payload du {len(build_payload_entries())} muc")
'@ | python - 2>&1 | Out-File $logFile -Append -Encoding utf8
if ($LASTEXITCODE -ne 0) {
    Write-Host "[LOI] Payload thieu muc (xem chi tiet trong build.log)." -ForegroundColor Red
    Log "[LOI] Kiem tra payload that bai."
    Read-Host "Nhan Enter de thoat"
    exit 1
}
Write-Host "      Payload du."

if (-not (Test-Path "dist\SachDichPro\SachDichPro.exe")) {
    Write-Host "[LOI] Khong thay file EXE sau khi dong goi." -ForegroundColor Red
    Write-Host "      Co the Windows Defender / phan mem diet virus da xoa hoac cach ly" -ForegroundColor Red
    Write-Host "      file EXE ngay khi no vua duoc tao (hay gap voi EXE PyInstaller)." -ForegroundColor Red
    Write-Host "      Hay tat tam Defender, chay lai build, roi them thu muc nay vao" -ForegroundColor Red
    Write-Host "      danh sach loai tru cua Defender. Chi tiet xem build.log." -ForegroundColor Red
    Log "[LOI] Khong thay EXE - co the bi Defender cach ly."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

# App ghi file .sachdich_started khi cua so chinh mo xong, va
# .sachdich_error khi loi khoi dong - chi biet "tien trinh con song" la
# chua du (hop thoai loi modal cung lam tien trinh song). Doi co dinh
# ngan la chua du: may yeu mo cham thi marker chua kip xuat hien, con
# app ket o hop thoai loi thi van "chay tot" - ca 2 truong hop deu phai
# FAIL ro rang thay vi chi canh bao roi van bao XONG (loi that R3-B).
# Giong smoke test cua workflow: doi toi da 60 giay.
Write-Host "[8/8] Kiem tra chay thu file EXE (mo len, doi toi da 60 giay)..."
Remove-Item "dist\SachDichPro\.sachdich_started" -Force -ErrorAction SilentlyContinue
Remove-Item "dist\SachDichPro\.sachdich_error" -Force -ErrorAction SilentlyContinue
$p = Start-Process -FilePath "dist\SachDichPro\SachDichPro.exe" -PassThru
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Path "dist\SachDichPro\.sachdich_started") { $ok = $true; break }
    if ($p.HasExited) { break }
}
if (-not $ok) {
    if ($p.HasExited) {
        Write-Host "[LOI] File EXE thoat ngay khi vua mo (co the bi Windows Defender chan, hoac thieu file)." -ForegroundColor Red
        Write-Host "      1. Tat tam Windows Defender / phan mem diet virus roi chay lai."
        Write-Host "      2. Mo thu dist\SachDichPro\SachDichPro.exe bang tay xem bao loi gi."
        Write-Host "      3. Gui file build.log de duoc sua."
        Log "[LOI] EXE thoat ngay khi mo."
    } else {
        try { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } catch { }
        Write-Host "[LOI] File EXE van chay nhung cua so chinh khong xac nhan mo xong trong 60 giay (co the thieu file dong goi, hoac app ket o hop thoai loi)." -ForegroundColor Red
        Write-Host "      Hay mo thu dist\SachDichPro\SachDichPro.exe bang tay xem bao loi gi."
        Log "[LOI] EXE khong viet marker .sachdich_started trong 60 giay."
    }
    Read-Host "Nhan Enter de thoat"
    exit 1
}
Stop-Process -Id $p.Id -Force
if (Test-Path "dist\SachDichPro\.sachdich_error") {
    Write-Host "[LOI] App mo len nhung bao loi khoi dong:" -ForegroundColor Red
    Write-Host "------------------------------------------------------------"
    Get-Content "dist\SachDichPro\.sachdich_error"
    Write-Host "------------------------------------------------------------"
    Write-Host "Hay gui file build.log de duoc sua chinh xac."
    Log "[LOI] App bao loi khoi dong."
    Read-Host "Nhan Enter de thoat"
    exit 1
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " XONG! File chay o: dist\SachDichPro\SachDichPro.exe" -ForegroundColor Green
Write-Host " Copy ca thu muc dist\SachDichPro di dau cung chay duoc." -ForegroundColor Green
Write-Host " (Da kiem tra: file EXE mo len chay tot.)" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Log "XONG: dist\SachDichPro\SachDichPro.exe"
Read-Host "Nhan Enter de thoat"
