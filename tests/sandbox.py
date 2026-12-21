# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/sandbox.py - test base that fakes processes, signals, the network, devices and writes, and fails any test that reaches the real machine

import asyncio
import builtins
import fcntl
import functools
import importlib.machinery
import importlib.util
import inspect
import io
import itertools
import json
import os
import pty
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
import urllib.request

from email.message import Message
from pathlib       import Path
from typing        import Callable, NamedTuple
from unittest      import mock


REPO         = Path(__file__).resolve().parent.parent
SYSTEM_PATH  = '/usr/bin:/bin' # Where the real tools in SAFE_TOOLS are looked up
SAFE_TOOLS   = ('awk', 'basename', 'cat', 'chmod', 'cmp', 'cp', 'cut', 'date', 'dirname', 'env', 'expr', 'find', 'grep', 'head', 'id', 'ln', 'ls', 'mkdir', 'mktemp', 'mv', 'od', 'pgrep', 'printf', 'python3', 'readlink', 'rmdir', 'sed', 'sh', 'sha256sum', 'sha512sum', 'sleep', 'sort', 'stat', 'tail', 'tar', 'tee', 'test', 'touch', 'tr', 'true', 'false', 'wc', 'xargs') # Real tools scripts may run, sh is a wrapper that keeps the kill fake
SAFE         = {tool: shutil.which(tool, path=SYSTEM_PATH) for tool in SAFE_TOOLS}
REAL_RM      = shutil.which('rm', path=SYSTEM_PATH) # Run by the rm fake, only for paths inside the temp folder
FIXTURES     = REPO / 'tests/fixtures/platform' # Hand-written boxes for fixture_root()
DEVICES_OK   = ('/dev/null', '/dev/zero', '/dev/urandom')
LOOPBACK     = (None, '127.0.0.1', '::1', 'localhost') # Hosts tests may connect to or look up, None is getaddrinfo's own loopback
WRITE_MODES  = set('wax+')
WRITE_FLAGS  = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
WRITERS      = { # os function: (position, name, dir_fd keyword, follows a symlink) of each path it changes
	'chmod'    : ((0, 'path', 'dir_fd',     True),),
	'chown'    : ((0, 'path', 'dir_fd',     True),),
	'link'     : ((0, 'src',  'src_dir_fd', True), (1, 'dst', 'dst_dir_fd', False)),
	'mkdir'    : ((0, 'path', 'dir_fd',     False),),
	'remove'   : ((0, 'path', 'dir_fd',     False),),
	'rename'   : ((0, 'src',  'src_dir_fd', False), (1, 'dst', 'dst_dir_fd', False)),
	'replace'  : ((0, 'src',  'src_dir_fd', False), (1, 'dst', 'dst_dir_fd', False)),
	'rmdir'    : ((0, 'path', 'dir_fd',     False),),
	'symlink'  : ((1, 'dst',  'dir_fd',     False),),
	'truncate' : ((0, 'path', None,         True),),
	'unlink'   : ((0, 'path', 'dir_fd',     False),),
}
STARTERS     = [name for name in dir(os) if re.fullmatch(r'exec[lv]p?e?|spawn[lv]p?e?|posix_spawnp?|fork', name)] # Never faked, always a violation
SERVER_PATHS = { # acidtv.py names load_server() moves, relative to the temp folder
	'BASE'          : 'acidtv',
	'CONFIG_FILE'   : 'acidtv/config.json',
	'SETTINGS_FILE' : 'acidtv/settings.json',
	'STEAM_ART'     : 'acidtv/cache/steam',
	'CUSTOM_LOGOS'  : 'acidtv/logos',
	'ANSI_DIR'      : 'acidtv/cache/ansi',
	'INSTALL_DIR'   : 'root/usr/local/lib/acidtv',
	'PLATFORM_FILE' : 'root/usr/local/lib/acidtv/platform.json',
	'DRIVERS_FILE'  : 'root/usr/local/lib/acidtv/xbox-drivers.json',
	'SYSTEM_ROOT'   : 'root',
}
IDENTIFIERS  = { # What assertNoIdentifiers() refuses
	'MAC address'          : re.compile(r'(?i)\b([0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b'),
	'UUID'                 : re.compile(r'(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b'),
	'interface with a MAC' : re.compile(r'(?i)\bwlx[0-9a-f]{12}\b'),
	'machine-id'           : re.compile(r'(?i)\b[0-9a-f]{32}\b'),
	'serial number'        : re.compile(r'(?i)\bserial\s*[:=]'),
	'home folder'          : re.compile(r'/home/|/Users/'),
}
REAL         = types.SimpleNamespace( # The real calls, saved before any test patches them
	Popen             = subprocess.Popen,
	open              = io.open,
	os_open           = os.open,
	killpg            = os.killpg,
	connect           = socket.socket.connect,
	connect_ex        = socket.socket.connect_ex,
	create_connection = socket.create_connection,
	getaddrinfo       = socket.getaddrinfo,
	writers           = {name: getattr(os, name) for name in WRITERS},
)
POPEN_ARGS   = inspect.signature(subprocess.Popen)
PIDS         = itertools.count(90000) # PIDs of fake processes
MODULES      = itertools.count(1)     # Suffix of each module load() imports

