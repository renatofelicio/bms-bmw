@echo off
rem Gera build\exe\BMS BMW.exe. Se existir a pasta "BMS BMW - versao final", substitui la o .exe
rem (os dados e o perfil dessa pasta ficam como estao). Feche a app antes.
cd /d "%~dp0"
set PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe
if not exist "%PY%" set PY=python
"%PY%" -m pip install --quiet pyinstaller
"%PY%" -m PyInstaller --noconfirm --clean --onefile --noconsole --name "BMS BMW" --distpath build\exe --workpath build\tmp --specpath build ^
  --add-data "%~dp0bmsapp\estatico;bmsapp/estatico" --add-data "%~dp0bmsapp\perfis\bmw_ev.json;bmsapp/perfis" --add-data "%~dp0bmsapp\perfis\bmw_i3.json;bmsapp/perfis" --add-data "%~dp0bmsapp\modelos;bmsapp/modelos" bms_bmw.py
if exist "BMS BMW - versao final\" copy /y "build\exe\BMS BMW.exe" "BMS BMW - versao final\BMS BMW.exe"
pause
