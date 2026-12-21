"""Live chat's emotes: BetterTTV's best-known ones, typed by the same codes as on
Twitch (`catJAM`, `KEKW`, `monkaS`). A word of a message that is exactly a code
shows as the emote; the rest stays text.

The images are BetterTTV's, fetched once from its CDN by the server and kept in
<processed>/streams/emotes/ (api/live_stream.py emote_image), so a viewer's
browser never asks BetterTTV for anything, and a cached emote keeps working when
the server can't reach it. An admin can fetch them all ahead of time from
Settings › Live streaming (start_download).

Picked from the emotes most used across a couple dozen big Twitch channels, plus
BetterTTV's own global set; most used first, which is the picker's order. NSFW
ones and those tied to one streamer are left out.
"""
import json
import os
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import logger, live_streaming as live

# (code, BetterTTV id, animated)
EMOTES = (
    ('catJAM', '5f1b0186cf6d2144653d2970', True),
    ('KEKW', '5d793f2e14011815db9377d2', True),
    ('Clap', '55b6f480e66682f576dd94f5', True),
    ('EZ', '5590b223b344e2c42a9e28e3', False),
    ('pepeJAM', '5b77ac3af7bddc567b1d5fb2', True),
    ('modCheck', '5d7eefb7c0652668c9e4d394', True),
    ('WAYTOODANK', '5ad22a7096065b6c6bddf7f3', True),
    ('Pog', '5f4fc5dc3769246c0320e3db', True),
    ('PogU', '5e4e7a1f08b4447d56a92967', False),
    ('POGGERS', '58ae8407ff7b7276f8e594f2', False),
    ('pepeD', '5b1740221c5a6065a7bad4b5', True),
    ('TeaTime', '56f6eb647ee3e8fc6e4fe48e', True),
    ('KKool', '56c2cff2d9ec6bf744247bf1', True),
    ('DonoWall', '5efcd82551e3910deed68751', True),
    ('pepeMeltdown', '5ba84271c9f0f66a9efc1c86', True),
    ('NOPERS', '5ec39a9db289582eef76f733', True),
    ('NONONO', '63b6b4cd92686dedce34d6a8', True),
    ('NODDERS', '5eadf40074046462f7687d0f', True),
    ('ppHop', '5a9578d6dcf3205f57ba294f', True),
    ('PepegaAim', '5d0d7140ca4f4b50240ff6b4', True),
    ('COGGERS', '5ab6f0ece1d6391b63498774', True),
    ('peepoHey', '5c0e1a3c6c146e7be4ff5c0c', True),
    ('HYPERCLAP', '5b35ca08392c604c5fd81874', True),
    ('peepoClap', '5d38aaa592fc550c2d5996b8', True),
    ('ppOverheat', '5b3e953a2c8a38720760c7f7', True),
    ('GuitarTime', '576befd71f520d6039622f7e', True),
    ('OMEGALUL', '583089f4737a8e61abb0186b', False),
    ('LULW', '5dc79d1b27360247dd6516ec', False),
    ('PepeHands', '59f27b3f4ebd8047f54dee29', False),
    ('Sadge', '5e0fa9d40550d42106b8a489', False),
    ('PauseChamp', '5cd6b08cf1dac14a18c4b61f', False),
    ('COPIUM', '5f64475bd7160803d895a112', False),
    ('Clueless', '60419081306b602acc5972c9', False),
    ('Looking', '6436bb8748b8cab3008408ac', False),
    ('Aware', '6151c623b63cc97ee6d39040', True),
    ('GIGACHAD', '609431bc39b5010444d0cbdc', True),
    ('BBoomer', '5c447084f13c030e98f74f58', True),
    ('ratJAM', '5f43037db2efd65d77e8a88f', True),
    ('lebronJAM', '5fa939a9f32aa26441c83a70', True),
    ('monkaTOS', '5a7fd054b694db72eac253f4', True),
    ('monkaSTEER', '5ed0fd17f54be95e2a835054', True),
    ('monkaW', '59ca6551b27c823d5b1fd872', False),
    ('monkaHmm', '5aa16eb65d4a424654d7e3e5', False),
    ('monkaX', '58e5abdaf3ef4c75c9c6f0f9', True),
    ('monkaSHAKE', '58d867c84c25f4458349ecc7', True),
    ('monkaGIGA', '58c36ac73c3bbd3e016b6e60', False),
    ('monkaOMEGA', '5981e21aeaab4f3320e73abe', False),
    ('OuttaPocket', '5ebfbb8bec17d81685a51621', True),
    ('WICKED', '608c699d39b5010444d094ef', True),
    ('PepePls', '55898e122612142e6aaa935b', True),
    ('PepegaPls', '5c04b07db4297124fa9d165e', True),
    ('Pepega', '5aca62163e290877a25481ad', False),
    ('HACKERMANS', '5b490e73cf46791f8491f6f4', True),
    ('5Head', '5d6096974932b21d9c332904', False),
    ('Chatting', '618c77311f8ff7628e6d5b8f', True),
    ('AYAYA', '58493695987aab42df852e0f', False),
    ('ayayaJAM', '5fb639f72d6c386f224a0679', True),
    ('AYAYASmile', '5bb4428a15de0d34b7345e45', True),
    ('pikaOMG', '5bec16e1c3cac7088d09bdd7', True),
    ('PikaWan', '589a694589782d0a4887e934', True),
    ('pikachuDance', '5ade3df295d511656502206c', True),
    ('PartyKirby', '5c3a9d8bbaa7ba09c9cfca37', True),
    ('nekoCheer', '609454e539b5010444d0cd63', True),
    ('hutaoPls', '60ce065a8ed8b373e4216588', True),
    ('nyaBleh', '619c84dab50549e7e50087b7', True),
    ('pepoWeebSmash', '5dfdd56dc6f4490d9f859f33', True),
    ('RIPBOZO', '6066beb6a407570b72f298fd', True),
    ('DinkDonk', '6371be7eb9076d0aaebbf1ce', True),
    ('blobDance', '5ada077451d4120ea3918426', True),
    ('ModTime', '5e1b12868af14b5f1b43921d', True),
    ('Modge', '5f860a71e016be4a882fbe35', True),
    ('MODS', '603451b77c74605395f3295d', True),
    ('PETTHEMODS', '5f24435d713a6144748a91c7', True),
    ('FeelsLagMan', '56758c29bf317838643c7e97', True),
    ('FeelsLateMan', '5b245c9c5ea9d964f4001599', True),
    ('FeelsRainMan', '57850b9df1bf2c1003a88644', True),
    ('FeelsStrongMan', '58facc4aaffae60eac088397', False),
    ('FeelsOkayMan', '5803757f3d506fea7ee35267', False),
    ('FeelsWeirdMan', '5603731ce5fc5eff1de93229', False),
    ('FeelsDankMan', '5d6209854932b21d9c333195', False),
    ('billyReady', '58763fcecb2b7248f8b9b0cf', True),
    ('PogO', '5e9cdca974046462f7673006', False),
    ('PagChomp', '5f284a13cf6d2144653dee4a', False),
    ('PagMan', '5e87b595acae25096140ca84', False),
    ('OkayChamp', '5d2eb3dfabb461681ab7d4fb', False),
    ('SillyChamp', '5dfd60a78245800d97562206', False),
    ('WeirdChamp', '617fb8ce1f8ff7628e6be09c', False),
    ('VeryPog', '6339402de6cf26500b424dbe', True),
    ('HYPERS', '5980af4e3a1ac5330e89dc76', False),
    ('peepoShy', '5eaa12a074046462f768344b', True),
    ('peepoArrive', '5d922afbc0652668c9e52ead', True),
    ('peepoLeave', '5d324913ff6ed36801311fd2', True),
    ('peepoTalk', '608f154f39b5010444d0a765', True),
    ('peepoRun', '5bc7ff14664a3b079648dd66', True),
    ('peepoGiggles', '5e0bcf69031ec77bab473476', True),
    ('peepoCheer', '5e11ddb63267f72103fd5ab9', True),
    ('peepoHappy', '5a16ee718c22a247ead62d4a', False),
    ('peepoSad', '5a16ddca8c22a247ead62ceb', False),
    ('peepoLove', '5a5e0e8d80f53146a54a516b', False),
    ('peepoChef', '617fc1921f8ff7628e6be1d0', False),
    ('pepeSmoke', '5b15162147c7bf3bfc0b9c76', True),
    ('PepeS', '59420c88023a013b50774872', True),
    ('pepeLaugh', '59b73909b27c823d5b1f6052', False),
    ('PepeLaugh', '5c548025009a2e73916b3a37', True),
    ('PepoDance', '5a6edb51f730010d194bdd46', True),
    ('Jammies', '5d2dc7dcff6ed3680130eb6d', True),
    ('VIBE', '6228bfe606fd6a9f5be69c39', True),
    ('headBang', '57320689d69badf9131b82c4', True),
    ('DrumTime', '57e4b390406f80941f95e23e', True),
    ('PianoTime', '5b4d2e45b7b52c3958c8f5cf', True),
    ('WineTime', '5c8b071bc9b377041a1b2506', True),
    ('AlienPls', '5805580c3d506fea7ee357d6', True),
    ('popCat', '5fa8f232eca18f6455c2b2e1', True),
    ('catKISS', '5f455410b2efd65d77e8cb14', True),
    ('nyanPls', '5c1bd9e4f7fd1c1c345d0868', True),
    ('borpaSpin', '60555b35306b602acc5a0426', True),
    ('Drake', '5e42e43ad736527d5cd2c616', True),
    ('NOOO', '5fd1610acbd462462d56cd7d', True),
    ('OOOO', '5e5300e6751afe7d553e4351', True),
    ('AYOOO', '61b199c1002cdeedc21ecbd9', True),
    ('HUHH', '6220c51b06fd6a9f5be613b4', True),
    ('AINTNOWAY', '63b23471d3c04b5c45123ed5', True),
    ('LETSGO', '6072c12539b5010444cfd137', True),
    ('LETHIMCOOK', '63add7e491ab7f35abe0bcbd', False),
    ('HAPPIES', '5f914b3d40eb9502e222ae6a', True),
    ('GAMBA', '617503621f8ff7628e6ac6d7', True),
    ('NOTED', '602b87abd049042e32dc4709', True),
    ('Nerdge', '5ff94c895362e1049403662a', True),
    ('Prayge', '5f3ef6123212445d6fb49f1a', False),
    ('Bedge', '608b335539b5010444d08c55', False),
    ('Deadge', '615f1909b63cc97ee6d53c6a', False),
    ('Madge', '5f4f4fa23769246c0320de37', False),
    ('Okayge', '5dfd5fd19e2cd00d968d3a4d', False),
    ('Susge', '5f9f27ca40eb9502e2238a65', False),
    ('Stare', '61eb0f3606fd6a9f5be19987', False),
    ('ICANT', '625100153c6f14b68844c3b9', False),
    ('KEKL', '6211428206fd6a9f5be50250', False),
    ('Classic', '635006ec9bb828a9f0d408d7', True),
    ('Cinema', '656aa21f807721a57bffd6fc', False),
    ('Saved', '5e56da6a95a74a54e385bccc', True),
    ('SCATTER', '63dfb3ffdc781fe9bd16b2bf', True),
    ('Okayeg', '5de9cb6191129e77b47ca987', False),
    ('Glorp', '658f28f95e7e78960777148d', False),
    # BetterTTV's global set
    ('FeelsGoodMan', '566c9fde65dbbdab32ec053e', False),
    ('FeelsBadMan', '566c9fc265dbbdab32ec053b', False),
    ('FeelsAmazingMan', '5733ff12e72c3c0814233e20', False),
    ('FeelsBirthdayMan', '55b6524154eefd53777b2580', False),
    ('monkaS', '56e9f494fff3cc5c35e5287e', False),
    ('haHAA', '555981336ba1901877765555', False),
    ('LuL', '567b00c61ddbe1786688a633', False),
    ('KKona', '566ca04265dbbdab32ec054a', False),
    ('SourPls', '566ca38765dbbdab32ec0560', True),
    ('D:', '55028cd2135896936880fdd7', False),
    ('NaM', '566ca06065dbbdab32ec054e', False),
    ('RarePepe', '555015b77676617e17dd2e8e', False),
    (':tf:', '54fa8f1401e468494b85b537', False),
    ('bUrself', '566c9f3b65dbbdab32ec052e', False),
    ('ShoopDaWhoop', '54fa932201e468494b85b555', False),
    ('WatChuSay', '54fa99b601e468494b85b55d', False),
    ('AngelThump', '566ca1a365dbbdab32ec055b', False),
    ('VisLaud', '550352766f86a5b26c281ba2', False),
    ('DogChamp', '5ffdf28dc96152314ad63960', False),
)

