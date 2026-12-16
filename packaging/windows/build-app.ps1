[CmdletBinding()]
param([switch]$SkipDependencyInstall)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$buildRoot = Join-Path $root 'dist/windows-build'
$appRoot = Join-Path $root 'dist/windows-app'
$python = Join-Path $buildRoot 'venv/Scripts/python.exe'
$requirements = Join-Path $PSScriptRoot 'requirements.txt'
$entry = Join-Path $PSScriptRoot 'desktop_entry.py'
$icon = Join-Path $PSScriptRoot 'ReviewDesk.ico'
$assets = Join-Path $root 'reviewdesk/web'

if ($env:OS -ne 'Windows_NT') { throw 'Build ReviewDesk for Windows on a Windows host.' }
New-Item -Path $buildRoot, $appRoot -ItemType Directory -Force | Out-Null
if (-not (Test-Path -LiteralPath $python)) {
    if ($SkipDependencyInstall) { throw 'The Windows build environment has not been prepared.' }
    & py -3.11-64 -m venv (Join-Path $buildRoot 'venv')
    if ($LASTEXITCODE) { throw 'A Windows x64 Python 3.11 installation is required to build.' }
}
if (-not $SkipDependencyInstall) {
    & $python -m pip --isolated --disable-pip-version-check install --index-url https://pypi.org/simple -r $requirements
    if ($LASTEXITCODE) { throw 'Could not install the Windows packaging requirements.' }
}

$options = @(
    '--noconfirm', '--clean', '--windowed', '--onedir', '--noupx'
    '--name', 'ReviewDesk'
    '--paths', $root
    '--specpath', $buildRoot
    '--workpath', (Join-Path $buildRoot 'work')
    '--distpath', $appRoot
    '--icon', $icon
    '--add-data', "$(Join-Path $root 'reviewdesk/ocr_worker.py'):reviewdesk"
    '--add-data', "$(Join-Path $root 'reviewdesk/ocr_windows.json'):reviewdesk"
    '--add-data', "${assets}:reviewdesk/web"
    '--add-data', "${icon}:reviewdesk/web"
    '--collect-submodules', 'uvicorn'
    '--collect-data', 'webview'
    '--hidden-import', 'webview.platforms.winforms'
    '--hidden-import', 'webview.platforms.edgechromium'
)
$pythonBase = & $python -c 'import sys; print(sys.base_prefix)'
if ($LASTEXITCODE) { throw 'Could not locate the base Python installation.' }
# Conda's extension modules use its Library/bin runtime. Supplying those DLLs avoids mismatched copies on PATH.
foreach ($dll in @('ffi.dll', 'sqlite3.dll', 'tcl86t.dll', 'tk86t.dll', 'LIBBZ2.dll',
                   'liblzma.dll', 'libssl-3-x64.dll', 'libcrypto-3-x64.dll', 'zlib.dll')) {
    $library = Join-Path $pythonBase "Library/bin/$dll"
    if (Test-Path -LiteralPath $library -PathType Leaf) {
        $options += @('--add-binary', "${library}:.")
    }
}
$options += $entry
Push-Location -LiteralPath $root
try {
    & $python -m PyInstaller @options
    if ($LASTEXITCODE) { throw 'ReviewDesk could not be packaged.' }
    & $python (Join-Path $PSScriptRoot 'prepare-license-notices.py')
    if ($LASTEXITCODE) { throw 'ReviewDesk redistribution notices could not be staged.' }
} finally {
    Pop-Location
}
Get-Item -LiteralPath (Join-Path $appRoot 'ReviewDesk/ReviewDesk.exe') | Select-Object -ExpandProperty FullName
