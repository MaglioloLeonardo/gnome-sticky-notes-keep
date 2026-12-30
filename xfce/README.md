# Note Keep for XFCE

Note Keep uses the Sticky Notes v10 design by johanan. This Qt edition shares
the GNOME note format, Keep bridge and backup tool. It is licensed under
GPL-2.0-or-later.

## Install on XFCE with X11

On Debian or Ubuntu, install the packages listed in the [main guide](../README.md#xfce--x11).
Run `bash install.sh --xfce` in the repository. To upgrade from an earlier
version, first right-click a note and choose **Save and quit**. The installer
keeps your local notes and Google Keep login. You can change launch at login
in **Settings → Session and Startup → Application Autostart**.

## Update from GitHub

Right-click the panel icon or any note and choose **Check for updates…**.
Note Keep downloads the latest commit on the public
[main branch](https://github.com/MaglioloLeonardo/gnome-sticky-notes-keep/tree/main).
You do not need Git or a GitHub token. The check compares the files used by
the XFCE edition, so it also finds fixes with the same version number.
Choose **Update and restart** to install that exact commit, or **Cancel** to
keep the current version. If a backup or sync is running, let it finish and
check again. The app saves your notes before restarting.

The updater stages program files separately, checks that they load, and
keeps the previous program directory in `~/.local/share/.sticky-notes-xfce.previous/`.
It restores that copy if replacing the program or starting the interpreter
fails. If GitHub is unreachable, keep working offline and try again later.

## Use your notes

- Drag the top strip to move a note. Drag the bottom-right corner to resize it.
  Independent X11 pointers can move or resize different notes simultaneously.
  The first pointer to grab a note keeps control until it releases the note.
- Manual resizing fixes the height. Right-click and choose **Restore automatic
  height** to fit the note to its contents again.
- Click the text to show the formatting toolbar. Press **Esc** to hide it.
  Use the arrows to scroll through the tools on narrow notes.
- Press **Ctrl+N** for a new note. Use **Tab** and **Shift+Tab** to indent
  or outdent lists.
- Right-click to change the color, duplicate, lock or delete a note, manage
  Keep or open Trash. Click the panel icon to show or hide your notes.
- **Send to Obsidian** exports Markdown to the configured Obsidian folder
  or to `~/ObsidianVaults/notes` by default.

Note Keep saves automatically and backs up on launch and every 15 minutes.
Global shortcuts, GNOME Shell preferences and per-monitor layouts are
specific to GNOME. Run one edition at a time to avoid conflicting edits.

## Version history

Right-click a note and choose **Version history…** or press **Ctrl+Shift+H**.
Select a date on the left to preview that version. Choose **Restore this
version…** and confirm with **Restore**. To keep the note as it is, click
**Close**. Unlock a locked note before restoring it.

The app records the starting contents of existing notes. Every two minutes
while the app is open, it saves a new version only if text, formatting,
font size or color has changed. Moving and resizing a window do not add
versions. Each note has its own limit of **120 versions**. A new version
replaces the oldest one when the limit is reached.

A restore first saves any edits made since the last check. It keeps the
note's position and window settings. History stays on this computer. If
the note is linked to Keep, its restored text syncs like any other edit.
History stays available when you recover a note from Trash. Permanently
deleting the note or letting it fall out of Trash removes its history.

## Trash

Right-click the panel icon and select **Trash**. The number beside it shows
how many notes you can recover. You can also right-click a note or press
**Ctrl+Shift+T** while editing.

Trash shows the last 50 deleted notes, newest first. Search their contents,
read a preview and double-click to restore a note. **Restore all** recovers
the entire list. Deletion dates are available for notes deleted in version
1.1.0 or later.

**Delete** and **Empty Trash** ask for confirmation. They affect only the
local Trash. Google Keep Trash and backups stay intact. If sync is enabled,
restored notes sync to Keep again.

## Optional Google Keep sync

On first launch, setup downloads libraries from PyPI. To retry, right-click
a note and select **Google Keep**. Follow the instructions in the local
sign-in dialog. Only enter the requested values there. Keep them private
and clear any copied value from your clipboard history.

The sign-in method is unofficial. The
[gkeepapi documentation](https://gkeepapi.readthedocs.io/en/latest/#authenticating)
explains the broad access granted by the long-lived token. The app stores
it as plain text in a file private to your user account. The library may also
cache existing Keep notes. You can [manage your Google sessions](https://myaccount.google.com/device-activity).
The session may appear as an Android device.

Notes created here sync with the Desktop label. Existing Keep notes stay
outside this interface. Changes and deletions sync both ways for linked
notes. The app checks Keep every 30 seconds and sends edits after a short
pause.

## Files

- `~/.local/share/sticky-notes/notes.json` holds your notes and Trash.
- `~/.local/share/sticky-notes/versions.sqlite3` holds local version history.
- `~/.local/share/sticky-notes-backup/` is the default backup location.
- `~/.local/share/sticky-notes-keep/` holds private libraries, credentials and cache.
- `~/.local/share/sticky-notes-xfce/` contains the program.
- `~/.config/autostart/it.stickynotes.Keep.desktop` controls launch at login.
