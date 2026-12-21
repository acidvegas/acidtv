#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# system/xbox-drivers.sh - Xbox controller drivers: xone (USB and wireless dongle) and xpadneo (Bluetooth) fetched by commit, copied root-owned into /usr/src and built with DKMS, without running their install scripts, their Secure Boot key offered to MOK Manager, and taken out again by remove

ROOT="${ACIDTV_ROOT:-}" # Prefix for the paths this only reads, tests point it at a made-up box. Writes never use it
PATH="$PATH:$ROOT/usr/sbin:$ROOT/sbin" # dkms lives in /usr/sbin, which Debian leaves off a user's PATH: unfound, DKMS would look empty
XONE_URL='https://github.com/dlundqvist/xone'
XONE_VERSION='0.5.8' # DKMS version, xone's install.sh drops the v of its tag
XONE_COMMIT='f2aa9fe01103d7600553b505b298ff0bd47ff280'
XPADNEO_URL='https://github.com/atar-axis/xpadneo'
XPADNEO_VERSION='v0.10.5' # DKMS version, xpadneo's VERSION file keeps the v
XPADNEO_COMMIT='e8f103a77f777c2c54536dd947969cf228699c13'
MIN_FREE_MB=500
STATE=/usr/local/lib/acidtv/xbox-drivers.json # Root-owned, which drivers ACID TV installed, read by the server and by --remove-drivers
PREREQS='dkms gcc make git curl libarchive-tools bluez'
KEY_PREREQS='mokutil openssl' # With Secure Boot on: mokutil enrolls the key, openssl lets DKMS make its signing key on a box that has none
KEYS='/var/lib/shim-signed/mok/MOK.der /var/lib/dkms/mok.pub' # The distribution's DKMS signing key, the first that exists. The script never makes one

# The wireless dongle firmware, copied from xone's install/firmware.sh at XONE_COMMIT: product id, URL, SHA-256 of the extracted file, the file inside the download
XONE_FIRMWARE='02e6 https://catalog.s.download.windowsupdate.com/d/msdownload/update/driver/drvs/2017/03/2ea9591b-f751-442c-80ce-8f4692cdc67b_6b555a3a288153cf04aec6e03cba360afe2fce34.cab 080ce4091e53a4ef3e5fe29939f51fd91f46d6a88be6d67eb6e99a5723b3a223 FW_ACC_00U.bin
02fe https://catalog.s.download.windowsupdate.com/c/msdownload/update/driver/drvs/2017/07/1cd6a87c-623f-4407-a52d-c31be49e925c_e19f60808bdcbfbd3c3df6be3e71ffc52e43261e.cab 48084d9fa53b9bb04358f3bb127b7495dc8f7bb0b3ca1437bd24ef2b6eabdf66 FW_ACC_00U.bin
02f9 https://catalog.s.download.windowsupdate.com/c/msdownload/update/driver/drvs/2017/06/1dbd7cb4-53bc-4857-a5b0-5955c8acaf71_9081931e7d664429a93ffda0db41b7545b7ac257.cab 0023a7bae02974834500c665a281e25b1ba52c9226c84989f9084fa5ce591d9b FW_ACC_CL.bin
091e https://catalog.s.download.windowsupdate.com/d/msdownload/update/driver/drvs/2017/08/aeff215c-3bc4-4d36-a3ea-e14bfa8fa9d2_e58550c4f74a27e51e5cb6868b10ff633fa77164.cab e2710daf81e7b36d35985348f68a81d18bc537a2b0c508ffdfde6ac3eae1bad7 FW_ACC_BR.bin'

# Every file put outside /usr/src, where it comes from at the pinned commits:
#   xone-blacklist.conf      xone's install.sh installs install/modprobe.conf there
#   xpadneo.conf             xpadneo's Makefile, MODPROBE_CONFS from hid-xpadneo/etc-modprobe.d
#   60-xpadneo.rules         xpadneo's Makefile, UDEV_RULES from hid-xpadneo/etc-udev-rules.d
#   70-xpadneo-disable-...   xpadneo's Makefile, UDEV_RULES from hid-xpadneo/etc-udev-rules.d
#   xone_dongle_<id>.bin     xone's install/firmware.sh, one per XONE_FIRMWARE line
PLACED='/etc/modprobe.d/xone-blacklist.conf
/etc/modprobe.d/xpadneo.conf
/etc/udev/rules.d/60-xpadneo.rules
/etc/udev/rules.d/70-xpadneo-disable-hidraw.rules
/lib/firmware/xone_dongle_02e6.bin
/lib/firmware/xone_dongle_02fe.bin
/lib/firmware/xone_dongle_02f9.bin
/lib/firmware/xone_dongle_091e.bin'

# The /etc files of PLACED: module, the file in its root-owned /usr/src copy, where it goes
CONFIGS='xone        install/modprobe.conf                            /etc/modprobe.d/xone-blacklist.conf
hid-xpadneo etc-modprobe.d/xpadneo.conf                      /etc/modprobe.d/xpadneo.conf
hid-xpadneo etc-udev-rules.d/60-xpadneo.rules                /etc/udev/rules.d/60-xpadneo.rules
hid-xpadneo etc-udev-rules.d/70-xpadneo-disable-hidraw.rules /etc/udev/rules.d/70-xpadneo-disable-hidraw.rules'

