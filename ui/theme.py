"""Identidad visual de CoreSync: paleta, tipografía y estados (texto + color)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QLabel, QSizePolicy

_RES = (Path(__file__).resolve().parent.parent / "resources").as_posix()

LIGHT = {
    "navy": "#0B1F33", "navy_2": "#12304D", "teal": "#14B8A6", "teal_dark": "#0F766E",
    "bg": "#F4F7FA", "card": "#FFFFFF", "text": "#1E293B", "muted": "#64748B", "border": "#D9E2EC",
    "ok": "#15803D", "warn": "#B45309", "error": "#B91C1C", "info": "#1D4ED8",
    # superficies y estados de controles
    "input": "#FFFFFF", "alt_row": "#F8FAFC", "select": "#99E6DC", "select_text": "#0B1F33",
    "highlight": "#CCFBF1", "button": "#0F766E", "button_hover": "#14B8A6", "button_text": "#FFFFFF",
    "disabled_bg": "#94A3B8", "disabled_fg": "#E2E8F0", "spin_hover": "#E2E8F0",
    "scroll": "#CBD5E1", "scroll_hover": "#94A3B8", "banner_bg": "#FEF3C7", "banner_text": "#78350F",
    "busy_bg": "#E2E8F0", "danger_hover": "#DC2626", "console_bg": "#0F172A", "console_fg": "#E2E8F0",
    "side_muted": "#94A3B8", "arrow": "", "chunk": "#14B8A6", "danger": "#B91C1C", "check_border": "#94A3B8",
}
DARK = {
    "navy": "#0B1F33", "navy_2": "#12304D", "teal": "#2DD4BF", "teal_dark": "#5EEAD4",
    "bg": "#0F172A", "card": "#1E293B", "text": "#E2E8F0", "muted": "#94A3B8", "border": "#334155",
    "ok": "#4ADE80", "warn": "#FBBF24", "error": "#F87171", "info": "#93C5FD",
    "input": "#0F172A", "alt_row": "#172238", "select": "#115E59", "select_text": "#F0FDFA",
    "highlight": "#134E4A", "button": "#0F766E", "button_hover": "#0D9488", "button_text": "#FFFFFF",
    "disabled_bg": "#334155", "disabled_fg": "#64748B", "spin_hover": "#334155",
    "scroll": "#475569", "scroll_hover": "#64748B", "banner_bg": "#422006", "banner_text": "#FDE68A",
    "busy_bg": "#334155", "danger_hover": "#EF4444", "console_bg": "#020617", "console_fg": "#E2E8F0",
    "side_muted": "#94A3B8", "arrow": "_claro", "chunk": "#0F766E", "danger": "#B91C1C", "check_border": "#64748B",
}
PALETTES = {"claro": LIGHT, "oscuro": DARK}
THEMES = {"claro": "Claro", "oscuro": "Oscuro", "sistema": "Según Windows"}

# Paleta ACTIVA. Se muta en sitio al cambiar de tema, así que quien lee PALETTE[...] al pintar sigue el tema.
PALETTE: dict[str, str] = dict(LIGHT)


def build_qss(P: dict[str, str]) -> str:
    A = P["arrow"]
    return f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {P['text']}; }}
QMainWindow, QWidget#content {{ background: {P['bg']}; }}
QWidget#side {{ background: {P['navy']}; }}
QLabel#brand {{ color: white; font-size: 13pt; font-weight: 700; }}
QListWidget#nav {{
    background: {P['navy']}; border: none; padding-top: 4px; outline: 0;
}}
QListWidget#nav::item {{ color: #CBD5E1; padding: 10px 14px; border-left: 3px solid transparent; }}
QListWidget#nav::item:selected {{
    background: {P['navy_2']}; color: white; border-left: 3px solid {P['teal']};
}}
QWidget#header {{ background: {P['card']}; border-bottom: 1px solid {P['border']}; }}
QLabel#title {{ font-size: 15pt; font-weight: 600; }}
QLabel#muted {{ color: {P['muted']}; }}
QGroupBox {{
    background: {P['card']}; border: 1px solid {P['border']}; border-radius: 8px;
    margin-top: 14px; padding: 12px 10px 10px 10px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {P['teal_dark']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTableWidget {{
    background: {P['input']}; border: 1px solid {P['border']}; border-radius: 5px; padding: 4px;
}}
QLineEdit, QSpinBox, QDoubleSpinBox {{ padding: 6px 8px; min-height: 22px; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; min-width: 64px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; width: 22px; border-left: 1px solid {P['border']}; background: {P['bg']};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 5px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 5px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {P['spin_hover']}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({_RES}/arrow_up{A}.svg); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({_RES}/arrow_down{A}.svg); width: 10px; height: 6px; }}
QScrollArea#formScroll {{ border: none; background: transparent; }}
QScrollArea#formScroll > QWidget > QWidget {{ background: transparent; }}
QProgressBar {{ border: 1px solid {P['border']}; border-radius: 5px; background: {P['input']}; text-align: center; min-height: 20px; }}
QProgressBar::chunk {{ background: {P['chunk']}; border-radius: 4px; }}
QLabel#bigValue {{ font-size: 28pt; font-weight: 600; color: {P['teal_dark']}; }}
QTabWidget::pane {{ border: 1px solid {P['border']}; border-radius: 6px; background: {P['card']}; top: -1px; }}
QTabBar::tab {{ padding: 8px 16px; border: none; color: {P['muted']}; }}
QTabBar::tab:selected {{ color: {P['teal_dark']}; border-bottom: 2px solid {P['teal']}; font-weight: 600; }}
QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {P['teal']}; }}
QLineEdit[invalid="true"] {{ border: 1px solid {P['error']}; }}
QPushButton {{
    background: {P['button']}; color: {P['button_text']}; border: none; border-radius: 5px; padding: 7px 14px;
}}
QPushButton:hover {{ background: {P['button_hover']}; }}
QPushButton:disabled {{ background: {P['disabled_bg']}; color: {P['disabled_fg']}; }}
QPushButton[flat="true"] {{ background: transparent; color: {P['teal_dark']}; border: 1px solid {P['teal_dark']}; }}
QPlainTextEdit#console {{ font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9pt; background: {P['console_bg']}; color: {P['console_fg']}; }}
QComboBox {{
    background: {P['input']}; border: 1px solid {P['border']}; border-radius: 5px; padding: 6px 30px 6px 8px;
    min-height: 22px; color: {P['text']};
}}
QComboBox:focus, QComboBox:on {{ border: 1px solid {P['teal']}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 24px;
    border-left: 1px solid {P['border']}; background: {P['bg']};
    border-top-right-radius: 5px; border-bottom-right-radius: 5px; }}
QComboBox::down-arrow {{ image: url({_RES}/arrow_down{A}.svg); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: {P['card']}; border: 1px solid {P['border']}; outline: 0;
    selection-background-color: {P['highlight']}; selection-color: {P['text']}; padding: 2px; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QHeaderView {{ background: {P['bg']}; border: none; }}
QTableCornerButton::section {{ background: {P['bg']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {P['scroll']}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {P['scroll_hover']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QHeaderView::section {{ background: {P['bg']}; border: none; border-bottom: 1px solid {P['border']}; padding: 4px; font-weight: 600; }}
QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {P['card']}; }}
QMessageBox QLabel, QInputDialog QLabel, QDialog QLabel {{ color: {P['text']}; background: transparent; }}
QMessageBox QLabel#qt_msgbox_label {{ font-weight: 600; min-width: 380px; }}
QMessageBox QPushButton, QDialog QPushButton {{ min-width: 88px; }}
QPushButton[danger="true"] {{ background: {P['danger']}; color: #FFFFFF; }}
QPushButton[danger="true"]:disabled {{ background: {P['disabled_bg']}; color: {P['disabled_fg']}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {P['check_border']}; border-radius: 3px;
    background: {P['input']}; }}
QCheckBox::indicator:checked {{ background: {P['button']}; border-color: {P['button']}; image: url({_RES}/check.svg); }}
QCheckBox::indicator:disabled {{ background: {P['disabled_bg']}; border-color: {P['disabled_bg']}; }}
QPushButton[danger="true"]:hover {{ background: {P['danger_hover']}; }}
QToolTip {{ background: {P['navy']}; color: white; border: 1px solid {P['navy_2']}; padding: 4px; }}
QMenu {{ background: {P['card']}; border: 1px solid {P['border']}; }}
QMenu::item:selected {{ background: {P['highlight']}; color: {P['text']}; }}
QTableWidget, QTableView {{ alternate-background-color: {P['alt_row']}; gridline-color: {P['border']};
    selection-background-color: {P['select']}; selection-color: {P['select_text']}; }}
QTableWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected:!active {{
    background: {P['select']}; color: {P['select_text']}; }}
QLabel#selection {{ color: {P['teal_dark']}; font-weight: 600; padding: 2px 0; }}
QWidget#banner {{ background: {P['banner_bg']}; border-bottom: 1px solid {P['warn']}; }}
QWidget#banner QLabel {{ color: {P['banner_text']}; font-weight: 600; }}
QProgressBar#busy {{ min-height: 6px; max-height: 6px; border: none; border-radius: 3px; background: {P['busy_bg']}; text-align: center; }}
QProgressBar#busy::chunk {{ background: {P['teal']}; border-radius: 3px; }}
"""


