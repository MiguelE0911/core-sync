"""Sección 'Historial e informes': acción 24."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import json

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSplitter, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app.session import Session
from core.result import OpResult
from ops import history
from ui.theme import PALETTE
from ui import fluent, toast
from ui.widgets import ConnectedSection, make_table


class HistoryPage(ConnectedSection):
    COLS = [("inicio", "Hora"), ("accion", "Acción"), ("nombre_accion", "Nombre"), ("resultado", "Resultado"),
            ("_sync", "En BOSGAME")]
    COLORS = {"verificado": "ok", "ejecutado": "warn", "error": "error"}  # claves de PALETTE
    FILTERS = [("todos", "Todos"), ("verificado", "✔ Verificado"), ("ejecutado", "◐ Ejecutado"),
               ("error", "✖ Error"), ("pendiente", "↑ Pendiente de subir")]
    DETAIL = [("op_id", "Operación (op_id)"), ("nombre_accion", "Acción"), ("resultado", "Resultado"),
              ("ejecutada", "Ejecutada"), ("verificada", "Verificada"), ("inicio", "Inicio"), ("fin", "Fin"),
              ("zona_horaria", "Zona horaria"), ("estudiante", "Operador"), ("equipo", "Equipo"),
              ("sesion", "Sesión"), ("origen", "Origen"), ("destino", "Destino"), ("mensaje", "Mensaje"),
              ("error", "Error"), ("evidencia", "Evidencia")]

    def __init__(self, session: Session):
        super().__init__(session)
        self.info = QLabel(); self.info.setWordWrap(True); self.info.setObjectName("caption")
        self.legend = QLabel("Ejecutada = la instrucción se realizó en BOSGAME. Verificada = además se comprobó el "
                             "estado real posterior (hash, estado del servicio, existencia…).")
        self.legend.setObjectName("caption"); self.legend.setWordWrap(True)
        self.pending = fluent.Chip("", "neutral")
        self.scope = QComboBox()
        self.scope.addItem("Sesión actual", "sesion"); self.scope.addItem("Todas las sesiones", "todo")
        self.btn_sync = fluent.button("Sincronizar", "sync")
        self.btn_report = fluent.button("Generar informe", "report", "accent")
        self.btn_open = fluent.button("Abrir informe", "open"); self.btn_open.setEnabled(False)
        btn_folder = fluent.button("Carpeta local", "folder_open", "subtle")
        self.btn_sync.setToolTip("Sube a actividad.csv de BOSGAME las operaciones pendientes, sin duplicar.")
        self.btn_report.setToolTip("Guarda el historial y genera el informe HTML (local y en BOSGAME).")
        self.btn_sync.clicked.connect(lambda: self.sync())
        self.btn_report.clicked.connect(lambda: self.report())
        self.btn_open.clicked.connect(lambda: self._open_report())
        btn_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.session.log.folder))))
        self.remote_buttons.append(self.btn_sync)
        self.local_buttons.append(self.btn_report)  # sin conexión guarda el informe solo en local

        # Filtros por chips + búsqueda.
        self.kind = "todos"
        self.chips: dict[str, QPushButton] = {}
        chips = QHBoxLayout(); chips.setSpacing(6)
        for key, text in self.FILTERS:
            b = QPushButton(text); b.setCheckable(True); b.setChecked(key == "todos")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self.set_kind(k))
            self.chips[key] = b; chips.addWidget(b)
        self._style_chips()
        fluent.theme_changed.connect(self._style_chips)
        self.filter = QLineEdit(); self.filter.setPlaceholderText("Buscar por acción, resultado o texto")
        self.filter.addAction(fluent.icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.reload)

        self.table = make_table([label for _, label in self.COLS], "No hay operaciones que coincidan con el filtro.", "history")
        self.table.itemSelectionChanged.connect(self._show_detail)
        # Columnas ajustadas UNA vez por recarga (ResizeToContents recalculaba con cada celda: con cientos
        # de operaciones la ventana se congelaba durante la sincronización o el informe).
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        for c in range(len(self.COLS)):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == 2 else QHeaderView.ResizeMode.Interactive)
        self._reload_timer = QTimer(self); self._reload_timer.setSingleShot(True); self._reload_timer.setInterval(150)
        self._reload_timer.timeout.connect(self.reload)
        self._dirty = False
        self._shown: list[dict] = []
        self._last_report: Path | None = None

        # Panel de detalle.
        self.detail = fluent.Card("Detalle de la operación", "Selecciona una fila para ver todos sus datos.", "info")
        self.detail.setMinimumWidth(320)
        self.d_labels: dict[str, QLabel] = {}
        form = QFormLayout(); form.setVerticalSpacing(6); form.setHorizontalSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for key, label in self.DETAIL:
            v = QLabel("—"); v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.d_labels[key] = v
            name = QLabel(label); name.setObjectName("caption")
            form.addRow(name, v)
        self.d_params = QPlainTextEdit(); self.d_params.setObjectName("console"); self.d_params.setReadOnly(True)
        self.d_params.setMinimumHeight(90); self.d_params.setMaximumHeight(170)
        form.addRow(fluent.label("Parámetros", "caption"), self.d_params)
        self.btn_copy_id = fluent.button("Copiar op_id", "copy", "subtle")
        self.btn_copy_all = fluent.button("Copiar detalle", "copy", "subtle")
        self.btn_open_dest = fluent.button("Abrir en el equipo", "open", "subtle")
        self.btn_copy_id.clicked.connect(lambda: self._copy("op_id"))
        self.btn_copy_all.clicked.connect(lambda: self._copy(None))
        self.btn_open_dest.clicked.connect(lambda: self._open_local())
        acts = QHBoxLayout(); acts.setSpacing(4)
        for b in (self.btn_copy_id, self.btn_copy_all, self.btn_open_dest):
            acts.addWidget(b)
        acts.addStretch()
        self.detail.add(form); self.detail.add(acts)
        self._current: dict | None = None
        self._set_detail(None)
        detail_scroll = fluent.scrolled(self.detail); detail_scroll.setMinimumWidth(340)
        detail_scroll.setMaximumWidth(460)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 0, 0, 0); ll.addWidget(self.table, 1)
        ll.addWidget(self.legend)
        split.addWidget(left); split.addWidget(detail_scroll)
        split.setStretchFactor(0, 4); split.setStretchFactor(1, 1); split.setChildrenCollapsible(False)

        top = QHBoxLayout(); top.setSpacing(8)
        top.addWidget(self.btn_sync); top.addWidget(fluent.label("Informe:", "muted")); top.addWidget(self.scope)
        top.addWidget(self.btn_report); top.addWidget(self.btn_open); top.addStretch(); top.addWidget(btn_folder)
        row = QHBoxLayout(); row.setSpacing(10)
        row.addLayout(chips); row.addWidget(self.filter, 1)
        state = QHBoxLayout(); state.addWidget(self.pending); state.addWidget(self.status, 1)
        lay = QVBoxLayout(self); lay.setSpacing(10)
        lay.addLayout(top); lay.addLayout(state); lay.addWidget(self.info); lay.addLayout(row); lay.addWidget(split, 1)

        session.operation_recorded.connect(lambda *_: self.schedule_reload())
        session.config_changed.connect(lambda *_: self.schedule_reload())
        session.connection_changed.connect(self._auto_sync)
        self.reload()
        self._on_connection()

    # -- filtros ----------------------------------------------------------------
    def _style_chips(self) -> None:
        for key, b in self.chips.items():
            on = key == self.kind
            b.setChecked(on)
            b.setStyleSheet(
                f"QPushButton {{ border-radius: 13px; padding: 4px 12px; min-height: 16px; "
                f"background: {PALETTE['accent'] if on else PALETTE['control']}; "
                f"color: {PALETTE['on_accent'] if on else PALETTE['text']}; "
                f"border: 1px solid {PALETTE['accent'] if on else PALETTE['stroke']}; }}")

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        self._style_chips()
        self.reload()

    def _matches(self, r: dict, pending: set, text: str) -> bool:
        if self.kind == "pendiente" and r["op_id"] not in pending:
            return False
        if self.kind in ("verificado", "ejecutado", "error") and r.get("resultado") != self.kind:
            return False
        return not text or text in " ".join(r.values()).lower()

    # -- datos ------------------------------------------------------------------
    def schedule_reload(self) -> None:
        """Agrupa las recargas (varias operaciones seguidas = una sola) y no recarga si la sección no está a la vista."""
        if self.isVisible():
            self._reload_timer.start()
        else:
            self._dirty = True

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._dirty:
            self._dirty = False
            self.reload()

    def reload(self, *_args) -> None:
        rows = self.session.log.rows()
        pending = set(self.session.log.pending_ids())
        text = self.filter.text().strip().lower()
        keep = self._current["op_id"] if self._current else None
        self._shown = [r for r in reversed(rows) if self._matches(r, pending, text)]
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self._shown))
        select = -1
        for i, r in enumerate(self._shown):
            if r["op_id"] == keep:
                select = i
            for c, (key, _) in enumerate(self.COLS):
                if key == "_sync":
                    up = r["op_id"] not in pending
                    item = QTableWidgetItem("✔ subida" if up else "↑ pendiente")
                    item.setForeground(QColor(PALETTE["ok"] if up else PALETTE["warn"]))
                elif key == "inicio":
                    item = QTableWidgetItem(_short(r.get(key, "")))
                    item.setToolTip(_when(r.get(key, "")))
                elif key == "resultado":
                    res = r.get(key, "")
                    item = QTableWidgetItem({"verificado": "✔ ", "ejecutado": "◐ ", "error": "✖ "}.get(res, "") + res)
                    if res in self.COLORS:
                        item.setForeground(QColor(PALETTE[self.COLORS[res]]))
                else:
                    item = QTableWidgetItem(r.get(key, ""))
                self.table.setItem(i, c, item)
        for c in range(len(self.COLS)):
            if c != 2:
                self.table.resizeColumnToContents(c)
        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)
        if select >= 0:
            self.table.selectRow(select)
        elif keep:
            self._set_detail(None)
        n = len(pending)
        self.pending.set(f"↑  {n} pendiente(s) de sincronizar" if n else "✔  Todo sincronizado con BOSGAME",
                         "warn" if n else "ok")
        self.info.setText(f"{len(rows)} operaciones en {self.session.log.csv_path} · se muestran {len(self._shown)}. "
                          "En BOSGAME se guardan en actividad.csv de la carpeta personal; cada fila se identifica "
                          "por op_id y nunca se duplica.")

    # -- detalle ------------------------------------------------------------------
    def _show_detail(self) -> None:
        row = self.table.currentRow() if self.table.selectedItems() else -1
        self._set_detail(self._shown[row] if 0 <= row < len(self._shown) else None)

    def _set_detail(self, r: dict | None) -> None:
        self._current = r
        for key, lab in self.d_labels.items():
            val = (r or {}).get(key, "") or "—"
            if key in ("inicio", "fin") and r:
                val = _when(val)
            lab.setText(val)
            if key == "resultado" and r and r.get("resultado") in self.COLORS:
                lab.setStyleSheet(f"color: {PALETTE[self.COLORS[r['resultado']]]}; font-weight: 600;")
            elif key == "error" and r and r.get("error"):
                lab.setStyleSheet(f"color: {PALETTE['error']};")
            else:
                lab.setStyleSheet("")
        params = (r or {}).get("parametros", "")
        try:
            params = json.dumps(json.loads(params), ensure_ascii=False, indent=2) if params else ""
        except ValueError:
            pass
        self.d_params.setPlainText(params)
        for b in (self.btn_copy_id, self.btn_copy_all):
            b.setEnabled(r is not None)
        self.btn_open_dest.setEnabled(self._local_path() is not None)

    def _local_path(self) -> Path | None:
        r = self._current or {}
        for key in ("evidencia", "destino", "origen"):
            v = r.get(key) or ""
            try:
                if v and Path(v).exists():
                    return Path(v)
            except OSError:
                continue
        return None

    def _copy(self, key: str | None) -> None:
        r = self._current
        if not r:
            return
        text = r.get("op_id", "") if key else "\n".join(f"{label}: {r.get(k, '')}" for k, label in self.DETAIL) \
            + f"\nParámetros: {r.get('parametros', '')}"
        QGuiApplication.clipboard().setText(text)
        toast.show("info", "Copiado al portapapeles", "op_id" if key else "Detalle completo de la operación")

    def _open_local(self) -> None:
        p = self._local_path()
        if p is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))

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


def _short(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return d.strftime("%H:%M:%S") if d.date() == datetime.now(d.tzinfo).date() else d.strftime("%d/%m %H:%M")
