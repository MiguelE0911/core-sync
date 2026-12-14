# Manual de usuario — CoreSync 1.0.0

CoreSync es una aplicación de escritorio para Windows que monitorea, administra y mantiene de forma remota el mini PC **BOSGAME** por la red local. Cada operación se ejecuta realmente en BOSGAME, se comprueba su estado posterior y queda registrada con evidencias en el propio equipo.

Autor: Miguel Aparicio · Versión 1.0.0

> Las capturas de este manual son ilustrativas: se generaron con `tools/capturas.py` ejecutando las operaciones reales contra un equipo de prueba. Las capturas de la evaluación deben tomarse contra BOSGAME.

---

## 1. Requisitos

| Elemento | Requisito |
|---|---|
| Cliente | Windows 10 u 11 de 64 bits. Probado en Windows 11 Home Single Language (compilación 26300). |
| Equipo remoto | BOSGAME con Windows, **OpenSSH Server** activo y Windows PowerShell 5.1 |
| Red | El cliente y BOSGAME en la misma red local; puerto SSH (22 por defecto) permitido en el firewall de BOSGAME |
| Cuenta remota | Usuario de BOSGAME con contraseña. Para administrar servicios (acciones 14 y 15) debe ser **administrador**. |
| Internet | No es necesario durante el uso |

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

