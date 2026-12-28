"""Quick Share: uploading without an account, the /q/ links, and the administrators' list
(../quick_share.py)."""
import re
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Response, current_app, jsonify, redirect, render_template, request, send_file
from flask_login import current_user

from .. import db, quick_share as quick, remote_storage, storage_usage
from ..models import QuickShare, QuickShareBlock, QuickShareReport, QuickShareTraffic, QuickShareUpload
from . import api
from .decorators import admin_required, json_body
from .helpers import public_base_url

KEY_HEADER = 'X-Quick-Share-Key'
PART_BYTES = 32 * 1024 * 1024
# The app's page, as nginx has it (prod.conf, /_internal/quick-page).
APP_PAGE = Path('/app/build/index.html')


def _is_admin():
    return current_user.is_authenticated and bool(current_user.admin)


def _refusable(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except quick.Refused as refused:
            db.session.rollback()
            return jsonify(refused.json()), refused.status
    return decorated


def _gone():
    return jsonify({'code': 'gone', 'error': 'This link has ended.'}), 404


def _time(value):
    return value.isoformat() + 'Z' if value else None


def _public(share, chosen):
    """What anyone with the link may know."""
    stopped = quick.paused(share, chosen) if share.status == 'ready' else None
    return {
        'code': share.code, 'kind': share.kind, 'name': share.name, 'status': share.status, 'paused': stopped,
        'size': share.size, 'width': share.width, 'height': share.height, 'duration': share.duration,
        'views': share.views, 'created_at': _time(share.created_at), 'expires_at': _time(share.expires_at),
        'media': f'/q/{share.code}/media.{share.extension}' if share.status == 'ready' else None,
        'poster': f'/q/{share.code}/{quick.poster_name(share)}'
                  if share.status == 'ready' and quick.poster_path(share).is_file() else None,
    }


# ---------------------------------------------------------------------------
# Uploading
# ---------------------------------------------------------------------------

@api.route('/api/quick', methods=['GET'])
def quick_share_info():
    """What the upload page says before anything is chosen: the limits, and whether this
    visitor can upload now."""
    chosen = quick.settings()
    # Only the box on other sites uses it (QuickShareEmbed.js).
    style = {'embed_css': chosen['embed_css']} if chosen['embed_css'] else {}
    if not chosen['enabled']:
        return jsonify({'enabled': False, **style})
    closed = None
    try:
        quick.check_open(quick.address(), chosen, unlimited=_is_admin())
    except quick.Refused as refused:
        closed = refused.json()
    return jsonify({
        'enabled': True, 'accept': chosen['accept'], 'max_bytes': int(quick.max_bytes(chosen)),
        'max_minutes': chosen['max_minutes'], 'expire_days': chosen['expire_days'],
        'uploads_per_hour': chosen['uploads_per_hour'], 'closed': closed, **style,
        **quick.elsewhere(chosen),
    })


@api.route('/api/quick', methods=['POST'])
@json_body
@_refusable
def quick_share_begin():
    body = request.json_body
    share, key = quick.begin(body.get('name'), body.get('size'), quick.address(), unlimited=_is_admin(),
                             embedded=body.get('embedded') is True)
    storage_usage.invalidate()
    return jsonify({**_public(share, quick.settings()), 'key': key, 'part_bytes': PART_BYTES}), 201


def _uploaders(code):
    """The quick share, when the request comes from who uploaded it."""
    share = QuickShare.query.filter_by(code=code).first()
    if share is None or not quick.holds_key(share, request.headers.get(KEY_HEADER)):
        raise quick.Refused('gone', 'This upload was removed.', 404)
    return share


@api.route('/api/quick/<code>/data', methods=['PUT'])
@_refusable
def quick_share_part(code):
    share = _uploaders(code)
    offset = request.args.get('offset', type=int)
    if offset is None:
        raise quick.Refused('offset', 'Say where this part goes.')
    if (request.content_length or 0) > PART_BYTES:
        raise quick.Refused('size', 'This part is too large.', 413)
    return jsonify({'received': quick.write_part(share, offset, request.stream)})


@api.route('/api/quick/<code>/finish', methods=['POST'])
@_refusable
def quick_share_finish(code):
    share = quick.finish(_uploaders(code))
    storage_usage.invalidate()
    return jsonify(_public(share, quick.settings()))


@api.route('/api/quick/<code>', methods=['PATCH'])
@json_body
@_refusable
def quick_share_rename(code):
    """Change its title, while it uploads or any time after."""
    share = quick.rename(_uploaders(code), request.json_body.get('name'))
    return jsonify(_public(share, quick.settings()))


# ---------------------------------------------------------------------------
# Opening
# ---------------------------------------------------------------------------

@api.route('/api/quick/<code>', methods=['GET'])
def quick_share_details(code):
    share = quick.find(code)
    if share is None:
        return _gone()
    quick.collect_traffic()
    resp = jsonify(_public(share, quick.settings()))
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@api.route('/api/quick/<code>/view', methods=['POST'])
def quick_share_view(code):
    share = quick.find(code)
    if share is None or share.status != 'ready':
        return _gone()
    QuickShare.query.filter_by(id=share.id).update({'views': QuickShare.views + 1})
    db.session.commit()
    return Response(status=204)


@api.route('/api/quick/lookup', methods=['POST'])
@json_body
def quick_share_lookup():
    """The details of the uploads a browser remembers, as [{code, key}]. One that is gone, or
    whose key is wrong, is left out: without the keys this would tell which links exist, a
    hundred guesses at a time."""
    asked = request.json_body.get('shares')
    asked = [s for s in asked if isinstance(s, dict)][:100] if isinstance(asked, list) else []
    keys = {s['code']: s.get('key') for s in asked if isinstance(s.get('code'), str)}
    chosen = quick.settings()
    found = ((quick.find(code), key) for code, key in keys.items())
    return jsonify([_public(s, chosen) for s, key in found if s and quick.holds_key(s, key)])


@api.route('/api/quick/<code>', methods=['DELETE'])
@_refusable
def quick_share_delete(code):
    share = QuickShare.query.filter_by(code=code).first() if _is_admin() else _uploaders(code)
    if share is None:
        return _gone()
    quick.remove([share])
    storage_usage.invalidate()
    return Response(status=204)


@api.route('/api/quick/<code>/report', methods=['POST'])
@json_body
def quick_share_report(code):
    share = quick.find(code)
    if share is None:
        return _gone()
    ip = quick.address()
    # Once for each address. The answer is the same either way.
    if not QuickShareReport.query.filter_by(share_id=share.id, ip=ip).first():
        reason = request.json_body.get('reason')
        db.session.add(QuickShareReport(share_id=share.id, ip=ip, created_at=datetime.utcnow(),
                                        reason=str(reason).strip()[:300] if reason else None))
        try:
            db.session.commit()
        except db.exc.IntegrityError:
            db.session.rollback()
    return Response(status=204)


@api.route('/quick')
@api.route('/quick/')
@api.route('/quick/<path:path>')
def quick_share_page(path=''):
    """The app's own page, sent by nginx with the header that says who may frame it.
    The development server has no nginx, and serves its pages itself."""
    if current_app.config.get('ENVIRONMENT') != 'production':
        return Response(status=404)
    share = quick.find(path) if quick.CODE_RE.match(path) else None
    page = _page_about(share) if share else None
    if page:
        resp = Response(page, mimetype='text/html')
        resp.headers['Cache-Control'] = 'no-cache'
    else:
        resp = Response(status=200, mimetype='text/html')
        resp.headers['X-Accel-Redirect'] = '/_internal/quick-page'
    resp.headers['Content-Security-Policy'] = quick.frame_policy(path.strip('/'), quick.settings())
    return resp


def _about(share):
    """What quick_share_tags.html needs."""
    return {'share': share, 'domain': public_base_url(), 'mime': quick.MIME[share.extension],
            'summary': quick.summary(share), 'playable': share.status == 'ready' and not quick.paused(share),
            'poster': quick.poster_name(share) if share.status == 'ready' and quick.poster_path(share).is_file() else None}


def _page_about(share):
    """The app's page with this quick share's card in it, for an address copied from the
    browser. None when the page isn't where it is expected."""
    try:
        page = APP_PAGE.read_text(encoding='utf-8')
    except OSError:
        return None
    tags = render_template('quick_share_tags.html', **_about(share))
    page = re.sub(r'\s*<meta name="description"[^>]*>', '', page, count=1)
    return re.sub(r'<title>.*?</title>', lambda _: tags, page, count=1, flags=re.S)


@api.route('/q/<code>')
def quick_share_card(code):
    """The page a link opens: what other apps make its card from, and the way on."""
    share = quick.find(code)
    if share is None:
        # The page says why.
        return redirect(f'/quick/{code}' if quick.CODE_RE.match(code) else '/quick', code=302)
    resp = Response(render_template('quick_share.html', **_about(share)))
    # Its title can change, and it may not be there yet.
    resp.headers['Cache-Control'] = 'no-cache'
    resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return resp


@api.route('/q/<code>/<name>')
def quick_share_file(code, name):
    """The file itself, or its poster."""
    share = quick.find(code)
    if share is None or share.status != 'ready':
        return Response(status=404)
    path = {f'media.{share.extension}': quick.media_path(share),
            quick.poster_name(share): quick.poster_path(share)}.get(name)
    if path is None:
        return Response(status=404)
    media = path == quick.media_path(share)
    # Asked first: its row is there before the local file goes.
    copy = quick.bucket_copy(share) if media else None
    if copy is None and not path.is_file():
        return Response(status=404)
    if media:
        quick.collect_traffic()
        if quick.paused(share):
            return Response(status=429, response='This upload has reached its bandwidth limit for now.')
    filename = f'{share.name}.{share.extension}' if media and 'download' in request.args else None
    if copy is not None:
        size = copy.size
        resp = quick.bucket_redirect(share, copy, filename)
        if resp is not None:
            if request.method == 'GET':
                quick.count_opened(share, size, request.headers.get('Range'))
            resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
            return resp
        if not path.is_file():
            return Response(status=404)
    mime = quick.MIME[path.suffix[1:]]
    if current_app.config.get('ENVIRONMENT') == 'production':
        # nginx sends it, and logs how much (prod.conf, /_internal/quick-share/).
        resp = Response(status=200)
        resp.headers['X-Accel-Redirect'] = f'/_internal/quick-share/{share.folder}/{path.name}'
        resp.headers['Content-Type'] = mime
    else:
        resp = send_file(path, mimetype=mime, conditional=True)
        if request.method == 'GET':
            quick.count_sent({share.folder: resp.content_length or 0})
    if filename:
        resp.headers.set('Content-Disposition', 'attachment', filename=filename)
    # Asked for again each time: a deleted one must stop, and the limits must count.
    resp.headers['Cache-Control'] = 'private, no-cache'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return resp


# ---------------------------------------------------------------------------
# Administrators
# ---------------------------------------------------------------------------

@api.route('/api/admin/quick-shares', methods=['GET'])
@admin_required
def quick_shares_list():
    quick.collect_traffic()
    chosen = quick.settings()
    reports = {}
    for r in QuickShareReport.query.order_by(QuickShareReport.created_at.desc()):
        reports.setdefault(r.share_id, []).append({'reason': r.reason, 'created_at': _time(r.created_at)})
    now = datetime.utcnow()
    shares = QuickShare.query.filter(db.or_(QuickShare.expires_at.is_(None), QuickShare.expires_at > now)) \
        .order_by(QuickShare.created_at.desc()).all()
    month = db.session.get(QuickShareTraffic, now.strftime('%Y-%m'))
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    started = QuickShareUpload.query.filter(QuickShareUpload.created_at >= today)
    return jsonify({
        'enabled': chosen['enabled'],
        'shares': [{**_public(s, chosen), 'ip': s.ip, 'sent_total': s.sent_total,
                    'reports': reports.get(s.id, [])} for s in shares],
        'blocked': [{'ip': b.ip, 'created_at': _time(b.created_at)}
                    for b in QuickShareBlock.query.order_by(QuickShareBlock.created_at.desc())],
        'used_bytes': quick.used_bytes(), 'storage_bytes': int(chosen['storage_gb'] * quick.GB) or None,
        'sent_bytes': month.sent if month else 0, 'monthly_bytes': int(chosen['monthly_gb'] * quick.GB) or None,
        'uploads_today': started.count(),
        'uploaders_today': started.with_entities(db.func.count(db.distinct(QuickShareUpload.ip))).scalar(),
    })


@api.route('/api/admin/quick-shares/summary', methods=['GET'])
@admin_required
def quick_shares_summary():
    """For Settings: how many there are, the address limits count this browser by, and
    whether there is an S3 bucket to keep them in."""
    return jsonify({'count': QuickShare.query.count(), 'used_bytes': quick.used_bytes(), 'address': quick.address(),
                    's3_available': remote_storage.enabled()})


@api.route('/api/admin/quick-shares/delete', methods=['POST'])
@admin_required
@json_body
def quick_shares_delete():
    codes = request.json_body.get('codes')
    if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
        return jsonify({'error': 'Say which to delete.'}), 400
    shares = [s for s in QuickShare.query.all() if s.code in set(codes)]
    quick.remove(shares)
    storage_usage.invalidate()
    return jsonify({'deleted': len(shares)})


@api.route('/api/admin/quick-shares/<code>/reports', methods=['DELETE'])
@admin_required
def quick_share_dismiss_reports(code):
    share = QuickShare.query.filter_by(code=code).first()
    if share is None:
        return _gone()
    QuickShareReport.query.filter_by(share_id=share.id).delete()
    db.session.commit()
    return Response(status=204)


@api.route('/api/admin/quick-shares/blocks', methods=['POST', 'DELETE'])
@admin_required
@json_body
def quick_share_blocks():
    """Stop an address from uploading, or let it again. What it uploaded stays, unless
    `delete` says otherwise."""
    ip = str(request.json_body.get('ip') or '').strip()[:64]
    if not ip:
        return jsonify({'error': 'Say which address.'}), 400
    there = db.session.get(QuickShareBlock, ip)
    if request.method == 'DELETE':
        if there:
            db.session.delete(there)
            db.session.commit()
        return Response(status=204)
    if not there:
        db.session.add(QuickShareBlock(ip=ip, created_at=datetime.utcnow()))
        db.session.commit()
    deleted = quick.remove(QuickShare.query.filter_by(ip=ip).all()) if request.json_body.get('delete') else 0
    storage_usage.invalidate()
    return jsonify({'deleted': deleted})
