"""Generate version-pinned standalone prototype scripts from validated manifests.

These scripts do not create a publisher signature or a Windows self-extracting EXE.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import re
import shlex
from pathlib import Path
from typing import Any

from codespyglass import release_loader
from codespyglass.release import ReleaseError, load_release_manifest

UV_VERSION = "0.13.10"
PYTHON_VERSION = "3.12.12"
_PLATFORMS = ("macos-aarch64", "macos-x86_64", "linux-x86_64", "windows-x86_64")

_POSIX = r"""#!/usr/bin/env bash
# CodeSpyglass version-pinned standalone prototype. No source checkout is required.
# A development payload is not a signed/accepted production distribution.
set -euo pipefail
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
umask 077
@PINS@
fail() {
  local code="$1" action
  case "$code" in
    unsupported_platform) action='Use a CodeSpyglass launcher listed for this operating system and processor.';;
    component_not_cached) action='Reconnect to the internet and retry, or use a component that is already cached.';;
    unsafe_storage) action='Choose a private writable cache folder outside the project and retry.';;
    *integrity*|manifest_integrity|artifact_integrity) action='Download a fresh launcher from the official CodeSpyglass release page; do not bypass verification.';;
    *download*|approved_downloader_unavailable) action='Check the network or proxy, then retry the official launcher.';;
    *) action='Retry once. If the problem repeats, share the support code with the CodeSpyglass developers.';;
  esac
  printf '\nCodeSpyglass setup could not continue.\nSupport code: %s\nNext step: %s\nNo project source files were modified by setup.\n' "$code" "$action" >&2
  exit 1
}
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}';
  else fail sha256_unavailable; fi
}
download() {
  [ "${CODESPYGLASS_OFFLINE:-0}" != 1 ] || fail component_not_cached
  command -v curl >/dev/null 2>&1 || fail approved_downloader_unavailable
  curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 2 --connect-timeout 15 --max-time 180 --max-filesize "$3" --output "$2" "$1" || fail download_unavailable
  [ "$(wc -c < "$2" | tr -d ' ')" -le "$3" ] || fail download_size_limit
}
legacy_notice() {
  # Former CODESCAN_* variables are not read; name their replacements once.
  [ -z "${CODESPYGLASS_LEGACY_ENV_NOTICE:-}" ] || return 0
  local name replacement stale=''
  for name in $(compgen -e); do
    case "$name" in
      CODESCAN_*) replacement="CODESPYGLASS_${name#CODESCAN_}"; [ -n "${!replacement+x}" ] || stale="$stale${stale:+, }$replacement";;
    esac
  done
  [ -z "$stale" ] || printf 'CodeSpyglass: CODESCAN_* settings are no longer read after the rename; set %s instead.\n' "$stale" >&2
  export CODESPYGLASS_LEGACY_ENV_NOTICE=1
}
adopt_legacy_cache() {
  # Reuse the cache saved under the former name once; every entry is still verified before use.
  [ -z "${CODESPYGLASS_LAUNCHER_CACHE_DIR:-}" ] || return 0
  [ ! -e "$2" ] && [ ! -L "$2" ] && [ -d "$1" ] && [ ! -L "$1" ] || return 0
  if mv "$1" "$2" 2>/dev/null; then
    # Another launcher created the new folder first and ours landed inside it: put it back.
    if [ -d "$2/$(basename -- "$1")" ] && [ ! -e "$1" ]; then mv "$2/$(basename -- "$1")" "$1" 2>/dev/null || true; return 0; fi
    printf 'CodeSpyglass: reusing the former CodeScan tool cache (%s -> %s).\n' "$1" "$2" >&2
  else
    printf 'CodeSpyglass: the former tool cache %s could not be moved and was left unchanged; tools will be prepared again.\n' "$1" >&2
  fi
}
legacy_notice
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64|Darwin-aarch64) runtime_platform=macos-aarch64; default_cache="$HOME/Library/Caches/CodeSpyglass"; legacy_cache="$HOME/Library/Caches/CodeScan";;
  Darwin-x86_64) runtime_platform=macos-x86_64; default_cache="$HOME/Library/Caches/CodeSpyglass"; legacy_cache="$HOME/Library/Caches/CodeScan";;
  Linux-x86_64|Linux-amd64)
    runtime_platform=linux-x86_64; default_cache="${XDG_CACHE_HOME:-$HOME/.cache}/codespyglass"; legacy_cache="${XDG_CACHE_HOME:-$HOME/.cache}/codescan"
    if (ldd --version 2>&1 || true) | grep -qi musl; then fail unsupported_platform; fi;;
  *) fail unsupported_platform;;
