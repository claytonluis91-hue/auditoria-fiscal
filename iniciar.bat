@echo off
setlocal
title cClass Auditor AI
pushd "%~dp0" || goto :pasta
echo ========================================================
echo          Iniciando o cClass Auditor AI...
echo ========================================================
echo.
echo Aguarde enquanto o Streamlit abre o navegador...
echo Na primeira execucao, a preparacao pode levar alguns minutos.
echo.

set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
if exist "%UV_EXE%" goto :uv
set "UV_EXE=uv.exe"
where uv.exe >nul 2>&1 && goto :uv

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import streamlit" >nul 2>&1 && goto :venv
)
python -c "import streamlit" >nul 2>&1 && goto :python
echo Nao encontrei o uv nem um Python com Streamlit.
echo Instale o uv com winget install --id astral-sh.uv -e
goto :erro

:uv
"%UV_EXE%" run --with-requirements requirements.txt python -m streamlit run app.py
goto :fim

:venv
".venv\Scripts\python.exe" -m streamlit run app.py
goto :fim

:python
python -m streamlit run app.py

:fim
if errorlevel 1 goto :erro
popd
exit /b 0

:erro
popd
echo Falha ao iniciar. Confira a mensagem acima.
pause
exit /b 1

:pasta
echo Nao foi possivel acessar a pasta do projeto.
pause
exit /b 1
