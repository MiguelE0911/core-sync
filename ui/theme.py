"""Identidad visual de CoreSync: sistema de diseño Fluent (Windows 11).

- Paletas «claro» y «oscuro» con tokens Fluent (fondo tipo Mica, capa, tarjetas, trazos, texto en
  tres niveles, estados con fondo tenue). Se conservan las claves antiguas (teal, muted, border…)
  como alias para no romper el código existente.
- El ACENTO es el de Windows (QPalette.Accent) ajustado para cumplir contraste 4.5:1; si no hay,
  se usa el azul por defecto de Windows 11.
- `PALETTE` es la paleta activa: se muta en sitio al cambiar de tema, así que quien lee
  PALETTE[...] al pintar sigue el tema.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QSizePolicy

_RES = (Path(__file__).resolve().parent.parent / "resources").as_posix()

FONT = '"Segoe UI Variable Text", "Segoe UI", sans-serif'
FONT_DISPLAY = '"Segoe UI Variable Display", "Segoe UI", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", monospace'
ICON_FONT = '"Segoe Fluent Icons", "Segoe MDL2 Assets"'

DEFAULT_ACCENT = {"claro": "#005FB8", "oscuro": "#60CDFF"}

_BASE_LIGHT = {
    "bg": "#F3F3F3", "layer": "#F9F9F9", "card": "#FFFFFF", "card_hover": "#F6F6F6",
    "stroke": "#E5E5E5", "stroke_strong": "#D1D1D1", "control_bottom": "#8A8A8A",
    "text": "#1A1A1A", "text_2": "#5F5F5F", "text_3": "#8A8A8A",
    "control": "#FFFFFF", "control_hover": "#F9F9F9", "control_pressed": "#F3F3F3",
    "control_disabled": "#F5F5F5", "text_disabled": "#A0A0A0", "subtle_hover": "#EAEAEA",
    "ok": "#0F7B0F", "warn": "#9D5D00", "error": "#C42B1C",
    "ok_bg": "#DFF6DD", "warn_bg": "#FFF4CE", "error_bg": "#FDE7E9", "neutral_bg": "#F0F0F0",
    "danger": "#C42B1C", "danger_hover": "#B12A1B",
    "console_bg": "#FAFAFA", "console_fg": "#1A1A1A",
    "scroll": "#B5B5B5", "scroll_hover": "#8A8A8A", "shadow": "#000000",
    "arrow": "", "check": "check.svg",
}
_BASE_DARK = {
    "bg": "#202020", "layer": "#272727", "card": "#2F2F2F", "card_hover": "#353535",
    "stroke": "#3B3B3B", "stroke_strong": "#4A4A4A", "control_bottom": "#9A9A9A",
    "text": "#FFFFFF", "text_2": "#C8C8C8", "text_3": "#9D9D9D",
    "control": "#2D2D2D", "control_hover": "#323232", "control_pressed": "#272727",
    "control_disabled": "#2A2A2A", "text_disabled": "#5D5D5D", "subtle_hover": "#383838",
    "ok": "#6CCB5F", "warn": "#FCE100", "error": "#FF99A4",
    "ok_bg": "#393D1B", "warn_bg": "#433519", "error_bg": "#442726", "neutral_bg": "#333333",
    "danger": "#C42B1C", "danger_hover": "#D13C2D",
    "console_bg": "#1C1C1C", "console_fg": "#E8E8E8",
    "scroll": "#5A5A5A", "scroll_hover": "#8A8A8A", "shadow": "#000000",
    "arrow": "_claro", "check": "check_oscuro.svg",
}


# -- acento con contraste ---------------------------------------------------------------
def _lum(c: QColor) -> float:
    def ch(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.redF()) + 0.7152 * ch(c.greenF()) + 0.0722 * ch(c.blueF())


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(QColor(a)), _lum(QColor(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _adjust(color: str, against: str, darker: bool, ratio: float = 4.5) -> str:
    """Oscurece (o aclara) el color en pasos de luminosidad HSL hasta lograr el contraste pedido."""
    c = QColor(color)
    h, s, l, _ = c.getHslF()
    for _ in range(60):
        if contrast(c.name(), against) >= ratio:
            break
        l = max(0.0, l - 0.02) if darker else min(1.0, l + 0.02)
        c = QColor.fromHslF(h, s, l)
    return c.name().upper()


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(round(ca.red() * (1 - t) + cb.red() * t), round(ca.green() * (1 - t) + cb.green() * t),
                  round(ca.blue() * (1 - t) + cb.blue() * t)).name().upper()


def make_palette(name: str, accent: str | None = None) -> dict[str, str]:
    dark = name == "oscuro"
    P = dict(_BASE_DARK if dark else _BASE_LIGHT)
    base = accent or DEFAULT_ACCENT[name]
    if dark:
        acc = _adjust(base, "#000000", darker=False, ratio=7.0)     # relleno claro con texto negro
        on_acc = "#000000"
        acc_text = _adjust(base, P["card"], darker=False)
        acc_hover = _mix(acc, P["bg"], 0.12)
        acc_bg = _mix(acc, P["layer"], 0.80)
    else:
        acc = _adjust(base, "#FFFFFF", darker=True)                 # relleno oscuro con texto blanco
        on_acc = "#FFFFFF"
        acc_text = _adjust(base, P["layer"], darker=True)
        acc_hover = _mix(acc, "#FFFFFF", 0.12)
        acc_bg = _mix(acc, "#FFFFFF", 0.86)
    # Relleno de las barras de progreso con texto encima: tinte intermedio legible con el texto del tema.
    chunk = _mix(acc, P["bg"], 0.55) if dark else _mix(acc, "#FFFFFF", 0.55)
    P.update({"accent": acc, "accent_hover": acc_hover, "accent_text": acc_text, "on_accent": on_acc,
              "accent_bg": acc_bg, "info": acc_text, "info_bg": acc_bg, "chunk": chunk})
    # Alias de las claves anteriores (código existente y página «Acerca de»).
    P.update({"teal": acc, "teal_dark": acc_text, "navy": P["text"], "navy_2": P["text_2"], "muted": P["text_2"],
              "border": P["stroke"], "input": P["control"], "highlight": acc_bg, "select": acc_bg,
              "select_text": P["text"], "button": acc, "button_hover": acc_hover, "button_text": on_acc,
              "alt_row": P["card"], "disabled_bg": P["control_disabled"],
              "disabled_fg": P["text_disabled"], "busy_bg": P["stroke"], "banner_bg": P["warn_bg"],
              "banner_text": P["text"], "side_muted": P["text_3"], "spin_hover": P["subtle_hover"],
              "check_border": P["control_bottom"]})
    return P


LIGHT = make_palette("claro")
DARK = make_palette("oscuro")
PALETTES = {"claro": LIGHT, "oscuro": DARK}
THEMES = {"claro": "Claro", "oscuro": "Oscuro", "sistema": "Según Windows"}

# Paleta ACTIVA (se muta en sitio con apply_theme).
PALETTE: dict[str, str] = dict(LIGHT)


def build_qss(P: dict[str, str]) -> str:
    A = P["arrow"]
    return f"""
