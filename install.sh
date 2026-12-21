#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# install.sh - set up ACID TV on Ubuntu or Debian with GNOME, run it from ~/acidtv as the user that logs in on the TV

set -e

DIR=$(dirname "$(readlink -f "$0")")
CORES="$HOME/.var/app/org.libretro.RetroArch/config/retroarch/cores"
ROOT="${ACIDTV_ROOT:-}" # Prefix for the paths this only reads, tests point it at a made-up box. Writes never use it
RECORD=/usr/local/lib/acidtv/platform.json # What was found on this box, read by the server
STATE=/usr/local/lib/acidtv/xbox-drivers.json # Which Xbox drivers ACID TV installed, written by system/xbox-drivers.sh
NOT_INSTALLED=''  # What did not install, one indented line each, listed at the end
YES=''            # Answer yes to every question
FORCE=''          # full or light, chosen instead of detected
DRIVERS=''        # Install the Xbox controller drivers without asking
DETECT_ONLY=''    # Only print what was found
DUMP=''           # With --detect-only, write an anonymised test fixture of this box here
REMOVE_DRIVERS='' # Remove the Xbox controller drivers

usage() {
	echo 'usage: install.sh [--yes] [--full | --light] [--xbox-drivers] [--detect-only [--dump FILE]] [--remove-drivers]' >&2
	exit 2
}

while [ $# -gt 0 ]; do
	case "$1" in
		--yes)            YES=1 ;;
		--full|--light)   [ -n "$FORCE" ] && [ "$FORCE" != "${1#--}" ] && usage; FORCE=${1#--} ;;
		--xbox-drivers)   DRIVERS=1 ;;
		--detect-only)    DETECT_ONLY=1 ;;
		--dump)           [ $# -ge 2 ] || usage; DUMP=$2; shift ;;
		--remove-drivers) REMOVE_DRIVERS=1 ;;
		*)                usage ;;
	esac
	shift
done
if [ -n "$DUMP" ] && [ -z "$DETECT_ONLY" ]; then
	usage
fi
if [ -n "$REMOVE_DRIVERS" ] && [ -n "$DRIVERS$DETECT_ONLY" ]; then
	usage
