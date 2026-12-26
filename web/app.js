// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// app.js

let items      = {};
let searchUrl  = '';
let toastTimer = null;
let idleSince  = Date.now();
let pad        = {}; // controller key -> time it may repeat
let local      = {root: 'movies', path: ''};
let localSeq   = 0; // Only the newest folder request may draw
let music      = {path: '', seq: 0}; // Folder open on the Music screen
let searchSeq  = 0; // Only the newest search may draw its results
let searchWait = null;
let roms       = {name: '', console: '', games: []};
let flashes    = {}; // indicator id -> timer that ends its input glow
let saver      = {name: 'ACID TV', face: false, glitch: {next: 0, until: 0, start: 0, kind: ''}, gen: 0, mode: '', font: ['Orbitron', '900'], scale: 1, slow: 0, x: 0, y: 0, dx: 1, dy: 1, color: 0, last: 0, rot: 0, flip: 0, history: [], trailUntil: 0, nextEffect: 0, graceUntil: 0};
let weather    = {kind: '', drops: [], flash: 0, nextFlash: 0, running: false}; // Home screen rain or snow
let saverTimer = null; // Switches the screensaver to its next mode
let ansiFonts  = []; // TheDraw font glyphs from the tdfiglet collection, from data/ansi.json
let audio      = null; // Web Audio context for the UI sounds, made on first use
let hovered    = null; // Last element the pointer sounded on
let config     = {units: 'f', clock: '12', setup: true}; // Temperature units, clock style and whether the first run setup is done
let settings   = null; // Last answer from api/settings while the Settings screen is open
let settingsTab = 'location';
let wizard     = -1; // Step of the first run setup, -1 when it is not running
let browsing   = null; // Folder picker in Settings: {title, path, data, pick}
let wizardShown = false; // The first run setup opens by itself once per page load
let oskDone    = null; // What Done on the on-screen keyboard does
let errorsShown = new Set(); // config.json problems already shown
let learn      = null; // Waiting for remote buttons from remote.py: {mode: setup or bind, step, since, device, buttons, last}
let picking    = null; // Picking what a remote button does: {press, step: press or hold, binding}
let padPointer = null; // Pointer position when the highlight last moved, so air mouse jitter does not clear it
let theme      = 'acid'; // Look picked in Settings, set by loadItems
let themeGen   = 0; // Bumped on every theme change so the old background stops drawing
let itemsText  = ''; // Last answer from api/items, so checking for new games only redraws when something changed
let themeFocus = null; // Tile the banner shows, the PS2 orbs circle it

