"""Tests for cancelling transcoding while an editor's rebuild is making an SDR copy.

Cancelling used to kill the pid in the status file, which for an editor's rebuild is
the web worker it runs in; the video was left with a tone map and no SDR copy, and the
editor waited on a copy nothing was making. The rebuild is now asked to stop, and the
copy is recorded as cancelled.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fireshare import util

from apptest import AppTestCase


class CancelRequestTest(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp(prefix='fireshare-cancel-'))
        self.addCleanup(shutil.rmtree, self.data, ignore_errors=True)

    def test_a_cancel_reaches_rebuilds_started_before_it(self):
        before = time.time()
        self.assertFalse(util.transcode_cancel_requested_since(self.data, before))
        util.request_transcode_cancel(self.data)
        self.assertTrue(util.transcode_cancel_requested_since(self.data, before))
        self.assertFalse(util.transcode_cancel_requested_since(self.data, time.time() + 1))

    def test_an_editor_rebuild_keeps_its_mark_through_progress(self):
        util.write_transcoding_status(self.data, 1, 1, 'clip', resolution='SDR', editor=True)
        # Reports progress the way ffmpeg's -progress does, then exits.
        script = ('import sys, time\n'
                  'for t in (1, 2):\n'
                  '    print(f"out_time_us={t * 1000000}\\nspeed=1.0x\\nprogress=continue", flush=True)\n'
                  '    time.sleep(0.6)\n')
        util.run_ffmpeg_with_progress([sys.executable, '-c', script, 'out.mp4'], 10, data_path=self.data)
        status = util.read_transcoding_status(self.data)
        self.assertIn('percent', status)
        self.assertTrue(status.get('editor'))

    def test_other_writers_are_not_marked(self):
        util.write_transcoding_status(self.data, 0, 3, pid=1234)
        self.assertNotIn('editor', util.read_transcoding_status(self.data))


class StoppedTranscodeTest(unittest.TestCase):
    """A stopped encode is reported as cancelled, not as a failed encoder: no other
    encoder is tried and the one that works stays cached."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='fireshare-stop-'))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.out = self.dir / 'v-sdr.mp4'
        patches = [
            mock.patch.object(util, 'validate_video_file', return_value=(True, None, None)),
            mock.patch.object(util, 'get_video_duration', return_value=10),
            mock.patch.object(util, 'get_video_framerate', return_value=30),
            mock.patch.object(util, '_build_transcode_command',
                              side_effect=lambda src, tmp, *a, **k: ['ffmpeg', str(src), str(tmp)]),
            mock.patch.dict(util._working_encoder_cache, {'cpu': None, 'gpu': None}),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def stop(self):
        def run(cmd, *args, should_stop=None, **kwargs):
            self.assertIsNotNone(should_stop)
            Path(cmd[-1]).write_bytes(b'partial')
            raise util.TranscodeCancelled()
        with mock.patch.object(util, 'run_ffmpeg_with_progress', side_effect=run) as runs:
            result = util.create_sdr_video('clip.mp4', self.out, 'hable', should_stop=lambda: True)
        return result, runs

    def test_with_a_cached_encoder(self):
        encoder = {'name': 'H.264 CPU'}
        util._working_encoder_cache['cpu'] = encoder
        result, runs = self.stop()
        self.assertEqual(result, (False, 'cancelled'))
        self.assertEqual(runs.call_count, 1)
        self.assertIs(util._working_encoder_cache['cpu'], encoder)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_while_finding_an_encoder(self):
        result, runs = self.stop()
        self.assertEqual(result, (False, 'cancelled'))
        self.assertEqual(runs.call_count, 1)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_the_editor_is_told_it_was_cancelled(self):
        self.assertIn('Cancelled', util.sdr_failure_message('cancelled'))


class CancelEndpointTest(AppTestCase):
    def cancel(self, status):
        util.write_transcoding_status(self.data, **status)
        self.login()
        with mock.patch('fireshare.api.transcoding.os.kill') as kill, \
                mock.patch('fireshare.api.transcoding.os.killpg') as killpg:
            response = self.client.post('/api/admin/transcoding/cancel')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return kill, killpg

    def test_an_editor_rebuild_is_asked_to_stop_not_killed(self):
        started = time.time()
        kill, killpg = self.cancel({'current': 1, 'total': 1, 'current_video': 'clip', 'pid': os.getpid(),
                                    'resolution': 'SDR', 'editor': True})
        kill.assert_not_called()
        killpg.assert_not_called()
        self.assertTrue(util.transcode_cancel_requested_since(self.data, started))

    def test_the_scan_is_still_stopped(self):
        # The scheduled scan is a child of a web worker, in the server's own group.
        kill, killpg = self.cancel({'current': 1, 'total': 4, 'current_video': 'clip', 'pid': os.getpid()})
        kill.assert_called_once()
        self.assertEqual(kill.call_args[0][0], os.getpid())


class CancelFindsTheScanTest(AppTestCase):
    """The status file names whoever wrote it last. A scan started by another worker
    is found by the lock it holds, even when an editor's rebuild wrote last."""

    def setUp(self):
        super().setUp()
        self.scan = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        self.addCleanup(self.scan.wait)
        self.addCleanup(self.scan.kill)
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / util.TRANSCODE_LOCK).write_text(str(self.scan.pid))
        self.login()

    def cancel(self):
        with mock.patch('fireshare.api.transcoding.os.kill', wraps=os.kill) as kill, \
                mock.patch('fireshare.api.transcoding.os.killpg') as killpg:
            response = self.client.post('/api/admin/transcoding/cancel')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return [c[0] for c in kill.call_args_list + killpg.call_args_list if c[0][1] == signal.SIGTERM]

    def test_after_an_editor_rebuild_wrote_the_status(self):
        util.write_transcoding_status(self.data, 1, 1, 'clip', pid=os.getpid(), resolution='SDR', editor=True)
        self.assertEqual(self.cancel(), [(self.scan.pid, signal.SIGTERM)])

    def test_with_no_status_written(self):
        self.assertEqual(self.cancel(), [(self.scan.pid, signal.SIGTERM)])


