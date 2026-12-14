"""Selector de servicios a consultar (acción 13): lista completa de BOSGAME con buscador y casillas.

Solo elige qué CONSULTAR. Iniciar, detener y reiniciar (acción 14) sigue limitado al servicio de
práctica autorizado.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidgetItem, QVBoxLayout,
)

from ops.services import SERVICE_NAME_RE
from ui.theme import PALETTE
from ui import fluent
from ui.widgets import make_table


class ServicePicker(QDialog):
    def __init__(self, parent, services: list[dict], selected: list[str]):
        super().__init__(parent)
        self.setWindowTitle("Elegir servicios a consultar")
        self.resize(760, 560)
        self._rows = sorted(services, key=lambda s: (s.get("mostrar") or s["nombre"]).lower())
        self._checked = {n.lower() for n in selected}
        self._extra = [n for n in selected if n.lower() not in {s["nombre"].lower() for s in self._rows}]

        self.search = QLineEdit(); self.search.setPlaceholderText("Buscar por nombre o nombre visible")
        self.search.textChanged.connect(self._fill)
        self.table = make_table(["Servicio", "Nombre visible", "Estado", "Inicio"], "No hay servicios que coincidan.", "search")
        self.table.itemChanged.connect(self._on_item)
        self.count = QLabel(); self.count.setObjectName("selection")
        self.manual = QLineEdit(); self.manual.setPlaceholderText("Añadir por nombre (si no aparece en la lista)")
        self.manual.returnPressed.connect(self._add_manual)
        add = fluent.button("Añadir", "add"); add.clicked.connect(self._add_manual)
        clear = fluent.button("Quitar todos", "delete"); clear.setProperty("flat", True); clear.clicked.connect(self._clear)
        note = QLabel("Elige qué servicios consultar. Iniciar, detener y reiniciar sigue limitado al servicio de "
                      "práctica autorizado.")
        note.setObjectName("muted"); note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Usar esta selección")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        row = QHBoxLayout(); row.addWidget(self.manual, 1); row.addWidget(add); row.addWidget(clear)
        lay = QVBoxLayout(self)
        lay.addWidget(note); lay.addWidget(self.search); lay.addWidget(self.table, 1); lay.addWidget(self.count)
        lay.addLayout(row); lay.addWidget(buttons)
        self._fill()

    # -- tabla ---------------------------------------------------------------------
    def _fill(self, *_args) -> None:
        text = self.search.text().strip().lower()
        shown = [s for s in self._rows
                 if not text or text in s["nombre"].lower() or text in (s.get("mostrar") or "").lower()]
        self.table.blockSignals(True)
        self.table.setRowCount(len(shown))
        for r, s in enumerate(shown):
            name = QTableWidgetItem(s["nombre"])
            name.setFlags(name.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            name.setCheckState(Qt.CheckState.Checked if s["nombre"].lower() in self._checked else Qt.CheckState.Unchecked)
            state = QTableWidgetItem(s.get("estado") or "")
            state.setForeground(QColor(PALETTE["ok"] if s.get("estado") == "Running" else PALETTE["muted"]))
            for c, item in enumerate([name, QTableWidgetItem(s.get("mostrar") or ""), state,
                                      QTableWidgetItem(s.get("inicio") or "")]):
                self.table.setItem(r, c, item)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self._update_count()

    def _on_item(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        key = item.text().lower()
        (self._checked.add if item.checkState() == Qt.CheckState.Checked else self._checked.discard)(key)
        self._update_count()

    def _add_manual(self) -> None:
        name = self.manual.text().strip()
        if not name:
            return
        if not SERVICE_NAME_RE.fullmatch(name):
            self.count.setText("Nombre no válido: usa el nombre corto del servicio (letras, números, _ . -).")
            return
        known = next((s["nombre"] for s in self._rows if s["nombre"].lower() == name.lower()), None)
        if known is None and name.lower() not in {e.lower() for e in self._extra}:
            self._extra.append(name)
        self._checked.add(name.lower())
        self.manual.clear()
        self._fill()

    def _clear(self) -> None:
        self._checked.clear()
        self._fill()

    def _update_count(self) -> None:
        self.count.setText(f"{len(self._checked)} servicio(s) seleccionado(s) de {len(self._rows)}.")

    # -- resultado -----------------------------------------------------------------
    def selected_names(self) -> list[str]:
        """Nombres elegidos con su capitalización real (los añadidos a mano conservan lo escrito)."""
        by_key = {s["nombre"].lower(): s["nombre"] for s in self._rows}
        by_key.update({e.lower(): e for e in self._extra})
        return [by_key[k] for k in sorted(self._checked) if k in by_key]
