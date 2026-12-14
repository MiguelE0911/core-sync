"""Créditos y licencias de terceros (pantalla Acerca de y docs/LICENCIAS_TERCEROS.md).

Lista estática para que funcione también dentro del ejecutable empaquetado.
tests/test_credits.py la contrasta con los metadatos de los paquetes instalados.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Credit:
    name: str
    version: str
    license: str
    use: str
    url: str


THIRD_PARTY: tuple[Credit, ...] = (
    Credit("PySide6 (Qt for Python)", "6.8.1", "LGPL-3.0", "Interfaz gráfica", "https://doc.qt.io/qtforpython-6/"),
    Credit("shiboken6", "6.8.1", "LGPL-3.0", "Enlace Python-Qt", "https://doc.qt.io/qtforpython-6/shiboken6/"),
    Credit("pypsrp", "0.9.1", "MIT", "PowerShell Remoting (PSRP) sobre WinRM", "https://github.com/jborean93/pypsrp"),
    Credit("smbprotocol", "1.17.0", "MIT", "Archivos por SMB (smbclient)", "https://github.com/jborean93/smbprotocol"),
    Credit("pyspnego", "0.13.0", "MIT", "Autenticación NTLM/Negotiate", "https://github.com/jborean93/pyspnego"),
    Credit("requests", "2.34.2", "Apache-2.0", "Transporte HTTP de WinRM", "https://requests.readthedocs.io/"),
    Credit("urllib3", "2.8.0", "MIT", "Dependencia de requests", "https://urllib3.readthedocs.io/"),
    Credit("idna", "3.22", "BSD-3-Clause", "Dependencia de requests", "https://github.com/kjd/idna"),
    Credit("certifi", "2026.11.20", "MPL-2.0", "Dependencia de requests", "https://github.com/certifi/python-certifi"),
    Credit("charset-normalizer", "3.5.3", "MIT", "Dependencia de requests", "https://github.com/jawah/charset_normalizer"),
    Credit("paramiko", "3.5.0", "LGPL-2.1", "SSH y SFTP (mecanismo alternativo)", "https://www.paramiko.org/"),
    Credit("cryptography", "50.0.2", "Apache-2.0 o BSD-3-Clause", "Criptografía de NTLM, SMB y SSH", "https://cryptography.io/"),
    Credit("bcrypt", "5.0.0", "Apache-2.0", "Dependencia de paramiko", "https://github.com/pyca/bcrypt"),
    Credit("PyNaCl", "1.6.2", "Apache-2.0", "Dependencia de paramiko", "https://github.com/pyca/pynacl"),
    Credit("cffi", "2.1.1", "MIT-0", "Dependencia de cryptography", "https://cffi.readthedocs.io/"),
    Credit("pycparser", "3.12", "BSD-3-Clause", "Dependencia de cffi", "https://github.com/eliben/pycparser"),
    Credit("keyring", "25.5.0", "MIT", "Administrador de credenciales de Windows", "https://github.com/jaraco/keyring"),
    Credit("pywin32-ctypes", "0.2.3", "BSD-3-Clause", "Backend de keyring en Windows", "https://github.com/enthought/pywin32-ctypes"),
    Credit("jaraco.classes / context / functools", "3.4.0 / 6.1.2 / 4.6.0", "MIT", "Dependencias de keyring", "https://github.com/jaraco"),
    Credit("more-itertools", "11.2.1", "MIT", "Dependencia de keyring", "https://github.com/more-itertools/more-itertools"),
    Credit("pydantic", "2.10.3", "MIT", "Validación de la configuración", "https://docs.pydantic.dev/"),
    Credit("pydantic-core", "2.27.1", "MIT", "Dependencia de pydantic", "https://github.com/pydantic/pydantic-core"),
    Credit("annotated-types", "0.8.0", "MIT", "Dependencia de pydantic", "https://github.com/annotated-types/annotated-types"),
    Credit("typing-extensions", "4.16.0", "PSF-2.0", "Dependencia de pydantic", "https://github.com/python/typing_extensions"),
    Credit("Python", "3.11", "PSF-2.0", "Intérprete incluido en el ejecutable", "https://www.python.org/"),
    Credit("PyInstaller", "6.11.1", "GPL-2.0 con excepción de bootloader", "Empaquetado (no impone licencia al programa)",
           "https://pyinstaller.org/"),
)

# (nombre de distribución, versión, palabra que debe aparecer en la licencia declarada)
VERIFY: tuple[tuple[str, str, str], ...] = (
    ("PySide6", "6.8.1", "LGPL"), ("shiboken6", "6.8.1", "LGPL"), ("paramiko", "3.5.0", "LGPL"),
    ("cryptography", "50.0.2", "Apache"), ("bcrypt", "5.0.0", "Apache"), ("PyNaCl", "1.6.2", "Apache"),
    ("cffi", "2.1.1", "MIT"), ("pycparser", "3.12", "BSD"), ("keyring", "25.5.0", "MIT"),
    ("pywin32-ctypes", "0.2.3", "BSD"), ("jaraco.classes", "3.4.0", "MIT"), ("jaraco.context", "6.1.2", "MIT"),
    ("jaraco.functools", "4.6.0", "MIT"), ("more-itertools", "11.2.1", "MIT"), ("pydantic", "2.10.3", "MIT"),
    ("pydantic_core", "2.27.1", "MIT"), ("annotated-types", "0.8.0", "MIT"), ("typing_extensions", "4.16.0", "PSF"),
)

OWN_ASSETS = (
    "Logo, icono e iconos de navegación: diseño propio de CoreSync (SVG en resources/).",
    "Tipografía: Segoe UI, fuente del sistema Windows; no se redistribuye ningún archivo de fuente.",
)