class RebuildCancelTest(AppTestCase):
    """An editor's rebuild stopped by a cancel records the SDR copy as cancelled and
    makes no transcodes."""

    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import VideoInfo
        self.video_id = self.add_video(b'hdr clip', duration=30)
        with self.app.app_context():
            vi = VideoInfo.query.filter_by(video_id=self.video_id).first()
            vi.is_hdr = True
            vi.tonemap = 'hable'
            db.session.commit()
        self.transcodes = mock.Mock(return_value={})
        for patcher in [
            mock.patch('fireshare.api.video.remote_storage.ensure_local_video', return_value=True),
            mock.patch.object(util, 'create_poster'),
            mock.patch.object(util, 'transcode_video_qualities', self.transcodes),
            # The rebuild's thread, run in place.
            mock.patch('fireshare.api.video.threading.Thread',
                       lambda target, daemon=None: mock.Mock(start=target)),
        ]:
            self._patch(patcher)

    def rebuild(self, sdr):
        from fireshare.api.video import _rebuild_for_tonemap
        from fireshare.models import Video, VideoInfo
        with mock.patch.object(util, 'create_sdr_video', side_effect=sdr), self.app.app_context():
            video = Video.query.filter_by(video_id=self.video_id).first()
            _rebuild_for_tonemap(video, video.info, self.app.config['PATHS'])
            return VideoInfo.query.filter_by(video_id=self.video_id).first()

    def test_cancelled_while_making_the_copy(self):
        def sdr(*args, should_stop, **kwargs):
            self.assertFalse(should_stop())
            util.request_transcode_cancel(self.data)
            self.assertTrue(should_stop())
            return False, 'cancelled'
        vi = self.rebuild(sdr)
        self.assertFalse(vi.has_sdr)
        self.assertEqual(vi.sdr_error, util.sdr_failure_message('cancelled'))
        self.transcodes.assert_not_called()

    def test_an_earlier_failure_is_cleared_while_the_copy_is_made(self):
        # The editor waits for the copy while there is neither a copy nor a failure.
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=self.video_id).first().sdr_error = 'Failed before'
            db.session.commit()

        def sdr(*args, should_stop, **kwargs):
            db.session.expire_all()
            self.assertIsNone(VideoInfo.query.filter_by(video_id=self.video_id).first().sdr_error)
            return False, 'encoders'
        vi = self.rebuild(sdr)
        self.assertEqual(vi.sdr_error, util.sdr_failure_message('encoders'))

    def test_a_cancel_from_before_the_save_is_ignored(self):
        util.request_transcode_cancel(self.data)
        time.sleep(0.01)

        def sdr(src, out, *args, should_stop, **kwargs):
            self.assertFalse(should_stop())
            Path(out).write_bytes(b'sdr')
            return True, None
        vi = self.rebuild(sdr)
        self.assertTrue(vi.has_sdr)
        self.assertIsNone(vi.sdr_error)


if __name__ == '__main__':
    unittest.main()