LOG_CALL     = '{ printf %s "${0##*/}"; for arg in "$@"; do printf \'\\037%s\' "$arg"; done; echo; } >> "$FAKE_LOG"' # Name and arguments joined by \x1f
VIOLATION    = 'echo "VIOLATION ${0##*/} $*" >> "$FAKE_LOG"\nexit 1'
SHELL_FAKES  = { # Written into bin at setUp, each logs its call first
	'sudo'      : '''
status=0
case "$1" in
	install)
		for arg in "$@"; do
			[ "$arg" = -d ] && { echo @@SUDO@@; exit 0; }
			src=$dest
			dest=$arg
		done
		cp "$src" "$FAKE_OUT/$(printf %s "$dest" | tr / _)" || status=1
		;;
	tee)
		append=
		for arg in "$@"; do
			case "$arg" in -a|--append) append=1 ;; esac
			dest=$arg
		done
		if [ "$append" ]; then cat >> "$FAKE_OUT/$(printf %s "$dest" | tr / _)"; else cat > "$FAKE_OUT/$(printf %s "$dest" | tr / _)"; fi
		;;
	*)
		if [ "$1 $2 $3" = 'python3 -I -' ]; then
			n=1
			while [ -e "$FAKE_OUT/sudo-python-$n.py" ]; do n=$((n + 1)); done
			cat > "$FAKE_OUT/sudo-python-$n.py"
		elif [ ! -t 0 ]; then
			cat > /dev/null
		fi
		;;
esac
echo @@SUDO@@
exit $status''',
	'git'        : VIOLATION,
	'kill'       : VIOLATION,
	'reboot'     : VIOLATION,
	'shutdown'   : VIOLATION,
	'poweroff'   : VIOLATION,
	'halt'       : VIOLATION,
	'systemctl'  : '''
for arg in "$@"; do
	case "$arg" in reboot|poweroff|halt|kexec|suspend|hibernate) echo "VIOLATION systemctl $arg" >> "$FAKE_LOG"; exit 1 ;; esac
done
exit 0''',
	'uname'      : '''
case "$1" in
	-m) echo x86_64 ;;
	-r) echo 6.12.38+deb13-amd64 ;;
	*)  echo Linux ;;
esac''',
	'df'         : 'echo "Filesystem     1M-blocks  Used Available Use% Mounted on"\necho "rootfs             20000 10000     10000  50% /"',
	'gnome-shell': '[ "$1" = --version ] && echo "GNOME Shell 50.1"\nexit 0',
	'gsettings'  : '[ "$*" = "get org.gnome.shell enabled-extensions" ] && echo "@as []"\nexit 0',
	**{name: 'exit 0' for name in ('apt-get', 'snap', 'flatpak', 'curl', 'wget', 'unzip', 'bsdtar', 'dkms', 'mokutil', 'modprobe', 'udevadm', 'busctl', 'gdbus', 'dbus-send', 'dbus-run-session', 'loginctl', 'update-initramfs', 'ufw', 'systemd-run', 'systemd-detect-virt', 'getconf', 'journalctl', 'wpctl', 'pw-dump', 'ssh', 'scp', 'ssh-keygen', 'qemu-system-x86_64', 'qemu-img', 'xorriso', 'genisoimage')},
}

