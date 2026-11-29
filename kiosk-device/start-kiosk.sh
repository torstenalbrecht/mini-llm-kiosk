#!/usr/bin/env bash
# Startet Chromium im Kiosk-Modus (Raspberry Pi OS / Debian / Ubuntu).
#   KIOSK_URL=https://llm.example.org ./start-kiosk.sh
# Parameter in der URL:
#   kiosk=1   Kiosk-Modus (Pflicht)
#   idle=90   Sekunden ohne Bedienung bis zum Zurücksetzen
#   demo=22   Sekunden zwischen zwei Demo-Durchläufen im Leerlauf
set -euo pipefail

URL="${KIOSK_URL:-http://localhost:8000}/?kiosk=1&idle=${KIOSK_IDLE:-90}&demo=${KIOSK_DEMO:-22}"
BROWSER="$(command -v chromium || command -v chromium-browser || command -v google-chrome)"

# Bildschirmschoner und Energiesparen aus (X11)
if command -v xset >/dev/null && [ -n "${DISPLAY:-}" ]; then
  xset s off; xset -dpms; xset s noblank
fi
# Mauszeiger ausblenden, wenn er still steht (Paket: unclutter)
command -v unclutter >/dev/null && (unclutter -idle 2 &)

# Absturz-Hinweis "Chromium wurde nicht korrekt beendet" unterdrücken
PREFS="$HOME/.config/chromium/Default/Preferences"
[ -f "$PREFS" ] && sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PREFS"

exec "$BROWSER" \
  --kiosk "$URL" \
  --incognito \
  --noerrdialogs --disable-infobars --no-first-run \
  --disable-translate --disable-features=Translate,TranslateUI \
  --disable-pinch --overscroll-history-navigation=0 \
  --disable-session-crashed-bubble --check-for-update-interval=31536000 \
  --autoplay-policy=no-user-gesture-required
