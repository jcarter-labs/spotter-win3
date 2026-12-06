"""Per-cluster filter-command dialects (spec item 7). Each profile below
was verified live against its real server before being added — see the
matching scripts/diag_<name>_*.py for the discovery/verification session:

- NC7J (AR-Cluster v6): diag_cluster_filter_fields.py,
  diag_verify_filter_command.py. Single unified mode+band filter.
- WA9PIE-2 (DXSpider): diag_wa9pie_connect.py, diag_wa9pie_filter_fields.py,
  diag_wa9pie_verify_filter.py, diag_wa9pie_verify_rbn_filter.py. DXSpider
  splits manual spots and RBN/skimmer spots into two separate filter
  classes (accept/spots and accept/rbn) — both need setting for full CW
  coverage.
- W3LPL (DXSpider): diag_w3lpl_verify.py confirmed the accept/ filter
  dialect applies, but a later live app test (diag_w3lpl_raw_lines.py)
  found zero spots arrived even with the filter accepted — W3LPL's
  banner says "CW skimmer spots are defaulted OFF", requiring a separate
  `set/skimmer cw` to enable the feed at all (accept/rbn only restricts
  what's shown among spots already being sent). WA9PIE-2 apparently
  defaults skimmer on despite being the same software — a per-server
  sysop default, not something to rely on — so `set/skimmer cw` was
  added to the shared DXSpider dialect for both. Verified live
  (diag_w3lpl_skimmer_enable.py): a real spot (WU8T spotting AA5JF,
  14037.5 CW) arrived only after adding it.
- W4MYA (CC-Cluster v3.397): an initial pass (diag_w4mya_connect.py,
  diag_w4mya_filter_fields.py, diag_w4mya_try_commands.py) found "help
  filter"/"help set" both error and three guessed command syntaxes all
  failed, and correctly stopped per Constitution rule 10 rather than
  guess a fourth time. CC-Cluster's real syntax turned out to be
  documented, just not discoverable via in-band help: the CC User
  Manual (VE7CC's own client software, https://www.g4ifb.com/
  CC_User_Manual.pdf, Appendix B/C) documents `SET/FILTER DXBM/REJECT
  <slot,...>`, where each slot names a band+mode segment (e.g.
  "20-RTTY", "40-SSB") rather than mode alone — there is no bare
  "mode=CW" command. Verified live (diag_w4mya_dxbm_filter.py):
  rejecting every non-CW slot across all HF bands leaves only CW spots
  flowing, confirmed by observing real post-filter traffic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

_BAND_EDGES_MHZ = {
    "160": (1.8, 2.0),
    "80": (3.5, 4.0),
    "60": (5.06, 5.45),
    "40": (7.0, 7.3),
    "30": (10.1, 10.15),
    "20": (14.0, 14.35),
    "17": (18.068, 18.168),
    "15": (21.0, 21.45),
    "12": (24.89, 24.99),
    "10": (28.0, 29.7),
}

_DXSPIDER_BAND_LABELS = {band: f"{band}m" for band in _BAND_EDGES_MHZ}


def band_for_freq_mhz(freq_mhz: float) -> str:
    for band, (low, high) in _BAND_EDGES_MHZ.items():
        if low <= freq_mhz <= high:
            return band
    raise ValueError(f"{freq_mhz} MHz is not within a known HF amateur band")


# (center MHz, spotter names or None) -> commands
FilterDialect = Callable[[float, "list[str] | None"], list[str]]


def _ar_cluster_dialect(freq_mhz: float, spotters: list[str] | None = None) -> list[str]:
    band = band_for_freq_mhz(freq_mhz)
    if not spotters:
        return [f"set dx filter mode = cw and band = {band}"]
    # No NOT SKIMDUPE: NC7J marks skimmer dupes across the whole node
    # *before* the spotter list applies, so an out-of-tier skimmer that
    # reports first would make every later in-tier report a "dupe" and
    # the station would never show. The store merges repeats instead.
    # UNVERIFIED in this repo until scripts/diag_verify_spotter_filter.py
    # has been run live (clause syntax is from spotter-win4-port).
    names = ",".join(name for base in spotters for name in (base, f"{base}-#"))
    return [
        f"set dx filter skimmer and skimwpm > 0 and not skimbusted "
        f"and mode = cw and band = {band} and spotter = [{names}]"
    ]


def _dxspider_dialect(freq_mhz: float, spotters: list[str] | None = None) -> list[str]:
    # spotters ignored: no verified server-side spotter clause; the
    # client-side tier check in App._handle_spot is authoritative.
    band = band_for_freq_mhz(freq_mhz)
    label = _DXSPIDER_BAND_LABELS[band]
    return [
        # DXSpider skimmer/RBN spots can default OFF per-server (W3LPL's
        # banner says so explicitly; WA9PIE-2 apparently defaults it on
        # despite being the same software — a sysop-configured default,
        # not something to rely on). accept/rbn alone got accepted with
        # no error but delivered zero spots until this was also sent.
        "set/skimmer cw",
        f"accept/spots on {label}/cw",
        f"accept/rbn on {label}/cw",
    ]


# CC-Cluster's DXBM filter has no bare "mode = CW" command — it only
# understands band+mode segments ("20-RTTY", "40-SSB", etc, per the CC
# User Manual Appendix C). CW-only is achieved by rejecting every other
# segment across all recognized HF bands; this list doesn't depend on
# the current band, so the same command is returned regardless of
# freq_mhz (still validated for consistency with the other dialects).
_CC_CLUSTER_NON_CW_SLOTS = (
    "160-SSB",
    "80-RTTY", "80-SSB",
    "60-SSB",
    "40-RTTY", "40-SSB",
    "30-RTTY",
    "20-RTTY", "20-SSB",
    "17-RTTY", "17-SSB",
    "15-RTTY", "15-SSB",
    "12-RTTY", "12-SSB",
    "10-RTTY", "10-SSB",
)


def _cc_cluster_dialect(freq_mhz: float, spotters: list[str] | None = None) -> list[str]:
    # spotters ignored — client-side tier check only (see _dxspider_dialect).
    band_for_freq_mhz(freq_mhz)  # raises ValueError out-of-band, for consistency
    return ["SET/FILTER DXBM/REJECT " + ",".join(_CC_CLUSTER_NON_CW_SLOTS)]


@dataclass(frozen=True)
class ClusterProfile:
    name: str
    hosts: tuple[tuple[str, int], ...]
    cw_trustworthy: bool
    _dialect: FilterDialect

    def filter_commands(
        self, center_freq_mhz: float, spotters: list[str] | None = None
    ) -> list[str]:
        """All commands this profile needs sent for a band or tier change.
        Use this, not filter_command(), for anything issuing more than one
        command (e.g. DXSpider's separate spots/rbn filters). ``spotters``
        are base callsigns; only dialects with a verified server-side
        spotter clause use them (NC7J)."""
        return self._dialect(center_freq_mhz, spotters)

    def filter_command(self, center_freq_mhz: float) -> str:
        """Single-command convenience wrapper — preserved for backward
        compatibility with NC7J's original one-command API. Returns the
        first command, or "" if the profile issues none."""
        commands = self.filter_commands(center_freq_mhz)
        return commands[0] if commands else ""


NC7J = ClusterProfile(
    name="NC7J (AR-Cluster)",
    hosts=(("dxc.nc7j.com", 7373),),
    cw_trustworthy=True,
    _dialect=_ar_cluster_dialect,
)

WA9PIE2 = ClusterProfile(
    name="WA9PIE-2 (DXSpider)",
    hosts=(("dxc.wa9pie.net", 8000),),
    cw_trustworthy=True,
    _dialect=_dxspider_dialect,
)

W3LPL = ClusterProfile(
    name="W3LPL (DXSpider)",
    hosts=(("w3lpl.net", 7373),),
    cw_trustworthy=True,
    _dialect=_dxspider_dialect,
)

W4MYA = ClusterProfile(
    name="W4MYA (CC-Cluster)",
    hosts=(("dxc.w4mya.us", 7373),),
    cw_trustworthy=True,
    _dialect=_cc_cluster_dialect,
)

PROFILES: dict[str, ClusterProfile] = {
    p.name: p for p in (NC7J, WA9PIE2, W3LPL, W4MYA)
}
DEFAULT_PROFILE = NC7J
