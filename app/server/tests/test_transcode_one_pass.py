"""Tests for making every quality of a video in one ffmpeg run, and for running
background ffmpeg at a lower priority.

The one-pass run decodes the source once for all its outputs. Anything that goes
wrong with it falls back to one run per quality, as transcodes were made before.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare import util


def stream(index, kind, width=None, height=None, channels=None, default=False, attached_pic=False):
    return {'index': index, 'codec_type': kind, 'width': width, 'height': height, 'channels': channels,
            'disposition': {'default': int(default), 'attached_pic': int(attached_pic)}}


class DefaultStreamTest(unittest.TestCase):
    def pick(self, streams):
        with mock.patch.object(util, 'get_media_info', return_value=streams):
            return util._default_stream_indexes('clip.mp4')

    def test_a_plain_recording(self):
        self.assertEqual(self.pick([stream(0, 'video', 1920, 1080, default=True),
                                    stream(1, 'audio', channels=2, default=True)]), (0, 1))

    def test_the_largest_video_and_the_audio_with_most_channels(self):
        self.assertEqual(self.pick([stream(0, 'video', 1280, 720), stream(1, 'video', 2560, 1440),
                                    stream(2, 'audio', channels=2), stream(3, 'audio', channels=6)]), (1, 3))

    def test_default_streams_come_first(self):
        self.assertEqual(self.pick([stream(0, 'video', 2560, 1440), stream(1, 'video', 1920, 1080, default=True),
                                    stream(2, 'audio', channels=6), stream(3, 'audio', channels=2, default=True)]),
                         (1, 3))

    def test_cover_art_is_passed_over(self):
        self.assertEqual(self.pick([stream(0, 'video', 3000, 3000, attached_pic=True, default=True),
                                    stream(1, 'video', 1920, 1080)]), (1, None))

    def test_ties_go_to_the_first(self):
        # OBS records extra audio tracks of the same layout; ffmpeg takes the first.
        self.assertEqual(self.pick([stream(0, 'video', 1920, 1080), stream(1, 'audio', channels=2),
                                    stream(2, 'audio', channels=2)]), (0, 1))

    def test_no_video_or_no_probe(self):
        self.assertIsNone(self.pick([stream(0, 'audio', channels=2)]))
        self.assertIsNone(self.pick(None))


class OnePassTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='fireshare-onepass-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))
        self.source = self.tmp / 'source.mp4'
        self.source.write_bytes(b'')
        self.targets = [(1080, self.tmp / 'v-1080p.mp4'), (720, self.tmp / 'v-720p.mp4'), (480, self.tmp / 'v-480p.mp4')]
        for patcher in (
            mock.patch.dict(util._working_encoder_cache, {'gpu': None, 'cpu': None}),
            mock.patch.object(util, '_one_pass_refused', set()),
            mock.patch.object(util, 'validate_video_file', return_value=(True, None, None)),
            mock.patch.object(util, 'get_media_info', return_value=[
                stream(0, 'video', 2560, 1440, default=True), stream(1, 'audio', channels=2, default=True)]),
            mock.patch.object(util, 'get_video_duration', return_value=30.0),
            mock.patch.object(util, 'get_video_framerate', return_value=60.0),
            mock.patch.object(util, 'calculate_transcode_timeout', return_value=600),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.commands = []

    def ffmpeg(self, returncode=0):
        """A stand-in for run_ffmpeg_with_progress that writes each output it is given."""
        def run(cmd, total_duration, timeout_seconds=None, data_path=None, should_stop=None):
            self.commands.append((cmd, timeout_seconds))
            if returncode == 0:
                for arg in cmd:
                    if arg.endswith('.tmp.mp4'):
                        Path(arg).write_bytes(b'made')
            return mock.Mock(returncode=returncode)
        return mock.patch.object(util, 'run_ffmpeg_with_progress', side_effect=run)

    def test_every_quality_from_one_run(self):
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality') as per_height:
            results = util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(results, {1080: (True, None), 720: (True, None), 480: (True, None)})
        per_height.assert_not_called()
        self.assertEqual(len(self.commands), 1)
        cmd, timeout = self.commands[0]
        self.assertEqual(cmd.count('-i'), 1)
        self.assertEqual(timeout, 1800)  # one height's allowance for each
        # Each output maps the default video and audio, scales to its own height, and
        # gets its own bitrate ceiling.
        outputs = []
        start = cmd.index(str(self.source)) + 1
        for i, arg in enumerate(cmd):
            if arg.endswith('.tmp.mp4'):
                outputs.append(cmd[start:i])
                start = i + 1
        self.assertEqual(len(outputs), 3)
        for (height, _), args in zip(self.targets, outputs):
            self.assertEqual(args[:4], ['-map', '0:0', '-map', '0:1'])
            self.assertEqual(args[4:], util._transcode_output_args(height, util._get_encoder_candidates()[0], 60.0))
            self.assertIn(f'scale=-2:{height}', args)
        for _, out_path in self.targets:
            self.assertEqual(out_path.read_bytes(), b'made')
            self.assertFalse(out_path.with_name(out_path.stem + '.tmp.mp4').exists())
        # The encoder that worked is used from then on, as a per-height run would set it.
        self.assertEqual(util._working_encoder_cache['cpu']['name'], 'H.264 CPU')

    def test_no_audio_maps_none(self):
        util.get_media_info.return_value = [stream(0, 'video', 2560, 1440)]
        with self.ffmpeg():
            util.transcode_video_qualities(self.source, self.targets[:2])
        cmd = self.commands[0][0]
        self.assertEqual([cmd[i + 1] for i, a in enumerate(cmd) if a == '-map'], ['0:0', '0:0'])

    def test_a_failed_run_falls_back_to_one_run_per_quality(self):
        with self.ffmpeg(returncode=1), \
                mock.patch.object(util, 'transcode_video_quality', return_value=(True, None)) as per_height:
            results = util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(results, {1080: (True, None), 720: (True, None), 480: (True, None)})
        self.assertEqual([c.args[2] for c in per_height.call_args_list], [1080, 720, 480])
        self.assertEqual(list(self.tmp.glob('*.tmp.mp4')), [])
        # Not tried again with that encoder by this process.
        self.assertEqual(util._one_pass_refused, {'H.264 CPU'})
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality', return_value=(True, None)) as per_height:
            util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(per_height.call_count, 3)

    def test_unreadable_streams_fall_back(self):
        util.get_media_info.return_value = None
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality', return_value=(True, None)) as per_height:
            util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(self.commands, [])
        self.assertEqual(per_height.call_count, 3)

    def test_a_corrupt_source_is_reported_for_every_quality(self):
        util.validate_video_file.return_value = (False, 'decode errors', None)
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality') as per_height:
            results = util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(set(results.values()), {(False, 'corruption')})
        self.assertEqual(self.commands, [])
        per_height.assert_not_called()

    def test_a_corrupt_result_per_quality_ends_the_fallback(self):
        util.get_media_info.return_value = None
        with mock.patch.object(util, 'transcode_video_quality', return_value=(False, 'corruption')) as per_height:
            results = util.transcode_video_qualities(self.source, self.targets)
        self.assertEqual(per_height.call_count, 1)
        self.assertEqual(set(results.values()), {(False, 'corruption')})

    def test_one_quality_runs_as_before(self):
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality', return_value=(True, None)) as per_height:
            self.assertEqual(util.transcode_video_qualities(self.source, self.targets[:1]), {1080: (True, None)})
        self.assertEqual(self.commands, [])
        per_height.assert_called_once()

    def test_gpu_without_nvenc_uses_the_per_height_path(self):
        with self.ffmpeg(), mock.patch.object(util, 'check_nvenc_available', return_value=False), \
                mock.patch.object(util, 'transcode_video_quality', return_value=(True, None)) as per_height:
            util.transcode_video_qualities(self.source, self.targets, use_gpu=True)
        self.assertEqual(self.commands, [])
        self.assertEqual(per_height.call_count, 3)

    def test_a_stopped_run_leaves_nothing(self):
        def cancelled(*args, **kwargs):
            for arg in args[0]:
                if arg.endswith('.tmp.mp4'):
                    Path(arg).write_bytes(b'partial')
            raise util.TranscodeCancelled()
        with mock.patch.object(util, 'run_ffmpeg_with_progress', side_effect=cancelled), \
                mock.patch.object(util, 'transcode_video_quality') as per_height:
            results = util.transcode_video_qualities(self.source, self.targets, should_stop=lambda: False)
        self.assertEqual(set(results.values()), {(False, 'cancelled')})
        per_height.assert_not_called()
        self.assertEqual(list(self.tmp.iterdir()), [self.source])

    def test_stopped_before_it_starts(self):
        with self.ffmpeg(), mock.patch.object(util, 'transcode_video_quality') as per_height:
            results = util.transcode_video_qualities(self.source, self.targets, should_stop=lambda: True)
        self.assertEqual(set(results.values()), {(False, 'cancelled')})
        self.assertEqual(self.commands, [])
        per_height.assert_not_called()


class BackgroundPriorityTest(unittest.TestCase):
    def test_nice_is_added_only_where_still_needed(self):
        cmd = ['ffmpeg', '-i', 'x']
        with mock.patch.object(util.os, 'nice', return_value=0), \
                mock.patch.object(util.shutil, 'which', return_value='/usr/bin/nice'):
            self.assertEqual(util.background_priority(cmd), ['nice', '-n', '10', *cmd])
        with mock.patch.object(util.os, 'nice', return_value=4), \
                mock.patch.object(util.shutil, 'which', return_value='/usr/bin/nice'):
            self.assertEqual(util.background_priority(cmd), ['nice', '-n', '6', *cmd])
        # A fireshare command already lowered itself, and its ffmpeg runs inherit that.
        with mock.patch.object(util.os, 'nice', return_value=10):
            self.assertEqual(util.background_priority(cmd), cmd)
        with mock.patch.object(util.os, 'nice', return_value=0), mock.patch.object(util.shutil, 'which', return_value=None):
            self.assertEqual(util.background_priority(cmd), cmd)

    def test_background_commands_lower_their_priority(self):
        from click.testing import CliRunner
        from fireshare import cli as cli_module
        for command, lowered in (('offload', True), ('list-users', False)):
            with mock.patch.object(cli_module.os, 'nice', return_value=0) as nice, \
                    mock.patch.object(cli_module, '_app_context', side_effect=RuntimeError('stop here')):
                CliRunner().invoke(cli_module.cli, [command])
            self.assertEqual(mock.call(10) in nice.call_args_list, lowered, command)
