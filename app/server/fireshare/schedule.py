from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from sqlalchemy.pool import StaticPool

import logging
import os
from subprocess import Popen

logger = logging.getLogger('fireshare')
logger.setLevel(logging.DEBUG)

def fireshare_scan():
    logger.info('Starting scheduled scan...')
    Popen(["fireshare", "bulk-import"], shell=False)
    Popen(["fireshare", "scan-images"], shell=False)

def fireshare_offload():
    # No longer scheduled (see init_schedule). Kept so the job an earlier version
    # left in the jobstore can still be loaded at start, which removes it.
    Popen(["fireshare", "offload"], shell=False)

def fireshare_live_sweep(live_root):
    # Live transcoding can be turned on in Settings at any time, so this always runs,
    # but starts the command only once something has been streamed.
    if os.path.isdir(live_root):
        Popen(["fireshare", "live-sweep"], shell=False)

def fireshare_sweep_uploads(roots):
    # In this process rather than a CLI one: it only lists and removes files.
    from .chunked_upload import sweep_abandoned
    sweep_abandoned(roots)

# How often abandoned chunked uploads are looked for. Startup sweeps too, but an
# instance can run for weeks without restarting, and an abandoned upload holds
# up to the whole size of its file on disk until it is swept.
SWEEP_INTERVAL_MINUTES = 60

# How often live transcoding's leftovers are cleaned up: runs whose worker has gone,
# renditions no one is watching when nothing is cached, and the cache's size.
LIVE_SWEEP_INTERVAL_MINUTES = 2

def init_schedule(dburl, mins_between_scan=5, offload=False, upload_roots=(), live_root=None):
    """Start the scheduler with the jobs this configuration needs; return it, or
    None when it needs none."""
    # Nothing moves files to the S3 bucket on a clock: each video or image goes on
    # a list when it's ready and the web app moves just those (remote_storage.wake).
    # Every scan still ends with a full offload. An offload job an earlier version
    # put in the jobstore is removed below.
    upload_roots = [str(root) for root in upload_roots]
    if mins_between_scan <= 0:
        # MINUTES_BETWEEN_VIDEO_SCANS=0 turns the automatic scan off. A scan job left
        # in the jobstore by a previous run is removed below, or stays dormant when
        # there is no scheduler to start at all.
        logger.info('Automatic video scan is disabled (MINUTES_BETWEEN_VIDEO_SCANS=0). '
                    'Use the manual scan in the admin panel to pick up new files.')
        if not upload_roots and not live_root:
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
    if live_root:
        scheduler.add_job(fireshare_live_sweep, 'interval', minutes=LIVE_SWEEP_INTERVAL_MINUTES,
                          args=[live_root], id='fireshare_live_sweep', replace_existing=True)
    # Started paused so a job a previous run left in the jobstore, which this run has
    # turned off, is removed before it can fire.
    scheduler.start(paused=True)
    if mins_between_scan <= 0 and scheduler.get_job('fireshare_scan'):
        scheduler.remove_job('fireshare_scan')
    if scheduler.get_job('fireshare_offload'):
        scheduler.remove_job('fireshare_offload')
    if not upload_roots and scheduler.get_job('fireshare_sweep_uploads'):
        scheduler.remove_job('fireshare_sweep_uploads')
    if not live_root and scheduler.get_job('fireshare_live_sweep'):
        scheduler.remove_job('fireshare_live_sweep')
    scheduler.resume()
    return scheduler
