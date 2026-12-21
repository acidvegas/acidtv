# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_guards.py - guards that read the shipped files

import unittest

from sandbox import REPO, SandboxedTestCase

FORBIDDEN_FLAGS = ('--no-sandbox', '--disable-web-security', '--ignore-certificate-errors', '--remote-debugging-', '-cmd-prefix', '--gpu-launcher', '--unsafely-', '--allow-file-access-from-files')


def SHIPPED_SCRIPTS() -> list:
	'''Every *.sh the project ships: the repo root, system/, gnome/, tests/vm/ and .github/ (never the local, git-excluded docs/, .superpowers/, cache/, web/media/ or .claude/)'''

	found = list(REPO.glob('*.sh'))

	for folder in ('system', 'gnome', 'tests/vm', '.github'):
		found += (REPO / folder).rglob('*.sh')  # a folder that does not exist yet (tests/vm) gives nothing

	return sorted(found)


class GuardTests(SandboxedTestCase):
	'''Checks that read the shipped files and never run them'''

	def test_shipped_scripts_are_found(self):
		names = {path.relative_to(REPO).as_posix() for path in SHIPPED_SCRIPTS()}
		self.assertIn('install.sh', names)
		self.assertIn('system/acidtv-kiosk.sh', names)
		for name in names:
			self.assertFalse(name.startswith(('docs/', '.superpowers/', 'cache/', 'web/media/', '.claude/')), name)

	def test_shipped_commands_have_no_dangerous_browser_flags(self):
		for path in [REPO / 'acidtv.py', *REPO.glob('system/**/*'), *REPO.glob('gnome/**/*.js')]:  # tests/ may use DevTools; shipped files may not
			if path.is_file():
				text = path.read_text(errors='replace')
				for flag in FORBIDDEN_FLAGS:
					self.assertNotIn(flag, text, f'{path.relative_to(REPO)} holds {flag}')

	def test_every_shell_script_parses(self):
		for path in SHIPPED_SCRIPTS():
			self.assertEqual(self.run_script(path, syntax_only=True).returncode, 0, path)

	def test_node_tests_only_read_files(self):
		for path in REPO.glob('tests/web/*.mjs'):
			text = path.read_text()
			for bad in ('child_process', "'node:net'", "'node:http'", "'node:https'", "'node:dgram'", 'worker_threads', 'writeFile', 'appendFile', 'rmSync', 'unlink'):
				self.assertNotIn(bad, text, f'{path.name} uses {bad}')

	def test_workflow_runs_both_runners_and_no_local_tools(self):
		text = (REPO / '.github/workflows/tests.yml').read_text()
		self.assertIn('python3 -m unittest discover -s tests', text)
		self.assertIn("node --test 'tests/web/*.test.mjs'", text)
		for local in ('tests/vm', 'tests/nested', 'qemu', 'gnome-shell'):
			self.assertNotIn(local, text)


if __name__ == '__main__':
	unittest.main()
