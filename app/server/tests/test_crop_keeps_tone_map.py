"""Tests for cropping a tone-mapped video without tone mapping it again.

A crop used to delete the SDR copy and tone map the new crop from scratch, which on a
long HDR recording takes as long as the first time. The SDR copy of the whole video is
now kept beside the crop's, and the crop's is cut from it the way the crop is cut from
the original.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import time
import unittest
from pathlib import Path
from unittest import mock

from fireshare import util

from apptest import AppTestCase


def fake_cut(src, out, start_time=None, end_time=None):
    Path(out).write_text(f"{Path(src).name}[{start_time}-{end_time}]")
    return True


def fake_tonemap(src, out, operator, *args, should_stop=None, **kwargs):
    Path(out).write_text(f"{operator}({Path(src).name})")
    return True, None


class CropToneMappedVideoTest(AppTestCase):

    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import VideoInfo
        self.video_id = vid = self.add_video(b'hdr clip', duration=60)
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=vid).first()
            vi.is_hdr = True
            vi.tonemap = 'hable'
            vi.has_sdr = True
            vi.has_720p = True
            db.session.commit()
        processed = self.app.config['PATHS']['processed']
        self.derived = processed / 'derived' / vid
        self.derived.mkdir(parents=True)
        self.sdr = self.derived / f'{vid}-sdr.mp4'
        self.full_sdr = self.derived / f'{vid}-sdr-full.mp4'
        self.cropped = self.derived / f'{vid}-cropped.mp4'
        self.whole = f'hable({vid}.mp4)'
        self.sdr.write_text(self.whole)

        self.cut = mock.Mock(side_effect=fake_cut)
        self.tonemap = mock.Mock(side_effect=fake_tonemap)
        self.transcodes = mock.Mock(return_value={720: (True, None)})
        for patcher in [
            mock.patch('fireshare.api.video.remote_storage.ensure_local_video', return_value=True),
            mock.patch.object(util, 'create_poster'),
            mock.patch.object(util, 'create_video_crop', self.cut),
            mock.patch.object(util, 'create_sdr_video', self.tonemap),
            mock.patch.object(util, 'transcode_video_qualities', self.transcodes),
            # The rebuild's thread, run in place.
            mock.patch('fireshare.api.video.threading.Thread',
                       lambda target, daemon=None: mock.Mock(start=target)),
        ]:
            self._patch(patcher)
        self.login()

    def save(self, **payload):
        response = self.client.put(f'/api/video/details/{self.video_id}', json=payload)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        from fireshare.models import VideoInfo
        with self.app.app_context():
            return VideoInfo.query.filter_by(video_id=self.video_id).first()

    def crop_of_whole(self, start, end):
        return f'{self.full_sdr.name}[{start}-{end}]'

    def test_a_crop_is_cut_from_the_sdr_copy(self):
        vi = self.save(start_time=5.0, end_time=10.0)
        self.tonemap.assert_not_called()
        self.assertEqual(self.sdr.read_text(), self.crop_of_whole(5.0, 10.0))
        self.assertEqual(self.full_sdr.read_text(), self.whole)
        self.assertTrue(vi.has_sdr)
        self.assertTrue(vi.has_crop)
        self.assertIsNone(vi.sdr_error)
        # The transcodes are made from the crop's SDR copy.
        self.assertEqual(Path(self.transcodes.call_args[0][0]), self.sdr)
        self.assertTrue(vi.has_720p)

    def test_a_changed_crop_is_cut_from_the_whole_copy(self):
        self.save(start_time=5.0, end_time=10.0)
        vi = self.save(start_time=2.0, end_time=30.0)
        self.tonemap.assert_not_called()
        self.assertEqual(self.sdr.read_text(), self.crop_of_whole(2.0, 30.0))
        self.assertTrue(vi.has_sdr)

    def test_a_cleared_crop_plays_the_whole_copy_again(self):
        self.save(start_time=5.0, end_time=10.0)
        vi = self.save(start_time=None, end_time=None)
        self.tonemap.assert_not_called()
        self.assertEqual(self.sdr.read_text(), self.whole)
        self.assertFalse(self.full_sdr.exists())
        self.assertFalse(self.cropped.exists())
        self.assertTrue(vi.has_sdr)
        self.assertFalse(vi.has_crop)
        # And the next crop is cut from it again.
        self.save(start_time=1.0, end_time=4.0)
        self.tonemap.assert_not_called()
        self.assertEqual(self.sdr.read_text(), self.crop_of_whole(1.0, 4.0))

    def test_a_tone_map_change_tone_maps_the_crop_and_drops_the_whole_copy(self):
        self.save(start_time=5.0, end_time=10.0)
        vi = self.save(tonemap='mobius')
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.sdr.read_text(), f'mobius({self.cropped.name})')
        self.assertFalse(self.full_sdr.exists())
        self.assertTrue(vi.has_sdr)

    def test_a_crop_saved_with_a_tone_map_change_is_tone_mapped(self):
        vi = self.save(start_time=5.0, end_time=10.0, tonemap='mobius')
        self.assertEqual(self.sdr.read_text(), f'mobius({self.cropped.name})')
        self.assertFalse(self.full_sdr.exists())
        self.assertTrue(vi.has_sdr)

    def test_removing_the_tone_map_drops_the_whole_copy(self):
        self.save(start_time=5.0, end_time=10.0)
        vi = self.save(tonemap=None)
        self.assertFalse(self.sdr.exists())
        self.assertFalse(self.full_sdr.exists())
        self.assertFalse(vi.has_sdr)

    def test_a_copy_of_an_earlier_crop_is_not_taken_for_the_whole_video(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=self.video_id).first()
            vi.start_time, vi.end_time, vi.has_crop = 5.0, 10.0, True
            db.session.commit()
        self.cropped.write_text('crop')
        self.sdr.write_text(f'hable({self.cropped.name})')
        vi = self.save(start_time=2.0, end_time=30.0)
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertFalse(self.full_sdr.exists())
        self.assertTrue(vi.has_sdr)

    def test_an_unmarked_crop_on_disk_keeps_the_copy_from_being_reused(self):
        # A crop cut by a save that was replaced before it could mark it; the SDR copy
        # beside it may have been made from it.
        self.cropped.write_text('crop')
        self.save(start_time=2.0, end_time=30.0)
        self.tonemap.assert_called_once()
        self.assertFalse(self.full_sdr.exists())

    def test_a_cut_that_fails_tone_maps_the_crop(self):
        def cut(src, out, start_time=None, end_time=None):
            return False if Path(src) == self.full_sdr else fake_cut(src, out, start_time, end_time)
        self.cut.side_effect = cut
        vi = self.save(start_time=5.0, end_time=10.0)
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.sdr.read_text(), f'hable({self.cropped.name})')
        self.assertTrue(vi.has_sdr)
        # Kept for the next crop change, which may cut it fine.
        self.assertTrue(self.full_sdr.exists())

    def test_a_reused_crop_is_marked(self):
        # A tone map change keeps the crop on disk; one no save marked is marked now,
        # so the SDR copy made from it is never taken for the whole video's.
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=self.video_id).first()
            vi.start_time, vi.end_time, vi.has_crop = 5.0, 10.0, False
            db.session.commit()
        self.cropped.write_text('crop')
        vi = self.save(tonemap='mobius')
        self.assertTrue(vi.has_crop)
        self.assertEqual(self.sdr.read_text(), f'mobius({self.cropped.name})')


class CropAnswersToneMapQuestionTest(AppTestCase):
    """The editor asks whether a crop of an HDR video with no SDR copy yet should be tone
    mapped, and saves the answer with the crop: an operator, or None to keep it HDR."""

    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import VideoInfo
        self.video_id = vid = self.add_video(b'hdr clip', duration=60)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=vid).first().is_hdr = True
            db.session.commit()
        derived = self.app.config['PATHS']['processed'] / 'derived' / vid
        self.sdr = derived / f'{vid}-sdr.mp4'
        self.cropped = derived / f'{vid}-cropped.mp4'
        self.tonemap = mock.Mock(side_effect=fake_tonemap)
        for patcher in [
            mock.patch('fireshare.api.video.remote_storage.ensure_local_video', return_value=True),
            mock.patch.object(util, 'create_poster'),
            mock.patch.object(util, 'create_video_crop', side_effect=fake_cut),
            mock.patch.object(util, 'create_sdr_video', self.tonemap),
            mock.patch.object(util, 'transcode_video_qualities', return_value={}),
            mock.patch('fireshare.api.video.threading.Thread',
                       lambda target, daemon=None: mock.Mock(start=target)),
            mock.patch.object(util, 'tonemap_capabilities', return_value={
                'operators': [{'id': op, 'available': op in ('hable', 'mobius'), 'device': 'cpu', 'note': None}
                              for op in util.TONEMAP_OPERATORS],
                'vulkan': None, 'auto_default': 'hable'}),
        ]:
            self._patch(patcher)
        self.login()

    def set_tonemap(self, tonemap, sdr_error=None):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=self.video_id).first()
            vi.tonemap, vi.sdr_error = tonemap, sdr_error
            db.session.commit()

    def save(self, **payload):
        response = self.client.put(f'/api/video/details/{self.video_id}', json=payload)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']

    def test_never_chosen_reads_as_unset(self):
        self.assertTrue(self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']['tonemap_unset'])
        self.set_tonemap(util.TONEMAP_OFF)
        info = self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']
        self.assertFalse(info['tonemap_unset'])
        self.assertIsNone(info['tonemap'])

    def test_keep_hdr_crops_it_and_stops_the_automatic_tone_map(self):
        info = self.save(start_time=5.0, end_time=10.0, tonemap=None)
        self.tonemap.assert_not_called()
        self.assertTrue(info['has_crop'])
        self.assertFalse(info['has_sdr'])
        self.assertIsNone(info['tonemap'])
        # Recorded as removed, which the scan's automatic tone mapping leaves alone.
        self.assertFalse(info['tonemap_unset'])

    def test_keep_hdr_stops_a_chosen_tone_map_that_was_cancelled(self):
        self.set_tonemap('hable', sdr_error=util.sdr_failure_message('cancelled'))
        info = self.save(start_time=5.0, end_time=10.0, tonemap=None)
        self.tonemap.assert_not_called()
        self.assertIsNone(info['tonemap'])
        self.assertIsNone(info['sdr_error'])

    def test_tone_map_it_tone_maps_the_crop(self):
        info = self.save(start_time=5.0, end_time=10.0, tonemap='hable')
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.sdr.read_text(), f'hable({self.cropped.name})')
        self.assertTrue(info['has_sdr'])
        self.assertEqual(info['tonemap'], 'hable')

    def caps(self, enable_transcoding, auto_tonemap, tonemap_default='auto'):
        import json
        self.app.config['ENABLE_TRANSCODING'] = enable_transcoding
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'config.json').write_text(json.dumps(
            {'transcoding': {'auto_tonemap': auto_tonemap, 'tonemap_default': tonemap_default}}))
        return self.client.get('/api/video/tonemap/capabilities').get_json()

    def test_the_editor_is_told_about_automatic_tone_mapping(self):
        caps = self.caps(True, True, tonemap_default='mobius')
        self.assertTrue(caps['auto_tonemap'])
        self.assertEqual(caps['default_operator'], 'mobius')
        self.assertFalse(self.caps(True, False)['auto_tonemap'])
        # The scan that tone maps only runs with transcoding on.
        self.assertFalse(self.caps(False, True)['auto_tonemap'])
        self.assertEqual(self.caps(True, True)['default_operator'], 'hable')


class OffloadDropsWholeCopyTest(AppTestCase):
    """Moving a video to the S3 bucket deletes the whole video's SDR copy, which is
    not moved, instead of leaving it on local disk."""

    def test_it_is_deleted(self):
        from fireshare import db, remote_storage
        from fireshare.models import Video, VideoInfo
        vid = self.add_video(b'hdr clip', duration=60)
        derived = self.app.config['PATHS']['processed'] / 'derived' / vid
        derived.mkdir(parents=True)
        (derived / 'poster.jpg').write_bytes(b'jpg')
        (derived / f'{vid}-sdr.mp4').write_bytes(b'crop sdr')
        (derived / f'{vid}-sdr-full.mp4').write_bytes(b'whole sdr')
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=vid).first()
            vi.info, vi.has_sdr, vi.tonemap = '{}', True, 'hable'
            db.session.commit()
            with mock.patch.object(remote_storage, 'upload'):
                freed = remote_storage._offload_video(Video.query.filter_by(video_id=vid).first(), 0, time.time())
        self.assertFalse((derived / f'{vid}-sdr-full.mp4').exists())
        self.assertFalse((derived / f'{vid}-sdr.mp4').exists())
        self.assertEqual(freed, len(b'hdr clip') + len(b'crop sdr') + len(b'whole sdr'))


if __name__ == '__main__':
    unittest.main()
