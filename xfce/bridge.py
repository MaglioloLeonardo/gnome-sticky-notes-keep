"""Adapter for the original Keep bridge. Tokens only pass over an anonymous pipe."""

import argparse
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.umask(0o077)
ROOT = Path(__file__).resolve().parent
BASE = Path.home() / ".local/share/sticky-notes-keep"
ENV = BASE / "xfce-venv"
PYTHON = ENV / "bin/python"
KIT = ROOT / "kit"


def prepare():
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    check = """import gpsoauth,gkeepapi,importlib.metadata as m
assert m.version("gpsoauth")=="3.0.1" and m.version("gkeepapi")=="0.17.1"
"""

    def ready():
        return (
            PYTHON.is_file()
            and subprocess.run([str(PYTHON), "-I", "-c", check], capture_output=True).returncode
            == 0
        )

    if not ready():
        subprocess.run(
            ["/usr/bin/python3", "-I", "-m", "venv", "--without-pip", str(ENV)],
            check=True,
            capture_output=True,
        )
        for py in [Path("/usr/bin/python3"), Path.home() / "anaconda3/bin/python3"]:
            if not py.is_file():
                continue
            pip = [str(py), "-I", "-m", "pip", "--isolated", "--python", str(PYTHON)]
            if subprocess.run(pip + ["--version"], capture_output=True).returncode == 0:
                subprocess.run(
                    pip
                    + [
                        "install",
                        "--disable-pip-version-check",
                        "--no-input",
                        "--only-binary=:all:",
                        "--retries",
                        "2",
                        "--timeout",
                        "15",
                        "-r",
                        str(KIT / "keep/requirements.txt"),
                    ],
                    check=True,
                    capture_output=True,
                )
                break
        if not ready():
            raise RuntimeError("dependencies")
    return {"ready": True}


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def run(mode):
    if mode == "prepare":
        return prepare()
    spec = importlib.util.spec_from_file_location("sync", KIT / "keep/sync.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    if mode == "login":
        auth = json.load(sys.stdin)
        if not sync.CRED.exists() and sync.STATE.is_file():
            return {"error": "account"}
        if sync.CRED.exists() and sync.load_credentials()[0].casefold() != auth["email"].casefold():
            return {"error": "account"}
        args = argparse.Namespace(
            file=None, email=auth["email"], oauth_token=auth["oauth_token"], master_token=None
        )
        return {"ok": sync.cmd_login(args) == 0}
    if mode != "sync" or not sync.CRED.exists():
        return {"error": "auth"}
    # The Qt process owns notes.json. Return updates to its event loop instead
    # of stopping GNOME Shell or replacing a live file from a second process.
    pairs = json.loads(sync.STATE.read_text()).get("pairs", {}) if sync.STATE.exists() else {}
    read_store = sync.read_store

    def populated():
        data = read_store()
        # A first empty sheet is a placeholder, never a new remote note.
        data["notes"] = [
            n for n in data["notes"] if n.get("text", "").strip() or str(n["id"]) in pairs
        ]
        return data

    sync.read_store = populated
    answer = {"texts": {}, "remove": []}

    def apply(texts, remove):
        answer.update(texts=texts, remove=sorted(remove))

    sync.apply_local_changes = apply
    sync.write_state = lambda state: atomic_json(sync.STATE, state)
    offline = []
    sync.warn = lambda s: offline.append(s) if "network unreachable" in s else None
    if sync.cmd_sync(argparse.Namespace(dry_run=False)):
        return {"error": "auth" if sync.AUTH_FAILED.exists() else "sync"}
    if offline:
        return {"error": "network"}
    return answer


if __name__ == "__main__":
    mode = sys.argv[1]
    try:
        # Never put login output or contents of notes in desktop logs.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            answer = run(mode)
    except (Exception, SystemExit):
        answer = {"error": mode}
    print(json.dumps(answer))
