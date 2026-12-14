# Manual de usuario — CoreSync 1.0.0

CoreSync es una aplicación de escritorio para Windows que monitorea, administra y mantiene de forma remota el mini PC **BOSGAME** por la red local. Cada operación se ejecuta realmente en BOSGAME, se comprueba su estado posterior y queda registrada con evidencias en el propio equipo.

Autor: Miguel Aparicio · Versión 1.0.0

> Las capturas de este manual son ilustrativas: se generaron con `tools/capturas.py` ejecutando las operaciones reales contra un equipo de prueba. Las capturas de la evaluación deben tomarse contra BOSGAME.

---

## 1. Requisitos

| Elemento | Requisito |
|---|---|
| Cliente | Windows 10 u 11 de 64 bits con puerto Ethernet (o adaptador USB–Ethernet). Probado en Windows 11 Home Single Language (compilación 26300). No necesita Internet ni instalar nada más: el ejecutable incluye todas las bibliotecas. |
| Equipo remoto | BOSGAME-SRV con Windows, **WinRM** (PowerShell Remoting, TCP 5985) y **uso compartido de archivos SMB** (TCP 445). Alternativa: OpenSSH Server (TCP 22). |
| Cuenta remota | Una cuenta **estándar** basta (p. ej. `BOSGAME-SRV\Semestral`): CoreSync no pide ni usa privilegios de administrador. Para la acción 14 la cuenta debe tener permiso sobre el servicio autorizado (p. ej. SemestralTCP). |
| Red | Cliente y BOSGAME en la misma LAN. Puertos 445, 5985 y el del servicio autorizado (p. ej. 18080) permitidos en BOSGAME. |
| Internet | No es necesario. |

### Configuración IPv4 del cliente (laboratorio sin puerta de enlace)
Configuración → Red e Internet → Ethernet → Asignación de IP → Editar → Manual (o `ncpa.cpl` → Ethernet → Propiedades → IPv4):

| Campo | Valor |
|---|---|
| IP | La dirección individual asignada (p. ej. 192.168.10.1xx) |
| Máscara / prefijo | 255.255.255.0 / 24 |
| Puerta de enlace y DNS | Vacíos |
| Otros adaptadores | Deshabilitados (solo el Ethernet conectado al switch) |

Comprobación previa desde PowerShell del cliente:
```powershell
ipconfig
Test-Connection <IP de BOSGAME> -Count 2
445,5985,18080 | ForEach-Object { Test-NetConnection <IP de BOSGAME> -Port $_ -InformationLevel Quiet }
```

## 2. Instalación

### Opción A — Ejecutable (recomendada)
1. Copia `CoreSync-1.0.0-win64.exe` a cualquier carpeta (no necesita instalación ni permisos de administrador).
2. Opcional: comprueba la integridad comparando con el archivo `.sha256` que lo acompaña:
   ```powershell
   (Get-FileHash .\CoreSync-1.0.0-win64.exe -Algorithm SHA256).Hash
   ```
3. Ábrelo con doble clic. La primera vez Windows SmartScreen puede advertir que el editor es desconocido: «Más información» → «Ejecutar de todas formas».

### Opción B — Desde el código fuente (instalación reproducible)
```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python main.py
```

### Generar el ejecutable
```powershell
.venv\Scripts\python tools\build.py
```
Ejecuta las pruebas, genera el icono y la información de versión, empaqueta con PyInstaller, **autoprueba el ejecutable** (`--smoke-test`) y deja `dist\CoreSync-<versión>-win64.exe` con su SHA-256.

## 3. Cómo se conecta CoreSync (sin preparar nada en el cliente)

- **Comandos: PSRP sobre WinRM** (biblioteca `pypsrp`), TCP 5985, HTTP con **cifrado de mensajes NTLM/Negotiate**. PSRP crea una sesión de PowerShell en BOSGAME; WinRM es el canal. **No se usa pywinrm/WinRS.** No hace falta configurar `TrustedHosts` en el cliente (eso solo lo exige el cliente de PowerShell de Windows).
- **Archivos: SMB** (biblioteca `smbprotocol`), TCP 445, con la misma cuenta. La carpeta base del servidor (p. ej. `C:\Laboratorio`) corresponde al recurso compartido (`\\<IP>\Laboratorio`): CoreSync traduce las rutas automáticamente. Las rutas UNC de solo lectura (p. ej. `\\<IP>\EvaluacionSemestral`) se leen directamente por SMB desde el cliente.
- **Cuenta estándar:** una cuenta sin administrador conectada en remoto no puede usar WMI/CIM, los contadores de rendimiento ni enumerar todos los servicios. CoreSync lo detecta en la primera consulta y usa alternativas equivalentes (API de Windows, registro, .NET, `sc.exe`, `netstat`), e indica la **fuente** de cada dato.
- **Alternativa SSH + SFTP** (Conexión → Avanzado → Mecanismo): para equipos con OpenSSH Server (puerto 22). La primera conexión muestra la huella del servidor para confirmarla.

