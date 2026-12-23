"""The editor's render jobs: their steps, their progress, and the queue they wait in.

A job is one "Save & render" (models.EditRender). Its steps and status live in the
database, where any worker can read them; the progress of the step running changes
twice a second, so it is written to a small file beside the data instead of
committing a row that often.

Renders run one at a time across the server's workers: each job's thread holds an
flock (util.video_lock on QUEUE_LOCK) for as long as it runs, and the others wait on
it in order of arrival.
"""
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import db, logger, video_edit
from .models import EditRender, Video

# The name of the lock the render queue waits on.
QUEUE_LOCK = 'edit-render-queue'

# How long a cancel or a newer render takes to reach a running job, at most.
_STATUS_CHECK_SECONDS = 2


def _progress_dir(app):
    return Path(app.config['DATA_DIRECTORY']) / 'renders'


def progress_path(app, job_id):
    return _progress_dir(app) / f'{job_id}.json'


def read_progress(app, job_id):
    try:
        return json.loads(progress_path(app, job_id).read_text())
    except (OSError, ValueError):
        return None


def clear_progress(app, job_id):
    try:
        progress_path(app, job_id).unlink()
    except OSError:
        pass


def step(key, label, status='queued', detail=None):
    return {'key': key, 'label': label, 'status': status, 'seconds': None, 'detail': detail}


def create(video_id, user_id, spec_json, tonemap, encoder, steps, details_saved=False,
           output='replace', results=None):
    """A new queued job. Any job still queued or running that replaces the same video is
    cancelled by one that does too: the newer edit replaces it, as a second save replaced
    the first. Ones making new videos all run. Finished ones are put away, so neither the
    editor nor the tray offers a version the video no longer plays."""
    for older in EditRender.query.filter(EditRender.video_id == video_id,
                                         EditRender.dismissed.is_(False)).all():
        if older.status in EditRender.ACTIVE:
            if output != 'replace' or older.output != 'replace':
                continue
            older.status = 'cancelled'
            older.error = 'Replaced by a newer render'
            older.finished_at = datetime.utcnow()
        older.dismissed = True
    if details_saved:
        steps = [step('save', 'Saved details, tags and access', 'done')] + steps
        steps[0]['seconds'] = 0.1
    job = EditRender(video_id=video_id, user_id=user_id, status='queued', spec=spec_json, tonemap=tonemap,
                     encoder=encoder, steps=json.dumps(steps), created_at=datetime.utcnow(), worker=os.getpid(),
                     output=output, results=json.dumps(results) if results else None)
    db.session.add(job)
    db.session.commit()
    return job


# ── Jobs whose thread is gone ─────────────────────────────────────────────────
#
# A job's thread lives in the web worker that queued it. When that worker is recycled
# (gunicorn's max_requests) or the server restarts, the thread goes with it and the job
# would say queued or running for ever. reap finds those within a run, by the worker's
# pid; recover_interrupted, at server start, fails every one left from the last run,
# whose pids may since belong to new workers.

def _alive(pid):
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False
    return True


def _went_live(job):
    """Whether the job had put its new cut in place before it stopped: its render step
    was done (the step ends with the old cut replaced), or a step after it had started."""
    steps = json.loads(job.steps) if job.steps else []
    return any((s['key'] == 'render' and s['status'] == 'done')
               or (s['key'] in ('tonemap', 'poster', 'copies') and s['status'] != 'queued') for s in steps)


def _interrupt(app, job, why):
    job.status = 'failed'
    job.finished_at = datetime.utcnow()
    if job.output != 'replace':
        # The videos it had already made are in the library, and stay.
        results = json.loads(job.results) if job.results else []
        for r in results:
            if r['status'] != 'done':
                r['status'] = 'failed'
        job.results = json.dumps(results)
        job.error = f'{why} before this finished.'
        steps = json.loads(job.steps) if job.steps else []
        for s in steps:
            if s['status'] == 'running':
                s['status'] = 'failed'
        job.steps = json.dumps(steps)
        clear_progress(app, job.id)
        remove_working_files(app, job.id)
        return
    job.error = (f'{why} after the new cut went live. Its copies may be missing; the next scan makes them.'
                 if _went_live(job) else f'{why} before this finished. Nothing changed.')
    steps = json.loads(job.steps) if job.steps else []
    for s in steps:
        if s['status'] == 'running':
            s['status'] = 'failed'
    job.steps = json.dumps(steps)
    clear_progress(app, job.id)
    _drop_staging(app, job.video_id)


