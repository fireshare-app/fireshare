"""Tests for the one answer to "may this visitor watch this video?" (access.may_watch):
every address that hands out a video's files gives the same one, for each kind of
visitor, with and without a password, and for a video in the trash.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from pathlib import Path

from apptest import AppTestCase
from werkzeug.security import generate_password_hash

REFUSED = {401, 403, 404}


class WatchAccessTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db
        from fireshare.models import VideoInfo
        self.open_id = self.add_video(b'open', 'a/open.mp4')
        self.locked_id = self.add_video(b'locked', 'a/locked.mp4')
        self.trashed_id = self.add_video(b'trashed', 'a/trashed.mp4')
        links = Path(self.tmp, 'processed', 'video_links')
        links.mkdir(parents=True, exist_ok=True)
        for video_id in (self.open_id, self.locked_id, self.trashed_id):
            (links / f'{video_id}.mp4').write_bytes(b'video')
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=self.locked_id).update(
                {'password_hash': generate_password_hash('open sesame', method='pbkdf2:sha256')})
            db.session.commit()
        owner = self.app.test_client()
        owner.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.assertEqual(owner.delete(f'/api/video/delete/{self.trashed_id}').status_code, 200)
        self.owner, self.visitor = owner, self.app.test_client()

    def answers(self, client, video_id):
        """Whether each address lets this visitor at the video's files."""
        def nginx(uri=None, header=None):
            headers = {'X-Original-URI': uri} if uri else {}
            if header:
                headers['X-Fireshare-Video-Id'] = header
            return client.get('/api/video/nginx-auth', headers=headers).status_code
        return {
            'nginx header': nginx(header=video_id),
            'nginx video': nginx(uri=f'/_content/video/{video_id}.mp4'),
            'nginx encoded': nginx(uri=f'/_content/vide%6F/{video_id}.mp4'),
            'nginx transcode': nginx(uri=f'/_content/derived/{video_id}/{video_id}-720p.mp4'),
            'nginx web copy': nginx(uri=f'/_content/video/{video_id}-1.mp4'),
            'api': client.get(f'/api/video?id={video_id}').status_code,
        }

    def assert_open(self, client, video_id):
        refused = {k: v for k, v in self.answers(client, video_id).items() if v in (401, 403)}
        self.assertEqual(refused, {})

    def assert_closed(self, client, video_id):
        let_in = {k: v for k, v in self.answers(client, video_id).items() if v not in REFUSED}
        self.assertEqual(let_in, {})
        for url in (f'/api/video/{video_id}/live/720p.m3u8', f'/api/video/{video_id}/live/720p/abc/0.ts'):
            self.assertIn(client.get(url).status_code, REFUSED, url)

    def test_a_video_without_a_password_is_open_to_all(self):
        self.assert_open(self.visitor, self.open_id)
        self.assert_open(self.owner, self.open_id)

    def test_a_password_closes_every_address_until_it_is_entered(self):
        self.assert_closed(self.visitor, self.locked_id)
        self.assert_open(self.owner, self.locked_id)
        self.assertEqual(self.visitor.post(f'/api/video/{self.locked_id}/unlock', json={'password': 'no'}).status_code, 403)
        self.assert_closed(self.visitor, self.locked_id)
        self.assertEqual(self.visitor.post(f'/api/video/{self.locked_id}/unlock',
                                           json={'password': 'open sesame'}).status_code, 200)
        self.assert_open(self.visitor, self.locked_id)

    def test_an_unlock_runs_out_after_an_hour(self):
        from unittest import mock
        from fireshare import access
        self.visitor.post(f'/api/video/{self.locked_id}/unlock', json={'password': 'open sesame'})
        later = access.time.time() + access.UNLOCK_SECONDS + 1
        with mock.patch.object(access.time, 'time', return_value=later):
            self.assert_closed(self.visitor, self.locked_id)

    def test_one_in_the_trash_is_closed_to_everyone(self):
        self.assert_closed(self.visitor, self.trashed_id)
        self.assert_closed(self.owner, self.trashed_id)

    def test_an_id_in_another_case_is_refused(self):
        # A mount that ignores case opens the video's file by it (GHSA-5jx5-r2q5-fp3h).
        from fireshare import db
        from fireshare.models import VideoInfo
        links_only = self.add_video(b'links only', 'a/links.mp4')
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=links_only).update({'private': True, 'link_access': 'links'})
            db.session.commit()
        for video_id in (self.locked_id, links_only, self.trashed_id):
            mixed = next(video_id.replace(c, c.upper(), 1) for c in video_id if c.isalpha())
            for other in (video_id.upper(), mixed):
                self.assertNotEqual(other, video_id)
                self.assertEqual({k: v for k, v in self.answers(self.visitor, other).items() if v != 403}, {})

    def test_an_id_that_is_no_video_is_let_through_for_images(self):
        # nginx asks this for everything under derived/, and images keep files there.
        self.assertEqual(self.visitor.get('/api/video/nginx-auth', headers={
            'X-Original-URI': '/_content/derived/' + 'f' * 32 + '/thumbnail.webp'}).status_code, 200)
