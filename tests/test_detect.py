# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_detect.py - platform detection and the platform record

import builtins
import contextlib
import glob
import io
import json
import os
import subprocess
import unittest

from pathlib  import Path
from unittest import mock

from sandbox import FIXTURES, SandboxedTestCase

EXPECTED = {'stick': ('light', 'minimal', 1), 'stick-gen1': ('light', 'minimal', 1), 'optiplex': ('full', 'auto', 4), 'optiplex-netinst': ('light', 'auto', 4), 'core-m': ('full', 'reduced', 2), 'gnome-small': ('light', 'auto', 1), 'vm-demo': ('full', 'auto', 2), 'pi3': ('light', 'auto', 1)}
EFIVAR   = 'sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c'
TOUCHING = ((builtins, 'open'), (io, 'open'), (os, 'open'), (os, 'scandir'), (os, 'listdir'), (os, 'readlink'), (os, 'stat'), (os, 'lstat'), (os, 'access'), (glob, 'glob'), (glob, 'iglob')) # Every call detect.py could reach the filesystem with
NO_FOLLOW = ('readlink', 'lstat') # Calls that look at a link itself, not where it points


class DetectTests(SandboxedTestCase):
	'''detect() on hand-written boxes, build_record() and check_record()'''

	def setUp(self):
		super().setUp()
		self.detect = self.load('system/detect.py')

	def facts(self, name: str) -> dict:
		'''
		Return what detect() finds on a fixture

		:param name: fixture name
		'''

		return self.detect.detect(*self.fixture_root(name))

	def pick(self, facts: dict, force: str | None = None, previous: dict | None = None) -> tuple[str, str]:
		'''
		Return the (tier, tier_source) build_record() picks

		:param facts: what detect() found
		:param force: full or light, as --full and --light give
		:param previous: the record of an earlier run
		'''

		record = self.detect.build_record(facts, force=force, previous=previous)

		return record['tier'], record['tier_source']

	def without_efivar(self, name: str, mokutil: str) -> dict:
		'''
		Return the record of a fixture whose SecureBoot EFI variable is missing, with mokutil --sb-state printing mokutil

		:param name: fixture name, one with EFI
		:param mokutil: what mokutil --sb-state prints
		'''

		root, run = self.fixture_root(name)
		(root / EFIVAR).unlink()

		def answer(argv: list[str]) -> str:
			return mokutil if argv == ['mokutil', '--sb-state'] else run(argv)

		return self.detect.build_record(self.detect.detect(root, answer))

	def test_each_box_gets_its_tier_effects_and_cap(self):
		for name, (tier, effects, cap) in EXPECTED.items():
			record = self.record_for(name)
			self.assertEqual((record['tier'], record['effects_default'], record['live_apps'], record['tier_source']), (tier, effects, cap, 'detected'), name)
			self.assertEqual(record['backend'], 'gnome' if tier == 'full' else 'sway')

	def test_every_fixture_answers_exactly_the_commands(self):
		names = sorted(path.stem for path in FIXTURES.glob('*.json'))
		self.assertEqual(names, sorted([*EXPECTED, 'identifiers']))
		for name in names:
			box = json.loads((FIXTURES / f'{name}.json').read_text())
			self.assertEqual(set(box['commands']), {' '.join(argv) for argv in self.detect.COMMANDS}, name)

	def test_fixture_fakes_answer_scripts_as_the_runner_does(self):
		root, run = self.fixture_root('stick')
		script    = self.tmp / 'ask.sh'
		script.write_text('gnome-shell --version\necho .\ndf -Pm /boot\necho .\nsystemd-detect-virt --vm\n')
		self.assertEqual(self.run_script(script).stdout, run(['gnome-shell', '--version']) + '.\n' + run(['df', '-Pm', '/boot']) + '.\n' + run(['systemd-detect-virt', '--vm']))
		self.assertEqual(run(['gnome-shell', '--version']), '')
		self.assertEqual(run(['not', 'a', 'command']), '')

	def test_record_has_exactly_the_fields(self):
		self.assertEqual(set(self.record_for('stick')), set(self.detect.FIELDS))
		self.assertEqual(list(self.record_for('optiplex')), list(self.detect.FIELDS))

	def test_facts_of_the_sticks_and_the_pi(self):
		record = self.record_for('stick')
		self.assertEqual(record['wifi'], [{'bus': 'pci', 'vendor': '8086', 'device': '095a'}])
		self.assertEqual((record['efi'], record['efi_bits'], record['secure_boot'], record['virt'], record['gnome_version'], record['display_manager']), (True, 64, False, 'none', None, None))
		self.assertEqual((record['arch'], record['mem_total_kb'], record['cpu_model'], record['pi_model']), ('x86_64', 1943000, 'Intel(R) Atom(TM) x5-Z8300 CPU @ 1.44GHz', None))
		self.assertEqual((record['distro_id'], record['distro_like'], record['distro_version'], record['distro_name']), ('debian', '', '13', 'Debian GNU/Linux 13 (trixie)'))
		self.assertEqual((record['disk_free_root_mb'], record['disk_free_boot_mb'], record['page_size'], record['cec']), (20000, 800, 4096, False))
		self.assertEqual(self.record_for('stick-gen1')['efi_bits'], 32)
		self.assertEqual(self.record_for('stick-gen1')['wifi'], [{'bus': 'sdio', 'vendor': '024c', 'device': 'b723'}])
		self.assertEqual(self.record_for('identifiers')['wifi'], [{'bus': 'usb', 'vendor': '0bda', 'device': 'b812'}])
		pi = self.record_for('pi3')
		self.assertEqual((pi['pi_model'], pi['cpu_model'], pi['arch'], pi['efi'], pi['efi_bits'], pi['secure_boot']), ('Raspberry Pi 3 Model B Rev 1.2', '', 'aarch64', False, None, False))

	def test_facts_of_the_gnome_boxes(self):
		record = self.record_for('optiplex')
		self.assertEqual((record['gnome_version'], record['display_manager'], record['secure_boot'], record['wifi']), (50, 'gdm3', True, []))
		self.assertEqual((record['distro_id'], record['distro_like'], record['distro_version'], record['distro_name']), ('ubuntu', 'debian', '26.04', 'Ubuntu 26.04 LTS'))
		self.assertEqual(self.record_for('core-m')['gnome_version'], 46)
		self.assertEqual(self.record_for('vm-demo')['virt'], 'kvm')
		small = self.record_for('gnome-small')
		self.assertEqual((small['gnome_version'], small['efi'], small['efi_bits'], small['secure_boot']), (48, False, None, False))

	def test_odd_command_output_gives_safe_values(self):
		root, run = self.fixture_root('vm-demo')
		odd       = {'systemd-detect-virt --vm': 'KVM; reboot\n', 'gnome-shell --version': 'GNOME Shell ' + '9' * 5000 + '\n', 'getconf PAGESIZE': 'big\n', 'df -Pm /': 'garbage', 'df -Pm /boot': ''}
		facts     = self.detect.detect(root, lambda argv: odd.get(' '.join(argv), run(argv)))
		self.assertEqual((facts['virt'], facts['gnome_version'], facts['page_size'], facts['disk_free_root_mb'], facts['disk_free_boot_mb']), ('unknown', None, 0, 0, 0))
		self.assertEqual(self.detect.detect(root, lambda argv: '')['virt'], 'unknown')

	def test_odd_display_manager_link_is_left_out(self):
		root, run = self.fixture_root('optiplex')
		link      = root / 'etc/systemd/system/display-manager.service'
		link.unlink()
		link.symlink_to('/usr/lib/systemd/system/Bad Name;reboot.service')
		self.assertIsNone(self.detect.detect(root, run)['display_manager'])

	def test_memory_thresholds_are_inclusive(self):
		facts = self.facts('vm-demo')
		self.assertEqual(self.detect.build_record({**facts, 'mem_total_kb': 3670016})['tier'], 'full')
		self.assertEqual(self.detect.build_record({**facts, 'mem_total_kb': 3670015})['tier'], 'light')
		self.assertEqual(self.detect.build_record({**facts, 'mem_total_kb': 7340032})['live_apps'], 4)
		self.assertEqual(self.detect.build_record({**facts, 'mem_total_kb': 7340031})['live_apps'], 2)
		self.assertEqual(self.detect.build_record({**facts, 'mem_total_kb': 3670015})['live_apps'], 1)
		self.assertEqual(self.detect.build_record({**facts, 'gnome_version': 45})['tier'], 'light')
		self.assertEqual(self.detect.build_record({**facts, 'gnome_version': 46})['tier'], 'full')
		self.assertEqual(self.detect.build_record({**facts, 'gnome_version': None})['tier'], 'light')

	def test_cherry_trail_is_light_even_with_gnome_and_4_gb(self):
		self.assertEqual(self.detect.build_record({**self.facts('stick'), 'gnome_version': 50, 'mem_total_kb': 4000000})['tier'], 'light')

	def test_forced_and_kept_tiers(self):
		facts, previous = self.facts('stick'), self.record_for('optiplex')
		self.assertEqual(self.pick(facts, force='full'), ('full', 'forced'))
		self.assertEqual(self.pick(facts, previous=previous), ('full', 'kept'))
		self.assertEqual(self.pick(facts, force='light', previous=previous), ('light', 'forced'))
		self.assertEqual(self.pick(facts, previous={**previous, 'schema': 2}), ('light', 'detected'))
		self.assertEqual(self.pick(facts, previous={**previous, 'live_apps': '4'}), ('light', 'detected'))
		self.assertEqual(self.detect.build_record(facts, force='full')['backend'], 'gnome')
		with self.assertRaises(ValueError):
			self.detect.build_record(facts, force='medium')

	def test_secure_boot_falls_back_to_mokutil(self):
		with_mokutil   = self.without_efivar('optiplex', 'SecureBoot enabled\n')
		without_answer = self.without_efivar('optiplex', '')
		self.assertTrue(with_mokutil['secure_boot'])
		self.assertIsNone(without_answer['secure_boot'])
		self.assertIs(self.without_efivar('optiplex', 'SecureBoot disabled\n')['secure_boot'], False)

	def test_secure_boot_reads_the_efi_variable_first(self):
		calls     = []
		root, run = self.fixture_root('optiplex')
		def answer(argv):
			calls.append(argv)
			return 'SecureBoot disabled\n' if argv == ['mokutil', '--sb-state'] else run(argv)
		self.assertIs(self.detect.detect(root, answer)['secure_boot'], True)
		self.assertNotIn(['mokutil', '--sb-state'], calls)
		(root / EFIVAR).write_bytes(bytes.fromhex('0600000000'))
		self.assertIs(self.detect.detect(root, answer)['secure_boot'], False)
		(root / EFIVAR).write_bytes(b'\x06\x00')
		self.assertIs(self.detect.detect(root, answer)['secure_boot'], False) # A short variable is no answer: mokutil says disabled
		root, run = self.fixture_root('gnome-small')
		self.assertIs(self.detect.detect(root, lambda argv: 'SecureBoot enabled\n' if argv[0] == 'mokutil' else run(argv))['secure_boot'], False) # No EFI is never Secure Boot

	def test_cec_from_a_device_or_the_pulse_eight_adapter(self):
		root, run = self.fixture_root('optiplex')
		self.assertIs(self.detect.detect(root, run)['cec'], False)
		(root / 'dev/cec0').touch()
		self.assertIs(self.detect.detect(root, run)['cec'], True)
		for product, found in (('1001', True), ('1002', True), ('1003', False)):
			root, run = self.fixture_root('optiplex')
			adapter   = root / 'sys/bus/usb/devices/1-2'
			adapter.mkdir()
			(adapter / 'idVendor').write_text('2548\n')
			(adapter / 'idProduct').write_text(product + '\n')
			self.assertIs(self.detect.detect(root, run)['cec'], found, product)

	def test_record_holds_no_identifiers(self):
		text = json.dumps(self.record_for('identifiers'))
		self.assertNoIdentifiers(text)
		for bad in ('FAKE-SERIAL-0001', 'wlx52540012abcd', '52540012abcd'):
			self.assertNotIn(bad, text)
		self.assertNotIn('c0ffee12', json.dumps(self.record_for('pi3')))

	def test_identifier_shaped_text_is_dropped(self):
		root, run = self.fixture_root('identifiers')
		(root / 'etc/os-release').write_text('ID=debian\nVERSION_ID="13 52:54:00:12:34:56"\nPRETTY_NAME="Debian serial: 0123456789abcdef0123456789abcdef"\nID_LIKE=123e4567-e89b-12d3-a456-426614174000\n')
		record = self.detect.build_record(self.detect.detect(root, run))
		self.assertNoIdentifiers(json.dumps(record))
		self.assertEqual((record['distro_id'], record['distro_version'], record['distro_name'], record['distro_like']), ('debian', '', '', ''))

	def test_identifier_shaped_display_manager_and_virt_fall_back(self):
		root, run = self.fixture_root('optiplex')
		link      = root / 'etc/systemd/system/display-manager.service'
		for name in ('123e4567-e89b-12d3-a456-426614174000', '0123456789abcdef0123456789abcdef'):
			link.unlink()
			link.symlink_to(f'/usr/lib/systemd/system/{name}.service')
			self.assertIsNone(self.detect.build_record(self.detect.detect(root, run))['display_manager'], name)
		virt = self.detect.build_record(self.detect.detect(root, lambda argv: 'wlx52540012abcd\n' if argv[0] == 'systemd-detect-virt' else run(argv)))['virt']
		self.assertEqual(virt, 'unknown')

	def test_hostile_text_is_kept_as_short_plain_text(self):
		name = self.record_for('identifiers')['distro_name']
		self.assertTrue(name.startswith('$(reboot)'))
		self.assertLessEqual(len(name), 120)
		self.assertNotRegex(name, r'[\x00-\x1f\x7f]')

	def test_clean_drops_control_and_bidi_and_cuts(self):
		self.assertEqual(self.detect.clean('a\tb\x00c\x1b[31m  d‮e⁦f\n'), 'a b c [31m def')
		self.assertEqual(self.detect.clean('x' * 500), 'x' * 120)
		self.assertEqual(self.detect.clean('abc def', 4), 'abc')

	def test_run_quiet_gives_output_or_nothing(self):
		self.fake_command('uname', 'x86_64\n')
		self.assertEqual(self.detect.run_quiet(['uname', '-m']), 'x86_64\n')
		def missing(argv):
			raise FileNotFoundError(2, 'No such file', argv[0])
		def slow(argv):
			raise subprocess.TimeoutExpired(argv, 5)
		for handler in (missing, slow):
			self.fake_command('mokutil', handler=handler)
			self.assertEqual(self.detect.run_quiet(['mokutil', '--sb-state']), '')

	def test_check_record_refuses_wrong_shapes(self):
		good = self.record_for('stick')
		bads = (
			{**good, 'live_apps': True}, {**good, 'mem_total_kb': '2G'}, {**good, 'extra': 1}, {k: v for k, v in good.items() if k != 'tier'}, {**good, 'tier': 'medium'},
			{**good, 'wifi': [{'bus': 'pci', 'vendor': '8086', 'device': '095a', 'mac': 'x'}]}, [], None,
			{**good, 'schema': 2}, {**good, 'schema': True}, {**good, 'efi': 1}, {**good, 'secure_boot': 0}, {**good, 'pi_model': 5},
			{**good, 'backend': 'kde'}, {**good, 'backend': 'gnome'}, {**good, 'tier_source': 'guessed'}, {**good, 'effects_default': 'max'}, {**good, 'live_apps': 3},
			{**good, 'wifi': [{'bus': 'pci', 'vendor': '8086', 'device': '95a'}]}, {**good, 'wifi': [{'bus': 'pcie', 'vendor': '8086', 'device': '095a'}]}, {**good, 'wifi': [{'bus': 'pci', 'vendor': '8086', 'device': '095A'}]},
			{**good, 'wifi': ['pci']}, {**good, 'wifi': [{'bus': 'pci', 'vendor': 8086, 'device': '095a'}]}, {**good, 'wifi': ({'bus': 'pci', 'vendor': '8086', 'device': '095a'},)},
			{**good, 'cpu_model': 'Atom serial: 1234'}, {**good, 'distro_name': '52:54:00:12:34:56'}, {**good, 'cpu_model': '123e4567-e89b-12d3-a456-426614174000'},
			{**good, 'distro_version': '0123456789abcdef0123456789abcdef'}, {**good, 'pi_model': 'wlx52540012abcd'}, {**good, 'distro_name': '/home/someone'},
			{**good, 'distro_name': 'x' * 121}, {**good, 'cpu_model': 'a\nb'}, {**good, 'distro_name': 'a‮b'}, {**good, 'virt': 'KVM'}, {**good, 'display_manager': 'gdm 3'},
			{**good, 'efi_bits': 16}, {**good, 'mem_total_kb': -1}, {**good, 'gnome_version': -46},
		)
		for number, bad in enumerate(bads):
			with self.subTest(number=number):
				with self.assertRaises(ValueError):
					self.detect.check_record(bad)
		self.assertEqual(self.detect.check_record(good), good)

	def test_build_record_refuses_missing_facts(self):
		facts = self.facts('stick')
		del facts['cec']
		with self.assertRaises(ValueError):
			self.detect.build_record(facts)
		with self.assertRaises(ValueError):
			self.detect.build_record({**self.facts('stick'), 'mem_total_kb': '2G'})

	def test_detection_reads_nothing_outside_its_root(self):
		for name in [*EXPECTED, 'identifiers']:
			root, run = self.fixture_root(name)
			paths_read, commands_run, depth = [], [], [0]

			def watch(call, real):
				def wrapper(*args, **kwargs):
					path = args[0] if args else kwargs.get('path', kwargs.get('file', kwargs.get('pathname')))
					if depth[0] == 0 and isinstance(path, (str, bytes, os.PathLike)):
						paths_read.append((call, os.fsdecode(path)))
					depth[0] += 1 # The sandbox's own path checks inside the call are not detect.py's reads
					try:
						return real(*args, **kwargs)
					finally:
						depth[0] -= 1
				return wrapper

			def answer(argv):
				commands_run.append(tuple(argv))
				return run(argv)

			with contextlib.ExitStack() as stack:
				for module, call in TOUCHING:
					stack.enter_context(mock.patch.object(module, call, watch(call, getattr(module, call))))
				self.detect.detect(root, answer)

			self.assertGreater(len(paths_read), 8, name)
			self.assertTrue({'open', 'scandir', 'readlink'} <= {call for call, _ in paths_read}, name)
			for call, path in paths_read:
				folder, base = os.path.split(os.path.abspath(path))
				real         = os.path.join(os.path.realpath(folder), base) if call in NO_FOLLOW else os.path.realpath(path)
				self.assertTrue(Path(real).is_relative_to(self.root), f'{name}: {call} {path}')
			for argv in commands_run:
				self.assertIn(argv, self.detect.COMMANDS, name)


if __name__ == '__main__':
	unittest.main()
