"""Acciones obligatorias del semestral (para el informe y la matriz).

La acción 15 se eliminó del semestral: se conserva la numeración original (24 acciones).
"""
from __future__ import annotations

ACTIONS: dict[int, tuple[str, str]] = {  # número → (nombre, grupo)
    1: ("Configurar acceso", "Base"),
    2: ("Identificar al operador", "Base"),
    3: ("Conectar y desconectar", "Base"),
    4: ("Preparar la carpeta personal", "Base"),
    5: ("Consultar información del sistema", "Monitoreo"),
    6: ("Consultar uso de CPU", "Monitoreo"),
    7: ("Consultar uso de RAM", "Monitoreo"),
    8: ("Consultar almacenamiento", "Monitoreo"),
    9: ("Consultar procesos", "Monitoreo"),
    10: ("Consultar configuración de red", "Red y servicios"),
    11: ("Comprobar conectividad con BOSGAME", "Red y servicios"),
    12: ("Examinar puertos TCP autorizados", "Red y servicios"),
    13: ("Consultar servicios", "Red y servicios"),
    14: ("Administrar un servicio de práctica", "Red y servicios"),
    16: ("Explorar la carpeta personal", "Archivos"),
    17: ("Crear una subcarpeta", "Archivos"),
    18: ("Enviar un archivo a BOSGAME", "Archivos"),
    19: ("Descargar un archivo de BOSGAME", "Archivos"),
    20: ("Copiar un archivo en BOSGAME", "Archivos"),
    21: ("Crear un respaldo", "Mantenimiento"),
    22: ("Restaurar un respaldo", "Mantenimiento"),
    23: ("Analizar y limpiar temporales de práctica", "Mantenimiento"),
    24: ("Guardar historial y generar el informe", "Historial"),
    25: ("Recuperar un archivo desde una ruta revelada", "Archivos"),
}

REMOVED = {15: "Diagnosticar, cerrar y restaurar el puerto de práctica"}  # eliminada del semestral
TOTAL = len(ACTIONS)  # 24
