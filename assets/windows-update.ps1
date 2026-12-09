# Run from a private staging folder directly under the portable installation.
param([Parameter(Mandatory=$true, Position=0)][int]$OwnerPid)
$ErrorActionPreference = 'Stop'

$stage = [IO.Path]::GetFullPath($PSScriptRoot)
if ([IO.Path]::GetFileName($stage) -notmatch '^\.milky-update-[a-z0-9_]{8}$' -or
    ([IO.File]::GetAttributes($stage) -band [IO.FileAttributes]::ReparsePoint)) { exit 1 }
$root = [IO.Path]::GetDirectoryName($stage)
$new = Join-Path $stage 'new'
$old = Join-Path $stage 'old'
$exe = Join-Path $root 'MilkyDanmaku.exe'
$runtime = Join-Path $root '_internal'
$oldExe = Join-Path $old 'MilkyDanmaku.exe'
$oldRuntime = Join-Path $old '_internal'
$newExe = Join-Path $new 'MilkyDanmaku.exe'
$newRuntime = Join-Path $new '_internal'

function Move-Component([string]$Source, [string]$Destination, [bool]$Directory) {
    # The WebEngine child and antivirus scanner can briefly retain file handles.
    $until = [DateTime]::UtcNow.AddSeconds(12)
    while ($true) {
        try {
            if ($Directory) { [IO.Directory]::Move($Source, $Destination) }
            else { [IO.File]::Move($Source, $Destination) }
            return
        } catch {
            if ([DateTime]::UtcNow -ge $until) { throw }
            Start-Sleep -Milliseconds 250
        }
    }
}

