# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# system/detect.py - detects the box and builds the platform record, with no serial numbers or addresses kept

import argparse
import json
import os
import re
import subprocess
import sys

from pathlib import Path
from typing  import Callable


SCHEMA      = 1
FULL_MEM_KB = 3670016 # 3.5 GB of MemTotal: the full tier, and a second live app
BIG_MEM_KB  = 7340032 # 7 GB: four live apps
GNOME_MIN   = 46      # Oldest GNOME Shell the full tier runs on
TEXT_LIMIT  = 120     # Longest text field
READ_LIMIT  = 65536   # Most bytes read of one file
EFIVAR      = 'sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c' # 4 bytes of attributes, then 1 when Secure Boot is on
DM_LINK     = 'etc/systemd/system/display-manager.service'
CEC_USB     = ('2548', ('1001', '1002')) # Pulse-Eight USB-CEC adapter: idVendor, idProduct
WIFI_BUSES  = {'PCI_ID': ('pci', ':'), 'PRODUCT': ('usb', '/'), 'SDIO_ID': ('sdio', ':')} # uevent key: (bus, separator)
HEX4        = re.compile(r'[0-9a-f]{4}')
VIRT        = re.compile(r'[a-z0-9-]{1,30}')
DM_NAME     = re.compile(r'[a-z0-9_.-]{1,40}')
GNOME       = re.compile(r'GNOME Shell (\d{1,4})(?!\d)')
NUMBER      = re.compile(r'[0-9]{1,15}')
CONTROL     = re.compile(r'[\x00-\x1f\x7f-\x9f]')
BIDI        = re.compile(r'[؜‎‏‪-‮⁦-⁩]')
MINIMAL_CPU = ('Atom', 'x5-Z8', 'Z37')                  # Bay Trail and Cherry Trail
REDUCED_CPU = re.compile(r'Core\(TM\) m[357]|Core m[357]') # Core m
LIGHT_CPU   = 'x5-Z8'                                    # Cherry Trail is always light
BACKENDS    = {'full': 'gnome', 'light': 'sway'}
DEMO_VM     = 'Without a passed-through GPU this VM is a demo box: watched in its console or a remote viewer, with minimal effects, USB passthrough for remotes where the host has it, and sound to the viewer'
SYNOLOGY    = 'Synology VMM, if this is one, is a demo box: emulated video only, 800x600 under UEFI, viewed in its web VNC console'
HYPER_V     = 'Hyper-V is a demo box: watched in its console or a remote viewer, with minimal effects, and no USB passthrough for Linux guests, so the phone remote drives it'
NO_GNOME    = 'Installing Ubuntu desktop, or Debian with GNOME, first gives the full tier on a box with 4 GB or more'
SYNO_VIRT   = ('kvm', 'qemu') # What Synology VMM looks like from inside, the record cannot tell it apart
CHOICES     = {'tier_source': ('detected', 'forced', 'kept'), 'effects_default': ('minimal', 'reduced', 'auto'), 'live_apps': (1, 2, 4), 'efi_bits': (32, 64, None)}
IDENTIFIERS = ( # Shapes no text field may hold: MAC address, UUID, interface named after a MAC, machine-id, serial number, home folder
	re.compile(r'(?i)\b([0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b'),
	re.compile(r'(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b'),
	re.compile(r'(?i)\bwlx[0-9a-f]{12}\b'),
	re.compile(r'(?i)\b[0-9a-f]{32}\b'),
	re.compile(r'(?i)\bserial\s*[:=]'),
	re.compile(r'/home/|/Users/'),
)
NONE        = type(None)
FIELDS      = { # The record: key: the types its value may have, compared exactly
	'schema'            : (int,),
	'arch'              : (str,),
	'virt'              : (str,),
	'mem_total_kb'      : (int,),
	'cpu_model'         : (str,),
	'pi_model'          : (str, NONE),
	'gnome_version'     : (int, NONE),
	'display_manager'   : (str, NONE),
	'distro_id'         : (str,),
	'distro_like'       : (str,),
	'distro_version'    : (str,),
	'distro_name'       : (str,),
	'disk_free_root_mb' : (int,),
	'disk_free_boot_mb' : (int,),
	'page_size'         : (int,),
	'efi'               : (bool,),
	'efi_bits'          : (int, NONE),
	'secure_boot'       : (bool, NONE),
	'wifi'              : (list,),
	'cec'               : (bool,),
	'tier'              : (str,),
	'tier_source'       : (str,),
	'backend'           : (str,),
	'effects_default'   : (str,),
	'live_apps'         : (int,),
}
DERIVED     = ('schema', 'tier', 'tier_source', 'backend', 'effects_default', 'live_apps') # Fields build_record() sets, the rest come from detect()
FACTS       = tuple(key for key in FIELDS if key not in DERIVED)
OS_RELEASE  = {'ID': 'distro_id', 'ID_LIKE': 'distro_like', 'VERSION_ID': 'distro_version', 'PRETTY_NAME': 'distro_name'}
COMMANDS    = ( # Every command detect() may run
	('uname', '-m'),
	('systemd-detect-virt', '--vm'),
	('gnome-shell', '--version'),
	('getconf', 'PAGESIZE'),
	('df', '-Pm', '/'),
	('df', '-Pm', '/boot'),
	('mokutil', '--sb-state'),
)


