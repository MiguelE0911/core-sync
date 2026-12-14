"""Ventana principal Fluent: navegación lateral, cabecera de contexto, panel tipo dashboard y avisos.

Solo presentación: la sesión, las operaciones y la reconexión siguen en app/ y ops/ sin cambios.
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
    QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from app import APP_NAME, APP_VERSION
from app.session import Session
from core.result import OpResult
from core.units import gib, pct
from ops import monitor
from ui import fluent, toast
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


def set_dark_title_bar(widget: QWidget, dark: bool) -> None:
    """Barra de título oscura en Windows 10/11 (DWMWA_USE_IMMERSIVE_DARK_MODE = 20). Sin efecto si falla."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        value = ctypes.c_int(1 if dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:  # noqa: BLE001
        pass


# -- cabecera ----------------------------------------------------------------------------------
class Header(QWidget):
    """Título de la sección, chips de contexto (operador, equipo, IP, sesión), conexión e historial."""

    def __init__(self, session: Session):
        super().__init__()
        self.setObjectName("header")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.session = session
        self.title = QLabel(); self.title.setObjectName("title")
        self.ctx = QLabel(); self.ctx.setObjectName("caption")
        self.ctx.setWordWrap(True)
        self.ctx.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.badge = StatusBadge()
        self.badge.setMinimumWidth(300)
        self.badge.setMaximumWidth(420)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sync = fluent.Chip("Historial", "neutral")
        left = QVBoxLayout(); left.setSpacing(2); left.addWidget(self.title); left.addWidget(self.ctx)
        right = QVBoxLayout(); right.setSpacing(6)
        right.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.sync, 0, Qt.AlignmentFlag.AlignRight)
        lay = QHBoxLayout(self); lay.setContentsMargins(28, 18, 24, 8)
        lay.addLayout(left, 1); lay.addLayout(right)
        session.connection_changed.connect(self.refresh)
        session.config_changed.connect(self.refresh)
        self.refresh()

    def set_title(self, text: str) -> None:
        self.title.setText(text)

    def set_sync(self, pending: int, error: str) -> None:
        if pending == 0:
            self.sync.set("✔  Historial en BOSGAME al día", "ok")
        else:
            self.sync.set(f"↑  {pending} operación(es) por subir al historial", "warn")
        self.sync.setToolTip(("Último intento: " + error) if error else
                             "Tras cada operación se sube lo pendiente a actividad.csv de BOSGAME, sin duplicar.")

    def refresh(self, *_args) -> None:
        s, c = self.session.config.student, self.session.config.connection
        student = f"{s.full_name} ({s.student_id})" if s.complete else "Operador sin registrar"
        host = self.session.remote.computer_name or c.host_name or "—"
        self.ctx.setText(f"{student}   ·   {host}   ·   {c.address or 'sin IP'}:{c.port}   ·   "
                         f"Sesión {self.session.session_id}")
        if self.session.connected:
            self.badge.set_status("conectado", f"Conectado como {self.session.remote.user}")
        else:
            self.badge.set_status("desconectado", "Desconectado")


class BusyBar(QWidget):
    """Barra indeterminada fina bajo la cabecera: visible mientras haya consultas u operaciones en curso."""

    def __init__(self):
        super().__init__()
        self.label = QLabel(); self.label.setObjectName("caption")
        self.bar = QProgressBar(); self.bar.setObjectName("busy"); self.bar.setRange(0, 0); self.bar.setTextVisible(False)
        lay = QHBoxLayout(self); lay.setContentsMargins(28, 0, 24, 4); lay.setSpacing(12)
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
    """InfoBar persistente cuando la sesión con BOSGAME se cae."""

    def __init__(self, session: Session, on_reconnect):
        super().__init__()
        self.setObjectName("banner")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ic = QLabel(); ic.setPixmap(fluent.glyph_pixmap("warning", PALETTE["warn"], 18))
        self.msg = QLabel("Se perdió la sesión con BOSGAME. Las operaciones remotas no están disponibles.")
        self.msg.setWordWrap(True)
        self.msg.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        btn = fluent.button("Reconectar", "refresh", "accent"); btn.clicked.connect(lambda: on_reconnect())
        close = fluent.button("Descartar", None, "subtle"); close.clicked.connect(lambda: self.setVisible(False))
        lay = QHBoxLayout(self); lay.setContentsMargins(14, 8, 10, 8); lay.setSpacing(12)
        lay.addWidget(ic); lay.addWidget(self.msg, 1); lay.addWidget(btn); lay.addWidget(close)
        session.connection_lost.connect(lambda: self.setVisible(True))
        session.connection_changed.connect(lambda ok: self.setVisible(False) if ok else None)
        self.setVisible(False)


