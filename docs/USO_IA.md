# Registro del uso de inteligencia artificial

> Plantilla. El enunciado pide: «Si utiliza IA, documentar sus aportes, verificar el código y poder explicarlo y modificarlo durante la defensa, conforme a las normas del curso». Completa cada sección con tus propias palabras.

## 1. Herramientas utilizadas
| Herramienta | Versión / modelo | Para qué se usó | Periodo |
|---|---|---|---|
|  |  |  |  |

## 2. Aportes por fase
| Fase | Qué se pidió a la herramienta | Qué produjo | Qué se aceptó, modificó o descartó y por qué |
|---|---|---|---|
| 0 · Plan |  |  |  |
| 1 · Base (1–4) |  |  |  |
| 2 · Monitoreo (5–9) |  |  |  |
| 3 · Red y servicios (10–15) |  |  |  |
| 4 · Archivos y mantenimiento (16–23, 25) |  |  |  |
| 5 · Historial e informe (24) |  |  |  |
| 6 · Identidad y entrega |  |  |  |

## 3. Verificación realizada
- Pruebas automáticas ejecutadas (`.venv\Scripts\python -m pytest -q`): resultado y fecha.
- Pruebas manuales contra BOSGAME (referencia a `docs/MATRIZ_25_ACCIONES.md`).
- Revisión de código hecha personalmente (módulos revisados, errores encontrados y corregidos).

## 4. Partes que puedo explicar y modificar en la defensa
| Tema | Archivo(s) | Explicación breve con mis palabras |
|---|---|---|
| Ejecución remota segura (`-EncodedCommand`, `ps_str`) | `remote/ps.py` |  |
| Validación de rutas en dos capas | `core/paths.py`, `remote/ps.py` (`Resolve-Inside`) |  |
| Ciclo del puerto de práctica | `ops/port_lab.py` |  |
| Transferencias, integridad y cancelación | `core/transfer.py`, `ops/files.py` |  |
| Respaldo con manifiesto y restauración verificada | `ops/backup.py` |  |
| Sincronización idempotente del historial | `ops/history.py` |  |

## 5. Decisiones propias
Decisiones de diseño tomadas por el estudiante (y alternativas descartadas).

## 6. Limitaciones y riesgos detectados
Errores o sugerencias incorrectas de la herramienta que hubo que corregir.
