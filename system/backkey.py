#!/usr/bin/env python3
# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# backkey.py

import fcntl
import json
import logging
import os
import re
import select
import signal
import socket
import stat
import struct
import sys
import time

from pathlib import Path


EVENT       = struct.Struct('llHHi')        # struct input_event: time, type, code, value
SETUP       = struct.Struct('80sHHHHi256i') # struct uinput_user_dev: name, id, ff_effects_max, abs ranges
EV_SYN      = 0x00
EV_KEY      = 0x01
BTN_RIGHT   = 0x111                         # BACK on a typical air mouse, used until the remote is set up
KEY_ESC     = 1
KEY_F1      = 59
KEY_LEFTALT = 56
KEY_LEFT    = 105
KEY_Q       = 16
KEY_HOME    = 172                         # KEY_HOMEPAGE, the HOME button on a typical air mouse
UI_CREATE   = 0x5501
UI_EVBIT    = 0x40045564
UI_KEYBIT   = 0x40045565
CONFIRM     = 3                           # Seconds a second BACK press has to quit a game
HOLD        = 1.5                         # Seconds BACK has to be held to quit a game without a second press
PENDING     = {'pid': 0, 'until': 0.0}      # The game the last BACK press asked about
DEVICE_ID   = re.compile(r'[0-9a-f]{4}:[0-9a-f]{4}')
LAUNCHED    = re.compile(r'/app\.slice/run-[^/]+\.service$', re.M) # Transient units acidtv.py starts games and players in


def focused(uid: int) -> tuple:
	'''
	Return the class and PID of the focused window from the acidtv GNOME extension, or ('', 0)

	:param uid: the TV user, only their own focus file is trusted
	'''

	path = Path(f'/run/user/{uid}/acidtv-focus')

	try:
		info = path.lstat()
		if not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_size > 300:
			return '', 0
		name, _, pid = path.read_text().partition('\n')
		return name.strip().lower(), int(pid or 0)
	except (OSError, ValueError):
		return '', 0


def launched_by_acidtv(pid: int) -> bool:
	'''
	Check whether a process or one of its parents was started by acidtv.py (flatpak apps leave the unit's cgroup, but keep their parent)

	:param pid: process to check
	'''

	while pid > 1:
		try:
			if LAUNCHED.search(Path(f'/proc/{pid}/cgroup').read_text()):
				return True
			pid = int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[1])
		except (OSError, ValueError, IndexError):
			return False

	return False


def load(path: Path) -> tuple:
	'''
	Read the remote setup safely, return (device id or '', BACK key code, MENU key code or 0)

	:param path: settings.json written by the Settings screen
	'''

	try:
		info = path.lstat()
		if not stat.S_ISREG(info.st_mode) or info.st_size > 1_000_000:
			return '', BTN_RIGHT, 0
		settings = json.loads(path.read_text())
		device   = str((settings.get('device') or {}).get('id', ''))
		back     = (settings.get('buttons') or {}).get('back') or {}
		code     = back.get('evdev', BTN_RIGHT)
		menu     = (settings.get('menu') or {}).get('evdev', 0)
		return (device if DEVICE_ID.fullmatch(device) else ''), (code if isinstance(code, int) and 0 < code < 0x300 else BTN_RIGHT), (menu if isinstance(menu, int) and 0 < menu < 0x300 else 0)
	except (OSError, ValueError, AttributeError):
		return '', BTN_RIGHT, 0


def make_keyboard() -> int:
	'''Create a virtual keyboard that can press Alt+Left, Q, Escape and F1, return its uinput fd'''

	fd = os.open('/dev/uinput', os.O_WRONLY)
	fcntl.ioctl(fd, UI_EVBIT, EV_KEY)
	for key in (KEY_LEFTALT, KEY_LEFT, KEY_Q, KEY_ESC, KEY_F1):
		fcntl.ioctl(fd, UI_KEYBIT, key)
	os.write(fd, SETUP.pack(b'ACID TV back key', 0x06, 0, 0, 1, 0, *[0] * 256))
	fcntl.ioctl(fd, UI_CREATE)

	return fd


def on_back(keyboard: int, uid: int, back: int):
	'''
	Browser Back in the kiosk, Escape in Steam Big Picture, close the game in front if ACID TV launched it after a second press or a hold, anywhere else leave the button alone

	:param keyboard: uinput fd of the virtual keyboard
	:param uid: the TV user
	:param back: key code BACK sends
	'''

	name, pid = focused(uid)

	if 'firefox' in name:
		press(keyboard, KEY_LEFTALT, KEY_LEFT)
		logging.info('back')
	elif name == 'mpv':
		if back != BTN_RIGHT: # mpv's input.conf already closes on a right click
			press(keyboard, KEY_Q)
	elif name == 'steam': # Big Picture, where Escape is Back. Games started from it are steam_app_ windows, or steam_proton outside its library, and still close below
		press(keyboard, KEY_ESC)
		logging.info('steam back')
	elif pid > 1 and owner(pid) == uid and (name.startswith(('steam_app_', 'steam_proton', 'com.valvesoftware.steamlink')) or launched_by_acidtv(pid)): # Never anything outside the TV user's own processes
		if PENDING['pid'] != pid or time.monotonic() > PENDING['until']: # A stray press must not lose a game's progress
			PENDING.update(pid=pid, until=time.monotonic() + CONFIRM)
			notify(uid, {'osd': 'Hold BACK or press it again to quit'})
			return
		PENDING['pid'] = 0
		os.kill(pid, signal.SIGTERM)
		logging.info(f'closed {name} ({pid})')