function Remove-StagedEntry([string]$Entry) {
    $full = [IO.Path]::GetFullPath($Entry)
    if ($full -ne $stage -and -not $full.StartsWith($stage + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Refusing cleanup outside the staging directory.'
    }
    $attrs = [IO.File]::GetAttributes($full)
    $linked = $attrs -band [IO.FileAttributes]::ReparsePoint
    if ($attrs -band [IO.FileAttributes]::Directory) {
        if (-not $linked) {
            foreach ($child in [IO.Directory]::GetFileSystemEntries($full)) { Remove-StagedEntry $child }
        }
        # A nonrecursive Directory.Delete detaches the junction itself.
        [IO.Directory]::Delete($full, $false)
    } else {
        if (-not $linked -and ($attrs -band [IO.FileAttributes]::ReadOnly)) {
            [IO.File]::SetAttributes($full, $attrs -bxor [IO.FileAttributes]::ReadOnly)
        }
        [IO.File]::Delete($full)
    }
}

function Start-Client([bool]$Restored) {
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $exe
    $info.WorkingDirectory = $root
    $info.UseShellExecute = $false
    if ($Restored) {
        $info.EnvironmentVariables.Remove('MILKY_UPDATE_CONFIRM_DIR')
        $info.EnvironmentVariables['MILKY_UPDATE_ROLLED_BACK'] = '1'
    } else {
        $info.EnvironmentVariables.Remove('MILKY_UPDATE_ROLLED_BACK')
        $info.EnvironmentVariables['MILKY_UPDATE_CONFIRM_DIR'] = $stage
    }
    return [Diagnostics.Process]::Start($info)
}

function Show-RecoveryError {
    # Only needed if Windows itself prevents recovery. Keep both versions available.
    Add-Type -AssemblyName System.Windows.Forms
    $message = "The update could not be completed. The update files have been kept here:" +
               [Environment]::NewLine + $stage
    [void][Windows.Forms.MessageBox]::Show($message, 'MilkyDanmaku')
}

# Serialize installations even across different Windows sessions. Acquire the parent process
# handle before signaling readiness so a recycled PID cannot hold up an unrelated process.
$hasLock = $false
$handedOff = $false
$ownerExited = $false
$removeStage = $false
$savedExe = $savedRuntime = $installedRuntime = $installedExe = $false
$candidate = $null
$mutex = $null
$owner = $null
try {
    $owner = [Diagnostics.Process]::GetProcessById($OwnerPid)
    $null = $owner.Handle
    $hash = [Security.Cryptography.SHA256]::Create()
    try { $id = [BitConverter]::ToString($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToUpperInvariant()))) }
    finally { $hash.Dispose() }
    $mutex = [Threading.Mutex]::new($false, "Global\MilkyDanmaku-Update-$id")
    try { $hasLock = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $hasLock = $true }
    if (-not $hasLock) { [IO.File]::WriteAllText((Join-Path $stage 'busy'), 'lock'); return }
    # A second running copy may have prepared this bundle before another update finished.
    $sourceFile = Join-Path $runtime 'update-build.json'
    if (-not [IO.File]::Exists($sourceFile)) { $sourceFile = $exe }
    $expected = [IO.File]::ReadAllText((Join-Path $stage 'source-build'))
    $share = [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
    $sourceStream = [IO.File]::Open($sourceFile, [IO.FileMode]::Open, [IO.FileAccess]::Read, $share)
    try {
        $sourceHash = [Security.Cryptography.SHA256]::Create()
        try { $actual = [BitConverter]::ToString($sourceHash.ComputeHash($sourceStream)).Replace('-', '') }
        finally { $sourceHash.Dispose() }
    } finally { $sourceStream.Dispose() }
    if (-not [string]::Equals($actual, $expected, [StringComparison]::OrdinalIgnoreCase)) {
        [IO.File]::WriteAllText((Join-Path $stage 'busy'), 'source')
        return
    }
    [IO.File]::WriteAllText((Join-Path $stage 'ready'), '1')
    $until = [DateTime]::UtcNow.AddSeconds(25)
    while (-not [IO.File]::Exists((Join-Path $stage 'go'))) {
        if ($owner.HasExited -or [DateTime]::UtcNow -ge $until) { return }
        Start-Sleep -Milliseconds 100
    }
    $handedOff = $true
    if (-not $owner.WaitForExit(120000)) { throw 'Client did not close.' }
    $ownerExited = $true
    [void][IO.Directory]::CreateDirectory($old)
    Move-Component $exe $oldExe $false
    $savedExe = $true
    Move-Component $runtime $oldRuntime $true
    $savedRuntime = $true
    Move-Component $newRuntime $runtime $true
    $installedRuntime = $true
    Move-Component $newExe $exe $false
    $installedExe = $true

    $candidate = Start-Client $false
    $until = [DateTime]::UtcNow.AddSeconds(90)
    while (-not [IO.File]::Exists((Join-Path $stage 'started'))) {
        if ($candidate.HasExited -or [DateTime]::UtcNow -ge $until) { throw 'New client did not start.' }
        Start-Sleep -Milliseconds 200
    }
    $removeStage = $true
} catch {
    if ($ownerExited) {
        try {
            if ($null -ne $candidate -and -not $candidate.HasExited) {
                [void]$candidate.CloseMainWindow()
                if (-not $candidate.WaitForExit(3000)) {
                    $candidate.Kill()
                    if (-not $candidate.WaitForExit(10000)) { throw 'New client is still running.' }
                }
            }
            if ($installedExe) { Move-Component $exe $newExe $false }
            if ($installedRuntime) { Move-Component $runtime $newRuntime $true }
            if ($savedRuntime) { Move-Component $oldRuntime $runtime $true }
            if ($savedExe) { Move-Component $oldExe $exe $false }
            $restored = Start-Client $true
            $restored.Dispose()
            $removeStage = $true
        } catch { Show-RecoveryError }
    } elseif ($handedOff) {
        # No program files have moved if the previous process is still running.
        Show-RecoveryError
    } else {
        $failure = "Update preflight failed at line {0}: {1}: {2}" -f $_.InvocationInfo.ScriptLineNumber, $_.Exception.GetType().FullName, $_.Exception.Message
        try { [IO.File]::WriteAllText([IO.Path]::Combine($stage, 'error'), $failure) } catch { }
        [Console]::Error.WriteLine($failure)
        exit 1
    }
} finally {
    try {
        if ($removeStage) {
            # Only delete this helper's own validated directory, never the installation.
            if ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($stage)) -eq $root -and
                [IO.Path]::GetFileName($stage) -match '^\.milky-update-[a-z0-9_]{8}$' -and
                -not ([IO.File]::GetAttributes($stage) -band [IO.FileAttributes]::ReparsePoint)) {
                try { Remove-StagedEntry $stage } catch { }  # A scanner may still have a backup file open.
            }
        }
    } finally {
        if ($null -ne $candidate) { $candidate.Dispose() }
        if ($null -ne $owner) { $owner.Dispose() }
        if ($hasLock) { $mutex.ReleaseMutex() }
        if ($null -ne $mutex) { $mutex.Dispose() }
    }
}
