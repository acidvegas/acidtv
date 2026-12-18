#!/usr/bin/env python3
# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# remote.py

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
EV_REL      = 0x02
EV_ABS      = 0x03
EV_MSC      = 0x04
MSC_SCAN    = 0x04
SYN_REPORT  = 0
BTN_LEFT    = 0x110
BTN_RIGHT   = 0x111
KEY_ESC     = 1
KEY_ENTER   = 28
KEY_F1      = 59
KEY_LEFTALT = 56
KEY_Q       = 16
KEY_HOME    = 172                           # KEY_HOMEPAGE
KEYBOARD    = [*range(1, 0x100), *range(0x160, 0x2c0)] # Keys the virtual keyboard can press, leaving out mouse and joystick buttons so nothing mistakes it for either
MOUSE       = range(0x110, 0x118)           # BTN_LEFT to BTN_TASK
RELS        = (0, 1, 6, 8, 11, 12)          # REL_X, REL_Y, REL_HWHEEL, REL_WHEEL and their hi-res versions
MIRROR      = {'up': 103, 'down': 108, 'left': 105, 'right': 106, 'ok': KEY_ENTER, 'click': BTN_LEFT, 'volume_up': 115, 'volume_down': 114, 'mute': 113} # Held down for as long as the button is
MEDIA       = {'play_pause': 'playpause', 'seek_forward': 'forward', 'seek_back': 'rewind', 'next': 'next', 'previous': 'previous', 'stop': 'stop'} # acidtv.py picks the player
HOME_KEY    = {'key:172': {'press': 'home'}}  # The HOME key brings ACID TV back unless it is given something else
DEFAULTS    = {'key:273': {'press': 'back'}, **HOME_KEY} # Before a remote is set up: right click is BACK
EVIOCGRAB   = 0x40044590
UI_CREATE   = 0x5501
UI_EVBIT    = 0x40045564
UI_KEYBIT   = 0x40045565
UI_RELBIT   = 0x40045566
LONG        = 0.5                           # Seconds a button is held for its long press action
CONFIRM     = 3                             # Seconds a second BACK press has to quit a game
HOLD        = 1.5                           # Seconds BACK has to be held to quit a game without a second press
IR_GAP      = 0.2                           # An IR button without a key code is let go when its repeats stop for this long
PENDING     = {'pid': 0, 'until': 0.0}      # The game the last BACK press asked about
STATE       = {'pointer': True, 'screen': True}
DEVICE_ID   = re.compile(r'[0-9a-f]{4}:[0-9a-f]{4}')
BUTTON      = re.compile(r'key:\d{1,3}|ir:0x[0-9a-f]{1,8}')
ACTION      = re.compile(r'[a-z_]{1,20}|tile:[\w-]{1,80}')
LAUNCHED    = re.compile(r'/app\.slice/run-[^/]+\.service$', re.M) # Transient units acidtv.py starts games and players in
CLOSABLE    = ('steam_app_', 'steam_proton', 'com.valvesoftware.steamlink') # Windows BACK and quit close even when ACID TV did not start them


def closable(name: str, pid: int) -> bool:
	'''
	Check whether the app in front is a game or app BACK may close

	:param name: window class
	:param pid: window process
	'''

	return pid > 1 and (name.startswith(CLOSABLE) or launched_by_acidtv(pid))


def device_nodes(remotes: dict, learning: bool) -> list:
	'''
	Find the event nodes to watch as (path, device id, grab): every node of each set up remote, or every USB, Bluetooth and IR device while learning or before any remote is set up

	:param remotes: set up remotes by device id
	:param learning: the Settings screen is waiting for a button
	'''

	nodes = []

	for block in Path('/proc/bus/input/devices').read_text().split('\n\n'):
		ident = re.search(r'^I: Bus=(\w+) Vendor=(\w+) Product=(\w+) ', block, re.M)
		if not ident:
			continue
		device = f'{ident.group(2)}:{ident.group(3)}'
		for name in re.findall(r'\bevent\d+\b', block):
			has_abs = bool(re.search(r'^B: ABS=(?!0$)', block, re.M)) # Touchpads and gamepads can not be passed through, read them without taking them
			is_ir   = '/rc/rc' in os.path.realpath(f'/sys/class/input/{name}/device')
			if device in remotes or learning:
				if device in remotes or ident.group(1) in ('0003', '0005') or is_ir:
					nodes.append((f'/dev/input/{name}', device, not has_abs))
			elif not remotes and ident.group(1) in ('0003', '0005'):
				nodes.append((f'/dev/input/{name}', device, False))

	return nodes


