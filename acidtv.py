#!/usr/bin/env python3
# acidtv - Developed by acidvegas in Python (https://github.com/acidvegas/acidtv)
# acidtv.py

import asyncio
import hashlib
import hmac
import glob
import importlib.util
import ipaddress
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zlib

from pathlib import Path


BASE = Path(__file__).resolve().parent
WEB  = BASE / 'web' # Everything the browser loads
HOME = Path.home()


def load_env(path: Path) -> dict:
	'''
	Read KEY=value lines from a .env file, skipping blank lines and comments

	:param path: .env file
	'''

	env = {}

	if path.is_file():
		for line in path.read_text().splitlines():
			key, sep, value = line.partition('=')
			if sep and not key.strip().startswith('#'):
				env[key.strip()] = value.strip().strip('"\'')

	return env


ENV           = load_env(BASE / '.env')
CONFIG_FILE   = BASE / 'config.json'   # Your own extra tiles, edited by hand
SETTINGS_FILE = BASE / 'settings.json' # Everything the Settings screen changes
INSTALL_DIR   = Path('/usr/local/lib/acidtv') # Root-owned files install.sh leaves for the server to read
PLATFORM_FILE = INSTALL_DIR / 'platform.json'    # What the installer found about the box
DRIVERS_FILE  = INSTALL_DIR / 'xbox-drivers.json' # Which Xbox drivers ACID TV installed
SYSTEM_ROOT   = Path('/')                        # Where /sys, /var/lib/dkms and the efivars are read from
DRIVER_NAMES  = (('xone', 'xone', 'xone_gip'), ('xpadneo', 'hid-xpadneo', 'hid_xpadneo')) # Each driver's key in the state file, its DKMS module as system/xbox-drivers.sh names it, and its name once loaded
DRIVER_KEYS   = ('/var/lib/shim-signed/mok/MOK.der', '/var/lib/dkms/mok.pub') # The Secure Boot keys system/xbox-drivers.sh knows, any other cert reads as no key
DRIVER_BAD    = ['']                           # The problem last logged for the driver state file, so it is logged once
PLATFORM_BAD  = ['']                           # The problem last logged for the platform record, so it is logged once
READ_LIMIT    = 65536                       # Most bytes read of a file install.sh left
PORT          = int(ENV.get('PORT') or 8080)
PHONE_PORT    = int(ENV.get('PHONE_PORT') or PORT + 1)
PHONE_LISTEN  = ENV.get('PHONE_LISTEN') or '0.0.0.0' # One address, like a VPN's, keeps the phone remote off the rest of the network
PHONE_URL     = ENV.get('PHONE_URL', '')              # Link the TV shows, for a name phones know this PC by
MOVIEDB_URL   = ENV.get('MOVIEDB_URL') or 'https://movies.supernets.org/?remote=1'
HOSTS         = {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}
ORIGINS       = {f'http://{host}' for host in HOSTS}
RUNTIME       = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
FOCUS_FILE    = RUNTIME / 'acidtv-focus' # Class and PID of the focused window, written by the acidtv GNOME extension
HELPER        = RUNTIME / 'acidtv.sock'  # The acidtv GNOME extension types keys sent here
REMOTE_SOCKET = RUNTIME / 'acidtv-remote.sock' # remote.py sends learned buttons, tiles to open, media keys, sleep and screen off here
LEARN_FILE    = RUNTIME / 'acidtv-learn' # While it holds a time still to come, remote.py reports every button instead of acting on it
MUSIC_SOCKET  = RUNTIME / 'acidtv-music.sock' # IPC of the mpv that plays music in the background
STEAM_DIRS    = [HOME / '.local/share/Steam', HOME / '.steam/steam', HOME / '.var/app/com.valvesoftware.Steam/.local/share/Steam', HOME / 'snap/steam/common/.local/share/Steam']
FLATPAK_APPS  = [HOME / '.local/share/flatpak/app', Path('/var/lib/flatpak/app')]
FLATPAK_ICONS = Path('/var/lib/flatpak/exports/share/icons/hicolor') # App icons of system wide Flatpaks, by size
STEAM_ART     = BASE / 'cache/steam' # Header art Steam had not cached, downloaded once, kept out of git
STEAM_CDN     = 'https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg'
STEAM_MISSING = set() # Apps Steam's image server had no header for this run
CUSTOM_LOGOS  = BASE / 'logos' # Logos for your own config.json tiles, kept out of git
ANSI_DIR      = BASE / 'cache/ansi' # PNG renders of ANSI art from 16colo.rs for the ANSI theme, one folder per pack, kept out of git
ANSI_SITE     = 'https://16colo.rs'
ANSI_KEEP     = 300 # Pieces kept, the oldest packs go first
ANSI          = {'fetching': False}
RETROARCHES   = [ # How RetroArch may be installed: label, command, cores folders
	('RetroArch (Flatpak)', ['flatpak', 'run', 'org.libretro.RetroArch'], [HOME / '.var/app/org.libretro.RetroArch/config/retroarch/cores']),
	('RetroArch',           ['retroarch'],                                 [HOME / '.config/retroarch/cores', Path('/usr/lib/x86_64-linux-gnu/libretro'), Path('/usr/lib/aarch64-linux-gnu/libretro'), Path('/usr/lib/libretro')]),
]
TOOLS         = re.compile(r'(Proton|Steam Linux Runtime|Steamworks Common Redistributables)\b') # Steam installs these like games
LAUNCHED      = re.compile(r'/app\.slice/run-[^/]+\.service$', re.M) # Transient units games and players are started in
VIDEO_EXT     = {'.avi', '.flv', '.m4v', '.mkv', '.mov', '.mp4', '.mpeg', '.mpg', '.ts', '.webm', '.wmv'}
MUSIC_EXT     = {'.aac', '.flac', '.m4a', '.mp3', '.ogg', '.opus', '.wav', '.wma'}
MUSIC_COVERS  = ('cover.jpg', 'folder.jpg', 'front.jpg', 'cover.png', 'folder.png') # Album art saved next to the tracks
CONSOLES      = { # ROM folder name: (tile name, brand color, game file types, RetroArch core)
	'nes' : ('NES',            '#e60012', {'.nes', '.zip', '.7z'},                 'nestopia'),
	'snes': ('Super Nintendo', '#e60012', {'.sfc', '.smc', '.zip', '.7z'},         'snes9x'),
	'n64' : ('Nintendo 64',    '#069330', {'.n64', '.v64', '.z64', '.zip', '.7z'}, 'mupen64plus_next'),
	'gbc' : ('Game Boy Color', '#b80a41', {'.gb', '.gbc', '.zip', '.7z'},          'gambatte'),
	'gba' : ('GBA',            '#4e4ba8', {'.gba', '.zip', '.7z'},                 'mgba'),
	'psx' : ('PlayStation',    '#ffc001', {'.chd', '.cue', '.m3u', '.pbp'},        'pcsx_rearmed'),
	'psp' : ('PSP',            '#e8e8e8', {'.chd', '.cso', '.iso', '.pbp'},        'ppsspp'),
}
SERVICES      = [ # Streaming catalog for the Stream screen: id, name, url, brand color
	('watch-netflix',     'Netflix',          'https://www.netflix.com/browse',       '#e50914'),
	('watch-youtube',     'YouTube',          'https://www.youtube.com/',             '#ff0033'),
	('watch-prime',       'Prime Video',      'https://www.primevideo.com/',          '#00a8e1'),
	('watch-disney',      'Disney+',          'https://www.disneyplus.com/',          '#113ccf'),
	('watch-hbomax',      'HBO Max',          'https://play.hbomax.com/',             '#7b4dff'),
	('watch-hulu',        'Hulu',             'https://www.hulu.com/',                '#1ce783'),
	('watch-appletv',     'Apple TV+',        'https://tv.apple.com/',                '#e8e8ed'),
	('watch-paramount',   'Paramount+',       'https://www.paramountplus.com/',       '#2f7bff'),
	('watch-peacock',     'Peacock',          'https://www.peacocktv.com/',           '#f5c518'),
	('watch-crunchyroll', 'Crunchyroll',      'https://www.crunchyroll.com/',         '#f47521'),
	('watch-tubi',        'Tubi',             'https://tubitv.com/',                  '#a05cff'),
	('watch-pluto',       'Pluto TV',         'https://pluto.tv/',                    '#fff200'),
	('watch-roku',        'The Roku Channel', 'https://therokuchannel.roku.com/',     '#6f1ab1'),
	('watch-plex',        'Plex',             'https://app.plex.tv/',                 '#e5a00d'),
	('watch-twitch',      'Twitch',           'https://www.twitch.tv/',               '#9146ff'),
	('watch-sling',       'Sling TV',         'https://watch.sling.com/',             '#1c9ce6'),
	('watch-fubo',        'Fubo',             'https://www.fubo.tv/',                 '#fa4616'),
	('watch-spotify',     'Spotify',          'https://open.spotify.com/',            '#1db954'),
]
DEFAULTS      = { # Settings before anything is changed on the Settings screen
	'location' : None,
	'units'    : 'f',
	'clock'    : '12',
	'services' : ['watch-netflix', 'watch-youtube', 'watch-prime', 'watch-disney', 'watch-hbomax', 'watch-hulu', 'watch-tubi', 'watch-pluto', 'watch-spotify'],
	'moviedb'  : True,
	'steam'    : True,
	'media'    : {root: ENV.get(f'MEDIA_{root.upper()}', '') for root in ('movies', 'shows', 'unsorted')}, # .env values from older versions still count
	'roms'     : ENV.get('ROMS') or '~/Games/ROMs',
	'covers'   : ENV.get('ROM_COVERS') or '~/Games/covers',
	'music'    : ENV.get('MUSIC') or '',
	'remotes'  : [],
	'theme'    : 'acid',
	'phone'    : {'enabled': False, 'tokens': []},
	'setup'    : False,
}
THEMES        = ('acid', 'appletv', 'googletv', 'xbox', 'steam', 'ps2', 'synthwave', 'roku', 'crt', 'ansi', 'pinkdark', 'acidcyan', 'oled') # Looks the Settings screen offers, each but acid is web/themes/NAME.css
ACTIONS       = ('up', 'down', 'left', 'right', 'ok', 'click', 'back', 'quit', 'home', 'menu', 'play_pause', 'stop', 'seek_forward', 'seek_back', 'next', 'previous', 'volume_up', 'volume_down', 'mute', 'sleep', 'screen_off', 'voice', 'mouse_mode') # What remote.py can do with a button, plus tile:ID
KEY_NAMES     = { # evdev code -> what the Settings screen calls the button
	1: 'Esc', 14: 'Backspace', 15: 'Tab', 28: 'Enter', 57: 'Space', 102: 'Home key', 103: 'Up', 104: 'Page up', 105: 'Left', 106: 'Right', 107: 'End', 108: 'Down', 109: 'Page down', 111: 'Delete',
	113: 'Mute', 114: 'Vol -', 115: 'Vol +', 116: 'Power', 127: 'Menu', 128: 'Stop', 139: 'Menu', 142: 'Sleep', 158: 'Back', 159: 'Forward', 163: 'Next', 164: 'Play/pause', 165: 'Previous',
	161: 'Eject', 166: 'Stop', 167: 'Record', 168: 'Rewind', 172: 'Home', 174: 'Exit', 207: 'Play', 208: 'Fast forward', 217: 'Search', 226: 'Media', 0x110: 'Left click', 0x111: 'Right click',
	0x112: 'Middle click', 0x113: 'Side button', 0x114: 'Extra button', 0x166: 'Info', 0x16a: 'Program guide', 0x16b: 'Channel', 0x16d: 'Guide', 0x170: 'Language', 0x172: 'Subtitles', 0x179: 'TV',
	0x18e: 'Red', 0x18f: 'Green', 0x190: 'Yellow', 0x191: 'Blue', 0x192: 'Channel +', 0x193: 'Channel -', 0x195: 'Last channel', 0x246: 'Voice', 0x247: 'Assistant',
	**{code: digit for digit, code in zip('1234567890', range(2, 12))}, **{code: f'F{n}' for n, code in zip(range(1, 11), range(59, 69))},
	**{code: c for c, code in zip('QWERTYUIOP', range(16, 26))}, **{code: c for c, code in zip('ASDFGHJKL', range(30, 39))}, **{code: c for c, code in zip('ZXCVBNM', range(44, 51))},
}
LEARN         = {'presses': [], 'base': 0} # Buttons remote.py reported while the Settings screen was waiting for one, base counts the dropped ones
MOUSE_CODES   = {0: 0x110, 1: 0x112, 2: 0x111, 3: 0x113, 4: 0x114} # Browser mouse button -> evdev BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_SIDE, BTN_EXTRA, for remote setups from before remote.py
KEY_CODES     = { # Browser KeyboardEvent.code -> evdev key code, for remote setups from before remote.py
	'Escape': 1, 'Backspace': 14, 'Enter': 28, 'NumpadEnter': 96, 'Space': 57, 'Tab': 15, 'ContextMenu': 127, 'BrowserBack': 158, 'BrowserForward': 159, 'BrowserHome': 172,
	'PageUp': 104, 'PageDown': 109, 'Home': 102, 'End': 107, 'Delete': 111, 'Insert': 110, 'ArrowUp': 103, 'ArrowDown': 108, 'ArrowLeft': 105, 'ArrowRight': 106,
	'MediaPlayPause': 164, 'MediaStop': 166, 'MediaTrackNext': 163, 'MediaTrackPrevious': 165, 'AudioVolumeMute': 113, 'AudioVolumeDown': 114, 'AudioVolumeUp': 115,
	**{f'Key{c}': n for c, n in zip('QWERTYUIOP', range(16, 26))}, **{f'Key{c}': n for c, n in zip('ASDFGHJKL', range(30, 39))}, **{f'Key{c}': n for c, n in zip('ZXCVBNM', range(44, 51))},
	**{f'Digit{d}': n for d, n in zip('1234567890', range(2, 12))}, **{f'F{i}': 58 + i for i in range(1, 11)}, 'F11': 87, 'F12': 88,
	**dict(zip((f'Numpad{d}' for d in '7894561230'), (71, 72, 73, 75, 76, 77, 79, 80, 81, 82))), 'NumpadAdd': 78, 'NumpadSubtract': 74, 'NumpadMultiply': 55, 'NumpadDivide': 98, 'NumpadDecimal': 83,
}
PHONE_KEYS    = { # Phone remote button -> keys the GNOME extension presses
	'up': ['Up'], 'down': ['Down'], 'left': ['Left'], 'right': ['Right'], 'ok': ['Return'],
}
USER_AGENT    = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36'
TRACK         = re.compile(r'\(track \d+\)', re.I) # Per-track cue files next to a disc's main cue
DISC          = re.compile(r'(cd|disc) ?\d+', re.I)
EPISODE       = re.compile(r'[Ss](\d{1,2})[ ._-]*[Ee][Pp]?(\d{1,3})') # S05E17, S05EP17, s05.e17
TIMEZONE      = re.compile(r'[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}')
WEATHER_URL   = 'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,weather_code,is_day&temperature_unit={unit}&timezone=auto&forecast_days=1'
GEOCODE_URL   = 'https://geocoding-api.open-meteo.com/v1/search?name={query}&count=6&language=en&format=json'
WEATHER_TTL   = 600 # Seconds to reuse a forecast before asking again
CACHED        = ('fonts/', 'logos/', 'data/', 'img/', 'vendor/') # Folders in web/ the browser may keep for a week
SECURITY      = 'X-Frame-Options: DENY\r\nContent-Security-Policy: frame-ancestors \'none\'\r\nCross-Origin-Resource-Policy: same-origin\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n'
LAN           = ipaddress.ip_network('192.168.0.0/16'), ipaddress.ip_network('10.0.0.0/8'), ipaddress.ip_network('172.16.0.0/12') # Home network ranges, not VPN or CGNAT
PHONE         = {'server': None, 'code': '', 'expires': 0, 'tries': []} # Phone remote listener and its pairing code
CACHE         = {} # name -> (time, value) for things that are slow to rebuild