esac
adopt_legacy_cache "$legacy_cache" "$default_cache"
cache_root="${CODESPYGLASS_LAUNCHER_CACHE_DIR:-$default_cache}"
case "$cache_root" in /*) ;; *) fail unsafe_storage;; esac
case "$cache_root" in *$'\n'*|*$'\r'*) fail unsafe_storage;; esac
cursor="$cache_root"
while [ "$cursor" != / ]; do [ ! -L "$cursor" ] || fail unsafe_storage; cursor="$(dirname -- "$cursor")"; done
mkdir -p "$cache_root"
work="$(mktemp -d "$cache_root/.bootstrap.XXXXXXXX")"
trap 'rm -rf -- "$work"' EXIT
case "$runtime_platform" in
@UV_CASES@
  *) fail unsupported_platform;;
esac
runtime_dir="$cache_root/runtime/uv-@UV_VERSION@-$runtime_platform"
[ ! -L "$cache_root/runtime" ] && [ ! -L "$runtime_dir" ] || fail unsafe_storage
mkdir -p "$runtime_dir"
uv="$runtime_dir/uv"
[ ! -L "$uv" ] && [ ! -L "$runtime_dir/executable.sha256" ] && [ ! -L "$runtime_dir/runtime.tar.gz" ] || fail unsafe_storage
if [ ! -x "$uv" ] || [ ! -f "$runtime_dir/executable.sha256" ] || [ "$(hash_file "$uv")" != "$(cat "$runtime_dir/executable.sha256")" ]; then
  printf 'CodeSpyglass: preparing its verified managed runtime.\n'
  if [ -f "$runtime_dir/runtime.tar.gz" ] && [ "$(hash_file "$runtime_dir/runtime.tar.gz")" = "$uv_sha256" ]; then
    cp "$runtime_dir/runtime.tar.gz" "$work/uv.tar.gz"
  else download "$uv_url" "$work/uv.tar.gz" 268435456; fi
  [ "$(hash_file "$work/uv.tar.gz")" = "$uv_sha256" ] || fail runtime_integrity
  mkdir "$work/uv-unpacked"
  tar -xzf "$work/uv.tar.gz" -C "$work/uv-unpacked" --strip-components=1
  [ -f "$work/uv-unpacked/uv" ] && [ ! -L "$work/uv-unpacked/uv" ] || fail runtime_integrity
  chmod 700 "$work/uv-unpacked/uv"
  mv -f "$work/uv-unpacked/uv" "$uv"
  hash_file "$uv" > "$work/executable.sha256"
  mv -f "$work/executable.sha256" "$runtime_dir/executable.sha256"
  mv -f "$work/uv.tar.gz" "$runtime_dir/runtime.tar.gz"
fi
"$uv" --version | grep -q '^uv @UV_VERSION@ ' || fail runtime_version
export CODESPYGLASS_UV_EXECUTABLE="$uv" CODESPYGLASS_LAUNCHER_CACHE_DIR="$cache_root"
export UV_CACHE_DIR="$cache_root/packages" UV_PYTHON_INSTALL_DIR="$cache_root/python"
export UV_NO_CONFIG=1 UV_NO_ENV_FILE=1 UV_SYSTEM_CERTS=true UV_NO_PROGRESS=1
export PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1 PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV UV_PROJECT UV_WORKING_DIR UV_ENV_FILE UV_PYTHON UV_PYTHON_PREFERENCE UV_PROJECT_ENVIRONMENT UV_OFFLINE
if [ "${CODESPYGLASS_OFFLINE:-0}" = 1 ]; then export UV_OFFLINE=1; fi
cat > "$work/release_loader.py" <<'CODESPYGLASS_INITIAL_HELPER'
@HELPER@
CODESPYGLASS_INITIAL_HELPER
applications="${CODESPYGLASS_APPLICATION_DIR:-$cache_root/applications}"
helper_args=(--root "$applications" --release-id "$release_id" --manifest-sha256 "$manifest_sha256")
@DEVELOPMENT@
printf 'CodeSpyglass: checking its pinned application and managed Python.\n'
if application="$("$uv" run --quiet --no-project --no-config --no-env-file --python @PYTHON_VERSION@ --managed-python python -I "$work/release_loader.py" "${helper_args[@]}" --status)"; then
  :
else
  download "$manifest_url" "$work/manifest.json" 2097152
  [ "$(hash_file "$work/manifest.json")" = "$manifest_sha256" ] || fail manifest_integrity
  download "$archive_url" "$work/application.zip" "$archive_bytes"
  [ "$(hash_file "$work/application.zip")" = "$archive_sha256" ] || fail artifact_integrity
  application="$("$uv" run --quiet --no-project --no-config --no-env-file --python @PYTHON_VERSION@ --managed-python python -I "$work/release_loader.py" "${helper_args[@]}" --manifest "$work/manifest.json" --archive "$work/application.zip")" || fail payload_installation
fi
rm -rf -- "$work"
trap - EXIT
printf 'CodeSpyglass: starting the verified application payload.\n'
exec bash "$application/install/bootstrap.sh" "$@"
"""

_WINDOWS = r"""# CodeSpyglass version-pinned standalone PowerShell prototype.
# Publisher signing/self-extracting EXE acceptance is a separate production gate.
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$LaunchArguments)
$ErrorActionPreference = 'Stop'
@PINS@
function Hash([string]$path) {
  $stream=[IO.File]::OpenRead($path); $hasher=[Security.Cryptography.SHA256]::Create()
  try { return ([BitConverter]::ToString($hasher.ComputeHash($stream))).Replace('-','').ToLowerInvariant() }
  finally { $stream.Dispose(); $hasher.Dispose() }
}
function Download([string]$url,[string]$path,[long]$limit) {
  if ($env:CODESPYGLASS_OFFLINE -eq '1') { throw 'component_not_cached' }
  $request=[Net.WebRequest]::Create($url); $request.Timeout=180000; $request.ReadWriteTimeout=15000; $request.AllowAutoRedirect=$false
  $response=$null; $input=$null; $output=$null
  try {
    $started=[Diagnostics.Stopwatch]::StartNew()
    for ($redirect=0; $redirect -le 5; $redirect++) {
      $response=$request.GetResponse()
      if ([int]$response.StatusCode -notin @(301,302,303,307,308)) {break}
      if ($redirect -eq 5) {throw 'download_redirect_limit'}
      $next=[Uri]::new($response.ResponseUri,$response.Headers['Location'])
      if ($next.Scheme -ne 'https' -or $next.UserInfo) {throw 'download_source_rejected'}
      $response.Dispose(); $response=$null
      $request=[Net.WebRequest]::Create($next); $request.Timeout=180000; $request.ReadWriteTimeout=15000; $request.AllowAutoRedirect=$false
    }
    if ($response.ResponseUri.Scheme -ne 'https' -or $response.ContentLength -gt $limit) { throw 'download_size_limit' }
    $input=$response.GetResponseStream(); $output=[IO.File]::Create($path)
    $buffer=New-Object byte[] 65536; $total=0L
    while (($count=$input.Read($buffer,0,$buffer.Length)) -gt 0) { if ($started.ElapsedMilliseconds -gt 180000) {throw 'download_timeout'}; $total+=$count; if ($total -gt $limit) { throw 'download_size_limit' }; $output.Write($buffer,0,$count) }
  } finally { if ($output) {$output.Dispose()}; if ($input) {$input.Dispose()}; if ($response) {$response.Dispose()} }
}
function SafeFailureCode([string]$message) {
  $known=@('unsupported_platform','component_not_cached','unsafe_storage','runtime_integrity','runtime_version','manifest_integrity','artifact_integrity','payload_installation','download_timeout','download_size_limit','download_redirect_limit','download_source_rejected')
  if ($known -contains $message) { return $message }
  return 'bootstrap_unavailable'
}
$work=$null
try {
  $architecture=[Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
  if ($architecture -ne 'X64') { throw 'unsupported_platform' }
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
  $cache=$env:CODESPYGLASS_LAUNCHER_CACHE_DIR
  if (-not $cache) {$cache=Join-Path $env:LOCALAPPDATA 'CodeSpyglass\Cache'}
  if (-not [IO.Path]::IsPathRooted($cache)) {throw 'unsafe_storage'}
  $cursor=$cache
  while ($cursor) { if ([IO.Directory]::Exists($cursor) -and (([IO.File]::GetAttributes($cursor) -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {throw 'unsafe_storage'}; $parent=[IO.Directory]::GetParent($cursor); if ($parent) {$cursor=$parent.FullName} else {$cursor=$null} }
  [IO.Directory]::CreateDirectory($cache) | Out-Null
  $work=Join-Path $cache ('.bootstrap-'+[Guid]::NewGuid().ToString('N')); [IO.Directory]::CreateDirectory($work) | Out-Null
  $runtime=Join-Path $cache 'runtime\uv-@UV_VERSION@-windows-x86_64'; [IO.Directory]::CreateDirectory($runtime) | Out-Null
  $uv=Join-Path $runtime 'uv.exe'; $hashFile=Join-Path $runtime 'executable.sha256'
  $valid=[IO.File]::Exists($uv) -and [IO.File]::Exists($hashFile)
  if ($valid) {$valid=(Hash $uv) -eq ([IO.File]::ReadAllText($hashFile)).Trim()}
  if (-not $valid) {
    $archive=Join-Path $work 'uv.zip'; $cached=Join-Path $runtime 'runtime.zip'
    if ([IO.File]::Exists($cached) -and (Hash $cached) -eq $uvSha256) {[IO.File]::Copy($cached,$archive)} else {Download $uvUrl $archive 268435456}
    if ((Hash $archive) -ne $uvSha256) {throw 'runtime_integrity'}
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $unpack=Join-Path $work 'uv'; [IO.Compression.ZipFile]::ExtractToDirectory($archive,$unpack)
    $binaries=@(Get-ChildItem -LiteralPath $unpack -Recurse -File -Filter uv.exe)
    if ($binaries.Count -ne 1) {throw 'runtime_integrity'}
    Move-Item -LiteralPath $binaries[0].FullName -Destination $uv -Force
    [IO.File]::WriteAllText($hashFile,(Hash $uv)); Copy-Item -LiteralPath $archive -Destination $cached -Force
  }
  if ((& $uv --version | Out-String).Trim() -notlike 'uv @UV_VERSION@ *') {throw 'runtime_version'}
  $env:CODESPYGLASS_UV_EXECUTABLE=$uv; $env:CODESPYGLASS_LAUNCHER_CACHE_DIR=$cache
  $env:UV_CACHE_DIR=Join-Path $cache 'packages'; $env:UV_PYTHON_INSTALL_DIR=Join-Path $cache 'python'
  $env:UV_NO_CONFIG='1'; $env:UV_NO_ENV_FILE='1'; $env:UV_SYSTEM_CERTS='true'; $env:UV_NO_PROGRESS='1'
  $env:PYTHONSAFEPATH='1'; $env:PYTHONNOUSERSITE='1'; $env:PYTHONUTF8='1'; $env:PYTHONDONTWRITEBYTECODE='1'
  foreach ($name in @('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','UV_PROJECT','UV_WORKING_DIR','UV_ENV_FILE','UV_PYTHON','UV_PYTHON_PREFERENCE','UV_PROJECT_ENVIRONMENT')) {[Environment]::SetEnvironmentVariable($name,$null,'Process')}
  if ($env:CODESPYGLASS_OFFLINE -eq '1') {$env:UV_OFFLINE='1'}
  $helper=Join-Path $work 'release_loader.py'; [IO.File]::WriteAllBytes($helper,[Convert]::FromBase64String('@HELPER@'))
  $applications=$env:CODESPYGLASS_APPLICATION_DIR; if (-not $applications) {$applications=Join-Path $cache 'applications'}
  $helperArgs=@('--root',$applications,'--release-id',$releaseId,'--manifest-sha256',$manifestSha256)
  @DEVELOPMENT@
  $runArgs=@('run','--quiet','--no-project','--no-config','--no-env-file','--python','@PYTHON_VERSION@','--managed-python','python','-I',$helper)
  $application=(& $uv @runArgs @helperArgs --status | Out-String).Trim()
  if ($LASTEXITCODE -ne 0) {
    $manifest=Join-Path $work 'manifest.json'; Download $manifestUrl $manifest 2097152
    if ((Hash $manifest) -ne $manifestSha256) {throw 'manifest_integrity'}
    $archive=Join-Path $work 'application.zip'; Download $archiveUrl $archive $archiveBytes
    if ((Hash $archive) -ne $archiveSha256) {throw 'artifact_integrity'}
    $application=(& $uv @runArgs @helperArgs --manifest $manifest --archive $archive | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) {throw 'payload_installation'}
  }
  # Honor the existing execution policy; no Bypass, elevation or policy mutation.
  & (Join-Path $application 'install\bootstrap.ps1') @LaunchArguments
  exit $LASTEXITCODE
} catch {
  $code=SafeFailureCode $_.Exception.Message
  [Console]::Error.WriteLine('CodeSpyglass setup could not continue.')
  [Console]::Error.WriteLine("Support code: $code")
  [Console]::Error.WriteLine('Next step: Retry once. If the problem repeats, share the support code with the CodeSpyglass developers.')
  [Console]::Error.WriteLine('No project source files were modified by setup.')
  exit 1
}
finally {if ($work -and [IO.Directory]::Exists($work)) {Remove-Item -LiteralPath $work -Force -Recurse}}
"""


def _pins(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    result = {}
    for row in rows:
        if row.get("platform") not in _PLATFORMS:
            continue
        if (
            row.get("version") != UV_VERSION
            or not row.get("url", "").startswith(
                f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/"
            )
            or not re.fullmatch(r"[a-f0-9]{64}", row.get("sha256", ""))
            or row["platform"] in result
        ):
            raise ReleaseError("Standalone launcher runtime pins are invalid.")
        result[row["platform"]] = row
    if set(result) != set(_PLATFORMS):
        raise ReleaseError("Standalone launcher runtime pins are incomplete.")
    return result


def write_development_launchers(
    manifest_path: Path, uv_pins: Path, destination: Path
) -> dict[str, Any]:
    """Generate explicit unpublished development scripts without signing or uploading."""
    raw = manifest_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    manifest = load_release_manifest(raw, digest, allow_development=True)
    if manifest.channel != "development":
        raise ReleaseError("The development launcher builder accepts development manifests only.")
    component = manifest.component("core", "linux-x86_64")
    pins = _pins(uv_pins)
    helper = Path(release_loader.__file__).read_text(encoding="utf-8")
    manifest_url = f"https://github.com/keithmackay/codespyglass/releases/download/{manifest.release_id}/release-manifest.json"
    replacements = {"@UV_VERSION@": UV_VERSION, "@PYTHON_VERSION@": PYTHON_VERSION}
    shell_pins = {
        "release_id": manifest.release_id,
        "manifest_url": manifest_url,
        "manifest_sha256": digest,
        "archive_url": component.download_url,
        "archive_sha256": component.sha256,
        "archive_bytes": str(component.size_bytes),
    }
    shell = _POSIX.replace(
        "@PINS@", "\n".join(f"{key}={shlex.quote(value)}" for key, value in shell_pins.items())
    )
    shell = shell.replace(
        "@UV_CASES@",
        "\n".join(
            f"  {platform}) uv_url={shlex.quote(pins[platform]['url'])}; uv_sha256={pins[platform]['sha256']};;"
            for platform in _PLATFORMS
            if not platform.startswith("windows")
        ),
    )
    shell = shell.replace("@HELPER@", helper).replace(
        "@DEVELOPMENT@",
        "helper_args+=(--allow-development)\nprintf 'CodeSpyglass development preview: not a signed production release.\\n'\n",
    )
    windows_values = {
        "releaseId": manifest.release_id,
        "manifestUrl": manifest_url,
        "manifestSha256": digest,
        "archiveUrl": component.download_url,
        "archiveSha256": component.sha256,
        "uvUrl": pins["windows-x86_64"]["url"],
        "uvSha256": pins["windows-x86_64"]["sha256"],
    }
    windows_pins = (
        "\n".join(
            f"${key}='{value.replace(chr(39), chr(39) * 2)}'"
            for key, value in windows_values.items()
        )
        + f"\n$archiveBytes={component.size_bytes}L"
    )
    windows = (
        _WINDOWS.replace("@PINS@", windows_pins)
        .replace("@HELPER@", base64.b64encode(helper.encode("utf-8")).decode("ascii"))
        .replace(
            "@DEVELOPMENT@",
            "$helperArgs+=@('--allow-development'); Write-Host 'CodeSpyglass development preview: not a signed production release.'",
        )
    )
    for token, value in replacements.items():
        shell, windows = shell.replace(token, value), windows.replace(token, value)
    destination = destination.resolve(strict=True)
    outputs = {}
    for filename, data in (
        (f"CodeSpyglass-{manifest.release_id}.sh", shell),
        (f"CodeSpyglass-{manifest.release_id}.ps1", windows),
    ):
        path = destination / filename
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(data)
        path.chmod(0o700 if filename.endswith(".sh") else 0o600)
        outputs[filename] = {
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    return {"development_only": True, "publisher_signed": False, "outputs": outputs}
