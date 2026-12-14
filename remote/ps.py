"""Plantillas PowerShell seguras.

- Los parámetros se insertan como literales de comilla simple escapados
  (`ps_str`), nunca concatenando texto del usuario sin escapar.
- El script completo se sube por SFTP a un .ps1 temporal y se ejecuta con -File:
  evita problemas de comillas con cmd.exe (shell por defecto de OpenSSH en
  Windows), su límite de 8191 caracteres por línea de comandos y los cuelgues
  del sshd de Windows con entradas grandes por stdin.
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


_WRAPPER_PSRP = """$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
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
}}"""


def wrap_psrp(body: str) -> str:
    """Envoltorio para PSRP: sin [Console] ni `exit`, que no existen o cortan la sesión remota.
    El resultado viaja como un único texto JSON en la salida del pipeline."""
    indented = "\n".join("        " + line for line in body.strip("\n").splitlines())
    return _WRAPPER_PSRP.format(body=indented)


def wrap(body: str) -> str:
    indented = "\n".join("        " + line for line in body.strip("\n").splitlines())
    return _WRAPPER.format(body=indented)


RUN_DIR = r"C:\ProgramData\CoreSync\run"   # carpeta remota de scripts temporales (se borran al terminar)


def script_command(path: str) -> str:
    """Línea de comando corta y constante en longitud: ejecuta un .ps1 ya subido a BOSGAME.

    El script NO viaja en la línea de comandos (cmd.exe limita a 8191 caracteres) ni por stdin
    (el sshd de Windows deja colgadas las entradas de más de ~4 KB): se sube por SFTP y se ejecuta con -File.
    """
    return ("powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass "
            f'-File "{path}"')


def script_bytes(script: str) -> bytes:
    """Contenido del .ps1: UTF-8 con BOM para que Windows PowerShell 5.1 lea bien tildes y ñ."""
    return b"\xef\xbb\xbf" + script.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")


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


# Alternativas SIN WMI. Una cuenta estándar conectada por PSRP (inicio de sesión de red) no puede usar
# WMI/CIM ni los contadores de rendimiento. Cada consulta intenta primero CIM y, si se le deniega, usa
# estas funciones (API de Windows vía Add-Type, registro, .NET, sc.exe y netstat), e indica la fuente.
PS_NOWMI_FN = r"""
# WMI denegado se descubre una sola vez por sesión: cada rechazo de CIM tarda segundos. En PSRP la sesión
# (runspace) se reutiliza, así que tras el primer «Acceso denegado» todo va directo a la alternativa.
function Get-CimInstance {
    if ($global:CsNoWmi) { throw 'Acceso denegado (WMI no disponible para esta cuenta)' }
    try { CimCmdlets\Get-CimInstance @args }
    catch { if ($_.Exception.Message -match 'denegado|denied|0x80070005') { $global:CsNoWmi = $true }; throw }
}
# Mismo atajo para los cmdlets basados en CIM (módulo fijo: sin Get-Command, que carga módulos y tarda segundos).
function Get-NetAdapter {
    if ($global:CsNoWmi) { throw 'Acceso denegado (WMI no disponible para esta cuenta)' }
    try { NetAdapter\Get-NetAdapter @args } catch { if ($_.Exception.Message -match 'denegado|denied') { $global:CsNoWmi = $true }; throw }
}
function Get-NetTCPConnection {
    if ($global:CsNoWmi) { throw 'Acceso denegado (WMI no disponible para esta cuenta)' }
    try { NetTCPIP\Get-NetTCPConnection @args } catch { if ($_.Exception.Message -match 'denegado|denied') { $global:CsNoWmi = $true }; throw }
}
function Get-Volume {
    if ($global:CsNoWmi) { throw 'Acceso denegado (WMI no disponible para esta cuenta)' }
    try { Storage\Get-Volume @args } catch { if ($_.Exception.Message -match 'denegado|denied') { $global:CsNoWmi = $true }; throw }
}
function Use-CsNative {
    if (-not ('CoreSync.Native' -as [type])) {
        # Sin here-string: el envoltorio indenta el cuerpo y PowerShell exige su cierre en la columna 1.
        $def = '[DllImport("kernel32.dll")] public static extern bool GetSystemTimes(out long idle, out long kernel, out long user); ' +
               '[DllImport("kernel32.dll")] public static extern bool GetPhysicallyInstalledSystemMemory(out long kb); ' +
               '[DllImport("kernel32.dll")] public static extern ulong GetTickCount64(); ' +
               '[DllImport("kernel32.dll", CharSet = CharSet.Unicode)] public static extern bool GetDiskFreeSpaceEx(string dir, out ulong avail, out ulong total, out ulong free);'
        Add-Type -Namespace CoreSync -Name Native -MemberDefinition $def
    }
}
function Get-SvcPid([string]$n) {
    try { return [int](Get-CimInstance Win32_Service -Filter "Name='$n'" -ErrorAction Stop).ProcessId } catch { }
    $m = sc.exe queryex $n | Select-String -Pattern '^\s*PID\s*:\s*(\d+)' | Select-Object -First 1
    if ($m) { [int]$m.Matches[0].Groups[1].Value } else { 0 }
}
function Get-Listeners([int[]]$ports) {
    $rows = $null
    try {
        $rows = @(Get-NetTCPConnection -State Listen -ErrorAction Stop | ForEach-Object {
            [pscustomobject]@{ puerto = [int]$_.LocalPort; direccion = $_.LocalAddress; pid = [int]$_.OwningProcess } })
    } catch {
        # netstat no depende del idioma para esto: un socket en escucha tiene como remoto 0.0.0.0:0 o [::]:0.
        $rows = @(netstat -ano | ForEach-Object {
            if ($_ -match '^\s*TCP\s+(\S+):(\d+)\s+(0\.0\.0\.0:0|\[::\]:0)\s+\S+\s+(\d+)\s*$') {
                [pscustomobject]@{ puerto = [int]$Matches[2]; direccion = $Matches[1].Trim('[', ']'); pid = [int]$Matches[4] }
            } })
    }
    @($rows | Where-Object { -not $ports -or $ports -contains $_.puerto } | ForEach-Object {
        $p = Get-Process -Id $_.pid -ErrorAction SilentlyContinue
        [pscustomobject]@{ puerto = $_.puerto; direccion = $_.direccion; pid = $_.pid
                           proceso = if ($p) { $p.ProcessName } else { $null } } } |
      Sort-Object puerto, direccion -Unique)
}
"""
