# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_security.py - the security rules the server and installer already keep

import asyncio
import gc
import hashlib
import json
import logging
import re
import sys
import unittest
import warnings

from pathlib  import Path
from unittest import mock

from sandbox import REPO, SandboxedTestCase


def route_tables() -> tuple:
	'''Every path route() answers, read from acidtv.py so a new endpoint is covered without editing the tests: (GET paths, POST paths), a prefix route such as /cover/ gives one path under it'''

	text        = (REPO / 'acidtv.py').read_text()
	source      = text.split('async def route(', 1)[1].split('async def route_phone(', 1)[0]
	gets, posts = source.split("if method != 'POST'", 1)
	found       = lambda part: re.findall(r"if path == '(/[^']+)'", part) + [prefix + 'x' for prefix in re.findall(r"if path\.startswith\('(/[^']+)'\)", part)]

	return found(gets), found(posts)


GET_PATHS, POST_PATHS = route_tables()


class Stop(Exception):
	'''Ends main() once it has started listening'''


class Writer:
	'''Collects what handle() writes'''

	def __init__(self):
		self.data   = b''
		self.closed = False

	def write(self, data: bytes):
		self.data += data

	async def drain(self):
		pass

	def close(self):
		self.closed = True


class ServerSecurityTests(SandboxedTestCase):
	'''Who can reach the home screen server, and what a request can make it do'''

	def setUp(self):
		super().setUp()

		self.server = self.load_server()
		self.port   = self.server.PORT
		self.local  = {'host': f'127.0.0.1:{self.port}'}
		self.origin = {**self.local, 'origin': f'http://127.0.0.1:{self.port}'}
		self.hosts  = []

		self.tile = {'game': {'name': 'Game', 'section': 'games', 'argv': ['mpv', '--fs', 'a b.mkv']}}

		self._patch(self.server, 'build_items', lambda: (self.tile, []))
		self._patch(self.server, 'online', lambda: False)
		self._patch(self.server, 'ansi_random', lambda: [])
		self._patch(self.server, 'ansi_pieces', lambda: [])
		self._patch(self.server, 'get_weather', lambda: {})
		self._patch(self.server, 'fetch_json', lambda url: {})

	def status(self, method: str, path: str, headers: dict, body: bytes = b'') -> int:
		'''
		Ask route() for a path, return the status

		:param method: HTTP method
		:param path: request path
		:param headers: lowercased request headers
		:param body: request body
		'''

		return asyncio.run(self.server.route(method, path, headers, body))[0]

	def raw(self, request: bytes) -> str:
		'''
		Send bytes to handle() the way a socket would, return the answer's head

		:param request: whole request
		'''

		writer = Writer()

		async def serve():
			reader = asyncio.StreamReader()
			reader.feed_data(request)
			reader.feed_eof()
			await self.server.handle(reader, writer)

		asyncio.run(serve())
		self.assertTrue(writer.closed)

		return writer.data.split(b'\r\n\r\n', 1)[0].decode('latin-1')

	def listen(self):
		'''Record where asyncio listens instead of listening, serve_forever() ends the test'''

		server = mock.MagicMock()
		server.__aenter__.return_value = server
		server.serve_forever.side_effect = Stop

		async def start_server(handler, host, port, *args, **kwargs):
			self.hosts.append(host)
			return server

		async def start_unix_server(handler, path, *args, **kwargs):
			Path(path).touch() # main() sets its mode next
			return server

		self._patch(asyncio, 'start_server', start_server)
		self._patch(asyncio, 'start_unix_server', start_unix_server)

	def test_route_tables_are_found(self):
		for path in ('/api/items', '/api/settings', '/api/count/x', '/cover/x'):
			self.assertIn(path, GET_PATHS)
		for path in ('/api/launch', '/api/settings', '/api/power', '/api/update'):
			self.assertIn(path, POST_PATHS)

	def test_listens_on_loopback_only(self):
		self.listen()
		self._patch(self.server, 'sync_phone', lambda: asyncio.sleep(0))
		self._patch(self.server, 'migrate_remotes', lambda: None)
		self._patch(self.server, 'REMOTE_SOCKET', self.runtime / 'remote.sock')
		with self.assertRaises(Stop):
			asyncio.run(self.server.main())
		self.assertEqual(self.hosts, ['127.0.0.1'])

	def test_phone_listener_is_off_by_default(self):
		self.listen()
		self.assertFalse(self.server.DEFAULTS['phone']['enabled'])
		asyncio.run(self.server.sync_phone())
		self.assertEqual(self.hosts, [])

	def test_foreign_host_is_refused(self):
		for host in ('evil.example:8080', f'127.0.0.1.evil.example:{self.port}', ''):
			for method, path in [('GET', '/api/items'), ('GET', '/api/settings'), ('GET', '/'), ('POST', '/api/launch'), ('POST', '/api/settings')]:
				self.assertEqual(self.status(method, path, {'host': host, 'origin': self.origin['origin']}), 403, (host, method, path))

	def test_every_post_needs_an_allowed_origin(self):
		for path in POST_PATHS:
			for origin in (None, 'http://evil.example', 'null', f'http://localhost.evil.example:{self.port}'):
				self.assertEqual(self.status('POST', path, {**self.local, **({'origin': origin} if origin else {})}, b'{}'), 403, (path, origin))
		self.assertEqual(self.commands, [])
		self.assertFalse(self.server.SETTINGS_FILE.exists())

	def test_other_methods_are_refused(self):
		for method in ('PUT', 'DELETE', 'PATCH'):
			self.assertEqual(self.status(method, '/api/settings', self.origin, b'{}'), 403)

	def test_gets_change_nothing(self):
		self.fake_kill()
		for tool in ('systemctl', 'journalctl', 'wpctl', 'pw-dump', 'git', 'ip', 'pgrep'):
			self.fake_command(tool)
		for path in GET_PATHS:
			self.status('GET', path, self.local)
		self.assertFalse(self.server.SETTINGS_FILE.exists())
		changing = [call for call in self.commands if call[0] == 'systemd-run' or (call[0] == 'git' and 'pull' in call) or (call[0] == 'systemctl' and call[1] != 'is-active') or (call[0] == 'wpctl' and call[1].startswith('set'))]
		self.assertEqual(changing, [])
		self.assertEqual(self.kills, [])

	def test_every_answer_has_the_security_headers(self):
		warned = []
		self._patch(logging, 'warning', warned.append) # The nonsense request is logged as a bad request
		for request in (b'GET /api/items HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n' % self.port, b'GET / HTTP/1.1\r\nHost: evil.example\r\n\r\n', b'nonsense\r\n\r\n'):
			head = self.raw(request)
			for header in ('X-Frame-Options: DENY', "Content-Security-Policy: frame-ancestors 'none'", 'Cross-Origin-Resource-Policy: same-origin', 'X-Content-Type-Options: nosniff', 'Referrer-Policy: no-referrer'):
				self.assertIn(header, head, request)
		self.assertEqual(len(warned), 1)

	def test_launch_runs_only_the_tiles_own_command(self):
		self.shell_fake('mpv')
		self.fake_command('systemd-run')
		self.assertEqual(self.status('POST', '/api/launch', self.origin, json.dumps({'id': 'game', 'argv': ['sh', '-c', 'x'], 'command': 'rm -rf ~'}).encode()), 200)
		self.assertEqual(self.commands, [['systemd-run', '--user', '--collect', '--quiet', '--', str(self.bin / 'mpv'), '--fs', 'a b.mkv']])

	def test_launch_of_an_unknown_tile_runs_nothing(self):
		self.assertEqual(self.status('POST', '/api/launch', self.origin, b'{"id": "nope"}'), 404)
		self.assertEqual(self.commands, [])

	def test_no_shell_anywhere_in_the_server_or_helper(self):
		for name in ('acidtv.py', 'system/remote.py'):
			text = (REPO / name).read_text()
			for bad in ('shell=True', 'create_subprocess_shell', 'os.system(', 'os.popen('):
				self.assertNotIn(bad, text, name)

	def test_settings_are_written_0600_through_a_rename(self):
		self.server.save_settings({'units': 'c'})
		self.assertEqual(self.server.SETTINGS_FILE.stat().st_mode & 0o777, 0o600)
		before = self.server.SETTINGS_FILE.read_text()
		with mock.patch.object(Path, 'replace', side_effect=OSError('power cut')):
			with self.assertRaises(OSError):
				self.server.save_settings({'units': 'f'})
		self.assertEqual(self.server.SETTINGS_FILE.read_text(), before)


