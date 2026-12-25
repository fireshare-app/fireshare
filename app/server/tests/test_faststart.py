"""Tests for faststart: moving a video's index (its moov atom) to the front of the file.

Uploads are remuxed before they're hashed, so a video's id is that of the file as it's
kept (FASTSTART_UPLOADS, on unless set to false). The Library tools job does the same
for videos already in the library and keeps their ids. ffmpeg and ffprobe are stood in
for: the remux is a file with the atoms in the other order.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
import shutil
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare import util

from apptest import AppTestCase


def atom(kind, payload=b''):
    return (8 + len(payload)).to_bytes(4, 'big') + kind + payload


FTYP = atom(b'ftyp', b'isom\x00\x00\x02\x00isomiso2')
MOOV = atom(b'moov', b'\x00' * 40)


def at_end(marker=b'a'):
    """An MP4 whose media data comes before its index."""
    return FTYP + atom(b'mdat', marker * 64) + MOOV


def at_front(marker=b'a'):
    """The same file remuxed: its index first."""
    return FTYP + MOOV + atom(b'mdat', marker * 64) + b'\x00' * 7


SIGNATURE = ([('video', 'h264', 'avc1'), ('audio', 'aac', 'mp4a')], 12.0)


def fake_ffmpeg(rewrite=at_front, returncode=0):
    """sp.run for faststart_in_place's ffmpeg: writes the remuxed copy to the last
    argument, as ffmpeg would."""
    def run(cmd, **kwargs):
        if returncode == 0:
            src = Path(cmd[cmd.index('-i') + 1])
            marker = src.read_bytes()[len(FTYP) + 8:len(FTYP) + 9]
            Path(cmd[-1]).write_bytes(rewrite(marker))
        return sp.CompletedProcess(cmd, returncode, b'', b'ffmpeg said no' if returncode else b'')
    return run


class MoovPositionTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, data, name='v.mp4'):
        path = self.dir / name
        path.write_bytes(data)
        return path

    def test_media_data_first(self):
        self.assertIs(util.moov_before_mdat(self.write(at_end())), False)

    def test_index_first(self):
        self.assertIs(util.moov_before_mdat(self.write(at_front())), True)

    def test_a_64_bit_media_data_size(self):
        big_mdat = (1).to_bytes(4, 'big') + b'mdat' + (16 + 64).to_bytes(8, 'big') + b'a' * 64
        self.assertIs(util.moov_before_mdat(self.write(FTYP + atom(b'free') + big_mdat + MOOV)), False)

    def test_not_an_mp4(self):
        self.assertIsNone(util.moov_before_mdat(self.write(b'\x1aE\xdf\xa3' + b'\x00' * 60)))
        self.assertIsNone(util.moov_before_mdat(self.write(b'')))

    def test_reads_only_the_headers(self):
        data = at_end()
        reads = []

        def read_at(offset, length):
            reads.append((offset, length))
            return data[offset:offset + length]

        self.assertIs(util.moov_before_mdat_at(read_at, len(data)), False)
        self.assertEqual(reads, [(0, 16), (len(FTYP), 16)])


class FaststartInPlaceTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / 'clip.mp4'
        self.path.write_bytes(at_end())
        os.utime(self.path, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
        self.signature = mock.patch.object(util, '_stream_signature', return_value=SIGNATURE)
        self.signature.start()
        self.addCleanup(self.signature.stop)

    def test_moves_the_index_and_keeps_the_time(self):
        with mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()) as run:
            self.assertTrue(util.faststart_in_place(self.path))
        cmd = run.call_args[0][0]
        self.assertIn('+faststart', cmd)
        self.assertEqual(cmd[cmd.index('-c') + 1], 'copy')
        self.assertEqual(cmd[cmd.index('-map') + 1], '0')
        self.assertEqual(self.path.read_bytes(), at_front())
        self.assertEqual(self.path.stat().st_mtime_ns, 1_600_000_000_000_000_000)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['clip.mp4'])

    def test_leaves_a_faststart_file_alone(self):
        self.path.write_bytes(at_front())
        with mock.patch.object(util.sp, 'run') as run:
            self.assertFalse(util.faststart_in_place(self.path))
        run.assert_not_called()

    def test_leaves_other_containers_alone(self):
        webm = self.dir / 'clip.webm'
        webm.write_bytes(at_end())
        with mock.patch.object(util.sp, 'run') as run:
            self.assertFalse(util.faststart_in_place(webm))
        run.assert_not_called()

    def test_keeps_the_original_when_ffmpeg_fails(self):
        with mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg(returncode=1)):
            self.assertFalse(util.faststart_in_place(self.path))
        self.assertEqual(self.path.read_bytes(), at_end())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['clip.mp4'])

    def test_keeps_the_original_when_a_stream_went_missing(self):
        signatures = [SIGNATURE, ([('video', 'h264', 'avc1')], 12.0)]
        with mock.patch.object(util, '_stream_signature', side_effect=signatures), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()):
            self.assertFalse(util.faststart_in_place(self.path))
        self.assertEqual(self.path.read_bytes(), at_end())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['clip.mp4'])

    def test_a_timecode_track_is_left_for_ffmpeg_to_write(self):
        video, audio = SIGNATURE[0]
        timecode = ('data', None, 'tmcd')
        # Wherever it was among the streams, ffmpeg writes it last.
        signatures = [([video, timecode, audio], 12.0), ([video, audio, timecode], 12.0)]
        with mock.patch.object(util, '_stream_signature', side_effect=signatures), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()) as run:
            self.assertTrue(util.faststart_in_place(self.path))
        cmd = run.call_args[0][0]
        self.assertEqual([cmd[i + 1] for i, arg in enumerate(cmd) if arg == '-map'], ['0', '-0:1'])
        self.assertEqual(self.path.read_bytes(), at_front())

    def test_keeps_the_original_when_the_timecode_was_lost(self):
        signatures = [(SIGNATURE[0] + [('data', None, 'tmcd')], 12.0), SIGNATURE]
        with mock.patch.object(util, '_stream_signature', side_effect=signatures), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()):
            self.assertFalse(util.faststart_in_place(self.path))
        self.assertEqual(self.path.read_bytes(), at_end())

    def test_a_mov_timecode_track_is_copied(self):
        mov = self.dir / 'clip.mov'
        mov.write_bytes(at_end())
        signature = (SIGNATURE[0] + [('data', None, 'tmcd')], 12.0)
        with mock.patch.object(util, '_stream_signature', return_value=signature), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()) as run:
            self.assertTrue(util.faststart_in_place(mov))
        self.assertEqual(run.call_args[0][0].count('-map'), 1)

    def test_keeps_the_original_when_the_length_changed(self):
        signatures = [SIGNATURE, (SIGNATURE[0], 9.0)]
        with mock.patch.object(util, '_stream_signature', side_effect=signatures), \
                mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()):
            self.assertFalse(util.faststart_in_place(self.path))
        self.assertEqual(self.path.read_bytes(), at_end())

    def test_needs_room_for_a_second_copy(self):
        full = mock.Mock(free=10)
        with mock.patch.object(util.shutil, 'disk_usage', return_value=full), \
                mock.patch.object(util.sp, 'run') as run:
            self.assertFalse(util.faststart_in_place(self.path))
        run.assert_not_called()


class FaststartUploadTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self.scan = mock.patch.object(upload, '_launch_scan_video').start()
        self.addCleanup(mock.patch.stopall)
        self._patch(mock.patch.object(util, '_stream_signature', return_value=SIGNATURE))
        self._patch(mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()))

    def upload(self, content, name='clip.mp4'):
        return self.client.post('/api/upload/public', data={'file': (io.BytesIO(content), name)},
                                content_type='multipart/form-data')

    def test_on_by_default(self):
        self.assertTrue(self.app.config['FASTSTART_UPLOADS'])

    def test_an_upload_is_remuxed_before_it_is_hashed(self):
        response = self.upload(at_end(b'u'))
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        saved = self.videos / 'public uploads' / 'clip.mp4'
        self.assertEqual(saved.read_bytes(), at_front(b'u'))

    def test_the_duplicate_check_sees_the_remuxed_file(self):
        # In the library as it was kept: remuxed when it was uploaded.
        video_id = self.add_video(at_front(b'd'))
        response = self.upload(at_end(b'd'), name='again.mp4')
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        self.assertEqual(response.get_json()['video_id'], video_id)


class FaststartUploadOffTest(AppTestCase):
    env = {'FASTSTART_UPLOADS': 'false'}

    def test_off_leaves_the_upload_as_sent(self):
        self.assertFalse(self.app.config['FASTSTART_UPLOADS'])
        from fireshare.api import upload
        with mock.patch.object(upload, '_launch_scan_video'), \
                mock.patch.object(util.sp, 'run') as run:
            response = self.client.post('/api/upload/public',
                                        data={'file': (io.BytesIO(at_end()), 'clip.mp4')},
                                        content_type='multipart/form-data')
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        run.assert_not_called()
        self.assertEqual((self.videos / 'public uploads' / 'clip.mp4').read_bytes(), at_end())


class FaststartLibraryTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import faststart_library
        self.job = faststart_library
        self._patch(mock.patch.object(faststart_library, 'STATE_PATH', os.path.join(self.tmp, 'fs-state.json')))
        self._patch(mock.patch.object(faststart_library, 'LOCK_PATH', os.path.join(self.tmp, 'fs.lock')))
        self._patch(mock.patch.object(util, '_stream_signature', return_value=SIGNATURE))
        self._patch(mock.patch.object(util.sp, 'run', side_effect=fake_ffmpeg()))

    def video(self, video_id):
        from fireshare.models import Video
        return Video.query.filter_by(video_id=video_id).first()

    def test_a_local_video_keeps_its_id_and_scans_know_the_new_file(self):
        video_id = self.add_video(at_end(b'l'))
        path = self.videos / 'clips' / 'existing.mp4'
        with self.app.app_context():
            self.assertEqual(self.job.remux_video(self.video(video_id)), 'remuxed')
            video = self.video(video_id)
            st = path.stat()
            self.assertEqual((video.scan_size, video.scan_mtime_ns), (st.st_size, st.st_mtime_ns))
        self.assertEqual(path.read_bytes(), at_front(b'l'))
        from fireshare import upload_claims
        self.assertFalse(upload_claims.is_claimed(path))
        with self.app.app_context():
            self.assertEqual(self.job.remux_video(self.video(video_id)), 'already')

    def test_a_scan_after_it_finds_no_new_video(self):
        video_id = self.add_video(at_end(b's'))
        with self.app.app_context():
            self.job.remux_video(self.video(video_id))
        from fireshare.cli import _unchanged_media_id
        from fireshare.models import Video
        path = self.videos / 'clips' / 'existing.mp4'
        with self.app.app_context():
            rows = Video.query.filter_by(path='clips/existing.mp4').all()
            self.assertEqual(_unchanged_media_id(rows, path.stat(), 'video_id'), video_id)

    def test_skips_what_it_cannot_change(self):
        webm = self.add_video(at_end(b'w'), path='clips/other.webm')
        missing = self.add_video(at_end(b'm'), path='clips/gone.mp4')
        (self.videos / 'clips' / 'gone.mp4').unlink()
        with self.app.app_context():
            self.assertEqual(self.job.remux_video(self.video(webm)), 'skipped')
            self.assertEqual(self.job.remux_video(self.video(missing)), 'skipped')

    def test_an_original_in_the_bucket_is_checked_there_and_sent_back(self):
        from fireshare import db, remote_storage
        from fireshare.models import RemoteObject
        content = at_end(b'r')
        video_id = self.add_video(content)
        path = self.videos / 'clips' / 'existing.mp4'
        path.unlink()  # moved to the bucket
        self.add_remote_object('video', video_id, size=len(content))
        with self.app.app_context():
            RemoteObject.query.filter_by(media_id=video_id).update({'mtime': 1_600_000_000.0})
            db.session.commit()

        def open_range(key, start, end, app=None):
            stream = mock.MagicMock()
            stream.__iter__.return_value = iter([content[start:end + 1]])
            return stream

        def download(key, local, mtime=None, app=None):
            Path(local).parent.mkdir(parents=True, exist_ok=True)
            Path(local).write_bytes(content)
            os.utime(local, (mtime, mtime))

        with mock.patch.object(remote_storage, 'enabled', return_value=True), \
                mock.patch.object(remote_storage, 'open_range', side_effect=open_range), \
                mock.patch.object(remote_storage, 'download', side_effect=download), \
                mock.patch.object(remote_storage, 'offload_video_now') as offload, \
                self.app.app_context():
            self.assertEqual(self.job.remux_video(self.video(video_id)), 'remuxed')
            offload.assert_called_once()
            row = RemoteObject.query.filter_by(media_id=video_id, name='original').first()
            # The bucket's copy is the old file now: the offload uploads the new one over it.
            self.assertIsNone(row.mtime)
            self.assertFalse(remote_storage._same_as_row(path.stat(), row))
        self.assertEqual(path.read_bytes(), at_front(b'r'))

    def test_a_faststart_original_in_the_bucket_is_not_fetched(self):
        from fireshare import remote_storage
        content = at_front(b'k')
        video_id = self.add_video(content)
        (self.videos / 'clips' / 'existing.mp4').unlink()
        self.add_remote_object('video', video_id, size=len(content))

        def open_range(key, start, end, app=None):
            stream = mock.MagicMock()
            stream.__iter__.return_value = iter([content[start:end + 1]])
            return stream

        with mock.patch.object(remote_storage, 'enabled', return_value=True), \
                mock.patch.object(remote_storage, 'open_range', side_effect=open_range), \
                mock.patch.object(remote_storage, 'download') as download, \
                self.app.app_context():
            self.assertEqual(self.job.remux_video(self.video(video_id)), 'already')
        download.assert_not_called()

    def test_run_counts_each_outcome(self):
        self.add_video(at_end(b'1'), path='a.mp4')
        self.add_video(at_front(b'2'), path='b.mp4')
        self.add_video(at_end(b'3'), path='c.webm')
        with self.app.app_context():
            state = self.job.run()
        self.assertEqual((state['total'], state['remuxed'], state['already'], state['skipped'], state['failed']),
                         (3, 1, 1, 1, 0))
        self.assertFalse(self.job.read_state()['is_running'])

    def test_one_run_at_a_time(self):
        with self.job.run_lock() as held:
            self.assertTrue(held)
            self.assertTrue(self.job.is_running())
            with self.app.app_context():
                self.assertIsNone(self.job.run())
        self.assertFalse(self.job.is_running())

    def test_the_settings_routes(self):
        self.login()
        from fireshare.api import scan
        with mock.patch.object(scan, 'Popen') as popen:
            response = self.client.post('/api/manual/faststart')
        self.assertEqual(response.status_code, 202, response.get_data(as_text=True))
        self.assertEqual(popen.call_args[0][0], ['fireshare', 'faststart-library'])
        with self.job.run_lock():
            self.assertEqual(self.client.post('/api/manual/faststart').status_code, 409)
        status = self.client.get('/api/manual/faststart').get_json()
        self.assertEqual(status['is_running'], False)
        self.assertIn('remuxed', status)

    def test_the_routes_need_a_signed_in_admin(self):
        self.assertIn(self.client.post('/api/manual/faststart').status_code, (401, 403))
        self.assertIn(self.client.get('/api/manual/faststart').status_code, (401, 403))


if __name__ == '__main__':
    unittest.main()
