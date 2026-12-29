# Functions sent to Windows PowerShell 5.1 by moxi remote run.

# Progress records would reach the near side's stderr as CLIXML.
$ProgressPreference = 'SilentlyContinue'
# The cmdlets these functions call come from Windows PowerShell's own two modules, loaded
# by path. Left to autoload, the first such call searches every module on PSModulePath,
# which spends tens of seconds of CPU on a host with many modules and no module analysis
# cache, and loads whichever module there claims the name first.
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1"

function Remote-Decode([string]$Value) {
  [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Value))
}

function Remote-Fail([string]$Message) {
  [Console]::Error.WriteLine("moxi remote run: $Message")
  $global:RemoteFailed = $true
  $global:LASTEXITCODE = 125
  throw $Message
}

function Remote-IsReparse([string]$Path) {
  if (-not [IO.File]::Exists($Path) -and -not [IO.Directory]::Exists($Path)) { return $false }
  $Attributes = [IO.File]::GetAttributes((Remote-Long $Path))
  return [bool]($Attributes -band [IO.FileAttributes]::ReparsePoint)
}

function Remote-Guard([string]$Raw, [bool]$Create = $false) {
  if ($Raw.StartsWith('~/') -or $Raw.StartsWith('~\')) {
    $Path = Join-Path $HOME $Raw.Substring(2)
  } elseif ([IO.Path]::IsPathRooted($Raw)) {
    $Path = $Raw
  } else {
    Remote-Fail "work_dir is relative: $Raw"
  }
  $Parts = $Raw -split '[\\/]'
  if ($Parts -contains '.' -or $Parts -contains '..') {
    Remote-Fail "work_dir contains . or ..: $Raw"
  }
  if (-not ([IO.Path]::GetFileName($Path)).Equals(
      'moxi-work', [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail "work_dir does not end in moxi-work: $Raw"
  }
  if (Remote-IsReparse $Path) { Remote-Fail "work_dir is a reparse point: $Raw" }
  if ($Create) { [IO.Directory]::CreateDirectory($Path) | Out-Null }
  elseif (-not [IO.Directory]::Exists($Path)) { Remote-Fail "work_dir does not exist: $Raw" }
  if (Remote-IsReparse $Path) { Remote-Fail "work_dir became a reparse point: $Raw" }
  $Trim = [char[]]@([char]'\', [char]'/')
  $Real = [IO.Path]::GetFullPath($Path).TrimEnd($Trim)
  $HomeReal = [IO.Path]::GetFullPath($HOME).TrimEnd($Trim)
  $Root = [IO.Path]::GetPathRoot($Real).TrimEnd($Trim)
  if ($Real.Equals($Root, [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail 'work_dir is a drive root'
  }
  if ($Real.Equals($HomeReal, [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail 'work_dir is the home directory'
  }
  if ($HomeReal.StartsWith($Real + '\', [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail 'work_dir is an ancestor of the home directory'
  }
  return $Real
}

function Remote-MarkerValue([string]$Marker, [string]$Wanted) {
  if (-not [IO.File]::Exists($Marker) -or (Remote-IsReparse $Marker)) { return $null }
  foreach ($LineValue in Get-Content -LiteralPath $Marker -ErrorAction SilentlyContinue) {
    $Line = ([string]$LineValue).TrimStart([char]0xfeff).TrimEnd("`r")
    $At = $Line.IndexOf('=')
    if ($At -ge 0 -and $Line.Substring(0, $At) -eq $Wanted) {
      return $Line.Substring($At + 1)
    }
  }
  return $null
}

function Remote-IsMarker([string]$Marker) {
  (Remote-MarkerValue $Marker 'tool') -eq 'moxi remote run' -and
    -not [string]::IsNullOrEmpty((Remote-MarkerValue $Marker 'job'))
}

function Remote-Long([string]$Path) {
  if ($Path.StartsWith('\\?\')) { return $Path }
  $Full = [IO.Path]::GetFullPath($Path)
  if ($Full.StartsWith('\\')) { return '\\?\UNC\' + $Full.Substring(2) }
  return '\\?\' + $Full
}

function Remote-RemoveNode([string]$Path) {
  $LongPath = Remote-Long $Path
  $Attributes = [IO.File]::GetAttributes($LongPath)
  $IsDir = [bool]($Attributes -band [IO.FileAttributes]::Directory)
  if ($Attributes -band [IO.FileAttributes]::ReparsePoint) {
    if ($IsDir) { [IO.Directory]::Delete($LongPath, $false) }
    else { [IO.File]::SetAttributes($LongPath, [IO.FileAttributes]::Normal); [IO.File]::Delete($LongPath) }
    return
  }
  if ($IsDir) {
    foreach ($Child in [IO.Directory]::EnumerateFileSystemEntries($LongPath)) {
      Remote-RemoveNode $Child
    }
    [IO.File]::SetAttributes($LongPath, [IO.FileAttributes]::Directory)
    [IO.Directory]::Delete($LongPath, $false)
  } else {
    [IO.File]::SetAttributes($LongPath, [IO.FileAttributes]::Normal)
    [IO.File]::Delete($LongPath)
  }
}

function Remote-RemoveTree([string]$RunDir) {
  $Marker = Join-Path $RunDir 'moxi-work.marker'
  foreach ($Child in [IO.Directory]::EnumerateFileSystemEntries((Remote-Long $RunDir))) {
    if (-not ([IO.Path]::GetFileName($Child)).Equals(
        'moxi-work.marker', [StringComparison]::Ordinal)) {
      Remote-RemoveNode $Child
    }
  }
  if ([IO.File]::Exists($Marker)) {
    [IO.File]::SetAttributes((Remote-Long $Marker), [IO.FileAttributes]::Normal)
    [IO.File]::Delete((Remote-Long $Marker))
  }
  [IO.Directory]::Delete((Remote-Long $RunDir), $false)
}

function Remote-Take([string]$RunDir) {
  if ($RunDir.EndsWith('.moxi-sweep', [StringComparison]::OrdinalIgnoreCase)) {
    $Taken = $RunDir
  } else {
    $Taken = $RunDir + '.moxi-sweep'
    if ([IO.Directory]::Exists($Taken) -or [IO.File]::Exists($Taken)) { return $false }
    try { [IO.Directory]::Move((Remote-Long $RunDir), (Remote-Long $Taken)) }
    catch { return $false }
  }
  try { Remote-RemoveTree $Taken; return $true } catch { return $false }
}

# A run's own removal at its end. A process the closed job is still ending can hold the run
# dir for a moment, so the removal is tried again until it succeeds or $WithinSeconds pass.
function Remote-TakeWithin([string]$RunDir, [double]$WithinSeconds) {
  $Taken = $RunDir + '.moxi-sweep'
  $Waited = [Diagnostics.Stopwatch]::StartNew()
  while ($true) {
    if ([IO.Directory]::Exists($RunDir)) {
      if (Remote-Take $RunDir) { return $true }
    } elseif ([IO.Directory]::Exists($Taken) -and -not (Remote-IsReparse $Taken)) {
      if (Remote-Take $Taken) { return $true }
    } else { return $true }
    if ($Waited.Elapsed.TotalSeconds -ge $WithinSeconds) { return $false }
    Start-Sleep -Milliseconds 100
  }
}

function Remote-MarkerEpoch([string]$Made) {
  if ([string]::IsNullOrEmpty($Made)) { return $null }
  try {
    $Style = [Globalization.DateTimeStyles]::AssumeUniversal -bor
      [Globalization.DateTimeStyles]::AdjustToUniversal
    $At = [DateTime]::ParseExact($Made, 'yyyy-MM-ddTHH:mm:ssZ',
      [Globalization.CultureInfo]::InvariantCulture, $Style)
    return [DateTimeOffset]$At
  } catch { return $null }
}

function Remote-Checksum([string]$Path) {
  (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
}

# A note another process holds so it can't be read gives no rows: that only keeps a
# folder longer.
function Remote-ReadSeen([string]$Path) {
  $Rows = @{}
  if (-not [IO.File]::Exists($Path) -or (Remote-IsReparse $Path)) { return $Rows }
  try { $Lines = [IO.File]::ReadAllLines($Path) } catch { return $Rows }
  foreach ($Line in $Lines) {
    $Bits = $Line -split "`t", 3
    if ($Bits.Count -eq 3) { $Rows[$Bits[0] + "`0" + $Bits[1]] = $Bits[2] }
  }
  return $Rows
}

# One line on stdout per child the sweep met: sweep, what it did, hand or -, the name,
# separated by tabs. The start sweep of a run reports nothing.
function Remote-Report([string]$Kind, [string]$By, [string]$Name) {
  if ($global:RemoteReporting) {
    [Console]::Out.WriteLine("sweep`t$Kind`t$By`t$Name")
  }
}

# A note another sweep left: one named by Remote-SeenWrite is cleared once its writer has
# ended, one under an earlier version's shared name at once, a link without touching its
# target. A directory of either name is left, and so is a file another process holds.
function Remote-SeenLeftover([string]$Path) {
  if ([IO.Directory]::Exists($Path) -and -not (Remote-IsReparse $Path)) { return }
  $Name = [IO.Path]::GetFileName($Path)
  if (-not $Name.Equals('moxi-sweep.seen.new', [StringComparison]::OrdinalIgnoreCase)) {
    $WriterText = $Name.Substring('moxi-sweep.seen.'.Length).Split('.')[0]
    $WriterId = 0
    if ($WriterText -notmatch '^[0-9]+$' -or
        -not [int]::TryParse($WriterText, [ref]$WriterId)) {
      return
    }
    try { $null = [Diagnostics.Process]::GetProcessById($WriterId); return } catch {}
  }
  try { Remote-RemoveNode $Path } catch {}
}

# The sweep's first-seen note, written through a name of its own (this session's pid,
# which tells a later sweep whether the writer still runs, and a random part) and moved
# into place. A note that can't be written or moved is said on stderr and leaves no file:
# it only keeps a folder longer.
function Remote-SeenWrite([string]$SeenPath, [string[]]$Rows) {
  if ([IO.Directory]::Exists($SeenPath) -or (Remote-IsReparse $SeenPath)) { return }
  $NewName = 'moxi-sweep.seen.' + $PID + '.' +
    [Guid]::NewGuid().ToString('N').Substring(0, 8) + '.new'
  $NewPath = Join-Path ([IO.Path]::GetDirectoryName($SeenPath)) $NewName
  $Made = $false
  $Stream = $null
  try {
    # CreateNew: never over a file or through a link already there.
    $Stream = [IO.File]::Open((Remote-Long $NewPath), [IO.FileMode]::CreateNew,
      [IO.FileAccess]::Write, [IO.FileShare]::None)
    $Made = $true
    $Writer = New-Object IO.StreamWriter($Stream, (New-Object Text.UTF8Encoding($false)))
    try { foreach ($Row in $Rows) { $Writer.WriteLine($Row) } } finally { $Writer.Dispose() }
    if (Remote-IsReparse $SeenPath) { Remote-RemoveNode $NewPath; return }
    if ([IO.File]::Exists($SeenPath)) {
      # [NullString]::Value passes a real null: a plain $null becomes an empty path.
      [IO.File]::Replace((Remote-Long $NewPath), (Remote-Long $SeenPath),
        [NullString]::Value)
    } else {
      [IO.File]::Move((Remote-Long $NewPath), (Remote-Long $SeenPath))
    }
  } catch {
    [Console]::Error.WriteLine(
      "moxi remote run: first-seen state was not written: $($_.Exception.Message)")
    if ($null -ne $Stream) { try { $Stream.Dispose() } catch {} }
    if ($Made -and ([IO.File]::Exists($NewPath) -or (Remote-IsReparse $NewPath))) {
      try { Remote-RemoveNode $NewPath } catch {}
    }
  }
}

function Remote-Sweep([string]$WorkRaw, [string]$AgeText, [string]$DryText,
    [string]$UvText = '0', [string]$ReportText = '1') {
  $Work = Remote-Guard $WorkRaw $false
  $AgeHours = [int]$AgeText
  $Dry = $DryText -eq '1'
  $global:RemoteReporting = $ReportText -eq '1'
  $Now = [DateTimeOffset]::UtcNow
  $SeenPath = Join-Path $Work 'moxi-sweep.seen'
  $Seen = Remote-ReadSeen $SeenPath
  $NewRows = New-Object System.Collections.Generic.List[string]
  foreach ($Child in [IO.Directory]::EnumerateFileSystemEntries($Work)) {
    $Name = [IO.Path]::GetFileName($Child)
    if ($Name -eq 'moxi-sweep.seen') { continue }
    if ($Name -eq 'moxi-sweep.seen.new' -or $Name -like 'moxi-sweep.seen.*.new') {
      if (-not $Dry) { Remote-SeenLeftover $Child }
      continue
    }
    if (Remote-IsReparse $Child) { Remote-Report 'link' '-' $Name; continue }
    if (-not [IO.Directory]::Exists($Child)) { continue }
    $Marker = Join-Path $Child 'moxi-work.marker'
    if (-not (Remote-IsMarker $Marker)) {
      $Kind = 'unmarked'
      if ($Name.EndsWith('.moxi-sweep', [StringComparison]::OrdinalIgnoreCase)) {
        if ($Dry) {
          $Inside = @([IO.Directory]::EnumerateFileSystemEntries((Remote-Long $Child)))
          if ($Inside.Count -eq 0) { $Kind = 'would-remove' }
        } else {
          try { [IO.Directory]::Delete((Remote-Long $Child), $false); $Kind = 'removed' } catch {}
        }
      }
      Remote-Report $Kind '-' $Name
      continue
    }
    $By = '-'
    if ((Remote-MarkerValue $Marker 'by') -eq 'hand') { $By = 'hand' }
    $First = $false
    $Checksum = Remote-Checksum $Marker
    $Made = Remote-MarkerEpoch (Remote-MarkerValue $Marker 'made')
    $SeenLine = $null
    if ($null -eq $Made -or $Made -gt $Now.AddMinutes(10)) {
      $Key = $Name + "`0" + $Checksum
      $Made = $null
      if ($Seen.ContainsKey($Key)) {
        # A line counts only whole: a round-trip time not after now. A line cut short (one
        # sweep renaming another's half-written file) is dropped.
        try {
          $Made = [DateTimeOffset]::ParseExact($Seen[$Key], 'o',
            [Globalization.CultureInfo]::InvariantCulture)
          if ($Made -gt $Now) { $Made = $null }
        } catch { $Made = $null }
      }
      if ($null -eq $Made) { $Made = $Now; $First = $true }
      $SeenLine = $Name + "`t" + $Checksum + "`t" + $Made.ToString('o')
    }
    $Old = ($Now - $Made).TotalHours -ge $AgeHours
    $Taking = $Name.EndsWith('.moxi-sweep', [StringComparison]::OrdinalIgnoreCase)
    if ($Taking) { $Old = $true }
    if (-not $Old) {
      if ($First) { Remote-Report 'first-seen' $By $Name }
      else { Remote-Report 'young' $By $Name }
    } elseif ($Dry) {
      # The rename is Windows' test of a held folder, so a dry run can't make it.
      Remote-Report 'would-remove' $By $Name
    } else {
      $Clash = [IO.Directory]::Exists($Child + '.moxi-sweep') -or
        [IO.File]::Exists($Child + '.moxi-sweep')
      if (Remote-Take $Child) { Remote-Report 'removed' $By $Name }
      elseif (-not $Taking -and -not $Clash -and [IO.Directory]::Exists($Child)) {
        Remote-Report 'live' $By $Name
      } else { Remote-Report 'failed' $By $Name }
    }
    if ($null -ne $SeenLine -and [IO.Directory]::Exists($Child)) {
      $NewRows.Add($SeenLine)
    }
  }
  if (-not $Dry) { Remote-SeenWrite $SeenPath $NewRows.ToArray() }
  if ($UvText -eq '1') { Remote-UvClear $Work $Dry }
}

# One line on stdout for what the sweep did with uv's cache: uv, what it did, a detail,
# separated by tabs.
function Remote-UvReport([string]$Kind, [string]$Detail) {
  [Console]::Out.WriteLine("uv`t$Kind`t$Detail")
}

function Remote-UvFind() {
  $Found = Get-Command -Name 'uv.exe' -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($null -ne $Found) { return $Found.Source }
  $Local = [IO.Path]::Combine($HOME, '.local', 'bin', 'uv.exe')
  if ([IO.File]::Exists($Local)) { return $Local }
  return $null
}

# uv run with a short wait for its cache lock, so a cache another uv uses fails at once.
function Remote-UvCall([string]$Uv, [string]$Arguments) {
  $Info = New-Object Diagnostics.ProcessStartInfo
  $Info.FileName = $Uv; $Info.Arguments = $Arguments; $Info.UseShellExecute = $false
  $Info.RedirectStandardInput = $true
  $Info.RedirectStandardOutput = $true; $Info.RedirectStandardError = $true
  $Info.StandardOutputEncoding = New-Object Text.UTF8Encoding($false)
  $Info.StandardErrorEncoding = New-Object Text.UTF8Encoding($false)
  $Info.EnvironmentVariables['UV_LOCK_TIMEOUT'] = '5'
  $Process = [Diagnostics.Process]::Start($Info)
  $Process.StandardInput.Close()
  $Out = $Process.StandardOutput.ReadToEndAsync()
  $Err = $Process.StandardError.ReadToEndAsync()
  $Process.WaitForExit()
  return @{ Code = $Process.ExitCode; Out = $Out.Result; Err = $Err.Result }
}

function Remote-UvInUse([string]$Said) {
  return $Said.Contains('Timeout (') -or $Said.Contains('in-use')
}

function Remote-UvLast([string]$Said) {
  $Lines = @($Said.Split([char[]]"`r`n", [StringSplitOptions]::RemoveEmptyEntries))
  if ($Lines.Count -eq 0) { return '-' }
  return $Lines[$Lines.Count - 1].Replace("`t", ' ')
}

# The marked folders in $Work a run may still use: one whose marker names no process, or
# names one that still runs or that Windows won't say has ended.
function Remote-RunsLive([string]$Work) {
  $Live = New-Object System.Collections.Generic.List[string]
  foreach ($Child in [IO.Directory]::EnumerateDirectories($Work)) {
    if (Remote-IsReparse $Child) { continue }
    $Marker = Join-Path $Child 'moxi-work.marker'
    if (-not (Remote-IsMarker $Marker)) { continue }
    $IdText = Remote-MarkerValue $Marker 'pid'
    $Started = Remote-MarkerValue $Marker 'started'
    $Ended = $false
    $Id = 0
    if ($IdText -match '^[0-9]+$' -and [int]::TryParse($IdText, [ref]$Id) -and $Started) {
      try {
        $Process = [Diagnostics.Process]::GetProcessById($Id)
        $Ended = $Process.StartTime.ToUniversalTime().ToString('o') -ne $Started
      } catch [ArgumentException] { $Ended = $true } catch { $Ended = $false }
    }
    if (-not $Ended) { $Live.Add([IO.Path]::GetFileName($Child)) }
  }
  return ,$Live.ToArray()
}

# What runs leave in uv's cache: each editable build under sdists-v*\editable of the
# folder `uv cache dir` names, then what `uv cache prune` finds unused. Nothing else in
# the cache is touched by hand, no reparse point is followed, and nothing is done while a
# run's folder in $Work is live or another uv holds the cache. Builds that appear after
# the list is read are left.
function Remote-UvClear([string]$Work, [bool]$Dry) {
  $Uv = Remote-UvFind
  if ($null -eq $Uv) { Remote-UvReport 'no-uv' '-'; return }
  $Said = Remote-UvCall $Uv 'cache dir'
  $Cache = ([string]$Said.Out).Trim()
  if ($Said.Code -ne 0 -or -not $Cache -or -not [IO.Path]::IsPathRooted($Cache)) {
    Remote-UvReport 'other' '-'; return
  }
  if (Remote-IsReparse $Cache) { Remote-UvReport 'link' $Cache; return }
  if (-not [IO.Directory]::Exists($Cache)) { Remote-UvReport 'other' $Cache; return }
  $Entries = New-Object System.Collections.Generic.List[string]
  $Made = $false
  foreach ($Sdists in [IO.Directory]::EnumerateDirectories($Cache, 'sdists-v*')) {
    if ([IO.Path]::GetFileName($Sdists) -notmatch '^sdists-v[0-9]+$') { continue }
    if (Remote-IsReparse $Sdists) { continue }
    $Editable = Join-Path $Sdists 'editable'
    if (-not [IO.Directory]::Exists($Editable) -or (Remote-IsReparse $Editable)) { continue }
    $Made = $true
    foreach ($Entry in [IO.Directory]::EnumerateDirectories($Editable)) {
      if ([IO.Path]::GetFileName($Entry) -notmatch '^[A-Za-z0-9_-]+$') { continue }
      if (-not (Remote-IsReparse $Entry)) { $Entries.Add($Entry) }
    }
  }
  if (-not $Made) { Remote-UvReport 'other' $Cache; return }
  $Live = Remote-RunsLive $Work
  if ($Live.Count -gt 0) { Remote-UvReport 'live' ($Live -join ' '); return }
  if ($Dry) { Remote-UvReport 'would-clear' ([string]$Entries.Count); return }
  # A clean of no package takes the cache's lock and changes nothing: it fails while
  # another uv uses the cache.
  $Said = Remote-UvCall $Uv 'cache clean moxi-remote-lock-probe'
  if ($Said.Code -ne 0) {
    $Text = [string]$Said.Out + [string]$Said.Err
    if (Remote-UvInUse $Text) { Remote-UvReport 'in-use' '0' }
    else { Remote-UvReport 'failed' (Remote-UvLast $Text) }
    return
  }
  $Before = Remote-FreeBytes $Cache
  $Removed = 0
  foreach ($Entry in $Entries) {
    if (-not [IO.Directory]::Exists($Entry) -or (Remote-IsReparse $Entry)) { continue }
    try { Remote-RemoveNode $Entry; $Removed++ } catch {}
  }
  $Said = Remote-UvCall $Uv 'cache prune'
  if ($Said.Code -ne 0) {
    $Text = [string]$Said.Out + [string]$Said.Err
    if (Remote-UvInUse $Text) { Remote-UvReport 'in-use' ([string]$Removed) }
    else { Remote-UvReport 'failed' (Remote-UvLast $Text) }
    return
  }
  $After = Remote-FreeBytes $Cache
  $Freed = '-'
  if ($null -ne $Before -and $null -ne $After) {
    if ($After -gt $Before) { $Freed = [string]($After - $Before) } else { $Freed = '0' }
  }
  Remote-UvReport 'cleared' ("$Removed $Freed")
}

# The near side ships each tree name part that is not ASCII under an ASCII stand-in, since
# Windows' own tar skips or garbles a name outside the ANSI code page. $NamesText holds
# stand-in path and real part pairs, joined by NUL, parents first: renaming from the last
# pair back keeps each stand-in path valid until its own turn.
function Remote-Rename([string]$Tree, [string]$NamesText) {
  $Pairs = $NamesText.Split([char]0)
  for ($Index = $Pairs.Length - 2; $Index -ge 0; $Index -= 2) {
    $StandIn = $Pairs[$Index]; $Real = $Pairs[$Index + 1]
    $At = $StandIn.LastIndexOf('/')
    $Parent = $Tree
    if ($At -ge 0) {
      $Parent = [IO.Path]::Combine($Tree, $StandIn.Substring(0, $At).Replace('/', '\'))
    }
    try {
      $From = Remote-Long ([IO.Path]::Combine($Tree, $StandIn.Replace('/', '\')))
      $To = Remote-Long ([IO.Path]::Combine($Parent, $Real))
      if ([IO.Directory]::Exists($From)) {
        [IO.Directory]::Move($From, $To)
      } else {
        [IO.File]::Move($From, $To)
      }
    } catch {
      Remote-Fail "the shipped name $Real could not be given: $($_.Exception.Message)"
    }
  }
}

# The bytes free to this account on the drive that holds $Path, or $null when Windows
# can't say (a share's path has no drive letter).
function Remote-FreeBytes([string]$Path) {
  try {
    $Drive = New-Object IO.DriveInfo([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Path)))
    return [int64]$Drive.AvailableFreeSpace
  } catch { return $null }
}

# The run stops when the work directory's volume has less free than the shipped tree and
# $FloorText bytes more. Windows' tar reads the tree from stdin, so the tree is on the
# disk once. A volume whose free space can't be read passes, and a floor of 0 reads nothing.
function Remote-Room([string]$Work, [string]$TarBytes, [string]$FloorText) {
  $Floor = [int64]$FloorText
  if ($Floor -le 0) { return }
  $Free = Remote-FreeBytes $Work
  if ($null -eq $Free) { return }
  $Needed = [int64]$TarBytes + $Floor
  if ($Free -lt $Needed) { Remote-Fail "too little free space: free=$Free needed=$Needed" }
}

function Remote-Prepare([string]$WorkRaw, [string]$Job, [string]$RunName, [string]$FromName,
    [string]$AgeHours, [string]$TarBytes, [string]$SilenceText, [string]$MinFreeText,
    [string]$NamesText = '') {
  if ($RunName -cnotmatch '\Ar[0-9a-f]{8}\z') { Remote-Fail 'invalid run directory name' }
  $Work = Remote-Guard $WorkRaw $true
  Remote-Sweep $Work $AgeHours '0' '0' '0'
  Remote-Room $Work $TarBytes $MinFreeText
  $RunDir = Join-Path $Work $RunName
  Remote-Native
  # CreateDirectoryW fails if the path already exists, even if it is a directory.
  if (-not [MoxiRemote.Native]::CreateDirectoryW((Remote-Long $RunDir), [IntPtr]::Zero)) {
    $ErrorCode = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
    $Problem = [ComponentModel.Win32Exception]::new($ErrorCode).Message
    Remote-Fail "work directory could not be made: ${RunDir}: $Problem"
  }
  $Done = $false
  try {
    $Marker = Join-Path $RunDir 'moxi-work.marker'
    $Made = 'made=' + [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ',
      [Globalization.CultureInfo]::InvariantCulture)
    $Lines = @('tool=moxi remote run', "job=$Job", "from=$FromName", $Made)
    [IO.File]::WriteAllLines($Marker, $Lines, (New-Object Text.UTF8Encoding($false)))
    $Tree = Join-Path $RunDir 'tree'
    [IO.Directory]::CreateDirectory($Tree) | Out-Null
    [IO.Directory]::CreateDirectory((Join-Path $RunDir 'tmp')) | Out-Null
    $Count = [int64]$TarBytes
    if ($Count -gt 0) {
      # Windows' own tar, whatever PATH finds first: a GNU tar there (Git's, under its sh)
      # reads the drive letter in the archive path as a remote host. It reads the tree
      # from this process's stdin itself: a PowerShell read of a redirected stdin stops
      # receiving bytes now and then, and a native reader of the same handle does not.
      $TarExe = [IO.Path]::Combine([Environment]::SystemDirectory, 'tar.exe')
      if (-not [IO.File]::Exists($TarExe)) { $TarExe = 'tar.exe' }
      $Info = New-Object Diagnostics.ProcessStartInfo
      $Info.FileName = $TarExe
      $Info.Arguments = '-xf - -C "' + $Tree + '"'
      $Info.UseShellExecute = $false
      $Tar = [Diagnostics.Process]::Start($Info)
      # The silence clock restarts whenever tar has read or written a byte; one progress
      # line a second goes to stderr while it does.
      $Silence = [double]$SilenceText
      $Clock = [Diagnostics.Stopwatch]::StartNew()
      $Moved = $Clock.Elapsed.TotalSeconds; $Told = $Moved; $Seen = [uint64]0
      while (-not $Tar.WaitForExit(250)) {
        $Counters = New-Object MoxiRemote.IoCounters
        if ([MoxiRemote.Native]::GetProcessIoCounters($Tar.Handle, [ref]$Counters)) {
          $Now = $Counters.ReadTransferCount + $Counters.WriteTransferCount +
            $Counters.OtherTransferCount
          if ($Now -ne $Seen) { $Seen = $Now; $Moved = $Clock.Elapsed.TotalSeconds }
        }
        $At = $Clock.Elapsed.TotalSeconds
        if ($Moved -gt $Told -and $At - $Told -ge 1) {
          [Console]::Error.WriteLine('moxi-remote-progress'); $Told = $At
        }
        if ($At - $Moved -ge $Silence) {
          try { $Tar.Kill() } catch {}
          [void]$Tar.WaitForExit(5000)
          Remote-Fail "the shipped tree stalled for $SilenceText seconds"
        }
      }
      if ($Tar.ExitCode -ne 0) { Remote-Fail 'tar could not extract the shipped tree' }
      if ($NamesText) { Remote-Rename $Tree $NamesText }
    }
    $Done = $true
    [Console]::Out.WriteLine($RunDir)
  } finally {
    if (-not $Done) { try { Remote-RemoveTree $RunDir } catch {} }
  }
}

function Remote-Native() {
  if ('MoxiRemote.Native' -as [type]) { return }
  Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace MoxiRemote {
  [StructLayout(LayoutKind.Sequential)] public struct BasicLimits {
    public long PerProcessUserTimeLimit, PerJobUserTimeLimit; public uint LimitFlags;
    public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize; public uint ActiveProcessLimit;
    public IntPtr Affinity; public uint PriorityClass, SchedulingClass;
  }
  [StructLayout(LayoutKind.Sequential)] public struct IoCounters {
    public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
    public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
  }
  [StructLayout(LayoutKind.Sequential)] public struct ExtendedLimits {
    public BasicLimits BasicLimitInformation; public IoCounters IoInfo;
    public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
  }
  public static class Native {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] public static extern bool CreateDirectoryW(string path, IntPtr attributes);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr CreateJobObject(IntPtr a, string n);
    [DllImport("kernel32.dll")] public static extern bool SetInformationJobObject(IntPtr j, int c, IntPtr i, uint l);
    [DllImport("kernel32.dll")] public static extern bool AssignProcessToJobObject(IntPtr j, IntPtr p);
    [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] public static extern bool GetProcessIoCounters(IntPtr p, out IoCounters c);
  }
}
'@
}

function Remote-NewJob() {
  Remote-Native
  $Job = [MoxiRemote.Native]::CreateJobObject([IntPtr]::Zero, $null)
  if ($Job -eq [IntPtr]::Zero) { Remote-Fail 'could not create the process job' }
  $Info = New-Object MoxiRemote.ExtendedLimits
  # The nested struct comes back as a copy: set its flag there, then store it back.
  $Basic = $Info.BasicLimitInformation
  $Basic.LimitFlags = 0x2000
  $Info.BasicLimitInformation = $Basic
  $Size = [Runtime.InteropServices.Marshal]::SizeOf($Info)
  $Ptr = [Runtime.InteropServices.Marshal]::AllocHGlobal($Size)
  try {
    [Runtime.InteropServices.Marshal]::StructureToPtr($Info, $Ptr, $false)
    if (-not [MoxiRemote.Native]::SetInformationJobObject($Job, 9, $Ptr, $Size)) {
      [MoxiRemote.Native]::CloseHandle($Job) | Out-Null
      Remote-Fail 'could not set the process job to end on close'
    }
  } finally { [Runtime.InteropServices.Marshal]::FreeHGlobal($Ptr) }
  return $Job
}

function Remote-Wrapper([string]$RunDir, [string]$Here, [string]$Mode, [string]$Line,
    [string[]]$EnvPairs, [string[]]$Words, [bool]$SystemTemp) {
  $Encode = {
    param($Text)
    "'" + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([string]$Text)) + "'"
  }
  $Temp = '$true'; if ($SystemTemp) { $Temp = '$false' }
  $Values = [ordered]@{
    '@GATE@' = (& $Encode (Join-Path $RunDir 'tmp\.remote-gate'))
    '@HERE@' = (& $Encode $Here)
    '@SCRATCH@' = (& $Encode (Join-Path $RunDir 'tmp'))
    '@TAG@' = (& $Encode ([IO.Path]::GetFileName($RunDir)))
    '@SETTEMP@' = $Temp
    '@MODE@' = (& $Encode $Mode)
    '@LINE@' = (& $Encode $Line)
    '@ENV@' = (@($EnvPairs | ForEach-Object { & $Encode $_ }) -join ',')
    '@WORDS@' = (@($Words | ForEach-Object { & $Encode $_ }) -join ',')
  }
  # Command words start one process whose command line quotes each word by the C
  # runtime's rules, so an empty word, a quote or a space arrives as it was sent.
  $Body = @'
$ProgressPreference = 'SilentlyContinue'
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1"
Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1"
function D([string]$v) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($v)) }
function Q([string]$a) {
  if ($a.Length -gt 0 -and $a -notmatch '[\s"]') { return $a }
  $s = '"'; $n = 0
  foreach ($c in $a.ToCharArray()) {
    if ($c -eq '\') { $n++; continue }
    if ($c -eq '"') { $s += ('\' * (2 * $n + 1)) + '"' } else { $s += ('\' * $n) + $c }
    $n = 0
  }
  return $s + ('\' * (2 * $n)) + '"'
}
$gate = D @GATE@
$waited = [Diagnostics.Stopwatch]::StartNew()
while (-not [IO.File]::Exists($gate)) {
  if ($waited.Elapsed.TotalSeconds -ge 60) { exit 125 }
  Start-Sleep -Milliseconds 20
}
try {
  Set-Location -LiteralPath (D @HERE@)
  foreach ($p in @(@ENV@)) {
    $x = D $p; $a = $x.IndexOf('=')
    [Environment]::SetEnvironmentVariable($x.Substring(0, $a), $x.Substring($a + 1), 'Process')
  }
  [Environment]::SetEnvironmentVariable('MOXI_WORK_RUN', (D @TAG@), 'Process')
  if (@SETTEMP@) {
    $t = D @SCRATCH@
    foreach ($n in @('TEMP', 'TMP', 'PYTEST_DEBUG_TEMPROOT')) {
      [Environment]::SetEnvironmentVariable($n, $t, 'Process')
    }
  }
  if ((D @MODE@) -eq 'line') {
    $global:LASTEXITCODE = $null
    Invoke-Expression (D @LINE@)
    if ($null -eq $LASTEXITCODE) { exit 0 } else { exit $LASTEXITCODE }
  }
  $w = @(@(@WORDS@) | ForEach-Object { D $_ })
  if ($w.Count -eq 0) { exit 125 }
  $rest = @(); if ($w.Count -gt 1) { $rest = @($w[1..($w.Count - 1)]) }
  $app = Get-Command -Name $w[0] -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($null -eq $app) {
    $global:LASTEXITCODE = $null
    & $w[0] @rest
    if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE } elseif ($?) { exit 0 } else { exit 1 }
  }
  $info = New-Object Diagnostics.ProcessStartInfo
  $info.FileName = $app.Source
  $info.Arguments = (@($rest | ForEach-Object { Q $_ }) -join ' ')
  $info.UseShellExecute = $false
  $info.WorkingDirectory = (Get-Location).ProviderPath
  $child = [Diagnostics.Process]::Start($info)
  $child.WaitForExit()
  exit $child.ExitCode
} catch { [Console]::Error.WriteLine("moxi remote run: $_"); exit 125 }
'@
  foreach ($Key in $Values.Keys) { $Body = $Body.Replace($Key, $Values[$Key]) }
  $Path = Join-Path $RunDir 'tmp\run.ps1'
  [IO.File]::WriteAllText($Path, $Body, (New-Object Text.UTF8Encoding($false)))
  return $Path
}

function Remote-Run([string]$WorkRaw, [string]$RunDir, [string]$Cwd,
    [string]$TimeoutText, [string]$SilenceText, [string]$SystemTempText, [string]$Mode,
    [string]$Line,
    [string]$EnvCountText, [string]$ArgCountText) {
  $Work = Remote-Guard $WorkRaw $false
  $FullRun = [IO.Path]::GetFullPath($RunDir)
  if (-not $FullRun.StartsWith($Work + '\', [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail 'run is outside work_dir'
  }
  if (-not [IO.Directory]::Exists($FullRun) -or (Remote-IsReparse $FullRun) -or
      -not (Remote-IsMarker (Join-Path $FullRun 'moxi-work.marker'))) {
    Remote-Fail 'run directory is not marked'
  }
  $Here = [IO.Path]::GetFullPath((Join-Path (Join-Path $FullRun 'tree') $Cwd))
  $Tree = [IO.Path]::GetFullPath((Join-Path $FullRun 'tree'))
  if (-not $Here.StartsWith($Tree, [StringComparison]::OrdinalIgnoreCase) -or
      -not [IO.Directory]::Exists($Here)) { Remote-Fail 'command directory leaves the shipped tree' }
  $EnvCount = [int]$EnvCountText; $ArgCount = [int]$ArgCountText
  $Rest = @($args)
  if ($Rest.Count -ne $EnvCount + $ArgCount) { Remote-Fail 'command value count differs' }
  $EnvPairs = @(); if ($EnvCount -gt 0) { $EnvPairs = @($Rest[0..($EnvCount-1)]) }
  $Words = @(); if ($ArgCount -gt 0) { $Words = @($Rest[$EnvCount..($Rest.Count-1)]) }
  $Wrapper = Remote-Wrapper $FullRun $Here $Mode $Line $EnvPairs $Words ($SystemTempText -eq '1')
  $Info = New-Object Diagnostics.ProcessStartInfo
  $Info.FileName = 'powershell.exe'; $Info.UseShellExecute = $false
  $Info.RedirectStandardInput = $true
  $Info.WorkingDirectory = $Here
  $Info.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $Wrapper + '"'
  $Process = New-Object Diagnostics.Process; $Process.StartInfo = $Info
  # The lifeline reads the near side's heartbeat with Windows' own findstr on this
  # process's stdin, never with a PowerShell read: a .NET read of an sshd stdin that starts
  # while the pipe is empty is never woken by the bytes that arrive after it. The pattern
  # matches no heartbeat, so findstr writes nothing; each byte it reads shows in its I/O
  # counters, and it exits when stdin closes.
  $ReaderExe = [IO.Path]::Combine([Environment]::SystemDirectory, 'findstr.exe')
  if (-not [IO.File]::Exists($ReaderExe)) { $ReaderExe = 'findstr.exe' }
  $ReaderInfo = New-Object Diagnostics.ProcessStartInfo
  $ReaderInfo.FileName = $ReaderExe; $ReaderInfo.UseShellExecute = $false
  $ReaderInfo.Arguments = '/x /c:moxi-remote-heartbeat'
  $ReaderInfo.WorkingDirectory = [Environment]::SystemDirectory
  $Reader = New-Object Diagnostics.Process; $Reader.StartInfo = $ReaderInfo
  $Job = Remote-NewJob
  try {
    if (-not $Process.Start()) { Remote-Fail 'could not start the command' }
    if (-not [MoxiRemote.Native]::AssignProcessToJobObject($Job, $Process.Handle)) {
      try { $Process.Kill() } catch {}; Remote-Fail 'could not put the command in its process job'
    }
    $Process.StandardInput.Close()
    if (-not $Reader.Start()) { Remote-Fail 'could not start the heartbeat reader' }
    if (-not [MoxiRemote.Native]::AssignProcessToJobObject($Job, $Reader.Handle)) {
      try { $Reader.Kill() } catch {}
      Remote-Fail 'could not put the heartbeat reader in its process job'
    }
    Add-Content -LiteralPath (Join-Path $FullRun 'moxi-work.marker') -Encoding UTF8 -Value @(
      "pid=$($Process.Id)", "started=$($Process.StartTime.ToUniversalTime().ToString('o'))")
    # The command waits for this gate, so it runs only once the reader reads.
    [IO.File]::WriteAllText((Join-Path $FullRun 'tmp\.remote-gate'), '')
    $Read = [uint64]0
    $LastBeat = [Diagnostics.Stopwatch]::StartNew()
    $Whole = [Diagnostics.Stopwatch]::StartNew()
    $Reason = $null
    while (-not $Process.HasExited) {
      if ($Reader.HasExited) { $Reason = 'lost'; break }
      $Counters = New-Object MoxiRemote.IoCounters
      if ([MoxiRemote.Native]::GetProcessIoCounters($Reader.Handle, [ref]$Counters) -and
          $Counters.ReadTransferCount -ne $Read) {
        $Read = $Counters.ReadTransferCount; $LastBeat.Restart()
      }
      if ($LastBeat.Elapsed.TotalSeconds -ge [double]$SilenceText) { $Reason = 'lost'; break }
      if ($Whole.Elapsed.TotalSeconds -ge [double]$TimeoutText) { $Reason = 'timeout'; break }
      Start-Sleep -Milliseconds 100
    }
    if ($null -eq $Reason) { $Process.WaitForExit(); $Code = $Process.ExitCode }
    elseif ($Reason -eq 'timeout') { $Code = 124 } else { $Code = 255 }
  } finally {
    [MoxiRemote.Native]::CloseHandle($Job) | Out-Null
    if (-not $Process.HasExited) { $Process.WaitForExit(5000) | Out-Null }
    try { if (-not $Reader.HasExited) { $Reader.Kill(); $Reader.WaitForExit(5000) | Out-Null } }
    catch {}
    Remote-TakeWithin $FullRun 15 | Out-Null
  }
  $global:LASTEXITCODE = $Code
}

function Remote-Remove([string]$WorkRaw, [string]$RunDir) {
  $Work = Remote-Guard $WorkRaw $false
  $FullRun = [IO.Path]::GetFullPath($RunDir)
  if (-not $FullRun.StartsWith($Work + '\', [StringComparison]::OrdinalIgnoreCase)) {
    Remote-Fail 'run is outside work_dir'
  }
  if (-not [IO.Directory]::Exists($FullRun)) {
    $HalfRemoved = $FullRun + '.moxi-sweep'
    if ([IO.Directory]::Exists($HalfRemoved) -and -not (Remote-IsReparse $HalfRemoved)) {
      $FullRun = $HalfRemoved
      if (-not [IO.File]::Exists((Join-Path $FullRun 'moxi-work.marker'))) {
        try { [IO.Directory]::Delete((Remote-Long $FullRun), $false); return }
        catch { Remote-Fail 'half-removed folder is not empty and has no marker' }
      }
    } else { return }
  }
  if ((Remote-IsReparse $FullRun) -or
      -not (Remote-IsMarker (Join-Path $FullRun 'moxi-work.marker'))) {
    Remote-Fail 'run directory is not marked'
  }
  if (-not (Remote-Take $FullRun)) { Remote-Fail 'folder is still in use or could not be removed' }
}
