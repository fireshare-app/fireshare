"""Upgrading a library from the last release: the newest migration keeps what is there,
makes the tables the models describe, and can be undone.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
from pathlib import Path
from unittest import mock

from apptest import AppTestCase

MIGRATIONS = Path(__file__).resolve().parents[3] / 'migrations'
BEFORE, AFTER = 'h9c0d1e2f3g4', 'a1w8x9y0z1b2'


class MigrationTest(AppTestCase):
    def setUp(self):
        super().setUp()
        # alembic's own logging setup turns every other logger off, for good.
        self._patch(mock.patch('logging.config.fileConfig'))
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        from fireshare import db
        db.session.remove()
        db.drop_all()
        self.db = db

    def migrate(self, action, revision):
        import flask_migrate
        getattr(flask_migrate, action)(directory=str(MIGRATIONS), revision=revision)

    def schema(self):
        """{table: {column: nullable}} and {table: index names}."""
        inspector = self.db.inspect(self.db.engine)
        tables = [t for t in inspector.get_table_names() if t != 'alembic_version']
        return ({t: {c['name']: c['nullable'] for c in inspector.get_columns(t)} for t in tables},
                {t: {i['name'] for i in inspector.get_indexes(t)} for t in tables})

    def test_up_again_and_back(self):
        from sqlalchemy import text
        from fireshare.models import Image, Video, VideoInfo
        self.migrate('upgrade', BEFORE)
        # The app adds this column itself when it starts (create_app); no migration does.
        with self.db.engine.begin() as connection:
            connection.execute(text('ALTER TABLE video_info ADD COLUMN password_hash VARCHAR(256)'))
        before = self.schema()
        with self.db.engine.begin() as connection:
            connection.execute(text("INSERT INTO video (video_id, extension, path, available) VALUES ('v', '.mp4', 'a/v.mp4', 1)"))
            connection.execute(text("INSERT INTO video_info (video_id, title, private) VALUES ('v', 'Kept', 1)"))
            connection.execute(text("INSERT INTO image (image_id, extension, path, available) VALUES ('i', '.png', 'i.png', 1)"))
        self.migrate('upgrade', AFTER)
        video = Video.query.one()
        self.assertEqual((video.info.title, video.deleted_at, video.source_kind), ('Kept', None, None))
        self.assertEqual((Image.query.count(), VideoInfo.query.one().comments_off), (1, False))
        self.db.session.remove()

        # What it touched is as the models say, column by column.
        columns, indexes = self.schema()
        changed = [t for t in columns if columns[t] != before[0].get(t)]
        self.assertEqual(len(changed), 39)
        for name in changed:
            table = self.db.metadata.tables[name]
            self.assertEqual(set(columns[name]), {c.name for c in table.columns}, name)
            new = set(columns[name]) - set(before[0].get(name, {}))
            self.assertEqual({c: columns[name][c] for c in new}, {c: table.c[c].nullable for c in new}, name)
            wanted = {i.name for i in table.indexes if {c.name for c in i.columns} & new}
            self.assertLessEqual(wanted, indexes[name], name)

        # Over a database that has it all already, as one made by create_all does.
        self.migrate('stamp', BEFORE)
        self.migrate('upgrade', AFTER)
        self.assertEqual(self.schema(), (columns, indexes))

        self.migrate('downgrade', BEFORE)
        self.assertEqual(self.schema(), before)
        with self.db.engine.connect() as connection:
            self.assertEqual(connection.execute(text('SELECT title FROM video_info')).scalar(), 'Kept')

    def test_reactions_pins_and_the_chat_only_mark(self):
        self.migrate('upgrade', 'o6j7k8l9m0n1')
        before = self.schema()
        self.migrate('upgrade', 'q8l9m0n1o2p3')
        columns, indexes = self.schema()
        table = self.db.metadata.tables['room_reaction']
        self.assertEqual(columns['room_reaction'], {c.name: c.nullable for c in table.c})
        self.assertEqual(indexes['room_reaction'], {i.name for i in table.indexes})
        self.assertTrue(columns['room_message']['pinned_at'])
        self.assertEqual([columns[t]['chat_only'] for t in ('video_info', 'image_info')], [False, False])
        self.migrate('downgrade', 'o6j7k8l9m0n1')
        self.assertEqual(self.schema()[0], before[0])

    def test_a_room_messages_id_is_never_given_out_again(self):
        from sqlalchemy import text

        def add(connection):
            connection.execute(text("INSERT INTO room_message (room_id, name, text, created_at, deleted) "
                                    "VALUES (1, 'o', 'hi', '2026-01-01 00:00:00', 0)"))
            return connection.execute(text('SELECT id, text FROM room_message')).all()
        self.migrate('upgrade', 's0n1o2p3q4r5')
        before = self.schema()
        with self.db.engine.begin() as connection:
            self.assertEqual(add(connection), [(1, 'hi')])
        for _ in range(2):  # and over a table that is so already
            self.migrate('upgrade', 't1o2p3q4r5s6')
            self.assertEqual(self.schema(), before)
            self.migrate('stamp', 's0n1o2p3q4r5')
        with self.db.engine.begin() as connection:
            self.assertEqual(connection.execute(text('SELECT id FROM room_message')).all(), [(1,)])
            connection.execute(text('DELETE FROM room_message'))
            self.assertEqual(add(connection), [(2, 'hi')])
        self.migrate('stamp', 't1o2p3q4r5s6')
        self.migrate('downgrade', 's0n1o2p3q4r5')
        self.assertEqual(self.schema(), before)

    def test_nobody_loses_what_hearths_permissions_were_split_from(self):
        import json
        from sqlalchemy import text
        was = {'plain': ['upload'], 'member': ['share_screen', 'upload', 'use_rooms'], 'livemod': ['moderate_live_chat'],
               'mod': ['moderate_live_chat', 'use_rooms'], 'manager': ['invite_people', 'manage_rooms']}
        gets = {'member': ['private_messages', 'use_voice', 'write_in_rooms'],
                'mod': ['moderate_rooms', 'private_messages', 'use_voice', 'write_in_rooms'],
                'manager': ['manage_hearth', 'permanent_invites']}
        self.migrate('upgrade', 'w4r5s6t7u8v9')
        with self.db.engine.begin() as connection:
            for i, (name, permissions) in enumerate(was.items(), 1):
                p = json.dumps(permissions)
                connection.execute(text('INSERT INTO "user" (id, username, admin, permissions) VALUES (:i, :n, 0, :p)'), {'i': i, 'n': name, 'p': p})
                connection.execute(text('INSERT INTO server_invite (id, code_hash, created_by, permissions, uses, max_uses, created_at, expires_at) '
                                        "VALUES (:i, :n, 1, :p, 0, 1, '2026-01-01 00:00:00', '9999-01-01 00:00:00')"), {'i': i, 'n': name, 'p': p})
            connection.execute(text('INSERT INTO "user" (id, username, admin, permissions) VALUES (8, \'none\', 1, NULL), (9, \'odd\', 0, \'x\')'))

        def now(table, name):
            with self.db.engine.connect() as connection:
                return {n: p if n in ('none', 'odd') else json.loads(p)
                        for n, p in connection.execute(text(f'SELECT {name}, permissions FROM "{table}"'))}
        wanted = {name: sorted(p + gets.get(name, [])) for name, p in was.items()}
        for _ in range(2):  # and again over what has them already
            self.migrate('upgrade', 'x5t6u7v8w9y0')
            self.assertEqual(now('server_invite', 'code_hash'), wanted)
            self.assertEqual(now('user', 'username'), wanted | {'none': None, 'odd': 'x'})
            self.migrate('stamp', 'w4r5s6t7u8v9')
        self.migrate('stamp', 'x5t6u7v8w9y0')
        self.migrate('downgrade', 'w4r5s6t7u8v9')
        self.assertEqual(now('server_invite', 'code_hash'), was)

    def test_private_messages(self):
        names = {'private_device', 'private_key', 'private_mail', 'private_person'}
        files = {'files', 'file', 'fetched', 'ix_private_mail_file'}  # came later
        self.migrate('upgrade', 'r9m0n1o2p3q4')
        before = self.schema()
        self.migrate('upgrade', 's0n1o2p3q4r5')
        columns, indexes = self.schema()
        self.assertEqual(set(columns) - set(before[0]), names)
        self.assertTrue(columns['user']['private_from'])
        for name in names:
            table = self.db.metadata.tables[name]
            self.assertEqual(columns[name], {c.name: c.nullable for c in table.c if c.name not in files}, name)
            self.assertEqual(indexes[name], {i.name for i in table.indexes} - files, name)
            inspector = self.db.inspect(self.db.engine)
            self.assertEqual({(k['constrained_columns'][0], k['referred_table'], k['options'].get('ondelete'))
                              for k in inspector.get_foreign_keys(name)},
                             {(k.parent.name, k.column.table.name, k.ondelete) for k in table.foreign_keys}, name)
            self.assertEqual({(u['name'], tuple(u['column_names'])) for u in inspector.get_unique_constraints(name)},
                             {(u.name, tuple(c.name for c in u.columns)) for u in table.constraints
                              if isinstance(u, self.db.UniqueConstraint)}, name)
        self.migrate('stamp', 'r9m0n1o2p3q4')
        self.migrate('upgrade', 's0n1o2p3q4r5')
        self.assertEqual(self.schema(), (columns, indexes))
        self.migrate('downgrade', 'r9m0n1o2p3q4')
        self.assertEqual(self.schema(), before)

    def test_files_in_private_messages(self):
        self.migrate('upgrade', 'v3q4r5s6t7u8')
        before = self.schema()
        run = lambda sql: self.db.session.execute(self.db.text(sql))
        run("INSERT INTO private_device (user_id, name, curve, ed, sig, fallback, approvals, created_at, seen_at) "
            "VALUES (1, 'PC', 'c', 'e', 's', '{}', '[]', '2026-01-01', '2026-01-01')")
        run("INSERT INTO private_mail (to_device, to_user, from_user, from_device, uid, kind, body, size, state, created_at) "
            "VALUES (1, 1, 1, 1, 'u', 0, 'b', 1, 'waiting', '2026-01-01')")
        self.db.session.commit()
        for _ in range(2):  # and over tables that are so already
            self.migrate('upgrade', 'w4r5s6t7u8v9')
            columns, indexes = self.schema()
            for name in ('private_device', 'private_mail', 'private_file', 'private_traffic'):
                table = self.db.metadata.tables[name]
                self.assertEqual(columns[name], {c.name: c.nullable for c in table.c}, name)
                self.assertEqual(indexes[name], {i.name for i in table.indexes}, name)
            self.migrate('stamp', 'v3q4r5s6t7u8')
        self.assertEqual(run('SELECT files FROM private_device').all(), [(0,)])
        self.assertEqual(run('SELECT file, fetched FROM private_mail').all(), [(None, 0)])
        # A number is still never given out twice.
        self.assertIn('AUTOINCREMENT', run("SELECT sql FROM sqlite_master WHERE name = 'private_mail'").scalar())
        self.db.session.remove()
        self.migrate('stamp', 'w4r5s6t7u8v9')
        self.migrate('downgrade', 'v3q4r5s6t7u8')
        self.assertEqual(self.schema(), before)

    def test_the_settings_of_game_capture(self):
        self.migrate('upgrade', 'u2p3q4r5s6t7')
        before = self.schema()
        self.migrate('upgrade', 'v3q4r5s6t7u8')
        table = self.db.metadata.tables['app_capture']
        self.assertEqual(self.schema()[0]['app_capture'], {c.name: c.nullable for c in table.c})
        self.migrate('downgrade', 'u2p3q4r5s6t7')
        self.assertEqual(self.schema()[0], before[0])

    def test_permanent_invites(self):
        self.migrate('upgrade', 't1o2p3q4r5s6')
        before = self.schema()
        add = lambda sql: self.db.session.execute(self.db.text('INSERT INTO server_invite (code_hash, created_by, uses, max_uses, created_at, expires_at' + sql))
        add(") VALUES ('a', 1, 0, 5, '2026-01-01', '2026-01-02')")
        self.db.session.commit()
        self.migrate('upgrade', 'u2p3q4r5s6t7')
        table = self.db.metadata.tables['server_invite']
        columns, indexes = self.schema()
        self.assertEqual(columns['server_invite'], {c.name: c.nullable for c in table.c})
        self.assertEqual(indexes['server_invite'], {i.name for i in table.indexes})
        add(", link) VALUES ('b', 1, 0, 5, '2026-01-01', '9999-01-01', 'crew')")
        self.db.session.commit()
        self.migrate('downgrade', 't1o2p3q4r5s6')
        self.assertEqual(self.schema(), before)
        left = self.db.session.execute(self.db.text('SELECT code_hash FROM server_invite')).all()
        self.db.session.commit()
        self.assertEqual([x[0] for x in left], ['a'])

    def test_the_desktop_apps_tables(self):
        """Its migration makes exactly what the models say, over a database that has them
        or not, and leaves nothing when it is undone."""
        names = {'app_session', 'server_invite', 'server_invite_use', 'room', 'room_message', 'room_read'}
        self.migrate('upgrade', 'm4h5i6j7k8l9')
        before = self.schema()
        self.migrate('upgrade', 'n5i6j7k8l9m0')
        columns, indexes = self.schema()
        self.assertEqual(set(columns) - set(before[0]), names)
        later = {('room_message', 'pinned_at'), ('server_invite', 'link')}  # by migrations after it
        for name in names:
            table = self.db.metadata.tables[name]
            self.assertEqual(columns[name], {c.name: c.nullable for c in table.c if (name, c.name) not in later}, name)
            made = [i for i in table.indexes if not any((name, c.name) in later for c in i.columns)]
            self.assertEqual(indexes[name], {i.name for i in made}, name)
            inspector = self.db.inspect(self.db.engine)
            self.assertEqual({(k['constrained_columns'][0], k['referred_table'], k['options'].get('ondelete'))
                              for k in inspector.get_foreign_keys(name)},
                             {(k.parent.name, k.column.table.name, k.ondelete) for k in table.foreign_keys}, name)
            self.assertEqual({i['name'] for i in inspector.get_indexes(name) if i['unique']},
                             {i.name for i in made if i.unique}, name)
        self.migrate('stamp', 'm4h5i6j7k8l9')
        self.migrate('upgrade', 'n5i6j7k8l9m0')
        self.assertEqual(self.schema(), (columns, indexes))
        self.migrate('downgrade', 'm4h5i6j7k8l9')
        self.assertEqual(self.schema(), before)
