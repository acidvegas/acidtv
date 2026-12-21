<h1 align="center">ACID TV</h1>

<p align="center">A DIY smart TV home screen for a Linux PC hooked up to your TV.</p>

<p align="center">
	<a href="https://tv.acid.vegas/">Website</a> &nbsp;•&nbsp; <a href="https://tv.acid.vegas/demo/">Live demo</a> &nbsp;•&nbsp; <a href="https://tv.acid.vegas/docs.html">Docs</a> &nbsp;•&nbsp; <a href="#install">Install</a> &nbsp;•&nbsp; <a href="#configuration">Configuration</a>
</p>

<p align="center">
	<img src="docs/assets/media/home.webp" alt="ACID TV home screen">
</p>

ACID TV turns a regular Linux desktop into a couch-friendly TV box. As soon as GNOME logs in, a fullscreen kiosk Firefox opens a home screen with big tiles for streaming sites, PC and console games, your own video files, web search and chat. Everything works with an air mouse remote, a game controller or a regular mouse, and the screen drifts into an animated screensaver when nobody is using it.

## Features

**Home screen**

- Big tiles for streaming, games, chat and the desktop, with a search bar above them and a clock, the weather and device indicators on top *(network, CPU temperature, mic, remote and controller)*
- Rain, snow and storms fall across the home screen to match the current weather *(from [Open-Meteo](https://open-meteo.com/), no API key)*
- Animated screensaver with a pile of canvas modes, glitch effects and ANSI art fonts
- UI sounds and a soft animated background
- Themes picked in Settings: ACID, ACID cyan, ANSI / BBS, Apple TV, CRT, Google TV, Kawaii, OLED, PS2, Roku, Steam, Synthwave and Xbox *(the ones named after other TVs and consoles only borrow their layout and feel, no logos)*
- The ANSI / BBS theme scrolls ANSI art from [16colo.rs](https://16colo.rs) behind the tiles, starting with the long Blocktronics ACiD Trip scroller and adding a new random pack each day *(cached in `cache/ansi`, never committed)*, and its screensaver pulls a fresh random piece from anywhere on the site each time
- Search finds tiles, Steam and console games, movies, shows and music as you type, or searches the web

**Watch**

- 18 streaming services with their logos, turned on and off in Settings *(Netflix, YouTube, Prime Video, Disney+, HBO Max, Hulu, Apple TV+, Paramount+, Peacock, Crunchyroll, Tubi, Pluto TV, The Roku Channel, Plex, Twitch, Sling TV, Fubo, Spotify)*, plus any site you add to `config.json`
- [MovieDB](https://movies.supernets.org) tile with remote mode turned on, so movies and streaming links can be picked with the arrow keys
- Local screen that browses your movie, show and unsorted folders with posters, and plays them fullscreen in mpv *(shows queue the rest of the season)*
- In mpv the remote's OK pauses, left and right skip 10 seconds, up and down skip a minute, and MENU picks subtitles and audio tracks
- Music screen that browses your music folder with album art and plays in the background, with now playing on the screensaver

**Games**

- Installed Steam games show up on their own, with their library art *(regular or Flatpak Steam)*
- Custom tiles for any other installed game or program *(any command, any icon)*
- Console tab for NES, SNES, N64, Game Boy Color, GBA, PlayStation and PSP ROMs, launched fullscreen in RetroArch with box art and search
- Web games tab filled from `config.json`

**Remote, phone and controller**

- Arrow keys or d-pad move a highlight between tiles, OK opens it, BACK goes back
- BACK is browser Back inside the kiosk, closes the running game or emulator when one is in front, and stays a normal right click anywhere else
- Most air mice work with no setup. Any air mouse, keyboard remote or USB IR receiver can be set up in Settings, with any button doing any action *(a short and a long press each)*, in every app
- Phone remote: pair a phone with a QR code and a code from the TV, and it becomes a d-pad, touchpad, volume and media control and keyboard, and can send a link to open on the TV
- Game controller support *(d-pad and sticks move, A opens, B goes back)*
- On-screen keyboard for typing with only a remote, and an optional voice typing button with [whisper.cpp](https://github.com/ggml-org/whisper.cpp)

**Set up on the TV**

- A first run setup walks through the remote, your ZIP code for the weather and your streaming services
- Settings for weather and clock *(°F or °C, 12 or 24 hour)*, streaming services and MovieDB, games *(shows what Steam and RetroArch it found, ROM folders)*, local video and music folders *(picked with the remote)*, the theme, the remote, the phone remote, volume, sound output, updates, restart and shut down, and a diagnostics page that checks every part
- Clear messages on screen when something isn't installed or `config.json` has a mistake

## Requirements

- A PC with Ubuntu 24.04+ or Debian 13+ and GNOME *(46 to 50)*, plugged into the TV over HDMI
- An air mouse, keyboard remote, game controller or a phone

The installer adds the rest *(Python, mpv, Flatpak, RetroArch and its cores, Firefox when missing)*. Steam is optional. Voice typing needs whisper.cpp built in `~/whisper.cpp` with the `ggml-base.en` model.

## Install

Clone into your home folder as the user that will be logged in on the TV, then run the installer:

```bash
git clone https://github.com/acidvegas/acidtv ~/acidtv
~/acidtv/install.sh
```

It first looks at the PC and shows what it found and every step that needs sudo, then installs the packages, asks whether to install RetroArch with its cores, sets up the server, the kiosk and the remote helper, adds uBlock Origin to Firefox, and asks whether to make the PC act like a TV *(log in by itself, no lock screen, no sleep, no blanking, no notification popups)*. What it found is saved in `/usr/local/lib/acidtv/platform.json`.

| Flag | What it does |
| ---- | ------------ |
| `--yes` | Answers yes to every question, except the Xbox drivers: `--yes` never installs them |
| `--full` / `--light` | Chooses the full or the light setup instead of the one it detected *(the choice is recorded and doesn't change what gets installed yet; a Raspberry Pi with less than 3.5 GB of memory only goes ahead with `--light`)* |
| `--xbox-drivers` | Installs the Xbox controller drivers without asking, see [Xbox controllers](#xbox-controllers) |
| `--detect-only` | Only shows what it found, installs nothing |
| `--detect-only --dump FILE` | Also writes an anonymised description of the PC to `FILE`, for bug reports |
| `--remove-drivers` | Removes the Xbox controller drivers ACID TV installed |

Log out and back in, or restart. ACID TV opens fullscreen and walks you through a quick setup on the TV.

To update, use **Settings, System, Update ACID TV**, or `git pull` and run `./install.sh` again. Your `.env`, `config.json` and `settings.json` are never overwritten.

## Xbox controllers

Controllers that the browser sees work without anything extra. For Xbox One and One S controllers over USB, the wireless dongle or Bluetooth, the installer can add two drivers: [xone](https://github.com/dlundqvist/xone) *(USB and the wireless dongle)* and [xpadneo](https://github.com/atar-axis/xpadneo) *(Bluetooth)*. It asks, and the answer is no unless you say yes. Each is fetched at a pinned commit and built with DKMS, so it is rebuilt for new kernels. ACID TV only manages drivers it installed itself and leaves any other install alone.

Three things to know before saying yes:

- xone turns off the kernel's `xpad` driver, so Xbox 360 controllers then need xpad-noone *(not installed)*
- xone also turns off the `mt76x2u` USB Wi-Fi driver
- The original Xbox One controller *(model 1537)* has no Bluetooth, use USB or the wireless dongle

With Secure Boot on, the drivers only load once the signing key is enrolled. The installer asks you to choose a one-time password, then plug in a keyboard for the next restart: a blue screen *(MOK Manager)* asks for the password, pick **Enroll MOK**. Running the installer again offers the key again until it is enrolled, and **Settings, Diagnostics** shows "waiting for the Secure Boot key" until then. In a VM, pass the dongle through and enroll the key at the VM's console.

To undo it, run `./install.sh --remove-drivers`. It removes the DKMS modules, the blacklist so `xpad` works again, the dongle firmware and, if you say so, the key.

## Configuration

Almost everything is set on the TV in Settings and saved to `settings.json`. A few things live in files, all ignored by git.

### .env

| Setting          | Description                                                                                  |
|------------------|----------------------------------------------------------------------------------------------|
| `PORT`           | Port the home screen is served on, localhost only *(default `8080`)*                         |
| `PHONE_PORT`     | Port for the phone remote, only open while it is turned on in Settings *(default `PORT` + 1)* |
| `PHONE_LISTEN`   | Address the phone remote listens on, empty for every network *(a VPN address keeps it off your Wi-Fi)* |
| `PHONE_URL`      | Link and QR code the TV shows for the phone remote *(empty uses the home network address)*   |
| `MOVIEDB_URL`    | MovieDB tile *(default `https://movies.supernets.org/?remote=1`)*                            |

### config.json

Optional extra tiles. Start from `config.example.json`.

| Key           | Description                                                                                                      |
|---------------|------------------------------------------------------------------------------------------------------------------|
| `search_url`  | Search engine for the Search screen, `{q}` is replaced with the query                                            |
| `local_games` | Extra game tiles: `id`, `name`, `argv` *(the command to run)* and `art` *(path to an icon or image)*             |
| `watch`       | Extra streaming tiles: `id`, `name`, `url` and `color`. Put a logo in `logos/<id>.svg` or `.png` *(ignored by git)* |
| `social`      | Chat tiles, same fields as `watch`, plus an optional `count_url` that returns `{"count": N}` people online       |
| `acid_games`  | Web game tiles: `id`, `name`, `url` and `art` *(image URL)*                                                      |

### Local videos

Pick the Movies, Shows and Unsorted folders in **Settings, Local videos**. Folders and files are shown with nicer names, and a `poster.jpg` inside a folder or a `<video name>-poster.jpg` next to a file is used as its poster. mpv saves the position when a video is closed, so it picks up where you left off.

## Remote and phone

Out of the box ACID TV expects a typical air mouse: the d-pad sends arrow keys, OK is a left click and BACK is a right click. For anything else open **Settings, Remote**, choose **Set up a remote** and press each button it asks for on the remote you want to use.

**Set up one button** gives any button an action for a press and another for a long press *(half a second)*: up, down, left, right, OK, click, back, quit app, home, menu, play/pause, stop, seek, next, previous, volume, mute, sleep, screen off, voice search, pointer on/off, or opening any tile. A remote that is set up is taken over by the remote helper, so its buttons do the same thing in every app, and buttons without an action keep doing what they did. Several remotes can be set up at once. USB IR receivers work too: ones that act as a keyboard *(like FLIRC)* and ones Linux sees as an IR receiver, whose buttons are learned by their raw IR code, no keymap needed.

What BACK does depends on what is in front:

- **The kiosk** *(home screen, MovieDB, streaming sites)*: browser Back, or the previous screen on the home screen
- **A game or emulator ACID TV started, or a Steam game**: asks *Hold BACK or press it again to quit*, holding it for 1.5 seconds or a second press within 3 seconds closes it *(RetroArch saves on the way out)*
- **Steam Big Picture**: Escape, Steam's own back
- **mpv**: closes the video and saves the position
- **Anything else**: what the button does on its own, a right click on an air mouse

MENU opens the menu in Steam Big Picture *(F1)* and the subtitle and audio track menu in mpv.

The Desktop tile minimizes ACID TV. Press HOME on the air mouse or the phone remote to bring it back, or open ACID TV from the app grid.

To use a phone, turn on **Settings, Phone remote**, scan the QR code and type the pairing code from the TV. If the PC has a firewall, allow the phone port *(`sudo ufw allow 8081/tcp`)*.

## Layout

| Path          | What it is                                                                                 |
| ------------- | ------------------------------------------------------------------------------------------ |
| `acidtv.py`   | The server: tiles, settings, Steam, ROMs, local videos, weather, launching, phone remote   |
| `install.sh`  | Installer                                                                                  |
| `web/`        | The home screen and the phone remote page: HTML, CSS, JavaScript, fonts and logos          |
| `system/`     | systemd services, autostart entry, kiosk script, remote helper, Firefox and mpv settings   |
| `gnome/`      | The ACID TV GNOME extension *(what's in front, phone remote keys)* and voice typing        |
| `docs/`       | The project website and the demo's sample data, published to GitHub Pages                 |
| `system/detect.py` | Looks at the PC for the installer and writes the box record |
| `tests/`      | The tests, and two optional local tools *(a headless GNOME Shell and a throwaway VM)*      |

## Tests

```bash
python3 -m unittest discover -s tests
node --test 'tests/web/*.test.mjs'
```

The tests cannot touch the machine they run on and refuse to run as root. Two optional tools are for developers and never run in CI:

- `tests/nested/run.sh` starts a throwaway headless GNOME Shell to test the extension
- `tests/vm/run.sh --scratch DIR` installs ACID TV in a throwaway Debian 13 VM and deletes it after each run *(needs KVM)*

## Credits

- Fonts from [Google Fonts](https://fonts.google.com/), under the SIL Open Font License *(license texts in [web/fonts/OFL.txt](web/fonts/OFL.txt))*
- ANSI art fonts in `web/data/ansi.json` are TheDraw fonts from the [tdfiglet](https://github.com/tat3r/tdfiglet) collection
- Weather and location lookups by [Open-Meteo](https://open-meteo.com/)
- QR codes drawn with [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) by Kazuhiko Arase *(MIT, `web/vendor/qrcode.js`)*
- [xone](https://github.com/dlundqvist/xone) *(GPL-2.0, source headers: or later)* and [xpadneo](https://github.com/atar-axis/xpadneo) *(kernel module GPL-2.0-only, the rest GPL-3.0-or-later)*, the Xbox controller drivers, are fetched and built on the PC when you ask for them, not included. The wireless dongle firmware is under Microsoft's terms, downloaded on the PC and never redistributed *(see [web/tvos/SOURCES.md](web/tvos/SOURCES.md))*
- Streaming service logos are trademarks of their owners, used only to link to their sites

---

###### Mirrors: [SuperNETs](https://git.supernets.org/acidvegas/) • [GitHub](https://github.com/acidvegas/) • [GitLab](https://gitlab.com/acidvegas/) • [Codeberg](https://codeberg.org/acidvegas/)
