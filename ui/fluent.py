"""Componentes Fluent (Windows 11) reutilizables por todas las secciones.

Solo presentación: ninguno toca la sesión remota ni las operaciones.
- icon(): glifos de Segoe Fluent Icons (o Segoe MDL2 Assets) convertidos en QIcon, con el color del tema.
- Card, Chip, ProgressRing, RingGauge, FluentTable, ActivityFeed y fábricas de botones.
- Las animaciones se desactivan en la plataforma «offscreen» (pruebas y capturas deterministas).
"""
from __future__ import annotations

import weakref
from datetime import datetime
from typing import Callable

from PySide6.QtCore import (
    QEasingCurve, QObject, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QTableWidget, QVBoxLayout, QWidget,
)

from ui.theme import PALETTE, STATUS


class _ThemeSignal(QObject):
    changed = Signal()


_theme = _ThemeSignal()
theme_changed = _theme.changed


def animations_enabled() -> bool:
    app = QGuiApplication.instance()
    return bool(app) and QGuiApplication.platformName() not in ("offscreen", "minimal")


# -- iconos -------------------------------------------------------------------------------------
GLYPHS = {
    "home": "", "dashboard": "", "connect": "", "disconnect": "", "person": "",
    "monitor": "", "network": "", "folder": "", "folder_open": "", "history": "",
    "info": "", "refresh": "", "sync": "", "upload": "", "download": "",
    "copy": "", "new_folder": "", "up": "", "save": "", "delete": "",
    "search": "", "shield": "", "settings": "", "play": "", "stop": "",
    "pause": "", "check": "", "check_circle": "", "error": "", "warning": "",
    "close": "", "cancel": "", "document": "", "report": "", "open": "",
    "eye": "", "eye_off": "", "lock": "", "clock": "", "package": "",
    "undo": "", "broom": "", "plug": "", "pulse": "", "cpu": "",
    "memory": "", "disk": "", "filter": "", "chevron_down": "", "chevron_right": "",
    "sun": "", "moon": "", "color": "", "list": "", "test": "", "link": "",
    "server": "", "service": "", "port": "", "flash": "", "back": "",
    "go": "", "restore": "", "evidence": "", "id": "", "add": "",
}
_ICON_FAMILY: list[str] = []
_cache: dict[tuple, QIcon] = {}
_icon_users: "weakref.WeakKeyDictionary[QWidget, tuple]" = weakref.WeakKeyDictionary()


def icon_family() -> str:
    if not _ICON_FAMILY:
        fams = set(QFontDatabase.families())
        _ICON_FAMILY.append(next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fams), ""))
    return _ICON_FAMILY[0]


def glyph_pixmap(name: str, color: str, px: int, dpr: float = 2.0, pad: int = 0) -> QPixmap:
    """Glifo de px×px; con pad, el lienzo es más ancho y el glifo queda a la izquierda (separa icono y texto)."""
    pm = QPixmap(int((px + pad) * dpr), int(px * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    fam = icon_family()
    if fam and name in GLYPHS:
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        f = QFont(fam)
        f.setPixelSize(int(px * dpr))
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, 0, px * dpr, px * dpr), int(Qt.AlignmentFlag.AlignCenter), GLYPHS[name])
        p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str | None = None, size: int = 16, pad: int = 0) -> QIcon:
    """Icono Fluent con el color indicado (por defecto, el texto del tema)."""
    key = (name, color or PALETTE["text"], size, pad)
    if key not in _cache:
        ic = QIcon(glyph_pixmap(name, key[1], size, pad=pad))
        ic.addPixmap(glyph_pixmap(name, PALETTE["text_disabled"], size, pad=pad), QIcon.Mode.Disabled)
        _cache[key] = ic
    return _cache[key]


def clear_icon_cache() -> None:
    _cache.clear()


def set_icon(widget, name: str, color_key: str | None = None, size: int = 16) -> None:
    """Pone un icono y lo vuelve a pintar al cambiar de tema."""
    pad = 6 if isinstance(widget, QPushButton) and widget.text() else 0
    _icon_users[widget] = (name, color_key, size, pad)
    widget.setIcon(icon(name, PALETTE[color_key] if color_key else None, size, pad))
    widget.setIconSize(QSize(size + pad, size))


