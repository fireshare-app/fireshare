"""Tests that every open status stream in a worker shares one poller.

Each /api/admin/stream used to start its own thread that polled the status file
and the transcode queue every 1.5 seconds for as long as its tab stayed open.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import time

from apptest import AppTestCase


class AdminStreamTest(AppTestCase):
    def open_stream(self):
        response = self.client.get('/api/admin/stream', buffered=False)
        self.assertEqual(response.status_code, 200)
        self.addCleanup(response.close)
        return response, iter(response.response)

    def wait_for(self, condition, seconds=5):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def test_streams_share_one_poller_that_stops_with_the_last(self):
        from fireshare.api.admin import _status_broadcaster as broadcaster
        self.login()
        first, first_events = self.open_stream()
        self.assertTrue(next(first_events).startswith(b'event: '))
        poller = broadcaster._thread
        self.assertIsNotNone(poller)

        # A second stream gets the current state straight away, from the same poller.
        second, second_events = self.open_stream()
        received = {next(second_events).split(b'\n')[0], next(second_events).split(b'\n')[0]}
        self.assertEqual(received, {b'event: transcoding', b'event: gameScan'})
        self.assertIs(broadcaster._thread, poller)
        self.assertEqual(len(broadcaster._subscribers), 2)

        first.close()
        second.close()
        self.assertEqual(len(broadcaster._subscribers), 0)
        self.assertTrue(self.wait_for(lambda: not poller.is_alive()))
        self.assertIsNone(broadcaster._thread)

    def test_the_stream_needs_a_login(self):
        response = self.client.get('/api/admin/stream')
        self.assertIn(response.status_code, (401, 302))