const SAVER_NAMES = ['ACID TV', 'ACID TV', 'ACID TV', 'HACK THE PLANET']; // What the saver spells out, picked again on every mode change
const SAVER_FONTS = [['Orbitron', '900'], ['Monoton', '400'], ['Bungee Shade', '400'], ['Rubik Glitch', '400'], ['Press Start 2P', '400'], ['VT323', '400'], ['Audiowide', '400'], ['Faster One', '400'], ['Nabla', '400'], ['Zen Dots', '400'], ['Major Mono Display', '400'], ['Silkscreen', '400'], ['Rubik Wet Paint', '400'], ['Bungee Inline', '400'], ['Tilt Prism', '400']]; // Display fonts the saver picks from for ACID TV
const CGA   = ['#000000', '#0000aa', '#00aa00', '#00aaaa', '#aa0000', '#aa00aa', '#aa5500', '#aaaaaa', '#555555', '#5555ff', '#55ff55', '#55ffff', '#ff5555', '#ff55ff', '#ffff55', '#ffffff'];
const FACE  = Object.assign(new Image(), {src: 'img/acid.png'}); // The old pixel face, sometimes drawn instead of the skull
const SKULL = new Path2D('M12 2.5c-4.7 0-8 3.2-8 7.6 0 2.5 1.1 4.3 2.8 5.4V19a1.5 1.5 0 0 0 1.5 1.5h7.4a1.5 1.5 0 0 0 1.5-1.5v-3.5c1.7-1.1 2.8-2.9 2.8-5.4 0-4.4-3.3-7.6-8-7.6zM10.7 10.8a1.8 1.8 0 1 0-3.6 0a1.8 1.8 0 1 0 3.6 0M16.9 10.8a1.8 1.8 0 1 0-3.6 0a1.8 1.8 0 1 0 3.6 0M12 13.6l-1.1 2.1h2.2zM10 20.5v-2.3M12 20.5v-2.3M14 20.5v-2.3');
const SAVER_MODES = { // Canvas screensaver modes: each picks its own random settings in init so no two runs look the same
	stamp: {
		init(s) {
			s.checker = Math.random() < 0.5;
			s.cols    = 4 + Math.floor(Math.random() * 5);
			s.rows    = Math.max(2, Math.round(s.cols * s.h / s.w));
			s.cells   = [];
			s.every   = 0.08 + Math.random() * 0.25;
			s.wait    = 0;
			s.hues    = [Math.random() * 360, Math.random() * 360];
			s.fade    = Math.random() < 0.5;
		},
		frame(s, ctx, dt, t) {
			if (s.fade)
				fadeCanvas(ctx, s, 0.015);
			s.wait -= dt;
			if (s.wait > 0)
				return;
			s.wait = s.every;
			if (s.checker) { // Fill a grid in checker order, two colours, then start over with new colours
				if (!s.cells.length) {
					for (let pass = 0; pass < 2; pass++)
						for (let r = 0; r < s.rows; r++)
							for (let c = 0; c < s.cols; c++)
								if ((r + c) % 2 === pass)
									s.cells.push([c, r]);
					s.hues = [Math.random() * 360, Math.random() * 360];
					fadeCanvas(ctx, s, 1);
				}
				const [c, r] = s.cells.shift();
				const size   = Math.min(s.w / s.cols, s.h / s.rows) * 0.6;
				drawLogo(ctx, (c + 0.5) * s.w / s.cols, (r + 0.5) * s.h / s.rows - size * 0.25, size, `hsl(${s.hues[(r + c) % 2]}, 100%, 60%)`, 0, true);
			} else {
				const size = s.h * (0.06 + Math.random() * 0.22);
				drawLogo(ctx, Math.random() * s.w, Math.random() * s.h, size, `hsl(${Math.random() * 360}, 100%, 60%)`, (Math.random() - 0.5) * 1.2, true);
			}
		},
	},
	vortex: {
		init(s) {
			s.items = Array.from({length: 40 + Math.floor(Math.random() * 40)}, () => ({a: Math.random() * 6.28, r: Math.random()}));
			s.dir   = Math.random() < 0.5 ? 1 : -1;
			s.speed = 0.5 + Math.random() * 1.2;
			s.trail = 0.08 + Math.random() * 0.2;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, s.trail);
			const cx = s.w / 2, cy = s.h / 2, max = Math.hypot(cx, cy);
			for (const it of s.items) {
				it.r -= dt * 0.08 * s.speed * (0.4 + it.r);
				it.a += dt * s.dir * s.speed * (0.4 + 1.6 / (it.r * 4 + 0.3));
				if (it.r < 0.03) {
					it.r = 1;
					it.a = Math.random() * 6.28;
				}
				const d = it.r * max;
				drawLogo(ctx, cx + Math.cos(it.a) * d, cy + Math.sin(it.a) * d, s.h * 0.02 + it.r * s.h * 0.12, `hsl(${(it.r * 300 + t * 60) % 360}, 100%, 60%)`, it.a + 1.57, false);
			}
			glitchLogo(ctx, cx, cy - s.h * 0.08, s.h * 0.2, `hsl(${t * 90 % 360}, 100%, 65%)`, Math.sin(t) * 0.3, true);
		},
	},
	tunnel: {
		init(s) {
			s.rings = Array.from({length: 14}, (_, i) => ({z: (i + 1) / 14}));
			s.count = 6 + Math.floor(Math.random() * 8);
			s.twist = (Math.random() - 0.5) * 3;
			s.speed = 0.15 + Math.random() * 0.25;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, 0.35);
			const cx = s.w / 2 + Math.sin(t * 0.7) * s.w * 0.08, cy = s.h / 2 + Math.cos(t * 0.5) * s.h * 0.08;
			s.rings.sort((a, b) => b.z - a.z);
			for (const ring of s.rings) {
				ring.z -= dt * s.speed;
				if (ring.z <= 0.05)
					ring.z += 1;
				const radius = s.h * 0.12 / ring.z, size = s.h * 0.025 / ring.z;
				for (let i = 0; i < s.count; i++) {
					const a = i / s.count * 6.28 + t * s.twist * 0.3 + ring.z * s.twist;
					drawLogo(ctx, cx + Math.cos(a) * radius, cy + Math.sin(a) * radius, size, `hsl(${(ring.z * 360 + t * 80) % 360}, 100%, 60%)`, a + 1.57, false, Math.min(1, (1 - ring.z) * 2));
				}
			}
			centerLogo(ctx, s, t);
		},
	},
	plasma: {
		init(s) {
			s.small = document.createElement('canvas');
			s.small.width  = 192;
			s.small.height = 108;
			s.img   = s.small.getContext('2d').createImageData(192, 108);
			s.f     = [0.03 + Math.random() * 0.05, 0.03 + Math.random() * 0.05, 0.02 + Math.random() * 0.04, 0.5 + Math.random()];
		},
		frame(s, ctx, dt, t) {
			const data = s.img.data, [fa, fb, fc, sp] = s.f;
			for (let y = 0, i = 0; y < 108; y++)
				for (let x = 0; x < 192; x++, i += 4) {
					const v = Math.sin(x * fa + t * sp) + Math.sin(y * fb - t * sp * 0.8) + Math.sin((x + y) * fc + t) + Math.sin(Math.hypot(x - 96, y - 54) * 0.08 - t * 1.5);
					data[i]     = 128 + 127 * Math.sin(v * 3.14 + t);
					data[i + 1] = 128 + 127 * Math.sin(v * 3.14 + t + 2.09);
					data[i + 2] = 128 + 127 * Math.sin(v * 3.14 + t + 4.19);
					data[i + 3] = 255;
				}
			s.small.getContext('2d').putImageData(s.img, 0, 0);
			ctx.imageSmoothingEnabled = true;
			ctx.drawImage(s.small, 0, 0, s.w, s.h);
			ctx.fillStyle = 'rgba(0, 0, 0, 0.25)';
			ctx.fillRect(0, 0, s.w, s.h);
			glitchLogo(ctx, s.w / 2, s.h * 0.42 + Math.sin(t * 1.3) * s.h * 0.04, s.h * 0.3, '#ffffff', Math.sin(t * 0.6) * 0.15, true);
		},
	},
	kaleido: {
		init(s) {
			s.n     = 2 * (3 + Math.floor(Math.random() * 5));
			s.dots  = Array.from({length: 3 + Math.floor(Math.random() * 3)}, () => ({p: Math.random() * 6.28, q: Math.random() * 6.28, fx: 0.3 + Math.random(), fy: 0.3 + Math.random()}));
			s.trail = 0.04 + Math.random() * 0.1;
			s.spin  = (Math.random() - 0.5) * 0.8;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, s.trail);
			ctx.save();
			ctx.translate(s.w / 2, s.h / 2);
			ctx.rotate(t * s.spin);
			for (let i = 0; i < s.n; i++) {
				ctx.save();
				ctx.rotate(i * 6.28 / s.n);
				if (i % 2)
					ctx.scale(1, -1); // Mirror every other slice like a real kaleidoscope
				for (const [k, d] of s.dots.entries()) {
					const x = (0.15 + 0.25 * (1 + Math.sin(t * d.fx + d.p))) * s.h, y = 0.12 * s.h * Math.sin(t * d.fy + d.q);
					drawLogo(ctx, x, y, s.h * (0.04 + 0.03 * Math.sin(t + k)), `hsl(${(t * 50 + k * 70 + i * 8) % 360}, 100%, 60%)`, t + k, false);
				}
				ctx.restore();
			}
			ctx.restore();
			centerLogo(ctx, s, t);
		},
	},
	warp: {
		init(s) {
			s.stars = Array.from({length: 70}, () => ({x: Math.random() * 2 - 1, y: Math.random() * 2 - 1, z: Math.random()}));
			s.speed = 0.25 + Math.random() * 0.5;
			s.hue   = Math.random() * 360;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, 0.3);
			for (const st of s.stars) {
				st.z -= dt * s.speed;
				if (st.z <= 0.02) {
					st.x = Math.random() * 2 - 1;
					st.y = Math.random() * 2 - 1;
					st.z = 1;
				}
				const x = s.w / 2 + st.x / st.z * s.w * 0.25, y = s.h / 2 + st.y / st.z * s.h * 0.25;
				drawLogo(ctx, x, y, s.h * 0.012 / st.z, `hsl(${(s.hue + st.z * 200 + t * 30) % 360}, 100%, 65%)`, t * st.x, false, Math.min(1, (1 - st.z) * 3));
			}
			centerLogo(ctx, s, t);
		},
	},
	swarm: {
		init(s) {
			s.bugs = Array.from({length: 12 + Math.floor(Math.random() * 20)}, () => ({x: Math.random() * s.w, y: Math.random() * s.h, dx: (Math.random() - 0.5) * s.h * 0.6, dy: (Math.random() - 0.5) * s.h * 0.6, size: s.h * (0.04 + Math.random() * 0.08), hue: Math.random() * 360, spin: (Math.random() - 0.5) * 4, a: 0}));
			s.trail = 0.05 + Math.random() * 0.25;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, s.trail);
			for (const b of s.bugs) {
				b.x += b.dx * dt;
				b.y += b.dy * dt;
				b.a += b.spin * dt;
				if (b.x < 0 || b.x > s.w) { b.dx *= -1; b.hue = (b.hue + 70) % 360; }
				if (b.y < 0 || b.y > s.h) { b.dy *= -1; b.hue = (b.hue + 70) % 360; }
				drawLogo(ctx, b.x, b.y, b.size, `hsl(${b.hue}, 100%, 60%)`, b.a, false);
			}
			centerLogo(ctx, s, t);
		},
	},
	matrix: {
		init(s) {
			s.size  = Math.round(s.h * (0.025 + Math.random() * 0.02));
			s.cols  = Array.from({length: Math.ceil(s.w / s.size)}, () => Math.random() * -50);
			s.chars = 'ACIDTV☠01アシッドテレビ';
			s.hue   = Math.random() < 0.5 ? 130 : Math.random() * 360;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, 0.08);
			ctx.font      = `700 ${s.size}px Orbitron, monospace`;
			ctx.fillStyle = `hsl(${s.hue}, 100%, 60%)`;
			s.cols.forEach((y, i) => {
				if (y > 0)
					ctx.fillText(s.chars[Math.floor(Math.random() * s.chars.length)], i * s.size, y * s.size);
				s.cols[i] = y > s.h / s.size && Math.random() < 0.03 ? 0 : y + dt * 18;
			});
			glitchLogo(ctx, s.w / 2, s.h * 0.4, s.h * 0.28, '#ffffff', 0, true);
		},
	},
	spiro: {
		init(s) {
			s.a = 1 + Math.floor(Math.random() * 5);
			s.b = 2 + Math.floor(Math.random() * 6);
			s.p = Math.random() * 6.28;
			s.k = 0.2 + Math.random() * 0.5;
		},
		frame(s, ctx, dt, t) {
			fadeCanvas(ctx, s, 0.01);
			for (let i = 0; i < 3; i++) { // A few steps per frame so the trail stays smooth
				const u = t * s.k + i * 0.01;
				const x = s.w / 2 + Math.sin(u * s.a + s.p) * s.w * 0.4, y = s.h / 2 + Math.sin(u * s.b) * s.h * 0.38;
				drawLogo(ctx, x, y, s.h * 0.08, `hsl(${t * 40 % 360}, 100%, 60%)`, u * 3, false);
			}
			centerLogo(ctx, s, t);
		},
	},
	feedback: {
		init(s) {
			s.buf  = document.createElement('canvas');
			s.buf.width  = s.w;
			s.buf.height = s.h;
			s.rot  = (Math.random() - 0.5) * 0.05;
			s.zoom = 1.01 + Math.random() * 0.04;
			s.hue  = 3 + Math.random() * 10;
		},
		frame(s, ctx, dt, t) { // Video feedback: the last frame, zoomed, turned and recoloured, under the new one
			const b = s.buf.getContext('2d');
			b.clearRect(0, 0, s.w, s.h);
			b.drawImage(ctx.canvas, 0, 0);
			fadeCanvas(ctx, s, 0.06);
			ctx.save();
			ctx.translate(s.w / 2, s.h / 2);
			ctx.rotate(s.rot);
			ctx.scale(s.zoom, s.zoom);
			ctx.filter = `hue-rotate(${s.hue}deg)`;
			ctx.drawImage(s.buf, -s.w / 2, -s.h / 2);
			ctx.restore();
			for (let i = 0; i < 3; i++)
				drawLogo(ctx, s.w / 2 + Math.sin(t * 1.3 + i * 2.1) * s.w * 0.3, s.h / 2 + Math.cos(t * 1.7 + i * 2.1) * s.h * 0.3, s.h * 0.05, `hsl(${(t * 90 + i * 120) % 360}, 100%, 60%)`, t * 2, false);
			centerLogo(ctx, s, t);
		},
	},
	julia: {
		init(s) {
			s.small = document.createElement('canvas');
			s.small.width  = 240;
			s.small.height = 135;
			s.img   = s.small.getContext('2d').createImageData(240, 135);
			s.speed = 0.08 + Math.random() * 0.12;
			s.r     = 0.7 + Math.random() * 0.12;
		},
		frame(s, ctx, dt, t) { // Julia set whose constant circles slowly, so the fractal keeps morphing
			const data = s.img.data, cr = s.r * Math.cos(t * s.speed + 1), ci = s.r * Math.sin(t * s.speed + 1), shift = t * 40;
			for (let py = 0, i = 0; py < 135; py++)
				for (let px = 0; px < 240; px++, i += 4) {
					let x = (px - 120) / 60, y = (py - 67.5) / 60, n = 0;
					while (n < 40 && x * x + y * y < 4) {
						const nx = x * x - y * y + cr;
						y = 2 * x * y + ci;
						x = nx;
						n++;
					}
					const [r, g, b] = rainbow(n * 9 + shift);
					const k = n === 40 ? 0 : 1;
					data[i] = r * k; data[i + 1] = g * k; data[i + 2] = b * k; data[i + 3] = 255;
				}
			s.small.getContext('2d').putImageData(s.img, 0, 0);
			ctx.drawImage(s.small, 0, 0, s.w, s.h);
			centerLogo(ctx, s, t);
		},
	},
	moire: {
		init(s) {
			s.gap   = s.h * (0.02 + Math.random() * 0.025);
			s.speed = 0.3 + Math.random() * 0.6;
		},
		frame(s, ctx, dt, t) { // Two sets of rings drifting over each other make interference patterns
			fadeCanvas(ctx, s, 1);
			ctx.save();
			ctx.lineWidth = s.gap / 2;
			ctx.globalCompositeOperation = 'lighter';
			const centers = [[0.5 + Math.sin(t * s.speed) * 0.2, 0.5 + Math.cos(t * s.speed * 0.7) * 0.2], [0.5 - Math.sin(t * s.speed * 0.8) * 0.2, 0.5 - Math.cos(t * s.speed) * 0.2]];
			centers.forEach(([cx, cy], k) => {
				ctx.strokeStyle = `hsl(${(t * 40 + k * 180) % 360}, 100%, 50%)`;
				for (let r = s.gap; r < s.w; r += s.gap) {
					ctx.beginPath();
					ctx.arc(cx * s.w, cy * s.h, r, 0, 6.28);
					ctx.stroke();
				}
			});
			ctx.restore();
			centerLogo(ctx, s, t);
		},
	},
	spiral: {
		init(s) {
			s.arms  = 6 + 2 * Math.floor(Math.random() * 6);
			s.twist = Math.random() < 0.25 ? 0 : (Math.random() < 0.5 ? -1 : 1) * (2 + Math.random() * 6); // 0 makes a 60s sunburst
			s.speed = (Math.random() < 0.5 ? -1 : 1) * (0.3 + Math.random() * 0.8);
			s.hues  = [Math.random() * 360, Math.random() * 360];
		},
		frame(s, ctx, dt, t) { // Hypnotic spiral arms in two shifting colours
			const max = Math.hypot(s.w, s.h) / 2, step = Math.PI / s.arms;
			for (let i = 0; i < s.arms * 2; i++) {
				const a0 = i * step + t * s.speed;
				ctx.beginPath();
				ctx.moveTo(s.w / 2, s.h / 2);
				for (let r = 0; r <= 1; r += 0.05)
					ctx.lineTo(s.w / 2 + Math.cos(a0 + s.twist * r) * r * max, s.h / 2 + Math.sin(a0 + s.twist * r) * r * max);
				for (let r = 1; r >= 0; r -= 0.05)
					ctx.lineTo(s.w / 2 + Math.cos(a0 + step + s.twist * r) * r * max, s.h / 2 + Math.sin(a0 + step + s.twist * r) * r * max);
				ctx.fillStyle = `hsl(${(s.hues[i % 2] + t * 30) % 360}, 100%, ${i % 2 ? 12 : 50}%)`;
				ctx.fill();
			}
			centerLogo(ctx, s, t);
		},
	},
	wavetext: {
		init(s) {
			s.amp   = s.h * (0.04 + Math.random() * 0.06);
			s.echo  = 4 + Math.floor(Math.random() * 6);
			s.speed = 1.5 + Math.random() * 2;
		},
		frame(s, ctx, dt, t) { // Giant ACID TV letters riding a sine wave with rainbow echoes behind them
			fadeCanvas(ctx, s, 0.3);
			const text = saver.name;
			ctx.save();
			ctx.font         = fontFor(s.h * 0.2);
			ctx.font         = fontFor(Math.min(s.h * 0.2, s.h * 0.2 * s.w * 0.92 / ctx.measureText(text).width));
			ctx.textBaseline = 'middle';
			const widths = [...text].map(ch => ctx.measureText(ch).width), total = widths.reduce((a, b) => a + b, 0);
			for (let e = s.echo; e >= 0; e--) {
				let x = (s.w - total) / 2;
				[...text].forEach((ch, i) => {
					const y = s.h * 0.62 + Math.sin(t * s.speed - e * 0.25 + i * 0.7) * s.amp;
					ctx.fillStyle = e ? `hsla(${(t * 80 + i * 30 + e * 25) % 360}, 100%, 55%, ${0.6 - e * 0.05})` : '#ffffff';
					ctx.fillText(ch, x + e * s.h * 0.006, y + e * s.h * 0.008);
					x += widths[i];
				});
			}
			ctx.restore();
			glitchLogo(ctx, s.w / 2, s.h * 0.24, s.h * 0.24, `hsl(${t * 60 % 360}, 100%, 65%)`, Math.sin(t) * 0.15, false);
		},
	},
	vhs: {
		init(s) {
			s.bar  = Math.random();
			s.hue  = Math.random() * 360;
		},
		frame(s, ctx, dt, t) { // Broken VHS tape: sliced and shifted picture, colour split, scanlines, snow and a rolling bar
			fadeCanvas(ctx, s, 1);
			const size = s.h * 0.32, cx = s.w / 2, cy = s.h * 0.4;
			ctx.save();
			ctx.globalCompositeOperation = 'lighter';
			const split = s.h * (0.004 + (Math.random() < 0.1 ? 0.02 : 0));
			drawLogo(ctx, cx - split, cy, size, '#ff0040', 0, true);
			drawLogo(ctx, cx + split, cy, size, '#00e5ff', 0, true);
			drawLogo(ctx, cx, cy + split / 2, size, `hsl(${s.hue}, 100%, 45%)`, 0, true);
			ctx.restore();
			for (let i = 0; i < 6; i++) { // Tear a few bands sideways
				if (Math.random() < 0.5)
					continue;
				const y = Math.random() * s.h, hh = s.h * (0.01 + Math.random() * 0.05), shift = (Math.random() - 0.5) * s.w * 0.08;
				ctx.drawImage(ctx.canvas, 0, y, s.w, hh, shift, y, s.w, hh);
			}
			ctx.fillStyle = 'rgba(0, 0, 0, 0.35)';
			for (let y = 0; y < s.h; y += 4)
				ctx.fillRect(0, y, s.w, 2);
			ctx.fillStyle = 'rgba(255, 255, 255, 0.5)';
			for (let i = 0; i < 300; i++)
				ctx.fillRect(Math.random() * s.w, Math.random() * s.h, 2, 2);
			s.bar = (s.bar + dt * 0.15) % 1.2;
			ctx.fillStyle = 'rgba(255, 255, 255, 0.06)';
			ctx.fillRect(0, (s.bar - 0.1) * s.h, s.w, s.h * 0.08);
		},
	},
	synthwave: {
		init(s) {
			s.speed = 0.4 + Math.random() * 0.8;
			s.hue   = [300, 280, 330, 190][Math.floor(Math.random() * 4)];
			s.peaks = Array.from({length: 14}, () => Math.random());
		},
		frame(s, ctx, dt, t) { // Outrun: striped sun, neon mountains and a grid rushing at you
			const horizon = s.h * 0.62;
			const sky = ctx.createLinearGradient(0, 0, 0, horizon);
			sky.addColorStop(0, '#05010f');
			sky.addColorStop(1, `hsl(${s.hue}, 80%, 22%)`);
			ctx.fillStyle = sky;
			ctx.fillRect(0, 0, s.w, horizon);
			const sun = ctx.createLinearGradient(0, horizon - s.h * 0.42, 0, horizon);
			sun.addColorStop(0, '#ffe066');
			sun.addColorStop(1, '#ff2a8a');
			ctx.fillStyle = sun;
			ctx.beginPath();
			ctx.arc(s.w / 2, horizon, s.h * 0.3, Math.PI, 0);
			ctx.fill();
			ctx.fillStyle = `hsl(${s.hue}, 80%, 14%)`;
			for (let i = 0; i < 7; i++) { // Gaps across the lower half of the sun
				const y = horizon - s.h * 0.14 + i * s.h * 0.022 + ((t * 20) % (s.h * 0.022));
				ctx.fillRect(s.w / 2 - s.h * 0.3, y, s.h * 0.6, s.h * 0.004 + i * s.h * 0.0016);
			}
			ctx.fillStyle = '#0a0216';
			ctx.beginPath();
			ctx.moveTo(0, horizon);
			s.peaks.forEach((p, i) => ctx.lineTo(i / (s.peaks.length - 1) * s.w, horizon - p * s.h * 0.12 * (Math.abs(i / (s.peaks.length - 1) - 0.5) * 2)));
			ctx.lineTo(s.w, horizon);
			ctx.fill();
			ctx.fillStyle = '#05010f';
			ctx.fillRect(0, horizon, s.w, s.h - horizon);
			ctx.strokeStyle = `hsl(${s.hue}, 100%, 60%)`;
			ctx.lineWidth   = Math.max(1, s.h * 0.002);
			for (let i = -20; i <= 20; i++) { // Lines to the vanishing point
				ctx.beginPath();
				ctx.moveTo(s.w / 2 + i * s.w * 0.012, horizon);
				ctx.lineTo(s.w / 2 + i * s.w * 0.15, s.h);
				ctx.stroke();
			}
			const shift = (t * s.speed) % 1;
			for (let i = 0; i < 14; i++) { // Cross lines bunch up toward the horizon
				const y = horizon + Math.pow((i + shift) / 14, 2.2) * (s.h - horizon);
				ctx.beginPath();
				ctx.moveTo(0, y);
				ctx.lineTo(s.w, y);
				ctx.stroke();
			}
			glitchLogo(ctx, s.w / 2, s.h * 0.13, s.h * 0.2, '#ffffff', Math.sin(t) * 0.08, true);
		},
	},
	torus: {
		init(s) {
			s.pts = [];
			for (let i = 0; i < 48; i++)
				for (let j = 0; j < 20; j++)
					s.pts.push([i / 48 * 6.28, j / 20 * 6.28]);
			s.ax = 0.3 + Math.random() * 0.6;
			s.ay = 0.2 + Math.random() * 0.5;
		},
		frame(s, ctx, dt, t) { // Spinning donut of rainbow dots with the logo in the hole
			fadeCanvas(ctx, s, 0.35);
			const ca = Math.cos(t * s.ax), sa = Math.sin(t * s.ax), cb = Math.cos(t * s.ay), sb = Math.sin(t * s.ay), scale = s.h * 0.28;
			for (const [u, v] of s.pts) {
				let x = (1 + 0.42 * Math.cos(v)) * Math.cos(u), y = (1 + 0.42 * Math.cos(v)) * Math.sin(u), z = 0.42 * Math.sin(v);
				[y, z] = [y * ca - z * sa, y * sa + z * ca];
				[x, z] = [x * cb + z * sb, -x * sb + z * cb];
				const p = 3 / (3 + z);
				ctx.fillStyle = `hsl(${(u * 57 + t * 60) % 360}, 100%, ${45 + z * 20}%)`;
				ctx.fillRect(s.w / 2 + x * scale * p, s.h / 2 + y * scale * p, s.h * 0.007 * p, s.h * 0.007 * p);
			}
			glitchLogo(ctx, s.w / 2, s.h * 0.45, s.h * 0.12, '#ffffff', 0, true);
		},
	},
	particles: {
		init(s) {
			const off = document.createElement('canvas'), w = 320, h = 180, g = off.getContext('2d');
			off.width  = w;
			off.height = h;
			drawLogo(g, w / 2, h * 0.3, h * 0.36, '#ffffff', 0, false);
			g.fillStyle    = '#ffffff';
			g.font         = fontFor(h * 0.2);
			g.textAlign    = 'center';
			g.textBaseline = 'middle';
			g.fillText(saver.name, w / 2, h * 0.78, w * 0.96);
			const px = g.getImageData(0, 0, w, h).data;
			s.dots = [];
			for (let y = 0; y < h; y += 2)
				for (let x = 0; x < w; x += 2)
					if (px[(y * w + x) * 4 + 3] > 128)
						s.dots.push({tx: x / w * s.w, ty: y / h * s.h, x: Math.random() * s.w, y: Math.random() * s.h, vx: 0, vy: 0});
		},
		frame(s, ctx, dt, t) { // The logo and name assemble out of dust, hold, then blow apart
			fadeCanvas(ctx, s, 0.25);
			const size = s.h * 0.006, boom = t > 6.5;
			for (const d of s.dots) {
				if (boom) {
					if (!d.vx && !d.vy) {
						const a = Math.atan2(d.ty - s.h / 2, d.tx - s.w / 2);
						d.vx = Math.cos(a) * s.h * (0.3 + Math.random());
						d.vy = Math.sin(a) * s.h * (0.3 + Math.random());
					}
					d.x += d.vx * dt;
					d.y += d.vy * dt;
				} else {
					d.x += (d.tx - d.x) * Math.min(1, dt * 2.5);
					d.y += (d.ty - d.y) * Math.min(1, dt * 2.5);
				}
				ctx.fillStyle = `hsl(${(d.tx / s.w * 300 + t * 60) % 360}, 100%, 60%)`;
				ctx.fillRect(d.x, d.y, size, size);
			}
		},
	},
	metaballs: {
		init(s) {
			s.small  = document.createElement('canvas');
			s.small.width  = 192;
			s.small.height = 108;
			s.img    = s.small.getContext('2d').createImageData(192, 108);
			s.mirror = Math.random() < 0.4; // Mirrored halves look like a Rorschach ink blot
			s.balls  = Array.from({length: 4 + Math.floor(Math.random() * 4)}, () => ({p: Math.random() * 6.28, q: Math.random() * 6.28, fx: 0.3 + Math.random() * 0.7, fy: 0.3 + Math.random() * 0.7, r: 12 + Math.random() * 14}));
		},
		frame(s, ctx, dt, t) { // Blobs that melt into each other, coloured in rainbow contour bands
			const data = s.img.data, pos = s.balls.map(b => [96 + Math.sin(t * b.fx + b.p) * 80, 54 + Math.cos(t * b.fy + b.q) * 45, b.r * b.r]);
			for (let y = 0, i = 0; y < 108; y++)
				for (let x = 0; x < 192; x++, i += 4) {
					const xx = s.mirror && x > 96 ? 192 - x : x;
					let f = 0;
					for (const [bx, by, r2] of pos)
						f += r2 / ((xx - bx) * (xx - bx) + (y - by) * (y - by) + 1);
					const [r, g, b] = rainbow(f * 60 + t * 80);
					const k = f > 1 ? 1 : f * f * 0.6;
					data[i] = r * k; data[i + 1] = g * k; data[i + 2] = b * k; data[i + 3] = 255;
				}
			s.small.getContext('2d').putImageData(s.img, 0, 0);
			ctx.drawImage(s.small, 0, 0, s.w, s.h);
			centerLogo(ctx, s, t);
		},
	},
	scope: {
		init(s) {
			s.a = 2 + Math.floor(Math.random() * 5);
			s.b = 3 + Math.floor(Math.random() * 5);
			s.drift = 0.2 + Math.random() * 0.5;
		},
		frame(s, ctx, dt, t) { // Glowing oscilloscope Lissajous curves
			fadeCanvas(ctx, s, 0.15);
			ctx.save();
			ctx.lineCap = 'round';
			for (const [width, alpha] of [[s.h * 0.02, 0.15], [s.h * 0.004, 1]]) {
				ctx.lineWidth = width;
				for (let seg = 0; seg < 12; seg++) {
					ctx.beginPath();
					for (let k = 0; k <= 60; k++) {
						const u = (seg * 60 + k) / 720 * 6.28;
						const x = s.w / 2 + Math.sin(u * s.a + t * s.drift) * s.w * 0.42, y = s.h / 2 + Math.sin(u * s.b) * s.h * 0.42;
						k ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
					}
					ctx.strokeStyle = `hsla(${(seg * 30 + t * 60) % 360}, 100%, 60%, ${alpha})`;
					ctx.stroke();
				}
			}
			ctx.restore();
			centerLogo(ctx, s, t);
		},
	},
	ansi: {
		init(s) {
			s.font  = ansiFont();
			s.cols  = Array.from({length: 64}, () => ({y: Math.random() * -1, speed: 0.1 + Math.random() * 0.4, ch: '░▒▓█▄▀■'[Math.floor(Math.random() * 7)], c: 1 + Math.floor(Math.random() * 15)}));
			s.amp   = Math.random() < 0.3 ? 0 : s.h * (0.01 + Math.random() * 0.03);
			s.speed = 1 + Math.random() * 2;
		},
		frame(s, ctx, dt, t) { // TheDraw ANSI font logo waving over falling CGA blocks
			fadeCanvas(ctx, s, 0.2);
			const cell = s.w / 64;
			ctx.font         = `${cell}px "DejaVu Sans Mono", monospace`;
			ctx.textBaseline = 'top';
			for (const [i, col] of s.cols.entries()) {
				col.y += dt * col.speed;
				if (col.y > 1.05)
					Object.assign(col, {y: -0.05, c: 1 + Math.floor(Math.random() * 15)});
				ctx.fillStyle = CGA[col.c];
				ctx.globalAlpha = 0.5;
				ctx.fillText(col.ch, i * cell, col.y * s.h);
			}
			ctx.globalAlpha = 1;
			const art = ansiArt(s.font, saver.name), w = Math.min(s.w * 0.86, s.h * 0.4 * art.width / art.height), h = w * art.height / art.width, x = (s.w - w) / 2, y = s.h * 0.5 - h / 2;
			ctx.imageSmoothingEnabled = false;
			const slices = 48;
			for (let i = 0; i < slices; i++) { // Vertical strips, each lifted by a sine wave
				const sx = i / slices * art.width, sw = art.width / slices;
				ctx.drawImage(art, sx, 0, sw, art.height, x + i / slices * w, y + Math.sin(t * s.speed + i * 0.25) * s.amp, w / slices + 1, h);
			}
			ctx.imageSmoothingEnabled = true;
			ctx.textAlign    = 'center';
			ctx.fillStyle    = '#ffffff';
			ctx.font         = `700 ${s.h * 0.07}px Orbitron`;
			ctx.fillText(timeFormat.format(new Date()), s.w / 2, s.h * 0.82);
			ctx.textAlign    = 'start';
			glitchLogo(ctx, s.w / 2, s.h * 0.14, s.h * 0.2, CGA[9 + Math.floor(t / 2) % 7], 0, false);
		},
	},
	ansistamp: {
		init(s) {
			s.every = 0.35 + Math.random() * 0.5;
			s.wait  = 0;
		},
		frame(s, ctx, dt, t) { // Different ANSI fonts stamped all over the screen, BBS style
			fadeCanvas(ctx, s, 0.01);
			s.wait -= dt;
			if (s.wait > 0)
				return;
			s.wait = s.every;
			const art = ansiArt(ansiFont(), saver.name);
			const w   = Math.min(s.w * (0.25 + Math.random() * 0.4), s.h * 0.35 * art.width / art.height), h = w * art.height / art.width;
			ctx.imageSmoothingEnabled = false;
			ctx.drawImage(art, Math.random() * (s.w - w), Math.random() * (s.h - h), w, h);
			ctx.imageSmoothingEnabled = true;
			if (Math.random() < 0.3)
				drawLogo(ctx, Math.random() * s.w, Math.random() * s.h, s.h * (0.06 + Math.random() * 0.1), CGA[9 + Math.floor(Math.random() * 7)], 0, false);
		},
	},
	ansiscroll: {
		init(s) {
			s.rows = Array.from({length: 4}, (_, i) => ({font: ansiFont(), x: Math.random(), dir: i % 2 ? 1 : -1, speed: 0.04 + Math.random() * 0.08}));
		},
		frame(s, ctx, dt, t) { // BBS marquee: rows of TheDraw fonts sliding opposite ways
			ctx.fillStyle = '#000';
			ctx.fillRect(0, 0, s.w, s.h);
			ctx.imageSmoothingEnabled = false;
			const band = s.h / s.rows.length;
			for (const [i, row] of s.rows.entries()) {
				const art = ansiArt(row.font, saver.name);
				const h   = band * 0.8, w = h * art.width / art.height, gap = w + s.w * 0.08;
				row.x = (row.x + dt * row.speed * row.dir + 1) % 1;
				const y = i * band + band * 0.1 + Math.sin(t * 2 + i) * band * 0.04;
				for (let x = row.x * gap - gap; x < s.w; x += gap)
					ctx.drawImage(art, x, y, w, h);
			}
			ctx.imageSmoothingEnabled = true;
			const ring = s.h * 0.2;
			ctx.fillStyle = 'rgba(0, 0, 0, 0.7)';
			ctx.beginPath();
			ctx.arc(s.w / 2, s.h / 2, ring, 0, Math.PI * 2);
			ctx.fill();
			glitchLogo(ctx, s.w / 2, s.h / 2, s.h * 0.24, CGA[9 + Math.floor(t * 2) % 7], Math.sin(t) * 0.1, false);
		},
	},
};