ERTM_OVERRIDE=/etc/modprobe.d/99-xpadneo-bluetooth.conf # Left by old xpadneo versions, its dkms.post_install removed it

DRY_RUN=''     # Print the steps only
VIRT=''        # systemd-detect-virt's answer, for the Secure Boot key step
SECURE_BOOT='' # yes, no or unknown, for the Secure Boot key step
DISTRO=''      # ID and ID_LIKE of /etc/os-release
FREE_MB=''     # Free space for /usr/src and the DKMS builds
TMP=''         # Temp folder of the clones, removed on exit
FAILED=''      # What did not install, comma separated
KEY_CERT=''    # The signing key the key step found, empty until it ran
KEY_IMPORTED=0 # 1 once mokutil --import asked for its enrollment in this run
KEY_GONE=''    # 1 once the key ACID TV enrolled was found no longer enrolled, nor waiting to be, so the state file forgets it
REMOVED=''     # 1 once remove took something out
CHANGED=''     # 1 once this run changed what the state file says

usage() {
	echo 'usage: xbox-drivers.sh install [--dry-run] [--virt NAME] [--secure-boot yes|no|unknown] [--distro "ID ID_LIKE"] [--free-mb N]' >&2
	echo '       xbox-drivers.sh key [--virt NAME] [--secure-boot yes|no|unknown]' >&2
	echo '       xbox-drivers.sh remove' >&2
	exit 2
}

case "${1:-}" in install|key|remove) COMMAND=$1 ;; *) usage ;; esac
shift

while [ $# -gt 0 ]; do
	case "$COMMAND $1" in
		'install --dry-run')                         DRY_RUN=1 ;;
		'install --virt'|'key --virt')               [ $# -ge 2 ] || usage; VIRT=$2; shift ;;
		'install --secure-boot'|'key --secure-boot') [ $# -ge 2 ] || usage; SECURE_BOOT=$2; shift ;;
		'install --distro')                          [ $# -ge 2 ] || usage; DISTRO=$2; shift ;;
		'install --free-mb')                         [ $# -ge 2 ] || usage; FREE_MB=$2; shift ;;
		*)                                           usage ;;
	esac
	shift
done

case "$SECURE_BOOT" in ''|yes|no|unknown) ;; *) usage ;; esac
case "$VIRT" in *[!a-z0-9-]*) usage ;; esac
case "$FREE_MB" in *[!0-9]*) usage ;; esac

if [ "$(id -u)" = 0 ]; then
	echo '  run the Xbox driver step as the TV user, not as root: it asks sudo for each step that needs it'
	exit 1
fi

# State file: {"xone": {"owned": bool, "version": str, "firmware": bool}, "xpadneo": {"owned": bool, "version": str}, "cert": str, "enrolled_by_us": bool}
# owned: ACID TV installed the driver, and only then touches or removes it. version: the version it last built. firmware: xone's dongle firmware is in place
# cert counts only when it is one of KEYS, passed in ACIDTV_KEYS: anything else reads as no key, and enrolled_by_us needs a key
# A state file that is there but cannot be read, is not JSON or is not an object exits 1: a missing file is the only one that reads as nothing owned
# With the state file alone it prints "xone_owned xone_version xone_firmware xpadneo_owned xpadneo_version cert enrolled_by_us", - for no version or key
# With those five values after it, it prints the new state file, or nothing when there is nothing to change
# With the key's path and 1 when ACID TV enrolled that key after those, it also sets cert and enrolled_by_us. An empty path forgets the key
STATE_PY='
import json, os, re, sys

def driver(value, firmware):
	value   = value if isinstance(value, dict) else {}
	version = value.get("version")
	entry   = {"owned": value.get("owned") is True, "version": version if isinstance(version, str) and re.fullmatch(r"[A-Za-z0-9.+~-]{1,64}", version) else ""}
	if firmware:
		entry["firmware"] = value.get("firmware") is True
	return entry

try:
	with open(sys.argv[1]) as f:
		old = json.load(f)
	if not isinstance(old, dict):
		raise ValueError
except FileNotFoundError:
	old = None
except (OSError, ValueError):
	sys.exit(1)

was  = old or {}
cert = was.get("cert")
cert = cert if isinstance(cert, str) and cert in os.environ["ACIDTV_KEYS"].split() else ""
new  = {
	"xone"           : driver(was.get("xone"), True),
	"xpadneo"        : driver(was.get("xpadneo"), False),
	"cert"           : cert,
	"enrolled_by_us" : was.get("enrolled_by_us") is True and cert != "",
}

if len(sys.argv) == 2:
	print(int(new["xone"]["owned"]), new["xone"]["version"] or "-", int(new["xone"]["firmware"]), int(new["xpadneo"]["owned"]), new["xpadneo"]["version"] or "-", new["cert"] or "-", int(new["enrolled_by_us"]))
