@echo off
cd /d "%~dp0"
title Build LaptopAuditor.exe (Portable Tanpa Python)
echo ============================================================
echo   MEMBUAT FILE PORTABLE LaptopAuditor.exe
echo ============================================================
echo Folder kerja: %CD%
echo.

set "PY_CMD="

python -c "import sys" >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"

if "%PY_CMD%"=="" (
    py -3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)

if "%PY_CMD%"=="" (
    for /d %%D in ("%LocalAppData%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY_CMD="%%D\python.exe""
    )
)

if "%PY_CMD%"=="" (
    for /d %%D in ("C:\Python3*") do (
        if exist "%%D\python.exe" set "PY_CMD="%%D\python.exe""
    )
)

if "%PY_CMD%"=="" goto :no_python

:ready_build
if not exist "laptop_auditor.py" goto :no_script

echo Menggunakan Python: %PY_CMD%
echo.
echo [1/2] Memastikan PyInstaller terpasang...
%PY_CMD% -m pip install --upgrade pyinstaller
if errorlevel 1 goto :pip_fail

echo.
echo [2/2] Mengompilasi laptop_auditor.py menjadi LaptopAuditor.exe...
%PY_CMD% -m PyInstaller --noconfirm --onefile --windowed --name "LaptopAuditor" laptop_auditor.py

if exist "dist\LaptopAuditor.exe" goto :success
goto :build_fail

:no_python
echo [INFO] Python belum ditemukan di komputer ini.
echo.
set /p "ASK=Apakah ingin instal Python 3.12 otomatis sekarang via winget? (Y/N): "
if /i "%ASK%"=="Y" goto :install_python
echo.
echo Silakan instal Python manual dari https://www.python.org/downloads/
echo PENTING: Centang kotak "Add python.exe to PATH" saat instalasi!
start "" "https://www.python.org/downloads/"
goto :end

:install_python
echo.
echo Menginstal Python 3.12 melalui winget (mohon tunggu)...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
    echo [GAGAL] winget tidak tersedia/gagal. Membuka halaman download Python...
    start "" "https://www.python.org/downloads/"
    goto :end
)
echo.
echo Instalasi selesai! Tutup jendela ini lalu klik dua kali build_portable_exe.bat lagi.
goto :end

:no_script
echo [ERROR] File laptop_auditor.py tidak ditemukan di folder ini!
echo Pastikan build_portable_exe.bat berada di folder yang sama dengan laptop_auditor.py.
goto :end

:pip_fail
echo [ERROR] Gagal memasang PyInstaller. Pastikan koneksi internet aktif.
goto :end

:build_fail
echo [GAGAL] Proses build tidak menghasilkan dist\LaptopAuditor.exe.
goto :end

:success
echo.
echo ============================================================
echo   BERHASIL! File portable ada di:
echo   %CD%\dist\LaptopAuditor.exe
echo.
echo   Copy file tersebut ke flashdisk untuk dipakai di laptop
echo   mana saja TANPA perlu instal Python lagi!
echo ============================================================

:end
echo.
pause
