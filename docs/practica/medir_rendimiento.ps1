<#
.SYNOPSIS
    Mide cuánto tarda cada consulta que usa CoreSync en BOSGAME, para decidir dónde está el cuello de botella.

.DESCRIPTION
    Ejecutar EN BOSGAME (o por SSH desde el cliente, ver el ejemplo). Cada paso se mide con Measure-Command
    en un proceso powershell.exe nuevo, igual que hace CoreSync (cada acción arranca un PowerShell).

    - "Arranque vacío" es el coste fijo de abrir PowerShell: si es de varios segundos, el equipo
      (RAM, antivirus) es el cuello y no las consultas.
    - Los demás pasos son las consultas de las acciones 5, 7, 10, 13 y 15. Compara cada una con el arranque.

.EXAMPLE
    scp docs\practica\medir_rendimiento.ps1 bosgame@192.168.100.50:C:/Users/bosgame/
    ssh bosgame@192.168.100.50 "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\bosgame\medir_rendimiento.ps1"
#>
$ErrorActionPreference = 'Continue'

$pasos = [ordered]@{
    'Arranque vacío (powershell -NoProfile)'              = '1'
    'Acción 5 · Win32_ComputerSystem + OperatingSystem'   = 'Get-CimInstance Win32_ComputerSystem | Out-Null; Get-CimInstance Win32_OperatingSystem | Out-Null'
    'Acción 7 · Win32_OperatingSystem (RAM)'              = 'Get-CimInstance Win32_OperatingSystem | Out-Null'
    'Acción 10 · Get-NetAdapter'                          = 'Get-NetAdapter | Out-Null'
    'Acción 10 · Get-NetIPAddress'                        = 'Get-NetIPAddress | Out-Null'
    'Acción 10 · Get-NetRoute'                            = "Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Out-Null"
    'Acción 10 · Get-DnsClientServerAddress'              = 'Get-DnsClientServerAddress | Out-Null'
    'Acción 10 · alternativa Win32_NetworkAdapterConfiguration' = 'Get-CimInstance Win32_NetworkAdapterConfiguration | Out-Null'
    'Acción 13 · Get-Service (todos)'                     = 'Get-Service | Out-Null'
    'Acción 13 · Win32_Service (todos)'                   = 'Get-CimInstance Win32_Service | Out-Null'
    'Acción 15 · Get-NetTCPConnection -State Listen'      = 'Get-NetTCPConnection -State Listen | Out-Null'
}

Write-Host ("{0,-62} {1,10}" -f 'Paso', 'Segundos')
Write-Host ('-' * 74)
foreach ($nombre in $pasos.Keys) {
    $cmd = $pasos[$nombre]
    $t = Measure-Command { & powershell.exe -NoLogo -NoProfile -NonInteractive -Command $cmd | Out-Null }
    Write-Host ("{0,-62} {1,10:N1}" -f $nombre, $t.TotalSeconds)
}
Write-Host ''
Write-Host 'Si "Arranque vacío" supera ~3 s, el cuello es PowerShell/antivirus/RAM del equipo.'
Write-Host 'Para la VM de pruebas puedes excluir powershell.exe de Defender:'
Write-Host "  Add-MpPreference -ExclusionProcess 'powershell.exe'   (como administrador; solo en la VM de pruebas)"
