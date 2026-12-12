"""Tests for STORAGE_LIMIT_GB: chunked uploads count every chunk, and the cached
usage is one figure across processes.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
import subprocess
import sys
from unittest import mock

from apptest import AppTestCase

LIMIT_BYTES = 4096


class ChunkQuotaTest(AppTestCase):
    env = {'STORAGE_LIMIT_GB': str(LIMIT_BYTES / 1024 ** 3)}

    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self._patch(mock.patch.object(upload, '_launch_scan_video'))

    def send(self, part, total, file_size, data, check_sum='abc123'):
        return self.client.post('/api/uploadChunked/public', data={
            'chunkPart': str(part),
            'totalChunks': str(total),
            'checkSum': check_sum,
            'fileSize': str(file_size),
            'blob': (io.BytesIO(data), 'clip.mp4'),
        }, content_type='multipart/form-data')

    def parts_on_disk(self):
        folder = self.videos / 'public uploads'
        return sorted(os.listdir(folder)) if folder.is_dir() else []

    def test_an_upload_that_fits_completes(self):
        self.assertEqual(self.send(1, 2, 2000, b'a' * 1000).status_code, 202)
        response = self.send(2, 2, 2000, b'b' * 1000)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertEqual(self.parts_on_disk(), ['clip.mp4'])

    def test_part_one_turns_away_a_file_that_cannot_fit(self):
        response = self.send(1, 3, LIMIT_BYTES * 2, b'a' * 1000)
        self.assertEqual(response.status_code, 507)
        self.assertEqual(self.parts_on_disk(), [])

    def test_a_later_part_sent_first_still_counts(self):
        # Part 1 is where the whole file used to be checked; skipping it skipped
        # the limit.
        response = self.send(2, 2, LIMIT_BYTES * 2, b'b' * (LIMIT_BYTES + 1))
        self.assertEqual(response.status_code, 507)
        self.assertEqual(self.parts_on_disk(), [])

    def test_parts_count_as_they_arrive_whatever_size_was_declared(self):
        # Declares a small file, then sends more than the limit in parts.
        self.assertEqual(self.send(1, 3, 3000, b'a' * 1000).status_code, 202)
        self.assertEqual(self.send(2, 3, 3000, b'b' * 3000).status_code, 202)
        self.assertEqual(self.send(3, 3, 3000, b'c' * 3000).status_code, 507)
        self.assertEqual(self.parts_on_disk(), ['abc123.part0001', 'abc123.part0002'])

    def test_a_part_larger_than_the_whole_file_is_refused(self):
        self.assertEqual(self.send(1, 1, 100, b'a' * 200).status_code, 400)
        self.assertEqual(self.parts_on_disk(), [])


class SharedUsageCacheTest(AppTestCase):
    env = {'STORAGE_LIMIT_GB': str(LIMIT_BYTES / 1024 ** 3)}

    def note_added_in_another_process(self, size):
        """What a second gunicorn worker does when it takes an upload."""
        code = (
            "from fireshare import create_app, storage_usage\n"
            "with create_app().app_context():\n"
            f"    storage_usage.note_added({size})\n"
        )
        result = subprocess.run([sys.executable, '-c', code], env=os.environ.copy(),
                                capture_output=True, text=True, timeout=120,
                                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_an_upload_counted_by_one_process_is_seen_by_the_others(self):
        from fireshare import storage_usage
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)
            self.assertIsNone(storage_usage.check_room(3000))
        self.note_added_in_another_process(3000)
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 3000)
            self.assertEqual(storage_usage.check_room(3000).status_code, 507)

    def test_a_fresh_walk_replaces_what_was_noted(self):
        from fireshare import storage_usage
        with self.app.app_context():
            storage_usage.library_usage()
            storage_usage.note_added(3000)
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 3000)
            self.assertEqual(storage_usage.library_usage(refresh=True)['used_bytes'], 0)

    def test_an_unreadable_cache_file_is_measured_again(self):
        from fireshare import storage_usage
        (self.data / storage_usage._STATE_FILE).write_text('{not json')
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)
