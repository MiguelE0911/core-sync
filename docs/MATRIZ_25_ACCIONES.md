# Matriz de las 25 acciones — CoreSync 1.0.0

Cómo usar esta matriz:
- Las columnas **Resultado obtenido**, **Evidencia** y **Estado** se rellenan durante la prueba contra **BOSGAME**. El valor inicial es «Pendiente».
- El informe HTML (Historial e informes → «Generar informe») genera automáticamente una matriz de estado por acción a partir del historial real, con la última evidencia de cada una. Sirve de apoyo para completar esta tabla.
- Verifica siempre el **estado real del destino** (Explorador, `services.msc`, `netstat -ano`, `Get-FileHash`), no solo el mensaje de la aplicación.
- La columna **Prueba automática** indica qué prueba de `tests/` cubre la lógica con las mismas plantillas PowerShell, ejecutadas contra el equipo local.

Estados: ✔ Verificado · ◐ Ejecutado sin verificar · ✖ Falló · – Pendiente

## Acciones

| N.º | Acción | Precondición | Entrada | Resultado esperado | Resultado obtenido | Evidencia | Estado | Prueba automática |
|---|---|---|---|---|---|---|---|---|
| 1 | Configurar acceso | — | Nombre, IP, puerto, usuario, contraseña, parámetros del laboratorio | Config guardada y releída; contraseña solo en el Administrador de credenciales; entradas inválidas rechazadas | Pendiente | `%APPDATA%\CoreSync\config.json` sin contraseña; historial acción 1 | – | `test_config_and_log` |
| 2 | Identificar al operador | Conectado, carpeta preparada | Nombre, grupo, identificador | `identificacion.txt` con la sesión; `session_id` en cada registro | Pendiente | `<carpeta>\identificacion.txt` | – | `test_identification_*` |
| 3 | Conectar y desconectar | BOSGAME con OpenSSH | Credenciales | Conecta tras confirmar la huella; nombre de equipo comprobado; desconectar libera la sesión | Pendiente | Historial acción 3 | – | Manual (requiere SSH real); el canal PowerShell lo cubre `test_ps`; «Probar conexión»: `test_connection_test` |
| 4 | Preparar carpeta personal | Conectado, id válido | Carpeta base + id | Crea las 6 subcarpetas y `actividad.csv`; conserva lo existente | Pendiente | Árbol en BOSGAME | – | `test_prepare_creates_and_preserves` |
| 5 | Información del sistema | Conectado | — | Equipo, SO, CPU, memoria; vacíos como «No disponible» | Pendiente | Captura + historial | – | `test_system_info` |
| 6 | Uso de CPU | Conectado | Intervalo | % entre dos muestras con hora; varía con la carga de prueba | Pendiente | Captura con y sin carga | – | `test_cpu_in_range`, `test_processes_and_cpu_load_marker` |
| 7 | Uso de RAM | Conectado | — | Total, usada y disponible en GiB con su fuente | Pendiente | Captura + Administrador de tareas | – | `test_ram` |
| 8 | Almacenamiento | Conectado | — | Unidades fijas con capacidad, usado y libre; contraste con Get-Volume | Pendiente | Captura + Explorador | – | `test_storage_has_system_drive` |
| 9 | Procesos | Conectado | Filtro | Lista con CPU % y memoria; localiza el proceso de prueba | Pendiente | Captura | – | `test_processes_and_cpu_load_marker` |
| 10 | Configuración de red | Conectado | — | Interfaces con IP, máscara, MAC, puerta de enlace y DNS; varias interfaces | Pendiente | Captura + `ipconfig /all` | – | `test_network_config` |
| 11 | Conectividad | IP configurada | — | Método, respuesta y tiempo; veredicto con color; sin respuesta ≠ apagado | Pendiente | Captura | – | `test_netprobe` (ICMP/TCP) |
| 12 | Puertos TCP autorizados | IP y rango configurados | Rango | Solo el rango; aceptado / rechazado / indeterminado; contraste remoto | Pendiente | Captura + `netstat -ano` | – | `test_scan_with_remote_contrast`, `test_scan_only_authorized_range` |
| 13 | Servicios | Conectado, lista definida | Lista definida por el administrador | Nombre y estado real; inexistentes indicados | Pendiente | Captura + `services.msc` | – | `test_query_services_with_missing`, `test_list_all_services`, `test_service_picker` |
| 14 | Administrar servicio de práctica | Cuenta administradora, servicio configurado | Iniciar / detener / reiniciar | Estado posterior comprobado; reinicio cambia el PID; las tres demostradas | Pendiente | `services.msc` + historial | – | `test_manage_service_requires_configured_service`, `test_service_body_rejects_injection`, manual |
| 15 | Puerto de práctica | Servicio y puerto de práctica configurados | Opción del menú y parámetros | Ciclo completo: estado inicial → instrucción mostrada → cierre verificado → evidencia → restauración → «Laboratorio listo» | Pendiente | `Evidencias\*_puerto_*.txt` | – | `test_menu_cycle_terminate_and_verify`, `test_stale_pid_message_names_current_owner`, `test_closure_not_verified_while_listening`, `test_cycle_ready_only_when_everything_passes` |
| 16 | Explorar carpeta personal | Carpeta preparada | Subcarpeta | Nombres, tipos y tamaños (listado por SFTP); no sale de la carpeta ni entra en enlaces | Pendiente | Captura + Explorador | – | `test_list_and_create_subfolder`, `test_paths_cannot_escape` |
| 17 | Crear subcarpeta | Carpeta preparada | Nombre | Creada y comprobada; si existe, se informa sin borrar contenido | Pendiente | Explorador | – | `test_list_and_create_subfolder` |
| 18 | Enviar archivo | Conectado | Archivo local | Indicadores reales; SHA-256 igual; confirma antes de sobrescribir | Pendiente | `Get-FileHash` en BOSGAME | – | `test_upload_conflict_overwrite_and_empty`, `test_upload_cancel_removes_part`, `test_transfer` |
| 19 | Descargar archivo | Archivo en BOSGAME | Archivo remoto | En `Descargas` local; SHA-256 igual; incompleto queda como `.part` | Pendiente | `Get-FileHash` local | – | `test_download_unique_names` |
| 20 | Copiar en BOSGAME | Archivo en la carpeta | Origen y carpeta destino | Copia verificada por hash; original conservado; nombre existente gestionado | Pendiente | Explorador | – | `test_copy_conflicts` |
| 21 | Crear respaldo | Carpeta con archivos | Carpeta | Vista previa; zip + manifiesto en `Respaldos`; sin incluirse a sí mismo; aviso si está vacío | Pendiente | `Respaldos\*.zip` y `*.manifest.json` | – | `test_backup_and_verified_restore`, `test_backup_preview_contents_and_changes_since` |
| 22 | Restaurar respaldo | Respaldo existente | Respaldo | En `Restaurados`; originales intactos; comparación por archivo; aviso de archivos añadidos después; «Devolver al origen» opcional con SHA-256 y sin sobrescribir sin permiso | Pendiente | `Restaurados\<id>` | – | `test_backup_and_verified_restore`, `test_return_to_origin_after_restore` |
| 23 | Limpiar temporales | Archivos en `Temporales` | Selección + confirmación | Solo `Temporales`; espacio liberado real y fallos | Pendiente | Explorador antes/después | – | `test_cleanup_only_temporales` |
| 24 | Historial e informe | — | — | `actividad.csv` local y en BOSGAME sin duplicados; pendientes sincronizados (también automáticamente); informe HTML local y en `Informes` | Pendiente | `actividad.csv`, `Informes\*.html` | – | `test_history_local` |
| 25 | Ruta revelada | Ruta de origen indicada | Ruta (con espacios) | Lista carpetas y archivos; navegación sin salir de la unidad; descarga a `Recuperados`; original intacto; hash igual | Pendiente | `Recuperados\` + hash | – | `test_revealed_path`, `test_revealed_lists_folders_and_navigates` |

## Casos de aceptación exigidos

| Caso | Cómo provocarlo | Comportamiento esperado de CoreSync | Cómo verificar el estado real | Resultado obtenido | Estado |
|---|---|---|---|---|---|
| Credenciales incorrectas | Contraseña errónea al conectar | «Autenticación rechazada» con sugerencia; no queda sesión | Encabezado «Desconectado» | Pendiente | – |
| Permisos insuficientes | Usuario estándar → acción 14 | Error indicando que requiere cuenta administradora; el servicio no cambia | `Get-Service <servicio>` | Pendiente | – |
| BOSGAME sin respuesta | IP inexistente o cable desconectado | «Sin respuesta…»; Conectividad sin respuesta sin afirmar que está apagado | — | Pendiente | – |
| Ruta inexistente | Acción 25 con una ruta falsa | «La ruta no existe en BOSGAME» | `Test-Path` | Pendiente | – |
| Interrupción de transferencia | Cancelar o desconectar la red durante el envío o la descarga | Estado cancelado/error; parcial eliminado o marcado `.part`; el destino final no existe | Explorador en ambos lados | Pendiente | – |
| Archivo vacío | Enviar un archivo de 0 bytes | Completado al 100 %, sin divisiones entre cero; hash del vacío | `Get-FileHash` | Pendiente | – |
| Falta de espacio | Enviar un archivo mayor que el espacio libre (o unidad pequeña) | «Espacio insuficiente en BOSGAME» antes de transferir | `Get-PSDrive` | Pendiente | – |
| Nombre existente | Enviar o copiar un archivo con un nombre ya presente | Pregunta antes de sobrescribir / ofrece copia `(n)` | Contenido y hash del destino | Pendiente | – |
| Fallo de restauración | Modificar el zip de un respaldo y restaurar | «El zip no coincide con su manifiesto…»; no se restaura | `Restaurados` sin carpeta nueva | Pendiente | – |
