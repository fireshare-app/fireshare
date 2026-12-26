from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from sqlalchemy.pool import StaticPool

import logging
import os
import threading
from subprocess import Popen, TimeoutExpired

logger = logging.getLogger('fireshare')
logger.setLevel(logging.DEBUG)

# How long a scheduled scan's videos wait for its images. Looking over images that
# haven't changed takes a second or two; an import of thousands of new ones carries on
# beside the video scan rather than holding it up.
IMAGE_SCAN_WAIT_SECONDS = 60

def fireshare_scan():
    """Start the image scan, then the video scan once it ends. Each is a whole copy of
    the app in memory, so running them together took twice as much every few minutes.
    Images go first because the video scan may go on to transcode for hours."""
    logger.info('Starting scheduled scan...')
    # In a thread of its own, not the scheduler's: those are joined when the web worker
    # exits, which would hold up its restart. Should the worker exit during the wait,
    # the videos are left for the next scheduled scan.
    threading.Thread(target=_scan_images_then_videos, name='scheduled-scan', daemon=True).start()

def _scan_images_then_videos():
    try:
        Popen(["fireshare", "scan-images"], shell=False).wait(timeout=IMAGE_SCAN_WAIT_SECONDS)
    except TimeoutExpired:
        logger.debug('The image scan is still running; starting the video scan beside it')
    except OSError as e:
        logger.error(f'Could not start the image scan: {e}')
    Popen(["fireshare", "bulk-import"], shell=False)

def fireshare_offload():
    # No longer scheduled (see init_schedule). Kept so the job an earlier version
    # left in the jobstore can still be loaded at start, which removes it.
    Popen(["fireshare", "offload"], shell=False)

def fireshare_live_sweep(live_root):
    # No longer scheduled: each web worker sweeps when there's something to do
    # (live_transcode.sweep_at). Kept so the job an earlier version left in the
    # jobstore can still be loaded at start, which removes it.
    if os.path.isdir(live_root):
        Popen(["fireshare", "live-sweep"], shell=False)

def fireshare_sweep_uploads(roots):
    # In this process rather than a CLI one: it only lists and removes files.
    from .chunked_upload import sweep_abandoned
    sweep_abandoned(roots)

def fireshare_purge_trash():
    Popen(["fireshare", "purge-trash"], shell=False)

def fireshare_sweep_quick_shares():
    Popen(["fireshare", "sweep-quick-shares"], shell=False)

# How often quick shares past their time are deleted (quick_share.sweep). Their links stop
# on the minute whatever this is, so it only decides when the space comes back.
SWEEP_QUICK_SHARES_INTERVAL_MINUTES = 60

# How often the trash is checked for what has been there longer than it is kept
# (trash.purge_due). Kept in days, so a few hours late makes no difference.
PURGE_TRASH_INTERVAL_HOURS = 6

# How often abandoned chunked uploads are looked for. Startup sweeps too, but an
# instance can run for weeks without restarting, and an abandoned upload holds
# up to the whole size of its file on disk until it is swept.
SWEEP_INTERVAL_MINUTES = 60

def init_schedule(dburl, mins_between_scan=5, offload=False, upload_roots=(), quick_shares=False):
    """Start the scheduler with the jobs this configuration needs; return it, or
    None when it needs none."""
    # Nothing moves files to the S3 bucket on a clock: each video or image goes on
    # a list when it's ready and the web app moves just those (remote_storage.wake).
    # Every scan still ends with a full offload. Nor does live transcoding's sweep
    # run on a clock (live_transcode.sweep_at). Jobs an earlier version put in the
    # jobstore for either are removed below.
    upload_roots = [str(root) for root in upload_roots]
    if mins_between_scan <= 0:
        # MINUTES_BETWEEN_VIDEO_SCANS=0 turns the automatic scan off. A scan job left
        # in the jobstore by a previous run is removed below, or stays dormant when
        # there is no scheduler to start at all.
        logger.info('Automatic video scan is disabled (MINUTES_BETWEEN_VIDEO_SCANS=0). '
                    'Use the manual scan in the admin panel to pick up new files.')
        if not upload_roots and not quick_shares:
            return None
    else:
        logger.info(f'Initializing scheduled video scan. minutes={mins_between_scan}')
        if offload:
            logger.info('S3 offload runs at the end of each scan')
    # Configure SQLite connection for better concurrency handling
    # StaticPool maintains a single persistent connection per worker process
    engine_options = {
        'poolclass': StaticPool,
        'connect_args': {
            'check_same_thread': False,
        },
    }
    scheduler = BackgroundScheduler(
        jobstores={'default': SQLAlchemyJobStore(url=dburl, engine_options=engine_options)}
    )
    if mins_between_scan > 0:
        scheduler.add_job(fireshare_scan, 'interval', minutes=mins_between_scan, id='fireshare_scan', replace_existing=True)
    if upload_roots:
        # Whatever the scans are set to: uploads are swept either way.
        scheduler.add_job(fireshare_sweep_uploads, 'interval', minutes=SWEEP_INTERVAL_MINUTES,
                          args=[upload_roots], id='fireshare_sweep_uploads', replace_existing=True)
    # Whenever there is a scheduler, whatever the setting: it can change while running.
    scheduler.add_job(fireshare_purge_trash, 'interval', hours=PURGE_TRASH_INTERVAL_HOURS,
                      id='fireshare_purge_trash', replace_existing=True)
    if quick_shares:
        scheduler.add_job(fireshare_sweep_quick_shares, 'interval', minutes=SWEEP_QUICK_SHARES_INTERVAL_MINUTES,
                          id='fireshare_sweep_quick_shares', replace_existing=True)
    # Started paused so a job a previous run left in the jobstore, which this run has
    # turned off, is removed before it can fire.
    scheduler.start(paused=True)
    if mins_between_scan <= 0 and scheduler.get_job('fireshare_scan'):
        scheduler.remove_job('fireshare_scan')
    if scheduler.get_job('fireshare_offload'):
        scheduler.remove_job('fireshare_offload')
    if not upload_roots and scheduler.get_job('fireshare_sweep_uploads'):
        scheduler.remove_job('fireshare_sweep_uploads')
    if scheduler.get_job('fireshare_live_sweep'):
        scheduler.remove_job('fireshare_live_sweep')
    scheduler.resume()
    return scheduler
