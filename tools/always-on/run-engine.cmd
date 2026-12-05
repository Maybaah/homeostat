@echo off
rem Keeps the engine running with every LLM path off. HOMEOSTAT_LLM=local alone is not enough:
rem /engine/fridge/analyze?path=claude|gemini overrides it per request, so both providers are made unreachable.
cd /d "%~dp0..\.."
set "RUN_DIR=%LOCALAPPDATA%\homeostat"
if not exist "%RUN_DIR%" mkdir "%RUN_DIR%"
set "HOMEOSTAT_LLM=local"
set "HOMEOSTAT_CLAUDE_BIN=%RUN_DIR%\claude-disabled"
set "HOMEOSTAT_WORKER_URL=http://127.0.0.1:9"
:loop
uv run --project engine python -m homeostat --host 127.0.0.1 --port 8000 --log-level warning >> "%RUN_DIR%\engine.log" 2>&1
ping -n 6 127.0.0.1 >nul
goto loop
