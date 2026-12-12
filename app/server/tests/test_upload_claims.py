"""Tests that a scheduled scan leaves an upload to the scan-video run it launched,
so what the upload asked for (its collection, privacy, uploader) isn't lost.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
import time
from unittest import mock

from click.testing import CliRunner

from apptest import AppTestCase


class ClaimTest(AppTestCase):
    def test_claim_release_and_expiry(self):
        from fireshare import upload_claims
        path = self.videos / 'clips' / 'a.mp4'
        self.assertFalse(upload_claims.is_claimed(path))
        upload_claims.claim(path)
        self.assertTrue(upload_claims.is_claimed(path))
        self.assertTrue(upload_claims.is_claimed(str(path)))
        self.assertFalse(upload_claims.is_claimed(self.videos / 'clips' / 'b.mp4'))
        upload_claims.release(path)
        self.assertFalse(upload_claims.is_claimed(path))
        upload_claims.release(path)  # releasing twice is fine

        upload_claims.claim(path)
        old = time.time() - upload_claims.CLAIM_TTL - 1
        os.utime(upload_claims._claim_file(path), (old, old))
        self.assertFalse(upload_claims.is_claimed(path))


class UploadRoutesClaimTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self.launch = mock.patch.object(upload, '_launch_scan_video').start()
        self.addCleanup(mock.patch.stopall)

    def test_an_upload_is_claimed_for_its_own_scan(self):
        from fireshare import upload_claims
        response = self.client.post('/api/upload/public', data={
            'file': (io.BytesIO(os.urandom(64)), 'clip.mp4'),
        }, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        save_path = self.launch.call_args.args[0]
        self.assertTrue(upload_claims.is_claimed(save_path))

    def test_a_chunked_upload_is_claimed_for_its_own_scan(self):
        from fireshare import upload_claims
        data = os.urandom(64)
        response = self.client.post('/api/uploadChunked/public', data={
            'chunkPart': '1', 'totalChunks': '1', 'checkSum': 'abc', 'fileSize': str(len(data)),
            'blob': (io.BytesIO(data), 'clip.mp4'),
        }, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertTrue(upload_claims.is_claimed(self.launch.call_args.args[0]))

    def test_a_rejected_duplicate_gives_its_claim_back(self):
        from fireshare import upload_claims
        content = os.urandom(64)
        self.add_video(content)
        response = self.client.post('/api/upload/public', data={
            'file': (io.BytesIO(content), 'clip.mp4'),
        }, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 409)
        self.assertFalse(upload_claims.is_claimed(self.videos / 'public uploads' / 'clip.mp4'))


class ScanSkipsClaimedUploadsTest(AppTestCase):
    def scan(self):
        from fireshare.cli import cli
        result = CliRunner().invoke(cli, ['scan-videos'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)

    def video_paths(self):
        from fireshare.models import Video
        with self.app.app_context():
            return sorted(v.path for v in Video.query.all())

    def test_a_claimed_upload_is_left_to_its_own_scan(self):
        from fireshare import upload_claims
        upload = self.videos / 'public uploads' / 'clip.mp4'
        upload.parent.mkdir(parents=True)
        upload.write_bytes(os.urandom(64))
        upload_claims.claim(upload)
        self.scan()
        self.assertEqual(self.video_paths(), [])

        upload_claims.release(upload)
        self.scan()
        self.assertEqual(self.video_paths(), ['public uploads/clip.mp4'])