def ansi_fetch():
	'''Download one pack of ANSI art renders from 16colo.rs: Blocktronics ACiD Trip first, then a random Blocktronics pack or a random pack from any year'''

	try:
		pack  = 'blocktronics_acid_trip' if not list((ANSI_DIR / 'blocktronics_acid_trip').glob('we-ACiDTrip.*')) else ansi_random_pack() # The pack with the long scroller first, it plays before anything else
		files = ansi_files(pack)
		for name in files[:120]:
			if ansi_save(pack, name):
				time.sleep(0.3)
		logging.info(f'ansi: {len(files)} pieces from {pack}')
		ansi_prune()
	except (OSError, ValueError, IndexError) as e:
		logging.warning(f'ansi: could not fetch art: {e}')
	finally:
		ANSI['fetching'] = False


def ansi_files(pack: str) -> list:
	'''
	List the ANSI files in a 16colo.rs pack

	:param pack: pack name
	'''

	return sorted(set(re.findall(rf'href="/pack/{re.escape(pack)}/([^"/]+\.ans)"', ansi_get(f'/pack/{pack}/').decode(errors='replace'), re.I)))


def ansi_get(path: str) -> bytes:
	'''
	GET a page or render from 16colo.rs

	:param path: path on the site
	'''

	with urllib.request.urlopen(urllib.request.Request(ANSI_SITE + path, headers={'User-Agent': USER_AGENT}), timeout=15) as response:
		return response.read()


def ansi_piece(path: Path) -> dict:
	'''
	Describe a cached render for the page

	:param path: render in the cache
	'''

	return {'url': f'/ansi/{urllib.parse.quote(path.parent.name)}/{urllib.parse.quote(path.name)}', 'pack': path.parent.name, 'file': path.stem}


def ansi_pieces() -> list:
	'''List the cached ANSI art, and fetch a new pack when there is none or the newest is a day old'''

	pieces = sorted(ANSI_DIR.glob('*/*.png'), key=lambda path: path.stat().st_mtime) if ANSI_DIR.is_dir() else []

	if not ANSI['fetching'] and (not pieces or time.time() - pieces[-1].stat().st_mtime > 86400 or not list(ANSI_DIR.glob('blocktronics_acid_trip/we-ACiDTrip.*'))): # Also until the long ACiD Trip scroller is here
		ANSI['fetching'] = True
		threading.Thread(target=ansi_fetch, daemon=True).start()

	return [ansi_piece(path) for path in pieces]


def ansi_prune():
	'''Keep the cache at ANSI_KEEP renders, the oldest go first'''

	pieces = sorted(ANSI_DIR.glob('*/*.png'), key=lambda path: path.stat().st_mtime)

	for old in pieces[:max(0, len(pieces) - ANSI_KEEP)]:
		old.unlink()

	for empty in ANSI_DIR.iterdir():
		if empty.is_dir() and not any(empty.iterdir()):
			empty.rmdir()


def ansi_random() -> list:
	'''Fetch one random piece from anywhere on 16colo.rs for the screensaver, as its pieces (several for a very long one), or [] when that fails'''

	try:
		for _ in range(3): # Some packs hold no ANSI files, try a few
			pack  = ansi_random_pack()
			files = ansi_files(pack)
			if files:
				break
		else:
			return []
		name   = secrets.choice(files)
		target = ANSI_DIR / pack / f'{urllib.parse.unquote(name)}.png'
		ansi_save(pack, name)
		ansi_prune()
		return [ansi_piece(path) for path in sorted([target] if target.exists() else (ANSI_DIR / pack).glob(f'{glob.escape(target.stem)}.part*.png'))]
	except (OSError, ValueError, IndexError) as e:
		logging.warning(f'ansi: could not fetch a random piece: {e}')
		return []


def ansi_random_pack() -> str:
	'''Pick a random Blocktronics pack, or a random pack from a random year'''

	def packs(path: str) -> list:
		return sorted(set(re.findall(r'href="/pack/([\w.-]+)/?"', ansi_get(path).decode(errors='replace'))))

	if secrets.randbelow(2):
		return secrets.choice(packs('/group/blocktronics'))

	year  = 1990 + secrets.randbelow(time.localtime().tm_year - 1990)
	pages = [int(page) for page in re.findall(rf'href="/year/{year}/(\d+)"', ansi_get(f'/year/{year}/').decode(errors='replace'))]

	return secrets.choice(packs(f'/year/{year}/{secrets.choice(pages) if pages else ""}'))


def ansi_save(pack: str, name: str) -> bool:
	'''
	Download one render into the cache, very tall ones as slices browsers can draw, return whether anything was downloaded

	:param pack: pack name
	:param name: file in the pack, as linked
	'''

	folder = ANSI_DIR / pack
	target = folder / f'{urllib.parse.unquote(name)}.png'

	if target.exists() or list(folder.glob(f'{glob.escape(target.stem)}.part*.png')):
		return False

	data = ansi_get(f'/pack/{pack}/x1/{name}.png')

	if data[:8] != b'\x89PNG\r\n\x1a\n':
		return False

	folder.mkdir(parents=True, exist_ok=True)

	if int.from_bytes(data[20:24], 'big') <= 8000:
		target.write_bytes(data)
	else: # Browsers can not draw renders this tall, keep it as slices that play in order
		for number, part in enumerate(png_slices(data, 8000), 1):
			(folder / f'{target.stem}.part{number:02}.png').write_bytes(part)

	return True


def browse(where: str) -> dict:
	'''
	List the folders inside a folder for the folder picker on the Settings screen

	:param where: folder to open, ~ for home
	'''

	target = Path(where).expanduser().resolve()

	if not target.is_dir():
		target = HOME

	try:
		folders = sorted((child.name for child in target.iterdir() if child.is_dir() and not child.name.startswith('.')), key=str.lower)
	except OSError:
		folders = []

	drives = [str(path) for base in (Path('/media') / HOME.name, Path('/mnt'), Path('/run/media') / HOME.name) if base.is_dir() for path in sorted(base.iterdir()) if path.is_dir()] # USB and other drives

	return {'path': str(target), 'parent': str(target.parent) if target != target.parent else '', 'folders': folders[:500], 'places': [str(HOME), *drives]}


