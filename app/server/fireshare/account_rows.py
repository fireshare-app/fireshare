"""The rows that name an account, and what becomes of each when the account is deleted.

SQLite doesn't enforce the foreign keys here, so deleting an account leaves every row
that names it as it was. SQLite also gives the next new account the id of the last one
deleted, so a row left naming the old id becomes the new account's: its upload tokens
would upload as the new account, and its live room would come with the stream key,
the private link, the saved streams and the bans.

Every column that references user.id is listed in _references (a test fails when one
is missing). Deleting an account clears them for that account (forget), and the server
clears them at each start for accounts that are already gone (sweep): the ones deleted
by a version that left rows behind.
"""
from sqlalchemy import select

from . import db, logger, signup, trash

# What happens to a row that names a deleted account: the column is emptied and the
# row stays, or the row goes.
CLEAR = 'clear'
DELETE = 'delete'


def _references():
    from .models import (Video, Image, Collection, CollectionVideo, CollectionMember, VideoWatch,
                         UploadToken, LiveChannel, LiveBroadcast, LiveChatMessage, LiveChatRestriction,
                         EditRender, VideoComment, CollectionComment, VideoMoment, VideoReaction, ShareLink, LiveMarker, LivePoll,
                         LivePollVote, AppCapture, AppSession, ServerInvite, ServerInviteUse, AccountSignup, RoomMessage, RoomReaction, RoomRead,
                         PrivateDevice, PrivateFile, PrivateMail, PrivatePerson, PrivateTraffic)
    return [
        # Media and collections outlive whoever added them, with nobody named.
        (Video.uploaded_by, CLEAR),
        (Image.uploaded_by, CLEAR),
        # A clip of the account's stream stays its maker's.
        (Video.source_user_id, CLEAR),
        (Collection.created_by, CLEAR),
        (CollectionVideo.added_by, CLEAR),
        # Access granted to the account, what it watched, and what signs in as it.
        (CollectionMember.user_id, DELETE),
        (VideoWatch.user_id, DELETE),
        (UploadToken.user_id, DELETE),
        # The live room goes, with its stream key and private link. Its streams stay
        # with no account, which is how a VOD only administrators open is kept
        # (api/live_stream.py). Chat messages keep the name they were sent under.
        # Timeouts and bans on the account go; the ones it gave stay, and moderators
        # lift them.
        (LiveChannel.user_id, DELETE),
        (LiveBroadcast.user_id, CLEAR),
        (LiveChatMessage.user_id, CLEAR),
        (LiveChatRestriction.user_id, DELETE),
        (LiveChatRestriction.created_by, CLEAR),
        # A render started by the account finishes, and is in nobody's tray.
        (EditRender.user_id, CLEAR),
        # What the account deleted stays in the trash, for administrators.
        (Video.deleted_by, CLEAR),
        (Image.deleted_by, CLEAR),
        # Comments keep the name they were sent under. Reactions go, and so do the
        # share links it made: nobody would be left to know of them or revoke them.
        (VideoComment.user_id, CLEAR),
        (CollectionComment.user_id, CLEAR),
        (VideoMoment.user_id, CLEAR),
        (VideoReaction.user_id, DELETE),
        (ShareLink.created_by, DELETE),
        # Markers, polls and votes belong to the stream.
        (LiveMarker.user_id, CLEAR),
        (LivePoll.created_by, CLEAR),
        (LivePollVote.user_id, CLEAR),
        # Its devices are signed out, and the invites it made stop working. Which invite
        # made it goes too. Room messages keep the name they were sent under.
        (AppSession.user_id, DELETE),
        (AppCapture.user_id, DELETE),
        (ServerInvite.created_by, DELETE),
        (ServerInviteUse.user_id, DELETE),
        # Where it was made from is remembered for a while (signup.mark_removed).
        (AccountSignup.user_id, CLEAR),
        (RoomMessage.user_id, CLEAR),
        (RoomReaction.user_id, DELETE),
        (RoomRead.user_id, DELETE),
        # The keys of its PCs, and the private messages and files to and from it that wait. Its PCs'
        # one-time keys go before (private_messages.forget_account).
        (PrivateDevice.user_id, DELETE),
        (PrivateMail.to_user, DELETE),
        (PrivateMail.from_user, DELETE),
        (PrivateFile.from_user, DELETE),
        (PrivateFile.to_user, DELETE),
        (PrivateTraffic.user_id, DELETE),
        (PrivatePerson.user_id, DELETE),
        (PrivatePerson.other_id, DELETE),
    ]


def _name(column):
    return f'{column.class_.__tablename__}.{column.key}'


def _apply(column, action, condition):
    # What is in the trash names accounts too, and can be restored.
    with trash.included():
        rows = column.class_.query.filter(condition)
        if action == DELETE:
            return rows.delete(synchronize_session=False)
        return rows.update({column.key: None}, synchronize_session=False)


def _forget_gone_invites():
    """Clear which invite made an account where that invite went with its maker's: SQLite
    gives its id to a new one, and revoking that could disable this account."""
    from .models import ServerInvite, ServerInviteUse
    column = ServerInviteUse.invite_id
    return {_name(column): _apply(column, CLEAR, db.and_(column.isnot(None), column.not_in(select(ServerInvite.id))))}


def forget(user_id):
    """Clear every row that names this account, in the caller's transaction (the
    caller deletes the account and commits). Returns how many rows each column had,
    by '<table>.<column>'."""
    signup.mark_removed(user_id)
    cleared = {_name(column): _apply(column, action, column == user_id) for column, action in _references()}
    return cleared | _forget_gone_invites()


def sweep():
    """Clear the rows that name an account that isn't there, and commit. Returns how
    many there were.

    A stream still live or being made into its VOD is left for the next start: its
    account's id is how the live service finds its recording (live_streaming.finalize)."""
    from .models import User, LiveBroadcast
    if db.session.query(User.id).first() is None:
        # Every row would look orphaned. There is always an administrator, so this
        # is a database in no state to clean up from.
        return 0
    accounts = select(User.id)
    found = {}
    for column, action in _references():
        gone = db.and_(column.isnot(None), column.not_in(accounts))
        if column.class_ is LiveBroadcast:
            gone = db.and_(gone, LiveBroadcast.status.not_in(('live', 'processing')))
        count = _apply(column, action, gone)
        if count:
            found[_name(column)] = count
    found.update({name: count for name, count in _forget_gone_invites().items() if count})
    db.session.commit()
    if found:
        logger.info(f"Cleared {sum(found.values())} row(s) that named deleted accounts: "
                    + ', '.join(f'{name} ({count})' for name, count in sorted(found.items())))
    return sum(found.values())
