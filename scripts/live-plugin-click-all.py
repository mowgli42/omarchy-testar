#!/usr/bin/env python3
"""Live AT-SPI exploration for an Omarchy plugin panel.

After unlock + plugin enable + omarchy-restart-shell, from a nested-seat env:

  source seat/nested/runtime/env
  /usr/bin/python3 scripts/live-plugin-click-all.py example.status-panel

Host-shell summons (discouraged) require an explicit opt-in:

  OMARCHY_TESTAR_ALLOW_HOST_SEAT=1 /usr/bin/python3 scripts/live-plugin-click-all.py ...

Discovers interactive buttons from the live AT-SPI tree (deterministic order,
cycle/depth bounds). Nested runs click with a Wayland virtual pointer at the
button extents so MouseArea controls actually activate. Screenshots require
grim. Fails on crash-shaped log lines.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "sim"
sys.path.insert(0, str(SIM))

from atspi import (  # noqa: E402
    button_showing,
    click_button,
    discover_interactive_actions,
    find_button,
    scrape_live_nodes,
    select_plugin_actions,
)
from live_seat import (  # noqa: E402
    allow_host_seat,
    capture_live_screenshot,
    dismiss_nested_screensaver,
    require_nested_seat_for_live,
)
from oracle import CRASH_RE, scan_log_text, write_reports  # noqa: E402

MAX_CYCLES = 4
MAX_STEPS = 48

PLUGINS = {
    "example.status-panel": {
        "out": SIM / "out" / "live-status-panel",
        "app": "quickshell",
        "must_include": {"Status", "Refresh", "Close"},
        "launchers": {"Status"},
        "include_panels": {"Status panel"},
        "exclude_panels": set(),
        "exclude_names": set(),
        "open_launcher": True,
        "logs": [],
    },
    "io.github.mowgli42.snarksentinel": {
        "out": SIM / "out" / "live-snarksentinel",
        "app": "quickshell",
        "must_include": set(),
        "launchers": {"SnarkSentinel"},
        "include_panels": set(),
        "exclude_panels": {"Status panel"},
        "exclude_names": {"Status", "Refresh"},
        "open_launcher": False,
        "logs": [Path.home() / ".local/share/snarksentinel/logs"],
    },
}


def nested_shell_pid() -> int | None:
    raw = (os.environ.get("OMARCHY_TESTAR_NESTED_SHELL_PID") or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def sh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=check, text=True, capture_output=True)


def shell_ping() -> bool:
    return sh("omarchy-shell", "shell", "ping", check=False).returncode == 0


def shell_locked() -> bool:
    raw = sh("omarchy-shell", "lock", "status", check=False).stdout.strip()
    try:
        return bool(json.loads(raw).get("locked"))
    except json.JSONDecodeError:
        return False


def summon(plugin: str) -> None:
    sh("omarchy-shell", "shell", "summon", plugin)


def scan_logs(dirs: list[Path]) -> str | None:
    for d in dirs:
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*")):
            if not path.is_file():
                continue
            hit = scan_log_text(path.read_text(errors="replace"))
            if hit:
                return hit
    try:
        journal = sh(
            "journalctl", "--user", "-n", "100", "--no-pager", check=False
        ).stdout
    except FileNotFoundError:
        journal = ""
    for line in journal.splitlines():
        if CRASH_RE.search(line):
            return line.strip()
    return None


def plugin_actions(cfg: dict, pid: int | None) -> list[dict]:
    nodes = scrape_live_nodes(cfg["app"], pid=pid)
    return select_plugin_actions(
        nodes,
        launchers=cfg["launchers"],
        include_panels=cfg["include_panels"],
        exclude_panels=cfg["exclude_panels"],
        exclude_names=cfg["exclude_names"],
    )


def showing_actions(cfg: dict, pid: int | None) -> list[dict]:
    live = plugin_actions(cfg, pid)
    visible: list[dict] = []
    for action in live:
        acc = find_button(
            action["name"],
            app_name=cfg["app"],
            pid=pid,
            path=action.get("path"),
        )
        if acc is not None and button_showing(acc):
            visible.append(action)
    return visible


def panel_showing(cfg: dict, pid: int | None) -> bool:
    launchers = cfg["launchers"]
    return any(a.get("name") not in launchers for a in showing_actions(cfg, pid))


def explore_live(
    cfg: dict,
    *,
    plugin: str,
    out: Path,
    log_dirs: list[Path],
    pid: int | None,
) -> list[dict]:
    """Click discovered showing buttons until limits or tree exhausted."""
    clicked: set[str] = set()
    steps: list[dict] = []
    app_filter = cfg["app"]
    backend = "nested-pointer" if not allow_host_seat() else "atspi"
    for cycle in range(1, MAX_CYCLES + 1):
        if not panel_showing(cfg, pid):
            summon(plugin)
            time.sleep(0.4)
        live = showing_actions(cfg, pid)
        batch = discover_interactive_actions(
            live, clicked=clicked, max_steps=MAX_STEPS
        )
        if not batch:
            break
        print(
            f"live-plugin: cycle {cycle} — {len(batch)} showing button(s), "
            f"{len(clicked)} already clicked",
            flush=True,
        )
        clicked_this_cycle = False
        while len(steps) < MAX_STEPS:
            live_now = showing_actions(cfg, pid)
            batch_now = discover_interactive_actions(
                live_now, clicked=clicked, max_steps=MAX_STEPS
            )
            if not batch_now:
                break
            action = batch_now[0]
            name = action["name"]
            clicked.add(name)
            result = click_button(
                name,
                app_name=app_filter,
                pid=pid,
                path=action.get("path"),
                backend=backend,
            )
            seq = len(steps) + 1
            rel = f"screenshots/step-{seq:03d}.png"
            capture_live_screenshot(out / rel)
            hit = scan_logs(log_dirs)
            fatal = bool(hit)
            step = {
                "seq": seq,
                "action": "click",
                "role": "button",
                "name": name,
                "path": action.get("path"),
                "screenshot": rel,
                "fatal": fatal,
                "oracle": "crash-log" if fatal else "ok",
                "evidence": hit,
                "actuator": result,
                "cycle": cycle,
            }
            steps.append(step)
            clicked_this_cycle = True
            print(f"  [{seq}] click {name!r}", flush=True)
            if fatal:
                return steps
            time.sleep(0.35)
        if not clicked_this_cycle:
            break
        if len(steps) >= MAX_STEPS:
            break
    return steps


def main() -> None:
    plugin = sys.argv[1] if len(sys.argv) > 1 else "example.status-panel"
    if plugin in {"snarksentinel"}:
        plugin = "io.github.mowgli42.snarksentinel"
    if plugin not in PLUGINS:
        raise SystemExit(
            "usage: live-plugin-click-all.py "
            "example.status-panel|io.github.mowgli42.snarksentinel"
        )

    os.environ.setdefault("OMARCHY_PATH", "/usr/share/omarchy")
    require_nested_seat_for_live()

    cfg = PLUGINS[plugin]
    out: Path = cfg["out"]
    if out.exists():
        import shutil

        shutil.rmtree(out)
    out.mkdir(parents=True)

    if not shell_ping():
        print("omarchy-shell is not running", file=sys.stderr)
        raise SystemExit(1)
    if shell_locked():
        print("session is locked; unlock before live plugin click-all", file=sys.stderr)
        raise SystemExit(1)

    pid = nested_shell_pid()
    if not allow_host_seat() and pid is None:
        print(
            "nested shell PID missing; start the nested seat so "
            "OMARCHY_TESTAR_NESTED_SHELL_PID is set",
            file=sys.stderr,
        )
        raise SystemExit(1)

    dismiss_nested_screensaver()
    summon(plugin)
    time.sleep(0.7)
    if cfg.get("open_launcher"):
        for launcher in sorted(cfg["launchers"]):
            click_button(
                launcher,
                app_name=cfg["app"],
                pid=pid,
                backend="nested-pointer" if not allow_host_seat() else "atspi",
            )
            time.sleep(0.4)

    steps = explore_live(cfg, plugin=plugin, out=out, log_dirs=cfg["logs"], pid=pid)
    names = {s["name"] for s in steps}
    must = cfg["must_include"]
    if must and not must.issubset(names):
        raise SystemExit(
            f"AT-SPI click-all missing required buttons {sorted(must - names)}; "
            f"clicked {sorted(names)}"
        )

    failed = any(s.get("fatal") for s in steps)
    evidence = next((s.get("evidence") for s in steps if s.get("fatal")), None)

    (out / "sequence.jsonl").write_text("".join(json.dumps(s) + "\n" for s in steps))
    oracle = {
        "ok": not failed,
        "findings": (
            [{"ruleId": "oracle/crash-log", "message": evidence}] if failed else []
        ),
        "steps": steps,
        "plugin": plugin,
    }
    import oracle as oracle_mod

    prev = oracle_mod.OUT
    oracle_mod.OUT = out
    try:
        write_reports(oracle)
    finally:
        oracle_mod.OUT = prev
    (out / "summary.json").write_text(json.dumps(oracle, indent=2) + "\n")
    print(
        json.dumps(
            {"plugin": plugin, "steps": len(steps), "failed": failed, "names": sorted(names)},
            indent=2,
        )
    )
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()