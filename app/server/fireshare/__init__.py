import os, sys, re, copy, tempfile
import os.path
from . import chunked_upload, ldap_retired
from .jsonfile import write_json_atomic
from flask import Flask
from flask.logging import default_handler
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_cors import CORS
from pathlib import Path
import logging
import datetime
import json
import secrets
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import QueuePool
from sqlite3 import Connection as SQLite3Connection

logger = logging.getLogger('fireshare')
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(os.getenv('FS_LOGLEVEL', 'INFO').upper())
formatter = logging.Formatter('%(asctime)s %(levelname)-7s %(module)s.%(funcName)s:%(lineno)d | %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)
logger.setLevel(logging.DEBUG)
# This handler is the only place fireshare's records are written. Left to
# propagate, they reached the root logger too, which a bare logging.info()
# anywhere in the process configures, and every line printed a second time.
logger.propagate = False


def claim_sentinel(name, on_error=False):
    """
    Atomically create a sentinel file in shared memory and return True for the
    one process that created it, False for every other. O_CREAT|O_EXCL makes
    this a race-free election across gunicorn workers and the CLI processes they
    launch. `name` must start with "fireshare_": gunicorn.conf.py's on_starting
    removes every such file, so each run of the server holds a fresh election.

    on_error is returned when the sentinel cannot be created at all, such as an
    unwritable /dev/shm, so the caller chooses whether to act anyway or not at all.
    """
    shm_dir = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
    try:
        fd = os.open(os.path.join(shm_dir, name), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    except Exception as e:
        logger.warning(f"Could not create sentinel {name}: {e}")
        return on_error
    # The file now exists, so this process has won whatever happens next. The pid
    # inside is only a note for whoever looks; a full /dev/shm must not turn a
    # won election into an exception.
    try:
        os.write(fd, str(os.getpid()).encode())
    except OSError as e:
        logger.warning(f"Could not write sentinel {name}: {e}")
    finally:
        os.close(fd)
    return True

def env_bool(name, default=False):
    """Read a boolean env var. An explicitly falsy value ("false", "0", "no") turns the
    feature off — bool(os.getenv(...)) treated *any* value, including "false", as on."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == '':
        return default
    return raw.strip().lower() in ('true', '1', 'yes', 'on')


# Configure SQLite for better concurrency
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    if isinstance(dbapi_conn, SQLite3Connection):
        cursor = dbapi_conn.cursor()
        
        # Enable WAL mode for better concurrency
        cursor.execute("PRAGMA journal_mode=WAL")
        
        # Set busy timeout to 30 seconds (instead of failing immediately)
        cursor.execute("PRAGMA busy_timeout = 30000")

        # Raise WAL autocheckpoint threshold to reduce write-latency spikes
        # (default is 1000 pages ~4MB; 10000 pages ~40MB smooths out periodic flushes)
        cursor.execute("PRAGMA wal_autocheckpoint = 10000")
        
        # Page cache per connection. Connections are pooled, so this stays warm
        # between requests; most reads come straight from the memory map below,
        # so a few MB is plenty and a pool of them stays small.
        cursor.execute("PRAGMA cache_size = -8000")
        
        # Synchronous = NORMAL for better performance (still safe with WAL)
        cursor.execute("PRAGMA synchronous = NORMAL")
        
        # Temp store in memory
        cursor.execute("PRAGMA temp_store = MEMORY")
        
        # Increase mmap size for better read performance
        cursor.execute("PRAGMA mmap_size = 268435456")  # 256MB
        
        cursor.close()
        
# init SQLAlchemy so we can use it later in our models
db = SQLAlchemy()

def update_config(path):
    logger.debug("Validating configuration file...")
    def combine(dict1, dict2):
        for key in dict2:
            if key in dict1:
                if isinstance(dict1[key], list): # If value is a list, we want special logic
                    if isinstance(dict2[key], list): # A saved list is the whole choice: adding the default's would bring back what was taken out of it
                        dict1[key] = dict2[key]
                    else:
                        dict1[key].append(dict2[key])
                elif isinstance(dict1[key], dict): # calling itself recursively
                    if key in dict2 and isinstance(dict2[key], dict):
                        dict1[key] = combine(dict1[key], dict2[key])
                    else:
                        pass #keep default dict as is




                else: # Overwrites all other values
                    dict1[key] = dict2[key]
            else: # Creates the values that doesn't exist.
                dict1[key] = dict2[key]
        return dict1

    from .constants import default_config
    defaults = default_config()
    fresh_install = not path.exists()
    if fresh_install:
        write_json_atomic(path, defaults, indent=2)

    # Read and closed before anything replaces the file: Windows refuses to replace
    # a file that is still open.
    with open(path, 'r') as configfile:
        try:
            current = json.load(configfile)
            corrupt = False
        except ValueError:
            corrupt = True
    if corrupt:
        backup = path.with_suffix('.json.bak')
        logger.warning(f"Invalid config.json at {str(path)}, backing up to {str(backup)} and resetting to defaults")
        path.rename(backup)
        write_json_atomic(path, defaults, indent=2)
        current = copy.deepcopy(defaults)
    # If image_defaults is missing, inherit from video_defaults so privacy stays consistent
    if 'image_defaults' not in current.get('app_config', {}):
        video_private = current.get('app_config', {}).get('video_defaults', {}).get('private', True)
        if os.getenv('IMAGE_DEFAULTS_PRIVATE', '').strip():
            video_private = defaults['app_config']['image_defaults']['private']
        current.setdefault('app_config', {})['image_defaults'] = {'private': video_private}
    if 'setup_wizard' not in current:
        # The setup wizard opens by itself only on a new instance. One that is
        # upgrading has been set up already, and can start it from Settings.
        current['setup_wizard'] = {'status': 'pending' if fresh_install else 'dismissed'}
    updated = combine(defaults, current)
    write_json_atomic(path, updated, indent=2)

def _upload_roots(paths):
    """Where chunked uploads leave their parts: token uploads of images go under
    the image root, everything else under the video root."""
    return [str(paths['video'])] + ([str(paths['images'])] if 'images' in paths else [])

def create_app(init_schedule=False, cli=False):
    """Build the app. init_schedule is set for the gunicorn web workers. cli is set
    for the `fireshare` command's own processes (the scheduled scans, transcodes and
    offloads among them), which run for one job and leave the once-per-start setup
    below (config.json upkeep, the admin account) to the server."""
    # Before anything else, including the migration step that also builds the app:
    # refuse to run while an LDAP configuration is still present.
    ldap_retired.abort_if_ldap_configured(logger)

    app = Flask(__name__, static_url_path='', static_folder='build', template_folder='build')
    # app.logger is the 'fireshare' logger above, since Flask names it after the
    # import name. Flask adds its own stderr handler to it unless one is already
    # set at the logger's level, and ours sits at FS_LOGLEVEL rather than DEBUG,
    # so it always did: every record then printed twice, in two formats.
    app.logger.removeHandler(default_handler)

    # Cross-origin access is off unless an operator names the origins that need it.
    # It used to be CORS(app, supports_credentials=True) with no origins, which
    # flask-cors reads as "any origin": it echoed whatever Origin arrived back as
    # Access-Control-Allow-Origin next to Access-Control-Allow-Credentials: true,
    # so any site a signed-in user visited could call the API as them. Fireshare
    # serves its frontend from this same origin, so nothing needs this by default.
    cors_origins = [o.strip() for o in os.getenv('CORS_ORIGINS', '').split(',') if o.strip()]
    if '*' in cors_origins:
        logger.warning(
            "CORS_ORIGINS=* cannot be combined with credentialed requests and has been "
            "ignored. List the origins that need access explicitly."
        )
        cors_origins = [o for o in cors_origins if o != '*']
    if cors_origins:
        CORS(app, supports_credentials=True, origins=cors_origins)
        logger.info(f"CORS enabled for: {', '.join(cors_origins)}")

    if 'DATA_DIRECTORY' not in os.environ:
        raise Exception("DATA_DIRECTORY not found in environment")

    app.config['ENVIRONMENT'] = os.getenv('ENVIRONMENT')
    app.config['DOMAIN'] = os.getenv('DOMAIN')
    app.config['THUMBNAIL_VIDEO_LOCATION'] = int(os.getenv('THUMBNAIL_VIDEO_LOCATION') or 0)

    # Both of these shipped filled in — one in docker-compose.yml, one in the README's
    # compose example — so instances that never edited the line were signing cookies
    # with a key published in this repo. A signing key is worth nothing once public,
    # so treat either as if it were unset.
    PUBLISHED_SECRET_KEYS = {
        'replace_this_with_some_random_string',
        'replace_with_random_string_can_be_anything',
    }
    _secret_key = os.getenv('SECRET_KEY') or ''
    if _secret_key in PUBLISHED_SECRET_KEYS:
        logger.warning(
            "SECRET_KEY is set to an example value published in the Fireshare docs. That key "
            "is public, so it is being ignored in favour of a generated one. Remove the line "
            "from your compose file; sessions will not survive a restart until you do."
        )
        _secret_key = ''
    app.config['SECRET_KEY'] = _secret_key or secrets.token_hex(32)

    from datetime import timedelta
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=1)

    # SameSite was never set, leaving both cookies on whatever the browser happened
    # to default to. Lax is stated explicitly so a cross-site request cannot carry
    # them regardless of that default. Secure is opt-in because plenty of instances
    # are reached over plain HTTP on a LAN, where it would lock users out entirely.
    secure_cookies = env_bool('SECURE_COOKIES')
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_SECURE'] = secure_cookies
    app.config['REMEMBER_COOKIE_HTTPONLY'] = True
    app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
    app.config['REMEMBER_COOKIE_SECURE'] = secure_cookies

    app.config['DATA_DIRECTORY'] = os.getenv('DATA_DIRECTORY')
    app.config['VIDEO_DIRECTORY'] = os.getenv('VIDEO_DIRECTORY')
    app.config['PROCESSED_DIRECTORY'] = os.getenv('PROCESSED_DIRECTORY')
    app.config['IMAGE_DIRECTORY'] = os.getenv('IMAGE_DIRECTORY')
    app.config['ADMIN_USERNAME'] = os.getenv('ADMIN_USERNAME')
    app.config['ADMIN_PASSWORD'] = os.getenv('ADMIN_PASSWORD')
    app.config['DISABLE_ADMINCREATE'] = env_bool("DISABLE_ADMINCREATE")
    try:
        app.config['STORAGE_LIMIT_GB'] = float(os.getenv('STORAGE_LIMIT_GB', '0') or '0')
    except ValueError:
        logger.error("FATAL: STORAGE_LIMIT_GB must be a number of GiB, e.g. 250")
        sys.exit(1)
    if app.config['STORAGE_LIMIT_GB'] < 0:
        logger.error("FATAL: STORAGE_LIMIT_GB cannot be negative")
        sys.exit(1)
    # The largest file an upload may be (upload_limits.py). 0 is any size.
    from . import env_settings
    try:
        app.config['MAX_UPLOAD_SIZE_GB'] = env_settings._parse_gigabytes(os.getenv('MAX_UPLOAD_SIZE_GB') or '0')
    except ValueError as e:
        logger.error(f"FATAL: MAX_UPLOAD_SIZE_GB: {e}")
        sys.exit(1)
    # The largest picture an uploaded video may have (upload_limits.py). Unset is any.
    from . import upload_limits
    try:
        app.config['MAX_UPLOAD_RESOLUTION'] = upload_limits.parse_resolution(os.getenv('MAX_UPLOAD_RESOLUTION'))
    except ValueError as e:
        logger.error(f"FATAL: MAX_UPLOAD_RESOLUTION: {e}")
        sys.exit(1)
    # The largest image that is opened, in pixels (upload_limits.py). 0 is any.
    try:
        app.config['MAX_IMAGE_PIXELS'] = upload_limits.parse_image_pixels(os.getenv('MAX_IMAGE_PIXELS'))
    except ValueError as e:
        logger.error(f"FATAL: MAX_IMAGE_PIXELS: {e}")
        sys.exit(1)
    from .upload_body import UploadRequest
    app.request_class = UploadRequest
    upload_limits.allow_large_images(app.config['MAX_IMAGE_PIXELS'])
    # The site name on the previews other apps make of shared links (og:site_name).
    app.config['SHARE_SITE_NAME'] = ' '.join((os.getenv('SHARE_SITE_NAME') or '').split()) or 'Fireshare'
    # A shared secret for /api/usage, so a monitoring job can read it without an
    # admin login. Unset means only a signed-in admin can.
    app.config['USAGE_API_TOKEN'] = os.getenv('USAGE_API_TOKEN') or None
    # Lets another service, such as a chat bot, save videos to this library through
    # /api/integration (api/integration.py). Unset turns those routes off.
    # Where nginx logs what each quick share sends (prod.conf).
    app.config['QUICK_SHARE_TRAFFIC_LOG'] = '/var/log/nginx/quick-share.log' if app.config['ENVIRONMENT'] == 'production' else None
    app.config['INTEGRATION_API_TOKEN'] = (os.getenv('INTEGRATION_API_TOKEN') or '').strip() or None
    # Optional S3 tier for the large media files (see remote_storage.py). Off
    # unless S3_BUCKET is set. Credentials left unset fall back to boto3's own
    # chain (AWS_* variables, instance roles).
    app.config['S3_BUCKET'] = os.getenv('S3_BUCKET') or None
    app.config['S3_ENDPOINT_URL'] = os.getenv('S3_ENDPOINT_URL') or None
    app.config['S3_PUBLIC_ENDPOINT_URL'] = os.getenv('S3_PUBLIC_ENDPOINT_URL') or None
    app.config['S3_REGION'] = os.getenv('S3_REGION') or None
    app.config['S3_ACCESS_KEY_ID'] = os.getenv('S3_ACCESS_KEY_ID') or None
    app.config['S3_SECRET_ACCESS_KEY'] = os.getenv('S3_SECRET_ACCESS_KEY') or None
    app.config['S3_PREFIX'] = (os.getenv('S3_PREFIX') or '').strip('/')
    app.config['S3_ADDRESSING_STYLE'] = (os.getenv('S3_ADDRESSING_STYLE') or 'auto').lower()
    for name, default, low, high in (('S3_OFFLOAD_DELAY_MINUTES', '10', 0, None),
                                     ('S3_URL_TTL', '21600', 60, 7 * 24 * 3600)):
        try:
            value = int(os.getenv(name, default) or default)
        except ValueError:
            logger.error(f"FATAL: {name} must be a whole number")
            sys.exit(1)
        if value < low or (high is not None and value > high):
            logger.error(f"FATAL: {name} must be between {low} and {high or 'any'}")
            sys.exit(1)
        app.config[name] = value
    if app.config['S3_ADDRESSING_STYLE'] not in ('auto', 'path', 'virtual'):
        logger.error("FATAL: S3_ADDRESSING_STYLE must be auto, path or virtual")
        sys.exit(1)
    app.config['ENABLE_TRANSCODING'] = os.getenv('ENABLE_TRANSCODING', '').lower() in ('true', '1', 'yes')
    # Uploads whose index sits at the end are remuxed to put it first (util.faststart_in_place)
    # before they're hashed. On unless set to false. Only uploads: files scanned from the
    # video directory are never rewritten by this, so their ids stay what they were.
    app.config['FASTSTART_UPLOADS'] = (
        os.getenv('FASTSTART_UPLOADS', '').strip().lower() not in ('false', '0', 'no', 'off'))
    app.config['TRANSCODE_GPU'] = (
        False if os.getenv('FIRESHARE_LITE', '').lower() in ('true', '1', 'yes')
        else os.getenv('TRANSCODE_GPU', '').lower() in ('true', '1', 'yes')
    )
    app.config['SERVE_GAME_ASSETS_NGINX'] = os.getenv('ENVIRONMENT', '') == 'production'
    app.config['TRANSCODE_TIMEOUT'] = int(os.getenv('TRANSCODE_TIMEOUT', '7200'))  # Default: 2 hours
    # The transcode qualities this server may make (see transcode_qualities.py). Unset
    # allows all of them; one left out is never made and can't be switched on in Settings.
    from .transcode_qualities import TRANSCODE_HEIGHTS, parse_transcode_qualities
    try:
        app.config['TRANSCODE_QUALITIES'] = parse_transcode_qualities(os.getenv('TRANSCODE_QUALITIES'))
    except ValueError as e:
        logger.error(f"FATAL: TRANSCODE_QUALITIES has '{e}'. Use a comma-separated list of 1080p, 720p "
                     "and 480p, or none")
        sys.exit(1)
    # Whether "Transcode new videos automatically" starts on in a new config.json (see
    # constants.default_config). Existing settings keep what they say.
    from .constants import parse_auto_transcode_default
    try:
        app.config['AUTO_TRANSCODE_DEFAULT'] = parse_auto_transcode_default(os.getenv('AUTO_TRANSCODE_DEFAULT'))
    except ValueError as e:
        logger.error(f"FATAL: AUTO_TRANSCODE_DEFAULT has '{e}'. Use true or false")
        sys.exit(1)
    # Live transcoding (see live_transcode.py) is set up in Settings; each LIVE_TRANSCODE_*
    # variable that is set overrides its setting there.
    from . import live_transcode
    try:
        live_transcode.load_env_config(app)
    except ValueError as e:
        logger.error(f"FATAL: {e}")
        sys.exit(1)

    # Settings an environment variable locks or sets the default of (env_settings.py).
    # A value the setting can't take stops the server here, not at the first request.
    _setting_errors = env_settings.validate()
    if _setting_errors:
        for _message in _setting_errors:
            logger.error(f"FATAL: {_message}")
        sys.exit(1)

    from .ip_whitelist import parse_ip_whitelist
    app.config['LOGIN_IP_WHITELIST'] = parse_ip_whitelist(os.getenv('LOGIN_IP_WHITELIST', ''))

    #Integrations
    app.config['DISCORD_WEBHOOK_URL'] = os.getenv('DISCORD_WEBHOOK_URL', '')
    app.config['GENERIC_WEBHOOK_URL'] = os.getenv('GENERIC_WEBHOOK_URL', '')
    raw_payload = os.getenv('GENERIC_WEBHOOK_PAYLOAD')
    if raw_payload:
        try:
            app.config['GENERIC_WEBHOOK_PAYLOAD'] = json.loads(raw_payload)
        except (json.JSONDecodeError, TypeError) as e:
            app.logger.error(f"FATAL: GENERIC_WEBHOOK_PAYLOAD contains invalid JSON syntax, please verify JSON format")
            sys.exit(1) 
    else:
        app.config['GENERIC_WEBHOOK_PAYLOAD'] = None

    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{app.config["DATA_DIRECTORY"]}/db.sqlite'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    # A few connections are kept open per process and handed to one thread at a time.
    # The NullPool this used opened a new one for every request, about a millisecond
    # each with the pragmas above against microseconds for a kept one, and threw its
    # page cache away. max_overflow=-1 never makes a thread wait for a connection:
    # past pool_size, extra ones are opened as needed and closed when returned. No
    # connection crosses a fork: gunicorn does not preload the app, and the
    # processes the app launches exec a new program.
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
        'poolclass': QueuePool,
        'pool_size': 5,
        'max_overflow': -1,
        'connect_args': {
            'check_same_thread': False,
        },
    }
    app.config['SCHEDULED_JOBS_DATABASE_URI'] = f'sqlite:///{app.config["DATA_DIRECTORY"]}/jobs.sqlite'
    app.config['INIT_SCHEDULE'] = init_schedule
    # `0` disables the automatic scan entirely; negatives are treated the same.
    # An unparseable value falls back to the default rather than silently disabling scans.
    raw_scan_interval = os.getenv('MINUTES_BETWEEN_VIDEO_SCANS', '5').strip() or '5'
    try:
        app.config['MINUTES_BETWEEN_VIDEO_SCANS'] = max(int(raw_scan_interval), 0)
    except ValueError:
        logger.warning(f"MINUTES_BETWEEN_VIDEO_SCANS={raw_scan_interval!r} is not a valid integer, "
                       "falling back to 5. Set it to 0 to disable the automatic scan.")
        app.config['MINUTES_BETWEEN_VIDEO_SCANS'] = 5
    # Warnings that hold for as long as the server runs. The default-credentials one
    # is not among them: the password can change at any time, so /api/admin/warnings
    # works it out from the account on each request.
    app.config['WARNINGS'] = []

    # Check for SteamGridDB API key
    config_path = Path(app.config['DATA_DIRECTORY']) / 'config.json'
    steamgrid_api_key = os.environ.get('STEAMGRIDDB_API_KEY', '')
    if config_path.exists():
        with open(config_path, 'r') as configfile:
            try:
                config_data = json.load(configfile)
                config_steamgrid_key = config_data.get('integrations', {}).get('steamgriddb_api_key', '')
                if config_steamgrid_key:
                    steamgrid_api_key = config_steamgrid_key
            except:
                pass

    paths = {
        'data': Path(app.config['DATA_DIRECTORY']),
        'video': Path(app.config['VIDEO_DIRECTORY']),
        'processed': Path(app.config['PROCESSED_DIRECTORY']),
    }
    if app.config['IMAGE_DIRECTORY']:
        paths['images'] = Path(app.config['IMAGE_DIRECTORY'])
    app.config['PATHS'] = paths
    failed_paths = []
    for k, path in paths.items():
        if not path.is_dir():
            if k != 'images':
                logger.info(f"Creating {k} directory at {str(path)}")
            try:
                path.mkdir(parents=True, exist_ok=True)
            except PermissionError:
                if k != 'images':
                    logger.warning(f"Permission denied creating {k} directory at {str(path)}. Mount a volume to this path or ensure the directory exists with correct permissions.")
                failed_paths.append(k)
    for k in failed_paths:
        del paths[k]
    app.config['PATHS'] = paths
    subpaths = [
        paths['processed'] / 'video_links',
        paths['processed'] / 'image_links',
        paths['processed'] / 'derived',
    ]
    for subpath in subpaths:
        if not subpath.is_dir():
            logger.info(f"Creating subpath directory at {str(subpath.absolute())}")
            subpath.mkdir(parents=True, exist_ok=True)

    # Clean up any leftover chunk files from interrupted uploads, but only once
    # per gunicorn master lifetime.  With preload_app=False, create_app() runs in
    # every worker process, including workers that restart while an upload is in
    # progress.  We use a sentinel file (same O_CREAT|O_EXCL pattern as the
    # scheduler election) so only the very first worker to start does the cleanup;
    # all subsequent workers - including restarts triggered by max_requests or
    # crashes - skip it and leave in-progress chunks untouched.
    _should_cleanup = claim_sentinel("fireshare_cleanup.lock")

    # Log the startup warnings once per server start. Every gunicorn worker runs
    # create_app(), and so does each `fireshare` CLI process the scheduled scan
    # launches every few minutes, so logging them unconditionally repeated them for
    # as long as the container ran. Only web workers (init_schedule) take part,
    # and the first one logs. If the sentinel cannot be created at all, each logs
    # rather than none. The dev server runs without gunicorn, so it always logs.
    # The UI shows the warnings either way.
    log_startup_warnings = (init_schedule and claim_sentinel("fireshare_startup_warnings.lock", on_error=True)) \
        or app.config['ENVIRONMENT'] == 'dev'
    if log_startup_warnings:
        for warning in app.config['WARNINGS']:
            logger.warning(warning)
        # Only logged: the setup wizard and the empty Games page already say so in the UI.
        if not steamgrid_api_key:
            logger.warning("SteamGridDB API key not configured. Game metadata features are unavailable.")
        if app.config['TRANSCODE_QUALITIES'] != TRANSCODE_HEIGHTS:
            allowed = ', '.join(f'{h}p' for h in app.config['TRANSCODE_QUALITIES']) or 'none'
            logger.info(f"TRANSCODE_QUALITIES limits transcoding to: {allowed}")
        if app.config['AUTO_TRANSCODE_DEFAULT'] is not None:
            state = 'on' if app.config['AUTO_TRANSCODE_DEFAULT'] else 'off'
            logger.info(f"AUTO_TRANSCODE_DEFAULT: automatic transcoding starts {state} where settings don't say")
        try:
            live_on = live_transcode.encoders(app=app)
        except Exception:
            live_on = (False, False)
        if any(live_on):
            allowed = [name for name, on in zip(('GPU', 'CPU'), live_on) if on]
            logger.info(f"Live transcoding is on ({' then '.join(allowed)}): quality copies are not made, "
                        "lower qualities are transcoded as they are watched")

    if _should_cleanup:
        # Only uploads that have gone stale (see chunked_upload.sweep_abandoned).
        # Sweeping unconditionally would destroy uploads that are merely in flight:
        # a token client holding a partly sent set has no way to tell that its parts
        # are gone, so every restart of this container during an upload would strand
        # that upload at 202. The scheduler runs the same sweep every hour.
        chunked_upload.sweep_abandoned(_upload_roots(paths))

    # Ensure game_assets directory exists
    game_assets_dir = paths['data'] / 'game_assets'
    if not game_assets_dir.is_dir():
        logger.info(f"Creating game_assets directory at {str(game_assets_dir.absolute())}")
        game_assets_dir.mkdir(parents=True, exist_ok=True)
    
    # A `fireshare` process only creates config.json when there is none yet. Merging
    # in new defaults and applying the environment is the server's to do at start;
    # every scan ran it several times over, rewriting the file each time.
    if not cli or not (paths['data'] / 'config.json').exists():
        update_config(paths['data'] / 'config.json')

    db.init_app(app)
    if not init_schedule and not cli:
        # `flask db`, which entrypoint.sh runs before the server starts. The web workers,
        # the live service and the scans never migrate, and Alembic is about 8 MB in
        # each process that loads it.
        from flask_migrate import Migrate
        Migrate().init_app(app, db)

    # Recover the transcode queue once per server start: purge completed/failed
    # rows from the previous session so their counts don't bleed into the next
    # session's progress display, put jobs the last container left 'running' back
    # to 'pending', and restart the queue if anything is waiting.
    #
    # Only one web worker does this. Every `fireshare` CLI process also runs
    # create_app(): a scan, an offload, and the `transcode-videos` run
    # the queue itself launches. When they did this too, the job the queue had just
    # started went back to 'pending', a second queue in the CLI process ran it,
    # marked it complete and purged it while it was still encoding, and the real
    # queue failed with a StaleDataError when its transcode finished.
    # _recover_stale_jobs also leaves 'running' jobs alone while a transcode holds
    # its lock, for when this runs in more than one worker. The dev server is not a
    # web worker here; there the queue recovers when the next job is queued.
    if init_schedule and claim_sentinel("fireshare_transcode_recovery.lock", on_error=True):
        try:
            from .models import TranscodeJob
            from .api.transcoding import _ensure_drain_running, _recover_stale_jobs
            with app.app_context():
                purged = TranscodeJob.query.filter(
                    TranscodeJob.status.in_(['complete', 'failed'])
                ).delete()
                db.session.commit()
                if purged:
                    logger.info(f"Purged {purged} completed/failed transcode job(s) from previous session")

                _recover_stale_jobs(paths['data'])
                _ensure_drain_running(app, paths['data'])
        except Exception as e:
            logger.warning(f"Could not recover the transcode queue: {e}")

    # Editor renders run in threads of the web workers, which the last run took with
    # it: any it left queued or running failed with it. Once per server start too. The
    # time is taken before the election: every worker that can have queued a render
    # since passed this point after the winner, so its renders are newer.
    before_recovery = datetime.datetime.utcnow()
    if init_schedule and claim_sentinel("fireshare_render_recovery.lock", on_error=True):
        try:
            from . import edit_render
            with app.app_context():
                edit_render.recover_interrupted(app, before_recovery)
        except Exception as e:
            logger.warning(f"Could not recover the editor's renders: {e}")

    # Imports (media_import.py) run in the web workers' threads too, and end with them.
    if init_schedule and app.config['INTEGRATION_API_TOKEN'] and claim_sentinel("fireshare_import_recovery.lock", on_error=True):
        try:
            from . import media_import
            with app.app_context():
                media_import.recover_interrupted(before_recovery)
        except Exception as e:
            logger.warning(f"Could not recover interrupted imports: {e}")

    # Earlier versions kept the editor's working files in derived/, which nginx serves
    # to anyone who may watch the video (editor_files). Delete what they left, once per
    # server start and off the startup path, since it lists every video's folder.
    if init_schedule and claim_sentinel("fireshare_editor_files.lock"):
        import threading
        from . import editor_files
        threading.Thread(target=editor_files.remove_legacy, args=(paths['processed'],), daemon=True).start()
        from . import access
        try:
            with app.app_context():
                access.lock_posters(app)
        except Exception as e:
            logger.warning(f"Could not check the thumbnails of videos opened only by links: {e}")

    login_manager = LoginManager()
    login_manager.init_app(app)

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        try:
            user = db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None
        # Refusing to load a disabled account is what actually ends its access:
        # it invalidates live sessions and "remember me" cookies immediately,
        # rather than leaving the user signed in until their session expires.
        if user is None or user.disabled:
            return None
        return user

    # Hearth signs its requests with a device's token instead of a cookie.
    from . import device_tokens
    device_tokens.init_app(app, login_manager)
    # After it: where only administrators can use the website, everyone else's cookies end here.
    from . import website
    website.init_app(app, login_manager)

    # blueprint for auth routes in our app
    from .auth import auth as auth_blueprint
    app.register_blueprint(auth_blueprint)

    # blueprint for api routes
    from .api import api as api_blueprint
    app.register_blueprint(api_blueprint)

    # blueprint for non-auth parts of app
    from .main import main as main_blueprint
    app.register_blueprint(main_blueprint)

    if init_schedule and os.environ.get('FIRESHARE_START_SCHEDULER') == '1':
        from .schedule import init_schedule as _init_schedule
        _init_schedule(app.config['SCHEDULED_JOBS_DATABASE_URI'],
            app.config['MINUTES_BETWEEN_VIDEO_SCANS'],
            offload=bool(app.config.get('S3_BUCKET')),
            upload_roots=_upload_roots(paths), quick_shares=True)
    if not cli:
        # The NVENC check takes a moment; start it before the first page asks.
        live_transcode.probe_gpu_in_background(app)
        # Moving files to the S3 bucket: a timer for what's already on the list.
        from . import remote_storage
        with app.app_context():
            remote_storage.start_waking(app)
        # Live transcoding's sweep: once soon, then only when there's something to do.
        live_transcode.start_sweeping(app)
    
    #Integrations Validation
    if app.config.get('DISCORD_WEBHOOK_URL'):
        discord_regex = r"^https:\/\/discord\.com\/api\/webhooks\/\d{17,20}\/[\w-]{60,}$"
        if re.match(discord_regex, app.config['DISCORD_WEBHOOK_URL']):
            app.logger.info(f"Discord Integration: URL VALID | ENABLED (URL: {app.config['DISCORD_WEBHOOK_URL'][:20]}...)")
        else:            
            app.logger.error("Discord Webhook URL format looks invalid. Please double-check the URL.")
            sys.exit(1)

    if app.config.get("GENERIC_WEBHOOK_URL") or app.config.get("GENERIC_WEBHOOK_PAYLOAD"):
        if not app.config.get("GENERIC_WEBHOOK_URL") or not app.config.get("GENERIC_WEBHOOK_PAYLOAD"):
            app.logger.error("FATAL: Incomplete Generic Webhook configuration. Both URL and PAYLOAD must be set.")
            sys.exit(1)

        url_regex = r"^https?:\/\/[^\s\/$.?#].[^\s]*$"
        if re.match(url_regex, app.config['GENERIC_WEBHOOK_URL']):
            app.logger.info(f"Generic Webhook: URL VALID | ENABLED ({app.config['GENERIC_WEBHOOK_URL'][:20]}...)")
        else:            
            app.logger.error(f"FATAL: Generic Webhook URL format is invalid: {app.config['GENERIC_WEBHOOK_URL']}")
            sys.exit(1)

        if isinstance(app.config['GENERIC_WEBHOOK_PAYLOAD'], dict):
            app.logger.info("Generic Webhook: PAYLOAD VALID | ENABLED")
        else:
            app.logger.error("FATAL: Generic Webhook PAYLOAD must be a JSON object (dictionary).")
            sys.exit(1)

    # video_info.password_hash has no migration; it is added here. Done before the CLI
    # returns, because CLI commands query VideoInfo too: on a new install the first-boot
    # boomerang posters run before the server has ever started.
    with app.app_context():
        from sqlalchemy import text as _sa_text
        try:
            with db.engine.connect() as _conn:
                _cols = {row[1] for row in _conn.execute(_sa_text("PRAGMA table_info(video_info)"))}
                if "password_hash" not in _cols:
                    _conn.execute(_sa_text("ALTER TABLE video_info ADD COLUMN password_hash VARCHAR(256)"))
                _conn.commit()
        except Exception:
            pass  # table doesn't exist yet; will be created by flask db upgrade

    if cli:
        return app

    from .constants import DEFAULT_CONFIG
    if 'integrations' not in DEFAULT_CONFIG:
        DEFAULT_CONFIG['integrations'] = {}

    update_config(paths['data'] / 'config.json')

    # DISCORD_WEBHOOK_URL, GENERIC_WEBHOOK_URL and GENERIC_WEBHOOK_PAYLOAD used to be
    # copied into config.json here on every start. They lock their settings now
    # (env_settings.py), which every reader applies, so config.json keeps the values
    # chosen in Settings for when the variables are removed.

    with app.app_context():
        if app.config['LOGIN_IP_WHITELIST'] is not None:
            from .ip_whitelist import trusted_proxies
            logger.info(f"Login IP whitelist active with {len(app.config['LOGIN_IP_WHITELIST'])} "
                        f"entries ({trusted_proxies()} trusted proxy hops)")

        # db.create_all()

        from sqlalchemy.exc import IntegrityError, OperationalError
        from werkzeug.security import generate_password_hash, check_password_hash
        from .models import User as _User
        from .default_credentials import DEFAULT_CREDENTIALS_WARNING, default_credentials_in_use
        try:
            from datetime import datetime as _datetime

            def _hash_matches(stored, password):
                # False for no hash, and for one in a format werkzeug no longer
                # reads (the old plain sha256), so that one is replaced instead.
                if not stored:
                    return False
                try:
                    return check_password_hash(stored, password)
                except ValueError:
                    return False

            # ADMIN_USERNAME is re-applied on every boot and ADMIN_PASSWORD whenever
            # its value changes, so the account they own has to be identified
            # unambiguously. Once a second administrator exists, "the first local
            # admin" is an arbitrary row and this logic could rewrite the wrong
            # person's credentials, so the bootstrap account is pinned with
            # env_managed instead.
            admin = _User.query.filter_by(env_managed=True).first()
            if not admin:
                # Pre-upgrade install, or one where the pin was lost: adopt the
                # lowest-id local admin, which is the account the bootstrap created.
                #
                # A stored password is what makes an administrator local. This
                # used to read `ldap=False`, but that column is dropped by the
                # LDAP removal migration, and on the `flask db upgrade` run that
                # applies it this code executes first — while directory rows are
                # still present. Adopting one would rename a directory admin to
                # ADMIN_USERNAME and hand it the env password. Fireshare never
                # stored a password for a directory account, so requiring one
                # excludes them, and on an LDAP-only instance it correctly falls
                # through to creating a fresh local administrator below.
                admin = (_User.query
                         .filter(_User.admin == True, _User.password.isnot(None))
                         .order_by(_User.id)
                         .first())
                if admin:
                    admin.env_managed = True
                    db.session.commit()

            if not admin and not app.config['DISABLE_ADMINCREATE']:
                username = app.config['ADMIN_USERNAME'] or 'admin'
                password_hash = generate_password_hash(app.config['ADMIN_PASSWORD'] or 'admin', method='pbkdf2:sha256')
                admin_user = _User(
                    username=username,
                    password=password_hash,
                    # Recorded as applied, so the next boot leaves this password alone.
                    env_password_hash=password_hash if app.config['ADMIN_PASSWORD'] else None,
                    admin=True,
                    env_managed=True,
                    created_at=_datetime.utcnow(),
                )
                db.session.add(admin_user)
                try:
                    db.session.commit()
                except IntegrityError:
                    # The server's workers all start at once, and on a new install none
                    # of them finds an admin, so another worker may have just made it.
                    db.session.rollback()
                    admin = _User.query.filter_by(env_managed=True).first()
                    if not admin:
                        raise
            if admin:
                # The env-managed account must stay usable as an administrator;
                # a demotion here would lock the operator out of their own instance.
                if not admin.admin or admin.disabled:
                    admin.admin = True
                    admin.disabled = False
                    db.session.commit()
                env_password = app.config['ADMIN_PASSWORD']
                # ADMIN_PASSWORD sets the password only when its value changes, so a
                # password changed in Fireshare survives restarts and worker recycles.
                # The images ship ADMIN_PASSWORD=admin, so re-applying it on every
                # boot silently put most instances back on the default password.
                # env_password_hash remembers the value last applied. With none
                # recorded (the first boot after upgrading) it is applied as before.
                if env_password and not _hash_matches(admin.env_password_hash, env_password):
                    if not _hash_matches(admin.password, env_password):
                        admin.password = generate_password_hash(env_password, method='pbkdf2:sha256')
                        admin.must_change_password = False
                        if admin.env_password_hash:
                            logger.info(f"ADMIN_PASSWORD changed, so the password of '{admin.username}' "
                                        "was set to it.")
                    admin.env_password_hash = generate_password_hash(env_password, method='pbkdf2:sha256')
                    db.session.commit()
                if app.config['ADMIN_USERNAME'] and admin.username != app.config['ADMIN_USERNAME']:
                    # Only rename when the target name is free, otherwise the unique
                    # constraint would abort startup.
                    #
                    # Compared case-insensitively, like account creation in
                    # api/users.py. The column has no NOCASE collation, so the
                    # unique constraint would happily accept a name differing only
                    # by case — but profile lookups resolve on lower(username), so
                    # the two rows would then be indistinguishable in a URL and one
                    # of them would be unreachable.
                    clash = (_User.query
                             .filter(db.func.lower(_User.username)
                                     == app.config['ADMIN_USERNAME'].lower(),
                                     _User.id != admin.id)
                             .first())
                    if clash:
                        logger.error(
                            f"Cannot apply ADMIN_USERNAME={app.config['ADMIN_USERNAME']!r}: another "
                            f"account already uses that username. Leaving the admin account as "
                            f"{admin.username!r}."
                        )
                    else:
                        admin.username = app.config['ADMIN_USERNAME']
                        db.session.commit()
            # Logged here rather than with the other startup warnings: only now has
            # ADMIN_PASSWORD been applied, or left alone for a password changed in
            # Fireshare.
            if log_startup_warnings and default_credentials_in_use():
                logger.warning(DEFAULT_CREDENTIALS_WARNING)
            # Accounts deleted by earlier versions left rows naming them, which the
            # next account given that id would take over (account_rows). Clear them,
            # once per server start.
            if init_schedule and claim_sentinel("fireshare_account_rows.lock"):
                try:
                    from . import account_rows
                    account_rows.sweep()
                except Exception as e:
                    db.session.rollback()
                    logger.warning(f"Could not clear the rows deleted accounts left: {e}")
            # Quick shares that expired while the server was stopped, and their folder if
            # it was deleted meanwhile.
            if init_schedule and claim_sentinel("fireshare_quick_shares.lock"):
                try:
                    from . import quick_share
                    if quick_share.settings()['enabled']:
                        quick_share.ensure_root()
                    quick_share.sweep()
                except Exception as e:
                    db.session.rollback()
                    logger.warning(f"Could not tidy up the quick shares: {e}")
        except OperationalError:
            pass  # tables don't exist yet (e.g. during flask db upgrade), skip init

        return app
