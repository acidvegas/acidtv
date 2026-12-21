# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_xbox_drivers.py - system/xbox-drivers.sh against fake git, dkms, apt-get, sudo, curl, bsdtar, uname and mokutil

import hashlib
import io
import json
import re
import tarfile
import unittest

from sandbox import REPO, SHELL_FAKES, SandboxedTestCase


SCRIPT         = 'system/xbox-drivers.sh'
STATE          = '/usr/local/lib/acidtv/xbox-drivers.json'
XONE_URL       = 'https://github.com/dlundqvist/xone'
XONE_COMMIT    = 'f2aa9fe01103d7600553b505b298ff0bd47ff280'
XPADNEO_URL    = 'https://github.com/atar-axis/xpadneo'
XPADNEO_COMMIT = 'e8f103a77f777c2c54536dd947969cf228699c13'
XONE_DIR       = '/usr/src/xone-0.5.8'
XPADNEO_DIR    = '/usr/src/hid-xpadneo-v0.10.5'
KERNEL         = '7.0.0-48-generic'
DONGLES        = ('02e6', '02fe', '02f9', '091e')
DKMS_KEY       = '/var/lib/dkms/mok.pub'
SHIM_KEY       = '/var/lib/shim-signed/mok/MOK.der'
KEY_NOTES      = ( # Printed before mokutil asks for its password, verbatim
	'Secure Boot is on. Choose a one-time password now; you type it once more at the next restart.',
	'Plug in a keyboard for the next restart: a blue screen (MOK Manager) asks for this password, and it gives up after a short wait.',
	'Pick Enroll MOK, then Continue, then type the password.',
)
SUDO_ALLOWED   = {'apt-get', 'mkdir', 'rm', 'tar', 'sed', 'install', 'dkms', 'udevadm', 'mokutil', 'sha256sum', 'mv'}
PLACED_ETC     = { # Where each config file lands, and the file of the root-owned copy it comes from
	'/etc/modprobe.d/xone-blacklist.conf'               : f'{XONE_DIR}/install/modprobe.conf',
	'/etc/modprobe.d/xpadneo.conf'                      : f'{XPADNEO_DIR}/etc-modprobe.d/xpadneo.conf',
	'/etc/udev/rules.d/60-xpadneo.rules'                : f'{XPADNEO_DIR}/etc-udev-rules.d/60-xpadneo.rules',
	'/etc/udev/rules.d/70-xpadneo-disable-hidraw.rules' : f'{XPADNEO_DIR}/etc-udev-rules.d/70-xpadneo-disable-hidraw.rules',
}
SOURCES        = { # A few files of each pinned tree, enough for the script to stage and copy
	'xone/dkms.conf'                                              : 'PACKAGE_NAME="xone"\nPACKAGE_VERSION="#VERSION#"\nAUTOINSTALL="yes"\n',
	'xone/bus/bus.c'                                              : 'MODULE_VERSION("#VERSION#");\n',
	'xone/transport/dongle.c'                                     : 'MODULE_VERSION("#VERSION#");\n',
	'xone/install/modprobe.conf'                                  : 'blacklist xpad\nblacklist mt76x2u\n',
	'xone/install.sh'                                             : 'find "$source" -exec sed -i "s/#VERSION#/$version/" {} +\n',
	'xpadneo/hid-xpadneo/dkms.conf.in'                            : 'PACKAGE_NAME="hid-xpadneo"\nPACKAGE_VERSION="@DO_NOT_CHANGE@"\nAUTOINSTALL="yes"\n\nPOST_INSTALL="dkms.post_install"\nPOST_REMOVE="dkms.post_remove"\n',
	'xpadneo/hid-xpadneo/dkms.post_install'                       : '#!/bin/sh\n',
	'xpadneo/hid-xpadneo/etc-modprobe.d/xpadneo.conf'             : 'alias hid:b0005g*v0000045Ep000002E0 hid_xpadneo\n',
	'xpadneo/hid-xpadneo/etc-udev-rules.d/60-xpadneo.rules'       : '# Mark devices supported by xpadneo\n',
	'xpadneo/hid-xpadneo/etc-udev-rules.d/70-xpadneo-disable-hidraw.rules' : '# hidraw\n',
	'xpadneo/install.sh'                                          : '#!/bin/bash\n',
}

GIT_FAKE = '''
[ "$1" = -c ] && shift 2
case "${PWD##*/}" in
	xone)    name=xone    head=${FAKE_HEAD_XONE:-@XONE@} ;;
	xpadneo) name=xpadneo head=${FAKE_HEAD_XPADNEO:-@XPADNEO@} ;;
	*)       echo "git outside a clone: $PWD" >&2; exit 1 ;;
esac
case "$1" in
	init|checkout) exit 0 ;;
	fetch)
		for arg in "$@"; do [ "$arg" = "${FAKE_FETCH_FAIL:-}" ] && exit 128; done
		exit 0 ;;
	rev-parse) echo "$head" ;;
	archive)
		out= tree=
		shift
		while [ $# -gt 0 ]; do
			case "$1" in -o) out=$2; shift ;; --*) ;; *) tree=$1 ;; esac
			shift
		done
		src="$FAKE_SRC/$name"
		case "$tree" in *:*) src="$src/${tree#*:}" ;; esac
		tar -c -f "$out" -C "$src" . ;;
	*) exit 1 ;;
esac'''.replace('@XONE@', XONE_COMMIT).replace('@XPADNEO@', XPADNEO_COMMIT)
DKMS_FAKE = '''
[ "$1" = status ] || exit 0
shift
module= version=
while [ $# -gt 0 ]; do
	case "$1" in -m) module=$2; shift ;; -v) version=$2; shift ;; esac
	shift
done
printf '%s\\n' "${FAKE_DKMS_STATUS:-}" | while IFS= read -r line; do
	case "$line" in "$module/"*|"$module, "*) ;; *) continue ;; esac
	if [ -n "$version" ]; then
		case "$line" in "$module/$version,"*|"$module/$version:"*|"$module, $version,"*|"$module, $version:"*) ;; *) continue ;; esac
	fi
	echo "$line"
done'''
SUDO_FAKE = '''
[ -n "${FAKE_SUDO_FAIL:-}" ] && exit 1 # No cached credentials and no terminal to ask on
[ "$1" = -n ] && shift
last=
for arg in "$@"; do before=$last; last=$arg; done
case "$1" in
	apt-get)
		for arg in "$@"; do
			for bad in ${FAKE_APT_FAIL:-}; do [ "$arg" = "$bad" ] && exit 100; done
		done ;;
	dkms)
		[ "$2 $4" = "${FAKE_DKMS_FAIL:-}" ] && exit 1 ;;
	mokutil) # --test-key answers $FAKE_KEY_STATE, and $FAKE_KEY_AFTER once right after an import
		case "$2" in
			--test-key)
				if [ -e "$FAKE_OUT/imported" ]; then
					rm -f "$FAKE_OUT/imported"
					echo "$3 ${FAKE_KEY_AFTER:-is already in the enrollment request}"
				else
					echo "$3 ${FAKE_KEY_STATE:-is already enrolled}"
				fi ;;
			--import)
				[ -n "${FAKE_IMPORT_FAIL:-}" ] && exit 1
				: > "$FAKE_OUT/imported" ;;
		esac ;;
	tar)
		cat > "$FAKE_OUT/tar$(printf %s "$last" | tr / _)"
		echo @@SUDO@@
		exit 0 ;;
	install)
		case "$before" in /usr/src/*)
			printf %s "$before" > "$FAKE_OUT/$(printf %s "$last" | tr / _)"
			echo @@SUDO@@
			exit 0 ;;
		esac
		if [ -n "${FAKE_FIRMWARE_SWAP:-}" ]; then # Root's copy of a firmware holds this, not what the script checked
			case "$last" in /lib/firmware/*)
				cat > /dev/null
				printf %s "$FAKE_FIRMWARE_SWAP" > "$FAKE_OUT/$(printf %s "$last" | tr / _)"
				echo @@SUDO@@
				exit 0 ;;
			esac
		fi ;;
	sha256sum) # Checks the copy sudo install saved for the path named on stdin
		read -r sum file
		printf '%s  %s\n' "$sum" "$FAKE_OUT/$(printf %s "$file" | tr / _)" | sha256sum -c --status -
		status=$?
		echo @@SUDO@@
		exit $status ;;
	mv)
		mv -f "$FAKE_OUT/$(printf %s "$before" | tr / _)" "$FAKE_OUT/$(printf %s "$last" | tr / _)"
		status=$?
		echo @@SUDO@@
		exit $status ;;
	rm)
		case "$last" in /lib/firmware/*) rm -f "$FAKE_OUT/$(printf %s "$last" | tr / _)" ;; esac ;;
esac
''' + SHELL_FAKES['sudo'] # The shared fake copies the source of sudo install, a /usr/src copy only exists on a real box
UNAME_FAKE  = 'case "$1" in -r) echo "${FAKE_KERNEL:-' + KERNEL + '}" ;; -m) echo x86_64 ;; *) echo Linux ;; esac'
CURL_FAKE   = '''
while [ $# -gt 0 ]; do
	[ "$1" = -o ] && { cp "$FAKE_CURL_FILE" "$2"; exit; }
	shift
done
exit 22'''
BSDTAR_FAKE = '''
archive= folder=
while [ $# -gt 1 ]; do
	case "$1" in -xf) archive=$2; shift ;; -C) folder=$2; shift ;; esac
	shift
done
cp "${FAKE_BIN_FILE:-$archive}" "$folder/$1"'''