def _drop_staging(app, video_id):
    """The half-written render a stopped job leaves beside the video's files."""
    try:
        (app.config['PATHS']['processed'] / 'derived' / video_id / f'{video_id}-edit.partial.mp4').unlink(missing_ok=True)
    except (OSError, KeyError):
        pass


def working_file(app, job_id, number=0):
    """Where a job making a new video writes it: outside the library, on the disk the
    processed files are on, in a folder nothing is served from."""
    return Path(app.config['PATHS']['processed']) / 'editor' / 'renders' / f'{job_id}-{number}.mp4'


def remove_working_files(app, job_id):
    folder = working_file(app, job_id).parent
    try:
        for path in folder.glob(f'{job_id}-*'):
            path.unlink(missing_ok=True)
    except OSError as ex:
        logger.debug(f'Could not clear the files of render {job_id}: {ex}')


def reap(app):
    """Fail the queued and running jobs whose worker has gone. Called before the jobs
    are read, so the editor, the tray and the queue never wait on one."""
    dead = [job for job in EditRender.query.filter(EditRender.status.in_(EditRender.ACTIVE)).all()
            if job.worker and not _alive(job.worker)]
    for job in dead:
        logger.warning(f'Render {job.id} of video {job.video_id} lost its worker (pid {job.worker})')
        _interrupt(app, job, 'The server stopped this render')
    if dead:
        db.session.commit()


def recover_interrupted(app, before):
    """At server start: fail every job queued or running from before it, created before
    `before`, whose threads went with the last run."""
    stale = EditRender.query.filter(EditRender.status.in_(EditRender.ACTIVE), EditRender.created_at < before).all()
    for job in stale:
        _interrupt(app, job, 'The server restarted')
    if stale:
        db.session.commit()
        logger.info(f'Failed {len(stale)} render(s) the last server run left unfinished')


def queue_position(job):
    """How many renders are ahead of a queued job (0: it is next or running)."""
    if job.status != 'queued':
        return 0
    return EditRender.query.filter(EditRender.status.in_(EditRender.ACTIVE), EditRender.id < job.id).count()


def to_json(job, app, with_log=False):
    video = Video.query.filter_by(video_id=job.video_id).first()
    info = video.info if video else None
    data = {
        'id': job.id,
        'video_id': job.video_id,
        'title': info.title if info else None,
        'output': job.output,
        'results': _results_json(job),
        'status': job.status,
        'tonemap': job.tonemap,
        'encoder': job.encoder,
        'steps': json.loads(job.steps) if job.steps else [],
        # The edit it renders, for the editor to show while it runs or after it failed.
        'edit': video_edit.load(job.spec) if job.spec else None,
        'progress': (read_progress(app, job.id) if job.status == 'running' else None)
        or (json.loads(job.progress) if job.progress else None),
        'error': job.error,
        'summary': json.loads(job.summary) if job.summary else None,
        'dismissed': job.dismissed,
        'queue_position': queue_position(job),
        'created_at': _iso(job.created_at),
        'started_at': _iso(job.started_at),
        'finished_at': _iso(job.finished_at),
    }
    if with_log:
        data['log'] = job.log
    return data


def _results_json(job):
    """The videos a job makes, each with whether it is still in the library."""
    results = json.loads(job.results) if job.results else []
    made = [r['video_id'] for r in results if r.get('video_id')]
    there = {row[0] for row in db.session.query(Video.video_id).filter(Video.video_id.in_(made))} if made else set()
    return [{**r, 'gone': bool(r.get('video_id')) and r['video_id'] not in there} for r in results]


def _iso(value):
    # Stored as naive UTC; said so, so the browser shows local times.
    return value.isoformat() + 'Z' if value else None