Para ensayar en casa con una máquina virtual que imite a BOSGAME-SRV (cuenta estándar, WinRM, recursos SMB y servicio autorizado en 18080), ver `docs/PRUEBAS_LAB.md` y el script `docs/practica/preparar_bosgame_srv.ps1`.

## 4. Primer uso

![Conexión y operador](capturas/02_conexion.png)

Al abrir CoreSync aparece una **pantalla de inicio** con el logo mientras se prepara la ventana.

1. **Conexión y operador** (acción 1): la pantalla está organizada en tarjetas. En **Equipo remoto** y **Credenciales** escribe el nombre esperado (p. ej. `BOSGAME-SRV`), la IP, el puerto (5985), el **recurso SMB** (`Laboratorio`), el usuario calificado (p. ej. `BOSGAME-SRV\Semestral`) y la contraseña (el icono del ojo la muestra u oculta). Marca «Guardar contraseña…» si quieres que se guarde en el **Administrador de credenciales de Windows**; nunca se guarda en archivos. Los campos se **validan mientras escribes**: un dato inválido se marca en rojo con la explicación debajo, y «Guardar» y «Conectar» se desactivan hasta corregirlo.
2. Completa los **parámetros del laboratorio** definidos por el administrador (tarjeta plegable): carpeta base, **puertos TCP autorizados** (p. ej. `445, 5985, 18080`), servicio y puerto autorizados (p. ej. `SemestralTCP` / `18080`) y servicios a consultar (p. ej. `SemestralTCP, WinRM, LanmanServer`). Los tiempos de espera están en **Avanzado**. Nada de esto está fijado en el código.
3. Completa **Operador** (nombre, grupo, identificador): identifica a quien ejecuta y firma cada operación. La carpeta personal será `<carpeta base>\<identificador>`.
4. **Guardar configuración** → queda registrada como acción 1 (se relee y se comprueba).
5. **Probar conexión** (opcional, acción 3): comprueba por etapas dirección, puerto (5985), autenticación PSRP, PowerShell remoto (nombre del equipo y tipo de cuenta), recurso SMB y carpeta base, **sin abrir sesión** y con los datos del formulario aunque no estén guardados. Cada etapa indica qué corregir.
6. **Conectar** (acción 3): abre la sesión PSRP y la sesión SMB con la misma cuenta. Si el equipo responde con otro nombre, CoreSync lo advierte. (Con SSH, la primera vez se confirma la huella del servidor.)
7. **Preparar carpeta personal** (acción 4) y **Registrar identificación** (acción 2) → crea `Archivos, Respaldos, Restaurados, Evidencias, Informes, Temporales`, `actividad.csv` e `identificacion.txt`. El identificador no admite separadores ni `..` (p. ej. `APARICIO_MIGUEL`).

Los botones **Conectar**, **Probar conexión** y **Guardar** están en la barra fija de abajo; el resultado de cada operación queda en el registro **Actividad** (clic en una entrada para ver el detalle).

La cabecera muestra siempre operador, equipo, IP, sesión, estado de conexión y si el historial de BOSGAME está al día. En la parte inferior de la navegación está el equipo actual y el botón de **tema** (Claro, Oscuro o Según Windows; el informe HTML siempre es claro). CoreSync usa el estilo de Windows 11 y el **color de acento de Windows**.

**Avisos y esperas**
- Mientras una consulta u operación está en curso, una **barra de carga** bajo la cabecera muestra qué se hace y cuántos segundos lleva, y el botón que la lanzó muestra un **anillo de progreso**.
- Las operaciones que cambian algo (enviar, copiar, respaldar, restaurar, limpiar, administrar el servicio, informes…) y todos los errores muestran un **aviso flotante** arriba a la derecha. Los de éxito se cierran solos; los de error se quedan hasta cerrarlos. Las consultas solo actualizan el estado de su sección.
- Las tablas vacías indican qué botón pulsar para llenarlas.
- **Espera de comandos** (Conexión y operador): tiempo mínimo que CoreSync espera la respuesta de cada comando en BOSGAME (60 s por defecto). Si se agota, aparece un aviso con **«Reintentar con más tiempo»** (duplica la espera). En operaciones que modifican BOSGAME, el aviso recuerda comprobar el estado antes de repetir.
- Si la sesión se cae, aparece un **banner** «Se perdió la sesión con BOSGAME» con el botón **Reconectar**; las operaciones pendientes de sincronizar no se pierden.

