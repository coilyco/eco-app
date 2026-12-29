#!/usr/bin/env python3
"""Regenerate `data/balance_recipes.json`: recipes the server changed, read from file diffs.

A maintenance script beside `balance_settings.py`, with the same stamp (the eco-ops commit the rows
reflect). It never reads the running server, so the page shows rows whether or not the modded
export is current (COI-5591, COI-6241).

    just balance-recipes PATH_TO_ECO_OPS --vanilla PATH_TO_ECO_SERVER_INSTALL

Two comparisons, both parsed with the same AutoGen parser the vanilla index comes from:

* `mods/Mods/UserCode/AutoGen/<path>.override.cs` against the base game's
  `Mods/__core__/AutoGen/<path>.cs` at the same path.
* any other `.cs` file under `mods/Mods/UserCode` against that file as first committed to
  eco-ops, which is the mod as imported. A file only ever committed once has nothing to compare.

A recipe whose ingredients, products, byproducts, labor, craft time or skill gate differ becomes a
row, and a recipe the baseline lacks does not. Rows carry numbers and names from the game's own
files, never a path or a commit message.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from eco_mcp_app.autogen import build_index_from_autogen
from eco_mcp_app.balance import SERVER_OVERRIDE, changed_fields, recipe_side
from eco_mcp_app.recipes import Recipe

OUTPUT = Path(__file__).resolve().parent.parent / "data" / "balance_recipes.json"
USER_CODE = "mods/Mods/UserCode"
AUTOGEN = f"{USER_CODE}/AutoGen"
VANILLA_AUTOGEN = Path("Mods/__core__/AutoGen")
OVERRIDE_SUFFIX = ".override.cs"
# What the baseline column reads for each kind of row.
BASE_GAME = "base game"
AS_IMPORTED = "as imported"


def git(eco_ops: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(eco_ops), *args], check=True, capture_output=True, text=True
    ).stdout


def source_of(eco_ops: Path) -> dict[str, str]:
    """The newest commit that touched the mod sources, which is what the page reflects."""
    out = git(eco_ops, "log", "-1", "--format=%h %cI", "--", USER_CODE).split()
    committed = datetime.fromisoformat(out[1]).astimezone(UTC)
    return {"commit": out[0], "committedAt": committed.strftime("%Y-%m-%dT%H:%M:%SZ")}


def first_commits(eco_ops: Path) -> dict[str, str]:
    """Each file's first commit, the version a mod arrived as."""
    out = git(
        eco_ops, "log", "--diff-filter=A", "--name-only", "--format=commit %H", "--", USER_CODE
    )
    first: dict[str, str] = {}
    commit = ""
    # Newest first, so the last commit a path is added in is its oldest.
    for line in out.splitlines():
        if line.startswith("commit "):
            commit = line.removeprefix("commit ")
        elif line.endswith(".cs"):
            first[line] = commit
    return first


def recipes_in(text: str, scratch: Path) -> dict[str, Recipe]:
    """Parse one source file as its own AutoGen tree, so variants fold against their own family."""
    for old in scratch.glob("*.cs"):
        old.unlink()
    (scratch / "file.cs").write_text(text, encoding="utf-8")
    index = build_index_from_autogen(scratch, source="balance_recipes")
    return {r.name: r for r in index.recipes}


def mod_of(path: str) -> str:
    parts = PurePosixPath(path).relative_to(USER_CODE).parts
    # A group shares one baseline: AutoGen overrides read the base game, a mod folder its import.
    return SERVER_OVERRIDE if parts[0] == "AutoGen" else parts[0]


def vanilla_twin(path: str, vanilla: Path) -> Path:
    relative = PurePosixPath(path).relative_to(AUTOGEN).as_posix()
    return vanilla / VANILLA_AUTOGEN / (relative.removesuffix(OVERRIDE_SUFFIX) + ".cs")


def rows_for(path: str, before: str, after: str, scratch: Path, baseline: str) -> list[dict]:
    if before == after:
        return []
    base = recipes_in(before, scratch)
    rows = []
    for name, recipe in recipes_in(after, scratch).items():
        ours = recipe_side(recipe)
        row: dict[str, Any] = {
            "recipe": name,
            "displayName": recipe.display_name,
            "mod": mod_of(path),
            "baseline": baseline,
            "ours": ours,
        }
        original = base.get(name)
        # A recipe the baseline never had is the mod growing, not a number moving.
        if original is None:
            continue
        before_side = recipe_side(original)
        if fields := changed_fields(before_side, ours):
            rows.append({**row, "vanilla": before_side, "fields": fields})
    return rows


def build(eco_ops: Path, vanilla: Path) -> dict[str, Any]:
    tracked = [p for p in git(eco_ops, "ls-files", USER_CODE).splitlines() if p.endswith(".cs")]
    first = first_commits(eco_ops)
    rows: list[dict] = []
    skipped: list[str] = []
    with tempfile.TemporaryDirectory(prefix="balance-recipes-") as tmp:
        scratch = Path(tmp)
        for path in tracked:
            after = git(eco_ops, "show", f"HEAD:{path}")
            if path.startswith(AUTOGEN + "/") and path.endswith(OVERRIDE_SUFFIX):
                twin = vanilla_twin(path, vanilla)
                if not twin.is_file():
                    skipped.append(path)
                    continue
                rows += rows_for(
                    path, twin.read_text(encoding="utf-8-sig"), after, scratch, BASE_GAME
                )
            elif path in first:
                before = git(eco_ops, "show", f"{first[path]}:{path}")
                rows += rows_for(path, before, after, scratch, AS_IMPORTED)
    if skipped:
        print(f"no base game file for {len(skipped)} overrides: {skipped[:5]}", file=sys.stderr)
    # The rare recipe a file defines twice, or two files define, keeps its last row.
    unique = {(r["mod"], r["recipe"]): r for r in rows}
    ordered = sorted(unique.values(), key=lambda r: (r["mod"].lower(), r["displayName"].lower()))
    return {"source": source_of(eco_ops), "recipes": ordered}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("eco_ops", type=Path, help="path to an eco-ops checkout")
    parser.add_argument("--vanilla", type=Path, required=True, help="a dedicated-server install")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    payload = build(args.eco_ops, args.vanilla)
    args.output.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(f"{len(payload['recipes'])} recipes, {payload['source']['commit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
