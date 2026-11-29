# Licencias de terceros — CoreSync

Generado a partir de `app/credits.py` (la misma lista que muestra «Acerca de»); `tests/test_credits.py` la contrasta con los metadatos de los paquetes instalados.

| Componente | Versión | Licencia | Uso en CoreSync | Sitio |
|---|---|---|---|---|
| PySide6 (Qt for Python) | 6.8.1 | LGPL-3.0 | Interfaz gráfica | https://doc.qt.io/qtforpython-6/ |
| shiboken6 | 6.8.1 | LGPL-3.0 | Enlace Python-Qt | https://doc.qt.io/qtforpython-6/shiboken6/ |
| paramiko | 3.5.0 | LGPL-2.1 | SSH y SFTP | https://www.paramiko.org/ |
| cryptography | 50.0.2 | Apache-2.0 o BSD-3-Clause | Criptografía de SSH | https://cryptography.io/ |
| bcrypt | 5.0.0 | Apache-2.0 | Dependencia de paramiko | https://github.com/pyca/bcrypt |
| PyNaCl | 1.6.2 | Apache-2.0 | Dependencia de paramiko | https://github.com/pyca/pynacl |
| cffi | 2.1.1 | MIT-0 | Dependencia de cryptography | https://cffi.readthedocs.io/ |
| pycparser | 3.12 | BSD-3-Clause | Dependencia de cffi | https://github.com/eliben/pycparser |
| keyring | 25.5.0 | MIT | Administrador de credenciales de Windows | https://github.com/jaraco/keyring |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause | Backend de keyring en Windows | https://github.com/enthought/pywin32-ctypes |
| jaraco.classes / context / functools | 3.4.0 / 6.1.2 / 4.6.0 | MIT | Dependencias de keyring | https://github.com/jaraco |
| more-itertools | 11.2.1 | MIT | Dependencia de keyring | https://github.com/more-itertools/more-itertools |
| pydantic | 2.10.3 | MIT | Validación de la configuración | https://docs.pydantic.dev/ |
| pydantic-core | 2.27.1 | MIT | Dependencia de pydantic | https://github.com/pydantic/pydantic-core |
| annotated-types | 0.8.0 | MIT | Dependencia de pydantic | https://github.com/annotated-types/annotated-types |
| typing-extensions | 4.16.0 | PSF-2.0 | Dependencia de pydantic | https://github.com/python/typing_extensions |
| Python | 3.11 | PSF-2.0 | Intérprete incluido en el ejecutable | https://www.python.org/ |
| PyInstaller | 6.11.1 | GPL-2.0 con excepción de bootloader | Empaquetado (no impone licencia al programa) | https://pyinstaller.org/ |

## Notas

- **LGPL (PySide6/Qt, shiboken6, paramiko)**: se usan sin modificar. El código fuente de CoreSync es público y la aplicación puede ejecutarse desde él (`python main.py`) con otras versiones de estas bibliotecas, lo que permite sustituirlas. El ejecutable de un solo archivo las incluye tal cual las publica cada proyecto.
- **PyInstaller** se usa solo para empaquetar; su excepción de bootloader permite distribuir el ejecutable bajo cualquier licencia.
- Los textos completos de cada licencia se encuentran en los sitios indicados y en los metadatos de cada paquete (`pip show -f <paquete>`).

## Recursos propios

- Logo, icono e iconos de navegación: diseño propio de CoreSync (SVG en resources/).
- Tipografía: Segoe UI, fuente del sistema Windows; no se redistribuye ningún archivo de fuente.
