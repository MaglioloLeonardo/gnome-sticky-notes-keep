#!/usr/bin/python3
"""Offline integration tests. Run with /usr/bin/python3 -I xfce/test_xfce.py."""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def check_drag(manager):
    """Feed XCB packets to the native filter, including distinct XInput masters."""
    import ctypes
    import struct
    from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W, sip
    from PyQt5.QtCore import Qt, QPoint, QPointF
    from PyQt5.QtTest import QTest
    from drag import PRESS, MOTION, RELEASE, HIERARCHY

    a, b = manager.windows[8], manager.windows[9]
    screen = W.QApplication.primaryScreen().availableGeometry()
    a.move(screen.topLeft() + QPoint(16, 20))
    b.move(screen.topLeft() + QPoint(420, 20))
    b.editor.setPlainText("Long text\n" * 18)
    QTest.qWait(20)
    assert b.height() > 180
    drags = manager.drags
    drags.opcode = 131

    def dispatch(data):
        ptr = sip.voidptr(ctypes.addressof(data))
        return drags.nativeEventFilter(C.QByteArray(b"xcb_generic_event_t"), ptr)[0]

    def packet(note, device, kind, root, local=(10, 8), held=True, button=1, opcode=131):
        data = ctypes.create_string_buffer(88)
        struct.pack_into("=BB2xIHH", data, 0, 35, opcode, 13, kind, device)
        struct.pack_into("=I4xI", data, 16, button, int(note.winId()))
        struct.pack_into("=iiiiH", data, 36, *[int(n * 65536) for n in (*root, *local)], 1)
        struct.pack_into("=I", data, 84, 2 if held else 0)
        return dispatch(data)

    corner = (b.width() - 8, b.height() - 8)
    start, size = a.pos(), b.size()
    assert not packet(a, 7, PRESS, (100, 60), local=(80, 55))
    assert not packet(a, 7, PRESS, (100, 60), button=3)
    assert not packet(a, 7, PRESS, (100, 60), opcode=130)
    assert packet(a, 7, PRESS, (100, 60))
    assert packet(b, 11, PRESS, (630, 475), corner)
    assert packet(a, 7, MOTION, (177, 101))
    assert packet(b, 11, MOTION, (671, 250))
    assert a.pos() == start + QPoint(77, 41)
    assert b.size() == size + C.QSize(41, -225)
    assert packet(a, 19, PRESS, (111, 70))  # another user cannot take over a drag
    assert not packet(a, 19, MOTION, (20, 20))
    assert a.pos() == start + QPoint(77, 41)
    assert packet(a, 7, RELEASE, (180, 110))
    assert packet(b, 11, RELEASE, (675, 235))
    QTest.qWait(40)
    assert a.pos() == start + QPoint(80, 50)
    assert b.size() == size + C.QSize(45, -240)
    assert not drags.active
    assert not packet(a, 7, MOTION, (511, 79))
    assert packet(a, 7, PRESS, (100, 60))
    assert not packet(a, 7, MOTION, (202, 80), held=False)
    assert not drags.active
    assert packet(a, 7, PRESS, (100, 60))
    assert packet(b, 11, PRESS, (456, 45))
    change = ctypes.create_string_buffer(48)
    struct.pack_into("=BB2xIHH", change, 0, 35, 131, 3, HIERARCHY, 0)
    struct.pack_into("=H", change, 20, 1)
    struct.pack_into("=H6xI", change, 36, 7, 2)
    assert not dispatch(change)
    assert set(drags.active) == {11}
    b.hide()
    assert not drags.active
    b.show()
    assert drags.start(12, a, QPoint(30, 8), QPoint(200, 100), 2)
    assert drags.end(12, QPoint(240, 130))
    assert a.pos() == start + QPoint(100, 65)

    # Regular Qt fallback uses the event's position even when the OS cursor
    # never moves. No native window-manager operation or display is required.
    def mouse(pos, delta):
        old = a.mapToGlobal(pos)
        QTest.mousePress(a, Qt.LeftButton, pos=pos)
        for etype, buttons in [
            (C.QEvent.MouseMove, Qt.LeftButton),
            (C.QEvent.MouseButtonRelease, Qt.NoButton),
        ]:
            move = etype == C.QEvent.MouseMove
            e = G.QMouseEvent(
                etype,
                QPointF(pos + delta),
                QPointF(old + delta),
                Qt.NoButton if move else Qt.LeftButton,
                buttons,
                Qt.NoModifier,
            )
            W.QApplication.sendEvent(a, e)
        QTest.qWait(30)
        assert not drags.active

    mouse(QPoint(32, 10), QPoint(16, 20))
    assert a.pos() == start + QPoint(116, 85)
    size = a.size()
    mouse(QPoint(a.width() - 9, a.height() - 9), QPoint(35, 10))
    assert a.size() == size + C.QSize(35, 10)
    manager.flush()
    saved = json.loads((Path.home() / ".local/share/sticky-notes/notes.json").read_text())["notes"]
    assert (saved[0]["x"], saved[0]["y"]) == (a.x(), a.y())
    assert (saved[1]["w"], saved[1]["h"]) == (b.width(), b.height())
    assert saved[1]["manual_height"]
    restored = type(b)(manager, saved[1])
    restored.show()
    QTest.qWait(40)
    assert restored.size() == b.size()
    restored.auto_height()
    QTest.qWait(40)
    assert restored.height() > b.height()
    restored.hide()
    restored.deleteLater()
    print(
        "Independent move, manual resize, two simultaneous masters, release, disconnect and Qt fallback passed."
    )


