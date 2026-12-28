"""Tests for turning an upload away by its size before its body is read (upload_body.py).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import collections
import io
import json
import os
import tempfile
from unittest import mock

from apptest import AppTestCase
from test_body_limits import UPLOADS, VIDEO_ID

KIB, MIB, GIB = 1024, 1024 ** 2, 1024 ** 3
MAX = 4 * MIB
Usage = collections.namedtuple('usage', 'total used free')
BOUNDARY = 'a-boundary'
GAME_ID = 1_000_000_012  # above models.CUSTOM_GAME_ID_BASE
# The largest body Fireshare may look at before it decides.
AT_MOST = MAX + 18 * MIB


class Body:
    """A form holding one large file, made as it is read, which counts what was read."""

    def __init__(self, size, field='file', name='clip.mp4', after=()):
        self.head = (f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
                     'Content-Type: image/png\r\n\r\n').encode()
        self.tail = b''.join(f'\r\n--{BOUNDARY}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}'.encode()
                             for key, value in after) + f'\r\n--{BOUNDARY}--\r\n'.encode()
        self.size = size
        self.length = len(self.head) + size + len(self.tail)
        self.taken = 0

    def read(self, size=-1):
        if size is None or size < 0:
            size = self.length
        out = b''
        while size > 0 and self.taken < self.length:
            at = self.taken
            if at < len(self.head):
                piece = self.head[at:at + size]
            elif at < len(self.head) + self.size:
                piece = b'a' * min(size, len(self.head) + self.size - at)
            else:
                at -= len(self.head) + self.size
                piece = self.tail[at:at + size]
            out += piece
            size -= len(piece)
            self.taken += len(piece)
        return out


class BodyCase(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import image, upload, upload_tokens
        for module, name in ((upload, '_launch_scan_video'), (upload_tokens, '_launch_scan_video'),
                             (image, '_launch_scan_image'), (upload_tokens, '_launch_scan_image')):
            self._patch(mock.patch.object(module, name))
        self.saved_to_temp = []
        real = tempfile.SpooledTemporaryFile.rollover

        def rollover(file):
            self.saved_to_temp.append(file)
            real(file)
        self._patch(mock.patch.object(tempfile.SpooledTemporaryFile, 'rollover', rollover))
        self.login()
        made = self.client.post('/api/account/upload-tokens', json={'name': 'test'})
        self.bearer = {'Authorization': f"Bearer {made.get_json()['token']['secret']}"}

    def send(self, url, body, length=True, method='POST', **headers):
        """Send body, with its length or without one, as gunicorn hands it over."""
        if '/token' in url:
            headers.update(self.bearer)
        # Given here because the test client writes a body and a boundary of its own.
        environ = {'wsgi.input': body, 'wsgi.input_terminated': True,
                   'CONTENT_TYPE': f'multipart/form-data; boundary={BOUNDARY}'}
        if length:
            environ['CONTENT_LENGTH'] = str(body.length)
        else:
            headers['Transfer-Encoding'] = 'chunked'
        return self.client.open(url, method=method, headers=headers, environ_overrides=environ)

    def part(self, size, number=1, total=1, file_size=None, url='/api/uploadChunked', length=True, check_sum='abc'):
        return self.send(url, Body(size, 'blob', after=(
            ('chunkPart', number), ('totalChunks', total), ('checkSum', check_sum), ('fileName', 'clip.mp4'),
            ('fileSize', file_size or size))), length)

    def disk(self, free, total=100 * GIB, temp=None):
        """The free space on the disk; temp is that of the temp folder's own disk."""
        from fireshare import upload_limits

        def usage(path):
            left = temp if temp is not None and path == tempfile.gettempdir() else free
            return Usage(total, total - left, left)
        self._patch(mock.patch.object(upload_limits.shutil, 'disk_usage', usage))

    def assertUntouched(self, body):
        self.assertEqual((body.taken, self.saved_to_temp), (0, []))

    def assertLetGo(self):
        """What was saved to the temp folder of a body stopped partway is gone again."""
        self.assertTrue(all(file.closed for file in self.saved_to_temp))

    def files(self):
        return sorted(name for root in (self.videos, self.images) for _, _, names in os.walk(root) for name in names)


