"""Sección 'Conexión y operador': acciones 1, 2, 3 y 4."""
from __future__ import annotations

from pydantic import ValidationError
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QHeaderView, QInputDialog, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QTableWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from app.config import (
    DEFAULT_PORT, MECHANISMS, AppConfig, ConnectionConfig, LabConfig, StudentConfig, delete_password, load_password, save_password,
)
from app.session import Session
from core.paths import PathValidationError, personal_root
from core.result import OpResult
from ops import workspace
from remote.backend import UnknownHostKey
from ui import dialogs, fluent, toast
from ui.theme import PALETTE
from ui.widgets import make_table
from ui.workers import run_async


def format_op(op: OpResult) -> str:
    lines = [f"[{op.started_at:%H:%M:%S}] Acción {op.action} · {op.action_name} → {op.status.upper()}"]
    if op.command:
        lines.append("  Instrucción:\n" + "\n".join("    " + l for l in op.command.splitlines()))
    if op.message:
        lines.append("  " + op.message)
    if op.error:
        lines.append("  Error: " + op.error)
    return "\n".join(lines) + "\n"


class Collapsible(QWidget):
    """Encabezado que pliega o despliega su contenido (secciones Laboratorio y Avanzado)."""

    def __init__(self, title: str, subtitle: str, icon_name: str, body: QWidget, open_: bool = False):
        super().__init__()
        self.body = body
        self.btn = QPushButton(); self.btn.setProperty("kind", "subtle"); self.btn.setCheckable(True)
        self.btn.setChecked(open_)
        self.btn.setStyleSheet("text-align: left; padding: 10px 12px;")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title, self.subtitle, self.icon_name = title, subtitle, icon_name
        self.btn.toggled.connect(self._toggle)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(4)
        lay.addWidget(self.btn); lay.addWidget(body)
        fluent.theme_changed.connect(lambda: self._toggle(self.btn.isChecked()))
        self._toggle(open_)

    def _toggle(self, on: bool) -> None:
        self.body.setVisible(on)
        self.btn.setText(f"{self.title}   ·   {self.subtitle}")
        fluent.set_icon(self.btn, "chevron_down" if on else "chevron_right", None, 14)


def _row(form: QFormLayout, label: str, w: QWidget, help_label: QLabel | None = None) -> None:
    if help_label is None:
        form.addRow(label, w)
        return
    box = QVBoxLayout(); box.setSpacing(2); box.setContentsMargins(0, 0, 0, 0)
    box.addWidget(w); box.addWidget(help_label)
    form.addRow(label, box)


