# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_installer.py - install.sh run against hand-written boxes, with every command it reaches faked

import json
import shutil
import unittest

from pathlib import Path

from sandbox import FIXTURES, LOG_CALL, SandboxedTestCase


RECORD = '/usr/local/lib/acidtv/platform.json'
EFIVAR = 'sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c' # The EFI global-variable GUID is the same on every box
COPIED = ('install.sh', 'system', 'gnome', '.env.example', 'config.example.json')
SYSTEM = ('sudo', 'apt-get', 'systemctl', 'flatpak', 'snap') # Commands that change the machine
STATE  = '/usr/local/lib/acidtv/xbox-drivers.json'
DRIVER = f'''#!/bin/sh
{LOG_CALL}
[ -t 0 ] && echo 'driver step: stdin is a terminal'
[ -z "${{FAKE_DRIVERS_SAY:-}}" ] || echo "$FAKE_DRIVERS_SAY"
exit "${{FAKE_DRIVERS_EXIT:-0}}"
''' # Stands in for system/xbox-drivers.sh in every run, so no installer test reaches the real one


def answers(go: bool | None, retroarch: bool | None, tv: bool | None, drivers: bool | None) -> str:
	'''
	Return the stdin lines that answer the installer's questions in the order it asks them, on a box with GNOME, which is asked the TV question

	:param go: Go ahead?
	:param retroarch: install RetroArch
	:param tv: act like a TV
	:param drivers: install the Xbox controller drivers
	'''

	return ''.join({True: 'y\n', False: 'n\n', None: '\n'}[answer] for answer in (go, retroarch, tv, drivers)) # None is a bare Enter


