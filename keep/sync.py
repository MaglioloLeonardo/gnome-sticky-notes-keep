#!/usr/bin/env python3
"""Two-way mirror between the desktop sticky notes and Google Keep.

OWNERSHIP RULE, single and strict: the mirror covers ONLY the Keep notes this
tool created from a desktop sticky note. Each pair is recorded in state.json by
identifier.

Consequences, all intended:
  - a note you create inside Keep will NEVER appear on the desktop
  - a note you create inside Keep is not read, changed or deleted
  - the label in Keep is only a handy visual filter: adding it by hand to
    another note does not bring that note into the mirror

What is mirrored for paired notes: text and existence (delete the sticky note
and the Keep note goes to the trash; trash the Keep note and the sticky note
disappears). NOT the position: Keep has no such concept, and here positions are
per monitor configuration.

  sticky-notes-keep login --file config.json   (see config.example.json)
  sticky-notes-keep login --email you@mail --oauth-token oauth2_4/...
  sticky-notes-keep sync [--dry-run]
  sticky-notes-keep status

Conflicts: if the same note changed on both sides between two syncs the desktop
wins, and the Keep version is saved in conflicts/ instead of being thrown away.
"""

import argparse
import datetime
import json
import os
import pathlib
import secrets
import subprocess
import sys
import time

BASE = pathlib.Path.home() / '.local/share/sticky-notes-keep'
STORE = pathlib.Path.home() / '.local/share/sticky-notes/notes.json'
CRED = BASE / 'credentials.json'
STATE = BASE / 'state.json'
CONFLICTS = BASE / 'conflicts'
CONFIG = pathlib.Path.home() / '.config/sticky-notes-kit/config.json'
AUTH_FAILED = BASE / 'auth-expired.txt'
UUID = 'sticky-notes@johanan.in'


def setting(section, field, default=None):
    """Reads a value saved by sticky-notes-configure."""
    try:
        return json.loads(CONFIG.read_text())[section][field] or default
    except (OSError, ValueError, KeyError, TypeError):
        return default


LABEL = os.environ.get('STICKY_KEEP_LABEL') or setting('keep', 'label', 'Desktop')

GREEN, YELLOW, RED, OFF = '\033[32m', '\033[33m', '\033[31m', '\033[0m'


def info(msg):
    print(f'  {msg}')


def warn(msg):
    print(f'  {YELLOW}…{OFF} {msg}')


def err(msg):
    print(f'  {RED}✗{OFF} {msg}', file=sys.stderr)


# --------------------------------------------------------------------------- #
# credentials

def save_credentials(email, master_token):
    BASE.mkdir(parents=True, exist_ok=True)
    # Created with mode 600: never readable by others, not even briefly.
    tmp = CRED.with_name(CRED.name + '.tmp')
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'email': email, 'master_token': master_token}, f, indent=2)
    tmp.replace(CRED)


def default_email():
    return setting('google', 'email')


def load_credentials(required=True):
    if not CRED.is_file():
        if required:
            sys.exit('No credentials. Run this first: '
                     'sticky-notes-keep login --email you@mail --oauth-token oauth2_4/...')
        return None
    data = json.loads(CRED.read_text())
    return data['email'], data['master_token']


def cmd_login(args):
    import gpsoauth

    if args.file:
        google = json.loads(pathlib.Path(args.file).read_text()).get('google', {})

        def field(name):
            value = (google.get(name) or '').strip()
            placeholder = 'PASTE_COOKIE_HERE' in value or value.endswith('@example.com')
            return None if placeholder else value or None

        args.email = field('email') or args.email
        args.master_token = field('master_token')
        args.oauth_token = field('oauth_token')
        if not (args.master_token or args.oauth_token):
            err(f'no Google token in {args.file}')
            return 1
    if not args.email:
        err('missing email address (google.email in the file, or --email)')
        return 1

    if args.master_token:
        token = args.master_token
    else:
        info('exchanging the OAuth token for a master token...')
        res = gpsoauth.exchange_token(args.email, args.oauth_token, secrets.token_hex(8))
        token = res.get('Token')
        if not token:
            err(f'exchange refused by Google: {res.get("Error", res)}')
            return 1

    import gkeepapi
    keep = gkeepapi.Keep()
    info('checking the token against Keep...')
    keep.authenticate(args.email, token, sync=True)
    save_credentials(args.email, token)
    AUTH_FAILED.unlink(missing_ok=True)
    print(f'{GREEN}✓{OFF} signed in as {args.email} '
          f'({len(list(keep.all()))} notes in your Keep, none of which will be touched)')
    print(f'  master token in {CRED} (mode 600)')
    print('  From now on the mirror covers only the notes that start as sticky notes.')
    return 0


# --------------------------------------------------------------------------- #
# local store

def read_store():
    if not STORE.is_file():
        sys.exit(f'no store in {STORE}')
    return json.loads(STORE.read_text())


