# Ficha del producto — CoreSync

<img src="../resources/logo.svg" alt="CoreSync" width="320">

| | |
|---|---|
| **Nombre** | CoreSync |
| **Lema** | Administración remota verificable para el laboratorio |
| **Versión** | 1.0.0 |
| **Autor** | Miguel Aparicio |
| **Plataforma** | Cliente Windows 10/11 (64 bits) · Equipo remoto Windows con OpenSSH Server |
| **Distribución** | Ejecutable único `CoreSync-1.0.0-win64.exe` (sin instalación) o código fuente reproducible |

## Qué es
CoreSync *sincroniza* al operador con el *núcleo* del equipo que administra: una aplicación de escritorio que monitorea, administra y mantiene el mini PC BOSGAME por la red local. Cada operación se ejecuta realmente en BOSGAME, se comprueba su estado posterior y deja una evidencia que se puede verificar en el propio equipo.

## Público objetivo
- Técnicos y operadores de TI que administran equipos Windows remotos y necesitan demostrar cada intervención.
- Responsables de soporte y auditoría que deben comprobar, con archivos físicos en el equipo, qué se hizo, quién lo hizo y cuándo.

## Beneficios
- **Resultados verificables, no mensajes**: diferencia la operación *ejecutada* de la *verificada* (estado del servicio, hash de archivos, puerto en escucha).
- **Evidencias en BOSGAME**: `actividad.csv`, `identificacion.txt`, evidencias e informe HTML con SHA-256, sincronizados sin duplicar aunque falle la red.
- **Seguridad por diseño**: comandos con plantillas fijas y `-EncodedCommand`, rutas validadas en cliente y servidor (sin escapar de la carpeta personal ni seguir enlaces), contraseña solo en el Administrador de credenciales, huella SSH confirmada.
- **Diagnóstico guiado del puerto de práctica**: relaciona puerto, PID y servicio, exige ver la instrucción antes de ejecutarla, detecta reinicios automáticos y solo declara «laboratorio listo» cuando todo pasa.
- **Transferencias medidas**: velocidad, ETA y tiempos reales, con cancelación y archivos parciales claramente identificados.
- **Configurable sin tocar código**: IP, puertos, rango, servicios y rutas llegan desde la configuración.

## Limitaciones reales
- Requiere **OpenSSH Server** en BOSGAME; WinRM no está implementado (la arquitectura lo permite añadir detrás de `RemoteBackend`).
- Administrar servicios exige una **cuenta administradora** en BOSGAME.
- Las pruebas de conectividad y puertos son **TCP/ICMP desde el cliente**: un firewall que descarta paquetes produce resultados «indeterminados», que la aplicación no interpreta como cierre.
- Las sondas del cliente (ICMP y TCP) usan solo **IPv4**.
- Un solo cliente por carpeta personal a la vez: dos clientes sincronizando simultáneamente el mismo `actividad.csv` no están coordinados.
- Respaldos limitados por el tamaño de la carpeta personal y el espacio libre; usa zip estándar (sin cifrado).
- El ejecutable no tiene **firma digital**: Windows SmartScreen puede advertir en el primer uso.
- Ejecutable de ~57 MiB porque incluye el intérprete de Python y Qt.
- Interfaz solo en español y en tema claro.
