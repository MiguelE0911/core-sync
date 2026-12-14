"""Asistente «Cerrar turno»: lista de verificación que se completa paso a paso (ops/shift.py)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from app.session import Session
from ops import shift
from ui import fluent, toast
from ui.theme import PALETTE
from ui.workers import run_async

_ICON = {shift.OK: ("check_circle", "ok"), shift.WARN: ("warning", "warn"), shift.ERROR: ("error", "error"),
         shift.SKIP: ("info", "text_3")}


class ShiftDialog(QDialog):
    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle("Cerrar turno")
        self.setMinimumWidth(560)
        title = fluent.label("Cerrar turno", "subtitle")
        intro = fluent.label("Deja BOSGAME listo para el siguiente turno: el servicio autorizado en Running con su "
                             "puerto accesible, el historial y el informe guardados (local y en BOSGAME) y las "
                             "conexiones remotas cerradas. No borra nada.", "muted", wrap=True)
        grid = QGridLayout(); grid.setHorizontalSpacing(12); grid.setVerticalSpacing(10)
        self.icons: list[QLabel] = []
        self.details: list[QLabel] = []
        for i, name in enumerate(shift.STEPS):
            ic = QLabel(); ic.setPixmap(fluent.glyph_pixmap("clock", PALETTE["text_3"], 18))
            n = QLabel(name); n.setStyleSheet("font-weight: 600;")
            d = fluent.label("Pendiente", "caption", wrap=True)
            grid.addWidget(ic, i * 2, 0, 2, 1, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(n, i * 2, 1); grid.addWidget(d, i * 2 + 1, 1)
            self.icons.append(ic); self.details.append(d)
        grid.setColumnStretch(1, 1)
        self.result = fluent.label("", None, wrap=True)
        self.btn_start = fluent.button("Cerrar turno", "lock", "accent")
        self.btn_close = fluent.button("Cerrar", None)
        self.btn_start.clicked.connect(lambda: self.start())
        self.btn_close.clicked.connect(lambda: self.accept())
        bar = QHBoxLayout(); bar.addStretch(); bar.addWidget(self.btn_start); bar.addWidget(self.btn_close)
        lay = QVBoxLayout(self); lay.setSpacing(12)
        lay.addWidget(title); lay.addWidget(intro); lay.addLayout(grid); lay.addWidget(self.result); lay.addLayout(bar)
        if not session.connected:
            self.result.setText("No hay sesión remota: conecta primero para poder cerrar el turno.")
            self.btn_start.setEnabled(False)

    def start(self) -> None:
        self.btn_start.setEnabled(False); self.btn_close.setEnabled(False)
        for d in self.details:
            d.setText("En espera…")
        self.details[0].setText("En curso…")
        run_async(shift.close_shift, self.session, on_done=self._done, on_fail=self._fail,
                  on_progress=self._step, label="Cerrando el turno…")

    def _step(self, step: dict) -> None:
        i = step["indice"]
        name, color = _ICON.get(step["estado"], _ICON[shift.SKIP])
        self.icons[i].setPixmap(fluent.glyph_pixmap(name, PALETTE[color], 18))
        self.details[i].setText(step["detalle"])
        if i + 1 < len(self.details):
            self.details[i + 1].setText("En curso…")

    def _done(self, steps: list[dict]) -> None:
        state, text = shift.summary(steps)
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {PALETTE['ok' if state == shift.OK else 'warn' if state == shift.WARN else 'error']};"
                                  " font-weight: 600;")
        self.btn_close.setEnabled(True)
        toast.show("ok" if state == shift.OK else "warn" if state == shift.WARN else "error", "Cerrar turno", text)

    def _fail(self, e: Exception) -> None:
        self.result.setText(f"El cierre se interrumpió: {e}")
        self.result.setStyleSheet(f"color: {PALETTE['error']}; font-weight: 600;")
        self.btn_close.setEnabled(True); self.btn_start.setEnabled(True)
