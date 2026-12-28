#!/usr/bin/env python3
"""Regenerate `data/balance_settings.json`: server settings against the vanilla templates.

A maintenance script, like `autogen_refresh.py`. It reads an eco-ops checkout's
`configs/Configs/<Name>.original.json` (the vanilla template) and `<Name>.eco`
(the server's own file), and writes every setting whose value differs, so the
balance page has numbers to show without the app ever reading eco-ops.

    just balance-settings PATH_TO_ECO_OPS

Configs that carry a credential, a player list or the world seed never reach the
output. The file names are refused outright and a key that looks like a secret is
dropped inside any file that is let through.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "balance_settings.json"

# Network and Users hold tokens and the admin list, WorldGenerator is the world seed and shape,
# DiscordLink is a bot credential. They also stay on the cycle-roll path, not the balance one.
REFUSED = frozenset({"Network", "Users", "WorldGenerator", "DiscordLink"})
# Backup retention is housekeeping, not a number a player's game turns on.
OFF_TOPIC = frozenset({"Backup"})
SECRET_KEY = re.compile(r"token|secret|password|passwd|credential|apikey|api_key|auth", re.I)


def flatten(node: Any, path: str = "") -> dict[str, Any]:
    """Leaf values by dotted path, list items as `[n]`."""
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            out.update(flatten(value, f"{path}.{key}" if path else str(key)))
        return out
    if isinstance(node, list):
        out = {}
        for i, value in enumerate(node):
            out.update(flatten(value, f"{path}[{i}]"))
        return out
    return {path: node}


def _same(a: Any, b: Any) -> bool:
    """5 and 5.0 are one number, True and 1 are not."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def changes(vanilla: dict[str, Any], ours: dict[str, Any]) -> list[dict[str, Any]]:
    """Each setting that differs, vanilla and ours, `None` meaning the key is absent there."""
    rows = []
    for key in sorted(set(vanilla) | set(ours)):
        if SECRET_KEY.search(key):
            continue
        before, after = vanilla.get(key), ours.get(key)
        if key in vanilla and key in ours and _same(before, after):
            continue
        rows.append({"setting": key, "vanilla": before, "ours": after})
    return rows


def read_files(configs: Path) -> list[dict[str, Any]]:
    files = []
    for original in sorted(configs.glob("*.original.json")):
        name = original.name.removesuffix(".original.json")
        server = configs / f"{name}.eco"
        if name in REFUSED | OFF_TOPIC or not server.is_file():
            continue
        rows = changes(
            flatten(json.loads(original.read_text(encoding="utf-8"))),
            flatten(json.loads(server.read_text(encoding="utf-8"))),
        )
        if rows:
            files.append({"file": name, "changes": rows})
    return files


def source_of(eco_ops: Path) -> dict[str, str]:
    """The newest commit that touched the configs, which is what the page reflects."""
    out = subprocess.run(
        ["git", "-C", str(eco_ops), "log", "-1", "--format=%h %cI", "--", "configs/Configs"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    committed = datetime.fromisoformat(out[1]).astimezone(UTC)
    return {"commit": out[0], "committedAt": committed.strftime("%Y-%m-%dT%H:%M:%SZ")}


def build(eco_ops: Path) -> dict[str, Any]:
    return {
        "source": source_of(eco_ops),
        "files": read_files(eco_ops / "configs" / "Configs"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("eco_ops", type=Path, help="path to an eco-ops checkout")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    payload = build(args.eco_ops)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", "utf-8")
    total = sum(len(f["changes"]) for f in payload["files"])
    print(f"{total} settings in {len(payload['files'])} files, {payload['source']['commit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