def build_items() -> tuple:
	'''Build every tile, keyed by id, and the problems found in config.json'''

	config, errors = read_config()
	settings       = read_settings()
	items          = {}

	def add(key: str, **item):
		items[key] = item

	if any(settings['media'].values()):
		add('local', name='Local', section='watch', view='local')
	if settings['music']:
		add('music', name='Music', section='watch', view='music')
	if settings['moviedb']:
		add('moviedb', name='MovieDB', section='watch', url=MOVIEDB_URL, color='#f5c518', logo='moviedb.svg')

	for key, name, url, color in SERVICES:
		if key in settings['services']:
			add(key, name=name, section='watch', url=url, color=color, logo=logo(key))

	steam = steam_command()
	if steam and settings['steam']:
		add('steam', name='Steam', section='games', argv=[*steam, 'steam://open/bigpicture'], color='#1b2838', logo=logo('steam'))
	if flatpak_installed('com.valvesoftware.SteamLink'): # Right after Steam, before the games
		add('steamlink', name='Steam Link', section='games', argv=['flatpak', 'run', 'com.valvesoftware.SteamLink'], color='#66c0f4', art_path=next(FLATPAK_ICONS.glob('*/apps/com.valvesoftware.SteamLink.png'), Path()))
	if steam and settings['steam']:
		for appid, name in sorted(cached('steam', 10, steam_games).items(), key=lambda game: game[1].lower()):
			add(f'steam-{appid}', name=name, section='games', argv=[*steam, f'steam://rungameid/{appid}'], art_path=steam_art(appid))

	for game in config.get('local_games', []):
		add(game['id'], name=game['name'], section='games', argv=game['argv'], art_path=custom_logo(game['id']) or Path(game.get('art', '')).expanduser())

	if retroarch():
		for console, (name, color, _, _) in CONSOLES.items():
			if cached(f'roms-{console}', 30, lambda: has_roms(console)):
				add(f'console-{console}', name=name, section='consoles', view='roms', color=color, logo=f'console-{console}.svg')

	for section in ('watch', 'social'):
		for site in config.get(section, []):
			add(site['id'], name=site['name'], section=section, url=site['url'], color=site.get('color', '#8ab4ff'), count_url=site.get('count_url', ''), logo=logo(site['id']), art_path=custom_logo(site['id']))

	for game in config.get('acid_games', []):
		add(game['id'], name=game['name'], section='acid', url=game['url'], art=game.get('art', ''))

	first = {'local': 0, 'moviedb': 1} # Always lead the streaming row, the rest go A to Z
	watch = sorted((key for key, item in items.items() if item['section'] == 'watch'), key=lambda key: (first.get(key, 2), items[key]['name'].lower()))

	return {**{key: items[key] for key in watch}, **items}, errors


def cached(name: str, seconds: int, make):
	'''
	Reuse a slow result for a few seconds

	:param name: cache key
	:param seconds: how long the result stays good
	:param make: builds the result when it is missing or old
	'''

	hit = CACHE.get(name)

	if not hit or hit[0] + seconds < time.monotonic():
		hit = CACHE[name] = (time.monotonic(), make())

	return hit[1]


def custom_logo(key: str) -> Path:
	'''
	Find a logo for one of your own tiles in the private logos folder, or None

	:param key: tile id
	'''

	return next(CUSTOM_LOGOS.glob(f'{key}.*'), None) if CUSTOM_LOGOS.is_dir() else None


def device_status() -> dict:
	'''Report the CPU temperature and whether the USB mic (and if it is recording), the remote and a game controller are plugged in'''

	inputs = Path('/proc/bus/input/devices').read_text()
	cards  = Path('/proc/asound/cards').read_text()
	card   = re.search(r'^\s*(\d+) \[.*USB-Audio', cards, re.M)
	live   = any('RUNNING' in status.read_text() for status in Path(f'/proc/asound/card{card.group(1)}').glob('pcm*c/sub*/status')) if card else False # Something is recording
	temps  = []

	for hwmon in Path('/sys/class/hwmon').iterdir():
		try:
			if (hwmon / 'name').read_text().strip() in ('coretemp', 'k10temp', 'zenpower', 'cpu_thermal'): # Intel, AMD, Raspberry Pi style
				temps += [int(path.read_text()) / 1000 for path in hwmon.glob('temp*_input')]
		except OSError:
			pass

	remotes = [remote['id'] for remote in read_settings()['remotes']]
	devices = input_devices()
	mouse   = any(device['id'] in remotes for device in devices) if remotes else any(device['pointer'] for device in devices) # Before setup any USB or Bluetooth pointer counts

	return {'temp': max(temps, default=None), 'mic': bool(card), 'mic_live': live, 'mouse': mouse, 'pad': bool(re.search(r'^H: Handlers=.*\bjs\d+', inputs, re.M))}


def detected() -> dict:
	'''What is installed and found, for the Games and Local videos settings'''

	settings = read_settings()
	emulator = retroarch()
	consoles = {}

	if emulator:
		for console, (name, _, kinds, _) in CONSOLES.items():
			count = sum(1 for _, _, files in os.walk(folder('roms') / console) for file in files if Path(file).suffix.lower() in kinds)
			if count:
				consoles[name] = count

	return {
		'steam'     : bool(steam_command()),
		'steam_games': len(cached('steam', 10, steam_games)) if steam_command() else 0,
		'retroarch' : emulator[0] if emulator else '',
		'cores'     : sum(1 for _, _, _, core in CONSOLES.values() if emulator and any((path / f'{core}_libretro.so').is_file() for path in emulator[2])),
		'consoles'  : consoles,
		'roms'      : str(folder('roms')),
		'covers'    : str(folder('covers')),
		'media'     : settings['media'],
	}


def detector():
	'''Load system/detect.py from beside this file, the one place the platform record is checked'''

	spec   = importlib.util.spec_from_file_location('acidtv_detect', BASE / 'system/detect.py')
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)

	return module


def diagnostics() -> dict:
	'''Health of every part of ACID TV for the Settings screen: (name, "ok", "warn" or "bad", detail) and recent log warnings'''

	settings = read_settings()
	found    = detected()
	checks   = []

	def check(name: str, state: str, detail: str):
		checks.append({'name': name, 'state': state, 'detail': detail})

	def runs(*command) -> str:
		try:
			return subprocess.run(command, capture_output=True, text=True, timeout=5).stdout.strip()
		except (OSError, subprocess.TimeoutExpired):
			return ''

	try:
		with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
			sock.settimeout(2)
			sock.connect(str(HELPER))
		check('GNOME extension', 'ok', 'Running')
	except OSError:
		check('GNOME extension', 'bad', 'Not running: phone keys, the BACK prompt and cursor hiding are off. Log out and back in')

	helper_state = runs('systemctl', 'is-active', 'acidtv-remote')
	check('Remote helper', 'ok' if helper_state == 'active' else 'bad', 'Running' if helper_state == 'active' else f'Service is {helper_state or "missing"}, run install.sh again')
	kiosk, net = kiosk_pids(), online()
	check('Home screen browser', 'ok' if kiosk else 'warn', 'Running' if kiosk else 'Not running')
	check('Internet', 'ok' if net else 'bad', 'Connected' if net else 'Offline')
	check('Phone remote', 'ok' if PHONE['server'] else 'warn', f'Listening on port {PHONE_PORT}' if PHONE['server'] else 'Turned off')
	check('Steam', 'ok' if found['steam'] else 'warn', f'{found["steam_games"]} games' if found['steam'] else 'Not installed')
	check('RetroArch', 'ok' if found['retroarch'] else 'warn', f'{found["retroarch"]}, {found["cores"]} of {len(CONSOLES)} cores, {sum(found["consoles"].values())} console games' if found['retroarch'] else 'Not installed')
	check('Video player', 'ok' if shutil.which('mpv') else 'bad', 'mpv installed' if shutil.which('mpv') else 'mpv is not installed, run install.sh again')

	platform = read_platform()
	if platform:
		virt = '' if platform['virt'] in ('none', 'unknown') else f'{platform["virt"]} VM'
		check('Platform', 'ok', f'{platform["tier"].capitalize()} tier, {platform["arch"]}, {platform["mem_total_kb"] / 1048576:.1f} GB, {platform["distro_name"]}, {virt or "bare metal"}')
	else:
		check('Platform', 'warn', 'Not recorded yet, run install.sh again')

	if drivers := driver_state():
		check('Xbox drivers', drivers[1], drivers[2])

	folders = [(f'{label} folder', settings['media'].get(root)) for root, label in (('movies', 'Movies'), ('shows', 'Shows'), ('unsorted', 'Unsorted'))]
	for name, path in [*folders, ('Music folder', settings['music']), ('ROMs folder', str(folder('roms')))]:
		if not path:
			continue
		where = Path(path).expanduser()
		try:
			free = shutil.disk_usage(where).free / 1e9
			check(name, 'ok' if free > 10 else 'warn', f'{where}, {free:.0f} GB free')
		except OSError:
			check(name, 'bad', f'{where} is not reachable, is the drive plugged in?')

	logs = runs('journalctl', '--user', '-u', 'acidtv', '-p', 'warning', '-b', '-n', '12', '--no-pager', '-o', 'short-iso')

	return {'checks': checks, 'platform': platform, 'logs': [line for line in logs.splitlines() if not line.startswith('-- ')]} # Skip journalctl's "-- No entries --"


def driver_state() -> tuple[str, str, str] | None:
	'''Whether the Xbox drivers ACID TV installed are working: (state, check, detail), None when it installed none. Reads, never writes'''

	try:
		with DRIVERS_FILE.open('rb') as f:
			data = f.read(READ_LIMIT + 1)
		if len(data) > READ_LIMIT:
			raise ValueError('over 64 KB')
		saved = json.loads(data.decode())
		if type(saved) is not dict:
			raise ValueError('not an object')
	except FileNotFoundError:
		return None
	except (OSError, ValueError) as e: # UnicodeDecodeError and JSONDecodeError are ValueErrors
		if DRIVER_BAD[0] != type(e).__name__:
			DRIVER_BAD[0] = type(e).__name__
			logging.warning(f'Xbox driver state file cannot be read: {type(e).__name__}')
		return 'unreadable', 'warn', "Can't read the driver record, run install.sh again"

	DRIVER_BAD[0] = ''
	ours = {}

	for name, dkms, module in DRIVER_NAMES:
		entry   = saved.get(name) if isinstance(saved.get(name), dict) else {}
		version = entry.get('version')
		if entry.get('owned') is True:
			ours[dkms] = (module, version if isinstance(version, str) and re.fullmatch(r'[A-Za-z0-9.+~-]{1,64}', version) else '')

	if not ours:
		return None
	if any((SYSTEM_ROOT / 'sys/module' / module).exists() for module, _ in ours.values()):
		return 'loaded', 'ok', 'Loaded'

	release = os.uname().release
	if not any(version and (SYSTEM_ROOT / 'var/lib/dkms' / name / version / release).exists() for name, (_, version) in ours.items()):
		return 'not_built', 'bad', 'Not built for this kernel, run install.sh again'

	cert = saved.get('cert') if saved.get('cert') in DRIVER_KEYS else ''

	try:
		on = (SYSTEM_ROOT / detector().EFIVAR).read_bytes()[4:5] == b'\x01'
	except OSError:
		on = False

	if on and cert:
		try:
			answer = subprocess.run(['mokutil', '--test-key', cert], capture_output=True, text=True, timeout=5).stdout
		except (OSError, subprocess.TimeoutExpired):
			answer = ''
		if 'is not enrolled' in answer or 'already in the enrollment request' in answer:
			return 'waiting_key', 'warn', 'Built, waiting for the Secure Boot key: restart with a keyboard plugged in and pick Enroll MOK'

	return 'built', 'ok', 'Built, loads when a controller connects'


def fetch_json(url: str) -> dict:
	'''
	GET a JSON document

	:param url: address to fetch
	'''

	request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})

	with urllib.request.urlopen(request, timeout=8) as response:
		return json.load(response)


def flatpak_installed(app: str) -> bool:
	'''
	Check whether a Flatpak app is installed for this user or system wide

	:param app: Flatpak app id
	'''

	return any((folder / app).is_dir() for folder in FLATPAK_APPS)


def folder(key: str) -> Path:
	'''
	The ROMs or box art folder picked in Settings

	:param key: roms or covers
	'''

	return Path(read_settings()[key] or DEFAULTS[key]).expanduser()


def focused() -> tuple:
	'''Return the class and PID of the focused window, or ('', 0)'''

	try:
		name, _, pid = FOCUS_FILE.read_text()[:300].partition('\n')
		return name.lower(), int(pid or 0)
	except (OSError, ValueError):
		return '', 0


