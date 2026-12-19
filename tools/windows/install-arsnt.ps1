<#
.SYNOPSIS
Install ARSNT on Windows, through WSL2 (#141). Safe to run again: each step is skipped when it's done.

.DESCRIPTION
OPM Flow has no Windows build, so ARSNT runs in Ubuntu 24.04 under WSL2, which is part of Windows. This script:

  1. turns on WSL2 if it isn't (needs administrator rights, and a restart: then run this again);
  2. installs Ubuntu 24.04 in WSL, with a Linux user (you choose its password);
  3. installs ARSNT there as on Ubuntu: the apt package, Java 17 and OPM Flow (get.sh);
  4. installs Claude Code in Ubuntu unless disabled or using command line only;
  5. installs ResInsight for Windows (the results viewer) in %LOCALAPPDATA%\Programs\ResInsight;
  6. creates the agents' workspace (~/ars-agents in Ubuntu), checked by arsnt doctor;
  7. adds "ARSNT" to the Start menu: a terminal in the workspace.

Download it from the latest release and run it in PowerShell:

  irm https://github.com/agugun/arsnt/releases/latest/download/install-arsnt.ps1 -OutFile install-arsnt.ps1
  powershell -ExecutionPolicy Bypass -File .\install-arsnt.ps1

Your Windows files are in Ubuntu under /mnt/c (C:\Users\me\Exports is /mnt/c/Users/me/Exports), and the
workspace is in Explorer under \\wsl.localhost\Ubuntu-24.04\home\<user>\ars-agents.

.PARAMETER Distro
The WSL distribution (default Ubuntu-24.04; ARSNT needs Ubuntu 24.04 or newer).
.PARAMETER User
The Linux user to create in a new distribution (default: your Windows user name, in lower case).
.PARAMETER Workspace
The agents' workspace in Ubuntu (default ~/ars-agents).
.PARAMETER Version
A release (vX.Y.Z) instead of the latest.
.PARAMETER AptRepo
A local apt repository folder (tests): ARSNT from there instead of the release.
.PARAMETER GetSh
A local get.sh (tests) instead of the release's.
.PARAMETER NoPassword
Don't ask for the new Linux user's password (tests; set it later with: wsl -u root passwd <user>).
.PARAMETER Client
Use none for command line only, or claude, codex, antigravity, comma-separated
(#288). Without it, asked at the start; 'claude' for Claude Code only, without the question.
.PARAMETER NoClaude
Don't install Claude Code in Ubuntu.
.PARAMETER NoResInsight
Don't install ResInsight for Windows.
.PARAMETER NoShortcut
Don't add ARSNT to the Start menu.
.PARAMETER Studio
Install ARSNT Studio too, the optional desktop workbench (#402), from its own apt repository (it opens through
WSLg). Without it, Studio isn't installed and nothing is asked about it.
#>
[CmdletBinding()]
param(
    [string]$Distro = 'Ubuntu-24.04',
    [string]$User,
    [string]$Workspace = '~/ars-agents',
    [string]$Client,
    [string]$Version,
    [string]$AptRepo,
    [string]$GetSh,
    [switch]$NoPassword,
    [switch]$NoClaude,
    [switch]$NoResInsight,
    [switch]$NoShortcut,
    [switch]$Studio
)

# not 'Stop': Windows PowerShell 5.1 turns a native program's stderr into an error then; exit codes are checked
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'          # Invoke-WebRequest is many times faster without its progress bar
$env:WSL_UTF8 = '1'                               # wsl.exe's own messages in UTF-8, not UTF-16
$Releases = 'https://github.com/agugun/arsnt/releases'
$RestartNeeded = 3010

function Ok([string]$m)   { Write-Host "ok   $m" -ForegroundColor Green }
function Step([string]$m) { Write-Host "`n== $m" -ForegroundColor White }
function Warn([string]$m) { Write-Host "warn $m" -ForegroundColor Yellow }
function Fail([string]$m, [int]$code = 1) { Write-Host "FAIL $m" -ForegroundColor Red; exit $code }

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# a bash script run in the distribution, from a file (no quoting through wsl.exe's command line); its output shown,
# its exit code returned; with -Capture its output returned (a failure stops the install). --exec everywhere:
# without it wsl.exe hands the command line to a shell, which eats a Windows path's backslashes.
function Invoke-Wsl([string]$Script, [string]$As = 'root', [switch]$Capture) {
    $f = Join-Path $env:TEMP ('arsnt-' + [guid]::NewGuid().ToString('N') + '.sh')
    [IO.File]::WriteAllText($f, "set -euo pipefail`n" + ($Script -replace "`r`n", "`n"))
    try {
        $lf = (& wsl.exe -d $Distro -u root --exec wslpath -a ($f -replace '\\', '/') | Out-String).Trim()
        if (-not $lf) { Fail "WSL can't see $f (wslpath); is $Distro running?" }
        if ($Capture) {
            $out = (& wsl.exe -d $Distro -u $As --exec bash -l $lf | Out-String).Trim()
            if ($LASTEXITCODE -ne 0) { Fail "in $Distro, as ${As}: $($Script.Trim()) failed: $out" }
            return $out
        }
        & wsl.exe -d $Distro -u $As --exec bash -l $lf | Out-Host
        return $LASTEXITCODE
    } finally {
        Remove-Item -Force $f -ErrorAction SilentlyContinue
    }
}

function Q([string]$s) { "'" + ($s -replace "'", "'\''") + "'" }     # a bash single-quoted word

function Get-Distros {
    try { return @(& wsl.exe -l -q 2>$null | ForEach-Object { ($_ -replace "`0", '').Trim() } | Where-Object { $_ }) }
    catch { return @() }
}

# which AI tools (#288): asked now, before the long steps, as get.sh and `arsnt workspace create` ask it; not in CI
# unattended installations require -Client
if (-not $PSBoundParameters.ContainsKey('Client') -and -not $env:CI -and [Environment]::UserInteractive `
        -and -not [Console]::IsInputRedirected) {
    Write-Host "`nChoose a workspace option (comma-separate AI clients, choose 2 alone)"
    Write-Host '  1 Claude Code   2 Command line only (no AI client)   3 Codex CLI   4 Antigravity CLI'
    $names = @{ '1' = 'claude'; '2' = 'none'; '3' = 'codex'; '4' = 'antigravity' }
    foreach ($try in 1..3) {
        $words = @((Read-Host '>') -split '[,\s]+' | Where-Object { $_ } |
                   ForEach-Object { $w = $_.ToLower(); if ($names.ContainsKey($w)) { $names[$w] } else { $w } })
        if ($words.Count -gt 0 -and -not ($words | Where-Object { $_ -notin $names.Values }) -and ($words.Count -le 1 -or $words -notcontains 'none')) {
            if ($words) { $Client = ($words | Select-Object -Unique) -join ',' }
            break
        }
        Write-Host '  choose 1 to 4, or the tools'' names'
    }
}
if ($Client -notmatch '^(none|(claude|codex|antigravity)(,(claude|codex|antigravity))*)$') {
    Fail 'Choose -Client none alone, or claude, codex, antigravity'
}
$others = @(($Client -split ',') | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ -and $_ -ne 'claude' })

$cliOnly = ([string]$Client).Trim() -eq 'none'
if ($cliOnly) { $NoClaude = $true }


# ------------------------------------------------------------------ 1. WSL2
Step 'WSL2'
$policy = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\WSL' -ErrorAction SilentlyContinue
if ($policy -and $null -ne $policy.AllowWSL -and $policy.AllowWSL -eq 0) {
    Fail "WSL is turned off by your organisation's policy (AllowWSL = 0 under HKLM\SOFTWARE\Policies\WSL). Ask IT to allow WSL2 for ARSNT: OPM Flow has no Windows build."
}
$wslReady = $false
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    & wsl.exe --status *> $null
    $wslReady = ($LASTEXITCODE -eq 0)
}
if (-not $wslReady) {
    $cs = Get-CimInstance Win32_ComputerSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    if (-not $cs.HypervisorPresent -and -not $cpu.VirtualizationFirmwareEnabled) {
        Fail 'Virtualisation is turned off in this computer''s firmware (BIOS/UEFI), and WSL2 needs it: restart into the firmware setup, turn on Intel VT-x or AMD-V (SVM), save, and run this again. On a company laptop, ask IT.'
    }
    if (-not (Test-Admin)) {
        Fail 'WSL2 is not installed, and turning it on needs administrator rights: open PowerShell with "Run as administrator" and run this again (or ask IT to install WSL2). The later steps don''t need it.'
    }
    $out = & wsl.exe --install -d $Distro --no-launch 2>&1 | Out-String     # WSL and Ubuntu in one go
    Write-Host $out
    if ($out -match '0x80370102|virtuali[sz]ation') {
        Fail 'WSL2 needs virtualisation turned on in the firmware (BIOS/UEFI): Intel VT-x or AMD-V (SVM). Turn it on and run this again.'
    }
    if ($out -match 'polic') { Fail "WSL is blocked by a policy on this computer: ask IT to allow WSL2. ($($out.Trim()))" }
    & wsl.exe --status *> $null
    if ($LASTEXITCODE -ne 0) {
        Fail 'WSL2 is installed: restart Windows, then run install-arsnt.ps1 again to go on.' $RestartNeeded
    }
}
& wsl.exe --set-default-version 2 *> $null
Ok 'WSL2 is on'

