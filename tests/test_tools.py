# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_tools.py - the local developer tools (tests/nested and tests/vm, run.sh and check.py each) against fake gnome-shell, dbus-run-session, gdbus, qemu, curl and ssh

import json
import re
import shlex
import socket
import time
import unittest

from pathlib import Path

from sandbox import REPO, SAFE, SandboxedTestCase


RUNNER  = 'tests/nested/run.sh'
CHECKER = 'tests/nested/check.py'
GNOME_SHELL = '''
echo $$ > "$FAKE_OUT/gnome-shell.pid"
{
	echo "ARGV $*"
	env
} > "$FAKE_OUT/gnome-shell.txt"
for arg in "$@"; do
	case "$arg" in --wayland-display=*) touch "${arg#--wayland-display=}" "${arg#--wayland-display=}.lock" ;; esac
done
touch "$XDG_RUNTIME_DIR/acidtv.sock"
exec sleep 600
''' # Writes what it was started with, makes the files a real shell would, then waits to be stopped
DBUS_RUN_SESSION = '''
[ "$1" = -- ] && shift
DBUS_SESSION_BUS_ADDRESS=unix:path=fake-bus
export DBUS_SESSION_BUS_ADDRESS
exec "$@"
'''
KILL = '''
last=
for arg in "$@"; do last=$arg; done
if [ "$last" != "$(cat "$FAKE_OUT/gnome-shell.pid" 2>/dev/null)" ] && [ "$last" != "-$(cat "$FAKE_OUT/group.pid" 2>/dev/null)" ] && [ "$last" != "$(cat "$FAKE_OUT/group.pid" 2>/dev/null)" ]; then
	echo "VIOLATION kill $*" >> "$FAKE_LOG"
	exit 1
fi
exec /bin/kill "$@"
''' # The sandbox refuses every kill, this one signals only the fake gnome-shell and the process group the runner started
SETSID = '''
echo $$ > "$FAKE_OUT/group.pid"
exec /usr/bin/setsid "$@"
''' # The real setsid, so the nested session gets a group of its own, led by this pid after exec

VM_RUNNER   = 'tests/vm/run.sh'
VM_CHECKER  = 'tests/vm/check.py'
IMAGE_NAME  = 'debian-13-generic-amd64.qcow2'
VM_CHECKS   = ['PASS install', 'PASS record', 'PASS detect-only', 'PASS rerun', 'PASS drivers-dry']
QEMU = '''
pidfile=
previous=
for arg in "$@"; do
	[ "$previous" = -pidfile ] && pidfile=$arg
	previous=$arg
done
python3 -c 'import time; time.sleep(120)' "$@" > /dev/null 2>&1 < /dev/null &
echo $! > "$pidfile"
echo $! > "$FAKE_OUT/qemu.pid"
echo $! >> "$FAKE_OUT/allowed"
''' # Stands in for qemu -daemonize: a process of its own whose command line names the VM folder, its pid in the -pidfile
CURL = '''
out=
url=
while [ $# -gt 0 ]; do
	case "$1" in
		-o)        out=$2; shift ;;
		https://*) url=$1 ;;
	esac
	shift
done
case "$url" in
	*/SHA512SUMS)
		sum=$(printf 'not a real image' | sha512sum | cut -d ' ' -f 1)
		[ -z "${FAKE_BAD_SUM:-}" ] || sum=$(printf '%0128d' 0)
		printf '%0128d  other-image.raw\\n%s  debian-13-generic-amd64.qcow2\\n' 1 "$sum" > "$out"
		;;
	*)
		printf 'not a real image' > "$out"
		;;
esac
''' # Writes an image, and a SHA512SUMS that matches it unless FAKE_BAD_SUM is set
QEMU_IMG = '''
case "$1" in
	info)
		for arg in "$@"; do file=$arg; done
		kind=${FAKE_IMG:-}
		[ -z "${FAKE_IMG_ONLY:-}" ] || [ "${file##*/}" = "$FAKE_IMG_ONLY" ] || kind=
		key=/home/someone/.ssh/id_ed25519
		case "$kind" in
			backing)   printf '{"filename": "%s", "format": "qcow2", "backing-filename": "%s", "full-backing-filename": "%s"}\\n' "$file" "$key" "$key" ;;
			data-file) printf '{"filename": "%s", "format": "qcow2", "format-specific": {"type": "qcow2", "data": {"compat": "1.1", "data-file": "%s", "data-file-raw": true}}}\\n' "$file" "$key" ;;
			raw)       printf '{"filename": "%s", "format": "raw"}\\n' "$file" ;;
			nested)    printf '{"filename": "%s", "format": "qcow2", "children": [{"name": "file", "info": {"filename": "%s", "format": "file", "backing-image": {"filename": "%s"}}}]}\\n' "$file" "$file" "$key" ;;
			*)         printf '{"filename": "%s", "format": "qcow2", "virtual-size": 3221225472, "format-specific": {"type": "qcow2", "data": {"compat": "1.1"}}, "children": [{"name": "file", "info": {"filename": "%s", "format": "file"}}]}\\n' "$file" "$file" ;;
		esac ;;
	convert)
		for arg in "$@"; do src=$dest; dest=$arg; done
		cp "$src" "$dest" ;;
esac
''' # Describes a qcow2 image that stands alone, or as FAKE_IMG says (backing, data-file, raw, nested), for the file named FAKE_IMG_ONLY when set; convert copies
SSH_KEYGEN = '''
key=
previous=
for arg in "$@"; do
	[ "$previous" = -f ] && key=$arg
	previous=$arg
done
echo 'fake private key' > "$key"
echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyForTestsOnlyFakeKeyForTestsOnlyAB acidtv-vm' > "$key.pub"
'''
VM_GIT = '''
[ "$1" = -C ] || { echo "VIOLATION git $*" >> "$FAKE_LOG"; exit 1; }
printf 'install.sh\\0system/detect.py\\0'
''' # Only the file list the harness asks for
VM_SSH = '''
script=
for arg in "$@"; do script=$arg; done
echo $$ >> "$FAKE_OUT/allowed"
printf '%s\\036' "$script" >> "$FAKE_OUT/scripts"
step=$(printf '%s\\n' "$script" | sed -n '1s/^# acidtv-vm step: //p')
if [ -n "$step" ] && [ "$step" = "${FAKE_SSH_SIGNAL:-}" ]; then
	/bin/kill -s TERM "$(awk '{ sub(/^.*\\) /, ""); print $3 }' /proc/$$/stat)"
	exec sleep 30
fi
if [ -n "$step" ] && [ "$step" = "${FAKE_SSH_FAIL:-}" ]; then
	echo "the fake $step step failed"
	exit 1
fi
case "$step" in
	copy)        cat > "$FAKE_OUT/tree.tar" ;;
	record)      cat "$FAKE_OUT/platform.json" ;;
	identifiers) printf '00:00:00:00:00:00\\n52:54:00:12:34:56\\nacidtv-fake-machine-id\\n' ;;
esac
exit 0
''' # Keeps each script it is given in scripts, answers each step by the label on its first line, fails the one named in FAKE_SSH_FAIL, or sends the harness TERM (its pid leads the process group) at FAKE_SSH_SIGNAL
VM_KILL = '''
last=
for arg in "$@"; do last=$arg; done
if ! grep -qx -- "$last" "$FAKE_OUT/allowed" 2> /dev/null; then
	echo "VIOLATION kill $*" >> "$FAKE_LOG"
	exit 1
fi
exec /bin/kill "$@"
''' # The sandbox refuses every kill, this one signals only the fake qemu and fake ssh processes
FAKE_INSTALLER = '''
printf '\\nGo ahead? [Y/n] '
read -r answer
echo "go=$answer"
printf '\\nInstall RetroArch and its cores for the retro consoles? [Y/n] '
read -r answer
echo "retroarch=$answer"
printf '\\nInstall drivers for Xbox One and One S controllers (USB, wireless dongle, Bluetooth)? [y/N] '
read -r answer
echo "drivers=$answer"
exit 3
'''


