"""Tests that the library scans hash a file only when it is new or has changed.

Every scan used to read the first 16 MB of every file in the library to work out
its id, every few minutes. A file whose size and modified time match what the last
scan recorded at its path now keeps its id without being read.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
from unittest import mock

from click.testing import CliRunner

from apptest import AppTestCase


class VideoScanCacheTest(AppTestCase):
    def scan(self):
        from fireshare.cli import cli
        result = CliRunner().invoke(cli, ['scan-videos'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)

    def hashes_during_scan(self):
        from fireshare import util
        with mock.patch.object(util, 'video_id', wraps=util.video_id) as hashed:
            self.scan()
        return hashed.call_count

    def rows(self):
        from fireshare.models import Video
        with self.app.app_context():
            return [(v.path, v.video_id, v.scan_size, v.scan_mtime_ns)
                    for v in Video.query.order_by(Video.id).all()]

    def write(self, path, content, mtime):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        os.utime(path, ns=(mtime, mtime))

    def test_an_unchanged_file_is_not_hashed_again(self):
        clip = self.videos / 'clips' / 'a.mp4'
        self.write(clip, os.urandom(256), 1_700_000_000_000_000_000)
        self.assertEqual(self.hashes_during_scan(), 1)
        [(path, video_id, size, mtime_ns)] = self.rows()
        self.assertEqual((path, size, mtime_ns), ('clips/a.mp4', 256, 1_700_000_000_000_000_000))

        self.assertEqual(self.hashes_during_scan(), 0)
        self.assertEqual(self.rows(), [(path, video_id, size, mtime_ns)])

    def test_a_changed_file_is_hashed_again(self):
        clip = self.videos / 'clips' / 'a.mp4'
        self.write(clip, os.urandom(256), 1_700_000_000_000_000_000)
        self.scan()
        [(_, first_id, _, _)] = self.rows()

        self.write(clip, os.urandom(256), 1_700_000_100_000_000_000)
        self.assertEqual(self.hashes_during_scan(), 1)
        ids = [row[1] for row in self.rows()]
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids[0], first_id)
        self.assertNotEqual(ids[1], first_id)

    def test_a_row_from_before_the_stats_is_hashed_once_then_recorded(self):
        video_id = self.add_video(os.urandom(256), path='clips/old.mp4')
        self.assertEqual(self.rows()[0][2:], (None, None))

        self.assertEqual(self.hashes_during_scan(), 1)
        [(path, row_id, size, mtime_ns)] = self.rows()
        self.assertEqual((path, row_id, size), ('clips/old.mp4', video_id, 256))
        self.assertIsNotNone(mtime_ns)
        self.assertEqual(self.hashes_during_scan(), 0)

    def test_a_copy_at_another_path_does_not_borrow_the_stats(self):
        content = os.urandom(256)
        self.write(self.videos / 'clips' / 'a.mp4', content, 1_700_000_000_000_000_000)
        self.scan()
        # The same bytes at a second path are a duplicate of the first video. Its
        # row stays the first file's, with the first file's stats.
        self.write(self.videos / 'other' / 'a.mp4', content, 1_700_000_000_000_000_000)
        self.assertEqual(self.hashes_during_scan(), 1)
        [(path, _, _, _)] = self.rows()
        self.assertEqual(path, 'clips/a.mp4')


class ImageScanCacheTest(AppTestCase):
    def scan(self):
        from fireshare.cli import cli
        result = CliRunner().invoke(cli, ['scan-images'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)

    def hashes_during_scan(self):
        from fireshare import util
        with mock.patch.object(util, 'image_id', wraps=util.image_id) as hashed:
            self.scan()
        return hashed.call_count

    def test_an_unchanged_image_is_not_hashed_again(self):
        from PIL import Image as PILImage
        from fireshare.models import Image, ImageInfo
        picture = self.images / 'shots' / 'a.png'
        picture.parent.mkdir(parents=True)
        buffer = io.BytesIO()
        PILImage.new('RGB', (8, 8), (200, 10, 10)).save(buffer, 'PNG')
        picture.write_bytes(buffer.getvalue())

        self.assertEqual(self.hashes_during_scan(), 1)
        with self.app.app_context():
            image = Image.query.one()
            info = ImageInfo.query.filter_by(image_id=image.image_id).one()
            self.assertEqual(image.scan_size, picture.stat().st_size)
            self.assertTrue(info.has_thumbnail and info.has_webp)

        self.assertEqual(self.hashes_during_scan(), 0)
        with self.app.app_context():
            self.assertEqual(Image.query.count(), 1)
