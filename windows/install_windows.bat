@echo off
setlocal
cd /d "%~dp0\.."

echo [..] MiniSkydive Windows 10/11 Installer
if not defined PYTHON_EXE set "PYTHON_EXE=python"

if not exist ".venv\Scripts\python.exe" (
    "%PYTHON_EXE%" -c "import sys; sys.exit(sys.version_info < (3, 11))"
    if errorlevel 1 (
        echo [ERROR] Set PYTHON_EXE to the path of Python 3.11 or newer.
        exit /b 1
    )
    echo [..] Creating virtual environment .venv...
    "%PYTHON_EXE%" -m venv .venv || exit /b 1
)

echo [..] Installing MiniSkydive brain + local SenseVoice ASR + Windows companion dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip || exit /b 1
".venv\Scripts\python.exe" -m pip install -e . mss || exit /b 1
rem Only the bundled ONNX model is used, not the PyTorch runtime.
if not exist "models\silero_vad.onnx" (
    ".venv\Scripts\python.exe" -m pip install --no-deps silero-vad || exit /b 1
)

if exist "windows\liquid\build.ps1" (
    powershell.exe -NoProfile -File "windows\liquid\build.ps1"
    if errorlevel 1 echo [WARN] Liquid build unavailable, using the Tk panel.
)
echo [OK] Installation complete! Run windows\start_windows.bat to launch MiniSkydive.
