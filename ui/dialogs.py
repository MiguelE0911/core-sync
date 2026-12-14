"""Diálogos legibles y en español (sustituyen a QMessageBox.question/information/warning/critical).

Los botones llevan texto propio («Sí», «No», «Borrar»…) porque Qt no trae traducciones cargadas,
y el aspecto lo define el QSS de `ui.theme` (fondo claro y texto oscuro aunque Windows use modo oscuro).
"""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

_ICON = QMessageBox.Icon


def _box(parent: QWidget | None, icon: QMessageBox.Icon, title: str, text: str, detail: str = "") -> QMessageBox:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    if detail:
        box.setInformativeText(detail)
    return box


def _button(box: QMessageBox, label: str, role: QMessageBox.ButtonRole, danger: bool = False) -> QPushButton:
    b = box.addButton(label, role)
    if danger:
        b.setProperty("danger", True)
    return b


def confirm(parent: QWidget | None, title: str, text: str, detail: str = "", accept: str = "Sí",
            reject: str = "No", danger: bool = False) -> bool:
    """Pregunta de sí/no. Con danger=True el botón de aceptar es rojo y el predeterminado es rechazar."""
    box = _box(parent, _ICON.Warning if danger else _ICON.Question, title, text, detail)
    yes = _button(box, accept, QMessageBox.ButtonRole.AcceptRole, danger)
    no = _button(box, reject, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no if danger else yes)
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() is yes


def info(parent: QWidget | None, title: str, text: str, detail: str = "") -> None:
    box = _box(parent, _ICON.Information, title, text, detail)
    box.setDefaultButton(_button(box, "Entendido", QMessageBox.ButtonRole.AcceptRole))
    box.exec()


def warn(parent: QWidget | None, title: str, text: str, detail: str = "") -> None:
    box = _box(parent, _ICON.Warning, title, text, detail)
    box.setDefaultButton(_button(box, "Entendido", QMessageBox.ButtonRole.AcceptRole))
    box.exec()


def error(parent: QWidget | None, title: str, text: str, detail: str = "") -> None:
    box = _box(parent, _ICON.Critical, title, text, detail)
    box.setDefaultButton(_button(box, "Cerrar", QMessageBox.ButtonRole.AcceptRole))
    box.exec()


def choose(parent: QWidget | None, title: str, text: str, options: list[str], cancel: str = "Cancelar",
           detail: str = "", icon: QMessageBox.Icon = _ICON.Question, danger: tuple[int, ...] = ()) -> int:
    """Varias opciones: devuelve el índice elegido o -1 si se cancela."""
    box = _box(parent, icon, title, text, detail)
    buttons = [_button(box, o, QMessageBox.ButtonRole.AcceptRole, i in danger) for i, o in enumerate(options)]
    no = _button(box, cancel, QMessageBox.ButtonRole.RejectRole)
    box.setEscapeButton(no)
    box.exec()
    clicked = box.clickedButton()
    return buttons.index(clicked) if clicked in buttons else -1


def timeout_retry(parent: QWidget | None, operation: str, timeout_s: float, mutating: bool = False) -> bool:
    """Aviso de timeout. Devuelve True si el usuario pide reintentar con el doble de tiempo."""
    detail = (f"BOSGAME puede estar lento u ocupado (por ejemplo, PowerShell tarda en arrancar). "
              f"Si reintentas, se esperará hasta {timeout_s * 2:.0f} s.")
    if mutating:
        detail += ("\n\nEsta operación modifica BOSGAME: puede haberse completado aunque no llegó la respuesta. "
                   "Comprueba el estado antes de repetirla.")
    return confirm(parent, "BOSGAME no respondió a tiempo",
                   f"«{operation}» no terminó en {timeout_s:.0f} s.", detail,
                   accept="Reintentar con más tiempo", reject="Cerrar")
