# Registro del uso de inteligencia artificial

> El enunciado pide: «Si utiliza IA, documentar sus aportes, verificar el código y poder explicarlo y modificarlo durante la defensa, conforme a las normas del curso». Este registro resume en qué se usó la IA, qué se comprobó y qué decisiones fueron propias.

## 1. Herramientas utilizadas
| Herramienta | Versión / modelo | Para qué se usó | Periodo |
|---|---|---|---|
| Claude Code (asistente de programación en terminal) | Claude Opus | Implementación de las fases, corrección de errores, mejoras de interfaz y experiencia de uso, y adaptación a la red Ethernet del semestral (PSRP + SMB) | Todo el desarrollo, hasta diciembre de 2026 |

## 2. Aportes por fase
El uso de la IA se concentró en cuatro tipos de trabajo: **implementación de fases**, **arreglo de errores**, **mejoras de UI/UX** y **adaptación a la red Ethernet del semestral**.

| Fase | Qué se pidió a la herramienta | Qué produjo | Qué se aceptó, modificó o descartó y por qué |
|---|---|---|---|
| 0 · Plan | Organizar el enunciado en fases y módulos | `docs/PLAN.md` con la arquitectura por capas (`remote`, `ops`, `ui`, `records`) | Se aceptó como guía. El orden de las fases lo ajusté según lo que necesitaba probar primero |
| 1 · Base (1–4) | Configuración, identificación, conexión y carpeta personal | Configuración validada, contraseña fuera del archivo, conexión con verificación de huella y carpeta idempotente | Se aceptó tras probar IP inválida, campos vacíos, credenciales incorrectas y repetir la preparación sin perder datos |
| 2 · Monitoreo (5–9) | Consultas de sistema, CPU, RAM, discos y procesos | Consultas remotas y carga de CPU de prueba | Se aceptó después de contrastar con `systeminfo`, el Administrador de tareas y «Este equipo» |
| 3 · Red y servicios (10–14; la 15 se eliminó del semestral) | Red, conectividad, puertos y servicios | Lectura de interfaces, pruebas ICMP y TCP, examen de puertos y gestión del servicio autorizado | Se aceptó. La acción 15 quedó oculta (con el código conservado) cuando el profesor la retiró |
| 4 · Archivos y mantenimiento (16–23, 25) | Explorador, transferencias, copias, respaldos, limpieza y ruta revelada | Transferencias con progreso y hash, respaldos con manifiesto, restauración verificada y limpieza solo en Temporales | Se aceptó tras pruebas de corte de red, archivo vacío, nombre existente y respaldo dañado |
| 5 · Historial e informe (24) | Registro, sincronización e informe | `actividad.csv` con sincronización sin duplicados e informe HTML | Se aceptó tras comprobar que no se duplican filas y que no aparece ninguna contraseña |
| 6 · Identidad y entrega | Logo, «Acerca de», ejecutable y documentación | Identidad visual, ejecutable con autoprueba, manual y ficha | Revisé y corregí los textos de la documentación |
| 7–9 · Pruebas en VM y pulido | **Arreglo de errores** encontrados al probar contra una VM Windows | Correcciones de transporte de comandos, tiempos de espera, reconexión, ruta revelada, respaldos y «Devolver al origen» | Cada corrección se repitió contra la VM antes de aceptarla. Algunas propuestas fallaron y se rehicieron (ver sección 6) |
| 10 · Rediseño de la interfaz (Fluent) | **Mejoras de UI/UX**: estilo Windows 11, panel tipo dashboard, avisos, historial con detalle, tema claro y oscuro | Nueva interfaz, notificaciones, validación en línea y textos profesionales («Operador») | Elegí el estilo y las prioridades. Pedí no tocar la capa de conexión, y se comprobó que quedó idéntica |
| 11 · PSRP (WinRM) + SMB, cuenta estándar, «Cerrar turno» | **Adaptación a la red Ethernet** del semestral según el manual definitivo del profesor | Conexión por PSRP y SMB, alternativas sin WMI para una cuenta sin administrador, puertos autorizados, asistente «Cerrar turno» y script para que la VM imite a BOSGAME-SRV | Se aceptó tras recorrer las 24 acciones contra la VM en una red con IP fija por cable directo (192.168.10.0/24, sin puerta de enlace) |

## 3. Verificación realizada
- **Pruebas automáticas:** `.venv\Scripts\python -m pytest -q`, con 185 pruebas aprobadas (14 de diciembre de 2026).
- **Pruebas manuales contra la VM**, configurada como BOSGAME-SRV:
  - Las 24 acciones y los casos de aceptación, registrados en `docs/MATRIZ_24_ACCIONES.md`.
  - El ensayo de la red del examen: cable directo entre el cliente (192.168.10.102) y la VM (192.168.10.223) con los puertos 445, 5985 y 18080 accesibles.
