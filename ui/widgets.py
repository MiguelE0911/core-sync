"""Componentes compartidos por las secciones que consultan BOSGAME."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QTableWidget, QTableWidgetItem, QWidget

from app.session import Session
from core.result import OpResult
from core.units import or_na
from ui import dialogs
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
    t.setAlternatingRowColors(True)
    t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    return t


def selection_label() -> QLabel:
    """Etiqueta bajo una tabla que dice qué elemento está seleccionado."""
    l = QLabel("Ningún elemento seleccionado")
    l.setObjectName("selection")
    l.setWordWrap(True)
    return l


def bind_selection(table: QTableWidget, label: QLabel, describe: Callable[[int], str | None],
                   on_change: Callable[[], None] | None = None) -> Callable[[], None]:
    """Mantiene `label` con el texto de la fila seleccionada (describe(fila) → texto o None)."""
    def update(*_args) -> None:
        row = table.currentRow() if table.selectedItems() else -1
        text = describe(row) if row >= 0 else None
        label.setText(f"Seleccionado: {text}" if text else "Ningún elemento seleccionado")
        if on_change:
            on_change()
    table.itemSelectionChanged.connect(update)
    update()
    return update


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
    # Acciones que modifican BOSGAME: tras un timeout hay que comprobar antes de repetirlas.
    MUTATING = {2, 4, 14, 15, 17, 18, 20, 21, 22, 23, 24}

    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.remote_buttons: list[QPushButton] = []
        self.local_buttons: list[QPushButton] = []
        # botón → condición extra para habilitarlo (p. ej. «hay una fila seleccionada»)
        self.guards: dict[QPushButton, Callable[[], bool]] = {}
        self.status = StatusBadge()
        self._busy = False
        self._last: tuple | None = None
        session.connection_changed.connect(self._on_connection)

    def _on_connection(self, *_args) -> None:
        connected = self.session.connected
        for b in self.remote_buttons:
            guard = self.guards.get(b)
            allowed = guard() if guard else True
            b.setEnabled(connected and not self._busy and allowed)
            b.setToolTip("" if connected and allowed else
                         ("Requiere conexión activa con BOSGAME." if not connected else "Selecciona un elemento de la lista."))
        for b in self.local_buttons:
            guard = self.guards.get(b)
            b.setEnabled(not self._busy and (guard() if guard else True))
        if not connected and not self._busy and self.show_disconnected:
            self.status.set_status("desconectado", "Sin conexión")

    def launch(self, fn, *args, on_done, busy_text: str = "Consultando…", always: bool = False,
               on_progress=None, **kwargs) -> None:
        """Ejecuta fn(session, *args, **kwargs) en segundo plano. Acepta un OpResult o una lista de ellos."""
        self._last = (fn, args, on_done, busy_text, always, on_progress, kwargs)
        self._busy = True
        self.status.set_status("conectando", busy_text)
        self._on_connection()
        run_async(fn, self.session, *args, on_done=lambda r: self._finish(r, on_done, always), on_fail=self._fail,
                  on_progress=on_progress, label=busy_text, **kwargs)

    def _finish(self, result, on_done, always: bool = False) -> None:
        self._busy = False
        self._on_connection()
        ops: list[OpResult] = result if isinstance(result, list) else [result]
        error = next((o.error for o in ops if o.error), "")
        last = ops[-1]
        key = "error" if error else last.status
        self.status.set_status(key, f"{key.capitalize()} · {last.finished_at:%H:%M:%S}"
                               + (f" · {error}" if error else ""))
        timed = next((o for o in ops if o.timed_out), None)
        if not timed:
            self.session.timeout_scale = 1.0
        if always or not error:
            on_done(result)
        if timed:
            self._offer_retry(timed)

    def _offer_retry(self, op: OpResult) -> None:
        """Timeout: avisa y permite repetir la operación con el doble de espera."""
        if not self._last or self.session.timeout_scale >= 8:
            self.session.timeout_scale = 1.0
            return
        if dialogs.timeout_retry(self, op.action_name, op.timeout_s or 60, op.action in self.MUTATING):
            fn, args, on_done, busy_text, always, on_progress, kwargs = self._last
            self.session.timeout_scale *= 2
            self.launch(fn, *args, on_done=on_done, busy_text=busy_text, always=always, on_progress=on_progress,
                        **kwargs)
        else:
            self.session.timeout_scale = 1.0

    def _fail(self, e: Exception) -> None:
        self._busy = False
        self.session.timeout_scale = 1.0
        self._on_connection()
        self.status.set_status("error", f"Error: {e}")
