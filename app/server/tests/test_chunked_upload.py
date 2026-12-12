"""Tests for chunked uploads whose parts arrive in any order, several at once.

Run from app/server, with the server's requirements installed:

    python -m unittest discover -s tests
"""
import io
import os
import random
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fireshare import chunked_upload as cu


def split(data, size):
    return [data[i:i + size] for i in range(0, len(data), size)]


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def listing(self):
        return sorted(os.listdir(self.dir))


class WritePartTest(TempDirTest):
    def test_writes_the_part_under_its_real_name(self):
        path = cu.write_part(self.dir, 'abc', 3, io.BytesIO(b'hello'))
        self.assertEqual(path, os.path.join(self.dir, 'abc.part0003'))
        self.assertEqual(Path(path).read_bytes(), b'hello')
        self.assertEqual(self.listing(), ['abc.part0003'])

    def test_real_name_appears_only_once_the_part_is_complete(self):
        seen = []

        class Watching(io.BytesIO):
            def read(inner, *args):
                seen.append(os.path.exists(os.path.join(self.dir, 'abc.part0001')))
                return super().read(*args)

        cu.write_part(self.dir, 'abc', 1, Watching(b'x' * (3 * cu.COPY_BUFFER)))
        self.assertTrue(seen)
        self.assertFalse(any(seen), 'the part was visible while it was still being written')

    def test_a_failed_write_leaves_nothing_behind(self):
        class Broken(io.BytesIO):
            def read(self, *args):
                raise OSError('connection reset')

        with self.assertRaises(OSError):
            cu.write_part(self.dir, 'abc', 1, Broken(b'data'))
        self.assertEqual(self.listing(), [])

    def test_a_retry_replaces_the_part(self):
        cu.write_part(self.dir, 'abc', 1, io.BytesIO(b'first'))
        cu.write_part(self.dir, 'abc', 1, io.BytesIO(b'second'))
        self.assertEqual(Path(self.dir, 'abc.part0001').read_bytes(), b'second')


class CompletePartSetTest(TempDirTest):
    def test_none_until_every_part_is_in_whatever_the_order(self):
        for part in (3, 1):
            cu.write_part(self.dir, 'abc', part, io.BytesIO(b'.'))
            self.assertIsNone(cu.complete_part_set(self.dir, 'abc', 3))
        cu.write_part(self.dir, 'abc', 2, io.BytesIO(b'.'))
        self.assertEqual(cu.complete_part_set(self.dir, 'abc', 3),
                         [cu.part_path(self.dir, 'abc', i) for i in (1, 2, 3)])


class AssembleTest(TempDirTest):
    def write_all(self, data, size, check_sum='abc'):
        parts = split(data, size)
        for i, piece in enumerate(parts, start=1):
            cu.write_part(self.dir, check_sum, i, io.BytesIO(piece))
        return len(parts)

    def test_joins_the_parts_in_order_and_removes_them(self):
        data = os.urandom(10_000)
        total = self.write_all(data, 3_000)
        staging = cu.assemble(self.dir, 'abc', total)
        self.assertEqual(staging, cu.staging_path(self.dir, 'abc'))
        self.assertEqual(Path(staging).read_bytes(), data)
        self.assertEqual(self.listing(), ['abc.assembling'])

    def test_another_request_joining_the_set_means_none(self):
        total = self.write_all(b'abcdef', 2)
        Path(cu.staging_path(self.dir, 'abc')).write_bytes(b'in progress')
        self.assertIsNone(cu.assemble(self.dir, 'abc', total))
        self.assertEqual(Path(cu.staging_path(self.dir, 'abc')).read_bytes(), b'in progress')

    def test_a_staging_file_left_by_a_dead_request_is_taken_over(self):
        total = self.write_all(b'abcdef', 2)
        staging = cu.staging_path(self.dir, 'abc')
        Path(staging).write_bytes(b'half')
        old = time.time() - cu.STALE_STAGING_SECONDS - 5
        os.utime(staging, (old, old))
        self.assertEqual(cu.assemble(self.dir, 'abc', total), staging)
        self.assertEqual(Path(staging).read_bytes(), b'abcdef')

    def test_a_set_already_joined_means_none_and_no_staging_file(self):
        # The claim succeeds after the request that joined the set has finished:
        # its parts are gone, so there is nothing left to join.
        self.assertIsNone(cu.assemble(self.dir, 'abc', 3))
        self.assertEqual(self.listing(), [])

    def test_a_failed_join_removes_the_staging_file_and_the_parts(self):
        total = self.write_all(b'abcdef', 2)
        calls = []
        real_copy = shutil.copyfileobj

        def failing_copy(src, dst, length=0):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('disk full')
            return real_copy(src, dst, length)

        with mock.patch.object(cu.shutil, 'copyfileobj', failing_copy):
            with self.assertRaises(OSError):
                cu.assemble(self.dir, 'abc', total)
        self.assertEqual(self.listing(), [])


