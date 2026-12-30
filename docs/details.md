# Technical details

## How it is built

| Piece | What it does |
|---|---|
| **Sticky Notes v10** by johanan | the GNOME extension that draws the notes, from extensions.gnome.org (11599) |
| **Local patches** | fix some behavior and add features; applied by `sticky-notes-patch`, idempotent |
| **systemd user units** | periodic backup, pull from Keep, instant push to Keep, patch watcher |
| **`sync.py` + venv** | the bridge to Keep, on top of `gkeepapi` |

The notes are not windows, they are shell actors. That is why their positions can
persist, which a window cannot do on Wayland: a client may not move itself.

## Patches

### Positions per monitor configuration (`positions/*`, `monitors/*`)

**Original behavior:** on every `monitors-changed` the extension remapped notes to
the screens present **and saved** the result. Unplugging a monitor lost the
original position for good.

**Now** each note keeps a `homes` map keyed by the active monitor configuration:

- you unplug a monitor the note was not on → nothing changes
- you unplug the one it was on → it moves to a visible screen, and if you drag it
  that position counts **only** for that sub-configuration
- you plug everything back in → every note returns to where it was

**The key is the EDID identity**, `vendor~product~serial` of the active monitors,
sorted: the same fields GNOME uses in `~/.config/monitors.xml`. Connector names
get renumbered between boots with the same cables. Geometry does not work either:
work areas change with the dock, and Mutter can reassign offsets.

A reconnection fires several `monitors-changed` signals and the first may report
a layout that is not final, so they are coalesced into one action after 800 ms.
The map keeps the 12 most recent configurations per note.

### Checkboxes (`checkboxes/*`)

Backspace at the start of a checkbox line joins it with the line above instead of
eating the checkbox. Two behaviors are intended: Backspace right after the marker
removes it, and Enter on a checkbox with no text ends the list.

### Tab (`tab/*`)

Tab and Shift+Tab indent and outdent the lines touched by the cursor or the
selection. Enter keeps the level.

### Obsidian (`obsidian/*`)

A ribbon button writes the note as Markdown in `obsidian.folder`, named after its
first line. Sending it again appends to the file instead of overwriting it.

### Extension v8 and older

From v9 on, upstream moved colors to the preferences and fixed Backspace at the end
of the text, so `sticky-notes-patch` skips these:

- `palette/*`: 16 colors regenerated for a minimum ΔE of 20 (it was 4.6), with
  text contrast always above 6:1
- `colors/new-note`: a new note takes the first **free** color, instead of
  counting the existing notes. This has not been ported to newer versions yet, so
  there a new note can repeat a color after a deletion.
- `checkboxes/backspace-at-end`

## Google Keep mirror

### Ownership rule

The mirror covers **only the Keep notes this tool created from a sticky note**.
Each pair is recorded by identifier in `state.json`. A note created inside Keep
never shows up on the desktop and is never changed or deleted by the mirror.
The gkeepapi client may download and cache it during synchronization. The label is
only a visual filter: adding it by hand to another note has no effect.

### What is mirrored

Text and existence, both ways. Delete the sticky note and the Keep note goes to
the trash; trash the Keep note and the sticky note disappears. Position does not
travel, nor do images or Keep's own checkboxes.

If the same note changed on both sides between two syncs the desktop wins, and
the Keep version is saved in `conflicts/`.

### Formatting survives

Sticky notes store bold, italic, underline, strikethrough and sizes as offset
ranges, and Keep is plain text. When a change arrives from Keep, `remap_spans`
finds the common prefix and suffix of the old and new text and shifts the offsets.
Formatting outside the edited part stays intact. If you rewrite the whole note in
Keep, the ranges have nothing left to hold on to and are lost.

### Two directions, two mechanisms

**Desktop → Keep** is instant: a systemd `.path` unit watches `notes.json` and
pushes shortly after each save, with a 2 second wait to coalesce typing.

**Keep → desktop** polls every 30 seconds, because this API has no push
notifications.

The extension does not watch its own file, so a change coming from Keep requires
disabling and enabling it (`gnome-extensions disable`/`enable`). That happens only
when Keep really changed, and it reloads data, not JavaScript code.

### Sign-in

