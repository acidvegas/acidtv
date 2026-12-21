#!/bin/sh
# acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
# tests/vm/run.sh - install ACID TV in a throwaway Debian 13 VM, check the box record and the driver step, then delete the VM and its disks
#
# usage: sh tests/vm/run.sh --scratch DIR [--image FILE_OR_URL] [--keep-image DIR] [--uefi] [--drivers] [--memory MB] [--timeout MINUTES]
#
# A local developer tool, never run in CI. Each run makes one folder under --scratch for the standalone copy of the image it boots, the seed ISO, a
# per-run SSH key, the known-hosts file, the pid file, the logs and the downloaded image, and removes it when it ends, however
# it ends (exit, Ctrl-C, TERM, HUP), with the VM stopped first. The image is checked against Debian's SHA512SUMS before use:
# a download against the SHA512SUMS beside it, a local --image against a SHA512SUMS in its own folder.
# --keep-image DIR keeps the downloaded image and its SHA512SUMS in a folder you name outside --scratch, checked again on every
# run and never removed. The VM gets user-mode networking only, its SSH port forwarded on 127.0.0.1; nothing on the host runs
# as root. The installer's questions are answered by their text (tests/vm/check.py answer), never with --yes: RetroArch is no.
# Each check prints PASS NAME or FAIL NAME: WHY, the exit status is 0 only when every check passed.
# ACIDTV_KVM: the KVM device (default /dev/kvm), ACIDTV_OVMF: the UEFI firmware folder (default /usr/share/OVMF)

HERE=$(cd "$(dirname "$0")" && pwd -P)
REPO=$(cd "$HERE/../.." && pwd -P)
IMAGE_URL='https://cloud.debian.org/images/cloud/trixie/latest/debian-13-generic-amd64.qcow2' # Debian's own kernel: the genericcloud one has no USB, and xone does not build
RECORD=/usr/local/lib/acidtv/platform.json
STATE=/usr/local/lib/acidtv/xbox-drivers.json
GRACE=10      # Seconds qemu gets after TERM before KILL
BOOT_WAIT=600 # Seconds the VM gets to answer on SSH
KVM=${ACIDTV_KVM:-/dev/kvm}
STANDALONE_PY='
import json, sys

def named(node):
	if isinstance(node, list):
		return next((found for found in map(named, node) if found), None)
	if not isinstance(node, dict):
		return None
	for key, value in node.items():
		if "backing" in key or "data-file" in key or "external-data" in key:
			return key
		if key == "children" and (not isinstance(value, list) or any(not isinstance(child, dict) or child.get("name") != "file" for child in value)):
			return "a child other than its own file"
		found = named(value)
		if found:
			return found
	return None

name = sys.argv[1]
try:
	info = json.load(sys.stdin)
except ValueError:
	sys.exit(f"run.sh: cannot read what qemu-img says about {name}")
if not isinstance(info, dict) or info.get("format") != "qcow2":
	sys.exit(f"run.sh: {name} is not a qcow2 image")
found = named(info)
if found:
	sys.exit(f"run.sh: {name} names {found}, which could hand a file of the host to the VM")
' # Checks what qemu-img info says of an image, on stdin
OVMF=${ACIDTV_OVMF:-/usr/share/OVMF}

usage() {
	echo 'usage: sh tests/vm/run.sh --scratch DIR [--image FILE_OR_URL] [--keep-image DIR] [--uefi] [--drivers] [--memory MB] [--timeout MINUTES]' >&2
	exit 2
}

refuse() {
	echo "run.sh: $*" >&2
	exit 2
}

die() {
	echo "run.sh: $*" >&2
	exit 1
}

