"""Ventana principal: cabecera de contexto, navegación lateral y secciones."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QProgressBar, QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app import APP_NAME, APP_VERSION
from app.session import Session
from core.result import OpResult
from core.units import gib, pct
from ops import monitor
from ui.about_page import AboutPage
from ui.autosync import AutoSync
from ui.connection_page import ConnectionPage
from ui.files_page import FilesPage
from ui.history_page import HistoryPage
from ui.monitor_page import MonitorPage
from ui.network_page import NetworkPage
from ui.widgets import hms
from ui.theme import PALETTE, THEMES, StatusBadge, apply_theme
from ui.workers import busy, run_async

RESOURCES = Path(__file__).resolve().parent.parent / "resources"


def app_icon() -> QIcon:
    return QIcon(str(RESOURCES / "icon.svg"))


class Header(QWidget):
    """Muestra estudiante, equipo, IP y conexión antes de cualquier operación."""

    def __init__(self, session: Session):
        super().__init__()
        self.setObjectName("header")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.session = session
        self.title = QLabel(); self.title.setObjectName("title")
        self.ctx = QLabel(); self.ctx.setObjectName("muted")
        self.ctx.setWordWrap(True)
        self.ctx.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.badge = StatusBadge()
        self.badge.setMaximumWidth(340)
        self.sync = QLabel(); self.sync.setObjectName("muted")
        self.theme = QComboBox()
        for key, label in THEMES.items():
            self.theme.addItem(f"Tema: {label}", key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(session.config.ui.theme)))
        self.theme.setToolTip("Apariencia de CoreSync. Algunos colores ya mostrados se actualizan al refrescar "
                              "cada sección. El informe HTML siempre es claro.")
        self.theme.currentIndexChanged.connect(self._theme_changed)
        left = QVBoxLayout(); left.addWidget(self.title); left.addWidget(self.ctx)
        self.badge.setMinimumWidth(240)  # su política es Ignored (no estira la ventana): necesita un mínimo
        self.badge.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top_right = QHBoxLayout(); top_right.addWidget(self.badge, 1); top_right.addWidget(self.theme)
        right = QVBoxLayout(); right.addLayout(top_right)
        right.addWidget(self.sync, 0, Qt.AlignmentFlag.AlignRight)
        lay = QHBoxLayout(self); lay.setContentsMargins(18, 10, 18, 10)
        lay.addLayout(left, 1); lay.addLayout(right)
        session.connection_changed.connect(self.refresh)
        session.config_changed.connect(self.refresh)
        self.refresh()

    def set_title(self, text: str) -> None:
        self.title.setText(text)

    def _theme_changed(self, _i: int) -> None:
        mode = self.theme.currentData()
        self.session.config.ui.theme = mode
        try:
            self.session.config.save()
        except OSError:
            pass
        apply_theme(QApplication.instance(), mode)
        self.refresh()
        self.session.config_changed.emit()  # las secciones vuelven a pintar sus estados con la paleta nueva

    def set_sync(self, pending: int, error: str) -> None:
        if pending == 0:
            self.sync.setText("Historial en BOSGAME: al día")
            self.sync.setStyleSheet(f"color: {PALETTE['ok']};")
        else:
            self.sync.setText(f"Historial: {pending} operación(es) pendientes de subir")
            self.sync.setStyleSheet(f"color: {PALETTE['warn']};")
        self.sync.setToolTip(("Último intento: " + error) if error else
                             "Tras cada operación se sube lo pendiente a actividad.csv de BOSGAME, sin duplicar.")

    def refresh(self, *_args) -> None:
        s, c = self.session.config.student, self.session.config.connection
        student = f"{s.full_name} ({s.student_id})" if s.complete else "Estudiante sin registrar"
        host = self.session.remote.computer_name or c.host_name or "—"
        self.ctx.setText(f"{student}   ·   Equipo: {host}   ·   IP: {c.address or '—'}:{c.port}   ·   Sesión: {self.session.session_id}")
        if self.session.connected:
            self.badge.set_status("conectado", f"Conectado como {self.session.remote.user}")
        else:
            self.badge.set_status("desconectado", "Desconectado")


class BusyBar(QWidget):
    """Barra indeterminada bajo la cabecera: visible mientras haya consultas u operaciones en curso."""

    def __init__(self):
        super().__init__()
        self.label = QLabel(); self.label.setObjectName("muted")
        self.bar = QProgressBar(); self.bar.setObjectName("busy"); self.bar.setRange(0, 0); self.bar.setTextVisible(False)
        lay = QHBoxLayout(self); lay.setContentsMargins(18, 4, 18, 4); lay.setSpacing(12)
        lay.addWidget(self.label); lay.addWidget(self.bar, 1)
        self.label.setMinimumWidth(0)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.timer = QTimer(self); self.timer.setInterval(500); self.timer.timeout.connect(self.refresh)
        busy.changed.connect(self.refresh)
        self.setVisible(False)

    def refresh(self) -> None:
        cur = busy.current()
        if cur is None:
            self.timer.stop()
            self.setVisible(False)
            return
        label, secs = cur
        extra = f" (+{busy.count - 1} más)" if busy.count > 1 else ""
        self.label.setText(f"{label}{extra} · {secs:.0f} s")
        if not self.timer.isActive():
            self.timer.start()
        self.setVisible(True)


class ConnectionBanner(QWidget):
    """Aviso persistente cuando la sesión con BOSGAME se cae."""

    def __init__(self, session: Session, on_reconnect):
        super().__init__()
        self.setObjectName("banner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.msg = QLabel("Se perdió la sesión con BOSGAME. Las operaciones remotas no están disponibles.")
        self.msg.setWordWrap(True)
        self.msg.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        btn = QPushButton("Reconectar"); btn.clicked.connect(on_reconnect)
        close = QPushButton("Descartar"); close.setProperty("flat", True); close.clicked.connect(lambda: self.setVisible(False))
        lay = QHBoxLayout(self); lay.setContentsMargins(18, 8, 18, 8)
        lay.addWidget(self.msg, 1); lay.addWidget(btn); lay.addWidget(close)
        session.connection_lost.connect(lambda: self.setVisible(True))
        session.connection_changed.connect(lambda ok: self.setVisible(False) if ok else None)
        self.setVisible(False)


class Sparkline(QWidget):
    """Tendencia de la CPU (0-100 %) de las últimas lecturas del panel en vivo."""

    def __init__(self, size: int = 20):
        super().__init__()
        self.size = size
        self.values: list[float] = []
        self.setMinimumHeight(46)
        self.setToolTip("Tendencia de la CPU de BOSGAME (últimas lecturas del panel en vivo)")

    def add(self, v: float) -> None:
        self.values = (self.values + [max(0.0, min(100.0, v))])[-self.size:]
        self.update()

    def clear(self) -> None:
        self.values = []
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(PALETTE["border"]), 1))
        p.drawRect(0, 0, w - 1, h - 1)
        if len(self.values) < 2:
            p.setPen(QColor(PALETTE["muted"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Esperando lecturas…")
            return
        step = (w - 8) / (self.size - 1)
        x0 = w - 4 - step * (len(self.values) - 1)
        pts = QPolygonF([QPointF(x0 + i * step, h - 4 - (h - 8) * v / 100) for i, v in enumerate(self.values)])
        p.setPen(QPen(QColor(PALETTE["teal"]), 2))
        p.drawPolyline(pts)
        p.setPen(QColor(PALETTE["muted"]))
        p.drawText(6, 14, f"{self.values[-1]:.0f} %")


class DashboardPage(QWidget):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.g = QGroupBox("BOSGAME")
        f = QFormLayout(self.g)
        self.l_host, self.l_ip, self.l_user, self.l_os, self.l_ps = (QLabel("—") for _ in range(5))
        self.badge = StatusBadge()
        f.addRow("Estado", self.badge)
        f.addRow("Equipo", self.l_host)
        f.addRow("Dirección", self.l_ip)
        f.addRow("Usuario remoto", self.l_user)
        f.addRow("Sistema", self.l_os)
        f.addRow("PowerShell", self.l_ps)
        self.recent = QTableWidget(0, 4)
        self.recent.setHorizontalHeaderLabels(["Hora", "Acción", "Resultado", "Detalle"])
        self.recent.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.recent.verticalHeader().setVisible(False)
        self.recent.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        g2 = QGroupBox("Operaciones de esta sesión")
        QVBoxLayout(g2).addWidget(self.recent)

        # Resumen de recursos (acciones 6, 7 y 8; cada consulta queda registrada)
        self.g_res = QGroupBox("Resumen de recursos")
        rf = QFormLayout(self.g_res); rf.setVerticalSpacing(10)
        self.cpu_bar, self.ram_bar, self.disk_bar = (self._bar() for _ in range(3))
        self.res_when = QLabel("Sin datos. Pulsa 'Actualizar resumen'."); self.res_when.setObjectName("muted")
        self.res_status = StatusBadge()
        self.btn_res = QPushButton("Actualizar resumen"); self.btn_res.clicked.connect(self.refresh_resources)
        rf.addRow("CPU", self.cpu_bar); rf.addRow("RAM", self.ram_bar); rf.addRow("Disco del sistema", self.disk_bar)
        self.spark = Sparkline()
        rf.addRow("Tendencia CPU", self.spark)
        rf.addRow(self.res_when)
        row = QHBoxLayout(); row.addWidget(self.btn_res); row.addWidget(self.res_status, 1); rf.addRow(row)
        # Panel en vivo: lecturas silenciosas (no se registran); «Actualizar resumen» sí registra 6, 7 y 8.
        ui = session.config.ui
        self.live = QCheckBox("Actualizar automáticamente cada"); self.live.setChecked(ui.auto_refresh)
        self.live_s = QSpinBox(); self.live_s.setRange(5, 300); self.live_s.setSuffix(" s"); self.live_s.setValue(ui.auto_refresh_s)
        self.live.setToolTip("Lecturas en vivo de CPU, RAM y disco. No se registran en el historial: "
                             "para dejar constancia usa «Actualizar resumen».")
        live_row = QHBoxLayout(); live_row.addWidget(self.live); live_row.addWidget(self.live_s); live_row.addStretch()
        rf.addRow(live_row)
        self.live.toggled.connect(self._live_changed)
        self.live_s.valueChanged.connect(self._live_changed)
        self._sampling = False
        self.live_timer = QTimer(self); self.live_timer.timeout.connect(self._tick)

        top = QHBoxLayout(); top.addWidget(self.g, 1); top.addWidget(self.g_res, 1)
        lay = QVBoxLayout(self); lay.addLayout(top); lay.addWidget(g2, 1)
        session.connection_changed.connect(self.refresh)
        session.connection_changed.connect(lambda up: self._live_changed())
        session.operation_recorded.connect(self.add_op)
        self.refresh()
        self._live_changed()

    # -- panel en vivo -----------------------------------------------------------
    def _live_changed(self, *_args) -> None:
        ui = self.session.config.ui
        if (ui.auto_refresh, ui.auto_refresh_s) != (self.live.isChecked(), self.live_s.value()):
            ui.auto_refresh, ui.auto_refresh_s = self.live.isChecked(), self.live_s.value()
            try:
                self.session.config.save()
            except OSError:
                pass
        self.live_s.setEnabled(self.live.isChecked())
        if self.live.isChecked() and self.session.connected:
            self.live_timer.start(self.live_s.value() * 1000)
            if self.isVisible():
                self._tick()
        else:
            self.live_timer.stop()
            if not self.session.connected:
                self.spark.clear()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.live_timer.isActive():
            self._tick()

    def _tick(self) -> None:
        # Solo con la página a la vista, con sesión y sin otra lectura en curso (no satura BOSGAME).
        if self._sampling or not self.isVisible() or not self.session.connected:
            return
        self._sampling = True
        run_async(monitor.live_sample, self.session, on_done=self._show_live, on_fail=self._live_fail, track=False)

    def _live_fail(self, _e: Exception) -> None:
        self._sampling = False

    def _show_live(self, op: OpResult) -> None:
        self._sampling = False
        if op.error or not isinstance(op.data, dict):
            self.res_when.setText(f"Panel en vivo: sin lectura ({op.error or 'sin datos'}).")
            return
        d = op.data
        cpu = d.get("cpu")
        if cpu is not None:
            self._set(self.cpu_bar, cpu, f"{cpu} %")
            self.spark.add(float(cpu))
        total, free = d.get("ram_total") or 0, d.get("ram_libre") or 0
        if total:
            p = pct(total - free, total)
            self._set(self.ram_bar, p, f"{p} % · {gib(total - free)} de {gib(total)}")
        if d.get("disco_total"):
            used = d["disco_total"] - (d.get("disco_libre") or 0)
            p = pct(used, d["disco_total"])
            self._set(self.disk_bar, p, f"{d['disco']} {p} % · libre {gib(d.get('disco_libre'))}")
        self.res_when.setText(f"En vivo · última lectura en BOSGAME a las {hms(d.get('instante'))} "
                              f"(cada {self.live_s.value()} s, no se registra). Detalle en Monitoreo.")

    def refresh(self, *_args) -> None:
        r, c = self.session.remote, self.session.config.connection
        if self.session.connected:
            self.badge.set_status("conectado", "Conectado")
        else:
            self.badge.set_status("desconectado", "Desconectado")
        self.l_host.setText(r.computer_name or f"{c.host_name} (esperado)")
        self.l_ip.setText(f"{c.address or '—'}:{c.port}")
        self.l_user.setText(f"{r.user} ({'administrador' if r.is_admin else 'estándar'})" if r.user else "—")
        self.l_os.setText(r.os_caption or "—")
        self.l_ps.setText(r.ps_version or "—")
        self.btn_res.setEnabled(self.session.connected)
        self.btn_res.setToolTip("" if self.session.connected else "Requiere conexión activa con BOSGAME.")

    @staticmethod
    def _bar() -> QProgressBar:
        b = QProgressBar(); b.setRange(0, 1000); b.setValue(0); b.setFormat("—")
        return b

    @staticmethod
    def _set(bar: QProgressBar, p: float | None, text: str) -> None:
        bar.setValue(int((p or 0) * 10)); bar.setFormat(text)

    def refresh_resources(self) -> None:
        self.btn_res.setEnabled(False)
        self.res_status.set_status("conectando", "Consultando BOSGAME…")
        run_async(monitor.resource_summary, self.session, on_done=self._show_resources, on_fail=self._res_fail)

    def _res_fail(self, e: Exception) -> None:
        self.refresh()
        self.res_status.set_status("error", f"Error: {e}")

    def _show_resources(self, ops: list) -> None:
        self.refresh()
        cpu, ram, disk = ops
        errors = [o.error for o in ops if o.error]
        if not cpu.error:
            v = cpu.data.get("porcentaje")
            self._set(self.cpu_bar, v, f"{v} %" if v is not None else "No disponible")
        if not ram.error:
            d = ram.data; p = pct(d["usada"], d["total"])
            self._set(self.ram_bar, p, f"{p} % · {gib(d['usada'])} de {gib(d['total'])}")
        if not disk.error and disk.data:
            sysdrv = next((d for d in disk.data if d.get("unidad", "").upper() == "C:"), disk.data[0])
            p = pct(sysdrv.get("usado"), sysdrv.get("total"))
            self._set(self.disk_bar, p, f"{sysdrv['unidad']} {p} % · libre {gib(sysdrv.get('libre'))}")
        when = hms(cpu.data.get("fin")) if not cpu.error else "?"
        self.res_when.setText(f"Medido en BOSGAME a las {when}. Detalle en la sección Monitoreo.")
        if errors:
            self.res_status.set_status("error", "; ".join(errors))
        else:
            self.res_status.set_status("verificado", "Actualizado")

    def add_op(self, op: OpResult) -> None:
        self.recent.insertRow(0)
        for col, val in enumerate([f"{op.started_at:%H:%M:%S}", f"{op.action} · {op.action_name}",
                                   op.status, op.error or op.message]):
            self.recent.setItem(0, col, QTableWidgetItem(val))
        self.recent.resizeColumnsToContents()


class MainWindow(QMainWindow):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.setWindowTitle(f"{APP_NAME} — administración remota de BOSGAME")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1000, 680)
        self.resize(1180, 780)

        self.header = Header(session)
        self.nav = QListWidget(); self.nav.setObjectName("nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.stack = QStackedWidget()
        self.nav.setIconSize(QSize(20, 20))
        self.connection_page = ConnectionPage(session)
        pages = [
            ("Panel principal", "panel", DashboardPage(session)),
            ("Conexión y estudiante", "conexion", self.connection_page),
            ("Monitoreo", "monitoreo", MonitorPage(session)),
            ("Red y servicios", "red", NetworkPage(session)),
            ("Archivos y mantenimiento", "archivos", FilesPage(session)),
            ("Historial e informes", "historial", HistoryPage(session)),
            ("Acerca de", "acerca", AboutPage()),
        ]
        for title, icon, page in pages:
            self.nav.addItem(QListWidgetItem(QIcon(str(RESOURCES / "icons" / f"{icon}.svg")), title))
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self._go)

        content = QWidget(); content.setObjectName("content")
        cl = QVBoxLayout(content); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(0)
        cl.addWidget(self.header)
        self.banner = ConnectionBanner(session, self._reconnect)
        self.busybar = BusyBar()
        cl.addWidget(self.banner)
        cl.addWidget(self.busybar)
        inner = QWidget(); il = QVBoxLayout(inner); il.setContentsMargins(16, 12, 16, 16); il.addWidget(self.stack)
        cl.addWidget(inner, 1)

        # Marca en la parte superior de la navegación
        side = QWidget(); side.setObjectName("side"); side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(230)
        brand_icon = QLabel(); brand_icon.setPixmap(app_icon().pixmap(QSize(34, 34)))
        brand = QLabel(f"{APP_NAME}<br><span style='font-size:8pt; color:#94A3B8; font-weight:400'>v{APP_VERSION}</span>")
        brand.setObjectName("brand")
        top = QHBoxLayout(); top.setContentsMargins(16, 16, 12, 10); top.addWidget(brand_icon); top.addWidget(brand, 1)
        sl = QVBoxLayout(side); sl.setContentsMargins(0, 0, 0, 0); sl.setSpacing(0)
        sl.addLayout(top); sl.addWidget(self.nav, 1)

        central = QWidget()
        h = QHBoxLayout(central); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        h.addWidget(side); h.addWidget(content, 1)
        self.setCentralWidget(central)
        # Sin conexión configurada, se abre directamente en Conexión.
        self.nav.setCurrentRow(0 if session.config.connection.address else 1)
        session.start_watchdog()
        self.autosync = AutoSync(session)
        self.autosync.state_changed.connect(self.header.set_sync)
        self.header.set_sync(self.autosync.pending(), "")

    def _reconnect(self) -> None:
        self.nav.setCurrentRow(1)
        self.connection_page.reconnect()

    def _go(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self.header.set_title(self.nav.item(row).text())

    def closeEvent(self, event) -> None:
        # Cerrar la sesión remota libera transporte y canales SFTP.
        self.session.backend.close()
        super().closeEvent(event)
