# GNOME sticky notes, synced with Google Keep

Desktop sticky notes for GNOME/Wayland and [XFCE/X11](#xfce--x11), built on johanan's
[Sticky Notes](https://github.com/johanan-23/gnome-sticky-notes) extension with
local patches and tools around it.

- **Google Keep mirror**, both ways: desktop → Keep within seconds, Keep →
  desktop every 30 seconds. It covers only notes that started as a sticky note.
  Other Keep notes are excluded from the desktop mirror. The client can
  download and cache other Keep notes locally.
- **Positions per monitor configuration**: unplug a screen, plug it back in, and
  every note returns to where it was.
- **Send to Obsidian** with a button on the note.
- **Indentable lists** with Tab and Shift+Tab.
- **Versioned backups** every 15 minutes, restored without logging out.
- **Patches reapplied automatically** when the extension updates.
- **Writing reviewer** (optional): corrects the selected text with an LLM and
  keeps a log of the mistakes you repeat.

Tested on Ubuntu 26.04, GNOME Shell 50, Wayland.

## XFCE / X11

The XFCE edition renders the Sticky Notes v10 design in Qt. It shares the
GNOME note format, Keep bridge and backup command. You can run it on XFCE
without starting GNOME Shell. Run one edition at a time for a given account.

![Two XFCE notes, at rest and with the formatting ribbon open](docs/xfce.png)

On Debian or Ubuntu with XFCE, install the runtime dependencies if needed.

```bash
sudo apt install python3-pyqt5 python3-pyqt5.qtsvg python3-venv python3-pip adwaita-icon-theme zenity
bash install.sh --xfce
```

The installer adds **Note Keep** to your application menu and XFCE autostart.
It uses your normal user account. Right-click the panel icon or any note and
choose **Check for updates…** to check the latest XFCE files on GitHub's
`main` branch. Choose **Update and restart** to install the displayed commit.
No GitHub token is required. Notes, Trash and settings stay in place.
Use `bash install.sh --xfce --install-only` to install without opening windows.
Use `bash install.sh --xfce --without-keep` to launch a local-only session.
On the first normal launch, Keep setup is optional. Right-click a note to
connect later. Keep sync checks every 30 seconds, pushes after edits and runs
only while the application is open. Backups run on launch and every 15 minutes.

- Drag the top strip to move a note. Drag the lower-right corner to resize it.
  On X11, independent XInput2 pointers can move or resize different notes
  concurrently. The first pointer to grab a note keeps it until release.
  Resizing manually fixes its height. Right-click to restore automatic height.
- Click the text to format it. Press Escape to hide the ribbon.
- Right-click for all 16 colors, new notes, duplication, locking, pinning,
  deletion, restore, Keep and backups. Ctrl+N creates a note while focused.
- Right-click a note and choose **Version history…** or press **Ctrl+Shift+H**
  to preview and restore earlier versions. Every two minutes, changed notes
  get a local snapshot. Each note keeps its latest 120 versions. History stays
  on this computer, separate from Google Keep and the 15-minute backups.
- Click the panel icon to show or hide notes. Right-click it and select
  **Trash** to browse the 50 most recently deleted notes, search inside
  them, preview, restore or empty the local bin. Right-clicking a note or
  pressing **Ctrl+Shift+T** while editing opens the same window. Removing
  items from this bin leaves the Google Keep trash and backups alone.
  The desktop application menu also offers a trash action where supported.

XFCE uses desktop windows. Window stacking, workspaces, text rendering and
the system tray depend on your window manager. GNOME Shell preferences,
global shortcuts and monitor profiles are specific to the GNOME edition.
The [XFCE guide](xfce/README.md) includes file locations and login help.

Run the offline checks in isolated profiles with
`/usr/bin/python3 -I xfce/test_xfce.py`, `/usr/bin/python3 -I xfce/test_history.py` and `/usr/bin/python3 -I xfce/test_update.py`.

## GNOME installation

You need `python3` with `venv`, `gjs` and `unzip`.

```bash
cp config.example.json my-config.json    # fill it in, see below
./install.sh --config my-config.json
```

Then **log out and back in**: on Wayland the shell does not hot-reload
extensions.

| Option | Effect |
|---|---|
| `--config FILE` | import the configuration |
| `--without-keep` | no Google Keep mirror |
| `--with-reviewer` | also install the writing reviewer |

## GNOME configuration

You provide your personal data **once**, in a JSON file shaped like
[`config.example.json`](config.example.json):

```bash
sticky-notes-configure my-config.json
```

It is remembered outside the repo, in files with mode 600, and the source file
can then be deleted. Empty fields are ignored, so to change one value you only
need a file with that value. `sticky-notes-configure --show` lists the saved
settings.

| Field | Meaning |
|---|---|
| `google.email` | Google Keep account |
| `google.oauth_token` | single-use cookie, exchanged for a master token |
| `google.master_token` | alternatively, a master token you already have |
| `keep.label` | label added to the notes in Keep |
| `backup.folder` | where snapshots are saved |
| `obsidian.folder` | where notes sent to Obsidian end up |
| `reviewer.engine` | `claude`, `api` or `ollama` |
| `reviewer.text_language` | language you write in |
| `reviewer.native_language` | your mother tongue |
| `reviewer.explanation_language` | language of the advice |
| `reviewer.anthropic_api_key` | only for the `api` engine |

### Getting `oauth_token`

1. Open `https://accounts.google.com/EmbeddedSetup` in a private window and sign in.
2. Click "I agree". The page keeps loading forever: that is normal.
3. Developer tools → Cookies → `accounts.google.com` → copy `oauth_token`.
4. Put it in the JSON and run `sticky-notes-configure` right away: it lasts a few
   minutes and works only once.

> **Warning:** the master token gives broad access to the Google account, not
> just to Keep. Do not share it or put it in a repo. Revoke it at
> <https://myaccount.google.com/device-activity>. `gkeepapi` uses an unofficial
> API that Google can change at any time.

## GNOME commands

| Command | What it does |
|---|---|
| `sticky-notes-configure FILE` | import the configuration |
| `sticky-notes-check` | check the whole installation |
| `sticky-notes-keep sync\|status` | sync now, show the pairs |
| `sticky-notes-backup` | snapshot now |
| `sticky-notes-restore [latest\|name]` | list or restore snapshots |
| `sticky-notes-inspect` | position and monitor of every note |
| `sticky-notes-patch` | reapply the patches |
| `sticky-notes-test-*` | tests; the Keep one uses a fake Keep |

`Ctrl+Super+N` creates a note, `Ctrl+Super+H` shows or hides them all.

## Layout

```
config.example.json   template for the data you provide
install.sh            installer, safe to run again
extension/            original Sticky Notes v10, from extensions.gnome.org
bin/                  commands and patches
keep/                 Google Keep bridge
systemd/              timers and watchers
reviewer/             optional module
xfce/                 XFCE installer, Qt interface and offline tests
docs/details.md       design choices, patches, known limits
```

## License

GPL-2.0-or-later, like the original extension (Copyright © 2026 johanan).
See [LICENSE](LICENSE).
