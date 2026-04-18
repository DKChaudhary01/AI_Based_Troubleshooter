$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Drawing

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class CtrlYouCaptureWin32
{
    public const uint GW_OWNER = 4;
    public const uint GA_ROOT = 2;
    public const uint GA_ROOTOWNER = 3;

    [DllImport("user32.dll")]
    public static extern bool SetProcessDPIAware();

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll", SetLastError = true)]
    public static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);

    [DllImport("user32.dll", SetLastError = true)]
    public static extern IntPtr GetAncestor(IntPtr hWnd, uint gaFlags);

    [DllImport("user32.dll", SetLastError = true)]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);

    [DllImport("dwmapi.dll")]
    public static extern int DwmGetWindowAttribute(IntPtr hwnd, int dwAttribute, out RECT pvAttribute, int cbAttribute);

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }
}
"@

[void][CtrlYouCaptureWin32]::SetProcessDPIAware()

$systemDialogHosts = @('csrss', 'conhost', 'dllhost', 'taskhostw', 'werfault', 'sihost', 'applicationframehost')

function Convert-CommandLineToExecutablePath {
    param(
        [string]$CommandLine
    )

    $text = [string]$CommandLine
    if ([string]::IsNullOrWhiteSpace($text)) {
        return ""
    }

    $quotedMatch = [regex]::Match($text, '^\s*"([^"]+\.exe)"', [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($quotedMatch.Success) {
        return [string]$quotedMatch.Groups[1].Value
    }

    $directMatch = [regex]::Match($text, '^\s*([A-Za-z]:\\[^"\r\n]+?\.exe)\b', [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($directMatch.Success) {
        return [string]$directMatch.Groups[1].Value
    }

    return ""
}

function Resolve-ProcessSnapshot {
    param(
        [uint32]$TargetPid
    )

    if ($TargetPid -le 0) {
        return $null
    }

    $resolvedName = ""
    $resolvedPath = ""
    $resolvedWorkingSetMb = $null

    try {
        $process = Get-Process -Id $TargetPid -ErrorAction Stop
        $resolvedName = [string]$process.ProcessName
        if ($process.Path) {
            $resolvedPath = [string]$process.Path
        }
        if ($process.WorkingSet64 -gt 0) {
            $resolvedWorkingSetMb = [int][Math]::Round($process.WorkingSet64 / 1MB)
        }
    } catch {
    }

    if (-not $resolvedPath) {
        try {
            $processCim = Get-CimInstance Win32_Process -Filter "ProcessId = $TargetPid" -ErrorAction Stop
            if ($processCim.ExecutablePath) {
                $resolvedPath = [string]$processCim.ExecutablePath
            } elseif ($processCim.CommandLine) {
                $resolvedPath = Convert-CommandLineToExecutablePath -CommandLine ([string]$processCim.CommandLine)
            }
            if (-not $resolvedName -and $processCim.Name) {
                $resolvedName = [System.IO.Path]::GetFileNameWithoutExtension([string]$processCim.Name)
            }
        } catch {
        }
    }

    if (-not $resolvedPath) {
        try {
            $moduleProcess = Get-Process -Id $TargetPid -ErrorAction Stop
            $mainModule = $moduleProcess.MainModule
            if ($mainModule -and $mainModule.FileName) {
                $resolvedPath = [string]$mainModule.FileName
            }
        } catch {
        }
    }

    return [pscustomobject]@{
        ProcessId = $TargetPid
        ProcessName = $resolvedName
        ProcessPath = $resolvedPath
        WorkingSetMb = $resolvedWorkingSetMb
    }
}

function Resolve-ExecutableByNameHeuristic {
    param(
        [string]$CandidateExe,
        [uint32]$PreferredPid = 0
    )

    $candidateExeName = [System.IO.Path]::GetFileName([string]$CandidateExe)
    if ([string]::IsNullOrWhiteSpace($candidateExeName)) {
        return $null
    }

    $candidateName = [System.IO.Path]::GetFileNameWithoutExtension($candidateExeName)
    if ([string]::IsNullOrWhiteSpace($candidateName)) {
        return $null
    }

    $escapedExe = $candidateExeName.Replace("'", "''")
    $items = @()
    try {
        $items += @(Get-CimInstance Win32_Process -Filter ("Name = '{0}'" -f $escapedExe) -ErrorAction Stop)
    } catch {
    }

    if ($items.Count -eq 0) {
        try {
            $allProcesses = @(Get-CimInstance Win32_Process -ErrorAction Stop)
            $items += $allProcesses | Where-Object {
                $name = [string]$_.Name
                $commandLine = [string]$_.CommandLine
                $path = [string]$_.ExecutablePath
                $name -ieq $candidateExeName -or
                $path -match ("\\{0}$" -f [regex]::Escape($candidateExeName)) -or
                $commandLine -match [regex]::Escape($candidateExeName)
            }
        } catch {
        }
    }

    if ($items.Count -eq 0) {
        return $null
    }

    $scored = foreach ($item in $items) {
        $pidValue = 0
        try { $pidValue = [uint32]$item.ProcessId } catch { $pidValue = 0 }

        $pathValue = ""
        if ($item.ExecutablePath) {
            $pathValue = [string]$item.ExecutablePath
        } elseif ($item.CommandLine) {
            $pathValue = Convert-CommandLineToExecutablePath -CommandLine ([string]$item.CommandLine)
        }

        $nameValue = ""
        if ($item.Name) {
            $nameValue = [System.IO.Path]::GetFileNameWithoutExtension([string]$item.Name)
        } elseif ($pathValue) {
            $nameValue = [System.IO.Path]::GetFileNameWithoutExtension($pathValue)
        }

        $workingSetValue = $null
        try {
            $snapshot = Resolve-ProcessSnapshot -TargetPid $pidValue
            if ($snapshot -ne $null) {
                if (-not $pathValue -and $snapshot.ProcessPath) {
                    $pathValue = [string]$snapshot.ProcessPath
                }
                if (-not $nameValue -and $snapshot.ProcessName) {
                    $nameValue = [string]$snapshot.ProcessName
                }
                if ($snapshot.WorkingSetMb -ne $null) {
                    $workingSetValue = [int]$snapshot.WorkingSetMb
                }
            }
        } catch {
        }

        $score = 0
        if ($pidValue -gt 0) { $score += 5 }
        if ($pidValue -eq $PreferredPid) { $score += 35 }
        if ($nameValue -and $nameValue.Equals($candidateName, [System.StringComparison]::OrdinalIgnoreCase)) { $score += 60 }
        if ($pathValue) { $score += 120 }
        if ($pathValue -match '^[A-Za-z]:\\') { $score += 25 }
        if ($pathValue -and $pathValue -notmatch '\\Windows\\') { $score += 25 }
        if ($nameValue -and $systemDialogHosts -contains $nameValue.ToLowerInvariant()) { $score -= 200 }
        if ($workingSetValue -ne $null) { $score += [Math]::Min(30, [int]($workingSetValue / 10)) }

        [pscustomobject]@{
            Score = $score
            ProcessId = $pidValue
            ProcessName = $nameValue
            ProcessPath = $pathValue
            WorkingSetMb = $workingSetValue
        }
    }

    return $scored |
        Sort-Object @{ Expression = { $_.Score }; Descending = $true }, @{ Expression = { $_.ProcessId }; Descending = $true } |
        Select-Object -First 1
}

function Resolve-ExecutableByFilesystemHeuristic {
    param(
        [string]$CandidateExe
    )

    $candidateExeName = [System.IO.Path]::GetFileName([string]$CandidateExe)
    if ([string]::IsNullOrWhiteSpace($candidateExeName)) {
        return $null
    }

    $candidateName = [System.IO.Path]::GetFileNameWithoutExtension($candidateExeName)
    if ([string]::IsNullOrWhiteSpace($candidateName)) {
        return $null
    }

    $searchRoots = New-Object System.Collections.Generic.List[string]
    $userProfile = [Environment]::GetFolderPath('UserProfile')
    foreach ($root in @(
        'D:\Softwares\Games',
        'D:\Softwares',
        'D:\Games',
        (Join-Path $userProfile 'Desktop'),
        (Join-Path $userProfile 'Downloads'),
        (Join-Path $userProfile 'Documents'),
        'C:\Program Files',
        'C:\Program Files (x86)'
    )) {
        if (-not [string]::IsNullOrWhiteSpace($root) -and (Test-Path -LiteralPath $root)) {
            $searchRoots.Add($root)
        }
    }

    try {
        foreach ($drive in Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue) {
            if (-not $drive.Root) {
                continue
            }
            $rootPath = [string]$drive.Root
            if ($searchRoots.Contains($rootPath)) {
                continue
            }
            if ($rootPath -match '^[DEFGH]:\\$') {
                $searchRoots.Add($rootPath)
            }
        }
    } catch {
    }

    foreach ($root in ($searchRoots | Select-Object -Unique)) {
        try {
            $match = Get-ChildItem -LiteralPath $root -Filter $candidateExeName -File -Recurse -ErrorAction SilentlyContinue |
                Select-Object -First 1
            if ($match) {
                return [pscustomobject]@{
                    ProcessId = 0
                    ProcessName = $candidateName
                    ProcessPath = [string]$match.FullName
                    WorkingSetMb = $null
                }
            }
        } catch {
        }
    }

    return $null
}

function Merge-ResolvedProcess {
    param(
        [pscustomobject]$Resolved,
        [string]$SourceLabel
    )

    if ($null -eq $Resolved) {
        return $false
    }

    $updated = $false
    if ($Resolved.ProcessId -gt 0 -and ($processId -le 0 -or $processName -in $systemDialogHosts)) {
        $script:processId = [uint32]$Resolved.ProcessId
        $updated = $true
    }
    if ($Resolved.ProcessName -and (-not $processName -or $processName -in $systemDialogHosts)) {
        $script:processName = [string]$Resolved.ProcessName
        $updated = $true
    }
    if ($Resolved.ProcessPath -and (-not $processPath -or $processName -in $systemDialogHosts)) {
        $script:processPath = [string]$Resolved.ProcessPath
        $updated = $true
    }
    if ($Resolved.WorkingSetMb -ne $null -and ($workingSetMb -eq $null -or $processName -in $systemDialogHosts)) {
        $script:workingSetMb = [int]$Resolved.WorkingSetMb
        $updated = $true
    }
    if ($updated) {
        $script:processPathSource = $SourceLabel
    }
    return $updated
}

$handle = [CtrlYouCaptureWin32]::GetForegroundWindow()
if ($handle -eq [IntPtr]::Zero) {
    throw "No active window was available for capture."
}

$rect = New-Object CtrlYouCaptureWin32+RECT
$dwmAttribute = 9
$rectSize = [System.Runtime.InteropServices.Marshal]::SizeOf([type][CtrlYouCaptureWin32+RECT])
$dwmStatus = [CtrlYouCaptureWin32]::DwmGetWindowAttribute($handle, $dwmAttribute, [ref]$rect, $rectSize)
if ($dwmStatus -ne 0) {
    $rect = New-Object CtrlYouCaptureWin32+RECT
}

if (($rect.Right -le $rect.Left) -or ($rect.Bottom -le $rect.Top)) {
    if (-not [CtrlYouCaptureWin32]::GetWindowRect($handle, [ref]$rect)) {
        throw "Could not read the active window bounds."
    }
}

if (($rect.Right -le $rect.Left) -or ($rect.Bottom -le $rect.Top)) {
    throw "Could not read the active window bounds."
}

$width = [Math]::Max(1, $rect.Right - $rect.Left)
$height = [Math]::Max(1, $rect.Bottom - $rect.Top)
if ($width -lt 8 -or $height -lt 8) {
    throw "The active window is minimized or too small for screenshot capture."
}

$titleBuilder = New-Object System.Text.StringBuilder 512
[void][CtrlYouCaptureWin32]::GetWindowText($handle, $titleBuilder, $titleBuilder.Capacity)
$title = $titleBuilder.ToString().Trim()

[uint32]$processId = 0
[void][CtrlYouCaptureWin32]::GetWindowThreadProcessId($handle, [ref]$processId)
$processName = ""
$processPath = ""
$workingSetMb = $null
$processPathSource = ""

[void](Merge-ResolvedProcess (Resolve-ProcessSnapshot -TargetPid $processId) 'foreground-window')

if ((-not $processPath) -or ($processName -and $processName.ToLowerInvariant() -in $systemDialogHosts)) {
    $candidateHandles = @(
        [CtrlYouCaptureWin32]::GetWindow($handle, [CtrlYouCaptureWin32]::GW_OWNER),
        [CtrlYouCaptureWin32]::GetAncestor($handle, [CtrlYouCaptureWin32]::GA_ROOT),
        [CtrlYouCaptureWin32]::GetAncestor($handle, [CtrlYouCaptureWin32]::GA_ROOTOWNER)
    ) | Where-Object { $_ -ne [IntPtr]::Zero }

    foreach ($candidateHandle in $candidateHandles) {
        [uint32]$candidatePid = 0
        [void][CtrlYouCaptureWin32]::GetWindowThreadProcessId($candidateHandle, [ref]$candidatePid)
        if ($candidatePid -le 0 -or $candidatePid -eq $processId) {
            continue
        }

        $resolved = Resolve-ProcessSnapshot -TargetPid $candidatePid
        if ($null -eq $resolved) {
            continue
        }
        if ($resolved.ProcessName -and $resolved.ProcessName.ToLowerInvariant() -in $systemDialogHosts -and -not $resolved.ProcessPath) {
            continue
        }
        if (Merge-ResolvedProcess $resolved 'owner-window') {
            break
        }
    }
}

if ((-not $processPath) -and $title) {
    $titleExeMatch = [regex]::Match($title, '([A-Za-z0-9_ .-]+\.exe)', [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($titleExeMatch.Success) {
        $candidateExe = [System.IO.Path]::GetFileName($titleExeMatch.Groups[1].Value)
        $candidateName = [System.IO.Path]::GetFileNameWithoutExtension($candidateExe)
        if ($candidateName) {
            $bestCandidate = Resolve-ExecutableByNameHeuristic -CandidateExe $candidateExe -PreferredPid $processId
            if ($bestCandidate -and ($bestCandidate.ProcessPath -or $bestCandidate.ProcessId -gt 0)) {
                $resolved = [pscustomobject]@{
                    ProcessId = [uint32]$bestCandidate.ProcessId
                    ProcessName = [string]$(if ($bestCandidate.ProcessName) { $bestCandidate.ProcessName } else { $candidateName })
                    ProcessPath = [string]$bestCandidate.ProcessPath
                    WorkingSetMb = $bestCandidate.WorkingSetMb
                }
                [void](Merge-ResolvedProcess $resolved 'dialog-title')
            } elseif (-not $processPath) {
                $filesystemMatch = Resolve-ExecutableByFilesystemHeuristic -CandidateExe $candidateExe
                if ($filesystemMatch) {
                    [void](Merge-ResolvedProcess $filesystemMatch 'filesystem-heuristic')
                }
            } elseif (-not $processName -or $processName -in $systemDialogHosts) {
                $processName = $candidateName
                $processPathSource = 'dialog-title'
            }
        }
    }
}

if ((-not $processPath) -and $processName -and $processName -notin $systemDialogHosts) {
    $bestNameMatch = Resolve-ExecutableByNameHeuristic -CandidateExe ("{0}.exe" -f $processName) -PreferredPid $processId
    if ($bestNameMatch -and ($bestNameMatch.ProcessPath -or $bestNameMatch.ProcessId -gt 0)) {
        $resolved = [pscustomobject]@{
            ProcessId = [uint32]$bestNameMatch.ProcessId
            ProcessName = [string]$(if ($bestNameMatch.ProcessName) { $bestNameMatch.ProcessName } else { $processName })
            ProcessPath = [string]$bestNameMatch.ProcessPath
            WorkingSetMb = $bestNameMatch.WorkingSetMb
        }
        [void](Merge-ResolvedProcess $resolved 'name-heuristic')
    } else {
        $filesystemMatch = Resolve-ExecutableByFilesystemHeuristic -CandidateExe ("{0}.exe" -f $processName)
        if ($filesystemMatch) {
            [void](Merge-ResolvedProcess $filesystemMatch 'filesystem-heuristic')
        }
    }
}

$noteLines = @("Screenshot captured from the active window by Ctrl+U.")
if ($title) {
    $noteLines += "Window title: $title"
}
if ($processName) {
    if ($processId -gt 0) {
        $noteLines += "Process: $processName (PID $processId)"
    } else {
        $noteLines += "Process: $processName"
    }
}
if ($processPath) {
    $noteLines += "Executable path: $processPath"
} elseif ($processPathSource -eq 'dialog-title' -and $processName) {
    $noteLines += "Executable path could not be read directly. Inferred target process: $processName"
}
if ($workingSetMb -ne $null) {
    $noteLines += "Working set: $workingSetMb MB"
}
if ($processPathSource) {
    $noteLines += "Path source: $processPathSource"
}

$bitmap = New-Object System.Drawing.Bitmap $width, $height
try {
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.Clear([System.Drawing.Color]::Black)
        $hdc = $graphics.GetHdc()
        try {
            $printed = [CtrlYouCaptureWin32]::PrintWindow($handle, $hdc, 2)
            if (-not $printed) {
                $printed = [CtrlYouCaptureWin32]::PrintWindow($handle, $hdc, 0)
            }
        }
        finally {
            $graphics.ReleaseHdc($hdc)
        }

        if (-not $printed) {
            $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size, [System.Drawing.CopyPixelOperation]::SourceCopy)
        }
    }
    finally {
        $graphics.Dispose()
    }

    $stream = New-Object System.IO.MemoryStream
    try {
        $bitmap.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
        $bytes = $stream.ToArray()
    }
    finally {
        $stream.Dispose()
    }
}
finally {
    $bitmap.Dispose()
}

if (-not $bytes -or $bytes.Length -eq 0) {
    throw "The active window screenshot could not be encoded."
}

$result = [ordered]@{
    dataUrl = "data:image/png;base64,$([Convert]::ToBase64String($bytes))"
    mimeType = "image/png"
    name = $(if ($title) { $title } else { 'Active window' })
    displaySurface = "window"
    note = ($noteLines -join [Environment]::NewLine)
    requestedAt = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    windowTitle = $title
    processId = $processId
    processName = $processName
    processPath = $processPath
    workingSetMb = $workingSetMb
    processPathSource = $processPathSource
}

$result | ConvertTo-Json -Compress
