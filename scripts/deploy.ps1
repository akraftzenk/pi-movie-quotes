<#
.SYNOPSIS
Copies the app from this PC to the Pi and restarts the frame. No commit or push needed.

.EXAMPLE
.\scripts\deploy.ps1           # copy, then restart the frame (a new quote draws in ~30 s)
.\scripts\deploy.ps1 -Logs     # same, then follow the frame's log (Ctrl+C to stop)
.\scripts\deploy.ps1 -Setup    # first time only: also installs everything on the Pi

.NOTES
What is copied: config.toml, requirements.txt, moviequotes/, assets/, scripts/, deploy/,
data/ (his ratings.csv) and cache/posters/. The Pi keeps its own quote and ratings caches
and its .venv. On the Pi, config.toml is always switched to display = "inky".
#>
param(
    [string]$Target = "moviequotes",  # an SSH host alias from ~/.ssh/config, or user@host
    [switch]$Setup,
    [switch]$Logs
)
$ErrorActionPreference = "Stop"

$repo = Split-Path -Parent $PSScriptRoot
$include = @("config.toml", "requirements.txt", "moviequotes", "assets", "scripts", "deploy",
             "data", "cache/posters") | Where-Object { Test-Path (Join-Path $repo $_) }
$archive = Join-Path ([IO.Path]::GetTempPath()) "pi-movie-quotes.tgz"

# Windows' own tar (bsdtar). ustar format, so the Pi's tar sees no Windows-only headers.
& "$env:SystemRoot\System32\tar.exe" --format ustar -czf $archive -C $repo `
    --exclude "__pycache__" --exclude "*.pyc" @include
if ($LASTEXITCODE) { throw "tar failed" }

Write-Host "Copying to $Target..."
& scp -q $archive "${Target}:/tmp/pi-movie-quotes.tgz"
if ($LASTEXITCODE) { throw "scp to $Target failed (is the Pi on, and does 'ssh $Target' work?)" }
Remove-Item $archive

# Code folders are replaced whole, so files deleted here disappear on the Pi too.
$step = if ($Setup) { "pi-setup.sh" } else { "pi-update.sh" }
$remote = "set -e; mkdir -p ~/pi-movie-quotes; cd ~/pi-movie-quotes; " +
          "rm -rf moviequotes assets scripts deploy; " +
          "tar -xzf /tmp/pi-movie-quotes.tgz; rm /tmp/pi-movie-quotes.tgz; " +
          "bash scripts/$step"
& ssh -t $Target $remote   # -t: a terminal, so sudo can ask for your password
if ($LASTEXITCODE) { throw "$step failed on the Pi (see the output above)" }

if ($Logs) {
    & ssh -t $Target "journalctl -u moviequotes -f -n 30"
}
