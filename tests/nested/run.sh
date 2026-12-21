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
# ACIDTV_NESTED_GRACE: seconds the nested processes get after TERM before KILL (default 5)
# Everything started runs in a session and process group of its own, stopped as a group on exit, Ctrl-C, TERM and HUP

HERE=$(cd "$(dirname "$0")" && pwd)

die() {
	echo "run.sh: $*" >&2
	exit 1
}

GRACE=${ACIDTV_NESTED_GRACE:-5}
case "$GRACE" in ''|*[!0-9]*) GRACE=5 ;; esac

# The runner only ever removes what it made itself: a path of the exact shape of its own mktemp names, directly
# under its own parent or throwaway base, never empty, relative, with .. in it, or the parent itself
safe_rm() {
	path=$1
	[ -n "$path" ] && [ -n "$PARENT" ] && [ -n "$TEMP_BASE" ] && [ "$path" != "$PARENT" ] && [ "$path" != "$TEMP_BASE" ] || return 1

	case "$path" in
		*..*|*[!A-Za-z0-9/._@-]*) return 1 ;;
		"$PARENT"/acidtv-nested.??????|"$PARENT"/wayland-7[0-9]*|"$TEMP_BASE"/acidtv-nested-state.??????) ;;
		*) return 1 ;;
	esac

	rm -rf "$path"
}

# Is any live (not zombie) process in process group $1? Fails safe: an unreadable /proc counts as alive
group_alive() {
	awk -v g="$1" '{ sub(/^.*\) /, ""); if ($3 == g && $1 != "Z") found = 1 } END { exit !found }' /proc/[0-9]*/stat 2> /dev/null
	[ $? -ne 1 ]
}

# Stop the process group the runner created: TERM, a bounded wait, then KILL, then reap the leader
stop_group() {
	if [ -n "$group" ] && group_alive "$group"; then
		kill -s TERM -- "-$group" 2> /dev/null
		ticks=0
		while group_alive "$group" && [ "$ticks" -lt $((GRACE * 4)) ]; do
			sleep 0.25
			ticks=$((ticks + 1))
		done
		if group_alive "$group"; then
			kill -s KILL -- "-$group" 2> /dev/null
		fi
	elif [ -n "$child" ]; then
		kill -TERM "$child" 2> /dev/null # Signalled before setsid ran: only this one process of ours exists
	fi

	if [ -n "$child" ]; then
		wait "$child" 2> /dev/null
		child=
	fi

	group=
}

cleanup() {
	stop_group

	[ -z "$keep_log" ] || [ -z "$PRIVATE" ] || cp "$PRIVATE/shell.log" "$keep_log" 2> /dev/null

	# The session bus services (dconf) can outlive the command by a moment and write into the folder again
	tries=0
	while :; do
		again=
		for path in "$PRIVATE" "$THROW"; do
			safe_rm "$path" && [ -e "$path" ] && again=1 # Only what safe_rm accepted is worth another try
		done
		[ -n "$again" ] && [ "$tries" -lt 40 ] || break
		tries=$((tries + 1))
		sleep 0.25
	done

	safe_rm "$SOCKET"
	safe_rm "$SOCKET.lock"
	return 0
}

PARENT=${ACIDTV_NESTED_PARENT:-/run/user/$(id -u)}
PARENT=${PARENT%/}
TEMP_BASE=${TMPDIR:-/tmp}
TEMP_BASE=${TEMP_BASE%/}
PRIVATE=
THROW=
SOCKET=
child=
group=
keep_log=

# Sourced with ACIDTV_NESTED_FUNCTIONS=1, the unit tests call the functions above directly
[ "${ACIDTV_NESTED_FUNCTIONS:-}" != 1 ] || return 0 2> /dev/null

extensions=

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
command -v setsid > /dev/null 2>&1 || die 'setsid is not installed'

[ $# -gt 0 ] || set -- python3 -I "$HERE/check.py"

[ -d "$PARENT" ] || die "$PARENT is not a folder"

PRIVATE=$(mktemp -d "$PARENT/acidtv-nested.XXXXXX") || die 'cannot make the private runtime folder'
THROW=$(mktemp -d "$TEMP_BASE/acidtv-nested-state.XXXXXX") || { safe_rm "$PRIVATE"; die 'cannot make the throwaway folder'; }
SOCKET="$PARENT/wayland-7$$"

# Checked before the cleanup trap exists, so a wrong answer never leads to a removal
if [ "$PRIVATE" = "$PARENT" ] || [ "$PRIVATE" = "${XDG_RUNTIME_DIR:-}" ] || [ "$THROW" = "${HOME:-}" ] || [ "$THROW" = "$PARENT" ]; then
	PRIVATE=
	THROW=
	die 'the throwaway folders are the live ones, stopping'
fi

trap cleanup EXIT
trap 'exit 1' INT TERM HUP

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
setsid env -i \
	PATH="$PATH" LANG=C.UTF-8 \
	HOME="$THROW/home" \
	XDG_CONFIG_HOME="$THROW/config" XDG_DATA_HOME="$THROW/data" XDG_CACHE_HOME="$THROW/cache" XDG_STATE_HOME="$THROW/state" \
	XDG_RUNTIME_DIR="$PRIVATE" XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME \
	ACIDTV_ENABLED="$enabled" ACIDTV_WAYLAND="$SOCKET" ACIDTV_LOG="$PRIVATE/shell.log" ACIDTV_PIDFILE="$PRIVATE/shell.pid" \
	"$@" &
child=$!

# setsid makes the child lead a session and process group of its own. A background job of this non-interactive
# shell is never a group leader, so setsid does not fork and the group id is the child's pid; stop_group only
# signals a group while a process with that group id exists, and no other process can have our child's pid as its group id
group=$child

wait "$child"
status=$?
child=

exit "$status"
