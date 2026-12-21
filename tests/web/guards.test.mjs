// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// tests/web/guards.test.mjs - guards that read the shipped files and never run them

import {test}                      from 'node:test';
import assert                      from 'node:assert/strict';
import {readFileSync, readdirSync, statSync} from 'node:fs';
import {join}                      from 'node:path';
import vm                          from 'node:vm';

/** Every file under a folder, recursively */
const filesUnder = dir => readdirSync(dir, {recursive: true}).map(name => join(dir, name)).filter(file => statSync(file).isFile());

test('the shipped GNOME extensions never turn on unsafe mode or call Eval', () => {
	for (const file of filesUnder('gnome'))
		assert.doesNotMatch(readFileSync(file, 'utf8'), /unsafe_mode|\bEval\b/, file);
});

test('the shipped JSON files parse', () => {
	for (const file of ['config.example.json', 'web/phone.webmanifest', 'web/data/ansi.json', ...filesUnder('gnome').filter(f => f.endsWith('metadata.json'))])
		assert.doesNotThrow(() => JSON.parse(readFileSync(file, 'utf8')), file);
});

test('the page scripts parse as classic scripts', () => {
	for (const file of ['web/app.js', 'web/vendor/qrcode.js', 'docs/demo/mock.js'])
		assert.doesNotThrow(() => new vm.Script(readFileSync(file, 'utf8'), {filename: file}), file);
});
