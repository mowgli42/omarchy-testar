#!/usr/bin/env bash
# Nested Hyprland seat for safe GUI exploration.
# Usage:
#   ./scripts/nested-seat.sh smoke [--config-only]
#   ./scripts/nested-seat.sh start
#   ./scripts/nested-seat.sh status
#   ./scripts/nested-seat.sh run -- <command...>
#   ./scripts/nested-seat.sh stop
#   ./scripts/nested-seat.sh preflight
#
# Nested start keeps the host WAYLAND_DISPLAY so Aquamarine nests as a client,
# and clears HYPRLAND_INSTANCE_SIGNATURE so the child creates wayland-N + its
# own hyprctl instance. Nested WAYLAND_DISPLAY does not isolate ydotool/uinput.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONF="${ROOT}/seat/nested/hyprland.lua"
RUNTIME="${ROOT}/seat/nested/runtime"
PID_FILE="${RUNTIME}/hyprland.pid"
SHELL_PID_FILE="${RUNTIME}/shell.pid"
INHIBIT_PID_FILE="${RUNTIME}/idle-inhibit.pid"
ENV_FILE="${RUNTIME}/env"
LOG_FILE="${RUNTIME}/hyprland.log"
SHELL_LOG="${RUNTIME}/shell.log"
INHIBIT_LOG="${RUNTIME}/idle-inhibit.log"
INHIBIT_QML="${ROOT}/seat/nested/idle-inhibit.qml"

die() { echo "nested-seat: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing $1"; }

verify_config() {
  local config_only="${1:-0}"
  [[ -f "$CONF" ]] || die "missing config $CONF"
  if [[ "$config_only" == "1" ]]; then
    # CI / ubuntu-latest: no Hyprland package required for config-only smoke.
    grep -q 'hl.monitor' "$CONF" || die "config missing hl.monitor in $CONF"
    echo "nested-seat: config present ($CONF)"
    return 0
  fi
  need Hyprland
  if Hyprland -h 2>&1 | grep -q -- '--verify-config'; then
    local verify_out
    if ! verify_out="$(Hyprland --verify-config -c "$CONF" 2>&1)"; then
      printf '%s\n' "$verify_out" >&2
      die "config verification failed"
    fi
  fi
  echo "nested-seat: config ok ($CONF)"
}

check_cmd() {
  local bin="$1" hint="$2"
  if command -v "$bin" >/dev/null 2>&1; then
    echo "nested-seat preflight: ok $bin"
    return 0
  fi
  echo "nested-seat preflight: missing $bin — $hint" >&2
  return 1
}