class Tracker:
    """A job's thread's handle on it. Every method takes its own app context, so it can
    be called from any point of the thread."""

    def __init__(self, app, job_id):
        self.app = app
        self.job_id = job_id
        self._status = None
        self._checked = 0
        self._step_started = {}
        self._last_progress_write = 0
        self._log = []
        self.live = False  # the new cut is in place: a stop from here leaves it so

    def _job(self):
        return db.session.get(EditRender, self.job_id)

    def _update(self, change):
        with self.app.app_context():
            job = self._job()
            if job is None:
                return None
            change(job)
            db.session.commit()
            self._status = job.status
            return job.status

    def status(self, fresh=False):
        """The job's status, read from the database at most every couple of seconds."""
        now = time.time()
        if fresh or self._status is None or now - self._checked >= _STATUS_CHECK_SECONDS:
            self._checked = now
            with self.app.app_context():
                job = self._job()
                self._status = job.status if job else 'cancelled'
        return self._status

    def stopped(self):
        """Whether the job was cancelled, or replaced by a newer one."""
        return self.status() == 'cancelled'

    def begin(self):
        """Start running. False when the job was cancelled while it waited."""
        def change(job):
            if job.status == 'queued':
                job.status = 'running'
                job.started_at = datetime.utcnow()
        return self._update(change) == 'running'

    def _set_step(self, key, **fields):
        def change(job):
            steps = json.loads(job.steps) if job.steps else []
            for s in steps:
                if s['key'] == key:
                    s.update(fields)
                    break
            else:
                steps.append({**step(key, fields.get('label', key)), **fields})
            job.steps = json.dumps(steps)
        self._update(change)

    def set_result(self, number, **fields):
        """Note how one of the videos the job makes is getting on."""
        def change(job):
            results = json.loads(job.results) if job.results else []
            results[number].update(fields)
            job.results = json.dumps(results)
        self._update(change)

    def results(self):
        with self.app.app_context():
            job = self._job()
            return json.loads(job.results) if job and job.results else []

    def step_status(self, key):
        with self.app.app_context():
            job = self._job()
            for s in json.loads(job.steps) if job and job.steps else []:
                if s['key'] == key:
                    return s['status']
        return None

    @contextmanager
    def step(self, key, label=None, detail=None):
        """Run the block as step key: running while it runs, done after it, failed when
        it raises. A step already done is left as it is (the edit's render checks the
        original before the rebuild that follows it would again)."""
        if self.step_status(key) == 'done':
            yield
            return
        started = time.time()
        self._step_started[key] = started
        # started (epoch seconds) lets the editor count a running step's time.
        fields = {'status': 'running', 'detail': detail, 'started': round(started, 1)}
        if label:
            fields['label'] = label
        self._set_step(key, **fields)
        try:
            yield
        except Exception:
            self._set_step(key, status='failed', seconds=round(time.time() - started, 1))
            raise
        else:
            if self.step_status(key) == 'running':
                stopped = self.status(fresh=True) == 'cancelled'
                self._set_step(key, status='cancelled' if stopped else 'done',
                               seconds=round(time.time() - started, 1))
        finally:
            self._clear_live_progress()

    def fail_step(self, key, detail=None):
        started = self._step_started.get(key)
        self._set_step(key, status='failed', detail=detail,
                       seconds=round(time.time() - started, 1) if started else None)

    def set_step(self, key, **fields):
        self._set_step(key, **fields)

    def skip_step(self, key):
        def change(job):
            steps = json.loads(job.steps) if job.steps else []
            job.steps = json.dumps([s for s in steps if s['key'] != key])
        self._update(change)

    def progress(self, value):
        """The running step's progress (run_ffmpeg_with_progress's listener)."""
        now = time.time()
        if now - self._last_progress_write < 0.5 and value.get('percent', 0) < 100:
            return
        self._last_progress_write = now
        path = progress_path(self.app, self.job_id)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(value))
            os.replace(tmp, path)
        except OSError as ex:
            logger.debug(f'Could not write the progress of render {self.job_id}: {ex}')

    def _clear_live_progress(self):
        clear_progress(self.app, self.job_id)
        self._last_progress_write = 0

    def keep_log(self, returncode, lines):
        """run_ffmpeg_with_progress's finish listener: the end of a failed run's output."""
        if returncode != 0:
            self._log = list(lines)

    def last_error_line(self):
        for line in reversed(self._log):
            text = line.strip()
            if text and not text.startswith(('frame=', 'size=')):
                return text[:300]
        return None

    def save_render_progress(self, value):
        """Keep the render step's last progress (frames, speed) for the done summary."""
        def change(job):
            job.progress = json.dumps(value)
        self._update(change)

    def finish(self, status, error=None, summary=None):
        """End the job, unless it was cancelled or replaced already, which is final; a
        cancel that came after the new cut went live notes that it is live."""
        def change(job):
            job.finished_at = job.finished_at or datetime.utcnow()
            if self._log and status == 'failed':
                job.log = '\n'.join(self._log)[-8000:]
            if job.status == 'cancelled':
                if self.live and job.error != 'Replaced by a newer render':
                    job.error = 'Stopped after the new cut went live. The steps after it were not run.'
                return
            job.status = status
            if error is not None:
                job.error = error[:512]
            if summary is not None:
                job.summary = json.dumps(summary)
        self._update(change)
        self._clear_live_progress()
