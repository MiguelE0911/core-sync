"""Componentes compartidos por las secciones que consultan BOSGAME."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QPushButton, QTableWidget, QTableWidgetItem, QWidget

from app.session import Session
from core.result import OpResult
from core.units import or_na
from ui import dialogs, fluent, toast
from ui.fluent import FluentTable
from ui.theme import PALETTE, StatusBadge
from ui.workers import run_async


class NumItem(QTableWidgetItem):
    """Celda que ordena por valor numérico y muestra texto formateado."""

    def __init__(self, value, text: str | None = None):
        super().__init__(text if text is not None else or_na(value))
        self.value = value if value is not None else float("-inf")
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other):
        return self.value < other.value if isinstance(other, NumItem) else super().__lt__(other)


def make_table(headers: list[str], empty: str = "Sin datos todavía.", empty_icon: str = "list") -> QTableWidget:
    t = FluentTable(0, len(headers), empty, empty_icon)
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.horizontalHeader().setStretchLastSection(True)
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

    - remote_buttons: requieren sesión remota (PSRP o SSH).
    - local_buttons: funcionan sin sesión remota (p. ej. sondas desde el cliente); solo se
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
        # Botón que lanzó la operación en curso: muestra un anillo de progreso hasta que termina.
        self._pressed: tuple[QPushButton, float] | None = None
        self._busy_btn: QPushButton | None = None
        self._busy_icon = None
        self._spin = 0
        self._spin_timer = QTimer(self); self._spin_timer.setInterval(40); self._spin_timer.timeout.connect(self._spin_step)
        self._hooked: set[int] = set()
        session.connection_changed.connect(self._on_connection)

    # -- botón ocupado -------------------------------------------------------------------
    def _hook_buttons(self) -> None:
        for b in self.remote_buttons + self.local_buttons:
            if id(b) not in self._hooked:
                self._hooked.add(id(b))
                b.pressed.connect(lambda b=b: setattr(self, "_pressed", (b, time.monotonic())))

    def _start_busy_button(self) -> None:
        if not self._pressed or time.monotonic() - self._pressed[1] > 1.5:
            return
        b = self._pressed[0]
        self._pressed = None
        self._busy_btn, self._busy_icon = b, b.icon()
        b.setProperty("busy", True)
        self._spin_step()
        if fluent.animations_enabled():
            self._spin_timer.start()

    def _spin_step(self) -> None:
        if self._busy_btn is not None:
            self._spin = (self._spin + 30) % 360
            self._busy_btn.setIcon(fluent.spinner_icon(self._spin, PALETTE["accent"]))

    def _stop_busy_button(self) -> None:
        self._spin_timer.stop()
        b, self._busy_btn = self._busy_btn, None
        if b is not None:
            b.setProperty("busy", False)
            b.setIcon(self._busy_icon if self._busy_icon is not None else fluent.QIcon())
            self._busy_icon = None

    # -- avisos -------------------------------------------------------------------------
    _QUIET = ("Listar", "Ver ", "Vista previa", "Consultar", "Analizar", "Explorar", "Lectura", "Examinar",
              "Comprobar", "Sincronizar historial", "Puerto de práctica · 1", "Puerto de práctica · 2", "Puerto de práctica · estado")

    def _notify(self, ops: list[OpResult]) -> None:
        """Aviso flotante para operaciones que cambian algo y para cualquier error (las consultas no avisan)."""
        op = next((o for o in ops if o.error), ops[-1])
        if isinstance(op.data, dict) and op.data.get("conflicto"):
            return  # nombre existente: la sección pregunta qué hacer con un diálogo
        if not op.error and (op.action_name.startswith(self._QUIET) or op.action not in self.MUTATING | {19, 25}):
            return
        kind = "error" if op.error else ("ok" if op.verified else "warn")
        text = op.error or op.message or op.status
        first = text.split(". ")[0]
        toast.show(kind, op.action_name, (first if len(first) <= 160 else first[:157] + "…")
                   + ("" if first == text or len(first) > 160 else "."))

    def _on_connection(self, *_args) -> None:
        self._hook_buttons()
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
        self._start_busy_button()
        self._on_connection()
        run_async(fn, self.session, *args, on_done=lambda r: self._finish(r, on_done, always), on_fail=self._fail,
                  on_progress=on_progress, label=busy_text, **kwargs)

    def _finish(self, result, on_done, always: bool = False) -> None:
        self._busy = False
        self._stop_busy_button()
        self._on_connection()
        ops: list[OpResult] = result if isinstance(result, list) else [result]
        try:
            self._notify(ops)
        except Exception:  # noqa: BLE001 - un aviso nunca debe interrumpir la operación
            pass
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
        self._stop_busy_button()
        self.session.timeout_scale = 1.0
        self._on_connection()
        self.status.set_status("error", f"Error: {e}")
        toast.show("error", "La operación no terminó", str(e))
