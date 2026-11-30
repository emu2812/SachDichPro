@echo off
REM ============================================================
REM  SachDich Pro - DONG GOI THANH FILE EXE (1 CAI NHAY DUP CHUOT)
REM  Mien phi 100% - khong can key, khong goi tra phi.
REM
REM  Cach dung: GIAI NEN file ZIP ra thu muc truoc, roi nhay dup
REM  chuot vao file nay, doi 2-5 phut.
REM  Ket qua: dist\SachDichPro\SachDichPro.exe
REM  Copy ca thu muc dist\SachDichPro sang may khac la chay duoc.
REM
REM  Moi buoc deu ghi vao build.log trong cung thu muc.
REM  Neu dong goi loi, hay gui file build.log (hoac chup anh man hinh
REM  loi) de duoc sua chinh xac.
REM ============================================================
setlocal
cd /d "%~dp0"
set LOGFILE=%~dp0build.log
echo [%date% %time%] Bat dau dong goi SachDich Pro > "%LOGFILE%"
REM ---- Kiem tra chay tu o mang (UNC): cmd khong ho tro UNC lam thu muc hien tai ----
set _D=%~dp0
if "%_D:~0,2%"=="\\" (
  echo.
  echo [LOI] Ban dang chay tu o mang (duong dan UNC: %~dp0).
  echo       Hay copy thu muc SachDichPro ra o dia cung (vd: C:\SachDichPro)
  echo       roi chay lai build.bat o do.
  echo [LOI] Duong dan UNC. >> "%LOGFILE%"
  pause
  exit /b 1
)
REM ---- Canh bao duong dan qua dai: Windows gioi han 260 ky tu, PyInstaller de vuot ----
REM Do bang vong lap batch thuan (khong goi PowerShell): ban cu dung
REM   powershell -Command "('duong dan').Length"
REM de vo ngay tai day neu duong dan co dau ngoac () hoac ky tu dac biet
REM (vd: "SachDichPro (1)" khi tai file ZIP 2 lan) - script tat dot ngot,
REM build.log chi co 1 dong, khong co file EXE (loi that gap tren may that).
set "_PLEN=%~dp0"
set _LEN=0
:_len_loop
if defined _PLEN (
  set "_PLEN=%_PLEN:~1%"
  set /a _LEN+=1
  goto _len_loop
)
if not defined _LEN set _LEN=0
if %_LEN% GTR 90 (
  echo.
  echo [CANH BAO] Duong dan thu muc dai (%_LEN% ky tu): %~dp0
  echo       Nen giai nen ra duong dan NGAN (vd: C:\SachDichPro) de tranh
  echo       loi gioi han 260 ky tu cua Windows khi dong goi.
  echo [CANH BAO] Duong dan dai %_LEN% ky tu. >> "%LOGFILE%"
)
REM ---- Kiem tra dung luong trong (can ~2 GB) ----
for %%I in ("%~dp0") do set _DRV=%%~dI
powershell -NoProfile -Command "$f = (Get-PSDrive %_DRV:~0,1%).Free; if ($f -lt 2GB) { exit 1 } else { exit 0 }" >nul 2>&1
if errorlevel 1 (
  echo.
  echo [CANH BAO] O %_DRV% con trong duoi 2 GB - dong goi co the that bai
  echo       vi thieu cho. Hay don dep o dia roi chay lai.
  echo [CANH BAO] O dia sap day. >> "%LOGFILE%"
)
echo ============================================================
echo  SachDich Pro - Dong goi thanh file EXE cho Windows
echo  (Moi buoc duoc ghi vao build.log)
echo ============================================================

REM ---- 0. Kiem tra thu muc co ghi duoc khong (hay gap: chay trong file ZIP chua giai nen) ----
echo test > "%~dp0._write_test" 2>nul
if errorlevel 1 (
  echo.
  echo [LOI] Khong ghi duoc vao thu muc nay.
  echo       Ban co the dang chay file .bat TU TRONG file ZIP chua giai nen,
  echo       hoac thu muc dang bi khoa.
  echo       Hay GIAI NEN file ZIP ra mot thu muc (vd: Desktop\SachDichPro)
  echo       roi chay lai build.bat trong thu muc do.
  echo [LOI] Thu muc khong ghi duoc. >> "%LOGFILE%"
  pause
  exit /b 1
)
del "%~dp0._write_test" 2>nul