# ------------------------------------------------------------------ 2. Ubuntu 24.04 and its user
Step "$Distro in WSL"
if ((Get-Distros) -notcontains $Distro) {
    $out = & wsl.exe --install -d $Distro --no-launch 2>&1 | Out-String
    Write-Host $out
    if ((Get-Distros) -notcontains $Distro) {
        # a Store distribution registers on its first start: as root, so its first-start questions are left out
        $launcher = ($Distro -replace '[-.]', '').ToLower() + '.exe'           # Ubuntu-24.04 -> ubuntu2404.exe
        if (Get-Command $launcher -ErrorAction SilentlyContinue) { & $launcher install --root | Out-Host }
    }
    if ((Get-Distros) -notcontains $Distro) {
        if ($out -match '0x80370102|virtuali[sz]ation') {
            Fail 'WSL2 needs virtualisation turned on in the firmware (BIOS/UEFI): Intel VT-x or AMD-V (SVM).'
        }
        Fail "$Distro could not be installed (see above). Try: wsl --install -d $Distro, then run this again."
    }
}
$v = Invoke-Wsl '. /etc/os-release; echo "$VERSION_ID"' -Capture
if ($v -notmatch '^\d+\.\d+$') { Fail "$Distro doesn't say its Ubuntu version (/etc/os-release): '$v'" }
if ([version]$v -lt [version]'24.04') { Fail "$Distro is Ubuntu ${v}: ARSNT needs Ubuntu 24.04 or newer (-Distro Ubuntu-24.04)." }
Ok "$Distro (Ubuntu $v)"

