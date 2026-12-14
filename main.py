"""Punto de entrada de CoreSync.

`CoreSync.exe --smoke-test <archivo.json>` construye la interfaz completa sin
mostrarla, comprueba recursos y dependencias críticas (keyring, paramiko,
SVG) y escribe el resultado en el JSON. Sirve para validar el ejecutable
empaquetado sin intervención manual.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app import APP_NAME, APP_VERSION
from app.config import AppConfig, ConfigError
from app.session import Session
from ui import dialogs
from ui.main_window import RESOURCES, MainWindow, app_icon
from ui.theme import QSS, apply_theme


def smoke_test(app: QApplication, out: Path) -> int:
    import keyring
    import paramiko

    result: dict = {"app": APP_NAME, "version": APP_VERSION, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        win = MainWindow(Session(AppConfig()))
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        win.show()
        app.processEvents()
        result["pages"] = [win.nav.item(i).text() for i in range(win.nav.count())]
        result["nav_icons"] = all(not win.nav.item(i).icon().isNull() for i in range(win.nav.count()))
        result["resources"] = sorted(p.name for p in RESOURCES.rglob("*") if p.is_file())
        result["keyring_backend"] = type(keyring.get_keyring()).__name__
        result["paramiko"] = paramiko.__version__
        win.close()
        result["ok"] = result["nav_icons"] and "fail" not in result["keyring_backend"].lower()
    except Exception as e:  # el informe debe existir aunque falle
        result.update(ok=False, error=f"{type(e).__name__}: {e}")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.get("ok") else 1


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(app_icon())
    # Estilo y esquema claro fijos: con el modo oscuro de Windows, el texto oscuro del QSS quedaba
    # sobre fondos oscuros en los diálogos.
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyleSheet(QSS)
    if len(sys.argv) >= 3 and sys.argv[1] == "--smoke-test":
        return smoke_test(app, Path(sys.argv[2]))
    try:
        config = AppConfig.load()
    except ConfigError as e:
        dialogs.warn(None, APP_NAME, "No se pudo leer la configuración.", f"{e}\n\nSe usará una configuración nueva.")
        config = AppConfig()
    apply_theme(app, config.ui.theme)
    session = Session(config)
    win = MainWindow(session)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
