import ipaddress
import logging
import os
import sys
from functools import wraps

from flask import current_app, request, Response

from . import env_settings

logger = logging.getLogger('fireshare')


def parse_ip_whitelist(raw):
    """
    Parse LOGIN_IP_WHITELIST into a list of ip_network objects.

    Returns None when the variable is unset/empty (feature disabled). Exits the
    process on a malformed entry: warn-and-skip could silently allow all IPs or
    silently lock the admin out, so startup fails instead.
    """
    entries = [e.strip() for e in (raw or '').split(',') if e.strip()]
    if not entries:
        return None
    networks = []
    for entry in entries:
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.error(f"FATAL: LOGIN_IP_WHITELIST contains invalid entry '{entry}'")
            sys.exit(1)
    return networks


def is_proxy_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def default_trusted_proxies():
    """In the container the bundled nginx is one trusted hop in front of gunicorn; in dev
    Flask is exposed directly, so client-supplied X-Forwarded-For must be ignored."""
    return 1 if os.getenv('ENVIRONMENT', '') == 'production' else 0


def chosen_trusted_proxies():
    """How many proxies to trust: TRUSTED_PROXIES when it is set, otherwise the number
    saved in Settings, or None when nobody has said.

    config.json is parsed again only when it changes, as this runs on most requests.
    While it can't be read the last number read stands."""
    fixed = env_settings.BY_VAR['TRUSTED_PROXIES'].read()
    if fixed is not None:
        return fixed
    cache = current_app.extensions.setdefault('fireshare_trusted_proxies', {'mtime': None, 'value': None})
    path = current_app.config['PATHS']['data'] / 'config.json'
    try:
        mtime = path.stat().st_mtime_ns
        if cache['mtime'] != mtime:
            value = env_settings.read_config(path).get('app_config', {}).get('trusted_proxies')
            cache.update(mtime=mtime, value=value if is_proxy_count(value) else None)
    except (OSError, ValueError, AttributeError):
        pass
    return cache['value']


def trusted_proxies():
    chosen = chosen_trusted_proxies()
    return default_trusted_proxies() if chosen is None else chosen


def address_chain():
    """The addresses this request came through, nearest first: the [N]th is the
    visitor's when N proxies are trusted."""
    forwarded_for = request.headers.get('X-Forwarded-For', '')
    chain = [entry.strip() for entry in forwarded_for.split(',') if entry.strip()]
    chain.append(request.remote_addr or '')
    return chain[::-1]


def client_ip_behind(proxies):
    chain = address_chain()
    return chain[min(proxies, len(chain) - 1)]


def get_client_ip():
    """
    Derive the client IP by peeling trusted proxy hops off the right of the
    X-Forwarded-For chain. The bundled nginx appends the true peer address to
    any client-supplied X-Forwarded-For, so with N trusted proxies the
    (N+1)-th entry from the right is the first address a trusted hop actually
    observed; anything further left is client-controlled and never used.
    """
    return client_ip_behind(trusted_proxies())


def get_viewer_ip():
    """The address a view is counted by. Until someone says how many proxies there are,
    the furthest one, as a proxy nobody told us about would otherwise make every viewer
    one. A visitor can fake that, which gains them nothing but views."""
    chosen = chosen_trusted_proxies()
    return address_chain()[-1] if chosen is None else client_ip_behind(chosen)


def is_ip_permitted(ip_str):
    whitelist = current_app.config.get('LOGIN_IP_WHITELIST')
    if whitelist is None:
        return True
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    mapped = getattr(addr, 'ipv4_mapped', None)
    if mapped is not None:
        addr = mapped
    return any(addr in network for network in whitelist)


def login_ip_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        ip = get_client_ip()
        if not is_ip_permitted(ip):
            logger.warning(f"Blocked login attempt from non-whitelisted IP {ip}")
            return Response(response="Your IP address is not permitted to log in.", status=403)
        return f(*args, **kwargs)
    return decorated
