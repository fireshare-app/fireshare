"""What Hearth, the desktop app, may do on this server, for whoever manages its rooms to see
and change from the app, and the check of its voice server. The website's Settings page
saves the same settings, and the ones only an administrator may change, with the rest of
config.json (api/admin.py).
"""
import json
from functools import wraps

from flask import jsonify, request
from flask_login import current_user

from .. import env_settings, hearth, logger, private_messages
from .. import permissions as perms
from ..jsonfile import write_json_atomic
from . import api
from .decorators import json_body, require_perm
from .helpers import config_file_path


def hearth_on(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hearth.enabled():
            return jsonify({'error': 'Hearth\'s rooms are turned off on this server.'}), 404
        return f(*args, **kwargs)
    return decorated


@api.route('/api/hearth/settings', methods=['GET', 'PUT'])
@hearth_on
@require_perm(perms.MANAGE_HEARTH, perms.MANAGE_ROOMS)
@json_body
def hearth_settings():
    """The limits. Who may only manage rooms sees them, all locked: an app from before
    manage_hearth asks for them on its page about rooms."""
    may = current_user.can(perms.MANAGE_HEARTH)
    if request.method == 'PUT':
        if not may:
            return jsonify({'error': 'You don\'t have permission to change these.'}), 403
        body = request.json_body
        with open(config_file_path()) as f:
            config = json.load(f)
        section = config.get(hearth.SECTION) if isinstance(config.get(hearth.SECTION), dict) else {}
        # What is stored is what will be used, never the odd value that was sent, and a
        # setting a variable holds stays as it was.
        sent = hearth.settings({hearth.SECTION: section | {k: body[k] for k in hearth.LIMITS if k in body}})
        section = section | {k: sent[k] for k in hearth.LIMITS}
        write_json_atomic(config_file_path(), env_settings.keep_locked(config | {hearth.SECTION: section}, config), indent=2)
    conf, locks = hearth.settings(), env_settings.locks()
    return jsonify({'settings': {k: conf[k] for k in hearth.LIMITS},
                    'sizes': list(hearth.SHARE_SIZES), 'fps': hearth.SHARE_FPS,
                    'max_people': hearth.MAX_PEOPLE, 'max_mbps': hearth.SHARE_MBPS_MAX,
                    'voice': conf['voice'], 'screen_share': hearth.may_share(conf), 'private_messages': conf['private_messages'],
                    'private_waiting_now': private_messages.waiting_bytes(),
                    'locked': sorted(k for k in hearth.LIMITS if not may or f'{hearth.SECTION}.{k}' in locks)})


@api.route('/api/hearth/check', methods=['GET'])
@hearth_on
@require_perm(perms.MANAGE_HEARTH, perms.MANAGE_ROOMS)
def check_voice():
    """For the connection check in the app's settings, which then tries the ports itself:
    a server can't tell whether it is reached from outside. The website shows it too."""
    voice = hearth.settings()['voice']
    running, error, routes = False, 'Voice is turned off on this server.', hearth.routes()
    if voice and not hearth.uses_livekit():
        # Nothing here to run, and no port to reach: the apps connect to each other.
        running, error = True, None
    elif voice:
        try:
            hearth.livekit('ListRooms', {})
            running, error = True, None
        except (hearth.LiveKitError, RuntimeError) as e:
            error = 'LiveKit is not running.' if hearth.key() else 'LiveKit was never set up.'
            logger.warning(f'Hearth: {e}')
    # What LiveKit finds for itself, to compare with the address someone set.
    found = hearth.find_public_ip() if voice and hearth.uses_livekit() else None
    return jsonify({'voice': voice, 'running': running, 'error': error, 'routes': routes, 'found_ip': found,
                    'udp_port': hearth.LIVEKIT_UDP_PORT, 'tcp_port': hearth.LIVEKIT_TCP_PORT})
