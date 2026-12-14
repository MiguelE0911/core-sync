"""Informe HTML autocontenido (acción 24).

Se genera a partir de las filas del historial (actividad.csv). Todo valor se
escapa con html.escape: los mensajes pueden contener texto procedente de
BOSGAME (nombres de archivo, salidas de comandos).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import escape

from core.actions import ACTIONS, TOTAL


@dataclass
class ReportContext:
    app: str
    student_name: str
    student_group: str
    student_id: str
    session_id: str
    host: str
    address: str
    scope: str            # "Sesión actual" o "Todas las sesiones"
    generated_at: datetime


_CSS = """
:root { --navy:#0B1F33; --teal:#0F766E; --ok:#15803D; --warn:#B45309; --err:#B91C1C; --muted:#64748B;
        --border:#D9E2EC; --bg:#F4F7FA; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Inter, Arial, sans-serif; color:#1E293B; background:var(--bg); margin:0; font-size:13px; }
header { background:var(--navy); color:white; padding:20px 28px; }
header h1 { margin:0 0 4px; font-size:22px; }
header p { margin:2px 0; color:#CBD5E1; }
main { padding:20px 28px; max-width:1400px; }
section { background:white; border:1px solid var(--border); border-radius:8px; padding:14px 18px; margin-bottom:16px; }
h2 { font-size:16px; color:var(--teal); margin:0 0 10px; }
table { border-collapse:collapse; width:100%; }
th, td { text-align:left; padding:5px 8px; border-bottom:1px solid var(--border); vertical-align:top; }
th { background:var(--bg); font-weight:600; position:sticky; top:0; }
td.num { text-align:right; }
.kpis { display:flex; flex-wrap:wrap; gap:12px; }
.kpi { border:1px solid var(--border); border-radius:8px; padding:10px 14px; min-width:150px; }
.kpi b { display:block; font-size:22px; }
.ok { color:var(--ok); font-weight:600; } .warn { color:var(--warn); font-weight:600; }
.err { color:var(--err); font-weight:600; } .muted { color:var(--muted); }
code, .mono { font-family: Consolas, "Cascadia Mono", monospace; font-size:12px; word-break:break-all; }
@media print { body { background:white; } section { break-inside:avoid; border:none; } th { position:static; } }
"""

_STATUS_CLASS = {"verificado": "ok", "ejecutado": "warn", "error": "err", "no ejecutado": "muted"}


def _e(value) -> str:
    return escape(str(value if value is not None else ""))


def _when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return iso or ""


def action_matrix(rows: list[dict]) -> list[dict]:
    """Una fila por acción obligatoria (numeración original, sin la 15): registros, verificadas, errores y último resultado."""
    by_action: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        try:
            by_action[int(r["accion"])].append(r)
        except (KeyError, ValueError):
            continue
    out = []
    for n, (name, group) in ACTIONS.items():
        rs = sorted(by_action.get(n, []), key=lambda r: r.get("inicio", ""))
        verified = sum(1 for r in rs if r.get("resultado") == "verificado")
        errors = sum(1 for r in rs if r.get("resultado") == "error")
        last = rs[-1] if rs else None
        evidence = next((r["evidencia"] for r in reversed(rs) if r.get("evidencia")), "")
        state = ("Sin registros" if not rs else "Demostrada" if verified else
                 "Solo errores" if errors == len(rs) else "Sin verificar")
        out.append({"accion": n, "nombre": name, "grupo": group, "registros": len(rs), "verificadas": verified,
                    "errores": errors, "ultimo": last, "evidencia": evidence, "estado": state})
    return out


def build_html(ctx: ReportContext, rows: list[dict], pending: set[str]) -> str:
    matrix = action_matrix(rows)
    total = len(rows)
    verified = sum(1 for r in rows if r.get("resultado") == "verificado")
    executed = sum(1 for r in rows if r.get("resultado") == "ejecutado")
    errors = [r for r in rows if r.get("resultado") == "error" or r.get("error")]
    evidences = [r for r in rows if r.get("evidencia")]
    pend = sum(1 for r in rows if r.get("op_id") in pending)
    demonstrated = sum(1 for m in matrix if m["estado"] == "Demostrada")
    sessions = sorted({r.get("sesion", "") for r in rows if r.get("sesion")})

    p: list[str] = []
    a = p.append
    a(f"<!doctype html><html lang='es'><head><meta charset='utf-8'>"
      f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
      f"<title>Informe CoreSync · {_e(ctx.student_id)}</title><style>{_CSS}</style></head><body>")
    a(f"<header><h1>Informe de operaciones · {_e(ctx.app)}</h1>"
      f"<p>Operador: {_e(ctx.student_name)} · grupo {_e(ctx.student_group)} · identificador <b>{_e(ctx.student_id)}</b></p>"
      f"<p>Equipo remoto {_e(ctx.host)} ({_e(ctx.address)}) · alcance: {_e(ctx.scope)} · "
      f"sesión actual <span class='mono'>{_e(ctx.session_id)}</span></p>"
      f"<p>Generado el {ctx.generated_at:%Y-%m-%d %H:%M:%S} ({_e(ctx.generated_at.tzname())})</p></header><main>")

    a("<section><h2>Resumen</h2><div class='kpis'>")
    for label, value, cls in [("Operaciones", total, ""), ("Verificadas", verified, "ok"),
                              ("Ejecutadas sin verificar", executed, "warn"), ("Con error", len(errors), "err"),
                              ("Acciones demostradas", f"{demonstrated}/{TOTAL}", "ok"),
                              ("Evidencias", len(evidences), ""), ("Pendientes de sincronizar", pend, "warn" if pend else "ok")]:
        a(f"<div class='kpi'><span class='muted'>{_e(label)}</span><b class='{cls}'>{_e(value)}</b></div>")
    a("</div>")
    if len(sessions) > 1:
        a(f"<p class='muted'>Sesiones incluidas: {_e(', '.join(sessions))}</p>")
    a("<p class='muted'>«Verificada» significa que, además de ejecutarse, se comprobó el estado real posterior en "
      "BOSGAME. «Ejecutada» indica que la instrucción se realizó pero la comprobación no fue concluyente.</p></section>")

    a(f"<section><h2>Matriz de las {TOTAL} acciones</h2><table><tr><th>N.º</th><th>Acción</th><th>Grupo</th>"
      "<th>Registros</th><th>Verificadas</th><th>Errores</th><th>Estado</th><th>Último resultado</th>"
      "<th>Evidencia</th></tr>")
    for m in matrix:
        cls = {"Demostrada": "ok", "Sin verificar": "warn", "Solo errores": "err"}.get(m["estado"], "muted")
        last = m["ultimo"]
        last_txt = (f"{_when(last['inicio'])} · {_e(last['resultado'])} · {_e(last.get('error') or last.get('mensaje'))}"
                    if last else "—")
        a(f"<tr><td class='num'>{m['accion']}</td><td>{_e(m['nombre'])}</td><td>{_e(m['grupo'])}</td>"
          f"<td class='num'>{m['registros']}</td><td class='num'>{m['verificadas']}</td><td class='num'>{m['errores']}</td>"
          f"<td class='{cls}'>{_e(m['estado'])}</td><td>{last_txt}</td><td class='mono'>{_e(m['evidencia'])}</td></tr>")
    a("</table></section>")

    a(f"<section><h2>Errores ({len(errors)})</h2>")
    if errors:
        a("<table><tr><th>Inicio</th><th>Acción</th><th>Error</th><th>op_id</th></tr>")
        for r in errors:
            a(f"<tr><td>{_when(r.get('inicio'))}</td><td>{_e(r.get('accion'))} · {_e(r.get('nombre_accion'))}</td>"
              f"<td class='err'>{_e(r.get('error'))}</td><td class='mono'>{_e(r.get('op_id'))}</td></tr>")
        a("</table>")
    else:
        a("<p class='muted'>Sin errores registrados.</p>")
    a("</section>")

    a(f"<section><h2>Evidencias ({len(evidences)})</h2>")
    if evidences:
        a("<table><tr><th>Inicio</th><th>Acción</th><th>Evidencia</th><th>Resultado</th></tr>")
        for r in evidences:
            a(f"<tr><td>{_when(r.get('inicio'))}</td><td>{_e(r.get('accion'))} · {_e(r.get('nombre_accion'))}</td>"
              f"<td class='mono'>{_e(r.get('evidencia'))}</td>"
              f"<td class='{_STATUS_CLASS.get(r.get('resultado'), '')}'>{_e(r.get('resultado'))}</td></tr>")
        a("</table>")
    else:
        a("<p class='muted'>Sin evidencias registradas.</p>")
    a("</section>")

    a(f"<section><h2>Operaciones ({total})</h2><table><tr><th>Inicio</th><th>Fin</th><th>Acción</th>"
      "<th>Resultado</th><th>Ejecutada</th><th>Verificada</th><th>Origen</th><th>Destino</th><th>Mensaje / error</th>"
      "<th>Parámetros</th><th>Sincronizada</th><th>op_id</th></tr>")
    for r in sorted(rows, key=lambda r: r.get("inicio", "")):
        synced = "pendiente" if r.get("op_id") in pending else "sí"
        a(f"<tr><td>{_when(r.get('inicio'))}</td><td>{_when(r.get('fin'))}</td>"
          f"<td>{_e(r.get('accion'))} · {_e(r.get('nombre_accion'))}</td>"
          f"<td class='{_STATUS_CLASS.get(r.get('resultado'), '')}'>{_e(r.get('resultado'))}</td>"
          f"<td class='{'ok' if r.get('ejecutada') == 'sí' else 'muted'}'>{_e(r.get('ejecutada'))}</td>"
          f"<td class='{'ok' if r.get('verificada') == 'sí' else 'muted'}'>{_e(r.get('verificada'))}</td>"
          f"<td class='mono'>{_e(r.get('origen'))}</td><td class='mono'>{_e(r.get('destino'))}</td>"
          f"<td>{_e(r.get('mensaje'))}{'<br><span class=err>' + _e(r.get('error')) + '</span>' if r.get('error') else ''}</td>"
          f"<td class='mono'>{_e(r.get('parametros'))}</td>"
          f"<td class='{'warn' if synced == 'pendiente' else 'ok'}'>{synced}</td><td class='mono'>{_e(r.get('op_id'))}</td></tr>")
    a("</table></section>")
    a("<p class='muted'>Generado por CoreSync. Las contraseñas nunca se registran en el historial ni en este informe.</p>")
    a("</main></body></html>")
    return "".join(p)