KILL_GUARD   = 'kill() { @KILL@ "$@"; }' # kill is a shell builtin, PATH alone cannot replace it, this function sends it to the fake
SH_WRAPPER   = '''#!/bin/sh
guard=@GUARD@
case "$1" in
	-c)    shift; command=$1; shift; exec /bin/sh -c "$guard
$command" "$@" ;;
	-*|'') exec /bin/sh "$@" ;;
	*)     exec /bin/sh -c "$guard
case \\$0 in */*) . \\"\\$0\\" ;; *) . \\"./\\$0\\" ;; esac" "$@" ;; # . looks a bare name up on PATH, sh looks in the current folder
esac
'''
RM_FAKE      = '''
ended=
for arg in "$@"; do
	if [ -z "$ended" ]; then
		case "$arg" in --) ended=1; continue ;; -?*) continue ;; esac
	fi
	name=$(@BASENAME@ -- "$arg")
	case "$name" in
		.|..|/) real=$(@READLINK@ -m -- "$arg") ;;
		*)      real=$(@READLINK@ -m -- "$(@DIRNAME@ -- "$arg")")/$name ;;
	esac
	case "$real" in
		@TMP@/?*) ;;
		*) echo "VIOLATION rm $arg" >> "$FAKE_LOG"; exit 1 ;;
	esac
done
exec @RM@ "$@"'''


class SandboxViolation(Exception):
	'''A test reached the real machine'''


class ScriptResult(NamedTuple):
	'''What a script run by run_script() did'''

	returncode : int
	stdout     : str
	stderr     : str
	calls      : list[list[str]] # Each shell fake's argv, argv[0] its name, in order
	out        : Path            # What the fake sudo captured

	def saved(self, dest: str) -> str:
		'''
		Return what a faked sudo install or sudo tee would have written to dest

		:param dest: path on the real machine
		'''

		return (self.out / dest.replace('/', '_')).read_text()


class FakePopen:
	'''A process that never runs, answering as fake_command() said'''

	def __init__(self, case: 'SandboxedTestCase', *args, **kwargs):
		call            = POPEN_ARGS.bind(*args, **kwargs).arguments
		text            = bool(call.get('text') or call.get('universal_newlines') or call.get('encoding') or call.get('errors'))
		self.args       = call['args']
		self.pid        = next(PIDS)
		self.returncode = None
		self._code, out, err = case._answer(argv(self.args, call.get('shell', False)))
		out, err        = convert(out, text), convert(err, text)

		if call.get('stderr') == subprocess.STDOUT:
			out, err = out + err, None

		self._out    = out if call.get('stdout') == subprocess.PIPE else None
		self._err    = err if call.get('stderr') == subprocess.PIPE else None
		stream       = io.StringIO if text else io.BytesIO
		self.stdin   = stream() if call.get('stdin') == subprocess.PIPE else None
		self.stdout  = None if self._out is None else stream(self._out)
		self.stderr  = None if self._err is None else stream(self._err)

	def __enter__(self):
		return self

	def __exit__(self, *exc):
		self.wait()

	def poll(self) -> int:
		self.returncode = self._code
		return self.returncode

	def wait(self, timeout: float | None = None) -> int:
		return self.poll()

	def communicate(self, input=None, timeout: float | None = None) -> tuple:
		self.poll()
		return self._out, self._err

	def send_signal(self, sig: int):
		pass

	def terminate(self):
		pass

	def kill(self):
		pass


class FakeProcess:
	'''An asyncio process that never runs, answering as fake_command() said'''

	def __init__(self, code: int, out: bytes, err: bytes, stdout, stderr):
		self.pid        = next(PIDS)
		self.returncode = None
		self.stdin      = None
		self._code      = code
		self._out       = out if stdout == subprocess.PIPE else None
		self._err       = err if stderr == subprocess.PIPE else None
		self.stdout     = self._reader(self._out)
		self.stderr     = self._reader(self._err)

	@staticmethod
	def _reader(data: bytes | None) -> asyncio.StreamReader | None:
		if data is None:
			return None

		reader = asyncio.StreamReader()
		reader.feed_data(data)
		reader.feed_eof()

		return reader

	async def wait(self) -> int:
		self.returncode = self._code
		return self.returncode

	async def communicate(self, input: bytes | None = None) -> tuple:
		await self.wait()
		return self._out, self._err

	def send_signal(self, sig: int):
		pass

	def terminate(self):
		pass

	def kill(self):
		pass


class FakeResponse(io.BytesIO):
	'''What urlopen() returns for a fake_url()'''

	def __init__(self, url: str, body: bytes, status: int):
		super().__init__(body)
		self.url     = url
		self.status  = self.code = status
		self.reason  = 'OK'
		self.headers = Message()

	def getcode(self) -> int:
		return self.status

	def geturl(self) -> str:
		return self.url

	def info(self) -> Message:
		return self.headers


def argv(args, shell: bool = False) -> list[str]:
	'''
	Turn what was passed to Popen or os.system into an argv list

	:param args: command as a string, path or list
	:param shell: whether a string is a shell command line
	'''

	if isinstance(args, (str, bytes, os.PathLike)):
		args = [args]

	words = [os.fsdecode(arg) for arg in args]

	if shell and words:
		try:
			words = shlex.split(words[0]) + words[1:]
		except ValueError:
			words = words[0].split() + words[1:]

	return words


