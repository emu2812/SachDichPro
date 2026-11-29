# SachDich Pro - Cai Tesseract OCR tu dong (Windows)
# Dung boi build.bat / build.ps1. Co the chay rieng:
#   powershell -ExecutionPolicy Bypass -File install_tesseract.ps1
# Thu tu: winget -> tai ban cai dat moi nhat tu GitHub UB-Mannheim -> cai lang.
# Sau khi cai, dam bao co du goi ngon ngu vie/eng/chi_sim/jpn/kor/fra
# (tai file traineddata neu thieu).
$ErrorActionPreference = "Continue"

function Find-Tesseract {
    # Them ca duong dan cai per-user (khong can quyen Admin): buoc copy
    # Tesseract cua build.bat/build.ps1 da biet cac cho nay, nhung ham
    # tim o day truoc day khong biet - co Tesseract per-user ma khong
    # nam trong PATH thi script van co cai lai (can Admin) mot cach thua.
    $cands = @(
        "C:\Program Files\Tesseract-OCR\tesseract.exe",
        "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe",
        "$env:USERPROFILE\scoop\apps\tesseract\current\tesseract.exe"
    )
    foreach ($c in $cands) { if (Test-Path $c) { return $c } }
    $cmd = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Ensure-LangData([string]$tessExe) {
    $dir = Split-Path $tessExe -Parent
    $dataDir = Join-Path $dir "tessdata"
    if (-not (Test-Path $dataDir)) { New-Item -ItemType Directory -Path $dataDir -Force | Out-Null }
    # A-33: danh sach nay la NGUON DUY NHAT cua goi ngon ngu tessdata.
    # Workflow build-windows.yml doc danh sach tu dong nay (khong
    # hardcode rieng) - sua 1 cho la ca build local lan build cloud
    # deu doi. Test tests/test_apply_packaging.py fail neu danh sach
    # nay lech voi app/update.py::TESSDATA_LANGS.
    $langs = @("vie", "eng", "chi_sim", "jpn", "kor", "fra")
    foreach ($lang in $langs) {
        $file = Join-Path $dataDir "$lang.traineddata"
        if (Test-Path $file) {
            # File co san cung co the hong (tai do tu lan truoc, copy
            # nham file HTML): nho hon 100 KB thi chac chan hong - xoa
            # de tai lai ben duoi thay vi tin no mai (loi that R3-B:
            # nhan Test-Path la du thi file hong nam mai trong bundle).
            if ((Get-Item $file).Length -ge 100000) {
                Write-Host "      Da co goi ${lang}."
                continue
            }
            Remove-Item $file -Force -ErrorAction SilentlyContinue
        }
        $url = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/$lang.traineddata"
        try {
            Write-Host "      Dang tai goi ngon ngu ${lang}..."
            Invoke-WebRequest -Uri $url -OutFile $file -UseBasicParsing -TimeoutSec 120
            # Tai do (mang rot giua chung, trang loi HTML) van tao ra
            # file: chi kiem tra Test-Path thi lan sau se tuong da co
            # goi ngon ngu va khong bao gio tai lai - file hong nam mai.
            # Tat ca goi tessdata_fast deu > 1 MB nen san 100 KB la an toan.
            if ((Get-Item $file).Length -lt 100000) {
                throw "file tai ve chi co $((Get-Item $file).Length) byte (co the tai do)"
            }
            Write-Host "      Da tai xong goi ${lang}."
        } catch {
            # Xoa file tai do de lan chay sau tai lai thay vi giu file hong.
            Remove-Item $file -Force -ErrorAction SilentlyContinue
            Write-Host "      [CANH BAO] Khong tai duoc goi ${lang}: $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
}

$existing = Find-Tesseract
if ($existing) {
    Write-Host "Da co Tesseract: $existing"
    Ensure-LangData $existing
    exit 0
}

Write-Host "Chua co Tesseract - dang cai tu dong..."
$installed = $false

# Cach 1: winget (Windows 10/11 co san App Installer)
$winget = Get-Command winget -ErrorAction SilentlyContinue
if ($winget) {
    Write-Host "  Thu qua winget..."
    winget install --id UB-Mannheim.TesseractOCR -e --accept-source-agreements --accept-package-agreements
    if ((Find-Tesseract)) { $installed = $true }
}

# Cach 2: tai ban cai dat moi nhat tu GitHub UB-Mannheim
if (-not $installed) {
    try {
        Write-Host "  Thu tai ban cai dat tu GitHub..."
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/UB-Mannheim/tesseract/releases/latest" -TimeoutSec 60
        $asset = $rel.assets | Where-Object { $_.name -like "tesseract-ocr-w64-setup-*.exe" } | Select-Object -First 1
        if ($asset) {
            $setup = Join-Path $env:TEMP "tesseract-setup.exe"
            Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $setup -UseBasicParsing -TimeoutSec 300
            Write-Host "  Dang cai dat (im lang)..."
            Start-Process -FilePath $setup -ArgumentList "/VERYSILENT", "/NORESTART" -Wait
            Remove-Item $setup -Force -ErrorAction SilentlyContinue
            if ((Find-Tesseract)) { $installed = $true }
        } else {
            Write-Host "  Khong tim thay file cai dat trong release moi nhat." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "  Tai tu GitHub that bai: $($_.Exception.Message)" -ForegroundColor Yellow
    }
}

$found = Find-Tesseract
if ($found) {
    Write-Host "Da cai xong Tesseract: $found"
    Ensure-LangData $found
    exit 0
}

Write-Host ""
Write-Host "[LOI] Khong cai tu dong duoc Tesseract." -ForegroundColor Red
Write-Host "Hay cai tay tai: https://github.com/UB-Mannheim/tesseract/wiki"
Write-Host "(chon goi ngon ngu vie, eng, chi_sim, jpn, kor, fra tuy nhu cau)"
exit 1