def alive(pid: int) -> bool:
	'''
	Whether a process is still there after up to 4 seconds, read from /proc, never signalled

	:param pid: process id
	'''

	time_left = 40

	while time_left and Path(f'/proc/{pid}').exists() and 'Z' not in (Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[-1].split()[:1] or ['']):
		time_left -= 1
		time.sleep(0.1)

	return bool(time_left == 0)


class NestedRunnerTests(SandboxedTestCase):
	def setUp(self):
		super().setUp()

		self.parent = self.tmp / 'parent'
		self.parent.mkdir()
		self.shell_fake('gnome-shell', GNOME_SHELL)
		self.shell_fake('dbus-run-session', DBUS_RUN_SESSION)
		self.shell_fake('kill', KILL)
		self.shell_fake('setsid', SETSID)

	def nested(self, *args: str, env: dict | None = None):
		'''Run the runner with its private folders inside the test folder'''

		return self.run_script(RUNNER, *args, env={'ACIDTV_NESTED_PARENT': str(self.parent), 'ACIDTV_NESTED_KEEP': 'FAKE_LOG FAKE_OUT', 'ACIDTV_NESTED_GRACE': '1', **(env or {})})

	def env_of(self, text: str) -> dict:
		'''The environment variables printed by the fake gnome-shell'''

		return dict(line.split('=', 1) for line in text.splitlines()[1:] if '=' in line)

	def test_nested_shell_gets_only_throwaway_state(self):
		result = self.nested('--', 'true')
		shell  = (result.out / 'gnome-shell.txt').read_text()

		for flag in ('--headless', '--virtual-monitor 1920x1080@60', '--no-x11', f'--wayland-display={self.parent}/wayland-7'):
			self.assertIn(flag, shell)

		env = self.env_of(shell)
		self.assertNotEqual(env['XDG_RUNTIME_DIR'], str(self.parent))

		for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'XDG_RUNTIME_DIR'):
			self.assertTrue(Path(env[key]).is_relative_to(self.tmp), key)

		for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME'):
			self.assertFalse(Path(env[key]).is_relative_to(self.home), key)

		self.assertNotEqual(env['XDG_RUNTIME_DIR'], str(self.runtime))
		self.assertNotIn('DISPLAY', env)
		self.assertIn(['gsettings', 'set', 'org.gnome.desktop.media-handling', 'automount', 'false'], result.calls)
		self.assertTrue(any(call[:4] == ['gsettings', 'set', 'org.gnome.shell', 'enabled-extensions'] and call[4] == "['acidtv-tests@acidtv']" for call in result.calls))

	def test_nothing_of_the_live_session_reaches_the_nested_shell(self):
		live = {'DISPLAY': ':0', 'WAYLAND_DISPLAY': 'wayland-live', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=live-bus', 'XDG_CONFIG_HOME': str(self.home / 'live-config'), 'GNOME_SHELL_SESSION_MODE': 'user'}
		env  = self.env_of((self.nested('--', 'true', env=live).out / 'gnome-shell.txt').read_text())

		self.assertNotIn('DISPLAY', env)
		self.assertNotIn('GNOME_SHELL_SESSION_MODE', env)
		self.assertNotIn('WAYLAND_DISPLAY', env, 'the shell makes its own display, only the command is told it')
		self.assertEqual(env['DBUS_SESSION_BUS_ADDRESS'], 'unix:path=fake-bus')
		self.assertNotEqual(env['XDG_CONFIG_HOME'], live['XDG_CONFIG_HOME'])

	def test_nested_runner_will_not_pass_the_sessions_own_variables(self):
		for name in ('DISPLAY', 'HOME', 'XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS'):
			result = self.nested('--', 'true', env={'ACIDTV_NESTED_KEEP': name})
			self.assertEqual(result.returncode, 1, name)
			self.assertFalse((result.out / 'gnome-shell.txt').exists(), name)

	def test_command_runs_in_the_nested_session_and_its_status_is_returned(self):
		self.shell_fake('probe', 'echo "$XDG_RUNTIME_DIR|$WAYLAND_DISPLAY|$DBUS_SESSION_BUS_ADDRESS" > "$FAKE_OUT/probe.txt"\nexit 7')
		result = self.nested('--', 'probe')
		runtime, wayland, bus = (result.out / 'probe.txt').read_text().strip().split('|')

		self.assertEqual(result.returncode, 7)
		self.assertEqual(runtime, self.env_of((result.out / 'gnome-shell.txt').read_text())['XDG_RUNTIME_DIR'])
		self.assertTrue(wayland.startswith(f'{self.parent}/wayland-7'))
		self.assertEqual(bus, 'unix:path=fake-bus')

	def test_extensions_are_copied_under_the_throwaway_data_folder_and_enabled(self):
		extension = self.tmp / 'src/some@ext'
		extension.mkdir(parents=True)
		(extension / 'metadata.json').write_text(json.dumps({'uuid': 'some@ext'}))
		(extension / 'extension.js').write_text('// x\n')
		self.shell_fake('probe', 'ls "$XDG_DATA_HOME/gnome-shell/extensions" > "$FAKE_OUT/extensions.txt"')

		result = self.nested('--extension', str(extension), '--', 'probe')

		self.assertEqual(sorted((result.out / 'extensions.txt').read_text().split()), ['acidtv-tests@acidtv', 'some@ext'])
		self.assertTrue(any(call[:4] == ['gsettings', 'set', 'org.gnome.shell', 'enabled-extensions'] and call[4] == "['acidtv-tests@acidtv', 'some@ext']" for call in result.calls))
		self.assertTrue((extension / 'extension.js').exists(), 'the source is copied, never moved')

	def test_nested_runner_cleans_up_even_when_the_check_fails(self):
		result = self.nested('--', 'false')

		self.assertEqual(result.returncode, 1)
		self.assertEqual(list(self.parent.iterdir()), [])
		self.assertEqual(list((self.tmp / 't').iterdir()), [])

	def test_nested_runner_stops_the_shell_and_keeps_the_log(self):
		log    = self.tmp / 'kept.log'
		result = self.nested('--keep-log', str(log), '--', 'true')

		self.assertEqual(result.returncode, 0)
		self.assertTrue(log.exists())
		self.assertEqual(list(self.parent.iterdir()), [])
		self.assertEqual(len([call for call in result.calls if call[0] == 'kill' and not call[-1].startswith('-')]), 1, 'the nested shell is stopped once, by its pid')

	def test_nested_runner_with_no_command_runs_the_checker(self):
		self.shell_fake('python3', 'echo "$*" > "$FAKE_OUT/python.txt"')
		result = self.nested()

		self.assertEqual(result.returncode, 0)
		self.assertEqual((result.out / 'python.txt').read_text().strip(), f'-I {REPO}/tests/nested/check.py')

	def test_nested_runner_refuses_root_and_a_missing_shell(self):
		self.shell_fake('id', 'echo 0')
		result = self.nested('--', 'true')
		self.assertEqual(result.returncode, 1)
		self.assertFalse(any(call[0] == 'gnome-shell' for call in result.calls))
		self.assertEqual(list(self.parent.iterdir()), [])

		for name in ('gnome-shell', 'dbus-run-session', 'setsid'):
			result = self.run_script(RUNNER, '--', 'true', env={'ACIDTV_NESTED_PARENT': str(self.parent)}, without=(name,))
			self.assertEqual(result.returncode, 1, name)
			self.assertFalse(any(call[0] == 'gnome-shell' for call in result.calls), name)
			self.assertEqual(list(self.parent.iterdir()), [], name)

	def interrupted(self, probe_body: str, signal_name: str):
		'''Run a command that sends the runner a signal, then reports what was started and left behind'''

		self.shell_fake('probe', f'runner=$(awk \'{{ sub(/^.*\\) /, ""); print $2 }}\' /proc/$PPID/stat)\n' + probe_body.replace('@RUNNER@', '$runner').replace('@SIGNAL@', signal_name))
		result = self.nested('--', 'probe')
		pids   = {name: int((result.out / f'{name}.pid').read_text()) for name in ('gnome-shell', 'group') if (result.out / f'{name}.pid').exists()}

		return result, pids

	def test_a_signal_stops_the_whole_nested_session_and_cleans_up(self):
		for signal_name in ('INT', 'TERM', 'HUP'):
			with self.subTest(signal_name):
				result, pids = self.interrupted('/bin/kill -@SIGNAL@ @RUNNER@\nsleep 30', signal_name)

				self.assertEqual(result.returncode, 1)
				group = [call for call in result.calls if call[0] == 'kill' and call[-1] == f"-{pids['group']}"]
				self.assertEqual([call[1:3] for call in group], [['-s', 'TERM']], 'the group gets TERM and, as it stops at once, nothing more')
				self.assertFalse(alive(pids['gnome-shell']), 'the nested shell is gone')
				self.assertEqual(list(self.parent.iterdir()), [])
				self.assertEqual(list((self.tmp / 't').iterdir()), [])

	def test_a_command_that_ignores_term_is_killed_after_the_grace(self):
		result, pids = self.interrupted('trap "" TERM\n/bin/kill -TERM @RUNNER@\nsleep 30', 'TERM')

		kills = [call for call in result.calls if call[0] == 'kill' and call[-1] == f"-{pids['group']}"]

		self.assertEqual(result.returncode, 1)
		self.assertEqual([call[1:3] for call in kills], [['-s', 'TERM'], ['-s', 'KILL']], 'TERM first, then KILL when the command ignored it')
		self.assertFalse(alive(pids['gnome-shell']))
		self.assertEqual(list(self.parent.iterdir()), [])

	def test_cleanup_removes_nothing_it_did_not_make(self):
		decoys = [self.parent / 'other', self.home / 'decoy', self.tmp / 't/acidtv-nested-state.keep']
		for folder in decoys:
			folder.mkdir()
			(folder / 'file').write_text('x')

		script = self.tmp / 'cleanup.sh'
		cases  = [('', '', ''), ('/', '/', '/'), (str(self.parent), str(self.parent), str(self.parent)), (str(self.home / 'decoy'), str(self.parent / 'other'), str(self.parent / 'other/../other')), (f'{self.parent}/acidtv-nested.x/../../home', str(self.tmp / 't'), f'{self.parent}/wayland-7/..')]
		lines  = ['ACIDTV_NESTED_FUNCTIONS=1', f'. {REPO}/tests/nested/run.sh']
		for private, throw, sock in cases:
			lines.append(f"PARENT='{self.parent}' TEMP_BASE='{self.tmp}/t' PRIVATE='{private}' THROW='{throw}' SOCKET='{sock}' child= group= keep_log=; cleanup")
		script.write_text('\n'.join(lines) + '\n')

		result = self.run_script(script)

		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertEqual([call for call in result.calls if call[0] == 'rm'], [])
		for folder in decoys:
			self.assertTrue((folder / 'file').exists(), folder)

		# What it did make is removed
		made = self.parent / 'acidtv-nested.abcdef'
		made.mkdir()
		script.write_text('\n'.join(lines[:2] + [f"PARENT='{self.parent}' TEMP_BASE='{self.tmp}/t' PRIVATE='{made}' THROW= SOCKET= child= group= keep_log=; cleanup"]) + '\n')
		self.assertEqual(self.run_script(script).returncode, 0)
		self.assertFalse(made.exists())

	def test_runner_and_checker_are_valid(self):
		self.assertEqual(self.run_script(RUNNER, syntax_only=True).returncode, 0)

	def test_helper_extension_only_switches_unsafe_mode(self):
		folder = REPO / 'tests/nested/acidtv-tests@acidtv'
		text   = (folder / 'extension.js').read_text()

		self.assertEqual(json.loads((folder / 'metadata.json').read_text())['uuid'], 'acidtv-tests@acidtv')
		self.assertIn('global.context.unsafe_mode = true', text)
		self.assertIn('global.context.unsafe_mode = false', text)


class NestedCheckerTests(SandboxedTestCase):
	def checker(self, extension: str = "({'state': <1.0>},)", eval_answer: str = "(true, 'true')", listening: bool = True):
		'''Run check.py against a fake gdbus, with a real socket where the extension would listen'''

		self.shell_fake('gdbus', f'''
case "$*" in
	*GetExtensionInfo*) echo "{extension}" ;;
	*Shell.Eval*)       echo "{eval_answer}" ;;
esac
''')
		server = socket.socket(socket.AF_UNIX)
		self.addCleanup(server.close)

		if listening:
			server.bind(str(self.runtime / 'acidtv.sock'))
			server.listen(1)

		return self.run_script(CHECKER, interpreter='python3', env={'ACIDTV_CHECK_WAIT': '1'}, timeout=30)

	def test_checker_prints_one_pass_line_per_check(self):
		result = self.checker()

		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertEqual(result.stdout.splitlines(), ['PASS socket', 'PASS extension active', 'PASS unsafe mode'])

	def test_checker_fails_when_the_extension_is_not_active(self):
		result = self.checker(extension="({'state': <3.0>},)")

		self.assertEqual(result.returncode, 1)
		self.assertIn('PASS socket', result.stdout)
		self.assertIn('FAIL extension active', result.stdout)
		self.assertIn('PASS unsafe mode', result.stdout)

	def test_checker_fails_when_eval_is_refused(self):
		result = self.checker(eval_answer="(false, '')")

		self.assertEqual(result.returncode, 1)
		self.assertIn('FAIL unsafe mode', result.stdout)


class VMHarnessTests(SandboxedTestCase):
	def setUp(self):
		super().setUp()

		self.scratch = self.tmp / 'scratch'
		self.scratch.mkdir()
		self.kvm = self.tmp / 'kvm'
		self.kvm.touch()
		(self.tmp / 'out/allowed').touch()
		self.shell_fake('qemu-system-x86_64', QEMU)
		self.shell_fake('qemu-img', QEMU_IMG)
		self.shell_fake('curl', CURL)
		self.shell_fake('ssh-keygen', SSH_KEYGEN)
		self.shell_fake('git', VM_GIT)
		self.shell_fake('ssh', VM_SSH)
		self.shell_fake('kill', VM_KILL)
		self.write_record()

	def write_record(self, **override):
		"""
		Put the record the fake VM hands out, a light KVM box booted without EFI unless override says otherwise

		:param override: record fields to replace
		"""

		record = self.record_for('vm-demo', **{'tier': 'light', 'backend': 'sway', 'efi': False, 'efi_bits': None, 'secure_boot': None, **override})
		(self.tmp / 'out/platform.json').write_text(json.dumps(record))

	def vm(self, *args: str, **env: str):
		"""
		Run the harness against the fakes, with a temp file as /dev/kvm

		:param args: its arguments
		:param env: variables for the fakes, such as FAKE_SSH_FAIL
		"""

		return self.run_script(VM_RUNNER, *args, env={'ACIDTV_KVM': str(self.kvm), **env})

	def fake_qemu_alive(self) -> bool:
		"""Whether the process the fake qemu started is still there"""

		pidfile = self.tmp / 'out/qemu.pid'

		return pidfile.exists() and alive(int(pidfile.read_text()))

	def checks(self, result) -> list[str]:
		"""
		The PASS and FAIL lines a run printed

		:param result: what run_script() returned
		"""

		return [line for line in result.stdout.splitlines() if line.startswith(('PASS ', 'FAIL '))]

	def remote_scripts(self) -> list[str]:
		"""What the harness ran in the VM, one script per ssh call, as the fake ssh kept them (the call log splits a script at its newlines)"""

		return (self.tmp / 'out/scripts').read_text().split('\x1e')[:-1]

	def test_vm_refuses_a_scratch_folder_inside_the_repo_or_none(self):
		for args in ([], ['--scratch', str(REPO / 'scratch')], ['--scratch', str(self.home)], ['--scratch', '/'], ['--scratch', str(REPO)]):
			with self.subTest(args):
				result = self.vm(*args)
				self.assertEqual(result.returncode, 2)
				self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))

	def test_vm_refuses_a_cache_inside_the_scratch_folder_and_a_plain_http_image(self):
		inside = self.scratch / 'cache'
		inside.mkdir()

		for args in (['--keep-image', str(inside)], ['--keep-image', str(self.scratch)], ['--keep-image', str(REPO)], ['--image', 'http://example.invalid/debian.qcow2']):
			with self.subTest(args):
				result = self.vm('--scratch', str(self.scratch), *args)
				self.assertEqual(result.returncode, 2)
				self.assertEqual([c for c in result.calls if c[0] in ('curl', 'qemu-system-x86_64')], [])

		inside.rmdir()
		self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_refuses_root_no_kvm_and_missing_tools(self):
		self.shell_fake('id', 'echo 0')
		self.assertEqual(self.vm('--scratch', str(self.scratch)).returncode, 1)
		self.shell_fake('id', 'echo 1000')

		self.kvm.unlink()
		self.assertEqual(self.vm('--scratch', str(self.scratch)).returncode, 1)
		self.kvm.touch()

		result = self.run_script(VM_RUNNER, '--scratch', str(self.scratch), env={'ACIDTV_KVM': str(self.kvm)}, without=('xorriso', 'genisoimage'))
		self.assertEqual(result.returncode, 1)

		for name in ('qemu-system-x86_64', 'ssh', 'curl'):
			result = self.run_script(VM_RUNNER, '--scratch', str(self.scratch), env={'ACIDTV_KVM': str(self.kvm)}, without=(name,))
			self.assertEqual(result.returncode, 1, name)
			self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls), name)

		self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_runs_every_check_and_removes_everything(self):
		result = self.vm('--scratch', str(self.scratch))

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual(self.checks(result), VM_CHECKS)
		self.assertIn('VM removed', result.stdout)
		self.assertEqual(list(self.scratch.iterdir()), [], 'the image and SHA512SUMS go too')
		self.assertFalse(self.fake_qemu_alive())

	def test_vm_is_destroyed_even_when_a_check_fails(self):
		result = self.vm('--scratch', str(self.scratch), FAKE_SSH_FAIL='install')

		self.assertNotEqual(result.returncode, 0)
		self.assertIn('FAIL install', result.stdout)
		self.assertIn('VM removed', result.stdout)
		self.assertEqual(list(self.scratch.iterdir()), [])
		self.assertFalse(self.fake_qemu_alive())

		for step in ('record', 'detect-only', 'rerun', 'drivers-dry'):
			with self.subTest(step):
				result = self.vm('--scratch', str(self.scratch), FAKE_SSH_FAIL=step)
				self.assertEqual(result.returncode, 1)
				self.assertIn(f'FAIL {step}', result.stdout)
				self.assertEqual(len(self.checks(result)), len(VM_CHECKS), 'the other checks still run')
				self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_is_destroyed_when_the_harness_is_stopped(self):
		for step in ('boot', 'install'):
			with self.subTest(step):
				result = self.vm('--scratch', str(self.scratch), FAKE_SSH_SIGNAL=step)

				self.assertEqual(result.returncode, 1)
				self.assertIn('stopped by a signal', result.stderr)
				self.assertIn('VM removed', result.stdout)
				self.assertEqual(list(self.scratch.iterdir()), [])
				self.assertFalse(self.fake_qemu_alive())
				ssh_pid = int((self.tmp / 'out/allowed').read_text().split()[-1])
				self.assertFalse(alive(ssh_pid), 'the ssh that was running is stopped too')

	def test_vm_teardown_still_reports_after_a_signal_under_bash(self):
		# bash as sh runs the EXIT trap inside the redirection of the step it stopped: teardown's lines must still reach the terminal, not the step's log it deletes
		wrapper = self.tmp / 'bash-as-sh.sh'
		wrapper.write_text(f'exec /bin/bash --posix -c {shlex.quote(self._kill_guard + chr(10) + ". \"$0\"")} {shlex.quote(str(REPO / VM_RUNNER))} "$@"\n')

		result = self.run_script(wrapper, '--scratch', str(self.scratch), env={'ACIDTV_KVM': str(self.kvm), 'FAKE_SSH_SIGNAL': 'install'})

		self.assertEqual(result.returncode, 1)
		self.assertIn('stopped by a signal', result.stderr)
		self.assertIn('VM removed', result.stdout)
		self.assertEqual(list(self.scratch.iterdir()), [])
		self.assertFalse(self.fake_qemu_alive())

	def test_vm_keeps_the_image_only_when_asked(self):
		cache = self.tmp / 'cache'
		cache.mkdir()

		self.vm('--scratch', str(self.scratch), '--keep-image', str(cache), FAKE_SSH_FAIL='install')
		self.assertEqual(list(self.scratch.iterdir()), [])
		self.assertEqual(sorted(p.name for p in cache.iterdir()), ['SHA512SUMS', IMAGE_NAME])

		result = self.vm('--scratch', str(self.scratch), '--keep-image', str(cache))
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual([c[-1].rsplit('/', 1)[-1] for c in result.calls if c[0] == 'curl'], ['SHA512SUMS'], 'the kept image is checked, not fetched again')
		self.assertIn(str(cache / IMAGE_NAME), next(c for c in result.calls if c[:2] == ['qemu-img', 'convert']))
		self.assertEqual(list(self.scratch.iterdir()), [])
		self.assertEqual(sorted(p.name for p in cache.iterdir()), ['SHA512SUMS', IMAGE_NAME])

	def test_vm_boots_the_generic_image_whose_kernel_has_usb(self):
		# The genericcloud image's kernel has no USB support, so xone, a USB driver, cannot build in it
		result = self.vm('--scratch', str(self.scratch))
		folder = 'https://cloud.debian.org/images/cloud/trixie/latest'

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual([c[-1] for c in result.calls if c[0] == 'curl'], [f'{folder}/SHA512SUMS', f'{folder}/debian-13-generic-amd64.qcow2'])

	def test_vm_image_checksum_mismatch_stops_before_boot(self):
		result = self.vm('--scratch', str(self.scratch), FAKE_BAD_SUM='1')

		self.assertEqual(result.returncode, 1)
		self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))
		self.assertIn('VM removed', result.stdout)
		self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_boots_a_checked_standalone_copy_of_the_image(self):
		result = self.vm('--scratch', str(self.scratch))
		images = [c for c in result.calls if c[0] == 'qemu-img']
		base   = images[0][-1]
		disk   = images[1][-1]
		qemu   = ' '.join(next(c for c in result.calls if c[0] == 'qemu-system-x86_64'))

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertTrue(base.endswith('/' + IMAGE_NAME))
		self.assertEqual(images[0], ['qemu-img', 'info', '-f', 'qcow2', '-U', '--output=json', base]) # The format is fixed, never probed
		self.assertEqual(images[1], ['qemu-img', 'convert', '-U', '-f', 'qcow2', '-O', 'qcow2', base, disk])
		self.assertRegex(disk, re.escape(str(self.scratch)) + r'/acidtv-vm\.\w{6}/disk\.qcow2$')
		self.assertEqual(images[2], ['qemu-img', 'info', '-f', 'qcow2', '-U', '--output=json', disk]) # The copy is checked the same way
		self.assertEqual(images[3][:2], ['qemu-img', 'resize'])
		self.assertFalse(any('-b' in c for c in images), 'no backing chain to the image')
		self.assertIn(f'file={disk}', qemu)
		self.assertNotIn(base, qemu)

	def test_vm_refuses_an_image_that_names_a_host_file(self):
		# A backing file or an external data file, at any depth of what qemu-img says, would hand a file of the host, such as an SSH key, to the VM
		for kind, why in (('backing', 'backing-filename'), ('data-file', 'data-file'), ('nested', 'backing-image'), ('raw', 'not a qcow2 image')):
			with self.subTest(kind):
				result = self.vm('--scratch', str(self.scratch), FAKE_IMG=kind)

				self.assertEqual(result.returncode, 1)
				self.assertIn(why, result.stderr)
				self.assertIn('refusing', result.stderr)
				self.assertFalse(any(c[:2] in (['qemu-img', 'convert'], ['qemu-img', 'create']) for c in result.calls))
				self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))
				self.assertIn('VM removed', result.stdout)
				self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_refuses_a_copy_that_names_a_host_file(self):
		result = self.vm('--scratch', str(self.scratch), FAKE_IMG='data-file', FAKE_IMG_ONLY='disk.qcow2')

		self.assertEqual(result.returncode, 1)
		self.assertIn('refusing the copy', result.stderr)
		self.assertTrue(any(c[:2] == ['qemu-img', 'convert'] for c in result.calls))
		self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))
		self.assertIn('VM removed', result.stdout)
		self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_uses_a_local_image_only_with_its_sha512sums(self):
		folder = self.tmp / 'images'
		folder.mkdir()
		(folder / IMAGE_NAME).write_text('not a real image')

		result = self.vm('--scratch', str(self.scratch), '--image', str(folder / IMAGE_NAME))
		self.assertEqual(result.returncode, 1, 'no SHA512SUMS beside it')
		self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))

		digest = __import__('hashlib').sha512(b'not a real image').hexdigest()
		(folder / 'SHA512SUMS').write_text(f'{digest}  {IMAGE_NAME}\n')
		result = self.vm('--scratch', str(self.scratch), '--image', str(folder / IMAGE_NAME))
		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertFalse(any(c[0] == 'curl' for c in result.calls))
		self.assertTrue((folder / IMAGE_NAME).exists(), "the caller's image is never removed")
		self.assertEqual(list(self.scratch.iterdir()), [])

	def test_vm_forwards_ssh_on_loopback_only_and_names_nothing_personal(self):
		result = self.vm('--scratch', str(self.scratch))
		qemu = next(c for c in result.calls if c[0] == 'qemu-system-x86_64')
		self.assertRegex(' '.join(qemu), r'hostfwd=tcp:127\.0\.0\.1:\d+-:22')
		self.assertNotRegex(' '.join(qemu), r'tap|bridge|vhost')
		self.assertIn(['ssh-keygen', '-t', 'ed25519', '-N', '', '-C', 'acidtv-vm'], [c[:7] for c in result.calls if c[0] == 'ssh-keygen'])
		self.assertFalse(any(c[0] == 'sudo' for c in result.calls), 'nothing on the host needs root')
		self.assertTrue(any('-volid' in c and 'cidata' in c for c in result.calls if c[0] in ('xorriso', 'genisoimage')))

		for call in (c for c in result.calls if c[0] == 'ssh'):
			self.assertEqual(call[1:3], ['-F', '/dev/null'], "the user's own ssh settings are never read")
			self.assertIn('tv@127.0.0.1', call)
			self.assertIn('IdentitiesOnly=yes', call)

		for relpath in ('tests/vm/user-data.in', 'tests/vm/run.sh', 'tests/vm/check.py'):
			self.assertNoIdentifiers((REPO / relpath).read_text())

	def test_vm_answers_the_installer_by_its_questions_never_with_yes(self):
		result  = self.vm('--scratch', str(self.scratch), '--drivers')
		scripts = self.remote_scripts()

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual(self.checks(result), VM_CHECKS + ['PASS drivers-install', 'PASS drivers-remove'])
		self.assertFalse(any('--yes' in script for script in scripts))
		installs = [script for script in scripts if 'check.py answer' in script and './install.sh' in script]
		self.assertEqual(len(installs), 4, 'install, rerun, drivers-install, drivers-remove')
		self.assertEqual(['--drivers' in script for script in installs], [False, False, True, False])

	def test_vm_reads_dkms_status_through_sudo(self):
		# The VM's user has no /usr/sbin on its PATH: a bare dkms is not found and its empty output proves nothing
		self.vm('--scratch', str(self.scratch), '--drivers')
		scripts = [script for script in self.remote_scripts() if 'dkms' in script]

		self.assertEqual([script.split('\n', 1)[0] for script in scripts], ['# acidtv-vm step: drivers-dry', '# acidtv-vm step: drivers-install', '# acidtv-vm step: drivers-remove'])
		for script in scripts:
			self.assertRegex(script, r'\$\(sudo dkms status')
			self.assertNotRegex(script, r'\$\(dkms ')

	def test_vm_with_uefi_uses_a_copy_of_the_firmware_variables(self):
		firmware = self.tmp / 'ovmf'
		firmware.mkdir()
		(firmware / 'OVMF_CODE_4M.fd').write_text('code')
		(firmware / 'OVMF_VARS_4M.fd').write_text('vars')
		self.write_record(efi=True, efi_bits=64, secure_boot=False)

		result = self.vm('--scratch', str(self.scratch), '--uefi', ACIDTV_OVMF=str(firmware))
		qemu   = ' '.join(next(c for c in result.calls if c[0] == 'qemu-system-x86_64'))

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertIn(f'readonly=on,file={firmware}/OVMF_CODE_4M.fd', qemu)
		self.assertRegex(qemu, r'if=pflash,format=raw,unit=1,file=' + re.escape(str(self.scratch)) + r'/acidtv-vm\.\w{6}/OVMF_VARS\.fd')
		self.assertEqual((firmware / 'OVMF_VARS_4M.fd').read_text(), 'vars', 'the original is never written')
		self.assertEqual(list(self.scratch.iterdir()), [])

		result = self.vm('--scratch', str(self.scratch), '--uefi', ACIDTV_OVMF=str(self.tmp / 'none'))
		self.assertEqual(result.returncode, 1, 'no firmware, no run')
		self.assertFalse(any(c[0] == 'qemu-system-x86_64' for c in result.calls))

	def test_teardown_removes_nothing_it_did_not_make(self):
		decoys = [self.scratch / 'other', self.home / 'acidtv-vm.abcdef', self.tmp / 'acidtv-vm.abcdef']
		for folder in decoys:
			folder.mkdir()
			(folder / 'file').write_text('x')

		script = self.tmp / 'teardown.sh'
		lines  = ['ACIDTV_VM_FUNCTIONS=1', f'. {REPO}/tests/vm/run.sh']
		for vmdir in ('', '/', str(self.scratch), str(self.scratch / 'other'), str(self.home / 'acidtv-vm.abcdef'), str(self.tmp / 'acidtv-vm.abcdef'), f'{self.scratch}/acidtv-vm.abcdef/../other', f'{self.scratch}/../acidtv-vm.abcdef'):
			lines.append(f"SCRATCH='{self.scratch}' VMDIR='{vmdir}'; safe_rm \"$VMDIR\" && echo removed '{vmdir}'")
		script.write_text('\n'.join(lines) + '\n')

		result = self.run_script(script)

		self.assertEqual(result.stdout, '')
		self.assertEqual([call for call in result.calls if call[0] == 'rm'], [])
		for folder in decoys:
			self.assertTrue((folder / 'file').exists(), folder)

		made = self.scratch / 'acidtv-vm.abcdef'
		made.mkdir()
		(made / 'disk.qcow2').write_text('x')
		script.write_text('\n'.join(lines[:2] + [f"SCRATCH='{self.scratch}' VMDIR='{made}'; safe_rm \"$VMDIR\""]) + '\n')
		self.assertEqual(self.run_script(script).returncode, 0)
		self.assertFalse(made.exists())

	def test_leftovers_stops_only_qemu_and_ssh(self):
		# A viewer of a log in the VM folder names that folder too: it is reported, never signalled. The fake kill refuses any pid not in allowed
		names = self.tmp / 'names'
		names.mkdir()
		for name in ('qemu-system-x86_64', 'ssh'):
			(names / name).symlink_to(SAFE['python3']) # Its comm is the link's name, as a real qemu's or ssh's is
		vmdir  = self.scratch / 'acidtv-vm.abcdef'
		script = self.tmp / 'leftovers.sh'
		script.write_text(f'''ACIDTV_VM_FUNCTIONS=1
. {REPO}/tests/vm/run.sh
VMDIR={vmdir}
mkdir "$VMDIR" && : > "$VMDIR/console.log"
for name in qemu-system-x86_64 ssh; do
	{names}/$name -c 'import time; time.sleep(120)' "$VMDIR/disk.qcow2" > /dev/null 2>&1 < /dev/null &
	echo $! >> "$FAKE_OUT/allowed"
	echo $! >> "$FAKE_OUT/vm.pids"
done
tail -f "$VMDIR/console.log" > /dev/null 2>&1 < /dev/null &
decoy=$!
echo "decoy $decoy"
sleep 0.5
stop_leftovers
echo "stop_leftovers $?"
[ -d "/proc/$decoy" ] && echo 'decoy alive'
echo "$decoy" >> "$FAKE_OUT/allowed"
kill -s TERM "$decoy"
''')

		result = self.run_script(script)
		decoy  = re.search(r'^decoy (\d+)$', result.stdout, re.M).group(1)

		self.assertIn('stop_leftovers 0', result.stdout)
		self.assertIn('decoy alive', result.stdout)
		self.assertIn(f'{decoy} (tail)', result.stderr)
		self.assertEqual([call[-1] for call in result.calls if call[0] == 'kill' and call[-1] == decoy], [decoy], 'only the test itself ends the decoy')
		for pid in (self.tmp / 'out/vm.pids').read_text().split():
			self.assertFalse(alive(int(pid)), pid)

	def test_vm_runner_is_valid(self):
		self.assertEqual(self.run_script(VM_RUNNER, syntax_only=True).returncode, 0)


