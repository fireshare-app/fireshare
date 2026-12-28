"""A scan that is stopped while adding files doesn't leave them hidden."""
import subprocess
import unittest
from unittest import mock

from PIL import Image as Picture

from apptest import AppTestCase


class InterruptedScanTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.paths = self.app.config['PATHS']
        self.login()

    def video(self, name, color='red'):
        path = self.paths['video'] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color={color}:s=160x90:d=1',
                        '-pix_fmt', 'yuv420p', str(path)], check=True)

    def image(self, name, color='red'):
        path = self.paths['images'] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Picture.new('RGB', (64, 36), color).save(path)

    def run_cli(self, *args):
        from fireshare.cli import cli
        return self.app.test_cli_runner().invoke(cli, list(args))

    def scan(self, command):
        result = self.run_cli(command)
        self.assertIsNone(result.exception, result.output)

    def stopped(self, *args):
        """Run a command that is stopped as it links the files it is adding."""
        with mock.patch('os.symlink', side_effect=PermissionError('stopped')):
            self.assertIsInstance(self.run_cli(*args).exception, PermissionError)

    def listed(self, kind):
        response = self.client.get(f'/api/{kind}?sort=updated_at desc')
        return sorted(item['path'] for item in response.get_json()[kind])

    def count(self, *models):
        with self.app.app_context():
            return [model.query.count() for model in models]

    def drop_info(self, model):
        """What a scan of an earlier version left when it was stopped."""
        from fireshare import db
        with self.app.app_context():
            model.query.delete()
            db.session.commit()

    def test_a_stopped_video_scan_adds_nothing_and_the_next_one_adds_them(self):
        from fireshare.models import Video, VideoInfo
        self.video('2026/one.mp4')
        self.stopped('scan-videos')
        self.assertEqual(self.count(Video, VideoInfo), [0, 0])
        self.scan('scan-videos')
        self.assertEqual(self.listed('videos'), ['2026/one.mp4'])

    def test_a_half_added_video_is_finished(self):
        from fireshare.models import Video, VideoInfo
        self.video('2026/one.mp4')
        self.scan('scan-videos')
        self.drop_info(VideoInfo)
        self.video('2026/two.mp4', 'blue')
        self.assertEqual(self.listed('videos'), [])
        for _ in range(2):
            self.scan('scan-videos')
            self.assertEqual(self.listed('videos'), ['2026/one.mp4', '2026/two.mp4'])
            self.assertEqual(self.count(Video, VideoInfo), [2, 2])
        with self.app.app_context():
            info = VideoInfo.query.filter_by(title='one').one()
            self.assertTrue(info.private)
            self.assertEqual((info.width, info.height), (160, 90))

    def test_a_half_added_video_made_faststart_since_is_finished(self):
        from fireshare import faststart_library
        from fireshare.models import Video, VideoInfo
        self.video('2026/one.mp4')
        self.scan('scan-videos')
        self.drop_info(VideoInfo)
        with self.app.app_context():
            self.assertEqual(faststart_library.remux_video(Video.query.one()), 'remuxed')
        self.scan('scan-videos')
        self.assertEqual(self.listed('videos'), ['2026/one.mp4'])
        self.assertEqual(self.count(Video, VideoInfo), [1, 1])

    def test_images_the_same(self):
        from fireshare.models import Image, ImageInfo
        self.image('shots/one.png')
        self.stopped('scan-images')
        self.assertEqual(self.count(Image, ImageInfo), [0, 0])
        self.scan('scan-images')
        self.assertEqual(self.listed('images'), ['shots/one.png'])
        self.drop_info(ImageInfo)
        self.assertEqual(self.listed('images'), [])
        for _ in range(2):
            self.scan('scan-images')
            self.assertEqual(self.listed('images'), ['shots/one.png'])
            self.assertEqual(self.count(Image, ImageInfo), [1, 1])

    def test_a_stopped_image_upload_adds_nothing(self):
        from fireshare.models import Image, ImageInfo
        self.image('shots/one.png')
        path = str(self.paths['images'] / 'shots/one.png')
        self.stopped('scan-image', '--path', path)
        self.assertEqual(self.count(Image, ImageInfo), [0, 0])
        self.run_cli('scan-image', '--path', path)
        self.assertEqual(self.listed('images'), ['shots/one.png'])


if __name__ == '__main__':
    unittest.main()