class PhoneSecurityTests(SandboxedTestCase):
	'''The phone remote: off until turned on, paired by a code, remembered by a hashed token'''

	def setUp(self):
		super().setUp()

		self.server = self.load_server()
		self.host   = f'tv.local:{self.server.PHONE_PORT}'

	def phone_full(self, method: str, path: str, data: dict | None = None, origin: str | None = None, cookie: str = '') -> tuple:
		'''
		Ask route_phone() for a path, return (status, extra headers)

		:param method: HTTP method
		:param path: request path
		:param data: JSON body
		:param origin: Origin header, none by default
		:param cookie: Cookie header
		'''

		headers = {'host': self.host, **({'origin': origin} if origin else {}), **({'cookie': cookie} if cookie else {})}
		status, _, _, *rest = asyncio.run(self.server.route_phone(method, path, headers, json.dumps(data or {}).encode()))

		return status, rest[0] if rest else ''

	def phone(self, method: str, path: str, data: dict | None = None, origin: str | None = None) -> int:
		'''
		Ask route_phone() for a path, return the status

		:param method: HTTP method
		:param path: request path
		:param data: JSON body
		:param origin: Origin header, none by default
		'''

		return self.phone_full(method, path, data, origin)[0]

	def test_phone_turned_off_refuses_everything(self):
		for method, path in [('GET', '/'), ('POST', '/pair'), ('POST', '/key'), ('POST', '/open')]:
			self.assertEqual(self.phone(method, path), 403, (method, path))

	def test_unpaired_phone_gets_401_and_foreign_origin_403(self):
		self.server.save_settings({'phone': True})
		self.assertEqual(self.phone('POST', '/key', {'key': 'up'}), 401)
		self.assertEqual(self.phone('POST', '/key', {'key': 'up'}, origin='http://evil.example'), 403)

	def test_pairing_keeps_only_a_hash_and_a_strict_cookie(self):
		self.server.save_settings({'phone': True})
		status, extra = self.phone_full('POST', '/pair', {'code': self.server.phone_code()})
		token         = re.search(r'acidtv=([\w-]+)', extra).group(1)
		self.assertEqual(status, 200)
		self.assertIn('HttpOnly', extra)
		self.assertIn('SameSite=Strict', extra)
		saved = self.server.SETTINGS_FILE.read_text()
		self.assertNotIn(token, saved)
		self.assertIn(hashlib.sha256(token.encode()).hexdigest(), saved)
		self.assertEqual(self.phone_full('POST', '/key', {'key': 'nonsense'}, cookie=f'acidtv={token}')[0], 400) # Past the pairing check, which gave 401

	def test_codes_and_tokens_are_compared_in_constant_time(self):
		text = (REPO / 'acidtv.py').read_text()
		self.assertIn("hmac.compare_digest(str(data.get('code', '')).strip(), phone_code())", text)
		self.assertIn('hmac.compare_digest(digest, saved)', text)


