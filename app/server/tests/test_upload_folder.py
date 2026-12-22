"""Tests that an upload's folder can never put the file outside the media roots.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import itertools
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare.api.helpers import resolve_upload_directory, sanitize_upload_folder

# Each of these came out of the old sanitizer as "..": it stripped the leading dots,
# then the whitespace, which left the dots behind the whitespace in front.
ESCAPES = ['. ..', '.. ..', ' . .. ', '...  ..', '.　..', '.\xa0..', '. ..']


class SanitizeUploadFolderTest(unittest.TestCase):
    def test_names_that_used_to_become_dot_dot_fall_back_to_the_default(self):
        for name in ESCAPES + ['..', '.', '. .', '. . ..', ' ', '', None]:
            with self.subTest(name=name):
                self.assertIsNone(sanitize_upload_folder(name))

    def test_ordinary_names_are_kept(self):
        self.assertEqual(sanitize_upload_folder('clips'), 'clips')
        self.assertEqual(sanitize_upload_folder('  Zenless Zone Zero  '), 'Zenless Zone Zero')
        self.assertEqual(sanitize_upload_folder('v1.2 . final.'), 'v1.2 . final.')

    def test_leading_dots_and_space_are_dropped_from_a_real_name(self):
        self.assertEqual(sanitize_upload_folder('.hidden'), 'hidden')
        self.assertEqual(sanitize_upload_folder('. .. clips'), 'clips')
        self.assertEqual(sanitize_upload_folder('.　..clips'), 'clips')

    def test_separators_become_dashes(self):
        self.assertEqual(sanitize_upload_folder('../etc'), '-etc')
        self.assertEqual(sanitize_upload_folder('a/b\\c'), 'a-b-c')
        self.assertEqual(sanitize_upload_folder('/etc'), '-etc')
        self.assertEqual(sanitize_upload_folder('.\t..'), '-..')  # control characters too

    def test_no_input_leaves_the_folder_it_is_joined_to(self):
        root = Path('/srv/videos')
        alphabet = ['.', ' ', '\t', '\xa0', '　', ' ', '/', 'a']
        for length in range(1, 6):
            for chars in itertools.product(alphabet, repeat=length):
                name = ''.join(chars)
                folder = sanitize_upload_folder(name)
                if folder is None:
                    continue
                with self.subTest(name=name, folder=folder):
                    self.assertFalse(folder.startswith('.'))
                    self.assertEqual(folder, folder.strip())
                    self.assertNotIn('/', folder)
                    self.assertEqual(resolve_upload_directory(root, folder).parent, root)


class ResolveUploadDirectoryTest(unittest.TestCase):
    def test_folders_inside_the_root(self):
        root = Path('/srv/videos')
        self.assertEqual(resolve_upload_directory(root, 'clips'), root / 'clips')
        self.assertEqual(resolve_upload_directory(root, 'public uploads'), root / 'public uploads')
        self.assertEqual(resolve_upload_directory('/srv/videos', 'a/b'), root / 'a' / 'b')

    def test_folders_outside_the_root(self):
        for folder in ['..', '../x', 'a/../../x', '/etc', '/srv/videos-other']:
            with self.subTest(folder=folder):
                self.assertIsNone(resolve_upload_directory('/srv/videos', folder))


class _PublicUploadTest(unittest.TestCase):
    """An anonymous visitor uploading to a fresh install, where public uploads and
    public folder choice are both on by default.

    The media roots sit in their own directory, so anything written one level up
    shows in self.media.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='fireshare-test-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = mock.patch.object(tempfile, 'tempdir', self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.media = os.path.join(self.tmp, 'media')
        self.videos = os.path.join(self.media, 'videos')
        self.images = os.path.join(self.media, 'images')
        env = {
            'DATA_DIRECTORY': os.path.join(self.tmp, 'data'),
            'VIDEO_DIRECTORY': self.videos,
            'PROCESSED_DIRECTORY': os.path.join(self.tmp, 'processed'),
            'IMAGE_DIRECTORY': self.images,
            'ENVIRONMENT': 'test',
            'SECRET_KEY': 'test',
        }
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

        from fireshare import create_app, db
        from fireshare.api import image, upload
        self.app = create_app()
        self.app.config['TESTING'] = True
        with self.app.app_context():
            db.create_all()
        self.client = self.app.test_client()
        for module, name in ((upload, '_launch_scan_video'), (image, '_launch_scan_image')):
            patcher = mock.patch.object(module, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        # These uploads are stand-in bytes, not real videos; accept them past the content
        # check (util.get_media_info's whitelist path, GHSA-ccq4), which is tested for real
        # in test_upload_security. Every other get_media_info call still runs.
        from fireshare import util
        _real = util.get_media_info
        p2 = mock.patch.object(util, 'get_media_info',
                               lambda path, formats=None, _r=_real:
                                   ([{'codec_type': 'video'}] if formats else _r(path)))
        p2.start()
        self.addCleanup(p2.stop)

    def set_app_config(self, **values):
        import json
        path = os.path.join(self.tmp, 'data', 'config.json')
        with open(path) as f:
            config = json.load(f)
        config['app_config'].update(values)
        with open(path, 'w') as f:
            json.dump(config, f)

    def assertOnlyMediaRoots(self):
        self.assertEqual(sorted(os.listdir(self.media)), ['images', 'videos'])

    def assertSavedIn(self, root, folder, filename):
        self.assertTrue(os.path.isfile(os.path.join(root, folder, filename)),
                        f'{filename} is not in {folder}: {list(os.walk(root))}')


class PublicVideoUploadTest(_PublicUploadTest):
    def upload(self, folder, filename='clip.mp4'):
        return self.client.post('/api/upload/public', data={
            'folder': folder,
            'file': (io.BytesIO(os.urandom(64)), filename),
        }, content_type='multipart/form-data')

    def upload_chunked(self, folder, filename='clip.mp4'):
        data = os.urandom(64)
        return self.client.post('/api/uploadChunked/public', data={
            'folder': folder,
            'chunkPart': '1',
            'totalChunks': '1',
            'checkSum': 'abc123',
            'fileSize': str(len(data)),
            'blob': (io.BytesIO(data), filename),
        }, content_type='multipart/form-data')

    def test_an_escaping_folder_lands_in_the_public_folder(self):
        for i, folder in enumerate(ESCAPES):
            with self.subTest(folder=folder):
                response = self.upload(folder, f'clip{i}.mp4')
                self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
                self.assertSavedIn(self.videos, 'public uploads', f'clip{i}.mp4')
                self.assertOnlyMediaRoots()

    def test_an_escaping_folder_lands_in_the_public_folder_chunked(self):
        for i, folder in enumerate(ESCAPES):
            with self.subTest(folder=folder):
                response = self.upload_chunked(folder, f'part{i}.mp4')
                self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
                self.assertSavedIn(self.videos, 'public uploads', f'part{i}.mp4')
                self.assertOnlyMediaRoots()

    def test_a_chosen_folder_is_still_used(self):
        response = self.upload('Zenless Zone Zero')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertSavedIn(self.videos, 'Zenless Zone Zero', 'clip.mp4')

    def test_a_default_folder_outside_the_root_is_refused(self):
        self.set_app_config(public_upload_folder_name='../escaped', allow_public_folder_selection=False)
        self.assertEqual(self.upload('ignored').status_code, 400)
        self.assertEqual(self.upload_chunked('ignored').status_code, 400)
        self.assertOnlyMediaRoots()


class PublicImageUploadTest(_PublicUploadTest):
    def upload(self, folder, filename='shot.png'):
        return self.client.post('/api/upload/image/public', data={
            'folder': folder,
            'file': (io.BytesIO(b'\x89PNG\r\n\x1a\n' + os.urandom(32)), filename),
        }, content_type='multipart/form-data')

    def test_an_escaping_folder_lands_in_the_public_folder(self):
        for i, folder in enumerate(ESCAPES):
            with self.subTest(folder=folder):
                response = self.upload(folder, f'shot{i}.png')
                self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
                self.assertSavedIn(self.images, 'public uploads', f'shot{i}.png')
                self.assertOnlyMediaRoots()

    def test_a_default_folder_outside_the_root_is_refused(self):
        self.set_app_config(public_upload_folder_name='../escaped', allow_public_folder_selection=False)
        self.assertEqual(self.upload('ignored').status_code, 400)
        self.assertOnlyMediaRoots()


if __name__ == '__main__':
    unittest.main()