def run_quiet(argv: list[str]) -> str:
	'''
	Run a command and return what it printed, '' if it is missing or hangs

	:param argv: command and arguments
	'''

	try:
		return subprocess.run(argv, capture_output=True, text=True, errors='replace', timeout=5).stdout
	except (OSError, subprocess.TimeoutExpired):
		return ''


def clean(text: str, limit: int = TEXT_LIMIT) -> str:
	'''
	Return text as one short plain line: control characters become spaces, bidi controls go, runs of spaces become one

	:param text: text read from the box
	:param limit: most characters kept
	'''

	text = BIDI.sub('', CONTROL.sub(' ', text))

	return ' '.join(text.split())[:limit].rstrip()


def _read(root: Path, rel: str) -> bytes | None:
	'''
	Return the first READ_LIMIT bytes of a file under root, None if it cannot be read

	:param root: the box's /
	:param rel: path relative to root
	'''

	try:
		with open(root / rel, 'rb') as handle:
			return handle.read(READ_LIMIT)
	except OSError:
		return None


def _list(root: Path, rel: str) -> list[str] | None:
	'''
	Return the sorted names in a folder under root, None if it is not a folder

	:param root: the box's /
	:param rel: path relative to root
	'''

	try:
		with os.scandir(root / rel) as entries:
			return sorted(entry.name for entry in entries)
	except OSError:
		return None


def _link(root: Path, rel: str) -> str | None:
	'''
	Return where a symlink under root points, never following it, None if it is not a link

	:param root: the box's /
	:param rel: path relative to root
	'''

	try:
		return os.readlink(root / rel)
	except OSError:
		return None


def _text(data: bytes | str | None, limit: int = TEXT_LIMIT) -> str:
	'''
	Return data as clean text, '' when it holds anything shaped like an identifier

	:param data: bytes of a file, or text
	:param limit: most characters kept
	'''

	if isinstance(data, bytes):
		data = data.replace(b'\0', b'').decode('utf-8', 'replace')

	text = clean(data or '', limit)

	return '' if any(pattern.search(text) for pattern in IDENTIFIERS) else text


def _name(text: str, pattern: re.Pattern) -> str | None:
	'''
	Return text if it is a whole match of pattern and holds nothing shaped like an identifier, None if not

	:param text: a unit or virtualisation name read from the box
	:param pattern: the shape the name must have
	'''

	return text if pattern.fullmatch(text) and not any(shape.search(text) for shape in IDENTIFIERS) else None


def _number(text: str) -> int | None:
	'''
	Return text as a non-negative int, None if it is not one

	:param text: digits, spaces around them allowed
	'''

	text = text.strip()

	return int(text) if NUMBER.fullmatch(text) else None


def _free_mb(out: str) -> int:
	'''
	Return the Available column of df -Pm output, 0 when unreadable

	:param out: what df printed
	'''

	lines  = out.splitlines()
	fields = lines[1].split() if len(lines) > 1 else []

	return (_number(fields[-3]) or 0) if len(fields) >= 6 else 0 # From the right: the device may hold spaces, / and /boot do not