# the user asked for (-User), else the distribution's own first user (uid 1000), else a new one named after yours
if ($User) { $linuxUser = Invoke-Wsl "getent passwd $(Q $User) | cut -d: -f1 || true" -Capture }
else       { $linuxUser = Invoke-Wsl 'getent passwd 1000 | cut -d: -f1 || true' -Capture }
if (-not $linuxUser) {
    if (-not $User) { $User = ($env:USERNAME.ToLower() -replace '[^a-z0-9_-]', '') }
    if ($User -notmatch '^[a-z_][a-z0-9_-]*$') { Fail "'$User' isn't a Linux user name: give one with -User" }
    $code = Invoke-Wsl @"
useradd -m -s /bin/bash -G sudo $(Q $User)
grep -q '^\[user\]' /etc/wsl.conf 2>/dev/null || printf '\n[user]\ndefault=%s\n' $(Q $User) >> /etc/wsl.conf
"@
    if ($code -ne 0) { Fail "could not create the Linux user $User" }
    & wsl.exe --terminate $Distro *> $null                                  # the default user takes effect
    $linuxUser = $User
    if (-not $NoPassword) {
        Write-Host "Choose a password for $linuxUser in Ubuntu (sudo asks for it; it needn't be your Windows one):"
        & wsl.exe -d $Distro -u root --exec passwd $linuxUser
        if ($LASTEXITCODE -ne 0) { Fail "the password wasn't set: run wsl -d $Distro -u root passwd $linuxUser" }
    }
    Ok "Linux user $linuxUser, the default in $Distro"
} else {
    Ok "Linux user $linuxUser"
}

# ------------------------------------------------------------------ 3. ARSNT, Java 17 and OPM Flow
Step 'ARSNT in Ubuntu (the apt package, Java 17, OPM Flow)'
$envs = @('export DEBIAN_FRONTEND=noninteractive', 'export NO_WORKSPACE=1')     # step 6 makes the workspace
# Studio, decided here: get.sh would otherwise ask at WSL's terminal, where nobody answers (#402)
if ($Studio) { $envs += 'export WITH_STUDIO=1' } else { $envs += 'export WITH_STUDIO=0' }
if ($Version) { $envs += "export VERSION=$(Q $Version)" }
if ($AptRepo) {
    if (-not (Test-Path (Join-Path $AptRepo 'InRelease'))) { Fail "$AptRepo isn't an apt repository (no InRelease)" }
    $lrepo = Invoke-Wsl "wslpath -a $(Q (Resolve-Path $AptRepo).Path)" -Capture
    $envs += "rm -rf /var/lib/arsnt-apt && cp -r $(Q $lrepo) /var/lib/arsnt-apt"
    $envs += 'export ARSNT_APT_URL=file:///var/lib/arsnt-apt/'
}
if ($GetSh) {
    $lget = Invoke-Wsl "wslpath -a $(Q (Resolve-Path $GetSh).Path)" -Capture
    $run = "bash $(Q $lget)"
} else {
    $from = if ($Version) { "download/$Version" } else { 'latest/download' }
    $run = "curl -fsSL $Releases/$from/get.sh | bash"
}
$code = Invoke-Wsl (($envs + $run) -join "`n")
if ($code -ne 0) { Fail 'installing ARSNT in Ubuntu failed (see above)' }
Ok (Invoke-Wsl 'arsnt --version' -Capture)

