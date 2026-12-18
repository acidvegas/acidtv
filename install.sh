#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# install.sh - set up ACID TV on Ubuntu or Debian with GNOME, run it from ~/acidtv as the user that logs in on the TV

set -e

DIR=$(dirname "$(readlink -f "$0")")
CORES="$HOME/.var/app/org.libretro.RetroArch/config/retroarch/cores"
YES=''
[ "$1" = '--yes' ] && YES=1 # Answer yes to every question

ask() {
	[ -n "$YES" ] && return 0
	printf '\n%s [Y/n] ' "$1"
	read -r answer
	case "$answer" in [nN]*) return 1 ;; esac
}

if [ "$(id -u)" = 0 ]; then
	echo 'Run this as the user that logs in on the TV, not as root. It asks for sudo when it needs it.'
	exit 1
fi

if [ "$DIR" != "$HOME/acidtv" ]; then
	echo "Clone the repo to $HOME/acidtv first, the service and autostart files expect it there"
	exit 1
fi

cd "$DIR"
. /etc/os-release

[ -f .env ]        || cp .env.example .env
[ -f config.json ] || cp config.example.json config.json

echo 'Installing packages (needs sudo)...'
case " $ID $ID_LIKE " in
	*' debian '*|*' ubuntu '*)
		PACKAGES='python3 curl unzip mpv flatpak wireplumber pipewire-bin libnotify-bin'
		if [ ! -x /snap/bin/firefox ] && ! command -v firefox >/dev/null && ! command -v firefox-esr >/dev/null; then
			[ "$ID" = 'debian' ] && PACKAGES="$PACKAGES firefox-esr"
		fi
		sudo apt-get update -qq
		sudo apt-get install -y $PACKAGES
		if [ "$ID" = 'ubuntu' ] && [ ! -x /snap/bin/firefox ] && ! command -v firefox >/dev/null; then
			sudo snap install firefox
		fi
		;;
	*)
		echo "  $NAME is not Ubuntu or Debian. Install these yourself: python3, curl, unzip, mpv, flatpak, wireplumber (wpctl, pw-dump) and Firefox"
		;;
esac

if ask 'Install RetroArch and its cores for the retro consoles?'; then
	flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
	flatpak install --user -y --noninteractive flathub org.libretro.RetroArch
	mkdir -p "$CORES"
	TEMP=$(mktemp)
	for core in nestopia snes9x mupen64plus_next gambatte mgba pcsx_rearmed ppsspp; do
		[ -f "$CORES/${core}_libretro.so" ] && continue
		echo "  downloading the $core core..."
		if curl -fsSL "https://buildbot.libretro.com/nightly/linux/$(uname -m)/latest/${core}_libretro.so.zip" -o "$TEMP"; then
			unzip -o -q "$TEMP" -d "$CORES"
		else
			echo "  could not download $core, get it later from RetroArch's Online Updater"
		fi
	done
	rm -f "$TEMP"
	for console in nes snes n64 gbc gba psx psp; do
		mkdir -p "$HOME/Games/ROMs/$console" "$HOME/Games/covers/$console"
	done
	echo "  put your ROMs in $HOME/Games/ROMs, one folder per console"
fi

command -v steam >/dev/null || flatpak info com.valvesoftware.Steam >/dev/null 2>&1 || echo '
Steam is not installed. It is optional: on Ubuntu run "sudo apt install steam-installer", on Debian follow https://wiki.debian.org/Steam'

echo
echo 'Installing the server and the kiosk...'
mkdir -p ~/.config/systemd/user ~/.config/autostart ~/.local/share/applications
cp system/acidtv.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable acidtv
systemctl --user restart acidtv
sed "s#@HOME@#$HOME#" system/acidtv.desktop > ~/.config/autostart/acidtv.desktop
sed "s#@HOME@#$HOME#" system/acidtv.desktop | grep -v '^X-GNOME-Autostart' > ~/.local/share/applications/acidtv.desktop # So it can be opened again from the app grid after Desktop

echo 'Adding uBlock Origin to Firefox (needs sudo)...'
sudo mkdir -p /etc/firefox/policies
sudo python3 -I - /etc/firefox/policies/policies.json <<'EOF'
import json, os, sys
path = sys.argv[1]
data = json.load(open(path)) if os.path.exists(path) else {}
data.setdefault('policies', {}).setdefault('ExtensionSettings', {}).setdefault('uBlock0@raymondhill.net', { # Keep every other policy
	'installation_mode': 'force_installed',
	'install_url': 'https://addons.mozilla.org/firefox/downloads/latest/ublock-origin/latest.xpi'
})
open(path, 'w').write(json.dumps(data, indent=2) + '\n')
EOF