# plain_path PATH - absolute, without .., of letters, digits and / . _ @ - only: qemu splits its options on commas, pgrep reads a pattern
plain_path() {
	case "$1" in
		/*) ;;
		*)  return 1 ;;
	esac
	case "$1" in
		*..*|*[!A-Za-z0-9/_.@-]*) return 1 ;;
	esac
}

# inside PATH FOLDER - PATH is FOLDER or under it, both real paths
inside() {
	[ "$2" = / ] && return 0
	case "$1" in
		"$2"|"$2"/*) return 0 ;;
	esac
	return 1
}

# safe_rm PATH - the only removal: the run's own folder, of the shape mktemp gave it, directly under the scratch folder
safe_rm() {
	[ -n "$1" ] && [ -n "$SCRATCH" ] && [ "$SCRATCH" != / ] || return 1
	plain_path "$1" && plain_path "$SCRATCH" || return 1
	case "$1" in
		"$SCRATCH"/acidtv-vm.??????) ;;
		*) return 1 ;;
	esac
	[ "$(dirname "$1")" = "$SCRATCH" ] && [ -d "$1" ] && [ ! -L "$1" ] || return 1
	rm -rf -- "$1"
}

# ours PID - PID is a live process whose command line names the run's folder: never a reused pid or a zombie
ours() {
	case "$1" in
		''|*[!0-9]*) return 1 ;;
	esac
	[ -n "$VMDIR" ] && { tr '\0' '\n' < "/proc/$1/cmdline"; } 2> /dev/null | grep -qF -- "$VMDIR/"
}

# stop_qemu - TERM to the pid qemu wrote, KILL after GRACE seconds
stop_qemu() {
	pid=$(cat "$VMDIR/qemu.pid" 2> /dev/null)
	ours "$pid" || return 0
	kill -s TERM "$pid" 2> /dev/null
	ticks=0
	while ours "$pid" && [ "$ticks" -lt $((GRACE * 4)) ]; do
		sleep 0.25
		ticks=$((ticks + 1))
	done
	if ours "$pid"; then
		kill -s KILL "$pid" 2> /dev/null
	fi
}

# vm_process PID - PID is ours and a qemu or an ssh, the only programs the harness starts that run on: a pager or a tail of a log in the folder is neither
vm_process() {
	ours "$1" || return 1
	case "$(cat "/proc/$1/comm" 2> /dev/null)" in
		qemu-system-*|ssh) return 0 ;; # comm is cut to 15 characters: qemu-system-x86
	esac
	return 1
}

# vm_leftovers - put in left the qemu and ssh processes still running that name the run's folder, and in OTHERS any other one that does
vm_leftovers() {
	left=
	for pid in $(pgrep -f -- "$VMDIR/"); do
		if vm_process "$pid"; then
			left="$left $pid"
		elif ours "$pid"; then
			case "$OTHERS" in *" $pid "*) ;; *) OTHERS="$OTHERS $pid ($(cat "/proc/$pid/comm" 2> /dev/null)) " ;; esac
		fi
	done
}

# stop_leftovers - a qemu or an ssh still running that names the run's folder (a qemu that wrote no pid file) is stopped too, any other program is only reported; fails if a qemu or an ssh stays
stop_leftovers() {
	OTHERS=' '
	for sig in TERM KILL; do
		vm_leftovers
		[ -n "$left" ] || break
		for pid in $left; do
			kill -s "$sig" "$pid" 2> /dev/null
		done
		sleep 1
	done
	vm_leftovers
	[ -z "${OTHERS# }" ] || echo "run.sh: not stopped, they are not the VM or its ssh:$OTHERS" >&2
	[ -z "$left" ]
}

# teardown - always, on exit: stop what runs, stop the VM, remove its folder
teardown() {
	status=$?
	[ -z "$saved_out" ] || exec 1>&3 2>&4 # bash as sh runs this inside the redirection of the step a signal stopped, its log is about to go
	trap '' INT TERM HUP
	[ -z "$signalled" ] || echo 'run.sh: stopped by a signal, removing the VM' >&2
	if [ -n "$child" ]; then
		kill -s TERM "$child" 2> /dev/null
		child=
	fi
	[ -n "$VMDIR" ] || exit "$status"

	stop_qemu
	gone=1
	if ! stop_leftovers; then
		echo "run.sh: still running after KILL: $left" >&2
		gone=
	fi
	safe_rm "$VMDIR"
	if [ -e "$VMDIR" ]; then
		echo "run.sh: could not remove $VMDIR" >&2
		gone=
	fi

	if [ -n "$gone" ]; then
		echo 'VM removed'
	else
		echo 'The VM was NOT fully removed, see above'
		status=1
	fi
	exit "$status"
}

# remote NAME SCRIPT [INPUT] - run SCRIPT in the VM as tv, its first line naming the step. In the background, so a signal is handled at once
remote() {
	ssh -F /dev/null -p "$PORT" -i "$VMDIR/key" -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes \
		-o UserKnownHostsFile="$VMDIR/known_hosts" -o GlobalKnownHostsFile=/dev/null -o StrictHostKeyChecking=accept-new \
		-o ConnectTimeout=5 -o ServerAliveInterval=15 -o ServerAliveCountMax=8 -o LogLevel=ERROR \
		tv@127.0.0.1 "# acidtv-vm step: $1
$2" < "${3:-/dev/null}" 3>&- 4>&- &
	child=$!
	wait "$child"
	rc=$?
	child=
	return "$rc"
}

# check NAME SCRIPT - run SCRIPT in the VM, print PASS NAME, or FAIL NAME with its last line and the end of its output
check() {
	if remote "$1" "$2" > "$VMDIR/$1.log" 2>&1; then
		echo "PASS $1"
		return 0
	fi
	why=$(tail -n 1 "$VMDIR/$1.log")
	echo "FAIL $1: ${why:-no output}"
	tail -n 20 "$VMDIR/$1.log" | sed 's/^/    /'
	FAILED=1
	return 1
}

# check_record - fetch the record and the VM's MAC addresses and machine-id, check it on the host with check.py
check_record() {
	if ! remote record "cat $RECORD" > "$VMDIR/platform.json" 2> "$VMDIR/record.log" || ! remote identifiers 'cat /sys/class/net/*/address /etc/machine-id' > "$VMDIR/identifiers" 2>> "$VMDIR/record.log"; then
		echo "FAIL record: cannot read the record or the VM's addresses $(tail -n 1 "$VMDIR/record.log")"
		FAILED=1
		return 1
	fi
	set --
	while IFS= read -r value; do
		if [ -n "$value" ]; then
			set -- "$@" "--forbid=$value"
		fi
	done < "$VMDIR/identifiers"
	python3 -I "$HERE/check.py" record "$VMDIR/platform.json" --tier light --virt kvm --efi "$EFI" "$@" || FAILED=1
}

