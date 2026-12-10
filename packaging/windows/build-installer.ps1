[CmdletBinding()]
param(
    [string]$CompilerPath,
    [switch]$Smoke
)

$ErrorActionPreference = 'Stop'
$repository = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $CompilerPath) {
    $candidates = @(
        (Join-Path $repository 'dist\windows-tools\InnoSetup\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 7\ISCC.exe')
    )
    $CompilerPath = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $CompilerPath -or -not (Test-Path -LiteralPath $CompilerPath -PathType Leaf)) {
    throw 'Inno Setup compiler not found. Use -CompilerPath with the path to ISCC.exe.'
}

$appPath = Join-Path $repository 'dist\windows-app\ReviewDesk'
$iconPath = Join-Path $PSScriptRoot 'ReviewDesk.ico'
if (-not (Test-Path -LiteralPath (Join-Path $appPath 'ReviewDesk.exe') -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $appPath '_internal') -PathType Container) -or
    -not (Test-Path -LiteralPath (Join-Path $appPath 'LICENSE') -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $appPath 'licenses/THIRD-PARTY-NOTICES.txt') -PathType Leaf) -or
    -not (Test-Path -LiteralPath $iconPath -PathType Leaf)) {
    throw 'Build the ReviewDesk desktop bundle, icon, and license notices before building its installer.'
}

$versionSource = Get-Content -LiteralPath (Join-Path $repository 'reviewdesk\__init__.py') -Raw
if ($versionSource -notmatch '__version__\s*=\s*"(?<version>\d+\.\d+\.\d+)"') {
    throw 'ReviewDesk version is not in the expected format.'
}
$options = @("/DAppVersion=$($Matches.version)")
if ($Smoke) { $options += '/DTestInstall=1' }

& $CompilerPath @options (Join-Path $PSScriptRoot 'ReviewDesk.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compiler exited with code $LASTEXITCODE." }
