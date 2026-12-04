@echo off
rem Inicia a previa completa do Pingo Dock sem janela de console.
cd /d "%~dp0"
if not exist ".venv\pyvenv.cfg" (
    echo Criando ambiente virtual e instalando dependencias...
    python -m venv .venv || exit /b 1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0dev.py"
