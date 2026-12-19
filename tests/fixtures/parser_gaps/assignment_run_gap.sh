#!/usr/bin/env bash
# Synthetic fixture: a supervisor script that is valid bash. tree-sitter-bash
# 0.25.1 cannot parse a `|` inside a quoted parameter-expansion default (the
# MODULE_ERRORS line, in the middle of a run of 18 assignments with no blank
# line between them), and its error recovery loses the rest of the file.
set -euo pipefail

log() {
  local level="$1"
  shift
  printf '%s [%s] %s\n' "$(date -u +%H:%M:%S)" "$level" "$*" >&2
}

die() {
  log error "$*"
  exit 1
}

require() {
  local tool
  for tool in "$@"; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      die "missing tool: $tool"
    fi
  done
}

parse_flags() {
  while (($# > 0)); do
    case "$1" in
      -v | --verbose) VERBOSE=1 ;;
      -n | --dry-run) DRY_RUN=1 ;;
      --max-restarts)
        MAX_RESTARTS="$2"
        shift
        ;;
      --) shift; break ;;
      *) log warn "unknown flag: $1" ;;
    esac
    shift
  done
}

pick_color() {
  case "${1:-}" in
    error) echo red ;;
    warn) echo yellow ;;
    info | debug) echo blue ;;
    *) echo default ;;
  esac
}

ensure_dir() {
  local dir="$1"
  if [[ -d "$dir" ]]; then
    return 0
  fi
  if [[ -e "$dir" ]]; then
    die "not a directory: $dir"
  fi
  mkdir -p "$dir"
}

rotate_log() {
  local file="$1" keep="${2:-5}" index
  for ((index = keep - 1; index > 0; index--)); do
    if [[ -f "$file.$index" ]]; then
      mv "$file.$index" "$file.$((index + 1))"
    fi
  done
  if [[ -f "$file" ]]; then
    mv "$file" "$file.1"
  fi
}

wait_for_exit() {
  local pid="$1" timeout="${2:-30}" waited=0
  while kill -0 "$pid" 2>/dev/null; do
    if ((waited >= timeout)); then
      log warn "process $pid still running after $timeout s"
      return 1
    fi
    sleep 1
    waited=$((waited + 1))
  done
}

crashed() {
  local file="$1"
  grep -Eq "$CRASH_PATTERN" "$file"
}

VERBOSE=0
DRY_RUN=0
MAX_RESTARTS="${MAX_RESTARTS:-5}"
LOG_DIR="${LOG_DIR:-/var/log/worker}"
LOG_FILE="$LOG_DIR/worker.log"
RESTARTS=0

run_once() {
  local status=0
  if ((DRY_RUN)); then
    log info "dry run: would start the worker"
    return 0
  fi
  "$@" >>"$LOG_FILE" 2>&1 || status=$?
  return "$status"
}

WORKER_NAME="${WORKER_NAME:-worker}"
WORKER_HOME="${WORKER_HOME:-/srv/worker}"
WORKER_USER="${WORKER_USER:-nobody}"
WORKER_PORT="${WORKER_PORT:-8080}"
WORKER_HOST="${WORKER_HOST:-127.0.0.1}"
WORKER_ARGS="${WORKER_ARGS:---serve}"
PID_FILE="${PID_FILE:-/run/worker.pid}"
DEFAULT_MODE="fast"
MODE="${MODE:-$DEFAULT_MODE}"
MODULE_ERRORS="${MODULE_ERROR_PATTERN:-ENOENT|MODULE_NOT_FOUND|ModuleNotFoundError|ImportError|SyntaxError}"
CRASH_PATTERN="${SUPERVISOR_CRASH_PATTERN:-$MODULE_ERRORS}"
STATE_DIR="${STATE_DIR:-/var/lib/worker}"
LOCK_FILE="${LOCK_FILE:-$STATE_DIR/worker.lock}"
HEALTH_URL="${HEALTH_URL:-http://localhost:8080/health}"
CHECK_INTERVAL="${CHECK_INTERVAL:-15}"
GRACE_SECONDS=10
STOP_SIGNAL=TERM
KEEP_LOGS=7

supervise() {
  while ((RESTARTS < MAX_RESTARTS)); do
    rotate_log "$LOG_FILE"
    if run_once "$@"; then
      log info "worker exited cleanly"
      return 0
    fi
    if crashed "$LOG_FILE"; then
      log error "worker crashed with a fatal error; not restarting"
      return 1
    fi
    RESTARTS=$((RESTARTS + 1))
    log warn "restarting worker ($RESTARTS/$MAX_RESTARTS)"
    sleep "$RESTARTS"
  done
  die "worker restarted $MAX_RESTARTS times"
}

main() {
  require grep date
  parse_flags "$@"
  ensure_dir "$LOG_DIR"
  supervise sleep 1
}

main "$@"
