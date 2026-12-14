# Banco de pruebas: una VM Windows «BOSGAME» en una laptop con Linux Mint

CoreSync solo administra servidores Windows: ejecuta PowerShell 5.1 en el equipo remoto (por PSRP/WinRM o, como alternativa, por SSH), transfiere archivos por SMB (o SFTP) y usa rutas como `C:\Laboratorio`. Una laptop con Linux no puede hacer de BOSGAME directamente: se usa una VM Windows dentro de ella.

La solución es alojar en la laptop Mint una **máquina virtual con Windows 10** (VirtualBox, red puenteada) que se comporte como BOSGAME. La laptop Windows ejecuta CoreSync y se conecta a la IP de la VM como si fuera la mini PC. No requiere cambios en el código.

Pensado para una laptop con **4 GB de RAM**: la VM usa 2 GB y, una vez configurada, corre sin ventana.

---

## 0. Imitar a BOSGAME-SRV (mecanismo de la evaluación: PSRP + SMB)

El semestral usa **BOSGAME-SRV** con PSRP/WinRM (5985), SMB (445), una cuenta **estándar** y el servicio **SemestralTCP** en 18080. Con la VM ya creada (secciones A–C), se prepara así, **como administrador dentro de la VM** (o por la sesión SSH de administrador):

```powershell
# Copia docs\practica\preparar_bosgame_srv.ps1 y servicio_practica.ps1 a la VM, en la misma carpeta
.\preparar_bosgame_srv.ps1 -Clave (Read-Host "Contraseña de la cuenta de práctica")
```

El script (idempotente) crea el usuario **Semestral** sin administrador y lo añade a «Usuarios de administración remota», habilita WinRM sin tráfico sin cifrar, comparte `C:\Laboratorio` como **Laboratorio** (modificar) y `C:\EvaluacionSemestral` como **EvaluacionSemestral** (lectura, con archivos de ejemplo), abre el firewall de uso compartido e instala **SemestralTCP** en 18080 con inicio automático retrasado, dando a Semestral permiso para consultarlo, iniciarlo, detenerlo y reiniciarlo (**solo** ese servicio). La contraseña no se guarda en ningún archivo.

Comprobación desde el cliente:
```powershell
445,5985,18080 | ForEach-Object { Test-NetConnection <IP-VM> -Port $_ -InformationLevel Quiet }
```

Configuración en CoreSync (Conexión y operador):

| Campo | Valor |
|---|---|
| Nombre esperado / IP / Puerto | Nombre de la VM (p. ej. `BOSGAME`) / IP de la VM / `5985` |
| Recurso SMB | `Laboratorio` |
| Usuario | `<NOMBRE-VM>\Semestral` |
| Carpeta base | `C:\Laboratorio` |
| Puertos TCP autorizados | `445, 5985, 18080` |
| Servicio y puerto autorizados | `SemestralTCP` / `18080` |
| Servicios a consultar | `SemestralTCP, WinRM, LanmanServer` |
| Ruta revelada (acción 25) | `\\<IP-VM>\EvaluacionSemestral` |

Qué esperar con la cuenta estándar (igual que en BOSGAME-SRV):
- Sin WMI/CIM: CoreSync usa alternativas e indica la fuente (registro, .NET, API de Windows, `sc.exe`, `netstat`).
- WinRM y LanmanServer aparecen como «Sin permiso de consulta»; SemestralTCP se consulta y administra normalmente.
- Tiempos medidos en la VM (2 vCPU, 2 GB): comandos de 0,1 a 0,5 s; subir o bajar 3 MB por SMB, 0,3 s; con la carga de prueba al 100 %, medir la CPU tarda 2,5 s y «Detener carga», 1 s.

Las secciones A–H siguientes describen cómo crear la VM y el mecanismo alternativo SSH + SFTP que se usó al principio.

## A. Preparar la laptop Mint (una vez)

1. Comprobar virtualización, RAM, disco y Secure Boot:
   ```bash
   egrep -c '(vmx|svm)' /proc/cpuinfo      # debe ser > 0
   free -h ; df -h /
   mokutil --sb-state
   ```
   Si da 0, activa **Intel VT-x / AMD-V (SVM)** en la BIOS/UEFI.
