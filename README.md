# GNOME sticky notes, synced with Google Keep

Desktop sticky notes for GNOME/Wayland, built on johanan's
[Sticky Notes](https://github.com/johanan-23/gnome-sticky-notes) extension with
local patches and tools around it.

- **Google Keep mirror**, both ways: desktop → Keep within seconds, Keep →
  desktop every 30 seconds. It covers only notes that started as a sticky note;
  the rest of your Keep is neither read nor changed.
- **Positions per monitor configuration**: unplug a screen, plug it back in, and
  every note returns to where it was.
- **Send to Obsidian** with a button on the note.
- **Indentable lists** with Tab and Shift+Tab.
- **Versioned backups** every 15 minutes, restored without logging out.
- **Patches reapplied automatically** when the extension updates.
- **Writing reviewer** (optional): corrects the selected text with an LLM and
  keeps a log of the mistakes you repeat.

Tested on Ubuntu 26.04, GNOME Shell 50, Wayland.

## Installation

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

## Configuration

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

## Commands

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
docs/details.md       design choices, patches, known limits
```

## License

GPL-2.0-or-later, like the original extension (Copyright © 2026 johanan).
See [LICENSE](LICENSE).