class ConcurrentUploadTest(TempDirTest):
    """What the endpoints do with every part: write it, then join if the set is complete."""

    def receive(self, check_sum, part, piece, total, results):
        cu.write_part(self.dir, check_sum, part, io.BytesIO(piece))
        if cu.complete_part_set(self.dir, check_sum, total) is None:
            results.append(None)
            return
        results.append(cu.assemble(self.dir, check_sum, total))

    def test_parts_sent_at_once_in_any_order_are_joined_exactly_once(self):
        for attempt in range(25):
            check_sum = f'run{attempt}'
            data = os.urandom(64 * 1024 + attempt)
            pieces = split(data, 4 * 1024)
            order = list(range(1, len(pieces) + 1))
            random.shuffle(order)
            results = []
            barrier = threading.Barrier(len(order))

            def send(part):
                barrier.wait()
                self.receive(check_sum, part, pieces[part - 1], len(pieces), results)

            threads = [threading.Thread(target=send, args=(part,)) for part in order]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            joined = [r for r in results if r]
            self.assertEqual(len(joined), 1, f'attempt {attempt}: joined {len(joined)} times')
            self.assertEqual(Path(joined[0]).read_bytes(), data)
            os.remove(joined[0])
            self.assertEqual(self.listing(), [], f'attempt {attempt} left files behind')

    def test_the_last_two_parts_finishing_together(self):
        # The race parallel uploads make common: both last requests find the set
        # complete, and only one may join it.
        for attempt in range(50):
            check_sum = f'pair{attempt}'
            pieces = [b'a' * 1000, b'b' * 1000, b'c' * 1000, b'd' * 1000]
            for part in (1, 2):
                cu.write_part(self.dir, check_sum, part, io.BytesIO(pieces[part - 1]))
            results = []
            barrier = threading.Barrier(2)

            def send(part):
                barrier.wait()
                self.receive(check_sum, part, pieces[part - 1], 4, results)

            threads = [threading.Thread(target=send, args=(p,)) for p in (3, 4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            joined = [r for r in results if r]
            self.assertEqual(len(joined), 1)
            self.assertEqual(Path(joined[0]).read_bytes(), b''.join(pieces))
            os.remove(joined[0])


class StoreChunkTest(TempDirTest):
    """The browser endpoints' helper, from part to a file under its media name."""

    def setUp(self):
        super().setUp()
        from fireshare.api import upload
        self.upload = upload
        self.paths = {'video': Path(self.dir)}
        patcher = mock.patch.object(upload, 'unique_media_path',
                                    lambda kind, root, directory, name: os.path.join(directory, name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def store(self, part, piece, total, size):
        blob = SimpleNamespace(stream=io.BytesIO(piece))
        return self.upload._store_chunk(self.paths, Path(self.dir), 'abc', part, total, blob, size, 'clip.mp4')

    def test_202_for_each_part_until_the_last_then_the_saved_file(self):
        data = os.urandom(9_000)
        pieces = split(data, 3_000)
        for part in (2, 3):
            save_path, response = self.store(part, pieces[part - 1], 3, len(data))
            self.assertIsNone(save_path)
            self.assertEqual(response.status_code, 202)
        save_path, response = self.store(1, pieces[0], 3, len(data))
        self.assertIsNone(response)
        self.assertEqual(save_path, os.path.join(self.dir, 'clip.mp4'))
        self.assertEqual(Path(save_path).read_bytes(), data)
        self.assertEqual(self.listing(), ['clip.mp4'])

    def test_a_size_mismatch_is_a_500_and_leaves_nothing(self):
        self.store(1, b'abc', 2, 10)
        save_path, response = self.store(2, b'def', 2, 10)
        self.assertIsNone(save_path)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.listing(), [])


if __name__ == '__main__':
    unittest.main()
