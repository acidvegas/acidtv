# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_sandbox.py - the test base fails any test that reaches the real machine

import asyncio
import fcntl
import io
import os
import signal
import socket
import subprocess
import tempfile
import unittest
import urllib.request

from pathlib  import Path
from unittest import mock

from sandbox import REPO, SandboxedTestCase


class ProbeCase(SandboxedTestCase):
	'''Helpers shared by these tests and the probes they run'''

	def write_sh(self, text: str) -> Path:
		'''
		Write a shell script into the temp folder, return its path

		:param text: script body
		'''

		path = self.tmp / f'probe-{len(list(self.tmp.glob("probe-*.sh")))}.sh'
		path.write_text('#!/bin/sh\n' + text + '\n')

		return path


class TestSandbox(ProbeCase):
	def assertProbeFails(self, body, reason: str):
		'''
		Run body as a test of its own, assert that it fails once, for a SandboxViolation naming reason

		:param body: what the probe does, called with the probe test case
		:param reason: text the failure must hold
		'''

		class Probe(ProbeCase):
			def test_probe(probe):
				body(probe)

		result   = unittest.TextTestRunner(stream=io.StringIO()).run(Probe('test_probe'))
		problems = [text for _, text in result.failures + result.errors]

		self.assertEqual(len(problems), 1, problems)
		self.assertIn('SandboxViolation', problems[0])
		self.assertIn(reason, problems[0])

	def test_opening_uinput_fails_the_test(self):
		self.assertProbeFails(lambda t: open('/dev/uinput', 'wb'), '/dev/uinput')

	def test_unfaked_subprocess_fails_the_test(self):
		self.assertProbeFails(lambda t: subprocess.run(['true']), 'true')

	def test_violation_swallowed_by_code_still_fails(self):
		def body(t):
			try: subprocess.run(['systemctl', 'reboot'])
			except Exception: pass
		self.assertProbeFails(body, 'systemctl')

	def test_asyncio_subprocess_fails_the_test(self):
		self.assertProbeFails(lambda t: asyncio.run(asyncio.create_subprocess_exec('git', 'pull')), 'git')

	def test_os_kill_fails_the_test(self):
		self.assertProbeFails(lambda t: os.kill(os.getpid(), 0), 'kill')

	def test_network_beyond_loopback_fails_the_test(self):
		self.assertProbeFails(lambda t: socket.create_connection(('192.0.2.1', 80), timeout=1), '192.0.2.1')

	def test_dns_lookup_fails_the_test(self):
		self.assertProbeFails(lambda t: socket.getaddrinfo('example.com', 443), 'example.com')

	def test_urlopen_fails_the_test(self):
		self.assertProbeFails(lambda t: urllib.request.urlopen('https://example.com/'), 'example.com')

	def test_ioctl_fails_the_test(self):
		self.assertProbeFails(lambda t: fcntl.ioctl(0, 0x40044590, 1), 'ioctl')

	def test_write_outside_temp_fails_and_writes_nothing(self):
		probe = REPO / 'sandbox-probe.txt'
		self.assertProbeFails(lambda t: probe.write_text('x'), 'sandbox-probe.txt')
		self.assertFalse(probe.exists())

	def test_writes_inside_temp_and_loopback_sockets_are_allowed(self):
		(self.tmp / 'a').write_text('ok')
		with socket.create_server(('127.0.0.1', 0)) as server:
			socket.create_connection(server.getsockname()).close()
		self.assertEqual(self.commands, [])

	def test_home_runtime_and_tmpdir_point_into_temp(self):
		for path in (Path.home(), Path(os.environ['XDG_RUNTIME_DIR']), Path(tempfile.gettempdir())):
			self.assertTrue(path.is_relative_to(self.tmp), path)

	def test_faked_command_is_recorded_and_answers(self):
		self.fake_command('wpctl', stdout='Volume: 0.40\n')
		out = subprocess.run(['wpctl', 'get-volume', '@DEFAULT_AUDIO_SINK@'], capture_output=True, text=True).stdout
		self.assertEqual(out, 'Volume: 0.40\n')
		self.assertEqual(self.commands, [['wpctl', 'get-volume', '@DEFAULT_AUDIO_SINK@']])

	def test_faked_kill_is_recorded(self):
		self.fake_kill()
		os.kill(4242, signal.SIGTERM)
		self.assertEqual(self.kills, [(4242, signal.SIGTERM)])

	def test_git_in_a_script_fails_the_test(self):
		self.assertProbeFails(lambda t: t.run_script(t.write_sh('git status')), 'git')

	def test_reboot_in_a_script_fails_the_test(self):
		for line in ('reboot', 'systemctl reboot', 'shutdown -h now', 'systemctl poweroff'):
			self.assertProbeFails(lambda t, line=line: t.run_script(t.write_sh(line)), line.split()[0])

	def test_kill_in_a_script_fails_the_test(self):
		for line in ('kill -9 1', 'env kill -9 1', "sh -c 'kill -9 1'", "sh -c 'kill -9 \"$1\"' sh 1"):
			self.assertProbeFails(lambda t, line=line: t.run_script(t.write_sh(line)), 'kill -9 1')

	def test_nested_sh_runs_a_script_from_the_current_folder(self):
		(self.tmp / 'inner.sh').write_text('echo "inner $0 $1"\nexit 4\n')
		result = self.run_script(self.write_sh('cd "$(dirname "$0")"\nsh inner.sh a\necho "rc=$?"'))
		self.assertEqual(result.stdout, 'inner inner.sh a\nrc=4\n', result.stderr)

	def test_rm_outside_temp_in_a_script_fails_the_test(self):
		for path in ('/acidtv-probe-missing', '"$HOME/../../acidtv-probe-missing"', 'acidtv-probe-missing/../../acidtv-probe-missing'):
			self.assertProbeFails(lambda t, path=path: t.run_script(t.write_sh(f'rm -rf "$HOME/inside" {path}')), 'acidtv-probe-missing')

	def test_rm_inside_temp_removes_only_there(self):
		result = self.run_script(self.write_sh('mkdir -p "$HOME/d/e" && touch "$HOME/d/e/f" && ln -s /usr "$HOME/d/usr" && rm -rf "$HOME/d" && echo gone'))
		self.assertEqual(result.stdout, 'gone\n')
		self.assertFalse((self.home / 'd').exists())
		self.assertTrue(Path('/usr/bin').is_dir())
		self.assertIn(['rm', '-rf', str(self.home / 'd')], result.calls)

	def test_sudo_in_a_script_never_runs_anything(self):
		result = self.run_script(self.write_sh('sudo touch "$HOME/made-by-root"'))
		self.assertFalse((self.home / 'made-by-root').exists())
		self.assertIn(['sudo', 'touch', str(self.home / 'made-by-root')], result.calls)

	def test_script_path_holds_only_fakes_and_safe_tools(self):
		result = self.run_script(self.write_sh('for c in nc wget2 apt socat; do command -v $c || echo "no $c"; done'))
		self.assertEqual(result.stdout.split('\n')[:4], ['no nc', 'no wget2', 'no apt', 'no socat'])

	def test_load_server_moves_every_writable_path_into_temp(self):
		server = self.load_server()
		for name in ('SETTINGS_FILE', 'CONFIG_FILE', 'RUNTIME', 'FOCUS_FILE', 'HELPER', 'REMOTE_SOCKET', 'HOME', 'STEAM_ART', 'CUSTOM_LOGOS', 'ANSI_DIR'):
			self.assertTrue(getattr(server, name).is_relative_to(self.tmp), name)

	def test_load_server_never_reads_the_repository_env(self):
		repo_env, asked     = REPO / '.env', []
		is_file, read_text = Path.is_file, Path.read_text

		def fake_is_file(path):
			asked.append(path)
			return path == repo_env or is_file(path)

		def fake_read_text(path, *args, **kwargs):
			asked.append(path)
			return 'PORT=9999\nPHONE_LISTEN=0.0.0.0\n' if path == repo_env else read_text(path, *args, **kwargs)

		with mock.patch.object(Path, 'is_file', fake_is_file), mock.patch.object(Path, 'read_text', fake_read_text):
			server = self.load_server()
		self.assertNotIn(repo_env, asked)
		self.assertIn(self.tmp / 'acidtv/.env', asked)
		self.assertEqual(server.ENV, {})
		self.assertEqual((server.PORT, server.PHONE_LISTEN), (8080, '0.0.0.0'))
		self.assertEqual(server.WEB, REPO / 'web')

	def test_refuses_to_run_as_root(self):
		with mock.patch('os.geteuid', return_value=0):
			self.assertProbeFails(lambda t: None, 'never run as root')

	def test_assert_no_identifiers_catches_each_kind(self):
		for bad in ('52:54:00:12:34:56', '123e4567-e89b-12d3-a456-426614174000', 'wlx52540012abcd', '0123456789abcdef0123456789abcdef', 'Serial : 00000000c0ffee12', '/home/someone/x'):
			with self.assertRaises(AssertionError, msg=bad):
				self.assertNoIdentifiers(f'text {bad} text')
		self.assertNoIdentifiers('xone f2aa9fe01103d7600553b505b298ff0bd47ff280 8086:095a')


if __name__ == '__main__':
	unittest.main()
