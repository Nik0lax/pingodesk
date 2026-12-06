param([ValidateRange(10,60)][int]$Segundos = 30)
$ErrorActionPreference = 'Stop'
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class PingoBarProbe {
    [StructLayout(LayoutKind.Sequential)] public struct Rect {
        public int Left,Top,Right,Bottom;
        public override string ToString() { return Left+","+Top+","+Right+","+Bottom; }
    }
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X,Y; }
    [StructLayout(LayoutKind.Sequential)] public struct Monitor {
        public int Size; public Rect Bounds,Work; public int Flags;
    }
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern IntPtr FindWindow(string cls,string title);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    public static IntPtr ByTitle(string title) { return FindWindow(null,title); }
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
    [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr hwnd,int attr,out Rect rect,int size);
    [DllImport("user32.dll")] public static extern IntPtr MonitorFromWindow(IntPtr hwnd,uint flags);
    [DllImport("user32.dll",EntryPoint="GetMonitorInfoW")] public static extern bool GetMonitorInfo(IntPtr monitor,ref Monitor info);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr hwnd,StringBuilder value,int count);
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point p);
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll",EntryPoint="GetWindowLongW")] public static extern int GetWindowLong(IntPtr hwnd,int index);
}
"@
function Read-Window([IntPtr]$handle) {
    if ($handle -eq [IntPtr]::Zero) { return $null }
    $bounds = New-Object PingoBarProbe+Rect
    if (![PingoBarProbe]::GetWindowRect($handle,[ref]$bounds)) { return $null }
    $frame = New-Object PingoBarProbe+Rect
    $hasFrame = [PingoBarProbe]::DwmGetWindowAttribute($handle,9,[ref]$frame,16) -eq 0
    $monitor = New-Object PingoBarProbe+Monitor
    $monitor.Size = 40
    $hasMonitor = [PingoBarProbe]::GetMonitorInfo([PingoBarProbe]::MonitorFromWindow($handle,2),[ref]$monitor)
    $class = New-Object Text.StringBuilder 128
    [void][PingoBarProbe]::GetClassName($handle,$class,$class.Capacity)
    [uint32]$owner = 0
    [void][PingoBarProbe]::GetWindowThreadProcessId($handle,[ref]$owner)
    $process = Get-Process -Id $owner -ErrorAction SilentlyContinue
    [ordered]@{
        app=$process.ProcessName; classe=$class.ToString()
        visivel=[PingoBarProbe]::IsWindowVisible($handle)
        maximizada=[PingoBarProbe]::IsZoomed($handle)
        estilo=('0x{0:X8}' -f [PingoBarProbe]::GetWindowLong($handle,-16))
        estiloExtra=('0x{0:X8}' -f [PingoBarProbe]::GetWindowLong($handle,-20))
        dpi=[PingoBarProbe]::GetDpiForWindow($handle)
        janela=$bounds.ToString()
        bordaVisivel=if($hasFrame){$frame.ToString()}else{$null}
        monitor=if($hasMonitor){$monitor.Bounds.ToString()}else{$null}
        areaUtil=if($hasMonitor){$monitor.Work.ToString()}else{$null}
    }
}
$win = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$log = Join-Path ([Environment]::GetFolderPath('Desktop')) 'pingo-diagnostico-barra.txt'
"Windows $($win.DisplayVersion) | build $($win.CurrentBuild).$($win.UBR)" | Set-Content -LiteralPath $log -Encoding UTF8
Write-Host "Captura em andamento por $Segundos segundos. Reproduza o problema agora."
$dpi = [PingoBarProbe]::SetThreadDpiAwarenessContext([IntPtr](-4))
$watch = [Diagnostics.Stopwatch]::StartNew()
$previous = ''
try {
    while ($watch.Elapsed.TotalSeconds -lt $Segundos) {
        $bar = [PingoBarProbe]::ByTitle('Pingo Desk — Barra superior')
        if ($bar -eq [IntPtr]::Zero) { $bar = [PingoBarProbe]::ByTitle('Pingo Desk Dev — Barra superior') }
        $foreground = [PingoBarProbe]::GetForegroundWindow()
        $point = New-Object PingoBarProbe+Point
        [void][PingoBarProbe]::GetCursorPos([ref]$point)
        $right = ([PingoBarProbe]::GetAsyncKeyState(2) -band 0x8000) -ne 0
        $under = if ($right) { Read-Window ([PingoBarProbe]::WindowFromPoint($point)) } else { $null }
        $state = [ordered]@{
            barra=Read-Window $bar
            primeiroPlano=Read-Window $foreground
            cliqueDireito=$right
            cursor=if($right){"$($point.X),$($point.Y)"}else{$null}
            alvoDoClique=$under
        }
        $line = $state | ConvertTo-Json -Depth 4 -Compress
        if ($line -ne $previous) {
            ('{0:f2}s {1}' -f $watch.Elapsed.TotalSeconds,$line) | Add-Content -LiteralPath $log -Encoding UTF8
            $previous = $line
        }
        Start-Sleep -Milliseconds 100
    }
} finally {
    if ($dpi -ne [IntPtr]::Zero) { [void][PingoBarProbe]::SetThreadDpiAwarenessContext($dpi) }
}
Write-Host "Concluído. Envie o arquivo pingo-diagnostico-barra.txt que foi salvo na Área de Trabalho."

