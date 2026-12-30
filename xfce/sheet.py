"""Qt rendering of Sticky Notes v10. Layout follows notes.js and stylesheet.css.
The storage format uses code points. QTextCursor positions count UTF-16 units.
"""

import copy
import datetime
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from PyQt5 import QtCore as C
from PyQt5 import QtGui as G
from PyQt5 import QtWidgets as W
from PyQt5.QtCore import Qt

from drag import MOUSE

COLORS = (
    "#f0de96",
    "#f5b7c0",
    "#a9e4c5",
    "#a8d3f5",
    "#ceb9f0",
    "#ffc39f",
    "#fce780",
    "#f5e4c4",
    "#ffb986",
    "#ffafa0",
    "#f5a4bc",
    "#ddb5d9",
    "#bdb0f0",
    "#a9e1ea",
    "#b7d6a4",
    "#98dfd0",
)
SWATCHES = (0, 6, 7, 5, 8, 9, 1, 10, 11, 4, 12, 3, 13, 2, 14, 15)
INK = "#322f38"
SIZES = (8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 24, 28, 32)
MARK = re.compile(r"^( *)([☐☑•]\ufe0e? ?)?")
STYLES = (
    (1, "bold", "Bold", "B"),
    (2, "italic", "Italic", "I"),
    (4, "underline", "Underline", "U"),
    (8, "strikethrough", "Strikethrough", "S"),
)


def base_size(n):
    value = n.get("size", 13)
    return {0: 11, 1: 13, 2: 16}.get(value, value if value in range(11, 17) else 13)


def bits(f):
    return (
        int(f.fontWeight() >= G.QFont.Bold)
        | (f.fontItalic() << 1)
        | (f.fontUnderline() << 2)
        | (f.fontStrikeOut() << 3)
    )


def apply_bit(fmt, bit, active):
    if bit == 1:
        fmt.setFontWeight(G.QFont.Bold if active else G.QFont.Normal)
    elif bit == 2:
        fmt.setFontItalic(active)
    elif bit == 4:
        fmt.setFontUnderline(active)
    else:
        fmt.setFontStrikeOut(active)


def append_run(runs, start, end, name, value):
    if not value:
        return
    if runs and runs[-1]["end"] == start and runs[-1][name] == value:
        runs[-1]["end"] = end
    else:
        runs.append({"start": start, "end": end, name: value})


@lru_cache(maxsize=32)
def symbol(name):
    for category in ("actions", "ui", "status"):
        path = Path("/usr/share/icons/Adwaita/symbolic") / category / (name + "-symbolic.svg")
        if path.is_file():
            return G.QIcon(str(path))
    return G.QIcon.fromTheme(name + "-symbolic", G.QIcon.fromTheme(name))


def tool(icon, title, fn, fallback):
    b = W.QToolButton()
    b.setToolTip(title)
    b.setAccessibleName(title)
    b.setFocusPolicy(Qt.NoFocus)
    b.setFixedSize(28, 28)
    b.setIconSize(C.QSize(14, 14))
    if not symbol(icon).isNull():
        b.setIcon(symbol(icon))
    else:
        b.setText(fallback)
    b.clicked.connect(lambda checked=False: fn())
    return b


def set_base_font(editor, note):
    font = G.QFont("Sans")
    font.setPointSize(base_size(note))
    editor.document().setDefaultFont(font)
    editor.setTabStopDistance(G.QFontMetricsF(font).horizontalAdvance("    "))


def render_note(editor, n):
    """Render the same text and formatting in the editor and read-only previews."""
    editor.setUndoRedoEnabled(False)
    editor.setCurrentCharFormat(G.QTextCharFormat())
    editor.setPlainText(n.get("text", ""))
    set_base_font(editor, n)
    offsets = [0]
    for ch in editor.toPlainText():
        offsets.append(offsets[-1] + (2 if ord(ch) > 65535 else 1))
    for field in ("spans", "sizes"):
        for run in n.get(field, []):
            a, b = run["start"], run["end"]
            if not 0 <= a < b < len(offsets):
                continue
            f = G.QTextCharFormat()
            if field == "spans":
                for bit, *_ in STYLES:
                    if run["style"] & bit:
                        apply_bit(f, bit, True)
            else:
                f.setFontPointSize(max(6, min(72, run["size"])))
            c = G.QTextCursor(editor.document())
            c.setPosition(offsets[a])
            c.setPosition(offsets[b], c.KeepAnchor)
            c.mergeCharFormat(f)
    editor.setUndoRedoEnabled(True)
    editor.setTextCursor(G.QTextCursor(editor.document()))


