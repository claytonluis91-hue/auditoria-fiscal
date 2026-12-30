@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
where uv >nul 2>&1
if errorlevel 1 goto semuv
echo Iniciando o Auditor Nascel em Django...
uv run --no-project --with-requirements requirements.txt python -B iniciar.py
if errorlevel 1 goto falha
exit /b 0

:semuv
echo Instale o uv ou use a instalacao manual descrita no README.md.
:falha
echo A inicializacao nao foi concluida. Confira a mensagem acima.
pause
exit /b 1
