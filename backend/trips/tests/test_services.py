from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase

from trips import services
from trips.errors import TripError


def answer(status: int = 200, **json) -> Mock:
    return Mock(status_code=status, ok=status < 400, json=lambda: json)


@patch.object(services._session, "request")
class FetchJson(SimpleTestCase):
    def ask(self, **options):
        return services.fetch_json("weather", "https://weather.test/", **options)

    def test_waits_a_moment_for_the_connection_and_longer_for_the_answer(self, request):
        request.return_value = answer(rain=1)
        self.assertEqual(self.ask(timeout=12), {"rain": 1})
        self.assertEqual(request.call_args.kwargs["timeout"], (services.CONNECT_SECONDS, 12))

    def test_posts_only_when_there_is_a_body(self, request):
        request.return_value = answer()
        self.ask(params={"q": "Dallas"})
        self.ask(body={"units": "miles"})
        self.assertEqual([call.args[0] for call in request.call_args_list], ["GET", "POST"])

    def test_problems_become_sentences(self, request):
        problems = {
            "can't be reached": requests.ConnectTimeout(),
            "is busy": [answer(429)],
            "couldn't answer": [answer(500)],
        }
        for sentence, problem in problems.items():
            request.side_effect = problem
            with self.subTest(sentence), self.assertRaisesRegex(TripError, sentence):
                self.ask()

    def test_slow_calls_are_logged(self, request):
        request.return_value = answer()
        with (
            patch.object(services, "monotonic", side_effect=[0, 9]),
            self.assertLogs(services.logger, "WARNING") as log,
        ):
            self.ask()
        self.assertIn("weather service took 9.0 seconds", log.output[0])
