from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from sqlalchemy.pool import StaticPool

import logging
from subprocess import Popen

logger = logging.getLogger('fireshare')
logger.setLevel(logging.DEBUG)

def fireshare_scan():
    logger.info('Starting scheduled scan...')
    Popen(["fireshare", "bulk-import"], shell=False)
    Popen(["fireshare", "scan-images"], shell=False)

def fireshare_offload():
    Popen(["fireshare", "offload"], shell=False)

# How often processed media is checked for moving to the S3 bucket when the
# automatic scan is off. Each run is cheap when there is nothing to move, and
# S3_OFFLOAD_DELAY_MINUTES decides how long a file waits.
OFFLOAD_INTERVAL_MINUTES = 5

def init_schedule(dburl, mins_between_scan=5, offload=False):
    # Every scan ends with an offload (see bulk_import), so the offload needs a clock
    # of its own only when there are no automatic scans. On a clock it would also
    # collide with scans, since it skips videos while one is going.
    offload_clock = offload and mins_between_scan <= 0
    if mins_between_scan <= 0:
        # MINUTES_BETWEEN_VIDEO_SCANS=0 turns the automatic scan off. Any job left in
        # the jobstore by a previous run stays dormant (and is replaced by add_job
        # below if scans are re-enabled later).
        logger.info('Automatic video scan is disabled (MINUTES_BETWEEN_VIDEO_SCANS=0). '
                    'Use the manual scan in the admin panel to pick up new files.')
        if not offload_clock:
            return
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
    if offload_clock:
        logger.info(f'Initializing S3 offload. minutes={OFFLOAD_INTERVAL_MINUTES}')
        scheduler.add_job(fireshare_offload, 'interval', minutes=OFFLOAD_INTERVAL_MINUTES, id='fireshare_offload', replace_existing=True)
    # Started paused so a job a previous run left in the jobstore, which this run has
    # turned off, is removed before it can fire.
    scheduler.start(paused=True)
    if mins_between_scan <= 0 and scheduler.get_job('fireshare_scan'):
        scheduler.remove_job('fireshare_scan')
    if not offload_clock and scheduler.get_job('fireshare_offload'):
        scheduler.remove_job('fireshare_offload')
    scheduler.resume()
