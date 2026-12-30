"""Offline GitHub and Qt update tests. Run with /usr/bin/python3 -I xfce/test_update.py."""

import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SHA = "1234567890" * 4


def archive(updater, files, link=False):
    data = io.BytesIO()
    root = f"{updater.REPO.split('/')[1]}-{SHA}/"
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            entry = zipfile.ZipInfo(root + updater.FILES[name])
            if link and name == "notes.py":
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, body)
        z.writestr(root + "../../other", "ignored")
    return data.getvalue()


def expect_error(error, func, *args):
    try:
        func(*args)
    except error:
        return
    raise AssertionError(f"{func.__name__} should have failed")


def main(home):
    os.environ.update(
        HOME=str(home),
        QT_QPA_PLATFORM="offscreen",
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local/share"),
        XDG_CACHE_HOME=str(home / ".cache"),
    )
    from PyQt5 import QtCore as C, QtWidgets as W
    from PyQt5.QtTest import QTest

    app = W.QApplication([])
    app.setQuitOnLastWindowClosed(False)
    install = home / ".local/share/sticky-notes-xfce"
    subprocess.run(["/usr/bin/python3", "-I", str(HERE / "start.py"), "--install-only"], check=True)
    sys.path.insert(0, str(install))
    import notes
    import updater

    assert updater.APP == install
    original = updater.local_files(HERE)
    assert updater.matches(original)
    # Simulate the original desktop bundle, including the installer that will
    # still be used by the shortcut after updating the installed program.
    bundle = home / "bundle"
    for name in original:
        dest = bundle / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(original[name])

    def relaunch():
        subprocess.run(
            ["/usr/bin/python3", "-I", str(bundle / "start.py"), "--install-only"], check=True
        )

    notes.DATA.mkdir()
    notes.KEEP.mkdir()
    state = notes.KEEP / "state.json"
    state.write_text("{}")
    notes.save_store(dict(version=1, next_id=4, notes=[], trash=[dict(id=3, text="Remember me")]))
    preferences = home / ".config/sticky-notes-kit/config.json"
    preferences.parent.mkdir()
    preferences.write_text('{"keep":{"label":"Work"}}')
    notes.START.write_text(notes.START.read_text() + "Hidden=true\n")
    saved = {p: p.read_bytes() for p in (notes.START, state, preferences)}
    manager = notes.Manager(app)
    manager.backup_proc.waitForFinished(3000)
    messages = []
    manager.info = messages.append
    ui = manager.updates
    manager.tray_menu = W.QMenu()
    manager.build_tray()
    note = next(iter(manager.windows.values()))
    for menu in (manager.tray_menu, note.build_menu()):
        actions = [a for a in menu.actions() if a.text() == "Check for updates…"]
        assert len(actions) == 1
    same = SHA.encode() + archive(updater, original)
    ui.offer(same)
    assert "up to date" in messages.pop()
    changed = dict(original)
    changed["sheet.py"] += b"\n# Same-version bug fix\n"
    with patch.object(
        updater, "get", side_effect=[json.dumps({"sha": SHA}), archive(updater, changed)]
    ) as get:
        payload = updater.download()
        assert (
            get.call_args_list[0].args[0]
            == f"https://api.github.com/repos/{updater.REPO}/commits/main"
        )
        assert (
            get.call_args_list[1].args[0] == f"https://codeload.github.com/{updater.REPO}/zip/{SHA}"
        )
    assert updater.unpack(payload) == (SHA, changed)
    expect_error(ValueError, updater.unpack, SHA.encode() + archive(updater, changed, True))
    expect_error(ValueError, updater.unpack, SHA.encode() + archive(updater, {}))
    expect_error(zipfile.BadZipFile, updater.unpack, payload[:-200])
    broken = dict(changed)
    broken["notes.py"] = b"def broken("
    expect_error(SyntaxError, updater.install, broken)
    broken["notes.py"] = b"import missing_dependency_for_testing"
    expect_error(RuntimeError, updater.install, broken)
    assert updater.matches(original)

    # Exercise the actual asynchronous UI with a local subprocess as transport.
    worker = home / "worker.py"
    (home / "reply").write_bytes(same)
    with patch.object(updater, "__file__", str(worker)):
        worker.write_text(
            "import sys, pathlib\nsys.stdout.buffer.write((pathlib.Path.home()/'reply').read_bytes())"
        )
        actions[0].trigger()
        first = ui.process
        assert first and ui.progress.isVisible()
        ui.check()
        assert first is ui.process
        for _ in range(100):
            QTest.qWait(20)
            if ui.process is None:
                break
        assert not ui.process and "up to date" in messages.pop()
        worker.write_text("import time\ntime.sleep(10)")
        ui.check()
        ui.progress.findChild(W.QPushButton).click()
        assert not ui.process and not messages
        ui.check()
        ui.timeout.start(40)
        QTest.qWait(250)
        assert not ui.process and "timed out" in messages.pop()

    def choose(label):
        def click():
            dialog = app.activeModalWidget()
            next(b for b in dialog.buttons() if b.text() == label).click()

        C.QTimer.singleShot(10, click)
        ui.offer(payload)

    def fail_restart():
        assert updater.matches(changed)
        raise OSError("test restart failure")

    with patch.object(ui, "restart", fail_restart):
        choose("Cancel")
        assert updater.matches(original)
        with patch.object(manager, "flush", return_value=False):
            choose("Update and restart")
            assert updater.matches(original)
        expect_error(OSError, choose, "Update and restart")
        assert updater.matches(original)

    note.editor.setPlainText("Edit just before restart")
    manager.local_only = True
    with patch.object(os, "execv") as restart:
        choose("Update and restart")
        restart.assert_called_once_with(
            "/usr/bin/python3",
            ["/usr/bin/python3", "-I", str(install / "notes.py"), "--without-keep"],
        )
    assert updater.matches(changed)
    assert (install / "installed-commit").read_text().strip() == SHA
    relaunch()
    assert updater.matches(changed)
    newer = dict(changed, revision=b"gnome-sticky-notes-keep / XFCE 99.0.0\n")
    updater.install(newer, SHA)
    relaunch()
    assert updater.matches(newer)
    expect_error(ValueError, updater.install, original)
    assert all(p.read_bytes() == data for p, data in saved.items())
    data = notes.load_store()
    assert data["trash"][0]["text"] == "Remember me"
    assert data["notes"][0]["text"] == "Edit just before restart"
    assert not (home / "other").exists()
    manager.quit()
    print(
        "Update menus, pinned download, cancel, timeout, validation, rollback, restart and data retention passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
