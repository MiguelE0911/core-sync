"""Punto de entrada de CoreSync.

`CoreSync.exe --smoke-test <archivo.json>` construye la interfaz completa sin
mostrarla, comprueba recursos y dependencias críticas (keyring, paramiko,
SVG) y escribe el resultado en el JSON. Sirve para validar el ejecutable
empaquetado sin intervención manual.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QSplashScreen

from app import APP_NAME, APP_VERSION
from app.config import AppConfig, ConfigError
from app.session import Session
from ui import dialogs
from ui.main_window import RESOURCES, MainWindow, app_icon
from ui.theme import apply_theme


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
    apply_theme(app, "claro")
    if len(sys.argv) >= 3 and sys.argv[1] == "--smoke-test":
        return smoke_test(app, Path(sys.argv[2]))
    try:
        config = AppConfig.load()
    except ConfigError as e:
        dialogs.warn(None, APP_NAME, "No se pudo leer la configuración.", f"{e}\n\nSe usará una configuración nueva.")
        config = AppConfig()
    theme = apply_theme(app, config.ui.theme)
    splash = make_splash(theme == "oscuro")
    splash.show(); app.processEvents()
    t0 = time.monotonic()
    session = Session(config)
    win = MainWindow(session)
    while time.monotonic() - t0 < 0.6:  # que el logo se vea, sin retrasar más de lo necesario
        app.processEvents(); time.sleep(0.02)
    win.show()
    splash.finish(win)
    return app.exec()


def make_splash(dark: bool) -> QSplashScreen:
    """Pantalla de inicio: logo, nombre, versión y «Preparando…» sobre una tarjeta Fluent."""
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtCore import QRectF
    w, h, dpr = 460, 280, 2.0
    pm = QPixmap(int(w * dpr), int(h * dpr)); pm.setDevicePixelRatio(dpr)
    pm.fill(QColor("#202020" if dark else "#F9F9F9"))
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(str(RESOURCES / "icon.svg")).render(p, QRectF(w / 2 - 36, 54, 72, 72))
    fg, sub = ("#FFFFFF", "#C8C8C8") if dark else ("#1A1A1A", "#5F5F5F")
    f = QFont(); f.setFamilies(["Segoe UI Variable Display", "Segoe UI"]); f.setPixelSize(30); f.setWeight(QFont.Weight.DemiBold)
    p.setFont(f); p.setPen(QColor(fg))
    p.drawText(QRectF(0, 140, w, 40), int(Qt.AlignmentFlag.AlignCenter), APP_NAME)
    f.setPixelSize(13); f.setWeight(QFont.Weight.Normal); p.setFont(f); p.setPen(QColor(sub))
    p.drawText(QRectF(0, 182, w, 22), int(Qt.AlignmentFlag.AlignCenter), f"Administración remota de BOSGAME · v{APP_VERSION}")
    p.drawText(QRectF(0, 232, w, 22), int(Qt.AlignmentFlag.AlignCenter), "Preparando…")
    p.end()
    s = QSplashScreen(pm)
    s.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    return s


if __name__ == "__main__":
    sys.exit(main())
