"""Folder rules: which game a video or image is tagged with for the folder it is in.

A rule covers its folder and everything beneath it, down to a folder with a rule of its
own: the closest rule wins. FolderRule is for videos and ImageFolderRule for images.
"""
from collections import Counter

from . import db
from .constants import DEFAULT_CONFIG
from .models import FolderRule, GameMetadata, Image, ImageFolderRule, ImageGameLink, Video, VideoGameLink

# Where a chat bot saves what was posted on Discord, in a folder for each channel.
DISCORD_FOLDER = 'discord'

# (media, its id's column, its links to games)
_KINDS = {FolderRule: (Video, Video.video_id, VideoGameLink, VideoGameLink.video_id),
          ImageFolderRule: (Image, Image.image_id, ImageGameLink, ImageGameLink.image_id)}


def upload_folders():
    """The folders uploads go in unless told otherwise, in lower case: they hold any game."""
    config = DEFAULT_CONFIG['app_config']
    return {config['admin_upload_folder_name'].lower(), config['public_upload_folder_name'].lower()}


def may_name_a_game(folder):
    """Whether a top-level folder's name is worth looking a game up by."""
    return folder.lower() not in upload_folders() | {DISCORD_FOLDER}


def folders_of(path):
    """The folders a file (or a folder) is in, the closest first: 'a/b' and 'a' for 'a/b/clip.mp4'."""
    parts = [part for part in path.replace('\\', '/').split('/') if part]
    return ['/'.join(parts[:n]) for n in range(len(parts) - 1, 0, -1)]


def closest(ruled, path):
    """Which of the folders with a rule covers the file at this path, or None."""
    return next((folder for folder in folders_of(path) if folder in ruled), None)


def rule_for(rule_model, path):
    """The rule that covers the file at this path, or None."""
    rules = {rule.folder_path: rule for rule in rule_model.query.filter(rule_model.folder_path.in_(folders_of(path)))}
    return rules.get(closest(rules, path))


def covered_by(rule_model, folder):
    """The videos or images that a rule on this folder covers."""
    media = _KINDS[rule_model][0]
    ruled = {rule.folder_path for rule in rule_model.query} | {folder}
    return [row for row in media.query.filter(media.path.startswith(f'{folder}/', autoescape=True))
            if closest(ruled, row.path) == folder]


def overview(rule_model, count_key):
    """Every folder with something in it or beneath it, for the settings page:

    parent          the folder it is in, when that is listed too
    rule            its own rule
    inherited_game  the game of the rule further up that covers it, when it has none
    suggested_game  the game most of what no rule covers in it has already
    uncovered       how much in it and beneath it no rule covers
    """
    media, media_id, links, link_id = _KINDS[rule_model]
    rules = {rule.folder_path: rule for rule in rule_model.query.all()}
    games = {game.id: game for game in GameMetadata.query.all()}
    game_of = dict(db.session.query(link_id, links.game_id).all())
    skipped = upload_folders()

    folders = {}
    for key, path in db.session.query(media_id, media.path).all():
        uncovered = closest(rules, path) is None
        for folder in folders_of(path):
            if folder.lower() in skipped:
                continue
            found = folders.setdefault(folder, {'count': 0, 'uncovered': 0, 'games': Counter()})
            found['count'] += 1
            found['uncovered'] += uncovered
            if uncovered and key in game_of:
                found['games'][game_of[key]] += 1

    result, suggested = [], {}
    # A folder always comes before what is in it.
    for folder in sorted(folders, key=lambda name: name.split('/')):
        found, rule = folders[folder], rules.get(folder)
        parent = next(iter(folders_of(folder)), None)
        above = rules.get(closest(rules, folder))
        most = games.get(found['games'].most_common(1)[0][0]) if found['games'] else None
        # Its channels each have a game of their own, if any. Beneath a folder, only what differs from it.
        if folder.lower() == DISCORD_FOLDER or (most and suggested.get(parent) == most.id):
            suggestion = None
        else:
            suggestion = most
        suggested[folder] = most.id if most and folder.lower() != DISCORD_FOLDER else None
        result.append({
            'folder_path': folder,
            'parent': parent if parent in folders else None,
            'rule': rule.json() if rule else None,
            'inherited_game': above.game.json() if above is not None and above.game and not rule else None,
            'suggested_game': suggestion.json() if suggestion else None,
            count_key: found['count'],
            'uncovered': found['uncovered'],
        })
    return result