def _os_release(data: bytes | None) -> dict:
	'''
	Return the distribution fields of an os-release file, read as text and never run

	:param data: the file
	'''

	found = dict.fromkeys(OS_RELEASE.values(), '')

	for line in (data or b'').decode('utf-8', 'replace').splitlines():
		key, sep, value = line.partition('=')
		if sep and key.strip() in OS_RELEASE:
			value = value.strip()
			if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
				value = re.sub(r'\\(.)', r'\1', value[1:-1]) if value[0] == '"' else value[1:-1]
			found[OS_RELEASE[key.strip()]] = _text(value)

	return found


def _chip(uevent: bytes | None) -> dict | None:
	'''
	Return the bus and IDs of a Wi-Fi interface's device, None when its uevent names none

	:param uevent: the device's uevent file
	'''

	for line in (uevent or b'').decode('utf-8', 'replace').splitlines():
		key, _, value = line.partition('=')
		if key in WIFI_BUSES:
			bus, separator = WIFI_BUSES[key]
			parts          = [part.strip().lower().zfill(4) for part in value.split(separator)[:2]]
			if len(parts) == 2 and all(HEX4.fullmatch(part) for part in parts):
				return {'bus': bus, 'vendor': parts[0], 'device': parts[1]}

	return None


def _secure_boot(root: Path, run: Callable[[list[str]], str], efi: bool) -> bool | None:
	'''
	Return whether Secure Boot is on: the firmware's variable first, mokutil when it is missing, None when neither answers

	:param root: the box's /
	:param run: runs a command and returns what it printed
	:param efi: whether the box booted with EFI
	'''

	if not efi:
		return False

	variable = _read(root, EFIVAR)

	if variable is not None and len(variable) >= 5:
		return variable[4] == 1

	state = re.search(r'SecureBoot (enabled|disabled)', run(['mokutil', '--sb-state']) or '')

	return state.group(1) == 'enabled' if state else None


def _cec(root: Path) -> bool:
	'''
	Return whether the box has HDMI-CEC: a /dev/cec* device, or a Pulse-Eight USB adapter

	:param root: the box's /
	'''

	if any(name.startswith('cec') for name in _list(root, 'dev') or []):
		return True

	vendor, products = CEC_USB

	for name in _list(root, 'sys/bus/usb/devices') or []:
		found = [(_read(root, f'sys/bus/usb/devices/{name}/{key}') or b'').decode('ascii', 'replace').strip().lower() for key in ('idVendor', 'idProduct')]
		if found[0] == vendor and found[1] in products:
			return True

	return False


def detect(root: Path = Path('/'), run: Callable[[list[str]], str] = run_quiet) -> dict:
	'''
	Return the facts of the box: every field of the record but those build_record() sets. Reads only under root, runs only COMMANDS.

	:param root: the box's /, a fixture's folder in tests
	:param run: runs a command and returns what it printed, '' if it cannot
	'''

	root    = Path(root)
	meminfo = re.search(r'^MemTotal:\s*([0-9]{1,15}) kB', (_read(root, 'proc/meminfo') or b'').decode('ascii', 'replace'), re.M)
	cpu     = re.search(r'^model name\s*:(.*)$', (_read(root, 'proc/cpuinfo') or b'').decode('utf-8', 'replace'), re.M)
	pi      = _read(root, 'proc/device-tree/model')
	gnome   = GNOME.search(run(['gnome-shell', '--version']) or '')
	virt    = (run(['systemd-detect-virt', '--vm']) or '').strip()
	dm      = os.path.basename(_link(root, DM_LINK) or '').removesuffix('.service')
	efi     = _list(root, 'sys/firmware/efi') is not None
	bits    = _number((_read(root, 'sys/firmware/efi/fw_platform_size') or b'').decode('ascii', 'replace')) if efi else None
	wifi    = [_chip(_read(root, f'sys/class/net/{name}/device/uevent')) for name in _list(root, 'sys/class/net') or [] if _list(root, f'sys/class/net/{name}/wireless') is not None]

	return {
		'arch'              : _text(run(['uname', '-m']), 30),
		'virt'              : _name(virt, VIRT) or 'unknown',
		'mem_total_kb'      : int(meminfo.group(1)) if meminfo else 0,
		'cpu_model'         : _text(cpu.group(1)) if cpu else '',
		'pi_model'          : _text(pi) if pi is not None else None,
		'gnome_version'     : int(gnome.group(1)) if gnome else None,
		'display_manager'   : _name(dm, DM_NAME),
		**_os_release(_read(root, 'etc/os-release')),
		'disk_free_root_mb' : _free_mb(run(['df', '-Pm', '/']) or ''),
		'disk_free_boot_mb' : _free_mb(run(['df', '-Pm', '/boot']) or ''),
		'page_size'         : _number(run(['getconf', 'PAGESIZE']) or '') or 0,
		'efi'               : efi,
		'efi_bits'          : bits if bits in (32, 64) else None,
		'secure_boot'       : _secure_boot(root, run, efi),
		'wifi'              : [chip for chip in wifi if chip],
		'cec'               : _cec(root),
	}


