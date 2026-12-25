#!/usr/bin/env python3
"""Live AT-SPI exploration for an Omarchy plugin panel.

After unlock + plugin enable + omarchy-restart-shell, from a nested-seat env:

  source seat/nested/runtime/env
  /usr/bin/python3 scripts/live-plugin-click-all.py example.status-panel

Host-shell summons (discouraged) require an explicit opt-in:

  OMARCHY_TESTAR_ALLOW_HOST_SEAT=1 /usr/bin/python3 scripts/live-plugin-click-all.py ...

Discovers interactive buttons from the live AT-SPI tree (deterministic order,
cycle/depth bounds). Screenshots require grim. Fails on crash-shaped log lines.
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

from atspi import click_button, discover_interactive_actions, scrape_live  # noqa: E402
from live_seat import capture_live_screenshot, require_nested_seat_for_live  # noqa: E402
from oracle import CRASH_RE, scan_log_text, write_reports  # noqa: E402

MAX_CYCLES = 4
MAX_STEPS = 48

PLUGINS = {
    "example.status-panel": {
        "out": SIM / "out" / "live-status-panel",
        "app": "quickshell",
        "must_include": {"Status", "Refresh", "Close"},
        "logs": [],
    },
    "io.github.mowgli42.snarksentinel": {
        "out": SIM / "out" / "live-snarksentinel",
        "app": "quickshell",
        "must_include": set(),
        "logs": [Path.home() / ".local/share/snarksentinel/logs"],
    },
}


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


def explore_live(
    app_filter: str,
    *,
    out: Path,
    log_dirs: list[Path],
) -> list[dict]:
    """Click discovered buttons until limits or tree exhausted."""
    clicked: set[str] = set()
    steps: list[dict] = []
    for cycle in range(1, MAX_CYCLES + 1):
        live = scrape_live(app_filter)
        batch = discover_interactive_actions(
            live, clicked=clicked, max_steps=MAX_STEPS
        )
        if not batch:
            break
        print(
            f"live-plugin: cycle {cycle} — {len(batch)} new button(s), "
            f"{len(clicked)} already clicked",
            flush=True,
        )
        for action in batch:
            name = action["name"]
            clicked.add(name)
            result = click_button(name, app_name=app_filter)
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
            print(f"  [{seq}] click {name!r}", flush=True)
            if fatal:
                return steps
            time.sleep(0.35)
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

    summon(plugin)
    time.sleep(0.7)

    steps = explore_live(cfg["app"], out=out, log_dirs=cfg["logs"])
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