const CURSOR_HIDE_MS = 4000;
const SAVER_MS       = 5 * 60 * 1000;
const SAVER_GHOSTS   = 8;
const WEATHER_CODES  = { // WMO weather code: [description, icon, home screen effect]
	0: ['Clear', 'sun', ''], 1: ['Mostly clear', 'sun', ''], 2: ['Partly cloudy', 'partly', ''], 3: ['Overcast', 'cloud', ''], 45: ['Fog', 'fog', ''], 48: ['Freezing fog', 'fog', ''],
	51: ['Light drizzle', 'rain', 'rain'], 53: ['Drizzle', 'rain', 'rain'], 55: ['Heavy drizzle', 'rain', 'rain'], 56: ['Freezing drizzle', 'rain', 'rain'], 57: ['Freezing drizzle', 'rain', 'rain'],
	61: ['Light rain', 'rain', 'rain'], 63: ['Rain', 'rain', 'rain'], 65: ['Heavy rain', 'rain', 'rain'], 66: ['Freezing rain', 'rain', 'rain'], 67: ['Freezing rain', 'rain', 'rain'],
	71: ['Light snow', 'snow', 'snow'], 73: ['Snow', 'snow', 'snow'], 75: ['Heavy snow', 'snow', 'snow'], 77: ['Snow grains', 'snow', 'snow'],
	80: ['Light showers', 'rain', 'rain'], 81: ['Showers', 'rain', 'rain'], 82: ['Heavy showers', 'rain', 'rain'], 85: ['Snow showers', 'snow', 'snow'], 86: ['Heavy snow showers', 'snow', 'snow'],
	95: ['Thunderstorm', 'storm', 'storm'], 96: ['Thunderstorm, hail', 'storm', 'storm'], 99: ['Thunderstorm, hail', 'storm', 'storm'],
};
const SETUP_STEPS     = ['up', 'down', 'left', 'right', 'ok', 'back']; // Buttons Set up a remote asks for in order
const ACTION_NAMES    = {up: 'Up', down: 'Down', left: 'Left', right: 'Right', ok: 'OK', click: 'Click', back: 'Back', quit: 'Quit app', home: 'Home', menu: 'Menu', play_pause: 'Play / pause', stop: 'Stop', seek_forward: 'Seek forward', seek_back: 'Seek back', next: 'Next', previous: 'Previous', volume_up: 'Volume up', volume_down: 'Volume down', mute: 'Mute', sleep: 'Sleep', screen_off: 'Screen off', voice: 'Voice search', mouse_mode: 'Pointer on / off'};
const SETTINGS_TABS   = [['location', 'Weather & clock'], ['streaming', 'Streaming'], ['games', 'Games'], ['local', 'Videos & music'], ['theme', 'Theme'], ['remote', 'Remote'], ['phone', 'Phone remote'], ['system', 'System'], ['diagnostics', 'Diagnostics']];
const WIZARD_STEPS    = ['welcome', 'remote', 'location', 'streaming', 'done'];
const OSK_ROWS        = ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm,.-'];
const EMPTY           = { // What an empty grid says
	games   : 'No games yet. Install games in Steam, or add your own in config.json.',
	consoles: 'No console games yet. Copy ROMs into your ROMs folder, one folder per console, and install RetroArch with install.sh.',
	acid    : 'No web games yet. Add some to acid_games in config.json.',
	watch   : 'Nothing to watch yet. Turn on your streaming services in Settings.',
	social  : 'No chat sites yet. Add some to social in config.json.',
};
const PAD_KEYS        = {ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Enter: 'a', NumpadEnter: 'a'}; // Keys remote.py sends for the remote's arrows and OK
const SAVER_COLORS   = ['#00e0ff', '#8b5cff', '#ff4d8d', '#ffc371', '#00f5a0', '#ff5f6d', '#ffd200', '#4facfe'];
const KAOMOJI        = ['(◕‿◕)', '(♥‿♥)', 'ʕ•ᴥ•ʔ', '(=^ω^=)', '(✿◠‿◠)', '(•ω•)', '(^ω^)♡', '♡(•ᴗ•)♡', '(ˆ⌣ˆ)', '(っ˘ω˘)', '٩(◕‿◕)۶', '(◠‿◠✿)', '(˘ε˘)♡', '♡(˃ᴗ˂)♡']; // The Kawaii theme's floating faces
const THEMES         = [['acid', 'ACID'], ['acidcyan', 'ACID cyan'], ['ansi', 'ANSI / BBS'], ['appletv', 'Apple TV'], ['crt', 'CRT'], ['googletv', 'Google TV'], ['pinkdark', 'Kawaii'], ['oled', 'OLED'], ['ps2', 'PS2'], ['roku', 'Roku'], ['steam', 'Steam'], ['synthwave', 'Synthwave'], ['xbox', 'Xbox']]; // In ABC order
const THEME_BG       = { // Animated backgrounds drawn on #theme-bg: init(s) once, frame(s, ctx, dt, t) every frame
	acidcyan: {
		init(s) {
			s.bolts = [];
			s.wait  = 1 + Math.random() * 3;
			s.zap   = (x1, y1, x2, y2, spread, out) => { // Split the line, nudge the middle sideways, repeat, now and then forking off a branch
				if (spread < s.h * 0.004)
					return out.push([x1, y1, x2, y2]);
				const mx = (x1 + x2) / 2 + (Math.random() - 0.5) * spread, my = (y1 + y2) / 2 + (Math.random() - 0.5) * spread;
				s.zap(x1, y1, mx, my, spread / 2, out);
				s.zap(mx, my, x2, y2, spread / 2, out);
				if (Math.random() < 0.12)
					s.zap(mx, my, mx + (x2 - x1) * 0.4 + (Math.random() - 0.5) * spread * 2, my + (y2 - y1) * 0.4 + (Math.random() - 0.5) * spread * 2, spread / 2, out);
			};
		},
		frame(s, ctx, dt) { // Clear over the cyan glows, with a short arc of electricity crackling somewhere every few seconds
			ctx.clearRect(0, 0, s.w, s.h);
			s.wait -= dt;
			if (s.wait <= 0) {
				const x = Math.random() * s.w, y = Math.random() * s.h, a = Math.random() * Math.PI * 2, len = s.h * (0.15 + Math.random() * 0.25), segments = [];
				s.zap(x, y, x + Math.cos(a) * len, y + Math.sin(a) * len, len * 0.3, segments);
				s.bolts.push({segments, age: 0, life: 0.18 + Math.random() * 0.25});
				s.wait = 2 + Math.random() * 6;
			}
			for (const bolt of s.bolts)
				bolt.age += dt;
			s.bolts = s.bolts.filter(bolt => bolt.age < bolt.life);
			ctx.globalCompositeOperation = 'lighter';
			for (const bolt of s.bolts) {
				const alpha = (1 - bolt.age / bolt.life) * (Math.random() < 0.3 ? 0.25 : 1); // Stutters like a real arc
				ctx.globalAlpha = alpha;
				ctx.fillStyle   = 'rgba(0, 229, 255, 0.04)'; // A faint flash over the whole screen
				ctx.fillRect(0, 0, s.w, s.h);
				ctx.shadowColor = '#00e5ff';
				ctx.shadowBlur  = s.h * 0.02;
				ctx.strokeStyle = '#a8fdff';
				ctx.lineWidth   = Math.max(1, s.h * 0.0025);
				ctx.beginPath();
				for (const [x1, y1, x2, y2] of bolt.segments) {
					ctx.moveTo(x1, y1);
					ctx.lineTo(x2, y2);
				}
				ctx.stroke();
				ctx.shadowBlur = 0;
			}
			ctx.globalAlpha              = 1;
			ctx.globalCompositeOperation = 'source-over';
		},
	},
	synthwave: {
		init(s) {
			s.stars = Array.from({length: 140}, () => [Math.random(), Math.random() * 0.55, Math.random() * 9]);
		},
		frame(s, ctx, dt, t) { // Striped sun over a neon grid rolling toward you
			const horizon = s.h * 0.62, r = s.h * 0.2, cx = s.w / 2, cy = horizon - r * 0.3;
			const sky = ctx.createLinearGradient(0, 0, 0, horizon);
			sky.addColorStop(0, '#07001a');
			sky.addColorStop(0.6, '#2b0640');
			sky.addColorStop(1, '#ff2e88');
			ctx.fillStyle = sky;
			ctx.fillRect(0, 0, s.w, horizon);
			ctx.fillStyle = '#ffffff';
			for (const [x, y, phase] of s.stars) {
				ctx.globalAlpha = 0.3 + 0.7 * Math.abs(Math.sin(t * 0.7 + phase));
				ctx.fillRect(x * s.w, y * s.h, 1.5, 1.5);
			}
			ctx.globalAlpha = 1;
			const sun = ctx.createLinearGradient(0, cy - r, 0, cy + r);
			sun.addColorStop(0, '#ffe36e');
			sun.addColorStop(0.55, '#ff7b4a');
			sun.addColorStop(1, '#ff1f8e');
			ctx.save();
			ctx.beginPath();
			ctx.arc(cx, cy, r, 0, Math.PI * 2);
			ctx.clip();
			ctx.fillStyle = sun;
			ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
			ctx.fillStyle = '#2b0640';
			for (let i = 0; i < 8; i++) // Bands cut out of the lower half, drifting down and widening
				ctx.fillRect(cx - r, cy + (i + (t * 0.25) % 1) / 8 * r, r * 2, (i + 1) * r * 0.014);
			ctx.restore();
			const floor = ctx.createLinearGradient(0, horizon, 0, s.h);
			floor.addColorStop(0, '#1a0030');
			floor.addColorStop(1, '#05000d');
			ctx.fillStyle = floor;
			ctx.fillRect(0, horizon, s.w, s.h - horizon);
			ctx.strokeStyle = '#ff2bd6';
			ctx.lineWidth   = Math.max(1, s.h / 400);
			ctx.beginPath();
			for (let i = -24; i <= 24; i++) {
				ctx.moveTo(cx + i * s.w * 0.012, horizon);
				ctx.lineTo(cx + i * s.w * 0.12, s.h);
			}
			for (let i = 0; i < 16; i++) {
				const y = horizon + (s.h - horizon) * ((i + (t * 0.6) % 1) / 16) ** 2;
				ctx.moveTo(0, y);
				ctx.lineTo(s.w, y);
			}
			ctx.stroke();
		},
	},
	ps2: {
		init(s) {
			s.cx   = s.w * 0.3;
			s.cy   = s.h * 0.5;
			s.mist = Array.from({length: 4}, () => ({x: Math.random(), y: Math.random(), r: 0.25 + Math.random() * 0.25, v: (Math.random() - 0.5) * 0.02}));
		},
		frame(s, ctx, dt, t) { // The menu: black, a faint blue haze, and seven orbs circling just left of the highlighted word
			ctx.fillStyle = 'rgba(0, 0, 0, 0.16)'; // Fading what was drawn instead of clearing leaves the orbs' light trails
			ctx.fillRect(0, 0, s.w, s.h);
			for (const mist of s.mist) {
				mist.x = (mist.x + mist.v * dt + 1) % 1;
				const g = ctx.createRadialGradient(mist.x * s.w, mist.y * s.h, 0, mist.x * s.w, mist.y * s.h, mist.r * s.w);
				g.addColorStop(0, 'rgba(20, 40, 110, 0.035)');
				g.addColorStop(1, 'rgba(20, 40, 110, 0)');
				ctx.fillStyle = g;
				ctx.fillRect(0, 0, s.w, s.h);
			}
			const label = themeFocus && themeFocus.getClientRects().length ? themeFocus.querySelector('.label') || themeFocus : null;
			if (label) { // Glide over to the newly highlighted word
				const box = label.getBoundingClientRect(), k = s.w / innerWidth;
				s.cx += ((box.left - box.height * 1.3) * k - s.cx) * Math.min(1, dt * 5);
				s.cy += ((box.top + box.height / 2) * k - s.cy) * Math.min(1, dt * 5);
			}
			const r = s.h * 0.075 * (0.7 + 0.3 * Math.sin(t * 0.6));
			for (let i = 0; i < 7; i++) {
				const a = t * 1.7 + i / 7 * Math.PI * 2 + Math.sin(t * 0.8 + i) * 0.45;
				const x = s.cx + Math.cos(a) * r * 1.2, y = s.cy + Math.sin(a) * r * 0.85;
				const glow = ctx.createRadialGradient(x, y, 0, x, y, r * 0.45);
				glow.addColorStop(0, 'rgba(160, 215, 255, 0.9)');
				glow.addColorStop(0.25, 'rgba(70, 160, 255, 0.35)');
				glow.addColorStop(1, 'rgba(40, 120, 255, 0)');
				ctx.fillStyle = glow;
				ctx.fillRect(x - r * 0.45, y - r * 0.45, r * 0.9, r * 0.9);
				ctx.fillStyle = '#ffffff';
				ctx.beginPath();
				ctx.arc(x, y, Math.max(1, r * 0.07), 0, Math.PI * 2);
				ctx.fill();
			}
		},
	},
	roku: {
		init(s) { // A city skyline across the top, drawn once with lit windows
			s.city = document.createElement('canvas');
			s.city.width  = s.w;
			s.city.height = s.h * 0.3;
			const c = s.city.getContext('2d'), base = s.city.height;
			let x = 0;
			while (x < s.w) {
				const width = s.w * (0.015 + Math.random() * 0.035), height = base * (0.25 + Math.random() * (Math.random() < 0.15 ? 0.7 : 0.4));
				c.fillStyle = `rgb(${38 + Math.random() * 14}, 12, ${78 + Math.random() * 20})`;
				c.fillRect(x, base - height, width, height);
				if (Math.random() < 0.2) // A spire on some of them
					c.fillRect(x + width / 2 - 1, base - height - base * 0.12, 2, base * 0.12);
				c.fillStyle = 'rgba(255, 200, 255, 0.55)';
				for (let wy = base - height + 4; wy < base - 3; wy += 6)
					for (let wx = x + 3; wx < x + width - 3; wx += 5)
						if (Math.random() < 0.18)
							c.fillRect(wx, wy, 2, 2);
				x += width + s.w * 0.002;
			}
		},
		frame(s, ctx) {
			const sky = ctx.createLinearGradient(0, 0, 0, s.h);
			sky.addColorStop(0, '#1d0846');
			sky.addColorStop(0.3, '#3a128a');
			sky.addColorStop(1, '#5a1fb5');
			ctx.fillStyle = sky;
			ctx.fillRect(0, 0, s.w, s.h);
			const glow = ctx.createRadialGradient(s.w / 2, s.h * 0.3, 0, s.w / 2, s.h * 0.3, s.w * 0.6);
			glow.addColorStop(0, 'rgba(190, 90, 255, 0.45)');
			glow.addColorStop(1, 'rgba(190, 90, 255, 0)');
			ctx.fillStyle = glow;
			ctx.fillRect(0, 0, s.w, s.h);
			ctx.drawImage(s.city, 0, s.h * 0.02);
		},
	},
	xbox: {
		init() {},
		frame(s, ctx, dt, t) { // Green ribbons sweeping across a dark green field, with bright edges
			const bg = ctx.createLinearGradient(0, 0, s.w, s.h);
			bg.addColorStop(0, '#0d2a0d');
			bg.addColorStop(1, '#071807');
			ctx.fillStyle = bg;
			ctx.fillRect(0, 0, s.w, s.h);
			for (let i = 0; i < 5; i++) {
				const sway = Math.sin(t * 0.15 + i) * s.w * 0.02, x0 = s.w * (0.18 + i * 0.07) + sway;
				ctx.beginPath();
				ctx.moveTo(x0, -s.h * 0.1);
				ctx.bezierCurveTo(x0 + s.w * 0.02, s.h * 0.35, x0 + s.w * 0.25, s.h * 0.45, s.w * (0.6 + i * 0.1) + sway, s.h * 1.1);
				ctx.lineWidth   = s.w * (0.07 - i * 0.008);
				ctx.strokeStyle = `rgba(${40 + i * 15}, ${150 + i * 15}, ${40 + i * 10}, ${0.55 - i * 0.07})`;
				ctx.stroke();
				ctx.lineWidth   = Math.max(1, s.w * 0.0012);
				ctx.strokeStyle = `rgba(220, 255, 220, ${0.55 - i * 0.08})`;
				ctx.stroke();
			}
			const shade = ctx.createLinearGradient(0, s.h * 0.45, 0, s.h);
			shade.addColorStop(0, 'rgba(0, 0, 0, 0)');
			shade.addColorStop(1, 'rgba(0, 0, 0, 0.6)');
			ctx.fillStyle = shade;
			ctx.fillRect(0, 0, s.w, s.h);
		},
	},
	appletv: {
		init(s) {
			s.clouds = Array.from({length: 7}, () => ({x: Math.random(), y: 0.08 + Math.random() * 0.3, w: 0.2 + Math.random() * 0.3, v: 0.004 + Math.random() * 0.006}));
		},
		frame(s, ctx, dt, t) { // An aerial: sunset over the sea, clouds drifting, the water shimmering
			const horizon = s.h * 0.58;
			const sky = ctx.createLinearGradient(0, 0, 0, horizon);
			sky.addColorStop(0, '#1b2a4a');
			sky.addColorStop(0.55, '#c86a4a');
			sky.addColorStop(1, '#ffc27a');
			ctx.fillStyle = sky;
			ctx.fillRect(0, 0, s.w, horizon);
			const sun = ctx.createRadialGradient(s.w * 0.55, horizon, 0, s.w * 0.55, horizon, s.h * 0.35);
			sun.addColorStop(0, 'rgba(255, 240, 200, 1)');
			sun.addColorStop(0.08, 'rgba(255, 210, 140, 0.9)');
			sun.addColorStop(1, 'rgba(255, 150, 80, 0)');
			ctx.fillStyle = sun;
			ctx.fillRect(0, 0, s.w, s.h);
			for (const cloud of s.clouds) {
				cloud.x = (cloud.x + cloud.v * dt + 0.3) % 1.6 - 0.3; // Drifts right, wrapping from just past the right edge to just before the left
				const cx = cloud.x * s.w, cy = cloud.y * s.h * 4, r = cloud.w * s.w * 0.5; // Drawn round, then squashed flat
				ctx.save();
				ctx.scale(1, 0.25);
				const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
				g.addColorStop(0, 'rgba(70, 50, 80, 0.45)');
				g.addColorStop(1, 'rgba(70, 50, 80, 0)');
				ctx.fillStyle = g;
				ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
				ctx.restore();
			}
			const sea = ctx.createLinearGradient(0, horizon, 0, s.h);
			sea.addColorStop(0, '#6b4a5a');
			sea.addColorStop(1, '#0d1626');
			ctx.fillStyle = sea;
			ctx.fillRect(0, horizon, s.w, s.h - horizon);
			for (let i = 0; i < 60; i++) { // Glints of sun on the water
				const depth = (i / 60) ** 1.6, y = horizon + depth * (s.h - horizon), spread = s.w * (0.03 + depth * 0.25);
				ctx.fillStyle = `rgba(255, 210, 150, ${0.5 * (1 - depth) * (0.5 + 0.5 * Math.sin(t * 2 + i * 1.7))})`;
				ctx.fillRect(s.w * 0.55 - spread / 2 + Math.sin(t + i) * spread * 0.2, y, spread * (0.3 + 0.7 * Math.abs(Math.sin(i * 3.1))), Math.max(1, s.h * 0.002));
			}
		},
	},
	pinkdark: {
		init(s) {
			s.clouds   = Array.from({length: 7}, (_, i) => ({x: Math.random(), y: 0.15 + Math.random() * 0.7, r: 0.25 + Math.random() * 0.25, v: (Math.random() - 0.5) * 0.012, hue: ['255, 95, 168', '197, 139, 255', '255, 143, 199', '230, 80, 200'][i % 4]}));
			s.sparkles = Array.from({length: 90}, () => ({x: Math.random(), y: Math.random(), size: 0.003 + Math.random() * 0.008, phase: Math.random() * 9, speed: 0.6 + Math.random() * 1.6}));
			s.face     = age => ({text: KAOMOJI[Math.floor(Math.random() * KAOMOJI.length)], x: Math.random(), y: 0.05 + Math.random() * 0.9, vx: (Math.random() - 0.5) * 0.012, vy: -0.004 - Math.random() * 0.008, age, life: 9 + Math.random() * 9, phase: Math.random() * 9, color: ['#ffb3d9', '#d9b8ff', '#ff8fa8', '#ffd6ec'][Math.floor(Math.random() * 4)]});
			s.faces    = Array.from({length: 9}, () => s.face(Math.random() * 9)); // Started part way through so they do not all fade in together
		},
		frame(s, ctx, dt, t) { // Soft pink clouds drifting through a plum night, sparkles twinkling in them
			const bg = ctx.createLinearGradient(0, 0, s.w, s.h);
			bg.addColorStop(0, '#140612');
			bg.addColorStop(0.5, '#220a22');
			bg.addColorStop(1, '#120820');
			ctx.fillStyle = bg;
			ctx.fillRect(0, 0, s.w, s.h);
			ctx.globalCompositeOperation = 'lighter';
			for (const cloud of s.clouds) {
				cloud.x = ((cloud.x + cloud.v * dt + 0.5) % 2 + 2) % 2 - 0.5; // Drifts either way, wrapping half a screen past each edge
				const x = cloud.x * s.w, y = (cloud.y + Math.sin(t * 0.07 + cloud.r * 9) * 0.04) * s.h, r = cloud.r * s.w * (1 + Math.sin(t * 0.11 + cloud.y * 7) * 0.08);
				const g = ctx.createRadialGradient(x, y, 0, x, y, r);
				g.addColorStop(0, `rgba(${cloud.hue}, 0.22)`);
				g.addColorStop(0.5, `rgba(${cloud.hue}, 0.08)`);
				g.addColorStop(1, `rgba(${cloud.hue}, 0)`);
				ctx.fillStyle = g;
				ctx.fillRect(x - r, y - r, r * 2, r * 2);
			}
			ctx.globalCompositeOperation = 'source-over';
			ctx.fillStyle = '#ffe6f3';
			for (const spark of s.sparkles) {
				const glow = Math.max(0, Math.sin(t * spark.speed + spark.phase)), x = spark.x * s.w, y = spark.y * s.h, r = spark.size * s.h * glow;
				if (r < 0.5)
					continue;
				ctx.globalAlpha = glow;
				ctx.beginPath();
				for (let k = 0; k < 8; k++) { // Four point sparkle
					const a = k * Math.PI / 4, len = k % 2 ? r * 0.25 : r;
					ctx.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len);
				}
				ctx.fill();
			}
			ctx.font         = `600 ${s.h * 0.034}px Fredoka, sans-serif`;
			ctx.textAlign    = 'center';
			ctx.textBaseline = 'middle';
			for (let i = 0; i < s.faces.length; i++) { // Kaomoji drifting up and fading in and out, a new one in a new spot each time one fades
				const face = s.faces[i];
				face.age  += dt;
				if (face.age >= face.life) {
					s.faces[i] = s.face(0);
					continue;
				}
				ctx.globalAlpha = Math.sin(Math.PI * face.age / face.life) * 0.55;
				ctx.fillStyle   = face.color;
				ctx.fillText(face.text, (face.x + face.vx * face.age) * s.w + Math.sin(t * 0.8 + face.phase) * s.h * 0.012, (face.y + face.vy * face.age) * s.h);
			}
			ctx.globalAlpha = 1;
		},
	},
	ansi: {
		init(s) {
			s.scroller = ansiScroller();
		},
		frame(s, ctx, dt) { // ANSI art scrolling behind the tiles, dimmed so they stay readable
			ctx.fillStyle = '#000000';
			ctx.fillRect(0, 0, s.w, s.h);
			s.scroller.draw(ctx, s.w, s.h, dt, 0.6, false);
		},
	},
};