class ConnectionPage(QWidget):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self._busy = False
        self._form_errors: dict[str, str] = {}

        # -- campos (mismos nombres de siempre) --
        self.host_name = QLineEdit()
        self.address = QLineEdit(); self.address.setPlaceholderText("p. ej. 192.168.1.50")
        self.port = QSpinBox(); self.port.setRange(1, 65535)
        self.mechanism = QComboBox()
        for key, label in MECHANISMS.items():
            self.mechanism.addItem(label, key)
        self.mechanism.setToolTip("PSRP (WinRM, puerto 5985) + SMB (445) es el mecanismo de BOSGAME-SRV. "
                                  "SSH + SFTP queda como alternativa para otros equipos.")
        self.mechanism.currentIndexChanged.connect(lambda _i: self._mechanism_changed())
        self.smb_share = QLineEdit(); self.smb_share.setPlaceholderText("p. ej. Laboratorio")
        self.smb_share.setToolTip("Recurso compartido SMB que corresponde a la carpeta base (\\\\IP\\Laboratorio).")
        self.username = QLineEdit(); self.username.setPlaceholderText("p. ej. BOSGAME-SRV\\Semestral")
        self.password = QLineEdit(); self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Se toma del Administrador de credenciales si está guardada")
        self._eye = self.password.addAction(fluent.icon("eye"), QLineEdit.ActionPosition.TrailingPosition)
        self._eye.setToolTip("Mostrar u ocultar la contraseña")
        self._eye.triggered.connect(lambda: self._toggle_password())
        self.remember = QCheckBox("Guardar contraseña en el Administrador de credenciales de Windows")
        self.timeout = QDoubleSpinBox(); self.timeout.setRange(1, 120); self.timeout.setSuffix(" s")
        self.cmd_timeout = QDoubleSpinBox(); self.cmd_timeout.setRange(10, 600); self.cmd_timeout.setSingleStep(10)
        self.cmd_timeout.setSuffix(" s")
        self.cmd_timeout.setToolTip("Tiempo mínimo que se espera la respuesta de cada comando en BOSGAME. "
                                    "Súbelo si el equipo es lento; al agotarse se ofrece reintentar con el doble.")
        self.base_path = QLineEdit()
        self.ports = QLineEdit(); self.ports.setPlaceholderText("p. ej. 445, 5985, 18080  o  8000-8010")
        self.ports.setToolTip("Puertos TCP que se pueden examinar (acción 12): lista separada por comas y/o rangos.")
        self.practice_service = QLineEdit()
        self.practice_port = QSpinBox(); self.practice_port.setRange(0, 65535); self.practice_port.setSpecialValueText("(sin definir)")
        self.services = QLineEdit(); self.services.setPlaceholderText("Nombres separados por coma, p. ej. sshd, W3SVC")
        self.cpu_interval = QDoubleSpinBox(); self.cpu_interval.setRange(0.2, 10); self.cpu_interval.setSingleStep(0.5); self.cpu_interval.setSuffix(" s")
        self.tcp_timeout = QDoubleSpinBox(); self.tcp_timeout.setRange(0.2, 10); self.tcp_timeout.setSingleStep(0.5); self.tcp_timeout.setSuffix(" s")
        self.ping_count = QSpinBox(); self.ping_count.setRange(1, 20)
        self.full_name = QLineEdit()
        self.group = QLineEdit()
        self.student_id = QLineEdit(); self.student_id.setPlaceholderText("p. ej. AMartinez")
        self.root_preview = QLabel(); self.root_preview.setObjectName("caption"); self.root_preview.setWordWrap(True)
        for spin in (self.port, self.timeout, self.cmd_timeout, self.practice_port,
                     self.cpu_interval, self.tcp_timeout, self.ping_count):
            spin.setMinimumWidth(120); spin.setMaximumWidth(160)

        # Ayudas de validación en línea (debajo de cada campo).
        self.help: dict[str, QLabel] = {}
        def help_for(key: str) -> QLabel:
            l = QLabel(); l.setObjectName("caption"); l.setWordWrap(True); l.setVisible(False)
            self.help[key] = l
            return l

        def form() -> QFormLayout:
            f = QFormLayout(); f.setVerticalSpacing(10); f.setHorizontalSpacing(18)
            f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            return f

        c_remote = fluent.Card("Equipo remoto", "Dirección de BOSGAME, puerto (WinRM 5985 o SSH 22) y recurso compartido SMB.", "monitor")
        f1 = form()
        _row(f1, "Nombre esperado", self.host_name)
        _row(f1, "IP o nombre DNS", self.address, help_for("address"))
        _row(f1, "Puerto", self.port, help_for("port"))
        self.smb_label = QLabel("Recurso SMB")
        smb_box = QVBoxLayout(); smb_box.setSpacing(2); smb_box.setContentsMargins(0, 0, 0, 0)
        smb_box.addWidget(self.smb_share); smb_box.addWidget(help_for("smb_share"))
        f1.addRow(self.smb_label, smb_box)
        c_remote.add(f1)

        c_cred = fluent.Card("Credenciales", "La contraseña nunca se guarda en archivos ni en el historial.", "lock")
        f2 = form()
        _row(f2, "Usuario", self.username, help_for("username"))
        _row(f2, "Contraseña", self.password)
        f2.addRow("", self.remember)
        c_cred.add(f2)

        c_student = fluent.Card("Operador", "Quien ejecuta y firma cada operación; define su carpeta personal en BOSGAME.", "person")
        f3 = form()
        _row(f3, "Nombre completo", self.full_name, help_for("full_name"))
        _row(f3, "Grupo", self.group, help_for("group"))
        _row(f3, "Identificador", self.student_id, help_for("student_id"))
        _row(f3, "Carpeta personal", self.root_preview)
        c_student.add(f3)

        lab_body = QWidget(); f4 = form(); lab_body.setLayout(f4)
        _row(f4, "Carpeta base", self.base_path, help_for("base_path"))
        rng_box = QVBoxLayout(); rng_box.setSpacing(2); rng_box.addWidget(self.ports); rng_box.addWidget(help_for("lab"))
        f4.addRow("Puertos TCP autorizados", rng_box)
        _row(f4, "Servicio de práctica", self.practice_service, help_for("practice_service"))
        _row(f4, "Puerto de práctica", self.practice_port)
        _row(f4, "Servicios a consultar", self.services, help_for("services_to_query"))
        c_lab = fluent.Card()
        c_lab.add(Collapsible("Parámetros del laboratorio", "definidos por el administrador", "settings", lab_body, True))

        adv_body = QWidget(); f5 = form(); adv_body.setLayout(f5)
        _row(f5, "Mecanismo", self.mechanism)
        _row(f5, "Espera de conexión", self.timeout)
        _row(f5, "Espera de comandos", self.cmd_timeout)
        _row(f5, "Intervalo de CPU", self.cpu_interval)
        _row(f5, "Espera prueba TCP", self.tcp_timeout)
        _row(f5, "Ecos ICMP", self.ping_count)
        c_adv = fluent.Card()
        c_adv.add(Collapsible("Avanzado", "tiempos de espera y mediciones", "clock", adv_body, False))

        for w in (self.base_path, self.student_id):
            w.textChanged.connect(self._update_preview)

        # -- botones (barra de comandos fija abajo) --
        self.btn_connect = fluent.button("Conectar", "connect", "accent")
        self.btn_test = fluent.button("Probar conexión", "test")
        self.btn_test.setToolTip("Comprueba red, puerto, credenciales, PowerShell remoto y recurso SMB sin abrir ni cambiar la sesión. "
                                 "Usa los datos del formulario aunque no estén guardados.")
        self.btn_save = fluent.button("Guardar configuración", "save")
        self.btn_prepare = fluent.button("Preparar carpeta personal", "new_folder", "subtle")
        self.btn_identify = fluent.button("Registrar identificación", "id", "subtle")
        self.btn_test.clicked.connect(lambda: self.on_test())
        self.btn_save.clicked.connect(lambda: self.on_save())
        self.btn_connect.clicked.connect(lambda: self.on_connect_toggle())
        self.btn_prepare.clicked.connect(lambda: self.on_prepare())
        self.btn_identify.clicked.connect(lambda: self.on_identify())
        bar = QWidget(); bar.setObjectName("commandBar")
        bl = QHBoxLayout(bar); bl.setContentsMargins(0, 10, 0, 0); bl.setSpacing(8)
        for b in (self.btn_connect, self.btn_test, self.btn_save):
            bl.addWidget(b)
        bl.addStretch()
        bl.addWidget(self.btn_prepare); bl.addWidget(self.btn_identify)
        self.btn_shift = fluent.button("Cerrar turno", "lock", "subtle")
        self.btn_shift.setToolTip("Deja el servicio autorizado en Running con su puerto accesible, guarda historial e "
                                  "informe y cierra las conexiones.")
        self.btn_shift.clicked.connect(lambda: self.open_shift())
        bl.addWidget(self.btn_shift)

        # -- resultados: etapas de «Probar conexión» y registro de actividad --
        self.stages = make_table(["Etapa", "Resultado", "ms", "Detalle"], "Pulsa «Probar conexión».", "test")
        self.stages.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.stages.setWordWrap(True)
        self.c_stages = fluent.Card("Prueba de conexión", "Cada etapa indica qué corregir si falla.", "test")
        self.c_stages.add(self.stages)
        self.c_stages.setVisible(False)
        self.feed = fluent.ActivityFeed("Aquí aparecerán las operaciones de conexión, identificación y carpeta.")
        self.feed.setMinimumHeight(180)
        c_feed = fluent.Card("Actividad", "Resultado de cada operación; clic en una entrada para ver el detalle.", "list")
        c_feed.add(self.feed, 1)

        left = QVBoxLayout(); left.setSpacing(14)
        for c in (c_remote, c_cred, c_student):
            left.addWidget(c)
        left.addStretch()
        right = QVBoxLayout(); right.setSpacing(14)
        for c in (c_lab, c_adv, self.c_stages):
            right.addWidget(c)
        right.addWidget(c_feed, 1)
        body = QWidget()
        grid = QHBoxLayout(body); grid.setContentsMargins(2, 2, 10, 2); grid.setSpacing(16)
        grid.addLayout(left, 1); grid.addLayout(right, 1)
        scroll = QScrollArea(); scroll.setObjectName("formScroll"); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame); scroll.setWidget(body)
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll, 1)
        root.addWidget(bar)

        self.load_from(session.config)
        for w in (self.host_name, self.address, self.username, self.full_name, self.group, self.student_id,
                  self.base_path, self.practice_service, self.services):
            w.textChanged.connect(lambda *_: self._validate_live())
        self.ports.textChanged.connect(lambda *_: self._validate_live())
        self.smb_share.textChanged.connect(lambda *_: self._validate_live())
        for w in (self.port, self.practice_port):
            w.valueChanged.connect(lambda *_: self._validate_live())
        session.connection_changed.connect(self._on_connection_changed)
        session.config_changed.connect(self._refresh_buttons)
        session.config_changed.connect(self._sync_services)
        self._validate_live()
        self._refresh_buttons()

    def open_shift(self) -> None:
        from ui.shift_dialog import ShiftDialog
        ShiftDialog(self.session, self).exec()

    def _toggle_password(self) -> None:
        hidden = self.password.echoMode() == QLineEdit.EchoMode.Password
        self.password.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self._eye.setIcon(fluent.icon("eye_off" if hidden else "eye"))

    # -- validación en línea ---------------------------------------------------------
    _WIDGET_OF = {"address": "address", "port": "port", "username": "username", "full_name": "full_name",
                  "group": "group", "student_id": "student_id", "base_path": "base_path",
                  "practice_service": "practice_service", "services_to_query": "services", "lab": "ports",
                  "tcp_ports": "ports", "smb_share": "smb_share"}

    def _validate_live(self) -> None:
        """Marca en rojo los campos inválidos y explica por qué, mientras se escribe.
        Cada bloque (conexión, laboratorio, operador) se valida por separado para mostrar todos los errores."""
        errors: dict[str, str] = {}
        checks = (
            lambda: ConnectionConfig(**self._conn_kwargs()),
            lambda: LabConfig(**self._lab_kwargs()),
            lambda: StudentConfig(full_name=self.full_name.text(), group=self.group.text(),
                                  student_id=self.student_id.text()),
        )
        for i, check in enumerate(checks):
            try:
                check()
            except ValidationError as e:
                for err in e.errors():
                    loc = [str(x) for x in err["loc"]]
                    key = loc[0] if loc and loc[0] in self._WIDGET_OF else ("lab" if i == 1 else None)
                    key = "lab" if key == "tcp_ports" else key
                    if key and key not in errors:
                        errors[key] = str(err["msg"]).removeprefix("Value error, ")
        self._form_errors = errors
        for key, lab in self.help.items():
            msg = errors.get(key, "")
            lab.setText(f"✖ {msg}" if msg else ""); lab.setVisible(bool(msg))
            lab.setStyleSheet(f"color: {PALETTE['error']};" if msg else "")
        for key, attr in self._WIDGET_OF.items():
            w = getattr(self, attr)
            invalid = key in errors
            if bool(w.property("invalid")) != invalid:
                w.setProperty("invalid", invalid)
                w.style().unpolish(w); w.style().polish(w)
        self._refresh_buttons()

    # -- formulario <-> configuración ------------------------------------------
    def load_from(self, cfg: AppConfig) -> None:
        c, l, s = cfg.connection, cfg.lab, cfg.student
        self.mechanism.blockSignals(True)
        self.mechanism.setCurrentIndex(max(0, self.mechanism.findData(c.mechanism)))
        self.mechanism.blockSignals(False)
        self.host_name.setText(c.host_name); self.address.setText(c.address); self.port.setValue(c.port)
        self.smb_share.setText(l.smb_share)
        self.username.setText(c.username); self.timeout.setValue(c.timeout_s)
        self.cmd_timeout.setValue(c.command_timeout_s)
        self.base_path.setText(l.base_path); self.ports.setText(l.ports_text())
        self.practice_service.setText(l.practice_service); self.practice_port.setValue(l.practice_port or 0)
        self.services.setText(", ".join(l.services_to_query)); self.cpu_interval.setValue(l.cpu_interval_s)
        self.tcp_timeout.setValue(l.tcp_timeout_s); self.ping_count.setValue(l.ping_count)
        self.full_name.setText(s.full_name); self.group.setText(s.group); self.student_id.setText(s.student_id)
        self.remember.setChecked(bool(c.address and c.username and load_password(c)))
        self._update_preview()
        self._mechanism_visibility()

    def _conn_kwargs(self) -> dict:
        return dict(host_name=self.host_name.text().strip(), address=self.address.text(), port=self.port.value(),
                    username=self.username.text(), timeout_s=self.timeout.value(),
                    command_timeout_s=self.cmd_timeout.value(), mechanism=self.mechanism.currentData() or "psrp")

    def _lab_kwargs(self) -> dict:
        return dict(base_path=self.base_path.text(), smb_share=self.smb_share.text(), tcp_ports=self.ports.text(),
                    practice_service=self.practice_service.text(), practice_port=self.practice_port.value() or None,
                    services_to_query=self.services.text().split(","), cpu_interval_s=self.cpu_interval.value(),
                    tcp_timeout_s=self.tcp_timeout.value(), ping_count=self.ping_count.value())

    def _mechanism_visibility(self) -> None:
        psrp = (self.mechanism.currentData() or "psrp") == "psrp"
        self.smb_label.setVisible(psrp); self.smb_share.setVisible(psrp)

    def _mechanism_changed(self) -> None:
        """Al cambiar de mecanismo se propone su puerto (5985 para PSRP, 22 para SSH) si no se había personalizado."""
        new = self.mechanism.currentData() or "psrp"
        if self.port.value() in DEFAULT_PORT.values():
            self.port.setValue(DEFAULT_PORT[new])
        self._mechanism_visibility()
        self._validate_live()

    def build_config(self) -> AppConfig:
        """Construye y valida la configuración. Lanza ValidationError si algo es inválido."""
        return AppConfig(connection=ConnectionConfig(**self._conn_kwargs()), lab=LabConfig(**self._lab_kwargs()),
                         student=StudentConfig(full_name=self.full_name.text(), group=self.group.text(),
                                               student_id=self.student_id.text()),
                         ui=self.session.config.ui, local_dir=self.session.config.local_dir)

    def _update_preview(self) -> None:
        try:
            self.root_preview.setText(personal_root(self.base_path.text(), self.student_id.text()))
            self.student_id.setProperty("invalid", False)
        except PathValidationError as e:
            self.root_preview.setText(f"⚠ {e}")
            self.student_id.setProperty("invalid", bool(self.student_id.text()))
        self.student_id.style().unpolish(self.student_id); self.student_id.style().polish(self.student_id)

    def _apply_form(self) -> bool:
        try:
            cfg = self.build_config()
        except ValidationError as e:
            msgs = [f"• {'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
            dialogs.warn(self, "Configuración no válida", "Corrige estos campos:", "\n".join(msgs))
            return False
        if self.session.connected and (cfg.connection != self.session.config.connection):
            dialogs.info(self, "Conexión activa", "Desconecta antes de cambiar los parámetros de acceso.")
            return False
        cfg.save()
        pwd = self.password.text()
        if self.remember.isChecked() and pwd:
            save_password(cfg.connection, pwd)
        elif not self.remember.isChecked():
            delete_password(cfg.connection)
        self.session.set_config(cfg)
        return True

    # -- acciones ----------------------------------------------------------------
    def on_save(self) -> None:
        if self._apply_form():
            op = workspace.record_config_saved(self.session, self.remember.isChecked() and bool(
                self.password.text() or load_password(self.session.config.connection)))
            self.feed.add_op(op)
            toast.show("ok" if not op.error else "error", "Configuración guardada" if not op.error else op.action_name,
                       op.error or "Los datos de conexión, laboratorio y operador quedaron guardados.")

    def on_connect_toggle(self) -> None:
        if self.session.connected:
            self._start(workspace.disconnect, self.session)
            return
        if not self._apply_form():
            return
        c = self.session.config.connection
        if not c.address or not c.username:
            dialogs.warn(self, "Faltan datos", "Indica la IP o el nombre del equipo y el usuario.")
            return
        pwd = self.password.text() or load_password(c)
        if not pwd:
            dialogs.warn(self, "Falta la contraseña",
                         "Escribe la contraseña (o guárdala en el Administrador de credenciales).")
            return
        self.log(f"Conectando a {c.address}:{c.port} como {c.username}…\n")
        self._start(workspace.connect, self.session, pwd, on_fail=lambda e: self._connect_failed(e, pwd))

    def _sync_services(self) -> None:
        names = ", ".join(self.session.config.lab.services_to_query)
        if self.services.text().replace(" ", "") != names.replace(" ", ""):
            self.services.setText(names)

    # -- probar conexión (acción 3, sin abrir sesión) ---------------------------------
    STAGE_STYLE = {"ok": ("✔ Correcto", "ok"), "aviso": ("▲ Aviso", "warn"),
                   "error": ("✖ Falla", "error"), "omitido": ("– Omitida", "muted")}

    def on_test(self) -> None:
        try:
            cfg = self.build_config()
        except ValidationError as e:
            msgs = [f"• {'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
            dialogs.warn(self, "Configuración no válida", "Corrige estos campos:", "\n".join(msgs))
            return
        pwd = self.password.text() or load_password(cfg.connection) or ""
        self.log(f"Probando la conexión con {cfg.connection.address or '(sin IP)'}:{cfg.connection.port}…\n")
        self._start(workspace.test_connection, self.session, pwd, cfg, on_done=self._tested,
                    label="Probando la conexión con BOSGAME…")

    def _tested(self, op: OpResult) -> None:
        self._set_busy(False)
        stages = (op.data or {}).get("etapas", []) if isinstance(op.data, dict) else []
        self.c_stages.setVisible(bool(stages))
        self.stages.setRowCount(len(stages))
        for r, st in enumerate(stages):
            text, ckey = self.STAGE_STYLE[st["estado"]]
            color = PALETTE[ckey]
            state = QTableWidgetItem(text); state.setForeground(QColor(color))
            ms = QTableWidgetItem("" if st["ms"] is None else f"{st['ms']:.0f}")
            for c, item in enumerate([QTableWidgetItem(st["etapa"]), state, ms, QTableWidgetItem(st["detalle"])]):
                self.stages.setItem(r, c, item)
        self.stages.resizeColumnsToContents()
        self.stages.resizeRowsToContents()
        self.stages.setMinimumHeight(min(320, 40 + sum(self.stages.rowHeight(r) for r in range(len(stages)))))
        self.feed.add_op(op)
        failed = [st["etapa"] for st in stages if st["estado"] == "error"]
        toast.show("error" if failed else "ok", "Prueba de conexión",
                   f"Falla en: {', '.join(failed)}." if failed else "Todas las etapas pasaron.")

    def reconnect(self) -> None:
        """Vuelve a abrir la sesión con los datos guardados (contraseña del formulario o de credenciales)."""
        if self.session.connected or self._busy:
            return
        c = self.session.config.connection
        pwd = self.password.text() or load_password(c)
        if not pwd:
            pwd, ok = QInputDialog.getText(self, "Reconectar", f"Contraseña de {c.username}@{c.address}:",
                                           QLineEdit.EchoMode.Password)
            if not ok or not pwd:
                return
        self.log(f"Reconectando a {c.address}:{c.port} como {c.username}…\n")
        self._start(workspace.connect, self.session, pwd, on_fail=lambda e: self._connect_failed(e, pwd))

    def _connect_failed(self, e: Exception, pwd: str) -> None:
        self._set_busy(False)
        if isinstance(e, UnknownHostKey):
            if dialogs.confirm(
                    self, "Confirmar identidad del equipo", f"Es la primera conexión a {e.address}.",
                    f"Huella {e.key_type}:\nSHA256:{e.fingerprint}\n\nCompárala con la de BOSGAME. En BOSGAME ejecuta:\n"
                    "ssh-keygen -lf C:\\ProgramData\\ssh\\ssh_host_ed25519_key.pub\n\n¿Confías en este equipo?",
                    accept="Confiar y conectar", reject="No confiar"):
                c = self.session.config.connection
                self.session.backend.trust_host_key(c.address, c.port, e.key)  # type: ignore[attr-defined]
                self.log("Huella guardada. Reintentando…\n")
                self._start(workspace.connect, self.session, pwd)
            return
        self._show_error(e)

    def on_prepare(self) -> None:
        if self._apply_form():
            self._start(workspace.prepare_workspace, self.session)

    def on_identify(self) -> None:
        if self._apply_form():
            self._start(workspace.write_identification, self.session)

    # -- utilidades -------------------------------------------------------------
    def _start(self, fn, *args, on_fail=None, on_done=None, label: str = "Trabajando en BOSGAME…") -> None:
        self._set_busy(True)
        run_async(fn, *args, on_done=on_done or self._done, on_fail=on_fail or self._show_error, label=label)

    def _done(self, op: OpResult) -> None:
        self._set_busy(False)
        self.feed.add_op(op)
        if op.action == 4 and isinstance(op.data, list):
            lines = []
            for item in op.data:
                state = "creado" if item["existe"] and not item["existia"] else ("conservado" if item["existe"] else "FALTA")
                lines.append(f"{item['tipo']}: {state} · {item['ruta']}")
            self.feed.add_entry("ok" if op.verified else "warn", "Estructura de la carpeta personal",
                                f"{len(lines)} elemento(s) comprobados.", "\n".join(lines))
        if op.action in (2, 4) or op.error:
            kind = "error" if op.error else ("ok" if op.verified else "warn")
            toast.show(kind, op.action_name, (op.error or op.message or "")[:200])

    def _show_error(self, e: Exception) -> None:
        self._set_busy(False)
        hint = getattr(e, "hint", "")
        self.feed.add_entry("error", "Operación fallida", f"{e} {hint}".strip())
        dialogs.error(self, "Operación fallida", str(e), hint)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._refresh_buttons()

    def _on_connection_changed(self, _connected: bool) -> None:
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        connected = self.session.connected
        ready = connected and self.session.config.student.complete and not self._busy
        self.btn_connect.setText("Desconectar" if connected else ("Conectando…" if self._busy else "Conectar"))
        fluent.style_button(self.btn_connect, "disconnect" if connected else "connect",
                            "subtle" if connected else "accent")
        self.btn_connect.style().unpolish(self.btn_connect); self.btn_connect.style().polish(self.btn_connect)
        invalid = bool(getattr(self, "_form_errors", None))
        self.btn_connect.setEnabled(not self._busy and (connected or not invalid))
        self.btn_save.setEnabled(not self._busy and not invalid)
        tip_invalid = "Corrige los campos marcados en rojo." if invalid else ""
        self.btn_save.setToolTip(tip_invalid)
        if not connected:
            self.btn_connect.setToolTip(tip_invalid)
        self.btn_test.setEnabled(not self._busy)
        self.btn_prepare.setEnabled(ready)
        if hasattr(self, "btn_shift"):
            self.btn_shift.setEnabled(connected and not self._busy)
        self.btn_identify.setEnabled(ready)
        tip = "" if ready else "Requiere conexión activa y datos completos del operador (guardados)."
        self.btn_prepare.setToolTip(tip); self.btn_identify.setToolTip(tip)

    def log(self, text: str) -> None:
        """Mensaje informativo en el registro de actividad (p. ej. «Conectando a …»)."""
        text = text.strip()
        if text:
            self.feed.add_entry("info", text.splitlines()[0], "\n".join(text.splitlines()[1:]))