preflight() {
  local failed=0
  check_cmd Hyprland "install: pacman -S hyprland" || failed=1
  check_cmd hyprctl "ships with hyprland" || failed=1
  check_cmd grim "install: pacman -S grim (live PNG capture)" || failed=1
  check_cmd ydotool "install: pacman -S ydotool; enable ydotoold" || failed=1
  if [[ -r /dev/uinput ]]; then
    echo "nested-seat preflight: ok /dev/uinput (readable)"
  else
    echo "nested-seat preflight: /dev/uinput not readable — grant uaccess on KERNEL==\"uinput\" only; do not add the user to the input group" >&2
    failed=1
  fi
  if /usr/bin/python3 -c 'import gi; gi.require_version("Atspi","2.0"); from gi.repository import Atspi; Atspi.init()' 2>/dev/null; then
    echo "nested-seat preflight: ok pyatspi (/usr/bin/python3)"
  else
    echo "nested-seat preflight: pyatspi unavailable — pacman -S at-spi2-core python-gobject; use /usr/bin/python3 for live AT-SPI" >&2
    failed=1
  fi
  verify_config 0 || failed=1
  if [[ -z "${WAYLAND_DISPLAY:-}" ]]; then
    echo "nested-seat preflight: no WAYLAND_DISPLAY (start from a graphical Hyprland session)" >&2
    failed=1
  else
    echo "nested-seat preflight: host WAYLAND_DISPLAY=${WAYLAND_DISPLAY}"
  fi
  if [[ -f "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    if [[ "${HYPRLAND_INSTANCE_SIGNATURE:-}" == "${OMARCHY_TESTAR_HOST_HYPR:-}" ]]; then
      echo "nested-seat preflight: nested signature equals host — restart nested seat" >&2
      failed=1
    else
      echo "nested-seat preflight: nested instance ${HYPRLAND_INSTANCE_SIGNATURE:-?} on ${WAYLAND_DISPLAY:-?}"
    fi
    if omarchy-shell shell ping >/dev/null 2>&1; then
      echo "nested-seat preflight: ok nested omarchy-shell ping"
    else
      echo "nested-seat preflight: nested omarchy-shell is not running — $0 start launches it" >&2
      failed=1
    fi
  else
    echo "nested-seat preflight: nested seat not started — run: $0 start" >&2
    failed=1
  fi
  if [[ "$failed" -ne 0 ]]; then
    die "preflight failed — fix the items above before live click-alls"
  fi
  echo "nested-seat: preflight ok"
}

is_running() {
  [[ -f "$PID_FILE" ]] || return 1
  kill -0 "$(cat "$PID_FILE")" 2>/dev/null
}

host_wayland() {
  echo "${OMARCHY_TESTAR_HOST_WAYLAND:-${WAYLAND_DISPLAY:-}}"
}

host_hypr() {
  echo "${OMARCHY_TESTAR_HOST_HYPR:-${HYPRLAND_INSTANCE_SIGNATURE:-}}"
}

instance_for_pid() {
  local pid="$1"
  hyprctl instances -j 2>/dev/null | NEST_PID="$pid" python3 -c '
import json, os, sys
pid = int(os.environ["NEST_PID"])
data = json.load(sys.stdin)
for row in data if isinstance(data, list) else []:
    if int(row.get("pid") or 0) == pid:
        print(row.get("instance", ""))
        print(row.get("wl_socket", ""), file=sys.stderr)
        break
' 2>"$RUNTIME/wl_socket.tmp" || true
}

write_env() {
  local pid="$1" sig="$2" nest_wl="$3" shell_pid="${4:-}"
  local host_wl host_sig
  host_wl="$(host_wayland)"
  host_sig="$(host_hypr)"
  {
    echo "export OMARCHY_TESTAR_NESTED=1"
    echo "export OMARCHY_TESTAR_NESTED_PID=$pid"
    echo "export HYPRLAND_INSTANCE_SIGNATURE=$sig"
    echo "export WAYLAND_DISPLAY=$nest_wl"
    echo "export OMARCHY_TESTAR_HOST_WAYLAND=$host_wl"
    echo "export OMARCHY_TESTAR_HOST_HYPR=$host_sig"
    echo "export GTK_A11Y=atk-bridge"
    echo "export NO_AT_BRIDGE=0"
    echo "export QT_ACCESSIBILITY=1"
    echo "export QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1"
    if [[ -n "$shell_pid" ]]; then
      echo "export OMARCHY_TESTAR_NESTED_SHELL_PID=$shell_pid"
    fi
  } >"$ENV_FILE"
}

find_nested_shell() {
  local nest_wl="$1"
  local pid cmd
  for pid in $(ps -C quickshell -o pid= 2>/dev/null); do
    pid="${pid// /}"
    [[ -r "/proc/$pid/environ" && -r "/proc/$pid/cmdline" ]] || continue
    cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline")"
    [[ "$cmd" == *"/omarchy/shell"* && "$cmd" != *"startup-cover"* ]] || continue
    if tr '\0' '\n' <"/proc/$pid/environ" | grep -qx "WAYLAND_DISPLAY=${nest_wl}"; then
      echo "$pid"
      return 0
    fi
  done
  return 1
}

nested_shell_ping() {
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  omarchy-shell shell ping >/dev/null 2>&1
}

ensure_nested_shell() {
  [[ -f "$ENV_FILE" ]] || die "nested env missing; start the seat first"
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  local nest_wl="${WAYLAND_DISPLAY}"
  local shell_pid=""
  shell_pid="$(find_nested_shell "$nest_wl" || true)"
  if [[ -z "$shell_pid" ]] || ! kill -0 "$shell_pid" 2>/dev/null; then
    command -v quickshell >/dev/null 2>&1 || die "missing quickshell"
    local omarchy_path="${OMARCHY_PATH:-/usr/share/omarchy}"
    : >"$SHELL_LOG"
    (
      export WAYLAND_DISPLAY="$nest_wl"
      export HYPRLAND_INSTANCE_SIGNATURE
      export OMARCHY_PATH="$omarchy_path"
      export GTK_A11Y=atk-bridge
      export NO_AT_BRIDGE=0
      export QT_ACCESSIBILITY=1
      export QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1
      export QS_DISABLE_FILE_WATCHER=1
      export QS_NO_RELOAD_POPUP=1
      export QS_DISABLE_CRASH_HANDLER=1
      exec quickshell -n -p "$omarchy_path/shell"
    ) >>"$SHELL_LOG" 2>&1 &
    shell_pid=$!
    echo "nested-seat: launched nested omarchy shell pid=$shell_pid"
  else
    echo "nested-seat: nested omarchy shell already running pid=$shell_pid"
  fi
  echo "$shell_pid" >"$SHELL_PID_FILE"
  write_env "${OMARCHY_TESTAR_NESTED_PID}" "${HYPRLAND_INSTANCE_SIGNATURE}" "$nest_wl" "$shell_pid"

  local i
  for i in $(seq 1 50); do
    if nested_shell_ping; then
      echo "nested-seat: nested omarchy-shell ping ok pid=$shell_pid"
      ensure_nested_idle_inhibit
      return 0
    fi
    if ! kill -0 "$shell_pid" 2>/dev/null; then
      die "nested omarchy shell exited early; see $SHELL_LOG"
    fi
    sleep 0.2
  done
  die "nested omarchy-shell did not answer ping; see $SHELL_LOG"
}

find_nested_idle_inhibit() {
  local nest_wl="$1"
  local pid cmd
  for pid in $(ps -C quickshell -o pid= 2>/dev/null); do
    pid="${pid// /}"
    [[ -r "/proc/$pid/environ" && -r "/proc/$pid/cmdline" ]] || continue
    cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline")"
    [[ "$cmd" == *"idle-inhibit.qml"* ]] || continue
    if tr '\0' '\n' <"/proc/$pid/environ" | grep -qx "WAYLAND_DISPLAY=${nest_wl}"; then
      echo "$pid"
      return 0
    fi
  done
  return 1
}

ensure_nested_idle_inhibit() {
  [[ -f "$ENV_FILE" ]] || die "nested env missing; start the seat first"
  [[ -f "$INHIBIT_QML" ]] || die "missing $INHIBIT_QML"
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  local nest_wl="${WAYLAND_DISPLAY}"
  local inhibit_pid=""
  inhibit_pid="$(find_nested_idle_inhibit "$nest_wl" || true)"
  if [[ -z "$inhibit_pid" ]] || ! kill -0 "$inhibit_pid" 2>/dev/null; then
    command -v quickshell >/dev/null 2>&1 || die "missing quickshell"
    : >"$INHIBIT_LOG"
    (
      export WAYLAND_DISPLAY="$nest_wl"
      export HYPRLAND_INSTANCE_SIGNATURE
      exec quickshell -n -p "$INHIBIT_QML"
    ) >>"$INHIBIT_LOG" 2>&1 &
    inhibit_pid=$!
    echo "nested-seat: launched nested idle inhibitor pid=$inhibit_pid"
  else
    echo "nested-seat: nested idle inhibitor already running pid=$inhibit_pid"
  fi
  echo "$inhibit_pid" >"$INHIBIT_PID_FILE"

  local i
  for i in $(seq 1 25); do
    if kill -0 "$inhibit_pid" 2>/dev/null; then
      if hyprctl -i "${HYPRLAND_INSTANCE_SIGNATURE}" clients -j 2>/dev/null | INHIBIT_PID="$inhibit_pid" python3 -c '
import json, os, sys
pid = int(os.environ["INHIBIT_PID"])
for row in json.load(sys.stdin):
    if int(row.get("pid") or 0) == pid and row.get("mapped"):
        raise SystemExit(0)
raise SystemExit(1)
'; then
        echo "nested-seat: nested idle inhibitor mapped pid=$inhibit_pid"
        return 0
      fi
    else
      die "nested idle inhibitor exited early; see $INHIBIT_LOG"
    fi
    sleep 0.2
  done
  die "nested idle inhibitor did not map a window; see $INHIBIT_LOG"
}

stop_nested_idle_inhibit() {
  local pid=""
  if [[ -f "$INHIBIT_PID_FILE" ]]; then
    pid="$(cat "$INHIBIT_PID_FILE")"
  fi
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$INHIBIT_PID_FILE"
}

stop_nested_shell() {
  local pid=""
  local host_wl="${OMARCHY_TESTAR_HOST_WAYLAND:-wayland-1}"
  if [[ -f "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
    host_wl="${OMARCHY_TESTAR_HOST_WAYLAND:-$host_wl}"
  fi
  if [[ -f "$SHELL_PID_FILE" ]]; then
    pid="$(cat "$SHELL_PID_FILE")"
  else
    pid="${OMARCHY_TESTAR_NESTED_SHELL_PID:-}"
  fi
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    # Refuse to kill the host shell if the recorded PID is on the host display.
    if [[ -r "/proc/$pid/environ" ]] && tr '\0' '\n' <"/proc/$pid/environ" | grep -qx "WAYLAND_DISPLAY=${host_wl}"; then
      echo "nested-seat: refusing to stop host shell pid=$pid" >&2
    else
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 1 30); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.1
      done
      kill -9 "$pid" 2>/dev/null || true
    fi
  fi
  rm -f "$SHELL_PID_FILE"
}

start_seat() {
  need Hyprland
  need hyprctl
  verify_config
  if is_running; then
    echo "nested-seat: already running pid=$(cat "$PID_FILE")"
    ensure_nested_shell
    [[ -f "$ENV_FILE" ]] && cat "$ENV_FILE"
    return 0
  fi

  local host_wl host_sig
  host_wl="$(host_wayland)"
  host_sig="$(host_hypr)"
  [[ -n "$host_wl" ]] || die "host WAYLAND_DISPLAY is empty; start from a Wayland session"

  mkdir -p "$RUNTIME"
  : >"$LOG_FILE"

  # Nest as a Wayland client of the host. Do not inherit the host instance sig.
  (
    unset HYPRLAND_INSTANCE_SIGNATURE
    export WAYLAND_DISPLAY="$host_wl"
    export OMARCHY_TESTAR_NESTED=1
    export OMARCHY_TESTAR_HOST_WAYLAND="$host_wl"
    export OMARCHY_TESTAR_HOST_HYPR="$host_sig"
    export AQ_NO_MODIFIERS="${AQ_NO_MODIFIERS:-1}"
    export GTK_A11Y=atk-bridge
    export NO_AT_BRIDGE=0
    export QT_ACCESSIBILITY=1
    export QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1
    exec Hyprland -c "$CONF"
  ) >>"$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid" >"$PID_FILE"

  local i sig="" nest_wl=""
  for i in $(seq 1 80); do
    if ! kill -0 "$pid" 2>/dev/null; then
      die "nested Hyprland exited early; see $LOG_FILE"
    fi
    sig="$(instance_for_pid "$pid" || true)"
    if [[ -n "$sig" ]]; then
      nest_wl="$(tr -d '\n' <"$RUNTIME/wl_socket.tmp" 2>/dev/null || true)"
      if [[ -z "$nest_wl" ]]; then
        nest_wl="wayland-2"
      fi
      if hyprctl -i "$sig" version >/dev/null 2>&1; then
        # Refuse to treat the host instance as nested.
        if [[ "$sig" == "$host_sig" ]]; then
          die "nested start matched the host instance ($sig); aborting"
        fi
        write_env "$pid" "$sig" "$nest_wl"
        echo "nested-seat: started pid=$pid instance=$sig wayland=$nest_wl"
        echo "nested-seat: host remains $host_wl / $host_sig — ydotool/uinput still reaches the host seat"
        ensure_nested_shell
        return 0
      fi
    fi
    sleep 0.1
  done
  die "nested compositor up (pid=$pid) but hyprctl instance not found; see $LOG_FILE"
}

stop_seat() {
  stop_nested_idle_inhibit
  stop_nested_shell
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 1 30); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.1
      done
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$PID_FILE"
  fi
  rm -f "$ENV_FILE" "$RUNTIME/wl_socket.tmp"
  echo "nested-seat: stopped"
}

status_seat() {
  if is_running; then
    echo "nested-seat: running pid=$(cat "$PID_FILE")"
    [[ -f "$ENV_FILE" ]] && cat "$ENV_FILE"
    if [[ -f "$ENV_FILE" ]]; then
      # shellcheck disable=SC1090
      source "$ENV_FILE"
      hyprctl -i "${HYPRLAND_INSTANCE_SIGNATURE}" version 2>/dev/null | head -1 || true
      if nested_shell_ping; then
        echo "nested-seat: nested omarchy-shell ping ok"
      else
        echo "nested-seat: nested omarchy-shell ping failed" >&2
      fi
      if [[ -f "$INHIBIT_PID_FILE" ]] && kill -0 "$(cat "$INHIBIT_PID_FILE")" 2>/dev/null; then
        echo "nested-seat: nested idle inhibitor running pid=$(cat "$INHIBIT_PID_FILE")"
      else
        echo "nested-seat: nested idle inhibitor not running" >&2
      fi
    fi
    return 0
  fi
  echo "nested-seat: not running"
  return 1
}

smoke() {
  local config_only=0
  if [[ "${1:-}" == "--config-only" ]]; then
    config_only=1
  fi
  verify_config "$config_only"
  if [[ "$config_only" -eq 1 ]]; then
    echo "nested-seat: smoke config-only ok"
    return 0
  fi
  if [[ -z "${WAYLAND_DISPLAY:-}" ]]; then
    echo "nested-seat: no WAYLAND_DISPLAY; config-only smoke ok (CI / headless)"
    return 0
  fi
  # Preserve host identity for the child.
  export OMARCHY_TESTAR_HOST_WAYLAND="${OMARCHY_TESTAR_HOST_WAYLAND:-$WAYLAND_DISPLAY}"
  export OMARCHY_TESTAR_HOST_HYPR="${OMARCHY_TESTAR_HOST_HYPR:-${HYPRLAND_INSTANCE_SIGNATURE:-}}"
  start_seat
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  if [[ "$HYPRLAND_INSTANCE_SIGNATURE" == "${OMARCHY_TESTAR_HOST_HYPR}" ]]; then
    die "smoke refused: nested signature equals host"
  fi
  hyprctl -i "$HYPRLAND_INSTANCE_SIGNATURE" version >/dev/null
  echo "nested-seat: smoke ok (hyprctl answered on nested $HYPRLAND_INSTANCE_SIGNATURE / $WAYLAND_DISPLAY)"
}

run_in_seat() {
  [[ -f "$ENV_FILE" ]] || die "seat not started; run: $0 start"
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  [[ "${1:-}" == "--" ]] && shift
  [[ $# -gt 0 ]] || die "usage: $0 run -- <command...>"
  echo "nested-seat: running in $WAYLAND_DISPLAY (host ${OMARCHY_TESTAR_HOST_WAYLAND})" >&2
  exec "$@"
}

cmd="${1:-}"
shift || true
case "$cmd" in
  smoke) smoke "${1:-}" ;;
  preflight) preflight ;;
  start) start_seat ;;
  stop) stop_seat ;;
  status) status_seat ;;
  run) run_in_seat "$@" ;;
  *)
    cat <<EOF
usage: $0 smoke [--config-only]
       $0 preflight
       $0 start|stop|status
       $0 run -- <command...>
EOF
    exit 2
    ;;
esac
