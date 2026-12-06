"""Client-side spot filtering: spotter-tier matching, and the CW
mode-check fallback for profiles that don't mark server-side filtering as
trustworthy (masterplan spec item 7).
"""

from __future__ import annotations

from spotter_win3.cluster import Spot


def expand_spotters(bases: list[str]) -> set[str]:
    """Each base call plus its "-#" RBN skimmer-node variant, upper-cased."""
    names = {b.upper() for b in bases}
    return names | {f"{n}-#" for n in names}


def matches_spotter_tier(spotter: str, tier_members: set[str]) -> bool:
    """``tier_members`` holds the vetted spotter callsigns for a tier
    (case-insensitive; -# skimmer-node suffixes are their own entries)."""
    return spotter.upper() in {s.upper() for s in tier_members}


def is_cw_mode(spot: Spot) -> bool:
    """Client-side authoritative fallback for profiles that don't mark
    server-side CW filtering as trustworthy (spec item 7)."""
    return "CW" in spot.comment.upper().split()