else:
	xone_owned, xone_version, xone_firmware, xpadneo_owned, xpadneo_version = sys.argv[2:7]
	new["xone"]    = {"owned": xone_owned == "1", "version": xone_version, "firmware": xone_firmware == "1"}
	new["xpadneo"] = {"owned": xpadneo_owned == "1", "version": xpadneo_version}
	key = len(sys.argv) == 9
	if key:
		cert, ours = sys.argv[7:]
		new["cert"]           = cert
		new["enrolled_by_us"] = ours == "1" and cert != ""
	if new != old and (old is not None or new["xone"]["owned"] or new["xpadneo"]["owned"] or key):
		print(json.dumps(new))
'

# prepare - make the temp folder, removed on exit, and read what the state file says about the drivers
# A state file it cannot read stops the run before any change: read as nothing owned, it would orphan the drivers ACID TV installed
prepare() {
	TMP=$(mktemp -d) || return 1
	trap 'rm -rf "$TMP"' EXIT
	trap 'exit 1' INT TERM HUP
	if ! loaded=$(state_py "$ROOT$STATE"); then
		echo "  cannot read the Xbox driver state file $STATE, nothing was changed"
		return 1
	fi
	read -r XONE_OWNED XONE_RECORDED XONE_FW XPADNEO_OWNED XPADNEO_RECORDED STATE_CERT STATE_OURS <<EOF
$loaded
EOF
	[ "${XONE_OWNED:-}" = 1 ] || XONE_OWNED=0
	[ "${XONE_FW:-}" = 1 ] || XONE_FW=0
	[ "${XPADNEO_OWNED:-}" = 1 ] || XPADNEO_OWNED=0
	[ "${STATE_OURS:-}" = 1 ] || STATE_OURS=0
	[ "${XONE_RECORDED:--}" != - ] || XONE_RECORDED=''
	[ "${XPADNEO_RECORDED:--}" != - ] || XPADNEO_RECORDED=''
	[ "${STATE_CERT:--}" != - ] || STATE_CERT=''
}

# state_py <args> - run STATE_PY, told the known key paths
state_py() {
	ACIDTV_KEYS=$KEYS python3 -I -c "$STATE_PY" "$@"
}

# save_state - write the state file root-owned when it changed, with the key fields once the key step ran, without the key once it is gone
# The key is ACID TV's when this run imported it, or when it is the one the state file already gave to ACID TV
save_state() {
	if [ -n "$KEY_CERT" ]; then
		ours=0
		if [ "$KEY_IMPORTED" = 1 ] || { [ "$STATE_OURS" = 1 ] && [ "$STATE_CERT" = "$KEY_CERT" ]; }; then
			ours=1
		fi
		set -- "$KEY_CERT" "$ours"
	elif [ -n "$KEY_GONE" ]; then
		set -- '' 0
	else
		set --
	fi
	state_py "$ROOT$STATE" "$XONE_OWNED" "$XONE_RECORDED" "$XONE_FW" "$XPADNEO_OWNED" "$XPADNEO_RECORDED" "$@" > "$TMP/state.json" || return 1
	[ ! -s "$TMP/state.json" ] || sudo install -D -o root -g root -m 644 /dev/stdin "$STATE" < "$TMP/state.json" # This shell opens the user's temp file, root never follows a link put in its place
}

# set_record <name> <owned> <version> - what the state file says about a driver
set_record() {
	case "$1" in
		xone)    XONE_OWNED=$2 XONE_RECORDED=$3 ;;
		xpadneo) XPADNEO_OWNED=$2 XPADNEO_RECORDED=$3 ;;
	esac
}

# listed <module> - print every version DKMS lists for the module, in any state, for any kernel: xone/0.5.8, ... from dkms 3, xone, 0.5.8, ... or xone, 0.5.8: added from dkms 2
listed() {
	dkms status -m "$1" 2>/dev/null | sed -n -e "s|^$1/\([^,:]*\)[,:].*|\1|p" -e "s|^$1, \([^,:]*\)[,:].*|\1|p" | sort -u
}

# source_copy <module> - a /usr/src folder of the module is on the box, as the vendor's own installer leaves it
source_copy() {
	for folder in "$ROOT/usr/src/$1"-*; do
		[ ! -e "$folder" ] || return 0
	done
	return 1
}

# fail <what> - list it under what did not install, or did not come off
fail() {
	FAILED="${FAILED:+$FAILED, }$1"
}

# restart_steps <Enroll|Delete> - what to do at the next restart, where MOK Manager asks for the password
restart_steps() {
	echo '  Plug in a keyboard for the next restart: a blue screen (MOK Manager) asks for this password, and it gives up after a short wait.'
	echo "  Pick $1 MOK, then Continue, then type the password."
	if [ -n "$VIRT" ] && [ "$VIRT" != none ]; then
		echo "  In a VM, enroll the key at the VM's console, and pass the Xbox wireless dongle through to the VM."
	fi
}