CODES = frozenset(code for code, _, _ in EMOTES)
IDS = frozenset(eid for _, eid, _ in EMOTES)
SIZES = ('1x', '2x')
CDN = 'https://cdn.betterttv.net/emote/{id}/{size}.webp'
MAX_BYTES = 4 * 1024 * 1024
# A download's progress, in the cache folder so every gunicorn worker sees it.
JOB_FILE = 'download.json'
# A job that hasn't written progress in this long died with its worker.
JOB_STALE_SECONDS = 120


def as_json():
    return [{'code': code, 'id': eid, 'animated': animated} for code, eid, animated in EMOTES]


def cache_dir(app=None):
    return live.live_root(app) / 'emotes'


def cached_path(emote_id, size, app=None):
    return cache_dir(app) / f'{emote_id}-{size}.webp'


# When fetching an emote last failed, by (id, size): until RETRY_SECONDS have
# passed it isn't tried again, so a server that can't reach BetterTTV answers
# at once instead of holding a request thread on each image every viewer asks for.
RETRY_SECONDS = 300
_failed = {}


def _download(emote_id, size):
    """The image's bytes from BetterTTV, or None (logged) for any failure: no
    answer, a wrong one, too big, or cut short."""
    url = CDN.format(id=emote_id, size=size)
    chunks, n = [], 0
    try:
        with requests.get(url, timeout=(5, 10), stream=True) as r:
            ctype = r.headers.get('Content-Type')
            if r.status_code != 200 or ctype != 'image/webp':
                logger.warning(f'Emote {emote_id}: BetterTTV answered {r.status_code} ({ctype})')
                return None
            # iter_content, not r.raw: requests turns a connection lost or timed
            # out mid-body into a RequestException.
            for chunk in r.iter_content(64 * 1024):
                n += len(chunk)
                if n > MAX_BYTES:
                    logger.warning(f'Emote {emote_id}: larger than {MAX_BYTES} bytes')
                    return None
                chunks.append(chunk)
            expected = r.headers.get('Content-Length')
            encoded = r.headers.get('Content-Encoding') not in (None, 'identity')
    except requests.RequestException as e:
        logger.warning(f'Emote {emote_id}: could not fetch it from BetterTTV ({e})')
        return None
    if not n:
        return None
    # A connection closed early can end the body without an error: never keep a
    # partial image, which would be served as immutable for a year.
    if expected and expected.isdigit() and not encoded and int(expected) != n:
        logger.warning(f'Emote {emote_id}: got {n} of {expected} bytes')
        return None
    return b''.join(chunks)


