"""Plantillas PowerShell seguras.

- Los parámetros se insertan como literales de comilla simple escapados
  (`ps_str`), nunca concatenando texto del usuario sin escapar.
- El script completo se envía por stdin (UTF-8 en base64) a un arranque corto:
  evita problemas de comillas con cmd.exe (shell por defecto de OpenSSH en
  Windows) y su límite de 8191 caracteres por línea de comandos.
- El script se envuelve para devolver siempre JSON: {ok, data} o {ok, error}.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

# PowerShell también trata como comilla simple estas variantes tipográficas.
_SINGLE_QUOTES = ("'", "‘", "’", "‚", "‛")


def ps_str(value: str) -> str:
    """Convierte un texto en literal PowerShell de comilla simple."""
    if "\x00" in value:
        raise ValueError("El valor contiene un carácter nulo.")
    out = value
    for q in _SINGLE_QUOTES:
        out = out.replace(q, q + q)
    return f"'{out}'"


def ps_int(value: int) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("Se esperaba un entero.")
    return str(value)


def ps_str_array(values: list[str]) -> str:
    return "@(" + ",".join(ps_str(v) for v in values) + ")"


# Segunda capa de validación de rutas (la primera es core.paths en el cliente):
# la ruta efectiva debe quedar dentro de $Root y ningún componente existente
# puede ser un enlace (junction/symlink) que la saque de allí.
PS_INSIDE_FN = r"""
function Resolve-Inside([string]$Root, [string]$Path) {
    $r = [IO.Path]::GetFullPath($Root).TrimEnd('\')
    $f = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if (-not ($f.Equals($r, [StringComparison]::OrdinalIgnoreCase) -or
              $f.StartsWith($r + '\', [StringComparison]::OrdinalIgnoreCase))) {
        throw "Ruta fuera de la carpeta permitida: $f"
    }
    $p = $f
    while ($p.Length -gt $r.Length) {
        if (Test-Path -LiteralPath $p) {
            if ((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw "La ruta contiene un enlace (junction o symlink) y no se sigue: $p"
            }
        }
        $p = [IO.Path]::GetDirectoryName($p)
    }
    $f
}
"""

_WRAPPER = """$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {{
    $__data = & {{
{body}
    }}
    [pscustomobject]@{{ ok = $true; data = $__data }} | ConvertTo-Json -Depth 8 -Compress
}} catch {{
    [pscustomobject]@{{
        ok = $false
        error = $_.Exception.Message
        category = [string]$_.CategoryInfo.Category
        exception = $_.Exception.GetType().FullName
    }} | ConvertTo-Json -Compress
    exit 1
}}"""


def wrap(body: str) -> str:
    indented = "\n".join("        " + line for line in body.strip("\n").splitlines())
    return _WRAPPER.format(body=indented)


# Arranque fijo y corto: lee el script (base64, ASCII) desde la entrada estándar y lo ejecuta.
# El shell por defecto de OpenSSH en Windows es cmd.exe, que limita la línea de comandos a
# 8191 caracteres; con -EncodedCommand (UTF-16 + base64) los scripts largos no cabían.
_STUB = (
    "$b=[Console]::In.ReadToEnd();"
    "& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b))))"
)


def bootstrap_command() -> str:
    """Línea de comando (corta y constante) que ejecuta el script recibido por stdin."""
    b64 = base64.b64encode(_STUB.encode("utf-16-le")).decode("ascii")
    return (
        "powershell.exe -NoLogo -NoProfile -NonInteractive "
        "-ExecutionPolicy Bypass -EncodedCommand " + b64
    )


def encode_payload(script: str) -> bytes:
    """Script completo para enviar por stdin: UTF-8 en base64, solo ASCII (sin problemas de consola)."""
    return base64.b64encode(script.encode("utf-8"))


@dataclass
class PSResult:
    script: str          # cuerpo legible (lo que se muestra al usuario)
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    ok: bool = False
    data: Any = None
    error: str = ""

    @classmethod
    def parse(cls, script: str, exit_code: int, stdout: str, stderr: str, duration_s: float) -> "PSResult":
        res = cls(script, exit_code, stdout, stderr, duration_s)
        payload = _last_json_line(stdout)
        if payload is None:
            res.error = _clean_stderr(stderr) or f"Respuesta no reconocida (código {exit_code})."
            return res
        res.ok = bool(payload.get("ok")) and exit_code == 0
        res.data = payload.get("data")
        if not res.ok:
            res.error = payload.get("error") or _clean_stderr(stderr) or f"Falló con código {exit_code}."
        return res


def _last_json_line(stdout: str) -> dict | None:
    for line in reversed(stdout.strip().splitlines()):
        line = line.strip().lstrip("﻿")
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                return None
    return None


def _clean_stderr(stderr: str) -> str:
    # PowerShell puede emitir registros CLIXML; se descartan para mostrar algo legible.
    lines = [l for l in stderr.splitlines() if l.strip() and not l.startswith("#< CLIXML") and not l.startswith("<Objs")]
    return "\n".join(lines).strip()


def as_list(value: Any) -> list:
    """ConvertTo-Json desenvuelve arreglos de un elemento; esto lo normaliza."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]
