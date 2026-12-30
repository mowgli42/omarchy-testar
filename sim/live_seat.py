"""Live-seat helpers: nested env, grim capture, host-seat policy."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "seat" / "nested" / "runtime" / "env"


def allow_host_seat() -> bool:
    return os.environ.get("OMARCHY_TESTAR_ALLOW_HOST_SEAT") == "1"


def nested_marked() -> bool:
    return os.environ.get("OMARCHY_TESTAR_NESTED") == "1"


def load_nested_env() -> None:
    """Apply variables from nested-seat runtime env when present."""
    if not ENV_FILE.is_file():
        return
    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()
        if not line.startswith("export "):
            continue
        key, _, val = line[7:].partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def on_host_wayland() -> bool:
    host = os.environ.get("OMARCHY_TESTAR_HOST_WAYLAND") or ""
    current = os.environ.get("WAYLAND_DISPLAY") or ""
    if not host or not current:
        return False
    return host == current


def require_nested_seat_for_live() -> None:
    """Refuse live exploration on the host seat unless explicitly opted in."""
    load_nested_env()
    if allow_host_seat():
        return
    if not nested_marked():
        raise SystemExit(
            "live-seat: refusing host seat.\n"
            "  ./scripts/nested-seat.sh start && source seat/nested/runtime/env\n"
            "Or opt in explicitly: OMARCHY_TESTAR_ALLOW_HOST_SEAT=1\n"
            "See docs/nested-seat.md."
        )
    if on_host_wayland():
        raise SystemExit(
            "live-seat: WAYLAND_DISPLAY still points at the host seat.\n"
            "  source seat/nested/runtime/env\n"
            "Or OMARCHY_TESTAR_ALLOW_HOST_SEAT=1 for host-shell plugin summons."
        )
    host_sig = os.environ.get("OMARCHY_TESTAR_HOST_HYPR") or ""
    nest_sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or ""
    if host_sig and nest_sig and host_sig == nest_sig:
        raise SystemExit(
            "live-seat: nested Hyprland signature equals host; isolation check failed."
        )


def dismiss_nested_screensaver() -> None:
    """Stop a nested-seat screensaver so grim captures the plugin UI."""
    if os.environ.get("OMARCHY_TESTAR_NESTED") != "1":
        return
    nest_wl = os.environ.get("WAYLAND_DISPLAY") or ""
    if not nest_wl:
        return
    proc = subprocess.run(
        ["pgrep", "-f", "omarchy-screensaver"],
        capture_output=True,
        text=True,
        check=False,
    )
    marker = f"WAYLAND_DISPLAY={nest_wl}".encode()
    for pid_s in proc.stdout.split():
        try:
            env = Path(f"/proc/{pid_s}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if marker in env:
            try:
                os.kill(int(pid_s), 15)
            except OSError:
                continue


def capture_live_screenshot(path: Path) -> None:
    """Capture a PNG with grim; fail loudly when grim is missing (live runs only)."""
    dismiss_nested_screensaver()
    grim = shutil.which("grim")
    if not grim:
        raise SystemExit(
            "live-seat: grim is required for live screenshots.\n"
            "  Install: pacman -S grim\n"
            "  Offline simulator mode does not need grim."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    proc = None
    last_timeout = None
    grim_env = os.environ.copy()
    if nested_marked() and not allow_host_seat() and ENV_FILE.is_file():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line.startswith("export WAYLAND_DISPLAY="):
                grim_env["WAYLAND_DISPLAY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    for _ in range(2):
        try:
            proc = subprocess.run(
                [grim, str(path)],
                capture_output=True,
                text=True,
                timeout=8,
                env=grim_env,
            )
            last_timeout = None
            break
        except subprocess.TimeoutExpired as exc:
            last_timeout = exc
    if last_timeout is not None:
        raise SystemExit(
            "live-seat: grim timed out.\n"
            "  Nested grim needs the nested compositor window visible on the host.\n"
            "  Focus the workspace that holds the nested Hyprland window, then retry.\n"
            f"  WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')!r}"
        ) from last_timeout
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise SystemExit(
            f"live-seat: grim failed ({proc.returncode}): {err or 'no output'}\n"
            f"  WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')!r}"
        )
    if not path.is_file() or path.stat().st_size < 32:
        raise SystemExit(f"live-seat: grim wrote empty or missing file: {path}")