def fetch(emote_id, size, app=None, retry=False):
    """The emote's image in the cache, fetched from BetterTTV first if it isn't
    there yet; None when it can't be had. A failure isn't tried again for
    RETRY_SECONDS unless `retry` (an admin's Download emotes)."""
    path = cached_path(emote_id, size, app)
    if path.is_file():
        return path
    key = (emote_id, size)
    if not retry and time.monotonic() - _failed.get(key, float('-inf')) < RETRY_SECONDS:
        return None
    body = _download(emote_id, size)
    if body is not None:
        tmp = path.with_name(f'{path.name}.{secrets.token_hex(4)}.tmp')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(body)
            os.replace(tmp, path)
        except OSError as e:
            logger.warning(f'Emote {emote_id}: could not save it ({e})')
            tmp.unlink(missing_ok=True)
            body = None
    if body is None:
        _failed[key] = time.monotonic()
        return None
    _failed.pop(key, None)
    return path


def _all():
    return [(eid, size) for _, eid, _ in EMOTES for size in SIZES]


def _read_job(app=None):
    try:
        return json.loads((cache_dir(app) / JOB_FILE).read_text())
    except (OSError, ValueError):
        return {}


def _write_job(job, app=None):
    d = cache_dir(app)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f'{JOB_FILE}.{secrets.token_hex(4)}.tmp'
    tmp.write_text(json.dumps(job))
    os.replace(tmp, d / JOB_FILE)


