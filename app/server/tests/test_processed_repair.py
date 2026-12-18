"""Tests for putting back an emptied processed directory: the links each video and
image is named by, and the flags of files that are gone.

Links are made with os.symlink, which Windows only allows with a privilege, so the
tests stand in a function that writes the link's target instead.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import unittest
from pathlib import Path
from unittest import mock

from apptest import AppTestCase


def _fake_symlink(src, dst):
    Path(dst).write_text(str(src))


class ProcessedRepairTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import processed_repair
        self._patch(mock.patch.object(processed_repair.os, 'symlink', side_effect=_fake_symlink))
        self.processed = Path(self.tmp, 'processed')

    def add_image(self, content=b'image', path='shots/a.png', has_previews=True):
        from fireshare import db, util
        from fireshare.models import Image, ImageInfo
        file_path = self.images / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        image_id = util.image_id(file_path)
        with self.app.app_context():
            db.session.add(Image(image_id=image_id, extension='.png', path=path, available=True))
            db.session.add(ImageInfo(image_id=image_id, title='a', has_webp=has_previews, has_thumbnail=has_previews))
            db.session.commit()
        return image_id

    def test_missing_video_links_are_put_back(self):
        from fireshare import processed_repair
        video_id = self.add_video(b'clip')
        with self.app.app_context():
            self.assertEqual(processed_repair.relink_videos(), 1)
            self.assertEqual(processed_repair.relink_videos(), 0)
        link = self.processed / 'video_links' / f'{video_id}.mp4'
        self.assertEqual(Path(link.read_text()), (self.videos / 'clips' / 'existing.mp4').absolute())

    def test_a_video_whose_file_is_gone_gets_no_link(self):
        from fireshare import processed_repair
        video_id = self.add_video(b'clip')
        (self.videos / 'clips' / 'existing.mp4').unlink()
        with self.app.app_context():
            self.assertEqual(processed_repair.relink_videos(), 0)
        self.assertFalse((self.processed / 'video_links' / f'{video_id}.mp4').exists())

    def test_missing_image_links_are_put_back(self):
        from fireshare import processed_repair
        image_id = self.add_image()
        with self.app.app_context():
            self.assertEqual(processed_repair.relink_images(), 1)
        self.assertTrue((self.processed / 'image_links' / f'{image_id}.png').exists())

    def test_transcodes_gone_from_disk_are_made_again(self):
        from fireshare import db, processed_repair
        from fireshare.models import VideoInfo
        video_id = self.add_video(b'clip')
        derived = self.processed / 'derived' / video_id
        derived.mkdir(parents=True)
        (derived / f'{video_id}-720p.mp4').write_bytes(b'kept')
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            vi.has_480p = vi.has_720p = vi.has_1080p = True
            db.session.commit()
        self.add_remote_object('video', video_id, name=f'{video_id}-1080p.mp4')
        with self.app.app_context():
            with mock.patch('fireshare.remote_storage.enabled', return_value=True):
                self.assertEqual(processed_repair.forget_missing_transcodes(), 1)
            vi = VideoInfo.query.filter_by(video_id=video_id).one()
            # Gone; still on disk; in the bucket.
            self.assertEqual((vi.has_480p, vi.has_720p, vi.has_1080p), (False, True, True))

    def test_image_previews_gone_from_disk_are_made_again(self):
        from fireshare import processed_repair
        from fireshare.models import ImageInfo
        image_id = self.add_image()
        with self.app.app_context():
            self.assertEqual(processed_repair.forget_missing_image_files(), 2)
            info = ImageInfo.query.filter_by(image_id=image_id).one()
            self.assertEqual((info.has_webp, info.has_thumbnail), (False, False))

    def test_previews_of_an_image_with_no_original_here_are_left(self):
        from fireshare import processed_repair
        self.add_image()
        (self.images / 'shots' / 'a.png').unlink()
        with self.app.app_context():
            self.assertEqual(processed_repair.forget_missing_image_files(), 0)

    def test_the_rebuild_route_reports_and_starts_the_scans(self):
        from fireshare.api import scan
        self.add_video(b'clip')
        self.add_image()
        self.login()
        with mock.patch.object(scan, 'Popen') as popen:
            response = self.client.post('/api/manual/rebuild-processed')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json(),
                         {'video_links': 1, 'image_links': 1, 'transcodes': 0, 'image_previews': 2})
        commands = [call.args[0] for call in popen.call_args_list]
        self.assertIn(['fireshare', 'bulk-import'], commands)
        self.assertIn(['fireshare', 'scan-images'], commands)

    def test_only_library_managers_rebuild(self):
        self.assertIn(self.client.post('/api/manual/rebuild-processed').status_code, (401, 403))


if __name__ == '__main__':
    unittest.main()
