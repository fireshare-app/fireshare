"""Tests for choosing the audio track while watching (audio_tracks.py). ffmpeg isn't run:
what it would be told to do is checked instead.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import time
from pathlib import Path
from unittest import mock

from apptest import AppTestCase


def stream(index, kind, **more):
    return {'index': index, 'codec_type': kind, **more}


STREAMS = [
    stream(0, 'video', width=1280, height=720, codec_name='h264', r_frame_rate='60/1'),
    stream(1, 'audio', channels=2, codec_name='aac', disposition={'default': 1}, tags={'title': 'Game'}),
    stream(2, 'audio', channels=1, codec_name='pcm_s16le', tags={'title': 'Mic'}),
    stream(3, 'audio', channels=2, codec_name='aac', tags={'title': 'Discord'}),
]


class AudioTracksTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.video_id = self.add_video(b'three tracks', 'a/three.mp4', duration=60)
        self.processed = Path(self.tmp, 'processed')
        self.put('video_links', f'{self.video_id}.mp4')
        self.info(info=json.dumps(STREAMS), private=False)
        self.owner = self.app.test_client()
        self.owner.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.visitor = self.app.test_client()
        self.commands = []

        def run(args, tmp, beat):
            self.commands.append(args)
            tmp.write_bytes(b'x' * 1000)
            return True
        from fireshare import audio_tracks
        self._patch(mock.patch.object(audio_tracks, '_run', run))

        class Now:
            """A thread that has already run by the time it was started."""
            def __init__(self, target, args, daemon):
                self.start = lambda: target(*args)
        self._patch(mock.patch.object(audio_tracks.threading, 'Thread', Now))

    def put(self, *parts, data=b'video'):
        path = self.processed.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def info(self, **values):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=self.video_id).update(values)
            db.session.commit()

    def tick(self, tracks):
        response = self.owner.put(f'/api/video/details/{self.video_id}', json={'viewer_tracks': tracks})
        return response.status_code

    def offered(self):
        found = self.visitor.get(f'/api/video/details/{self.video_id}').get_json()['info']['audio_tracks']
        return [t['name'] for t in found]

    def ask(self, track, quality='source', client=None):
        return (client or self.visitor).post(f'/api/video/{self.video_id}/audio-track/{track}', json={'quality': quality})

    def make(self, track, quality='source'):
        self.assertEqual(self.ask(track, quality).get_json(), {'state': 'making'})
        answer = self.ask(track, quality).get_json()
        self.assertEqual(answer['state'], 'ready')
        return answer['name']

    def fetch(self, name, client=None):
        direct = (client or self.visitor).get(f'/api/video/{self.video_id}/audio-track/{name}').status_code
        nginx = (client or self.visitor).get('/api/video/nginx-auth-track', headers={
            'X-Fireshare-Video-Id': self.video_id, 'X-Fireshare-Track': name}).status_code
        self.assertEqual(nginx, 200 if direct == 200 else 403)
        return direct

    def test_nothing_is_offered_until_its_owner_ticks_it(self):
        self.assertEqual(self.offered(), [])
        self.assertEqual(self.ask(1).status_code, 404)
        self.assertEqual(self.tick([]), 201)
        self.assertEqual(self.offered(), [])
        self.assertEqual(self.tick([2]), 201)
        self.assertEqual(self.offered(), ['Game', 'Discord'])
        self.assertEqual(self.ask(1).status_code, 404)
        self.assertEqual(self.ask(0).status_code, 404)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.tick(None), 201)
        self.assertEqual(self.offered(), [])

    def test_only_a_list_of_its_own_tracks_is_taken(self):
        for bad in ([3], [-1], ['1'], [True], 'all', 1, {'1': True}):
            self.assertEqual(self.tick(bad), 400, bad)

    def test_a_copy_is_made_once_and_served(self):
        self.tick([1, 2])
        name = self.make(2)
        self.assertEqual(self.fetch(name), 200)
        self.ask(2)
        self.assertEqual(len(self.commands), 1)
        args = self.commands[0]
        self.assertEqual(args[args.index('-map') + 2:args.index('-c:v')], ['-map', '0:a:2'])
        self.assertEqual(args[-2:], ['-c:a', 'copy'])
        # No browser plays PCM in an MP4.
        self.make(1)
        self.assertIn('aac', self.commands[1])

    def test_unticking_a_track_ends_the_copies_of_it(self):
        self.tick([2])
        name = self.make(2)
        self.tick([1])
        self.assertEqual(self.fetch(name), 404)
        self.assertEqual(self.fetch('../../derived/x.mp4'), 404)

    def test_a_trimmed_videos_tracks_are_trimmed_to_match(self):
        self.tick([2])
        whole = self.make(2)
        self.put('derived', self.video_id, f'{self.video_id}-cropped.mp4')
        self.put('derived', self.video_id, f'{self.video_id}-720p.mp4', data=b'smaller')
        self.info(start_time=5, end_time=20, has_crop=True)
        # The copy of the whole recording holds what was just cut off.
        self.assertEqual(self.fetch(whole), 404)
        self.make(2)
        args = self.commands[-1]
        self.assertEqual(args[:5], ['-ss', '5.0', '-to', '20.0', '-i'])
        self.make(2, '720p')
        args = self.commands[-1]
        self.assertEqual(Path(args[1]).name, f'{self.video_id}-720p.mp4')
        self.assertEqual(args[2:7], ['-ss', '5.0', '-to', '20.0', '-i'])
        self.assertIn('1:a:2', args)

    def test_a_quality_without_a_file_has_no_copy(self):
        self.tick([2])
        self.assertEqual(self.ask(2, '480p').status_code, 404)
        self.assertEqual(self.ask(2, '../x').status_code, 404)

    def test_an_edit_offers_tracks_only_when_it_kept_them(self):
        from fireshare import video_edit
        self.tick([1, 2])
        self.put('derived', self.video_id, f'{self.video_id}-cropped.mp4')

        def edit(keep):
            spec = video_edit.normalize({
                'segments': [{'in': 0, 'out': 10, 'audio': True}, {'in': 20, 'out': 30, 'audio': True}],
                'transitions': [{'type': 'cut', 'duration': 0}],
                'audio': {'mode': 'mix', 'keep_originals': keep,
                          'tracks': [{'index': n, 'on': True, 'db': 0} for n in range(3)]},
            }, 60, 3)
            self.info(edit=video_edit.dump(spec), has_crop=True, start_time=None, end_time=None)
        edit(False)
        self.assertEqual(self.offered(), [])
        edit(True)
        self.assertEqual(self.offered(), ['Mix', 'Mic', 'Discord'])
        self.make(1)
        args = self.commands[-1]
        self.assertEqual(Path(args[1]).name, f'{self.video_id}-cropped.mp4')
        # Its mix comes first in the file.
        self.assertIn('0:a:2', args)

    def test_a_password_and_only_links_hold_for_the_copies(self):
        self.tick([2])
        name = self.make(2)
        self.owner.put(f'/api/video/{self.video_id}/link-access', json={'access': 'links'})
        self.assertEqual(self.fetch(name), 404)
        self.assertEqual(self.ask(2).status_code, 403)
        self.assertEqual(self.fetch(name, self.owner), 200)

    def test_a_failure_is_told_and_not_tried_again_at_once(self):
        from fireshare import audio_tracks
        self.tick([2])
        tries = []
        with mock.patch.object(audio_tracks, '_run', lambda *a: tries.append(1)):
            self.ask(2)
            self.assertEqual(self.ask(2).get_json(), {'state': 'failed'})
            self.assertEqual(len(tries), 1)
            failed = next((self.processed / 'audio-tracks').glob('*/*.failed'))
            os.utime(failed, (time.time() - 90, time.time() - 90))
            self.ask(2)
            self.assertEqual(len(tries), 2)

    def test_one_under_way_is_waited_for_and_an_abandoned_one_begun_again(self):
        self.tick([2])
        name = self.make(2)
        path = self.processed / 'audio-tracks' / self.video_id / name
        path.unlink()
        beat = path.with_suffix('.making')
        beat.touch()
        self.ask(2)
        self.assertEqual(len(self.commands), 1)
        os.utime(beat, (time.time() - 90, time.time() - 90))
        self.ask(2)
        self.assertEqual(len(self.commands), 2)
        self.assertTrue(path.exists())

    def test_the_ones_watched_longest_ago_make_room(self):
        from fireshare import audio_tracks
        self.tick([1, 2])
        old = self.put('audio-tracks', 'other', 'source-1-aaaaaaaaaaaa.mp4', data=b'x' * 1000)
        older = self.put('audio-tracks', 'other', 'source-2-aaaaaaaaaaaa.mp4', data=b'x' * 1000)
        busy = self.put('audio-tracks', 'other', 'source-3-aaaaaaaaaaaa.mp4', data=b'x' * 1000)
        os.utime(old, (time.time() - 5000, time.time() - 5000))
        os.utime(older, (time.time() - 9000, time.time() - 9000))
        with mock.patch.object(audio_tracks, 'limit_bytes', lambda: 3100):
            self.make(2)
            self.assertEqual((older.exists(), old.exists(), busy.exists()), (False, True, True))
            self.make(1)
            self.assertEqual((old.exists(), busy.exists()), (False, True))

    def test_deleting_the_video_deletes_its_copies(self):
        self.tick([2])
        self.make(2)
        self.owner.delete(f'/api/video/delete/{self.video_id}')
        self.owner.post('/api/trash/delete', json={'video_ids': [self.video_id]})
        self.assertEqual(self.visitor.get(f'/api/video/details/{self.video_id}').status_code, 404)
        from fireshare import audio_tracks
        audio_tracks.remove_video(self.processed, self.video_id)
        self.assertFalse((self.processed / 'audio-tracks' / self.video_id).exists())
