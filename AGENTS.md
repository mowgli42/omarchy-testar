# omarchy-testar

Scriptless GUI explorer for apps on Omarchy (Arch + Hyprland + Quickshell), modelled on TESTAR: scrape state, derive actions, pick one, execute, oracle. Today the repo is an OpenSpec plan plus a fixture-driven simulator in `sim/`; nested-seat scripts and an AT-SPI scrape module exist, live ydotool runs are still Future.
Stack: Python 3 standard library (`sim/*.py`), QML plugin examples (`examples/status-panel/`), Hyprland nested seat config (`seat/nested/hyprland.conf`), OpenSpec + Gherkin + beads.
Posture: ponytail (created 2026-10-03). Keep diffs small; do not drop oracle checks, crash detection, or the nested-seat safety rules.
Shared health pack lives in `.cursor/skills/` and `.cursor/rules/`; follow those for [Health] work.

## Commands

**Setup** — Python 3.12+; fixture sim is stdlib-only (no `requirements.txt`). Optional tooling per `openspec/WORKFLOW.md`:

```bash
git clone https://github.com/mowgli42/omarchy-testar.git && cd omarchy-testar
python3 --version
bd ready                    # after `bd init` (beads in `.beads/`)
npx @fission-ai/openspec validate <change-id> --strict
```

**Run** (fixture explorers; artifacts under `sim/out/`):

```bash
python3 sim/explore.py
python3 sim/plugin_ui.py
python3 sim/snarksentinel_click.py
python3 sim/snarksentinel_click.py --scrape ../snarksentinel/omarchy-plugin
python3 sim/replay.py --sequence sim/out/sequence.jsonl --app sim/fixture_app.json
python3 sim/atspi.py --fixture sim/fixtures/atspi_tree.json
./scripts/nested-seat.sh start    # live nested seat only; needs Hyprland + display
```

**Test** (parity with `.github/workflows/sim.yml` job `explore`):

```bash
./scripts/nested-seat.sh smoke --config-only
python3 sim/atspi.py --fixture sim/fixtures/atspi_tree.json
python3 sim/explore.py && python3 sim/plugin_ui.py && python3 sim/snarksentinel_click.py
python3 sim/replay.py --sequence sim/out/sequence.jsonl --app sim/fixture_app.json
python3 sim/replay.py --sequence sim/out/snarksentinel/sequence.jsonl --app sim/fixtures/snarksentinel/app.json
python3 sim/snarksentinel_click.py --inject-crash; test $? -ne 0
```

**Lint** — no in-tree Python formatter; required gates:

```bash
bash scripts/scan-secrets.sh .
```

Human demo walkthrough: `DEMO.md`. Report bundle: `ctrf.json`, `junit.xml`, `findings.sarif`, `sequence.jsonl`, `screenshots/` under `sim/out/`.

## Hard prohibitions

| Never | Instead |
| --- | --- |
| Commit private keys, `*-key.pem`, `*.key`, or `.env` secrets | Generate locally; gitignore; run `bash scripts/scan-secrets.sh .` |
| Point `ydotool` or any input injection at the host Hyprland seat | Use `scripts/nested-seat.sh` and the nested seat (`docs/nested-seat.md`) |
| Depend on `xdotool` | Wayland input is `ydotool` or a virtual seat |
| Hand-write click scripts for SnarkSentinel buttons | Derive `role=button` actions from `Accessible.name` / `Button.text` (fixture or `--scrape`) |
| Make Allure or TAP a primary report format | CTRF JSON canonical, JUnit XML for CI compatibility, SARIF 2.1 for findings (`docs/standards.md`) |
| Claim a live Hyprland run is validated | The simulator is the only exercised path; say so |
| Rewrite OpenSpec / `features/*.feature` / BEADS.md to a hoped-for future | Update them only when behaviour already changed |

## Verify by change type

| Change | Check |
| --- | --- |
| Explorer / fixture walk (`sim/explore.py`, `sim/replay.py`) | `python3 sim/explore.py`; replay the written sequence |
| Plugin UI (`sim/plugin_ui.py`, `examples/status-panel/`) | `python3 sim/plugin_ui.py`; expect summon, Refresh, Close in `sim/out/plugin-sequence.jsonl` |
| SnarkSentinel click-all (`sim/snarksentinel_click.py`) | run plain and with `--inject-crash`; crash run must fail CTRF and list `oracle/crash-log` |
| AT-SPI / selectors (`sim/atspi.py`, `sim/policy.py`) | `python3 sim/atspi.py`; widget identity still maps to AT-SPI roles |
| Nested seat (`scripts/nested-seat.sh`, `seat/nested/`) | `./scripts/nested-seat.sh smoke --config-only` (CI headless: checks `seat/nested/hyprland.conf`; Hyprland binary optional) |
| Spec | matching `features/*.feature` + `openspec/specs/` still true |
| Secrets | `bash scripts/scan-secrets.sh .` passes |

## Source of truth

- Behaviour: `openspec/` (`openspec/WORKFLOW.md`, `openspec/specs/`) + `features/*.feature`
- Remaining work: `BEADS.md` + `.beads/`
- Report formats: `docs/standards.md`
- Nested seat safety: `docs/nested-seat.md`
- Plugin author contract: `docs/plugin-accessible-markers.md`
- Demo evidence: `DEMO.md`, `docs/demo/plugin-walk.html`, `LEARNINGS.md`

## House vocabulary

- Scriptless — actions are derived from the scraped UI, not replayed from a recorded script. Scripted checks live in Gherkin.
- Oracle — the check that decides pass/fail after an action (for example crash-shaped JSONL lines).
- Nested seat — a separate Hyprland instance used for input; never the host seat.
- CTRF / JUnit / SARIF — canonical report, CI export, findings export.

## Good / bad

Bad: add a shell script under `scripts/` that hard-codes SnarkSentinel button names and replays them.
Good: `python3 sim/snarksentinel_click.py` derives `role=button` from `sim/fixtures/snarksentinel/` (or `--scrape` on SnarkSentinel QML) and visits each name once.

Bad: `ydotool click …` against the host `WAYLAND_DISPLAY`.
Good: `./scripts/nested-seat.sh run -- ydotool …` inside the nested seat (`docs/nested-seat.md`).

## Borrowed patterns

- Paired Never/Instead prohibitions from ossrules.md `hard-prohibition`.
- Verify-by-change-type table from ossrules.md `verification-matrix`.
- Source-of-truth pointers from ossrules.md `single-source`.