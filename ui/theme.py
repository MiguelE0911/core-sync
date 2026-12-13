"""Identidad visual de CoreSync: paleta, tipografía y estados (texto + color)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QLabel, QSizePolicy

_RES = (Path(__file__).resolve().parent.parent / "resources").as_posix()

PALETTE = {
    "navy": "#0B1F33",
    "navy_2": "#12304D",
    "teal": "#14B8A6",
    "teal_dark": "#0F766E",
    "bg": "#F4F7FA",
    "card": "#FFFFFF",
    "text": "#1E293B",
    "muted": "#64748B",
    "border": "#D9E2EC",
    "ok": "#15803D",
    "warn": "#B45309",
    "error": "#B91C1C",
    "info": "#1D4ED8",
}

QSS = f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {PALETTE['text']}; }}
QMainWindow, QWidget#content {{ background: {PALETTE['bg']}; }}
QWidget#side {{ background: {PALETTE['navy']}; }}
QLabel#brand {{ color: white; font-size: 13pt; font-weight: 700; }}
QListWidget#nav {{
    background: {PALETTE['navy']}; border: none; padding-top: 4px; outline: 0;
}}
QListWidget#nav::item {{ color: #CBD5E1; padding: 10px 14px; border-left: 3px solid transparent; }}
QListWidget#nav::item:selected {{
    background: {PALETTE['navy_2']}; color: white; border-left: 3px solid {PALETTE['teal']};
}}
QWidget#header {{ background: {PALETTE['card']}; border-bottom: 1px solid {PALETTE['border']}; }}
QLabel#title {{ font-size: 15pt; font-weight: 600; }}
QLabel#muted {{ color: {PALETTE['muted']}; }}
QGroupBox {{
    background: {PALETTE['card']}; border: 1px solid {PALETTE['border']}; border-radius: 8px;
    margin-top: 14px; padding: 12px 10px 10px 10px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {PALETTE['teal_dark']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTableWidget {{
    background: white; border: 1px solid {PALETTE['border']}; border-radius: 5px; padding: 4px;
}}
QLineEdit, QSpinBox, QDoubleSpinBox {{ padding: 6px 8px; min-height: 22px; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; min-width: 64px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; width: 22px; border-left: 1px solid {PALETTE['border']}; background: {PALETTE['bg']};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 5px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 5px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: #E2E8F0; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({_RES}/arrow_up.svg); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({_RES}/arrow_down.svg); width: 10px; height: 6px; }}
QScrollArea#formScroll {{ border: none; background: transparent; }}
QScrollArea#formScroll > QWidget > QWidget {{ background: transparent; }}
QProgressBar {{ border: 1px solid {PALETTE['border']}; border-radius: 5px; background: white; text-align: center; min-height: 20px; }}
QProgressBar::chunk {{ background: {PALETTE['teal']}; border-radius: 4px; }}
QLabel#bigValue {{ font-size: 28pt; font-weight: 600; color: {PALETTE['teal_dark']}; }}
QTabWidget::pane {{ border: 1px solid {PALETTE['border']}; border-radius: 6px; background: {PALETTE['card']}; top: -1px; }}
QTabBar::tab {{ padding: 8px 16px; border: none; color: {PALETTE['muted']}; }}
QTabBar::tab:selected {{ color: {PALETTE['teal_dark']}; border-bottom: 2px solid {PALETTE['teal']}; font-weight: 600; }}
QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {PALETTE['teal']}; }}
QLineEdit[invalid="true"] {{ border: 1px solid {PALETTE['error']}; }}
QPushButton {{
    background: {PALETTE['teal_dark']}; color: white; border: none; border-radius: 5px; padding: 7px 14px;
}}
QPushButton:hover {{ background: {PALETTE['teal']}; }}
QPushButton:disabled {{ background: #94A3B8; color: #E2E8F0; }}
QPushButton[flat="true"] {{ background: transparent; color: {PALETTE['teal_dark']}; border: 1px solid {PALETTE['teal_dark']}; }}
QPlainTextEdit#console {{ font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9pt; background: #0F172A; color: #E2E8F0; }}
QComboBox {{
    background: white; border: 1px solid {PALETTE['border']}; border-radius: 5px; padding: 6px 30px 6px 8px;
    min-height: 22px; color: {PALETTE['text']};
}}
QComboBox:focus, QComboBox:on {{ border: 1px solid {PALETTE['teal']}; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 24px;
    border-left: 1px solid {PALETTE['border']}; background: {PALETTE['bg']};
    border-top-right-radius: 5px; border-bottom-right-radius: 5px; }}
QComboBox::down-arrow {{ image: url({_RES}/arrow_down.svg); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid {PALETTE['border']}; outline: 0;
    selection-background-color: #CCFBF1; selection-color: {PALETTE['text']}; padding: 2px; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; }}
QHeaderView {{ background: {PALETTE['bg']}; border: none; }}
QTableCornerButton::section {{ background: {PALETTE['bg']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: #CBD5E1; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #94A3B8; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QHeaderView::section {{ background: {PALETTE['bg']}; border: none; border-bottom: 1px solid {PALETTE['border']}; padding: 4px; font-weight: 600; }}
QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {PALETTE['card']}; }}
QMessageBox QLabel, QInputDialog QLabel, QDialog QLabel {{ color: {PALETTE['text']}; background: transparent; }}
QMessageBox QLabel#qt_msgbox_label {{ font-weight: 600; min-width: 380px; }}
QMessageBox QPushButton, QDialog QPushButton {{ min-width: 88px; }}
QPushButton[danger="true"] {{ background: {PALETTE['error']}; }}
QPushButton[danger="true"]:hover {{ background: #DC2626; }}
QToolTip {{ background: {PALETTE['navy']}; color: white; border: 1px solid {PALETTE['navy_2']}; padding: 4px; }}
QMenu {{ background: {PALETTE['card']}; border: 1px solid {PALETTE['border']}; }}
QMenu::item:selected {{ background: #CCFBF1; color: {PALETTE['text']}; }}
QTableWidget, QTableView {{ alternate-background-color: #F8FAFC; gridline-color: {PALETTE['border']};
    selection-background-color: #99E6DC; selection-color: {PALETTE['navy']}; }}
QTableWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected:!active {{
    background: #99E6DC; color: {PALETTE['navy']}; }}
QLabel#selection {{ color: {PALETTE['teal_dark']}; font-weight: 600; padding: 2px 0; }}
QWidget#banner {{ background: #FEF3C7; border-bottom: 1px solid {PALETTE['warn']}; }}
QWidget#banner QLabel {{ color: #78350F; font-weight: 600; }}
QProgressBar#busy {{ min-height: 6px; max-height: 6px; border: none; border-radius: 3px; background: #E2E8F0; text-align: center; }}
QProgressBar#busy::chunk {{ background: {PALETTE['teal']}; border-radius: 3px; }}
"""

# estado -> (símbolo, color). El texto siempre acompaña al color.
STATUS = {
    "conectado": ("●", PALETTE["ok"]),
    "desconectado": ("○", PALETTE["muted"]),
    "conectando": ("◌", PALETTE["info"]),
    "verificado": ("✔", PALETTE["ok"]),
    "ejecutado": ("◐", PALETTE["warn"]),
    "error": ("✖", PALETTE["error"]),
    "no ejecutado": ("–", PALETTE["muted"]),
    "advertencia": ("▲", PALETTE["warn"]),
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
        sym, color = STATUS.get(key, ("•", PALETTE["muted"]))
        full = text or key.capitalize()
        shown = full if len(full) <= self.MAX_CHARS else full[: self.MAX_CHARS - 1].rstrip() + "…"
        self.setText(f"{sym} {shown}")
        self.setToolTip(full if shown != full else "")
        self.setStyleSheet(f"color: {color}; font-weight: 600;")
