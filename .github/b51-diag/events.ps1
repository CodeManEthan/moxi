# Diagnostic read of the System log for the port space running out (never merged).
# Runs under Windows PowerShell 5.1 and PowerShell 7. Writes to $Out:
#   - the count of events 4227 and 4231 since boot, whatever their provider (Tcpip),
#     and each one's time, provider and message: 4231 means an ephemeral port could not be
#     allocated because every one was in use; 4227 means a connect could not pick a local
#     endpoint because the ones it could use were recently used (TIME_WAIT);
#   - every other System-log event from a provider named like Tcpip or Afd, for context.
# No such event prints "none", so an empty answer is a read, not a failed one.
param([Parameter(Mandatory = $true)][string]$Out)

# The boot time bounds the read, so events from the image's own build don't count. CIM can be
# refused (an SSH session), so the kernel's own start event stands in, and with neither the
# whole log is read and each event's time says when it was.
$boot = $null
try { $boot = (Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).LastBootUpTime } catch { }
if (-not $boot) {
    $start = Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-Kernel-General'; Id = 12 } -MaxEvents 1 -ErrorAction SilentlyContinue
    if ($start) { $boot = $start.TimeCreated }
}
$since = @{ LogName = 'System' }
if ($boot) { $since.StartTime = $boot; $shown = $boot.ToString('o') } else { $shown = 'unknown, whole log read' }
$lines = @("boot: $shown", "read: $(Get-Date -Format o)")

# A read the log refuses would look like a log with no such event, so the newest System
# event is read first: with none, the answer below is no answer.
$newest = $null
try { $newest = Get-WinEvent -LogName System -MaxEvents 1 -ErrorAction Stop } catch { $lines += "System log not readable: $($_.Exception.Message)" }
if ($newest) { $lines += "System log readable: newest event $($newest.TimeCreated.ToString('o')) id=$($newest.Id) provider=$($newest.ProviderName)" }

$ports = @(Get-WinEvent -FilterHashtable ($since + @{ Id = 4227, 4231 }) -ErrorAction SilentlyContinue)
$lines += "events 4227: $(@($ports | Where-Object Id -eq 4227).Count)"
$lines += "events 4231: $(@($ports | Where-Object Id -eq 4231).Count)"
if ($ports.Count -eq 0) { $lines += 'port events: none' }
foreach ($e in $ports) {
    $lines += "$($e.TimeCreated.ToString('o')) id=$($e.Id) provider=$($e.ProviderName): $(($e.Message -replace '\s+', ' ').Trim())"
}

$near = @(Get-WinEvent -FilterHashtable $since -ErrorAction SilentlyContinue |
    Where-Object { $_.ProviderName -match 'Tcpip|Afd' -and $_.Id -ne 4227 -and $_.Id -ne 4231 })
$lines += "other Tcpip/Afd events: $($near.Count)"
foreach ($e in $near) {
    $lines += "$($e.TimeCreated.ToString('o')) id=$($e.Id) provider=$($e.ProviderName): $(($e.Message -replace '\s+', ' ').Trim())"
}

$lines | Out-File -Encoding ascii $Out
$lines | Select-Object -First 8