def cache_state(app=None):
    """How many of the emotes' images the server has: {cached, total, running,
    failed}. failed is how many the last download couldn't get."""
    images = _all()
    cached = sum(1 for eid, size in images if cached_path(eid, size, app).is_file())
    job = _read_job(app)
    running = bool(job.get('running')) and time.time() - job.get('at', 0) < JOB_STALE_SECONDS
    return {'cached': cached, 'total': len(images), 'running': running,
            'failed': 0 if running else int(job.get('failed') or 0)}


_lock = threading.Lock()


def start_download(app):
    """Fetch every emote's images the server doesn't have yet, in the background.
    False when a download is already running."""
    with _lock:
        if cache_state(app)['running']:
            return False
        _write_job({'running': True, 'at': time.time(), 'failed': 0}, app)

    def run():
        missing = [(eid, size) for eid, size in _all() if not cached_path(eid, size, app).is_file()]
        failed = 0
        def one(job):
            try:
                return fetch(job[0], job[1], app, retry=True)
            except Exception:
                logger.exception(f'Emote {job[0]}: download failed')
                return None

        try:
            with ThreadPoolExecutor(max_workers=6) as pool:
                for path in pool.map(one, missing):
                    if path is None:
                        failed += 1
                    _write_job({'running': True, 'at': time.time(), 'failed': failed}, app)
        finally:
            _write_job({'running': False, 'at': time.time(), 'failed': failed}, app)
            if failed:
                logger.warning(f'Emote download: {failed} of {len(missing)} images could not be fetched')

    threading.Thread(target=run, name='emote-download', daemon=True).start()
    return True
