"""Status bar control and GUI-thread bridge for SQLShell MCP."""
import json
import os
import re
import secrets
import sys

from PyQt6.QtCore import Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QLabel,
                             QMenu, QMessageBox, QPlainTextEdit, QToolButton, QVBoxLayout)

from .mcp_server import MCPServer
from .mcp_tools import perform


def client_config(client, url, token):
    headers = {"Authorization": f"Bearer {token}"}
    if client == "Codex":
        return (f'[mcp_servers.sqlshell]\nurl = "{url}"\n'
                f'http_headers = {{ Authorization = "Bearer {token}" }}\n')
    if client == "OpenCode":
        settings = {"mcp": {"servers": {"sqlshell": {
            "type": "remote", "url": url, "headers": headers, "oauth": False}}}}
    else:
        settings = {"mcpServers": {"sqlshell": {
            "type": "http", "url": url, "headers": headers}}}
    return json.dumps(settings, indent=2)


class MCPControl(QToolButton):
    def __init__(self, window, port=8765):
        super().__init__(window)
        self.shell = window
        self.port = port
        self.worker = None
        self.busy = False
        self.token = os.environ.get("SQLSHELL_MCP_TOKEN") or secrets.token_urlsafe(32)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setAutoRaise(True)
        self.setStyleSheet("""
            QToolButton { color: white; padding: 3px 14px 3px 6px; border-radius: 4px; }
            QToolButton:hover, QToolButton:pressed { background: #465f76; }
            QToolButton::menu-indicator { image: none; }
            QMenu { background: white; color: #213447; border: 1px solid #bcc9d4; padding: 4px; }
            QMenu::item { padding: 6px 14px; }
            QMenu::item:selected { background: #e1effb; color: #154b77; }
            QMenu::item:disabled { color: #546779; }
            QMenu::separator { height: 1px; background: #dae2e8; margin: 4px; }
        """)
        self.actions_menu = QMenu(self)
        self.setMenu(self.actions_menu)
        self.set_state("Off")
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def set_state(self, state):
        running = state == "On"
        light = QPixmap(16, 16)
        light.fill(Qt.GlobalColor.transparent)
        painter = QPainter(light)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#16a34a" if running else "#dc3545"))
        painter.drawEllipse(2, 2, 12, 12)
        painter.end()
        self.setIcon(QIcon(light))
        self.setText(f"MCP {state}")
        menu = self.actions_menu
        menu.clear()
        if running:
            url = self.worker.url
            self.setToolTip(f"Listening on {url}. Click for connection settings.")
            menu.addAction("Stop MCP", self.stop)
            menu.addSeparator()
            menu.addAction(f"Copy URL  ·  {url}", lambda: self.copy(url))
            menu.addAction("Copy bearer token", lambda: self.copy(self.token))
            menu.addSeparator()
            menu.addAction("Private settings include the token").setEnabled(False)
            for client in ("Codex", "OpenCode", "Claude Code"):
                menu.addAction(f"Copy {client} config",
                               lambda checked=False, name=client:
                               self.copy(client_config(name, url, self.token)))
        elif state == "Off":
            self.setToolTip("Start a local MCP server for trusted AI clients")
            menu.addAction("Start MCP", self.start)
            menu.addSeparator()
            menu.addAction("Clients can read data and edit SQL").setEnabled(False)
            menu.addAction("Running SQL requires your approval").setEnabled(False)
        self.setEnabled(state in ("On", "Off"))

    def copy(self, value):
        QApplication.clipboard().setText(value)
        self.shell.statusBar().showMessage("Copied to clipboard", 2500)

    def start(self):
        if self.worker:
            return
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", self.token):
            QMessageBox.warning(self, "SQLShell MCP",
                                "Use 32–256 URL-safe characters in SQLSHELL_MCP_TOKEN.")
            return
        if sys.version_info < (3, 10):
            QMessageBox.warning(self, "SQLShell MCP", "MCP requires Python 3.10 or newer.")
            return
        self.set_state("Starting…")
        self.worker = MCPServer(self.token, self.port)
        self.worker.request.connect(self.handle)
        self.worker.ready.connect(self.started)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def started(self):
        if self.worker and not self.worker.isInterruptionRequested():
            self.set_state("On")

    def finished(self):
        error = self.worker.error
        self.worker.deleteLater()
        self.worker = None
        self.set_state("Off")
        if error:
            QMessageBox.warning(self, "SQLShell MCP", f"Failed to start MCP on port {self.port}.\n{error}")

    def stop(self):
        if self.worker:
            self.set_state("Stopping…")
            self.worker.stop()

    def shutdown(self):
        self.stop()
        if self.worker:
            self.worker.wait()

    def approve(self, sql):
        dialog = QDialog(self.shell)
        dialog.setWindowTitle("Run SQL from MCP?")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("This SQL can change data or access files. Results will be shared with the client."))
        preview = QPlainTextEdit()
        preview.setPlainText(sql)
        preview.setReadOnly(True)
        layout.addWidget(preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Yes |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Yes).setText("Run SQL")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(680, 380)
        QTimer.singleShot(55000, dialog.reject)
        return dialog.exec() == QDialog.DialogCode.Accepted

    @pyqtSlot(str, dict, object)
    def handle(self, operation, args, result):
        worker = self.sender()
        if result.done():
            return
        if (worker is not self.worker or worker.isInterruptionRequested() or self.busy
                or QApplication.activeModalWidget() or getattr(self.shell, "_refresh_in_progress", False)):
            result.set_exception(RuntimeError("SQLShell is busy or stopped"))
            return
        self.busy = True
        try:
            def confirm(sql):
                return self.approve(sql) and not result.done() and not worker.isInterruptionRequested()

            value = perform(self.shell, operation, args, confirm)
            if not result.done():
                result.set_result(value)
        except Exception as exc:
            if not result.done():
                result.set_exception(exc)
        finally:
            self.busy = False
