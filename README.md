# Keynote MCP

A local macOS MCP server for inspecting, editing, and polishing Apple Keynote decks.

It focuses on two presentation QA jobs:

- **Build continuity:** detects drift in objects that persist across progressive duplicate-slide builds.
- **Accessibility:** checks text contrast and common color-vision deficiencies.

## Requirements

- macOS with Keynote installed
- Python 3.8+
- Accessibility and Automation permission for your terminal/Claude Code to control Keynote

## Install

```bash
git clone <your-repository-url>
cd keynote-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Open Keynote, then start the server:

```bash
.venv/bin/python start_server.py
```

## Claude Code

This repository includes a project-scoped `.mcp.json`. After installing dependencies:

```bash
claude
```

Approve the project MCP server when prompted, then run `/mcp` to confirm `keynote` is connected.

To add it manually instead:

```bash
claude mcp add --transport stdio --scope project keynote -- \
  "$PWD/.venv/bin/python" "$PWD/start_server.py"
```

## Cleanup tools

| Tool | Purpose |
|---|---|
| `inspect_deck` | Read slides, objects, geometry, text styles, and skipped state. |
| `audit_continuity` | Preview drift across persistent objects in adjacent build slides. |
| `apply_continuity_cleanup` | Back up, apply high-confidence fixes, save, and verify. |
| `audit_accessibility` | Check contrast and simulate common color-vision deficiencies. |

Example:

> Inspect the open deck. Preserve all build slides and content. Audit continuity and accessibility, show me the proposed fixes, then apply only high-confidence alignment fixes.

## Safety

- Audits are read-only.
- Cleanup plans expire if objects change.
- Automatic cleanup creates a timestamped backup.
- Similar slides are treated as possible progressive builds, not duplicates to remove.

## Test

```bash
PYTHONPATH=. .venv/bin/pytest -q
```

MIT licensed. Based on [easychen/keynote-mcp](https://github.com/easychen/keynote-mcp).