def apply_local_changes(texts, removals):
    """Applies ONLY the decided changes, on a freshly read store.

    Writing back the store read at the start of the round would revert whatever
    you moved or typed while Keep was being called. So: disable the extension
    (which makes it save), READ the file AGAIN, apply by identifier only the
    changed texts and the removed notes, write, enable. Positions, sizes, colors
    and new notes stay as they really are.
    """
    ran = subprocess.run(['gnome-extensions', 'disable', UUID], capture_output=True, text=True)
    was_on = ran.returncode == 0
    if was_on:
        time.sleep(1.2)

    fresh = read_store()   # after the flush, so it is up to date
    for note in fresh.get('notes', []):
        key = str(note['id'])
        if key in texts:
            text, spans, sizes = texts[key]
            note['spans'] = spans
            note['sizes'] = sizes
            note['text'] = text
    if removals:
        fresh['notes'] = [n for n in fresh.get('notes', [])
                           if str(n['id']) not in removals]
    STORE.write_text(json.dumps(fresh, indent=2) + '\n')

    if was_on:
        subprocess.run(['gnome-extensions', 'enable', UUID], capture_output=True)
        info('extension reloaded to reread the store')
    else:
        warn('extension not active: store updated, it will be read on the next start')


# state

def read_state():
    if STATE.is_file():
        try:
            return json.loads(STATE.read_text())
        except json.JSONDecodeError:
            warn('unreadable state, starting over')
    return {'pairs': {}, 'keep': None}


def write_state(state):
    BASE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + '\n')


def save_conflict(local_id, keep_text):
    CONFLICTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    path = CONFLICTS / f'note-{local_id}-keep-{stamp}.txt'
    path.write_text(keep_text)
    return path


def remap_spans(spans, old, new):
    """Moves the style spans after a text change.

    Sticky notes keep bold, italic, underline, strikethrough and sizes as offset
    ranges ({start, end, style}), which point to the wrong place once the text
    changes. This finds the common prefix and suffix and shifts the offsets
    accordingly, so formatting outside the edited part survives. Offsets are in
    code points, as in the extension.
    """
    if not spans:
        return []
    if old == new:
        return [dict(i) for i in spans]

    v, n = list(old), list(new)
    shortest = min(len(v), len(n))
    pre = 0
    while pre < shortest and v[pre] == n[pre]:
        pre += 1
    suf = 0
    while suf < shortest - pre and v[len(v) - 1 - suf] == n[len(n) - 1 - suf]:
        suf += 1

    tail_start = len(v) - suf        # where the unchanged tail begins, in the old text
    delta = len(n) - len(v)

    def shift(off):
        # The unchanged tail must be checked BEFORE the head: when text is
        # inserted at the start the common prefix is empty and all the old text
        # is tail, so an offset of 0 has to move.
        if off >= tail_start:
            return off + delta
        if off <= pre:
            return off
        return pre                    # it fell inside the rewritten part

    out = []
    for i in spans:
        start, end = shift(i.get('start', 0)), shift(i.get('end', 0))
        start = max(0, min(start, len(n)))
        end = max(0, min(end, len(n)))
        if end > start:
            moved = dict(i)
            moved['start'], moved['end'] = start, end
            out.append(moved)
    return out


def keep_text_of(node):
    """Keep has a title plus text, sticky notes only text: join them."""
    title = (node.title or '').strip()
    text = node.text or ''
    return f'{title}\n{text}'.strip() if title else text


# --------------------------------------------------------------------------- #
# sync

