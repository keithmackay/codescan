param([Parameter(ValueFromRemainingArguments = $true)][string[]]$LaunchArguments)
$ErrorActionPreference = 'Stop'
$uvVersion = '0.13.10'
$pythonVersion = '3.12.12'
$projectDirectory = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))

function Get-CodeSpyglassSha256([string]$LiteralPath) {
    # Do not depend on Get-FileHash/module autoloading when called from PowerShell 7.
    $hasher = [Security.Cryptography.SHA256]::Create()
    $stream = $null
    try {
        $stream = [IO.File]::OpenRead($LiteralPath)
        return ([BitConverter]::ToString($hasher.ComputeHash($stream))).Replace('-', '').ToLowerInvariant()
    }
    finally {
        if ($null -ne $stream) { $stream.Dispose() }
        $hasher.Dispose()
    }
}

try {
    if (-not $env:CODESPYGLASS_LEGACY_ENV_NOTICE) {
        # Former CODESCAN_* variables are not read; name their replacements once.
        $stale = @(Get-ChildItem Env: | Where-Object { $_.Name -like 'CODESCAN_*' } | ForEach-Object { 'CODESPYGLASS_' + $_.Name.Substring(9).ToUpperInvariant() } | Where-Object { -not (Test-Path -LiteralPath "Env:$_") } | Sort-Object)
        if ($stale.Count -gt 0) { [Console]::Error.WriteLine('CodeSpyglass: CODESCAN_* settings are no longer read after the rename; set ' + ($stale -join ', ') + ' instead.') }
        $env:CODESPYGLASS_LEGACY_ENV_NOTICE = '1'
    }
    if (-not $env:CODESPYGLASS_LAUNCHER_CACHE_DIR -and $env:LOCALAPPDATA) {
        # Reuse the cache saved under the former name once; every entry is still verified before use.
        $legacyCache = Join-Path $env:LOCALAPPDATA 'CodeScan'; $currentCache = Join-Path $env:LOCALAPPDATA 'CodeSpyglass'
        if ([IO.Directory]::Exists($legacyCache) -and -not (Test-Path -LiteralPath $currentCache) -and (([IO.File]::GetAttributes($legacyCache) -band [IO.FileAttributes]::ReparsePoint) -eq 0)) {
            try { [IO.Directory]::Move($legacyCache, $currentCache); [Console]::Error.WriteLine("CodeSpyglass: reusing the former CodeScan tool cache ($legacyCache -> $currentCache).") }
            catch { [Console]::Error.WriteLine("CodeSpyglass: the former tool cache $legacyCache could not be moved and was left unchanged; tools will be prepared again.") }
        }
    }
    $runtimeArchitecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    if ($runtimeArchitecture -eq 'x64') { $runtimeArchitecture = 'x86_64' }
    elseif ($runtimeArchitecture -eq 'arm64') { $runtimeArchitecture = 'aarch64' }
    else { throw 'CodeSpyglass needs a 64-bit Windows processor.' }
    $runtimePlatform = "windows-$runtimeArchitecture"
    $cacheRoot = $env:CODESPYGLASS_LAUNCHER_CACHE_DIR
    if (-not $cacheRoot) { $cacheRoot = Join-Path $env:LOCALAPPDATA 'CodeSpyglass\Cache' }
    if (-not [IO.Path]::IsPathRooted($cacheRoot)) { throw 'The runtime cache must be an absolute folder path.' }
    $pins = Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'uv-pins.tsv') -Delimiter "`t"
    $pin = @($pins | Where-Object { $_.platform -eq $runtimePlatform })
    if ($pin.Count -ne 1 -or $pin[0].version -ne $uvVersion) { throw 'No verified runtime pin matches this Windows processor.' }
    $pin = $pin[0]
    if (-not $pin.url.StartsWith("https://github.com/astral-sh/uv/releases/download/$uvVersion/") -or $pin.sha256 -notmatch '^[a-f0-9]{64}$') { throw 'Invalid runtime source or checksum.' }
    $runtimeDirectory = Join-Path $cacheRoot "runtime\uv-$uvVersion-$runtimePlatform"
    New-Item -ItemType Directory -Path $runtimeDirectory -Force | Out-Null
    $uvExecutable = Join-Path $runtimeDirectory 'uv.exe'
    $executableHashFile = Join-Path $runtimeDirectory 'executable.sha256'
    $archiveFile = Join-Path $runtimeDirectory 'runtime.zip'
    $valid = (Test-Path -LiteralPath $uvExecutable -PathType Leaf) -and (Test-Path -LiteralPath $executableHashFile -PathType Leaf)
    if ($valid) { $valid = (Get-CodeSpyglassSha256 $uvExecutable) -eq (Get-Content -LiteralPath $executableHashFile -Raw).Trim() }
    if (-not $valid) {
        Write-Host 'CodeSpyglass first-time setup: downloading the verified runtime.'
        $stageDirectory = Join-Path $runtimeDirectory ([Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stageDirectory | Out-Null
        try {
            $downloadFile = Join-Path $stageDirectory 'runtime.zip'
            $cached = Test-Path -LiteralPath $archiveFile -PathType Leaf
            if ($cached) { $cached = (Get-CodeSpyglassSha256 $archiveFile) -eq $pin.sha256 }
            if ($cached) { Copy-Item -LiteralPath $archiveFile -Destination $downloadFile }
            elseif ($env:CODESPYGLASS_OFFLINE -eq '1') { throw 'The verified runtime is not cached. Connect once for installation, then retry offline.' }
            else {
                [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                Invoke-WebRequest -Uri $pin.url -OutFile $downloadFile -UseBasicParsing -TimeoutSec 180
            }
            if ((Get-CodeSpyglassSha256 $downloadFile) -ne $pin.sha256) { throw 'Runtime checksum verification failed; nothing was installed.' }
            $unpackDirectory = Join-Path $stageDirectory 'unpacked'
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($downloadFile, $unpackDirectory)
            $binary = @(Get-ChildItem -LiteralPath $unpackDirectory -Recurse -Filter 'uv.exe' -File)
            if ($binary.Count -ne 1) { throw 'The verified archive has no unique runtime executable.' }
            Move-Item -LiteralPath $binary[0].FullName -Destination $uvExecutable -Force
            Get-CodeSpyglassSha256 $uvExecutable | Set-Content -LiteralPath $executableHashFile -Encoding Ascii
            Move-Item -LiteralPath $downloadFile -Destination $archiveFile -Force
        }
        finally { if (Test-Path -LiteralPath $stageDirectory) { Remove-Item -LiteralPath $stageDirectory -Force -Recurse } }
    }
    $runtimeVersion = (& $uvExecutable --version | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $runtimeVersion.StartsWith("uv $uvVersion ")) { throw 'The runtime version is incorrect.' }
    $hasher = [Security.Cryptography.SHA256]::Create()
    try { $projectKey = ([BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($projectDirectory)))).Replace('-', '').Substring(0, 16).ToLowerInvariant() }
    finally { $hasher.Dispose() }
    $env:CODESPYGLASS_UV_EXECUTABLE = $uvExecutable
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $cacheRoot "environments\$projectKey"
    $env:UV_CACHE_DIR = Join-Path $cacheRoot 'packages'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $cacheRoot 'python'
    $env:UV_NO_CONFIG = '1'; $env:UV_NO_ENV_FILE = '1'; $env:UV_SYSTEM_CERTS = 'true'; $env:UV_NO_PROGRESS = '1'
    $env:PYTHONSAFEPATH = '1'; $env:PYTHONNOUSERSITE = '1'; $env:PYTHONUTF8 = '1'
    foreach ($variable in @('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'UV_PROJECT', 'UV_WORKING_DIR', 'UV_ENV_FILE', 'UV_PYTHON', 'UV_PYTHON_PREFERENCE')) { Remove-Item -LiteralPath "Env:$variable" -ErrorAction SilentlyContinue }
    if ($env:CODESPYGLASS_OFFLINE -eq '1') { $env:UV_OFFLINE = '1' }
    Write-Host 'Starting CodeSpyglass. First use also installs its managed Python and locked dependencies.'
    if ($LaunchArguments.Count -eq 1 -and (Test-Path -LiteralPath $LaunchArguments[0] -PathType Container)) { $LaunchArguments = @('start', $LaunchArguments[0]) }
    & $uvExecutable sync --quiet --locked --no-config --no-dev --no-install-project --no-build --project $projectDirectory --python $pythonVersion --managed-python
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $uvExecutable run --quiet --locked --no-config --no-env-file --no-dev --project $projectDirectory --python $pythonVersion --managed-python codespyglass @LaunchArguments
    exit $LASTEXITCODE
}
catch { Write-Error "CodeSpyglass setup: $($_.Exception.Message)"; exit 1 }
