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

    def reserve_in_another_process(self, size):
        """What a second gunicorn worker does when it takes an upload."""
        code = (
            "from fireshare import create_app, storage_usage\n"
            "with create_app().app_context():\n"
            f"    assert storage_usage.reserve({size}) is None\n"
        )
        result = subprocess.run([sys.executable, '-c', code], env=os.environ.copy(),
                                capture_output=True, text=True, timeout=120,
                                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(result.returncode, 0, result.stderr)

    def age_last_walk(self, seconds):
        """Move the last walk back in time, past the refresh interval."""
        import json
        from fireshare import storage_usage
        path = self.data / storage_usage._STATE_FILE
        state = json.loads(path.read_text())
        state['measured_at'] -= seconds
        path.write_text(json.dumps(state))

    def test_an_upload_counted_by_one_process_is_seen_by_the_others(self):
        from fireshare import storage_usage
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)
            self.assertIsNone(storage_usage.check_room(3000))
        self.reserve_in_another_process(3000)
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 3000)
            self.assertEqual(storage_usage.check_room(3000).status_code, 507)

    def test_the_last_of_the_room_goes_to_one_upload(self):
        from fireshare import storage_usage
        with self.app.app_context():
            self.assertIsNone(storage_usage.reserve(3000))
            # Checked and counted in one step: the second sees the first.
            self.assertEqual(storage_usage.reserve(3000).status_code, 507)
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 3000)

    def test_a_fresh_walk_replaces_what_was_reserved(self):
        from fireshare import storage_usage
        with self.app.app_context():
            storage_usage.library_usage()
            storage_usage.reserve(3000)
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 3000)
        self.age_last_walk(storage_usage._MIN_REFRESH_SECONDS + 1)
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage(refresh=True)['used_bytes'], 0)

    def test_a_refresh_right_after_a_walk_uses_that_walk(self):
        from fireshare import storage_usage
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)
            self.videos.mkdir(parents=True, exist_ok=True)
            (self.videos / 'new.mp4').write_bytes(b'x' * 500)
            # Anyone signed in can ask for a refresh; asking again at once doesn't
            # walk the library again.
            self.assertEqual(storage_usage.library_usage(refresh=True)['used_bytes'], 0)
        self.age_last_walk(storage_usage._MIN_REFRESH_SECONDS + 1)
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage(refresh=True)['used_bytes'], 500)

    def test_an_unreadable_cache_file_is_measured_again(self):
        from fireshare import storage_usage
        (self.data / storage_usage._STATE_FILE).write_text('{not json')
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)

    def test_a_cache_from_a_version_without_a_figure_is_measured_again(self):
        # Upgraded within a minute of the old version's walk: its cache is still
        # fresh, but has no quick_bytes, and /api/usage answered 500.
        import json
        from fireshare import storage_usage
        with self.app.app_context():
            storage_usage.library_usage()
        path = self.data / storage_usage._STATE_FILE
        state = json.loads(path.read_text())
        del state['usage']['quick_bytes']
        path.write_text(json.dumps(state))
        self.login()
        response = self.client.get('/api/usage')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json()['storage']['quick_bytes'], 0)

    def test_the_cache_is_checked_for_every_figure_measured(self):
        from fireshare import storage_usage
        with self.app.app_context():
            self.assertEqual(set(storage_usage._measure()), storage_usage._USAGE_KEYS)


class UnkeptUploadTest(AppTestCase):
    """Room reserved for an upload that isn't kept is handed back."""
    env = {'STORAGE_LIMIT_GB': str(LIMIT_BYTES / 1024 ** 3)}

    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload
        self._patch(mock.patch.object(upload, '_launch_scan_video'))
        self._patch(mock.patch.object(image, '_launch_scan_image'))

    def used(self):
        from fireshare import storage_usage
        with self.app.app_context():
            return storage_usage.library_usage()['used_bytes']

    def send_part(self, part, total, file_size, data, check_sum='retry1'):
        return self.client.post('/api/uploadChunked/public', data={
            'chunkPart': str(part),
            'totalChunks': str(total),
            'checkSum': check_sum,
            'fileSize': str(file_size),
            'blob': (io.BytesIO(data), 'clip.mp4'),
        }, content_type='multipart/form-data')

    def test_a_duplicate_upload_is_not_counted(self):
        content = os.urandom(1500)
        self.add_video(content)
        response = self.client.post('/api/upload/public', data={'file': (io.BytesIO(content), 'copy.mp4')},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        # The library holds the one copy; the rejected one was counted as it
        # arrived and is measured away again.
        self.assertEqual(self.used(), 1500)
        response = self.client.post('/api/upload/public', data={'file': (io.BytesIO(b'n' * 2000), 'new.mp4')},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))

    def test_a_chunked_duplicate_is_not_counted(self):
        content = os.urandom(2000)
        self.add_video(content)
        self.assertEqual(self.send_part(1, 2, 2000, content[:1000], 'dupe1').status_code, 202)
        self.assertEqual(self.send_part(2, 2, 2000, content[1000:], 'dupe1').status_code, 409)
        self.assertEqual(self.used(), 2000)

    def test_a_refused_image_upload_hands_its_room_back(self):
        self.login()
        response = self.client.post('/api/upload/image', data={'file': (io.BytesIO(b't' * 1500), 'notes.txt')},
                                    content_type='multipart/form-data')
        self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
        self.assertEqual(self.used(), 0)

    def test_a_retried_part_is_counted_once(self):
        self.assertEqual(self.send_part(1, 3, 3000, b'a' * 1000).status_code, 202)
        # The connection dropped after the part was stored; the client sends it again.
        self.assertEqual(self.send_part(1, 3, 3000, b'a' * 1000).status_code, 202)
        self.assertEqual(self.used(), 1000)


class RemoteCopyTest(AppTestCase):
    """With the S3 tier, a file in the bucket counts once whether or not a local
    copy of it is on disk too."""

    def setUp(self):
        super().setUp()
        self.app.config['S3_BUCKET'] = 'bucket'

    def usage(self):
        from fireshare import storage_usage
        with self.app.app_context():
            return storage_usage.library_usage(refresh=True)

    def test_a_source_brought_back_from_the_bucket_counts_once(self):
        content = os.urandom(1200)
        video_id = self.add_video(content)
        self.add_remote_object('video', video_id, 'original', size=len(content))
        usage = self.usage()
        self.assertEqual(usage['used_bytes'], 1200)
        self.assertEqual(usage['remote_bytes'], 0)

    def test_a_file_only_in_the_bucket_counts(self):
        content = os.urandom(800)
        video_id = self.add_video(content)
        self.add_remote_object('video', video_id, 'original', size=len(content))
        self.add_remote_object('video', video_id, f'{video_id}-720p.mp4', size=300)
        (self.videos / 'clips' / 'existing.mp4').unlink()
        usage = self.usage()
        self.assertEqual(usage['used_bytes'], 1100)
        self.assertEqual(usage['remote_bytes'], 1100)
