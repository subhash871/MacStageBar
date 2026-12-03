$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = Join-Path $Root "build"
if (!(Test-Path $BuildDir)) {
    New-Item -ItemType Directory -Path $BuildDir | Out-Null
}

$Gcc = "gcc"
$Windres = "windres"

Write-Host "[1/2] Compiling Windows manifest & version resources..."
& $Windres -i (Join-Path $Root "res\app.rc") -o (Join-Path $BuildDir "app_res.o") -I (Join-Path $Root "res")

Write-Host "[2/2] Compiling MacStageBar.exe (macOS Stage Manager for Windows)..."
$Sources = @(
    (Join-Path $Root "src\main.c"),
    (Join-Path $Root "src\config.c"),
    (Join-Path $Root "src\stage_manager.c"),
    (Join-Path $Root "src\stage_renderer.c"),
    (Join-Path $Root "src\fly_anim.c"),
    (Join-Path $BuildDir "app_res.o")
)

$OutExe = Join-Path $Root "MacStageBar.exe"

& $Gcc -std=c11 -O2 -Wall -Wextra -mwindows -fuse-ld=bfd `
    -DWINVER=0x0A00 -D_WIN32_WINNT=0x0A00 `
    @Sources `
    -o $OutExe `
    -ldwmapi -lgdiplus -lgdi32 -luser32 -lshell32 -lpsapi -lshlwapi -lole32 -lwinmm -lm

if ($LASTEXITCODE -ne 0) {
    throw "Build failed with exit code $LASTEXITCODE"
}

$Info = Get-Item $OutExe
Write-Host "Build succeeded: $($Info.FullName) ($([math]::Round($Info.Length / 1KB, 1)) KB)"
