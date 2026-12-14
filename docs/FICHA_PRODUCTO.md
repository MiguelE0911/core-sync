# Ficha del producto — CoreSync

<img src="../resources/logo.svg" alt="CoreSync" width="320">

| | |
|---|---|
| **Nombre** | CoreSync |
| **Lema** | Administración remota verificable |
| **Versión** | 1.0.0 |
| **Autor** | Miguel Aparicio |
| **Plataforma** | Cliente Windows 10/11 (64 bits) · Equipo remoto Windows con WinRM (PSRP) y SMB, o con OpenSSH Server |
| **Distribución** | Ejecutable único `CoreSync-1.0.0-win64.exe` (sin instalación) o código fuente reproducible |

## Qué es
CoreSync *sincroniza* al operador con el *núcleo* del equipo que administra: una aplicación de escritorio que monitorea, administra y mantiene el mini PC BOSGAME por la red local. Cada operación se ejecuta realmente en BOSGAME, se comprueba su estado posterior y deja una evidencia que se puede verificar en el propio equipo.

## Público objetivo
- Técnicos y operadores de TI que administran equipos Windows remotos y necesitan demostrar cada intervención.
- Responsables de soporte y auditoría que deben comprobar, con archivos físicos en el equipo, qué se hizo, quién lo hizo y cuándo.

## Beneficios
- **Resultados verificables, no mensajes**: diferencia la operación *ejecutada* de la *verificada* (estado del servicio, hash de archivos, puerto en escucha).
- **Evidencias en BOSGAME**: `actividad.csv`, `identificacion.txt`, evidencias e informe HTML con SHA-256, sincronizados sin duplicar aunque falle la red.
- **Funciona con una cuenta estándar**: no pide privilegios de administrador; si WMI no está disponible para la cuenta usa alternativas equivalentes e indica la fuente de cada dato.
- **Seguridad por diseño**: PSRP sobre WinRM con mensajes cifrados (NTLM/Negotiate), comandos con plantillas fijas y parámetros escapados, rutas validadas en cliente y servidor (sin escapar de la carpeta personal ni seguir enlaces), contraseña solo en el Administrador de credenciales, solo el servicio autorizado se administra (nunca WinRM ni LanmanServer).
- **Cierre de turno guiado**: deja el servicio autorizado en Running con su puerto accesible, guarda historial e informe y cierra las conexiones, con una lista de verificación.
- **Transferencias medidas**: velocidad, ETA y tiempos reales, con cancelación y archivos parciales claramente identificados.
- **Configurable sin tocar código**: IP, mecanismo, recurso SMB, puertos autorizados, servicios y rutas llegan desde la configuración.

## Limitaciones reales
- Requiere **WinRM (5985) y SMB (445)** en el equipo remoto (o, como alternativa, OpenSSH Server). WinRM se usa por **HTTP con cifrado de mensajes NTLM**: NTLM no autentica al servidor, así que la identidad del equipo se comprueba por su nombre al conectar (no hay huella como en SSH).
- Con una cuenta estándar algunos datos no se pueden obtener sin WMI (p. ej. fabricante, modelo y núcleos físicos) y se muestran como «No disponible»; los servicios de infraestructura aparecen como «Sin permiso de consulta».
- Las rutas de red (UNC) se leen por SMB desde el cliente: una sesión remota NTLM no puede abrirlas (limitación del «doble salto»).
- Las pruebas de conectividad y puertos son **TCP/ICMP desde el cliente**: un firewall que descarta paquetes produce resultados «indeterminados», que la aplicación no interpreta como cierre.
- Las sondas del cliente (ICMP y TCP) usan solo **IPv4**.
- Un solo cliente por carpeta personal a la vez: dos clientes sincronizando simultáneamente el mismo `actividad.csv` no están coordinados.
- Respaldos limitados por el tamaño de la carpeta personal y el espacio libre; usa zip estándar (sin cifrado).
- El ejecutable no tiene **firma digital**: Windows SmartScreen puede advertir en el primer uso.
- Ejecutable de ~57 MiB porque incluye el intérprete de Python y Qt.
- Interfaz solo en español (tema claro, oscuro o según Windows).
