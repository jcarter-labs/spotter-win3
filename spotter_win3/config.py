"""Persistent app configuration — ``~/.config/spotter-win3/config.json`` on
every platform, deliberately uniform rather than OS-idiomatic (spec item 9).
Operator callsign, spotter lists, filtered bands, and host list are
configuration inputs, not source constants (spec item 7).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "spotter-win3"
CONFIG_PATH = CONFIG_DIR / "config.json"


# Vetted receiving stations (RBN skimmers) for the Local/Regional radio
# group. Base callsigns only; the "-#" skimmer-node variants are added by
# filters.expand_spotters(). Regional is a strict superset of Local.
LOCAL_SPOTTERS = ["W6YX", "AK6RI-1", "N6TV"]
REGIONAL_SPOTTERS = LOCAL_SPOTTERS + [
    "K6FOD", "WA7LNW", "ND7K", "K7CO", "NG7M",
    "N7VVX", "N7TUG", "KD7EFG", "KW7MM", "KW7MM-2",
]
# Same-callsign reports within this many Hz of the first one merge into one
# label (see spot_store.SpotStore).
DEFAULT_DX_MERGE_HZ = 300


def default_spotter_lists() -> dict[str, list[str]]:
    return {"local": list(LOCAL_SPOTTERS), "regional": list(REGIONAL_SPOTTERS)}


@dataclass
class Config:
    operator_callsign: str = ""
    center_freq_mhz: float = 14.045
    bandwidth_khz: int = 50
    window_minutes: int = 10
    spotter_tier: str = "regional"  # "local" | "regional"
    cluster_profile: str = "NC7J (AR-Cluster)"
    spotter_lists: dict[str, list[str]] = field(default_factory=default_spotter_lists)
    dx_merge_hz: int = DEFAULT_DX_MERGE_HZ


def load(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    config = Config(**{**asdict(Config()), **data})
    # Configs saved before the lists were populated hold empty tiers; an
    # empty tier would filter out every spot, so fall back to the defaults.
    for tier, members in default_spotter_lists().items():
        if not config.spotter_lists.get(tier):
            config.spotter_lists[tier] = members
    return config


def save(config: Config, path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(asdict(config), f, indent=2)
    tmp_path.replace(path)
