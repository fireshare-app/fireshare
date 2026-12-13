"""Tests for the video formats beyond MP4: what each file is served as, what the player
is told about the file that plays, what a link preview embeds, and how a scan treats a
recording kept both as .mkv and as its remuxed .mp4.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import time
import unittest

from click.testing import CliRunner

from apptest import AppTestCase
from fireshare.constants import video_mimetype


def video_stream(codec, width=1920, height=1080):
    return {'index': 0, 'codec_type': 'video', 'codec_name': codec, 'width': width, 'height': height,
            'r_frame_rate': '60/1', 'profile': 'High', 'level': 42, 'pix_fmt': 'yuv420p'}


class VideoMimetypeTest(unittest.TestCase):
    def test_paths_and_bare_extensions(self):
        # Video.extension is stored as '.mkv', which os.path.splitext takes for a
        # hidden file with no extension.
        self.assertEqual(video_mimetype('.mkv'), 'video/x-matroska')
        self.assertEqual(video_mimetype('.AVI'), 'video/x-msvideo')
        self.assertEqual(video_mimetype('/videos/clip.M2TS'), 'video/mp2t')
        self.assertEqual(video_mimetype('/derived/abc-720p.mp4'), 'video/mp4')
        self.assertEqual(video_mimetype('/videos/no-extension'), 'video/mp4')


class VideoInfoTest(AppTestCase):
    def info(self, codec, **fields):
        from fireshare.models import VideoInfo
        return VideoInfo(video_id='v', info=json.dumps([video_stream(codec)]), width=1920, height=1080, **fields)

    def test_a_reencoded_crop_is_described_as_what_plays(self):
        with self.app.app_context():
            data = self.info('msmpeg4v3', has_crop=True).json()
        self.assertEqual(data['codec'], 'avc1.640033')
        self.assertTrue(data['source_decodable'])
        self.assertTrue(data['source_native'])
        # The editor plays the uncut original, which still can't be decoded.
        self.assertEqual(data['original'], {'codec': None, 'decodable': False, 'native': False})

    def test_a_recorded_crop_codec_wins(self):
        with self.app.app_context():
            vi = self.info('prores', has_crop=True)
            vi.set_derived_codec('cropped', 'avc1.64002a')
            self.assertEqual(vi.json()['codec'], 'avc1.64002a')

    def test_an_uncropped_original_in_a_codec_the_player_lacks(self):
        with self.app.app_context():
            data = self.info('msmpeg4v3').json()
        self.assertIsNone(data['codec'])
        self.assertFalse(data['source_decodable'])
        self.assertFalse(data['source_native'])

    def test_a_copied_crop_keeps_the_originals_description(self):
        with self.app.app_context():
            data = self.info('mpeg4', has_crop=True).json()
        self.assertTrue(data['codec'].startswith('mp4v.20.'))
        self.assertTrue(data['source_decodable'])
        self.assertFalse(data['source_native'])

    def test_derived_codecs_only_for_files_in_place(self):
        with self.app.app_context():
            vi = self.info('h264', has_1080p=True, has_720p=False)
            vi.set_derived_codec('1080p', 'av01.0.08M.08')
            vi.set_derived_codec('720p', 'avc1.64001f')
            self.assertEqual(vi.json()['derived_codecs'], {'1080p': 'av01.0.08M.08'})
            vi.set_derived_codec('1080p', None)
            self.assertEqual(json.loads(vi.derived_codecs), {'720p': 'avc1.64001f'})

    def test_embed_file(self):
        with self.app.app_context():
            # A browser plays it: the source itself.
            self.assertEqual(self.info('h264').embed_file('.mp4'),
                             {'quality': None, 'type': 'video/mp4', 'width': 1920, 'height': 1080})
            self.assertEqual(self.info('vp9').embed_file('.webm')['type'], 'video/webm')
            # Its crop is an MP4, served at the original's URL.
            self.assertEqual(self.info('h264', has_crop=True).embed_file('.mkv')['type'], 'video/mp4')
            # A container or codec a browser doesn't play: the best transcode.
            self.assertEqual(self.info('h264', has_1080p=True, has_720p=True).embed_file('.mkv'),
                             {'quality': '1080p', 'type': 'video/mp4', 'width': 1920, 'height': 1080})
            self.assertEqual(self.info('mpeg4', has_720p=True).embed_file('.mp4')['quality'], '720p')
            # Neither: no video in the preview, only the poster.
            self.assertIsNone(self.info('h264').embed_file('.avi'))


class RemuxedDuplicateTest(AppTestCase):
    OLD = time.time() - 3600

    def scan(self):
        from fireshare.cli import cli
        result = CliRunner().invoke(cli, ['scan-videos'], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)

    def paths(self):
        from fireshare.models import Video
        with self.app.app_context():
            return sorted(v.path for v in Video.query.all())

    def write(self, name, mtime=None):
        path = self.videos / 'obs' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(256))
        mtime = self.OLD if mtime is None else mtime
        os.utime(path, (mtime, mtime))
        return path

    def test_the_mkv_beside_its_remuxed_mp4_is_skipped(self):
        self.write('2026-12-01 20-15-03.mkv')
        self.write('2026-12-01 20-15-03.mp4')
        self.write('2026-12-02 21-00-00.MKV')
        self.write('2026-12-02 21-00-00.MP4')
        self.write('kept on its own.mkv')
        self.scan()
        self.assertEqual(self.paths(), ['obs/2026-12-01 20-15-03.mp4', 'obs/2026-12-02 21-00-00.MP4',
                                        'obs/kept on its own.mkv'])

    def test_a_fresh_recording_waits_for_a_later_scan(self):
        recording = self.write('recording.mkv', mtime=time.time())
        self.scan()
        self.assertEqual(self.paths(), [])
        os.utime(recording, (self.OLD, self.OLD))
        self.scan()
        self.assertEqual(self.paths(), ['obs/recording.mkv'])

    def test_an_mkv_already_in_the_library_stays(self):
        self.write('clip.mkv')
        self.scan()
        self.write('clip.mp4')
        self.scan()
        self.assertEqual(self.paths(), ['obs/clip.mkv', 'obs/clip.mp4'])

    def test_a_single_file_scan_skips_it_too(self):
        from fireshare.cli import cli
        self.write('clip.mp4')
        mkv = self.write('clip.mkv')
        result = CliRunner().invoke(cli, ['scan-video', '--path', str(mkv)], catch_exceptions=False)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.paths(), [])