def geocode(query: str, country: str = '') -> list:
	'''
	Look up a ZIP or postal code or a place name with Open-Meteo, the same service the forecast comes from

	:param query: what was typed
	:param country: two letter country of the TV's language, postal codes are searched there first since they repeat across countries
	'''

	url     = GEOCODE_URL.format(query=urllib.parse.quote(query))
	results = []

	if re.fullmatch(r'[A-Z]{2}', country) and re.search(r'\d', query):
		results = fetch_json(url + f'&countryCode={country}').get('results') or []

	results = results or fetch_json(url).get('results') or []

	return [{'name': ', '.join(part for part in (place.get('name'), place.get('admin1'), place.get('country_code')) if part), 'lat': place['latitude'], 'lon': place['longitude'], 'timezone': place.get('timezone', '')} for place in results]


def get_weather() -> dict:
	'''Current weather from Open-Meteo for the saved location'''

	settings = read_settings()
	where    = settings['location']
	data     = fetch_json(WEATHER_URL.format(lat=where['lat'], lon=where['lon'], unit='fahrenheit' if settings['units'] == 'f' else 'celsius'))
	now      = data['current']

	return {'temp': round(now['temperature_2m']), 'code': now['weather_code'], 'day': bool(now['is_day'])}


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, phone: bool = False):
	'''
	Answer a single HTTP request, then close the connection

	:param phone: the request came in on the phone remote listener
	'''

	extra = ''

	try:
		head    = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 10)
		lines   = head.decode('latin-1').split('\r\n')
		method, target, _ = lines[0].split(' ', 2)
		headers = {key.strip().lower(): value.strip() for key, _, value in (line.partition(':') for line in lines[1:] if line)}
		length  = int(headers.get('content-length', 0))
		if length > 8192:
			raise ValueError('body too large')
		body    = await asyncio.wait_for(reader.readexactly(length), 10)
		path    = urllib.parse.urlsplit(target).path
		status, ctype, data, *rest = await (route_phone if phone else route)(method, path, headers, body)
		extra   = rest[0] if rest else ''
	except Exception as e:
		logging.warning(f'bad request: {e}')
		status, ctype, data = 400, 'text/plain', b'bad request'

	extra = extra or 'Cache-Control: no-store\r\n'
	writer.write(f'HTTP/1.1 {status} X\r\nContent-Type: {ctype}\r\nContent-Length: {len(data)}\r\n{extra}{SECURITY}Connection: close\r\n\r\n'.encode() + data)

	try:
		await writer.drain()
	finally:
		writer.close()


def has_roms(console: str) -> bool:
	'''
	Check whether a console's ROM folder holds at least one game

	:param console: ROM folder name
	'''

	for _, _, files in os.walk(folder('roms') / console):
		if any(Path(name).suffix.lower() in CONSOLES[console][2] for name in files):
			return True

	return False


def has_video(folder: Path) -> bool:
	'''
	Check whether a folder holds any video file, at any depth

	:param folder: folder to search
	'''

	for _, _, files in os.walk(folder):
		if any(Path(name).suffix.lower() in VIDEO_EXT for name in files):
			return True

	return False


def helper(message: dict) -> str:
	'''
	Ask the acidtv GNOME extension to press keys or type text, return an error or ''

	:param message: {"keys": [...]} to press together or {"text": "..."} to type
	'''

	try:
		with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
			sock.settimeout(2)
			sock.connect(str(HELPER))
			sock.sendall(json.dumps(message).encode() + b'\n')
	except OSError:
		return 'The ACID TV GNOME extension is not running, log out and back in'

	return ''


def input_devices() -> list:
	'''List the connected USB and Bluetooth input devices, one entry per physical device (a remote shows up as several event nodes)'''

	devices = {}

	for block in Path('/proc/bus/input/devices').read_text().split('\n\n'):
		ident = re.search(r'^I: Bus=(\w+) Vendor=(\w+) Product=(\w+)', block, re.M)
		name  = re.search(r'^N: Name="(.*)"', block, re.M)
		if ident and name and ident.group(1) in ('0003', '0005'): # USB, Bluetooth
			key     = f'{ident.group(2)}:{ident.group(3)}'
			pointer = bool(re.search(r'^H: Handlers=.*\bmouse\d+', block, re.M))
			if key not in devices or len(name.group(1)) < len(devices[key]['name']): # The shortest node name is the device's own
				devices[key] = {'id': key, 'name': name.group(1), 'pointer': pointer or devices.get(key, {}).get('pointer', False)}
			devices[key]['pointer'] |= pointer

	return sorted(devices.values(), key=lambda device: device['name'].lower())


def kiosk_pids() -> list:
	'''Find the PIDs of the kiosk Firefox running the acidtv profile'''

	pids = []

	for proc in Path('/proc').iterdir():
		if proc.name.isdigit():
			try:
				args = (proc / 'cmdline').read_bytes().split(b'\0')
			except OSError:
				continue
			if b'--kiosk' in args and any(b'acidtv-profile' in arg for arg in args):
				pids.append(int(proc.name))

	return pids


def kiosk_open(url: str) -> str:
	'''
	Open a link in the kiosk Firefox, in the tab it is showing so BACK returns, and bring it in front, return an error or ''

	:param url: http or https link
	'''

	for pid in kiosk_pids():
		try:
			args    = Path(f'/proc/{pid}/cmdline').read_bytes().decode().split('\0')
			profile = args[args.index('--profile') + 1]
		except (OSError, ValueError, IndexError):
			continue
		if '/snap/' in profile: # The same Firefox the kiosk was started with, it hands the link to the running window
			command = ['/snap/bin/firefox']
		elif '/.var/app/org.mozilla.firefox/' in profile:
			command = ['flatpak', 'run', 'org.mozilla.firefox']
		else:
			command = [shutil.which('firefox') or shutil.which('firefox-esr') or 'firefox']
		try:
			result = subprocess.run([*command, '--profile', profile, url], capture_output=True, timeout=15)
		except (OSError, subprocess.TimeoutExpired):
			return 'Could not reach the TV browser'
		if result.returncode:
			logging.warning(f'kiosk open failed: {result.stderr.decode().strip()[-300:]}')
			return 'Could not reach the TV browser'
		helper({'raise': 'firefox'})
		return ''

	return 'The TV browser is not open'


def lan_address() -> str:
	'''Find this PC's address on the home network for the phone remote link, skipping VPN and CGNAT ranges'''

	try:
		output = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'scope', 'global'], capture_output=True, text=True, timeout=5).stdout
		for address in re.findall(r'inet (\d+\.\d+\.\d+\.\d+)/', output):
			if any(ipaddress.ip_address(address) in network for network in LAN):
				return address
	except (OSError, subprocess.TimeoutExpired):
		pass

	return '127.0.0.1'


async def launch(argv: list) -> str:
	'''
	Start a program in its own transient systemd user unit so it outlives acidtv, return an error or ''

	:param argv: command and arguments to run
	'''

	program = shutil.which(argv[0])

	if not program:
		return f'{argv[0]} is not installed'

	proc   = await asyncio.create_subprocess_exec('systemd-run', '--user', '--collect', '--quiet', '--', program, *argv[1:], stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
	_, err = await proc.communicate()

	if proc.returncode:
		logging.error(f'launch failed {argv}: {err.decode().strip()}')
		return f'Could not start {Path(program).name}'

	logging.info(f'launched {argv}')

	return ''


def launched_by_acidtv(pid: int) -> bool:
	'''
	Check whether a process or one of its parents was started by acidtv (flatpak apps leave the unit's cgroup, but keep their parent)

	:param pid: process to check
	'''

	while pid > 1:
		try:
			if LAUNCHED.search(Path(f'/proc/{pid}/cgroup').read_text()):
				return True
			pid = int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[1])
		except (OSError, ValueError, IndexError):
			return False

	return False


def local_list(root: str, rel: str) -> dict:
	'''
	List the folders that hold videos and the video files in a folder on the media drive

	:param root: movies, shows or unsorted
	:param rel: folder path relative to that root
	'''

	folder = local_path(root, rel)

	if not folder or not folder.is_dir():
		return None

	entries = []

	for child in sorted(folder.iterdir(), key=sort_key):
		if child.name.startswith('.'):
			continue
		path = str(child.relative_to(local_path(root, '')))
		if child.is_dir() and has_video(child):
			poster = child / 'poster.jpg'
			entries.append({'type': 'dir', 'name': child.name, 'path': path, 'poster': f'/cover/{root}/{urllib.parse.quote(path + "/poster.jpg")}' if poster.is_file() else ''})
		elif child.is_file() and child.suffix.lower() in VIDEO_EXT:
			poster = child.with_name(child.stem + '-poster.jpg')
			entries.append({'type': 'video', 'name': nice_name(child), 'path': path, 'poster': f'/cover/{root}/{urllib.parse.quote(str(Path(path).with_name(poster.name)))}' if poster.is_file() else ''})

	return {'path': rel, 'entries': entries}


def local_path(root: str, rel: str) -> Path:
	'''
	Resolve a path under one of the media roots, refusing anything that escapes it

	:param root: movies, shows or unsorted
	:param rel: path relative to that root
	'''

	media = read_settings()['media']

	if not media.get(root):
		return None

	base   = Path(media[root]).expanduser().resolve()
	target = (base / rel).resolve()

	return target if target.is_relative_to(base) else None


def logo(key: str) -> str:
	'''
	Find a tile's logo in web/logos, or '' to draw its name instead

	:param key: tile id
	'''

	return next((path.name for path in (WEB / 'logos').glob(f'{key}.*')), '')


async def main():
	'''Serve the home screen on localhost only, and the phone remote on the network when it is turned on'''

	server = await asyncio.start_server(handle, '127.0.0.1', PORT)
	logging.info(f'listening on http://127.0.0.1:{PORT}')
	await sync_phone()
	migrate_remotes()
	REMOTE_SOCKET.unlink(missing_ok=True)
	await asyncio.start_unix_server(remote_message, str(REMOTE_SOCKET))
	REMOTE_SOCKET.chmod(0o600) # Only the TV user, which remote.py runs as

	async with server:
		await server.serve_forever()


def media_key(action: str) -> str:
	'''
	Play/pause or skip back and forward 10 seconds in whatever is playing: the video player, the background music, or a video in the browser

	:param action: playpause, rewind, forward, next, previous or stop
	'''

	if focused()[0] == 'mpv':
		return helper({'keys': [{'playpause': 'space', 'rewind': 'Left', 'forward': 'Right', 'next': 'greater', 'previous': 'less', 'stop': 'q'}[action]]})

	if music_ipc('get_property', 'path'):
		music_ipc(*{'playpause': ['cycle', 'pause'], 'rewind': ['seek', '-10'], 'forward': ['seek', '10'], 'next': ['playlist-next'], 'previous': ['playlist-prev'], 'stop': ['stop']}[action])
		return ''

	return helper({'keys': [{'playpause': 'AudioPlay', 'rewind': 'Left', 'forward': 'Right', 'next': 'AudioNext', 'previous': 'AudioPrev', 'stop': 'AudioStop'}[action]]}) # Firefox takes the media keys through GNOME, sites seek on the arrows


def migrate_remotes():
	'''Turn a remote setup from before remote.py (device, buttons, menu) into the remotes list, once'''

	try:
		saved = json.loads(SETTINGS_FILE.read_text())
	except (OSError, ValueError):
		return

	device, buttons = saved.get('device'), saved.get('buttons')

	if 'remotes' in saved or not isinstance(device, dict) or not isinstance(buttons, dict):
		return

	bound = {}

	for action, button in [*buttons.items(), ('menu', saved.get('menu'))]:
		if not isinstance(button, dict):
			continue
		code = MOUSE_CODES.get(button.get('code')) if button.get('kind') == 'mouse' else KEY_CODES.get(button.get('code'))
		if code:
			bound[f'key:{code}'] = {'label': remote_label(f'key:{code}'), 'press': 'click' if action == 'ok' and code == 0x110 else action} # An air mouse OK that is the left click stays a click

	error = save_settings({'remotes': [{'id': device.get('id'), 'name': device.get('name', ''), 'buttons': bound}]})
	logging.info(f'remote setup moved to the remotes list{": " + error if error else ""}')