## 5. Funciones

Los estados combinan símbolo, texto y color: **✔ Verificado** (ejecutada y comprobada en el estado real), **◐ Ejecutado** (realizada sin comprobación concluyente), **✖ Error** (con el motivo y cómo resolverlo), **▲ Advertencia**, **◌ En curso**.

### 5.1 Panel principal
![Panel principal](capturas/01_panel.png)

- **Tarjeta de conexión**: estado de BOSGAME (equipo, dirección, usuario y si es administrador, sistema, PowerShell) con los botones **Conectar/Desconectar** y **Probar conexión**.
- **Recursos**: medidores circulares de CPU, RAM y disco del sistema (cambian de color al pasar del 70 % y del 90 %) y la tendencia de la CPU.
- **Accesos rápidos** a archivos, respaldos, puerto de práctica e historial, y la **actividad** de la sesión.

- **En vivo cada N s** (activado, 15 s por defecto): lecturas en vivo de CPU, RAM y disco en una sola llamada, con la tendencia de la CPU. Son lecturas silenciosas: **no se registran** en el historial y se pausan sin conexión o con otra sección a la vista.
- **Actualizar resumen** sí registra las acciones 6, 7 y 8.

### 5.2 Monitoreo (acciones 5–9)
![CPU y RAM](capturas/03_monitoreo_cpu_ram.png)

| Pestaña | Acción | Cómo obtiene los datos (con WMI · sin WMI, cuenta estándar) |
|---|---|---|
| Sistema | 5 | `Win32_ComputerSystem/OperatingSystem/Processor` · registro (`CurrentVersion`, `CentralProcessor`, `BIOS`), .NET y `GetPhysicallyInstalledSystemMemory`. Lo que no se pueda obtener se muestra como «No disponible» |
| CPU y RAM | 6, 7 | CPU con dos muestras separadas por el intervalo: `Win32_PerfRawData_PerfOS_Processor` · `GetSystemTimes` (API de Windows); ambos independientes del idioma. «Generar carga de prueba» crea procesos de carga para demostrar la variación y **Detener carga** los termina. RAM: `Win32_OperatingSystem` · `ComputerInfo` (GlobalMemoryStatusEx), en GiB |
| Almacenamiento | 8 | `Win32_LogicalDisk` contrastado con `Get-Volume` · `System.IO.DriveInfo` contrastado con `GetDiskFreeSpaceEx` |
| Procesos | 9 | `Get-Process` con % de CPU medido en un intervalo; los procesos de prueba se reconocen por su línea de comandos o, sin WMI, por los PID que registró la carga |

Cada consulta indica su **fuente** en el historial y en el informe.

### 5.3 Red y servicios (acciones 10–14)
![Puertos TCP](capturas/04_puertos.png)

![Servicios](capturas/05_servicios.png)

- **Red (10)**: interfaces, IP, máscara/prefijo, MAC, puerta de enlace, DNS y DHCP; marca la interfaz por la que llega la sesión. Fuente: `Get-NetAdapter`/`Get-NetIPAddress` o, sin WMI, `System.Net.NetworkInformation`.
- **Conectividad (11)**: ICMP, prueba TCP al puerto de la sesión (5985) y, con sesión, un comando de PowerShell remoto; cada uno con su método y tiempo, y un **veredicto** con color: verde (responde por todos los métodos), ámbar (accesible por TCP o por la sesión con el ping filtrado) o rojo (sin respuesta). **Un ping sin respuesta no significa que BOSGAME esté apagado**: Windows bloquea ICMP por defecto. Para permitirlo en BOSGAME: `New-NetFirewallRule -DisplayName "CoreSync ICMPv4 eco" -Protocol ICMPv4 -IcmpType 8 -Direction Inbound -Action Allow`.
- **Puertos TCP (12)**: examina **solo** los puertos autorizados (p. ej. `445, 5985, 18080`; también admite rangos como `8000-8010`). *Aceptado* = completó la conexión; *rechazado* = BOSGAME respondió con RST; *indeterminado* = sin respuesta (no prueba nada). Con sesión se contrasta con los puertos en escucha dentro de BOSGAME (`Get-NetTCPConnection` o, sin WMI, `netstat -ano`).
- **Servicios (13, 14)**: estado real de los servicios elegidos (nunca se deduce por el puerto). Cada servicio se consulta por su nombre; si la cuenta no tiene permiso sobre uno (p. ej. WinRM o LanmanServer con una cuenta estándar) se indica «Sin permiso de consulta», que no es lo mismo que «no existe». **«Elegir servicios…»** muestra todos los servicios de BOSGAME con buscador y casillas (también se puede añadir uno por nombre). Iniciar, detener y reiniciar **solo** el servicio autorizado (p. ej. `SemestralTCP`, puerto 18080); se comprueba el estado posterior y, en el reinicio, que cambió el PID. Servicios de infraestructura como `WinRM` o `LanmanServer` no se pueden configurar como servicio de práctica. Recuerda: un servicio *Running* no garantiza por sí solo que su puerto sea accesible; compruébalo con la pestaña Puertos TCP.

