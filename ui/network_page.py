"""Sección 'Red y servicios': acciones 10 a 15."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QSpinBox, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from app.session import Session
from core import netprobe
from core.result import OpResult
from core.units import or_na
from ops import network, port_lab, services
from ui import fluent, dialogs
from ui.theme import PALETTE
from ui.service_picker import ServicePicker
from ui.widgets import ConnectedSection, NumItem, bind_selection, make_table, selection_label

STATE_COLORS = {netprobe.ACCEPTED: "ok", netprobe.REFUSED: "muted", netprobe.UNKNOWN: "warn"}  # claves de PALETTE
STATE_TEXT = {netprobe.ACCEPTED: "● Aceptado", netprobe.REFUSED: "○ Rechazado", netprobe.UNKNOWN: "▲ Indeterminado"}


def console() -> QPlainTextEdit:
    c = QPlainTextEdit()
    c.setObjectName("console")
    c.setReadOnly(True)
    return c


def lines(values) -> str:
    return "\n".join(str(v) for v in values) if values else "No disponible"


# -- Acción 10 ------------------------------------------------------------------
class NetworkTab(ConnectedSection):
    HEAD = ["Interfaz", "Estado", "MAC", "IPv4 / máscara", "IPv6", "Puerta de enlace", "DNS", "DHCP", "Sesión"]

    def __init__(self, session: Session):
        super().__init__(session)
        btn = fluent.button("Consultar red de BOSGAME", "refresh", "accent")
        btn.clicked.connect(lambda: self.launch(network.network_config, on_done=self.show))
        self.remote_buttons.append(btn)
        self.summary = QLabel(); self.summary.setObjectName("muted"); self.summary.setWordWrap(True)
        self.table = make_table(self.HEAD, "Pulsa «Consultar red de BOSGAME».", "network")
        note = QLabel(f"Fuente: {network.NETWORK_SOURCE}. Se muestran todas las interfaces, incluidas las "
                      "desconectadas; los campos vacíos aparecen como 'No disponible'.")
        note.setObjectName("muted"); note.setWordWrap(True)
        top = QHBoxLayout(); top.addWidget(btn); top.addWidget(self.status, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(note); lay.addWidget(self.summary)
        lay.addWidget(self.table, 1)
        self._on_connection()

    def show(self, op: OpResult) -> None:
        self.summary.setText(op.message)
        self.table.setRowCount(len(op.data))
        for r, it in enumerate(op.data):
            v4 = [f"{a['ip']} / {a.get('mascara') or '?'} (/{a['prefijo']})" for a in it["ipv4"]]
            v6 = [f"{a['ip']}/{a['prefijo']}" for a in it["ipv6"]]
            cells = [f"{it['nombre']}\n{it.get('descripcion') or ''}", or_na(it.get("estado")),
                     or_na(it.get("mac")), lines(v4), lines(v6), lines(it["puerta_enlace"]), lines(it["dns"]),
                     or_na(it.get("dhcp")), "● Usada por la sesión" if it["sesion"] else ""]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if text == "No disponible":
                    item.setForeground(QColor(PALETTE["muted"]))
                if it["sesion"]:
                    item.setBackground(QColor(PALETTE["highlight"]))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.table.resizeRowsToContents()


# -- Acción 11 ------------------------------------------------------------------
class ConnectivityTab(ConnectedSection):
    show_disconnected = False

    def __init__(self, session: Session):
        super().__init__(session)
        btn = fluent.button("Comprobar conectividad", "network", "accent")
        btn.clicked.connect(lambda: self.launch(network.connectivity, on_done=self.show,
                                                busy_text="Enviando ecos y probando el puerto…"))
        self.local_buttons.append(btn)
        self.target = QLabel(); self.target.setObjectName("muted")
        self.l_icmp, self.l_tcp, self.l_ssh = (QLabel("—") for _ in range(3))
        for l in (self.l_icmp, self.l_tcp, self.l_ssh):
            l.setWordWrap(True)
        g = QGroupBox("Resultado por método")
        f = QFormLayout(g); f.setVerticalSpacing(10)
        f.addRow("ICMP (ping)", self.l_icmp)
        f.addRow("TCP al puerto de la sesión", self.l_tcp)
        f.addRow("Sesión remota", self.l_ssh)
        self.table = make_table(["Eco", "Resultado", "Tiempo (ms)", "TTL"], "Pulsa «Comprobar conectividad».", "network")
        note = QLabel("Las pruebas se hacen desde este equipo (cliente) hacia BOSGAME y no requieren sesión remota. "
                      "Un ping sin respuesta no demuestra que BOSGAME esté apagado: Windows bloquea ICMP por defecto. "
                      "Para permitirlo, en BOSGAME (PowerShell como administrador): New-NetFirewallRule -DisplayName "
                      "\"CoreSync ICMPv4 eco\" -Protocol ICMPv4 -IcmpType 8 -Direction Inbound -Action Allow")
        note.setObjectName("muted"); note.setWordWrap(True)
        note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.verdict = QLabel(); self.verdict.setWordWrap(True); self.verdict.setObjectName("verdict")
        self.verdict.setVisible(False)
        top = QHBoxLayout(); top.addWidget(btn); top.addWidget(self.target); top.addWidget(self.status, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(self.verdict); lay.addWidget(note); lay.addWidget(g)
        lay.addWidget(QLabel("Ecos ICMP")); lay.addWidget(self.table, 1)
        session.config_changed.connect(self._update_target)
        self._update_target()
        self._on_connection()

    def _update_target(self) -> None:
        c = self.session.config.connection
        self.target.setText(f"Destino: {c.address or '(sin configurar)'}")

    @staticmethod
    def _paint(label: QLabel, key: str) -> None:
        label.setStyleSheet(f"color: {PALETTE[key]};")

    def show(self, op: OpResult) -> None:
        d = op.data
        key, text = d.get("veredicto") or ("info", "")
        self.verdict.setText(("✔ " if key == "ok" else "⚠ " if key == "warn" else "✖ ") + text)
        self.verdict.setStyleSheet(f"color: {PALETTE[key]}; font-weight: 600; padding: 6px 2px;")
        self.verdict.setVisible(bool(text))
        i = d["icmp"]
        self._paint(self.l_icmp, "ok" if i["recibidos"] else "warn")
        self._paint(self.l_tcp, "ok" if d["tcp"]["state"] == "aceptado" else "error")
        if d["ssh"]:
            self._paint(self.l_ssh, "ok" if d["ssh"]["ok"] else "error")
        else:
            self.l_ssh.setStyleSheet("")
        if i["recibidos"]:
            self.l_icmp.setText(f"{i['recibidos']}/{i['enviados']} respuestas de {i['direccion']} · mín {i['min_ms']} "
                                f"/ media {i['media_ms']} / máx {i['max_ms']} ms · pérdida {i['perdida_pct']} %\n"
                                f"Método: {i['metodo']}")
        else:
            self.l_icmp.setText(f"Filtrado o sin respuesta ({i['error'] or 'ningún eco respondido'}). Windows bloquea "
                                f"el ping por defecto; no implica que el equipo esté apagado.\nMétodo: {i['metodo']}")
        t = d["tcp"]
        self.l_tcp.setText(f"{STATE_TEXT[t['state']]} · puerto {t['port']} en {t['ms']} ms · {t['detail']}\n"
                           f"Método: {t['metodo']}")
        s = d["ssh"]
        self.l_ssh.setText("No hay sesión activa (no se probó)." if not s else
                           (f"Sesión remota activa · {s['equipo']} contesta por PowerShell en {s['ms']} ms" if s["ok"]
                            else f"Sin respuesta: {s['error']}")
                           + (f"\nMétodo: {s['metodo']}" if s else ""))
        reps = i["respuestas"]
        self.table.setRowCount(len(reps))
        for r, rep in enumerate(reps):
            status = QTableWidgetItem(("✔ " if rep["ok"] else "— filtrado · ") + rep["status"])
            status.setForeground(QColor(PALETTE["ok"] if rep["ok"] else PALETTE["warn"]))
            self.table.setItem(r, 0, NumItem(rep["seq"]))
            self.table.setItem(r, 1, status)
            self.table.setItem(r, 2, NumItem(rep["rtt_ms"], "< 1" if rep["rtt_ms"] == 0 else None))
            self.table.setItem(r, 3, NumItem(rep["ttl"]))
        self.table.resizeColumnsToContents()


# -- Acción 12 ------------------------------------------------------------------
class PortsTab(ConnectedSection):
    show_disconnected = False
    HEAD = ["Puerto", "Resultado", "Tiempo (ms)", "Detalle", "Escucha en BOSGAME", "PID", "Proceso"]

    def __init__(self, session: Session):
        super().__init__(session)
        btn = fluent.button("Examinar rango autorizado", "search", "accent")
        btn.clicked.connect(lambda: self.launch(network.scan_ports, on_done=self.show, busy_text="Examinando…"))
        self.local_buttons.append(btn)
        self.range = QLabel(); self.range.setObjectName("muted")
        self.summary = QLabel(); self.summary.setWordWrap(True)
        self.table = make_table(self.HEAD, "Pulsa «Examinar rango autorizado».", "port")
        self.table.setSortingEnabled(True)
        note = QLabel("Solo se examina el rango autorizado de la configuración. Aceptado = completó la conexión; "
                      "rechazado = BOSGAME respondió con RST; indeterminado = sin respuesta en el tiempo de espera "
                      "(no prueba nada). Con sesión remota se contrasta con los puertos en escucha dentro de BOSGAME.")
        note.setObjectName("muted"); note.setWordWrap(True)
        top = QHBoxLayout(); top.addWidget(btn); top.addWidget(self.range); top.addWidget(self.status, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(note); lay.addWidget(self.summary)
        lay.addWidget(self.table, 1)
        session.config_changed.connect(self._update_range)
        self._update_range()
        self._on_connection()

    def _update_range(self) -> None:
        l, c = self.session.config.lab, self.session.config.connection
        self.range.setText(f"{c.address or '(sin destino)'} · puertos autorizados {l.ports_text()} · "
                           f"espera {l.tcp_timeout_s:g} s")

    def show(self, op: OpResult) -> None:
        self.summary.setText(op.message)
        rows = op.data["puertos"]
        practice = self.session.config.lab.practice_port
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, p in enumerate(rows):
            remote = {None: "– sin contraste", True: "Sí", False: "No"}[p["escucha_remota"]]
            state = QTableWidgetItem(STATE_TEXT[p["state"]])
            state.setForeground(QColor(PALETTE[STATE_COLORS[p["state"]]]))
            cells = [NumItem(p["port"], f"{p['port']}" + ("  (práctica)" if p["port"] == practice else "")), state,
                     NumItem(p["ms"]), QTableWidgetItem(p["detail"]), QTableWidgetItem(remote),
                     QTableWidgetItem(p["pid"] or ""), QTableWidgetItem(p["proceso"] or "")]
            for c, item in enumerate(cells):
                if p["state"] == netprobe.ACCEPTED:
                    item.setBackground(QColor(PALETTE["highlight"]))
                self.table.setItem(r, c, item)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()


# -- Acciones 13 y 14 -----------------------------------------------------------
class ServicesTab(ConnectedSection):
    HEAD = ["Servicio", "Nombre visible", "Estado", "Inicio", "PID", "Cuenta", "Ejecutable"]

    def __init__(self, session: Session):
        super().__init__(session)
        btn = fluent.button("Consultar servicios", "refresh", "accent")
        btn.clicked.connect(self.query)
        self.btn_pick = fluent.button("Elegir servicios…", "filter")
        self.btn_pick.setToolTip("Elige libremente qué servicios consultar entre todos los de BOSGAME.")
        self.btn_pick.clicked.connect(self.pick)
        self.remote_buttons += [btn, self.btn_pick]
        self.summary = QLabel(); self.summary.setObjectName("muted"); self.summary.setWordWrap(True)
        self.chosen = QLabel(); self.chosen.setObjectName("muted"); self.chosen.setWordWrap(True)
        self.table = make_table(self.HEAD, "Pulsa «Consultar servicios».", "service")
        self.selected = selection_label()
        bind_selection(self.table, self.selected, self._describe_row)

        self.g_manage = QGroupBox()
        self.btn_start, self.btn_stop, self.btn_restart = (QPushButton(t) for t in ("Iniciar", "Detener", "Reiniciar"))
        self.btn_start.clicked.connect(lambda: self.manage("start"))
        self.btn_stop.clicked.connect(lambda: self.manage("stop"))
        self.btn_restart.clicked.connect(lambda: self.manage("restart"))
        self.remote_buttons += [self.btn_start, self.btn_stop, self.btn_restart]
        self.demo = QLabel(); self.demo.setObjectName("muted")
        self._demonstrated: set[str] = set()
        self.log = console(); self.log.setMaximumHeight(170)
        ml = QVBoxLayout(self.g_manage)
        row = QHBoxLayout()
        for b in (self.btn_start, self.btn_stop, self.btn_restart):
            row.addWidget(b)
        row.addWidget(self.demo, 1)
        ml.addLayout(row); ml.addWidget(self.log)

        top = QHBoxLayout(); top.addWidget(btn); top.addWidget(self.btn_pick); top.addWidget(self.status, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(self.chosen); lay.addWidget(self.summary)
        lay.addWidget(self.table, 1); lay.addWidget(self.selected)
        lay.addWidget(self.g_manage)
        session.config_changed.connect(self._update_service)
        self._update_service()
        self._update_demo()
        self._on_connection()

    def _describe_row(self, row: int) -> str | None:
        item = self.table.item(row, 0)
        state = self.table.item(row, 2)
        return f"{item.text().replace('  (práctica)', '')} · {state.text()}" if item and state else None

    def _update_service(self) -> None:
        names = self.session.config.lab.services_to_query
        self.chosen.setText("Servicios a consultar: " + (", ".join(names) if names else
                                                         "ninguno. Usa «Elegir servicios…».")
                            + " (el servicio de práctica siempre se incluye).")
        name = self.session.config.lab.practice_service
        self.g_manage.setTitle(f"Acción 14 · Servicio de práctica autorizado: {name or '(sin definir)'}")
        self.g_manage.setEnabled(bool(name))

    def _update_demo(self) -> None:
        labels = {"start": "Iniciar", "stop": "Detener", "restart": "Reiniciar"}
        self.demo.setText("Demostradas y verificadas: " + "  ".join(
            f"{'✔' if k in self._demonstrated else '–'} {v}" for k, v in labels.items()))

    def query(self) -> None:
        self.launch(services.query_services, on_done=self.show)

    def pick(self) -> None:
        self.launch(services.list_all, on_done=self._open_picker, busy_text="Leyendo la lista de servicios de BOSGAME…")

    def _open_picker(self, op: OpResult) -> None:
        dlg = ServicePicker(self, op.data, self.session.config.lab.services_to_query)
        if not dlg.exec():
            return
        cfg = self.session.config.model_copy(deep=True)
        cfg.lab.services_to_query = dlg.selected_names()
        cfg.save()
        self.session.set_config(cfg)
        self.query()

    def show(self, op: OpResult) -> None:
        self.summary.setText(op.message + " Estado leído del Administrador de servicios (no se deduce por el puerto).")
        self.table.setRowCount(len(op.data))
        for r, s in enumerate(op.data):
            state = s.get("estado") or "No existe"
            color = {"Running": PALETTE["ok"], "Stopped": PALETTE["muted"]}.get(state, PALETTE["warn"])
            cells = [QTableWidgetItem(s["nombre"] + ("  (práctica)" if s.get("practica") else "")),
                     QTableWidgetItem(or_na(s.get("mostrar")) if s["existe"] else "—"),
                     QTableWidgetItem(state), QTableWidgetItem(or_na(s.get("inicio")) if s["existe"] else "—"),
                     NumItem(s.get("pid"), str(s["pid"]) if s.get("pid") else "—"),
                     QTableWidgetItem(or_na(s.get("cuenta")) if s["existe"] else "—"),
                     QTableWidgetItem(or_na(s.get("ruta")) if s["existe"] else "—")]
            cells[2].setForeground(QColor(color if s["existe"] else PALETTE["error"]))
            for c, item in enumerate(cells):
                if s.get("practica"):
                    item.setBackground(QColor(PALETTE["highlight"]))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()

    def manage(self, action: str) -> None:
        name = self.session.config.lab.practice_service
        if action in ("stop", "restart") and not dialogs.confirm(
                self, "Confirmar", f"¿{services.ACTIONS[action][2]} el servicio {name} en BOSGAME?",
                accept=services.ACTIONS[action][2], reject="Cancelar", danger=True):
            return
        self.log.appendPlainText(f"> Instrucción a ejecutar:\n{services.service_body(name, action).strip()}\n")
        self.launch(services.manage_service, action, on_done=lambda op: self._managed(op, action),
                    busy_text=f"{services.ACTIONS[action][2]} {name}…", always=True)

    def _managed(self, op: OpResult, action: str) -> None:
        self.log.appendPlainText(port_lab.describe(op).split("Instrucción:")[0]
                                 + (op.message or "") + (f"\nError: {op.error}" if op.error else "") + "\n")
        if op.verified:
            self._demonstrated.add(action)
            self._update_demo()
        if self.session.connected:
            self.query()


# -- Acción 15 ------------------------------------------------------------------
class PortLabTab(ConnectedSection):
    def __init__(self, session: Session):
        super().__init__(session)
        self.cycle = port_lab.PortLabCycle()
        self._previewed: tuple | None = None

        self.context = QLabel(); self.context.setWordWrap(True)
        g_ctx = QGroupBox("Contexto del diagnóstico")
        QVBoxLayout(g_ctx).addWidget(self.context)

        # Pasos de la secuencia de demostración
        self.step_labels = {k: QLabel() for k, _ in port_lab.STEPS}
        g_steps = QGroupBox("Secuencia")
        sl = QVBoxLayout(g_steps)
        for k, _ in port_lab.STEPS:
            sl.addWidget(self.step_labels[k])
        self.btn_initial = fluent.button("1 · Guardar estado inicial", "save")
        self.btn_explore = fluent.button("2 · Explorar rango", "search")
        self.btn_verify = fluent.button("Verificar cierre", "shield")
        self.btn_evidence = fluent.button("Guardar evidencia de corrección", "evidence")
        self.btn_restore = fluent.button("5 · Restaurar y comprobar", "restore")
        self.btn_reset = fluent.button("Nuevo ciclo", "refresh"); self.btn_reset.setProperty("flat", True)
        self.btn_initial.clicked.connect(lambda: self._run(port_lab.initial_step, self.cycle))
        self.btn_explore.clicked.connect(self._explore)
        self.btn_verify.clicked.connect(lambda: self._run(port_lab.check_closure, port_lab.RECHECK_S,
                                                          set(self.cycle.killed_pids), track=True,
                                                          busy=f"Verificando (dos lecturas separadas {port_lab.RECHECK_S:g} s)…"))
        self.btn_evidence.clicked.connect(lambda: self._run(port_lab.correction_evidence_step, self.cycle))
        self.btn_restore.clicked.connect(self._restore)
        self.btn_reset.clicked.connect(self._reset)
        self.remote_buttons += [self.btn_initial, self.btn_explore, self.btn_verify, self.btn_evidence, self.btn_restore]
        self.local_buttons.append(self.btn_reset)
        grid = QGridLayout()
        for i, b in enumerate([self.btn_initial, self.btn_explore, self.btn_verify, self.btn_evidence,
                               self.btn_restore, self.btn_reset]):
            grid.addWidget(b, i // 3, i % 3)
        sl.addLayout(grid)

        # Menú de instrucciones
        self.option = QComboBox()
        for n, label in port_lab.MENU.items():
            self.option.addItem(f"{n} · {label}", n)
        self.pid = QSpinBox(); self.pid.setRange(0, 2_147_483_647); self.pid.setSpecialValueText("(sin PID)")
        self.name = QLineEdit(); self.name.setPlaceholderText("Nombre de proceso o servicio (opción 2)")
        self.btn_detect = fluent.button("Detectar PID", "search")
        self.btn_detect.setToolTip("Busca qué PID escucha ahora en el puerto de práctica (opción 1) y lo escribe en PID.")
        self.btn_detect.clicked.connect(lambda: self._run(port_lab.run_option, 1, None, None, track=True,
                                                          busy="Buscando el PID del puerto de práctica…"))
        self.pid_hint = QLabel(); self.pid_hint.setObjectName("muted"); self.pid_hint.setWordWrap(True)
        self.detected_pid: int | None = None
        self.btn_preview = fluent.button("Ver instrucción", "eye")
        self.btn_exec = fluent.button("Ejecutar instrucción mostrada", "play", "accent")
        self.btn_preview.clicked.connect(self._preview)
        self.btn_exec.clicked.connect(self._execute)
        self.remote_buttons += [self.btn_exec, self.btn_detect]
        self.local_buttons.append(self.btn_preview)
        for w in (self.option.currentIndexChanged, self.pid.valueChanged, self.name.textChanged):
            w.connect(self._invalidate_preview)
        g_menu = QGroupBox("Menú de instrucciones (la aplicación no elige la solución)")
        mf = QFormLayout(g_menu)
        mf.addRow("Instrucción", self.option)
        pid_row = QHBoxLayout(); pid_row.addWidget(self.pid, 1); pid_row.addWidget(self.btn_detect)
        mf.addRow("PID", pid_row)
        mf.addRow("", self.pid_hint)
        mf.addRow("Nombre", self.name)
        mb = QHBoxLayout(); mb.addWidget(self.btn_preview); mb.addWidget(self.btn_exec); mb.addStretch()
        mf.addRow(mb)

        self.banner = QLabel(); self.banner.setWordWrap(True)
        self.banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.out = console()

        left = QVBoxLayout(); left.addWidget(g_ctx); left.addWidget(g_steps); left.addWidget(g_menu); left.addStretch()
        right = QVBoxLayout(); right.addWidget(self.status); right.addWidget(self.banner)
        right.addWidget(QLabel("Instrucciones, salidas y comprobaciones")); right.addWidget(self.out, 1)
        lay = QHBoxLayout(self); lay.addLayout(left, 2); lay.addLayout(right, 3)

        session.config_changed.connect(self._refresh)
        session.connection_changed.connect(self._refresh)
        self._refresh()

    # -- estado de la interfaz ------------------------------------------------------
    def _on_connection(self, *_args) -> None:
        super()._on_connection()
        if hasattr(self, "cycle"):
            self._apply_rules()

    def _apply_rules(self) -> None:
        """Además de la conexión, cada botón respeta el orden de la secuencia."""
        if self._busy or not self.session.connected:
            return
        c = self.cycle
        self.btn_evidence.setEnabled(c.can_save_correction() and not c.done["evidencia"])
        self.btn_restore.setEnabled(c.can_restore())
        self.btn_restore.setToolTip("" if c.can_restore() else "Primero guarda la evidencia de corrección.")
        opt = self.option.currentData()
        allowed = opt != 5 or c.can_restore()
        self.btn_exec.setEnabled(allowed and self._previewed == self._current())
        self.btn_exec.setToolTip("" if self._previewed == self._current() else
                                 "Pulsa 'Ver instrucción' para mostrarla antes de ejecutarla.")

    def _refresh(self, *_args) -> None:
        s, l = self.session.config.student, self.session.config.lab
        host = self.session.remote.computer_name or self.session.config.connection.host_name
        self.context.setText(
            f"Operador: {s.full_name or '—'} ({s.student_id or '—'}) · Sesión: {self.session.session_id}<br>"
            f"Equipo: {host} ({self.session.config.connection.address or '—'}) · Rango autorizado: "
            f"{l.tcp_range_start}–{l.tcp_range_end}<br>Puerto de práctica: <b>{l.practice_port or '(sin definir)'}</b>"
            f" · Servicio autorizado: <b>{l.practice_service or '(sin definir)'}</b>")
        for k, label in port_lab.STEPS:
            done = self.cycle.done[k]
            self.step_labels[k].setText(f"{'✔' if done else '–'}  {label}")
            self.step_labels[k].setStyleSheet(f"color: {PALETTE['ok'] if done else PALETTE['muted']};")
        if self.cycle.ready:
            self.banner.setText("✔ LABORATORIO LISTO para el siguiente uso")
            self.banner.setStyleSheet(f"background: {PALETTE['ok']}; color: white; font-weight: 600; "
                                      "padding: 10px; border-radius: 6px;")
        else:
            self.banner.setText("Laboratorio no listo · pendiente: " + "; ".join(self.cycle.pending()))
            self.banner.setStyleSheet(f"color: {PALETTE['warn']}; border: 1px solid {PALETTE['warn']}; "
                                      "padding: 8px; border-radius: 6px;")
        self._on_connection()

    def _current(self) -> tuple:
        return (self.option.currentData(), self.pid.value() or None, self.name.text().strip() or None,
                self.session.config.lab.practice_port, self.session.config.lab.practice_service)

    def _invalidate_preview(self, *_args) -> None:
        self._previewed = None
        self._on_connection()

    def _write(self, text: str) -> None:
        self.out.appendPlainText(text.rstrip("\n") + "\n")

    # -- acciones -----------------------------------------------------------------
    def _preview(self) -> None:
        opt, pid, name, *_ = self._current()
        try:
            body = port_lab.build_template(opt, self.session, pid, name)
        except ValueError as e:
            self._previewed = None
            self._write(f"✖ No se puede preparar la instrucción {opt}: {e}")
            self._on_connection()
            return
        self._previewed = self._current()
        extra = ("\n(después se comprobarán servicio activo, puerto accesible y SSH, y se guardará la evidencia)"
                 if opt == 5 else "")
        if opt == 4 and self.detected_pid and pid != self.detected_pid:
            extra += (f"\n⚠ El PID {pid} no coincide con el último PID detectado en el puerto de práctica "
                      f"({self.detected_pid}). Pulsa «Detectar PID» si el servicio se reinició.")
        self._write(f"> Instrucción {opt} · {port_lab.MENU[opt]} — se ejecutará exactamente:\n{body.strip()}{extra}")
        self._on_connection()

    def _execute(self) -> None:
        opt, pid, name, *_ = self._current()
        if self._previewed != self._current():
            return
        if opt == 4 and not dialogs.confirm(
                self, "Confirmar", f"¿Terminar el proceso con PID {pid} en BOSGAME?",
                "Solo se ejecutará si el PID es el del puerto o servicio de práctica.",
                accept="Terminar proceso", reject="Cancelar", danger=True):
            return
        self._previewed = None
        if opt == 5:
            self._restore()
            return
        self._run(port_lab.run_option, opt, pid, name, track=True, busy=f"Ejecutando instrucción {opt}…")

    def _explore(self) -> None:
        self._run(network.scan_ports, track=True, busy="Examinando el rango autorizado…")

    def _restore(self) -> None:
        if not self.cycle.can_restore():
            dialogs.info(self, "Restaurar", "Guarda primero la evidencia de corrección.")
            return
        self._run(port_lab.restore_step, self.cycle, busy="Restaurando y comprobando…")

    def _reset(self) -> None:
        if dialogs.confirm(self, "Nuevo ciclo", "¿Empezar un ciclo nuevo?",
                           "El progreso actual se descarta (el historial y las evidencias ya guardadas se conservan).",
                           accept="Nuevo ciclo", reject="Cancelar"):
            self.cycle.reset()
            self.out.clear()
            self._refresh()

    def _run(self, fn, *args, track: bool = False, busy: str = "Ejecutando…") -> None:
        """track=True: la operación devuelta se añade al ciclo (las funciones *_step ya lo hacen)."""
        self.launch(fn, *args, on_done=lambda r: self._done(r, track), busy_text=busy, always=True)

    def _detect_pid(self, ops: list[OpResult]) -> None:
        port = self.session.config.lab.practice_port
        for op in ops:
            pid = port_lab.detect_practice_pid(op, port)
            if pid:
                self.detected_pid = pid
                if self.pid.value() != pid:
                    self.pid.setValue(pid)
                self.pid_hint.setText(f"PID detectado en el puerto {port}: {pid} (escrito en el campo PID).")
                return
            if op.executed and not op.error and (op.params.get("opcion") == 1 or op.action == 12):
                self.detected_pid = None
                self.pid_hint.setText(f"Ningún proceso escucha ahora en el puerto {port}.")

    def _done(self, result, track: bool) -> None:
        ops = result if isinstance(result, list) else [result]
        self._detect_pid(ops)
        for op in ops:
            if track:
                self.cycle.add(op)
            self._write(self._format(op))
            if op.params.get("opcion") is None and "verificar cierre" in op.action_name and op.data \
                    and op.data.get("reaparece"):
                self.status.set_status("advertencia", op.message)
        self._refresh()

    @staticmethod
    def _format(op: OpResult) -> str:
        if op.params.get("opcion") == 1 and isinstance(op.data, list) and not op.error:
            rows = [f"    {r['puerto']:>6}  PID {r['pid']:>6}  {str(r['proceso'] or '?'):<24} {r['direccion']}"
                    + ("  ← práctica" if r["practica"] else "  (rango)" if r["en_rango"] else "")
                    for r in op.data if r["en_rango"] or r["practica"]]
            head = port_lab.describe(OpResult(op.action, op.action_name, command=op.command, message=op.message,
                                              executed=op.executed, verified=op.verified, op_id=op.op_id,
                                              started_at=op.started_at))
            return head + f"Salida (filtrada al rango; {len(op.data)} sockets en total):\n" + (
                "\n".join(rows) or "    (ninguno en el rango)")
        if op.action == 12 and isinstance(op.data, dict):
            rows = [f"    {p['port']:>6}  {p['state']:<14} {p['ms']:>7} ms  PID {p['pid'] or '-'} {p['proceso'] or ''}"
                    for p in op.data["puertos"]]
            return (f"[{op.started_at:%H:%M:%S}] Acción 12 · {op.action_name} → {op.status.upper()}\n"
                    f"Instrucción:\n    " + op.command.replace("\n", "\n    ") + "\nSalida:\n" + "\n".join(rows)
                    + f"\nResultado: {op.message}\n")
        if op.data and "comprobaciones" in (op.data if isinstance(op.data, dict) else {}):
            checks = "\n".join(port_lab.Check(**c).line() for c in op.data["comprobaciones"])
            return (f"[{op.started_at:%H:%M:%S}] {op.action_name} → {op.status.upper()}\n"
                    f"Instrucción:\n    " + op.command.replace("\n", "\n    ")
                    + f"\nComprobaciones:\n{checks}\nResultado: {op.message}\n"
                    + (f"Error: {op.error}\n" if op.error else ""))
        return port_lab.describe(op)


class NetworkPage(QWidget):
    def __init__(self, session: Session):
        super().__init__()
        tabs = QTabWidget()
        tabs.addTab(fluent.scrolled(NetworkTab(session)), "Red")
        tabs.addTab(fluent.scrolled(ConnectivityTab(session)), "Conectividad")
        tabs.addTab(fluent.scrolled(PortsTab(session)), "Puertos TCP")
        tabs.addTab(fluent.scrolled(ServicesTab(session)), "Servicios")
        # La acción 15 (diagnóstico y cierre del puerto por PID) se eliminó del semestral: la pestaña ya no se
        # muestra; PortLabTab y ops/port_lab.py se conservan por si se reactiva.
        QVBoxLayout(self).addWidget(tabs)

