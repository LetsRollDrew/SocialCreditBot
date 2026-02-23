@echo off

pip --version > nul 2>&1
if %errorlevel% neq 0 (
    echo pip is not installed, install Python + pip
    exit /b 1
)

pip install -r requirements.txt

