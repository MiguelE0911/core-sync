"""Sección 'Acerca de': identidad, autor, versión, propósito, compatibilidad, créditos y licencias."""
from __future__ import annotations

import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QScrollArea, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from app import APP_AUTHOR, APP_DESCRIPTION, APP_NAME, APP_TAGLINE, APP_VERSION
from app.config import AppConfig, app_data_dir
from app.credits import OWN_ASSETS, THIRD_PARTY
from ui.theme import PALETTE, STATUS
from ui.widgets import make_table

RESOURCES = Path(__file__).resolve().parent.parent / "resources"
TESTED_CLIENT = "Windows 11 Home Single Language (compilación 26300), 64 bits"

STATUS_MEANING = {
    "conectado": "Sesión remota activa con BOSGAME (PSRP o SSH)",
    "desconectado": "Sin sesión remota",
    "conectando": "Operación en curso",
    "verificado": "Ejecutada y comprobada en el estado real",
    "ejecutado": "Ejecutada, comprobación no concluyente",
    "error": "No se pudo realizar; el mensaje indica cómo resolverlo",
    "advertencia": "Requiere atención (p. ej. cancelada o pendiente)",
    "no ejecutado": "Aún no se ha realizado",
}


def _label(text: str, *, muted: bool = False, rich: bool = False) -> QLabel:
    l = QLabel(text)
    l.setWordWrap(True)
    l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if rich:
        l.setTextFormat(Qt.TextFormat.RichText)
        l.setOpenExternalLinks(True)
    if muted:
        l.setObjectName("muted")
    return l


class AboutPage(QWidget):
    def __init__(self):
        super().__init__()
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setSpacing(12)

        # Cabecera con el logo
        logo = QSvgWidget(str(RESOURCES / "logo.svg"))
        logo.setFixedSize(320, 72)
        head = QHBoxLayout(); head.addWidget(logo); head.addStretch()
        version = _label(f"Versión {APP_VERSION}", muted=True)
        head.addWidget(version, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)
        lay.addWidget(_label(f"<b>{APP_TAGLINE}.</b> {APP_DESCRIPTION}", rich=True))

        # Producto
        g_prod = QGroupBox("Producto")
        f = QFormLayout(g_prod); f.setVerticalSpacing(8)
        f.addRow("Autor", _label(APP_AUTHOR))
        f.addRow("Versión", _label(APP_VERSION))
        f.addRow("Propósito", _label("Ejecutar y demostrar las 25 acciones de administración remota del laboratorio "
                                     "sobre BOSGAME, diferenciando la operación ejecutada de la comprobada y "
                                     "guardando historial, evidencias e informe en el propio equipo."))
        f.addRow("Cliente", _label(f"Windows 10/11 de 64 bits. Probado en {TESTED_CLIENT}."))
        f.addRow("Equipo remoto", _label("Windows con WinRM (PSRP) y SMB, o con OpenSSH Server; Windows PowerShell 5.1. Funciona con una cuenta "
                                                "estándar (sin administrador)."))
        f.addRow("Mecanismo", _label("Por defecto PSRP sobre WinRM (TCP 5985, NTLM/Negotiate con mensajes cifrados) para comandos y SMB "
                                             "(TCP 445) para archivos. Alternativa: SSH + SFTP."))
        f.addRow("Esta ejecución", _label(f"Python {platform.python_version()} · "
                                          f"{'ejecutable empaquetado' if getattr(sys, 'frozen', False) else 'código fuente'}"
                                          f" · {platform.platform()}", muted=True))
        f.addRow("Datos", _label(f"Configuración: {AppConfig.path()}<br>Credenciales: Administrador de credenciales de "
                                 f"Windows<br>Datos de la aplicación: {app_data_dir()}", rich=True, muted=True))

        # Identidad visual
        g_id = QGroupBox("Identidad visual")
        il = QVBoxLayout(g_id)
        swatches = QGridLayout(); swatches.setHorizontalSpacing(10)
        names = [("accent", "Acento de Windows · acciones"), ("accent_text", "Acento para texto"),
                 ("bg", "Fondo tipo Mica"), ("card", "Tarjetas"), ("ok", "Verificado"), ("warn", "Advertencia"),
                 ("error", "Error"), ("text_2", "Texto secundario")]
        for i, (key, desc) in enumerate(names):
            chip = QLabel(); chip.setFixedSize(28, 28)
            chip.setStyleSheet(f"background: {PALETTE[key]}; border: 1px solid {PALETTE['border']}; border-radius: 6px;")
            swatches.addWidget(chip, i // 4, (i % 4) * 2)
            swatches.addWidget(_label(f"{desc}<br><span style='color:{PALETTE['muted']}'>{PALETTE[key]}</span>", rich=True),
                               i // 4, (i % 4) * 2 + 1)
        il.addLayout(swatches)
        il.addWidget(_label("Estilo Fluent de Windows 11: el acento sale de la configuración de Windows (ajustado "
                            "para un contraste mínimo de 4.5:1) y hay tema claro, oscuro o según Windows. Tipografía "
                            "Segoe UI Variable para la interfaz y Cascadia Mono/Consolas para instrucciones y salidas; "
                            "iconos Segoe Fluent Icons. Los estados combinan siempre símbolo, texto y color:",
                            muted=True))
        legend = QGridLayout(); legend.setHorizontalSpacing(14)
        for i, (key, meaning) in enumerate(STATUS_MEANING.items()):
            sym, ckey, _bg = STATUS[key]
            color = PALETTE[ckey]
            legend.addWidget(_label(f"<span style='color:{color}; font-weight:600'>{sym} {key.capitalize()}</span>",
                                    rich=True), i // 2, (i % 2) * 2)
            legend.addWidget(_label(meaning, muted=True), i // 2, (i % 2) * 2 + 1)
        il.addLayout(legend)

        # Créditos
        g_cred = QGroupBox("Créditos y licencias de terceros")
        cl = QVBoxLayout(g_cred)
        table = make_table(["Componente", "Versión", "Licencia", "Uso en CoreSync", "Sitio"])
        table.setRowCount(len(THIRD_PARTY))
        for r, c in enumerate(THIRD_PARTY):
            for col, text in enumerate([c.name, c.version, c.license, c.use, c.url]):
                table.setItem(r, col, QTableWidgetItem(text))
        table.resizeColumnsToContents()
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table.setMinimumHeight(table.verticalHeader().defaultSectionSize() * (len(THIRD_PARTY) + 1) + 8)
        cl.addWidget(table)
        cl.addWidget(_label("PySide6/Qt y paramiko se usan sin modificar bajo LGPL. El código fuente de CoreSync "
                            "está disponible y se puede ejecutar con otras versiones de esas bibliotecas "
                            "(<code>python main.py</code>), lo que permite sustituirlas. Detalle en "
                            "docs/LICENCIAS_TERCEROS.md.", rich=True, muted=True))
        for line in OWN_ASSETS:
            cl.addWidget(_label("• " + line, muted=True))

        lay.addWidget(g_prod)
        lay.addWidget(g_id)
        lay.addWidget(g_cred)
        lay.addStretch()

        scroll = QScrollArea(); scroll.setObjectName("formScroll"); scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        QVBoxLayout(self).addWidget(scroll)
