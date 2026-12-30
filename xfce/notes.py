#!/usr/bin/python3
"""XFCE/X11 front end for MaglioloLeonardo's gnome-sticky-notes-keep."""
import fcntl
import json
import os
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from PyQt5 import QtCore as C
from PyQt5 import QtGui as G
from PyQt5 import QtWidgets as W

os.umask(0o077)
ROOT = Path(__file__).resolve().parent
SHARE = Path.home() / ".local/share"
DATA = SHARE / "sticky-notes"
STORE = DATA / "notes.json"
HISTORY = DATA / "versions.sqlite3"
VERSION_LIMIT = 120
KEEP = SHARE / "sticky-notes-keep"
CRED = KEEP / "credentials.json"
ENV = KEEP / "xfce-venv/bin/python"
ICON = ROOT / "note.svg"
# -I omits the script directory. Import only the installed sibling module.
sys.path.insert(0, str(ROOT))
from drag import Drags
from sheet import COLORS, Note
from trash import LIMIT, TrashWindow, VersionWindow
from updates_ui import Updates

START = Path.home() / ".config/autostart/it.stickynotes.Keep.desktop"


def timer(ms, fn, single=False):
    t = C.QTimer()
    t.setInterval(ms)
    t.setSingleShot(single)
    t.timeout.connect(fn)
    if not single:
        t.start()
    return t


def load_store():
    if not STORE.exists():
        if (KEEP / "state.json").is_file():
            raise ValueError("Restore notes.json from a backup before reconnecting Keep.")
        return dict(version=1, hidden=False, next_id=1, notes=[], trash=[])
    d = json.loads(STORE.read_text())
    if not isinstance(d.get("notes"), list) or not isinstance(d.get("trash", []), list):
        raise ValueError("Invalid note storage format.")
    d.setdefault("trash", [])
    ids = [n["id"] for n in d["notes"] + d["trash"]]
    if len(set(ids)) != len(ids) or not all(isinstance(i, int) and i > 0 for i in ids):
        raise ValueError("Invalid note IDs.")
    d["next_id"] = max(d.get("next_id", 1), max(ids, default=0) + 1)
    return d


def save_store(d):
    with tempfile.NamedTemporaryFile("w", dir=DATA, delete=False) as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, STORE)


def snapshot(note):
    # Exclude window geometry, locks, sync metadata and the note ID.
    return dict(
        text=note.get("text", ""),
        spans=note.get("spans", []),
        sizes=note.get("sizes", []),
        size=note.get("size", 13),
        color=note.get("color", 0),
    )


class Versions:
    """Local only. Keep and the ordinary notes.json backups never read this database."""

    def open(self):
        db = sqlite3.connect(HISTORY, timeout=0.25)
        db.execute(
            """CREATE TABLE IF NOT EXISTS versions (
            id INTEGER PRIMARY KEY, note INTEGER NOT NULL,
            saved_at INTEGER NOT NULL, content TEXT NOT NULL)"""
        )
        db.execute("CREATE INDEX IF NOT EXISTS by_note ON versions(note, id)")
        return db

    def capture(self, notes):
        with closing(self.open()) as db, db:
            for note in notes:
                key = note["id"]
                content = snapshot(note)
                last = db.execute(
                    "SELECT content FROM versions WHERE note=? ORDER BY id DESC LIMIT 1",
                    (key,),
                ).fetchone()
                if last and json.loads(last[0]) == content:
                    continue
                if not last and not content["text"]:
                    continue
                db.execute(
                    "INSERT INTO versions(note, saved_at, content) VALUES (?, ?, ?)",
                    (key, int(time.time()), json.dumps(content, ensure_ascii=False)),
                )
                db.execute(
                    """DELETE FROM versions WHERE note=? AND id <= (
                       SELECT id FROM versions WHERE note=? ORDER BY id DESC LIMIT 1 OFFSET ?
                    )""",
                    (key, key, VERSION_LIMIT),
                )

    def read(self, key):
        with closing(self.open()) as db:
            return [
                (saved, json.loads(body))
                for saved, body in db.execute(
                    "SELECT saved_at, content FROM versions WHERE note=? ORDER BY id DESC",
                    (key,),
                )
            ]

    def forget(self, ids):
        with closing(self.open()) as db, db:
            db.executemany("DELETE FROM versions WHERE note=?", [(key,) for key in ids])


