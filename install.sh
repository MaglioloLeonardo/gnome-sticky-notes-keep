#!/usr/bin/env bash
# Installs the sticky notes setup described in README.md.
#
#   ./install.sh --xfce [--install-only] [--without-keep]
#   ./install.sh [--config my-config.json] [--without-keep] [--with-reviewer]
#
# Idempotent: safe to run again, it repairs what is missing and leaves the rest.
set -euo pipefail

KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" == "--xfce" ]]; then
  shift
  exec /usr/bin/python3 -I "$KIT/xfce/start.py" "$@"
fi
UUID="sticky-notes@johanan.in"
EXTDIR="$HOME/.local/share/gnome-shell/extensions/$UUID"
BIN="$HOME/.local/bin"
KEEP="$HOME/.local/share/sticky-notes-keep"
UNITS="$HOME/.config/systemd/user"
WITH_KEEP=1
REVIEWER=0
CONFIG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --without-keep) WITH_KEEP=0 ;;
    --with-reviewer) REVIEWER=1 ;;
    --config) CONFIG="${2:?--config needs a JSON file}"; shift ;;
    *) sed -n '2,6p' "$0"; exit 2 ;;
  esac
  shift
done
[ -z "$CONFIG" ] || [ -f "$CONFIG" ] || { echo "no such file: $CONFIG" >&2; exit 1; }

ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m…\033[0m %s\n' "$1"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$1" >&2; exit 1; }
enable() { systemctl --user enable --now "$1" >/dev/null 2>&1 && ok "$2" || warn "could not enable $1"; }

echo "== 0. Requirements =="
command -v gnome-shell >/dev/null || die "gnome-shell not found: this kit is for GNOME"
SV=$(gnome-shell --version | grep -oE '[0-9]+' | head -1)
case "$SV" in
  50|51) ok "GNOME Shell $SV (supported by the extension)" ;;
  *) warn "GNOME Shell $SV: the extension declares 50 and 51. Going on, but it may not load." ;;
esac
[ "${XDG_SESSION_TYPE:-}" = "wayland" ] && ok "Wayland session" \
  || warn "${XDG_SESSION_TYPE:-unknown} session: the rest works, positions are designed for Wayland"
for c in python3 gjs unzip; do
  command -v "$c" >/dev/null || die "$c not found"
done
ok "python3 $(python3 -V | awk '{print $2}'), gjs, unzip present"

