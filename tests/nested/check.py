# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/nested/check.py - checks the extension in the nested GNOME Shell started by tests/nested/run.sh

import os
import re
import socket
import subprocess
import sys
import time

WAIT   = float(os.environ.get('ACIDTV_CHECK_WAIT', 10)) # Seconds each check may take to come true
SHELL  = ['gdbus', 'call', '--session', '--dest', 'org.gnome.Shell', '--object-path', '/org/gnome/Shell']
STATE  = re.compile(r"'state': <(\d+)(?:\.0)?>")


def wait_for(check) -> str:
	'''
	Run check until it returns an empty string or WAIT seconds pass

	:param check: returns '' when it passes, else what is wrong
	'''

	deadline = time.monotonic() + WAIT

	while True:
		problem = check()

		if not problem or time.monotonic() >= deadline:
			return problem

		time.sleep(0.25)


def gdbus(*args: str) -> str:
	'''
	Call the nested shell over its session bus, return its answer ('' when it fails)

	:param args: the rest of the gdbus call
	'''

	try:
		result = subprocess.run([*SHELL, *args], capture_output=True, text=True, timeout=WAIT)
	except (OSError, subprocess.TimeoutExpired):
		return ''

	return result.stdout if result.returncode == 0 else ''


def socket_ready() -> str:
	'''Connect to the socket the extension listens on'''

	path = os.path.join(os.environ.get('XDG_RUNTIME_DIR', ''), 'acidtv.sock')

	with socket.socket(socket.AF_UNIX) as client:
		try:
			client.connect(path)
		except OSError as error:
			return f'cannot connect to {path}: {error}'

	return ''


def extension_active() -> str:
	'''The shell reports acidtv@acidvegas in state 1, active'''

	answer = gdbus('--method', 'org.gnome.Shell.Extensions.GetExtensionInfo', 'acidtv@acidvegas')
	match  = STATE.search(answer)

	return '' if match and match.group(1) == '1' else f'extension state is not 1: {answer.strip() or "no answer"}'


def unsafe_mode() -> str:
	'''Eval is allowed, which the helper extension switches on'''

	answer = gdbus('--method', 'org.gnome.Shell.Eval', 'global.context.unsafe_mode')

	return '' if answer.strip() == "(true, 'true')" else f'unsafe_mode is not true: {answer.strip() or "no answer"}'


def main() -> int:
	'''Run the checks, one PASS or FAIL line each, return the exit status'''

	failed = 0

	for name, check in (('socket', socket_ready), ('extension active', extension_active), ('unsafe mode', unsafe_mode)):
		problem = wait_for(check)

		if problem:
			print(f'FAIL {name}: {problem}')
			failed = 1
		else:
			print(f'PASS {name}')

	return failed


if __name__ == '__main__':
	sys.exit(main())
