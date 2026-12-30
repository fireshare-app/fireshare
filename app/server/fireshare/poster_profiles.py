"""Profiles for people who post videos and images somewhere else.

A chat bot that saves someone's post (media_import.py) can have it go under a profile
of theirs, so everyone finds their posts in one place. It says who posted something with
a key: an id of its own for that person, always the same one.

A profile is an account without a password, so nobody can sign in to it, and it may do
nothing at all (User.can). An administrator who makes a setup link for it turns it into its owner's
account, with their videos in it.

Someone who has an account here already can have their posts go under that instead, once
an administrator says which one it is (link).

Only the key ties a person to a profile or account, never a name: someone who calls themselves
what an account here is called gets a profile of their own.
"""
import hashlib
import io
import re
import unicodedata
from datetime import datetime
from urllib.parse import urlsplit

import requests

from . import db, logger, permissions as perms, trash, util
from .models import Image, User, Video

_KEY = re.compile(r'[A-Za-z0-9_-]{16,64}')


def is_key(value):
    return isinstance(value, str) and _KEY.fullmatch(value) is not None


def find(key):
    """The account of the person with this key, or None."""
    return User.query.filter_by(poster_key=key).first() if key else None


def _signs_in(user):
    """Whether someone signs in to this account, or will once they use its setup link. Any
    other would become a profile with a key on it (User.profile_only)."""
    return bool(user.password or user.invite_token_hash or user.admin) and not user.disabled


def accounts():
    """The accounts a person's posts can go under, and disabled ones that get someone's still."""
    return [u for u in User.query.order_by(db.func.lower(User.username))
            if _signs_in(u) or (u.disabled and u.poster_key and not u.profile_only)]


def has_account(key):
    """Whether the person with this key has an account here, not only a profile."""
    user = find(key)
    return user is not None and not user.profile_only


def unused(keys):
    """(those of these keys that nobody here has, those whose profile has nothing under it).
    What is in the trash counts as under it, since it can be restored. A hidden profile is
    kept out of sight by an administrator, so it is never called empty: it would come back
    for everyone to see with its person's next post."""
    users = {u.poster_key: u for u in User.query.filter(User.poster_key.in_(keys))}
    with trash.included():
        used = {uploader for model in (Video, Image) for uploader, in
                db.session.query(model.uploaded_by).filter(model.uploaded_by.in_([u.id for u in users.values()])).distinct()}
    return ([k for k in keys if k not in users],
            [k for k, u in users.items() if u.profile_only and u.profile_public and not u.disabled and u.id not in used])


def _free_username(name):
    """A username like the name, that no account has: bilbo, or bilbo-2."""
    plain = unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().lower()
    base = re.sub(r'[^a-z0-9]+', '-', plain).strip('-')[:15].strip('-')
    # Someone may go by two letters where they post.
    if base and len(base) < perms.USERNAME_MIN_LENGTH:
        base = f'{base}-member'
    if perms.username_error(base):
        base = 'member'
    taken = {(username or '').lower() for username, in db.session.query(User.username)}
    username, n = base, 1
    while username in taken:
        n += 1
        username = f'{base}-{n}'
    return username


def for_poster(key, name, source):
    """(the person's account, whether it was made just now). A profile goes by the name
    its person has now; an account someone signs in to keeps the one it has. `source` is
    where they post, for the list of accounts. Commits."""
    name = perms.clean_display_name(name)
    # Two at once, in either worker, mustn't both find that there is none.
    with util.video_lock('poster-profiles'):
        user = find(key)
        made = user is None
        if made:
            user = User(username=_free_username(name), display_name=name, poster_key=key, poster_source=source,
                        admin=False, disabled=False, profile_public=True, avatar_version=0,
                        created_at=datetime.utcnow())
            db.session.add(user)
        elif name and user.profile_only and user.display_name != name:
            user.display_name = name
        db.session.commit()
    return user, made


