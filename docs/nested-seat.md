# Nested seat

Omarchy-testar must not inject clicks into the host Hyprland seat.

The nested Hyprland instance isolates **Wayland clients** (`WAYLAND_DISPLAY`, `hyprctl`, grim). It does **not** isolate `ydotool`.

## Live laptop requirements

Other machines that run testar need all of the following.

1. **Hyprland Lua config.** Hyprland 0.57+ parses `seat/nested/hyprland.lua`. A hyprlang `hyprland.conf` fails with `unexpected symbol near '#'`.
2. **Host-safe live clicks use AT-SPI discovery plus a nested virtual pointer.** AT-SPI `do_action` does not inject seat events, but Omarchy `Ui/Button.qml` activates from `MouseArea`, so Press often leaves the UI unchanged. Live click-all reads button extents from AT-SPI, then clicks those coordinates with `zwlr_virtual_pointer_v1` on the nested `WAYLAND_DISPLAY`. That helper never writes `/dev/uinput`. Do not send the same virtual pointer to the host display.
3. **AT-SPI must be populated.** Turn on `org.gnome.desktop.interface toolkit-accessibility`. Nested clients also need the AT bridge: `GTK_A11Y=atk-bridge` and `NO_AT_BRIDGE=0`. Agent or CI shells may export `NO_AT_BRIDGE=1`, which hides GTK from AT-SPI even when accessibility is on. Qt/Quickshell needs `QT_ACCESSIBILITY=1` plus `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` **in the Quickshell process environment**. `omarchy-restart-shell` does not add those variables; relaunch `omarchy-launch-shell` with them if the shell is missing from the AT-SPI tree. `scripts/nested-seat.sh` writes the bridge vars into `seat/nested/runtime/env`. An empty tree is a failed scrape, not a pass.
4. **`/dev/uinput` for ydotool only.** Grant the logged-in user access to **that node only**, for example udev `TAG+="uaccess"` on `KERNEL=="uinput"`. Do **not** add the user to the `input` group: that group also owns `/dev/input/event*`.
5. **`ydotoold` must be running** before any ydotool click. Access to `/dev/uinput` is not enough.
6. **Plugin summon uses the nested Omarchy shell.** `scripts/nested-seat.sh start` launches Quickshell on the nested `WAYLAND_DISPLAY` with Qt accessibility on, then writes `OMARCHY_TESTAR_NESTED_SHELL_PID`. Live click-all talks to that shell and clicks only that PID, so the host Quickshell is left alone. Host-shell summons still need `OMARCHY_TESTAR_ALLOW_HOST_SEAT=1`. That opt-in still does not make ydotool host-safe.
7. **Nested grim needs the nested window visible.** If the nested Hyprland window is on an unfocused host workspace, `grim` on the nested display waits forever. Focus that workspace (this laptop used workspace 5) before live screenshots.
8. **Disable the nested screensaver during live runs.** `scripts/nested-seat.sh start` launches `seat/nested/idle-inhibit.qml`, a nested Wayland idle inhibitor. That keeps the nested Omarchy screensaver and lock from starting. Do not `omarchy-shell idle disable` from the nested env: the nested shell shares the host stay-awake state file. Do not use GTK/`org.freedesktop.ScreenSaver` inhibit either: the host shell owns that D-Bus name. Live click-all still stops a leftover nested `omarchy-screensaver` process before screenshots.

## ydotool is not nested-seat isolated

`ydotool` does not use `WAYLAND_DISPLAY`. It talks to `ydotoold`, which writes kernel events through `/dev/uinput`. The **host** Hyprland seat receives those events even if the shell has `WAYLAND_DISPLAY=wayland-2`. Nested Hyprland being up does not isolate uinput.

Do not treat a sourced nested env as permission to run ydotool on a live host seat.

## Rules

- Never inject ydotool / uinput events on a machine whose host Hyprland seat is in use.
- Never call `xdotool`.
- Start the nested seat with `scripts/nested-seat.sh start`. That starts nested Hyprland and the nested Omarchy shell. Launch other SUTs inside that env.
- Prefer `scripts/nested-seat.sh run -- <cmd>` so the child inherits the nested Wayland display.
- Stop with `scripts/nested-seat.sh stop`.
- Nested click-all discovers buttons with AT-SPI filtered by `OMARCHY_TESTAR_NESTED_SHELL_PID`, then clicks those extents on the nested virtual pointer. Host-shell summons still need `OMARCHY_TESTAR_ALLOW_HOST_SEAT=1`; that opt-in does not authorize host virtual-pointer or ydotool clicks.

## Smoke

```bash
./scripts/nested-seat.sh smoke
```

Starts nested Hyprland (if needed) and proves `hyprctl` answers on the **nested** instance signature / `wayland-2` (host stays on `wayland-1`). Use `--config-only` in CI when a compositor must not start (no `Hyprland` binary required).

## Preflight (live laptop)

```bash
./scripts/nested-seat.sh start
./scripts/nested-seat.sh preflight   # Hyprland, grim, ydotool, uinput readable, pyatspi, nested isolation, nested omarchy-shell ping
```

Preflight checks that `/dev/uinput` is readable. It does not start `ydotoold`, and it does not prove a host-safe ydotool click.

## Actuator

```bash
./scripts/nested-seat.sh smoke
./scripts/live-actuator-smoke.sh   # GTK Probe + AT-SPI click; host focus unchanged
./scripts/live-atspi-scrape.sh     # live AT-SPI tree from a nested GTK app
```

`sim/actuator.py --live --backend nested-pointer` is the host-safe live click path for MouseArea buttons. `--backend atspi` remains available for controls whose AT-SPI Press action actually fires.

`sim/actuator.py --live --backend ydotool` writes kernel events through `/dev/uinput`. Those events reach the host seat. Do not run that backend on a laptop whose host Hyprland session is in use.

## Window / journal oracle

```bash
source seat/nested/runtime/env
/usr/bin/python3 sim/oracle.py --kill-nested-window foot
# writes sim/out/oracle/{ctrf.json,findings.sarif} with oracle/window
```

## Layout

| Path | Role |
|------|------|
| `seat/nested/hyprland.lua` | Minimal nested config (no host keybinds) |
| `seat/nested/idle-inhibit.qml` | Nested Wayland idle inhibitor; keeps screensaver/lock off during live runs |
| `scripts/nested-seat.sh` | start / stop / status / smoke / preflight / run; start also launches the nested Omarchy shell and idle inhibitor |
| `scripts/live-actuator-smoke.sh` | nested AT-SPI click proof |
| `scripts/live-atspi-scrape.sh` | nested live AT-SPI scrape |
| `scripts/live-plugin-click-all.py` | summon + AT-SPI discovery + nested pointer click-all + PNGs |
| `sim/actuator.py` | atspi / nested-pointer / ydotool backends |
| `sim/nested_pointer.py` | nested `zwlr_virtual_pointer_v1` click helper |
| `sim/oracle.py` | window / crash-log oracle → CTRF + SARIF |
| `seat/nested/runtime/` | PID, socket name, logs (gitignored) |
