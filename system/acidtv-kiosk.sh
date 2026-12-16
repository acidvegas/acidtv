#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# acidtv-kiosk.sh - open the home screen in a fullscreen kiosk Firefox with its own profile

DIR=$(dirname "$(readlink -f "$0")")
PORT=$(sed -n 's/^PORT=//p' "$DIR/../.env" 2>/dev/null)
URL="http://127.0.0.1:${PORT:-8080}/"

# Each kind of Firefox can only use a profile inside its own sandbox
if [ -x /snap/bin/firefox ]; then
	FIREFOX="/snap/bin/firefox"
	PROFILE="$HOME/snap/firefox/common/acidtv-profile"
elif command -v firefox >/dev/null; then
	FIREFOX="firefox"
	PROFILE="$HOME/.local/share/acidtv-profile"
elif command -v firefox-esr >/dev/null; then
	FIREFOX="firefox-esr"
	PROFILE="$HOME/.local/share/acidtv-profile"
elif flatpak info org.mozilla.firefox >/dev/null 2>&1; then
	FIREFOX="flatpak run org.mozilla.firefox"
	PROFILE="$HOME/.var/app/org.mozilla.firefox/acidtv-profile"
else
	notify-send 'ACID TV' 'Firefox is not installed, run install.sh again' 2>/dev/null
	exit 1
fi

if pgrep -f -- "--kiosk --profile $PROFILE" >/dev/null; then # Already open, bring it back if Desktop minimized it
	python3 -I -c 'import os, socket; s = socket.socket(socket.AF_UNIX); s.connect(os.environ["XDG_RUNTIME_DIR"] + "/acidtv.sock"); s.sendall(b"{\"restore\": \"kiosk\"}\n")' 2>/dev/null
	exit 0
fi

mkdir -p "$PROFILE/chrome"
cp "$DIR/firefox/user.js" "$PROFILE/user.js"
echo "user_pref(\"browser.startup.homepage\", \"$URL\");" >> "$PROFILE/user.js"
cp "$DIR/firefox/userChrome.css" "$PROFILE/chrome/userChrome.css"
rm -f "$PROFILE/sessionstore.jsonlz4" "$PROFILE"/sessionstore-backups/* # Start on one tab, the tab bar is hidden so restored tabs would pile up unseen

for i in $(seq 30); do
	curl -s -o /dev/null -m 2 "$URL" && break
	sleep 1
done

exec $FIREFOX --new-instance --kiosk --profile "$PROFILE" "$URL"