def check_trash(manager):
    """Desktop action, tray, search, restore by ID, and destructive confirmations."""
    from PyQt5 import QtCore as C, QtWidgets as W
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from notes import DATA, load_store

    manager.tray_menu = W.QMenu()
    manager.build_tray()
    assert manager.tray_bin.text() == "Trash (0)"
    manager.tray_bin.trigger()
    box = manager.trash_window
    assert box.isVisible() and box.rows.count() == 0
    assert not box.restore.isEnabled() and not box.empty.isEnabled()
    box.close()
    # Existing installations can have old deleted notes with no date.
    manager.data["trash"].append(
        dict(
            id=3,
            text="First\nGroceries",
            color=2,
            x=22,
            y=34,
            w=310,
            h=182,
            spans=[dict(start=0, end=5, style=1)],
        )
    )
    manager.new()
    w = manager.windows[max(manager.windows)]
    w.editor.setPlainText("First\nAnother note")
    key = w.n["id"]
    manager.discard(w)
    assert manager.tray_bin.text() == "Trash (2)"
    (DATA / "show-trash").touch()
    manager.check_raise()
    QTest.qWait(20)
    assert box.current_id() == key and box.rows.count() == 2
    assert "Another note" in box.preview.toPlainText()
    assert "unavailable" not in box.date.text()
    box.search.setText("gRoceries")
    assert box.current_id() == 3 and box.rows.count() == 1
    assert "unavailable" in box.date.text()
    assert not box.empty.isEnabled() and not box.all.isEnabled()
    box.restore.click()
    assert manager.windows[3].n["spans"][0]["style"] == 1
    assert manager.windows[3].width() == 310
    assert [n["id"] for n in load_store()["trash"]] == [key]
    assert not box.restore.isEnabled()
    box.search.clear()
    manager.discard(manager.windows[3])
    manager.refresh_trash()
    assert box.rows.count() == 2
    box.rows.setCurrentRow(0)
    # A single activation must not also restore the next row.
    QTest.keyClick(box.rows, Qt.Key_Return)
    assert len(manager.data["trash"]) == 1 and 3 in manager.windows
    assert "deleted_at" not in manager.windows[3].n
    manager.discard(manager.windows[3])
    box.all.click()
    assert not load_store()["trash"] and key in manager.windows and 3 in manager.windows
    manager.discard(manager.windows[3])
    manager.discard(manager.windows[key])
    manager.flush()

    def choose(confirm, add_during=False):
        def answer():
            msg = W.QApplication.activeModalWidget()
            if add_during:
                manager.data["trash"].append(dict(id=4, text="New deletion"))
            button = next(
                b
                for b in msg.buttons()
                if msg.buttonRole(b)
                == (W.QMessageBox.DestructiveRole if confirm else W.QMessageBox.RejectRole)
            )
            button.click()

        C.QTimer.singleShot(15, answer)

    choose(False)
    box.empty.click()
    assert len(load_store()["trash"]) == 2
    choose(True)
    box.delete_one.click()
    assert len(load_store()["trash"]) == 1
    choose(True, True)
    box.empty.click()
    assert [n["id"] for n in load_store()["trash"]] == [4]
    assert box.current_id() == 4 and manager.tray_bin.text() == "Trash (1)"
    choose(True)
    box.empty.click()
    assert not load_store()["trash"] and box.rows.count() == 0
    assert not box.delete_one.isEnabled()
    box.close()
    print("Trash menu, preview, search, restore, confirmation and concurrent deletion passed.")


