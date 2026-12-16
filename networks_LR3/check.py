"""Контрольные сценарии для объединённой модели."""
import unittest
from simulator import Simulation


class NetworkTests(unittest.TestCase):
    def test_round_trip(self):
        for topology, source, hops in [("line", 1, 4), ("star", 2, 2), ("ring", 1, 1)]:
            for name in ("gbn", "sr"):
                result = Simulation(name, topology, source=source, packets=8, loss=0,
                                    timeout=2*hops).run()
                self.assertTrue(result.complete)
                self.assertEqual((result.ticks, result.repeats), (4*hops, 0))

    def test_single_data_loss(self):
        for name, expected in [("gbn", 3), ("sr", 1)]:
            sim = Simulation(name, packets=4, loss=10)
            draws = iter([1, 0, 1, 1])
            sim.packet_rng.random = lambda: next(draws, 1)
            result = sim.run()
            self.assertTrue(result.complete)
            self.assertEqual((result.data_drops, result.repeats), (1, expected))

    def test_ack_loss(self):
        for name in ("gbn", "sr"):
            sim = Simulation(name, packets=1, loss=10)
            draws = iter([1, 0, 1, 1])
            sim.packet_rng.random = lambda: next(draws)
            result = sim.run()
            self.assertTrue(result.complete)
            self.assertEqual((result.ack_drops, result.repeats, result.delivered), (1, 1, 1))

    def test_rerouting(self):
        for name in ("gbn", "sr"):
            sim = Simulation(name, demo=True, packets=24, loss=0, timeout=10)
            result = sim.run()
            self.assertTrue(result.complete)
            self.assertEqual((result.ticks, result.repeats, result.data_drops), (31, 4, 4))
            self.assertEqual(sim.network.routers[1].table[5].cost, 1)

    def test_partition(self):
        for name in ("gbn", "sr"):
            sim = Simulation(name, topology="line", loss=0, failure=100, recovery=0, limit=100)
            result = sim.run()
            self.assertFalse(result.complete)
            self.assertEqual(result.ticks, 100)
            self.assertNotIn(5, sim.network.routers[1].table)

    def test_recovery(self):
        for name in ("gbn", "sr"):
            sim = Simulation(name, topology="line", packets=8, timeout=16, loss=0)
            sim.schedule(2, "change", ((2, 3), False))
            sim.schedule(12, "change", ((2, 3), True))
            result = sim.run()
            self.assertTrue(result.complete)
            self.assertEqual((result.repeats, result.delivered), (4, 8))

    def test_window_one(self):
        settings = dict(topology="ring", destination=3, window=1, failure=15, loss=10)
        self.assertEqual(Simulation("gbn", **settings).run(), Simulation("sr", **settings).run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
