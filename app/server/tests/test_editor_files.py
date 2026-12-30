"""Tests for where the editor's working files are kept, and that nginx serves none of them.

The files are cut from a video's uncut original, so they hold whatever an edit cut out
or muted. nginx serves derived/<id>/ to anyone who may watch the video; these tests hold
the files out of it, and read the nginx config the container runs to check that the
names earlier versions used there are refused.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import re
import tempfile
import unittest
from pathlib import Path

from fireshare import editor_files

VIDEO_ID = '0123456789abcdef0123456789abcdef'
PROD_CONF = Path(__file__).resolve().parents[2] / 'nginx' / 'prod.conf'

# What earlier versions wrote into derived/<id>/ for the editor.
LEGACY = (
    f'{VIDEO_ID}-audio.mp3',
    f'{VIDEO_ID}-audio-0.mp3',
    f'{VIDEO_ID}-audio-12.mp3',
    f'{VIDEO_ID}-audio.1a2b3c4d.tmp.mp3',
    f'{VIDEO_ID}-audio-peaks.json',
    f'{VIDEO_ID}-audio-2-peaks.json',
    f'{VIDEO_ID}-audio-2-peaks.1a2b3c4d.json',
    'filmstrip.jpg',
    'filmstrip.1a2b3c4d.jpg',
    'tonemap-preview-original/1.0-as_stored.webp',
    'tonemap-preview-original/1.0-hable-cpu-zoom.webp',
)

# What viewers are served from derived/<id>/, which must keep working.
SERVED = (
    'poster.jpg',
    'custom_poster.webp',
    'boomerang-preview.mp4',
    f'{VIDEO_ID}-cropped.mp4',
    f'{VIDEO_ID}-720p.mp4',
    f'{VIDEO_ID}-part.json',
    'tonemap-preview/1.0-hable-cpu.webp',
)


class RemoveLegacyTests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='fireshare-editor-files-')
        self.addCleanup(self.tmp.cleanup)
        self.processed = Path(self.tmp.name)
        self.derived = self.processed / 'derived' / VIDEO_ID

    def write(self, root, names):
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x')

    def test_the_editor_files_left_in_derived_are_deleted_and_nothing_else(self):
        self.write(self.derived, LEGACY + SERVED)
        kept = self.processed / 'editor' / VIDEO_ID
        self.write(kept, (f'{VIDEO_ID}-audio-0.mp3', 'filmstrip.jpg'))

        # Nine files and the directory of tone-map frames.
        self.assertEqual(editor_files.remove_legacy(self.processed), 10)

        left = sorted(p.relative_to(self.derived).as_posix() for p in self.derived.rglob('*') if p.is_file())
        self.assertEqual(left, sorted(SERVED))
        self.assertFalse((self.derived / 'tonemap-preview-original').exists())
        # The files in their new place are not touched.
        self.assertEqual(sorted(p.name for p in kept.iterdir()), [f'{VIDEO_ID}-audio-0.mp3', 'filmstrip.jpg'])
        self.assertEqual(editor_files.remove_legacy(self.processed), 0)

    def test_another_videos_name_is_not_taken_for_an_extract(self):
        # Only "<this video's id>-audio..." is an extract.
        self.write(self.derived, ('ffff-audio.mp3', 'notes.json'))
        self.assertEqual(editor_files.remove_legacy(self.processed), 0)
        self.assertTrue((self.derived / 'ffff-audio.mp3').exists())

    def test_a_missing_derived_directory_is_nothing_to_do(self):
        self.assertEqual(editor_files.remove_legacy(self.processed / 'nowhere'), 0)

    def test_deleting_a_videos_editor_files(self):
        mine = self.processed / 'editor' / VIDEO_ID
        other = self.processed / 'editor' / 'ffff'
        self.write(mine, ('filmstrip.jpg', 'tonemap-preview/1.0-as_stored.webp'))
        self.write(other, ('filmstrip.jpg',))
        editor_files.remove_video(self.processed, VIDEO_ID)
        self.assertFalse(mine.exists())
        self.assertTrue(other.exists())
        editor_files.remove_video(self.processed, VIDEO_ID)  # nothing there: no error


class NginxConfigTests(unittest.TestCase):
    """prod.conf's locations, matched the way nginx matches them: an exact location
    first, then the longest prefix (final when it is ^~), else the first regex location
    in the order of the file, else that longest prefix."""

    @classmethod
    def setUpClass(cls):
        text = PROD_CONF.read_text()
        cls.locations = []
        for match in re.finditer(r'^[ \t]*location[ \t]+(?:(=|\^~|~\*|~)[ \t]+)?("[^"]*"|\S+)[ \t]*\{', text, re.M):
            modifier, pattern = match.group(1) or '', match.group(2).strip('"')
            if pattern.startswith('@'):
                continue
            body = text[match.end():text.index('}', match.end())]
            cls.locations.append((modifier, pattern, body))

    def serving(self, uri):
        """(pattern, body) of the location that answers uri."""
        for modifier, pattern, body in self.locations:
            if modifier == '=' and pattern == uri:
                return pattern, body
        prefixes = [l for l in self.locations if l[0] in ('', '^~') and uri.startswith(l[1])]
        longest = max(prefixes, key=lambda l: len(l[1]), default=None)
        if longest and longest[0] == '^~':
            return longest[1], longest[2]
        for modifier, pattern, body in self.locations:
            if modifier in ('~', '~*') and re.search(pattern, uri, re.I if modifier == '~*' else 0):
                return pattern, body
        return (longest[1], longest[2]) if longest else (None, '')

    def refused(self, uri):
        pattern, body = self.serving(uri)
        return body.strip().startswith('return 404;')

    def test_the_config_was_read(self):
        self.assertGreater(len(self.locations), 20)
        self.assertEqual(self.serving('/_content/nothing/here')[0], '/_content/')

    def test_nothing_under_editor_is_served(self):
        for name in LEGACY + SERVED + ('',):
            for root in ('editor', 'EDITOR'):
                uri = f'/_content/{root}/{VIDEO_ID}/{name}'
                self.assertEqual(self.serving(uri)[0], '/_content/', uri)
                self.assertTrue(self.refused(uri), uri)

    def test_editor_files_an_earlier_version_left_in_derived_are_refused(self):
        for name in LEGACY:
            # In any case: the folder may be on a mount that ignores it.
            for spelled in (name, name.upper(), name.title()):
                uri = f'/_content/derived/{VIDEO_ID}/{spelled}'
                self.assertTrue(self.refused(uri), f'{uri} is served by {self.serving(uri)[0]}')

    def test_what_viewers_watch_is_still_served(self):
        for name in SERVED + ('thumbnail',):
            uri = f'/_content/derived/{VIDEO_ID}/{name}'
            pattern, body = self.serving(uri)
            self.assertFalse(self.refused(uri), uri)
            self.assertTrue(pattern.startswith('^/_content/derived/'), uri)
            self.assertIn('root /processed/;', body, uri)

    def test_the_playback_auth_key_cannot_collide_with_the_admin_key(self):
        """The playback check and the uncut-original check share AUTHCACHE; their keys
        must differ for every request, or a cached playback 200 opens the original
        (GHSA-mw57-fp8g-xrpv). The playback key carries a prefix the admin key lacks."""
        text = PROD_CONF.read_text()
        keys = re.findall(r'proxy_cache_key\s+"([^"]*)"', text)
        playback = [k for k in keys if '$video_id' in k and k.startswith('video|')]
        admin = [k for k in keys if k.startswith('admin|')]
        self.assertTrue(playback, keys)
        self.assertTrue(admin, keys)
        # No admin key is a suffix of a playback key, so no cookie can make them equal.
        for p_key in playback:
            for a_key in admin:
                self.assertFalse(p_key.endswith(a_key), (p_key, a_key))

    def test_derived_locations_take_only_a_plain_id(self):
        """A '|' in the id would let a request shape the cache key; the derived locations
        capture only word and dash characters, so one is not served there at all."""
        for name in SERVED + ('thumbnail', 'x.mp4'):
            uri = f'/_content/derived/{VIDEO_ID}|evil/{name}'
            pattern, _ = self.serving(uri)
            self.assertFalse((pattern or '').startswith('^/_content/derived/'),
                             f'{uri} served by {pattern}')


class AuthCacheTest(unittest.TestCase):
    def test_what_is_kept_is_kept_for_whoever_asked(self):
        """Every answer nginx keeps from an auth check is keyed by both ways of being signed
        in, or one viewer's yes would be another's."""
        checks = [b for b in PROD_CONF.read_text().split('location ')[1:] if 'proxy_cache             AUTHCACHE' in b]
        self.assertGreaterEqual(len(checks), 4)
        for block in checks:
            key = next(line for line in block.splitlines() if 'proxy_cache_key' in line)
            for who in ('$http_cookie', '$http_authorization'):
                self.assertIn(who, key)


if __name__ == '__main__':
    unittest.main()
