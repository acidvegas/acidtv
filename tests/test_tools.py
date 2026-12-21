# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_tools.py - the local developer tools (tests/nested/run.sh and check.py) against fake gnome-shell, dbus-run-session and gdbus

import json
import socket
import time
import unittest

from pathlib import Path

from sandbox import REPO, SandboxedTestCase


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

	def alive(self, pid: int) -> bool:
		'''Whether a process still exists, read from /proc, never signalled'''

		time_left = 40

		while time_left and Path(f'/proc/{pid}').exists() and 'Z' not in (Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[-1].split()[:1] or ['']):
			time_left -= 1
			time.sleep(0.1)

		return bool(time_left == 0)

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
				self.assertFalse(self.alive(pids['gnome-shell']), 'the nested shell is gone')
				self.assertEqual(list(self.parent.iterdir()), [])
				self.assertEqual(list((self.tmp / 't').iterdir()), [])

	def test_a_command_that_ignores_term_is_killed_after_the_grace(self):
		result, pids = self.interrupted('trap "" TERM\n/bin/kill -TERM @RUNNER@\nsleep 30', 'TERM')

		kills = [call for call in result.calls if call[0] == 'kill' and call[-1] == f"-{pids['group']}"]

		self.assertEqual(result.returncode, 1)
		self.assertEqual([call[1:3] for call in kills], [['-s', 'TERM'], ['-s', 'KILL']], 'TERM first, then KILL when the command ignored it')
		self.assertFalse(self.alive(pids['gnome-shell']))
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


if __name__ == '__main__':
	unittest.main()
