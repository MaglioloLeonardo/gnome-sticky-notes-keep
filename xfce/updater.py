"""Install Note Keep for XFCE from a local bundle or one pinned GitHub commit."""

import fcntl
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

APP = Path.home() / ".local/share/sticky-notes-xfce"
REPO = "MaglioloLeonardo/gnome-sticky-notes-keep"
MAX_DOWNLOAD = 8 * 1024 * 1024
MAX_FILE = 1024 * 1024
# Only ship runtime files. Never unpack arbitrary paths from the repository.
FILES = {
    name: "xfce/" + name
    for name in (
        "revision",
        "notes.py",
        "sheet.py",
        "drag.py",
        "trash.py",
        "bridge.py",
        "updater.py",
        "updates_ui.py",
        "start.py",
        "note.svg",
        "README.md",
    )
}
FILES.update(
    {
        "kit/" + name: name
        for name in (
            "bin/sticky-notes-backup",
            "bin/sticky-notes-configure",
            "keep/sync.py",
            "keep/requirements.txt",
            "LICENSE",
        )
    }
)


def version(revision):
    match = re.fullmatch(r"gnome-sticky-notes-keep / XFCE (\d+)\.(\d+)\.(\d+)", revision.strip())
    if not match:
        raise ValueError("Invalid Note Keep version.")
    return tuple(map(int, match.groups()))


def local_files(here):
    if (here / "kit").is_dir():
        return {name: (here / name).read_bytes() for name in FILES}
    return {name: (here.parent / path).read_bytes() for name, path in FILES.items()}


def get(url, limit):
    request = urllib.request.Request(url, headers={"User-Agent": "Note-Keep-XFCE"})
    with urllib.request.urlopen(request, timeout=12) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected GitHub redirect.")
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Unexpected download size.")
    return data


def download():
    # The subprocess sends the commit ID and archive together over a private pipe.
    info = json.loads(get(f"https://api.github.com/repos/{REPO}/commits/main", 2_000_000))
    sha = info["sha"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid GitHub commit.")
    return sha.encode("ascii") + get(f"https://codeload.github.com/{REPO}/zip/{sha}", MAX_DOWNLOAD)


def unpack(payload):
    sha = payload[:40].decode("ascii")
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Missing GitHub commit.")
    prefix = f"{REPO.split('/')[1]}-{sha}/"
    files = {}
    with zipfile.ZipFile(io.BytesIO(payload[40:])) as archive:
        paths = archive.namelist()
        for name, path in FILES.items():
            entry = prefix + path
            if paths.count(entry) != 1:
                raise ValueError("Missing or duplicate file in the update.")
            item = archive.getinfo(entry)
            kind = stat.S_IFMT(item.external_attr >> 16)
            if kind not in (0, stat.S_IFREG) or not 0 < item.file_size <= MAX_FILE:
                raise ValueError("Invalid file in the update.")
            files[name] = archive.read(item)
    validate(files)
    return sha, files


def validate(files):
    version(files["revision"].decode("ascii"))
    for name in FILES:
        if name.endswith(".py") or name == "kit/bin/sticky-notes-configure":
            compile(files[name], name, "exec", dont_inherit=True)


def matches(files):
    return all(
        (APP / name).is_file() and (APP / name).read_bytes() == data for name, data in files.items()
    )


def check_target(files):
    target = version(files["revision"].decode("ascii"))
    if APP.is_symlink() or (
        APP.exists() and not (APP / "installed").is_file() and any(APP.iterdir())
    ):
        raise RuntimeError(f"The folder {APP} is already in use.")
    if (APP / "installed").is_file():
        try:
            current = version((APP / "installed").read_text())
        except ValueError:
            return  # Early development installations used a non-version marker.
        if current > target:
            raise ValueError("The installed version is newer. Downgrades are disabled.")


def install(files, commit=None, finish=None):
    """Stage on the same filesystem and roll back if activation or restart fails."""
    validate(files)
    APP.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (APP.parent / ".sticky-notes-xfce.install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_target(files)
        stage = Path(tempfile.mkdtemp(dir=APP.parent, prefix=".note-keep-"))
        try:
            for name in FILES:
                target = stage / name
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                target.write_bytes(files[name])
                target.chmod(0o700 if name.startswith("kit/bin/") else 0o600)
            (stage / "installed").write_bytes(files["revision"])
            if commit:
                (stage / "installed-commit").write_text(commit + "\n")
            # Import only after approval. Detect missing modules before replacing the app.
            result = subprocess.run(
                [
                    "/usr/bin/python3",
                    "-I",
                    "-B",
                    "-c",
                    "import sys; sys.path.insert(0,sys.argv[1]); import notes, start",
                    str(stage),
                ],
                env=dict(os.environ, HOME=str(stage), QT_QPA_PLATFORM="offscreen"),
                capture_output=True,
                timeout=8,
            )
            if result.returncode:
                raise RuntimeError("The new version could not load its dependencies.")
            previous = APP.with_name(".sticky-notes-xfce.previous")
            had_app = APP.exists()
            if had_app:
                if previous.exists():
                    if previous.is_symlink() or not (previous / "installed").is_file():
                        raise RuntimeError("The backup folder is already in use.")
                    shutil.rmtree(previous)
                os.replace(APP, previous)
            try:
                os.replace(stage, APP)
                if finish:
                    finish()
            except Exception:
                if APP.exists():
                    os.replace(APP, stage)
                if had_app:
                    os.replace(previous, APP)
                raise
        finally:
            if stage.exists():
                shutil.rmtree(stage)


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(download())
    except urllib.error.HTTPError as error:
        sys.exit(f"GitHub returned HTTP {error.code}. Please try again later.")
    except OSError:
        sys.exit("Could not reach GitHub. Check your connection and try again.")
    except Exception:
        sys.exit("GitHub sent an incomplete or invalid response. Please try again.")