# secure_boot_key - with Secure Boot on, offer the distribution's DKMS signing key to MOK Manager, at a keyboard only, so the drivers it signs load
# mokutil asks for the one-time password itself, on the terminal: the script never sees it. It sets only the key fields of the state file
secure_boot_key() {
	[ "$SECURE_BOOT" = yes ] || return 0 # No EFI, Secure Boot disabled, or OVMF without keys: nothing to enroll
	if ! command -v mokutil >/dev/null 2>&1; then
		sudo apt-get install -y $KEY_PREREQS # KEY_PREREQS is split into package names
		if ! command -v mokutil >/dev/null 2>&1; then
			echo '  could not install mokutil, so the Secure Boot key cannot be offered'
			return 1
		fi
	fi
	cert=''
	for candidate in $KEYS; do
		if [ -f "$ROOT$candidate" ]; then
			cert=$candidate
			break
		fi
	done
	if [ -z "$cert" ]; then
		echo '  Secure Boot is on but no signing key was found, so the drivers will not load'
		return 1
	fi
	# As root: MokListRT can be root-only, and unread it looks not enrolled. With no terminal, sudo must not ask for a password it cannot read
	if [ -t 0 ]; then
		answer=$(sudo mokutil --test-key "$cert" 2>/dev/null)
	else
		answer=$(sudo -n mokutil --test-key "$cert" 2>/dev/null)
		if [ -z "$answer" ]; then
			echo '  Run ./install.sh --xbox-drivers again at a keyboard to enroll the Secure Boot key'
			return 0
		fi
	fi
	case "$answer" in
		*'already in the enrollment request'*)
			echo '  The Secure Boot key is waiting to be enrolled at the next restart.'
			restart_steps Enroll
			;;
		*'is already enrolled'*) ;;
		*'is not enrolled'*)
			if [ ! -t 0 ]; then # mokutil asks on stdin, stdout may be a log
				echo '  Run ./install.sh --xbox-drivers again at a keyboard to enroll the Secure Boot key'
			else
				echo '  Secure Boot is on. Choose a one-time password now; you type it once more at the next restart.'
				restart_steps Enroll
				if ! sudo mokutil --import "$cert"; then
					echo '  the Secure Boot key was not enrolled, run ./install.sh --xbox-drivers again to retry'
					return 1
				fi
				# Ours only when the import left a request: mokutil skips a key already enrolled and still succeeds
				case "$(sudo mokutil --test-key "$cert" 2>/dev/null)" in
					*'already in the enrollment request'*)
						KEY_IMPORTED=1
						echo '  Restart to enroll the Secure Boot key, the Xbox drivers load after that.'
						;;
					*'is already enrolled'*)
						echo '  The Secure Boot key is already enrolled, nothing to do at the next restart.'
						;;
					*)
						echo '  the Secure Boot key was not enrolled, run ./install.sh --xbox-drivers again to retry'
						return 1
						;;
				esac
			fi
			;;
		*)
			echo "  mokutil could not check the Secure Boot key $cert"
			return 1
			;;
	esac
	KEY_CERT=$cert
	if ! save_state; then
		echo "  could not write $STATE"
		return 1
	fi
}

# key_gone - forget the key ACID TV enrolled once mokutil says it is not enrolled and not waiting to be, as after a mokutil --delete and a restart
# While it is still enrolled, remove offers to delete it again. With no terminal, sudo must not ask for a password it cannot read
key_gone() {
	[ "$STATE_OURS" = 1 ] && [ -n "$STATE_CERT" ] || return 0
	if [ -t 0 ]; then
		answer=$(sudo mokutil --test-key "$STATE_CERT" 2>/dev/null)
	else
		answer=$(sudo -n mokutil --test-key "$STATE_CERT" 2>/dev/null)
	fi
	case "$answer" in
		*'is not enrolled'*) KEY_GONE=1 STATE_OURS=0 STATE_CERT='' CHANGED=1 ;;
	esac
}

# left_alone <name> <module> - say so when a driver ACID TV does not own is on the box, and touch nothing of it
left_alone() {
	if [ -n "$(listed "$2")" ] || source_copy "$2"; then
		echo "  $1 was not installed by ACID TV, left alone"
	fi
}

