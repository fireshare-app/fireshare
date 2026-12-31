"""Quick Share (quick_share.py, api/quick_share.py): uploading without an account, its
limits, the links, and what only administrators may do.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
import re
import shutil
import subprocess
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from apptest import AppTestCase
from fireshare import quick_share

GB = 1024 ** 3


def png(size=(40, 30), fmt='PNG', **save):
    from PIL import Image
    out = io.BytesIO()
    Image.new('RGB', size, (200, 30, 30)).save(out, fmt, **save)
    return out.getvalue()


class QuickShareCase(AppTestCase):
    def setUp(self):
        super().setUp()
        from fireshare import util
        # The real check of what a file is, which other tests stub.
        self._patch(mock.patch.object(util, 'get_media_info', self._real_get_media_info))
        self.admin = self.app.test_client()
        self.admin.post('/api/login', json={'username': 'owner', 'password': 'secret'})
        self.visitor = self.app.test_client()
        self.root = Path(self.tmp, 'processed', 'quick_share')
        self.set(enabled=True)

    def set(self, section='quick_share', **values):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config.setdefault(section, {}).update(values)
        path.write_text(json.dumps(config))
        os.utime(path, (time.time(), time.time() + self.id().__hash__() % 7 + len(values)))

    def begin(self, name='clip.png', size=100, client=None, ip='198.51.100.1'):
        return (client or self.visitor).post('/api/quick', json={'name': name, 'size': size},
                                             environ_base={'REMOTE_ADDR': ip})

    def upload(self, content=None, name='clip.png', client=None, part=None, **kw):
        content = png() if content is None else content
        client = client or self.visitor
        began = self.begin(name, len(content), client, **kw)
        self.assertEqual(began.status_code, 201, began.get_data(as_text=True))
        share = began.get_json()
        headers = {'X-Quick-Share-Key': share['key']}
        part = part or len(content)
        for offset in range(0, len(content), part):
            sent = client.put(f"/api/quick/{share['code']}/data?offset={offset}", data=content[offset:offset + part], headers=headers)
            self.assertEqual(sent.status_code, 200, sent.get_data(as_text=True))
        done = client.post(f"/api/quick/{share['code']}/finish", headers=headers)
        return done, share

    def shared(self, *args, **kw):
        done, share = self.upload(*args, **kw)
        self.assertEqual(done.status_code, 200, done.get_data(as_text=True))
        return {**share, **done.get_json()}

    def row(self, code, **values):
        from fireshare import db
        from fireshare.models import QuickShare
        with self.app.app_context():
            if values:
                QuickShare.query.filter_by(code=code).update(values)
                db.session.commit()
            row = QuickShare.query.filter_by(code=code).first()
            if row:
                db.session.expunge(row)
            return row

    def sweep(self):
        from fireshare import quick_share
        with self.app.app_context():
            return quick_share.sweep()


class UploadTest(QuickShareCase):
    def test_an_image_in_parts(self):
        content = png((300, 200))
        share = self.shared(content, 'My shot.png', part=100)
        self.assertRegex(share['code'], r'^[A-HJ-NP-Za-km-z2-9]{6}$')
        self.assertEqual((share['status'], share['name'], share['width']), ('ready', 'My shot', 300))
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)
        self.assertEqual(self.visitor.get(share['poster']).mimetype, 'image/webp')
        page = self.visitor.get(f"/q/{share['code']}")
        self.assertIn('og:image', page.get_data(as_text=True))
        self.assertIn('noindex', page.headers['X-Robots-Tag'])
        # Nothing of it is in the library, and the arrived file isn't kept beside the finished one.
        self.assertEqual(self.admin.get('/api/images').get_json()['images'], [])
        folder = self.root / self.row(share['code']).folder
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['media.png', 'poster.webp'])

    def test_expiry_is_fourteen_days_by_default(self):
        row = self.row(self.shared()['code'])
        self.assertAlmostEqual((row.expires_at - datetime.utcnow()).total_seconds(), 14 * 86400, delta=60)
        self.set(expire_days=0)
        self.assertIsNone(self.row(self.shared()['code']).expires_at)

    def test_an_image_is_served_as_it_came(self):
        from PIL import Image
        exif = Image.Exif()
        exif[0x0112] = 6  # on its side
        content = png((80, 40), 'JPEG', exif=exif)
        share = self.shared(content, 'photo.jpeg')
        self.assertEqual(self.visitor.get(share['media']).data, content)
        self.assertEqual((share['width'], share['height']), (40, 80))
        self.assertEqual(Image.open(io.BytesIO(self.visitor.get(share['poster']).data)).size, (40, 80))

    def test_off_blocked_and_wrong_type(self):
        self.assertEqual(self.begin('page.html').get_json()['code'], 'type')
        self.assertEqual(self.begin('noextension').get_json()['code'], 'type')
        self.assertEqual(self.begin('drawing.svg').get_json()['code'], 'type')
        self.set(accept='videos')
        self.assertEqual(self.begin('a.png').status_code, 415)
        self.set(accept='both', enabled=False)
        self.assertEqual(self.begin().status_code, 403)
        self.assertEqual(self.visitor.get('/api/quick').get_json(), {'enabled': False})

    def test_an_image_too_large_to_open_is_refused(self):
        from PIL import Image
        # Few bytes, many pixels: refused before the picture is decoded, also past the size
        # where Pillow itself objects.
        for size in ((40, 30), (4000, 1)):
            with mock.patch.dict(self.app.config, {'MAX_IMAGE_PIXELS': 1199}), \
                    mock.patch.object(Image, 'MAX_IMAGE_PIXELS', 1500), \
                    mock.patch.object(Image.Image, 'transpose', side_effect=AssertionError), \
                    mock.patch('PIL.ImageFile.ImageFile.load', side_effect=AssertionError):
                done, _ = self.upload(png(size))
            self.assertEqual((done.status_code, done.get_json()['code']), (413, 'resolution'), size)
        self.assertEqual([p for p in self.root.iterdir() if p.is_dir()], [])

    def test_a_photo_on_its_side_is_measured_and_previewed_upright(self):
        from PIL import Image
        exif = Image.Exif()
        exif[0x0112] = 6
        share = self.shared(png((40, 30), 'JPEG', exif=exif), 'photo.jpg')
        self.assertEqual((share['width'], share['height']), (30, 40))
        with Image.open(io.BytesIO(self.visitor.get(share['poster']).data)) as poster:
            self.assertEqual(poster.size, (30, 40))

    def test_looking_uploads_up_takes_their_keys(self):
        mine, other = self.shared(), self.shared()
        def look_up(**body):
            return [s['code'] for s in self.visitor.post('/api/quick/lookup', json=body).get_json()]
        def named(share, key):
            return {'code': share['code'], 'key': key}
        self.assertEqual(look_up(shares=[named(mine, mine['key']), named(other, 'wrong'), named(other, None),
                                         named(other, 5), {'code': other['code']}, 'x', {'code': ['x']}]), [mine['code']])
        self.assertEqual(look_up(codes=[mine['code']]), [])
        self.assertEqual(look_up(shares='x'), [])

    def test_not_an_image_leaves_nothing(self):
        done, share = self.upload(b'<script>alert(1)</script>', 'fake.png')
        self.assertEqual((done.status_code, done.get_json()['code']), (422, 'unreadable'))
        self.assertIsNone(self.row(share['code']))
        self.assertEqual([p for p in self.root.iterdir() if p.is_dir()], [])

    def test_size(self):
        self.set(max_size_mb=1)
        self.assertEqual(self.begin(size=1024 ** 2 + 1).status_code, 413)
        for size in (0, -5, '10', None, True):
            self.assertEqual(self.begin(size=size).status_code, 400, size)
        share = self.begin(size=10).get_json()
        sent = self.visitor.put(f"/api/quick/{share['code']}/data?offset=0", data=b'x' * 11,
                                headers={'X-Quick-Share-Key': share['key']})
        self.assertEqual(sent.status_code, 413)

    def test_parts_continue_repeat_and_never_skip(self):
        share = self.begin(size=10).get_json()
        url, headers = f"/api/quick/{share['code']}", {'X-Quick-Share-Key': share['key']}
        put = lambda offset, data, h=headers: self.visitor.put(f'{url}/data?offset={offset}', data=data, headers=h)
        self.assertEqual(put(0, b'12345').get_json()['received'], 5)
        self.assertEqual(put(0, b'12345').get_json()['received'], 5)
        self.assertEqual((put(7, b'x').status_code, put(7, b'x').get_json()['received']), (409, 5))
        self.assertEqual(put(5, b'x', {}).status_code, 404)
        self.assertEqual(self.visitor.post(f'{url}/finish', headers=headers).status_code, 409)
        self.assertEqual(self.visitor.get(url).get_json()['status'], 'uploading')

    def test_hourly_limit_by_address(self):
        self.set(uploads_per_hour=2)
        first = self.begin().get_json()
        self.begin()
        refused = self.begin()
        self.assertEqual(refused.status_code, 429)
        self.assertIn(refused.get_json()['minutes'], (59, 60))
        # Deleting one doesn't give the turn back.
        self.visitor.delete(f"/api/quick/{first['code']}", headers={'X-Quick-Share-Key': first['key']})
        self.assertEqual(self.begin().status_code, 429)
        self.assertEqual(self.begin(ip='203.0.113.5').status_code, 201)
        self.assertEqual(self.begin(client=self.admin).status_code, 201)
        # An invented X-Forwarded-For changes nothing.
        spoofed = self.visitor.post('/api/quick', json={'name': 'a.png', 'size': 5}, headers={'X-Forwarded-For': '1.2.3.4'},
                                    environ_base={'REMOTE_ADDR': '198.51.100.1'})
        self.assertEqual(spoofed.status_code, 429)
        # IPv6: the whole /64 is one person.
        self.begin(ip='2001:db8:1:2::1'), self.begin(ip='2001:db8:1:2::2')
        self.assertEqual(self.begin(ip='2001:db8:1:2:ffff::3').status_code, 429)

    def test_storage(self):
        self.set(storage_gb=1000 / GB)
        self.assertEqual(self.begin(size=900).status_code, 201)
        # The first hasn't arrived, and its place is taken all the same.
        self.assertEqual(self.begin(size=900).status_code, 507)

    def test_only_the_uploader_or_an_administrator_deletes(self):
        share = self.shared()
        url = f"/api/quick/{share['code']}"
        self.assertEqual(self.visitor.delete(url).status_code, 404)
        self.assertEqual(self.visitor.delete(url, headers={'X-Quick-Share-Key': 'guess'}).status_code, 404)
        self.assertEqual(self.visitor.delete(url, headers={'X-Quick-Share-Key': share['key']}).status_code, 204)
        self.assertEqual(self.visitor.get(url).status_code, 404)
        other = self.shared()
        self.assertEqual(self.admin.delete(f"/api/quick/{other['code']}").status_code, 204)
        self.assertEqual([p for p in self.root.iterdir() if p.is_dir()], [])


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
class VideoTest(QuickShareCase):
    def video(self, seconds=2, name='v.mp4', *extra):
        out = Path(self.tmp, name)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc=size=160x90:rate=10:duration={seconds}',
                        '-f', 'lavfi', '-i', f'sine=duration={seconds}', '-pix_fmt', 'yuv420p', *extra, str(out)], check=True)
        return out.read_bytes()

    def test_only_its_index_moves(self):
        from fireshare import util
        packets = lambda path: subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-map', '0', '-c', 'copy', '-f', 'streamhash', '-'],
                                              check=True, capture_output=True).stdout
        for name in ('v.mp4', 'v.mov'):
            content = self.video(2, name)
            self.assertIs(util.moov_before_mdat(Path(self.tmp, name)), False)
            share = self.shared(content, name)
            kept = self.root / self.row(share['code']).folder / f'media{Path(name).suffix}'
            self.assertIs(util.moov_before_mdat(kept), True)
            self.assertEqual(packets(kept), packets(Path(self.tmp, name)))
            self.assertEqual(sorted(p.name for p in kept.parent.iterdir()), [kept.name, 'poster.jpg'])

    def test_a_faststart_that_fails_keeps_the_upload(self):
        from fireshare import util
        content, ran = self.video(), subprocess.run
        def run(cmd, *args, **kw):
            return subprocess.CompletedProcess(cmd, 1, b'', b'no') if '+faststart' in cmd else ran(cmd, *args, **kw)
        with mock.patch.object(util.sp, 'run', run):
            self.assertEqual(self.visitor.get(self.shared(content, 'v.mp4')['media']).data, content)

    def test_a_playlist_is_not_opened_for_it(self):
        from fireshare import util
        secret, named = Path(self.tmp, 'secret.mp4'), Path(self.tmp, 'list.mp4')
        secret.write_bytes(self.video(1))
        body = f'ffconcat version 1.0\nfile {secret}\n'.encode()
        named.write_bytes(body)
        with mock.patch.object(util, 'moov_before_mdat', return_value=False):
            self.assertFalse(util.faststart_in_place(named, formats='mov'))
        self.assertEqual(named.read_bytes(), body)

    def test_a_video_is_served_as_it_came(self):
        self._patch(mock.patch.dict(self.app.config, {'FASTSTART_UPLOADS': False}))
        content = self.video(2, 'v.mov', '-metadata', 'comment=Kept', '-c:a', 'pcm_s16le')
        share = self.shared(content, 'Ace.mov')
        self.assertEqual((share['kind'], share['width'], share['height']), ('video', 160, 90))
        self.assertAlmostEqual(share['duration'], 2, delta=.2)
        sent = self.visitor.get(share['media'])
        self.assertEqual((sent.data, sent.mimetype), (content, 'video/mp4'))
        self.assertEqual(sorted(p.name for p in (self.root / self.row(share['code']).folder).iterdir()), ['media.mov', 'poster.jpg'])
        self.assertEqual(self.visitor.get(share['poster']).mimetype, 'image/jpeg')
        self.assertIn('og:video', self.visitor.get(f"/q/{share['code']}").get_data(as_text=True))
        part = self.visitor.get(share['media'], headers={'Range': 'bytes=0-99'})
        self.assertEqual((part.status_code, len(part.data)), (206, 100))
        self.assertIn('Ace.mov', self.visitor.get(share['media'] + '?download').headers['Content-Disposition'])

    def test_webm_is_served_as_it_came(self):
        content = self.video(1, 'v.webm', '-c:v', 'libvpx', '-c:a', 'libopus')
        sent = self.visitor.get(self.shared(content, 'v.webm')['media'])
        self.assertEqual((sent.data, sent.mimetype), (content, 'video/webm'))

    def test_too_long(self):
        self.set(max_minutes=1)
        done, share = self.upload(self.video(63), 'long.mp4')
        self.assertEqual((done.status_code, done.get_json()['code']), (413, 'length'))
        self.assertIsNone(self.row(share['code']))
        # 0 is no limit.
        self.set(max_minutes=0)
        self.assertEqual(self.upload(self.video(700), 'long.mp4')[0].status_code, 200)

    def test_a_playlist_named_as_a_video(self):
        secret = Path(self.tmp, 'secret.mp4')
        secret.write_bytes(self.video(1))
        for body in (f'ffconcat version 1.0\nfile {secret}\n', f'#EXTM3U\n#EXTINF:1,\n{secret}\n#EXT-X-ENDLIST\n'):
            done, _ = self.upload(body.encode(), 'list.mp4')
            self.assertEqual(done.status_code, 422)
            from fireshare import util
            named = Path(self.tmp, 'list.mp4')
            named.write_bytes(body.encode())
            self.assertIsNone(util.get_video_duration(named, formats='mov'))
            self.assertFalse(util.create_poster(named, Path(self.tmp, 'poster.jpg'), formats='mov'))


class TitleTest(QuickShareCase):
    def rename(self, share, name, key=None):
        return self.visitor.patch(f"/api/quick/{share['code']}", json={'name': name}, headers={'X-Quick-Share-Key': key or share['key']})

    def test_while_it_uploads_and_after(self):
        content = png()
        share = self.begin(size=len(content)).get_json()
        headers = {'X-Quick-Share-Key': share['key']}
        self.assertEqual(self.rename(share, '  First\r\n try ').get_json()['name'], 'First try')
        self.visitor.put(f"/api/quick/{share['code']}/data?offset=0", data=content, headers=headers)
        done = self.visitor.post(f"/api/quick/{share['code']}/finish", headers=headers).get_json()
        self.assertEqual((done['name'], done['status']), ('First try', 'ready'))
        self.assertEqual(self.rename(share, 'x' * 400).get_json()['name'], 'x' * 150)
        self.assertEqual(self.rename(share, 'Ace').status_code, 200)
        self.assertIn('Ace.png', self.visitor.get(done['media'] + '?download').headers['Content-Disposition'])

    def test_only_by_who_uploaded_it_and_never_empty(self):
        share = self.begin().get_json()
        for sent in (self.rename(share, 'Mine', key='wrong'), self.visitor.patch(f"/api/quick/{share['code']}", json={'name': 'Mine'})):
            self.assertEqual(sent.status_code, 404)
        for name in ('', ' \n ', None):
            self.assertEqual(self.rename(share, name).status_code, 400)
        self.assertEqual(self.row(share['code']).name, 'clip')


class CardTest(QuickShareCase):
    def test_from_the_first_moment(self):
        share = self.begin('My <b>"clip".mp4').get_json()
        sent = self.visitor.get(f"/q/{share['code']}")
        page = sent.get_data(as_text=True)
        self.assertEqual(sent.status_code, 200)
        self.assertIn('<meta property="og:title" content="My &lt;b&gt;&#34;clip&#34;">', page)
        self.assertIn('still being uploaded', page)
        for tag in ('og:image', 'og:video', '<b>'):
            self.assertNotIn(tag, page)

    def test_a_finished_one(self):
        share = self.shared()
        self.row(share['code'], expires_at=datetime(2099, 1, 9))
        page = self.visitor.get(f"/q/{share['code']}").get_data(as_text=True)
        self.assertIn('<meta property="og:description" content="Image · Available until January 9, 2099">', page)
        self.assertIn(f"/q/{share['code']}/poster.webp", page)
        self.assertIn('summary_large_image', page)
        self.row(share['code'], kind='video', duration=3725.2)
        self.assertIn('Video · 1:02:05 · ', self.visitor.get(f"/q/{share['code']}").get_data(as_text=True))

    def test_the_address_in_the_browser_has_it_too(self):
        from fireshare.api import quick_share as api
        built = Path(self.tmp, 'index.html')
        built.write_text('<head><meta name="description" content="Self host" /><title>Fireshare</title></head><div id="root">')
        share = self.shared()
        with mock.patch.dict(self.app.config, {'ENVIRONMENT': 'production'}), mock.patch.object(api, 'APP_PAGE', built):
            sent = self.visitor.get(f"/quick/{share['code']}")
        page = sent.get_data(as_text=True)
        self.assertEqual(sent.headers['Content-Security-Policy'], "frame-ancestors 'self'")
        self.assertNotIn('X-Accel-Redirect', sent.headers)
        self.assertEqual((page.count('<title>'), page.count('name="description"')), (1, 1))
        self.assertIn('og:title', page)
        self.assertIn('<div id="root">', page)


class LinkTest(QuickShareCase):
    def test_expired_is_gone_at_once_and_swept(self):
        share = self.shared()
        self.row(share['code'], expires_at=datetime.utcnow() - timedelta(seconds=1))
        for url in (f"/api/quick/{share['code']}", share['media'], share['poster']):
            self.assertEqual(self.visitor.get(url).status_code, 404, url)
        self.assertEqual(self.visitor.get(f"/q/{share['code']}").status_code, 302)
        self.assertEqual(self.sweep(), 1)
        self.assertEqual([p for p in self.root.iterdir() if p.is_dir()], [])

    def test_a_deleted_file_removes_the_row(self):
        kept, share = self.shared(), self.shared()
        os.utime(self.root / '.fireshare-quick-share', (time.time() - 60,) * 2)
        shutil.rmtree(self.root / self.row(share['code']).folder)
        self.assertEqual(self.visitor.get(f"/api/quick/{share['code']}").status_code, 404)
        self.assertEqual(self.sweep(), 1)
        self.assertIsNone(self.row(share['code']))
        self.assertIsNotNone(self.row(kept['code']))

    def test_a_deleted_folder_comes_back_and_its_rows_wait_a_day(self):
        share = self.shared()
        shutil.rmtree(self.root)
        self.assertEqual(self.sweep(), 0)
        marker = self.root / '.fireshare-quick-share'
        self.assertTrue(marker.is_file())
        os.utime(marker, (time.time() - 25 * 3600,) * 2)
        self.assertEqual(self.sweep(), 1)
        self.assertIsNone(self.row(share['code']))
        self.shared()

    def test_abandoned_uploads_and_stray_folders(self):
        share = self.begin().get_json()
        self.row(share['code'], active_at=datetime.utcnow() - timedelta(hours=1))
        stray, someones = self.root / ('a' * 32), self.root / 'keep me'
        stray.mkdir(), someones.mkdir()
        os.utime(stray, (time.time() - 7200,) * 2)
        self.assertEqual(self.sweep(), 1)
        self.assertEqual((stray.exists(), someones.exists()), (False, True))

    def test_turning_it_off_keeps_links(self):
        share = self.shared()
        self.set(enabled=False)
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)

    def test_the_folder_is_not_reachable_another_way(self):
        share = self.shared()
        for name in ('upload.part', 'media.mp4', '../x', '.fireshare-quick-share'):
            self.assertEqual(self.visitor.get(f"/q/{share['code']}/{name}").status_code, 404)


class BandwidthTest(QuickShareCase):
    def test_a_day_then_again_the_next(self):
        share = self.shared()
        size = len(self.visitor.get(share['media']).data)
        self.assertEqual(self.row(share['code']).sent_today, size)
        self.set(daily_gb=size / GB)
        self.assertEqual(self.visitor.get(share['media']).status_code, 429)
        self.assertEqual(self.visitor.get(f"/api/quick/{share['code']}").get_json()['paused'], 'day')
        self.assertEqual(self.visitor.get(share['poster']).status_code, 200)
        self.row(share['code'], sent_day='2020-01-01')
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)
        self.assertEqual(self.row(share['code']).sent_today, size)

    def test_all_of_them_in_a_month(self):
        one, two = self.shared(), self.shared()
        self.visitor.get(one['media'])
        self.set(monthly_gb=1 / GB)
        self.assertEqual(self.visitor.get(f"/api/quick/{two['code']}").get_json()['paused'], 'month')

    def test_nginxs_log(self):
        from fireshare import quick_share
        share = self.shared()
        folder = self.row(share['code']).folder
        log = Path(self.tmp, 'traffic.log')
        log.write_text(f'500 /_internal/quick-share/{folder}/media.png\n25 /_internal/quick-share/{folder}/poster.webp\n'
                       f'garbage\n7 /etc/passwd\n9 /_internal/quick-share/{"0" * 32}/media.png\n')
        self.app.config['QUICK_SHARE_TRAFFIC_LOG'] = str(log)
        with self.app.app_context():
            quick_share.collect_traffic(force=True)
        self.assertEqual((self.row(share['code']).sent_total, log.read_text()), (525, ''))

    def test_production_hands_the_file_to_nginx(self):
        share = self.shared()
        self.app.config['ENVIRONMENT'] = 'production'
        sent = self.visitor.get(share['media'])
        self.assertEqual(sent.headers['X-Accel-Redirect'],
                         f"/_internal/quick-share/{self.row(share['code']).folder}/media.png")


class AdministratorTest(QuickShareCase):
    def test_nobody_else_lists_or_manages(self):
        from fireshare import db
        from fireshare.models import User
        from werkzeug.security import generate_password_hash
        share = self.shared()
        with self.app.app_context():
            db.session.add(User(username='member', admin=False, password=generate_password_hash('secret', method='pbkdf2:sha256')))
            db.session.commit()
        member = self.app.test_client()
        member.post('/api/login', json={'username': 'member', 'password': 'secret'})
        calls = [('get', ''), ('get', '/summary'), ('post', '/delete'), ('post', '/blocks'), ('delete', '/blocks'),
                 ('delete', f"/{share['code']}/reports")]
        for method, path in calls:
            for client, status in ((self.visitor, 401), (member, 403)):
                self.assertEqual(getattr(client, method)(f'/api/admin/quick-shares{path}', json={}).status_code, status, path)
        self.assertEqual(member.delete(f"/api/quick/{share['code']}").status_code, 404)
        # Nor does the public answer say who uploaded it.
        self.assertNotIn('ip', self.visitor.get(f"/api/quick/{share['code']}").get_json())

    def test_report_block_and_delete(self):
        share, other = self.shared(), self.shared(ip='203.0.113.7')
        for _ in range(2):
            self.assertEqual(self.visitor.post(f"/api/quick/{share['code']}/report", json={'reason': 'Spam'}).status_code, 204)
        listed = self.admin.get('/api/admin/quick-shares').get_json()
        mine = next(s for s in listed['shares'] if s['code'] == share['code'])
        self.assertEqual((mine['ip'], [r['reason'] for r in mine['reports']]), ('198.51.100.1', ['Spam']))
        self.assertEqual((listed['uploads_today'], listed['uploaders_today']), (2, 2))
        self.admin.delete(f"/api/admin/quick-shares/{share['code']}/reports")
        blocked = self.admin.post('/api/admin/quick-shares/blocks', json={'ip': '198.51.100.1', 'delete': True})
        self.assertEqual(blocked.get_json(), {'deleted': 1})
        self.assertEqual(self.begin().get_json()['code'], 'blocked')
        self.admin.delete('/api/admin/quick-shares/blocks', json={'ip': '198.51.100.1'})
        self.assertEqual(self.begin().status_code, 201)
        gone = self.admin.post('/api/admin/quick-shares/delete', json={'codes': [other['code'], 'nosuch']})
        self.assertEqual(gone.get_json(), {'deleted': 1})


class OnlyTest(QuickShareCase):
    def test_visitors_get_nothing_else(self):
        self.assertFalse(self.visitor.get('/api/loggedin').get_json()['browse_requires_login'])
        self.assertEqual(self.visitor.get('/api/loggedin').get_json()['front'], 'login')
        self.set('app_config', allow_public_upload=True)
        self.set(only=True)
        self.assertTrue(self.visitor.get('/api/loggedin').get_json()['browse_requires_login'])
        self.assertEqual(self.visitor.get('/api/loggedin').get_json()['front'], 'quick_share')
        for url in ('/api/videos/public', '/api/images/public', '/api/feed/rss'):
            self.assertEqual(self.visitor.get(url).status_code, 401, url)
        # The older upload form would get around every limit here.
        self.assertEqual(self.visitor.post('/api/upload/public').status_code, 401)
        self.assertEqual(self.visitor.post('/api/upload/image/public').status_code, 401)
        # Nor may it name the library's folders.
        self.set('app_config', allow_public_folder_selection=True)
        self.assertEqual(self.visitor.get('/api/upload-folders/public').status_code, 403)
        self.assertEqual(self.visitor.get('/api/upload/image-folders/public').status_code, 403)
        config = self.visitor.get('/api/config').get_json()
        self.assertEqual((config['quick_share'], config['allow_public_upload']), ({'enabled': True}, False))
        self.assertEqual(config['website'], {'access': 'accounts', 'front': 'quick_share'})
        self.assertEqual(self.begin().status_code, 201)

    def test_it_means_nothing_while_quick_share_is_off(self):
        self.set(only=True, enabled=False)
        self.assertFalse(self.visitor.get('/api/loggedin').get_json()['browse_requires_login'])
        self.assertEqual(self.visitor.get('/api/loggedin').get_json()['front'], 'login')


class PartInFlightTest(QuickShareCase):
    def test_nothing_is_written_once_it_was_checked(self):
        content = png()
        share = self.begin(size=len(content)).get_json()
        headers = {'X-Quick-Share-Key': share['key']}
        data, finish = f"/api/quick/{share['code']}/data?offset=0", f"/api/quick/{share['code']}/finish"
        self.assertEqual(self.visitor.put(data, data=content, headers=headers).status_code, 200)
        test, client = self, self.app.test_client()

        class Slow(io.BytesIO):
            def read(self, *args):
                # Someone finishes the upload while this part is still coming in.
                if not self.tell():
                    test.assertEqual(client.post(finish, headers=headers).status_code, 409)
                return super().read(*args)

        with self.app.app_context():
            from fireshare.models import QuickShare
            row = QuickShare.query.filter_by(code=share['code']).one()
            self.assertEqual(quick_share.write_part(row, 0, Slow(content)), len(content))
        self.assertEqual(self.visitor.post(finish, headers=headers).status_code, 200)
        self.assertEqual(self.visitor.put(data, data=content, headers=headers).status_code, 409)


class EmbedTest(QuickShareCase):
    def policy(self, path='/quick/embed'):
        with mock.patch.dict(self.app.config, {'ENVIRONMENT': 'production'}):
            sent = self.visitor.get(path)
        self.assertEqual(sent.headers['X-Accel-Redirect'], '/_internal/quick-page')
        return sent.headers['Content-Security-Policy']

    def test_only_approved_sites_and_only_the_upload_box(self):
        self.assertEqual(self.policy(), "frame-ancestors 'self'")
        self.set(embed_sites=['https://blog.example.com'])
        self.assertEqual(self.policy(), "frame-ancestors 'self' https://blog.example.com")
        self.assertEqual(self.policy('/quick/embed/'), "frame-ancestors 'self' https://blog.example.com")
        for path in ('/quick', '/quick/', '/quick/Embed', '/quick/all-uploads', '/quick/abc234'):
            self.assertEqual(self.policy(path), "frame-ancestors 'self'", path)

    def test_what_counts_as_a_site(self):
        for text, site in (('Blog.Example.com', 'https://blog.example.com'), ('http://a.test:8080/page?x', 'http://a.test:8080'),
                           ('*.example.com', 'https://*.example.com'), ('*', None), ('https://*', None), ('', None),
                           ("https://a.com; script-src 'none'", None), ('https://a.com https://b.com', None),
                           ('https://a.com\r\nX: y', None), ('javascript://a.com', None), ('https://u@a.com', None)):
            self.assertEqual(quick_share.site(text), site, text)
        self.assertEqual(quick_share.clean({'embed_sites': ['a.com', 'https://a.com/x', '*', 5]})['embed_sites'][:1], ['https://a.com'])

    def test_the_variable(self):
        with mock.patch.dict(os.environ, {'QUICK_SHARE_EMBED_SITES': 'blog.example.com, https://*.example.org'}):
            self.assertEqual(self.policy(), "frame-ancestors 'self' https://blog.example.com https://*.example.org")

    def test_only_the_box_takes_uploads(self):
        def begin(**body):
            return self.visitor.post('/api/quick', json={'name': 'clip.png', 'size': 100, **body})
        self.assertNotIn('embed_only', self.visitor.get('/api/quick').get_json())
        mine = self.shared()
        self.set(embed_only=True, embed_sites=['https://*.example.com', 'https://blog.example.com', 'https://b.example.org'])
        told = {'embed_only': True, 'upload_site': 'https://blog.example.com'}
        info = self.visitor.get('/api/quick').get_json()
        self.assertEqual({k: info[k] for k in told}, told)
        self.assertEqual(self.visitor.get('/api/config').get_json()['quick_share'], {'enabled': True, **told})
        for body in ({}, {'embedded': False}, {'embedded': 'yes'}):
            refused = begin(**body)
            self.assertEqual((refused.status_code, refused.get_json()['code']), (403, 'elsewhere'), body)
        self.assertEqual(self.begin(client=self.admin).status_code, 403)
        self.assertEqual(begin(embedded=True).status_code, 201)
        # What was uploaded is still its uploader's to see, rename and delete.
        url, headers = f"/api/quick/{mine['code']}", {'X-Quick-Share-Key': mine['key']}
        self.assertEqual(len(self.visitor.post('/api/quick/lookup', json={'shares': [{'code': mine['code'], 'key': mine['key']}]}).get_json()), 1)
        self.assertEqual(self.visitor.patch(url, json={'name': 'New'}, headers=headers).status_code, 200)
        self.assertEqual(self.visitor.delete(url, headers=headers).status_code, 204)
        # Off is off, wherever it comes from.
        self.set(enabled=False)
        self.assertEqual(begin().get_json()['code'], 'off')
        self.assertEqual(begin(embedded=True).get_json()['code'], 'off')

    def test_no_site_to_name(self):
        self.set(embed_only=True, embed_sites=['https://*.example.com'])
        self.assertIsNone(self.visitor.get('/api/quick').get_json()['upload_site'])
        self.assertIs(quick_share.clean({'embed_only': 'yes'})['embed_only'], False)

    def test_the_embed_only_variable(self):
        with mock.patch.dict(os.environ, {'QUICK_SHARE_EMBED_ONLY': 'true'}):
            self.set(embed_only=False)
            self.assertIs(self.visitor.get('/api/quick').get_json()['embed_only'], True)
            self.assertIn('quick_share.embed_only', self.admin.get('/api/admin/config').get_json()['locked'])

    def css(self):
        return self.visitor.get('/api/quick').get_json().get('embed_css')

    def test_its_css(self):
        self.assertIsNone(self.css())
        self.set(embed_css='  .qs-title { color: red }\n')
        self.assertEqual(self.css(), '.qs-title { color: red }')
        self.set(enabled=False)
        self.assertEqual(self.visitor.get('/api/quick').get_json(), {'enabled': False, 'embed_css': '.qs-title { color: red }'})
        for bad in (None, 5, ['a'], {}):
            self.assertEqual(quick_share.clean({'embed_css': bad})['embed_css'], '', bad)
        self.assertEqual(len(quick_share.clean({'embed_css': 'a' * 30000})['embed_css']), quick_share.EMBED_CSS_MAX)

    def test_the_css_variable(self):
        from fireshare.env_settings import BY_VAR
        self.set(embed_css='.qs-title { color: red }')
        with mock.patch.dict(os.environ, {'QUICK_SHARE_EMBED_CSS': '.qs { color: blue }'}):
            self.assertEqual(self.css(), '.qs { color: blue }')
        with self.assertRaises(ValueError):
            BY_VAR['QUICK_SHARE_EMBED_CSS'].parse('a' * (quick_share.EMBED_CSS_MAX + 1))


class EnvironmentTest(QuickShareCase):
    env = {'ENABLE_QUICK_SHARE': 'false', 'QUICK_SHARE_EXPIRE_DAYS': '3'}

    def test_the_variable_wins(self):
        self.assertEqual(self.begin().status_code, 403)
        locked = self.admin.get('/api/admin/config').get_json()['locked']
        self.assertEqual(locked['quick_share.enabled']['variable'], 'ENABLE_QUICK_SHARE')
        with mock.patch.dict(os.environ, {'ENABLE_QUICK_SHARE': 'true'}):
            self.set(enabled=False)
            row = self.row(self.shared()['code'])
            self.assertLess(row.expires_at, datetime.utcnow() + timedelta(days=3, minutes=1))

    def test_hiding_the_login_button(self):
        def shown():
            return self.visitor.get('/api/loggedin').get_json()['quick_share_login']
        self.assertIs(shown(), True)
        with mock.patch.dict(os.environ, {'QUICK_SHARE_SHOW_LOGIN': 'false'}):
            self.set(show_login=True)
            self.assertIs(shown(), False)


class BucketTest(QuickShareCase):
    """Quick shares kept in the S3 bucket, which a folder stands in for."""
    env = {'S3_BUCKET': 'bucket', 'S3_ACCESS_KEY_ID': 'test', 'S3_SECRET_ACCESS_KEY': 'test', 'S3_REGION': 'auto',
           'S3_ENDPOINT_URL': 'https://s3.example.com'}

    def setUp(self):
        super().setUp()
        from fireshare import remote_storage
        self.rs = remote_storage
        self.bucket = Path(self.tmp, 'bucket')
        self.bucket.mkdir()
        self.reachable = True

        def delete(keys, app=None):
            for key in keys:
                self.at(key).unlink(missing_ok=True)
            return set()
        self._patch(mock.patch.object(remote_storage, '_clients', {}))
        self._patch(mock.patch.object(remote_storage, 'check_bucket', lambda app: self.reachable))
        self._patch(mock.patch.object(remote_storage, 'upload', lambda path, key: shutil.copyfile(path, self.at(key))))
        self._patch(mock.patch.object(remote_storage, 'delete_keys', delete))
        self.set(storage='s3')

    def at(self, key):
        return self.bucket / key.replace('/', '_')

    def run_due(self):
        with self.app.app_context():
            self.rs.offload_due()

    def moved(self, *args, **kw):
        share = self.shared(*args, **kw)
        self.run_due()
        return share, self.row(share['code'])

    def local(self, row):
        return sorted(p.name for p in (self.root / row.folder).iterdir())

    def test_it_moves_at_once_and_opens_from_the_bucket(self):
        content = png()
        share = self.shared(content, 'My shot.png')
        row = self.row(share['code'])
        # From here until the job has run.
        self.assertEqual(self.visitor.get(share['media']).data, content)
        self.run_due()
        self.assertEqual(self.local(row), ['poster.webp'])
        self.assertEqual([p.read_bytes() for p in self.bucket.iterdir()], [content])
        sent = self.visitor.get(share['media'])
        self.assertEqual((sent.status_code, sent.headers['Cache-Control']), (302, 'no-store'))
        self.assertIn(f'/quicks/{row.folder}/media.png', sent.location)
        self.assertIn('response-content-type=image%2Fpng', sent.location)
        self.assertIn('X-Amz-Expires=900', sent.location)
        self.assertNotIn('attachment', sent.location)
        self.assertIn('My%20shot.png', self.visitor.get(share['media'] + '?download').location)
        self.assertEqual(self.visitor.get(share['poster']).status_code, 200)
        self.assertEqual(self.visitor.get(f"/api/quick/{share['code']}").get_json()['status'], 'ready')

    def test_the_bucket_link_ends_with_the_upload(self):
        share, _ = self.moved()
        self.row(share['code'], expires_at=datetime.utcnow() + timedelta(seconds=60))
        expires = int(re.search(r'X-Amz-Expires=(\d+)', self.visitor.get(share['media']).location).group(1))
        self.assertTrue(50 <= expires <= 60, expires)
        self.row(share['code'], expires_at=datetime.utcnow() - timedelta(seconds=1))
        self.assertEqual(self.visitor.get(share['media']).status_code, 404)

    def test_local_is_the_default_and_stays_here(self):
        self.set(storage='local')
        share, row = self.moved()
        self.assertEqual(self.local(row), ['media.png', 'poster.webp'])
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)
        from fireshare import quick_share
        self.assertEqual(quick_share.clean({})['storage'], 'local')
        self.assertEqual(quick_share.clean({'storage': 'elsewhere'})['storage'], 'local')

    def test_without_a_bucket_it_stays_here(self):
        self.app.config['S3_BUCKET'] = None
        share, row = self.moved()
        self.assertEqual(self.local(row), ['media.png', 'poster.webp'])
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)

    def test_deleting_and_expiry_empty_the_bucket(self):
        (one, _), (two, _) = self.moved(), self.moved()
        self.assertEqual(len(list(self.bucket.iterdir())), 2)
        self.visitor.delete(f"/api/quick/{one['code']}", headers={'X-Quick-Share-Key': one['key']})
        self.run_due()
        self.assertEqual(len(list(self.bucket.iterdir())), 1)
        self.row(two['code'], expires_at=datetime.utcnow() - timedelta(seconds=1))
        self.assertEqual(self.sweep(), 1)
        self.run_due()
        self.assertEqual(list(self.bucket.iterdir()), [])
        from fireshare.models import RemoteObject
        with self.app.app_context():
            self.assertEqual(RemoteObject.query.count(), 0)

    def test_deleted_on_its_way_leaves_nothing(self):
        from fireshare import quick_share
        from fireshare.models import QuickShare
        share = self.shared()

        def upload(path, key):
            shutil.copyfile(path, self.at(key))
            quick_share.remove(QuickShare.query.all())
        with mock.patch.object(self.rs, 'upload', upload):
            self.run_due()
        self.run_due()
        self.assertIsNone(self.row(share['code']))
        self.assertEqual(list(self.bucket.iterdir()), [])

    def test_the_sweep_keeps_moved_ones_and_moves_the_rest(self):
        moved, row = self.moved()
        self.set(storage='local')
        before = self.shared()
        self.run_due()
        self.set(storage='s3')
        os.utime(self.root / '.fireshare-quick-share', (1, 1))
        self.assertEqual(self.sweep(), 0)
        self.run_due()
        self.assertEqual(self.local(self.row(before['code'])), ['poster.webp'])
        for share in (moved, before):
            self.assertEqual(self.visitor.get(share['media']).status_code, 302)

    def test_an_unreachable_bucket_leaves_it_here(self):
        self.reachable = False
        share, row = self.moved()
        self.assertEqual(self.visitor.get(share['media']).status_code, 200)
        self.reachable = True
        self.assertEqual(self.sweep(), 0)
        self.run_due()
        self.assertEqual(self.visitor.get(share['media']).status_code, 302)

    def test_bandwidth_counts_each_opening(self):
        share, _ = self.moved()
        size = len(png())
        for asked, counted in ((None, size), ('bytes=0-', size), ('bytes=0-1', 0), ('bytes=50-', 0), ('bytes=0-9', 10)):
            before = self.row(share['code']).sent_total
            self.visitor.get(share['media'], headers={'Range': asked} if asked else {})
            self.assertEqual(self.row(share['code']).sent_total - before, counted, asked)
        self.set(daily_gb=1 / GB)
        self.assertEqual(self.visitor.get(share['media']).status_code, 429)

    def test_bandwidth_counts_what_skips_the_start(self):
        size = len(png())
        for asked in ('bytes=1-', 'bytes=-5', 'bytes=0-4,5-', 'bytes=7-9'):
            share, row = self.moved()
            def sent(asked, ip='198.51.100.1'):
                before = self.row(share['code']).sent_total
                self.visitor.get(share['media'], headers={'Range': asked}, environ_base={'REMOTE_ADDR': ip})
                return self.row(share['code']).sent_total - before
            # The first time as the whole file, and then as jumps in it.
            self.assertEqual([sent(asked), sent(asked)], [size, 0], asked)
            self.assertEqual(sent(asked, '198.51.100.2'), size, asked)
            with mock.patch.object(quick_share, 'OPENED_SECONDS', -1):
                self.assertEqual(sent(asked), size, asked)
        # A little from the start is no opening.
        share, row = self.moved()
        self.assertEqual([sent('bytes=0-9'), sent('bytes=10-')], [10, size])

    def test_the_sweep_keeps_one_that_moves_while_it_looks(self):
        share = self.shared()
        os.utime(self.root / '.fireshare-quick-share', (1, 1))
        listed = self.rs.remote_names_by_id
        def then_it_moves(media_type):
            before = listed(media_type)
            self.rs.offload_due()
            return before
        with mock.patch.object(self.rs, 'remote_names_by_id', then_it_moves):
            self.assertEqual(self.sweep(), 0)
        self.assertEqual(self.local(self.row(share['code'])), ['poster.webp'])
        self.assertEqual(self.visitor.get(share['media']).status_code, 302)

    def test_storage_used_counts_each_file_once(self):
        from fireshare import db, storage_usage
        from fireshare.models import RemoteObject
        def usage():
            with self.app.app_context():
                return storage_usage._measure()
        self.shared()
        here = usage()
        self.run_due()
        there = usage()
        self.assertGreater(here['quick_bytes'], 0)
        self.assertEqual(there['quick_bytes'], here['quick_bytes'])
        self.assertEqual((here['remote_bytes'], there['remote_bytes']), (0, len(png())))
        # Nor is a live stream's VOD taken for one of a video's files.
        with self.app.app_context():
            db.session.add(RemoteObject(media_type='vod', media_id='v', name='video', key='k', size=1000))
            db.session.commit()
        self.assertEqual(usage()['derived_bytes'], there['derived_bytes'])

    def test_settings_knows_there_is_a_bucket(self):
        self.assertIs(self.admin.get('/api/admin/quick-shares/summary').get_json()['s3_available'], True)


if __name__ == '__main__':
    unittest.main()