SAVER_MODES.bbs = { // The ANSI theme's screensaver: a fresh random piece from 16colo.rs each time, at full brightness, naming each piece
	init(s) {
		s.scroller = ansiScroller(true);
	},
	frame(s, ctx, dt) {
		ctx.fillStyle = '#000000';
		ctx.fillRect(0, 0, s.w, s.h);
		s.scroller.draw(ctx, s.w, s.h, dt, 1, true);
	},
};

let timeFormat = new Intl.DateTimeFormat(undefined, {hour: 'numeric', minute: '2-digit'}); // Rebuilt by setFormats once the settings load
let dateFormat = new Intl.DateTimeFormat(undefined, {weekday: 'long', month: 'long', day: 'numeric'});

function actionName(action) {
	return action.startsWith('tile:') ? `Open ${items[action.slice(5)] ? items[action.slice(5)].name : action.slice(5)}` : ACTION_NAMES[action] || action;
}

function ansiScroller(online) { // ANSI art one piece after another scrolling like a BBS: the cached art, or with online a fresh random piece from 16colo.rs each time; sometimes two side by side going opposite ways
	const s = {lanes: null, list: [], queue: [], first: null, asked: -1e9, fetching: false, ending: false};
	const pick = waiting => { // ACiD Trip's slices first behind the tiles, then the next random piece, then any cached one
		if (s.first.length)
			return s.first.shift();
		if (s.queue.length)
			return s.queue.shift();
		return online && waiting ? null : s.list[Math.floor(Math.random() * s.list.length)]; // Online waits for the next random piece while there is still art on screen
	};
	s.draw = (ctx, w, h, dt, alpha, credit) => {
		if (!s.list.length && performance.now() - s.asked > 10000) { // Ask again while the first pack downloads
			s.asked = performance.now();
			fetch('api/ansi').then(res => res.json()).then(data => s.list = data.pieces).catch(() => {});
		}
		if (online && !s.fetching && s.queue.length < 3) { // Keep the next random pieces coming
			s.fetching = true;
			fetch('api/ansi/random').then(res => res.json()).then(data => s.queue.push(...data.pieces)).catch(() => {}).finally(() => s.fetching = false);
		}
		if (!s.lanes && (s.list.length || s.queue.length)) { // One piece across the screen, or now and then two halves, the left going up and the right coming down
			s.first = s.first || (online ? [] : s.list.filter(piece => piece.pack === 'blocktronics_acid_trip' && piece.file.startsWith('we-ACiDTrip')).sort((a, b) => a.file.localeCompare(b.file)));
			s.lanes = !s.first.length && Math.random() < 0.35 ? [{x: 0, width: w / 2, dir: -1, strips: []}, {x: w / 2, width: w / 2, dir: 1, strips: []}] : [{x: 0, width: w, dir: -1, strips: []}];
			s.until = performance.now() + 120000 + Math.random() * 120000;
		}
		if (s.lanes && !s.first.length && performance.now() > s.until) // Every few minutes let the art run out, then pick one or two lanes again
			s.ending = true;
		if (s.ending && s.lanes.every(lane => !lane.strips.length && !lane.loading)) {
			s.lanes  = null;
			s.ending = false;
		}
		ctx.imageSmoothingEnabled = false; // Keep the blocks sharp
		for (const lane of s.lanes || []) {
			const last  = lane.strips[lane.strips.length - 1];
			const needs = !s.ending && (!last || (lane.dir < 0 ? last.top + last.height < h * 1.5 : last.top > -h * 0.5));
			if (!lane.loading && needs) {
				const piece = pick(last && (lane.dir < 0 ? last.top + last.height > h : last.top < 0));
				if (piece) {
					const img    = new Image();
					lane.loading = true;
					img.onload   = () => {
						const end = lane.strips[lane.strips.length - 1], height = img.naturalHeight * lane.width / img.naturalWidth;
						lane.strips.push({img, piece, height, top: lane.dir < 0 ? (end ? end.top + end.height + h * 0.06 : 0) : (end ? end.top - height - h * 0.06 : 0)});
						lane.loading = false;
					};
					img.onerror = () => lane.loading = false;
					img.src     = piece.url;
				}
			}
			for (const strip of lane.strips)
				strip.top += lane.dir * h * 0.2 * dt;
			lane.strips = lane.strips.filter(strip => lane.dir < 0 ? strip.top + strip.height > 0 : strip.top < h);
			ctx.globalAlpha = alpha;
			for (const strip of lane.strips)
				ctx.drawImage(strip.img, lane.x, strip.top, lane.width, strip.height);
			ctx.globalAlpha = 1;
			if (!credit)
				continue;
			const shown = lane.strips.find(strip => strip.top < h * 0.6 && strip.top + strip.height > h * 0.4);
			const text  = shown ? `${shown.piece.file.replace(/\.part\d+$/, '')}  -  ${shown.piece.pack}  -  16colo.rs` : '';
			if (!text)
				continue;
			ctx.font = `${Math.round(h * 0.03)}px VT323, monospace`;
			const width = ctx.measureText(text).width, right = lane.x + lane.width;
			ctx.fillStyle = '#000000';
			ctx.fillRect(right - width - h * 0.05, h * 0.92, width + h * 0.03, h * 0.05);
			ctx.fillStyle = '#55ffff';
			ctx.fillText(text, right - width - h * 0.035, h * 0.955);
		}
		if (credit && !s.list.length && !s.queue.length) {
			ctx.font      = `${Math.round(h * 0.035)}px VT323, monospace`;
			ctx.fillStyle = '#55ffff';
			ctx.fillText('Downloading ANSI art from 16colo.rs...', h * 0.05, h * 0.955);
		}
	};
	return s;
}

function ansiArt(font, text) {
	ansiArt.cache = ansiArt.cache || new Map(); // Each font + text is drawn once, then reused
	const key = font.name + '|' + text;
	if (ansiArt.cache.has(key))
		return ansiArt.cache.get(key);
	if (ansiArt.cache.size > 64) // The time changes every minute, so drop old renders
		ansiArt.cache.clear();
	const glyphs = [...text].map(ch => font.glyphs[ch] || null), gap = font.spacing + Math.floor(font.glyphs.A.w / 2);
	const height = Math.max(...glyphs.filter(g => g).map(g => g.h));
	const width  = glyphs.reduce((sum, g, i) => sum + (g ? g.w + (glyphs[i + 1] ? font.spacing : 0) : gap), 0);
	const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d');
	canvas.width     = width * 8;
	canvas.height    = height * 16;
	ctx.font         = '16px "DejaVu Sans Mono", monospace';
	ctx.textBaseline = 'top';
	let left = 0, mono = true;
	for (const [i, g] of glyphs.entries()) {
		if (!g) {
			left += gap;
			continue;
		}
		g.rows.forEach((row, r) => [...row].forEach((ch, c) => {
			const x = (left + c) * 8, y = r * 16, fg = parseInt(g.fg[r][c], 16), bg = parseInt(g.bg[r][c], 16);
			if (bg) {
				ctx.fillStyle = CGA[bg];
				ctx.fillRect(x, y, 8, 16);
			}
			if (ch === ' ')
				return;
			mono = mono && fg === 7 && !bg;
			ctx.fillStyle = CGA[fg];
			const shade = {'░': 0.25, '▒': 0.5, '▓': 0.75}[ch];
			if (ch === '█')
				ctx.fillRect(x, y, 8, 16);
			else if (ch === '▀')
				ctx.fillRect(x, y, 8, 8);
			else if (ch === '▄')
				ctx.fillRect(x, y + 8, 8, 8);
			else if (ch === '▌')
				ctx.fillRect(x, y, 4, 16);
			else if (ch === '▐')
				ctx.fillRect(x + 4, y, 4, 16);
			else if (ch === '■')
				ctx.fillRect(x + 1, y + 5, 6, 6);
			else if (shade) { // Shade blocks as see-through fills so they blend like on a real VGA screen
				ctx.globalAlpha = shade;
				ctx.fillRect(x, y, 8, 16);
				ctx.globalAlpha = 1;
			} else
				ctx.fillText(ch, x, y);
		}));
		left += g.w + (glyphs[i + 1] ? font.spacing : 0);
	}
	if (mono) { // Plain grey block fonts get a random colour gradient
		const hue  = Math.random() * 360, grad = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
		grad.addColorStop(0, `hsl(${hue}, 100%, 60%)`);
		grad.addColorStop(1, `hsl(${hue + 90 + Math.random() * 120}, 100%, 60%)`);
		ctx.globalCompositeOperation = 'source-atop';
		ctx.fillStyle = grad;
		ctx.fillRect(0, 0, canvas.width, canvas.height);
	}
	ansiArt.cache.set(key, canvas);
	return canvas;
}

function ansiFont() {
	return ansiFonts[Math.floor(Math.random() * ansiFonts.length)];
}