# take_out <name> <module> <version> <recorded> - remove a driver ACID TV owns: the pinned and the recorded version, each from DKMS when it lists it and from /usr/src, then the files placed for it
# Never another version of the module, and while one is installed the files it shares stay. Sets CLEAN to 1 once nothing ACID TV put there is left
take_out() {
	name=$1 module=$2 versions=$3 shared='' CLEAN=1
	[ -z "$4" ] || [ "$4" = "$3" ] || versions="$3 $4"
	for found in $(listed "$module"); do
		case " $versions " in *" $found "*) continue ;; esac
		echo "  $name $found was not installed by ACID TV, left alone"
		shared=1
	done
	for version in $versions; do # Checked versions, without spaces
		if listed "$module" | grep -qxF -e "$version"; then
			if ! sudo dkms remove -m "$module" -v "$version" --all; then
				echo "  could not remove $name $version from DKMS"
				fail "$name $version"
				CLEAN=''
				continue
			fi
		elif [ ! -e "$ROOT/usr/src/$module-$version" ]; then
			continue
		fi
		if sudo rm -rf "/usr/src/$module-$version"; then
			echo "  removed $name $version"
			REMOVED=1
		else
			fail "/usr/src/$module-$version"
			CLEAN=''
		fi
	done
	if [ -z "$CLEAN" ]; then
		echo "  keeping the files of $name while it is installed"
		fail "$name's files"
		return
	fi
	[ -z "$shared" ] || return 0
	for file in $PLACED; do
		case "$file" in
			*"$name"*) sudo rm -f "$file" || { fail "$file"; CLEAN=''; } ;;
		esac
	done
	if [ "$name" = xpadneo ] && [ -e "$ROOT$ERTM_OVERRIDE" ] && [ ! -L "$ROOT$ERTM_OVERRIDE" ]; then
		sudo rm -f "$ERTM_OVERRIDE" || { fail "$ERTM_OVERRIDE"; CLEAN=''; }
	fi
	[ -z "$CLEAN" ] || echo "  removed the files placed for $name"
	REMOVED=1
}

# delete_key - at a keyboard, offer to delete the Secure Boot key ACID TV enrolled, default no: other drivers signed with it stop loading
# Only for a key the state file names as one of KEYS and enrolled by ACID TV, never a distribution or DKMS key it found already enrolled
delete_key() {
	[ "$STATE_OURS" = 1 ] && [ -n "$STATE_CERT" ] || return 0
	if [ ! -t 0 ]; then # mokutil asks on stdin, stdout may be a log
		echo '  Run ./install.sh --remove-drivers again at a keyboard to also remove the Secure Boot key ACID TV enrolled'
		return 0
	fi
	echo '  Removing the Secure Boot key needs a keyboard at the next restart, where MOK Manager asks for a one-time password you choose now.'
	printf '  Also remove the Secure Boot key the drivers used? Other drivers signed with it stop loading. [y/N] '
	read -r answer || answer=''
	case "$answer" in
		y|Y|yes|Yes|YES) ;;
		*) return 0 ;;
	esac
	echo '  Choose a one-time password now; you type it once more at the next restart.'
	restart_steps Delete
	if ! sudo mokutil --delete "$STATE_CERT"; then
		echo '  the Secure Boot key was not removed'
		fail 'the Secure Boot key'
		return 0
	fi
	echo '  Restart to finish removing the Secure Boot key.' # Still recorded as ACID TV's: the next run forgets it once it is gone, or offers it again
}

if [ "$COMMAND" = key ]; then
	[ "$SECURE_BOOT" = yes ] || exit 0
	prepare || exit 1
	key_gone
	secure_boot_key
	status=$?
	if [ -n "$KEY_GONE" ] && [ -z "$KEY_CERT" ] && ! save_state; then # The key step did not save it
		echo "  could not write $STATE"
		status=1
	fi
	exit $status
fi

if [ "$COMMAND" = remove ]; then
	prepare || exit 1
	key_gone
	[ "$XONE_OWNED" = 1 ] || [ "$XPADNEO_OWNED" = 1 ] || echo '  No Xbox drivers installed by ACID TV, nothing to remove'
	if [ "$XONE_OWNED" = 1 ]; then
		take_out xone xone "$XONE_VERSION" "$XONE_RECORDED"
		[ -z "$CLEAN" ] || XONE_OWNED=0 XONE_RECORDED='' XONE_FW=0 CHANGED=1
	else
		left_alone xone xone
	fi
	if [ "$XPADNEO_OWNED" = 1 ]; then
		take_out xpadneo hid-xpadneo "$XPADNEO_VERSION" "$XPADNEO_RECORDED"
		[ -z "$CLEAN" ] || XPADNEO_OWNED=0 XPADNEO_RECORDED='' CHANGED=1
	else
		left_alone xpadneo hid-xpadneo
	fi
	[ -z "$REMOVED" ] || sudo udevadm control --reload || echo '  could not reload the udev rules, the restart does it'
	delete_key
	if [ "$XONE_OWNED$XPADNEO_OWNED$STATE_OURS" = 000 ]; then # Nothing of ACID TV's is left to remember
		if [ -e "$ROOT$STATE" ] || [ -L "$ROOT$STATE" ]; then
			sudo rm -f "$STATE" || fail "$STATE"
		fi
	elif [ -n "$CHANGED" ] && ! save_state; then
		echo "  could not write $STATE"
		fail "$STATE"
	fi
	if [ -n "$FAILED" ]; then
		echo "  not removed: $FAILED"
		exit 1
	fi
	[ -z "$REMOVED" ] || echo "  Restart to use the kernel's own xpad driver again."
	exit 0
fi

[ -n "$DISTRO" ] || DISTRO=$(sed -n -e 's/^ID=//p' -e 's/^ID_LIKE=//p' "$ROOT/etc/os-release" 2>/dev/null | tr -d '"'"'" | tr '\n' ' ')