def cmd_sync(args):
    import gkeepapi

    creds = load_credentials(required=False)
    if creds is None:
        print('Keep mirror not configured: skipping (run sticky-notes-configure to turn it on)')
        return 0
    email, token = creds

    state = read_state()
    store = read_store()
    notes = {str(n['id']): n for n in store.get('notes', [])}
    pairs = state.get('pairs', {})

    keep = gkeepapi.Keep()
    try:
        keep.authenticate(email, token, state=state.get('keep'), sync=True)
    except Exception as exc:
        # A network failure is not an expired token. Mixing them up would send
        # the user to redo a sign-in that is perfectly valid.
        transient = any(word in type(exc).__name__ for word in
                          ('Connection', 'Timeout', 'SSL', 'Proxy', 'DNS'))
        if transient:
            warn(f'network unreachable ({type(exc).__name__}): retrying on the next round')
            return 0
        AUTH_FAILED.write_text(
            f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n{type(exc).__name__}: {exc}\n\n'
            'The master token is no longer valid (Google password changed, device\n'
            'revoked, or a change on the Google side). To renew it:\n'
            '  1. open https://accounts.google.com/EmbeddedSetup in a private window\n'
            '  2. sign in, then copy the oauth_token cookie (starts with oauth2_4/)\n'
            '  3. sticky-notes-keep login --oauth-token oauth2_4/...\n')
        err(f'sign-in refused: {type(exc).__name__}. Details and fix in {AUTH_FAILED}')
        return 1
    AUTH_FAILED.unlink(missing_ok=True)

    up = down = created = removed_here = removed_there = 0
    texts_to_apply, to_remove = {}, set()
    conflicts = []
    local_dirty = False

    # --- existing pairs: the ONLY Keep notes we look at ---------- #
    for local_id in list(pairs):
        pair = pairs[local_id]
        note = notes.get(local_id)
        try:
            node = keep.get(pair['keep_id'])
        except Exception:
            node = None
        if node is not None and (node.trashed or node.deleted):
            node = None

        last = pair.get('text', '')

        if note is not None and node is not None:
            local_text = note.get('text', '')
            remote_text = keep_text_of(node)
            if local_text == remote_text:
                pair['text'] = local_text
                continue
            local_changed = local_text != last
            remote_changed = remote_text != last
            if local_changed and remote_changed:
                conflicts.append((local_id, save_conflict(local_id, remote_text)))
            if local_changed:
                node.text = local_text
                node.title = ''
                pair['text'] = local_text
                up += 1
            else:
                texts_to_apply[local_id] = (
                    remote_text,
                    remap_spans(note.get('spans', []),
                                       note.get('text', ''), remote_text),
                    remap_spans(note.get('sizes', []),
                                       note.get('text', ''), remote_text))
                pair['text'] = remote_text
                local_dirty = True
                down += 1

        elif note is None and node is not None:
            node.trash()
            del pairs[local_id]
            removed_there += 1

        elif note is not None and node is None:
            to_remove.add(local_id)
            notes.pop(local_id, None)
            del pairs[local_id]
            local_dirty = True
            removed_here += 1

        else:
            del pairs[local_id]

    # --- new sticky notes: they become Keep notes ------------------------------- #
    label = None
    for local_id, note in notes.items():
        if local_id in pairs:
            continue
        if label is None:
            label = keep.findLabel(LABEL, create=True)
        text = note.get('text', '')
        node = keep.createNote('', text)
        node.labels.add(label)
        pairs[local_id] = {'keep_id': node.id, 'text': text}
        created += 1

    # Nothing goes the other way: a note born in Keep never becomes a sticky
    # note. That is the rule, not an oversight.

    if args.dry_run:
        print(f'{YELLOW}dry run, nothing written{OFF}')
    else:
        keep.sync()
        if local_dirty:
            apply_local_changes(texts_to_apply, to_remove)
        state['pairs'] = pairs
        state['keep'] = keep.dump()
        write_state(state)

    summary = [
        (up, 'texts pushed to Keep'),
        (down, 'texts pulled from Keep'),
        (created, 'new sticky notes created in Keep'),
        (removed_there, 'Keep notes trashed because the sticky note is gone'),
        (removed_here, 'sticky notes removed because the Keep note was trashed'),
    ]
    done = [f'{n} {what}' for n, what in summary if n]
    print(f'{GREEN}✓{OFF} ' + ('; '.join(done) if done else 'already in sync'))
    for local_id, path in conflicts:
        warn(f'note {local_id}: changed on both sides, the desktop won. '
             f'Keep version kept in {path}')
    return 0


def cmd_status(args):
    state = read_state()
    pairs = state.get('pairs', {})
    store = read_store() if STORE.is_file() else {'notes': []}
    notes = {str(n['id']): n for n in store.get('notes', [])}
    print('Rule:        only Keep notes that started as a sticky note. The others')
    print('             are neither read nor touched.')
    print(f'Label:       {LABEL} (only a visual filter inside Keep)')
    print(f'Credentials: {"present" if CRED.is_file() else "MISSING"}')
    print(f'Pairs:       {len(pairs)}')
    for local_id, pair in sorted(pairs.items(), key=lambda kv: int(kv[0])):
        text = (notes.get(local_id, {}).get('text') or '').replace('\n', ' ⏎ ')[:38]
        flag = '' if local_id in notes else '   (sticky note missing)'
        print(f'  note {local_id:>3} ↔ {pair["keep_id"][:20]}…  {text}{flag}')
    if CONFLICTS.is_dir():
        files = sorted(CONFLICTS.glob('*.txt'))
        if files:
            print(f'Conflicts:   {len(files)} saved in {CONFLICTS}')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('login', help='sign in to Google Keep')
    p.add_argument('--email', default=default_email(),
                   help='default: the one saved by sticky-notes-configure')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--file', help='JSON file like config.example.json')
    group.add_argument('--oauth-token', help='value of the oauth_token cookie')
    group.add_argument('--master-token', help='a master token you already have')
    p.set_defaults(func=cmd_login)

    p = sub.add_parser('sync', help='sync both ways')
    p.add_argument('--dry-run', action='store_true', help='say what it would do without writing')
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser('status', help='show the paired notes')
    p.set_defaults(func=cmd_status)

    # state.json and conflicts/ hold the text of the notes: user only.
    os.umask(0o077)
    args = parser.parse_args()
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