class LargestUploadTest(BodyCase):
    env = {'MAX_UPLOAD_SIZE_GB': str(MAX / GIB)}
    WHOLE = ('/api/upload', '/api/upload/public', '/api/upload/token')
    PARTS = ('/api/uploadChunked', '/api/uploadChunked/public', '/api/upload/token/chunked')

    def test_a_larger_one_is_refused_unread(self):
        for url in self.WHOLE + self.PARTS:
            with self.subTest(url):
                body = Body(MAX * 100, 'file' if url in self.WHOLE else 'blob')
                response = self.send(url, body)
                self.assertEqual(response.status_code, 413)
                self.assertEqual(response.get_data(as_text=True),
                                 'This file is too large to upload. The largest upload this server takes is 4.0 MB.')
                self.assertUntouched(body)

    def test_without_a_length_it_is_stopped(self):
        for url in self.WHOLE + self.PARTS:
            with self.subTest(url):
                body = Body(GIB, 'file' if url in self.WHOLE else 'blob')
                response = self.send(url, body, length=False)
                self.assertEqual(response.status_code, 413)
                self.assertIn('largest upload', response.get_data(as_text=True))
                self.assertLess(body.taken, AT_MOST)
                self.assertLetGo()
        self.assertEqual(self.files(), [])

    def test_one_at_the_limit_is_taken(self):
        for n, url in enumerate(self.WHOLE):
            for length in (True, False):
                with self.subTest(url, length=length):
                    name = f'clip{n}{length}.mp4'
                    self.assertEqual(self.send(url, Body(MAX, name=name), length).status_code, 201)
                    self.assertEqual(next(self.videos.rglob(name)).stat().st_size, MAX)
        for n, url in enumerate(self.PARTS):
            for length in (True, False):
                with self.subTest(url, length=length):
                    self.assertEqual(self.part(MAX, url=url, length=length, check_sum=f'c{n}{length}').status_code, 201)

    def test_one_just_over_is_refused_once_it_is_here(self):
        self.assertEqual(self.send('/api/upload', Body(MAX + 1)).status_code, 413)
        self.assertEqual(self.files(), [])

    def test_images_are_held_to_it_each(self):
        for url in ('/api/upload/image', '/api/upload/image/public'):
            for length in (True, False):
                with self.subTest(url, length=length):
                    body = Body(MAX * 100, name='shot.png')
                    response = self.send(url, body, length)
                    self.assertEqual(response.status_code, 413)
                    self.assertEqual(response.get_data(as_text=True),
                                     'shot.png is too large to upload. The largest upload this server takes is 4.0 MB.')
                    self.assertLess(body.taken, MAX + MIB)
                    self.assertLetGo()

    def test_several_images_may_be_larger_together(self):
        pictures = [(io.BytesIO(bytes([n]) * (MAX - 1)), f'{n}.png') for n in range(3)]
        response = self.client.post('/api/upload/image', data={'file': pictures}, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.files(), ['0.png', '1.png', '2.png'])

    def test_who_may_not_upload_is_told_that_instead(self):
        config = self.data / 'config.json'
        changed = json.loads(config.read_text())
        changed['app_config']['allow_public_upload'] = False
        config.write_text(json.dumps(changed))
        for url in ('/api/upload/public', '/api/uploadChunked/public', '/api/upload/image/public'):
            self.assertEqual(self.send(url, Body(MAX * 100)).status_code, 401, url)
        self.client = self.app.test_client()
        self.bearer = {}
        for url in ('/api/upload', '/api/uploadChunked', '/api/upload/image', '/api/upload/token'):
            body = Body(MAX * 100)
            self.assertEqual(self.send(url, body).status_code, 401, url)
            self.assertUntouched(body)