# ------------------------------------------------------------------ 4. Claude Code
if (-not $NoClaude) {
    Step 'Claude Code in Ubuntu'
    $code = Invoke-Wsl 'command -v claude >/dev/null || curl -fsSL https://claude.ai/install.sh | bash' -As $linuxUser
    if ($code -ne 0) { Warn 'Claude Code was not installed: in the ARSNT terminal, run: curl -fsSL https://claude.ai/install.sh | bash' }
    else { Ok 'Claude Code (start it in the workspace with: claude)' }
}

# ------------------------------------------------------------------ 5. ResInsight for Windows
if (-not $NoResInsight) {
    Step 'ResInsight for Windows (the results viewer)'
    $place = Join-Path $env:LOCALAPPDATA 'Programs\ResInsight'
    $have = Get-ChildItem -Path $place -Filter ResInsight.exe -Recurse -Depth 1 -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($have) {
        Ok "ResInsight already installed: $($have.FullName)"
    } else {
        try {
            $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/OPM/ResInsight/releases/latest' -Headers @{ 'User-Agent' = 'arsnt-installer' } -ErrorAction Stop
            $asset = $rel.assets | Where-Object { $_.name -match '_win64\.zip$' } | Select-Object -First 1
            if (-not $asset) { throw "no Windows build in ResInsight $($rel.tag_name)" }
            $tmp = Join-Path $env:TEMP ('arsnt-resinsight-' + [guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $tmp | Out-Null
            $zip = Join-Path $tmp $asset.name
            Write-Host "     $($asset.browser_download_url)"
            Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing -ErrorAction Stop
            Expand-Archive -Path $zip -DestinationPath (Join-Path $tmp 'x') -ErrorAction Stop
            $exe = Get-ChildItem -Path (Join-Path $tmp 'x') -Filter ResInsight.exe -Recurse | Select-Object -First 1
            if (-not $exe) { throw "no ResInsight.exe in $($asset.name)" }
            New-Item -ItemType Directory -Force -Path $place | Out-Null
            $dest = Join-Path $place ([IO.Path]::GetFileNameWithoutExtension($asset.name))
            Move-Item -Path $exe.DirectoryName -Destination $dest -ErrorAction Stop
            Remove-Item -Recurse -Force $tmp
            Ok "ResInsight $($rel.tag_name): $dest\ResInsight.exe"
        } catch {
            Warn "ResInsight for Windows was not installed ($_): download its win64 zip from https://github.com/OPM/ResInsight/releases and unzip it into $place"
        }
    }
}

# ------------------------------------------------------------------ 6. the workspace
Step 'ARSNT workspace'
$ws = if ($Workspace -like '~/*') { '"$HOME"/' + (Q $Workspace.Substring(2)) } else { Q $Workspace }
$code = Invoke-Wsl @"
ws=$ws
clients=$(Q $Client)
if [ -f "`$ws/arsnt.toml" ]; then verb=update; else verb=create; fi
arsnt workspace "`$verb" "`$ws" `${clients:+--client "`$clients"} </dev/null
"@ -As $linuxUser
if ($code -ne 0) { Fail 'the workspace was not created (see above)' }
$wsPath = Invoke-Wsl "ws=$ws; echo `"`$ws`"" -As $linuxUser -Capture
Ok "workspace $wsPath (in Explorer: \\wsl.localhost\$Distro$($wsPath -replace '/', '\'))"

# ------------------------------------------------------------------ 7. the Start menu
if (-not $NoShortcut) {
    $lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'ARSNT.lnk'
    $sh = New-Object -ComObject WScript.Shell
    $s = $sh.CreateShortcut($lnk)
    $s.TargetPath = Join-Path $env:SystemRoot 'System32\wsl.exe'
    $s.Arguments = "-d $Distro --cd $wsPath"
    $s.WorkingDirectory = $env:USERPROFILE
    $s.Description = 'ARSNT terminal in the workspace (Ubuntu in WSL)'
    $s.Save()
    Ok "Start menu: ARSNT ($lnk)"
}

if ($cliOnly) {
    Write-Host 'Installed. Open ARSNT from the Start menu and run arsnt --help.'
    return
}
Write-Host @"

Installed. Open ARSNT from the Start menu (a terminal in the workspace), then start Claude Code:
  claude
$(($others | ForEach-Object { @{ codex = '  codex         # Codex CLI'; antigravity = '  agy           # Antigravity CLI' }[$_] }) -join "`n")
Your Windows files are under /mnt/c in Ubuntu (C:\Users\$env:USERNAME is /mnt/c/Users/$env:USERNAME).
Run this script again to repair or update the install; inside Ubuntu, sudo apt upgrade updates ARSNT.
"@
