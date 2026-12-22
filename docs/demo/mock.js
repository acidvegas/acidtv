// acidtv - Developed by acidvegas (https://github.com/acidvegas/acidtv)
// mock.js - stands in for acidtv.py so the real home screen runs on a static site with sample data

(() => {
	const params  = new URLSearchParams(location.search);
	const STEAM   = [[620, 'Portal 2'], [413150, 'Stardew Valley'], [1145360, 'Hades'], [504230, 'Celeste'], [367520, 'Hollow Knight'], [105600, 'Terraria'], [646570, 'Slay the Spire'], [588650, 'Dead Cells'], [1794680, 'Vampire Survivors']];
	const CONSOLES = {nes: ['NES', '#e60012'], snes: ['Super Nintendo', '#e60012'], n64: ['Nintendo 64', '#069330'], gbc: ['Game Boy Color', '#b80a41'], gba: ['GBA', '#4e4ba8'], psx: ['PlayStation', '#ffc001'], psp: ['PSP', '#e8e8e8']};
	const ROMS    = {
		nes : ['Micro Mages', 'Lizard', 'Battle Kid', 'Nova the Squirrel', 'Twin Dragons', 'Alter Ego', 'From Below', 'Witch n Wiz'],
		snes: ['Super Boss Gaiden', 'Nekotako', 'Dottie Flowers', 'Classic Kong', 'Tetris Attack Homebrew'],
		n64 : ['Portal 64', 'Super Mario 64 Land Demo', 'Toad Racer'],
		gbc : ['Tobu Tobu Girl', 'Dangan', 'Deadeus', 'Infinity', 'Black Castle'],
		gba : ['Anguna', 'Goodboy Galaxy Demo', 'Motocross Challenge', 'Celeste Classic'],
		psx : ['Sample Disc - Demo 1', 'Sample Disc - Demo 2', 'Net Yaroze Collection'],
		psp : ['Kurok', 'Cave Story PSP', 'Bubble Bobble Homebrew'],
	};
	const MEDIA   = {
		movies  : {'Night of the Living Dead (1968)': ['Night.of.the.Living.Dead.1968.mkv'], 'Nosferatu (1922)': ['Nosferatu.1922.mp4'], 'Metropolis (1927)': ['Metropolis.1927.mkv'], 'Plan 9 from Outer Space (1957)': ['Plan.9.from.Outer.Space.1957.mkv'], 'The General (1926)': ['The.General.1926.mp4'], 'His Girl Friday (1940)': ['His.Girl.Friday.1940.mkv'], 'Charade (1963)': ['Charade.1963.mkv'], 'Detour (1945)': ['Detour.1945.mp4']},
		shows   : {'The Twilight Zone': ['Season 1'], 'The Twilight Zone/Season 1': Array.from({length: 10}, (_, i) => `The.Twilight.Zone.S01E${String(i + 1).padStart(2, '0')}.mkv`), 'Bonanza': ['Season 1'], 'Bonanza/Season 1': Array.from({length: 6}, (_, i) => `Bonanza.S01E${String(i + 1).padStart(2, '0')}.mkv`)},
		unsorted: {'': ['Big.Buck.Bunny.2008.1080p.mkv', 'Sintel.2010.1080p.mkv', 'Tears.of.Steel.2012.mkv', 'Elephants.Dream.2006.mp4']},
	};
	const HUES    = ['#ff4d8d', '#8b5cff', '#00e0ff', '#ffc371', '#00f5a0', '#ff5f6d', '#4facfe', '#ffd200'];

	const SERVICES = [['watch-netflix', 'Netflix', 'https://www.netflix.com/', '#e50914'], ['watch-youtube', 'YouTube', 'https://www.youtube.com/', '#ff0033'], ['watch-prime', 'Prime Video', 'https://www.primevideo.com/', '#00a8e1'], ['watch-disney', 'Disney+', 'https://www.disneyplus.com/', '#113ccf'], ['watch-hbomax', 'HBO Max', 'https://play.hbomax.com/', '#7b4dff'], ['watch-hulu', 'Hulu', 'https://www.hulu.com/', '#1ce783'], ['watch-appletv', 'Apple TV+', 'https://tv.apple.com/', '#e8e8ed'], ['watch-paramount', 'Paramount+', 'https://www.paramountplus.com/', '#2f7bff'], ['watch-peacock', 'Peacock', 'https://www.peacocktv.com/', '#f5c518'], ['watch-crunchyroll', 'Crunchyroll', 'https://www.crunchyroll.com/', '#f47521'], ['watch-tubi', 'Tubi', 'https://tubitv.com/', '#a05cff'], ['watch-pluto', 'Pluto TV', 'https://pluto.tv/', '#fff200'], ['watch-roku', 'The Roku Channel', 'https://therokuchannel.roku.com/', '#6f1ab1'], ['watch-plex', 'Plex', 'https://app.plex.tv/', '#e5a00d'], ['watch-twitch', 'Twitch', 'https://www.twitch.tv/', '#9146ff'], ['watch-sling', 'Sling TV', 'https://watch.sling.com/', '#1c9ce6'], ['watch-fubo', 'Fubo', 'https://www.fubo.tv/', '#fa4616'], ['watch-spotify', 'Spotify', 'https://open.spotify.com/', '#1db954']];
	const DEVICES  = [{id: '0001:0001', name: '2.4G Air Mouse Remote'}, {id: '0001:0002', name: 'USB Gamepad'}, {id: '0001:0003', name: 'Wireless Keyboard'}];

	let settings = {location: {name: 'Las Vegas, Nevada, US', lat: 36.17, lon: -115.14, timezone: ''}, units: 'f', clock: '12', services: ['watch-netflix', 'watch-youtube', 'watch-prime', 'watch-disney', 'watch-hbomax', 'watch-hulu', 'watch-tubi', 'watch-pluto', 'watch-spotify'], moviedb: true, steam: true, media: {movies: '/media/tv/Movies', shows: '/media/tv/Shows', unsorted: '/media/tv/Downloads'}, roms: '~/Games/ROMs', covers: '~/Games/covers', device: null, buttons: null, setup: true};
	let system   = {volume: 40, muted: false, outputs: [{id: 1, name: 'HDMI / TV'}, {id: 2, name: 'Built-in speakers'}], output: 1, version: 'demo'};
	let phone    = {enabled: false, paired: 0, url: 'http://192.0.2.10:8081/', code: ''};

	if (params.has('embed')) // scrollIntoView also scrolls the page an embedded preview sits in, keep the tour from dragging the site around
		Element.prototype.scrollIntoView = function () {};

	function poster(title, i) { // Generated cover art, so the demo needs no copyrighted images
		const a = HUES[i % HUES.length], b = HUES[(i + 3) % HUES.length];
		const words = title.replace(/\s*\(\d{4}\)$/, '').split(' ');
		const lines = words.reduce((rows, word) => (rows.at(-1) + ' ' + word).length > 12 && rows.at(-1) ? [...rows, word] : [...rows.slice(0, -1), (rows.at(-1) + ' ' + word).trim()], ['']);
		const text  = lines.map((line, n) => `<text x="150" y="${300 + (n - lines.length / 2) * 38}" font-family="Outfit, sans-serif" font-size="32" font-weight="800" fill="#fff" text-anchor="middle">${line.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</text>`).join('');
		const svg   = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 450"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="300" height="450" fill="#0b0d14"/><rect width="300" height="450" fill="url(#g)" opacity=".55"/><circle cx="${60 + i * 37 % 180}" cy="${90 + i * 53 % 120}" r="120" fill="${b}" opacity=".35"/>${text}</svg>`;
		return 'data:image/svg+xml,' + encodeURIComponent(svg);
	}

	function items() {
		const list = [];
		if (Object.values(settings.media).some(Boolean))
			list.push({id: 'local', name: 'Local', section: 'watch', view: 'local'});
		if (settings.moviedb)
			list.push({id: 'moviedb', name: 'MovieDB', section: 'watch', url: 'https://movies.supernets.org/?remote=1', color: '#f5c518', art: 'logos/moviedb.svg'});
		for (const [id, name, url, color] of SERVICES)
			if (settings.services.includes(id))
				list.push({id, name, section: 'watch', url, color, art: `logos/${id}.svg`});
		list.push({id: 'watch-radio', name: 'ACID RADIO', section: 'watch', url: 'https://radio.acid.vegas/', color: '#0daa1e', art: 'logos/watch-radio.png'});
		if (settings.steam)
			list.push({id: 'steam', name: 'Steam', section: 'games', color: '#1b2838', art: 'logos/steam.svg'});
		for (const [appid, name] of settings.steam ? STEAM : [])
			list.push({id: `steam-${appid}`, name, section: 'games', art: `https://shared.cloudflare.steamstatic.com/store_item_assets/steam/apps/${appid}/header.jpg`});
		for (const [id, [name, color]] of Object.entries(CONSOLES))
			list.push({id: `console-${id}`, name, section: 'consoles', view: 'roms', color, art: `logos/console-${id}.svg`});
		list.push({id: 'social-hardchats', name: 'HARDCHATS', section: 'social', url: 'https://hardchats.com/', color: '#e8e8e8', count: true, art: 'logos/social-hardchats.png'});
		for (const [id, name] of [['arcade', 'ACID//ARCADE'], ['chess', 'Chess'], ['draw', 'Draw'], ['casino', 'Casino'], ['scrabble', 'Scrabble'], ['wordle', 'Wordle'], ['maze', 'Maze'], ['wallstreet', 'Wall Street'], ['horses', 'Horse Racing'], ['snake', 'Snake'], ['shooter', 'Shooter'], ['pool', 'Pool'], ['cartel', 'Acid Cartel']])
			list.push({id: `acid-${id}`, name, section: 'acid', url: `https://${id}.acid.vegas/`, art: id === 'arcade' ? 'https://arcade.acid.vegas/static/apple-touch-icon.png' : `https://arcade.acid.vegas/static/games/${id}.png`});
		return list.map(item => ({url: '', view: '', color: '', count: false, art: '', ...item}));
	}

	function save(change) { // Same rules as acidtv.py, minus the checks
		for (const [key, value] of Object.entries(change)) {
			if (key === 'remote') {
				settings.device  = value && value.device;
				settings.buttons = value && value.buttons;
			} else if (key === 'phone') {
				phone.enabled = value;
				phone.code    = value ? String(Math.floor(Math.random() * 1e6)).padStart(6, '0') : '';
			} else {
				settings[key] = value;
			}
		}
	}

	async function weather() {
		const where = settings.location;
		const url   = `https://api.open-meteo.com/v1/forecast?latitude=${where.lat}&longitude=${where.lon}&current=temperature_2m,weather_code,is_day&temperature_unit=${settings.units === 'c' ? 'celsius' : 'fahrenheit'}&timezone=auto&forecast_days=1`;
		const now   = (await (await realFetch(url)).json()).current;
		return {temp: Math.round(now.temperature_2m), code: params.get('weather') ? Number(params.get('weather')) : now.weather_code, day: Boolean(now.is_day)};
	}

	async function geocode(query, country) {
		const url  = `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(query)}&count=6&language=en&format=json`;
		let data   = /^[A-Z]{2}$/.test(country) && /\d/.test(query) ? await (await realFetch(`${url}&countryCode=${country}`)).json() : {};
		if (!data.results)
			data = await (await realFetch(url)).json();
		return (data.results || []).map(place => ({name: [place.name, place.admin1, place.country_code].filter(Boolean).join(', '), lat: place.latitude, lon: place.longitude, timezone: place.timezone || ''}));
	}

	function local(body) {
		const tree  = MEDIA[body.root] || {};
		const names = tree[body.path || ''] || (body.path ? [] : Object.keys(tree).filter(name => !name.includes('/')));
		let n = 0;
		const entries = names.map(name => {
			const path = body.path ? `${body.path}/${name}` : name;
			const dir  = path in tree || !/\.\w{3}$/.test(name);
			return {type: dir ? 'dir' : 'video', name: dir ? name : name.replace(/\.\w{3}$/, '').replace(/[._]/g, ' '), path, poster: dir && body.root !== 'shows' || dir && !body.path ? poster(name, n++) : ''};
		});
		return {path: body.path || '', entries};
	}

	function roms(body) {
		return {games: (ROMS[body.console] || []).map((name, i) => ({name, path: `${name}.rom`, cover: poster(name, i + name.length)}))};
	}

	const json      = (data, status = 200) => new Response(JSON.stringify(data), {status, headers: {'Content-Type': 'application/json'}});
	const realFetch = window.fetch.bind(window);

	window.fetch = async (input, init = {}) => {
		const url = new URL(typeof input === 'string' ? input : input.url, location.href);
		if (params.has('embed') && !params.has('saver') && url.pathname.endsWith('/data/ansi.json')) // Embedded previews skip the 17 MB of screensaver fonts they never show
			return json([]);
		const api = url.pathname.match(/\/api\/(.+)$/);
		if (!api || url.origin !== location.origin)
			return realFetch(input, init);
		const body = init.body ? JSON.parse(init.body) : {};
		const later = text => setTimeout(() => window.toast && toast(text), 900);
		switch (api[1]) {
			case 'items'   : return json({items: items(), errors: [], search_url: 'https://www.google.com/search?q={q}', timezone: settings.location ? settings.location.timezone : '', units: settings.units, clock: settings.clock, setup: settings.setup});
			case 'devices' : return json({temp: 46 + Math.round(Math.random() * 6), mic: true, mic_live: false, mouse: true, pad: true});
			case 'status'  : return json({online: navigator.onLine});
			case 'weather' : if (!settings.location) return json({}, 404); try { return json(await weather()); } catch (e) { return json({}, 502); }
			case 'settings':
				if (init.method === 'POST') {
					save(body);
					return json({ok: true});
				}
				return json({settings, services: SERVICES.map(([id, name, , color]) => ({id, name, color, art: `logos/${id}.svg`, on: settings.services.includes(id)})), devices: DEVICES, phone, detected: {steam: true, steam_games: STEAM.length, retroarch: 'RetroArch (Flatpak)', cores: 7, consoles: Object.fromEntries(Object.entries(ROMS).map(([id, games]) => [CONSOLES[id][0], games.length])), roms: '/home/tv/Games/ROMs', covers: '/home/tv/Games/covers', media: settings.media}});
			case 'geocode' : try { return json({places: await geocode(body.query, body.country)}); } catch (e) { return new Response('Could not reach the weather service', {status: 502}); }
			case 'system'  : return json(system);
			case 'browse'  : { // A made up folder tree for the folder picker
				const path = !body.path || body.path === '~' ? '/home/tv' : body.path.replace(/\/+$/, '');
				const tree = {'/home/tv': ['Downloads', 'Games', 'Movies', 'Music', 'Videos'], '/home/tv/Games': ['ROMs', 'covers'], '/home/tv/Movies': ['Classics', 'Kids'], '/media/tv': ['Movies', 'Shows', 'Downloads']};
				return json({path, parent: path.split('/').slice(0, -1).join('/') || '/', folders: tree[path] || [], places: ['/home/tv', '/media/tv']});
			}
			case 'volume'  : system.volume = Math.max(0, Math.min(100, system.volume + (body.step || 0))); if (body.mute) system.muted = !system.muted; return json({ok: true});
			case 'output'  : system.output = body.id; return json({ok: true});
			case 'phone/forget': phone.paired = 0; return json({ok: true});
			case 'update'  : return json({message: 'Demo: a real ACID TV pulls the latest version here'});
			case 'power'   : later('Demo: a real ACID TV restarts or shuts down here'); return json({ok: true});
			case 'local'   : return json(local(body));
			case 'roms'    : return json(roms(body));
			case 'launch'  :
			case 'rom'     :
			case 'play'    :
			case 'desktop' : later('Demo: on a real ACID TV this starts it fullscreen'); return json({ok: true});
		}
		if (api[1].startsWith('count/'))
			return json({count: 20 + Math.floor(Math.random() * 40)});
		return json({}, 404);
	};

	document.addEventListener('DOMContentLoaded', () => { // app.js is deferred too, so its functions exist by now
		const open = window.openItem;
		window.openItem = id => { // Sites open in a new tab instead of replacing the demo
			const item = items().find(item => item.id === id);
			if (item && item.url && !item.view) {
				sound('launch');
				toast(`Opening ${item.name} in a new tab...`);
				return window.open(item.url, '_blank', 'noopener');
			}
			return open(id);
		};
		window.search = event => {
			event.preventDefault();
			const query = document.getElementById('query').value.trim();
			if (query)
				window.open(`https://www.google.com/search?q=${encodeURIComponent(query)}`, '_blank', 'noopener');
		};

		if (!params.has('embed')) { // Full demo: a small way back to the project site
			const link = document.createElement('a');
			link.href        = '../';
			link.textContent = 'ACID TV demo  ·  back to the site';
			link.style.cssText = 'position:fixed;left:1.2vw;bottom:1.2vh;z-index:9;padding:.8vh 1.2vw;border-radius:2vh;font:600 1.6vh Outfit,sans-serif;color:#9aa3c7;background:rgba(16,19,32,.72);border:1px solid rgba(255,255,255,.09);text-decoration:none';
			document.body.append(link);
			setTimeout(() => toast('Demo with sample data. Arrow keys move, Enter opens, Escape or Backspace goes back'), 1500);
			document.addEventListener('keydown', event => { // No BACK helper in a browser tab, so give keyboard users a way back
				if (event.key === 'Escape' || (event.key === 'Backspace' && !event.target.matches('input')))
					padAction('b');
			});
		}

		if (params.has('saver')) // Embedded previews: start straight in the screensaver
			setTimeout(() => startSaver(true), 400);

		if (params.has('tour')) { // Embedded previews: a remote driving the home screen by itself
			const steps = [ // Every run starts on the home screen with nothing highlighted, so the first press lands on Stream
				'right', 'a', 'down', 'right', 'right', 'right', 'down', 'left', 'left', 'b', // Stream: browse the streaming tiles
				'right', 'right', 'a', 'down', 'right', 'right', 'right', 'down', 'right', 'b', // Games: browse the Steam library
				'right', 'right', 'right', 'a', 'down', 'b', // Yaps
			];
			let n = 0;
			setInterval(() => {
				saver.graceUntil = Date.now() + 2000; // The tour itself never wakes or starts the saver
				idleSince        = Date.now();
				padAction(steps[n++ % steps.length]);
			}, 1300);
		}
	});
})();