def notify(uid: int, message: dict):
	'''
	Send a message to the acidtv GNOME extension

	:param uid: the TV user, only their own extension socket is trusted
	:param message: {"osd": "..."} to show a prompt over whatever is in front or {"restore": "kiosk"} to bring ACID TV back from the desktop
	'''

	path = f'/run/user/{uid}/acidtv.sock'

	try:
		info = os.lstat(path)
		if not stat.S_ISSOCK(info.st_mode) or info.st_uid != uid:
			return
		with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
			client.settimeout(2)
			client.connect(path)
			client.sendall(json.dumps(message).encode() + b'\n')
	except OSError as e:
		logging.warning(f'cannot reach the extension: {e}')


def on_menu(keyboard: int, uid: int):
	'''
	F1 opens the menu in Steam Big Picture and the track menu in mpv, anywhere else leave the button alone

	:param keyboard: uinput fd of the virtual keyboard
	:param uid: the TV user
	'''

	name = focused(uid)[0]
	if name in ('steam', 'mpv'):
		press(keyboard, KEY_F1)
		logging.info(f'{name} menu')


def owner(pid: int) -> int:
	'''
	Return the user that owns a process, or -1

	:param pid: process id
	'''

	try:
		return os.stat(f'/proc/{pid}').st_uid
	except OSError:
		return -1


def press(keyboard: int, *keys):
	'''
	Press keys together on the virtual keyboard and release them in reverse, like Alt+Left

	:param keyboard: uinput fd of the virtual keyboard
	:param keys: evdev key codes
	'''

	syn = EVENT.pack(0, 0, EV_SYN, 0, 0)
	for key in keys:
		os.write(keyboard, EVENT.pack(0, 0, EV_KEY, key, 1) + syn)
	for key in reversed(keys):
		os.write(keyboard, EVENT.pack(0, 0, EV_KEY, key, 0) + syn)


def remote_nodes(device: str) -> list:
	'''
	Find every event node of the remote, or of every USB and Bluetooth input device before one is picked

	:param device: vendor:product id from the remote setup, or ''
	'''

	vendor, _, product = device.partition(':')
	nodes              = []

	for block in Path('/proc/bus/input/devices').read_text().split('\n\n'):
		ident = re.search(r'^I: Bus=(\w+) Vendor=(\w+) Product=(\w+) ', block, re.M)
		if ident and ((ident.group(2), ident.group(3)) == (vendor, product) if device else ident.group(1) in ('0003', '0005')):
			nodes += [f'/dev/input/{name}' for name in re.findall(r'\bevent\d+\b', block)]

	return nodes


def main(path: Path):
	'''
	Watch the remote for BACK, MENU and HOME, picking up changes to the remote setup and the remote being plugged in or out

	:param path: settings.json written by the Settings screen, its folder's owner is the TV user
	'''

	uid      = path.parent.stat().st_uid
	keyboard = make_keyboard()

	while True:
		try:
			stamp = path.stat().st_mtime
		except OSError:
			stamp = None

		device, back, menu = load(path)
		nodes        = remote_nodes(device)
		fds          = []

		for node in nodes:
			try:
				fds.append(os.open(node, os.O_RDONLY | os.O_NONBLOCK))
			except OSError as e:
				logging.warning(f'cannot open {node}: {e}')

		logging.info(f'watching {len(fds)} input nodes for BACK {back} and MENU {menu or "unset"}')

		held = 0.0 # When a BACK press that asked about a game has been held long enough to quit it, 0 when BACK is up

		try:
			while True:
				ready, _, _ = select.select(fds, [], [], max(0, held - time.monotonic()) if held else 5)
				if held and time.monotonic() >= held:
					held = 0.0
					if focused(uid)[1] == PENDING['pid']: # Still the same game in front
						on_back(keyboard, uid, back)
					continue
				if not ready: # Every few seconds look for a new setup or a replugged remote
					try:
						changed = path.stat().st_mtime != stamp
					except OSError:
						changed = stamp is not None
					if changed or remote_nodes(device) != nodes:
						break
					continue
				for fd in ready:
					data = os.read(fd, EVENT.size * 64)
					for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
						_, _, kind, code, value = EVENT.unpack_from(data, offset)
						if kind == EV_KEY and code == back and value == 1:
							on_back(keyboard, uid, back)
							held = time.monotonic() + HOLD if PENDING['pid'] else 0.0
						elif kind == EV_KEY and code == back and value == 0:
							held = 0.0
						elif kind == EV_KEY and menu and code == menu and value == 1:
							on_menu(keyboard, uid)
						elif kind == EV_KEY and code == KEY_HOME and value == 1:
							notify(uid, {'restore': 'kiosk'})
		except OSError as e:
			logging.warning(f'lost the remote: {e}')
		finally:
			for fd in fds:
				os.close(fd)



if __name__ == '__main__':
	logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
	main(Path(sys.argv[1]))
