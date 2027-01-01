"""Tests for the trash: what a delete hides, what a restore brings back, what a purge
removes, who may do each, and that nothing which cleans up after missing rows takes the
files of what is only in the trash.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from apptest import AppTestCase

TRASH = '.fireshare-trash'


class TrashTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.processed = Path(self.tmp, 'processed')
        self.login()

    def set_retention(self, days):
        path = self.data / 'config.json'
        config = json.loads(path.read_text())
        config['app_config']['trash_retention_days'] = days
        path.write_text(json.dumps(config))

    def full_video(self, content=b'video', path='clips/one.mp4', owner=None):
        """A video with a row in every table about it, and its derived files."""
        from fireshare import db
        from fireshare.models import (Collection, CollectionComment, CollectionVideo, CustomTag, GameMetadata, ShareLink, Video,
                                      VideoComment, VideoGameLink, VideoMoment, VideoReaction, VideoTagLink, VideoView,
                                      VideoWatch)
        video_id = self.add_video(content, path)
        with self.app.app_context():
            video = Video.query.filter_by(video_id=video_id).one()
            video.uploaded_by, video.scan_size = owner, len(content)
            tag = CustomTag.query.first() or CustomTag(name='clutch')
            game = GameMetadata.query.first() or GameMetadata(steamgriddb_id=7, name='Game')
            collection = Collection.query.first() or Collection(title='Best', access='public')
            db.session.add_all([tag, game, collection])
            db.session.flush()
            now = datetime.utcnow()
            db.session.add_all([
                VideoTagLink(video_id=video_id, tag_id=tag.id), VideoGameLink(video_id=video_id, game_id=game.id),
                CollectionVideo(video_id=video_id, collection_id=collection.id),
                VideoView(video_id=video_id, ip_address='10.0.0.1'), VideoWatch(video_id=video_id, user_id=1),
                VideoComment(video_id=video_id, name='kit', text='nice'),
                CollectionComment(collection_id=collection.id, video_id=video_id, name='kit', text='best of them'),
                VideoMoment(video_id=video_id, at=3, text='the save', user_id=1),
                VideoReaction(video_id=video_id, kind='fire', user_id=1),
                ShareLink(video_id=video_id, token=video_id, expires_at=now + timedelta(days=1)),
            ])
            db.session.commit()
        derived = self.processed / 'derived' / video_id
        derived.mkdir(parents=True)
        (derived / 'poster.jpg').write_bytes(b'poster')
        (derived / f'{video_id}-720p.mp4').write_bytes(b'720p')
        return video_id

    def add_image(self, content=b'image', path='shots/one.png', owner=None):
        from fireshare import db, util
        from fireshare.models import Image, ImageInfo
        file_path = self.images / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        image_id = util.image_id(file_path)
        with self.app.app_context():
            db.session.add(Image(image_id=image_id, extension='.png', path=path, available=True, uploaded_by=owner,
                                 scan_size=len(content)))
            db.session.add(ImageInfo(image_id=image_id, title='Shot', private=False))
            db.session.commit()
        derived = self.processed / 'derived' / image_id
        derived.mkdir(parents=True)
        (derived / 'thumbnail.webp').write_bytes(b'thumb')
        return image_id

    def delete(self, video_id, client=None):
        response = (client or self.client).delete(f'/api/video/delete/{video_id}')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def restore(self, media_id, kind='video', client=None):
        return (client or self.client).post('/api/trash/restore',
                                            json={'items': [{'type': kind, 'id': media_id}]}).get_json()

    def raw_counts(self, media_id):
        """{table: rows about it}, read past the filter."""
        from fireshare import db
        from fireshare.models import IMAGE_ROWS, VIDEO_ROWS, Image, Video
        with self.app.app_context():
            found = {}
            for id_name, tables in (('video_id', (Video, *VIDEO_ROWS)), ('image_id', (Image, *IMAGE_ROWS))):
                for table in tables:
                    column = table.__table__.c[id_name]
                    found[table.__tablename__] = db.session.execute(
                        db.select(db.func.count()).select_from(table.__table__).where(column == media_id)).scalar()
            return found

    def library_files(self):
        return sorted(p.relative_to(self.videos).as_posix() for p in self.videos.glob('**/*') if p.is_file())


class DeleteAndRestoreTest(TrashTestCase):
    def test_every_table_about_a_video_or_image_is_listed(self):
        """A table left out of VIDEO_ROWS keeps showing deleted videos, and keeps its rows
        when one is deleted for good."""
        from fireshare import db, models
        # Named by the job rather than the library: a render's or a transcode's own record,
        # the hashes video_hashes.forget drops, and the bucket's list of files.
        apart = {'edit_render', 'transcode_job', 'video_hash'}
        for id_name, listed, main in (('video_id', models.VIDEO_ROWS, 'video'), ('image_id', models.IMAGE_ROWS, 'image')):
            tables = {name for name, table in db.metadata.tables.items() if id_name in table.c} - apart - {main}
            self.assertEqual(tables, {m.__tablename__ for m in listed})

    def test_a_deleted_video_is_gone_from_everywhere(self):
        from fireshare import db
        from fireshare.models import VIDEO_ROWS, Collection, Video
        kept, gone = self.full_video(b'kept', 'clips/kept.mp4'), self.full_video(b'gone', 'clips/gone.mp4')
        self.assertEqual(self.delete(gone), {'trashed': True, 'retention_days': 30})
        with self.app.app_context():
            self.assertEqual([v.video_id for v in Video.query.all()], [kept])
            self.assertEqual(Video.query.count(), 1)
            for table in VIDEO_ROWS:
                self.assertEqual(table.query.count(), 1, table.__tablename__)
                self.assertEqual(db.session.query(db.func.count(table.id)).scalar(), 1, table.__tablename__)
            self.assertEqual([link.video_id for link in Collection.query.one().links], [kept])
        for url in ('/api/videos?sort=updated_at desc', '/api/videos/public?sort=updated_at desc', '/api/admin/files',
                    '/api/games/7/videos', '/api/tags/1/videos', '/api/tags', '/api/folders', '/api/games'):
            response = self.client.get(url)
            self.assertNotIn(gone, response.get_data(as_text=True), url)
        for url in (f'/api/video/details/{gone}', f'/api/video/poster?id={gone}'):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.get(f'/api/video?id={gone}').status_code, 403)

    def test_its_files_leave_every_folder_that_is_served(self):
        gone = self.full_video(b'gone', 'clips/gone.mp4')
        self.delete(gone)
        self.assertEqual(self.library_files(), [f'{TRASH}/{gone}/gone.mp4'])
        self.assertFalse((self.processed / 'derived' / gone).exists())
        self.assertFalse(os.path.lexists(self.processed / 'video_links' / f'{gone}.mp4'))
        self.assertEqual((self.processed / TRASH / f'video-{gone}' / 'poster.jpg').read_bytes(), b'poster')

    def test_a_restored_video_is_as_it_was(self):
        video_id = self.full_video(b'back', 'clips/back.mp4')
        before = self.client.get(f'/api/video/details/{video_id}').get_json()
        rows = self.raw_counts(video_id)
        self.delete(video_id)
        self.assertEqual(self.raw_counts(video_id), rows)
        self.assertEqual(self.restore(video_id), {'restored': [{'type': 'video', 'id': video_id}], 'errors': []})
        self.assertEqual(self.client.get(f'/api/video/details/{video_id}').get_json(), before)
        self.assertEqual(self.library_files(), ['clips/back.mp4'])
        self.assertEqual((self.processed / 'derived' / video_id / 'poster.jpg').read_bytes(), b'poster')
        self.assertTrue(os.path.lexists(self.processed / 'video_links' / f'{video_id}.mp4'))
        # Nothing is left behind, not even empty folders.
        self.assertFalse((self.videos / TRASH).exists())
        self.assertFalse((self.processed / TRASH).exists())

    def test_a_restored_video_moves_beside_a_file_that_took_its_name(self):
        video_id = self.full_video(b'first', 'clips/name.mp4')
        self.delete(video_id)
        other = self.add_video(b'second', 'clips/name.mp4')
        self.restore(video_id)
        self.assertEqual((self.videos / 'clips/name.mp4').read_bytes(), b'second')
        from fireshare.models import Video
        with self.app.app_context():
            path = Video.query.filter_by(video_id=video_id).one().path
            self.assertEqual(Video.query.filter_by(video_id=other).one().path, 'clips/name.mp4')
        self.assertRegex(path, r'^clips/name-\w{6}\.mp4$')
        self.assertEqual((self.videos / path).read_bytes(), b'first')

    def test_an_image_goes_and_comes_back(self):
        image_id = self.add_image()
        response = self.client.delete(f'/api/image/delete/{image_id}')
        self.assertEqual(response.get_json()['trashed'], True)
        self.assertNotIn(image_id, self.client.get('/api/images').get_data(as_text=True))
        self.assertFalse((self.images / 'shots/one.png').exists())
        self.assertFalse((self.processed / 'derived' / image_id).exists())
        self.restore(image_id, 'image')
        self.assertIn(image_id, self.client.get('/api/images').get_data(as_text=True))
        self.assertEqual((self.images / 'shots/one.png').read_bytes(), b'image')
        self.assertTrue((self.processed / 'derived' / image_id / 'thumbnail.webp').exists())

    def test_a_delete_that_cannot_move_the_file_changes_nothing(self):
        video_id = self.full_video(b'stuck', 'clips/stuck.mp4')
        from fireshare import trash
        real = os.rename

        def rename(source, target):
            # The original moves; the derived folder then can't.
            if 'derived' in str(source):
                raise OSError('read-only')
            real(source, target)

        with mock.patch.object(trash.os, 'rename', rename):
            self.assertEqual(self.client.delete(f'/api/video/delete/{video_id}').status_code, 500)
        self.assertEqual(self.library_files(), ['clips/stuck.mp4'])
        self.assertEqual(self.client.get(f'/api/video/details/{video_id}').status_code, 200)
        self.assertEqual(self.client.get('/api/trash').get_json()['items'], [])

    def test_a_folder_on_another_disk_keeps_its_own_trash(self):
        import errno
        from fireshare import trash
        video_id = self.full_video(b'far', 'mounted/far.mp4')
        real = os.rename

        def rename(source, target):
            if Path(source).name == 'far.mp4' and Path(target).parts[len(self.videos.parts)] == TRASH:
                raise OSError(errno.EXDEV, 'Invalid cross-device link')
            real(source, target)

        with mock.patch.object(trash.os, 'rename', rename):
            self.delete(video_id)
        self.assertEqual(self.library_files(), [f'mounted/{TRASH}/{video_id}/far.mp4'])
        self.restore(video_id)
        self.assertEqual(self.library_files(), ['mounted/far.mp4'])

    def test_a_video_in_the_bucket_waits_there(self):
        from fireshare import remote_storage
        from fireshare.models import RemoteObject
        video_id = self.full_video(b'cloud', 'clips/cloud.mp4')
        (self.videos / 'clips/cloud.mp4').unlink()
        self.add_remote_object('video', video_id)
        self.delete(video_id)
        with self.app.app_context(), mock.patch.object(remote_storage, 'delete_keys', return_value=set()) as delete_keys:
            remote_storage.forget_stale()
            delete_keys.assert_not_called()
            self.assertEqual(RemoteObject.query.count(), 1)
        self.restore(video_id)
        self.assertTrue(self.client.get(f'/api/video/details/{video_id}').get_json()['available'])
        self.delete(video_id)
        self.client.post('/api/trash/empty', json={})
        with self.app.app_context(), mock.patch.object(remote_storage, 'delete_keys', return_value=set()) as delete_keys:
            remote_storage.forget_stale()
            delete_keys.assert_called_once_with([f'video/{video_id}/original'])

    def test_bulk_and_tag_and_game_deletes_use_the_trash(self):
        a, b, c = (self.full_video(x, f'clips/{x.decode()}.mp4') for x in (b'aa', b'bb', b'cc'))
        result = self.client.post('/api/admin/files/bulk-delete', json={'video_ids': [a, 'nope']}).get_json()
        self.assertEqual((result['deleted'], result['trashed'], len(result['errors'])), ([a], True, 1))
        self.assertEqual(self.client.delete('/api/tags/1?delete_videos=true').status_code, 200)
        self.assertEqual({i['id'] for i in self.client.get('/api/trash').get_json()['items']}, {a, b, c})
        # The tag is gone from what was in the trash too: its id goes to the next tag.
        self.assertEqual({self.raw_counts(v)['video_tag_link'] for v in (a, b, c)}, {0})
        self.assertEqual({self.raw_counts(v)['video_game_link'] for v in (a, b, c)}, {1})
        self.restore(b)
        self.assertEqual(self.client.delete('/api/games/7?delete_videos=true').status_code, 200)
        self.assertEqual({self.raw_counts(v)['video_game_link'] for v in (a, b, c)}, {0})
        self.assertEqual({i['id'] for i in self.client.get('/api/trash').get_json()['items']}, {a, b, c})

    def test_a_deleted_collection_does_not_hold_trashed_videos_for_the_next_one(self):
        from fireshare import db
        from fireshare.models import Collection
        video_id = self.full_video()
        self.delete(video_id)
        with self.app.app_context():
            uuid = Collection.query.one().uuid
        self.assertEqual(self.client.delete(f'/api/collections/{uuid}').status_code, 204)
        self.assertEqual(self.raw_counts(video_id)['collection_video'], 0)
        with self.app.app_context():
            db.session.add(Collection(title='Next'))
            db.session.commit()
        self.restore(video_id)
        with self.app.app_context():
            self.assertEqual(Collection.query.one().links, [])


class ForGoodTest(TrashTestCase):
    def assert_nothing_left(self, media_id):
        self.assertEqual({name: n for name, n in self.raw_counts(media_id).items() if n}, {})
        left = [p for root in (self.videos, self.images, self.processed) for p in root.glob('**/*') if media_id in str(p)]
        self.assertEqual(left, [])

    def test_deleting_from_the_trash_leaves_nothing(self):
        video_id, image_id = self.full_video(b'abc'), self.add_image(b'defgh')
        self.delete(video_id)
        self.client.delete(f'/api/image/delete/{image_id}')
        result = self.client.post('/api/trash/delete', json={'items': [
            {'type': 'video', 'id': video_id}, {'type': 'image', 'id': image_id}]}).get_json()
        self.assertEqual((len(result['deleted']), result['errors'], result['freed_bytes']), (2, [], 8))
        self.assert_nothing_left(video_id)
        self.assert_nothing_left(image_id)

    def test_with_no_trash_a_delete_is_for_good(self):
        self.set_retention(0)
        video_id, image_id = self.full_video(), self.add_image()
        self.assertEqual(self.delete(video_id), {'trashed': False, 'retention_days': 0})
        self.assertFalse(self.client.delete(f'/api/image/delete/{image_id}').get_json()['trashed'])
        self.assert_nothing_left(video_id)
        self.assert_nothing_left(image_id)

    def age(self, video_id, days):
        from fireshare import db
        from fireshare.models import Video
        with self.app.app_context():
            db.session.execute(db.update(Video.__table__).where(Video.__table__.c.video_id == video_id)
                               .values(deleted_at=datetime.utcnow() - timedelta(days=days)))
            db.session.commit()

    def test_only_what_waited_longer_than_the_setting_goes(self):
        from fireshare import trash
        old, new = self.full_video(b'old', 'clips/old.mp4'), self.full_video(b'new', 'clips/new.mp4')
        self.delete(old), self.delete(new)
        self.age(old, 31), self.age(new, 29)
        with self.app.app_context():
            self.assertEqual(trash.purge_due(), 1)
        self.assert_nothing_left(old)
        self.assertEqual([i['id'] for i in self.client.get('/api/trash').get_json()['items']], [new])

    def test_a_setting_that_cannot_be_read_deletes_nothing(self):
        from fireshare import trash
        video_id = self.full_video()
        self.delete(video_id)
        self.age(video_id, 400)
        for broken in ('{', json.dumps({'app_config': {'trash_retention_days': 'soon'}}),
                       json.dumps({'app_config': {'trash_retention_days': -1}})):
            (self.data / 'config.json').write_text(broken)
            with self.app.app_context():
                self.assertEqual(trash.retention_days(), 30)
                self.assertEqual(trash.purge_due(), 0)
        self.assertEqual(self.raw_counts(video_id)['video'], 1)

    def test_saving_a_shorter_setting_leaves_the_deleting_to_the_schedule(self):
        from fireshare import trash
        old, new = self.full_video(b'old', 'clips/old.mp4'), self.full_video(b'new', 'clips/new.mp4')
        self.delete(old), self.delete(new)
        self.age(old, 8)
        self.assertEqual(self.client.get('/api/trash/summary?days=7').get_json(),
                         {'items': 2, 'people': 1, 'bytes': 6, 'due': 1})
        config = self.client.get('/api/admin/config').get_json()
        self.assertEqual(config['app_config']['trash_retention_days'], 30)
        config['app_config']['trash_retention_days'] = 7
        self.assertEqual(self.client.put('/api/admin/config', json={'config': config}).status_code, 200)
        self.assertEqual({i['id'] for i in self.client.get('/api/trash').get_json()['items']}, {old, new})
        with self.app.app_context():
            self.assertEqual(trash.purge_due(), 1)
        self.assertEqual([i['id'] for i in self.client.get('/api/trash').get_json()['items']], [new])

    def test_a_restore_wins_over_a_purge_that_was_about_to_run(self):
        from fireshare import trash
        video_id = self.full_video()
        self.delete(video_id)
        self.age(video_id, 31)
        with self.app.app_context():
            row = trash.find('video', video_id)
            before = datetime.utcnow() - timedelta(days=30)
            self.restore(video_id)
            self.assertFalse(trash.purge(row, deleted_before=before))
        self.assertEqual(self.client.get(f'/api/video/details/{video_id}').status_code, 200)
        self.assertEqual(self.library_files(), ['clips/one.mp4'])


class CleanupTest(TrashTestCase):
    """Whatever deletes files that no row needs has to count the trash as needing them."""

    def test_the_orphaned_folder_cleanup(self):
        video_id = self.full_video()
        self.delete(video_id)
        # A job still running when it was deleted makes the folder again.
        again = self.processed / 'derived' / video_id
        again.mkdir()
        self.assertEqual(self.client.get('/api/admin/files/orphaned-derived').get_json(), {'orphans': []})
        self.client.post('/api/admin/files/cleanup-orphaned-derived')
        self.assertTrue(again.exists())
        self.restore(video_id)
        self.assertTrue((again / 'poster.jpg').exists())

    def test_what_a_late_job_made_goes_with_it(self):
        video_id = self.full_video()
        self.delete(video_id)
        (self.processed / 'derived' / video_id).mkdir()
        self.client.post('/api/trash/empty', json={})
        self.assertFalse((self.processed / 'derived' / video_id).exists())

    def test_the_repair_of_missing_links_makes_none_for_it(self):
        from fireshare import processed_repair
        video_id = self.full_video()
        self.delete(video_id)
        with self.app.app_context():
            processed_repair.relink_videos()
        self.assertFalse(os.path.lexists(self.processed / 'video_links' / f'{video_id}.mp4'))

    def test_a_page_left_open_reports_to_nothing(self):
        video_id = self.full_video()
        before = self.client.post('/api/video/view', json={'video_id': video_id}).status_code
        self.delete(video_id)
        views = self.raw_counts(video_id)['video_view']
        after = self.client.post('/api/video/view', json={'video_id': video_id}).status_code
        self.assertEqual((before, after), (200, 404))
        self.assertEqual(self.raw_counts(video_id)['video_view'], views)
        self.assertEqual(self.client.post(f'/api/video/{video_id}/watch', json={'watched': True}).status_code, 404)

    def test_resetting_the_video_list_leaves_the_trash(self):
        kept, reset = self.full_video(b'kept', 'clips/kept.mp4'), self.full_video(b'reset', 'clips/reset.mp4')
        self.delete(kept)
        response = self.client.post('/api/admin/reset-database', json={'options': {'videos': True, 'game_links': True}})
        if response.status_code == 404:
            self.skipTest('no such route')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(self.raw_counts(reset)['video'], 0)
        self.assertEqual((self.raw_counts(kept)['video'], self.raw_counts(kept)['video_game_link']), (1, 0))

    def test_storage_counts_it_until_it_is_gone(self):
        from fireshare import storage_usage, user_storage
        user_id = self.add_user('kit', ['upload', 'delete_own'])
        mine, taken = self.full_video(b'x' * 100, 'a/mine.mp4', user_id), self.full_video(b'y' * 40, 'a/taken.mp4', user_id)
        self.delete(mine, self.as_user('kit'))
        self.delete(taken)  # by the administrator: not theirs to make room from
        with self.app.app_context():
            self.assertEqual(user_storage.stored_bytes([user_id]), {user_id: 100})
            usage = storage_usage.library_usage(refresh=True)
            self.assertEqual(usage['videos_bytes'], 140)
            self.assertEqual(usage['derived_bytes'], 2 * len(b'poster720p'))

    def test_a_deleted_account_leaves_its_trash_to_administrators(self):
        user_id = self.add_user('kit', ['upload', 'delete_own'])
        video_id = self.full_video(owner=user_id)
        self.delete(video_id, self.as_user('kit'))
        self.assertEqual(self.client.delete(f'/api/admin/users/{user_id}').status_code, 200)
        item, = self.client.get('/api/trash').get_json()['items']
        self.assertEqual((item['id'], item['deleted_by'], item['uploader']), (video_id, None, None))


class WhoTest(TrashTestCase):
    def test_people_find_what_they_deleted_and_nothing_else(self):
        kit = self.add_user('kit', ['upload', 'delete_own'])
        self.add_user('ash', ['upload', 'delete_own'])
        own, removed = self.full_video(b'own', 'a/own.mp4', kit), self.full_video(b'removed', 'a/removed.mp4', kit)
        client, other = self.as_user('kit'), self.as_user('ash')
        self.delete(own, client)
        self.delete(removed)  # an administrator took this one down

        def listed(c, query=''):
            return {i['id'] for i in c.get(f'/api/trash{query}').get_json()['items']}
        self.assertEqual(listed(client), {own})
        self.assertEqual(listed(other), set())
        self.assertEqual(listed(self.client), {own, removed})
        self.assertEqual(listed(self.client, '?scope=mine'), {removed})
        for who, video_id in ((other, own), (client, removed)):
            self.assertEqual(self.restore(video_id, client=who)['restored'], [])
            answer = who.post('/api/trash/delete', json={'items': [{'type': 'video', 'id': video_id}]}).get_json()
            self.assertEqual((answer['deleted'], len(answer['errors'])), ([], 1))
            self.assertEqual(who.get(f'/api/trash/video/{video_id}/poster').status_code, 404)
        other.post('/api/trash/empty', json={'scope': 'all'})
        self.assertEqual(listed(self.client), {own, removed})
        self.assertEqual(client.get(f'/api/trash/video/{own}/poster').data, b'poster')
        client.post('/api/trash/empty', json={'scope': 'all'})
        self.assertEqual(listed(self.client), {removed})
        self.assertEqual(client.get('/api/trash/summary').status_code, 403)

    def test_visitors_get_nothing(self):
        video_id = self.full_video()
        self.delete(video_id)
        visitor = self.app.test_client()
        for method, url in (('get', '/api/trash'), ('get', '/api/trash/summary'),
                            ('get', f'/api/trash/video/{video_id}/poster'), ('post', '/api/trash/restore'),
                            ('post', '/api/trash/delete'), ('post', '/api/trash/empty')):
            self.assertIn(getattr(visitor, method)(url).status_code, (401, 403), url)
        self.assertEqual(self.raw_counts(video_id)['video'], 1)

    def test_a_bad_request_is_refused_whole(self):
        for body in ({}, {'items': []}, {'items': 'all'}, {'items': [{'type': 'user', 'id': 'x'}]},
                     {'items': [{'type': 'video', 'id': 5}]}, {'items': ['x']}):
            for action in ('restore', 'delete'):
                self.assertEqual(self.client.post(f'/api/trash/{action}', json=body).status_code, 400, body)


class DeleteMediaTest(TrashTestCase):
    """POST /api/media/delete, which the app's own delete buttons use."""

    def post(self, items, client=None, **body):
        return (client or self.client).post('/api/media/delete', json={
            'items': [{'type': kind, 'id': media_id} for kind, media_id in items], **body})

    def test_videos_and_images_together(self):
        video_id, image_id = self.full_video(), self.add_image()
        answer = self.post([('video', video_id), ('image', image_id), ('video', 'nope')]).get_json()
        self.assertEqual((len(answer['deleted']), len(answer['errors']), answer['trashed']), (2, 1, True))
        self.assertEqual(len(self.client.get('/api/trash').get_json()['items']), 2)

    def test_only_what_is_yours(self):
        kit = self.add_user('kit', ['upload', 'delete_own'])
        self.add_user('ash', ['upload'])
        own, other = self.full_video(b'own', 'a/own.mp4', kit), self.full_video(b'other', 'a/other.mp4')
        answer = self.post([('video', own), ('video', other)], self.as_user('kit')).get_json()
        self.assertEqual([i['id'] for i in answer['deleted']], [own])
        refused = self.post([('video', other)], self.as_user('ash')).get_json()
        self.assertEqual((refused['deleted'], [e['id'] for e in refused['errors']]), ([], [other]))
        self.assertIn(self.post([('video', other)], self.app.test_client()).status_code, (401, 403))
        self.assertEqual(self.client.get(f'/api/video/details/{other}').status_code, 200)

    def test_without_a_trash_it_has_to_be_said(self):
        video_id = self.full_video()
        self.set_retention(0)
        self.assertEqual(self.client.get('/api/config').get_json()['trash_days'], 0)
        refused = self.post([('video', video_id)])
        self.assertEqual((refused.status_code, refused.get_json()['error']), (409, 'trash_off'))
        self.assertEqual(self.raw_counts(video_id)['video'], 1)
        self.assertFalse(self.post([('video', video_id)], for_good=True).get_json()['trashed'])
        self.assertEqual(self.raw_counts(video_id)['video'], 0)


