# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/vm/check.py - helpers of tests/vm/run.sh: checks the box record on the host, answers the installer's questions and lists the paths it may touch in the VM

import argparse
import codecs
import glob
import hashlib
import importlib.util
import json
import os
import select
import signal
import stat
import subprocess
import sys
import time

from pathlib import Path

DETECT    = Path(__file__).resolve().parent.parent.parent / 'system/detect.py'
PROMPTS   = (' [Y/n] ', ' [y/N] ') # How install.sh and the driver script end a question
QUESTIONS = { # Every question the installer and the driver script ask, and the harness's answer, None for the one --drivers decides
	'Go ahead?'                                                                                                          : 'y',
	'Install RetroArch and its cores for the retro consoles?'                                                            : 'n', # Never: nothing comes from Flathub
	'Make this PC act like a TV: log in by itself, no lock screen, no sleep, no blank screen, no notification popups?'  : 'n',
	'Install drivers for Xbox One and One S controllers (USB, wireless dongle, Bluetooth)?'                             : None,
	'Also remove the Secure Boot key the drivers used? Other drivers signed with it stop loading.'                      : 'n',
}
TOUCHED   = ( # The fixed list of what the installer and the driver script may write, ~ is the TV user's home. Nothing else is compared: a fresh cloud VM changes /etc by itself
	'/usr/local/lib/acidtv',
	'/etc/systemd/system/acidtv-remote.service',
	'/etc/systemd/system/multi-user.target.wants/acidtv-remote.service',
	'/etc/systemd/system/backkey.service',
	'/etc/firefox',
	'/etc/gdm3/custom.conf',
	'/etc/gdm3/daemon.conf',
	'/etc/modprobe.d/xone-blacklist.conf',
	'/etc/modprobe.d/xpadneo.conf',
	'/etc/udev/rules.d/60-xpadneo.rules',
	'/etc/udev/rules.d/70-xpadneo-disable-hidraw.rules',
	'/lib/firmware/xone_dongle_*',
	'/usr/src/xone-*',
	'/usr/src/hid-xpadneo-*',
	'/var/lib/dkms',
	'~/.config/systemd/user',
	'~/.config/autostart/acidtv.desktop',
	'~/.local/share/applications/acidtv.desktop',
	'~/.local/share/gnome-shell/extensions',
	'~/.local/share/flatpak',
	'~/.config/mpv',
	'~/.config/dconf',
	'~/.var/app/org.libretro.RetroArch',
	'~/Games',
	'~/acidtv/.env',
	'~/acidtv/config.json',
)


def load_detect():
	'''Import system/detect.py of this repository, without writing a __pycache__ into it'''

	sys.dont_write_bytecode = True
	spec   = importlib.util.spec_from_file_location('detect', DETECT)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)

	return module


def check_record(path: str, tier: str, virt: str, efi: bool, forbid: list[str]) -> list[str]:
	'''
	Return what is wrong with the record the installer wrote in the VM, an empty list when nothing is

	:param path: the record, fetched from the VM
	:param tier: the tier the VM must get
	:param virt: what systemd-detect-virt must have said
	:param efi: whether the VM booted with EFI
	:param forbid: the VM's MAC addresses and machine-id, none may appear in it
	'''

	detect = load_detect()

	try:
		text   = Path(path).read_text(encoding='utf-8')
		record = json.loads(text)
	except (OSError, ValueError) as error:
		return [f'cannot read the record: {error}']

	if type(record) is not dict:
		return ['the record is not an object']

	problems = []

	if set(record) != set(detect.FIELDS):
		problems.append('its keys are not detect.FIELDS: ' + ', '.join(sorted(set(record) ^ set(detect.FIELDS))))

	try:
		detect.check_record(record)
	except ValueError as error:
		problems.append(str(error))

	for key, wanted in (('tier', tier), ('virt', virt), ('efi', efi)):
		if record.get(key) != wanted:
			problems.append(f'{key} is {record.get(key)!r}, not {wanted!r}')

	for value in filter(None, (value.strip().lower() for value in forbid)):
		if value in text.lower():
			keys = [key for key in sorted(record) if value in json.dumps(record[key]).lower()]
			problems.append('it holds an address or machine-id of the VM, in ' + (', '.join(keys) or 'its text')) # The value itself is not printed again

	return problems


