#!/usr/bin/python3
"""First launch. Install this user's XFCE adapter and register its XDG startup."""
import argparse
import fcntl
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import updater
from updater import APP

HOME = Path.home()
ENGLISH = dict(os.environ, LANGUAGE="en", LC_ALL="C.UTF-8")
COMMENT = "Desktop sticky notes with local backups and optional Google Keep sync"
DESKTOP = "it.stickynotes.Keep.desktop"
START = HOME / ".config/autostart" / DESKTOP
MENU = HOME / ".local/share/applications" / DESKTOP
os.umask(0o077)


def write_entry(path, auto):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    arg = " --autostart" if auto else ""
    data = f"""[Desktop Entry]
Type=Application
Name=Note Keep
Comment={COMMENT}
Exec=/usr/bin/python3 -I "{APP}/notes.py"{arg}
Icon={APP}/note.svg
Terminal=false
StartupNotify=false
Categories=Office;
"""
    if not auto:
        data += f"""Actions=Trash;

[Desktop Action Trash]
Name=Deleted notes
Icon=user-trash
Exec=/usr/bin/python3 -I "{APP}/notes.py" --trash
"""
    elif path.exists():
        # Keep user startup preferences, including a disabled entry.
        current = path.read_text()
        if f'Exec=/usr/bin/python3 -I "{APP}/notes.py" --autostart' not in current:
            return
        data = "".join(
            f"Comment={COMMENT}\n" if line.startswith("Comment=") else line
            for line in current.splitlines(keepends=True)
        )
        if data == current:
            return
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def running():
    lock = HOME / ".local/share/sticky-notes/xfce.lock"
    if not lock.exists():
        return False
    with lock.open("rb") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def register():
    write_entry(MENU, False)
    write_entry(START, True)


def install():
    marker = APP / "installed"
    if marker.is_file():
        try:
            current = updater.version(marker.read_text())
        except ValueError:
            current = ()
        bundled = updater.version((HERE / "revision").read_text())
        # A desktop shortcut can carry a much older installer than the live app.
        # In particular, never undo a GitHub fix with the same version number.
        if current > bundled or (
            current == bundled
            and all((APP / name).is_file() for name in updater.FILES)
            and ((HERE / "kit").is_dir() or updater.matches(updater.local_files(HERE)))
        ):
            return
    while running():
        message = "Right-click a note and choose the last menu item to save and quit. Then click OK to update Note Keep."
        if (
            not shutil.which("zenity")
            or subprocess.run(
                ["zenity", "--question", "--title=Update Note Keep", "--text=" + message],
                env=ENGLISH,
            ).returncode
        ):
            raise SystemExit(message)
    updater.install(updater.local_files(HERE), finish=register)


def main():
    parser = argparse.ArgumentParser(description="Install the XFCE edition for the current user")
    parser.add_argument(
        "--install-only", action="store_true", help="register without opening windows"
    )
    parser.add_argument(
        "--without-keep", action="store_true", help="start locally, skip Google setup"
    )
    parser.add_argument("--trash", action="store_true", help="open the deleted notes")
    opts = parser.parse_args()
    from PyQt5 import QtCore, QtSvg, QtWidgets  # noqa: F401

    first_launch = not (APP / "installed").exists()
    install()
    if opts.install_only:
        return
    args = ["/usr/bin/python3", "-I", str(APP / "notes.py")]
    if opts.without_keep:
        args.append("--without-keep")
    elif first_launch and not opts.trash:
        args.append("--connect-keep")
    if opts.trash:
        args.append("--trash")
    os.execv(args[0], args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        msg = "Installation failed. " + str(exc)
        print(msg, file=sys.stderr)
        if shutil.which("zenity") and os.environ.get("DISPLAY"):
            subprocess.run(
                ["zenity", "--error", "--title=Note Keep", "--no-markup", "--text=" + msg],
                env=ENGLISH,
            )
        sys.exit(1)