* {{ font-family: {FONT}; font-size: 10.5pt; color: {P['text']}; }}
QMainWindow, QWidget#root {{ background: {P['bg']}; }}
QWidget#side {{ background: {P['bg']}; }}
QWidget#content {{ background: {P['layer']}; border-top: 1px solid {P['stroke']}; border-left: 1px solid {P['stroke']};
    border-top-left-radius: 8px; }}
QLabel#brand {{ font-family: {FONT_DISPLAY}; font-size: 13pt; font-weight: 600; }}
QLabel#brandSub {{ color: {P['text_3']}; font-size: 8.5pt; }}
QListWidget#nav {{ background: transparent; border: none; outline: 0; padding: 2px 4px; }}
QListWidget#nav::item {{ color: {P['text']}; padding: 8px 10px; margin: 2px 6px; border-radius: 4px; }}
QListWidget#nav::item:hover {{ background: {P['subtle_hover']}; }}
QListWidget#nav::item:selected {{ background: {P['subtle_hover']}; color: {P['text']}; }}
QWidget#header {{ background: transparent; }}
QLabel#title {{ font-family: {FONT_DISPLAY}; font-size: 20pt; font-weight: 600; }}
QLabel#subtitle {{ font-family: {FONT_DISPLAY}; font-size: 13pt; font-weight: 600; }}
QLabel#caption {{ color: {P['text_2']}; font-size: 9pt; }}
QLabel#muted {{ color: {P['text_2']}; }}
QLabel#metric {{ font-family: {FONT_DISPLAY}; font-size: 22pt; font-weight: 600; }}

