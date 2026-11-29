<#
.SYNOPSIS
    Crea o elimina un servicio de práctica en BOSGAME para ensayar las acciones 14 y 15 de CoreSync.

.DESCRIPTION
    Compila con Add-Type un servicio Windows mínimo en C# (ServiceBase + TcpListener) que escucha en el
    puerto indicado y responde una línea de texto a cada conexión. Lo registra como servicio, abre una regla
    de firewall de entrada para ese puerto y lo inicia.

    Con -AutoReinicio, el Administrador de servicios reinicia el proceso 1 s después de que termine de forma
    inesperada (p. ej. con Stop-Process). Así se puede ensayar el caso "el proceso se reinicia
    automáticamente" de la acción 15: terminar el PID no basta y hay que detener el servicio.

    Ejecutar en BOSGAME en un PowerShell como administrador. Solo para ensayos: en la evaluación se usan el
    servicio y el puerto que indique el docente.

.EXAMPLE
    .\servicio_practica.ps1 -Accion Instalar -Puerto 8005
    .\servicio_practica.ps1 -Accion Instalar -Puerto 8005 -AutoReinicio
    .\servicio_practica.ps1 -Accion Estado
    .\servicio_practica.ps1 -Accion Desinstalar
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Instalar', 'Desinstalar', 'Estado')][string]$Accion,
    [ValidatePattern('^[A-Za-z0-9_.\-]{1,80}$')][string]$Nombre = 'CoreSyncPractica',
    [ValidateRange(1, 65535)][int]$Puerto = 8005,
    [switch]$AutoReinicio
)
$ErrorActionPreference = 'Stop'

$carpeta = Join-Path $env:ProgramData $Nombre
$exe = Join-Path $carpeta "$Nombre.exe"
$regla = "$Nombre-TCP"

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Ejecuta este script en un PowerShell abierto como administrador.'
    }
}

function Show-Estado {
    $s = Get-Service -Name $Nombre -ErrorAction SilentlyContinue
    if (-not $s) { Write-Host "El servicio $Nombre no está instalado."; return }
    $w = Get-CimInstance Win32_Service -Filter "Name='$Nombre'"
    Write-Host ("Servicio : {0} ({1}), inicio {2}, PID {3}" -f $s.Name, $s.Status, $s.StartType, $w.ProcessId)
    Write-Host ("Ejecutable: {0}" -f $w.PathName)
    $l = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -eq $w.ProcessId -and $w.ProcessId })
    Write-Host ("Escucha  : {0}" -f $(if ($l) { ($l | ForEach-Object { "$($_.LocalAddress):$($_.LocalPort)" }) -join ', ' } else { 'ningún puerto' }))
    $f = Get-NetFirewallRule -Name $regla -ErrorAction SilentlyContinue
    Write-Host ("Firewall : {0}" -f $(if ($f) { "regla $regla habilitada=$($f.Enabled)" } else { 'sin regla' }))
}

$codigo = @'
using System;
using System.Net;
using System.Net.Sockets;
using System.ServiceProcess;
using System.Text;
using System.Threading;

public class CoreSyncPracticeService : ServiceBase {
    private TcpListener listener;
    private readonly int port;

    public CoreSyncPracticeService(string name, int port) {
        this.ServiceName = name;
        this.port = port;
        this.CanStop = true;
    }

    protected override void OnStart(string[] args) {
        listener = new TcpListener(IPAddress.Any, port);
        listener.Start();
        Thread t = new Thread(Loop);
        t.IsBackground = true;
        t.Start();
    }

    private void Loop() {
        try {
            while (true) {
                TcpClient c = listener.AcceptTcpClient();
                try {
                    byte[] msg = Encoding.ASCII.GetBytes("CoreSync servicio de practica " + ServiceName + "\r\n");
                    c.GetStream().Write(msg, 0, msg.Length);
                } catch { }
                c.Close();
            }
        } catch { }  // listener.Stop() interrumpe AcceptTcpClient
    }

    protected override void OnStop() {
        try { listener.Stop(); } catch { }
    }

    public static void Main(string[] args) {
        string name = args.Length > 0 ? args[0] : "CoreSyncPractica";
        int port = 8005;
        if (args.Length > 1) { int.TryParse(args[1], out port); }
        ServiceBase.Run(new CoreSyncPracticeService(name, port));
    }
}
'@

switch ($Accion) {
    'Estado' { Show-Estado }

    'Instalar' {
        Assert-Admin
        if (Get-Service -Name $Nombre -ErrorAction SilentlyContinue) {
            throw "El servicio $Nombre ya existe. Usa -Accion Desinstalar antes de reinstalarlo."
        }
        $ocupado = Get-NetTCPConnection -State Listen -LocalPort $Puerto -ErrorAction SilentlyContinue
        if ($ocupado) { throw "El puerto $Puerto ya está en uso por el PID $($ocupado[0].OwningProcess)." }

        New-Item -ItemType Directory -Force -Path $carpeta | Out-Null
        Add-Type -TypeDefinition $codigo -OutputAssembly $exe -OutputType ConsoleApplication `
                 -ReferencedAssemblies System.ServiceProcess
        Write-Host "Compilado: $exe"

        New-Service -Name $Nombre -BinaryPathName "`"$exe`" $Nombre $Puerto" -DisplayName "CoreSync - servicio de práctica ($Puerto)" `
                    -Description "Servicio de ensayo para CoreSync. Escucha en TCP $Puerto." -StartupType Manual | Out-Null
        if ($AutoReinicio) {
            & sc.exe failure $Nombre reset= 0 actions= restart/1000/restart/1000/restart/1000 | Out-Null
            Write-Host 'Reinicio automático activado: el proceso vuelve a arrancar 1 s después de terminarlo.'
        }
        New-NetFirewallRule -Name $regla -DisplayName "CoreSync práctica TCP $Puerto" -Direction Inbound `
                            -Protocol TCP -LocalPort $Puerto -Action Allow | Out-Null
        Start-Service -Name $Nombre
        Show-Estado
        Write-Host "`nEn CoreSync configura: servicio de práctica = $Nombre, puerto de práctica = $Puerto."
    }

    'Desinstalar' {
        Assert-Admin
        $s = Get-Service -Name $Nombre -ErrorAction SilentlyContinue
        if ($s) {
            & sc.exe failure $Nombre reset= 0 actions= '""' | Out-Null   # evita que se reinicie al detenerlo
            if ($s.Status -ne 'Stopped') { Stop-Service -Name $Nombre -Force }
            & sc.exe delete $Nombre | Out-Null
            Write-Host "Servicio $Nombre eliminado."
        }
        Remove-NetFirewallRule -Name $regla -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $carpeta) {
            Start-Sleep -Milliseconds 500
            Remove-Item -LiteralPath $carpeta -Recurse -Force
        }
        Write-Host 'Escenario de práctica eliminado.'
    }
}