class Editor(W.QTextEdit):
    def __init__(self, sheet):
        super().__init__(sheet)
        self.sheet = sheet
        self.setFrameShape(W.QFrame.NoFrame)
        self.setAcceptRichText(False)
        self.document().setDocumentMargin(0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QTextEdit { background:transparent; color:#322f38; border:none; padding:0; selection-background-color:rgba(50,47,56,46);selection-color:#322f38;}"
        )
        self.viewport().setAutoFillBackground(False)
        self.setFocusPolicy(Qt.ClickFocus)
        self.load()
        self.textChanged.connect(self.save)

    def set_base(self):
        set_base_font(self, self.sheet.n)

    def load(self):
        with C.QSignalBlocker(self):
            self.setReadOnly(self.sheet.n.get("locked", False))
            render_note(self, self.sheet.n)

    def save(self):
        spans, sizes = [], []
        block = self.document().begin()
        pos = 0
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                f = frag.charFormat()
                end = pos + len(frag.text())
                append_run(spans, pos, end, "style", bits(f))
                append_run(sizes, pos, end, "size", int(f.fontPointSize()))
                pos = end
                it += 1
            pos += 1
            block = block.next()
        n = self.sheet.n
        text = self.toPlainText()
        push = text != n.get("text", "")
        n.update(text=text, spans=spans, sizes=sizes)
        self.sheet.queue_fit()
        self.sheet.m.changed(push)
        self.sheet.ribbon.refresh()

    def toggle(self, bit):
        if self.isReadOnly():
            return
        f = G.QTextCharFormat()
        apply_bit(f, bit, not bits(self.currentCharFormat()) & bit)
        self.mergeCurrentCharFormat(f)
        self.sheet.ribbon.refresh()

    def step(self, delta):
        if self.isReadOnly():
            return
        size = self.currentCharFormat().fontPointSize() or base_size(self.sheet.n)
        seq = SIZES if delta > 0 else reversed(SIZES)
        chosen = next((v for v in seq if (v - size) * delta > 0), size)
        f = G.QTextCharFormat()
        f.setFontPointSize(chosen)
        self.mergeCurrentCharFormat(f)
        self.sheet.ribbon.refresh()

    def lines(self, op):
        if self.isReadOnly():
            return
        sel = self.textCursor()
        first = self.document().findBlock(sel.selectionStart())
        last = self.document().findBlock(max(sel.selectionStart(), sel.selectionEnd() - 1))
        c = G.QTextCursor(self.document())
        c.beginEditBlock()
        block = last
        while block.isValid():
            line = block.text()
            m = MARK.match(line)
            start = block.position()
            if op in ("indent", "outdent"):
                count = min(4, len(m[1])) if op == "outdent" else 0
                replacement = "    " if op == "indent" else ""
            else:
                start += len(m[1])
                count = len(m[2] or "")
                same = bool(m[2]) and (m[2].startswith("•") == (op == "bullet"))
                replacement = "" if same else ("• " if op == "bullet" else "☐\ufe0e ")
            c.setPosition(start)
            c.setPosition(start + count, c.KeepAnchor)
            c.insertText(replacement)
            if block == first:
                break
            block = block.previous()
        c.endEditBlock()
        self.setTextCursor(sel)
        self.sheet.ribbon.refresh()

    def mousePressEvent(self, e):
        point = self.viewport().mapTo(self.sheet, e.pos())
        if e.button() == Qt.LeftButton and self.sheet.grip(point):
            self.sheet.drags.start(MOUSE, self.sheet, point, e.globalPos())
            e.accept()
            return
        if e.button() == Qt.RightButton:
            e.accept()
            return
        if e.button() == Qt.LeftButton and not self.isReadOnly():
            self.sheet.editing(True)
            c = self.cursorForPosition(e.pos())
            block = c.block()
            m = MARK.match(block.text())
            if m[2] and m[2][0] in "☐☑":
                c.setPosition(block.position() + len(m[1]))
                r = self.cursorRect(c)
                c.movePosition(c.NextCharacter, c.KeepAnchor)
                if r.left() - 2 <= e.x() <= self.cursorRect(c).left() + 1:
                    c.insertText(
                        ("☑" if m[2][0] == "☐" else "☐")
                        + ("\ufe0e" if "\ufe0e" in c.selectedText() else "")
                    )
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.sheet.drags.update(MOUSE, e.globalPos()):
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.sheet.drags.end(MOUSE, e.globalPos()):
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if e.reason() in (Qt.MouseFocusReason, Qt.TabFocusReason, Qt.ShortcutFocusReason):
            self.sheet.editing(True)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if hasattr(self.sheet, "ribbon"):
            self.sheet.editing(False)

    def contextMenuEvent(self, e):
        self.sheet.menu(e.globalPos())
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clearFocus()
            self.sheet.editing(False)
            return
        if self.isReadOnly():
            return super().keyPressEvent(e)
        self.sheet.editing(True)
        if e.modifiers() == Qt.ControlModifier:
            for bit, key in ((1, Qt.Key_B), (2, Qt.Key_I), (4, Qt.Key_U)):
                if e.key() == key:
                    self.toggle(bit)
                    return
        if e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.lines(
                "outdent"
                if e.key() == Qt.Key_Backtab or e.modifiers() & Qt.ShiftModifier
                else "indent"
            )
            return
        c = self.textCursor()
        m = MARK.match(c.block().text())
        if not c.hasSelection() and m.end() and c.positionInBlock() >= m.end():
            if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                if m[2] and not c.block().text()[m.end() :].strip():
                    c.movePosition(c.StartOfBlock, c.KeepAnchor)
                    c.removeSelectedText()
                else:
                    c.insertText("\n" + m.group().replace("☑", "☐"))
                return
            if e.key() == Qt.Key_Backspace and m[2] and c.positionInBlock() == m.end():
                c.setPosition(c.block().position() + len(m[1]), c.KeepAnchor)
                c.removeSelectedText()
                return
        super().keyPressEvent(e)


class Ribbon(W.QWidget):
    def __init__(self, sheet):
        super().__init__(sheet)
        self.editor = ed = sheet.editor
        self.offset = 0
        self.setObjectName("ribbon")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(
            """
        #ribbon {background:rgba(255,252,248,240);border:1px solid rgba(50,47,56,31);border-radius:10px;}
        QToolButton {background:transparent; border:none;border-radius:7px; color:#322f38;}
        QToolButton:hover {background:rgba(50,47,56,20);}
        QToolButton:checked {background:rgba(50,47,56,41);}
        QToolButton#arrow {background:#fdfaf5;}
        QToolButton#arrow:hover {background:#ebe8e4;}
        QLabel {font-size:10pt;font-weight:bold;color:#322f38;}
        """
        )
        self.clip = W.QWidget(self)
        self.row = W.QWidget(self.clip)
        layout = W.QHBoxLayout(self.row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.markers = []
        for bit, name, label, glyph in STYLES:
            b = tool("format-text-" + name, label, lambda v=bit: ed.toggle(v), glyph)
            b.setCheckable(True)
            layout.addWidget(b)
            self.markers.append(b)
        for key, icon, title, glyph in [
            ("check", "checkbox", "Checkbox", "☐"),
            ("bullet", "view-list-bullet", "Bulleted list", "•"),
        ]:
            b = tool(icon, title, lambda v=key: ed.lines(v), glyph)
            b.setCheckable(True)
            layout.addWidget(b)
            self.markers.append(b)
        layout.addWidget(tool("document-send", "Send to Obsidian", sheet.obsidian, "↗"))
        layout.addWidget(tool("zoom-out", "Decrease font size", lambda: ed.step(-1), "−"))
        self.label = W.QLabel("13")
        self.label.setFixedWidth(24)
        self.label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.label)
        layout.addWidget(tool("zoom-in", "Increase font size", lambda: ed.step(1), "+"))
        self.row.setFixedSize(layout.sizeHint())
        self.prev = tool("go-previous", "Previous tools", lambda: self.scroll(-1), "‹")
        self.next = tool("go-next", "More tools", lambda: self.scroll(1), "›")
        for b in (self.prev, self.next):
            b.setParent(self.clip)
            b.setObjectName("arrow")
            b.setFixedWidth(22)
        ed.cursorPositionChanged.connect(self.refresh)
        ed.currentCharFormatChanged.connect(self.refresh)
        self.hide()

    def arrange(self):
        w = min(self.parent().width() - 30, self.row.width() + 4)
        self.setGeometry(
            11 + (self.parent().width() - 30 - w) // 2, self.parent().height() - 41, w, 32
        )
        self.clip.setGeometry(2, 2, w - 4, 28)
        self.next.move(w - 26, 0)
        self.scroll(0)

    def scroll(self, direction):
        limit = max(0, self.row.width() - self.clip.width())
        self.offset = min(limit, max(0, self.offset + direction * (self.clip.width() - 44)))
        self.row.move(-self.offset, 0)
        self.prev.setVisible(self.offset > 0)
        self.next.setVisible(self.offset < limit)

    def refresh(self, *args):
        f = self.editor.currentCharFormat()
        self.label.setText(str(int(f.fontPointSize() or base_size(self.editor.sheet.n))))
        mark = MARK.match(self.editor.textCursor().block().text())[2] or ""
        flags = [bits(f) & bit for bit, *_ in STYLES] + [
            mark.startswith(("☑", "☐")),
            mark.startswith("•"),
        ]
        for b, on in zip(self.markers, flags):
            b.setChecked(bool(on))


class Note(W.QWidget):
    def __init__(self, manager, n):
        flags = Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        flags |= Qt.Tool if manager.tray else Qt.Window
        if n.get("on_top"):
            flags |= Qt.WindowStaysOnTopHint
        super().__init__(flags=flags)
        self.m, self.n = manager, n
        self.drags = manager.drags
        self.autosizing = False
        self.first_resize = True
        n.setdefault("expanded_h", n.get("h", 180))
        self.fit_timer = C.QTimer(self)
        self.fit_timer.setSingleShot(True)
        self.fit_timer.timeout.connect(self.fit)
        self.setWindowTitle("Note Keep")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(168, 112)
        self.setMouseTracking(True)
        self.editor = Editor(self)
        self.ribbon = Ribbon(self)
        self.resize(n.get("w", 230), n.get("h", 180))
        self.move(n.get("x", 100), n.get("y", 100))
        self.clamp()
        for key, fn in [
            ("Ctrl+N", manager.new),
            ("Ctrl+Shift+T", manager.show_trash),
            ("Ctrl+S", manager.flush),
            ("Ctrl+Shift+H", self.history),
            ("Ctrl+M", self.showMinimized),
        ]:
            W.QShortcut(G.QKeySequence(key), self, activated=fn)

    def paintEvent(self, e):
        p = G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        r = C.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = G.QPainterPath()
        shape.addRoundedRect(r, 12, 12)
        p.fillPath(shape, G.QColor(COLORS[self.n.get("color", 0) % 16]))
        p.setClipPath(shape)
        p.fillRect(C.QRect(1, 1, self.width() - 2, 18), G.QColor(50, 47, 56, 13))
        p.setPen(Qt.NoPen)
        p.setBrush(G.QColor(50, 47, 56, 71))
        p.drawRoundedRect(C.QRectF((self.width() - 36) / 2, 8, 36, 4), 2, 2)
        p.setBrush(G.QColor(50, 47, 56, 41))
        p.drawRoundedRect(C.QRectF(self.width() - 18, self.height() - 18, 20, 20), 2, 2)
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(G.QPen(G.QColor(50, 47, 56, 26), 1))
        p.drawPath(shape)

    def queue_fit(self):
        if not self.n.get("manual_height") and not self.drags.owns(self):
            self.fit_timer.start(0)

    def fit(self):
        if self.n.get("manual_height") or self.drags.owns(self):
            return
        # Keep room for the ribbon even at rest, as in notes.js.
        text_height = self.editor.document().documentLayout().documentSize().height()
        screen = W.QApplication.screenAt(self.geometry().center()) or W.QApplication.primaryScreen()
        max_height = min(460, screen.availableGeometry().height() - 16)
        target = max(self.n["expanded_h"], min(max_height, round(text_height) + 72))
        if self.height() != target:
            self.autosizing = True
            self.resize(self.width(), target)
            self.autosizing = False
            self.clamp()

    def arrange(self):
        h = 0 if self.ribbon.isHidden() else 40
        self.editor.setGeometry(13, 23, self.width() - 28, self.height() - 32 - h)
        self.ribbon.arrange()

    def editing(self, on):
        on = on and not self.editor.isReadOnly()
        if self.ribbon.isHidden() != on:
            return
        self.ribbon.setVisible(on)
        self.ribbon.refresh()
        self.arrange()
        if on:
            C.QTimer.singleShot(0, self.editor.ensureCursorVisible)

    def history(self):
        self.m.show_versions(self.n["id"])

    def auto_height(self):
        self.n.pop("manual_height", None)
        self.n["expanded_h"] = min(self.height(), 180)
        self.queue_fit()
        self.m.changed()

    def grip(self, pos):
        # Hit-test the two painted regions. Both are part of the top-level
        # widget so Qt has no native QSizeGrip or WM resize operation to start.
        if not (0 <= pos.x() < self.width() and 0 <= pos.y() < self.height()):
            return None
        if pos.y() < 19:
            return "move"
        if pos.x() >= self.width() - 18 and pos.y() >= self.height() - 18:
            return "resize"
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self.drags.start(MOUSE, self, e.pos(), e.globalPos()):
                e.accept()
                return
            if not self.editor.isReadOnly():
                self.editor.setFocus()
                self.editing(True)
                self.editor.setTextCursor(
                    self.editor.cursorForPosition(self.editor.mapFrom(self, e.pos()))
                )

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            if self.drags.update(MOUSE, e.globalPos()):
                e.accept()
                return
        else:
            self.drags.end(MOUSE)
        if not self.drags.owns(self):
            self.setCursor(
                {"move": Qt.OpenHandCursor, "resize": Qt.SizeFDiagCursor}.get(
                    self.grip(e.pos()), Qt.IBeamCursor
                )
            )

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.drags.end(MOUSE, e.globalPos()):
            e.accept()

    def hideEvent(self, e):
        self.drags.forget(self)
        super().hideEvent(e)

    def clamp(self):
        r = self.geometry()
        screen = (
            W.QApplication.screenAt(C.QPoint(r.center().x(), r.top() + 15))
            or W.QApplication.primaryScreen()
        )
        area = screen.availableGeometry()
        self.move(
            max(area.x(), min(r.x(), area.right() - r.width() + 1)),
            max(area.y(), min(r.y(), area.bottom() - r.height() + 1)),
        )

    def pin(self):
        self.n["on_top"] = not self.n.get("on_top", False)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.n["on_top"])
        self.show()
        self.m.changed()

    def lock(self):
        self.n["locked"] = not self.n.get("locked", False)
        self.editor.setReadOnly(self.n["locked"])
        self.editing(False)
        self.m.changed()

    def color(self, index):
        self.n["color"] = index
        self.update()
        self.m.changed()

    def scale(self, delta):
        self.n["size"] = max(11, min(16, base_size(self.n) + delta))
        self.editor.set_base()
        self.queue_fit()
        self.m.changed()

    def obsidian(self):
        text = self.n.get("text", "")
        if not text.strip():
            return self.m.info("This note is empty.")
        cfg = Path.home() / ".config/sticky-notes-kit/config.json"
        try:
            settings = json.loads(cfg.read_text()) if cfg.is_file() else {}
            folder = Path(
                settings.get("obsidian", {}).get("folder") or "~/ObsidianVaults/notes"
            ).expanduser()
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            line = next(s for s in text.splitlines() if s.strip())
            title = re.sub(r'[☐☑\ufe0e•/\\:*?"<>|#^\[\]\x00-\x1f]', "", line).strip()[:60] or "Note"
            path = folder / (title + ".md")
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                prefix = (
                    "\n\n---\n\n"
                    if f.tell()
                    else f"---\ncreated: {stamp}\nsource: sticky-note\n---\n\n"
                )
                f.write(prefix + text + "\n")
            self.m.info("Saved to " + str(path))
        except (OSError, ValueError) as err:
            self.m.info(str(err))

    def contextMenuEvent(self, e):
        self.menu(e.globalPos())
        e.accept()

    def menu(self, point):
        self.editing(False)
        menu = self.build_menu()
        menu.exec_(point)
        menu.deleteLater()

    def build_menu(self):
        menu = W.QMenu(self)
        menu.setStyleSheet(
            "QMenu {padding:6px;border:1px solid palette(mid);border-radius:12px;} QMenu::item {border-radius:7px;padding:3px 21px;} QMenu::item:selected {background:palette(highlight);color:palette(highlighted-text);}"
        )
        panel = W.QWidget()
        grid = W.QGridLayout(panel)
        grid.setContentsMargins(10, 6, 10, 5)
        grid.setSpacing(6)
        grid.addWidget(W.QLabel("Color"), 0, 0, 1, 8)
        border = menu.palette().color(G.QPalette.WindowText).name()
        for i, k in enumerate(SWATCHES):
            b = W.QPushButton()
            b.setFixedSize(22, 22)
            b.setAccessibleName("Color " + str(k + 1))
            b.setCheckable(True)
            b.setChecked(k == self.n.get("color", 0) % 16)
            b.setStyleSheet(
                "QPushButton {border-radius:11px;border:2px solid transparent;background:"
                + COLORS[k]
                + ";} QPushButton:hover,QPushButton:checked {border-color:"
                + border
                + ";}"
            )
            b.clicked.connect(lambda checked=False, index=k: (menu.close(), self.color(index)))
            grid.addWidget(b, 1 + i // 8, i % 8)
        row = W.QHBoxLayout()
        ed = self.editor
        sel = ed.textCursor().hasSelection()
        rw = not ed.isReadOnly()
        for icon, name, fn, ok in [
            ("cut", "Cut", ed.cut, rw and sel),
            ("copy", "Copy", ed.copy, sel),
            ("paste", "Paste", ed.paste, rw and ed.canPaste()),
            ("undo", "Undo", ed.undo, rw and ed.document().isUndoAvailable()),
            ("redo", "Redo", ed.redo, rw and ed.document().isRedoAvailable()),
        ]:
            b = tool("edit-" + icon, name, lambda action=fn: (menu.close(), action()), name[0])
            b.setEnabled(ok)
            b.setAutoRaise(True)
            row.addWidget(b)
        grid.addLayout(row, 3, 0, 1, 8)
        action = W.QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        menu.addSeparator()
        menu.addAction("New note", self.m.new)
        menu.addAction("Duplicate", lambda: self.m.new(copy.deepcopy(self.n)))
        menu.addAction("Lock" if rw else "Unlock", self.lock)
        pin = menu.addAction("Always on top", self.pin)
        pin.setCheckable(True)
        pin.setChecked(self.n.get("on_top", False))
        menu.addAction("Smaller text", lambda: self.scale(-1))
        menu.addAction("Larger text", lambda: self.scale(1))
        if self.n.get("manual_height"):
            menu.addAction("Restore automatic height", self.auto_height)
        menu.addAction("Version history…", self.history)
        menu.addAction("Delete note…", lambda: self.m.remove(self))
        menu.addSeparator()
        self.m.add_actions(menu)
        return menu

    def closeEvent(self, e):
        if self.m.closing:
            e.accept()
        else:
            e.ignore()
            self.showMinimized()

    def moveEvent(self, e):
        self.n.update(x=self.x(), y=self.y())
        self.m.changed()

    def resizeEvent(self, e):
        if not self.first_resize and not self.autosizing and self.height() != e.oldSize().height():
            self.n["expanded_h"] = self.height()
        self.first_resize = False
        self.n.update(w=self.width(), h=self.height())
        self.arrange()
        if W.QApplication.platformName() == "xcb":
            edge = G.QPainterPath()
            edge.addRoundedRect(C.QRectF(self.rect()), 12, 12)
            self.setMask(G.QRegion(edge.toFillPolygon().toPolygon()))
        if not self.autosizing:
            self.queue_fit()
        self.m.changed()