# pinned NAME - a version or commit system/xbox-drivers.sh pins
pinned() {
	sed -n "s/^$1='\([0-9A-Za-z.]*\)'.*/\1/p" "$REPO/system/xbox-drivers.sh"
}

# image_line SUMS - write SHA512SUMS's line for the image, fail unless there is exactly one
image_line() {
	awk -v name="$IMAGE_NAME" '($2 == name || $2 == "*" name) && $1 ~ /^[0-9a-f]+$/ && length($1) == 128 { print $1 "  " name; n++ } END { exit n != 1 }' "$1" > "$VMDIR/image.sha512"
}

# checks_out FOLDER - the image in FOLDER matches its SHA512SUMS line
checks_out() {
	(cd "$1" && sha512sum -c --status --strict "$VMDIR/image.sha512") 2> /dev/null
}

# standalone IMAGE - IMAGE is a qcow2 image that names no other file, at any depth of what qemu-img says of it: a backing file or an external data file would hand a file of the host, such as an SSH key, to the VM
standalone() {
	info=$(qemu-img info -f qcow2 -U --output=json "$1") || { echo "run.sh: qemu-img cannot read $1" >&2; return 1; }
	printf '%s\n' "$info" | python3 -I -c "$STANDALONE_PY" "${1##*/}"
}

fetch() {
	curl -fsSL --proto '=https' --retry 2 -o "$2" "$1"
}

SCRATCH=
VMDIR=
child=
signalled=
saved_out=
FAILED=