case " $DISTRO " in
	*' debian '*|*' ubuntu '*) ;;
	*)
		echo '  the Xbox drivers are only set up here on Debian or Ubuntu, build them with DKMS yourself:'
		echo "    xone $XONE_VERSION (USB and the wireless dongle): $XONE_URL at commit $XONE_COMMIT"
		echo "    xpadneo $XPADNEO_VERSION (Bluetooth): $XPADNEO_URL at commit $XPADNEO_COMMIT"
		exit 0
		;;
esac

[ "$SECURE_BOOT" != yes ] || PREREQS="$PREREQS $KEY_PREREQS"
[ -n "$FREE_MB" ] || FREE_MB=$(df -Pm /usr/src 2>/dev/null | awk 'NR == 2 { print $4 }')

if [ -n "$FREE_MB" ] && [ "$FREE_MB" -lt "$MIN_FREE_MB" ]; then
	echo "  only $FREE_MB MB of free space, the Xbox drivers need $MIN_FREE_MB MB to build, skipping them"
	exit 1
fi

if [ -n "$DRY_RUN" ]; then
	echo '  dry run, nothing is changed. The Xbox driver steps:'
	echo "    sudo apt-get install the running kernel's headers and $PREREQS"
	echo "    xone $XONE_VERSION: fetch $XONE_URL at commit $XONE_COMMIT, copy it root-owned to /usr/src/xone-$XONE_VERSION, build and install it with DKMS"
	echo '    xone: place /etc/modprobe.d/xone-blacklist.conf, download the dongle firmware, check its SHA-256 and place /lib/firmware/xone_dongle_<id>.bin'
	echo "    xpadneo $XPADNEO_VERSION: fetch $XPADNEO_URL at commit $XPADNEO_COMMIT, copy it root-owned to /usr/src/hid-xpadneo-$XPADNEO_VERSION, build and install it with DKMS"
	echo '    xpadneo: place /etc/modprobe.d/xpadneo.conf and its two udev rules in /etc/udev/rules.d'
	echo "    record in $STATE which drivers ACID TV installed"
	[ "$SECURE_BOOT" != yes ] || echo '    Secure Boot is on: offer the DKMS signing key for enrollment with mokutil --import, at a keyboard only'
	exit 0
fi

prepare || exit 1 # Before the first change
key_gone

KERNEL=$(uname -r)

if ! sudo apt-get install -y "linux-headers-$KERNEL"; then
	echo "  could not install the kernel headers for $KERNEL (a custom kernel, or no connection), skipping the Xbox drivers"
	exit 1
fi