class InstallerSecurityTests(SandboxedTestCase):
	'''What install.sh does as root'''

	def heredoc(self, marker: str) -> str:
		'''
		Cut a python heredoc out of install.sh

		:param marker: the line that opens it, up to <<'EOF'
		'''

		return (REPO / 'install.sh').read_text().split(marker + " <<'EOF'\n", 1)[1].split('\nEOF', 1)[0]

	def merge(self, marker: str, text: str, *args: str) -> str:
		'''
		Run one of install.sh's python heredocs in this process on a file in the temp folder, return the file afterwards

		:param marker: the line that opens the heredoc
		:param text: what the file holds before
		:param args: its arguments after the file
		'''

		path = self.tmp / 'merge.txt'
		path.write_text(text)
		with mock.patch.object(sys, 'argv', ['-', str(path), *args]), warnings.catch_warnings():
			warnings.simplefilter('ignore', ResourceWarning) # The heredocs leave their files to the garbage collector, as a script that is about to exit does
			exec(compile(self.heredoc(marker), 'install.sh', 'exec'), {'__name__': '__main__'})
			gc.collect()

		return path.read_text()

	def run_policy_merge(self, policy: dict) -> dict:
		'''
		Merge the Firefox policy into an existing policies.json

		:param policy: what policies.json holds before
		'''

		return json.loads(self.merge('sudo python3 -I - /etc/firefox/policies/policies.json', json.dumps(policy)))

	def run_gdm_merge(self, text: str, user: str) -> str:
		'''
		Merge automatic login into an existing GDM config

		:param text: what the config holds before
		:param user: the login
		'''

		return self.merge('sudo python3 -I - "$conf" "$USER"', text, user)

	def test_helper_runs_from_a_root_owned_copy_in_its_sandbox(self):
		install = (REPO / 'install.sh').read_text()
		self.assertIn('sudo install -D -m 644 system/remote.py /usr/local/lib/acidtv/remote.py', install)
		service = (REPO / 'system/remote.service').read_text()
		for line in ('User=@USER@', 'ExecStart=/usr/bin/python3 -I /usr/local/lib/acidtv/remote.py', 'NoNewPrivileges=yes', 'ProtectSystem=strict', 'ProtectHome=read-only', 'PrivateNetwork=yes', 'CapabilityBoundingSet=\n'):
			self.assertIn(line, service)

	def test_root_edits_merge_into_existing_files(self):
		policy = self.run_policy_merge({'policies': {'DisableTelemetry': True, 'ExtensionSettings': {'other@x': {'installation_mode': 'allowed'}}}})
		self.assertTrue(policy['policies']['DisableTelemetry'])
		self.assertIn('other@x', policy['policies']['ExtensionSettings'])
		self.assertIn('uBlock0@raymondhill.net', policy['policies']['ExtensionSettings'])
		self.assertEqual(self.run_policy_merge(policy), policy) # Twice changes nothing
		gdm = self.run_gdm_merge('# keep me\n[daemon]\n#AutomaticLogin = old\nWaylandEnable=true\n[security]\nx=1\n', user='tv')
		self.assertIn('# keep me', gdm)
		self.assertIn('WaylandEnable=true', gdm)
		self.assertIn('[security]\nx=1', gdm)
		self.assertEqual(gdm.count('AutomaticLogin=tv'), 1)
		self.assertEqual(self.run_gdm_merge(gdm, user='tv'), gdm)


if __name__ == '__main__':
	unittest.main()
