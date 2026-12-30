"""Throttling for the password step of login.

The MFA step already caps attempts per pending session, but the password check in
front of it had none, so a known username — most usefully the default `admin` this
application itself warns operators to change — could be guessed at as fast as the
server would answer.

The counting is failure_throttle's, shared by every worker process.

Two limits apply together:

* per source IP, which stops the ordinary case of one host working through a
  password list, and also catches it spraying many usernames at once;
* per source IP *and* username, which trips sooner on a single targeted account.

Neither is keyed on the username alone, deliberately. A global per-account lockout
would let anyone on the internet lock a known username — again, most usefully
`admin` — out of their own instance by failing logins on purpose.
"""

from .failure_throttle import FailureThrottle

MAX_FAILURES_PER_IP = 30
MAX_FAILURES_PER_ACCOUNT = 10

_throttle = FailureThrottle('login')


def _limits(ip, username):
    return ((f"ip:{ip}", MAX_FAILURES_PER_IP),
            (f"account:{ip}|{(username or '').strip().lower()}", MAX_FAILURES_PER_ACCOUNT))


def retry_after(ip, username):
    """Seconds the caller must wait, or 0 when the attempt may proceed."""
    return _throttle.retry_after(_limits(ip, username))


def record_failure(ip, username):
    _throttle.record_failure(_limits(ip, username))


def clear(ip, username):
    """Forget the failures for an address/account pair after a success."""
    _throttle.clear(_limits(ip, username))