def music_cover(folder: Path) -> str:
	'''
	URL of the album art saved in a music folder, or ''

	:param folder: folder under the music root
	'''

	base = music_path('')

	for name in MUSIC_COVERS:
		if (folder / name).is_file():
			return f'/musiccover/{urllib.parse.quote(str((folder / name).relative_to(base)))}'

	return ''


def music_ipc(*command) -> object:
	'''
	Send a command to the background music player, return its data, or None when nothing is playing

	:param command: mpv IPC command and arguments
	'''

	try:
		with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
			sock.settimeout(2)
			sock.connect(str(MUSIC_SOCKET))
			sock.sendall(json.dumps({'command': list(command), 'request_id': 1}).encode() + b'\n')
			with sock.makefile('rb') as reply:
				for line in reply: # Skip the events mpv sends on the same socket
					answer = json.loads(line)
					if answer.get('request_id') == 1:
						return answer.get('data') if answer.get('error') == 'success' else None
	except (OSError, ValueError):
		pass

	return None


def music_list(rel: str) -> dict:
	'''
	List the folders that hold music and the tracks in a folder of the music library

	:param rel: folder path relative to the music root
	'''

	folder = music_path(rel)

	if not folder or not folder.is_dir():
		return None

	base    = music_path('')
	entries = []

	for child in sorted(folder.iterdir(), key=sort_key):
		if child.name.startswith('.'):
			continue
		path = str(child.relative_to(base))
		if child.is_dir() and any(Path(name).suffix.lower() in MUSIC_EXT for _, _, files in os.walk(child) for name in files):
			entries.append({'type': 'dir', 'name': child.name, 'path': path, 'poster': music_cover(child)})
		elif child.is_file() and child.suffix.lower() in MUSIC_EXT:
			entries.append({'type': 'track', 'name': nice_name(child), 'path': path, 'poster': ''})

	return {'path': rel, 'entries': entries, 'cover': music_cover(folder)}


def music_path(rel: str) -> Path:
	'''
	Resolve a path under the music folder, refusing anything that escapes it

	:param rel: path relative to the music folder
	'''

	music = read_settings()['music']

	if not music:
		return None

	base   = Path(music).expanduser().resolve()
	target = (base / rel).resolve()

	return target if target.is_relative_to(base) else None


def music_status() -> dict:
	'''What the background music player is playing, or {"playing": false}'''

	path = music_ipc('get_property', 'path')

	if not path:
		return {'playing': False}

	meta   = music_ipc('get_property', 'metadata') or {}
	meta   = {key.lower(): value for key, value in meta.items()}
	track  = Path(path)
	base   = music_path('')
	folder = track.parent if base and track.parent.is_relative_to(base) else None

	return {
		'playing'  : True,
		'paused'   : bool(music_ipc('get_property', 'pause')),
		'title'    : meta.get('title') or nice_name(track),
		'artist'   : meta.get('artist') or meta.get('album_artist') or (track.parent.parent.name if folder else ''),
		'album'    : meta.get('album') or (track.parent.name if folder else ''),
		'cover'    : music_cover(folder) if folder else '',
		'position' : music_ipc('get_property', 'time-pos') or 0,
		'duration' : music_ipc('get_property', 'duration') or 0,
	}


def nice_name(path: Path) -> str:
	'''
	Turn a video file name into a readable title

	:param path: video file
	'''

	name = path.stem if ' ' in path.stem else path.stem.replace('.', ' ').replace('_', ' ') # Scene names use dots for spaces

	return ' '.join(name.split())


def online() -> bool:
	'''Check for internet access by opening a connection to a couple of public DNS servers'''

	for address in (('1.1.1.1', 443), ('8.8.8.8', 443), ('1.1.1.1', 53)):
		try:
			socket.create_connection(address, timeout=3).close()
			return True
		except OSError:
			pass

	return False


def phone_code() -> str:
	'''The current 6 digit phone pairing code, a new one every 10 minutes'''

	if PHONE['expires'] < time.monotonic():
		PHONE['code']    = f'{secrets.randbelow(10 ** 6):06d}'
		PHONE['expires'] = time.monotonic() + 600

	return PHONE['code']


def phone_paired(headers: dict) -> bool:
	'''
	Check the phone's cookie against the saved tokens

	:param headers: request headers
	'''

	token = re.search(r'(?:^|;\s*)acidtv=([\w-]+)', headers.get('cookie', ''))

	if not token:
		return False

	digest = hashlib.sha256(token.group(1).encode()).hexdigest()

	return any(hmac.compare_digest(digest, saved) for saved in read_settings()['phone']['tokens'])


