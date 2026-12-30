#!/usr/bin/env python3
"""Unit tests for P1 live-seat readiness (no Hyprland / AT-SPI required)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parent
import sys

sys.path.insert(0, str(SIM))

from atspi import (  # noqa: E402
    discover_interactive_actions,
    explore_fixture_actions,
    nodes_to_actions,
    select_plugin_actions,
)
import live_seat  # noqa: E402
import nested_pointer  # noqa: E402


class HostSeatPolicy(unittest.TestCase):
    def setUp(self) -> None:
        self._env = os.environ.copy()
        self._env_file = live_seat.ENV_FILE
        live_seat.ENV_FILE = Path("/nonexistent/omarchy-testar-nested-env")

    def tearDown(self) -> None:
        live_seat.ENV_FILE = self._env_file
        os.environ.clear()
        os.environ.update(self._env)

    def test_refuses_without_nested_mark(self) -> None:
        os.environ.pop("OMARCHY_TESTAR_NESTED", None)
        os.environ.pop("OMARCHY_TESTAR_ALLOW_HOST_SEAT", None)
        with self.assertRaises(SystemExit) as ctx:
            live_seat.require_nested_seat_for_live()
        self.assertIn("refusing host seat", str(ctx.exception))

    def test_refuses_host_wayland_when_nested_marked(self) -> None:
        os.environ["OMARCHY_TESTAR_NESTED"] = "1"
        os.environ["OMARCHY_TESTAR_HOST_WAYLAND"] = "wayland-1"
        os.environ["WAYLAND_DISPLAY"] = "wayland-1"
        os.environ.pop("OMARCHY_TESTAR_ALLOW_HOST_SEAT", None)
        with self.assertRaises(SystemExit) as ctx:
            live_seat.require_nested_seat_for_live()
        self.assertIn("host seat", str(ctx.exception).lower())

    def test_allow_host_opt_in(self) -> None:
        os.environ["OMARCHY_TESTAR_ALLOW_HOST_SEAT"] = "1"
        os.environ.pop("OMARCHY_TESTAR_NESTED", None)
        live_seat.require_nested_seat_for_live()

    def test_loads_nested_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / "env"
            env.write_text('export OMARCHY_TESTAR_NESTED=1\nexport WAYLAND_DISPLAY=wayland-2\n')
            try:
                live_seat.ENV_FILE = env
                os.environ.pop("OMARCHY_TESTAR_NESTED", None)
                os.environ.pop("WAYLAND_DISPLAY", None)
                live_seat.load_nested_env()
                self.assertEqual(os.environ.get("OMARCHY_TESTAR_NESTED"), "1")
                self.assertEqual(os.environ.get("WAYLAND_DISPLAY"), "wayland-2")
            finally:
                live_seat.ENV_FILE = Path("/nonexistent/omarchy-testar-nested-env")


class NestedPointerPolicy(unittest.TestCase):
    def setUp(self) -> None:
        self._env = os.environ.copy()

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env)

    def test_refuses_without_nested_mark(self) -> None:
        os.environ.pop("OMARCHY_TESTAR_NESTED", None)
        with self.assertRaises(SystemExit) as ctx:
            nested_pointer.require_nested_pointer()
        self.assertIn("nested seat is not marked", str(ctx.exception))

    def test_refuses_host_wayland(self) -> None:
        os.environ["OMARCHY_TESTAR_NESTED"] = "1"
        os.environ["OMARCHY_TESTAR_HOST_WAYLAND"] = "wayland-1"
        os.environ["WAYLAND_DISPLAY"] = "wayland-1"
        with self.assertRaises(SystemExit) as ctx:
            nested_pointer.require_nested_pointer()
        self.assertIn("host WAYLAND_DISPLAY", str(ctx.exception))


class GrimCapture(unittest.TestCase):
    def test_missing_grim_fails_loudly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shot.png"
            with mock.patch.object(live_seat.shutil, "which", return_value=None):
                with self.assertRaises(SystemExit) as ctx:
                    live_seat.capture_live_screenshot(path)
                self.assertIn("grim", str(ctx.exception).lower())


class AtspiDiscovery(unittest.TestCase):
    def test_discover_deterministic_order(self) -> None:
        actions = [
            {"role": "button", "name": "Zebra", "path": "a"},
            {"role": "button", "name": "Alpha", "path": "b"},
            {"role": "text", "name": "skip", "path": "c"},
        ]
        batch = discover_interactive_actions(actions, clicked=set(), max_steps=10)
        self.assertEqual([a["name"] for a in batch], ["Alpha", "Zebra"])

    def test_fixture_tree_exploration(self) -> None:
        fixture = SIM / "fixtures" / "atspi_tree.json"
        nodes = json.loads(fixture.read_text())["nodes"]
        names = explore_fixture_actions(nodes, max_steps=10)
        flat = nodes_to_actions(nodes)
        button_names = sorted({a["name"] for a in flat if a["role"] == "button"})
        self.assertEqual(names, button_names)

    def test_status_panel_scope_skips_other_plugins(self) -> None:
        nodes = [
            {"role": "button", "name": "Status", "path": "quickshell/0/0"},
            {"role": "panel", "name": "Status panel", "path": "quickshell/0/0/0"},
            {"role": "button", "name": "Refresh", "path": "quickshell/0/0/0/1"},
            {"role": "button", "name": "Close", "path": "quickshell/0/0/0/2"},
            {"role": "button", "name": "SnarkSentinel", "path": "quickshell/0/1"},
            {"role": "button", "name": "Scan all", "path": "quickshell/4/12"},
        ]
        selected = select_plugin_actions(
            nodes,
            launchers={"Status"},
            include_panels={"Status panel"},
        )
        self.assertEqual(
            [a["name"] for a in selected],
            ["Status", "Refresh", "Close"],
        )

    def test_snark_scope_skips_status_panel(self) -> None:
        nodes = [
            {"role": "button", "name": "Status", "path": "quickshell/0/0"},
            {"role": "panel", "name": "Status panel", "path": "quickshell/0/0/0"},
            {"role": "button", "name": "Refresh", "path": "quickshell/0/0/0/1"},
            {"role": "button", "name": "Close", "path": "quickshell/0/0/0/2"},
            {"role": "button", "name": "SnarkSentinel", "path": "quickshell/0/1"},
            {"role": "button", "name": "Scan all", "path": "quickshell/4/12"},
            {"role": "button", "name": "Close", "path": "quickshell/4/13"},
        ]
        selected = select_plugin_actions(
            nodes,
            launchers={"SnarkSentinel"},
            include_panels=set(),
            exclude_panels={"Status panel"},
            exclude_names={"Status", "Refresh"},
        )
        self.assertEqual(
            [(a["name"], a["path"]) for a in selected],
            [
                ("SnarkSentinel", "quickshell/0/1"),
                ("Scan all", "quickshell/4/12"),
                ("Close", "quickshell/4/13"),
            ],
        )


if __name__ == "__main__":
    unittest.main()