"""Sección 'Archivos y mantenimiento': acciones 16 a 23 y 25."""
from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QProgressBar, QPushButton, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from app.session import Session
from core import transfer as tr
from core.result import OpResult
from core.units import size_text
from ops import backup, cleanup, files, revealed
from ui.network_page import console
from ui import dialogs
from ui.theme import PALETTE, StatusBadge
from ui.widgets import ConnectedSection, NumItem, bind_selection, make_table, selection_label


def when(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"


def open_local(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


# -- Panel de transferencia (18, 19 y 25) ----------------------------------------
class TransferPanel(QGroupBox):
    FIELDS = [("archivo", "Archivo"), ("equipo", "Equipo"), ("origen", "Origen"), ("destino", "Destino"),
              ("bytes", "Bytes"), ("actual", "Velocidad actual (~2 s)"), ("media", "Velocidad media"),
              ("transcurrido", "Tiempo transcurrido"), ("eta", "Tiempo restante"), ("tiempos", "Tiempos por fase")]

    def __init__(self):
        super().__init__("Transferencia")
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setFormat("—")
        self.state = StatusBadge(); self.state.set_status("no ejecutado", "Sin transferencias")
        self.btn_cancel = QPushButton("Cancelar transferencia"); self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel)
        self.values = {k: QLabel("—") for k, _ in self.FIELDS}
        grid = QGridLayout()
        for i, (k, label) in enumerate(self.FIELDS):
            l = QLabel(label); l.setObjectName("muted")
            self.values[k].setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.values[k].setWordWrap(True)
            grid.addWidget(l, i // 2, (i % 2) * 2); grid.addWidget(self.values[k], i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1); grid.setColumnStretch(3, 1)
        top = QHBoxLayout(); top.addWidget(self.state, 1); top.addWidget(self.btn_cancel)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(self.bar); lay.addLayout(grid)
        self._event: threading.Event | None = None

    def start(self) -> threading.Event:
        self._event = threading.Event()
        self.btn_cancel.setEnabled(True)
        self.bar.setValue(0); self.bar.setFormat("0 %")
        self.state.set_status("conectando", "Conectando…")
        for v in self.values.values():
            v.setText("—")
        return self._event

    def _cancel(self) -> None:
        if self._event:
            self._event.set()
            self.btn_cancel.setEnabled(False)
            self.state.set_status("advertencia", "Cancelando…")

    def show_progress(self, s: tr.TransferSnapshot) -> None:
        self.bar.setValue(int(s.percent * 10)); self.bar.setFormat(f"{s.percent:.1f} %")
        v = self.values
        v["archivo"].setText(s.name); v["equipo"].setText(s.host)
        v["origen"].setText(s.source); v["destino"].setText(s.destination)
        v["bytes"].setText(f"{s.done:,} de {s.total:,} ({size_text(s.total)})".replace(",", " "))
        v["actual"].setText(s.speed_text(s.speed_now)); v["media"].setText(s.speed_text(s.speed_avg))
        v["transcurrido"].setText(tr.format_seconds(s.elapsed_s)); v["eta"].setText(s.eta_text())
        names = {tr.CONNECTING: "conexión", tr.TRANSFERRING: "transferencia", tr.VERIFYING: "verificación"}
        v["tiempos"].setText(" · ".join(f"{names[k]} {t:.2f} s" for k, t in s.phases.items() if k in names) or "—")
        key = {tr.COMPLETED: "verificado", tr.CANCELLED: "advertencia", tr.ERROR: "error"}.get(s.state, "conectando")
        self.state.set_status(key, s.state.capitalize())

    def finish(self, op: OpResult) -> None:
        self.btn_cancel.setEnabled(False)
        self._event = None
        snap = (op.data or {}).get("transferencia") if isinstance(op.data, dict) else None
        if snap:
            self.show_progress(tr.TransferSnapshot(**snap))
        if op.error:
            self.state.set_status("advertencia" if "cancel" in op.error.lower() else "error", op.error)
        elif op.verified:
            self.state.set_status("verificado", "Completado e íntegro (SHA-256 coincide)")


# -- Acciones 16 a 20 ------------------------------------------------------------
class ExplorerTab(ConnectedSection):
    HEAD = ["Nombre", "Tipo", "Tamaño", "Modificado"]

    def __init__(self, session: Session):
        super().__init__(session)
        self.rel = ""
        self.where = QLabel(); self.where.setWordWrap(True)
        self.btn_refresh = QPushButton("Actualizar")
        self.btn_up = QPushButton("Subir un nivel")
        self.btn_mkdir = QPushButton("Nueva subcarpeta")
        self.btn_upload = QPushButton("Enviar archivo…")
        self.btn_download = QPushButton("Descargar")
        self.btn_copy = QPushButton("Copiar en BOSGAME…")
        btn_local = QPushButton("Abrir Descargas locales"); btn_local.setProperty("flat", True)
        btn_local.clicked.connect(lambda: open_local(session.config.local_path(files.DOWNLOADS)))
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_up.clicked.connect(self.go_up)
        self.btn_mkdir.clicked.connect(self.mkdir)
        self.btn_upload.clicked.connect(lambda: self.upload())
        self.btn_download.clicked.connect(self.download)
        self.btn_copy.clicked.connect(lambda: self.copy())
        self.remote_buttons += [self.btn_refresh, self.btn_up, self.btn_mkdir, self.btn_upload, self.btn_download,
                                self.btn_copy]
        self.table = make_table(self.HEAD)
        self.table.setSortingEnabled(True)
        self.table.cellDoubleClicked.connect(self._open_row)
        self.selected = selection_label()
        self.guards[self.btn_download] = self.guards[self.btn_copy] = \
            lambda: (self._selected() or {}).get("tipo") == "Archivo"
        bind_selection(self.table, self.selected, self._describe_row, self._on_connection)
        self.transfer = TransferPanel()
        self.log = console(); self.log.setMaximumHeight(110)
        bar = QHBoxLayout()
        for b in (self.btn_refresh, self.btn_up, self.btn_mkdir, self.btn_upload, self.btn_download, self.btn_copy):
            bar.addWidget(b)
        bar.addStretch(); bar.addWidget(btn_local)
        lay = QVBoxLayout(self)
        lay.addLayout(bar)
        row = QHBoxLayout(); row.addWidget(self.where, 1); row.addWidget(self.status)
        lay.addLayout(row); lay.addWidget(self.table, 1); lay.addWidget(self.selected)
        lay.addWidget(self.transfer); lay.addWidget(self.log)
        self._items: list[dict] = []
        session.config_changed.connect(self._show_where)
        self._show_where()
        self._on_connection()

    # -- navegación (16) --------------------------------------------------------
    def _show_where(self, *_args) -> None:
        try:
            base = self.session.personal_root
        except ValueError:
            base = "(registra el identificador del estudiante)"
        self.where.setText(f"<b>BOSGAME:</b> {base}{chr(92) + self.rel if self.rel else ''}")

    def refresh(self) -> None:
        self.launch(files.list_folder, self.rel, on_done=self.show, always=True)

    def show(self, op: OpResult) -> None:
        self._log(op)
        if op.error:
            return
        self._items = op.data["elementos"]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._items))
        for r, it in enumerate(self._items):
            name = QTableWidgetItem(("📁 " if it["tipo"] == "Carpeta" else "") + it["nombre"])
            name.setData(Qt.ItemDataRole.UserRole, it)
            cells = [name, QTableWidgetItem(it["tipo"] + (" (enlace)" if it.get("enlace") else "")),
                     NumItem(it.get("tamano"), size_text(it.get("tamano"))), QTableWidgetItem(when(it["modificado"]))]
            for c, item in enumerate(cells):
                self.table.setItem(r, c, item)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        self.table.clearSelection()
        self._show_where()

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _describe_row(self, row: int) -> str | None:
        item = self.table.item(row, 0)
        it = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not it:
            return None
        size = "" if it["tipo"] == "Carpeta" else f" · {size_text(it.get('tamano'))}"
        return f"{it['nombre']} ({it['tipo'].lower()}{size})"

    def _child(self, name: str) -> str:
        return f"{self.rel}\\{name}" if self.rel else name

    def _open_row(self, row: int, _col: int) -> None:
        it = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if it and it["tipo"] == "Carpeta" and not it.get("enlace"):
            self.rel = self._child(it["nombre"])
            self.refresh()

    def go_up(self) -> None:
        self.rel = "\\".join(self.rel.split("\\")[:-1])
        self.refresh()

    # -- 17 -------------------------------------------------------------------
    def mkdir(self) -> None:
        name, ok = QInputDialog.getText(self, "Nueva subcarpeta", f"Nombre de la carpeta dentro de '{self.rel or 'raíz'}':")
        if ok and name:
            self.launch(files.create_subfolder, self.rel, name, on_done=self._after_change, always=True)

    def _after_change(self, op: OpResult) -> None:
        self._log(op)
        self.refresh()

    # -- 18 -------------------------------------------------------------------
    def upload(self, path: str | None = None, overwrite: bool = False) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Archivo a enviar a BOSGAME")
            if not path:
                return
        cancel = self.transfer.start()
        self.launch(files.upload_file, path, self.rel, overwrite, on_done=lambda op: self._uploaded(op, path),
                    on_progress=self.transfer.show_progress, busy_text="Enviando…", always=True, cancel=cancel)

    def _uploaded(self, op: OpResult, path: str) -> None:
        self.transfer.finish(op)
        self._log(op)
        if isinstance(op.data, dict) and op.data.get("conflicto"):
            if dialogs.confirm(self, "El archivo ya existe", op.error, "¿Sobrescribir el archivo de BOSGAME?",
                               accept="Sobrescribir", reject="Cancelar", danger=True):
                self.upload(path, overwrite=True)
            return
        self.refresh()

    # -- 19 -------------------------------------------------------------------
    def download(self) -> None:
        it = self._selected()
        if not it or it["tipo"] != "Archivo":
            dialogs.info(self, "Descargar", "Selecciona un archivo de la lista.")
            return
        cancel = self.transfer.start()
        self.launch(files.download_file, self._child(it["nombre"]), on_done=self._downloaded,
                    on_progress=self.transfer.show_progress, busy_text="Descargando…", always=True, cancel=cancel)

    def _downloaded(self, op: OpResult) -> None:
        self.transfer.finish(op)
        self._log(op)

    # -- 20 -------------------------------------------------------------------
    def copy(self, src: str | None = None, dest: str | None = None, mode: str = "ask") -> None:
        if src is None:
            it = self._selected()
            if not it or it["tipo"] != "Archivo":
                dialogs.info(self, "Copiar", "Selecciona un archivo de la lista.")
                return
            src = self._child(it["nombre"])
            dest, ok = QInputDialog.getText(self, "Copiar en BOSGAME",
                                            "Carpeta destino (relativa a la carpeta personal, vacía = raíz):",
                                            text=self.rel)
            if not ok:
                return
        self.launch(files.copy_file, src, dest, mode, on_done=lambda op: self._copied(op, src, dest), always=True)

    def _copied(self, op: OpResult, src: str, dest: str) -> None:
        self._log(op)
        if isinstance(op.data, dict) and op.data.get("conflicto"):
            pick = dialogs.choose(self, "Nombre existente", op.error,
                                  ["Crear copia con otro nombre", "Sobrescribir"], danger=(1,))
            if pick == 1:
                self.copy(src, dest, "overwrite")
            elif pick == 0:
                self.copy(src, dest, "rename")
            return
        self.refresh()

    def _log(self, op: OpResult) -> None:
        self.log.appendPlainText(f"[{op.started_at:%H:%M:%S}] Acción {op.action} · {op.action_name} → "
                                 f"{op.status.upper()} · {op.error or op.message}")


