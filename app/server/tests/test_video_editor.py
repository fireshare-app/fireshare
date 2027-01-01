"""Tests for the video editor: its edit lists, and rendering them through the API.

The renders run real ffmpeg on a short clip made here (three audio tracks, like an
OBS recording with game, microphone and chat on their own tracks), with each job's
thread run in place.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fireshare import video_edit

from apptest import AppTestCase

HAVE_FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


def edit(*segments, transitions=None, audio=None):
    return {
        'segments': [{'id': str(n), 'name': f'Segment {n}', 'in': a, 'out': b, 'audio': True}
                     for n, (a, b) in enumerate(segments)],
        'transitions': transitions if transitions is not None else [{'type': 'cut'}] * (len(segments) - 1),
        'audio': audio,
    }


class EditListTests(unittest.TestCase):

    def test_a_plain_crop(self):
        spec = video_edit.normalize(edit((2, 8)), 12, 3)
        self.assertTrue(video_edit.is_crop(spec))
        self.assertEqual(video_edit.crop_times(spec, 12), (2, 8))
        whole = video_edit.normalize(edit((0, 12)), 12, 3)
        self.assertEqual(video_edit.crop_times(whole, 12), (None, None))

    def test_times_are_held_inside_the_video(self):
        spec = video_edit.normalize(edit((-3, 30)), 12, 1)
        self.assertEqual((spec['segments'][0]['in'], spec['segments'][0]['out']), (0, 12))

    def test_length_takes_off_each_transition(self):
        spec = video_edit.normalize(edit((0, 4), (5, 9), (10, 12), transitions=[
            {'type': 'fade', 'duration': 0.5}, {'type': 'cut'}]), 12, 1)
        self.assertAlmostEqual(video_edit.output_duration(spec), 4 + 4 + 2 - 0.5)
        self.assertFalse(video_edit.is_crop(spec))
        self.assertEqual(video_edit.describe(spec), 'Cut 3 segments, joined with 1 transition')

    def test_an_audio_change_is_not_a_plain_crop(self):
        spec = video_edit.normalize(edit((1, 5), audio={'mode': 'one', 'one': 1}), 12, 3)
        self.assertFalse(video_edit.is_crop(spec))
        self.assertEqual([t['index'] for t in spec['audio']['tracks']], [0, 1, 2])

    def test_levels_are_held_to_the_range(self):
        spec = video_edit.normalize(edit((1, 5), audio={'mode': 'mix', 'tracks': [
            {'index': 0, 'db': 40}, {'index': 1, 'db': -90, 'on': False}]}), 12, 2)
        self.assertEqual([(t['db'], t['on']) for t in spec['audio']['tracks']], [(12.0, True), (-30.0, False)])

    def test_no_audio_settings_for_a_video_without_audio(self):
        spec = video_edit.normalize(edit((1, 5), audio={'mode': 'mix'}), 12, 0)
        self.assertIsNone(spec['audio'])

    def test_refused(self):
        cases = [
            ({'segments': []}, 'at least one segment'),
            (edit((1, 1.2)), 'at least 0.5 seconds'),
            (edit((0, 4), (5, 6), transitions=[{'type': 'fade', 'duration': 0.8}]), 'between 0.1 and 0.50'),
            (edit((0, 4), (5, 9), transitions=[{'type': 'spin'}]), 'Unknown transition'),
            (edit((0, 4), (5, 9), (10, 11), transitions=[{'type': 'cut'}]), 'one transition between each pair'),
            (edit((0, 4), audio={'mode': 'one', 'one': 3}), 'no audio track 3'),
            (edit((0, 4), audio={'mode': 'loud'}), 'Unknown audio mode'),
            ({'segments': [{'in': 'a', 'out': 4}]}, 'must be a number'),
        ]
        for raw, message in cases:
            with self.subTest(message=message):
                with self.assertRaises(video_edit.EditError) as caught:
                    video_edit.normalize(raw, 12, 2)
                self.assertIn(message, str(caught.exception))

    def test_track_names(self):
        self.assertEqual(video_edit.track_label({'tags': {'title': 'Discord'}}, 2), 'Discord')
        self.assertEqual(video_edit.track_label({'tags': {'handler_name': 'SoundHandler'}}, 1), 'Track 2')
        self.assertEqual(video_edit.track_label({'tags': {'handler_name': 'OBS Audio Handler'}}, 0), 'Track 1')

    def test_the_render_joins_with_xfade_and_acrossfade(self):
        spec = video_edit.normalize(edit((0, 4), (5, 9), transitions=[{'type': 'wipeleft', 'duration': 1}],
                                         audio={'mode': 'mix', 'tracks': [{'index': 1, 'db': -6}]}), 12, 2)
        cmd = video_edit.render_command('in.mp4', 'out.mp4', spec, video_index=0, audio_tracks=2, default_audio=0,
                                        encoder=video_edit.render_encoders(False, False)[0], framerate='30/1')
        graph = cmd[cmd.index('-filter_complex') + 1]
        self.assertIn('xfade=transition=wipeleft:duration=1.000000:offset=3.000000', graph)
        self.assertIn('acrossfade=d=1.000000', graph)
        self.assertIn('volume=-6.0dB', graph)
        self.assertIn('amix=inputs=2:duration=longest:normalize=0', graph)
        self.assertEqual(cmd.count('-i'), 2)


def probe(path):
    out = subprocess.check_output(['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries',
                                   'stream=index,codec_type,codec_name,width,height:stream_tags:format=duration', str(path)])
    return json.loads(out)


class ReadPeaksTest(unittest.TestCase):
    """What the timeline's waveform is made of, with ffmpeg's output stood in for."""

    def peaks(self, extract, samples):
        from fireshare.api import editor
        path = Path(self.enterContext(tempfile.TemporaryDirectory()), 'audio.mp3')
        path.write_bytes(extract)
        process = mock.Mock(stdout=io.BytesIO(samples), returncode=1)
        with mock.patch.object(editor.sp, 'Popen', return_value=process), \
                mock.patch.object(editor.util, 'background_priority', lambda cmd: cmd):
            return editor._read_peaks(path, 5)

    def test_an_audio_track_with_nothing_in_it_is_flat(self):
        # Its extract is only a header, which ffmpeg can't open.
        self.assertEqual(set(self.peaks(b'header', b'')), {0})

    def test_silence_is_flat(self):
        self.assertEqual(set(self.peaks(bytes(4096), bytes(20000))), {0})

    def test_an_extract_ffmpeg_cannot_read_is_an_error(self):
        self.assertIsNone(self.peaks(bytes(4096), b''))


@unittest.skipUnless(HAVE_FFMPEG, 'needs ffmpeg')
class RenderTests(AppTestCase):
    """A 12 second clip with three audio tracks in the library, rendered for real."""

    @classmethod
    def setUpClass(cls):
        cls.clip_dir = tempfile.mkdtemp(prefix='fireshare-editor-clip-')
        cls.clip = Path(cls.clip_dir, 'clip.mp4')
        subprocess.run([
            'ffmpeg', '-v', 'error', '-y',
            '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=30:duration=12',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=12',
            '-f', 'lavfi', '-i', 'sine=frequency=880:duration=12',
            '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=12',
            '-map', '0:v', '-map', '1:a', '-map', '2:a', '-map', '3:a',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-c:a', 'aac', '-shortest',
            '-metadata:s:a:0', 'title=Game', '-metadata:s:a:1', 'title=Microphone', '-metadata:s:a:2', 'title=Discord',
            str(cls.clip)], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.clip_dir, ignore_errors=True)

    def setUp(self):
        super().setUp()
        from fireshare import db, util
        from fireshare.models import VideoInfo
        self.video_id = vid = self.add_video(self.clip.read_bytes(), path='clips/clip.mp4', duration=12)
        processed = self.app.config['PATHS']['processed']
        (processed / 'video_links' / f'{vid}.mp4').symlink_to(self.videos / 'clips/clip.mp4')
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=vid).first()
            info.info = json.dumps(util.get_media_info(self.clip))
            info.width, info.height, info.is_hdr = 320, 180, False
            db.session.commit()
        self.derived = processed / 'derived' / vid
        self.editor = processed / 'editor' / vid
        self.cropped = self.derived / f'{vid}-cropped.mp4'
        # Each job's thread, and the rebuild's, run in place.
        self.threads = []
        in_place = lambda target, args=(), daemon=None: mock.Mock(start=lambda: target(*args))
        self._patch(mock.patch('fireshare.api.editor.threading.Thread', in_place))
        self._patch(mock.patch('fireshare.api.video.threading.Thread', in_place))
        self._patch(mock.patch('fireshare.api.video.remote_storage.ensure_local_video', return_value=True))
        self._patch(mock.patch('fireshare.api.editor.remote_storage.ensure_local_video', return_value=True))
        self.login()

    def info(self):
        from fireshare.models import VideoInfo
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video_id).first()
            return {k: getattr(info, k) for k in ('start_time', 'end_time', 'has_crop', 'edit')}

    def render(self, spec, **body):
        response = self.client.post(f'/api/video/{self.video_id}/render', json={'edit': spec, **body})
        self.assertIn(response.status_code, (200, 201), response.get_data(as_text=True))
        return response.get_json()['render']

    def job(self, job_id):
        response = self.client.get(f'/api/renders/{job_id}')
        self.assertEqual(response.status_code, 200)
        return response.get_json()['render']

    def test_the_editor_opens_with_the_tracks_and_the_whole_video(self):
        state = self.client.get(f'/api/video/{self.video_id}/editor').get_json()
        self.assertEqual([t['name'] for t in state['audio_tracks']], ['Game', 'Microphone', 'Discord'])
        self.assertEqual(state['edit']['segments'][0]['in'], 0)
        self.assertEqual(state['edit']['segments'][0]['out'], 12)
        self.assertIn('squeezeh', state['transitions'])
        self.assertIsNone(state['render'])
        self.assertFalse(state['source']['remote'])
        # Moved to the S3 bucket: the preview plays it from there.
        (self.app.config['PATHS']['processed'] / 'video_links' / f'{self.video_id}.mp4').unlink()
        self.assertTrue(self.client.get(f'/api/video/{self.video_id}/editor').get_json()['source']['remote'])

    def test_segments_transitions_and_a_mix(self):
        spec = edit((1, 4), (6, 9), (9.5, 11.5),
                    transitions=[{'type': 'fade', 'duration': 0.5}, {'type': 'cut'}],
                    audio={'mode': 'mix', 'tracks': [{'index': 0, 'db': 0}, {'index': 1, 'db': -6},
                                                     {'index': 2, 'on': False}],
                           'keep_originals': True})
        job = self.job(self.render(spec, details_saved=True)['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual([s['key'] for s in job['steps']], ['save', 'check', 'render', 'poster'])
        self.assertTrue(all(s['status'] == 'done' for s in job['steps']), job['steps'])
        self.assertTrue(self.cropped.exists())
        facts = probe(self.cropped)
        self.assertAlmostEqual(float(facts['format']['duration']), 3 + 3 + 2 - 0.5, delta=0.15)
        audio = [s for s in facts['streams'] if s['codec_type'] == 'audio']
        self.assertEqual([video_edit.track_label(s, n) for n, s in enumerate(audio)],
                         ['Edit', 'Game', 'Microphone', 'Discord'])
        info = self.info()
        self.assertTrue(info['has_crop'])
        self.assertIsNone(info['start_time'])
        self.assertEqual(json.loads(info['edit'])['segments'][1]['in'], 6)
        details = self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']
        self.assertEqual(details['duration'], round(7.5))
        summary = details['edit_summary']
        self.assertEqual({k: summary[k] for k in ('segments', 'transitions', 'audio')},
                         {'segments': 3, 'transitions': 1, 'audio': 'mix'})
        self.assertEqual(len(summary['version']), 10)
        self.assertEqual(job['summary']['after']['codec'], 'h264')
        self.assertAlmostEqual(job['summary']['after']['duration'], 7.5, delta=0.01)
        # The job says what it rendered, for the editor to show it again.
        self.assertEqual([s['in'] for s in job['edit']['segments']], [1, 6, 9.5])
        first = job['edit']['transitions'][0]
        self.assertEqual((first['type'], first['duration']), ('fade', 0.5))

    def test_a_cut_before_a_transition(self):
        job = self.job(self.render(edit((1, 3), (4, 6), (8, 10), transitions=[
            {'type': 'cut'}, {'type': 'fade', 'duration': 0.5}]))['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertAlmostEqual(float(probe(self.cropped)['format']['duration']), 5.5, delta=0.1)

    def size(self, path):
        stream = next(s for s in probe(path)['streams'] if s['codec_type'] == 'video')
        return stream['width'], stream['height']

    def test_a_shape_a_speed_and_a_text(self):
        for mode in ('fill', 'fit'):
            spec = edit((1, 3), (4, 5), (6, 8), transitions=[{'type': 'fade', 'duration': 0.5}, {'type': 'cut'}])
            spec['segments'][0].update(speed=0.5, focus=0.2)
            spec['segments'][1].update(speed=4)
            spec['segments'][2].update(speed=1.5)
            spec.update(frame={'shape': '9:16', 'mode': mode},
                        texts=[{'text': 'Clutch!', 'start': 0.5, 'end': 2, 'x': 0.5, 'y': 0.1},
                               {'text': 'Boxed', 'start': 1, 'end': 3, 'back': 'box', 'fade': False}])
            spec['transitions'][0]['duration'] = 0.1
            job = self.job(self.render(spec)['id'])
            self.assertEqual(job['status'], 'done', job)
            self.assertEqual(self.size(self.cropped), (180, 320))
            self.assertAlmostEqual(float(probe(self.cropped)['format']['duration']), 4 + 0.25 + 4 / 3 - 0.1, delta=0.15)
            self.assertEqual([p.name for p in self.derived.glob('*text*')], [])
            details = self.client.get(f'/api/video/details/{self.video_id}').get_json()['info']
            self.assertEqual((details['width'], details['height'], details['original_width']), (180, 320, 320))

    def test_a_tone_map_change_keeps_the_edit_it_has(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        spec = edit((1, 4), (6, 9), transitions=[{'type': 'fade', 'duration': 0.5}])
        self.assertEqual(self.job(self.render(spec)['id'])['status'], 'done')
        rendered = self.cropped.stat().st_mtime_ns
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video_id).first()
            info.is_hdr = True
            db.session.commit()

        def tone_map(source, out, *args, **kwargs):
            shutil.copyfile(source, out)
            return True, None
        self._patch(mock.patch('fireshare.api.video.util.create_sdr_video', side_effect=tone_map))
        with mock.patch('fireshare.api.editor._render_edit') as render_edit:
            job = self.job(self.render(spec, tonemap='mobius')['id'])
        render_edit.assert_not_called()
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual([s['key'] for s in job['steps']], ['check', 'tonemap', 'poster'])
        self.assertEqual(self.cropped.stat().st_mtime_ns, rendered)
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video_id).first()
            self.assertEqual((info.tonemap_operator, info.has_sdr, info.has_crop), ('mobius', True, True))
            self.assertIsNotNone(info.edit)

    def test_a_render_whose_worker_died_is_failed(self):
        from fireshare import db
        from fireshare.models import EditRender
        with self.app.app_context():
            job = EditRender(video_id=self.video_id, user_id=1, status='running', worker=2 ** 22 + 7,
                             steps=json.dumps([{'key': 'check', 'status': 'done'},
                                               {'key': 'render', 'status': 'running'}]))
            db.session.add(job)
            db.session.commit()
            job_id = job.id
        staging = self.derived / f'{self.video_id}-edit.partial.mp4'
        staging.parent.mkdir(parents=True, exist_ok=True)
        staging.write_bytes(b'half')
        render = self.job(job_id)
        self.assertEqual(render['status'], 'failed')
        self.assertIn('Nothing changed', render['error'])
        self.assertEqual(render['steps'][1]['status'], 'failed')
        self.assertFalse(staging.exists())

    def test_the_last_runs_renders_fail_at_start(self):
        from datetime import datetime, timedelta
        from fireshare import db, edit_render
        from fireshare.models import EditRender
        with self.app.app_context():
            old = EditRender(video_id=self.video_id, status='queued', worker=os.getpid(),
                             created_at=datetime.utcnow() - timedelta(minutes=5))
            new = EditRender(video_id=self.video_id, status='queued', worker=os.getpid(),
                             created_at=datetime.utcnow() + timedelta(seconds=5))
            db.session.add_all([old, new])
            db.session.commit()
            edit_render.recover_interrupted(self.app, datetime.utcnow())
            self.assertEqual((old.status, new.status), ('failed', 'queued'))
            self.assertIn('restarted', old.error)

    def test_cut_segments_keep_sound_and_picture_together(self):
        # Ten segments with edges off the frame grid, joined by cuts.
        spec = edit(*[(0.017 + 1.1 * k, 0.017 + 1.1 * k + 0.515) for k in range(10)],
                    audio={'mode': 'one', 'one': 1})
        self.assertEqual(self.job(self.render(spec)['id'])['status'], 'done')
        out = subprocess.check_output(['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_entries',
                                       'stream=codec_type,duration,nb_frames', str(self.cropped)])
        streams = {s['codec_type']: s for s in json.loads(out)['streams']}
        # 0.515 s is 15.45 frames: each segment is 15 frames, and its sound as long.
        self.assertEqual(int(streams['video']['nb_frames']), 150)
        self.assertAlmostEqual(float(streams['audio']['duration']), 5.0, delta=0.03)

    def test_a_single_segment_is_saved_as_a_crop(self):
        job = self.job(self.render(edit((2, 8)))['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(self.info(), {'start_time': 2, 'end_time': 8, 'has_crop': True, 'edit': None})
        self.assertEqual([s['label'] for s in job['steps'] if s['key'] == 'render'], ['Cut the clip'])

    def test_revert_brings_the_whole_video_back(self):
        self.render(edit((0, 4), (6, 9), transitions=[{'type': 'fadeblack', 'duration': 0.4}]))
        self.assertTrue(self.info()['has_crop'])
        response = self.client.post(f'/api/video/{self.video_id}/revert')
        self.assertEqual(response.status_code, 201)
        job = self.job(response.get_json()['render']['id'])
        self.assertEqual(job['status'], 'done', job)
        self.assertEqual(self.info(), {'start_time': None, 'end_time': None, 'has_crop': False, 'edit': None})
        self.assertFalse(self.cropped.exists())

    def test_nothing_to_render(self):
        self.assertIsNone(self.render(edit((0, 12))))

    def test_a_bad_edit_is_refused(self):
        response = self.client.post(f'/api/video/{self.video_id}/render', json={'edit': edit((1, 1.1))})
        self.assertEqual(response.status_code, 400)
        self.assertIn('at least 0.5 seconds', response.get_json()['message'])

    def test_a_failed_render_changes_nothing(self):
        broken = {'name': 'broken', 'kind': 'cpu', 'video_codec': 'no_such_encoder', 'pix_fmt': 'yuv420p', 'args': []}
        with mock.patch('fireshare.api.editor.video_edit.render_encoders', return_value=[broken]):
            job = self.job(self.render(edit((0, 4), (6, 9)))['id'])
        self.assertEqual(job['status'], 'failed')
        self.assertIn('Nothing changed', job['error'])
        self.assertTrue(job['log'])
        self.assertEqual([s['status'] for s in job['steps'] if s['key'] == 'render'], ['failed'])
        self.assertEqual(self.info(), {'start_time': None, 'end_time': None, 'has_crop': False, 'edit': None})
        self.assertFalse(list(self.derived.glob('*partial*')))

    def test_a_cancelled_render_never_starts(self):
        started = []
        with mock.patch('fireshare.api.editor.threading.Thread',
                        lambda target, args=(), daemon=None: mock.Mock(start=lambda: started.append((target, args)))):
            job = self.render(edit((0, 4), (6, 9)))
        self.assertEqual(job['status'], 'queued')
        self.assertEqual(self.client.post(f"/api/renders/{job['id']}/cancel").get_json()['render']['status'],
                         'cancelled')
        target, args = started[0]
        target(*args)
        self.assertEqual(self.job(job['id'])['status'], 'cancelled')
        self.assertEqual(self.info()['edit'], None)

    def test_a_newer_render_replaces_a_queued_one(self):
        started = []
        with mock.patch('fireshare.api.editor.threading.Thread',
                        lambda target, args=(), daemon=None: mock.Mock(start=lambda: started.append((target, args)))):
            first = self.render(edit((0, 4), (6, 9)))
            second = self.render(edit((1, 5), (6, 9)))
        for target, args in started:
            target(*args)
        self.assertEqual(self.job(first['id'])['status'], 'cancelled')
        self.assertEqual(self.job(second['id'])['status'], 'done')
        self.assertEqual(json.loads(self.info()['edit'])['segments'][0]['in'], 1)
        tray = self.client.get('/api/renders').get_json()['renders']
        self.assertEqual([r['id'] for r in tray], [second['id']])

    def test_a_new_render_puts_away_the_finished_ones(self):
        first = self.render(edit((2, 8)))
        second = self.client.post(f'/api/video/{self.video_id}/revert').get_json()['render']
        self.assertEqual([r['id'] for r in self.client.get('/api/renders').get_json()['renders']], [second['id']])
        self.client.post(f"/api/renders/{second['id']}/dismiss")
        # The editor does not bring back the edit the revert replaced.
        state = self.client.get(f'/api/video/{self.video_id}/editor').get_json()
        self.assertIsNone(state['render'])
        self.assertNotEqual(first['id'], second['id'])

    def test_the_tray_lists_and_dismisses(self):
        job = self.render(edit((2, 8)))
        self.assertEqual([r['id'] for r in self.client.get('/api/renders').get_json()['renders']], [job['id']])
        self.client.post(f"/api/renders/{job['id']}/dismiss")
        self.assertEqual(self.client.get('/api/renders').get_json()['renders'], [])

    def test_per_track_waveforms_and_the_filmstrip(self):
        response = self.client.get(f'/api/video/audio?id={self.video_id}&track=1')
        self.assertEqual(response.status_code, 200)
        response.close()
        self.assertTrue((self.editor / f'{self.video_id}-audio-1.mp3').exists())
        self.assertEqual(self.client.get(f'/api/video/audio?id={self.video_id}&track=7').status_code, 404)
        response = self.client.get(f'/api/video/{self.video_id}/filmstrip')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/jpeg')
        response.close()
        self.assertTrue((self.editor / 'filmstrip.jpg').exists())

    def test_what_the_editor_cuts_from_the_original_stays_out_of_derived(self):
        """nginx serves derived/ to anyone who may watch the video, and these files
        hold what an edit cut out or muted."""
        self.render(edit((2, 8)))

        def frame(source, seconds, operator, out_dir, **options):
            # Stands in for ffmpeg, whose WebP encoder not every build has.
            out_dir.mkdir(parents=True, exist_ok=True)
            files = out_dir / f'{seconds:.1f}.webp', out_dir / f'{seconds:.1f}-zoom.webp'
            for file in files:
                file.write_bytes(b'webp')
            return files

        vid = self.video_id
        with mock.patch('fireshare.api.video.util.render_tonemap_preview', frame):
            for url in (f'/api/video/audio?id={vid}', f'/api/video/audio?id={vid}&track=2',
                        f'/api/video/{vid}/peaks', f'/api/video/{vid}/peaks?track=0',
                        f'/api/video/{vid}/filmstrip',
                        # A frame of the original, and one of the edit: viewers are
                        # served the edit anyway, so its frames stay where they were.
                        f'/api/video/{vid}/tonemap/preview?source=original&t=10',
                        f'/api/video/{vid}/tonemap/preview?t=1'):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, url)
                response.close()
        made = sorted(p.relative_to(self.editor).as_posix() for p in self.editor.rglob('*') if p.is_file())
        self.assertEqual(made, sorted([
            f'{vid}-audio.mp3', f'{vid}-audio-peaks.json', f'{vid}-audio-0.mp3', f'{vid}-audio-0-peaks.json',
            f'{vid}-audio-2.mp3', 'filmstrip.jpg', 'tonemap-preview/10.0.webp', 'tonemap-preview/10.0-zoom.webp']))
        from fireshare import editor_files
        in_derived = [p.relative_to(self.derived).as_posix() for p in self.derived.rglob('*')]
        self.assertEqual([name for name in in_derived if editor_files._is_legacy_file(vid, name)], [])
        self.assertNotIn('tonemap-preview-original', in_derived)
        self.assertIn('tonemap-preview/1.0.webp', in_derived)
        self.assertNotIn('tonemap-preview/10.0.webp', in_derived)

    def test_deleting_the_video_deletes_its_editor_files(self):
        self.client.get(f'/api/video/{self.video_id}/filmstrip').close()
        self.assertTrue(self.editor.is_dir())
        self.assertEqual(self.client.delete(f'/api/video/delete/{self.video_id}').status_code, 200)
        # In the trash they are kept, for a restore; deleting it for good removes them.
        self.assertTrue(self.editor.is_dir())
        gone = self.client.post('/api/trash/delete', json={'items': [{'type': 'video', 'id': self.video_id}]})
        self.assertEqual([item['id'] for item in gone.get_json()['deleted']], [self.video_id])
        self.assertFalse(self.editor.exists())

    def test_peaks_per_track(self):
        def peaks(track):
            response = self.client.get(f'/api/video/{self.video_id}/peaks?track={track}')
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            body = json.loads(response.get_data(as_text=True))
            response.close()
            return body['peaks']
        tone, silent = peaks(0), peaks(2)
        self.assertEqual(len(tone), 3000)
        self.assertGreater(min(tone[10:-10]), 0.1)
        self.assertTrue(all(0 <= p <= 1 for p in tone))
        self.assertEqual(max(silent), 0)
        # Kept beside the extract, and read from there the second time.
        self.assertTrue((self.editor / f'{self.video_id}-audio-0-peaks.json').exists())
        self.assertEqual(peaks(0), tone)
        self.assertEqual(self.client.get(f'/api/video/{self.video_id}/peaks?track=7').status_code, 404)
        self.assertEqual(self.client.get(f'/api/video/{self.video_id}/peaks?track=x').status_code, 404)


if __name__ == '__main__':
    unittest.main()
