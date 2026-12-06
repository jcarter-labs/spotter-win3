"""App-level wiring for the redraw gate: every state change that affects what
the scope shows must mark it dirty, and idle ticks must not repaint. Uses a
real App in a withdrawn Tk root with fake workers (no network) and a patched
config module (never touches ~/.config)."""

import queue
import time
import tkinter as tk
import unittest
from unittest import mock

from spotter_win3 import main as app_main
from spotter_win3.cluster import Spot
from spotter_win3.config import Config
from spotter_win3.pota import PotaSpot
from spotter_win3.scope_utils import FADE_REFRESH_SECONDS


class FakeWorker:
    def __init__(self, *args, **kwargs):
        self.incoming: queue.Queue = queue.Queue()
        self.commands: list[str] = []

    def start(self):
        pass

    def stop(self):
        pass

    def set_filter_commands(self, commands):
        self.commands = list(commands)


def cluster_spot(call="K1ABC", freq_khz=14045.0):
    return Spot(
        spotter="N6TV-#", dx_call=call, freq_khz=freq_khz,
        comment="CW 12 dB 22 WPM CQ", time_z="2131", raw="",
    )


def pota_spot(call="W1POTA", freq_khz=14045.0):
    return PotaSpot(
        dx_call=call, freq_khz=freq_khz, reference="US-0001",
        spotter="K1SPOT", comment="CW", spot_time="2131",
    )


