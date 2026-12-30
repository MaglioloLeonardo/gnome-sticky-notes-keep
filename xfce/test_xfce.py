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
    manager.quit()
    assert list((share / "sticky-notes-backup").glob("notes-*.json"))
    print(
        "XFCE installation, upgrade, startup, palette, editing, geometry, merge and backup passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
