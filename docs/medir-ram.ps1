<#
.SYNOPSIS
Mede o consumo de memória do Pingo Desk em um cenário e mostra a deriva ao longo da amostragem.

.DESCRIPTION
Lê do próprio processo (sem depender de contadores localizados do Windows):
  * WS privado  — memória física privada residente (o número do README)
  * Commit      — memória privada comprometida
  * Pico WS     — maior working set desde que o processo iniciou
  * Handles, GDI e USER — indicadores de vazamento de recursos

A coluna "Deriva" compara a mediana da primeira metade com a da segunda metade das
amostras. Valores positivos indicam que o processo cresceu durante a medição.

Use -Aquecer para descartar o começo: no repouso, espere 5 minutos (300 s) antes
de medir, porque o Pingo devolve o working set logo após iniciar e ele volta a
crescer com o uso.

.PARAMETER Cenario
Rótulo livre do cenário (Repouso, Iniciar, Bandeja, Miniaturas, Fechado, Soak...).
Vai para o relatório e para o CSV.

.PARAMETER Amostras
Quantidade de amostras. Padrão: 12.

.PARAMETER Intervalo
Segundos entre amostras. Padrão: 5.

.PARAMETER Aquecer
Segundos de espera antes da primeira amostra. Padrão: 0.

.PARAMETER Processo
Nomes dos processos medidos. Padrão: PingoDesk e PingoDeskTaskbar.

.PARAMETER ProcessId
Mede processos específicos em vez de todos com o nome. Útil no modo de
desenvolvimento, em que o dock roda como python.exe ao lado do dev.py.

.PARAMETER Csv
Caminho do CSV com as amostras cruas. Também serve de linha de base para -CompararCom.

.PARAMETER CompararCom
CSV de uma medição anterior: mostra a diferença de mediana por processo.

.EXAMPLE
.\docs\medir-ram.ps1 -Cenario Repouso -Aquecer 300 -Csv .\docs\ram-1.4.7-repouso.csv

.EXAMPLE
.\docs\medir-ram.ps1 -Cenario Soak -Amostras 180 -Intervalo 10

.EXAMPLE
.\docs\medir-ram.ps1 -Cenario Repouso -Aquecer 300 -CompararCom .\docs\ram-1.4.5-repouso.csv
#>
param(
    [string]$Cenario = 'Atual',
    [ValidateRange(1, 2000)]
    [int]$Amostras = 12,
    [ValidateRange(1, 3600)]
    [double]$Intervalo = 5,
    [ValidateRange(0, 3600)]
    [int]$Aquecer = 0,
    [string[]]$Processo = @('PingoDesk', 'PingoDeskTaskbar'),
    [string[]]$ProcessId,
    [string]$Csv,
    [string]$CompararCom
)

$ErrorActionPreference = 'Stop'
# Os acentos do relatório dependem do console interpretar UTF-8.
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

if (-not ('PingoMem' -as [type])) {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class PingoMem {
    [StructLayout(LayoutKind.Sequential)]
    public struct PMC_EX {
        public uint cb;
        public uint PageFaultCount;
        public UIntPtr PeakWorkingSetSize;
        public UIntPtr WorkingSetSize;
        public UIntPtr QuotaPeakPagedPoolUsage;
        public UIntPtr QuotaPagedPoolUsage;
        public UIntPtr QuotaPeakNonPagedPoolUsage;
        public UIntPtr QuotaNonPagedPoolUsage;
        public UIntPtr PagefileUsage;
        public UIntPtr PeakPagefileUsage;
        public UIntPtr PrivateUsage;
    }
    [DllImport("psapi.dll", SetLastError = true)]
    public static extern bool GetProcessMemoryInfo(IntPtr process, ref PMC_EX counters, uint size);
    [DllImport("user32.dll")]
    public static extern uint GetGuiResources(IntPtr process, uint flags);
}
'@
}

function Get-Median($values) {
    $ordered = @($values | Sort-Object)
    if ($ordered.Count -eq 0) { return 0 }
    $middle = [math]::Floor($ordered.Count / 2)
    if ($ordered.Count % 2) { return $ordered[$middle] }
    return ($ordered[$middle - 1] + $ordered[$middle]) / 2
}

