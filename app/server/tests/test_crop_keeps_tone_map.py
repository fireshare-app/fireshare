"""Tests for cropping a tone-mapped video without tone mapping it again.

A crop used to delete the SDR copy and the transcodes made from it, then tone map and
transcode the new crop from scratch, which on a long HDR recording takes as long as the
first time. Each of those qualities is now cut to the crop the way the crop is cut from
the original: from a copy of the whole video kept beside the crop's, or, for a crop
inside one made before those copies were kept, from that crop's own. A crop change that
does need tone mapping is asked about first (the editor checks /crop/tonemap).

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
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


def fake_transcodes(src, targets, *args, **kwargs):
    for height, out in targets:
        Path(out).write_text(f"{height}p({Path(src).name})")
    return {height: (True, None) for height, _ in targets}


class RebuildTestCase(AppTestCase):
    """An HDR video, with the rebuild's ffmpeg work replaced by fakes that write where
    each file came from, and its thread run in place."""

    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import VideoInfo
        self.video_id = vid = self.add_video(b'hdr clip', duration=60)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=vid).first().is_hdr = True
            db.session.commit()
        self.derived = self.app.config['PATHS']['processed'] / 'derived' / vid
        self.derived.mkdir(parents=True)
        self.cropped = self.derived / f'{vid}-cropped.mp4'
        self.cut = mock.Mock(side_effect=fake_cut)
        self.tonemap = mock.Mock(side_effect=fake_tonemap)
        self.transcodes = mock.Mock(side_effect=fake_transcodes)
        for patcher in [
            mock.patch('fireshare.api.video.remote_storage.ensure_local_video', return_value=True),
            mock.patch.object(util, 'create_poster'),
            mock.patch.object(util, 'create_video_crop', self.cut),
            mock.patch.object(util, 'create_sdr_video', self.tonemap),
            mock.patch.object(util, 'transcode_video_qualities', self.transcodes),
            mock.patch('fireshare.api.video.threading.Thread',
                       lambda target, daemon=None: mock.Mock(start=target)),
            mock.patch.object(util, 'tonemap_capabilities', return_value={
                'operators': [{'id': op, 'available': op in ('hable', 'mobius'), 'device': 'cpu', 'note': None}
                              for op in util.TONEMAP_OPERATORS],
                'vulkan': None, 'auto_default': 'hable'}),
        ]:
            self._patch(patcher)
        self.login()

    def path(self, quality, kind=None):
        return self.derived / (f'{self.video_id}-{quality}.mp4' if kind is None
                               else f'{self.video_id}-{quality}-{kind}.mp4')

    def set_info(self, **values):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=self.video_id).first()
            for key, value in values.items():
                setattr(vi, key, value)
            db.session.commit()

    def info(self):
        return self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']

    def save(self, **payload):
        response = self.client.put(f'/api/video/details/{self.video_id}', json=payload)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return self.info()

    def check(self, start_time=None, end_time=None):
        params = {k: v for k, v in (('start_time', start_time), ('end_time', end_time)) if v is not None}
        response = self.client.get(f'/api/video/{self.video_id}/crop/tonemap', query_string=params)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def cut_from(self, quality, kind, start, end):
        return f'{self.path(quality, kind).name}[{start}-{end}]'


class CropToneMappedVideoTest(RebuildTestCase):
    """A tone-mapped video with no crop: its SDR copy and 720p transcode are of the
    whole video."""

    def setUp(self):
        super().setUp()
        self.set_info(tonemap='hable', has_sdr=True, has_720p=True)
        self.whole_sdr, self.whole_720p = f'hable({self.video_id}.mp4)', '720p(whole sdr)'
        self.path('sdr').write_text(self.whole_sdr)
        self.path('720p').write_text(self.whole_720p)

    def test_a_crop_cuts_every_quality(self):
        self.assertEqual(self.check(5.0, 10.0)['operator'], None)
        info = self.save(start_time=5.0, end_time=10.0)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'full', 5.0, 10.0))
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'full', 5.0, 10.0))
        # The whole video's copies are kept for the next crop change.
        self.assertEqual(self.path('sdr', 'full').read_text(), self.whole_sdr)
        self.assertEqual(self.path('720p', 'full').read_text(), self.whole_720p)
        self.assertTrue(info['has_sdr'])
        self.assertTrue(info['has_720p'])
        self.assertTrue(info['has_crop'])
        self.assertIsNone(info['sdr_error'])

    def test_any_later_crop_is_cut_from_the_whole_copies(self):
        self.save(start_time=5.0, end_time=10.0)
        self.assertEqual(self.check(2.0, 30.0)['operator'], None)
        info = self.save(start_time=2.0, end_time=30.0)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'full', 2.0, 30.0))
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'full', 2.0, 30.0))
        self.assertTrue(info['has_720p'])

    def test_a_cleared_crop_plays_the_whole_copies_again(self):
        self.save(start_time=5.0, end_time=10.0)
        self.assertEqual(self.check()['operator'], None)
        info = self.save(start_time=None, end_time=None)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.whole_sdr)
        self.assertEqual(self.path('720p').read_text(), self.whole_720p)
        self.assertFalse(self.path('sdr', 'full').exists())
        self.assertFalse(self.cropped.exists())
        self.assertTrue(info['has_sdr'])
        self.assertTrue(info['has_720p'])
        self.assertFalse(info['has_crop'])
        # And the next crop is cut from them again.
        self.save(start_time=1.0, end_time=4.0)
        self.tonemap.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'full', 1.0, 4.0))

    def test_a_quality_with_no_whole_copy_is_transcoded(self):
        # 480p was added after the crop, from the crop's SDR copy.
        self.save(start_time=5.0, end_time=10.0)
        self.set_info(has_480p=True)
        self.path('480p').write_text('480p(crop sdr)')
        info = self.save(start_time=2.0, end_time=30.0)
        self.assertEqual([h for h, _ in self.transcodes.call_args[0][1]], [480])
        self.assertEqual(Path(self.transcodes.call_args[0][0]), self.path('sdr'))
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'full', 2.0, 30.0))
        self.assertTrue(info['has_480p'])

    def test_a_crop_saved_mid_rebuild_still_cuts_every_quality(self):
        # The second save finds the flags the first one reset, and only kept copies.
        with mock.patch('fireshare.api.video.threading.Thread', lambda target, daemon=None: mock.Mock()):
            self.save(start_time=5.0, end_time=10.0)
        self.assertEqual(self.check(2.0, 30.0)['operator'], None)
        info = self.save(start_time=2.0, end_time=30.0)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'full', 2.0, 30.0))
        self.assertTrue(info['has_720p'])

    def test_a_tone_map_change_tone_maps_the_crop_and_drops_the_copies(self):
        self.save(start_time=5.0, end_time=10.0)
        info = self.save(tonemap='mobius')
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.path('sdr').read_text(), f'mobius({self.cropped.name})')
        self.assertEqual(self.path('720p').read_text(), f'720p({self.path("sdr").name})')
        self.assertFalse(self.path('sdr', 'full').exists())
        self.assertFalse(self.path('720p', 'full').exists())
        self.assertTrue(info['has_sdr'])

    def test_a_crop_saved_with_a_tone_map_change_is_tone_mapped(self):
        info = self.save(start_time=5.0, end_time=10.0, tonemap='mobius')
        self.assertEqual(self.path('sdr').read_text(), f'mobius({self.cropped.name})')
        self.assertFalse(self.path('sdr', 'full').exists())
        self.assertTrue(info['has_sdr'])

    def test_removing_the_tone_map_drops_the_copies(self):
        self.save(start_time=5.0, end_time=10.0)
        info = self.save(tonemap=None)
        self.assertFalse(self.path('sdr').exists())
        self.assertFalse(self.path('sdr', 'full').exists())
        self.assertFalse(self.path('720p', 'full').exists())
        self.assertFalse(info['has_sdr'])

    def test_an_unmarked_crop_on_disk_keeps_the_copies_from_being_reused(self):
        # A crop cut by a save that was replaced before it could mark it; the SDR copy
        # beside it may have been made from it.
        self.cropped.write_text('crop')
        self.assertEqual(self.check(2.0, 30.0), {'operator': 'hable', 'reason': 'not_reusable'})
        self.save(start_time=2.0, end_time=30.0)
        self.tonemap.assert_called_once()
        self.assertFalse(self.path('sdr', 'full').exists())

    def test_removing_the_crop_in_the_file_manager_plays_the_whole_copies(self):
        self.save(start_time=5.0, end_time=10.0)
        response = self.client.post('/api/admin/files/bulk-remove-crop', json={'video_ids': [self.video_id]})
        self.assertEqual(response.status_code, 200)
        info = self.info()
        self.assertEqual(self.path('sdr').read_text(), self.whole_sdr)
        self.assertEqual(self.path('720p').read_text(), self.whole_720p)
        self.assertFalse(self.path('sdr', 'full').exists())
        self.assertTrue(info['has_sdr'])
        self.assertTrue(info['has_720p'])
        self.assertFalse(info['has_crop'])
        # And the next crop is cut from them.
        self.assertEqual(self.check(1.0, 4.0)['operator'], None)

    def test_removing_transcodes_drops_their_whole_copies(self):
        self.save(start_time=5.0, end_time=10.0)
        response = self.client.post('/api/admin/files/bulk-remove-transcodes', json={'video_ids': [self.video_id]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.path('720p', 'full').exists())
        self.assertTrue(self.path('sdr', 'full').exists())

    def test_a_cut_that_fails_tone_maps_the_crop(self):
        def cut(src, out, start_time=None, end_time=None):
            return False if Path(src) == self.path('sdr', 'full') else fake_cut(src, out, start_time, end_time)
        self.cut.side_effect = cut
        info = self.save(start_time=5.0, end_time=10.0)
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.path('sdr').read_text(), f'hable({self.cropped.name})')
        self.assertTrue(info['has_sdr'])
        # Kept for the next crop change, which may cut it fine.
        self.assertTrue(self.path('sdr', 'full').exists())


class CroppedBeforeCopiesWereKeptTest(RebuildTestCase):
    """A video cropped and tone mapped with no copies of the whole video kept: its SDR
    copy and 720p transcode cover only its crop."""

    def setUp(self):
        super().setUp()
        self.set_info(tonemap='hable', has_sdr=True, has_720p=True, has_crop=True, start_time=5.0, end_time=20.0)
        self.cropped.write_text('crop')
        self.path('sdr').write_text(f'hable({self.cropped.name})')
        self.path('720p').write_text('720p(crop sdr)')

    def test_a_crop_inside_it_is_cut_from_its_copies(self):
        self.assertEqual(self.check(8.0, 12.0)['operator'], None)
        info = self.save(start_time=8.0, end_time=12.0)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        # Its copies start at second 5 of the video.
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'part', 3.0, 7.0))
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'part', 3.0, 7.0))
        self.assertFalse(self.path('sdr', 'part').exists())
        self.assertFalse(self.path('720p', 'part').exists())
        self.assertTrue(info['has_sdr'])
        self.assertTrue(info['has_720p'])

    def test_one_from_the_start_is_cut_and_its_copies_dropped(self):
        self.set_info(start_time=None, end_time=20.0)
        info = self.save(start_time=None, end_time=12.0)
        self.tonemap.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'part', None, 12.0))
        self.assertFalse(self.path('sdr', 'part').exists())
        self.assertFalse(self.path('720p', 'part').exists())
        self.assertTrue(info['has_sdr'])

    def test_a_crop_reaching_outside_it_is_asked_about_then_tone_mapped(self):
        self.assertEqual(self.check(2.0, 12.0), {'operator': 'hable', 'reason': 'not_covered'})
        self.assertEqual(self.check(8.0, None), {'operator': 'hable', 'reason': 'not_covered'})
        # The editor's "Tone map it" sends the tone map it has.
        info = self.save(start_time=2.0, end_time=12.0, tonemap='hable')
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.path('720p').read_text(), f'720p({self.path("sdr").name})')
        self.assertTrue(info['has_sdr'])

    def test_clearing_it_is_asked_about(self):
        self.assertEqual(self.check(), {'operator': 'hable', 'reason': 'not_covered'})

    def test_keep_hdr_drops_the_tone_map(self):
        info = self.save(start_time=2.0, end_time=12.0, tonemap=None)
        self.tonemap.assert_not_called()
        self.assertFalse(info['has_sdr'])
        self.assertIsNone(info['tonemap'])
        self.assertFalse(self.path('sdr').exists())

    def test_removing_the_crop_in_the_file_manager_drops_its_sdr_copy(self):
        # It covers only the crop: the scan tone maps the whole video instead of it
        # playing as the whole video's, and a later crop being cut from it.
        response = self.client.post('/api/admin/files/bulk-remove-crop', json={'video_ids': [self.video_id]})
        self.assertEqual(response.status_code, 200)
        info = self.info()
        self.assertFalse(self.path('sdr').exists())
        self.assertFalse(info['has_sdr'])
        self.assertEqual(info['tonemap'], 'hable')
        # The scan makes it at its next run.
        self.assertEqual(self.check(1.0, 4.0), {'operator': 'hable', 'reason': 'in_progress'})

    def test_an_sdr_copy_not_on_disk_is_asked_about(self):
        # Such as one moved to the S3 bucket.
        self.set_info(has_crop=False, start_time=None, end_time=None)
        self.cropped.unlink()
        self.path('sdr').unlink()
        self.assertEqual(self.check(8.0, 12.0), {'operator': 'hable', 'reason': 'not_reusable'})

    def test_a_copy_of_another_crop_is_not_cut_with_this_crops_times(self):
        # A 720p copy of some other crop, left by a rebuild that was replaced or whose
        # worker stopped before it used it, with no record of what it covers; the 720p
        # that played was not made yet.
        self.path('720p', 'part').write_text('720p of 0-30')
        self.path('720p').unlink()
        self.set_info(has_720p=False)
        info = self.save(start_time=8.0, end_time=12.0)
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'part', 3.0, 7.0))
        self.assertNotIn(self.path('720p', 'part'), [Path(c[0][0]) for c in self.cut.call_args_list])
        self.assertFalse(self.path('720p', 'part').exists())
        self.assertTrue(info['has_sdr'])

    def test_a_crop_saved_before_the_last_ones_rebuild_is_cut_from_its_copies(self):
        # The first save set the 5-20 copies aside; its rebuild has not got to them.
        with mock.patch('fireshare.api.video.threading.Thread', lambda target, daemon=None: mock.Mock()):
            self.save(start_time=8.0, end_time=16.0)
        self.assertTrue(self.info()['rebuilding'])
        self.assertEqual(self.check(10.0, 12.0)['operator'], None)
        info = self.save(start_time=10.0, end_time=12.0)
        self.tonemap.assert_not_called()
        self.transcodes.assert_not_called()
        self.assertEqual(self.path('sdr').read_text(), self.cut_from('sdr', 'part', 5.0, 7.0))
        self.assertEqual(self.path('720p').read_text(), self.cut_from('720p', 'part', 5.0, 7.0))
        self.assertTrue(info['has_sdr'])
        self.assertTrue(info['has_720p'])
        # Done with once the rebuild that is current has finished.
        self.assertFalse(self.path('sdr', 'part').exists())
        self.assertFalse((self.derived / f'{self.video_id}-part.json').exists())

    def test_a_crop_outside_the_set_aside_copies_is_asked_about(self):
        with mock.patch('fireshare.api.video.threading.Thread', lambda target, daemon=None: mock.Mock()):
            self.save(start_time=8.0, end_time=16.0)
        self.assertEqual(self.check(2.0, 12.0), {'operator': 'hable', 'reason': 'in_progress'})

    def test_a_reused_crop_is_marked(self):
        # A tone map change keeps the crop on disk; one no save marked is marked now,
        # so the SDR copy made from it is never taken for the whole video's.
        self.set_info(has_crop=False)
        info = self.save(tonemap='mobius')
        self.assertTrue(info['has_crop'])
        self.assertEqual(self.path('sdr').read_text(), f'mobius({self.cropped.name})')


class NoSdrCopyYetTest(RebuildTestCase):
    """An HDR video with no SDR copy: the editor asks before a crop would tone map it,
    and saves the answer with the crop."""

    def caps(self, enable_transcoding, auto_tonemap, tonemap_default='auto'):
        self.app.config['ENABLE_TRANSCODING'] = enable_transcoding
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'config.json').write_text(json.dumps(
            {'transcoding': {'auto_tonemap': auto_tonemap, 'tonemap_default': tonemap_default}}))

    def test_a_chosen_tone_map_with_no_copy_is_asked_about(self):
        self.set_info(tonemap='hable', sdr_error=util.sdr_failure_message('cancelled'))
        self.assertEqual(self.check(5.0, 10.0), {'operator': 'hable', 'reason': 'not_converted'})
        # One still being made.
        self.set_info(sdr_error=None)
        self.assertEqual(self.check(5.0, 10.0), {'operator': 'hable', 'reason': 'in_progress'})

    def test_automatic_tone_mapping_is_asked_about(self):
        self.caps(True, True, tonemap_default='mobius')
        self.assertEqual(self.check(5.0, 10.0), {'operator': 'mobius', 'reason': 'not_converted'})
        self.caps(True, True)
        self.assertEqual(self.check(5.0, 10.0)['operator'], 'hable')
        # Off, or no scan to do it, or the tone map removed on purpose: nothing to ask.
        self.caps(True, False)
        self.assertIsNone(self.check(5.0, 10.0)['operator'])
        self.caps(False, True)
        self.assertIsNone(self.check(5.0, 10.0)['operator'])
        self.caps(True, True)
        self.set_info(tonemap=util.TONEMAP_OFF)
        self.assertIsNone(self.check(5.0, 10.0)['operator'])

    def test_an_sdr_video_is_not_asked_about(self):
        self.set_info(is_hdr=False)
        self.caps(True, True)
        self.assertIsNone(self.check(5.0, 10.0)['operator'])

    def test_keep_hdr_crops_it_and_stops_the_automatic_tone_map(self):
        info = self.save(start_time=5.0, end_time=10.0, tonemap=None)
        self.tonemap.assert_not_called()
        self.assertTrue(info['has_crop'])
        self.assertFalse(info['has_sdr'])
        self.assertIsNone(info['tonemap'])
        # Recorded as removed, which the scan's automatic tone mapping leaves alone.
        from fireshare.models import VideoInfo
        with self.app.app_context():
            self.assertEqual(VideoInfo.query.filter_by(video_id=self.video_id).first().tonemap, util.TONEMAP_OFF)

    def test_keep_hdr_stops_a_chosen_tone_map_that_was_cancelled(self):
        self.set_info(tonemap='hable', sdr_error=util.sdr_failure_message('cancelled'))
        info = self.save(start_time=5.0, end_time=10.0, tonemap=None)
        self.tonemap.assert_not_called()
        self.assertIsNone(info['tonemap'])
        self.assertIsNone(info['sdr_error'])

    def test_tone_map_it_tone_maps_the_crop(self):
        info = self.save(start_time=5.0, end_time=10.0, tonemap='hable')
        self.assertEqual(Path(self.tonemap.call_args[0][0]), self.cropped)
        self.assertEqual(self.path('sdr').read_text(), f'hable({self.cropped.name})')
        self.assertTrue(info['has_sdr'])
        self.assertEqual(info['tonemap'], 'hable')


class RebuildingTest(RebuildTestCase):
    """The editor follows a saved crop's rebuild until the video's details say it is
    done."""

    def test_done_once_the_rebuild_has_run(self):
        self.save(start_time=5.0, end_time=10.0)
        self.assertFalse(self.info()['rebuilding'])

    def test_running_or_waiting_while_the_video_is_locked(self):
        with mock.patch('fireshare.api.video.threading.Thread', lambda target, daemon=None: mock.Mock()):
            self.save(start_time=5.0, end_time=10.0)
        self.assertTrue(self.info()['rebuilding'])
        old = time.time() - 60
        for marker in util._rebuild_markers(self.video_id):
            os.utime(marker, (old, old))
        # Holding the lock (or waiting on whoever does), however long it takes.
        with util.video_lock(self.video_id):
            self.assertTrue(self.info()['rebuilding'])
        # A marker with the lock free and past the time a thread takes to start is one
        # whose worker died with it.
        self.assertFalse(self.info()['rebuilding'])
        self.assertEqual(util._rebuild_markers(self.video_id), [])


class OffloadDropsWholeCopiesTest(AppTestCase):
    """Moving a video to the S3 bucket deletes the copies of the whole video, which are
    not moved, instead of leaving them on local disk."""

    def test_they_are_deleted(self):
        from fireshare import db, remote_storage
        from fireshare.models import Video, VideoInfo
        vid = self.add_video(b'hdr clip', duration=60)
        derived = self.app.config['PATHS']['processed'] / 'derived' / vid
        derived.mkdir(parents=True)
        (derived / 'poster.jpg').write_bytes(b'jpg')
        (derived / f'{vid}-sdr.mp4').write_bytes(b'crop sdr')
        (derived / f'{vid}-sdr-full.mp4').write_bytes(b'whole sdr')
        (derived / f'{vid}-720p-full.mp4').write_bytes(b'whole 720p')
        (derived / f'{vid}-480p-part.mp4').write_bytes(b'left')
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=vid).first()
            vi.info, vi.has_sdr, vi.tonemap = '{}', True, 'hable'
            db.session.commit()
            with mock.patch.object(remote_storage, 'upload'):
                freed = remote_storage._offload_video(Video.query.filter_by(video_id=vid).first(), 0, time.time())
        self.assertFalse((derived / f'{vid}-sdr-full.mp4').exists())
        self.assertFalse((derived / f'{vid}-720p-full.mp4').exists())
        self.assertFalse((derived / f'{vid}-480p-part.mp4').exists())
        self.assertFalse((derived / f'{vid}-sdr.mp4').exists())
        self.assertEqual(freed, sum(map(len, (b'hdr clip', b'crop sdr', b'whole sdr', b'whole 720p', b'left'))))


if __name__ == '__main__':
    unittest.main()