function bounceSaver(now, gen) {
	if (document.getElementById('saver').classList.contains('hidden') || gen !== saver.gen) // Saver closed or another mode took over
		return;
	const box   = document.getElementById('saver-box');
	const dt    = Math.min((now - saver.last) / 1000, 0.05);
	const speed = window.innerHeight * 0.2; // pixels per second
	const maxX  = window.innerWidth  - box.offsetWidth;
	const maxY  = window.innerHeight - box.offsetHeight;
	let hit     = false;
	saver.last  = now;
	saver.x    += saver.dx * speed * dt;
	saver.y    += saver.dy * speed * dt;
	if (saver.x <= 0 || saver.x >= maxX) {
		saver.dx = saver.x <= 0 ? 1 : -1;
		saver.x  = Math.min(Math.max(saver.x, 0), maxX);
		hit      = true;
	}
	if (saver.y <= 0 || saver.y >= maxY) {
		saver.dy = saver.y <= 0 ? 1 : -1;
		saver.y  = Math.min(Math.max(saver.y, 0), maxY);
		hit      = true;
	}
	if (hit) {
		saver.color = (saver.color + 1) % SAVER_COLORS.length;
		box.style.setProperty('--c', SAVER_COLORS[saver.color]);
		document.getElementById('saver-trail').style.setProperty('--c', SAVER_COLORS[saver.color]);
	}
	box.style.transform = `translate(${saver.x}px, ${saver.y}px)`;
	saver.history.unshift([saver.x, saver.y]);
	saver.history.length = Math.min(saver.history.length, SAVER_GHOSTS * 4);
	const trail = now < saver.trailUntil;
	document.querySelectorAll('.saver-ghost').forEach((ghost, i) => {
		const spot = saver.history[(i + 1) * 4] || saver.history[saver.history.length - 1];
		ghost.style.transform = `translate(${spot[0]}px, ${spot[1]}px)`;
		ghost.style.opacity   = trail ? (0.4 * (1 - i / SAVER_GHOSTS)).toFixed(2) : 0;
	});
	if (now >= saver.nextEffect) {
		saverEffect(now);
		saver.nextEffect = now + 3000 + Math.random() * 5000;
	}
	requestAnimationFrame(time => bounceSaver(time, gen));
}

function centerLogo(ctx, s, t) {
	const glow = ctx.createRadialGradient(s.w / 2, s.h / 2, 0, s.w / 2, s.h / 2, s.h * 0.32); // Dark halo so the name reads over busy modes
	glow.addColorStop(0, 'rgba(0, 0, 0, 0.75)');
	glow.addColorStop(1, 'rgba(0, 0, 0, 0)');
	ctx.fillStyle = glow;
	ctx.fillRect(0, 0, s.w, s.h);
	glitchLogo(ctx, s.w / 2, s.h * 0.4, s.h * 0.22, `hsl(${t * 60 % 360}, 100%, 65%)`, Math.sin(t * 0.8) * 0.12, true);
}

async function checkDevices() {
	try {
		const status = await (await fetch('api/devices')).json();
		for (const name of ['mic', 'mouse', 'pad'])
			document.getElementById(`dev-${name}`).classList.toggle('ok', status[name]);
		document.getElementById('dev-mic').classList.toggle('live', status.mic_live);
		const temp = document.getElementById('dev-temp');
		temp.classList.remove('temp-cool', 'temp-warm', 'temp-hot', 'temp-crit');
		document.getElementById('temp-tip').textContent = status.temp === null ? 'No sensor' : config.units === 'c' ? `CPU ${Math.round(status.temp)}°C` : `CPU ${Math.round(status.temp * 9 / 5 + 32)}°F`;
		if (status.temp !== null) // CPU package temperature in C: most Intel CPUs throttle at 100
			temp.classList.add(status.temp < 65 ? 'temp-cool' : status.temp < 80 ? 'temp-warm' : status.temp < 92 ? 'temp-hot' : 'temp-crit');
	} catch (e) {
		// Server down: checkNet already reports it
	}
}

function checkItems() { // Games that finish installing show up without leaving the screen
	if (['home', 'arcade'].some(view => !document.getElementById(`view-${view}`).classList.contains('hidden')))
		loadItems(true);
}

async function checkNet() {
	const net = document.getElementById('net');
	try {
		const status = await (await fetch('api/status')).json();
		net.className = status.online ? 'dev ok' : 'dev bad';
	} catch (e) {
		net.className = 'dev bad';
	}
}

async function checkWeather() {
	try {
		const res = await fetch('api/weather');
		if (res.status === 404) { // No location picked
			hide('weather');
			return setWeather('');
		}
		if (!res.ok)
			return;
		const now  = await res.json();
		const info = WEATHER_CODES[now.code] || ['Unknown', 'cloud', ''];
		const icon = info[1] === 'sun' && !now.day ? 'moon' : info[1];
		const box  = document.getElementById('weather');
		box.className = info[1];
		document.getElementById('weather-icon').setAttribute('href', `#w-${icon}`);
		document.getElementById('weather-temp').textContent = `${now.temp}°${config.units === 'c' ? 'C' : 'F'}`;
		document.getElementById('weather-desc').textContent = info[0];
		setWeather(info[2]);
	} catch (e) {
		// Keep the last reading
	}
}

function confirmDo(text, action) {
	document.getElementById('confirm-text').textContent = text;
	document.getElementById('confirm-yes').onclick = () => {
		hide('confirm');
		action();
	};
	document.getElementById('confirm').classList.remove('hidden');
}

function desktop() {
	confirmDo('Back to the desktop?', () => post('api/desktop', {}));
}

function drawLogo(ctx, x, y, size, color, rot = 0, text = false, alpha = 1) {
	ctx.save();
	ctx.globalAlpha = alpha;
	ctx.translate(x, y);
	ctx.rotate(rot);
	ctx.save();
	if (saver.face && FACE.complete) {
		const h = size * 0.9, w = h * FACE.width / FACE.height;
		ctx.imageSmoothingEnabled = false;
		ctx.drawImage(FACE, -w / 2, -h / 2, w, h);
	} else {
		ctx.scale(size / 24, size / 24);
		ctx.translate(-12, -12);
		ctx.lineWidth   = 1.4;
		ctx.lineCap     = 'round';
		ctx.lineJoin    = 'round';
		ctx.strokeStyle = color;
		ctx.stroke(SKULL);
	}
	ctx.restore();
	if (text) { // The saver name and the time under the skull
		ctx.textAlign    = 'center';
		ctx.textBaseline = 'top';
		ctx.fillStyle    = color;
		ctx.font         = fontFor(size * 0.26);
		ctx.fillText(saver.name, 0, size * 0.55);
		ctx.fillStyle    = '#ffffff';
		ctx.font         = `700 ${size * 0.18}px Orbitron`;
		ctx.fillText(timeFormat.format(new Date()), 0, size * 0.88);
	}
	ctx.restore();
}

function fadeCanvas(ctx, s, alpha) {
	ctx.fillStyle = `rgba(0, 0, 0, ${alpha})`;
	ctx.fillRect(0, 0, s.w, s.h);
}

function flash(id) {
	document.getElementById(id).classList.add('active');
	clearTimeout(flashes[id]);
	flashes[id] = setTimeout(() => document.getElementById(id).classList.remove('active'), 400);
}

function fontFor(size) {
	return `${saver.font[1]} ${size}px "${saver.font[0]}", Orbitron`;
}

function focusPad(el) {
	for (const old of document.querySelectorAll('.pad-focus'))
		old.classList.remove('pad-focus');
	el.classList.add('pad-focus');
	heroSet(el);
	padPointer = null;
	sound('hover');
	el.focus({preventScroll: true});
	el.scrollIntoView({block: 'nearest', behavior: 'smooth'});
}

function glitchLogo(ctx, x, y, size, color, rot = 0, text = false, alpha = 1) {
	const g = saver.glitch, now = performance.now();
	if (now > g.next) { // Start a new glitch every so often
		g.kind  = ['shake', 'split', 'slice', 'punch', 'spin', 'flicker', 'zoom', 'split', 'slice', 'shake'][Math.floor(Math.random() * 10)];
		g.start = now;
		g.until = now + 200 + Math.random() * 600;
		g.next  = now + 600 + Math.random() * 2000;
	}
	const on = now < g.until, p = (now - g.start) / (g.until - g.start);
	const jolt = () => (Math.random() - 0.5) * size * 0.12;
	if (on && g.kind === 'shake') {
		x += jolt();
		y += jolt();
		rot += (Math.random() - 0.5) * 0.15;
	} else if (on && g.kind === 'punch') {
		size *= 1 + Math.sin(p * Math.PI) * 0.35;
	} else if (on && g.kind === 'zoom') {
		size *= 0.5 + Math.random();
	} else if (on && g.kind === 'spin') {
		rot += p * 6.28;
	} else if (on && g.kind === 'flicker' && Math.random() < 0.5) {
		return;
	}
	if (on && g.kind === 'split') { // Red and cyan copies pulled apart
		const off = size * (0.06 + Math.random() * 0.08);
		ctx.save();
		ctx.globalCompositeOperation = 'lighter';
		drawLogo(ctx, x - off, y + jolt() / 3, size, '#ff0044', rot, text, alpha);
		drawLogo(ctx, x + off, y - jolt() / 3, size, '#00e5ff', rot, text, alpha);
		ctx.restore();
	} else {
		drawLogo(ctx, x, y, size, color, rot, text, alpha);
	}
	if (on && g.kind === 'slice') { // Tear horizontal bands of the logo sideways
		const left = x - size * 1.2, top = y - size * 0.6, w = size * 2.4, h = size * 1.8;
		for (let i = 0; i < 5; i++) {
			const by = top + Math.random() * h, bh = size * (0.03 + Math.random() * 0.1);
			ctx.drawImage(ctx.canvas, left, by, w, bh, left + (Math.random() - 0.5) * size * 0.5, by, w, bh);
		}
	}
}

function heroSet(el) { // The banner some themes show: the highlighted tile's name, what is in it, its art and colour
	const tile = el && el.closest && el.closest('.tile, #home-search');
	if (!tile || tile === themeFocus)
		return;
	themeFocus     = tile;
	const hero     = document.getElementById('hero');
	const art      = tile.querySelector('img');
	const sections = {'t-stream': ['watch'], 't-arcade': ['games', 'consoles', 'acid'], 't-social': ['social']}[[...tile.classList].find(name => name.startsWith('t-'))] || [];
	const names    = Object.values(items).filter(item => sections.includes(item.section)).map(item => item.name);
	document.getElementById('hero-title').textContent = tile.querySelector('.label') ? tile.querySelector('.label').textContent : tile.textContent.trim();
	document.getElementById('hero-sub').textContent   = names.length ? names.slice(0, 4).join('  ·  ') + (names.length > 4 ? `  and ${names.length - 4} more` : '') : tile.classList.contains('t-desktop') ? 'The Linux desktop, HOME brings ACID TV back' : '';
	hero.style.setProperty('--hero-art', art ? `url("${art.src}")` : 'none');
	hero.dataset.kind = art && !art.closest('.brand') ? 'art' : 'logo'; // Game art can fill the screen, a service logo can not
	hero.style.setProperty('--hero-color', getComputedStyle(tile).getPropertyValue('--a1').trim() || '#8ab4ff');
}

function hide(id) {
	document.getElementById(id).classList.add('hidden');
}

async function launch(id, name) {
	sound('launch');
	toast(`Opening ${name}...`);
	await post('api/launch', {id: id});
}

function learnPoll(current) {
	if (learn !== current)
		return;
	if (Date.now() - current.last > 15000) { // Nobody pressed anything
		learnStop();
		toast('No button pressed, stopped waiting');
		return settingsDraw();
	}
	post('api/remote/learn', {on: true, since: current.since}).then(res => {
		if (learn !== current)
			return;
		if (!res) {
			learnStop();
			return settingsDraw();
		}
		current.since = res.next;
		for (const press of res.presses)
			if (learn === current)
				learnPress(press);
		setTimeout(() => learnPoll(current), 250);
	});
}

function learnPress(press) {
	sound('click');
	learn.last = Date.now();
	if (learn.mode === 'bind') {
		const remote = settings.settings.remotes.find(found => found.id === press.id);
		learnStop();
		picking = {press, step: 'press', binding: {...(remote && remote.buttons[press.button])}};
		return settingsDraw();
	}
	if (learn.device && press.id !== learn.device.id)
		return toast(`That was ${press.name}, press it on ${learn.device.name}`);
	if (learn.buttons[press.button])
		return toast(`${press.label} is already ${ACTION_NAMES[learn.buttons[press.button].press]}, press another button`);
	learn.device = learn.device || {id: press.id, name: press.name};
	const action = SETUP_STEPS[learn.step++];
	learn.buttons[press.button] = {label: press.label, press: action === 'ok' && press.button === 'key:272' ? 'click' : action}; // An air mouse OK is its left click, keep it a click
	if (learn.step < SETUP_STEPS.length)
		return settingsDraw();
	const done    = learn;
	learnStop();
	const old     = settings.settings.remotes.find(found => found.id === done.device.id);
	const kept    = Object.fromEntries(Object.entries(old ? old.buttons : {}).filter(([button, binding]) => !done.buttons[button] && !SETUP_STEPS.includes(binding.press) && binding.press !== 'click')); // Extra buttons stay, the old arrows, OK and BACK go
	const remotes = [...settings.settings.remotes.filter(found => found.id !== done.device.id), {id: done.device.id, name: done.device.name, buttons: {...done.buttons, ...kept}}];
	settingsSave({remotes}, 'Remote saved');
}

function learnStart(mode) { // remote.py reports every button instead of acting on it until learnStop
	sound('click');
	learn = {mode, step: 0, since: null, device: null, buttons: {}, last: Date.now()};
	settingsDraw();
	learnPoll(learn);
}

function learnStop() {
	if (!learn)
		return;
	learn = null;
	post('api/remote/learn', {on: false});
}

function listFill(list, entries, open) { // Folder and file tiles for Local and Music
	const posters = entries.some(entry => entry.poster); // Poster grid when this folder has covers, plain list otherwise
	list.classList.toggle('posters', posters);
	for (const entry of entries) {
		const tile = document.createElement('button');
		const name = document.createElement('span');
		tile.className   = `tile ltile ${entry.type}`;
		tile.innerHTML   = `<svg class="icon"><use href="#i-${entry.type === 'dir' ? 'folder' : 'play'}"/></svg>`;
		if (posters) {
			const cover = document.createElement(entry.poster ? 'img' : 'div');
			cover.className = 'cover';
			if (entry.poster) {
				cover.src     = entry.poster;
				cover.loading = 'lazy';
			} else {
				cover.innerHTML = tile.innerHTML;
			}
			tile.replaceChildren(cover);
		}
		name.textContent = entry.name;
		tile.append(name);
		tile.onclick = () => open(entry);
		list.append(tile);
	}
}

async function loadItems(quiet = false) {
	let data, text;
	try {
		text = await (await fetch('api/items')).text();
		data = JSON.parse(text);
	} catch (e) {
		return quiet ? null : toast('ACID TV server is not responding');
	}
	if (quiet && text === itemsText)
		return;
	itemsText  = text;
	searchUrl  = data.search_url;
	config     = {units: data.units, clock: data.clock, setup: data.setup};
	if (data.theme !== theme)
		themeApply(data.theme);
	setFormats(data.timezone);
	const errors = data.errors.filter(error => !errorsShown.has(error));
	if (errors.length) { // Problems in config.json, the rest of the tiles still load
		errors.forEach(error => errorsShown.add(error));
		toast(errors.join('\n'), 12000);
	}
	if (!data.setup && !wizardShown) {
		wizardShown = true;
		wizardStart();
	}
	items      = {};
	const focus = document.querySelector('.tile.pad-focus[data-id]'); // Keep the highlight in place across a redraw
	const spot  = focus && `#${focus.parentElement.id} [data-id="${CSS.escape(focus.dataset.id)}"]`;
	for (const section of ['games', 'consoles', 'acid', 'watch', 'social'])
		document.getElementById(`grid-${section}`).replaceChildren();
	document.getElementById('home-apps').replaceChildren();
	for (const item of data.items) {
		items[item.id] = item;
		const tile  = document.createElement('button');
		tile.className  = 'tile';
		tile.dataset.id = item.id;
		tile.onclick    = () => openItem(item.id);
		if (item.color)
			tile.style.setProperty('--brand', item.color);
		if (item.view === 'local' || item.view === 'music') {
			const noart = document.createElement('div');
			noart.className = 'noart';
			noart.innerHTML = `<svg class="icon local-icon"><use href="#i-${item.view === 'local' ? 'drive' : 'music'}"/></svg>`;
			tile.style.setProperty('--brand', '#4facfe');
			tile.append(noart);
		} else if (item.color) {
			const brand = document.createElement('div');
			brand.className = 'brand';
			if (item.art) {
				const logo = document.createElement('img');
				logo.src   = item.art;
				brand.append(logo);
			} else {
				brand.textContent = item.name;
				brand.style.color = item.color;
			}
			tile.append(brand);
		} else if (item.art) {
			const img = document.createElement('img');
			img.src   = item.art;
			tile.append(img);
		} else {
			const noart = document.createElement('div');
			noart.className   = 'noart';
			noart.innerHTML   = '<svg class="icon"><use href="#i-arcade"/></svg>';
			tile.append(noart);
		}
		const label = document.createElement('span');
		label.className   = 'label';
		label.textContent = item.name;
		tile.append(label);
		document.getElementById(`grid-${item.section}`).append(tile);
		if (item.section === 'watch' || item.section === 'games') { // A copy for the themes that show apps on the home screen
			const copy = tile.cloneNode(true);
			copy.onclick         = tile.onclick;
			copy.dataset.section = item.section;
			document.getElementById('home-apps').append(copy);
		}
		if (item.count)
			showCount(tile, item.id);
	}
	for (const [section, text] of Object.entries(EMPTY)) {
		const grid = document.getElementById(`grid-${section}`);
		if (!grid.children.length)
			grid.append(make('div', {className: 'empty', textContent: text}));
	}
	const kept = spot && document.querySelector(spot);
	if (kept) {
		kept.classList.add('pad-focus');
		kept.focus({preventScroll: true});
		heroSet(kept);
	}
	if (!document.getElementById('hero-title').textContent) // Something in the banner before anything is highlighted
		heroSet(document.querySelector('#view-home .tile'));
}