def convert(value: str | bytes, text: bool) -> str | bytes:
	'''
	Return a fake's output as text or bytes, whichever the caller asked for

	:param value: output as given to fake_command()
	:param text: True for str
	'''

	if text:
		return value.decode() if isinstance(value, bytes) else value

	return value.encode() if isinstance(value, str) else value


def describe(args: tuple) -> str:
	'''
	Return the strings in a call's arguments, for a violation message

	:param args: positional arguments of the call
	'''

	words = []

	for arg in args:
		if isinstance(arg, (list, tuple)):
			words += [os.fsdecode(word) for word in arg]
		elif isinstance(arg, (str, bytes, os.PathLike)):
			words.append(os.fsdecode(arg))

	return ' '.join(words)


def resolve(path, dir_fd: int | None = None, follow: bool = True) -> str:
	'''
	Return the real path a call would reach

	:param path: path as given to the call
	:param dir_fd: folder a relative path is relative to
	:param follow: False when the call changes a symlink itself, not what it points to
	'''

	path = os.fsdecode(path)

	if dir_fd is not None and not os.path.isabs(path):
		path = os.path.join(os.readlink(f'/proc/self/fd/{dir_fd}'), path)

	if follow:
		return os.path.realpath(path)

	folder, name = os.path.split(os.path.abspath(path))

	return os.path.join(os.path.realpath(folder), name)