# Sourced with ACIDTV_VM_FUNCTIONS=1, the unit tests call the functions above directly
[ "${ACIDTV_VM_FUNCTIONS:-}" != 1 ] || return 0 2> /dev/null

scratch_arg=
IMAGE=$IMAGE_URL
KEEP=
UEFI=
DRIVERS=
MEMORY=2048
TIMEOUT=60

while [ $# -gt 0 ]; do
	case "$1" in
		--scratch)    [ $# -ge 2 ] || usage; scratch_arg=$2; shift 2 ;;
		--image)      [ $# -ge 2 ] || usage; IMAGE=$2; shift 2 ;;
		--keep-image) [ $# -ge 2 ] || usage; KEEP=$2; shift 2 ;;
		--uefi)       UEFI=1; shift ;;
		--drivers)    DRIVERS=1; shift ;;
		--memory)     [ $# -ge 2 ] || usage; MEMORY=$2; shift 2 ;;
		--timeout)    [ $# -ge 2 ] || usage; TIMEOUT=$2; shift 2 ;;
		*)            usage ;;
	esac
done

[ -n "$scratch_arg" ] || usage
case "$MEMORY" in ''|*[!0-9]*) usage ;; esac
case "$TIMEOUT" in ''|*[!0-9]*) usage ;; esac
[ "$MEMORY" -ge 1024 ] || refuse '--memory needs at least 1024 MB'
[ "$TIMEOUT" -ge 1 ] || refuse '--timeout needs at least 1 minute'

# Where things live: only in the scratch folder, never the repository, / or the home folder itself
SCRATCH=$(readlink -f -- "$scratch_arg")
[ -n "$SCRATCH" ] || refuse "--scratch $scratch_arg is not a folder"
if inside "$SCRATCH" "$REPO"; then
	refuse "--scratch $SCRATCH is inside the repository"
fi
[ "$SCRATCH" != / ] && [ "$SCRATCH" != "$(readlink -f -- "${HOME:-/}")" ] || refuse '--scratch may not be / or your home folder itself'
plain_path "$SCRATCH" || refuse '--scratch: use a path of letters, digits and / _ . @ - only'
[ -d "$SCRATCH" ] && [ -w "$SCRATCH" ] || refuse "--scratch $SCRATCH is not a writable folder"

LOCAL=
case "$IMAGE" in
	https://*)
		IMAGE_NAME=${IMAGE##*/}
		SUMS_URL=${IMAGE%/*}/SHA512SUMS
		;;
	*://*)
		refuse '--image takes an https:// URL or a local file'
		;;
	*)
		[ -z "$KEEP" ] || refuse '--keep-image is for a downloaded image'
		LOCAL=$(readlink -f -- "$IMAGE")
		[ -n "$LOCAL" ] && [ -f "$LOCAL" ] || refuse "--image $IMAGE is not a file"
		plain_path "$LOCAL" || refuse '--image: use a path of letters, digits and / _ . @ - only'
		IMAGE_NAME=${LOCAL##*/}
		;;
esac
case "$IMAGE_NAME" in
	''|.*|*[!A-Za-z0-9_.-]*) refuse "odd image name: $IMAGE_NAME" ;;
esac

# The image cache is the caller's folder, outside the scratch folder that is emptied and outside the repository
if [ -n "$KEEP" ]; then
	keep_arg=$KEEP
	KEEP=$(readlink -f -- "$KEEP")
	[ -n "$KEEP" ] && [ -d "$KEEP" ] && [ -w "$KEEP" ] || refuse "--keep-image $keep_arg is not a writable folder"
	if inside "$KEEP" "$SCRATCH" || inside "$KEEP" "$REPO" || [ "$KEEP" = / ]; then
		refuse '--keep-image needs a folder outside --scratch and the repository'
	fi
	plain_path "$KEEP" || refuse '--keep-image: use a path of letters, digits and / _ . @ - only'
fi

