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

    def test_a_visitor_cannot_send_a_playlist_whole_or_in_parts(self):
        playlist = b"ffconcat version 1.0\nfile 'aaaaaaaa.mp4'\nduration 5\n"
        visitor = self.app.test_client()
        whole = visitor.post('/api/upload/public', data={'file': (io.BytesIO(playlist), 'clip.mp4')},
                             content_type='multipart/form-data')
        parts = visitor.post('/api/uploadChunked/public', content_type='multipart/form-data', data={
            'blob': (io.BytesIO(playlist), 'clip.mp4'), 'chunkPart': '1', 'totalChunks': '1',
            'checkSum': 'abc123', 'fileSize': str(len(playlist))})
        for response in (whole, parts):
            self.assertEqual(response.status_code, 400)
            self.assertIn('not an MP4', response.get_data(as_text=True))
        self.assertEqual(list(self.videos.rglob('*.mp4')), [])
        self.assertEqual(self.scanned, [])


@unittest.skipUnless(HAVE_FFMPEG, 'needs ffmpeg')
class CustomPosterContentCheckTests(AppTestCase):
    """A custom poster goes straight to ffmpeg, so it must not be followed as a playlist."""

    def setUp(self):
        super().setUp()
        from fireshare.api import video
        self.login()
        self.video_id = self.add_video(b'mine')
        self.derived = Path(self.tmp, 'processed', 'derived', self.video_id)
        self.derived.mkdir(parents=True)
        run = subprocess.run

        def run_as_png(cmd, **kwargs):
            # Not every ffmpeg can write WebP; what it will read is what matters here.
            return run([*cmd[:-1], '-c:v', 'png', '-f', 'image2pipe', cmd[-1]], **kwargs)
        self._patch(mock.patch.object(video, 'subprocess', mock.Mock(run=run_as_png)))

    def _send(self, content, content_type):
        return self.client.post(f'/api/video/{self.video_id}/poster/custom',
                                data={'file': (io.BytesIO(content), 'poster', content_type)},
                                content_type='multipart/form-data')

    def test_images_are_accepted(self):
        from PIL import Image
        for kind in ('jpeg', 'png', 'webp'):
            image = io.BytesIO()
            Image.new('RGB', (64, 64), 'red').save(image, kind)
            self.assertEqual(self._send(image.getvalue(), f'image/{kind}').status_code, 200, kind)

    def test_an_image_larger_than_is_opened_is_refused(self):
        from PIL import Image
        image = io.BytesIO()
        Image.new('RGB', (64, 64), 'red').save(image, 'png')
        with mock.patch.dict(self.app.config, {'MAX_IMAGE_PIXELS': 64 * 64 - 1}):
            self.assertEqual(self._send(image.getvalue(), 'image/png').status_code, 413)
        self.assertEqual(list(self.derived.iterdir()), [])

    def test_a_playlist_sent_as_an_image_is_refused(self):
        # Beside the upload's temporary file, where a playlist may name it on any ffmpeg.
        with tempfile.NamedTemporaryFile(prefix='secret', suffix='.mp4') as secret:
            secret.write(_tiny_mp4())
            secret.flush()
            r = self._send(f"ffconcat version 1.0\nfile '{Path(secret.name).name}'\n".encode(), 'image/jpeg')
        self.assertNotEqual(r.status_code, 200)
        self.assertEqual(list(self.derived.iterdir()), [])
