#!/usr/bin/env bash
# Install a verified, user-scoped runtime and always run this CodeScan project.
set -euo pipefail
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
umask 077
UV_VERSION=0.13.10
PYTHON_VERSION=3.12.12
bootstrap_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_dir="$(cd -- "$bootstrap_dir/.." && pwd)"

fail() { printf '\nCodeScan: %s\n' "$*" >&2; exit 1; }
hash_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}';
  else fail 'SHA-256 verification needs sha256sum or shasum.'; fi
}

machine="$(uname -m)"
case "$machine" in x86_64|amd64) architecture=x86_64;; arm64|aarch64) architecture=aarch64;; *) fail "Unsupported processor: $machine";; esac
case "$(uname -s)" in
  Darwin) runtime_platform="macos-$architecture"; default_cache="$HOME/Library/Caches/CodeScan";;
  Linux)
    runtime_platform="linux-$architecture"; default_cache="${XDG_CACHE_HOME:-$HOME/.cache}/codescan"
    libc_description="$(ldd --version 2>&1 || true)"
    if printf '%s' "$libc_description" | grep -qi musl; then runtime_platform="linux-musl-$architecture"; fi
    ;;
  *) fail 'Use CodeScan.cmd on Windows, or the macOS/Linux launcher.';;
esac
cache_root="${CODESCAN_LAUNCHER_CACHE_DIR:-$default_cache}"
case "$cache_root" in /*) ;; *) fail 'The runtime cache must be an absolute folder path.';; esac
pin="$(awk -F '\t' -v platform="$runtime_platform" '$1 == platform {print $0}' "$bootstrap_dir/uv-pins.tsv")"
[ -n "$pin" ] || fail "No verified runtime is available for $runtime_platform."
IFS=$'\t' read -r pin_platform pin_version download_url archive_hash <<< "$pin"
[ "$pin_version" = "$UV_VERSION" ] || fail 'Runtime pin version does not match this launcher.'
case "$download_url" in "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/"*) ;; *) fail 'Invalid runtime download source.';; esac
[ "${#archive_hash}" -eq 64 ] || fail 'Invalid runtime checksum.'

runtime_dir="$cache_root/runtime/uv-$UV_VERSION-$runtime_platform"
mkdir -p "$runtime_dir"
archive="$runtime_dir/runtime.tar.gz"
uv_executable="$runtime_dir/uv"
installed_hash="$runtime_dir/executable.sha256"
if [ ! -x "$uv_executable" ] || [ ! -f "$installed_hash" ] || [ "$(hash_file "$uv_executable")" != "$(cat "$installed_hash")" ]; then
  printf 'CodeScan first-time setup: downloading the verified runtime.\n'
  stage="$(mktemp -d "$runtime_dir/setup.XXXXXXXX")"
  trap 'rm -rf -- "$stage"' EXIT
  if [ -f "$archive" ] && [ "$(hash_file "$archive")" = "$archive_hash" ]; then
    cp "$archive" "$stage/runtime.tar.gz"
  elif [ "${CODESCAN_OFFLINE:-0}" = 1 ]; then
    fail 'The verified runtime is not cached. Connect once for installation, then retry offline.'
  elif command -v curl >/dev/null 2>&1; then
    curl --disable --fail --location --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 2 --connect-timeout 15 --max-time 180 --output "$stage/runtime.tar.gz" "$download_url"
  elif command -v wget >/dev/null 2>&1; then
    wget --no-config --https-only --timeout=180 --output-document="$stage/runtime.tar.gz" "$download_url"
  else
    fail 'Installation needs curl or wget. Install one, then open CodeScan again.'
  fi
  [ "$(hash_file "$stage/runtime.tar.gz")" = "$archive_hash" ] || fail 'Runtime checksum verification failed; nothing was installed.'
  mkdir "$stage/unpacked"
  tar -xzf "$stage/runtime.tar.gz" -C "$stage/unpacked" --strip-components=1
  [ -f "$stage/unpacked/uv" ] && [ ! -L "$stage/unpacked/uv" ] || fail 'The verified archive has no runtime executable.'
  chmod 700 "$stage/unpacked/uv"
  mv -f "$stage/unpacked/uv" "$uv_executable"
  hash_file "$uv_executable" > "$installed_hash"
  mv -f "$stage/runtime.tar.gz" "$archive"
  rm -rf -- "$stage"
  trap - EXIT
fi
"$uv_executable" --version | grep -q "^uv $UV_VERSION " || fail 'The runtime version is incorrect.'
project_key="$(printf '%s' "$project_dir" | (if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi) | cut -c1-16)"
export CODESCAN_UV_EXECUTABLE="$uv_executable"
export UV_PROJECT_ENVIRONMENT="$cache_root/environments/$project_key"
export UV_CACHE_DIR="$cache_root/packages"
export UV_PYTHON_INSTALL_DIR="$cache_root/python"
export UV_NO_CONFIG=1 UV_NO_ENV_FILE=1 UV_SYSTEM_CERTS=true UV_NO_PROGRESS=1
export PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1 PYTHONUTF8=1
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV UV_PROJECT UV_WORKING_DIR UV_ENV_FILE UV_PYTHON UV_PYTHON_PREFERENCE
if [ "${CODESCAN_OFFLINE:-0}" = 1 ]; then export UV_OFFLINE=1; fi
printf 'Starting CodeScan. First use also installs its managed Python and locked dependencies.\n'
if [ "$#" -eq 1 ] && [ -d "$1" ]; then set -- start "$1"; fi
"$uv_executable" sync --quiet --locked --no-config --no-dev --no-install-project --no-build --project "$project_dir" --python "$PYTHON_VERSION" --managed-python
exec "$uv_executable" run --quiet --locked --no-config --no-env-file --no-dev --project "$project_dir" --python "$PYTHON_VERSION" --managed-python codescan "$@"