- **Revisión personal:**
  - Recorrí la aplicación con la ventana real y anoté fallos de funcionamiento, estética y experiencia de uso.
  - Cada fallo se corrigió y se volvió a probar.
  - Revisé que no haya credenciales en el código, la documentación ni el historial.

## 4. Partes que puedo explicar y modificar en la defensa
| Tema | Archivo(s) | Explicación breve |
|---|---|---|
| Conexión PSRP sobre WinRM y archivos por SMB (canales, plazos, traducción de rutas) | `remote/psrp_backend.py` | Los comandos viajan por PowerShell remoto en el puerto 5985 y los archivos por SMB en el 445. Hay varios canales para que una operación larga no bloquee a las demás. Las rutas `C:\Laboratorio\...` se traducen a `\\IP\Laboratorio\...` |
| Ejecución remota segura (plantillas, `ps_str`, envoltorio JSON) | `remote/ps.py` | Los datos del usuario se insertan como texto entre comillas simples escapadas, nunca como código. Cada script devuelve un JSON con `ok`, `data` o `error` |
| Alternativas sin WMI para una cuenta estándar | `remote/ps.py` (`PS_NOWMI_FN`), `ops/monitor.py`, `ops/network.py`, `ops/services.py` | La cuenta Semestral no puede usar WMI por red. Si WMI se niega, se usan el registro, .NET, llamadas nativas y `sc.exe`, y se recuerda el rechazo para no esperar cada vez |
| Validación de rutas en dos capas | `core/paths.py`, `remote/ps.py` (`Resolve-Inside`) | La ruta se valida en el cliente y otra vez en el servidor. Se bloquean `..`, las rutas absolutas fuera de la carpeta y los enlaces |
| Servicio autorizado y cierre de turno | `ops/services.py`, `ops/shift.py` | Solo se administra el servicio configurado (nunca WinRM ni LanmanServer). «Cerrar turno» deja SemestralTCP en marcha, comprueba el puerto 18080, guarda el informe y cierra las conexiones |
| Transferencias, integridad y cancelación | `core/transfer.py`, `ops/files.py` | Se copia por bloques con progreso y se compara el SHA-256 de origen y destino. Si se corta, el parcial se elimina y queda como incompleto |
| Respaldo con manifiesto y restauración verificada | `ops/backup.py` | El zip lleva un manifiesto con el hash de cada archivo. Al restaurar en `Restaurados` se comprueba contra ese manifiesto, y «Devolver al origen» solo copia lo que falta |
| Sincronización idempotente del historial | `ops/history.py` | Cada fila tiene un identificador único y solo se suben las que BOSGAME no tiene, así que repetir la sincronización no duplica nada |

## 5. Decisiones propias
- Usar **PSRP + SMB por defecto** y dejar **SSH como alternativa** en «Avanzado», para seguir probando si WinRM no está disponible.
- **Ocultar la acción 15** en lugar de borrarla, por si se reactiva.
- Añadir el asistente **«Cerrar turno»** para cumplir el cierre que pide el manual sin olvidar pasos.
- Usar el término **«Operador»** en vez de «estudiante» y quitar las referencias al docente, para que la aplicación se presente como un producto profesional.
- Elegir el **estilo Windows 11 (Fluent)** con tema claro y oscuro.
- Leer los listados por SMB o SFTP en vez de PowerShell, por velocidad.
- Mantener las 24 acciones del enunciado sin añadir funciones extra de tráfico de red.
- Probar contra una **VM Windows** dentro de una laptop con Linux Mint, porque la mini PC no estaba disponible, y después ensayar la red del examen con **cable directo e IP fija**.

## 6. Limitaciones y riesgos detectados
Errores o sugerencias incorrectas de la herramienta que hubo que corregir:
- **Envío de scripts por la entrada estándar:** se colgaba con scripts de 4 KB o más en el servidor SSH de Windows. Se cambió a subir el script como archivo y ejecutarlo.
- **Un único canal de archivos compartido entre hilos:** se corrompía al pulsar «Detener carga» durante una carga de CPU. Se separó un canal propio con candado.
- **El botón «Listar» de la ruta revelada no hacía nada:** recibía un valor de más desde la interfaz. Se corrigió y se añadieron pruebas que pulsan los botones reales.
- **Un comando para detener la carga a mano fallaba por SSH:** `cmd.exe` interpretaba la tubería. Se reemplazó por un comando codificado y se verificó en la VM.
- **Consultas basadas en WMI:** fallaban con la cuenta sin administrador. Se añadieron alternativas sin WMI.
- **Pruebas que no detectaban fallos reales:** algunas propuestas pasaban las pruebas locales pero fallaban en la VM. Por eso cada cambio se validó también contra la VM antes de aceptarlo.
- **Seguridad:** la contraseña del laboratorio nunca se escribió en el código, la documentación, el historial ni las capturas. Durante las pruebas solo se usó en variables de entorno.
