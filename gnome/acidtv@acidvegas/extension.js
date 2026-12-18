// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// extension.js

import Clutter from 'gi://Clutter';
import Gio     from 'gi://Gio';
import GLib    from 'gi://GLib';

import * as Main   from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IDLE   = 30 * 1000 * 1000; // Microseconds the pointer sits still before the cursor hides, on every app and site
const FOCUS  = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'acidtv-focus']); // Read by remote.py and acidtv.py to see what is in front
const SOCKET = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'acidtv.sock']);  // acidtv.py sends phone remote keys, text and touchpad moves here, remote.py its prompts, HOME and voice

export default class AcidTVExtension extends Extension {
	enable() {
		this._signal   = global.display.connect('notify::focus-window', () => this._write());
		this._keyboard = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
		this._pointer  = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE); // The phone touchpad
		this._clients  = new Set(); // Open connections, kept so they are not garbage collected mid read
		this._write();

		this._cursor = global.backend.get_cursor_tracker();
		this._hidden = false;
		this._moved  = GLib.get_monotonic_time();
		this._poll   = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
			this._idle();
			return GLib.SOURCE_CONTINUE;
		});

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
		GLib.source_remove(this._poll);
		if (this._hidden)
			this._cursor.uninhibit_cursor_visibility();
		this._service.stop();
		this._service.close();
		for (const connection of this._clients)
			connection.close(null);
		GLib.unlink(SOCKET);
		GLib.unlink(FOCUS);
		this._signal = this._service = this._keyboard = this._pointer = this._clients = this._cursor = this._poll = null;
	}

	_idle() { // Polled, since the idle monitor stops counting while a video keeps the screen awake
		const [x, y] = global.get_pointer();
		const now    = GLib.get_monotonic_time();
		if (x !== this._x || y !== this._y) {
			[this._x, this._y, this._moved] = [x, y, now];
			if (this._hidden)
				this._cursor.uninhibit_cursor_visibility();
			this._hidden = false;
		} else if (!this._hidden && now - this._moved > IDLE) {
			this._cursor.inhibit_cursor_visibility();
			this._hidden = true;
		}
	}

	_kiosk() { // The window of the Firefox running ACID TV, not one opened on the desktop
		return global.get_window_actors().map(actor => actor.meta_window).find(win => {
			try {
				const args = new TextDecoder().decode(GLib.file_get_contents(`/proc/${win.get_pid()}/cmdline`)[1]);
				return args.includes('--kiosk') && args.includes('acidtv-profile');
			} catch (e) {
				return false;
			}
		});
	}

	_handle(message) {
		if (message.minimize === 'kiosk')
			this._kiosk()?.minimize();
		if (message.restore === 'kiosk') { // HOME brings ACID TV back after Desktop, and does nothing else on that press
			const win = this._kiosk();
			if (win?.minimized) {
				Main.activateWindow(win);
				return;
			}
		}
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
		const now = GLib.get_monotonic_time();
		if (Number.isFinite(message.dx) && Number.isFinite(message.dy))
			this._pointer.notify_relative_motion(now, Math.max(-500, Math.min(500, message.dx)), Math.max(-500, Math.min(500, message.dy)));
		if (message.click === 'left' || message.click === 'right') {
			const button = message.click === 'left' ? Clutter.BUTTON_PRIMARY : Clutter.BUTTON_SECONDARY;
			this._pointer.notify_button(now, button, Clutter.ButtonState.PRESSED);
			this._pointer.notify_button(now, button, Clutter.ButtonState.RELEASED);
		}
		if (message.scroll === 'up' || message.scroll === 'down')
			this._pointer.notify_discrete_scroll(now, message.scroll === 'up' ? Clutter.ScrollDirection.UP : Clutter.ScrollDirection.DOWN, Clutter.ScrollSource.WHEEL);
		if (typeof message.osd === 'string') // A prompt over whatever is in front, even a fullscreen game
			Main.osdWindowManager.showAll(Gio.ThemedIcon.new(message.icon === 'input-mouse-symbolic' ? message.icon : 'application-exit-symbolic'), message.osd.slice(0, 100));
		if (message.voice === true) { // The remote's voice button: starts listening like clicking the mic, a second press stops
			const voice = Main.extensionManager.lookup('acidtv-voice@acidvegas')?.stateObj;
			if (voice?._recorder)
				voice._stop();
			else
				voice?._start();
		}
		if (message.raise === 'firefox') { // A link sent from the phone opened in the kiosk, bring it in front of a game or the player
			const win = this._kiosk();
			if (win)
				Main.activateWindow(win);
		}
	}

	_write() {
		const win = global.display.focus_window;
		GLib.file_set_contents(FOCUS, win ? `${win.get_wm_class() ?? ''}\n${win.get_pid()}` : '');
	}
}
