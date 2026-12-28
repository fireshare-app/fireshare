"""Tests for the largest upload allowed (MAX_UPLOAD_SIZE_GB), the largest picture a video
may have (MAX_UPLOAD_RESOLUTION), the check for room on the disk, and what Settings >
Storage is told.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import collections
import io
import os
import unittest
from unittest import mock

from apptest import AppTestCase

GIB = 1024 ** 3
MAX = 4096
Usage = collections.namedtuple('usage', 'total used free')


class UploadCase(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload
        self._patch(mock.patch.object(upload, '_launch_scan_video'))
        self._patch(mock.patch.object(image, '_launch_scan_image'))

    def disk(self, free, total=100 * GIB):
        from fireshare import upload_limits
        self._patch(mock.patch.object(upload_limits.shutil, 'disk_usage',
                                      lambda path: Usage(total, total - free, free)))

    def whole(self, size, url='/api/upload/public', name='clip.mp4'):
        return self.client.post(url, data={'file': (io.BytesIO(b'a' * size), name)},
                                content_type='multipart/form-data')

    def part(self, number, total, file_size, size):
        return self.client.post('/api/uploadChunked/public', data={
            'chunkPart': str(number), 'totalChunks': str(total), 'checkSum': 'abc', 'fileSize': str(file_size),
            'blob': (io.BytesIO(b'a' * size), 'clip.mp4'),
        }, content_type='multipart/form-data')

    def files(self):
        return sorted(name for _, _, names in os.walk(self.videos) for name in names)


class MaxUploadSizeTest(UploadCase):
    env = {'MAX_UPLOAD_SIZE_GB': str(MAX / GIB)}

    def test_a_file_at_the_limit_is_taken(self):
        self.assertEqual(self.whole(MAX).status_code, 201)

    def test_a_larger_file_is_refused_with_the_limit(self):
        response = self.whole(MAX + 1)
        self.assertEqual(response.status_code, 413)
        self.assertIn('largest upload', response.get_data(as_text=True))
        self.assertEqual(self.files(), [])

    def test_a_chunked_upload_is_refused_on_its_first_part(self):
        self.assertEqual(self.part(1, 3, MAX * 2, 100).status_code, 413)
        self.assertEqual(self.files(), [])

    def test_a_larger_image_is_refused(self):
        self.assertEqual(self.whole(MAX + 1, '/api/upload/image/public', 'shot.png').status_code, 413)

    def test_the_pages_are_told(self):
        self.assertEqual(self.client.get('/api/config').get_json()['max_upload_bytes'], MAX)


class NoMaxUploadSizeTest(UploadCase):
    def test_any_size_is_taken(self):
        self.assertEqual(self.whole(MAX * 4).status_code, 201)
        self.assertIsNone(self.client.get('/api/config').get_json()['max_upload_bytes'])


class BadMaxUploadSizeTest(unittest.TestCase):
    def test_the_server_does_not_start(self):
        for value in ('lots', '-1', 'nan'):
            with self.subTest(value):
                case = NoMaxUploadSizeTest('test_any_size_is_taken')
                case.env = {'MAX_UPLOAD_SIZE_GB': value}
                try:
                    with self.assertRaises(SystemExit):
                        case.setUp()
                finally:
                    case.doCleanups()


class MaxUploadResolutionTest(UploadCase):
    env = {'MAX_UPLOAD_RESOLUTION': '1440p'}

    def video(self, width, height, *more):
        """Have the next uploads be videos of this size, as ffprobe would report them."""
        from fireshare import util
        streams = [{'codec_type': 'audio'}, {'codec_type': 'video', 'width': width, 'height': height}, *more]
        self._patch(mock.patch.object(util, 'get_media_info', lambda path, formats=None: streams))

    def test_a_video_at_the_limit_is_taken(self):
        self.video(2560, 1440)
        self.assertEqual(self.whole(100).status_code, 201)
        self.assertEqual(self.files(), ['clip.mp4'])

    def test_a_larger_one_is_deleted_and_refused_with_the_limit(self):
        self.video(3440, 1440)
        response = self.whole(100)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_data(as_text=True),
                         'This video is 3440x1440, which is larger than this server takes. '
                         'The largest video it takes is 1440p (2560x1440).')
        self.assertEqual(self.files(), [])

    def test_it_is_counted_in_pixels_so_an_upright_video_is_the_same(self):
        self.video(1440, 2560)
        self.assertEqual(self.whole(100).status_code, 201)
        self.video(1440, 2562)
        self.assertEqual(self.whole(100, name='tall.mp4').status_code, 413)

    def test_cover_art_is_not_the_picture(self):
        self.video(1920, 1080, {'codec_type': 'video', 'width': 4000, 'height': 4000,
                                'disposition': {'attached_pic': 1}})
        self.assertEqual(self.whole(100).status_code, 201)

    def test_a_chunked_upload_is_refused_once_it_is_whole(self):
        self.video(3840, 2160)
        self.assertEqual(self.part(1, 2, 200, 100).status_code, 202)
        self.assertEqual(self.part(2, 2, 200, 100).status_code, 413)
        self.assertEqual(self.files(), [])

    def test_a_token_upload_is_refused_too(self):
        from fireshare.api import upload_tokens
        self._patch(mock.patch.object(upload_tokens, '_launch_scan_video'))
        self.login()
        made = self.client.post('/api/account/upload-tokens', json={'name': 'test'})
        headers = {'Authorization': f"Bearer {made.get_json()['token']['secret']}"}
        self.video(3440, 1440)
        response = self.app.test_client().post('/api/upload/token', headers=headers, data={
            'file': (io.BytesIO(b'a' * 100), 'clip.mp4')}, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.files(), [])
        told = self.app.test_client().get('/api/upload/token', headers=headers).get_json()
        self.assertEqual(told['max_upload_resolution'], {'width': 2560, 'height': 1440, 'label': '1440p (2560x1440)'})

    def test_the_pages_are_told(self):
        self.assertEqual(self.client.get('/api/config').get_json()['max_upload_resolution'],
                         {'width': 2560, 'height': 1440, 'label': '1440p (2560x1440)'})


class NoMaxUploadResolutionTest(UploadCase):
    def test_any_video_is_taken(self):
        from fireshare import util
        self._patch(mock.patch.object(util, 'get_media_info', lambda path, formats=None: [
            {'codec_type': 'video', 'width': 7680, 'height': 4320}]))
        self.assertEqual(self.whole(100).status_code, 201)
        self.assertIsNone(self.client.get('/api/config').get_json()['max_upload_resolution'])


class MaxUploadResolutionSettingTest(unittest.TestCase):
    def test_what_it_takes(self):
        from fireshare.upload_limits import parse_resolution, resolution_label
        for value, expected in ((None, None), ('', None), ('0', None), ('1440p', (2560, 1440)), (' 4K ', (3840, 2160)),
                                ('3440x1440', (3440, 1440)), ('1920X1080', (1920, 1080))):
            with self.subTest(value):
                self.assertEqual(parse_resolution(value), expected)
        self.assertEqual(resolution_label((3440, 1440)), '3440x1440')
        self.assertEqual(resolution_label((1920, 1080)), '1080p (1920x1080)')

    def test_the_server_does_not_start_on_anything_else(self):
        for value in ('big', '1440', '0x1440', '2560x', '-1'):
            with self.subTest(value):
                case = NoMaxUploadResolutionTest('test_any_video_is_taken')
                case.env = {'MAX_UPLOAD_RESOLUTION': value}
                try:
                    with self.assertRaises(SystemExit):
                        case.setUp()
                finally:
                    case.doCleanups()


def picture(width, height, fmt='PNG'):
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', (width, height), (200, 30, 30)).save(out, fmt)
    return out.getvalue()


class MaxImagePixelsTest(UploadCase):
    env = {'MAX_IMAGE_PIXELS': '1200'}

    def send(self, content, url='/api/upload/image/public', name='shot.png', **headers):
        return self.client.post(url, data={'file': (io.BytesIO(content), name, 'image/png')}, headers=headers,
                                content_type='multipart/form-data')

    def saved(self):
        return sorted(name for _, _, names in os.walk(self.images) for name in names)

    def test_an_image_at_the_limit_is_taken_whole(self):
        content = picture(40, 30)
        self.assertEqual(self.send(content).status_code, 201)
        self.assertEqual(next(self.images.rglob('shot.png')).read_bytes(), content)

    def test_a_larger_one_is_refused_without_being_decoded(self):
        from PIL import Image
        with mock.patch('PIL.ImageFile.ImageFile.load', side_effect=AssertionError):
            response = self.send(picture(41, 30))
            self.assertEqual(response.status_code, 413)
            self.assertIn('shot.png is 41x30', response.get_data(as_text=True))
            # Past the size where Pillow itself objects.
            with mock.patch.object(Image, 'MAX_IMAGE_PIXELS', 100):
                self.assertEqual(self.send(picture(41, 30)).status_code, 413)
        self.assertEqual(self.saved(), [])

    def test_a_token_upload_is_refused_too(self):
        from fireshare.api import upload_tokens
        self._patch(mock.patch.object(upload_tokens, '_launch_scan_image'))
        self.login()
        made = self.client.post('/api/account/upload-tokens', json={'name': 'test'})
        bearer = {'Authorization': f"Bearer {made.get_json()['token']['secret']}"}
        self.assertEqual(self.send(picture(41, 30), '/api/upload/token', **bearer).status_code, 413)
        self.assertEqual(self.saved(), [])
        self.assertEqual(self.send(picture(40, 30), '/api/upload/token', **bearer).status_code, 201)
        told = self.client.get('/api/upload/token', headers=bearer).get_json()
        self.assertEqual(told['max_image_pixels'], 1200)

    def test_an_avatar_is_refused(self):
        self.login()
        self.assertEqual(self.send(picture(41, 30), '/api/account/avatar').status_code, 400)
        self.assertEqual(self.send(picture(40, 30), '/api/account/avatar').status_code, 200)

    def test_no_copies_are_made_of_a_larger_one_a_scan_finds(self):
        from fireshare import util
        src, out = self.images / 'big.png', self.images / 'out.webp'
        src.write_bytes(picture(41, 30))
        with self.app.app_context():
            for make in (util.create_image_webp, util.create_image_thumbnail):
                with mock.patch('PIL.ImageFile.ImageFile.load', side_effect=AssertionError):
                    self.assertFalse(make(src, out))
                self.assertFalse(out.exists())
            src.write_bytes(picture(40, 30))
            self.assertTrue(util.create_image_webp(src, out))

    def test_a_jpeg_that_decodes_small_still_gets_its_thumbnail(self):
        from fireshare import util
        src, out = self.images / 'big.jpg', self.images / 'out.webp'
        src.write_bytes(picture(160, 80, 'JPEG'))
        with self.app.app_context():
            self.assertTrue(util.create_image_thumbnail(src, out, max_width=20))
            self.assertFalse(util.create_image_webp(src, out))


class ImagePixelsSettingTest(unittest.TestCase):
    def test_what_it_takes(self):
        from fireshare.upload_limits import parse_image_pixels
        for value, expected in ((None, 50_000_000), ('', 50_000_000), ('0', 0), (' 25000000 ', 25_000_000)):
            self.assertEqual(parse_image_pixels(value), expected, value)
        for value in ('50MP', '-1', '1.5', 'nan'):
            with self.assertRaises(ValueError):
                parse_image_pixels(value)

    def test_the_server_does_not_start_on_anything_else(self):
        case = NoMaxUploadSizeTest('test_any_size_is_taken')
        case.env = {'MAX_IMAGE_PIXELS': 'big'}
        try:
            with self.assertRaises(SystemExit):
                case.setUp()
        finally:
            case.doCleanups()

    def test_a_limit_above_pillows_own_is_kept(self):
        from PIL import Image
        from fireshare.upload_limits import allow_large_images
        with mock.patch.object(Image, 'MAX_IMAGE_PIXELS', 1000):
            allow_large_images(50_000_000)
            self.assertEqual(Image.MAX_IMAGE_PIXELS, 1000)
            allow_large_images(200_000_000)
            self.assertEqual(Image.MAX_IMAGE_PIXELS, 200_000_000)


class DiskRoomTest(UploadCase):
    def setUp(self):
        super().setUp()
        from fireshare.upload_limits import SPARE_BYTES
        self.spare = SPARE_BYTES

    def test_an_upload_that_leaves_the_spare_room_is_taken(self):
        self.disk(self.spare + 1000)
        self.assertEqual(self.whole(1000).status_code, 201)

    def test_one_that_would_not_is_refused(self):
        self.disk(self.spare + 999)
        response = self.whole(1000)
        self.assertEqual(response.status_code, 507)
        self.assertNotIn('cloud storage', response.get_data(as_text=True))
        self.assertEqual(self.files(), [])

    def test_the_first_part_needs_room_for_the_file_and_for_joining_it(self):
        self.disk(self.spare + 2999)
        self.assertEqual(self.part(1, 2, 2000, 1000).status_code, 507)
        self.disk(self.spare + 3000)
        self.assertEqual(self.part(1, 2, 2000, 1000).status_code, 202)

    def test_a_later_part_needs_room_for_itself(self):
        self.assertEqual(self.part(1, 3, 3000, 1000).status_code, 202)
        self.disk(self.spare + 999)
        self.assertEqual(self.part(2, 3, 3000, 1000).status_code, 507)
        self.disk(self.spare + 1000)
        self.assertEqual(self.part(2, 3, 3000, 1000).status_code, 202)

    def test_parts_already_here_are_not_asked_room_for_again(self):
        self.assertEqual(self.part(2, 2, 2000, 1000).status_code, 202)
        self.disk(self.spare + 2000)
        self.assertEqual(self.part(1, 2, 2000, 1000).status_code, 201)

    def test_a_disk_that_gives_no_size_is_not_held_against_an_upload(self):
        self.disk(0, total=0)
        self.assertEqual(self.whole(1000).status_code, 201)

    def test_an_image_needs_room_too(self):
        self.disk(self.spare)
        self.assertEqual(self.whole(1000, '/api/upload/image/public', 'shot.png').status_code, 507)

    def test_the_upload_queue_can_ask(self):
        self.assertEqual(self.client.get('/api/upload-room').status_code, 401)
        self.login()
        self.disk(self.spare + 500, total=self.spare + 9000)
        self.assertEqual(self.client.get('/api/upload-room').get_json(),
                         {'room_bytes': 500, 'capacity_bytes': 9000, 'frees_up': False})
        self.disk(self.spare - 1)
        self.assertEqual(self.client.get('/api/upload-room').get_json()['room_bytes'], 0)


class TokenUploadTest(UploadCase):
    env = {'MAX_UPLOAD_SIZE_GB': str(MAX / GIB), 'STORAGE_LIMIT_GB': '1'}

    def setUp(self):
        super().setUp()
        from fireshare.api import upload_tokens
        self._patch(mock.patch.object(upload_tokens, '_launch_scan_video'))
        self.login()
        made = self.client.post('/api/account/upload-tokens', json={'name': 'test'})
        self.assertIn(made.status_code, (200, 201), made.get_data(as_text=True))
        self.headers = {'Authorization': f"Bearer {made.get_json()['token']['secret']}"}

    def send(self, size):
        return self.app.test_client().post('/api/upload/token', headers=self.headers, data={
            'file': (io.BytesIO(b'a' * size), 'clip.mp4')}, content_type='multipart/form-data')

    def test_the_limits_hold_for_tokens(self):
        from fireshare import storage_usage
        from fireshare.upload_limits import SPARE_BYTES
        self.assertEqual(self.send(MAX + 1).status_code, 413)
        with self.app.app_context():
            storage_usage.library_usage(refresh=True)
        self.disk(SPARE_BYTES)
        self.assertEqual(self.send(1000).status_code, 507)
        with self.app.app_context():
            self.assertEqual(storage_usage.library_usage()['used_bytes'], 0)

    def test_a_token_is_told_the_largest_upload(self):
        response = self.app.test_client().get('/api/upload/token', headers=self.headers)
        self.assertEqual(response.get_json()['max_upload_bytes'], MAX)


class StoragePageTest(AppTestCase):
    def test_only_an_administrator_sees_it(self):
        self.add_user('sam', ['upload'])
        self.assertEqual(self.client.get('/api/storage').status_code, 401)
        self.assertEqual(self.as_user('sam').get('/api/storage').status_code, 403)

    def test_without_a_bucket_everything_is_on_disk(self):
        self.add_video(b'a' * 700)
        self.login()
        body = self.client.get('/api/storage').get_json()
        self.assertIsNone(body['cloud'])
        self.assertEqual((body['library']['used_bytes'], body['disk']['used_bytes']), (700, 700))
        # Every folder of the test's is in one temporary directory, so on one disk.
        self.assertEqual([d['folders'] for d in body['disk']['disks']], [['videos', 'images', 'processed', 'data']])
        self.assertGreater(body['disk']['disks'][0]['total_bytes'], 0)
        sidebar = self.client.get('/api/folder-size').get_json()
        self.assertEqual((sidebar['disk_bytes'], sidebar['cloud_bytes']), (700, None))


class CloudStoragePageTest(AppTestCase):
    env = {'S3_BUCKET': 'clips', 'STORAGE_LIMIT_GB': '1'}

    def test_disk_and_cloud_are_told_apart(self):
        self.add_video(b'a' * 700)
        moved = self.add_video(b'b' * 50, path='clips/moved.mp4')
        (self.videos / 'clips/moved.mp4').unlink()
        self.add_remote_object('video', moved, size=2000)
        self.login()
        body = self.client.get('/api/storage').get_json()
        self.assertEqual((body['library']['used_bytes'], body['library']['limit_bytes']), (2700, GIB))
        self.assertEqual(body['disk']['used_bytes'], 700)
        self.assertEqual(body['cloud'], {'used_bytes': 2000, 'bucket': 'clips', 'offload_delay_minutes': 10})
        sidebar = self.client.get('/api/folder-size').get_json()
        self.assertEqual((sidebar['size_bytes'], sidebar['disk_bytes'], sidebar['cloud_bytes']), (2700, 700, 2000))
        self.assertTrue(self.client.get('/api/upload-room').get_json()['frees_up'])


if __name__ == '__main__':
    unittest.main()