# -- Acciones 21 y 22 -------------------------------------------------------------
class BackupTab(ConnectedSection):
    def __init__(self, session: Session):
        super().__init__(session)
        self.folder = QComboBox(); self.folder.setEditable(True)
        for text in ("", "Archivos", "Evidencias", "Informes", "Temporales"):
            self.folder.addItem(text or "(carpeta personal completa)", text)
        self.btn_backup = QPushButton("Crear respaldo")
        self.btn_list = QPushButton("Actualizar lista")
        self.btn_restore = QPushButton("Restaurar seleccionado en Restaurados")
        self.btn_backup.clicked.connect(self.create)
        self.btn_list.clicked.connect(self.refresh)
        self.btn_restore.clicked.connect(self.restore)
        self.remote_buttons += [self.btn_backup, self.btn_list, self.btn_restore]
        self.backups = make_table(["Respaldo", "Creado", "Archivos", "Tamaño zip", "Origen", "Manifiesto"])
        self.result = QLabel(); self.result.setWordWrap(True)
        self.selected = selection_label()
        self.guards[self.btn_restore] = lambda: self.backups.currentRow() >= 0 and bool(self.backups.selectedItems())
        bind_selection(self.backups, self.selected,
                       lambda r: self.backups.item(r, 0).text() if self.backups.item(r, 0) else None,
                       self._on_connection)
        self.files = make_table(["Archivo", "Estado", "SHA-256 manifiesto", "SHA-256 restaurado", "Bytes"])
        note = QLabel("El respaldo va a Respaldos\\<id>.zip con su manifiesto (fecha, origen, SHA-256 por archivo). "
                      "Respaldos y Restaurados se excluyen siempre. La restauración se hace en Restaurados\\<id>, "
                      "sin tocar los originales, y se compara archivo por archivo con el manifiesto.")
        note.setObjectName("muted"); note.setWordWrap(True)
        top = QHBoxLayout(); top.addWidget(QLabel("Carpeta a respaldar")); top.addWidget(self.folder, 1)
        top.addWidget(self.btn_backup); top.addWidget(self.status, 1)
        mid = QHBoxLayout(); mid.addWidget(QLabel("Respaldos en BOSGAME")); mid.addStretch()
        mid.addWidget(self.btn_list); mid.addWidget(self.btn_restore)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(note); lay.addLayout(mid)
        lay.addWidget(self.backups, 1); lay.addWidget(self.selected); lay.addWidget(self.result)
        lay.addWidget(self.files, 2)
        self._on_connection()

    def _folder(self) -> str:
        i = self.folder.currentIndex()
        if i >= 0 and self.folder.itemText(i) == self.folder.currentText():
            return self.folder.itemData(i) or ""
        return self.folder.currentText().strip()

    def create(self) -> None:
        self.launch(backup.create_backup, self._folder(), on_done=self._created, busy_text="Creando respaldo…",
                    always=True)

    def _created(self, op: OpResult) -> None:
        self.result.setText(op.error or op.message)
        if not op.error:
            self.refresh()

    def refresh(self) -> None:
        self.launch(backup.list_backups, on_done=self._show_list)

    def _show_list(self, op: OpResult) -> None:
        self.backups.setRowCount(len(op.data))
        for r, b in enumerate(op.data):
            cells = [QTableWidgetItem(b["respaldo"]), QTableWidgetItem(when(b["creado"])),
                     NumItem(b.get("archivos")), NumItem(b["zip_bytes"], size_text(b["zip_bytes"])),
                     QTableWidgetItem(b.get("origen") or "—"),
                     QTableWidgetItem("Sí" if b["manifiesto"] else "✖ Falta")]
            if not b["manifiesto"]:
                cells[5].setForeground(QColor(PALETTE["error"]))
            for c, item in enumerate(cells):
                self.backups.setItem(r, c, item)
        self.backups.resizeColumnsToContents()

    def restore(self) -> None:
        row = self.backups.currentRow()
        if row < 0:
            dialogs.info(self, "Restaurar", "Selecciona un respaldo de la lista.")
            return
        bid = self.backups.item(row, 0).text()
        self.launch(backup.restore_backup, bid, on_done=self._restored, busy_text="Restaurando y comparando…",
                    always=True)

    def _restored(self, op: OpResult) -> None:
        self.result.setText(op.error or op.message)
        self.result.setStyleSheet(f"color: {PALETTE['ok'] if op.verified else PALETTE['error']}; font-weight: 600;")
        rows = (op.data or {}).get("archivos", []) if isinstance(op.data, dict) else []
        colors = {"coincide": PALETTE["ok"], "difiere": PALETTE["error"], "falta": PALETTE["error"], "extra": PALETTE["warn"]}
        self.files.setRowCount(len(rows))
        for r, f in enumerate(rows):
            state = QTableWidgetItem(f["estado"]); state.setForeground(QColor(colors[f["estado"]]))
            cells = [QTableWidgetItem(f["ruta"]), state, QTableWidgetItem(f.get("sha_manifiesto") or "—"),
                     QTableWidgetItem(f.get("sha_restaurado") or "—"), NumItem(f.get("bytes"))]
            for c, item in enumerate(cells):
                self.files.setItem(r, c, item)
        self.files.resizeColumnsToContents()