def build_record(facts: dict, force: str | None = None, previous: dict | None = None) -> dict:
	'''
	Return the platform record: the facts, the tier and what follows from it, checked

	:param facts: what detect() found
	:param force: full or light, from --full or --light
	:param previous: the record an earlier run wrote, its tier is kept when it is valid
	'''

	if missing := [key for key in FACTS if key not in facts]:
		raise ValueError(f'facts missing: {", ".join(missing)}')
	if wrong := [key for key in FACTS if type(facts[key]) not in FIELDS[key]]:
		raise ValueError(f'facts of the wrong type: {", ".join(wrong)}')
	if force not in (None, *BACKENDS):
		raise ValueError(f'tier must be full or light, not {force!r}')

	cpu, mem = facts['cpu_model'], facts['mem_total_kb']

	try:
		kept = check_record(previous)['tier'] if previous is not None else None
	except ValueError:
		kept = None

	if force:
		tier, source = force, 'forced'
	elif kept:
		tier, source = kept, 'kept'
	else:
		gnome        = facts['gnome_version']
		full         = gnome is not None and gnome >= GNOME_MIN and mem >= FULL_MEM_KB and LIGHT_CPU not in cpu
		tier, source = ('full' if full else 'light'), 'detected'

	record = {
		'schema'          : SCHEMA,
		**{key: facts[key] for key in FACTS},
		'tier'            : tier,
		'tier_source'     : source,
		'backend'         : BACKENDS[tier],
		'effects_default' : 'minimal' if any(name in cpu for name in MINIMAL_CPU) else 'reduced' if REDUCED_CPU.search(cpu) else 'auto',
		'live_apps'       : 1 if mem < FULL_MEM_KB else 2 if mem < BIG_MEM_KB else 4,
	}

	return check_record({key: record[key] for key in FIELDS})


def check_record(record: object) -> dict:
	'''
	Return the record if it has exactly the fields, types and values of SCHEMA, raise ValueError if not

	:param record: what was read, of any type
	'''

	def refuse(why: str):
		raise ValueError(f'platform record: {why}')

	if type(record) is not dict:
		refuse('not an object')
	if set(record) != set(FIELDS):
		refuse('missing ' + ', '.join(sorted(set(FIELDS) - set(record))) + ' extra ' + ', '.join(sorted(map(str, set(record) - set(FIELDS)))))

	for key, types in FIELDS.items():
		value = record[key]
		if type(value) not in types:
			refuse(f'{key} is a {type(value).__name__}')
		if type(value) is int and value < 0:
			refuse(f'{key} is negative')
		if type(value) is str and (clean(value) != value or any(pattern.search(value) for pattern in IDENTIFIERS)):
			refuse(f'{key} is not short plain text without identifiers')
		if key in CHOICES and value not in CHOICES[key]:
			refuse(f'{key} is {value!r}')

	if record['schema'] != SCHEMA:
		refuse(f'schema {record["schema"]}, this is {SCHEMA}')
	if record['tier'] not in BACKENDS or record['backend'] != BACKENDS[record['tier']]:
		refuse(f'tier {record["tier"]!r} with backend {record["backend"]!r}')
	if not VIRT.fullmatch(record['virt']):
		refuse('virt is not a systemd-detect-virt name')
	if record['display_manager'] is not None and not DM_NAME.fullmatch(record['display_manager']):
		refuse('display_manager is not a unit name')

	for chip in record['wifi']:
		if type(chip) is not dict or set(chip) != {'bus', 'vendor', 'device'} or chip['bus'] not in ('pci', 'usb', 'sdio') or not all(type(chip[key]) is str and HEX4.fullmatch(chip[key]) for key in ('vendor', 'device')):
			refuse('a wifi entry is not {bus, vendor, device}')

	return record