2. Instalar VirtualBox:
   ```bash
   sudo apt update
   sudo apt install virtualbox virtualbox-guest-additions-iso
   sudo adduser $USER vboxusers
   ```
   Cierra sesión y vuelve a entrar. Con Secure Boot activo, el instalador pide una contraseña MOK: reinicia y elige *Enroll MOK*.
3. Conseguir una ISO **solo desde sitios de Microsoft**. No hace falta que sea LTSC: sirve cualquier Windows 10/11 o Windows Server con PowerShell 5.1 y OpenSSH. En orden de preferencia:
   1. **Windows 10 Enterprise LTSC 2021 (evaluación)** en el Microsoft Evaluation Center (`microsoft.com/evalcenter`), 90 días. Es la más ligera para 2 GB, pero su descarga ha sido poco fiable.
   2. **Windows 10 22H2 (ISO oficial)** en `microsoft.com/software-download/windows10ISO`, abierta **desde el navegador de la Mint** (desde Windows la página redirige a Windows 11). Se instala sin clave eligiendo *Pro*.
   3. **Windows Server 2022 (evaluación, 180 días)** del Evaluation Center. Menos fiel a BOSGAME (el sistema se identifica como Server), pero válido para las 25 acciones.

   Comprueba la ISO con `sha256sum archivo.iso` y compara con el hash que publica Microsoft. Si hay versión en español, mejor.
4. Cierra Firefox y demás aplicaciones antes de arrancar la VM. Conecta la Mint **por cable** si puedes: el modo puente por Wi-Fi falla en algunos routers.

## B. Crear la VM

En VirtualBox → *Nueva*:

| Ajuste | Valor |
|---|---|
| Nombre / tipo | `BOSGAME` · Windows 10 (64-bit) · marcar *Skip unattended installation* |
| Memoria | **2048 MB** (2560 MB si el instalador se queja) |
| Procesadores | 2 |
| Disco | 40 GB VDI, dinámico |
| Pantalla | 64 MB de video, sin 3D |
| Red → Adaptador 1 | **Adaptador puente** sobre la interfaz activa (`ip -br a`). En *Avanzadas*, modo promiscuo: *Permitir todo* |
| Almacenamiento | ISO montada en la unidad óptica |

En la instalación de Windows: *No tengo clave de producto* → instalación personalizada → cuenta **local** (p. ej. `bosgame`) con contraseña **no vacía** (SSH no admite contraseñas vacías). La primera cuenta es administradora, necesaria para las acciones 14 y 15.

## C. Convertir la VM en BOSGAME (PowerShell como administrador, dentro de la VM)

```powershell
Rename-Computer -NewName BOSGAME -Force
Get-NetConnectionProfile | Set-NetConnectionProfile -NetworkCategory Private
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0   # necesita internet en la VM
Set-Service sshd -StartupType Automatic; Start-Service sshd
Get-NetFirewallRule -Name *OpenSSH* | Select Name, Enabled      # debe existir y estar habilitada
Restart-Computer
```

Al volver, `ipconfig` y anota la IPv4. Debe pertenecer a tu red local, no a `10.0.2.x` (eso indicaría NAT).

Si `Add-WindowsCapability` no alcanza Windows Update, instala OpenSSH desde el release `OpenSSH-Win64.zip` de GitHub con su `install-sshd.ps1`.

Huella para comparar en la primera conexión:
```powershell
ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub
```

Opcional, para ensayar casos del enunciado:
- Windows bloquea el ping por defecto: así se prueba que «ping fallido no es equipo apagado» (acción 11). Para permitirlo y ver el caso contrario:
  ```powershell
  netsh advfirewall firewall add rule name="ICMP-prueba" protocol=icmpv4:8,any dir=in action=allow
  ```
  (equivalente en PowerShell: `New-NetFirewallRule -DisplayName "CoreSync ICMPv4 eco" -Protocol ICMPv4 -IcmpType 8 -Direction Inbound -Action Allow`). Con el ping bloqueado, la acción 11 muestra un veredicto **ámbar** («accesible por TCP y SSH; ping filtrado»); con la regla, **verde**.