# -- Acción 23 ------------------------------------------------------------------
class CleanupTab(ConnectedSection):
    def __init__(self, session: Session):
        super().__init__(session)
        self.btn_scan = QPushButton("Analizar Temporales")
        self.btn_delete = QPushButton("Borrar seleccionados…")
        self.btn_scan.clicked.connect(self.scan)
        self.btn_delete.clicked.connect(self.delete)
        self.remote_buttons += [self.btn_scan, self.btn_delete]
        self.all = QCheckBox("Seleccionar todo"); self.all.toggled.connect(self._select_all)
        self.selection = QLabel("—"); self.selection.setObjectName("muted")
        self.table = make_table(["Archivo", "Tamaño", "Modificado", "Solo lectura"])
        self.table.itemChanged.connect(lambda *_: self._update_selection())
        self.result = QLabel(); self.result.setWordWrap(True)
        self.results = make_table(["Archivo", "Bytes", "Resultado", "Error"])
        note = QLabel("Solo se examina la carpeta Temporales del estudiante. Nada se borra sin selección y "
                      "confirmación; el espacio liberado se mide en BOSGAME (antes y después).")
        note.setObjectName("muted"); note.setWordWrap(True)
        top = QHBoxLayout(); top.addWidget(self.btn_scan); top.addWidget(self.all); top.addWidget(self.selection, 1)
        top.addWidget(self.btn_delete); top.addWidget(self.status)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(note); lay.addWidget(self.table, 2)
        lay.addWidget(self.result); lay.addWidget(self.results, 1)
        self._files: list[dict] = []
        self._last_delete = ""
        self._on_connection()

    def scan(self) -> None:
        self.launch(cleanup.scan_temp, on_done=self._show, always=True)

    def _show(self, op: OpResult) -> None:
        if op.error:
            self.result.setText(op.error)
            return
        self._files = op.data["archivos"]
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._files))
        for r, f in enumerate(self._files):
            name = QTableWidgetItem(f["ruta"])
            name.setFlags(name.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            name.setCheckState(Qt.CheckState.Unchecked)
            for c, item in enumerate([name, NumItem(f["bytes"], size_text(f["bytes"])),
                                      QTableWidgetItem(when(f["modificado"])),
                                      QTableWidgetItem("Sí" if f["solo_lectura"] else "")]):
                self.table.setItem(r, c, item)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.all.setChecked(False)
        # Tras un borrado se conserva su resultado (espacio liberado y fallos) y se añade el nuevo análisis.
        self.result.setText(f"{self._last_delete}\nAnálisis posterior: {op.message}" if self._last_delete
                            else op.message)
        self._last_delete = ""
        self._update_selection()

    def _checked(self) -> list[dict]:
        return [self._files[r] for r in range(self.table.rowCount())
                if self.table.item(r, 0).checkState() == Qt.CheckState.Checked]

    def _select_all(self, on: bool) -> None:
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self._update_selection()

    def _update_selection(self) -> None:
        sel = self._checked()
        self.selection.setText(f"{len(sel)} seleccionado(s) · {size_text(sum(f['bytes'] for f in sel))}")

    def delete(self) -> None:
        sel = self._checked()
        if not sel:
            dialogs.info(self, "Limpiar", "Marca los archivos que quieres borrar.")
            return
        total = size_text(sum(f["bytes"] for f in sel))
        if not dialogs.confirm(self, "Confirmar borrado",
                               f"Se borrarán {len(sel)} archivo(s) ({total}) de Temporales en BOSGAME.",
                               "Esta acción no se puede deshacer. ¿Continuar?", accept="Borrar", reject="Cancelar",
                               danger=True):
            return
        self.launch(cleanup.delete_temp, [f["ruta"] for f in sel], on_done=self._deleted, busy_text="Borrando…",
                    always=True)

    def _deleted(self, op: OpResult) -> None:
        self.result.setText(op.error or op.message)
        self._last_delete = "" if op.error else f"Limpieza: {op.message}"
        rows = op.data.get("resultados", []) if isinstance(op.data, dict) else []
        self.results.setRowCount(len(rows))
        for r, x in enumerate(rows):
            state = QTableWidgetItem("✔ Borrado" if x["borrado"] else "✖ No borrado")
            state.setForeground(QColor(PALETTE["ok"] if x["borrado"] else PALETTE["error"]))
            for c, item in enumerate([QTableWidgetItem(x["ruta"]), NumItem(x.get("bytes")), state,
                                      QTableWidgetItem(x.get("error") or "")]):
                self.results.setItem(r, c, item)
        self.results.resizeColumnsToContents()
        if not op.error:
            self.scan()


# -- Acción 25 ------------------------------------------------------------------
class RevealedTab(ConnectedSection):
    def __init__(self, session: Session):
        super().__init__(session)
        self.path = QLineEdit(); self.path.setPlaceholderText("Ruta entregada por el docente, p. ej. C:\\Datos del curso\\Entrega")
        self.btn_list = QPushButton("Listar")
        self.btn_get = QPushButton("Recuperar seleccionado")
        btn_local = QPushButton("Abrir Recuperados locales"); btn_local.setProperty("flat", True)
        btn_local.clicked.connect(lambda: open_local(session.config.local_path(revealed.RECOVERED)))
        self.btn_list.clicked.connect(self.list)
        self.path.returnPressed.connect(self.list)
        self.btn_get.clicked.connect(self.get)
        self.remote_buttons += [self.btn_list, self.btn_get]
        self.table = make_table(["Nombre", "Tamaño", "Modificado", "Solo lectura"])
        self.info = QLabel(); self.info.setWordWrap(True)
        self.selected = selection_label()
        self.guards[self.btn_get] = lambda: 0 <= self.table.currentRow() < len(self._files) and bool(self.table.selectedItems())
        self._files: list[dict] = []
        bind_selection(self.table, self.selected,
                       lambda r: (f"{self._files[r]['ruta']} · {size_text(self._files[r]['bytes'])}"
                                  if r < len(self._files) else None), self._on_connection)
        self.transfer = TransferPanel()
        note = QLabel("Solo lectura: en la ruta revelada únicamente se lista, se calcula el SHA-256 y se descarga. "
                      "La copia va a la carpeta local Recuperados y se comprueba que el original no cambie.")
        note.setObjectName("muted"); note.setWordWrap(True)
        top = QHBoxLayout(); top.addWidget(self.path, 1); top.addWidget(self.btn_list)
        mid = QHBoxLayout(); mid.addWidget(self.status, 1); mid.addWidget(self.btn_get); mid.addWidget(btn_local)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(note); lay.addLayout(mid)
        lay.addWidget(self.table, 1); lay.addWidget(self.selected); lay.addWidget(self.info)
        lay.addWidget(self.transfer)
        self._on_connection()

    def list(self) -> None:
        self.launch(revealed.list_revealed, self.path.text(), on_done=self._show, always=True)

    def _show(self, op: OpResult) -> None:
        self.info.setText(op.error or op.message)
        self.info.setStyleSheet(f"color: {PALETTE['error']};" if op.error else "")
        self._files = op.data["archivos"] if not op.error else []
        self.table.setRowCount(len(self._files))
        for r, f in enumerate(self._files):
            for c, item in enumerate([QTableWidgetItem(f["nombre"]), NumItem(f["bytes"], size_text(f["bytes"])),
                                      QTableWidgetItem(when(f["modificado"])),
                                      QTableWidgetItem("Sí" if f["solo_lectura"] else "")]):
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()

    def get(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._files):
            dialogs.info(self, "Recuperar", "Selecciona un archivo de la lista.")
            return
        cancel = self.transfer.start()
        self.launch(revealed.download_revealed, self._files[row]["ruta"], on_done=self._got,
                    on_progress=self.transfer.show_progress, busy_text="Recuperando…", always=True, cancel=cancel)

    def _got(self, op: OpResult) -> None:
        self.transfer.finish(op)
        d = op.data if isinstance(op.data, dict) else {}
        if d.get("hash_local"):
            self.info.setText(f"{op.error or op.message}\nSHA-256 original: {d.get('hash_remoto')}\n"
                              f"SHA-256 copia:    {d.get('hash_local')}")
        else:
            self.info.setText(op.error or op.message)


class FilesPage(QWidget):
    def __init__(self, session: Session):
        super().__init__()
        tabs = QTabWidget()
        tabs.addTab(ExplorerTab(session), "Explorador")
        tabs.addTab(BackupTab(session), "Respaldos")
        tabs.addTab(CleanupTab(session), "Temporales")
        tabs.addTab(RevealedTab(session), "Ruta revelada")
        QVBoxLayout(self).addWidget(tabs)
