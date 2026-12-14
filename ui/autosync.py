"""Historial siempre sincronizado: tras cada operación sube lo pendiente a actividad.csv de BOSGAME.

Espera unos segundos sin operaciones nuevas (para agrupar) y usa la misma subida sin duplicados que la
acción 24 (`history.sync_pass`). No registra filas propias. Si falla, las filas siguen pendientes y se
reintentará con la siguiente operación o al reconectar; la acción 24 manual se mantiene.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from app.session import Session
from ops import history
from ui.workers import run_async

DELAY_MS = 4000


class AutoSync(QObject):
    state_changed = Signal(int, str)  # (pendientes, último error)

    def __init__(self, session: Session, delay_ms: int = DELAY_MS, runner=run_async):
        super().__init__()
        self.session = session
        self._runner = runner
        self._running = False
        self._again = False
        self.last_error = ""
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(delay_ms)
        self.timer.timeout.connect(self.run)
        session.operation_recorded.connect(lambda _op: self.schedule())
        session.connection_changed.connect(lambda up: self.schedule() if up else self._emit())

    def pending(self) -> int:
        try:
            return len(self.session.log.pending_ids())
        except OSError:
            return 0

    def _emit(self) -> None:
        self.state_changed.emit(self.pending(), self.last_error)

    def schedule(self) -> None:
        self._emit()
        if self.session.config.ui.auto_sync:
            self.timer.start()  # reinicia la espera: agrupa varias operaciones seguidas

    def _ready(self) -> bool:
        if not (self.session.connected and self.session.config.student.complete):
            return False
        return self.pending() > 0

    def run(self) -> None:
        if self._running:
            self._again = True
            return
        if not self._ready():
            self._emit()
            return
        self._running = True
        self._runner(history.sync_pass, self.session, on_done=self._done, on_fail=self._fail, track=False)

    def _done(self, _summary) -> None:
        self.last_error = ""
        self._finish()

    def _fail(self, e: Exception) -> None:
        self.last_error = str(e)
        self._finish()

    def _finish(self) -> None:
        self._running = False
        self._emit()
        if self._again:
            self._again = False
            self.schedule()