def _refresh_icons() -> None:
    for w, (name, color_key, size, pad) in list(_icon_users.items()):
        try:
            if not w.property("busy"):
                w.setIcon(icon(name, PALETTE[color_key] if color_key else None, size, pad))
        except RuntimeError:  # widget ya destruido
            pass


theme_changed.connect(_refresh_icons)


def style_button(btn: QPushButton, icon_name: str | None = None, kind: str | None = None) -> QPushButton:
    """Da a un botón existente su icono y su jerarquía (accent/subtle/danger) sin tocar sus conexiones."""
    if kind:
        btn.setProperty("kind", kind)
    if icon_name:
        color_key = "on_accent" if kind == "accent" else None
        set_icon(btn, icon_name, color_key)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def button(text: str, icon_name: str | None = None, kind: str | None = None) -> QPushButton:
    return style_button(QPushButton(text), icon_name, kind)


def scrolled(w: QWidget) -> QWidget:
    """Envuelve una sección en un área desplazable: nada se recorta en ventanas pequeñas."""
    from PySide6.QtWidgets import QScrollArea
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(w)
    return area


# -- tarjetas y textos ---------------------------------------------------------------------------
def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if role:
        l.setObjectName(role)
    l.setWordWrap(wrap)
    return l


def add_shadow(w: QWidget, blur: int = 18, dy: int = 2, alpha: int = 22) -> None:
    eff = QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    c = QColor(PALETTE.get("shadow", "#000000")); c.setAlpha(alpha)
    eff.setColor(c)
    w.setGraphicsEffect(eff)


class Card(QFrame):
    """Superficie Fluent con encabezado opcional (título, subtítulo, icono y acciones a la derecha)."""

    clicked = Signal()

    def __init__(self, title: str | None = None, subtitle: str | None = None, icon_name: str | None = None,
                 shadow: bool = False, clickable: bool = False):
        super().__init__()
        self.setObjectName("card")
        self.setProperty("clickable", clickable)
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(16, 14, 16, 14)
        self.outer.setSpacing(10)
        self.head = QHBoxLayout(); self.head.setSpacing(10)
        self.icon_label: QLabel | None = None
        if icon_name:
            self.icon_label = QLabel()
            self.icon_label.setPixmap(glyph_pixmap(icon_name, PALETTE["accent_text"], 20))
            self._icon_name = icon_name
            theme_changed.connect(self._repaint_icon)
            self.head.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        if title or subtitle:
            col = QVBoxLayout(); col.setSpacing(0)
            if title:
                self.title = label(title, "subtitle"); col.addWidget(self.title)
            if subtitle:
                self.subtitle = label(subtitle, "caption", wrap=True); col.addWidget(self.subtitle)
            self.head.addLayout(col, 1)
            self.outer.addLayout(self.head)
        self.body = QVBoxLayout(); self.body.setSpacing(8)
        self.outer.addLayout(self.body, 1)
        if shadow:
            add_shadow(self)

    def _repaint_icon(self) -> None:
        if self.icon_label:
            self.icon_label.setPixmap(glyph_pixmap(self._icon_name, PALETTE["accent_text"], 20))

    def add(self, w, stretch: int = 0):
        (self.body.addLayout if not isinstance(w, QWidget) else self.body.addWidget)(w, stretch)
        return w

    def add_action(self, w: QWidget) -> None:
        self.head.addWidget(w, 0, Qt.AlignmentFlag.AlignTop)

    def mouseReleaseEvent(self, e) -> None:
        if self._clickable and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class Chip(QLabel):
    """Píldora tintada: ok, warn, error, info o neutral. Siempre lleva texto (no depende solo del color)."""

    KINDS = {"ok": ("ok", "ok_bg"), "warn": ("warn", "warn_bg"), "error": ("error", "error_bg"),
             "info": ("info", "info_bg"), "neutral": ("text_2", "neutral_bg")}

    def __init__(self, text: str = "", kind: str = "neutral"):
        super().__init__()
        self.kind = kind
        self.set(text, kind)
        theme_changed.connect(lambda: self.set(self.text(), self.kind))

    def set(self, text: str, kind: str | None = None) -> None:
        self.kind = kind or self.kind
        fg, bg = self.KINDS.get(self.kind, self.KINDS["neutral"])
        self.setText(text)
        self.setStyleSheet(f"color: {PALETTE[fg]}; background: {PALETTE[bg]}; border-radius: 10px; "
                           "padding: 2px 10px; font-size: 9.5pt; font-weight: 600;")


