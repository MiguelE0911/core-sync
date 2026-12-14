"""Avisos flotantes (InfoBar de Fluent) en la esquina superior derecha de la ventana.

No bloquean: los de éxito e información se cierran solos a los 4 s; los errores y advertencias se quedan
hasta cerrarlos. Como máximo se apilan 3 (el más antiguo se descarta). Solo presentación.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import fluent
from ui.theme import PALETTE

MAX_TOASTS = 3
WIDTH = 360
AUTO_CLOSE_MS = 4000
_KIND = {"ok": ("check_circle", "ok", "ok_bg"), "info": ("info", "info", "info_bg"),
         "warn": ("warning", "warn", "warn_bg"), "error": ("error", "error", "error_bg")}


class Toast(QFrame):
    def __init__(self, host: "ToastHost", kind: str, title: str, text: str,
                 action: tuple[str, Callable[[], None]] | None = None):
        super().__init__(host.parent_widget)
        self.host, self.kind = host, kind
        icon_name, fg, bg = _KIND.get(kind, _KIND["info"])
        self.setObjectName("toast")
        self.setStyleSheet(f"QFrame#toast {{ background: {PALETTE[bg]}; border: 1px solid {PALETTE['stroke_strong']};"
                           f" border-radius: 8px; }} QFrame#toast QLabel {{ background: transparent; }}")
        self.setFixedWidth(WIDTH)
        lay = QHBoxLayout(self); lay.setContentsMargins(14, 12, 8, 12); lay.setSpacing(12)
        ic = QLabel(); ic.setPixmap(fluent.glyph_pixmap(icon_name, PALETTE[fg], 18))
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout(); col.setSpacing(3)
        t = QLabel(title); t.setStyleSheet(f"color: {PALETTE['text']}; font-weight: 600;"); t.setWordWrap(True)
        col.addWidget(t)
        if text:
            m = QLabel(text); m.setWordWrap(True); m.setStyleSheet(f"color: {PALETTE['text']};")
            m.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            col.addWidget(m)
        if action:
            b = fluent.button(action[0], None, "subtle")
            b.setStyleSheet(f"color: {PALETTE['accent_text']}; padding: 2px 6px;")
            b.clicked.connect(lambda: (action[1](), self.close_toast()))
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(col, 1)
        close = QPushButton(); close.setProperty("kind", "subtle"); close.setFixedSize(28, 28)
        close.setIcon(fluent.icon("close", PALETTE["text_2"], 12)); close.setToolTip("Cerrar")
        close.clicked.connect(lambda: self.close_toast())
        lay.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        # Alto exacto para el ancho fijo (los textos con ajuste de línea dependen del ancho).
        self.setFixedHeight(max(56, lay.heightForWidth(WIDTH) if lay.hasHeightForWidth() else self.sizeHint().height()))
        self.timer: QTimer | None = None
        if kind in ("ok", "info"):
            self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self.close_toast)
            self.timer.start(AUTO_CLOSE_MS)

    @property
    def auto_closes(self) -> bool:
        return self.timer is not None

    def close_toast(self) -> None:
        self.host.remove(self)


class ToastHost(QObject):
    """Gestiona la pila de avisos sobre `parent_widget` (normalmente el widget central de la ventana)."""

    def __init__(self, parent_widget: QWidget):
        super().__init__(parent_widget)
        self.parent_widget = parent_widget
        self.toasts: list[Toast] = []
        parent_widget.installEventFilter(self)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.parent_widget and ev.type() == QEvent.Type.Resize:
            self._layout(animate=False)
        return False

    def show(self, kind: str, title: str, text: str = "",
             action: tuple[str, Callable[[], None]] | None = None) -> Toast:
        t = Toast(self, kind, title, text, action)
        self.toasts.insert(0, t)
        while len(self.toasts) > MAX_TOASTS:
            self._discard(self.toasts.pop())
        t.show(); t.raise_()
        self._layout(animate=fluent.animations_enabled(), new=t)
        return t

    def remove(self, t: Toast) -> None:
        if t in self.toasts:
            self.toasts.remove(t)
            self._discard(t)
            self._layout(animate=fluent.animations_enabled())

    @staticmethod
    def _discard(t: Toast) -> None:
        if t.timer:
            t.timer.stop()
        t.hide()
        t.deleteLater()

    def _layout(self, animate: bool, new: Toast | None = None) -> None:
        x = self.parent_widget.width() - WIDTH - 24
        y = 96
        for t in self.toasts:
            target = QPoint(x, y)
            if animate:
                start = QPoint(x + 40, y) if t is new else t.pos()
                anim = QPropertyAnimation(t, b"pos", t)
                anim.setDuration(220); anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                anim.setStartValue(start); anim.setEndValue(target)
                anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
            else:
                t.move(target)
            t.raise_()
            y += t.height() + 10


_host: list[ToastHost] = []


def clear_all() -> None:
    """Cierra todos los avisos (p. ej. antes de una captura de pantalla)."""
    if _host:
        for t in list(_host[0].toasts):
            _host[0].remove(t)


def install(parent_widget: QWidget) -> ToastHost:
    _host.clear()
    _host.append(ToastHost(parent_widget))
    return _host[0]


def show(kind: str, title: str, text: str = "", action: tuple[str, Callable[[], None]] | None = None) -> None:
    """Aviso global. Sin ventana registrada (p. ej. en pruebas de un solo widget) no hace nada."""
    if _host:
        try:
            _host[0].show(kind, title, text, action)
        except RuntimeError:  # la ventana ya se destruyó
            _host.clear()
