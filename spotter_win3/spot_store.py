"""In-memory spot store keyed by (call, band, feed) so cluster and POTA
spots never evict each other (Tech item 2).

Cluster spots also *merge*: reports of the same call on the same band within
``merge_khz`` of the entry's first frequency join one label and keep the
latest report per spotter. A report beyond the tolerance is a QSY and moves
the label. This replaces the old blind 2-minute call+band suppression, which
dropped in-tier reports (and their fade refresh) after the first sighting.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from spotter_win3.config import DEFAULT_DX_MERGE_HZ


@dataclass
class StoredSpot:
    dx_call: str
    band: str
    feed: str  # "cluster" | "pota"
    freq_khz: float
    spotter: str
    comment: str
    first_seen: float
    last_seen: float
    # Anchor for merge tolerance, so small offsets can't hide a QSY.
    first_khz: float = 0.0
    # Latest report per (upper-case) spotter: spotter -> (freq_khz, comment, t)
    reports: dict[str, tuple[float, str, float]] = field(default_factory=dict)


@dataclass
class Counts:
    unique: int = 0   # new labels, including QSY moves
    merged: int = 0   # repeats folded into an existing label


class SpotStore:
    def __init__(self, merge_hz: float = DEFAULT_DX_MERGE_HZ) -> None:
        self._spots: dict[tuple[str, str, str], StoredSpot] = {}
        self._merge_khz = merge_hz / 1000.0
        self.counts = Counts()

    def upsert(
        self,
        dx_call: str,
        band: str,
        feed: str,
        freq_khz: float,
        spotter: str,
        comment: str,
        now: float | None = None,
    ) -> str:
        """Returns "new" (new label or QSY move: layout changed), "merged"
        (existing label refreshed in place) or "updated" (non-cluster)."""
        now = time.monotonic() if now is None else now
        key = (dx_call, band, feed)
        existing = self._spots.get(key)
        report = (freq_khz, comment, now)

        if existing and feed != "cluster":
            existing.freq_khz = freq_khz
            existing.spotter = spotter
            existing.comment = comment
            existing.last_seen = now
            return "updated"

        if existing and abs(freq_khz - existing.first_khz) <= self._merge_khz:
            existing.freq_khz = freq_khz
            existing.spotter = spotter
            existing.comment = comment
            existing.last_seen = now
            existing.reports[spotter.upper()] = report
            self.counts.merged += 1
            return "merged"

        # New label, or a QSY beyond tolerance: restart the entry there.
        self._spots[key] = StoredSpot(
            dx_call=dx_call, band=band, feed=feed, freq_khz=freq_khz,
            spotter=spotter, comment=comment, first_seen=now, last_seen=now,
            first_khz=freq_khz, reports={spotter.upper(): report},
        )
        self.counts.unique += 1
        return "new"

    def prune(self, horizon_seconds: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        cutoff = now - horizon_seconds
        for key in [k for k, s in self._spots.items() if s.last_seen < cutoff]:
            del self._spots[key]

    def spots_for_feed(
        self, feed: str, spotters: set[str] | None = None, now: float | None = None
    ) -> list[StoredSpot]:
        """``spotters`` (upper-case, cluster feed only) restricts the view to
        labels with a report from one of them; the copy's ``last_seen`` and
        frequency come from that subset, so out-of-tier reports neither show
        a label nor refresh its fade after a Regional -> Local switch."""
        spots = [s for s in self._spots.values() if s.feed == feed]
        if spotters is None or feed != "cluster":
            return spots
        out = []
        for s in spots:
            mine = [r for sp, r in s.reports.items() if sp in spotters]
            if not mine:
                continue
            freq, comment, seen = max(mine, key=lambda r: r[2])
            out.append(replace(s, freq_khz=freq, comment=comment, last_seen=seen))
        return out

    def __len__(self) -> int:
        return len(self._spots)
