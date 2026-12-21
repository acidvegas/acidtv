# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# system/detect.py - detects the box and builds the platform record, with no serial numbers or addresses kept

import os
import re
import subprocess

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
