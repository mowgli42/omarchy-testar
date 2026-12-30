# Design

AT-SPI remains the selector. The actuator moves to a nested virtual pointer because Qt Quick `MouseArea` clicks are pointer events.

The helper is a small C client compiled into `seat/nested/runtime/`. It connects to `WAYLAND_DISPLAY` and requires the nested-seat env. Host display equality is a hard refusal.

ydotool stays documented and unused on a live laptop.