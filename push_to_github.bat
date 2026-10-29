@echo off
chcp 65001 >nul
echo ======================================================================
echo  [GITHUB DEPLOY] ЖОБАНЫ GITHUB-ҚА ЖҮКТЕУ КӨМЕКШІСІ
echo ======================================================================
echo.
echo Сіздің жүйедегі GitHub пайдаланушыңыз: BAHON33
echo.
echo 1-ҚАДАМ: Браузерде https://github.com/new сілтемесін ашыңыз.
echo 2-ҚАДАМ: Repository name жеріне жоба атын жазыңыз:
echo          highload-scalable-architecture
echo 3-ҚАДАМ: "Create repository" батырмасын басыңыз.
echo.
set /p REPO_URL="4-ҚАДАМ: Шыққан репозиторий сілтемесін осында қойыңыз: "

if "%REPO_URL%"=="" (
    echo [!] Сілтеме енгізілмеді. Тоқтатылды.
    pause
    exit /b
)

git remote remove origin 2>nul
git remote add origin %REPO_URL%
git branch -M main
echo.
echo [*] GitHub-қа файлдар жүктелуде (git push -u origin main)...
git push -u origin main

if %ERRORLEVEL% EQU 0 (
    echo.
    echo ======================================================================
    echo  [OK] ҚҰТТЫҚТАЙМЫЗ! ЖОБА GITHUB-ҚА СӘТТІ ЖҮКТЕЛДІ!
    echo ======================================================================
) else (
    echo.
    echo [!] Жүктеу кезінде қате орын алды. GitHub кіру деректерін тексеріңіз.
)
pause