QSS = build_qss(LIGHT)  # compatibilidad: hoja de estilo del tema claro


def resolve_theme(mode: str) -> str:
    """'sistema' sigue el modo de Windows; devuelve 'claro' u 'oscuro'."""
    if mode == "sistema":
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app:
            app.styleHints().setColorScheme(Qt.ColorScheme.Unknown)  # quita la anulación y lee el de Windows
        dark = bool(app) and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        return "oscuro" if dark else "claro"
    return mode if mode in PALETTES else "claro"


def apply_theme(app, mode: str) -> str:
    """Aplica el tema en vivo: paleta activa, esquema de Qt (diálogos nativos) y hoja de estilo."""
    from PySide6.QtCore import Qt
    name = resolve_theme(mode)
    PALETTE.clear()
    PALETTE.update(PALETTES[name])
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if name == "oscuro" else Qt.ColorScheme.Light)
    app.setStyleSheet(build_qss(PALETTE))
    return name

# estado -> (símbolo, color). El texto siempre acompaña al color.
STATUS = {  # estado -> (símbolo, clave de color en PALETTE)
    "conectado": ("●", "ok"),
    "desconectado": ("○", "muted"),
    "conectando": ("◌", "info"),
    "verificado": ("✔", "ok"),
    "ejecutado": ("◐", "warn"),
    "error": ("✖", "error"),
    "no ejecutado": ("–", "muted"),
    "advertencia": ("▲", "warn"),
}


class StatusBadge(QLabel):
    """Estado con símbolo + texto. Nunca impone su ancho: el texto largo se ajusta y se recorta."""

    MAX_CHARS = 220

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def set_status(self, key: str, text: str | None = None) -> None:
        sym, ckey = STATUS.get(key, ("•", "muted"))
        color = PALETTE[ckey]
        full = text or key.capitalize()
        shown = full if len(full) <= self.MAX_CHARS else full[: self.MAX_CHARS - 1].rstrip() + "…"
        self.setText(f"{sym} {shown}")
        self.setToolTip(full if shown != full else "")
        self.setStyleSheet(f"color: {color}; font-weight: 600;")
