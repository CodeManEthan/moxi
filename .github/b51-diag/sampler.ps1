# Diagnostic sampler for the Windows ui Chromium browser run (never merged).
# Runs under Windows PowerShell 5.1 and PowerShell 7, and needs no CIM, so it also runs in
# an SSH session. Every $Seconds it appends one CSV row:
#   time                      ISO time of the sample
#   listen..other             IPv4 TCP states, as the earlier diagnostic counted them
#                             (netstat; "other" is any state not named, BOUND aside)
#   bound                     IPv4 TCP sockets bound to a local port but neither connected
#                             nor listening (netstat -q's BOUND rows; plain netstat hides them)
#   bound_loopback            of those, the ones bound to 127.x
#   bound_v6                  IPv6 TCP sockets in BOUND
#   bound_top                 the process holding the most bound sockets, name:pid:count
#   active_opens, failed_opens  IPv4 TCP connects started and failed, cumulative since boot
#                             (GetTcpIPv4Statistics, the numbers netstat -s prints, which
#                             itself can take 30 s): the step between two rows is the number
#                             of outgoing connects, and of failed ones, in that interval
#   nonpaged_bytes, handles   \Memory\Pool Nonpaged Bytes and \Process(_Total)\Handle Count
#                             (pool empty where performance counters are refused, as over
#                             SSH; handles then summed from Get-Process)
# -Count 0 samples until stopped; a positive -Count stops after that many rows.
param(
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$Seconds = 5,
    [int]$Count = 0
)

$known = 'LISTENING', 'ESTABLISHED', 'TIME_WAIT', 'CLOSE_WAIT', 'SYN_SENT', 'BOUND'
$counters = '\Memory\Pool Nonpaged Bytes', '\Process(_Total)\Handle Count'
'time,listen,established,time_wait,close_wait,syn_sent,other,bound,bound_loopback,bound_v6,bound_top,active_opens,failed_opens,nonpaged_bytes,handles' |
    Out-File -Encoding ascii $Out

$n = 0
while ($Count -le 0 -or $n -lt $Count) {
    $n++
    $c = @{}
    $owners = @{}
    $bound = 0
    $loop = 0
    $v6 = 0
    foreach ($l in (netstat -anoq)) {
        if ($l -notmatch '^\s+TCP\s+(\S+)\s+\S+\s+(\S+)\s+(\d+)\s*$') { continue }
        $local = $Matches[1]; $state = $Matches[2]; $owner = $Matches[3]
        if ($local.StartsWith('[')) {
            if ($state -eq 'BOUND') { $v6++; $owners[$owner]++ }
            continue
        }
        $c[$state]++
        if ($state -eq 'BOUND') {
            $bound++
            $owners[$owner]++
            if ($local.StartsWith('127.')) { $loop++ }
        }
    }
    $other = 0
    foreach ($k in $c.Keys) { if ($known -notcontains $k) { $other += $c[$k] } }

    $top = ''
    if ($owners.Count -gt 0) {
        $g = $owners.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 1
        $name = (Get-Process -Id ([int]$g.Key) -ErrorAction SilentlyContinue).ProcessName
        if (-not $name) { $name = '?' }
        $top = "${name}:$($g.Key):$($g.Value)"
    }

    $active = ''
    $failed = ''
    try {
        $t = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetTcpIPv4Statistics()
        $active = $t.ConnectionsInitiated
        $failed = $t.FailedConnectionAttempts
    } catch { }

    $v = @{}
    try {
        $samples = (Get-Counter -Counter $counters -ErrorAction Stop).CounterSamples
        foreach ($s in $samples) { $v[($s.Path -replace '^\\\\[^\\]+', '')] = [int64]$s.CookedValue }
    } catch { }
    if ($null -eq $v['\process(_total)\handle count']) {
        $v['\process(_total)\handle count'] = (Get-Process | Measure-Object HandleCount -Sum).Sum
    }

    $row = @(
        (Get-Date -Format o),
        ($c['LISTENING'] + 0), ($c['ESTABLISHED'] + 0), ($c['TIME_WAIT'] + 0),
        ($c['CLOSE_WAIT'] + 0), ($c['SYN_SENT'] + 0), $other,
        $bound, $loop, $v6, $top, $active, $failed,
        $v['\memory\pool nonpaged bytes'], $v['\process(_total)\handle count']
    ) -join ','
    $row | Out-File -Append -Encoding ascii $Out
    if ($Count -le 0 -or $n -lt $Count) { Start-Sleep -Seconds $Seconds }
}