class XboxDriverTests(SandboxedTestCase):
	'''system/xbox-drivers.sh install, key and remove: pinned commits, root-owned copies, DKMS, the dongle firmware, the Secure Boot key, the state file, and taking out only what ACID TV put there'''

	def setUp(self):
		super().setUp()
		self.src = self.tmp / 'src'
		for relative, text in SOURCES.items():
			(self.src / relative).parent.mkdir(parents=True, exist_ok=True)
			(self.src / relative).write_text(text)
		self.cab = self.write('a cabinet file')
		for name, body in (('git', GIT_FAKE), ('dkms', DKMS_FAKE), ('sudo', SUDO_FAKE), ('uname', UNAME_FAKE), ('curl', CURL_FAKE), ('bsdtar', BSDTAR_FAKE)):
			self.shell_fake(name, body)

	def write(self, text: str, name: str | None = None):
		'''
		Write text to a new file in the temp folder and return its path

		:param text: what the file holds
		:param name: file name, a numbered one when not given
		'''

		path = self.tmp / (name or f'file-{len(list(self.tmp.glob("file-*")))}')
		path.write_text(text)

		return path

	def put(self, relpath: str, text: str = ''):
		'''
		Create a file under the fake root, as if it were on the box

		:param relpath: path on the box
		:param text: what it holds
		'''

		path = self.root / relpath.lstrip('/')
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text)

	def drivers(self, *args: str, script=SCRIPT, tty: bool = False, **env: str):
		'''
		Run install on a Debian box without Secure Boot, outside a VM, with room to spare, then args, and return the ScriptResult

		:param args: more arguments, a later flag wins over the defaults
		:param script: the script, a test's own copy when given
		:param tty: give it a terminal on stdin
		:param env: variables added to its environment
		'''

		env = {'ACIDTV_ROOT': str(self.root), 'FAKE_SRC': str(self.src), 'FAKE_CURL_FILE': str(self.cab), **env}

		return self.run_script(script, 'install', '--distro', 'debian', '--secure-boot', 'no', '--virt', 'none', '--free-mb', '5000', *args, env=env, tty=tty)

	def key(self, secure_boot: str = 'no', virt: str = 'none', tty: bool = False, without: tuple[str, ...] = (), **env: str):
		'''
		Run the key subcommand and return the ScriptResult, sudo mokutil --test-key answers $FAKE_KEY_STATE, and $FAKE_KEY_AFTER right after an import

		:param secure_boot: yes, no or unknown
		:param virt: systemd-detect-virt's answer
		:param tty: give it a terminal on stdin, stdout stays a pipe
		:param without: commands left off its PATH
		:param env: variables added to its environment
		'''

		return self.run_script(SCRIPT, 'key', '--secure-boot', secure_boot, '--virt', virt, env={'ACIDTV_ROOT': str(self.root), **env}, tty=tty, without=without)

	def imports(self, result) -> list[list[str]]:
		'''
		Return the mokutil --import calls

		:param result: the ScriptResult
		'''

		return [call for call in result.calls if '--import' in call]

	def with_hashes(self, digest: str):
		'''
		Copy the script with every XONE_FIRMWARE hash replaced by digest, return the copy's path

		:param digest: SHA-256 in hex
		'''

		text, count = re.subn(r'\b[0-9a-f]{64}\b', digest, (REPO / SCRIPT).read_text())
		self.assertEqual(count, len(DONGLES))
		path = self.tmp / 'xbox-drivers.sh'
		path.write_text(text)

		return path

	def staged(self, result, folder: str) -> dict[str, str]:
		'''
		Return the files the root tar received for folder, by name

		:param result: the ScriptResult
		:param folder: the /usr/src folder
		'''

		data = (result.out / ('tar' + folder.replace('/', '_'))).read_bytes()

		with tarfile.open(fileobj=io.BytesIO(data)) as archive:
			return {member.name.removeprefix('./'): archive.extractfile(member).read().decode() for member in archive.getmembers() if member.isfile()}

	def sudo(self, result) -> list[list[str]]:
		'''
		Return the calls made through sudo, without sudo

		:param result: the ScriptResult
		'''

		return [call[1:] for call in result.calls if call[0] == 'sudo']

	def firmware_installs(self, result) -> list[list[str]]:
		'''
		Return the sudo mv calls that put a checked dongle firmware under its own name

		:param result: the ScriptResult
		'''

		return [call for call in result.calls if call[:2] == ['sudo', 'mv'] and call[-1].startswith('/lib/firmware/')]

	def put_firmware(self):
		'''Leave all four dongle firmware files on the box'''

		for dongle in DONGLES:
			self.put(f'/lib/firmware/xone_dongle_{dongle}.bin', 'firmware')

	def put_configs(self):
		'''Leave every config file the drivers place on the box'''

		for path in PLACED_ETC:
			self.put(path)

	def put_state(self, xone: str | None = '0.5.8', xpadneo: str | None = 'v0.10.5', firmware: bool = True, **keys):
		'''
		Leave a state file of an earlier run on the box, None for a driver ACID TV does not own

		:param xone: version ACID TV recorded for xone
		:param xpadneo: version ACID TV recorded for xpadneo
		:param firmware: xone's dongle firmware was in place
		:param keys: cert and enrolled_by_us
		'''

		self.put(STATE, json.dumps(state(xone, xpadneo, firmware, **keys)))

	def saved_state(self, result) -> dict:
		'''
		Return the state file a run wrote last

		:param result: the ScriptResult
		'''

		return json.loads(result.saved(STATE))

	def remove(self, tty: bool = False, input: str | None = None, **env: str):
		'''
		Run the remove subcommand and return the ScriptResult

		:param tty: give it a terminal on stdin, stdout stays a pipe
		:param input: what is typed or piped into it
		:param env: variables added to its environment
		'''

		return self.run_script(SCRIPT, 'remove', env={'ACIDTV_ROOT': str(self.root), **env}, tty=tty, input=input)

	def removals(self, result, module: str) -> list[list[str]]:
		'''
		Return the sudo calls of a run that take something of a module out: its DKMS versions, its /usr/src copies and the files placed for it

		:param result: the ScriptResult
		:param module: xone or xpadneo
		'''

		return [c for c in self.sudo(result) if c[:2] in (['dkms', 'remove'], ['rm', '-rf'], ['rm', '-f']) and any(module in arg for arg in c) and c[-1] != STATE]

	def test_dry_run_touches_nothing(self):
		result = self.drivers('--dry-run')
		for text in (XONE_COMMIT, XPADNEO_COMMIT, XONE_DIR, XPADNEO_DIR):
			self.assertIn(text, result.stdout)
		self.assertEqual(result.returncode, 0)
		self.assertEqual(result.calls, [])
		result = self.drivers('--dry-run', '--secure-boot', 'yes')
		self.assertIn('mokutil --import', result.stdout)
		self.assertEqual(result.calls, [])

	def test_installs_both_by_commit_through_dkms(self):
		self.put_firmware()
		result = self.drivers()
		calls  = result.calls
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertIn(['git', 'fetch', '-q', '--depth', '1', XONE_URL, XONE_COMMIT], calls)
		self.assertIn(['git', 'fetch', '-q', '--depth', '1', XPADNEO_URL, XPADNEO_COMMIT], calls)
		self.assertFalse(any('--branch' in c or 'v0.5.8' in c for c in calls if c[0] == 'git'))
		for module, version in (('xone', '0.5.8'), ('hid-xpadneo', 'v0.10.5')):
			for verb in ('add', 'build', 'install'):
				self.assertTrue(any(c[:6] == ['sudo', 'dkms', verb, '-m', module, '-v'] and version in c for c in calls), (module, verb))
			self.assertIn(['sudo', 'tar', '-x', '--no-same-owner', '-C', f'/usr/src/{module}-{version}'], calls)
		for verb in ('build', 'install'):
			self.assertTrue(all(c[-2:] == ['-k', KERNEL] for c in calls if c[:3] == ['sudo', 'dkms', verb]))

	def test_sudo_never_runs_a_downloaded_file(self):
		for result in (self.drivers(), self.drivers(FAKE_HEAD_XONE='0' * 40)):
			for call in result.calls:
				if call[0] == 'sudo':
					self.assertIn(call[1], SUDO_ALLOWED, call)
			etc = [c for c in result.calls if c[:2] == ['sudo', 'install'] and c[-1].startswith('/etc/')]
			self.assertTrue(etc and all(c[-2].startswith('/usr/src/') for c in etc), etc)

	def test_every_config_is_placed_from_the_root_owned_copy(self):
		result = self.drivers()
		for dest, source in PLACED_ETC.items():
			self.assertEqual(result.saved(dest), source)
			self.assertTrue(any(c[:2] == ['sudo', 'install'] and c[-2:] == [source, dest] and '-o' in c and 'root' in c and '644' in c for c in result.calls), dest)
		self.assertIn(['sudo', 'udevadm', 'control', '--reload'], result.calls)

	def test_xone_version_is_set_before_the_root_copy(self):
		result = self.drivers()
		files  = self.staged(result, XONE_DIR)
		self.assertIn('PACKAGE_VERSION="0.5.8"', files['dkms.conf'])
		self.assertEqual(files['bus/bus.c'], 'MODULE_VERSION("0.5.8");\n')
		self.assertEqual(files['transport/dongle.c'], 'MODULE_VERSION("0.5.8");\n')
		self.assertFalse([name for name, text in files.items() if '#VERSION#' in text and name.endswith(('.c', 'dkms.conf'))])
		self.assertFalse(any('#VERSION#' in ' '.join(c) for c in self.sudo(result)))

	def test_xpadneo_hooks_are_stripped_from_the_root_owned_copy(self):
		result = self.drivers()
		files  = self.staged(result, XPADNEO_DIR)
		self.assertIn('PACKAGE_VERSION="v0.10.5"', files['dkms.conf'])
		strip  = [c for c in result.calls if c[:2] == ['sudo', 'sed'] and c[-1] == f'{XPADNEO_DIR}/dkms.conf']
		self.assertTrue(strip, 'no sed on the root-owned dkms.conf')
		self.assertTrue(any('POST_INSTALL' in arg for arg in strip[0]) and any('POST_REMOVE' in arg for arg in strip[0]), strip)
		order = [i for i, c in enumerate(result.calls) if c[:2] == ['sudo', 'tar'] and c[-1] == XPADNEO_DIR] + [result.calls.index(strip[0])]
		order.append(next(i for i, c in enumerate(result.calls) if c[:3] == ['sudo', 'dkms', 'add'] and 'hid-xpadneo' in c))
		self.assertEqual(order, sorted(order), 'copy, then strip the hooks, then dkms add')

	def test_stray_ertm_override_is_removed(self):
		self.put('/etc/modprobe.d/99-xpadneo-bluetooth.conf', 'options bluetooth disable_ertm=Y\n')
		self.assertIn(['sudo', 'rm', '-f', '/etc/modprobe.d/99-xpadneo-bluetooth.conf'], self.drivers().calls)
		(self.root / 'etc/modprobe.d/99-xpadneo-bluetooth.conf').unlink()
		self.assertFalse(any('99-xpadneo-bluetooth.conf' in ' '.join(c) for c in self.drivers().calls))

	def test_commit_mismatch_stops_only_that_driver(self):
		result = self.drivers(FAKE_HEAD_XONE='0' * 40)
		self.assertEqual(result.returncode, 1)
		self.assertIn('not the pinned commit', result.stdout)
		self.assertFalse(any('xone' in ' '.join(c) for c in result.calls if c[0] == 'sudo' and c[1] != 'apt-get'))
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] and 'hid-xpadneo' in c for c in result.calls))

	def test_fetch_failure_skips_and_says_so(self):
		result = self.drivers(FAKE_FETCH_FAIL=XPADNEO_URL)
		self.assertEqual(result.returncode, 1)
		self.assertIn('could not download xpadneo', result.stdout)
		self.assertFalse(any('hid-xpadneo' in c for c in result.calls if c[:2] == ['sudo', 'dkms']))
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] and 'xone' in c for c in result.calls))

	def test_unowned_other_version_is_left_alone(self):
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS=f'hid-xpadneo/v0.11-pre-117-g75158dd, {KERNEL}, x86_64: installed')
		self.assertIn('xpadneo is already installed, not by ACID TV, leaving it alone', result.stdout)
		self.assertFalse(any('xpadneo' in ' '.join(c) for c in result.calls if c[0] in ('git', 'sudo') and c[-1] != STATE))
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] and 'xone' in c for c in result.calls))
		self.assertEqual(result.returncode, 0)
		self.assertEqual(self.saved_state(result), state('0.5.8', None))

	def test_unowned_same_version_is_left_alone(self):
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0)
		self.assertEqual(result.stdout.count('not by ACID TV, leaving it alone'), 2)
		self.assertFalse([c for c in result.calls if c[0] in ('git', 'curl', 'bsdtar')])
		self.assertEqual([c for c in self.sudo(result) if c[0] != 'apt-get'], []) # No firmware, no /etc file, no state claiming them

	def test_unowned_source_copy_is_left_alone(self):
		self.put('/usr/src/hid-xpadneo-v0.10.5/dkms.conf', 'PACKAGE_VERSION="v0.10.5"\nPOST_INSTALL="dkms.post_install"\n')
		result = self.drivers()
		self.assertIn('xpadneo is already installed, not by ACID TV', result.stdout)
		self.assertFalse(any('xpadneo' in ' '.join(c) for c in result.calls if c[0] in ('git', 'sudo') and c[-1] != STATE))

	def test_owned_driver_left_alone_beside_a_version_not_ours(self):
		self.put_state()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nxone/0.6.0, {KERNEL}, x86_64: installed')
		self.assertIn('xone 0.6.0 is installed, not by ACID TV', result.stdout)
		self.assertFalse(any('xone' in ' '.join(c) for c in result.calls if c[0] in ('git', 'sudo', 'curl') and c[-1] != STATE))

	def test_owned_driver_newer_than_the_pin_is_left_as_is(self):
		self.put_state(xone='0.6.0', xpadneo='v0.11.0', firmware=False) # Recorded by a later ACID TV, before a rollback
		self.put_configs()
		before = (self.root / STATE.lstrip('/')).read_text()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.6.0, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.11.0, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('xone 0.6.0 is newer than this ACID TV pins, left as is', result.stdout)
		self.assertIn('xpadneo v0.11.0 is newer than this ACID TV pins, left as is', result.stdout)
		self.assertFalse([c for c in result.calls if c[0] in ('git', 'curl')]) # No build, and no firmware either
		self.assertEqual([c for c in self.sudo(result) if c[0] != 'apt-get'], []) # Nothing retired, no state written
		self.assertEqual((self.root / STATE.lstrip('/')).read_text(), before)

	def test_same_version_installed_with_firmware_is_skipped(self):
		self.put_state()
		self.put_firmware()
		self.put_configs()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0)
		self.assertIn('already installed', result.stdout)
		self.assertFalse([c for c in result.calls if c[0] in ('git', 'curl')])
		self.assertFalse([c for c in self.sudo(result) if c[0] != 'apt-get' and c[-1] != STATE])

	def test_missing_config_is_placed_without_a_rebuild(self):
		self.put_state()
		self.put_firmware()
		self.put_configs()
		(self.root / 'etc/udev/rules.d/60-xpadneo.rules').unlink()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0)
		self.assertFalse([c for c in result.calls if c[0] == 'git'])
		self.assertFalse([c for c in result.calls if c[:2] == ['sudo', 'dkms']])
		self.assertEqual(result.saved('/etc/udev/rules.d/60-xpadneo.rules'), PLACED_ETC['/etc/udev/rules.d/60-xpadneo.rules'])

	def test_installed_for_another_kernel_is_built_for_this_one(self):
		self.put_state()
		result = self.drivers(FAKE_DKMS_STATUS='xone/0.5.8, 6.1.0-18-amd64, x86_64: installed')
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'add'] and 'xone' in c for c in result.calls))
		for verb in ('build', 'install'):
			self.assertIn(['sudo', 'dkms', verb, '-m', 'xone', '-v', '0.5.8', '-k', KERNEL], result.calls)

	def test_interrupted_install_is_finished_on_rerun(self):
		self.put_state(xone='', firmware=False) # Claimed before the root copy, never built
		result = self.drivers(FAKE_DKMS_STATUS='xone/0.5.8: added')
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'add'] and 'xone' in c for c in result.calls))
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'build'] and 'xone' in c for c in result.calls))
		self.assertIn(['sudo', 'rm', '-rf', XONE_DIR], result.calls) # A half-extracted copy is replaced

	def test_built_but_not_installed_is_only_installed(self):
		self.put_state()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: built')
		self.assertFalse(any(c[:3] in (['sudo', 'dkms', 'add'], ['sudo', 'dkms', 'build']) and 'xone' in c for c in result.calls))
		self.assertIn(['sudo', 'dkms', 'install', '-m', 'xone', '-v', '0.5.8', '-k', KERNEL], result.calls)

	def test_failed_build_places_no_blacklist(self):
		result = self.drivers(FAKE_DKMS_FAIL='build xone')
		self.assertEqual(result.returncode, 1)
		self.assertFalse(any(c[-1] == '/etc/modprobe.d/xone-blacklist.conf' for c in result.calls if c[:2] == ['sudo', 'install']))
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'install'] and 'xone' in c for c in result.calls))
		self.assertEqual(self.firmware_installs(result), [])

	def test_missing_firmware_fetches_only_the_firmware(self):
		self.put_state()
		self.put_configs()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed')
		self.assertFalse(any(c[0] == 'git' and XONE_URL in c for c in result.calls))
		self.assertFalse(any(c[:2] == ['sudo', 'dkms'] and 'xone' in c for c in result.calls))
		self.assertTrue(any(c[0] == 'curl' for c in result.calls))

	def test_owned_xone_with_failing_firmware_stays_owned(self):
		self.put_state(firmware=False)
		self.put_configs()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 1)
		self.assertIn("not installed: xone's dongle firmware", result.stdout)
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # Owned, 0.5.8, firmware false: as recorded

	def test_new_xone_with_failing_firmware_is_owned_without_firmware(self):
		result = self.drivers()
		self.assertEqual(result.returncode, 1)
		self.assertEqual(self.saved_state(result)['xone'], {'owned': True, 'version': '0.5.8', 'firmware': False})

	def test_present_firmware_is_kept(self):
		self.put('/lib/firmware/xone_dongle_02e6.bin', 'firmware')
		result = self.drivers()
		urls   = [c[-1] for c in result.calls if c[0] == 'curl']
		self.assertEqual(len(urls), 3)
		self.assertFalse(any('2ea9591b' in url for url in urls))

	def test_firmware_is_downloaded_over_https_only(self):
		for call in (c for c in self.drivers().calls if c[0] == 'curl'):
			self.assertEqual(call[1:4], ['-fsSL', '--proto', '=https'])
			self.assertTrue(call[-1].startswith('https://'))

	def test_firmware_checksum_mismatch_fails_closed(self):
		result = self.drivers(FAKE_CURL_FILE=str(self.write('not the archive')))
		self.assertIn('checksum does not match, not installing the dongle firmware', result.stdout)
		self.assertEqual(result.returncode, 1)
		self.assertEqual(self.firmware_installs(result), [])
		self.assertFalse(self.saved_state(result)['xone']['firmware'])

	def test_firmware_checksum_is_of_the_extracted_file(self):
		cab    = self.write('the cabinet')
		script = self.with_hashes(hashlib.sha256(b'the cabinet').hexdigest())
		result = self.drivers(script=script, FAKE_CURL_FILE=str(cab), FAKE_BIN_FILE=str(self.write('tampered firmware')))
		self.assertIn('checksum does not match', result.stdout)
		self.assertEqual(result.returncode, 1)
		self.assertEqual(self.firmware_installs(result), [])

	def test_firmware_checksum_match_installs_all_four(self):
		script = self.with_hashes(hashlib.sha256(b'firmware').hexdigest())
		result = self.drivers(script=script, FAKE_BIN_FILE=str(self.write('firmware')))
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(sorted(c[-1] for c in self.firmware_installs(result)), sorted(f'/lib/firmware/xone_dongle_{d}.bin' for d in DONGLES))
		for dongle in DONGLES:
			dest = f'/lib/firmware/xone_dongle_{dongle}.bin'
			copy = result.calls.index(['sudo', 'install', '-o', 'root', '-g', 'root', '-m', '644', '/dev/stdin', dest + '.new']) # Read from the user's shell, root never opens the user's path
			check = result.calls.index(['sudo', 'sha256sum', '-c', '--status', '-'], copy)
			self.assertLess(check, result.calls.index(['sudo', 'mv', '-f', dest + '.new', dest]))
			self.assertEqual(result.saved(dest), 'firmware')
			self.assertFalse((result.out / (dest + '.new').replace('/', '_')).exists())

	def test_firmware_hash_is_checked_on_the_root_copy(self):
		script = self.with_hashes(hashlib.sha256(b'firmware').hexdigest())
		result = self.drivers(script=script, FAKE_BIN_FILE=str(self.write('firmware')), FAKE_FIRMWARE_SWAP='swapped after the check')
		self.assertEqual(result.returncode, 1)
		self.assertIn('checksum does not match, not installing the dongle firmware', result.stdout)
		self.assertEqual(self.firmware_installs(result), [])
		for dongle in DONGLES:
			dest = f'/lib/firmware/xone_dongle_{dongle}.bin'
			self.assertIn(['sudo', 'rm', '-f', dest + '.new'], result.calls)
			self.assertFalse((result.out / (dest + '.new').replace('/', '_')).exists()) # The copy that failed is gone
			self.assertFalse((result.out / dest.replace('/', '_')).exists())
		self.assertFalse(self.saved_state(result)['xone']['firmware'])

	def test_flavour_headers_follow_the_kernel(self):
		self.assertIn(['sudo', 'apt-get', 'install', '-y', 'linux-headers-amd64'], self.drivers(FAKE_KERNEL='6.12.38+deb13-amd64').calls)
		self.assertIn(['sudo', 'apt-get', 'install', '-y', 'linux-headers-generic'], self.drivers(FAKE_KERNEL='7.0.0-48-generic').calls)

	def test_missing_headers_skip_with_a_message(self):
		result = self.drivers(FAKE_APT_FAIL=f'linux-headers-{KERNEL}')
		self.assertEqual(result.returncode, 1)
		self.assertIn('kernel headers', result.stdout)
		self.assertFalse([c for c in result.calls if c[0] == 'git' or c[:2] == ['sudo', 'dkms']])

	def test_flavour_headers_failure_only_warns(self):
		self.put_firmware()
		result = self.drivers(FAKE_APT_FAIL='linux-headers-generic')
		self.assertIn('linux-headers-generic', result.stdout)
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] for c in result.calls))
		self.assertEqual(result.returncode, 0)

	def test_prerequisite_failure_skips(self):
		result = self.drivers(FAKE_APT_FAIL='dkms')
		self.assertEqual(result.returncode, 1)
		self.assertIn('prerequisites', result.stdout)
		self.assertIn(['sudo', 'apt-get', 'install', '-y', 'dkms', 'gcc', 'make', 'git', 'curl', 'libarchive-tools', 'bluez'], result.calls)
		self.assertFalse([c for c in result.calls if c[0] == 'git' or c[:2] == ['sudo', 'dkms']])

	def test_other_distributions_get_instructions(self):
		result = self.drivers('--distro', 'fedora')
		for text in (XONE_URL, XONE_COMMIT, XPADNEO_URL, XPADNEO_COMMIT, 'build them with DKMS yourself'):
			self.assertIn(text, result.stdout)
		self.assertEqual(result.returncode, 0)
		self.assertEqual(result.calls, [])

	def test_ubuntu_like_distributions_are_set_up(self):
		result = self.drivers('--distro', 'linuxmint ubuntu debian')
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] for c in result.calls))

	def test_low_disk_skips(self):
		result = self.drivers('--free-mb', '100')
		self.assertEqual(result.returncode, 1)
		self.assertIn('free space', result.stdout)
		self.assertEqual(result.calls, [])

	def test_refuses_to_run_as_root(self):
		self.shell_fake('id', 'echo 0')
		result = self.drivers()
		self.assertEqual(result.returncode, 1)
		self.assertIn('not as root', result.stdout + result.stderr)
		self.assertEqual([c for c in result.calls if c[0] != 'id'], [])

	def test_bad_arguments_are_usage_errors(self):
		for args in ((), ('uninstall',), ('remove', '--dry-run'), ('remove', '--virt', 'kvm'), ('remove', '--secure-boot', 'yes'), ('install', '--secure-boot', 'maybe'), ('install', '--free-mb', 'lots'), ('install', '--virt'), ('key', '--secure-boot', 'maybe'), ('key', '--virt'), ('key', '--dry-run'), ('key', '--distro', 'debian'), ('key', '--free-mb', '5000')):
			result = self.run_script(SCRIPT, *args, env={'ACIDTV_ROOT': str(self.root)})
			self.assertEqual(result.returncode, 2, args)
			self.assertEqual(result.calls, [])

	def test_temp_clone_is_removed(self):
		self.drivers()
		self.drivers(FAKE_HEAD_XONE='0' * 40)
		self.assertEqual(list((self.tmp / 't').iterdir()), [])

	def test_state_file_is_written_root_owned(self):
		self.put_firmware()
		result = self.drivers()
		self.assertEqual(self.saved_state(result), {
			'xone'           : {'owned': True, 'version': '0.5.8', 'firmware': True},
			'xpadneo'        : {'owned': True, 'version': 'v0.10.5'},
			'cert'           : '',
			'enrolled_by_us' : False,
		})
		writes = [c for c in result.calls if c[:2] == ['sudo', 'install'] and c[-1] == STATE]
		self.assertTrue(writes)
		for call in writes:
			self.assertEqual(call[2:], ['-D', '-o', 'root', '-g', 'root', '-m', '644', '/dev/stdin', STATE]) # Read from the user's shell, root never opens the user's temp path

	def test_ownership_is_claimed_before_the_first_change(self):
		self.put_firmware()
		calls = self.drivers().calls
		claim = next(i for i, c in enumerate(calls) if c[:2] == ['sudo', 'install'] and c[-1] == STATE)
		self.assertLess(claim, calls.index(['sudo', 'rm', '-rf', XONE_DIR]))

	def test_failed_first_build_is_owned_without_a_version(self):
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_FAIL='build xone')
		self.assertEqual(self.saved_state(result)['xone'], {'owned': True, 'version': '', 'firmware': False}) # Owned, so --remove-drivers clears what it left. The firmware step never ran

	def test_owned_driver_whose_rebuild_fails_stays_owned(self):
		self.put_state(cert='/var/lib/dkms/mok.pub', enrolled_by_us=True)
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS='xone/0.5.8, 6.1.0-18-amd64, x86_64: installed\nhid-xpadneo/v0.10.5, 6.1.0-18-amd64, x86_64: installed', FAKE_DKMS_FAIL='build hid-xpadneo')
		self.assertEqual(result.returncode, 1)
		self.assertIn('not installed: xpadneo', result.stdout)
		self.assertTrue(any(c[:3] == ['sudo', 'dkms', 'install'] and 'xone' in c for c in result.calls))
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # The record is unchanged: both owned, at their versions, the key fields kept

	def test_owned_driver_stays_owned_when_the_download_fails(self):
		self.put_state()
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS='xone/0.5.8, 6.1.0-18-amd64, x86_64: installed', FAKE_FETCH_FAIL=XONE_URL)
		self.assertEqual(result.returncode, 1)
		self.assertIn('not installed: xone', result.stdout)
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # The record is unchanged: owned, 0.5.8

	def test_upgrade_of_an_owned_driver_is_recorded(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: installed')
		self.assertIn(['sudo', 'dkms', 'install', '-m', 'xone', '-v', '0.5.8', '-k', KERNEL], result.calls)
		self.assertEqual(self.saved_state(result)['xone'], {'owned': True, 'version': '0.5.8', 'firmware': True})

	def test_upgrade_removes_the_old_owned_version_and_the_next_run_is_up_to_date(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		self.put_configs()
		first = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(first.returncode, 0, first.stdout)
		install = first.calls.index(['sudo', 'dkms', 'install', '-m', 'xone', '-v', '0.5.8', '-k', KERNEL])
		remove  = first.calls.index(['sudo', 'dkms', 'remove', '-m', 'xone', '-v', '0.5.7', '--all'])
		self.assertLess(install, remove)
		self.assertIn(['sudo', 'rm', '-rf', '/usr/src/xone-0.5.7'], first.calls)
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] and 'hid-xpadneo' in c for c in first.calls))

		self.put(STATE, first.saved(STATE))
		second = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(second.returncode, 0, second.stdout)
		self.assertIn('xone 0.5.8 is already installed', second.stdout)
		self.assertNotIn('not by ACID TV', second.stdout)
		self.assertFalse([c for c in second.calls if c[0] == 'git' or c[:2] == ['sudo', 'dkms']])

	def test_failed_upgrade_keeps_the_old_version(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: installed', FAKE_DKMS_FAIL='build xone')
		self.assertEqual(result.returncode, 1)
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] or c[-1] == '/usr/src/xone-0.5.7' for c in result.calls))
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # The record stays owned at 0.5.7

	def test_failed_removal_of_the_old_version_is_retried_on_the_next_run(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		self.put_configs()
		first = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed', FAKE_DKMS_FAIL='remove xone')
		self.assertEqual(first.returncode, 1)
		self.assertIn('not installed: removing xone 0.5.7', first.stdout)
		self.assertIn(['sudo', 'dkms', 'install', '-m', 'xone', '-v', '0.5.8', '-k', KERNEL], first.calls)
		self.assertFalse(any(c[-1] == STATE for c in first.calls)) # Still recorded at 0.5.7, the version left to remove

		second = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: built\nxone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(second.returncode, 0, second.stdout)
		self.assertNotIn('not by ACID TV', second.stdout)
		self.assertFalse([c for c in second.calls if c[0] == 'git'])
		self.assertIn(['sudo', 'dkms', 'remove', '-m', 'xone', '-v', '0.5.7', '--all'], second.calls)
		self.assertIn(['sudo', 'rm', '-rf', '/usr/src/xone-0.5.7'], second.calls)
		self.assertEqual(self.saved_state(second)['xone'], {'owned': True, 'version': '0.5.8', 'firmware': True})

	def test_old_version_already_gone_is_not_removed_again(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		self.put_configs()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] for c in result.calls))
		self.assertEqual(self.saved_state(result)['xone'], {'owned': True, 'version': '0.5.8', 'firmware': True})

	def test_only_the_recorded_version_is_removed(self):
		self.put_state(xone='0.5.7')
		self.put_firmware()
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.6, 6.1.0-18-amd64, x86_64: installed\nxone/0.5.7, {KERNEL}, x86_64: installed')
		self.assertIn('xone 0.5.6 is installed, not by ACID TV', result.stdout)
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] for c in result.calls))

	def test_unowned_driver_in_dkms_2_format_is_left_alone(self):
		for status in ('xone, 0.5.8: added', f'xone, 0.5.8, {KERNEL}, x86_64: installed'):
			result = self.drivers(FAKE_DKMS_STATUS=status)
			self.assertIn('xone is already installed, not by ACID TV, leaving it alone', result.stdout, status)
			self.assertFalse(any('xone' in ' '.join(c) for c in result.calls if c[0] in ('git', 'sudo', 'curl') and c[-1] != STATE), status)

	def test_nothing_built_writes_no_state(self):
		result = self.drivers(FAKE_FETCH_FAIL=XONE_URL, FAKE_HEAD_XPADNEO='0' * 40)
		self.assertEqual(result.returncode, 1)
		self.assertFalse(any(c[-1] == STATE for c in result.calls))

	def test_secure_boot_off_skips_the_key(self):
		self.put(DKMS_KEY)
		self.assertFalse(any('mokutil' in c for c in self.drivers().calls))
		for secure_boot in ('no', 'unknown'):
			result = self.key(secure_boot=secure_boot, tty=True, FAKE_KEY_STATE='is not enrolled')
			self.assertEqual((result.returncode, result.stdout, result.calls), (0, '', []), secure_boot)

	def test_secure_boot_adds_mokutil_and_openssl_to_the_prerequisites(self):
		self.assertIn(['sudo', 'apt-get', 'install', '-y', 'dkms', 'gcc', 'make', 'git', 'curl', 'libarchive-tools', 'bluez', 'mokutil', 'openssl'], self.drivers('--secure-boot', 'yes').calls)

	def test_mokutil_and_openssl_are_installed_when_missing(self):
		result = self.key(secure_boot='yes', without=('mokutil',))
		self.assertIn(['sudo', 'apt-get', 'install', '-y', 'mokutil', 'openssl'], result.calls)
		self.assertEqual(self.key(secure_boot='yes').calls.count(['sudo', 'apt-get', 'install', '-y', 'mokutil', 'openssl']), 0)

	def test_key_is_imported_with_no_password_argument(self):
		self.put('var/lib/dkms/mok.pub')
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn(['sudo', 'mokutil', '--test-key', DKMS_KEY], result.calls) # As root: MokListRT can be root-only
		self.assertEqual([c for c in result.calls if '--import' in c], [['sudo', 'mokutil', '--import', '/var/lib/dkms/mok.pub']])
		self.assertIn('plug in a keyboard for the next restart', result.stdout.lower())
		for note in KEY_NOTES:
			self.assertIn(note, result.stdout)
		self.assertLess(result.stdout.index(KEY_NOTES[0]), result.stdout.index('@@SUDO@@')) # The notes come before mokutil asks
		self.assertTrue(json.loads(result.saved('/usr/local/lib/acidtv/xbox-drivers.json'))['enrolled_by_us'])

	def test_no_terminal_never_prompts_and_says_how(self):
		self.put('var/lib/dkms/mok.pub')
		result = self.key(secure_boot='yes', tty=False, FAKE_KEY_STATE='is not enrolled')
		self.assertFalse(any('--import' in c for c in result.calls))
		self.assertIn('again at a keyboard', result.stdout); self.assertEqual(result.returncode, 0)
		self.assertIn('Run ./install.sh --xbox-drivers again at a keyboard to enroll the Secure Boot key', result.stdout)
		self.assertNotIn(KEY_NOTES[0], result.stdout)
		self.assertFalse(self.saved_state(result)['enrolled_by_us'])
		self.assertIn(['sudo', '-n', 'mokutil', '--test-key', DKMS_KEY], result.calls) # Never asks for a sudo password it cannot read

	def test_no_terminal_without_sudo_credentials_says_how(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=False, FAKE_KEY_STATE='is not enrolled', FAKE_SUDO_FAIL='1')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('Run ./install.sh --xbox-drivers again at a keyboard to enroll the Secure Boot key', result.stdout)
		self.assertNotIn('could not check', result.stdout)
		self.assertEqual(self.sudo(result), [['-n', 'mokutil', '--test-key', DKMS_KEY]])

	def test_terminal_with_failing_sudo_cannot_check(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled', FAKE_SUDO_FAIL='1')
		self.assertEqual(result.returncode, 1)
		self.assertIn('mokutil could not check the Secure Boot key', result.stdout)
		self.assertEqual(self.sudo(result), [['mokutil', '--test-key', DKMS_KEY]]) # Plain sudo, which can ask on the terminal

	def test_vm_note(self):
		self.put('var/lib/dkms/mok.pub')
		self.assertIn("VM's console", self.key(secure_boot='yes', tty=True, virt='kvm', FAKE_KEY_STATE='is not enrolled').stdout)
		self.assertNotIn("VM's console", self.key(secure_boot='yes', tty=True, virt='none', FAKE_KEY_STATE='is not enrolled').stdout)

	def test_script_never_weakens_secure_boot_or_handles_the_password(self):
		text = (REPO / 'system/xbox-drivers.sh').read_text()
		for bad in ('--disable-validation', '--root-pw', '--hash-file', '--password', '--generate-hash', '--simple-hash', 'Secure Boot off', 'disable Secure Boot'):
			self.assertNotIn(bad, text)

	def test_shim_key_is_preferred(self):
		self.put(SHIM_KEY)
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertIn(['sudo', 'mokutil', '--test-key', SHIM_KEY], result.calls)
		self.assertEqual(self.imports(result), [['sudo', 'mokutil', '--import', SHIM_KEY]])
		self.assertEqual(self.saved_state(result)['cert'], SHIM_KEY)

	def test_enrolled_key_needs_nothing(self):
		self.put(DKMS_KEY)
		self.put_state(cert=DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is already enrolled')
		self.assertEqual((result.returncode, result.stdout), (0, ''))
		self.assertEqual(self.imports(result), [])
		self.assertEqual(self.sudo(result), [['mokutil', '--test-key', DKMS_KEY]]) # Only the check: the record already names the key

	def test_pending_request_repeats_the_restart_steps(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is already in the enrollment request')
		self.assertEqual(result.returncode, 0)
		self.assertEqual(self.imports(result), [])
		self.assertIn('Enroll MOK', result.stdout)
		self.assertIn(KEY_NOTES[1], result.stdout)

	def test_rerun_offers_the_key_again(self):
		self.put(DKMS_KEY)
		self.put_state(cert=DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(self.imports(result), [['sudo', 'mokutil', '--import', DKMS_KEY]])

	def test_install_ends_by_offering_the_key(self):
		self.put(DKMS_KEY)
		self.put_state(cert=DKMS_KEY)
		self.put_firmware()
		self.put_configs()
		result = self.drivers('--secure-boot', 'yes', tty=True, FAKE_KEY_STATE='is not enrolled', FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(self.imports(result), [['sudo', 'mokutil', '--import', DKMS_KEY]])
		self.assertEqual(self.saved_state(result), state('0.5.8', 'v0.10.5', cert=DKMS_KEY, enrolled_by_us=True))

	def test_install_after_a_build_records_the_drivers_and_the_key(self):
		self.put(DKMS_KEY)
		self.put_firmware()
		result = self.drivers('--secure-boot', 'yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(result.returncode, 0, result.stdout)
		last_dkms = max(i for i, c in enumerate(result.calls) if c[:2] == ['sudo', 'dkms'])
		self.assertGreater(result.calls.index(['sudo', 'mokutil', '--import', DKMS_KEY]), last_dkms)
		self.assertEqual(self.saved_state(result), state('0.5.8', 'v0.10.5', cert=DKMS_KEY, enrolled_by_us=True))

	def test_no_key_found_says_so(self):
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(result.returncode, 1)
		self.assertIn('Secure Boot is on but no signing key was found, so the drivers will not load', result.stdout)
		self.assertIn('no signing key', result.stdout)
		self.assertFalse([c for c in result.calls if c[0] in ('sudo', 'openssl')]) # Never makes a key
		self.put_firmware()
		result = self.drivers('--secure-boot', 'yes', tty=True)
		self.assertEqual(result.returncode, 1)
		self.assertIn('not installed: the Secure Boot key', result.stdout)

	def test_key_changes_only_the_key_fields(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(self.saved_state(result), state(None, None, cert=DKMS_KEY, enrolled_by_us=True)) # No state file: neither driver is claimed
		self.put_state(xone='0.5.7', xpadneo=None, firmware=False)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(self.saved_state(result), state('0.5.7', None, False, cert=DKMS_KEY, enrolled_by_us=True))
		self.assertFalse([c for c in result.calls if c[0] in ('git', 'dkms') or c[:2] == ['sudo', 'dkms']])

	def test_failed_import_is_not_recorded(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled', FAKE_IMPORT_FAIL='1')
		self.assertEqual(result.returncode, 1)
		self.assertIn('not enrolled', result.stdout)
		self.assertFalse(any(c[-1] == STATE for c in result.calls))

	def test_import_of_a_key_already_enrolled_is_not_ours(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled', FAKE_KEY_AFTER='is already enrolled')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(self.imports(result), [['sudo', 'mokutil', '--import', DKMS_KEY]])
		self.assertEqual(self.sudo(result).count(['mokutil', '--test-key', DKMS_KEY]), 2) # Checked again after the import
		self.assertFalse(self.saved_state(result)['enrolled_by_us'])
		self.assertNotIn('Restart to enroll', result.stdout)
		self.assertIn('already enrolled, nothing to do at the next restart', result.stdout)

	def test_import_that_leaves_no_request_fails(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='is not enrolled', FAKE_KEY_AFTER='is not enrolled')
		self.assertEqual(result.returncode, 1)
		self.assertNotIn('Restart to enroll', result.stdout)
		self.assertFalse(any(c[-1] == STATE for c in result.calls))

	def test_enrolled_by_us_follows_the_key(self):
		self.put(DKMS_KEY)
		self.put_state(cert=DKMS_KEY, enrolled_by_us=True)
		result = self.key(secure_boot='yes', FAKE_KEY_STATE='is already enrolled')
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # Still the key ACID TV enrolled
		self.put_state(cert=SHIM_KEY, enrolled_by_us=True)
		result = self.key(secure_boot='yes', FAKE_KEY_STATE='is already enrolled')
		self.assertEqual(self.saved_state(result), state('0.5.8', 'v0.10.5', cert=DKMS_KEY, enrolled_by_us=False)) # Another key, which ACID TV did not enroll

	def test_unexpected_mokutil_answer_fails_without_importing(self):
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', tty=True, FAKE_KEY_STATE='failed to read the key')
		self.assertEqual(result.returncode, 1)
		self.assertIn('mokutil could not check the Secure Boot key', result.stdout)
		self.assertEqual(self.imports(result), [])

	def test_remove_takes_out_both_owned_drivers(self):
		self.put_state()
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		calls  = result.calls
		self.assertEqual(result.returncode, 0, result.stdout)
		for module, version in (('xone', '0.5.8'), ('hid-xpadneo', 'v0.10.5')):
			remove = calls.index(['sudo', 'dkms', 'remove', '-m', module, '-v', version, '--all'])
			self.assertLess(remove, calls.index(['sudo', 'rm', '-rf', f'/usr/src/{module}-{version}']))
		for path in PLACED_ETC:
			self.assertIn(['sudo', 'rm', '-f', path], calls)
		self.assertLess(max(calls.index(['sudo', 'rm', '-f', path]) for path in PLACED_ETC), calls.index(['sudo', 'udevadm', 'control', '--reload']))
		self.assertIn(['sudo', 'rm', '-f', STATE], calls)
		self.assertTrue(all(c[0] in SUDO_ALLOWED for c in self.sudo(result)), self.sudo(result))
		self.assertIn('removed xone 0.5.8', result.stdout)
		self.assertIn('removed xpadneo v0.10.5', result.stdout)
		self.assertIn("Restart to use the kernel's own xpad driver again.", result.stdout)

	def test_dkms_is_found_in_sbin_off_the_users_path(self):
		# Debian leaves /usr/sbin, where dkms lives, off a user's PATH: unfound, DKMS looked empty and remove left it broken
		sbin = self.root / 'usr/sbin'
		sbin.mkdir(parents=True)
		(self.bin / 'dkms').rename(sbin / 'dkms')
		self.put_state()
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		calls  = result.calls
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn(['dkms', 'status', '-m', 'xone'], calls)
		for module, version in (('xone', '0.5.8'), ('hid-xpadneo', 'v0.10.5')):
			remove = calls.index(['sudo', 'dkms', 'remove', '-m', module, '-v', version, '--all'])
			self.assertLess(remove, calls.index(['sudo', 'rm', '-rf', f'/usr/src/{module}-{version}']))

	def test_remove_deletes_the_blacklist_so_xpad_works_again(self):
		self.put_state(xpadneo=None)
		calls = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed').calls
		self.assertIn(['sudo', 'rm', '-f', '/etc/modprobe.d/xone-blacklist.conf'], calls)
		for name in DONGLES:
			self.assertTrue(any(c[:3] == ['sudo', 'rm', '-f'] and f'/lib/firmware/xone_dongle_{name}.bin' in c for c in calls), name)
		self.assertFalse(any('xpadneo' in ' '.join(c) for c in calls if c[0] == 'sudo')) # Only xone's files: xpadneo is not ACID TV's

	def test_unowned_driver_at_the_same_version_is_left_alone(self):
		self.put_state(xone=None)
		self.put_firmware()
		self.put_configs()
		self.put(f'{XONE_DIR}/dkms.conf', 'PACKAGE_VERSION="0.5.8"\n')
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('xone was not installed by ACID TV, left alone', result.stdout)
		self.assertEqual(self.removals(result, 'xone'), []) # Not its DKMS versions, its /usr/src copy, its blacklist or its firmware
		self.assertIn(['sudo', 'dkms', 'remove', '-m', 'hid-xpadneo', '-v', 'v0.10.5', '--all'], result.calls)

	def test_drivers_installed_some_other_way_are_left_alone_without_a_state_file(self):
		self.put('/usr/src/hid-xpadneo-v0.11/dkms.conf')
		self.put('/etc/modprobe.d/99-xpadneo-bluetooth.conf', 'options bluetooth disable_ertm=Y\n')
		result = self.remove(FAKE_DKMS_STATUS=f'xone, 0.5.8, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(result.stdout.count('was not installed by ACID TV, left alone'), 2)
		self.assertEqual([c[:2] for c in result.calls if c[0] != 'rm'], [['dkms', 'status']] * 2) # rm takes out the temp folder

	def test_remove_takes_out_the_recorded_and_the_pinned_version(self):
		self.put_state(xone='0.5.7', xpadneo=None)
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.7, {KERNEL}, x86_64: installed\nxone/0.5.8, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		for version in ('0.5.7', '0.5.8'):
			self.assertIn(['sudo', 'dkms', 'remove', '-m', 'xone', '-v', version, '--all'], result.calls)
			self.assertIn(['sudo', 'rm', '-rf', f'/usr/src/xone-{version}'], result.calls)
		self.assertIn(['sudo', 'rm', '-f', STATE], result.calls)

	def test_a_version_not_listed_is_not_removed_from_dkms(self):
		self.put_state(xone='0.5.7', xpadneo=None)
		result = self.remove(FAKE_DKMS_STATUS='xone, 0.5.7: added')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn(['sudo', 'dkms', 'remove', '-m', 'xone', '-v', '0.5.7', '--all'], result.calls) # dkms 2 format
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] and '0.5.8' in c for c in result.calls))
		self.assertNotIn(['sudo', 'rm', '-rf', XONE_DIR], result.calls)

	def test_claimed_but_unbuilt_driver_has_only_the_pinned_version(self):
		self.put_state(xone='', xpadneo=None, firmware=False) # Claimed before the root copy, interrupted before DKMS
		self.put(f'{XONE_DIR}/dkms.conf')
		result = self.remove()
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertFalse(any(c[:3] == ['sudo', 'dkms', 'remove'] for c in result.calls))
		self.assertEqual([c for c in self.sudo(result) if c[:2] == ['rm', '-rf']], [['rm', '-rf', XONE_DIR]])
		self.assertIn(['sudo', 'rm', '-f', STATE], result.calls)

	def test_another_version_beside_an_owned_driver_keeps_the_files_it_shares(self):
		self.put_state(xone='0.5.8', xpadneo=None)
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nxone/0.6.0, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('xone 0.6.0 was not installed by ACID TV, left alone', result.stdout)
		self.assertEqual(self.removals(result, 'xone'), [['dkms', 'remove', '-m', 'xone', '-v', '0.5.8', '--all'], ['rm', '-rf', XONE_DIR]]) # Its blacklist and firmware stay for 0.6.0
		self.assertIn(['sudo', 'rm', '-f', STATE], result.calls)

	def test_remove_with_nothing_installed_says_so(self):
		result = self.remove()
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('No Xbox drivers installed by ACID TV, nothing to remove', result.stdout)
		self.assertEqual([c for c in result.calls if c[0] != 'rm'], [['dkms', 'status', '-m', 'xone'], ['dkms', 'status', '-m', 'hid-xpadneo']]) # rm takes out the temp folder
		self.assertNotIn('Restart', result.stdout)

	def test_remove_deletes_the_state_file(self):
		self.put_state(cert=DKMS_KEY)
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual([c for c in result.calls if c[0] == 'sudo'][-1], ['sudo', 'rm', '-f', STATE]) # Last, once everything else came off
		self.assertFalse(any(c[:2] == ['sudo', 'install'] for c in result.calls))

	def test_partial_failure_lists_what_did_not_come_off(self):
		self.put_state(cert=DKMS_KEY, enrolled_by_us=True)
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed', FAKE_DKMS_FAIL='remove hid-xpadneo')
		self.assertEqual(result.returncode, 1)
		self.assertIn("not removed: xpadneo v0.10.5, xpadneo's files", result.stdout)
		self.assertIn(['sudo', 'rm', '-f', '/etc/modprobe.d/xone-blacklist.conf'], result.calls)
		self.assertNotIn(['sudo', 'rm', '-rf', XPADNEO_DIR], result.calls) # DKMS still uses it
		self.assertEqual([c for c in self.removals(result, 'xpadneo') if c[0] == 'rm'], [])
		self.assertEqual(self.saved_state(result), state(None, 'v0.10.5', cert=DKMS_KEY, enrolled_by_us=True)) # Still ours, the next run tries again
		self.assertNotIn(['sudo', 'rm', '-f', STATE], result.calls)

	def test_stray_ertm_override_goes_only_with_an_owned_xpadneo(self):
		override = '/etc/modprobe.d/99-xpadneo-bluetooth.conf'
		self.put(override, 'options bluetooth disable_ertm=Y\n')
		self.put_state(xone=None)
		self.assertIn(['sudo', 'rm', '-f', override], self.remove().calls)
		self.put_state(xpadneo=None)
		self.assertFalse(any(override in c for c in self.remove().calls))
		(self.root / override.lstrip('/')).unlink()
		(self.root / override.lstrip('/')).symlink_to('/dev/null')
		self.put_state(xone=None)
		self.assertFalse(any(override in c for c in self.remove().calls))

	def test_key_delete_is_offered_only_for_our_key_and_defaults_to_no(self):
		self.put_state(enrolled_by_us=True, cert=DKMS_KEY)
		result = self.remove(tty=True, input='\n')
		self.assertFalse(any('--delete' in c for c in result.calls))
		self.assertIn('Also remove the Secure Boot key the drivers used? Other drivers signed with it stop loading. [y/N]', result.stdout)
		self.assertIn('needs a keyboard at the next restart', result.stdout)
		self.assertEqual(self.saved_state(result), state(None, None, cert=DKMS_KEY, enrolled_by_us=True)) # The key is still ACID TV's, so the next run offers it again
		result = self.remove(tty=True, input='y\n')
		self.assertIn(['sudo', 'mokutil', '--delete', DKMS_KEY], result.calls)
		self.assertIn('Pick Delete MOK, then Continue, then type the password.', result.stdout)
		self.assertLess(result.stdout.index('Delete MOK'), result.stdout.index('@@SUDO@@', result.stdout.index('[y/N]'))) # The steps come before mokutil asks
		self.assertEqual(self.saved_state(result), state(None, None, cert=DKMS_KEY, enrolled_by_us=True)) # Kept until mokutil says it is gone
		self.assertNotIn(['sudo', 'rm', '-f', STATE], result.calls)
		self.put_state(enrolled_by_us=False, cert=DKMS_KEY)
		result = self.remove(tty=True, input='y\n')
		self.assertNotIn('Secure Boot key', result.stdout)
		self.assertFalse(any('mokutil' in c for c in result.calls))
		self.assertIn(['sudo', 'rm', '-f', STATE], result.calls) # A key ACID TV did not enroll is not a reason to keep the file

	def test_key_only_state_file(self):
		self.put(STATE, json.dumps({'cert': SHIM_KEY, 'enrolled_by_us': True}))
		result = self.remove()
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn('No Xbox drivers installed by ACID TV, nothing to remove', result.stdout)
		self.assertIn('Run ./install.sh --remove-drivers again at a keyboard to also remove the Secure Boot key', result.stdout)
		self.assertEqual(self.sudo(result), [['-n', 'mokutil', '--test-key', SHIM_KEY]]) # No terminal: only the check, no prompt, and the file stays as it is
		result = self.remove(tty=True, input='y\n') # Still enrolled, also after an earlier delete that MOK Manager did not finish: offered again
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(self.sudo(result), [['mokutil', '--test-key', SHIM_KEY], ['mokutil', '--delete', SHIM_KEY]]) # The file stays until the key is gone

	def test_deleted_key_is_forgotten_once_gone(self):
		self.put(STATE, json.dumps({'cert': SHIM_KEY, 'enrolled_by_us': True}))
		result = self.remove(tty=True, input='y\n', FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(self.sudo(result), [['mokutil', '--test-key', SHIM_KEY], ['rm', '-f', STATE]]) # Nothing left to remember, and nothing to offer
		self.assertNotIn('Secure Boot key', result.stdout)
		result = self.remove(FAKE_KEY_STATE='is already in the enrollment request')
		self.assertEqual(self.sudo(result), [['-n', 'mokutil', '--test-key', SHIM_KEY]]) # Waiting to be enrolled is not gone

	def test_install_and_key_forget_a_key_that_is_gone(self):
		self.put_state(cert=SHIM_KEY, enrolled_by_us=True)
		self.put_firmware()
		self.put_configs()
		result = self.drivers(FAKE_KEY_STATE='is not enrolled', FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertIn(['sudo', '-n', 'mokutil', '--test-key', SHIM_KEY], result.calls)
		self.assertEqual(self.saved_state(result), state('0.5.8', 'v0.10.5'))
		self.put(DKMS_KEY)
		result = self.key(secure_boot='yes', FAKE_KEY_STATE='is not enrolled')
		self.assertEqual(result.returncode, 0, result.stdout)
		self.assertEqual(self.saved_state(result), state('0.5.8', 'v0.10.5', cert=DKMS_KEY)) # The key it found now, not ACID TV's
		result = self.drivers(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed\nhid-xpadneo/v0.10.5, {KERNEL}, x86_64: installed')
		self.assertFalse(any(c[-1] == STATE for c in result.calls)) # Still enrolled: still ACID TV's

	def test_unreadable_state_file_stops_every_subcommand(self):
		for text in ('{"xone": {"owned": tr', '[]', ''):
			self.put(STATE, text)
			for name, result in (('install', self.drivers()), ('key', self.key(secure_boot='yes', tty=True)), ('remove', self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed'))):
				self.assertEqual(result.returncode, 1, (name, text))
				self.assertIn(f'cannot read the Xbox driver state file {STATE}, nothing was changed', result.stdout, (name, text))
				self.assertEqual([c for c in result.calls if c[0] != 'rm'], [], (name, text)) # rm takes out the temp folder
		self.put_state()
		self.shell_fake('python3', 'exit 127')
		result = self.remove(FAKE_DKMS_STATUS=f'xone/0.5.8, {KERNEL}, x86_64: installed')
		self.assertEqual(result.returncode, 1)
		self.assertIn('cannot read the Xbox driver state file', result.stdout)
		self.assertFalse([c for c in result.calls if c[0] in ('sudo', 'dkms')]) # The fake python3 logs its script over several lines

	def test_failed_key_delete_keeps_the_key_recorded(self):
		self.put(STATE, json.dumps({'cert': SHIM_KEY, 'enrolled_by_us': True}))
		self.shell_fake('sudo', '[ "$1 $2" = "mokutil --delete" ] && exit 1\necho @@SUDO@@')
		result = self.remove(tty=True, input='y\n')
		self.assertEqual(result.returncode, 1)
		self.assertIn('not removed: the Secure Boot key', result.stdout)
		self.assertFalse(any(c[-1] == STATE for c in result.calls))

	def test_invalid_cert_is_never_passed_to_mokutil(self):
		for cert in ('/etc/shadow', f'{DKMS_KEY} --help', '--reset', f'/var/lib/dkms/../dkms/mok.pub', ['x'], 7):
			self.put_state(xone=None, xpadneo=None, cert=cert, enrolled_by_us=True)
			result = self.remove(tty=True, input='y\n')
			self.assertEqual(result.returncode, 0, (cert, result.stdout))
			self.assertFalse(any(c[0] == 'mokutil' or 'mokutil' in c for c in result.calls), cert)
			self.assertNotIn('Secure Boot key', result.stdout, cert)
			self.assertEqual(self.sudo(result), [['rm', '-f', STATE]], cert) # Counts as no key, so nothing is left to keep


def state(xone: str | None, xpadneo: str | None, firmware: bool = True, cert: str = '', enrolled_by_us: bool = False) -> dict:
	'''
	Return a state file's content

	:param xone: version ACID TV recorded for xone, None when it does not own it
	:param xpadneo: version ACID TV recorded for xpadneo, None when it does not own it
	:param firmware: xone's dongle firmware is in place
	:param cert: Secure Boot key path
	:param enrolled_by_us: ACID TV asked for the key's enrollment
	'''

	return {
		'xone'           : {'owned': xone is not None, 'version': xone or '', 'firmware': firmware and xone is not None},
		'xpadneo'        : {'owned': xpadneo is not None, 'version': xpadneo or ''},
		'cert'           : cert,
		'enrolled_by_us' : enrolled_by_us,
	}

if __name__ == '__main__':
	unittest.main()
