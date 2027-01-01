"""Tests for the rows a deleted account leaves: SQLite enforces no foreign key here and
gives the next account the id of the last one deleted, so every row naming an account
must be cleared with it (account_rows), and the ones earlier versions left are swept
when the server starts.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from datetime import datetime

from apptest import AppTestCase

GONE = 41  # an account id nothing in the user table has


class AccountRowsTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(self.ctx.pop)

    def add_rows(self, uid, tag):
        """One row in every table that names an account, naming `uid`."""
        from fireshare import db
        from fireshare.models import (AppCapture, AppSession, Collection, CollectionMember, CollectionVideo, EditRender, Image,
                                      LiveBroadcast, LiveChannel, LiveChatMessage, LiveChatRestriction,
                                      LiveMarker, LivePoll, LivePollVote, PrivateDevice, PrivateMail, PrivatePerson,
                                      Room, RoomMessage, RoomReaction, RoomRead,
                                      ServerInvite, ServerInviteUse, ShareLink, UploadToken, Video,
                                      CollectionComment, VideoComment, VideoReaction, VideoWatch)
        now = datetime.utcnow()
        collection = Collection(title=f'Collection {tag}', created_by=uid)
        db.session.add(collection)
        poll = LivePoll(broadcast_id=f'ready-{tag}', offset_ms=0, question='?', options='[]', created_by=uid, ends_at=now)
        db.session.add(poll)
        room = Room(kind='text', name=f'Room {tag}', position=1, created_at=now)
        invite = ServerInvite(code_hash=tag * 64, created_by=uid, uses=1, max_uses=5, created_at=now, expires_at=now)
        db.session.add_all([room, invite])
        db.session.flush()
        db.session.add_all([
            Video(video_id=f'video-{tag}', extension='.mp4', path=f'{tag}.mp4', available=True, uploaded_by=uid),
            Image(image_id=f'image-{tag}', extension='.png', path=f'{tag}.png', available=True, uploaded_by=uid),
            CollectionVideo(collection_id=collection.id, video_id=f'video-{tag}', added_by=uid),
            CollectionMember(collection_id=collection.id, user_id=uid),
            VideoWatch(video_id=f'video-{tag}', user_id=uid),
            UploadToken(user_id=uid, name='laptop', token_hash=tag * 64, prefix=f'fs_{tag}'),
            LiveChannel(user_id=uid, stream_key=f'key-{tag}', room_token=f'room-{tag}'),
            LiveBroadcast(id=f'ready-{tag}', status='ready', user_id=uid, started_at=now),
            LiveBroadcast(id=f'live-{tag}', status='live', user_id=uid, started_at=now),
            LiveBroadcast(id=f'processing-{tag}', status='processing', user_id=uid, started_at=now),
            LiveChatMessage(broadcast_id=f'ready-{tag}', user_id=uid, name=tag, text='hi'),
            LiveChatRestriction(kind='ban', user_id=uid, name=tag),
            LiveChatRestriction(kind='ban', ip=f'10.0.0.{ord(tag)}', name='guest', created_by=uid),
            EditRender(video_id=f'video-{tag}', user_id=uid, status='done'),
            Video(video_id=f'trashed-{tag}', extension='.mp4', path=f't-{tag}.mp4', deleted_at=now, deleted_by=uid),
            Image(image_id=f'trashed-{tag}', extension='.png', path=f't-{tag}.png', deleted_at=now, deleted_by=uid),
            VideoComment(video_id=f'video-{tag}', user_id=uid, name=tag, text='gg'),
            CollectionComment(collection_id=collection.id, video_id=f'video-{tag}', user_id=uid, name=tag, text='gg'),
            VideoReaction(video_id=f'video-{tag}', user_id=uid, kind='fire'),
            ShareLink(video_id=f'video-{tag}', token=f'share-{tag}', created_by=uid, expires_at=now),
            LiveMarker(broadcast_id=f'ready-{tag}', offset_ms=0, user_id=uid),
            LivePollVote(poll_id=poll.id, user_id=uid, choice=0),
            AppCapture(user_id=uid, settings='{}', updated_at=now),
            AppSession(user_id=uid, name='PC', token_hash=tag * 64, created_at=now, last_used_at=now, expires_at=now),
            ServerInviteUse(invite_id=invite.id, user_id=uid, ip='10.0.0.1', created_at=now),
            RoomMessage(room_id=room.id, user_id=uid, name=tag, text='hi', created_at=now, deleted=False),
            RoomReaction(message_id=1, user_id=uid, emoji='x', created_at=now),
            RoomRead(user_id=uid, room_id=room.id, message_id=1),
            PrivateDevice(user_id=uid, name='PC', curve=tag * 43, ed=tag * 43, sig=tag * 86, fallback='{}', approvals='[]'),
            PrivateMail(to_device=1, to_user=uid, from_user=uid, from_device=2, uid=tag, kind=0, body='', size=0, state='held'),
            PrivatePerson(user_id=uid, other_id=uid, kind='blocked'),
        ])
        db.session.commit()

    def naming(self, uid):
        """{'<table>.<column>': how many rows name uid there}, for every listed column."""
        from fireshare import account_rows, trash
        with trash.included():
            return {account_rows._name(column): column.class_.query.filter(column == uid).count()
                    for column, _ in account_rows._references()}

    def rows(self):
        from fireshare import account_rows, db, trash
        tables = {column.class_ for column, _ in account_rows._references()}
        with trash.included():
            return {model.__tablename__: db.session.query(model).count() for model in tables}

    def test_every_column_that_names_an_account_is_listed(self):
        from fireshare import account_rows, db
        listed = {account_rows._name(column) for column, _ in account_rows._references()}
        in_the_models = {f'{table.name}.{column.name}' for table in db.metadata.tables.values()
                         for column in table.columns
                         for key in column.foreign_keys if key.target_fullname == 'user.id'}
        self.assertEqual(listed, in_the_models)
        # A column that is cleared has to take an empty value.
        for column, action in account_rows._references():
            if action == account_rows.CLEAR:
                self.assertTrue(column.property.columns[0].nullable, account_rows._name(column))

    def test_the_sweep_clears_what_names_an_account_that_is_gone_and_nothing_else(self):
        from fireshare import account_rows, db
        from fireshare.models import LiveBroadcast, LiveChatRestriction, User
        owner = User.query.filter_by(username='owner').one().id
        self.add_rows(owner, 'a')
        self.add_rows(GONE, 'b')
        before = self.rows()
        kept = self.naming(owner)

        with self.assertLogs('fireshare', level='INFO') as log:
            cleared = account_rows.sweep()
        self.assertEqual(cleared, 32)
        self.assertIn('Cleared 32 row(s) that named deleted accounts', '\n'.join(log.output))
        self.assertIn('upload_token.user_id (1)', '\n'.join(log.output))

        # All that still names it is the two streams not finished yet: the live
        # service finds their recordings by the account's id.
        left = {name: count for name, count in self.naming(GONE).items() if count}
        self.assertEqual(left, {'live_broadcast.user_id': 2})
        self.assertEqual({b.id for b in LiveBroadcast.query.filter_by(user_id=GONE)},
                         {'live-b', 'processing-b'})
        self.assertEqual(self.naming(owner), kept)
        # Rows that were the account's own are gone; the rest stay, with nobody named.
        after = self.rows()
        gone = {name: before[name] - after[name] for name in before if before[name] != after[name]}
        self.assertEqual(gone, {'collection_member': 1, 'video_watch': 1, 'upload_token': 1,
                                'live_channel': 1, 'live_chat_restriction': 1, 'video_reaction': 1,
                                'share_link': 1, 'app_capture': 1, 'app_session': 1, 'server_invite': 1,
                                'server_invite_use': 1, 'room_reaction': 1, 'room_read': 1,
                                'private_device': 1, 'private_mail': 1, 'private_person': 1})
        self.assertIsNone(db.session.get(LiveBroadcast, 'ready-b').user_id)
        self.assertEqual([(r.ip, r.created_by) for r in LiveChatRestriction.query.filter_by(ip='10.0.0.98')],
                         [('10.0.0.98', None)])

        # Once those streams are finished, the next start clears them too.
        LiveBroadcast.query.filter_by(user_id=GONE).update({'status': 'ready'})
        db.session.commit()
        self.assertEqual(account_rows.sweep(), 2)
        self.assertEqual(account_rows.sweep(), 0)
        self.assertEqual(self.naming(owner), kept)

    def test_a_database_with_no_accounts_is_left_alone(self):
        from fireshare import account_rows, db
        from fireshare.models import User
        self.add_rows(GONE, 'b')
        User.query.delete()
        db.session.commit()
        before = self.naming(GONE)
        self.assertEqual(account_rows.sweep(), 0)
        self.assertEqual(self.naming(GONE), before)

    def test_forgetting_an_account_clears_its_rows_only(self):
        from fireshare import account_rows, db
        from fireshare.models import User
        owner = User.query.filter_by(username='owner').one().id
        self.add_rows(owner, 'a')
        self.add_rows(GONE, 'b')
        kept = self.naming(owner)
        counts = account_rows.forget(GONE)
        db.session.commit()
        self.assertEqual(counts['video.uploaded_by'], 1)
        self.assertEqual(counts['live_broadcast.user_id'], 3)
        self.assertEqual(set(self.naming(GONE).values()), {0})
        self.assertEqual(self.naming(owner), kept)

    def test_an_account_named_demo_is_kept_at_start(self):
        # Demo mode, now gone, deleted any member with this name on every start.
        from fireshare import db
        from fireshare.models import User
        db.session.add(User(username='demo', admin=False, password='x'))
        db.session.commit()
        db.session.remove()
        self.make_app()
        self.assertIsNotNone(User.query.filter_by(username='demo').first())