def focused() -> tuple:
	'''Return the class and PID of the focused window from the acidtv GNOME extension, or ('', 0)'''

	try:
		name, _, pid = (RUN / 'acidtv-focus').read_text().partition('\n')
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


def learning() -> bool:
	'''Check whether the Settings screen is waiting for a remote button, it keeps acidtv-learn fresh while it is'''

	try:
		return float((RUN / 'acidtv-learn').read_text()) > time.time()
	except (OSError, ValueError):
		return False


def load(path: Path) -> dict:
	'''
	Read the set up remotes from settings.json as {device id: {button: binding}}, bad entries are skipped

	:param path: settings.json written by the Settings screen
	'''

	try:
		remotes = json.loads(path.read_text()).get('remotes') or []
	except (OSError, ValueError, AttributeError):
		return {}

	found = {}

	for remote in remotes if isinstance(remotes, list) else []:
		if isinstance(remote, dict) and DEVICE_ID.fullmatch(str(remote.get('id'))) and isinstance(remote.get('buttons'), dict):
			found[remote['id']] = HOME_KEY | {button: binding for button, binding in remote['buttons'].items() if BUTTON.fullmatch(button) and isinstance(binding, dict) and ACTION.fullmatch(str(binding.get('press'))) and ACTION.fullmatch(str(binding.get('hold', 'none')))}

	return found


def make_device(name: bytes, keys, rels=()) -> int:
	'''
	Create a virtual input device, return its uinput fd

	:param name: device name
	:param keys: key and button codes it can press
	:param rels: relative axes it can move
	'''

	fd = os.open('/dev/uinput', os.O_WRONLY)
	fcntl.ioctl(fd, UI_EVBIT, EV_KEY)
	for key in keys:
		fcntl.ioctl(fd, UI_KEYBIT, key)
	if rels:
		fcntl.ioctl(fd, UI_EVBIT, EV_REL)
		for rel in rels:
			fcntl.ioctl(fd, UI_RELBIT, rel)
	os.write(fd, SETUP.pack(name, 0x06, 0, 0, 1, 0, *[0] * 256))
	fcntl.ioctl(fd, UI_CREATE)

	return fd


def send(name: str, message: dict):
	'''
	Send a message to the acidtv GNOME extension (acidtv.sock) or acidtv.py (acidtv-remote.sock)

	:param name: socket file in the TV user's runtime folder
	:param message: what to do
	'''

	try:
		with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
			client.settimeout(2)
			client.connect(str(RUN / name))
			client.sendall(json.dumps(message).encode() + b'\n')
	except OSError as e:
		logging.warning(f'cannot reach {name}: {e}')


