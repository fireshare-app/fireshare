from functools import wraps
from flask import Response, jsonify, request
from flask_login import current_user, login_required

from .. import website


def browse_requires_login():
    """Whether the library is only for people who are signed in: the website is for people with
    an account, or for administrators (website.py). True while the settings can't be read."""
    return website.now()[0] != website.EVERYONE


def browse_login_required(empty=None):
    """Gate a route that lists media behind a login when browsing requires one.

    Direct links (a video, an image, a shared folder) never use this, so they keep
    working for visitors who are not signed in. With `empty`, an anonymous visitor
    gets that JSON value instead of a 401, for side panels such as suggestions
    that should just come up blank on a direct-link page.
    """
    def wrap(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated and browse_requires_login():
                if empty is not None:
                    return jsonify(empty)
                return Response(status=401, response='Sign in to browse this Fireshare.')
            return f(*args, **kwargs)
        return decorated
    return wrap


def admin_required(f):
    """Require an administrator."""
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if not current_user.admin:
            return Response(status=403, response='Admin access required.')
        return f(*args, **kwargs)
    return decorated


def require_perm(*permissions):
    """Require that the user holds at least one of the named capabilities.

    Admins satisfy every check via User.can(). Ownership-scoped actions still need
    a per-object test — see require_media_perm and User.can_modify.
    """
    def wrapper(f):
        @wraps(f)
        @login_required
        def decorated(*args, **kwargs):
            if not any(current_user.can(p) for p in permissions):
                return Response(status=403, response='Permission denied.')
            return f(*args, **kwargs)
        return decorated
    return wrapper


def json_body(f):
    """Provide a guaranteed-dict JSON body, rejecting anything else with a 400.

    request.get_json() raises on a malformed or absent body and returns bare
    scalars for input like `"x"` or `5`, both of which would otherwise surface as
    a 500 or an AttributeError deeper in the handler.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        body = request.get_json(silent=True)
        if body is None:
            body = {} if not request.data else None
        if not isinstance(body, dict):
            return jsonify({'error': 'Expected a JSON object body.'}), 400
        request.json_body = body
        return f(*args, **kwargs)
    return decorated