echo "== 1. Extension =="
ZIP=$(ls "$KIT"/extension/*.zip 2>/dev/null | head -1)
if [ -f "$EXTDIR/metadata.json" ] && \
   python3 -c "import json,sys;sys.exit(0 if json.load(open('$EXTDIR/metadata.json'))['version']>=7 else 1)" 2>/dev/null; then
  ok "already installed (v$(python3 -c "import json;print(json.load(open('$EXTDIR/metadata.json'))['version'])"))"
elif [ -n "$ZIP" ]; then
  if command -v gnome-extensions >/dev/null && gnome-extensions install --force "$ZIP" 2>/dev/null; then
    ok "installed from $(basename "$ZIP")"
  else
    mkdir -p "$EXTDIR" && unzip -oq "$ZIP" -d "$EXTDIR"
    ok "unpacked by hand into $EXTDIR"
  fi
else
  die "no zip in $KIT/extension: get it from extensions.gnome.org/extension/11599/sticky-notes/"
fi
if [ ! -f "$EXTDIR/schemas/gschemas.compiled" ] && [ -d "$EXTDIR/schemas" ]; then
  glib-compile-schemas "$EXTDIR/schemas/" && ok "GSettings schema compiled"
fi

echo "== 2. Autostart =="
python3 - "$UUID" <<'PY'
import ast, subprocess, sys
uuid = sys.argv[1]
cur = subprocess.run(['gsettings', 'get', 'org.gnome.shell', 'enabled-extensions'],
                     capture_output=True, text=True, check=True).stdout.strip()
lst = ast.literal_eval(cur) if cur and cur != '@as []' else []
if uuid in lst:
    print('  \033[32m✓\033[0m already in enabled-extensions')
else:
    lst.append(uuid)
    subprocess.run(['gsettings', 'set', 'org.gnome.shell', 'enabled-extensions',
                    '[' + ', '.join(f"'{x}'" for x in lst) + ']'], check=True)
    print('  \033[32m✓\033[0m added to enabled-extensions')
PY
[ "$(gsettings get org.gnome.shell disable-user-extensions)" = "false" ] \
  || warn "disable-user-extensions is true: no extension will load"

echo "== 3. Tools =="
# The first, Italian release watched the extension with its own patches: two
# watchers would fight over the same files.
if [ -f "$UNITS/sticky-notes-ripatcha.path" ]; then
  systemctl --user disable --now sticky-notes-ripatcha.path >/dev/null 2>&1 || true
  ok "patch watcher of the older release turned off"
fi
mkdir -p "$BIN"
install -m755 "$KIT"/bin/* "$BIN/"
ok "$(ls -1 "$KIT"/bin | wc -l) commands in $BIN"
if [ "$REVIEWER" = 1 ]; then
  install -m755 "$KIT"/reviewer/bin/* "$BIN/"
  ok "writing reviewer installed"
fi
case ":$PATH:" in
  *":$BIN:"*) ok "$BIN is in PATH" ;;
  *) warn "$BIN is not in PATH: add it in ~/.profile" ;;
esac

echo "== 4. Patches =="
"$BIN/sticky-notes-patch" || die "patches not applied: read the messages above"
gjs -c "import('file://$EXTDIR/notes.js').catch(e => {
    const s = String(e);
    if (s.includes('SyntaxError')) { printerr('BROKEN SYNTAX: ' + s); imports.system.exit(1); }
})" || die "notes.js is no longer valid after patching: restore it from $EXTDIR/*.orig"
ok "notes.js valid after patching"

echo "== 5. Google Keep mirror =="
if [ "$WITH_KEEP" = 0 ]; then
  warn "skipped (--without-keep)"
else
  mkdir -p "$KEEP"
  install -m644 "$KIT/keep/sync.py" "$KEEP/sync.py"
  # Carry over sign-in and pairs from the first, Italian release.
  [ -f "$KEEP/credentials.json" ] || [ ! -f "$KEEP/credenziali.json" ] || install -m600 "$KEEP/credenziali.json" "$KEEP/credentials.json"
  [ -f "$KEEP/state.json" ] || [ ! -f "$KEEP/stato.json" ] || install -m600 "$KEEP/stato.json" "$KEEP/state.json"
  if [ -x "$KEEP/venv/bin/python" ] && "$KEEP/venv/bin/python" -c 'import gkeepapi' 2>/dev/null; then
    ok "venv ready (gkeepapi $("$KEEP/venv/bin/python" -c 'import gkeepapi;print(gkeepapi.__version__)'))"
  else
    python3 -m venv "$KEEP/venv"
    if "$KEEP/venv/bin/python" -m pip install --quiet -r "$KIT/keep/requirements.txt"; then
      ok "gkeepapi installed in the venv"
    else
      warn "gkeepapi installation failed (network?): the mirror stays off, the rest works"
    fi
  fi
fi
if [ -n "$CONFIG" ]; then
  "$BIN/sticky-notes-configure" "$CONFIG" || warn "configuration incomplete: read the message above"
fi
if [ "$WITH_KEEP" = 1 ]; then
  [ -f "$KEEP/credentials.json" ] && ok "Keep credentials present" \
    || warn "Keep credentials missing: see 'Configuration' in the README"
fi

echo "== 6. Timers and watchers =="
mkdir -p "$UNITS"
install -m644 "$KIT"/systemd/* "$UNITS/"
[ "$REVIEWER" = 0 ] || install -m644 "$KIT"/reviewer/systemd/* "$UNITS/"
systemctl --user daemon-reload
enable sticky-notes-repatch.path "patches reapplied after every update"
enable sticky-notes-backup.timer "backup every 15 minutes"
if [ "$WITH_KEEP" = 1 ]; then
  enable sticky-notes-keep.timer "pull from Keep every 30 seconds"
  enable sticky-notes-keep-push.path "instant push to Keep"
fi
if [ "$REVIEWER" = 1 ]; then
  enable writing-reviewer-report.timer "writing report every Monday"
  enable writing-reviewer-indicator.service "reviewer icon in the panel"
fi
BACKUP="${STICKY_BACKUP_DIR:-$("$BIN/sticky-notes-configure" --get backup.folder '~/.local/share/sticky-notes-backup')}"
mkdir -p "$BACKUP"
ok "snapshots in $BACKUP"

echo
echo "== 7. Check =="
"$BIN/sticky-notes-check" || true

cat <<'END'

== Left to do by hand ==

1. LOG OUT AND BACK IN. On Wayland the shell does not hot-reload extension
   code: until then the notes do not show up and the patches are not active.

2. If you want the Keep mirror and did not use --config:
     cp config.example.json my-config.json   # fill it in
     sticky-notes-configure my-config.json
END
