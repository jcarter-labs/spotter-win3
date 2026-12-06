import unittest

from spotter_win3.cluster import Spot
from spotter_win3.config import LOCAL_SPOTTERS, REGIONAL_SPOTTERS
from spotter_win3.filters import expand_spotters, is_cw_mode, matches_spotter_tier


def _spot(comment: str) -> Spot:
    return Spot(
        spotter="N6TV-#",
        dx_call="N7BBQ",
        freq_khz=14040.0,
        comment=comment,
        time_z="2131",
        raw="",
    )


class SpotterTierTests(unittest.TestCase):
    def test_case_insensitive_match(self):
        self.assertTrue(matches_spotter_tier("n6tv-#", {"N6TV-#"}))

    def test_no_match(self):
        self.assertFalse(matches_spotter_tier("K1ABC", {"N6TV-#"}))


class TierMembershipTests(unittest.TestCase):
    """Exact Local/Regional membership, incl. -# variants and rejects."""

    def test_local_accepts_exactly_its_three_and_node_variants(self):
        members = expand_spotters(LOCAL_SPOTTERS)
        self.assertEqual(len(members), 6)
        for call in ("W6YX", "AK6RI-1", "N6TV", "W6YX-#", "AK6RI-1-#", "n6tv-#"):
            self.assertTrue(matches_spotter_tier(call, members), call)

    def test_regional_is_superset_of_thirteen(self):
        self.assertEqual(len(REGIONAL_SPOTTERS), 13)
        self.assertTrue(set(LOCAL_SPOTTERS) <= set(REGIONAL_SPOTTERS))
        members = expand_spotters(REGIONAL_SPOTTERS)
        self.assertEqual(len(members), 26)
        self.assertTrue(matches_spotter_tier("KW7MM-2-#", members))

    def test_unlisted_spotters_rejected(self):
        for members in (expand_spotters(LOCAL_SPOTTERS), expand_spotters(REGIONAL_SPOTTERS)):
            for call in ("VE6JY", "VE6JY-#", "W6YX-2", "K6FOD1"):
                self.assertFalse(matches_spotter_tier(call, members), call)

    def test_regional_only_station_not_in_local(self):
        self.assertFalse(matches_spotter_tier("N7TUG", expand_spotters(LOCAL_SPOTTERS)))
        self.assertTrue(matches_spotter_tier("N7TUG", expand_spotters(REGIONAL_SPOTTERS)))


class CwModeCheckTests(unittest.TestCase):
    def test_real_skimmer_comment_is_cw(self):
        self.assertTrue(is_cw_mode(_spot("CW 12 dB 22 WPM CQ")))

    def test_non_cw_comment(self):
        self.assertFalse(is_cw_mode(_spot("RTTY 5NN TU")))

    def test_empty_comment(self):
        self.assertFalse(is_cw_mode(_spot("")))


if __name__ == "__main__":
    unittest.main()