## 3. Preparar BOSGAME (una sola vez, como administrador)

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Set-Service sshd -StartupType Automatic; Start-Service sshd
Get-NetFirewallRule -Name *OpenSSH* | Select Name, Enabled
```

- Una sesión SSH con una cuenta **administradora** recibe un token elevado (sin el filtrado de UAC), por eso las acciones 14 y 15 funcionan sin «Ejecutar como administrador».
- Para ensayar la acción 15 antes de la evaluación puedes crear un servicio de práctica con `docs/practica/servicio_practica.ps1` (ver sección 5.4).
- Huella del servidor (para confirmarla en la primera conexión):
  ```powershell
  ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub
  ```

## 4. Primer uso

![Conexión y operador](capturas/02_conexion.png)

Al abrir CoreSync aparece una **pantalla de inicio** con el logo mientras se prepara la ventana.

1. **Conexión y operador** (acción 1): la pantalla está organizada en tarjetas. En **Equipo remoto** y **Credenciales** escribe el nombre esperado (`BOSGAME`), la IP, el puerto SSH, el usuario y la contraseña (el icono del ojo la muestra u oculta). Marca «Guardar contraseña…» si quieres que se guarde en el **Administrador de credenciales de Windows**; nunca se guarda en archivos. Los campos se **validan mientras escribes**: un dato inválido se marca en rojo con la explicación debajo, y «Guardar» y «Conectar» se desactivan hasta corregirlo.
2. Completa los **parámetros del laboratorio** definidos por el administrador (tarjeta plegable): carpeta base, rango TCP autorizado, servicio y puerto de práctica, servicios a consultar. Los tiempos de espera están en **Avanzado**. Nada de esto está fijado en el código.
3. Completa **Operador** (nombre, grupo, identificador): identifica a quien ejecuta y firma cada operación. La carpeta personal será `<carpeta base>\<identificador>`.
4. **Guardar configuración** → queda registrada como acción 1 (se relee y se comprueba).
5. **Probar conexión** (opcional, acción 3): comprueba por etapas dirección, puerto TCP, SSH y huella, usuario y contraseña, PowerShell remoto (nombre del equipo y privilegios) y carpeta base, **sin abrir sesión** y con los datos del formulario aunque no estén guardados. Cada etapa indica qué corregir.
6. **Conectar** (acción 3). La primera vez se muestra la huella SHA-256 del servidor: compárala con la de BOSGAME antes de aceptarla. Si el equipo responde con otro nombre, CoreSync lo advierte.
7. **Preparar carpeta personal** (acción 4) y **Registrar identificación** (acción 2) → crea `Archivos, Respaldos, Restaurados, Evidencias, Informes, Temporales`, `actividad.csv` e `identificacion.txt`.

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

| Pestaña | Acción | Cómo obtiene los datos |
|---|---|---|
| Sistema | 5 | `Win32_ComputerSystem`, `Win32_OperatingSystem`, `Win32_Processor`; los campos vacíos se muestran como «No disponible» |
| CPU y RAM | 6, 7 | CPU con dos muestras de `Win32_PerfRawData_PerfOS_Processor` (no depende del idioma); «Generar carga de prueba» crea procesos de carga en BOSGAME para demostrar la variación. RAM en GiB desde `Win32_OperatingSystem` |
| Almacenamiento | 8 | `Win32_LogicalDisk` contrastado con `Get-Volume` |
| Procesos | 9 | `Get-Process` con % de CPU medido en un intervalo; filtro para localizar los procesos de prueba |

### 5.3 Red y servicios (acciones 10–14)
![Puertos TCP](capturas/04_puertos.png)

- **Red (10)**: interfaces, IP, máscara/prefijo, MAC, puerta de enlace, DNS y DHCP; marca la interfaz por la que llega la sesión.
- **Conectividad (11)**: ICMP, prueba TCP al puerto SSH y, con sesión, un comando por SSH; cada uno con su método y tiempo, y un **veredicto** con color: verde (responde por todos los métodos), ámbar (accesible por TCP/SSH con el ping filtrado) o rojo (sin respuesta). **Un ping sin respuesta no significa que BOSGAME esté apagado**: Windows bloquea ICMP por defecto. Para permitirlo en BOSGAME: `New-NetFirewallRule -DisplayName "CoreSync ICMPv4 eco" -Protocol ICMPv4 -IcmpType 8 -Direction Inbound -Action Allow`.
- **Puertos TCP (12)**: examina **solo** el rango autorizado. *Aceptado* = completó la conexión; *rechazado* = BOSGAME respondió con RST; *indeterminado* = sin respuesta (no prueba nada). Con sesión se contrasta con los puertos en escucha dentro de BOSGAME.
- **Servicios (13, 14)**: estado real de los servicios elegidos (nunca se deduce por el puerto). **«Elegir servicios…»** muestra todos los servicios de BOSGAME con buscador y casillas (también se puede añadir uno por nombre). Iniciar, detener y reiniciar **solo** el servicio de práctica autorizado; se comprueba el estado posterior y se indica qué operaciones se demostraron.

### 5.4 Puerto de práctica (acción 15)
![Puerto de práctica](capturas/05_puerto_practica.png)

Sigue la secuencia del enunciado; la aplicación **no elige la solución**:

1. **Guardar estado inicial** (evidencia en `Evidencias`).
2. **Explorar rango** e identificar el puerto que acepta conexiones y su PID.
3. Elegir una instrucción del menú, **Ver instrucción** (se muestra exactamente lo que se ejecutará) y **Ejecutar**:
   1. Consultar puertos en escucha · 2. Consultar proceso o servicio (PID o nombre) · 3. Detener el servicio de práctica · 4. Terminar el PID validado · 5. Restaurar.
   La opción 4 solo termina un PID que escucha en el puerto de práctica o es el proceso del servicio autorizado (se valida también en BOSGAME); nunca `sshd` ni la propia sesión.
4. **Verificar cierre**: dos lecturas separadas 5 s y prueba TCP desde el cliente. Si el proceso reaparece, CoreSync avisa: hay que detener el servicio (opción 3).
5. **Guardar evidencia de corrección** (instrucción, salida y comprobaciones) — obligatorio antes de restaurar.
6. **Restaurar y comprobar**: servicio activo, puerto en escucha, accesible desde el cliente y SSH operativo. Solo entonces aparece **«Laboratorio listo»**.

Para ensayar: en BOSGAME, como administrador, `.\servicio_practica.ps1 -Accion Instalar -Puerto 8005` (añade `-AutoReinicio` para ensayar el caso de reinicio automático) y configura servicio `CoreSyncPractica` y puerto `8005`.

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
- **Ruta revelada (25)**: escribe la ruta de origen en BOSGAME indicada por el administrador (admite espacios). Se listan **carpetas y archivos** en solo lectura: doble clic en una carpeta para entrar y «Subir un nivel» para volver (nunca por encima de la unidad o del recurso compartido). El archivo elegido se descarga a `Documentos\CoreSync\Recuperados` y se comprueba que el original no cambió (hash, tamaño y fecha).

### 5.6 Historial e informes (acción 24)
![Historial](capturas/08_historial.png)

- Cada operación se guarda en `Documentos\CoreSync\Historial\actividad.csv` con un `op_id` único, sin contraseñas, diferenciando *ejecutada* y *verificada*.
- La tabla se filtra con los **chips** (Todos, Verificado, Ejecutado, Error, Pendiente de subir) y con la búsqueda. Al seleccionar una fila, el **panel de detalle** muestra la operación completa (horas con zona, ejecutada/verificada, parámetros, origen, destino, mensaje, error y evidencia) con botones para copiar el `op_id` o el detalle y abrir la evidencia local.
- **Sincronizar** añade a `actividad.csv` de la carpeta personal solo las filas que faltan (por `op_id`): nunca se duplica. Sin conexión las filas quedan **pendientes** y se suben al reconectar.
- **Sincronización automática**: unos segundos después de cada operación, CoreSync sube sola lo pendiente (mismo mecanismo, sin duplicar y sin registrar filas propias). La cabecera indica si el historial de BOSGAME está al día.
- **Generar informe** guarda el historial y crea un informe HTML (resumen, matriz de las 25 acciones, errores, evidencias y operaciones) en local y en `Informes` de BOSGAME, verificado con SHA-256.

### 5.7 Acerca de
![Acerca de](capturas/09_acerca_de.png)

Autor, versión, propósito, compatibilidad, identidad visual y créditos con licencias de terceros.

## 6. Dónde se guardan los datos

| Dato | Ubicación |
|---|---|
| Configuración (sin contraseñas) | `%APPDATA%\CoreSync\config.json` |
| Contraseña | Administrador de credenciales de Windows (`CoreSync`) |
| Huellas SSH aceptadas | `%APPDATA%\CoreSync\known_hosts` |
| Historial, descargas, recuperados, evidencias e informes locales | `Documentos\CoreSync\` |
| En BOSGAME | `<carpeta base>\<identificador>\` con `actividad.csv`, `identificacion.txt` y subcarpetas |

## 7. Solución de problemas

| Mensaje o síntoma | Causa probable | Qué hacer |
|---|---|---|
| «Sin respuesta dentro del tiempo de espera» | IP incorrecta, BOSGAME en otra red, firewall | Comprueba la IP con `ipconfig` en BOSGAME y usa la pestaña Conectividad; un ping fallido no implica equipo apagado |
| «Conexión rechazada en el puerto 22» | `sshd` detenido o puerto distinto | En BOSGAME: `Get-Service sshd`, `Start-Service sshd`; revisa el puerto configurado |
| «Autenticación rechazada» | Usuario o contraseña incorrectos | Revisa el usuario (`equipo\usuario` o cuenta local) y vuelve a escribir la contraseña |
| «La huella del equipo cambió» | BOSGAME reinstalado o equipo distinto | Verifícalo con el administrador del equipo; si es legítimo, borra la línea de `%APPDATA%\CoreSync\known_hosts` |
| «El equipo responde como …» | La IP apunta a otro equipo | Corrige la IP antes de operar |
| «… requiere una cuenta administradora» | Usuario sin privilegios | Usa una cuenta del grupo Administradores de BOSGAME |
| «El comando superó N s sin terminar» | BOSGAME lento u ocupado (PowerShell tarda en arrancar) | Pulsa «Reintentar con más tiempo» o sube «Espera de comandos» en Conexión y operador |
| «Se perdió la sesión con BOSGAME» | Red caída, equipo reiniciado o `sshd` detenido | Pulsa «Reconectar» en el banner; usa «Probar conexión» para ver en qué etapa falla |
| La carga de CPU de prueba no termina o BOSGAME responde lento | Procesos de carga vivos | Pulsa **Detener carga** (Monitoreo → CPU y RAM). Los procesos de carga corren con prioridad baja y se autodetienen al acabar su tiempo. Si la aplicación no responde, ver «Detener la carga a mano» más abajo |
| «El PID N ya no existe» (acción 15, opción 4) | El servicio se detuvo o reinició y cambió de PID | Pulsa «Detectar PID» y vuelve a ver la instrucción |
| Puerto «indeterminado» | El firewall descarta paquetes | No prueba cierre ni apertura; contrástalo con la sesión SSH (columna «Escucha en BOSGAME») |
| «El puerto volvió a abrirse con el PID …» | El servicio reinicia el proceso | Detén el servicio de práctica (opción 3) |
| «Ya existe … No se sobrescribió» | Nombre existente | Acepta sobrescribir o cambia el nombre |
| «Espacio insuficiente en BOSGAME» | Disco lleno | Libera espacio (pestaña Temporales) |
| Archivo `.part` en Descargas | Descarga interrumpida | Repite la descarga; el `.part` es incompleto |
| «El zip no coincide con su manifiesto» | Respaldo dañado o modificado | Crea un respaldo nuevo |
| «La ruta no existe en BOSGAME» / «Sin permiso…» | Ruta revelada mal escrita o sin permisos | Revisa espacios, tildes y la unidad; usa una cuenta con acceso |
| «N pendiente(s) de sincronizar» | Escrituras remotas sin completar | Conecta y pulsa «Sincronizar con BOSGAME» (no duplica) |
| SmartScreen bloquea el .exe | Ejecutable sin firma digital | «Más información» → «Ejecutar de todas formas»; verifica el SHA-256 |

## 8. Fundamentos (para la defensa)

- **Cliente y equipo remoto**: CoreSync corre en el equipo del operador; todos los comandos se ejecutan en BOSGAME por SSH (`powershell -EncodedCommand`). Solo las sondas de conectividad y puertos se miden desde el cliente, porque eso es lo que se quiere demostrar.
- **Conectividad y autenticación**: llegar al puerto 22 (TCP aceptado) no implica credenciales válidas; son pasos distintos con mensajes distintos.
- **Puerto y servicio / PID y proceso**: un puerto lo abre un proceso (PID); ese proceso puede pertenecer a un servicio. CoreSync relaciona puerto → PID → proceso → servicio con `Get-NetTCPConnection`, `Get-Process` y `Win32_Service`.
- **Solicitada frente a comprobada**: «Ejecutado» significa que la instrucción se realizó; «Verificado» que además se comprobó el estado real (por ejemplo, el servicio quedó `Running` o el hash del archivo coincide).
- **Transferencia e integridad**: se mide la transferencia real con el callback de SFTP y se compara SHA-256 en ambos extremos.
- **Respaldo y restauración**: el respaldo guarda un manifiesto con hashes; la restauración se valida contra él archivo por archivo.
- **Permisos y elevación**: por SSH una cuenta administradora obtiene un token elevado; una cuenta estándar no puede administrar servicios y CoreSync lo indica.

### Detener la carga a mano
El shell remoto de OpenSSH en Windows es `cmd.exe`: si el comando lleva `|` hay que enviarlo **codificado**. Desde PowerShell en su equipo:

```powershell
$c = @'
Get-CimInstance Win32_Process | Where-Object CommandLine -like '*CoreSyncCarga*' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
'@
ssh usuario@IP ("powershell -NoProfile -EncodedCommand " + [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($c)))
```