def status_kind(status: str) -> str:
    """Estado de una operación (verificado, ejecutado, error…) → tipo de chip."""
    return {"verificado": "ok", "conectado": "ok", "ejecutado": "warn", "advertencia": "warn",
            "error": "error", "conectando": "info"}.get(status, "neutral")


# -- anillos ------------------------------------------------------------------------------------
class ProgressRing(QWidget):
    """Anillo de progreso Fluent: indeterminado (gira) o con valor 0-100."""

    def __init__(self, size: int = 20, indeterminate: bool = True):
        super().__init__()
        self.setFixedSize(size, size)
        self.value: float | None = None if indeterminate else 0.0
        self._angle = 0
        self._timer = QTimer(self); self._timer.timeout.connect(self._tick)
        if indeterminate and animations_enabled():
            self._timer.start(16)

    def _tick(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = 2.5
        r = QRectF(w, w, self.width() - 2 * w, self.height() - 2 * w)
        p.setPen(QPen(QColor(PALETTE["accent"]), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.value is None:
            p.drawArc(r, int(-self._angle * 16), int(100 * 16))
        else:
            p.drawArc(r, 90 * 16, int(-3.6 * self.value * 16))


def spinner_icon(angle: int, color: str, px: int = 16, pad: int = 6) -> QIcon:
    dpr = 2.0
    pm = QPixmap(int((px + pad) * dpr), int(px * dpr)); pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    w = 2 * dpr
    p.setPen(QPen(QColor(color), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(w, w, px * dpr - 2 * w, px * dpr - 2 * w), int(-angle * 16), 100 * 16)
    p.end(); pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


def gauge_color(value: float | None) -> str:
    if value is None:
        return PALETTE["stroke_strong"]
    return PALETTE["error"] if value >= 90 else PALETTE["warn"] if value >= 70 else PALETTE["accent"]


class RingGauge(QWidget):
    """Medidor circular con el valor en el centro. El color cambia por umbral (70 % y 90 %)."""

    def __init__(self, size: int = 112, thickness: int = 9):
        super().__init__()
        self.setFixedSize(size, size)
        self.thickness = thickness
        self.value: float | None = None   # valor mostrado (animado)
        self.target: float | None = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(450); self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._step)

    @staticmethod
    def clamp(v: float | None) -> float | None:
        return None if v is None else max(0.0, min(100.0, float(v)))

    def set_value(self, v: float | None) -> None:
        v = self.clamp(v)
        self.target = v
        if v is None or not animations_enabled():
            self.value = v
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(float(self.value or 0.0)); self._anim.setEndValue(v)
        self._anim.start()

    def _step(self, v) -> None:
        self.value = float(v)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.thickness
        r = QRectF(t / 2 + 1, t / 2 + 1, self.width() - t - 2, self.height() - t - 2)
        p.setPen(QPen(QColor(PALETTE["stroke"]), t, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        if self.value is not None:
            p.setPen(QPen(QColor(gauge_color(self.target)), t, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, int(-3.6 * self.value * 16))
        f = QFont(); f.setFamilies(["Segoe UI Variable Display", "Segoe UI"]); f.setPixelSize(int(self.height() * 0.22))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f); p.setPen(QColor(PALETTE["text"]))
        text = "—" if self.target is None else f"{self.target:.0f} %"
        p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), text)


# -- tabla con estado vacío ------------------------------------------------------------------------
class FluentTable(QTableWidget):
    """Tabla Fluent que, sin filas, muestra un icono y una guía en el centro."""

    def __init__(self, rows: int, cols: int, empty: str = "Sin datos todavía", empty_icon: str = "list"):
        super().__init__(rows, cols)
        self.empty_text = empty
        self.empty_icon = empty_icon
        self.setShowGrid(False)
        self.verticalHeader().setDefaultSectionSize(34)
        self.setMouseTracking(True)

    def set_empty(self, text: str, icon_name: str | None = None) -> None:
        self.empty_text = text
        if icon_name:
            self.empty_icon = icon_name
        self.viewport().update()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        if self.rowCount() == 0 and self.empty_text:
            p = QPainter(self.viewport())
            vr = self.viewport().rect()
            pm = glyph_pixmap(self.empty_icon, PALETTE["text_3"], 28)
            cy = vr.center().y() - 18
            p.drawPixmap(int(vr.center().x() - 14), int(cy - 14), pm)
            p.setPen(QColor(PALETTE["text_2"]))
            p.drawText(QRectF(vr.left() + 20, cy + 20, vr.width() - 40, 44),
                       int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                       self.empty_text)


# -- registro de actividad -----------------------------------------------------------------------
class _FeedRow(QFrame):
    def __init__(self, kind: str, title: str, when: str, message: str, detail: str):
        super().__init__()
        self.setObjectName("feedRow")
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 8, 10, 8); lay.setSpacing(10)
        name = {"ok": "check_circle", "warn": "warning", "error": "error", "info": "info"}.get(kind, "info")
        ic = QLabel(); ic.setPixmap(glyph_pixmap(name, PALETTE[Chip.KINDS.get(kind, Chip.KINDS['info'])[0]], 16))
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout(); col.setSpacing(2)
        top = QHBoxLayout(); top.setSpacing(8)
        t = QLabel(title); t.setStyleSheet("font-weight: 600;")
        w = QLabel(when); w.setObjectName("caption")
        top.addWidget(t, 1); top.addWidget(w)
        col.addLayout(top)
        self.msg = QLabel(message); self.msg.setWordWrap(True); self.msg.setObjectName("muted")
        self.msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.msg)
        self.detail = QLabel(detail); self.detail.setWordWrap(True); self.detail.setObjectName("caption")
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setVisible(False)
        col.addWidget(self.detail)
        lay.addLayout(col, 1)
        self.has_detail = bool(detail)
        self.setCursor(Qt.CursorShape.PointingHandCursor if detail else Qt.CursorShape.ArrowCursor)
        self.setToolTip("Clic para ver el detalle" if detail else "")

    def toggle(self) -> None:
        if self.has_detail:
            self.detail.setVisible(not self.detail.isVisible())


class ActivityFeed(QListWidget):
    """Lista legible de operaciones: chip de estado, título, hora y mensaje; clic para ver el detalle."""

    MAX = 300

    def __init__(self, empty: str = "Aún no hay operaciones en esta sesión."):
        super().__init__()
        self.setObjectName("feed")
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setSpacing(1)
        self.empty_text = empty
        self.itemClicked.connect(self._toggle)

    def add_entry(self, kind: str, title: str, message: str, detail: str = "", when: datetime | None = None,
                  newest_first: bool = True) -> None:
        row = _FeedRow(kind, title, f"{(when or datetime.now()):%H:%M:%S}", message, detail)
        item = QListWidgetItem()
        item.setSizeHint(row.sizeHint())
        if newest_first:
            self.insertItem(0, item)
        else:
            self.addItem(item)
        self.setItemWidget(item, row)
        while self.count() > self.MAX:
            self.takeItem(self.count() - 1 if newest_first else 0)
        self.viewport().update()

    def add_op(self, op, newest_first: bool = True) -> None:
        """Entrada a partir de un OpResult."""
        kind = status_kind("error" if op.error else op.status)
        detail_parts = [f"{k}: {v}" for k, v in (("Origen", op.source), ("Destino", op.destination),
                                                    ("Evidencia", op.evidence)) if v]
        msg = op.error or op.message or op.status
        self.add_entry(kind, f"Acción {op.action} · {op.action_name}", msg, "\n".join(detail_parts),
                       getattr(op, "started_at", None), newest_first)

    def _toggle(self, item: QListWidgetItem) -> None:
        row = self.itemWidget(item)
        if isinstance(row, _FeedRow):
            row.toggle()
            item.setSizeHint(row.sizeHint())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        for i in range(self.count()):  # el alto depende del ancho (texto con ajuste de línea)
            it = self.item(i); row = self.itemWidget(it)
            if row is not None:
                row.setFixedWidth(self.viewport().width() - 4)
                it.setSizeHint(QSize(self.viewport().width() - 4, row.heightForWidth(self.viewport().width() - 4)
                                     if row.hasHeightForWidth() else row.sizeHint().height()))

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        if self.count() == 0 and self.empty_text:
            p = QPainter(self.viewport())
            p.setPen(QColor(PALETTE["text_2"]))
            p.drawText(self.viewport().rect(), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                       self.empty_text)
