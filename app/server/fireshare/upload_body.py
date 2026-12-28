"""Turning away an upload that is too big before any of its body is read.

The first use of request.files or request.form reads the whole body, and Werkzeug saves
each file over 500 KB in it to the temp folder, on the server's own disk. The checks on
the file itself (upload_limits, user_storage, storage_usage) can only run after that, by
when a body of any size has been written there. So every route that takes a file calls one
of the functions here first, once it knows the caller may upload:

* library(), for a file sent whole, and library(parts=True) for one part of a file;
* images(), for the image routes, which take several files in one request;
* at_most(), for a picture with a size limit of its own, such as an avatar.

Each goes by Content-Length, and ends the request with the same answer the later check
gives. Content-Length also counts the form's other fields, so a body gets FORM_BYTES on
top of the limit: the checks on the file still decide the last of it. A body sent without
a length is checked as it arrives instead, and stopped once it is over.
"""
import tempfile

from flask import Request, abort, request

from . import chunked_upload, storage_usage, upload_limits, user_storage

# What a body may hold besides its files: the other fields, and what separates them.
FORM_BYTES = 1024 * 1024
# A file up to this size stays in memory (werkzeug.formparser.default_stream_factory).
_IN_MEMORY = 500 * 1024
# How often a body without a length is checked. Each check looks at the disk and the quotas.
_CHECK_EVERY = 16 * 1024 * 1024
_READ = 64 * 1024


class _LimitedFile(tempfile.SpooledTemporaryFile):
    """Where Werkzeug saves one uploaded file, which ends the request once the file is
    larger than uploads may be."""

    def __init__(self, name):
        super().__init__(max_size=_IN_MEMORY, mode='rb+')
        self._name = name
        self._size = 0

    def write(self, data):
        self._size += len(data)
        _refuse(upload_limits.check_size(self._size, self._name))
        return super().write(data)


class UploadRequest(Request):
    """Flask's request, which can hold each file in it to MAX_UPLOAD_SIZE_GB as it is
    read, for a body whose length doesn't say how large any one file is."""

    limit_each_file = False

    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        if self.limit_each_file:
            file = _LimitedFile(filename)
        else:
            file = super()._get_file_stream(total_content_length, content_type, filename, content_length)
        self.__dict__.setdefault('_received', []).append(file)
        return file

    def _load_form_data(self):
        try:
            super()._load_form_data()
        except BaseException:
            # The error holds on to what was read so far until it is garbage collected,
            # and the disk space with it.
            for file in self.__dict__.get('_received', ()):
                file.close()
            raise


class _CheckedInput:
    """The body of a request without a length, checked as it is read."""

    def __init__(self, stream, check, every):
        self._stream = stream
        self._check = check
        self._every = every
        self._read = 0
        self._next = every

    def read(self, size=-1):
        if size is None or size < 0:
            # Not a file: those are read a little at a time. This would be held in memory.
            data = self._stream.read(FORM_BYTES + 1)
            if len(data) > FORM_BYTES:
                abort(413)
            return data
        data = self._stream.read(size)
        self._read += len(data)
        if self._read >= self._next:
            self._next = self._read + self._every
            _refuse(self._check(max(0, self._read - FORM_BYTES), self._read))
        return data


def _refuse(response):
    if response is not None:
        abort(response)


def _admit(check, every=_CHECK_EVERY):
    """End the request if check(size, arrived) returns a Response: size is the least its
    files can hold, and arrived how much of the body has been read already."""
    length = request.content_length
    if length is None:
        request.environ['wsgi.input'] = _CheckedInput(request.environ['wsgi.input'], check, every)
    else:
        _refuse(check(max(0, length - FORM_BYTES), 0))


def _check_disks(size, arrived, directories):
    """A 507 Response when the disk can't take a file of this size, else None.

    The file is written twice: to the temp folder as it arrives, then where it is kept,
    which is one of `directories`. When both are on one disk it needs room for the two.
    """
    to_come = max(0, size - arrived) if size > _IN_MEMORY else 0
    temp = tempfile.gettempdir()
    temp_space = upload_limits.disk_space(temp)
    if size > _IN_MEMORY and temp_space:
        # A temp folder may be a small disk of its own, which SPARE_BYTES would rule out.
        full = upload_limits.check_disk(to_come, temp, spare=min(upload_limits.SPARE_BYTES, temp_space[0] // 10))
        if full:
            return full
    refused = None
    for directory in directories:
        # A container's folders are separate mounts of what is often one disk, so
        # that is told by its size and free space, not by its device number.
        shared = upload_limits.disk_space(directory) == temp_space
        refused = upload_limits.check_disk(size + (to_come if shared else 0), directory)
        if refused is None:
            return None
    return refused


def _check_room(size, arrived, directories):
    return (_check_disks(size, arrived, directories)
            or user_storage.check_room(size) or storage_usage.check_room(size))


def library(*directories, parts=False, default_folder=None):
    """Check a request that brings one file, or with parts one part of a file, to be kept
    in one of `directories` (the media folders). default_folder is where in them the
    parts go when the form names no folder."""
    def check(size, arrived):
        refused = upload_limits.check_size(size) or _check_room(size, arrived, directories)
        if refused is None or not parts or refused.status_code == 413:
            return refused
        # A part sent again replaces the one already here and may need no more room.
        # Which part this is, only the form says, so allow for the largest there is.
        here = chunked_upload.largest_part(directories, default_folder)
        return _check_room(max(0, size - here), arrived, directories) if here else refused

    _admit(check)


def images(directory):
    """Check a request that brings any number of images to be kept in `directory`. The
    length says whether there is room for them together, but not how large each one is:
    that is checked as they are read."""
    request.limit_each_file = True
    _admit(lambda size, arrived: _check_room(size, arrived, (directory,)))


def at_most(limit, refusal):
    """Check a request whose files may hold `limit` bytes together. refusal() is the
    Response for a larger one."""
    _admit(lambda size, arrived: refusal() if size > limit else None, every=_READ)
