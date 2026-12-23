"""Tests for saving an edit as a new video, or each of its segments as one (api/editor.py
_start_new). ffmpeg is stood in for, so they run anywhere; the scan that lists each new
video runs in place of the background process, through the same command line.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
from pathlib import Path
from unittest import mock

from apptest import AppTestCase

MEDIA_INFO = [
    {'index': 0, 'codec_type': 'video', 'codec_name': 'h264', 'width': 1280, 'height': 720, 'duration': '60.0',
     'r_frame_rate': '60/1', 'avg_frame_rate': '60/1'},
    {'index': 1, 'codec_type': 'audio', 'codec_name': 'aac', 'channels': 2, 'tags': {'title': 'Game'}},
    {'index': 2, 'codec_type': 'audio', 'codec_name': 'aac', 'channels': 2, 'tags': {'title': 'Mic'}},
]


def edit(*segments, names=(), audio=None):
    return {'segments': [{'id': str(n), 'name': names[n] if n < len(names) else '', 'in': a, 'out': b, 'audio': True}
                         for n, (a, b) in enumerate(segments)],
            'transitions': [{'type': 'fade', 'duration': 0.5}] * (len(segments) - 1), 'audio': audio}


class SaveAsNewCase(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import cli, util
        from fireshare.api import editor, upload
        self.commands, self.cuts, self.fail_on = [], [], None
        self.login()
        self.video_id = self.add_video(b'x' * 6000, path='clips/fun/match.mp4', title='Match', duration=60)
        self.set_info(MEDIA_INFO)

        def render(cmd, length, *args, should_stop=None, **kwargs):
            self.commands.append(cmd)
            if self.fail_on is not None and len(self.commands) == self.fail_on:
                return mock.Mock(returncode=1)
            Path(cmd[-1]).write_bytes(b'render %d' % len(self.commands))
            return mock.Mock(returncode=0)

        def cut(source, out, start=None, end=None, extra=()):
            self.cuts.append((start, end, list(extra)))
            Path(out).write_bytes(b'cut %d' % len(self.cuts))
            return True

        def scan(cmd, **_):
            result = self.app.test_cli_runner().invoke(cli.cli, cmd[1:])
            self.assertIsNone(result.exception, result.output)
            process = mock.Mock(pid=1)
            process.poll.return_value = 0
            return process

        class InPlace:
            def __init__(self, target, args=(), kwargs=None, daemon=None):
                self.start = lambda: target(*args, **(kwargs or {}))

        for patch in (mock.patch.object(util, 'run_ffmpeg_with_progress', side_effect=render),
                      mock.patch.object(util, 'create_video_crop', side_effect=cut),
                      mock.patch.object(util, 'get_media_info', return_value=MEDIA_INFO),
                      mock.patch.object(util, 'create_poster'),
                      mock.patch.object(util, 'calculate_transcode_timeout', return_value=60),
                      mock.patch.object(upload, 'Popen', scan),
                      mock.patch.object(cli, 'create_app', return_value=self.app),
                      mock.patch.object(editor.threading, 'Thread', InPlace)):
            patch.start()
            self.addCleanup(patch.stop)

    def set_info(self, streams, hdr=False):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=self.video_id).one()
            info.info, info.width, info.height, info.is_hdr = json.dumps(streams), 1280, 720, hdr
            db.session.commit()

    def save(self, client=None, **body):
        return (client or self.client).post(f'/api/video/{self.video_id}/render', json=body)

    def job(self, response):
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        job_id = response.get_json()['render']['id']
        return self.client.get(f'/api/renders/{job_id}').get_json()['render']

    def video(self, video_id):
        from fireshare.models import Video
        with self.app.app_context():
            video = Video.query.filter_by(video_id=video_id).one()
            return {'title': video.info.title, 'private': video.info.private, 'path': video.path.replace('\\', '/'), 'edit': video.info.edit,
                    'crop': video.info.start_time, 'source': (video.source_kind, video.source_id, video.source_start)}


class SaveAsNewTest(SaveAsNewCase):
    def test_an_edit_becomes_a_video_of_its_own(self):
        before = self.video(self.video_id)
        job = self.job(self.save(edit=edit((5, 15), (30, 40)), output='new', title='The short cut', private=True))
        self.assertEqual((job['status'], job['output'], job['error']), ('done', 'new', None))
        self.assertEqual([s['key'] for s in job['steps']], ['check', 'render', 'library'])
        self.assertTrue(all(s['status'] == 'done' for s in job['steps']))
        [result] = job['results']
        self.assertEqual((result['status'], result['duration'], result['gone']), ('done', 19.5, False))
        self.assertEqual(self.video(result['video_id']), {
            'title': 'The short cut', 'private': True, 'path': 'clips/fun/The-short-cut.mp4', 'edit': None, 'crop': None,
            'source': ('video', self.video_id, 5.0)})
        self.assertEqual(self.video(self.video_id), before)
        self.assertIn('-metadata', self.commands[0])
        self.assertEqual(list(Path(self.app.config['PATHS']['processed'], 'editor', 'renders').iterdir()), [])

    def test_a_plain_cut_is_copied_with_every_track(self):
        job = self.job(self.save(edit=edit((5, 15)), output='new'))
        self.assertEqual([s['key'] for s in job['steps']], ['check', 'cut', 'library'])
        self.assertEqual(self.commands, [])
        self.assertEqual(self.cuts[0][:2], (5, 15))
        self.assertEqual(self.cuts[0][2][:4], ['-map', '0:0', '-map', '0:a?'])
        self.assertEqual(self.video(job['results'][0]['video_id'])['title'], 'Match')

    def test_the_whole_original_can_be_saved_too(self):
        self.job(self.save(edit=None, output='new'))
        self.assertEqual(self.cuts[0][:2], (None, None))

    def test_each_segment_becomes_a_video(self):
        job = self.job(self.save(edit=edit((5, 15), (30, 40), (45, 50), names=('Push', '')), output='split',
                                 titles=['The push', '']))
        self.assertEqual(job['status'], 'done')
        videos = [self.video(r['video_id']) for r in job['results']]
        self.assertEqual([v['title'] for v in videos], ['The push', 'Match (2)', 'Match (3)'])
        self.assertEqual([v['source'][2] for v in videos], [5.0, 30.0, 45.0])
        self.assertEqual(len(self.cuts), 3)

    def test_one_that_fails_leaves_the_others_and_can_be_tried_again(self):
        self.fail_on = 2
        audio = {'mode': 'one', 'one': 1}
        job = self.job(self.save(edit=edit((5, 15), (30, 40), (45, 50), audio=audio), output='split'))
        self.assertEqual([r['status'] for r in job['results']], ['done', 'failed', 'done'])
        self.assertEqual(job['status'], 'done')
        self.assertTrue(job['error'])
        kept = [job['results'][n]['video_id'] for n in (0, 2)]
        again = self.job(self.client.post(f"/api/renders/{job['id']}/retry", json={}))
        self.assertEqual([r['status'] for r in again['results']], ['done'] * 3)
        self.assertEqual([again['results'][n]['video_id'] for n in (0, 2)], kept)
        self.assertEqual(len(self.commands), 4)

    def test_a_video_that_could_not_be_rendered(self):
        self.fail_on = 1
        job = self.job(self.save(edit=edit((5, 15), (30, 40)), output='new'))
        self.assertEqual((job['status'], job['results'][0]['status']), ('failed', 'failed'))
        self.assertEqual([s['status'] for s in job['steps']], ['done', 'failed', 'queued'])

    def test_stopping_keeps_what_is_finished(self):
        from fireshare import edit_render
        real = edit_render.Tracker.set_result

        def stop_after_first(tracker, number, **fields):
            real(tracker, number, **fields)
            if fields.get('status') == 'done':
                self.client.post(f'/api/renders/{tracker.job_id}/cancel')
                tracker._checked = 0
        with mock.patch.object(edit_render.Tracker, 'set_result', stop_after_first):
            job = self.job(self.save(edit=edit((5, 15), (30, 40)), output='split'))
        self.assertEqual(job['status'], 'cancelled')
        self.assertEqual([r['status'] for r in job['results']], ['done', 'cancelled'])
        self.assertEqual(self.video(job['results'][0]['video_id'])['title'], 'Match (1)')

    def test_it_takes_the_permission_to_upload(self):
        self.add_user('kit', ['edit_any'])
        client = self.as_user('kit')
        self.assertEqual(self.save(client, edit=edit((5, 15)), output='new').status_code, 403)
        self.assertFalse(client.get(f'/api/video/{self.video_id}/editor').get_json()['can_save_new'])
        self.add_user('ash', ['edit_any', 'upload'])
        self.assertEqual(self.save(self.as_user('ash'), edit=edit((5, 15)), output='new').status_code, 201)

    def test_refused(self):
        self.assertEqual(self.save(edit=edit((5, 15)), output='split').status_code, 400)
        self.assertEqual(self.save(edit=edit((5, 15)), output='both').status_code, 400)

    def test_no_room(self):
        from fireshare import library_video
        with mock.patch.object(library_video.user_storage, 'check_room',
                               return_value=self.app.response_class('Not enough storage', status=507)):
            refused = self.save(edit=edit((5, 15)), output='new')
        self.assertEqual((refused.status_code, refused.get_json()['message']), (507, 'Not enough storage'))

    def test_the_room_left_is_told(self):
        from fireshare import db
        from fireshare.models import User
        self.assertIsNone(self.client.get(f'/api/video/{self.video_id}/editor').get_json()['room'])
        self.add_user('kit', ['edit_any', 'upload'])
        with self.app.app_context():
            User.query.filter_by(username='kit').one().storage_limit_bytes = 1000
            db.session.commit()
        self.assertEqual(self.as_user('kit').get(f'/api/video/{self.video_id}/editor').get_json()['room'], 1000)

    def test_it_leaves_a_running_render_of_the_video_alone(self):
        from fireshare import db
        from fireshare.models import EditRender
        import os
        with self.app.app_context():
            db.session.add(EditRender(id=900, video_id=self.video_id, status='running', worker=os.getpid(), steps='[]'))
            db.session.commit()
        self.job(self.save(edit=edit((5, 15)), output='new'))
        with self.app.app_context():
            self.assertEqual(db.session.get(EditRender, 900).status, 'running')

    def test_the_tone_map_goes_with_it(self):
        from fireshare.models import VideoInfo
        self.set_info([{**MEDIA_INFO[0], 'color_transfer': 'smpte2084', 'color_primaries': 'bt2020'}, *MEDIA_INFO[1:]], hdr=True)
        job = self.job(self.save(edit=edit((5, 15)), tonemap='hable', output='new'))
        with self.app.app_context():
            self.assertEqual(VideoInfo.query.filter_by(video_id=job['results'][0]['video_id']).one().tonemap, 'hable')