- Usuario sin permisos de administrador: `net user estandar Clave123! /add`.

## D. Desde la laptop Windows (cliente)

1. Comprobar la red y SSH:
   ```powershell
   Test-NetConnection <IP-VM> -Port 22      # TcpTestSucceeded : True
   ssh bosgame@<IP-VM>                     # acepta la huella
   ```
2. Instalar el servicio de práctica en la VM, sin escribir nada en ella:
   ```powershell
   scp docs\practica\servicio_practica.ps1 bosgame@<IP-VM>:C:/Users/bosgame/
   ssh bosgame@<IP-VM> "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\bosgame\servicio_practica.ps1 -Accion Instalar -Puerto 8005"
   ```
   Para ensayar el reinicio automático (acción 15, opción 4): `-Accion Desinstalar` y luego `-Accion Instalar -Puerto 8005 -AutoReinicio`. `-Accion Estado` muestra PID, puerto y firewall.
3. Abrir CoreSync (`.venv\Scripts\python main.py` o `dist\CoreSync-1.0.0-win64.exe`) y completar **Conexión y estudiante**:

   | Campo | Valor |
   |---|---|
   | Nombre esperado / IP / puerto | `BOSGAME` / IP de la VM / `22` |
   | Usuario / contraseña | `bosgame` / la elegida |
   | Carpeta base | `C:\Laboratorio` (la acción 4 la crea) |
   | Rango TCP | `8000`–`8010` |
   | Servicio y puerto de práctica | `CoreSyncPractica` / `8005` |
   | Servicios a consultar | `sshd`, `Spooler`, `W32Time`, `CoreSyncPractica` |
   | Estudiante | nombre, grupo e identificador sin tildes ni espacios (p. ej. `MAparicio`) |

   Orden: Guardar → Conectar (comparar la huella) → Preparar carpeta (acción 4) → Registrar identificación (acción 2).

## E. Recorrido de pruebas (matriz de aceptación)

Contrasta cada resultado con el estado real de la VM (Explorador, `services.msc`, `netstat -ano`, `Get-FileHash`), no solo con el mensaje de la aplicación.

