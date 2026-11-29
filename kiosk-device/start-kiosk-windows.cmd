@echo off
REM Startet Microsoft Edge im Vollbild-Kiosk (Windows 10/11).
REM Für einen echten Kiosk mit gesperrtem Konto: Einstellungen > Konten > Andere Benutzer > Kiosk einrichten
REM (zugewiesener Zugriff) und dort Edge mit dieser URL wählen.
set URL=https://llm.example.org/?kiosk=1^&idle=90^&demo=22
start "" msedge --kiosk "%URL%" --edge-kiosk-type=fullscreen --no-first-run --inprivate