class Remote:
	'''Turn remote buttons into actions for whatever is in front, and pass everything else through'''

	def __init__(self):
		self.keyboard = make_device(b'ACID TV remote keys', KEYBOARD)
		self.mouse    = make_device(b'ACID TV remote pointer', MOUSE, RELS)
		self.held     = {} # (device, button) -> what its press started: {'binding', 'node', 'keys', 'long_at', 'quit_at', 'seen'}

	def emit(self, events: list):
		'''
		Write events to the virtual keyboard or pointer, key presses each in their own batch, pointer moves together so X and Y land at once

		:param events: (type, code, value)
		'''

		syn  = EVENT.pack(0, 0, EV_SYN, SYN_REPORT, 0)
		move = b''

		for kind, code, value in events:
			if kind == EV_REL:
				move += EVENT.pack(0, 0, kind, code, value)
			elif code in MOUSE:
				os.write(self.mouse, EVENT.pack(0, 0, kind, code, value) + syn)
			elif code in KEYBOARD:
				os.write(self.keyboard, EVENT.pack(0, 0, kind, code, value) + syn)

		if move:
			os.write(self.mouse, move + syn)

	def tap(self, *keys):
		'''
		Press keys together and release them in reverse, like Alt+Left

		:param keys: evdev key codes
		'''

		self.emit([(EV_KEY, key, 1) for key in keys] + [(EV_KEY, key, 0) for key in reversed(keys)])

	def start(self, action: str, button: str, grabbed: bool) -> list:
		'''
		Start an action, return the keys left held down until the button is let go

		:param action: what the button does
		:param button: the button, passed through when the action means nothing to the app in front
		:param grabbed: the remote is taken, so its own key never reached the app
		'''

		name, pid = focused()
		original  = [int(button[4:])] if grabbed and button.startswith('key:') else []

		if action in MIRROR:
			self.emit([(EV_KEY, MIRROR[action], 1)])
			return [MIRROR[action]]

		if action == 'back':
			if 'firefox' in name:
				self.tap(KEY_LEFTALT, 105)
			elif name == 'steam': # Big Picture, where Escape is Back. Games started from it are steam_app_ windows, or steam_proton outside its library, and close below
				self.tap(KEY_ESC)
			elif name == 'mpv':
				self.tap(KEY_Q) # mpv.conf saves the position on quit
			elif closable(name, pid):
				if PENDING['pid'] != pid or time.monotonic() > PENDING['until']: # A stray press must not lose a game's progress
					PENDING.update(pid=pid, until=time.monotonic() + CONFIRM)
					send('acidtv.sock', {'osd': 'Hold BACK or press it again to quit'})
					return []
				self.quit(name, pid)
			else:
				self.emit([(EV_KEY, key, 1) for key in original])
				return original
		elif action == 'quit':
			if closable(name, pid):
				self.quit(name, pid)
		elif action == 'home':
			send('acidtv.sock', {'restore': 'kiosk'})
			if grabbed:
				self.tap(KEY_HOME)
		elif action == 'menu':
			if name in ('steam', 'mpv'): # Steam Big Picture menu, mpv track menu
				self.tap(KEY_F1)
			else:
				self.emit([(EV_KEY, key, 1) for key in original])
				return original
		elif action in MEDIA:
			send('acidtv-remote.sock', {'media': MEDIA[action]})
		elif action == 'sleep':
			send('acidtv-remote.sock', {'sleep': True})
		elif action == 'screen_off':
			STATE['screen'] = False
			send('acidtv-remote.sock', {'screen': 'off'})
		elif action == 'voice':
			send('acidtv.sock', {'voice': True})
		elif action == 'mouse_mode':
			STATE['pointer'] = not STATE['pointer']
			send('acidtv.sock', {'osd': 'Pointer on' if STATE['pointer'] else 'Pointer off', 'icon': 'input-mouse-symbolic'})
		elif action.startswith('tile:'):
			send('acidtv-remote.sock', {'tile': action[5:]})

		return []

	def press(self, device: str, button: str, binding: dict, grabbed: bool):
		'''
		A bound button went down

		:param device: remote's vendor:product
		:param button: key:CODE or ir:0xSCAN
		:param binding: {'press': action, 'hold': action}
		:param grabbed: the remote is taken
		'''

		now = time.monotonic()

		if not STATE['screen']: # The first press after Screen off only wakes the screen
			STATE['screen'] = True
			send('acidtv-remote.sock', {'screen': 'on'})
			self.held[device, button] = {'binding': {}, 'keys': [], 'seen': now}
			return

		held = {'binding': binding, 'button': button, 'grabbed': grabbed, 'keys': [], 'seen': now}

		if binding.get('hold', 'none') != 'none': # Wait to see whether it is a long press
			held['long_at'] = now + LONG
		else:
			held['keys'] = self.start(binding['press'], button, grabbed)
			if binding['press'] == 'back' and PENDING['pid']:
				held['quit_at'] = now + HOLD

		self.held[device, button] = held

	def quit(self, name: str, pid: int):
		'''
		Close the game or app in front

		:param name: window class
		:param pid: window process
		'''

		PENDING['pid'] = 0

		try:
			os.kill(pid, signal.SIGTERM)
			logging.info(f'closed {name} ({pid})')
		except OSError as e:
			logging.warning(f'could not close {name}: {e}')

	def release(self, device: str, button: str):
		'''
		A bound button came up

		:param device: remote's vendor:product
		:param button: key:CODE or ir:0xSCAN
		'''

		held = self.held.pop((device, button), None)

		if not held:
			return

		if 'long_at' in held: # Let go before it became a long press
			self.emit([(EV_KEY, key, 0) for key in self.start(held['binding']['press'], held['button'], held['grabbed'])])
		else:
			self.emit([(EV_KEY, key, 0) for key in held['keys']])

	def timers(self) -> float:
		'''Run long presses, BACK holds and IR releases that are due, return seconds until the next one or 5'''

		now  = time.monotonic()
		wait = 5.0

		for key, held in list(self.held.items()):
			if key[1].startswith('ir:') and now - held['seen'] >= IR_GAP:
				self.release(*key)
				continue
			if 'long_at' in held:
				if now >= held['long_at']:
					del held['long_at']
					self.emit([(EV_KEY, code, 0) for code in self.start(held['binding']['hold'], held['button'], held['grabbed'])])
				else:
					wait = min(wait, held['long_at'] - now)
			if 'quit_at' in held:
				if now >= held['quit_at']:
					del held['quit_at']
					name, pid = focused()
					if PENDING['pid'] and pid == PENDING['pid']: # Still the same game in front
						self.quit(name, pid)
				else:
					wait = min(wait, held['quit_at'] - now)
			if key[1].startswith('ir:'):
				wait = min(wait, IR_GAP)

		return max(0.0, wait)

	def frame(self, device: str, grabbed: bool, buttons: dict, events: list, learn: bool):
		'''
		Handle one batch of events from a node, up to its sync

		:param device: remote's vendor:product
		:param grabbed: the node is taken, so anything not used must be passed on
		:param buttons: the remote's bindings
		:param events: (type, code, value)
		:param learn: report presses to the Settings screen instead of acting on them
		'''

		keys = [(code, value) for kind, code, value in events if kind == EV_KEY]
		scan = next((value & 0xffffffff for kind, code, value in events if kind == EV_MSC and code == MSC_SCAN), None)
		now  = time.monotonic()

		if learn:
			for code, value in keys:
				if value == 1:
					send('acidtv-remote.sock', {'learned': {'id': device, 'button': f'key:{code}'}})
			if not keys and scan is not None: # An IR button the receiver has no key for
				button = f'ir:0x{scan:x}'
				if now - self.held.get((device, button), {}).get('seen', 0) > IR_GAP:
					send('acidtv-remote.sock', {'learned': {'id': device, 'button': button}})
				self.held[device, button] = {'binding': {}, 'keys': [], 'seen': now}
			return

		out = []

		for code, value in keys:
			button  = f'key:{code}'
			binding = buttons.get(button)
			if not binding:
				if grabbed:
					out.append((EV_KEY, code, value))
			elif value == 1:
				self.press(device, button, binding, grabbed)
			elif value == 0:
				self.release(device, button)

		if not keys and scan is not None:
			button  = f'ir:0x{scan:x}'
			binding = buttons.get(button)
			if binding:
				if (device, button) in self.held:
					self.held[device, button]['seen'] = now
				else:
					self.press(device, button, binding, grabbed)

		if grabbed and STATE['pointer']:
			out += [(kind, code, value) for kind, code, value in events if kind == EV_REL]

		self.emit(out)


