@echo off
rem Gera o .exe (pasta "PoE2 Item Advisor") com o PyInstaller.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name "PoE2 Item Advisor" ^
  --icon "%~dp0assets\icone.ico" ^
  --add-data "%~dp0assets\icone.ico;assets" --add-data "%~dp0assets\icone.png;assets" --add-data "%~dp0assets\ui;assets\ui" --add-data "%~dp0assets\fonts;assets\fonts" ^
  --add-data "%~dp0pob_engine\_SimpleGraphic.def.lua;pob_engine" ^
  --collect-submodules winrt --collect-submodules pob_engine ^
  --distpath "%~1" --workpath "%~2" --specpath "%~2" "%~dp0main.py"