async function localLoad() {
	const list  = document.getElementById('local-list');
	const where = {movies: 'Movies', shows: 'Shows', unsorted: 'Unsorted'}[local.root];
	document.getElementById('local-up').classList.toggle('hidden', !local.path);
	document.getElementById('local-where').textContent = local.path ? `${where} / ${local.path.split('/').join(' / ')}` : where;
	const seq = ++localSeq;
	list.replaceChildren();
	list.scrollTop = 0;
	let res;
	try {
		res = await fetch('api/local', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(local)});
	} catch (e) {
		res = null;
	}
	if (seq !== localSeq) // A newer tab or folder was opened meanwhile
		return;
	if (!res || !res.ok) {
		const empty = document.createElement('div');
		empty.className   = 'empty';
		empty.textContent = res && res.status === 503 ? 'Media drive not connected. Plug it in and open Local again.' : 'Could not load this folder.';
		return list.append(empty);
	}
	const data = await res.json();
	if (seq !== localSeq)
		return;
	listFill(list, data.entries, entry => {
		if (entry.type !== 'dir')
			return playLocal(entry);
		local.path = entry.path;
		localLoad();
	});
	if (!data.entries.length) {
		const empty = document.createElement('div');
		empty.className   = 'empty';
		empty.textContent = 'Nothing to watch in here.';
		list.append(empty);
	}
}

function localTab(root) {
	local.root = root;
	local.path = '';
	for (const name of ['movies', 'shows', 'unsorted'])
		document.getElementById(`ltab-${name}`).classList.toggle('active', name === root);
	localLoad();
}

function localUp() {
	local.path = local.path.split('/').slice(0, -1).join('/');
	localLoad();
}

function make(tag, props = {}, ...children) { // Small DOM builder: text always goes in as text, so names from devices or sites can never become HTML
	const node = Object.assign(document.createElement(tag), props);
	node.append(...children);
	return node;
}

async function musicControl(action) {
	sound('click');
	await post('api/music/control', {action});
	musicPoll();
}

async function musicLoad() {
	const list = document.getElementById('music-list');
	document.getElementById('music-up').classList.toggle('hidden', !music.path);
	document.getElementById('music-where').textContent = music.path ? `Music / ${music.path.split('/').join(' / ')}` : 'Music';
	const seq = ++music.seq;
	list.replaceChildren();
	list.scrollTop = 0;
	let res;
	try {
		res = await fetch('api/music', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path: music.path})});
	} catch (e) {
		res = null;
	}
	if (seq !== music.seq)
		return;
	const data = res && res.ok ? await res.json() : null;
	if (seq !== music.seq)
		return;
	if (data)
		listFill(list, data.entries, entry => {
			if (entry.type !== 'dir')
				return musicPlay(entry);
			music.path = entry.path;
			musicLoad();
		});
	if (!data || !data.entries.length)
		list.append(make('div', {className: 'empty', textContent: !data ? (res && res.status === 503 ? 'Music folder not reachable. Check the drive and open Music again.' : 'Could not load this folder.') : 'No music in here.'}));
}

async function musicPlay(entry) {
	sound('launch');
	toast(`Playing ${entry.name}...`);
	await post('api/music/play', {path: entry.path});
	setTimeout(musicPoll, 800); // mpv needs a moment to open its control socket
}

async function musicPoll() { // Now playing, on the Music screen and the screensaver
	if (document.getElementById('view-music').classList.contains('hidden') && document.getElementById('saver').classList.contains('hidden'))
		return;
	let now;
	try {
		now = await (await fetch('api/music/status')).json();
	} catch (e) {
		return;
	}
	document.getElementById('music-now').classList.toggle('hidden', !now.playing);
	document.getElementById('saver-music').classList.toggle('hidden', !now.playing);
	if (!now.playing)
		return;
	const by = [now.artist, now.album].filter(Boolean).join(' - ');
	document.getElementById('music-cover').src         = now.cover;
	document.getElementById('music-title').textContent  = now.title;
	document.getElementById('music-artist').textContent = by;
	document.querySelector('#music-toggle use').setAttribute('href', now.paused ? '#i-resume' : '#i-pause');
	document.getElementById('saver-music').textContent  = `${now.paused ? 'Paused' : 'Now playing'}: ${now.title}${now.artist ? ` - ${now.artist}` : ''}`;
}

function musicUp() {
	music.path = music.path.split('/').slice(0, -1).join('/');
	musicLoad();
}

function onActivity() {
	if (Date.now() < saver.graceUntil)
		return;
	idleSince = Date.now();
	document.body.classList.remove('idle');
	hide('saver');
	document.getElementById('saver-video').pause();
}

function openItem(id) {
	const item = items[id];
	if (!item)
		return toast('Still loading, try again');
	if (item.view === 'roms') {
		romsOpen(item);
	} else if (item.view) {
		show(item.view);
	} else if (item.url) {
		sound('launch');
		toast(`Opening ${item.name}...`);
		location.href = item.url;
	} else {
		launch(item.id, item.name);
	}
}

function oskClose() {
	oskDone = null;
	hide('osk');
}

function oskOpen(input, done, label = 'Done') { // On-screen keyboard for typing with only a remote
	const board = document.getElementById('osk');
	const type  = text => {
		input.value = text === null ? input.value.slice(0, -1) : input.value + text;
		input.dispatchEvent(new Event('input'));
	};
	const key = (label, action, wide = false) => make('button', {className: wide ? 'key wide' : 'key', textContent: label, onclick: action});
	oskDone = done;
	board.replaceChildren(
		make('div', {className: 'osk-text', textContent: input.placeholder}),
		...OSK_ROWS.map(row => make('div', {className: 'osk-row'}, ...[...row].map(ch => key(ch, () => type(ch))))),
		make('div', {className: 'osk-row'}, key('Space', () => type(' '), true), key('Delete', () => type(null), true), key(label, () => {
			const finish = oskDone;
			oskClose();
			if (finish)
				finish();
		}, true)));
	board.classList.remove('hidden');
	if (document.querySelector('.pad-focus')) // Opened with the remote, start the highlight on the keyboard
		focusPad(board.querySelector('.key'));
}

function padAction(key) {
	const saverOn = !document.getElementById('saver').classList.contains('hidden');
	onActivity();
	if (saverOn) // First press only wakes the screen
		return;
	if (key === 'b')
		return padBack();
	if (key === 'a') {
		const el = document.querySelector('.pad-focus');
		return el && el.getClientRects().length ? el.click() : padMove('right');
	}
	padMove(key);
}

function padBack() {
	sound('back');
	const view = document.querySelector('.view:not(.hidden)').id;
	if (picking || browsing) { // Leave picking a button's action or the folder picker
		picking  = null;
		browsing = null;
		settingsDraw();
	} else if (!document.getElementById('osk').classList.contains('hidden'))
		oskClose();
	else if (wizard > 0)
		wizardGo(-1);
	else if (!document.getElementById('confirm').classList.contains('hidden'))
		hide('confirm');
	else if (view === 'view-local' && local.path)
		localUp();
	else if (view === 'view-music' && music.path)
		musicUp();
	else if (view === 'view-roms')
		show('arcade');
	else if (view !== 'view-home')
		show('home');
}

function padMove(direction) {
	const confirm = document.getElementById('confirm');
	const board   = document.getElementById('osk');
	const scope   = !confirm.classList.contains('hidden') ? confirm : !board.classList.contains('hidden') ? board : document;
	const targets = [...scope.querySelectorAll('button, input')].filter(el => el.getClientRects().length && !el.closest('.hidden'));
	const current = document.querySelector('.pad-focus');
	if (!targets.length)
		return;
	if (!current || !targets.includes(current))
		return focusPad(targets.find(el => el.classList.contains('tile')) || targets[0]);
	const from = current.getBoundingClientRect();
	let best = null, bestScore = Infinity;
	for (const el of targets) {
		if (el === current)
			continue;
		const to      = el.getBoundingClientRect();
		const overlap = Math.min(from.height, to.height, from.width, to.width) * 0.25; // The highlighted tile is scaled up, allow a little overlap
		const gap     = {down: to.top - from.bottom, up: from.top - to.bottom, right: to.left - from.right, left: from.left - to.right}[direction];
		if (gap < -overlap) // Only things that really are in that direction, not a neighbour sitting a few pixels lower
			continue;
		const along  = Math.max(0, gap);
		const across = direction === 'left' || direction === 'right' ? Math.max(0, to.top - from.bottom, from.top - to.bottom) : Math.max(0, to.left - from.right, from.left - to.right); // Gap between the edges, so wide boxes count as in line
		const centre = direction === 'left' || direction === 'right' ? Math.abs((to.top + to.bottom) - (from.top + from.bottom)) / 2 : Math.abs((to.left + to.right) - (from.left + from.right)) / 2;
		const score = along + across * 2 + centre * 0.1; // Prefer the nearest tile that is most in line
		if (score < bestScore) {
			best      = el;
			bestScore = score;
		}
	}
	if (best)
		focusPad(best);
}

function pickAction(action) {
	sound('click');
	if (picking.step === 'press' && action !== 'none') {
		picking.binding = {...picking.binding, press: action};
		picking.step    = 'hold';
		return settingsDraw();
	}
	const {press, binding, step} = picking;
	picking = null;
	const remotes = settings.settings.remotes.map(remote => ({...remote, buttons: {...remote.buttons}}));
	let remote    = remotes.find(found => found.id === press.id);
	if (!remote)
		remotes.push(remote = {id: press.id, name: press.name, buttons: {}});
	if (step === 'press') // Nothing: the button goes back to what it does on its own
		delete remote.buttons[press.button];
	else
		remote.buttons[press.button] = {label: press.label, press: binding.press, ...(action !== 'none' ? {hold: action} : {})};
	settingsSave({remotes: remotes.filter(found => Object.keys(found.buttons).length)}, step === 'press' ? 'Button removed' : 'Button saved');
}

function playLocal(entry) {
	sound('launch');
	toast(`Playing ${entry.name}...`);
	post('api/play', {root: local.root, path: entry.path});
}

function pollPad(now) {
	const gp = [...navigator.getGamepads()].find(Boolean);
	if (gp && document.hasFocus()) { // Ignore the controller while a game or app is in front
		const std   = gp.mapping === 'standard'; // F310 on X; on D the face buttons shift and the d-pad is axes 4/5
		const btn   = i => Boolean(gp.buttons[i] && gp.buttons[i].pressed);
		const axis  = i => gp.axes[i] || 0;
		if (gp.buttons.some(button => button.pressed) || gp.axes.some(value => Math.abs(value) > 0.3))
			flash('dev-pad');
		const state = {
			up   : std ? btn(12) || axis(1) < -0.5 : axis(5) < -0.5 || axis(1) < -0.5,
			down : std ? btn(13) || axis(1) > 0.5  : axis(5) > 0.5  || axis(1) > 0.5,
			left : std ? btn(14) || axis(0) < -0.5 : axis(4) < -0.5 || axis(0) < -0.5,
			right: std ? btn(15) || axis(0) > 0.5  : axis(4) > 0.5  || axis(0) > 0.5,
			a    : std ? btn(0) : btn(1),
			b    : std ? btn(1) : btn(2),
		};
		for (const [key, down] of Object.entries(state)) {
			if (!down) {
				delete pad[key];
			} else if (pad[key] === undefined) {
				padAction(key);
				pad[key] = now + 400;
			} else if (now >= pad[key] && key !== 'a' && key !== 'b') { // Hold a direction to keep moving
				padAction(key);
				pad[key] = now + 140;
			}
		}
	}
	requestAnimationFrame(pollPad);
}

async function post(path, body) {
	try {
		const res = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
		if (!res.ok) {
			toast(await res.text() || `Error: ${res.status}`);
			return null;
		}
		return await res.json().catch(() => ({}));
	} catch (e) {
		toast('ACID TV server is not responding');
		return null;
	}
}

function rainbow(v) {
	const a = v / 40.7; // Smooth rainbow from any number, as [r, g, b]
	return [128 + 127 * Math.sin(a), 128 + 127 * Math.sin(a + 2.09), 128 + 127 * Math.sin(a + 4.19)];
}

function romsFilter() {
	const query = document.getElementById('roms-search').value.trim().toLowerCase();
	const list  = document.getElementById('roms-list');
	const shown = roms.games.filter(game => game.name.toLowerCase().includes(query));
	list.replaceChildren();
	list.scrollTop = 0;
	document.getElementById('roms-where').textContent = `${roms.name} - ${shown.length} of ${roms.games.length} games`;
	const covers = roms.games.some(game => game.cover); // Box art grid once covers exist for this console
	list.classList.toggle('posters', covers);
	for (const game of shown) {
		const tile = document.createElement('button');
		const name = document.createElement('span');
		tile.className   = 'tile ltile';
		tile.innerHTML   = '<svg class="icon"><use href="#i-play"/></svg>';
		if (covers) {
			const cover = document.createElement(game.cover ? 'img' : 'div');
			cover.className = 'cover';
			if (game.cover) {
				cover.src     = game.cover;
				cover.loading = 'lazy';
			} else {
				cover.innerHTML = '<svg class="icon"><use href="#i-play"/></svg>';
			}
			tile.replaceChildren(cover);
		}
		name.textContent = game.name;
		tile.append(name);
		tile.onclick = () => {
			sound('launch');
			toast(`Starting ${game.name}...`);
			post('api/rom', {console: roms.console, path: game.path});
		};
		list.append(tile);
	}
	if (!shown.length) {
		const empty = document.createElement('div');
		empty.className   = 'empty';
		empty.textContent = roms.games.length ? 'No games match that search.' : 'No games copied over yet.';
		list.append(empty);
	}
}

async function romsOpen(item) {
	roms = {name: item.name, console: item.id.slice(8), games: []};
	document.getElementById('roms-search').value = '';
	show('roms');
	romsFilter();
	try {
		const res = await fetch('api/roms', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({console: item.id.slice(8)})});
		roms.games = (await res.json()).games;
	} catch (e) {
		toast('Could not load the game list');
	}
	romsFilter();
}

function saverEffect(now) {
	const box  = document.getElementById('saver-box');
	const spin = document.getElementById('saver-spin');
	const pick = ['spin', 'glitch', 'trail', 'pulse', 'flip', 'glitch', 'trail'][Math.floor(Math.random() * 7)];
	if (pick === 'spin')
		saver.rot += (Math.random() < 0.5 ? -360 : 360) * (Math.random() < 0.3 ? 2 : 1);
	else if (pick === 'flip')
		saver.flip += 360;
	else if (pick === 'pulse')
		saver.scale = 1.35;
	else if (pick === 'trail')
		saver.trailUntil = now + 3000 + Math.random() * 3000;
	else {
		box.classList.remove('glitch');
		void box.offsetWidth; // Restart the animation
		box.classList.add('glitch');
		setTimeout(() => box.classList.remove('glitch'), 700);
	}
	spin.style.transform = `rotate(${saver.rot}deg) rotateY(${saver.flip}deg) scale(${saver.scale})`;
	if (pick === 'pulse')
		setTimeout(() => {
			saver.scale = 1;
			spin.style.transform = `rotate(${saver.rot}deg) rotateY(${saver.flip}deg) scale(1)`;
		}, 700);
}

function saverCanvas() {
	const canvas  = document.getElementById('saver-canvas');
	canvas.width  = window.innerWidth * devicePixelRatio * saver.scale;
	canvas.height = window.innerHeight * devicePixelRatio * saver.scale;
	saver.ctx     = canvas.getContext('2d');
	saver.canvas  = {w: canvas.width, h: canvas.height};
	saver.t0      = performance.now();
	saver.slow    = 0;
	fadeCanvas(saver.ctx, saver.canvas, 1);
	SAVER_MODES[saver.mode].init(saver.canvas);
}

function saverLoop(now, gen) {
	if (document.getElementById('saver').classList.contains('hidden') || gen !== saver.gen)
		return;
	const dt   = Math.min((now - saver.last) / 1000, 0.05);
	saver.last = now;
	saver.slow++; // Frames drawn since this canvas was set up
	if (saver.scale > 0.5 && now - saver.t0 > 3000 && saver.slow / ((now - saver.t0) / 1000) < 30) { // Under 30 fps at full resolution: draw at half size and let CSS scale it up
		saver.scale = 0.5;
		saverCanvas();
	}
	SAVER_MODES[saver.mode].frame(saver.canvas, saver.ctx, dt, (now - saver.t0) / 1000);
	requestAnimationFrame(time => saverLoop(time, gen));
}

