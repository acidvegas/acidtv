// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// extension.js

import Clutter from 'gi://Clutter';
import Gio     from 'gi://Gio';
import GLib    from 'gi://GLib';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const FOCUS  = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'acidtv-focus']); // Read by backkey.py and acidtv.py to see what is in front
const SOCKET = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'acidtv.sock']);  // acidtv.py sends phone remote keys and text here

export default class AcidTVExtension extends Extension {
	enable() {
		this._signal   = global.display.connect('notify::focus-window', () => this._write());
		this._keyboard = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
		this._clients  = new Set(); // Open connections, kept so they are not garbage collected mid read
		this._write();

		GLib.unlink(SOCKET);
		this._service = new Gio.SocketService();
		this._service.add_address(Gio.UnixSocketAddress.new(SOCKET), Gio.SocketType.STREAM, Gio.SocketProtocol.DEFAULT, null);
		this._service.connect('incoming', (service, connection) => {
			this._clients.add(connection);
			const stream = new Gio.DataInputStream({base_stream: connection.get_input_stream()});
			stream.read_line_async(GLib.PRIORITY_DEFAULT, null, (source, result) => {
				try {
					const [line] = source.read_line_finish_utf8(result);
					if (line)
						this._handle(JSON.parse(line));
				} catch (e) {
					console.warn(`acidtv: bad message: ${e.message}`);
				}
				connection.close(null);
				this._clients.delete(connection);
			});
			return false;
		});
		this._service.start();
	}

	disable() {
		global.display.disconnect(this._signal);
		this._service.stop();
		this._service.close();
		for (const connection of this._clients)
			connection.close(null);
		GLib.unlink(SOCKET);
		GLib.unlink(FOCUS);
		this._signal = this._service = this._keyboard = this._clients = null;
	}

	_handle(message) {
		const time = () => Clutter.get_current_event_time() * 1000;
		if (Array.isArray(message.keys)) { // Pressed together, released in reverse, like Alt+Left
			const keys = message.keys.map(name => Clutter[`KEY_${name}`]).filter(Boolean);
			for (const key of keys)
				this._keyboard.notify_keyval(time(), key, Clutter.KeyState.PRESSED);
			for (const key of keys.reverse())
				this._keyboard.notify_keyval(time(), key, Clutter.KeyState.RELEASED);
		}
		if (typeof message.text === 'string') {
			for (const char of message.text.slice(0, 500)) {
				const key = Clutter.unicode_to_keysym(char.codePointAt(0));
				this._keyboard.notify_keyval(time(), key, Clutter.KeyState.PRESSED);
				this._keyboard.notify_keyval(time(), key, Clutter.KeyState.RELEASED);
			}
		}
	}

	_write() {
		const win = global.display.focus_window;
		GLib.file_set_contents(FOCUS, win ? `${win.get_wm_class() ?? ''}\n${win.get_pid()}` : '');
	}
}
