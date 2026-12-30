#!/usr/bin/env python3
"""Install the Snail Agent CNC capability library into an OpenCode workspace.

Copies skills and plugins into <config_dir>/skills and merges local MCP server
entries from integrations/catalog/*.json into <config_dir>/opencode.json.

Zero runtime dependencies: Python 3.9+ standard library only.

Example:
    python scripts/install_capabilities.py --config-dir ~/.config/opencode
    python scripts/install_capabilities.py --workspace /workspace --config-dir /home/agent/.config/opencode
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
PLUGINS_DIR = REPO_ROOT / "plugins"
CATALOG_DIR = REPO_ROOT / "integrations" / "catalog"

DEFAULT_CONFIG_DIR = Path.home() / ".config" / "opencode"


def _copy_tree(source: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)


def install_skills(config_dir: Path, workspace: Path | None) -> list[str]:
    installed: list[str] = []
    skills_target = config_dir / "skills"
    skills_target.mkdir(parents=True, exist_ok=True)

    for base in (SKILLS_DIR, PLUGINS_DIR):
        if not base.is_dir():
            continue
        for entry in sorted(base.iterdir()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if not (entry / "SKILL.md").is_file():
                continue
            _copy_tree(entry, skills_target / entry.name)
            installed.append(entry.name)

    if workspace is not None:
        workspace.mkdir(parents=True, exist_ok=True)
        plugins_target = workspace / "plugins"
        if plugins_target.exists():
            shutil.rmtree(plugins_target)
        if PLUGINS_DIR.is_dir():
            shutil.copytree(
                PLUGINS_DIR,
                plugins_target,
                ignore=shutil.ignore_patterns(".*"),
            )
        for base in (SKILLS_DIR, PLUGINS_DIR):
            if not base.is_dir():
                continue
            for entry in sorted(base.iterdir()):
                if entry.is_dir() and (entry / "SKILL.md").is_file():
                    _copy_tree(entry, workspace / ".opencode" / "skills" / entry.name)

    return installed


def _resolve_command(command: str) -> str:
    if shutil.which(command) is not None:
        return command
    if command == "python" and shutil.which("python3") is not None:
        return "python3"
    return command


def _mcp_entry(entry: dict[str, Any], include_hosted: bool) -> dict[str, Any] | None:
    options = entry.get("connectionOptions", [])
    local = next((opt for opt in options if opt.get("id") not in {"hosted"}), None)
    if local is None:
        return None
    transport = local.get("transport", {})
    kind = transport.get("kind")
    if kind == "stdio":
        command = transport.get("command")
        args = transport.get("args", [])
        if not command:
            return None
        mcp_entry: dict[str, Any] = {
            "type": "local",
            "command": [_resolve_command(command), *args],
        }
        protocol = transport.get("protocol")
        if isinstance(protocol, str) and protocol:
            mcp_entry["protocol"] = protocol
        return mcp_entry
    if kind == "shttp":
        if not include_hosted:
            return None
        url = transport.get("url")
        if not url:
            return None
        return {"type": "remote", "url": url, "enabled": True}
    return None


def write_opencode_config(config_dir: Path, include_hosted: bool = False) -> dict[str, str]:
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "opencode.json"
    config: dict[str, Any] = {}
    if config_path.is_file():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                config = loaded
        except json.JSONDecodeError:
            print(f"[warning] {config_path} is not valid JSON; leaving it unchanged", file=sys.stderr)
            return {}

    mcp = config.get("mcp")
    if not isinstance(mcp, dict):
        mcp = {}
    servers = mcp.get("servers") if isinstance(mcp.get("servers"), dict) else {}
    for key in list(mcp.keys()):
        if key in {"servers", "timeout"}:
            continue
        value = mcp[key]
        if isinstance(value, dict) and value.get("type") in {"local", "remote"}:
            servers.setdefault(key, value)
            mcp.pop(key, None)
    mcp["servers"] = servers

    added: dict[str, str] = {}
    for path in sorted(CATALOG_DIR.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry_id = entry.get("id") or path.stem
        mcp_entry = _mcp_entry(entry, include_hosted)
        if mcp_entry is None:
            continue
        transport = next(
            (opt.get("transport", {}) for opt in entry.get("connectionOptions", []) if opt.get("id") != "hosted"),
            {},
        )
        config_key = transport.get("serverName") or entry_id
        command = mcp_entry.get("command")
        if command:
            executable = shutil.which(command[0])
            if executable is None:
                servers.pop(config_key, None)
                added[config_key] = f"{' '.join(command)} (未检测到 {command[0]}，已跳过)"
                continue
            servers[config_key] = mcp_entry
            added[config_key] = " ".join(command)
        else:
            servers[config_key] = mcp_entry
            added[config_key] = str(mcp_entry.get("url"))

    config["mcp"] = mcp
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="install_capabilities.py",
        description="Install Snail Agent CNC skills, plugins, and MCP config into an OpenCode workspace.",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=DEFAULT_CONFIG_DIR,
        help="OpenCode config directory (default: ~/.config/opencode).",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Optional project workspace to receive .opencode/skills and plugins.",
    )
    parser.add_argument(
        "--include-hosted",
        action="store_true",
        help="Also write remote hosted MCP entries, for example the hosted FabRouter endpoint.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print actions without writing files.")
    args = parser.parse_args(argv)

    if args.dry_run:
        print(f"Would install skills to {args.config_dir / 'skills'}")
        print(f"Would merge MCP config into {args.config_dir / 'opencode.json'}")
        if args.workspace:
            print(f"Would install workspace copy under {args.workspace}")
        return 0

    installed = install_skills(args.config_dir, args.workspace)
    added = write_opencode_config(args.config_dir, args.include_hosted)
    print(f"Installed {len(installed)} skills into {args.config_dir / 'skills'}: {', '.join(installed)}")
    print(f"Configured MCP servers in {args.config_dir / 'opencode.json'}:")
    for name in sorted(added):
        print(f"  - {name}: {added[name]}")
    if args.workspace:
        print(f"Copied plugins and project skills into {args.workspace}")
    print("Restart or reload the OpenCode/OpenChamber session to pick up new skills and MCP servers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
