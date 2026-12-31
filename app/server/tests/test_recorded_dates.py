"""Tests for the date a video's own metadata gives it.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import unittest
from datetime import datetime, timezone
from unittest import mock


class MetadataDateTest(unittest.TestCase):
    def date(self, value, tag='creation_time'):
        from fireshare import util
        found = json.dumps({'format': {'tags': {tag: value}}}).encode()
        with mock.patch.object(util.sp, 'check_output', return_value=found):
            return util._extract_date_from_metadata('clip.mp4')

    def test_one_that_names_its_zone_is_turned_to_the_servers(self):
        moment = datetime(2026, 3, 8, 23, 0, tzinfo=timezone.utc)
        here = moment.astimezone().replace(tzinfo=None)
        for value in ('2026-03-08T23:00:00.000000Z', '2026-03-08T23:00:00Z', '2026-03-08T18:00:00-05:00',
                      '2026-03-08T18:00:00-0500', '2026-03-09T00:00:00.000+01:00', '2026-03-08 23:00:00Z'):
            self.assertEqual(self.date(value), here, value)

    def test_one_that_does_not_is_taken_as_it_is(self):
        for value in ('2026-03-08T18:00:00', '2026-03-08T18:00:00.000', '2026-03-08T18:00:00.250', '2026-03-08 18:00:00', '2026:03:08 18:00:00'):
            self.assertEqual(self.date(value), datetime(2026, 3, 8, 18, 0), value)
        self.assertEqual(self.date('2026-03-08', 'date'), datetime(2026, 3, 8))
        for value in ('1904-01-01T00:00:00.000000Z', 'last night'):
            self.assertIsNone(self.date(value))


if __name__ == '__main__':
    unittest.main()