See the README for the steps. The master token does not expire on its own: it stops
working if you change your Google password, revoke the device, or Google
invalidates it. When that happens `sync` writes the date, the error and the steps
to `auth-expired.txt`, and `sticky-notes-check` reports it. Expect a security email
from Google and an Android device in your list: `gpsoauth` presents itself as a
phone being set up.

## Backup

`sticky-notes-backup` runs every 15 minutes and after boot:

- it writes only if the content changed
- it **refuses** to snapshot a corrupt store
- it keeps the 48 most recent snapshots plus one per day for 60 days
- it saves to `backup.folder` (`STICKY_BACKUP_DIR` overrides it)

Snapshots are copies, not a sync of the live file. Choose a folder synced with a
cloud service to have them off the machine too.

`sticky-notes-restore latest` disables the extension, replaces the store and
enables it again. The previous state stays in `notes.json.before-restore`.

## Files

```
~/.local/share/gnome-shell/extensions/sticky-notes@johanan.in/   extension + patches
    *.orig                                                       untouched originals
~/.local/share/sticky-notes/notes.json                           the notes
~/.local/share/sticky-notes-keep/
    venv/                   gkeepapi
    sync.py                 the bridge
    credentials.json        master token, mode 600
    state.json              pairs and Keep cache (contains note text)
    conflicts/              Keep versions saved on conflict
~/.config/sticky-notes-kit/config.json                           settings, mode 600
~/.config/systemd/user/sticky-notes-*                            timers and watchers
~/.local/share/sticky-notes-backup/                              snapshots (default)
~/.local/share/writing-reviewer/                                 reviewer log and reports
```

## Writing reviewer

Separate from the notes, installed with `./install.sh --with-reviewer`.

| Command | What it does |
|---|---|
| `writing-reviewer correct` | correct the selection, copy the result, log the mistakes |
| `writing-reviewer stats [--days N]` | counts and trend, no LLM and no cost |
| `writing-reviewer report [--days N]` | analysis of recurring patterns, saved as Markdown |
| `writing-reviewer engine` | show the configuration and test the engine |

`writing-reviewer-gui` shows the result in a window. To use it from a key, add a
custom shortcut in GNOME Settings (the menu suggests `Super+Alt+R`) that runs
`~/.local/bin/writing-reviewer-gui`. The panel icon needs
`gir1.2-ayatanaappindicator3-0.1`. A report is generated every Monday at 9:00.

Mistakes fall into 13 fixed types, chosen for Italian speakers writing in English.
A fixed list is what makes counts comparable over time. Typos and corrections the
model is not sure about are discarded, and their number is always shown.

Engines, chosen with `reviewer.engine`:

- **`claude`** (default): the `claude` CLI in `-p` mode; log in once with `/login`
- **`api`**: the Anthropic API, with `reviewer.anthropic_api_key` or
  `ANTHROPIC_API_KEY`
- **`ollama`**: a local model at `127.0.0.1:11434`

`log.jsonl` contains the **original and corrected text** of everything you had
reviewed. With the `claude` and `api` engines the text is sent to Anthropic.

## Known limits

- Every code change needs a logout and login.
- An extension update wipes the patches; `sticky-notes-repatch.path` reapplies them
  a few seconds later.
- `gkeepapi` is reverse engineered: a change on Google's side can break the mirror.
  The notes keep working.
- If you rearrange the monitors without changing which ones are connected, the key
  stays the same: notes left off screen are brought back in and saved again.

## Working on the code

- After changing a patch, check that `notes.js` still parses before logging out:
  `gjs -c "import('file://<path>/notes.js').catch(e => print(String(e)))"`. An
  `ImportError` about shell modules is expected; a `SyntaxError` means it is broken.
- Try a clean install on a copy with `STICKY_EXT`:

  ```bash
  D=$(mktemp -d); unzip -oq extension/*.zip -d "$D"
  STICKY_EXT="$D" bin/sticky-notes-patch
  ```

- Patches that **add** lines need a marker (fifth element of the tuple), or they can
  be applied twice.
- `model.js` and `format.js` import nothing from the shell, so they can be tested in
  `gjs`. The position tests extract methods from the installed `notes.js` and run
  them against a fake Mutter backend.
