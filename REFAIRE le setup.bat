@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================================
echo   Regeneration de l'installateur "Pointage Facture"
echo   (a faire seulement si tu ajoutes une NOUVELLE librairie ;
echo    pour une simple modif de code, pas besoin -- voir LISEZ-MOI)
echo ==========================================================
echo.
echo [1/2] Compilation du lanceur + librairies... patiente quelques minutes
python -m PyInstaller --onedir --noconsole --clean --noconfirm ^
  --name "Pointage Facture LC COFFRAGES" ^
  --collect-all uvicorn --collect-all anthropic --collect-all pymupdf --collect-all fitz ^
  --collect-all fastapi --collect-all pydantic --collect-all certifi --collect-all httpx ^
  --hidden-import fitz --hidden-import httpx --hidden-import tkinter --hidden-import _tkinter ^
  --distpath "dist_rapide" --workpath "build2" --specpath "spec2" ^
  "app.py"
if errorlevel 1 goto erreur

echo.
echo [2/2] Fabrication de l'installateur...
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "installateur.iss"
if errorlevel 1 goto erreur

echo.
echo ==========================================================
echo   TERMINE !  Nouveau fichier a envoyer a la comptable :
echo   installateur\Installer Pointage Facture LC COFFRAGES.exe
echo ==========================================================
pause
exit /b 0

:erreur
echo.
echo *** ERREUR pendant la generation. Regarde les messages ci-dessus. ***
pause
exit /b 1
