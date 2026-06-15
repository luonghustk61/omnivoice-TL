$ErrorActionPreference = "Stop"

$repo = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$dist = Join-Path $repo "dist\windows"
$payloadRoot = Join-Path $dist "payload"
$appRoot = Join-Path $payloadRoot "app"
$marker = "`n--OMNIVOICE_LOCAL_PAYLOAD_ZIP--`n"

function Copy-RepoItem($name) {
  $src = Join-Path $repo $name
  $dst = Join-Path $appRoot $name
  if (Test-Path $src -PathType Container) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    robocopy $src $dst /E /XD "__pycache__" ".pytest_cache" /XF "*.pyc" | Out-Null
    if ($LASTEXITCODE -gt 7) { throw "robocopy failed for $name ($LASTEXITCODE)" }
    $global:LASTEXITCODE = 0
  } elseif (Test-Path $src) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath $src -Destination $dst -Force
  }
}

Remove-Item -LiteralPath $dist -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $appRoot | Out-Null

Write-Host "Compiling launcher..."
$launcherOut = Join-Path $dist "OmniVoice-Local.exe"
$launcherSource = Get-Content -LiteralPath (Join-Path $PSScriptRoot "Launcher\Program.cs") -Raw
Add-Type `
  -OutputAssembly $launcherOut `
  -OutputType WindowsApplication `
  -Language CSharp `
  -TypeDefinition $launcherSource
Copy-Item -LiteralPath $launcherOut -Destination (Join-Path $appRoot "OmniVoice-Local.exe") -Force

Write-Host "Copying app files..."
Copy-RepoItem "omnivoice"
Copy-RepoItem "voice_library"
Copy-RepoItem "pyproject.toml"
Copy-RepoItem "uv.lock"
Copy-RepoItem "README.md"
Copy-RepoItem "LICENSE"
Copy-RepoItem "Start-OmniVoice-Demo.bat"
Copy-RepoItem "voice_favorites.json"

$uvSrc = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
if (Test-Path $uvSrc) {
  $uvDstDir = Join-Path $appRoot "tools\uv"
  New-Item -ItemType Directory -Force -Path $uvDstDir | Out-Null
  Copy-Item -LiteralPath $uvSrc -Destination (Join-Path $uvDstDir "uv.exe") -Force
}

Copy-Item -LiteralPath (Join-Path $PSScriptRoot "install.ps1") -Destination (Join-Path $payloadRoot "install.ps1") -Force

$payloadZip = Join-Path $dist "payload.zip"
Write-Host "Creating payload zip..."
Compress-Archive -Path (Join-Path $payloadRoot "*") -DestinationPath $payloadZip -CompressionLevel Optimal -Force

Write-Host "Compiling setup stub..."
$stub = Join-Path $dist "OmniVoice-Local-Setup-Stub.exe"
$installerSource = Get-Content -LiteralPath (Join-Path $PSScriptRoot "Installer\Program.cs") -Raw
Add-Type `
  -OutputAssembly $stub `
  -OutputType WindowsApplication `
  -Language CSharp `
  -ReferencedAssemblies "System.IO.Compression", "System.IO.Compression.FileSystem" `
  -TypeDefinition $installerSource

$setup = Join-Path $dist "OmniVoice-Local-Setup.exe"
Copy-Item -LiteralPath $stub -Destination $setup -Force

Write-Host "Embedding payload..."
$markerBytes = [System.Text.Encoding]::UTF8.GetBytes($marker)
$zipBytes = [System.IO.File]::ReadAllBytes($payloadZip)
$stream = [System.IO.File]::Open($setup, [System.IO.FileMode]::Append, [System.IO.FileAccess]::Write)
try {
  $stream.Write($markerBytes, 0, $markerBytes.Length)
  $stream.Write($zipBytes, 0, $zipBytes.Length)
}
finally {
  $stream.Dispose()
}

Write-Host "Built installer:"
Write-Host $setup
Get-Item $setup | Select-Object FullName, Length