### 5.4 Cerrar turno
Al terminar (Panel principal o Conexión → **Cerrar turno**), una lista de verificación deja BOSGAME listo para el siguiente turno:

1. El servicio autorizado queda en **Running** (si estaba detenido, se inicia con la acción 14 y se verifica).
2. Su puerto es **accesible** desde el cliente (prueba TCP).
3. El **historial se sincroniza** y se genera el **informe** (local y en BOSGAME).
4. Se **cierran las conexiones** WinRM/SMB (o SSH/SFTP).

Cada paso queda en el historial. La acción 15 del enunciado original (diagnóstico y cierre del puerto por PID) se eliminó del semestral; CoreSync ya no la muestra y la numeración de las demás acciones se conserva.

### 5.5 Archivos y mantenimiento (acciones 16–23 y 25)
![Transferencia](capturas/06_archivos_transferencia.png)

- **Explorador (16–20)**: navegar por la carpeta personal (doble clic para entrar), crear subcarpetas (si existe, se informa sin tocarla), **enviar** y **descargar** con indicadores reales (bytes, %, velocidad actual y media, tiempo, tiempo restante, estado y tiempos de conexión/transferencia/verificación), y **copiar** dentro de BOSGAME (si el nombre existe: sobrescribir o crear `archivo (1).ext`). Todas las rutas se validan en el cliente y en BOSGAME; no se siguen enlaces que salgan de la carpeta. Los listados se leen por **SFTP** (sin arrancar PowerShell), así que navegar es casi inmediato; las carpetas muestran «—» como tamaño. Al enviar a `Respaldos` o `Restaurados` se avisa de que esas carpetas no entran en los respaldos.
  - Envío: se transfiere como `.part`, se compara SHA-256 y solo entonces se renombra. Pide confirmación antes de sobrescribir.
  - Descarga: va a `Documentos\CoreSync\Descargas`; un archivo que termina en `.part` es **incompleto**.
  - «Cancelar transferencia» interrumpe la copia y elimina el parcial.

![Respaldo y restauración](capturas/07_respaldo_restauracion.png)

- **Respaldos (21–22)**: zip en `Respaldos` con manifiesto (fecha, origen y SHA-256 por archivo); `Respaldos` y `Restaurados` se excluyen siempre. La lista «Carpeta a respaldar» muestra las subcarpetas reales de la carpeta personal.
  - **Vista previa**: qué archivos entrarán *ahora*. Un respaldo es una foto del momento: lo que se envíe después no entra. Si la carpeta está vacía se pide confirmación.
  - **Ver contenido**: los archivos que guarda un respaldo ya creado, según su manifiesto.
  - La restauración va a `Restaurados\<id>` sin tocar los originales y compara archivo por archivo (coincide / difiere / falta / extra). Además avisa de los archivos **añadidos o modificados en el origen después del respaldo** (no están en él). Un zip modificado o dañado se rechaza.
  - **Devolver al origen** (después de una restauración verificada): copia los archivos restaurados a su carpeta original, por ejemplo un PDF borrado de `Temporales`. Solo copia los que faltan y comprueba su SHA-256 contra el manifiesto. Los que existen con otro contenido quedan como *conflicto* y solo se sobrescriben si lo eliges. Nunca borra nada del origen, y la copia de `Restaurados` se conserva.
