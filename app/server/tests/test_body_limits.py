"""Tests for how large a request nginx takes (app/nginx/prod.conf). It saves a body to its
temp folder before the app sees it, so a route without a limit lets anyone fill the disk.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

import test_editor_files

SERVER = Path(__file__).resolve().parents[1]
VIDEO_ID = '0123456789abcdef0123456789abcdef'

# Every route that takes a file of any size.
UPLOADS = (
    '/api/upload',
    '/api/upload/public',
    '/api/upload/token',
    '/api/upload/token/chunked',
    '/api/upload/image',
    '/api/upload/image/public',
    '/api/uploadChunked',
    '/api/uploadChunked/public',
    '/api/account/avatar',
    '/api/account/banner',
    f'/api/video/{VIDEO_ID}/poster/custom',
    f'/api/collections/{VIDEO_ID}/thumbnail',
    '/api/games/custom',
    '/api/games/custom/12',
)

# Where the app reads a file or a raw body. A new one needs its route in UPLOADS, and in
# prod.conf, if the file can be over the limit.
READS_FILES = {
    'account_requests.py', 'collection.py', 'custom_games.py', 'desktop.py', 'image.py',
    'private.py', 'profile.py', 'quick_share.py', 'upload.py', 'upload_tokens.py', 'video.py',
}


class BodyLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_editor_files.NginxConfigTests.setUpClass.__func__(cls)

    def limit(self, uri):
        """client_max_body_size where uri is answered; nginx's own default is 1m."""
        found = re.search(r'client_max_body_size\s+(\w+);', test_editor_files.NginxConfigTests.serving(self, uri)[1])
        return found.group(1) if found else '1m'

    def test_uploads_have_no_limit_and_are_not_saved_first(self):
        for uri in UPLOADS:
            with self.subTest(uri=uri):
                self.assertEqual(self.limit(uri), '0')
                self.assertRegex(test_editor_files.NginxConfigTests.serving(self, uri)[1], r'proxy_request_buffering\s+off;')

    def test_everything_else_is_limited(self):
        for uri in ('/api/login', '/api/login/mfa', '/api/account/request', '/api/account/password',
                    '/api/quick', '/api/quick/lookup', '/api/quick/abc123/finish', '/api/video/view',
                    '/api/upload-room', '/api/account/upload-tokens', '/api/account/avatars',
                    '/api/tags/bulk-assign', '/api/media/delete', '/api/games/custom/12/x', '/x/api/upload'):
            with self.subTest(uri=uri):
                self.assertEqual(self.limit(uri), '10m')

    def test_no_other_location_is_unlimited(self):
        unlimited = [pattern for _, pattern, body in self.locations if re.search(r'client_max_body_size\s+0;', body)]
        self.assertEqual(len(unlimited), 1, unlimited)

    def test_a_quick_share_part_fits(self):
        from fireshare.api.quick_share import PART_BYTES
        self.assertEqual(self.limit('/api/quick/abc123/data'), f'{PART_BYTES // 2**20}m')

    def test_a_part_of_a_private_file_fits(self):
        from fireshare.private_files import PART_BYTES
        self.assertLess(PART_BYTES, int(self.limit(f'/api/private/files/{VIDEO_ID}/data').removesuffix('m')) * 2**20)

    def test_a_picture_from_hearth_fits(self):
        from fireshare.api.desktop import PICTURE_MOST, _body_most
        from fireshare.api.profile import AVATAR_MAX_UPLOAD_BYTES
        for uri, most in (('/api/app/my-picture', AVATAR_MAX_UPLOAD_BYTES), ('/api/app/my-banner', AVATAR_MAX_UPLOAD_BYTES),
                          ('/api/app/server-picture', PICTURE_MOST)):
            with self.subTest(uri=uri):
                self.assertLess(_body_most(most), int(self.limit(uri).removesuffix('m')) * 2**20)

    def test_no_new_route_takes_a_file(self):
        reads = {path.name for path in (SERVER / 'fireshare' / 'api').glob('*.py')
                 if re.search(r'request\.(files|stream)\b', path.read_text())}
        self.assertEqual(reads, READS_FILES)


if __name__ == '__main__':
    unittest.main()
