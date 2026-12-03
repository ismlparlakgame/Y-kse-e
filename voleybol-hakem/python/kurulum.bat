@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Voleybol Hakem - Kurulum ===
set PY=
py -3 --version >nul 2>nul && set PY=py -3
if not defined PY python --version >nul 2>nul && set PY=python
if not defined PY (
  echo Python bulunamadi. python.org adresinden Python 3.11 veya ustunu kurun.
  echo Kurarken "Add python.exe to PATH" kutusunu isaretlemeyi unutmayin.
  pause
  exit /b 1
)
%PY% -m venv .venv || (echo Sanal ortam olusturulamadi. & pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || (echo Paketler kurulamadi. Internet baglantisini kontrol edin. & pause & exit /b 1)
echo.
echo Kurulum tamamlandi. Simdi demo.bat ile sistemi kamerasiz deneyebilirsiniz.
pause
