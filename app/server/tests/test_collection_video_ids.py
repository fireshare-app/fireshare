"""Tests that a collection never gives a viewer a video's own id.

That id opens the video at /w/ for anyone, so a viewer let into a collection
could pass a private video on outside it. A collection names each video by its
link's id instead, and serves everything (files, posters, live streams, views,
watch records, the video's password) by that.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import json
import os
import socket
from pathlib import Path
from unittest import mock

from apptest import AppTestCase


class CollectionVideoIdsTest(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import db, permissions as P
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            # Manages collections, but can't see private media or edit anyone's videos.
            db.session.add(User(username='curator', admin=False,
                                password=generate_password_hash('secret', method='pbkdf2:sha256'),
                                permissions=P.serialize_permissions([P.MANAGE_COLLECTIONS])))
            db.session.commit()
        self.curator = self.app.test_client()
        response = self.curator.post('/api/login', json={'username': 'curator', 'password': 'secret'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.visitor = self.app.test_client()
        self.login()
        self.processed = Path(self.tmp, 'processed')
        self.posters = {}

    # -- helpers ---------------------------------------------------------------

    def video(self, private=True, content=None, height=1080, password=None):
        """A video with its file where the server plays it from; returns its id."""
        content = content if content is not None else os.urandom(4096)
        name = f'{os.urandom(4).hex()}.mp4'
        video_id = self.add_video(content, path=name, private=private, duration=30)
        from fireshare import db
        from fireshare.models import VideoInfo
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=video_id).first()
            info.width, info.height = height * 16 // 9, height
            if password:
                info.password_hash = generate_password_hash(password, method='pbkdf2:sha256')
            db.session.commit()
        links = self.processed / 'video_links'
        links.mkdir(parents=True, exist_ok=True)
        (links / f'{video_id}.mp4').write_bytes(content)
        derived = self.processed / 'derived' / video_id
        derived.mkdir(parents=True, exist_ok=True)
        self.posters[video_id] = os.urandom(64)
        (derived / 'poster.jpg').write_bytes(self.posters[video_id])
        return video_id

    def collection(self, access, video_ids=(), **settings):
        response = self.client.post('/api/collections', json={'title': 'Series', 'access': access, **settings})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        uuid = response.get_json()['collection']['uuid']
        if video_ids:
            response = self.client.post(f'/api/collections/{uuid}/videos', json={'video_ids': list(video_ids)})
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return uuid

    def link_ids(self, uuid):
        """{video id: link id} for the collection, as the admin is told them."""
        body = self.client.get(f'/api/collections/{uuid}').get_json()
        return {v['video_id']: v['id'] for v in body['videos']}

    def production(self):
        """Behind nginx, as the container runs, for the rest of the test."""
        self.app.config['ENVIRONMENT'] = 'production'
        self.addCleanup(self.app.config.__setitem__, 'ENVIRONMENT', 'test')

    def nginx_auth(self, client, uuid, link, quality='cropped'):
        """What nginx is told when it asks whether to serve
        /_content/collection/<uuid>/<link>/<quality> to this client."""
        return client.get('/api/collections/nginx-auth', headers={
            'X-Fireshare-Collection': uuid, 'X-Fireshare-Link': link, 'X-Fireshare-Quality': quality})

    def set_info(self, video_id, **fields):
        from fireshare import db
        from fireshare.models import VideoInfo
        with self.app.app_context():
            info = VideoInfo.query.filter_by(video_id=video_id).first()
            for key, value in fields.items():
                setattr(info, key, value)
            db.session.commit()

    def session_of(self, client):
        """The client's Flask session, which is signed, not encrypted: the browser can read it."""
        cookie = client.get_cookie(self.app.config.get('SESSION_COOKIE_NAME', 'session'))
        return self.app.session_interface.get_signing_serializer(self.app).loads(cookie.value)

    def assert_no_id(self, response, *video_ids):
        """Nothing in the response, body or headers, names any of these videos."""
        body = response.get_data()
        headers = '\n'.join(f'{k}: {v}' for k, v in response.headers.items())
        for video_id in video_ids:
            self.assertNotIn(video_id.encode(), body)
            self.assertNotIn(video_id, headers)

    # -- what the page is told -------------------------------------------------

    def test_a_viewer_is_never_told_a_private_videos_id(self):
        from fireshare.api import collection as collection_api
        private = self.video(private=True)
        public = self.video(private=False)
        uuid = self.collection('public', [private, public])

        for client in (self.visitor, self.curator):
            response = client.get(f'/api/collections/{uuid}')
            self.assertEqual(response.status_code, 200)
            self.assert_no_id(response, private)
            videos = response.get_json()['videos']
            self.assertEqual(len(videos), 2)
            for video in videos:
                self.assertNotIn('path', video)
                self.assertRegex(video['id'], r'^[0-9a-f]{32}$')
            # A public video is in the library for anyone who may browse it, so its
            # own id is given, for the links to its page.
            self.assertEqual(sorted(v.get('video_id') or '' for v in videos), ['', public])
            self.assert_no_id(client.get('/api/collections'), private, public)

        # Where browsing takes an account, a visitor without one is told neither.
        with mock.patch.object(collection_api, 'browse_requires_login', return_value=True):
            self.assert_no_id(self.visitor.get(f'/api/collections/{uuid}'), private, public)
            response = self.curator.get(f'/api/collections/{uuid}')
            self.assert_no_id(response, private)
            self.assertIn(public, [v.get('video_id') for v in response.get_json()['videos']])

        # The admin, who sees every video in the library, gets the ids for the
        # links to their own pages, and each link's id is not the video's.
        ids = self.link_ids(uuid)
        self.assertEqual(set(ids), {private, public})
        self.assertTrue(set(ids.values()).isdisjoint(ids))

    def test_one_video_in_two_collections_has_two_ids(self):
        video_id = self.video()
        first = self.collection('public', [video_id])
        second = self.collection('public', [video_id])
        self.assertNotEqual(self.link_ids(first)[video_id], self.link_ids(second)[video_id])

    def test_a_locked_collection_and_its_card_name_no_video(self):
        video_id = self.video()
        uuid = self.collection('password', [video_id], password='hunter2')
        response = self.visitor.get(f'/api/collections/{uuid}')
        self.assertEqual(response.status_code, 401)
        self.assert_no_id(response, video_id)
        card = self.visitor.get('/api/collections')
        self.assert_no_id(card, video_id)
        thumb_url = [c for c in card.get_json() if c['uuid'] == uuid][0]['thumbnail_url']
        thumb = self.visitor.get(thumb_url)
        self.assertEqual(thumb.status_code, 200)
        self.assert_no_id(thumb, video_id)
        # Asked again with its ETag, it hasn't changed.
        again = self.visitor.get(thumb_url, headers={'If-None-Match': thumb.headers['ETag']})
        self.assertEqual(again.status_code, 304)
        self.assertEqual(again.data, b'')

    def test_making_it_public_names_refused_videos_by_their_link(self):
        private = self.video(private=True)
        uuid = self.collection('users', [private])
        response = self.curator.put(f'/api/collections/{uuid}', json={'access': 'public'})
        self.assertEqual(response.status_code, 403)
        self.assert_no_id(response, private)
        self.assertEqual(response.get_json()['refused'], [self.link_ids(uuid)[private]])

    # -- serving by the link's id ---------------------------------------------

    def test_the_file_plays_by_the_links_id(self):
        content = os.urandom(5000)
        video_id = self.video(content=content)
        uuid = self.collection('public', [video_id])
        link = self.link_ids(uuid)[video_id]
        base = f'/api/collections/{uuid}/videos/{link}'

        response = self.visitor.get(f'{base}/media')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, content)
        self.assert_no_id(response, video_id)

        response = self.visitor.get(f'{base}/media?quality=720p', headers={'Range': 'bytes=100-199'})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.data, content[100:200])
        self.assert_no_id(response, video_id)

        response = self.visitor.get(f'{base}/poster')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, self.posters[video_id])
        self.assert_no_id(response, video_id)

    def test_behind_nginx_it_asks_and_then_serves_the_file(self):
        video_id = self.video()
        uuid = self.collection('public', [video_id])
        link = self.link_ids(uuid)[video_id]
        # Outside production nobody may ask: the answer names the file.
        self.assertEqual(self.nginx_auth(self.visitor, uuid, link).status_code, 404)

        self.production()
        response = self.visitor.get(f'/api/collections/{uuid}/videos/{link}/media?quality=720p')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].endswith(f'/_content/collection/{uuid}/{link}/720p'))

        # nginx keeps these headers for itself and sends the file; the browser never sees them.
        response = self.nginx_auth(self.visitor, uuid, link)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['X-Collection-File'], f'video_links/{video_id}.mp4')
        response = self.nginx_auth(self.visitor, uuid, link, quality='../../etc/passwd')
        self.assertEqual(response.headers['X-Collection-File'], f'video_links/{video_id}.mp4')

        (self.processed / 'derived' / video_id / f'{video_id}-720p.mp4').write_bytes(b'720p')
        self.set_info(video_id, has_720p=True)
        self.assertEqual(self.nginx_auth(self.visitor, uuid, link, '720p').headers['X-Collection-File'],
                         f'derived/{video_id}/{video_id}-720p.mp4')

        # A link that isn't in this collection, or a video's own id, is let through
        # to nginx's 404 with no file named.
        other = self.collection('public', [self.video()])
        for collection, name in ((other, link), (uuid, video_id), (uuid, 'nope')):
            response = self.nginx_auth(self.visitor, collection, name)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('X-Collection-File', response.headers)
            self.assertNotIn('X-Collection-Remote', response.headers)

        # A collection the visitor may not open is refused.
        locked = self.collection('password', [video_id], password='hunter2')
        locked_link = self.link_ids(locked)[video_id]
        self.assertEqual(self.nginx_auth(self.visitor, locked, locked_link).status_code, 403)
        self.assertEqual(self.nginx_auth(self.client, locked, locked_link).status_code, 200)

    def test_a_link_only_works_in_its_own_collection(self):
        video_id = self.video()
        mine = self.collection('public', [video_id])
        other = self.collection('public', [self.video()])
        link = self.link_ids(mine)[video_id]
        self.assertEqual(self.visitor.get(f'/api/collections/{other}/videos/{link}/media').status_code, 404)
        # Nor does the video's own id stand in for one.
        self.assertEqual(self.visitor.get(f'/api/collections/{mine}/videos/{video_id}/media').status_code, 404)

    def test_the_collections_own_access_applies(self):
        video_id = self.video()
        uuid = self.collection('password', [video_id], password='hunter2')
        media = f'/api/collections/{uuid}/videos/{self.link_ids(uuid)[video_id]}/media'
        self.assertEqual(self.visitor.get(media).status_code, 403)
        response = self.visitor.post(f'/api/collections/{uuid}/unlock', json={'password': 'hunter2'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.visitor.get(media).status_code, 200)

        members = self.collection('users', [video_id], audience='specific', member_ids=[])
        media = f'/api/collections/{members}/videos/{self.link_ids(members)[video_id]}/media'
        self.assertEqual(self.visitor.get(media).status_code, 403)
        self.assertEqual(self.client.get(media).status_code, 200)

    def test_a_withheld_video_isnt_served_to_visitors(self):
        video_id = self.video(private=False)
        uuid = self.collection('public', [video_id])
        link = self.link_ids(uuid)[video_id]
        response = self.client.put(f'/api/video/details/{video_id}', json={'private': True})
        self.assertLess(response.status_code, 300, response.get_data(as_text=True))
        self.assertEqual(self.visitor.get(f'/api/collections/{uuid}/videos/{link}/media').status_code, 404)
        self.assertEqual(self.client.get(f'/api/collections/{uuid}/videos/{link}/media').status_code, 200)

    def test_the_videos_password_unlocks_by_the_link_and_keeps_its_id_out_of_the_cookie(self):
        video_id = self.video(password='letmein')
        uuid = self.collection('public', [video_id])
        link = self.link_ids(uuid)[video_id]
        base = f'/api/collections/{uuid}/videos/{link}'

        video = self.visitor.get(f'/api/collections/{uuid}').get_json()['videos'][0]
        self.assertTrue(video['info']['has_password'])
        self.assertFalse(video['info']['session_unlocked'])
        self.assertEqual(self.visitor.get(f'{base}/media').status_code, 403)
        # The poster still shows, behind the lock, as on the video's own page.
        self.assertEqual(self.visitor.get(f'{base}/poster').status_code, 200)

        self.assertEqual(self.visitor.post(f'{base}/unlock', json={'password': 'nope'}).status_code, 403)
        response = self.visitor.post(f'{base}/unlock', json={'password': 'letmein'})
        self.assertEqual(response.status_code, 200)
        self.assert_no_id(response, video_id)
        self.assertEqual(self.visitor.get(f'{base}/media').status_code, 200)
        video = self.visitor.get(f'/api/collections/{uuid}').get_json()['videos'][0]
        self.assertTrue(video['info']['session_unlocked'])

        session = self.session_of(self.visitor)
        self.assertNotIn(video_id, json.dumps(session))
        self.assertIn(link, json.dumps(session))

        # nginx's check honours it too.
        self.production()
        self.assertEqual(self.nginx_auth(self.app.test_client(), uuid, link).status_code, 403)
        self.assertEqual(self.nginx_auth(self.visitor, uuid, link).status_code, 200)

    def test_unlocks_dont_match_links_up_and_are_capped(self):
        from fireshare.api.collection import LINK_UNLOCKS_KEPT
        video_id = self.video(password='letmein')
        first, second = self.collection('public', [video_id]), self.collection('public', [video_id])
        for uuid in (first, second):
            link = self.link_ids(uuid)[video_id]
            response = self.visitor.post(f'/api/collections/{uuid}/videos/{link}/unlock', json={'password': 'letmein'})
            self.assertEqual(response.status_code, 200)
        # One video, but nothing in the cookie says the two links are the same one.
        entries = self.session_of(self.visitor)['unlocked_collection_videos']
        self.assertEqual(len({entry['fp'] for entry in entries.values()}), 2)

        many = [self.video(password='letmein') for _ in range(LINK_UNLOCKS_KEPT + 2)]
        uuid = self.collection('public', many)
        ids = self.link_ids(uuid)
        for video in many:
            self.visitor.post(f'/api/collections/{uuid}/videos/{ids[video]}/unlock', json={'password': 'letmein'})
        entries = self.session_of(self.visitor)['unlocked_collection_videos']
        self.assertEqual(len(entries), LINK_UNLOCKS_KEPT)
        self.assertIn(ids[many[-1]], entries)
        self.assertNotIn(ids[many[0]], entries)

    def test_views_and_watch_records_go_to_the_video(self):
        video_id = self.video()
        uuid = self.collection('public', [video_id])
        base = f'/api/collections/{uuid}/videos/{self.link_ids(uuid)[video_id]}'

        self.assertEqual(self.visitor.post(f'{base}/view').status_code, 200)
        self.assertEqual(self.client.get(f'/api/video/{video_id}/views').get_data(as_text=True), '1')

        self.assertEqual(self.visitor.post(f'{base}/watch', json={'watched': True}).status_code, 401)
        response = self.client.post(f'{base}/watch', json={'position': 12, 'duration': 30})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assert_no_id(response, video_id)
        self.assertEqual(response.get_json()['position'], 12)
        # The same record the video's own page keeps.
        own = self.client.post(f'/api/video/{video_id}/watch', json={'watched': True}).get_json()
        self.assertTrue(own['watched'])
        video = self.client.get(f'/api/collections/{uuid}').get_json()['videos'][0]
        self.assertTrue(video['watch']['watched'])

    def test_arranging_and_removing_go_by_link(self):
        first, second = self.video(), self.video()
        uuid = self.collection('public', [first, second])
        ids = self.link_ids(uuid)
        response = self.curator.put(f'/api/collections/{uuid}/order', json={'ids': [ids[second], ids[first]]})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual([v['id'] for v in response.get_json()['videos']], [ids[second], ids[first]])
        self.assert_no_id(response, first, second)

        # The older form, by the videos' own ids, works only for videos whose ids
        # the caller is told: here the admin, not the curator.
        order = f'/api/collections/{uuid}/order'
        response = self.curator.put(order, json={'video_ids': [first, second]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([v['id'] for v in response.get_json()['videos']], [ids[second], ids[first]])
        response = self.client.put(order, json={'video_ids': [first, second]})
        self.assertEqual([v['id'] for v in response.get_json()['videos']], [ids[first], ids[second]])

        self.assertEqual(self.curator.delete(f'/api/collections/{uuid}/videos/{first}').status_code, 404)
        self.assertEqual(self.curator.delete(f'/api/collections/{uuid}/videos/{ids[first]}').status_code, 204)
        self.assertEqual(list(self.link_ids(uuid)), [second])
        self.assertEqual(self.client.delete(f'/api/collections/{uuid}/videos/{second}').status_code, 204)
        self.assertEqual(self.link_ids(uuid), {})

    # -- live streams ------------------------------------------------------------

    def test_live_streams_go_by_the_link(self):
        from fireshare import live_transcode
        video_id = self.video(height=1080)
        uuid = self.collection('public', [video_id])
        base = f'/api/collections/{uuid}/videos/{self.link_ids(uuid)[video_id]}/live'
        segment = Path(self.tmp, 'segment.ts')
        segment.write_bytes(b'segment')
        with mock.patch.object(live_transcode, 'mode', return_value='cpu'), \
                mock.patch.object(live_transcode, 'video_heights', return_value=[720]), \
                mock.patch.object(live_transcode, 'segment', return_value=segment) as made:
            response = self.visitor.get(f'{base}/720p.m3u8?s=viewer1')
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            self.assert_no_id(response, video_id)
            # Relative, so the player stays under the collection's route.
            media = [line for line in response.get_data(as_text=True).splitlines() if line.endswith('s=viewer1')][0]
            self.assertTrue(media.startswith('720p/'), media)

            response = self.visitor.get(f'{base}/{media}')
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            self.assert_no_id(response, video_id)
            first = [line for line in response.get_data(as_text=True).splitlines() if line.endswith('.ts?s=viewer1')][0]

            rendition = media.split('/')[1]
            response = self.visitor.get(f'{base}/720p/{rendition}/{first}')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, b'segment')
            self.assert_no_id(response, video_id)
            self.assertEqual(made.call_args[0][0].video_id, video_id)


class CollectionVideoFromBucketTest(AppTestCase):
    """A file that is only in the S3 bucket is never redirected to: a redirect
    would give the browser a URL naming the object's key, which holds the video's
    id. Behind nginx, nginx fetches it; without, the server streams it."""

    env = {'S3_BUCKET': 'bucket'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self.login()
        self.objects = {}
        self.bodies = []
        self.s3 = mock.Mock()
        self.s3.get_object.side_effect = self.get_object
        self._patch(mock.patch.object(remote_storage, '_client', return_value=self.s3))

    def get_object(self, Bucket, Key, Range):
        start, end = (int(x) for x in Range.split('=')[1].split('-'))
        body = mock.Mock()
        body.iter_chunks.return_value = iter([self.objects[Key][start:end + 1]])
        self.bodies.append(body)
        return {'Body': body}

    def in_bucket(self, video_id, name, content):
        self.add_remote_object('video', video_id, name, size=len(content))
        self.objects[f'video/{video_id}/{name}'] = content

    def collection_of(self, video_id):
        response = self.client.post('/api/collections', json={'title': 'Series', 'access': 'public'})
        uuid = response.get_json()['collection']['uuid']
        self.client.post(f'/api/collections/{uuid}/videos', json={'video_ids': [video_id]})
        link = self.client.get(f'/api/collections/{uuid}').get_json()['videos'][0]['id']
        return uuid, link

    def test_it_streams_without_a_redirect(self):
        content = os.urandom(3000)
        video_id = self.add_video(content, path='remote.mp4', private=True, duration=30)
        (self.videos / 'remote.mp4').unlink()
        self.in_bucket(video_id, 'original', content)
        uuid, link = self.collection_of(video_id)

        visitor = self.app.test_client()
        response = visitor.get(f'/api/collections/{uuid}/videos/{link}/media', headers={'Range': 'bytes=10-109'})
        self.assertEqual(response.status_code, 206)
        self.assertNotIn('Location', response.headers)
        self.assertEqual(response.headers['Content-Range'], f'bytes 10-109/{len(content)}')
        self.assertEqual(response.headers['Content-Length'], '100')
        self.assertEqual(response.get_data(), content[10:110])
        self.assertNotIn(video_id, '\n'.join(f'{k}: {v}' for k, v in response.headers.items()))

        response = visitor.get(f'/api/collections/{uuid}/videos/{link}/media')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), content)
        # The connection to the bucket is closed with the response.
        response.close()
        self.bodies[-1].close.assert_called_once()

        # Several ranges at once get the whole file.
        response = visitor.get(f'/api/collections/{uuid}/videos/{link}/media', headers={'Range': 'bytes=0-9,20-29'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), content)

        # A HEAD gets the headers without the bucket being asked for the bytes.
        asked = self.s3.get_object.call_count
        response = visitor.head(f'/api/collections/{uuid}/videos/{link}/media', headers={'Range': 'bytes=10-109'})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers['Content-Length'], '100')
        self.assertEqual(self.s3.get_object.call_count, asked)

    def test_behind_nginx_nginx_fetches_it(self):
        content = os.urandom(3000)
        video_id = self.add_video(content, path='remote.mp4', private=True, duration=30)
        (self.videos / 'remote.mp4').unlink()
        self.in_bucket(video_id, 'original', content)
        uuid, link = self.collection_of(video_id)
        self.s3.generate_presigned_url.return_value = (
            f'https://bucket.s3.example.com:8443/video/{video_id}/original?X-Amz-Signature=abc')

        self.app.config['ENVIRONMENT'] = 'production'
        self.addCleanup(self.app.config.__setitem__, 'ENVIRONMENT', 'test')
        found = [(socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('2001:db8::1', 8443, 0, 0)),
                 (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.7', 8443))]
        with mock.patch('socket.getaddrinfo', return_value=found) as lookup:
            response = self.app.test_client().get('/api/collections/nginx-auth', headers={
                'X-Fireshare-Collection': uuid, 'X-Fireshare-Link': link, 'X-Fireshare-Quality': 'cropped'})
        self.assertEqual(response.status_code, 200)
        lookup.assert_called_once()
        self.assertEqual(lookup.call_args[0][:2], ('bucket.s3.example.com', 8443))
        # By address, IPv4 first, with the Host the link was signed for and the
        # name its certificate is checked against.
        self.assertEqual(response.headers['X-Collection-Remote'],
                         f'https://192.0.2.7:8443/video/{video_id}/original?X-Amz-Signature=abc')
        self.assertEqual(response.headers['X-Collection-Remote-Host'], 'bucket.s3.example.com:8443')
        self.assertEqual(response.headers['X-Collection-Remote-Name'], 'bucket.s3.example.com')
        self.assertNotIn('X-Collection-File', response.headers)
        self.s3.get_object.assert_not_called()

        # A name that doesn't resolve leaves nginx nothing to fetch: its 404.
        with mock.patch('socket.getaddrinfo', side_effect=socket.gaierror('no such host')):
            response = self.app.test_client().get('/api/collections/nginx-auth', headers={
                'X-Fireshare-Collection': uuid, 'X-Fireshare-Link': link, 'X-Fireshare-Quality': 'cropped'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('X-Collection-Remote', response.headers)

    def test_an_mkv_plays_its_crop_from_the_bucket_never_the_uncut_file(self):
        from fireshare import db
        from fireshare.models import VideoInfo
        video_id = self.add_video(os.urandom(2000), path='clip.mkv', private=False, duration=30)
        # The MP4 made from the .mkv, which plays in its place, stays on local disk.
        links = Path(self.tmp, 'processed', 'video_links')
        links.mkdir(parents=True, exist_ok=True)
        uncut = os.urandom(1500)
        (links / f'{video_id}-1.mp4').write_bytes(uncut)
        cropped = os.urandom(800)
        self.in_bucket(video_id, f'{video_id}-cropped.mp4', cropped)
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=video_id).first().has_crop = True
            db.session.commit()
        uuid, link = self.collection_of(video_id)
        media = f'/api/collections/{uuid}/videos/{link}/media'

        visitor = self.app.test_client()
        for quality in ('cropped', '720p'):
            response = visitor.get(f'{media}?quality={quality}')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_data(), cropped)

        # Uncropped, with the .mkv itself in the bucket: the local MP4 plays, not the .mkv.
        with self.app.app_context():
            VideoInfo.query.filter_by(video_id=video_id).first().has_crop = False
            db.session.commit()
        (self.videos / 'clip.mkv').unlink()
        self.in_bucket(video_id, 'original', b'matroska')
        response = visitor.get(media)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), uncut)
