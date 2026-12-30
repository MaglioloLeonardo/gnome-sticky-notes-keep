"""Offline local version history and restore checks for Note Keep on XFCE."""

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


def main(home):
    os.environ.update(
        HOME=str(home),
        QT_QPA_PLATFORM="offscreen",
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local/share"),
        XDG_CACHE_HOME=str(home / ".cache"),
    )
    from PyQt5 import QtCore as C, QtWidgets as W
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    here = Path(__file__).resolve().parent
    subprocess.run(["/usr/bin/python3", "-I", str(here / "start.py"), "--install-only"], check=True)
    sys.path.insert(0, str(home / ".local/share/sticky-notes-xfce"))
    import notes
    from trash import VersionWindow

    assert notes.DATA.parent == home / ".local/share"
    app = W.QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    notes.DATA.mkdir()
    original = dict(
        id=1,
        text="📝 First",
        color=2,
        x=40,
        y=50,
        w=310,
        h=182,
        spans=[dict(start=2, end=7, style=1)],
        sizes=[dict(start=2, end=7, size=16)],
    )
    notes.save_store(dict(version=1, next_id=2, notes=[original], trash=[]))
    manager = notes.Manager(app)
    assert manager.version_timer.interval() == 120_000 and manager.version_timer.isActive()
    assert notes.HISTORY.stat().st_mode & 0o777 == 0o600
    tick = manager.version_timer.timeout.emit
    history = manager.versions.read
    w = manager.windows[1]
    manager.new()
    other = manager.windows[2]
    assert history(1)[0][1] == notes.snapshot(original) and not history(2)
    modified = notes.HISTORY.stat().st_mtime_ns
    w.move(95, 92)
    w.resize(333, 224)
    tick()
    assert notes.HISTORY.stat().st_mtime_ns == modified
    other.editor.setPlainText("Keep separate")
    w.editor.setPlainText("Second")
    tick()
    tick()
    assert len(history(1)) == 2 and len(history(2)) == 1
    w.color(3)
    tick()
    w.editor.selectAll()
    w.editor.toggle(2)
    tick()
    assert len(history(1)) == 4 and len(history(2)) == 1
    w.editor.setPlainText("Just typed")
    menu = w.build_menu()
    action = next(a for a in menu.actions() if a.text() == "Version history…")

    def choose(restore):
        dialog = app.activeModalWidget()
        assert isinstance(dialog, VersionWindow) and dialog.rows.count() == 4
        dialog.rows.setCurrentRow(3)
        assert dialog.preview.isReadOnly() and dialog.preview.toPlainText() == original["text"]
        cursor = dialog.preview.textCursor()
        cursor.movePosition(cursor.End)
        assert cursor.charFormat().fontPointSize() == 16 and cursor.charFormat().fontWeight() >= 75
        if not restore:
            dialog.reject()
            return

        def confirm():
            question = app.activeModalWidget()
            next(b for b in question.buttons() if b.text() == "Restore").click()

        C.QTimer.singleShot(20, confirm)
        dialog.restore.click()

    C.QTimer.singleShot(20, lambda: choose(False))
    action.trigger()
    assert w.n["text"] == "Just typed" and len(history(1)) == 4
    before = w.geometry()
    w.activateWindow()
    w.editor.setFocus()
    QTest.qWait(20)
    C.QTimer.singleShot(20, lambda: choose(True))
    QTest.keyClick(w.editor, Qt.Key_H, Qt.ControlModifier | Qt.ShiftModifier)
    assert w.geometry() == before and notes.snapshot(w.n) == notes.snapshot(original)
    assert notes.load_store()["notes"][0]["text"] == original["text"]
    assert notes.Versions().read(1)[0][1]["text"] == "Just typed"
    assert b"Just typed" not in notes.STORE.read_bytes()
    assert manager.push.isActive()
    tick()
    current = notes.snapshot(w.n)
    previous = history(1)[1][1]
    w.lock()
    manager.restore_version(w, previous)
    w.lock()
    assert current == notes.snapshot(w.n)
    warnings = []
    manager.info = warnings.append
    with patch.object(manager.versions, "capture", side_effect=sqlite3.OperationalError):
        manager.restore_version(w, previous)
    assert warnings and current == notes.snapshot(w.n)
    with patch.object(manager, "flush", return_value=False):
        manager.restore_version(w, previous)
    assert current == notes.snapshot(w.n)
    for i in range(notes.VERSION_LIMIT + 5):
        w.editor.setPlainText(f"Edit {i}")
        tick()
    entries = history(1)
    assert len(entries) == notes.VERSION_LIMIT
    assert entries[-1][1]["text"] == "Edit 5"
    assert entries[0][1]["text"] == f"Edit {notes.VERSION_LIMIT+4}"
    assert len(history(2)) == 1
    manager.discard(w)
    manager.flush()
    manager.restore_many({1})
    assert history(1) == entries
    manager.discard(manager.windows[1])
    manager.purge({1})
    assert not history(1) and len(history(2)) == 1
    manager.quit()
    print(
        f"Local history passed. {notes.VERSION_LIMIT} versions per note, 2-minute timer, no-op checks, preview, restore, rollback and Trash."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
