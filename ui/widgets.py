"""Componentes compartidos por las secciones que consultan BOSGAME."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTableWidget, QTableWidgetItem, QWidget

from app.session import Session
from core.result import OpResult
from core.units import or_na
from ui.theme import StatusBadge
from ui.workers import run_async


class NumItem(QTableWidgetItem):
    """Celda que ordena por valor numérico y muestra texto formateado."""

    def __init__(self, value, text: str | None = None):
        super().__init__(text if text is not None else or_na(value))
        self.value = value if value is not None else float("-inf")
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other):
        return self.value < other.value if isinstance(other, NumItem) else super().__lt__(other)


def make_table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def hms(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%H:%M:%S")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "?"


class ConnectedSection(QWidget):
    """Base: deshabilita los botones remotos sin conexión y muestra el estado de cada consulta.

    - remote_buttons: requieren sesión SSH.
    - local_buttons: funcionan sin SSH (p. ej. sondas desde el cliente); solo se
      deshabilitan mientras hay una operación en curso.
    """

    show_disconnected = True  # mostrar "Sin conexión" en el estado al desconectar

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.remote_buttons: list[QPushButton] = []
        self.local_buttons: list[QPushButton] = []
        self.status = StatusBadge()
        self._busy = False
        session.connection_changed.connect(self._on_connection)

    def _on_connection(self, *_args) -> None:
        connected = self.session.connected
        for b in self.remote_buttons:
            b.setEnabled(connected and not self._busy)
            b.setToolTip("" if connected else "Requiere conexión activa con BOSGAME.")
        for b in self.local_buttons:
            b.setEnabled(not self._busy)
        if not connected and not self._busy and self.show_disconnected:
            self.status.set_status("desconectado", "Sin conexión")

    def launch(self, fn, *args, on_done, busy_text: str = "Consultando…", always: bool = False,
               on_progress=None, **kwargs) -> None:
        """Ejecuta fn(session, *args, **kwargs) en segundo plano. Acepta un OpResult o una lista de ellos."""
        self._busy = True
        self.status.set_status("conectando", busy_text)
        self._on_connection()
        run_async(fn, self.session, *args, on_done=lambda r: self._finish(r, on_done, always), on_fail=self._fail,
                  on_progress=on_progress, **kwargs)

    def _finish(self, result, on_done, always: bool = False) -> None:
        self._busy = False
        self._on_connection()
        ops: list[OpResult] = result if isinstance(result, list) else [result]
        error = next((o.error for o in ops if o.error), "")
        last = ops[-1]
        key = "error" if error else last.status
        self.status.set_status(key, f"{key.capitalize()} · {last.finished_at:%H:%M:%S}"
                               + (f" · {error}" if error else ""))
        if always or not error:
            on_done(result)

    def _fail(self, e: Exception) -> None:
        self._busy = False
        self._on_connection()
        self.status.set_status("error", f"Error: {e}")