def set_picture(user_id, url):
    """Give a profile its person's picture from this address (media_import.clean_url), or
    take it off when they have none. The address is fetched once, and never stored or
    logged. Going without one is no reason to fail, so nothing is raised."""
    from .api.profile import AVATAR_MAX_UPLOAD_BYTES, _store_profile_image, remove_avatar_files
    user = db.session.get(User, user_id)
    # An account someone signs in to has a picture of their own choosing.
    if user is None or not user.profile_only:
        return
    mark = hashlib.sha256(urlsplit(url).path.encode()).hexdigest() if url else None
    if mark == user.poster_avatar:
        return
    try:
        if url:
            got = b''
            with requests.get(url, stream=True, allow_redirects=False, timeout=(5, 10)) as response:
                if response.status_code != 200:
                    raise ValueError(f'answered with {response.status_code}')
                for chunk in response.iter_content(64 * 1024):
                    got += chunk
                    if len(got) > AVATAR_MAX_UPLOAD_BYTES:
                        break
            error = _store_profile_image(user, io.BytesIO(got), 'avatar')
            if error:
                raise ValueError(error)
            user.avatar_version = (user.avatar_version or 0) + 1
        else:
            remove_avatar_files(user.id)
            user.avatar_version = 0
            user.avatar_animated = False
        user.poster_avatar = mark
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        # A request's own error names the address.
        why = str(e) if isinstance(e, ValueError) and not isinstance(e, requests.RequestException) else type(e).__name__
        logger.warning(f"Could not get a poster's picture: {why}")


def drop(user_id):
    """Take back a profile made for a post that then wasn't saved."""
    User.query.filter_by(id=user_id).delete()
    db.session.commit()


def _hand_over(from_id, to_id, ids=None, **where):
    """Make one account's videos and images another's: all of them, or those with these ids,
    and then also those that are nobody's, since the account they were under was deleted."""
    # In the trash too: they can be restored.
    with trash.included():
        for model, its_id in ((Video, Video.video_id), (Image, Image.image_id)):
            mine = model.query.filter_by(**where).filter(
                model.uploaded_by == from_id if ids is None else
                db.or_(model.uploaded_by == from_id, model.uploaded_by.is_(None)))
            for some in [mine] if ids is None else [mine.filter(its_id.in_(ids[n:n + 500])) for n in range(0, len(ids), 500)]:
                # The account says whose they are now, so they don't.
                some.update({'uploaded_by': to_id} | ({} if ids is None else {'credited_to': None}), synchronize_session=False)


def link(key, username, source, heir, media_ids=(), media_source=None):
    """Have a person's posts go under the account with this username from now on. Returns the
    account, or None when there is none that someone signs in to.

    What is under a profile of theirs moves there and the profile goes. So do those of
    `media_ids` that are `heir`'s or nobody's and came from `media_source`: saved before they
    had either, or left by a profile or account of theirs that was deleted.
    An account gets one person's posts, and a person has one account: this takes the place of
    any link either had."""
    # Not while something of theirs is being added under what they had.
    with util.video_lock('import-add'), util.video_lock('poster-profiles'):
        user = User.query.filter_by(username=username).first()
        if user is None or not _signs_in(user):
            return None
        before = find(key)
        if before is not None and before.id != user.id:
            forget(before, user)
        user.poster_key, user.poster_source, user.poster_avatar = key, source, None
        if heir is not None and media_ids:
            _hand_over(heir.id, user.id, list(media_ids), source_kind=media_source)
        db.session.commit()
    return user


def unlink(key):
    """Undo that. What is under the account stays there. Never touches a profile. Returns
    whether there was a link."""
    with util.video_lock('poster-profiles'):
        if not has_account(key):
            return False
        forget(find(key), None)
        return True


def forget(user, heir):
    """Undo the tie between a person and their profile, when they ask. The profile goes,
    and its videos and images become `heir`'s. An account someone signs in to is only untied.
    Returns whether it was deleted."""
    from .api.users import delete_account
    if not user.profile_only:
        user.poster_key = user.poster_source = user.poster_avatar = None
        db.session.commit()
        return False
    _hand_over(user.id, heir.id if heir else None)
    delete_account(user)
    return True
