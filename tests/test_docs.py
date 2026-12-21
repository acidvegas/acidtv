# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# tests/test_docs.py - the licence list and the clean-room record in web/tvos/

import re
import unittest

from sandbox import REPO, SandboxedTestCase


class TestDocs(SandboxedTestCase):
	def test_sources_list_each_driver_at_its_pinned_commit(self):
		text, script = (REPO / 'web/tvos/SOURCES.md').read_text(), (REPO / 'system/xbox-drivers.sh').read_text()

		for licence, constant in (('GPL-2.0', 'XONE_COMMIT'), ('GPL-3.0', 'XPADNEO_COMMIT')):
			commit = re.search(rf"^{constant}='([0-9a-f]{{40}})'", script, re.M).group(1)
			self.assertIn(commit, text)
			self.assertIn(licence, text)

		self.assertIn('never redistributed', text)

	def test_sources_have_the_fixed_headings(self):
		text = (REPO / 'web/tvos/SOURCES.md').read_text()

		for heading in ('# Third-party sources', '## Vendored files', '## Fetched or installed on the box, not in this repository'):
			self.assertIn(heading, text)

		self.assertIn('| File | Source | Licence | SHA-256 |', text)

	def test_clean_room_record_has_its_four_sections(self):
		text = (REPO / 'web/tvos/CLEANROOM.md').read_text()

		self.assertTrue(text.startswith('# Clean-room record'))

		for heading in ('## Sources', '## Observation', '## What was never done', '## Trademark notes'):
			self.assertIn(heading, text)

		self.assertRegex(text, r'https://developer\.apple\.com/\S+')

	def test_records_hold_no_identifiers(self):
		for name in ('web/tvos/CLEANROOM.md', 'web/tvos/SOURCES.md'):
			self.assertNoIdentifiers((REPO / name).read_text())


if __name__ == '__main__':
	unittest.main()