def answer(command: list[str], drivers: bool, timeout: float) -> int:
	'''
	Run the installer, answer each of its questions by its text, and return its exit status. An unknown question or a run past timeout stops it and returns 1

	:param command: the installer and its arguments
	:param drivers: answer yes to the Xbox drivers question
	:param timeout: seconds the whole run may take
	'''

	answers  = {**QUESTIONS, 'Install drivers for Xbox One and One S controllers (USB, wireless dongle, Bluetooth)?': 'y' if drivers else 'n'}
	process  = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
	decoder  = codecs.getincrementaldecoder('utf-8')(errors='replace')
	deadline = time.monotonic() + timeout
	line     = '' # What was printed since the last newline or answer
	problem  = ''

	while not problem:
		left = deadline - time.monotonic()

		if left <= 0:
			problem = f'still running after {timeout:g} seconds'
			break

		if not select.select([process.stdout], [], [], min(left, 1))[0]:
			if process.poll() is not None: # Gone, though something it started may still hold its output open
				break
			continue

		data = os.read(process.stdout.fileno(), 4096)

		if not data:
			break

		sys.stdout.buffer.write(data)
		sys.stdout.flush()
		line = (line + decoder.decode(data)).rsplit('\n', 1)[-1]

		if line.endswith(PROMPTS):
			question = line[:-len(' [Y/n] ')].strip()

			if answers.get(question) is None:
				problem = f'unknown question: {question}'
				break

			print(answers[question], flush=True)
			line = ''

			try:
				process.stdin.write(answers[question].encode() + b'\n')
				process.stdin.flush()
			except BrokenPipeError: # It stopped reading, its status tells why
				pass

	if problem:
		print(f'\n{problem}', flush=True)
		stop(process)
		return 1

	try:
		process.stdin.close()
	except BrokenPipeError:
		pass

	status = process.wait()

	if status:
		print(f'{" ".join(command)} exited with status {status}', flush=True)

	return status


def stop(process: subprocess.Popen):
	'''
	Stop the installer and what it started, its own process group: TERM, then KILL after 10 seconds

	:param process: the installer
	'''

	for sig in (signal.SIGTERM, signal.SIGKILL):
		try:
			os.killpg(process.pid, sig)
		except ProcessLookupError:
			break

		try:
			process.wait(timeout=10)
			break
		except subprocess.TimeoutExpired:
			pass

	process.wait()


def describe(path: str) -> str:
	'''
	One line about a path: its kind, owner, mode, size, modification time, and the SHA-256 of a file or target of a link

	:param path: what is described
	'''

	try:
		info = os.lstat(path)
	except FileNotFoundError:
		return f'{path} missing'
	except OSError as error:
		return f'{path} unreadable {error.strerror}'

	line = f'{path} {stat.filemode(info.st_mode)} {info.st_uid}:{info.st_gid} {info.st_size} {info.st_mtime_ns}'

	if stat.S_ISLNK(info.st_mode):
		return f'{line} -> {os.readlink(path)}'

	if stat.S_ISREG(info.st_mode):
		try:
			with open(path, 'rb') as handle:
				return f'{line} {hashlib.file_digest(handle, "sha256").hexdigest()}'
		except OSError as error:
			return f'{line} unreadable {error.strerror}'

	return line


def snapshot(root: str, home: str) -> list[str]:
	'''
	Describe every path of TOUCHED and everything under it, sorted, so two snapshots are equal only if nothing in them changed

	:param root: the box's /
	:param home: the TV user's home folder, as the box sees it
	'''

	root  = root.rstrip('/')
	lines = []

	for pattern in TOUCHED:
		pattern = home.rstrip('/') + pattern[1:] if pattern.startswith('~/') else pattern
		found   = sorted(glob.glob(glob.escape(root) + pattern)) if '*' in pattern else [root + pattern]

		if not found:
			lines.append(f'{pattern} none')

		for top in found:
			lines.append(describe(top).removeprefix(root))

			if os.path.isdir(top) and not os.path.islink(top):
				for folder, dirs, files in os.walk(top):
					dirs.sort()
					for name in sorted(dirs + files):
						lines.append(describe(os.path.join(folder, name)).removeprefix(root))

	return lines


def main(argv: list[str]) -> int:
	'''
	Run the command line, return the exit status

	:param argv: arguments after the program name
	'''

	parser = argparse.ArgumentParser(prog='check.py', description='Helpers of tests/vm/run.sh')
	modes  = parser.add_subparsers(dest='mode', required=True)

	record_parser = modes.add_parser('record', help='check the record fetched from the VM, print PASS record or FAIL record')
	record_parser.add_argument('file')
	record_parser.add_argument('--tier', required=True, choices=('full', 'light'))
	record_parser.add_argument('--virt', required=True)
	record_parser.add_argument('--efi', required=True, choices=('yes', 'no'))
	record_parser.add_argument('--forbid', action='append', default=[], help='a value the record must not hold, may be repeated')

	answer_parser = modes.add_parser('answer', help='run the installer and answer its questions by their text')
	answer_parser.add_argument('--drivers', action='store_true', help='answer yes to the Xbox drivers')
	answer_parser.add_argument('--timeout', type=float, default=3600, help='seconds the run may take')
	answer_parser.add_argument('command', nargs=argparse.REMAINDER)

	snapshot_parser = modes.add_parser('snapshot', help='describe the paths the installer may touch')
	snapshot_parser.add_argument('--root', default='/', help="the box's /")
	snapshot_parser.add_argument('--home', required=True, help="the TV user's home folder")

	args = parser.parse_args(argv)

	if args.mode == 'record':
		problems = check_record(args.file, args.tier, args.virt, args.efi == 'yes', args.forbid)
		print(f'FAIL record: {"; ".join(problems)}' if problems else 'PASS record')
		return 1 if problems else 0

	if args.mode == 'answer':
		command = args.command[1:] if args.command[:1] == ['--'] else args.command
		if not command:
			parser.error('answer needs -- COMMAND')
		return answer(command, args.drivers, args.timeout)

	print('\n'.join(snapshot(args.root, args.home)))

	return 0


if __name__ == '__main__':
	sys.exit(main(sys.argv[1:]))
