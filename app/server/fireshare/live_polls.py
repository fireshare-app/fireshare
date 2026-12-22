"""Polls in a stream's chat (LivePoll, LivePollVote): one at a time, started and ended by
the streamer and moderators through the chat's socket (live_service.py). Everyone in the
room votes once, an account or a guest's address, and may change it until the poll ends.
The result stays in the chat replay."""
import json
from datetime import datetime, timedelta

from . import db
from .models import LivePoll, LivePollVote

MIN_OPTIONS, MAX_OPTIONS = 2, 5
MAX_QUESTION = 200
MAX_OPTION = 80
LENGTHS = (30, 60, 120, 300, 600)
# How long the result stays above the chat for someone who arrives after the end.
SHOW_RESULT_SECONDS = 120


class PollError(Exception):
    """A poll or vote that was refused, with a message fit to show whoever asked."""


def _line(value, most):
    return ' '.join(str(value or '').split())[:most].strip()


def is_open(poll, now=None):
    return poll.closed_at is None and poll.ends_at > (now or datetime.utcnow())


def start(b, offset_ms, question, options, seconds, user_id):
    question = _line(question, MAX_QUESTION)
    options = [_line(o, MAX_OPTION) for o in options] if isinstance(options, list) else []
    options = [o for o in options if o]
    if not question:
        raise PollError('Ask a question first.')
    if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        raise PollError('A poll takes 2 to 5 answers.')
    if len({o.lower() for o in options}) < len(options):
        raise PollError('Two of the answers are the same.')
    if seconds not in LENGTHS:
        raise PollError('A poll runs for 30 seconds to 10 minutes.')
    last = latest(b.id)
    if last is not None and is_open(last):
        raise PollError('End the poll that is on first.')
    now = datetime.utcnow()
    poll = LivePoll(broadcast_id=b.id, offset_ms=max(0, int(offset_ms)), question=question,
                    options=json.dumps(options), created_by=user_id, created_at=now,
                    ends_at=now + timedelta(seconds=seconds))
    db.session.add(poll)
    db.session.commit()
    return poll


def latest(broadcast_id):
    return (LivePoll.query.filter_by(broadcast_id=broadcast_id)
            .order_by(LivePoll.id.desc()).first()) if broadcast_id else None


def _vote_of(poll_id, user_id, ip):
    q = LivePollVote.query.filter_by(poll_id=poll_id)
    if user_id is not None:
        return q.filter_by(user_id=user_id).first()
    return q.filter(LivePollVote.user_id.is_(None), LivePollVote.ip == ip).first() if ip else None


def choice_of(poll, user_id, ip):
    """The answer this account or guest chose, counted from 0, or None."""
    vote = _vote_of(poll.id, user_id, ip)
    return vote.choice if vote is not None else None


def vote(poll, user_id, ip, choice):
    """Count a vote, in place of the one this account or address gave before."""
    if not is_open(poll):
        raise PollError('That poll has ended.')
    if isinstance(choice, bool) or not isinstance(choice, int) or not 0 <= choice < len(json.loads(poll.options)):
        raise PollError("That isn't one of the answers.")
    if user_id is None and not ip:
        raise PollError("Your vote can't be told apart from others.")
    row = _vote_of(poll.id, user_id, ip)
    if row is None:
        row = LivePollVote(poll_id=poll.id, user_id=user_id, ip=ip if user_id is None else None,
                           created_at=datetime.utcnow())
        db.session.add(row)
    row.choice = choice
    db.session.commit()


def close(poll):
    """End a poll, now or when its time was up. Guests' addresses were only kept to
    count each once, and go."""
    if poll.closed_at is None:
        poll.closed_at = min(poll.ends_at, datetime.utcnow())
    LivePollVote.query.filter_by(poll_id=poll.id).update({'ip': None}, synchronize_session=False)
    db.session.commit()


def close_all(broadcast_id):
    for poll in LivePoll.query.filter_by(broadcast_id=broadcast_id, closed_at=None).all():
        close(poll)


def delete_of(broadcast_ids):
    """Delete the polls of these broadcasts (a list of ids or a query for them), and
    their votes. The caller commits."""
    polls = db.session.query(LivePoll.id).filter(LivePoll.broadcast_id.in_(broadcast_ids))
    LivePollVote.query.filter(LivePollVote.poll_id.in_(polls)).delete(synchronize_session=False)
    LivePoll.query.filter(LivePoll.broadcast_id.in_(broadcast_ids)).delete(synchronize_session=False)


def counts_of(polls):
    """{poll id: votes for each answer} for these polls, in one query."""
    out = {p.id: [0] * len(json.loads(p.options)) for p in polls}
    if out:
        rows = (db.session.query(LivePollVote.poll_id, LivePollVote.choice, db.func.count())
                .filter(LivePollVote.poll_id.in_(list(out))).group_by(LivePollVote.poll_id, LivePollVote.choice))
        for poll_id, choice, n in rows:
            if 0 <= choice < len(out[poll_id]):
                out[poll_id][choice] = n
    return out


def as_json(poll, counts, results=True, mine=None):
    """`left` is the seconds it still runs, so a viewer's clock doesn't matter. Without
    `results`, how each answer is doing is left out: a viewer sees that once they voted."""
    ended = not is_open(poll)
    left = 0 if ended else max(0, (poll.ends_at - datetime.utcnow()).total_seconds())
    return {'id': poll.id, 'at': poll.offset_ms, 'question': poll.question, 'options': json.loads(poll.options),
            'votes': sum(counts), 'counts': counts if results or ended else None, 'mine': mine,
            'left': round(left, 1), 'ended': ended}


def replay(broadcast_id):
    """A saved stream's polls with their results, in order."""
    polls = (LivePoll.query.filter_by(broadcast_id=broadcast_id)
             .order_by(LivePoll.offset_ms, LivePoll.id).all())
    counts = counts_of(polls)
    return [{**as_json(p, counts[p.id]), 'ended': True, 'left': 0} for p in polls]