class Sparkline(QWidget):
    """Tendencia de la CPU (0-100 %) de las últimas lecturas del panel en vivo."""

    def __init__(self, size: int = 20):
        super().__init__()
        self.size = size
        self.values: list[float] = []
        self.setMinimumHeight(40)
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
        if len(self.values) < 2:
            p.setPen(QColor(PALETTE["text_3"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Tendencia: esperando lecturas en vivo…")
            return
        step = (w - 8) / (self.size - 1)
        x0 = w - 4 - step * (len(self.values) - 1)
        pts = QPolygonF([QPointF(x0 + i * step, h - 4 - (h - 8) * v / 100) for i, v in enumerate(self.values)])
        p.setPen(QPen(QColor(PALETTE["accent"]), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPolyline(pts)


# -- panel principal -------------------------------------------------------------------------------
class Kpi(fluent.Card):
    """Tarjeta de métrica: medidor circular + valor principal + detalle."""

    def __init__(self, title: str, icon_name: str):
        super().__init__(title, None, icon_name, shadow=True)
        self.gauge = fluent.RingGauge(104, 9)
        self.main = fluent.label("—", "subtitle")
        self.detail = fluent.label("Sin datos", "caption", wrap=True)
        row = QHBoxLayout(); row.setSpacing(16)
        row.addWidget(self.gauge)
        col = QVBoxLayout(); col.addStretch(); col.addWidget(self.main); col.addWidget(self.detail); col.addStretch()
        row.addLayout(col, 1)
        self.add(row)

    def set(self, value: float | None, main: str, detail: str) -> None:
        self.gauge.set_value(value)
        self.main.setText(main)
        self.detail.setText(detail)


class DashboardPage(QWidget):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.on_connect = None    # los enlaza MainWindow con ConnectionPage (misma lógica de conexión)
        self.on_test = None
        self.on_navigate = None

        # -- tarjeta protagonista de conexión --
        self.hero = fluent.Card(shadow=True)
        hero = QHBoxLayout(); hero.setSpacing(18)
        self.hero_icon = QLabel(); self.hero_icon.setFixedSize(56, 56)
        self.hero_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col = QVBoxLayout(); col.setSpacing(4)
        top = QHBoxLayout(); top.setSpacing(10)
        self.l_host = fluent.label("BOSGAME", "metric")
        self.badge = StatusBadge(); self.badge.setMaximumWidth(260); self.badge.setMinimumWidth(130)
        top.addWidget(self.l_host); top.addWidget(self.badge); top.addStretch()
        col.addLayout(top)
        self.l_ip, self.l_user, self.l_os, self.l_ps = (fluent.label("—", "muted") for _ in range(4))
        facts = QGridLayout(); facts.setHorizontalSpacing(22); facts.setVerticalSpacing(2)
        for i, (name, w) in enumerate((("Dirección", self.l_ip), ("Usuario remoto", self.l_user),
                                       ("Sistema", self.l_os), ("PowerShell", self.l_ps))):
            facts.addWidget(fluent.label(name, "caption"), 0, i); facts.addWidget(w, 1, i)
        facts.setColumnStretch(4, 1)
        col.addLayout(facts)
        self.btn_connect = fluent.button("Conectar", "connect", "accent")
        self.btn_test = fluent.button("Probar conexión", "test")
        self.btn_connect.clicked.connect(lambda: self.on_connect and self.on_connect())
        self.btn_test.clicked.connect(lambda: self.on_test and self.on_test())
        self.btn_shift = fluent.button("Cerrar turno", "lock", "subtle")
        self.btn_shift.setToolTip("Servicio autorizado en Running, puerto accesible, historial e informe guardados "
                                  "y conexiones cerradas.")
        self.btn_shift.clicked.connect(lambda: self.on_shift and self.on_shift())
        self.on_shift = None
        btns = QVBoxLayout(); btns.addStretch(); btns.addWidget(self.btn_connect); btns.addWidget(self.btn_test)
        btns.addWidget(self.btn_shift); btns.addStretch()
        hero.addWidget(self.hero_icon); hero.addLayout(col, 1); hero.addLayout(btns)
        self.hero.add(hero)

        # -- recursos (acciones 6, 7 y 8 al pulsar «Actualizar resumen»; en vivo, lecturas silenciosas) --
        self.k_cpu, self.k_ram, self.k_disk = Kpi("Procesador", "cpu"), Kpi("Memoria RAM", "memory"), \
            Kpi("Disco del sistema", "disk")
        self.spark = Sparkline()
        self.k_cpu.add(self.spark)
        self.res_when = fluent.label("Sin datos. Conecta y pulsa «Actualizar resumen».", "caption", wrap=True)
        self.res_status = StatusBadge(); self.res_status.setMaximumWidth(320)
        self.btn_res = fluent.button("Actualizar resumen", "refresh")
        self.btn_res.setToolTip("Mide CPU, RAM y disco y lo registra en el historial (acciones 6, 7 y 8).")
        self.btn_res.clicked.connect(lambda: self.refresh_resources())
        ui = session.config.ui
        self.live = QCheckBox("En vivo cada"); self.live.setChecked(ui.auto_refresh)
        self.live_s = QSpinBox(); self.live_s.setRange(5, 300); self.live_s.setSuffix(" s"); self.live_s.setValue(ui.auto_refresh_s)
        self.live.setToolTip("Lecturas en vivo de CPU, RAM y disco. No se registran en el historial: "
                             "para dejar constancia usa «Actualizar resumen».")
        self.live.toggled.connect(self._live_changed)
        self.live_s.valueChanged.connect(self._live_changed)
        bar = QHBoxLayout(); bar.setSpacing(10)
        bar.addWidget(fluent.label("Recursos de BOSGAME", "subtitle")); bar.addSpacing(8)
        bar.addWidget(self.res_status); bar.addStretch()
        bar.addWidget(self.live); bar.addWidget(self.live_s); bar.addWidget(self.btn_res)
        kpis = QHBoxLayout(); kpis.setSpacing(14)
        for k in (self.k_cpu, self.k_ram, self.k_disk):
            kpis.addWidget(k, 1)
        self._sampling = False
        self.live_timer = QTimer(self); self.live_timer.timeout.connect(self._tick)

        # -- accesos rápidos y actividad --
        quick = fluent.Card("Accesos rápidos")
        grid = QGridLayout(); grid.setSpacing(10)
        for i, (text, sub, ic, target) in enumerate((
                ("Explorar archivos", "Enviar, descargar y copiar", "folder_open", (4, 0)),
                ("Respaldos", "Crear, restaurar y devolver", "package", (4, 1)),
                ("Servicios", "Estado y servicio autorizado", "service", (3, 3)),
                ("Historial e informe", "Sincronizar y generar", "report", (5, None)))):
            c = fluent.Card(text, sub, ic, clickable=True)
            c.clicked.connect(lambda t=target: self.on_navigate and self.on_navigate(*t))
            grid.addWidget(c, i // 2, i % 2)
        quick.add(grid)
        activity = fluent.Card("Actividad de esta sesión", "Las operaciones registradas aparecen aquí al instante.")
        self.feed = fluent.ActivityFeed("Aún no hay operaciones en esta sesión.")
        self.feed.setMinimumHeight(220)
        activity.add(self.feed, 1)
        bottom = QHBoxLayout(); bottom.setSpacing(14)
        bottom.addWidget(quick, 2); bottom.addWidget(activity, 3)

        body = QWidget()
        lay = QVBoxLayout(body); lay.setContentsMargins(4, 4, 4, 8); lay.setSpacing(14)
        lay.addWidget(self.hero); lay.addLayout(bar); lay.addWidget(self.res_when); lay.addLayout(kpis)
        lay.addLayout(bottom, 1)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(body)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(scroll)

        session.connection_changed.connect(self.refresh)
        session.config_changed.connect(self.refresh)
        session.connection_changed.connect(lambda up: self._live_changed())
        session.operation_recorded.connect(self.add_op)
        busy.changed.connect(self._busy_changed)
        fluent.theme_changed.connect(self.refresh)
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
            self.k_cpu.set(cpu, "Uso del procesador", f"Lectura en vivo · {hms(d.get('instante'))}")
            self.spark.add(float(cpu))
        total, free = d.get("ram_total") or 0, d.get("ram_libre") or 0
        if total:
            p = pct(total - free, total)
            self.k_ram.set(p, f"{gib(total - free)} usados", f"de {gib(total)} · libres {gib(free)}")
        if d.get("disco_total"):
            used = d["disco_total"] - (d.get("disco_libre") or 0)
            p = pct(used, d["disco_total"])
            self.k_disk.set(p, f"{gib(d.get('disco_libre'))} libres", f"Unidad {d['disco']} · total {gib(d['disco_total'])}")
        self.res_when.setText(f"En vivo · última lectura en BOSGAME a las {hms(d.get('instante'))} "
                              f"(cada {self.live_s.value()} s, no se registra en el historial).")

    def refresh(self, *_args) -> None:
        r, c = self.session.remote, self.session.config.connection
        connected = self.session.connected
        self.badge.set_status("conectado" if connected else "desconectado", "Conectado" if connected else "Desconectado")
        self.hero_icon.setPixmap(fluent.glyph_pixmap("monitor", PALETTE["accent_text" if connected else "text_3"], 44))
        self.l_host.setText(r.computer_name or c.host_name or "BOSGAME")
        self.l_ip.setText(f"{c.address or '—'}:{c.port}")
        self.l_user.setText(f"{r.user} ({'administrador' if r.is_admin else 'estándar'})" if r.user else "—")
        self.l_os.setText(r.os_caption or "—")
        self.l_ps.setText(r.ps_version or "—")
        self.btn_connect.setText("Desconectar" if connected else "Conectar")
        fluent.style_button(self.btn_connect, "disconnect" if connected else "connect", "subtle" if connected else "accent")
        self.btn_connect.style().unpolish(self.btn_connect); self.btn_connect.style().polish(self.btn_connect)
        self.btn_res.setEnabled(connected)
        self.btn_shift.setEnabled(connected)
        self.btn_res.setToolTip("Mide CPU, RAM y disco y lo registra en el historial (acciones 6, 7 y 8)." if connected
                                else "Requiere conexión activa con BOSGAME.")

    def _busy_changed(self) -> None:
        cur = busy.current()
        connecting = bool(cur and "onect" in cur[0])
        self.btn_connect.setEnabled(not connecting)
        self.btn_test.setEnabled(not connecting)

    def refresh_resources(self) -> None:
        self.btn_res.setEnabled(False)
        self.res_status.set_status("conectando", "Consultando BOSGAME…")
        run_async(monitor.resource_summary, self.session, on_done=self._show_resources, on_fail=self._res_fail,
                  label="Midiendo CPU, RAM y disco…")

    def _res_fail(self, e: Exception) -> None:
        self.refresh()
        self.res_status.set_status("error", f"Error: {e}")

    def _show_resources(self, ops: list) -> None:
        self.refresh()
        cpu, ram, disk = ops
        errors = [o.error for o in ops if o.error]
        if not cpu.error:
            v = cpu.data.get("porcentaje")
            self.k_cpu.set(v, "Uso del procesador" if v is not None else "No disponible",
                           f"Medido a las {hms(cpu.data.get('fin'))} (registrado)")
        if not ram.error:
            d = ram.data; p = pct(d["usada"], d["total"])
            self.k_ram.set(p, f"{gib(d['usada'])} usados", f"de {gib(d['total'])} · libres {gib(d['disponible'])}")
        if not disk.error and disk.data:
            sysdrv = next((d for d in disk.data if d.get("unidad", "").upper() == "C:"), disk.data[0])
            p = pct(sysdrv.get("usado"), sysdrv.get("total"))
            self.k_disk.set(p, f"{gib(sysdrv.get('libre'))} libres",
                            f"Unidad {sysdrv['unidad']} · total {gib(sysdrv.get('total'))}")
        when = hms(cpu.data.get("fin")) if not cpu.error else "?"
        self.res_when.setText(f"Medido y registrado en BOSGAME a las {when}. Detalle en la sección Monitoreo.")
        if errors:
            self.res_status.set_status("error", "; ".join(errors))
        else:
            self.res_status.set_status("verificado", "Registrado en el historial")

    def add_op(self, op: OpResult) -> None:
        self.feed.add_op(op)


# -- navegación ----------------------------------------------------------------------------------
class NavList(QListWidget):
    """NavigationView: elementos con icono Fluent e indicador de acento que se desliza al elemento activo."""

    def __init__(self):
        super().__init__()
        self.setObjectName("nav")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setIconSize(QSize(18, 18))
        self.icons: list[str] = []
        self.indicator = QFrame(self.viewport())
        self.indicator.setFixedSize(3, 16)
        self._paint_indicator()
        self._anim = QPropertyAnimation(self.indicator, b"pos", self)
        self._anim.setDuration(200); self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.currentRowChanged.connect(lambda _r: self._move(fluent.animations_enabled()))
        fluent.theme_changed.connect(self._retheme)

    def add(self, text: str, icon_name: str) -> None:
        self.icons.append(icon_name)
        self.addItem(QListWidgetItem(fluent.icon(icon_name, size=18), text))

    def _paint_indicator(self) -> None:
        self.indicator.setStyleSheet(f"background: {PALETTE['accent']}; border-radius: 1px;")

    def _retheme(self) -> None:
        self._paint_indicator()
        for i, name in enumerate(self.icons):
            self.item(i).setIcon(fluent.icon(name, size=18))

    def _target(self) -> QPoint | None:
        item = self.currentItem()
        if item is None:
            return None
        r: QRect = self.visualItemRect(item)
        return QPoint(r.left() + 7, r.center().y() - 7)

    def _move(self, animate: bool) -> None:
        t = self._target()
        if t is None:
            self.indicator.hide()
            return
        self.indicator.show(); self.indicator.raise_()
        if animate and self.indicator.pos() != QPoint(0, 0):
            self._anim.stop(); self._anim.setStartValue(self.indicator.pos()); self._anim.setEndValue(t); self._anim.start()
        else:
            self.indicator.move(t)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._move(False)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self._move(False))


class MainWindow(QMainWindow):
    def __init__(self, session: Session):
        super().__init__()
        self.session = session
        self.setWindowTitle(f"{APP_NAME} — administración remota de BOSGAME")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1060, 700)
        self.resize(1280, 820)

        self.header = Header(session)
        self.nav = NavList()
        self.stack = QStackedWidget()
        self.connection_page = ConnectionPage(session)
        self.dashboard = DashboardPage(session)
        pages = [
            ("Panel principal", "home", self.dashboard),
            ("Conexión y operador", "connect", self.connection_page),
            ("Monitoreo", "pulse", MonitorPage(session)),
            ("Red y servicios", "network", NetworkPage(session)),
            ("Archivos y mantenimiento", "folder", FilesPage(session)),
            ("Historial e informes", "history", HistoryPage(session)),
            ("Acerca de", "info", AboutPage()),
        ]
        for title, icon_name, page in pages:
            self.nav.add(title, icon_name)
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self._go)
        self.dashboard.on_connect = self.connection_page.on_connect_toggle
        self.dashboard.on_test = self._test_from_dashboard
        self.dashboard.on_navigate = self.navigate
        self.dashboard.on_shift = self.connection_page.open_shift

        content = QWidget(); content.setObjectName("content")
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        cl = QVBoxLayout(content); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(0)
        cl.addWidget(self.header)
        self.banner = ConnectionBanner(session, self._reconnect)
        self.busybar = BusyBar()
        bwrap = QHBoxLayout(); bwrap.setContentsMargins(24, 4, 24, 4); bwrap.addWidget(self.banner)
        cl.addLayout(bwrap)
        cl.addWidget(self.busybar)
        inner = QWidget(); il = QVBoxLayout(inner); il.setContentsMargins(24, 8, 24, 20); il.addWidget(self.stack)
        cl.addWidget(inner, 1)

        # Navegación: marca arriba, secciones y, abajo, la sesión y el tema.
        side = QWidget(); side.setObjectName("side"); side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(248)
        brand_icon = QLabel(); brand_icon.setPixmap(app_icon().pixmap(QSize(30, 30)))
        brand = QLabel(APP_NAME); brand.setObjectName("brand")
        sub = QLabel(f"Administración de BOSGAME · v{APP_VERSION}"); sub.setObjectName("brandSub")
        bcol = QVBoxLayout(); bcol.setSpacing(0); bcol.addWidget(brand); bcol.addWidget(sub)
        top = QHBoxLayout(); top.setContentsMargins(18, 18, 12, 14); top.setSpacing(10)
        top.addWidget(brand_icon); top.addLayout(bcol, 1)
        self.session_dot = QLabel(); self.session_text = QLabel(); self.session_text.setObjectName("caption")
        self.session_text.setWordWrap(True)
        self.theme_btn = QToolButton(); self.theme_btn.setAutoRaise(True)
        self.theme_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.theme_btn.setToolTip("Tema de CoreSync (el informe HTML siempre es claro)")
        menu = QMenu(self.theme_btn); group = QActionGroup(menu)
        self._theme_actions: dict[str, QAction] = {}
        for key, label in THEMES.items():
            a = QAction(label, menu, checkable=True); a.setChecked(session.config.ui.theme == key)
            a.triggered.connect(lambda _c=False, k=key: self.set_theme(k))
            group.addAction(a); menu.addAction(a); self._theme_actions[key] = a
        self.theme_btn.setMenu(menu)
        foot = QHBoxLayout(); foot.setContentsMargins(18, 8, 10, 16); foot.setSpacing(8)
        foot.addWidget(self.session_dot); foot.addWidget(self.session_text, 1); foot.addWidget(self.theme_btn)
        sl = QVBoxLayout(side); sl.setContentsMargins(0, 0, 0, 0); sl.setSpacing(0)
        sl.addLayout(top); sl.addWidget(self.nav, 1); sl.addLayout(foot)

        central = QWidget(); central.setObjectName("root")
        h = QHBoxLayout(central); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        h.addWidget(side); h.addWidget(content, 1)
        self.setCentralWidget(central)
        toast.install(central)

        session.connection_changed.connect(self._session_footer)
        session.config_changed.connect(self._session_footer)
        fluent.theme_changed.connect(self._session_footer)
        self._session_footer()
        # Sin conexión configurada, se abre directamente en Conexión.
        self.nav.setCurrentRow(0 if session.config.connection.address else 1)
        session.start_watchdog()
        self.autosync = AutoSync(session)
        self.autosync.state_changed.connect(self.header.set_sync)
        self.header.set_sync(self.autosync.pending(), "")
        session.connection_changed.connect(self._toast_connection)
        session.connection_lost.connect(lambda: toast.show("error", "Se perdió la sesión con BOSGAME",
                                                           "Pulsa «Reconectar» en el aviso superior."))

    # -- tema --------------------------------------------------------------------------
    def set_theme(self, mode: str) -> None:
        self.session.config.ui.theme = mode
        try:
            self.session.config.save()
        except OSError:
            pass
        name = apply_theme(QApplication.instance(), mode)
        set_dark_title_bar(self, name == "oscuro")
        self.header.refresh()
        self.session.config_changed.emit()  # las secciones vuelven a pintar sus estados con la paleta nueva

    def showEvent(self, e) -> None:
        super().showEvent(e)
        set_dark_title_bar(self, PALETTE.get("theme") == "oscuro")

    def _session_footer(self, *_args) -> None:
        c = self.session.config.connection
        up = self.session.connected
        self.session_dot.setPixmap(fluent.glyph_pixmap("check_circle" if up else "plug",
                                                       PALETTE["ok" if up else "text_3"], 14))
        self.session_text.setText(f"{self.session.remote.computer_name or c.host_name or 'BOSGAME'}\n"
                                  f"{'Conectado' if up else 'Sin conexión'} · {c.address or 'sin IP'}")
        mode = self.session.config.ui.theme
        self.theme_btn.setIcon(fluent.icon({"claro": "sun", "oscuro": "moon"}.get(mode, "color"), size=16))
        for k, a in self._theme_actions.items():
            a.setChecked(k == mode)

    def _toast_connection(self, up: bool) -> None:
        if up:
            r = self.session.remote
            toast.show("ok", f"Conectado a {r.computer_name or 'BOSGAME'}",
                       f"{r.user} · {'administrador' if r.is_admin else 'cuenta estándar'}")

    # -- navegación ----------------------------------------------------------------------
    def navigate(self, row: int, tab: int | None = None) -> None:
        self.nav.setCurrentRow(row)
        if tab is not None:
            tabs = self.stack.widget(row).findChild(QTabWidget)
            if tabs is not None:
                tabs.setCurrentIndex(tab)

    def _test_from_dashboard(self) -> None:
        self.nav.setCurrentRow(1)
        self.connection_page.on_test()

    def _reconnect(self) -> None:
        self.nav.setCurrentRow(1)
        self.connection_page.reconnect()

    def _go(self, row: int) -> None:
        self.stack.setCurrentIndex(row)
        self.header.set_title(self.nav.item(row).text())
        page = self.stack.currentWidget()
        if fluent.animations_enabled() and page is not None:
            eff = QGraphicsOpacityEffect(page); page.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", page)
            anim.setDuration(160); anim.setStartValue(0.0); anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda p=page: p.setGraphicsEffect(None))  # sin efecto residual
            anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def closeEvent(self, event) -> None:
        # Cerrar la sesión remota libera transporte y canales SFTP.
        self.session.backend.close()
        super().closeEvent(event)