[ "$(id -u)" != 0 ] || die 'refusing to run as root'
[ -r "$KVM" ] && [ -w "$KVM" ] || die "$KVM is not usable without root: add yourself to the kvm group"
for tool in qemu-system-x86_64 qemu-img ssh ssh-keygen curl git python3 tar sha512sum; do
	command -v "$tool" > /dev/null 2>&1 || die "$tool is not installed"
done
if command -v xorriso > /dev/null 2>&1; then
	set -- xorriso -as mkisofs
elif command -v genisoimage > /dev/null 2>&1; then
	set -- genisoimage
else
	die 'xorriso or genisoimage is needed for the seed ISO'
fi
ISO_TOOL=$*

EFI=no
OVMF_CODE=
if [ -n "$UEFI" ]; then
	EFI=yes
	for pair in 'OVMF_CODE_4M.fd OVMF_VARS_4M.fd' 'OVMF_CODE.fd OVMF_VARS.fd'; do
		set -- $pair
		if [ -f "$OVMF/$1" ] && [ -f "$OVMF/$2" ]; then
			OVMF_CODE=$OVMF/$1
			OVMF_VARS=$OVMF/$2
			break
		fi
	done
	[ -n "$OVMF_CODE" ] || die "no UEFI firmware in $OVMF: install the ovmf package"
	plain_path "$OVMF_CODE" || die "odd firmware path: $OVMF_CODE"
fi

XONE_VERSION=$(pinned XONE_VERSION)
XONE_COMMIT=$(pinned XONE_COMMIT)
XPADNEO_VERSION=$(pinned XPADNEO_VERSION)
XPADNEO_COMMIT=$(pinned XPADNEO_COMMIT)
for commit in "$XONE_COMMIT" "$XPADNEO_COMMIT"; do
	case "$commit" in *[!0-9a-f]*|'') die 'cannot read the pinned commits in system/xbox-drivers.sh' ;; esac
	[ "${#commit}" = 40 ] || die 'cannot read the pinned commits in system/xbox-drivers.sh'
done
[ -n "$XONE_VERSION" ] && [ -n "$XPADNEO_VERSION" ] || die 'cannot read the pinned versions in system/xbox-drivers.sh'

exec 3>&1 4>&2 # The real stdout and stderr, for teardown
saved_out=1
trap teardown EXIT
trap 'signalled=1; exit 1' INT TERM HUP # The message is teardown's: here, output may still go to a step's log

VMDIR=$(mktemp -d "$SCRATCH/acidtv-vm.XXXXXX") || die 'cannot make the VM folder'
echo "VM folder: $VMDIR"

# The image, checked against SHA512SUMS before anything boots from it
mkdir "$VMDIR/image" || die 'cannot make the image folder'
if [ -n "$LOCAL" ]; then
	[ -f "${LOCAL%/*}/SHA512SUMS" ] || die "no SHA512SUMS beside $LOCAL: get it from the folder the image came from"
	image_line "${LOCAL%/*}/SHA512SUMS" || die "SHA512SUMS has no single line for $IMAGE_NAME"
	checks_out "${LOCAL%/*}" || die "$IMAGE_NAME does not match its SHA512SUMS, stopping before boot"
	BASE=$LOCAL
else
	echo "Fetching $SUMS_URL"
	fetch "$SUMS_URL" "$VMDIR/image/SHA512SUMS" || die "cannot download $SUMS_URL"
	image_line "$VMDIR/image/SHA512SUMS" || die "SHA512SUMS has no single line for $IMAGE_NAME"
	if [ -n "$KEEP" ] && [ -f "$KEEP/$IMAGE_NAME" ] && checks_out "$KEEP"; then
		echo "Using the kept image in $KEEP"
		BASE=$KEEP/$IMAGE_NAME
	else
		echo "Downloading $IMAGE"
		fetch "$IMAGE" "$VMDIR/image/$IMAGE_NAME" || die "cannot download $IMAGE"
		checks_out "$VMDIR/image" || die "$IMAGE_NAME does not match SHA512SUMS, stopping before boot"
		BASE=$VMDIR/image/$IMAGE_NAME
		if [ -n "$KEEP" ]; then
			mv -f "$VMDIR/image/$IMAGE_NAME" "$KEEP/$IMAGE_NAME" && cp "$VMDIR/image/SHA512SUMS" "$KEEP/SHA512SUMS" || die "cannot keep the image in $KEEP"
			BASE=$KEEP/$IMAGE_NAME
		fi
	fi
