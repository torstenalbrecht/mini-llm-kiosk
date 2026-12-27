@echo off
REM Starts Microsoft Edge as a full-screen kiosk (Windows 10/11).
REM For a real kiosk with a locked account: Settings > Accounts > Other users > Set up a kiosk
REM (assigned access), then choose Edge with this URL.
set URL=https://llm.example.org/?kiosk=1^&idle=90^&demo=22
start "" msedge --kiosk "%URL%" --edge-kiosk-type=fullscreen --no-first-run --inprivate