class AppCase(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        for p in (
            mock.patch.object(app_main, "ClusterWorker", FakeWorker),
            mock.patch.object(app_main, "PotaWorker", FakeWorker),
            mock.patch.object(app_main.config_module, "load", return_value=Config()),
            mock.patch.object(app_main.config_module, "save"),
        ):
            p.start()
            self.addCleanup(p.stop)
        # No self-rescheduling timer: tests drive _poll() by hand.
        self.root.after = mock.Mock()
        self.app = app_main.App(self.root)
        self.render = mock.Mock()
        self.app.scope.render = self.render
        self.app._poll()  # first poll always paints and clears the dirty flag
        self.render.reset_mock()

    def assertRendersOnceThenIdle(self):
        self.app._poll()
        self.assertEqual(self.render.call_count, 1)
        self.app._poll()
        self.assertEqual(self.render.call_count, 1, "second tick should be idle")


class AppRedrawWiringTests(AppCase):
    def test_idle_tick_does_not_render(self):
        self.app._poll()
        self.app._poll()
        self.render.assert_not_called()

    def test_fade_refresh_renders_after_interval(self):
        later = time.monotonic() + FADE_REFRESH_SECONDS + 0.1
        with mock.patch.object(app_main.time, "monotonic", return_value=later):
            self.app._poll()
        self.assertEqual(self.render.call_count, 1)

    def test_new_cluster_spot_renders(self):
        self.app.worker.incoming.put(("spot", cluster_spot()))
        self.assertRendersOnceThenIdle()

    def test_duplicate_cluster_spot_does_not_render(self):
        self.app.worker.incoming.put(("spot", cluster_spot()))
        self.app._poll()
        self.render.reset_mock()
        self.app.worker.incoming.put(("spot", cluster_spot()))  # dedup window
        self.app._poll()
        self.render.assert_not_called()

    def test_new_pota_spot_renders(self):
        self.app.pota_worker.incoming.put(("spot", pota_spot()))
        self.assertRendersOnceThenIdle()

    def test_prune_removing_a_spot_renders(self):
        self.app.store.upsert(
            "OLD1", "20m", "cluster", 14045.0, "S", "CW",
            now=time.monotonic() - 10 * self.app.cfg.window_minutes * 60,
        )
        self.assertRendersOnceThenIdle()
        self.assertEqual(len(self.app.store), 0)

    def test_canvas_resize_renders(self):
        # Tk drops <Configure> for unmapped windows, so show it and resize for real.
        self.root.deiconify()
        self.root.update()
        self.app._poll()
        self.render.reset_mock()
        self.root.geometry("500x900+0+0")
        self.root.update()
        self.assertRendersOnceThenIdle()

    def test_valid_band_change_renders(self):
        self.assertIsNone(self.app._on_set_band(14.045))
        self.assertRendersOnceThenIdle()

    def test_rejected_band_change_does_not_render(self):
        self.assertIsInstance(self.app._on_set_band(1.0), str)
        self.app._poll()
        self.render.assert_not_called()

    def test_bandwidth_change_renders(self):
        self.app._on_bandwidth_change(100)
        self.assertRendersOnceThenIdle()

    def test_window_change_renders(self):
        self.app._on_window_change(5)
        self.assertRendersOnceThenIdle()

    def test_clear_renders_and_empties_store(self):
        self.app.store.upsert("K1ABC", "20m", "cluster", 14045.0, "S", "CW")
        self.app._on_clear()
        self.assertRendersOnceThenIdle()
        self.assertEqual(len(self.app.store), 0)

    def test_server_change_renders(self):
        self.app._on_server_change("W3LPL (DXSpider)")
        self.assertRendersOnceThenIdle()

    def test_server_change_to_same_profile_does_not_render(self):
        self.app._on_server_change(self.app.profile.name)
        self.app._poll()
        self.render.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class TierWiringTests(AppCase):
    """Local/Regional behaviour through the real App (fake worker, no network)."""

    def test_out_of_tier_spotter_rejected_client_side(self):
        s = cluster_spot()
        self.app.worker.incoming.put(("spot", Spot(**{**s.__dict__, "spotter": "VE6JY"})))
        self.app._poll()
        self.render.assert_not_called()
        self.assertEqual(len(self.app.store), 0)

    def test_tier_change_resends_server_filter_and_redraws(self):
        self.app._on_tier_change("local")
        self.assertIn("spotter = [W6YX,W6YX-#,AK6RI-1,AK6RI-1-#,N6TV,N6TV-#]",
                      self.app.worker.commands[0])
        self.assertRendersOnceThenIdle()

    def test_regional_to_local_hides_regional_only_label_then_restores(self):
        s = cluster_spot()
        self.app.worker.incoming.put(("spot", Spot(**{**s.__dict__, "spotter": "N7TUG"})))
        self.app._poll()
        self.assertEqual(len(self.app.store.spots_for_feed("cluster", self.app._tier_members())), 1)
        self.app._on_tier_change("local")
        self.assertEqual(self.app.store.spots_for_feed("cluster", self.app._tier_members()), [])
        self.app._on_tier_change("regional")
        self.assertEqual(len(self.app.store.spots_for_feed("cluster", self.app._tier_members())), 1)

    def test_tier_switch_keeps_pota_spots(self):
        self.app.pota_worker.incoming.put(("spot", pota_spot()))
        self.app._poll()
        self.app._on_tier_change("local")
        self.assertEqual(len(self.app.store.spots_for_feed("pota")), 1)

    def test_merged_repeat_does_not_force_redraw(self):
        self.app.worker.incoming.put(("spot", cluster_spot()))
        self.app._poll()
        self.render.reset_mock()
        s = cluster_spot()
        self.app.worker.incoming.put(("spot", Spot(**{**s.__dict__, "spotter": "W6YX"})))
        self.app._poll()
        self.render.assert_not_called()
        self.assertEqual(self.app.store.counts.merged, 1)


class ReplayTests(AppCase):
    """Simulated 80 m burst (live bands were dead): VE6JY (not in any list)
    spots first, then listed skimmers — the NOT SKIMDUPE failure mode."""

    LINES = [  # (arrival s, spotter, freq, call)
        (0, "VE6JY-#", 3532.0, "K7ABC"),   # out of tier: gated off client-side
        (5, "N7TUG-#", 3532.1, "K7ABC"),   # first eligible -> shows at once
        (9, "NG7M-#", 3532.0, "K7ABC"),    # merge
        (14, "K7CO-#", 3532.2, "K7ABC"),   # merge
        (20, "W6YX-#", 3540.0, "K7ABC"),   # QSY -> label moves
        (25, "N6TV-#", 3545.0, "W1XYZ"),   # second station
    ]

    def _feed(self):
        for t, spotter, f, call in self.LINES:
            raw = f"DX de {spotter}:{f:>10.1f}  {call:<12} CW 14 dB 20 WPM CQ  2131Z"
            spot = app_main.parse_spot_line(raw)
            self.assertIsNotNone(spot)
            with mock.patch.object(app_main.time, "monotonic", return_value=1000.0 + t):
                self.app._handle_spot(spot)

    def test_regional_replay(self):
        self.app.cfg.center_freq_mhz = 3.55
        self._feed()
        view = {s.dx_call: s for s in self.app.store.spots_for_feed("cluster", self.app._tier_members())}
        self.assertEqual({k: v.freq_khz for k, v in view.items()}, {"K7ABC": 3540.0, "W1XYZ": 3545.0})
        self.assertEqual(view["K7ABC"].first_seen, 1020.0)
        c = self.app.store.counts
        self.assertEqual((c.unique, c.merged), (3, 2))   # K7ABC, QSY, W1XYZ ; 2 merges

    def test_local_view_of_same_replay_shows_only_local_heard(self):
        self._feed()
        self.app.cfg.spotter_tier = "local"
        view = {s.dx_call for s in self.app.store.spots_for_feed("cluster", self.app._tier_members())}
        self.assertEqual(view, {"K7ABC", "W1XYZ"})  # post-QSY W6YX / N6TV are Local