class Manager:
    def __init__(self, app):
        self.app = app
        self.drags = Drags(app)
        self.local_only = "--without-keep" in sys.argv
        self.windows = {}
        self.closing = False
        self.busy = None
        self.pending = False
        self.in_error = False
        self.data = load_store()
        self.state = (
            "Sign in again"
            if (KEEP / "auth-expired.txt").is_file()
            else ("Sync now" if CRED.is_file() else "Connect Keep")
        )
        self.versions = Versions()
        self.expired = set()
        self.version_timer = timer(120000, self.record_versions)
        self.version_timer.setTimerType(C.Qt.PreciseTimer)
        self.saver = timer(300, self.flush, True)
        self.push = timer(2100, self.sync, True)
        self.pull = timer(30000, self.sync)
        self.snap = timer(900000, self.backup)
        self.raise_timer = timer(1200, self.check_raise)
        self.watchdog = timer(120000, self.stop_worker, True)
        self.backup_proc = None
        self.trash_window = None
        self.tray_bin = None
        self.updates = Updates(self)
        self.tray = None
        if W.QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = W.QSystemTrayIcon(G.QIcon(str(ICON)), app)
            self.tray_menu = W.QMenu()
            self.build_tray()
            self.tray_menu.aboutToShow.connect(self.build_tray)
            self.tray.setContextMenu(self.tray_menu)
            self.tray.activated.connect(self.tray_click)
            self.tray.setToolTip("Note Keep · " + self.state)
            self.tray.show()
        for n in self.data["notes"]:
            self.open_note(n)
        if not self.windows:
            self.new()
        self.flush()
        self.record_versions()
        self.backup()
        if CRED.is_file():
            C.QTimer.singleShot(800, self.sync)
        elif "--connect-keep" in sys.argv and "--autostart" not in sys.argv:
            C.QTimer.singleShot(350, self.connect_keep)
        app.aboutToQuit.connect(self.quit)
        app.commitDataRequest.connect(lambda session: self.flush())
        app.screenRemoved.connect(lambda s: C.QTimer.singleShot(800, self.clamp_all))

    def tray_click(self, reason):
        if reason == W.QSystemTrayIcon.Trigger:
            self.toggle_visible()

    def toggle_visible(self):
        if any(w.isVisible() and not w.isMinimized() for w in self.windows.values()):
            for w in self.windows.values():
                w.hide()
        else:
            self.reveal()

    def build_tray(self):
        self.tray_menu.clear()
        self.tray_menu.addAction("New note", self.new)
        self.tray_bin = self.tray_menu.addAction(self.trash_text(), self.show_trash)
        self.tray_menu.addAction("Show or hide notes", self.toggle_visible)
        self.add_actions(self.tray_menu, tray=True)

    def add_actions(self, menu, tray=False):
        if not tray:
            menu.addAction(self.trash_text(), self.show_trash)
        menu.addAction("Show all notes", self.reveal)
        if not self.local_only:
            menu.addAction("Google Keep · " + self.state, self.action)
            if CRED.is_file():
                menu.addAction("Sign in again…", self.connect_keep)
        menu.addAction("Back up now", self.backup)
        menu.addAction("Check for updates…", self.updates.check)
        menu.addAction("Help and startup", self.help)
        menu.addAction("Save and quit", W.QApplication.quit)

    def parent(self):
        return next(
            (w for w in self.windows.values() if w.isActiveWindow()),
            next(iter(self.windows.values()), None),
        )

    def info(self, msg):
        W.QMessageBox.information(self.parent(), "Note Keep", msg)

    def help(self):
        active = START.is_file() and "Hidden=true" not in START.read_text()
        self.info(
            f"Note Keep {self.app.applicationVersion()} · XFCE\n\n"
            + ("Launch at login is enabled." if active else "Launch at login is disabled.")
            + "\n\nIn XFCE, open Session and Startup → Application Autostart to change this.\n\n"
            "Notes are saved on this computer and backed up every 15 minutes.\n"
            "Ctrl+N creates a note. Ctrl+Shift+H opens its local version history. Ctrl+Shift+T opens Trash. Right-click for colors, updates and Google Keep.\n\n"
            "Keep syncs only notes created here. Deleting a linked note moves it to Trash in both apps."
        )

    def check_raise(self):
        request = DATA / "show-trash"
        if request.exists():
            request.unlink(missing_ok=True)
            self.show_trash()
        path = DATA / "show-xfce"
        if path.exists():
            path.unlink(missing_ok=True)
            self.reveal()

    def reveal(self):
        for w in self.windows.values():
            w.showNormal()
            w.raise_()
        if self.windows:
            self.parent().activateWindow()

    def clamp_all(self):
        for w in self.windows.values():
            w.clamp()

    def open_note(self, n):
        w = Note(self, n)
        self.windows[n["id"]] = w
        w.show()

    def new(self, duplicate=None):
        k = self.data["next_id"]
        n = dict(
            id=k,
            text="",
            w=230,
            h=180,
            size=13,
            color=len(self.data["notes"]) % len(COLORS),
            spans=[],
            sizes=[],
            workspace=0,
            homes={},
            on_top=False,
            locked=False,
        )
        if isinstance(duplicate, dict):
            n.update(duplicate, id=k, homes={}, locked=False)
        area = (self.app.screenAt(G.QCursor.pos()) or self.app.primaryScreen()).availableGeometry()
        obstacles = [w.geometry().adjusted(-15, -15, 15, 15) for w in self.windows.values()]
        choices = [
            C.QPoint(x, y)
            for y in range(area.top() + 16, area.bottom() - n["h"] + 1, n["h"] + 16)
            for x in range(area.left() + 16, area.right() - n["w"] + 1, n["w"] + 16)
        ]
        choices.sort(key=lambda pos: (pos - G.QCursor.pos()).manhattanLength())
        origin = next(
            (
                pos
                for pos in choices
                if not any(r.intersects(C.QRect(pos, C.QSize(n["w"], n["h"]))) for r in obstacles)
            ),
            area.topLeft() + C.QPoint(24, 24) * ((k - 1) % 8 + 1),
        )
        n.update(x=origin.x(), y=origin.y())
        self.data["next_id"] = k + 1
        self.data["notes"].append(n)
        self.open_note(n)
        self.changed(bool(n["text"]))

    def discard(self, w):
        self.data["notes"].remove(w.n)
        w.n["deleted_at"] = int(time.time())
        trash = self.data["trash"] + [w.n]
        self.expired.update(n["id"] for n in trash[:-LIMIT])
        self.data["trash"] = trash[-LIMIT:]
        self.windows.pop(w.n["id"])
        w.hide()
        w.deleteLater()
        self.refresh_trash()

    def remove(self, w):
        msg = "Move this note to Trash? If linked, it will also move to Trash in Google Keep."
        if (
            W.QMessageBox.question(
                w, "Delete note", msg, W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No
            )
            != W.QMessageBox.Yes
        ):
            return
        if w.n["id"] not in self.windows:
            return
        self.discard(w)
        if not self.windows:
            self.new()
        self.changed(True)
        self.flush()

    def trash_text(self):
        return f"Trash ({len(self.data['trash'])})"

    def refresh_trash(self):
        if self.tray_bin is not None:
            self.tray_bin.setText(self.trash_text())
        if self.trash_window is not None:
            self.trash_window.refresh()

    def show_trash(self):
        if self.trash_window is None:
            self.trash_window = TrashWindow(self)
        window = self.trash_window
        if not window.isVisible():
            window.search.clear()
        window.refresh()
        window.showNormal()
        window.raise_()
        window.activateWindow()
        window.focus_search()

    def restore_many(self, ids):
        selected = [n for n in self.data["trash"] if n["id"] in ids]
        if not selected:
            return
        self.data["trash"] = [n for n in self.data["trash"] if n["id"] not in ids]
        for n in selected:
            n.pop("deleted_at", None)
            self.data["notes"].append(n)
            self.open_note(n)
        self.refresh_trash()
        self.changed(True)
        self.flush()
        if len(selected) == 1:
            w = self.windows[selected[0]["id"]]
            w.raise_()
            w.activateWindow()

    def purge(self, ids):
        # Only purge IDs confirmed in the dialog. New incoming deletions
        # while the user is deciding must remain recoverable.
        previous = self.data["trash"]
        self.data["trash"] = [n for n in previous if n["id"] not in ids]
        if not self.flush():
            self.data["trash"] = previous
        else:
            self.expired.update(n["id"] for n in previous if n["id"] in ids)
            self.purge_versions()
        self.refresh_trash()

    def purge_versions(self):
        if self.expired:
            try:
                self.versions.forget(self.expired)
                self.expired.clear()
            except sqlite3.Error:
                self.set_status("Could not remove local versions")

    def record_versions(self):
        try:
            self.versions.capture(self.data["notes"])
        except (sqlite3.Error, ValueError):
            self.set_status("Could not save version history")

    def show_versions(self, key):
        window = self.windows.get(key)
        if not window:
            return
        try:
            entries = self.versions.read(key)
        except (sqlite3.Error, ValueError):
            return self.info(
                "Could not open local version history. Check disk space and permissions."
            )
        dialog = VersionWindow(window.n, snapshot(window.n), entries, VERSION_LIMIT)
        if dialog.exec_() == W.QDialog.Accepted and self.windows.get(key) is window:
            self.restore_version(window, dialog.selected())
        dialog.deleteLater()

    def restore_version(self, window, content):
        note = window.n
        previous = snapshot(note)
        if note.get("locked") or previous == content or self.windows.get(note["id"]) is not window:
            return
        # A restore can happen before the next timer tick. Save any pending
        # edits first, even if the oldest row is evicted by this write.
        try:
            self.versions.capture([note])
        except (sqlite3.Error, ValueError):
            return self.info("Could not save the current version. Your note was left unchanged.")
        note.update(content)
        if not self.flush():
            note.update(previous)
            return
        window.editor.load()
        window.ribbon.refresh()
        window.update()
        window.queue_fit()
        self.push.start()

    def changed(self, content=False):
        if self.closing:
            return
        self.saver.start()
        if content:
            self.push.start()

    def flush(self):
        self.saver.stop()
        try:
            save_store(self.data)
        except OSError:
            if not self.in_error:
                self.in_error = True
                W.QMessageBox.critical(
                    self.parent(),
                    "Note Keep",
                    "Could not save your notes. Check disk space and file permissions before quitting.",
                )
            return False
        self.in_error = False
        self.purge_versions()
        return True

    def backup(self):
        if self.backup_proc and self.backup_proc.state() != C.QProcess.NotRunning:
            return
        if self.saver.isActive() and not self.flush():
            return
        p = self.backup_proc = C.QProcess()
        p.finished.connect(lambda code, status: self.set_status("Backup failed") if code else None)
        p.start(str(ROOT / "kit/bin/sticky-notes-backup"), [])

    def quit(self):
        self.closing = True
        self.flush()
        if self.busy and not self.busy.waitForFinished(1800):
            self.stop_worker()
        if self.backup_proc:
            self.backup_proc.waitForFinished(1500)

    def set_status(self, s):
        self.state = s
        if self.tray:
            self.tray.setToolTip("Note Keep · " + s)

    def action(self):
        if not CRED.is_file() or (KEEP / "auth-expired.txt").is_file() or not ENV.exists():
            self.connect_keep()
        else:
            self.sync()

    def connect_keep(self):
        if self.busy:
            return
        self.set_status("Setting up Keep…")
        self.worker("prepare")

    def login(self):
        d = W.QDialog(self.parent())
        d.setWindowTitle("Note Keep  ·  Connect Google Keep")
        d.setMinimumWidth(465)
        d.setStyleSheet(
            'QDialog {background:#f8f8fb;} QLabel {color:#282939;font:14px "DejaVu Sans";letter-spacing:0;} QLineEdit {color:#252936;background:white;border:1px solid #c5c6d5;border-radius:5px;padding:8px;font-size:14px;} QLineEdit:focus {border:1px solid #2763be;} QPushButton {padding:7px 12px;}'
        )
        layout = W.QVBoxLayout(d)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        helptext = W.QLabel(
            "<b>Sign in with gkeepapi</b><br><br>"
            'In a private browser window, open <a href="https://accounts.google.com/EmbeddedSetup">Google EmbeddedSetup</a>. '
            "Sign in and accept. Press Ctrl+Shift+I. Under Application or Storage, find the <b>oauth_token</b> cookie for accounts.google.com. "
            "Paste its value here right away. Do not enter your password.<br><br>"
            "This app uses an unofficial service. The long-lived token grants broad access to your Google account. "
            "The token and note cache are stored locally in files private to your user account.<br><br>"
            "Notes created on this desktop will sync with Keep, including deletions."
        )
        helptext.setOpenExternalLinks(True)
        helptext.setWordWrap(True)
        helptext.setMaximumWidth(435)
        layout.addWidget(helptext)
        email = W.QLineEdit()
        email.setPlaceholderText("Google email address")
        token = W.QLineEdit()
        token.setEchoMode(W.QLineEdit.Password)
        token.setPlaceholderText("Temporary oauth_token value")
        layout.addWidget(email)
        layout.addWidget(token)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Cancel | W.QDialogButtonBox.Ok)
        buttons.button(W.QDialogButtonBox.Ok).setText("Connect and sync")
        buttons.button(W.QDialogButtonBox.Cancel).setText("Cancel")
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        buttons.button(W.QDialogButtonBox.Ok).setStyleSheet(
            "background:#2857a1;color:white;font-weight:bold;border-radius:5px;"
        )
        layout.addWidget(buttons)
        if (
            d.exec_() == W.QDialog.Accepted
            and "@" in email.text()
            and token.text().strip().startswith("oauth2_")
        ):
            self.set_status("Signing in…")
            self.worker("login", dict(email=email.text().strip(), oauth_token=token.text().strip()))
        else:
            if d.result() == W.QDialog.Accepted:
                self.info("Check your email address and the oauth_token cookie.")
            self.set_status("Sync now" if CRED.is_file() else "Connect Keep")
        token.clear()
        d.deleteLater()

    def sync(self):
        if (
            self.local_only
            or self.closing
            or not CRED.is_file()
            or (KEEP / "auth-expired.txt").is_file()
        ):
            return
        if self.busy:
            self.pending = True
            return
        if not ENV.exists():
            self.set_status("Set up Keep")
            return
        if (self.saver.isActive() and not self.flush()) or self.in_error:
            return
        self.before = {str(n["id"]): n["text"] for n in self.data["notes"]}
        self.set_status("Syncing…")
        self.worker("sync")

    def stop_worker(self):
        if self.busy:
            self.busy.kill()
            self.busy.waitForFinished(1000)

    def worker(self, mode, payload=None):
        p = self.busy = C.QProcess()
        p.finished.connect(lambda *a: self.finished(p, mode))
        p.errorOccurred.connect(
            lambda err: self.finished(p, mode) if err == C.QProcess.FailedToStart else None
        )
        self.watchdog.start()
        p.start(
            "/usr/bin/python3" if mode == "prepare" else str(ENV),
            ["-I", str(ROOT / "bridge.py"), mode],
        )
        if payload:
            p.write(json.dumps(payload).encode())
        p.closeWriteChannel()

    def finished(self, p, mode):
        if self.busy is not p:
            return
        self.watchdog.stop()
        self.busy = None
        try:
            out = json.loads(bytes(p.readAllStandardOutput()))
        except ValueError:
            out = {"error": mode}
        p.deleteLater()
        if self.closing:
            return
        if mode == "prepare":
            if out.get("ready"):
                self.login()
            else:
                self.set_status("Retry Keep")
                self.info(
                    "Could not install the Keep libraries. Check your connection and try again. Your local notes are still available."
                )
        elif mode == "login":
            if out.get("ok"):
                self.sync()
            else:
                self.set_status("Retry Keep")
                self.info(
                    "A different account is already connected."
                    if out.get("error") == "account"
                    else "Sign-in failed. Check your connection and try again with a new oauth_token."
                )
        elif "error" in out:
            self.set_status(
                {"auth": "Sign in again", "network": "Offline"}.get(out["error"], "Retry Keep")
            )
        else:
            self.merge(out)
            self.set_status("Keep  ·  " + C.QTime.currentTime().toString("HH:mm"))
        if self.pending:
            self.pending = False
            self.push.start()

    def merge(self, out):
        for key in list(out["texts"]) + out["remove"]:
            w = self.windows.get(int(key))
            if not w or w.n["text"] != self.before.get(key):
                self.pending = True
                continue
            if key in out["remove"]:
                self.discard(w)
            else:
                text, spans, sizes = out["texts"][key]
                w.n.update(text=text, spans=spans, sizes=sizes)
                w.editor.load()
                w.queue_fit()
                w.ribbon.refresh()
        if not self.windows:
            self.new()
        if out["texts"] or out["remove"]:
            self.flush()


def main():
    app = W.QApplication(sys.argv)
    app.setApplicationName("Note Keep")
    app.setApplicationVersion((ROOT / "revision").read_text().split()[-1])
    app.setDesktopFileName("it.stickynotes.Keep")
    app.setWindowIcon(G.QIcon(str(ICON)))
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    if not G.QIcon.themeName():
        G.QIcon.setThemeName("Adwaita")
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (DATA / "xfce.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if "--autostart" not in sys.argv:
            (DATA / ("show-trash" if "--trash" in sys.argv else "show-xfce")).touch()
        return 0
    try:
        app.manager = Manager(app)
        if "--trash" in sys.argv:
            app.manager.show_trash()
    except Exception as exc:
        W.QMessageBox.critical(
            None,
            "Note Keep",
            "Could not open your notes. Your data file is unchanged.\n" + str(exc),
        )
        return 1
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
