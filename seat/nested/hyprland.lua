-- Minimal nested Hyprland config for omarchy-testar.
-- Hyprland 0.57+ loads Lua; the old hyprlang .conf comments fail with
-- "unexpected symbol near '#'".
-- Do NOT bind host-destructive actions. Explorer input must target this seat only.

-- Nested Aquamarine exposes a WAYLAND-1 output to the host compositor.
hl.monitor({
    output = "WAYLAND-1",
    mode = "1280x800@60",
    position = "0x0",
    scale = 1,
})

hl.config({
    general = {
        gaps_in = 4,
        gaps_out = 8,
        border_size = 2,
    },
    decoration = {
        rounding = 4,
    },
    misc = {
        disable_hyprland_logo = true,
        force_default_wallpaper = 0,
        disable_splash_rendering = true,
    },
    debug = {
        disable_logs = false,
        enable_stdout_logs = true,
    },
    animations = {
        enabled = false,
    },
})

-- Empty bind section on purpose — host binds must not leak into the nested seat.
-- Launch the SUT explicitly from scripts/nested-seat.sh.

-- Idle inhibitor is a 1x1 Quickshell window; keep it from tiling over the SUT.
hl.window_rule({
    name = "omarchy-testar-idle-inhibit",
    match = { title = "omarchy-testar-idle-inhibit" },
    float = true,
    size = "1 1",
    no_focus = true,
})

-- Keep a terminal ready for AT-SPI smoke targets inside the nested seat.
hl.on("hyprland.start", function()
    hl.exec_cmd("foot")
end)