- **Temporales (23)**: analiza solo `Temporales`, muestra candidatos y tamaños; tras marcar y confirmar, borra y registra el espacio realmente liberado y los fallos.
- **Ruta revelada (25)**: escribe la ruta de origen en BOSGAME indicada por el administrador (admite espacios; p. ej. la ruta UNC `\\\\<IP>\\EvaluacionSemestral\\…`, que se lee por SMB desde el cliente). Se listan **carpetas y archivos** en solo lectura: doble clic en una carpeta para entrar y «Subir un nivel» para volver (nunca por encima de la unidad o del recurso compartido). El archivo elegido se descarga a `Documentos\CoreSync\Recuperados` y se comprueba que el original no cambió (hash, tamaño y fecha).

### 5.6 Historial e informes (acción 24)
![Historial](capturas/08_historial.png)

- Cada operación se guarda en `Documentos\CoreSync\Historial\actividad.csv` con un `op_id` único, sin contraseñas, diferenciando *ejecutada* y *verificada*.
- La tabla se filtra con los **chips** (Todos, Verificado, Ejecutado, Error, Pendiente de subir) y con la búsqueda. Al seleccionar una fila, el **panel de detalle** muestra la operación completa (horas con zona, ejecutada/verificada, parámetros, origen, destino, mensaje, error y evidencia) con botones para copiar el `op_id` o el detalle y abrir la evidencia local.
- **Sincronizar** añade a `actividad.csv` de la carpeta personal solo las filas que faltan (por `op_id`): nunca se duplica. Sin conexión las filas quedan **pendientes** y se suben al reconectar.
- **Sincronización automática**: unos segundos después de cada operación, CoreSync sube sola lo pendiente (mismo mecanismo, sin duplicar y sin registrar filas propias). La cabecera indica si el historial de BOSGAME está al día.
- **Generar informe** guarda el historial y crea un informe HTML (resumen, matriz de las 24 acciones con su numeración original, errores, evidencias y operaciones) en local y en `Informes` de BOSGAME, verificado con SHA-256.

### 5.7 Acerca de
![Acerca de](capturas/09_acerca_de.png)

Autor, versión, propósito, compatibilidad, identidad visual y créditos con licencias de terceros.

## 6. Dónde se guardan los datos

