"""Browse the existing notes.json recycle bin. Notes are identified by ID, never by row."""

from datetime import datetime

from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W
from PyQt5.QtCore import Qt

from sheet import COLORS

LIMIT = 50


def timestamp(note):
    try:
        return datetime.fromtimestamp(note["deleted_at"]).strftime("%Y-%m-%d   %H:%M")
    except (KeyError, OSError, TypeError, ValueError, OverflowError):
        return "Date unavailable"


def note_icon(color):
    pix = G.QPixmap(20, 20)
    pix.fill(Qt.transparent)
    p = G.QPainter(pix)
    p.setRenderHint(G.QPainter.Antialiasing)
    p.setPen(G.QColor(50, 47, 56, 35))
    p.setBrush(G.QColor(color))
    p.drawRoundedRect(1, 1, 18, 18, 4, 4)
    p.fillRect(6, 4, 8, 2, G.QColor(50, 47, 56, 80))
    p.end()
    icon = G.QIcon(pix)
    icon.addPixmap(pix, G.QIcon.Selected)
    return icon


class TrashWindow(W.QDialog):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.setWindowTitle("Note Keep · Trash")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(780, 462)
        self.setStyleSheet(
            """
            QDialog { background:palette(window); }
            QPushButton { border:1px solid palette(mid); background:palette(base); border-radius:6px; padding:0 12px; }
            QPushButton:hover { border-color:#457ec2; }
            QPushButton:disabled { background:transparent; color:palette(mid); }
            QLineEdit { padding:2px 8px; border:1px solid palette(mid); border-radius:7px; }
            QLineEdit:focus { border-color:#2469bd; }
        """
        )
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        top = W.QHBoxLayout()
        self.title = W.QLabel()
        self.title.setStyleSheet("font-size:21px;font-weight:bold;")
        top.addWidget(self.title)
        top.addStretch()
        self.search = W.QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search Trash")
        self.search.setAccessibleName("Search Trash")
        self.search.setMinimumWidth(210)
        self.search.setMinimumHeight(32)
        top.addWidget(self.search)
        layout.addLayout(top)
        content = W.QHBoxLayout()
        content.setSpacing(14)
        self.rows = W.QListWidget()
        self.rows.setAccessibleName("Deleted notes, newest first")
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rows.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.rows.setTextElideMode(Qt.ElideRight)
        self.rows.setIconSize(C.QSize(20, 20))
        self.rows.setStyleSheet(
            "QListWidget{border:1px solid palette(mid);border-radius:8px;padding:3px;} QListWidget::item{border-radius:5px;padding:7px;} QListWidget::item:hover{background:palette(alternate-base);} QListWidget::item:selected{background:#dcecff; color:#173459;}"
        )
        content.addWidget(self.rows, 4)
        right = W.QVBoxLayout()
        self.date = W.QLabel()
        right.addWidget(self.date)
        self.preview = W.QPlainTextEdit()
        self.preview.setAccessibleName("Deleted note preview")
        self.preview.setReadOnly(True)
        self.preview.setFrameShape(W.QFrame.NoFrame)
        right.addWidget(self.preview, 1)
        content.addLayout(right, 5)
        layout.addLayout(content, 1)
        self.hint = W.QLabel(
            f"Trash keeps the last {LIMIT} deleted notes. Double-click a note to restore it."
        )
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("font-size:13px;")
        layout.addWidget(self.hint)
        actions = W.QHBoxLayout()

        def add(text, fn):
            b = W.QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda checked=False: fn())
            b.setMinimumHeight(32)
            actions.addWidget(b)
            return b

        self.empty = add("Empty Trash…", lambda: self.delete(True))
        self.delete_one = add("Delete…", lambda: self.delete(False))
        actions.addStretch()
        self.all = add("Restore all", lambda: self.manager.restore_many(self.ids()))
        self.restore = add("Restore", self.restore_one)
        self.restore.setStyleSheet(
            "QPushButton{background:#2469bd;color:white;font-weight:bold;border:0;border-radius:6px;padding:0 15px;} QPushButton:hover{background:#1e579e;} QPushButton:disabled{background:palette(mid);color:palette(window-text);}"
        )
        layout.addLayout(actions)
        self.rows.currentItemChanged.connect(self.update_preview)
        self.rows.itemActivated.connect(self.activated)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.rows.setFocus)
        W.QShortcut(G.QKeySequence.Find, self, activated=self.focus_search)
        self.refresh()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def ids(self):
        return {n["id"] for n in self.manager.data["trash"]}

    def current_id(self):
        item = self.rows.currentItem()
        return item.data(Qt.UserRole) if item else None

    def refresh(self, *args):
        selected = self.current_id()
        old_row = max(self.rows.currentRow(), 0)
        query = self.search.text().strip().casefold()
        notes = self.manager.data["trash"]
        self.title.setText(f"Trash ({len(notes)})")
        with C.QSignalBlocker(self.rows):
            self.rows.clear()
            for n in reversed(notes):
                text = n.get("text", "")
                if query and query not in text.casefold():
                    continue
                title = next(
                    (line.strip() for line in text.splitlines() if line.strip()), "Empty note"
                )
                item = W.QListWidgetItem(
                    note_icon(COLORS[n.get("color", 0) % len(COLORS)]),
                    title[:160] + "\n" + timestamp(n),
                )
                item.setData(Qt.UserRole, n["id"])
                self.rows.addItem(item)
                if n["id"] == selected:
                    old_row = self.rows.count() - 1
            self.rows.setCurrentRow(min(old_row, self.rows.count() - 1))
        self.empty.setEnabled(bool(notes) and not query)
        self.all.setEnabled(len(notes) > 1 and not query)
        self.update_preview()

    def update_preview(self, *args):
        key = self.current_id()
        note = next((n for n in self.manager.data["trash"] if n["id"] == key), None)
        self.restore.setEnabled(note is not None)
        self.delete_one.setEnabled(note is not None)
        if note is None:
            self.date.setText("Preview")
            text = "No results" if self.manager.data["trash"] else "Trash is empty"
            bg, fg = "palette(alternate-base)", "palette(text)"
        else:
            self.date.setText("Deleted · " + timestamp(note))
            text = note.get("text", "") or "Empty note"
            bg, fg = COLORS[note.get("color", 0) % len(COLORS)], "#322f38"
        self.preview.setStyleSheet(
            f"QPlainTextEdit{{background:{bg};color:{fg};font:13pt Sans;border-radius:10px;padding:12px;}}"
        )
        self.preview.setPlainText(text)

    def activated(self, item):
        if item is not None:
            self.manager.restore_many({item.data(Qt.UserRole)})

    def restore_one(self):
        key = self.current_id()
        if key is not None:
            self.manager.restore_many({key})

    def delete(self, all_notes):
        ids = self.ids() if all_notes else self.ids() & {self.current_id()}
        if not ids:
            return
        title = "Empty local Trash" if all_notes else "Delete from local Trash"
        what = f"Delete all {len(ids)} notes" if all_notes else "Delete the selected note"
        box = W.QMessageBox(
            W.QMessageBox.Warning, title, what + " from Note Keep Trash?", parent=self
        )
        box.setInformativeText(
            "This cannot be undone. Google Keep Trash and your backups will stay intact."
        )
        confirm = box.addButton(
            "Empty Trash" if all_notes else "Delete", W.QMessageBox.DestructiveRole
        )
        cancel = box.addButton("Cancel", W.QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec_()
        if box.clickedButton() is confirm:
            self.manager.purge(ids)
