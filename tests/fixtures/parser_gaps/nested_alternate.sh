#!/usr/bin/env bash
# Synthetic fixture: valid parameter expansions tree-sitter-bash 0.25.1 cannot parse.
set -euo pipefail

log() {
  local level="$1"
  shift
  printf '%s [%s] %s\n' "$(date -u +%H:%M:%S)" "$level" "$*" >&2
}

require() {
  local tool
  for tool in "$@"; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      log error "missing tool: $tool"
      return 1
    fi
  done
}

describe() {
  local note="${1:-}"
  local -a tags=("${@:2}")
  echo "item${note:+ ($note${tags[*]:+; tags: $*})}"
}

query_length() {
  echo "$expression"
}

compare_states() {
  local states
  states="$(printf 'one\ntwo\n')"
  if [[ "$A" == "$B" ]]; then
    echo same
  else
    echo different
  fi
}

retry() {
  local attempts="$1"
  shift
  local count=0
  until "$@"; do
    count=$((count + 1))
    if ((count >= attempts)); then
      log error "giving up after $count attempts"
      return 1
    fi
    sleep "$count"
  done
}

parse_flags() {
  local verbose=0 dry_run=0
  while (($# > 0)); do
    case "$1" in
      -v | --verbose) verbose=1 ;;
      -n | --dry-run) dry_run=1 ;;
      --) shift; break ;;
      *) log warn "unknown flag: $1" ;;
    esac
    shift
  done
  echo "verbose=$verbose dry_run=$dry_run"
}

summarize_dir() {
  local dir="${1:-.}"
  local count=0 bytes=0 size
  while IFS= read -r -d '' file; do
    size=$(wc -c <"$file")
    count=$((count + 1))
    bytes=$((bytes + size))
  done < <(find "$dir" -type f -print0)
  echo "files=$count bytes=$bytes"
}

join_by() {
  local separator="$1"
  shift
  local first="${1:-}"
  shift || true
  printf '%s' "$first" "${@/#/$separator}"
}

trim() {
  local value="$*"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  printf '%s' "$value"
}

ensure_dir() {
  local dir="$1"
  if [[ -d "$dir" ]]; then
    return 0
  fi
  if [[ -e "$dir" ]]; then
    log error "not a directory: $dir"
    return 1
  fi
  mkdir -p "$dir"
}

backup_file() {
  local source="$1" target_dir="${2:-backups}"
  ensure_dir "$target_dir"
  if [[ ! -f "$source" ]]; then
    log warn "nothing to back up: $source"
    return 0
  fi
  cp -p "$source" "$target_dir/$(basename "$source").bak"
}

count_lines() {
  local total=0 file lines
  for file in "$@"; do
    if [[ -r "$file" ]]; then
      lines=$(wc -l <"$file")
      total=$((total + lines))
    fi
  done
  echo "$total"
}

pick_color() {
  case "${1:-}" in
    error) echo red ;;
    warn) echo yellow ;;
    info | debug) echo blue ;;
    *) echo default ;;
  esac
}

wait_for_file() {
  local path="$1" timeout="${2:-30}" waited=0
  while [[ ! -e "$path" ]]; do
    if ((waited >= timeout)); then
      log error "timed out waiting for $path"
      return 1
    fi
    sleep 1
    waited=$((waited + 1))
  done
}

version_at_least() {
  local have="$1" want="$2"
  [[ "$(printf '%s\n%s\n' "$want" "$have" | sort -V | head -n 1)" == "$want" ]]
}

main() {
  require printf find wc
  parse_flags "$@"
  describe "first" alpha beta
  query_length a b
  compare_states
  retry 3 true
  summarize_dir .
}

main "$@"