fi

# The VM boots a standalone copy of the image in its folder, checked before and after the copy: never the image, never a file it names
standalone "$BASE" || die "refusing $IMAGE_NAME"
qemu-img convert -U -f qcow2 -O qcow2 "$BASE" "$VMDIR/disk.qcow2" || die "cannot copy $IMAGE_NAME"
standalone "$VMDIR/disk.qcow2" || die "refusing the copy of $IMAGE_NAME"
qemu-img resize -q -f qcow2 "$VMDIR/disk.qcow2" 16G || die 'cannot grow the disk'

# A per-run SSH key, the seed ISO cloud-init reads (volume label cidata)
ssh-keygen -t ed25519 -N '' -C acidtv-vm -f "$VMDIR/key" -q || die 'cannot make the SSH key'
PUBKEY=$(cat "$VMDIR/key.pub")
printf '%s\n' "$PUBKEY" | grep -Eqx 'ssh-ed25519 [A-Za-z0-9+/]+=* acidtv-vm' || die 'ssh-keygen made an unexpected public key'
sed "s|@PUBKEY@|$PUBKEY|" "$HERE/user-data.in" > "$VMDIR/user-data" || die 'cannot write user-data'
printf 'instance-id: %s\nlocal-hostname: acidtv-vm\n' "${VMDIR##*/}" > "$VMDIR/meta-data" || die 'cannot write meta-data'
$ISO_TOOL -quiet -output "$VMDIR/seed.iso" -volid cidata -joliet -rock "$VMDIR/user-data" "$VMDIR/meta-data" || die 'cannot make the seed ISO'

PORT=$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])') || die 'cannot find a free port'

set -- qemu-system-x86_64 -name acidtv-vm -enable-kvm -cpu host -smp 2 -m "$MEMORY" -display none \
	-serial "file:$VMDIR/console.log" -pidfile "$VMDIR/qemu.pid" -daemonize \
	-drive "if=virtio,format=qcow2,file=$VMDIR/disk.qcow2" \
	-drive "if=virtio,format=raw,readonly=on,file=$VMDIR/seed.iso" \
	-netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$PORT-:22" -device virtio-net-pci,netdev=n0
if [ -n "$UEFI" ]; then
	cp "$OVMF_VARS" "$VMDIR/OVMF_VARS.fd" && chmod 600 "$VMDIR/OVMF_VARS.fd" || die 'cannot copy the UEFI variables'
	set -- "$@" -drive "if=pflash,format=raw,unit=0,readonly=on,file=$OVMF_CODE" -drive "if=pflash,format=raw,unit=1,file=$VMDIR/OVMF_VARS.fd"
fi
echo "Booting the VM, SSH on 127.0.0.1:$PORT"
"$@" 3>&- 4>&- || die 'qemu did not start' # The daemon keeps no copy of the terminal

waited=0
until remote boot true > /dev/null 2>&1; do
	if ! ours "$(cat "$VMDIR/qemu.pid" 2> /dev/null)"; then
		echo 'FAIL boot: qemu stopped'
		tail -n 20 "$VMDIR/console.log" 2> /dev/null | sed 's/^/    /'
		exit 1
	fi
	if [ "$waited" -ge "$BOOT_WAIT" ]; then
		echo "FAIL boot: no SSH after $BOOT_WAIT seconds"
		tail -n 20 "$VMDIR/console.log" 2> /dev/null | sed 's/^/    /'
		exit 1
	fi
	sleep 5
	waited=$((waited + 5))
done
remote cloud-init 'cloud-init status --wait > /dev/null 2>&1; true' > /dev/null 2>&1

