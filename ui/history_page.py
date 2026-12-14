"""Sección 'Historial e informes': acción 24."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidgetItem, QVBoxLayout

from app.session import Session
from core.result import OpResult
from ops import history
from ui.theme import PALETTE
from ui.widgets import ConnectedSection, make_table


class HistoryPage(ConnectedSection):
    COLS = [("inicio", "Inicio"), ("accion", "Acción"), ("nombre_accion", "Nombre"), ("resultado", "Resultado"),
            ("ejecutada", "Ejecutada"), ("verificada", "Verificada"), ("_sync", "Sincronizada"),
            ("destino", "Destino"), ("evidencia", "Evidencia"), ("mensaje", "Mensaje"), ("error", "Error")]
    COLORS = {"verificado": "ok", "ejecutado": "warn", "error": "error"}  # claves de PALETTE

    def __init__(self, session: Session):
        super().__init__(session)
        self.info = QLabel(); self.info.setWordWrap(True)
        self.legend = QLabel("Ejecutada = la instrucción se realizó en BOSGAME. Verificada = además se comprobó el "
                             "estado real posterior (hash, estado del servicio, existencia…). «ejecutado» sin "
                             "verificar significa que la comprobación no fue concluyente.")
        self.legend.setObjectName("muted"); self.legend.setWordWrap(True)
        self.pending = QLabel()
        self.scope = QComboBox()
        self.scope.addItem("Sesión actual", "sesion"); self.scope.addItem("Todas las sesiones", "todo")
        self.btn_sync = QPushButton("Sincronizar con BOSGAME")
        self.btn_report = QPushButton("Guardar historial y generar informe")
        self.btn_open = QPushButton("Abrir último informe"); self.btn_open.setEnabled(False)
        btn_folder = QPushButton("Abrir carpeta local"); btn_folder.setProperty("flat", True)
        self.btn_sync.clicked.connect(self.sync)
        self.btn_report.clicked.connect(self.report)
        self.btn_open.clicked.connect(self._open_report)
        btn_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.session.log.folder))))
        self.remote_buttons.append(self.btn_sync)
        self.local_buttons.append(self.btn_report)  # sin conexión guarda el informe solo en local
        self.filter = QLineEdit(); self.filter.setPlaceholderText("Filtrar por acción, resultado o texto")
        self.filter.textChanged.connect(self.reload)
        self.table = make_table([label for _, label in self.COLS])
        self._last_report: Path | None = None

        top = QHBoxLayout(); top.addWidget(self.btn_sync); top.addWidget(QLabel("Informe:")); top.addWidget(self.scope)
        top.addWidget(self.btn_report); top.addWidget(self.btn_open); top.addStretch(); top.addWidget(btn_folder)
        row = QHBoxLayout(); row.addWidget(self.pending); row.addWidget(self.status, 1); row.addWidget(self.filter, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addLayout(row); lay.addWidget(self.info); lay.addWidget(self.legend)
        lay.addWidget(self.table, 1)

        session.operation_recorded.connect(self.reload)
        session.config_changed.connect(self.reload)
        session.connection_changed.connect(self._auto_sync)
        self.reload()
        self._on_connection()

    # -- datos ------------------------------------------------------------------
    def reload(self, *_args) -> None:
        rows = self.session.log.rows()
        pending = set(self.session.log.pending_ids())
        text = self.filter.text().strip().lower()
        shown = [r for r in reversed(rows) if not text or text in " ".join(r.values()).lower()]
        self.table.setRowCount(len(shown))
        for i, r in enumerate(shown):
            for c, (key, _) in enumerate(self.COLS):
                if key == "_sync":
                    item = QTableWidgetItem("pendiente" if r["op_id"] in pending else "sí")
                    item.setForeground(QColor(PALETTE["warn"] if r["op_id"] in pending else PALETTE["ok"]))
                elif key == "inicio":
                    item = QTableWidgetItem(_when(r.get(key, "")))
                else:
                    item = QTableWidgetItem(r.get(key, ""))
                    if key == "resultado" and r.get(key) in self.COLORS:
                        item.setForeground(QColor(PALETTE[self.COLORS[r[key]]]))
                    elif key in ("ejecutada", "verificada"):
                        yes = r.get(key) == "sí"
                        item.setText("✔ sí" if yes else "✖ no")
                        item.setForeground(QColor(PALETTE["ok"] if yes else PALETTE["muted"]))
                self.table.setItem(i, c, item)
        self.table.resizeColumnsToContents()
        for c in (7, 8, 9):
            self.table.setColumnWidth(c, min(self.table.columnWidth(c), 360))
        n = len(pending)
        self.pending.setText(f"● {n} pendiente(s) de sincronizar" if n else "✔ Todo sincronizado con BOSGAME")
        self.pending.setStyleSheet(f"color: {PALETTE['warn'] if n else PALETTE['ok']}; font-weight: 600;")
        self.info.setText(f"{len(rows)} operaciones en {self.session.log.csv_path}. En BOSGAME se guardan en "
                          f"actividad.csv de la carpeta personal; cada fila se identifica por op_id y nunca se duplica.")
        self.info.setObjectName("muted")

    # -- acciones -----------------------------------------------------------------
    def sync(self) -> None:
        self.launch(history.sync_history, on_done=self._done, busy_text="Sincronizando…", always=True)

    def _auto_sync(self, connected: bool) -> None:
        if connected and self.session.log.pending_ids() and not self._busy:
            self.sync()

    def report(self) -> None:
        self.launch(history.save_history_and_report, self.scope.currentData(), on_done=self._reported,
                    busy_text="Sincronizando y generando el informe…", always=True)

    def _reported(self, ops: list[OpResult]) -> None:
        report = ops[-1]
        local = (report.data or {}).get("local") if isinstance(report.data, dict) else None
        if local:
            self._last_report = Path(local)
            self.btn_open.setEnabled(True)
        self._done(report)

    def _done(self, op: OpResult) -> None:
        self.reload()
        if op.error:
            self.status.set_status("advertencia" if op.executed else "error", op.error)
        else:
            self.status.set_status(op.status, op.message)

    def _open_report(self) -> None:
        if self._last_report and self._last_report.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_report)))


def _when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso
