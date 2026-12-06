import unittest

from spotter_win3.spot_store import SpotStore


class SpotStoreTests(unittest.TestCase):
    def test_upsert_and_len(self):
        store = SpotStore()
        store.upsert("N7BBQ", "20", "cluster", 14040.0, "N6TV-#", "CW 12 dB", now=0.0)
        self.assertEqual(len(store), 1)

    def test_same_key_updates_not_duplicates(self):
        store = SpotStore()
        store.upsert("N7BBQ", "20", "cluster", 14040.0, "N6TV-#", "CW 12 dB", now=0.0)
        store.upsert("N7BBQ", "20", "cluster", 14040.1, "N6TV-#", "CW 14 dB", now=5.0)
        self.assertEqual(len(store), 1)
        spot = store.spots_for_feed("cluster")[0]
        self.assertEqual(spot.freq_khz, 14040.1)
        self.assertEqual(spot.last_seen, 5.0)

    def test_cluster_and_pota_do_not_evict_each_other(self):
        store = SpotStore()
        store.upsert("N7BBQ", "20", "cluster", 14040.0, "N6TV-#", "CW", now=0.0)
        store.upsert("N7BBQ", "20", "pota", 14040.0, "", "", now=0.0)
        self.assertEqual(len(store), 2)

    def test_prune_removes_stale_entries_only(self):
        store = SpotStore()
        store.upsert("OLD", "20", "cluster", 14040.0, "X", "", now=0.0)
        store.upsert("NEW", "20", "cluster", 14040.0, "X", "", now=100.0)
        store.prune(horizon_seconds=60, now=100.0)
        calls = {s.dx_call for s in store.spots_for_feed("cluster")}
        self.assertEqual(calls, {"NEW"})

    def test_spots_for_feed_filters_by_feed(self):
        store = SpotStore()
        store.upsert("A", "20", "cluster", 14040.0, "X", "", now=0.0)
        store.upsert("B", "20", "pota", 14040.0, "", "", now=0.0)
        self.assertEqual([s.dx_call for s in store.spots_for_feed("cluster")], ["A"])
        self.assertEqual([s.dx_call for s in store.spots_for_feed("pota")], ["B"])


if __name__ == "__main__":
    unittest.main()


class MergeTests(unittest.TestCase):
    def _store(self):
        return SpotStore(merge_hz=300)

    def test_first_report_shows_then_later_reports_merge(self):
        s = self._store()
        self.assertEqual(s.upsert("KL7HDS/6", "20", "cluster", 14038.0, "N7TUG", "CW", now=0), "new")
        for t, sp in ((10, "NG7M"), (20, "K7CO"), (30, "ND7K")):
            self.assertEqual(s.upsert("KL7HDS/6", "20", "cluster", 14038.1, sp, "CW", now=t), "merged")
        self.assertEqual(len(s), 1)
        self.assertEqual((s.counts.unique, s.counts.merged), (1, 3))
        self.assertEqual(s.spots_for_feed("cluster")[0].last_seen, 30)

    def test_merge_refreshes_fade_beyond_old_two_minute_window(self):
        s = self._store()
        s.upsert("A", "20", "cluster", 14040.0, "N6TV", "CW", now=0)
        s.upsert("A", "20", "cluster", 14040.0, "N6TV", "CW", now=500)  # old cache: suppressed
        s.prune(600, now=1000)  # only survives if the repeat refreshed last_seen
        self.assertEqual(len(s), 1)

    def test_tolerance_edges_anchor_on_first_frequency(self):
        s = self._store()
        s.upsert("A", "20", "cluster", 14040.000, "X", "", now=0)
        self.assertEqual(s.upsert("A", "20", "cluster", 14040.299, "X", "", now=1), "merged")
        # 0.4 kHz from the first, though only 0.101 from the last: still a QSY
        self.assertEqual(s.upsert("A", "20", "cluster", 14040.400, "X", "", now=2), "new")
        self.assertEqual(s.spots_for_feed("cluster")[0].freq_khz, 14040.400)

    def test_qsy_moves_label_and_resets_reports(self):
        s = self._store()
        s.upsert("A", "20", "cluster", 14040.0, "X", "", now=0)
        s.upsert("A", "20", "cluster", 14045.0, "Y", "", now=5)
        (spot,) = s.spots_for_feed("cluster")
        self.assertEqual((spot.freq_khz, spot.first_seen, set(spot.reports)), (14045.0, 5, {"Y"}))

    def test_pota_never_merges_or_moves_by_tolerance(self):
        s = self._store()
        self.assertEqual(s.upsert("P", "20", "pota", 14040.0, "", "", now=0), "new")
        self.assertEqual(s.upsert("P", "20", "pota", 14060.0, "", "", now=5), "updated")
        self.assertEqual(s.spots_for_feed("pota")[0].freq_khz, 14060.0)
        self.assertEqual(s.counts.merged, 0)

    def test_tier_view_hides_and_does_not_refresh_from_out_of_tier(self):
        s = self._store()
        s.upsert("A", "20", "cluster", 14040.0, "W6YX", "", now=0)
        s.upsert("A", "20", "cluster", 14040.0, "N7TUG", "", now=100)  # regional-only
        s.upsert("B", "20", "cluster", 14041.0, "N7TUG", "", now=100)
        local = {"W6YX", "W6YX-#"}
        view = {x.dx_call: x for x in s.spots_for_feed("cluster", local)}
        self.assertEqual(set(view), {"A"})           # B only heard by regional
        self.assertEqual(view["A"].last_seen, 0)      # regional report didn't refresh
        self.assertEqual(len(s.spots_for_feed("cluster")), 2)  # nothing lost on switch back
