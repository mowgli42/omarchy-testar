#!/usr/bin/env python3
"""AT-SPI / fixture accessibility scrape → omarchy-testar widget actions.

Prefer the system interpreter with GI bindings:
  /usr/bin/python3 sim/atspi.py --live

Maps AT-SPI roles onto docs/standards.md vocabulary.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SIM = Path(__file__).resolve().parent
FIX = SIM / "fixtures" / "atspi_tree.json"

ROLE_MAP = {
    "push button": "button",
    "button": "button",
    "toggle button": "button",
    "radio button": "button",
    "check box": "button",
    "menu item": "menu item",
    "link": "link",
    "text": "text",
    "entry": "text",
    "password text": "text",
    "dialog": "dialog",
    "alert": "dialog",
    "frame": "dialog",
    "panel": "dialog",
}


def map_role(raw: str) -> str | None:
    key = str(raw or "").strip().lower().replace("_", " ")
    return ROLE_MAP.get(key)


def nodes_to_actions(nodes: list[dict], *, buttons_only: bool = True) -> list[dict]:
    actions: list[dict] = []
    for node in nodes:
        role = map_role(node.get("role", ""))
        if role is None:
            continue
        if buttons_only and role != "button":
            continue
        name = str(node.get("name") or "").strip()
        if not name:
            continue
        actions.append(
            {
                "role": role,
                "name": name,
                "action": "click" if role in {"button", "menu item", "link"} else "type",
                "source": node.get("source", "atspi"),
                "path": node.get("path"),
            }
        )
    return actions


def scrape_fixture(path: Path = FIX) -> list[dict]:
    data = json.loads(path.read_text())
    return nodes_to_actions(data.get("nodes", []))


def _gi_atspi():
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        Atspi.init()
        return Atspi
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(
            "AT-SPI GI bindings unavailable in this interpreter.\n"
            "Use: /usr/bin/python3 sim/atspi.py --live\n"
            f"Import error: {exc}"
        ) from exc


def _app_pid_ok(app, pid: int | None) -> bool:
    if pid is None:
        return True
    try:
        return int(app.get_process_id()) == int(pid)
    except Exception:
        return False


def scrape_live_nodes(
    app_name: str | None = None,
    *,
    max_depth: int = 64,
    pid: int | None = None,
) -> list[dict]:
    """Raw AT-SPI nodes (buttons and other mapped roles) for exploration."""
    Atspi = _gi_atspi()
    nodes: list[dict] = []

    def walk(acc, path: str, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            role = acc.get_role_name() or ""
            name = acc.get_name() or ""
        except Exception:
            return
        if map_role(role):
            nodes.append({"role": role, "name": name, "path": path, "source": "gi-atspi"})
        try:
            count = acc.get_child_count()
        except Exception:
            return
        for i in range(count):
            try:
                child = acc.get_child_at_index(i)
            except Exception:
                continue
            if child is None:
                continue
            walk(child, f"{path}/{i}", depth + 1)

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        if not _app_pid_ok(app, pid):
            continue
        label = app.get_name() or f"app-{i}"
        if app_name and app_name.lower() not in label.lower():
            continue
        walk(app, label, 0)
    return nodes


def scrape_live(app_name: str | None = None, *, pid: int | None = None) -> list[dict]:
    return nodes_to_actions(scrape_live_nodes(app_name, pid=pid))


def select_plugin_actions(
    nodes: list[dict],
    *,
    launchers: set[str],
    include_panels: set[str],
    exclude_panels: set[str] | None = None,
    exclude_names: set[str] | None = None,
) -> list[dict]:
    """Keep buttons that belong to one summoned plugin surface."""
    exclude_panels = exclude_panels or set()
    exclude_names = exclude_names or set()
    include_paths = [
        str(n.get("path") or "")
        for n in nodes
        if str(n.get("name") or "") in include_panels and n.get("path")
    ]
    exclude_paths = [
        str(n.get("path") or "")
        for n in nodes
        if str(n.get("name") or "") in exclude_panels and n.get("path")
    ]
    selected: list[dict] = []
    for node in nodes:
        if map_role(node.get("role", "")) != "button":
            continue
        name = str(node.get("name") or "").strip()
        path = str(node.get("path") or "")
        if not name or name in exclude_names:
            continue
        if any(path == p or path.startswith(p + "/") for p in exclude_paths):
            continue
        in_panel = any(path == p or path.startswith(p + "/") for p in include_paths)
        if include_panels and name not in launchers and not in_panel:
            continue
        selected.append(
            {
                "role": "button",
                "name": name,
                "action": "click",
                "source": node.get("source", "atspi"),
                "path": path,
            }
        )
    return selected


def discover_interactive_actions(
    actions: list[dict],
    *,
    clicked: set[str],
    max_steps: int,
) -> list[dict]:
    """Deterministic next buttons to exercise from a scraped action list."""
    pool = [
        a
        for a in actions
        if a.get("role") == "button" and a.get("name") and a["name"] not in clicked
    ]
    pool.sort(key=lambda a: (a.get("name", ""), a.get("path") or ""))
    return pool[: max(0, max_steps - len(clicked))]


def explore_fixture_actions(
    nodes: list[dict],
    *,
    max_depth: int = 64,
    max_steps: int = 32,
) -> list[str]:
    """Fixture/mock tree walk: button names in click order (stdlib-only for tests)."""
    trimmed: list[dict] = []
    nested = any((n.get("children") for n in nodes))

    def walk(node: dict, depth: int) -> None:
        if depth > max_depth:
            return
        trimmed.append(
            {"role": node.get("role", ""), "name": node.get("name", ""), "path": node.get("path")}
        )
        for child in node.get("children") or []:
            walk(child, depth + 1)

    if nested:
        for n in nodes:
            walk(n, 0)
    else:
        trimmed = list(nodes)
    actions = nodes_to_actions(trimmed)
    clicked: set[str] = set()
    order: list[str] = []
    while len(order) < max_steps:
        batch = discover_interactive_actions(actions, clicked=clicked, max_steps=max_steps)
        if not batch:
            break
        for a in batch:
            clicked.add(a["name"])
            order.append(a["name"])
    return order


def find_button(
    name: str,
    app_name: str | None = None,
    *,
    pid: int | None = None,
    path: str | None = None,
):
    """Return a live AT-SPI accessible for a named button, or None."""
    Atspi = _gi_atspi()

    def walk(acc, cur_path: str):
        try:
            role = (acc.get_role_name() or "").lower()
            n = acc.get_name() or ""
        except Exception:
            return None
        if "button" in role and n == name and (path is None or cur_path == path):
            return acc
        try:
            for i in range(acc.get_child_count()):
                child = acc.get_child_at_index(i)
                if child is None:
                    continue
                hit = walk(child, f"{cur_path}/{i}")
                if hit is not None:
                    return hit
        except Exception:
            return None
        return None

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        if not _app_pid_ok(app, pid):
            continue
        label = app.get_name() or ""
        if app_name and app_name.lower() not in label.lower():
            continue
        hit = walk(app, label)
        if hit is not None:
            return hit
    return None


def button_showing(acc) -> bool:
    Atspi = _gi_atspi()
    try:
        states = acc.get_state_set()
        return bool(states.contains(Atspi.StateType.SHOWING))
    except Exception:
        return False


def button_center(acc) -> tuple[int, int, dict]:
    """Return screen-space center and extents for a live accessible."""
    Atspi = _gi_atspi()
    ext = acc.get_extents(Atspi.CoordType.SCREEN)
    info = {
        "x": int(ext.x),
        "y": int(ext.y),
        "width": int(ext.width),
        "height": int(ext.height),
    }
    if info["width"] <= 0 or info["height"] <= 0:
        raise SystemExit(f"AT-SPI button has empty extents: {info}")
    cx = info["x"] + info["width"] // 2
    cy = info["y"] + info["height"] // 2
    return cx, cy, info


def click_button(
    name: str,
    app_name: str | None = None,
    *,
    pid: int | None = None,
    path: str | None = None,
    backend: str = "atspi",
) -> dict:
    acc = find_button(name, app_name=app_name, pid=pid, path=path)
    if acc is None:
        where = f" path={path!r}" if path else ""
        pid_s = f" pid={pid}" if pid is not None else ""
        raise SystemExit(f"AT-SPI button not found: {name!r}{where}{pid_s}")
    if backend == "nested-pointer":
        from nested_pointer import click as pointer_click

        if not button_showing(acc):
            raise SystemExit(f"AT-SPI button {name!r} is not showing")
        cx, cy, extents = button_center(acc)
        result = pointer_click(cx, cy)
        result.update(
            {
                "name": name,
                "role": "button",
                "pid": pid,
                "path": path,
                "extents": extents,
            }
        )
        return result
    n_actions = acc.get_n_actions()
    if n_actions < 1:
        raise SystemExit(f"AT-SPI button {name!r} has no actions")
    ok = acc.do_action(0)
    return {
        "action": "click",
        "backend": "atspi",
        "name": name,
        "role": "button",
        "ok": bool(ok),
        "action_name": acc.get_action_name(0),
        "pid": pid,
        "path": path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=FIX)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--app", help="Filter live apps by name substring")
    parser.add_argument("--click", help="Invoke AT-SPI click on a named button")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    if args.click:
        result = click_button(args.click, app_name=args.app)
        print(json.dumps(result, indent=2) if args.json else result)
        raise SystemExit(0 if result.get("ok") else 1)

    if args.live:
        actions = scrape_live(args.app)
    else:
        actions = scrape_fixture(args.fixture)

    if args.live and not actions:
        # Locked sessions / empty trees are a soft miss; callers assert what they need.
        if args.json:
            print("[]")
        else:
            print("atspi: 0 button actions (empty live tree)")
        raise SystemExit(0)
    assert any(a["role"] == "button" for a in actions), "expected at least one button action"
    if args.json:
        print(json.dumps(actions, indent=2))
    else:
        print(f"atspi: {len(actions)} button actions")
        for a in actions:
            print(f"  [{a['role']}] {a['name']}")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
