import datetime

from django.test import SimpleTestCase

from projects.models import Scenario


class ScenarioTimestampTests(SimpleTestCase):
    def test_hourly_timestamps_start_at_start_date(self):
        start = datetime.datetime(2030, 1, 1, 0, 0)
        scenario = Scenario(start_date=start, time_step=60, evaluated_period=2)
        timestamps = scenario.get_timestamps()
        self.assertEqual(len(timestamps), 48)
        self.assertEqual(timestamps[0], start)
        self.assertEqual(timestamps[1], start + datetime.timedelta(hours=1))
        self.assertEqual(timestamps[-1], start + datetime.timedelta(hours=47))

    def test_quarter_hourly_timestamps(self):
        start = datetime.datetime(2030, 6, 1, 0, 0)
        scenario = Scenario(start_date=start, time_step=15, evaluated_period=1)
        timestamps = scenario.get_timestamps(json_format=True)
        self.assertEqual(len(timestamps), 96)
        self.assertEqual(timestamps[0], "2030-06-01 00:00:00")
        self.assertEqual(timestamps[-1], "2030-06-01 23:45:00")