def _dump_commands(run: Callable[[list[str]], str]) -> dict:
	'''
	Return what each of COMMANDS prints, without lines that hold an identifier and with df's device name made up

	:param run: runs a command and returns what it printed
	'''

	commands = {}

	for argv in COMMANDS:
		lines = []

		for line in (run(list(argv)) or '').splitlines()[:20]:
			fields = line.split()
			if argv[0] == 'df' and len(fields) >= 6 and not line.startswith('Filesystem'):
				line = ' '.join(['/dev/sda1', *fields[-5:]])
			if not any(pattern.search(line) for pattern in IDENTIFIERS):
				lines.append(clean(line, 200))

		commands[' '.join(argv)] = ''.join(line + '\n' for line in lines)

	return commands


def dump(root: Path = Path('/'), run: Callable[[list[str]], str] = run_quiet) -> dict:
	'''
	Return a test fixture of the box: only the lines detect() reads, interfaces and adapters renamed, no identifiers

	:param root: the box's /
	:param run: runs a command and returns what it printed
	'''

	root  = Path(root)
	files = {}
	dirs  = []
	links = {}

	if meminfo := re.search(r'^MemTotal:\s*([0-9]{1,15}) kB', (_read(root, 'proc/meminfo') or b'').decode('ascii', 'replace'), re.M):
		files['proc/meminfo'] = f'MemTotal:        {meminfo.group(1)} kB\n'

	if (cpu := re.search(r'^model name\s*:(.*)$', (_read(root, 'proc/cpuinfo') or b'').decode('utf-8', 'replace'), re.M)) and (model := _text(cpu.group(1))):
		files['proc/cpuinfo'] = f'model name\t: {model}\n'

	release = _os_release(_read(root, 'etc/os-release'))
	lines   = [f'{key}="' + release[field].replace('\\', '\\\\').replace('"', '\\"') + '"\n' for key, field in OS_RELEASE.items() if release[field]]

	if lines:
		files['etc/os-release'] = ''.join(lines)

	if (pi := _read(root, 'proc/device-tree/model')) is not None:
		text                            = _text(pi)
		files['proc/device-tree/model'] = 'hex:' + text.encode().hex() if text.startswith('hex:') else text

	if _list(root, 'sys/firmware/efi') is not None:
		dirs.append('sys/firmware/efi')
		if (bits := _number((_read(root, 'sys/firmware/efi/fw_platform_size') or b'').decode('ascii', 'replace'))) in (32, 64):
			files['sys/firmware/efi/fw_platform_size'] = f'{bits}\n'
		if (variable := _read(root, EFIVAR)) is not None and len(variable) >= 5:
			files[EFIVAR] = 'hex:' + variable[:5].hex()

	number = 0

	for name in _list(root, 'sys/class/net') or []:
		if _list(root, f'sys/class/net/{name}/wireless') is None:
			continue
		dirs.append(f'sys/class/net/wlan{number}/wireless')
		for line in (_read(root, f'sys/class/net/{name}/device/uevent') or b'').decode('utf-8', 'replace').splitlines():
			if _chip(line.encode()):
				files[f'sys/class/net/wlan{number}/device/uevent'] = line.strip() + '\n'
				break
		number += 1

	number           = 0
	vendor, products = CEC_USB

	if _list(root, 'sys/bus/usb/devices') is not None:
		dirs.append('sys/bus/usb/devices')

	for name in _list(root, 'sys/bus/usb/devices') or []:
		found = [(_read(root, f'sys/bus/usb/devices/{name}/{key}') or b'').decode('ascii', 'replace').strip().lower() for key in ('idVendor', 'idProduct')]
		if found[0] == vendor and found[1] in products:
			files[f'sys/bus/usb/devices/usb{number}/idVendor']  = found[0] + '\n'
			files[f'sys/bus/usb/devices/usb{number}/idProduct'] = found[1] + '\n'
			number += 1

	if (devices := _list(root, 'dev')) is not None:
		dirs.append('dev')
		for name in devices:
			if re.fullmatch(r'cec[0-9]{1,3}', name):
				files[f'dev/{name}'] = ''

	if dm := _name(os.path.basename(_link(root, DM_LINK) or '').removesuffix('.service'), DM_NAME):
		links[DM_LINK] = f'/usr/lib/systemd/system/{dm}.service'

	return {'files': files, 'dirs': sorted(dirs), 'links': links, 'commands': _dump_commands(run)}


