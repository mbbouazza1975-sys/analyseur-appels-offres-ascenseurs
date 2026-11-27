@echo off
rem Construit l'executable Windows autonome dans dist\AnalyseurAO\ et le ZIP portable dans dist\
cd /d "%~dp0"
python -m pytest -q -p no:cacheprovider tests || (echo TESTS EN ECHEC - construction annulee & pause & exit /b 1)
python -m PyInstaller --noconfirm --clean --windowed --name AnalyseurAO ^
  --add-data "tender_analyzer\regles.yaml;tender_analyzer" ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml ^
  --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization ^
  --exclude-module tkinter --exclude-module pytest --exclude-module pymupdf.layout --exclude-module onnxruntime ^
  lancer_app.py
rem Aucun modele neuronal : on retire les modeles de mise en page de PyMuPDF (non utilises)
if exist "dist\AnalyseurAO\_internal\pymupdf\layout" rmdir /s /q "dist\AnalyseurAO\_internal\pymupdf\layout"
copy /y "tender_analyzer\regles.yaml" "dist\AnalyseurAO\regles.yaml" >nul
copy /y "MODE D'EMPLOI.txt" "dist\AnalyseurAO\" >nul
if exist tessdata xcopy /e /i /y tessdata "dist\AnalyseurAO\tessdata" >nul
powershell -NoProfile -Command "Compress-Archive -Path 'dist\AnalyseurAO' -DestinationPath 'dist\AnalyseurAO-Windows.zip' -Force"
echo.
echo Termine : dist\AnalyseurAO\AnalyseurAO.exe
echo ZIP portable : dist\AnalyseurAO-Windows.zip
