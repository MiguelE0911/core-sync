<#
.SYNOPSIS
  Prepara un equipo Windows de PRUEBAS para que imite a BOSGAME-SRV del semestral:
  PSRP/WinRM (5985), SMB (445), usuario sin privilegios y el servicio autorizado en 18080.

.DESCRIPTION
  Idempotente: se puede ejecutar varias veces. Requiere PowerShell como administrador.
  La contraseña de la cuenta de práctica se pasa al ejecutar (-Clave) y NO se guarda en ningún archivo.

  - Usuario local sin administrador (por defecto «Semestral»), en «Usuarios de administración remota»
    (SID S-1-5-32-580), con acceso al PowerShell remoto.
  - WinRM habilitado (HTTP 5985, mensajes cifrados con NTLM/Negotiate; no se permite tráfico sin cifrar).
  - C:\Laboratorio compartida como «Laboratorio» (modificar) y C:\EvaluacionSemestral como
    «EvaluacionSemestral» (solo lectura), con la regla de firewall de uso compartido de archivos.
  - Servicio «SemestralTCP» escuchando en 18080 (instalado con servicio_practica.ps1), inicio automático
    retrasado y permiso para que el usuario lo consulte, inicie, detenga y reinicie (solo ese servicio).

.EXAMPLE
  .\preparar_bosgame_srv.ps1 -Clave (Read-Host "Contraseña de práctica")
#>
param(
    [Parameter(Mandatory)][string]$Clave,
    [ValidatePattern('^[A-Za-z0-9_.\-]{1,20}$')][string]$Usuario = 'Semestral',
    [string]$Base = 'C:\Laboratorio',
    [string]$Evaluacion = 'C:\EvaluacionSemestral',
    [ValidatePattern('^[A-Za-z0-9_.\-]{1,80}$')][string]$Servicio = 'SemestralTCP',
    [ValidateRange(1, 65535)][int]$Puerto = 18080
)
$ErrorActionPreference = 'Stop'
$pasos = New-Object System.Collections.ArrayList
function Paso([string]$texto) { [void]$pasos.Add($texto); Write-Host "· $texto" }

# 1. Usuario sin privilegios
$segura = ConvertTo-SecureString $Clave -AsPlainText -Force
$u = Get-LocalUser -Name $Usuario -ErrorAction SilentlyContinue
if (-not $u) {
    $u = New-LocalUser -Name $Usuario -Password $segura -PasswordNeverExpires -AccountNeverExpires `
        -Description 'Cuenta de práctica (sin administrador)'
    Paso "Usuario $Usuario creado"
} else {
    Set-LocalUser -Name $Usuario -Password $segura
    Paso "Usuario $Usuario ya existía (contraseña actualizada)"
}
$admins = Get-LocalGroup -SID 'S-1-5-32-544'
if (Get-LocalGroupMember -Group $admins -Member $Usuario -ErrorAction SilentlyContinue) {
    Remove-LocalGroupMember -Group $admins -Member $Usuario
    Paso "$Usuario quitado de Administradores"
}
$remotos = Get-LocalGroup -SID 'S-1-5-32-580'
if (-not (Get-LocalGroupMember -Group $remotos -Member $Usuario -ErrorAction SilentlyContinue)) {
    Add-LocalGroupMember -Group $remotos -Member $Usuario
}
Paso "$Usuario en '$($remotos.Name)'"
$sid = $u.SID.Value

# 2. WinRM (PSRP) en 5985
Enable-PSRemoting -Force -SkipNetworkProfileCheck | Out-Null
Set-Item WSMan:\localhost\Service\AllowUnencrypted -Value $false
Get-NetFirewallRule -Name 'WINRM-HTTP-In-TCP*' -ErrorAction SilentlyContinue | Enable-NetFirewallRule
Paso 'WinRM habilitado en HTTP 5985 (sin tráfico sin cifrar)'

# 3. Carpetas, permisos NTFS y recursos SMB
foreach ($d in @($Base, $Evaluacion)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
icacls $Base /grant "*${sid}:(OI)(CI)M" | Out-Null
icacls $Evaluacion /grant "*${sid}:(OI)(CI)RX" | Out-Null
$muestra = Join-Path $Evaluacion 'Entrega de prueba'
New-Item -ItemType Directory -Force -Path $muestra | Out-Null
if (-not (Test-Path (Join-Path $muestra 'instrucciones.txt'))) {
    Set-Content -Path (Join-Path $muestra 'instrucciones.txt') -Value 'Archivo de prueba para la acción 25 (ruta revelada).' -Encoding UTF8
    $bytes = New-Object byte[] (2MB); (New-Object Random 7).NextBytes($bytes)
    [IO.File]::WriteAllBytes((Join-Path $Evaluacion 'datos de evaluación.bin'), $bytes)
}
$cuenta = "$env:COMPUTERNAME\$Usuario"
if (-not (Get-SmbShare -Name 'Laboratorio' -ErrorAction SilentlyContinue)) {
    New-SmbShare -Name 'Laboratorio' -Path $Base -ChangeAccess $cuenta | Out-Null
} else { Grant-SmbShareAccess -Name 'Laboratorio' -AccountName $cuenta -AccessRight Change -Force | Out-Null }
if (-not (Get-SmbShare -Name 'EvaluacionSemestral' -ErrorAction SilentlyContinue)) {
    New-SmbShare -Name 'EvaluacionSemestral' -Path $Evaluacion -ReadAccess $cuenta | Out-Null
} else { Grant-SmbShareAccess -Name 'EvaluacionSemestral' -AccountName $cuenta -AccessRight Read -Force | Out-Null }
Enable-NetFirewallRule -Group '@FirewallAPI.dll,-28502' -ErrorAction SilentlyContinue   # Compartir archivos e impresoras
Paso "Recursos \\$env:COMPUTERNAME\Laboratorio (modificar) y \\$env:COMPUTERNAME\EvaluacionSemestral (lectura)"

# 4. Servicio autorizado
$script = Join-Path $PSScriptRoot 'servicio_practica.ps1'
if (-not (Get-Service -Name $Servicio -ErrorAction SilentlyContinue)) {
    & $script -Accion Instalar -Nombre $Servicio -Puerto $Puerto | Out-Null
}
sc.exe config $Servicio start= delayed-auto | Out-Null
$sd = (sc.exe sdshow $Servicio | Where-Object { $_ }) -join ''
$ace = "(A;;CCLCSWRPWPDTLOCRRC;;;$sid)"
if ($sd -notlike "*$sid*") {
    $nuevo = if ($sd -match 'S:') { $sd -replace 'S:', "${ace}S:" } else { $sd + $ace }
    sc.exe sdset $Servicio $nuevo | Out-Null
}
if ((Get-Service $Servicio).Status -ne 'Running') { Start-Service $Servicio }
Paso "$Servicio en $Puerto, inicio automático retrasado; $Usuario puede consultarlo, iniciarlo y detenerlo"

[pscustomobject]@{
    equipo = $env:COMPUTERNAME; usuario = $cuenta; winrm = (Get-Service WinRM).Status.ToString()
    recursos = @(Get-SmbShare -Name 'Laboratorio', 'EvaluacionSemestral' | ForEach-Object { "$($_.Name) -> $($_.Path)" })
    servicio = (Get-Service $Servicio).Status.ToString()
    escucha = @(Get-NetTCPConnection -State Listen -LocalPort 5985, 445, $Puerto -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty LocalPort -Unique)
    pasos = $pasos
} | ConvertTo-Json -Depth 4
