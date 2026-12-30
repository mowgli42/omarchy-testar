#!/usr/bin/env python3
"""Nested-seat pointer click via zwlr_virtual_pointer_v1.

Talks only to the nested WAYLAND_DISPLAY. Does not write /dev/uinput, so the
host Hyprland seat does not receive the click.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "seat" / "nested" / "virtual-pointer-click.c"
XML = ROOT / "seat" / "nested" / "protocols" / "wlr-virtual-pointer-unstable-v1.xml"
RUNTIME = ROOT / "seat" / "nested" / "runtime"
BIN = RUNTIME / "virtual-pointer-click"


def require_nested_pointer() -> None:
    if os.environ.get("OMARCHY_TESTAR_NESTED") != "1":
        raise SystemExit(
            "nested-pointer: refusing click; nested seat is not marked.\n"
            "  ./scripts/nested-seat.sh start && source seat/nested/runtime/env"
        )
    host = os.environ.get("OMARCHY_TESTAR_HOST_WAYLAND") or ""
    current = os.environ.get("WAYLAND_DISPLAY") or ""
    if host and current and host == current:
        raise SystemExit(
            "nested-pointer: refusing click on the host WAYLAND_DISPLAY.\n"
            "  source seat/nested/runtime/env"
        )
    host_sig = os.environ.get("OMARCHY_TESTAR_HOST_HYPR") or ""
    nest_sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or ""
    if host_sig and nest_sig and host_sig == nest_sig:
        raise SystemExit("nested-pointer: nested Hyprland signature equals host.")


def _newer(src: Path, dest: Path) -> bool:
    return (not dest.is_file()) or src.stat().st_mtime > dest.stat().st_mtime


def ensure_helper() -> Path:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    scanner = shutil.which("wayland-scanner")
    gcc = shutil.which("gcc")
    if not scanner or not gcc:
        raise SystemExit(
            "nested-pointer: need wayland-scanner and gcc to build the click helper.\n"
            "  pacman -S wayland gcc"
        )
    header = RUNTIME / "wlr-virtual-pointer-unstable-v1-client-protocol.h"
    code = RUNTIME / "wlr-virtual-pointer-unstable-v1-protocol.c"
    if _newer(XML, header) or _newer(XML, code) or _newer(SRC, BIN) or not BIN.is_file():
        subprocess.run(
            [scanner, "client-header", str(XML), str(header)],
            check=True,
        )
        subprocess.run(
            [scanner, "private-code", str(XML), str(code)],
            check=True,
        )
        subprocess.run(
            [
                gcc,
                "-O2",
                "-o",
                str(BIN),
                str(SRC),
                str(code),
                "-lwayland-client",
                f"-I{RUNTIME}",
            ],
            check=True,
        )
    return BIN


def output_size() -> tuple[int, int]:
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or ""
    cmd = ["hyprctl"]
    if sig:
        cmd.extend(["-i", sig])
    cmd.append("monitors")
    raw = subprocess.check_output(cmd, text=True)
    for line in raw.splitlines():
        line = line.strip()
        if "x" in line and "@" in line and " at " in line:
            # 1256x750@60.00000 at 0x0
            mode = line.split("@", 1)[0]
            w_s, _, h_s = mode.partition("x")
            return int(w_s), int(h_s)
    raise SystemExit("nested-pointer: could not read nested monitor size from hyprctl")


def click(x: int, y: int) -> dict:
    require_nested_pointer()
    helper = ensure_helper()
    width, height = output_size()
    subprocess.run(
        [str(helper), str(int(x)), str(int(y)), str(width), str(height)],
        check=True,
    )
    return {
        "action": "click",
        "backend": "nested-pointer",
        "x": int(x),
        "y": int(y),
        "width": width,
        "height": height,
        "ok": True,
        "host_injection": "none-nested-virtual-pointer",
    }
