# The Whole Bit

A local disposable-inbox workspace with a terminal client and a browser UI. It
creates temporary addresses through four public mail services, reads and
deletes their mail, generates styled QR codes, scans QR images entirely in
the browser, packs and opens archives with **ZipIt**, and keeps an encrypted
local password vault.

Supported providers:

| Provider | Address | How it works |
| --- | --- | --- |
| **mail.tm** | Registered disposable inbox | Creates an account, receives a bearer token, and keeps the inbox until it is deleted. |
| **Catchmail** | Any address `@catchmail.io` | Keyless mailbox read; no registration step. |
| **GrabMail** | Random or chosen name on a public domain | Keyless mailbox read on `grabmail.io`, `mixozia.com` or `linqmail.com`. |
| **Guerrilla Mail** | Session-based address | Gets a session token and a short-lived address; new inboxes receive a welcome email. |

`mail.gw` is no longer offered because it was unreliable.

The mail clients use only the Python standard library. QR generation uses
[python-qrcode](https://github.com/lincolnloop/python-qrcode) (plus Pillow for
PNG/JPEG output); everything except the QR generator still works without them.
QR scanning uses the bundled [jsQR](https://github.com/cozmo/jsQR) decoder and
never uploads the image. ZipIt uses the bundled
[fflate](https://github.com/101arrowz/fflate) engine for ZIP, TAR and GZIP work
and the bundled [7-Zip WASM](https://github.com/sonictruth/7zip.js) build for
7Z archives. The password vault uses
[cryptography](https://cryptography.io/) for AES-256-GCM encryption.

Tested with Python 3.14, requires Python 3.10+ and an internet connection.

## UI tour

Every screen works in both dark and light mode. Click any screenshot to open it
at full size.

### Home

| Dark | Light |
|:---:|:---:|
| [![Home screen in dark mode](docs/screenshots/home-dark.png)](docs/screenshots/home-dark.png) | [![Home screen in light mode](docs/screenshots/home-light.png)](docs/screenshots/home-light.png) |

### TMail

| Dark | Light |
|:---:|:---:|
| [![TMail in dark mode](docs/screenshots/tmail-dark.png)](docs/screenshots/tmail-dark.png) | [![TMail in light mode](docs/screenshots/tmail-light.png)](docs/screenshots/tmail-light.png) |

### QR generator

| Dark | Light |
|:---:|:---:|
| [![QR generator in dark mode](docs/screenshots/qr-generator-dark.png)](docs/screenshots/qr-generator-dark.png) | [![QR generator in light mode](docs/screenshots/qr-generator-light.png)](docs/screenshots/qr-generator-light.png) |

### QR scanner

| Dark | Light |
|:---:|:---:|
| [![QR scanner in dark mode](docs/screenshots/qr-scanner-dark.png)](docs/screenshots/qr-scanner-dark.png) | [![QR scanner in light mode](docs/screenshots/qr-scanner-light.png)](docs/screenshots/qr-scanner-light.png) |

### ZipIt — create archive

| Dark | Light |
|:---:|:---:|
| [![ZipIt create view in dark mode](docs/screenshots/zipit-create-dark.png)](docs/screenshots/zipit-create-dark.png) | [![ZipIt create view in light mode](docs/screenshots/zipit-create-light.png)](docs/screenshots/zipit-create-light.png) |

### ZipIt — open archive

| Dark | Light |
|:---:|:---:|
| [![ZipIt open view in dark mode](docs/screenshots/zipit-open-dark.png)](docs/screenshots/zipit-open-dark.png) | [![ZipIt open view in light mode](docs/screenshots/zipit-open-light.png)](docs/screenshots/zipit-open-light.png) |

### PVault

| Dark | Light |
|:---:|:---:|
| [![PVault in dark mode](docs/screenshots/pvault-dark.png)](docs/screenshots/pvault-dark.png) | [![PVault in light mode](docs/screenshots/pvault-light.png)](docs/screenshots/pvault-light.png) |

## Quick start

The app runs on Linux, macOS and Windows with Python 3.10 or newer.

### No Python installed?

Python is the only language the app needs. You do not need to know how to
program, and every command below can be copied and pasted.

**Windows**

1. Open <https://www.python.org/downloads/> and install the latest Python 3
   release.
2. On the first installer screen, tick **Add python.exe to PATH**, then finish
   the installation.
3. Open PowerShell and confirm both commands work:

   ```powershell
   py --version
   py -m pip --version
   ```

**macOS**

Install Python from <https://www.python.org/downloads/>, or with Homebrew:

```bash
brew install python
```

Then confirm:

```bash
python3 --version
python3 -m pip --version
```

**Linux**

Use your distribution's package manager:

```bash
# Debian / Ubuntu
sudo apt update
sudo apt install python3 python3-pip python3-venv

# Fedora
sudo dnf install python3 python3-pip

# Arch
sudo pacman -S python python-pip
```

Then confirm:

```bash
python3 --version
python3 -m pip --version
```

If `pip` is still missing, run `python3 -m ensurepip --upgrade` (on Windows use
`py -m ensurepip --upgrade`).

Once Python is installed, continue with the platform steps below. They create a
private virtual environment and install the app's Python dependencies
(`qrcode`, `Pillow` and `cryptography`) automatically. The QR scanner and ZipIt
engines are already bundled, so no other language, database, Node.js or build
tool is required.

### No Git installed?

Git is only needed to clone the repository and pull updates. If you would rather
not install it, skip this section and use the **Download ZIP** option in
[Get the code](#get-the-code).

**Windows**

1. Open <https://git-scm.com/download/win> and run the installer.
2. Keep the default options. In particular, leave **Git from the command line
   and also from 3rd-party software** selected so the `git` command is added to
   your PATH.
3. Open a new PowerShell window (the PATH change does not affect PowerShell
   windows that were already open) and confirm:

   ```powershell
   git --version
   ```

**macOS**

The simplest route is Apple's command line tools, which include Git:

```bash
xcode-select --install
```

If you already use Homebrew, you can install the latest release instead:

```bash
brew install git
```

Then confirm:

```bash
git --version
```

**Linux**

Use your distribution's package manager:

```bash
# Debian / Ubuntu
sudo apt update
sudo apt install git

# Fedora
sudo dnf install git

# Arch
sudo pacman -S git
```

Then confirm:

```bash
git --version
```

Once `git --version` prints a version number, continue with **Get the code**
below.

### Get the code

Clone the repository:

```bash
git clone https://github.com/semiidayoimnida-ux/thewholebit.git
```

If Git is not installed, open
<https://github.com/semiidayoimnida-ux/thewholebit>, choose **Code → Download
ZIP**, and extract the folder. Use the extracted folder in place of
`thewholebit` in the steps below.

### macOS

```bash
cd thewholebit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m thewholebit ui
# then open http://127.0.0.1:8765
```

### Windows (PowerShell)

```powershell
cd thewholebit
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m thewholebit ui
# then open http://127.0.0.1:8765
```

If PowerShell blocks the activation script, allow it for the current window:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.venv\Scripts\Activate.ps1
```

Command Prompt users can run `.venv\Scripts\activate.bat` instead. Use `py` or
`python` wherever the macOS/Linux examples say `python3`.

### Linux

```bash
cd thewholebit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m thewholebit ui
# then open http://127.0.0.1:8765
```

### Guided demo

For a short tour of the web app, run:

```bash
python3 demo.py        # macOS / Linux
py demo.py             # Windows
```

The demo creates a `demo-output/` folder of sample QR codes (plain, styled,
Wi-Fi, email, event and logo), starts the web app and opens it in your browser.
Drag any sample onto **QR -> QR scanner** to try the scanner. Press Ctrl-C to
stop.

### First commands

```bash
# Create an inbox (prints the address)
python3 -m thewholebit new

# Check for mail
python3 -m thewholebit list

# Read the first message
python3 -m thewholebit read 1
```

Use the generated address wherever a throwaway email is needed. Delivery time
depends on the provider; most confirmation mail arrives within seconds.

## CLI reference

| Command | Description |
| --- | --- |
| `python3 -m thewholebit new [--name signup] [--provider mail.tm\|catchmail\|grabmail\|guerrillamail]` | Create an inbox and make it the default |
| `python3 -m thewholebit accounts` | List saved inboxes (`*` marks the default) |
| `python3 -m thewholebit use <address>` | Switch the default inbox |
| `python3 -m thewholebit list [--page N] [--address ADDR]` | List messages |
| `python3 -m thewholebit read <number\|id> [--open] [--json]` | Read a message; `--open` renders sanitized HTML in your browser |
| `python3 -m thewholebit watch [--interval 5]` | Poll and print new mail until Ctrl-C |
| `python3 -m thewholebit delete <number\|id>` | Delete one message |
| `python3 -m thewholebit delete-account [--yes] [--keep-remote]` | Delete/forget the default inbox and its mail |
| `python3 -m thewholebit qr [TEXT] [--text TEXT] [--address ADDR] [-o FILE]` | Print a QR code, or save PNG/JPEG/SVG/TXT; supports `--module`, `--color-mask`, `--fill`, `--back`, `--accent`, `--gap`, `--svg-drawer`, `--mask-image`, `--rounded`, `--logo` |
| `python3 -m thewholebit ui [--host 127.0.0.1] [--port 8765]` | Start the web interface |

Global option: `--data-dir PATH` stores accounts somewhere other than the
default location. On Windows, use `py` or `python` instead of `python3` in every
command below.

## Browser UI

`python3 -m thewholebit ui` serves a single-page workspace at
<http://127.0.0.1:8765>:

- the **Home** icon at the top of the left rail returns to a blank front page
  with **The Whole Bit** centred;
- **TMail** holds every mail action: the inbox list and reader, address copy
  button, saved-inbox switcher, refresh, new inbox, delete inbox, and delete
  message;
- **right-click any email in the inbox list** to open a small menu with
  **Open** and **Delete email**;
- **QR** opens two sub-tabs: **QR generator** and **QR scanner**;
- **ZipIt** creates ZIP, TAR, TAR.GZ, JAR, WAR and 7Z archives and opens those
  plus TGZ and GZ files, with a local file browser and image/text previews;
- **PVault** opens the encrypted password vault;
- the moon/sun button at the bottom of the rail switches between the light and
  dark themes, and the choice is remembered in local storage;
- the bottom bar is gone; only a small, rounded, transparent status pill stays
  in the bottom-right corner and shows the last refresh time;
- create inboxes with any of the four providers;
- copy the address with one click;
- generate a QR from a URL, text, email, phone number, WiFi network, SMS,
  location or calendar event;
- design it in the three-column **Content / Design / Preview** studio with
  ten patterns, eye styles, frames, built-in logos, colours, gradients, image
  masks and a custom upload;
- download the QR as PNG, JPEG or SVG (the preview matches the raster result);
- scan an uploaded, dropped or pasted image in the browser, with a clearable
  result history stored locally;
- generate strong passwords, save them under a username or label in an
  encrypted local vault, delete one or all saved entries, and recover a
  forgotten master password with the one-time recovery key;
- inbox refreshes automatically every 10 seconds;
- HTML mail is rendered in a sandboxed iframe with scripts disabled;
- remote images and tracking pixels are blocked until you press **Load images**;
- attachments are downloaded through the local server when the provider
  exposes them.

The server binds to `127.0.0.1` by default. Provider passwords, session tokens
and mail.tm credentials never reach the browser: the local server keeps them
and only returns public account information.

### Provider notes

- **mail.tm** registers a real disposable account. Deleting the inbox also asks
  mail.tm to delete the account and its mail.
- **Catchmail** does not register mailboxes; the address exists as soon as
  mail arrives. Deleting the inbox only removes it from this app's local list.
- **GrabMail** works the same way on its public domains. Messages are deleted
  after five days by the provider. Deleting the inbox only removes the local
  record.
- **Guerrilla Mail** addresses are short-lived (roughly one hour per session,
  extendable by the service) and start with a welcome message. Deleting the
  inbox tells Guerrilla Mail to forget the address and removes the local
  record.

Catchmail and GrabMail mailboxes are public to anyone who knows the address.
Never use any disposable inbox for banking, password resets or other sensitive
mail.

## QR codes

Open the **QR** rail tab. The generator is a three-column **Content / Design /
Preview** studio, styled with the current theme's accent colours.

### Content

The main tabs are **URL**, **Text**, **Email** and **WiFi**. **More** opens a
dialog with every supported payload:

- **URL** - a scanned code opens the site. A missing scheme is filled in
  automatically, so `example.com` becomes `https://example.com/`.
- **Text** - any inscription: coupon codes, messages, notes.
- **Email** - recipient plus optional subject and body.
- **Phone** - a `tel:` action that offers to call the number.
- **WiFi** - network name, password, WPA/WEP/none security and a hidden-network
  flag. Values are escaped for the `WIFI:` payload.
- **SMS** - number plus an optional pre-filled message.
- **Location** - latitude and longitude in decimal degrees (`geo:` payload).
- **Event** - title, location, start/end time and description, encoded as an
  iCalendar `VEVENT`.

The content badge shows the active type and the preview displays the exact
encoded string.

### Design

- **Style** - one of ten patterns (**Square**, **Dots**, **Small squares**,
  **Two-size dots**, **Smooth square**, **Horizontal pills**, **Vertical
  pills**, **Horizontal bars**, **Vertical bars**, **Triangles**) and eye style
  (**Square**, **Rounded**, **Circle**). Circles are anti-aliased for smooth
  edges.
- **Frame** - **None**, **Simple**, **Rounded**, **Double**, **Dashed**,
  **Dotted**, **Label**, **Circle** or **Corners**. The label frame has an
  editable caption (default `SCAN ME`). The circle frame uses two concentric
  rings like **Double** and a circular backdrop, so the corners stay clear
  instead of showing a square tile.
- **Logo** - built-in logos in four categories:
  - **Social** - Instagram, Facebook, X, TikTok, YouTube, Twitch, LinkedIn,
    Pinterest, Reddit, Spotify.
  - **Messengers** - Messenger, WhatsApp, Telegram, Discord.
  - **Links** - GitHub, Google Classroom.
  - **Utilities** - Website, Email, Phone, SMS, WiFi, Location, Event.
  Built-in logos have transparent corners with no white backing. You can also
  upload your own PNG or JPEG logo (maximum 2 MB); transparent PNGs keep their
  alpha channel and sit directly on the code. Any logo raises error correction
  to H automatically.
- **Colors** - module and background colours, a solid, radial, square,
  horizontal or vertical gradient, or an image mask built from an uploaded
  PNG/JPEG. Advanced controls cover error correction, box size and the quiet
  border.

The **Preview** column shows the code, a contrast readout, the encoded string
and a single **Download** button with a PNG/JPEG/SVG format picker. The
readout reports **good**, **fair** or **bad**, flags anything below 7:1 as
fair and below 4.5:1 as bad, and samples uploaded image masks so dark-on-dark
masks are caught. The preview matches the downloaded raster result, including
gradients, frames, logos and image masks. SVG output uses the same shapes and
frames as vectors.

The preview and downloads go through `POST /api/qr` because logos and
colour-mask images are sent as base64 data URLs. Without them,
`GET /api/qr?text=...&format=svg|png|jpeg|txt` also works and is handy from
scripts. Both accept `pattern`, `eyes`, `frame` and `frame_label` in addition
to the module, colour and gradient options.

### QR scanner

Open **QR → QR scanner** and choose **Scan Image** (or drop/paste an image).
Decoding happens entirely in the browser with the bundled jsQR decoder, so no
image is uploaded. The scanner handles normal, inverted, coloured and gradient
codes by retrying the image at a larger size and at a high-contrast threshold.
Drag-and-drop and <kbd>Ctrl</kbd>+<kbd>V</kbd> are supported.

The newest result is shown in full with **Copy** and, for links, **Open link**.
Earlier results are kept in a local history (up to 30 entries) with per-entry
copy/delete buttons and a **Clear history** action. History lives in
`localStorage`, never on the server. There is deliberately no camera capture;
the scanner only reads image files.

### ZipIt

Open **ZipIt** in the left rail for a local archive studio inspired by the
BitZipper desktop workflow. Everything is processed in the browser; archives
and file contents are never uploaded to the local server or the network.

**Create archive** accepts dropped files and folders, or pick them with
**Add files** / **Add folder**. Folder paths are preserved, duplicate paths are
replaced, and each queued file can be removed with its **✕** button. Choose
**ZIP**, **TAR**, **TAR.GZ**, **JAR**, **WAR** or **7Z**, pick **Store**,
**Fast**, **Balanced** or **Maximum** compression, then press **Create
archive**. The finished archive downloads immediately and the status line
reports its packed size and compression ratio.

ZIP, JAR and WAR use the same ZIP container; JAR and WAR simply use the
extension expected by Java tools. TAR output is a standards-compliant,
uncompressed TAR, TAR.GZ is that TAR wrapped in GZIP, and 7Z output is packed by
the bundled 7-Zip engine. The compression selector is disabled for plain TAR
because that format does not compress.

**Open archive** accepts ZIP, TAR, TAR.GZ, TGZ, GZ, JAR, WAR and 7Z files,
either dropped or picked. The archive summary shows packed size, unpacked size,
ratio and file count. The contents list supports filtering, and selecting an
entry previews common image formats, UTF-8 text/code files and audio clips
directly from the archive. Individual files download with **Download file**;
**Extract all** uses the browser's folder picker when available, preserving
folder paths and empty directories. Browsers without direct folder access fall
back to downloading each file individually.

The 7-Zip engine is loaded lazily the first time a 7Z file is created or opened,
so the normal page load stays small. Archive entry paths are sanitized before
extraction, so `../` components cannot escape the selected destination.
Password-protected and AES-encrypted ZIP or 7Z archives are not supported by the
browser build; ZipIt reports an error instead of guessing at the password.

### Password Vault

Open **PVault** in the left rail and create a master password (at least 8
characters). Passwords are encrypted with AES-256-GCM using a key derived from
the master password with scrypt, and the vault is locked again whenever you
press **Lock** or restart the server. The master password is never written to
disk.

When the vault is created, a one-time recovery key is shown. Store it somewhere
safe: it can unlock the vault and let you choose a new master password if you
forget the old one. **Forgot master password? Use a recovery key** opens the
recovery form. Each successful recovery issues a new recovery key, and
**New recovery key** rotates the current one while the vault is unlocked. The
old recovery key stops working as soon as a new one is issued.

Choose a length (8–64), toggle uppercase, lowercase, digits and symbols, then
press **Generate password**. Add a username or label such as `github · alex`
and press **Save to vault**. Saved entries can be revealed, copied, or deleted
individually with the per-row **✕** button, or all at once with **Delete all**.
Destructive actions use the in-app **TWB-Password Vault** confirmation dialog.

The vault file lives beside the account file and is readable only by your user
account. Password generation uses Python's `secrets` module.

From the terminal, `qr` encodes the default inbox address:

```bash
# Print a QR code in the terminal (images are white/black even on dark themes)
python3 -m thewholebit qr

# QR for another saved inbox, or for arbitrary text / a link
python3 -m thewholebit qr --address other@example.com
python3 -m thewholebit qr "https://example.com"

# Save instead of printing; the extension picks the format
python3 -m thewholebit qr -o address.svg
python3 -m thewholebit qr "Wi-Fi: guest" -o wifi.png
python3 -m thewholebit qr "https://example.com" -o link.jpg

# Style the code and embed a logo
python3 -m thewholebit qr "https://example.com" \
  --fill "#123456" --back "#ffffff" --rounded \
  --logo logo.png -o branded.png

# Module shapes: square, gapped-square, circle, rounded, vertical-bars,
# horizontal-bars
python3 -m thewholebit qr "https://example.com" -o dots.png \
  --module circle --gap 0.7

# Colours: solid, radial, square, horizontal, vertical, image
python3 -m thewholebit qr "https://example.com" -o gradient.png \
  --module rounded --color-mask radial \
  --fill "#ff0000" --accent "#0000ff" --back "#000000"

# Colour the modules from an image
python3 -m thewholebit qr "https://example.com" -o masked.png \
  --color-mask image --mask-image pattern.png

# Tune the code
python3 -m thewholebit qr --error-correction H --box-size 12 --border 4 -o code.svg
```

PNG and JPEG output need Pillow, which `requirements.txt` installs. SVG and
raster output always include a solid background. Supported files are `.png`,
`.jpg`, `.jpeg`, `.svg` and `.txt` (ASCII art). A centre logo works with PNG,
JPEG and SVG; because a logo hides part of the code, error correction is forced
to H.

## Where data is stored

Accounts are saved in a per-user folder:

| Platform | Default location |
| --- | --- |
| Linux / BSD | `~/.local/share/thewholebit/accounts.json` |
| macOS | `~/Library/Application Support/thewholebit/accounts.json` |
| Windows | `%LOCALAPPDATA%\thewholebit\accounts.json` |

`THEWHOLEBIT_DATA_DIR` overrides the folder on every platform, and
`XDG_DATA_HOME` is honoured when set. The CLI flag `--data-dir PATH` sets
`THEWHOLEBIT_DATA_DIR` for that run.

The file is written atomically with mode `0600` (owner read/write only); its
folder is `0700` where the platform supports POSIX permissions. It contains the
inbox address and, when the provider uses them, the password, bearer token or
session token.

The encrypted password vault is stored as `vault.json` in the same folder, also
with mode `0600`. It contains a scrypt salt and KDF settings plus one
AES-256-GCM-encrypted blob; usernames, labels and passwords are never written
in plaintext. A separate recovery block wraps the same encryption key under a
key derived from the one-time recovery code, so the recovery code itself is not
stored. The master password is held only in the running server's memory while
the vault is unlocked.

Messages themselves are **not** stored locally; they are fetched from the
provider on demand, so the inbox stays in sync. The QR scan history is stored in
the browser's `localStorage`. ZipIt keeps queued files and opened archives in
memory only; they disappear when the page is reloaded, and extracted copies go
wherever you choose on disk.

## Tests

```bash
cd /path/to/thewholebit
python3 -m unittest discover -s tests -v
```

The tests use fake HTTP transports, temporary directories and a local ephemeral
web server, so they do not touch the mail network or your real saved inboxes.
QR tests are skipped automatically if `qrcode` is not installed, and vault
encryption tests are skipped if `cryptography` is not installed.

## Optional install

To get a `thewholebit` command on your PATH:

```bash
python3 -m pip install -e .
thewholebit new
```

The app needs no build step. `pip install -e .` installs `qrcode` and
`cryptography`; add the `png` extra (`pip install -e ".[png]"`) if you also
want PNG/JPEG output and logo embedding.

## How it works

Each provider is adapted to the same small client interface:

- **mail.tm**: `GET /domains` picks a public domain, `POST /accounts` registers
  the address, `POST /token` gets a bearer token, and `/messages` endpoints list,
  read and delete mail.
- **Catchmail**: `/api/v1/mailbox` lists messages for an address and
  `/api/v1/message/{id}` reads or deletes them, with the mailbox address as a
  query parameter.
- **GrabMail**: `/api/v1/domains` supplies the public domain list;
  `/api/v1/mailbox` and `/api/v1/message/{id}` list, read and delete mail.
- **Guerrilla Mail**: the action endpoint (`ajax.php`) uses
  `get_email_address`, `set_email_user`, `check_email`, `fetch_email`,
  `del_email` and `forget_me` with a persisted session token.

Requests are throttled, rate-limit replies are retried where documented, and
expired mail.tm tokens are refreshed automatically. Guerrilla Mail sessions are
reclaimed with `set_email_user` when the saved address no longer matches the
server's session.

## Troubleshooting

- **"No inbox yet"** - run `python3 -m thewholebit new`, or create one in the UI.
- **"That address is already taken"** - choose a different `--name`, or leave it
  blank for a random address (mail.tm only).
- **"Rate limiting"** - wait a few seconds. mail.tm allows 8 requests/second;
  Catchmail's anonymous limit is 1 request/second; GrabMail allows 60 requests
  per minute and one read/second per address.
- **Guerrilla Mail address changed or expired** - the service keeps addresses
  for about an hour. Create a new inbox, or let the app reclaim the saved name
  with `set_email_user` on the next request.
- **QR commands say python-qrcode is missing** - run
  `python3 -m pip install --user -r requirements.txt`. The mail commands work
  without it.
- **`python3` is not recognised on Windows** - use `py` or `python` instead,
  for example `py -m thewholebit ui`.
- **Terminal QR looks garbled** - use Windows Terminal or a UTF-8 capable
  terminal. The CLI switches stdout to UTF-8 and falls back to `#` blocks when
  the console cannot draw `█`.
- **Port already in use** - `python3 -m thewholebit ui --port 8766`. The demo
  script picks a nearby free port automatically.
- **Web UI unreachable from another device** - it only listens on localhost by
  default. Only use `--host 0.0.0.0` on a trusted network; there is no login.
- **Messages disappeared** - disposable inboxes are temporary by design and
  each provider has its own retention window.

## Limitations and fair use

- Temporary inboxes are **not private or secure**. Never use one for password
  resets, banking, or anything sensitive.
- Catchmail and GrabMail public mailboxes are readable by anyone who knows the
  address. GrabMail keeps messages for five days; Catchmail and Guerrilla Mail
  apply their own shorter retention.
- Providers may rate-limit or remove accounts. Catchmail and GrabMail have no
  account to delete, so **Delete inbox** only forgets the address locally for
  those services.
- Guerrilla Mail addresses and sessions are short-lived, and every new address
  receives a welcome message.
- This is a local convenience tool, not a mail server: it cannot receive mail
  for your own domain.
- ZipIt handles ZIP, TAR, TAR.GZ, GZ, JAR, WAR and 7Z archives. RAR, CAB and
  AES-encrypted ZIP/7Z files are outside its scope, and very large archives are
  limited by browser memory (the open dialog rejects files over 512 MB).

## License

Released under the MIT License. Copyright (c) 2026 semiidayoimnida.
See [LICENSE](LICENSE) for the full text.