def png_slices(data: bytes, rows: int) -> list:
	'''
	Cut a PNG into PNGs of at most this many rows, without an imaging library

	:param data: PNG file
	:param rows: rows per slice
	'''

	chunks, offset = {}, 8

	while offset < len(data):
		length = int.from_bytes(data[offset:offset + 4], 'big')
		kind   = data[offset + 4:offset + 8]
		chunks.setdefault(kind, []).append(data[offset + 8:offset + 8 + length])
		offset += 12 + length

	ihdr   = chunks[b'IHDR'][0]
	width, height, depth, colour = int.from_bytes(ihdr[0:4], 'big'), int.from_bytes(ihdr[4:8], 'big'), ihdr[8], ihdr[9]
	pixel  = max(1, {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour] * depth // 8) # Bytes per pixel the row filters look back
	stride = (width * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour] * depth + 7) // 8
	raw    = zlib.decompress(b''.join(chunks[b'IDAT']))
	lines  = []
	prior  = bytearray(stride)

	for y in range(height): # Undo each row's filter so the rows can be split anywhere
		kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
		for x in range(stride):
			left, up, corner = line[x - pixel] if x >= pixel else 0, prior[x], prior[x - pixel] if x >= pixel else 0
			if kind == 1:
				line[x] = (line[x] + left) & 0xff
			elif kind == 2:
				line[x] = (line[x] + up) & 0xff
			elif kind == 3:
				line[x] = (line[x] + (left + up) // 2) & 0xff
			elif kind == 4:
				guess   = left + up - corner
				line[x] = (line[x] + min((abs(guess - left), left), (abs(guess - up), up), (abs(guess - corner), corner))[1]) & 0xff
		lines.append(bytes(line))
		prior = line

	def chunk(kind: bytes, body: bytes) -> bytes:
		return len(body).to_bytes(4, 'big') + kind + body + zlib.crc32(kind + body).to_bytes(4, 'big')

	slices = []

	for top in range(0, height, rows):
		part = lines[top:top + rows]
		head = ihdr[:4] + len(part).to_bytes(4, 'big') + ihdr[8:]
		body = zlib.compress(b''.join(b'\x00' + line for line in part), 9)
		slices.append(data[:8] + chunk(b'IHDR', head) + b''.join(chunk(kind, piece) for kind in (b'PLTE', b'tRNS') for piece in chunks.get(kind, [])) + chunk(b'IDAT', body) + chunk(b'IEND', b''))

	return slices


async def press_back() -> str:
	'''BACK from the phone: browser Back in the kiosk, close a game ACID TV started, close mpv saving the position'''

	name, pid = focused()

	if 'firefox' in name:
		return helper({'keys': ['Alt_L', 'Left']})

	if name == 'mpv':
		return helper({'keys': ['q']}) # mpv.conf saves the position on quit

	if pid > 1 and (name.startswith(('steam_app_', 'steam_proton', 'com.valvesoftware.steamlink')) or launched_by_acidtv(pid)):
		try:
			os.kill(pid, signal.SIGTERM) # Only works on this user's own processes
		except OSError as e:
			return f'Could not close it: {e.strerror}'

	return ''


def read_config() -> tuple:
	'''Load config.json, return (config, problems), an empty config when it is missing'''

	try:
		stamp = CONFIG_FILE.stat().st_mtime
	except OSError:
		return {}, []

	if CACHE.get('config', (None,))[0] == stamp:
		return CACHE['config'][1]

	errors = []

	try:
		config = json.loads(CONFIG_FILE.read_text())
		if not isinstance(config, dict):
			raise ValueError('it should be a JSON object, {...}')
	except ValueError as e:
		config = {}
		errors.append(f'config.json has a mistake: {e}')

	required = {'local_games': ('id', 'name', 'argv'), 'watch': ('id', 'name', 'url'), 'social': ('id', 'name', 'url'), 'acid_games': ('id', 'name', 'url')}

	for section, keys in required.items():
		good = []
		for n, entry in enumerate(config.get(section) or []):
			missing = [key for key in keys if not isinstance(entry, dict) or not entry.get(key)]
			if missing or (section == 'local_games' and not isinstance(entry['argv'], list)):
				errors.append(f'config.json: {section} entry {n + 1} needs {", ".join(missing) or "argv as a list"}')
			else:
				good.append(entry)
		config[section] = good

	CACHE['config'] = (stamp, (config, errors))

	return config, errors


def read_platform() -> dict:
	'''The platform record install.sh saved, checked by system/detect.py, {} when it is missing or fails the check. Unknown keys are dropped'''

	problem = ''

	try:
		with PLATFORM_FILE.open('rb') as f:
			data = f.read(READ_LIMIT + 1)
		if len(data) > READ_LIMIT:
			raise ValueError('over 64 KB')
		saved  = json.loads(data.decode())
		detect = detector()
		if type(saved) is dict:
			saved = {key: value for key, value in saved.items() if key in detect.FIELDS}
		detect.check_record(saved)
		PLATFORM_BAD[0] = ''
		return saved
	except FileNotFoundError:
		PLATFORM_BAD[0] = ''
		return {}
	except (OSError, ValueError) as e: # check_record raises ValueError naming the field, never its content
		problem = re.sub(r"'[^']*'", '...', str(e))[:120] if str(e).startswith('platform record') else type(e).__name__
	except Exception as e: # detect.py itself missing or broken: the page still works
		problem = f'system/detect.py cannot be loaded: {type(e).__name__}'

	if PLATFORM_BAD[0] != problem:
		PLATFORM_BAD[0] = problem
		logging.warning(f'platform record ignored: {problem}')

	return {}


def read_settings() -> dict:
	'''Load settings.json on top of the defaults'''

	try:
		saved = json.loads(SETTINGS_FILE.read_text())
		if not isinstance(saved, dict):
			saved = {}
	except (OSError, ValueError):
		saved = {}

	settings          = {**DEFAULTS, **{key: value for key, value in saved.items() if key in DEFAULTS}}
	settings['phone'] = {**DEFAULTS['phone'], **(settings['phone'] if isinstance(settings['phone'], dict) else {})}
	settings['media'] = {**DEFAULTS['media'], **(settings['media'] if isinstance(settings['media'], dict) else {})}
	settings['theme'] = settings['theme'] if settings['theme'] in THEMES else 'acid' # A theme that was removed

	return settings


def remote_action(action: str) -> bool:
	'''
	Check that a remote button can be given this action

	:param action: one of ACTIONS, tile:ID, or none
	'''

	return action == 'none' or action in ACTIONS or bool(re.fullmatch(r'tile:[\w-]{1,80}', str(action)))


def remote_label(button: str) -> str:
	'''
	Name a remote button for the Settings screen

	:param button: key:CODE or ir:0xSCAN
	'''

	if button.startswith('ir:'):
		return f'IR {button[3:]}'

	return KEY_NAMES.get(int(button[4:]), f'Button {button[4:]}')


async def remote_message(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
	'''
	Handle a message from remote.py: a button pressed while learning, a tile to open, a media key, sleep or screen off

	:param reader: one JSON line
	:param writer: closed when done
	'''

	try:
		message = json.loads(await asyncio.wait_for(reader.readline(), 5))
		if 'learned' in message:
			device = str(message['learned'].get('id', ''))
			button = str(message['learned'].get('button', ''))
			if re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{4}', device) and re.fullmatch(r'key:\d{1,3}|ir:0x[0-9a-f]{1,8}', button):
				name = next((found['name'] for found in input_devices() if found['id'] == device), device)
				LEARN['presses'].append({'id': device, 'name': name, 'button': button, 'label': remote_label(button)})
				if len(LEARN['presses']) > 50:
					LEARN['presses'].pop(0)
					LEARN['base'] += 1
		elif 'tile' in message:
			item = (await asyncio.to_thread(build_items))[0].get(str(message['tile']))
			if item and 'argv' in item:
				await launch(list(item['argv']))
			elif item and item.get('url'):
				await asyncio.to_thread(kiosk_open, item['url'])
		elif message.get('media') in ('playpause', 'rewind', 'forward', 'next', 'previous', 'stop'):
			await asyncio.to_thread(media_key, message['media'])
		elif message.get('sleep') is True:
			await asyncio.to_thread(subprocess.run, ['systemctl', 'suspend'], capture_output=True, timeout=10)
		elif message.get('screen') in ('off', 'on'): # Mutter's power saving: 3 turns the screens off, 0 back on
			await asyncio.to_thread(subprocess.run, ['busctl', '--user', 'set-property', 'org.gnome.Mutter.DisplayConfig', '/org/gnome/Mutter/DisplayConfig', 'org.gnome.Mutter.DisplayConfig', 'PowerSaveMode', 'i', '3' if message['screen'] == 'off' else '0'], capture_output=True, timeout=10)
	except (OSError, ValueError, AttributeError, asyncio.TimeoutError, subprocess.TimeoutExpired) as e:
		logging.warning(f'bad message from remote.py: {e}')
	finally:
		writer.close()


def retroarch() -> tuple:
	'''Find RetroArch, Flatpak first, as (label, command, cores folders), or None'''

	for label, command, cores in RETROARCHES:
		if (command[0] == 'flatpak' and flatpak_installed(command[2])) or (command[0] != 'flatpak' and shutil.which(command[0])):
			return label, command, cores

	return None


def rom_list(console: str) -> list:
	'''
	List the games copied into a console's ROM folder, at any depth

	:param console: ROM folder name (nes, snes, psx...)
	'''

	if console not in CONSOLES:
		return None

	base   = folder('roms') / console
	covers = folder('covers') / console
	games  = []

	for parent, _, files in os.walk(base):
		for name in files:
			path = Path(parent) / name
			if name.startswith('.') or path.suffix.lower() not in CONSOLES[console][2] or TRACK.search(path.stem) or 'bios' in path.relative_to(base).parts[:-1]: # Dot files are copies still in progress
				continue
			title = f'{path.parent.name} - {path.stem}' if DISC.fullmatch(path.stem) else path.stem # "cd 1" inside "final fantasy 7"
			cover = f'/romcover/{console}/{urllib.parse.quote(title)}.png' if (covers / f'{title}.png').is_file() else ''
			games.append({'name': title, 'path': str(path.relative_to(base)), 'cover': cover})

	return sorted(games, key=lambda game: sort_key(Path(game['name'])))


async def route(method: str, path: str, headers: dict, body: bytes) -> tuple:
	'''
	Handle a request on the home screen server and return (status, content type, body, extra headers)

	:param method: HTTP method
	:param path: request path
	:param headers: lowercased request headers
	:param body: request body
	'''

	ok = (200, 'application/json', b'{"ok": true}')

	def fail(status: int, message: str) -> tuple:
		return status, 'text/plain; charset=utf-8', message.encode()

	if headers.get('host') not in HOSTS: # Block DNS rebinding
		return fail(403, 'forbidden')

	if method == 'GET':
		target = (WEB / (path[1:] or 'index.html')).resolve()
		if not path.startswith('/api/') and target.is_relative_to(WEB) and target.is_file() and '/.' not in path: # The home screen's own files
			return await static(target, path, headers)

		if path == '/api/items':
			items, errors = await asyncio.to_thread(build_items)
			settings      = read_settings()
			tiles         = [{'id': key, 'name': item['name'], 'section': item['section'], 'url': item.get('url', ''), 'view': item.get('view', ''), 'color': item.get('color', ''), 'count': bool(item.get('count_url')), 'art': item.get('art') or (f'logos/{item["logo"]}' if item.get('logo') else '') or (f'/art/{key}' if item.get('art_path') and item['art_path'].is_file() else '')} for key, item in items.items()]
			return 200, 'application/json', json.dumps({'items': tiles, 'errors': errors, 'search_url': read_config()[0].get('search_url') or 'https://www.google.com/search?q={q}', 'timezone': (settings['location'] or {}).get('timezone', ''), 'units': settings['units'], 'clock': settings['clock'], 'setup': settings['setup'], 'theme': settings['theme']}).encode()

		if path.startswith('/cover/'): # Movie and show posters saved on the media drive
			root, _, rel = urllib.parse.unquote(path[7:]).partition('/')
			target       = local_path(root, rel)
			try:
				if target and target.name.endswith('poster.jpg') and target.is_file():
					return 200, 'image/jpeg', await asyncio.to_thread(target.read_bytes), 'Cache-Control: max-age=86400\r\n'
			except OSError:
				pass
			return fail(404, 'not found')

		if path.startswith('/musiccover/'): # Album art saved in the music folder
			target = music_path(urllib.parse.unquote(path[12:]))
			if target and target.name in MUSIC_COVERS and target.is_file():
				return 200, mimetypes.guess_type(target.name)[0], await asyncio.to_thread(target.read_bytes), 'Cache-Control: max-age=86400\r\n'
			return fail(404, 'not found')

		if path.startswith('/romcover/'): # Box art for the console games
			console, _, name = urllib.parse.unquote(path[10:]).partition('/')
			if console in CONSOLES and name.endswith('.png') and '/' not in name and not name.startswith('.'):
				target = folder('covers') / console / name
				if target.is_file():
					return 200, 'image/png', await asyncio.to_thread(target.read_bytes), 'Cache-Control: max-age=86400\r\n'
			return fail(404, 'not found')

		if path == '/api/ansi/random': # A fresh random piece from 16colo.rs for the screensaver
			return 200, 'application/json', json.dumps({'pieces': await asyncio.to_thread(ansi_random)}).encode()

		if path == '/api/ansi':
			return 200, 'application/json', json.dumps({'pieces': await asyncio.to_thread(ansi_pieces), 'fetching': ANSI['fetching']}).encode()

		if path.startswith('/ansi/'): # Cached ANSI art renders
			target = (ANSI_DIR / urllib.parse.unquote(path[6:])).resolve()
			if target.is_relative_to(ANSI_DIR.resolve()) and target.suffix == '.png' and target.is_file():
				return 200, 'image/png', await asyncio.to_thread(target.read_bytes), 'Cache-Control: max-age=604800\r\n'
			return fail(404, 'not found')

		if path.startswith('/art/'): # Steam and custom game art from outside web/
			item = (await asyncio.to_thread(build_items))[0].get(path[5:])
			if item and item.get('art_path') and item['art_path'].is_file():
				return 200, mimetypes.guess_type(item['art_path'].name)[0] or 'application/octet-stream', await asyncio.to_thread(item['art_path'].read_bytes), 'Cache-Control: max-age=86400\r\n'
			return fail(404, 'not found')

		if path.startswith('/api/count/'): # People online on a chat site
			item = (await asyncio.to_thread(build_items))[0].get(path[11:])
			if not item or not item.get('count_url'):
				return fail(404, 'not found')
			try:
				count = int((await asyncio.to_thread(fetch_json, item['count_url'])).get('count', 0))
			except Exception as e:
				logging.warning(f'count failed for {path[11:]}: {e}')
				return fail(502, 'count unavailable')
			return 200, 'application/json', json.dumps({'count': count}).encode()

		if path == '/api/settings':
			settings = read_settings()
			catalog  = [{'id': key, 'name': name, 'color': color, 'art': f'logos/{logo(key)}' if logo(key) else '', 'on': key in settings['services']} for key, name, _, color in SERVICES]
			phone    = {'enabled': settings['phone']['enabled'], 'paired': len(settings['phone']['tokens']), 'url': PHONE_URL or f'http://{PHONE_LISTEN if PHONE_LISTEN != "0.0.0.0" else lan_address()}:{PHONE_PORT}/', 'code': phone_code() if settings['phone']['enabled'] else ''}
			public   = {key: value for key, value in settings.items() if key != 'phone'}
			return 200, 'application/json', json.dumps({'settings': public, 'services': catalog, 'phone': phone, 'detected': await asyncio.to_thread(detected)}).encode()

		if path == '/api/devices':
			return 200, 'application/json', json.dumps(await asyncio.to_thread(device_status)).encode()

		if path == '/api/weather':
			if not read_settings()['location']:
				return fail(404, 'weather not set up')
			settings = read_settings()
			try:
				return 200, 'application/json', json.dumps(await asyncio.to_thread(cached, f'weather-{settings["location"]["lat"]}-{settings["location"]["lon"]}-{settings["units"]}', WEATHER_TTL, get_weather)).encode()
			except Exception as e:
				logging.warning(f'weather failed: {e}')
				return fail(502, 'weather unavailable')

		if path == '/api/diagnostics':
			return 200, 'application/json', json.dumps(await asyncio.to_thread(diagnostics)).encode()

		if path == '/api/music/status':
			return 200, 'application/json', json.dumps(await asyncio.to_thread(music_status)).encode()

		if path == '/api/status':
			return 200, 'application/json', json.dumps({'online': await asyncio.to_thread(cached, 'online', 20, online)}).encode()

		if path == '/api/system':
			return 200, 'application/json', json.dumps(await asyncio.to_thread(system_status)).encode()

		return fail(404, 'not found')

	if method != 'POST' or headers.get('origin') not in ORIGINS: # Block other websites posting here
		return fail(403, 'forbidden')

	data = json.loads(body or b'{}')

	if not isinstance(data, dict):
		return fail(400, 'bad request')

	if path == '/api/launch':
		item = (await asyncio.to_thread(build_items))[0].get(data.get('id'))
		if not item or 'argv' not in item:
			return fail(404, 'That tile is gone, reopen the screen')
		error = await launch(list(item['argv']))
		return fail(500, error) if error else ok

	if path == '/api/local':
		try:
			listing = await asyncio.to_thread(local_list, str(data.get('root')), str(data.get('path', '')))
		except OSError as e:
			logging.warning(f'media drive error: {e}')
			return fail(503, 'media drive not connected')
		if listing is None:
			return fail(404, 'not found')
		return 200, 'application/json', json.dumps(listing).encode()

	if path == '/api/roms':
		games = await asyncio.to_thread(rom_list, str(data.get('console')))
		if games is None:
			return fail(404, 'not found')
		return 200, 'application/json', json.dumps({'games': games}).encode()

	if path == '/api/rom': # Start a console game fullscreen in RetroArch
		console = str(data.get('console'))
		if console not in CONSOLES:
			return fail(404, 'not found')
		emulator = retroarch()
		if not emulator:
			return fail(500, 'RetroArch is not installed, run install.sh again')
		base   = (folder('roms') / console).resolve()
		target = (base / str(data.get('path', ''))).resolve()
		core   = next((path / f'{CONSOLES[console][3]}_libretro.so' for path in emulator[2] if (path / f'{CONSOLES[console][3]}_libretro.so').is_file()), None)
		if not target.is_relative_to(base) or not target.is_file() or target.suffix.lower() not in CONSOLES[console][2]:
			return fail(404, 'That game is gone, reopen the list')
		if not core:
			return fail(500, f'The {CONSOLES[console][3]} core is missing, run install.sh again or get it in RetroArch')
		error = await launch([*emulator[1], '--fullscreen', '-L', str(core), str(target)])
		return fail(500, error) if error else ok

	if path == '/api/play':
		root   = str(data.get('root'))
		target = local_path(root, str(data.get('path', '')))
		if not target or not target.is_file() or target.suffix.lower() not in VIDEO_EXT:
			return fail(404, 'That video is gone, reopen the folder')
		files = [target]
		if root == 'shows': # Queue the rest of the season after the chosen episode
			videos = sorted((f for f in target.parent.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT), key=sort_key)
			files  = videos[videos.index(target):]
		await asyncio.to_thread(music_ipc, 'set_property', 'pause', True) # Background music would play over the video
		error = await launch(['mpv', '--', *map(str, files)])
		return fail(500, error) if error else ok

	if path == '/api/music':
		try:
			listing = await asyncio.to_thread(music_list, str(data.get('path', '')))
		except OSError as e:
			logging.warning(f'music folder error: {e}')
			return fail(503, 'music folder not reachable')
		if listing is None:
			return fail(404, 'not found')
		return 200, 'application/json', json.dumps(listing).encode()

	if path == '/api/music/play': # The chosen track and the rest of its folder, in the background
		target = music_path(str(data.get('path', '')))
		if not target or not target.is_file() or target.suffix.lower() not in MUSIC_EXT:
			return fail(404, 'That track is gone, reopen the folder')
		tracks = sorted((f for f in target.parent.iterdir() if f.is_file() and f.suffix.lower() in MUSIC_EXT and not f.name.startswith('.')), key=sort_key)
		await asyncio.to_thread(music_ipc, 'quit') # One player at a time
		error = await launch(['mpv', '--no-video', '--force-window=no', '--no-resume-playback', '--save-position-on-quit=no', f'--input-ipc-server={MUSIC_SOCKET}', '--', *map(str, tracks[tracks.index(target):])])
		return fail(500, error) if error else ok

	if path == '/api/music/control':
		action  = data.get('action')
		command = {'pause': ['cycle', 'pause'], 'next': ['playlist-next', 'force'], 'prev': ['playlist-prev', 'force'], 'stop': ['quit'], 'back': ['seek', '-10'], 'forward': ['seek', '10']}.get(action)
		if not command:
			return fail(400, 'unknown action')
		await asyncio.to_thread(music_ipc, *command)
		return ok

	if path == '/api/search':
		return 200, 'application/json', json.dumps({'results': await asyncio.to_thread(search, str(data.get('q', ''))[:100])}).encode()

	if path == '/api/geocode':
		query = str(data.get('query', '')).strip()[:80]
		if len(query) < 2:
			return fail(400, 'Type a ZIP code or a city')
		try:
			return 200, 'application/json', json.dumps({'places': await asyncio.to_thread(geocode, query, str(data.get('country', '')))}).encode()
		except Exception as e:
			logging.warning(f'geocode failed: {e}')
			return fail(502, 'Could not reach the weather service')

	if path == '/api/settings':
		error = save_settings(data)
		if error:
			return fail(400, error)
		CACHE.pop('steam', None)
		await sync_phone()
		return ok

	if path == '/api/browse': # Folder picker for the media and ROM folders
		return 200, 'application/json', json.dumps(await asyncio.to_thread(browse, str(data.get('path') or '~'))).encode()

	if path == '/api/phone/forget': # Sign out every paired phone
		save_settings({'phone_tokens': []})
		return ok

	if path == '/api/remote/learn': # The Settings screen waiting for remote buttons: keeps remote.py learning a few seconds at a time and collects what it reports
		if data.get('on') is True:
			if data.get('since') is None: # Starting over
				LEARN['presses'], LEARN['base'] = [], 0
			LEARN_FILE.write_text(str(time.time() + 3))
		else:
			LEARN_FILE.unlink(missing_ok=True)
		since = max(LEARN['base'], int(data['since'])) if isinstance(data.get('since'), int) else LEARN['base']
		return 200, 'application/json', json.dumps({'presses': LEARN['presses'][since - LEARN['base']:], 'next': LEARN['base'] + len(LEARN['presses'])}).encode()

	if path == '/api/volume':
		error = await asyncio.to_thread(set_volume, data)
		return fail(500, error) if error else ok

	if path == '/api/output':
		if not re.fullmatch(r'\d+', str(data.get('id'))):
			return fail(400, 'bad output')
		result = await asyncio.to_thread(subprocess.run, ['wpctl', 'set-default', str(data['id'])], capture_output=True)
		return fail(500, 'Could not switch the audio output') if result.returncode else ok

	if path == '/api/power':
		if data.get('action') not in ('poweroff', 'reboot'):
			return fail(400, 'bad action')
		await asyncio.create_subprocess_exec('systemctl', data['action'])
		return ok

	if path == '/api/update':
		result = await asyncio.to_thread(subprocess.run, ['git', '-C', str(BASE), 'pull', '--ff-only'], capture_output=True, text=True, timeout=60)
		if result.returncode:
			return fail(500, f'Update failed: {(result.stderr or result.stdout).strip()[-300:]}')
		if 'Already up to date' in result.stdout:
			return 200, 'application/json', json.dumps({'message': 'ACID TV is already up to date'}).encode()
		await asyncio.create_subprocess_exec('systemd-run', '--user', '--collect', '--quiet', '--on-active=2', shutil.which('systemctl') or '/usr/bin/systemctl', '--user', 'restart', 'acidtv') # Restart after this answer is sent
		return 200, 'application/json', json.dumps({'message': 'Updated, restarting. Run install.sh again if the release notes say so'}).encode()

	if path == '/api/desktop':
		if helper({'minimize': 'kiosk'}): # Without the extension HOME could not bring it back, close it instead
			for pid in kiosk_pids():
				os.kill(pid, signal.SIGTERM)
		return ok

	return fail(404, 'not found')


async def route_phone(method: str, path: str, headers: dict, body: bytes) -> tuple:
	'''
	Handle a request on the phone remote listener

	:param method: HTTP method
	:param path: request path
	:param headers: lowercased request headers
	:param body: request body
	'''

	ok = (200, 'application/json', b'{"ok": true}')

	def fail(status: int, message: str) -> tuple:
		return status, 'text/plain; charset=utf-8', message.encode()

	if not read_settings()['phone']['enabled']:
		return fail(403, 'The phone remote is turned off in Settings')

	if method == 'GET':
		if path == '/':
			return 200, 'text/html; charset=utf-8', (WEB / 'phone.html').read_bytes()
		if path == '/icon.svg':
			return 200, 'image/svg+xml', (WEB / 'img/icon.svg').read_bytes(), 'Cache-Control: max-age=86400\r\n'
		if path == '/icon.png':
			return 200, 'image/png', (WEB / 'img/icon.png').read_bytes(), 'Cache-Control: max-age=86400\r\n'
		if path == '/phone.webmanifest':
			return 200, 'application/manifest+json', (WEB / 'phone.webmanifest').read_bytes()
		if path == '/status':
			return 200, 'application/json', json.dumps({'paired': phone_paired(headers)}).encode()
		return fail(404, 'not found')

	if method != 'POST' or headers.get('origin', f'http://{headers.get("host")}') != f'http://{headers.get("host")}': # Only the phone page itself
		return fail(403, 'forbidden')

	data = json.loads(body or b'{}')

	if not isinstance(data, dict):
		return fail(400, 'bad request')

	if path == '/pair':
		now           = time.monotonic()
		PHONE['tries'] = [when for when in PHONE['tries'] if when > now - 60][-20:]
		if len(PHONE['tries']) >= 10: # Slow down guessing the 6 digit code
			return fail(429, 'Too many tries, wait a minute')
		PHONE['tries'].append(now)
		if not hmac.compare_digest(str(data.get('code', '')).strip(), phone_code()):
			return fail(403, 'Wrong code, check the TV')
		token = secrets.token_urlsafe(32)
		save_settings({'phone_tokens': (read_settings()['phone']['tokens'] + [hashlib.sha256(token.encode()).hexdigest()])[-20:]})
		PHONE['expires'] = 0 # A fresh code for the next phone
		return 200, 'application/json', b'{"ok": true}', f'Set-Cookie: acidtv={token}; Max-Age=31536000; Path=/; HttpOnly; SameSite=Strict\r\nCache-Control: no-store\r\n'

	if not phone_paired(headers):
		return fail(401, 'Pair this phone first')

	if path == '/key':
		key = data.get('key')
		if key in PHONE_KEYS:
			error = helper({'keys': PHONE_KEYS[key]})
		elif key == 'back':
			error = await press_back()
		elif key == 'home':
			error = helper({'restore': 'kiosk', 'keys': ['Alt_L', 'Home'] if 'firefox' in focused()[0] else []}) # Back from the desktop, or to the kiosk's home page, which is ACID TV
		elif key in ('playpause', 'rewind', 'forward'):
			error = await asyncio.to_thread(media_key, key)
		elif key in ('volup', 'voldown', 'mute'):
			error = await asyncio.to_thread(set_volume, {'step': 10 if key == 'volup' else -10} if key != 'mute' else {'mute': True})
			if not error: # Show the new level on the phone, so a press at the top or bottom still shows it worked
				audio = await asyncio.to_thread(system_status)
				return 200, 'application/json', json.dumps({'ok': True, 'say': 'Muted' if audio['muted'] else f'Volume {audio["volume"]}%'}).encode()
		else:
			return fail(400, 'unknown key')
		return fail(500, error) if error else ok

	if path == '/open': # A link sent from the phone
		url = str(data.get('url', '')).strip()[:2000]
		if url and '://' not in url:
			url = f'https://{url}'
		if not re.fullmatch(r'https?://[^\s/$.?#][^\s]*', url):
			return fail(400, 'That does not look like a link')
		error = await asyncio.to_thread(kiosk_open, url)
		return fail(500, error) if error else ok

	if path == '/pointer': # The phone touchpad
		message = {}
		if isinstance(data.get('dx'), (int, float)) and isinstance(data.get('dy'), (int, float)):
			message.update(dx=max(-500, min(500, float(data['dx']))), dy=max(-500, min(500, float(data['dy']))))
		if data.get('click') in ('left', 'right'):
			message['click'] = data['click']
		if data.get('scroll') in ('up', 'down'):
			message['scroll'] = data['scroll']
		if not message:
			return fail(400, 'bad pointer')
		error = helper(message)
		return fail(500, error) if error else ok

	if path == '/text':
		text = str(data.get('text', ''))[:500]
		error = helper({'text': text}) if text else ''
		if not error and data.get('enter'):
			error = helper({'keys': ['Return']})
		return fail(500, error) if error else ok

	return fail(404, 'not found')


def save_settings(data: dict) -> str:
	'''
	Check and save changes from the Settings screen, return an error or ''

	:param data: only the settings being changed
	'''

	settings = read_settings()

	for key, value in data.items():
		if key == 'location':
			if value is not None:
				if not isinstance(value, dict) or not all(isinstance(value.get(part), (int, float)) for part in ('lat', 'lon')) or not TIMEZONE.fullmatch(str(value.get('timezone', 'UTC'))):
					return 'bad location'
				value = {'name': str(value.get('name', ''))[:120], 'lat': float(value['lat']), 'lon': float(value['lon']), 'timezone': str(value.get('timezone', ''))}
		elif key == 'units' and value in ('f', 'c'):
			pass
		elif key == 'clock' and value in ('12', '24'):
			pass
		elif key == 'services' and isinstance(value, list):
			value = [service[0] for service in SERVICES if service[0] in value]
		elif key in ('moviedb', 'steam') and isinstance(value, bool):
			pass
		elif key in ('roms', 'covers', 'music') and isinstance(value, str):
			if value and not Path(value).expanduser().is_dir():
				return 'That folder does not exist'
		elif key == 'media' and isinstance(value, dict):
			for root, where in value.items():
				if root not in DEFAULTS['media'] or not isinstance(where, str) or (where and not Path(where).expanduser().is_dir()):
					return 'That folder does not exist'
			value = {**settings['media'], **value}
		elif key == 'theme' and value in THEMES:
			pass
		elif key == 'setup' and isinstance(value, bool):
			pass
		elif key == 'remotes':
			if not isinstance(value, list) or len(value) > 8:
				return 'bad remotes'
			remotes = []
			for remote in value:
				if not isinstance(remote, dict) or not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{4}', str(remote.get('id'))) or not isinstance(remote.get('buttons'), dict) or len(remote['buttons']) > 100:
					return 'bad remote'
				buttons = {}
				for button, binding in remote['buttons'].items():
					if not re.fullmatch(r'key:\d{1,3}|ir:0x[0-9a-f]{1,8}', button) or not isinstance(binding, dict) or not all(remote_action(binding.get(kind, 'none')) for kind in ('press', 'hold')) or binding.get('press', 'none') == 'none':
						return 'That button can not do that'
					buttons[button] = {'label': str(binding.get('label', ''))[:40], 'press': binding['press'], **({'hold': binding['hold']} if binding.get('hold', 'none') != 'none' else {})}
				remotes.append({'id': remote['id'], 'name': str(remote.get('name', ''))[:200], 'buttons': buttons})
			value = remotes
		elif key == 'phone' and isinstance(value, bool):
			settings['phone']['enabled'] = value
			continue
		elif key == 'phone_tokens' and isinstance(value, list):
			settings['phone']['tokens'] = value
			continue
		else:
			return f'bad setting: {key}'
		settings[key] = value

	temp = SETTINGS_FILE.with_suffix('.tmp')
	temp.write_text(json.dumps(settings, indent='\t') + '\n')
	temp.chmod(0o600)
	temp.replace(SETTINGS_FILE)

	return ''


def search_index() -> list:
	'''Everything the Search screen can find: tiles, console games, the top of each media folder and the music library'''

	index     = []
	items, _  = build_items()
	settings  = read_settings()
	sections  = {'watch': 'Stream', 'games': 'PC game', 'consoles': 'Console', 'acid': 'Arcade', 'social': 'Social'}

	for key, item in items.items():
		index.append({'kind': 'tile', 'id': key, 'name': item['name'], 'detail': sections.get(item['section'], '')})

	if retroarch():
		for console, (name, *_) in CONSOLES.items():
			for game in rom_list(console) or []:
				index.append({'kind': 'rom', 'console': console, 'path': game['path'], 'name': game['name'], 'detail': name})

	for root, label in (('movies', 'Movie'), ('shows', 'Show'), ('unsorted', 'Video')):
		base = local_path(root, '')
		try:
			for child in sorted(base.iterdir(), key=sort_key) if base and base.is_dir() else []: # Titles, not every episode file
				if not child.name.startswith('.') and ((child.is_dir() and has_video(child)) or child.suffix.lower() in VIDEO_EXT):
					index.append({'kind': 'video', 'root': root, 'path': child.name, 'dir': child.is_dir(), 'name': nice_name(child) if child.is_file() else child.name, 'detail': label})
		except OSError as e:
			logging.warning(f'search index skipped {root}: {e}')

	base = music_path('') if settings['music'] else None
	try:
		for folder, dirs, files in os.walk(base) if base and base.is_dir() else []:
			dirs.sort()
			rel   = Path(folder).relative_to(base)
			depth = len(rel.parts)
			if depth in (1, 2) and any(Path(name).suffix.lower() in MUSIC_EXT for _, _, inner in os.walk(folder) for name in inner): # Artists and albums
				index.append({'kind': 'music', 'path': str(rel), 'dir': True, 'name': rel.name, 'detail': 'Artist' if depth == 1 else 'Album'})
			for name in sorted(files):
				if Path(name).suffix.lower() in MUSIC_EXT and not name.startswith('.'):
					index.append({'kind': 'music', 'path': str(rel / name), 'dir': False, 'name': nice_name(Path(name)), 'detail': 'Song'})
	except OSError as e:
		logging.warning(f'search index skipped music: {e}')

	return index


def search(query: str) -> list:
	'''
	Find things on the TV with a word starting with each word of the query, tiles first, then names that start with it

	:param query: what was typed
	'''

	words = query.lower().split()

	if not words:
		return []

	found = [entry for entry in cached('search', 300, search_index) if all(re.search(r'(?<![^\W_])' + re.escape(word), entry['name'].lower()) for word in words)]

	return sorted(found, key=lambda entry: (entry['kind'] != 'tile', not entry['name'].lower().startswith(words[0])))[:40]


def set_volume(data: dict) -> str:
	'''
	Change the volume of the default audio output with WirePlumber, return an error or ''

	:param data: {"level": 0-100}, {"step": +-N} or {"mute": true} to toggle mute
	'''

	if 'level' in data:
		args = ['set-volume', '@DEFAULT_AUDIO_SINK@', f'{max(0, min(100, int(data["level"])))}%']
	elif 'step' in data:
		step = max(-25, min(25, int(data['step'])))
		args = ['set-volume', '-l', '1.0', '@DEFAULT_AUDIO_SINK@', f'{abs(step)}%{"+" if step > 0 else "-"}']
	else:
		args = ['set-mute', '@DEFAULT_AUDIO_SINK@', 'toggle']

	try:
		result = subprocess.run(['wpctl', *args], capture_output=True, timeout=5)
	except (OSError, subprocess.TimeoutExpired):
		return 'Volume control needs PipeWire (wpctl)'

	return 'Could not change the volume' if result.returncode else ''


def sort_key(path: Path) -> tuple:
	'''
	Sort folders first, then episodes by season and episode number, then names in natural order

	:param path: file or folder
	'''

	match   = EPISODE.search(path.name)
	episode = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
	natural = [int(part) if part.isdigit() else part.lower() for part in re.split(r'(\d+)', path.name)]

	return (path.is_file(), *episode, natural)


async def static(target: Path, path: str, headers: dict) -> tuple:
	'''
	Serve a file from web/, letting the browser keep fonts, logos and data and check the rest for changes

	:param target: file to send
	:param path: request path
	:param headers: request headers
	'''

	info  = target.stat()
	etag  = f'"{int(info.st_mtime)}-{info.st_size}"'
	cache = 'public, max-age=604800' if path[1:].startswith(CACHED) else 'no-cache'
	extra = f'Cache-Control: {cache}\r\nETag: {etag}\r\n'
	ctype = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'

	if headers.get('if-none-match') == etag:
		return 304, ctype, b'', extra

	return 200, ctype + '; charset=utf-8' if ctype.startswith('text/') or ctype.endswith(('javascript', 'json')) else ctype, await asyncio.to_thread(target.read_bytes), extra


def steam_art(appid: str) -> Path:
	'''
	Find a game's landscape header art: the newest copy in Steam's own cache (it keeps them in hashed subfolders), else the one downloaded once from Steam's image server into cache/steam

	:param appid: Steam app id
	'''

	folder = steam_dir() / 'appcache/librarycache' / appid
	found  = [path for name in ('header.jpg', 'library_header.jpg') for path in folder.glob(f'**/{name}')] if folder.is_dir() else []

	if found:
		return max(found, key=lambda path: path.stat().st_mtime)

	saved = STEAM_ART / f'{appid}.jpg'

	if not saved.is_file() and appid not in STEAM_MISSING:
		try:
			with urllib.request.urlopen(urllib.request.Request(STEAM_CDN.format(appid=appid), headers={'User-Agent': USER_AGENT}), timeout=8) as response:
				data = response.read()
			if data[:3] != b'\xff\xd8\xff': # Not a JPEG
				raise ValueError('not an image')
			STEAM_ART.mkdir(parents=True, exist_ok=True)
			saved.write_bytes(data)
		except (OSError, ValueError) as e:
			STEAM_MISSING.add(appid) # Asked once per run, not on every tile refresh
			logging.info(f'no header art for steam app {appid}: {e}')

	return saved


def steam_command() -> list:
	'''How to run Steam here (native, then Flatpak), or [] when it is not installed'''

	if shutil.which('steam'):
		return ['steam']

	if flatpak_installed('com.valvesoftware.Steam'):
		return ['flatpak', 'run', 'com.valvesoftware.Steam']

	return []


def steam_dir() -> Path:
	'''Find the Steam folder of whichever Steam is installed'''

	return next((folder for folder in STEAM_DIRS if (folder / 'steamapps').is_dir()), STEAM_DIRS[0])


def steam_games() -> dict:
	'''Find fully installed Steam games in every Steam library folder, as {appid: name}'''

	games   = {}
	vdf     = steam_dir() / 'steamapps/libraryfolders.vdf'
	folders = re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors='replace')) if vdf.is_file() else [str(steam_dir())]

	for folder in folders:
		for path in Path(folder, 'steamapps').glob('appmanifest_*.acf'):
			manifest = dict(re.findall(r'^\s*"(\w+)"\s+"([^"]*)"', path.read_text(errors='replace'), re.M))
			if int(manifest.get('StateFlags', 0)) & 4 and not TOOLS.match(manifest.get('name', '')): # 4 = fully installed, still downloading games stay hidden
				games[manifest['appid']] = manifest['name']

	return games