fi
case "$DUMP" in ''|/*) ;; *) DUMP="$PWD/$DUMP" ;; esac # Relative to where it was run, before cd

ask() {
	[ -n "$YES" ] && return 0
	printf '\n%s [Y/n] ' "$1"
	read -r answer
	case "$answer" in [nN]*) return 1 ;; esac
}

ask_no() {
	[ -n "$YES" ] && return 1
	printf '\n%s [y/N] ' "$1"
	read -r answer || answer=''
	case "$answer" in [yY]*) return 0 ;; esac
	return 1
}

fact() { # One value of the record found on this box, printed as plain text, never run
	python3 -I system/detect.py get "$NEW_RECORD" "$1"
}

not_installed() { # Listed at the end under "Didn't install:", the run goes on
	NOT_INSTALLED="$NOT_INSTALLED  $1
"
}

if [ "$(id -u)" = 0 ]; then
	echo 'Run this as the user that logs in on the TV, not as root. It asks for sudo when it needs it.'
	exit 1
fi

if [ -n "$REMOVE_DRIVERS" ]; then # Only the removal: no detection, no summary, no other step
	cd "$DIR"
	exec sh system/xbox-drivers.sh remove
fi

if [ -z "$DETECT_ONLY" ] && [ "$DIR" != "$HOME/acidtv" ]; then
	echo "Clone the repo to $HOME/acidtv first, the service and autostart files expect it there"
	exit 1
fi

if ! command -v python3 >/dev/null && [ -n "$DETECT_ONLY" ]; then # It changes nothing, so it installs nothing
	echo '--detect-only needs python3 to look at this box: install python3 and run it again'
	exit 1
fi

if ! command -v python3 >/dev/null; then
	echo 'python3 is needed to look at this box, installing it (needs sudo)...'
	sudo apt-get install -y python3
	if ! command -v python3 >/dev/null; then
		echo 'python3 is still missing, install it and run this again'
		exit 1
	fi
fi

cd "$DIR"

NEW_RECORD=$(mktemp)
trap 'rm -f "$NEW_RECORD"' EXIT
if ! python3 -I system/detect.py record --root "${ROOT:-/}" ${FORCE:+--force "$FORCE"} --previous "$ROOT$RECORD" > "$NEW_RECORD"; then
	echo 'Could not look at this box, see the error above'
	exit 1
fi
ID=$(fact distro_id)
ID_LIKE=$(fact distro_like)
NAME=$(fact distro_name)
SUMMARY=$(python3 -I system/detect.py summary "$NEW_RECORD")

echo 'This box:'
printf '%s\n' "$SUMMARY" | sed 's/^/  /'
[ -n "$FORCE" ] && echo "  Warning: --$FORCE sets the tier by hand instead of detecting it, and later runs keep it until --full or --light changes it"

if [ -n "$DETECT_ONLY" ]; then
	if [ -n "$DUMP" ]; then
		python3 -I system/detect.py dump --root "${ROOT:-/}" "$DUMP"
		echo "Wrote an anonymised test fixture of this box to $DUMP"
	fi
	cat "$NEW_RECORD"
	exit 0
fi

echo 'Steps that need sudo:'
case " $ID $ID_LIKE " in
	*' ubuntu '*) echo '  install packages with apt, and Firefox with snap if it is missing' ;;
	*' debian '*) echo '  install packages with apt' ;;
esac
echo "  add uBlock Origin to Firefox's policy, and the kiosk Back button script to Firefox"
command -v gnome-shell >/dev/null && echo '  turn on automatic login in GDM, only if you say yes to acting like a TV'
[ -f "$ROOT/etc/systemd/system/backkey.service" ] && echo '  remove the old backkey service, the remote helper replaces it'
echo '  install the remote helper'
echo "  record this box in $RECORD"
command -v ufw >/dev/null && echo '  check whether the firewall is on'
if [ -n "$DRIVERS" ]; then
	echo '  install the Xbox controller drivers, without asking'
else
	echo '  install the Xbox controller drivers, only if you say yes'
fi
[ -f "$ROOT$STATE" ] && echo '  check the Secure Boot key for the Xbox drivers, and offer it to MOK Manager if it is not enrolled'

if [ -n "$(fact pi_model)" ]; then
	echo 'Raspberry Pi is untested until its own release'
	if [ "$(fact mem_total_kb)" -lt 3670016 ] && [ "$FORCE" != 'light' ]; then
		echo 'This Raspberry Pi has less than 3.5 GB of memory, add --light to install anyway'
		exit 1
	fi
fi

if ! ask 'Go ahead?'; then
	echo 'Stopped, nothing was installed'
	exit 0
fi

[ -f .env ]        || cp .env.example .env
[ -f config.json ] || cp config.example.json config.json

echo 'Installing packages (needs sudo)...'
case " $ID $ID_LIKE " in
	*' debian '*|*' ubuntu '*)
		PACKAGES='python3 curl unzip mpv flatpak wireplumber pipewire-bin libnotify-bin'
		if [ ! -x "$ROOT/snap/bin/firefox" ] && ! command -v firefox >/dev/null && ! command -v firefox-esr >/dev/null; then
			[ "$ID" = 'debian' ] && PACKAGES="$PACKAGES firefox-esr"
		fi
		sudo apt-get update -qq
		sudo apt-get install -y $PACKAGES
		if [ "$ID" = 'ubuntu' ] && [ ! -x "$ROOT/snap/bin/firefox" ] && ! command -v firefox >/dev/null; then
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
		if ! curl -fsSL "https://buildbot.libretro.com/nightly/linux/$(uname -m)/latest/${core}_libretro.so.zip" -o "$TEMP" || ! unzip -o -q "$TEMP" -d "$CORES"; then
			echo "  could not download $core, get it later from RetroArch's Online Updater"
			not_installed "RetroArch's $core core"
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
			[ -f "$ROOT$conf" ] || continue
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
if [ -f "$ROOT/etc/systemd/system/backkey.service" ]; then # Replaced by the remote helper
	sudo systemctl disable --now backkey
	sudo rm -f /etc/systemd/system/backkey.service /usr/local/lib/acidtv/backkey.py
fi
sudo install -D -m 644 system/remote.py /usr/local/lib/acidtv/remote.py
sudo install -D -o root -g root -m 644 /dev/stdin /usr/local/lib/acidtv/platform.json < "$NEW_RECORD" # What was found on this box, beside the helper. This shell opens the temp file, root never follows a link put in its place
sed -e "s#@HOME@#$HOME#" -e "s#@USER@#$USER#" system/remote.service | sudo tee /etc/systemd/system/acidtv-remote.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable acidtv-remote
sudo systemctl restart acidtv-remote

if command -v ufw >/dev/null && sudo ufw status | grep -q 'Status: active'; then
	PHONE=$(sed -n 's/^PHONE_PORT=//p' .env)
	echo "
The firewall is on. To use the phone remote, allow its port: sudo ufw allow ${PHONE:-8081}/tcp"
fi

# The drivers step is heavy and optional: it defaults to no, and only --xbox-drivers runs it unattended. Its stdin stays the terminal, mokutil asks for its password there
VIRT=$(fact virt)
case "$(fact secure_boot)" in
	true)  SECURE_BOOT=yes ;;
	false) SECURE_BOOT=no ;;
	*)     SECURE_BOOT=unknown ;;
esac
DRIVERS_RAN=''
if [ -n "$YES" ] && [ -z "$DRIVERS" ]; then
	echo '
Xbox controller drivers: skipped, add --xbox-drivers to install them'
else
	echo "
xone turns off the kernel's xpad driver, so Xbox 360 controllers then need xpad-noone (not installed).
xone also turns off the mt76x2u USB Wi-Fi driver.
The original Xbox One controller (model 1537) has no Bluetooth: use USB or the wireless dongle."
	if [ -n "$DRIVERS" ] || ask_no 'Install drivers for Xbox One and One S controllers (USB, wireless dongle, Bluetooth)?'; then
		DRIVERS_RAN=1
		echo 'Installing the Xbox controller drivers (needs sudo)...'
		if sh system/xbox-drivers.sh install --virt "$VIRT" --secure-boot "$SECURE_BOOT" --distro "$ID${ID_LIKE:+ $ID_LIKE}" --free-mb "$(fact disk_free_root_mb)"; then
			echo "  Restart before using the Xbox controllers: the drivers load then, the kernel's xpad driver is not unloaded while the box runs"
		else
			not_installed 'Xbox controller drivers'
		fi
	fi
fi
if [ -z "$DRIVERS_RAN" ] && [ -f "$ROOT$STATE" ]; then # Installed by an earlier run: offer the Secure Boot key again until it is enrolled
	sh system/xbox-drivers.sh key --virt "$VIRT" --secure-boot "$SECURE_BOOT" || not_installed 'the Secure Boot key for the Xbox drivers'
fi

echo "
Done. Log out and back in (or restart) and ACID TV opens fullscreen, then walks you through a quick setup on the TV."
if [ -n "$NOT_INSTALLED" ]; then
	printf "\nDidn't install:\n%s" "$NOT_INSTALLED"
fi