function saverMode() {
	const fade = document.getElementById('saver-fade');
	clearTimeout(saverTimer);
	if (document.getElementById('saver').classList.contains('hidden'))
		return;
	const video = document.getElementById('saver-video');
	if (theme === 'ps2' && !saver.noVideo) { // A recording of the real startup, kept in web/media, never in git
		for (const id of ['saver-canvas', 'saver-box', 'saver-trail'])
			document.getElementById(id).classList.add('hidden');
		video.classList.remove('hidden');
		video.onerror = () => { // Not on this TV, use the normal screensaver
			saver.noVideo = true;
			video.classList.add('hidden');
			saverMode();
		};
		if (!video.getAttribute('src'))
			video.src = 'media/ps2.webm';
		video.currentTime = 0;
		video.play().catch(() => {});
		return;
	}
	video.classList.add('hidden');
	const names = theme === 'ansi' ? ['bbs'] : ['bounce', ...Object.keys(SAVER_MODES)].filter(name => name !== saver.mode && name !== 'bbs' && (ansiFonts.length || !name.startsWith('ansi'))); // The ANSI theme only scrolls ANSI art
	const name  = names[Math.floor(Math.random() * names.length)];
	fade.classList.add('on');
	setTimeout(() => { // Swap while the screen is faded to black
		const canvas = document.getElementById('saver-canvas');
		const gen    = ++saver.gen;
		saver.font   = SAVER_FONTS[Math.floor(Math.random() * SAVER_FONTS.length)];
		saver.name   = SAVER_NAMES[Math.floor(Math.random() * SAVER_NAMES.length)];
		saver.face   = Math.random() < 0.3;
		document.getElementById('saver').classList.toggle('face', saver.face);
		document.getElementById('saver-name').style.fontFamily = `"${saver.font[0]}", Orbitron`;
		document.getElementById('saver-name').textContent      = saver.name;
		document.querySelectorAll('.saver-ghost').forEach(ghost => ghost.style.width = `${document.getElementById('saver-box').offsetWidth}px`); // Keep the trail skulls lined up with the new name
		saver.mode   = name;
		saver.last   = performance.now();
		document.getElementById('saver-box').classList.toggle('hidden', name !== 'bounce');
		document.getElementById('saver-trail').classList.toggle('hidden', name !== 'bounce');
		canvas.classList.toggle('hidden', name === 'bounce');
		canvas.classList.toggle('trip', name !== 'bounce' && Math.random() < 0.35);
		if (name === 'bounce') {
			requestAnimationFrame(time => bounceSaver(time, gen));
		} else {
			saverCanvas();
			requestAnimationFrame(time => saverLoop(time, gen));
		}
		fade.classList.remove('on');
	}, 500);
	if (theme !== 'ansi') // ANSI art keeps scrolling, every other theme changes mode every 10 seconds
		saverTimer = setTimeout(saverMode, 10000);
}

function scrollLocal(direction, id = 'local-list') {
	const list = document.getElementById(id);
	list.scrollBy({top: direction * list.clientHeight * 0.85, behavior: 'smooth'});
}

async function search(event) {
	event.preventDefault();
	const input = document.getElementById('query');
	const query = input.value.trim();
	if (!query)
		return input.focus();
	toast(`Searching for ${query}...`);
	location.href = searchUrl.replace('{q}', encodeURIComponent(query));
}

function searchLive() { // Results show up while typing, a short pause first so every key press is not a request
	clearTimeout(searchWait);
	searchWait = setTimeout(searchShow, 250);
}

function searchOpen(result) {
	sound('launch');
	if (result.kind === 'tile')
		return openItem(result.id);
	if (result.kind === 'rom') {
		toast(`Starting ${result.name}...`);
		return post('api/rom', {console: result.console, path: result.path});
	}
	if (result.kind === 'video' && !result.dir) {
		toast(`Playing ${result.name}...`);
		return post('api/play', {root: result.root, path: result.path});
	}
	if (result.kind === 'video') {
		local = {root: result.root, path: result.path};
		for (const name of ['movies', 'shows', 'unsorted'])
			document.getElementById(`ltab-${name}`).classList.toggle('active', name === result.root);
		return show('local');
	}
	if (!result.dir)
		return musicPlay(result);
	music.path = result.path;
	show('music');
}

function searchPick() { // The on-screen keyboard was hidden: move the highlight onto the results, or Go when nothing matched
	const first = document.querySelector('#search-results .result') || document.querySelector('#search-form .go');
	if (document.querySelector('.pad-focus'))
		focusPad(first);
}

async function searchShow() {
	const query = document.getElementById('query').value.trim();
	const list  = document.getElementById('search-results');
	const seq   = ++searchSeq;
	const data  = query ? await post('api/search', {q: query}) : null;
	if (seq !== searchSeq)
		return;
	document.getElementById('view-search').classList.toggle('results', Boolean(query));
	list.replaceChildren(...(data ? data.results : []).map(result => make('button', {className: 'result', onclick: () => searchOpen(result)}, make('b', {textContent: result.name}), make('span', {textContent: result.detail}))));
}

function searchStart() { // The bar on the home screen: open an empty search screen ready to type
	const input = document.getElementById('query');
	input.value = '';
	searchShow();
	show('search');
	input.focus();
	input.click();
}

function setWeather(kind) {
	const canvas = document.getElementById('fx');
	const count  = {rain: 260, storm: 340, snow: 190}[kind] || 0;
	weather.kind  = kind;
	weather.drops = [];
	for (let i = 0; i < count; i++)
		weather.drops.push({x: Math.random(), y: Math.random(), z: 0.4 + Math.random() * 0.6, phase: Math.random() * 6.28});
	canvas.width  = window.innerWidth * devicePixelRatio;
	canvas.height = window.innerHeight * devicePixelRatio;
	if (kind && !weather.running) {
		weather.running = true;
		weather.last    = performance.now();
		requestAnimationFrame(weatherFrame);
	}
	if (!kind)
		canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
}

function settingsChoice(label, key, options) {
	return make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: label}), ...options.map(([value, name]) => make('button', {className: settings.settings[key] === value ? 'pill active' : 'pill', textContent: name, onclick: () => settingsSave({[key]: value})})));
}

async function settingsDraw() {
	const body  = document.getElementById('settings-body');
	const step  = WIZARD_STEPS[wizard];
	const focus = [...body.querySelectorAll('button, input')].indexOf(document.querySelector('.pad-focus')); // Keep the highlight in place across a redraw
	document.getElementById('settings-tabs').replaceChildren(...(wizard < 0 ? SETTINGS_TABS.map(([id, name]) => make('button', {className: id === settingsTab ? 'tab active' : 'tab', textContent: name, onclick: () => {
		settingsTab = id;
		learnStop();
		picking     = null;
		browsing    = null;
		settingsDraw();
	}})) : [make('div', {className: 'wizard-step', textContent: `Setup  ${wizard + 1} / ${WIZARD_STEPS.length}`})]));
	body.replaceChildren();
	if (!settings)
		return;
	await (browsing ? settingsBrowse : {welcome: settingsWelcome, done: settingsDone, location: settingsLocation, streaming: settingsStreaming, games: settingsGames, local: settingsLocal, theme: settingsTheme, remote: settingsRemote, phone: settingsPhone, system: settingsSystem, diagnostics: settingsDiagnostics}[step || settingsTab])(body);
	if (wizard >= 0 && step !== 'welcome' && step !== 'done' && !learn && !picking)
		body.append(make('div', {className: 'settings-row wizard-nav'}, make('button', {className: 'pill', textContent: 'Back', onclick: () => wizardGo(-1)}), make('button', {className: 'pill primary', textContent: 'Next', onclick: () => wizardGo(1)})));
	const targets = [...body.querySelectorAll('button, input')];
	if (focus >= 0 && targets.length)
		focusPad(targets[Math.min(focus, targets.length - 1)]);
}

function settingsBrowse(body) { // Folder picker: open folders with OK, then pick the one that is open
	const data = browsing.data;
	const open = async path => {
		browsing.data = await post('api/browse', {path}) || browsing.data;
		settingsDraw();
	};
	body.append(
		make('h2', {textContent: browsing.title}),
		make('p', {className: 'settings-note', textContent: data ? data.path : 'Loading...'}));
	if (!data) {
		open(browsing.path);
		return;
	}
	body.append(
		make('div', {className: 'settings-row'},
			make('button', {className: 'pill primary', textContent: 'Use this folder', onclick: () => {
				const pick = browsing.pick;
				browsing   = null;
				pick(data.path);
			}}),
			make('button', {className: 'pill', textContent: 'Cancel', onclick: () => {
				browsing = null;
				settingsDraw();
			}}),
			...(data.parent ? [make('button', {className: 'pill', textContent: 'Up a folder', onclick: () => open(data.parent)})] : []),
			...data.places.map((place, n) => make('button', {className: 'pill', textContent: n ? `Drive: ${place.split('/').pop()}` : 'Home folder', onclick: () => open(place)}))),
		make('div', {className: 'settings-list'}, ...(data.folders.length ? data.folders.map(name => make('button', {className: 'pill', textContent: name, onclick: () => open(`${data.path}/${name}`)})) : [make('p', {className: 'settings-note', textContent: 'No folders in here.'})])));
}

async function settingsDiagnostics(body) {
	body.append(make('h2', {textContent: 'Diagnostics'}), make('p', {className: 'settings-note', textContent: 'Checking...'}));
	const data = await (await fetch('api/diagnostics').catch(() => null))?.json().catch(() => null);
	if (!data) {
		body.lastChild.textContent = 'ACID TV server is not responding';
		return;
	}
	body.lastChild.remove();
	body.append(
		...data.checks.map(check => make('div', {className: 'settings-row'}, make('span', {className: `diag ${check.state}`}), make('span', {className: 'settings-label', textContent: check.name}), make('span', {className: 'settings-path', textContent: check.detail}))),
		make('div', {className: 'settings-row'}, make('button', {className: 'pill', textContent: 'Check again', onclick: () => settingsDraw()})),
		make('h2', {textContent: 'Recent warnings'}),
		make('pre', {className: 'diag-log', textContent: data.logs.length ? data.logs.join('\n') : 'None since the PC started'}));
}

function settingsDone(body) {
	body.append(make('h1', {textContent: 'All set'}), make('p', {className: 'settings-note', textContent: 'Change any of this later from the gear at the top of the home screen.'}), make('button', {className: 'pill primary big', textContent: 'Start watching', onclick: () => wizardGo(1)}));
}

function settingsFolder(label, path, pick, clear) {
	return make('div', {className: 'settings-row'},
		make('span', {className: 'settings-label', textContent: label}),
		make('span', {className: 'settings-path', textContent: path || 'Not set'}),
		make('button', {className: 'pill', textContent: path ? 'Change' : 'Pick a folder', onclick: () => {
			browsing = {title: `Pick the ${label.toLowerCase()} folder`, path: path || '~', data: null, pick};
			settingsDraw();
		}}),
		...(path && clear ? [make('button', {className: 'pill', textContent: 'Clear', onclick: clear})] : []));
}

function settingsGames(body) {
	const found = settings.detected;
	body.append(make('h2', {textContent: 'Steam'}));
	if (found.steam)
		body.append(
			make('p', {className: 'settings-note', textContent: `Steam is installed with ${found.steam_games} game${found.steam_games === 1 ? '' : 's'}. New games show up by themselves once they finish downloading.`}),
			make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Steam on the Games screen'}), make('button', {className: settings.settings.steam ? 'pill active' : 'pill', textContent: settings.settings.steam ? 'Shown' : 'Hidden', onclick: () => settingsSave({steam: !settings.settings.steam})})));
	else
		body.append(make('p', {className: 'settings-note', textContent: 'Steam is not installed. Install it and your games show up here by themselves.'}));
	body.append(make('h2', {textContent: 'Retro consoles'}));
	if (!found.retroarch)
		return body.append(make('p', {className: 'settings-note', textContent: 'RetroArch is not installed. Run install.sh again and say yes to RetroArch, it sets up the consoles for you.'}));
	const consoles = Object.entries(found.consoles);
	body.append(
		make('p', {className: 'settings-note', textContent: `${found.retroarch} is installed with ${found.cores} of 7 console cores. ${consoles.length ? 'Found: ' + consoles.map(([name, count]) => `${name} (${count})`).join(', ') + '.' : 'No games found yet: put them in the ROMs folder, one folder per console (nes, snes, n64, gbc, gba, psx, psp).'}`}),
		settingsFolder('ROMs', found.roms, path => settingsSave({roms: path}, 'ROMs folder saved')),
		settingsFolder('Box art', found.covers, path => settingsSave({covers: path}, 'Box art folder saved')));
}

async function settingsLoad() {
	try {
		settings = await (await fetch('api/settings')).json();
	} catch (e) {
		toast('ACID TV server is not responding');
	}
}

function settingsLocal(body) {
	const media = settings.detected.media;
	body.append(
		make('h2', {textContent: 'Local videos'}),
		make('p', {className: 'settings-note', textContent: 'Pick the folders your movies and shows are in, on this PC or a USB drive. The Local tile shows up on the Stream screen once one is set.'}),
		...[['movies', 'Movies'], ['shows', 'Shows'], ['unsorted', 'Unsorted']].map(([root, label]) => settingsFolder(label, media[root], path => settingsSave({media: {[root]: path}}, `${label} folder saved`), () => settingsSave({media: {[root]: ''}}))),
		make('h2', {textContent: 'Music'}),
		settingsFolder('Music', settings.settings.music, path => settingsSave({music: path}, 'Music folder saved'), () => settingsSave({music: ''})));
}

function settingsLocation(body) {
	const where   = settings.settings.location;
	const input   = make('input', {type: 'text', placeholder: 'ZIP code or city', autocomplete: 'off'});
	const results = make('div', {className: 'settings-list'});
	const find    = async () => {
		results.replaceChildren(make('div', {className: 'settings-note', textContent: 'Looking it up...'}));
		const data = await post('api/geocode', {query: input.value, country: new Intl.Locale(navigator.language || 'en-US').maximize().region || ''}); // ZIP codes repeat across countries, so search this one first
		results.replaceChildren(...(data && data.places.length ? data.places.map(place => make('button', {className: 'pill', textContent: place.name, onclick: () => settingsSave({location: place}, `Weather set to ${place.name}`)})) : [make('div', {className: 'settings-note', textContent: data ? 'Nothing found, try the city name' : ''})]));
		const first = results.querySelector('button');
		if (first && document.querySelector('.pad-focus'))
			focusPad(first);
	};
	input.onclick   = () => oskOpen(input, find);
	input.onkeydown = event => {
		if (event.key === 'Enter') { // Enter on an empty box opens the on-screen keyboard, remotes with an Enter key for OK need it
			event.preventDefault();
			input.value ? find() : oskOpen(input, find);
		}
	};
	body.append(
		make('h2', {textContent: 'Weather and clock'}),
		make('p', {className: 'settings-note', textContent: where ? `Showing the weather for ${where.name}.` : 'Type your ZIP code or city to show the weather. It stays hidden until you pick a place.'}),
		make('div', {className: 'settings-row'}, input, make('button', {className: 'pill', textContent: 'Find', onclick: find}), ...(where ? [make('button', {className: 'pill', textContent: 'Turn off weather', onclick: () => settingsSave({location: null}, 'Weather turned off')})] : [])),
		results,
		settingsChoice('Temperature', 'units', [['f', '°F'], ['c', '°C']]),
		settingsChoice('Clock', 'clock', [['12', '12 hour'], ['24', '24 hour']]));
}

async function settingsOpen(tab = settingsTab) {
	const usingPad = document.querySelector('.pad-focus');
	learnStop();
	picking     = null;
	browsing    = null;
	settingsTab = tab;
	show('settings');
	await settingsLoad();
	await settingsDraw();
	if (usingPad) // Opened with the remote, start on the open tab
		focusPad(document.querySelector('#settings-tabs .tab.active'));
}

function settingsPhone(body) {
	const phone = settings.phone;
	body.append(
		make('h2', {textContent: 'Phone remote'}),
		make('p', {className: 'settings-note', textContent: 'Use a phone on the same Wi-Fi as a remote and keyboard. Each phone pairs once with the code shown here.'}),
		make('div', {className: 'settings-row'}, make('button', {className: phone.enabled ? 'pill active' : 'pill', textContent: phone.enabled ? 'On' : 'Off', onclick: () => settingsSave({phone: !phone.enabled})}), ...(phone.paired ? [make('button', {className: 'pill', textContent: `Sign out ${phone.paired} paired phone${phone.paired > 1 ? 's' : ''}`, onclick: async () => {
			if (await post('api/phone/forget', {}))
				settingsSave({}, 'Phones signed out');
		}})] : [])));
	if (!phone.enabled)
		return;
	const code = make('div', {className: 'phone-qr'});
	if (typeof qrcode === 'function') { // The QR code is drawn from the address alone, nothing outside goes into it
		const qr = qrcode(0, 'M');
		qr.addData(phone.url);
		qr.make();
		code.innerHTML = qr.createSvgTag({cellSize: 8, margin: 2, scalable: true});
	}
	body.append(make('div', {className: 'phone-pair'}, code, make('div', {},
		make('p', {className: 'settings-note', textContent: 'Scan the code or open'}), make('b', {className: 'phone-url', textContent: phone.url}),
		make('p', {className: 'settings-note', textContent: 'then type this pairing code'}), make('b', {className: 'phone-code', textContent: phone.code}),
		make('p', {className: 'settings-note', textContent: 'The code changes every 10 minutes. If the PC has a firewall, allow this port.'}))));
}

function settingsRemote(body) {
	const remotes = settings.settings.remotes;
	body.append(make('h2', {textContent: 'Remote'}));
	if (learn) {
		const asking = learn.mode === 'setup' ? ACTION_NAMES[SETUP_STEPS[learn.step]].toUpperCase() : 'ANY BUTTON';
		body.append(make('div', {className: 'remote-prompt'},
			make('span', {textContent: learn.mode === 'setup' ? `${learn.device ? learn.device.name : 'Your remote'}: press this button` : 'Press the button you want to set up, on any remote'}),
			make('b', {textContent: asking}),
			make('span', {className: 'settings-note', textContent: 'Stops by itself after 15 seconds without a press'})));
		return;
	}
	if (picking) {
		const press   = picking.press;
		const choices = [...(picking.step === 'hold' || picking.binding.press ? [['none', picking.step === 'hold' ? 'Nothing' : 'Nothing, remove it']] : []), ...Object.entries(ACTION_NAMES), ...Object.values(items).filter(item => !item.view).map(item => [`tile:${item.id}`, `Open ${item.name}`])];
		body.append(
			make('p', {className: 'settings-note', textContent: `${press.label} on ${press.name}: ${picking.step === 'press' ? 'what should a press do?' : `a press does ${actionName(picking.binding.press)}, what should holding it do?`}`}),
			make('div', {className: 'settings-list'}, ...choices.map(([action, name]) => make('button', {className: picking.binding[picking.step] === action ? 'pill active' : 'pill', textContent: name, onclick: () => pickAction(action)}))));
		return;
	}
	body.append(make('p', {className: 'settings-note', textContent: remotes.length ? 'Pick a button to change it. Every button works in every app: BACK goes back in Steam, the video player and games too. A HOME key brings ACID TV back unless you give it something else.' : 'A typical air mouse works already: arrows move, left click is OK, right click is BACK. Set up a remote to use any remote, IR receiver or keyboard, and give any button any action.'}),
		make('div', {className: 'settings-row'},
			make('button', {className: 'pill primary', textContent: 'Set up a remote', onclick: () => learnStart('setup')}),
			make('button', {className: 'pill', textContent: 'Set up one button', onclick: () => learnStart('bind')})));
	for (const remote of remotes) {
		body.append(make('h3', {textContent: remote.name || remote.id}),
			make('div', {className: 'settings-list'}, ...Object.entries(remote.buttons).map(([button, binding]) => make('button', {className: 'pill', textContent: `${binding.label || button}: ${actionName(binding.press)}${binding.hold ? `, hold: ${actionName(binding.hold)}` : ''}`, onclick: () => {
				picking = {press: {id: remote.id, name: remote.name, button, label: binding.label || button}, step: 'press', binding: {...binding}};
				settingsDraw();
			}}))),
			make('div', {className: 'settings-row'}, make('button', {className: 'pill', textContent: `Remove ${remote.name || remote.id}`, onclick: () => settingsSave({remotes: remotes.filter(other => other !== remote)}, 'Remote removed')})));
	}
}

async function settingsSave(change, message) {
	if (!await post('api/settings', change))
		return settingsDraw(); // The error is in a toast, show the screen again so it can be retried
	if (message)
		toast(message);
	await settingsLoad();
	settingsDraw();
	loadItems(); // Units, clock and tiles may have changed
	checkWeather();
}

function settingsStreaming(body) {
	body.append(
		make('h2', {textContent: 'Streaming services'}),
		make('p', {className: 'settings-note', textContent: 'Turn on the services you use, they show up on the Stream screen.'}),
		make('div', {className: 'grid settings-grid'}, ...[{id: 'moviedb', name: 'MovieDB', color: '#f5c518', art: 'logos/moviedb.svg', on: settings.settings.moviedb}, ...settings.services].map(service => {
			const tile = make('button', {className: service.on ? 'tile service on' : 'tile service', onclick: () => settingsSave(service.id === 'moviedb' ? {moviedb: !service.on} : {services: settings.services.filter(other => other.id === service.id ? !other.on : other.on).map(other => other.id)})});
			tile.style.setProperty('--brand', service.color);
			tile.append(make('div', {className: 'brand'}, service.art ? make('img', {src: service.art, alt: ''}) : make('span', {textContent: service.name, style: `color: ${service.color}`})), make('span', {className: 'label', textContent: service.name}));
			return tile;
		})));
}

async function settingsSystem(body) {
	let sys;
	try {
		sys = await (await fetch('api/system')).json();
	} catch (e) {
		return;
	}
	const pill = (text, action, className = 'pill') => make('button', {className, textContent: text, onclick: action});
	const run  = async (path, data) => {
		if (await post(path, data))
			settingsDraw();
	};
	const level  = make('b', {className: 'volume'});
	const mute   = pill('', () => volume({mute: true}));
	const shown  = now => { // Volume changes update these two in place, redrawing the whole screen made it flash
		level.textContent = now.volume === null ? 'No audio' : `${now.volume}%${now.muted ? ' (muted)' : ''}`;
		mute.textContent  = now.muted ? 'Unmute' : 'Mute';
	};
	const volume = async data => {
		if (await post('api/volume', data))
			shown(await (await fetch('api/system')).json());
	};
	shown(sys);
	body.append(
		make('h2', {textContent: 'System'}),
		make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Volume'}), pill('−', () => volume({step: -5})), level, pill('+', () => volume({step: 5})), mute),
		make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Sound out of'}), ...sys.outputs.map(output => pill(output.name, () => run('api/output', {id: output.id}), output.id === sys.output ? 'pill active' : 'pill'))),
		make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Power'}), pill('Restart', () => confirmDo('Restart the PC?', () => post('api/power', {action: 'reboot'}))), pill('Shut down', () => confirmDo('Shut down the PC?', () => post('api/power', {action: 'poweroff'})))),
		make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Version'}), make('span', {className: 'settings-note', textContent: sys.version || 'Unknown'}), ...(sys.update ? [pill('Update', async () => {
			toast('Updating...');
			const data = await post('api/update', {});
			if (data)
				toast(data.message);
		}, 'pill primary')] : [])),
		make('div', {className: 'settings-row'}, make('span', {className: 'settings-label', textContent: 'Setup'}), pill('Run the first time setup again', wizardStart)));
}