def main(home):
    os.environ.update(
        HOME=str(home),
        QT_QPA_PLATFORM="offscreen",
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local/share"),
        XDG_CACHE_HOME=str(home / ".cache"),
    )
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QPushButton

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    share = home / ".local/share"
    install = share / "sticky-notes-xfce"
    auto = home / ".config/autostart/it.stickynotes.Keep.desktop"
    store = share / "sticky-notes/notes.json"

    def setup():
        subprocess.run(["bash", "install.sh", "--xfce", "--install-only"], cwd=ROOT, check=True)

    # Upgrade a previous release with a populated store.
    install.mkdir(parents=True)
    (install / "revision").write_text("previous")
    (install / "installed").write_text("previous")
    store.parent.mkdir()
    original = dict(
        id=8,
        x=63,
        y=88,
        w=340,
        h=268,
        text="📝 Test",
        color=2,
        spans=[dict(start=2, end=6, style=1)],
        sizes=[dict(start=2, end=6, size=16)],
        homes={"monitor": {"x": 1, "y": 2, "seen": 0}},
    )
    store.write_text(json.dumps(dict(version=1, notes=[original], trash=[], next_id=9)))
    before = store.read_bytes()
    setup()
    assert "--autostart" in auto.read_text()
    auto.write_text(auto.read_text() + "Hidden=true\n")
    setup()
    assert "Hidden=true" in auto.read_text() and store.read_bytes() == before
    sys.path.insert(0, str(install))
    import notes
    import sheet

    with ZipFile(next((ROOT / "extension").glob("*.zip"))) as z:
        colors = z.read("colors.js").decode()
        palette = ast.literal_eval(
            re.search(r"const DEFAULT_PALETTE = (\[.*?\]);", colors, re.S)[1]
        )
        assert tuple(palette) == sheet.COLORS
    manager = notes.Manager(app)
    QTest.qWait(70)
    w = manager.windows[8]
    assert (w.width(), w.height(), w.x(), w.y()) == (340, 268, 63, 88)
    assert w.n["homes"] == original["homes"]
    assert w.ribbon.isHidden()
    image = w.grab().toImage()
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(50, 90).name() == sheet.COLORS[2]
    assert image.pixelColor(170, 9) != image.pixelColor(100, 9)
    ed = w.editor
    ed.moveCursor(ed.textCursor().End)
    ed.insertPlainText("!")
    assert w.n["spans"] == [dict(start=2, end=7, style=1)] and w.n["sizes"] == [
        dict(start=2, end=7, size=16)
    ]
    manager.new()
    n = manager.windows[9]
    assert (n.width(), n.height()) == (230, 180)
    ed = n.editor
    QTest.mouseClick(ed.viewport(), Qt.LeftButton, pos=QPoint(5, 5))
    assert n.ribbon.isVisible()
    QTest.keyClicks(ed, "Coffee")
    ed.selectAll()
    for b in n.ribbon.markers[:4]:
        QTest.mouseClick(b, Qt.LeftButton)
    assert n.n["spans"] == [dict(start=0, end=6, style=15)]
    ed.step(1)
    assert n.n["sizes"] == [dict(start=0, end=6, size=14)]
    n.ribbon.next.click()
    assert n.ribbon.offset > 0 and n.ribbon.prev.isVisible()
    n.ribbon.prev.click()
    assert n.ribbon.offset == 0
    ed.moveCursor(ed.textCursor().End)
    QTest.keyClick(ed, Qt.Key_Return)
    ed.lines("check")
    QTest.keyClicks(ed, "Tea")
    assert ed.toPlainText().endswith("☐\ufe0e Tea"), repr(ed.toPlainText())
    QTest.keyClick(ed, Qt.Key_Tab)
    assert "    ☐" in ed.toPlainText()
    QTest.keyClick(ed, Qt.Key_Backtab)
    assert "    ☐" not in ed.toPlainText()
    c = ed.textCursor()
    c.movePosition(c.StartOfBlock)
    QTest.mouseClick(ed.viewport(), Qt.LeftButton, pos=ed.cursorRect(c).center() + QPoint(4, 0))
    assert "☑" in ed.toPlainText()
    QTest.keyClick(ed, Qt.Key_Escape)
    assert n.ribbon.isHidden()
    menu = n.build_menu()
    swatches = menu.actions()[0].defaultWidget().findChildren(QPushButton)
    assert len(swatches) == 16
    swatches[-1].click()
    assert n.n["color"] == 15
    n.lock()
    assert ed.isReadOnly()
    n.lock()
    ed.setPlainText("A\n" * 12)
    QTest.qWait(50)
    assert n.height() > 180
    ed.setPlainText("Keep")
    QTest.qWait(50)
    assert n.height() == 180
    manager.before = {"9": "Keep"}
    manager.merge(dict(texts={"9": ["Remote", [dict(start=0, end=6, style=2)], []]}, remove=[]))
    assert ed.toPlainText() == "Remote" and ed.currentCharFormat().fontItalic()
    ed.insertPlainText("Edited ")
    manager.merge(dict(texts={"9": ["Stale", [], []]}, remove=[]))
    assert "Edited" in ed.toPlainText()
    manager.flush()
    assert store.stat().st_mode & 0o777 == 0o600
    assert notes.load_store()["notes"][0]["spans"] == w.n["spans"]
    check_drag(manager)
    check_trash(manager)
    manager.quit()
    assert list((share / "sticky-notes-backup").glob("notes-*.json"))
    print(
        "XFCE installation, upgrade, startup, palette, editing, geometry, merge and backup passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