REM ---- 1. Kiem tra Python ----
python --version > "%~dp0._pyver.txt" 2>&1
if errorlevel 1 (
  echo.
  echo [LOI] Khong tim thay Python.
  echo       Tai Python 3.10+ tai https://www.python.org
  echo       Nho tick "Add python.exe to PATH" khi cai dat.
  echo [LOI] Khong tim thay Python. >> "%LOGFILE%"
  del "%~dp0._pyver.txt" 2>nul
  pause
  exit /b 1
)
type "%~dp0._pyver.txt"
type "%~dp0._pyver.txt" >> "%LOGFILE%"
del "%~dp0._pyver.txt" 2>nul
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo [LOI] Can Python 3.10 tro len. Ban dang dung ban cu hon.
  echo [LOI] Python qua cu. >> "%LOGFILE%"
  pause
  exit /b 1
)
REM Phat hien ban Python gia cua Microsoft Store (mo Store thay vi chay that)
python -c "import sys; sys.exit(0 if 'WindowsApps' not in sys.executable else 1)" >nul 2>&1
if errorlevel 1 (
  echo.
  echo [LOI] Python cua ban la ban Microsoft Store (khong dung duoc).
  echo       Go cai no di, roi tai Python tu https://www.python.org
  echo       (nho tick "Add python.exe to PATH" va "tcl/tk and IDLE").
  echo [LOI] Python Microsoft Store. >> "%LOGFILE%"
  pause
  exit /b 1
)

REM Chi kiem tra thu pip KHONG cai duoc (Python, Tkinter, font, quyen
REM ghi) - thu vien pip va Tesseract se do chinh script nay cai o buoc
REM 2 va buoc 4. Neu chay check_env day du o day, may moi (chua cai gi)
REM se chet ngay buoc 0 va khong bao gio toi duoc buoc cai dat.
echo [0/8] Kiem tra moi truong (Python, Tkinter, font, quyen ghi)...
python check_env.py --pre-install >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo.
  echo [LOI] Moi truong chua du (xem chi tiet cuoi build.log).
  echo       Thuong gap nhat: thieu Tkinter - cai lai Python tu
  echo       python.org va tick "tcl/tk and IDLE" khi cai dat.
  echo [LOI] check_env that bai. >> "%LOGFILE%"
  pause
  exit /b 1
)
echo       Moi truong OK.

echo [1/8] Nang cap pip...
python -m pip install --upgrade pip >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo [LOI] Khong nang cap duoc pip (mat mang hoac pip hong). Xem build.log.
  echo [LOI] pip upgrade that bai. >> "%LOGFILE%"
  pause
  exit /b 1
)

echo [2/8] Cai thu vien Python (requirements.txt)...
python -m pip install -r requirements.txt >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo.
  echo [LOI] Khong cai duoc thu vien. Xem chi tiet trong build.log
  echo       (thuong do mat mang, hoac pip bi chan).
  echo [LOI] pip install requirements that bai. >> "%LOGFILE%"
  pause
  exit /b 1
)

echo [3/8] Cai PyInstaller...
REM Pin ==6.22.3 nhu workflow (build-windows.yml): ban moi chua test co
REM the doi hanh vi dong goi, build local va build cloud phai giong nhau.
python -m pip install pyinstaller==6.22.3 >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo [LOI] Khong cai duoc PyInstaller. Xem build.log.
  echo [LOI] pip install pyinstaller that bai. >> "%LOGFILE%"
  pause
  exit /b 1
)

echo [4/8] Kiem tra / cai Tesseract OCR (de OCR trang scan)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_tesseract.ps1" >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo       [CANH BAO] Chua cai duoc Tesseract tu dong (xem build.log).
  echo       Van tiep tuc dong goi EXE - PDF co lop chu van dich duoc,
  echo       trang scan se can cai Tesseract sau (xem README.md buoc 2).
) else (
  echo       Da co Tesseract.
)

echo       Tai goi dich offline Anh-Viet (doi chieu SHA-256)...
python scripts\fetch_offline_models.py >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo       [CANH BAO] Chua tai duoc goi dich offline (xem build.log).
  echo       EXE van dong goi; lan dau can dich offline app se tu tai goi.
) else (
  echo       Da co goi dich offline Anh-Viet.
)

