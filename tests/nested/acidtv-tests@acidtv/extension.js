// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// tests/nested/acidtv-tests@acidtv/extension.js - lets the nested-shell checks call org.gnome.Shell.Eval, only ever loaded by tests/nested/run.sh

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class AcidTvTests extends Extension {
	enable() {
		global.context.unsafe_mode = true;
	}

	disable() {
		global.context.unsafe_mode = false;
	}
}
