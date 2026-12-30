"""Non-blocking GitHub check and explicit approval of the downloaded commit."""

import os

from PyQt5 import QtCore as C, QtWidgets as W

import updater


class Updates:
    def __init__(self, manager):
        self.manager = manager
        self.process = None
        self.progress = None
        self.timeout = C.QTimer()
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.expire)
        manager.app.aboutToQuit.connect(self.cancel)

    def check(self):
        if self.process is not None:
            self.progress.raise_()
            self.progress.activateWindow()
            return
        self.timed_out = False
        dialog = self.progress = W.QProgressDialog(
            "Checking GitHub for Note Keep updates…", "Cancel", 0, 0
        )
        dialog.setWindowTitle("Note Keep · Updates")
        dialog.setMinimumDuration(0)
        dialog.setMinimumWidth(360)
        dialog.canceled.connect(self.cancel)
        dialog.show()
        process = self.process = C.QProcess()
        process.finished.connect(lambda code, status: self.done(process, code))
        process.errorOccurred.connect(
            lambda err: self.done(process, -1) if err == C.QProcess.FailedToStart else None
        )
        self.timeout.start(35000)
        process.start("/usr/bin/python3", ["-I", updater.__file__])

    def expire(self):
        if self.process:
            self.timed_out = True
            self.process.kill()

    def clear(self):
        self.timeout.stop()
        self.process.deleteLater()
        self.process = None
        self.progress.hide()
        self.progress.deleteLater()
        self.progress = None

    def cancel(self):
        if self.process:
            process = self.process
            self.clear()
            process.kill()
            process.waitForFinished(1000)

    def done(self, process, code):
        if self.process is not process:
            return
        self.clear()
        if self.manager.closing:
            return
        if self.timed_out:
            return self.manager.info("The GitHub check timed out. Please try again.")
        if code:
            error = bytes(process.readAllStandardError()).decode(errors="replace").strip()
            return self.manager.info(error or "Could not check for updates. Please try again.")
        try:
            self.offer(bytes(process.readAllStandardOutput()))
        except Exception as exc:
            self.manager.info(f"Could not update Note Keep.\n\n{exc}")

    def offer(self, payload):
        sha, files = updater.unpack(payload)
        updater.check_target(files)
        latest = files["revision"].decode().split()[-1]
        if updater.matches(files):
            return self.manager.info(
                f"Note Keep {latest} is up to date.\nGitHub · main · {sha[:12]}"
            )
        current = (updater.APP / "installed").read_text().split()[-1]
        installed_commit = updater.APP / "installed-commit"
        if installed_commit.is_file():
            current += " · " + installed_commit.read_text().strip()[:12]
        dialog = W.QMessageBox(
            W.QMessageBox.Question, "Note Keep · Updates", "Install the latest GitHub update?"
        )
        dialog.setInformativeText(
            f"Installed version {current}\nAvailable version {latest} · {sha[:12]}\n"
            f"{updater.REPO} · main\n\n"
            "Note Keep will save your notes and restart. Your settings and Keep connection will stay in place."
        )
        install = dialog.addButton("Update and restart", W.QMessageBox.AcceptRole)
        dialog.setDefaultButton(dialog.addButton("Cancel", W.QMessageBox.RejectRole))
        dialog.exec_()
        if dialog.clickedButton() != install or self.manager.closing:
            return
        backup = self.manager.backup_proc
        if self.manager.busy or (backup and backup.state() != C.QProcess.NotRunning):
            return self.manager.info("A sync or backup is in progress. Try again when it finishes.")
        if self.manager.flush():
            updater.install(files, sha, self.restart)

    def restart(self):
        args = ["/usr/bin/python3", "-I", str(updater.APP / "notes.py")]
        if self.manager.local_only:
            args.append("--without-keep")
        os.execv(args[0], args)
