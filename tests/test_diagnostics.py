# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_diagnostics.py - what Settings > Diagnostics shows about the platform record and the Xbox drivers

import json
import logging
import os
import re
import shutil
import unittest

from sandbox import REPO, SandboxedTestCase

KEY = '/var/lib/dkms/mok.pub'


class DiagnosticsTests(SandboxedTestCase):
	'''The server reads the platform record and the driver state file, shows them, and never writes either'''

	def setUp(self):
		super().setUp()
		logging.disable(logging.CRITICAL)
		self.addCleanup(logging.disable, logging.NOTSET)
		self.server = self.load_server()
		self._patch(self.server, 'online', lambda: True)
		self.fake_command('systemctl', 'active\n')
		self.fake_command('journalctl', '')
		self.shell_fake('mpv')
		self.fake_command('mokutil', handler=self.mokutil)
		self.mok     = 'is enrolled'
		self.release = os.uname().release

	def mokutil(self, words: list[str]) -> tuple:
		return 0, f'{words[-1]} {self.mok}\n', ''

	def row(self, data: dict, name: str) -> dict | None:
		'''The check called name, or None'''

		return next((check for check in data['checks'] if check['name'] == name), None)

	def put_record(self, name: str):
		'''Write the record of a fixture where the server reads it'''

		self.server.PLATFORM_FILE.write_text(json.dumps(self.record_for(name)))

	def put_drivers(self, xone: bool = True, xpadneo: bool = False, cert: str = KEY):
		self.server.DRIVERS_FILE.write_text(json.dumps({'xone': {'owned': xone, 'version': '1.2.3', 'firmware': False}, 'xpadneo': {'owned': xpadneo, 'version': 'v0.9'}, 'cert': cert, 'enrolled_by_us': bool(cert)}))

	def build(self, name: str = 'xone', version: str = '1.2.3'):
		(self.server.SYSTEM_ROOT / 'var/lib/dkms' / name / version / self.release).mkdir(parents=True)

	def secure_boot(self, on: bool):
		path = self.server.SYSTEM_ROOT / self.server.detector().EFIVAR
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_bytes(b'\x06\x00\x00\x00' + (b'\x01' if on else b'\x00'))

	def loaded(self):
		self.put_drivers()
		(self.server.SYSTEM_ROOT / 'sys/module/xone_gip').mkdir(parents=True)

	def built(self):
		self.put_drivers()
		self.build()

	def waiting(self):
		self.built()
		self.secure_boot(True)
		self.mok = 'is not enrolled'

	def not_built(self):
		self.put_drivers()

	def test_platform_row_shows_the_record(self):
		self.put_record('stick')
		data = self.server.diagnostics()
		self.assertEqual(data['platform'], self.record_for('stick'))
		self.assertEqual(self.row(data, 'Platform'), {'name': 'Platform', 'state': 'ok', 'detail': 'Light tier, x86_64, 1.9 GB, Debian GNU/Linux 13 (trixie), bare metal'})
		self.assertNoIdentifiers(self.row(data, 'Platform')['detail'])

	def test_missing_record_says_to_run_the_installer(self):
		data = self.server.diagnostics()
		row  = self.row(data, 'Platform')
		self.assertEqual(data['platform'], {})
		self.assertEqual(row['state'], 'warn')
		self.assertIn('install.sh', row['detail'])

	def test_bad_records_are_ignored(self):
		good = self.record_for('stick')
		bads = (b'not json', b'[]', json.dumps({**good, 'schema': 2}).encode(), json.dumps({**good, 'mem_total_kb': '2G'}).encode(), json.dumps({**good, 'live_apps': True}).encode(), b' ' * 70000 + b'{}', b'\xff\xfe',
			json.dumps({**good, 'tier': 'huge'}).encode(), json.dumps({**good, 'tier': ['x']}).encode(), json.dumps({**good, 'wifi': [{'bus': 'pci', 'vendor': 'zzzz', 'device': '0001'}]}).encode(), json.dumps({**good, 'wifi': ['x']}).encode(),
			json.dumps({k: v for k, v in good.items() if k != 'arch'}).encode())

		for bad in bads:
			self.server.PLATFORM_FILE.write_bytes(bad)
			self.assertEqual(self.server.read_platform(), {}, bad[:60])
			self.assertEqual(self.row(self.server.diagnostics(), 'Platform')['state'], 'warn')

		self.server.PLATFORM_FILE.write_text(json.dumps({**good, 'later_key': 1}))
		self.assertEqual(self.server.read_platform(), good)

	def test_a_bad_record_is_logged_without_its_content(self):
		self.server.PLATFORM_FILE.write_text(json.dumps({**self.record_for('stick'), 'tier': 'SECRET-WORD'}))

		logging.disable(logging.NOTSET)

		with self.assertLogs(level='WARNING') as logged:
			self.server.read_platform()
			self.server.read_platform()

		self.assertEqual(len(logged.records), 1)
		self.assertNotIn('SECRET-WORD', logged.output[0])

	def test_there_is_one_validator(self):
		self.assertFalse(hasattr(self.server, 'PLATFORM_FIELDS')) # No second field table to drift from detect.FIELDS
		self.assertEqual(self.server.detector().FIELDS, self.load('system/detect.py').FIELDS)

	def test_no_driver_row_without_drivers(self):
		self.assertIsNone(self.row(self.server.diagnostics(), 'Xbox drivers'))
		self.assertIsNone(self.server.driver_state())

	def test_driver_states(self):
		for setup, state, check, text in ((self.loaded, 'loaded', 'ok', 'Loaded'), (self.built, 'built', 'ok', 'Built, loads when a controller connects'), (self.waiting, 'waiting_key', 'warn', 'Built, waiting for the Secure Boot key: restart with a keyboard plugged in and pick Enroll MOK'), (self.not_built, 'not_built', 'bad', 'Not built for this kernel, run install.sh again')):
			with self.subTest(state):
				self.tearDownRoot()
				setup()
				self.assertEqual(self.server.driver_state(), (state, check, text))
				self.assertEqual(self.row(self.server.diagnostics(), 'Xbox drivers'), {'name': 'Xbox drivers', 'state': check, 'detail': text})

	def tearDownRoot(self):
		for child in self.server.SYSTEM_ROOT.iterdir():
			shutil.rmtree(child)
		self.server.INSTALL_DIR.mkdir(parents=True)

	def test_waiting_for_a_key_that_is_in_the_enrollment_request(self):
		self.waiting()
		self.mok = 'is already in the enrollment request'
		self.assertEqual(self.server.driver_state()[0], 'waiting_key')

	def test_an_enrolled_key_or_no_secure_boot_is_built(self):
		self.built()
		self.secure_boot(True)
		self.assertEqual(self.server.driver_state()[0], 'built')
		self.mok = 'is not enrolled'
		self.secure_boot(False)
		self.assertEqual(self.server.driver_state()[0], 'built')

	def test_a_cert_that_is_not_a_known_key_is_not_asked_about(self):
		self.put_drivers(cert='/home/someone/key.der')
		self.build()
		self.secure_boot(True)
		self.mok = 'is not enrolled'
		self.assertEqual(self.server.driver_state()[0], 'built')
		self.assertEqual(self.commands, [])

	def test_xpadneo_alone_counts(self):
		self.put_drivers(xone=False, xpadneo=True)
		self.build('hid-xpadneo', 'v0.9') # The DKMS module is hid-xpadneo, as the driver script names it
		self.assertEqual(self.server.driver_state()[0], 'built')
		(self.server.SYSTEM_ROOT / 'sys/module/hid_xpadneo').mkdir(parents=True)
		self.assertEqual(self.server.driver_state()[0], 'loaded')

	def test_dkms_names_match_the_driver_script(self):
		script = (REPO / 'system/xbox-drivers.sh').read_text()
		names  = dict(re.findall(r'^driver (\S+) (\S+) ', script, re.M))
		self.assertEqual(names, {'xone': 'xone', 'xpadneo': 'hid-xpadneo'})
		self.assertEqual({name: dkms for name, dkms, _ in self.server.DRIVER_NAMES}, names)

	def test_a_driver_acid_tv_does_not_own_is_not_shown(self):
		self.put_drivers(xone=False, xpadneo=False)
		(self.server.SYSTEM_ROOT / 'sys/module/hid_xpadneo').mkdir(parents=True)
		self.assertIsNone(self.server.driver_state())
		self.assertIsNone(self.row(self.server.diagnostics(), 'Xbox drivers'))
		self.put_drivers(xone=True, xpadneo=False)
		self.assertEqual(self.server.driver_state()[0], 'not_built') # The owner's xpadneo is loaded, xone is not ours to be loaded

	def test_an_unreadable_state_file_says_so_and_stays_unchanged(self):
		for bad in (b'not json', b'[]', b'\xff\xfe', b' ' * 70000 + b'{}'):
			self.server.DRIVERS_FILE.write_bytes(bad)
			data = self.server.diagnostics()
			self.assertEqual(self.row(data, 'Xbox drivers')['state'], 'warn')
			self.assertIn("Can't read", self.row(data, 'Xbox drivers')['detail'])
			self.assertEqual(self.server.DRIVERS_FILE.read_bytes(), bad)

		self.server.DRIVERS_FILE.unlink()
		self.server.DRIVERS_FILE.mkdir()
		self.assertEqual(self.row(self.server.diagnostics(), 'Xbox drivers')['state'], 'warn')

	def test_odd_values_in_the_state_file_do_not_crash(self):
		for odd in ({'xone': 5, 'xpadneo': None, 'cert': 7}, {'xone': {'owned': 'yes', 'version': ['x']}}, {'xone': {'owned': True, 'version': '../../etc'}, 'cert': ['a']}):
			self.server.DRIVERS_FILE.write_text(json.dumps(odd))
			self.server.driver_state()
			self.server.diagnostics()

	def test_a_version_that_is_a_path_is_never_walked(self):
		self.server.DRIVERS_FILE.write_text(json.dumps({'xone': {'owned': True, 'version': '../../../..'}}))
		self.assertEqual(self.server.driver_state()[0], 'not_built')

	def test_diagnostics_writes_nothing(self):
		self.put_record('stick')
		self.built()
		before = {path: path.read_bytes() for path in self.server.INSTALL_DIR.iterdir()}
		self.server.diagnostics()
		self.assertEqual({path: path.read_bytes() for path in self.server.INSTALL_DIR.iterdir()}, before)

	def test_nothing_shown_holds_an_identifier(self):
		self.put_record('stick')
		self.waiting()
		data = self.server.diagnostics()
		self.assertNoIdentifiers(json.dumps([self.row(data, 'Platform'), self.row(data, 'Xbox drivers')]))


if __name__ == '__main__':
	unittest.main()
