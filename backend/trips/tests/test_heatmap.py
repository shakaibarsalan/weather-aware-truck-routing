from django.test import SimpleTestCase

from trips.geo import distance
from trips.heatmap import grid


class Grid(SimpleTestCase):
    corridor = [(40.0, -100.0 + i * 0.25) for i in range(9)]

    def test_covers_the_corridor_and_nothing_beyond_it(self):
        points = [(row * 0.2, column * 0.2) for row, column in grid(self.corridor, 30, 0.2)]
        for point in points:
            self.assertLessEqual(min(distance(point, road) for road in self.corridor), 30.5)
        for road in self.corridor:
            self.assertLess(min(distance(point, road) for point in points), 12)

    def test_a_wider_step_needs_fewer_forecasts(self):
        self.assertLess(len(grid(self.corridor, 30, 0.4)), len(grid(self.corridor, 30, 0.2)))
