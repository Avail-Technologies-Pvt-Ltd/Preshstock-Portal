@echo off
TITLE FreshStock Portal - 1-Click Push (GitHub, Docker Hub ^& AWS)
setlocal enabledelayedexpansion

cd /d "%~dp0"

where git >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Git is not installed or not in PATH.
    pause
    exit /b 1
)

if not exist ".git" (
    echo [*] Initializing Git repository...
    git init
    git branch -M main
)

git remote get-url origin >nul 2>&1
if %ERRORLEVEL% neq 0 (
    set /p "GIT_REMOTE=Enter GitHub repository URL for FreshStock Portal: "
    if not "!GIT_REMOTE!"=="" (
        git remote add origin !GIT_REMOTE!
    ) else (
        echo [ERROR] No remote URL provided. Aborting.
        pause
        exit /b 1
    )
)

for /f "tokens=*" %%i in ('git branch --show-current 2^>nul') do set CURRENT_BRANCH=%%i
if "%CURRENT_BRANCH%"=="" set CURRENT_BRANCH=main

set "CURR_VER=1.0.0"
if exist "version.txt" (
    set /p CURR_VER=<version.txt
    set "CURR_VER=!CURR_VER: =!"
)

for /f "tokens=*" %%v in ('powershell -NoProfile -Command "$v = '%CURR_VER%'.Trim().TrimStart('v'); $parts = $v.Split('.'); if ($parts.Length -eq 3) { $p = ([int]$parts[2]) + 1; $parts[0] + '.' + $parts[1] + '.' + $p } else { '1.0.1' }"') do set "NEXT_VER=%%v"

echo Current Version : %CURR_VER%
echo Suggested Next  : %NEXT_VER%
set "USER_VER="
set /p "USER_VER=Enter release version [Press Enter for %NEXT_VER%]: "
if "!USER_VER!"=="" set "USER_VER=%NEXT_VER%"

for /f "tokens=*" %%v in ('powershell -NoProfile -Command "'!USER_VER!'.Trim().TrimStart('v')"') do set "CLEAN_VER=%%v"
set "TAG_NAME=v!CLEAN_VER!"
echo !CLEAN_VER!> "version.txt"

set "COMMIT_MSG=%*"
if not defined COMMIT_MSG (
    set /p "COMMIT_MSG=Enter commit message [Press Enter for 'Release !TAG_NAME!']: "
    if not defined COMMIT_MSG set "COMMIT_MSG=Release !TAG_NAME!"
)

echo [1/4] Running automated PostgreSQL tests before push...
call run_tests.bat
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Automated tests failed. Push aborted.
    pause
    exit /b 1
)

echo [2/4] Staging & committing...
git add -A
git commit -m "!COMMIT_MSG!" || echo No changes to commit; tagging current HEAD.

echo [3/4] Tagging !TAG_NAME!...
git tag -fa !TAG_NAME! -m "Release !TAG_NAME!"

echo [4/4] Pushing to GitHub...
git push origin %CURRENT_BRANCH% !TAG_NAME! --force
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Git push failed.
    pause
    exit /b 1
)

echo [OK] Pushed !TAG_NAME! — GitHub Actions is now building and deploying!
pause
endlocal
