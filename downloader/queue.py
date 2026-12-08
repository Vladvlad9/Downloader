"""A single in-memory download queue shared by videos and photos."""

from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal


class DownloadQueue(QObject):
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.pending = deque()
        self.active = None
        self.closed = False

    def add(self, label, controller, start):
        self.pending.append((label, controller, start))
        self._advance()

    def attach(self, controller):
        controller.completed.connect(lambda *_: self._finished(controller))

    def clear(self):
        self.pending.clear()
        self.changed.emit()

    def stop(self):
        self.closed = True
        self.clear()
        if self.active:
            self.active[1].cancel()

    def _finished(self, controller):
        if self.active and self.active[1] is controller:
            self.active = None
            self.changed.emit()
            QTimer.singleShot(0, self._advance)

    def _advance(self):
        if not self.closed and self.active is None and self.pending:
            self.active = self.pending.popleft()
            self.changed.emit()
            self.active[2]()
        else:
            self.changed.emit()
