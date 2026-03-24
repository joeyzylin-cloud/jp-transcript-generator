@echo off
echo ============================================
echo  JP Transcript Generator - Setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python found

:: Check ffmpeg
ffmpeg -version >nul 2>&1
if errorlevel 1 (
    echo [WARN] ffmpeg not in PATH. Attempting install via winget...
    winget install Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo [ERROR] ffmpeg install failed. Please install manually: https://ffmpeg.org/download.html
        pause
        exit /b 1
    )
)
echo [OK] ffmpeg found

:: Install deno (required by yt-dlp for YouTube)
where deno >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing deno (required by yt-dlp for YouTube)...
    powershell -Command "irm https://deno.land/install.ps1 | iex"
)
echo [OK] deno found

:: Install Python dependencies
echo.
echo [INFO] Installing Python dependencies...
cd /d "%~dp0server"
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies
    pause
    exit /b 1
)
echo [OK] Dependencies installed

:: CUDA check
echo.
python -c "import ctranslate2; print('[OK] CUDA support:', 'cuda' if 'cuda' in ctranslate2.get_supported_compute_types('cuda') else 'not available')" 2>nul || echo [INFO] Running on CPU mode (install CUDA toolkit for GPU acceleration)

echo.
echo ============================================
echo  Setup complete!
echo ============================================
echo.
echo  To start the server, run:
echo    start-server.bat
echo.
echo  Then load the Chrome extension:
echo    1. Open chrome://extensions/
echo    2. Enable Developer mode
echo    3. Load unpacked -^> select "extension" folder
echo.
pause