echo 'Adding the kiosk Back button script to Firefox (needs sudo)...'
sudo install -D -m 644 system/firefox/acidtv.cfg /etc/firefox/acidtv.cfg
sudo install -D -m 644 system/firefox/acidtv-pref.js /etc/firefox/defaults/pref/acidtv.js

echo 'Installing the mpv settings for local videos...'
if [ -e ~/.config/mpv/mpv.conf ] || [ -e ~/.config/mpv/input.conf ]; then
	echo '  ~/.config/mpv already has settings, leaving them alone (see system/mpv)'
else
	mkdir -p ~/.config/mpv
	cp system/mpv/mpv.conf system/mpv/input.conf ~/.config/mpv/
fi

if command -v gnome-shell >/dev/null; then
	VERSION=$(gnome-shell --version | grep -o '[0-9]*' | head -1)
	[ "$VERSION" -lt 46 ] && echo "  GNOME $VERSION is too old for the ACID TV extension (46 or newer), the BACK button will not work"
	echo 'Installing the GNOME extensions...'
	EXTENSIONS=~/.local/share/gnome-shell/extensions
	mkdir -p "$EXTENSIONS"
	rm -rf "$EXTENSIONS/acidtv-focus@acidvegas" "$EXTENSIONS/acidtv@acidvegas" "$EXTENSIONS/acidtv-voice@acidvegas" # Older versions and the ones being replaced
	cp -r gnome/acidtv@acidvegas "$EXTENSIONS/"
	WANTED='acidtv@acidvegas'
	if [ -x ~/whisper.cpp/build/bin/whisper-cli ]; then
		cp -r gnome/acidtv-voice@acidvegas "$EXTENSIONS/"
		WANTED="$WANTED acidtv-voice@acidvegas"
	else
		echo '  skipping voice typing, whisper.cpp is not built in ~/whisper.cpp'
	fi
	python3 - $WANTED <<'EOF'
import ast, subprocess, sys
enabled = ast.literal_eval(subprocess.check_output(['gsettings', 'get', 'org.gnome.shell', 'enabled-extensions'], text=True).replace('@as ', ''))
enabled = [uuid for uuid in enabled if not uuid.startswith('acidtv')] + sys.argv[1:]
subprocess.run(['gsettings', 'set', 'org.gnome.shell', 'enabled-extensions', str(enabled)], check=True)
EOF

	if ask 'Make this PC act like a TV: log in by itself, no lock screen, no sleep, no blank screen, no notification popups?'; then
		gsettings set org.gnome.desktop.screensaver lock-enabled false
		gsettings set org.gnome.desktop.session idle-delay 0
		gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'
		gsettings set org.gnome.desktop.notifications show-banners false
		for conf in /etc/gdm3/custom.conf /etc/gdm3/daemon.conf; do
			[ -f "$conf" ] || continue
			sudo python3 -I - "$conf" "$USER" <<'EOF'
import re, sys
path, user = sys.argv[1:]
lines = open(path).read().splitlines()
if '[daemon]' not in [line.strip() for line in lines]:
	lines.append('[daemon]')
start = [line.strip() for line in lines].index('[daemon]')
end   = next((n for n in range(start + 1, len(lines)) if lines[n].strip().startswith('[')), len(lines))
keep  = [line for line in lines[start + 1:end] if not re.match(r'\s*#?\s*AutomaticLogin(Enable)?\s*=', line)] # Edit only these two keys, keep every comment
lines[start + 1:end] = ['AutomaticLoginEnable=true', f'AutomaticLogin={user}'] + keep
open(path, 'w').write('\n'.join(lines) + '\n')
EOF
			echo "  automatic login turned on for $USER in $conf"
			break
		done
	fi
else
	echo '  GNOME is not installed: the BACK button and the phone remote keys need the GNOME extension'
fi

echo 'Installing the remote helper (needs sudo)...'
if [ -f /etc/systemd/system/backkey.service ]; then # Replaced by the remote helper
	sudo systemctl disable --now backkey
	sudo rm -f /etc/systemd/system/backkey.service /usr/local/lib/acidtv/backkey.py
fi
sudo install -D -m 644 system/remote.py /usr/local/lib/acidtv/remote.py
sed -e "s#@HOME@#$HOME#" -e "s#@USER@#$USER#" system/remote.service | sudo tee /etc/systemd/system/acidtv-remote.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable acidtv-remote
sudo systemctl restart acidtv-remote

if command -v ufw >/dev/null && sudo ufw status | grep -q 'Status: active'; then
	PHONE=$(sed -n 's/^PHONE_PORT=//p' .env)
	echo "
The firewall is on. To use the phone remote, allow its port: sudo ufw allow ${PHONE:-8081}/tcp"
fi

echo "
Done. Log out and back in (or restart) and ACID TV opens fullscreen, then walks you through a quick setup on the TV."
