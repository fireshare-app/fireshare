"""Whether Fireshare can still be signed in to with the credentials it ships with.

The bootstrap administrator is created as admin / admin unless ADMIN_USERNAME and
ADMIN_PASSWORD say otherwise, and the published images set both to admin. Whether
those still work is a fact about the account, not about the environment: the
password can be changed in Fireshare at any time, and is kept across restarts.
"""
from functools import lru_cache

from werkzeug.security import check_password_hash

DEFAULT_ADMIN_USERNAME = 'admin'
DEFAULT_ADMIN_PASSWORD = 'admin'
DEFAULT_CREDENTIALS_WARNING = "You are using the Default Login-Credentials, please consider changing it."


@lru_cache(maxsize=64)
def _is_default_password_hash(password_hash):
    # The check is a deliberately slow hash, and Settings asks on every visit. A
    # password change stores a new salted hash, so the answer for a given hash
    # never goes stale.
    try:
        return check_password_hash(password_hash, DEFAULT_ADMIN_PASSWORD)
    except ValueError:
        # A hash in a format werkzeug no longer reads cannot be the default.
        return False


def uses_default_password(user):
    """True when this account's password is the shipped default."""
    return bool(user is not None and user.password) and _is_default_password_hash(user.password)


def default_credentials_in_use():
    """True while an active administrator can sign in as admin / admin."""
    from . import db
    from .models import User

    admin = (User.query
             .filter(db.func.lower(User.username) == DEFAULT_ADMIN_USERNAME,
                     User.admin == True,  # noqa: E712 (SQL comparison)
                     User.disabled == False)  # noqa: E712
             .first())
    return uses_default_password(admin)