| Caso | Cómo provocarlo |
|---|---|
| Acciones 1–4 | Flujo de la sección D; comprobar `C:\Laboratorio\<id>\` con sus 6 subcarpetas, `identificacion.txt` y `actividad.csv` |
| 5–9 | Comparar con el Administrador de tareas de la VM; CPU: «Generar carga de prueba» y observar la variación |
| 10–11 | Ping bloqueado y luego permitido (regla ICMP); *Dispositivos → Red → Conectar adaptador* desmarcado → «sin respuesta» |
| 12 | Rango 8000–8010: 8005 aceptado y el resto rechazado; con el servicio detenido, contrastar con «Escucha en BOSGAME» |
| 13–14 | Iniciar, detener y reiniciar `CoreSyncPractica`; confirmar en `services.msc` |
| 15 | Ciclo completo con opciones 1→2→3 y otra vez con la 4 (+ `-AutoReinicio`); evidencia en `Evidencias`; «Laboratorio listo» solo si todo pasa |
| Credenciales incorrectas | Contraseña errónea |
| Permisos insuficientes | Conectar como `estandar` e intentar 14 y 15 |
| BOSGAME sin respuesta | Pausar la VM o desconectar su cable virtual; con `Stop-Service sshd` el resultado es «rechazada» |
| Ruta inexistente, con espacios o sin permiso (25) | `mkdir "C:\Ruta Revelada\Notas 1"`; carpeta sin permiso: `icacls C:\Secreta /deny "Administradores:(OI)(CI)R"` |
| Archivo vacío | Crear `vacio.txt` local y enviarlo/descargarlo |
| Transferencia interrumpida | `fsutil file createnew grande.bin 524288000`, enviar y cortar el cable virtual a mitad: debe quedar `.part`, nunca el archivo final |
| Nombre existente | Enviar dos veces el mismo archivo; copiar en BOSGAME (acción 20) |
| Falta de espacio | Añadir a la VM un segundo disco de ~200 MB (formatear como `D:`) y usar `D:\Laboratorio` como carpeta base |
| Fallo de restauración | Alterar el `.zip` en `Respaldos` y restaurar: debe rechazarlo |
| 18, 19, 21, 22, 23 | Respaldo → restaurar → comparación; limpiar `Temporales`; SHA-256 en ambos lados |
| 24 | Desconectar, operar, reconectar y sincronizar; repetir: sin duplicados en el `actividad.csv` remoto |

## F. Consejos para 4 GB de RAM

- Tras configurar la VM, arráncala sin ventana y apágala de forma ordenada:
  ```bash
  VBoxManage startvm BOSGAME --type headless
  VBoxManage controlvm BOSGAME acpipowerbutton
  ```
  Todo lo demás se hace desde la laptop Windows por SSH.
- En la VM: *Configuración → Rendimiento → Ajustar para obtener el mejor rendimiento*.
- **Mide antes de optimizar.** Cada acción de CoreSync arranca un PowerShell nuevo en la VM y con 2 GB de RAM eso puede tardar 10–20 s (de ahí los avisos de «el comando superó N s»). Copia y ejecuta `docs/practica/medir_rendimiento.ps1` por SSH: si «Arranque vacío» supera ~3 s, el cuello es la VM, no las consultas. Solo en la VM de pruebas puedes excluir PowerShell de Defender (`Add-MpPreference -ExclusionProcess 'powershell.exe'`, como administrador) y subir **Espera de comandos** en CoreSync a 120–180 s.
- **Zona horaria:** pon la VM en la misma que el cliente (`Set-TimeZone -Id "SA Pacific Standard Time"`). Si no, las evidencias muestran la hora de la VM con otro desfase que el historial.
- El servicio de práctica se instala con inicio *Manual*: **tras reiniciar la VM queda detenido**; inícialo con `Start-Service CoreSyncPractica` o desde la acción 14.
- Toma una **instantánea** de VirtualBox con OpenSSH ya listo («OpenSSH listo») para volver al estado limpio tras las pruebas destructivas.
- La evaluación dura 90 días; el aviso «Windows no está activado» no afecta a las pruebas.

## G. Solución de problemas

| Síntoma | Causa y acción |
|---|---|
| La VM tiene IP `10.0.2.x` | Está en NAT: revisa que sea *Adaptador puente* y la interfaz correcta |
| El puente por Wi-Fi no funciona | El router bloquea el modo puente: usa cable o el hotspot del teléfono para ambas laptops |
| `Test-NetConnection` falla con `sshd` en marcha | Perfil de red *Público* o regla de firewall deshabilitada: repite la sección C |
| «Autenticación rechazada» | Contraseña vacía o usuario con `equipo\usuario`: prueba solo el nombre de la cuenta (`bosgame`) |
| «La huella del equipo cambió» | VM recreada con la misma IP: borra esa línea de `%APPDATA%\CoreSync\known_hosts` |
| «El equipo responde como …» | La VM no se renombró a `BOSGAME` |
| VM muy lenta o la Mint se congela | Cierra otras aplicaciones, baja a 1 CPU o prueba con 2560 MB |

## H. Tiempos medidos en la VM (2 GB, ajustada)
| Operación | Antes (PowerShell) | Ahora |
|---|---|---|
| Listar carpeta personal (16) | ≈ 2,9 s | 0,3 s (SFTP) |
| Entrar en una subcarpeta (16) | ≈ 2,9 s | 2,4 s la primera vez (comprobación de enlaces, se guarda 1 min), luego 0,03 s |
| Lista de respaldos | ≈ 3 s* | 0,07 s |
| Analizar Temporales (23) | ≈ 3 s* | 0,02 s |
| Listar ruta revelada (25) | ≈ 3 s* | 0,03 s |
| Resumen de CPU, RAM y disco (panel) | 3 llamadas, ≈ 9 s | 1 llamada, ≈ 4 s (panel en vivo) |

\* Estimado: cada una arrancaba PowerShell en BOSGAME, cuyo arranque se midió en 2–3 s; la cifra «Ahora» sí se midió.