class SandboxedTestCase(unittest.TestCase):
	'''Base of every test: fakes processes, signals, the network, devices and writes outside a temp folder, and fails the test if real code reaches them'''

	def run(self, result=None):
		'''Note a violation the test method raised, so the test fails once for it, not again at cleanup'''

		method       = getattr(self, self._testMethodName)
		self.escaped = []

		@functools.wraps(method)
		def test(*args, **kwargs):
			try:
				return method(*args, **kwargs)
			except SandboxViolation as e:
				self.escaped.append(str(e))
				raise

		setattr(self, self._testMethodName, test)

		try:
			return super().run(result)
		finally:
			delattr(self, self._testMethodName)

	def setUp(self):
		if os.geteuid() == 0:
			raise SandboxViolation('Tests never run as root')

		self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix='acidtv-test-')))
		self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

		self.home       = self.tmp / 'home'
		self.runtime    = self.tmp / 'run'
		self.root       = self.tmp / 'root'
		self.bin        = self.tmp / 'bin'
		self.safe       = self.tmp / 'safe'
		self.commands   = []
		self.kills      = []
		self.violations = []
		self._fakes     = {}
		self._urls      = {}
		self._ioctl     = None
		self._killer    = None

		for folder in (self.home, self.runtime, self.root, self.bin, self.safe, self.tmp / 't', self.tmp / 'out', self.tmp / 'without'):
			folder.mkdir(mode=0o700)
		for relative in SERVER_PATHS.values():
			(self.tmp / relative).parent.mkdir(parents=True, exist_ok=True)
		(self.tmp / 'fake.log').touch()
		for tool, path in SAFE.items():
			if path and tool != 'sh':
				(self.safe / tool).symlink_to(path)
		for name, body in SHELL_FAKES.items():
			self.shell_fake(name, body)

		self._kill_guard = KILL_GUARD.replace('@KILL@', shlex.quote(str(self.bin / 'kill')))
		(self.safe / 'sh').write_text(SH_WRAPPER.replace('@GUARD@', shlex.quote(self._kill_guard)))
		(self.safe / 'sh').chmod(0o755)
		self.shell_fake('rm', RM_FAKE.replace('@TMP@', shlex.quote(str(self.tmp))).replace('@RM@', shlex.quote(REAL_RM)).replace('@BASENAME@', shlex.quote(SAFE['basename'])).replace('@READLINK@', shlex.quote(SAFE['readlink'])).replace('@DIRNAME@', shlex.quote(SAFE['dirname'])))

		self._patch_environment()
		self._patch_processes()
		self._patch_signals()
		self._patch_network()
		self._patch_files()

		self.addCleanup(self._fail_on_violations)

	def _patch(self, target, name: str, value):
		'''
		Replace target.name with value until the test ends

		:param target: module, class or object
		:param name: attribute
		:param value: replacement
		'''

		patcher = mock.patch.object(target, name, value)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _violation(self, text: str) -> SandboxViolation:
		'''
		Record a violation, return it to raise

		:param text: what the test tried to do
		'''

		self.violations.append(text)

		return SandboxViolation(text)

	def _fail_on_violations(self):
		'''Fail the test for violations it swallowed'''

		left = list(self.violations)

		for text in getattr(self, 'escaped', []):
			if text in left:
				left.remove(text)

		if left:
			self.fail('SandboxViolation: ' + '; '.join(left))

	def _patch_environment(self):
		'''Point HOME, the XDG folders, TMPDIR and PATH into the temp folder, and drop the session bus and display'''

		env = {
			'HOME'            : str(self.home),
			'XDG_RUNTIME_DIR' : str(self.runtime),
			'XDG_CONFIG_HOME' : str(self.home / '.config'),
			'XDG_DATA_HOME'   : str(self.home / '.local/share'),
			'XDG_STATE_HOME'  : str(self.home / '.local/state'),
			'XDG_CACHE_HOME'  : str(self.home / '.cache'),
			'TMPDIR'          : str(self.tmp / 't'),
			'PATH'            : str(self.bin),
			'USER'            : 'tv',
		}
		patcher = mock.patch.dict(os.environ, env)
		patcher.start()
		self.addCleanup(patcher.stop)

		for name in ('DBUS_SESSION_BUS_ADDRESS', 'DISPLAY', 'WAYLAND_DISPLAY', 'SWAYSOCK'):
			os.environ.pop(name, None)

		self._patch(tempfile, 'tempdir', str(self.tmp / 't'))
		self._patch(sys, 'dont_write_bytecode', True) # Imports from the repository would write __pycache__ there

	def _answer(self, words: list[str]) -> tuple:
		'''
		Record a faked call and return its (returncode, stdout, stderr), or raise if the command is not faked

		:param words: argv of the call
		'''

		fake = self._fakes.get(Path(words[0]).name) if words else None

		if not fake:
			raise self._violation(f'unfaked process: {shlex.join(words)}')

		self.commands.append(words)
		stdout, returncode, stderr, handler = fake

		return handler(words) if handler else (returncode, stdout, stderr)

	def _patch_processes(self):
		'''Answer faked commands without running them, every other way to start a process is a violation'''

		def system(command):
			return self._answer(argv(command, shell=True))[0] << 8

		def popen(command, mode='r', buffering=-1):
			_, out, _ = self._answer(argv(command, shell=True))
			return io.StringIO(convert(out, text=True) if 'r' in mode else '')

		def exec_(program, *args, stdin=None, stdout=None, stderr=None, **kwargs):
			code, out, err = self._answer(argv([program, *args]))
			async def started():
				return FakeProcess(code, convert(out, False), convert(err, False), stdout, stderr)
			return started()

		def shell(command, stdin=None, stdout=None, stderr=None, **kwargs):
			return exec_(*argv(command, shell=True), stdout=stdout, stderr=stderr)

		def starter(name):
			def blocked(*args, **kwargs):
				raise self._violation(f'os.{name}: {describe(args)}')
			return blocked

		self._patch(subprocess, 'Popen', functools.partial(FakePopen, self))
		self._patch(os, 'system', system)
		self._patch(os, 'popen', popen)
		for module in (asyncio, asyncio.subprocess):
			self._patch(module, 'create_subprocess_exec', exec_)
			self._patch(module, 'create_subprocess_shell', shell)
		for name in STARTERS:
			self._patch(os, name, starter(name))

	def _patch_signals(self):
		'''Record signals once fake_kill() was called, before that sending one is a violation'''

		def sender(name, sign=1):
			def send(pid, sig, *args):
				if not self._killer:
					raise self._violation(f'{name}({pid}, {sig})')
				self.kills.append((sign * pid, sig))
				if callable(self._killer):
					self._killer(sign * pid, sig)
			return send

		self._patch(os, 'kill', sender('os.kill'))
		self._patch(os, 'killpg', sender('os.killpg', -1)) # Recorded as kill(-pgid) would be
		if hasattr(signal, 'pidfd_send_signal'):
			self._patch(signal, 'pidfd_send_signal', sender('signal.pidfd_send_signal'))

	def _check_address(self, how: str, family: int, address):
		'''
		Raise unless address is loopback or a socket file inside the temp folder

		:param how: call, for the message
		:param family: socket family
		:param address: what is connected to
		'''

		if family == socket.AF_UNIX:
			path = os.fsdecode(address)
			if path and not path.startswith('\0') and self._inside(resolve(path)):
				return
		elif family in (socket.AF_INET, socket.AF_INET6) and address[0] in LOOPBACK:
			return

		raise self._violation(f'{how} {address!r}')

	def _patch_network(self):
		'''Allow loopback and socket files inside the temp folder, urlopen() only for fake_url() prefixes'''

		def connect(sock, address):
			self._check_address('connect', sock.family, address)
			return REAL.connect(sock, address)

		def connect_ex(sock, address):
			self._check_address('connect_ex', sock.family, address)
			return REAL.connect_ex(sock, address)

		def create_connection(address, *args, **kwargs):
			if address[0] not in LOOPBACK:
				raise self._violation(f'create_connection {address[0]}:{address[1]}')
			return REAL.create_connection(address, *args, **kwargs)

		def getaddrinfo(host, *args, **kwargs):
			if (os.fsdecode(host) if host is not None else None) not in LOOPBACK:
				raise self._violation(f'getaddrinfo {host}')
			return REAL.getaddrinfo(host, *args, **kwargs)

		def urlopen(url, *args, **kwargs):
			full  = url.full_url if isinstance(url, urllib.request.Request) else str(url)
			found = max((prefix for prefix in self._urls if full.startswith(prefix)), key=len, default=None)
			if found is None:
				raise self._violation(f'urlopen {full}')
			body, status = self._urls[found]
			if status >= 400:
				raise urllib.error.HTTPError(full, status, 'fake error', Message(), io.BytesIO(body))
			return FakeResponse(full, body, status)

		self._patch(socket.socket, 'connect', connect)
		self._patch(socket.socket, 'connect_ex', connect_ex)
		self._patch(socket, 'create_connection', create_connection)
		self._patch(socket, 'getaddrinfo', getaddrinfo)
		self._patch(urllib.request, 'urlopen', urlopen)

	def _inside(self, real: str) -> bool:
		'''
		Check whether a real path is the temp folder or inside it

		:param real: path from resolve()
		'''

		return real == str(self.tmp) or real.startswith(str(self.tmp) + os.sep)

	def _check_path(self, how: str, path, writing: bool, dir_fd: int | None = None, follow: bool = True):
		'''
		Raise if path is a device, or is written outside the temp folder, before the real call runs

		:param how: call, for the message
		:param path: path as given to the call
		:param writing: whether the call changes it
		:param dir_fd: folder a relative path is relative to
		:param follow: False when the call changes a symlink itself
		'''

		real = resolve(path, dir_fd, follow)

		if real not in DEVICES_OK and (real.startswith('/dev/') or os.path.abspath(os.fsdecode(path)).startswith('/dev/')):
			raise self._violation(f'{how} device {os.fsdecode(path)}')

		if writing and not self._inside(real) and real != '/dev/null':
			raise self._violation(f'{how} writes outside the temp folder: {real}')

	def _patch_files(self):
		'''Refuse devices, writes outside the temp folder, and ioctl() until fake_ioctl() was called'''

		def open_(file, mode='r', *args, **kwargs):
			if not isinstance(file, int):
				self._check_path('open', file, bool(WRITE_MODES & set(mode)))
			return REAL.open(file, mode, *args, **kwargs)

		def os_open(path, flags, *args, dir_fd=None, **kwargs):
			self._check_path('os.open', path, bool(flags & WRITE_FLAGS), dir_fd)
			return REAL.os_open(path, flags, *args, dir_fd=dir_fd, **kwargs)

		def writer(name):
			def write(*args, **kwargs):
				for position, keyword, dir_fd, follow in WRITERS[name]:
					path = args[position] if position < len(args) else kwargs.get(keyword)
					if path is not None and not isinstance(path, int):
						self._check_path(f'os.{name}', path, True, kwargs.get(dir_fd) if dir_fd else None, follow and kwargs.get('follow_symlinks', True))
				return REAL.writers[name](*args, **kwargs)
			return write

		def ioctl(fd, request, *args):
			if not self._ioctl:
				raise self._violation(f'ioctl({fd}, {request:#x})')
			return self._ioctl(fd, request, args[0] if args else 0)

		self._patch(builtins, 'open', open_)
		self._patch(io, 'open', open_)
		self._patch(os, 'open', os_open)
		for name in WRITERS:
			self._patch(os, name, writer(name))
		self._patch(fcntl, 'ioctl', ioctl)

	def fake_command(self, name: str, stdout: str = '', returncode: int = 0, stderr: str = '', handler: Callable[[list[str]], tuple[int, str, str]] | None = None):
		'''
		Let Python code run a command, which never runs, records its argv in self.commands and answers

		:param name: command name, matched against the basename of argv[0]
		:param stdout: what it prints
		:param returncode: its exit code
		:param stderr: what it prints to stderr
		:param handler: called with the argv, returns (returncode, stdout, stderr), instead of the fixed answer
		'''

		self._fakes[name] = (stdout, returncode, stderr, handler)

	def fake_kill(self, handler: Callable[[int, int], None] | None = None):
		'''
		Let code send signals, which are recorded in self.kills and never sent

		:param handler: called with (pid, signal), may raise ProcessLookupError or PermissionError
		'''

		self._killer = handler or True

	def fake_url(self, prefix: str, body: bytes, status: int = 200):
		'''
		Let urlopen() fetch URLs starting with prefix, the longest prefix answers

		:param prefix: start of the URL
		:param body: what the response reads
		:param status: HTTP status, 400 and up raise HTTPError
		'''

		self._urls[prefix] = (body, status)

	def fake_ioctl(self, handler: Callable[[int, int, object], object]):
		'''
		Let code call fcntl.ioctl(), which never reaches a device

		:param handler: called with (fd, request, arg), returns what ioctl() returns
		'''

		self._ioctl = handler

	def load(self, relpath: str) -> types.ModuleType:
		'''
		Import a file of the repository fresh, so its module level reads of HOME and XDG_RUNTIME_DIR land in the temp folder

		:param relpath: file relative to the repository
		'''

		return self._import(REPO / relpath, REPO / relpath)

	def _import(self, source: Path, location: Path) -> types.ModuleType:
		'''
		Import source fresh under a unique module name, as if it were the file at location

		:param source: file whose code runs
		:param location: what the module sees as its __file__
		'''

		name   = 'sandboxed_' + re.sub(r'\W', '_', source.stem) + f'_{next(MODULES)}'
		loader = importlib.machinery.SourceFileLoader(name, str(source))
		spec   = importlib.util.spec_from_file_location(name, location, loader=loader)
		module = importlib.util.module_from_spec(spec)

		sys.modules[name] = module
		self.addCleanup(sys.modules.pop, name, None)
		spec.loader.exec_module(module)

		return module

	def load_server(self) -> types.ModuleType:
		'''Import acidtv.py as if it lived in tmp/acidtv, so it reads an empty .env there, never the repository's, with every path it writes moved into the temp folder'''

		(self.tmp / 'acidtv/.env').touch()
		(self.tmp / 'acidtv/system').mkdir(exist_ok=True)
		shutil.copy(REPO / 'system/detect.py', self.tmp / 'acidtv/system/detect.py') # The server loads its record check from beside itself
		server = self._import(REPO / 'acidtv.py', self.tmp / 'acidtv/acidtv.py')
		self._patch(server, 'WEB', REPO / 'web') # The pages it serves, only read

		for name, relative in SERVER_PATHS.items():
			if hasattr(server, name):
				self._patch(server, name, self.tmp / relative)

		return server

	def shell_fake(self, name: str, body: str = 'exit 0'):
		'''
		Put a shell fake on the PATH of scripts, it logs its call to $FAKE_LOG, then runs body

		:param name: command name
		:param body: shell code run after the call is logged
		'''

		path = self.bin / name
		path.write_text('#!/bin/sh\n' + LOG_CALL + '\n' + body.strip('\n') + '\n')
		path.chmod(0o755)

	def run_script(self, script: str | Path, *args: str, env: dict | None = None, input: str | None = None, tty: bool = False, without: tuple[str, ...] = (), syntax_only: bool = False, interpreter: str = 'sh', timeout: float = 60) -> ScriptResult:
		'''
		Run a script for real, with only the shell fakes and SAFE_TOOLS on its PATH, the one process a test may start

		:param script: script, relative to the repository unless absolute
		:param args: its arguments
		:param env: variables added to its environment
		:param input: what it reads on stdin
		:param tty: give it a terminal on stdin, input is typed into it
		:param without: commands left off its PATH for this run
		:param syntax_only: only check the syntax with sh -n
		:param interpreter: sh or python3
		:param timeout: seconds before it is killed and the test fails
		'''

		script  = REPO / script
		log     = self.tmp / 'fake.log'
		command = {'sh': ['/bin/sh', '-c', self._kill_guard + '\n. "$0"', str(script), *args], 'python3': [sys.executable, '-I', str(script), *args]}[interpreter]

		if syntax_only:
			command = ['/bin/sh', '-n', str(script)]

		log.write_text('')
		environment = {
			'PATH'            : f'{self.bin}:{self.safe}',
			'HOME'            : str(self.home),
			'TMPDIR'          : str(self.tmp / 't'),
			'XDG_RUNTIME_DIR' : str(self.runtime),
			'USER'            : 'tv',
			'LANG'            : 'C.UTF-8',
			'FAKE_LOG'        : str(log),
			'FAKE_OUT'        : str(self.tmp / 'out'),
			**(env or {}),
		}
		hidden = []

		for name in without:
			for folder in (self.bin, self.safe):
				if os.path.lexists(folder / name):
					aside = self.tmp / 'without' / f'{folder.name}-{name}'
					(folder / name).rename(aside)
					hidden.append((aside, folder / name))

		master = slave = None

		try:
			if tty:
				master, slave = pty.openpty()
				stdin         = slave
			else:
				stdin = subprocess.DEVNULL if input is None else subprocess.PIPE

			process = REAL.Popen(command, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.tmp, env=environment, start_new_session=True)

			if tty:
				os.close(slave)
				slave = None
				if input:
					os.write(master, input.encode())

			try:
				out, err = process.communicate(None if tty or input is None else input.encode(), timeout=timeout)
			except subprocess.TimeoutExpired:
				REAL.killpg(process.pid, signal.SIGKILL) # Its own process group, started above
				process.communicate()
				self.fail(f'{script.name} still running after {timeout} seconds')
		finally:
			for fd in (master, slave):
				if fd is not None:
					os.close(fd)
			for aside, path in hidden:
				aside.rename(path)

		calls = []

		for line in log.read_text().splitlines():
			if line.startswith('VIOLATION '):
				self.violations.append('script ran ' + line.removeprefix('VIOLATION '))
			else:
				calls.append(line.split('\x1f'))

		return ScriptResult(process.returncode, out.decode(errors='replace'), err.decode(errors='replace'), calls, self.tmp / 'out')

	def copy_repo(self, *relpaths: str) -> Path:
		'''
		Copy files and folders of the repository into home/acidtv, return that folder

		:param relpaths: paths relative to the repository
		'''

		dest = self.home / 'acidtv'
		dest.mkdir(exist_ok=True)

		for relpath in relpaths:
			source, target = REPO / relpath, dest / relpath
			if source.is_dir():
				shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__'))
			else:
				target.parent.mkdir(parents=True, exist_ok=True)
				shutil.copy2(source, target)

		return dest

	def fixture_root(self, name: str) -> tuple[Path, Callable[[list[str]], str]]:
		'''
		Build tests/fixtures/platform/<name>.json under self.root, replacing what an earlier call built, and return (root, runner) for detect()

		The runner answers an argv from the fixture's commands, '' for any other. Each command also gets a shell fake that prints the same answer, so scripts run with run_script() see the same box.

		:param name: fixture name, without .json
		'''

		box = json.loads((FIXTURES / f'{name}.json').read_text())

		shutil.rmtree(self.root)
		self.root.mkdir(mode=0o700)
		for relative in SERVER_PATHS.values():
			(self.tmp / relative).parent.mkdir(parents=True, exist_ok=True)

		for relative in box.get('dirs', []):
			(self.root / relative).mkdir(parents=True, exist_ok=True)
		for relative, text in box.get('files', {}).items():
			path = self.root / relative
			path.parent.mkdir(parents=True, exist_ok=True)
			if text.startswith('hex:'):
				path.write_bytes(bytes.fromhex(text.removeprefix('hex:')))
			else:
				path.write_text(text)
		for relative, target in box.get('links', {}).items():
			path = self.root / relative
			path.parent.mkdir(parents=True, exist_ok=True)
			path.symlink_to(target)

		commands = box.get('commands', {})
		answers  = {}

		for line, out in commands.items():
			command, _, args = line.partition(' ')
			answers.setdefault(command, []).append(f'\t{shlex.quote(args)}) printf %s {shlex.quote(out)} ;;')
		for command, cases in answers.items():
			self.shell_fake(command, 'case "$*" in\n' + '\n'.join(cases) + '\nesac\nexit 0')

		return self.root, lambda argv: commands.get(' '.join(argv), '')

	def record_for(self, name: str, **override) -> dict:
		'''
		Return the platform record system/detect.py builds for a fixture, with override applied and the result checked

		:param name: fixture name, without .json
		:param override: record fields to replace
		'''

		detect = self.load('system/detect.py')
		record = {**detect.build_record(detect.detect(*self.fixture_root(name))), **override}

		return detect.check_record(record)

	def assertNoIdentifiers(self, text: str):
		'''
		Fail if text holds a MAC, UUID, machine-id, serial number or home folder

		:param text: what is checked
		'''

		for kind, pattern in IDENTIFIERS.items():
			if match := pattern.search(text):
				self.fail(f'{kind} in text: {match.group()}')
