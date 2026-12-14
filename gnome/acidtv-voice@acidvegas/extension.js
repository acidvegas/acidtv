// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// extension.js

import Clutter from 'gi://Clutter';
import Gio     from 'gi://Gio';
import GLib    from 'gi://GLib';
import St      from 'gi://St';

import * as Main   from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const WHISPER = GLib.build_filenamev([GLib.get_home_dir(), 'whisper.cpp/build/bin/whisper-cli']);
const MODEL   = GLib.build_filenamev([GLib.get_home_dir(), 'whisper.cpp/models/ggml-base.en.bin']);
const WAV     = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'acidtv-voice.wav']);
const NOISE   = /^\s*[\[(][^\])]*[\])]\s*$/; // Lines like [BLANK_AUDIO] or (music)

export default class VoiceExtension extends Extension {
	enable() {
		this._busy     = false;
		this._recorder = null;
		this._grab     = null;
		this._keyboard = Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);

		this._button = new St.Button({style: 'width: 84px; height: 84px; border-radius: 42px; background-color: rgba(10, 12, 20, 0.75); border: 2px solid rgba(0, 224, 255, 0.7);', reactive: true, can_focus: false, track_hover: true});
		this._button.set_child(new St.Icon({icon_name: 'audio-input-microphone-symbolic', icon_size: 40, style: 'color: #00e0ff;'}));
		this._button.connect('clicked', () => this._start());
		Main.layoutManager.addTopChrome(this._button); // Stays above fullscreen windows like the kiosk

		this._overlay = new St.Widget({reactive: true, visible: false, style: 'background-color: rgba(0, 0, 0, 0.55);', layout_manager: new Clutter.BinLayout()});
		this._label   = new St.Label({x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER, style: 'font-size: 48px; font-weight: bold; color: #ffffff; background-color: rgba(10, 12, 20, 0.9); border: 3px solid #00e0ff; border-radius: 28px; padding: 36px 60px;'});
		this._overlay.add_child(this._label);
		this._overlay.connect('button-release-event', () => {
			this._stop();
			return Clutter.EVENT_STOP;
		});
		Main.layoutManager.addTopChrome(this._overlay);

		this._monitors = Main.layoutManager.connect('monitors-changed', () => this._place());
		this._place();

		this._focus      = global.display.connect('notify::focus-window', () => this._visible());
		this._fullscreen = global.display.connect('in-fullscreen-changed', () => this._visible());
		this._visible();
	}

	disable() {
		Main.layoutManager.disconnect(this._monitors);
		global.display.disconnect(this._focus);
		global.display.disconnect(this._fullscreen);
		this._recorder?.force_exit();
		if (this._grab)
			Main.popModal(this._grab);
		this._button.destroy();
		this._overlay.destroy();
		this._keyboard = this._button = this._overlay = this._label = this._recorder = this._grab = null;
	}

	_visible() { // Out of the way while a game or video is fullscreen, the kiosk is fullscreen too but needs it
		const win = global.display.focus_window;
		this._button.visible = !(win && win.is_fullscreen() && !/firefox/i.test(win.get_wm_class() ?? ''));
	}

	_place() {
		const monitor = Main.layoutManager.primaryMonitor;
		this._button.set_position(monitor.x + 28, monitor.y + monitor.height - 84 - 28);
		this._overlay.set_position(monitor.x, monitor.y);
		this._overlay.set_size(monitor.width, monitor.height);
	}

	_hideOverlay() {
		if (this._grab) {
			Main.popModal(this._grab);
			this._grab = null;
		}
		this._overlay.hide();
		this._busy = false;
	}

	_start() {
		if (this._busy)
			return;
		this._busy = true;
		try {
			this._recorder = Gio.Subprocess.new(['pw-record', '--rate', '16000', '--channels', '1', '--format', 's16', WAV], Gio.SubprocessFlags.NONE);
		} catch (e) {
			this._busy = false;
			Main.notify('ACID TV Voice', `Could not start the mic: ${e.message}`);
			return;
		}
		this._label.text = 'Listening...  click anywhere to stop';
		this._overlay.show();
		this._grab = Main.pushModal(this._overlay); // The stop click lands here, not on the page underneath
	}

	_stop() {
		if (!this._recorder)
			return this._hideOverlay();
		const recorder = this._recorder;
		this._recorder   = null;
		this._label.text = 'Typing what you said...';
		recorder.send_signal(2); // SIGINT so pw-record finishes the wav file
		recorder.wait_async(null, () => this._transcribe());
	}

	_transcribe() {
		let whisper;
		try {
			whisper = Gio.Subprocess.new([WHISPER, '-m', MODEL, '-f', WAV, '-l', 'en', '-t', '4', '-nt', '-np'], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
		} catch (e) {
			this._hideOverlay();
			Main.notify('ACID TV Voice', `Speech-to-text failed: ${e.message}`);
			return;
		}
		whisper.communicate_utf8_async(null, null, (proc, result) => {
			let text = '';
			try {
				const [, out] = proc.communicate_utf8_finish(result);
				text = out.split('\n').filter(line => line.trim() && !NOISE.test(line)).map(line => line.trim()).join(' ').replace(/\.$/, '');
			} catch (e) {
				Main.notify('ACID TV Voice', `Speech-to-text failed: ${e.message}`);
			}
			GLib.unlink(WAV);
			this._hideOverlay();
			if (text) // Give focus a moment to return to the window before typing
				GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, () => {
					this._type(text);
					return GLib.SOURCE_REMOVE;
				});
			else
				Main.notify('ACID TV Voice', 'Did not catch that, try again');
		});
	}

	_type(text) {
		for (const char of text) {
			const keyval = Clutter.unicode_to_keysym(char.codePointAt(0));
			this._keyboard.notify_keyval(Clutter.get_current_event_time() * 1000, keyval, Clutter.KeyState.PRESSED);
			this._keyboard.notify_keyval(Clutter.get_current_event_time() * 1000, keyval, Clutter.KeyState.RELEASED);
		}
	}
}