| Dato | Ubicación |
|---|---|
| Configuración (sin contraseñas) | `%APPDATA%\CoreSync\config.json` |
| Contraseña | Administrador de credenciales de Windows (`CoreSync`) |
| Huellas SSH aceptadas (solo mecanismo SSH) | `%APPDATA%\CoreSync\known_hosts` |
| Historial, descargas, recuperados, evidencias e informes locales | `Documentos\CoreSync\` |
| En BOSGAME | `<carpeta base>\<identificador>\` con `actividad.csv`, `identificacion.txt` y subcarpetas |

## 7. Solución de problemas

| Mensaje o síntoma | Causa probable | Qué hacer |
|---|---|---|
| «Sin respuesta de IP:5985 dentro del tiempo de espera» | IP incorrecta, cable o switch, firewall | Revisa la IP fija del cliente (`ipconfig`) y la de BOSGAME; usa la pestaña Conectividad. Un ping fallido no implica equipo apagado |
| «…:5985 rechazó la conexión» | WinRM detenido en BOSGAME o puerto distinto | Avisa al administrador del equipo; revisa el puerto configurado (5985 para PSRP, 22 para SSH) |
| «Autenticación rechazada» | Usuario o contraseña incorrectos | Usa el usuario calificado (`BOSGAME-SRV\Semestral`) y vuelve a escribir la contraseña |
| «La cuenta no tiene permiso…» | La cuenta no puede usar PowerShell remoto o el recurso | Comprueba con el administrador que la cuenta pertenece al grupo de administración remota y tiene acceso al recurso SMB. No eleves privilegios |
| «Falta el recurso compartido SMB» / errores SMB | Recurso mal escrito o puerto 445 bloqueado | Revisa «Recurso SMB» (p. ej. `Laboratorio`) y `Test-NetConnection <IP> -Port 445` |
| «Sin permiso de consulta» en un servicio | Servicio de infraestructura protegido para cuentas estándar | Es lo esperado (p. ej. WinRM, LanmanServer); solo se administra el servicio autorizado |
| «La huella del equipo cambió» | BOSGAME reinstalado o equipo distinto | Verifícalo con el administrador del equipo; si es legítimo, borra la línea de `%APPDATA%\CoreSync\known_hosts` |
| «El equipo responde como …» | La IP apunta a otro equipo | Corrige la IP antes de operar |
| «El comando superó N s sin terminar» | BOSGAME lento u ocupado | Pulsa «Reintentar con más tiempo» o sube «Espera de comandos» en Conexión y operador |
| «Se perdió la sesión con BOSGAME» | Red caída, equipo reiniciado o WinRM detenido | Pulsa «Reconectar» en el banner; usa «Probar conexión» para ver en qué etapa falla |
| La carga de CPU de prueba no termina o BOSGAME responde lento | Procesos de carga vivos | Pulsa **Detener carga** (Monitoreo → CPU y RAM). Los procesos de carga corren con prioridad baja y se autodetienen al acabar su tiempo. Si la aplicación no responde, ver «Detener la carga a mano» más abajo |
| Puerto «indeterminado» | El firewall descarta paquetes | No prueba cierre ni apertura; contrástalo con la sesión remota (columna «Escucha en BOSGAME») |
| «Ya existe … No se sobrescribió» | Nombre existente | Acepta sobrescribir o cambia el nombre |
| «Espacio insuficiente en BOSGAME» | Disco lleno | Libera espacio (pestaña Temporales) |
| Archivo `.part` en Descargas | Descarga interrumpida | Repite la descarga; el `.part` es incompleto |
| «El zip no coincide con su manifiesto» | Respaldo dañado o modificado | Crea un respaldo nuevo |
| «La ruta no existe en BOSGAME» / «Sin permiso…» | Ruta revelada mal escrita o sin permisos | Revisa espacios, tildes y la unidad; usa una cuenta con acceso |
| «N pendiente(s) de sincronizar» | Escrituras remotas sin completar | Conecta y pulsa «Sincronizar con BOSGAME» (no duplica) |
| SmartScreen bloquea el .exe | Ejecutable sin firma digital | «Más información» → «Ejecutar de todas formas»; verifica el SHA-256 |

## 8. Fundamentos (para la defensa)

- **Cliente y servidor**: CoreSync corre en el equipo del operador; los comandos se ejecutan en BOSGAME por **PSRP** (PowerShell Remoting) y los archivos viajan por **SMB**. Solo las sondas de conectividad y puertos se miden desde el cliente, porque eso es lo que se quiere demostrar.
- **WinRM y PSRP**: WinRM (WS-Management, TCP 5985) es el canal; PSRP define cómo se crean las sesiones de PowerShell y se intercambian instrucciones y resultados. Con HTTP, los mensajes van cifrados por NTLM/Negotiate. No se usa WinRS (pywinrm).
- **Conectividad y autenticación**: llegar al puerto 5985 (TCP aceptado) no implica credenciales válidas; son pasos distintos con mensajes distintos (ver «Probar conexión»).
- **Puerto y servicio / PID y proceso**: un puerto lo abre un proceso (PID); ese proceso puede pertenecer a un servicio. Un servicio *Running* no garantiza que su puerto sea accesible: son comprobaciones distintas.
- **Permisos**: la cuenta del laboratorio es estándar. En una sesión remota no puede usar WMI ni enumerar servicios, pero sí abrir el servicio autorizado; CoreSync usa alternativas sin WMI y nunca intenta elevar privilegios.
- **Solicitada frente a comprobada**: «Ejecutado» significa que la instrucción se realizó; «Verificado» que además se comprobó el estado real (por ejemplo, el servicio quedó `Running` o el hash del archivo coincide).
- **Transferencia e integridad**: se mide la transferencia real por bloques (SMB) y se compara SHA-256 en ambos extremos; un archivo `.part` es incompleto.
- **Doble salto**: una sesión remota autenticada con NTLM no puede abrir a su vez rutas de red; por eso las rutas UNC (acción 25) se leen por SMB desde el cliente.
- **Respaldo y restauración**: el respaldo guarda un manifiesto con hashes; la restauración se valida contra él archivo por archivo.

### Detener la carga a mano
Si la aplicación no responde, desde PowerShell en el cliente (con PSRP, en una sesión de PowerShell remota):

```powershell
$cred = Get-Credential "BOSGAME-SRV\Semestral"
Invoke-Command -ComputerName <IP> -Credential $cred -ScriptBlock {
    Get-Content "$env:TEMP\CoreSyncCarga.pids" -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue } }
```
(`Invoke-Command` con una IP requiere haber añadido BOSGAME a `TrustedHosts` del cliente; ver el manual del laboratorio. Los procesos de carga se detienen solos al acabar su tiempo.)