def main(path: Path):
	'''
	Watch the remotes, picking up changes to the remote setup, learning, and remotes being plugged in or out

	:param path: settings.json written by the Settings screen
	'''

	remote = Remote()

	while True:
		try:
			stamp = path.stat().st_mtime
		except OSError:
			stamp = None

		remotes = load(path)
		learn   = learning()
		nodes   = device_nodes(remotes, learn)
		fds     = {}

		for node, device, grab in nodes:
			try:
				fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
			except OSError as e:
				logging.warning(f'cannot open {node}: {e}')
				continue
			if grab:
				try:
					fcntl.ioctl(fd, EVIOCGRAB, 1)
				except OSError as e:
					logging.warning(f'cannot take {node}: {e}')
					grab = False
			fds[fd] = {'device': device, 'grab': grab, 'events': []}

		logging.info(f'{"learning on" if learn else "watching"} {len(fds)} input nodes, {len(remotes)} remotes set up')

		checked = time.monotonic()

		try:
			while True:
				ready, _, _ = select.select(list(fds), [], [], min(1.0, remote.timers()))
				for fd in ready:
					node = fds[fd]
					data = os.read(fd, EVENT.size * 64)
					for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
						_, _, kind, code, value = EVENT.unpack_from(data, offset)
						if kind != EV_SYN:
							node['events'].append((kind, code, value))
						elif code == SYN_REPORT:
							remote.frame(node['device'], node['grab'], remotes.get(node['device'], DEFAULTS), node['events'], learn)
							node['events'] = []
						else: # SYN_DROPPED, the batch is incomplete
							node['events'] = []
				remote.timers()
				if time.monotonic() - checked >= 1: # Every second look for a new setup, learning starting or stopping, or a replugged remote
					checked = time.monotonic()
					try:
						changed = path.stat().st_mtime != stamp
					except OSError:
						changed = stamp is not None
					if changed or learning() != learn or device_nodes(remotes, learn) != nodes:
						break
		except OSError as e:
			logging.warning(f'lost a remote: {e}')
		finally:
			for (device, button), held in list(remote.held.items()): # Nothing stays pressed on the virtual devices
				remote.emit([(EV_KEY, key, 0) for key in held['keys']])
			remote.held.clear()
			for fd in fds:
				os.close(fd)



if __name__ == '__main__':
	logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
	RUN = Path(f'/run/user/{os.getuid()}')
	main(Path(sys.argv[1]))