# The working tree as git sees it, tracked files and new ones it does not ignore
git -C "$REPO" ls-files -z --cached --others --exclude-standard > "$VMDIR/files" || die 'git cannot list the files'
tar -C "$REPO" --null -T "$VMDIR/files" -cf "$VMDIR/tree.tar" || die 'cannot pack the working tree'
if ! remote copy 'mkdir -p ~/acidtv && tar -xf - -C ~/acidtv' "$VMDIR/tree.tar" > "$VMDIR/copy.log" 2>&1; then
	echo "FAIL copy: $(tail -n 1 "$VMDIR/copy.log")"
	exit 1
fi

ANSWER="python3 -I tests/vm/check.py answer --timeout $((TIMEOUT * 60))"

if check install "cd ~/acidtv && $ANSWER -- ./install.sh"; then
	check_record

	check detect-only 'cd ~/acidtv || exit 1
before=$(mktemp) && after=$(mktemp) || exit 1
sudo python3 -I tests/vm/check.py snapshot --home "$HOME" > "$before" || { echo "cannot list the paths the installer may touch"; exit 1; }
./install.sh --detect-only || { echo "install.sh --detect-only failed"; exit 1; }
sudo python3 -I tests/vm/check.py snapshot --home "$HOME" > "$after" || { echo "cannot list the paths the installer may touch"; exit 1; }
diff "$before" "$after" || { echo "install.sh --detect-only changed what the installer may touch"; exit 1; }'

	check rerun "cd ~/acidtv && $ANSWER -- ./install.sh || exit 1
source=\$(python3 -I system/detect.py get $RECORD tier_source) || exit 1
[ \"\$source\" = kept ] || { echo \"tier_source is \$source, not kept\"; exit 1; }"

	check drivers-dry "cd ~/acidtv || exit 1
out=\$(sh system/xbox-drivers.sh install --dry-run) || { printf '%s\n' \"\$out\"; echo 'the dry run failed'; exit 1; }
printf '%s\n' \"\$out\"
for commit in $XONE_COMMIT $XPADNEO_COMMIT; do
	case \"\$out\" in *\"\$commit\"*) ;; *) echo \"the dry run does not name commit \$commit\"; exit 1 ;; esac
done
modules=\$(sudo dkms status 2> /dev/null)
[ -z \"\$modules\" ] || { printf '%s\n' \"\$modules\"; echo 'dkms status is not empty after a dry run'; exit 1; }"

	if [ -n "$DRIVERS" ]; then
		check drivers-install "cd ~/acidtv && python3 -I tests/vm/check.py answer --drivers --timeout $((TIMEOUT * 60)) -- ./install.sh || exit 1
modules=\$(sudo dkms status)
printf '%s\n' \"\$modules\"
printf '%s\n' \"\$modules\" | grep -F 'xone/$XONE_VERSION,' | grep -q ': installed' || { echo 'dkms does not list xone/$XONE_VERSION as installed'; exit 1; }
printf '%s\n' \"\$modules\" | grep -F 'hid-xpadneo/$XPADNEO_VERSION,' | grep -q ': installed' || { echo 'dkms does not list hid-xpadneo/$XPADNEO_VERSION as installed'; exit 1; }
sudo modprobe xone_gip || { echo 'modprobe xone_gip failed'; exit 1; }
sudo test -f $STATE || { echo 'no $STATE'; exit 1; }"

		check drivers-remove "cd ~/acidtv && $ANSWER -- ./install.sh --remove-drivers || exit 1
modules=\$(sudo dkms status)
[ -z \"\$modules\" ] || { printf '%s\n' \"\$modules\"; echo 'dkms status is not empty after the removal'; exit 1; }
! sudo test -e /etc/modprobe.d/xone-blacklist.conf || { echo '/etc/modprobe.d/xone-blacklist.conf is still there'; exit 1; }
! sudo test -e $STATE || { echo '$STATE is still there'; exit 1; }"
	fi
else
	echo '    the other checks need the install, stopping here'
fi

[ -z "$FAILED" ] || exit 1
exit 0