echo       Tai llama-server (llama.cpp b12722, cho muc OCR Ky nhat, doi chieu SHA-256)...
python scripts\fetch_llama_server.py >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo       [CANH BAO] Chua tai duoc llama-server (xem build.log).
  echo       EXE van dong goi; muc OCR Ky nhat se tu lui ve Chuan va bao nguoi dung.
) else (
  echo       Da co llama-server.
)

echo [5/8] Dong goi EXE (co the mat 2-5 phut, dung tat cua so)...
python -m PyInstaller --clean --noconfirm SachDichPro.spec >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo.
  echo [LOI] Dong goi that bai. 10 dong cuoi cua build.log:
  echo ------------------------------------------------------------
  powershell -NoProfile -Command "Get-Content $env:LOGFILE -Tail 10"
  echo ------------------------------------------------------------
  echo       Hay gui file build.log de duoc sua chinh xac.
  pause
  exit /b 1
)

echo [6/8] Gom Tesseract portable vao cung thu muc EXE...
REM Thu tu uu tien: ban cai chuan (Program Files) truoc, scoop sau
REM cung - moi dong chi set khi chua co (giong chuoi if/elseif cua
REM build.ps1). Truoc day cac lenh if chay tuan tu, cai sau GHI DE
REM cai truoc nen scoop (co the thieu tessdata) thang ban cai chuan.
set TESS_DIR=
if not defined TESS_DIR if exist "C:\Program Files\Tesseract-OCR\tesseract.exe" set TESS_DIR=C:\Program Files\Tesseract-OCR
if not defined TESS_DIR if exist "C:\Program Files (x86)\Tesseract-OCR\tesseract.exe" set TESS_DIR=C:\Program Files (x86)\Tesseract-OCR
if not defined TESS_DIR if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set TESS_DIR=%LOCALAPPDATA%\Programs\Tesseract-OCR
if not defined TESS_DIR if exist "%USERPROFILE%\scoop\apps\tesseract\current\tesseract.exe" set TESS_DIR=%USERPROFILE%\scoop\apps\tesseract\current
REM Chi dung `where` khi chua tim duoc o duong dan quen thuoc: `where`
REM tra ve cai cuoi cung trong PATH, de no ghi de se lay nham ban
REM Tesseract o cho la (thieu tessdata) thay cho ban cai chuan.
if not defined TESS_DIR for /f "delims=" %%T in ('where tesseract 2^>nul') do set TESS_DIR=%%~dpT
if defined TESS_DIR (
  REM Luon copy de (khong bo qua khi dist da co tesseract): chay lai
  REM build sau khi cai them goi ngon ngu (vd: fra) thi bundle moi co
  REM goi moi. /Y de xcopy khong dung hoi ghi de tung file.
  xcopy "%TESS_DIR%" "dist\SachDichPro\tesseract\" /E /I /Q /Y >nul 2>&1
  echo       Da copy Tesseract vao dist\SachDichPro\tesseract
  echo       (mang ca thu muc di may khac van OCR duoc, khong can cai lai)
) else (
  echo       [CANH BAO] Khong tim thay Tesseract de copy kem.
  echo       (Tesseract cai kieu la - vd: ban portable cua choco - se
  echo       khong duoc copy; may khac van can cai Tesseract rieng de OCR.)
)

echo.
echo [7/8] Kiem tra payload day du (checklist A-28)...
REM Kiem THAT tung muc (exe phai la PE, ZIP mo duoc, traineddata
REM >= 100 KB, thu muc goi du dung luong) - khong chi dem file ton
REM tai. Build local van chay duoc khi thieu Tesseract (PDF co lop
REM chu van dich duoc) nen chi yeu cau tesseract khi buoc 6 tim duoc
REM Tesseract de gom kem; build cloud (workflow) luon yeu cau du.
if defined TESS_DIR (set SD_REQUIRE_TESS=1) else (set SD_REQUIRE_TESS=0)
python -c "import os,sys; sys.path.insert(0,'.'); from app.update import build_payload_entries, check_build_payload; missing=check_build_payload('dist\SachDichPro', require_tesseract=os.environ.get('SD_REQUIRE_TESS')=='1'); [print('THIEU: '+m) for m in missing]; sys.exit(1) if missing else print(f'Payload du {len(build_payload_entries())} muc')" >> "%LOGFILE%" 2>&1
if errorlevel 1 (
  echo [LOI] Payload thieu muc (xem chi tiet trong build.log).
  echo [LOI] Kiem tra payload that bai. >> "%LOGFILE%"
  pause
  exit /b 1
)
echo       Payload du.