def summary(record: dict) -> list[str]:
	'''
	Return the lines that tell what was found, which tier was picked, and the notes for demo boxes and boxes without GNOME

	:param record: a checked platform record
	'''

	cpu   = record['cpu_model'] or record['pi_model'] or record['arch']
	gnome = f'GNOME {record["gnome_version"]}' if record['gnome_version'] is not None else 'no GNOME'
	virt  = f', {record["virt"]} VM' if record['virt'] not in ('none', 'unknown') else ''
	lines = [f'{cpu}, {record["mem_total_kb"] / 1048576:.1f} GB, {record["distro_name"]}, {gnome}{virt} → {record["tier"]} tier']

	if record['tier_source'] == 'forced':
		lines.append(f'chosen with --{record["tier"]}')
	elif record['tier_source'] == 'kept':
		lines.append('kept from the last install; --full or --light changes it')

	if record['virt'] == 'microsoft':
		lines.append(HYPER_V)
	elif record['virt'] not in ('none', 'unknown'):
		lines.append(DEMO_VM)
		if record['virt'] in SYNO_VIRT:
			lines.append(SYNOLOGY)

	if record['tier'] == 'light' and record['gnome_version'] is None:
		lines.append(NO_GNOME)

	return lines


def _load(path: str) -> dict:
	'''
	Return the checked record in a file, raise ValueError if it cannot be read or fails check_record()

	:param path: record file
	'''

	try:
		with open(path, encoding='utf-8') as handle:
			return check_record(json.load(handle))
	except OSError as error:
		raise ValueError(f'{path}: {error.strerror}') from None


def _plain(value: object) -> str:
	'''
	Return a record value as get prints it

	:param value: a value of the record
	'''

	if value is None:
		return ''
	if isinstance(value, bool):
		return 'true' if value else 'false'
	if isinstance(value, list):
		return json.dumps(value, sort_keys=True)

	return str(value)


def main(argv: list[str]) -> int:
	'''
	Run the command line and return the exit code: 0 done, 2 for a wrong argument, key or record file, 1 if a file cannot be written

	:param argv: arguments after the program name
	'''

	parser = argparse.ArgumentParser(prog='detect.py', description='Detect the box and print its platform record')
	modes  = parser.add_subparsers(dest='mode', required=True)

	record_parser = modes.add_parser('record', help='print the record as JSON')
	record_parser.add_argument('--root', default='/', help="the box's /")
	record_parser.add_argument('--force', choices=list(BACKENDS), help='choose the tier')
	record_parser.add_argument('--previous', help='the record an earlier run wrote')
	get_parser = modes.add_parser('get', help='print one value of a record file')
	get_parser.add_argument('file')
	get_parser.add_argument('key')
	summary_parser = modes.add_parser('summary', help='print what a record file says')
	summary_parser.add_argument('file')
	dump_parser = modes.add_parser('dump', help='write an anonymised test fixture of this box')
	dump_parser.add_argument('--root', default='/', help="the box's /")
	dump_parser.add_argument('out')

	try:
		args = parser.parse_args(argv)
	except SystemExit as stop:
		return stop.code if isinstance(stop.code, int) else 2

	try:
		if args.mode == 'record':
			try:
				previous = _load(args.previous) if args.previous else None
			except ValueError:
				previous = None
			print(json.dumps(build_record(detect(Path(args.root)), args.force, previous), indent='\t', sort_keys=True))
		elif args.mode == 'get':
			record = _load(args.file)
			if args.key not in record:
				raise ValueError(f'no such key: {args.key}')
			print(_plain(record[args.key]))
		elif args.mode == 'summary':
			print('\n'.join(summary(_load(args.file))))
		else:
			with open(args.out, 'w', encoding='utf-8') as handle:
				handle.write(json.dumps(dump(Path(args.root)), indent='\t', sort_keys=True) + '\n')
	except ValueError as error: # json.JSONDecodeError is one
		print(f'detect.py: {error}', file=sys.stderr)
		return 2
	except OSError as error:
		print(f'detect.py: {error.filename}: {error.strerror}', file=sys.stderr)
		return 1

	return 0


if __name__ == '__main__':
	sys.exit(main(sys.argv[1:]))
