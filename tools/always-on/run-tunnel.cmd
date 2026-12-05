@echo off
rem Cloudflare Tunnel "homeostat-engine": engine.maybaah.com -> http://127.0.0.1:8000 (ingress is set on the Cloudflare side).
rem The run token is not in the repo: %LOCALAPPDATA%\homeostat\tunnel-token.
set "RUN_DIR=%LOCALAPPDATA%\homeostat"
set "CLOUDFLARED=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
:loop
"%CLOUDFLARED%" tunnel --no-autoupdate run --token-file "%RUN_DIR%\tunnel-token" >> "%RUN_DIR%\tunnel.log" 2>&1
ping -n 6 127.0.0.1 >nul
goto loop