if not exist "dist\SachDichPro\SachDichPro.exe" (
  echo [LOI] Khong thay file EXE sau khi dong goi.
  echo       Co the Windows Defender / phan mem diet virus da xoa hoac cach ly
  echo       file EXE ngay khi no vua duoc tao (hay gap voi EXE PyInstaller).
  echo       Hay tat tam Defender, chay lai build, roi them thu muc nay vao
  echo       danh sach loai tru cua Defender. Chi tiet xem build.log.
  echo [LOI] Khong thay EXE - co the bi Defender cach ly. >> "%LOGFILE%"
  pause
  exit /b 1
)

REM ---- Kiem tra chay thu: mo EXE that, doi toi da 60 giay cho marker ----
REM App ghi file .sachdich_started khi cua so chinh mo xong, va
REM .sachdich_error khi loi khoi dong - chi biet "tien trinh con song"
REM la chua du (hop thoai loi modal cung lam tien trinh song). Doi co
REM dinh ngan la chua du: may yeu mo cham thi marker chua kip xuat
REM hien, con app ket o hop thoai loi thi van "chay tot" - ca 2 truong
REM hop deu phai FAIL ro rang thay vi chi canh bao roi van bao XONG
REM (loi that R3-B). Giong smoke test cua workflow.
echo [8/8] Kiem tra chay thu file EXE (mo len, doi toi da 60 giay)...
del "dist\SachDichPro\.sachdich_started" 2>nul
del "dist\SachDichPro\.sachdich_error" 2>nul
powershell -NoProfile -Command "$p = Start-Process -FilePath 'dist\SachDichPro\SachDichPro.exe' -PassThru; $ok = $false; for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Seconds 2; if (Test-Path 'dist\SachDichPro\.sachdich_started') { $ok = $true; break }; if ($p.HasExited) { break } }; if ($ok) { Stop-Process -Id $p.Id -Force; exit 0 }; if ($p.HasExited) { exit 1 }; Stop-Process -Id $p.Id -Force; exit 2"
if errorlevel 2 (
  echo.
  echo [LOI] File EXE van chay nhung cua so chinh khong xac nhan mo xong
  echo       trong 60 giay (co the thieu file dong goi, hoac app ket o
  echo       hop thoai loi). Hay mo thu dist\SachDichPro\SachDichPro.exe
  echo       bang tay xem bao loi gi.
  echo [LOI] EXE khong viet marker .sachdich_started trong 60 giay. >> "%LOGFILE%"
  pause
  exit /b 1
)
if errorlevel 1 (
  echo.
  echo [LOI] File EXE thoat ngay khi vua mo (co the bi Windows Defender
  echo       chan, hoac thieu file). Hay thu:
  echo       1. Tat tam Windows Defender / phan mem diet virus roi chay lai.
  echo       2. Mo thu dist\SachDichPro\SachDichPro.exe bang tay xem bao loi gi.
  echo       3. Gui file build.log de duoc sua.
  echo [LOI] EXE thoat ngay khi mo. >> "%LOGFILE%"
  pause
  exit /b 1
)
if exist "dist\SachDichPro\.sachdich_error" (
  echo.
  echo [LOI] App mo len nhung bao loi khoi dong:
  echo ------------------------------------------------------------
  type "dist\SachDichPro\.sachdich_error"
  echo ------------------------------------------------------------
  echo       Hay gui file build.log de duoc sua chinh xac.
  echo [LOI] App bao loi khoi dong. >> "%LOGFILE%"
  pause
  exit /b 1
)

echo.
echo  ============================================================
echo   XONG! File chay o: dist\SachDichPro\SachDichPro.exe
echo   Copy ca thu muc dist\SachDichPro di dau cung chay duoc.
echo   (Da kiem tra: file EXE mo len chay tot.)
echo  ============================================================
echo XONG: dist\SachDichPro\SachDichPro.exe >> "%LOGFILE%"
pause
