#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# tests/nested/run.sh - run a command against a throwaway headless GNOME Shell, never touching the session it runs in
#
# usage: sh tests/nested/run.sh [--extension DIR]... [--keep-log FILE] [-- COMMAND [ARGS...]]
#
# The shell gets its own HOME, XDG_* folders and XDG_RUNTIME_DIR (it drops a crash-guard file there that
# could disable the real extensions at the next login), its own D-Bus, and no X11. COMMAND runs with the
# nested shell's DBUS_SESSION_BUS_ADDRESS, XDG_RUNTIME_DIR and WAYLAND_DISPLAY; with no COMMAND, check.py runs.
# ACIDTV_NESTED_PARENT: folder for the private runtime folder and the Wayland socket (default /run/user/UID)
# ACIDTV_NESTED_KEEP: extra variable names passed through (for the unit tests), never the session's own

HERE=$(cd "$(dirname "$0")" && pwd)

die() {
	echo "run.sh: $*" >&2
	exit 1
}

extensions=
keep_log=

while [ $# -gt 0 ]; do
	case "$1" in
		--extension) [ $# -ge 2 ] || die '--extension needs a folder'; extensions="$extensions
$2"; shift 2 ;;
		--keep-log)  [ $# -ge 2 ] || die '--keep-log needs a file'; keep_log=$2; shift 2 ;;
		--)          shift; break ;;
		*)           echo "usage: sh tests/nested/run.sh [--extension DIR]... [--keep-log FILE] [-- COMMAND [ARGS...]]" >&2; exit 2 ;;
	esac
done

[ "$(id -u)" != 0 ] || die 'refusing to run as root'
command -v gnome-shell > /dev/null 2>&1 || die 'gnome-shell is not installed'
command -v dbus-run-session > /dev/null 2>&1 || die 'dbus-run-session is not installed'

[ $# -gt 0 ] || set -- python3 -I "$HERE/check.py"

PARENT=${ACIDTV_NESTED_PARENT:-/run/user/$(id -u)}
[ -d "$PARENT" ] || die "$PARENT is not a folder"

PRIVATE=$(mktemp -d "$PARENT/acidtv-nested.XXXXXX") || die 'cannot make the private runtime folder'
THROW=$(mktemp -d "${TMPDIR:-/tmp}/acidtv-nested-state.XXXXXX") || { rmdir "$PRIVATE"; die 'cannot make the throwaway folder'; }
SOCKET="$PARENT/wayland-7$$"
child=

cleanup() {
	if [ -n "$child" ]; then
		kill "$child" 2> /dev/null
		child=
	fi

	pid=$(cat "$PRIVATE/shell.pid" 2> /dev/null)
	[ -z "$pid" ] || kill "$pid" 2> /dev/null

	[ -z "$keep_log" ] || cp "$PRIVATE/shell.log" "$keep_log" 2> /dev/null

	# Never remove anything that is the session's own folder
	# The session bus services (dconf) can outlive the command by a moment and write into the folder again
	tries=0
	while [ "$tries" -lt 40 ]; do
		[ -n "$PRIVATE" ] && [ "$PRIVATE" != "$PARENT" ] && rm -rf "$PRIVATE"
		[ -n "$THROW" ] && rm -rf "$THROW"
		[ -e "$PRIVATE" ] || [ -e "$THROW" ] || break
		tries=$((tries + 1))
		sleep 0.25
	done
	rm -f "$SOCKET" "$SOCKET.lock"
}

trap cleanup EXIT
trap 'exit 1' INT TERM HUP

if [ "$PRIVATE" = "$PARENT" ] || [ "$PRIVATE" = "${XDG_RUNTIME_DIR:-}" ] || [ "$THROW" = "${HOME:-}" ]; then
	die 'the throwaway folders are the live ones, stopping'
fi

mkdir -p "$THROW/home" "$THROW/config" "$THROW/data/gnome-shell/extensions" "$THROW/cache" "$THROW/state" || die 'cannot make the throwaway folders'

enabled="'acidtv-tests@acidtv'"
cp -R "$HERE/acidtv-tests@acidtv" "$THROW/data/gnome-shell/extensions/" || die 'cannot copy the helper extension'

IFS='
'
for dir in $extensions; do
	[ -n "$dir" ] || continue
	[ -f "$dir/metadata.json" ] || die "$dir has no metadata.json"
	uuid=$(basename "$dir")
	case "$uuid" in *[!A-Za-z0-9@._-]*|'') die "odd extension folder name: $uuid" ;; esac
	cp -R "$dir" "$THROW/data/gnome-shell/extensions/$uuid" || die "cannot copy $dir"
	enabled="$enabled, '$uuid'"
done
unset IFS

# What runs inside the nested session bus: settings, the shell in the background, the command, then the shell stopped
inner='
gsettings set org.gnome.desktop.media-handling automount false || exit 1
gsettings set org.gnome.shell enabled-extensions "[$ACIDTV_ENABLED]" || exit 1
gnome-shell --headless --virtual-monitor 1920x1080@60 --no-x11 --wayland-display="$ACIDTV_WAYLAND" > "$ACIDTV_LOG" 2>&1 &
shell=$!
echo "$shell" > "$ACIDTV_PIDFILE"
stop() {
	status=$?
	kill "$shell" 2> /dev/null
	wait "$shell" 2> /dev/null
	rm -f "$ACIDTV_PIDFILE"
	exit "$status"
}
trap stop EXIT
trap "exit 1" INT TERM HUP
export WAYLAND_DISPLAY="$ACIDTV_WAYLAND"
"$@"
'

set -- dbus-run-session -- sh -c "$inner" acidtv-nested "$@"

for name in ${ACIDTV_NESTED_KEEP:-}; do
	case "$name" in
		*[!A-Za-z0-9_]*|[0-9]*) die "bad name in ACIDTV_NESTED_KEEP: $name" ;;
		DISPLAY|WAYLAND_DISPLAY|DBUS_*|XDG_*|HOME|PATH|ACIDTV_*) die "ACIDTV_NESTED_KEEP may not pass $name" ;;
	esac
	eval "value=\${$name-}"
	set -- "$name=$value" "$@"
done

# env -i: nothing of the session's own, no DISPLAY, WAYLAND_DISPLAY or DBUS_SESSION_BUS_ADDRESS, reaches the nested shell
env -i \
	PATH="$PATH" LANG=C.UTF-8 \
	HOME="$THROW/home" \
	XDG_CONFIG_HOME="$THROW/config" XDG_DATA_HOME="$THROW/data" XDG_CACHE_HOME="$THROW/cache" XDG_STATE_HOME="$THROW/state" \
	XDG_RUNTIME_DIR="$PRIVATE" XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME \
	ACIDTV_ENABLED="$enabled" ACIDTV_WAYLAND="$SOCKET" ACIDTV_LOG="$PRIVATE/shell.log" ACIDTV_PIDFILE="$PRIVATE/shell.pid" \
	"$@" &
child=$!
wait "$child"
status=$?
child=

exit "$status"
