from django.test import SimpleTestCase

from trips.geo import decode_polyline, distance, interpolate, simplify


class Geometry(SimpleTestCase):
    def test_distance(self):
        self.assertAlmostEqual(distance((41.8781, -87.6298), (39.7392, -104.9903)), 919, delta=2)
        self.assertEqual(distance((40, -90), (40, -90)), 0)

    def test_interpolate(self):
        self.assertEqual(interpolate([0, 10, 20], [0, 5, 25], 15), 15)
        self.assertEqual(interpolate([0, 10], [3, 4], -1), 3)
        self.assertEqual(interpolate([0, 10], [3, 4], 99), 4)
        self.assertEqual(interpolate([0, 5, 5, 10], [0, 1, 2, 3], 5), 2)

    def test_decode_polyline(self):
        self.assertEqual(
            decode_polyline("_izlhA~rlgdF_{geC~ywl@_kwzCn`{nI"),
            [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)],
        )

    def test_simplify_keeps_corners_and_drops_the_rest(self):
        line = [(40, -100), (40, -99.5), (40.0001, -99), (40, -98), (41, -98)]
        self.assertEqual(simplify(line, 0.05), [0, 3, 4])