function Get-Sample([System.Diagnostics.Process]$Target) {
    $counters = New-Object PingoMem+PMC_EX
    $counters.cb = [uint32][System.Runtime.InteropServices.Marshal]::SizeOf($counters)
    $read = [PingoMem]::GetProcessMemoryInfo($Target.Handle, [ref]$counters, $counters.cb)
    if (-not $read) {
        throw "Não foi possível ler a memória de $($Target.ProcessName) (pid $($Target.Id))."
    }
    # O WS privado só existe nos contadores de desempenho (o nome da classe e da
    # propriedade não muda com o idioma do Windows, ao contrário do Get-Counter).
    $private = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfProc_Process `
        -Filter "IDProcess=$($Target.Id)" -Property WorkingSetPrivate -ErrorAction SilentlyContinue
    if ($null -eq $private -or $null -eq $private.WorkingSetPrivate) {
        throw "Contador de WS privado indisponível para $($Target.ProcessName) (pid $($Target.Id))."
    }
    [pscustomobject]@{
        Quando      = (Get-Date).ToString('s')
        Cenario     = $Cenario
        Processo    = $Target.ProcessName
        Pid         = $Target.Id
        WsPrivado   = [double]$private.WorkingSetPrivate
        PicoWs      = [double]$counters.PeakWorkingSetSize.ToUInt64()
        Commit      = [double]$counters.PrivateUsage.ToUInt64()
        Handles     = $Target.HandleCount
        Gdi         = [PingoMem]::GetGuiResources($Target.Handle, 0)
        User        = [PingoMem]::GetGuiResources($Target.Handle, 1)
        Threads     = $Target.Threads.Count
    }
}

function Format-Mb([double]$Bytes) {
    return ('{0:N2}' -f ($Bytes / 1MB))
}

function Get-Alvos {
    if ($ProcessId) {
        # Aceita "-ProcessId 1234,5678" tanto no console quanto por -File.
        $ids = @($ProcessId | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ })
        return @($ids | ForEach-Object { Get-Process -Id ([int]$_) -ErrorAction SilentlyContinue })
    }
    return @(Get-Process -Name $Processo -ErrorAction SilentlyContinue)
}

function Show-Contexto {
    $exe = Join-Path $env:LOCALAPPDATA 'Programs\PingoDesk\PingoDesk.exe'
    if (Test-Path $exe) {
        $item = Get-Item $exe
        $version = $item.VersionInfo.FileVersion
        $quando = $item.LastWriteTime.ToString('dd/MM/yyyy HH:mm')
        Write-Host ("  Pingo Desk: {0} (build {1})" -f ($(if ($version) { $version } else { 'sem versão' })), $quando)
    } else {
        Write-Host '  Pingo Desk: executável instalado não encontrado (rodando da fonte?)'
    }
    Write-Host ("  Windows:    {0}" -f [System.Environment]::OSVersion.Version)

    $config = Join-Path $env:APPDATA 'PingoDesk\config.json'
    if (-not (Test-Path $config)) {
        $config = Join-Path $PSScriptRoot '..\.venv\dev-data\config.json'
    }
    if (Test-Path $config) {
        $cfg = Get-Content $config -Raw | ConvertFrom-Json
        $telas = if ($cfg.all_screens) { 'todas' } else { 1 }
        $desfoque = if ($cfg.blur) { 'ligado' } else { 'desligado' }
        Write-Host ("  Config:     {0} apps, ícone {1} px, ampliação {2}, desfoque {3}, barra {4}, {5} tela(s)" -f `
            $cfg.apps.Count, $cfg.icon_size, $cfg.magnification, $desfoque, $cfg.top_bar_style, $telas)
    }
    Write-Host ("  Cenário:    {0} · {1} amostra(s) a cada {2:N0} s" -f $Cenario, $Amostras, $Intervalo)
}

# ---------------------------------------------------------------- contexto
Write-Host ''
Write-Host 'Pingo Desk · medição de memória' -ForegroundColor Cyan
Show-Contexto

$presentes = @(Get-Alvos)
if (-not $presentes) {
    $alvo = if ($ProcessId) { "-ProcessId $($ProcessId -join ', ')" } else { "-Processo $($Processo -join ', ')" }
    throw "Nenhum processo encontrado ($alvo). Abra o Pingo Desk e confira o alvo."
}
if ($presentes | Where-Object { $_.ProcessName -eq 'python' -or $_.ProcessName -eq 'pythonw' }) {
    Write-Host '  Aviso: medindo python.exe (modo de desenvolvimento), não o executável instalado.' -ForegroundColor Yellow
}

if ($Aquecer -gt 0) {
    Write-Host ("  Aquecendo por {0} s..." -f $Aquecer) -ForegroundColor DarkGray
    Start-Sleep -Seconds $Aquecer
}