async def sync_phone():
	'''Start or stop the phone remote listener to match the setting'''

	enabled = read_settings()['phone']['enabled']

	if enabled and not PHONE['server']:
		try:
			PHONE['server'] = await asyncio.start_server(lambda reader, writer: handle(reader, writer, phone=True), PHONE_LISTEN, PHONE_PORT)
			logging.info(f'phone remote on {PHONE_LISTEN}:{PHONE_PORT}')
		except OSError as e:
			logging.error(f'phone remote could not listen on {PHONE_PORT}: {e}')
	elif not enabled and PHONE['server']:
		PHONE['server'].close()
		PHONE['server'] = None
		logging.info('phone remote off')


def system_status() -> dict:
	'''Volume, audio outputs and version for the Settings screen'''

	status = {'volume': None, 'muted': False, 'outputs': [], 'output': None, 'version': ''}

	try:
		volume = subprocess.run(['wpctl', 'get-volume', '@DEFAULT_AUDIO_SINK@'], capture_output=True, text=True, timeout=5).stdout
		match  = re.search(r'Volume: ([\d.]+)', volume)
		if match:
			status['volume'] = round(float(match.group(1)) * 100)
			status['muted']  = 'MUTED' in volume
		default = re.search(r'^id (\d+)', subprocess.run(['wpctl', 'inspect', '@DEFAULT_AUDIO_SINK@'], capture_output=True, text=True, timeout=5).stdout, re.M)
		status['output'] = int(default.group(1)) if default else None
		for node in json.loads(subprocess.run(['pw-dump'], capture_output=True, text=True, timeout=5).stdout or '[]'):
			props = (node.get('info') or {}).get('props') or {}
			if props.get('media.class') == 'Audio/Sink':
				status['outputs'].append({'id': node['id'], 'name': props.get('node.description') or props.get('node.name', '')})
	except (OSError, ValueError, subprocess.TimeoutExpired) as e:
		logging.warning(f'audio status failed: {e}')

	try:
		status['version'] = subprocess.run(['git', '-C', str(BASE), 'log', '-1', '--format=%h %cs'], capture_output=True, text=True, timeout=5).stdout.strip()
	except (OSError, subprocess.TimeoutExpired):
		pass

	return status



if __name__ == '__main__':
	logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
	asyncio.run(main())
