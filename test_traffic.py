"""Offline regression cases for the rolling transfer charts."""

import unittest
from traffic import Traffic


class RateTests(unittest.TestCase):
    def setUp(self):
        self.series = Traffic()
        self.peer = dict(
            connected=True,
            address="local",
            type="tcp-client",
            startedAt="a",
            inBytesTotal=3,
            outBytesTotal=7,
        )
        self.assertIsNone(self.series.record(0, self.peer))

    def test_rate_and_idle(self):
        self.peer.update(inBytesTotal=3003, outBytesTotal=67)
        self.assertEqual(self.series.record(1.5, self.peer), (2000, 40))
        self.assertEqual(self.series.record(3, self.peer), (0, 0))

    def test_breaks(self):
        for t, change in enumerate(
            [
                dict(address="other"),
                dict(type="relay-client"),
                dict(startedAt="b"),
                dict(outBytesTotal=0),
                dict(connected=False),
                dict(connected=True),
            ],
            1,
        ):
            self.peer.update(change)
            self.assertIsNone(self.series.record(2 * t, self.peer))
        self.assertIsNone(self.series.record(14, None))
        self.assertIsNone(self.series.record(16, self.peer))
        self.assertIsNone(self.series.record(50, self.peer))

    def test_expiry(self):
        for t in range(2, 93, 2):
            self.series.record(t, self.peer)
        self.assertEqual(len(self.series.samples), 31)
        self.assertEqual(self.series.samples[0][0], 32)
        self.assertIsNone(self.series.record(200, self.peer))
        self.assertEqual(len(self.series.samples), 1)


if __name__ == "__main__":
    unittest.main()
