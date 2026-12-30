# Nested pointer clicks

## Why

Live nested click-all can see SnarkSentinel buttons over AT-SPI, but AT-SPI Press does not activate Omarchy `MouseArea` buttons. Screenshots stayed on the Posture tab after Apps/Scan/Fix. Nested testing has to change the visible UI.

## What

- Keep AT-SPI for discovery, PID filter, and button extents.
- Click those extents with `zwlr_virtual_pointer_v1` on the nested Wayland display.
- Refuse host `WAYLAND_DISPLAY` and refuse ydotool/uinput.

## Non-goals

- Host-seat pointer injection
- ydotool isolation
- Claiming every Omarchy app is validated before nested screenshots show the UI change
