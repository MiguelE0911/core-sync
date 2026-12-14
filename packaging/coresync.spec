# -*- mode: python ; coding: utf-8 -*-
# Especificación de PyInstaller para CoreSync (un solo .exe, sin consola).
# No ejecutar directamente: usar  .venv\Scripts\python tools\build.py
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VERSION_FILE = os.path.join(ROOT, "build", "version_info.txt")  # lo genera tools/build.py

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "resources"), "resources")],
    hiddenimports=["keyring.backends.Windows", "pypsrp.powershell", "pypsrp.wsman", "smbclient", "smbprotocol", "spnego", "spnego._ntlm", "spnego._negotiate", "spnego._sspi"],
    excludes=["tkinter", "unittest", "pytest", "PyInstaller",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtMultimedia", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CoreSync",
    console=False,
    icon=os.path.join(ROOT, "resources", "app.ico"),
    version=VERSION_FILE,
    upx=False,
    runtime_tmpdir=None,
)