# The headers metapackage lets DKMS build for the next kernel: 6.12.38+deb13-amd64 gives amd64, 7.0.0-48-generic gives generic
case "$KERNEL" in
	*-*)
		FLAVOUR=${KERNEL#*-}
		case "$FLAVOUR" in [0-9]*-*) FLAVOUR=${FLAVOUR#*-} ;; esac
		sudo apt-get install -y "linux-headers-$FLAVOUR" || echo "  could not install linux-headers-$FLAVOUR, run the installer again after a kernel update to rebuild the Xbox drivers"
		;;
esac

if ! sudo apt-get install -y $PREREQS; then # PREREQS is split into package names
	echo "  could not install the driver prerequisites ($PREREQS), skipping the Xbox drivers"
	exit 1
fi

# installed_here <module> <version> - DKMS lists that version as installed for the running kernel
installed_here() {
	dkms status -m "$1" 2>/dev/null | sed -n \
		-e "s|^$1/\([^,:]*\), \([^,]*\), [^:]*: installed.*|\1 \2|p" \
		-e "s|^$1, \([^,]*\), \([^,]*\), [^:]*: installed.*|\1 \2|p" \
		| grep -qxF "$2 $KERNEL"
}

# configs_present <module> - every /etc file of the module is on the box
configs_present() {
	set -- "$1" $CONFIGS
	module=$1
	shift
	while [ $# -ge 3 ]; do
		[ "$1" != "$module" ] || [ -f "$ROOT$3" ] || return 1
		shift 3
	done
}

# firmware_present - all the dongle firmware files are on the box
firmware_present() {
	set -- $XONE_FIRMWARE
	while [ $# -ge 4 ]; do
		[ -f "$ROOT/lib/firmware/xone_dongle_$1.bin" ] || return 1
		shift 4
	done
}

# place_configs <module> <version> - copy the module's /etc files from its root-owned /usr/src copy, never from the clone
place_configs() {
	set -- "$1" "$2" $CONFIGS
	module=$1 source="/usr/src/$1-$2"
	shift 2
	while [ $# -ge 3 ]; do
		if [ "$1" = "$module" ]; then
			sudo install -D -o root -g root -m 644 "$source/$2" "$3" || return 1
		fi
		shift 3
	done
	sudo udevadm control --reload || return 1
}

# fetch <name> <url> <commit> - fetch one commit into $TMP/<name>, never a tag or a branch, and check it is that commit
fetch() {
	mkdir "$TMP/$1" || return 1
	if ! (cd "$TMP/$1" && git init -q && git fetch -q --depth 1 "$2" "$3" && git -c advice.detachedHead=false checkout -q FETCH_HEAD); then
		echo "  could not download $1, check the connection and run the installer again later"
		return 1
	fi
	if [ "$(cd "$TMP/$1" && git rev-parse HEAD)" != "$3" ]; then
		echo "  $1: not the pinned commit, skipping $1"
		return 1
	fi
}

# stage <name> <tree> - unpack the pinned tree into $TMP/<name>-stage as the TV user, the vendor's version substitutions are made there
stage() {
	mkdir "$TMP/$1-stage" || return 1
	(cd "$TMP/$1" && git archive --format=tar -o "$TMP/$1.tar" "$2") && tar -x -f "$TMP/$1.tar" -C "$TMP/$1-stage"
}

# to_root <name> <module> <version> - replace /usr/src/<module>-<version> with a root-owned copy of the stage, without setuid bits or group and other write
to_root() {
	dest="/usr/src/$2-$3"
	rm -f "$TMP/$1-tar-failed"
	sudo rm -rf "$dest" && sudo mkdir -p "$dest" || return 1
	{ tar -c --mode=u-s,g-s,go-w -C "$TMP/$1-stage" . || : > "$TMP/$1-tar-failed"; } | sudo tar -x --no-same-owner -C "$dest" || return 1
	[ ! -e "$TMP/$1-tar-failed" ] || return 1
	# No vendor script runs as root: DKMS hooks are dropped from the root-owned dkms.conf
	sudo sed -E -i '/^[[:space:]]*(PRE_BUILD|PRE_INSTALL|POST_ADD|POST_BUILD|POST_INSTALL|POST_REMOVE)=/d' "$dest/dkms.conf"
}

# build <module> <version> - add the root-owned copy to DKMS unless it is there, build it unless built, install it for the running kernel
build() {
	if [ -z "$(dkms status -m "$1" -v "$2" 2>/dev/null)" ]; then
		sudo dkms add -m "$1" -v "$2" || return 1
	fi
	if ! dkms status -m "$1" -v "$2" -k "$KERNEL" 2>/dev/null | grep -q ", $KERNEL, [^:]*: built"; then
		sudo dkms build -m "$1" -v "$2" -k "$KERNEL" || return 1
	fi
	sudo dkms install -m "$1" -v "$2" -k "$KERNEL"
}

# firmware - download each missing dongle firmware, copy the extracted file root-owned beside its place, check the SHA-256 of that copy as xone's install/firmware.sh does, and move it into place only on a match
# The hash is checked on root's own copy, so a file swapped in the user's temp folder after a check is never placed
firmware() {
	status=0
	set -- $XONE_FIRMWARE
	while [ $# -ge 4 ]; do
		dongle=$1 url=$2 hash=$3 member=$4 dir="$TMP/firmware-$1" dest="/lib/firmware/xone_dongle_$1.bin"
		shift 4
		[ ! -f "$ROOT$dest" ] || continue
		mkdir "$dir" || { status=1; continue; }
		if ! curl -fsSL --proto '=https' -o "$dir/driver.cab" "$url"; then
			echo "  could not download the firmware of dongle $dongle, check the connection and run the installer again later"
			status=1
		elif ! bsdtar -xf "$dir/driver.cab" -C "$dir" "$member" >/dev/null 2>&1 || [ -L "$dir/$member" ] || [ ! -f "$dir/$member" ]; then
			echo "  the firmware download of dongle $dongle has no $member, not installing the dongle firmware"
			status=1
		elif ! sudo install -o root -g root -m 644 /dev/stdin "$dest.new" < "$dir/$member"; then
			sudo rm -f "$dest.new"
			echo "  could not place the firmware of dongle $dongle"
			status=1
		elif ! printf '%s  %s\n' "$hash" "$dest.new" | sudo sha256sum -c --status -; then
			sudo rm -f "$dest.new"
			echo "  checksum does not match, not installing the dongle firmware ($dongle)"
			status=1
		elif ! sudo mv -f "$dest.new" "$dest"; then
			sudo rm -f "$dest.new"
			echo "  could not place the firmware of dongle $dongle"
			status=1
		fi
		rm -rf "$dir"
	done
	return $status
}

# retire <name> <module> <version> <recorded> - once <version> is installed, remove the older version ACID TV recorded and only then record <version>
# Only that exact version is removed. While it cannot be, it stays recorded, so the next run still knows it as ours and tries again
retire() {
	if [ -n "$4" ] && [ "$4" != "$3" ]; then
		removed=1
		if listed "$2" | grep -qxF "$4"; then # Not listed any more when it was removed by hand
			sudo dkms remove -m "$2" -v "$4" --all || removed=''
		fi
		[ -z "$removed" ] || sudo rm -rf "/usr/src/$2-$4" || removed=''
		if [ -z "$removed" ]; then
			echo "  could not remove $1 $4 after installing $3, the next run tries again"
			set_record "$1" 1 "$4"
			fail "removing $1 $4"
			return 1
		fi
		echo "  removed $1 $4, replaced by $3"
	fi
	set_record "$1" 1 "$3"
}

# driver <name> <module> <version> <url> <commit> <tree> - install or repair one driver ACID TV owns, set RESULT to installed, foreign, newer or failed
driver() {
	name=$1 module=$2 version=$3 url=$4 commit=$5 tree=$6
	RESULT=failed
	case "$name" in
		xone)    owned=$XONE_OWNED recorded=$XONE_RECORDED ;;
		xpadneo) owned=$XPADNEO_OWNED recorded=$XPADNEO_RECORDED ;;
	esac

	# A driver someone else installed, at any version, is never claimed, rebuilt or removed
	if [ "$owned" != 1 ]; then
		if [ -n "$(listed "$module")" ] || source_copy "$module"; then
			echo "  $name is already installed, not by ACID TV, leaving it alone"
			RESULT=foreign
			return 0
		fi
	else
		for found in $(listed "$module"); do
			if [ "$found" != "$version" ] && [ "$found" != "$recorded" ]; then
				echo "  $name $found is installed, not by ACID TV, leaving $name alone"
				RESULT=foreign
				return 0
			fi
		done
	fi

	# A version ACID TV recorded that is newer than the pin, as after going back to an older ACID TV, is never downgraded: no build, no removal, no state change
	if [ "$owned" = 1 ] && [ -n "$recorded" ] && [ "$recorded" != "$version" ] && [ "$(printf '%s\n%s\n' "$version" "$recorded" | sort -V | tail -n 1)" = "$recorded" ]; then
		echo "  $name $recorded is newer than this ACID TV pins, left as is"
		RESULT=newer
		return 0
	fi

	if [ "$owned" = 1 ] && installed_here "$module" "$version"; then
		echo "  $name $version is already installed"
		configs_present "$module" || place_configs "$module" "$version" || { echo "  could not place the $name config files"; return 1; }
		retire "$name" "$module" "$version" "$recorded"
		RESULT=installed
		return 0
	fi

	echo "  installing $name $version..."
	fetch "$name" "$url" "$commit" || return 1
	if ! stage "$name" "$tree"; then
		echo "  could not unpack $name, skipping $name"
		return 1
	fi
	case "$name" in
		xone)    find "$TMP/$name-stage" -type f \( -name dkms.conf -o -name '*.c' \) -exec sed -i "s/#VERSION#/$version/" {} + ;; # As xone's install.sh does
		xpadneo) sed 's/"@DO_NOT_CHANGE@"/"'"$version"'"/g' < "$TMP/$name-stage/dkms.conf.in" > "$TMP/$name-stage/dkms.conf" ;; # As hid-xpadneo/Makefile does
	esac
	if ! grep -q "^PACKAGE_VERSION=\"$version\"" "$TMP/$name-stage/dkms.conf" 2>/dev/null; then
		echo "  $name's dkms.conf does not name version $version, skipping $name"
		return 1
	fi
	# Owned from before the first change, so an interrupted or failed install is still ours to finish or remove. The version waits for a build
	set_record "$name" 1 "$recorded"
	if ! save_state; then
		set_record "$name" "$owned" "$recorded"
		echo "  could not write $STATE, skipping $name"
		return 1
	fi
	if ! to_root "$name" "$module" "$version"; then
		echo "  could not copy $name to /usr/src/$module-$version, skipping $name"
		return 1
	fi
	if ! build "$module" "$version"; then
		echo "  DKMS could not build $name for $KERNEL, skipping $name"
		return 1
	fi
	retire "$name" "$module" "$version" "$recorded"
	# Placed after the build, so a failed build never leaves xpad blacklisted with nothing in its place
	if ! place_configs "$module" "$version"; then
		echo "  could not place the $name config files"
		return 1
	fi
	if [ "$name" = xpadneo ] && [ -e "$ROOT$ERTM_OVERRIDE" ] && [ ! -L "$ROOT$ERTM_OVERRIDE" ]; then
		sudo rm -f "$ERTM_OVERRIDE" # What the dropped dkms.post_install did
	fi
	RESULT=installed
}

driver xone xone "$XONE_VERSION" "$XONE_URL" "$XONE_COMMIT" "$XONE_COMMIT"
case "$RESULT" in
	failed)    fail xone ;;
	installed)
		if firmware_present || firmware; then
			XONE_FW=1
		else
			XONE_FW=0
			fail "xone's dongle firmware"
		fi
		;;
esac

driver xpadneo hid-xpadneo "$XPADNEO_VERSION" "$XPADNEO_URL" "$XPADNEO_COMMIT" "$XPADNEO_COMMIT:hid-xpadneo"
[ "$RESULT" != failed ] || fail xpadneo

if ! save_state; then
	echo "  could not write $STATE"
	fail 'the driver state file'
fi

secure_boot_key || fail 'the Secure Boot key'

if [ -n "$FAILED" ]; then
	echo "  not installed: $FAILED"
	exit 1
fi