class SameFileAgainTest(TrashTestCase):
    def upload(self, client, content, url='/api/upload'):
        from fireshare.api import upload
        with mock.patch.object(upload, 'Popen') as popen:
            popen.return_value.pid = 1
            response = client.post(url, data={'file': (io.BytesIO(content), 'again.mp4')})
        return response, popen.called

    def test_uploading_it_offers_to_restore_it(self):
        video_id = self.full_video(b'same')
        self.delete(video_id)
        response, scanned = self.upload(self.client, b'same')
        answer = response.get_json()
        self.assertEqual((response.status_code, answer['error'], answer['can_restore'], scanned),
                         (409, 'in_trash', True, False))
        self.assertEqual((answer['items'][0]['id'], answer['items'][0]['days_left']), (video_id, 30))
        self.assertEqual(self.library_files(), [f'{TRASH}/{video_id}/one.mp4'])

    def test_someone_who_may_not_restore_it_is_not_told_what_it_is(self):
        video_id = self.full_video(b'same')
        self.delete(video_id)
        self.add_user('kit', ['upload'])
        for client, url in ((self.as_user('kit'), '/api/upload'), (self.app.test_client(), '/api/upload/public')):
            response, scanned = self.upload(client, b'same', url)
            self.assertEqual((response.status_code, response.get_json()['can_restore'], scanned), (409, False, False), url)
            self.assertNotIn(video_id, response.get_data(as_text=True))
            self.assertNotIn('Existing title', response.get_data(as_text=True))

    def test_images_too(self):
        from fireshare.api import image
        image_id = self.add_image(b'pixels')
        self.client.delete(f'/api/image/delete/{image_id}')
        with mock.patch.object(image, 'Popen') as popen:
            popen.return_value.poll.return_value = 0
            response = self.client.post('/api/upload/image', data={'file': [
                (io.BytesIO(b'pixels'), 'again.png'), (io.BytesIO(b'other'), 'other.png')]})
        self.assertEqual(response.status_code, 201)
        self.assertEqual([i['id'] for i in response.get_json()['items']], [image_id])
        self.assertEqual((response.get_json()['saved'], popen.call_count), (1, 1))

    def scan(self, command, *args):
        from fireshare import cli, util
        with mock.patch.object(cli, 'create_app', return_value=self.app), \
                mock.patch.object(util, 'get_media_info', return_value=None), \
                mock.patch.object(util, 'create_poster'):
            result = self.app.test_cli_runner().invoke(cli.cli, [command, *args])
        self.assertIsNone(result.exception, result.output)

    def test_a_scan_leaves_the_trash_alone(self):
        from fireshare.models import Image, Video
        video_id, image_id = self.full_video(), self.add_image()
        self.delete(video_id)
        self.client.delete(f'/api/image/delete/{image_id}')
        self.scan('scan-videos')
        self.scan('scan-images')
        with self.app.app_context():
            self.assertEqual((Video.query.count(), Image.query.count()), (0, 0))
        self.assertEqual(len(self.client.get('/api/trash').get_json()['items']), 2)

    def test_a_file_put_back_by_hand_brings_its_video_back(self):
        from fireshare.models import Video
        video_id = self.full_video(b'same')
        rows = self.raw_counts(video_id)
        self.delete(video_id)
        (self.videos / 'other').mkdir()
        (self.videos / 'other/copy.mp4').write_bytes(b'same')
        self.scan('scan-videos')
        with self.app.app_context():
            video = Video.query.one()
            self.assertEqual((video.video_id, video.path, video.available), (video_id, 'other/copy.mp4', True))
        self.assertEqual(self.raw_counts(video_id), rows)
        self.assertEqual(self.library_files(), ['other/copy.mp4'])
        self.assertTrue((self.processed / 'derived' / video_id / 'poster.jpg').exists())

    def test_an_upload_still_being_checked_is_not_taken_for_one_put_back(self):
        from fireshare import upload_claims
        video_id = self.full_video(b'same')
        self.delete(video_id)
        arriving = self.videos / 'clips/arriving.mp4'
        arriving.write_bytes(b'same')
        upload_claims.claim(arriving)
        self.scan('scan-videos')
        self.assertEqual(len(self.client.get('/api/trash').get_json()['items']), 1)
        self.assertTrue((self.videos / TRASH / video_id / 'one.mp4').exists())

    def test_nothing_can_be_moved_or_uploaded_into_the_trash_folder(self):
        moved, gone = self.full_video(b'moved', 'clips/moved.mp4'), self.full_video(b'gone', 'clips/gone.mp4')
        self.delete(gone)
        for folder in (TRASH, f'{TRASH}/{gone}', f'clips/../{TRASH}'):
            self.assertEqual(self.client.post(f'/api/video/move/{moved}', json={'folder': folder}).status_code, 400)
        self.assertNotIn(TRASH, self.client.get('/api/upload-folders').get_data(as_text=True))
