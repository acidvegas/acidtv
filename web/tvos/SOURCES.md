# Third-party sources

Each third-party piece this project bundles, fetches or installs, and its licence. Each pull request adds the pieces it brings.

## Vendored files

| File | Source | Licence | SHA-256 |
|---|---|---|---|

Nothing is vendored under `web/tvos/` yet. Later changes add rows.

## Fetched or installed on the box, not in this repository

| Piece | Licence | How it ships |
|---|---|---|
| [xone](https://github.com/dlundqvist/xone) | GPL-2.0 (its `LICENSE` file; its source headers say GPL-2.0-or-later) | Fetched at commit `f2aa9fe01103d7600553b505b298ff0bd47ff280`, built by DKMS on the box. Not vendored |
| xone's dongle firmware | Microsoft's terms | Downloaded on the box from the URL in the pinned script `system/xbox-drivers.sh`, SHA-256 checked, never redistributed: it goes from Microsoft to the user's box and not through this project |
| [xpadneo](https://github.com/atar-axis/xpadneo) | Kernel module source (`hid-xpadneo/src/**`): GPL-2.0-only. Everything else: GPL-3.0-or-later (per its `LICENSE.md` at that commit) | Fetched at commit `e8f103a77f777c2c54536dd947969cf228699c13`, built by DKMS on the box. Not vendored |

## From later pull requests

These are not in the repository yet. Each is listed here as it lands.

| Piece | Licence | How it will ship |
|---|---|---|
| uBlock Origin Lite (from PR 2) | GPL-3.0 | Installed by browser policy; a pinned copy is vendored with its licence file for the fallback |
| chiaki-ng (from PR 2) | AGPL-3.0 | From Flathub, when the user chooses it; not vendored |
| Steam Link (from PR 2) | Valve's terms | From Flathub, when the user chooses it, downloaded on the user's box from the vendor. This project does not redistribute it |
| Lucide icons (from PR 3) | ISC | Vendored SVGs |
| Tilt and parallax maths, after [marcreichel/apple-tv-card](https://github.com/marcreichel/apple-tv-card) (from PR 3) | MIT | Its credit and copyright notice are restored here for as long as any derived code remains |
| Parody pear logo, OpenClipart via freesvg 29712 (from PR 3) | CC0 | Vendored with its source SVG; the boot logo only (see `CLEANROOM.md`) |
