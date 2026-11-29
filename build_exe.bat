@echo off
rem Build Talk2Text, install it to %LOCALAPPDATA%\Programs\Talk2Text and make the friends zip.
rem Builds in %TEMP%. GPU libraries are NOT bundled any more: the app downloads
rem them on PCs with an NVIDIA card ("fast engine" card), which keeps the zip small.
cd /d "%~dp0"
set PY=py -3.14
set OUT=%TEMP%\t2t-build
set ZIP=%~dp0Talk2Text.zip

echo [1/4] fallback speech model...
%PY% "%~dp0tools\fetch_model.py" || exit /b 1

echo [2/4] building exe...
%PY% -m PyInstaller --noconfirm --windowed --name Talk2Text --icon "%~dp0assets\icon.ico" ^
  --distpath "%OUT%\dist" --workpath "%OUT%\work" --specpath "%OUT%" ^
  --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all av ^
  --add-data "%~dp0assets;assets" ^
  --exclude-module torch --exclude-module torchaudio --exclude-module torchvision ^
  --exclude-module llvmlite --exclude-module numba --exclude-module pyarrow ^
  --exclude-module pandas --exclude-module lxml --exclude-module scipy ^
  --exclude-module matplotlib --exclude-module IPython --exclude-module jedi ^
  --exclude-module customtkinter --exclude-module pytest --exclude-module nvidia ^
  "%~dp0run_gui.py" || exit /b 1
copy /y "FRIENDS README.txt" "%OUT%\dist\Talk2Text\READ ME FIRST.txt" >nul

echo [3/4] installing to %LOCALAPPDATA%\Programs\Talk2Text ...
taskkill /im AquaLocal.exe /f >nul 2>&1
taskkill /im Talk2Text.exe /f >nul 2>&1
robocopy "%OUT%\dist\Talk2Text" "%LOCALAPPDATA%\Programs\Talk2Text" /MIR /NFL /NDL /NJH /NP >nul
if %ERRORLEVEL% GEQ 8 (echo install copy failed & exit /b 1)

echo [4/4] friends zip...
%PY% "%~dp0tools\make_zip.py" "%OUT%\dist\Talk2Text" "%ZIP%" || exit /b 1
echo done.
