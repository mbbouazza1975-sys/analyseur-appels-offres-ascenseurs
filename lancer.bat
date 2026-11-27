@echo off
rem Analyseur d'appels d'offres ascenseurs - lancement depuis le code source (hors ligne, sans IA)
cd /d "%~dp0"
start "" pythonw -m tender_analyzer %*
