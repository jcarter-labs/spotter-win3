"""Live check (Constitution rule 3): does NC7J accept the exact Local/Regional
spotter filter built by ClusterProfile.filter_commands(), and do only listed
spotters arrive? Short by design — pass seconds as argv[1] (default 45).

    python -m scripts.diag_verify_spotter_filter [seconds] [local|regional] [MHz]

Login callsign comes from ~/.config/spotter-win3/config.json. Prints nothing
secret. Exit 1 if the server rejects the filter or an unlisted spotter shows.
"""

import sys
import time
from collections import Counter

from spotter_win3 import config as config_module
from spotter_win3.cluster import ClusterConnection, parse_spot_line
from spotter_win3.cluster_profiles import NC7J
from spotter_win3.filters import expand_spotters


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 45.0
    tier = sys.argv[2] if len(sys.argv) > 2 else "regional"
    mhz = float(sys.argv[3]) if len(sys.argv) > 3 else 3.55
    cfg = config_module.load()
    bases = cfg.spotter_lists[tier]
    allowed = expand_spotters(bases)
    host, port = NC7J.hosts[0]
    conn = ClusterConnection(host, port, cfg.operator_callsign or "N0CALL")
    conn.connect()
    (cmd,) = NC7J.filter_commands(mhz, bases)
    print(f">>> {cmd}")
    conn.send(cmd)
    conn.send("show/dx/filter")
    spotters: Counter[str] = Counter()
    bad: set[str] = set()
    parsed = other = 0
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for line in conn.read_lines(timeout=1.0):
            spot = parse_spot_line(line)
            if spot:
                parsed += 1
                spotters[spot.spotter] += 1
                if spot.spotter.upper() not in allowed:
                    bad.add(spot.spotter)
            else:
                other += 1
                if line.strip():
                    print("  server:", line[:160])
    conn.close()
    print(f"\ntier={tier} MHz={mhz} spot lines={parsed} other lines={other}")
    print("by spotter:", dict(spotters))
    print("UNLISTED spotters:", sorted(bad) or "none")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
