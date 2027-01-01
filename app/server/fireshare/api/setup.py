"""The first-time setup wizard's progress, and the facts that decide which steps it shows.

The wizard is a front door to settings that already exist: every step saves through
the same endpoints the Settings page uses. All this module keeps is how far the
administrators got, in config.json under "setup_wizard". Setting up is done once per
instance, not once per person, so every administrator shares it.
"""
import json

from flask import current_app, jsonify, request
from flask_login import current_user

from . import api
from .decorators import json_body, admin_required
from .. import env_settings, hearth
from ..default_credentials import uses_default_password
from ..jsonfile import write_json_atomic

# The wizard's steps, in order. The account step is left out by the client when the
# signed-in administrator has nothing left to do there, and the proxies step when
# TRUSTED_PROXIES holds that setting. The Hearth step is left out when ENABLE_HEARTH is
# false: unset, it has the switch that turns Hearth on.
STEPS = ('account', 'sharing', 'proxies', 'artwork', 'discord', 'hearth', 'clips')
# Where the wizard reopens: before the first step, at a step, or on the summary.
POSITIONS = ('welcome',) + STEPS + ('finish',)
# pending: opens by itself the next time an administrator loads a page.
# in_progress: closed partway, so the sidebar shows a card to continue it.
# dismissed / complete: shows nothing until restarted from Settings → General.
STATUSES = ('pending', 'in_progress', 'dismissed', 'complete')


def _config_path():
    return current_app.config['PATHS']['data'] / 'config.json'


def _read_config():
    with open(_config_path()) as f:
        return json.load(f)


def _write_config(config):
    write_json_atomic(_config_path(), config, indent=2)


def normalize_setup_state(raw):
    """A well-formed copy of a stored or submitted state. Anything unreadable shows
    nothing, so a damaged entry never traps an administrator in the wizard."""
    raw = raw if isinstance(raw, dict) else {}
    status = raw.get('status') if raw.get('status') in STATUSES else 'dismissed'
    step = raw.get('step') if raw.get('step') in POSITIONS else 'welcome'
    done = raw.get('done') if isinstance(raw.get('done'), list) else []
    skipped = raw.get('skipped') if isinstance(raw.get('skipped'), list) else []
    return {
        'status': status,
        'step': step,
        # In step order, each step at most once, and never both done and skipped.
        'done': [s for s in STEPS if s in done],
        'skipped': [s for s in STEPS if s in skipped and s not in done],
    }


def _with_facts(state):
    # Only worked out while the wizard can still be shown.
    if state['status'] in ('pending', 'in_progress'):
        state['default_password'] = uses_default_password(current_user)
        state['mfa_enabled'] = bool(current_user.mfa_enabled)
        state['proxies_locked'] = 'app_config.trusted_proxies' in env_settings.locks()
        state['hearth'] = hearth.state()
    else:
        state['default_password'] = None
        state['mfa_enabled'] = None
        state['proxies_locked'] = None
        state['hearth'] = None
    return state


@api.route('/api/admin/setup', methods=['GET'])
@admin_required
def get_setup_state():
    state = normalize_setup_state(_read_config().get('setup_wizard'))
    return jsonify(_with_facts(state))


@api.route('/api/admin/setup', methods=['PUT'])
@admin_required
@json_body
def update_setup_state():
    body = request.json_body
    config = _read_config()
    current = normalize_setup_state(config.get('setup_wizard'))
    submitted = {key: body[key] for key in ('status', 'step', 'done', 'skipped') if key in body}
    for key, value in submitted.items():
        valid = {
            'status': value in STATUSES,
            'step': value in POSITIONS,
            'done': isinstance(value, list),
            'skipped': isinstance(value, list),
        }[key]
        if not valid:
            return jsonify({'error': f'Invalid {key}.'}), 400
    state = normalize_setup_state({**current, **submitted})
    config['setup_wizard'] = state
    _write_config(config)
    return jsonify(_with_facts(dict(state)))
