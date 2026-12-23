"""An upload is refused unless ffprobe can open it as a real MP4/MOV/WebM video, so a
file named .mp4 that is really a playlist (ffconcat, HLS, DASH) can't make the scan run
ffmpeg against other videos in the library (GHSA-ccq4-hh84-9v79).

These need a real ffmpeg; they are skipped without one. The base test class bypasses the
check for the many route tests that upload stand-in bytes, so each test here first puts
the real check back.
"""
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from pathlib import Path

from apptest import AppTestCase

HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def _tiny_mp4():
    # +faststart rewrites the moov atom to the front, which needs a seekable output, so
    # write to a real file rather than a pipe.
    fd, path = tempfile.mkstemp(suffix='.mp4')
    os.close(fd)
    try:
        subprocess.run(
            ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=5:duration=1',
             '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', '-shortest', '-movflags', '+faststart', '-f', 'mp4', path],
            check=True, stderr=subprocess.DEVNULL)
        return Path(path).read_bytes()
    finally:
        os.remove(path)


@unittest.skipUnless(HAVE_FFMPEG, 'needs ffmpeg')
class UploadContentCheckTests(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        from fireshare import util
        # Put the real content check back (the base class stubs util.get_media_info's
        # whitelist path), and stub the scan so a file that slips through would be noticed
        # rather than really run ffmpeg.
        self._patch(mock.patch.object(util, 'get_media_info', self._real_get_media_info))
        self.scanned = []
        proc = mock.Mock(returncode=0)
        proc.wait.return_value = 0
        proc.communicate.return_value = (b'', b'')
        self._patch(mock.patch.object(upload, 'Popen', lambda cmd, *a, **k: (self.scanned.append(cmd), proc)[1]))
        self.client.post('/api/login', json={'username': 'owner', 'password': 'secret'})

    def _upload(self, content, name='clip.mp4'):
        return self.client.post('/api/upload', data={'file': (io.BytesIO(content), name)},
                                content_type='multipart/form-data')

    def test_a_real_mp4_is_accepted(self):
        self.assertEqual(self._upload(_tiny_mp4()).status_code, 201)

    def test_an_ffconcat_playlist_named_mp4_is_refused(self):
        r = self._upload(b"ffconcat version 1.0\nfile 'aaaaaaaa.mp4'\nduration 5\n")
        self.assertEqual(r.status_code, 400)
        self.assertIn('not an MP4', r.get_data(as_text=True))
        # It was deleted, and the scan never ran on it.
        self.assertEqual(list(self.videos.rglob('*.mp4')), [])
        self.assertEqual(self.scanned, [])

    def test_an_hls_playlist_named_mp4_is_refused(self):
        r = self._upload(b'#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:12.0,\n/videos/uploads/secret.mp4\n#EXT-X-ENDLIST\n')
        self.assertEqual(r.status_code, 400)

    def test_random_bytes_named_mp4_are_refused(self):
        self.assertEqual(self._upload(b'\x00\x01\x02not a video' * 8).status_code, 400)