function settingsTheme(body) {
	body.append(make('h2', {textContent: 'Theme'}),
		make('p', {className: 'settings-note', textContent: 'Changes the look right away. The ones named after other TVs and consoles only borrow their layout and feel.'}),
		make('div', {className: 'settings-list'}, ...THEMES.map(([id, name]) => make('button', {className: id === settings.settings.theme ? 'pill active' : 'pill', textContent: name, onclick: () => settingsSave({theme: id}, `${name} theme`)}))));
}

function settingsWelcome(body) {
	body.append(
		make('h1', {textContent: 'Welcome to ACID TV'}),
		make('p', {className: 'settings-note', textContent: 'A few quick steps: your remote, the weather and your streaming services. Everything can be changed later in Settings.'}),
		make('div', {className: 'settings-row center'}, make('button', {className: 'pill primary big', textContent: 'Start', onclick: () => wizardGo(1)}), make('button', {className: 'pill', textContent: 'Skip setup', onclick: () => wizardGo(WIZARD_STEPS.length)})));
}

function setFormats(timezone) {
	const clock = {hour: 'numeric', minute: '2-digit', hour12: config.clock !== '24'};
	try {
		timeFormat = new Intl.DateTimeFormat(undefined, {...clock, timeZone: timezone || undefined});
		dateFormat = new Intl.DateTimeFormat(undefined, {weekday: 'long', month: 'long', day: 'numeric', timeZone: timezone || undefined});
	} catch (e) { // A timezone this browser does not know, keep the system one
		timeFormat = new Intl.DateTimeFormat(undefined, clock);
		dateFormat = new Intl.DateTimeFormat(undefined, {weekday: 'long', month: 'long', day: 'numeric'});
	}
}

function show(view) {
	for (const el of document.querySelectorAll('.view'))
		el.classList.toggle('hidden', el.id !== `view-${view}`);
	document.getElementById('back').classList.toggle('hidden', view === 'home' || wizard >= 0);
	oskClose();
	document.getElementById('fx').classList.toggle('hidden', view !== 'home'); // Weather only falls on the home screen
	if (view === 'arcade' || view === 'watch' || view === 'social')
		loadItems();
	if (view === 'local')
		localLoad();
	if (view === 'music') {
		musicLoad();
		musicPoll();
	}
}

async function showCount(tile, id) {
	try {
		const count = (await (await fetch(`api/count/${id}`)).json()).count;
		if (count > 1) {
			const badge = document.createElement('span');
			badge.className   = 'count';
			badge.textContent = `${count} online`;
			tile.append(badge);
		}
	} catch (e) {
		// Site unreachable: no badge
	}
}

function sound(kind) {
	audio = audio || new AudioContext();
	const notes = {hover: [[1500, 0.035, 0.03]], click: [[620, 0.07, 0.07], [930, 0.06, 0.05]], back: [[700, 0.07, 0.07], [440, 0.08, 0.06]], launch: [[523, 0.08, 0.06], [659, 0.08, 0.06], [784, 0.08, 0.06], [1047, 0.16, 0.05]]}[kind];
	let at = audio.currentTime;
	for (const [freq, length, volume] of notes) { // Short notes with a fast fade, played one after another
		const osc  = audio.createOscillator();
		const gain = audio.createGain();
		osc.type = kind === 'hover' ? 'sine' : 'triangle';
		osc.frequency.setValueAtTime(freq, at);
		gain.gain.setValueAtTime(volume, at);
		gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
		osc.connect(gain).connect(audio.destination);
		osc.start(at);
		osc.stop(at + length);
		at += length * 0.8;
	}
}

function startSaver(preview = false) {
	const box   = document.getElementById('saver-box');
	const trail = document.getElementById('saver-trail');
	hide('confirm');
	for (const el of document.querySelectorAll('.pad-focus')) // Waking with the OK click must not launch the old highlight
		el.classList.remove('pad-focus');
	document.getElementById('saver').classList.remove('hidden');
	box.classList.remove('hidden'); // Measured below, so it has to be shown
	trail.classList.remove('hidden');
	saver.mode       = '';
	saver.graceUntil = preview ? Date.now() + 1500 : 0; // The click that opened the preview should not close it
	saver.history    = [];
	saver.trailUntil = 0;
	saver.nextEffect = performance.now() + 2500;
	trail.replaceChildren();
	for (let i = 0; i < SAVER_GHOSTS; i++) {
		const ghost = document.createElement('div');
		ghost.className   = 'saver-ghost';
		ghost.style.width = `${box.offsetWidth}px`; // Same width as the box so the skull lines up
		ghost.innerHTML = '<svg class="saver-skull"><use href="#i-skull"/></svg><img class="saver-face" src="img/acid.png" alt="">';
		trail.append(ghost);
	}
	saver.x    = Math.random() * (window.innerWidth  - box.offsetWidth);
	saver.y    = Math.random() * (window.innerHeight - box.offsetHeight);
	saver.dx   = Math.random() < 0.5 ? 1 : -1;
	saver.dy   = Math.random() < 0.5 ? 1 : -1;
	saver.last = performance.now();
	saverMode();
}

function tab(section) {
	for (const name of ['games', 'consoles', 'acid']) {
		document.getElementById(`tab-${name}`).classList.toggle('active', name === section);
		document.getElementById(`grid-${name}`).classList.toggle('hidden', name !== section);
	}
}

function themeApply(id) {
	theme = id;
	localStorage.setItem('theme', id);
	document.documentElement.dataset.theme = id;
	const link = document.getElementById('theme-css');
	if (id === 'acid')
		link.removeAttribute('href');
	else if (link.getAttribute('href') !== `themes/${id}.css`) // index.html may have set it already
		link.href = `themes/${id}.css`;
	const gen    = ++themeGen;
	const bg     = THEME_BG[id];
	const canvas = document.getElementById('theme-bg');
	canvas.style.display = bg ? 'block' : '';
	if (!bg)
		return;
	const scale   = id === 'ansi' ? 1 : 0.5; // Smooth backgrounds can be drawn at half size, ANSI blocks need every pixel
	canvas.width  = innerWidth * devicePixelRatio * scale;
	canvas.height = innerHeight * devicePixelRatio * scale;
	const ctx     = canvas.getContext('2d');
	const s       = {w: canvas.width, h: canvas.height};
	let last      = performance.now();
	bg.init(s);
	const frame = now => {
		if (gen !== themeGen)
			return;
		const dt = Math.min((now - last) / 1000, 0.05);
		last     = now;
		if (document.getElementById('saver').classList.contains('hidden')) // Nothing to draw under the screensaver
			bg.frame(s, ctx, dt, now / 1000);
		requestAnimationFrame(frame);
	};
	requestAnimationFrame(frame);
}

function tick() {
	const now  = new Date();
	const idle = Date.now() - idleSince;
	document.getElementById('time').textContent       = timeFormat.format(now);
	document.getElementById('date').textContent       = dateFormat.format(now);
	document.getElementById('saver-time').textContent = timeFormat.format(now);
	if (idle > CURSOR_HIDE_MS)
		document.body.classList.add('idle');
	if (idle > SAVER_MS && document.getElementById('saver').classList.contains('hidden'))
		startSaver();
}

function toast(text, ms = 4000) {
	const el = document.getElementById('toast');
	el.textContent = text;
	el.classList.remove('hidden');
	clearTimeout(toastTimer);
	toastTimer = setTimeout(() => el.classList.add('hidden'), ms);
}

function typing(active) {
	document.getElementById('view-search').classList.toggle('typing', active); // Lift the box above the on-screen keyboard while it is open
}

function weatherFrame(now) {
	const canvas = document.getElementById('fx');
	const ctx    = canvas.getContext('2d');
	const dt     = Math.min((now - weather.last) / 1000, 0.05);
	const w      = canvas.width;
	const h      = canvas.height;
	weather.last = now;
	if (!weather.kind) {
		weather.running = false;
		return;
	}
	if (canvas.classList.contains('hidden') || !document.getElementById('saver').classList.contains('hidden')) // Nothing to draw behind other views or the saver
		return requestAnimationFrame(weatherFrame);
	ctx.clearRect(0, 0, w, h);
	if (weather.kind === 'snow') {
		ctx.fillStyle = '#ffffff';
		for (const flake of weather.drops) {
			flake.y     += dt * 0.06 * flake.z;
			flake.phase += dt * 1.2;
			if (flake.y > 1.02) {
				flake.y = -0.02;
				flake.x = Math.random();
			}
			ctx.globalAlpha = 0.35 + flake.z * 0.5;
			ctx.beginPath();
			ctx.arc((flake.x + Math.sin(flake.phase) * 0.008) * w, flake.y * h, flake.z * 3.2 * devicePixelRatio, 0, 6.28);
			ctx.fill();
		}
	} else {
		ctx.strokeStyle = '#9ecfff';
		ctx.lineWidth   = 1.3 * devicePixelRatio;
		for (const drop of weather.drops) {
			drop.y += dt * 1.1 * drop.z;
			drop.x -= dt * 0.12 * drop.z;
			if (drop.y > 1.02 || drop.x < -0.02) {
				drop.y = -0.05;
				drop.x = Math.random() * 1.1;
			}
			ctx.globalAlpha = 0.15 + drop.z * 0.35;
			ctx.beginPath();
			ctx.moveTo(drop.x * w, drop.y * h);
			ctx.lineTo((drop.x + 0.004 * drop.z) * w, (drop.y - 0.035 * drop.z) * h);
			ctx.stroke();
		}
		if (weather.kind === 'storm') { // Lightning every so often
			if (now > weather.nextFlash) {
				weather.flash     = 1;
				weather.nextFlash = now + 6000 + Math.random() * 10000;
			}
			if (weather.flash > 0) {
				ctx.globalAlpha = weather.flash * 0.5 * (Math.random() < 0.7 ? 1 : 0.3);
				ctx.fillStyle   = '#e8f0ff';
				ctx.fillRect(0, 0, w, h);
				weather.flash   = Math.max(0, weather.flash - dt * 2.5);
			}
		}
	}
	ctx.globalAlpha = 1;
	requestAnimationFrame(weatherFrame);
}

function wizardGo(step) {
	wizard += step;
	learnStop();
	picking = null;
	if (wizard < 0)
		wizard = 0;
	if (wizard < WIZARD_STEPS.length)
		return settingsDraw();
	wizard = -1;
	post('api/settings', {setup: true}).then(() => {
		config.setup = true;
		show('home');
	});
}

async function wizardStart() {
	wizard = 0;
	show('settings');
	await settingsLoad();
	settingsDraw();
}

document.addEventListener('keydown', event => { // Remote buttons that send keys, registered before onActivity so the first press only wakes the saver
	if (event.altKey && event.key === 'ArrowLeft') { // remote.py turns the remote BACK button into browser Back, which here means the B button
		event.preventDefault();
		padAction('b');
		return;
	}
	const action = !event.altKey && PAD_KEYS[event.code];
	if (!action || (event.target.matches('input') && (action === 'left' || action === 'right' || action === 'a'))) // Typing in the search box still works
		return;
	event.preventDefault();
	padAction(action);
}, true);

document.addEventListener('click', event => { // An air mouse OK is the left click, aim it at the highlight while there is one
	const el = document.querySelector('.pad-focus');
	if (!event.isTrusted || !el || el.contains(event.target))
		return;
	event.preventDefault();
	event.stopImmediatePropagation();
	el.click();
}, true);

document.addEventListener('click', event => { // A click anywhere else hides the on-screen keyboard
	if (!document.getElementById('osk').classList.contains('hidden') && !event.target.closest('#osk, input'))
		oskClose();
}, true);

for (const event of ['mousemove', 'mousedown', 'keydown', 'wheel'])
	document.addEventListener(event, onActivity, true);

document.addEventListener('mouseover', event => heroSet(event.target)); // The banner follows the pointer too

for (const event of ['mousemove', 'mousedown', 'keydown', 'wheel'])
	document.addEventListener(event, () => flash('dev-mouse'), true);

document.addEventListener('mouseover', event => {
	const el = event.target.closest('button, input');
	if (el && el !== hovered && !document.body.classList.contains('idle'))
		sound('hover');
	hovered = el;
});

document.addEventListener('click', event => {
	const el = event.target.closest('button');
	if (el && !el.closest('.grid, .local-grid')) // Tiles that start something play the launch sound instead
		sound(el.id === 'back' || el.id === 'local-up' ? 'back' : 'click');
}, true);

document.addEventListener('mousemove', event => {
	padPointer ??= [event.screenX, event.screenY];
	if (Math.hypot(event.screenX - padPointer[0], event.screenY - padPointer[1]) < 40) // Ignore the small drift of an air mouse held still
		return;
	for (const el of document.querySelectorAll('.pad-focus'))
		el.classList.remove('pad-focus');
});

fetch('data/ansi.json').then(res => res.json()).then(fonts => ansiFonts = fonts).catch(() => {});

for (const [family] of SAVER_FONTS) // Load the saver fonts up front so canvas text never falls back
	document.fonts.load(`40px "${family}"`, 'ACID TV HACK THE PLANET');

requestAnimationFrame(pollPad);
loadItems();
settingsLoad();
checkNet();
checkDevices();
checkWeather();
tick();
setInterval(tick, 1000);
setInterval(checkNet, 30000);
setInterval(checkItems, 10000);
setInterval(checkDevices, 2000);
setInterval(checkWeather, 600000);
setInterval(musicPoll, 3000);
