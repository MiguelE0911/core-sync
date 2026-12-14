<img src="resources/logo.svg" alt="CoreSync" width="320">

**Administración remota verificable.** Aplicación de escritorio para monitorear y administrar de forma remota el mini PC **BOSGAME** (Windows) por red local, con evidencias verificables de cada operación. Versión 1.0.0 · Autor: Miguel Aparicio.

![Panel principal](docs/capturas/01_panel.png)

- Cliente: Python 3.11 + PySide6, en Windows 10/11.
- Mecanismo remoto: **PSRP sobre WinRM** (TCP 5985, NTLM/Negotiate con mensajes cifrados, biblioteca `pypsrp`) para los comandos y **SMB** (TCP 445, `smbprotocol`) para los archivos. Funciona con una **cuenta estándar** (sin administrador ni WMI). Alternativa: OpenSSH Server con SFTP.
- Configuración en `%APPDATA%\CoreSync\config.json`. La contraseña se guarda solo en el Administrador de credenciales de Windows.

## Documentación
| Documento | Contenido |
|---|---|
| [Manual](docs/MANUAL.md) | Requisitos, instalación, conexión, funciones, capturas y solución de problemas |
| [Ficha del producto](docs/FICHA_PRODUCTO.md) | Público objetivo, beneficios y limitaciones reales |
| [Matriz de las 24 acciones](docs/MATRIZ_24_ACCIONES.md) | Precondición, entrada, resultado esperado/obtenido, evidencia, estado y casos de aceptación |
| [Licencias de terceros](docs/LICENCIAS_TERCEROS.md) | Componentes, versiones y licencias |
| [Uso de IA](docs/USO_IA.md) | Plantilla del registro exigido por el enunciado |
| [Plan](docs/PLAN.md) | Arquitectura y mapeo de las acciones (la 15 se eliminó del semestral) |
| [Banco de pruebas](docs/PRUEBAS_LAB.md) | VM Windows configurada como BOSGAME-SRV (WinRM, SMB, cuenta estándar, SemestralTCP) |

## Ejecutable para Windows
```powershell
.venv\Scripts\python tools\build.py
```
Ejecuta las pruebas, genera el icono, empaqueta con PyInstaller en un solo archivo, autoprueba el ejecutable empaquetado y deja `dist\CoreSync-1.0.0-win64.exe` junto con su `.sha256`. `tools\capturas.py` regenera las capturas ilustrativas del manual.

## Ejecutar en desarrollo
```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python main.py
```

## Pruebas
```powershell
.venv\Scripts\python -m pytest -q
```
Las pruebas de plantillas PowerShell se ejecutan con el `powershell.exe` local mediante un backend de prueba (`tests/conftest.py`). La aplicación nunca usa ese backend.

## Equipo remoto (BOSGAME-SRV)
CoreSync no requiere preparar nada en el cliente. En el equipo remoto deben estar activos WinRM (5985) y el uso compartido de archivos (445), con una cuenta autorizada para PowerShell remoto y el recurso de la carpeta base (p. ej. `Laboratorio` → `C:\Laboratorio`).

Para ensayar con una máquina virtual que imite a BOSGAME-SRV (cuenta estándar, recursos `Laboratorio` y `EvaluacionSemestral`, servicio `SemestralTCP` en 18080), ejecuta como administrador en la VM:
```powershell
.\docs\practica\preparar_bosgame_srv.ps1 -Clave (Read-Host "Contraseña de la cuenta de práctica")
```
La contraseña se pide al ejecutar y no se guarda en ningún archivo. Ver [Banco de pruebas](docs/PRUEBAS_LAB.md).

## Estado
- [x] Fase 1: acciones 1–4 (configuración, identificación, conexión/desconexión, carpeta personal)
- [x] Fase 2: monitoreo (5–9)
- [x] Fase 3: red, servicios y puerto de práctica (10–15; la 15 se eliminó después del semestral)
- [x] Fase 4: archivos, respaldos y ruta revelada (16–23, 25)
- [x] Fase 5: historial sincronizado e informe (24)
- [x] Fase 6: identidad final, ejecutable y documentación
- [x] Fases 7–10: pruebas en VM, pulido, rediseño Fluent y textos de producto
- [x] Fase 11: PSRP (WinRM) + SMB para BOSGAME-SRV, cuenta estándar sin WMI, 24 acciones y «Cerrar turno»
