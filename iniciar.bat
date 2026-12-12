@echo off
setlocal EnableExtensions
title cClass Auditor AI - Ambiente local

rem Sempre trabalha a partir da pasta onde este arquivo esta localizado.
pushd "%~dp0" || exit /b 1

set "VENV_DIR=%CD%\.venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "TEST_ONLY=0"
set "STREAMLIT_PORT=8501"

if /I "%~1"=="--test-only" set "TEST_ONLY=1"
if defined CCLASS_PORT set "STREAMLIT_PORT=%CCLASS_PORT%"
set "UV_EXE=%USERPROFILE%\.local\bin\uv.exe"
if exist "%UV_EXE%" goto uv
set "UV_EXE=uv.exe"
where uv.exe >nul 2>&1 && goto uv
goto preparar

:uv
"%UV_EXE%" run --with-requirements requirements.txt --with pytest python -m pytest -q tests
if errorlevel 1 goto falha
if "%TEST_ONLY%"=="1" goto sucesso
"%UV_EXE%" run --with-requirements requirements.txt python -m streamlit run app.py --server.address 127.0.0.1 --server.port "%STREAMLIT_PORT%" --browser.gatherUsageStats false
if errorlevel 1 goto falha
goto sucesso

:preparar

echo ========================================================
echo          cClass Auditor AI - Teste local
echo ========================================================
echo.

echo [1/4] Preparando o ambiente Python...
if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" --version >nul 2>&1 && goto ambiente_pronto
    set "VENV_DIR=%LOCALAPPDATA%\Nascel\AuditorFiscalV4"
    set "VENV_PYTHON=%LOCALAPPDATA%\Nascel\AuditorFiscalV4\Scripts\python.exe"
)
if exist "%VENV_PYTHON%" goto ambiente_pronto

echo Localizando o Python...
set "PYTHON_EXE="
set "PYTHON_ARGS="

where py >nul 2>&1
if not errorlevel 1 (
    py -3 --version >nul 2>&1
    if not errorlevel 1 (
        set "PYTHON_EXE=py"
        set "PYTHON_ARGS=-3"
    )
)

if not defined PYTHON_EXE (
    where python >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=python"
)

rem Ultimo recurso para computadores que executam pelo Codex Desktop.
if not defined PYTHON_EXE if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" set "PYTHON_EXE=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

if not defined PYTHON_EXE (
    echo.
    echo [ERRO] Python 3 nao foi encontrado.
    echo Instale o Python 3.12 ou superior em https://www.python.org/downloads/
    echo Marque a opcao "Add Python to PATH" durante a instalacao.
    goto falha
)

echo Criando ambiente virtual em "%VENV_DIR%"...
"%PYTHON_EXE%" %PYTHON_ARGS% -m venv "%VENV_DIR%"
if errorlevel 1 (
    echo [ERRO] Nao foi possivel criar o ambiente virtual.
    goto falha
)

:ambiente_pronto
echo Python do ambiente:
"%VENV_PYTHON%" --version
if errorlevel 1 goto falha

echo.
echo [2/4] Instalando ou atualizando dependencias...
"%VENV_PYTHON%" -m pip install --disable-pip-version-check -r requirements.txt pytest
if errorlevel 1 (
    echo [ERRO] Falha ao instalar as dependencias.
    echo Verifique sua conexao com a internet e tente novamente.
    goto falha
)

echo.
echo [3/4] Executando testes automatizados...
"%VENV_PYTHON%" -m pytest -q tests
if errorlevel 1 (
    echo.
    echo [ERRO] Os testes falharam. O aplicativo nao sera iniciado.
    goto falha
)

echo.
echo [OK] Todos os testes foram aprovados.
if "%TEST_ONLY%"=="1" goto sucesso

echo.
echo [4/4] Iniciando em http://127.0.0.1:%STREAMLIT_PORT%
echo Pressione Ctrl+C para encerrar.
echo.
"%VENV_PYTHON%" -m streamlit run app.py ^
    --server.address 127.0.0.1 ^
    --server.port "%STREAMLIT_PORT%" ^
    --browser.gatherUsageStats false

if errorlevel 1 goto falha
goto sucesso

:falha
echo.
echo Execucao interrompida.
if not defined CCLASS_NO_PAUSE pause
popd
exit /b 1

:sucesso
echo.
echo Processo concluido com sucesso.
if "%TEST_ONLY%"=="1" if not defined CCLASS_NO_PAUSE pause
popd
exit /b 0