class InstallerTests(SandboxedTestCase):
	'''install.sh: its flags, detection first, the summary, the Pi rule, the record, the driver step and what didn't install'''

	def setUp(self):
		super().setUp()
		self.previous = None # Text of a record an earlier install left, see put_record()
		self.state    = None # Text of the driver state file an earlier install left, see put_state()

	def installer(self, *args: str, fixture: str = 'stick', input: str | None = None, tty: bool = False, without: tuple[str, ...] = (), folder: Path | None = None, **env: str):
		'''
		Copy the installer into home/acidtv, build a box and run install.sh on it, return the ScriptResult

		A command the fixture answers with nothing is left off the PATH, as on a box without it: no GNOME means no gnome-shell.

		:param args: its arguments
		:param fixture: the box, a name in tests/fixtures/platform
		:param input: what it reads on stdin
		:param tty: give it a terminal on stdin
		:param without: more commands left off its PATH
		:param folder: run it from this folder instead of home/acidtv
		:param env: variables added to its environment
		'''

		repo = self.copy_repo(*COPIED)
		(repo / 'system/xbox-drivers.sh').write_text(DRIVER)

		if folder is not None:
			shutil.move(repo, folder)
			repo = folder

		root, _ = self.fixture_root(fixture)
		missing = [line.split()[0] for line, out in json.loads((FIXTURES / f'{fixture}.json').read_text())['commands'].items() if not out]

		if self.previous is not None:
			(root / RECORD.lstrip('/')).parent.mkdir(parents=True, exist_ok=True)
			(root / RECORD.lstrip('/')).write_text(self.previous)
		if self.state is not None:
			(root / STATE.lstrip('/')).parent.mkdir(parents=True, exist_ok=True)
			(root / STATE.lstrip('/')).write_text(self.state)

		return self.run_script(repo / 'install.sh', *args, env={'ACIDTV_ROOT': str(root), **env}, input=input, tty=tty, without=(*without, *missing))

	def put_record(self, name: str):
		'''
		Leave the record of a fixture where an earlier install writes it, for every later installer() run

		:param name: fixture name
		'''

		self.previous = json.dumps(self.record_for(name))

	def put_state(self):
		'''Leave the driver state file an earlier install with the drivers writes, for every later installer() run'''

		self.state = json.dumps({'xone': {'owned': True, 'version': '0.5.8', 'firmware': True}, 'xpadneo': {'owned': True, 'version': 'v0.10.5'}, 'cert': '', 'enrolled_by_us': False})

	@staticmethod
	def driver_calls(result) -> list[list[str]]:
		'''
		Return the calls of system/xbox-drivers.sh in a run, each its name and arguments

		:param result: ScriptResult of installer()
		'''

		return [call for call in result.calls if call[0] == 'xbox-drivers.sh']

	def recorded(self, *args: str) -> tuple[str, str]:
		'''
		Run the installer on the stick and return the (tier, tier_source) of the record it writes

		:param args: its arguments
		'''

		result = self.installer(*args)
		self.assertEqual(result.returncode, 0, result.stderr)
		record = json.loads(result.saved(RECORD))

		return record['tier'], record['tier_source']

	def test_unknown_or_conflicting_flags_print_usage(self):
		for args in (['--nope'], ['--full', '--light'], ['--dump', 'x'], ['--detect-only', '--dump'], ['--remove-drivers', '--xbox-drivers'], ['--remove-drivers', '--detect-only']):
			result = self.installer(*args)
			self.assertEqual(result.returncode, 2, args)
			self.assertIn('usage: install.sh', result.stderr.lower(), args)
			self.assertEqual(result.calls, [], args)
			self.assertEqual(result.stdout, '', args)

	def test_detect_only_prints_and_changes_nothing(self):
		result = self.installer('--detect-only')
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn('→ light tier', result.stdout)
		self.assertEqual(json.loads(result.stdout[result.stdout.index('{'):])['tier'], 'light')
		self.assertEqual([c for c in result.calls if c[0] in SYSTEM], [])
		self.assertFalse((self.home / 'acidtv/.env').exists())
		self.assertFalse((self.home / 'acidtv/config.json').exists())
		self.assertEqual(list(result.out.iterdir()), [])

	def test_detect_only_works_outside_home_acidtv(self):
		elsewhere = self.tmp / 'elsewhere'
		result    = self.installer('--detect-only', folder=elsewhere)
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertNotIn('Clone the repo', result.stdout)
		self.assertEqual(json.loads(result.stdout[result.stdout.index('{'):])['tier'], 'light')
		refused = self.installer('--yes', folder=self.tmp / 'elsewhere2')
		self.assertEqual(refused.returncode, 1) # A real install still wants ~/acidtv, as upstream's does
		self.assertIn('Clone the repo to', refused.stdout)
		self.assertEqual(refused.calls, [])

	def test_dump_writes_an_anonymised_fixture(self):
		out = self.tmp / 'box.json'
		self.assertEqual(self.installer('--detect-only', '--dump', str(out), fixture='identifiers').returncode, 0)
		self.assertEqual(set(json.loads(out.read_text())), {'files', 'dirs', 'links', 'commands'})
		self.assertNoIdentifiers(out.read_text().replace(EFIVAR, 'efivar'))

	def test_dump_path_is_relative_to_where_it_was_run(self):
		result = self.installer('--detect-only', '--dump', 'box.json') # run_script runs it from the temp folder
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertEqual(set(json.loads((self.tmp / 'box.json').read_text())), {'files', 'dirs', 'links', 'commands'})

	def test_summary_comes_before_any_sudo_and_lists_each_sudo_step(self):
		out = self.installer('--yes').stdout
		self.assertLess(out.index('This box:'), out.index('Steps that need sudo'))
		self.assertLess(out.index('Steps that need sudo'), out.index('@@SUDO@@'))
		for step in ('packages', 'uBlock Origin', 'remote helper', 'record this box', 'Xbox controller drivers'):
			self.assertIn(step, out[:out.index('@@SUDO@@')])

	def summary(self, *args: str) -> str:
		'''
		Run the installer and return its list of steps that need sudo

		:param args: its arguments
		'''

		out = self.installer(*args).stdout

		return out[out.index('Steps that need sudo'):out.index('@@SUDO@@')]

	def test_summary_says_the_drivers_install_without_asking_under_xbox_drivers(self):
		self.assertIn('install the Xbox controller drivers, only if you say yes', self.summary('--yes'))
		summary = self.summary('--yes', '--xbox-drivers')
		self.assertIn('install the Xbox controller drivers, without asking', summary)
		self.assertNotIn('only if you say yes', summary)

	def test_summary_lists_the_secure_boot_key_step_on_a_rerun(self):
		self.assertNotIn('Secure Boot key', self.summary('--yes'))
		self.put_state()
		self.assertIn('check the Secure Boot key for the Xbox drivers', self.summary('--yes'))

	def test_automatic_login_is_listed_only_with_gnome(self):
		self.assertIn('automatic login', self.installer('--yes', fixture='optiplex').stdout)
		self.assertNotIn('automatic login', self.installer('--yes', fixture='stick').stdout)

	def test_record_is_written_root_owned_with_the_helper(self):
		result = self.installer('--yes')
		self.assertEqual(result.returncode, 0, result.stderr)
		call = next(c for c in result.calls if c[:2] == ['sudo', 'install'] and c[-1] == RECORD)
		self.assertEqual(call[2:], ['-D', '-o', 'root', '-g', 'root', '-m', '644', '/dev/stdin', RECORD]) # Read from the user's shell, root never opens the user's temp path
		self.assertEqual(json.loads(result.saved(RECORD))['tier'], 'light')
		helper = next(n for n, c in enumerate(result.calls) if c[:2] == ['sudo', 'install'] and c[-1] == '/usr/local/lib/acidtv/remote.py')
		self.assertEqual(result.calls[helper + 1], call) # Right beside the remote helper

	def test_rerun_keeps_the_tier_unless_forced(self):
		self.put_record('optiplex')
		self.assertEqual(self.recorded('--yes'), ('full', 'kept'))
		self.assertEqual(self.recorded('--yes', '--light'), ('light', 'forced'))

	def test_forcing_the_tier_prints_a_warning(self):
		forced = self.installer('--detect-only', '--light', fixture='optiplex').stdout
		self.assertIn('Warning: --light', forced)
		self.assertLess(forced.index('Warning:'), forced.index('{'))
		self.assertNotIn('Warning', self.installer('--detect-only', fixture='optiplex').stdout)

	def test_os_release_text_is_never_run(self):
		result = self.installer('--yes', fixture='identifiers')
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn('$(reboot)', result.stdout) # Shown as text, running it would be a sandbox violation

	def test_raspberry_pi_below_4_gb_stops_without_light(self):
		result = self.installer('--yes', fixture='pi3')
		self.assertEqual(result.returncode, 1)
		self.assertIn('Raspberry Pi', result.stdout)
		self.assertNotIn('@@SUDO@@', result.stdout)
		light = self.installer('--yes', '--light', fixture='pi3')
		self.assertEqual(light.returncode, 0, light.stderr)
		self.assertIn('Raspberry Pi is untested until its own release', light.stdout)
		self.assertIn('@@SUDO@@', light.stdout)

	def test_missing_python_is_installed_before_anything_else(self):
		result = self.installer('--yes', without=('python3',))
		self.assertEqual(result.calls[0][:5], ['sudo', 'apt-get', 'install', '-y', 'python3'])
		self.assertIn('python3 is needed', result.stdout)
		self.assertEqual(result.returncode, 1) # The fake apt-get installs nothing, so it stops

	def test_detect_only_never_installs_python(self):
		result = self.installer('--detect-only', without=('python3',))
		self.assertEqual(result.returncode, 1)
		self.assertEqual(result.calls, [])
		self.assertIn('--detect-only needs python3', result.stdout)
		self.assertEqual(list(result.out.iterdir()), [])

	def test_summary_shows_the_demo_box_and_gnome_notes(self):
		for args in (('--detect-only',), ('--yes',)):
			vm = self.installer(*args, fixture='vm-demo').stdout
			self.assertIn('demo box', vm)
			self.assertIn('800x600', vm)
			self.assertIn('no USB passthrough for Linux guests', self.installer(*args, fixture='hyperv').stdout)
			netinst = self.installer(*args, fixture='optiplex-netinst').stdout
			self.assertIn('Debian with GNOME', netinst)
			self.assertLess(netinst.index('Debian with GNOME'), netinst.index('{' if args == ('--detect-only',) else 'Steps that need sudo'))
			full = self.installer(*args, fixture='optiplex').stdout
			self.assertNotIn('demo box', full)
			self.assertNotIn('Debian with GNOME', full)

	def test_saying_no_changes_nothing(self):
		result = self.installer(input='n\n')
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn('Go ahead?', result.stdout)
		self.assertEqual([c for c in result.calls if c[0] in SYSTEM], [])
		self.assertFalse((self.home / 'acidtv/.env').exists())

	def test_upstream_package_choices_are_unchanged(self):
		debian = self.installer('--yes', fixture='stick').calls
		self.assertTrue(any(c[:4] == ['sudo', 'apt-get', 'install', '-y'] and 'firefox-esr' in c for c in debian))
		self.assertNotIn(['sudo', 'snap', 'install', 'firefox'], debian)
		ubuntu = self.installer('--yes', fixture='optiplex').calls
		self.assertIn(['sudo', 'snap', 'install', 'firefox'], ubuntu)
		self.assertFalse(any('firefox-esr' in c for c in ubuntu))

	def test_notes_come_before_the_question(self):
		out = self.installer(input=answers(go=True, retroarch=False, tv=False, drivers=False), fixture='optiplex').stdout
		for note in ('xpad-noone', 'mt76x2u', 'model 1537'):
			self.assertLess(out.index(note), out.index('Install drivers for Xbox'))
		self.assertLess(out.index('Installing the remote helper'), out.index('xpad-noone'))
		self.assertLess(out.index('Install drivers for Xbox'), out.index('Done'))

	def test_the_question_defaults_to_no(self):
		result = self.installer(input=answers(go=True, retroarch=False, tv=False, drivers=None), fixture='optiplex')
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn('Install drivers for Xbox One and One S controllers (USB, wireless dongle, Bluetooth)? [y/N]', result.stdout)
		self.assertEqual(self.driver_calls(result), [])

	def test_saying_yes_installs_the_drivers_on_the_terminal_and_asks_for_a_restart(self):
		result = self.installer(input=answers(go=True, retroarch=False, tv=False, drivers=True), fixture='optiplex', tty=True)
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertEqual([call[:2] for call in self.driver_calls(result)], [['xbox-drivers.sh', 'install']])
		self.assertIn('driver step: stdin is a terminal', result.stdout) # mokutil asks for its password there
		self.assertIn('Restart', result.stdout[result.stdout.index('Install drivers for Xbox'):])
		self.assertNotIn("Didn't install:", result.stdout)

	def test_yes_never_installs_drivers(self):
		result = self.installer('--yes')
		self.assertEqual(self.driver_calls(result), [])
		self.assertIn('Xbox controller drivers: skipped, add --xbox-drivers to install them', result.stdout)
		self.assertNotIn('Install drivers for Xbox', result.stdout) # --yes does not answer the question

	def test_xbox_drivers_flag_installs_unattended_with_the_facts(self):
		result = self.installer('--yes', '--xbox-drivers', fixture='optiplex')
		self.assertNotIn('Install drivers for Xbox', result.stdout)
		call = self.driver_calls(result)[0]
		self.assertEqual(call[:2], ['xbox-drivers.sh', 'install'])
		for pair in (['--virt', 'none'], ['--secure-boot', 'yes'], ['--distro', 'ubuntu debian']):
			self.assertIn(pair, [call[i:i + 2] for i in range(len(call))])
		self.assertIn('--free-mb', call)
		self.assertRegex(call[call.index('--free-mb') + 1], r'^[0-9]+$')

	def test_driver_failure_never_stops_the_install(self):
		out = self.installer('--yes', '--xbox-drivers', FAKE_DRIVERS_EXIT='1')
		self.assertEqual(out.returncode, 0)
		self.assertGreater(out.stdout.index("Didn't install:"), out.stdout.index('Done'))
		self.assertIn('Xbox controller drivers', out.stdout[out.stdout.index("Didn't install:"):])
		self.assertNotIn('Restart', out.stdout[out.stdout.index('xpad-noone'):out.stdout.index('Done')])

	def test_a_driver_left_alone_is_not_a_failure(self):
		result = self.installer('--yes', '--xbox-drivers', FAKE_DRIVERS_SAY='  xpadneo is already installed, not by ACID TV, leaving it alone')
		self.assertEqual(result.returncode, 0, result.stderr)
		self.assertIn('leaving it alone', result.stdout)
		self.assertNotIn("Didn't install:", result.stdout)

	def test_failed_core_downloads_are_listed_at_the_end(self):
		self.shell_fake('curl', 'exit 22')
		result = self.installer('--yes')
		self.assertEqual(result.returncode, 0, result.stderr)
		listed = result.stdout[result.stdout.index("Didn't install:"):]
		for core in ('nestopia', 'ppsspp'):
			self.assertIn(core, listed)

	def test_rerun_offers_the_key_when_drivers_are_installed(self):
		self.put_state()
		self.assertEqual(self.driver_calls(self.installer('--yes'))[0][:2], ['xbox-drivers.sh', 'key'])
		key = self.driver_calls(self.installer('--yes', fixture='optiplex'))[0]
		self.assertEqual(key, ['xbox-drivers.sh', 'key', '--virt', 'none', '--secure-boot', 'yes'])
		self.assertEqual([call[1] for call in self.driver_calls(self.installer('--yes', '--xbox-drivers'))], ['install']) # The install offers the key itself
		failed = self.installer('--yes', FAKE_DRIVERS_EXIT='1')
		self.assertEqual(failed.returncode, 0, failed.stderr)
		self.assertIn('Secure Boot key', failed.stdout[failed.stdout.index("Didn't install:"):])

	def test_remove_drivers_runs_only_the_removal(self):
		result = self.installer('--remove-drivers')
		self.assertEqual([c[:2] for c in result.calls], [['xbox-drivers.sh', 'remove']])
		self.assertNotIn('Steps that need sudo', result.stdout)
		self.assertNotIn('This box:', result.stdout)
		self.assertEqual(self.installer('--remove-drivers', FAKE_DRIVERS_EXIT='3').returncode, 3)


if __name__ == '__main__':
	unittest.main()