class VMCheckerTests(SandboxedTestCase):
	def checker(self, *args: str):
		"""
		Run tests/vm/check.py for real

		:param args: its arguments
		"""

		return self.run_script(VM_CHECKER, *args, interpreter='python3', timeout=30)

	def record_file(self, **override) -> str:
		"""
		Write a record the way the VM would hold it, return its path

		:param override: record fields to replace
		"""

		path = self.tmp / 'platform.json'
		path.write_text(json.dumps(self.record_for('vm-demo', **{'tier': 'light', 'backend': 'sway', 'efi': False, 'efi_bits': None, 'secure_boot': None, **override})))

		return str(path)

	def test_record_check_passes_a_clean_record(self):
		result = self.checker('record', self.record_file(), '--tier', 'light', '--virt', 'kvm', '--efi', 'no', '--forbid', '52:54:00:12:34:56', '--forbid', 'acidtv-fake-machine-id')

		self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
		self.assertEqual(result.stdout.splitlines(), ['PASS record'])

	def test_record_check_finds_a_leaked_address(self):
		result = self.checker('record', self.record_file(distro_name='Debian acidtv-fake-leak'), '--tier', 'light', '--virt', 'kvm', '--efi', 'no', '--forbid', 'acidtv-fake-leak')

		self.assertEqual(result.returncode, 1)
		self.assertIn('FAIL record', result.stdout)
		self.assertIn('distro_name', result.stdout)
		self.assertNotIn('acidtv-fake-leak', result.stdout, 'the leaked value itself is not printed again')

	def test_record_check_fails_a_wrong_tier_virt_efi_or_shape(self):
		for args, override in ((['--tier', 'full'], {}), (['--virt', 'none'], {}), (['--efi', 'yes'], {}), ([], {'extra': 1})):
			with self.subTest(args, **override):
				path = self.record_file()
				if override:
					Path(path).write_text(json.dumps({**json.loads(Path(path).read_text()), **override}))
				options = {'--tier': 'light', '--virt': 'kvm', '--efi': 'no', **dict(zip(args[::2], args[1::2]))}
				result  = self.checker('record', path, *[word for pair in options.items() for word in pair])
				self.assertEqual(result.returncode, 1)
				self.assertIn('FAIL record', result.stdout)

	def answer(self, *options: str, installer: str = FAKE_INSTALLER):
		"""
		Run check.py answer against a fake installer

		:param options: answer options before --
		:param installer: the fake installer's shell code
		"""

		script = self.tmp / 'installer.sh'
		script.write_text(installer)

		return self.checker('answer', *options, '--', 'sh', str(script))

	def test_answers_each_question_by_its_text(self):
		result = self.answer('--timeout', '20')

		self.assertEqual(result.returncode, 3, 'the installer\'s own status')
		self.assertIn('go=y', result.stdout)
		self.assertIn('retroarch=n', result.stdout)
		self.assertIn('drivers=n', result.stdout)

		result = self.answer('--timeout', '20', '--drivers')
		self.assertIn('drivers=y', result.stdout)
		self.assertIn('retroarch=n', result.stdout, 'never RetroArch, so nothing comes from Flathub')

	def test_an_unknown_question_stops_the_installer(self):
		result = self.answer('--timeout', '20', installer='printf \'Format the disk? [Y/n] \'\nread -r answer\necho "formatted=$answer"\n')

		self.assertEqual(result.returncode, 1)
		self.assertIn('unknown question: Format the disk?', result.stdout)
		self.assertNotIn('formatted=', result.stdout)

	def test_an_installer_that_runs_too_long_is_stopped(self):
		result = self.answer('--timeout', '1', installer='echo started\nsleep 30\necho finished\n')

		self.assertEqual(result.returncode, 1)
		self.assertIn('started', result.stdout)
		self.assertNotIn('finished', result.stdout)
		self.assertIn('still running after 1 seconds', result.stdout)

	def test_every_question_the_installer_asks_has_an_answer(self):
		checker   = self.load(VM_CHECKER)
		installer = (REPO / 'install.sh').read_text()
		drivers   = (REPO / 'system/xbox-drivers.sh').read_text()
		asked     = re.findall(r"\bask(?:_no)? '([^']*)'", installer)

		self.assertGreaterEqual(len(asked), 4)
		for question in asked:
			self.assertIn(question, checker.QUESTIONS)
		for question in checker.QUESTIONS:
			self.assertTrue(question in installer or question in drivers, question)
		self.assertEqual(checker.QUESTIONS['Install RetroArch and its cores for the retro consoles?'], 'n')

	def test_snapshot_sees_any_change_to_the_paths_the_installer_may_touch(self):
		root = self.tmp / 'box'
		for relpath in ('usr/local/lib/acidtv/platform.json', 'tvhome/.config/systemd/user/acidtv.service', 'etc/hostname'):
			(root / relpath).parent.mkdir(parents=True, exist_ok=True)
			(root / relpath).write_text('x\n')

		def snapshot():
			result = self.checker('snapshot', '--root', str(root), '--home', '/tvhome')
			self.assertEqual(result.returncode, 0, result.stderr)
			return result.stdout

		before = snapshot()
		self.assertIn('/usr/local/lib/acidtv/platform.json', before)
		self.assertIn('/tvhome/.config/systemd/user/acidtv.service', before)
		self.assertEqual(snapshot(), before)

		(root / 'etc/hostname').write_text('changed by the cloud VM itself\n')
		self.assertEqual(snapshot(), before, 'only the fixed list counts')

		(root / 'usr/local/lib/acidtv/platform.json').write_text('y\n')
		changed = snapshot()
		self.assertNotEqual(changed, before)

		(root / 'tvhome/.config/autostart').mkdir(parents=True)
		(root / 'tvhome/.config/autostart/acidtv.desktop').write_text('x\n')
		self.assertNotEqual(snapshot(), changed)


if __name__ == '__main__':
	unittest.main()