class RoomTest(BodyCase):
    """Without MAX_UPLOAD_SIZE_GB, an upload is held to the room there is."""
    URLS = ('/api/upload', '/api/upload/public', '/api/upload/token', '/api/uploadChunked', '/api/uploadChunked/public',
            '/api/upload/token/chunked', '/api/upload/image', '/api/upload/image/public')

    def refused(self, size, words, length=True, urls=URLS):
        for url in urls:
            with self.subTest(url, length=length):
                body = Body(size)
                response = self.send(url, body, length)
                self.assertEqual(response.status_code, 507)
                self.assertIn(words, response.get_data(as_text=True))
                if length:
                    self.assertUntouched(body)
                else:
                    self.assertLess(body.taken, size // 2)
                    self.assertLetGo()
        self.assertEqual(self.files(), [])

    def test_the_disk(self):
        self.disk(GIB)
        self.refused(2 * GIB, "doesn't have enough free space")

    def test_the_disk_holds_it_twice_when_the_temp_folder_is_on_it_too(self):
        self.disk(GIB)
        self.refused(600 * MIB, "doesn't have enough free space")
        self.disk(GIB, temp=10 * GIB)
        self.assertEqual(self.send('/api/upload', Body(2 * MIB)).status_code, 201)

    def test_the_temp_folders_own_disk(self):
        self.disk(50 * GIB, temp=GIB)
        self.refused(2 * GIB, "doesn't have enough free space")

    def test_a_small_temp_folder_still_takes_what_fits(self):
        from fireshare import upload_limits
        self._patch(mock.patch.object(upload_limits.shutil, 'disk_usage', lambda path: (
            Usage(100 * MIB, 0, 100 * MIB) if path == tempfile.gettempdir() else Usage(100 * GIB, 0, 100 * GIB))))
        self.assertEqual(self.send('/api/upload', Body(2 * MIB)).status_code, 201)

    def test_the_disk_without_a_length(self):
        self.disk(100 * MIB)
        self.refused(GIB, "doesn't have enough free space", length=False)

    def test_the_library(self):
        self.app.config['STORAGE_LIMIT_GB'] = 5 * MIB / GIB
        self.refused(GIB, 'Not enough storage')
        self.refused(GIB, 'Not enough storage', length=False)

    def test_the_uploaders_own_limit(self):
        from fireshare import db
        from fireshare.models import User
        with self.app.app_context():
            User.query.filter_by(username='owner').one().storage_limit_bytes = 5 * MIB
            db.session.commit()
        self.refused(GIB, 'of your 5.0 MB limit')

    def test_a_part_sent_again_needs_no_more_room(self):
        self.app.config['STORAGE_LIMIT_GB'] = 8 * MIB / GIB
        whole = 9 * MIB
        self.assertEqual(self.part(5 * MIB, 2, 3, whole).status_code, 202)
        self.assertEqual(self.part(5 * MIB, 2, 3, whole).status_code, 202)
        self.assertEqual(self.part(5 * MIB, 2, 3, whole, url='/api/upload/token/chunked').status_code, 202)
        # A larger one is only refused for what it adds.
        body = Body(GIB, 'blob')
        self.assertEqual(self.send('/api/uploadChunked', body).status_code, 507)
        self.assertEqual(body.taken, 0)


class PictureTest(BodyCase):
    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import Collection, GameMetadata
        self.video = self.add_video(b'a video')
        with self.app.app_context():
            db.session.add(Collection(uuid=VIDEO_ID, title='Clips'))
            db.session.add(GameMetadata(name='A game', is_custom=True, steamgriddb_id=GAME_ID))
            db.session.commit()

    def refused(self, url, status, words, most, method='POST'):
        for length in (True, False):
            with self.subTest(url, length=length):
                self.saved_to_temp.clear()
                body = Body(GIB)
                response = self.send(url, body, length, method)
                self.assertEqual(response.status_code, status, response.get_data(as_text=True))
                self.assertIn(words, json.dumps(response.get_json()))
                if length:
                    self.assertUntouched(body)
                else:
                    self.assertLess(body.taken, most + 2 * MIB)
                    self.assertLetGo()

    def test_an_avatar_or_banner(self):
        self.refused('/api/account/avatar', 400, 'smaller than 5MB', 5 * MIB)
        self.refused('/api/account/banner', 400, 'smaller than 5MB', 5 * MIB)

    def test_the_picture_with_an_account_request(self):
        from fireshare.api import account_requests
        self._patch(mock.patch.object(account_requests, 'enabled', lambda: True))
        self.client = self.app.test_client()
        self.refused('/api/account/request', 400, 'smaller than 5MB', 5 * MIB)

    def test_a_collections_thumbnail(self):
        self.refused(f'/api/collections/{VIDEO_ID}/thumbnail', 400, 'The thumbnail image must be smaller than 20MB', 20 * MIB)

    def test_artwork(self):
        self.refused('/api/games/custom', 400, 'smaller than 20MB', 80 * MIB)
        self.refused(f'/api/games/custom/{GAME_ID}', 400, 'smaller than 20MB', 80 * MIB, method='PUT')

    def test_a_poster(self):
        self.app.config['MAX_IMAGE_PIXELS'] = 1_000_000
        self.refused(f'/api/video/{self.video}/poster/custom', 413, 'The largest is 1 megapixels', 8 * MIB)


class EveryRouteTest(BodyCase):
    env = {'MAX_UPLOAD_SIZE_GB': str(MAX / GIB)}

    def test_every_upload_route_is_checked(self):
        """A route added to test_body_limits.UPLOADS has to turn a body away unread too."""
        from fireshare import db, upload_body
        from fireshare.models import Collection, GameMetadata
        video = self.add_video(b'a video')
        with self.app.app_context():
            db.session.add(Collection(uuid=VIDEO_ID, title='Clips'))
            db.session.add(GameMetadata(name='A game', is_custom=True, steamgriddb_id=GAME_ID))
            db.session.commit()
        for url in UPLOADS:
            with self.subTest(url), mock.patch.object(upload_body, '_admit') as admit:
                url = url.replace(f'video/{VIDEO_ID}', f'video/{video}').replace('custom/12', f'custom/{GAME_ID}')
                self.client.open(url, method='PUT' if url.endswith(str(GAME_ID)) else 'POST',
                                 headers=self.bearer if '/token' in url else {})
                admit.assert_called_once()
