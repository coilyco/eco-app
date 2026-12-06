"""Mock data shaped like what the Eco mod will eventually return.

Each player has learned specialties, a last-seen timestamp, and literal Eco
demographic role memberships. The legacy activity window remains available to
other API consumers, while Jobs coverage uses the union of the "Active" and
"Long Term" roles.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from eco_mcp_app.crafting import prettify_eco_name
from eco_mcp_app.recipes import load_recipe_index

ACTIVE_WINDOW_DAYS = int(os.getenv("ACTIVE_WINDOW_DAYS", "7"))


def _now() -> datetime:
    return datetime.now(UTC)


def is_active(last_seen: datetime | None, now: datetime | None = None) -> bool:
    if last_seen is None:
        return False
    cutoff = (now or _now()) - timedelta(days=ACTIVE_WINDOW_DAYS)
    return last_seen >= cutoff


@dataclass(frozen=True)
class PlayerSpecialty:
    player: str
    specialty: str
    level: int  # 0 means not learned; we only store learned rows in mock data
    last_seen: datetime | None  # None = never logged in
    roles: frozenset[str] = frozenset()

    @property
    def active(self) -> bool:
        return is_active(self.last_seen)

    @property
    def covered(self) -> bool:
        return bool(self.roles & {"Active", "Long Term"})


# Survivalist holds only Self Improvement, which every citizen has (eco-app#94).
_UNIVERSAL_PROFESSION = "SurvivalistSkill"


def profession_specialties() -> dict[str, list[str]]:
    """Profession -> specialty display names, from the recipe index.

    The same source the /jobs skill trees read, so a server's modded specialties
    land under its own professions instead of a list typed here.
    """
    skills = load_recipe_index().skills
    labels = {s["name"]: s["displayName"] for s in skills}
    out: dict[str, list[str]] = {}
    for skill in skills:
        root = skill.get("profession")
        if root and root != _UNIVERSAL_PROFESSION:
            label = labels.get(root) or prettify_eco_name(root)
            out.setdefault(label, []).append(skill["displayName"])
    return out


def _build_mock_rows() -> list[PlayerSpecialty]:
    """Build mock rows with `last_seen` values relative to now.

    Recomputed at module import; close enough for a dev dataset. Mix recent
    (within 7 days), stale (> 7 days), and never-logged-in players so the
    active filter has something to do.
    """
    now = _now()
    last_seen_by_player: dict[str, datetime | None] = {
        "coilysiren": now - timedelta(hours=2),
        "ekans": now - timedelta(days=1),
        "redwood": now - timedelta(days=30),
        "salt": now - timedelta(days=2),
        "quill": now - timedelta(days=4),
        "hammerhand": now - timedelta(days=6),
        "voltaic": now - timedelta(days=20),
        "fernweh": now - timedelta(hours=12),
        "ore-ge": now - timedelta(days=3),
        "tinkerbell": None,
    }
    roles_by_player: dict[str, frozenset[str]] = {
        "coilysiren": frozenset({"Active", "Long Term"}),
        "ekans": frozenset({"Active"}),
        "redwood": frozenset({"Long Term"}),
        "salt": frozenset(),
        "quill": frozenset({"Long Term"}),
        "hammerhand": frozenset(),
        "voltaic": frozenset({"Long Term"}),
        "fernweh": frozenset({"Active"}),
        "ore-ge": frozenset({"Active", "Long Term"}),
        "tinkerbell": frozenset(),
    }

    rows_by_player: dict[str, list[tuple[str, int]]] = {
        "coilysiren": [("Carpentry", 5), ("Composites", 3), ("Shipwright", 2)],
        "ekans": [("Carpentry", 4), ("Logging", 1), ("Mining", 6)],
        "redwood": [("Glassworking", 5), ("Masonry", 2), ("Pottery", 3)],
        "salt": [("Campfire Cooking", 4), ("Baking", 2), ("Farming", 5), ("Gathering", 3)],
        "quill": [("Paper Milling", 4), ("Milling", 2)],
        "hammerhand": [("Masonry", 5), ("Pottery", 4), ("Advanced Masonry", 3)],
        "voltaic": [("Mechanics", 5), ("Electronics", 4), ("Industry", 2)],
        "fernweh": [("Farming", 3), ("Fertilizers", 2), ("Hunting", 4), ("Butchery", 3)],
        "ore-ge": [("Smelting", 5), ("Advanced Smelting", 3), ("Blacksmith", 2)],
        "tinkerbell": [("Tailoring", 4)],
    }

    rows: list[PlayerSpecialty] = []
    for player, specialties in rows_by_player.items():
        last_seen = last_seen_by_player[player]
        for specialty, level in specialties:
            rows.append(
                PlayerSpecialty(player, specialty, level, last_seen, roles_by_player[player])
            )
    return rows


_MOCK_ROWS: list[PlayerSpecialty] = _build_mock_rows()


def all_rows() -> list[PlayerSpecialty]:
    return list(_MOCK_ROWS)


@dataclass(frozen=True)
class ProfessionStat:
    profession: str
    active: int
    covered: int
    total: int
    players: list[str]


def profession_stats(rows: list[PlayerSpecialty] | None = None) -> list[ProfessionStat]:
    """Per-profession counts: active (>=1 active learned specialty) / total (any learned)."""
    source = _MOCK_ROWS if rows is None else rows
    stats: list[ProfessionStat] = []
    for profession, specialties in profession_specialties().items():
        specialty_set = set(specialties)
        scoped = [r for r in source if r.specialty in specialty_set]
        players_all = {r.player for r in scoped}
        players_active = {r.player for r in scoped if r.active}
        players_covered = {r.player for r in scoped if r.covered}
        stats.append(
            ProfessionStat(
                profession=profession,
                active=len(players_active),
                covered=len(players_covered),
                total=len(players_all),
                players=sorted(players_all),
            )
        )
    stats.sort(key=lambda s: (-s.total, s.profession))
    return stats


@dataclass(frozen=True)
class PlayerView:
    name: str
    active: bool
    roles: list[str]
    specialties: list[PlayerSpecialty]


def players(rows: list[PlayerSpecialty] | None = None) -> list[PlayerView]:
    source = _MOCK_ROWS if rows is None else rows
    by_player: dict[str, list[PlayerSpecialty]] = {}
    for r in source:
        by_player.setdefault(r.player, []).append(r)
    out: list[PlayerView] = []
    for name, player_rows in by_player.items():
        out.append(
            PlayerView(
                name=name,
                active=any(r.active for r in player_rows),
                roles=sorted({role for row in player_rows for role in row.roles}),
                specialties=sorted(player_rows, key=lambda r: r.specialty),
            )
        )
    out.sort(key=lambda p: (not p.active, p.name))
    return out


@dataclass(frozen=True)
class SpecialtyHolder:
    player: str
    level: int
    active: bool
    roles: list[str]


@dataclass(frozen=True)
class SpecialtyView:
    name: str
    profession: str
    active: int  # holders flagged active
    covered: int  # holders in Eco's Active or Long Term demographics
    total: int
    holders: list[SpecialtyHolder]  # sorted: active first, then level desc


def _specialty_to_profession() -> dict[str, str]:
    return {s: prof for prof, specs in profession_specialties().items() for s in specs}


def specialties(rows: list[PlayerSpecialty] | None = None) -> list[SpecialtyView]:
    """The inverse of players(): per specialty, who holds it and at what level."""
    source = _MOCK_ROWS if rows is None else rows
    prof_of = _specialty_to_profession()
    by_spec: dict[str, list[PlayerSpecialty]] = {}
    for r in source:
        by_spec.setdefault(r.specialty, []).append(r)
    out: list[SpecialtyView] = []
    for spec, spec_rows in by_spec.items():
        holders = sorted(
            (SpecialtyHolder(r.player, r.level, r.active, sorted(r.roles)) for r in spec_rows),
            key=lambda h: (not bool(set(h.roles) & {"Active", "Long Term"}), -h.level, h.player),
        )
        out.append(
            SpecialtyView(
                name=spec,
                profession=prof_of.get(spec, "Other"),
                active=sum(1 for h in holders if h.active),
                covered=sum(1 for h in holders if set(h.roles) & {"Active", "Long Term"}),
                total=len(holders),
                holders=holders,
            )
        )
    out.sort(key=lambda s: (s.profession, s.name))
    return out