QGroupBox {{
    background: {P['card']}; border: 1px solid {P['stroke']}; border-radius: 8px;
    margin-top: 26px; padding: 14px 14px 12px 14px;
}}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 2px; top: 2px; padding: 0;
    font-weight: 600; color: {P['text']}; }}
QFrame#card {{ background: {P['card']}; border: 1px solid {P['stroke']}; border-radius: 8px; }}
QFrame#card:hover[clickable="true"] {{ background: {P['card_hover']}; }}
QFrame#card QLabel {{ background: transparent; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {P['control']}; border: 1px solid {P['stroke']}; border-bottom: 1px solid {P['control_bottom']};
    border-radius: 4px; padding: 5px 10px; min-height: 22px; selection-background-color: {P['accent']};
    selection-color: {P['on_accent']};
}}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ background: {P['control_hover']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{
    background: {P['card']}; border-bottom: 2px solid {P['accent']}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ background: {P['control_disabled']}; color: {P['text_disabled']}; }}
QLineEdit[invalid="true"], QSpinBox[invalid="true"] {{ border: 1px solid {P['error']}; border-bottom: 2px solid {P['error']}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 26px; min-width: 70px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; width: 22px; border: none; background: transparent; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::down-button:hover {{ background: {P['subtle_hover']}; border-radius: 3px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({_RES}/arrow_up{A}.svg); width: 10px; height: 6px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({_RES}/arrow_down{A}.svg); width: 10px; height: 6px; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px; border: none;
    background: transparent; }}
QComboBox::down-arrow {{ image: url({_RES}/arrow_down{A}.svg); width: 10px; height: 6px; }}
QComboBox QAbstractItemView {{ background: {P['card']}; border: 1px solid {P['stroke']}; border-radius: 6px;
    outline: 0; padding: 4px; selection-background-color: {P['subtle_hover']}; selection-color: {P['text']}; }}
QComboBox QLineEdit {{ border: none; padding: 0; background: transparent; min-height: 0; }}

QPushButton {{
    background: {P['control']}; color: {P['text']}; border: 1px solid {P['stroke']};
    border-bottom: 1px solid {P['stroke_strong']}; border-radius: 4px; padding: 6px 14px; min-height: 20px;
}}
QPushButton:hover {{ background: {P['control_hover']}; }}
QPushButton:pressed {{ background: {P['control_pressed']}; color: {P['text_2']}; }}
QPushButton:disabled {{ background: {P['control_disabled']}; color: {P['text_disabled']}; border-color: {P['stroke']}; }}
QPushButton[kind="accent"] {{ background: {P['accent']}; color: {P['on_accent']}; border: 1px solid {P['accent']}; }}
QPushButton[kind="accent"]:hover {{ background: {P['accent_hover']}; border-color: {P['accent_hover']}; }}
QPushButton[kind="accent"]:pressed {{ background: {P['accent_hover']}; color: {P['on_accent']}; }}
QPushButton[kind="accent"]:disabled {{ background: {P['stroke_strong']}; color: {P['card']}; border-color: {P['stroke_strong']}; }}
QPushButton[kind="subtle"], QPushButton[flat="true"] {{ background: transparent; border: 1px solid transparent; }}
QPushButton[kind="subtle"]:hover, QPushButton[flat="true"]:hover {{ background: {P['subtle_hover']}; }}
QPushButton[flat="true"] {{ color: {P['accent_text']}; }}
QPushButton[kind="subtle"]:disabled, QPushButton[flat="true"]:disabled {{ background: transparent; border-color: transparent; }}
QPushButton[danger="true"], QPushButton[kind="danger"] {{ background: {P['danger']}; color: #FFFFFF; border: 1px solid {P['danger']}; }}
QPushButton[danger="true"]:hover, QPushButton[kind="danger"]:hover {{ background: {P['danger_hover']}; }}
QPushButton[danger="true"]:disabled, QPushButton[kind="danger"]:disabled {{ background: {P['control_disabled']};
    color: {P['text_disabled']}; border-color: {P['stroke']}; }}
QPushButton[busy="true"] {{ color: {P['text_2']}; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {P['control_bottom']}; border-radius: 4px;
    background: {P['control']}; }}
QCheckBox::indicator:hover {{ background: {P['control_hover']}; }}
QCheckBox::indicator:checked {{ background: {P['accent']}; border-color: {P['accent']}; image: url({_RES}/{P['check']}); }}
QCheckBox::indicator:disabled {{ background: {P['control_disabled']}; border-color: {P['stroke']}; }}

QTabWidget::pane {{ border: 1px solid {P['stroke']}; border-radius: 8px; background: {P['card']}; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px 9px 14px; margin-right: 2px; border: none;
    border-bottom: 3px solid transparent; color: {P['text_2']}; }}
QTabBar::tab:hover {{ color: {P['text']}; }}
QTabBar::tab:selected {{ color: {P['text']}; font-weight: 600; border-bottom: 3px solid {P['accent']}; }}

QTableWidget, QTableView, QListWidget, QTreeView {{
    background: {P['card']}; alternate-background-color: {P['card']}; border: 1px solid {P['stroke']};
    border-radius: 6px; gridline-color: transparent; outline: 0;
    selection-background-color: {P['accent_bg']}; selection-color: {P['text']};
}}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border-bottom: 1px solid {P['stroke']}; }}
QTableWidget::item:hover, QTableView::item:hover {{ background: {P['control_hover']}; }}
QTableWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected:!active {{
    background: {P['accent_bg']}; color: {P['text']}; }}
QHeaderView {{ background: {P['card']}; border: none; }}
QHeaderView::section {{ background: {P['card']}; color: {P['text_2']}; border: none; border-bottom: 1px solid {P['stroke']};
    padding: 6px 8px; font-size: 9.5pt; font-weight: 600; }}
QTableCornerButton::section {{ background: {P['card']}; border: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle {{ background: {P['scroll']}; border-radius: 3px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: {P['scroll_hover']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QProgressBar {{ border: none; border-radius: 4px; background: {P['stroke']}; text-align: center; min-height: 20px;
    color: {P['text']}; }}
QProgressBar::chunk {{ background: {P['chunk']}; border-radius: 4px; }}
QProgressBar#busy {{ min-height: 3px; max-height: 3px; border-radius: 1px; background: transparent; }}
QProgressBar#busy::chunk {{ background: {P['accent']}; border-radius: 1px; }}
QLabel#bigValue {{ font-family: {FONT_DISPLAY}; font-size: 28pt; font-weight: 600; color: {P['accent_text']}; }}

QPlainTextEdit#console {{ font-family: {FONT_MONO}; font-size: 9pt; background: {P['console_bg']};
    color: {P['console_fg']}; border: 1px solid {P['stroke']}; border-radius: 6px; padding: 6px; }}
QLabel#selection {{ color: {P['text_2']}; font-size: 9.5pt; padding: 2px 2px; }}
QWidget#banner {{ background: {P['warn_bg']}; border: 1px solid {P['stroke']}; border-radius: 6px; }}
QWidget#banner QLabel {{ color: {P['text']}; font-weight: 600; background: transparent; }}

QDialog, QMessageBox, QInputDialog, QFileDialog {{ background: {P['layer']}; }}
QMessageBox QLabel, QInputDialog QLabel, QDialog QLabel {{ color: {P['text']}; background: transparent; }}
QMessageBox QLabel#qt_msgbox_label {{ font-family: {FONT_DISPLAY}; font-size: 12pt; font-weight: 600; min-width: 380px; }}
QMessageBox QPushButton, QDialog QPushButton {{ min-width: 96px; }}
QToolTip {{ background: {P['card']}; color: {P['text']}; border: 1px solid {P['stroke_strong']}; border-radius: 4px;
    padding: 5px 8px; }}
QMenu {{ background: {P['card']}; border: 1px solid {P['stroke']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {P['subtle_hover']}; color: {P['text']}; }}
QSplitter::handle {{ background: transparent; }}
"""


QSS = build_qss(LIGHT)  # compatibilidad: hoja de estilo del tema claro


def system_accent(app) -> str | None:
    try:
        from PySide6.QtGui import QPalette
        c = app.palette().color(QPalette.ColorRole.Accent)
        return c.name() if c.isValid() and c.saturation() > 20 else None
    except Exception:  # noqa: BLE001
        return None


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


_SYSTEM_ACCENT: list[str | None] = []


def apply_theme(app, mode: str) -> str:
    """Aplica el tema en vivo: paleta activa (con el acento de Windows), esquema de Qt y hoja de estilo."""
    from PySide6.QtCore import Qt
    if not _SYSTEM_ACCENT:
        _SYSTEM_ACCENT.append(system_accent(app))  # se lee una vez, antes de forzar el esquema
    name = resolve_theme(mode)
    PALETTE.clear()
    PALETTE.update(make_palette(name, _SYSTEM_ACCENT[0]))
    PALETTE["theme"] = name
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if name == "oscuro" else Qt.ColorScheme.Light)
    app.setStyleSheet(build_qss(PALETTE))
    try:
        from ui import fluent
        fluent.clear_icon_cache()
        fluent.theme_changed.emit()
    except Exception:  # noqa: BLE001 - durante el arranque fluent puede no estar importado
        pass
    return name


# estado -> (icono Fluent, clave de color, clave de fondo). El texto siempre acompaña al color.
STATUS = {
    "conectado": ("●", "ok", "ok_bg"),
    "desconectado": ("○", "muted", "neutral_bg"),
    "conectando": ("◌", "info", "info_bg"),
    "verificado": ("✔", "ok", "ok_bg"),
    "ejecutado": ("◐", "warn", "warn_bg"),
    "error": ("✖", "error", "error_bg"),
    "no ejecutado": ("–", "muted", "neutral_bg"),
    "advertencia": ("▲", "warn", "warn_bg"),
}


class StatusBadge(QLabel):
    """Estado como chip Fluent (símbolo + texto sobre fondo tenue). Nunca impone su ancho."""

    MAX_CHARS = 220

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.key = ""

    def set_status(self, key: str, text: str | None = None) -> None:
        sym, ckey, bkey = STATUS.get(key, ("•", "muted", "neutral_bg"))
        self.key = key
        full = text or key.capitalize()
        shown = full if len(full) <= self.MAX_CHARS else full[: self.MAX_CHARS - 1].rstrip() + "…"
        self.setText(f"{sym}  {shown}")
        self.setToolTip(full if shown != full else "")
        self.setStyleSheet(f"color: {PALETTE[ckey]}; background: {PALETTE[bkey]}; border-radius: 4px; padding: 3px 8px; "
                           "font-weight: 600;")