# ---------------------------------------------------------------- amostragem
$rows = New-Object System.Collections.Generic.List[object]
$pids = @{}
for ($i = 0; $i -lt $Amostras; $i++) {
    foreach ($target in @(Get-Alvos)) {
        $mesmo_nome = (-not $ProcessId -and $pids.ContainsKey($target.ProcessName) -and $pids[$target.ProcessName] -ne $target.Id)
        if ($mesmo_nome) {
            Write-Host ("  Aviso: {0} reiniciou durante a medição (pid {1} → {2})." -f `
                $target.ProcessName, $pids[$target.ProcessName], $target.Id) -ForegroundColor Yellow
        }
        if (-not $ProcessId) { $pids[$target.ProcessName] = $target.Id }
        $rows.Add((Get-Sample $target))
    }
    if ($i -lt $Amostras - 1) { Start-Sleep -Seconds $Intervalo }
}

if ($rows.Count -eq 0) { throw 'Nenhuma amostra coletada: o processo encerrou durante a medição.' }

# ---------------------------------------------------------------- relatório
$processos = @($rows | Select-Object -ExpandProperty Processo -Unique)
$resumo = foreach ($nome in $processos) {
    $doProcesso = @($rows | Where-Object Processo -eq $nome)
    $ws = @($doProcesso | Select-Object -ExpandProperty WsPrivado)
    $commit = @($doProcesso | Select-Object -ExpandProperty Commit)
    $metade = [math]::Floor($ws.Count / 2)
    $deriva = if ($ws.Count -ge 4) {
        (Get-Median $ws[($ws.Count - $metade)..($ws.Count - 1)]) - (Get-Median $ws[0..($metade - 1)])
    } else { 0 }
    [pscustomobject]@{
        Processo = $nome
        Mediana  = Get-Median $ws
        Minimo   = ($ws | Measure-Object -Minimum).Minimum
        Maximo   = ($ws | Measure-Object -Maximum).Maximum
        Pico     = ($doProcesso | Measure-Object -Property PicoWs -Maximum).Maximum
        Commit   = Get-Median $commit
        Handles  = [int](Get-Median @($doProcesso | Select-Object -ExpandProperty Handles))
        Gdi      = [int](Get-Median @($doProcesso | Select-Object -ExpandProperty Gdi))
        User     = [int](Get-Median @($doProcesso | Select-Object -ExpandProperty User))
        Threads  = [int](Get-Median @($doProcesso | Select-Object -ExpandProperty Threads))
        Deriva   = $deriva
    }
}

Write-Host ''
Write-Host ('{0,-17} {1,10} {2,19} {3,10} {4,10} {5,7} {6,5} {7,5} {8,7} {9,10}' -f `
    'Processo', 'WS priv', 'mín–máx', 'Pico WS', 'Commit', 'Handles', 'GDI', 'USER', 'Threads', 'Deriva')
Write-Host ('{0,-17} {1,10} {2,19} {3,10} {4,10} {5,7} {6,5} {7,5} {8,7} {9,10}' -f `
    '', 'mediana', '', 'histórico', 'mediana', '', '', '', '', 'cresc.')
foreach ($item in $resumo) {
    $faixa = '{0}–{1}' -f (Format-Mb $item.Minimo).Trim(), (Format-Mb $item.Maximo).Trim()
    Write-Host ('{0,-17} {1,10} {2,19} {3,10} {4,10} {5,7} {6,5} {7,5} {8,7} {9,10}' -f `
        $item.Processo, (Format-Mb $item.Mediana), $faixa, (Format-Mb $item.Pico), (Format-Mb $item.Commit), `
        $item.Handles, $item.Gdi, $item.User, $item.Threads, ('{0:+0.00;-0.00;0.00} MB' -f ($item.Deriva / 1MB)))
}
$total = ($resumo | Measure-Object -Property Mediana -Sum).Sum
Write-Host ('{0,-17} {1}' -f 'Total', (Format-Mb $total)) -ForegroundColor Cyan

if ($Csv) {
    $destino = if ([System.IO.Path]::IsPathRooted($Csv)) { $Csv } else { Join-Path (Get-Location).Path $Csv }
    $pasta = Split-Path -Parent $destino
    if ($pasta -and -not (Test-Path $pasta)) { New-Item -ItemType Directory -Path $pasta -Force | Out-Null }
    $rows | Export-Csv -Path $destino -NoTypeInformation -Encoding UTF8
    Write-Host ("`nAmostras salvas em {0}" -f $destino) -ForegroundColor DarkGray
}

# ---------------------------------------------------------------- comparação
if ($CompararCom) {
    $anterior = if ([System.IO.Path]::IsPathRooted($CompararCom)) { $CompararCom } else { Join-Path (Get-Location).Path $CompararCom }
    if (-not (Test-Path $anterior)) { throw "CSV de comparação não encontrado: $anterior" }
    $base = @(Import-Csv -Path $anterior)
    Write-Host ("`nComparação com {0}" -f $anterior) -ForegroundColor Cyan
    foreach ($item in $resumo) {
        $antes = @($base | Where-Object Processo -eq $item.Processo | ForEach-Object { [double]$_.WsPrivado })
        if (-not $antes) { continue }
        $medianaAntes = Get-Median $antes
        $delta = $item.Mediana - $medianaAntes
        $porcento = if ($medianaAntes) { 100 * $delta / $medianaAntes } else { 0 }
        Write-Host ('  {0,-17} {1} → {2}  ({3:+0.00;-0.00;0.00} MB, {4:+0;-0;0}%)' -f `
            $item.Processo, (Format-Mb $medianaAntes).Trim(), (Format-Mb $item.Mediana).Trim(), `
            ($delta / 1MB), $porcento)
    }
}
Write-Host ''
