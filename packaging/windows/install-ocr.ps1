[CmdletBinding()]
param([string]$ModelCache = "")
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'ReviewDesk\ocr-v1'
$python = Join-Path $root 'Scripts\python.exe'
$models = Join-Path $root 'Lib\site-packages\rapid_latex_ocr\models'
$hashes = @{
    'encoder.onnx' = '01BF5DC25539CA0CD5B1BD29296EA495977A6BA5F629DC4178277809D26E5E7D'
    'decoder.onnx' = 'BD695497BF1B22279B7626F5916C79226E1E244C84355F8DA7EDFD2D921D0072'
    'image_resizer.onnx' = 'E0B075C39700F64D50400F39C8FC186BBB3B5D84D31864008313F376603ACA9D'
    'tokenizer.json' = '1DC27B18D6A518D0D5FF3F4BB7BD98521FE80AD39E5B2A246D4109F1BB9D5019'
}
if (-not (Test-Path -LiteralPath $python)) {
    & py -3.11-64 -m venv $root
    if ($LASTEXITCODE) { throw 'Install Python 3.11 x64 with the Windows Python Launcher first.' }
}
& $python -m pip --isolated --disable-pip-version-check install --only-binary=:all: --index-url https://pypi.org/simple `
    'onnxruntime==1.20.1' 'numpy==1.26.4' 'opencv-python==4.11.0.86' 'rapidocr-onnxruntime==1.4.4' 'rapid-latex-ocr==0.0.9' 'requests>=2.32,<3'
if ($LASTEXITCODE) { throw 'Could not install OCR dependencies.' }
New-Item -ItemType Directory -Force -Path $models | Out-Null
foreach ($name in $hashes.Keys) {
    $path = Join-Path $models $name
    if ((Test-Path -LiteralPath $path) -and (Get-FileHash -LiteralPath $path).Hash -eq $hashes[$name]) { continue }
    $part = "$path.part"
    if ($ModelCache) {
        Copy-Item -LiteralPath (Join-Path $ModelCache $name) -Destination $part
    } else {
        & curl.exe --fail --silent --show-error --retry 2 --location --proto '=https' --proto-redir '=https' --max-time 300 "https://github.com/RapidAI/RapidLaTeXOCR/releases/download/v0.0.0/$name" --output $part
        if ($LASTEXITCODE) { throw "Failed to download $name." }
    }
    if ((Get-FileHash -LiteralPath $part).Hash -ne $hashes[$name]) { throw "Invalid SHA-256 for $name." }
    Move-Item -LiteralPath $part -Destination $path -Force
}
& $python -I -c 'from rapid_latex_ocr import LaTeXOCR; from rapidocr_onnxruntime import RapidOCR; LaTeXOCR(); RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1)'
if ($LASTEXITCODE) { throw 'Model loading failed.' }
New-Item -Path (Join-Path $root 'ready') -ItemType File -Force | Out-Null
Write-Host 'ReviewDesk local OCR is ready. Reopen the review dialog.'

