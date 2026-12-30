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
# Local launchers carry the kit alongside the entry point. In a checkout
# the unmodified GNOME kit lives one level above xfce/.
KIT = HERE / "kit" if (HERE / "kit").is_dir() else HERE.parent
HOME = Path.home()
APP = HOME / ".local/share/sticky-notes-xfce"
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
Comment=Note adesive con salvataggio locale e sincronizzazione Google Keep facoltativa
Exec=/usr/bin/python3 -I "{APP}/notes.py"{arg}
Icon={APP}/note.svg
Terminal=false
StartupNotify=false
Categories=Office;
"""
    if not auto:
        data += f"""Actions=Trash;

[Desktop Action Trash]
Name=Cestino delle note
Icon=user-trash
Exec=/usr/bin/python3 -I "{APP}/notes.py" --trash
"""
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


def install():
    marker = APP / "installed"
    revision = (HERE / "revision").read_text()
    if (
        marker.is_file()
        and marker.read_text() == revision
        and (APP / "notes.py").is_file()
        and (APP / "sheet.py").is_file()
        and (APP / "drag.py").is_file()
        and (APP / "trash.py").is_file()
    ):
        return
    if APP.is_symlink() or APP.exists() and not (APP / "revision").exists() and list(APP.iterdir()):
        raise RuntimeError(f"La cartella {APP} è già in uso.")
    while running():
        message = "Fai clic destro su una nota e scegli «Esci e salva». Se hai il menu •••, usa quello. Poi premi OK per aggiornare."
        if (
            not shutil.which("zenity")
            or subprocess.run(
                ["zenity", "--question", "--title=Aggiorna Note Keep", "--text=" + message]
            ).returncode
        ):
            raise SystemExit(message)
    APP.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Copy only the files needed at run time, never an entire user checkout.
    files = {
        f: HERE / f
        for f in (
            "revision",
            "notes.py",
            "sheet.py",
            "drag.py",
            "trash.py",
            "bridge.py",
            "note.svg",
            "LEGGIMI.md",
        )
    }
    for name in (
        "bin/sticky-notes-backup",
        "bin/sticky-notes-configure",
        "keep/sync.py",
        "keep/requirements.txt",
        "LICENSE",
    ):
        files["kit/" + name] = KIT / name
    for name, src in files.items():
        dest = APP / name
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=dest.parent, delete=False) as out:
            out.write(src.read_bytes())
            if name.startswith("kit/bin/"):
                os.fchmod(out.fileno(), 0o700)
        os.replace(out.name, dest)
    write_entry(MENU, False)
    if not START.exists():
        write_entry(START, True)
    marker.write_text(revision)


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
        msg = "Installazione incompleta. " + str(exc)
        print(msg, file=sys.stderr)
        if shutil.which("zenity") and os.environ.get("DISPLAY"):
            subprocess.run(
                ["zenity", "--error", "--title=Note Keep", "--no-markup", "--text=" + msg]
            )
        sys.exit(1)
